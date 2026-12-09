# -*- coding: utf-8 -*-
"""💰 资金流 Tab — 南向 / 主力净流入 / 成交额活跃

数据源(失败自动降级):
- 同花顺个股即时资金流(净额/成交额/换手)
- 东财沪深港通历史(南向资金，北向已停止披露)
- 本地资讯分析库(利好/利空)用于原因补充
"""
from __future__ import annotations

import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from data.db import DB_PATH

CACHE = {"net": [], "amt": [], "north": None, "margin": {},
         "top_codes": set()}


def moneyflow_tags(code: str) -> str:
    try:
        return "💰资金流" if str(code) in CACHE.get("top_codes", set()) else ""
    except Exception:
        return ""


def _num(s) -> float:
    s = str(s).strip()
    try:
        if s.endswith("亿"):
            return float(s[:-1])
        if s.endswith("万"):
            return float(s[:-1]) / 1e4
        # 无单位时同花顺返回的是"元"
        return float(s) / 1e8
    except Exception:
        return 0.0


def _news_titles() -> list:
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            "SELECT title FROM yaogu_news_analysis ORDER BY id DESC LIMIT 200"
        ).fetchall()
        conn.close()
        return [r[0] for r in rows if r and r[0]]
    except Exception:
        return []


def _reason(name: str, pct: float, turn: float, net: float,
            titles: list) -> str:
    hits = [t for t in titles if name and name in t]
    if hits:
        return f"📰 {hits[0][:38]}"
    parts = []
    if pct >= 9.8:
        parts.append("涨停/接近涨停")
    elif pct > 5:
        parts.append("强势拉升")
    if turn >= 15:
        parts.append("高换手")
    if net > 2:
        parts.append("大额净流入")
    if not parts:
        parts.append("成交活跃")
    return "、".join(parts)


def load_data() -> dict:
    import akshare as ak
    out = {"err": None, "net": [], "amt": [], "north": []}
    titles = _news_titles()
    try:
        flow = ak.stock_fund_flow_individual(symbol="即时")
        flow = flow.copy()
        flow["净额亿"] = flow["净额"].map(_num)
        flow["成交额亿"] = flow["成交额"].map(_num)
        flow["涨跌幅n"] = flow["涨跌幅"].astype(str).str.replace(
            "%", "", regex=False).astype(float)
        flow["换手n"] = flow["换手率"].astype(str).str.replace(
            "%", "", regex=False).astype(float)
        net = flow.sort_values("净额亿", ascending=False).head(10)
        amt = flow.sort_values("成交额亿", ascending=False).head(10)
        for _, r in net.iterrows():
            out["net"].append({
                "code": str(r["股票代码"]), "name": str(r["股票简称"]),
                "pct": float(r["涨跌幅n"]), "turn": float(r["换手n"]),
                "net": float(r["净额亿"]), "amt": float(r["成交额亿"]),
                "reason": _reason(str(r["股票简称"]), float(r["涨跌幅n"]),
                                  float(r["换手n"]), float(r["净额亿"]),
                                  titles)})
        for _, r in amt.iterrows():
            out["amt"].append({
                "code": str(r["股票代码"]), "name": str(r["股票简称"]),
                "pct": float(r["涨跌幅n"]), "turn": float(r["换手n"]),
                "net": float(r["净额亿"]), "amt": float(r["成交额亿"]),
                "reason": _reason(str(r["股票简称"]), float(r["涨跌幅n"]),
                                  float(r["换手n"]), 0.0, titles)})
    except Exception as e:
        out["err"] = f"个股资金流获取失败: {e}"
    # 北向资金自 2024-08 起停止披露买入/卖出成交额，改用南向资金净买额
    try:
        south = ak.stock_hsgt_hist_em(symbol="南向资金").tail(20)
        vals = []
        for _, r in south.iterrows():
            try:
                v = float(r.get("当日成交净买额"))
                if v != v:
                    v = 0.0
            except Exception:
                v = 0.0
            vals.append((str(r["日期"])[:10], round(v, 1)))
        out["north"] = vals
    except Exception as e:
        out.setdefault("warn", []).append(f"南向资金: {e}")
    # 两融余额（沪市，作为杠杆/新进资金观察）
    try:
        import datetime as _dt
        _end = _dt.date.today()
        _start = _end - _dt.timedelta(days=20)
        mg = ak.stock_margin_sse(
            start_date=_start.strftime("%Y%m%d"),
            end_date=_end.strftime("%Y%m%d"))
        mg = mg.sort_values("信用交易日期")
        bal = float(mg["融资余额"].iloc[-1]) / 1e8
        bal5 = float(mg["融资余额"].iloc[0]) / 1e8
        out["margin"] = {
            "date": str(mg["信用交易日期"].iloc[-1]),
            "bal": round(bal, 1), "chg5": round(bal - bal5, 1),
        }
    except Exception as e:
        out.setdefault("warn", []).append(f"两融余额: {e}")
    return out


class MoneyFlowTab:
    def __init__(self, parent, root, app=None):
        self.parent = parent
        self.root = root
        self.app = app
        self._q = queue.Queue()
        self._busy = False
        self._peers = []
        self._build_ui()
        self.refresh()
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
                    print(f"[资金流] 回调异常: {e}", flush=True)
        except queue.Empty:
            pass
        try:
            self.root.after(180, self._poll)
        except Exception:
            pass

    def _build_ui(self):
        wrap = tk.Frame(self.parent, bg="#F5F7FA")
        wrap.pack(fill=tk.BOTH, expand=True)
        self.wrap = wrap
        top = tk.Frame(wrap, bg="#00695C", height=40)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Label(top, text="💰 资金流 · 南向 / 净流入 / 量能",
                 bg="#00695C", fg="white",
                 font=("", 15, "bold")).pack(side=tk.LEFT, padx=10)
        tk.Button(top, text="🔍 放大", bg="#00897B", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._open_maximized).pack(side=tk.RIGHT, padx=6,
                                                     pady=6)
        tk.Button(top, text="🤖 AI归因", bg="#EF6C00", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._ai).pack(side=tk.RIGHT, padx=4, pady=6)
        tk.Button(top, text="🔄 刷新", bg="#2E7D32", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self.refresh).pack(side=tk.RIGHT, padx=4, pady=6)
        from ui.font_tools import make_font_bar
        make_font_bar(top, wrap, bg="#00695C", fg="white",
                      default_text="字调 +3",
                      on_change=self._redraw_cached)
        tk.Button(top, text="❓ 说明", bg="#455A64", fg="white",
                  font=("", 11, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._help).pack(side=tk.RIGHT, padx=4, pady=6)

        self.cards = tk.Frame(wrap, bg="white")
        self.cards.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.card_vars = {}
        for i, (k, t) in enumerate((("north", "南向净买额(最新)"),
                                    ("north5", "南向近5日净买"),
                                    ("margin", "融资余额(沪)"),
                                    ("margin5", "融资余额20日变化"),
                                    ("net_sum", "前十净流入合计"),
                                    ("amt_sum", "前十成交额合计"))):
            box = tk.Frame(self.cards, bg="#E0F2F1", bd=0)
            box.grid(row=0, column=i, sticky="nsew", padx=3, pady=3)
            tk.Label(box, text=t, bg="#E0F2F1", fg="#00695C",
                     font=("", 12)).pack()
            v = tk.StringVar(value="—")
            tk.Label(box, textvariable=v, bg="#E0F2F1", fg="#004D40",
                     font=("", 15, "bold")).pack()
            self.card_vars[k] = v
            self.cards.columnconfigure(i, weight=1)

        mid = tk.PanedWindow(wrap, orient=tk.VERTICAL, sashwidth=5,
                             bg="#90A4AE")
        mid.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

        chart_box = tk.Frame(mid, bg="white")
        chart_box.pack(fill=tk.BOTH, expand=True)
        self.chart_box = chart_box
        mid.add(chart_box, minsize=180)

        nb = ttk.Notebook(mid)
        mid.add(nb, minsize=220)
        self.nb = nb
        cols = ("name", "code", "pct", "turn", "net", "amt", "reason")
        heads = ("名称", "代码", "涨跌幅", "换手", "净额(亿)", "成交额(亿)",
                 "原因 / 相关新闻")
        widths = (90, 64, 70, 64, 80, 90, 330)
        self.trees = {}
        st = ttk.Style()
        st.configure("MF.Treeview", font=("PingFang SC", 13), rowheight=34)
        st.configure("MF.Treeview.Heading",
                     font=("PingFang SC", 13, "bold"))
        for key, title in (("net", "💵 净流入前10"),
                           ("amt", "📊 成交额(净量)前10")):
            f = ttk.Frame(nb)
            nb.add(f, text=title)
            tv = ttk.Treeview(f, columns=cols, show="headings",
                              style="MF.Treeview")
            for c, h, w in zip(cols, heads, widths):
                tv.heading(c, text=h)
                tv.column(c, width=w,
                          anchor="w" if c == "reason" else "center")
            tv.tag_configure("up", foreground="#C62828")
            tv.tag_configure("hot", foreground="#B71C1C")
            vs = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
            tv.configure(yscrollcommand=vs.set)
            tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vs.pack(side=tk.RIGHT, fill=tk.Y)
            tv.bind("<Double-1>", self._dbl)
            self.trees[key] = tv

        self.note = tk.Text(wrap, wrap=tk.WORD, height=5,
                            font=("PingFang SC", 13), bg="#FFFDF7",
                            fg="#37474F")
        self.note.pack(fill=tk.X, padx=6, pady=(0, 4))
        self.note.tag_configure("muted", foreground="#78909C")
        self.note.insert("end", "双击个股 → 一目均衡图（带附图指标）；"
                                "净流入/成交额为同花顺即时数据。", "muted")
        self.note.config(state=tk.DISABLED)

    def refresh(self):
        if self._busy:
            return
        self._busy = True
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n⏳ 正在拉取资金流数据…\n", "muted")
        self.note.see("end")
        self.note.config(state=tk.DISABLED)

        def worker():
            res = load_data()
            self._q.put(lambda: self._apply(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, res):
        self._busy = False
        self._last_res = res
        net, amt = res.get("net") or [], res.get("amt") or []
        north = res.get("north") or []
        if north:
            self.card_vars["north"].set(f"{north[-1][1]:+.1f}亿")
            self.card_vars["north5"].set(f"{sum(v for _d, v in north[-5:]):+.1f}亿")
        if net:
            self.card_vars["net_sum"].set(f"{sum(r['net'] for r in net):+.1f}亿")
        if amt:
            self.card_vars["amt_sum"].set(f"{sum(r['amt'] for r in amt):.0f}亿")
        mg = res.get("margin") or {}
        if mg:
            self.card_vars["margin"].set(f"{mg['bal']:.0f}亿")
            self.card_vars["margin5"].set(f"{mg['chg5']:+.0f}亿")

        top_codes = set()
        for key, rows in (("net", net), ("amt", amt)):
            tv = self.trees[key]
            tv.delete(*tv.get_children())
            for i, r in enumerate(rows):
                top_codes.add(r["code"])
                tv.insert("", "end", iid=f"{key}{i}{r['code']}", values=(
                    r["name"], r["code"], f"{r['pct']:+.2f}%",
                    f"{r['turn']:.1f}%", f"{r['net']:+.2f}",
                    f"{r['amt']:.1f}", r["reason"]),
                    tags=("hot",) if r["pct"] >= 7 else ("up",))
        CACHE["net"], CACHE["amt"] = net, amt
        CACHE["north"] = north
        CACHE["margin"] = res.get("margin") or {}
        CACHE["top_codes"] = top_codes

        self._draw_chart(north, net)
        self.note.config(state=tk.NORMAL)
        self.note.delete("1.0", "end")
        if res.get("err"):
            self.note.insert("end", f"⚠ {res['err']}\n", "muted")
        if res.get("warn"):
            self.note.insert("end", "⚠ " + "；".join(res["warn"]) + "\n",
                             "muted")
        if north:
            self.note.insert(
                "end", f"📈 南向近5日累计 {sum(v for _d, v in north[-5:]):+.1f} 亿；"
                       f"最近交易日 {north[-1][0]} {north[-1][1]:+.1f} 亿。"
                       "（北向资金自 2024-08 起停止披露买卖成交额，"
                       "此处以南向净买额替代观察跨境资金）\n")
        mg = res.get("margin") or {}
        if mg:
            self.note.insert(
                "end", f"🏦 沪市融资余额 {mg['bal']:.0f} 亿（{mg['date']}），"
                       f"20日变化 {mg['chg5']:+.0f} 亿（杠杆/新进资金观察）。\n")
        self.note.insert(
            "end", "🏛 国家队/机构/牛散持仓与主力净流入 → 见「🏛 大基金」Tab；"
                   "开户数：东财仅更新至 2023-08，暂不作为实时参考；"
                   "大单榜：东财接口限流，暂以「成交额(净量)前10」替代。\n", "muted")
        self.note.insert("end", "💡 资金面归因：净流入靠前多为题材龙头/高换手股；"
                                "若南向连续净买且成交额放大，偏多；反之谨慎。\n")
        self.note.config(state=tk.DISABLED)

    def _redraw_cached(self):
        r = getattr(self, "_last_res", None)
        if r:
            self._draw_chart(r.get("north") or [], r.get("net") or [])

    def _help(self):
        try:
            from ui.help_dialog import show_help_dialog
            show_help_dialog(self.wrap)
        except Exception as e:
            print(f"[资金流] 打开说明失败: {e}", flush=True)

    def _draw_chart(self, north, net):
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Heiti TC", "Arial Unicode MS", "DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except Exception:
            return
        for w in self.chart_box.winfo_children():
            w.destroy()
        fig = Figure(figsize=(9, 2.4), dpi=90, facecolor="white")
        if north:
            ax = fig.add_subplot(121)
            x = list(range(len(north)))
            vals = [v for _d, v in north]
            ax.bar(x, vals, color=["#E53935" if v >= 0 else "#2E7D32"
                                   for v in vals], width=0.7)
            ax.axhline(0, color="#90A4AE", lw=.6)
            step = max(1, len(x) // 6)
            ax.set_xticks(x[::step])
            ax.set_xticklabels([north[i][0][5:] for i in range(0, len(x), step)],
                               rotation=30, fontsize=10)
            ax.set_title("南向资金净买额近20日(亿)", fontsize=11)
            ax.grid(alpha=.2)
        if net:
            ax2 = fig.add_subplot(122)
            names = [r["name"] for r in reversed(net)]
            vals = [r["net"] for r in reversed(net)]
            ax2.barh(names, vals, color="#EF6C00")
            ax2.set_title("净流入前10(亿)", fontsize=11)
            ax2.tick_params(labelsize=10)
            ax2.grid(alpha=.2)
        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=self.chart_box)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _dbl(self, e):
        tv = e.widget
        sel = tv.selection()
        if not sel:
            return
        vals = tv.item(sel[0], "values")
        name, code = vals[0], vals[1]
        try:
            from ui.tab_finance_calendar import open_kline_dialog
            peers = [(r["name"], r["code"]) for r in
                     (CACHE["net"] + CACHE["amt"])][:12]
            seen, pl = set(), []
            for n, c in peers:
                if c not in seen:
                    seen.add(c)
                    pl.append((n, c))
            open_kline_dialog(tv.winfo_toplevel(), code, name, peers=pl,
                              subtitle="资金流 · 净流入/成交额活跃")
        except Exception as ex:
            print(f"[资金流] 打开K线失败: {ex}", flush=True)

    def _ai(self):
        net = CACHE.get("net") or []
        north = CACHE.get("north") or []
        lines = [f"- {r['name']}({r['code']}) 涨跌{r['pct']:+.2f}% "
                 f"换手{r['turn']:.1f}% 净额{r['net']:+.2f}亿 "
                 f"成交额{r['amt']:.1f}亿" for r in net]
        mg = CACHE.get("margin") or {}
        prompt = f"""你是 A 股资金面研究员。今日净流入前10：
{chr(10).join(lines)}

南向资金近5日净买：{sum(v for _d, v in north[-5:]) if north else '数据缺失'} 亿
沪市融资余额：{mg.get('bal', '缺失')} 亿，20日变化 {mg.get('chg5', '缺失')} 亿
（北向资金自 2024-08 起停止披露，请不要引用北向实时成交额）。

请输出 Markdown：
1. 今日资金主线：集中在哪些方向/题材，给出 2~4 个板块；
2. 个股角色：龙头/中军/跟风（附代码）；
3. 资金面与政策面可能的原因（若信息不足写“需核实”，不要编造）；
4. 明日观察点：成交额、高换手股是否接力、南向是否持续净买；
5. 风险：高位放量滞涨、次日兑现。"""
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n⏳ AI 归因中…\n", "muted")
        self.note.see("end")
        self.note.config(state=tk.DISABLED)

        def worker():
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                res = _call_ai_safe_vv(prompt)
            except Exception as ex:
                res = f"❌ AI 调用失败：{ex}"
            self._q.put(lambda: self._show_ai(res))

        threading.Thread(target=worker, daemon=True).start()

    def _show_ai(self, text):
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n" + (text or "（AI 无有效返回）") + "\n")
        self.note.see("end")
        self.note.config(state=tk.DISABLED)

    def _open_maximized(self):
        try:
            win = tk.Toplevel(self.root)
            win.title("💰 资金流 — DEEPSEA")
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            win.geometry(f"{sw}x{sh - 40}+0+0")
            MoneyFlowTab(win, win, app=self.app)
        except Exception as e:
            print(f"[资金流] 最大化失败: {e}", flush=True)


def build_moneyflow_tab(parent, root, app=None):
    return MoneyFlowTab(parent, root, app)