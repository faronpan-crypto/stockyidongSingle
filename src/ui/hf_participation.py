# -*- coding: utf-8 -*-
"""⚡ 高频参与度 — 大数据建模衡量高频资金在个股中的参与活跃程度

口径（与海报一致）：
    低参与度  0-15   高频资金参与少，观望为主，等待信号
    中参与度 15-30   资金开始活跃，关注异动，跟踪观察
    高参与度 30-80   资金明显介入，趋势增强，可积极关注
    超高参与 80+     资金深度参与，波动加大，注意风险控制

数据：新浪 5 分钟 K 线（近 5 日，240 根）+ 日线 120 根（量能/振幅基准），免 token。
评分 = 5 个真实分项加权（各归一 0~100）：
    日线量能加速 35%  vd  = 今日量 / 近 20 日均量
    日内脉冲活跃 25%  ai  = 最近 8 根均额 / 全窗均额
    大单密集度   20%  big = 5 分钟成交额 > 2.5 倍均额的根数占比
    振幅放大     12%  r   = 今日振幅 / 近 20 日平均振幅
    多空分歧强度  8%  div = Σ(涨跌方向 × 成交额) / Σ成交额 × 100

入口：妖股 / 主线弹窗顶部「⚡ 高频参与度」。
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import tkinter as tk
from tkinter import messagebox, ttk

_BG = "#FFFFFF"
_BAR = "#F3E5F5"
_FG = "#263238"
_ACC = "#C62828"

_CACHE: dict = {}
_LOCK = threading.Lock()
_TTL = 180
_POOL_FONT = [20]      # 股票池列表字号（可点 A−/A＋ 调节，默认放大到原来 2 倍）


# ══════════════════ 数据 ══════════════════
def _sym(code: str) -> str:
    c = str(code).zfill(6)
    if c[0] in ("5", "6", "9") or c[:3] == "688":
        return "sh" + c                     # 沪市股票 / ETF / 基金
    if c[:2] in ("15", "16", "18"):
        return "sz" + c                     # 深市 ETF / 基金
    if c[0] in ("4", "8") or c[:3] == "920":
        return "bj" + c
    return "sz" + c


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _ma(vals, n):
    """简单移动平均：前 n-1 个为 nan，方便 matplotlib 留空。"""
    out = [float("nan")] * len(vals)
    if n <= 0 or len(vals) < n:
        return out
    s = sum(vals[:n])
    out[n - 1] = s / n
    for i in range(n, len(vals)):
        s += vals[i] - vals[i - n]
        out[i] = s / n
    return out


def _cluster_levels(pts, tol=0.006):
    """把相近的分形点聚成价位簇：返回 [(簇均价, 命中次数)]，次数多的在前。"""
    if not pts:
        return []
    pts = sorted(pts)
    groups = [[pts[0]]]
    for p in pts[1:]:
        if p <= groups[-1][-1] * (1 + tol):
            groups[-1].append(p)
        else:
            groups.append([p])
    return sorted(((sum(g) / len(g), len(g)) for g in groups),
                  key=lambda x: -x[1])


def _support_resistance(highs, lows, cur, span=4):
    """分形高低点聚类 → 当前价上方最近的「压力」/ 下方最近的「支撑」。

    用左右各 span 根的分形（swing high/low），1% 内视为同一价位簇；
    找不到时用窗口最高 / 最低兜底，保证总有参考线。
    """
    n = min(len(highs), len(lows))
    hs, ls = [], []
    for i in range(span, n - span):
        if highs[i] >= max(highs[i - span:i + span + 1]):
            hs.append(highs[i])
        if lows[i] <= min(lows[i - span:i + span + 1]):
            ls.append(lows[i])
    res = [lv for lv, _ in _cluster_levels(hs) if lv > cur * 1.002]
    sup = [lv for lv, _ in _cluster_levels(ls) if lv < cur * 0.998]
    resistance = min(res) if res else (max(highs) if highs else cur)
    support = max(sup) if sup else (min(lows) if lows else cur)
    return support, resistance


def _level(part: float):
    """参与度分档：返回 (档位名, 颜色, 建议)"""
    if part < 15:
        return "低参与度", "#2E7D32", "高频资金参与少，观望为主，等待信号"
    if part < 30:
        return "中参与度", "#1565C0", "资金开始活跃，关注异动，跟踪观察"
    if part < 80:
        return "高参与度", "#EF6C00", "资金明显介入，趋势增强，可积极关注"
    return "超高参与度", "#C62828", "资金深度参与，波动加大，注意风险控制"


def analyze(code, name=""):
    """单只个股 / ETF / 指数 → 高频参与度分析结果（全真实行情，失败返回 error）"""
    raw = str(code).strip()
    if raw[:2].lower() in ("sh", "sz", "bj"):
        sym, key = raw.lower(), raw.lower()
    else:
        key = raw.zfill(6)
        sym = _sym(key)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < _TTL:
            return hit[1]
    try:
        from quant.live_sources import fetch_kline
    except ImportError:
        from src.quant.live_sources import fetch_kline

    m5 = fetch_kline(sym, 5, 240)      # 5 分钟，近 5 日
    d1 = fetch_kline(sym, 240, 120)    # 日线
    if len(m5) < 60 or len(d1) < 25:
        return {"code": key, "name": name, "error": "分钟/日线数据不足"}

    amts = [max(r["close"] * r["volume"], 1.0) for r in m5]
    rets = [0.0]
    for i in range(1, len(m5)):
        rets.append((m5[i]["close"] / m5[i - 1]["close"] - 1) * 100)
    mean_amt = sum(amts) / len(amts)

    # ① 日线量能加速
    vols = [r["volume"] for r in d1]
    v20 = sum(vols[-20:]) / 20 if len(vols) >= 20 else (sum(vols) / len(vols))
    vd = vols[-1] / v20 if v20 > 0 else 1.0

    # ③ 振幅放大（今日 vs 近 20 日）
    today = m5[-1]["day"][:10]
    tb = [r for r in m5 if r["day"][:10] == today] or m5[-48:]
    amp_today = (max(r["high"] for r in tb) / max(min(r["low"] for r in tb), 1e-9) - 1) * 100
    amps = [(r["high"] / max(r["low"], 1e-9) - 1) * 100 for r in d1[-20:]]
    amp20 = sum(amps) / len(amps) if amps else amp_today
    r_mult = amp_today / amp20 if amp20 > 0 else 1.0

    # ④ 大单密集度
    big_ratio = sum(1 for a in amts[-48:] if a > 2.5 * mean_amt) / max(len(amts[-48:]), 1)

    # ⑤ 多空差
    div = sum((1 if rets[i] > 0 else (-1 if rets[i] < 0 else 0)) * amts[i]
              for i in range(1, len(amts))) / max(sum(amts[1:]), 1e-9) * 100

    # ⑥ 日内最近活跃（最近 8 根均额 / 全窗均额）
    ai = (sum(amts[-8:]) / 8) / mean_amt if mean_amt > 0 else 1.0

    # 分项归一到 0~100，再加权（权重合计 1.0）
    s_vol = _clamp((vd - 0.5) / 1.5, 0, 1) * 100          # 日线量能加速
    s_intra = _clamp((ai - 0.6) / 1.2, 0, 1) * 100        # 日内脉冲活跃
    s_big = _clamp(big_ratio / 0.20, 0, 1) * 100          # 大单密集度
    s_amp = _clamp((r_mult - 0.5) / 1.2, 0, 1) * 100      # 振幅放大
    s_div = min(abs(div), 60.0) / 60 * 100                # 多空分歧强度
    part = (s_vol * 0.35 + s_intra * 0.25 + s_big * 0.20
            + s_amp * 0.12 + s_div * 0.08)
    part = _clamp(part, 0, 120)

    lv_name, lv_color, advice = _level(part)
    price = m5[-1]["close"]
    prev_close = d1[-2]["close"] if len(d1) >= 2 else price
    # 逐根活跃度：以中位额为基准（22≈常态），极端脉冲封顶 200，避免少数巨量柱压扁整图
    med = sorted(amts)[len(amts) // 2]
    act = [min(200.0, a / max(med, 1.0) * 22) for a in amts]
    eps = 20
    trend_up = (sum(act[-eps:]) / eps) >= (sum(act[-2 * eps:-eps]) / eps)

    out = {
        "code": key, "name": name or key, "price": price,
        "pct": (price / prev_close - 1) * 100 if prev_close else 0.0,
        "part": part, "level": lv_name, "color": lv_color, "advice": advice,
        "div": div, "vd": vd, "ai": ai, "r_mult": r_mult,
        "big_ratio": big_ratio, "trend_up": trend_up,
        "s_vol": s_vol, "s_intra": s_intra, "s_big": s_big, "s_amp": s_amp, "s_div": s_div,
        "times": [r["day"] for r in m5], "closes": [r["close"] for r in m5],
        "opens": [r["open"] for r in m5], "highs": [r["high"] for r in m5],
        "lows": [r["low"] for r in m5], "act": act, "amts": amts,
        "today": today,
    }
    with _LOCK:
        _CACHE[key] = (time.time(), out)
    return out


def _why(r):
    """一句话解释：哪个分项把参与度推上去/压下来"""
    parts = []
    if r["vd"] >= 1.3:
        parts.append(f"日线量能放大 {r['vd']:.2f} 倍")
    elif r["vd"] <= 0.7:
        parts.append(f"日线量能萎缩至 {r['vd']:.2f} 倍")
    if r["big_ratio"] >= 0.15:
        parts.append(f"大单密集 {r['big_ratio'] * 100:.0f}%")
    if r["r_mult"] >= 1.3:
        parts.append(f"振幅放大 {r['r_mult']:.2f} 倍")
    if abs(r["div"]) >= 15:
        parts.append(f"多空差 {r['div']:+.0f}（{'买盘主导' if r['div'] > 0 else '卖盘主导'}）")
    if not parts:
        parts.append("量能/振幅与近期持平")
    parts.append("参与度趋势上升" if r["trend_up"] else "参与度趋势回落")
    return "，".join(parts)


# ══════════════════ 弹窗 ══════════════════
_NOTES = [
    ("h1", "⚡ 高频参与度指标介绍"),
    ("p", "通过大数据建模，综合衡量高频资金在个股中的参与活跃程度的量化指标。"),
    ("h2", "🎯 实战应用"),
    ("g", "低参与度 (0-15)：高频资金参与少，观望为主，等待信号"),
    ("b", "中参与度 (15-30)：资金开始活跃，关注异动，跟踪观察"),
    ("o", "高参与度 (30-80)：资金明显介入，趋势增强，可积极关注"),
    ("r", "超高参与度 (80+)：资金深度参与，波动加大，注意风险控制"),
    ("h2", "💡 指标含义"),
    ("p", "数值越高，代表高频资金介入越深，个股潜在波动幅度可能越大。"),
    ("h2", "⚠️ 注意"),
    ("p", "本指标仅为参考工具，需结合股价趋势、基本面、市场情绪等多维度综合判断，控制风险。"),
]


def _draw_chart(container, r):
    """上半 K 线 + MA60/MA120 + 压力/支撑线；下半逐根活跃度柱（红涨绿跌，分档高亮）"""
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib import font_manager

    for fp in ("/System/Library/Fonts/PingFang.ttc",
               "/System/Library/Fonts/STHeiti Medium.ttc",
               "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"):
        if os.path.exists(fp):
            font_manager.fontManager.addfont(fp)
            matplotlib.rcParams["font.sans-serif"] = [
                font_manager.FontProperties(fname=fp).get_name(), "DejaVu Sans"]
            break
    matplotlib.rcParams["axes.unicode_minus"] = False

    k = min(len(r["closes"]), 144)
    i0 = len(r["closes"]) - k
    o = r["opens"][i0:]; c = r["closes"][i0:]; h = r["highs"][i0:]; lo = r["lows"][i0:]
    act = r["act"][i0:]; ts = r["times"][i0:]
    xs = list(range(k))

    # 5 分钟级 MA60 / MA120：用全量分钟数据计算，再按显示窗口截取
    ma60 = _ma(r["closes"], 60)[i0:]
    ma120 = _ma(r["closes"], 120)[i0:]
    sup, res = _support_resistance(h, lo, c[-1]) if k else (None, None)

    def _last_val(arr):
        for v in reversed(arr):
            if v == v:      # 跳过 nan
                return v
        return float("nan")

    fig = Figure(figsize=(9.4, 6.0), dpi=100, facecolor="#101418")
    ax1 = fig.add_subplot(211)
    ax2 = fig.add_subplot(212, sharex=ax1)
    for ax in (ax1, ax2):
        ax.set_facecolor("#101418")
        ax.tick_params(colors="#B0BEC5", labelsize=7)
        for sp in ax.spines.values():
            sp.set_color("#37474F")
        ax.grid(True, color="#263238", alpha=0.55, lw=0.6)

    # ① K 线（红涨绿跌）
    for i, x in enumerate(xs):
        col = "#FF5252" if c[i] >= o[i] else "#26A69A"
        ax1.vlines(x, lo[i], h[i], color=col, lw=0.8)
        ax1.add_patch(matplotlib.patches.Rectangle(
            (x - 0.32, min(o[i], c[i])), 0.64, max(abs(c[i] - o[i]), 1e-6),
            facecolor=col, edgecolor=col, lw=0.5))
    ax1.plot(xs, c, color="#FFD54F", lw=0.9, alpha=0.75)
    # 5 分钟 60 / 120 均线
    ax1.plot(xs, ma60, color="#4FC3F7", lw=1.2, label="MA60")
    ax1.plot(xs, ma120, color="#BA68C8", lw=1.2, label="MA120")
    # 压力 / 支撑：分形高低点聚类后的最近一档
    _last = c[-1] if c else r["price"]
    _lbox = dict(boxstyle="round,pad=0.15", fc="#101418", ec="none", alpha=0.78)
    if res:
        ax1.axhline(res, color="#EF5350", ls="--", lw=1.0, alpha=0.9)
        ax1.text(k - 0.6, res, f"压力 {res:.2f}（{(res / _last - 1) * 100:+.1f}%）",
                 color="#EF9A9A", fontsize=7.5, ha="right", va="bottom",
                 bbox=_lbox)
    if sup:
        ax1.axhline(sup, color="#26A69A", ls="--", lw=1.0, alpha=0.9)
        ax1.text(k - 0.6, sup, f"支撑 {sup:.2f}（{(sup / _last - 1) * 100:+.1f}%）",
                 color="#80CBC4", fontsize=7.5, ha="right", va="top",
                 bbox=_lbox)
    ax1.set_title(f"{r['name']} {r['code']}  5分钟K线 · 高频参与度 {r['part']:.1f}（{r['level']}）"
                  f" · 多空差 {r['div']:+.2f}",
                  color="#ECEFF1", fontsize=10, loc="left")
    ax1.set_ylabel("价格", color="#90A4AE", fontsize=8)
    ax1.tick_params(labelbottom=False)
    ax1.text(0.995, 0.97, f"{r['price']:.2f}", transform=ax1.transAxes,
             ha="right", va="top", color="#4FC3F7", fontsize=9, fontweight="bold")
    _m60, _m120 = _last_val(ma60), _last_val(ma120)
    _l60 = f"MA60(5分) {_m60:.2f}" if _m60 == _m60 else "MA60(5分)"
    _l120 = f"MA120(5分) {_m120:.2f}" if _m120 == _m120 else "MA120(5分)"
    from matplotlib.lines import Line2D
    _handles = [
        Line2D([], [], color="#FFD54F", lw=1, label="收盘"),
        Line2D([], [], color="#4FC3F7", lw=1.2, label=_l60),
        Line2D([], [], color="#BA68C8", lw=1.2, label=_l120),
        Line2D([], [], color="#EF5350", lw=1, ls="--", label="压力"),
        Line2D([], [], color="#26A69A", lw=1, ls="--", label="支撑"),
    ]
    _leg = ax1.legend(handles=_handles, loc="upper left", fontsize=6.5,
                      ncol=5, framealpha=0.22, facecolor="#101418",
                      edgecolor="#37474F", handlelength=1.6,
                      columnspacing=0.9, borderpad=0.3)
    for _t in _leg.get_texts():
        _t.set_color("#CFD8DC")

    # ② 逐根活跃度
    colors = []
    for v in act:
        if v < 15:
            colors.append("#546E7A")
        elif v < 30:
            colors.append("#42A5F5")
        elif v < 80:
            colors.append("#FFEB3B")
        else:
            colors.append("#FF5252")
    ax2.bar(xs, act, color=colors, width=0.72)
    for y, col, txt in ((15, "#42A5F5", "15 中"), (30, "#B0BEC5", "30 高"), (80, "#FF5252", "80 超高")):
        ax2.axhline(y, color=col, ls="--", lw=0.8, alpha=0.7)
        ax2.text(k - 0.5, y, txt, color=col, fontsize=6.5, ha="right", va="bottom")
    ax2.set_ylabel("活跃度", color="#90A4AE", fontsize=8)
    ax2.set_xlabel("时间（5分钟）", color="#90A4AE", fontsize=8)

    # 低/中/高 气泡标注（对应海报）
    if xs:
        imin = min(xs, key=lambda i: act[i])
        imax = max(xs, key=lambda i: act[i])
        imid = next((i for i in xs if 15 <= act[i] < 30), None)
        if act[imin] < 15:
            ax2.annotate("活跃度低", (imin, act[imin]), textcoords="offset points",
                         xytext=(0, 12), ha="center", fontsize=7, color="#66BB6A",
                         bbox=dict(boxstyle="round,pad=0.2", fc="#1B5E20", ec="none", alpha=0.85))
        if imid is not None:
            ax2.annotate("活跃度中", (imid, act[imid]), textcoords="offset points",
                         xytext=(0, 14), ha="center", fontsize=7, color="#42A5F5",
                         bbox=dict(boxstyle="round,pad=0.2", fc="#0D47A1", ec="none", alpha=0.85))
        if act[imax] >= 30:
            ax2.annotate("活跃度高", (imax, act[imax]), textcoords="offset points",
                         xytext=(0, 14), ha="center", fontsize=7, color="#FFD54F",
                         bbox=dict(boxstyle="round,pad=0.2", fc="#B71C1C", ec="none", alpha=0.85))

    step = max(1, k // 9)
    ax2.set_xticks(xs[::step])
    ax2.set_xticklabels([ts[i][5:16] for i in range(0, k, step)], rotation=30,
                        ha="right", fontsize=6.5)
    fig.tight_layout(pad=0.5)

    for w in container.winfo_children():
        w.destroy()
    canvas = FigureCanvasTkAgg(fig, master=container)
    canvas.draw()
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
    return canvas


_ETF_LIST = [
    ("510300", "沪深300ETF"), ("510500", "中证500ETF"), ("510050", "上证50ETF"),
    ("159915", "创业板ETF"), ("512100", "中证1000ETF"), ("512880", "证券ETF"),
    ("515790", "光伏ETF"), ("513050", "中概互联ETF"), ("588000", "科创50ETF"),
    ("159949", "创业板50ETF"), ("512690", "酒ETF"), ("515030", "新能车ETF"),
    ("sh000001", "上证指数"), ("sz399001", "深证成指"), ("sz399006", "创业板指"),
]


def _sina_suggest(name: str):
    """名称/拼音 → (代码, 名称)，走新浪 suggest 接口（真实、免 token）"""
    import ssl
    import urllib.parse
    import urllib.request
    key = urllib.parse.quote((name or "").strip())
    if not key:
        return None, ""
    url = ("https://suggest3.sinajs.cn/suggest/type=11,12,13,14,15&key=" + key)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn"})
    raw = urllib.request.urlopen(req, timeout=5, context=ctx).read()
    txt = raw.decode("gbk", "ignore")
    txt = txt[txt.find('"') + 1: txt.rfind('"')]
    for item in txt.split(";"):
        parts = item.split(",")
        if len(parts) >= 4:
            code = parts[2].strip()
            nm = parts[4].strip() if len(parts) > 4 else parts[0].strip()
            if len(code) == 6 and code.isdigit():
                return code, nm or parts[0].strip()
    return None, ""


def resolve_symbol(text):
    """输入解析 → (6位代码, 名称)：支持 600519 / sh600519 / 贵州茅台 / 名称(代码)"""
    import re
    t = (text or "").strip()
    if not t:
        return None, ""
    m = re.search(r"(\d{6})", t)
    if m:
        code = m.group(1)
        nm = re.split(r"[（(]", t)[0].strip()
        nm = nm.replace(code, "").strip()
        if nm.lower() in ("sh", "sz", "bj", ""):
            nm = code
        return code, nm
    for c, n in _ETF_LIST:
        if t and (t in n or n in t):
            return c, n
    try:
        import sqlite3
        try:
            from data.db import DB_PATH
        except ImportError:
            from src.data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT stock_code, stock_name FROM stock_data "
            "WHERE stock_name LIKE ? ORDER BY date DESC LIMIT 1",
            (f"%{t}%",)).fetchone()
        conn.close()
        if row:
            return str(row[0]).zfill(6), row[1]
    except Exception:
        pass
    try:                                   # ④ 新浪 suggest（名称/拼音 → 代码）
        with _LOCK:
            hit = _CACHE.get(("sug", t))
        if hit:
            return hit
        code, nm = _sina_suggest(t)
        if code:
            with _LOCK:
                _CACHE[("sug", t)] = (code, nm)
            return code, nm
    except Exception:
        pass
    return None, ""


_HIST_FILE = os.path.join(os.path.expanduser("~"), ".stockyidong_hf_history.json")
_ARCH_FILES = {
    "妖股": "~/.stockyidong_yaogu_last_yaogu.json",
    "主线": "~/.stockyidong_yaogu_last_mainline.json",
}


def _load_archive(key):
    """妖股 / 主线 上次扫描库存 → [(code, name)]"""
    rows = []
    try:
        with open(os.path.expanduser(_ARCH_FILES[key]), encoding="utf-8") as f:
            d = json.load(f)
        for r in (d.get("rows") or [])[:40]:
            code = str(r.get("code", "")).zfill(6)
            if len(code) == 6 and code.isdigit():
                rows.append((code, r.get("name") or code))
    except Exception:
        pass
    return rows


def _load_history():
    try:
        with open(_HIST_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return [(str(x["code"]).zfill(6), x.get("name") or x["code"])
                for x in d if str(x.get("code", "")).strip()]
    except Exception:
        return []


def _record_history(code, name):
    """记录看过的标的（最多 80 条，去重前置）"""
    try:
        items = [(c, n) for c, n in _load_history() if c != code]
        items.insert(0, (code, name or code))
        with open(_HIST_FILE, "w", encoding="utf-8") as f:
            json.dump([{"code": c, "name": n} for c, n in items[:80]],
                      f, ensure_ascii=False)
    except Exception:
        pass


def _load_holdings(app):
    """持仓股 → [(code, name)]"""
    out = []
    try:
        for it in (getattr(app, "holding_stocks", None) or []):
            if not it:
                continue
            if isinstance(it, (tuple, list)) and len(it) >= 2:
                nm, code = str(it[0] or ""), str(it[1] or "").zfill(6)
                if len(code) == 6 and code.isdigit():
                    out.append((code, nm or code))
    except Exception:
        pass
    return out


def show_hf_participation(parent, rows, mode="yaogu", focus=None, name="", app=None):
    """股票池 / 单只标的 → 高频参与度分析弹窗

    rows 可为空：此时弹窗左上角的下拉框可直接输入或选择股票/ETF，
    点「🔄 刷新」重新分析该标的；左下角「妖股 / 主线 / 历史 / 持仓」
    列表点击任意标的，右侧图表联动。
    """
    pool, seen = [], set()
    for r in rows or []:
        code = str(r.get("code", "")).zfill(6)
        if len(code) != 6 or not code.isdigit() or code in seen:
            continue
        seen.add(code)
        pool.append((code, r.get("name", "") or code))
    if focus:
        f = str(focus).zfill(6)
        pool.sort(key=lambda x: 0 if x[0] == f else 1)
        if not any(c == f for c, _ in pool):
            pool.insert(0, (f, name or f))
    pool = pool[:30]

    _MODE_TXT = {"yaogu": "妖股", "mainline": "主线", "kline": "K线",
                 "ene": "ENE", "martin": "Martin", "strong": "强龙",
                 "caopan": "操盘计划"}
    title = f"⚡ 高频参与度 · {_MODE_TXT.get(mode, '个股')}"
    win = tk.Toplevel(parent)
    win.title(f"{title} — 大数据建模 · 高频资金参与活跃度")
    win.geometry("1320x860")
    win.minsize(1100, 720)
    win.configure(bg=_BG)

    top = tk.Frame(win, bg=_BAR, height=46)
    top.pack(fill=tk.X)
    tk.Label(top, text="⚡ 高频参与度", bg=_BAR, fg=_ACC,
             font=("", 15, "bold")).pack(side=tk.LEFT, padx=10, pady=6)

    # 左上角：股票 / ETF 下拉框（可输入）+ 刷新
    tk.Label(top, text="标的:", bg=_BAR, fg="#6A1B9A",
             font=("", 11, "bold")).pack(side=tk.LEFT, padx=(6, 2))
    sym_var = tk.StringVar(value=f"{pool[0][1]}({pool[0][0]})" if pool else "")
    cand = [f"{n}({c})" for c, n in pool] + [f"{n}({c})" for c, n in _ETF_LIST]
    sym_combo = ttk.Combobox(top, textvariable=sym_var, width=24, font=("", 10),
                             values=list(dict.fromkeys(cand)))
    sym_combo.pack(side=tk.LEFT, padx=2, pady=8)
    tk.Button(top, text="🔄 刷新", bg="#00897B", fg="white", relief=tk.FLAT,
              font=("", 10, "bold"), cursor="hand2",
              command=lambda: _on_refresh()).pack(side=tk.LEFT, padx=4)
    st_var = tk.StringVar(value=(f"待分析 {len(pool)} 只" if pool else "请输入股票/ETF 代码"))
    tk.Label(top, textvariable=st_var, bg=_BAR, fg="#455A64",
             font=("", 10)).pack(side=tk.RIGHT, padx=8)
    prog = ttk.Progressbar(top, mode="determinate", length=150)
    prog.pack(side=tk.RIGHT, padx=6, pady=10)

    body = tk.Frame(win, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # ── 左：指标说明（对应海报）+ 左下角股票池联动列表 ──
    left = tk.Frame(body, bg="#FFF8F8", width=340,
                    highlightbackground="#FFCDD2", highlightthickness=1)
    left.pack(side=tk.LEFT, fill=tk.Y)
    left.pack_propagate(False)

    # 左列：上=指标说明（可拖拽），下=股票池（默认占满剩余 ≈ 原高度 2 倍）
    lp = tk.PanedWindow(left, orient=tk.VERTICAL, sashwidth=5, bg="#FFF8F8", bd=0)
    lp.pack(fill=tk.BOTH, expand=True)
    note = tk.Text(lp, wrap=tk.WORD, bg="#FFF8F8", bd=0, padx=10, pady=8,
                   font=("", 11), fg="#37474F", cursor="arrow", height=9)
    lp.add(note, minsize=80, stretch="never")

    pool_box = tk.LabelFrame(lp, text="📚 股票池 · 点击联动右侧",
                             font=("", 10, "bold"), fg="#4A148C", bg="#FFF8F8")
    lp.add(pool_box, minsize=200, stretch="always")

    # 字号调节（可调，默认已放大）
    pbar = tk.Frame(pool_box, bg="#FFF8F8")
    pbar.pack(fill=tk.X, padx=2)
    tk.Label(pbar, text="字号", bg="#FFF8F8", fg="#78909C",
             font=("", 9)).pack(side=tk.LEFT)
    lb_pfont = tk.Label(pbar, text=str(_POOL_FONT[0]), bg="#FFF8F8", fg="#4A148C",
                        font=("", 9, "bold"))
    lb_pfont.pack(side=tk.LEFT, padx=3)
    tk.Button(pbar, text="A−", command=lambda: _set_pool_font(-1), relief=tk.FLAT,
              bg="#F3E5F5", fg="#4A148C", font=("", 9, "bold"),
              padx=6).pack(side=tk.RIGHT)
    tk.Button(pbar, text="A＋", command=lambda: _set_pool_font(1), relief=tk.FLAT,
              bg="#F3E5F5", fg="#4A148C", font=("", 9, "bold"),
              padx=6).pack(side=tk.RIGHT, padx=2)

    pnb = ttk.Notebook(pool_box, style="PF.TNotebook")
    pnb.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
    _pool_lists = {}

    def _apply_pool_font():
        f = _POOL_FONT[0]
        for lb in _pool_lists.values():
            lb.configure(font=("", f))
        try:
            lb_pfont.configure(text=str(f))
            st = ttk.Style(win)
            st.configure("PF.TNotebook.Tab", font=("", max(9, f - 3)))
        except Exception:
            pass

    def _set_pool_font(step):
        _POOL_FONT[0] = max(9, min(30, _POOL_FONT[0] + step))
        _apply_pool_font()

    def _refresh_pool_tab(title, items):
        lb = _pool_lists.get(title)
        if lb is None:
            return
        lb._items = list(items)
        lb.delete(0, tk.END)
        for c, n in lb._items:
            lb.insert(tk.END, f"{n}  {c}")

    def _make_pool_tab(title, items):
        fr = tk.Frame(pnb, bg="#FFF8F8")
        pnb.add(fr, text=title)
        lb = tk.Listbox(fr, height=12, font=("", _POOL_FONT[0]), activestyle="none",
                        bg="white", fg="#263238", selectbackground="#FFCDD2",
                        selectforeground="#B71C1C", bd=0, highlightthickness=0)
        s = ttk.Scrollbar(fr, orient=tk.VERTICAL, command=lb.yview)
        lb.configure(yscrollcommand=s.set)
        s.pack(side=tk.RIGHT, fill=tk.Y)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        _pool_lists[title] = lb

        def _pick(_e=None, _lb=lb):
            sel = _lb.curselection()
            if not sel:
                return
            code, nm = _lb._items[sel[0]]
            sym_var.set(f"{nm}({code})" if nm and nm != code else code)
            _start_pool([(code, nm)])
        lb.bind("<<ListboxSelect>>", _pick)
        _refresh_pool_tab(title, items)
        return lb

    _make_pool_tab("妖股", _load_archive("妖股"))
    _make_pool_tab("主线", _load_archive("主线"))
    _make_pool_tab("历史", _load_history())
    _make_pool_tab("持仓", _load_holdings(app))

    note.tag_configure("h1", font=("", 15, "bold"), foreground=_ACC,
                       spacing1=4, spacing3=8)
    note.tag_configure("h2", font=("", 13, "bold"), foreground="#6A1B9A",
                       spacing1=10, spacing3=4)
    note.tag_configure("p", font=("", 11), foreground="#37474F", spacing3=6, lmargin1=2)
    note.tag_configure("g", font=("", 11, "bold"), foreground="#2E7D32", spacing3=6, lmargin1=8)
    note.tag_configure("b", font=("", 11, "bold"), foreground="#1565C0", spacing3=6, lmargin1=8)
    note.tag_configure("o", font=("", 11, "bold"), foreground="#EF6C00", spacing3=6, lmargin1=8)
    note.tag_configure("r", font=("", 11, "bold"), foreground=_ACC, spacing3=6, lmargin1=8)
    for t, s in _NOTES:
        note.insert("end", s + "\n", t)
    note.configure(state=tk.DISABLED)
    _apply_pool_font()

    # ── 右 ──
    right = tk.Frame(body, bg=_BG)
    right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))

    head = tk.Frame(right, bg="#FCE4EC")
    head.pack(fill=tk.X)
    hv = {}
    for _t, _c in (("综合参与度", _ACC), ("分档", "#6A1B9A"), ("多空差", "#1565C0"),
                   ("日线量能", "#EF6C00"), ("大单占比", "#00838F"),
                   ("振幅放大", "#455A64"), ("参与趋势", "#2E7D32")):
        cf = tk.Frame(head, bg="white", bd=1, relief=tk.SOLID)
        cf.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=3, pady=3)
        tk.Label(cf, text=_t, bg="white", fg="#78909C", font=("", 9)).pack()
        _l = tk.Label(cf, text="--", bg="white", fg=_c, font=("", 13, "bold"))
        _l.pack()
        hv[_t] = _l

    chart_box = tk.Frame(right, bg="#101418")
    chart_box.pack(fill=tk.BOTH, expand=True, pady=(4, 4))

    tbl_box = tk.LabelFrame(right, text="📋 参与度排行（点击查看单只明细）",
                            font=("", 10, "bold"), fg="#4A148C")
    tbl_box.pack(fill=tk.X)
    cols = ("rank", "code", "name", "part", "level", "div", "vd", "big", "amp", "pct", "advice")
    titles = ("#", "代码", "名称", "参与度", "分档", "多空差", "日线量能", "大单占比",
              "振幅放大", "涨跌幅", "操作提示")
    widths = (36, 70, 90, 64, 84, 64, 76, 70, 74, 64, 300)
    tv = ttk.Treeview(tbl_box, columns=cols, show="headings", height=7)
    for c, t, w in zip(cols, titles, widths):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="center" if c != "advice" else "w")
    sb = ttk.Scrollbar(tbl_box, orient=tk.VERTICAL, command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    tv.pack(fill=tk.X)
    tv.tag_configure("hi", background="#FFF3E0")
    tv.tag_configure("super", background="#FFEBEE")
    tv.tag_configure("mid", background="#E3F2FD")
    tv.tag_configure("low", background="#F1F8E9")

    results = {}
    q = queue.Queue()
    gen = {"n": 0, "total": 1, "done": 0}

    def _paint(res):
        r = results[res["code"]]
        hv["综合参与度"].config(text=f"{r['part']:.1f}", fg=r["color"])
        hv["分档"].config(text=r["level"], fg=r["color"])
        hv["多空差"].config(text=f"{r['div']:+.1f}",
                            fg="#C62828" if r["div"] > 0 else "#1565C0")
        hv["日线量能"].config(text=f"{r['vd']:.2f}×")
        hv["大单占比"].config(text=f"{r['big_ratio'] * 100:.0f}%")
        hv["振幅放大"].config(text=f"{r['r_mult']:.2f}×")
        hv["参与趋势"].config(text="↑ 上升" if r["trend_up"] else "↓ 回落",
                            fg="#2E7D32" if r["trend_up"] else "#C62828")
        st_var.set(f"{r['name']} {r['code']}  现价 {r['price']:.2f}（{r['pct']:+.2f}%）· {_why(r)}")
        try:
            _draw_chart(chart_box, r)
        except Exception:
            traceback.print_exc()

    def _on_pick(_e=None):
        sel = tv.selection()
        if not sel:
            return
        code = str(tv.item(sel[0], "values")[1]).zfill(6)
        r = results.get(code)
        if r and not r.get("error"):
            _paint(r)

    tv.bind("<<TreeviewSelect>>", _on_pick)

    def _start_pool(new_pool):
        gen["n"] += 1
        my_gen = gen["n"]
        gen["total"] = max(len(new_pool), 1)
        gen["done"] = 0
        results.clear()
        tv.delete(*tv.get_children())
        prog["value"] = 0
        for w in chart_box.winfo_children():
            w.destroy()
        if not new_pool:
            st_var.set("请输入股票/ETF 代码（如 600519 / 510300 / 沪深300ETF）后点刷新")
            tk.Label(chart_box, text="🔎 左上角输入或选择股票 / ETF，再点「🔄 刷新」",
                     bg="#101418", fg="#90A4AE", font=("", 13)).pack(pady=80)
            return

        def _worker():
            def _one(item):
                code, nm = item
                try:
                    return analyze(code, nm)
                except Exception as e:  # noqa: BLE001
                    return {"code": code, "name": nm, "error": str(e)}
            with ThreadPoolExecutor(max_workers=6) as ex:
                for i, res in enumerate(ex.map(_one, new_pool), 1):
                    q.put((my_gen, i, res))
            q.put((my_gen, 0, None))

        threading.Thread(target=_worker, daemon=True).start()

    def _poll():
        try:
            while True:
                g, i, res = q.get_nowait()
                if g != gen["n"]:
                    continue
                if i == 0:
                    st_var.set(f"分析完成 {gen['done']}/{gen['total']} 只（点击表格切换）")
                    prog["value"] = 100
                    continue
                gen["done"] = i
                prog["value"] = i / gen["total"] * 100
                st_var.set(f"分析中 {i}/{gen['total']} …")
                if res and not res.get("error"):
                    results[res["code"]] = res
                    _record_history(res["code"], res["name"])
                    _refresh_pool_tab("历史", _load_history())
                    tag = ("low" if res["part"] < 15 else
                           "mid" if res["part"] < 30 else
                           "hi" if res["part"] < 80 else "super")
                    tv.insert("", "end", values=(
                        len(results), res["code"], res["name"], f"{res['part']:.1f}",
                        res["level"], f"{res['div']:+.1f}", f"{res['vd']:.2f}×",
                        f"{res['big_ratio'] * 100:.0f}%", f"{res['r_mult']:.2f}×",
                        f"{res['pct']:+.2f}%", res["advice"]), tags=(tag,))
                    if len(results) == 1:
                        kids = tv.get_children()
                        if kids:
                            tv.selection_set(kids[0])
                            _paint(res)
                else:
                    tv.insert("", "end", values=("", res.get("code", ""), res.get("name", ""),
                                                 "--", "数据不足", "--", "--", "--", "--",
                                                 "--", str(res.get("error", ""))[:40]))
        except queue.Empty:
            pass
        win.after(200, _poll)

    def _on_refresh():
        txt = sym_var.get().strip()
        code, nm = resolve_symbol(txt)
        if not code:
            messagebox.showwarning(
                "高频参与度",
                f"无法识别「{txt}」\n请输入 6 位代码（600519 / 510300）"
                f"或从下拉框选择股票 / ETF",
                parent=win)
            return
        sym_var.set(f"{nm or code}({code})" if nm and nm != code else code)
        _start_pool([(code, nm or code)])

    sym_combo.bind("<Return>", lambda e: _on_refresh())
    _start_pool(pool)
    win.after(200, _poll)

    def _close():
        try:
            win.destroy()
        except Exception:
            pass
    tk.Button(top, text="✕ 关闭", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 11, "bold"), command=_close).pack(side=tk.RIGHT, padx=8, pady=6)
    win.protocol("WM_DELETE_WINDOW", _close)
    return win
