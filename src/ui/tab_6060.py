# -*- coding: utf-8 -*-
"""🕯️ 6060 面板 — 60分钟K线 × 60周期均线（≈日线15日均线）

判断逻辑（参考情绪区间 6060 与主流量化）：
  - 60分钟收盘 > MA60(60根)         → 多方（上方）
  - 最近 1-5 根内由下向上穿越 MA60   → 刚上穿（转强）
  - 现价在 MA60 上方 0~1.5% 且均线走平/向下 → 贴线上方（将下穿，警戒）
  - 最近 1-5 根内由上向下穿越 MA60   → 刚下穿（转弱）
  - 现价在 MA60 下方 0~1.5%         → 贴线下方（随时破位）
  - 大批量个股/板块同时下穿          → 大盘大跌风险
  - 大批量上穿                      → 大盘转好

历史对比：
  - 用指数近一年 60 分钟 K 线，统计历史上穿/下穿后 1/3/5 日胜率与均值
  - 6060 多头策略（收盘 > MA60 持有）收益 vs 买入持有、胜率、最大回撤
  - 保存交易日快照到 ma6060_history，供后续对照

Tkinter 非线程安全：网络请求全部后台线程，UI 更新经 queue + after 轮询。
"""

from __future__ import annotations

import datetime
import json
import os
import queue
import sqlite3
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import requests

BG = "#0f1115"
PANEL = "#161a20"
FG = "#ECEFF1"
DIM = "#90A4AE"
RED = "#EF5350"
GREEN = "#66BB6A"
GOLD = "#FFD54F"
BLUE = "#64B5F6"
ORANGE = "#FFA726"

_TREE_STYLE = "6060.Treeview"
_HEAD_STYLE = "6060.Treeview.Heading"

_STATE_ORDER = ["刚下穿", "贴线下方", "下方近", "下方远",
                "贴线上方", "上方近", "上方远", "刚上穿"]
_STATE_COLOR = {
    "刚下穿": GREEN, "贴线下方": "#81C784", "下方近": "#A5D6A7",
    "下方远": "#B0BEC5", "贴线上方": ORANGE, "上方近": "#EF9A9A",
    "上方远": RED, "刚上穿": "#C62828",
}

_INDEXES = [
    ("上证指数", "sh000001"),
    ("深证成指", "sz399001"),
    ("创业板指", "sz399006"),
    ("科创50", "sh000688"),
    ("沪深300", "sh000300"),
    ("上证50", "sh000016"),
    ("中证500", "sh000905"),
    ("中证1000", "sh000852"),
]

_UNIVERSE_OPTIONS = ["沪深300", "沪深300+中证500", "全市场抽样800"]

# 板块指数（新浪 60 分钟 K 线；本机东财板块接口不可用，故用中证/国证行业与主题指数）
_SECTORS = [
    ("中证能源", "sh000928", "行业"), ("中证材料", "sh000929", "行业"),
    ("中证工业", "sh000930", "行业"), ("中证可选", "sh000931", "行业"),
    ("中证消费", "sh000932", "行业"), ("中证医药", "sh000933", "行业"),
    ("中证金融", "sh000934", "行业"), ("中证信息", "sh000935", "行业"),
    ("中证电信", "sh000936", "行业"), ("中证公用", "sh000937", "行业"),
    ("农林牧渔", "sz399231", "行业"), ("采矿", "sz399232", "行业"),
    ("制造", "sz399233", "行业"), ("水电", "sz399234", "行业"),
    ("建筑", "sz399235", "行业"), ("批零", "sz399236", "行业"),
    ("运输", "sz399237", "行业"), ("房地产", "sz399238", "行业"),
    ("IT", "sz399239", "行业"), ("金融", "sz399240", "行业"),
    ("国证有色", "sz399395", "主题"), ("国证食品", "sz399396", "主题"),
    ("国证医药", "sz399394", "主题"), ("中证军工", "sz399967", "主题"),
    ("证券公司", "sz399975", "主题"), ("中证银行", "sz399986", "主题"),
    ("中证医疗", "sz399989", "主题"), ("中证白酒", "sz399997", "主题"),
    ("中证新能", "sz399808", "主题"), ("中证传媒", "sz399971", "主题"),
    ("中证环保", "sz399973", "主题"), ("CS新能车", "sz399976", "主题"),
    ("国证芯片", "sz980017", "主题"), ("新能电池", "sz980032", "主题"),
    ("医疗健康", "sz980016", "主题"),
]

_UNIV_CACHE: dict[str, list] = {}
_UNIV_LOCK = threading.Lock()

# 回溯对象：指数成分池 → 成分指数代码；自身历史用代表指数
_POOL_CONSTITUENTS = {
    "沪深300": ["000300"],
    "上证50": ["000016"],
    "中证500": ["000905"],
    "中证1000": ["000852"],
    "中证2000": ["932000"],
    "科创": ["000688", "000698"],
    "创业板指": ["399006"],
    "沪深300+中证500": ["000300", "000905"],
}
_POOL_INDEX = {
    "沪深300": ("沪深300", "sh000300"),
    "上证50": ("上证50", "sh000016"),
    "中证500": ("中证500", "sh000905"),
    "中证1000": ("中证1000", "sh000852"),
    "中证2000": ("国证2000(参考)", "sz399303"),
    "科创": ("科创50", "sh000688"),
    "创业板指": ("创业板指", "sz399006"),
    "沪深300+中证500": ("沪深300", "sh000300"),
    "全市场抽样800": ("上证指数", "sh000001"),
}
_POOL_KEYS = list(_POOL_CONSTITUENTS.keys()) + ["全市场抽样800"]

_MPL_READY = False


def _mpl():
    """惰性初始化 matplotlib（中文字体），返回 (np, Figure, Canvas, filedialog)。"""
    global _MPL_READY
    import matplotlib
    matplotlib.use("TkAgg")
    import numpy as np
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib import font_manager
    from tkinter import filedialog
    if not _MPL_READY:
        for fp in ("/System/Library/Fonts/PingFang.ttc",
                   "/System/Library/Fonts/STHeiti Medium.ttc",
                   "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"):
            try:
                if os.path.exists(fp):
                    font_manager.fontManager.addfont(fp)
                    nm = font_manager.FontProperties(fname=fp).get_name()
                    matplotlib.rcParams["font.sans-serif"] = [nm, "DejaVu Sans"]
                    break
            except Exception:
                pass
        matplotlib.rcParams["axes.unicode_minus"] = False
        matplotlib.rcParams["font.weight"] = "normal"
        _MPL_READY = True
    return np, Figure, FigureCanvasTkAgg, filedialog


# ═══════════════════════════════════════════════════════════════
# 基础工具
# ═══════════════════════════════════════════════════════════════
def _in_trading_hours(now=None) -> bool:
    """A 股连续竞价时段：工作日 9:30-11:30、13:00-15:00。"""
    now = now or datetime.datetime.now()
    if now.weekday() >= 5:
        return False
    hm = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= hm <= 11 * 60 + 30) or (13 * 60 <= hm <= 15 * 60)


def _signed(v, nd=2) -> str:
    try:
        return f"{float(v):+.{nd}f}%"
    except Exception:
        return "—"


def _norm_code(code) -> str:
    s = str(code).strip().split(".")[0]
    return s.zfill(6)[-6:] if s.isdigit() else s


def _stock_sina_symbol(code: str) -> str | None:
    """A 股代码 → 新浪 symbol；北交所/其它返回 None。"""
    code = _norm_code(code)
    if code.startswith(("6", "9")):
        return "sh" + code
    if code.startswith(("0", "3")):
        return "sz" + code
    return None


def _fmt_price(v) -> str:
    try:
        v = float(v)
        return f"{v:.2f}" if v < 1000 else f"{v:.0f}"
    except Exception:
        return "—"


# ═══════════════════════════════════════════════════════════════
# 数据抓取
# ═══════════════════════════════════════════════════════════════
def _fetch_sina_60m(symbol: str, datalen: int = 900):
    """新浪 60 分钟 K 线 → (closes, bars)。失败返回 ([], [])。"""
    url = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"CN_MarketData.getKLineData?symbol={symbol}&scale=60&ma=no&datalen={datalen}")
    for attempt in range(2):
        try:
            r = requests.get(url, timeout=8)
            if r.status_code != 200 or not r.text.strip():
                raise ValueError(f"HTTP {r.status_code}")
            raw = json.loads(r.text)
            if not isinstance(raw, list) or len(raw) < 70:
                raise ValueError(f"K线不足({len(raw) if isinstance(raw, list) else 0})")
            bars = [{"day": x.get("day", ""), "close": float(x["close"])}
                    for x in raw if x.get("close") not in (None, "", "--")]
            return [b["close"] for b in bars], bars
        except Exception:
            if attempt == 0:
                time.sleep(0.35)
    return [], []


def _fetch_sector_60m(symbol: str):
    """板块指数 60 分钟收盘序列（新浪）。"""
    return _fetch_sina_60m(symbol, 300)


def _load_universe(kind: str) -> list[tuple[str, str]]:
    """股票池 → [(code, name)]，带进程内缓存。"""
    with _UNIV_LOCK:
        if kind in _UNIV_CACHE:
            return _UNIV_CACHE[kind]
    rows: list[tuple[str, str]] = []
    try:
        if kind in _POOL_CONSTITUENTS:
            from ui.tab_wide_base import fetch_constituents
            for idx in _POOL_CONSTITUENTS[kind]:
                for r in fetch_constituents(idx):
                    c = _norm_code(r.get("code", ""))
                    n = str(r.get("name", "") or "").strip()
                    if c and n and _stock_sina_symbol(c):
                        rows.append((c, n))
        else:  # 全市场抽样
            from utils.config import DB_PATH
            conn = sqlite3.connect(DB_PATH, timeout=8)
            try:
                cur = conn.execute(
                    "SELECT code, name FROM market_codes WHERE code GLOB '[0-9]*' ORDER BY code")
                all_rows = cur.fetchall()
            finally:
                conn.close()
            step = max(1, len(all_rows) // 800)
            for i in range(0, len(all_rows), step):
                c, n = all_rows[i][0], str(all_rows[i][1] or "")
                if not _stock_sina_symbol(c):
                    continue
                if any(x in n for x in ("ST", "退", "PT")):
                    continue
                rows.append((_norm_code(c), n))
    except Exception as e:
        print(f"[6060] 股票池加载失败: {str(e)[:100]}")
    # 去重
    seen = set()
    uniq = []
    for c, n in rows:
        if c in seen:
            continue
        seen.add(c)
        uniq.append((c, n))
    with _UNIV_LOCK:
        _UNIV_CACHE[kind] = uniq
    return uniq


# ═══════════════════════════════════════════════════════════════
# 6060 计算
# ═══════════════════════════════════════════════════════════════
def _ma_series(closes: list[float], window: int = 60):
    n = len(closes)
    if n < window:
        return [None] * n
    ma = [None] * n
    s = sum(closes[:window])
    ma[window - 1] = s / window
    for i in range(window, n):
        s += closes[i] - closes[i - window]
        ma[i] = s / window
    return ma


def _classify_state(cur, m, bias, slope, up_ago, dn_ago):
    """6060 状态分类（当前/历史共用）。"""
    if cur < m:
        if dn_ago is not None and dn_ago <= 5:
            return "刚下穿", "risk"
        if bias >= -1.0:
            return "贴线下方", "risk"
        if bias >= -3.0:
            return "下方近", "warn"
        return "下方远", "dim"
    if up_ago is not None and up_ago <= 5:
        return "刚上穿", "bull"
    if bias <= 1.0:
        return "贴线上方", ("warn" if slope <= 0 else "mid")
    if bias <= 3.0:
        return "上方近", "mid"
    return "上方远", "bull"


def _analyze_closes(closes: list[float]) -> dict | None:
    """单标的 6060 状态。"""
    n = len(closes)
    if n < 80:
        return None
    ma = _ma_series(closes, 60)
    cur, m = closes[-1], ma[-1]
    if not m:
        return None
    bias = (cur / m - 1) * 100
    m_prev = ma[-6] if n >= 66 and ma[-6] else m
    slope = (m / m_prev - 1) * 100 if m_prev else 0.0

    up_ago = dn_ago = None
    for i in range(n - 1, 59, -1):
        if ma[i] is None or ma[i - 1] is None:
            continue
        if up_ago is None and closes[i - 1] <= ma[i - 1] and closes[i] > ma[i]:
            up_ago = n - 1 - i
        if dn_ago is None and closes[i - 1] >= ma[i - 1] and closes[i] < ma[i]:
            dn_ago = n - 1 - i
        if up_ago is not None and dn_ago is not None:
            break

    state, level = _classify_state(cur, m, bias, slope, up_ago, dn_ago)
    chg1 = (cur / closes[-2] - 1) * 100 if n >= 2 else 0.0
    chg5 = (cur / closes[-6] - 1) * 100 if n >= 6 else 0.0
    return {
        "price": cur, "ma60": m, "bias": bias, "slope": slope,
        "up_ago": up_ago, "dn_ago": dn_ago,
        "state": state, "level": level,
        "chg1": chg1, "chg5": chg5,
        "above": cur >= m,
    }


def _aggregate(items: list[dict]) -> dict:
    """聚合市场/板块广度。"""
    n = len(items)
    if not n:
        return {"n": 0}
    above = sum(1 for x in items if x["above"])
    near_dn = sum(1 for x in items if x["state"] == "贴线下方")
    near_up = sum(1 for x in items if x["state"] == "贴线上方")
    just_dn = sum(1 for x in items if x["state"] == "刚下穿")
    just_up = sum(1 for x in items if x["state"] == "刚上穿")
    dn5 = sum(1 for x in items
              if (not x["above"]) and x["dn_ago"] is not None and x["dn_ago"] <= 5)
    up5 = sum(1 for x in items
              if x["above"] and x["up_ago"] is not None and x["up_ago"] <= 5)
    slope_dn = sum(1 for x in items if x["slope"] < -0.1)
    return {
        "n": n,
        "above": above, "above_pct": above / n * 100,
        "near_dn": near_dn, "near_dn_pct": near_dn / n * 100,
        "near_up": near_up, "near_up_pct": near_up / n * 100,
        "just_dn": just_dn, "just_up": just_up,
        "dn5": dn5, "dn5_pct": dn5 / n * 100,
        "up5": up5, "up5_pct": up5 / n * 100,
        "slope_dn_pct": slope_dn / n * 100,
        "avg_bias": sum(x["bias"] for x in items) / n,
    }


def _daily_states(bars: list[dict]) -> dict:
    """单标的按日（每日最后一根 60 分钟）的 6060 状态 → {date: {...}}"""
    if not bars or len(bars) < 80:
        return {}
    closes = [b["close"] for b in bars]
    n = len(closes)
    ma = _ma_series(closes, 60)
    cross_up = [False] * n
    cross_dn = [False] * n
    for i in range(60, n):
        if ma[i] is None or ma[i - 1] is None:
            continue
        cross_up[i] = closes[i - 1] <= ma[i - 1] and closes[i] > ma[i]
        cross_dn[i] = closes[i - 1] >= ma[i - 1] and closes[i] < ma[i]
    # 每个交易日取最后一根
    last_idx = {}
    for i, b in enumerate(bars):
        d = str(b.get("day", ""))[:10]
        if len(d) == 10:
            last_idx[d] = i
    out = {}
    for d, i in last_idx.items():
        if i < 60 or ma[i] is None:
            continue
        above = closes[i] >= ma[i]
        bias = (closes[i] / ma[i] - 1) * 100
        out[d] = {
            "above": above, "bias": bias,
            "dn5": (not above) and any(cross_dn[max(0, i - 4):i + 1]),
            "up5": above and any(cross_up[max(0, i - 4):i + 1]),
            "near_dn": (not above) and bias >= -1.0,
            "just_dn": cross_dn[i], "just_up": cross_up[i],
            "close": closes[i], "ma60": ma[i],
        }
    return out


def _aggregate_daily(daily_list: list[dict]) -> list[dict]:
    """多个标的按日聚合 → [{date,n,above_pct,dn5,up5,...}]（日期倒序）"""
    agg = {}
    for st in daily_list:
        for d, s in st.items():
            a = agg.setdefault(d, {"n": 0, "above": 0, "dn5": 0, "up5": 0,
                                   "near_dn": 0, "just_dn": 0, "just_up": 0,
                                   "bias": 0.0})
            a["n"] += 1
            a["above"] += 1 if s["above"] else 0
            a["dn5"] += 1 if s["dn5"] else 0
            a["up5"] += 1 if s["up5"] else 0
            a["near_dn"] += 1 if s["near_dn"] else 0
            a["just_dn"] += 1 if s["just_dn"] else 0
            a["just_up"] += 1 if s["just_up"] else 0
            a["bias"] += s["bias"]
    rows = []
    for d, a in agg.items():
        n = a["n"]
        rows.append({
            "date": d, "n": n,
            "above_pct": a["above"] / n * 100,
            "dn5": a["dn5"], "up5": a["up5"],
            "near_dn": a["near_dn"],
            "just_dn": a["just_dn"], "just_up": a["just_up"],
            "avg_bias": a["bias"] / n,
        })
    rows.sort(key=lambda r: r["date"], reverse=True)
    # 剔除样本过少的早期日期（各标的 60 分钟历史长度不一致会造成噪声）
    if rows:
        cut = max(5, int(max(r["n"] for r in rows) * 0.55))
        rows = [r for r in rows if r["n"] >= cut]
    return rows


_POOL_DAILY_CACHE: dict = {}
_POOL_DAILY_LOCK = threading.Lock()
_POOL_DAILY_BUSY: set = set()

# 宽基 ETF 直接映射到对应指数成分，保证广度覆盖完整
_ETF_POOL_MAP = {
    "510300": "沪深300", "510050": "上证50", "510500": "中证500",
    "512100": "中证1000", "563300": "中证2000",
    "588000": "科创", "159915": "创业板指",
}


def get_pool_daily(spec: str = "沪深300", max_age: int = 900) -> list[dict]:
    """指定指数池/ETF 的成分股按日 6060 广度 + 平均乖离（供 ENE 附图复用，带缓存）。

    spec 支持指数池名称，或 "ETF:510300" 形式。
    """
    if spec.startswith("ETF:"):
        mapped = _ETF_POOL_MAP.get(spec[4:])
        if mapped:
            return get_pool_daily(mapped, max_age)
    cached = _POOL_DAILY_CACHE.get(spec) or {}
    rows = cached.get("rows") or []
    if rows and time.time() - cached.get("ts", 0) < max_age:
        return rows
    with _POOL_DAILY_LOCK:
        if spec in _POOL_DAILY_BUSY:
            return rows
        _POOL_DAILY_BUSY.add(spec)
    try:
        if spec.startswith("ETF:"):
            try:
                from ui.tab_wide_base import fetch_etf_holdings
            except Exception:
                from src.ui.tab_wide_base import fetch_etf_holdings
            hold, _q = fetch_etf_holdings(spec[4:])
            universe = [(r["code"], r["name"]) for r in hold[:60]]
        else:
            universe = _load_universe(spec)
        # 中证2000 全量 2000 只过重，均匀抽样 800 只，保证速度与代表性
        if spec == "中证2000" and len(universe) > 800:
            step = len(universe) / 800
            universe = [universe[int(i * step)] for i in range(800)]
        daily = []

        def work(it):
            code, _name = it
            sym = _stock_sina_symbol(code)
            if not sym:
                return
            _c, bars = _fetch_sina_60m(sym, 800)
            st = _daily_states(bars)
            if st:
                daily.append(st)

        with ThreadPoolExecutor(max_workers=12) as ex:
            list(ex.map(work, universe))
        rows = _aggregate_daily(daily)
        if rows:
            _POOL_DAILY_CACHE[spec] = {"ts": time.time(), "rows": rows}
        return rows
    finally:
        with _POOL_DAILY_LOCK:
            _POOL_DAILY_BUSY.discard(spec)


def get_hs300_daily(max_age: int = 900) -> list[dict]:
    return get_pool_daily("沪深300", max_age)


_VAL_CACHE: dict = {}


def get_market_valuation(max_age: int = 3600) -> list[dict]:
    """全A估值：中位 PE-TTM + 近10年分位（乐咕）。"""
    cached = _VAL_CACHE
    if cached.get("rows") and time.time() - cached.get("ts", 0) < max_age:
        return cached["rows"]
    rows = []
    try:
        import akshare as ak
        d = ak.stock_a_ttm_lyr()
        for _, r in d.tail(300).iterrows():
            q = r.get("quantileInRecent10YearsMiddlePeTtm")
            try:
                q = float(q or 0)
                if q > 1:
                    q /= 100.0
            except Exception:
                q = 0.0
            rows.append({"date": str(r["date"])[:10],
                         "pe": float(r["middlePETTM"]),
                         "q10": q})
        _VAL_CACHE.update({"ts": time.time(), "rows": rows})
    except Exception as e:
        print(f"[估值] 获取失败: {str(e)[:80]}")
    return rows


_MACRO_CACHE: dict = {}


def get_macro_series(key: str, max_age: int = 1800) -> list[dict]:
    """宏观资金序列：amount=全A成交量, north=北向, margin=沪市融资净买入, national=宽基ETF成交额。"""
    cached = _MACRO_CACHE.get(key) or {}
    if cached.get("rows") and time.time() - cached.get("ts", 0) < max_age:
        return cached["rows"]
    rows = []
    try:
        import pandas as pd
        import akshare as ak
        if key == "amount":
            frames = []
            for sym in ("sh000001", "sz399001"):
                d = ak.stock_zh_index_daily(symbol=sym)[["date", "volume"]]
                frames.append(d)
            m = pd.concat(frames).groupby("date", as_index=False)["volume"].sum()
            for _, r in m.tail(260).iterrows():
                rows.append({"date": str(r["date"])[:10],
                             "value": float(r["volume"]) / 1e8,
                             "unit": "亿股", "label": "全A成交量"})
        elif key == "north":
            d = ak.stock_hsgt_hist_em(symbol="北向资金")
            d = d.dropna(subset=["当日成交净买额"]).tail(260)
            for _, r in d.iterrows():
                rows.append({"date": str(r["日期"])[:10],
                             "value": float(r["当日成交净买额"]),
                             "unit": "亿元", "label": "北向净买入"})
        elif key == "margin":
            end = datetime.date.today().strftime("%Y%m%d")
            d = ak.stock_margin_sse(start_date="20240101", end_date=end)
            d = d.sort_values("信用交易日期")
            bal = d["融资余额"].astype(float) / 1e8
            diff = bal.diff()
            for dt, v in zip(d["信用交易日期"].astype(str), diff):
                if pd.isna(v):
                    continue
                rows.append({"date": dt[:4] + "-" + dt[4:6] + "-" + dt[6:8],
                             "value": float(v),
                             "unit": "亿元", "label": "沪市融资净买入"})
            rows = rows[-260:]
        elif key == "national":
            from collections import defaultdict
            agg = defaultdict(float)
            for etf in ("sh510300", "sh510050", "sh510500", "sh588000"):
                try:
                    d = ak.fund_etf_hist_sina(symbol=etf)
                except Exception:
                    continue
                for _, r in d.tail(260).iterrows():
                    try:
                        agg[str(r["date"])[:10]] += float(r.get("amount", 0) or 0) / 1e8
                    except Exception:
                        pass
            for dt in sorted(agg)[-260:]:
                rows.append({"date": dt, "value": agg[dt],
                             "unit": "亿元", "label": "宽基ETF成交额(国家队参考)"})
    except Exception as e:
        print(f"[宏观资金] {key} 获取失败: {str(e)[:80]}")
        rows = []
    if rows:
        _MACRO_CACHE[key] = {"ts": time.time(), "rows": rows}
    return rows


def _day_risk(r: dict) -> str:
    """按日广度给风险标签。"""
    n = max(1, r.get("n", 1))
    if r["dn5"] / n >= 0.08 or r["near_dn"] / n >= 0.12 or r["above_pct"] < 35:
        return "🚨 高"
    if r["dn5"] / n >= 0.04 or r["near_dn"] / n >= 0.06 or r["above_pct"] < 50:
        return "⚠️ 警戒"
    if r["up5"] / n >= 0.06 and r["above_pct"] >= 60:
        return "🟢 转好"
    return "🌤️ 中性"


def _self_history(bars: list[dict]) -> list[dict]:
    """单指数/板块自身按日 6060 明细（日期倒序）。"""
    if not bars or len(bars) < 80:
        return []
    closes = [b["close"] for b in bars]
    n = len(closes)
    ma = _ma_series(closes, 60)
    last_idx = {}
    for i, b in enumerate(bars):
        d = str(b.get("day", ""))[:10]
        if len(d) == 10:
            last_idx[d] = i
    rows = []
    for d, i in sorted(last_idx.items(), reverse=True):
        if i < 61 or ma[i] is None:
            continue
        up_ago = dn_ago = None
        for j in range(i, 59, -1):
            if ma[j] is None or ma[j - 1] is None:
                continue
            if up_ago is None and closes[j - 1] <= ma[j - 1] and closes[j] > ma[j]:
                up_ago = i - j
            if dn_ago is None and closes[j - 1] >= ma[j - 1] and closes[j] < ma[j]:
                dn_ago = i - j
            if up_ago is not None and dn_ago is not None:
                break
        bias = (closes[i] / ma[i] - 1) * 100
        p5 = ma[i - 5] if i - 5 >= 0 else ma[i]
        slope = (ma[i] / p5 - 1) * 100 if p5 else 0
        state, level = _classify_state(closes[i], ma[i], bias, slope, up_ago, dn_ago)
        chg = (closes[i] / closes[i - 4] - 1) * 100 if i >= 4 else 0
        rows.append({"date": d, "close": closes[i], "ma60": ma[i],
                     "bias": bias, "state": state, "level": level,
                     "up_ago": up_ago, "dn_ago": dn_ago, "chg_day": chg})
    return rows


def _risk_verdict(stock_agg: dict, sector_agg: dict) -> tuple[str, str, str]:
    """综合个股 + 板块 → (等级, 原因, 操作建议)"""
    sa = stock_agg or {}
    se = sector_agg or {}
    if not sa.get("n") and not se.get("n"):
        return "⚪ 数据不足", "暂无有效样本", "先点击「扫描6060」。"

    above = sa.get("above_pct", 50)
    dn5 = sa.get("dn5_pct", 0)
    ndn = sa.get("near_dn_pct", 0)
    up5 = sa.get("up5_pct", 0)
    s_dn5 = se.get("dn5_pct", 0)
    s_ndn = se.get("near_dn_pct", 0)

    score = 0
    score += 2 if dn5 >= 8 else (1 if dn5 >= 4 else 0)
    score += 2 if ndn >= 12 else (1 if ndn >= 6 else 0)
    score += 2 if above < 35 else (1 if above < 50 else 0)
    score += 2 if s_dn5 >= 12 else (1 if s_dn5 >= 6 else 0)
    score += 1 if s_ndn >= 15 else 0

    if score >= 5:
        level = "🚨 高风险"
        why = (f"个股站上MA60仅 {above:.0f}%，近5根下穿 {dn5:.1f}%、"
               f"贴线下方 {ndn:.1f}%；板块下穿 {s_dn5:.1f}%")
        advice = ("减仓至 3 成以下；已跌破 60 分钟 MA60 的持仓先减半，反抽不站回均线则清仓；"
                  "不左侧抄底，等出现「大批量上穿」或指数收回 MA60 再考虑。")
    elif score >= 3:
        level = "⚠️ 警戒"
        why = (f"个股站上MA60 {above:.0f}%，近5根下穿 {dn5:.1f}%、"
               f"贴线下方 {ndn:.1f}%；板块下穿 {s_dn5:.1f}%")
        advice = ("仓位降到 5 成以内；贴线下方个股优先处理，跌破当根 60 分钟 K 线低点减仓；"
                  "重点关注 10:30 / 14:00 两个时段是否扩散下穿。")
    elif up5 >= 6 and above >= 60:
        level = "🟢 转好"
        why = (f"个股站上MA60 {above:.0f}%，近5根上穿 {up5:.1f}%"
               f"（{sa.get('up5', 0)} 只），板块上穿 {se.get('up5_pct', 0):.1f}%")
        advice = ("可加到 7 成；优先刚上穿且所属板块同步上穿的个股，回踩 MA60 不破可低吸；"
                  "若上穿家数快速回落则停止加仓。")
    else:
        level = "🌤️ 中性"
        why = (f"个股站上MA60 {above:.0f}%，近5根上穿 {up5:.1f}% / 下穿 {dn5:.1f}%，"
               f"贴线上方 {sa.get('near_up_pct', 0):.1f}%")
        advice = ("维持 5 成左右；不追高，等「上穿家数」明显大于「下穿家数」再加仓，"
                  "反之先减仓。")
    return level, why, advice


# ═══════════════════════════════════════════════════════════════
# 指数历史对比 / 策略回测
# ═══════════════════════════════════════════════════════════════
def _fwd_stats(events: list[dict], key: int, want_down: bool = False) -> dict:
    vals = [e[key] for e in events if e.get(key) is not None]
    if not vals:
        return {"n": 0}
    if want_down:
        win = sum(1 for v in vals if v < 0) / len(vals) * 100
    else:
        win = sum(1 for v in vals if v > 0) / len(vals) * 100
    return {"n": len(vals), "win": win, "avg": sum(vals) / len(vals)}


def _index_history(symbol: str, cur_bias=None, cur_slope=None, datalen: int = 900):
    """指数 6060 历史：上穿/下穿后 1/3/5 日表现 + 多头策略回测 + 同类状态。"""
    closes, _ = _fetch_sina_60m(symbol, datalen)
    if len(closes) < 160:
        return None
    n = len(closes)
    ma = _ma_series(closes, 60)
    up_events, dn_events, sim_events = [], [], []
    for i in range(60, n - 1):
        if ma[i] is None or ma[i - 1] is None:
            continue
        up = closes[i - 1] <= ma[i - 1] and closes[i] > ma[i]
        dn = closes[i - 1] >= ma[i - 1] and closes[i] < ma[i]
        ev = {}
        for k in (4, 12, 20):
            j = i + k
            ev[k] = (closes[j] / closes[i] - 1) * 100 if j < n else None
        if up:
            up_events.append(ev)
        if dn:
            dn_events.append(ev)
        if cur_bias is not None:
            b = (closes[i] / ma[i] - 1) * 100
            p5 = ma[i - 5] if i - 5 >= 0 else ma[i]
            sl = (ma[i] / p5 - 1) * 100 if p5 else 0
            if abs(b - cur_bias) <= 0.8 and (sl >= 0) == (cur_slope >= 0):
                sim_events.append(ev)

    eq, peak, mdd = 1.0, 1.0, 0.0
    holds, wins = 0, 0
    for i in range(61, n):
        if not ma[i - 1]:
            continue
        if closes[i - 1] > ma[i - 1]:
            r = closes[i] / closes[i - 1] - 1
            eq *= (1 + r)
            holds += 1
            if r > 0:
                wins += 1
            peak = max(peak, eq)
            mdd = min(mdd, eq / peak - 1)
    return {
        "bars": n,
        "up_events": len(up_events), "dn_events": len(dn_events),
        "up1": _fwd_stats(up_events, 4), "up3": _fwd_stats(up_events, 12),
        "up5": _fwd_stats(up_events, 20),
        "dn1": _fwd_stats(dn_events, 4, True), "dn3": _fwd_stats(dn_events, 12, True),
        "dn5": _fwd_stats(dn_events, 20, True),
        "sim_n": len(sim_events),
        "sim3": _fwd_stats(sim_events, 12, True),
        "strat_ret": (eq - 1) * 100,
        "bh_ret": (closes[-1] / closes[60] - 1) * 100,
        "hold_win": (wins / holds * 100) if holds else 0,
        "mdd": mdd * 100,
    }


def _history_text(name: str, h: dict | None, bias=None, slope=None) -> str:
    if not h:
        return f"【{name}】历史数据不足，跳过。"
    lines = [f"【{name} · 60分钟历史对比（约{h['bars']}根）】"]
    if h["up_events"]:
        u1, u3, u5 = h["up1"], h["up3"], h["up5"]
        lines.append(
            f"  上穿 {h['up_events']} 次：后1日胜率 {u1.get('win', 0):.0f}% 均值 "
            f"{u1.get('avg', 0):+.2f}% ｜ 后3日 {u3.get('win', 0):.0f}% "
            f"{u3.get('avg', 0):+.2f}% ｜ 后5日 {u5.get('win', 0):.0f}% "
            f"{u5.get('avg', 0):+.2f}%")
    if h["dn_events"]:
        d1, d3, d5 = h["dn1"], h["dn3"], h["dn5"]
        lines.append(
            f"  下穿 {h['dn_events']} 次：后1日下跌概率 {d1.get('win', 0):.0f}% 均值 "
            f"{d1.get('avg', 0):+.2f}% ｜ 后3日 {d3.get('win', 0):.0f}% "
            f"{d3.get('avg', 0):+.2f}% ｜ 后5日 {d5.get('win', 0):.0f}% "
            f"{d5.get('avg', 0):+.2f}%")
    lines.append(
        f"  6060多头策略：累计 {h['strat_ret']:+.2f}% ｜ 买入持有 {h['bh_ret']:+.2f}% ｜ "
        f"持仓胜率 {h['hold_win']:.0f}% ｜ 最大回撤 {h['mdd']:.2f}%")
    if h["sim_n"] and bias is not None:
        s3 = h["sim3"]
        lines.append(
            f"  同类状态（乖离≈{bias:+.2f}%、均线方向{'向上' if (slope or 0) >= 0 else '向下'}）"
            f"共 {h['sim_n']} 次：后3日下跌概率 {s3.get('win', 0):.0f}% 均值 {s3.get('avg', 0):+.2f}%")
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════
# 历史快照入库
# ═══════════════════════════════════════════════════════════════
def _db():
    from utils.config import DB_PATH
    conn = sqlite3.connect(DB_PATH, timeout=8)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ma6060_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, trade_date TEXT,
            above_pct REAL, near_dn_pct REAL, dn5 INTEGER, up5 INTEGER,
            risk TEXT, n INTEGER, detail TEXT
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ma6060_date ON ma6060_history(trade_date)")
    conn.commit()
    return conn


def _save_snapshot(agg: dict, level: str, detail: dict) -> None:
    """交易时段记录；同一交易日 20 分钟内不重复。"""
    if not _in_trading_hours() or not agg.get("n"):
        return
    now = datetime.datetime.now()
    try:
        conn = _db()
        try:
            row = conn.execute(
                "SELECT ts FROM ma6060_history WHERE trade_date=? ORDER BY id DESC LIMIT 1",
                (now.date().isoformat(),)).fetchone()
            if row:
                last = datetime.datetime.strptime(row[0][:19], "%Y-%m-%d %H:%M:%S")
                if (now - last).total_seconds() < 20 * 60:
                    return
            conn.execute(
                "INSERT INTO ma6060_history(ts,trade_date,above_pct,near_dn_pct,dn5,up5,risk,n,detail)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (now.strftime("%Y-%m-%d %H:%M:%S"), now.date().isoformat(),
                 round(agg.get("above_pct", 0), 2), round(agg.get("near_dn_pct", 0), 2),
                 int(agg.get("dn5", 0)), int(agg.get("up5", 0)),
                 level, int(agg.get("n", 0)), json.dumps(detail, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"[6060] 快照入库失败: {str(e)[:80]}")


def _load_history(limit: int = 30) -> list[tuple]:
    try:
        conn = _db()
        try:
            return conn.execute(
                "SELECT ts,trade_date,above_pct,near_dn_pct,dn5,up5,risk,n "
                "FROM ma6060_history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        finally:
            conn.close()
    except Exception:
        return []


# ═══════════════════════════════════════════════════════════════
# UI
# ═══════════════════════════════════════════════════════════════
def _make_tree(parent, columns, widths, height=14):
    from tkinter import ttk
    st = ttk.Style()
    try:
        st.configure(_TREE_STYLE, font=("", 11, "bold"), rowheight=27)
        st.configure(_HEAD_STYLE, font=("", 11, "bold"))
    except Exception:
        pass
    tv = ttk.Treeview(parent, columns=[c for c, _ in columns],
                      show="headings", height=height, style=_TREE_STYLE)
    for (c, t), w in zip(columns, widths):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="center")
    tv.tag_configure("risk", foreground=GREEN)
    tv.tag_configure("warn", foreground=ORANGE)
    tv.tag_configure("bull", foreground=RED)
    tv.tag_configure("mid", foreground="#EF9A9A")
    tv.tag_configure("dim", foreground=DIM)
    tv.tag_configure("up", foreground=RED)
    tv.tag_configure("dn", foreground=GREEN)
    return tv


def show_6060_panel(root, app=None, parent_frame=None):
    import tkinter as tk
    from tkinter import ttk

    frame = parent_frame or tk.Frame(root, bg=BG)
    frame.configure(bg=BG)

    q: queue.Queue = queue.Queue()

    def pump():
        if not frame.winfo_exists():
            return
        try:
            while True:
                fn = q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            frame.after(120, pump)
        except Exception:
            pass

    frame.after(120, pump)
    post = q.put

    state = {"busy": False, "rows": [], "sectors": [], "indexes": [],
             "agg": {}, "sagg": {}, "hist": {}, "sort_stock": {"col": "", "desc": True},
             "sort_sector": {"col": "", "desc": True}, "font": 11,
             "breadth": {}, "self": {}, "bt_busy": False}

    # ── 顶部 ──
    head = tk.Frame(frame, bg="#101820", height=48)
    head.pack(fill=tk.X)
    head.pack_propagate(False)
    tk.Label(head, text="🕯️ 6060 · 60分钟K线 × 60周期均线（≈日线15日线）",
             font=("", 15, "bold"), bg="#101820", fg=GOLD).pack(
        side=tk.LEFT, padx=14, pady=8)
    status_var = tk.StringVar(value="⏳ 准备扫描…")
    status_lbl = tk.Label(head, textvariable=status_var, font=("", 10),
                          bg="#101820", fg=DIM)
    status_lbl.pack(side=tk.RIGHT, padx=14)

    # ── 工具条 ──
    bar = tk.Frame(frame, bg=PANEL, height=42)
    bar.pack(fill=tk.X, padx=6, pady=(6, 2))
    bar.pack_propagate(False)
    tk.Label(bar, text="个股 + 板块指数 · 上穿/下穿广度 · 历史胜率",
             font=("", 12, "bold"), bg=PANEL, fg=BLUE).pack(side=tk.LEFT, padx=10)

    uni_var = tk.StringVar(value=_UNIVERSE_OPTIONS[0])
    auto_var = tk.BooleanVar(value=False)

    def _scan():
        _start_scan()

    tk.Button(bar, text="🔄 扫描6060", font=("", 11, "bold"), bg="#1565C0",
              fg="white", relief=tk.FLAT, padx=12,
              command=_scan).pack(side=tk.RIGHT, padx=6, pady=5)
    cb = ttk.Combobox(bar, textvariable=uni_var, values=_UNIVERSE_OPTIONS,
                      width=16, state="readonly", font=("", 10))
    cb.pack(side=tk.RIGHT, padx=4, pady=6)
    tk.Label(bar, text="样本", font=("", 10), bg=PANEL, fg=DIM).pack(
        side=tk.RIGHT, padx=(8, 0))
    tk.Checkbutton(bar, text="每3分钟自动（仅交易时段）", variable=auto_var,
                   font=("", 10), bg=PANEL, fg=FG, selectcolor=PANEL,
                   activebackground=PANEL, activeforeground=FG).pack(
        side=tk.RIGHT, padx=8)

    font_var = tk.IntVar(value=11)

    def _set_font(delta):
        font_var.set(max(9, min(22, font_var.get() + delta)))
        fs = font_var.get()
        try:
            st = ttk.Style()
            st.configure(_TREE_STYLE, font=("", fs, "bold"), rowheight=fs + 16)
            st.configure(_HEAD_STYLE, font=("", fs, "bold"))
        except Exception:
            pass
        for w in (advice_txt, hist_txt):
            try:
                w.configure(font=("", fs + 1))
                w.tag_configure("h", foreground=GOLD, font=("", fs + 2, "bold"))
                w.tag_configure("risk", foreground=GREEN, font=("", fs + 2, "bold"))
                w.tag_configure("bull", foreground=RED, font=("", fs + 2, "bold"))
                w.tag_configure("warn", foreground=ORANGE, font=("", fs + 2, "bold"))
            except Exception:
                pass

    tk.Button(bar, text="A-", font=("", 10, "bold"), bg="#37474F", fg=FG,
              relief=tk.FLAT, padx=7,
              command=lambda: _set_font(-1)).pack(side=tk.RIGHT, padx=2)
    tk.Button(bar, text="A+", font=("", 10, "bold"), bg="#37474F", fg=FG,
              relief=tk.FLAT, padx=7,
              command=lambda: _set_font(1)).pack(side=tk.RIGHT, padx=2)
    tk.Label(bar, text="字体", font=("", 9), bg=PANEL, fg=DIM).pack(
        side=tk.RIGHT, padx=(4, 0))

    # ── 汇总区 ──
    sum_box = tk.Frame(frame, bg="#1b2430")
    sum_box.pack(fill=tk.X, padx=6, pady=(2, 0))
    temp_var = tk.StringVar(value="🌡️ 6060 温度 —")
    risk_var = tk.StringVar(value="⏳ 等待扫描")
    tk.Label(sum_box, textvariable=temp_var, font=("", 16, "bold"),
             bg="#1b2430", fg=GOLD, anchor="w").pack(fill=tk.X, padx=12, pady=(6, 0))
    risk_lbl = tk.Label(sum_box, textvariable=risk_var, font=("", 14, "bold"),
                        bg="#1b2430", fg=FG, anchor="w")
    risk_lbl.pack(fill=tk.X, padx=12)
    advice_var = tk.StringVar(value="说明：60分钟收盘站上/跌破 60 根均线，等同日线 15 日均线；"
                                    "大批量下穿=大盘走弱，大批量上穿=大盘转好。")
    tk.Label(sum_box, textvariable=advice_var, font=("", 11), bg="#1b2430",
             fg=FG, anchor="w", justify=tk.LEFT, wraplength=1350).pack(
        fill=tk.X, padx=12, pady=(2, 8))

    # ── Notebook ──
    nb = ttk.Notebook(frame)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # Tab1 大盘研判
    tab1 = tk.Frame(nb, bg=BG)
    nb.add(tab1, text=" 🧭 大盘研判 ")
    idx_cols = [("name", "指数"), ("price", "现价"), ("chg1", "本60m"),
                ("ma60", "MA60"), ("bias", "乖离%"), ("state", "6060状态"),
                ("up", "上穿距今"), ("dn", "下穿距今"), ("slope", "MA60方向")]
    idx_bar = tk.Frame(tab1, bg=PANEL)
    idx_bar.pack(fill=tk.X, padx=4, pady=(4, 0))
    tk.Label(idx_bar, text="8 大指数 6060 状态", font=("", 11, "bold"),
             bg=PANEL, fg=BLUE).pack(side=tk.LEFT, padx=8)
    tk.Button(idx_bar, text="📈 图形化", font=("", 10, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _open_index_chart()).pack(side=tk.RIGHT, padx=6, pady=3)
    idx_tree = _make_tree(tab1, idx_cols, [110, 90, 80, 90, 80, 110, 90, 90, 100], 8)
    idx_tree.pack(fill=tk.X, padx=4, pady=(4, 2))
    advice_txt = tk.Text(tab1, height=6, bg="#101820", fg=FG, insertbackground=FG,
                         font=("", 12), relief=tk.FLAT, wrap=tk.WORD)
    advice_txt.pack(fill=tk.X, padx=4, pady=2)
    tk.Label(tab1, text="🕰️ 历史对比（近一年 60 分钟 K 线 · 上穿/下穿后表现 · 6060策略回测）",
             font=("", 11, "bold"), bg=BG, fg=GOLD, anchor="w").pack(
        fill=tk.X, padx=8, pady=(4, 0))
    hist_txt = tk.Text(tab1, height=9, bg="#101820", fg=FG, insertbackground=FG,
                       font=("", 12), relief=tk.FLAT, wrap=tk.WORD)
    hist_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))
    for t in (advice_txt, hist_txt):
        t.tag_configure("h", foreground=GOLD, font=("", 13, "bold"))
        t.tag_configure("risk", foreground=GREEN, font=("", 13, "bold"))
        t.tag_configure("bull", foreground=RED, font=("", 13, "bold"))
        t.tag_configure("warn", foreground=ORANGE, font=("", 13, "bold"))

    # Tab2 个股
    tab2 = tk.Frame(nb, bg=BG)
    nb.add(tab2, text=" 📊 个股6060 ")
    stk_cols = [("name", "名称"), ("code", "代码"), ("price", "现价"),
                ("bias", "乖离%"), ("state", "6060状态"), ("ma", "MA60"),
                ("chg1", "本60m"), ("chg5", "近5根%"), ("cross", "穿越")]
    stk_bar = tk.Frame(tab2, bg=PANEL)
    stk_bar.pack(fill=tk.X, padx=4, pady=(4, 0))
    tk.Label(stk_bar, text="个股 6060 明细", font=("", 11, "bold"),
             bg=PANEL, fg=BLUE).pack(side=tk.LEFT, padx=8)
    tk.Button(stk_bar, text="📈 图形化", font=("", 10, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _open_pool_chart("个股6060", state["rows"])).pack(
        side=tk.RIGHT, padx=6, pady=3)
    stk_tree = _make_tree(tab2, stk_cols, [150, 80, 80, 82, 110, 90, 80, 90, 130], 18)
    stk_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab3 板块
    tab3 = tk.Frame(nb, bg=BG)
    nb.add(tab3, text=" 🏭 板块6060 ")
    sec_cols = [("name", "板块"), ("type", "类型"), ("price", "指数"),
                ("bias", "乖离%"), ("state", "6060状态"), ("ma", "MA60"),
                ("chg1", "本60m"), ("chg5", "近5根%"), ("cross", "穿越")]
    sec_bar = tk.Frame(tab3, bg=PANEL)
    sec_bar.pack(fill=tk.X, padx=4, pady=(4, 0))
    tk.Label(sec_bar, text="板块指数 6060 明细", font=("", 11, "bold"),
             bg=PANEL, fg=BLUE).pack(side=tk.LEFT, padx=8)
    tk.Button(sec_bar, text="📈 图形化", font=("", 10, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _open_pool_chart("板块6060", state["sectors"])).pack(
        side=tk.RIGHT, padx=6, pady=3)
    sec_tree = _make_tree(tab3, sec_cols, [170, 70, 90, 82, 110, 90, 80, 90, 130], 18)
    sec_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab4 下穿风险池
    tab4 = tk.Frame(nb, bg=BG)
    nb.add(tab4, text=" 📉 下穿风险池 ")
    risk_bar = tk.Frame(tab4, bg=PANEL)
    risk_bar.pack(fill=tk.X, padx=4, pady=(4, 0))
    tk.Label(risk_bar, text="下穿风险池（刚下穿 / 贴线下方）", font=("", 11, "bold"),
             bg=PANEL, fg=GREEN).pack(side=tk.LEFT, padx=8)
    tk.Button(risk_bar, text="📈 图形化", font=("", 10, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _open_risk_chart()).pack(side=tk.RIGHT, padx=6, pady=3)
    risk_tree = _make_tree(tab4, stk_cols, [150, 80, 80, 82, 110, 90, 80, 90, 130], 18)
    risk_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab5 上穿转好池
    tab5 = tk.Frame(nb, bg=BG)
    nb.add(tab5, text=" 📈 上穿转好池 ")
    up_bar = tk.Frame(tab5, bg=PANEL)
    up_bar.pack(fill=tk.X, padx=4, pady=(4, 0))
    tk.Label(up_bar, text="上穿转好池（刚上穿）", font=("", 11, "bold"),
             bg=PANEL, fg=RED).pack(side=tk.LEFT, padx=8)
    tk.Button(up_bar, text="📈 图形化", font=("", 10, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _open_up_chart()).pack(side=tk.RIGHT, padx=6, pady=3)
    up_tree = _make_tree(tab5, stk_cols, [150, 80, 80, 82, 110, 90, 80, 90, 130], 18)
    up_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab6 回溯（按日明细，类似指数形态）
    tab_bt = tk.Frame(nb, bg=BG)
    nb.add(tab_bt, text=" 🔎 回溯 ")
    bt_bar = tk.Frame(tab_bt, bg=PANEL)
    bt_bar.pack(fill=tk.X, padx=4, pady=4)
    tk.Label(bt_bar, text="判别对象", font=("", 11, "bold"), bg=PANEL,
             fg=BLUE).pack(side=tk.LEFT, padx=8)
    bt_var = tk.StringVar(value="沪深300")
    bt_values = ([f"指数·{n}" for n, _s in _INDEXES] + _POOL_KEYS
                 + [f"板块·{s[0]}" for s in _SECTORS])
    bt_cb = ttk.Combobox(bt_bar, textvariable=bt_var, values=bt_values,
                         width=20, state="readonly", font=("", 11))
    bt_cb.pack(side=tk.LEFT, padx=4)
    tk.Button(bt_bar, text="📥 载入回溯", font=("", 11, "bold"), bg="#1565C0",
              fg="white", relief=tk.FLAT, padx=12,
              command=lambda: _bt_load()).pack(side=tk.LEFT, padx=8)
    tk.Button(bt_bar, text="📈 图形化", font=("", 11, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=12,
              command=lambda: _open_bt_chart()).pack(side=tk.LEFT, padx=2)
    bt_status = tk.StringVar(value="选择对象后点「载入回溯」；已扫描过的池可直接查看。")
    tk.Label(bt_bar, textvariable=bt_status, font=("", 10), bg=PANEL,
             fg=DIM).pack(side=tk.RIGHT, padx=8)

    bt_breadth_lbl = tk.Label(tab_bt, text="📊 成分股 6060 广度回溯（每日）",
                              font=("", 12, "bold"), bg=BG, fg=GOLD, anchor="w")
    bt_breadth_lbl.pack(fill=tk.X, padx=8, pady=(4, 0))
    bt_cols = [("date", "日期"), ("n", "样本"), ("above", "站上MA60%"),
               ("dn5", "近5根下穿"), ("up5", "近5根上穿"), ("near", "贴线下方"),
               ("jdn", "刚下穿"), ("jup", "刚上穿"), ("bias", "平均乖离%"),
               ("risk", "风险")]
    bt_tree = _make_tree(tab_bt, bt_cols,
                         [110, 70, 110, 110, 110, 100, 90, 90, 110, 110], 12)
    bt_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=2)

    bt_self_lbl = tk.Label(tab_bt, text="📈 对象自身 6060 明细（按日）",
                           font=("", 12, "bold"), bg=BG, fg=GOLD, anchor="w")
    bt_self_lbl.pack(fill=tk.X, padx=8, pady=(4, 0))
    bt_self_cols = [("date", "日期"), ("close", "收盘"), ("ma60", "MA60"),
                    ("bias", "乖离%"), ("state", "6060状态"),
                    ("up", "上穿距今"), ("dn", "下穿距今"), ("chg", "近1日%")]
    bt_self_tree = _make_tree(tab_bt, bt_self_cols,
                              [110, 100, 100, 90, 110, 100, 100, 100], 9)
    bt_self_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=2)

    bt_note = tk.Label(tab_bt, text="", font=("", 10), bg=BG, fg=DIM, anchor="w")
    bt_note.pack(fill=tk.X, padx=8, pady=(0, 4))

    # Tab7 历史快照
    tab6 = tk.Frame(nb, bg=BG)
    nb.add(tab6, text=" 🗂️ 历史快照 ")
    hist_cols = [("ts", "时间"), ("date", "交易日"), ("above", "站上MA60%"),
                 ("near", "贴线下方%"), ("dn5", "近5根下穿"), ("up5", "近5根上穿"),
                 ("risk", "风险"), ("n", "样本")]
    hist_tree = _make_tree(tab6, hist_cols, [150, 100, 110, 110, 110, 110, 110, 70], 12)
    hist_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    hist_note = tk.Label(tab6, text="交易时段每次扫描自动记录（同一交易日 20 分钟内不重复）。",
                         font=("", 10), bg=BG, fg=DIM, anchor="w")
    hist_note.pack(fill=tk.X, padx=8, pady=2)

    # ── 进度条 ──
    pb = ttk.Progressbar(frame, mode="determinate", maximum=100)
    pb.pack(fill=tk.X, padx=8, pady=(0, 4))

    # ═══════════ 渲染 ═══════════
    def _cross_text(r):
        up, dn = r.get("up_ago"), r.get("dn_ago")
        parts = []
        if up is not None:
            parts.append(f"上{up}根")
        if dn is not None:
            parts.append(f"下{dn}根")
        return " / ".join(parts) if parts else "—"

    def _stock_values(r):
        return (r.get("name", ""), r.get("code", ""), _fmt_price(r["price"]),
                f"{r['bias']:+.2f}", r["state"], _fmt_price(r["ma60"]),
                _signed(r["chg1"]), _signed(r["chg5"]), _cross_text(r))

    def _sort_rows(rows, sort_state):
        col = sort_state["col"]
        if not col:
            return rows
        def key(r):
            if col == "name":
                return r.get("name", "")
            if col == "code":
                return r.get("code", "")
            if col == "state":
                order = {"刚下穿": 0, "贴线下方": 1, "下方近": 2, "下方远": 3,
                         "贴线上方": 4, "上方近": 5, "上方远": 6, "刚上穿": 7}
                return order.get(r.get("state"), 9)
            return r.get(col, 0)
        try:
            return sorted(rows, key=key, reverse=sort_state["desc"])
        except Exception:
            return rows

    def _render_stock_tree(tree, rows, sort_key):
        tree.delete(*tree.get_children())
        for r in _sort_rows(rows, state[sort_key]):
            tree.insert("", "end", values=_stock_values(r), tags=(r.get("level", "dim"),))

    def _bind_sort(tree, sort_key, renderer):
        for c, _t in stk_cols:
            def handler(_c=c):
                st = state[sort_key]
                st["desc"] = not st["desc"] if st["col"] == _c else True
                st["col"] = _c
                renderer()
            tree.heading(c, command=handler)

    def _render_stock_all():
        _render_stock_tree(stk_tree, state["rows"], "sort_stock")
        risk_rows = [r for r in state["rows"] if r["state"] in ("刚下穿", "贴线下方")]
        risk_rows.sort(key=lambda r: r.get("bias", 0))
        _render_stock_tree(risk_tree, risk_rows, "sort_stock")
        up_rows = [r for r in state["rows"] if r["state"] == "刚上穿"]
        up_rows.sort(key=lambda r: r.get("up_ago", 99))
        _render_stock_tree(up_tree, up_rows, "sort_stock")

    def _render_sector_tree():
        sec_tree.delete(*sec_tree.get_children())
        for r in _sort_rows(state["sectors"], state["sort_sector"]):
            vals = (r.get("name", ""), r.get("type", ""), _fmt_price(r["price"]),
                    f"{r['bias']:+.2f}", r["state"], _fmt_price(r["ma60"]),
                    _signed(r["chg1"]), _signed(r["chg5"]), _cross_text(r))
            sec_tree.insert("", "end", values=vals, tags=(r.get("level", "dim"),))

    for c, _t in sec_cols:
        def handler_sec(_c=c):
            st = state["sort_sector"]
            st["desc"] = not st["desc"] if st["col"] == _c else True
            st["col"] = _c
            _render_sector_tree()
        sec_tree.heading(c, command=handler_sec)

    _bind_sort(stk_tree, "sort_stock", _render_stock_all)
    _bind_sort(risk_tree, "sort_stock", _render_stock_all)
    _bind_sort(up_tree, "sort_stock", _render_stock_all)

    def _open_kline(event):
        tv = event.widget
        sel = tv.selection()
        if not sel:
            return
        vals = tv.item(sel[0], "values")
        if len(vals) < 2:
            return
        code, name = str(vals[1]), str(vals[0])
        try:
            from ui.tab_wide_base import _open_kline as _ok
            _ok(frame, code, name)
        except Exception:
            try:
                from ui.high_low_swing import _quick_open_daily_kline
                _quick_open_daily_kline(frame, code, name)
            except Exception as e:
                print(f"[6060] 打开K线失败: {e}")

    for tv in (stk_tree, risk_tree, up_tree):
        tv.bind("<Double-1>", _open_kline)

    # ═══════════ 扫描 ═══════════
    def _set_status(text, color=DIM):
        status_var.set(text)
        try:
            status_lbl.configure(fg=color)
        except Exception:
            pass

    # ═══════════ 回溯 ═══════════
    def _bt_render():
        target = bt_var.get()
        single = target.startswith(("板块·", "指数·"))
        if single:
            bt_breadth_lbl.pack_forget()
            bt_tree.pack_forget()
            self_rows = state["self"].get(target) or []
            bt_self_lbl.configure(text=f"📈 {target.replace('板块·', '').replace('指数·', '')} 自身 6060 明细（按日）")
        else:
            bt_breadth_lbl.pack(fill=tk.X, padx=8, pady=(4, 0), before=bt_self_lbl)
            bt_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=2, before=bt_self_lbl)
            self_rows = state["self"].get("池·" + target) or []
            pi = _POOL_INDEX.get(target)
            bt_self_lbl.configure(
                text=f"📈 池对应指数自身 6060（{pi[0] if pi else '—'}）")

        # 广度表
        if not single:
            rows = state["breadth"].get(target) or []
            bt_tree.delete(*bt_tree.get_children())
            for r in rows[:150]:
                risk = _day_risk(r)
                tag = ("risk" if "高" in risk else "warn" if "警戒" in risk
                       else "bull" if "转好" in risk else "dim")
                bt_tree.insert("", "end", values=(
                    r["date"], r["n"], f"{r['above_pct']:.1f}%",
                    r["dn5"], r["up5"], r["near_dn"],
                    r["just_dn"], r["just_up"], f"{r['avg_bias']:+.2f}", risk
                ), tags=(tag,))
            if rows:
                k = min(10, len(rows))
                newest, oldest = rows[0], rows[k - 1]
                mx_dn = max(rows[:20], key=lambda x: x["dn5"])
                mx_up = max(rows[:20], key=lambda x: x["up5"])
                bt_note.configure(
                    text=(f"近{k}日：站上MA60 {oldest['above_pct']:.0f}% → "
                          f"{newest['above_pct']:.0f}%；下穿最多 {mx_dn['dn5']} 只"
                          f"（{mx_dn['date']}），上穿最多 {mx_up['up5']} 只（{mx_up['date']}）。"))
                bt_status.set(f"✅ {target} · {len(rows)} 个交易日")
            else:
                bt_note.configure(text="")
                bt_status.set(f"⚠️ {target} 暂无回溯数据，点「载入回溯」")
        else:
            bt_status.set(f"✅ {target} · {len(self_rows)} 个交易日"
                          if self_rows else f"⚠️ {target} 暂无数据，点「载入回溯」")
            bt_note.configure(text=("最新：" + self_rows[0]["state"] +
                                    f" · 乖离 {self_rows[0]['bias']:+.2f}%")
                              if self_rows else "")

        # 自身表
        bt_self_tree.delete(*bt_self_tree.get_children())
        for r in self_rows[:150]:
            bt_self_tree.insert("", "end", values=(
                r["date"], _fmt_price(r["close"]), _fmt_price(r["ma60"]),
                f"{r['bias']:+.2f}", r["state"],
                "—" if r["up_ago"] is None else f"{r['up_ago']}根",
                "—" if r["dn_ago"] is None else f"{r['dn_ago']}根",
                _signed(r["chg_day"])
            ), tags=(r.get("level", "dim"),))

    def _bt_worker(target: str):
        try:
            if target.startswith("板块·"):
                name = target[3:]
                item = next((s for s in _SECTORS if s[0] == name), None)
                if not item:
                    return
                _c, bars = _fetch_sector_60m(item[1])
                rows = _self_history(bars)
                post(lambda: state["self"].__setitem__(target, rows))
            elif target.startswith("指数·"):
                name = target[3:]
                item = next((i for i in _INDEXES if i[0] == name), None)
                if not item:
                    return
                _c, bars = _fetch_sina_60m(item[1], 900)
                rows = _self_history(bars)
                post(lambda: state["self"].__setitem__(target, rows))
            else:
                universe = _load_universe(target)
                total = max(1, len(universe))
                daily = []
                done = [0]

                def work(it):
                    code, _name = it
                    sym = _stock_sina_symbol(code)
                    if not sym:
                        return
                    _c, bars = _fetch_sina_60m(sym, 300)
                    st = _daily_states(bars)
                    if st:
                        daily.append(st)
                    done[0] += 1
                    if done[0] % 50 == 0:
                        post(lambda d=done[0]: bt_status.set(
                            f"⏳ {target} {d}/{total}"))

                with ThreadPoolExecutor(max_workers=12) as ex:
                    list(ex.map(work, universe))
                rows = _aggregate_daily(daily)
                self_rows = []
                pi = _POOL_INDEX.get(target)
                if pi:
                    _c, bars = _fetch_sina_60m(pi[1], 900)
                    self_rows = _self_history(bars)

                def store():
                    state["breadth"][target] = rows
                    if self_rows:
                        state["self"]["池·" + target] = self_rows
                    _bt_render()
                post(store)
                return
            post(_bt_render)
        except Exception as e:
            traceback.print_exc()
            post(lambda e=e: bt_status.set(f"❌ 载入失败：{str(e)[:60]}"))
        finally:
            state["bt_busy"] = False

    def _bt_load():
        if state["bt_busy"]:
            return
        target = bt_var.get()
        single = target.startswith(("板块·", "指数·"))
        cached = state["self"].get(target) if single else state["breadth"].get(target)
        if cached:
            _bt_render()
            return
        state["bt_busy"] = True
        bt_status.set(f"⏳ 载入 {target} …")
        threading.Thread(target=_bt_worker, args=(target,), daemon=True).start()

    def _open_bt_chart():
        target = bt_var.get()
        single = target.startswith(("板块·", "指数·"))
        breadth = state["breadth"].get(target) or []
        self_rows = state["self"].get(target if single else "池·" + target) or []
        if not breadth and not self_rows:
            bt_status.set("⚠️ 请先点「载入回溯」，再生成图形")
            return
        try:
            np, Figure, FigureCanvasTkAgg, filedialog = _mpl()
        except Exception as e:
            bt_status.set(f"❌ 图形库不可用：{str(e)[:50]}")
            return

        win = tk.Toplevel(frame)
        win.title(f"📈 6060 图形化 · {target}")
        win.geometry("1280x800")
        win.configure(bg=BG)
        bar2 = tk.Frame(win, bg=PANEL)
        bar2.pack(fill=tk.X)
        tk.Label(bar2, text="图形类型", font=("", 11, "bold"), bg=PANEL,
                 fg=BLUE).pack(side=tk.LEFT, padx=10)
        types = ["📊 广度趋势", "🌡️ 多空温度", "📉 乖离率(超跌/超涨)",
                 "🔻 上穿/下穿", "📈 自身价格+MA60"]
        chart_var = tk.StringVar(value=types[-1] if single else types[0])
        cb2 = ttk.Combobox(bar2, textvariable=chart_var, values=types,
                           width=20, state="readonly", font=("", 11))
        cb2.pack(side=tk.LEFT, padx=4, pady=6)
        holder = tk.Frame(win, bg=BG)
        holder.pack(fill=tk.BOTH, expand=True)
        ref = {"fig": None}

        def _save():
            if not ref["fig"]:
                return
            try:
                path = filedialog.asksaveasfilename(
                    parent=win, defaultextension=".png",
                    initialfile=f"6060_{target.replace('·', '_')}.png",
                    filetypes=[("PNG", "*.png")])
                if path:
                    ref["fig"].savefig(path, dpi=150,
                                       facecolor=ref["fig"].get_facecolor(),
                                       bbox_inches="tight")
                    bt_status.set(f"✅ 已保存图片：{path}")
            except Exception as e:
                bt_status.set(f"❌ 保存失败：{str(e)[:60]}")

        tk.Button(bar2, text="💾 保存PNG", font=("", 10, "bold"), bg="#37474F",
                  fg=FG, relief=tk.FLAT, padx=10,
                  command=_save).pack(side=tk.RIGHT, padx=8, pady=6)
        tk.Button(bar2, text="🔄 重绘", font=("", 10, "bold"), bg="#455A64",
                  fg="white", relief=tk.FLAT, padx=10,
                  command=lambda: draw()).pack(side=tk.RIGHT, padx=4, pady=6)

        def _ticks(axx, labels):
            n = len(labels)
            if not n:
                return
            step = max(1, n // 10)
            axx.set_xticks(range(0, n, step))
            axx.set_xticklabels([labels[i] for i in range(0, n, step)],
                                rotation=30, fontsize=8)

        def draw(*_):
            for w in holder.winfo_children():
                w.destroy()
            fig = Figure(figsize=(12.6, 7.2), dpi=100, facecolor="#F8FAFC")
            ax = fig.add_subplot(111)
            ctype = chart_var.get()
            if not breadth and ctype != types[-1]:
                ctype = types[-1]
                chart_var.set(ctype)
            rows = list(reversed(breadth[-120:]))
            dates = [r["date"][5:] for r in rows]
            x = np.arange(len(rows))

            if ctype == types[0] and rows:
                ab = np.array([r["above_pct"] for r in rows])
                dn = np.array([r["dn5"] for r in rows])
                up = np.array([r["up5"] for r in rows])
                ax.plot(x, ab, color="#C62828", lw=2.2, marker="o", ms=2,
                        label="站上MA60%")
                ax.fill_between(x, ab, 50, where=ab >= 50, color="#EF9A9A", alpha=.35)
                ax.fill_between(x, ab, 50, where=ab < 50, color="#A5D6A7", alpha=.35)
                ax.axhline(50, color="#78909C", lw=1, ls="--")
                ax.axhline(35, color="#2E7D32", lw=.8, ls=":")
                ax.axhline(65, color="#C62828", lw=.8, ls=":")
                ax.set_ylim(0, 100)
                ax.set_ylabel("站上MA60 比例 (%)")
                ax2 = ax.twinx()
                ax2.bar(x - 0.2, dn, width=.4, color="#66BB6A", alpha=.65,
                        label="近5根下穿")
                ax2.bar(x + 0.2, up, width=.4, color="#EF5350", alpha=.65,
                        label="近5根上穿")
                ax2.set_ylabel("只数")
                h1, l1 = ax.get_legend_handles_labels()
                h2, l2 = ax2.get_legend_handles_labels()
                ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=9)
                ax.set_title(f"{target} · 6060 广度趋势（站上MA60% + 上穿/下穿只数）",
                             fontsize=13, fontweight="bold")
                _ticks(ax, dates)

            elif ctype == types[1] and rows:
                ab = np.array([r["above_pct"] for r in rows])
                ax.fill_between(x, 0, ab, where=ab >= 50, color="#EF5350", alpha=.35)
                ax.fill_between(x, 0, ab, where=ab < 50, color="#66BB6A", alpha=.35)
                ax.plot(x, ab, color="#B71C1C", lw=2.0)
                for lv, cl in ((20, "#1B5E20"), (35, "#2E7D32"), (50, "#546E7A"),
                               (65, "#C62828"), (80, "#B71C1C")):
                    ax.axhline(lv, color=cl, lw=.9, ls="--", alpha=.85)
                    ax.text(len(x) - 0.5, lv + .8, f"{lv}", color=cl, fontsize=8,
                            ha="right")
                if len(ab):
                    ax.annotate(f"{ab[-1]:.0f}%", (x[-1], ab[-1]),
                                textcoords="offset points", xytext=(-10, 8),
                                color="#B71C1C", fontsize=10, fontweight="bold")
                ax.set_ylim(0, 100)
                ax.set_ylabel("多空温度（站上MA60 比例）")
                ax.set_title(f"{target} · 6060 多空温度（红=多方 绿=空方）",
                             fontsize=13, fontweight="bold")
                _ticks(ax, dates)

            elif ctype == types[2] and rows:
                bias = np.array([r["avg_bias"] for r in rows])
                mu = np.array([bias[max(0, i - 19):i + 1].mean()
                               for i in range(len(bias))])
                sd = np.array([bias[max(0, i - 19):i + 1].std()
                               for i in range(len(bias))])
                sd = np.maximum(sd, 0.05)
                ax.plot(x, bias, color="#37474F", lw=1.6, label="平均乖离%")
                ax.plot(x, mu, color="#1565C0", lw=1.2, ls="--", label="20日中枢")
                ax.fill_between(x, mu - 2 * sd, mu + 2 * sd,
                                color="#FFCDD2", alpha=.35, label="±2σ")
                ax.fill_between(x, mu - sd, mu + sd,
                                color="#BBDEFB", alpha=.35, label="±1σ")
                z = (bias - mu) / sd
                ov = np.where(z >= 1.8)[0]
                un = np.where(z <= -1.8)[0]
                if len(ov):
                    ax.scatter(x[ov], bias[ov], color="#C62828", s=45,
                               marker="v", zorder=5, label="超涨")
                if len(un):
                    ax.scatter(x[un], bias[un], color="#2E7D32", s=45,
                               marker="^", zorder=5, label="超跌")
                for i in list(ov)[-4:]:
                    ax.annotate("超涨", (x[i], bias[i]), textcoords="offset points",
                                xytext=(0, 8), ha="center", fontsize=8,
                                color="#C62828")
                for i in list(un)[-4:]:
                    ax.annotate("超跌", (x[i], bias[i]), textcoords="offset points",
                                xytext=(0, -13), ha="center", fontsize=8,
                                color="#2E7D32")
                ax.axhline(0, color="#78909C", lw=.9)
                ax.set_ylabel("平均乖离率 (%)")
                ax.set_title(f"{target} · 平均乖离率与超跌/超涨（±2σ）",
                             fontsize=13, fontweight="bold")
                ax.legend(loc="upper left", fontsize=8, ncol=3)
                _ticks(ax, dates)

            elif ctype == types[3] and rows:
                dn = np.array([r["dn5"] for r in rows])
                up = np.array([r["up5"] for r in rows])
                ax.bar(x - 0.2, dn, width=.4, color="#66BB6A", label="近5根下穿")
                ax.bar(x + 0.2, up, width=.4, color="#EF5350", label="近5根上穿")
                ax2 = ax.twinx()
                ax2.plot(x, up - dn, color="#1565C0", lw=1.8, label="净上穿")
                ax2.axhline(0, color="#90A4AE", lw=.8)
                ax.set_ylabel("只数")
                ax2.set_ylabel("净上穿（上穿-下穿）")
                h1, l1 = ax.get_legend_handles_labels()
                h2, l2 = ax2.get_legend_handles_labels()
                ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=9)
                ax.set_title(f"{target} · 上穿 / 下穿家数",
                             fontsize=13, fontweight="bold")
                _ticks(ax, dates)

            else:
                srows = list(reversed(self_rows[-150:]))
                if not srows:
                    ax.text(.5, .5, "暂无自身6060数据，请先载入回溯",
                            transform=ax.transAxes, ha="center", va="center",
                            fontsize=14, color="#90A4AE")
                    ax.set_axis_off()
                else:
                    sdates = [r["date"][5:] for r in srows]
                    x2 = np.arange(len(srows))
                    cl = np.array([r["close"] for r in srows])
                    ma = np.array([r["ma60"] for r in srows])
                    ax.plot(x2, cl, color="#212121", lw=1.8, label="收盘")
                    ax.plot(x2, ma, color="#EF6C00", lw=2.0, label="MA60(≈15日线)")
                    ax.fill_between(x2, cl, ma, where=cl >= ma,
                                    color="#EF9A9A", alpha=.3)
                    ax.fill_between(x2, cl, ma, where=cl < ma,
                                    color="#A5D6A7", alpha=.3)
                    upi = [i for i, r in enumerate(srows) if r.get("up_ago") == 0]
                    dni = [i for i, r in enumerate(srows) if r.get("dn_ago") == 0]
                    if upi:
                        ax.scatter(x2[upi], cl[upi], color="#C62828", s=55,
                                   marker="^", zorder=5, label="上穿")
                    if dni:
                        ax.scatter(x2[dni], cl[dni], color="#2E7D32", s=55,
                                   marker="v", zorder=5, label="下穿")
                    ax.set_title(f"{target} · 自身6060（收盘 vs MA60）",
                                 fontsize=13, fontweight="bold")
                    ax.legend(loc="upper left", fontsize=9)
                    _ticks(ax, sdates)

            ax.grid(alpha=.25, ls=":")
            fig.tight_layout()
            canvas = FigureCanvasTkAgg(fig, master=holder)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            canvas.draw()
            ref["fig"] = fig

        cb2.bind("<<ComboboxSelected>>", draw)
        draw()

    # ═══════════ 其它 Tab 图形化 ═══════════
    def _chart_window(title, kinds, drawer, default=None, save_prefix="6060"):
        _np, Figure, Canvas, filedialog = _mpl()
        win = tk.Toplevel(frame)
        win.title(title)
        win.geometry("1280x800")
        win.configure(bg=BG)
        bar2 = tk.Frame(win, bg=PANEL)
        bar2.pack(fill=tk.X)
        tk.Label(bar2, text="图形类型", font=("", 11, "bold"), bg=PANEL,
                 fg=BLUE).pack(side=tk.LEFT, padx=10)
        var = tk.StringVar(value=default or kinds[0])
        cb2 = ttk.Combobox(bar2, textvariable=var, values=kinds, width=22,
                           state="readonly", font=("", 11))
        cb2.pack(side=tk.LEFT, padx=4, pady=6)
        holder = tk.Frame(win, bg=BG)
        holder.pack(fill=tk.BOTH, expand=True)
        ref = {"fig": None}

        def _save():
            if not ref["fig"]:
                return
            try:
                path = filedialog.asksaveasfilename(
                    parent=win, defaultextension=".png",
                    initialfile=f"{save_prefix}.png",
                    filetypes=[("PNG", "*.png")])
                if path:
                    ref["fig"].savefig(path, dpi=150,
                                       facecolor=ref["fig"].get_facecolor(),
                                       bbox_inches="tight")
            except Exception as e:
                print(f"[6060] 保存图片失败: {e}")

        tk.Button(bar2, text="💾 保存PNG", font=("", 10, "bold"), bg="#37474F",
                  fg=FG, relief=tk.FLAT, padx=10,
                  command=_save).pack(side=tk.RIGHT, padx=8, pady=6)
        tk.Button(bar2, text="🔄 重绘", font=("", 10, "bold"), bg="#455A64",
                  fg="white", relief=tk.FLAT, padx=10,
                  command=lambda: draw()).pack(side=tk.RIGHT, padx=4, pady=6)

        def draw(*_):
            for w in holder.winfo_children():
                w.destroy()
            fig = Figure(figsize=(12.6, 7.2), dpi=100, facecolor="#F8FAFC")
            try:
                drawer(fig, var.get())
            except Exception as e:
                traceback.print_exc()
                ax0 = fig.add_subplot(111)
                ax0.text(.5, .5, f"绘图失败：{str(e)[:60]}", transform=ax0.transAxes,
                         ha="center", va="center", fontsize=12, color="#C62828")
                ax0.set_axis_off()
            for axx in fig.axes:
                axx.grid(alpha=.25, ls=":")
            fig.tight_layout()
            canvas = Canvas(fig, master=holder)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            canvas.draw()
            ref["fig"] = fig

        cb2.bind("<<ComboboxSelected>>", draw)
        draw()

    def _draw_self_axis(ax, srows, title):
        import numpy as np
        srows = list(reversed(srows[-150:]))
        if not srows:
            ax.text(.5, .5, "暂无自身6060数据", transform=ax.transAxes,
                    ha="center", va="center", fontsize=13, color="#90A4AE")
            ax.set_axis_off()
            return
        x = np.arange(len(srows))
        cl = np.array([r["close"] for r in srows])
        ma = np.array([r["ma60"] for r in srows])
        ax.plot(x, cl, color="#212121", lw=1.8, label="收盘")
        ax.plot(x, ma, color="#EF6C00", lw=2.0, label="MA60(≈15日线)")
        ax.fill_between(x, cl, ma, where=cl >= ma, color="#EF9A9A", alpha=.3)
        ax.fill_between(x, cl, ma, where=cl < ma, color="#A5D6A7", alpha=.3)
        upi = [i for i, r in enumerate(srows) if r.get("up_ago") == 0]
        dni = [i for i, r in enumerate(srows) if r.get("dn_ago") == 0]
        if upi:
            ax.scatter(x[upi], cl[upi], color="#C62828", s=50, marker="^",
                       zorder=5, label="上穿")
        if dni:
            ax.scatter(x[dni], cl[dni], color="#2E7D32", s=50, marker="v",
                       zorder=5, label="下穿")
        dates = [r["date"][5:] for r in srows]
        step = max(1, len(dates) // 10)
        ax.set_xticks(range(0, len(dates), step))
        ax.set_xticklabels([dates[i] for i in range(0, len(dates), step)],
                           rotation=30, fontsize=8)
        ax.set_title(title, fontsize=13, fontweight="bold")
        ax.legend(loc="upper left", fontsize=9)

    def _draw_dist(ax, rows, label):
        counts = {s: 0 for s in _STATE_ORDER}
        for r in rows:
            if r["state"] in counts:
                counts[r["state"]] += 1
        labels = [s for s in _STATE_ORDER if counts[s]]
        vals = [counts[s] for s in labels]
        ax.bar(range(len(labels)), vals,
               color=[_STATE_COLOR[s] for s in labels], alpha=.9)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=20, fontsize=9)
        for i, v in enumerate(vals):
            ax.text(i, v, str(v), ha="center", va="bottom", fontsize=9)
        ax.set_ylabel("数量")
        ax.set_title(f"{label} · 6060 状态分布", fontsize=13, fontweight="bold")

    def _draw_hist(ax, rows, label):
        import numpy as np
        bias = np.array([r["bias"] for r in rows])
        ax.hist(bias, bins=30, color="#90A4AE", alpha=.85)
        p10, p90 = np.percentile(bias, [10, 90])
        ymax = ax.get_ylim()[1]
        ax.axvline(0, color="#546E7A", lw=1)
        ax.axvline(p10, color="#2E7D32", lw=1.2, ls="--")
        ax.axvline(p90, color="#C62828", lw=1.2, ls="--")
        ax.text(p10, ymax * .92, f"超跌 {p10:+.1f}%", color="#2E7D32",
                fontsize=9, ha="right")
        ax.text(p90, ymax * .92, f"超涨 {p90:+.1f}%", color="#C62828",
                fontsize=9, ha="left")
        ax.set_xlabel("乖离率 (%)")
        ax.set_ylabel("数量")
        ax.set_title(f"{label} · 乖离率分布（10%/90% 分位）",
                     fontsize=13, fontweight="bold")

    def _draw_rank(ax, rows, ascending, color, label):
        rs = sorted(rows, key=lambda r: r["bias"],
                    reverse=not ascending)[:20]
        if not rs:
            ax.text(.5, .5, "暂无数据", transform=ax.transAxes, ha="center",
                    va="center", fontsize=13, color="#90A4AE")
            ax.set_axis_off()
            return
        y = list(range(len(rs)))
        vals = [r["bias"] for r in rs]
        ax.barh(y, vals, color=color, alpha=.85)
        ax.set_yticks(y)
        ax.set_yticklabels([r["name"] for r in rs], fontsize=9)
        for i, r in enumerate(rs):
            v = r["bias"]
            ax.text(v + (0.1 if v >= 0 else -0.1), i,
                    f"{v:+.2f}%  {r['state']}", va="center",
                    ha="left" if v >= 0 else "right", fontsize=8)
        ax.axvline(0, color="#546E7A", lw=1)
        ax.invert_yaxis()
        ax.set_xlabel("乖离率 (%)")
        ax.set_title(f"{label} · 乖离率排序（前20）", fontsize=13, fontweight="bold")

    def _draw_scatter(ax, rows, label):
        import numpy as np
        from matplotlib.lines import Line2D
        if not rows:
            ax.text(.5, .5, "暂无数据", transform=ax.transAxes, ha="center",
                    va="center", fontsize=13, color="#90A4AE")
            ax.set_axis_off()
            return
        cmap = {"bull": "#C62828", "risk": "#2E7D32",
                "warn": "#EF6C00", "mid": "#EF9A9A", "dim": "#90A4AE"}
        xs = np.array([r["chg5"] for r in rows])
        ys = np.array([r["bias"] for r in rows])
        cs = [cmap.get(r.get("level", "dim"), "#90A4AE") for r in rows]
        ax.scatter(xs, ys, c=cs, s=32, alpha=.8, edgecolors="none")
        ax.axhline(0, color="#546E7A", lw=.9)
        ax.axvline(0, color="#546E7A", lw=.9)
        idx = np.argsort(-np.abs(ys))[:8]
        for i in idx:
            ax.annotate(rows[i].get("name", ""), (xs[i], ys[i]),
                        textcoords="offset points", xytext=(4, 4),
                        fontsize=8, color="#37474F")
        handles = [Line2D([], [], marker="o", ls="", color=c, label=t)
                   for c, t in (("#C62828", "转强(刚上穿/上方)"),
                                ("#EF6C00", "贴线警戒"),
                                ("#2E7D32", "转弱(刚下穿/下方)"),
                                ("#90A4AE", "其它"))]
        ax.legend(handles=handles, loc="upper left", fontsize=8)
        ax.set_xlabel("近5根涨跌 (%)")
        ax.set_ylabel("乖离率 (%)")
        ax.set_title(f"{label} · 乖离率 × 近5根涨跌", fontsize=13, fontweight="bold")

    def _open_index_chart():
        kinds = ["📊 指数乖离对比", "🌡️ 指数状态分布", "📈 上证指数自身6060"]

        def drawer(fig, kind):
            rows = state["indexes"]
            if not rows:
                ax0 = fig.add_subplot(111)
                ax0.text(.5, .5, "暂无指数数据，请先扫描", transform=ax0.transAxes,
                         ha="center", va="center", fontsize=13, color="#90A4AE")
                ax0.set_axis_off()
                return
            if kind.startswith("📊"):
                ax = fig.add_subplot(111)
                rs = sorted(rows, key=lambda r: r["bias"])
                y = list(range(len(rs)))
                vals = [r["bias"] for r in rs]
                ax.barh(y, vals, color=[RED if v >= 0 else GREEN for v in vals],
                        alpha=.85)
                ax.set_yticks(y)
                ax.set_yticklabels([r["name"] for r in rs], fontsize=10)
                for i, r in enumerate(rs):
                    v = r["bias"]
                    ax.text(v + (0.1 if v >= 0 else -0.1), i,
                            f"{v:+.2f}%  {r['state']}", va="center",
                            ha="left" if v >= 0 else "right", fontsize=9)
                ax.axvline(0, color="#546E7A", lw=1)
                ax.set_xlabel("乖离率 (%)")
                ax.set_title("8 大指数 6060 乖离对比（红=上方 绿=下方）",
                             fontsize=13, fontweight="bold")
            elif kind.startswith("🌡️"):
                _draw_dist(fig.add_subplot(111), rows, "8 大指数")
            else:
                _draw_self_axis(fig.add_subplot(111),
                                state["self"].get("指数·上证指数") or [],
                                "上证指数 · 自身6060（收盘 vs MA60）")

        _chart_window(f"📈 大盘研判 · 6060 图形", kinds, drawer,
                      save_prefix="6060_大盘研判")

    def _open_pool_chart(label, rows):
        kinds = ["📊 状态分布", "📉 乖离率分布", "🔻 下穿TOP20",
                 "🔺 上穿TOP20", "🎯 乖离-5根涨跌散点"]

        def drawer(fig, kind):
            if not rows:
                ax0 = fig.add_subplot(111)
                ax0.text(.5, .5, "暂无数据，请先扫描", transform=ax0.transAxes,
                         ha="center", va="center", fontsize=13, color="#90A4AE")
                ax0.set_axis_off()
                return
            ax = fig.add_subplot(111)
            if kind.startswith("📊"):
                _draw_dist(ax, rows, label)
            elif kind.startswith("📉"):
                _draw_hist(ax, rows, label)
            elif kind.startswith("🔻"):
                risk = [r for r in rows if r["state"] in ("刚下穿", "贴线下方", "下方近")]
                _draw_rank(ax, risk, True, GREEN, label + " · 下穿风险")
            elif kind.startswith("🔺"):
                up = [r for r in rows if r["state"] == "刚上穿"]
                _draw_rank(ax, up, False, RED, label + " · 刚上穿")
            else:
                _draw_scatter(ax, rows, label)

        _chart_window(f"📈 {label} · 图形", kinds, drawer,
                      save_prefix=f"6060_{label}")

    def _open_risk_chart():
        rows = [r for r in state["rows"] if r["state"] in ("刚下穿", "贴线下方")]
        kinds = ["🔻 乖离排序（风险池）", "📉 近5根跌幅 vs 乖离", "📊 状态分布"]

        def drawer(fig, kind):
            ax = fig.add_subplot(111)
            if not rows:
                ax.text(.5, .5, "风险池为空", transform=ax.transAxes,
                        ha="center", va="center", fontsize=13, color="#90A4AE")
                ax.set_axis_off()
                return
            if kind.startswith("🔻"):
                _draw_rank(ax, rows, True, GREEN, "下穿风险池")
            elif kind.startswith("📉"):
                _draw_scatter(ax, rows, "下穿风险池")
            else:
                _draw_dist(ax, rows, "下穿风险池")

        _chart_window("📈 下穿风险池 · 图形", kinds, drawer,
                      save_prefix="6060_下穿风险池")

    def _open_up_chart():
        rows = [r for r in state["rows"] if r["state"] == "刚上穿"]
        kinds = ["🔺 乖离排序（转好池）", "⏱️ 上穿距今分布", "📉 近5根涨幅 vs 乖离"]

        def drawer(fig, kind):
            ax = fig.add_subplot(111)
            if not rows:
                ax.text(.5, .5, "上穿池为空", transform=ax.transAxes,
                        ha="center", va="center", fontsize=13, color="#90A4AE")
                ax.set_axis_off()
                return
            if kind.startswith("🔺"):
                _draw_rank(ax, rows, False, RED, "上穿转好池")
            elif kind.startswith("⏱️"):
                import numpy as np
                ago = np.array([r.get("up_ago", 0) for r in rows])
                vals = [int((ago == i).sum()) for i in range(0, 6)]
                ax.bar(range(len(vals)), vals, color=RED, alpha=.85)
                ax.set_xticks(range(len(vals)))
                ax.set_xticklabels([f"{i}根" for i in range(len(vals))])
                for i, v in enumerate(vals):
                    ax.text(i, v, str(v), ha="center", va="bottom", fontsize=9)
                ax.set_xlabel("上穿距今（60分钟根数）")
                ax.set_ylabel("数量")
                ax.set_title("上穿转好池 · 上穿距今分布",
                             fontsize=13, fontweight="bold")
            else:
                _draw_scatter(ax, rows, "上穿转好池")

        _chart_window("📈 上穿转好池 · 图形", kinds, drawer,
                      save_prefix="6060_上穿转好池")

    bt_cb.bind("<<ComboboxSelected>>", lambda e: _bt_render())

    def _start_scan():
        if state["busy"]:
            return
        state["busy"] = True
        uni = uni_var.get()
        pb.configure(value=0)
        _set_status(f"⏳ 扫描中（{uni}）…", GOLD)
        threading.Thread(target=_worker, args=(uni,), daemon=True).start()

    def _worker(uni: str):
        t0 = time.time()
        try:
            # 1) 指数
            idx_rows = []
            idx_bars = {}
            for name, sym in _INDEXES:
                post(lambda n=name: _set_status(f"⏳ 指数：{n}…"))
                closes, bars = _fetch_sina_60m(sym, 900)
                a = _analyze_closes(closes)
                if not a:
                    continue
                a.update({"name": name, "symbol": sym})
                idx_rows.append(a)
                idx_bars[name] = bars
            post(lambda: pb.configure(value=15))

            # 2) 板块（中证/国证行业与主题指数）
            sectors = _SECTORS
            sec_rows = []
            sec_self = {}
            done = [0]
            total_sec = max(1, len(sectors))

            def work_sector(item):
                name, sym, typ = item
                closes, bars = _fetch_sector_60m(sym)
                a = _analyze_closes(closes)
                if a:
                    a.update({"name": name, "code": sym, "type": typ})
                    sec_rows.append(a)
                sh = _self_history(bars)
                if sh:
                    sec_self[name] = sh
                done[0] += 1
                if done[0] % 8 == 0:
                    p = 15 + int(done[0] / total_sec * 20)
                    post(lambda p=p: pb.configure(value=p))

            with ThreadPoolExecutor(max_workers=8) as ex:
                list(ex.map(work_sector, sectors))
            post(lambda: pb.configure(value=35))

            # 3) 个股
            universe = _load_universe(uni)
            total = max(1, len(universe))
            rows = []
            daily_list = []
            done2 = [0]

            def work_stock(item):
                code, name = item
                sym = _stock_sina_symbol(code)
                if not sym:
                    return
                closes, bars = _fetch_sina_60m(sym, 300)
                a = _analyze_closes(closes)
                if a:
                    a.update({"name": name, "code": code})
                    rows.append(a)
                st = _daily_states(bars)
                if st:
                    daily_list.append(st)
                done2[0] += 1
                if done2[0] % 20 == 0:
                    p = 35 + int(done2[0] / total * 55)
                    post(lambda p=p: pb.configure(value=min(92, p)))
                    post(lambda d=done2[0], t=total: _set_status(
                        f"⏳ 个股 {d}/{t} · 板块 {len(sec_rows)} · 指数 {len(idx_rows)}", BLUE))

            with ThreadPoolExecutor(max_workers=12) as ex:
                list(ex.map(work_stock, universe))
            post(lambda: pb.configure(value=94))

            # 4) 聚合 + 历史
            stock_agg = _aggregate(rows)
            sector_agg = _aggregate(sec_rows)
            level, why, advice = _risk_verdict(stock_agg, sector_agg)
            breadth_rows = _aggregate_daily(daily_list)
            self_index = _POOL_INDEX.get(uni)
            pool_self = []
            if self_index:
                _bars = idx_bars.get(self_index[0])
                if not _bars:
                    _c, _bars = _fetch_sina_60m(self_index[1], 900)
                pool_self = _self_history(_bars)

            hist = {}
            for name, sym in (("上证指数", "sh000001"), ("沪深300", "sh000300")):
                ia = next((x for x in idx_rows if x["name"] == name), None)
                post(lambda n=name: _set_status(f"⏳ 历史对比：{n}…", BLUE))
                hist[name] = _index_history(
                    sym, ia["bias"] if ia else None, ia["slope"] if ia else None, 900)
            idx_self = {nm: _self_history(b) for nm, b in idx_bars.items()}
            post(lambda: pb.configure(value=100))

            _save_snapshot(stock_agg, level, {
                "sector_above_pct": round(sector_agg.get("above_pct", 0), 2),
                "sector_dn5": sector_agg.get("dn5", 0),
                "index": {x["name"]: x["state"] for x in idx_rows},
            })

            def render():
                state["rows"] = rows
                state["sectors"] = sec_rows
                state["indexes"] = idx_rows
                state["agg"] = stock_agg
                state["sagg"] = sector_agg
                state["hist"] = hist
                state["breadth"][uni] = breadth_rows
                if pool_self:
                    state["self"]["池·" + uni] = pool_self
                for _nm, _rows in sec_self.items():
                    state["self"]["板块·" + _nm] = _rows
                for _nm, _rows in idx_self.items():
                    state["self"]["指数·" + _nm] = _rows

                # 汇总
                if stock_agg.get("n"):
                    temp_var.set(
                        f"🌡️ 6060 温度：站上MA60 {stock_agg['above_pct']:.0f}% "
                        f"（{stock_agg['above']}/{stock_agg['n']}） · "
                        f"贴线下方 {stock_agg['near_dn_pct']:.1f}% · "
                        f"近5根下穿 {stock_agg['dn5']} 只 / 上穿 {stock_agg['up5']} 只")
                else:
                    temp_var.set("🌡️ 6060 温度：个股样本为空（查看板块）")
                risk_var.set(f"{level} · {why}")
                try:
                    risk_lbl.configure(fg=(GREEN if "高风险" in level else
                                           ORANGE if "警戒" in level else
                                           RED if "转好" in level else FG))
                except Exception:
                    pass
                advice_var.set(f"📋 操作：{advice}")

                # 指数表
                idx_tree.delete(*idx_tree.get_children())
                for r in idx_rows:
                    idx_tree.insert("", "end", values=(
                        r["name"], _fmt_price(r["price"]), _signed(r["chg1"]),
                        _fmt_price(r["ma60"]), f"{r['bias']:+.2f}", r["state"],
                        "—" if r["up_ago"] is None else f"{r['up_ago']}根",
                        "—" if r["dn_ago"] is None else f"{r['dn_ago']}根",
                        "↑向上" if r["slope"] > 0.05 else ("↓向下" if r["slope"] < -0.05 else "→走平")
                    ), tags=(r["level"],))

                # 研判文本
                advice_txt.configure(state="normal")
                advice_txt.delete("1.0", "end")
                advice_txt.insert("end", "📋 6060 研判与操作建议\n", "h")
                advice_txt.insert("end", f"{level} · {why}\n", 
                                  "risk" if "风险" in level or "警戒" in level else "bull")
                advice_txt.insert("end", f"操作：{advice}\n")
                advice_txt.insert(
                    "end",
                    f"个股：站上MA60 {stock_agg.get('above_pct', 0):.1f}% · "
                    f"贴线下方 {stock_agg.get('near_dn', 0)} 只 · "
                    f"近5根下穿 {stock_agg.get('dn5', 0)} 只 / 上穿 {stock_agg.get('up5', 0)} 只 · "
                    f"MA60向下 {stock_agg.get('slope_dn_pct', 0):.1f}%\n")
                advice_txt.insert(
                    "end",
                    f"板块：站上MA60 {sector_agg.get('above_pct', 0):.1f}% · "
                    f"贴线下方 {sector_agg.get('near_dn', 0)} 个 · "
                    f"近5根下穿 {sector_agg.get('dn5', 0)} 个 / 上穿 {sector_agg.get('up5', 0)} 个\n")
                advice_txt.insert(
                    "end",
                    "判定口径：大批量下穿（近5根下穿≥8% 或 贴线下方≥12%）→ 大盘大跌风险；"
                    "大批量上穿（近5根上穿≥6% 且 站上MA60≥60%）→ 大盘转好。")
                advice_txt.configure(state="disabled")

                # 历史文本
                hist_txt.configure(state="normal")
                hist_txt.delete("1.0", "end")
                hist_txt.insert("end", "🕰️ 指数 6060 历史对比\n", "h")
                for nm in ("上证指数", "沪深300"):
                    ia = next((x for x in idx_rows if x["name"] == nm), None)
                    hist_txt.insert("end", _history_text(
                        nm, hist.get(nm), ia["bias"] if ia else None,
                        ia["slope"] if ia else None) + "\n")
                hist_txt.configure(state="disabled")

                # 个股 / 板块
                _render_stock_all()
                _render_sector_tree()

                # 历史快照
                hist_tree.delete(*hist_tree.get_children())
                for row in _load_history(40):
                    hist_tree.insert("", "end", values=(
                        row[0], row[1], f"{row[2]:.1f}%", f"{row[3]:.1f}%",
                        row[4], row[5], row[6], row[7]))

                # 回溯页（若当前对象已缓存则直接展示；否则自动切到本次扫描池）
                _bt_target = bt_var.get()
                if (not _bt_target.startswith(("板块·", "指数·"))
                        and not state["breadth"].get(_bt_target)
                        and state["breadth"].get(uni)):
                    bt_var.set(uni)
                _bt_render()

                ok_n = len(rows)
                _set_status(
                    f"✅ 完成 · 个股 {ok_n} · 板块 {len(sec_rows)} · 指数 {len(idx_rows)} · "
                    f"用时 {time.time() - t0:.1f}s", GREEN)

            post(render)
        except Exception as e:
            traceback.print_exc()
            post(lambda e=e: _set_status(f"❌ 扫描失败：{str(e)[:80]}", RED))
        finally:
            state["busy"] = False

    # 自动刷新（仅交易时段）
    def _auto_tick():
        try:
            if auto_var.get() and _in_trading_hours() and not state["busy"]:
                _start_scan()
        except Exception:
            pass
        try:
            frame.after(180000, _auto_tick)
        except Exception:
            pass

    frame.after(180000, _auto_tick)
    frame.after(1200, _start_scan)
    return frame