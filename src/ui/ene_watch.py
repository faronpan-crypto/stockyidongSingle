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
_INDICATORS = ("KDJ", "MACD", "RSI", "300乖离", "300广度",
               "2000乖离", "2000广度", "科创乖离", "科创广度")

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


# ═══════════════════════════════════════════════════════════════
# ENE 计算
# ═══════════════════════════════════════════════════════════════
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


def draw_ene_chart(fig, df, indicator="KDJ", title="", pool_data=None):
    """indicator 可为字符串或列表，最多同时显示 5 个附图指标。"""
    inds = ([indicator] if isinstance(indicator, str) else list(indicator))
    inds = [i for i in inds if i] or ["KDJ"]
    inds = inds[:5]
    import numpy as np
    from matplotlib.patches import Rectangle

    _setup_mpl_font()
    fig.clear()
    fig.patch.set_facecolor(_BG)
    ratios = [3.0, 0.8] + [1.15] * len(inds)
    gs = fig.add_gridspec(2 + len(inds), 1, height_ratios=ratios,
                          hspace=0.07)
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
        pool_key = {"300乖离": "沪深300", "300广度": "沪深300",
                    "2000乖离": "中证2000", "2000广度": "中证2000",
                    "科创乖离": "科创", "科创广度": "科创"}.get(ind)
        if pool_key:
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
        axi.tick_params(labelbottom=False)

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
def show_ene_dialog(root, app=None, default_code=None, default_name=None):
    import pandas as pd  # noqa: F401  (确保依赖已加载)

    dlg = tk.Toplevel(root)
    dlg.title("📐 ENE 轨道交易工作台 — 观察池 + K线")
    dlg.geometry("1500x920")
    dlg.configure(bg=_BG)
    try:
        dlg.attributes("-topmost", True)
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
        "loading": False,
        "fig": None,
        "canvas": None,
        "pool_data": {},
        "pool_busy": set(),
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

    status_var = tk.StringVar(value="就绪")
    tk.Label(head, textvariable=status_var, font=("", 9),
             bg="#0f1620", fg=_DIM).pack(side=tk.RIGHT, padx=8)
    _btn(head, "关闭", "#455A64", dlg.destroy).pack(side=tk.RIGHT, padx=8, pady=7)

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

    st = ttk.Style()
    try:
        st.configure("ENE.Treeview", background=_PANEL, foreground=_FG,
                     fieldbackground=_PANEL, rowheight=30,
                     font=("", 11, "bold"))
        st.configure("ENE.Treeview.Heading", background="#21262d",
                     foreground=_GOLD, font=("", 11, "bold"))
        st.map("ENE.Treeview", background=[("selected", "#1f6feb")])
    except Exception:
        pass

    cols = [("code", "代码"), ("name", "名称"), ("price", "现价"),
            ("pct", "涨跌幅"), ("signal", "ENE信号"), ("score", "评分")]
    tree = ttk.Treeview(left, columns=[c for c, _ in cols], show="headings",
                        style="ENE.Treeview", height=22)
    for (c, t), w in zip(cols, [66, 110, 70, 74, 104, 56]):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor="center")
    tree.column("name", anchor="w")
    tree.tag_configure("up", foreground=_RED)
    tree.tag_configure("dn", foreground=_GREEN)
    vsb = ttk.Scrollbar(left, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=(2, 8))
    vsb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(2, 8))

    # ═══ 右侧：K线 ═══
    right = tk.Frame(body, bg=_BG)
    body.add(right, weight=4)

    info = tk.Frame(right, bg="#0f1620")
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

    ind_bar = tk.Frame(right, bg=_BG)
    ind_bar.pack(fill=tk.X, padx=8, pady=(2, 0))
    tk.Label(ind_bar, text="附图(可多选):", font=("", 9), bg=_BG, fg=_DIM).pack(
        side=tk.LEFT)

    def _toggle_indicator(name):
        inds = state["indicators"]
        if name in inds:
            if len(inds) == 1:
                return
            inds.remove(name)
        else:
            if len(inds) >= 5:
                return
            inds.append(name)
        for b in ind_btns:
            nm = str(b.cget("text")).lstrip("✓")
            sel = nm in inds
            b.config(text=("✓" + nm) if sel else nm,
                     fg="#000000",
                     font=("", 9, "bold" if sel else "normal"),
                     relief=tk.SUNKEN if sel else tk.RAISED)
        need = {"300乖离": "沪深300", "300广度": "沪深300",
                "2000乖离": "中证2000", "2000广度": "中证2000",
                "科创乖离": "科创", "科创广度": "科创"}
        for n in inds:
            if n in need:
                _ensure_pool(need[n])
        _redraw()

    ind_btns = []
    for nm in _INDICATORS:
        sel = nm in state["indicators"]
        b = tk.Button(ind_bar, text=("✓" + nm) if sel else nm,
                      font=("", 9, "bold" if sel else "normal"),
                      bg="#E0E0E0", fg="#000000", activeforeground="#000000",
                      activebackground="#B0BEC5", relief=tk.SUNKEN,
                      padx=10, command=lambda n=nm: _toggle_indicator(n))
        b.pack(side=tk.LEFT, padx=3)
        ind_btns.append(b)
    tk.Label(ind_bar, text="B=触下轨反弹  S=触上轨回落",
             font=("", 9), bg=_BG, fg=_DIM).pack(side=tk.RIGHT, padx=6)

    chart_host = tk.Frame(right, bg=_BG)
    chart_host.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # ═══════════════════════════════════════════════════════════
    # 数据 / UI 逻辑
    # ═══════════════════════════════════════════════════════════
    def _render_list():
        tree.delete(*tree.get_children())
        for it in state["items"]:
            tree.insert("", "end", iid=it["code"],
                        values=(it["code"], it["name"], "—", "—", "—", "—"))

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
        w.transient(dlg)
        tk.Label(w, text="股票代码（6位）", bg=_PANEL, fg=_FG,
                 font=("", 11)).pack(anchor="w", padx=16, pady=(16, 2))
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
            if len(c) != 6 or not c.isdigit():
                messagebox.showwarning("ENE", "请输入 6 位数字代码", parent=w)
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
            tree.item(it["code"], values=(
                it["code"], it["name"], f"{s.get('price', 0):.2f}",
                f"{pct:+.2f}%",
                tree.item(it["code"], "values")[4] if tree.exists(it["code"]) else "—",
                tree.item(it["code"], "values")[5] if tree.exists(it["code"]) else "—",
            ), tags=("up",) if pct > 0 else (("dn",) if pct < 0 else ()))
        status_var.set("✅ 行情已更新")

    def _update_signal(code, snap):
        if not tree.exists(code):
            return
        vals = list(tree.item(code, "values"))
        if len(vals) != 6:
            return
        vals[4] = snap.get("signal", "—") if snap.get("ok") else "—"
        vals[5] = f"{snap.get('score', 0):.0f}" if snap.get("ok") else "—"
        tags = tree.item(code, "tags")
        tree.item(code, values=vals, tags=tags)

    def _load_df(code, then):
        if code in state["cache"]:
            then(state["cache"][code])
            return
        status_var.set(f"⏳ 加载 {code} 日K...")

        def worker():
            df = None
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                df = fetch_kline(code, "stock", days=260)
            except Exception:
                traceback.print_exc()
            if df is not None and len(df):
                state["cache"][code] = df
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

    def _ensure_pool(pool):
        if state["pool_data"].get(pool) or pool in state["pool_busy"]:
            return
        state["pool_busy"].add(pool)
        status_var.set(f"⏳ 加载{pool} 6060 数据…")

        def worker():
            rows = []
            try:
                try:
                    from ui.tab_6060 import get_pool_daily
                except Exception:
                    from src.ui.tab_6060 import get_pool_daily
                rows = get_pool_daily(pool) or []
            except Exception:
                traceback.print_exc()

            def done():
                state["pool_busy"].discard(pool)
                if rows:
                    state["pool_data"][pool] = rows
                    status_var.set(f"✅ {pool} 6060 已加载（{len(rows)} 个交易日）")
                    _redraw()
                else:
                    status_var.set(f"❌ {pool}数据加载失败，稍后重试")
            post(done)

        threading.Thread(target=worker, daemon=True).start()

    def _redraw():
        if state["df"] is None or state["fig"] is None:
            return
        need = {"300乖离": "沪深300", "300广度": "沪深300",
                "2000乖离": "中证2000", "2000广度": "中证2000",
                "科创乖离": "科创", "科创广度": "科创"}
        for n in state["indicators"]:
            if n in need:
                _ensure_pool(need[n])
        it = _find_item(state["sel"] or "")
        nm = f"{it['name']}({it['code']})" if it else ""
        tags = "+".join(state["indicators"])
        draw_ene_chart(state["fig"], state["df"], state["indicators"],
                       f"{nm} · 日K · ENE(25,6,6) · {tags}",
                       pool_data=state.get("pool_data"))
        state["canvas"].draw()

    def _show_chart(code):
        it = _find_item(code)
        if not it:
            return
        state["sel"] = code
        name_var.set(f"{it['name']}（{code}）")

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

        _load_df(code, then)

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
        w.transient(dlg)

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
        w.transient(dlg)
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
                fn()
        except queue.Empty:
            pass
        if dlg.winfo_exists():
            dlg.after(120, _pump)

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