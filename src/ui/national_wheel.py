"""🏎 国家队方向盘 — 战车驾驶舱 + 宽基申赎 / 放量 + 🚨 减仓警报

参照仓位方向盘 / 指数走势方向盘：同一套背景场景、主题、字号、录像(GIF)、
表情包、音乐/曲库，全部可设置。

数据来自「🛡 国家队监控」看板（ui.etf_monitor）：
  · 15 只核心宽基 ETF 实时快照（成交额 / 量比 / 放量等级）
  · 分钟成交额聚合 + 三大指数分时（放量有没有托住指数）
  · 沪市官方份额（T+1）→ 当日净申购 / 净赎回（申赎资金代理）

驾驶舱：
  · 战车 = 国家队；车的横向位置 / 油门条 = 加仓力度（0~100）
  · 加仓：战车勇猛向前（速度线 + 尾焰 + 车道线飞退）
  · 减仓：战车倒车减速 + 车顶 🚨 旋转警灯 + 顶部红色警报横幅 ⚠️
  · 车上气泡显示「国家队正在买/卖的宽基」：名称 · 量比 · 成交额
方向盘：右打满 = 加仓猛攻，左打满 = 减仓 / 撤退
右下角：15 只宽基明细（量比 / 成交额 / 当日申赎）
底部：国家队操盘图（分钟成交额 × 三大指数）
"""

from __future__ import annotations

import datetime as _dt
import math
import os
import queue
import threading

import tkinter as tk
from tkinter import ttk

try:
    from ui import climate_scenes as _CS
except Exception:                     # pragma: no cover
    try:
        from src.ui import climate_scenes as _CS
    except Exception:
        _CS = None

try:
    from ui import drive_music as _DM
except Exception:                     # pragma: no cover
    try:
        from src.ui import drive_music as _DM
    except Exception:
        _DM = None

try:
    from ui import etf_monitor as _EM
except Exception:                     # pragma: no cover
    try:
        from src.ui import etf_monitor as _EM
    except Exception:
        _EM = None

try:
    from ui.position_wheel import (
        THEMES, C_GREEN, C_LIME, C_ORANGE, C_RED, C_CYAN, C_GOLD,
        _f, _clip, _pil_font, scene_for)
except Exception:                     # pragma: no cover
    try:
        from src.ui.position_wheel import (
            THEMES, C_GREEN, C_LIME, C_ORANGE, C_RED, C_CYAN, C_GOLD,
            _f, _clip, _pil_font, scene_for)
    except Exception:
        THEMES = [{"name": "淡蓝", "bg": "#E8F2FC", "panel": "#F5FAFF",
                   "card": "#D6E9FA", "fg": "#102030", "dim": "#54687C",
                   "gold": "#A8620A", "grid": "#C7DCEF", "hill": "#CFE4F7",
                   "hill2": "#BCD9F1", "asphalt": "#7E8C9C",
                   "edge": "#3F4E5E", "lane": "#FFF7DE"}]
        C_GREEN, C_LIME, C_ORANGE = "#2EBD7B", "#8BC34A", "#F0A030"
        C_RED, C_CYAN, C_GOLD = "#E05353", "#38BDF8", "#F2C14E"

        def _f(v, d=None):
            try:
                x = float(v)
                return d if x != x else x
            except Exception:
                return d

        def _clip(v, lo=0.0, hi=100.0):
            x = _f(v, None)
            return lo if x is None else max(lo, min(hi, x))

        def scene_for(_t, _up):
            return "城市天际线"

        def _pil_font(_s):
            from PIL import ImageFont
            return ImageFont.load_default()

try:
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    try:
        import matplotlib
        matplotlib.rcParams["font.sans-serif"] = [
            "PingFang SC", "Arial Unicode MS", "Heiti TC", "SimHei",
            "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass
except Exception:                     # pragma: no cover
    Figure = None
    FigureCanvasTkAgg = None

# 警报色（与涨跌配色分开：警报=红，加仓=金/橙）
C_ALARM = "#FF3B30"
C_ATTACK = "#F5A623"


# ══════════════════════════════════════════════════════════════
# 数据：份额申赎 / 加仓力度
# ══════════════════════════════════════════════════════════════
def _share_delta():
    """沪市官方每日份额 → 最近一日合计净申购 / 净赎回（亿份）"""
    if _EM is None:
        return {"days": [], "total": None, "chg": {}}
    try:
        share = _EM._load_json(_EM._SHARE, {}) or {}
    except Exception:
        return {"days": [], "total": None, "chg": {}}
    days = sorted(share.keys())[-2:]
    if len(days) < 2:
        return {"days": days, "total": None, "chg": {}}
    prev, cur = share.get(days[0]) or {}, share.get(days[1]) or {}
    chg = {}
    for code in set(prev) | set(cur):
        a, b = _f(prev.get(code)), _f(cur.get(code))
        if a and b:
            chg[str(code)] = (b - a) / 1e4          # 亿份
    sse = [str(e["code"]) for e in (_EM.ETFS or [])
           if str(e["code"]).startswith("5")]
    total = sum(chg.get(c, 0.0) for c in sse)
    return {"days": days, "total": round(total, 2), "chg": chg}


def _level_of(row):
    try:
        return _EM._level(_f(row.get("ratio"), 0), _f(row.get("amt"), 0))
    except Exception:
        r, a = _f(row.get("ratio"), 0), _f(row.get("amt"), 0)
        return "s" if (r >= 3 and a >= 10e8) else (
            "w" if (r >= 2 and a >= 5e8) else "n")


def _throttle(data, sh):
    """加仓力度 0~100：量比 / 放量只数 / 尾盘 / 份额申赎 / 指数是否被托住"""
    m = (data or {}).get("metrics") or {}
    rows = (data or {}).get("rows") or []
    thr = 50.0
    vol = int(_f(m.get("vol_cnt"), 0))
    if vol:
        thr += min(18.0, vol * 4.0)
    mr = _f(m.get("max_ratio"), 0)
    if mr >= 2:
        thr += min(10.0, (mr - 2) * 3.0)
    tail = _f(m.get("tail_pct"), 0)
    if tail >= 25:
        thr += 6.0
    tot = (sh or {}).get("total")
    if tot is not None:
        thr += max(-28.0, min(28.0, tot * 1.6))
    idx = (data or {}).get("idx") or {}
    pcts = [x for x in (_f(v.get("pct")) for v in idx.values())
            if x is not None]
    if pcts and sum(pcts) / len(pcts) > 0 and vol >= 2:
        thr += 4.0
    return max(0.0, min(100.0, thr))


def _phase_of(thr, sh, data):
    """(phase, 名称, 颜色, 说明) —— attack=加仓 / retreat=减仓 / watch=观察"""
    tot = (sh or {}).get("total")
    m = (data or {}).get("metrics") or {}
    vol = int(_f(m.get("vol_cnt"), 0))
    if thr >= 64 or (tot is not None and tot >= 0.6):
        extra = (f"净申购 {tot:+.2f} 亿份" if tot is not None
                 else f"{vol} 只宽基同步放量")
        return ("attack", "🚀 加仓", C_ATTACK,
                f"国家队加仓 · {extra} → 战车勇猛向前")
    if thr <= 36 or (tot is not None and tot <= -0.6):
        extra = (f"净赎回 {tot:+.2f} 亿份" if tot is not None
                 else f"放量 {vol} 只但指数未托住")
        return ("retreat", "🚨 减仓", C_ALARM,
                f"国家队减仓 · {extra} → 警报！注意减仓 / 避险")
    return ("watch", "🧭 观察", C_GOLD,
            f"多空拉锯 · 放量 {vol} 只 · 等待方向")


def _focus_row(rows, sh):
    """国家队正在操作的那只宽基：强信号优先 → 申购最大 → 量比最大"""
    if not rows:
        return None
    chg = (sh or {}).get("chg") or {}
    strong = [r for r in rows if _level_of(r) == "s"]
    pool = strong or [r for r in rows if _level_of(r) == "w"] or list(rows)
    return sorted(pool, key=lambda r: (
        -(_f(chg.get(str(r.get("code"))), 0.0)),
        -_f(r.get("ratio"), 0.0)))[0]


def _read_provider(provider):
    """从看板 _Board 取最新数据；没有 provider 时自己拉一次。"""
    if provider is not None and hasattr(provider, "wheel_data"):
        try:
            return provider.wheel_data()
        except Exception:
            return {}
    if _EM is None:
        return {}
    try:
        d = _EM._fetch_all()
        return {"rows": d.get("rows") or [],
                "metrics": _EM.compute_metrics(d),
                "idx": d.get("idx") or {},
                "trends": d.get("trends") or {},
                "itrends": d.get("itrends") or {},
                "ts": ""}
    except Exception:
        return {}


# ══════════════════════════════════════════════════════════════
# PIL 逐帧（录像 / 表情包，不截屏）
# ══════════════════════════════════════════════════════════════
def _pil_frame(data, sh, thr, phase, th, fs=13, emoji=False):
    from PIL import Image, ImageDraw
    m = (data or {}).get("metrics") or {}
    rows = (data or {}).get("rows") or []
    focus = _focus_row(rows, sh)
    tot = (sh or {}).get("total")
    tot_txt = (f"{tot:+.2f} 亿份" if tot is not None else "—")
    vol = int(_f(m.get("vol_cnt"), 0))
    mr = _f(m.get("max_ratio"), 0)

    if emoji:
        W = H = 260
        img = Image.new("RGB", (W, H), th["bg"])
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle([8, 8, W - 8, H - 8], radius=20,
                             fill=th["panel"], outline=phase[2], width=3)
        dr.text((W / 2, 44), phase[1], font=_pil_font(26), fill=phase[2],
                anchor="mm")
        dr.text((W / 2, 106), f"{thr:.0f}%", font=_pil_font(46),
                fill=phase[2], anchor="mm")
        dr.text((W / 2, 146), f"油门 · 放量 {vol} 只",
                font=_pil_font(14), fill=th["dim"], anchor="mm")
        dr.text((W / 2, 176), f"申赎 {tot_txt}", font=_pil_font(15),
                fill=(C_ALARM if (tot or 0) < 0 else C_ATTACK), anchor="mm")
        nm = (focus or {}).get("short") or "—"
        dr.text((W / 2, 208), f"关注 {nm}", font=_pil_font(13),
                fill=th["fg"], anchor="mm")
        return img

    W, H = 1020, 640
    img = Image.new("RGB", (W, H), th["panel"])
    dr = ImageDraw.Draw(img)
    # 天空 / 城市剪影
    dr.rectangle([0, 0, W, H * 0.62], fill=th["hill2"])
    dr.polygon([(0, H * .60), (W * .16, H * .40), (W * .32, H * .56),
                (W * .50, H * .34), (W * .68, H * .55), (W * .84, H * .38),
                (W, H * .58), (W, H), (0, H)], fill=th["hill"])
    # 路面
    dr.rectangle([0, H * 0.62, W, H], fill=th["asphalt"])
    for x in range(0, W, 90):
        dr.line([(x, H * 0.80), (x + 46, H * 0.80)], fill=th["lane"], width=6)
    # 车的横向位置 = 油门
    cx = 130 + (W - 300) * thr / 100.0
    cy = H * 0.76
    col = phase[2]
    if phase[0] == "retreat":                       # 倒车速度线
        for k in range(3):
            dr.line([(cx - 46 - k * 14, cy - 10 + k * 9),
                     (cx - 96 - k * 22, cy - 10 + k * 9)], fill=C_ALARM,
                    width=3)
    else:                                           # 前冲速度线
        for k in range(3):
            dr.line([(cx - 52 - k * 16, cy - 10 + k * 9),
                     (cx - 100 - k * 26, cy - 10 + k * 9)], fill=C_ATTACK,
                    width=3)
    dr.polygon([(cx - 30, cy - 14), (cx + 22, cy - 14), (cx + 36, cy),
                (cx + 22, cy + 14), (cx - 30, cy + 14)], fill=col,
               outline=th["fg"])
    dr.ellipse([cx - 18, cy - 16, cx - 4, cy - 2], fill="#dfe9f5")
    dr.ellipse([cx + 4, cy - 16, cx + 18, cy - 2], fill="#dfe9f5")
    dr.ellipse([cx - 22, cy + 7, cx - 6, cy + 22], fill="#1b1f26")
    dr.ellipse([cx + 8, cy + 7, cx + 24, cy + 22], fill="#1b1f26")
    if phase[0] == "retreat":                       # 旋转警灯
        dr.line([(cx, cy - 15), (cx, cy - 26)], fill=th["fg"], width=3)
        dr.ellipse([cx - 12, cy - 44, cx + 12, cy - 28], fill=C_ALARM,
                   outline="#7f1d1d", width=2)
        dr.arc([cx - 26, cy - 56, cx + 26, cy - 16], 200, 340,
               fill="#ffb4b4", width=3)
    # 关注 ETF 气泡
    if focus:
        nm = str(focus.get("short") or focus.get("code"))
        r = _f(focus.get("ratio"), 0)
        amt = _f(focus.get("amt"), 0) / 1e8
        txt = f"{nm} · 量比{r:.1f} · {amt:.1f}亿"
        dr.rounded_rectangle([cx - 92, cy - 74, cx + 92, cy - 50], radius=8,
                             fill=th["card"], outline=col, width=2)
        dr.text((cx, cy - 62), txt, font=_pil_font(13), fill=th["fg"],
                anchor="mm")
    # 顶部横幅
    dr.rectangle([0, 0, W, 74], fill=("#3a0d0d" if phase[0] == "retreat"
                                     else "#33240a"))
    dr.text((W / 2, 28), f"{phase[1]} · 油门 {thr:.0f}%",
            font=_pil_font(22), fill=phase[2], anchor="mm")
    dr.text((W / 2, 56), phase[3], font=_pil_font(14), fill=th["fg"],
            anchor="mm")
    # 数据条
    dr.text((18, H - 92), f"合计成交额 {_f(m.get('total'), 0) / 1e8:.1f} 亿",
            font=_pil_font(15), fill=th["fg"], anchor="lm")
    dr.text((18, H - 66), f"放量 {vol} 只 · 最大量比 {mr:.2f} · "
                          f"尾盘 {_f(m.get('tail_pct'), 0):.1f}%",
            font=_pil_font(14), fill=th["dim"], anchor="lm")
    dr.text((18, H - 40), f"份额申赎 {tot_txt}", font=_pil_font(16),
            fill=(C_ALARM if (tot or 0) < 0 else C_ATTACK), anchor="lm")
    return img


# ══════════════════════════════════════════════════════════════
# 主窗口
# ══════════════════════════════════════════════════════════════
def open_national_wheel(parent, provider=None, container=None,
                        analysis_cb=None):
    """打开国家队方向盘（战车驾驶舱 + 宽基申赎 + 🚨 警报）

    container: 传入 Frame 时嵌入该容器（方向盘总控台用），None 则新开 Toplevel
    analysis_cb: 分析文本回调（总控台底部解释框用）
    """
    s = {"th": 0, "fs": 13, "ph": 0.0, "data": {}, "share": {},
         "thr": 50.0, "phase": ("watch", "🧭 观察", C_GOLD, ""),
         "manual_scene": None, "scene_state": None, "scene_last": None,
         "busy": False}
    q = queue.Queue()

    embedded = container is not None
    top = container if embedded else tk.Toplevel(parent)
    if not embedded:
        top.title("🏎 国家队方向盘 · 战车驾驶舱")
        try:
            sw, sh_ = top.winfo_screenwidth(), top.winfo_screenheight()
            top.geometry(f"{min(1380, max(1100, int(sw * 0.92)))}x"
                         f"{min(980, max(800, int(sh_ * 0.9)))}")
            top.minsize(1040, 760)
        except Exception:
            pass
        try:
            top.transient(parent)
        except Exception:
            pass

    W = []
    F = []

    def _w(widget, role="panel", fdelta=None, bold=False, bg=None):
        W.append((widget, role, bg))
        if fdelta is not None:
            F.append((widget, fdelta, bold))
        return widget

    # ── 顶栏 ──
    bar = _w(tk.Frame(top), "panel")
    bar.pack(fill=tk.X)
    _w(tk.Label(bar, text="🏎 国家队方向盘 · 战车驾驶舱"), "gold", 3,
       True).pack(side=tk.LEFT, padx=12, pady=8)

    btn_close = _w(tk.Button(bar, text="关闭", command=top.destroy,
                             relief="flat", font=("", 11), padx=14), "btn")
    if not embedded:
        btn_close.pack(side=tk.RIGHT, padx=(4, 10), pady=6)
    btn_th = _w(tk.Button(bar, relief="flat", font=("", 11), padx=10,
                          text="🎨 背景"), "btn")
    btn_th.pack(side=tk.RIGHT, padx=4, pady=6)

    btn_fs_up = _w(tk.Button(bar, text="A+", relief="flat",
                             font=("", 11, "bold"), padx=8), "btn")
    btn_fs_up.pack(side=tk.RIGHT, padx=2, pady=6)
    lb_fs = _w(tk.Label(bar, text="13"), "dim", 0, True)
    lb_fs.pack(side=tk.RIGHT, padx=2)
    btn_fs_dn = _w(tk.Button(bar, text="A-", relief="flat",
                             font=("", 11, "bold"), padx=8), "btn")
    btn_fs_dn.pack(side=tk.RIGHT, padx=2, pady=6)

    btn_refresh = _w(tk.Button(bar, text="🔄 刷新", relief="flat",
                               font=("", 11, "bold"), padx=10), "btn")
    btn_refresh.pack(side=tk.RIGHT, padx=(12, 2), pady=6)

    # ── KPI ──
    kpi = _w(tk.Frame(top), "bg")
    kpi.pack(fill=tk.X, padx=8, pady=(0, 2))
    cells = {}
    for key, title in (("amt", "合计成交额"), ("vol", "放量只数"),
                       ("ratio", "最大量比"), ("tail", "尾盘占比"),
                       ("share", "份额申赎"), ("thr", "油门 / 状态")):
        box = _w(tk.Frame(kpi), "card")
        box.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=3, pady=4)
        _w(tk.Label(box, text=title), "dim", -1, bg="card").pack(
            anchor="w", padx=8, pady=(4, 0))
        v = _w(tk.Label(box, text="—"), "fg", 6, True, bg="card")
        v.pack(anchor="w", padx=8, pady=(0, 4))
        cells[key] = v

    # ── 场景 / 录像 / 表情包 / 音乐 ──
    bar2 = _w(tk.Frame(top), "bg")
    bar2.pack(fill=tk.X, padx=10, pady=(0, 2))
    _w(tk.Label(bar2, text="🖼 背景场景："), "dim", 0).pack(side=tk.LEFT)
    scene_vals = ["自动（按加仓力度）"] + list(getattr(_CS, "SCENES", []) or [])
    scene_var = tk.StringVar(value=scene_vals[0])
    cb_scene = ttk.Combobox(bar2, textvariable=scene_var, values=scene_vals,
                            width=15, state="readonly")
    cb_scene.pack(side=tk.LEFT, padx=(2, 8), pady=3)
    _w(tk.Label(bar2, text="（与烟花 / 气候 / 仓位方向盘同一套场景库）"),
       "dim", -1).pack(side=tk.LEFT)

    btn_music = _w(tk.Button(bar2, text="🎵 音乐 关", relief="flat",
                             font=("", 11, "bold"), padx=10,
                             command=lambda: _music_toggle()), "btn")
    btn_music.pack(side=tk.RIGHT, padx=2)
    btn_lib = _w(tk.Button(bar2, text="🎼 曲库", relief="flat",
                           font=("", 11), padx=10,
                           command=lambda: _music_manager()), "btn")
    btn_lib.pack(side=tk.RIGHT, padx=2)
    btn_emoji = _w(tk.Button(bar2, text="💟 表情包", relief="flat",
                             font=("", 11, "bold"), padx=10,
                             command=lambda: _export("emoji")), "btn")
    btn_emoji.pack(side=tk.RIGHT, padx=2)
    btn_rec = _w(tk.Button(bar2, text="🎬 录像", relief="flat",
                           font=("", 11, "bold"), padx=10,
                           command=lambda: _export("gif")), "btn")
    btn_rec.pack(side=tk.RIGHT, padx=2)

    # ── 驾驶舱 + 右侧方向盘 / 警报 ──
    body = _w(tk.Frame(top), "bg")
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 0))
    body.columnconfigure(0, weight=1)
    body.columnconfigure(1, weight=0)
    body.rowconfigure(0, weight=3)
    body.rowconfigure(1, weight=2)

    cockpit_cv = _w(tk.Canvas(body, highlightthickness=0, height=292), "panel")
    cockpit_cv.grid(row=0, column=0, sticky="nsew")

    side = _w(tk.Frame(body), "bg")
    side.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
    wheel_cv = _w(tk.Canvas(side, width=258, height=196,
                            highlightthickness=0), "panel")
    wheel_cv.pack(fill=tk.X)
    alert_cv = _w(tk.Canvas(side, width=258, height=204,
                            highlightthickness=0), "panel")
    alert_cv.pack(fill=tk.X, pady=(6, 0))

    chart_fr = _w(tk.Frame(body), "bg")
    chart_fr.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
    wide_cv = _w(tk.Canvas(body, width=258, height=170,
                           highlightthickness=0), "panel")
    wide_cv.grid(row=1, column=1, sticky="nsew", padx=(8, 0), pady=(6, 0))

    fig = ax = mcv = None
    if Figure is not None:
        try:
            fig = Figure(figsize=(11.6, 3.2), dpi=100)
            mcv = FigureCanvasTkAgg(fig, master=chart_fr)
            mcv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            ax = fig.add_subplot(111)
            fig.subplots_adjust(left=0.055, right=0.955, top=0.86,
                                bottom=0.19)
        except Exception:
            fig = ax = mcv = None
    if fig is None:
        _w(tk.Label(chart_fr, text="（matplotlib 不可用，无法绘制操盘图）"),
           "dim", 0).pack(pady=20)

    lb_hint = _w(tk.Label(top, text="⏳ 正在读取国家队操盘数据…"), "gold", 2,
                 True, bg="bg")
    lb_hint.pack(fill=tk.X, padx=14, pady=(4, 8))

    # ══════════════════════════════════════════════════════════
    # 主题 / 字号
    # ══════════════════════════════════════════════════════════
    def _apply_theme():
        t = THEMES[s["th"]]
        for wd, role, bgrole in W:
            br = bgrole or (role if role in ("bg", "panel", "card") else "panel")
            try:
                wd.configure(bg=t[br])
            except Exception:
                pass
            try:
                if role == "fg":
                    wd.configure(fg=t["fg"])
                elif role == "dim":
                    wd.configure(fg=t["dim"])
                elif role == "gold":
                    wd.configure(fg=t["gold"])
                elif role == "btn":
                    wd.configure(fg=t["fg"], activebackground=t[br],
                                 activeforeground=t["fg"],
                                 highlightbackground=t[br])
            except Exception:
                pass
        try:
            top.configure(bg=t["bg"])
        except Exception:
            pass
        try:
            btn_th.config(text=f"🎨 换背景（当前{TEMES[s['th']]['name']}）")
        except Exception:
            pass

    def _apply_font():
        base = s["fs"]
        for wd, delta, bold in F:
            try:
                wd.configure(font=("", max(8, base + delta),
                                   "bold" if bold else "normal"))
            except Exception:
                pass
        try:
            lb_fs.config(text=str(base))
        except Exception:
            pass

    def _hint(txt):
        try:
            lb_hint.config(text=txt)
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # 驾驶舱：城市道路 + 战车 + 警报
    # ══════════════════════════════════════════════════════════
    def _draw_car(c, cx, cy, col, fg, tags=""):
        c.create_polygon(cx - 30, cy - 14, cx + 22, cy - 14, cx + 36, cy,
                         cx + 22, cy + 14, cx - 30, cy + 14, fill=col,
                         outline=fg, width=1.6, tags=tags)
        c.create_polygon(cx - 18, cy - 16, cx - 4, cy - 16, cx - 4, cy - 2,
                         cx - 18, cy - 2, fill="#dfe9f5", outline="",
                         tags=tags)
        c.create_polygon(cx + 4, cy - 16, cx + 18, cy - 16, cx + 20, cy - 2,
                         cx + 4, cy - 2, fill="#dfe9f5", outline="",
                         tags=tags)
        for wx in (cx - 22, cx + 8):
            c.create_oval(wx, cy + 7, wx + 16, cy + 23, fill="#1b1f26",
                          outline="", tags=tags)
        # 车头灯
        c.create_oval(cx + 28, cy - 6, cx + 36, cy + 2, fill="#fff59d",
                      outline="", tags=tags)

    def _text_chip(c, x, y, text, fill, font, anchor="center", tags=""):
        tid = c.create_text(x, y, text=text, fill=fill, font=font,
                            anchor=anchor, tags=tags)
        try:
            bb = c.bbox(tid)
            if bb:
                rid = c.create_rectangle(bb[0] - 4, bb[1] - 2, bb[2] + 4,
                                         bb[3] + 2,
                                         fill=THEMES[s["th"]]["panel"],
                                         outline="", tags=tags)
                c.tag_lower(rid, tid)
        except Exception:
            pass
        return tid

    def _draw_cockpit():
        """静态层：场景背景 / 道路 / 车道线 / 数据标签 / 警报横幅"""
        t = THEMES[s["th"]]
        c = cockpit_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 760)
        h = max(c.winfo_height(), 280)
        thr = _clip(s["thr"])
        ph_name, ph_txt, ph_col, ph_desc = s["phase"]
        data = s.get("data") or {}
        m = data.get("metrics") or {}
        sh = s.get("share") or {}
        tot = sh.get("total")

        # 背景场景：加仓=过热/高潮类，减仓=冰点/阴雨类
        up = (ph_name == "attack")
        scene = s.get("manual_scene") or scene_for(thr, up)
        s["scene"] = scene
        drew = False
        if _CS is not None and scene:
            try:
                st = s.get("scene_state")
                if st is None or s.get("scene_last") != scene:
                    st = {}
                    s["scene_state"] = st
                    s["scene_last"] = scene
                _CS.draw(c, w, h, scene, 1.0, s.get("ph", 0.0) * 6.283, st)
                drew = True
            except Exception:
                drew = False
        if not drew:
            c.create_rectangle(0, 0, w, h, fill=t["panel"], outline="")
            c.create_polygon(0, h * 0.62, w * 0.2, h * 0.34, w * 0.42,
                             h * 0.55, w * 0.64, h * 0.30, w * 0.84,
                             h * 0.50, w, h * 0.36, w, h, 0, h,
                             fill=t["hill"], outline="")

        # 路面（横向大道）
        ry0, ry1 = h * 0.66, h * 0.90
        c.create_rectangle(0, ry0, w, ry1, fill=t["asphalt"], outline="")
        c.create_line(0, ry0 + 2, w, ry0 + 2, fill=t["edge"], width=3)
        c.create_line(0, ry1 - 2, w, ry1 - 2, fill=t["edge"], width=3)
        for i in range(0, int(w) + 60, 74):
            c.create_line(i, (ry0 + ry1) / 2, i + 40, (ry0 + ry1) / 2,
                          fill=t["lane"], width=3)

        # 左侧：油门条
        gx, gy, gw, gh = 24, h - 40, 190, 16
        c.create_rectangle(gx - 1, gy - 1, gx + gw + 1, gy + gh + 1,
                           fill=t["grid"], outline="")
        c.create_rectangle(gx, gy, gx + gw, gy + gh, fill=t["grid"],
                           outline="")
        if thr > 0:
            c.create_rectangle(gx, gy, gx + gw * thr / 100.0, gy + gh,
                               fill=ph_col, outline="")
        c.create_text(gx, gy - 12, anchor="w", fill=t["fg"],
                      text=f"加仓油门 {thr:.0f}%",
                      font=("", max(9, s["fs"] - 1), "bold"))

        # 左上：状态
        c.create_text(14, 14, anchor="nw", fill=ph_col,
                      text=f"{ph_txt} · 放量 {int(_f(m.get('vol_cnt'), 0))} 只"
                           f" · 最大量比 {_f(m.get('max_ratio'), 0):.2f}",
                      font=("", max(10, s["fs"] + 1), "bold"))
        c.create_text(14, 38, anchor="nw", fill=t["dim"],
                      text=(f"合计成交额 {_f(m.get('total'), 0) / 1e8:.1f} 亿"
                            f"　尾盘占比 {_f(m.get('tail_pct'), 0):.1f}%"
                            f"　份额申赎 "
                            + (f"{tot:+.2f} 亿份" if tot is not None else "—")),
                      font=("", max(9, s["fs"] - 2)))

        # 中央：警报 / 冲锋横幅（随 phase 闪烁，由动态层重绘）
        s["geo"] = {"w": w, "h": h, "ry0": ry0, "ry1": ry1, "thr": thr,
                    "phase": s["phase"], "desc": ph_desc}
        _draw_cockpit_dyn()

    def _draw_cockpit_dyn():
        """动态层：车 / 速度线 / 尾焰 / 旋转警灯 / 警报闪烁横幅 / 关注ETF气泡"""
        g = s.get("geo")
        if not g:
            return
        t = THEMES[s["th"]]
        c = cockpit_cv
        try:
            c.delete("dyn")
        except Exception:
            return
        w, h = g["w"], g["h"]
        ry0, ry1 = g["ry0"], g["ry1"]
        thr = g["thr"]
        ph_name, ph_txt, ph_col, ph_desc = g["phase"]
        ph = s.get("ph", 0.0) % 1.0
        blink = (int(ph * 10) % 2 == 0)

        rows = (s.get("data") or {}).get("rows") or []
        focus = _focus_row(rows, s.get("share") or {})
        cx = 96 + (w - 260) * thr / 100.0
        cy = (ry0 + ry1) / 2 + 2 * math.sin(ph * 2 * math.pi)

        # ① 速度线：加仓向右飞驰，减仓向左倒车
        if ph_name == "attack":
            for k in range(4):
                x0 = cx - 46 - k * 26 - (ph * 60) % 26
                c.create_line(x0, cy - 10 + k * 7, x0 - 42, cy - 10 + k * 7,
                              fill=C_ATTACK, width=3, tags="dyn")
            # 尾焰
            for k in range(3):
                fl = 14 + 5 * math.sin(ph * 12 + k)
                c.create_polygon(cx - 34, cy - 5, cx - 34 - fl,
                                 cy - 1 + k * 2, cx - 34, cy + 5,
                                 fill="#FFB300", outline="", tags="dyn")
        elif ph_name == "retreat":
            for k in range(4):
                x0 = cx - 44 - k * 24 - ((1 - ph) * 60) % 26
                c.create_line(cx - 40, cy - 10 + k * 7, x0, cy - 10 + k * 7,
                              fill=C_ALARM, width=3, tags="dyn")

        # ② 车
        _draw_car(c, cx, cy, ph_col, t["fg"], tags="dyn")

        # ③ 关注 ETF 气泡（国家队正在操作的宽基）
        if focus:
            nm = str(focus.get("short") or focus.get("code"))
            r = _f(focus.get("ratio"), 0)
            amt = _f(focus.get("amt"), 0) / 1e8
            _text_chip(c, cx, cy - 44,
                       f"{nm} · 量比{r:.1f} · {amt:.1f}亿", ph_col,
                       ("", max(9, s["fs"] - 2), "bold"), tags="dyn")

        # ④ 减仓：车顶旋转警灯 + ⚠️ 脉冲
        if ph_name == "retreat":
            lx, ly = cx, cy - 18
            c.create_line(lx, ly, lx, ly - 10, fill=t["fg"], width=3,
                          tags="dyn")
            c.create_oval(lx - 9, ly - 28, lx + 9, ly - 10,
                          fill=(C_ALARM if blink else "#7f1d1d"),
                          outline="#7f1d1d", width=2, tags="dyn")
            ang = (ph * 360.0) % 360
            c.create_arc(lx - 30, ly - 50, lx + 30, ly + 6, start=ang,
                         extent=70, style="arc", outline=C_ALARM, width=3,
                         tags="dyn")
            c.create_arc(lx - 30, ly - 50, lx + 30, ly + 6,
                         start=ang + 180, extent=70, style="arc",
                         outline="#ffb4b4", width=2, tags="dyn")
            rr = 16 + 8 * math.sin(ph * 2 * math.pi)
            c.create_text(lx + 54, ly - 26 + 3 * math.sin(ph * 8),
                          text="⚠️", fill=C_ALARM,
                          font=("", max(14, s["fs"] + 4), "bold"),
                          tags="dyn")

        # ⑤ 横幅：加仓冲锋 / 减仓警报（闪烁）
        if ph_name == "retreat":
            bgc = C_ALARM if blink else "#5a1010"
            txt = f"🚨 警报：{ph_desc} 🚨"
        elif ph_name == "attack":
            bgc = C_ATTACK if blink else "#5a3a10"
            txt = f"🏎 加仓：{ph_desc}"
        else:
            bgc = C_GOLD
            txt = f"🧭 观察：{ph_desc}"
        tid = c.create_text(w / 2, 16, anchor="n", text=txt, fill="#ffffff",
                            font=("", max(9, s["fs"] - 1), "bold"),
                            tags=("dyn", "banner"))
        try:
            bb = c.bbox(tid)
            if bb:
                rid = c.create_rectangle(bb[0] - 12, bb[1] - 5, bb[2] + 12,
                                         bb[3] + 5, fill=bgc, outline="",
                                         tags="dyn")
                c.tag_lower(rid, tid)
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # 方向盘（右打满 = 加仓猛攻 / 左打满 = 减仓撤退）
    # ══════════════════════════════════════════════════════════
    def _draw_wheel():
        t = THEMES[s["th"]]
        c = wheel_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 258)
        h = max(c.winfo_height(), 196)
        cx, cy, R = w / 2, h / 2 - 8, min(56, h * 0.30)
        thr = _clip(s["thr"])
        _n, _txt, col, _d = s["phase"]

        for a, b, cc in ((0, 20, C_GREEN), (20, 40, C_LIME), (40, 60, C_GOLD),
                         (60, 80, C_ORANGE), (80, 100, C_RED)):
            on = thr >= a
            c.create_arc(cx - R - 18, cy - R - 18, cx + R + 18, cy + R + 18,
                         start=225 - 2.7 * a, extent=-2.7 * (b - a) + 1.5,
                         style="arc", width=8,
                         outline=(cc if on else t["grid"]))
        adeg = 225 - 2.7 * thr
        ar = math.radians(adeg)
        c.create_line(cx, cy, cx + (R + 20) * math.cos(ar),
                      cy - (R + 20) * math.sin(ar), fill=C_GOLD, width=4,
                      arrow="last")

        off = (thr - 50) / 50.0 * 118.0
        c.create_oval(cx - R, cy - R, cx + R, cy + R, outline=t["fg"],
                      width=8)
        for a in (90, 210, 330):
            rad = math.radians(a + off)
            c.create_line(cx, cy, cx + R * math.cos(rad),
                          cy - R * math.sin(rad), fill=t["fg"], width=7,
                          capstyle="round")
        rad = math.radians(90 + off)
        mx = cx + R * math.cos(rad)
        my = cy - R * math.sin(rad)
        c.create_oval(mx - 5, my - 5, mx + 5, my + 5, fill=C_RED, outline="")
        c.create_oval(cx - 15, cy - 15, cx + 15, cy + 15, fill=t["panel"],
                      outline=t["fg"], width=2)
        c.create_text(cx, cy, text=f"{thr:.0f}%", fill=col,
                      font=("", max(11, s["fs"]), "bold"))
        c.create_text(cx, h - 26, text="左打满 = 减仓 / 撤退",
                      fill=t["dim"], font=("", max(8, s["fs"] - 3)))
        c.create_text(cx, h - 10, text="右打满 = 加仓猛攻",
                      fill=t["dim"], font=("", max(8, s["fs"] - 3)))
        c.create_text(10, 12, anchor="nw", text=s["phase"][1], fill=col,
                      font=("", max(9, s["fs"] - 1), "bold"))

    # ══════════════════════════════════════════════════════════
    # 警报 / 出手信号摘要
    # ══════════════════════════════════════════════════════════
    def _draw_alert():
        t = THEMES[s["th"]]
        c = alert_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 258)
        h = max(c.winfo_height(), 204)
        ph_name, ph_txt, ph_col, _desc = s["phase"]
        data = s.get("data") or {}
        m = data.get("metrics") or {}
        sh = s.get("share") or {}
        tot = sh.get("total")
        c.create_text(10, 8, anchor="nw",
                      text=("🚨 警报 · 减仓" if ph_name == "retreat"
                            else "⚡ 出手信号"), fill=ph_col,
                      font=("", max(9, s["fs"] - 1), "bold"))
        y = 32
        strong = m.get("strong") or []
        watch = m.get("watch") or []
        for rows_, tag, col in ((strong, "强", C_ALARM),
                                (watch, "疑似", C_ORANGE)):
            for r in rows_[:3]:
                nm = str(r.get("short") or r.get("code"))
                rr = _f(r.get("ratio"), 0)
                am = _f(r.get("amt"), 0) / 1e8
                c.create_text(10, y, anchor="w", text=f"{tag} {nm}",
                              fill=col, font=("", max(8, s["fs"] - 2),
                                              "bold"))
                c.create_text(w - 8, y, anchor="e",
                              text=f"{rr:.1f}x {am:.1f}亿", fill=t["dim"],
                              font=("", max(8, s["fs"] - 3)))
                y += max(15, 16)
                if y > h - 46:
                    break
        if not strong and not watch:
            c.create_text(10, y, anchor="w", text="暂无放量信号（量比<2）",
                          fill=t["dim"], font=("", max(8, s["fs"] - 3)))
            y += 18
        # 份额申赎
        txt = (f"份额申赎 {tot:+.2f} 亿份（沪市合计）" if tot is not None
               else "份额申赎 —（份额历史积累中）")
        c.create_text(10, h - 30, anchor="w", text=txt,
                      fill=(C_ALARM if (tot or 0) < 0 else
                            (C_ATTACK if (tot or 0) > 0 else t["dim"])),
                      font=("", max(8, s["fs"] - 2), "bold"))
        # 建议
        adv = ("加仓 / 跟随：宽基放量被托住 → 可加到 6~8 成"
               if ph_name == "attack" else
               ("减仓 / 避险：净赎回或放量未托住 → 降到 3 成以下"
                if ph_name == "retreat" else
                "观望：等放量方向与指数共振"))
        c.create_text(10, h - 12, anchor="w", text=adv, fill=t["dim"],
                      font=("", max(8, s["fs"] - 3)))

    # ══════════════════════════════════════════════════════════
    # 右下：15 只宽基明细（量比 / 成交额 / 申赎）
    # ══════════════════════════════════════════════════════════
    def _draw_wide():
        t = THEMES[s["th"]]
        c = wide_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 258)
        h = max(c.winfo_height(), 160)
        rows = (s.get("data") or {}).get("rows") or []
        chg = (s.get("share") or {}).get("chg") or {}
        c.create_text(10, 8, anchor="nw", text="📋 宽基 ETF · 量比 / 申赎",
                      fill=t["gold"], font=("", max(9, s["fs"] - 1), "bold"))
        if not rows:
            c.create_text(w / 2, h / 2, text="等待快照…", fill=t["dim"],
                          font=("", max(8, s["fs"] - 3)))
            return
        rows = sorted(rows, key=lambda r: -_f(r.get("ratio"), 0))
        n = max(1, min(8, int((h - 34) / 17)))
        y = 30
        for r in rows[:n]:
            code = str(r.get("code"))
            nm = str(r.get("short") or code)
            rr = _f(r.get("ratio"), 0)
            lv = _level_of(r)
            col = C_ALARM if lv == "s" else (C_ORANGE if lv == "w" else t["fg"])
            mark = "🔥" if lv != "n" else "·"
            c.create_text(10, y, anchor="w", text=f"{mark} {nm}", fill=col,
                          font=("", max(8, s["fs"] - 3)))
            c.create_text(w * 0.62, y, anchor="w", text=f"{rr:.1f}x",
                          fill=col, font=("", max(8, s["fs"] - 3), "bold"))
            v = chg.get(code)
            if v is None:
                txt, cc = "—", t["dim"]
            else:
                cc = C_ATTACK if v > 0 else (C_GREEN if v < 0 else t["dim"])
                txt = f"{v:+.2f}"
            c.create_text(w - 8, y, anchor="e", text=txt, fill=cc,
                          font=("", max(8, s["fs"] - 3)))
            y += 17

    # ══════════════════════════════════════════════════════════
    # 底部：国家队操盘图（分钟成交额 × 三大指数）
    # ══════════════════════════════════════════════════════════
    def _draw_chart():
        if ax is None:
            return
        t = THEMES[s["th"]]
        try:
            for a in fig.axes[1:]:
                a.remove()
        except Exception:
            pass
        ax.clear()
        try:
            fig.patch.set_facecolor(t["bg"])
        except Exception:
            pass
        ax.set_facecolor(t["panel"])
        for sp in ax.spines.values():
            sp.set_color(t["grid"])
        ax.tick_params(colors=t["dim"], labelsize=max(7, s["fs"] - 5))
        ax.grid(True, color=t["dim"], alpha=0.14, lw=0.5, ls="--")
        ax.set_axisbelow(True)

        m = (s.get("data") or {}).get("metrics") or {}
        agg = m.get("agg") or {}
        ipct = m.get("ipct") or {}
        if not agg and not ipct:
            ax.text(0.5, 0.5, "等待国家队操盘数据（成交额 / 指数分时）…",
                    ha="center", va="center", color=t["dim"],
                    transform=ax.transAxes)
            try:
                mcv.draw_idle()
            except Exception:
                pass
            return
        tmin = getattr(_EM, "_tmin", None)
        xr = getattr(_EM, "_xratio", None)

        def _x(k):
            try:
                return xr(k) if xr else 0
            except Exception:
                return 0

        keys = sorted(agg.keys(), key=(tmin or (lambda x: 0)))
        xs = [_x(k) for k in keys]
        ys = [_f(agg.get(k), 0) / 1e8 for k in keys]
        cols = [("#ff4d6a" if x >= 220 else "#4f7cff") for x in xs]
        if xs:
            ax.bar(xs, ys, width=0.82, color=cols, alpha=0.85, linewidth=0)
            ax.set_xlim(0, 240)
            ax.set_xticks([0, 60, 120, 180, 240])
            ax.set_xticklabels(["09:30", "10:30", "11:30/13:00", "14:00",
                                "15:00"], fontsize=max(7, s["fs"] - 5))
            ax.set_ylabel("成交额(亿/分钟)", color=t["dim"],
                          fontsize=max(8, s["fs"] - 4))
        if ipct:
            ax2 = ax.twinx()
            try:
                ax2.set_facecolor("none")
            except Exception:
                pass
            names = {"sh": ("上证", "#b0bec5"), "cyb": ("创业板指", "#6aa4ff"),
                     "kc50": ("科创50", "#fb923c")}
            for k, (nm, col) in names.items():
                ser = ipct.get(k) or {}
                if not ser:
                    continue
                kk = sorted(ser.keys(), key=(tmin or (lambda x: 0)))
                ax2.plot([_x(x) for x in kk], [ser[x] for x in kk],
                         color=col, lw=1.3, label=nm)
            ax2.axhline(0, color=t["dim"], lw=0.6, ls=":")
            ax2.tick_params(colors=t["dim"], labelsize=max(7, s["fs"] - 5))
            for sp in ax2.spines.values():
                sp.set_color(t["grid"])
            ax2.set_ylabel("指数涨跌 %", color=t["dim"],
                           fontsize=max(8, s["fs"] - 4))
            try:
                ax2.legend(loc="upper right", fontsize=max(7, s["fs"] - 5),
                           frameon=False, labelcolor=t["fg"], ncol=3)
            except Exception:
                pass
        ax.set_title("① 国家队操盘：15 只宽基分钟成交额 × 三大指数"
                     "（14:40 后柱变红 = 尾盘出手）",
                     color=t["fg"], fontsize=max(9, s["fs"] - 2), loc="left",
                     pad=5)
        try:
            mcv.draw_idle()
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # KPI / 提示
    # ══════════════════════════════════════════════════════════
    def _update_labels():
        t = THEMES[s["th"]]
        m = (s.get("data") or {}).get("metrics") or {}
        sh = s.get("share") or {}
        tot = sh.get("total")
        thr = s["thr"]
        _n, ph_txt, ph_col, ph_desc = s["phase"]
        cells["amt"].config(text=f"{_f(m.get('total'), 0) / 1e8:.1f} 亿",
                            fg=t["fg"])
        cells["vol"].config(text=str(int(_f(m.get("vol_cnt"), 0))), fg=t["fg"])
        cells["ratio"].config(text=f"{_f(m.get('max_ratio'), 0):.2f}x",
                              fg=t["gold"])
        cells["tail"].config(text=f"{_f(m.get('tail_pct'), 0):.1f}%", fg=t["fg"])
        cells["share"].config(
            text=(f"{tot:+.2f} 亿份" if tot is not None else "—"),
            fg=(C_ALARM if (tot or 0) < 0 else
                (C_ATTACK if (tot or 0) > 0 else t["dim"])))
        cells["thr"].config(text=f"{thr:.0f}% · {ph_txt}", fg=ph_col)
        ups = [v for v in (_f(x.get("pct")) for x in
                           ((s.get("data") or {}).get("idx") or {}).values())
               if v is not None]
        idx_txt = (f"　｜　指数 {'/'.join(f'{v:+.2f}%' for v in ups)}"
                   if ups else "")
        _hint(f"{ph_desc}　｜　油门 {thr:.0f}%"
              f"　｜　放量 {int(_f(m.get('vol_cnt'), 0))} 只 · "
              f"最大量比 {_f(m.get('max_ratio'), 0):.2f}"
              f"　｜　份额申赎 "
              + (f"{tot:+.2f} 亿份" if tot is not None else "—")
              + idx_txt
              + f"　｜　更新 {(s.get('data') or {}).get('ts') or '—'}")
        if analysis_cb:
            try:
                focus = _focus_row((s.get("data") or {}).get("rows") or [],
                                   sh)
                analysis_cb({
                    "title": "🏎 国家队方向盘",
                    "date": str((s.get("data") or {}).get("ts") or ""),
                    "kpis": [("油门 / 状态", f"{thr:.0f}% · {ph_txt}"),
                             ("合计成交额",
                              f"{_f(m.get('total'), 0) / 1e8:.1f} 亿"),
                             ("放量只数",
                              str(int(_f(m.get("vol_cnt"), 0)))),
                             ("最大量比", f"{_f(m.get('max_ratio'), 0):.2f}x"),
                             ("尾盘占比", f"{_f(m.get('tail_pct'), 0):.1f}%"),
                             ("份额申赎",
                              (f"{tot:+.2f} 亿份" if tot is not None
                               else "—")),
                             ("当前关注",
                              (f"{focus.get('short')} 量比"
                               f"{_f(focus.get('ratio'), 0):.1f}"
                               if focus else "—"))],
                    "conclusion": ph_desc,
                    "facts": {"thr": thr, "phase": s["phase"][0],
                              "phase_txt": ph_txt, "total": tot,
                              "vol": int(_f(m.get("vol_cnt"), 0)),
                              "mr": _f(m.get("max_ratio"), 0),
                              "tail": _f(m.get("tail_pct"), 0),
                              "focus": (focus or {}).get("short")},
                })
            except Exception:
                pass

    # ══════════════════════════════════════════════════════════
    # 刷新
    # ══════════════════════════════════════════════════════════
    def _apply_data(data):
        s["data"] = data or {}
        s["share"] = _share_delta()
        s["thr"] = _throttle(s["data"], s["share"])
        s["phase"] = _phase_of(s["thr"], s["share"], s["data"])
        _redraw()

    def _redraw():
        try:
            _draw_cockpit()
            _draw_wheel()
            _draw_alert()
            _draw_wide()
            _draw_chart()
            _update_labels()
        except Exception:
            import traceback
            traceback.print_exc()

    def _load(force=False):
        if s["busy"]:
            return
        s["busy"] = True
        _hint("⏳ 正在读取国家队操盘数据…")
        if force and provider is not None and hasattr(provider, "_refresh"):
            try:
                provider._refresh()
            except Exception:
                pass

        def work():
            try:
                data = _read_provider(provider)
                q.put(("data", data, None))
            except Exception as e:                    # noqa: BLE001
                q.put(("err", f"{type(e).__name__}: {str(e)[:150]}", None))

        threading.Thread(target=work, daemon=True).start()

    def _poll():
        try:
            if not top.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                key, obj, _extra = q.get_nowait()
                if key == "data":
                    s["busy"] = False
                    _apply_data(obj)
                elif key == "err":
                    s["busy"] = False
                    _hint(f"⚠ 读取失败：{obj}")
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            top.after(160, _poll)
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # 录像 / 表情包
    # ══════════════════════════════════════════════════════════
    def _share_dir():
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.isdir(desk):
            return desk
        d = os.path.join(os.path.expanduser("~"), "国家队方向盘")
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            d = os.path.expanduser("~")
        return d

    def _export(kind):
        th = THEMES[s["th"]]
        fs = s["fs"]
        ts = _dt.datetime.now().strftime("%H%M%S")
        emoji = (kind == "emoji")
        path = os.path.join(_share_dir(),
                            (f"国家队表情_{ts}.gif" if emoji
                             else f"国家队战车_{ts}.gif"))
        _hint("⏳ 正在生成动画…（PIL 逐帧重绘，不截屏）")
        data = s.get("data") or {}
        sh = s.get("share") or {}
        base = s["thr"]
        phase = s["phase"]

        def work():
            err = ""
            try:
                frames = []
                for k in range(14):
                    dthr = max(0.0, min(100.0,
                                        base + 4 * math.sin(k / 14 * 6.283)))
                    ph = _phase_of(dthr, sh, data)
                    frames.append(_pil_frame(data, sh, dthr, ph, th, fs,
                                             emoji))
                frames[0].save(path, save_all=True,
                               append_images=frames[1:],
                               duration=110 if emoji else 130, loop=0,
                               optimize=True, disposal=1)
            except Exception as e:                    # noqa: BLE001
                err = str(e)[:150]

            def _done():
                if err:
                    _hint(f"⚠ 生成失败：{err}")
                    return
                _hint(f"✅ 已保存：{path}")
                try:
                    import subprocess
                    subprocess.Popen(["open", "-R", path])
                except Exception:
                    pass

            try:
                top.after(0, _done)
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    # ══════════════════════════════════════════════════════════
    # 音乐（复用方向盘音乐模块）
    # ══════════════════════════════════════════════════════════
    def _music_toggle():
        if _DM is None:
            _hint("🎵 音乐模块不可用")
            return
        if not s.get("music"):
            try:
                s["music"] = _DM.DriveMusic()
            except Exception as e:                    # noqa: BLE001
                _hint(f"🎵 音乐不可用：{e}")
                return
        m = s["music"]
        on = m.toggle()
        try:
            btn_music.config(text="🎵 音乐 开" if on else "🎵 音乐 关")
        except Exception:
            pass
        if on:
            try:
                m.sync(s.get("scene") or "")
            except Exception:
                pass
            _hint(f"🎵 播放中：{m.current_name()}"
                  f"（场景「{s.get('scene')}」可去曲库换曲）")
        else:
            _hint("🎵 音乐已关闭")

    def _music_manager():
        if _DM is None:
            _hint("🎵 音乐模块不可用")
            return
        if not s.get("music"):
            _music_toggle()
        m = s.get("music")
        if not m:
            return
        try:
            _DM.show_manager(
                top, m, on_close=lambda: _hint(f"🎵 {m.current_name()}"))
        except Exception as e:                        # noqa: BLE001
            _hint(f"🎼 曲库打开失败：{e}")

    # ══════════════════════════════════════════════════════════
    # 交互
    # ══════════════════════════════════════════════════════════
    def _th_toggle():
        s["th"] = (s["th"] + 1) % len(THEMES)
        _apply_theme()
        _redraw()

    btn_th.config(command=_th_toggle)

    def _fs_step(dv):
        s["fs"] = max(9, min(24, s["fs"] + dv))
        _apply_font()
        _redraw()

    btn_fs_up.config(command=lambda: _fs_step(1))
    btn_fs_dn.config(command=lambda: _fs_step(-1))
    btn_refresh.config(command=lambda: _load(True))

    def _on_scene(_e=None):
        v = scene_var.get()
        s["manual_scene"] = None if str(v).startswith("自动") else v
        s["scene_state"] = {}
        s["scene_last"] = None
        _draw_cockpit()
        try:
            if s.get("music") is not None and getattr(s["music"], "on", False):
                s["music"].sync(s.get("scene") or "")
        except Exception:
            pass
        _hint(f"🖼 背景场景：{v}")

    cb_scene.bind("<<ComboboxSelected>>", _on_scene)

    def _on_close():
        _dispose()
        if not embedded:
            top.destroy()

    def _dispose():
        try:
            if s.get("music") is not None:
                s["music"].close()
        except Exception:
            pass

    try:
        top._wheel_dispose = _dispose
    except Exception:
        pass

    def _on_resize(_e=None):
        try:
            if s.get("rz"):
                top.after_cancel(s["rz"])
        except Exception:
            pass
        try:
            s["rz"] = top.after(160, _draw_cockpit)
        except Exception:
            pass

    btn_close.config(command=_on_close)

    cockpit_cv.bind("<Configure>", _on_resize)
    wheel_cv.bind("<Configure>", lambda _e: _draw_wheel())
    alert_cv.bind("<Configure>", lambda _e: _draw_alert())
    wide_cv.bind("<Configure>", lambda _e: _draw_wide())

    _apply_theme()
    _apply_font()
    _draw_cockpit()
    _draw_wheel()
    _draw_alert()
    _draw_wide()
    _draw_chart()

    def _tick():
        try:
            if not top.winfo_exists():
                return
        except Exception:
            return
        s["ph"] = s.get("ph", 0.0) + 0.05
        try:
            _draw_cockpit_dyn()
        except Exception:
            pass
        try:
            top.after(110, _tick)
        except Exception:
            pass

    try:
        top.after(400, _tick)
    except Exception:
        pass

    def _auto():
        """定时（8s）从看板取最新数据；窗口关掉即停"""
        try:
            if not top.winfo_exists():
                return
        except Exception:
            return
        try:
            _load()
            top.after(8000, _auto)
        except Exception:
            pass

    _load()
    try:
        top.after(160, _poll)
        top.after(8000, _auto)
    except Exception:
        pass

    return top
