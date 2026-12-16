# -*- coding: utf-8 -*-
"""🏭 板块 K 线窗口 —— 左边成分股列表，右边 K 线联动

入口：板块轮动「🏭 行业实况」表双击某行业。
     · 右侧默认显示「等权合成板块指数」（成分股归一后等权平均，真实日线合成）
     · 左表单点某只股票 → 右侧切换为该股 K 线（红涨绿跌 + MA5/10/20/60 + 成交量）
     · 左表双击某只股票 → 弹出该股票的独立 K 线窗口
数据：新浪行业成分（真实）+ 新浪/腾讯日线（fetch_kline）
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor

BG = "#FFFFFF"
CARD = "#F5F7FA"
RED = "#D32F2F"
GREEN = "#2E7D32"


def _sym(code):
    c = str(code)
    if c.startswith("sh") or c.startswith("sz"):
        return c
    return ("sh" if c[0] in "65012" else "sz") + c


def _ma(vals, n):
    out, s = [], 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def _fetch_rows(symbol, days=160):
    try:
        from quant.live_sources import fetch_kline
    except ImportError:
        from src.quant.live_sources import fetch_kline
    try:
        return fetch_kline(_sym(symbol), 240, days) or []
    except Exception:
        return []


class SectorKLine:
    def __init__(self, master, code, name, app=None, focus=None, members=None):
        self.app = app
        self.code = code
        self.name = name
        self.focus_sym = focus
        self.pre_members = members
        self.win = tk.Toplevel(master)
        self.win.title(f"{name} · 板块K线（左边选股，右边联动）")
        self.win.geometry("1240x780+60+40")
        self.win.configure(bg=BG)
        self._build()
        self.win.after(100, self._load_constituents)
        self.win.after(600, self._load_sector_options)

    # ---------- UI ----------
    def _build(self):
        head = tk.Frame(self.win, bg="#0D47A1")
        head.pack(fill="x")
        self.lb_head = tk.Label(head, text=f"🏭 {self.name}", bg="#0D47A1", fg="white",
                                font=("", 14, "bold"))
        self.lb_head.pack(side="left", padx=10, pady=6)
        self.lb_info = tk.Label(head, text="统计窗口快速浏览：单击看单股，双击开独立K线",
                                bg="#0D47A1", fg="#BBDEFB", font=("", 9))
        self.lb_info.pack(side="right", padx=10)

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)

        left = tk.Frame(body, bg=CARD, width=340)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.nb_left = ttk.Notebook(left)
        self.nb_left.pack(fill="both", expand=True)

        # ① 板块成分股（顶部可选板块）
        t1 = tk.Frame(self.nb_left, bg=CARD)
        self.nb_left.add(t1, text="🏭 成分股")
        sbar = tk.Frame(t1, bg=CARD)
        sbar.pack(fill="x", padx=4, pady=(4, 0))
        tk.Label(sbar, text="板块", bg=CARD, fg="#546E7A",
                 font=("", 9)).pack(side="left")
        self.sv_sector = tk.StringVar(value=self.name)
        self.cb_sector = ttk.Combobox(sbar, textvariable=self.sv_sector,
                                      state="readonly", width=16, font=("", 10))
        self.cb_sector.pack(side="left", padx=4, fill="x", expand=True)
        self.cb_sector.bind("<<ComboboxSelected>>", self._on_sector_change)
        tf1 = tk.Frame(t1, bg=CARD)
        tf1.pack(fill="both", expand=True)
        cols = ("name", "pct", "amt")
        self.tv = ttk.Treeview(tf1, columns=cols, show="headings", height=32)
        for c, t, w in (("name", "成分股", 150), ("pct", "涨跌%", 66), ("amt", "成交额亿", 74)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        sb = ttk.Scrollbar(tf1, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        sb.pack(side="right", fill="y", pady=4)
        self.tv.tag_configure("up", foreground=RED)
        self.tv.tag_configure("dn", foreground=GREEN)
        self.tv.bind("<<TreeviewSelect>>", self._on_pick)
        self.tv.bind("<Double-1>", self._on_double)

        # ②-⑤ 持股 / 大基金 / 妖股 / 主线（每个 Tab 都是个股列表，点击联动右侧）
        self.tv_hold = self._make_stock_tab("💼 持股", self._load_hold_pool)
        self.tv_big = self._make_stock_tab("🏛 大基金", self._load_bigfund_pool)
        self.tv_yg = self._make_stock_tab("🐉 妖股", lambda: self._load_archive_pool("妖股"))
        self.tv_ml = self._make_stock_tab("🧭 主线", lambda: self._load_archive_pool("主线"))

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.nb_right = ttk.Notebook(right)
        self.nb_right.pack(fill="both", expand=True)
        tab_k = tk.Frame(self.nb_right, bg=BG)
        self.nb_right.add(tab_k, text="📈 K线")
        self.chart = tk.Frame(tab_k, bg=BG)
        self.chart.pack(fill="both", expand=True)
        try:
            try:
                from ui.sector_stock_tabs import ExtraTabs
            except ImportError:
                from src.ui.sector_stock_tabs import ExtraTabs
            self.extra = ExtraTabs(self.nb_right, app=self.app)
        except Exception as e:
            self.extra = None
            print(f"[板块窗口] 附加 Tab 构建失败: {e}", flush=True)

        self.status = tk.Label(self.win, text="加载中…", bg="#ECEFF1", fg="#45564A",
                               anchor="w", font=("", 9))
        self.status.pack(fill="x", side="bottom")

    # ---------- 左侧其它 Tab：持股 / 大基金 / 妖股 / 主线 ----------
    def _make_stock_tab(self, title, loader):
        fr = tk.Frame(self.nb_left, bg=CARD)
        self.nb_left.add(fr, text=title)
        tv = ttk.Treeview(fr, columns=("n", "c"), show="headings", height=30)
        tv.heading("n", text="名称")
        tv.heading("c", text="代码")
        tv.column("n", width=180, anchor="w")
        tv.column("c", width=80, anchor="center")
        sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        sb.pack(side="right", fill="y", pady=4)
        tv.bind("<<TreeviewSelect>>", lambda _e, t=tv: self._on_pool_pick(t))

        def _fill():
            try:
                picks = loader() or []
            except Exception:
                picks = []
            tv.delete(*tv.get_children())
            if not picks:
                tv.insert("", "end", iid=f"{title}:empty",
                          values=(f"{title[2:]} 暂无名单", "-"))
                return
            for code, name in picks:
                c = str(code).zfill(6)
                tv.insert("", "end", iid=f"{title}:{c}", values=(name or c, c))

        self.win.after(400, _fill)
        return tv

    def _load_hold_pool(self):
        try:
            try:
                from ui.hf_participation import _load_holdings
            except ImportError:
                from src.ui.hf_participation import _load_holdings
            return _load_holdings(self.app)
        except Exception:
            return []

    def _load_bigfund_pool(self):
        try:
            try:
                from ui.tab_bigfund import GROUPS
            except ImportError:
                from src.ui.tab_bigfund import GROUPS
        except Exception:
            return []
        out, seen = [], set()
        for g in GROUPS:
            for nm, code in (g.get("stocks") or []):
                c = str(code).zfill(6)
                if len(c) == 6 and c.isdigit() and c not in seen:
                    seen.add(c)
                    out.append((c, nm))
        return out

    def _load_archive_pool(self, key):
        try:
            try:
                from ui.hf_participation import _load_archive
            except ImportError:
                from src.ui.hf_participation import _load_archive
            items = _load_archive(key) or []
        except Exception:
            return []
        out, seen = [], set()
        for it in items:
            c = str(it.get("code") or "").zfill(6)
            if len(c) == 6 and c.isdigit() and c not in seen:
                seen.add(c)
                out.append((c, str(it.get("name") or c)))
        return out

    def _on_pool_pick(self, tv):
        sel = tv.selection()
        if not sel:
            return
        code = str(sel[0]).split(":")[-1]
        name = str(tv.item(sel[0], "values")[0])
        if len(code) != 6:
            return
        self.show_symbol(("sh" if code[0] in "65012" else "sz") + code, name)

    def show_symbol(self, sym, name=""):
        """显示任意个股（不在成分股表里时直接取数画图）"""
        self.focus_sym = sym
        try:
            if self.tv.exists(sym):
                self.tv.selection_set(sym)
                self.tv.see(sym)
                return
        except Exception:
            pass

        def _job():
            rows = _fetch_rows(sym, 160)
            self.win.after(0, lambda: self._paint_stock(sym, name or sym, rows))

        threading.Thread(target=_job, daemon=True).start()

    # ---------- 板块选择 ----------
    def _load_sector_options(self):
        def _job():
            try:
                try:
                    from ui.tab_flow_race import fetch_sina_industries
                except ImportError:
                    from src.ui.tab_flow_race import fetch_sina_industries
                inds = fetch_sina_industries() or []
            except Exception:
                inds = []

            def _apply():
                mp = {}
                for x in inds:
                    if x.get("name") and x.get("code"):
                        mp[str(x["name"])] = str(x["code"])
                self._sectors = mp
                names = list(mp.keys())
                if names:
                    self.cb_sector.configure(values=names)
                    if self.name not in mp:
                        self.sv_sector.set(self.name)

            try:
                self.win.after(0, _apply)
            except Exception:
                pass

        threading.Thread(target=_job, daemon=True).start()

    def _on_sector_change(self, _e=None):
        nm = self.sv_sector.get()
        code = (getattr(self, "_sectors", {}) or {}).get(nm)
        if not code:
            return
        self.code, self.name = code, nm
        self.pre_members = None
        self.focus_sym = None
        try:
            self.lb_head.configure(text=f"🏭 {nm}")
            self.win.title(f"{nm} · 板块K线（左边选股，右边联动）")
        except Exception:
            pass
        self.members = []
        self.tv.delete(*self.tv.get_children())
        self.status.configure(text=f"正在加载 {nm} 成分股…")
        self._load_constituents()

    # ---------- 数据 ----------
    def _load_constituents(self):
        if self.pre_members:
            # 外部（板块轮动成分股面板）已带数据，直接用，避免重复取数
            self._render_constituents(list(self.pre_members))
            return

        def _job():
            try:
                try:
                    from ui.tab_flow_race import fetch_industry_constituents
                except ImportError:
                    from src.ui.tab_flow_race import fetch_industry_constituents
                rows = fetch_industry_constituents(self.code, num=200)
            except Exception:
                rows = []
            self.win.after(0, lambda: self._render_constituents(rows))
        threading.Thread(target=_job, daemon=True).start()

    def _render_constituents(self, rows):
        self.members = rows
        self.tv.delete(*self.tv.get_children())
        for r in rows:
            amt = r["amt"] if "amt" in r else (r.get("amount") or 0) / 1e8
            self.tv.insert("", "end", iid=r["symbol"], values=(
                f"{r['name']} {r['code']}", f"{r['pct']:+.2f}",
                f"{amt:.1f}"),
                tags=("up" if r["pct"] >= 0 else "dn",))
        self.status.configure(text=f"✅ {self.name}：{len(rows)} 只成分股（真实行情）")
        if self.focus_sym:
            # 带焦点打开时直接显示该股 K 线，不再覆盖为板块等权指数
            self.status.configure(text=f"✅ {self.name}：{len(rows)} 只成分股｜正在加载所选个股 K 线…")
        else:
            self._draw_sector_index()
        if self.focus_sym:
            try:
                if self.tv.exists(self.focus_sym):
                    self.tv.selection_set(self.focus_sym)
                    self.tv.see(self.focus_sym)
            except Exception:
                pass

    def focus(self, symbol, name=""):
        """外部联动：选中并显示某只成分股"""
        self.focus_sym = symbol
        try:
            if self.tv.exists(symbol):
                self.tv.selection_set(symbol)
                self.tv.see(symbol)
                return
        except Exception:
            pass
        self._on_pick()

    # ---------- 板块等权合成指数 ----------
    def _draw_sector_index(self):
        top = [r for r in (getattr(self, "members", []) or [])][:28]

        def _job():
            series = {}
            with ThreadPoolExecutor(max_workers=8) as ex:
                for r, rows in zip(top, ex.map(lambda x: _fetch_rows(x["symbol"]), top)):
                    if len(rows) >= 30:
                        series[r["symbol"]] = rows
            if not series:
                self.win.after(0, lambda: self.status.configure(
                    text="❌ 成分股日线取数失败，可单击左侧个股查看单股K线"))
                return
            # 以最短长度对齐
            n = min(len(v) for v in series.values())
            n = min(n, 120)
            dates = [str(series[list(series)[0]][-n + i]["day"])[:10] for i in range(n)]
            idx, vol = [], []
            for i in range(n):
                acc = 0.0
                vsum = 0.0
                for rows in series.values():
                    seg = rows[-n:]
                    base = float(seg[0]["close"]) or 1.0
                    acc += float(seg[i]["close"]) / base
                    vsum += float(seg[i].get("volume") or 0)
                idx.append(acc / len(series) * 100)
                vol.append(vsum / 1e8)
            self.win.after(0, lambda: self._paint_index(dates, idx, vol))

        threading.Thread(target=_job, daemon=True).start()
        self.status.configure(text=f"正在合成 {self.name} 等权指数（{len(top)} 只成分股）…")

    def _paint_index(self, dates, idx, vol):
        fig, ax1, ax2 = self._new_fig()
        ax1.plot(range(len(idx)), idx, color="#1565C0", lw=1.6, label="等权指数")
        for n, col in ((20, "#EF6C00"), (60, "#6A1B9A")):
            ma = _ma(idx, n)
            ax1.plot(range(len(ma)), [v if v else float("nan") for v in ma],
                     color=col, lw=1.1, label=f"MA{n}")
        ax1.set_title(f"{self.name} · 等权合成板块指数（成分股归一平均）", fontsize=11, loc="left")
        ax1.legend(loc="lower left", fontsize=8, frameon=False, ncol=4)
        ax1.grid(alpha=0.25, linestyle=":")
        ax2.bar(range(len(vol)), vol, color="#90A4AE", width=0.7)
        ax2.set_ylabel("成交量(亿)", fontsize=8)
        self._set_xticks(ax2, dates)
        self.canvas.draw_idle()
        self.status.configure(text=f"✅ {self.name} 等权指数 · {len(dates)} 个交易日"
                                   f"（{dates[0]} ~ {dates[-1]}）｜单击左侧个股看单股K线")

    # ---------- 单股 ----------
    def _on_pick(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        sym = sel[0]
        rec = next((r for r in (self.members or []) if r["symbol"] == sym), None)
        name = rec["name"] if rec else sym
        self.status.configure(text=f"正在加载 {name} K线…")

        def _job():
            rows = _fetch_rows(sym, 160)
            self.win.after(0, lambda: self._paint_stock(sym, name, rows))
        threading.Thread(target=_job, daemon=True).start()

    def _paint_stock(self, sym, name, rows):
        if not rows or len(rows) < 5:
            self.status.configure(text=f"❌ {name} 日线取数失败")
            return
        rows = rows[-120:]
        fig, ax1, ax2 = self._new_fig()
        cl = [float(r["close"]) for r in rows]
        for i, r in enumerate(rows):
            o, c = float(r["open"]), float(r["close"])
            h, l = float(r["high"]), float(r["low"])
            col = RED if c >= o else GREEN
            ax1.plot([i, i], [l, h], color=col, lw=0.7)
            ax1.add_patch(__import__("matplotlib").patches.Rectangle(
                (i - 0.32, min(o, c)), 0.64, max(abs(c - o), 1e-6 * c),
                color=col, lw=0))
        for n, col in ((5, "#616161"), (10, "#1565C0"),
                       (20, "#EF6C00"), (60, "#6A1B9A")):
            ma = _ma(cl, n)
            ax1.plot(range(len(ma)), [v if v else float("nan") for v in ma],
                     lw=1.0, color=col, label=f"MA{n}")
        # ENE(25,6,6) 轨道：与「📐 ENE 轨道交易工作台」同口径
        mid = _ma(cl, 25)
        up = [(m * 1.06 if m else None) for m in mid]
        dn = [(m * 0.94 if m else None) for m in mid]
        ax1.plot(range(len(up)), [v if v else float("nan") for v in up],
                 color="#AD1457", lw=1.1, ls="--", label="ENE上轨")
        ax1.plot(range(len(mid)), [v if v else float("nan") for v in mid],
                 color="#FFA726", lw=1.1, label="ENE中轨")
        ax1.plot(range(len(dn)), [v if v else float("nan") for v in dn],
                 color="#6A1B9A", lw=1.1, ls=":", label="ENE下轨")
        ax1.set_title(f"{name} {sym} · 日K + ENE(25,6,6)", fontsize=11, loc="left")
        ax1.legend(loc="lower left", fontsize=8, frameon=False, ncol=4)
        ax1.grid(alpha=0.25, linestyle=":")
        dates = [str(r["day"])[:10] for r in rows]
        vols = [float(r.get("volume") or 0) / 1e8 for r in rows]
        cols = [RED if float(r["close"]) >= float(r["open"]) else GREEN for r in rows]
        ax2.bar(range(len(vols)), vols, color=cols, width=0.7)
        ax2.set_ylabel("成交量(亿)", fontsize=8)
        self._set_xticks(ax2, dates)
        self.canvas.draw_idle()
        last = cl[-1]
        chg = (last / cl[-2] - 1) * 100 if len(cl) > 1 else 0
        e_up, e_dn, e_mid = up[-1], dn[-1], mid[-1]
        pos = "数据不足"
        if e_up and e_dn and e_mid:
            if last < e_dn:
                pos = f"跌破 ENE 下轨 {e_dn:.2f}（超跌观察）"
            elif last <= e_dn * 1.01:
                pos = f"贴 ENE 下轨 {e_dn:.2f}（观察买点）"
            elif last >= e_up * 1.02:
                pos = f"远高于 ENE 上轨 {e_up:.2f}（强势/过热）"
            elif last >= e_up * 0.99:
                pos = f"贴 ENE 上轨 {e_up:.2f}（观察卖点）"
            else:
                pos = f"ENE 中轨 {e_mid:.2f} 附近（轨道内运行）"
        self.status.configure(text=f"✅ {name}（{sym}）最新 {last:.2f}  {chg:+.2f}%｜{pos}"
                                   f"｜单击左侧其他成分股可联动")
        # 右侧附加 Tab：融资 / 一目均衡 / 生态位 / 资讯
        try:
            if getattr(self, "extra", None):
                self.extra.load(sym, name, rows)
        except Exception as e:
            print(f"[板块窗口] 附加 Tab 渲染失败: {e}", flush=True)

    def _on_double(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        sym = sel[0]
        rec = next((r for r in (self.members or []) if r["symbol"] == sym), None)
        show_stock_kline(self.win, sym, rec["name"] if rec else sym, app=self.app)

    # ---------- 画布工具 ----------
    def _new_fig(self):
        for w in self.chart.winfo_children():
            w.destroy()
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        matplotlib.rcParams["font.sans-serif"] = ["PingFang SC", "STHeiti", "Heiti TC"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        fig = Figure(figsize=(8.6, 6.4), dpi=120, facecolor=BG)
        gs = fig.add_gridspec(2, 1, height_ratios=[3.2, 1], hspace=0.12,
                              left=0.07, right=0.98, top=0.94, bottom=0.08)
        ax1 = fig.add_subplot(gs[0])
        ax2 = fig.add_subplot(gs[1], sharex=ax1)
        for ax in (ax1, ax2):
            ax.set_facecolor("#FFFFFF")
            for sp in ax.spines.values():
                sp.set_color("#CFD8DC")
        canvas = FigureCanvasTkAgg(fig, master=self.chart)
        canvas.get_tk_widget().pack(fill="both", expand=True)
        self.fig, self.ax1, self.ax2, self.canvas = fig, ax1, ax2, canvas
        return fig, ax1, ax2

    @staticmethod
    def _set_xticks(ax, dates):
        step = max(1, len(dates) // 8)
        ax.set_xticks(range(0, len(dates), step))
        ax.set_xticklabels([dates[i][5:] for i in range(0, len(dates), step)],
                           fontsize=7, rotation=0)


def show_sector_kline(master, code, name, app=None, focus=None, members=None):
    return SectorKLine(master, code, name, app=app, focus=focus, members=members)


def show_stock_kline(master, symbol, name, app=None):
    """独立个股 K 线窗口（板块窗口里双击成分股时调用）"""
    win = tk.Toplevel(master)
    win.title(f"{name} {symbol} · 日K")
    win.geometry("1000x680+120+80")
    win.configure(bg=BG)
    holder = tk.Frame(win, bg=BG)
    holder.pack(fill="both", expand=True)
    st = tk.Label(win, text="加载中…", bg="#ECEFF1", fg="#45564A", anchor="w", font=("", 9))
    st.pack(fill="x", side="bottom")

    helper = SectorKLine.__new__(SectorKLine)
    helper.chart = holder
    helper.status = st

    def _job():
        rows = _fetch_rows(symbol, 160)
        def _paint():
            if not rows or len(rows) < 5:
                st.configure(text="❌ 日线取数失败")
                return
            helper._paint_stock(symbol, name, rows)
            st.configure(text=f"✅ {name} {symbol} 日K（红涨绿跌）")
        win.after(0, _paint)

    threading.Thread(target=_job, daemon=True).start()
    return win
