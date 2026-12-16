# -*- coding: utf-8 -*-
"""实时行情数据层（新浪/腾讯，免 token）

背景：本机 tushare token 接口限频（部分接口 1 次/小时）、东财 push2 不可用，
导致「布鲁斯大盘择时」窗口所有指标显示 --。本模块统一改用新浪/腾讯公开接口：

  fetch_kline()        指数/板块 K 线（scale=240 日线，scale=60 60分钟）
  stock_breadth()      全 A 涨跌家数/涨停跌停/成交额/TRIN（新浪分页，约 5600 只）
  sector_breadth()     行业+宽基指数广度历史（站上 MA20/MA60 占比、平均乖离）
  bias6060()           6060 乖离度（60 分钟 × MA60）
  breadth6060()        6060 广度（板块/宽基上穿、下穿占比）
  detect_extremes()    冰点日 / 奇迹日（MA60 乖离极值 + 后续表现）
  market_pack()        一次性组装上面全部数据

全部函数带进程内 TTL 缓存，可安全在后台线程调用。
"""
from __future__ import annotations

import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
import urllib3

urllib3.disable_warnings()

_SESS = requests.Session()
_SESS.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Referer": "https://finance.sina.com.cn",
})

_KLINE_URL = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
              "CN_MarketData.getKLineData?symbol={sym}&scale={scale}&ma=no&datalen={n}")
_LIST_URL = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
             "Market_Center.getHQNodeData?page={page}&num=100&sort=symbol&asc=1"
             "&node=hs_a&symbol=&_s_r_a=page")
_COUNT_URL = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
              "Market_Center.getHQNodeStockCount?node=hs_a")

# 宽基指数
INDEX_SYMBOLS = {
    "上证指数": "sh000001",
    "深证成指": "sz399001",
    "创业板指": "sz399006",
    "沪深300": "sh000300",
    "上证50": "sh000016",
    "中证500": "sh000905",
    "中证1000": "sh000852",
    "科创50": "sh000688",
}

# 行业 + 主题指数（中证/国证，新浪可取 60 分钟与日线）
SECTOR_SYMBOLS = [
    ("中证能源", "sh000928"), ("中证材料", "sh000929"), ("中证工业", "sh000930"),
    ("中证可选", "sh000931"), ("中证消费", "sh000932"), ("中证医药", "sh000933"),
    ("中证金融", "sh000934"), ("中证信息", "sh000935"), ("中证电信", "sh000936"),
    ("中证公用", "sh000937"), ("农林牧渔", "sz399231"), ("采矿", "sz399232"),
    ("制造", "sz399233"), ("水电", "sz399234"), ("建筑", "sz399235"),
    ("批零", "sz399236"), ("运输", "sz399237"), ("房地产", "sz399238"),
    ("IT", "sz399239"), ("金融", "sz399240"), ("国证有色", "sz399395"),
    ("国证食品", "sz399396"), ("国证医药", "sz399394"), ("中证军工", "sz399967"),
    ("证券公司", "sz399975"), ("中证银行", "sz399986"), ("中证医疗", "sz399989"),
    ("中证白酒", "sz399997"), ("中证新能", "sz399808"), ("中证传媒", "sz399971"),
    ("中证环保", "sz399973"), ("CS新能车", "sz399976"), ("国证芯片", "sz980017"),
    ("新能电池", "sz980032"), ("医疗健康", "sz980016"),
]

_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()


def _cache_get(key, ttl):
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if item and time.time() - item[0] < ttl:
            return item[1]
    return None


def _cache_put(key, val):
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), val)


def _json(url, timeout=8, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            r = _SESS.get(url, timeout=timeout)
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code}")
            txt = (r.text or "").strip()
            if not txt or txt.lower() in ("null", "[]"):
                return []
            return json.loads(txt)
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries:
                time.sleep(0.3)
    print(f"[live] 请求失败 {url[:80]}: {last}", flush=True)
    return []


# ══════════════════════════════════════════════════════════════
# K 线
# ══════════════════════════════════════════════════════════════
def fetch_kline(symbol, scale=240, datalen=600):
    """新浪 K 线 → [{day, open, high, low, close, volume}]（scale: 240=日线, 60=60分钟）"""
    key = f"kline:{symbol}:{scale}:{datalen}"
    cached = _cache_get(key, 180)
    if cached is not None:
        return cached
    data = _json(_KLINE_URL.format(sym=symbol, scale=scale, n=datalen))
    rows = []
    for x in data or []:
        try:
            rows.append({
                "day": str(x.get("day", "")),
                "open": float(x["open"]), "high": float(x["high"]),
                "low": float(x["low"]), "close": float(x["close"]),
                "volume": float(x.get("volume") or 0),
            })
        except Exception:  # noqa: BLE001
            continue
    if rows:
        _cache_put(key, rows)
    return rows


def _ma(vals, n):
    """简单移动平均序列（不足 n 的位置为 None）"""
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    s = sum(vals[:n])
    out[n - 1] = s / n
    for i in range(n, len(vals)):
        s += vals[i] - vals[i - n]
        out[i] = s / n
    return out


# ══════════════════════════════════════════════════════════════
# 全市场涨跌家数（真实）
# ══════════════════════════════════════════════════════════════
def _limit_thr(code, name):
    """涨跌停幅度阈值（%）"""
    nm = (name or "").upper()
    if "ST" in nm:
        return 4.8
    if code[:2] in ("30", "68"):
        return 19.5
    return 9.7


def stock_breadth(workers=10):
    """全 A 涨跌家数/涨停跌停/成交额/TRIN（新浪分页，真实数据）"""
    cached = _cache_get("breadth", 120)
    if cached is not None:
        return cached

    total_txt = _json(_COUNT_URL)
    try:
        total = int(float(str(total_txt).strip().strip('"')))
    except Exception:  # noqa: BLE001
        total = 5600
    pages = max(1, min(80, math.ceil(total / 100) + 1))

    def _page(p):
        return _json(_LIST_URL.format(page=p), timeout=10)

    rows = []
    with ThreadPoolExecutor(max_workers=max(2, workers)) as ex:
        for part in ex.map(_page, range(1, pages + 1)):
            if part:
                rows.extend(part)

    up = dn = flat = 0
    limit_up = limit_dn = 0
    up5 = dn5 = 0
    up_amt = dn_amt = 0.0
    amt_all = 0.0
    pcts = []
    seen = set()
    for r in rows:
        sym = str(r.get("symbol", ""))
        if not sym or sym.startswith("bj") or sym in seen:  # 只统计沪深两市
            continue
        seen.add(sym)
        try:
            pct = float(r.get("changepercent") or 0)
        except Exception:  # noqa: BLE001
            continue
        try:
            amt = float(r.get("amount") or 0)
        except Exception:  # noqa: BLE001
            amt = 0.0
        if amt <= 0:
            try:  # 停牌股 volume=0，退化为 0
                amt = 0.0
            except Exception:  # noqa: BLE001
                pass
        pcts.append(pct)
        amt_all += amt
        if pct > 0:
            up += 1
            up_amt += amt
        elif pct < 0:
            dn += 1
            dn_amt += amt
        else:
            flat += 1
        if pct >= 5: up5 += 1
        if pct <= -5: dn5 += 1
        thr = _limit_thr(str(r.get("code", "")), str(r.get("name", "")))
        if pct >= thr: limit_up += 1
        if pct <= -thr: limit_dn += 1

    n = up + dn + flat
    if n == 0:
        return {"error": "新浪全市场行情返回空"}
    trin = (up / max(dn, 1)) / (up_amt / max(dn_amt, 1)) if dn > 0 and dn_amt > 0 else 1.0
    median_pct = sorted(pcts)[len(pcts) // 2] if pcts else 0.0
    out = {
        "total": n, "up": up, "dn": dn, "flat": flat,
        "red_pct": up / max(n, 1) * 100,
        "limit_up": limit_up, "limit_dn": limit_dn,
        "up5": up5, "dn5": dn5,
        "trin": trin,
        "trin_label": ("强" if trin < 0.7 else ("中性" if trin < 1.3 else "弱")),
        "median_pct": median_pct,
        "amount_total": amt_all / 1e8,       # 亿元
        "amount_up": up_amt / 1e8, "amount_dn": dn_amt / 1e8,
        "ts": time.strftime("%H:%M:%S"),
    }
    _cache_put("breadth", out)
    return out


# ══════════════════════════════════════════════════════════════
# 板块广度（行业+宽基，日线，含历史）
# ══════════════════════════════════════════════════════════════
def sector_breadth(datalen=300, workers=12):
    """行业+宽基指数日线广度：每日「站上 MA20/MA60 占比、平均乖离、涨跌数」

    返回 {"rows": [{date, n, above20_pct, above60_pct, avg_bias20, up, dn,
                    avg_pct, amount?}], "latest": {...}}
    """
    cached = _cache_get("sector_breadth", 300)
    if cached is not None:
        return cached

    syms = list(SECTOR_SYMBOLS) + list(INDEX_SYMBOLS.items())

    def _one(item):
        name, sym = item
        rows = fetch_kline(sym, 240, datalen)
        if len(rows) < 70:
            return None
        closes = [r["close"] for r in rows]
        ma20 = _ma(closes, 20)
        ma60 = _ma(closes, 60)
        out = {}
        for i, r in enumerate(rows):
            d = r["day"][:10]
            m20, m60 = ma20[i], ma60[i]
            out[d] = {
                "close": closes[i],
                "ma20": m20, "ma60": m60,
                "bias20": (closes[i] / m20 - 1) * 100 if m20 else None,
                "above20": (m20 is not None and closes[i] >= m20),
                "above60": (m60 is not None and closes[i] >= m60),
                "pct": (closes[i] / rows[i - 1]["close"] - 1) * 100 if i > 0 else 0.0,
                "name": name, "sym": sym,
            }
        return out

    per = []
    with ThreadPoolExecutor(max_workers=max(2, workers)) as ex:
        for res in ex.map(_one, syms):
            if res:
                per.append(res)

    agg = {}
    for st in per:
        for d, s in st.items():
            a = agg.setdefault(d, {"n": 0, "above20": 0, "above60": 0, "bias_sum": 0.0,
                                   "n_bias": 0, "up": 0, "dn": 0, "pct_sum": 0.0})
            a["n"] += 1
            a["above20"] += 1 if s["above20"] else 0
            a["above60"] += 1 if s["above60"] else 0
            if s["bias20"] is not None:
                a["bias_sum"] += s["bias20"]
                a["n_bias"] += 1
            if s["pct"] > 0:
                a["up"] += 1
            elif s["pct"] < 0:
                a["dn"] += 1
            a["pct_sum"] += s["pct"]

    rows = []
    for d, a in agg.items():
        n = a["n"]
        rows.append({
            "date": d, "n": n,
            "above20_pct": a["above20"] / n * 100,
            "above60_pct": a["above60"] / n * 100,
            "avg_bias20": (a["bias_sum"] / a["n_bias"]) if a["n_bias"] else 0.0,
            "up": a["up"], "dn": a["dn"],
            "up_pct": a["up"] / n * 100,
            "avg_pct": a["pct_sum"] / n,
        })
    rows.sort(key=lambda r: r["date"])
    # 剔除样本过少的早期日期（各指数历史长度不一致）
    if rows:
        cut = max(5, int(max(r["n"] for r in rows) * 0.7))
        rows = [r for r in rows if r["n"] >= cut]
    out = {"rows": rows, "latest": rows[-1] if rows else None}
    if rows:
        _cache_put("sector_breadth", out)
    return out


# ══════════════════════════════════════════════════════════════
# 6060 乖离度 / 6060 广度
# ══════════════════════════════════════════════════════════════
def _state_6060(cur, m, bias, slope, up_ago, dn_ago):
    """与 tab_6060 一致的状态分类"""
    if cur < m:
        if dn_ago is not None and dn_ago <= 5:
            return "刚下穿"
        if bias >= -1.0:
            return "贴线下方"
        if bias >= -3.0:
            return "下方近"
        return "下方远"
    if up_ago is not None and up_ago <= 5:
        return "刚上穿"
    if bias <= 1.0:
        return "贴线上方"
    if bias <= 3.0:
        return "上方近"
    return "上方远"


def bias6060(symbol="sh000001", datalen=800):
    """6060 乖离度：60 分钟收盘 vs 60 根 MA（≈日线 15 日线）"""
    rows = fetch_kline(symbol, 60, datalen)
    if len(rows) < 80:
        return {"error": f"{symbol} 60分钟K线不足"}
    closes = [r["close"] for r in rows]
    ma = _ma(closes, 60)
    cur, m = closes[-1], ma[-1]
    if not m:
        return {"error": f"{symbol} MA60 未成形"}
    bias = (cur / m - 1) * 100
    m_prev = ma[-6] if len(ma) >= 6 and ma[-6] else m
    slope = (m / m_prev - 1) * 100 if m_prev else 0.0
    up_ago = dn_ago = None
    for i in range(len(closes) - 1, 59, -1):
        if ma[i] is None or ma[i - 1] is None:
            continue
        if up_ago is None and closes[i - 1] <= ma[i - 1] and closes[i] > ma[i]:
            up_ago = len(closes) - 1 - i
        if dn_ago is None and closes[i - 1] >= ma[i - 1] and closes[i] < ma[i]:
            dn_ago = len(closes) - 1 - i
        if up_ago is not None and dn_ago is not None:
            break
    state = _state_6060(cur, m, bias, slope, up_ago, dn_ago)
    hist_bias = [((closes[i] / ma[i] - 1) * 100) for i in range(60, len(closes)) if ma[i]]
    return {
        "symbol": symbol, "price": cur, "ma60": m, "bias": bias, "slope": slope,
        "state": state, "up_ago": up_ago, "dn_ago": dn_ago,
        "bar_time": rows[-1]["day"], "n": len(rows),
        "hist_bias": hist_bias,
    }


def breadth6060(workers=12):
    """6060 广度：行业+宽基指数中「站上 60分钟 MA60」的占比与上穿/下穿家数"""
    cached = _cache_get("breadth6060", 300)
    if cached is not None:
        return cached
    syms = list(SECTOR_SYMBOLS) + list(INDEX_SYMBOLS.items())

    def _one(item):
        name, sym = item
        rows = fetch_kline(sym, 60, 800)
        if len(rows) < 80:
            return None
        closes = [r["close"] for r in rows]
        ma = _ma(closes, 60)
        cur, m = closes[-1], ma[-1]
        if not m:
            return None
        bias = (cur / m - 1) * 100
        m_prev = ma[-6] if len(ma) >= 6 and ma[-6] else m
        slope = (m / m_prev - 1) * 100 if m_prev else 0.0
        up_ago = dn_ago = None
        for i in range(len(closes) - 1, 59, -1):
            if ma[i] is None or ma[i - 1] is None:
                continue
            if up_ago is None and closes[i - 1] <= ma[i - 1] and closes[i] > ma[i]:
                up_ago = len(closes) - 1 - i
            if dn_ago is None and closes[i - 1] >= ma[i - 1] and closes[i] < ma[i]:
                dn_ago = len(closes) - 1 - i
            if up_ago is not None and dn_ago is not None:
                break
        return {"name": name, "sym": sym, "above": cur >= m, "bias": bias,
                "slope": slope, "up_ago": up_ago, "dn_ago": dn_ago,
                "state": _state_6060(cur, m, bias, slope, up_ago, dn_ago)}

    items = []
    with ThreadPoolExecutor(max_workers=max(2, workers)) as ex:
        for r in ex.map(_one, syms):
            if r:
                items.append(r)
    n = len(items)
    if not n:
        return {"error": "6060 数据获取失败"}
    above = sum(1 for x in items if x["above"])
    just_up = sum(1 for x in items if x["state"] == "刚上穿")
    just_dn = sum(1 for x in items if x["state"] == "刚下穿")
    up5 = sum(1 for x in items if x["above"] and x["up_ago"] is not None and x["up_ago"] <= 5)
    dn5 = sum(1 for x in items if (not x["above"]) and x["dn_ago"] is not None and x["dn_ago"] <= 5)
    near_up = sum(1 for x in items if x["state"] == "贴线上方")
    near_dn = sum(1 for x in items if x["state"] == "贴线下方")
    out = {
        "n": n, "above": above, "above_pct": above / n * 100,
        "just_up": just_up, "just_dn": just_dn, "up5": up5, "dn5": dn5,
        "near_up": near_up, "near_dn": near_dn,
        "avg_bias": sum(x["bias"] for x in items) / n,
        "slope_dn_pct": sum(1 for x in items if x["slope"] < -0.1) / n * 100,
        "items": items,
    }
    _cache_put("breadth6060", out)
    return out


# ══════════════════════════════════════════════════════════════
# 冰点日 / 奇迹日（均线 + 乖离）
# ══════════════════════════════════════════════════════════════
def detect_extremes(rows, thr=3.0, fwd=(1, 3, 5, 10)):
    """在上证日线上找冰点日（MA60 负乖离极值）与奇迹日（正乖离极值）

    条件：|bias60| ≥ thr 且均线方向同向（冰点=MA60 向下，奇迹=MA60 向上）
    输出当日及后续 N 日涨跌幅与胜率。
    """
    if not rows or len(rows) < 130:
        return {"error": "日线数据不足"}
    closes = [r["close"] for r in rows]
    dates = [r["day"][:10] for r in rows]
    ma60 = _ma(closes, 60)
    n = len(closes)

    def _fwd(i, k):
        j = i + k
        return (closes[j] / closes[i] - 1) * 100 if j < n else None

    bias = [None] * n
    for i in range(60, n):
        if ma60[i]:
            bias[i] = (closes[i] / ma60[i] - 1) * 100
    valid = [b for b in bias if b is not None]
    if valid:
        s = sorted(valid)
        lo = s[max(0, int(len(s) * 0.05))]
        hi = s[min(len(s) - 1, int(len(s) * 0.95))]
    else:
        lo, hi = -thr, thr
    lo_thr = min(lo, -abs(thr))
    hi_thr = max(hi, abs(thr))

    cool, hot = [], []
    for i in range(60, n - 1):
        b = bias[i]
        if b is None:
            continue
        m_now, m_prev = ma60[i], ma60[i - 5] if i >= 5 else None
        slope = (m_now / m_prev - 1) * 100 if (m_now and m_prev) else 0.0
        rec = {"date": dates[i], "close": closes[i], "bias": b, "slope": slope,
               "fwd": {k: _fwd(i, k) for k in fwd}}
        if b <= lo_thr and slope <= 0:
            cool.append(rec)
        elif b >= hi_thr and slope >= 0:
            hot.append(rec)

    def _stat(events, key):
        vals = [e["fwd"].get(key) for e in events if e["fwd"].get(key) is not None]
        if not vals:
            return {"n": 0, "win": 0.0, "avg": 0.0}
        return {"n": len(vals),
                "win": sum(1 for v in vals if v > 0) / len(vals) * 100,
                "avg": sum(vals) / len(vals)}

    cur_bias = bias[-1] if bias and bias[-1] is not None else 0.0
    cur_slope = 0.0
    if n >= 66 and ma60[-1] and ma60[-6]:
        cur_slope = (ma60[-1] / ma60[-6] - 1) * 100
    return {
        "thr_low": lo_thr, "thr_high": hi_thr,
        "cool_days": cool[-12:], "hot_days": hot[-12:],
        "cool_n": len(cool), "hot_n": len(hot),
        "cool_stat": {k: _stat(cool, k) for k in fwd},
        "hot_stat": {k: _stat(hot, k) for k in fwd},
        "cur_bias": cur_bias, "cur_slope": cur_slope,
        "dates": dates, "closes": closes, "ma60": ma60, "bias_series": bias,
        "is_cool": bool(cur_bias <= lo_thr and cur_slope <= 0),
        "is_hot": bool(cur_bias >= hi_thr and cur_slope >= 0),
    }


# ══════════════════════════════════════════════════════════════
# 组装
# ══════════════════════════════════════════════════════════════
def market_pack(target_date=None):
    """一次性取齐：指数日线 + 全市场广度 + 板块广度 + 6060 + 冰点奇迹日"""
    pack = {"index": {}, "breadth": {}, "sector_breadth": {}, "bias6060": {},
            "breadth6060": {}, "extremes": {}, "errors": []}

    def _cut(rows):
        if not target_date or len(str(target_date)) != 8:
            return rows
        t = f"{str(target_date)[:4]}-{str(target_date)[4:6]}-{str(target_date)[6:8]}"
        cut = [r for r in rows if r["day"][:10] <= t]
        return cut or rows

    # 1) 指数日线（500+ 根，供 MA250 / 形态拟合 / KNN 使用）
    for name, sym in INDEX_SYMBOLS.items():
        try:
            rows = _cut(fetch_kline(sym, 240, 700))
            pack["index"][name] = {"rows": rows, "symbol": sym, "name": name}
        except Exception as e:  # noqa: BLE001
            pack["index"][name] = {"rows": [], "err": str(e)}
            pack["errors"].append(f"{name}: {e}")

    sh = pack["index"].get("上证指数", {}).get("rows") or []
    pack["td"] = sh[-1]["day"][:10].replace("-", "") if sh else time.strftime("%Y%m%d")

    # 2) 全市场涨跌家数（真实）
    try:
        pack["breadth"] = stock_breadth()
    except Exception as e:  # noqa: BLE001
        pack["breadth"] = {"error": str(e)}
        pack["errors"].append(f"breadth: {e}")

    # 3) 板块广度历史
    try:
        pack["sector_breadth"] = sector_breadth()
    except Exception as e:  # noqa: BLE001
        pack["sector_breadth"] = {"error": str(e)}
        pack["errors"].append(f"sector: {e}")

    # 4) 6060 乖离 + 广度
    try:
        pack["bias6060"] = {"上证指数": bias6060("sh000001"),
                            "深证成指": bias6060("sz399001"),
                            "创业板指": bias6060("sz399006")}
    except Exception as e:  # noqa: BLE001
        pack["bias6060"] = {"error": str(e)}
        pack["errors"].append(f"6060: {e}")
    try:
        pack["breadth6060"] = breadth6060()
    except Exception as e:  # noqa: BLE001
        pack["breadth6060"] = {"error": str(e)}
        pack["errors"].append(f"6060breadth: {e}")

    # 5) 冰点 / 奇迹日
    try:
        pack["extremes"] = detect_extremes(sh)
    except Exception as e:  # noqa: BLE001
        pack["extremes"] = {"error": str(e)}
        pack["errors"].append(f"extremes: {e}")
    return pack


def market_narrative(pack):
    """把真实数据翻译成一句大盘判断 + 依据列表"""
    br = pack.get("breadth", {}) or {}
    sec = (pack.get("sector_breadth", {}) or {}).get("latest") or {}
    b6 = pack.get("bias6060", {}) or {}
    w6 = pack.get("breadth6060", {}) or {}
    ex = pack.get("extremes", {}) or {}
    sh = b6.get("上证指数", {}) or {}

    if br.get("error") and not sec:
        return ("⚪ 数据源异常，暂无法给出判断", [])

    score = 50.0
    why = []
    red = br.get("red_pct")
    if red is not None:
        if red >= 65: score += 12; why.append(f"红盘率 {red:.0f}%（多方占优）")
        elif red <= 35: score -= 12; why.append(f"红盘率 {red:.0f}%（空方占优）")
        else: why.append(f"红盘率 {red:.0f}%（多空均衡）")
    lu, ld = br.get("limit_up"), br.get("limit_dn")
    if lu is not None and ld is not None:
        if lu > ld * 2: score += 8; why.append(f"涨停 {lu} / 跌停 {ld}（赚钱效应尚可）")
        elif ld > lu * 2: score -= 10; why.append(f"涨停 {lu} / 跌停 {ld}（亏钱效应主导）")
    trin = br.get("trin")
    if trin is not None:
        if trin < 0.7: score += 6; why.append(f"TRIN {trin:.2f}（资金偏多）")
        elif trin > 1.3: score -= 6; why.append(f"TRIN {trin:.2f}（资金偏空）")
    if sec:
        score += (sec.get("above60_pct", 50) - 50) * 0.25
        why.append(f"行业站上 MA60 占比 {sec.get('above60_pct', 0):.0f}%，平均乖离 {sec.get('avg_bias20', 0):+.2f}%")
    if sh and "bias" in sh:
        score += max(-8, min(8, sh["bias"] * 1.5))
        why.append(f"6060 乖离 {sh['bias']:+.2f}%（{sh.get('state', '')}，均线{'向上' if sh.get('slope', 0) >= 0 else '向下'}）")
    if w6 and "above_pct" in w6:
        score += (w6["above_pct"] - 50) * 0.2
        why.append(f"6060 广度 {w6['above_pct']:.0f}% 板块站上 60 分钟线，刚上穿 {w6.get('just_up', 0)} / 刚下穿 {w6.get('just_dn', 0)}")
    if ex and not ex.get("error"):
        if ex.get("is_cool"):
            score += 10
            why.append(f"⚠️ 今日处于「冰点区」（乖离 {ex['cur_bias']:+.2f}% 且 MA60 向下），历史上冰点后 3 日上涨概率 "
                       f"{ex['cool_stat'][3]['win']:.0f}%")
        elif ex.get("is_hot"):
            score -= 8
            why.append(f"🔥 今日处于「奇迹日区」（乖离 {ex['cur_bias']:+.2f}% 且 MA60 向上），追高需谨慎")

    score = max(0, min(100, score))
    if score >= 68: verdict = "🟢 真实数据偏多（可持股/适度进攻）"
    elif score >= 56: verdict = "🟡🟢 中性偏强（持股观察，不追高）"
    elif score >= 45: verdict = "⚪ 震荡中性（轻仓等待方向）"
    elif score >= 34: verdict = "🟠 中性偏弱（减仓防守）"
    else: verdict = "🔴 真实数据偏空（空仓/防守为主）"
    return (f"{verdict} ｜ 综合 {score:.0f}/100", why)
