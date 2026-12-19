"""🎡 仓位方向盘 — 驾驶舱（山路 + 方向盘 + 筹码/现金）+ 仓位情绪温度图联动

驾驶舱前置山路背景：
  · 上山路 / 下山路（由所选日期的指数收盘 vs 20 日均线判定）
  · 上山路的高位/低位、下山路的高位/低位（由当日情绪温度高低判定）
  · 车辆停在路上的位置 = 当日情绪温度位置，车身颜色 = 建议仓位
方向盘：左打满 = 空仓，右打满 = 满仓，指针 + 刻度弧显示当前仓位
右侧环形图：股票筹码 / 现金 的分配程度
下方：仓位情绪温度图（X 轴为日期），点击任一日期 → 方向盘 + 山路 + 环形图全部联动

数据由 caopan_tabs.build_position_tab 传入（历史情绪温度代理分 + 13 档仓位表），
rows: [{"date", "temp", "ab", "close", "pct", "events": [...]}, ...]
"""

from __future__ import annotations

import datetime as _dt
import math
import os
import threading

import tkinter as tk
from tkinter import ttk

try:
    from ui import climate_scenes as _CS          # 与「烟花 / 气候 / 方向盘」同款场景库
except Exception:                     # pragma: no cover
    try:
        from src.ui import climate_scenes as _CS
    except Exception:
        _CS = None

try:
    from ui import drive_music as _DM             # 与方向盘同款音乐模块
except Exception:                     # pragma: no cover
    try:
        from src.ui import drive_music as _DM
    except Exception:
        _DM = None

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


# ══════════════════════════════════════════════════════════════
# 配色 / 主题
# ══════════════════════════════════════════════════════════════
C_GREEN = "#2EBD7B"
C_LIME = "#8BC34A"
C_ORANGE = "#F0A030"
C_RED = "#E05353"
C_CYAN = "#38BDF8"
C_GOLD = "#F2C14E"

THEMES = [
    # 默认：淡蓝底 + 黑字（文字与背景更协调）
    {"name": "淡蓝", "bg": "#E8F2FC", "panel": "#F5FAFF", "card": "#D6E9FA",
     "fg": "#102030", "dim": "#54687C", "gold": "#A8620A", "grid": "#C7DCEF",
     "hill": "#CFE4F7", "hill2": "#BCD9F1", "asphalt": "#7E8C9C",
     "edge": "#3F4E5E", "lane": "#FFF7DE"},
    {"name": "深色", "bg": "#0b1220", "panel": "#111a2b", "card": "#16233a",
     "fg": "#E6EDF3", "dim": "#8B98A5", "gold": C_GOLD, "grid": "#26323f",
     "hill": "#16283f", "hill2": "#1b3350", "asphalt": "#2b323c",
     "edge": "#4a5566", "lane": "#c9d4e0"},
]

_ADVICE = {
    ("up", "低位"): ("坡底起步", "试错加仓 ≤3 成：首笔 1 成，跌破止损就走"),
    ("up", "中位"): ("爬坡途中", "持有进攻 4~6 成：回踩加，不追高"),
    ("up", "高位"): ("接近山顶", "兑现减仓 ≤2 成：冲高就卖，不接最后一棒"),
    ("down", "高位"): ("山顶下坡", "快速降仓 ≤2 成：破位不留恋，不接飞刀"),
    ("down", "中位"): ("下坡途中", "轻仓防守 ≤3 成：只做反抽，不留隔夜弱票"),
    ("down", "低位"): ("谷底震荡", "等修复 ≤1 成：放量收复 5 日线再试错"),
}


def _f(v, d=None):
    try:
        x = float(v)
        if x != x:
            return d
        return x
    except Exception:
        return d


def _clip(v, lo=0.0, hi=100.0):
    x = _f(v, None)
    if x is None:
        return lo
    return max(lo, min(hi, x))


def _zone(temp):
    if temp >= 66:
        return "高位"
    if temp <= 34:
        return "低位"
    return "中位"


def _pct_color(p):
    if p >= 60:
        return C_RED
    if p <= 30:
        return C_GREEN
    return C_ORANGE


def _bez(p0, p1, p2, p3, t):
    u = 1.0 - t
    x = (u ** 3) * p0[0] + 3 * (u ** 2) * t * p1[0] \
        + 3 * u * (t ** 2) * p2[0] + (t ** 3) * p3[0]
    y = (u ** 3) * p0[1] + 3 * (u ** 2) * t * p1[1] \
        + 3 * u * (t ** 2) * p2[1] + (t ** 3) * p3[1]
    return x, y


def _road_pts(w, h, up, k=52):
    """上山 / 下山 的弯道曲线（左侧起 → 右侧终）"""
    if up:
        p0 = (w * 0.08, h * 0.90)
        p1 = (w * 0.36, h * 0.86)
        p2 = (w * 0.50, h * 0.30)
        p3 = (w * 0.93, h * 0.16)
    else:
        p0 = (w * 0.08, h * 0.16)
        p1 = (w * 0.42, h * 0.22)
        p2 = (w * 0.60, h * 0.80)
        p3 = (w * 0.93, h * 0.90)
    return [_bez(p0, p1, p2, p3, i / k) for i in range(k + 1)]


# ══════════════════════════════════════════════════════════════
# 情绪周期 → 背景场景（复用「烟花 / 气候 / 方向盘」同款场景库）
# ══════════════════════════════════════════════════════════════
_CYCLE_ROWS = (
    (78, "过热", "火山熔岩", "🔥 过热退潮"),
    (62, "高潮", "篝火露营", "🤑 人人赚钱"),
    (45, "发酵", "金色稻田", "🙂 赚钱回升"),
    (28, "修复", "云海日出", "🌤 修复中"),
    (0, "冰点", "林海雪原", "😱 人人亏钱"),
)


def cycle_of(temp):
    for lo, name, scene, mood in _CYCLE_ROWS:
        if temp >= lo:
            return name, scene, mood
    return "冰点", "林海雪原", "😱 人人亏钱"


def scene_for(temp, up):
    """自动背景：按情绪周期；下山退潮段换成阴雨"""
    _n, scene, _m = cycle_of(temp)
    if not up and 35 <= temp < 62:
        return "江南烟雨"
    return scene


_FONT_CACHE = {}


def _pil_font(size):
    from PIL import ImageFont
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    f = None
    for p in ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
              "/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/System/Library/Fonts/PingFang.ttc"):
        try:
            f = ImageFont.truetype(p, size)
            break
        except Exception:
            continue
    _FONT_CACHE[size] = f or ImageFont.load_default()
    return _FONT_CACHE[size]


def _pil_frame(rows, i, th, up, fs=13, emoji=False):
    """PIL 自绘一帧（macOS 无录屏权限，不截屏；直接按仓位数据重绘）"""
    from PIL import Image, ImageDraw
    n = len(rows)
    i = max(0, min(n - 1, int(i)))
    r = rows[i]
    temp = _clip(r.get("temp"))
    pct = _clip(r.get("pct"))
    abv = _clip(r.get("ab")) if r.get("ab") is not None else temp
    zone = _zone(temp)
    _n, _sc, mood = cycle_of(temp)
    mood_txt = "".join(ch for ch in mood if ord(ch) < 0x2600).strip() or "情绪中位"
    col = _pct_color(pct)

    if emoji:
        W = H = 260
        img = Image.new("RGB", (W, H), th["bg"])
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle([8, 8, W - 8, H - 8], radius=20,
                             fill=th["panel"], outline=col, width=3)
        dr.text((W / 2, 54), mood_txt, font=_pil_font(20), fill=col,
                anchor="mm")
        dr.text((W / 2, 116), f"{pct:.0f}%", font=_pil_font(58), fill=col,
                anchor="mm")
        dr.text((W / 2, 164), f"建议仓位 · 温度 {temp:.0f}", font=_pil_font(15),
                fill=th["dim"], anchor="mm")
        dr.text((W / 2, 200), f"{'上山' if up else '下山'} · {zone}",
                font=_pil_font(17), fill=th["fg"], anchor="mm")
        dr.text((W / 2, 228), str(r.get("date", "")), font=_pil_font(13),
                fill=th["dim"], anchor="mm")
        return img

    W, H = 1020, 640
    img = Image.new("RGB", (W, H), th["panel"])
    dr = ImageDraw.Draw(img)
    # 远山
    dr.polygon([(0, H * .62), (W * .14, H * .30), (W * .28, H * .52),
                (W * .44, H * .22), (W * .62, H * .50), (W * .80, H * .30),
                (W, H * .55), (W, H), (0, H)], fill=th["hill"])
    dr.polygon([(0, H * .78), (W * .20, H * .54), (W * .40, H * .74),
                (W * .58, H * .50), (W * .78, H * .72), (W, H * .58),
                (W, H), (0, H)], fill=th["hill2"])
    # 路
    pts = _road_pts(W, H * .90, up)
    pl = [tuple(p) for p in pts]
    for wdt, ccol in ((54, th["edge"]), (42, th["asphalt"])):
        dr.line(pl, fill=ccol, width=wdt, joint="curve")
    k = len(pts) - 1
    for j in range(2, k - 2, 6):
        dr.line([pl[j], pl[j + 2]], fill=th["lane"], width=3)
    # 高低位旗
    hi_t, lo_t = (.93, .07) if up else (.07, .93)
    for tp, txt, cc in ((hi_t, "高位·山顶", C_RED), (lo_t, "低位·山脚", C_GREEN)):
        idx = max(1, min(k - 1, int(round(tp * k))))
        x, y = pts[idx]
        dr.line([(x, y), (x, y - 26)], fill=cc, width=2)
        dr.polygon([(x, y - 26), (x + 20, y - 21), (x, y - 16)], fill=cc)
        tw = dr.textlength(txt, font=_pil_font(13))
        dr.rectangle([x + 4, y - 42, x + 12 + tw, y - 27], fill=th["panel"])
        dr.text((x + 6, y - 34), txt, font=_pil_font(13), fill=cc, anchor="lm")
    # 车
    tp = .08 + .84 * temp / 100.0
    if not up:
        tp = 1 - tp
    idx = max(1, min(k - 1, int(round(tp * k))))
    x, y = pts[idx]
    x2, y2 = pts[min(k, idx + 1)]
    ang = math.atan2(y2 - y, x2 - x)
    ca, sa = math.cos(ang), math.sin(ang)

    def _p(px, py):
        return (x + px * ca - py * sa, y + px * sa + py * ca)

    dr.polygon([_p(-24, -10), _p(15, -10), _p(24, 0), _p(15, 10), _p(-24, 10)],
               fill=col, outline=th["fg"])
    dr.text((x, y - 26 if y > 50 else y + 26), f"仓位 {pct:.0f}%",
            font=_pil_font(16), fill=col, anchor="mm")
    # 赚钱效应横幅
    if abv >= 65:
        msg, mcol = f"赚钱效应 {abv:.0f}% · 大家都在赚钱 → 高潮出货", C_RED
    elif abv <= 35:
        msg, mcol = f"赚钱效应 {abv:.0f}% · 大家都在亏钱 → 悲观极点或反转", C_GREEN
    else:
        msg, mcol = f"赚钱效应 {abv:.0f}% · 多空分歧 → 按计划仓位", C_ORANGE
    dr.text((W / 2, 28), msg, font=_pil_font(18), fill=mcol, anchor="mm")
    # 方向盘
    cx, cy, R = W - 186, H * .40, 60
    dr.arc([cx - R - 16, cy - R - 16, cx + R + 16, cy + R + 16], 135, 45,
           fill=th["dim"], width=9)
    adeg = 225 - 2.7 * pct
    dr.line([(cx, cy), (cx + (R + 20) * math.cos(math.radians(adeg)),
                        cy - (R + 20) * math.sin(math.radians(adeg)))],
            fill=C_GOLD, width=4)
    dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline=th["fg"], width=7)
    off = (pct - 50) / 50 * 118
    for a in (90, 210, 330):
        rad = math.radians(a + off)
        dr.line([(cx, cy), (cx + R * math.cos(rad), cy - R * math.sin(rad))],
                fill=th["fg"], width=6)
    dr.text((cx, cy), f"{pct:.0f}%", font=_pil_font(19), fill=col, anchor="mm")
    # 筹码环
    dx, dy, rr = W - 186, H * .78, 44
    dr.arc([dx - rr, dy - rr, dx + rr, dy + rr], -90, -90 + 3.6 * pct,
           fill=C_RED, width=15)
    dr.arc([dx - rr, dy - rr, dx + rr, dy + rr], -90 + 3.6 * pct, 270,
           fill=C_CYAN, width=15)
    dr.text((dx, dy), f"{pct:.0f}%", font=_pil_font(15), fill=th["fg"],
            anchor="mm")
    # 左下信息
    dr.text((18, H - 54), ("上山路" if up else "下山路") + f" · {zone} · {mood_txt}",
            font=_pil_font(16), fill=th["gold"], anchor="lm")
    dr.text((18, H - 28),
            f"{r.get('date', '')}　温度 {temp:.0f}　建议仓位 {pct:.0f}%",
            font=_pil_font(13), fill=th["dim"], anchor="lm")
    return img


def open_position_wheel(parent, rows, cur=None, container=None,
                        analysis_cb=None, hist=None):
    """打开仓位方向盘（驾驶舱 + 温度图联动）

    container: 传入 Frame 时嵌入该容器（方向盘总控台用），None 则新开 Toplevel
    analysis_cb: 分析文本回调（总控台底部解释框用）
    hist: 操盘计划的「历史情绪温度」原始结构 → 底部图直接用同一套画法
    """
    rows = [r for r in (rows or []) if r]
    n = len(rows)
    if n < 2:
        return None

    s = {"i": n - 1 if cur is None else max(0, min(n - 1, int(cur))),
         "fs": 13, "th": 0, "ph": 0.0, "hist": hist}

    embedded = container is not None
    top = container if embedded else tk.Toplevel(parent)
    if not embedded:
        top.title("🎡 仓位方向盘 · 驾驶舱")
        try:
            sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
            top.geometry(f"{min(1360, max(1080, int(sw * 0.92)))}x"
                         f"{min(960, max(780, int(sh * 0.9)))}")
            top.minsize(1000, 720)
        except Exception:
            pass
        try:
            top.transient(parent)
        except Exception:
            pass

    # ── 主题 / 字号登记表 ──
    W = []
    F = []

    def _w(widget, role="panel", fdelta=None, bold=False, bg=None):
        W.append((widget, role, bg))
        if fdelta is not None:
            F.append((widget, fdelta, bold))
        return widget

    # ══════════════════════════════════════════════════════════
    # 顶部：标题 + 日期导航 + 字号 / 背景 / 关闭
    # ══════════════════════════════════════════════════════════
    bar = _w(tk.Frame(top), "panel")
    bar.pack(fill=tk.X)
    _w(tk.Label(bar, text="🎡 仓位方向盘 · 驾驶舱"), "gold", 3, True).pack(
        side=tk.LEFT, padx=12, pady=8)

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

    btn_next = _w(tk.Button(bar, text="次日 ▶", relief="flat",
                            font=("", 11, "bold"), padx=8), "btn")
    btn_next.pack(side=tk.RIGHT, padx=(12, 2), pady=6)
    btn_prev = _w(tk.Button(bar, text="◀ 前一日", relief="flat",
                            font=("", 11, "bold"), padx=8), "btn")
    btn_prev.pack(side=tk.RIGHT, padx=2, pady=6)

    # ══════════════════════════════════════════════════════════
    # 驾驶舱数据（仓位数据）
    # ══════════════════════════════════════════════════════════
    kpi = _w(tk.Frame(top), "bg")
    kpi.pack(fill=tk.X, padx=8, pady=(0, 2))
    cells = {}
    for key, title in (("date", "日期"), ("temp", "情绪温度"),
                       ("pct", "建议仓位"), ("ab", "6060 广度"),
                       ("zone", "路况"), ("evt", "当日事件")):
        box = _w(tk.Frame(kpi), "card")
        box.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=3, pady=4)
        _w(tk.Label(box, text=title), "dim", -1, bg="card").pack(
            anchor="w", padx=8, pady=(4, 0))
        v = _w(tk.Label(box, text="—"), "fg", 6, True, bg="card")
        v.pack(anchor="w", padx=8, pady=(0, 4))
        cells[key] = v

    # ── 背景场景 / 录像 / 表情包 / 音乐 ──
    bar2 = _w(tk.Frame(top), "bg")
    bar2.pack(fill=tk.X, padx=10, pady=(0, 2))
    _w(tk.Label(bar2, text="🖼 背景场景："), "dim", 0).pack(side=tk.LEFT)
    scene_vals = ["自动（按情绪周期）"] + list(
        getattr(_CS, "SCENES", []) or [])
    scene_var = tk.StringVar(value=scene_vals[0])
    cb_scene = ttk.Combobox(bar2, textvariable=scene_var, values=scene_vals,
                            width=15, state="readonly")
    cb_scene.pack(side=tk.LEFT, padx=(2, 8), pady=3)
    _w(tk.Label(bar2, text="（与烟花 / 气候 / 方向盘同一套场景库）"),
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

    # ══════════════════════════════════════════════════════════
    # 驾驶舱：山路（左） + 方向盘 / 筹码现金（右）
    # ══════════════════════════════════════════════════════════
    body = _w(tk.Frame(top), "bg")
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 0))
    body.columnconfigure(0, weight=1)
    body.columnconfigure(1, weight=0)
    body.rowconfigure(0, weight=3)
    body.rowconfigure(1, weight=2)

    road_cv = _w(tk.Canvas(body, highlightthickness=0, height=290), "panel")
    road_cv.grid(row=0, column=0, sticky="nsew")

    side = _w(tk.Frame(body), "bg")
    side.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
    wheel_cv = _w(tk.Canvas(side, width=256, height=200,
                            highlightthickness=0), "panel")
    wheel_cv.pack(fill=tk.X)
    donut_cv = _w(tk.Canvas(side, width=256, height=196,
                            highlightthickness=0), "panel")
    donut_cv.pack(fill=tk.X, pady=(6, 0))

    chart_fr = _w(tk.Frame(body), "bg")
    chart_fr.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(6, 0))

    fig = ax = mcv = None
    if Figure is not None:
        try:
            fig = Figure(figsize=(11.6, 3.1), dpi=100)
            mcv = FigureCanvasTkAgg(fig, master=chart_fr)
            mcv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            ax = fig.add_subplot(111)
            fig.subplots_adjust(left=0.055, right=0.995, top=0.89,
                                bottom=0.20)
        except Exception:
            fig = ax = mcv = None
    if fig is None:
        _w(tk.Label(chart_fr, text="（matplotlib 不可用，无法绘制情绪温度图）"),
           "dim", 0).pack(pady=20)

    lb_hint = _w(tk.Label(top, text=""), "gold", 2, True, bg="bg")
    lb_hint.pack(fill=tk.X, padx=14, pady=(4, 8))

    # ══════════════════════════════════════════════════════════
    # 数据派生
    # ══════════════════════════════════════════════════════════
    closes = [_f(r.get("close")) for r in rows]
    ma20 = []
    for i in range(n):
        seg = [v for v in closes[max(0, i - 19):i + 1] if v is not None]
        ma20.append(sum(seg) / len(seg) if seg else None)

    def _is_up(i):
        """上山路？优先用指数收盘 vs 20 日均线，缺失时退回温度均线"""
        c, m = closes[i], ma20[i]
        if c is not None and m:
            return c >= m
        t5 = [_f(r.get("temp"), 50.0) for r in rows[max(0, i - 4):i + 1]]
        t20 = [_f(r.get("temp"), 50.0) for r in rows[max(0, i - 19):i + 1]]
        return (sum(t5) / len(t5)) >= (sum(t20) / len(t20))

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
        lb_fs.config(text=str(base))

    # ══════════════════════════════════════════════════════════
    # 山路驾驶舱
    # ══════════════════════════════════════════════════════════
    def _draw_car(c, cx, cy, ang, col, fg, tags=""):
        ca, sa = math.cos(ang), math.sin(ang)

        def _p(px, py):
            return (cx + px * ca - py * sa, cy + px * sa + py * ca)

        body_p = [_p(-26, -11), _p(16, -11), _p(26, 0), _p(16, 11),
                  _p(-26, 11)]
        c.create_polygon([v for p in body_p for v in p], fill=col,
                         outline=fg, width=1.6, tags=tags)
        win_p = [_p(-2, -8), _p(12, -8), _p(17, 0), _p(-2, 0)]
        c.create_polygon([v for p in win_p for v in p], fill="#dfe9f5",
                         outline="", tags=tags)
        for wx, wy in ((-16, -11), (12, -11), (-16, 11), (12, 11)):
            x, y = _p(wx, wy)
            r = 3.6
            c.create_oval(x - r, y - r, x + r, y + r, fill="#1b1f26",
                          outline="", tags=tags)

    def _text_chip(c, x, y, text, fill, font, anchor="center", tags=""):
        """canvas 文字没有底色，垫一层主题色，避免压在路面上看不清"""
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

    def _draw_road():
        """静态层：天空 / 远山 / 路面 / 护栏 / 高低位标记 / 路况文字"""
        t = THEMES[s["th"]]
        c = road_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 720)
        h = max(c.winfo_height(), 264)
        r = rows[s["i"]]
        up = _is_up(s["i"])
        temp = _clip(r.get("temp"))
        pct = _clip(r.get("pct"))
        zone = _zone(temp)

        # 背景：情绪周期场景（复用气候/烟花场景库），失败时退回手绘远山
        scene = s.get("manual_scene") or scene_for(temp, up)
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
            c.create_polygon(0, h * 0.62, w * 0.14, h * 0.30, w * 0.28,
                             h * 0.52, w * 0.44, h * 0.22, w * 0.62,
                             h * 0.50, w * 0.80, h * 0.30, w, h * 0.55,
                             w, h, 0, h, fill=t["hill"], outline="")
            c.create_polygon(0, h * 0.78, w * 0.20, h * 0.54, w * 0.40,
                             h * 0.74, w * 0.58, h * 0.50, w * 0.78,
                             h * 0.72, w, h * 0.58, w, h, 0, h,
                             fill=t["hill2"], outline="")

        pts = _road_pts(w, h * 0.94, up)
        flat = [v for p in pts for v in p]
        c.create_line(*flat, width=54, fill=t["edge"], capstyle="round",
                      joinstyle="round")
        c.create_line(*flat, width=44, fill=t["asphalt"], capstyle="round",
                      joinstyle="round")
        # 护栏桩
        for i in range(2, len(pts) - 2, 4):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i + 1]
            dx, dy = x1 - x0, y1 - y0
            ln = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / ln, dx / ln
            for sgn in (1, -1):
                xa = pts[i][0] + nx * 24 * sgn
                ya = pts[i][1] + ny * 24 * sgn
                xb = pts[i][0] + nx * 33 * sgn
                yb = pts[i][1] + ny * 33 * sgn
                c.create_line(xa, ya, xb, yb, fill=t["edge"], width=2)

        k = len(pts) - 1

        def _at(tp):
            idx = max(1, min(k - 1, int(round(tp * k))))
            return idx

        # 高位 / 低位 标记
        hi_t, lo_t = (0.93, 0.07) if up else (0.07, 0.93)
        for tp, txt, col in ((hi_t, "高位 · 山顶", C_RED),
                             (lo_t, "低位 · 山脚", C_GREEN)):
            idx = _at(tp)
            x, y = pts[idx]
            sign = -1 if y > 70 else 1
            c.create_line(x, y + 8 * sign, x, y + 32 * sign, fill=col,
                          width=2)
            c.create_polygon(x, y + 32 * sign, x + 24, y + 27 * sign,
                             x, y + 22 * sign, fill=col, outline="")
            anchor = "w" if x < w * 0.55 else "e"
            tx = x + 8 if anchor == "w" else x - 8
            _text_chip(c, tx, y + 42 * sign, txt, col,
                       ("", max(8, s["fs"] - 2), "bold"), anchor=anchor)

        # 左上角：路况标签
        tag = ("🛣 上山路" if up else "🛣 下山路") + f" · {zone}"
        c.create_text(14, 16, text=tag, anchor="nw", fill=t["gold"],
                      font=("", max(10, s["fs"] + 1), "bold"))
        c.create_text(14, 40, text=f"温度 {temp:.0f} → 车辆停在{zone}",
                      anchor="nw", fill=t["dim"],
                      font=("", max(9, s["fs"] - 2)))

        # 车辆位置：温度越热 → 越靠高位
        tp = 0.08 + 0.84 * temp / 100.0
        if not up:
            tp = 1.0 - tp
        abv = _clip(r.get("ab")) if r.get("ab") is not None else temp
        s["geo"] = {"pts": pts, "k": k, "up": up, "ci": _at(tp),
                    "temp": temp, "pct": pct, "zone": zone,
                    "w": w, "h": h, "ab": abv, "at": _at}
        _draw_road_dyn()

    def _draw_road_dyn():
        """动态层：赚钱/亏钱人群 + 流动车道线 + 情绪横幅 + 极点脉冲 + 车辆浮动"""
        g = s.get("geo")
        if not g:
            return
        t = THEMES[s["th"]]
        c = road_cv
        try:
            c.delete("dyn")
        except Exception:
            return
        pts, k = g["pts"], g["k"]
        w, h, up = g["w"], g["h"], g["up"]
        pct, abv = g["pct"], g["ab"]
        ph = s.get("ph", 0.0) % 1.0

        # ① 背景人群：红=赚钱，绿=亏钱（赚钱效应越高红点越多）
        for i in range(30):
            fx = ((i * 61) % 97) / 97.0
            fy = 0.16 + ((i * 37) % 38) / 100.0
            x = 22 + fx * (w - 44)
            y = h * fy + 3.2 * math.sin(ph * 2 * math.pi + i * 0.8)
            if min((x - px) ** 2 + (y - py) ** 2
                   for px, py in pts[::2]) < 45 ** 2:
                continue
            win_ = (((i * 7919) % 100) / 100.0) < abv / 100.0
            col = "#E59A9A" if win_ else "#8FC7A6"
            c.create_oval(x - 3, y - 3, x + 3, y + 3, fill=col,
                          outline="", tags="dyn")
            c.create_line(x, y + 3, x, y + 9, fill=col, width=2, tags="dyn")

        # ② 流动车道线
        off = int(ph * 8)
        for i in range(2 + off, k - 3, 8):
            c.create_line(*pts[i], *pts[i + 2], width=3.5, fill=t["lane"],
                          capstyle="round", tags="dyn")

        # ③ 赚钱效应横幅（背景情绪：高潮出货 / 冰点反转）
        if abv >= 65:
            msg = (f"🤑 赚钱效应 {abv:.0f}% · 大家都在赚钱 → 高潮区："
                   f"主力要出货，减仓跑")
            mcol = C_RED
        elif abv <= 35:
            msg = (f"😱 赚钱效应 {abv:.0f}% · 大家都在亏钱 → 悲观极点："
                   f"可能反转，试错进场")
            mcol = C_GREEN
        else:
            msg = (f"😐 赚钱效应 {abv:.0f}% · 多空分歧 → 中性区："
                   f"按计划仓位执行")
            mcol = C_ORANGE
        tid = c.create_text(w / 2, 14, text=msg, anchor="n", fill=mcol,
                            font=("", max(9, s["fs"] - 1), "bold"),
                            tags=("dyn", "banner"))
        try:
            bb = c.bbox(tid)
            if bb:
                rid = c.create_rectangle(bb[0] - 10, bb[1] - 5,
                                         bb[2] + 10, bb[3] + 5,
                                         fill=t["panel"], outline=mcol,
                                         width=1.4, tags="dyn")
                c.tag_lower(rid, tid)
        except Exception:
            pass

        # ④ 极点脉冲：过热 → 出货；冰点 → 反转
        if abv >= 78 or abv <= 28:
            col = C_RED if abv >= 78 else C_GREEN
            ti = 0.93 if (abv >= 78) == up else 0.07
            x, y = pts[g["at"](ti)]
            rr = 8 + ph * 26
            c.create_oval(x - rr, y - rr, x + rr, y + rr, outline=col,
                          width=2, tags="dyn")

        # ⑤ 车辆：随路面轻微浮动
        ci = g["ci"]
        x, y = pts[ci]
        x2, y2 = pts[min(k, ci + 1)]
        ang = math.atan2(y2 - y, x2 - x)
        y += 1.8 * math.sin(ph * 2 * math.pi)
        ccol = _pct_color(pct)
        _draw_car(c, x, y, ang, ccol, t["fg"], tags="dyn")
        _text_chip(c, x, (y - 32) if y > 52 else (y + 30),
                   f"仓位 {pct:.0f}%", ccol,
                   ("", max(9, s["fs"]), "bold"), tags="dyn")

    # ══════════════════════════════════════════════════════════
    # 方向盘（左打满=空仓 / 右打满=满仓）
    # ══════════════════════════════════════════════════════════
    def _draw_wheel():
        t = THEMES[s["th"]]
        c = wheel_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 256)
        h = max(c.winfo_height(), 200)
        cx, cy, R = w / 2, h / 2 - 6, min(58, h * 0.30)
        pct = _clip(rows[s["i"]].get("pct"))

        # 刻度弧：225° → -45°（顺时针扫过顶部）
        for a, b, col in ((0, 20, C_GREEN), (20, 40, C_LIME), (40, 60, C_GOLD),
                          (60, 80, C_ORANGE), (80, 100, C_RED)):
            on = pct >= a
            c.create_arc(cx - R - 18, cy - R - 18, cx + R + 18, cy + R + 18,
                         start=225 - 2.7 * a, extent=-2.7 * (b - a) + 1.5,
                         style="arc", width=8,
                         outline=(col if on else t["grid"]))
        # 指针
        adeg = 225 - 2.7 * pct
        ar = math.radians(adeg)
        c.create_line(cx, cy, cx + (R + 20) * math.cos(ar),
                      cy - (R + 20) * math.sin(ar),
                      fill=C_GOLD, width=4, arrow="last")

        # 方向盘本体（随仓位左右旋转）
        off = (pct - 50) / 50.0 * 118.0
        c.create_oval(cx - R, cy - R, cx + R, cy + R, outline=t["fg"], width=8)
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
        c.create_text(cx, cy, text=f"{pct:.0f}%", fill=_pct_color(pct),
                      font=("", max(11, s["fs"]), "bold"))
        c.create_text(cx, h - 12, text="左打满 = 空仓　右打满 = 满仓",
                      fill=t["dim"], font=("", max(8, s["fs"] - 3)))

    # ══════════════════════════════════════════════════════════
    # 股票筹码 / 现金 环形图
    # ══════════════════════════════════════════════════════════
    def _draw_donut():
        t = THEMES[s["th"]]
        c = donut_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 256)
        h = max(c.winfo_height(), 196)
        cx, cy, R = w / 2, h / 2 - 14, min(50, h * 0.26)
        pct = _clip(rows[s["i"]].get("pct"))
        c.create_oval(cx - R - 13, cy - R - 13, cx + R + 13, cy + R + 13,
                      outline=t["grid"], width=19)
        if pct > 0:
            c.create_arc(cx - R - 13, cy - R - 13, cx + R + 13, cy + R + 13,
                         start=90, extent=-3.6 * pct, style="arc",
                         width=19, outline=C_RED)
        if pct < 100:
            c.create_arc(cx - R - 13, cy - R - 13, cx + R + 13, cy + R + 13,
                         start=90 - 3.6 * pct, extent=-3.6 * (100 - pct),
                         style="arc", width=19, outline=C_CYAN)
        c.create_text(cx, cy - 6, text=f"{pct:.0f}%", fill=t["fg"],
                      font=("", max(14, s["fs"] + 5), "bold"))
        c.create_text(cx, cy + 16, text="股票仓位", fill=t["dim"],
                      font=("", max(8, s["fs"] - 3)))
        c.create_text(w / 2, h - 30,
                      text=f"■ 股票筹码 {pct:.0f}%", fill=C_RED,
                      font=("", max(9, s["fs"] - 2), "bold"))
        c.create_text(w / 2, h - 12,
                      text=f"■ 现金 {100 - pct:.0f}%", fill=C_CYAN,
                      font=("", max(9, s["fs"] - 2), "bold"))

    # ══════════════════════════════════════════════════════════
    # 仓位情绪温度图（点击日期 → 全图联动）
    # ══════════════════════════════════════════════════════════
    def _draw_chart():
        if ax is None:
            return
        t = THEMES[s["th"]]
        ax.clear()
        try:
            fig.patch.set_facecolor(t["bg"])
        except Exception:
            pass
        # 🆕 直接用操盘计划「② 历史情绪温度（代理分）」那张图的画法（更清晰）
        hist = s.get("hist")
        if hist:
            try:
                try:
                    from ui.caopan_tabs import draw_climate_hist as _dch
                except ImportError:
                    from src.ui.caopan_tabs import draw_climate_hist as _dch
                if _dch(ax, hist, dark=(s["th"] == 1), fs=s["fs"],
                        sel_i=s["i"]):
                    ax.set_title("③ 历史情绪温度（操盘计划同款）· "
                                 "点任意日期 → 上方方向盘 / 山路 / 筹码联动",
                                 color=t["fg"], fontsize=max(9, s["fs"] - 2),
                                 loc="left", pad=5)
                    try:
                        mcv.draw()
                    except Exception:
                        pass
                    return
            except Exception:
                pass
            ax.clear()
        ax.set_facecolor(t["panel"])
        for sp in ax.spines.values():
            sp.set_color(t["grid"])
        ax.tick_params(colors=t["dim"], labelsize=max(7, s["fs"] - 5))
        ax.grid(True, alpha=0.14, color=t["dim"], lw=0.5)

        x = list(range(n))
        temp = [_clip(r.get("temp")) for r in rows]
        pctv = [_clip(r.get("pct")) for r in rows]
        ma5 = [sum(temp[max(0, i - 4):i + 1]) / len(temp[max(0, i - 4):i + 1])
               for i in x]
        ma20 = [sum(temp[max(0, i - 19):i + 1]) / len(temp[max(0, i - 19):i + 1])
                for i in x]

        ax.set_title("③ 仓位情绪温度图 · 点任意日期 → 上方方向盘 / 山路 / 筹码现金联动",
                     color=t["fg"], fontsize=max(9, s["fs"] - 2), loc="left",
                     pad=5)
        ax.axhspan(0, 28, color=C_CYAN, alpha=0.09, zorder=0)
        ax.axhspan(78, 108, color=C_RED, alpha=0.09, zorder=0)
        ax.axhline(28, color=C_CYAN, lw=1.0, ls="--", alpha=0.75, zorder=1)
        ax.axhline(78, color=C_RED, lw=1.0, ls="--", alpha=0.75, zorder=1)

        ax.plot(x, temp, color="#FFAB91", lw=1.4, zorder=3)
        ax.plot(x, ma5, color=C_GOLD, lw=1.5, zorder=4)
        ax.plot(x, ma20, color=C_CYAN, lw=1.0, ls="--", alpha=0.6, zorder=2)

        ab = [r.get("ab") for r in rows]
        if any(v is not None for v in ab):
            ax.plot(x, [(_clip(v) if v is not None else float("nan"))
                        for v in ab], color="#4A9BFF", lw=1.0, alpha=0.6,
                    zorder=2.5)

        # 事件标记
        for i, r in enumerate(rows):
            ev = r.get("events") or []
            y = temp[i]
            if any("★" in e for e in ev):
                ax.plot(i, y, "*", ms=12, color=C_GOLD, zorder=7,
                        mec=t["panel"])
            if any("❄" in e for e in ev):
                ax.plot(i, y, "v", ms=7, color=C_CYAN, zorder=7,
                        mec=t["panel"])
            if any("▲" in e for e in ev):
                ax.plot(i, y, "^", ms=7, color=C_RED, zorder=7,
                        mec=t["panel"])

        # 底部仓位数字：关键日 + 选中日
        for i, r in enumerate(rows):
            if not (r.get("events") or i == s["i"]):
                continue
            p = pctv[i]
            cur = i == s["i"]
            ax.text(i, -10 if not cur else -6, f"{p:.0f}%", ha="center",
                    va="center", fontsize=max(8, s["fs"] - 4) + (2 if cur else 0),
                    color=_pct_color(p), fontweight="bold", zorder=9,
                    bbox=dict(boxstyle="round,pad=0.10", fc=t["bg"],
                              ec="none", alpha=0.75))

        # 选中日：竖线 + 阴影
        ax.axvspan(s["i"] - 0.5, s["i"] + 0.5, color=C_GOLD, alpha=0.16,
                   zorder=1)
        ax.axvline(s["i"], color=C_GOLD, lw=1.2, alpha=0.9, zorder=6)
        ax.annotate(f"{rows[s['i']].get('date')}", (s["i"], temp[s["i"]]),
                    textcoords="offset points", xytext=(10, 10),
                    ha="left", fontsize=max(8, s["fs"] - 3), color=C_GOLD,
                    fontweight="bold", zorder=9,
                    bbox=dict(boxstyle="round,pad=0.2", fc=t["card"],
                              ec=C_GOLD, alpha=0.9))

        ax.set_ylim(-20, 112)
        ax.set_xlim(-1, n)
        ax.set_ylabel("情绪温度", color=t["dim"],
                      fontsize=max(8, s["fs"] - 3))
        step = max(1, n // 13)
        ax.set_xticks(list(range(0, n, step)))
        ax.set_xticklabels([str(rows[k].get("date", ""))[5:]
                            for k in range(0, n, step)], rotation=30,
                           fontsize=max(7, s["fs"] - 5))

        try:
            from matplotlib.lines import Line2D
            hd = [Line2D([], [], color="#FFAB91", lw=1.6, label="情绪温度"),
                  Line2D([], [], color=C_GOLD, lw=1.5, label="5 日均温"),
                  Line2D([], [], color=C_CYAN, lw=1.0, ls="--", label="20 日均温"),
                  Line2D([], [], color="#4A9BFF", lw=1.0, label="6060 广度"),
                  Line2D([], [], marker="*", color=C_GOLD, lw=0, ms=10,
                         label="奇迹日"),
                  Line2D([], [], marker="v", color=C_CYAN, lw=0, ms=7,
                         label="冰点"),
                  Line2D([], [], marker="^", color=C_RED, lw=0, ms=7,
                         label="过热")]
            ax.legend(handles=hd, loc="lower right", ncol=7, fontsize=8,
                      frameon=False, labelcolor=t["fg"],
                      bbox_to_anchor=(1.0, 1.0), borderpad=0.2,
                      handlelength=1.5, columnspacing=1.1)
        except Exception:
            pass

        ax.text(0.008, 0.04, "冰点 ≤28 → 试错加仓　　过热 ≥78 → 减仓",
                transform=ax.transAxes, fontsize=max(8, s["fs"] - 4),
                color=t["dim"])
        try:
            mcv.draw_idle()
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # 顶部数据 + 结论
    # ══════════════════════════════════════════════════════════
    def _emit_analysis():
        """把当前方向盘的结论推给「方向盘总控台」的解析框"""
        if not analysis_cb:
            return
        try:
            r = rows[s["i"]]
            temp = _clip(r.get("temp"))
            pct = _clip(r.get("pct"))
            up = _is_up(s["i"])
            zone = _zone(temp)
            name, tip = _ADVICE[("up" if up else "down", zone)]
            _n2, _sc, mood = cycle_of(temp)
            analysis_cb({
                "title": "🎡 仓位方向盘",
                "date": str(r.get("date", "")),
                "kpis": [("情绪温度", f"{temp:.1f}"),
                         ("建议仓位", f"{pct:.0f}%"),
                         ("6060 广度",
                          (f"{_clip(r.get('ab')):.0f}%"
                           if r.get("ab") is not None else "—")),
                         ("路况", ("上山·" if up else "下山·") + zone),
                         ("当日事件",
                          " ".join(r.get("events") or []) or "无")],
                "conclusion": f"{name}：{tip}",
                "facts": {"temp": temp, "pct": pct, "zone": zone,
                          "up": bool(up), "cycle": _n2, "mood": mood,
                          "ab": (_clip(r.get("ab"))
                                 if r.get("ab") is not None else None)},
            })
        except Exception:
            pass

    def _update_labels():
        t = THEMES[s["th"]]
        r = rows[s["i"]]
        temp = _clip(r.get("temp"))
        pct = _clip(r.get("pct"))
        up = _is_up(s["i"])
        zone = _zone(temp)
        name, tip = _ADVICE[("up" if up else "down", zone)]
        cells["date"].config(text=str(r.get("date", "—")), fg=t["fg"])
        cells["temp"].config(text=f"{temp:.1f}", fg=t["gold"])
        cells["pct"].config(text=f"{pct:.0f}%", fg=_pct_color(pct))
        cells["ab"].config(
            text=(f"{_clip(r.get('ab')):.0f}%" if r.get("ab") is not None else "—"),
            fg=t["fg"])
        cells["zone"].config(text=("🛣 上山 · " if up else "🛣 下山 · ") + zone,
                             fg=(C_GREEN if zone == "低位"
                                 else C_RED if zone == "高位" else C_ORANGE))
        cells["evt"].config(text=" ".join(r.get("events") or []) or "—",
                            fg=t["fg"])
        lb_hint.config(
            text=(f"{'上山路' if up else '下山路'} · {zone} → {name}：{tip}"
                  f"　｜　当日温度 {temp:.0f}，建议仓位 {pct:.0f}%"
                  f"（股票 {pct:.0f}% / 现金 {100 - pct:.0f}%）"))
        _emit_analysis()

    def _redraw():
        try:
            _draw_road()
            _draw_wheel()
            _draw_donut()
            _draw_chart()
            _update_labels()
        except Exception:
            import traceback
            traceback.print_exc()

    def _select(i):
        s["i"] = max(0, min(n - 1, int(i)))
        _redraw()

    # ══════════════════════════════════════════════════════════
    # 交互
    # ══════════════════════════════════════════════════════════
    btn_prev.config(command=lambda: _select(s["i"] - 1))
    btn_next.config(command=lambda: _select(s["i"] + 1))
    top.bind("<Left>", lambda _e: _select(s["i"] - 1))
    top.bind("<Right>", lambda _e: _select(s["i"] + 1))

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

    def _on_chart_click(ev):
        """点 X 轴任意日期（含轴标签区）→ 方向盘 / 山路联动"""
        try:
            if ev.xdata is None:
                return
            i = int(round(ev.xdata))
            if 0 <= i < n:
                _select(i)
        except Exception:
            pass

    if mcv is not None:
        try:
            fig.canvas.mpl_connect("button_press_event", _on_chart_click)
        except Exception:
            pass

    # ── 背景场景切换（自动 = 按情绪周期）──
    def _on_scene(_e=None):
        v = scene_var.get()
        s["manual_scene"] = None if str(v).startswith("自动") else v
        s["scene_state"] = {}
        s["scene_last"] = None
        _draw_road()
        try:
            if s.get("music") is not None and getattr(s["music"], "on", False):
                s["music"].sync(s.get("scene") or "")
        except Exception:
            pass
        lb_hint.config(text=f"🖼 背景场景：{v}")

    cb_scene.bind("<<ComboboxSelected>>", _on_scene)

    # ── 录像 / 表情包（PIL 逐帧重绘，不截屏）──
    def _share_dir():
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.isdir(desk):
            return desk
        d = os.path.join(os.path.expanduser("~"), "仓位方向盘")
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            d = os.path.expanduser("~")
        return d

    def _export(kind):
        th = THEMES[s["th"]]
        fs = s["fs"]
        i0 = s["i"]
        ts = _dt.datetime.now().strftime("%H%M%S")
        day = str(rows[i0].get("date", "")).replace("-", "") or ts
        emoji = (kind == "emoji")
        path = os.path.join(_share_dir(),
                            (f"仓位表情_{day}_{ts}.gif" if emoji
                             else f"仓位驾驶_{day}_{ts}.gif"))
        lb_hint.config(text="⏳ 正在生成动画…（PIL 逐帧重绘，不截屏）")

        def _work():
            err = ""
            try:
                if emoji:
                    frames = [_pil_frame(rows, i0, th, _is_up(i0), fs, True)
                              for _f in range(16)]
                else:
                    lo = max(0, i0 - 30)
                    frames = [_pil_frame(rows, k, th, _is_up(k), fs, False)
                              for k in range(lo, i0 + 1)]
                frames[0].save(path, save_all=True,
                               append_images=frames[1:],
                               duration=90 if emoji else 130, loop=0,
                               optimize=True, disposal=1)
            except Exception as e:                    # noqa: BLE001
                err = str(e)[:150]

            def _done():
                if err:
                    lb_hint.config(text=f"⚠ 生成失败：{err}")
                    return
                lb_hint.config(text=f"✅ 已保存：{path}")
                try:
                    import subprocess
                    subprocess.Popen(["open", "-R", path])
                except Exception:
                    pass

            try:
                top.after(0, _done)
            except Exception:
                pass

        threading.Thread(target=_work, daemon=True).start()

    # ── 音乐（复用方向盘的音乐模块）──
    def _music_toggle():
        if _DM is None:
            lb_hint.config(text="🎵 音乐模块不可用")
            return
        if not s.get("music"):
            try:
                s["music"] = _DM.DriveMusic()
            except Exception as e:                    # noqa: BLE001
                lb_hint.config(text=f"🎵 音乐不可用：{e}")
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
            lb_hint.config(text=f"🎵 播放中：{m.current_name()}"
                                f"（场景「{s.get('scene')}」可去曲库换曲）")
        else:
            lb_hint.config(text="🎵 音乐已关闭")

    def _music_manager():
        if _DM is None:
            lb_hint.config(text="🎵 音乐模块不可用")
            return
        if not s.get("music"):
            _music_toggle()
        m = s.get("music")
        if not m:
            return
        try:
            _DM.show_manager(
                top, m,
                on_close=lambda: lb_hint.config(text=f"🎵 {m.current_name()}"))
        except Exception as e:                        # noqa: BLE001
            lb_hint.config(text=f"🎼 曲库打开失败：{e}")

    def _on_close():
        try:
            if s.get("music") is not None:
                s["music"].close()
        except Exception:
            pass
        if not embedded:
            top.destroy()

    # 供「方向盘总控台」关闭时统一清理（停音乐等）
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
            s["rz"] = top.after(160, _draw_road)
        except Exception:
            pass

    btn_close.config(command=_on_close)

    road_cv.bind("<Configure>", _on_resize)
    wheel_cv.bind("<Configure>", lambda _e: _draw_wheel())
    donut_cv.bind("<Configure>", lambda _e: _draw_donut())

    _apply_theme()
    _apply_font()
    try:
        top.after(60, _redraw)
    except Exception:
        _redraw()

    def _tick():
        """定时器：驾驶舱动态效果（人群 / 车道线 / 车辆浮动 / 极点脉冲）"""
        try:
            if not top.winfo_exists():
                return
        except Exception:
            return
        s["ph"] = s.get("ph", 0.0) + 0.05
        try:
            _draw_road_dyn()
        except Exception:
            pass
        try:
            top.after(110, _tick)
        except Exception:
            pass

    try:
        top.after(500, _tick)
    except Exception:
        pass

    return top
