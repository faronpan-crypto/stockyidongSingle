"""🎡 图形方向盘 — 全市场驾驶舱的「开车」视图

点「🛰 全市场驾驶舱」页头的「🎡 方向盘」按钮后，在本 Tab 内叠加一层驾驶模拟：

  ① 圆形方向盘：左右 = 市场风格
       左：红利 / 消费 / 银行（价值防守）   右：科创 / 小票 / 半导体（成长进攻）
       轮毂显示 α（选股结构）/ β（跟指数趋势）
  ② 油门 / 刹车：油门 = 建议仓位（温度 13 档 + 当日事件），刹车 = 防守比例
  ③ 前方路况：资金多 = 高速公路，资金少 = 羊肠小道；
       情绪周期好 = 晴 / 暖阳，差 = 阴雨 / 雷暴 / 暴雪（复用情绪气候色调）；
       高潮 / 过热 = 前方悬崖警告，高潮后无量无涨 = 危险路牌，
       冰点 = 日出提示「别悲观，反弹常在附近」
  ④ 国家队 / 宽基托底提示：指数红盘 + 个股普跌 + 大金融护盘等启发式
  ⑤ 右上角：🎬 录制 / 💟 表情包 / 🕰 历史（日历选任意交易日）/ 🧪 模拟
       历史：有当日存档用存档（精确）；没有存档的日期（如 10 月某天、
       11 月某天）按指数 + 宽基日线接口推算温度、量能、风格与托底痕迹，
       并在界面明确标注「API 推算」与不可得字段（涨跌家数/分时/板块分化）

数据默认来自操盘计划当日存档快照 + 全量扫描结果；历史回看时才访问行情接口。
"""

from __future__ import annotations

import json
import math
import os
import queue
import re
import threading
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import ttk

import numpy as np

try:
    from ui import caopan_tabs as _ct
except ImportError:                                   # pragma: no cover
    from src.ui import caopan_tabs as _ct             # type: ignore

try:
    from ui import climate_scenes as _cs
except ImportError:                                   # pragma: no cover
    try:
        from src.ui import climate_scenes as _cs      # type: ignore
    except Exception:
        _cs = None

try:
    from ui import drive_music as _dm
except ImportError:                                   # pragma: no cover
    try:
        from src.ui import drive_music as _dm         # type: ignore
    except Exception:
        _dm = None

# ── 主题（与操盘计划保持一致）──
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

# 温度 → 建议仓位（与气候情绪 13 档表一致）
_POS_BY_STRENGTH = {1: 0, 2: 0, 3: 10, 4: 20, 5: 30, 6: 40, 7: 50,
                    8: 60, 9: 70, 10: 70, 11: 50, 12: 30, 13: 20}

# 风格关键词（兼容新浪行业 / 东财行业 / 同花顺概念三套命名）
_VALUE_KEYS = ("银行", "保险", "证券", "金融", "酿酒", "白酒", "食品", "商业百货",
               "酒店", "旅游", "家电", "煤炭", "电力", "供水", "燃气", "公用",
               "公路", "桥梁", "交通", "房地产", "钢铁", "水泥", "建材", "建筑",
               "石油", "港口", "航运", "农业", "农牧", "纺织", "服装", "造纸",
               "包装", "外贸", "开发区")
_GROW_KEYS = ("半导体", "电子", "元件", "光学", "通信", "软件", "计算机", "互联网",
              "游戏", "传媒", "光伏", "电池", "新能源", "能源金属", "汽车",
              "军工", "航天", "航空", "飞机", "船舶", "机械", "仪器仪表",
              "生物", "医疗", "制药", "化纤", "有色", "新材料", "机器人",
              "发电设备", "电气", "环保")

# 温度 → 天气（前 5 档夜/阴雨，60 以上转白天暖阳；day=True 走日间配色）
_WEATHER = [
    (0, "snow", "冰封 · 暴雪", "#0a1018", "#152a3d", "❄", False),
    (18, "storm", "冰点 · 雷暴", "#0a1119", "#1a2c3f", "⛈", False),
    (30, "rain", "退潮 · 中雨", "#0d1620", "#203449", "🌧", False),
    (42, "wind", "转弱 · 大风", "#101b26", "#28405a", "🌬", False),
    (52, "cloud", "分歧 · 多云", "#182837", "#3d5c75", "☁", False),
    (60, "sun", "修复 · 晴", "#4a93c8", "#bfe6fa", "☀", True),
    (72, "clear", "发酵 · 暖阳", "#3f86c4", "#d8f1ff", "🌤", True),
    (82, "heat", "高潮 · 烈日", "#4f86ad", "#ffe3b3", "🔥", True),
    (90, "blaze", "过热 · 骄阳预警", "#b06a34", "#ffd59a", "🔥", True),
]

# ── 极端气象 / 灾难场景（叠加在路况之上，可在「🧪 模拟」里手动选）──
_EXTREME = {
    "fireworks": {"label": "🎆 烟火 · 奇迹日庆祝", "icon": "🎆",
                  "top": "#241030", "bottom": "#7b1f63"},
    "war": {"label": "⚔ 战火 · 炮火连天", "icon": "⚔",
            "top": "#2a0f0f", "bottom": "#6d1a12"},
    "volcano": {"label": "🌋 火山喷发 · 熔岩", "icon": "🌋",
                "top": "#2b120e", "bottom": "#7a2a10"},
    "earthquake": {"label": "🪨 地震 · 地裂", "icon": "🪨",
                   "top": "#1a1512", "bottom": "#4a3a2a"},
    "tsunami": {"label": "🌊 海啸 · 巨浪", "icon": "🌊",
                "top": "#08202c", "bottom": "#0e4a5e"},
}

_REST = "公路服务区"          # 休息站场景（踩刹车 → 清仓休息）

# ── 右下角 5 个下拉框：默认标的库（可增删改，落盘到 _LISTS_PATH）──
_LISTS_PATH = os.path.join(os.path.expanduser("~"),
                           ".stockyidong_drive_lists.json")
_DEFAULT_LISTS = {
    "板块": ["半导体", "科创50", "创业板", "沪深300", "上证50", "中证1000",
             "银行", "白酒", "证券", "保险", "医药", "军工", "新能源",
             "机器人", "AI算力", "消费电子", "煤炭", "电力", "有色",
             "国家大基金持股", "同花顺概念", "ETF"],
    "个股": ["贵州茅台 600519", "宁德时代 300750", "中芯国际 688981",
             "寒武纪 688256", "东方财富 300059", "招商银行 600036",
             "比亚迪 002594", "工业富联 601138"],
    "国家队": ["整体（15只宽基）", "上证50", "沪深300", "中证500",
               "中证1000", "中证800", "创业板", "科创50"],
    "成长周期红利": ["成长·半导体 sh512480", "成长·AI算力 sh159819",
                     "成长·创业板 sz159915", "周期·有色 sh512400",
                     "周期·煤炭 sh515220", "红利·银行 sh512800",
                     "红利·电力 sh561560", "红利·低波 sh512890"],
    "国际资产": ["纽约黄金", "纽约原油", "纽约白银", "美铜",
                 "纳斯达克", "道琼斯", "标普500", "VIX恐慌",
                 "十年国债ETF sh511260"],
}

# 国际资产 → 腾讯行情代码（hf_ 为外盘商品，us 为美股指数，A 股为代理 ETF）
_INTL_CODES = {
    "纽约黄金": "hf_GC", "纽约原油": "hf_CL", "纽约白银": "hf_SI",
    "美铜": "hf_HG", "纳斯达克": "usIXIC", "道琼斯": "usDJI",
    "标普500": "usINX", "VIX恐慌": "usVIX", "美元指数": "hf_DX",
}

# 板块名 → 代理标的（板块本身无 K 线，取可交易代理看自身趋势）
_SECTOR_PROXY = {
    "半导体": "sh512480", "科创50": "sh588000", "科创": "sh588000",
    "创业板": "sz159915", "沪深300": "sh510300", "上证50": "sh510050",
    "中证1000": "sh512100", "中证500": "sh510500", "银行": "sh512800",
    "证券": "sh512880", "保险": "sh512070", "白酒": "sh512690",
    "医药": "sh512010", "军工": "sh512660", "新能源": "sh516160",
    "机器人": "sh562500", "AI算力": "sh159819", "消费电子": "sh159732",
    "煤炭": "sh515220", "电力": "sh561560", "有色": "sh512400",
    "国家大基金持股": "sh512480", "同花顺概念": "sh512480", "ETF": "sh510300",
}


def _num(v, d=0.0):
    try:
        f = float(v)
        return d if f != f else f
    except Exception:
        return d


def _mix(c1, c2, t):
    """两个 #rrggbb 之间线性插值。"""
    t = max(0.0, min(1.0, t))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class _Drop(tk.Frame):
    """淡蓝配色下拉框（Label 自绘 + Menu），接口兼容 ttk.Combobox 的 get/set/configure。

    注意：macOS 上 tk.Menubutton / ttk.Combobox 走原生绘制，会忽略 bg 与 fg
    （白底 + 浅色字，几乎看不清），所以这里用 Label 自绘：淡蓝底 + 亮字。
    """

    _BG_N = "#17293d"
    _BG_H = "#22405e"

    def __init__(self, master, values=None, width=24, on_select=None):
        super().__init__(master, bg=self._BG_N, highlightthickness=1,
                         highlightbackground="#2b4a66",
                         highlightcolor="#4d8fc4")
        self._values = list(values or [])
        self._on = on_select
        self.var = tk.StringVar(value=self._values[0] if self._values else "")
        self.btn = tk.Label(self, textvariable=self.var, anchor="w",
                            width=width, bg=self._BG_N, fg=_FG,
                            font=("", 10), padx=8, pady=1, cursor="hand2")
        self.btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.arrow = tk.Label(self, text="▾", bg=self._BG_N, fg=_CYAN,
                              font=("", 9, "bold"), padx=7, pady=1,
                              cursor="hand2")
        self.arrow.pack(side=tk.RIGHT)
        self.menu = tk.Menu(self, tearoff=0, bg=_PANEL, fg=_FG,
                            activebackground=self._BG_H, activeforeground=_GOLD,
                            font=("", 11), bd=0)
        for w in (self.btn, self.arrow):
            w.bind("<Button-1>", self._popup)
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))
        self._rebuild()

    def _hover(self, on):
        bg = self._BG_H if on else self._BG_N
        self.configure(bg=bg)
        self.btn.configure(bg=bg)
        self.arrow.configure(bg=bg)

    def _popup(self, _e=None):
        try:
            self.menu.tk_popup(self.btn.winfo_rootx(),
                               self.btn.winfo_rooty()
                               + self.btn.winfo_height())
        finally:
            self.menu.grab_release()

    def _rebuild(self):
        self.menu.delete(0, "end")
        for v in self._values:
            self.menu.add_radiobutton(label=v, variable=self.var, value=v,
                                      command=self._fire)

    def _fire(self):
        if callable(self._on):
            self._on()

    def get(self):
        return self.var.get()

    def set(self, v):
        self.var.set(v)

    def configure(self, **kw):
        vals = kw.pop("values", None)
        if vals is not None:
            self._values = list(vals)
            self._rebuild()
        if kw:
            super().configure(**kw)

    config = configure


# ══════════════════════════════════════════════════════════════
# 数据：风格 / 仓位 / 路况 / 警示 / 国家队
# ══════════════════════════════════════════════════════════════
def _bucket(secs, keys):
    """按关键词取板块均值（成交额加权）与成分（按涨幅降序）。"""
    rows = [s for s in (secs or [])
            if any(k in str(s.get("name", "")) for k in keys)]
    if not rows:
        return 0.0, []
    vals, wts = [], []
    for s in rows:
        vals.append(_num(s.get("pct")))
        wts.append(max(1.0, _num(s.get("turn"), 1.0)))
    avg = sum(v * w for v, w in zip(vals, wts)) / sum(wts)
    rows.sort(key=lambda s: -_num(s.get("pct")))
    return avg, rows


def _idx_map(full):
    out = {}
    for r in (full or {}).get("idx") or []:
        out[str(r.get("name"))] = _num(r.get("pct"))
    return out


def _hist_len(hist):
    try:
        return len(hist.get("score"))
    except Exception:
        return 0


def _climate_row(temp):
    """温度 → 13 档气候行；落在档位间隙（如 40.5）时取最近一档。"""
    for r in _ct._CLIMATE_ROWS:
        if r[0] <= temp <= r[1]:
            return r
    return min(_ct._CLIMATE_ROWS,
               key=lambda r: min(abs(temp - r[0]), abs(temp - r[1])))


def _advice(temp, hist):
    """温度 → 13 档基础仓位 + 当日事件修正（口径同「气候情绪 → 仓位」）。"""
    row = _climate_row(temp)
    base = _POS_BY_STRENGTH.get(row[4], 40)
    n = _hist_len(hist)
    adj, evts = 0, []
    if n:
        for key, dv, txt in (
                ("ice", 10, "❄ 冰点 +10"),
                ("miracle", 10, "★ 奇迹日 +10"),
                ("heat", -20, "▲ 过热 −20"),
                ("cold", -10, "◇ 缩量回调 −10"),
                ("crash", -10, "▼ 大亏损 −10")):
            try:
                if hist.get(key) and hist[key][-1] == n - 1:
                    adj += dv
                    evts.append(txt)
            except Exception:
                pass
    return {"row": row, "base": base, "adj": adj,
            "pos": int(max(0, min(90, base + adj))), "events": evts}


def _weather_of(temp):
    kind, label, top, bottom, icon, day = ("cloud", "多云", "#182837",
                                           "#3d5c75", "☁", False)
    for hi, k, lb, c1, c2, ic, dy in _WEATHER:
        if temp >= hi:
            kind, label, top, bottom, icon, day = k, lb, c1, c2, ic, dy
    return {"kind": kind, "label": label, "top": top, "bottom": bottom,
            "icon": icon, "day": day}


def _road_of(amt, net_sum, mchg5):
    cap = amt if amt > 0 else 12000.0
    cap += max(-2500.0, net_sum) * 2.0 + mchg5 * 4.0
    if cap >= 18000:
        return {"kind": "highway", "label": "高速公路 · 六车道", "speed": 2.4}
    if cap >= 13000:
        return {"kind": "highway", "label": "高速公路 · 四车道", "speed": 1.8}
    if cap >= 9000:
        return {"kind": "road", "label": "省道 · 双车道", "speed": 1.1}
    if cap >= 6000:
        return {"kind": "lane", "label": "县道 · 单车道", "speed": 0.7}
    return {"kind": "path", "label": "羊肠小道 · 只够轻仓", "speed": 0.35}


def _clip(v, lo, hi):
    return max(lo, min(hi, v))


def _extreme_of(temp, d):
    """温度 + 当日事件 → 极端气象（灾难场景）；空串表示不叠加。"""
    labels = " ".join(str(w[1]) for w in (d or {}).get("warn") or [])
    if "奇迹日" in labels:
        return "fireworks"
    if temp >= 88:
        return "volcano"
    if "大亏损" in labels:
        return "earthquake"
    if temp <= 14:
        return "tsunami"
    if "普跌" in labels:
        return "war"
    return ""


# ══════════════════════════════════════════════════════════════
# 标的库（右下 5 个下拉框，可增删改并落盘）
# ══════════════════════════════════════════════════════════════
_UI_CFG = os.path.join(os.path.expanduser("~"), ".stockyidong_drive_ui.json")


def load_font_size(default=13):
    """说明文字字号（默认 13 = 原 11 + 2），可点 A− / A+ 调节并记忆。"""
    try:
        with open(_UI_CFG, encoding="utf-8") as f:
            return int(json.load(f).get("font", default))
    except Exception:
        return default


def save_font_size(v):
    try:
        with open(_UI_CFG, "w", encoding="utf-8") as f:
            json.dump({"font": int(v)}, f)
    except Exception:
        pass


def _load_yaogu_hot(k=3):
    """本机妖股库存 → 前 k 只（按 skill/mood 综合）；读不到就返回空。"""
    try:
        p = os.path.join(os.path.expanduser("~"),
                         ".stockyidong_yaogu_last_yaogu.json")
        with open(p, encoding="utf-8") as f:
            rows = (json.load(f) or {}).get("rows") or []
        rows.sort(key=lambda r: -(_num(r.get("skill")) * 0.6
                                  + _num(r.get("mood")) * 0.4))
        out = []
        for r in rows[:k]:
            nm = str(r.get("name") or "")
            if not nm:
                continue
            pct = _num(r.get("pct"))
            out.append((nm, pct if abs(pct) > 0.01 else None))
        return out
    except Exception:
        return []


def hot_stocks(d, snap=None):
    """主线龙头 / 中军 / 妖股：[(组名, [(名字, 涨幅), ...], 颜色)]"""
    secs = ((snap or {}).get("sectors") or (d or {}).get("sectors") or [])
    leads = sorted([s for s in secs if s.get("lead")],
                   key=lambda s: -_num(s.get("lead_pct")))
    dragon = [(str(s["lead"]), _num(s.get("lead_pct"))) for s in leads[:4]]
    seen = {n for n, _ in dragon}
    mid = []
    for s in sorted(secs, key=lambda s: -_num(s.get("turn"))):
        nm = str(s.get("lead") or "")
        if nm and nm not in seen:
            mid.append((nm, _num(s.get("lead_pct"))))
            seen.add(nm)
        if len(mid) >= 4:
            break
    return [("🐉 龙头", dragon, "#ff9a94"),
            ("⚔ 中军", mid, "#7fd9ef"),
            ("🎲 妖股", _load_yaogu_hot(4), "#c9a7ff")]


# ══════════════════════════════════════════════════════════════
# 🔖 主线各股右侧 Tab：持仓股 / 历史股 / 妖股 / 大基金
# ══════════════════════════════════════════════════════════════
_APP = None


def set_app(app):
    """主程序注册 app（「持仓股」Tab 读 Main 页持仓）"""
    global _APP
    _APP = app


def _holdings_items():
    """持仓股：Main 页已导入的持仓（主程序 holding_stocks）"""
    out, seen = [], set()

    def _add(nm, code, pct=None):
        nm = str(nm or "").strip()
        code = str(code or "").strip()
        if not nm and not code:
            return
        key = code or nm
        if key in seen:
            return
        seen.add(key)
        out.append({"name": nm or code, "code": code, "pct": pct})

    try:
        hs = getattr(_APP, "holding_stocks", None) or []
        for it in hs:
            if not it:
                continue
            if isinstance(it, dict):
                _add(it.get("name"), it.get("code"), it.get("pct"))
            elif isinstance(it, (list, tuple)):
                if len(it) >= 2:
                    _add(it[0], it[1])
                elif len(it) == 1:
                    _add(it[0], "")
    except Exception:
        pass
    if out:
        return out
    for p in (os.path.join(os.path.expanduser("~"),
                           ".stockyidong_holdings.json"),
              os.path.join("data", "holdings.json")):
        try:
            with open(p, encoding="utf-8") as f:
                raw = json.load(f)
            rows = raw.get("items", raw) if isinstance(raw, dict) else raw
            for it in rows or []:
                if isinstance(it, dict):
                    _add(it.get("name"), it.get("code"), it.get("pct"))
                elif isinstance(it, (list, tuple)) and len(it) >= 2:
                    _add(it[0], it[1])
            if out:
                return out
        except Exception:
            continue
    return []


def _history_items(limit=8):
    """历史股：最近几条操盘存档里出现过的龙头 / 个股（去重）"""
    out, seen = [], set()
    try:
        try:
            from ui import tab_caopan as _tcp
        except ImportError:
            from src.ui import tab_caopan as _tcp
        ds = (_tcp.list_archives() or [])[-limit:]
        for d in reversed(ds):
            snap = _tcp.load_archive(d) or {}
            for s in snap.get("sectors") or []:
                nm = str(s.get("lead") or "").strip()
                if nm and nm not in seen:
                    seen.add(nm)
                    p = _num(s.get("lead_pct"))
                    out.append({"name": nm, "code": "",
                                "pct": p if abs(p) > 0.01 else None})
            if len(out) >= 24:
                break
    except Exception:
        pass
    return out[:24]


_DJJ_FILE = os.path.join(os.path.expanduser("~"),
                         ".stockyidong_djj_hold.json")
_DJJ_CACHE = {"ts": 0.0, "items": [], "fail_ts": 0.0}
# 大基金（国家集成电路产业投资基金）常见持股，网络不可用时的内置兜底
_DJJ_FALLBACK = [
    ("中芯国际", "688981"), ("北方华创", "002371"), ("长电科技", "600584"),
    ("通富微电", "002156"), ("华虹公司", "688347"), ("沪硅产业", "688126"),
    ("中微公司", "688012"), ("盛美上海", "688082"), ("拓荆科技", "688072"),
    ("华海清科", "688120"), ("芯源微", "688037"), ("精测电子", "300567"),
    ("赛微电子", "300456"), ("南大光电", "300346"), ("雅克科技", "002409"),
    ("晶瑞电材", "300655"), ("万业企业", "600641"), ("国科微", "300672"),
    ("景嘉微", "300474"), ("汇顶科技", "603160"), ("三安光电", "600703"),
    ("兆易创新", "603986"), ("纳思达", "002180"), ("芯原股份", "688521"),
    ("概伦电子", "688206"), ("深南电路", "002916"), ("生益科技", "600183"),
    ("太极实业", "600667"),
]


def _djj_fallback():
    return [{"name": n, "code": c, "pct": None} for n, c in _DJJ_FALLBACK]


def _djj_items():
    """大基金：国家大基金持股概念成分股（akshare，本地缓存 12 小时）"""
    import time as _t
    now = _t.time()
    if _DJJ_CACHE["items"] and now - _DJJ_CACHE["ts"] < 12 * 3600:
        return list(_DJJ_CACHE["items"])
    try:
        with open(_DJJ_FILE, encoding="utf-8") as f:
            raw = json.load(f) or {}
        ts = float(raw.get("ts") or 0)
        items = raw.get("items") or []
        if items and now - ts < 12 * 3600:
            _DJJ_CACHE.update({"ts": ts, "items": items})
            return list(items)
    except Exception:
        pass
    # 半小时内刚失败过：直接用内置兜底，避免每次卡十几秒
    if now - float(_DJJ_CACHE.get("fail_ts") or 0) < 1800:
        return _djj_fallback()
    try:
        import akshare as ak
        df = ak.stock_board_concept_cons_em(symbol="国家大基金持股")
        items = []
        for _, r in df.iterrows():
            nm = str(r.get("名称") or "").strip()
            if not nm:
                continue
            p = r.get("涨跌幅")
            p = None if p is None else _num(p)
            items.append({"name": nm, "code": str(r.get("代码") or ""),
                          "pct": p})
        items = items[:30]
        _DJJ_CACHE.update({"ts": now, "items": items})
        try:
            with open(_DJJ_FILE, "w", encoding="utf-8") as f:
                json.dump({"ts": now, "items": items}, f, ensure_ascii=False)
        except Exception:
            pass
        return items
    except Exception as e:                                # noqa: BLE001
        print(f"[大基金] 成分股拉取失败，用内置名单: {e}", flush=True)
        _DJJ_CACHE["fail_ts"] = now
        return _djj_fallback()


# ══════════════════════════════════════════════════════════════
# 📐 ENE 低位：观察池 → 靠近/跌破 lower 且三线向上的股票
# ══════════════════════════════════════════════════════════════
_ENE_POS_MAX = 22.0        # 「贴近下轨」的位置上限（0=下轨，100=上轨）
_ENE_POS_HIGH = 70.0       # 「高位」位置下限（贴近/突破上轨，太高不追）


def _ene_fetch(code, cache):
    """取日 K：优先用 ENE 工作台里已经拉好的 DataFrame。"""
    if cache and code in cache:
        return cache.get(code)
    try:
        try:
            from ui.tab_index_pattern import fetch_kline
        except ImportError:
            from src.ui.tab_index_pattern import fetch_kline
        return fetch_kline(code, "stock", days=260)
    except Exception:
        return None


def ene_scan(items, cache=None, on_progress=None):
    """ENE 观察池 → [{code,name,pos,trend,success,score,signal,pct,price}]

    只保留 ENE 可算（日线足够）的股票；pos 越小越贴近下轨。
    上/下轨 = 中轨 × (1±6%)，所以中轨斜率 > 0 就等于「三条线同向上」。
    """
    try:
        try:
            from ui.ene_watch import ene_snapshot
        except ImportError:
            from src.ui.ene_watch import ene_snapshot
    except Exception as e:                                # noqa: BLE001
        print(f"[ENE 方向盘] ene_watch 导入失败: {e}", flush=True)
        return []
    cache = cache or {}
    items = [it for it in (items or []) if str(it.get("code") or "").strip()]
    out = []
    for i, it in enumerate(items):
        code = str(it.get("code")).strip()[-6:]
        if callable(on_progress):
            try:
                on_progress(i + 1, len(items))
            except Exception:
                pass
        try:
            snap = ene_snapshot(_ene_fetch(code, cache))
        except Exception:
            continue
        if not snap.get("ok"):
            continue
        out.append({
            "code": code,
            "name": str(it.get("name") or code),
            "pos": _num(snap.get("pos")),
            "trend": _num(snap.get("trend")),
            "success": _num(snap.get("success_rate")),
            "score": _num(snap.get("score")),
            "signal": str(snap.get("signal") or ""),
            "price": _num(snap.get("close")),
            "pct": _num(it.get("pct")),
        })
    out.sort(key=lambda r: (r["pos"], -r["score"]))
    return out


def ene_low_rows(rows, pos_max=_ENE_POS_MAX):
    """靠近下轨 / 跌破下轨，且三线（中轨）向上 → 可按低吸观察。"""
    return [r for r in (rows or [])
            if _num(r.get("pos")) <= pos_max and _num(r.get("trend")) > 0]


def _ene_cars(rows, k=26):
    """ENE 股票 → 车：位置低 = 离车头近且大；位置高 = 远且小。

    车大小还叠加「历史触轨反转成功率」：成功概率越高车越大。
    """
    pick = sorted(rows or [], key=lambda r: _num(r.get("pos")))[:k]
    cars = []
    for r in pick:
        pos = _clip(_num(r.get("pos")), 0, 100)
        succ = _clip(_num(r.get("success")), 0, 100)
        pct = _num(r.get("pct"))
        low = pos <= _ENE_POS_MAX
        kind = ("race" if low and succ >= 55 else "sport" if low
                else "car" if pos <= 50 else "van" if pos <= 75 else "truck")
        cars.append({
            "label": str(r.get("name") or r.get("code"))[:6],
            "pct": pct, "amt": 0.0, "kind": kind,
            "size": 0.55 + 1.15 * (succ / 100.0),
            "color": (_GOLD if low else
                      (_RED if pct > 0 else _GREEN) if pos <= 75 else _DIM),
            "depth": _clip(1.0 - 0.62 * pos / 100.0, 0.34, 1.0),
            "speed": 8 + min(26, abs(pct) * 3),
            "code": r.get("code"),
            "pos": pos,
        })
    return cars


# ══════════════════════════════════════════════════════════════
# 📚 量化方向盘：广度 / 量能 / 波动 / 集中度 / 大小票 → 驾驶数据
# ══════════════════════════════════════════════════════════════
_QUANT_NAMES = ("上证指数", "沪深300", "中证500", "中证1000", "创业板指", "科创50")
_QUANT_BIG = ("上证指数", "沪深300")


def _quant_stance(q, opts=None):
    """小盘-大盘超额 → 方向盘角度；分化 + 背离 → α（选股）权重。"""
    opts = opts or {}
    sb = _num(q.get("small_big60"))
    sb20 = _num(q.get("small_big20"))
    ex20 = q.get("ex20") or {}
    d20 = _num(ex20.get("中证1000")) - _num(ex20.get("沪深300"))
    raw = sb * 4.0 + sb20 * 3.0 + d20 * 2.0      # 正 = 小盘/成长占优
    side = opts.get("side") or "自动"
    if side == "大票":
        ang = -max(14.0, abs(raw) * 0.5)
    elif side == "小票":
        ang = max(14.0, abs(raw) * 0.5)
    else:
        ang = _clip(raw, -55, 55)
    alpha = 0.5 + sb / 30.0 + _num(q.get("breadth_drop")) / 60.0
    ab = opts.get("ab") or "自动"
    if ab == "α":
        alpha = max(alpha, 0.72)
    elif ab == "β":
        alpha = min(alpha, 0.28)
    return ang, _clip(alpha, 0.05, 0.95)


def _quant_cars(q, opts=None):
    """宽基指数 → 车：大票（上证/300）卡车、小票（1000/创业板）跑车。"""
    opts = opts or {}
    side = opts.get("side") or "自动"
    ex20 = q.get("ex20") or {}
    ret20 = q.get("ret20") or {}
    cars = []
    for i, nm in enumerate(_QUANT_NAMES):
        ex = _num(ex20.get(nm))
        r20 = _num(ret20.get(nm))
        big = nm in _QUANT_BIG
        if big:
            kind = "truck" if ex <= -2 else "van" if ex <= 0 else "car"
        else:
            kind = ("race" if ex >= 3 else "sport" if ex >= 0
                    else "car" if ex >= -3 else "tractor")
        size = 0.60 + 0.80 * _clip((ex + 8.0) / 16.0, 0.0, 1.0)
        if side == "大票" and big:
            size *= 1.30
        elif side == "小票" and not big:
            size *= 1.30
        col = (_GOLD if (side == "大票" and big) else
               _CYAN if (side == "小票" and not big) else
               (_RED if ex > 0 else _GREEN))
        cars.append({
            "label": nm.replace("指数", "").replace("指", "")[:6],
            "pct": ex, "amt": 0.0, "kind": kind, "size": size, "color": col,
            "depth": _clip(0.98 - 0.09 * i, 0.45, 1.0),
            "speed": 10 + min(18, abs(r20)),
        })
    return cars


def _quant_drive(q, opts=None):
    """量化指标 → 完整驾驶数据（方向盘 / 油门刹车 / 路况 / 气候 / 车流）。"""
    d = drive_data({}, None)
    br = _num(q.get("breadth_pct"), 50.0)
    vr = _num(q.get("vr"), 1.0)
    vol = _num(q.get("vol20"))
    drop = _num(q.get("breadth_drop"))
    sh_chg = _num(q.get("sh_chg"))
    temp = (50.0 + (br - 50) * 0.6 + _clip(sh_chg * 4, -16, 16)
            + _clip((vr - 1) * 30, -15, 15)
            - _clip(drop * 0.5, 0, 12)
            - _clip((vol - 0.5) * 12, 0, 10))
    temp = _clip(temp, 3, 96)
    ang, alpha = _quant_stance(q, opts)
    adv = _advice(temp, None)
    pos = int(_clip(adv["pos"] - drop * 0.25 - max(0.0, 0.9 - vr) * 10,
                    0, 90))
    d.update({
        "temp": temp, "advice": adv, "pos": pos, "brake": 100 - pos,
        "ang": ang, "weather": _weather_of(temp), "road": _road_of_vr(vr),
        "alpha": alpha, "beta": 1 - alpha,
        "up_ratio": br / 100.0, "sh": sh_chg,
        "idx_txt": f"上证 {_num(q.get('sh_close')):.0f} {sh_chg:+.2f}%",
        "score": temp, "cars": _quant_cars(q, opts),
        "mchg5": _num((q.get("ret20") or {}).get("上证指数")) / 4.0,
        "style_txt": ("偏小盘 / 成长（右打）" if ang > 8 else
                      "偏大盘 / 价值（左打）" if ang < -8 else "大小盘均衡（扶正）"),
        "ab_txt": (f"α {alpha:.2f} / β {1 - alpha:.2f} → "
                   + ("结构市：重选股、做超额" if alpha >= 0.55
                      else "趋势市：跟指数、控仓位")),
        "quant": q,
    })
    warn = []
    if drop >= 8:
        warn.append(("danger", "⚠ 广度背离",
                     f"指数在高位但 6060 广度较 20 日峰值回落 {drop:.0f} pct → "
                     f"少数权重撑盘，脆弱阶段"))
    if vr < 0.8:
        warn.append(("warn", "◇ 缩量上行/下行",
                     f"量能仅 {vr:.2f}x（20 日均量）→ 承接不足，别追高"))
    elif vr >= 1.5 and sh_chg < 0:
        warn.append(("danger", "▼ 放量下跌",
                     f"量能 {vr:.2f}x 却跌 {sh_chg:+.2f}% → 出货嫌疑"))
    if vol >= 0.5:
        warn.append(("warn", "≈ 高波动",
                     f"20 日年化波动 {vol * 100:.0f}% → 单笔仓位打七折"))
    sb = _num(q.get("small_big60"))
    if sb <= -5:
        warn.append(("ok", "⚖ 大盘占优",
                     f"小盘-大盘 60 日 {sb:+.1f}pp → 大票防守、少碰小票题材"))
    elif sb >= 5:
        warn.append(("ok", "⚖ 小盘占优",
                     f"小盘-大盘 60 日 {sb:+.1f}pp → 小票进攻、扩散更快"))
    d["warn"] = warn
    d["extreme"] = _extreme_of(temp, d)
    return d


def load_lists():
    out = {k: list(v) for k, v in _DEFAULT_LISTS.items()}
    try:
        with open(_LISTS_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f) or {}
        for k, v in saved.items():
            if k in out and isinstance(v, list) and v:
                out[k] = [str(x) for x in v]
    except Exception:
        pass
    return out


def save_lists(lists):
    try:
        with open(_LISTS_PATH, "w", encoding="utf-8") as f:
            json.dump(lists, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def split_item(s):
    """'贵州茅台 600519' / 'sh600519' / '600519' → (名称, 新浪代码, 外盘代码)"""
    s = str(s or "").strip()
    m = None
    for tok in s.replace("　", " ").split():
        t = tok.strip()
        if t.lower()[:2] in ("sh", "sz") and t[2:].isdigit() and len(t) == 8:
            m = (t.lower()[:2], t[2:])
            break
        if t.isdigit() and len(t) == 6:
            m = (None, t)
            break
    if s in _INTL_CODES:
        return s, "", _INTL_CODES[s]
    if not m:
        return s, _SECTOR_PROXY.get(s, ""), ""
    pre, code = m
    if pre is None:
        pre = "sh" if code[0] in ("5", "6", "9") else "sz"
    name = s.replace(code, "").replace(pre, "").strip(" ·-—()（）") or code
    return name or code, pre + code, ""


def _kline_stats(rows):
    """日线 → 涨跌幅 / 5日 / 20日 / MA20 偏离 / 量比。"""
    try:
        closes = [_num(r.get("close")) for r in rows if _num(r.get("close")) > 0]
        vols = [_num(r.get("volume")) for r in rows]
    except Exception:
        return None
    if len(closes) < 7:
        return None
    last, prev = closes[-1], closes[-2]
    ret1 = (last / prev - 1) * 100 if prev else 0.0
    ret5 = (last / closes[-6] - 1) * 100 if closes[-6] else 0.0
    ret20 = (last / closes[-21] - 1) * 100 if len(closes) >= 21 else ret5
    ma20 = sum(closes[-20:]) / len(closes[-20:])
    bias = (last / ma20 - 1) * 100 if ma20 else 0.0
    v5 = sum(vols[-6:-1]) / 5.0 if len(vols) >= 6 else 0.0
    vr = (vols[-1] / v5) if v5 else 1.0
    return {"price": last, "ret1": ret1, "ret5": ret5, "ret20": ret20,
            "bias": bias, "vr": _clip(vr, 0.05, 9.9), "n": len(closes)}


def _temp_from_stats(st):
    t = 50.0 + _clip(st["ret1"] * 6, -18, 18) + _clip(st["ret5"] * 3, -12, 12)
    t += _clip(st["bias"] * 1.6, -8, 8)
    t += _clip(st["vr"] - 1, -1.0, 2.0) * (10 if st["ret1"] >= 0 else -8)
    return _clip(t, 3, 97)


def _road_of_vr(vr):
    if vr >= 2.2:
        return {"kind": "highway", "label": "高速公路 · 六车道", "speed": 2.4}
    if vr >= 1.5:
        return {"kind": "highway", "label": "高速公路 · 四车道", "speed": 1.8}
    if vr >= 1.05:
        return {"kind": "road", "label": "省道 · 双车道", "speed": 1.1}
    if vr >= 0.8:
        return {"kind": "lane", "label": "县道 · 单车道", "speed": 0.7}
    return {"kind": "path", "label": "羊肠小道 · 只够轻仓", "speed": 0.35}


def _road_of_pct(pct):
    """无成交量数据时（外盘/指数快照）用波动幅度代理「资金活跃度」。"""
    a = abs(_num(pct))
    if a >= 2.5:
        return {"kind": "highway", "label": "高速公路 · 六车道", "speed": 2.4}
    if a >= 1.2:
        return {"kind": "highway", "label": "高速公路 · 四车道", "speed": 1.8}
    if a >= 0.5:
        return {"kind": "road", "label": "省道 · 双车道", "speed": 1.1}
    if a >= 0.2:
        return {"kind": "lane", "label": "县道 · 单车道", "speed": 0.7}
    return {"kind": "path", "label": "羊肠小道 · 只够轻仓", "speed": 0.35}


def _sector_pct(snap, name):
    secs = (snap or {}).get("sectors") or []
    rows = [s for s in secs
            if name in str(s.get("name", "")) or str(s.get("name", "")) in name]
    if not rows:
        return None, ""
    rows.sort(key=lambda s: -_num(s.get("turn")))
    return _num(rows[0].get("pct")), str(rows[0].get("name"))


def _intl_quotes(codes):
    """腾讯行情快照 → {code: (最新价, 涨跌幅, 名称)}；外盘/美股指数用。"""
    import requests
    hdr = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 "
                          "Safari/537.36"),
           "Referer": "https://gu.qq.com/"}
    out = {}
    if not codes:
        return out
    try:
        r = requests.get("https://qt.gtimg.cn/q=" + ",".join(codes),
                         headers=hdr, timeout=8)
        text = r.content.decode("gbk", "ignore")
    except Exception:
        return out
    for seg in text.split(";"):
        seg = seg.strip()
        if "=" not in seg or not seg.startswith("v_"):
            continue
        key, val = seg.split("=", 1)
        code = key[2:]
        raw = val.strip().strip('"')
        if code.startswith("hf_"):            # 外盘商品：逗号分隔
            f = raw.split(",")
            if len(f) < 3:
                continue
            try:
                out[code] = (_num(f[0]), _num(f[1]), str(f[-1] or code))
            except Exception:
                continue
            continue
        f = raw.split("~")
        if len(f) < 4:
            continue
        try:
            last, pre = _num(f[3]), _num(f[4])
            pct = ((last / pre - 1) * 100) if pre else _num(f[5])
            out[code] = (last, pct, str(f[1] or code))
        except Exception:
            continue
    return out


_NAME_CACHE = None


def _name_to_sym(name):
    """名称 → 行情代码（用本机 ~/.stockyidong_name_cache.json，含模糊匹配）。"""
    global _NAME_CACHE
    if _NAME_CACHE is None:
        _NAME_CACHE = {}
        try:
            with open(os.path.join(os.path.expanduser("~"),
                                   ".stockyidong_name_cache.json"),
                      encoding="utf-8") as f:
                _NAME_CACHE = json.load(f) or {}
        except Exception:
            _NAME_CACHE = {}
    name = str(name or "").strip()
    if not name:
        return ""
    code = _NAME_CACHE.get(name)
    if not code:                        # 模糊：包含关系里取最短的
        cands = [(k, v) for k, v in _NAME_CACHE.items()
                 if name in k or k in name]
        if cands:
            code = sorted(cands, key=lambda kv: len(kv[0]))[0][1]
    if not code:
        return ""
    code = str(code)[-6:]
    if code.startswith("6"):
        return "sh" + code
    if code.startswith(("0", "3")):
        return "sz" + code
    if code.startswith(("8", "4", "9")):
        return "bj" + code
    return ""


def asset_drive(kind, value, snap=None):
    """按选中的标的（板块/个股/国家队/成长周期红利/国际资产）生成驾驶数据。"""
    name, sym, intl = split_item(value)
    if kind == "个股" and not sym and not intl:
        sym = _name_to_sym(name)        # 只输名字也能查（如「华电辽能」）
    st, src, sub, price, pct = None, "", "", None, None

    if kind == "国际资产" and intl:
        q = _intl_quotes([intl]).get(intl)
        if q:
            price, pct, real = q
            name = real or name
            src = "腾讯外盘快照"
            sub = "外盘实时"
        else:
            src, sub = "取数失败", "数据源暂不支持该品种，已降级为中性"
    elif sym:
        try:
            try:
                from quant.live_sources import fetch_kline as _fk
            except ImportError:
                from src.quant.live_sources import fetch_kline as _fk
            st = _kline_stats(_fk(sym, 240, 120) or [])
            if st:
                price, pct = st["price"], st["ret1"]
                src = f"新浪日线 {sym}"
                sub = f"{st['n']} 根日线"
        except Exception:
            st = None
        if not st:
            src, sub = "取数失败", f"{sym} 无日线（离线/代码有误）"
    if st is None and pct is None:
        p, hit = _sector_pct(snap, name)
        if p is None:
            src, sub = "无数据", "该标的暂无行情，请检查名称或代码"
            pct = 0.0
        else:
            pct = p
            src = "操盘存档板块"
            sub = f"命中板块「{hit}」"
            name = name or hit

    pct = _num(pct)
    if st:
        temp = _temp_from_stats(st)
        ang = _clip((st["ret5"] - st["ret20"]) * 10 + st["ret1"] * 5, -55, 55)
        road = _road_of_vr(st["vr"])
        vr, bias, ret5, ret20 = st["vr"], st["bias"], st["ret5"], st["ret20"]
    else:
        temp = _clip(50 + pct * 8, 5, 95)
        ang = _clip(pct * 14, -55, 55)
        vr = 1.0
        bias = ret5 = ret20 = 0.0
        road = _road_of_vr(1.4) if kind == "国家队" else _road_of_pct(pct)

    adv_row = _climate_row(temp)
    base = _POS_BY_STRENGTH.get(adv_row[4], 40)
    try:
        stage, stage_act, stage_col = _ct._stage_of(temp)
    except Exception:
        stage, stage_act, stage_col = "—", "—", _DIM
    weather = _weather_of(temp)

    warn = []
    if temp >= 82:
        warn.append(("danger", "⚠ 过热 · 悬崖",
                     f"自身温度 {temp:.0f}，短期涨幅已大 → 只减不加"))
    elif temp <= 18:
        warn.append(("ok", "❄ 冰点 · 观察",
                     f"自身温度 {temp:.0f}，弱势但接近修复区 → 小仓试错"))
    if st:
        if bias < -3:
            warn.append(("danger", "▼ 破位",
                         f"低于 MA20 {bias:+.1f}% → 趋势防守，别逆势加仓"))
        if st["vr"] > 2.0 and st["ret1"] < -1:
            warn.append(("danger", "❗ 放量下跌",
                         f"量比 {st['vr']:.1f} 却跌 {st['ret1']:+.1f}% → 出货嫌疑"))
        if ret5 < -4:
            warn.append(("warn", "◇ 5 日急跌",
                         f"5 日 {ret5:+.1f}% → 等企稳信号再动"))
    if kind == "国家队" and pct > 0:
        warn.append(("ok", "🛡 宽基护盘",
                     "宽基放量上涨 → 托底资金痕迹，指数级别偏稳"))

    d = {
        "temp": temp, "model": {}, "hist": None, "stage": stage,
        "stage_act": stage_act, "stage_col": stage_col,
        "advice": {"row": adv_row, "base": base, "adj": 0, "events": []},
        "pos": int(base), "brake": int(100 - base),
        "ang": ang,
        "style_txt": ("偏短期动能（右打）" if ang > 8
                      else ("偏中期趋势（左打）" if ang < -8 else "动量均衡（扶正）")),
        "alpha": 0.5, "beta": 0.5,
        "ab_txt": "单一标的：α/β 不适用，只看自身节奏",
        "val_avg": 0.0, "grow_avg": 0.0, "diff": 0.0,
        "val_rows": [], "grow_rows": [],
        "road": road, "weather": weather, "warn": warn, "team": None,
        "up_ratio": 0.5, "amt": 0.0, "net_sum": 0.0, "mchg5": 0.0,
        "idx_txt": f"{name}  {pct:+.2f}%", "sh": pct, "cyb": 0.0,
        "score": _num(temp), "lvl": adv_row[3], "pos_txt": adv_row[5],
        "asset": {"kind": kind, "name": name, "sym": sym or intl,
                  "src": src, "sub": sub, "price": price, "pct": pct,
                  "ret5": ret5, "ret20": ret20, "bias": bias, "vr": vr},
        "scene": None,
    }
    d["extreme"] = _extreme_of(temp, d)
    return d


def team_asset_drive(group):
    """国家队：15 只宽基快照 → 整体或某一宽基组的驾驶数据。"""
    try:
        try:
            from ui.etf_monitor import fetch_snapshots
        except ImportError:
            from src.ui.etf_monitor import fetch_snapshots
        rows, _idx = fetch_snapshots()
    except Exception as e:                                # noqa: BLE001
        rows = []
        err = str(e)[:40]
    else:
        err = ""
    if not rows:
        d = asset_drive("国家队", group)
        d["asset"]["src"] = "取数失败"
        d["asset"]["sub"] = f"ETF 快照不可用（{err or '网络受限'}）"
        return d
    sel = rows if str(group).startswith("整体") else \
        [r for r in rows if str(r.get("grp")) == str(group)]
    if not sel:
        d = asset_drive("国家队", group)
        d["asset"]["sub"] = "该宽基组当前无 ETF 数据"
        return d
    amt = sum(_num(r.get("amt")) for r in sel) / 1e8
    wsum = sum(max(1.0, _num(r.get("amt"))) for r in sel)
    pct = sum(_num(r.get("pct")) * max(1.0, _num(r.get("amt")))
              for r in sel) / wsum if wsum else 0.0
    vr = max((_num(r.get("ratio")) for r in sel), default=1.0)
    hot = sum(1 for r in sel if _num(r.get("ratio")) >= 2)
    d = asset_drive("国家队", group)
    temp = _clip(48 + pct * 9 + (vr - 1) * 9, 5, 96)
    road = _road_of_vr(vr)
    adv_row = _climate_row(temp)
    base = _POS_BY_STRENGTH.get(adv_row[4], 40)
    d.update({
        "temp": temp, "pos": base, "brake": 100 - base,
        "advice": {"row": adv_row, "base": base, "adj": 0, "events": []},
        "weather": _weather_of(temp), "road": road,
        "idx_txt": f"{group} 合计 {amt:.0f} 亿 ｜ 加权 {pct:+.2f}% ｜ "
                   f"最大量比 {vr:.2f}x ｜ 放量 {hot} 只",
        "sh": pct,
        "lvl": adv_row[3], "pos_txt": adv_row[5], "stage": d["stage"],
        "asset": {"kind": "国家队", "name": str(group), "sym": "",
                  "src": "腾讯 ETF 快照", "sub": f"{len(sel)} 只 ETF",
                  "price": None, "pct": pct, "ret5": 0.0, "ret20": 0.0,
                  "bias": 0.0, "vr": vr},
        "up_ratio": 0.5, "score": temp,
    })
    warn = []
    if hot >= 3:
        warn.append(("ok", "🛡 多只宽基同步放量",
                     f"{hot} 只 ETF 量比≥2 → 同步托底概率大，指数级别偏稳"))
    elif hot:
        warn.append(("warn", "🛡 单只宽基放量",
                     f"{hot} 只 ETF 量比≥2，观察是否扩散到其他宽基"))
    if pct < 0 and hot:
        warn.append(("danger", "▼ 放量下跌",
                     "放量但不涨 → 承接失败，别把护盘当利好"))
    d["warn"] = warn
    d["extreme"] = _extreme_of(temp, d)
    return d



def drive_data(snap, full=None):
    """装配方向盘所需全部信息（纯数据，便于冒烟测试）。"""
    snap = snap or {}
    full = full or {}
    try:
        model = _ct.build_model(snap, full)
    except Exception:
        model = {"temp": 50.0, "pos": "3~5成", "lvl": "均衡", "parts": {},
                 "risks": [], "up_ratio": 0.5, "idx_pct": 0.0,
                 "score": 50.0, "mchg5": 0.0, "net_sum": 0.0}
    try:
        hist = _ct._climate_history(snap)
    except Exception:
        hist = None

    br = (snap.get("sent") or {}).get("breadth") or {}
    secs = snap.get("sectors") or []
    temp = _num(model.get("temp"), 50.0)
    adv = _advice(temp, hist)
    try:
        stage, stage_act, stage_col = _ct._stage_of(temp)
    except Exception:
        stage, stage_act, stage_col = "—", "—", _DIM

    idxs = _idx_map(full)
    sh = idxs.get("上证指数")
    sh = _num(model.get("idx_pct")) if sh is None else _num(sh)
    cyb = _num(idxs.get("创业板指"))
    szc = _num(idxs.get("深证成指"))

    val_avg, val_rows = _bucket(secs, _VALUE_KEYS)
    grow_avg, grow_rows = _bucket(secs, _GROW_KEYS)
    diff = grow_avg - val_avg
    gap = (cyb - sh) if cyb else 0.0
    raw = diff + gap * 0.8
    ang = max(-1.0, min(1.0, raw / 3.0)) * 55.0
    if ang >= 8:
        style_txt = "偏成长 / 进攻（右打）"
    elif ang <= -8:
        style_txt = "偏价值 / 防守（左打）"
    else:
        style_txt = "中性 / 均衡（扶正）"

    pcts = [_num(s.get("pct")) for s in secs]
    disp = float(np.std(pcts)) if len(pcts) >= 3 else 0.0
    alpha = max(0.0, min(1.0, (disp - 0.8) / 2.4))
    ab_txt = ("α 结构市：板块分化大，重选股"
              if alpha >= 0.55 else "β 趋势市：跟指数做，重仓位节奏")

    up_ratio = _num(model.get("up_ratio"), 0.5)
    amt = _num(br.get("amt"))
    net_sum = _num(model.get("net_sum"))
    mchg5 = _num(model.get("mchg5"))
    road = _road_of(amt, net_sum, mchg5)
    weather = _weather_of(temp)

    # ── 警示（结合历史高潮/冰点后的统计）──
    warn = []
    if hist:
        n = _hist_len(hist)
        hs = hist.get("heat_stats") or {}
        ics = hist.get("ice_stats") or {}
        ms = hist.get("miracle_stats") or {}
        heat = [i for i in (hist.get("heat") or []) if i < n]
        ice = [i for i in (hist.get("ice") or []) if i < n]
        if heat and heat[-1] == n - 1:
            warn.append(("danger", "⚠ 前方悬崖 · 高潮",
                         f"今日过热/高潮（温度 {temp:.0f}）：历史 {hs.get('n', 0)} 次"
                         f"次日胜率 {hs.get('win1', 0):.0f}%、均 {hs.get('avg1', 0):+.2f}%"
                         " → 只减不加"))
        recent_heat = [i for i in heat if n - 4 <= i <= n - 2]
        if recent_heat:
            last = max(recent_heat)
            days = (n - 1) - last
            keep = 0                       # 高潮后连续「无量 + 不涨」天数
            for i in range(n - 1, last, -1):
                if (_num(hist.get("pct")[i]) <= 0.3
                        and _num(hist.get("ar")[i], 1.0) <= 1.05):
                    keep += 1
                else:
                    break
            if keep:
                warn.append(("danger", "❗ 高潮后无量无涨",
                             f"高潮后已连续 {keep} 日缩量不涨（距高潮 {days} 日）"
                             f" → 历史同类多补跌（过热后 3 日胜率 "
                             f"{hs.get('win3', 0):.0f}%、均 {hs.get('avg3', 0):+.2f}%）→ 先降仓"))
            else:
                warn.append(("warn", "◇ 高潮后观察期",
                             f"距高潮 {days} 日，量能尚可 → 一旦缩量不涨立即按退潮处理"))
        if any(i >= n - 2 for i in ice):
            warn.append(("ok", "❄ 冰点不悲观",
                         f"冰点后历史次日胜率 {ics.get('win1', 0):.0f}%、"
                         f"均 {ics.get('avg1', 0):+.2f}% → 别割在地板，可小仓试错"))
        for key, lv, icon, txt in (
                ("miracle", "ok", "★ 奇迹日",
                 f"放量反包成立 → 可加仓，但历史 3 日胜率仅 "
                 f"{ms.get('win3', 0):.0f}%，设好止损"),
                ("crash", "warn", "▼ 大亏损日", "别接飞刀，等放量反包（★形态）再进"),
                ("cold", "warn", "◇ 缩量回调", "量比 <1 的回调，等量能回升再动")):
            try:
                if hist.get(key) and hist[key][-1] == n - 1:
                    warn.append((lv, icon, txt))
            except Exception:
                pass
    if temp >= 80 and not any("悬崖" in w[1] for w in warn):
        warn.append(("danger", "⚠ 过热路面",
                     f"温度 {temp:.0f}，高位易冲高回落 → 只减不加"))
    if temp <= 30 and not any("冰点" in w[1] for w in warn):
        warn.append(("ok", "❄ 冰点区",
                     f"温度 {temp:.0f}，冰点附近常伴随反弹 → 别悲观，也别一次打满"))
    if up_ratio < 0.35:
        warn.append(("danger", "普跌路面",
                     f"上涨占比 {up_ratio * 100:.0f}% → 个股难做，别硬开快车"))
    if road["kind"] in ("path", "lane"):
        warn.append(("warn", "🛤 路面变窄",
                     f"成交额 {amt:.0f} 亿，资金只够单车道 → 轻仓 + 只做最强主线"))

    # ── 国家队 / 宽基托底 ──
    bank_avg, _ = _bucket(secs, ("银行", "保险", "证券", "金融"))
    team = None
    if sh > 0.25 and up_ratio < 0.45:
        team = {"lv": "强",
                "text": (f"上证 {sh:+.2f}% 但上涨占比仅 {up_ratio * 100:.0f}%"
                         " → 权重/宽基托底，疑似国家队进场"),
                "sub": "指数有人托，个股仍要精选；可跟宽基不追高个股"}
    elif bank_avg > 1.0 and sh > 0:
        team = {"lv": "中",
                "text": f"大金融（银行/保险/证券）均涨 {bank_avg:+.2f}% → 护盘资金活跃",
                "sub": "关注沪深300 / 上证50 类宽基是否放量"}
    elif net_sum > 80 and sh > 0.3:
        team = {"lv": "中",
                "text": f"主力净流入 {net_sum:+.0f} 亿且指数红盘 → 宽基/权重吸金",
                "sub": "资金先买指数再扩散，等个股跟上再进攻"}

    idx_txt = (f"上证 {sh:+.2f}% ｜ 深证 {szc:+.2f}% ｜ 创业板 {cyb:+.2f}%"
               if cyb or szc else f"上证 {sh:+.2f}%")

    return {
        "temp": temp, "model": model, "hist": hist, "stage": stage,
        "stage_act": stage_act, "stage_col": stage_col, "advice": adv,
        "pos": adv["pos"], "brake": 100 - adv["pos"],
        "ang": ang, "style_txt": style_txt, "alpha": alpha,
        "beta": 1.0 - alpha, "ab_txt": ab_txt,
        "val_avg": val_avg, "grow_avg": grow_avg, "diff": diff,
        "val_rows": val_rows[:3], "grow_rows": grow_rows[:3],
        "road": road, "weather": weather, "warn": warn, "team": team,
        "up_ratio": up_ratio, "amt": amt, "net_sum": net_sum,
        "mchg5": mchg5, "idx_txt": idx_txt, "sh": sh, "cyb": cyb,
        "score": _num(model.get("score")), "lvl": model.get("lvl", ""),
        "pos_txt": model.get("pos", ""),
        "extreme": _extreme_of(temp, {"warn": warn}), "scene": None,
        "date": str(snap.get("trade_date") or "")[:10],
        "cars": _build_cars(secs, amt, up_day=(up_ratio >= 0.5 or sh >= 0.8)),
    }


# ══════════════════════════════════════════════════════════════
# 绘制工具
# ══════════════════════════════════════════════════════════════
_HIST_CACHE = {}


def _idx_daily(sym, n=400):
    """按需缓存指数/宽基日线（新浪，含成交量），供历史回溯用。"""
    key = (sym, n)
    if key in _HIST_CACHE:
        return _HIST_CACHE[key]
    rows = []
    try:
        try:
            from quant.live_sources import fetch_kline as _fk
        except ImportError:
            from src.quant.live_sources import fetch_kline as _fk
        rows = _fk(sym, 240, n) or []
    except Exception as e:                        # noqa: BLE001
        print(f"[方向盘] 历史日线取数失败 {sym}: {e}", flush=True)
    _HIST_CACHE[key] = rows
    return rows


def _bars_upto(rows, date):
    """取 <= date 的最后一根 K 线：返回 (下标, bar)。"""
    i = -1
    for k, r in enumerate(rows):
        if str(r.get("day"))[:10] <= date:
            i = k
        else:
            break
    return i, (rows[i] if i >= 0 else None)


def _stats_at(rows, date):
    """某交易日（或之前最近交易日）的 收盘/涨跌/5日/20日/MA20偏离/量能比。"""
    i, bar = _bars_upto(rows, date)
    if i < 2 or not bar:
        return None
    closes = [_num(r.get("close")) for r in rows[:i + 1]]
    vols = [_num(r.get("volume")) for r in rows[:i + 1]]
    last, prev = closes[-1], closes[-2]
    if not last or not prev:
        return None
    pct = (last / prev - 1) * 100
    ret5 = (last / closes[-6] - 1) * 100 if len(closes) >= 6 else 0.0
    ret20 = (last / closes[-21] - 1) * 100 if len(closes) >= 21 else ret5
    ma20 = sum(closes[-20:]) / len(closes[-20:])
    bias = (last / ma20 - 1) * 100 if ma20 else 0.0
    v5 = sum(vols[-6:-1]) / 5.0 if len(vols) >= 6 else 0.0
    vr = (vols[-1] / v5) if v5 else 1.0
    return {"day": str(bar.get("day"))[:10], "close": last, "pct": pct,
            "ret5": ret5, "ret20": ret20, "bias": bias,
            "vr": _clip(vr, 0.05, 9.9)}


def hist_drive_from_api(date):
    """无存档的任意交易日：用指数 / 宽基日线接口重建当日气候与方向盘。

    说明：日线接口只提供价格与成交量，没有涨跌家数、板块分化与分时，
    因此温度用「指数动量 + 量能 + 风格差」推算，路面宽窄由量能比折算，
    并在提示里明确标注为「API 推算」。返回结构与 drive_data 一致。
    """
    sh = _stats_at(_idx_daily("sh000001"), date)
    if not sh:
        return None
    day = sh["day"]
    sz = _stats_at(_idx_daily("sz399001"), date)
    cyb = _stats_at(_idx_daily("sz399006"), date)
    kc = _stats_at(_idx_daily("sh000688"), date)

    gap = (cyb["pct"] - sh["pct"]) if cyb else 0.0
    temp = 50.0
    temp += _clip(sh["ret5"] * 3.5, -16, 16)
    temp += _clip(sh["ret20"] * 1.2, -8, 8)
    temp += _clip((sh["vr"] - 1) * 18, -12, 12)
    temp += _clip(gap * 5, -8, 8)
    temp = _clip(temp, 3, 97)

    ang = _clip(gap * 18, -55, 55)
    amt_eff = 12000.0 * sh["vr"]          # 量能比折算的「等效资金」
    road = _road_of(amt_eff, 0.0, 0.0)
    adv = _advice(temp, None)
    weather = _weather_of(temp)
    try:
        stage, stage_act, stage_col = _ct._stage_of(temp)
    except Exception:
        stage, stage_act, stage_col = "—", "—", _DIM
    alpha = _clip(abs(gap) / 3.0, 0.0, 1.0)

    # 宽基日线量能（近似判断有没有托底资金）
    hot = []
    for name, sym in (("300华泰", "sh510300"), ("上证50", "sh510050"),
                      ("中证500", "sh510500"), ("中证1000", "sh512100"),
                      ("科创50", "sh588000"), ("创业板易", "sz159915")):
        st = _stats_at(_idx_daily(sym, 200), date)
        if st and st["day"] == day and st["vr"] >= 1.8:
            hot.append(f"{name} {st['vr']:.1f}x")
    team = None
    if hot:
        if sh["pct"] < -0.3:
            team = {"text": f"宽基放量但上证跌 {sh['pct']:+.2f}%：承接效果一般",
                    "sub": "放量不等于托住：指数收跌说明卖压更大，别把放量直接当利好"}
        else:
            team = {"text": f"宽基放量（日线近似）：{'、'.join(hot[:3])}",
                    "sub": "历史日无分时，量比按「当日成交量 ÷ 前5日均量」近似，"
                           "不是盘中同期口径；只能说明有资金放量，不能确认买家"}

    warn = []
    if temp >= 80:
        warn.append(("danger", "⚠ 过热 · 悬崖",
                     f"推算温度 {temp:.0f}，高位易冲高回落 → 只减不加"))
    elif temp <= 30:
        warn.append(("ok", "❄ 冰点 · 别悲观",
                     f"推算温度 {temp:.0f}，冰点附近常伴反弹 → 可小仓试错"))
    if sh["bias"] < -3:
        warn.append(("danger", "▼ 跌破 MA20",
                     f"上证低于 20 日均线 {sh['bias']:+.1f}% → 趋势防守"))
    if sh["vr"] < 0.7:
        warn.append(("warn", "◇ 缩量",
                     f"量能仅 20 日均量的 {sh['vr'] * 100:.0f}% → 无量难有行情"))
    if hot:
        warn.append(("ok", "🛡 宽基放量",
                     f"{len(hot)} 只宽基成交放大 → 有托底资金痕迹"))
    warn.append(("warn", "◇ 数据口径",
                 "该日无操盘存档：温度/仓位由指数动量+量能推算；"
                 "涨跌家数、板块分化、分时放量不可得"))

    parts = [f"上证 {sh['close']:.2f}（{sh['pct']:+.2f}%）"]
    if sz:
        parts.append(f"深成 {sz['pct']:+.2f}%")
    if cyb:
        parts.append(f"创业板 {cyb['pct']:+.2f}%")
    if kc:
        parts.append(f"科创50 {kc['pct']:+.2f}%")
    parts.append(f"量能 {sh['vr']:.2f}x")

    d = {
        "temp": temp, "model": {}, "hist": None, "stage": stage,
        "stage_act": stage_act, "stage_col": stage_col, "advice": adv,
        "pos": adv["pos"], "brake": 100 - adv["pos"], "ang": ang,
        "style_txt": ("偏成长 / 进攻（右打）" if ang > 8
                      else ("偏价值 / 防守（左打）" if ang < -8
                            else "中性 / 均衡（扶正）")),
        "alpha": alpha, "beta": 1.0 - alpha,
        "ab_txt": ("α 结构市：板块分化大，重选股" if alpha >= 0.55
                   else "β 趋势市：跟指数做，重仓位节奏"),
        "val_avg": 0.0, "grow_avg": 0.0, "diff": 0.0,
        "val_rows": [], "grow_rows": [], "road": road, "weather": weather,
        "warn": warn, "team": team, "up_ratio": 0.5, "amt": amt_eff,
        "net_sum": 0.0, "mchg5": 0.0, "idx_txt": " ｜ ".join(parts),
        "sh": sh["pct"], "cyb": cyb["pct"] if cyb else 0.0,
        "score": temp, "lvl": adv["row"][3], "pos_txt": adv["row"][5],
        "scene": None, "date": day, "api": True,
    }
    d["extreme"] = _extreme_of(temp, d)
    return d


# ══════════════════════════════════════════════════════════════
# 🚗 车流：板块资金力度 → 车型/车大小/车速
# ══════════════════════════════════════════════════════════════
def _build_cars(secs, amt_total, up_day=False):
    """板块 → 车：成交额（资金力度）决定车大小与数量，涨幅决定车型与车速。

    数量：每 1000 亿成交额加 1 辆（4~16 辆），下单越热闹车越多；
    上涨日强制让「领涨的 2 个板块」开火箭车。
    车型：涨得多 → 火箭车 / 跑车；小涨 → 小汽车；不涨不跌 → 面包车；
          下跌 → 卡车 / 拖拉机。主线龙头 → 赛车（车上写股票名）。
    """
    rows = [s for s in (secs or []) if _num(s.get("turn")) > 0]
    if not rows:
        return []
    rows.sort(key=lambda s: -_num(s.get("turn")))
    n = int(max(4, min(16, _num(amt_total, 12000) / 1000.0)))
    picks = rows[:n]
    mx = max((_num(s.get("turn")) for s in picks), default=1.0) or 1.0
    cars = []
    for s in picks:
        pct = _num(s.get("pct"))
        amt = _num(s.get("turn"))
        kind = ("rocket" if pct >= 5 else "sport" if pct >= 2.2
                else "car" if pct >= 0.4 else "van" if pct >= -0.6
                else "truck" if pct >= -2.2 else "tractor")
        cars.append({"label": str(s.get("name"))[:6], "pct": pct, "amt": amt,
                     "kind": kind, "size": 0.55 + 0.8 * (amt / mx),
                     "color": _RED if pct > 0 else (_GREEN if pct < 0 else _DIM)})
    if up_day and len(cars) >= 2:      # 上涨日：领涨的两个板块开火箭车
        for i in sorted(range(len(cars)), key=lambda k: -cars[k]["pct"])[:2]:
            cars[i]["kind"] = "rocket"
    for s in sorted([r for r in rows if r.get("lead")],
                    key=lambda r: -_num(r.get("lead_pct")))[:2]:
        lp = _num(s.get("lead_pct"))
        cars.append({"label": str(s.get("lead"))[:6], "pct": lp,
                     "kind": "race", "amt": _num(s.get("turn")),
                     "size": 0.62 + 0.3 * min(1.0, abs(lp) / 10.0),
                     "color": _GOLD})
    return cars


def _hot_names(d, k=5):
    """烟花撒网用的热点票：龙头/妖股优先，再补涨幅最大的车。"""
    cars = d.get("cars") or []
    hot = [(c["label"], c["pct"]) for c in cars if c.get("kind") == "race"]
    for c in sorted(cars, key=lambda x: -_num(x.get("pct"))):
        if len(hot) >= k:
            break
        if c["pct"] > 0 and c["label"] not in [h[0] for h in hot]:
            hot.append((c["label"], c["pct"]))
    return hot[:k]


def _draw_vehicle(c, x, y, s, kind, col, label, t, tags="dyn"):
    """在路面 (x, y=车底) 画一辆车；s≈车宽像素。

    tags 可传 ("dyn", "car600519")，方便点车弹出该股 ENE 图。
    """
    tag = tags
    s = max(16.0, s)
    hh = s * 0.44
    c.create_oval(x - s * 0.46, y - 2, x + s * 0.46, y + 6,
                  fill="#0a0f14", outline="", tags=tag)
    if kind == "tractor":
        c.create_oval(x - s * 0.46, y - hh * 0.70, x - s * 0.10, y - hh * 0.02,
                      fill="#263238", outline="#607d8b", tags=tag)
        c.create_oval(x + s * 0.06, y - hh * 0.46, x + s * 0.30, y - hh * 0.04,
                      fill="#263238", outline="#607d8b", tags=tag)
        c.create_rectangle(x - s * 0.28, y - hh * 0.86, x + s * 0.16,
                           y - hh * 0.34, fill=col, outline="", tags=tag)
        c.create_line(x + s * 0.02, y - hh * 0.86, x + s * 0.02, y - hh * 1.16,
                      fill="#78909c", width=2, tags=tag)
    elif kind == "truck":
        c.create_rectangle(x - s * 0.48, y - hh * 0.95, x + s * 0.02,
                           y - hh * 0.18, fill="#455a64", outline="#78909c",
                           tags=tag)
        c.create_rectangle(x + s * 0.02, y - hh * 0.86, x + s * 0.42,
                           y - hh * 0.18, fill=col, outline="", tags=tag)
        c.create_rectangle(x + s * 0.06, y - hh * 0.72, x + s * 0.24,
                           y - hh * 0.50, fill="#b3e5fc", outline="", tags=tag)
        for dx in (-0.34, 0.02, 0.30):
            c.create_oval(x + s * dx - s * 0.11, y - hh * 0.28,
                          x + s * dx + s * 0.11, y - hh * 0.02,
                          fill="#212121", outline="#546e7a", tags=tag)
    elif kind == "van":
        c.create_rectangle(x - s * 0.40, y - hh * 1.05, x + s * 0.38,
                           y - hh * 0.18, fill=col, outline="", tags=tag)
        c.create_rectangle(x - s * 0.30, y - hh * 0.92, x + s * 0.28,
                           y - hh * 0.62, fill="#b3e5fc", outline="", tags=tag)
        for dx in (-0.26, 0.24):
            c.create_oval(x + s * dx - s * 0.10, y - hh * 0.26,
                          x + s * dx + s * 0.10, y - hh * 0.02,
                          fill="#212121", outline="#546e7a", tags=tag)
    elif kind == "sport":
        c.create_polygon(x - s * 0.50, y - hh * 0.30, x - s * 0.34,
                         y - hh * 0.62, x + s * 0.10, y - hh * 0.72,
                         x + s * 0.40, y - hh * 0.52, x + s * 0.50,
                         y - hh * 0.22, fill=col, outline="", tags=tag)
        c.create_rectangle(x - s * 0.30, y - hh * 0.62, x + s * 0.06,
                           y - hh * 0.40, fill="#b3e5fc", outline="", tags=tag)
        for dx in (-0.30, 0.28):
            c.create_oval(x + s * dx - s * 0.10, y - hh * 0.28,
                          x + s * dx + s * 0.10, y - hh * 0.02,
                          fill="#212121", outline="#78909c", tags=tag)
        c.create_line(x - s * 0.46, y - hh * 0.86, x - s * 0.30, y - hh * 0.86,
                      fill="#90a4ae", width=2, tags=tag)
    elif kind == "rocket":
        for i in range(3):      # 尾焰
            fy = y - hh * (0.26 + i * 0.16)
            ln = s * (0.35 + 0.18 * math.sin(t * 12 + i))
            c.create_polygon(x - s * 0.46, fy - hh * 0.10, x - s * 0.46,
                             fy + hh * 0.10, x - s * 0.46 - ln, fy,
                             fill=("#ff7043" if i % 2 else "#ffca28"),
                             outline="", tags=tag)
        c.create_polygon(x - s * 0.48, y - hh * 0.34, x - s * 0.24,
                         y - hh * 0.78, x + s * 0.16, y - hh * 0.78,
                         x + s * 0.50, y - hh * 0.40, x + s * 0.46,
                         y - hh * 0.20, fill=col, outline="", tags=tag)
        c.create_rectangle(x - s * 0.22, y - hh * 0.72, x + s * 0.10,
                           y - hh * 0.46, fill="#e1f5fe", outline="", tags=tag)
        for dx in (-0.26, 0.26):
            c.create_oval(x + s * dx - s * 0.09, y - hh * 0.26,
                          x + s * dx + s * 0.09, y - hh * 0.02,
                          fill="#212121", outline="#78909c", tags=tag)
    elif kind == "race":
        c.create_polygon(x - s * 0.52, y - hh * 0.22, x - s * 0.30,
                         y - hh * 0.44, x + s * 0.30, y - hh * 0.44,
                         x + s * 0.52, y - hh * 0.22, fill=col, outline="",
                         tags=tag)
        c.create_line(x - s * 0.44, y - hh * 0.80, x + s * 0.36,
                      y - hh * 0.80, fill="#eceff1", width=3, tags=tag)
        c.create_line(x - s * 0.44, y - hh * 0.80, x - s * 0.44,
                      y - hh * 0.50, fill="#eceff1", width=2, tags=tag)
        c.create_line(x + s * 0.36, y - hh * 0.80, x + s * 0.36,
                      y - hh * 0.50, fill="#eceff1", width=2, tags=tag)
        for dx in (-0.34, 0.32):
            c.create_oval(x + s * dx - s * 0.13, y - hh * 0.36,
                          x + s * dx + s * 0.13, y - hh * 0.02,
                          fill="#212121", outline="#90a4ae", tags=tag)
    else:                        # 小汽车
        c.create_rectangle(x - s * 0.46, y - hh * 0.52, x + s * 0.46,
                           y - hh * 0.20, fill=col, outline="", tags=tag)
        c.create_polygon(x - s * 0.26, y - hh * 0.52, x - s * 0.16,
                         y - hh * 0.86, x + s * 0.18, y - hh * 0.86,
                         x + s * 0.28, y - hh * 0.52, fill=col, outline="",
                         tags=tag)
        c.create_polygon(x - s * 0.18, y - hh * 0.56, x - s * 0.12,
                         y - hh * 0.80, x + s * 0.12, y - hh * 0.80,
                         x + s * 0.20, y - hh * 0.56, fill="#b3e5fc",
                         outline="", tags=tag)
        for dx in (-0.28, 0.26):
            c.create_oval(x + s * dx - s * 0.10, y - hh * 0.26,
                          x + s * dx + s * 0.10, y - hh * 0.02,
                          fill="#212121", outline="#78909c", tags=tag)
    c.create_text(x, y - hh * 1.42, text=label, fill=col,
                  font=("", 10, "bold"), tags=tag)


def _draw_chariot(c, x, y, s, t):
    """🛡 国家队战车：炮塔 + 炮管 + 周期发射的炮弹。"""
    tag = "dyn"
    s = max(40.0, s)
    hh = s * 0.40
    c.create_rectangle(x - s * 0.55, y - hh * 0.20, x + s * 0.55, y,
                       fill="#263238", outline="#546e7a", tags=tag)
    for k in range(6):
        c.create_line(x - s * 0.50 + k * s * 0.20, y - hh * 0.20,
                      x - s * 0.50 + k * s * 0.20, y, fill="#607d8b",
                      tags=tag)
    c.create_polygon(x - s * 0.46, y - hh * 0.20, x - s * 0.34, y - hh * 0.58,
                     x + s * 0.32, y - hh * 0.58, x + s * 0.44, y - hh * 0.20,
                     fill="#1f3a4d", outline=_CYAN, tags=tag)
    c.create_oval(x - s * 0.16, y - hh * 0.78, x + s * 0.16, y - hh * 0.48,
                  fill="#1f3a4d", outline=_CYAN, tags=tag)
    c.create_line(x + s * 0.12, y - hh * 0.64, x + s * 0.66, y - hh * 0.72,
                  fill=_CYAN, width=max(2, s * 0.06), tags=tag)
    ph = (t * 0.8) % 1.0
    bx = x + s * 0.66 + ph * s * 1.8
    by = y - hh * 0.72 - ph * s * 0.16
    c.create_oval(bx - 3, by - 3, bx + 4, by + 3, fill="#ffee58",
                  outline="", tags=tag)
    c.create_line(bx - 10, by, bx - 4, by, fill="#ffca28", width=1, tags=tag)
    c.create_text(x, y - hh * 1.16, text="🛡 国家队", fill=_CYAN,
                  font=("", 8, "bold"), tags=tag)


def _apply_sim(d, sim):
    """🧪 模拟：用覆盖值改写驾驶数据（温度/成交额/角度/仓位/天气/极端气象/场景）。"""
    if not sim:
        return d
    d = dict(d)
    if "temp" in sim:
        t = _clip(_num(sim["temp"]), 0, 100)
        adv = _advice(t, d.get("hist"))
        d["temp"] = t
        d["advice"] = adv
        d["weather"] = _weather_of(t)
        d["score"] = t
        try:
            d["stage"], d["stage_act"], d["stage_col"] = _ct._stage_of(t)
        except Exception:
            pass
        if "pos" not in sim:
            d["pos"], d["brake"] = adv["pos"], 100 - adv["pos"]
    for src, dst in (("amt", "amt"), ("net", "net_sum"),
                     ("mchg5", "mchg5"), ("up_ratio", "up_ratio")):
        if src in sim:
            d[dst] = _num(sim[src])
    if any(k in sim for k in ("amt", "net", "mchg5")):
        d["road"] = _road_of(d["amt"], d["net_sum"], d["mchg5"])
    if "ang" in sim:
        a = _clip(_num(sim["ang"]), -55, 55)
        d["ang"] = a
        d["style_txt"] = ("偏成长 / 进攻（右打）" if a > 8
                          else ("偏价值 / 防守（左打）" if a < -8
                                else "中性 / 均衡（扶正）"))
    if "pos" in sim:
        p = int(_clip(_num(sim["pos"]), 0, 100))
        d["pos"], d["brake"] = p, 100 - p
    if sim.get("weather"):
        k = sim["weather"]
        for _hi, kind, lb, c1, c2, ic, dy in _WEATHER:
            if kind == k:
                d["weather"] = {"kind": kind, "label": lb, "top": c1,
                                "bottom": c2, "icon": ic, "day": dy}
    if "extreme" in sim:
        d["extreme"] = sim["extreme"] or ""
    else:
        d["extreme"] = _extreme_of(_num(d.get("temp")), d)
    if "scene" in sim:
        d["scene"] = sim["scene"] or None
    d["sim"] = True
    return d


def _pt(cx, cy, r, deg):
    a = math.radians(deg)
    return cx + r * math.cos(a), cy - r * math.sin(a)


def _draw_wheel(c, d):
    c.delete("all")
    w = c.winfo_width()
    h = c.winfo_height()
    w = 544 if w < 60 else w
    h = 380 if h < 60 else h
    cx, cy = w / 2, h * 0.47
    R = min(w * 0.30, h * 0.33)
    ang = _num(d.get("ang"))
    alpha = _num(d.get("alpha"), 0.5)

    # 外圈
    c.create_oval(cx - R - 20, cy - R - 20, cx + R + 20, cy + R + 20,
                  fill="#0b0f14", outline="#20262e", width=2)
    # 左蓝（价值）/ 右紫（成长）彩环
    c.create_arc(cx - R, cy - R, cx + R, cy + R, start=100, extent=160,
                 style="arc", outline="#2f6fb0", width=18)
    c.create_arc(cx - R, cy - R, cx + R, cy + R, start=-80, extent=160,
                 style="arc", outline="#8e5bd0", width=18)
    # 上下装饰缺口
    c.create_arc(cx - R, cy - R, cx + R, cy + R, start=82, extent=16,
                 style="arc", outline="#20262e", width=18)
    c.create_arc(cx - R, cy - R, cx + R, cy + R, start=262, extent=16,
                 style="arc", outline="#20262e", width=18)
    c.create_oval(cx - R + 12, cy - R + 12, cx + R - 12, cy + R - 12,
                  outline="#2b3440", width=1)

    # 12 个刻度
    for k in range(12):
        deg = 90 - k * 30
        p1 = _pt(cx, cy, R - 22, deg)
        p2 = _pt(cx, cy, R - 32, deg)
        c.create_line(*p1, *p2, fill="#3a4653", width=2)

    # 三根辐条（随角度旋转；基线错开，避免与指针重合）
    for base in (30, 150, 270):
        deg = base - ang
        p_out = _pt(cx, cy, R * 0.93, deg)
        p_in = _pt(cx, cy, R * 0.30, deg)
        c.create_line(*p_in, *p_out, fill="#39434f", width=16,
                      capstyle=tk.ROUND)
        c.create_line(*p_in, *p_out, fill="#4d5a68", width=8,
                      capstyle=tk.ROUND)
        c.create_oval(p_out[0] - 9, p_out[1] - 9, p_out[0] + 9, p_out[1] + 9,
                      fill="#5a6775", outline="#20262e")

    # 正上方固定参照三角
    c.create_polygon(cx - 9, cy - R - 34, cx + 9, cy - R - 34, cx, cy - R - 18,
                     fill=_GOLD, outline="")

    # 指针
    tip = _pt(cx, cy, R * 0.86, 90 - ang)
    c.create_line(cx, cy, *tip, fill=_GOLD, width=5, arrow=tk.LAST,
                  arrowshape=(14, 18, 7))
    c.create_oval(tip[0] - 4, tip[1] - 4, tip[0] + 4, tip[1] + 4,
                  fill=_GOLD, outline="")

    # 轮毂
    hub = R * 0.30
    c.create_oval(cx - hub, cy - hub, cx + hub, cy + hub,
                  fill="#161b22", outline=_GOLD, width=2)
    turn = ("右打" if ang > 1 else ("左打" if ang < -1 else "扶正"))
    c.create_text(cx, cy - 12, text=f"{turn} {abs(ang):.0f}°",
                  fill=_GOLD, font=("", 11, "bold"))
    c.create_text(cx, cy + 10, text=f"α{alpha * 100:.0f} β{(1 - alpha) * 100:.0f}",
                  fill=_CYAN, font=("", 9))

    # 左右风格标签
    for deg, txt, col in ((152, "红利", "#7fb3ff"), (180, "消费", "#7fb3ff"),
                          (208, "银行", "#7fb3ff"), (28, "科创", "#d0a6ff"),
                          (0, "小票", "#d0a6ff"), (-28, "半导体", "#d0a6ff")):
        x, y = _pt(cx, cy, R + 34, deg)
        c.create_text(x, y, text=txt, fill=col, font=("", 10, "bold"))

    a = d.get("asset")
    if a:
        c.create_text(cx, h - 34,
                      text=f"{a['name']}  {_num(a.get('pct')):+.2f}%",
                      fill=_FG, font=("", 12, "bold"))
        c.create_text(cx, h - 12,
                      text="◀ 中期趋势（守）        短期动能（攻）▶",
                      fill=_DIM, font=("", 9))
    else:
        c.create_text(cx, h - 34, text=d.get("style_txt", ""),
                      fill=_FG, font=("", 11, "bold"))
        c.create_text(cx, h - 12,
                      text="◀ 价值 · 防守（红利/消费/银行）        成长 · 进攻（科创/小票/半导体）▶",
                      fill=_DIM, font=("", 9))


def _draw_pedals(c, d):
    c.delete("all")
    w = c.winfo_width()
    h = c.winfo_height()
    w = 544 if w < 60 else w
    h = 155 if h < 60 else h
    pos = int(_num(d.get("pos")))
    brake = max(0, 100 - pos)
    evt = " · ".join(d.get("advice", {}).get("events") or [])
    row = d.get("advice", {}).get("row") or (0, 0, "", "", 1, "", _DIM)
    pad = 10
    pw = (w - 3 * pad) // 2
    items = (("🦶 油门 · 仓位（点我上路）", pos, _GREEN,
              f"温度 {_num(d.get('temp')):.0f} → {row[3]} · {row[5]}"
              + (f" · {evt}" if evt else "")),
             ("🛑 刹车 · 清仓（点我休息）", brake, _RED,
              "踩下 = 清掉股票进服务区：咖啡 + 薯片，等情绪修复"))
    for i, (title, val, col, sub) in enumerate(items):
        x0 = pad + i * (pw + pad)
        y0, y1 = pad, h - pad
        x1 = x0 + pw
        c.create_rectangle(x0, y0, x1, y1, fill="#131a22", outline="#2b3440")
        c.create_text(x0 + 12, y0 + 14, anchor="w", text=title,
                      fill=_FG, font=("", 12, "bold"))
        # 踏板槽
        sx0, sy0, sx1, sy1 = x0 + 22, y0 + 38, x0 + 118, y1 - 26
        c.create_rectangle(sx0, sy0, sx1, sy1, fill="#0b0f14",
                           outline="#2b3440")
        depth = (val / 100.0) * max(0, (sy1 - sy0 - 44))
        py = sy0 + 8 + depth
        c.create_rectangle(sx0 + 8, py, sx1 - 8, py + 34, fill=col,
                           outline="#0b0f14", width=2)
        for k in range(4):
            c.create_line(sx0 + 16, py + 8 + k * 6, sx1 - 16, py + 8 + k * 6,
                          fill="#0b0f14")
        c.create_text(sx1 + 18, y0 + 66, anchor="w", text=f"{val:.0f}%",
                      fill=col, font=("", 26, "bold"))
        # 竖向进度条
        bx0, by0, bx1, by1 = x1 - 26, y0 + 38, x1 - 12, y1 - 18
        c.create_rectangle(bx0, by0, bx1, by1, fill="#0b0f14",
                           outline="#2b3440")
        fh = (val / 100.0) * (by1 - by0 - 2)
        if fh > 0:
            c.create_rectangle(bx0 + 1, by1 - 1 - fh, bx1 - 1, by1 - 1,
                               fill=col, outline="")
        c.create_text(x0 + 12, y1 - 14, anchor="w", text=str(sub)[:34],
                      fill=_DIM, font=("", 9))


# ── 路况：静态场景 ──
def _draw_sign(c, x, y, title, sub, color):
    c.create_line(x, y, x, y + 40, fill="#4a5560", width=3)
    c.create_rectangle(x - 70, y - 34, x + 70, y + 4, fill="#12181f",
                       outline=color, width=2)
    c.create_text(x, y - 22, text=title, fill=color, font=("", 10, "bold"))
    c.create_text(x, y - 7, text=sub, fill="#cfd8dc", font=("", 9))


def _draw_barrier(c, w, hy, h, color):
    y = hy + (h - hy) * 0.52
    half = w * 0.26
    x0, x1 = w * 0.5 - half, w * 0.5 + half
    seg = (x1 - x0) / 8
    for i in range(8):
        c.create_rectangle(x0 + i * seg, y, x0 + (i + 1) * seg, y + 12,
                           fill=(color if i % 2 == 0 else "#e0e0e0"),
                           outline="")
    c.create_line(x0 + 6, y + 12, x0 + 6, y + 30, fill="#555", width=3)
    c.create_line(x1 - 6, y + 12, x1 - 6, y + 30, fill="#555", width=3)


# ── 极端气象：静态结构 ──
def _draw_extreme_static(c, w, h, hy, ext):
    if ext == "volcano":
        vx = w * 0.30
        c.create_polygon(vx - w * 0.16, hy, vx, hy - hy * 0.62,
                         vx + w * 0.16, hy, fill="#3a2a24", outline="")
        c.create_polygon(vx - 16, hy - hy * 0.50, vx, hy - hy * 0.60,
                         vx + 16, hy - hy * 0.50, fill="#ff5722", outline="")
        for i in range(5):
            y = hy - hy * 0.52 + i * 5
            c.create_line(vx - 10 - i * 4, y, vx + 10 + i * 4, y,
                          fill="#ff7043", width=2)
        for i in range(4):
            c.create_oval(vx - 30 + i * 4, hy * (0.30 - i * 0.03),
                          vx + 30 - i * 4, hy * (0.48 - i * 0.03),
                          fill="#5d4037", outline="", stipple="gray50")
    elif ext == "tsunami":
        for i in range(3):
            k = 1.0 - i * 0.16
            c.create_polygon(w * 0.52, hy + (h - hy) * 0.1 + i * 12,
                             w * 0.70, hy - hy * 0.10 * k + i * 10,
                             w * 0.92, hy - hy * 0.42 * k + i * 14,
                             w, hy - hy * 0.30 * k + i * 12, w, h,
                             w * 0.52, h,
                             fill=_mix("#0e4a5e", "#b3e5fc", 0.18 * i),
                             outline="")
    elif ext == "war":
        for i, x in enumerate((0.06, 0.92)):
            c.create_polygon(w * x, hy, w * x, hy - hy * 0.30,
                             w * (x + (0.05 if i == 0 else -0.05)),
                             hy - hy * 0.34, w * (x + (0.1 if i == 0 else -0.1)),
                             hy, fill="#241310", outline="")
        for i in range(5):
            c.create_oval(w * (0.1 + i * 0.2) - 18, hy - hy * (0.32 + (i % 3) * 0.05),
                          w * (0.1 + i * 0.2) + 18,
                          hy - hy * (0.22 + (i % 3) * 0.05),
                          fill="#4a2b22", outline="", stipple="gray50")
    elif ext == "earthquake":
        c.create_line(w * 0.10, h - 6, w * 0.34, hy + (h - hy) * 0.45,
                      w * 0.28, h - 20, w * 0.52, hy + (h - hy) * 0.3,
                      w * 0.72, h - 4, fill="#0a0806", width=4)
        for i in range(6):
            x = w * (0.12 + i * 0.14)
            c.create_polygon(x - 12, hy + (h - hy) * 0.72,
                             x + 14, hy + (h - hy) * 0.78,
                             x + 2, hy + (h - hy) * 0.86,
                             fill="#4a3a2a", outline="")


def _draw_extreme_dyn(c, w, h, hy, ext, t, tags="dyn", hot=None):
    """极端气象的动态层：烟火/战火/火山/地震/海啸。

    烟火额外「撒网」：把主线妖股/涨幅最大的票像渔网一样撒到夜空，
    网张开时露出票名与涨幅。
    """
    if ext == "fireworks":
        for b in range(4):
            bx = w * (0.18 + b * 0.22)
            by = hy * (0.30 + 0.10 * (b % 2))
            phase = (t * 0.8 + b * 0.7) % 1.6
            if phase > 1.1:
                continue
            k = phase / 1.1
            for i in range(14):
                a = i * (360 / 14) + b * 12
                r = 6 + 52 * k
                p1 = _pt(bx, by, r * 0.55, a)
                p2 = _pt(bx, by, r, a)
                col = ("#ffd54f", "#ff7043", "#4dd0e1", "#f06292")[i % 4]
                c.create_line(*p1, *p2, fill=col, width=2, tags=tags)
            c.create_oval(bx - 3, by - 3, bx + 3, by + 3, fill="#fff59d",
                          outline="", tags=tags)
        # 🎆 撒网：热点票随烟花张开成网
        for i, (nm, pct) in enumerate((hot or [])[:5]):
            ph = (t * 0.22 + i * 0.2) % 1.0
            if ph < 0.12:
                continue
            cx = w * (0.16 + 0.17 * i)
            cy = hy * (0.26 + 0.14 * (i % 3))
            R = 14 + 62 * ph
            col = ("#ffd54f", "#ff8a65", "#4dd0e1", "#f06292",
                   "#b39ddb")[i % 5]
            for rr in (R * 0.55, R * 0.8, R):       # 网圈
                c.create_oval(cx - rr, cy - rr * 0.72, cx + rr, cy + rr * 0.72,
                              outline=col, dash=(2, 4), tags=tags)
            for k in range(10):                     # 网线
                a = k * 36 + t * 18
                p2 = _pt(cx, cy, R, a)
                c.create_line(cx, cy, p2[0], cy + (p2[1] - cy) * 0.72,
                              fill=col, dash=(1, 5), tags=tags)
            if ph > 0.35:                           # 网张开后显示票名
                c.create_text(cx, cy - R * 0.72 - 9,
                              text=f"{nm} {pct:+.1f}%", fill=col,
                              font=("", 9, "bold"), tags=tags)
    elif ext == "war":
        for i in range(9):
            x = (i * 137 + t * 90) % w
            y = hy * (0.16 + ((i * 37) % 40) / 100.0)
            ln = 26 + (i % 3) * 16
            c.create_line(x, y, x + ln, y + 8, fill="#ffb300", width=2,
                          tags=tags)
        for i in range(4):
            fx = w * (0.14 + i * 0.24)
            fy = hy + (h - hy) * 0.42
            r = 14 + 6 * math.sin(t * 7 + i)
            c.create_oval(fx - r, fy - r, fx + r, fy + r, fill="#ff5722",
                          outline="", stipple="gray50", tags=tags)
            c.create_oval(fx - r * 2.2, fy - r * 1.6, fx + r * 2.2, fy + r * 0.6,
                          fill="#3a2a22", outline="", stipple="gray25",
                          tags=tags)
    elif ext == "volcano":
        vx = w * 0.30
        for i in range(10):
            yy = hy * 0.20 + ((i * 13 + t * 24) % (hy * 0.36))
            c.create_oval(vx - 26 + math.sin(t + i) * 12, yy,
                          vx + 26 + math.sin(t + i) * 12, yy + 14,
                          fill="#5d4a42", outline="", stipple="gray50",
                          tags=tags)
        for i in range(9):
            x = vx + math.sin(t * 2 + i) * (20 + i * 6)
            y = hy - hy * 0.55 + ((t * 70 + i * 26) % (hy * 0.5))
            c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#ffab40",
                          outline="", tags=tags)
    elif ext == "earthquake":
        j = math.sin(t * 22) * 3
        for i in range(7):
            x = w * (0.08 + i * 0.13)
            c.create_line(x + j, hy + (h - hy) * 0.55,
                          x + j + 10, hy + (h - hy) * 0.95,
                          fill="#ffca28", width=2, tags=tags)
        for i in range(5):
            x = (i * 191 + t * 40) % w
            y = hy + ((i * 73 + t * 160) % (h - hy))
            c.create_oval(x, y, x + 4, y + 4, fill="#8d6e63", outline="",
                          tags=tags)
    elif ext == "tsunami":
        for i in range(3):
            base = h * 0.55 + i * 26
            pts = []
            for k in range(41):
                x = w * 0.5 + (w * 0.5) * k / 40
                y = base - 40 + 26 * math.sin(k * 0.35 + t * 1.6 + i)
                pts.append((x, y))
            c.create_line(*[v for p in pts for v in p], fill="#b3e5fc",
                          width=4 + i * 2, smooth=True, tags=tags)
            for k in range(6):
                x = w * 0.55 + ((k * 47 + t * 60 * (1 + i * 0.3)) % (w * 0.45))
                c.create_oval(x, base - 30 + 18 * math.sin(k + t), x + 6,
                              base - 24 + 18 * math.sin(k + t),
                              fill="#e1f5fe", outline="", tags=tags)


def _scene_names():
    return list(getattr(_cs, "SCENES", []) or [])


def _draw_scene(c, w, hy, name, t, state):
    """把气候场景库的景色铺在「挡风玻璃」区域（天空部分）。"""
    if _cs is None:
        return False
    try:
        _cs.draw(c, w, hy, name, 1.0, t, state)
        return True
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════
# 导出：PIL 自绘帧 → 动图 GIF（录制 / 微信表情包）
# 说明：macOS 未授权屏幕录制，这里不用截屏，直接按驾驶数据重绘每一帧。
# ══════════════════════════════════════════════════════════════
_FONT_CACHE = {}


def _pil_font(size):
    from PIL import ImageFont
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    font = None
    for p in ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
              "/System/Library/Fonts/Hiragino Sans GB.ttc",
              "/Library/Fonts/Arial Unicode.ttf"):
        try:
            font = ImageFont.truetype(p, size)
            break
        except Exception:
            continue
    _FONT_CACHE[size] = font or ImageFont.load_default()
    return _FONT_CACHE[size]


def _pil_wheel(dr, cx, cy, R, ang):
    dr.ellipse([cx - R - 9, cy - R - 9, cx + R + 9, cy + R + 9],
               outline="#20262e", width=3)
    dr.arc([cx - R, cy - R, cx + R, cy + R], 100, 260, fill="#2f6fb0", width=10)
    dr.arc([cx - R, cy - R, cx + R, cy + R], -80, 80, fill="#8e5bd0", width=10)
    for base in (30, 150, 270):
        deg = math.radians(base - ang)
        dr.line([cx, cy, cx + R * 0.9 * math.cos(deg),
                 cy - R * 0.9 * math.sin(deg)], fill="#4d5a68", width=9)
    a = math.radians(90 - ang)
    dr.line([cx, cy, cx + R * 0.84 * math.cos(a),
             cy - R * 0.84 * math.sin(a)], fill="#ffd54f", width=4)
    dr.ellipse([cx - R * 0.26, cy - R * 0.26, cx + R * 0.26, cy + R * 0.26],
               fill="#161b22", outline="#ffd54f", width=2)


def _pil_frame(d, W, H, t, emoji=False):
    from PIL import Image, ImageDraw, ImageFont
    weather = d.get("weather") or _weather_of(_num(d.get("temp"), 50))
    ext = d.get("extreme") or ""
    top = _EXTREME[ext]["top"] if ext in _EXTREME else weather["top"]
    bot = _EXTREME[ext]["bottom"] if ext in _EXTREME else weather["bottom"]
    sky = int(H * (0.50 if emoji else 0.55))
    img = Image.new("RGB", (W, H), top)
    dr = ImageDraw.Draw(img)
    for y in range(sky):
        dr.line([(0, y), (W, y)], fill=_mix(top, bot, y / max(1, sky - 1)))

    kind = weather["kind"]
    if kind in ("sun", "clear", "heat", "blaze") and ext not in ("volcano", "war"):
        sx, sy = W * 0.80, sky * 0.30
        col = "#ff8f00" if kind in ("heat", "blaze") else "#ffd54f"
        dr.ellipse([sx - 34, sy - 34, sx + 34, sy + 34], fill=col)
        dr.ellipse([sx - 19, sy - 19, sx + 19, sy + 19], fill="#fff3c4")
    if kind in ("cloud", "wind", "rain", "storm", "snow"):
        for i in range(3):
            cw = 60 + i * 22
            cx = (i * W * 0.35 + t * (18 + i * 9)) % (W + cw) - cw
            cy = sky * (0.16 + 0.14 * i)
            dr.ellipse([cx, cy, cx + cw, cy + 20],
                       fill="#2b3a46" if kind in ("rain", "storm", "snow")
                       else "#33475a")
    if kind in ("rain", "storm", "snow"):
        for i in range(36):
            if kind == "snow":
                x = (i * 71 + t * 24) % W
                y = (i * 43 + t * 40) % sky
                dr.ellipse([x, y, x + 3, y + 3], fill="#e3f2fd")
            else:
                x = (i * 67 + t * 210) % (W + 40) - 20
                y = (i * 37 + t * 300) % (sky + 30)
                dr.line([(x, y), (x - 4, y + 13)], fill="#7fb3d5", width=1)
    if kind in ("storm", "blaze") and int(t * 6) % 17 == 0:
        lx = W * 0.70
        dr.line([(lx, sky * 0.1), (lx - 12, sky * 0.5), (lx + 4, sky * 0.55),
                 (lx - 8, sky * 0.9)], fill="#fff59d", width=3)

    if ext == "fireworks":
        for b in range(4):
            bx, by = W * (0.18 + b * 0.22), sky * (0.28 + 0.1 * (b % 2))
            ph = (t * 0.55 + b * 0.4) % 1.6
            if ph > 1.1:
                continue
            k = ph / 1.1
            for i in range(12):
                a = math.radians(i * 30 + b * 10)
                r0, r1 = 4 + 40 * k * 0.55, 4 + 40 * k
                dr.line([bx + math.cos(a) * r0, by + math.sin(a) * r0,
                         bx + math.cos(a) * r1, by + math.sin(a) * r1],
                        fill=("#ffd54f", "#ff7043", "#4dd0e1")[i % 3], width=2)
    elif ext == "war":
        for i in range(8):
            x = (i * 113 + t * 90) % W
            y = sky * (0.15 + ((i * 31) % 40) / 100.0)
            dr.line([(x, y), (x + 28, y + 6)], fill="#ffb300", width=2)
        for i in range(4):
            fx, fy = W * (0.14 + i * 0.24), sky * 0.92
            r = 12 + 6 * math.sin(t * 5 + i)
            dr.ellipse([fx - r, fy - r, fx + r, fy + r], fill="#ff5722")
    elif ext == "volcano":
        vx = W * 0.30
        dr.polygon([(vx - W * 0.14, sky), (vx, sky * 0.30),
                    (vx + W * 0.14, sky)], fill="#3a2a24")
        dr.polygon([(vx - 12, sky * 0.44), (vx, sky * 0.31),
                    (vx + 12, sky * 0.44)], fill="#ff5722")
        for i in range(8):
            yy = sky * 0.18 + ((i * 13 + t * 22) % (sky * 0.4))
            dr.ellipse([vx - 20 + math.sin(t + i) * 9, yy,
                        vx + 20 + math.sin(t + i) * 9, yy + 11],
                       fill="#5d4a42")
    elif ext == "tsunami":
        for i in range(3):
            pts = []
            for k in range(25):
                x = W * 0.5 + W * 0.5 * k / 24
                y = sky * (0.95 - 0.32 * (1 - i * 0.16)) + 16 * math.sin(
                    k * 0.6 + t * 1.6 + i)
                pts.append((x, y))
            pts += [(W, H), (W * 0.5, H)]
            dr.polygon(pts, fill=_mix("#0e4a5e", "#b3e5fc", 0.2 * i))
    elif ext == "earthquake":
        for i in range(6):
            x = W * (0.1 + i * 0.15) + math.sin(t * 20) * 2
            dr.line([(x, sky * 0.92), (x + 8, H)], fill="#ffca28", width=2)

    dr.rectangle([0, sky, W, H], fill="#1a2420")
    road = d.get("road") or {"kind": "road"}
    hx = W // 2
    if road.get("kind") == "highway":
        dr.polygon([(hx - 28, sky), (hx + 28, sky), (W * 1.2, H),
                    (-W * 0.2, H)], fill="#20252a")
        dr.polygon([(hx - 20, sky), (hx + 20, sky), (W, H), (0, H)],
                   fill="#262b30")
        for k in range(6):
            p = (k / 6.0 + (t * 0.4) % 1.0) % 1.0
            y0 = sky + (H - sky) * p ** 2
            y1 = sky + (H - sky) * min(1.0, p + 0.05) ** 2
            dr.line([(hx, y0), (hx, y1)], fill="#e0e0e0",
                    width=max(1, int(1 + 5 * p)))
    else:
        dr.polygon([(hx - 9, sky), (hx + 9, sky), (W * 0.76, H),
                    (W * 0.24, H)], fill="#3a3028")
        for k in range(6):
            p = (k / 6.0 + (t * 0.3) % 1.0) % 1.0
            y = sky + (H - sky) * p ** 1.5
            cx = hx + (W * 0.5 - hx) * p
            r = 2 + 4 * p
            dr.ellipse([cx - r, y - r * 0.6, cx + r, y + r * 0.6],
                       fill="#6d5a45")
    dr.polygon([(W * 0.34, H), (W * 0.42, H - 18), (W * 0.58, H - 18),
                (W * 0.66, H)], fill="#5c1414")

    # ── 车流（与主界面同一套车型/大小/速度规则）──
    cars = d.get("cars") or []
    if cars:
        try:
            f_car = ImageFont.truetype("/System/Library/Fonts/PingFang.ttc",
                                       max(12, int(H * 0.036)))
        except Exception:
            f_car = None
        for i, car in enumerate(cars):
            lane = i % 2
            y = int(sky + (H - sky) * (0.48 if lane == 0 else 0.80))
            spd = 0.4 + min(2.0, abs(_num(car.get("pct"))) / 4.0)
            x = int((i * 137 + (t * 70 * spd if lane == 0 else -t * 60 * spd))
                    % (W + 160)) - 80
            sz = (9 + 15 * float(car.get("size", 1.0))) * (0.72 if lane == 0 else 1.0)
            col = car.get("color", "#ef5350")
            w2, h2 = sz * 1.7, sz * 0.62
            dr.rounded_rectangle([x - w2, y - h2, x + w2, y], radius=3, fill=col)
            dr.rectangle([x - w2 * 0.45, y - h2 * 1.7, x + w2 * 0.32, y - h2 * 0.8],
                         fill=col)
            dr.ellipse([x - w2 * 0.8, y - 2, x - w2 * 0.45, y + 5], fill="#11161c")
            dr.ellipse([x + w2 * 0.45, y - 2, x + w2 * 0.8, y + 5], fill="#11161c")
            if f_car and car.get("kind") in ("race", "rocket"):
                dr.text((x, y - h2 * 2.1), _plain(str(car.get("label"))[:6]),
                        fill=col, font=f_car, anchor="ma")
    return img


def _plain(s):
    """去掉 emoji / 特殊符号（PIL 的 Arial Unicode 没有这些字形）。"""
    s = str(s).replace("·", "/").replace("｜", " | ")
    out = []
    for ch in s:
        o = ord(ch)
        if o >= 0x1F000 or 0x2190 <= o <= 0x2BFF or o in (0x25A0, 0x25CF):
            continue
        out.append(ch)
    return "".join(out)


def _pil_hud(dr, d, W, H, emoji=False):
    a = d.get("asset")
    temp = _num(d.get("temp"), 50)
    pos = int(_num(d.get("pos")))
    ang = _num(d.get("ang"))
    weather = d.get("weather") or {}
    ext = d.get("extreme") or ""
    gold, fg, dim = "#ffd54f", "#e6edf3", "#8b949e"
    dark = "#0b0f14"

    def _t(xy, txt, font, fill, anchor=None):
        dr.text(xy, _plain(txt), font=font, fill=fill, anchor=anchor,
                stroke_width=2, stroke_fill=dark)

    if emoji:
        _pil_wheel(dr, W * 0.5, H * 0.48, 56, ang)
        _t((8, 4), f"{temp:.0f}°", _pil_font(26), gold)
        _t((8, 36), weather.get("label", "")[:9], _pil_font(12), fg)
        name = (a["name"] if a else (d.get("stage") or ""))
        _t((8, 52), name[:10], _pil_font(10), dim)
        _t((W / 2, H - 10), f"油门 {pos}%", _pil_font(13), "#26a69a",
           anchor="mm")
        return
    f_big, f_mid, f_sm = _pil_font(38), _pil_font(16), _pil_font(12)
    f_up, f_up2 = _pil_font(21), _pil_font(17)      # 左上角三行（+5）
    _pil_wheel(dr, W * 0.17, H * 0.86, 100, ang)
    wl = weather.get("label", "")
    if ext in _EXTREME:
        wl = f"{wl} + {_EXTREME[ext]['label']}"
    _t((16, 12), f"{temp:.0f}° 市场温度", f_big, gold)
    _t((18, 66), wl[:24], f_up, fg)
    _t((18, 98), f"路况：{(d.get('road') or {}).get('label', '')}", f_up, gold)
    if a:
        _t((18, 130), f"{a['kind']} · {a['name']}  {a['pct']:+.2f}%", f_up2, fg)
    else:
        _t((18, 130), f"情绪周期：{d.get('stage', '')} ｜ "
                      f"成交额 {_num(d.get('amt')):.0f} 亿", f_up2, fg)
    _t((W - 16, 14), f"油门 {pos}%", f_mid, "#26a69a", anchor="ra")
    _t((W - 16, 44), f"刹车 {100 - pos}%", f_sm, "#ef5350", anchor="ra")
    _t((W - 16, 64), d.get("style_txt", "")[:18], f_sm, fg, anchor="ra")
    _t((W - 16, H - 22), str(d.get("date") or ""), f_sm, dim, anchor="rs")


def _pil_screen(d, info_text="", badge_text="", W=1360, H=1000, t=0.0, fs=13):
    """整屏录制帧：页头 + 路况 + 方向盘 + 油门刹车 + 说明文字 + 页脚（不含软件 tab 行）。"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (W, H), _BG)
    dr = ImageDraw.Draw(img)

    def _f(sz, bold=False):
        try:
            name = ("/System/Library/Fonts/PingFang.ttc"
                    if os.path.exists("/System/Library/Fonts/PingFang.ttc")
                    else "/System/Library/Fonts/STHeiti Medium.ttc")
            return ImageFont.truetype(name, sz)
        except Exception:
            return ImageFont.load_default()

    f_h = _f(15); f_t = _f(13); f_n = _f(max(10, int(fs))); f_s = _f(10); f_big = _f(30)

    # ── 页头：方向盘标题 + 状态徽标（不带软件 tab 行）──
    dr.rectangle([0, 0, W, 48], fill=_PANEL)
    dr.text((12, 16), "图形方向盘 · 驾驶模拟", fill=_GOLD, font=f_h)
    dr.text((250, 20), badge_text[:46], fill=_FG, font=f_t)
    tag = f"操盘计划 / 全市场驾驶舱 / 方向盘 ｜ {d.get('date') or ''}"
    dr.text((W - 12, 20), tag, fill=_DIM, font=f_s, anchor="ra")

    # ── 前方路况 ──
    try:
        road_img = _pil_frame(d, W - 16, 352, t)
        img.paste(road_img, (8, 56))
        dr.rectangle([8, 56, W - 8, 408], outline="#30363d")
    except Exception:
        pass

    # ── 方向盘 ──
    cx, cy, R = 300, 622, 166
    dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline="#30363d", width=18)
    dr.ellipse([cx - R + 14, cy - R + 14, cx + R - 14, cy + R - 14],
               outline="#1f2630", width=2)
    ang = _num(d.get("ang"))
    for k in range(3):
        a = math.radians(ang + k * 120)
        dr.line([cx + math.cos(a) * 38, cy + math.sin(a) * 38,
                 cx + math.cos(a) * (R - 16), cy + math.sin(a) * (R - 16)],
                fill="#5c6bc0", width=26)
    dr.ellipse([cx - 52, cy - 52, cx + 52, cy + 52], fill="#12161c",
               outline=_GOLD, width=3)
    dr.text((cx, cy - 9), f"仓位 {_num(d.get('pos')):.0f}%", fill=_GOLD,
            font=f_t, anchor="mm")
    dr.text((cx, cy + 14), f"α {_num(d.get('alpha')):.2f} · β {_num(d.get('beta')):.2f}",
            fill=_DIM, font=f_s, anchor="mm")
    dr.text((cx, cy + R + 22), f"方向盘角度 {ang:+.0f}°（左=价值防守 / 右=成长进攻）",
            fill=_DIM, font=f_s, anchor="ma")

    # ── 油门 / 刹车 ──
    for i, (lab, val, col) in enumerate((
            ("油门 · 建议仓位（点我上路）", _num(d.get("pos")), _GREEN),
            ("刹车 · 清仓休息（点我休息）", _num(d.get("brake")), _RED))):
        x0 = 20 + i * 288
        x1 = x0 + 268
        dr.rounded_rectangle([x0, 826, x1, 950], radius=12, fill=_CARD,
                             outline="#30363d")
        dr.text((x0 + 14, 836), lab, fill=_DIM, font=f_s)
        dr.text((x0 + 14, 870), f"{val:.0f}%", fill=col, font=f_big)
        dr.rectangle([x0 + 14, 926, x1 - 14, 936], fill="#20262e")
        dr.rectangle([x0 + 14, 926, x0 + 14 + (x1 - x0 - 28) * min(1.0, val / 100.0),
                      936], fill=col)

    # ── 右侧说明文字 ──
    def _wrap(txt, px, font):
        out = []
        for raw in txt.splitlines():
            cur = ""
            for ch in raw:
                if dr.textlength(cur + ch, font=font) <= px:
                    cur += ch
                else:
                    out.append(cur)
                    cur = ch
            out.append(cur)
        return out

    lines = [ln for ln in _wrap(info_text or "", 700, f_n) if ln.strip()][:46]
    # 去掉 emoji（PingFang 没有彩色 emoji，会画成方块）
    lines = ["".join(ch for ch in ln if ord(ch) < 0x1F000) for ln in lines]
    dr.rounded_rectangle([572, 426, W - 14, 966], radius=6, fill=_PANEL,
                         outline="#30363d")
    if lines:
        dr.multiline_text((588, 440), "\n".join(lines), fill=_FG, font=f_n,
                          spacing=5)

    # ── 页脚：图例 + 说明 ──
    dr.rectangle([0, H - 34, W, H], fill="#0b0f14")
    dr.text((12, H - 25),
            "车越大=资金越强 ｜ 越快=涨幅越大 ｜ 每 1000 亿 +1 辆 ｜ "
            "赛车=龙头/妖股 ｜ 战车=国家队 ｜ 车越多=大盘成交额越大",
            fill=_DIM, font=f_s)
    dr.text((W - 12, H - 25), "数据来自当日存档快照 · 非投资建议",
            fill="#5c6b78", font=f_s, anchor="ra")
    return img


def _render_gif(d, emoji=False, info_text="", badge_text="", fs=13):
    """生成动画帧：录制 / 表情包都用「整屏同一套构图」，保证和页面上看到的一致。"""
    from PIL import Image
    if emoji:
        size, fps, n = 240, 10, 18          # 微信表情包：240×240（整屏等比缩放）
        frames = []
        for i in range(n):
            t = i / float(fps) * 1.5
            page = _pil_screen(d, info_text, badge_text, 1360, 1004, t, fs)
            h = max(1, int(round(size * page.height / page.width)))
            small = page.resize((size, h), Image.LANCZOS)
            canvas = Image.new("RGB", (size, size), (13, 17, 23))
            canvas.paste(small, (0, (size - h) // 2))
            frames.append(canvas)
        return frames, fps
    W, H = 1360, 1004
    fps, n = 10, 20
    frames = []
    for i in range(n):
        img = _pil_screen(d, info_text, badge_text, W, H, i / float(fps), fs)
        frames.append(img.resize((1020, 753)))
    return frames, fps


class _Calendar(tk.Frame):
    """轻量月历：‹ 2026年10月 › + 日期格；有存档的日期标绿。"""

    WEEK = ("一", "二", "三", "四", "五", "六", "日")

    def __init__(self, parent, marks=(), on_pick=None, bg=_BG):
        super().__init__(parent, bg=bg)
        self.marks = set(marks or ())
        self.on_pick = on_pick
        now = datetime.now()
        self.year, self.month = now.year, now.month
        self.sel = now.strftime("%Y-%m-%d")
        head = tk.Frame(self, bg=bg)
        head.pack(fill=tk.X, pady=(0, 4))
        tk.Button(head, text="‹", command=lambda: self._shift(-1), bg=_CARD,
                  fg=_FG, relief="flat", font=("", 12, "bold"), width=3,
                  cursor="hand2").pack(side=tk.LEFT)
        tk.Button(head, text="›", command=lambda: self._shift(1), bg=_CARD,
                  fg=_FG, relief="flat", font=("", 12, "bold"), width=3,
                  cursor="hand2").pack(side=tk.RIGHT)
        self.lb_mon = tk.Label(head, text="", bg=bg, fg=_GOLD,
                               font=("", 12, "bold"))
        self.lb_mon.pack(side=tk.LEFT, expand=True)
        self.grid_fr = tk.Frame(self, bg=bg)
        self.grid_fr.pack()
        self.lb_sel = tk.Label(self, text="", bg=bg, fg=_CYAN, font=("", 10))
        self.lb_sel.pack(pady=(6, 0))
        self._draw()

    def _shift(self, d):
        m = self.month - 1 + d
        self.year += m // 12
        self.month = m % 12 + 1
        self._draw()

    def _draw(self):
        import calendar as _cm
        for w in self.grid_fr.winfo_children():
            w.destroy()
        self.lb_mon.config(text=f"{self.year} 年 {self.month} 月")
        for i, wd in enumerate(self.WEEK):
            tk.Label(self.grid_fr, text=wd, bg=self.cget("bg"),
                     fg=("#ef9a9a" if i >= 5 else _DIM),
                     font=("", 9)).grid(row=0, column=i, padx=1, pady=(0, 2))
        first_wd = datetime(self.year, self.month, 1).weekday()
        ndays = _cm.monthrange(self.year, self.month)[1]
        today = datetime.now().strftime("%Y-%m-%d")
        r, c = 1, first_wd
        for day in range(1, ndays + 1):
            ds = f"{self.year:04d}-{self.month:02d}-{day:02d}"
            future = ds > today
            weekend = datetime(self.year, self.month, day).weekday() >= 5
            has = ds in self.marks
            sel = ds == self.sel
            bg = "#2f6fb0" if sel else (_PANEL if not future else self.cget("bg"))
            fg = _FG if not future else "#4a5563"
            if weekend and not sel:
                fg = "#7d8896"
            if has and not sel:
                fg = _GREEN
            lb = tk.Label(self.grid_fr, text=str(day), bg=bg, fg=fg,
                          font=("", 10, "bold" if has else "normal"),
                          width=4, pady=1,
                          cursor=("arrow" if future else "hand2"))
            lb.grid(row=r, column=c, padx=1, pady=1)
            if not future:
                lb.bind("<Button-1>", lambda e, d=ds: self._pick(d))
            c += 1
            if c > 6:
                c, r = 0, r + 1
        tip = f"已选 {self.sel}"
        tip += "（有当日存档 · 精确）" if self.sel in self.marks \
            else "（无存档 → 用 API 日线推算）"
        self.lb_sel.config(text=tip)

    def _pick(self, ds):
        self.sel = ds
        self._draw()
        if callable(self.on_pick):
            self.on_pick(ds)


class _Steering:
    """叠加在「全市场驾驶舱」Tab 上的图形方向盘。"""


    def __init__(self, parent, get_snap, get_full=None, popup=False,
                 mode="main", ene_items=None, ene_cache=None, quant=None):
        self.parent = parent
        self.get_snap = get_snap
        self.get_full = get_full
        self.popup = popup
        self.mode = mode              # "main" 主线妖股 / "ene" ENE / "quant" 量化
        self.ene_items = list(ene_items or [])
        self.ene_cache = dict(ene_cache or {})
        self.ene_rows = []
        self.ene_busy = False
        self._ene_after = None
        self.quant = dict(quant or {})      # 📚 量化指标包
        self.qopts = {"side": "自动", "ab": "自动"}
        self.t = 0.0
        self._alive = True
        self.d = {}
        self._geom = None
        self.sim = {}                 # 🧪 模拟覆盖项
        self.hist_snap = None         # 🕰 历史存档快照
        self.hist_api = None          # 🕰 无存档日：API 推算的驾驶数据
        self.hist_date = ""
        self.asset = None             # 右下角选中的标的（asset_drive 结果）
        self.scene = None             # 场景（气候场景库）
        self.scene_state = {}
        self.parked = False           # 🅿 踩刹车 → 清仓进服务区
        self.full = False             # ⛶ 路况全屏
        self.fs = load_font_size()    # 说明文字字号（可调）
        self._last_cars = []          # 🚗 最近一次大盘车流（标的模式沿用）
        self.lists = load_lists()
        self._q = queue.Queue()       # 后台线程 → 主线程回调队列
        # 🎵 背景音乐（默认关闭，每次启动都不自动播）
        self.music = _dm.DriveMusic() if _dm is not None else None
        self.frame = tk.Frame(parent, bg=_BG)
        self.frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame.lift()
        self._build()
        self.reload()
        if self.mode == "ene":
            self.frame.after(120, self._ene_load)
        self.frame.after(90, self._tick)

    @property
    def alive(self):
        return self._alive

    # ── 界面骨架 ──
    def _build(self):
        head = tk.Frame(self.frame, bg=_PANEL)
        head.pack(fill=tk.X)
        tk.Label(head, text=("📚 量化方向盘 · 广度/量能/风格" if self.mode == "quant"
                             else "📐 ENE 方向盘 · 低位车流" if self.mode == "ene"
                             else "🎡 图形方向盘 · 驾驶模拟"),
                 bg=_PANEL, fg=_GOLD,
                 font=("", 13, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        self.badge = tk.Label(head, text="", bg=_PANEL, fg=_FG,
                              font=("", 12, "bold"))
        self.badge.pack(side=tk.LEFT, padx=12)
        tk.Button(head, text=("✖ 关闭" if self.popup else "↩ 返回驾驶舱"),
                  command=self.close, bg=_CARD,
                  fg=_FG, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=8, pady=4)
        # 🎵 音乐：默认关，点一下打开 / 再点关闭（按路况自动切曲）
        self.btn_music = tk.Button(head, text="🎵 音乐 关",
                                   command=self._toggle_music, bg=_CARD,
                                   fg=_DIM, relief="flat", font=("", 11),
                                   padx=10)
        self.btn_music.pack(side=tk.RIGHT, padx=4, pady=4)
        self.btn_music.configure(fg=_DIM)
        b_lib = tk.Button(head, text="🎼 曲库", command=self._open_music,
                          bg=_CARD, fg=_CYAN, relief="flat", font=("", 11),
                          padx=10)
        b_lib.pack(side=tk.RIGHT, padx=4, pady=4)
        b_lib.configure(fg=_CYAN)
        tk.Button(head, text="🔄 刷新数据", command=self.reload, bg=_CARD,
                  fg=_CYAN, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="🅿 休息站", command=self._toggle_park, bg=_CARD,
                  fg=_ORANGE, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="🧪 模拟", command=self._open_sim, bg=_CARD,
                  fg=_PURPLE, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="🕰 历史", command=self._open_hist, bg=_CARD,
                  fg=_BLUE, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="🎬 录制", command=self._record, bg=_CARD,
                  fg=_GREEN, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="💟 表情包", command=self._emoji, bg=_CARD,
                  fg=_RED, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="⛶ 全屏", command=self._toggle_full, bg=_CARD,
                  fg=_FG, relief="flat", font=("", 11), padx=10).pack(
            side=tk.RIGHT, padx=4, pady=4)
        self.btn_sel = tk.Button(head, text="▾ 标的栏",
                                 command=self._toggle_sel, bg=_CARD,
                                 fg=_FG, relief="flat", font=("", 11), padx=10)
        self.btn_sel.pack(side=tk.RIGHT, padx=4, pady=4)
        tk.Button(head, text="A+", command=lambda: self._font_step(1), bg=_CARD,
                  fg=_FG, relief="flat", font=("", 11, "bold"), padx=8).pack(
            side=tk.RIGHT, padx=(4, 0), pady=4)
        tk.Button(head, text="A−", command=lambda: self._font_step(-1), bg=_CARD,
                  fg=_FG, relief="flat", font=("", 11, "bold"), padx=8).pack(
            side=tk.RIGHT, padx=0, pady=4)

        body = tk.Frame(self.frame, bg=_BG)
        body.pack(fill=tk.BOTH, expand=True)
        self.head, self.body = head, body

        # 前方路况：横贯整屏，模拟「挡风玻璃」
        self.road = tk.Canvas(body, bg=_PANEL, highlightthickness=0, height=300)
        self.road.pack(fill=tk.X, padx=8, pady=(6, 0))
        self.road.bind("<Configure>", lambda e: self._draw_road_static())
        if self.mode == "ene":            # 点车 → 该股 ENE 图
            self.road.bind("<Button-1>", self._on_road_click)
            try:
                self.road.configure(cursor="hand2")
            except Exception:
                pass

        bottom = tk.Frame(body, bg=_BG)
        bottom.pack(fill=tk.BOTH, expand=True)
        self.bottom = bottom
        left = tk.Frame(bottom, bg=_BG, width=560)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(8, 4), pady=6)
        left.pack_propagate(False)
        right = tk.Frame(bottom, bg=_BG)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True,
                   padx=(4, 8), pady=6)

        self.wheel = tk.Canvas(left, width=544, height=380, bg=_PANEL,
                               highlightthickness=0)
        self.wheel.pack()
        self.pedal = tk.Canvas(left, width=544, height=155, bg=_PANEL,
                               highlightthickness=0)
        self.pedal.pack(pady=(6, 0))
        self.pedal.bind("<Button-1>", self._on_pedal)
        # 首次布局前 winfo_width() 只有 1，等真实尺寸出来再重绘
        self.wheel.bind("<Configure>", lambda e: self._draw_wheel_all())
        self.pedal.bind("<Configure>", lambda e: self._draw_wheel_all())

        # 右下角：5 个标的下拉框（板块 / 个股 / 国家队 / 成长周期红利 / 国际资产）
        self.sel = tk.Frame(right, bg=_CARD)
        self.sel.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        tk.Label(self.sel, text="📌 切换标的（按该标的自身数据 + 情绪生成驾驶图）",
                 bg=_CARD, fg=_GOLD, font=("", 10, "bold")).pack(
            anchor="w", padx=8, pady=(4, 2))
        self._boxes = {}
        self._rows = {}
        self.active_kind = None
        self.active_val = ""
        self._box_state = tk.Label(self.sel, text="当前激活：— 全市场 —（未选标的）",
                                   bg=_PANEL, fg=_DIM, font=("", 10, "bold"),
                                   anchor="w")
        self._box_state.pack(fill=tk.X, padx=8, pady=(2, 4))
        for kind in ("板块", "个股", "国家队", "成长周期红利", "国际资产"):
            row = tk.Frame(self.sel, bg=_CARD, highlightthickness=1,
                           highlightbackground=_CARD)
            row.pack(fill=tk.X, padx=6, pady=0)
            lb = tk.Label(row, text=f"○ {kind}", bg=_CARD, fg=_DIM, width=11,
                          anchor="w", font=("", 10))
            lb.pack(side=tk.LEFT)
            cb = _Drop(row, ["— 全市场 —"] + self.lists.get(kind, []),
                       width=24, on_select=lambda k=kind: self._on_pick(k))
            cb.set("— 全市场 —")
            cb.pack(side=tk.LEFT, padx=4)
            tk.Button(row, text="✎", command=lambda k=kind: self._manage(k),
                      bg="#17293d", fg=_GOLD, relief="flat",
                      activebackground="#22405e", bd=0, font=("", 10),
                      padx=7, pady=1, cursor="hand2").pack(side=tk.LEFT)
            tk.Button(row, text="🔄", command=lambda k=kind: self._on_pick(k),
                      bg="#17293d", fg=_CYAN, relief="flat",
                      activebackground="#22405e", bd=0, font=("", 10),
                      padx=6, pady=1, cursor="hand2").pack(side=tk.LEFT, padx=2)
            self._boxes[kind] = cb
            self._rows[kind] = (row, lb)
        tk.Button(self.sel, text="↺ 回到全市场（清空标的/模拟/历史）",
                  command=self._reset_all, bg=_PANEL, fg=_CYAN,
                  relief="flat", font=("", 10)).pack(anchor="e", padx=8,
                                                     pady=(0, 4))

        self.info = tk.Text(right, height=13, bg=_PANEL, fg=_FG, bd=0,
                            font=("", 11), wrap="word", padx=10, pady=6,
                            insertwidth=0, cursor="arrow")
        self.info.pack(fill=tk.BOTH, expand=True)
        # 面板变矮时可滚动查看全文
        self.info.bind("<MouseWheel>", lambda e: (
            self.info.yview_scroll(-1 if getattr(e, "delta", 0) > 0 else 1, "units"),
            "break")[1])
        # 主线个股：龙头 / 中军 / 妖股（放在油门刹车右侧，点名字 → 切换成该股驾驶舱）
        self.hot = tk.Frame(right, bg=_PANEL)
        self.hot.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 0), before=self.info)
        self.info.tag_configure("h", foreground=_GOLD,
                                font=("", 11, "bold"))
        self.info.tag_configure("k", foreground=_FG, font=("", 11))
        self.info.tag_configure("up", foreground=_RED)
        self.info.tag_configure("dn", foreground=_GREEN)
        self.info.tag_configure("warn", foreground=_ORANGE)
        self.info.tag_configure("ok", foreground=_GREEN)
        self.info.tag_configure("danger", foreground=_RED,
                                font=("", 11, "bold"))
        self.info.tag_configure("dim", foreground=_DIM, font=("", 10))
        self.info.configure(state="disabled")
        self._apply_font()

    # ── 数据刷新 ──
    def reload(self):
        if self.mode == "quant":               # 📚 量化：全部由指标包驱动
            if not self.quant:
                self.d = {"empty": True}
                self.badge.config(
                    text="📚 量化方向盘：先到「量化参考」页点「🔄 拉取基准数据」",
                    fg=_ORANGE)
                return
            try:
                self.d = _quant_drive(self.quant, self.qopts)
                self._draw_wheel_all()
                self._draw_road_static()
                self._fill_quant_info()
                self._fill_hot()
                self._music_sync()
            except Exception as e:                       # noqa: BLE001
                print(f"[量化方向盘] 绘制失败: {e}", flush=True)
                self.badge.config(text=f"⚠ 量化绘制失败：{e}", fg=_RED)
            return
        try:
            snap = self.get_snap() if callable(self.get_snap) else None
            full = self.get_full() if callable(self.get_full) else None
        except Exception:
            snap, full = None, None
        base = self.hist_snap or snap
        # ENE 模式没有当日存档也要出画面（车流来自 ENE 观察池）
        if (not base and not self.hist_api and not self.asset
                and self.mode != "ene"):
            self.d = {"empty": True}
            self.badge.config(text="暂无存档数据，请先在驾驶舱点「全量扫描并入库」",
                              fg=_ORANGE)
            for c in (self.wheel, self.pedal, self.road):
                c.delete("all")
                c.create_text(20, 20, anchor="nw", fill=_DIM,
                              text="暂无数据")
            self.info.configure(state="normal")
            self.info.delete("1.0", "end")
            self.info.insert("end", "暂无操盘计划存档，先返回点「🔄 全量扫描并入库」。\n",
                             ("warn",))
            self.info.configure(state="disabled")
            return
        if self.asset:
            d = dict(self.asset)
        elif self.hist_api:
            d = dict(self.hist_api)
        else:
            d = drive_data(base, None if self.hist_snap else full)
        d = _apply_sim(d, self.sim)
        if self.scene:
            d["scene"] = self.scene
        if self.parked:                       # 🅿 踩刹车 → 清仓休息
            d["pos"], d["brake"] = 0, 100
            d["parked"] = True
            d["scene"] = _REST
            d["warn"] = [("ok", "🅿 服务区休息中",
                          "已清仓：情绪周期差时不做就是最好的仓位；"
                          "喝杯咖啡、吃点薯片，等放量转强再上路")] + \
                        list(d.get("warn") or [])
        elif _num(d.get("temp")) <= 30:
            d["warn"] = list(d.get("warn") or []) + [
                ("warn", "🅿 建议进服务区",
                 "情绪周期差：点右侧刹车踏板可清仓休息（空仓也是一种仓位）")]
        # 标的模式沿用大盘车流做背景（路上仍能看到板块热度）
        if not d.get("cars"):
            d["cars"] = self._last_cars
        else:
            self._last_cars = d["cars"]
        if self.mode == "ene" and self.ene_rows:   # 📐 ENE 模式：车上换成 ENE 股票
            d["cars"] = _ene_cars(self.ene_rows)
        self.d = d
        self._draw_wheel_all()
        self._draw_road_static()
        self._fill_info()
        try:
            self._fill_hot()
        except Exception:
            pass
        try:
            self._music_sync()          # 休息 / 高速公路 / 巡航 → 自动切曲
        except Exception:
            pass

    def _draw_wheel_all(self):
        d = self.d or {}
        if not d or d.get("empty"):
            return
        if (self.wheel.winfo_width() or 0) < 60:
            return
        _draw_wheel(self.wheel, d)
        _draw_pedals(self.pedal, d)
        tm = d.get("team") or {}
        team = ""
        if tm:
            team = ("· 🛡 宽基放量" if "承接" in str(tm.get("text", ""))
                    else "· 🛡 有护盘迹象")
        tag = ""
        if self.hist_date:
            tag = f" · 🕰{self.hist_date}" + ("·API" if (d or {}).get("api") else "")
        elif self.sim:
            tag = " · 🧪模拟"
        if self.mode == "quant":          # 📚 量化：徽标显示广度/量能/仓位
            q = self.quant or {}
            self.badge.config(
                text=(f"📚 广度 {_num(q.get('breadth_pct')):.0f}%"
                      f" ｜ 量能 {_num(q.get('vr')):.2f}x"
                      f" ｜ 波动 {_num(q.get('vol20')) * 100:.0f}%"
                      f" ｜ 温度 {_num(d.get('temp')):.0f}"
                      f" · 仓位 {_num(d.get('pos'))}%"), fg=_GOLD)
            return
        if self.mode == "ene":            # 📐 ENE 模式：徽标以 ENE 低位 / 高位为准
            low = ene_low_rows(self.ene_rows)
            high = [r for r in self.ene_rows
                    if _num(r.get("pos")) >= _ENE_POS_HIGH]
            if self.ene_busy:
                txt, col = "⏳ ENE 扫描观察池…", _CYAN
            elif self.ene_rows:
                txt = (f"📐 ENE 低位 {len(low)} 只 ｜ 高位 {len(high)} 只"
                       f" ｜ 观察池 {len(self.ene_rows)} 只（双击名字看 ENE 图）")
                col = _GOLD if low else _ORANGE
            else:
                txt, col = "📐 ENE 方向盘：观察池为空或暂无日线", _DIM
            self.badge.config(text=txt + tag, fg=col)
            return
        if d.get("parked"):
            self.badge.config(
                text=f"🅿 服务区休息中 ｜ 已清仓 ｜ 情绪温度 {_num(d.get('temp')):.0f} · "
                     f"{d['weather']['label']}{tag}", fg=_ORANGE)
            return
        if d.get("asset"):
            head = f"{d['asset']['kind']}·{d['asset']['name']}"
        else:
            head = d["road"]["label"].split(" · ")[0]
        self.badge.config(
            text=f"{head} ｜ 仓位 {d['pos']}% · {d['weather']['label']}{team}{tag}",
            fg=_GOLD)

    # ── 路况：静态底图 ──
    def _draw_road_static(self):
        c = self.road
        w = c.winfo_width()
        h = c.winfo_height()
        d = self.d or {}
        if w < 80 or h < 60 or not d or d.get("empty"):
            return
        hy = int(h * 0.40)
        hx = w // 2
        self._geom = (w, h, hy, hx)
        road = d["road"]
        weather = d["weather"]
        ext = d.get("extreme") or ""
        scene = d.get("scene")
        c.delete("all")

        top, bottom = weather["top"], weather["bottom"]
        if ext in _EXTREME:
            top, bottom = _EXTREME[ext]["top"], _EXTREME[ext]["bottom"]
        day = bool(weather.get("day")) and ext not in _EXTREME

        # 天空渐变
        bands = 16
        for i in range(bands):
            y0 = int(hy * i / bands)
            y1 = int(hy * (i + 1) / bands)
            c.create_rectangle(0, y0, w, y1 + 1,
                               fill=_mix(top, bottom,
                                         i / (bands - 1)), outline="")
        # 场景（气候系统里的景色：旅游等）铺在挡风玻璃上半部
        if scene:
            _draw_scene(c, w, hy, scene, 0.0, self.scene_state)
        if day:                      # 白天：地平线薄雾，避免"夜里开车"的观感
            c.create_rectangle(0, hy - 30, w, hy + 2, fill="#eaf6ff",
                               outline="", stipple="gray50")
        # 远山
        pts = [(0, hy)]
        for x in range(0, w + 40, 40):
            pts.append((x, hy - 18 - 14 * math.sin(x / 90.0) - 8 * math.cos(x / 37.0)))
        pts += [(w, hy), (w, hy)]
        c.create_polygon(*[v for p in pts for v in p],
                         fill=("#4a7c8e" if day else "#0e1a22"), outline="")
        if ext:
            _draw_extreme_static(c, w, h, hy, ext)
        # 地面
        if day:
            ground = "#5a7c4a" if road["kind"] in ("path", "lane") else "#4f7a4b"
        else:
            ground = "#182219" if road["kind"] in ("path", "lane") else "#1a2420"
        c.create_rectangle(0, hy, w, h, fill=ground, outline="")

        # 道路本体
        if road["kind"] == "highway":
            c.create_polygon(hx - 34, hy, hx + 34, hy, w * 1.42, h, -w * 0.42, h,
                             fill=("#5a6168" if day else "#20252a"), outline="")
            c.create_polygon(hx - 26, hy, hx + 26, hy, w * 1.12, h, -w * 0.12, h,
                             fill=("#6c737b" if day else "#262b30"), outline="")
            # 护栏
            for side in (-1, 1):
                for k in range(1, 13):
                    p = k / 12.0
                    x = hx + (hx + side * w * 0.62 - hx) * p ** 1.25
                    y = hy + (h - hy) * p ** 2
                    c.create_line(x, y, x, y - 8 - 10 * p,
                                  fill=("#d7e3ea" if day else "#5c6b78"),
                                  width=2)
        else:
            # 羊肠小道 / 县道：沿曲线收窄
            left, right = [], []
            for y in range(hy, h + 4, 4):
                p = (y - hy) / max(1, (h - hy))
                cx = w * 0.5 + math.sin(p * 3.1 + 0.5) * w * 0.09 * p
                half = 6 + w * (0.16 if road["kind"] == "lane" else 0.09) * p ** 1.3
                left.append((cx - half, y))
                right.append((cx + half, y))
            poly = left + right[::-1]
            c.create_polygon(*[v for p in poly for v in p],
                             fill=(("#8a6f4e" if road["kind"] == "path"
                                    else "#6f6658") if day
                                   else ("#43352a" if road["kind"] == "path"
                                         else "#2e2b27")),
                             outline=("#a08a68" if day else "#5d4a36"))

        if road["kind"] != "path":
            # 路基白线
            c.create_line(hx - 26, hy, -w * 0.12, h,
                          fill=("#ffffff" if day else "#8b949e"), width=2)
            c.create_line(hx + 26, hy, w * 1.12, h,
                          fill=("#ffffff" if day else "#8b949e"), width=2)

        # 车头（驾驶舱视角）
        c.create_polygon(w * 0.30, h, w * 0.42, h - 26, w * 0.58, h - 26,
                         w * 0.70, h, fill="#5c1414", outline="#7a1f1f")
        c.create_line(w * 0.42, h - 26, w * 0.58, h - 26, fill="#ffd54f", width=2)

        # 天气 / 路况文字（字号整体 +5）
        wl = weather["label"]
        if ext in _EXTREME:
            wl = f'{wl} + {_EXTREME[ext]["label"]}'
        c.create_text(14, 10, anchor="nw",
                      text=f"{weather['icon']} {wl}",
                      fill=("#0b2b3c" if day else _FG),
                      font=("", 19, "bold"))
        if d.get("amt"):
            sub = (f"情绪周期：{d['stage']} ｜ 等效资金 {d['amt']:.0f} 亿（量能折算）"
                   if d.get("api") else
                   f"情绪周期：{d['stage']} ｜ 成交额 {d['amt']:.0f} 亿")
        else:
            sub = f"标的：{d.get('asset', {}).get('name', '')}"
        c.create_text(14, 44, anchor="nw", text=sub,
                      fill=("#1d4a60" if day else "#cfd8dc"),
                      font=("", 15))
        c.create_text(14, 72, anchor="nw",
                      text=f"路况：{road['label']}"
                           + (f" ｜ 场景：{scene}" if scene else ""),
                      fill=("#8a5200" if day else _GOLD),
                      font=("", 15, "bold"))
        if self.hist_date or self.sim:
            txt = ("🧪 模拟数据" if self.sim and not self.hist_date else
                   "🕰 历史 " + str(self.hist_date)
                   + ("（API 推算）" if d.get("api") else ""))
            c.create_text(w - 14, 12, anchor="ne", text=txt,
                          fill=_ORANGE, font=("", 11, "bold"))

        # 警示路牌
        labels = [w_[1] for w_ in d["warn"]]
        sx = w * 0.62
        if any(("悬崖" in s or "过热路面" in s) for s in labels):
            _draw_barrier(c, w, hy, h, _RED)
            _draw_sign(c, sx, hy + 22, "⚠ 前方悬崖", "高潮易冲高回落", _RED)
        elif any("无量无涨" in s for s in labels):
            _draw_barrier(c, w, hy, h, _ORANGE)
            _draw_sign(c, sx, hy + 22, "❗ 无量无涨", "高潮后易补跌", _ORANGE)
        elif any("冰点" in s for s in labels):
            _draw_sign(c, sx, hy + 22, "❄ 冰点", "别悲观，反弹将至", _CYAN)
        elif any("路面变窄" in s for s in labels):
            _draw_sign(c, sx, hy + 22, "🛤 羊肠小道", "资金不足，轻仓", _ORANGE)

        # 国家队 / 宽基提示
        team = d.get("team")
        if team:
            sx0, sy0 = 22, h - 74
            c.create_polygon(sx0, sy0, sx0 + 18, sy0 - 9, sx0 + 36, sy0,
                             sx0 + 32, sy0 + 28, sx0 + 18, sy0 + 42,
                             sx0 + 4, sy0 + 28,
                             fill="#12324d", outline=_CYAN, width=2)
            c.create_text(sx0 + 18, sy0 + 16, text="🛡", font=("", 13))
            c.create_text(sx0 + 46, sy0 + 4, anchor="w",
                          text=f"国家队/宽基（{team.get('lv', '放量')}）",
                          fill=_CYAN, font=("", 10, "bold"))
            c.create_text(sx0 + 46, sy0 + 22, anchor="w",
                          text=team["sub"], fill="#cfd8dc", font=("", 9))

        # 🅿 服务区休息中的浮层
        if d.get("parked"):
            px0, py0 = w - 392, 84
            c.create_rectangle(px0, py0, w - 14, py0 + 66, fill="#101a22",
                               outline=_ORANGE, width=2)
            c.create_text(px0 + 12, py0 + 16, anchor="w",
                          text="🅿 服务区休息中 · 已清仓", fill=_ORANGE,
                          font=("", 12, "bold"))
            c.create_text(px0 + 12, py0 + 38, anchor="w",
                          text="☕ 咖啡 + 🥔 薯片，等情绪周期转暖再上路",
                          fill="#cfd8dc", font=("", 9))
            c.create_text(px0 + 12, py0 + 54, anchor="w",
                          text="点左侧油门踏板 = 重新上路", fill=_DIM,
                          font=("", 8))

    # ── 路况：动画层 ──
    def _draw_road_dyn(self):
        c = self.road
        if not self._geom or not self.d or self.d.get("empty"):
            return
        w, h, hy, hx = self._geom
        d = self.d
        t = self.t
        kind = d["weather"]["kind"]
        speed = d["road"]["speed"]
        c.delete("dyn")

        # 场景动画（气候场景库，自带 climate 标签，逐帧重绘）
        scene = d.get("scene")
        if scene:
            c.delete("climate")
            _draw_scene(c, w, hy, scene, t, self.scene_state)

        # 极端气象动画
        ext = d.get("extreme") or ""
        if ext:
            _draw_extreme_dyn(c, w, h, hy, ext, t,
                              hot=(_hot_names(d) if ext == "fireworks" else None))

        # 太阳 / 月亮光晕
        if kind in ("sun", "clear", "heat", "blaze"):
            sx = w * 0.80
            sy = hy * 0.36
            col = ("#ff8f00" if kind in ("heat", "blaze") else "#ffd54f")
            c.create_oval(sx - 46, sy - 46, sx + 46, sy + 46, fill=col,
                          outline="", stipple="gray25", tags="dyn")
            c.create_oval(sx - 24, sy - 24, sx + 24, sy + 24, fill=col,
                          outline="", tags="dyn")
            for k in range(10):
                a = t * 20 + k * 36
                p1 = _pt(sx, sy, 30, a)
                p2 = _pt(sx, sy, 40, a)
                c.create_line(*p1, *p2, fill=col, width=2, tags="dyn")

        # 云
        if kind in ("cloud", "wind", "rain", "storm", "snow"):
            for i in range(3):
                cw = 90 + i * 26
                cx = (i * (w * 0.4) + (t * (14 + i * 8) * (1 if kind != "wind" else 3))) % (w + cw) - cw / 2
                cy = hy * (0.22 + 0.13 * i)
                col = "#2b3a46" if kind in ("rain", "storm", "snow") else "#33475a"
                c.create_oval(cx - cw / 2, cy - 12, cx + cw / 2, cy + 14,
                              fill=col, outline="", tags="dyn")
                c.create_oval(cx - cw / 4, cy - 22, cx + cw / 4, cy + 8,
                              fill=col, outline="", tags="dyn")
        # 白天：白云缓缓飘过
        if d["weather"].get("day"):
            for i in range(3):
                cw = 120 + i * 34
                cx = (i * (w * 0.45) + t * (7 + i * 3)) % (w + cw) - cw / 2
                cy = hy * (0.20 + 0.12 * i)
                c.create_oval(cx - cw / 2, cy - 13, cx + cw / 2, cy + 14,
                              fill="#ffffff", outline="", stipple="gray50",
                              tags="dyn")
                c.create_oval(cx - cw / 4, cy - 24, cx + cw / 4, cy + 8,
                              fill="#ffffff", outline="", stipple="gray50",
                              tags="dyn")

        # 闪电
        if kind in ("storm", "blaze") and int(t * 6) % 17 == 0:
            lx = w * 0.72
            c.create_line(lx, hy * 0.12, lx - 14, hy * 0.40, lx + 6, hy * 0.42,
                          lx - 10, hy * 0.70, fill="#fff59d", width=3,
                          tags="dyn")

        # 雨 / 雪
        if kind in ("rain", "storm", "snow"):
            n = 46 if kind == "snow" else 80
            for i in range(n):
                if kind == "snow":
                    x = (i * 131.7 + math.sin(t * 1.3 + i) * 16 + t * 26) % (w + 40) - 20
                    y = (i * 71.3 + t * 42) % (hy + 30)
                    c.create_oval(x, y, x + 3, y + 3, fill="#dbe9f5",
                                  outline="", tags="dyn")
                else:
                    x = (i * 97.3 + t * 230 * speed) % (w + 90) - 45
                    y = (i * 53.7 + t * 330) % (hy + 70)
                    ln = 18 if kind == "storm" else 13
                    c.create_line(x, y, x - 5, y + ln, fill="#7fb3d5",
                                  width=1, tags="dyn")

        # 路面标线（向前滚动 → 速度感）
        if d["road"]["kind"] == "highway":
            for k in range(7):
                p = (k / 7.0 + (t * speed * 0.22) % 1.0) % 1.0
                p2 = min(1.0, p + 0.055)
                y0 = hy + (h - hy) * p ** 2
                y1 = hy + (h - hy) * p2 ** 2
                cx0 = hx + (w * 0.5 - hx) * p ** 1.25
                cx1 = hx + (w * 0.5 - hx) * p2 ** 1.25
                half0 = 26 + (w * 0.62 - 26) * p ** 1.25
                half1 = 26 + (w * 0.62 - 26) * p2 ** 1.25
                lw = max(1, int(1 + 6 * p))
                for off in (0.0, -0.42, 0.42):
                    c.create_line(cx0 + half0 * off, y0, cx1 + half1 * off, y1,
                                  fill="#e0e0e0" if off == 0 else "#9aa5ad",
                                  width=lw, tags="dyn")
        elif d["road"]["kind"] in ("path", "lane", "road"):
            for k in range(9):
                p = (k / 9.0 + (t * speed * 0.18) % 1.0) % 1.0
                y = hy + (h - hy) * p ** 1.6
                cx = w * 0.5 + math.sin(p * 3.1 + 0.5) * w * 0.09 * p
                r = 2 + 4 * p
                c.create_oval(cx - r, y - r * 0.6, cx + r, y + r * 0.6,
                              fill="#6d5a45" if k % 3 else "#8d7a5f",
                              outline="", tags="dyn")

        # 🚗 车流（板块资金力度 / 涨幅 → 车型 / 大小 / 车速）
        try:
            self._draw_traffic(c, w, h, hy, d.get("cars") or [], t)
        except Exception:
            pass

    # 🚗 车流：板块资金力度 → 车大小与数量，涨幅 → 车型与车速
    def _draw_traffic(self, c, w, h, hy, cars, t):
        if not cars:
            return
        key = tuple(car["label"] for car in cars)
        if getattr(self, "_cars_key", None) != key:
            self._cars_key = key
            self._car_x = {i: (i * 151.0 + 60) % (w + 160)
                           for i in range(len(cars))}
        lanes = ((0.42, 0.76), (0.68, 1.0))       # (纵向下标, 近大远小系数)
        if len(cars) > 12:                         # 车多时开三车道
            lanes = ((0.34, 0.70), (0.55, 0.86), (0.76, 1.0))
        base = 32.0 if len(cars) <= 10 else 26.0   # 车多时缩小，避免重叠
        for i, car in enumerate(cars):
            if car.get("depth") is not None:
                # 📐 ENE：位置低 → 车头前（近、大）；位置高 → 远处（小）
                py = _clip(_num(car.get("depth"), 0.8), 0.28, 1.0)
                sc = 0.62 + 0.55 * py
            else:
                py, sc = lanes[i % len(lanes)]
            y = hy + (h - hy) * py
            sz = base * car["size"] * sc
            spd = _num(car.get("speed"), _clip(26 + car["pct"] * 15, 6, 170))
            span = w + 240
            x = (self._car_x.get(i, 0) - t * spd * 1.1) % span - 120
            code = str(car.get("code") or "")
            tags = ("dyn", f"car{code}") if (code and self.mode == "ene") else "dyn"
            _draw_vehicle(c, x, y, sz, car["kind"], car["color"],
                          car["label"], t, tags=tags)
        if (self.d or {}).get("team"):            # 🛡 国家队战车
            x = w * 0.12 + w * 0.72 * (0.5 + 0.5 * math.sin(t * 0.35))
            y = hy + (h - hy) * 0.86
            _draw_chariot(c, x, y, 60 + 5 * math.sin(t * 2.4), t)

    # ── 主线个股：龙头 / 中军 / 妖股 ──
    def _fill_hot(self):
        fr = getattr(self, "hot", None)
        if fr is None:
            return
        for w in fr.winfo_children():
            w.destroy()
        if self.mode == "quant":
            self._fill_quant_panel(fr)
            return
        if self.mode == "ene":
            self._fill_ene_panel(fr)
            return
        left = tk.Frame(fr, bg=_PANEL)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._fill_hot_main(left)
        try:
            self._fill_hot_tabs(fr)
        except Exception:
            traceback.print_exc()

    def _fill_hot_main(self, fr):
        try:
            snap = self.get_snap() if callable(self.get_snap) else None
        except Exception:
            snap = None
        try:
            groups = hot_stocks(self.d, snap)
        except Exception:
            groups = []
        head = tk.Frame(fr, bg=_PANEL)
        head.pack(fill=tk.X, padx=8, pady=(4, 2))
        tk.Label(head, text="🔥 主线个股（点名字 → 切换成该股驾驶舱）",
                 bg=_PANEL, fg=_GOLD, font=("", 10, "bold")).pack(side=tk.LEFT)
        tk.Button(head, text="📊 主线综合图", command=self._goto_mainline,
                  bg="#17293d", fg=_CYAN, relief="flat", bd=0,
                  activebackground="#22405e", activeforeground=_FG,
                  font=("", 9, "bold"), padx=8, pady=1, cursor="hand2").pack(
            side=tk.RIGHT)
        for gname, items, col in groups:
            row = tk.Frame(fr, bg=_PANEL)
            row.pack(fill=tk.X, padx=8, pady=1)
            tk.Label(row, text=gname, bg=_PANEL, fg=_DIM, font=("", 9),
                     width=6, anchor="w").pack(side=tk.LEFT)
            if not items:
                tk.Label(row, text="—", bg=_PANEL, fg=_DIM,
                         font=("", 9)).pack(side=tk.LEFT)
                continue
            for nm, pct in items[:3]:
                txt = f"{nm} {pct:+.1f}%" if pct is not None else nm
                b = tk.Button(row, text=txt, bg="#17293d", relief="flat",
                              activebackground="#22405e", activeforeground=_FG,
                              bd=0, highlightthickness=0,
                              font=("", 9, "bold"), padx=8, pady=2,
                              cursor="hand2",
                              command=lambda n=nm: self._select_asset(n))
                b.configure(fg=col)      # macOS 上创建时 fg 偶发被重置，显式再设一次
                b.pack(side=tk.LEFT, padx=3)
        tk.Frame(fr, bg="#30363d", height=1).pack(fill=tk.X, padx=8, pady=(4, 0))

    # ── 主线各股右侧：持仓股 / 历史股 / 妖股 / 大基金（Tab 切换）──
    def _fill_hot_tabs(self, parent):
        box = tk.Frame(parent, bg=_PANEL)
        box.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 8), pady=(2, 0))
        nb = ttk.Notebook(box, width=322, height=86)
        try:
            st = ttk.Style(nb)
            st.configure("Hot.TNotebook", background=_PANEL, borderwidth=0)
            st.configure("Hot.TNotebook.Tab", padding=(8, 2))
            nb.configure(style="Hot.TNotebook")
        except Exception:
            pass
        nb.pack(fill=tk.BOTH, expand=True)
        self._djj_frame = None
        self._djj_loaded = False
        specs = [
            ("📌 持仓股", _holdings_items),
            ("🕰 历史股", _history_items),
            ("🎲 妖股", lambda: [{"name": n, "code": "", "pct": p}
                               for n, p in _load_yaogu_hot(15)]),
            ("🏛 大基金", None),          # 切到该 Tab 时懒加载（akshare + 缓存）
        ]
        for title, fn in specs:
            tb = tk.Frame(nb, bg=_PANEL)
            nb.add(tb, text=title)
            if fn is None:
                self._djj_frame = tb
                tk.Label(tb, text="切到此 Tab 自动加载「国家大基金持股」…",
                         bg=_PANEL, fg=_DIM, font=("", 9)).pack(pady=10)
            else:
                self._fill_stock_list(tb, fn)

        def _on_tab(_e=None):
            try:
                i = nb.index(nb.select())
            except Exception:
                return
            if i == 3 and not self._djj_loaded and self._djj_frame is not None:
                self._djj_loaded = True
                self._load_djj(self._djj_frame)

        nb.bind("<<NotebookTabChanged>>", _on_tab)
        self._hot_nb = nb
        # 重建时若正停在大基金 Tab，选中项不变不会再触发事件 → 直接补一次加载
        try:
            if nb.index(nb.select()) == 3 and self._djj_frame is not None:
                self._djj_loaded = True
                self._load_djj(self._djj_frame)
        except Exception:
            pass

    def _fill_stock_list(self, tb, fn):
        """Tab 内可滚动股票列表：单击 → 切换成该股驾驶舱"""
        for w in tb.winfo_children():
            w.destroy()
        items = []
        try:
            items = fn() or []
        except Exception:
            items = []
        if not items:
            tk.Label(tb, text="暂无数据（先在 Main 页导入 / 跑一次扫描）",
                     bg=_PANEL, fg=_DIM, font=("", 9)).pack(pady=10)
            return
        wrap = tk.Frame(tb, bg=_PANEL)
        wrap.pack(fill=tk.BOTH, expand=True)
        sb = tk.Scrollbar(wrap, orient="vertical")
        lb = tk.Listbox(wrap, height=3, bg=_CARD, fg=_FG, bd=0,
                        highlightthickness=0, selectbackground="#22405e",
                        selectforeground=_GOLD, font=("", 9),
                        yscrollcommand=sb.set, activestyle="none")
        sb.config(command=lb.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for it in items:
            nm = str(it.get("name") or "")
            pct = it.get("pct")
            lb.insert("end", (f"{nm}  {pct:+.1f}%"
                              if pct is not None else nm))

        def _pick(_e=None):
            try:
                sel = lb.curselection()
                if not sel:
                    return
                nm = str(lb.get(sel[0])).split("  ")[0].strip()
                if nm:
                    self._select_asset(nm)
            except Exception:
                pass

        lb.bind("<<ListboxSelect>>", _pick)
        self._hot_lb = lb

    def _load_djj(self, tb):
        """大基金成分股：后台线程拉取 → 主线程轮询回填（after 只在主线程注册）"""
        box = {"done": False, "items": []}

        def work():
            try:
                box["items"] = _djj_items()
            except Exception:
                box["items"] = []
            box["done"] = True

        threading.Thread(target=work, daemon=True).start()
        frame = getattr(self, "frame", None)
        if frame is None:
            return

        def poll(n=0):
            try:
                if not frame.winfo_exists():
                    return
            except Exception:
                return
            if box["done"]:
                try:
                    self._fill_stock_list(tb, lambda: box["items"])
                except Exception:
                    pass
                return
            if n > 400:
                return
            try:
                frame.after(150, lambda: poll(n + 1))
            except Exception:
                pass

        try:
            frame.after(150, poll)
        except Exception:
            pass

    # ── 📚 量化面板：α/β 与 大票/小票 选择 ──
    def _fill_quant_panel(self, fr):
        head = tk.Frame(fr, bg=_PANEL)
        head.pack(fill=tk.X, padx=8, pady=(4, 2))
        tk.Label(head, text="📚 量化因子（点按钮即时切换 → 方向盘/路况/车流同步变）",
                 bg=_PANEL, fg=_GOLD, font=("", 10, "bold")).pack(side=tk.LEFT)
        row1 = tk.Frame(fr, bg=_PANEL)
        row1.pack(fill=tk.X, padx=8, pady=1)
        tk.Label(row1, text="大小票", bg=_PANEL, fg=_DIM, font=("", 9),
                 width=6, anchor="w").pack(side=tk.LEFT)
        for v in ("自动", "大票", "小票"):
            self._qbtn(row1, v, "side")
        row2 = tk.Frame(fr, bg=_PANEL)
        row2.pack(fill=tk.X, padx=8, pady=1)
        tk.Label(row2, text="因子", bg=_PANEL, fg=_DIM, font=("", 9),
                 width=6, anchor="w").pack(side=tk.LEFT)
        for v in ("自动", "α", "β"):
            self._qbtn(row2, v, "ab")
        d = self.d or {}
        q = self.quant or {}
        tk.Label(fr, text=(f"温度 {_num(d.get('temp')):.0f} ｜ "
                           f"仓位 {_num(d.get('pos'))}% ｜ {d.get('style_txt')}"
                           f" ｜ {d.get('ab_txt')}"),
                 bg=_PANEL, fg=_CYAN, font=("", 8)).pack(
            anchor="w", padx=10, pady=(2, 1))
        sb = _num(q.get("small_big60"))
        tk.Label(fr, text=(f"小盘-大盘 60日 {sb:+.1f}pp ｜ 广度 "
                           f"{_num(q.get('breadth_pct')):.0f}% ｜ 量能 "
                           f"{_num(q.get('vr')):.2f}x ｜ 波动 "
                           f"{_num(q.get('vol20')) * 100:.0f}%"),
                 bg=_PANEL, fg=_DIM, font=("", 8)).pack(
            anchor="w", padx=10, pady=(0, 4))
        tk.Frame(fr, bg="#30363d", height=1).pack(fill=tk.X, padx=8, pady=(2, 0))

    def _qbtn(self, row, val, key):
        act = (self.qopts.get(key) == val)
        b = tk.Button(row, text=val, bg="#17293d" if act else _CARD,
                      fg=_GOLD if act else _FG, relief="flat", bd=0,
                      activebackground="#22405e", activeforeground=_FG,
                      font=("", 9, "bold"), padx=9, pady=2, cursor="hand2",
                      command=lambda: self._quant_set(key, val))
        b.pack(side=tk.LEFT, padx=3)
        b.configure(fg=_GOLD if act else _FG)

    def _quant_set(self, key, val):
        self.qopts[key] = val
        self.reload()

    def _fill_quant_info(self):
        q = self.quant or {}
        d = self.d or {}
        inf = self.info
        inf.configure(state="normal")
        inf.delete("1.0", "end")
        inf.insert("end", f"📚 量化驾驶数据（{q.get('ts') or '—'}）\n", ("h",))
        br = _num(q.get("breadth_pct"), 50)
        peak = _num(q.get("breadth_peak"), 50)
        drop = _num(q.get("breadth_drop"))
        vr = _num(q.get("vr"), 1)
        vol = _num(q.get("vol20"))
        inf.insert("end", "① 广度 / 背离\n", ("k",))
        inf.insert("end", f"  6060 广度 {br:.0f}%（20日峰值 {peak:.0f}%，"
                          f"回落 {drop:.0f}pct）", ("k",))
        inf.insert("end", "  ⚠ 背离\n" if drop >= 8 else "  ✔ 无背离\n",
                   ("danger" if drop >= 8 else "ok",))
        inf.insert("end", "② 量能 / 波动\n", ("k",))
        inf.insert("end", f"  量能倍数 {vr:.2f}x（20日均量）｜ 20日年化波动 "
                          f"{vol * 100:.0f}%\n", ("dim",))
        inf.insert("end", "③ 大小盘 / 风格\n", ("k",))
        inf.insert("end", f"  小盘-大盘 60日 {_num(q.get('small_big60')):+.1f}pp ｜ "
                          f"20日 {_num(q.get('small_big20')):+.1f}pp → "
                          f"{d.get('style_txt')}\n", ("dim",))
        inf.insert("end", "④ 权重集中度（前10大占比）\n", ("k",))
        for nm, v in (q.get("top10") or [])[:4]:
            inf.insert("end", f"  {nm} {_num(v):.1f}%  ", ("dim",))
        inf.insert("end", "\n")
        inf.insert("end", "⑤ 指数 20 / 60 日 · 对300超额\n", ("k",))
        for nm in _QUANT_NAMES:
            r20 = (q.get("ret20") or {}).get(nm)
            r60 = (q.get("ret60") or {}).get(nm)
            if r20 is None and r60 is None:
                continue
            e20 = _num((q.get("ex20") or {}).get(nm))
            inf.insert("end", f"  {nm} {_num(r20):+.1f}% / {_num(r60):+.1f}%"
                              f"（超额 {e20:+.1f}pp）\n",
                       ("up" if e20 > 0 else "dn"))
        inf.insert("end", "⑥ 方向盘 / 油门 / 路况\n", ("k",))
        inf.insert("end", f"  角度 {_num(d.get('ang')):+.0f}° ｜ "
                          f"{d.get('ab_txt')} ｜ 建议仓位 {_num(d.get('pos'))}%\n",
                   ("k",))
        inf.insert("end", f"  {d.get('road', {}).get('label')} ｜ "
                          f"{d.get('weather', {}).get('label')}\n", ("dim",))
        for tag, t1, t2 in d.get("warn") or []:
            inf.insert("end", f"{t1}：{t2}\n",
                       (tag if tag in ("ok", "warn", "danger") else "dim"))
        inf.configure(state="disabled")

    # ── 📐 ENE 个股面板：低位 / 高位两组（单击切驾驶舱，双击看 ENE 图）──
    def _fill_ene_panel(self, fr):
        head = tk.Frame(fr, bg=_PANEL)
        head.pack(fill=tk.X, padx=8, pady=(4, 2))
        tk.Label(head, text="📐 ENE 个股（单击 = 驾驶舱 · 双击 = ENE 图）",
                 bg=_PANEL, fg=_GOLD, font=("", 10, "bold")).pack(side=tk.LEFT)
        b = tk.Button(head, text="🔄 重扫", command=self._ene_load,
                      bg="#17293d", fg=_CYAN, relief="flat", bd=0,
                      activebackground="#22405e", activeforeground=_FG,
                      font=("", 9, "bold"), padx=8, pady=1, cursor="hand2")
        b.pack(side=tk.RIGHT)
        b.configure(fg=_CYAN)

        if self.ene_busy:
            tk.Label(fr, text=f"⏳ 正在计算 {len(self.ene_items)} 只观察池股票的 ENE…",
                     bg=_PANEL, fg=_CYAN, font=("", 9)).pack(
                anchor="w", padx=10, pady=6)
            return
        if not self.ene_rows:
            tk.Label(fr, text="观察池没有可计算的股票（先在 ENE 工作台添加并计算信号）",
                     bg=_PANEL, fg=_DIM, font=("", 9)).pack(
                anchor="w", padx=10, pady=6)
            return
        low = ene_low_rows(self.ene_rows)
        high = [r for r in self.ene_rows
                if _num(r.get("pos")) >= _ENE_POS_HIGH]
        self._ene_group(fr, "📉 ENE 低位股票",
                        "贴近/跌破 lower 且三线向上 · 适合低吸", low, "#9be7a1")
        self._ene_group(fr, "📈 ENE 高位股票",
                        "贴近/突破 upper · 太高不追，只观察", high, "#ff9a94")
        tk.Label(fr, text=("位置% 越小越贴近下轨 ｜🖱 点路上的车 或 双击名字 → "
                           f"该股 ENE 图 ｜ 已扫描 {len(self.ene_rows)} 只"),
                 bg=_PANEL, fg=_DIM, font=("", 8)).pack(
            anchor="w", padx=10, pady=(2, 4))
        tk.Frame(fr, bg="#30363d", height=1).pack(fill=tk.X, padx=8, pady=(2, 0))

    def _ene_group(self, fr, title, hint, rows, color):
        box = tk.Frame(fr, bg=_PANEL)
        box.pack(fill=tk.X, padx=8, pady=(2, 1))
        lb = tk.Frame(box, bg=_PANEL)
        lb.pack(fill=tk.X)
        tk.Label(lb, text=title, bg=_PANEL, fg=color,
                 font=("", 10, "bold")).pack(side=tk.LEFT)
        tk.Label(lb, text=f" {hint} · {len(rows)} 只", bg=_PANEL, fg=_DIM,
                 font=("", 8)).pack(side=tk.LEFT)
        if not rows:
            tk.Label(box, text="当前没有符合条件（重扫可更新）", bg=_PANEL,
                     fg=_DIM, font=("", 9)).pack(anchor="w", padx=12)
            return
        per, shown = 4, rows[:8]
        for i in range(0, len(shown), per):
            row = tk.Frame(box, bg=_PANEL)
            row.pack(fill=tk.X, pady=1)
            for r in shown[i:i + per]:
                pos = _num(r.get("pos"))
                col = (_GOLD if pos <= 8 else color)
                txt = f"{r['name']} {r['code']} ·{pos:.0f}%"
                bt = tk.Button(row, text=txt, bg="#17293d", relief="flat",
                               activebackground="#22405e", activeforeground=_FG,
                               bd=0, highlightthickness=0,
                               font=("", 9, "bold"), padx=7, pady=2,
                               cursor="hand2")
                bt.configure(fg=col)
                bt.pack(side=tk.LEFT, padx=3)
                cd, nm = r["code"], r["name"]
                bt.bind("<Button-1>",
                        lambda e, c=cd, n=nm: self._ene_click(c, n))
                bt.bind("<Double-Button-1>",
                        lambda e, c=cd, n=nm: self._ene_dbl(c, n))
        if len(rows) > len(shown):
            tk.Label(box, text=f"… 还有 {len(rows) - len(shown)} 只未显示",
                     bg=_PANEL, fg=_DIM, font=("", 8)).pack(anchor="w", padx=12)

    def _ene_click(self, code, name):
        """单击：延迟 260ms 再切驾驶舱（避免双击时误切）。"""
        try:
            if getattr(self, "_ene_after", None):
                self.frame.after_cancel(self._ene_after)
        except Exception:
            pass
        self._ene_after = self.frame.after(
            260, lambda: self._select_asset(f"{name} {code}"))

    def _ene_dbl(self, code, name):
        """双击：取消单击切换，直接弹该股 ENE 图。"""
        try:
            if getattr(self, "_ene_after", None):
                self.frame.after_cancel(self._ene_after)
                self._ene_after = None
        except Exception:
            pass
        self._open_ene_pic(code, name)

    def _ene_load(self):
        """后台扫描 ENE 观察池（用工作台缓存，缺失才重新拉日线）。"""
        if self.ene_busy or not self.ene_items:
            if not self.ene_items:
                self.badge.config(text="📐 ENE 方向盘：观察池为空，先在 ENE 工作台加股票",
                                  fg=_ORANGE)
            return
        self.ene_busy = True
        self._fill_hot()
        self.badge.config(text=f"⏳ ENE 扫描 0/{len(self.ene_items)} …", fg=_CYAN)

        def _prog(i, n):
            try:
                self._q.put(lambda: (self.badge.config(
                    text=f"⏳ ENE 扫描 {i}/{n} …", fg=_CYAN)
                    if self._alive else None))
            except Exception:
                pass

        def _w():
            try:
                rows = ene_scan(self.ene_items, self.ene_cache, _prog)
            except Exception as e:                       # noqa: BLE001
                print(f"[ENE 方向盘] 扫描失败: {e}", flush=True)
                rows = []
            try:
                self._q.put(lambda: self._apply_ene(rows))
            except Exception:
                pass

        threading.Thread(target=_w, daemon=True).start()

    def _apply_ene(self, rows):
        if not self._alive:
            return
        self.ene_busy = False
        self.ene_rows = rows or []
        try:
            self.reload()                 # 重绘 + 徽标/车流都换成 ENE（reload 内部处理）
        except Exception:
            try:
                self._fill_hot()
            except Exception:
                pass
            low = ene_low_rows(self.ene_rows)
            high = [r for r in self.ene_rows
                    if _num(r.get("pos")) >= _ENE_POS_HIGH]
            if low or high:
                self.badge.config(
                    text=(f"📐 ENE 低位 {len(low)} 只 ｜ 高位 {len(high)} 只"
                          f" ｜ 观察池 {len(self.ene_rows)} 只"), fg=_GOLD)
            elif self.ene_rows:
                self.badge.config(
                    text=(f"📐 暂无低位/高位股票（已扫描 {len(self.ene_rows)} 只）"),
                    fg=_ORANGE)
            else:
                self.badge.config(text="📐 ENE 扫描完成：没有可用日线数据", fg=_RED)

    # ── 🖱 点路上的车 → 弹出该股 ENE 图 ──
    def _on_road_click(self, e):
        if self.mode != "ene":
            return
        try:
            items = self.road.find_overlapping(e.x - 3, e.y - 3,
                                               e.x + 3, e.y + 3)
        except Exception:
            return
        code = ""
        for it in items:
            try:
                tags = self.road.gettags(it)
            except Exception:
                continue
            for tg in tags:
                m = re.match(r"^car(\d{6})$", str(tg))
                if m:
                    code = m.group(1)
                    break
            if code:
                break
        if not code:
            return
        name = next((r.get("name") for r in self.ene_rows
                     if str(r.get("code")) == code), "") or code
        self._open_ene_pic(code, name)

    def _open_ene_pic(self, code, name=""):
        """ENE 图弹窗（同一只复用窗口，切股只换图）。"""
        try:
            from ui.ene_watch import draw_ene_chart, ene_snapshot
        except ImportError:
            from src.ui.ene_watch import draw_ene_chart, ene_snapshot
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

        win = getattr(self, "_ene_pic", None)
        if win is None or not win.winfo_exists():
            win = tk.Toplevel(self.frame)
            win.configure(bg=_BG)
            win.geometry("1120x760")
            win.title("📐 ENE 图")
            head = tk.Frame(win, bg=_PANEL)
            head.pack(fill=tk.X)
            ttl = tk.Label(head, text="📐 ENE", bg=_PANEL, fg=_GOLD,
                           font=("", 13, "bold"))
            ttl.pack(side=tk.LEFT, padx=10, pady=6)
            sub = tk.Label(head, text="", bg=_PANEL, fg=_DIM, font=("", 10))
            sub.pack(side=tk.LEFT, padx=8)
            tk.Button(head, text="关闭", command=win.destroy, bg=_CARD,
                      fg=_FG, relief="flat", font=("", 11), padx=12).pack(
                side=tk.RIGHT, padx=8, pady=4)
            host = tk.Frame(win, bg=_BG)
            host.pack(fill=tk.BOTH, expand=True)
            fig = Figure(figsize=(10.6, 6.6), dpi=100)
            canvas = FigureCanvasTkAgg(fig, master=host)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            win._fig, win._canvas, win._ttl, win._sub = fig, canvas, ttl, sub
            win.bind("<Escape>", lambda ev: win.destroy())
            self._ene_pic = win
        try:
            win.deiconify()
            win.lift()
            win.focus_force()
        except Exception:
            pass
        win._ttl.config(text=f"📐 {name} {code} · ENE(25,6,6)")
        win._sub.config(text="⏳ 加载日 K…", fg=_CYAN)
        fig_obj, canvas = win._fig, win._canvas

        def _then(df):
            try:
                if not win.winfo_exists():
                    return
            except Exception:
                return
            if df is None or len(df) < 40:
                win._sub.config(text="❌ 日线数据不足/取数失败", fg=_RED)
                return
            snap = ene_snapshot(df) or {}
            if snap.get("ok"):
                col = (_GREEN if snap.get("sig_tag") == "buy"
                       else _RED if snap.get("sig_tag") == "sell" else _GOLD)
                win._sub.config(
                    text=(f"轨道位置 {snap['pos']:.0f}% ｜ 触轨 {snap['touches']} 次 ｜ "
                          f"成功率 {snap['success_rate']:.0f}% ｜ 评分 "
                          f"{snap['score']:.0f} ｜ {snap['signal']}"), fg=col)
            try:
                draw_ene_chart(fig_obj, df, "KDJ",
                               title=f"{name} {code} · ENE 轨道")
                canvas.draw_idle()
            except Exception as e:                       # noqa: BLE001
                win._sub.config(text=f"绘图失败：{e}", fg=_RED)

        df = self.ene_cache.get(code)
        if df is not None:
            _then(df)
            return

        def _w():
            df2 = None
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except ImportError:
                    from src.ui.tab_index_pattern import fetch_kline
                kind = ("etf" if code.startswith(("51", "52", "58", "15", "16"))
                        else "stock")
                df2 = fetch_kline(code, kind, days=260)
                if df2 is not None and len(df2):
                    self.ene_cache[code] = df2
            except Exception as e:                       # noqa: BLE001
                print(f"[ENE 方向盘] {code} 日K失败: {e}", flush=True)
            try:
                self._q.put(lambda: _then(df2))
            except Exception:
                pass

        threading.Thread(target=_w, daemon=True).start()

    def _goto_mainline(self):
        """打开最近一条「主线 / 妖股」存档的综合判断图（附图）。"""
        try:
            try:
                from ui import yaogu_history as _yh
            except ImportError:
                from src.ui import yaogu_history as _yh
            rows = _yh.load_index() or []
            if not rows:
                self.badge.config(text="🖼 还没有主线/妖股存档，先跑一次「🚀 一键主线妖股」",
                                  fg=_ORANGE)
                return
            main = [r for r in rows if r.get("mode") in ("mainline", "main")]
            rec = (main or rows)[0]                # load_index 已按时间倒序
            rid = str(rec.get("id") or "")
            p = rec.get("png") or os.path.join(_yh.HIST_DIR, rid, "comp.png")
            if not os.path.exists(p):
                _yh.show_history_dialog(self.frame.winfo_toplevel())
                self.badge.config(text=f"🖼 综合图缺失，已打开历史数据：{rid}",
                                  fg=_ORANGE)
                return
            from PIL import Image, ImageTk
            im = Image.open(p)
            w, h = im.size
            scale = min(1.0, 1180 / max(1, w))
            if scale < 1.0:
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                               Image.LANCZOS)
            top = tk.Toplevel(self.frame)
            top.title(f"🖼 主线综合图（附图）· {rec.get('tag') or ''} {rid}")
            top.configure(bg=_BG)
            ph = ImageTk.PhotoImage(im)
            lb = tk.Label(top, image=ph, bg=_BG)
            lb.image = ph
            lb.pack(fill=tk.BOTH, expand=True)
            tk.Button(top, text="关闭", command=top.destroy, bg="#455A64",
                      fg="white", relief="flat", padx=14).pack(pady=6)
            top.bind("<Escape>", lambda e: top.destroy())
            self.badge.config(text=f"🖼 已打开主线综合图：{rid}", fg=_CYAN)
        except Exception as e:                       # noqa: BLE001
            self.badge.config(text=f"🖼 打开综合图失败：{e}", fg=_RED)

    # ── 右侧文字面板 ──
    def _fill_info(self):
        d = self.d
        inf = self.info
        inf.configure(state="normal")
        inf.delete("1.0", "end")
        head = "🧭 驾驶数据"
        if self.hist_date:
            head += (f"（🕰 历史 {self.hist_date}"
                     f"{' · API推算' if d.get('api') else ''}）")
        elif d.get("sim"):
            head += "（🧪 模拟）"
        inf.insert("end", head + "\n", ("h",))

        a = d.get("asset")
        if a:
            inf.insert("end", f"{a['kind']}：{a['name']}\n", ("k",))
            line = f"来源 {a['src']} ｜ {a['sub']}\n"
            inf.insert("end", line, ("dim",))
            if a.get("price"):
                inf.insert("end", f"最新 {a['price']:.3f} ｜ 涨跌 {a['pct']:+.2f}% ｜ "
                                  f"5日 {a['ret5']:+.1f}% ｜ 20日 {a['ret20']:+.1f}% ｜ "
                                  f"MA20 偏离 {a['bias']:+.1f}% ｜ 量比 {a['vr']:.2f}\n",
                           ("up" if a["pct"] >= 0 else "dn",))
            else:
                inf.insert("end", f"涨跌 {a['pct']:+.2f}% ｜ 量比 {a['vr']:.2f}\n",
                           ("up" if a["pct"] >= 0 else "dn",))
            inf.insert("end", f"自身温度 {d['temp']:.0f} → 油门 {d['pos']}%（"
                              f"{d['advice']['row'][3]}）｜ 路况 {d['road']['label']}\n",
                       ("k",))

        inf.insert("end", f"温度 {d['temp']:.0f} · 情绪分 {d['score']:.0f} · "
                          f"{d['stage']} · 建议仓位 {d['pos']}%（{d['lvl']}）\n",
                   ("k",))
        inf.insert("end", d["idx_txt"] + "\n",
                   ("up" if d["sh"] >= 0 else "dn",))
        if d.get("api"):
            inf.insert("end",
                       f"量能 {d['amt'] / 12000:.2f}x（对 20 日均量）· "
                       f"等效资金 {d['amt']:.0f} 亿 · 历史日无分时/涨跌家数\n",
                       ("dim",))
        elif d.get("amt"):
            inf.insert("end",
                       f"上涨占比 {d['up_ratio'] * 100:.0f}% · 成交额 {d['amt']:.0f} 亿 · "
                       f"主力净流入 {d['net_sum']:+.0f} 亿 · 融资5日 {d['mchg5']:+.0f} 亿\n",
                       ("dim",))

        inf.insert("end", "\n🎡 方向盘（风格）\n", ("h",))
        inf.insert("end", f"角度 {d['ang']:+.0f}° → {d['style_txt']}\n", ("k",))
        if not a:
            vtxt = "、".join(f"{r.get('name')}({_num(r.get('pct')):+.1f}%)"
                            for r in d["val_rows"]) or "—"
            gtxt = "、".join(f"{r.get('name')}({_num(r.get('pct')):+.1f}%)"
                            for r in d["grow_rows"]) or "—"
            inf.insert("end", f"价值（红利/消费/银行）均 {d['val_avg']:+.2f}%：{vtxt}\n",
                       ("dim",))
            inf.insert("end", f"成长（科创/小票/半导体）均 {d['grow_avg']:+.2f}%：{gtxt}\n",
                       ("dim",))
            inf.insert("end", f"α {d['alpha'] * 100:.0f}% / β {d['beta'] * 100:.0f}% → "
                              f"{d['ab_txt']}\n", ("k",))

        inf.insert("end", "\n🦶 油门 / 刹车（仓位）\n", ("h",))
        evt = " · ".join(d["advice"].get("events") or [])
        inf.insert("end", f"油门 {d['pos']}%（{d['pos_txt']}）｜ 刹车 {d['brake']}%"
                          + (f" ｜ {evt}" if evt else "") + "\n", ("k",))
        inf.insert("end", f"依据：温度 {d['temp']:.0f} → 档位「{d['advice']['row'][3]}」"
                          f"基础 {d['advice']['base']}% "
                          f"{d['advice']['adj']:+d}% → {d['pos']}%\n", ("dim",))

        inf.insert("end", "\n🛣 前方路况\n", ("h",))
        inf.insert("end", f"{d['road']['label']} ｜ "
                          f"{d['weather']['icon']} {d['weather']['label']}"
                          + (f" ｜ {_EXTREME[d['extreme']]['label']}"
                             if d.get("extreme") in _EXTREME else "")
                          + (f" ｜ 场景 {d['scene']}" if d.get("scene") else "")
                          + f"（情绪周期 {d['stage']}）\n", ("k",))
        cars = d.get("cars") or []
        if cars:
            top = sorted(cars, key=lambda x: -_num(x.get("amt")))[:3]
            names = "、".join(f"{c['label']}{c['pct']:+.1f}%" for c in top)
            inf.insert("end",
                       f"🚗 车流 {len(cars)} 辆（每 1000 亿 +1 辆）：{names}\n"
                       "   车越大 = 资金越强 ｜ 越快 = 涨幅越大 ｜ 上涨日领涨板块"
                       "强制开火箭车 ｜ 🏎 赛车 = 龙头/妖股 ｜ 🛡 战车 = 国家队\n",
                       ("dim",))

        inf.insert("end", "\n⚠ 提示\n", ("h",))
        if not d["warn"]:
            inf.insert("end", "  - 未触发明显风险，按当前路况正常行驶\n", ("ok",))
        for lv, name, txt in d["warn"]:
            inf.insert("end", f"  - {name}：{txt}\n", (lv,))

        if not a:
            inf.insert("end", "\n🛡 国家队 / 宽基\n", ("h",))
            team = d.get("team")
            if team:
                inf.insert("end", f"  - {team['text']}\n", ("warn",))
                inf.insert("end", f"  - {team['sub']}\n", ("dim",))
            else:
                inf.insert("end", "  - 暂未发现权重/宽基护盘迹象（指数涨且个股普涨属良性）\n",
                           ("dim",))
        inf.configure(state="disabled")

    # ── 右下角 5 个下拉框：选择标的 ──
    def _watch_boxes(self):
        """兜底：下拉框显示的标的不同于当前激活标的 → 立即取数刷新。"""
        for k, cb in self._boxes.items():
            try:
                v = (cb.get() or "").strip()
            except Exception:
                continue
            if not v or v.startswith("—"):
                continue
            if k != self.active_kind or v != self.active_val:
                self._on_pick(k)
                return

    def _select_asset(self, label, kind="个股"):
        """外部（操盘计划再点方向盘）切换标的：改下拉 + 直接取数。"""
        vals = ["— 全市场 —"] + list(self.lists.get(kind) or [])
        if label not in vals:
            vals.insert(1, label)
        self._boxes[kind].configure(values=vals)
        self._boxes[kind].set(label)
        self._on_pick(kind)

    def _set_active_ui(self, kind=None, val=""):
        """标的下拉的激活态：选中的一行金色高亮，其余灰显。"""
        on = bool(kind and val and not str(val).startswith("—"))
        self.active_kind = kind if on else None
        self.active_val = str(val) if on else ""
        for k, (row, lb) in self._rows.items():
            act = on and k == kind
            try:
                row.config(highlightbackground=(_GOLD if act else _CARD))
                lb.config(text=("● " if act else "○ ") + k,
                          fg=(_GOLD if act else _DIM),
                          font=("", 10, "bold" if act else "normal"))
            except Exception:
                pass
        if on:
            self._box_state.config(text=f"当前激活：{kind} · {val}", fg=_GOLD)
        else:
            self._box_state.config(text="当前激活：— 全市场 —（未选标的）",
                                   fg=_DIM)

    def _on_pick(self, kind):
        val = self._boxes[kind].get() or ""
        if not val or val.startswith("—"):
            self.asset = None
            self._set_active_ui()
            self.reload()
            return
        # 只允许一个标的激活：其余下拉自动复位
        for k, cb in self._boxes.items():
            if k != kind:
                cb.set("— 全市场 —")
        self._set_active_ui(kind, val)
        self.asset = {"loading": True}
        self.badge.config(text=f"⏳ 正在取数：{kind} · {val} …", fg=_CYAN)

        def _w():
            try:
                if kind == "国家队":
                    d = team_asset_drive(val)
                else:
                    snap = self.hist_snap or (
                        self.get_snap() if callable(self.get_snap) else None)
                    d = asset_drive(kind, val, snap)
            except Exception as e:                       # noqa: BLE001
                d = {"empty": True, "err": str(e)[:60]}
            try:
                self._q.put(lambda: self._apply_asset(d, kind, val))
            except Exception:
                pass

        threading.Thread(target=_w, daemon=True).start()

    def _apply_asset(self, d, kind, val):
        if not self._alive:
            return
        if d.get("empty"):
            self.asset = None
            self._set_active_ui()
            self.reload()
            self.badge.config(text=f"⚠ {kind}·{val} 取数失败：{d.get('err', '')}",
                              fg=_RED)
            return
        self.asset = d
        for k, cb in self._boxes.items():
            if k != kind:
                cb.set("— 全市场 —")
        self._set_active_ui(kind, val)
        self.reload()

    def _reset_all(self):
        self.asset = None
        self.sim = {}
        self.parked = False
        self.hist_snap = None
        self.hist_date = ""
        self.scene = None
        for cb in self._boxes.values():
            cb.set("— 全市场 —")
        self._set_active_ui()
        self.reload()

    def _refresh_box(self, kind):
        self._boxes[kind].config(
            values=["— 全市场 —"] + self.lists.get(kind, []))

    # ── ✎ 标的库维护（增删改，落盘）──
    def _manage(self, kind):
        win = tk.Toplevel(self.frame)
        win.title(f"✎ 管理「{kind}」标的库")
        win.configure(bg=_BG)
        win.geometry("520x420")
        win.transient(self.frame.winfo_toplevel())
        tk.Label(win, text=f"{kind}：选中后按该标的自身数据生成驾驶图",
                 bg=_BG, fg=_GOLD, font=("", 11, "bold")).pack(pady=6)
        body = tk.Frame(win, bg=_BG)
        body.pack(fill=tk.BOTH, expand=True, padx=10)
        lb = tk.Listbox(body, bg=_PANEL, fg=_FG, font=("", 11), bd=0,
                        selectbackground="#2f6fb0", activestyle="none")
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for v in self.lists.get(kind, []):
            lb.insert("end", v)
        sb = tk.Scrollbar(body, command=lb.yview)
        sb.pack(side=tk.LEFT, fill=tk.Y)
        lb.config(yscrollcommand=sb.set)
        ent = tk.Entry(win, bg=_PANEL, fg=_FG, insertbackground=_FG,
                       font=("", 11), bd=0)
        ent.pack(fill=tk.X, padx=10, pady=6)
        tk.Label(win, text="格式：名称 代码（如 贵州茅台 600519 / sh512480 / 纽约黄金）",
                 bg=_BG, fg=_DIM, font=("", 9)).pack(anchor="w", padx=10)

        def _add():
            v = ent.get().strip()
            if v and v not in self.lists.get(kind, []):
                self.lists.setdefault(kind, []).append(v)
                lb.insert("end", v)
                ent.delete(0, "end")
                save_lists(self.lists)
                self._refresh_box(kind)

        def _del():
            sel = lb.curselection()
            if not sel:
                return
            v = lb.get(sel[0])
            lb.delete(sel[0])
            try:
                self.lists[kind].remove(v)
            except ValueError:
                pass
            save_lists(self.lists)
            self._refresh_box(kind)

        def _upd():
            sel = lb.curselection()
            v = ent.get().strip()
            if not sel or not v:
                return
            old = lb.get(sel[0])
            lb.delete(sel[0])
            lb.insert(sel[0], v)
            try:
                i = self.lists[kind].index(old)
                self.lists[kind][i] = v
            except ValueError:
                self.lists.setdefault(kind, []).append(v)
            save_lists(self.lists)
            self._refresh_box(kind)

        lb.bind("<<ListboxSelect>>",
                lambda e: (ent.delete(0, "end"),
                           ent.insert(0, lb.get(lb.curselection()[0]))
                           if lb.curselection() else None))
        bar = tk.Frame(win, bg=_BG)
        bar.pack(fill=tk.X, pady=8)
        for txt, fn, col in (("＋ 添加", _add, _GREEN), ("✎ 修改", _upd, _GOLD),
                             ("－ 删除", _del, _RED),
                             ("关闭", win.destroy, _DIM)):
            tk.Button(bar, text=txt, command=fn, bg=_CARD, fg=col,
                      relief="flat", font=("", 11), padx=12).pack(
                side=tk.LEFT, padx=6)

    # ── 🅿 休息站：踩刹车 = 清仓休息 ──
    def _on_pedal(self, e):
        w = self.pedal.winfo_width() or 544
        if e.x > w * 0.46:
            self._park()
        else:
            self._unpark()

    def _safe_reload(self):
        """重绘；失败也要保证休息/上路状态能反映到界面上。"""
        try:
            self.reload()
            return True
        except Exception as e:                       # noqa: BLE001
            print(f"[方向盘] 重绘失败: {e}", flush=True)
            traceback.print_exc()
            d = dict(self.d or {})
            if d:
                d["parked"] = bool(self.parked)
                d["scene"] = _REST if self.parked else self.scene
                if self.parked:
                    d["pos"] = 0
                self.d = d
                for fn in (self._draw_wheel_all, self._draw_road_static,
                           self._draw_road_dyn, self._fill_info):
                    try:
                        fn()
                    except Exception:
                        pass
            self.badge.config(text=f"⚠ 重绘失败：{e}", fg=_RED)
            return False

    def _park(self):
        """踩刹车：把股票清掉，进服务区休息（咖啡 + 薯片）。"""
        self.parked = True
        self.scene = _REST
        self._safe_reload()
        self.badge.config(
            text="🅿 已清仓进服务区：喝咖啡、吃薯片，等情绪周期转暖再上路",
            fg=_ORANGE)

    def _unpark(self):
        if not self.parked:
            return
        self.parked = False
        if self.scene == _REST:
            self.scene = None
        self._safe_reload()
        self.badge.config(text="▶ 已重新上路：按当前温度/路况控制油门", fg=_CYAN)

    # ── 🎵 背景音乐（休息 / 高速 / 巡航 自动切曲）──
    def _music_scene(self):
        d = self.d or {}
        if d.get("parked"):
            return "休息"
        if (d.get("road") or {}).get("kind") == "highway":
            return "高速"
        return "巡航"

    def _music_label(self):
        if self.music is None:
            return
        if self.music.on:
            self.btn_music.config(text="🎵 音乐 开")
            self.btn_music.configure(fg=_GREEN)
        else:
            self.btn_music.config(text="🎵 音乐 关")
            self.btn_music.configure(fg=_DIM)

    def _music_sync(self, force=False):
        if self.music is None:
            return
        try:
            self.music.sync(self._music_scene(), force=force)
        except Exception as e:                       # noqa: BLE001
            print(f"[方向盘] 音乐切换失败: {e}", flush=True)

    def _toggle_music(self):
        if self.music is None:
            self.badge.config(text="🎵 音乐模块不可用（drive_music 导入失败）",
                              fg=_RED)
            return
        on = self.music.toggle()
        self._music_label()
        self._music_sync(force=True)
        if on:
            self.badge.config(
                text=f"🎵 音乐已开启（{self._music_scene()}）· {self.music.current_name()}",
                fg=_GREEN)
        else:
            self.badge.config(text="🎵 音乐已关闭", fg=_DIM)

    def _open_music(self):
        if self.music is None:
            self.badge.config(text="🎵 音乐模块不可用（drive_music 导入失败）",
                              fg=_RED)
            return
        try:
            _dm.show_manager(self.frame.winfo_toplevel(), self.music,
                             on_close=lambda: (self._music_sync(force=True),
                                               self._music_label()))
        except Exception as e:                       # noqa: BLE001
            self.badge.config(text=f"🎼 曲库打开失败：{e}", fg=_RED)

    # ── 🔠 字号调节 ──
    def _apply_font(self):
        fs = int(self.fs)
        try:
            self.info.configure(font=("", fs))
            self.info.tag_configure("h", foreground=_GOLD,
                                    font=("", fs + 1, "bold"))
            self.info.tag_configure("k", foreground=_FG, font=("", fs))
            self.info.tag_configure("danger", foreground=_RED,
                                    font=("", fs, "bold"))
            self.info.tag_configure("dim", foreground=_DIM,
                                    font=("", max(9, fs - 2)))
        except Exception:
            return
        try:
            if self.d:
                self._fill_info()
        except Exception:
            pass

    def _font_step(self, dv):
        self.fs = int(max(10, min(22, self.fs + dv)))
        self._apply_font()
        save_font_size(self.fs)
        try:
            self.badge.config(text=f"🔠 说明文字字号 {self.fs}（A− / A+ 调节）",
                              fg=_CYAN)
        except Exception:
            pass

    def _toggle_park(self):
        self._unpark() if self.parked else self._park()

    # ── ⛶ 路况全屏 / ▾ 标的栏隐藏 ──
    def _toggle_full(self):
        self.full = not self.full
        try:
            if self.full:
                self.head.pack_forget()
                self.bottom.pack_forget()
                self.road.pack_configure(fill=tk.BOTH, expand=True,
                                         padx=0, pady=0)
                tk.Misc.tkraise(self.road)          # Canvas 的 lift 是画布图元，改用控件级 raise
                self.btn_exit = tk.Button(
                    self.frame, text="❐ 退出全屏（Esc）",
                    command=self._toggle_full, bg="#000000", fg=_GOLD,
                    relief="flat", font=("", 12, "bold"), padx=12)
                self.btn_exit.place(relx=1.0, x=-14, y=12, anchor="ne")
                self.btn_exit.lift()
                self.road.bind("<Escape>", lambda e: self._toggle_full())
                self.road.focus_set()
                self.badge.config(text="⛶ 路况全屏中：点右上「退出全屏」返回", fg=_CYAN)
            else:
                try:
                    self.btn_exit.destroy()
                except Exception:
                    pass
                self.road.pack_configure(fill=tk.X, expand=False,
                                         padx=8, pady=(6, 0))
                self.road.configure(height=300)
                self.head.pack(fill=tk.X, before=self.body)
                self.bottom.pack(fill=tk.BOTH, expand=True)
            self.frame.update_idletasks()
            self._draw_road_static()
        except Exception as e:                       # noqa: BLE001
            print(f"[方向盘] 全屏切换失败: {e}", flush=True)

    def _toggle_sel(self):
        """隐藏 / 显示底部 5 个标的下拉框面板。"""
        try:
            if self.sel.winfo_ismapped():
                self.sel.pack_forget()
                self.btn_sel.config(text="▴ 标的栏")
            else:
                self.sel.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0),
                              before=self.info)
                self.btn_sel.config(text="▾ 标的栏")
        except Exception as e:                       # noqa: BLE001
            print(f"[方向盘] 标的栏切换失败: {e}", flush=True)

    # ── 🧪 模拟 ──
    def _open_sim(self):
        d = self.d or {}
        win = tk.Toplevel(self.frame)
        win.title("🧪 模拟 · 换数据 / 换气候背景 / 换场景")
        win.configure(bg=_BG)
        win.geometry("560x560")
        win.transient(self.frame.winfo_toplevel())
        tk.Label(win, text="拖动 / 修改后点「应用」即按新数据重画方向盘与路况",
                 bg=_BG, fg=_GOLD, font=("", 11, "bold")).pack(pady=6)
        box = tk.Frame(win, bg=_BG)
        box.pack(fill=tk.BOTH, expand=True, padx=14)

        v_temp = tk.DoubleVar(value=self.sim.get("temp", _num(d.get("temp"), 50)))
        v_ang = tk.DoubleVar(value=self.sim.get("ang", _num(d.get("ang"), 0)))
        v_pos = tk.DoubleVar(value=self.sim.get("pos", _num(d.get("pos"), 50)))
        ents = {}
        for key, label, val in (
                ("amt", "成交额（亿）", self.sim.get("amt", _num(d.get("amt"), 12000))),
                ("net", "主力净流入（亿）", self.sim.get("net", _num(d.get("net_sum"), 0))),
                ("mchg5", "融资5日增减（亿）", self.sim.get("mchg5", _num(d.get("mchg5"), 0))),
                ("up_ratio", "上涨占比 0~1", self.sim.get("up_ratio", _num(d.get("up_ratio"), 0.5)))):
            row = tk.Frame(box, bg=_BG)
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=label, bg=_BG, fg=_FG, width=16, anchor="w",
                     font=("", 10)).pack(side=tk.LEFT)
            e = tk.Entry(row, bg=_PANEL, fg=_FG, insertbackground=_FG,
                         font=("", 10), bd=0, width=16)
            e.insert(0, str(val))
            e.pack(side=tk.LEFT)
            ents[key] = e

        def _scale(label, var, lo, hi):
            row = tk.Frame(box, bg=_BG)
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=label, bg=_BG, fg=_FG, width=16, anchor="w",
                     font=("", 10)).pack(side=tk.LEFT)
            sc = tk.Scale(row, variable=var, from_=lo, to=hi,
                          orient=tk.HORIZONTAL, bg=_BG, fg=_FG,
                          troughcolor=_PANEL, bd=0, highlightthickness=0,
                          length=300, sliderrelief="flat")
            sc.pack(side=tk.LEFT)

        _scale("市场温度 0~100", v_temp, 0, 100)
        _scale("方向盘角度 −55~55", v_ang, -55, 55)
        _scale("建议仓位 0~100", v_pos, 0, 100)

        wk = {w_[1]: w_[2] for w_ in _WEATHER}
        w_vals = [f"{k}｜{v}" for k, v in wk.items()]
        cur_w = (d.get("weather") or {}).get("kind", "cloud")
        roww = tk.Frame(box, bg=_BG)
        roww.pack(fill=tk.X, pady=3)
        tk.Label(roww, text="天气", bg=_BG, fg=_FG, width=16, anchor="w",
                 font=("", 10)).pack(side=tk.LEFT)
        cb_w = _Drop(roww, w_vals, width=24)
        cb_w.set(next((f"{k}｜{v}" for k, v in wk.items() if k == cur_w),
                      w_vals[0] if w_vals else ""))
        cb_w.pack(side=tk.LEFT)

        rowe = tk.Frame(box, bg=_BG)
        rowe.pack(fill=tk.X, pady=3)
        tk.Label(rowe, text="极端气象", bg=_BG, fg=_FG, width=16, anchor="w",
                 font=("", 10)).pack(side=tk.LEFT)
        ext_names = ["— 不叠加 —"] + [f"{k}｜{v['label']}" for k, v in _EXTREME.items()]
        cb_e = _Drop(rowe, ext_names, width=24)
        cur_e = d.get("extreme") or ""
        cb_e.set(f"{cur_e}｜{_EXTREME[cur_e]['label']}" if cur_e in _EXTREME
                 else "— 不叠加 —")
        cb_e.pack(side=tk.LEFT)

        rows = tk.Frame(box, bg=_BG)
        rows.pack(fill=tk.X, pady=3)
        tk.Label(rows, text="场景（气候库·旅游等）", bg=_BG, fg=_FG,
                 width=16, anchor="w", font=("", 10)).pack(side=tk.LEFT)
        cb_s = _Drop(rows, ["— 无 —"] + _scene_names(), width=24)
        cb_s.set(self.scene or "— 无 —")
        cb_s.pack(side=tk.LEFT)

        tk.Label(win, text=("极端气象会自动映射：过热→火山喷发 ｜ 冰点→海啸 ｜ "
                            "大亏损日→地震 ｜ 奇迹日→烟火 ｜ 普跌→战火"),
                 bg=_BG, fg=_DIM, font=("", 9)).pack(anchor="w", padx=14)

        def _apply():
            def _f(e, dv=0.0):
                try:
                    return float(e.get())
                except Exception:
                    return dv
            sim = {"temp": v_temp.get(), "ang": v_ang.get(),
                   "pos": v_pos.get(),
                   "amt": _f(ents["amt"], 12000.0),
                   "net": _f(ents["net"], 0.0),
                   "mchg5": _f(ents["mchg5"], 0.0),
                   "up_ratio": _f(ents["up_ratio"], 0.5)}
            wsel = cb_w.get().split("｜")[0]
            if wsel:
                sim["weather"] = wsel
            esel = cb_e.get()
            sim["extreme"] = "" if esel.startswith("—") else esel.split("｜")[0]
            ssel = cb_s.get()
            sim["scene"] = None if ssel.startswith("—") else ssel
            self.sim = sim
            self.scene = sim["scene"]
            self.reload()
            win.destroy()

        bar = tk.Frame(win, bg=_BG)
        bar.pack(fill=tk.X, pady=8)
        tk.Button(bar, text="✅ 应用", command=_apply, bg=_CARD, fg=_GREEN,
                  relief="flat", font=("", 11), padx=14).pack(side=tk.LEFT, padx=8)
        tk.Button(bar, text="↺ 重置（回到真实数据）",
                  command=lambda: (self._reset_sim(), win.destroy()),
                  bg=_CARD, fg=_CYAN, relief="flat", font=("", 11),
                  padx=14).pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="关闭", command=win.destroy, bg=_CARD, fg=_DIM,
                  relief="flat", font=("", 11), padx=14).pack(side=tk.RIGHT, padx=8)

    def _reset_sim(self):
        self.sim = {}
        self.scene = None
        self.reload()

    # ── 🕰 历史 ──
    def _open_hist(self):
        _tcp = None
        dates = []
        try:
            try:
                from ui import tab_caopan as _tcp
            except ImportError:
                from src.ui import tab_caopan as _tcp
            dates = _tcp.list_archives()
        except Exception as e:                           # noqa: BLE001
            print(f"[方向盘] 历史存档读取失败: {e}", flush=True)
        win = tk.Toplevel(self.frame)
        win.title("🕰 历史 · 日历回溯当日气候与方向盘")
        win.configure(bg=_BG)
        win.geometry("470x560")
        win.transient(self.frame.winfo_toplevel())
        tk.Label(win, text="📅 点日历选任一交易日（10月/11月…都可以）",
                 bg=_BG, fg=_GOLD, font=("", 11, "bold")).pack(pady=(10, 2))
        tk.Label(win, text="绿色日期 = 当日有操盘存档（精确）；其余日期用指数/宽基"
                          "日线接口推算",
                 bg=_BG, fg=_DIM, font=("", 9)).pack(pady=(0, 4))
        self._hist_pick = self.hist_date or datetime.now().strftime("%Y-%m-%d")
        cal = _Calendar(win, marks=dates,
                        on_pick=lambda ds: setattr(self, "_hist_pick", ds))
        cal.pack(padx=16, pady=2)
        if self.hist_date:
            cal.sel = self.hist_date
            cal._draw()
        tk.Label(win, text=f"本地存档 {len(dates)} 天："
                          f"{', '.join(sorted(dates)[-6:]) if dates else '无'}",
                 bg=_BG, fg=_DIM, font=("", 8)).pack(pady=(2, 4))

        def _load():
            dt = getattr(self, "_hist_pick", "") or cal.sel
            if _tcp is not None and dt in dates:
                snap = _tcp.load_archive(dt)
                if snap:
                    self.hist_snap = snap
                    self.hist_api = None
                    self.hist_date = dt
                    self.asset = None
                    for cb in self._boxes.values():
                        cb.set("— 全市场 —")
                    self.reload()
                    win.destroy()
                    return
            self._load_hist_api(dt)
            win.destroy()

        bar = tk.Frame(win, bg=_BG)
        bar.pack(fill=tk.X, pady=10)
        tk.Button(bar, text="📂 载入选中日", command=_load, bg=_CARD,
                  fg=_GREEN, relief="flat", font=("", 11), padx=14).pack(
            side=tk.LEFT, padx=10)
        tk.Button(bar, text="↺ 恢复最新",
                  command=lambda: (self._restore_now(), win.destroy()),
                  bg=_CARD, fg=_CYAN, relief="flat", font=("", 11),
                  padx=14).pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="关闭", command=win.destroy, bg=_CARD, fg=_DIM,
                  relief="flat", font=("", 11), padx=14).pack(side=tk.RIGHT,
                                                              padx=10)

    def _load_hist_api(self, dt):
        """无存档日：后台用指数/宽基日线接口推算当日驾驶数据。"""
        self.badge.config(text=f"⏳ 正在用 API 取 {dt} 的指数/宽基日线…",
                          fg=_CYAN)

        def work():
            try:
                d = hist_drive_from_api(dt)
            except Exception as e:                       # noqa: BLE001
                d = None
                print(f"[方向盘] API 历史推算失败: {e}", flush=True)
            self._q.put(lambda: self._apply_hist_api(dt, d))

        threading.Thread(target=work, daemon=True).start()

    def _apply_hist_api(self, dt, d):
        if not self._alive:
            return
        if not d:
            self.badge.config(text=f"⚠ {dt} 取不到行情（非交易日或接口异常）",
                              fg=_RED)
            return
        self.hist_snap = None
        self.hist_api = d
        self.hist_date = d.get("date") or dt
        self.asset = None
        for cb in self._boxes.values():
            cb.set("— 全市场 —")
        self._set_active_ui()
        self.reload()

    def _restore_now(self):
        self.hist_snap = None
        self.hist_api = None
        self.hist_date = ""
        self.reload()

    # ── 🎬 录制 / 💟 表情包 ──
    def _share_dir(self):
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.isdir(desk):
            return desk
        d = os.path.join(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))), "data", "share")
        os.makedirs(d, exist_ok=True)
        return d

    def _export(self, emoji=False):
        d = self.d or {}
        if not d or d.get("empty"):
            self.badge.config(text="暂无数据可录制", fg=_ORANGE)
            return
        ts = datetime.now().strftime("%H%M%S")
        day = d.get("date") or d.get("trade_date") or datetime.now().strftime("%Y%m%d")
        name = (f"方向盘表情_{day}_{ts}.gif" if emoji
                else f"方向盘驾驶_{day}_{ts}.gif")
        path = os.path.join(self._share_dir(), name)
        self.badge.config(text="⏳ 正在生成动画…", fg=_CYAN)
        try:
            info_text = self.info.get("1.0", "end").strip()
        except Exception:
            info_text = ""
        badge_text = str(self.badge.cget("text"))

        def _w():
            try:
                frames, fps = _render_gif(d, emoji, info_text, badge_text, self.fs)
                frames[0].save(path, save_all=True, append_images=frames[1:],
                               duration=int(1000 / fps), loop=0,
                               optimize=True, disposal=1)
                ok, err = True, ""
            except Exception as e:                       # noqa: BLE001
                ok, err = False, str(e)[:120]
            try:
                self._q.put(lambda: self._export_done(ok, err, path, emoji))
            except Exception:
                pass

        threading.Thread(target=_w, daemon=True).start()

    def _export_done(self, ok, err, path, emoji):
        if not self._alive:
            return
        if not ok:
            self.badge.config(text=f"⚠ 生成失败：{err}", fg=_RED)
            return
        self.reload()
        self.badge.config(text=f"{'💟 表情包' if emoji else '🎬 录制'}已保存",
                          fg=_GREEN)
        win = tk.Toplevel(self.frame)
        win.title("已生成 · 可直接分享")
        win.configure(bg=_BG)
        win.geometry("520x220")
        win.transient(self.frame.winfo_toplevel())
        tk.Label(win, text=("💟 微信表情包（240×240 循环动图）" if emoji
                            else "🎬 驾驶整屏动画（1020×753，含页头/路况/方向盘/说明）"),
                 bg=_BG, fg=_GOLD, font=("", 12, "bold")).pack(pady=8)
        tk.Label(win, text="保存路径：", bg=_BG, fg=_DIM, font=("", 10)).pack(
            anchor="w", padx=14)
        ent = tk.Entry(win, bg=_PANEL, fg=_FG, bd=0, font=("", 10))
        ent.insert(0, path)
        ent.pack(fill=tk.X, padx=14, pady=4)
        tk.Label(win, text="GIF 可直接发微信 / 朋友圈；表情包还能加成微信自定义表情",
                 bg=_BG, fg=_DIM, font=("", 9)).pack(anchor="w", padx=14)

        def _reveal():
            try:
                import subprocess
                subprocess.Popen(["open", "-R", path])
            except Exception:
                pass

        bar = tk.Frame(win, bg=_BG)
        bar.pack(fill=tk.X, pady=10)
        tk.Button(bar, text="📂 打开所在文件夹", command=_reveal, bg=_CARD,
                  fg=_CYAN, relief="flat", font=("", 11), padx=12).pack(
            side=tk.LEFT, padx=12)
        tk.Button(bar, text="关闭", command=win.destroy, bg=_CARD, fg=_DIM,
                  relief="flat", font=("", 11), padx=12).pack(side=tk.RIGHT,
                                                              padx=12)

    def _record(self):
        self._export(emoji=False)

    def _emoji(self):
        self._export(emoji=True)

    # ── 动画循环 ──
    def _tick(self):
        if not self._alive:
            return
        try:
            if not self.frame.winfo_exists():
                self._alive = False
                try:
                    if self.music is not None:
                        self.music.close()
                except Exception:
                    pass
                return
            # 后台线程排队的回调（取数完成 / 导出完成）在主线程执行
            for _ in range(4):
                try:
                    fn = self._q.get_nowait()
                except queue.Empty:
                    break
                try:
                    fn()
                except Exception as e:                   # noqa: BLE001
                    print(f"[方向盘] 回调失败: {e}", flush=True)
            # 下拉框值变了就立刻生效（防止漏掉 <<ComboboxSelected>>）
            try:
                self._watch_boxes()
            except Exception:
                pass
            self.t += 0.09
            if self.d and not self.d.get("empty"):
                try:
                    self._draw_road_dyn()
                except Exception:
                    pass
            self.frame.after(90, self._tick)
        except tk.TclError:
            self._alive = False

    def close(self):
        self._alive = False
        try:
            if self.music is not None:
                self.music.close()
        except Exception:
            pass
        try:
            self.parent._steering_overlay = None
        except Exception:
            pass
        try:
            if self.popup:
                self.frame.winfo_toplevel().destroy()
            else:
                self.frame.destroy()
        except Exception:
            pass


def open_quant_wheel(parent, metrics=None):
    """📚 量化方向盘弹窗：广度 / 量能 / 波动 / 大小盘 / 集中度 → 驾驶舱。

    metrics 由「量化参考」页 `_quant_metrics()` 生成（宽基 20/60 日、
    6060 广度与峰值、量能倍数、年化波动、小盘-大盘超额、集中度）。
    """
    old = getattr(parent, "_quant_wheel", None)
    if old is not None:
        try:
            if old.winfo_exists():
                old.deiconify()
                old.lift()
                old.focus_force()
                return old
        except Exception:
            pass
    win = tk.Toplevel(parent)
    win.title("📚 量化方向盘 · 广度/量能/风格")
    win.configure(bg=_BG)
    win.geometry("1360x1000")
    try:
        win.transient(parent.winfo_toplevel() if parent else None)
    except Exception:
        pass
    fr = tk.Frame(win, bg=_BG)
    fr.pack(fill=tk.BOTH, expand=True)
    try:
        ov = _Steering(fr, lambda: None, None, popup=True, mode="quant",
                       quant=metrics or {})
    except Exception as e:                                   # noqa: BLE001
        print(f"[量化方向盘] 打开失败: {e}", flush=True)
        win.destroy()
        return None
    try:
        fr._steering_overlay = ov
        parent._quant_wheel = win
        win.bind("<Destroy>", lambda e: (
            setattr(parent, "_quant_wheel", None)
            if e.widget is win else None))
    except Exception:
        pass
    win.bind("<Escape>", lambda e: ov.close())
    return win


def open_stock_wheel(parent, label, get_snap=None, get_full=None):
    """弹窗：显示「当前选中个股」的方向盘（油门 / 刹车 / 路况 / 提示）。

    操盘计划上方点「🎡 方向盘」时调用；label 形如「贵州茅台 600519」。
    已开着弹窗时直接切换标的（不再新开窗口）。
    """
    old = getattr(parent, "_stock_wheel", None)
    if old is not None:
        try:
            if old.winfo_exists():
                fr0 = old.winfo_children()[0]
                ov0 = getattr(fr0, "_steering_overlay", None)
                if ov0 is not None and ov0._alive:
                    old.deiconify()
                    old.lift()
                    old.focus_force()
                    old.title(f"🎡 {label} · 个股方向盘")
                    ov0._select_asset(label)
                    return old
        except Exception:
            pass
    win = tk.Toplevel(parent)
    win.title(f"🎡 {label} · 个股方向盘")
    win.configure(bg=_BG)
    win.geometry("1360x1000")
    win.transient(parent.winfo_toplevel() if parent else None)
    fr = tk.Frame(win, bg=_BG)
    fr.pack(fill=tk.BOTH, expand=True)
    ov = _Steering(fr, get_snap or (lambda: None), get_full, popup=True)
    try:
        fr._steering_overlay = ov
        parent._stock_wheel = win
        win.bind("<Destroy>", lambda e: (
            setattr(parent, "_stock_wheel", None)
            if e.widget is win else None))
    except Exception:
        pass
    win.bind("<Escape>", lambda e: ov.close())

    def _pick():
        if not ov._alive:
            return
        ov._select_asset(label)

    win.after(300, _pick)
    return win


def open_steering(parent, get_snap, get_full=None):
    """在 parent（驾驶舱 Tab 的 Frame）内打开方向盘；已存在则刷新。"""
    old = getattr(parent, "_steering_overlay", None)
    if old is not None and getattr(old, "alive", False):
        old.reload()
        return old
    ov = _Steering(parent, get_snap, get_full)
    try:
        parent._steering_overlay = ov
    except Exception:
        pass
    return ov


def _latest_caopan_snap():
    """ENE 模式没有当日快照时，退回最近一天的操盘存档（车流背景用）。"""
    try:
        try:
            from ui import tab_caopan as _tcp
        except ImportError:
            from src.ui import tab_caopan as _tcp
        ds = _tcp.list_archives()
        if ds:
            return _tcp.load_archive(ds[-1])
    except Exception:
        pass
    return None


def open_ene_wheel(parent, items=None, cache=None):
    """📐 ENE 方向盘弹窗：ENE 观察池的「低位车流 + 低位股票列表」。

    - 右下面板：贴近/跌破 lower 且三线向上的股票（点名字 → 该股驾驶舱）
    - 车流：观察池 ENE 股票；位置越低离车头越近越大，成功率越高车越大
    """
    old = getattr(parent, "_ene_wheel", None)
    if old is not None:
        try:
            if old.winfo_exists():
                old.deiconify()
                old.lift()
                old.focus_force()
                return old
        except Exception:
            pass
    win = tk.Toplevel(parent)
    win.title("📐 ENE 方向盘 · 低位车流")
    win.configure(bg=_BG)
    win.geometry("1360x1000")
    try:
        win.transient(parent.winfo_toplevel() if parent else None)
    except Exception:
        pass
    fr = tk.Frame(win, bg=_BG)
    fr.pack(fill=tk.BOTH, expand=True)
    try:
        ov = _Steering(fr, _latest_caopan_snap, None, popup=True, mode="ene",
                       ene_items=items or [], ene_cache=cache or {})
    except Exception as e:                                   # noqa: BLE001
        print(f"[ENE 方向盘] 打开失败: {e}", flush=True)
        win.destroy()
        return None
    try:
        fr._steering_overlay = ov
        parent._ene_wheel = win
        win.bind("<Destroy>", lambda e: (
            setattr(parent, "_ene_wheel", None)
            if e.widget is win else None))
    except Exception:
        pass
    win.bind("<Escape>", lambda e: ov.close())
    return win
