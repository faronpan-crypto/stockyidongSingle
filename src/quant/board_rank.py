# -*- coding: utf-8 -*-
"""板块目录 + 近 2 年综合评分（同花顺行业板块，含「半导体」等新行业）

背景
    板块 K 线窗口原来的「板块」下拉走的是新浪行业（物资外贸/公路桥梁/开发区…
    老分类，没有半导体）。本机东财 push2 接口被网络拦截（RemoteDisconnected），
    同花顺行业板块（90 个，含半导体/电池/光伏设备/军工电子…）与板块指数日线
    （近 2 年，含成交额）都可用，故改用它做板块目录与评分底稿。

综合评分（0-100，近 2 年口径，按全部板块横向分位加权）
    动量/主线   30%   近 2 年涨幅分位 50% + 近 60 日涨幅分位 50%
    板块占有资金 20%  近 20 日均成交额占全板块合计 60% + 量能放大 40%
    基金持仓    15%   大基金分组命中度（tab_bigfund.GROUPS，近似口径）
    热钱        20%   近 20 日振幅分位 50% + 近 5 日/20 日成交额放大分位 50%
    热点        15%   近 5 日涨幅分位 60% + 近 5 日上涨天数占比 40%

数据源
    目录  akshare.stock_board_industry_name_ths()
    日线  akshare.stock_board_industry_index_ths(symbol, start_date, end_date)
    成分  akshare.stock_board_industry_cons_em()（东财，可用时最准）
          → 中证指数成分 akshare.index_stock_cons_csindex() + 腾讯批量行情
          → 新浪同名行业成分（tab_flow_race.fetch_industry_constituents）

缓存
    评分结果落盘 ~/.stockyidong_board_rank.json，TTL 12 小时；
    进程内另有内存缓存，避免窗口反复打开时重复取数。
"""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

# 关掉 akshare 内部的 tqdm 进度条（90 个板块并发取数时会把控制台刷满）
os.environ.setdefault("TQDM_DISABLE", "1")

_CACHE_FILE = os.path.expanduser("~/.stockyidong_board_rank.json")
_SCORE_TTL = 12 * 3600
_MEM: dict = {}
_LOCK = threading.Lock()

# 评分权重（合计 1.0）
W_MOMENTUM = 0.30
W_MONEY = 0.20
W_FUND = 0.15
W_HOTMONEY = 0.20
W_HOTSPOT = 0.15

# 同花顺行业板块 → 中证指数代码（东财成分股不可用时的兜底映射，仅覆盖能确认的）
CSINDEX_MAP = {
    "半导体": "H30184",
    "电子": "H30183",
    "元件": "H30183",
    "计算机设备": "H30182",
    "软件开发": "H30182",
    "IT服务": "H30182",
    "医疗保健": "H30178",
    "医疗器械": "H30178",
    "医疗服务": "H30178",
    "化学制药": "H30188",
    "生物制品": "H30179",
    "中药": "H30188",
    "医药商业": "H30176",
    "保险": "H30186",
    "汽车零部件": "H30194",
    "汽车整车": "H30164",
    "汽车服务及其他": "H30164",
    "建筑装饰": "H30195",
    "建筑材料": "H30195",
    "钢铁": "H30191",
    "工业金属": "H30191",
    "小金属": "H30191",
    "贵金属": "H30191",
    "化学原料": "H30187",
    "化学制品": "H30187",
    "塑料制品": "H30187",
    "橡胶制品": "H30187",
    "化学纤维": "H30187",
    "服装家纺": "H30193",
    "纺织制造": "H30193",
    "食品加工制造": "H30192",
    "饮料制造": "H30192",
    "白酒": "H30177",
    "电力": "H30199",
    "燃气": "H30198",
    "石油加工贸易": "H30198",
    "油气开采及服务": "H30198",
    "公路铁路运输": "H30171",
    "港口航运": "H30171",
    "物流": "H30171",
    "机场航运": "H30171",
    "零售": "H30175",
    "贸易": "H30175",
    "互联网电商": "H30175",
    "文化传媒": "H30174",
    "游戏": "H30174",
    "影视院线": "H30174",
}

# 大基金分组 → 命中板块（基金持仓维度的近似口径）
_FUND_HINTS = {
    "半导体 · 国产替代": ["半导体", "元件", "光学光电子", "电子化学品", "消费电子", "其他电子"],
    "低空经济": ["军工装备", "军工电子", "汽车零部件", "通用设备", "专用设备"],
    "算力 / 东数西算": ["通信设备", "计算机设备", "IT服务", "软件开发", "元件"],
    "设备更新 / 以旧换新": ["通用设备", "专用设备", "自动化设备", "白色家电", "汽车整车",
                     "小家电", "厨卫电器", "黑色家电"],
    "国家大基金一期": ["半导体", "电子化学品"],
    "国家大基金二期": ["半导体", "元件", "专用设备"],
    "国家大基金三期": ["半导体", "元件", "电子化学品", "光学光电子"],
    "社保基金重仓": ["银行", "电力", "化学制药", "中药", "食品加工制造"],
    "公募/险资抱团": ["白酒", "电池", "光伏设备", "医疗器械", "证券"],
    "牛散 · 葛卫东": ["半导体", "通信设备", "元件"],
    "牛散 · 赵建平": ["汽车零部件", "软件开发", "医疗器械"],
    "牛散 · 林园": ["中药", "白酒", "化学制药"],
}


def _ak():
    import akshare as ak
    return ak


# ══════════════════════════════════════════════════════════════
# 板块目录（同花顺行业）
# ══════════════════════════════════════════════════════════════
def ths_boards(force=False):
    """同花顺行业板块目录 → [{name, code, source:"ths"}]（内存缓存 1 小时）"""
    now = time.time()
    with _LOCK:
        hit = _MEM.get("boards")
        if hit and not force and now - hit[0] < 3600:
            return hit[1]
    out = []
    try:
        df = _ak().stock_board_industry_name_ths()
        for _, r in df.iterrows():
            name = str(r.get("name") or "").strip()
            code = str(r.get("code") or "").strip()
            if name:
                out.append({"name": name, "code": code, "source": "ths"})
    except Exception as e:  # noqa: BLE001
        print(f"[板块评分] 同花顺板块目录取数失败: {e}", flush=True)
    if out:
        with _LOCK:
            _MEM["boards"] = (now, out)
    return out


def _ths_daily(name, start, end):
    """同花顺板块指数日线 → [{day, open, high, low, close, volume, amount}]"""
    df = _ak().stock_board_industry_index_ths(symbol=name, start_date=start, end_date=end)
    rows = []
    for _, r in df.iterrows():
        try:
            rows.append({
                "day": str(r["日期"])[:10],
                "open": float(r["开盘价"]), "high": float(r["最高价"]),
                "low": float(r["最低价"]), "close": float(r["收盘价"]),
                "volume": float(r.get("成交量") or 0),
                "amount": float(r.get("成交额") or 0),
            })
        except Exception:  # noqa: BLE001
            continue
    rows.sort(key=lambda x: x["day"])
    return rows


def board_kline(name, days=500, retries=1):
    """板块指数日线（近 days 个交易日，实际按 2 年窗口取数）"""
    key = f"kline:{name}:{days}"
    with _LOCK:
        hit = _MEM.get(key)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
    today = time.strftime("%Y%m%d")
    start = time.strftime("%Y%m%d", time.localtime(time.time() - 730 * 86400))
    rows = []
    for _ in range(retries + 1):
        try:
            rows = _ths_daily(name, start, today)
        except Exception:  # noqa: BLE001
            rows = []
        if rows:
            break
        time.sleep(0.4)
    rows = rows[-days:] if days and len(rows) > days else rows
    if rows:
        with _LOCK:
            _MEM[key] = (time.time(), rows)
    return rows


# ══════════════════════════════════════════════════════════════
# 评分
# ══════════════════════════════════════════════════════════════
def _mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else 0.0


def _pct_ranks(vals):
    """横向量值 → 0~1 分位（含 None 保持 None）"""
    idx = [i for i, v in enumerate(vals) if v is not None]
    out = [None] * len(vals)
    if not idx:
        return out
    order = sorted(idx, key=lambda i: vals[i])
    n = len(order)
    for pos, i in enumerate(order):
        out[i] = pos / (n - 1) if n > 1 else 0.5
    return out


def _metrics(rows):
    """单板块近 2 年形态指标"""
    if len(rows) < 120:
        return None
    cl = [r["close"] for r in rows]
    hi = [r["high"] for r in rows]
    lo = [r["low"] for r in rows]
    amt = [r.get("amount") or 0.0 for r in rows]
    n = len(cl)
    amt20 = _mean(amt[-20:])
    amt5 = _mean(amt[-5:])
    amp20 = _mean([(hi[i] - lo[i]) / cl[i] * 100 if cl[i] else 0.0
                   for i in range(n - 20, n)])
    up5 = sum(1 for i in range(n - 5, n) if i > 0 and cl[i] > cl[i - 1]) / 5.0
    return {
        "ret2y": (cl[-1] / cl[0] - 1) * 100 if cl[0] else 0.0,
        "ret60": (cl[-1] / cl[-61] - 1) * 100 if len(cl) > 60 and cl[-61] else 0.0,
        "ret5": (cl[-1] / cl[-6] - 1) * 100 if len(cl) > 5 and cl[-6] else 0.0,
        "amt20": amt20,
        "amp20": amp20,
        "volamp": (amt5 / amt20) if amt20 else 0.0,
        "up5": up5,
        "last": cl[-1],
    }


def _fund_score(name, groups=None):
    """基金持仓维度近似分（0~1）：大基金分组命中度"""
    if groups is None:
        try:
            try:
                from ui.tab_bigfund import GROUPS as groups
            except ImportError:
                from src.ui.tab_bigfund import GROUPS as groups
        except Exception:  # noqa: BLE001
            groups = []
    best = 0.0
    by_name = {g.get("name"): len(g.get("stocks") or []) for g in groups or []}
    for gname, boards in _FUND_HINTS.items():
        if name not in boards:
            continue
        cnt = by_name.get(gname, 0)
        best = max(best, 0.55 + 0.45 * min(1.0, cnt / 20.0))
    return best if best else 0.32


def compute_scores(workers=8):
    """全板块近 2 年综合评分（后台可调用）→ [{name, code, score, parts}] 按分降序"""
    boards = ths_boards()
    if not boards:
        return []
    today = time.strftime("%Y%m%d")
    start = time.strftime("%Y%m%d", time.localtime(time.time() - 730 * 86400))

    def _one(b):
        try:
            rows = _ths_daily(b["name"], start, today)
        except Exception:  # noqa: BLE001
            rows = []
        return b, (_metrics(rows) if rows else None)

    got = []
    with ThreadPoolExecutor(max_workers=max(2, workers)) as ex:
        for b, m in ex.map(_one, boards):
            got.append((b, m))

    valid = [(b, m) for b, m in got if m]
    if not valid:
        return []
    total_amt = sum(m["amt20"] for _b, m in valid) or 1.0

    r2y = _pct_ranks([m["ret2y"] for _b, m in valid])
    r60 = _pct_ranks([m["ret60"] for _b, m in valid])
    r5 = _pct_ranks([m["ret5"] for _b, m in valid])
    rshare = _pct_ranks([m["amt20"] / total_amt for _b, m in valid])
    rvol = _pct_ranks([m["volamp"] for _b, m in valid])
    ramp = _pct_ranks([m["amp20"] for _b, m in valid])
    rup5 = _pct_ranks([m["up5"] for _b, m in valid])

    out = []
    for i, (b, m) in enumerate(valid):
        mom = 0.5 * (r2y[i] or 0) + 0.5 * (r60[i] or 0)
        money = 0.6 * (rshare[i] or 0) + 0.4 * (rvol[i] or 0)
        fund = _fund_score(b["name"])
        hot = 0.5 * (ramp[i] or 0) + 0.5 * (rvol[i] or 0)
        spot = 0.6 * (r5[i] or 0) + 0.4 * (rup5[i] or 0)
        score = (mom * W_MOMENTUM + money * W_MONEY + fund * W_FUND
                 + hot * W_HOTMONEY + spot * W_HOTSPOT) * 100
        out.append({
            "name": b["name"], "code": b.get("code", ""), "source": "ths",
            "score": round(score, 1),
            "ret2y": round(m["ret2y"], 1), "ret60": round(m["ret60"], 1),
            "amt20": round(m["amt20"] / 1e8, 1),       # 近 20 日均成交额（亿元）
            "volamp": round(m["volamp"], 2),
            "last": m["last"],
            "parts": {"动量": round(mom * 100, 1), "资金": round(money * 100, 1),
                      "基金": round(fund * 100, 1), "热钱": round(hot * 100, 1),
                      "热点": round(spot * 100, 1)},
        })
    out.sort(key=lambda x: -x["score"])
    for i, b in enumerate(out, 1):
        b["rank"] = i
    return out


def _load_disk():
    try:
        with open(_CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("boards"):
            return data
    except Exception:  # noqa: BLE001
        pass
    return None


def _save_disk(boards):
    try:
        tmp = _CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "boards": boards}, f, ensure_ascii=False)
        os.replace(tmp, _CACHE_FILE)
    except Exception as e:  # noqa: BLE001
        print(f"[板块评分] 缓存写入失败: {e}", flush=True)


def board_list(force=False):
    """板块榜（按近 2 年综合评分降序）→ [{name, code, source, score, rank, parts...}]"""
    if not force:
        disk = _load_disk()
        if disk and time.time() - float(disk.get("ts") or 0) < _SCORE_TTL:
            return disk["boards"]
    boards = compute_scores()
    if boards:
        _save_disk(boards)
        return boards
    disk = _load_disk()
    return (disk or {}).get("boards") or []


# ══════════════════════════════════════════════════════════════
# 成分股（多源回退）
# ══════════════════════════════════════════════════════════════
def _sym(code):
    c = str(code).zfill(6)
    if c[0] == "6":
        return "sh" + c
    if c[0] in "03":
        return "sz" + c
    return "bj" + c


def _em_members(name):
    """东财行业成分（本机常被网络拦截，能用时最准）"""
    try:
        df = _ak().stock_board_industry_cons_em(symbol=name)
    except Exception:  # noqa: BLE001
        return []
    if df is None or len(df) == 0:
        return []
    col = {c: c for c in df.columns}

    def _pick(*names):
        for n in names:
            if n in col:
                return n
        return None

    c_code = _pick("代码", "股票代码")
    c_name = _pick("名称", "股票名称")
    c_pct = _pick("涨跌幅")
    c_amt = _pick("成交额")
    if not c_code or not c_name:
        return []
    out = []
    for _, r in df.iterrows():
        try:
            out.append({"code": str(r[c_code]).zfill(6), "name": str(r[c_name]),
                        "symbol": _sym(r[c_code]),
                        "pct": float(r[c_pct]) if c_pct else 0.0,
                        "amount": float(r[c_amt]) if c_amt else 0.0})
        except Exception:  # noqa: BLE001
            continue
    return out


def _tencent_quotes(symbols):
    try:
        try:
            from ui.tab_flow_race import fetch_tencent_batch
        except ImportError:
            from src.ui.tab_flow_race import fetch_tencent_batch
        return fetch_tencent_batch(symbols) or {}
    except Exception:  # noqa: BLE001
        return {}


def _enrich(rows):
    """用腾讯批量行情补全涨跌幅/成交额（新浪成分接口盘后常返回 0）"""
    if not rows:
        return rows
    need = [r for r in rows if not r.get("pct") and not r.get("amount")]
    if len(need) < len(rows) * 0.5:
        return rows
    q = _tencent_quotes([r["symbol"] for r in rows])
    if not q:
        return rows
    for r in rows:
        item = q.get(r["symbol"]) or {}
        if not item:
            continue
        r["pct"] = float(item.get("pct") or r.get("pct") or 0.0)
        r["name"] = item.get("name") or r.get("name")
        if not r.get("amount"):
            r["amount"] = float(item.get("amt") or 0.0) * 1e4
    return rows


def _csindex_members(name):
    """中证指数成分（映射命中时，带 7 天磁盘缓存）→ 腾讯批量行情补涨跌幅/成交额"""
    idx = CSINDEX_MAP.get(name)
    if not idx:
        return []
    cache = os.path.expanduser(f"~/.stockyidong_csindex_{idx}.json")
    rows = []
    try:
        if os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 7 * 86400:
            with open(cache, encoding="utf-8") as f:
                rows = json.load(f) or []
    except Exception:  # noqa: BLE001
        rows = []
    if not rows:
        for _i in range(2):
            try:
                df = _ak().index_stock_cons_csindex(symbol=idx)
            except Exception:  # noqa: BLE001
                df = None
            if df is not None and len(df):
                for _, r in df.iterrows():
                    c = str(r.get("成分券代码") or "").zfill(6)
                    if len(c) == 6 and c.isdigit():
                        rows.append({"code": c, "symbol": _sym(c),
                                     "name": str(r.get("成分券名称") or c),
                                     "pct": 0.0, "amount": 0.0})
                break
            time.sleep(0.6)
        if rows:
            try:
                with open(cache, "w", encoding="utf-8") as f:
                    json.dump(rows, f, ensure_ascii=False)
            except Exception:  # noqa: BLE001
                pass
    rows = _enrich([dict(r) for r in rows])
    rows.sort(key=lambda x: -x.get("amount", 0))
    return rows


# 同花顺行业名 → 新浪行业名（同名/近似时使用新浪真实成分）
_SINA_ALIAS = {
    "白酒": "酿酒行业", "饮料制造": "酿酒行业", "食品加工制造": "食品行业",
    "银行": "金融行业", "证券": "金融行业", "保险": "金融行业",
    "化学制药": "生物制药", "生物制品": "生物制药", "中药": "生物制药",
    "医疗服务": "医疗器械", "医疗器械": "医疗器械", "医药商业": "生物制药",
    "半导体": "电子器件", "元件": "电子器件", "光学光电子": "电子器件",
    "消费电子": "电子器件", "其他电子": "电子器件", "电子化学品": "化工行业",
    "计算机设备": "电子信息", "软件开发": "电子信息", "IT服务": "电子信息",
    "通信设备": "电子信息", "通信服务": "电子信息",
    "汽车整车": "汽车制造", "汽车零部件": "汽车制造", "汽车服务及其他": "汽车制造",
    "电池": "电子器件", "光伏设备": "发电设备", "风电设备": "发电设备",
    "电网设备": "发电设备", "电力": "电力行业", "燃气": "供水供气",
    "煤炭开采加工": "煤炭行业", "石油加工贸易": "石油行业",
    "油气开采及服务": "石油行业", "化学原料": "化工行业", "化学制品": "化工行业",
    "化学纤维": "化工行业", "塑料制品": "化工行业", "橡胶制品": "化工行业",
    "农化制品": "农药化肥", "钢铁": "钢铁行业", "工业金属": "有色金属",
    "小金属": "有色金属", "贵金属": "有色金属", "能源金属": "有色金属",
    "金属新材料": "有色金属", "非金属材料": "建筑建材", "建筑材料": "建筑建材",
    "建筑装饰": "建筑建材", "房地产": "房地产", "机械设备": "机械行业",
    "通用设备": "机械行业", "专用设备": "机械行业", "自动化设备": "机械行业",
    "工程机械": "机械行业", "电机": "机械行业", "轨交设备": "机械行业",
    "军工装备": "飞机制造", "军工电子": "飞机制造", "文化传媒": "传媒娱乐",
    "游戏": "传媒娱乐", "影视院线": "传媒娱乐", "零售": "商业百货",
    "贸易": "物资外贸", "互联网电商": "商业百货", "物流": "交通运输",
    "公路铁路运输": "公路桥梁", "港口航运": "交通运输", "机场航运": "公路桥梁",
    "环保设备": "环保行业", "环境治理": "环保行业", "种植业与林业": "农林牧渔",
    "养殖业": "农林牧渔", "农产品加工": "农林牧渔", "煤炭": "煤炭行业",
}


def _sina_members(name):
    sina_name = _SINA_ALIAS.get(name)
    if not sina_name:
        return []
    try:
        try:
            from ui.tab_flow_race import fetch_sina_industries
        except ImportError:
            from src.ui.tab_flow_race import fetch_sina_industries
        inds = fetch_sina_industries() or []
    except Exception:  # noqa: BLE001
        return []
    code = next((i["code"] for i in inds if i.get("name") == sina_name), None)
    if not code:
        return []
    try:
        try:
            from ui.tab_flow_race import fetch_industry_constituents
        except ImportError:
            from src.ui.tab_flow_race import fetch_industry_constituents
        return fetch_industry_constituents(code, num=200) or []
    except Exception:  # noqa: BLE001
        return []


def _sort_members(rows):
    """成分股排序：成交额降序；退市/无成交的沉底，盘前全 0 时按涨跌幅排"""
    def key(r):
        nm = r.get("name") or ""
        delisted = 1 if ("退" in nm or "退市" in nm) else 0
        return (delisted, -float(r.get("amount") or 0), -float(r.get("pct") or 0))
    return sorted(rows, key=key)


def board_members(board):
    """板块成分股 → (rows, note)

    rows: [{symbol, code, name, pct, amount}]，按成交额降序
    note: 数据来源说明（用于状态栏提示）
    """
    name = (board or {}).get("name") or ""
    if not name:
        return [], ""
    rows = _em_members(name)
    if rows:
        return _sort_members(rows), "东财行业成分（真实）"
    rows = _csindex_members(name)
    if rows:
        return _sort_members(rows), f"中证指数成分 {CSINDEX_MAP.get(name, '')} + 腾讯实时行情"
    rows = _sina_members(name)
    if rows:
        rows = _enrich([dict(r) for r in rows])
        return _sort_members(rows), f"新浪行业「{_SINA_ALIAS.get(name, '')}」成分（近似分类 + 腾讯行情）"
    return [], "该板块成分股源暂不可用（东财被拦截 / 无中证映射），仅显示板块指数"


def score_text(board):
    """评分摘要文本（状态栏 / 标题用）"""
    if not board:
        return ""
    p = board.get("parts") or {}
    return (f"近2年综合评分 {board.get('score', 0):.0f} 分（第 {board.get('rank', '-')} 名）"
            f"｜动量 {p.get('动量', 0):.0f} 资金 {p.get('资金', 0):.0f} "
            f"基金 {p.get('基金', 0):.0f} 热钱 {p.get('热钱', 0):.0f} "
            f"热点 {p.get('热点', 0):.0f}"
            f"｜2年 {board.get('ret2y', 0):+.1f}% 60日 {board.get('ret60', 0):+.1f}%"
            f"｜日均额 {board.get('amt20', 0):.0f} 亿")
