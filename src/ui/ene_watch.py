"""📐 ENE 轨道交易工作台

左侧：ENE 观察池（增 / 删 / 改、持久化、实时行情、ENE 信号与敏感度评分）
右侧：主图 ENE(25,6,6) 轨道 K 线 + 成交量 + KDJ / MACD / RSI 附图
附加：
  - ❓ 说明：什么类型的股票适合用 ENE 观察买卖点（含举例）
  - 🔍 优质 ENE 推荐：全市场高流动性标的批量量化评分
  - 买/卖点 B/S 标记：触下轨反弹、触上轨回落

数据源：
  - 日 K：复用 ui.tab_index_pattern.fetch_kline（东财 → 新浪兜底）
  - 实时行情：复用 ui.tab_wide_base.fetch_stock_spot（新浪行情中心，含流通市值）
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import traceback

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

# ── 主题 ──
_BG = "#0d1117"
_PANEL = "#161b22"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_BLUE = "#42a5f5"
_RED = "#ef5350"
_GREEN = "#26a69a"
_PURPLE = "#ab47bc"

_ENE_N, _ENE_M1, _ENE_M2 = 25, 6, 6
_INDICATORS = ("KDJ", "MACD", "RSI", "风警线", "融资余额", "资金流",
               "主力成本", "缠论")

# 两市融资余额缓存（{日期: 亿元}, ts）
_MARGIN_CACHE = {"ts": 0.0, "map": {}}


def _margin_map():
    """沪深两市融资余额合计 → {YYYY-MM-DD: 亿元}，缓存 1 小时。"""
    import time as _t
    if _MARGIN_CACHE["map"] and _t.time() - _MARGIN_CACHE["ts"] < 3600:
        return _MARGIN_CACHE["map"]
    m = {}
    try:
        import akshare as ak
        import pandas as pd
        sh = ak.macro_china_market_margin_sh()
        sz = ak.macro_china_market_margin_sz()
        sh = sh[["日期", "融资余额"]].copy()
        sz = sz[["日期", "融资余额"]].copy()
        mg = pd.merge(sh, sz, on="日期", suffixes=("_sh", "_sz"))
        a = pd.to_numeric(mg["融资余额_sh"], errors="coerce")
        b = pd.to_numeric(mg["融资余额_sz"], errors="coerce")
        for d_, v in zip(mg["日期"], (a + b) / 1e8):
            if v == v:
                m[str(d_)[:10]] = float(v)
    except Exception as e:
        print(f"[ENE] 融资余额获取失败: {e}", flush=True)
    if m:
        _MARGIN_CACHE.update(ts=_t.time(), map=m)
    return m

# 下拉框：指数池 / 主流ETF（宽基ETF映射指数成分，行业ETF取前60大持仓）
_POOL_OPTIONS = {
    "沪深300": ("300", "沪深300"),
    "上证50": ("上证50", "上证50"),
    "中证500": ("中证500", "中证500"),
    "中证1000": ("中证1000", "中证1000"),
    "中证2000": ("2000", "中证2000"),
    "科创50": ("科创", "科创"),
    "创业板指": ("创业板指", "创业板指"),
    "510300 沪深300ETF": ("510300", "ETF:510300"),
    "510050 上证50ETF": ("510050", "ETF:510050"),
    "510500 中证500ETF": ("510500", "ETF:510500"),
    "512100 中证1000ETF": ("512100", "ETF:512100"),
    "563300 中证2000ETF": ("563300", "ETF:563300"),
    "588000 科创50ETF": ("588000", "ETF:588000"),
    "159915 创业板ETF": ("159915", "ETF:159915"),
    "512880 证券ETF": ("512880", "ETF:512880"),
    "512480 半导体ETF": ("512480", "ETF:512480"),
    "515790 光伏ETF": ("515790", "ETF:515790"),
    "512690 酒ETF": ("512690", "ETF:512690"),
    "516160 新能源ETF": ("516160", "ETF:516160"),
    "513050 中概互联网ETF": ("513050", "ETF:513050"),
    "512010 医药ETF": ("512010", "ETF:512010"),
    "512660 军工ETF": ("512660", "ETF:512660"),
    "512800 银行ETF": ("512800", "ETF:512800"),
    "全A成交量": ("全A成交量", "MACRO:amount"),
    "北向资金": ("北向资金", "MACRO:north"),
    "融资资金": ("融资资金", "MACRO:margin"),
    "国家队净流入": ("国家队净流入", "MACRO:national"),
}

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
_STORE = os.path.join(_PROJECT_ROOT, "data", "ene_watchlist.json")

_DEFAULT_ITEMS = [
    ("300750", "宁德时代"),
    ("600519", "贵州茅台"),
    ("300308", "中际旭创"),
    ("002230", "科大讯飞"),
    ("300059", "东方财富"),
    ("601127", "赛力斯"),
    ("002594", "比亚迪"),
    ("688981", "中芯国际"),
    ("603986", "兆易创新"),
    ("300502", "新易盛"),
]


# ═══════════════════════════════════════════════════════════════
# 观察池持久化
# ═══════════════════════════════════════════════════════════════
def load_watchlist() -> list[dict]:
    try:
        with open(_STORE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        items = raw.get("items", raw) if isinstance(raw, dict) else raw
        out, seen = [], set()
        for it in items or []:
            if not isinstance(it, dict):
                continue
            c = str(it.get("code", "")).strip()
            n = str(it.get("name", "") or c).strip()
            if len(c) == 6 and c.isdigit() and c not in seen:
                seen.add(c)
                out.append({"code": c, "name": n})
        if out:
            return out
    except Exception:
        pass
    return [{"code": c, "name": n} for c, n in _DEFAULT_ITEMS]


def save_watchlist(items: list[dict]) -> None:
    try:
        os.makedirs(os.path.dirname(_STORE), exist_ok=True)
        with open(_STORE, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[ENE] 保存观察池失败: {e}")


def lookup_name(code: str) -> str:
    """代码 → 名称（本地 market_codes 库优先）。"""
    try:
        import sqlite3
        try:
            from utils.config import DB_PATH as _db
        except Exception:
            _db = os.path.join(_PROJECT_ROOT, "data", "stock_analysis.db")
        if os.path.exists(_db):
            con = sqlite3.connect(_db)
            try:
                row = con.execute(
                    "SELECT name FROM market_codes WHERE code=?",
                    (code,)).fetchone()
                if row and row[0]:
                    return str(row[0])
            finally:
                con.close()
    except Exception:
        pass
    return code


def lookup_code(name: str) -> str:
    """名称 → 6 位代码（本地 market_codes / stock_data，先精确后模糊）。"""
    nm = str(name or "").strip()
    if not nm:
        return ""
    try:
        import sqlite3
        try:
            from utils.config import DB_PATH as _db
        except Exception:
            _db = os.path.join(_PROJECT_ROOT, "data", "stock_analysis.db")
        if os.path.exists(_db):
            con = sqlite3.connect(_db)
            try:
                sqls = (
                    ("SELECT code FROM market_codes WHERE name=?", nm),
                    ("SELECT code FROM market_codes WHERE name LIKE ?",
                     f"%{nm}%"),
                    ("SELECT DISTINCT stock_code FROM stock_data "
                     "WHERE stock_name=?", nm),
                    ("SELECT DISTINCT stock_code FROM stock_data "
                     "WHERE stock_name LIKE ?", f"%{nm}%"),
                )
                for sql, arg in sqls:
                    try:
                        row = con.execute(sql, (arg,)).fetchone()
                    except Exception:
                        continue
                    if row and row[0]:
                        c = "".join(ch for ch in str(row[0])
                                    if ch.isdigit())[-6:]
                        if len(c) == 6:
                            return c
            finally:
                con.close()
    except Exception:
        pass
    # 兜底：内置 ETF 名称表（红利ETF / 半导体ETF …）
    try:
        try:
            from ui.tab_stock_analog import _SECTOR_ETFS as _etfs
        except Exception:
            from src.ui.tab_stock_analog import _SECTOR_ETFS as _etfs
        for _c, _n in _etfs:
            if nm == _n or nm in _n:
                return str(_c)
    except Exception:
        pass
    return ""


# ═══════════════════════════════════════════════════════════════
# ENE 计算
# ═══════════════════════════════════════════════════════════════
def _dir_text(trend):
    """MA25 近 10 日斜率（%）→ 轨道方向：向上 / 向下 / 震荡。"""
    try:
        v = float(trend)
    except Exception:
        return "—"
    if v != v:
        return "—"
    if v >= 0.25:
        return "↗ 向上"
    if v <= -0.25:
        return "↘ 向下"
    return "→ 震荡"


def calc_ene(df, n=_ENE_N, m1=_ENE_M1, m2=_ENE_M2):
    """返回 (mid, upper, lower)。ENE = MA(close,n)，上下轨 = 中轨 ±m%。"""
    ma = df["close"].rolling(n, min_periods=n).mean()
    return ma, ma * (1 + m1 / 100.0), ma * (1 - m2 / 100.0)


def ene_snapshot(df) -> dict:
    """计算最新 ENE 状态、触轨次数、反转成功率与敏感度评分。"""
    res = {"ok": False}
    if df is None or len(df) < _ENE_N + 10:
        return res
    d = df.reset_index(drop=True).copy()
    mid, up, lo = calc_ene(d)
    if mid.isna().iloc[-1]:
        return res
    i = len(d) - 1
    c, h, l = float(d["close"].iloc[i]), float(d["high"].iloc[i]), float(d["low"].iloc[i])
    u, m, lb = float(up.iloc[i]), float(mid.iloc[i]), float(lo.iloc[i])
    width = max(u - lb, 1e-9)
    pos = (c - lb) / width * 100

    # 信号
    if c > u:
        sig, sig_tag = "突破上轨", "sell"
    elif c < lb:
        sig, sig_tag = "跌破下轨", "buy"
    elif l <= lb * 1.002 and c >= lb:
        sig, sig_tag = "触下轨反弹", "buy"
    elif h >= u * 0.998 and c <= u:
        sig, sig_tag = "触上轨回落", "sell"
    elif c >= m:
        sig, sig_tag = "中轨上方", "hold"
    else:
        sig, sig_tag = "中轨下方", "hold"

    # 近 60 日触轨与次日反转成功率
    w = d.tail(60)
    if len(w) > _ENE_N + 2:
        m2_, u2_, l2_ = calc_ene(w)
        touches = 0
        success = 0
        for k in range(_ENE_N + 1, len(w) - 1):
            if any(v != v for v in (u2_.iloc[k], l2_.iloc[k])):
                continue
            nxt = float(w["close"].iloc[k + 1])
            cur = float(w["close"].iloc[k])
            if float(w["low"].iloc[k]) <= float(l2_.iloc[k]) and cur > float(l2_.iloc[k]):
                touches += 1
                if nxt > cur:
                    success += 1
            elif float(w["high"].iloc[k]) >= float(u2_.iloc[k]) and cur < float(u2_.iloc[k]):
                touches += 1
                if nxt < cur:
                    success += 1
        success_rate = success / touches * 100 if touches else 0.0
    else:
        touches, success_rate = 0, 0.0

    # 趋势（MA25 近 10 日斜率）与波动
    ma_now = float(mid.iloc[-1])
    ma_prev = float(mid.iloc[-10]) if len(mid) > 10 and mid.iloc[-10] == mid.iloc[-10] else ma_now
    trend = (ma_now - ma_prev) / ma_prev * 100 if ma_prev else 0.0
    ret = d["close"].pct_change().tail(60)
    vol = float(ret.std() * 100) if len(ret) > 5 else 0.0

    score = min(40.0, touches * 3.0) + success_rate * 0.35 \
        + min(10.0, abs(trend) * 2.0) + min(15.0, vol * 3.0)
    score = max(0.0, min(100.0, score))

    res.update({
        "ok": True, "upper": u, "mid": m, "lower": lb, "close": c,
        "pos": max(0.0, min(100.0, pos)), "signal": sig, "sig_tag": sig_tag,
        "touches": touches, "success_rate": success_rate,
        "trend": trend, "vol": vol, "score": score,
        "date": str(d["date"].iloc[i])[:10],
    })
    return res


# ═══════════════════════════════════════════════════════════════
# K 线绘制
# ═══════════════════════════════════════════════════════════════
def _setup_mpl_font():
    try:
        import matplotlib
        matplotlib.rcParams["font.sans-serif"] = [
            "PingFang SC", "Heiti SC", "Microsoft YaHei", "SimHei",
            "Arial Unicode MS", "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass


def draw_ene_chart(fig, df, indicator="KDJ", title="", pool_data=None,
                   cost_data=None):
    """indicator 可为字符串或列表，最多同时显示 5 个附图指标。"""
    inds = ([indicator] if isinstance(indicator, str) else list(indicator))
    inds = [i for i in inds if i] or ["KDJ"]
    inds = inds[:8]
    import numpy as np
    from matplotlib.patches import Rectangle

    _setup_mpl_font()
    fig.clear()
    fig.patch.set_facecolor(_BG)
    ratios = [3.0, 0.8] + [1.15] * len(inds)
    gs = fig.add_gridspec(2 + len(inds), 1, height_ratios=ratios,
                          hspace=0.15)
    ax = fig.add_subplot(gs[0])
    axv = fig.add_subplot(gs[1], sharex=ax)
    ind_axes = [fig.add_subplot(gs[2 + i], sharex=ax)
                for i in range(len(inds))]

    d = df.tail(120).reset_index(drop=True)
    mid, up, lo = calc_ene(d)
    x = np.arange(len(d))

    # 蜡烛
    for i in range(len(d)):
        o = float(d["open"].iloc[i]); c = float(d["close"].iloc[i])
        h = float(d["high"].iloc[i]); l = float(d["low"].iloc[i])
        col = _RED if c >= o else _GREEN
        ax.vlines(i, l, h, color=col, lw=0.9, zorder=2)
        ax.add_patch(Rectangle(
            (i - 0.32, min(o, c)), 0.64, max(abs(c - o), 1e-4),
            facecolor=col, edgecolor=col, zorder=3))

    # ENE 三轨
    ax.plot(x, up, color=_BLUE, lw=1.2, label="UPPER")
    ax.plot(x, mid, color="#ffa726", lw=1.2, label="ENE")
    ax.plot(x, lo, color=_PURPLE, lw=1.2, label="LOWER")

    # MA5 / MA20（细线辅助）
    if len(d) > 20:
        ax.plot(x, d["close"].rolling(5).mean(), color="#e0e0e0", lw=0.7,
                alpha=0.7, label="MA5")
        ax.plot(x, d["close"].rolling(20).mean(), color="#f48fb1", lw=0.7,
                alpha=0.7, label="MA20")

    # B/S 标记（最近各 4 个）
    buys, sells = [], []
    for i in range(1, len(d)):
        if any(v != v for v in (up.iloc[i], lo.iloc[i])):
            continue
        if float(d["low"].iloc[i]) <= float(lo.iloc[i]) * 1.002 and \
                float(d["close"].iloc[i]) >= float(lo.iloc[i]):
            buys.append(i)
        if float(d["high"].iloc[i]) >= float(up.iloc[i]) * 0.998 and \
                float(d["close"].iloc[i]) <= float(up.iloc[i]):
            sells.append(i)
    for i in buys[-4:]:
        ax.annotate("B", (i, float(d["low"].iloc[i])),
                    xytext=(0, -13), textcoords="offset points",
                    color=_GREEN, ha="center", fontsize=9, fontweight="bold")
    for i in sells[-4:]:
        ax.annotate("S", (i, float(d["high"].iloc[i])),
                    xytext=(0, 10), textcoords="offset points",
                    color=_RED, ha="center", fontsize=9, fontweight="bold")

    ax.legend(loc="upper left", fontsize=7, ncol=5, framealpha=0.2,
              facecolor=_PANEL, edgecolor="#30363d", labelcolor=_FG)

    # 成交量
    vcol = [_RED if float(d["close"].iloc[i]) >= float(d["open"].iloc[i])
            else _GREEN for i in range(len(d))]
    axv.bar(x, d["volume"].astype(float), color=vcol, width=0.66, alpha=0.85)

    # 附图指标（可同时显示 1~5 个）
    for axi, ind in zip(ind_axes, inds):
        if ind.endswith("走势"):
            key = ind[:-2]
            rows = (pool_data or {}).get(key) or []
            dmap = {str(r["date"])[:10]: r for r in rows}
            xs, vs = [], []
            for i in range(len(d)):
                r = dmap.get(str(d["date"].iloc[i])[:10])
                if r:
                    xs.append(i)
                    vs.append(r)
            if not xs:
                msg = ("北向日度净流入自2024-08起停止披露" if key == "北向资金"
                       else f"{key} 数据加载中…")
                axi.text(.5, .5, msg, transform=axi.transAxes, ha="center",
                         va="center", color=_DIM, fontsize=8)
            else:
                unit = vs[0].get("unit", "")
                vals = np.array([v["value"] for v in vs], dtype=float)
                xi = np.array(xs)
                axi.plot(xi, vals, color=_GOLD, lw=1.1)
                axi.axhline(0, color=_DIM, lw=.5)
                if unit == "亿元":
                    axi.fill_between(xi, 0, vals, where=vals >= 0,
                                     color=_RED, alpha=.18)
                    axi.fill_between(xi, 0, vals, where=vals < 0,
                                     color=_GREEN, alpha=.18)
                axi.set_ylabel(unit, color=_DIM, fontsize=7)
        elif ind.endswith(("乖离", "广度")):
            pool_key = ind[:-2]
            rows = (pool_data or {}).get(pool_key) or []
            dmap = {str(r["date"])[:10]: r for r in rows}
            xs, vs = [], []
            for i in range(len(d)):
                r = dmap.get(str(d["date"].iloc[i])[:10])
                if r:
                    xs.append(i)
                    vs.append(r)
            if not xs:
                msg = (f"{pool_key} 6060 数据加载中…" if not rows
                       else f"{pool_key} 与当前K线无重叠日期")
                axi.text(.5, .5, msg, transform=axi.transAxes, ha="center",
                         va="center", color=_DIM, fontsize=8)
            elif ind.endswith("乖离"):
                b = np.array([v["avg_bias"] for v in vs])
                xi = np.array(xs)
                mu = np.array([b[max(0, i - 19):i + 1].mean()
                               for i in range(len(b))])
                sd = np.array([b[max(0, i - 19):i + 1].std()
                               for i in range(len(b))])
                sd = np.maximum(sd, 0.05)
                axi.fill_between(xi, mu - 2 * sd, mu + 2 * sd,
                                 color="#EF9A9A", alpha=.22)
                axi.fill_between(xi, mu - sd, mu + sd,
                                 color="#90CAF9", alpha=.22)
                axi.plot(xi, mu, color=_BLUE, lw=.8, ls="--", label="20日中枢")
                axi.plot(xi, b, color="#ECEFF1", lw=1.1, label="平均乖离%")
                axi.axhline(0, color=_DIM, lw=.5)
                z = (b - mu) / sd
                ov = np.where(z >= 1.8)[0]
                un = np.where(z <= -1.8)[0]
                if len(ov):
                    axi.scatter(xi[ov], b[ov], color=_RED, s=18,
                                marker="v", zorder=5)
                if len(un):
                    axi.scatter(xi[un], b[un], color=_GREEN, s=18,
                                marker="^", zorder=5)
                axi.legend(loc="upper left", fontsize=6, ncol=2, framealpha=.2,
                           facecolor=_PANEL, edgecolor="#30363d", labelcolor=_FG)
                axi.set_ylabel("乖离%", color=_DIM, fontsize=7)
            else:
                ab = np.array([v["above_pct"] for v in vs])
                dnc = np.array([v["dn5"] for v in vs])
                upc = np.array([v["up5"] for v in vs])
                xi = np.array(xs)
                axi.fill_between(xi, 0, ab, where=ab >= 50,
                                 color=_RED, alpha=.15)
                axi.fill_between(xi, 0, ab, where=ab < 50,
                                 color=_GREEN, alpha=.15)
                axi.plot(xi, ab, color="#EF9A9A", lw=1.1, label="站上MA60%")
                axi.set_ylim(0, 100)
                axb = axi.twinx()
                axb.bar(xi - .25, dnc, width=.5, color=_GREEN, alpha=.45,
                        label="下穿")
                axb.bar(xi + .25, upc, width=.5, color=_RED, alpha=.45,
                        label="上穿")
                axb.tick_params(colors=_DIM, labelsize=7)
                axb.set_ylabel("只数", color=_DIM, fontsize=7)
                axb.set_facecolor("none")
                h1, l1 = axi.get_legend_handles_labels()
                h2, l2 = axb.get_legend_handles_labels()
                axi.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=6,
                           ncol=2, framealpha=.2, facecolor=_PANEL,
                           edgecolor="#30363d", labelcolor=_FG)
        elif ind == "MACD":
            e12 = d["close"].ewm(span=12, adjust=False).mean()
            e26 = d["close"].ewm(span=26, adjust=False).mean()
            dif = e12 - e26
            dea = dif.ewm(span=9, adjust=False).mean()
            hist = 2 * (dif - dea)
            axi.bar(x, hist, color=[_RED if v >= 0 else _GREEN for v in hist],
                    width=0.66, alpha=0.85)
            axi.plot(x, dif, color=_GOLD, lw=1.0, label="DIF")
            axi.plot(x, dea, color=_BLUE, lw=1.0, label="DEA")
            axi.legend(loc="upper left", fontsize=6, framealpha=0.2,
                       facecolor=_PANEL, edgecolor="#30363d", labelcolor=_FG)
        elif ind == "RSI":
            for n, col in ((6, _GOLD), (12, _BLUE), (24, _PURPLE)):
                delta = d["close"].diff()
                upm = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
                dnm = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
                rs = upm / (dnm + 1e-9)
                axi.plot(x, 100 - 100 / (1 + rs), color=col, lw=1.0,
                         label=f"RSI{n}")
            axi.axhline(70, color=_DIM, lw=0.5, ls="--")
            axi.axhline(30, color=_DIM, lw=0.5, ls="--")
            axi.legend(loc="upper left", fontsize=6, ncol=3, framealpha=0.2,
                       facecolor=_PANEL, edgecolor="#30363d", labelcolor=_FG)
        elif ind == "缠论":
            try:
                try:
                    from ui.chan_theory import compute_chan, plot_chan
                except Exception:
                    from src.ui.chan_theory import compute_chan, plot_chan
                _ch = compute_chan(
                    d["open"].values, d["high"].values,
                    d["low"].values, d["close"].values)
                plot_chan(axi, x, d["close"].values, _ch, dark=True)
                _dates = ([str(v)[:10] for v in d["date"].values]
                          if "date" in d.columns else None)
                axi._chan_detail = {
                    "chan": _ch,
                    "closes": d["close"].values.astype(float),
                    "dates": _dates,
                }
            except Exception as _e:
                axi.text(.5, .5, f"缠论计算失败: {_e}",
                         transform=axi.transAxes, ha="center",
                         va="center", color=_DIM, fontsize=8)
        elif ind.startswith("成本·"):
            key = ind[3:]
            cdf = (cost_data or {}).get(key)
            if cdf is None or len(cdf) == 0:
                axi.text(.5, .5, f"{key} 主力成本加载中…",
                         transform=axi.transAxes, ha="center", va="center",
                         color=_DIM, fontsize=8)
            else:
                try:
                    from ui.chip_cost import compute_main_cost
                except Exception:
                    from src.ui.chip_cost import compute_main_cost
                dd = cdf.tail(120).reset_index(drop=True)
                cc = dd["close"].astype(float).values
                _cost = compute_main_cost(
                    dd["open"].values, dd["high"].values,
                    dd["low"].values, cc,
                    dd["volume"].values if "volume" in dd.columns
                    else np.ones(len(dd)))
                n = min(len(dd), len(d))
                xi = np.arange(len(d) - n, len(d))
                axi.plot(xi, cc[-n:], color="#90A4AE", lw=.8, alpha=.55,
                         label="收盘")
                axi.plot(xi, _cost["main"][-n:], color=_GOLD, lw=1.4,
                         label="主力成本")
                axi.fill_between(xi, _cost["lo90"][-n:],
                                 _cost["hi90"][-n:], color=_GOLD,
                                 alpha=.12, label="90%成本区")
                axi.legend(loc="upper left", fontsize=6, ncol=3,
                           framealpha=.15, facecolor=_PANEL,
                           edgecolor="#30363d", labelcolor=_FG)
                axi.set_ylabel("价格", color=_DIM, fontsize=7)
        elif ind.startswith("风警线"):
            # 钱龙风警线（34/13）+ 黄金坑
            try:
                from ui.speculator_watch import _calc_fengjing, _golden_pits
            except Exception:
                from src.ui.speculator_watch import (
                    _calc_fengjing, _golden_pits)
            _fj = _calc_fengjing(d["high"].values, d["low"].values,
                                 d["close"].values, 34, 13)
            axi.plot(x, _fj, color=_GOLD, lw=1.3, label="风警线")
            axi.axhline(80, color="#EF5350", lw=0.6, ls="--", alpha=0.8)
            axi.axhline(20, color="#26A69A", lw=0.6, ls="--", alpha=0.8)
            axi.fill_between(x, _fj, 20, where=(_fj < 20),
                             color="#26A69A", alpha=0.20, interpolate=True)
            axi.fill_between(x, _fj, 80, where=(_fj > 80),
                             color="#EF5350", alpha=0.18, interpolate=True)
            axi.set_ylim(0, 100)
            for _p in _golden_pits(_fj, 18, 3)[-3:]:
                _yv = _fj[_p["end"]]
                if not np.isnan(_yv):
                    axi.annotate("黄金坑",
                                 xy=(x[_p["end"]], max(2.0, _yv - 3)),
                                 xytext=(0, -9), textcoords="offset points",
                                 ha="center", va="top", fontsize=6,
                                 color=_GOLD, fontweight="bold")
                _xv = _fj[_p["exit"]]
                if not np.isnan(_xv):
                    axi.plot(x[_p["exit"]], _xv, "^", ms=6, color="#00C853")
            axi.legend(loc="upper left", fontsize=6, ncol=2, framealpha=0.2,
                       facecolor=_PANEL, edgecolor="#30363d", labelcolor=_FG)
        elif ind.startswith("融资"):
            # 两市融资余额（亿元），按日期对齐到 K 线
            _mm = _margin_map()
            _vals, _last = [], None
            for _dd in d["date"]:
                _k = str(_dd)[:10]
                if _k in _mm:
                    _last = _mm[_k]
                _vals.append(_last)
            if any(v is not None for v in _vals):
                _vv = np.array([v if v is not None else np.nan
                                for v in _vals], dtype=float)
                axi.plot(x, _vv, color="#FFA726", lw=1.4,
                         label="两市融资余额(亿)")
                axi.fill_between(x, _vv, float(np.nanmin(_vv)),
                                 color="#FFA726", alpha=0.15)
                _cur = _vals[-1]
                _p5 = [v for v in _vals[-6:] if v is not None]
                _chg = (_cur - _p5[0]) if len(_p5) >= 2 else None
                axi.annotate(
                    f"{_cur:,.0f} 亿" +
                    (f"（5日 {_chg:+,.0f}）" if _chg is not None else ""),
                    xy=(0.995, 0.92), xycoords="axes fraction",
                    ha="right", va="top", fontsize=6, color="#FFA726",
                    fontweight="bold")
            else:
                axi.text(.5, .5, "融资余额数据未取到（akshare 宏观接口）",
                         transform=axi.transAxes, ha="center", va="center",
                         color=_DIM, fontsize=8)
            axi.legend(loc="lower left", fontsize=6, framealpha=0.2,
                       facecolor=_PANEL, edgecolor="#30363d",
                       labelcolor=_FG)
        elif ind.startswith("资金"):
            # 资金附图：成交额（亿）+ 20 日均额，红柱=放量 绿柱=缩量
            import pandas as _pdf
            _amt = None
            for _c in ("amount", "成交额", "turnover", "成交金额"):
                if _c in d.columns:
                    _amt = (_pdf.to_numeric(d[_c], errors="coerce")
                            .values.astype(float) / 1e8)
                    break
            if _amt is None:
                _amt = (np.asarray(d["close"], float)
                        * np.asarray(d["volume"], float) / 1e8)
            _ma20 = _pdf.Series(_amt).rolling(20, min_periods=1).mean().values
            _cols = ["#EF5350" if _amt[i] >= _ma20[i] else "#26A69A"
                     for i in range(len(_amt))]
            axi.bar(x, _amt, color=_cols, width=0.65, alpha=0.85,
                    label="成交额(亿)")
            axi.plot(x, _ma20, color=_GOLD, lw=1.0, label="20日均额")
            _r = (_amt[-1] / _ma20[-1]) if _ma20[-1] else 0
            axi.annotate(f"量能 {_r:.2f}×", xy=(0.995, 0.92),
                         xycoords="axes fraction", ha="right", va="top",
                         fontsize=6, color=_GOLD, fontweight="bold")
            axi.legend(loc="upper left", fontsize=6, ncol=2,
                       framealpha=0.2, facecolor=_PANEL,
                       edgecolor="#30363d", labelcolor=_FG)
        elif ind == "主力成本":
            try:
                from ui.chip_cost import compute_main_cost, plot_main_cost
            except Exception:
                from src.ui.chip_cost import compute_main_cost, plot_main_cost
            _cost = compute_main_cost(
                d["open"].values, d["high"].values, d["low"].values,
                d["close"].values,
                d["volume"].values if "volume" in d.columns
                else np.ones(len(d)))
            plot_main_cost(axi, x, _cost, d["close"].values, dark=True)
            try:
                _dates = ([str(v)[:10] for v in d["date"].values]
                          if "date" in d.columns else None)
            except Exception:
                _dates = None
            axi._cost_detail = {"data": _cost,
                                "closes": d["close"].values,
                                "dates": _dates}
        else:  # KDJ
            low9 = d["low"].rolling(9).min()
            high9 = d["high"].rolling(9).max()
            rsv = (d["close"] - low9) / (high9 - low9 + 1e-9) * 100
            k = rsv.ewm(alpha=1 / 3, adjust=False).mean()
            dd = k.ewm(alpha=1 / 3, adjust=False).mean()
            j = 3 * k - 2 * dd
            axi.plot(x, k, color=_GOLD, lw=1.0, label="K")
            axi.plot(x, dd, color=_BLUE, lw=1.0, label="D")
            axi.plot(x, j, color=_PURPLE, lw=1.0, label="J")
            axi.axhline(80, color=_DIM, lw=0.5, ls="--")
            axi.axhline(20, color=_DIM, lw=0.5, ls="--")
            axi.legend(loc="upper left", fontsize=6, ncol=3, framealpha=0.2,
                       facecolor=_PANEL, edgecolor="#30363d", labelcolor=_FG)
        axi.set_title(ind + ("（ETF成交额参考）" if ind.startswith("国家队") else ""),
                      loc="left", fontsize=9, color=_FG, pad=2)
        _tk = np.linspace(0, max(len(d) - 1, 0), min(8, len(d))).astype(int)
        axi.set_xticks(_tk)
        axi.set_xticklabels([str(d["date"].iloc[i])[5:10] for i in _tk],
                            fontsize=7, color=_DIM)
        axi.tick_params(axis="x", labelbottom=True, labelsize=7,
                        labelcolor=_DIM, pad=1)

    # 样式
    for a in fig.axes:
        a.set_facecolor(_BG)
        a.grid(color="#21262d", lw=0.5, alpha=0.8)
        a.tick_params(colors=_DIM, labelsize=8)
        for s in a.spines.values():
            s.set_color("#30363d")
    ax.set_title(title, color=_FG, fontsize=11, loc="left", pad=6)
    ax.tick_params(labelbottom=False)
    axv.tick_params(labelbottom=False)

    last_ax = ind_axes[-1]
    ticks = np.linspace(0, max(len(d) - 1, 0), min(8, len(d))).astype(int)
    last_ax.set_xticks(ticks)
    last_ax.set_xticklabels([str(d["date"].iloc[i])[5:10] for i in ticks],
                            fontsize=8, color=_DIM)
    last_ax.set_xlim(-1, len(d))
    fig.subplots_adjust(left=0.055, right=0.995, top=0.965, bottom=0.055)
    try:
        fig.canvas.draw_idle()
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
# 主窗口
# ═══════════════════════════════════════════════════════════════
def show_ene_dialog(root, app=None, default_code=None, default_name=None,
                    parent_frame=None):
    """ENE 轨道交易工作台

    parent_frame 不为空时，直接嵌入该 Frame（作为「操盘计划」的一个 Tab），
    不再新建独立弹窗。
    """
    import pandas as pd  # noqa: F401  (确保依赖已加载)

    embedded = parent_frame is not None
    if embedded:
        dlg = parent_frame
        dlg.configure(bg=_BG)
    else:
        dlg = tk.Toplevel(root)
        dlg.title("📐 ENE 轨道交易工作台 — 观察池 + K线")
        dlg.geometry("1500x920")
        dlg.configure(bg=_BG)
        try:
            dlg.attributes("-topmost", True)
        except Exception:
            pass
        try:
            from ui.emotion_climate import attach_dialog
            attach_dialog(dlg, "ENE")
        except Exception:
            pass

    q: queue.Queue = queue.Queue()
    post = q.put
    state = {
        "items": load_watchlist(),
        "sel": None,
        "cache": {},
        "df": None,
        "indicators": ["KDJ"],
        "extras": [],
        "loading": False,
        "fig": None,
        "canvas": None,
        "pool_data": {},
        "pool_busy": set(),
        "sel_name": None,
    }

    # ── 顶栏 ──
    head = tk.Frame(dlg, bg="#0f1620", height=48)
    head.pack(fill=tk.X)
    head.pack_propagate(False)
    tk.Label(head, text="📐 ENE 轨道交易工作台", font=("", 15, "bold"),
             bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=14, pady=8)
    tk.Label(head, text="ENE(25,6,6) · 触下轨观察买点 / 触上轨观察卖点",
             font=("", 10), bg="#0f1620", fg=_DIM).pack(side=tk.LEFT, padx=6)

    def _btn(parent, text, bg, cmd, width=None, fg="white", padx=10):
        kw = {"text": text, "font": ("", 10, "bold"), "bg": bg, "fg": fg,
          "relief": tk.FLAT, "padx": padx, "command": cmd}
        if width:
            kw["width"] = width
        return tk.Button(parent, **kw)

    def _open_carousel_ene():
        """当前 ENE 观察股 → 独立走马灯弹窗"""
        code = state.get("sel") or (tree.selection()[0] if tree.selection() else None)
        if not code:
            messagebox.showinfo("ENE", "请先在观察池选中一只股票", parent=dlg)
            return
        name = state.get("sel_name")
        if not name:
            try:
                it = _find_item(code)
                name = it.get("name") if it else code
            except Exception:
                name = code
        try:
            from ui.carousel_tab import open_carousel_popup
        except Exception:
            from src.ui.carousel_tab import open_carousel_popup
        kind = ("etf" if str(code).startswith(("51", "52", "58", "15", "16"))
                else "stock")
        open_carousel_popup(dlg, name or code, code, kind)

    def _open_hf_ene():
        """⚡ 当前 ENE 标的 → 高频参与度弹窗（无标的则弹窗内下拉框自选）"""
        code = state.get("sel") or (tree.selection()[0] if tree.selection() else None)
        name = state.get("sel_name")
        if code and not name:
            try:
                it = _find_item(code)
                name = it.get("name") if it else None
            except Exception:
                name = None
        try:
            from ui.hf_participation import show_hf_participation
        except Exception:
            from src.ui.hf_participation import show_hf_participation
        show_hf_participation(dlg, [], mode="ene", focus=code, name=name or "")

    def _open_ene_wheel():
        """🎡 ENE 方向盘：观察池 → 低位车流 + ENE 低位股票（弹窗）"""
        pct_map = {}
        try:                          # 观察池表格里的涨跌幅（用于车上颜色/车速）
            for iid in tree.get_children():
                v = tree.item(iid, "values")
                if v and len(v) >= 4:
                    pct_map[str(v[0])] = float(str(v[3]).strip("%+"))
        except Exception:
            pct_map = {}
        try:
            items = [{"code": it["code"], "name": it["name"],
                      "pct": pct_map.get(it["code"], 0.0)}
                     for it in (state.get("items") or [])]
        except Exception:
            items = []
        try:
            cache = dict(state.get("cache") or {})
        except Exception:
            cache = {}
        try:
            try:
                from ui.steering_cockpit import open_ene_wheel as _oew
            except ImportError:
                from src.ui.steering_cockpit import open_ene_wheel as _oew
            _oew(dlg, items=items, cache=cache)
        except Exception as e:                        # noqa: BLE001
            traceback.print_exc()
            print(f"[ENE] 🎡 方向盘打开失败: {e}", flush=True)
            messagebox.showerror("ENE 方向盘", f"打开失败：{e}", parent=dlg)

    status_var = tk.StringVar(value="就绪")
    _btn(head, "⚡ 高频参与度", "#00897B", _open_hf_ene, padx=8).pack(
        side=tk.RIGHT, padx=6, pady=7)
    _btn(head, "🎡 方向盘", "#6A1B9A", _open_ene_wheel, padx=10).pack(
        side=tk.RIGHT, padx=6, pady=7)
    tk.Label(head, textvariable=status_var, font=("", 9),
             bg="#0f1620", fg=_DIM).pack(side=tk.RIGHT, padx=8)
    if not embedded:                      # 嵌入 Tab 时不给「关闭」（会拆掉整个 Tab）
        _btn(head, "关闭", "#455A64", dlg.destroy).pack(side=tk.RIGHT,
                                                         padx=8, pady=7)

    # ── 主体 ──
    body = ttk.PanedWindow(dlg, orient=tk.HORIZONTAL)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # ═══ 左侧观察池 ═══
    left = tk.Frame(body, bg=_PANEL, width=620)
    body.add(left, weight=1)

    lb = tk.Frame(left, bg=_PANEL)
    lb.pack(fill=tk.X, padx=8, pady=(8, 4))
    tk.Label(lb, text="📋 ENE 观察池", font=("", 12, "bold"),
             bg=_PANEL, fg=_BLUE).pack(side=tk.LEFT)
    _btn(lb, "➕ 添加", "#2E7D32", lambda: _edit_item(None), padx=8).pack(
        side=tk.RIGHT, padx=3)
    _btn(lb, "✏️ 编辑", "#1565C0", lambda: _edit_item("edit"), padx=8).pack(
        side=tk.RIGHT, padx=3)
    _btn(lb, "🗑 删除", "#B71C1C", lambda: _delete_item(), padx=8).pack(
        side=tk.RIGHT, padx=3)

    lb2 = tk.Frame(left, bg=_PANEL)
    lb2.pack(fill=tk.X, padx=8, pady=(0, 4))
    _btn(lb2, "🔄 刷新行情", "#455A64", lambda: _refresh_all(), padx=8).pack(
        side=tk.LEFT, padx=(0, 4))
    _btn(lb2, "📐 计算信号", "#00695C", lambda: _refresh_all(), padx=8).pack(
        side=tk.LEFT, padx=4)
    _btn(lb2, "🔍 优质ENE推荐", "#6A1B9A", lambda: _open_recommend(), padx=8).pack(
        side=tk.LEFT, padx=4)
    _btn(lb2, "❓ 说明", "#37474F", lambda: _open_help(), padx=8, fg=_GOLD).pack(
        side=tk.RIGHT, padx=2)
    _btn(lb2, "🎠 走马灯", "#4527A0", _open_carousel_ene, padx=8).pack(
        side=tk.RIGHT, padx=2)

    st = ttk.Style()
    try:
        st.configure("ENE.Treeview", background=_PANEL, foreground=_FG,
                     fieldbackground=_PANEL, rowheight=30,
                     font=("", 11, "bold"))
        st.configure("ENE.Treeview.Heading", background="#21262d",
                     foreground=_GOLD, font=("", 11, "bold"))
        st.map("ENE.Treeview", background=[("selected", "#1f6feb")])
        st.configure("ENE.TNotebook.Tab", background="#21262d",
                     foreground=_DIM, padding=(4, 2), font=("", 8))
        st.map("ENE.TNotebook.Tab",
               background=[("selected", "#1f6feb")],
               foreground=[("selected", "white")])
    except Exception:
        pass

    nb = ttk.Notebook(left, style="ENE.TNotebook")
    nb.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 6))
    tab_watch = tk.Frame(nb, bg=_PANEL)
    nb.add(tab_watch, text="📋 观察池")

    cols = [("code", "代码"), ("name", "名称"), ("price", "现价"),
            ("pct", "涨跌幅"), ("signal", "ENE信号"),
            ("dir", "轨道方向"), ("score", "评分")]
    tree = ttk.Treeview(tab_watch, columns=[c for c, _ in cols], show="headings",
                        style="ENE.Treeview", height=22)
    for (c, t), w in zip(cols, [62, 102, 66, 72, 96, 76, 52]):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor="center")
    tree.column("name", anchor="w")
    tree.tag_configure("up", foreground=_RED)
    tree.tag_configure("dn", foreground=_GREEN)
    vsb = ttk.Scrollbar(tab_watch, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=(2, 8))
    vsb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(2, 8))

    # ── 左侧股票来源 Tab（复用 Martin 的数据源，免去 Martin 选股 Tab）──
    src_trees = {}

    def _make_src_tab(title, default_src):
        f = tk.Frame(nb, bg=_PANEL)
        nb.add(f, text=title)
        tv = ttk.Treeview(f, columns=("code", "name", "src"), show="headings",
                          style="ENE.Treeview", height=22)
        for c, t, w in [("code", "代码", 78), ("name", "名称", 150),
                        ("src", "来源", 110)]:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="center")
        tv.column("name", anchor="w")
        sv = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sv.set)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=4)
        sv.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 6), pady=4)

        def on_pick(_e=None, w=tv):
            sel = w.selection()
            if not sel:
                return
            vals = w.item(sel[0], "values")
            if len(vals) < 2:
                return
            code = "".join(ch for ch in str(vals[0]) if ch.isdigit())[-6:]
            if len(code) != 6:
                code = str(vals[0])
            # 来源列决定取数方式：ETF / 指数 / 个股
            tag = str(vals[2]) if len(vals) > 2 else ""
            kind = ("etf" if "ETF" in tag
                    else "index" if "指数" in tag else "stock")
            _show_chart(code, str(vals[1]), kind)

        tv.bind("<<TreeviewSelect>>", on_pick)
        tv.bind("<Double-1>", on_pick)
        src_trees[title] = (tv, default_src)
        return tv

    # 🆕 指数 / 基金 两个专用页（点行 → 右侧 K线/融资融券 联动）
    _make_src_tab("📈 指数", "指数")
    _make_src_tab("💰 基金", "基金")
    _make_src_tab("🎯 机会K", "机会K")
    _make_src_tab("📊 主流板块", "主流板块")
    _make_src_tab("📯 淘股吧", "淘股吧")
    _make_src_tab("🧭 韭研公社", "韭研公社")
    _make_src_tab("👤 持仓自选", "持仓自选")
    _make_src_tab("🔥 涨停热门", "涨停热门")
    _make_src_tab("⭐ 经典票", "经典票")

    # ── 📉 ENE 低位页：观察池全部股票 → 贴近/跌破 lower 且三线向上的 ──
    tab_low = tk.Frame(nb, bg=_PANEL)
    nb.add(tab_low, text="📉 ENE 低位")
    low_bar = tk.Frame(tab_low, bg=_PANEL)
    low_bar.pack(fill=tk.X, padx=6, pady=(6, 2))
    low_var = tk.StringVar(
        value="扫描观察池全部股票 → 贴近/跌破 lower 且三线向上")
    tk.Label(low_bar, textvariable=low_var, bg=_PANEL, fg=_GOLD,
             font=("", 9, "bold")).pack(side=tk.LEFT)
    low_cols = [("code", "代码"), ("name", "名称"), ("price", "现价"),
                ("pct", "涨跌幅"), ("pos", "轨道位置"), ("dir", "轨道方向"),
                ("succ", "成功率"), ("score", "评分")]
    low_tree = ttk.Treeview(tab_low, columns=[c for c, _ in low_cols],
                            show="headings", style="ENE.Treeview", height=20)
    for (c, t), w in zip(low_cols, [62, 100, 66, 72, 78, 76, 60, 52]):
        low_tree.heading(c, text=t)
        low_tree.column(c, width=w, anchor="center")
    low_tree.column("name", anchor="w")
    low_tree.tag_configure("deep", foreground=_GOLD)
    low_tree.tag_configure("low", foreground="#9be7a1")
    vsb_low = ttk.Scrollbar(tab_low, orient="vertical", command=low_tree.yview)
    low_tree.configure(yscrollcommand=vsb_low.set)
    low_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True,
                  padx=(8, 0), pady=(2, 8))
    vsb_low.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(2, 8))

    low_state = {"busy": False}
    low_q = queue.Queue()          # 后台线程 → 主线程（Tk 不支持子线程 after）

    def _lnum(v, d=0.0):
        try:
            f = float(v)
            return d if f != f else f
        except Exception:
            return d

    def _low_fill(rows):
        low_tree.delete(*low_tree.get_children())
        for r in rows:
            pos = _lnum(r.get("pos"))
            low_tree.insert("", "end", iid=str(r["code"]),
                            tags=("deep" if pos <= 8 else "low",),
                            values=(r["code"], r["name"],
                                    f"{_lnum(r.get('price')):.2f}",
                                    f"{_lnum(r.get('pct')):+.2f}%",
                                    f"{pos:.0f}%",
                                    _dir_text(r.get("trend")),
                                    f"{_lnum(r.get('success')):.0f}%",
                                    f"{_lnum(r.get('score')):.0f}"))
        low_var.set(f"✅ 低位 {len(rows)} 只（≤22% 且三线向上）· 双击看 K 线")

    def _scan_low():
        if low_state["busy"]:
            return
        items = [{"code": it.get("code"), "name": it.get("name")}
                 for it in (state.get("items") or []) if it.get("code")]
        if not items:
            low_var.set("观察池是空的，先添加股票再扫描")
            return
        low_state["busy"] = True
        low_var.set(f"⏳ 正在计算 {len(items)} 只股票的 ENE…")
        cache = dict(state.get("cache") or {})

        def _w():
            rows, low = [], []
            try:
                try:
                    from ui.steering_cockpit import ene_scan, ene_low_rows
                except ImportError:
                    from src.ui.steering_cockpit import ene_scan, ene_low_rows
                rows = ene_scan(items, cache)
                low = ene_low_rows(rows)
            except Exception as e:                    # noqa: BLE001
                traceback.print_exc()
                print(f"[ENE] 低位扫描失败: {e}", flush=True)
            low_q.put((rows, low))

        threading.Thread(target=_w, daemon=True).start()

    def _low_poll():
        try:
            while True:
                rows, low = low_q.get_nowait()
                low_state["busy"] = False
                if not rows:
                    low_var.set("❌ 没取到日线（检查网络 / 代码）")
                else:
                    _low_fill(low)
                    if not low:
                        low_var.set(f"共算 {len(rows)} 只，暂无「低位且三线向上」")
        except queue.Empty:
            pass
        except Exception:                             # noqa: BLE001
            traceback.print_exc()
        try:
            if dlg.winfo_exists():
                dlg.after(400, _low_poll)
        except Exception:
            pass

    dlg.after(400, _low_poll)

    def _low_pick(_e=None):
        sel = low_tree.selection()
        if not sel:
            return
        vals = low_tree.item(sel[0], "values")
        if len(vals) >= 2:
            _show_chart(str(vals[0]), str(vals[1]), "stock")

    low_tree.bind("<<TreeviewSelect>>", _low_pick)
    low_tree.bind("<Double-1>", _low_pick)
    _btn(low_bar, "🔄 扫描低位", "#00695C", _scan_low, padx=8).pack(
        side=tk.RIGHT, padx=2)

    def _on_low_tab(_e=None):
        try:
            if (nb.select() == str(tab_low)
                    and not low_tree.get_children()
                    and not low_state["busy"]):
                _scan_low()                    # 第一次切到该页自动扫一次
        except Exception:
            pass

    nb.bind("<<NotebookTabChanged>>", _on_low_tab)

    # ═══ 右侧：K线 ═══
    right = tk.Frame(body, bg=_BG)
    body.add(right, weight=4)

    right_nb = ttk.Notebook(right, style="ENE.TNotebook")
    right_nb.pack(fill=tk.BOTH, expand=True)
    tab_kline = tk.Frame(right_nb, bg=_BG)
    right_nb.add(tab_kline, text="📐 ENE K线")
    tab_judge = tk.Frame(right_nb, bg=_BG)
    right_nb.add(tab_judge, text="🧭 综判")
    tab_margin = tk.Frame(right_nb, bg=_BG)
    right_nb.add(tab_margin, text="💰 融资融券")
    try:
        from ui.margin_tab import MarginTab
    except Exception:
        from src.ui.margin_tab import MarginTab
    margin_tab = MarginTab(tab_margin, dlg, app)

    info = tk.Frame(tab_kline, bg="#0f1620")
    info.pack(fill=tk.X)
    name_var = tk.StringVar(value="—")
    price_var = tk.StringVar(value="—")
    ene_var = tk.StringVar(value="—")
    pos_var = tk.StringVar(value="—")
    sig_var = tk.StringVar(value="—")
    tk.Label(info, textvariable=name_var, font=("", 13, "bold"),
             bg="#0f1620", fg=_FG).pack(side=tk.LEFT, padx=10, pady=6)
    tk.Label(info, textvariable=price_var, font=("", 11, "bold"),
             bg="#0f1620", fg=_FG).pack(side=tk.LEFT, padx=8)
    tk.Label(info, textvariable=ene_var, font=("", 10),
             bg="#0f1620", fg=_BLUE).pack(side=tk.LEFT, padx=8)
    tk.Label(info, textvariable=pos_var, font=("", 10),
             bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=8)
    tk.Label(info, textvariable=sig_var, font=("", 11, "bold"),
             bg="#0f1620", fg=_FG).pack(side=tk.LEFT, padx=8)

    ind_bar = tk.Frame(tab_kline, bg=_BG)
    ind_bar.pack(fill=tk.X, padx=8, pady=(2, 0))
    tk.Label(ind_bar, text="附图(可多选):", font=("", 9), bg=_BG, fg=_DIM).pack(
        side=tk.LEFT)

    def _sync_ind_btns():
        for b in ind_btns:
            nm = str(b.cget("text")).lstrip("✓")
            sel = nm in state["indicators"]
            b.config(text=("✓" + nm) if sel else nm,
                     fg="#000000",
                     font=("", 9, "bold" if sel else "normal"),
                     relief=tk.SUNKEN if sel else tk.RAISED)

    def _toggle_indicator(name):
        inds = state["indicators"]
        if name in inds:
            if len(inds) == 1:
                return
            inds.remove(name)
        else:
            if len(inds) >= 8:
                status_var.set("附图已满(最多8个)，请先移除")
                return
            inds.append(name)
        _sync_ind_btns()
        _redraw()

    ind_btns = []
    for nm in _INDICATORS:
        sel = nm in state["indicators"]
        b = tk.Button(ind_bar, text=("✓" + nm) if sel else nm,
                      font=("", 9, "bold" if sel else "normal"),
                      bg="#E0E0E0", fg="#000000", activeforeground="#000000",
                      activebackground="#B0BEC5", relief=tk.SUNKEN,
                      padx=8, command=lambda n=nm: _toggle_indicator(n))
        b.pack(side=tk.LEFT, padx=2)
        ind_btns.append(b)

    # ── 预设模式：模式1 = 一组常用附图指标，选中即一键勾上 ──
    # ── 预设模式：10 个槽位，可保存 / 可选择（模式资金 = 资金类组合）──
    _MODES_FILE = os.path.expanduser("~/.stockyidong_ene_modes.json")
    _PRESETS = {
        "模式1": ["KDJ", "MACD", "主力成本", "缠论"],
        "模式资金": ["主力成本", "风警线", "资金流"],
    }
    try:  # 兼容旧的单模式文件
        with open(os.path.expanduser("~/.stockyidong_ene_mode1.json"),
                  "r", encoding="utf-8") as _f:
            _m1 = json.load(_f)
        if isinstance(_m1, list) and _m1:
            _PRESETS["模式1"] = [t for t in _m1 if t in _INDICATORS][:8]
    except Exception:
        pass
    try:  # 读取已保存的多模式
        with open(_MODES_FILE, "r", encoding="utf-8") as _f:
            _sv = json.load(_f)
        if isinstance(_sv, dict):
            for _k, _v in _sv.items():
                if isinstance(_v, list) and _v:
                    _PRESETS[str(_k)] = [t for t in _v
                                        if t in _INDICATORS][:8]
    except Exception:
        pass
    _SLOTS = [f"模式{i}" for i in range(1, 11)]

    def _save_modes_file():
        try:
            with open(_MODES_FILE, "w", encoding="utf-8") as _f:
                json.dump(_PRESETS, _f, ensure_ascii=False, indent=1)
        except Exception:
            traceback.print_exc()

    def _apply_preset(name=None):
        tags = _PRESETS.get(name or preset_var.get())
        if not tags:
            status_var.set(f"「{name or preset_var.get()}」还没有保存内容，"
                           "先勾选附图再点「💾 保存到当前模式」")
            return
        keep = [t for t in state["indicators"] if t not in _INDICATORS]
        state["indicators"] = ([t for t in tags]
                               + [t for t in keep if t not in tags])[:8]
        _sync_ind_btns()
        _redraw()
        status_var.set(f"{name or preset_var.get()}：已勾选 " +
                       "+".join(tags))

    def _save_mode():
        name = str(preset_var.get() or "").strip() or "模式1"
        inds = [t for t in state["indicators"] if t in _INDICATORS]
        if not inds:
            status_var.set("当前没有勾选附图指标，未保存")
            return
        _PRESETS[name] = inds
        _save_modes_file()
        status_var.set(f"已保存到「{name}」：" + "+".join(inds))

    tk.Label(ind_bar, text="预设模式:", font=("", 9),
             bg=_BG, fg=_DIM).pack(side=tk.LEFT, padx=(10, 2))
    preset_var = tk.StringVar(value="模式1")
    _pv = list(_SLOTS)
    for _k in _PRESETS:
        if _k not in _pv:
            _pv.append(_k)
    preset_cb = ttk.Combobox(ind_bar, textvariable=preset_var,
                             values=_pv, state="readonly",
                             width=10, font=("", 9))
    preset_cb.pack(side=tk.LEFT, padx=2)
    preset_cb.bind("<<ComboboxSelected>>",
                   lambda e: _apply_preset(preset_var.get()))
    tk.Button(ind_bar, text="💾 保存到当前模式", font=("", 9), bg="#E0E0E0",
              fg="#000000", activeforeground="#000000", relief=tk.RAISED,
              padx=6, command=_save_mode).pack(side=tk.LEFT, padx=2)
    # 打开即套用模式1
    state["indicators"] = ([t for t in _PRESETS["模式1"]]
                           + [t for t in state["indicators"]
                              if t not in _INDICATORS])[:8]
    preset_var.set("模式1")
    _sync_ind_btns()

    tk.Label(ind_bar, text="指数/ETF:", font=("", 9),
             bg=_BG, fg=_DIM).pack(side=tk.LEFT, padx=(10, 2))
    opt_var = tk.StringVar(value=list(_POOL_OPTIONS)[0])
    opt_cb = ttk.Combobox(ind_bar, textvariable=opt_var,
                          values=list(_POOL_OPTIONS), state="readonly",
                          width=20, font=("", 9))
    opt_cb.pack(side=tk.LEFT, padx=2)
    chips_var = tk.StringVar(value="已加: 无")

    def _add_extra():
        item = _POOL_OPTIONS.get(opt_var.get())
        if not item:
            return
        label, spec = item
        is_macro = spec.startswith("MACRO:")
        tags = [label + "走势"] if is_macro else [label + "乖离", label + "广度"]
        if all(t in state["indicators"] for t in tags):
            for t in tags:
                state["indicators"].remove(t)
            state["extras"] = [e for e in state["extras"] if e[0] != label]
            status_var.set(f"已移除 {label}")
        else:
            if len(state["indicators"]) + len(tags) > 5:
                status_var.set("附图已满(最多8个)，请先移除")
                return
            for t in tags:
                if t not in state["indicators"]:
                    state["indicators"].append(t)
            if label not in [e[0] for e in state["extras"]]:
                state["extras"].append((label, spec))
            _ensure_pool(label, spec)
            status_var.set(f"已添加 {label}")
        chips_var.set("已加: " + ("、".join(l for l, _ in state["extras"]) or "无"))
        _redraw()

    tk.Button(ind_bar, text="＋ 添加/移除", font=("", 9, "bold"),
              bg="#E0E0E0", fg="#000000", activeforeground="#000000",
              relief=tk.RAISED, padx=6,
              command=_add_extra).pack(side=tk.LEFT, padx=3)
    tk.Label(ind_bar, textvariable=chips_var, font=("", 9),
             bg=_BG, fg=_GOLD).pack(side=tk.LEFT, padx=8)
    tk.Label(ind_bar, text="B=触下轨反弹  S=触上轨回落",
             font=("", 9), bg=_BG, fg=_DIM).pack(side=tk.RIGHT, padx=6)

    chart_host = tk.Frame(tab_kline, bg=_BG)
    chart_host.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # ═══════════════════════════════════════════════════════════
    # 🧭 综判 Tab — 指数/ETF 6060 + 资金 + 估值 + AI
    # ═══════════════════════════════════════════════════════════
    jt_top = tk.Frame(tab_judge, bg="#0f1620")
    jt_top.pack(fill=tk.X)
    tk.Label(jt_top, text="🧭 大盘综判", font=("", 13, "bold"),
             bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=10, pady=6)
    jt_status = tk.StringVar(value="点「刷新综判」加载数据（首次约 20 秒）")
    tk.Label(jt_top, textvariable=jt_status, font=("", 9),
             bg="#0f1620", fg=_DIM).pack(side=tk.LEFT, padx=8)

    _JT_NAMES = ["上证50", "沪深300", "创业板指", "科创50", "证券ETF", "半导体ETF"]
    jt_sel = {n: tk.BooleanVar(value=(n == "上证50")) for n in _JT_NAMES}
    sel_row = tk.Frame(tab_judge, bg=_BG)
    sel_row.pack(fill=tk.X, padx=10, pady=(2, 2))
    tk.Label(sel_row, text="显示:", font=("", 10, "bold"),
             bg=_BG, fg=_GOLD).pack(side=tk.LEFT, padx=(0, 6))
    for _n in _JT_NAMES:
        tk.Checkbutton(sel_row, text=_n, variable=jt_sel[_n],
                       font=("", 10), bg=_BG, fg=_FG,
                       selectcolor="#21262d", activebackground=_BG,
                       activeforeground=_GOLD,
                       command=lambda: _jt_selection_changed()).pack(
            side=tk.LEFT, padx=4)

    ai_head = tk.Frame(tab_judge, bg="#0f1620")
    ai_head.pack(fill=tk.X, padx=4, pady=(2, 0))
    tk.Label(ai_head, text="🧠 AI 综判 / 规则结论", font=("", 12, "bold"),
             bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=8, pady=4)
    tk.Button(ai_head, text="🔍 放大说明", font=("", 10, "bold"),
              bg="#37474F", fg="white", relief=tk.FLAT, padx=8,
              command=lambda: _open_ai_popup()).pack(side=tk.RIGHT, padx=6)

    ai_box = scrolledtext.ScrolledText(tab_judge, height=7, wrap=tk.WORD,
                                       font=("", 13), bg="#0f1620", fg=_FG,
                                       insertbackground=_FG, borderwidth=0)
    ai_box.pack(fill=tk.X, padx=6, pady=(0, 4))
    ai_box.insert("1.0", "AI 综判：点击右上角「🔄 刷新综判」后生成。")

    jt_host = tk.Frame(tab_judge, bg=_BG)
    jt_host.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))

    jt_state = {"busy": False, "loaded": False, "fig": None,
                "canvas": None, "ai_text": "", "last": None,
                "q": queue.Queue()}

    def _open_ai_popup():
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(dlg, "🧭 AI 综判说明",
                        jt_state.get("ai_text") or ai_box.get("1.0", "end"),
                        initial_size=16)

    _JT_POOLS = [
        ("上证50", "上证50"), ("沪深300", "沪深300"),
        ("创业板指", "创业板指"), ("科创50", "科创"),
        ("证券ETF", "ETF:512880"), ("半导体ETF", "ETF:512480"),
    ]

    def _jt_latest(rows, descending=False):
        if not rows:
            return {}
        return rows[0] if descending else rows[-1]

    def _rule_text(snap, pools, macro, val):
        lines = ["【盘面判断】"]
        hs = _jt_latest(pools.get("沪深300") or [], True)
        if hs:
            above = hs.get("above_pct", 0)
            bias = hs.get("avg_bias", 0)
            tone = "强势" if above >= 65 else ("弱势" if above < 35 else "中性")
            lines.append(f"沪深300 站上MA60 {above:.0f}%（{tone}），"
                         f"平均乖离 {bias:+.2f}%，近5根下穿 {hs.get('dn5',0)} / "
                         f"上穿 {hs.get('up5',0)} 只。")
        if snap:
            s = "；".join(f"{x['name']} {x['pct']:+.2f}%（量{x['vol']:.0f}亿股）"
                         for x in snap)
            lines.append("指数快照：" + s)
        lines.append("\n【广度分析】")
        for name in ("上证50", "沪深300", "创业板指", "科创50",
                     "证券ETF", "半导体ETF"):
            r = _jt_latest(pools.get(name) or [], True)
            if r:
                lines.append(f"{name}: 站上 {r.get('above_pct',0):.0f}% · "
                             f"乖离 {r.get('avg_bias',0):+.2f}% · "
                             f"下穿{r.get('dn5',0)}/上穿{r.get('up5',0)}")
        lines.append("\n【资金与估值】")
        a = _jt_latest(macro.get("amount") or [])
        n = _jt_latest(macro.get("national") or [])
        m = _jt_latest(macro.get("margin") or [])
        v = _jt_latest(val or [])
        if a:
            lines.append(f"全A成交量 {a.get('value',0):.0f} 亿股")
        if n:
            lines.append(f"宽基ETF成交额（国家队参考）{n.get('value',0):.0f} 亿元")
        if m:
            lines.append(f"沪市融资净买入 {m.get('value',0):+.0f} 亿元")
        if v:
            q = v.get("q10", 0) * 100
            lines.append(f"全A中位 PE-TTM {v.get('pe',0):.1f} 倍，"
                         f"近10年分位 {q:.0f}%")
        lines.append("\n【板块与持仓建议】")
        weak = [k for k in ("创业板指", "科创50", "证券ETF", "半导体ETF")
                if _jt_latest(pools.get(k) or [], True).get("above_pct", 50) < 35]
        if hs.get("above_pct", 50) >= 65:
            lines.append("大盘广度健康：可维持 6~7 成仓位，回踩不破 MA60 的强势板块优先。")
        elif hs.get("above_pct", 50) < 35:
            lines.append("大盘广度偏弱：建议降至 3 成以下，反弹减仓，等待站上比例回升到 50% 再试。")
        else:
            lines.append("多空分歧：建议 4~5 成仓位，只做 6060 上方且资金流入的板块。")
        if weak:
            lines.append("弱势方向：" + "、".join(weak) + "，暂避或等企稳。")
        return "\n".join(lines)

    def _jt_snapshots():
        import akshare as ak
        out = []
        for name, sym in [("上证指数", "sh000001"), ("沪深300", "sh000300"),
                          ("创业板指", "sz399006"), ("科创50", "sh000688")]:
            try:
                d = ak.stock_zh_index_daily(symbol=sym).tail(2)
                if len(d) >= 2:
                    last = float(d["close"].iloc[-1])
                    prev = float(d["close"].iloc[-2])
                    pct = (last / prev - 1) * 100 if prev else 0
                    vol = float(d["volume"].iloc[-1]) / 1e8
                    out.append({"name": name, "pct": pct, "vol": vol})
            except Exception:
                pass
        return out

    def _jt_draw(snap, pools, macro, val, ai_text=None, selected=None):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import numpy as _np
        show_names = selected if selected else _JT_NAMES

        def _date_ticks(ax, dates, nticks=6):
            n = len(dates)
            if not n:
                return
            idx = _np.linspace(0, n - 1, min(nticks, n)).astype(int)
            ax.set_xticks(idx)
            ax.set_xticklabels([str(dates[i])[5:10] for i in idx],
                               color=_DIM, fontsize=7)
            ax.tick_params(axis="x", labelbottom=True, labelsize=7,
                           labelcolor=_DIM)
        fig = Figure(figsize=(12, 9.2), dpi=100, facecolor=_BG)
        gs = fig.add_gridspec(3, 2, hspace=0.42, wspace=0.18)
        colors = {"上证50": "#FFD54F", "沪深300": "#42A5F5",
                  "创业板指": "#AB47BC", "科创50": "#26A69A",
                  "证券ETF": "#FF7043", "半导体ETF": "#EC407A"}

        def style(ax, title):
            ax.set_facecolor("#0f1620")
            ax.set_title(title, color=_FG, fontsize=10, loc="left", pad=4)
            ax.tick_params(colors=_DIM, labelsize=7)
            ax.grid(alpha=.2, ls=":", color="#37474F")
            for s in ax.spines.values():
                s.set_color("#30363d")

        # 1 乖离
        ax1 = fig.add_subplot(gs[0, 0]); style(ax1, "① 指数/ETF 6060 平均乖离%")
        for name in show_names:
            rows = list(reversed((pools.get(name) or [])[:60]))
            if rows:
                ax1.plot(range(len(rows)), [r["avg_bias"] for r in rows],
                         color=colors.get(name, "#90A4AE"), lw=1.1, label=name)
        ax1.axhline(0, color="#90A4AE", lw=.6)
        ax1.legend(fontsize=6, ncol=2, facecolor="#0f1620",
                   edgecolor="#30363d", labelcolor=_FG, loc="upper left")
        _ref = list(reversed(next((pools.get(n) or [] for n in show_names
                                  if pools.get(n)), [])[:60]))
        _date_ticks(ax1, [r["date"] for r in _ref])
        # 2 广度
        ax2 = fig.add_subplot(gs[0, 1]); style(ax2, "② 站上 MA60 广度%")
        for name in show_names:
            rows = list(reversed((pools.get(name) or [])[:60]))
            if rows:
                ax2.plot(range(len(rows)), [r["above_pct"] for r in rows],
                         color=colors.get(name, "#90A4AE"), lw=1.1, label=name)
        ax2.axhline(50, color="#FFD54F", lw=.7, ls="--")
        ax2.axhline(35, color="#26A69A", lw=.5, ls=":")
        ax2.set_ylim(0, 100)
        ax2.legend(fontsize=6, ncol=2, facecolor="#0f1620",
                   edgecolor="#30363d", labelcolor=_FG, loc="upper left")
        _date_ticks(ax2, [r["date"] for r in _ref])
        # 3 成交量 + 国家队
        ax3 = fig.add_subplot(gs[1, 0]); style(ax3, "③ 全A成交量 与 宽基ETF成交额")
        a = macro.get("amount") or []
        n = macro.get("national") or []
        if a:
            ax3.bar(range(len(a[-60:])), [r["value"] for r in a[-60:]],
                    color="#42A5F5", alpha=.65, width=.7)
            ax3.set_ylabel("全A成交量(亿股)", color=_DIM, fontsize=7)
        ax3b = ax3.twinx()
        nmap = {r["date"]: r["value"] for r in n}
        if a:
            xs = [i for i, r in enumerate(a[-60:]) if r["date"] in nmap]
            ax3b.plot(xs, [nmap[a[-60:][i]["date"]] for i in xs],
                      color="#FFD54F", lw=1.2)
            ax3b.set_ylabel("宽基ETF成交额(亿元)", color=_DIM, fontsize=7)
            ax3b.tick_params(colors=_DIM, labelsize=7)
        _date_ticks(ax3, [r["date"] for r in a[-60:]])
        # 4 融资
        ax4 = fig.add_subplot(gs[1, 1]); style(ax4, "④ 沪市融资净买入(亿元)")
        m = (macro.get("margin") or [])[-60:]
        if m:
            vals = [r["value"] for r in m]
            ax4.bar(range(len(vals)), vals,
                    color=["#EF5350" if v >= 0 else "#26A69A" for v in vals],
                    width=.7)
            ax4.axhline(0, color="#90A4AE", lw=.6)
        _date_ticks(ax4, [r["date"] for r in m])
        # 5 估值
        ax5 = fig.add_subplot(gs[2, 0]); style(ax5, "⑤ 全A中位 PE-TTM 与近10年分位")
        v = (val or [])[-90:]
        if v:
            pes = [r["pe"] for r in v]
            ax5.plot(range(len(pes)), pes, color="#AB47BC", lw=1.3)
            ax5.fill_between(range(len(pes)), min(pes), pes,
                             color="#AB47BC", alpha=.15)
            last = v[-1]
            ax5.set_title(f"⑤ 全A中位 PE-TTM {last['pe']:.1f} 倍 · "
                          f"近10年分位 {last['q10']*100:.0f}%",
                          color=_FG, fontsize=10, loc="left", pad=4)
        _date_ticks(ax5, [r["date"] for r in v])
        # 6 快照 + 结论
        ax6 = fig.add_subplot(gs[2, 1]); ax6.axis("off")
        ax6.set_title("⑥ 最新快照", color=_FG, fontsize=10, loc="left", pad=4)
        lines = []
        for s in snap:
            lines.append(f"{s['name']}  {s['pct']:+.2f}%   量 {s['vol']:.0f} 亿股")
        hs = _jt_latest(pools.get("沪深300") or [], True)
        if hs:
            lines.append("")
            lines.append(f"沪深300 广度 {hs.get('above_pct',0):.0f}% · "
                         f"乖离 {hs.get('avg_bias',0):+.2f}%")
            lines.append(f"近5根 下穿 {hs.get('dn5',0)} / 上穿 {hs.get('up5',0)} 只")
        ax6.text(0.02, 0.92, "\n".join(lines), transform=ax6.transAxes,
                 va="top", ha="left", color=_FG, fontsize=8, linespacing=1.6)

        if jt_state["fig"] is not None:
            try:
                jt_state["fig"].clear()
            except Exception:
                pass
        if jt_state["canvas"] is None:
            canvas = FigureCanvasTkAgg(fig, jt_host)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            jt_state["canvas"] = canvas
        else:
            jt_state["canvas"].figure = fig
            jt_state["canvas"].get_tk_widget().destroy()
            canvas = FigureCanvasTkAgg(fig, jt_host)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            jt_state["canvas"] = canvas
        jt_state["fig"] = fig
        try:
            canvas.draw()
        except Exception:
            pass

        # AI 文本
        if ai_text:
            ai_box.delete("1.0", tk.END)
            ai_box.insert("1.0", ai_text)
            jt_state["ai_text"] = ai_text
        jt_state["loaded"] = True

    def _jt_selection_changed():
        last = jt_state.get("last")
        if not last:
            return
        sel = [n for n in _JT_NAMES if jt_sel[n].get()]
        if not sel:
            jt_status.set("⚠️ 至少选择一个指数/ETF")
            return
        snap, pools, macro, val = last
        _jt_draw(snap, pools, macro, val,
                 jt_state.get("ai_text"), selected=sel)

    def _jt_load():
        if jt_state["busy"]:
            return
        jt_state["busy"] = True
        jt_status.set("⏳ 加载指数/ETF 6060、资金、估值…")

        def worker():
            pools, macro, val, snap = {}, {}, [], []
            try:
                try:
                    from ui.tab_6060 import (get_pool_daily, get_macro_series,
                                             get_market_valuation)
                except Exception:
                    from src.ui.tab_6060 import (get_pool_daily, get_macro_series,
                                                 get_market_valuation)
                for name, spec in _JT_POOLS:
                    try:
                        pools[name] = get_pool_daily(spec) or []
                    except Exception:
                        pools[name] = []
                for key in ("amount", "national", "margin"):
                    try:
                        macro[key] = get_macro_series(key) or []
                    except Exception:
                        macro[key] = []
                try:
                    val = get_market_valuation() or []
                except Exception:
                    val = []
                try:
                    snap = _jt_snapshots()
                except Exception:
                    snap = []
            except Exception:
                traceback.print_exc()

            rule = _rule_text(snap, pools, macro, val)
            ai_text = rule
            if app is not None and hasattr(app, "call_ai_model"):
                try:
                    prompt = (
                        "你是A股大盘交易员。基于以下真实数据，用中文给出简洁的：\n"
                        "1) 盘面判断（指数与6060广度）\n2) 板块分析（强弱方向）\n"
                        "3) 宽广度分析（站上MA60比例、上下穿）\n4) 持仓建议（仓位与应对）\n"
                        "要求：直接、可执行，不要免责声明。\n\n" + rule)
                    ai = app.call_ai_model(
                        prompt,
                        system_prompt="你是严谨的A股量化交易助手，只依据给定数据回答。",
                        max_tokens=1200)
                    if ai and str(ai).strip():
                        ai_text = str(ai).strip() + "\n\n———— 规则结论 ————\n" + rule
                except Exception:
                    traceback.print_exc()

            def done():
                jt_state["last"] = (snap, pools, macro, val)
                sel = [n for n in _JT_NAMES if jt_sel[n].get()]
                _jt_draw(snap, pools, macro, val, ai_text, selected=sel)
                jt_state["busy"] = False
                jt_status.set(f"✅ 更新完成 · {time.strftime('%H:%M:%S')}")
            jt_state["q"].put(done)

        threading.Thread(target=worker, daemon=True).start()

    tk.Button(jt_top, text="🔄 刷新综判", font=("", 10, "bold"),
              bg="#00695C", fg="white", relief=tk.FLAT, padx=10,
              command=_jt_load).pack(side=tk.RIGHT, padx=8, pady=5)

    def _jt_on_tab(_e=None):
        try:
            idx = right_nb.index(right_nb.select())
            if idx == 1 and not jt_state["loaded"]:
                _jt_load()
            elif idx == 2:
                margin_tab.on_show()
        except Exception:
            pass
    right_nb.bind("<<NotebookTabChanged>>", _jt_on_tab)

    def _jt_pump():
        try:
            while True:
                fn = jt_state["q"].get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            dlg.after(120, _jt_pump)
        except Exception:
            pass
    dlg.after(120, _jt_pump)

    # ═══════════════════════════════════════════════════════════
    # 数据 / UI 逻辑
    # ═══════════════════════════════════════════════════════════
    def _render_list():
        tree.delete(*tree.get_children())
        for it in state["items"]:
            tree.insert("", "end", iid=it["code"],
                        values=(it["code"], it["name"], "—", "—", "—", "—",
                                "—"))

    def _find_item(code):
        for it in state["items"]:
            if it["code"] == code:
                return it
        return None

    def _edit_item(mode):
        if mode == "edit":
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("ENE", "请先选中一只股票", parent=dlg)
                return
            cur = _find_item(sel[0])
        else:
            cur = None

        w = tk.Toplevel(dlg)
        w.title("添加 ENE 观察股" if cur is None else "编辑 ENE 观察股")
        w.geometry("420x220")
        w.configure(bg=_PANEL)
        w.transient(dlg.winfo_toplevel())
        tk.Label(w, text="股票代码（6位；只填名称也能自动查）", bg=_PANEL,
                 fg=_FG, font=("", 11)).pack(anchor="w", padx=16, pady=(16, 2))
        code_var = tk.StringVar(value=cur["code"] if cur else "")
        tk.Entry(w, textvariable=code_var, font=("", 12),
                 bg="#0d1117", fg=_FG, insertbackground=_FG).pack(
            fill=tk.X, padx=16)
        tk.Label(w, text="名称（留空自动查询）", bg=_PANEL, fg=_FG,
                 font=("", 11)).pack(anchor="w", padx=16, pady=(10, 2))
        name_var2 = tk.StringVar(value=cur["name"] if cur else "")
        tk.Entry(w, textvariable=name_var2, font=("", 12),
                 bg="#0d1117", fg=_FG, insertbackground=_FG).pack(
            fill=tk.X, padx=16)

        def _save():
            c = str(code_var.get()).strip()
            n = str(name_var2.get()).strip()
            # 只填名称（或代码不合法）时，按名称反查 6 位代码
            if (len(c) != 6 or not c.isdigit()) and n:
                got = lookup_code(n)
                if got:
                    c = got
                    code_var.set(c)
            if len(c) != 6 or not c.isdigit():
                messagebox.showwarning(
                    "ENE", "请输入 6 位数字代码，或填写股票名称自动查询",
                    parent=w)
                return
            if not n:
                n = lookup_name(c)
            if cur is None:
                if _find_item(c):
                    messagebox.showwarning("ENE", "该代码已在观察池中", parent=w)
                    return
                state["items"].append({"code": c, "name": n})
            else:
                if c != cur["code"] and _find_item(c):
                    messagebox.showwarning("ENE", "该代码已在观察池中", parent=w)
                    return
                cur["code"], cur["name"] = c, n
            save_watchlist(state["items"])
            w.destroy()
            _render_list()
            _select_code(c)

        tk.Button(w, text="保存", font=("", 11, "bold"), bg="#2E7D32",
                  fg="white", relief=tk.FLAT, padx=16, command=_save).pack(
            side=tk.RIGHT, padx=16, pady=14)
        tk.Button(w, text="取消", font=("", 11), bg="#455A64", fg="white",
                  relief=tk.FLAT, padx=14, command=w.destroy).pack(
            side=tk.RIGHT, padx=4, pady=14)

    def _delete_item():
        sel = tree.selection()
        if not sel:
            return
        it = _find_item(sel[0])
        if not it:
            return
        if not messagebox.askyesno("ENE", f"从观察池删除 {it['name']}({it['code']})？",
                                   parent=dlg):
            return
        state["items"] = [x for x in state["items"] if x["code"] != it["code"]]
        save_watchlist(state["items"])
        _render_list()
        if state["sel"] == it["code"]:
            state["sel"] = None
            state["df"] = None

    def _apply_spot(spot):
        for it in state["items"]:
            s = spot.get(it["code"])
            if not s:
                continue
            pct = s.get("pct") or 0.0
            old = (tree.item(it["code"], "values")
                   if tree.exists(it["code"]) else [])
            old = list(old) + ["—"] * (7 - len(old))
            tree.item(it["code"], values=(
                it["code"], it["name"], f"{s.get('price', 0):.2f}",
                f"{pct:+.2f}%", old[4], old[5], old[6],
            ), tags=("up",) if pct > 0 else (("dn",) if pct < 0 else ()))
        status_var.set("✅ 行情已更新")

    def _update_signal(code, snap):
        if not tree.exists(code):
            return
        vals = list(tree.item(code, "values"))
        if len(vals) < 7:
            vals += ["—"] * (7 - len(vals))
        ok = snap.get("ok")
        vals[4] = snap.get("signal", "—") if ok else "—"
        vals[5] = _dir_text(snap.get("trend")) if ok else "—"
        vals[6] = f"{snap.get('score', 0):.0f}" if ok else "—"
        tags = tree.item(code, "tags")
        tree.item(code, values=vals, tags=tags)

    def _load_df(code, then, kind="stock"):
        key = f"{kind}:{code}"
        if key in state["cache"]:
            then(state["cache"][key])
            return
        status_var.set(f"⏳ 加载 {code} 日K...")

        def worker():
            df = None
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                df = fetch_kline(code, kind, days=260)
            except Exception:
                traceback.print_exc()
            if df is not None and len(df):
                state["cache"][key] = df
            post(lambda: then(df))

        threading.Thread(target=worker, daemon=True).start()

    def _ensure_fig():
        if state["canvas"] is not None:
            return
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig = Figure(figsize=(10, 7.4), dpi=100)
        canvas = FigureCanvasTkAgg(fig, master=chart_host)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        state["fig"], state["canvas"] = fig, canvas

    def _ensure_pool(label, spec):
        if state["pool_data"].get(label) or label in state["pool_busy"]:
            return
        state["pool_busy"].add(label)
        status_var.set(f"⏳ 加载{label} 6060 数据…")

        def worker():
            rows = []
            try:
                try:
                    from ui.tab_6060 import get_pool_daily, get_macro_series
                except Exception:
                    from src.ui.tab_6060 import get_pool_daily, get_macro_series
                if spec.startswith("MACRO:"):
                    rows = get_macro_series(spec[6:]) or []
                else:
                    rows = get_pool_daily(spec) or []
            except Exception:
                traceback.print_exc()

            def done():
                state["pool_busy"].discard(label)
                if rows:
                    state["pool_data"][label] = rows
                    status_var.set(f"✅ {label} 6060 已加载（{len(rows)} 个交易日）")
                    _redraw()
                else:
                    status_var.set(f"❌ {label}数据加载失败，稍后重试")
            post(done)

        threading.Thread(target=worker, daemon=True).start()

    def _redraw():
        if state["df"] is None or state["fig"] is None:
            return
        for label, spec in state["extras"]:
            _ensure_pool(label, spec)
        it = _find_item(state["sel"] or "")
        if it:
            nm = f"{it['name']}({it['code']})"
        elif state.get("sel"):
            nm = f"{state.get('sel_name') or ''}({state['sel']})"
        else:
            nm = ""
        tags = "+".join(state["indicators"])
        draw_ene_chart(state["fig"], state["df"], state["indicators"],
                       f"{nm} · 日K · ENE(25,6,6) · {tags}",
                       pool_data=state.get("pool_data"))
        state["canvas"].draw()
        # 双击附图 → 放大弹窗
        try:
            if state.get("popup_cid"):
                state["canvas"].mpl_disconnect(state["popup_cid"])
        except Exception:
            pass
        try:
            try:
                from ui.subplot_popup import enable_subplot_popup
            except Exception:
                from src.ui.subplot_popup import enable_subplot_popup
            _df = state["df"]
            _dates = ([str(v)[:10] for v in _df["date"].values]
                      if "date" in _df.columns else None)
            state["popup_cid"] = enable_subplot_popup(
                state["canvas"], state["fig"],
                main_axes=lambda ax: bool(state["fig"].axes)
                and ax is state["fig"].axes[0],
                dates=_dates, title=f"{nm} 附图")
        except Exception:
            state["popup_cid"] = None

    def _show_chart(code, name=None, kind="stock"):
        it = _find_item(code)
        if not it and not name:
            return
        state["sel"] = code
        state["sel_name"] = name or (it.get("name") if it else "")
        name_var.set(f"{state['sel_name']}（{code}）")
        try:
            if kind == "stock":
                margin_tab.set_stock(code, state["sel_name"])
        except Exception:
            traceback.print_exc()

        def then(df):
            if state["sel"] != code:
                return
            if df is None or len(df) < _ENE_N + 5:
                status_var.set(f"❌ {code} 日K数据不足/获取失败")
                return
            state["df"] = df
            _ensure_fig()
            snap = ene_snapshot(df)
            if snap.get("ok"):
                last = float(df["close"].iloc[-1])
                prev = float(df["close"].iloc[-2]) if len(df) > 1 else last
                pct = (last / prev - 1) * 100 if prev else 0.0
                price_var.set(f"{last:.2f} ({pct:+.2f}%)")
                ene_var.set(f"上轨 {snap['upper']:.2f} | ENE {snap['mid']:.2f} | "
                            f"下轨 {snap['lower']:.2f}")
                pos_var.set(f"轨道位置 {snap['pos']:.0f}% · 触轨{snap['touches']}次 · "
                            f"成功率{snap['success_rate']:.0f}% · 评分{snap['score']:.0f}")
                color = _GREEN if snap["sig_tag"] == "buy" else (
                    _RED if snap["sig_tag"] == "sell" else _GOLD)
                sig_var.set(f"信号：{snap['signal']}")
                try:
                    sig_var_label.config(fg=color)
                except Exception:
                    pass
            _redraw()

        _load_df(code, then, kind)

    sig_var_label = None
    for w in info.winfo_children():
        if isinstance(w, tk.Label) and str(w.cget("textvariable")) == str(sig_var):
            sig_var_label = w

    def _on_select(_e=None):
        sel = tree.selection()
        if not sel:
            return
        _show_chart(sel[0])

    tree.bind("<<TreeviewSelect>>", _on_select)

    # ── 左侧来源 Tab：数据填充（后台线程 + 主线程 post）──
    def _fill_src(title, rows):
        tv, _ = src_trees[title]

        def apply():
            try:
                tv.delete(*tv.get_children())
                for r in rows:
                    tv.insert("", "end", values=r)
            except Exception:
                pass
        post(apply)

    def _c6(s):
        import re
        m = re.search(r"(\d{6})", str(s))
        return m.group(1) if m else ""

    def _rows_from(raw, label):
        out, seen = [], set()
        for it in raw or []:
            if isinstance(it, dict):
                code, name = it.get("code", ""), it.get("name", "")
            elif isinstance(it, (list, tuple)) and len(it) >= 2:
                code, name = it[0], it[1]
            else:
                continue
            c = _c6(code)
            if not c or c in seen:
                continue
            seen.add(c)
            out.append((c, str(name or c), label))
        return out

    _CLASSIC = [
        ("600519", "贵州茅台", "白酒"), ("000858", "五粮液", "白酒"),
        ("300750", "宁德时代", "新能源"), ("002594", "比亚迪", "新能源"),
        ("601318", "中国平安", "保险"), ("600036", "招商银行", "银行"),
        ("000333", "美的集团", "家电"), ("601888", "中国中免", "消费"),
        ("600900", "长江电力", "公用事业"), ("300059", "东方财富", "券商"),
        ("002415", "海康威视", "安防"), ("601012", "隆基绿能", "光伏"),
        ("600276", "恒瑞医药", "医药"), ("000651", "格力电器", "家电"),
        ("600030", "中信证券", "券商"), ("601899", "紫金矿业", "有色金属"),
        ("002230", "科大讯飞", "AI"), ("300760", "迈瑞医疗", "医疗器械"),
    ]
    _HOT_FALLBACK = [
        ("688256", "寒武纪", "半导体"), ("300308", "中际旭创", "CPO"),
        ("688981", "中芯国际", "半导体"), ("002371", "北方华创", "半导体"),
        ("300502", "新易盛", "CPO"), ("300394", "天孚通信", "CPO"),
        ("002050", "三花智控", "机器人"), ("601689", "拓普集团", "机器人"),
        ("601899", "紫金矿业", "有色"), ("600030", "中信证券", "券商"),
    ]

    # ── 📈 指数页：主流指数（kind=index）+ 全部主流 ETF（kind=etf，
    #    与「个股类比」分时类比图的 ETF 名单共用同一份 58 只）──
    _INDEX_ROWS = [
        ("000001", "上证指数", "指数"), ("399001", "深证成指", "指数"),
        ("399006", "创业板指", "指数"), ("000688", "科创50", "指数"),
        ("000300", "沪深300", "指数"), ("000016", "上证50", "指数"),
        ("000905", "中证500", "指数"), ("000852", "中证1000", "指数"),
        ("899050", "北证50", "指数"),
    ]
    try:
        try:
            from ui.tab_stock_analog import _SECTOR_ETFS as _ETFS
        except Exception:
            from src.ui.tab_stock_analog import _SECTOR_ETFS as _ETFS
        _INDEX_ROWS += [(c, n, "ETF") for c, n in _ETFS]
    except Exception:
        traceback.print_exc()

    # ── 💰 基金页：主流 ETF + 国家大基金/机构/牛散/政策持仓股票 ──
    def _fund_rows():
        rows, seen = [], set()

        def _add(c, n, tag):
            key = (str(c), tag)
            if key in seen:
                return
            seen.add(key)
            rows.append((str(c), str(n), tag))

        for c, n, _t in _INDEX_ROWS:
            if _t == "ETF":
                _add(c, n, "主流ETF")
        try:
            try:
                from ui.tab_bigfund import GROUPS
            except Exception:
                from src.ui.tab_bigfund import GROUPS
            for g in GROUPS:
                if g.get("cat") in ("大基金", "机构", "牛散", "政策"):
                    for n, c in g.get("stocks", []):
                        _add(c, n, g["name"])
        except Exception:
            traceback.print_exc()
        return rows

    def _load_sources_bg():
        import re as _re
        import datetime as _dt
        app_obj = app
        # 经典票
        _fill_src("⭐ 经典票", [(c, n, s) for c, n, s in _CLASSIC])
        # 📈 指数 / 💰 基金
        _fill_src("📈 指数", _INDEX_ROWS)
        try:
            _fill_src("💰 基金", _fund_rows())
        except Exception:
            traceback.print_exc()
        # 机会K
        try:
            try:
                from ui.tab_jianlou import _load_watchlist
            except Exception:
                from src.ui.tab_jianlou import _load_watchlist
            jl = _load_watchlist() or []
            rows = []
            for it in jl:
                c = _c6(it[0] if isinstance(it, (list, tuple)) else it)
                tag = str(it[2]) if isinstance(it, (list, tuple)) and len(it) > 2 else ""
                if c:
                    rows.append((c, c, tag or "机会K"))
            _fill_src("🎯 机会K", rows)
        except Exception:
            traceback.print_exc()
        # 主流板块
        try:
            pool = []
            if app_obj is not None and hasattr(app_obj, "_get_stock_pool"):
                pool = app_obj._get_stock_pool("热门板块", dlg) or []
            rows = _rows_from(pool, "主流板块") or \
                [(c, n, s) for c, n, s in _HOT_FALLBACK]
            _fill_src("📊 主流板块", rows)
        except Exception:
            _fill_src("📊 主流板块", [(c, n, s) for c, n, s in _HOT_FALLBACK])
        # 淘股吧 / 韭研公社（self 属性 → 当日缓存 → 兜底）
        for key, label in (("taoguba", "淘股吧"), ("jiuyan", "韭研公社")):
            data = getattr(app_obj, f"_{key}_stamp_data", None) or []
            if not data:
                try:
                    cache = os.path.normpath(os.path.join(
                        os.path.dirname(os.path.abspath(__file__)),
                        "..", "..", "data",
                        f"stamp_cache_{key}_{_dt.datetime.now():%Y%m%d}.json"))
                    if os.path.exists(cache):
                        with open(cache, "r", encoding="utf-8") as f:
                            data = json.load(f)
                except Exception:
                    pass
            rows = []
            for it in data or []:
                if not isinstance(it, dict):
                    continue
                c = _c6(it.get("code", ""))
                if c:
                    rows.append((c, str(it.get("name") or c),
                                 str(it.get("source") or label)))
            if not rows:
                rows = [(c, n, label) for c, n, _ in _HOT_FALLBACK[:8]]
            _fill_src("📯 淘股吧" if key == "taoguba" else "🧭 韭研公社", rows)
        # 持仓自选
        try:
            rows = []
            if app_obj is not None and hasattr(app_obj, "_get_stock_pool"):
                rows += _rows_from(app_obj._get_stock_pool("持仓股", dlg), "持仓")
                rows += _rows_from(app_obj._get_stock_pool("自选股", dlg), "自选")
            if not rows:
                hs = getattr(app_obj, "holding_stocks", None) or []
                rows = _rows_from(hs, "持仓")
            _fill_src("👤 持仓自选", rows)
        except Exception:
            traceback.print_exc()
        # 涨停热门（网络较慢，最后加载）
        try:
            if app_obj is not None and hasattr(app_obj, "_get_stock_pool"):
                zt = _rows_from(app_obj._get_stock_pool("涨停池", dlg), "涨停")
                _fill_src("🔥 涨停热门", zt)
        except Exception:
            traceback.print_exc()

    threading.Thread(target=_load_sources_bg, daemon=True).start()

    def _select_code(code):
        if tree.exists(code):
            tree.selection_set(code)
            tree.see(code)

    def _refresh_all():
        if state["loading"]:
            return
        state["loading"] = True
        status_var.set("⏳ 拉取行情...")

        def worker():
            try:
                try:
                    from ui.tab_wide_base import fetch_stock_spot
                except Exception:
                    from src.ui.tab_wide_base import fetch_stock_spot
                spot = fetch_stock_spot() or {}
            except Exception:
                traceback.print_exc()
                spot = {}
            post(lambda: _apply_spot(spot))
            post(lambda: status_var.set(f"⏳ 计算 {len(state['items'])} 只 ENE 信号..."))
            for it in state["items"]:
                try:
                    try:
                        from ui.tab_index_pattern import fetch_kline
                    except Exception:
                        from src.ui.tab_index_pattern import fetch_kline
                    df = state["cache"].get(it["code"])
                    if df is None:
                        df = fetch_kline(it["code"], "stock", days=260)
                        if df is not None and len(df):
                            state["cache"][it["code"]] = df
                    snap = ene_snapshot(df)
                    post(lambda c=it["code"], s=snap: _update_signal(c, s))
                except Exception:
                    traceback.print_exc()
            post(lambda: _finish_refresh())

        threading.Thread(target=worker, daemon=True).start()

    def _finish_refresh():
        state["loading"] = False
        status_var.set("✅ ENE 信号计算完成")
        if state["sel"]:
            _show_chart(state["sel"])

    # ── ❓ 说明弹窗 ──
    def _open_help():
        w = tk.Toplevel(dlg)
        w.title("❓ ENE 观察与买卖点说明")
        w.geometry("1280x780")
        w.configure(bg="#1e1e2e")
        w.transient(dlg.winfo_toplevel())

        hd = tk.Frame(w, bg="#1e1e2e")
        hd.pack(fill=tk.X, padx=10, pady=8)
        tk.Label(hd, text="❓ 什么样的股票适合用 ENE 观察买卖点",
                 font=("", 16, "bold"), bg="#1e1e2e", fg=_GOLD).pack(side=tk.LEFT)

        font_size = [15]
        texts = []
        boxes = []
        box_titles = []

        def _set_fs(d):
            font_size[0] = max(11, min(24, font_size[0] + d))
            for t in texts:
                t.configure(font=("", font_size[0]))

        tk.Button(hd, text="关闭", font=("", 10, "bold"), bg="#455A64",
                  fg="white", relief=tk.FLAT, padx=12, command=w.destroy).pack(
            side=tk.RIGHT, padx=6)
        tk.Button(hd, text="A+", font=("", 10, "bold"), bg="#37474F", fg="white",
                  relief=tk.FLAT, padx=8,
                  command=lambda: _set_fs(1)).pack(side=tk.RIGHT, padx=3)
        tk.Button(hd, text="A-", font=("", 10, "bold"), bg="#37474F", fg="white",
                  relief=tk.FLAT, padx=8,
                  command=lambda: _set_fs(-1)).pack(side=tk.RIGHT, padx=3)

        bg_holder = [("#1e1e2e", "#e6edf3")]

        def _set_bg(bg, fg):
            w.configure(bg=bg)
            hd.configure(bg=bg)
            for child in hd.winfo_children():
                if isinstance(child, tk.Label):
                    child.configure(bg=bg, fg=_GOLD)
            for t in texts:
                t.configure(bg=bg, fg=fg)
            for b in boxes:
                b.configure(bg=bg)
            for tl in box_titles:
                tl.configure(bg=bg)

        tk.Button(hd, text="浅色", font=("", 9), bg="#E0E0E0", fg="#111",
                  relief=tk.FLAT, padx=8,
                  command=lambda: _set_bg("#F5F5F5", "#111")).pack(side=tk.RIGHT, padx=3)
        tk.Button(hd, text="深色", font=("", 9), bg="#263238", fg="white",
                  relief=tk.FLAT, padx=8,
                  command=lambda: _set_bg("#1e1e2e", "#e6edf3")).pack(side=tk.RIGHT, padx=3)
        tk.Label(hd, text="字体 / 背景:", font=("", 9), bg="#1e1e2e",
                 fg=_DIM).pack(side=tk.RIGHT, padx=6)

        body = tk.Frame(w, bg="#1e1e2e")
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        for i in range(3):
            body.grid_columnconfigure(i, weight=1, uniform="c")

        col1 = (
            "① ENE 是什么\n\n"
            "ENE(25,6,6)：\n"
            "· 中轨 = 25 日收盘均线\n"
            "· 上轨 = 中轨 × 1.06\n"
            "· 下轨 = 中轨 × 0.94\n\n"
            "轨道代表短期市场成本区间：\n"
            "· 触下轨 → 短期超卖，容易反弹\n"
            "· 触上轨 → 短期超买，容易回落\n"
            "· 中轨方向 → 趋势多空\n\n"
            "注意：ENE 是“位置 + 趋势”工具，\n"
            "不是单独的买卖信号，必须结合\n"
            "成交量、板块与大盘环境。"
        )
        col2 = (
            "② 适合观察的股票\n\n"
            "优先选择：\n"
            "· 日成交额 > 3 亿，流动性好\n"
            "· 中大盘、行业龙头或主线核心\n"
            "· 波动适中、趋势清晰\n"
            "· 近 60 日触轨 ≥ 8 次，反复在\n"
            "  上下轨之间往返\n\n"
            "不适合：\n"
            "· 连续一字板 / 单边阴跌无反弹\n"
            "· ST、退市风险、成交 < 5000 万\n"
            "· 长期横盘、波动极低的票\n\n"
            "举例（仅作形态示例）：\n"
            "宁德时代、中际旭创、东方财富、\n"
            "赛力斯、科大讯飞、中芯国际。\n"
            "贵州茅台属于慢趋势型，触轨少，\n"
            "更适合看中轨而非频繁做轨道。"
        )
        col3 = (
            "③ 买卖点判断（主流量化）\n\n"
            "买点：\n"
            "· 下轨附近，收盘不破下轨\n"
            "· 缩量止跌，次日放量阳线确认\n"
            "· 中轨向上（趋势未坏）\n"
            "· 止损：收盘跌破下轨 3%\n\n"
            "卖点：\n"
            "· 上轨附近冲高回落，量能背离\n"
            "· 中轨走平或拐头向下\n"
            "· 强势放量突破上轨 → 不急着卖，\n"
            "  可改为持有，回踩中轨再评估\n\n"
            "仓位：首次 1/3，确认后加 1/3，\n"
            "单票不超过 20%。\n\n"
            "风险：单边趋势中 ENE 会钝化，\n"
            "务必结合 MACD/KDJ 与板块强弱。\n"
            "本工具仅作观察辅助，不构成投资建议。"
        )
        for i, (title, content) in enumerate((
                ("ENE 原理", col1), ("适合的股票", col2), ("买卖规则", col3))):
            box = tk.Frame(body, bg="#252537", bd=1, relief="solid")
            box.grid(row=0, column=i, sticky="nsew", padx=6, pady=4)
            boxes.append(box)
            _tl = tk.Label(box, text=title, font=("", 14, "bold"),
                           bg="#252537", fg=_GOLD)
            _tl.pack(anchor="w", padx=10, pady=(8, 2))
            box_titles.append(_tl)
            t = scrolledtext.ScrolledText(
                box, wrap="word", bg="#1e1e2e", fg="#e6edf3",
                font=("", font_size[0]), relief="flat", padx=8, pady=6)
            t.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
            t.insert("1.0", content)
            t.config(state=tk.DISABLED)
            texts.append(t)

    # ── 🔍 优质 ENE 推荐 ──
    def _open_recommend():
        w = tk.Toplevel(dlg)
        w.title("🔍 优质 ENE 标的推荐 — 全市场量化扫描")
        w.geometry("1080x720")
        w.configure(bg=_BG)
        w.transient(dlg.winfo_toplevel())
        rq: queue.Queue = queue.Queue()
        rpost = rq.put

        hd = tk.Frame(w, bg="#0f1620", height=44)
        hd.pack(fill=tk.X)
        hd.pack_propagate(False)
        tk.Label(hd, text="🔍 优质 ENE 标的推荐", font=("", 14, "bold"),
                 bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=12, pady=7)
        rstatus = tk.StringVar(value="点击「开始扫描」")
        tk.Label(hd, textvariable=rstatus, font=("", 9),
                 bg="#0f1620", fg=_DIM).pack(side=tk.RIGHT, padx=10)

        rcols = [("code", "代码"), ("name", "名称"), ("price", "现价"),
                 ("pct", "涨跌幅"), ("score", "评分"), ("touch", "触轨"),
                 ("succ", "成功率"), ("signal", "ENE信号")]
        rtree = ttk.Treeview(w, columns=[c for c, _ in rcols],
                             show="headings", style="ENE.Treeview", height=20)
        for (c, t), wd in zip(rcols, [66, 110, 72, 74, 56, 56, 64, 110]):
            rtree.heading(c, text=t)
            rtree.column(c, width=wd, anchor="center")
        rtree.column("name", anchor="w")
        rtree.pack(fill=tk.BOTH, expand=True, padx=10, pady=(6, 4))

        bar = tk.Frame(w, bg=_BG)
        bar.pack(fill=tk.X, padx=10, pady=(0, 10))
        scan_btn = tk.Button(bar, text="▶ 开始扫描", font=("", 11, "bold"),
                             bg="#2E7D32", fg="white", relief=tk.FLAT, padx=14)

        def _add_selected():
            sel = rtree.selection()
            if not sel:
                return
            added = 0
            for iid in sel:
                vals = rtree.item(iid, "values")
                if len(vals) < 2:
                    continue
                c, n = str(vals[0]), str(vals[1])
                if _find_item(c):
                    continue
                state["items"].append({"code": c, "name": n})
                added += 1
            if added:
                save_watchlist(state["items"])
                _render_list()
                rstatus.set(f"✅ 已加入 {added} 只到观察池")
            else:
                rstatus.set("所选已在观察池中")

        tk.Button(bar, text="➕ 加入观察池", font=("", 10, "bold"),
                  bg="#1565C0", fg="white", relief=tk.FLAT, padx=12,
                  command=_add_selected).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="关闭", font=("", 10), bg="#455A64",
                  fg="white", relief=tk.FLAT, padx=12,
                  command=w.destroy).pack(side=tk.RIGHT, padx=4)

        def _fill(results):
            rtree.delete(*rtree.get_children())
            for i, r in enumerate(results):
                rtree.insert("", "end", iid=f"r{i}", values=(
                    r["code"], r["name"], f"{r['price']:.2f}",
                    f"{r['pct']:+.2f}%", f"{r['score']:.0f}",
                    r["touches"], f"{r['success_rate']:.0f}%", r["signal"]))
            rstatus.set(f"✅ 完成：{len(results)} 只（评分≥45）")
            scan_btn.config(state="normal")

        def _scan():
            scan_btn.config(state="disabled")
            rtree.delete(*rtree.get_children())
            rstatus.set("⏳ 获取全市场行情...")

            def worker():
                try:
                    try:
                        from ui.tab_wide_base import fetch_stock_spot
                    except Exception:
                        from src.ui.tab_wide_base import fetch_stock_spot
                    spot = fetch_stock_spot(force=True) or {}
                except Exception:
                    spot = {}
                cands = []
                for c, s in spot.items():
                    nm = str(s.get("name", ""))
                    if ("ST" in nm) or ("退" in nm):
                        continue
                    if not c.startswith(("00", "30", "60", "68")):
                        continue
                    if (s.get("price") or 0) < 2 or (s.get("amount") or 0) < 1e8:
                        continue
                    cands.append((c, s))
                cands.sort(key=lambda x: x[1].get("amount", 0), reverse=True)
                cands = cands[:40]
                rpost(lambda: rstatus.set(f"⏳ 批量计算 0/{len(cands)}..."))
                results = []
                lock = threading.Lock()
                done = [0]

                def one(code, s):
                    try:
                        try:
                            from ui.tab_index_pattern import fetch_kline
                        except Exception:
                            from src.ui.tab_index_pattern import fetch_kline
                        df = fetch_kline(code, "stock", days=200)
                    except Exception:
                        df = None
                    snap = ene_snapshot(df)
                    if snap.get("ok") and snap["score"] >= 45:
                        with lock:
                            results.append({
                                "code": code, "name": s.get("name", code),
                                "price": s.get("price", 0),
                                "pct": s.get("pct", 0),
                                "score": snap["score"],
                                "touches": snap["touches"],
                                "success_rate": snap["success_rate"],
                                "signal": snap["signal"],
                            })
                    with lock:
                        done[0] += 1
                        if done[0] % 3 == 0 or done[0] == len(cands):
                            n = done[0]
                            rpost(lambda: rstatus.set(
                                f"⏳ 批量计算 {n}/{len(cands)}..."))

                # 串行拉取：akshare 内含 JS 引擎，多线程并发易触发原生崩溃
                for _c, _s in cands:
                    one(_c, _s)
                results.sort(key=lambda r: r["score"], reverse=True)
                rpost(lambda: _fill(results[:25]))

            threading.Thread(target=worker, daemon=True).start()

        scan_btn.config(command=_scan)
        scan_btn.pack(side=tk.LEFT, padx=4)

        def _rpump():
            try:
                while True:
                    fn = rq.get_nowait()
                    fn()
            except queue.Empty:
                pass
            if w.winfo_exists():
                w.after(150, _rpump)

        w.after(150, _rpump)

    # ── 主线程轮询 ──
    def _pump():
        try:
            while True:
                fn = q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        if dlg.winfo_exists():
            try:
                dlg.after(120, _pump)
            except Exception:
                traceback.print_exc()
        else:
            print("[pump] dlg 不存在，停止", flush=True)

    dlg.after(120, _pump)

    # ── 初始化 ──
    _render_list()
    target = None
    if default_code:
        c = str(default_code).strip()
        if len(c) == 6 and c.isdigit():
            if not _find_item(c):
                state["items"].append({"code": c,
                                       "name": str(default_name or lookup_name(c))})
                save_watchlist(state["items"])
                _render_list()
            target = c
    if target is None and state["items"]:
        target = state["items"][0]["code"]
    if target:
        _select_code(target)
        _show_chart(target)
    _refresh_all()
    return dlg


__all__ = ["show_ene_dialog", "calc_ene", "ene_snapshot"]