# -*- coding: utf-8 -*-
"""🏛 大基金 Tab — 国家大基金 / 机构 / 牛散持股 & 政策资金方向

功能:
1. 左侧分组: 国家大基金(一/二/三期)、社保/公募/险资、知名牛散、国家产业政策方向;
2. 右侧个股表: 近5/20日涨幅、量比、主力净流入、大单净流入、资金异动标记;
3. 双击个股 → 一目均衡图(带附图指标), 左侧列该基金/方向的相关个股;
4. 🤖 AI分析: 结合持股方向、资金流与量价, 判断资金异动与主线强弱;
5. 供妖股/主线打标签: bigfund_tags(code, name)。
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

# ═══════════════════════════════════════════════════════════
#  知识库: 持仓/政策方向(静态归纳, 需以最新公告核对)
# ═══════════════════════════════════════════════════════════
GROUPS = [
    {"name": "国家大基金一期", "cat": "大基金",
     "note": "2014 年成立，聚焦晶圆制造与封测",
     "stocks": [("中芯国际", "688981"), ("长电科技", "600584"),
                ("通富微电", "002156"), ("华虹公司", "688347"),
                ("沪硅产业", "688126"), ("北斗星通", "002151")]},
    {"name": "国家大基金二期", "cat": "大基金",
     "note": "2019 年成立，偏设备/材料/EDA",
     "stocks": [("北方华创", "002371"), ("中微公司", "688012"),
                ("拓荆科技", "688072"), ("盛美上海", "688082"),
                ("兆易创新", "603986"), ("华海清科", "688120")]},
    {"name": "国家大基金三期", "cat": "大基金",
     "note": "2024 年成立，注册资本 3440 亿，聚焦先进制程/算力/存储",
     "stocks": [("中芯国际", "688981"), ("北方华创", "002371"),
                ("中微公司", "688012"), ("寒武纪", "688256"),
                ("海光信息", "688041"), ("兆易创新", "603986")]},
    {"name": "社保基金重仓", "cat": "机构",
     "note": "社保组合长期持有，偏稳健白马",
     "stocks": [("贵州茅台", "600519"), ("长江电力", "600900"),
                ("紫金矿业", "601899"), ("中国神华", "601088"),
                ("万华化学", "600309")]},
    {"name": "公募/险资抱团", "cat": "机构",
     "note": "主动公募与险资重仓核心资产",
     "stocks": [("宁德时代", "300750"), ("招商银行", "600036"),
                ("中国平安", "601318"), ("美的集团", "000333"),
                ("立讯精密", "002475")]},
    {"name": "牛散 · 葛卫东", "cat": "牛散",
     "note": "混沌投资，偏好科技成长（历史持仓，需核实最新）",
     "stocks": [("兆易创新", "603986"), ("科大讯飞", "002230"),
                ("移远通信", "603236")]},
    {"name": "牛散 · 赵建平", "cat": "牛散",
     "note": "偏好中小盘科技/军工（历史持仓，需核实最新）",
     "stocks": [("中科创达", "300496"), ("抚顺特钢", "600399")]},
    {"name": "牛散 · 林园", "cat": "牛散",
     "note": "偏好消费医药（历史持仓，需核实最新）",
     "stocks": [("片仔癀", "600436"), ("贵州茅台", "600519")]},
    {"name": "半导体 · 国产替代", "cat": "政策",
     "note": "大基金三期 + 出口管制倒逼国产化",
     "stocks": [("中芯国际", "688981"), ("北方华创", "002371"),
                ("中微公司", "688012"), ("拓荆科技", "688072"),
                ("寒武纪", "688256")]},
    {"name": "低空经济", "cat": "政策",
     "note": "政策定调 + 地方试点，基建/整机/空管",
     "stocks": [("万丰奥威", "002085"), ("中信海直", "000099"),
                ("宗申动力", "001696"), ("莱斯信息", "688631")]},
    {"name": "算力 / 东数西算", "cat": "政策",
     "note": "智算中心招标 + 国产算力替代",
     "stocks": [("浪潮信息", "000977"), ("中科曙光", "603019"),
                ("寒武纪", "688256"), ("海光信息", "688041")]},
    {"name": "设备更新 / 以旧换新", "cat": "政策",
     "note": "万亿级设备更新与消费品以旧换新",
     "stocks": [("三一重工", "600031"), ("美的集团", "000333"),
                ("格力电器", "000651"), ("海信家电", "000921")]},
]

_CAT_COLORS = {"大基金": "#B71C1C", "机构": "#0D47A1",
               "牛散": "#6A1B9A", "政策": "#E65100"}


def groups_holding(code: str, name: str = "") -> list:
    """返回持有该股的分组列表"""
    code = str(code or "").strip()
    name = str(name or "").strip()
    out = []
    for g in GROUPS:
        for n, c in g["stocks"]:
            if (code and c == code) or (name and n == name):
                out.append(g)
                break
    return out


def bigfund_tags(code: str, name: str = "") -> str:
    """妖股/主线打标签用: 返回如 '🏛大基金 🏦机构'，可多个"""
    cats = {g["cat"] for g in groups_holding(code, name)}
    icon = {"大基金": "🏛大基金", "机构": "🏦机构",
            "牛散": "🧑牛散", "政策": "📜政策"}
    return " ".join(icon[c] for c in ("大基金", "机构", "牛散", "政策")
                    if c in cats)


def _fetch_flow(code: str) -> dict:
    """个股当日资金流(亿元)"""
    try:
        import akshare as ak
        mkt = "sh" if str(code).startswith(("6", "9")) else "sz"
        df = ak.stock_individual_fund_flow(stock=str(code), market=mkt)
        if df is None or len(df) == 0:
            return {}
        row = df.iloc[-1]
        cols = [str(c) for c in df.columns]

        def pick(*keys):
            for i, c in enumerate(cols):
                if all(k in c for k in keys):
                    try:
                        return float(row.iloc[i]) / 1e8
                    except Exception:
                        return 0.0
            return None

        return {"date": str(row.iloc[0])[:10],
                "main": pick("主力净流入", "净额"),
                "dd": pick("大单净流入", "净额")}
    except Exception as e:
        print(f"[大基金] {code} 资金流失败: {e}", flush=True)
        return {}


class BigFundTab:
    def __init__(self, parent, root, app=None):
        self.parent = parent
        self.root = root
        self.app = app
        self._q = queue.Queue()
        self._busy = False
        self._stats = {}
        self._group = None
        self._build_ui()
        self._fill_groups()
        try:
            self.root.after(200, self._poll)
        except Exception:
            pass

    def _poll(self):
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception as e:
                    print(f"[大基金] 回调异常: {e}", flush=True)
        except queue.Empty:
            pass
        try:
            self.root.after(180, self._poll)
        except Exception:
            pass

    # ── UI ──
    def _build_ui(self):
        wrap = tk.Frame(self.parent, bg="#F5F7FA")
        wrap.pack(fill=tk.BOTH, expand=True)
        self.wrap = wrap

        top = tk.Frame(wrap, bg="#4A148C", height=40)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Label(top, text="🏛 大基金 · 机构 / 牛散 / 政策资金方向",
                 bg="#4A148C", fg="white",
                 font=("", 13, "bold")).pack(side=tk.LEFT, padx=10)
        tk.Button(top, text="🔍 放大", bg="#6A1B9A", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._open_maximized).pack(side=tk.RIGHT, padx=6,
                                                     pady=6)
        tk.Button(top, text="🤖 AI分析", bg="#EF6C00", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._ai_analyze).pack(side=tk.RIGHT, padx=4, pady=6)
        tk.Button(top, text="🔄 刷新资金", bg="#2E7D32", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=lambda: self._fill_stocks(force=True)).pack(
            side=tk.RIGHT, padx=4, pady=6)

        body = tk.PanedWindow(wrap, orient=tk.HORIZONTAL, sashwidth=6,
                              bg="#90A4AE")
        body.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        left = tk.Frame(body, bg="white")
        body.add(left, minsize=280, width=330)
        tk.Label(left, text="📚 持股方 / 政策方向", bg="#F3E5F5",
                 fg="#4A148C", font=("", 11, "bold"), anchor="w").pack(
            fill=tk.X)
        self.gtree = ttk.Treeview(left, columns=("cat", "name", "n"),
                                  show="headings")
        for c, t, w in (("cat", "类别", 70), ("name", "名称", 170),
                        ("n", "持股", 50)):
            self.gtree.heading(c, text=t)
            self.gtree.column(c, width=w, anchor="center")
        self.gtree.pack(fill=tk.BOTH, expand=True)
        self.gtree.bind("<<TreeviewSelect>>", self._on_group_select)
        tk.Label(left, text="双击个股 → 一目均衡图(带附图指标)",
                 bg="white", fg="#78909C", font=("", 9)).pack(pady=2)

        right = tk.PanedWindow(body, orient=tk.VERTICAL, sashwidth=5,
                               bg="#90A4AE")
        body.add(right, minsize=520)

        tbox = tk.Frame(right, bg="white")
        right.add(tbox, minsize=240)
        cols = ("name", "code", "cat", "p5", "p20", "vr", "main", "dd",
                "flag")
        self.stree = ttk.Treeview(tbox, columns=cols, show="headings")
        for c, t, w in (("name", "名称", 92), ("code", "代码", 66),
                        ("cat", "类别", 56), ("p5", "近5日", 66),
                        ("p20", "近20日", 70), ("vr", "量比", 56),
                        ("main", "主力净流入", 90), ("dd", "大单净流入", 90),
                        ("flag", "资金异动", 120)):
            self.stree.heading(c, text=t)
            self.stree.column(c, width=w, anchor="center")
        vs = ttk.Scrollbar(tbox, orient="vertical", command=self.stree.yview)
        self.stree.configure(yscrollcommand=vs.set)
        self.stree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vs.pack(side=tk.RIGHT, fill=tk.Y)
        self.stree.tag_configure("hot", foreground="#C62828")
        self.stree.bind("<Double-1>", self._on_stock_dbl)

        self.note = tk.Text(right, wrap=tk.WORD, font=("PingFang SC", 11),
                            bg="#FFFDF7", fg="#263238", height=9)
        self.note.pack(fill=tk.BOTH, expand=True)
        self.note.tag_configure("h", font=("PingFang SC", 12, "bold"),
                                foreground="#4A148C")
        self.note.tag_configure("muted", foreground="#78909C")
        self.note.insert("1.0", "选择左侧持股方后，右侧展示个股资金与量价；"
                                "双击个股查看一目均衡图。")
        self.note.config(state=tk.DISABLED)
        right.add(self.note, minsize=120)

        # 右下角：所选个股的一目均衡图（ENE 轨道 + 附图指标）+ 其它 Tab
        self.chart = tk.Frame(right, bg="white")
        tk.Label(self.chart,
                 text="📈 一目均衡 · ENE 轨道 · 附图(成交量/MACD/KDJ)",
                 bg="#EDE7F6", fg="#4A148C", font=("", 10, "bold"),
                 anchor="w").pack(fill=tk.X)
        self.nb_chart = ttk.Notebook(self.chart)
        self.nb_chart.pack(fill=tk.BOTH, expand=True)
        tab_ichi = tk.Frame(self.nb_chart, bg="white")
        self.nb_chart.add(tab_ichi, text="☁ 一目均衡")
        self.chart_body = tk.Frame(tab_ichi, bg="white")
        self.chart_body.pack(fill=tk.BOTH, expand=True)
        tk.Label(self.chart_body, text="选中上方个股即自动画出该股一目均衡图",
                 bg="white", fg="#90A4AE", font=("", 10)).pack(expand=True)
        try:
            from ui.sector_stock_tabs import ExtraTabs
            self.extra = ExtraTabs(self.nb_chart, with_kline=True, with_ichimoku=False)
        except Exception as e:
            self.extra = None
            print(f"[大基金] 附加 Tab 构建失败: {e}", flush=True)
        right.add(self.chart, minsize=320)
        self.stree.bind("<<TreeviewSelect>>", self._on_stock_pick)

    def _fill_groups(self):
        self.gtree.delete(*self.gtree.get_children())
        for i, g in enumerate(GROUPS):
            self.gtree.insert("", "end", iid=str(i),
                              values=(g["cat"], g["name"], len(g["stocks"])))
        if GROUPS:
            self.gtree.selection_set("0")
            self._group = GROUPS[0]
            self._fill_stocks()

    # ── 个股表 ──
    def _on_group_select(self, _e=None):
        sel = self.gtree.selection()
        if not sel:
            return
        try:
            self._group = GROUPS[int(sel[0])]
        except Exception:
            return
        self._fill_stocks()

    def _fill_stocks(self, force=False):
        g = self._group
        if not g:
            return
        self.stree.delete(*self.stree.get_children())
        self._rows = []
        for name, code in g["stocks"]:
            if not code or not code.isdigit() or len(code) != 6:
                continue
            self._rows.append((name, code))
            self.stree.insert("", "end", iid=code, values=(
                name, code, g["cat"], "", "", "", "", "", "…"))
        self.note.config(state=tk.NORMAL)
        self.note.delete("1.0", "end")
        self.note.insert("end", f"【{g['name']}】{g['note']}\n", "h")
        self.note.insert("end", f"持股数：{len(g['stocks'])} 只\n\n")
        self.note.insert("end", "📌 规则提示：\n"
                                "· 主力净流入 > 0 且量比 > 1.5 → 资金异动；\n"
                                "· 近5日涨幅 > 8% 且量比 > 2 → 放量拉升（注意兑现）；\n"
                                "· 净流入由东财个股资金流接口获取，"
                                "失败时显示 —。\n", "muted")
        self.note.config(state=tk.DISABLED)
        self._load_stats(force)

    def _load_stats(self, force=False):
        if self._busy or not getattr(self, "_rows", None):
            return
        self._busy = True
        rows = list(self._rows)
        if force:
            self._stats.clear()

        def worker():
            res = {}
            try:
                from ui.tab_finance_calendar import (stock_stats,
                                                    _fetch_index_df)
                idx = _fetch_index_df(200)
            except Exception:
                idx = None
                stock_stats = None
            for name, code in rows:
                st = {}
                try:
                    if code in self._stats and not force:
                        st = self._stats[code]
                    else:
                        if stock_stats:
                            st = stock_stats(code, idx) or {}
                        st.update(_fetch_flow(code))
                        self._stats[code] = st
                except Exception as e:
                    print(f"[大基金] {code} 统计失败: {e}", flush=True)
                res[code] = st
            self._q.put(lambda: self._apply(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, res):
        for code, st in res.items():
            if not self.stree.exists(code):
                continue
            def f(v, suf=""):
                return "—" if v is None else f"{v:+.1f}{suf}"
            self.stree.set(code, "p5", f(st.get("pct5"), "%"))
            self.stree.set(code, "p20", f(st.get("pct20"), "%"))
            vr = st.get("vol_ratio")
            self.stree.set(code, "vr", "—" if not vr else f"{vr:.2f}")
            main = st.get("main")
            dd = st.get("dd")
            self.stree.set(code, "main",
                           "—" if main is None else f"{main:+.2f}亿")
            self.stree.set(code, "dd",
                           "—" if dd is None else f"{dd:+.2f}亿")
            flags = []
            if main is not None and main > 0 and (vr or 0) >= 1.5:
                flags.append("💰资金异动")
            if (st.get("pct5") or 0) > 8 and (vr or 0) > 2:
                flags.append("🔥放量拉升")
            if main is not None and main < -1 and (st.get("pct5") or 0) < 0:
                flags.append("⚠资金流出")
            self.stree.set(code, "flag", " ".join(flags) or "—")
            if flags:
                self.stree.item(code, tags=("hot",))
        self._busy = False
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", f"\n✅ 已更新 {len(res)} 只个股资金/量价。\n",
                         "muted")
        self.note.config(state=tk.DISABLED)

    def _on_stock_dbl(self, _e=None):
        sel = self.stree.selection()
        if not sel:
            return
        code = sel[0]
        name = self.stree.item(code, "values")[0]
        self._open_kline(code, name)

    def _open_kline(self, code, name):
        try:
            from ui.tab_finance_calendar import (FinanceCalendarTab,
                                                open_kline_dialog)
        except Exception as e:
            messagebox.showerror("打开失败", str(e))
            return
        peers = [(n, c) for n, c in (self._group or {}).get("stocks", [])
                 if c]
        sub = (f"{self._group['name']}（{self._group['cat']}）"
               if self._group else "")
        open_kline_dialog(self.root, code, name, peers=peers, subtitle=sub)

    # ── 右下角：一目均衡图（ENE + 附图）──
    def _on_stock_pick(self, _e=None):
        sel = self.stree.selection()
        if not sel:
            return
        code = sel[0]
        name = str(self.stree.item(code, "values")[0])
        if getattr(self, "_chart_code", None) == code:
            return
        self._chart_code = code
        job = getattr(self, "_chart_job", None)
        if job:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self._chart_job = self.root.after(
            250, lambda: self._draw_stock_chart(code, name))

    def _draw_stock_chart(self, code, name):
        for w in self.chart_body.winfo_children():
            w.destroy()
        tk.Label(self.chart_body, text=f"⏳ 加载 {name}({code}) 日K…",
                 bg="white", fg="#78909C", font=("", 10)).pack(expand=True)

        def worker():
            df = None
            try:
                from ui.tab_index_pattern import fetch_kline
                df = fetch_kline(code, "stock", days=220)
            except Exception as e:
                print(f"[大基金] {code} 日K失败: {e}", flush=True)
            self._q.put(lambda: self._render_stock_chart(code, name, df))

        threading.Thread(target=worker, daemon=True).start()

    def _render_stock_chart(self, code, name, df):
        for w in self.chart_body.winfo_children():
            w.destroy()
        if df is None or len(df) < 40:
            tk.Label(self.chart_body, text=f"❌ {name}({code}) 日K取不到/不足",
                     bg="white", fg="#C62828",
                     font=("", 10)).pack(expand=True)
            return
        try:
            import numpy as np
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.figure import Figure
            from matplotlib.patches import Rectangle
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Arial Unicode MS", "Microsoft YaHei"]
            matplotlib.rcParams["axes.unicode_minus"] = False

            d = df.tail(160).reset_index(drop=True)
            o = d["open"].astype(float).values
            h = d["high"].astype(float).values
            lo = d["low"].astype(float).values
            c = d["close"].astype(float).values
            v = d["volume"].astype(float).values
            dates = [str(x)[:10] for x in d["date"]] if "date" in d else []
            n = len(c)
            x = np.arange(n)

            def _rmax(a, p):
                return np.array([a[max(0, i - p + 1):i + 1].max()
                                 for i in range(len(a))])

            def _rmin(a, p):
                return np.array([a[max(0, i - p + 1):i + 1].min()
                                 for i in range(len(a))])

            # 一目均衡（先行带 +26，迟行线 -26）
            tenkan = (_rmax(h, 9) + _rmin(lo, 9)) / 2
            kijun = (_rmax(h, 26) + _rmin(lo, 26)) / 2
            sa = (tenkan + kijun) / 2
            sb = (_rmax(h, 52) + _rmin(lo, 52)) / 2
            chikou = c
            # ENE 轨道：MA10 ± 11%
            _cum = np.cumsum(np.insert(c, 0, 0.0))
            _ma10 = (_cum[10:] - _cum[:-10]) / 10
            mid = np.concatenate([np.full(9, np.nan), _ma10])
            ene_u, ene_l = mid * 1.11, mid * 0.89

            fig = Figure(figsize=(7.4, 4.8), dpi=92, facecolor="white")
            gs = fig.add_gridspec(4, 1, height_ratios=[4.2, 1.0, 1.2, 1.2],
                                  hspace=0.07)
            ax = fig.add_subplot(gs[0])
            axv = fig.add_subplot(gs[1], sharex=ax)
            axm = fig.add_subplot(gs[2], sharex=ax)
            axk = fig.add_subplot(gs[3], sharex=ax)

            colors = ["#E53935" if c[i] >= o[i] else "#2E7D32"
                      for i in range(n)]
            ax.vlines(x, lo, h, color=colors, linewidth=0.6)
            ax.bar(x, np.abs(c - o), bottom=np.minimum(c, o), width=0.62,
                   color=colors, edgecolor=colors, linewidth=0.4)

            ax.plot(x + 26, sa, color="#2E7D32", lw=1.0, label="先行A")
            ax.plot(x + 26, sb, color="#EF6C00", lw=1.0, label="先行B")
            ax.fill_between(x + 26, sa, sb, where=sa >= sb,
                            color="#A5D6A7", alpha=0.35)
            ax.fill_between(x + 26, sa, sb, where=sa < sb,
                            color="#FFAB91", alpha=0.35)
            ax.plot(x, tenkan, color="#1E88E5", lw=1.0, label="转换线9")
            ax.plot(x, kijun, color="#8E24AA", lw=1.0, label="基准线26")
            ax.plot(x - 26, chikou, color="#6D4C41", lw=0.9, ls="--",
                    label="迟行线")
            ax.plot(x, ene_u, color="#D81B60", lw=1.0, ls="-.", label="ENE上轨")
            ax.plot(x, mid, color="#F9A825", lw=0.9, label="ENE中轨")
            ax.plot(x, ene_l, color="#00897B", lw=1.0, ls="-.", label="ENE下轨")
            ax.set_xlim(-28, n + 28)
            ax.set_title(f"{name}({code}) · 一目均衡 + ENE 轨道", fontsize=9)
            ax.legend(loc="upper left", fontsize=6, ncol=6)
            ax.grid(alpha=0.25)

            axv.bar(x, v, color=colors, width=0.62)
            axv.set_ylabel("量", fontsize=7)
            axv.grid(alpha=0.2)

            def _ema(a, p):
                out = np.empty(len(a))
                out[0] = a[0]
                k = 2 / (p + 1)
                for i in range(1, len(a)):
                    out[i] = a[i] * k + out[i - 1] * (1 - k)
                return out
            dif = _ema(c, 12) - _ema(c, 26)
            dea = _ema(dif, 9)
            macd = (dif - dea) * 2
            axm.bar(x, macd, color=["#E53935" if m >= 0 else "#2E7D32"
                                    for m in macd], width=0.62)
            axm.plot(x, dif, color="#1E88E5", lw=0.9, label="DIF")
            axm.plot(x, dea, color="#F9A825", lw=0.9, label="DEA")
            axm.axhline(0, color="#90A4AE", lw=0.5)
            axm.set_ylabel("MACD", fontsize=7)
            axm.legend(loc="upper left", fontsize=6, ncol=2)
            axm.grid(alpha=0.2)

            ll9, hh9 = _rmin(lo, 9), _rmax(h, 9)
            rsv = (c - ll9) / np.where(hh9 - ll9 == 0, 1e-9, hh9 - ll9) * 100
            kv = np.full(n, 50.0)
            dv = np.full(n, 50.0)
            for i in range(1, n):
                kv[i] = kv[i - 1] * 2 / 3 + rsv[i] / 3
                dv[i] = dv[i - 1] * 2 / 3 + kv[i] / 3
            jv = 3 * kv - 2 * dv
            axk.plot(x, kv, color="#1E88E5", lw=0.9, label="K")
            axk.plot(x, dv, color="#F9A825", lw=0.9, label="D")
            axk.plot(x, jv, color="#8E24AA", lw=0.9, label="J")
            axk.axhline(80, color="#B0BEC5", lw=0.5, ls="--")
            axk.axhline(20, color="#B0BEC5", lw=0.5, ls="--")
            axk.set_ylabel("KDJ", fontsize=7)
            axk.legend(loc="upper left", fontsize=6, ncol=3)
            axk.grid(alpha=0.2)

            step = max(1, n // 8)
            ticks = list(range(0, n, step))
            axk.set_xticks(ticks)
            if dates:
                axk.set_xticklabels([dates[i][5:] for i in ticks],
                                    fontsize=6, rotation=30)
            else:
                axk.set_xticklabels([str(i) for i in ticks], fontsize=6)
            for a in (ax, axv, axm):
                a.set_xticks([])
            for a in (ax, axv, axm, axk):
                a.tick_params(labelsize=7)

            canvas = FigureCanvasTkAgg(fig, master=self.chart_body)
            canvas.draw()
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        except Exception as e:
            print(f"[大基金] 绘图失败 {code}: {e}", flush=True)
            tk.Label(self.chart_body, text=f"❌ 绘图失败：{e}", bg="white",
                     fg="#C62828", font=("", 9), wraplength=560,
                     justify="left").pack(expand=True)
        # 同步其它 Tab：K线 / ENE / 融资 / 生态位 / 高频参与度 / 资讯
        try:
            if getattr(self, "extra", None):
                rows = [{
                    "day": str(df.iloc[i].get("date"))[:10],
                    "open": float(df.iloc[i]["open"]),
                    "high": float(df.iloc[i]["high"]),
                    "low": float(df.iloc[i]["low"]),
                    "close": float(df.iloc[i]["close"]),
                    "volume": float(df.iloc[i].get("volume", 0) or 0),
                } for i in range(len(df))]
                self.extra.load(code, name, rows)
        except Exception as e:
            print(f"[大基金] 附加 Tab 渲染失败 {code}: {e}", flush=True)

    # ── AI ──
    def _ai_analyze(self):
        g = self._group
        if not g:
            return
        lines = []
        for name, code in g["stocks"]:
            st = self._stats.get(code) or {}
            lines.append(
                f"- {name}({code}): 近5日{st.get('pct5', 0):+.1f}%、"
                f"近20日{st.get('pct20', 0):+.1f}%、量比{st.get('vol_ratio', 0):.2f}、"
                f"主力净流入{st.get('main', 0) or 0:+.2f}亿、"
                f"大单净流入{st.get('dd', 0) or 0:+.2f}亿")
        prompt = f"""你是 A 股资金面研究员。以下是「{g['name']}」（{g['cat']}）方向的持股与当日资金数据：
{g['note']}

{chr(10).join(lines)}

请输出 Markdown（每条用 emoji 开头）：
1. 资金异动结论：哪些个股出现主力/大单异常流入或流出，量比是否异常放大；
2. 方向强度：该基金/政策方向当前是「主线级 / 支线题材 / 个股行情」，给出理由；
3. 龙头/中军/跟风：按资金与量价排序，标注角色与理由（附代码）；
4. 持续性判断：3~5 个交易日内的观察指标（量能、净流入连续性、板块扩散）；
5. 风险提示：高位放量滞涨、机构兑现、政策不及预期。

要求：只基于上述数据推理，缺失信息写“需核实”，不要编造。"""
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n⏳ AI 正在分析…\n", "muted")
        self.note.see("end")
        self.note.config(state=tk.DISABLED)

        def worker():
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                res = _call_ai_safe_vv(prompt)
            except Exception as e:
                res = f"❌ AI 调用失败：{e}"
            self._q.put(lambda: self._show_ai(res))

        threading.Thread(target=worker, daemon=True).start()

    def _show_ai(self, text):
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n" + (text or "（AI 无有效返回）") + "\n")
        self.note.see("end")
        self.note.config(state=tk.DISABLED)

    # ── 最大化 ──
    def _open_maximized(self):
        try:
            win = tk.Toplevel(self.root)
            win.title("🏛 大基金 — DEEPSEA")
            sw = win.winfo_screenwidth()
            sh = win.winfo_screenheight()
            win.geometry(f"{sw}x{sh - 40}+0+0")
            BigFundTab(win, win, app=self.app)
            win.lift()
        except Exception as e:
            print(f"[大基金] 最大化失败: {e}", flush=True)


def build_bigfund_tab(parent, root, app=None):
    return BigFundTab(parent, root, app)


def open_bigfund_stock_dialog(parent, code: str, name: str = ""):
    """妖股/主线双击标签: 展示该股所属基金/政策方向 + 一目均衡图"""
    gs = groups_holding(code, name)
    win = tk.Toplevel(parent)
    win.title(f"🏛 大基金 · {name or ''}({code})")
    win.geometry("760x520")
    win.configure(bg="#F5F7FA")
    top = tk.Frame(win, bg="#4A148C", height=38)
    top.pack(fill=tk.X)
    top.pack_propagate(False)
    tk.Label(top, text=f"🏛 {name or code} ({code}) · 持股方与资金方向",
             bg="#4A148C", fg="white", font=("", 12, "bold")).pack(
        side=tk.LEFT, padx=10)
    box = tk.Frame(win, bg="white")
    box.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    if not gs:
        tk.Label(box, text="未命中大基金/机构/牛散/政策知识库", bg="white",
                 fg="#78909C", font=("", 11)).pack(pady=20)
        return win
    for g in gs:
        tk.Label(box, text=f"{g['name']}（{g['cat']}）", bg="#F3E5F5",
                 fg=_CAT_COLORS.get(g["cat"], "#4A148C"),
                 font=("", 11, "bold"), anchor="w").pack(fill=tk.X,
                                                         pady=(6, 0))
        tk.Label(box, text=f"{g['note']}\n持股：" +
                          "、".join(f"{n}({c})" for n, c in g["stocks"]),
                 bg="white", fg="#455A64", font=("", 10),
                 justify="left", anchor="w").pack(fill=tk.X, padx=10)

    def _chart():
        peers = [(n, c) for n, c in gs[0]["stocks"] if c]
        try:
            from ui.tab_finance_calendar import open_kline_dialog
            open_kline_dialog(win, code, name,
                              peers=peers, subtitle=gs[0]["name"])
        except Exception as e:
            print(f"[大基金] 打开K线失败: {e}", flush=True)

    tk.Button(win, text="📈 打开一目均衡图（带附图指标）", bg="#1565C0",
              fg="white", font=("", 11, "bold"), relief=tk.FLAT,
              command=_chart).pack(pady=8)
    return win