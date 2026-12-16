"""🧭 主线题材 · 八大主线工作台

每个题材一个 Tab：
  左：精选龙头个股基本面表（腾讯行情：现价/涨跌/PE/PB/市值/换手；
      同花顺年度财务：ROE/营收同比/净利同比/毛利率/负债率）
      下方：📰 热点新闻 + 📄 产业分析文章（本地文章库 + 多源新闻）
  右：所选个股日K + ENE 轨道 + 附图指标（KDJ/MACD/RSI）
      + 指数/ETF 6060 乖离/广度下拉附图

数据源均带缓存；Tab 首次点击才加载，不后台预计算。
"""

from __future__ import annotations

import os
import queue
import re
import sqlite3
import threading
import time
import traceback

import tkinter as tk
from tkinter import ttk

# ── 主题色 ──
_BG = "#0d1117"
_PANEL = "#141a21"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_BLUE = "#42a5f5"
_RED = "#ef5350"
_GREEN = "#26a69a"

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
_ARTICLE_DB = os.path.join(_ROOT, "data", "stock_analysis.db")

# ═══════════════════════════════════════════════════════════════
# 八大主线（精选龙头 10-13 只）
# ═══════════════════════════════════════════════════════════════
THEMES = [
    {
        "name": "华为产业链", "icon": "📱",
        "keywords": ["华为", "鸿蒙", "昇腾", "欧拉", "海思"],
        "desc": "华为手机 / 鸿蒙生态 / 昇腾算力 / 华为汽车链",
        "stocks": [
            ("601127", "赛力斯"), ("002475", "立讯精密"), ("002138", "顺络电子"),
            ("002261", "拓维信息"), ("300496", "中科创达"), ("301236", "软通动力"),
            ("000158", "常山北明"), ("300339", "润和软件"), ("000988", "华工科技"),
            ("300735", "光弘科技"), ("002906", "华阳集团"), ("300136", "信维通信"),
        ],
    },
    {
        "name": "半导体芯片", "icon": "💾",
        "keywords": ["半导体", "芯片", "光刻", "存储芯片", "先进封装"],
        "desc": "晶圆制造 / 设备材料 / 存储 / 先进封装 / 国产替代",
        "stocks": [
            ("688981", "中芯国际"), ("603986", "兆易创新"), ("002371", "北方华创"),
            ("688012", "中微公司"), ("300661", "圣邦股份"), ("603501", "豪威集团"),
            ("688041", "海光信息"), ("688256", "寒武纪"), ("002049", "紫光国微"),
            ("600584", "长电科技"), ("300782", "卓胜微"), ("688008", "澜起科技"),
        ],
    },
    {
        "name": "商业航天", "icon": "🚀",
        "keywords": ["商业航天", "卫星互联网", "火箭", "北斗", "低轨卫星"],
        "desc": "火箭发射 / 卫星制造 / 卫星互联网 / 北斗导航",
        "stocks": [
            ("600879", "航天电子"), ("600118", "中国卫星"), ("002025", "航天电器"),
            ("688568", "中科星图"), ("300762", "上海瀚讯"), ("300627", "华测导航"),
            ("002151", "北斗星通"), ("600435", "北方导航"), ("300455", "航天智装"),
            ("601698", "中国卫通"), ("300101", "振芯科技"),
        ],
    },
    {
        "name": "AI算力", "icon": "🖥️",
        "keywords": ["算力", "光模块", "AI服务器", "数据中心", "液冷"],
        "desc": "光模块 / AI服务器 / 国产GPU / 数据中心 / 液冷",
        "stocks": [
            ("300308", "中际旭创"), ("300502", "新易盛"), ("002281", "光迅科技"),
            ("603019", "中科曙光"), ("000977", "浪潮信息"), ("688041", "海光信息"),
            ("300474", "景嘉微"), ("002230", "科大讯飞"), ("300394", "天孚通信"),
            ("002396", "星网锐捷"), ("601138", "工业富联"), ("000938", "紫光股份"),
        ],
    },
    {
        "name": "机器人", "icon": "🤖",
        "keywords": ["人形机器人", "机器人", "减速器", "灵巧手", "伺服"],
        "desc": "人形机器人 / 减速器 / 伺服电机 / 灵巧手 / 本体",
        "stocks": [
            ("300124", "汇川技术"), ("002472", "双环传动"), ("002527", "新时达"),
            ("688017", "绿的谐波"), ("002050", "三花智控"), ("601689", "拓普集团"),
            ("002747", "埃斯顿"), ("300024", "机器人"), ("603728", "鸣志电器"),
            ("688160", "步科股份"), ("300607", "拓斯达"),
        ],
    },
    {
        "name": "低空经济", "icon": "🛩️",
        "keywords": ["低空经济", "eVTOL", "无人机", "飞行汽车", "通航"],
        "desc": "eVTOL / 无人机 / 飞行汽车 / 通航 / 空管",
        "stocks": [
            ("002085", "万丰奥威"), ("300627", "华测导航"), ("600316", "洪都航空"),
            ("002389", "航天彩虹"), ("300762", "上海瀚讯"), ("600372", "中航机载"),
            ("002023", "海特高新"), ("300719", "安达维尔"), ("603085", "天成自控"),
            ("002097", "山河智能"), ("600038", "中直股份"),
        ],
    },
    {
        "name": "固态电池", "icon": "🔋",
        "keywords": ["固态电池", "半固态", "硫化物", "电解质", "锂电"],
        "desc": "半固态 / 硫化物电解质 / 正负极材料 / 设备",
        "stocks": [
            ("300750", "宁德时代"), ("002460", "赣锋锂业"), ("300014", "亿纬锂能"),
            ("002812", "恩捷股份"), ("300073", "当升科技"), ("688005", "容百科技"),
            ("002497", "雅化集团"), ("300487", "蓝晓科技"), ("002709", "天赐材料"),
            ("600884", "杉杉股份"),
        ],
    },
    {
        "name": "创新药", "icon": "💊",
        "keywords": ["创新药", "ADC", "GLP-1", "BD授权", "临床"],
        "desc": "创新药 / ADC / GLP-1 / 出海BD / CXO",
        "stocks": [
            ("600276", "恒瑞医药"), ("688235", "百济神州"), ("002422", "科伦药业"),
            ("688180", "君实生物"), ("600196", "复星医药"), ("300122", "智飞生物"),
            ("002821", "凯莱英"), ("603259", "药明康德"), ("688266", "泽璟制药"),
            ("300347", "泰格医药"), ("688331", "荣昌生物"),
        ],
    },
]

# ═══════════════════════════════════════════════════════════════
# 缓存
# ═══════════════════════════════════════════════════════════════
_LOCK = threading.Lock()
_KLINE_LOCK = threading.Lock()   # akshare K线底层含 V8，必须串行调用
_QUOTE_CACHE: dict[str, tuple] = {}
_FIN_CACHE: dict[str, tuple] = {}
_POOL_CACHE: dict[str, tuple] = {}
_QUOTE_TTL = 300
_FIN_TTL = 6 * 3600
_POOL_TTL = 900


def _num(v):
    """'36.02%' / '862.28亿' / '--' → float 或 None"""
    if v is None:
        return None
    s = str(v).replace("%", "").replace(",", "").strip()
    if s in ("", "--", "-", "None", "nan", "NaN"):
        return None
    mult = 1.0
    if s.endswith("万亿"):
        mult, s = 1e4, s[:-2]
    elif s.endswith("亿"):
        mult, s = 1.0, s[:-1]
    elif s.endswith("万"):
        mult, s = 1e-4, s[:-1]
    try:
        return float(s) * mult
    except Exception:
        return None


def _fmt(v, digits=2, suffix=""):
    if v is None:
        return "—"
    try:
        return f"{float(v):,.{digits}f}{suffix}"
    except Exception:
        return "—"


# ═══════════════════════════════════════════════════════════════
# 腾讯行情（批量，含 PE/PB/市值/换手）
# ═══════════════════════════════════════════════════════════════
def _tq_symbol(code: str) -> str:
    if code.startswith("6"):
        return "sh" + code
    if code.startswith(("4", "8")):
        return "bj" + code
    return "sz" + code


def fetch_quotes(codes, force=False) -> dict:
    import requests
    now = time.time()
    out, todo = {}, []
    with _LOCK:
        for c in codes:
            hit = _QUOTE_CACHE.get(c)
            if hit and not force and now - hit[0] < _QUOTE_TTL:
                out[c] = hit[1]
            else:
                todo.append(c)
    for i in range(0, len(todo), 60):
        batch = todo[i:i + 60]
        try:
            r = requests.get(
                "https://qt.gtimg.cn/q=" + ",".join(_tq_symbol(c) for c in batch),
                timeout=10, headers={"Referer": "https://gu.qq.com/"})
            r.encoding = "gbk"
            for line in r.text.split(";"):
                if "~" not in line:
                    continue
                f = line.split("~")
                if len(f) < 50:
                    continue
                code = f[2].strip()
                if not code:
                    continue

                def _f(idx):
                    try:
                        return float(f[idx])
                    except Exception:
                        return None

                d = {
                    "code": code, "name": f[1].strip(),
                    "price": _f(3), "pct": _f(32), "turnover": _f(38),
                    "pe": _f(39), "mcap": _f(45), "pb": _f(46),
                }
                out[code] = d
                with _LOCK:
                    _QUOTE_CACHE[code] = (now, d)
        except Exception:
            traceback.print_exc()
    return out


# ═══════════════════════════════════════════════════════════════
# 新浪年度财务摘要（ROE / 营收净利同比 / 毛利率 / 负债率）
# 说明：不走同花顺接口，避免 py_mini_racer 在多线程下崩溃
# ═══════════════════════════════════════════════════════════════
def fetch_fin(code: str, force=False) -> dict:
    now = time.time()
    with _LOCK:
        hit = _FIN_CACHE.get(code)
        if hit and not force and now - hit[0] < _FIN_TTL:
            return hit[1]
    d = {}
    try:
        import akshare as ak
        df = ak.stock_financial_abstract(symbol=code)
        if df is not None and len(df) and "指标" in df.columns:
            pcols = [str(c) for c in df.columns
                     if re.fullmatch(r"\d{8}", str(c))]
            annual = [c for c in pcols if c.endswith("1231")]
            col = max(annual) if annual else (max(pcols) if pcols else None)
            if col:
                def _val(name):
                    m = df[df["指标"].astype(str) == name]
                    return _num(m.iloc[0].get(col)) if len(m) else None

                d = {
                    "period": col,
                    "roe": _val("净资产收益率(ROE)"),
                    "rev_yoy": _val("营业总收入增长率"),
                    "np_yoy": _val("归属母公司净利润增长率"),
                    "gross": _val("毛利率"),
                    "debt": _val("资产负债率"),
                }
    except Exception:
        pass
    with _LOCK:
        _FIN_CACHE[code] = (now, d)
    return d


# ═══════════════════════════════════════════════════════════════
# 新闻 / 产业文章
# ═══════════════════════════════════════════════════════════════
def fetch_news(keywords, limit=25) -> list:
    try:
        try:
            from ui.mainline_alert import collect_news
        except Exception:
            from src.ui.mainline_alert import collect_news
        return collect_news(keywords, hours=24 * 10, limit=limit) or []
    except Exception:
        traceback.print_exc()
        return []


def fetch_articles(keywords, limit=30) -> list:
    rows = []
    kws = [k for k in keywords if k][:5]
    if kws and os.path.exists(_ARTICLE_DB):
        try:
            like = " OR ".join(["title LIKE ? OR content LIKE ?"] * len(kws))
            params = []
            for k in kws:
                params += [f"%{k}%", f"%{k}%"]
            con = sqlite3.connect(f"file:{_ARTICLE_DB}?mode=ro", uri=True)
            try:
                q1 = ("SELECT title, source, url, "
                      "COALESCE(publish_time, crawled_at, '') AS t "
                      "FROM crawled_articles WHERE " + like +
                      " ORDER BY t DESC LIMIT ?")
                for title, src, url, t in con.execute(q1, params + [limit]):
                    rows.append({"time": str(t or "")[:16], "title": str(title or ""),
                                 "source": str(src or "文章库"), "link": str(url or "")})
                q2 = ("SELECT title, source, url, COALESCE(created_at, '') AS t "
                      "FROM articles WHERE " + like +
                      " ORDER BY t DESC LIMIT ?")
                for title, src, url, t in con.execute(q2, params + [limit]):
                    rows.append({"time": str(t or "")[:16], "title": str(title or ""),
                                 "source": str(src or "文章库"), "link": str(url or "")})
            finally:
                con.close()
        except Exception:
            traceback.print_exc()

    seen, out = set(), []
    for r in sorted(rows, key=lambda x: x["time"], reverse=True):
        key = r["title"][:50]
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    out = out[:limit]

    # 本地文章不足 → 补搜索跳转（用程序信息搜索能力）
    if len(out) < 5:
        try:
            try:
                from ui.tab_info import _make_search_link
            except Exception:
                from src.ui.tab_info import _make_search_link
            for eng, sname in (("baidu", "百度"), ("eastmoney", "东方财富"),
                               ("ths", "同花顺")):
                out.append({
                    "time": "", "source": sname,
                    "title": f"🔍 搜索「{kws[0] if kws else ''} 产业链 分析」",
                    "link": _make_search_link(
                        f"{kws[0] if kws else ''} 产业链 分析", eng),
                })
        except Exception:
            pass
    return out


# ═══════════════════════════════════════════════════════════════
# 单个题材 Tab
# ═══════════════════════════════════════════════════════════════
class _ThemeTab:
    def __init__(self, nb, win, app, theme):
        self.win = win
        self.app = app
        self.theme = theme
        self.q = queue.Queue()
        self.started = False
        self.table_busy = False
        self.news_busy = False
        self.quotes = {}
        self.fins = {}
        self.news = []
        self.articles = []
        self.df = None
        self.sel = None
        self.loading_code = None
        self.pool_data = {}
        self.pool_busy = set()
        self.extras = []
        self.ind_vars = {}
        self._build(nb)
        try:
            win.after(150, self._pump)
        except Exception:
            pass

    # ── UI ──
    def _build(self, nb):
        self.frame = tk.Frame(nb, bg=_BG)
        nb.add(self.frame, text=f"{self.theme['icon']} {self.theme['name']}")

        top = tk.Frame(self.frame, bg="#0f1620")
        top.pack(fill=tk.X)
        tk.Label(top, text=f"{self.theme['icon']} {self.theme['name']}",
                 font=("", 13, "bold"), bg="#0f1620", fg=_GOLD).pack(
            side=tk.LEFT, padx=10, pady=5)
        tk.Label(top, text=self.theme["desc"], font=("", 10),
                 bg="#0f1620", fg=_DIM).pack(side=tk.LEFT, padx=4)
        self.summary_var = tk.StringVar(value="⏳ 点击本 Tab 后加载")
        tk.Label(top, textvariable=self.summary_var, font=("", 10, "bold"),
                 bg="#0f1620", fg=_FG).pack(side=tk.LEFT, padx=12)
        tk.Button(top, text="🔄 刷新", bg="#455A64",
                  command=self._refresh).pack(side=tk.RIGHT, padx=8, pady=4)
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(top, textvariable=self.status_var, font=("", 9),
                 bg="#0f1620", fg=_DIM).pack(side=tk.RIGHT, padx=6)

        pw = ttk.PanedWindow(self.frame, orient=tk.HORIZONTAL)
        pw.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # 左：个股表 + 新闻/文章
        left = tk.Frame(pw, bg=_PANEL)
        pw.add(left, weight=3)
        lv = ttk.PanedWindow(left, orient=tk.VERTICAL)
        lv.pack(fill=tk.BOTH, expand=True)
        st = tk.Frame(lv, bg=_PANEL)
        lv.add(st, weight=3)
        tk.Label(st, text="📊 精选龙头 · 基本面", font=("", 12, "bold"),
                 bg=_PANEL, fg=_BLUE).pack(anchor="w", padx=8, pady=(6, 2))
        self._style_tree()
        cols = [("code", "代码", 66), ("name", "名称", 84),
                ("price", "现价", 64), ("pct", "涨跌%", 62),
                ("mcap", "总市值亿", 78), ("pe", "PE", 52),
                ("roe", "ROE%", 58), ("rev", "营收同比", 68),
                ("np", "净利同比", 68), ("gross", "毛利率", 58),
                ("debt", "负债率", 58)]
        self.tree = ttk.Treeview(st, columns=[c for c, _, _ in cols],
                                 show="headings", style="MT.Treeview",
                                 height=14)
        for c, t, w in cols:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center")
        self.tree.tag_configure("up", foreground=_RED, font=("", 11, "bold"))
        self.tree.tag_configure("dn", foreground=_GREEN, font=("", 11, "bold"))
        vsb = ttk.Scrollbar(st, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True,
                       padx=(8, 0), pady=(0, 6))
        vsb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(0, 6))
        self.tree.bind("<<TreeviewSelect>>", self._on_pick)

        nb2 = ttk.Notebook(lv)
        lv.add(nb2, weight=2)
        self.nb2 = nb2
        self.news_tree = self._make_list_tab(
            nb2, "📰 热点新闻", ("time", "title", "src"),
            [("时间", 100), ("标题", 520), ("来源", 70)])
        self.art_tree = self._make_list_tab(
            nb2, "📄 产业分析", ("time", "title", "src"),
            [("时间", 100), ("标题", 520), ("来源", 70)])

        # 🕳 黄金坑：坑中 / 近坑（出坑确认）
        self.pit_tree = self._make_list_tab(
            nb2, "🕳 黄金坑",
            ("code", "name", "price", "state", "neck", "depth", "fj"),
            [("代码", 62), ("名称", 80), ("现价", 62), ("状态", 74),
             ("距坑沿%", 70), ("坑深%", 56), ("风警线", 56)])
        self.pit_tree.tag_configure("in", foreground=_GOLD,
                                    font=("", 11, "bold"))
        self.pit_tree.tag_configure("near", foreground="#00C853")
        self.pit_tree.bind("<Double-1>", self._pick_pit)
        self.pit_tree.bind("<<TreeviewSelect>>", self._pick_pit)
        self.pit_rows = []
        self.pit_busy = False
        nb2.bind("<<NotebookTabChanged>>", self._on_subtab, add="+")
        self.news_status = tk.StringVar(value="")
        tk.Label(left, textvariable=self.news_status, font=("", 9),
                 bg=_PANEL, fg=_DIM).pack(anchor="w", padx=8, pady=(0, 4))

        # 右：K线
        right = tk.Frame(pw, bg=_BG)
        pw.add(right, weight=4)
        bar = tk.Frame(right, bg=_BG)
        bar.pack(fill=tk.X, padx=4, pady=(2, 0))
        self.name_var = tk.StringVar(value="← 点击左侧个股查看日K")
        tk.Label(bar, textvariable=self.name_var, font=("", 12, "bold"),
                 bg=_BG, fg=_GOLD).pack(side=tk.LEFT, padx=4)
        tk.Label(bar, text="附图:", font=("", 10),
                 bg=_BG, fg=_DIM).pack(side=tk.LEFT, padx=(10, 2))
        for nm in ("KDJ", "MACD", "RSI", "风警线"):
            v = tk.BooleanVar(value=(nm == "KDJ"))
            self.ind_vars[nm] = v
            tk.Checkbutton(bar, text=nm, variable=v, font=("", 10),
                           bg=_BG, fg=_FG, selectcolor="#21262d",
                           activebackground=_BG, activeforeground=_GOLD,
                           command=self._redraw).pack(side=tk.LEFT, padx=3)

        bar2 = tk.Frame(right, bg=_BG)
        bar2.pack(fill=tk.X, padx=4, pady=(2, 0))
        tk.Label(bar2, text="指数/ETF 乖离·广度:", font=("", 10),
                 bg=_BG, fg=_DIM).pack(side=tk.LEFT, padx=4)
        try:
            try:
                from ui.ene_watch import _POOL_OPTIONS
            except Exception:
                from src.ui.ene_watch import _POOL_OPTIONS
            self.pool_options = dict(_POOL_OPTIONS)
        except Exception:
            self.pool_options = {"沪深300": ("300", "沪深300")}
        self.pool_var = tk.StringVar(value="沪深300")
        ttk.Combobox(bar2, textvariable=self.pool_var, state="readonly",
                     values=list(self.pool_options), width=22,
                     font=("", 10)).pack(side=tk.LEFT, padx=4)
        tk.Button(bar2, text="＋ 添加/移除", bg="#E0E0E0",
                  command=self._toggle_pool).pack(side=tk.LEFT, padx=4)
        tk.Button(bar2, text="清空", bg="#E0E0E0",
                  command=self._clear_pool).pack(side=tk.LEFT, padx=2)
        self.chips_var = tk.StringVar(value="已加: 无")
        tk.Label(bar2, textvariable=self.chips_var, font=("", 9),
                 bg=_BG, fg=_GOLD).pack(side=tk.LEFT, padx=8)

        self.chart_status = tk.StringVar(value="")
        tk.Label(right, textvariable=self.chart_status, font=("", 9),
                 bg=_BG, fg=_DIM).pack(anchor="w", padx=6)

        self.chart_host = tk.Frame(right, bg=_BG)
        self.chart_host.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.fig = Figure(figsize=(8.4, 7.6), dpi=100, facecolor=_BG)
            self.canvas = FigureCanvasTkAgg(self.fig, self.chart_host)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            ax = self.fig.add_subplot(111)
            ax.set_facecolor(_BG)
            ax.axis("off")
            ax.text(.5, .5, "← 点击左侧个股，加载日K与附图",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=12, fontname="PingFang SC")
            self.canvas.draw()
        except Exception:
            traceback.print_exc()
            self.fig = None
            self.canvas = None

    def _style_tree(self):
        st = ttk.Style()
        try:
            st.configure("MT.Treeview", background=_PANEL, foreground=_FG,
                         fieldbackground=_PANEL, rowheight=28,
                         font=("", 11, "bold"))
            st.configure("MT.Treeview.Heading", background="#21262d",
                         foreground=_GOLD, font=("", 11, "bold"))
            st.map("MT.Treeview", background=[("selected", "#1f6feb")],
                   foreground=[("selected", "white")])
        except Exception:
            pass

    def _make_list_tab(self, nb2, title, cols, widths):
        f = tk.Frame(nb2, bg=_PANEL)
        nb2.add(f, text=title)
        tv = ttk.Treeview(f, columns=cols, show="headings",
                          style="MT.Treeview", height=8)
        for (c, w) in zip(cols, widths):
            tv.heading(c, text=w[0])
            tv.column(c, width=w[1], anchor="w" if c == "title" else "center")
        vsb = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=4)
        vsb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 6), pady=4)
        tv.bind("<Double-1>", lambda e, w=tv, a=title: self._open_item(w, a))
        return tv

    # ── 线程泵 ──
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
            self.win.after(150, self._pump)
        except Exception:
            pass

    # ── 加载 ──
    def ensure_loaded(self):
        if self.started:
            return
        self.started = True
        self._refresh()

    def _refresh(self):
        codes = [c for c, _ in self.theme["stocks"]]
        if not self.table_busy:
            self.table_busy = True
            self.status_var.set("⏳ 加载行情/财务…")

            def w_table():
                quotes = fetch_quotes(codes, force=True)
                fins = {}
                # 新浪财务摘要串行拉取（单只约 0.4s，避免并发触发数据源限流）
                for code in codes:
                    fins[code] = fetch_fin(code)
                self.q.put(lambda: self._apply_table(quotes, fins))
            threading.Thread(target=w_table, daemon=True).start()

        if not self.news_busy:
            self.news_busy = True
            self.news_status.set("⏳ 加载热点新闻与产业文章…")

            def w_news():
                news = fetch_news(self.theme["keywords"])
                arts = fetch_articles(self.theme["keywords"])
                self.q.put(lambda: self._apply_news(news, arts))
            threading.Thread(target=w_news, daemon=True).start()

    def _apply_table(self, quotes, fins):
        self.table_busy = False
        self.quotes, self.fins = quotes, fins
        self.tree.delete(*self.tree.get_children())
        rows = []
        for code, fallback_name in self.theme["stocks"]:
            q = quotes.get(code) or {}
            f = fins.get(code) or {}
            pct = q.get("pct")
            rows.append({
                "code": code, "name": q.get("name") or fallback_name,
                "price": q.get("price"), "pct": pct,
                "mcap": q.get("mcap"), "pe": q.get("pe"),
                "turnover": q.get("turnover"),
                "roe": f.get("roe"), "rev": f.get("rev_yoy"),
                "np": f.get("np_yoy"), "gross": f.get("gross"),
                "debt": f.get("debt"),
            })
        rows.sort(key=lambda r: (r["pct"] is None, -(r["pct"] or -999)))
        for r in rows:
            tag = "up" if (r["pct"] or 0) >= 0 else "dn"
            self.tree.insert("", "end", iid=r["code"], values=(
                r["code"], r["name"], _fmt(r["price"]),
                f"{r['pct']:+.2f}" if r["pct"] is not None else "—",
                _fmt(r["mcap"], 0), _fmt(r["pe"], 1), _fmt(r["roe"], 1),
                f"{r['rev']:+.1f}%" if r["rev"] is not None else "—",
                f"{r['np']:+.1f}%" if r["np"] is not None else "—",
                f"{r['gross']:.1f}%" if r["gross"] is not None else "—",
                f"{r['debt']:.1f}%" if r["debt"] is not None else "—",
            ), tags=(tag,))

        pcts = [r["pct"] for r in rows if r["pct"] is not None]
        up = sum(1 for p in pcts if p > 0)
        lead = max(rows, key=lambda r: r["pct"] if r["pct"] is not None else -999)
        avg = sum(pcts) / len(pcts) if pcts else 0.0
        self.summary_var.set(
            f"📊 {len(pcts)}只 · 平均 {avg:+.2f}% · 上涨 {up}/{len(pcts)} · "
            f"领涨 {lead['name']} {lead['pct']:+.2f}%"
            if pcts else "⚠️ 行情获取失败")
        period = next((f.get("period") for f in fins.values()
                       if f.get("period")), "")
        plabel = (f"{period[:4]}年报" if period.endswith("1231")
                  else f"{period[:4]}财报") if period else ""
        self.status_var.set(
            f"✅ 行情/财务 {plabel} · {time.strftime('%H:%M:%S')}"
            if period else f"✅ 行情/财务 {time.strftime('%H:%M:%S')}")

    def _apply_news(self, news, arts):
        self.news_busy = False
        self.news, self.articles = news, arts
        self.news_tree.delete(*self.news_tree.get_children())
        for r in news:
            self.news_tree.insert("", "end", values=(
                r.get("time", ""), r.get("title", "")[:80],
                r.get("source", "")))
        self.art_tree.delete(*self.art_tree.get_children())
        for r in arts:
            self.art_tree.insert("", "end", values=(
                r.get("time", ""), r.get("title", "")[:80],
                r.get("source", "")))
        hot = sum(1 for r in news if not r.get("_is_fallback"))
        move_kw = ("涨停", "异动", "大涨", "跌停", "暴跌", "拉升", "跳水")
        moves = sum(1 for r in news if any(k in str(r.get("title", ""))
                                           for k in move_kw))
        self.news_status.set(
            f"📰 热点 {hot} 条 · ⚡异动 {moves} 条 · 📄 产业分析 {len(arts)} 条 "
            f"· 更新 {time.strftime('%H:%M:%S')}（双击打开）")

    def _open_item(self, tree, which):
        sel = tree.selection()
        if not sel:
            return
        idx = tree.index(sel[0])
        rows = self.news if which.startswith("📰") else self.articles
        if 0 <= idx < len(rows):
            link = rows[idx].get("link", "")
            if link:
                import webbrowser
                try:
                    webbrowser.open(link)
                except Exception:
                    pass

    # ── 🕳 黄金坑：坑中 / 近坑 ──
    def _on_subtab(self, _e=None):
        try:
            t = self.nb2.tab(self.nb2.select(), "text")
        except Exception:
            return
        if "黄金坑" not in t:
            return
        v = self.ind_vars.get("风警线")
        if v is not None and not v.get():
            v.set(True)
            self._redraw()
        self._load_pits()

    def _load_pits(self):
        if self.pit_busy:
            return
        codes = [(c, self.tree.set(c, "name"))
                 for c in self.tree.get_children()]
        if not codes:
            return
        self.pit_busy = True
        self.status_var.set(f"⏳ 计算黄金坑（{len(codes)} 只，需拉日K）…")

        def work():
            out = []
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                try:
                    from ui.speculator_watch import (_calc_fengjing,
                                                     _golden_pits)
                except Exception:
                    from src.ui.speculator_watch import (_calc_fengjing,
                                                         _golden_pits)
                import numpy as _np
                for code, name in codes:
                    try:
                        with _KLINE_LOCK:
                            df = fetch_kline(code, "stock", days=150)
                        if df is None or len(df) < 40:
                            continue
                        h = _np.asarray(df["high"], float)
                        l = _np.asarray(df["low"], float)
                        c = _np.asarray(df["close"], float)
                        fj = _calc_fengjing(h, l, c, 34, 13)
                        pits = _golden_pits(fj, 18, 3)
                        now = float(c[-1])
                        fv = float(fj[-1])
                        fv = 50.0 if _np.isnan(fv) else fv
                        h60, l60 = float(_np.nanmax(h[-60:])), \
                            float(_np.nanmin(l[-60:]))
                        depth = (h60 - l60) / h60 * 100 if h60 else 0.0
                        neck, state = h60, ""
                        n = len(fj) - 1
                        if pits:
                            p = pits[-1]
                            seg = c[max(0, p["start"] - 3):p["end"] + 1]
                            neck = float(_np.nanmax(seg)) if len(seg) else h60
                            if p["exit"] >= n - 3:
                                state = "刚出坑"
                            elif p["end"] >= n - 3 and now <= neck * 1.01:
                                state = "坑中"
                        if not state:
                            if now <= l60 * 1.03:
                                state = "坑中"
                            elif fv <= 22:
                                state = "坑中(风警)"
                            elif now <= neck * 1.02 and fv <= 40:
                                state = "近坑"
                            else:
                                state = "已出坑"
                        out.append({"code": code, "name": name,
                                    "price": now, "state": state,
                                    "neck": (neck - now) / now * 100,
                                    "depth": depth, "fj": fv})
                    except Exception:
                        continue
            except Exception:
                traceback.print_exc()
            self.q.put(lambda: self._apply_pits(out))

        threading.Thread(target=work, daemon=True).start()

    def _apply_pits(self, rows):
        self.pit_busy = False
        order = {"坑中": 0, "坑中(风警)": 1, "近坑": 2, "刚出坑": 3,
                 "已出坑": 4}
        rows.sort(key=lambda r: (order.get(r["state"], 5), r["neck"]))
        self.pit_rows = rows
        self.pit_tree.delete(*self.pit_tree.get_children())
        for r in rows:
            tag = ("in" if r["state"].startswith("坑") else
                   "near" if r["state"] in ("近坑", "刚出坑") else "")
            neck_txt = (f"高{-r['neck']:.0f}%" if r["state"] == "已出坑"
                        else f"{r['neck']:+.1f}%")
            self.pit_tree.insert("", "end", values=(
                r["code"], r["name"], f"{r['price']:.2f}", r["state"],
                neck_txt, f"{r['depth']:.0f}", f"{r['fj']:.0f}"),
                tags=(tag,) if tag else ())
        n_in = sum(1 for r in rows if r["state"].startswith("坑"))
        n_near = sum(1 for r in rows if r["state"] == "近坑")
        n_out = sum(1 for r in rows if r["state"] == "刚出坑")
        self.status_var.set(
            f"🕳 坑中 {n_in} · 近坑 {n_near} · 刚出坑 {n_out} · "
            f"共 {len(rows)} 只 · {time.strftime('%H:%M:%S')}")

    def _pick_pit(self, _e=None):
        sel = self.pit_tree.selection()
        if not sel:
            return
        code = self.pit_tree.set(sel[0], "code")
        if code in self.tree.get_children():
            self.tree.selection_set(code)
            self.tree.see(code)

    # ── 选股 → K线 ──
    def _on_pick(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        code = sel[0]
        name = self.tree.set(code, "name")
        if self.sel == code and (self.df is not None or self.loading_code == code):
            return
        self.sel = code
        self.loading_code = code
        self.name_var.set(f"{name}（{code}）")
        self.chart_status.set("⏳ 加载日K…")

        def worker():
            df = None
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                with _KLINE_LOCK:
                    df = fetch_kline(code, "stock", days=260)
            except Exception:
                traceback.print_exc()
            self.q.put(lambda: self._apply_df(code, name, df))
        threading.Thread(target=worker, daemon=True).start()

    def _apply_df(self, code, name, df):
        if self.loading_code == code:
            self.loading_code = None
        if self.sel != code:
            return
        if df is None or len(df) == 0:
            self.chart_status.set("❌ 日K获取失败，请稍后重试")
            return
        self.df = df
        self._redraw()
        last = str(df["date"].iloc[-1])[:10]
        self.chart_status.set(f"✅ {name} · 日K {len(df)} 根 · 最新 {last}")

    def _redraw(self):
        if self.fig is None or self.df is None:
            return
        try:
            try:
                from ui.ene_watch import draw_ene_chart
            except Exception:
                from src.ui.ene_watch import draw_ene_chart
            inds = [k for k, v in self.ind_vars.items() if v.get()]
            inds += [lbl for lbl, _ in self.extras]
            if not inds:
                inds = ["KDJ"]
            title = (f"{self.tree.set(self.sel, 'name') if self.sel else ''}"
                     f"（{self.sel or ''}）· 日K · ENE(25,6,6)")
            draw_ene_chart(self.fig, self.df, inds, title, self.pool_data)
            self.canvas.draw()
        except Exception:
            traceback.print_exc()

    # ── 附图：指数/ETF 乖离·广度 ──
    def _toggle_pool(self):
        label = self.pool_var.get()
        item = self.pool_options.get(label)
        if not item:
            return
        spec = item[1]
        if spec.startswith("MACRO:"):
            tags = [label + "走势"]
            key = label
        else:
            tags = [label + "乖离", label + "广度"]
            key = label
        present = [t for t in tags if t in [e[0] for e in self.extras]]
        if present:
            self.extras = [e for e in self.extras if e[0] not in tags]
        else:
            base = sum(1 for v in self.ind_vars.values() if v.get())
            if base + len(self.extras) + len(tags) > 5:
                self.chart_status.set("⚠️ 附图已满(最多5个)，请先移除")
                return
            for t in tags:
                if t not in [e[0] for e in self.extras]:
                    self.extras.append((t, spec))
            self._ensure_pool(key, spec)
        self.chips_var.set("已加: " + ("、".join(l for l, _ in self.extras) or "无"))
        self._redraw()

    def _clear_pool(self):
        self.extras = []
        self.chips_var.set("已加: 无")
        self._redraw()

    def _ensure_pool(self, label, spec):
        if label in self.pool_data or label in self.pool_busy:
            return
        now = time.time()
        hit = _POOL_CACHE.get(label)
        if hit and now - hit[0] < _POOL_TTL:
            self.pool_data[label] = hit[1]
            return
        self.pool_busy.add(label)
        self.chart_status.set(f"⏳ 加载 {label} 6060 数据…")

        def worker():
            rows = []
            try:
                try:
                    from ui.tab_6060 import get_pool_daily, get_macro_series
                except Exception:
                    from src.ui.tab_6060 import get_pool_daily, get_macro_series
                rows = (get_macro_series(spec[6:]) if spec.startswith("MACRO:")
                        else get_pool_daily(spec)) or []
            except Exception:
                traceback.print_exc()

            def done():
                self.pool_busy.discard(label)
                if rows:
                    self.pool_data[label] = rows
                    with _LOCK:
                        _POOL_CACHE[label] = (time.time(), rows)
                    self.chart_status.set(f"✅ {label} 已加载")
                else:
                    self.chart_status.set(f"❌ {label} 数据加载失败")
                self._redraw()
            self.q.put(done)
        threading.Thread(target=worker, daemon=True).start()


# ═══════════════════════════════════════════════════════════════
# 主窗口
# ═══════════════════════════════════════════════════════════════
def show_mainline_themes_dialog(root, app=None, parent=None):
    import tkinter as tk

    if parent is not None:
        win = parent
    else:
        win = tk.Toplevel(root)
        win.title("🧭 主线题材 · 八大主线（华为/半导体/商业航天…）")
        win.geometry("1680x980")
        win.configure(bg=_BG)
        try:
            win.transient(root)
        except Exception:
            pass

    head = tk.Frame(win, bg="#0f1620", height=46)
    head.pack(fill=tk.X)
    head.pack_propagate(False)
    tk.Label(head, text="🧭 主线题材工作台", font=("", 15, "bold"),
             bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=14, pady=6)
    tk.Label(head, text="八大主线 · 个股基本面 + 热点新闻 + 产业分析 + 右侧K线附图",
             font=("", 10), bg="#0f1620", fg=_DIM).pack(
        side=tk.LEFT, padx=6)
    if parent is None:
        tk.Button(head, text="关闭", bg="#455A64",
                  command=win.destroy).pack(side=tk.RIGHT, padx=10, pady=6)

    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    tabs = {}
    for th in THEMES:
        tabs[th["name"]] = _ThemeTab(nb, win, app, th)

    def _on_tab(_e=None):
        try:
            name = THEMES[nb.index(nb.select())]["name"]
            tabs[name].ensure_loaded()
        except Exception:
            traceback.print_exc()

    nb.bind("<<NotebookTabChanged>>", _on_tab)
    win.bind("<Escape>", lambda e: win.destroy())
    return win