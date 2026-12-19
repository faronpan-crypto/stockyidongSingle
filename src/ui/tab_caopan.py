"""🎯 操盘计划 — 每天自动生成当日操盘方案

三块决策：
  1) 仓位 —— 情绪周期 + 涨跌家数 + 6060 广度/乖离 + 明日倾向 综合给出的建议仓位
  2) 选股 —— 按大盘形态选「强势板块 / 对应 ETF / 板块龙头」；冰点期切「超跌逆势黑马」
  3) 择时 —— 指数 30 分钟类比推算高低点时段，决定当日买卖时点与买入比例

四张图：
  ① 情绪周期（6060 广度% + 平均乖离）
  ② 上证 30 分钟分时类比（今日 vs 历史相似日 + 类比均值）
  ③ 主线板块强度（行业涨幅 Top8 + 领涨股）
  ④ 奇迹日 / 超跌日信号（指数收盘 + MA5 + 信号标记 + 回测胜率）

数据全部复用项目既有模块：
  tab_emotion.load_data / tab_6060.get_pool_daily /
  tab_index_pattern.fetch_kline / tab_stock_analog.index_intraday_analog
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import traceback
from datetime import datetime, timedelta

import tkinter as tk
from tkinter import ttk

import numpy as np

# ── 存档目录（每个交易日一个 JSON，可回溯）──
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
_ARCH_DIR = os.path.join(_PROJECT_ROOT, "data", "caopan")

# ── 主题 ──
_BG = "#0d1117"
_PANEL = "#161b22"
_CARD = "#1c2430"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_RED = "#ef5350"
_GREEN = "#26a69a"
_BLUE = "#42a5f5"
_PURPLE = "#ab47bc"
_ORANGE = "#ffa726"
_CYAN = "#4dd0e1"

# 行业 → 代表 ETF（用于「板块 → ETF」映射，未命中则回落到宽基）
_SECTOR_ETF = {
    "半导体": ("512480", "半导体ETF"), "元件": ("512480", "半导体ETF"),
    "电子化学品": ("512480", "半导体ETF"), "消费电子": ("515050", "5G通信ETF"),
    "通信设备": ("515050", "5G通信ETF"), "通信服务": ("515050", "5G通信ETF"),
    "软件开发": ("159998", "计算机ETF"), "计算机设备": ("159998", "计算机ETF"),
    "互联网服务": ("513050", "中概互联网ETF"), "游戏": ("159869", "游戏ETF"),
    "传媒": ("159869", "游戏ETF"), "文化传媒": ("159869", "游戏ETF"),
    "光伏设备": ("515790", "光伏ETF"), "电池": ("515030", "新能源车ETF"),
    "汽车整车": ("515030", "新能源车ETF"), "汽车零部件": ("515030", "新能源车ETF"),
    "能源金属": ("516160", "新能源ETF"), "风电设备": ("516160", "新能源ETF"),
    "电力行业": ("516160", "新能源ETF"), "电网设备": ("516160", "新能源ETF"),
    "证券": ("512880", "证券ETF"), "保险": ("512800", "银行ETF"),
    "银行": ("512800", "银行ETF"), "多元金融": ("512880", "证券ETF"),
    "酿酒行业": ("512690", "酒ETF"), "白酒": ("512690", "酒ETF"),
    "食品饮料": ("159928", "消费ETF"), "商业百货": ("159928", "消费ETF"),
    "旅游酒店": ("159928", "消费ETF"), "农牧饲渔": ("159825", "农业ETF"),
    "医疗器械": ("512170", "医疗ETF"), "医疗服务": ("512170", "医疗ETF"),
    "化学制药": ("512010", "医药ETF"), "生物制品": ("512010", "医药ETF"),
    "中药": ("512010", "医药ETF"), "航天航空": ("512660", "军工ETF"),
    "船舶制造": ("512660", "军工ETF"), "军工": ("512660", "军工ETF"),
    "工程建设": ("516950", "基建ETF"), "水泥建材": ("516950", "基建ETF"),
    "钢铁行业": ("516950", "基建ETF"), "煤炭行业": ("515220", "煤炭ETF"),
    "有色金属": ("512400", "有色金属ETF"), "小金属": ("512400", "有色金属ETF"),
    "房地产开发": ("512200", "房地产ETF"), "房地产服务": ("512200", "房地产ETF"),
}
_DEFAULT_ETF = ("510300", "沪深300ETF")


_EM_HDR = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}


def _fetch_sectors():
    """行业板块涨幅榜（新浪行业 → 东财 push2 → akshare 行业/概念）。"""
    # 1) 新浪行业板块（快，几乎不限流）
    try:
        import akshare as ak
        df = ak.stock_sector_spot(indicator="新浪行业")
        rows = []
        for _, r in df.iterrows():
            rows.append({
                "name": str(r.get("板块", "") or ""),
                "pct": _num(r.get("涨跌幅")),
                "up": 0, "dn": 0,
                "lead": str(r.get("股票名称", "") or ""),
                "lead_pct": _num(r.get("个股-涨跌幅")),
                "turn": _num(r.get("总成交额")) / 1e8,
            })
        rows = [x for x in rows if x["name"]]
        if rows:
            rows.sort(key=lambda x: x["pct"], reverse=True)
            return rows
    except Exception:
        pass

    # 2) 东财 push2 clist
    try:
        import requests
        r = requests.get(
            "https://push2.eastmoney.com/api/qt/clist/get",
            params={"pn": 1, "pz": 100, "po": 1, "np": 1, "fltt": 2,
                    "invt": 2, "fid": "f3", "fs": "m:90+t:2",
                    "fields": "f12,f14,f3,f104,f105,f128,f136,f140"},
            headers=_EM_HDR, timeout=8)
        diff = ((r.json() or {}).get("data") or {}).get("diff") or []
        if isinstance(diff, dict):
            diff = list(diff.values())
        rows = []
        for it in diff:
            try:
                rows.append({
                    "name": str(it.get("f14", "") or ""),
                    "pct": _num(it.get("f3")),
                    "up": int(_num(it.get("f104"))),
                    "dn": int(_num(it.get("f105"))),
                    "lead": str(it.get("f128", "") or ""),
                    "lead_pct": _num(it.get("f136")),
                    "turn": 0.0,
                })
            except Exception:
                continue
        rows = [x for x in rows if x["name"]]
        if rows:
            rows.sort(key=lambda x: x["pct"], reverse=True)
            return rows
    except Exception:
        pass

    # 3) akshare 东财行业 → 概念
    for fn in ("stock_board_industry_name_em", "stock_board_concept_name_em"):
        try:
            import akshare as ak
            df = getattr(ak, fn)()
            rows = []
            for _, r in df.iterrows():
                try:
                    rows.append({
                        "name": str(r.get("板块名称", "")),
                        "pct": _num(r.get("涨跌幅")),
                        "up": int(_num(r.get("上涨家数"))),
                        "dn": int(_num(r.get("下跌家数"))),
                        "lead": str(r.get("领涨股票", "") or ""),
                        "lead_pct": _num(r.get("领涨股票-涨跌幅")),
                        "turn": _num(r.get("换手率")),
                    })
                except Exception:
                    continue
            rows = [x for x in rows if x["name"]]
            if rows:
                rows.sort(key=lambda x: x["pct"], reverse=True)
                return rows
        except Exception:
            continue
    return []


def _etf_for(name):
    """行业名 → 代表 ETF（模糊匹配，未命中回落沪深300ETF）。"""
    nm = str(name or "")
    for k, v in _SECTOR_ETF.items():
        if k in nm or nm in k:
            return v
    return _DEFAULT_ETF


# ══════════════════════════════════════════════════════════════
# 存档：每个交易日一份 JSON（当日只算一次，之后直接读库存）
# ══════════════════════════════════════════════════════════════
_TD_CACHE = {"ts": 0.0, "td": None}


def latest_trade_date():
    """最新交易日（进程内缓存 10 分钟）

    原实现走 akshare 拉指数日线，网络不通时会重试 + sleep（实测卡 6 秒），
    导致点开「操盘计划」要等很久。现改为：新浪快接口 → 本地存档 → 最近工作日。
    """
    now = time.time()
    if _TD_CACHE["td"] and now - _TD_CACHE["ts"] < 600:
        return _TD_CACHE["td"]
    try:                                   # ① 新浪指数日线（约 0.2s）
        try:
            from quant.live_sources import fetch_kline as _sina_kline
        except ImportError:
            from src.quant.live_sources import fetch_kline as _sina_kline
        _rows = _sina_kline("sh000001", 240, 5)
        if _rows:
            _td = str(_rows[-1]["day"])[:10]
            _TD_CACHE.update(ts=now, td=_td)
            return _td
    except Exception:
        pass
    try:                                   # ② 本地存档日期
        _a = list_archives()
        if _a:
            _TD_CACHE.update(ts=now, td=_a[-1])
            return _a[-1]
    except Exception:
        pass
    d = datetime.now()                     # ③ 最近工作日
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def _arch_path(date_str):
    return os.path.join(_ARCH_DIR, f"{str(date_str)[:10]}.json")


def list_archives():
    """已存档的交易日（升序）。"""
    try:
        if not os.path.isdir(_ARCH_DIR):
            return []
        return sorted(f[:-5] for f in os.listdir(_ARCH_DIR)
                      if f.endswith(".json") and len(f) == 15)
    except Exception:
        return []


def load_archive(date_str):
    try:
        with open(_arch_path(date_str), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def to_snapshot(d):
    """把采集结果转成可 JSON 化快照（保留画图所需的全部序列）。"""
    df = d.get("kline")
    recs = []
    try:
        if df is not None and len(df):
            for _, r in df.iterrows():
                recs.append({
                    "date": str(r["date"])[:10],
                    "open": _num(r.get("open")),
                    "high": _num(r.get("high")),
                    "low": _num(r.get("low")),
                    "close": _num(r.get("close")),
                    "volume": _num(r.get("volume")),
                })
    except Exception:
        recs = []
    sent = d.get("sent") or {}
    return {
        "trade_date": str(d.get("trade_date") or "")[:10],
        "calc_time": d["ts"].strftime("%Y-%m-%d %H:%M:%S"),
        "sent": {"breadth": sent.get("breadth") or {},
                 "hot": sent.get("hot") or []},
        "pool": [{k: r.get(k) for k in ("date", "above_pct", "avg_bias",
                                        "dn5", "up5")}
                 for r in (d.get("pool") or [])],
        "kline": recs,
        "analog": d.get("analog"),
        "sectors": d.get("sectors") or [],
        "fund": d.get("fund") or [],
        "err": d.get("err") or [],
    }


def save_archive(d):
    snap = to_snapshot(d)
    td = snap.get("trade_date") or datetime.now().strftime("%Y-%m-%d")
    if not td:
        return None
    try:
        os.makedirs(_ARCH_DIR, exist_ok=True)
        with open(_arch_path(td), "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False)
        return td
    except Exception as e:
        print(f"[操盘计划] 存档失败: {e}")
        return None


def from_snapshot(snap):
    """快照 → 渲染所需的 d 结构。"""
    import pandas as pd
    df = None
    if snap.get("kline"):
        df = pd.DataFrame(snap["kline"])
    sent = snap.get("sent") or {}
    return {"sent": {"breadth": sent.get("breadth") or {},
                     "hot": sent.get("hot") or []},
            "pool": snap.get("pool") or [],
            "kline": df,
            "analog": snap.get("analog"),
            "sectors": snap.get("sectors") or [],
            "fund": snap.get("fund") or [],
            "err": snap.get("err") or [],
            "trade_date": snap.get("trade_date"),
            "ts": datetime.now()}


# ══════════════════════════════════════════════════════════════
# 数据采集（后台线程执行，全部走项目现有模块）
# ══════════════════════════════════════════════════════════════
def _collect() -> dict:
    out = {"err": [], "sent": None, "pool": [], "kline": None,
           "analog": None, "sectors": [], "ts": datetime.now()}

    # 1) 全市场情绪 / 涨跌家数 / 涨停家数
    try:
        try:
            from ui.tab_emotion import load_data as _load_sent
        except Exception:
            from src.ui.tab_emotion import load_data as _load_sent
        out["sent"] = _load_sent() or {}
    except Exception as e:
        out["err"].append(f"情绪数据: {e}")

    # 2) 沪深300 成分 6060 广度 / 平均乖离（按日）
    try:
        try:
            from ui.tab_6060 import get_pool_daily
        except Exception:
            from src.ui.tab_6060 import get_pool_daily
        out["pool"] = get_pool_daily("沪深300") or []
    except Exception as e:
        out["err"].append(f"6060 广度: {e}")

    # 3) 上证指数日线（奇迹日 / 超跌日信号）
    try:
        try:
            from ui.tab_index_pattern import fetch_kline
        except Exception:
            from src.ui.tab_index_pattern import fetch_kline
        df = fetch_kline("000001", kind="index", days=200)
        try:      # 盘中日线缺当日 → 用实时行情补一根「今日」bar
            try:
                from ui.tab_index_pattern import patch_today_daily
            except Exception:
                from src.ui.tab_index_pattern import patch_today_daily
            df = patch_today_daily(df, "sh000001")
        except Exception as e:  # noqa: BLE001
            print(f"[今日计划] 补今日bar失败: {e}", flush=True)
        out["kline"] = df
        if df is not None and len(df):
            out["trade_date"] = str(df["date"].iloc[-1])[:10]
    except Exception as e:
        out["err"].append(f"指数日线: {e}")

    # 4) 上证 30 分钟类比（择时）
    try:
        try:
            from ui.tab_stock_analog import index_intraday_analog
        except Exception:
            from src.ui.tab_stock_analog import index_intraday_analog
        out["analog"] = index_intraday_analog(top_k=10, scale=30)
    except Exception as e:
        out["err"].append(f"分时类比: {e}")

    # 5) 行业板块强弱 + 领涨股
    try:
        out["sectors"] = _fetch_sectors()
        if not out["sectors"]:
            out["err"].append("板块行情: 全部数据源无返回")
    except Exception as e:
        out["err"].append(f"板块行情: {e}")

    # 6) 杠杆资金：上交所融资余额（近 30 个交易日）
    try:
        import akshare as ak
        _end = datetime.now().strftime("%Y%m%d")
        _start = (datetime.now() - timedelta(days=70)).strftime("%Y%m%d")
        dfm = ak.stock_margin_sse(start_date=_start, end_date=_end)
        rows = []
        for _, r in dfm.iterrows():
            try:
                d = str(r.get("信用交易日期"))
                d = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
                rows.append({"date": d,
                             "bal": _num(r.get("融资余额")) / 1e8,
                             "buy": _num(r.get("融资买入额")) / 1e8})
            except Exception:
                continue
        rows.sort(key=lambda x: x["date"])
        out["fund"] = rows[-30:]
        if not out["fund"]:
            out["err"].append("融资余额: 无数据")
    except Exception as e:
        out["err"].append(f"融资余额: {e}")

    if not out.get("trade_date"):
        out["trade_date"] = latest_trade_date()
    return out


# ══════════════════════════════════════════════════════════════
# 分析：信号 / 明日倾向 / 仓位 / 选股 / 择时
# ══════════════════════════════════════════════════════════════
def _num(v, d=0.0):
    try:
        f = float(v)
        return d if f != f else f
    except Exception:
        return d


def _pool_series(pool):
    """6060 行 → 按日期升序的三个序列 (dates, above%, avg_bias%)"""
    rows = []
    for r in (pool or []):
        try:
            rows.append((str(r.get("date"))[:10],
                          _num(r.get("above_pct")),
                          _num(r.get("avg_bias"))))
        except Exception:
            continue
    rows.sort(key=lambda x: x[0])
    return rows


def _z_last(vals, window=60):
    """最后一个值相对最近 window 的 z 分数"""
    arr = [v for v in vals[-window:] if v == v]
    if len(arr) < 10:
        return 0.0
    mu = float(np.mean(arr))
    sd = float(np.std(arr)) or 1e-6
    return (arr[-1] - mu) / sd


def _signals(kline, pool):
    """在指数日线上标注「奇迹日」「超跌日」，并统计信号后的表现。

    奇迹日（主流量化共识）：
      当日涨幅 > 1.0% + 量比 > 1.2 + 收盘站上 MA2 与 MA5 + 6060 广度环比抬升 > 5pct
      且前 3 日累计跌幅 <= -1.5%（即先超跌，再放量反包）
    超跌日（冰点）：
      连续下跌 >= 3 天 + 6060 广度 <= 35% + 平均乖离 z <= -1.2
    """
    res = {"ok": False, "df": None, "miracle": [], "ice": [],
           "miracle_stats": None, "ice_stats": None, "streak": 0}
    if kline is None or len(kline) < 40:
        return res
    try:
        df = kline.copy().reset_index(drop=True)
        df["date"] = df["date"].astype(str).str[:10]
        close = df["close"].astype(float)
        vol = df["volume"].astype(float) if "volume" in df.columns else None
        df["pct"] = close.pct_change() * 100
        df["ma2"] = close.rolling(2).mean()
        df["ma5"] = close.rolling(5).mean()
        if vol is not None:
            df["vr"] = vol / vol.rolling(5).mean().shift(1)
        else:
            df["vr"] = 1.0

        ps = _pool_series(pool)
        bmap = {d: (a, b) for d, a, b in ps}
        df["above"] = [bmap.get(d, (np.nan, np.nan))[0] for d in df["date"]]
        df["bias"] = [bmap.get(d, (np.nan, np.nan))[1] for d in df["date"]]
        df["above_d"] = df["above"].diff()

        # 连续下跌 / 连续上涨天数
        streak = [0] * len(df)
        upstreak = [0] * len(df)
        for i in range(1, len(df)):
            streak[i] = streak[i - 1] + 1 if df["pct"].iloc[i] < 0 else 0
            upstreak[i] = upstreak[i - 1] + 1 if df["pct"].iloc[i] > 0 else 0
        df["dn_streak"] = streak
        df["up_streak"] = upstreak
        res["streak"] = int(streak[-1]) if streak else 0
        res["up_streak"] = int(upstreak[-1]) if upstreak else 0

        # 乖离滚动 z
        b = df["bias"].astype(float)
        mu = b.rolling(60, min_periods=20).mean()
        sd = b.rolling(60, min_periods=20).std().replace(0, np.nan)
        df["bz"] = (b - mu) / sd

        prev3 = close.shift(1) / close.shift(4) - 1
        prev5 = close.shift(1) / close.shift(6) - 1
        df["ret3"] = prev3 * 100
        df["ret5"] = prev5 * 100

        # 奇迹日: 放量反包 + 广度急抬 + 前置超跌(3日≤-1% 或 5日≤-2.5%)
        df["miracle"] = ((df["pct"] > 1.0) & (df["vr"] > 1.15)
                         & (close > df["ma2"]) & (close > df["ma5"])
                         & (df["above_d"] > 5)
                         & ((df["ret3"] <= -1.0) | (df["ret5"] <= -2.5)))
        df["ice"] = ((df["dn_streak"] >= 3) & (df["above"] <= 35)
                     & (df["bz"] <= -1.2))

        fwd = {}
        for k in (1, 3, 5):
            fwd[k] = (close.shift(-k) / close - 1) * 100

        def _stat(mask):
            idx = [i for i, v in enumerate(mask) if bool(v)]
            if not idx:
                return {"n": 0}
            out = {"n": len(idx), "dates": [df["date"].iloc[i] for i in idx[-6:]]}
            for k in (1, 3, 5):
                vals = [fwd[k].iloc[i] for i in idx
                        if i + k < len(df) and fwd[k].iloc[i] == fwd[k].iloc[i]]
                out[f"avg{k}"] = round(float(np.mean(vals)), 2) if vals else None
                out[f"win{k}"] = (round(sum(1 for v in vals if v > 0) / len(vals) * 100)
                                  if vals else None)
            return out

        res.update({
            "ok": True, "df": df,
            "miracle": df[df["miracle"]]["date"].tolist()[-12:],
            "ice": df[df["ice"]]["date"].tolist()[-12:],
            "miracle_stats": _stat(df["miracle"]),
            "ice_stats": _stat(df["ice"]),
            "today_miracle": bool(df["miracle"].iloc[-1]),
            "today_ice": bool(df["ice"].iloc[-1]),
        })
    except Exception as e:
        res["err"] = str(e)
    return res


def _tomorrow(sent, pool, sig, analog):
    """明日倾向打分：>10 偏多 / <-10 偏空 / 其余震荡。同时给出理由。"""
    score, why = 0.0, []
    br = ((sent or {}).get("breadth") or {}) if sent else {}
    if br:
        s = _num(br.get("score"), 50)
        score += (s - 50) / 50 * 28
        why.append(f"情绪{s:.0f}分({br.get('step', '')})")
        up, dn = _num(br.get("up")), _num(br.get("down"))
        if up + dn > 0:
            ratio = up / (up + dn)
            score += (ratio - 0.5) * 2 * 22
            why.append(f"涨跌{int(up)}/{int(dn)}")
        lu, ld = _num(br.get("limit_up")), _num(br.get("limit_dn"))
        score += min(8.0, lu * 0.6) - min(8.0, ld * 1.2)
        if lu or ld:
            why.append(f"涨停{int(lu)}/跌停{int(ld)}")

    ps = _pool_series(pool)
    if ps:
        bz = _z_last([x[2] for x in ps])
        score += -bz * 13          # 超跌 → 反弹概率高
        why.append(f"乖离z={bz:+.2f}")
        ab = ps[-1][1]
        score += (50 - ab) / 50 * 10
        why.append(f"广度{ab:.0f}%")

    if sig.get("ok"):
        if sig.get("today_miracle"):
            score += 18
            why.append("今日奇迹日")
        if sig.get("today_ice"):
            score += 10
            why.append("今日冰点")
        st = sig.get("streak") or 0
        if st >= 3:
            score += 8
            why.append(f"连跌{st}天")
        ust = sig.get("up_streak") or 0
        if ust >= 3:
            score -= 6
            why.append(f"连涨{ust}天")

    if analog:
        try:
            pc = analog.get("pred_close")
            if pc is not None:
                score += max(-12.0, min(12.0, pc * 3))
                why.append(f"类比收盘{pc:+.2f}%")
        except Exception:
            pass

    score = max(-60.0, min(60.0, score))
    if score >= 10:
        bias = "偏多"
    elif score <= -10:
        bias = "偏空"
    else:
        bias = "震荡"
    return {"score": round(score, 1), "bias": bias, "why": why}


def _position(sent, pool, sig, tom):
    """建议仓位（0~80%）+ 分档理由。"""
    br = ((sent or {}).get("breadth") or {}) if sent else {}
    s = _num(br.get("score"), 50)
    # 情绪分 → 基础仓位（冰点低吸档、高潮降档）
    if s < 25:
        base, tag = 0.25, "冰点期：只做超跌冰点修复，轻仓试错"
    elif s < 40:
        base, tag = 0.35, "退潮末期：修复初期，可小仓埋伏"
    elif s < 55:
        base, tag = 0.45, "分歧期：半仓以内，做强势板块"
    elif s < 70:
        base, tag = 0.60, "发酵期：主线明确，可加到六成"
    elif s < 85:
        base, tag = 0.70, "高潮期：持股为主，不追高"
    else:
        base, tag = 0.40, "过热期：防退潮，主动降仓"

    why = [f"情绪{s:.0f}分 → 基础{base*100:.0f}%"]

    ps = _pool_series(pool)
    bz = 0.0
    if ps:
        ab = ps[-1][1]
        bz = _z_last([x[2] for x in ps])
        if ab >= 60:
            base += 0.08; why.append(f"广度{ab:.0f}% 强(+8%)")
        elif ab <= 35:
            base -= 0.05; why.append(f"广度{ab:.0f}% 弱(-5%)")
        if bz <= -1.5:
            base += 0.08; why.append(f"乖离z={bz:+.1f} 超跌(+8%)")
        elif bz >= 1.5:
            base -= 0.15; why.append(f"乖离z={bz:+.1f} 过热(-15%)")

    if tom["bias"] == "偏空":
        base -= 0.20; why.append("明日偏空 → 主动降 20%")
    elif tom["bias"] == "偏多":
        base += 0.05; why.append("明日偏多 → 加 5%")

    if sig.get("ok"):
        st = sig.get("streak") or 0
        if sig.get("today_miracle"):
            base += 0.10; why.append("奇迹日放量反包(+10%)")
        if st >= 3 and _num(br.get("score"), 50) < 40:
            base += 0.05; why.append(f"连跌{st}天 + 冰点(+5%)")
        ust = sig.get("up_streak") or 0
        if ust >= 3 and bz >= 1.0:
            base -= 0.10; why.append(f"连涨{ust}天 + 乖离高位 → 只减不加(-10%)")

    base = max(0.0, min(0.80, base))
    # 分档可执行
    if tom["bias"] == "偏空" and base < 0.20:
        action = "不新开仓；已有仓位逢反弹减" 
    elif base >= 0.60:
        action = f"可用仓位 {base*100:.0f}%，分批：先 {base*50:.0f}% 试仓，确认后补足"
    elif base >= 0.30:
        action = f"可用仓位 {base*100:.0f}%，一次不超过 2 只票，单票 ≤ 15%"
    else:
        action = f"可用仓位 {base*100:.0f}%，只做冰点修复/超跌黑马，试错为主"
    return {"pct": round(base * 100), "tag": tag, "why": why, "action": action}


def _pick(sent, pool, sig, sectors, tom):
    """选股方向：强势板块 + 对应 ETF + 板块龙头；冰点期切逆势黑马。"""
    br = ((sent or {}).get("breadth") or {}) if sent else {}
    emo = _num(br.get("score"), 50)
    ps = _pool_series(pool)
    ab = ps[-1][1] if ps else 50
    ice_mode = (emo < 30) or (ab <= 32) or bool(sig.get("today_ice")) \
        or (sig.get("streak") or 0) >= 3

    picks = []
    if sectors:
        if ice_mode:
            # 冰点修复：逆势翻红 + 上涨家数占优的板块（抗跌主线）
            cand = [s for s in sectors if s["pct"] > 0.3 and s["name"]]
            cand.sort(key=lambda x: (x["pct"] + x["lead_pct"] * 0.5), reverse=True)
            for s in cand[:3]:
                etf = _etf_for(s["name"])
                picks.append({"name": s["name"], "pct": s["pct"],
                              "lead": s["lead"], "lead_pct": s["lead_pct"],
                              "etf": etf, "why": "逆势翻红·冰点修复"})
        else:
            for s in sectors[:3]:
                etf = _etf_for(s["name"])
                strength = s["pct"] + (s["up"] - s["dn"]) * 0.02
                picks.append({"name": s["name"], "pct": s["pct"],
                              "lead": s["lead"], "lead_pct": s["lead_pct"],
                              "etf": etf,
                              "why": f"强度{strength:.1f}·涨{s['up']}跌{s['dn']}"})

    hot = ((sent or {}).get("hot") or []) if sent else []
    hot_top = sorted(hot, key=lambda x: -_num(x.get("pct")))[:6]

    mode = "冰点修复·逆势黑马" if ice_mode else "强势主线跟随"
    tips = []
    if ice_mode:
        tips.append("市场处于冰点/连跌，优先「先跌透 + 今日翻红 + 放量」的逆势品种，"
                    "仓位减半，只做首板/二板回踩")
    else:
        tips.append("只做当日主线板块内的龙头与中军，不追高位补涨，分歧日低吸不追板")
    if tom["bias"] == "偏空":
        tips.append("明日偏空 → 只卖不买（除非盘中跌幅 > 1.5% 且出现冰点修复信号）")
    return {"ice": ice_mode, "mode": mode, "picks": picks,
            "hot": hot_top, "tips": tips}


def _timing(analog, tom, pos):
    """择时：用 30 分钟类比的高低点分布给买卖时点。"""
    out = {"ok": False, "hi": [], "lo": [], "signals": [], "tips": [],
           "match": None, "t_success": None, "pred_close": None}
    if not analog:
        out["tips"].append("分时类比数据缺失（可能非交易时段/网络受限），按昨收附近高抛低吸")
        return out
    out["ok"] = True
    out["hi"] = analog.get("hi_top") or []
    out["lo"] = analog.get("lo_top") or []
    out["signals"] = analog.get("signals") or []
    out["match"] = analog.get("match")
    out["t_success"] = analog.get("t_success")
    out["pred_close"] = analog.get("pred_close")

    lo_slot = out["lo"][0][0] if out["lo"] else "10:00"
    hi_slot = out["hi"][0][0] if out["hi"] else "14:30"
    if tom["bias"] == "偏空":
        out["tips"].append(f"明日偏空：今日以「{hi_slot} 前后减仓」为主，不新开仓")
        out["tips"].append(
            f"若盘中急跌到 {lo_slot} 附近且广度翻红，"
            f"可用 {max(0, int(pos.get('pct', 0)) - 10)}% 做冰点反抽")
    else:
        out["tips"].append(f"低吸窗口：{lo_slot} 前后（历史最低点最常出现），分批买入")
        out["tips"].append(f"高抛窗口：{hi_slot} 前后（历史最高点最常出现），到点位减仓")
    if out["signals"]:
        s = out["signals"][:3]
        out["tips"].append("类比均线穿越：" + "、".join(f"{a}{b}" for a, b in s))
    if out["t_success"] is not None:
        out["tips"].append(f"类比日「先低后高」占比 {out['t_success']}%"
                           f"（≥50% 才适合日内低吸高抛）")
    return out


# ══════════════════════════════════════════════════════════════
# 弹窗
# ══════════════════════════════════════════════════════════════
def _remember_pick(win, tree):
    """记录最近一次点击选中的股票，避免多个表格都有选中行时取错。"""
    import re as _re
    try:
        sel = tree.selection()
        if not sel:
            return
        vals = [str(v) for v in (tree.item(sel[0], "values") or ())]
        code = next((v for v in vals if _re.fullmatch(r"\d{6}", v)), None)
        if not code:
            return
        nm = next((v for v in vals
                   if v != code and not _re.fullmatch(r"[\d.%+\-]+", v)), "")
        win._last_pick_stock = (code, nm)
    except Exception:
        pass


def _hook_pick_tracking(win):
    """给窗口内所有表格挂跟踪：记住用户最后点的那只票。"""
    def _walk(w):
        for c in w.winfo_children():
            yield c
            yield from _walk(c)

    for c in _walk(win):
        try:
            if "treeview" not in c.winfo_class().lower():
                continue
            if getattr(c, "_pick_hooked", False):
                continue
            c._pick_hooked = True
            c.bind("<<TreeviewSelect>>",
                   lambda e, t=c: _remember_pick(win, t), add="+")
        except Exception:
            continue


def _find_selected_stock(win):
    """在窗口内任意表格的选中行里找 6 位代码 → (code, name)"""
    import re as _re

    _hook_pick_tracking(win)
    last = getattr(win, "_last_pick_stock", None)
    if last and last[0]:
        return last

    def _walk(w):
        for c in w.winfo_children():
            yield c
            yield from _walk(c)

    for c in _walk(win):
        try:
            if "treeview" not in c.winfo_class().lower():
                continue
            sel = c.selection()
        except Exception:
            continue
        for it in sel:
            vals = [str(v) for v in (c.item(it, "values") or ())]
            code = next((v for v in vals if _re.fullmatch(r"\d{6}", v)), None)
            if not code:
                continue
            nm = next((v for v in vals
                       if v != code and not _re.fullmatch(r"[\d.%+\-]+", v)),
                      "")
            return code, nm
    return None, ""


def show_caopan_plan(root, app=None):
    """打开「🎯 操盘计划」窗口。"""
    import matplotlib
    matplotlib.rcParams["font.sans-serif"] = [
        "PingFang SC", "Heiti SC", "Arial Unicode MS", "SimHei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

    win = tk.Toplevel(root)
    win.title("🎯 今日操盘计划")
    win.geometry("1360x1000")
    win.configure(bg=_BG)

    # ── 顶栏 ──
    top = tk.Frame(win, bg=_PANEL, height=44)
    top.pack(fill=tk.X); top.pack_propagate(False)
    tk.Label(top, text="🎯 今日操盘计划", bg=_PANEL, fg=_GOLD,
             font=("", 15, "bold")).pack(side=tk.LEFT, padx=12)
    _date_lbl = tk.Label(top, text=datetime.now().strftime("%Y-%m-%d %H:%M"),
                         bg=_PANEL, fg=_DIM, font=("", 10))
    _date_lbl.pack(side=tk.LEFT, padx=6)
    _status = tk.Label(top, text="⏳ 正在拉取情绪/广度/类比数据…",
                       bg=_PANEL, fg=_DIM, font=("", 10))
    _status.pack(side=tk.RIGHT, padx=12)

    # 🕘 历史存档下拉（回溯查看任意交易日的计划）
    _hist = ttk.Combobox(top, width=13, state="readonly",
                         values=list_archives()[::-1], font=("", 10))
    _hist.pack(side=tk.RIGHT, padx=4)
    tk.Label(top, text="🕘 历史存档", bg=_PANEL, fg=_DIM,
             font=("", 10)).pack(side=tk.RIGHT, padx=(8, 2))

    def _reload(force=False):
        """force=False: 当日已算过就读存档；force=True: 强制重算。"""
        _status.config(text="⏳ 检查当日存档…" if not force else "⏳ 重新计算…",
                       fg=_DIM)
        threading.Thread(target=_worker, args=(force,), daemon=True).start()

    # ⏰ 跟随「指数形态」每 3 分钟自动刷新，同步重算今日计划各数据
    #    （仓位/选股/择时卡片 + 四张图 + 气候情绪/主线妖股等联动页）
    try:
        try:
            from ui.tab_index_pattern import register_today_plan_refresh
        except Exception:
            from src.ui.tab_index_pattern import register_today_plan_refresh

        _auto_plan_last = {"t": 0.0}

        def _auto_refresh_plan():
            if not win.winfo_exists():
                return False
            now = time.time()
            if now - _auto_plan_last["t"] < 150:   # 防抖：同一轮只算一次
                return True
            _auto_plan_last["t"] = now
            print("[今日计划] ⏰ 3分钟联动刷新（重算仓位/选股/择时）", flush=True)
            _reload(True)
            return True

        register_today_plan_refresh(_auto_refresh_plan)
    except Exception as _e_plan:  # noqa: BLE001
        print(f"[今日计划] 自动刷新注册失败: {_e_plan}", flush=True)

    tk.Button(top, text="🔄 重算", command=lambda: _reload(True), bg=_CARD,
              fg=_GOLD, relief="flat", font=("", 10),
              padx=10).pack(side=tk.RIGHT, padx=6)
    _log_btn = tk.Button(top, text="📝 操盘计划日志", bg=_CARD, fg=_CYAN,
                         relief="flat", font=("", 10), padx=10)
    _log_btn.pack(side=tk.RIGHT, padx=6)

    def _open_hf_caopan():
        """⚡ 高频参与度：分析当前 Tab 里选中的个股"""
        code, nm = _find_selected_stock(win)
        try:
            from ui.hf_participation import show_hf_participation
        except Exception:
            from src.ui.hf_participation import show_hf_participation
        show_hf_participation(win, [], mode="caopan", focus=code,
                              name=nm or "", app=app)

    tk.Button(top, text="⚡ 高频参与度", bg="#00695C", fg="white", relief="flat",
              font=("", 10, "bold"), padx=10,
              command=_open_hf_caopan).pack(side=tk.RIGHT, padx=6)

    # 🚀 一键主线妖股（在高频参与度左边）：主线+妖股 资讯采集 → 最新资讯分析
    #    → 思维导图 / 多维图 / 综合判断 全部更新，旁边实时显示进度
    _one_status = tk.Label(top, text="", bg=_PANEL, fg=_DIM, font=("", 10),
                           anchor="e")
    _one_status.pack(side=tk.RIGHT, padx=(2, 4))
    _one_btn = tk.Button(top, text="🚀 一键主线妖股", bg="#4527A0", fg="white",
                         relief="flat", font=("", 10, "bold"), padx=10,
                         command=lambda: _one_click())
    _one_btn.pack(side=tk.RIGHT, padx=6)

    def _open_hist():
        """📚 历史数据：增删改 / 看综合图 / 对比分析 / MCP"""
        try:
            try:
                from ui.yaogu_history import show_history_dialog
            except ImportError:
                from src.ui.yaogu_history import show_history_dialog
            show_history_dialog(win, app=app)
        except Exception as e:  # noqa: BLE001
            print(f"[历史数据] 打开失败: {e}", flush=True)

    tk.Button(top, text="📚 历史数据", bg="#37474F", fg="white", relief="flat",
              font=("", 10, "bold"), padx=10,
              command=_open_hist).pack(side=tk.RIGHT, padx=6)

    def _open_stock_wheel():
        """🎡 方向盘：对下方列表里选中的个股打开方向盘弹窗。"""
        code, nm = _find_selected_stock(win)
        if not code:
            _status.config(text="⚠ 先在下方列表选中一只股票，再点「🎡 方向盘」",
                           fg=_ORANGE)
            return
        label = f"{nm or ''} {code}".strip()
        try:
            try:
                from ui.steering_cockpit import open_stock_wheel
            except ImportError:
                from src.ui.steering_cockpit import open_stock_wheel
            open_stock_wheel(win, label)
            _status.config(text=f"🎡 已打开 {label} 的方向盘", fg=_GREEN)
        except Exception as e:  # noqa: BLE001
            _status.config(text=f"⚠ 方向盘打开失败：{e}", fg=_RED)
            print(f"[操盘计划] 方向盘弹窗失败: {e}", flush=True)

    tk.Button(top, text="🎡 方向盘", bg="#1b3a5c", fg=_CYAN, relief="flat",
              font=("", 10, "bold"), padx=10,
              command=_open_stock_wheel).pack(side=tk.RIGHT, padx=6)

    def _one_click():          # 兜底：Tab 构建成功后替换为真正的实现
        return

    # 先把窗口与顶栏画出来，避免后续构建 Tab 时用户看到「点了没反应」
    try:
        win.update_idletasks()
        win.deiconify()
        win.lift()
    except Exception:
        pass

    # ── 标签页：今日计划 + 气象/统计/祖训/驾驶舱 ──
    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))
    tab_plan = tk.Frame(nb, bg=_BG)
    nb.add(tab_plan, text="🎯 今日计划")

    # ── 三张决策卡 ──
    cards = tk.Frame(tab_plan, bg=_BG)
    cards.pack(fill=tk.X, padx=8, pady=6)
    for i in range(3):
        cards.columnconfigure(i, weight=1, uniform="c")
    _card_widgets = []
    for i, (title, color) in enumerate((("💰 仓位", _GREEN),
                                        ("🎯 选股方向", _BLUE),
                                        ("⏱ 择时", _ORANGE))):
        lf = tk.LabelFrame(cards, text=title, bg=_PANEL, fg=color,
                           font=("", 11, "bold"), bd=1, relief="solid")
        lf.grid(row=0, column=i, sticky="nsew", padx=4, pady=2)
        txt = tk.Text(lf, height=12, bg=_PANEL, fg=_FG, bd=0,
                      font=("", 12), wrap="word", padx=8, pady=6,
                      insertwidth=0, cursor="arrow")
        txt.pack(fill=tk.BOTH, expand=True)
        # 内容超出可滚动
        def _wheel(e, _w=txt):
            _w.yview_scroll(-1 if e.delta > 0 else 1, "units")
            return "break"
        txt.bind("<MouseWheel>", _wheel)
        # 🆕 分色标签（白字统一加大 2 号: 10 → 12）
        txt.tag_configure("h1", font=("", 22, "bold"), foreground=_GOLD)
        txt.tag_configure("h2", font=("", 13, "bold"), foreground=_CYAN)
        txt.tag_configure("warn", font=("", 12, "bold"), foreground=_ORANGE)
        txt.tag_configure("k", font=("", 12), foreground=_FG)
        txt.tag_configure("dim", font=("", 11), foreground=_DIM)
        txt.tag_configure("up", font=("", 12, "bold"), foreground=_RED)
        txt.tag_configure("dn", font=("", 12, "bold"), foreground=_GREEN)
        txt.tag_configure("gold", font=("", 12, "bold"), foreground=_GOLD)
        txt.tag_configure("blue", font=("", 12), foreground=_BLUE)
        txt.tag_configure("purple", font=("", 12), foreground=_PURPLE)
        txt.configure(state="disabled")
        _card_widgets.append(txt)

    # ── 图表区 2×2 ──
    chart_fr = tk.Frame(tab_plan, bg=_BG)
    chart_fr.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
    fig = Figure(figsize=(13, 7.6), dpi=96, facecolor=_BG)
    canvas = FigureCanvasTkAgg(fig, master=chart_fr)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    # ── 底部流程说明 ──
    flow_fr = tk.LabelFrame(tab_plan, text="📋 主流量化操盘流程（按顺序执行）",
                            bg=_PANEL, fg=_GOLD, font=("", 10, "bold"))
    flow_fr.pack(fill=tk.X, padx=8, pady=(0, 8))
    flow_txt = tk.Text(flow_fr, height=7, bg=_PANEL, fg=_FG, bd=0,
                       font=("", 12), wrap="word", padx=8, pady=4)
    flow_txt.pack(fill=tk.X)
    flow_txt.insert("1.0", _FLOW_TEXT)
    flow_txt.configure(state="disabled")

    # ── 另外 5 个 Tab：气候情绪 / 主线妖股 / A股祖训 / 量化参考 / 全市场驾驶舱 ──
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg as _FCA
    try:
        import ui.caopan_tabs as _ct
    except Exception:
        from src.ui.caopan_tabs import __name__ as _  # noqa: F401
        import importlib
        _ct = importlib.import_module("ui.caopan_tabs")

    def _mk_canvas(fig, master):
        c = _FCA(fig, master=master)
        return c

    _state = {"snap": None, "analysis": {}, "cockpit": None}

    def _cockpit_path(td):
        return os.path.join(_ARCH_DIR, f"cockpit_{td}.json")

    def _load_cockpit():
        try:
            td = (_state["snap"] or {}).get("trade_date") or latest_trade_date()
            with open(_cockpit_path(td), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    _state["cockpit"] = _load_cockpit()

    def _get_snap():
        return _state["snap"]

    def _get_analysis():
        return _state["analysis"]

    _t_draw = []
    _f_climate = _f_stats = _f_zx = _f_cock = None
    try:
        # 💰 仓位：建议总仓位 + 档位刻度 + 单笔计算器 + 回撤纪律（紧跟今日计划）
        try:
            import ui.caopan_tabs as _ct_pos
        except ImportError:
            from src.ui.caopan_tabs import __name__ as _  # noqa: F401
            import src.ui.caopan_tabs as _ct_pos
        _f_pos, _d_pos = _ct_pos.build_position_tab(nb, _get_analysis,
                                                    _get_snap, win)
        nb.add(_f_pos, text="💰 仓位")
        _t_draw.append(("仓位", _d_pos))
    except Exception as _e_pos:
        print(f"[操盘计划] 💰 仓位 Tab 构建失败: {_e_pos}", flush=True)

    try:
        _f_climate, _d_climate = _ct.build_climate_tab(nb, _get_snap, _mk_canvas)
        nb.add(_f_climate, text="🌦 气候情绪图")
        _t_draw.append(("气候情绪", _d_climate))
        _f_stats, _d_stats = _ct.build_mainline_tab(nb, _get_snap, _mk_canvas, win)
        nb.add(_f_stats, text="🐉 主线妖股")
        _t_draw.append(("主线妖股", _d_stats))
        _f_zx, _d_zx = _ct.build_zuxun_tab(nb, _get_snap, _mk_canvas, app=app)
        nb.add(_f_zx, text="📜 A股祖训")
        _t_draw.append(("祖训", _d_zx))
        _f_ref, _d_ref = _ct.build_quant_ref_tab(nb, _get_snap, _mk_canvas, win)
        nb.add(_f_ref, text="📚 量化参考")
        _t_draw.append(("量化参考", _d_ref))

        # ── 🏛 大基金 / 📈 指数形态（复用主界面模块，切到本页才构建）──
        _f_big = tk.Frame(nb, bg="#F5F7FA")
        nb.add(_f_big, text="🏛 大基金")
        _hint_big = tk.Label(_f_big, bg="#F5F7FA", fg="#546E7A",
                             font=("", 12),
                             text="🏛 大基金 · 机构 / 牛散 / 政策资金方向\n"
                                  "（切换到本页自动加载）")
        _hint_big.pack(pady=30)

        _f_ip = tk.Frame(nb, bg="#F8FAFC")
        # 指数形态固定放第 3 位（驾驶舱 insert(0) 后 → 驾舱/计划/指数形态/…）
        nb.insert(1, _f_ip, text="📈 指数形态")
        _hint_ip = tk.Label(_f_ip, bg="#F8FAFC", fg="#546E7A",
                            font=("", 12),
                            text="📈 指数日走势形态统计\n（切换到本页自动加载）")
        _hint_ip.pack(pady=30)

        # ── 📐 ENE 轨道交易工作台（原独立弹窗，内嵌到这里，切到本页才构建）──
        _f_ene = tk.Frame(nb, bg="#0f1620")
        nb.insert(2, _f_ene, text="📐 ENE 轨道")
        _hint_ene = tk.Label(_f_ene, bg="#0f1620", fg="#90A4AE",
                             font=("", 12),
                             text="📐 ENE 轨道交易工作台 · 观察池 + K线\n"
                                  "（切换到本页自动加载）")
        _hint_ene.pack(pady=30)

        # ── 🐉 妖股 / 🔥 主线 / 🧭 主线题材 / 🏆 获取强龙（内嵌，切到本页构建）──
        _f_yao = tk.Frame(nb, bg="#FAFAFA")
        nb.add(_f_yao, text="🐉 妖股")
        _hint_yao = tk.Label(_f_yao, bg="#FAFAFA", fg="#546E7A",
                             font=("", 12),
                             text="🐉 妖股扫描\n（切换到本页自动加载）")
        _hint_yao.pack(pady=30)

        _f_main = tk.Frame(nb, bg="#FFFFFF")
        nb.add(_f_main, text="🔥 主线")
        _hint_main = tk.Label(_f_main, bg="#FFFFFF", fg="#546E7A",
                              font=("", 12),
                              text="🔥 主线扫描（主线板块 + 成分股扫描）\n"
                                   "（切换到本页自动加载）")
        _hint_main.pack(pady=30)

        _f_theme = tk.Frame(nb, bg="#0f1620")
        nb.add(_f_theme, text="🧭 主线题材")
        _hint_theme = tk.Label(_f_theme, bg="#0f1620", fg="#90A4AE",
                               font=("", 12),
                               text="🧭 主线题材 · 八大主线工作台\n（切换到本页自动加载）")
        _hint_theme.pack(pady=30)

        _f_strong = tk.Frame(nb, bg="#FFFFFF")
        nb.add(_f_strong, text="🏆 获取强龙")
        _hint_strong = tk.Label(_f_strong, bg="#FFFFFF", fg="#546E7A",
                                font=("", 12),
                                text="🏆 获取强龙 · 四源打分选股\n（切换到本页自动加载）")
        _hint_strong.pack(pady=30)

        _lazy_done = set()

        def _lazy_build(which):
            if which in _lazy_done:
                return
            _lazy_done.add(which)
            if which == "big":
                _hint_big.config(text="⏳ 正在加载大基金数据…")
                _f_big.update_idletasks()
                try:
                    try:
                        from ui.tab_bigfund import build_bigfund_tab
                    except Exception:
                        from src.ui.tab_bigfund import build_bigfund_tab
                    build_bigfund_tab(_f_big, win)
                    _hint_big.destroy()
                except Exception as e:
                    _hint_big.config(text=f"大基金加载失败：{e}")
            elif which == "ip":
                _hint_ip.config(text="⏳ 正在加载指数形态（首次需拉取行情）…")
                _f_ip.update_idletasks()
                try:
                    try:
                        from ui.tab_index_pattern import \
                            show_index_pattern_analyzer
                    except Exception:
                        from src.ui.tab_index_pattern import \
                            show_index_pattern_analyzer
                    show_index_pattern_analyzer(win, parent_frame=_f_ip)
                    _hint_ip.destroy()
                except Exception as e:
                    _hint_ip.config(text=f"指数形态加载失败：{e}")
            elif which == "ene":
                _hint_ene.config(text="⏳ 正在加载 ENE 轨道工作台…")
                _f_ene.update_idletasks()
                try:
                    try:
                        from ui.ene_watch import show_ene_dialog
                    except Exception:
                        from src.ui.ene_watch import show_ene_dialog
                    show_ene_dialog(win, app, parent_frame=_f_ene)
                    _hint_ene.destroy()
                except Exception as e:
                    _hint_ene.config(text=f"ENE 加载失败：{e}")
            elif which == "yao":
                _hint_yao.config(text="⏳ 正在加载妖股扫描…")
                _f_yao.update_idletasks()
                try:
                    try:
                        from ui.yaogu_scan import open_yaogu_scan
                    except Exception:
                        from src.ui.yaogu_scan import open_yaogu_scan
                    open_yaogu_scan(win, "yaogu", embed=_f_yao)
                    _hint_yao.destroy()
                except Exception as e:
                    _hint_yao.config(text=f"妖股加载失败：{e}")
            elif which == "main":
                _hint_main.config(text="⏳ 正在加载主线扫描…")
                _f_main.update_idletasks()
                try:
                    try:
                        from ui.yaogu_scan import open_yaogu_scan
                    except Exception:
                        from src.ui.yaogu_scan import open_yaogu_scan
                    open_yaogu_scan(win, "mainline", embed=_f_main)
                    _hint_main.destroy()
                except Exception as e:
                    _hint_main.config(text=f"主线扫描加载失败：{e}")
            elif which == "theme":
                _hint_theme.config(text="⏳ 正在加载主线题材…")
                _f_theme.update_idletasks()
                try:
                    try:
                        from ui.mainline_themes import \
                            show_mainline_themes_dialog
                    except Exception:
                        from src.ui.mainline_themes import \
                            show_mainline_themes_dialog
                    show_mainline_themes_dialog(win, app, parent=_f_theme)
                    _hint_theme.destroy()
                except Exception as e:
                    _hint_theme.config(text=f"主线题材加载失败：{e}")
            elif which == "strong":
                _hint_strong.config(text="⏳ 正在加载获取强龙（读库存）…")
                _f_strong.update_idletasks()
                try:
                    app._show_strong(parent=_f_strong)
                    _hint_strong.destroy()
                except Exception as e:
                    _hint_strong.config(text=f"获取强龙加载失败：{e}")

        def _on_nb(_e=None):
            try:
                t = nb.tab(nb.select(), "text")
                if "板块轮动" in t:
                    _flow_boot()
                elif "大基金" in t:
                    _lazy_build("big")
                elif "指数形态" in t:
                    if "ip" in _lazy_done:
                        # 已构建：再次点 Tab 直接刷新当前子 Tab 数据
                        _fn = getattr(_f_ip, "_ip_refresh", None)
                        if callable(_fn):
                            try:
                                _fn()
                            except Exception:
                                pass
                    else:
                        _lazy_build("ip")
                elif "主线妖股" in t:
                    pass
                elif "ENE" in t:
                    _lazy_build("ene")
                elif "妖股" in t:
                    _lazy_build("yao")
                elif "主线题材" in t:
                    _lazy_build("theme")
                elif "主线" in t and "题材" not in t:
                    _lazy_build("main")
                elif "获取强龙" in t:
                    _lazy_build("strong")
            except Exception:
                pass

        nb.bind("<<NotebookTabChanged>>", _on_nb, add="+")

        # ══════════════════════════════════════════════════════════════
        # 🚀 一键主线妖股：主线 + 妖股 资讯采集 → 最新资讯分析
        #    → 思维导图 / 多维图 / 综合判断 全部更新（旁边显示进度）
        # ══════════════════════════════════════════════════════════════
        _one_state = {"busy": False, "phase": "", "api": None}

        def _one_set(txt, fg=None):
            try:
                _one_status.config(text=txt, fg=fg or _GOLD)
            except Exception:
                pass

        def _one_tick():
            """主线程轮询：把当前阶段 + 子页状态拼到按钮旁"""
            if not _one_state["busy"]:
                return
            msg = _one_state.get("phase") or ""
            ap = _one_state.get("api")
            if ap is not None:
                try:
                    st = str(ap["status"].get() or "")
                except Exception:
                    st = ""
                if st:
                    msg = f"{msg}｜{st}"
            _one_set(msg[:78])
            try:
                win.after(800, _one_tick)
            except Exception:
                pass

        def _one_wait(cond, timeout=900, step=0.6):
            t0 = time.time()
            while time.time() - t0 < timeout:
                try:
                    if cond():
                        return True
                except Exception:
                    pass
                time.sleep(step)
            return False

        def _one_worker():
            try:
                for which, tag in (("main", "主线"), ("yao", "妖股")):
                    _one_state["phase"] = f"⏳ 构建{tag}页…"
                    ev = threading.Event()

                    def _mk(w=which, e=ev):
                        try:
                            _lazy_build(w)
                        finally:
                            e.set()

                    win.after(0, _mk)
                    ev.wait(180)
                    frame = _f_main if which == "main" else _f_yao
                    api = getattr(frame, "_yaogu_api", None)
                    if api is None:
                        _one_state["phase"] = f"⚠ {tag}页未就绪，跳过"
                        continue
                    _one_state["api"] = api
                    # ① 资讯采集（含入库 / 评分 / 首轮渲染）
                    _one_state["phase"] = f"① {tag} 资讯采集中…"
                    if not api["state"].get("running"):
                        win.after(0, api["start"])
                        _one_wait(lambda: api["state"].get("running"), 12, 0.1)
                    if api["state"].get("running"):
                        _one_wait(lambda: not api["state"].get("running"), 1800)
                    # ② 最新资讯逐条分析
                    _one_state["phase"] = f"② {tag} 最新资讯分析中…"
                    _abox = {}
                    win.after(0, lambda a=api, b=_abox:
                              b.setdefault("r", a["analyze_all"]()))
                    _one_wait(lambda: "r" in _abox, 10, 0.1)
                    if _abox.get("r"):
                        _one_wait(lambda: not api["state"].get("ana_busy"), 3000)
                    # ③ 思维导图 / 多维图 / 综合判断
                    _one_state["phase"] = f"③ {tag} 思维导图/综合判断更新…"
                    win.after(0, api["refresh_charts"])
                    if api["state"].get("rows"):
                        done = threading.Event()

                        def _comp(a=api, e=done):
                            try:
                                a["refresh_comp"]()
                            finally:
                                e.set()

                        win.after(0, _comp)
                        done.wait(240)
                    # ④ 历史存档：股票池 + 资讯 + 综合判断（含综合图）
                    _one_state["phase"] = f"④ {tag} 写入历史存档…"
                    _sbox = {}
                    win.after(0, lambda a=api, b=_sbox:
                              b.setdefault("v", a["snapshot"]()))
                    _one_wait(lambda: "v" in _sbox, 30, 0.1)
                    _snap = _sbox.get("v")
                    if _snap:
                        try:
                            try:
                                from ui.yaogu_history import save_record
                            except ImportError:
                                from src.ui.yaogu_history import save_record
                            _rid = save_record(_snap, tag=tag)
                            print(f"[一键] {tag} 已存档：{_rid}", flush=True)
                        except Exception as _e:  # noqa: BLE001
                            print(f"[一键] {tag} 存档失败: {_e}", flush=True)
                    _one_state["api"] = None
                _one_state["phase"] = "✅ 主线 + 妖股 已全部更新"
                _one_set(_one_state["phase"], _GREEN)
            except Exception as e:  # noqa: BLE001
                print(f"[一键主线妖股] 失败: {e}", flush=True)
                _one_set(f"❌ 一键更新失败：{str(e)[:40]}", _RED)
            finally:
                _one_state["busy"] = False
                _one_state["api"] = None
                try:
                    win.after(0, lambda: _one_btn.config(state=tk.NORMAL))
                except Exception:
                    pass

        def _one_click():      # noqa: F811  覆盖兜底实现
            if _one_state["busy"]:
                return
            _one_state["busy"] = True
            try:
                _one_btn.config(state=tk.DISABLED)
            except Exception:
                pass
            _one_set("⏳ 准备中…", _GOLD)
            threading.Thread(target=_one_worker, daemon=True).start()
            try:
                win.after(500, _one_tick)
            except Exception:
                pass

        def _one_redraw(_e=None):
            """切到妖股 / 主线页时补画图（页隐藏时画布尺寸为 0，会画歪）"""
            try:
                t = nb.tab(nb.select(), "text")
                if "主线妖股" in t:
                    return
                which = ("yao" if "妖股" in t
                         else "main" if ("主线" in t and "题材" not in t)
                         else None)
                if not which:
                    return
                frame = _f_yao if which == "yao" else _f_main
                api = getattr(frame, "_yaogu_api", None)
                if api is not None:
                    win.after(200, api["refresh_charts"])
            except Exception:
                pass

        nb.bind("<<NotebookTabChanged>>", _one_redraw, add="+")

        # 🌊 板块轮动（嵌入看板，首次切到本页才构建）
        _f_flow = tk.Frame(nb, bg="#F5F7FA")
        nb.add(_f_flow, text="🌊 板块轮动")
        _hint_flow = tk.Label(_f_flow, bg="#F5F7FA", fg="#546E7A", font=("", 12),
                              text="🌊 板块资金轮动看板\n（切换到本页自动加载）")
        _hint_flow.pack(pady=30)
        _flow_state = {"win": None}

        def _flow_boot():
            if _flow_state["win"] is not None or _flow_state.get("err"):
                return
            try:
                from ui.tab_flow_race import FlowRaceWindow
            except ImportError:
                from src.ui.tab_flow_race import FlowRaceWindow
            try:
                _hint_flow.destroy()
            except Exception:
                pass
            try:
                _flow_state["win"] = FlowRaceWindow(win, app=app, frame=_f_flow)
            except TypeError:
                # 模块版本较旧（进程内已加载旧代码）：退化为独立窗口，避免报错
                _flow_state["err"] = True
                try:
                    FlowRaceWindow(win, app=app)
                    tk.Label(_f_flow, bg="#F5F7FA", fg="#546E7A", font=("", 11),
                             text="🌊 板块轮动已在独立窗口打开\n（当前进程加载的是旧版模块，重启程序后即可内嵌）"
                             ).pack(pady=30)
                except Exception as _e2:
                    tk.Label(_f_flow, text=f"板块轮动打开失败：{_e2}",
                             bg="#F5F7FA", fg="#C62828").pack(pady=20)
            except Exception as _e_flow:
                import traceback as _tb_flow
                _tb_flow.print_exc()
                _flow_state["err"] = True
                tk.Label(_f_flow, text=f"板块轮动加载失败：{_e_flow}",
                         bg="#F5F7FA", fg="#C62828").pack(pady=20)
        _f_cock, _d_cock = _ct.build_cockpit_tab(
            nb, _get_snap, _mk_canvas, lambda: _refresh_cockpit(),
            _get_analysis, lambda: _state.get("cockpit"))
        nb.add(_f_cock, text="🛰 全市场驾驶舱")
        _t_draw.append(("驾驶舱", _d_cock))
        nb.insert(0, _f_cock)   # 驾驶舱放在「今日计划」前面

        # 🛡 国家队 ETF 出手监控（放量 / 量比 / 尾盘 / 份额代理）
        try:
            try:
                from ui.etf_monitor import build_tab as _build_etfmon
            except ImportError:
                from src.ui.etf_monitor import build_tab as _build_etfmon
            _f_nt = _build_etfmon(nb)
            nb.add(_f_nt, text="🛡 国家队监控")
            nb.insert(1, _f_nt)
        except Exception as _e_nt:
            import traceback as _tb_nt
            _tb_nt.print_exc()
            print(f"[操盘计划] 🛡 国家队监控 Tab 构建失败: {_e_nt}", flush=True)
    except Exception as e:
        print(f"[操盘计划] 扩展 Tab 构建失败: {e}")
        traceback.print_exc()

    def _push_snap(snap):
        _state["snap"] = snap
        for _name, _fn in _t_draw:
            try:
                _fn(snap)
            except Exception as e:
                print(f"[操盘计划] {_name} Tab 渲染失败: {e}")

    def _refresh_cockpit():
        """全量扫描（market_cockpit.scan_market）→ 入库 cockpit_日期.json"""
        if _state.get("_scanning"):
            return
        _state["_scanning"] = True
        _status.config(text="⏳ 全量扫描中（资金流/涨停池/板块/指数/资讯）…",
                       fg=_DIM)

        def _w():
            try:
                try:
                    from ui.market_cockpit import scan_market
                except Exception:
                    from src.ui.market_cockpit import scan_market
                res = scan_market()
                slim = {
                    "trade_date": (_state["snap"] or {}).get("trade_date"),
                    "model": res.get("model") or {},
                    "zt": (res.get("zt") or {}).get("rows", [])[:40],
                    "zb": (res.get("zt") or {}).get("zb", 0),
                    "ind": (res.get("ind") or [])[:20],
                    "net": ((res.get("mf") or {}).get("net") or [])[:20],
                    "margin": (res.get("mf") or {}).get("margin") or {},
                    "north": ((res.get("mf") or {}).get("north") or [])[-10:],
                    "em": {"breadth": (res.get("em") or {}).get("breadth") or {},
                           "hot": (res.get("em") or {}).get("hot") or []},
                    "idx": (res.get("idx") or [])[:10],
                    "err": res.get("err") or [],
                    "elapsed": res.get("elapsed"),
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                td = slim["trade_date"] or latest_trade_date()
                os.makedirs(_ARCH_DIR, exist_ok=True)
                with open(_cockpit_path(td), "w", encoding="utf-8") as f:
                    json.dump(slim, f, ensure_ascii=False)
                _q.put(("cockpit", slim))
            except Exception as e:
                _q.put(("error", f"{e}\n{traceback.format_exc()}"))
            finally:
                _state["_scanning"] = False

        threading.Thread(target=_w, daemon=True).start()

    # ── 📝 操盘计划日志：逐 Tab 截图 → 拼长图 / HTML ──
    def _text_of(w):
        try:
            return w.get("1.0", "end").strip()
        except Exception:
            return ""

    def _txt_attr(frame, attr):
        w = getattr(frame, attr, None) if frame is not None else None
        return _text_of(w) if w is not None else ""

    def _export_log():
        from ui.caopan_log import save_log, grab_widget
        snap = _state["snap"] or load_archive(latest_trade_date()) or {}
        td = snap.get("trade_date") or datetime.now().strftime("%Y-%m-%d")
        _log_btn.config(text="⏳ 生成中…", state="disabled")
        win.update()

        frames = [("plan", tab_plan), ("climate", _f_climate),
                  ("stats", _f_stats), ("zuxun", _f_zx),
                  ("cockpit", _f_cock)]
        frames = [(k, f) for k, f in frames if f is not None]
        cur = None
        try:
            cur = nb.select()
        except Exception:
            pass
        shots = {}
        for key, fr_ in frames:
            try:
                nb.select(fr_)
                win.lift()
                win.update()
                win.after(150)
                win.update()
                shots[key] = grab_widget(win, fr_)
            except Exception:
                shots[key] = None
        try:
            if cur:
                nb.select(cur)
            win.update()
        except Exception:
            pass

        def _shot(key):
            im = shots.get(key)
            return [im] if im is not None else []

        sections = []
        # ① 今日计划
        cards_txt = []
        for idx, ttl in enumerate(("💰 仓位", "🎯 选股方向", "⏱ 择时")):
            body = _text_of(_card_widgets[idx])
            if body:
                cards_txt.append((ttl, body))
        sections.append({"tab": "🎯 一、今日计划（仓位 / 选股 / 择时）",
                         "shots": _shot("plan"), "texts": cards_txt,
                         "figs": [fig] if fig is not None else []})
        # ② 气候情绪
        sections.append({"tab": "🌦 二、气候情绪图",
                         "shots": _shot("climate"),
                         "texts": [("情绪气候分计算与打分",
                                    _txt_attr(_f_climate, "help_text"))],
                         "figs": [getattr(_f_climate, "figure", None)]})
        # ③ 主线妖股
        stats_txt = ""
        try:
            stats_txt = getattr(_f_stats, "top_label").cget("text")
        except Exception:
            pass
        ml_lines = []
        try:
            for _k, _t in (("stage", "情绪周期"), ("main", "主线板块"),
                           ("money", "板块资金强度"), ("pool", "妖股池"),
                           ("mood", "分歧度"), ("core", "主线核心")):
                _c = getattr(_f_stats, "_cells", {}).get(_k)
                if _c:
                    ml_lines.append(f"{_t}：{_c[0].cget('text')}"
                                    f"（{_c[1].cget('text')}）")
        except Exception:
            pass
        _ml_texts = []
        if stats_txt:
            _ml_texts.append(("库存时间", stats_txt))
        if ml_lines:
            _ml_texts.append(("主线概况", "\n".join(ml_lines)))
        sections.append({"tab": "🐉 三、主线妖股", "shots": _shot("stats"),
                         "texts": _ml_texts,
                         "figs": [getattr(_f_stats, "figure", None)]})
        # ④ 祖训
        sections.append({"tab": "📜 四、A股祖训",
                         "shots": _shot("zuxun"),
                         "texts": [("", _txt_attr(_f_zx, "body_text"))],
                         "figs": []})
        # ⑤ 驾驶舱
        kpis = []
        try:
            for k, w in (getattr(_f_cock, "kpi") or {}).items():
                kpis.append((k, w.cget("text")))
        except Exception:
            pass
        sections.append({"tab": "🛰 五、全市场驾驶舱",
                         "shots": _shot("cockpit"), "kpis": kpis,
                         "figs": [getattr(_f_cock, "figure", None)]})

        # 清掉空图
        for s in sections:
            s["figs"] = [f for f in s["figs"] if f is not None]

        try:
            res = save_log(sections, td,
                           os.path.join(_ARCH_DIR, "logs"))
        except Exception as e:
            _log_btn.config(text="📝 操盘计划日志", state="normal")
            _status.config(text=f"❌ 日志生成失败: {e}", fg=_RED)
            traceback.print_exc()
            return
        _log_btn.config(text="📝 操盘计划日志", state="normal")
        _status.config(text=f"✅ 日志已生成：{os.path.basename(res['png'])}"
                            f"（截图 {res['shots']} 张）", fg=_GREEN)
        _show_log_dialog(res)

    def _show_log_dialog(res):
        d = tk.Toplevel(win)
        d.title("📝 操盘计划日志已生成")
        d.geometry("760x300")
        d.configure(bg=_BG)
        tk.Label(d, text="📝 当日操盘计划日志已生成", bg=_BG, fg=_GOLD,
                 font=("", 15, "bold")).pack(anchor="w", padx=16, pady=(14, 6))
        info = (f"长图：{res['png']}\n\nHTML：{res['html']}\n\n"
                f"尺寸：{res['size'][0]}×{res['size'][1]} px · "
                f"截图 {res['shots']} 张"
                + ("（无截图权限，已用图表+文字合成）" if res["shots"] == 0 else ""))
        tk.Label(d, text=info, bg=_BG, fg=_FG, font=("", 11), justify="left",
                 wraplength=720).pack(anchor="w", padx=16)

        def _open(path):
            try:
                import subprocess
                subprocess.Popen(["open", path])
            except Exception as e:
                print(f"[操盘计划] 打开失败: {e}")

        bar = tk.Frame(d, bg=_BG)
        bar.pack(side=tk.BOTTOM, fill=tk.X, padx=16, pady=14)
        for txt, cmd in (("🖼 打开长图", lambda: _open(res["png"])),
                         ("🌐 打开HTML", lambda: _open(res["html"])),
                         ("📂 打开目录", lambda: _open(os.path.dirname(res["png"]))),
                         ("关闭", d.destroy)):
            tk.Button(bar, text=txt, command=cmd, bg=_CARD, fg=_FG,
                      relief="flat", font=("", 11), padx=12,
                      pady=4).pack(side=tk.LEFT, padx=6)

    _log_btn.config(command=_export_log)

    _q = queue.Queue()

    def _worker(force=False):
        try:
            if not force:
                _snap = load_archive(latest_trade_date())
                if _snap:
                    _q.put(("snap", _snap))
                    return
            d = _collect()
            d["saved_date"] = save_archive(d) or ""
            _q.put(("data", d))
        except Exception as e:
            _q.put(("error", f"{e}\n{traceback.format_exc()}"))

    def _apply_snapshot(snap, tag=""):
        """读存档直接渲染（不联网、不重算）"""
        try:
            _render(from_snapshot(snap))
            _status.config(
                text=(f"{tag} {snap.get('trade_date', '')} · 计算于 "
                      f"{str(snap.get('calc_time', ''))[5:16]}（未重算）"),
                fg=_GOLD)
            _date_lbl.config(text=f"数据日 {snap.get('trade_date', '')}")
            _push_snap(snap)
        except Exception as e:
            _status.config(text=f"❌ 存档渲染失败: {e}", fg=_RED)
            traceback.print_exc()

    def _on_hist(_e=None):
        val = _hist.get()
        if not val:
            return
        snap = load_archive(val)
        if snap:
            _apply_snapshot(snap, "🕘 历史存档")
        else:
            _status.config(text=f"❌ 找不到 {val} 的存档", fg=_RED)

    _hist.bind("<<ComboboxSelected>>", _on_hist)

    def _poll():
        try:
            kind, payload = _q.get_nowait()
        except queue.Empty:
            if win.winfo_exists():
                win.after(200, _poll)
            return
        if kind == "error":
            _status.config(text=f"❌ {payload.splitlines()[0]}", fg=_RED)
        elif kind == "snap":
            _apply_snapshot(payload, "📦 当日存档")
        elif kind == "cockpit":
            _state["cockpit"] = payload
            _push_snap(_state.get("snap"))
            _status.config(
                text=f"✅ 全量扫描完成（{payload.get('elapsed')}s）并已入库", fg=_GREEN)
        else:
            try:
                _render(payload)
            except Exception as e:
                _status.config(text=f"❌ 渲染失败: {e}", fg=_RED)
                traceback.print_exc()
        if win.winfo_exists():
            win.after(200, _poll)

    def _set_card(idx, parts):
        """parts: [(tag, text), ...] 按 tag 分色"""
        w = _card_widgets[idx]
        w.configure(state="normal")
        w.delete("1.0", "end")
        for tag, text in parts:
            w.insert("end", text, tag)
        w.configure(state="disabled")

    def _render(d):
        sent, pool, kline, analog, sectors = (
            d["sent"], d["pool"], d["kline"], d["analog"], d["sectors"])
        sig = _signals(kline, pool)
        tom = _tomorrow(sent, pool, sig, analog)
        pos = _position(sent, pool, sig, tom)
        pick = _pick(sent, pool, sig, sectors, tom)
        tim = _timing(analog, tom, pos)

        # ── 卡1 仓位（分色）──
        _bias_tag = {"偏多": "up", "偏空": "dn"}.get(tom["bias"], "gold")
        p1 = [("h1", f"建议仓位：{pos['pct']}%\n"),
              ("warn", f"【{pos['tag']}】\n\n")]
        for w in pos["why"]:
            _tg = "up" if "(+" in w else ("dn" if "(-" in w else "k")
            p1.append((_tg, f"· {w}\n"))
        p1.append(("k", "\n明日倾向："))
        p1.append((_bias_tag, f"{tom['bias']}（{tom['score']:+.1f}）\n"))
        p1.append(("dim", "  " + " / ".join(tom["why"][:4]) + "\n\n"))
        p1.append(("gold", f"执行：{pos['action']}"))
        _set_card(0, p1)

        # ── 卡2 选股 ──
        p2 = [("h2", f"模式：{pick['mode']}\n")]
        if pick["picks"]:
            p2.append(("k", "\n"))
            for p in pick["picks"]:
                etf_code, etf_name = p["etf"]
                p2.append(("purple", f"· {p['name']} "))
                p2.append(("up" if p["pct"] >= 0 else "dn", f"{p['pct']:+.2f}%\n"))
                p2.append(("gold", f"    → {etf_name}({etf_code})\n"))
                if p["lead"]:
                    p2.append(("dim", f"    龙头 {p['lead']} {p['lead_pct']:+.2f}%\n"))
        else:
            p2.append(("dim", "· 板块数据缺失，暂按宽基 ETF 观察\n"))
        if pick["hot"]:
            p2.append(("k", "\n今日强势股："))
            p2.append(("up", "、".join(
                f"{h.get('name', '')}{_num(h.get('pct')):+.1f}%"
                for h in pick["hot"][:4])))
            p2.append(("k", "\n"))
        p2.append(("k", "\n"))
        for t in pick["tips"]:
            p2.append(("warn", f"※ {t}\n"))
        _set_card(1, p2)

        # ── 卡3 择时 ──
        p3 = []
        if tim["hi"]:
            p3.append(("k", "高点时段："))
            p3.append(("dn", "、".join(f"{s} {int(p)}%" for s, p in tim["hi"]) + "\n"))
        if tim["lo"]:
            p3.append(("k", "低点时段："))
            p3.append(("up", "、".join(f"{s} {int(p)}%" for s, p in tim["lo"]) + "\n"))
        if tim["match"] is not None:
            p3.append(("k", f"类比匹配度 {tim['match']}%，"
                            f"样本 {len(analog.get('analogs', []))} 天\n"))
        if tim["pred_close"] is not None:
            p3.append(("up" if tim["pred_close"] >= 0 else "dn",
                       f"类比收盘 {tim['pred_close']:+.2f}%\n"))
        p3.append(("k", "\n"))
        for t in tim["tips"]:
            p3.append(("blue", f"· {t}\n"))
        ms = sig.get("miracle_stats") or {}
        if ms.get("n"):
            _cont = ("次日冲高兑现为主，别追涨" if (ms.get("avg3") or 0) <= 0
                     else "趋势延续，可持股")
            p3.append(("gold", f"· 奇迹日规律：近 {ms['n']} 次，次日胜率 "
                               f"{ms['win1']}%（均 {ms['avg1']}%），"
                               f"3日均 {ms['avg3']}%，5日均 {ms['avg5']}% → {_cont}\n"))
        is_ = sig.get("ice_stats") or {}
        if is_.get("n"):
            p3.append(("gold", f"· 冰点规律：近 {is_['n']} 次，次日胜率 "
                               f"{is_['win1']}%（均 {is_['avg1']}%），"
                               f"5日均 {is_['avg5']}% → 冰点次日可小仓低吸"))
        _set_card(2, p3)

        _draw_charts(fig, canvas, sent, pool, sig, sectors, analog, tom,
                     fund=d.get("fund"))

        errs = d.get("err") or []
        _td = d.get("trade_date") or datetime.now().strftime("%Y-%m-%d")
        _saved = d.get("saved_date")
        _msg = f"✅ {_td} 数据就绪 {datetime.now().strftime('%H:%M:%S')}"
        if _saved:
            _msg += f" · 已存档 {_saved}"
        if errs:
            _msg += f"（{len(errs)} 项降级）"
        _status.config(text=_msg, fg=_GREEN if not errs else _ORANGE)
        _date_lbl.config(text=f"数据日 {_td}")
        try:
            _hist.configure(values=list_archives()[::-1])
        except Exception:
            pass
        # 同步给另外 4 个 Tab（气候/统计/驾驶舱）
        _state["analysis"] = {"sig": sig, "tom": tom, "pos": pos, "pick": pick}
        try:
            _push_snap(to_snapshot(d))
        except Exception as e:
            print(f"[操盘计划] Tab 同步失败: {e}")

    _q2 = _q  # 便于调试

    _poll()
    _reload()
    return win


# ══════════════════════════════════════════════════════════════
# 图表
# ══════════════════════════════════════════════════════════════
def _ax_style(ax, title=""):
    ax.set_facecolor(_PANEL)
    for s in ax.spines.values():
        s.set_color("#30363d")
    ax.tick_params(colors=_DIM, labelsize=8)
    ax.grid(True, alpha=0.12, color=_DIM, lw=0.5)
    if title:
        ax.set_title(title, color=_FG, fontsize=11, pad=4, loc="left")


def _draw_charts(fig, canvas, sent, pool, sig, sectors, analog, tom,
                 fund=None):
    fig.clear()
    fig.patch.set_facecolor(_BG)
    gs = fig.add_gridspec(3, 2, height_ratios=[1.15, 1.0, 0.82],
                          hspace=0.55, wspace=0.17,
                          left=0.06, right=0.965, top=0.955, bottom=0.07)
    # ① 情绪周期拆成上下两块: 广度(上) + 乖离(下), 与一目均衡附图同一画法
    gs1 = gs[0, 0].subgridspec(2, 1, height_ratios=[2.3, 1.35], hspace=0.12)
    ax1 = fig.add_subplot(gs1[0])
    ax1b = fig.add_subplot(gs1[1], sharex=ax1)
    ax2 = fig.add_subplot(gs[0, 1])
    ax3 = fig.add_subplot(gs[1, 0])
    ax4 = fig.add_subplot(gs[1, 1])
    ax5 = fig.add_subplot(gs[2, 0])
    ax6 = fig.add_subplot(gs[2, 1])

    # ①-a 广度: 站上MA60 家数占比% (50分界填充) + 右轴 下穿/上穿 家数柱
    ps = _pool_series(pool)[-40:]
    _raw40 = sorted([r for r in (pool or []) if r.get("date")],
                    key=lambda r: str(r.get("date")))[-40:]
    _ax_style(ax1, "① 情绪周期 · 沪深300 6060 广度%（上）/ 平均乖离%（下）")
    if ps:
        x = np.arange(len(ps))
        ab = np.array([p[1] for p in ps], dtype=float)
        dn5 = np.array([_num(r.get("dn5")) for r in _raw40], dtype=float)
        up5 = np.array([_num(r.get("up5")) for r in _raw40], dtype=float)
        ax1.fill_between(x, 0, ab, where=ab >= 50, color="#EF5350", alpha=0.12)
        ax1.fill_between(x, 0, ab, where=ab < 50, color="#66BB6A", alpha=0.12)
        ax1.plot(x, ab, color="#FFAB91", lw=1.3, label="广度%")
        ax1.axhline(50, color=_DIM, lw=0.6, ls=":")
        ax1.axhline(30, color=_GREEN, lw=0.6, ls="--", alpha=0.6)
        ax1.axhline(70, color=_RED, lw=0.6, ls="--", alpha=0.6)
        ax1.set_ylim(0, 100)
        ax1.set_ylabel("广度%", color=_DIM, fontsize=8)
        if dn5.any() or up5.any():
            axr = ax1.twinx()
            axr.bar(x - 0.22, dn5, width=0.44, color="#66BB6A",
                    alpha=0.35, label="下穿家数")
            axr.bar(x + 0.22, up5, width=0.44, color="#EF5350",
                    alpha=0.35, label="上穿家数")
            axr.tick_params(colors=_DIM, labelsize=8)
            axr.set_ylabel("家数", color=_DIM, fontsize=8)
            for s in axr.spines.values():
                s.set_color("#30363d")
        br = ((sent or {}).get("breadth") or {}) if sent else {}
        if br:
            ax1.text(0.015, 0.95,
                     f"情绪 {_num(br.get('score'), 50):.0f}分  {br.get('step', '')}\n"
                     f"涨{int(_num(br.get('up')))}  跌{int(_num(br.get('down')))}  "
                     f"涨停{int(_num(br.get('limit_up')))}  "
                     f"跌停{int(_num(br.get('limit_dn')))}",
                     transform=ax1.transAxes, fontsize=8.5, va="top",
                     color=_GOLD, bbox=dict(boxstyle="round,pad=0.3",
                                            fc=_CARD, ec=_GOLD, alpha=0.85))
    else:
        ax1.text(0.5, 0.5, "6060 广度数据缺失", transform=ax1.transAxes,
                 ha="center", va="center", color=_DIM, fontsize=10)

    # ①-b 乖离: 平均乖离% + 20日 1σ/2σ 带 + ±1.8σ 拐点 (同一目均衡附图)
    _ax_style(ax1b)
    if ps:
        x = np.arange(len(ps))
        b = np.array([p[2] for p in ps], dtype=float)
        mu = np.array([b[max(0, i - 19):i + 1].mean() for i in range(len(b))])
        sd = np.maximum(np.array([b[max(0, i - 19):i + 1].std()
                                  for i in range(len(b))]), 0.05)
        ax1b.fill_between(x, mu - 2 * sd, mu + 2 * sd,
                          color="#EF9A9A", alpha=0.18)
        ax1b.fill_between(x, mu - sd, mu + sd, color="#90CAF9", alpha=0.18)
        ax1b.plot(x, mu, color="#42A5F5", lw=0.9, ls="--", label="20日均值")
        ax1b.plot(x, b, color="#ECEFF1", lw=1.2, label="乖离%")
        ax1b.axhline(0, color=_DIM, lw=0.5)
        z = (b - mu) / sd
        ov = np.where(z >= 1.8)[0]
        un = np.where(z <= -1.8)[0]
        if len(ov):
            ax1b.scatter(x[ov], b[ov], color="#EF5350", s=22, marker="v",
                         zorder=5, label="过热卖点")
        if len(un):
            ax1b.scatter(x[un], b[un], color="#26A69A", s=22, marker="^",
                         zorder=5, label="超跌买点")
        ax1b.set_ylabel("乖离%", color=_DIM, fontsize=8)
        ax1b.legend(loc="upper left", fontsize=7.5, ncol=2, facecolor=_PANEL,
                    edgecolor=_DIM, labelcolor=_FG, framealpha=0.85)
        step = max(1, len(ps) // 6)
        ax1b.set_xticks(list(range(0, len(ps), step)))
        ax1b.set_xticklabels([ps[i][0][5:] for i in range(0, len(ps), step)],
                             rotation=30, color=_DIM, fontsize=8)
    else:
        ax1b.text(0.5, 0.5, "乖离数据缺失", transform=ax1b.transAxes,
                  ha="center", va="center", color=_DIM, fontsize=10)
    ax1.tick_params(labelbottom=False)

    # ② 分时类比
    _an_today = (analog or {}).get("is_today", True)
    _an_date = (analog or {}).get("data_date") or (analog or {}).get("today") or ""
    _an_lbl = "今日" if _an_today else f"最近交易日 {str(_an_date)[5:]}"
    _ax_style(ax2, f"② 上证 30 分钟分时类比（灰=历史类比日，橙=类比均值，红={_an_lbl}）")
    if analog:
        # 与「指数日走势形态统计 → 🐟 个股涨跌」Tab 完全同一套画法
        try:
            try:
                from ui.tab_stock_analog import draw_analog_ax
            except Exception:
                from src.ui.tab_stock_analog import draw_analog_ax
            draw_analog_ax(ax2, analog, dark=True, fs=8)
        except Exception as e:  # noqa: BLE001
            print(f"[今日计划] ② 分时类比绘制失败: {e}", flush=True)
            ax2.text(0.5, 0.5, "分时类比绘制失败", transform=ax2.transAxes,
                     ha="center", va="center", color=_DIM, fontsize=10)
    else:
        ax2.text(0.5, 0.5, "分时类比不可用（非交易时段或数据受限）",
                 transform=ax2.transAxes, ha="center", va="center",
                 color=_DIM, fontsize=10)

    # ③ 板块强度
    _ax_style(ax3, "③ 主线板块强度（涨幅 Top8 · 标注领涨股）")
    if sectors:
        top = sectors[:8][::-1]
        y = np.arange(len(top))
        vals = [s["pct"] for s in top]
        ax3.barh(y, vals, color=[_RED if v >= 0 else _GREEN for v in vals],
                 alpha=0.8, height=0.62)
        ax3.set_yticks(y)
        ax3.set_yticklabels([s["name"][:7] for s in top],
                            color=_FG, fontsize=8.5)
        for i, s in enumerate(top):
            ax3.text(vals[i] + (0.06 if vals[i] >= 0 else -0.06), i,
                     f"{s['pct']:+.1f}% {s['lead'][:4]} {s['lead_pct']:+.1f}%",
                     va="center", ha="left" if vals[i] >= 0 else "right",
                     fontsize=7.5, color=_FG)
        ax3.axvline(0, color=_DIM, lw=0.6)
        ax3.set_xlabel("涨幅%", color=_DIM, fontsize=8)
    else:
        ax3.text(0.5, 0.5, "板块数据缺失", transform=ax3.transAxes,
                 ha="center", va="center", color=_DIM, fontsize=10)

    # ④ 奇迹日 / 超跌日
    _sig_date = str(sig["df"]["date"].iloc[-1])[:10] if sig.get("ok") else "--"
    _hm = datetime.now().hour * 100 + datetime.now().minute
    _partial = ("（盘中·未收盘）"
                if sig.get("ok") and _sig_date == datetime.now().date().isoformat()
                and _hm < 1500 else "")
    _ax_style(ax4, f"④ 奇迹日(★) / 超跌冰点(●) 信号 · 上证收盘 + MA5"
                  f"　数据日 {_sig_date}{_partial}")
    if sig.get("ok"):
        df = sig["df"].tail(120).reset_index(drop=True)
        x = np.arange(len(df))
        ax4.plot(x, df["close"].astype(float), color=_FG, lw=1.0, label="上证")
        ax4.plot(x, df["ma5"].astype(float), color=_BLUE, lw=0.8, label="MA5")
        mi = [i for i, v in enumerate(df["miracle"]) if bool(v)]
        ic = [i for i, v in enumerate(df["ice"]) if bool(v)]
        if mi:
            ax4.scatter([x[i] for i in mi],
                        [float(df["close"].iloc[i]) for i in mi],
                        marker="*", s=70, color=_GOLD, zorder=5, label="奇迹日")
        if ic:
            ax4.scatter([x[i] for i in ic],
                        [float(df["close"].iloc[i]) for i in ic],
                        marker="o", s=26, color=_CYAN, zorder=5, label="冰点")
        ax4.legend(loc="upper right", fontsize=8, facecolor=_PANEL,
                   edgecolor=_DIM, labelcolor=_FG)
        step = max(1, len(df) // 6)
        ax4.set_xticks(list(range(0, len(df), step)))
        ax4.set_xticklabels([str(df["date"].iloc[i])[5:] for i in range(0, len(df), step)],
                            rotation=30, color=_DIM, fontsize=8)
        ms, is_ = sig.get("miracle_stats") or {}, sig.get("ice_stats") or {}
        txt = []
        if ms.get("n"):
            txt.append(f"奇迹日 {ms['n']}次：次日胜率{ms.get('win1')}% "
                       f"均{ms.get('avg1')}%；3日{ms.get('avg3')}%；5日{ms.get('avg5')}%")
        if is_.get("n"):
            txt.append(f"冰点 {is_['n']}次：次日胜率{is_.get('win1')}% "
                       f"均{is_.get('avg1')}%；3日{is_.get('avg3')}%")
        if txt:
            ax4.text(0.02, 0.96, "\n".join(txt), transform=ax4.transAxes,
                     fontsize=8, color=_GOLD, va="top",
                     bbox=dict(boxstyle="round,pad=0.3", fc=_CARD,
                               ec=_GOLD, alpha=0.85))
    else:
        ax4.text(0.5, 0.5, "指数日线缺失，无法计算奇迹日/冰点信号",
                 transform=ax4.transAxes, ha="center", va="center",
                 color=_DIM, fontsize=10)

    # ⑤ A股成交量（上证，近 60 日）
    _ax_style(ax5, "⑤ A股成交量（上证，近 60 日 · 亿股）")
    kdf = (sig or {}).get("df") if sig.get("ok") else None
    if kdf is not None and len(kdf) > 5:
        tail = kdf.tail(60).reset_index(drop=True)
        v = tail["volume"].astype(float) / 1e8
        x = np.arange(len(tail))
        cols = ["#EF5350" if float(c) >= float(o) else "#26A69A"
                for c, o in zip(tail["close"], tail["open"])]
        ax5.bar(x, v, color=cols, alpha=0.75, width=0.62)
        ma5 = v.rolling(5).mean()
        ax5.plot(x, ma5, color=_GOLD, lw=1.1, label="5日均量")
        vr = (float(v.iloc[-1]) / float(ma5.iloc[-1])) if ma5.iloc[-1] else 0
        ax5.text(0.015, 0.95,
                 f"今日 {v.iloc[-1]:.0f} 亿股 · 相对5日均量 {vr:.2f}x",
                 transform=ax5.transAxes, fontsize=8.5, va="top",
                 color=_GOLD, bbox=dict(boxstyle="round,pad=0.28",
                                        fc=_CARD, ec=_GOLD, alpha=0.85))
        step = max(1, len(tail) // 6)
        ax5.set_xticks(list(range(0, len(tail), step)))
        ax5.set_xticklabels([str(tail["date"].iloc[i])[5:] for i in
                             range(0, len(tail), step)], rotation=30,
                            fontsize=8, color=_DIM)
        ax5.legend(loc="upper right", fontsize=8, facecolor=_PANEL,
                   edgecolor=_DIM, labelcolor=_FG)
    else:
        ax5.text(0.5, 0.5, "成交量数据缺失", transform=ax5.transAxes,
                 ha="center", va="center", color=_DIM, fontsize=10)

    # ⑥ 资金变化（上交所融资余额，近 30 日）
    _ax_style(ax6, "⑥ 资金变化（上交所融资余额，近 30 日 · 亿元）")
    fund = [f for f in (fund or []) if f.get("bal")]
    if fund:
        fund = sorted(fund, key=lambda f: f["date"])[-30:]
        x = np.arange(len(fund))
        bal = np.array([_num(f["bal"]) for f in fund])
        dbal = np.diff(bal, prepend=bal[0])
        ax6.bar(x, dbal, color=[_RED if v >= 0 else _GREEN for v in dbal],
                alpha=0.55, width=0.62, label="日增减")
        ax6.set_ylabel("日增减(亿)", color=_DIM, fontsize=8)
        ax6.axhline(0, color=_DIM, lw=0.5)
        axr6 = ax6.twinx()
        axr6.plot(x, bal, color=_GOLD, lw=1.4, label="融资余额")
        axr6.tick_params(colors=_DIM, labelsize=8)
        axr6.set_ylabel("余额(亿)", color=_DIM, fontsize=8)
        for s in axr6.spines.values():
            s.set_color("#30363d")
        ax6.text(0.015, 0.95,
                 f"最新 {bal[-1]:.0f} 亿 · 日{'增' if dbal[-1] >= 0 else '减'} "
                 f"{abs(dbal[-1]):.0f} 亿 · 5日累计 "
                 f"{dbal[-5:].sum():+.0f} 亿",
                 transform=ax6.transAxes, fontsize=8.5, va="top",
                 color=_GOLD, bbox=dict(boxstyle="round,pad=0.28",
                                        fc=_CARD, ec=_GOLD, alpha=0.85))
        step = max(1, len(fund) // 6)
        ax6.set_xticks(list(range(0, len(fund), step)))
        ax6.set_xticklabels([fund[i]["date"][5:] for i in
                             range(0, len(fund), step)], rotation=30,
                            fontsize=8, color=_DIM)
    else:
        ax6.text(0.5, 0.5, "融资余额数据缺失（交易所接口限流时可稍后重试）",
                 transform=ax6.transAxes, ha="center", va="center",
                 color=_DIM, fontsize=10)

    canvas.draw()


_FLOW_TEXT = (
    "① 定情绪阶段：情绪分 + 涨停/跌停家数 + 6060 广度 → 冰点/退潮/分歧/发酵/高潮。"
    "冰点只做修复、高潮只减不加。\n"
    "② 定仓位：情绪分给基础仓位，广度 ≥60% 加、≤35% 减，乖离 z≤-1.5 加（超跌）、"
    "z≥+1.5 减（过热），明日偏空再降 20%。\n"
    "③ 定方向：非冰点期做当日主线板块龙头/中军（分歧日低吸）；冰点/连跌 ≥3 天且广度 ≤35%，"
    "切「冰点修复·逆势黑马」，只选先跌透+当日翻红+放量的品种。\n"
    "④ 定买点：用上证 30 分钟类比，历史最低点最集中的时段低吸（常见 10:00 前后/尾盘），"
    "最高点最集中的时段减仓（常见 14:00-14:30）；「先低后高」占比 ≥50% 才适合日内做 T。\n"
    "⑤ 奇迹日：连跌后某日各指数同时放量（量比>1.2）收复 2 日线、5 日线，且 6060 广度环比抬升 >5pct，"
    "即「放量反包」——统计上其后 3~5 日胜率最高，可把仓位一次性加到位。\n"
    "⑥ 风控：单票 ≤15%，跌破买入日最低价 -3% 减半；明日预测偏空时不新开仓，只留强势主线。"
)
