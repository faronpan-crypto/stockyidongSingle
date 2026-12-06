"""🎠 走马灯：当前标的与多组指数/板块ETF/个股的当日半小时走势与相关性比对。

分组：正向相关 / 逆向相关 / 超级相关 / 对冲相关。
数据：新浪 30 分钟历史（约 250 日）+ 当日半小时路径，10 分钟缓存。
"""
from __future__ import annotations

import queue
import re
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk

import numpy as np

import matplotlib
matplotlib.rcParams["font.sans-serif"] = [
    "PingFang SC", "Heiti TC", "Arial Unicode MS", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

_CACHE: dict[str, tuple] = {}
_LOCK = threading.Lock()
_TTL = 600

_SLOTS = ["10:00", "10:30", "11:00", "11:30",
          "13:30", "14:00", "14:30", "15:00"]

_CAT_COLOR = {"超级相关": "#E65100", "正向": "#C62828",
              "逆向": "#2E7D32", "对冲": "#1565C0"}

_PRESET = [
    # ── 宽基指数 ──
    ("上证指数", "000001", "index"), ("深证成指", "399001", "index"),
    ("创业板指", "399006", "index"), ("科创50", "000688", "index"),
    ("沪深300", "000300", "index"), ("中证500", "000905", "index"),
    ("中证1000", "000852", "index"), ("上证50", "000016", "index"),
    ("中证红利", "000922", "index"),
    # ── 宽基 ETF ──
    ("沪深300ETF", "510300", "etf"), ("中证500ETF", "510500", "etf"),
    ("中证1000ETF", "512100", "etf"), ("上证50ETF", "510050", "etf"),
    ("创业板ETF", "159915", "etf"), ("科创50ETF", "588000", "etf"),
    # ── 行业/主题 ETF ──
    ("半导体ETF", "512480", "etf"), ("芯片ETF", "159995", "etf"),
    ("芯片50", "512760", "etf"), ("AI算力", "515070", "etf"),
    ("通信ETF", "515880", "etf"), ("电子ETF", "515260", "etf"),
    ("游戏ETF", "159869", "etf"), ("传媒ETF", "512980", "etf"),
    ("光伏ETF", "515790", "etf"), ("新能源ETF", "516160", "etf"),
    ("新能源车", "515030", "etf"), ("电池ETF", "159755", "etf"),
    ("军工ETF", "512660", "etf"), ("证券ETF", "512880", "etf"),
    ("券商ETF", "512000", "etf"), ("银行ETF", "512800", "etf"),
    ("房地产ETF", "512200", "etf"), ("煤炭ETF", "515220", "etf"),
    ("有色ETF", "512400", "etf"), ("基建ETF", "516970", "etf"),
    ("电力ETF", "159611", "etf"), ("红利ETF", "510880", "etf"),
    ("红利低波", "512890", "etf"), ("消费ETF", "159928", "etf"),
    ("酒ETF", "512690", "etf"), ("医药ETF", "512010", "etf"),
    ("创新药", "515120", "etf"), ("医药50", "159929", "etf"),
    ("机器人ETF", "515900", "etf"), ("钢铁ETF", "515210", "etf"),
    # ── 跨境/避险 ──
    ("纳指100", "513100", "etf"), ("标普500", "513500", "etf"),
    ("恒生科技", "513180", "etf"), ("中概互联", "513050", "etf"),
    ("黄金ETF", "518880", "etf"), ("十年国债", "511260", "etf"),
    # ── 个股 ──
    ("贵州茅台", "600519", "stock"), ("五粮液", "000858", "stock"),
    ("宁德时代", "300750", "stock"), ("长江电力", "600900", "stock"),
    ("紫金矿业", "601899", "stock"), ("招商银行", "600036", "stock"),
    ("中际旭创", "300308", "stock"), ("新易盛", "300502", "stock"),
    ("中科曙光", "603019", "stock"), ("浪潮信息", "000977", "stock"),
    ("金健米业", "600127", "stock"), ("索菱股份", "002766", "stock"),
    ("大众交通", "600611", "stock"), ("浙江世宝", "002703", "stock"),
    ("中通客车", "000957", "stock"),
]

# 单次最多展示的对比组数量（候选池约 60+，按相关强度取前 50）
MAX_GROUPS = 50

# 相关性字典：type=强正/负/对冲；a/b=(名称, 代码, 类型)，代码为 None 表示暂无对应 ETF/指数。
# r 为用户给定的预期皮尔逊相关系数；approx=True 表示用近似 ETF 代理板块。
RELATION_DICT = [
    {"type": "强正", "r": 0.85, "a": ("AI算力", "515070", "etf"),
     "b": ("半导体", "512480", "etf"), "approx": False,
     "logic": "AI算力爆发直接拉动上游芯片需求，共享同一产业景气周期"},
    {"type": "强正", "r": 0.82, "a": ("光模块", "515880", "etf"),
     "b": ("AI服务器PCB", "515260", "etf"), "approx": True,
     "logic": "1.6T光模块和高速PCB是AI服务器两大核心硬件，订单同步增长"},
    {"type": "强正", "r": 0.78, "a": ("半导体设备", "159516", "etf"),
     "b": ("半导体材料", None, None), "approx": True,
     "logic": "晶圆厂扩产时设备和材料同步采购，景气度同步"},
    {"type": "强正", "r": 0.91, "a": ("宁德时代", "300750", "stock"),
     "b": ("动力电池", "159755", "etf"), "approx": True,
     "logic": "宁德时代是动力电池绝对龙头，板块跟随龙头波动"},
    {"type": "强正", "r": 0.87, "a": ("贵州茅台", "600519", "stock"),
     "b": ("五粮液", "000858", "stock"), "approx": False,
     "logic": "同属高端白酒，定价、业绩增速与市场情绪同步"},
    {"type": "强正", "r": 0.83, "a": ("中际旭创", "300308", "stock"),
     "b": ("新易盛", "300502", "stock"), "approx": False,
     "logic": "全球TOP3光模块厂商，海外客户高度重叠"},
    {"type": "强正", "r": 0.81, "a": ("中科曙光", "603019", "stock"),
     "b": ("浪潮信息", "000977", "stock"), "approx": False,
     "logic": "国内AI服务器双龙头，共享算力基建招标红利"},
    {"type": "强正", "r": 0.76, "a": ("光伏组件", "515790", "etf"),
     "b": ("光伏逆变器", None, None), "approx": True,
     "logic": "电站装机增长时，组件与逆变器需求同步释放"},
    {"type": "强正", "r": 0.72, "a": ("游戏", "159869", "etf"),
     "b": ("AIGC应用", "512980", "etf"), "approx": True,
     "logic": "AI生成内容降本增效，共享同一产业催化"},
    {"type": "强正", "r": 0.93, "a": ("上证50ETF", "510050", "etf"),
     "b": ("沪深300ETF", "510300", "etf"), "approx": False,
     "logic": "宽基成分股重合度超过70%，走势高度一致"},

    {"type": "负", "r": -0.68, "a": ("科技成长", "399006", "index"),
     "b": ("银行高股息", "512800", "etf"), "approx": True,
     "logic": "风险偏好上升资金流向科技，下跌时回流银行避险"},
    {"type": "负", "r": -0.62, "a": ("创业板指", "399006", "index"),
     "b": ("中证红利", "510880", "etf"), "approx": False,
     "logic": "成长与价值风格的跷跷板，资金来回切换"},
    {"type": "负", "r": -0.57, "a": ("半导体", "512480", "etf"),
     "b": ("公用事业", "159611", "etf"), "approx": True,
     "logic": "高波动成长 vs 低波动防御，避险需求上升时反向"},
    {"type": "负", "r": -0.53, "a": ("新能源", "516160", "etf"),
     "b": ("中字头基建", "516970", "etf"), "approx": True,
     "logic": "稳增长发力时资金涌入中字头，新能源流动性被分流"},
    {"type": "负", "r": -0.51, "a": ("北向资金重仓股", None, None),
     "b": ("地方国企高股息", None, None), "approx": True,
     "logic": "外资流出时本地避险资金接盘高股息，流入时反向"},

    {"type": "对冲", "r": -0.72, "a": ("沪深300", "510300", "etf"),
     "b": ("十年国债", "511260", "etf"), "approx": True,
     "logic": "股市系统性下跌时国债期货上涨，对冲大盘回撤"},
    {"type": "对冲", "r": -0.75, "a": ("纳指100", "513100", "etf"),
     "b": ("黄金", "518880", "etf"), "approx": False,
     "logic": "加息周期纳指下跌时黄金避险上涨，对冲利率风险"},
    {"type": "对冲", "r": -0.78, "a": ("半导体", "512480", "etf"),
     "b": ("中证500看跌期权", None, None), "approx": True,
     "logic": "半导体回调时看跌期权收益覆盖持仓浮亏"},
    {"type": "对冲", "r": -0.71, "a": ("成长风格", "399006", "index"),
     "b": ("价值风格", "510880", "etf"), "approx": True,
     "logic": "风格切换行情下两者净值反向，平滑最大回撤"},
    {"type": "对冲", "r": -0.73, "a": ("中证1000ETF", "512100", "etf"),
     "b": ("上证50看跌期权", None, None), "approx": True,
     "logic": "小盘极端回调时，上证50看跌期权对冲流动性风险"},
]


def _paths(code, kind="stock", force=False) -> dict:
    """返回 {'days': {date: {slot: 累计%}}, 'today': {slot: %}}"""
    key = f"{kind}:{code}"
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and not force and now - hit[0] < _TTL:
            return hit[1]
    out = {"days": {}, "today": {}}
    try:
        try:
            from ui.tab_index_pattern import fetch_minute_data_sina
        except Exception:
            from src.ui.tab_index_pattern import fetch_minute_data_sina
        df = fetch_minute_data_sina(code, kind, 30, 2040)
        if df is not None and len(df):
            df = df.copy()
            df["date"] = df["date"].astype(str)
            df["time"] = df["time"].astype(str)
            dates = sorted(df["date"].unique())
            last_close = {}
            for d in dates:
                g = df[df["date"] == d]
                if len(g):
                    last_close[d] = float(g["close"].iloc[-1])
            for i, d in enumerate(dates):
                pc = last_close.get(dates[i - 1]) if i > 0 else None
                if not pc:
                    continue
                g = df[df["date"] == d]
                slots = {str(t): float(c)
                         for t, c in zip(g["time"], g["close"])}
                vals = {s: (slots[s] / pc - 1) * 100
                        for s in _SLOTS if s in slots}
                if not vals:
                    continue
                if i == len(dates) - 1:
                    out["today"] = vals
                elif len(vals) == len(_SLOTS):
                    out["days"][d] = vals
    except Exception:
        traceback.print_exc()
    if out["days"]:
        with _LOCK:
            _CACHE[key] = (now, out)
    return out


def _corr(a_days, b_days):
    """按双方共同的收盘半小时收益做皮尔逊相关与同向率"""
    dates = sorted(set(a_days) & set(b_days))
    xs, ys = [], []
    for d in dates:
        x = a_days[d].get("15:00")
        y = b_days[d].get("15:00")
        if x is None or y is None:
            continue
        xs.append(x)
        ys.append(y)
    if len(xs) < 20:
        return None
    xs, ys = np.array(xs), np.array(ys)
    if xs.std() < 1e-9 or ys.std() < 1e-9:
        return None
    r = float(np.corrcoef(xs, ys)[0, 1])
    same = float(np.mean(np.sign(xs) == np.sign(ys)) * 100)
    # 条件统计：对比标的跌≥1% 时，本股上涨的概率
    mask = ys <= -1.0
    n_down = int(mask.sum())
    cond_up = float((xs[mask] > 0).mean() * 100) if n_down else None
    return r, same, dates, (n_down, cond_up)


def _avg_path(days, dates):
    out = {}
    for s in _SLOTS:
        vals = [days[d].get(s) for d in dates
                if days.get(d, {}).get(s) is not None]
        if vals:
            out[s] = float(np.mean(vals))
    return out


def _classify(r):
    if r >= 0.75:
        return "超级相关"
    if r >= 0.08:
        return "正向"
    if r <= -0.75:
        return "对冲"
    if r <= -0.08:
        return "逆向"
    # |r| 很小也归入方向组，并标记为“弱”，保证候选池尽量都参与对比
    return "正向" if r >= 0 else "逆向"


def _dict_meta(cur_code, other_code):
    """返回 (字典项, 当前方, 对方) 或 None"""
    for p in RELATION_DICT:
        a, b = p["a"], p["b"]
        if a[1] == cur_code and b[1] == other_code:
            return p, "a", "b"
        if b[1] == cur_code and a[1] == other_code:
            return p, "b", "a"
    return None


def _dict_others(cur_code):
    """当前标的在字典中的对手方（自动加入对比池）"""
    out = []
    for p in RELATION_DICT:
        a, b = p["a"], p["b"]
        if a[1] == cur_code and b[1]:
            out.append((b[0], b[1], b[2] or "etf"))
        elif b[1] == cur_code and a[1]:
            out.append((a[0], a[1], a[2] or "etf"))
    return out


class CarouselTab:
    def __init__(self, parent, win, app=None):
        self.frame = parent
        self.win = win
        self.app = app
        self.code = None
        self.kind = "stock"
        self.name = ""
        self.q = queue.Queue()
        self.groups = []
        self.idx = 0
        self.cands = list(_PRESET)
        self.cur = None
        self.loading = False
        self._auto_job = None
        self.minute_cache = {}
        self._minute_loading = set()
        self.analog_dates = []
        self._build(parent)
        try:
            win.after(200, self._pump)
        except Exception:
            pass

    # ── UI ──
    def _start_analysis(self):
        """开始分析：主界面内嵌时跟随当前标的框，独立弹窗时刷新自身标的。"""
        cb = getattr(self, "refresh_cb", None)
        if callable(cb):
            cb()
        elif self.code:
            self.show_stock(self.name, self.code, self.kind, force=True)

    def _build(self, parent):
        top = tk.Frame(parent, bg="#EDE7F6")
        top.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.title_var = tk.StringVar(value="🎠 走马灯 · 请选择标的")
        tk.Label(top, textvariable=self.title_var, font=("", 13, "bold"),
                 bg="#EDE7F6", fg="#4527A0").pack(side=tk.LEFT, padx=8)
        tk.Button(top, text="▶ 开始分析", bg="#FFFFFF", fg="black",
                  command=self._start_analysis
                  ).pack(side=tk.RIGHT, padx=4)
        self.cat_vars = {}
        for cat in ("超级相关", "正向", "逆向", "对冲"):
            v = tk.BooleanVar(value=True)
            self.cat_vars[cat] = v
            tk.Checkbutton(top, text=cat, variable=v, bg="#EDE7F6",
                           activebackground="#EDE7F6",
                           fg=_CAT_COLOR[cat], font=("", 9, "bold"),
                           command=self._rebuild_view
                           ).pack(side=tk.RIGHT, padx=3)
        self.status_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.status_var, font=("", 9),
                 bg="#EDE7F6", fg="#6A1B9A").pack(side=tk.RIGHT, padx=8)

        ctrl = tk.Frame(parent, bg="#F3E5F5")
        ctrl.pack(fill=tk.X, padx=6, pady=(0, 4))
        tk.Button(ctrl, text="◀", bg="#FFFFFF", fg="black",
                  command=lambda: self._show(self.idx - 1)
                  ).pack(side=tk.LEFT, padx=4)
        self.page_var = tk.StringVar(value="0 / 0")
        tk.Label(ctrl, textvariable=self.page_var, font=("", 11, "bold"),
                 bg="#F3E5F5", fg="#4A148C", width=10).pack(side=tk.LEFT)
        tk.Button(ctrl, text="▶", bg="#FFFFFF", fg="black",
                  command=lambda: self._show(self.idx + 1)
                  ).pack(side=tk.LEFT, padx=2)
        self.pause_var = tk.BooleanVar(value=False)
        tk.Checkbutton(ctrl, text="暂停轮播", variable=self.pause_var,
                       bg="#F3E5F5", activebackground="#F3E5F5",
                       command=self._schedule_auto).pack(side=tk.LEFT, padx=8)
        tk.Label(ctrl, text="间隔(秒):", bg="#F3E5F5",
                 font=("", 9)).pack(side=tk.LEFT)
        self.interval_var = tk.StringVar(value="5")
        ttk.Combobox(ctrl, textvariable=self.interval_var, values=["3", "5", "8"],
                     width=4, state="readonly").pack(side=tk.LEFT, padx=2)
        self.chart_var = tk.BooleanVar(value=False)
        self.dict_on = tk.BooleanVar(value=True)
        tk.Checkbutton(ctrl, text="📚 字典联动", variable=self.dict_on,
                       bg="#F3E5F5", activebackground="#F3E5F5",
                       font=("", 9, "bold"),
                       command=self._toggle_dict).pack(side=tk.LEFT, padx=4)
        tk.Checkbutton(ctrl, text="📈 分时图", variable=self.chart_var,
                       bg="#F3E5F5", activebackground="#F3E5F5",
                       font=("", 9, "bold"),
                       command=self._toggle_chart).pack(side=tk.LEFT, padx=6)
        tk.Label(ctrl, text="  手动添加(代码):", bg="#F3E5F5",
                 font=("", 9)).pack(side=tk.LEFT, padx=(6, 2))
        self.add_var = tk.StringVar()
        tk.Entry(ctrl, textvariable=self.add_var, width=9,
                 font=("", 10)).pack(side=tk.LEFT)
        tk.Button(ctrl, text="＋添加", bg="#FFFFFF", fg="black",
                  command=self._add_manual).pack(side=tk.LEFT, padx=3)
        tk.Button(ctrl, text="❓说明", bg="#FFFFFF", fg="black",
                  command=self._show_help).pack(side=tk.RIGHT, padx=4)
        tk.Button(ctrl, text="📚 相关字典", bg="#FFFFFF", fg="black",
                  command=self._show_dict).pack(side=tk.RIGHT, padx=4)

        body = tk.Frame(parent, bg="#F8FAFC")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=0)

        # 下方：对比标的分时图（勾选后显示）
        self.min_host = tk.Frame(body, bg="#0f1620", height=220)
        self.fig2 = self.canvas2 = None
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.fig2 = Figure(figsize=(11, 2.2), dpi=100,
                               facecolor="#0f1620")
            self.canvas2 = FigureCanvasTkAgg(self.fig2, self.min_host)
            self.canvas2.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        except Exception:
            traceback.print_exc()

        chart_host = tk.Frame(body, bg="#0f1620")
        chart_host.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.fig = Figure(figsize=(6.6, 4.6), dpi=100, facecolor="#0f1620")
            self.canvas = FigureCanvasTkAgg(self.fig, chart_host)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        except Exception:
            traceback.print_exc()
            self.fig = self.canvas = None

        right = tk.Frame(body, bg="#FFFFFF", bd=1, relief="solid")
        right.grid(row=0, column=1, sticky="nsew")
        self.card_var = tk.StringVar(value="等待分析")
        tk.Label(right, textvariable=self.card_var, font=("", 13, "bold"),
                 bg="#FFFFFF", fg="#4527A0", anchor="w",
                 justify=tk.LEFT).pack(fill=tk.X, padx=8, pady=(8, 4))
        self.meta_var = tk.StringVar(value="")
        tk.Label(right, textvariable=self.meta_var, font=("", 10),
                 bg="#FFFFFF", fg="#546E7A", anchor="w",
                 justify=tk.LEFT).pack(fill=tk.X, padx=8)
        cols = ("item",) + tuple(_SLOTS)
        self.tbl = ttk.Treeview(right, columns=cols, show="headings",
                                height=3)
        for c, txt, w in (("item", "", 92),):
            self.tbl.heading(c, text=txt)
            self.tbl.column(c, width=w, anchor="w")
        for s in _SLOTS:
            self.tbl.heading(s, text=s[-5:])
            self.tbl.column(s, width=58, anchor="center")
        self.tbl.pack(fill=tk.X, padx=6, pady=4)
        try:
            ttk.Style().configure("Carousel.Treeview", font=("", 9),
                                  rowheight=26)
            self.tbl.configure(style="Carousel.Treeview")
        except Exception:
            pass
        self.tbl.tag_configure("a", foreground="#0D47A1")
        self.tbl.tag_configure("b", foreground="#C62828")
        self.tbl.tag_configure("m", foreground="#6D4C41")
        self.tbl.tag_configure("d", foreground="#6A1B9A")

        self.note_var = tk.StringVar(value="")
        tk.Label(right, textvariable=self.note_var, font=("", 11, "bold"),
                 bg="#FFF8E1", fg="#E65100", anchor="w", justify=tk.LEFT,
                 wraplength=440).pack(fill=tk.X, padx=6, pady=6)

        dots = tk.Frame(parent, bg="#F8FAFC")
        dots.pack(fill=tk.X, padx=6, pady=(0, 4))
        self.dots_host = dots

    # ── 对外 ──
    def set_status(self, s):
        self.status_var.set(s)

    def set_analog_dates(self, dates):
        """接收分时 Tab 选择的类比日，联动到所有比对组（不重新联网）"""
        norm = []
        for d in (dates or []):
            s = str(d).replace("/", "-")[:10]
            if s and s not in norm:
                norm.append(s)
        norm.sort(reverse=True)
        norm = norm[:5]
        if norm == self.analog_dates:
            return
        self.analog_dates = norm
        if self.groups:
            self._rebuild_view()

    def _sel_paths(self, g):
        out = []
        for d in self.analog_dates:
            vals = (g.get("days") or {}).get(d)
            if vals:
                out.append((d, vals))
        return out

    def _sel_avg(self, sel):
        out = {}
        for s in _SLOTS:
            vals = [v[s] for _d, v in sel if s in v]
            if vals:
                out[s] = float(np.mean(vals))
        return out

    def show_stock(self, name, code, kind="stock", force=False):
        if not code:
            return
        kind = {"自动": "stock", "个股": "stock", "指数": "index",
                "ETF": "etf"}.get(kind, kind or "stock")
        if not force and code == self.code and self.groups:
            return
        self.code, self.kind = code, kind
        self.name = name or code
        self.title_var.set(f"🎠 走马灯 · {self.name}（{code}）")
        self.loading = True
        self.groups = []
        self.idx = 0
        self.page_var.set("0 / 0")
        self.status_var.set("⏳ 拉取多标的半小时数据…")
        if self.chart_var.get() and self.fig2:
            self.fig2.clear()
            _ax = self.fig2.add_subplot(111)
            _ax.set_facecolor("#0f1620")
            _ax.axis("off")
            _ax.text(.5, .5, "正在重新分析，分时图稍后更新…",
                     transform=_ax.transAxes, ha="center", va="center",
                     color="#90A4AE", fontsize=10)
            self.canvas2.draw()
        cands = [c for c in self.cands if c[1] != code]
        if self.dict_on.get():
            for nm, cd, kd in _dict_others(code):
                if cd and cd != code and not any(c[1] == cd for c in cands):
                    cands.append((nm, cd, kd))

        def worker():
            try:
                from concurrent.futures import (ThreadPoolExecutor,
                                                as_completed)
                cur = _paths(code, kind, force=force)
                groups = []
                total = max(1, len(cands))
                done_n = 0

                def _one(item):
                    nm, cd, kd = item
                    paths = _paths(cd, kd, force=force)
                    got = _corr(cur["days"], paths["days"])
                    if not got:
                        return None
                    r, same, dates, cond = got
                    meta = _dict_meta(code, cd)
                    dinfo = {}
                    if meta:
                        item_d = meta[0]
                        cat = {"强正": "超级相关", "负": "逆向",
                               "对冲": "对冲"}[item_d["type"]]
                        dinfo = {"dict_r": item_d["r"],
                                 "dict_type": item_d["type"],
                                 "dict_logic": item_d["logic"],
                                 "dict_approx": item_d["approx"]}
                    else:
                        cat = _classify(r)
                        if not cat:
                            return None
                    return {
                        "name": nm, "code": cd, "kind": kd,
                        "r": r, "same": same, "cat": cat,
                        "weak": abs(r) < 0.20,
                        "cond": cond,
                        "today": paths["today"],
                        "days": paths["days"],
                        "avg": _avg_path(paths["days"], dates),
                        **dinfo,
                    }

                with ThreadPoolExecutor(max_workers=6) as ex:
                    futs = {ex.submit(_one, c): c for c in cands}
                    for f in as_completed(futs):
                        done_n += 1
                        nm = futs[f][0]
                        self.q.put(lambda n=done_n, nm=nm: self.set_status(
                            f"⏳ 分析 {n}/{total}：{nm}"))
                        try:
                            g = f.result()
                        except Exception:
                            traceback.print_exc()
                            g = None
                        if g:
                            groups.append(g)
                order = {"超级相关": 0, "正向": 1, "逆向": 2, "对冲": 3}
                # 字典命中优先，其次按相关强度；最多展示 MAX_GROUPS 组
                groups.sort(key=lambda g: (
                    0 if g.get("dict_r") is not None else 1, -abs(g["r"])))
                picked = groups[:MAX_GROUPS]
                picked.sort(key=lambda g: (order[g["cat"]], -abs(g["r"])))
                self.q.put(lambda: self._apply(code, cur, picked))
            except Exception:
                traceback.print_exc()
                self.q.put(lambda: self.set_status("❌ 分析失败，请重试"))
        threading.Thread(target=worker, daemon=True).start()

    def _pump(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                fn = self.q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            self.win.after(200, self._pump)
        except Exception:
            pass

    def _apply(self, code, cur, groups):
        if code != self.code:
            return
        self.loading = False
        self.cur = cur
        self.groups = groups
        self.status_var.set(
            f"✅ 共 {len(groups)} 组（超级{sum(1 for g in groups if g['cat'] == '超级相关')}"
            f" / 正{sum(1 for g in groups if g['cat'] == '正向')}"
            f" / 逆{sum(1 for g in groups if g['cat'] == '逆向')}"
            f" / 对冲{sum(1 for g in groups if g['cat'] == '对冲')}）")
        self._rebuild_view()

    def _filtered(self):
        return [g for g in self.groups if self.cat_vars[g["cat"]].get()]

    def _rebuild_view(self):
        self._build_dots()
        if not self._filtered():
            self.card_var.set("暂无符合条件的比对组")
            self.meta_var.set("可调整上方类别，或手动添加对比代码")
            self.page_var.set("0 / 0")
            if self.fig:
                self.fig.clear()
                self.canvas.draw()
            return
        self.idx = max(0, min(self.idx, len(self._filtered()) - 1))
        self._show(self.idx)
        self._schedule_auto()

    def _build_dots(self):
        for w in self.dots_host.winfo_children():
            w.destroy()
        for i, g in enumerate(self._filtered()[:12]):
            b = tk.Button(self.dots_host,
                          text=f"{i + 1}.{g['name'][:5]}", font=("", 8),
                          bg="#FFFFFF", fg=_CAT_COLOR[g["cat"]],
                          command=lambda i=i: self._show(i))
            b.pack(side=tk.LEFT, padx=1)

    def _todays(self, vals):
        return [vals.get(s) for s in _SLOTS]

    def _show(self, i):
        groups = self._filtered()
        if not groups:
            return
        self.idx = i % len(groups)
        g = groups[self.idx]
        self.page_var.set(f"{self.idx + 1} / {len(groups)}")
        self.card_var.set(
            f"{g['name']}（{g['code']}） · {g['cat']}"
            f"{'（弱）' if g.get('weak') else ''}"
            f"{'  📚' if g.get('dict_r') is not None else ''}")
        self.meta_var.set(
            f"相关系数 r = {g['r']:+.2f}   日收益同向率 {g['same']:.0f}%   "
            f"样本 {len(self.cur['days'])} 日")
        nd, cu = g.get("cond") or (0, None)
        if nd >= 5 and cu is not None:
            self.meta_var.set(self.meta_var.get() +
                              f"\n当{g['name']}跌≥1%的{nd}天里，"
                              f"本股上涨概率 {cu:.0f}%")
        if g.get("dict_r") is not None:
            self.meta_var.set(
                self.meta_var.get() +
                f"\n📚 字典：{g['dict_type']} 预期 r={g['dict_r']:+.2f}"
                f"（实测 {g['r']:+.2f}）"
                f"{' · 近似映射' if g.get('dict_approx') else ''}")
        cur_today = self.cur["today"] or {}
        a = self._todays(cur_today)
        b = self._todays(g["today"])
        sel = self._sel_paths(g)
        if sel:
            avg = self._sel_avg(sel)
            m = [avg.get(s) for s in _SLOTS]
            self.meta_var.set(self.meta_var.get() +
                              f"\n已联动分时类比日 {len(sel)} 个："
                              + "、".join(d[5:] for d, _v in sel))
        else:
            m = [g["avg"].get(s) for s in _SLOTS]
        self.tbl.configure(height=3 + len(sel))
        for row in self.tbl.get_children():
            self.tbl.delete(row)
        self.tbl.insert("", "end", values=("本股今日",) + tuple(
            "—" if v is None else f"{v:+.2f}" for v in a), tags=("a",))
        self.tbl.insert("", "end", values=("对比今日",) + tuple(
            "—" if v is None else f"{v:+.2f}" for v in b), tags=("b",))
        self.tbl.insert("", "end", values=(
            "选中日均" if sel else "对比日均",) + tuple(
            "—" if v is None else f"{v:+.2f}" for v in m), tags=("m",))
        for d, vals in sel:
            self.tbl.insert("", "end", values=(f"对比{d[5:]}",) + tuple(
                "—" if vals.get(s) is None else f"{vals[s]:+.2f}"
                for s in _SLOTS), tags=("d",))
        self._draw(g, a, b, m, sel)
        self._note(g, a, b, m, sel)
        if self.chart_var.get():
            self._draw_minute(g)

    def _draw(self, g, a, b, m, sel=None):
        if not self.fig:
            return
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        ax.set_facecolor("#0f1620")
        x = list(range(len(_SLOTS)))
        ax.plot(x, a, color="#e6edf3", lw=2.2, label=f"{self.name} 今日")
        ax.plot(x, b, color=_CAT_COLOR[g["cat"]], lw=1.8,
                label=f"{g['name']} 今日")
        for d, vals in (sel or []):
            yy = [vals.get(s) for s in _SLOTS]
            ax.plot(x, yy, lw=.9, alpha=.55, color="#B39DDB",
                    label=f"对比{d[5:]}")
        ax.plot(x, m, color="#FFD54F", lw=1.4, ls="--",
                label="选中日均" if sel else "对比日均值")
        ax.axhline(0, color="#546E7A", lw=.7)
        ax.set_xticks(x)
        ax.set_xticklabels(_SLOTS, fontsize=7, color="#90A4AE")
        ax.tick_params(colors="#90A4AE", labelsize=8)
        ax.set_ylabel("半小时累计%", color="#90A4AE", fontsize=9)
        ax.set_title(
            f"{self.name} vs {g['name']} · 当日半小时"
            f"{f'（联动{len(sel)}个类比日）' if sel else ''}",
            color="#CFD8DC", fontsize=11)
        ax.grid(True, color="#263238", lw=.5, alpha=.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#37474F")
        leg = ax.legend(loc="best", fontsize=7, ncol=2,
                        facecolor="#16202a", edgecolor="#37474F")
        for t in leg.get_texts():
            t.set_color("#e6edf3")
        self.canvas.draw()

    def _note(self, g, a, b, m, sel=None):
        va = next((v for v in reversed(a) if v is not None), None)
        vb = next((v for v in reversed(b) if v is not None), None)
        if va is None or vb is None:
            self.note_var.set("当日半小时数据不完整，参考历史均值。")
            return
        sync = "同向" if (va >= 0) == (vb >= 0) else "背离"
        if g["cat"] == "超级相关":
            tip = "历史高度联动，可用于找补涨/补跌；本股异动时优先看它确认。"
        elif g["cat"] == "正向":
            tip = "同板块/同风格联动，适合验证当日强弱是否扩散。"
        elif g["cat"] == "逆向":
            tip = "常与本股反向，本股弱时可观察它是否逆势走强（防御/避险）。"
        else:
            tip = "对冲关系明显，可用作仓位对冲或风险预警参照。"
        avg_close = m[-1]
        if avg_close is None:
            avg_close = next((v for v in reversed(m)
                              if v is not None), 0.0)
        tip_line = tip
        if g.get("dict_logic"):
            tip_line += f"\n📚 字典逻辑：{g['dict_logic']}"
        self.note_var.set(
            f"今日截至最新：本股 {va:+.2f}% vs {g['name']} {vb:+.2f}% → {sync}\n"
            f"{(f'联动分时类比日：{len(sel)} 个（' + '、'.join(d[5:] for d, _v in sel) + '）') if sel else ''}"
            f"对比日平均收盘 {avg_close:+.2f}%。"
            f"{'（相关性偏弱，仅供参考）' if g.get('weak') else ''}\n{tip_line}")

    def _toggle_dict(self):
        if self.code:
            self.show_stock(self.name, self.code, self.kind, force=True)

    def _toggle_chart(self):
        if self.chart_var.get():
            self.min_host.grid(row=1, column=0, columnspan=2,
                               sticky="ew", pady=(6, 0))
            self._prefetch_minutes()
            if self._filtered():
                self._draw_minute(self._filtered()[self.idx])
        else:
            self.min_host.grid_remove()

    def _prefetch_minutes(self):
        if not self.chart_var.get():
            return
        for g in self._filtered()[:12]:
            self._ensure_minute(g["code"], g["kind"])

    def _ensure_minute(self, code, kind):
        key = f"{kind}:{code}"
        if key in self.minute_cache or key in self._minute_loading:
            return
        self._minute_loading.add(key)

        def worker():
            try:
                try:
                    from ui.intraday_tab import fetch_minute
                except Exception:
                    from src.ui.intraday_tab import fetch_minute
                d = fetch_minute(code, kind)
                pct = []
                if d and d.get("prev"):
                    pct = [(p / d["prev"] - 1) * 100
                           for p in d.get("prices") or []]
                res = {"pct": pct, "date": (d or {}).get("date", "")}
            except Exception:
                traceback.print_exc()
                res = None
            self.q.put(lambda: self._got_minute(key, res))
        threading.Thread(target=worker, daemon=True).start()

    def _got_minute(self, key, res):
        self._minute_loading.discard(key)
        self.minute_cache[key] = res
        if not self.chart_var.get():
            return
        gs = self._filtered()
        if not gs:
            return
        g = gs[self.idx]
        if key in (f"{g['kind']}:{g['code']}",
                   f"{self.kind}:{self.code}"):
            self._draw_minute(g)

    def _draw_minute(self, g):
        if not self.fig2:
            return
        self.fig2.clear()
        ax = self.fig2.add_subplot(111)
        ax.set_facecolor("#0f1620")
        n = 242
        color = _CAT_COLOR[g["cat"]]
        comp = self.minute_cache.get(f"{g['kind']}:{g['code']}")
        self._ensure_minute(g["code"], g["kind"])
        if comp and comp.get("pct"):
            xs = [i * (n - 1) / max(1, len(comp["pct"]) - 1)
                  for i in range(len(comp["pct"]))]
            ax.plot(xs, comp["pct"], color=color, lw=1.8,
                    label=f"{g['name']} 今日")
        else:
            ax.text(.5, .5, f"正在加载 {g['name']} 分时…",
                    transform=ax.transAxes, ha="center", va="center",
                    color="#90A4AE", fontsize=10)
        pos = [30, 60, 90, 120, 150, 180, 210, 241]
        sel = self._sel_paths(g)
        title_dates = ""
        if sel:
            for d, vals in sel:
                bx = [p for p, s in zip(pos, _SLOTS) if s in vals]
                by = [vals[s] for s in _SLOTS if s in vals]
                if bx:
                    ax.plot(bx, by, color="#90CAF9", lw=.9, alpha=.65,
                            label=d[5:])
            avg = self._sel_avg(sel)
            title_dates = "、".join(d[5:] for d, _v in sel)
            avg_label = "类比日均"
        else:
            today = g.get("today") or {}
            best, best_s = None, 1e18
            for d, vals in (g.get("days") or {}).items():
                common = [s for s in _SLOTS
                          if s in vals and s in today]
                if len(common) < 4:
                    continue
                sc = sum((vals[s] - today[s]) ** 2 for s in common)
                if sc < best_s:
                    best_s, best = sc, (d, vals)
            if best:
                d, vals = best
                bx = [p for p, s in zip(pos, _SLOTS) if s in vals]
                by = [vals[s] for s in _SLOTS if s in vals]
                if bx:
                    ax.plot(bx, by, color="#90CAF9", lw=1.1, alpha=.9,
                            label=f"对比日 {d[5:]}")
                title_dates = d[5:]
            avg = g.get("avg") or {}
            avg_label = "平均日"
        axs = [p for p, s in zip(pos, _SLOTS) if avg.get(s) is not None]
        ays = [avg[s] for s in _SLOTS if avg.get(s) is not None]
        if axs:
            ax.plot(axs, ays, color="#FFD54F", lw=1.3, ls="--",
                    label=avg_label)
        ax.axhline(0, color="#546E7A", lw=.7)
        ax.set_xticks([0, 60, 120, 150, 210, 241])
        ax.set_xticklabels(["09:30", "10:30", "11:30/13:00",
                            "13:30", "14:30", "15:00"],
                           fontsize=7, color="#90A4AE")
        ax.tick_params(colors="#90A4AE", labelsize=7)
        ax.set_ylabel("分时涨跌%", color="#90A4AE", fontsize=8)
        ax.set_title(
            f"{g['name']} 当日分时 · 对比日"
            f"({title_dates or '—'}) · {'类比日均' if sel else '平均日'}",
            color="#CFD8DC", fontsize=10)
        ax.grid(True, color="#263238", lw=.4, alpha=.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#37474F")
        leg = ax.legend(loc="upper left", fontsize=7, ncol=3,
                        facecolor="#16202a", edgecolor="#37474F")
        for t in leg.get_texts():
            t.set_color("#e6edf3")
        self.canvas2.draw()

    def _schedule_auto(self):
        try:
            if self._auto_job:
                self.win.after_cancel(self._auto_job)
        except Exception:
            pass
        self._auto_job = None
        if self.pause_var.get() or not self._filtered():
            return
        try:
            sec = max(2, int(self.interval_var.get() or 5))
        except Exception:
            sec = 5
        try:
            self._auto_job = self.win.after(sec * 1000, self._auto_next)
        except Exception:
            pass

    def _auto_next(self):
        self._auto_job = None
        if not self.pause_var.get() and self._filtered():
            self._show(self.idx + 1)
        self._schedule_auto()

    def _add_manual(self):
        raw = (self.add_var.get() or "").strip()
        m = re.search(r"(\d{6})", raw)
        if not m:
            self.status_var.set("请输入 6 位代码")
            return
        code = m.group(1)
        name = raw.replace(code, "").strip(" ·-—()（）") or code
        if code.startswith(("51", "56", "58")):
            kind = "etf"
        else:
            kind = "stock"
        if any(c[1] == code for c in self.cands):
            self.status_var.set(f"{code} 已在比对列表")
            return
        self.cands.append((name, code, kind))
        self.add_var.set("")
        self.status_var.set(f"已加入 {name}({code})，重新分析…")
        self.show_stock(self.name, self.code, self.kind, force=False)

    def _show_help(self):
        txt = (
            "🎠 走马灯说明\n\n"
            "用当前标的的当日半小时走势，与多组指数/板块ETF/个股做对比，"
            "并按历史相关性自动分组：\n\n"
            "· 超级相关（r≥0.75）：历史高度同步，如特斯拉链的索菱/大众交通/浙江世宝；"
            "可用来找补涨、补跌和确认信号。\n"
            "· 正向（0.20≤r<0.75）：同板块/同风格联动，如科技下跌时半导体、AI、低空一起跌。\n"
            "· 逆向（-0.75<r≤-0.20）：常与本股反向，如科技弱时的金健米业、长江电力、"
            "消费红利、银行等防御方向。\n"
            "· 对冲（r≤-0.75）：强负相关，一涨一跌，适合对冲与风险预警。\n\n"
            "每组展示：\n"
            "1) 本股当日半小时累计涨跌；\n"
            "2) 对比标的当日半小时；\n"
            "3) 对比日半小时平均值（历史同期路径）；\n"
            "4) 相关系数、日收益同向率、今日同向/背离判断。\n\n"
            "数据来源：新浪 30 分钟历史行情（约 250 日），10 分钟缓存；"
            "内置约 60 个指数/ETF/个股（宽基、行业、跨境、避险 + 常见龙头），"
            "每次按相关强度取前 50 组展示；|r|<0.08 的弱相关也会归入正向/逆向并标注（弱）。\n"
            "可在上方手动添加代码补充自己的对比池。\n"
            "勾选「📈 分时图」后，每组下方会显示该对比标的的当日 1 分钟分时，"
            "并叠加历史最相似「对比日」和「平均日」的半小时路径。\n"
            "相关性为历史统计，不代表未来必然联动。"
        )
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(self.win, "🎠 走马灯说明", txt,
                        initial_size=16, width=960, height=720)

    def _show_dict(self):
        lines = []
        for sec, title in (("强正", "✅ 强正相关组（皮尔逊 r > 0.7）"),
                           ("负", "⚠️ 负相关组（皮尔逊 r < -0.5）"),
                           ("对冲", "🛡️ 对冲组合组（皮尔逊 r < -0.7）")):
            lines.append(title)
            for p in RELATION_DICT:
                if p["type"] != sec:
                    continue
                a, b = p["a"], p["b"]
                fa = f"{a[0]}({a[1]})" if a[1] else f"{a[0]}(无代码)"
                fb = f"{b[0]}({b[1]})" if b[1] else f"{b[0]}(无代码)"
                lines.append(f"· {fa} ↔ {fb}   预期 r={p['r']:+.2f}"
                             f"{'  [近似映射]' if p['approx'] else ''}")
                lines.append(f"    驱动逻辑：{p['logic']}")
            lines.append("")
        lines.append("使用说明：")
        lines.append("1) 勾选「📚 字典联动」后，当前标的若命中字典任一侧，"
                     "会自动把对手方加入对比池（无需手动添加）。")
        lines.append("2) 命中字典的组会按字典类型归类（强正→超级相关 / 负→逆向 / 对冲→对冲），"
                     "并在卡片中同时显示「预期 r」与「实测 r」。")
        lines.append("3) 「[近似映射]」表示用相近 ETF/指数代理原板块；"
                     "标注「无代码」的概念项仅展示逻辑，可在手动添加框补充代码。")
        lines.append("4) 预期 r 为用户给定值，实测 r 由近 250 日 15:00 收盘收益滚动计算，"
                     "两者差异可用于校验映射是否仍然有效。")
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(self.win, "📚 相关性字典", "\n".join(lines),
                        initial_size=16, width=1000, height=760)


def open_carousel_popup(parent, name, code, kind="stock", analog_dates=None):
    """独立弹窗版走马灯：供一目均衡/Martin/ETF联动/ENE/游资心法等弹窗一键打开。

    parent: 父窗口（Toplevel 或 Frame 均可）
    name/code/kind: 当前标的（kind: stock / etf / index）
    analog_dates: 可选的类比日列表（如分时 Tab 已选中的日期）
    """
    if not code:
        return None
    try:
        top = parent.winfo_toplevel()
    except Exception:
        top = parent
    win = tk.Toplevel(top)
    win.title(f"🎠 走马灯 · {name or code}（{code}）")
    win.geometry("1500x900")
    win.minsize(1100, 700)
    win.configure(bg="#F8FAFC")
    try:
        win.transient(top)
    except Exception:
        pass
    tab = CarouselTab(win, win)
    win._carousel_tab = tab  # 防止被回收
    if analog_dates:
        tab.set_analog_dates(analog_dates)
    tab.show_stock(name or code, code, kind or "stock", force=False)
    return win