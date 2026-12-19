"""🎡 指数走势方向盘 — 驾驶舱（背景场景 + 方向盘 + 油门/刹车）+ 类比日分时图

与「仓位方向盘」（ui/position_wheel.py）同一套外观与功能：
  · 背景场景：复用 ui/climate_scenes 全套 35 个场景 + 下拉切换
  · 主题（淡蓝 / 深色）、A- / A+ 字号、🎬 录像(GIF)、💟 表情包、🎵 音乐 / 🎼 曲库
  · 方向盘：左打满 = 清仓/刹车，右打满 = 满油门
  · 下方走势图 = 类比日分时图（灰=历史类比 / 橙=类比日均线 / 粉=当日实际）
      ▲ 买（上穿类比均线 → 加大油门）　▼ 卖（下穿类比均线 → 减仓/刹车）
  · 点分时图任一时刻 → 方向盘 / 驾驶舱 / 板块面板联动
  · 📅 历史回溯：日历点日期 → 该日的分时类比图 + 方向盘 + 买卖信号
  · 清仓（油门 ≤6%）→ 进服务区：咖啡 ☕ 雪茄 🚬 美食 🍖

数据：ui/tab_stock_analog 的分时类比（_load_paths + _analog_from_paths）与
      draw_analog_ax 画图；板块短时涨跌用主流板块 ETF 的 30 分钟数据。
"""

from __future__ import annotations

import datetime as _dt
import math
import os
import queue
import threading
import time as _time
from concurrent.futures import ThreadPoolExecutor, as_completed

import tkinter as tk
from tkinter import ttk

try:                                  # 与「烟花 / 气候 / 仓位方向盘」同款场景库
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

# 主题 / 字号 / 场景映射直接沿用仓位方向盘，保证两窗完全一致
try:
    from ui.position_wheel import (
        THEMES, C_GREEN, C_LIME, C_ORANGE, C_RED, C_CYAN, C_GOLD,
        _f, _clip, _pil_font, cycle_of, scene_for)
except Exception:                     # pragma: no cover
    try:
        from src.ui.position_wheel import (
            THEMES, C_GREEN, C_LIME, C_ORANGE, C_RED, C_CYAN, C_GOLD,
            _f, _clip, _pil_font, cycle_of, scene_for)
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

        def cycle_of(_t):
            return "发酵", "金色稻田", "🙂 赚钱回升"

        def scene_for(_t, _up):
            return "金色稻田"

        def _pil_font(_s):
            from PIL import ImageFont
            return ImageFont.load_default()

try:
    from ui.tab_stock_analog import _SLOTS as _AN_SLOTS
except Exception:                     # pragma: no cover
    _AN_SLOTS = ["10:00", "10:30", "11:00", "11:30",
                 "13:30", "14:00", "14:30", "15:00"]

_SLOTS = list(_AN_SLOTS)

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


def _sa():
    """返回 ui.tab_stock_analog 模块（兼容 ui / src.ui 两种导包方式）"""
    try:
        import ui.tab_stock_analog as m
    except Exception:                 # pragma: no cover
        import src.ui.tab_stock_analog as m
    return m


# ══════════════════════════════════════════════════════════════
# 主流板块 ETF（点击分时时刻 → 看当时板块短时涨跌）
# ══════════════════════════════════════════════════════════════
_SEC_ETFS = [
    ("512760", "半导体"), ("588200", "科创芯片"), ("159516", "半导体设备"),
    ("588000", "科创50"), ("159819", "人工智能"), ("515880", "通信"),
    ("515230", "软件"), ("159890", "云计算"), ("516020", "化工"),
    ("517120", "新能源车"), ("159857", "光伏"), ("512400", "有色"),
    ("515220", "煤炭"), ("159928", "消费"), ("512690", "酒"),
    ("512010", "医药"), ("512880", "证券"), ("512800", "银行"),
    ("512660", "军工"), ("159869", "游戏"),
]

# 板块 → (龙头, 妖股)：右下角面板显示其分时在鼠标时刻的涨跌幅
_DRAGONS = {
    "半导体": (("688981", "中芯国际"), ("688256", "寒武纪")),
    "科创芯片": (("688041", "海光信息"), ("688047", "龙芯中科")),
    "半导体设备": (("002371", "北方华创"), ("688072", "拓荆科技")),
    "科创50": (("688981", "中芯国际"), ("688111", "金山办公")),
    "人工智能": (("002230", "科大讯飞"), ("688327", "云从科技")),
    "通信": (("000063", "中兴通讯"), ("603083", "剑桥科技")),
    "软件": (("688111", "金山办公"), ("600536", "中国软件")),
    "云计算": (("000977", "浪潮信息"), ("002261", "拓维信息")),
    "化工": (("600309", "万华化学"), ("000422", "湖北宜化")),
    "新能源车": (("002594", "比亚迪"), ("601127", "赛力斯")),
    "光伏": (("601012", "隆基绿能"), ("300776", "帝尔激光")),
    "有色": (("601899", "紫金矿业"), ("600111", "北方稀土")),
    "煤炭": (("601088", "中国神华"), ("600188", "兖矿能源")),
    "消费": (("600519", "贵州茅台"), ("603719", "良品铺子")),
    "酒": (("600519", "贵州茅台"), ("600702", "舍得酒业")),
    "医药": (("600276", "恒瑞医药"), ("603259", "药明康德")),
    "证券": (("600030", "中信证券"), ("300059", "东方财富")),
    "银行": (("600036", "招商银行"), ("000001", "平安银行")),
    "军工": (("600760", "中航沈飞"), ("600316", "洪都航空")),
    "游戏": (("002555", "三七互娱"), ("300418", "昆仑万维")),
}

_PATH_CACHE = {}       # (code, kind, scale) → (ts, (days, per, vals, live))
_PATH_TTL = 120
_SEC_CACHE = {}        # date → {板块名: {slot: pct}}
_SEC_LOCK = threading.Lock()


def _paths(code, kind, scale=30):
    key = (str(code), str(kind), int(scale))
    now = _time.time()
    hit = _PATH_CACHE.get(key)
    if hit and now - hit[0] < _PATH_TTL:
        return hit[1]
    v = _sa()._load_paths(code, scale, kind)
    _PATH_CACHE[key] = (now, v)
    return v


def _sector_snapshot(date):
    """某日主流板块 ETF 的 30 分钟分时涨跌幅 {板块名: {slot: pct}}（并发拉取）"""
    with _SEC_LOCK:
        if date in _SEC_CACHE:
            return _SEC_CACHE[date]

    def one(item):
        code, nm = item
        try:
            _days, _per, vals, _live = _sa()._load_paths(code, 30, "etf")
        except Exception:
            return None
        sv = vals.get(date)
        return (nm, sv) if sv else None

    out = {}
    try:
        with ThreadPoolExecutor(max_workers=6) as ex:
            for r in ex.map(one, _SEC_ETFS):
                if r:
                    out[r[0]] = r[1]
    except Exception:
        pass
    with _SEC_LOCK:
        _SEC_CACHE[date] = out
    return out


def _stock_snapshot(date, pairs):
    """一批个股（龙头/妖股）在某日的 30 分钟分时涨跌幅 {code: (名称, {slot: pct})}"""
    out = {}

    def one(item):
        code, nm = item
        try:
            _days, _per, vals, _live = _paths(code, "stock")
        except Exception:
            return (code, nm, {})
        return (code, nm, vals.get(date) or {})

    try:
        with ThreadPoolExecutor(max_workers=6) as ex:
            for code, nm, sv in ex.map(one, pairs):
                out[code] = (nm, sv)
    except Exception:
        pass
    return out


# ══════════════════════════════════════════════════════════════
# 买卖信号 → 油门（0=清仓/刹车，100=满油）
# ══════════════════════════════════════════════════════════════
def _throttle_path(res):
    """沿当日各时段累加油门：▲买 +18 / ▼卖 -24 / 类比均线斜率 ±5"""
    sig = {}
    for it in (res.get("signals") or []):
        try:
            sig[it[0]] = it[1]
        except Exception:
            continue
    mp = res.get("mean_path") or {}
    cur, prev = 50.0, None
    out = {}
    for s in _SLOTS:
        v = mp.get(s)
        if sig.get(s) == "买":
            cur += 18
        elif sig.get(s) == "卖":
            cur -= 24
        elif v is not None and prev is not None:
            cur += max(-5.0, min(5.0, (v - prev) * 3.0))
        cur = max(0.0, min(100.0, cur))
        out[s] = cur
        if v is not None:
            prev = v
    return out


def _action_of(res, slot, thr):
    """当前时刻 → (动作, 文案, 颜色)"""
    sig = {}
    for it in (res.get("signals") or []):
        try:
            sig[it[0]] = it[1]
        except Exception:
            continue
    a = sig.get(slot)
    if thr <= 6:
        return ("清仓", "清仓 → 进服务区：咖啡 ☕ 雪茄 🚬 美食 🍖 安排起来",
                C_CYAN)
    if a == "买":
        return ("买", "买点 → 加大油门 🏎 上穿类比均线：加仓 / 进攻", C_RED)
    if a == "卖":
        return ("卖", "卖点 → 踩刹车 🛑 下穿类比均线：减仓 / 落袋", C_GREEN)
    return ("巡航", "匀速巡航 · 油门保持，等下一个买卖信号", C_GOLD)


def _val_at(sv, slot):
    """某时刻的板块涨跌幅：精确命中，否则向前找最近的已完成时段"""
    if not sv:
        return None
    if slot in sv:
        return sv[slot]
    if slot not in _SLOTS:
        return None
    for k in range(_SLOTS.index(slot), -1, -1):
        if _SLOTS[k] in sv:
            return sv[_SLOTS[k]]
    return None


# ══════════════════════════════════════════════════════════════
# PIL 逐帧（录像 / 表情包，不截屏）
# ══════════════════════════════════════════════════════════════
def _pil_frame(res, slot, th, thr, fs=13, emoji=False):
    from PIL import Image, ImageDraw
    tv = res.get("tvals") or {}
    mp = res.get("mean_path") or {}
    act, msg, col = _action_of(res, slot, thr)
    chg = tv.get(slot)
    day = str(res.get("today", ""))
    chg_txt = (f"{chg:+.2f}%" if chg is not None else "—")

    if emoji:
        W = H = 260
        img = Image.new("RGB", (W, H), th["bg"])
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle([8, 8, W - 8, H - 8], radius=20,
                             fill=th["panel"], outline=col, width=3)
        dr.text((W / 2, 48), act, font=_pil_font(28), fill=col, anchor="mm")
        dr.text((W / 2, 112), f"{thr:.0f}%", font=_pil_font(48), fill=col,
                anchor="mm")
        dr.text((W / 2, 152), f"油门 · 涨跌 {chg_txt}", font=_pil_font(14),
                fill=th["dim"], anchor="mm")
        dr.text((W / 2, 184), f"{day}  {slot}", font=_pil_font(14),
                fill=th["fg"], anchor="mm")
        dr.text((W / 2, 214),
                ("服务区：咖啡 · 雪茄 · 美食" if thr <= 6 else msg[:14]),
                font=_pil_font(12), fill=(C_CYAN if thr <= 6 else th["dim"]),
                anchor="mm")
        return img

    W, H = 1020, 640
    img = Image.new("RGB", (W, H), th["panel"])
    dr = ImageDraw.Draw(img)
    # 远山
    dr.polygon([(0, H * .60), (W * .14, H * .30), (W * .28, H * .52),
                (W * .44, H * .22), (W * .62, H * .50), (W * .80, H * .30),
                (W, H * .55), (W, H), (0, H)], fill=th["hill"])
    dr.polygon([(0, H * .76), (W * .20, H * .54), (W * .40, H * .74),
                (W * .58, H * .50), (W * .78, H * .72), (W, H * .58),
                (W, H), (0, H)], fill=th["hill2"])
    # 分时路径
    vals = [v for v in list(tv.values()) + list(mp.values())
            if v is not None] or [0.0, 1.0]
    vmin, vmax = min(vals), max(vals)
    if vmax - vmin < 0.3:
        mid = (vmin + vmax) / 2
        vmin, vmax = mid - 0.5, mid + 0.5
    x0, x1 = 62, W - 258
    y0, y1 = 140, H - 170

    def P(i, v):
        return (x0 + (x1 - x0) * i / max(1, len(_SLOTS) - 1),
                y1 - (v - vmin) / (vmax - vmin) * (y1 - y0))

    ml = [P(i, mp[s]) for i, s in enumerate(_SLOTS)
          if mp.get(s) is not None]
    if len(ml) > 1:
        dr.line(ml, fill=C_ORANGE, width=3, joint="curve")
    tl = [P(i, tv[s]) for i, s in enumerate(_SLOTS)
          if tv.get(s) is not None]
    if len(tl) > 1:
        dr.line(tl, fill=C_RED, width=5, joint="curve")
    for it in (res.get("signals") or []):
        try:
            s, a = it[0], it[1]
        except Exception:
            continue
        if s in _SLOTS and s in tv:
            x, y = P(_SLOTS.index(s), tv[s])
            dr.ellipse([x - 8, y - 8, x + 8, y + 8],
                       fill=(C_RED if a == "买" else C_GREEN))
            dr.text((x, y - 18), a, font=_pil_font(13), fill=th["fg"],
                    anchor="mm")
    if slot in tv:
        x, y = P(_SLOTS.index(slot), tv[slot])
        dr.ellipse([x - 12, y - 12, x + 12, y + 12], fill=col,
                   outline=th["fg"], width=2)
    # 方向盘
    cx, cy, R = W - 150, H * 0.42, 56
    off = (thr - 50) / 50.0 * 118.0
    dr.arc([cx - R - 16, cy - R - 16, cx + R + 16, cy + R + 16], 135, 45,
           fill=th["dim"], width=9)
    dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline=th["fg"], width=7)
    for a in (90, 210, 330):
        rad = math.radians(a + off)
        dr.line([(cx, cy), (cx + R * math.cos(rad), cy - R * math.sin(rad))],
                fill=th["fg"], width=6)
    dr.text((cx, cy + 2), f"{thr:.0f}%", font=_pil_font(18), fill=col,
            anchor="mm")
    dr.text((cx, cy + R + 30), "左打满=清仓/刹车　右打满=满油",
            font=_pil_font(12), fill=th["dim"], anchor="mm")
    # 油门条
    dr.rounded_rectangle([62, H - 98, 382, H - 64], radius=16,
                         fill=th["grid"])
    if thr > 0:
        dr.rounded_rectangle([62, H - 98, 62 + 320 * thr / 100.0, H - 64],
                             radius=16, fill=col)
    dr.text((62, H - 112), f"油门 {thr:.0f}%", font=_pil_font(15),
            fill=th["fg"], anchor="lm")
    # 顶部文字
    dr.text((W / 2, 30), f"{day}  {slot}  ·  {act}", font=_pil_font(21),
            fill=col, anchor="mm")
    dr.text((W / 2, 64), msg, font=_pil_font(15), fill=th["dim"],
            anchor="mm")
    if thr <= 6:
        dr.rounded_rectangle([W - 296, 96, W - 34, 178], radius=12,
                             fill=th["card"], outline=C_CYAN, width=2)
        dr.text((W - 165, 120), "服务区", font=_pil_font(17), fill=C_CYAN,
                anchor="mm")
        dr.text((W - 165, 150), "咖啡 · 雪茄 · 美食", font=_pil_font(14),
                fill=th["fg"], anchor="mm")
    dr.text((18, H - 24), f"涨跌 {chg_txt}　油门 {thr:.0f}%　{act}",
            font=_pil_font(13), fill=th["dim"], anchor="lm")
    return img


# ══════════════════════════════════════════════════════════════
# 主窗口
# ══════════════════════════════════════════════════════════════
def open_index_wheel(parent, code="000001", name="上证指数", kind="index",
                     top_k=10, container=None, analysis_cb=None):
    """打开「指数走势方向盘」：驾驶舱 + 类比日分时图 + 历史回溯

    container: 传入 Frame 时嵌入该容器（方向盘总控台用），None 则新开 Toplevel
    analysis_cb: 分析文本回调（总控台底部解释框用）
    """
    code = str(code).zfill(6)
    s = {"th": 0, "fs": 13, "ph": 0.0, "slot": "15:00", "thr": {},
         "res": None, "sec": None, "sec_busy": None, "busy": False,
         "dates": [], "manual_scene": None, "scene_state": None,
         "scene_last": None, "hover": None, "drg": {}, "drg_busy": set(),
         "drg_boards": [], "drg_date": None}
    q = queue.Queue()

    embedded = container is not None
    top = container if embedded else tk.Toplevel(parent)
    if not embedded:
        top.title(f"🎡 指数走势方向盘 · {name}({code})")
        try:
            sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
            top.geometry(f"{min(1380, max(1100, int(sw * 0.92)))}x"
                         f"{min(980, max(800, int(sh * 0.9)))}")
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
    _w(tk.Label(bar, text=f"🎡 走势方向盘 · {name}"), "gold", 3, True).pack(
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

    btn_today = _w(tk.Button(bar, text="⏱ 今日", relief="flat",
                             font=("", 11, "bold"), padx=8), "btn")
    btn_today.pack(side=tk.RIGHT, padx=(12, 2), pady=6)
    btn_cal = _w(tk.Button(bar, text="📅 历史回溯", relief="flat",
                           font=("", 11, "bold"), padx=10), "btn")
    btn_cal.pack(side=tk.RIGHT, padx=2, pady=6)
    btn_next = _w(tk.Button(bar, text="次日 ▶", relief="flat",
                            font=("", 11, "bold"), padx=8), "btn")
    btn_next.pack(side=tk.RIGHT, padx=2, pady=6)
    btn_prev = _w(tk.Button(bar, text="◀ 前一日", relief="flat",
                            font=("", 11, "bold"), padx=8), "btn")
    btn_prev.pack(side=tk.RIGHT, padx=2, pady=6)

    # ── KPI ──
    kpi = _w(tk.Frame(top), "bg")
    kpi.pack(fill=tk.X, padx=8, pady=(0, 2))
    cells = {}
    for key, title in (("date", "日期"), ("price", "价格"),
                       ("chg", "当时涨跌"), ("action", "油门 / 信号"),
                       ("match", "类比匹配"), ("sector", "主流板块")):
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
    scene_vals = ["自动（按油门/情绪）"] + list(getattr(_CS, "SCENES", []) or [])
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

    # ── 驾驶舱 + 右侧方向盘 / 板块 ──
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
    wheel_cv = _w(tk.Canvas(side, width=258, height=204,
                            highlightthickness=0), "panel")
    wheel_cv.pack(fill=tk.X)
    sector_cv = _w(tk.Canvas(side, width=258, height=200,
                             highlightthickness=0), "panel")
    sector_cv.pack(fill=tk.X, pady=(6, 0))

    chart_fr = _w(tk.Frame(body), "bg")
    chart_fr.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
    # 右下角：主流板块龙头 / 妖股 —— 鼠标在分时图上移动即显示当时涨跌幅
    dragon_cv = _w(tk.Canvas(body, width=258, height=170,
                             highlightthickness=0), "panel")
    dragon_cv.grid(row=1, column=1, sticky="nsew", padx=(8, 0), pady=(6, 0))

    fig = ax = mcv = None
    if Figure is not None:
        try:
            fig = Figure(figsize=(11.6, 3.2), dpi=100)
            mcv = FigureCanvasTkAgg(fig, master=chart_fr)
            mcv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            ax = fig.add_subplot(111)
            fig.subplots_adjust(left=0.055, right=0.995, top=0.86,
                                bottom=0.20)
        except Exception:
            fig = ax = mcv = None
    if fig is None:
        _w(tk.Label(chart_fr, text="（matplotlib 不可用，无法绘制分时类比图）"),
           "dim", 0).pack(pady=20)

    lb_hint = _w(tk.Label(top, text="⏳ 正在加载分时类比…"), "gold", 2, True,
                 bg="bg")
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
    # 驾驶舱（场景背景 + 分时路 + 车辆 + 油门 / 服务区）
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
        """静态层：场景背景 / 分时路（=分时类比曲线）/ 买卖点 / 油门 / 服务区"""
        t = THEMES[s["th"]]
        c = cockpit_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 760)
        h = max(c.winfo_height(), 280)
        res = s.get("res")
        if not res:
            c.create_text(w / 2, h / 2, text="⏳ 正在加载分时类比数据…",
                          fill=t["dim"], font=("", max(10, s["fs"])))
            return
        slot = s["slot"]
        thr = s["thr"].get(slot, 50.0)
        act, msg, col = _action_of(res, slot, thr)
        tv = res.get("tvals") or {}
        mp = res.get("mean_path") or {}
        chg = tv.get(slot)
        up = (chg or 0) >= 0

        # 背景场景：按油门大小映射情绪周期（清仓=冰点雪原，满油=过热火山）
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
            c.create_polygon(0, h * 0.60, w * 0.14, h * 0.30, w * 0.28,
                             h * 0.52, w * 0.44, h * 0.22, w * 0.62,
                             h * 0.50, w * 0.80, h * 0.30, w, h * 0.55,
                             w, h, 0, h, fill=t["hill"], outline="")
            c.create_polygon(0, h * 0.78, w * 0.20, h * 0.54, w * 0.40,
                             h * 0.74, w * 0.58, h * 0.50, w * 0.78,
                             h * 0.72, w, h * 0.58, w, h, 0, h,
                             fill=t["hill2"], outline="")

        # 分时路坐标
        vals = [v for v in list(tv.values()) + list(mp.values())
                if v is not None] or [0.0, 1.0]
        vmin, vmax = min(vals), max(vals)
        if vmax - vmin < 0.3:
            mid = (vmin + vmax) / 2
            vmin, vmax = mid - 0.5, mid + 0.5
        x0, x1 = 48, w - 208
        y0, y1 = h * 0.28, h * 0.70

        def px(i):
            return x0 + (x1 - x0) * i / max(1, len(_SLOTS) - 1)

        def py(v):
            return y1 - (v - vmin) / (vmax - vmin) * (y1 - y0)

        act_pts = [(px(i), py(tv[x])) for i, x in enumerate(_SLOTS)
                   if tv.get(x) is not None]
        mean_pts = [(px(i), py(mp[x])) for i, x in enumerate(_SLOTS)
                    if mp.get(x) is not None]
        if len(act_pts) > 1:
            flat = [v for p in act_pts for v in p]
            c.create_line(*flat, width=22, fill=t["edge"], capstyle="round",
                          joinstyle="round")
            c.create_line(*flat, width=13, fill=t["asphalt"],
                          capstyle="round", joinstyle="round")
        if len(mean_pts) > 1:
            flat = [v for p in mean_pts for v in p]
            c.create_line(*flat, width=2.2, fill=C_ORANGE, dash=(6, 4),
                          smooth=True)

        # 买卖点
        sig = {}
        for it in (res.get("signals") or []):
            try:
                sig[it[0]] = it[1]
            except Exception:
                continue
        for s_, a in sig.items():
            if s_ not in _SLOTS or s_ not in tv:
                continue
            i = _SLOTS.index(s_)
            x, y = px(i), py(tv[s_])
            buy = (a == "买")
            cc = C_RED if buy else C_GREEN
            sy = -1 if buy else 1
            c.create_polygon(x, y + 12 * sy, x - 7, y + 22 * sy,
                             x + 7, y + 22 * sy, fill=cc, outline="")
            _text_chip(c, x, y + 34 * sy, ("油门 ▲" if buy else "刹车 ▼"),
                       cc, ("", max(8, s["fs"] - 3), "bold"))
            c.create_line(x, y, x, y + 12 * sy, fill=cc, width=2)

        # 选中时刻竖线
        si = _SLOTS.index(slot) if slot in _SLOTS else len(_SLOTS) - 1
        c.create_line(px(si), y0 - 16, px(si), y1 + 16, fill=C_GOLD,
                      width=1.4, dash=(4, 4))

        # 左上角：状态
        c.create_text(14, 16, anchor="nw", fill=t["gold"],
                      text=f"{'🟢 多头' if up else '🔴 空头'} · {slot} · {act}",
                      font=("", max(10, s["fs"] + 1), "bold"))
        c.create_text(14, 40, anchor="nw", fill=t["dim"],
                      text=f"涨跌 {chg:+.2f}%" if chg is not None else "涨跌 —",
                      font=("", max(9, s["fs"] - 2)))

        # 中央横幅
        tid = c.create_text(w / 2, 14, text=msg, anchor="n", fill=col,
                            font=("", max(9, s["fs"] - 1), "bold"))
        try:
            bb = c.bbox(tid)
            if bb:
                rid = c.create_rectangle(bb[0] - 10, bb[1] - 5, bb[2] + 10,
                                         bb[3] + 5, fill=t["panel"],
                                         outline=col, width=1.4)
                c.tag_lower(rid, tid)
        except Exception:
            pass

        # 油门 / 刹车 条
        gx, gy, gw, gh = 48, h - 52, 220, 18
        c.create_rectangle(gx - 1, gy - 1, gx + gw + 1, gy + gh + 1,
                           fill=t["grid"], outline="")
        c.create_rectangle(gx, gy, gx + gw, gy + gh, fill=t["grid"],
                           outline="")
        if thr > 0:
            c.create_rectangle(gx, gy, gx + gw * thr / 100.0, gy + gh,
                               fill=col, outline="")
        c.create_text(gx, gy - 12, anchor="w", fill=t["fg"],
                      text=f"油门 {thr:.0f}%",
                      font=("", max(9, s["fs"] - 1), "bold"))
        c.create_text(gx + gw, gy - 12, anchor="e",
                      fill=(C_GREEN if act == "卖" else col),
                      text=("刹车" if act == "卖" else
                            ("清仓" if act == "清仓" else "加速")),
                      font=("", max(9, s["fs"] - 1), "bold"))
        # 刻度
        for k in range(11):
            xx = gx + gw * k / 10.0
            c.create_line(xx, gy + gh + 2, xx, gy + gh + 6,
                          fill=t["dim"])

        # 服务区（清仓时出现）
        if thr <= 6:
            bx, by = w - 200, h * 0.22
            c.create_rectangle(bx, by, bx + 176, by + 108, fill=t["card"],
                               outline=C_CYAN, width=2)
            c.create_text(bx + 88, by + 20, text="🅿 服务区", fill=C_CYAN,
                          font=("", max(11, s["fs"]), "bold"))
            c.create_text(bx + 88, by + 46, text="☕ 咖啡　🚬 雪茄",
                          fill=t["fg"], font=("", max(9, s["fs"] - 2)))
            c.create_text(bx + 88, by + 68, text="🍖 美食　🛋 躺平",
                          fill=t["fg"], font=("", max(9, s["fs"] - 2)))
            c.create_text(bx + 88, by + 90, text="已清仓 · 不必追",
                          fill=t["dim"], font=("", max(8, s["fs"] - 3)))

        s["geo"] = {"w": w, "h": h, "x0": x0, "x1": x1, "y0": y0,
                    "y1": y1, "px": px, "py": py, "tv": tv, "thr": thr,
                    "act": act, "col": col, "si": si, "chg": chg}
        _draw_cockpit_dyn()

    def _draw_cockpit_dyn():
        """动态层：车轮浮动 / 车道线流动 / 买卖脉冲"""
        g = s.get("geo")
        if not g:
            return
        t = THEMES[s["th"]]
        c = cockpit_cv
        try:
            c.delete("dyn")
        except Exception:
            return
        tv, si = g["tv"], g["si"]
        slot = _SLOTS[si] if si < len(_SLOTS) else _SLOTS[-1]
        ph = s.get("ph", 0.0) % 1.0
        if slot in tv:
            x, y = g["px"](si), g["py"](tv[slot])
            y2 = g["py"](tv.get(_SLOTS[si + 1], tv[slot])) \
                if si + 1 < len(_SLOTS) else y
            ang = math.atan2(y2 - y, g["px"](si + 1) - g["px"](si))
            y += 1.6 * math.sin(ph * 2 * math.pi)
            _draw_car(c, x, y, ang, g["col"], t["fg"], tags="dyn")
            _text_chip(c, x, (y - 32) if y > 52 else (y + 30),
                       f"油门 {g['thr']:.0f}%", g["col"],
                       ("", max(9, s["fs"]), "bold"), tags="dyn")
        # 买卖脉冲
        if g["act"] in ("买", "卖"):
            x, y = g["px"](si), g["py"](tv.get(slot, 0))
            rr = 10 + ph * 26
            c.create_oval(x - rr, y - rr, x + rr, y + rr, outline=g["col"],
                          width=2, tags="dyn")

    # ══════════════════════════════════════════════════════════
    # 方向盘（左打满 = 清仓 / 刹车，右打满 = 满油）
    # ══════════════════════════════════════════════════════════
    def _draw_wheel():
        t = THEMES[s["th"]]
        c = wheel_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 258)
        h = max(c.winfo_height(), 204)
        cx, cy, R = w / 2, h / 2 - 8, min(58, h * 0.30)
        thr = s["thr"].get(s["slot"], 50.0)
        act, _msg, col = _action_of(s.get("res") or {}, s["slot"], thr)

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
        c.create_text(cx, h - 26, text="左打满 = 清仓 / 刹车",
                      fill=t["dim"], font=("", max(8, s["fs"] - 3)))
        c.create_text(cx, h - 10, text="右打满 = 加大油门",
                      fill=t["dim"], font=("", max(8, s["fs"] - 3)))
        c.create_text(10, 12, anchor="nw", text=act, fill=col,
                      font=("", max(9, s["fs"] - 1), "bold"))

    # ══════════════════════════════════════════════════════════
    # 当时主流板块（短时涨跌）
    # ══════════════════════════════════════════════════════════
    def _sector_rows():
        snap = s.get("sec") or {}
        slot = s["slot"]
        rows = []
        for nm, sv in snap.items():
            v = _val_at(sv, slot)
            if v is not None:
                rows.append((nm, v))
        rows.sort(key=lambda x: -x[1])
        return rows

    def _draw_sector():
        t = THEMES[s["th"]]
        c = sector_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 258)
        h = max(c.winfo_height(), 200)
        c.create_text(10, 8, anchor="nw",
                      text=f"🧭 当时主流板块 · {s['slot']}（前 8）",
                      fill=t["gold"],
                      font=("", max(9, s["fs"] - 1), "bold"))
        rows = _sector_rows()
        if not rows:
            txt = ("⏳ 板块数据加载中…" if s.get("sec") is None
                   else "（该日无板块分时数据）")
            c.create_text(w / 2, h / 2, text=txt, fill=t["dim"],
                          font=("", max(8, s["fs"] - 2)))
            return
        y = 32
        step = max(15, min(21, int((h - 42) / 8)))
        for nm, v in rows[:8]:
            cc = C_RED if v > 0 else (C_GREEN if v < 0 else t["dim"])
            bar_w = min(52, abs(v) * 16)
            c.create_text(10, y, anchor="w", text=nm, fill=t["fg"],
                          font=("", max(8, s["fs"] - 2)))
            bx = w - 78
            c.create_rectangle(bx, y - 4, bx + 52, y + 4,
                               fill=t["grid"], outline="")
            if bar_w > 0:
                if v > 0:
                    c.create_rectangle(bx, y - 4, bx + bar_w, y + 4,
                                       fill=cc, outline="")
                else:
                    c.create_rectangle(bx + 52 - bar_w, y - 4, bx + 52,
                                       y + 4, fill=cc, outline="")
            c.create_text(w - 8, y, anchor="e", text=f"{v:+.2f}%", fill=cc,
                          font=("", max(8, s["fs"] - 2), "bold"))
            y += step

    # ══════════════════════════════════════════════════════════
    # 右下角：主流板块龙头 / 妖股（跟随鼠标在分时图上的位置）
    # ══════════════════════════════════════════════════════════
    def _draw_dragon():
        t = THEMES[s["th"]]
        c = dragon_cv
        c.delete("all")
        c.configure(bg=t["panel"])
        w = max(c.winfo_width(), 258)
        h = max(c.winfo_height(), 150)
        date = (s.get("res") or {}).get("today")
        hover = s.get("hover")
        slot = hover or s["slot"]
        c.create_text(10, 8, anchor="nw",
                      text=f"🐲 龙头 / 妖股 · {slot}"
                           + ("（鼠标）" if hover else "（选中）"),
                      fill=t["gold"],
                      font=("", max(9, s["fs"] - 1), "bold"))
        boards = s.get("drg_boards") or []
        if not boards or not date:
            c.create_text(w / 2, h / 2, text="等待板块强弱 → 自动带出龙头/妖股",
                          fill=t["dim"], font=("", max(8, s["fs"] - 3)))
            return
        n = len(boards)
        bh = max(26.0, (h - 30.0) / max(1, n))
        for i, bd in enumerate(boards):
            pair = _DRAGONS.get(bd) or ()
            y0 = 30 + i * bh
            sec_v = _val_at((s.get("sec") or {}).get(bd) or {}, slot)
            c.create_text(10, y0, anchor="w", text=bd, fill=t["fg"],
                          font=("", max(8, s["fs"] - 2), "bold"))
            if sec_v is not None:
                cc = C_RED if sec_v > 0 else (C_GREEN if sec_v < 0 else t["dim"])
                c.create_text(w - 8, y0, anchor="e",
                              text=f"{sec_v:+.2f}%", fill=cc,
                              font=("", max(8, s["fs"] - 3), "bold"))
            x = 14
            y1 = y0 + min(17.0, bh * 0.55)
            for tag, (code, nm) in zip(("龙", "妖"), pair):
                rec = (s.get("drg") or {}).get((date, code))
                v = _val_at(rec[1], slot) if rec else None
                if v is None:
                    txt, cc = f"{tag} {nm} —", t["dim"]
                else:
                    cc = C_RED if v > 0 else (C_GREEN if v < 0 else t["dim"])
                    txt = f"{tag} {nm} {v:+.2f}%"
                c.create_text(x, y1, anchor="w", text=txt, fill=cc,
                              font=("", max(7, s["fs"] - 4)))
                x += w * 0.5

    def _refresh_dragons():
        """板块前 5 强 → 取其龙头 / 妖股分时（后台并发加载）"""
        rows = _sector_rows()
        boards = [nm for nm, _v in rows[:5] if nm in _DRAGONS]
        date = (s.get("res") or {}).get("today")
        if boards == s.get("drg_boards") and date == s.get("drg_date"):
            _draw_dragon()
            return
        s["drg_boards"] = boards
        s["drg_date"] = date
        _draw_dragon()
        if not date or not boards:
            return
        got = s.setdefault("drg", {})
        todo = []
        for bd in boards:
            for code, nm in _DRAGONS[bd]:
                if (date, code) not in got and (date, code) not in s.setdefault(
                        "drg_busy", set()):
                    s["drg_busy"].add((date, code))
                    todo.append((code, nm))
        if not todo:
            return

        def work():
            res = _stock_snapshot(date, todo)
            q.put(("drg", date, res))

        threading.Thread(target=work, daemon=True).start()

    # ══════════════════════════════════════════════════════════
    # 下方：类比日分时图（点击联动）
    # ══════════════════════════════════════════════════════════
    def _draw_chart():
        if ax is None:
            return
        t = THEMES[s["th"]]
        res = s.get("res")
        ax.clear()
        try:
            fig.patch.set_facecolor(t["bg"])
        except Exception:
            pass
        ax.set_facecolor(t["panel"])
        if not res:
            ax.text(0.5, 0.5, "正在加载分时类比…", ha="center", va="center",
                    color=t["dim"], transform=ax.transAxes)
            try:
                mcv.draw_idle()
            except Exception:
                pass
            return
        dark = (THEMES[s["th"]]["name"] == "深色")
        try:
            _sa().draw_analog_ax(
                ax, res,
                title=("④ 类比日分时图（灰=历史类比 / 橙=类比日均线 / "
                       "粉=当日实际）· 点任意时间点 → 方向盘 / 油门 / 板块联动"),
                dark=dark, fs=max(7, s["fs"] - 4))
        except Exception:
            import traceback
            traceback.print_exc()
        # 选中时刻高亮 + 油门标注
        if s["slot"] in _SLOTS:
            i = _SLOTS.index(s["slot"])
            ax.axvspan(i - 0.45, i + 0.45, color=C_GOLD, alpha=0.20,
                       zorder=1)
            ax.axvline(i, color=C_GOLD, lw=1.2, alpha=0.9, zorder=6)
            thr = s["thr"].get(s["slot"], 50.0)
            ax.annotate(f"{s['slot']} · 油门 {thr:.0f}%",
                        xy=(i, 1.0), xycoords=("data", "axes fraction"),
                        ha="center", va="bottom",
                        fontsize=max(7, s["fs"] - 3), color=C_GOLD,
                        fontweight="bold", zorder=9,
                        bbox=dict(boxstyle="round,pad=0.2", fc=t["card"],
                                  ec=C_GOLD, alpha=0.9))
        for sp in ax.spines.values():
            sp.set_color(t["grid"])
        ax.tick_params(colors=t["dim"], labelsize=max(7, s["fs"] - 5))
        try:
            mcv.draw_idle()
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # KPI / 提示
    # ══════════════════════════════════════════════════════════
    def _update_labels():
        t = THEMES[s["th"]]
        res = s.get("res") or {}
        slot = s["slot"]
        thr = s["thr"].get(slot, 50.0)
        act, msg, col = _action_of(res, slot, thr)
        tv = res.get("tvals") or {}
        chg = tv.get(slot)
        rows = _sector_rows()
        cells["date"].config(text=str(res.get("today") or "—"), fg=t["fg"])
        cells["price"].config(
            text=(f"{_f(res.get('price')):.2f}"
                  if res.get("price") is not None else "—"), fg=t["fg"])
        cells["chg"].config(
            text=(f"{chg:+.2f}%" if chg is not None else "—"),
            fg=(C_RED if (chg or 0) > 0 else
                C_GREEN if (chg or 0) < 0 else t["dim"]))
        cells["action"].config(text=f"{act} · 油门 {thr:.0f}%", fg=col)
        cells["match"].config(
            text=(f"{res.get('match')}%" if res.get("match") is not None
                  else "—"), fg=t["gold"])
        cells["sector"].config(
            text=(f"{rows[0][0]} {rows[0][1]:+.2f}%" if rows else "加载中…"),
            fg=(C_RED if rows and rows[0][1] > 0 else
                C_GREEN if rows else t["dim"]))
        _hint(f"{res.get('today', '')} {slot} · {act}：{msg}"
              f"　｜　类比匹配 {res.get('match', '—')}%"
              f"　｜　猜高 {res.get('pred_hi_slot') or '—'}"
              f" / 猜低 {res.get('pred_lo_slot') or '—'}"
              f"　｜　{len(res.get('analogs') or [])} 条类比路径"
              + (f"　｜　板块 " + " / ".join(
                  f"{nm}{v:+.1f}%" for nm, v in rows[:2]) if rows else ""))
        if analysis_cb:
            try:
                analysis_cb({
                    "title": f"🎡 指数走势方向盘 · {name}",
                    "date": str(res.get("today") or ""),
                    "kpis": [("当时时刻", slot),
                             ("当时涨跌",
                              (f"{chg:+.2f}%" if chg is not None else "—")),
                             ("信号", act),
                             ("油门", f"{thr:.0f}%"),
                             ("类比匹配",
                              (f"{res.get('match')}%"
                               if res.get("match") is not None else "—")),
                             ("猜高 / 猜低",
                              f"{res.get('pred_hi_slot') or '—'} / "
                              f"{res.get('pred_lo_slot') or '—'}"),
                             ("主流板块",
                              ("、".join(f"{nm}{v:+.1f}%" for nm, v in rows[:2])
                               or "—"))],
                    "conclusion": msg,
                    "facts": {"slot": slot, "act": act, "thr": thr,
                              "chg": chg, "match": res.get("match"),
                              "hi": res.get("pred_hi_slot"),
                              "lo": res.get("pred_lo_slot"),
                              "boards": [nm for nm, _v in rows[:3]]},
                })
            except Exception:
                pass

    # ══════════════════════════════════════════════════════════
    # 选中 / 刷新
    # ══════════════════════════════════════════════════════════
    def _redraw():
        try:
            _draw_cockpit()
            _draw_wheel()
            _draw_sector()
            _draw_chart()
            _update_labels()
            _refresh_dragons()
        except Exception:
            import traceback
            traceback.print_exc()

    def _select_slot(slot):
        if slot not in _SLOTS:
            return
        s["slot"] = slot
        _draw_cockpit()
        _draw_wheel()
        _draw_sector()
        _draw_chart()
        _update_labels()
        _refresh_dragons()

    def _select_index(i):
        i = max(0, min(len(_SLOTS) - 1, int(i)))
        _select_slot(_SLOTS[i])

    # ══════════════════════════════════════════════════════════
    # 数据加载
    # ══════════════════════════════════════════════════════════
    def _load(date=None):
        if s["busy"]:
            return
        s["busy"] = True
        _hint(f"⏳ 正在加载 {date or '今日'} 的分时类比…")
        try:
            btn_prev.config(state="disabled")
            btn_next.config(state="disabled")
        except Exception:
            pass

        def work():
            try:
                days, per, vals, live = _paths(code, kind)
                res = _sa()._analog_from_paths(days, per, vals, top_k,
                                               live=live, today=date)
                today = res.get("today")
                # 可回溯的日期全集（不受当前选中日截断，前后翻日要用全量）
                ds = [d for d in days if d in vals]
                try:
                    closes = per.get(today, {}).get("close") or {}
                    if closes:
                        lt = sorted(closes)[-1]
                        res["price"] = closes.get(lt)
                    if today in ds and ds.index(today) >= 1:
                        pv = per.get(ds[ds.index(today) - 1],
                                     {}).get("close") or {}
                        res["prev_close"] = pv.get("15:00")
                except Exception:
                    pass
                q.put(("res", res, ds))
            except Exception as e:                    # noqa: BLE001
                q.put(("err", f"{type(e).__name__}: {str(e)[:160]}", None))

        threading.Thread(target=work, daemon=True).start()

    def _load_sectors(date):
        if not date:
            return
        if date in _SEC_CACHE:
            s["sec"] = _SEC_CACHE[date]
            s["sec_busy"] = None
            return
        if s.get("sec_busy") == date:
            return
        s["sec_busy"] = date
        s["sec"] = None

        def work():
            try:
                snap = _sector_snapshot(date)
            except Exception:
                snap = {}
            q.put(("sec", date, snap))

        threading.Thread(target=work, daemon=True).start()

    def _poll():
        try:
            if not top.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                key, obj, extra = q.get_nowait()
                if key == "res":
                    s["res"] = obj
                    s["dates"] = extra or []
                    s["thr"] = _throttle_path(obj)
                    done = obj.get("done") or []
                    s["slot"] = (done[-1] if done else _SLOTS[-1])
                    s["busy"] = False
                    s["sec"] = None
                    s["hover"] = None
                    try:
                        btn_prev.config(state="normal")
                        btn_next.config(state="normal")
                    except Exception:
                        pass
                    _redraw()
                    _load_sectors(obj.get("today"))
                elif key == "sec":
                    if obj == (s.get("res") or {}).get("today"):
                        s["sec"] = extra
                        s["sec_busy"] = None
                        _draw_sector()
                        _update_labels()
                        _refresh_dragons()
                elif key == "drg":
                    date_ = obj
                    for code, (nm, sv) in (extra or {}).items():
                        s.setdefault("drg", {})[(date_, code)] = (nm, sv)
                        s.setdefault("drg_busy", set()).discard((date_, code))
                    if date_ == (s.get("res") or {}).get("today"):
                        _draw_dragon()
                elif key == "err":
                    s["busy"] = False
                    try:
                        btn_prev.config(state="normal")
                        btn_next.config(state="normal")
                    except Exception:
                        pass
                    _hint(f"⚠ 加载失败：{obj}")
                    _draw_cockpit()
                    _draw_chart()
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            top.after(120, _poll)
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════
    # 日期切换（前一日 / 次日 / 今日 / 日历）
    # ══════════════════════════════════════════════════════════
    def _cur_date():
        return str((s.get("res") or {}).get("today") or "")[:10]

    def _step_date(step):
        ds = s.get("dates") or []
        if not ds:
            return
        cur = _cur_date()
        if cur in ds:
            i = ds.index(cur) + step
        else:
            i = len(ds) - 1
        i = max(0, min(len(ds) - 1, i))
        if ds[i] != cur:
            _load(ds[i])

    def _cal_refresh():
        cal = s.get("cal")
        try:
            if cal is not None and cal.winfo_exists():
                cal._render()
        except Exception:
            pass

    def _open_calendar():
        cal = s.get("cal")
        try:
            if cal is not None and cal.winfo_exists():
                cal.lift()
                cal.focus_force()
                return
        except Exception:
            pass
        t = THEMES[s["th"]]
        cal = tk.Toplevel(top)
        s["cal"] = cal
        cal.title("📅 历史回溯 · 点日期打开当日分时类比")
        cal.configure(bg=t["bg"])
        cal.geometry("340x360")
        try:
            cal.transient(top)
        except Exception:
            pass
        today = _dt.date.today()
        st = {"y": today.year, "m": today.month}

        head = tk.Frame(cal, bg=t["panel"])
        head.pack(fill=tk.X, padx=6, pady=(6, 2))
        lbm = tk.Label(head, text="", bg=t["panel"], fg=t["fg"],
                       font=("", 12, "bold"))
        lbm.pack(side=tk.LEFT, expand=True)
        grid = tk.Frame(cal, bg=t["bg"])
        grid.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

        def _shift(dm):
            m = st["m"] + dm
            y = st["y"]
            if m < 1:
                m, y = 12, y - 1
            elif m > 12:
                m, y = 1, y + 1
            st["y"], st["m"] = y, m
            _render()

        def _render():
            lbm.config(text=f"{st['y']} 年 {st['m']} 月")
            for wd in list(grid.winfo_children()):
                wd.destroy()
            for i, wdn in enumerate("一二三四五六日"):
                tk.Label(grid, text=wdn, bg=t["bg"], fg=t["dim"],
                         font=("", 9)).grid(row=0, column=i, padx=1, pady=1)
            first = _dt.date(st["y"], st["m"], 1)
            import calendar as _cal
            ndays = _cal.monthrange(st["y"], st["m"])[1]
            lead = (first.weekday())              # 周一=0
            avail = set(s.get("dates") or [])
            for d in range(1, ndays + 1):
                day = _dt.date(st["y"], st["m"], d)
                ds = day.strftime("%Y-%m-%d")
                r0 = lead + d - 1
                r, cc = r0 // 7 + 1, r0 % 7
                has = ds in avail
                cur = ds == _cur_date()
                bg = (C_GOLD if cur else
                      (t["card"] if has else t["bg"]))
                fg = (t["fg"] if has else t["dim"])
                b = tk.Button(grid, text=str(d), width=3, relief="flat",
                              bg=bg, fg=fg,
                              activebackground=t["panel"],
                              font=("", 9, "bold" if has else "normal"),
                              cursor=("hand2" if has else "arrow"),
                              command=(lambda x=ds: (_load(x),
                                                     cal.destroy())))
                b.grid(row=r, column=cc, padx=1, pady=1, sticky="nsew")
                if not has:
                    b.config(state="disabled", disabledforeground=t["dim"])
            for i in range(7):
                grid.columnconfigure(i, weight=1)
            tip = tk.Label(cal, bg=t["bg"], fg=t["dim"], font=("", 9),
                           text="亮色 / 高亮 = 有分时数据的交易日，点击即回溯")
            tip.pack(fill=tk.X, padx=8, pady=(0, 6))

        cal._render = _render
        btn_l = tk.Button(head, text="◀", relief="flat", width=3,
                          command=lambda: _shift(-1), bg=t["panel"],
                          fg=t["fg"])
        btn_l.pack(side=tk.LEFT)
        btn_r = tk.Button(head, text="▶", relief="flat", width=3,
                          command=lambda: _shift(1), bg=t["panel"],
                          fg=t["fg"])
        btn_r.pack(side=tk.RIGHT)
        _render()

    # ══════════════════════════════════════════════════════════
    # 录像 / 表情包
    # ══════════════════════════════════════════════════════════
    def _share_dir():
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.isdir(desk):
            return desk
        d = os.path.join(os.path.expanduser("~"), "走势方向盘")
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            d = os.path.expanduser("~")
        return d

    def _export(kind):
        res = s.get("res")
        if not res:
            _hint("⚠ 还没有数据，稍后再试")
            return
        th = THEMES[s["th"]]
        fs = s["fs"]
        slot = s["slot"]
        i0 = _SLOTS.index(slot) if slot in _SLOTS else len(_SLOTS) - 1
        ts = _dt.datetime.now().strftime("%H%M%S")
        day = str(res.get("today", "")).replace("-", "") or ts
        emoji = (kind == "emoji")
        path = os.path.join(_share_dir(),
                            (f"走势表情_{day}_{ts}.gif" if emoji
                             else f"走势驾驶_{day}_{ts}.gif"))
        _hint("⏳ 正在生成动画…（PIL 逐帧重绘，不截屏）")

        def work():
            err = ""
            try:
                if emoji:
                    th_ = s["thr"]
                    frames = [_pil_frame(res, _SLOTS[k], th,
                                         th_.get(_SLOTS[k], 50.0), fs, True)
                              for k in range(len(_SLOTS))]
                else:
                    th_ = s["thr"]
                    lo = max(0, i0 - 7)
                    frames = [_pil_frame(res, _SLOTS[k], th,
                                         th_.get(_SLOTS[k], 50.0), fs, False)
                              for k in range(lo, i0 + 1)]
                frames[0].save(path, save_all=True,
                               append_images=frames[1:],
                               duration=120 if emoji else 150, loop=0,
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
    btn_prev.config(command=lambda: _step_date(-1))
    btn_next.config(command=lambda: _step_date(1))
    btn_today.config(command=lambda: _load(None))
    btn_cal.config(command=_open_calendar)
    top.bind("<Left>", lambda _e: _select_index(
        (_SLOTS.index(s["slot"]) if s["slot"] in _SLOTS else 0) - 1))
    top.bind("<Right>", lambda _e: _select_index(
        (_SLOTS.index(s["slot"]) if s["slot"] in _SLOTS else 0) + 1))
    top.bind("<Prior>", lambda _e: _step_date(-1))
    top.bind("<Next>", lambda _e: _step_date(1))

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
        try:
            if ev.xdata is None:
                return
            _select_index(int(round(ev.xdata)))
        except Exception:
            pass

    def _on_chart_move(ev):
        """鼠标在分时图上移动 → 右下角龙头 / 妖股显示该时刻涨跌幅"""
        try:
            if ev.xdata is None:
                return
            i = int(round(ev.xdata))
            if not (0 <= i < len(_SLOTS)):
                return
            sl = _SLOTS[i]
            if sl != s.get("hover"):
                s["hover"] = sl
                _draw_dragon()
        except Exception:
            pass

    def _on_chart_leave(_ev=None):
        if s.get("hover") is not None:
            s["hover"] = None
            _draw_dragon()

    if mcv is not None:
        try:
            fig.canvas.mpl_connect("button_press_event", _on_chart_click)
            fig.canvas.mpl_connect("motion_notify_event", _on_chart_move)
            fig.canvas.mpl_connect("axes_leave_event", _on_chart_leave)
        except Exception:
            pass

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
            if s.get("cal") is not None and s["cal"].winfo_exists():
                s["cal"].destroy()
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
    sector_cv.bind("<Configure>", lambda _e: _draw_sector())
    dragon_cv.bind("<Configure>", lambda _e: _draw_dragon())

    _apply_theme()
    _apply_font()
    _draw_cockpit()
    _draw_wheel()
    _draw_sector()
    _draw_dragon()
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

    _load(None)
    try:
        top.after(120, _poll)
    except Exception:
        pass

    return top
