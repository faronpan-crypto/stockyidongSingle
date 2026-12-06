"""💰 融资融券 Tab（ENE 弹窗右侧）

数据源：东方财富 datacenter RPTA_WEB_RZRQ_GGMX（单只标的逐日两融明细）
展示：核心指标卡 + 同花顺风格文字分析 + 融资/两融余额趋势图 + 近20日明细
"""

from __future__ import annotations

import queue
import threading
import time
import traceback

import tkinter as tk
from tkinter import ttk

_BG = "#0d1117"
_PANEL = "#141a21"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_BLUE = "#42a5f5"
_RED = "#ef5350"
_GREEN = "#26a69a"

_CACHE: dict[str, tuple] = {}
_TTL = 1800
_LOCK = threading.Lock()

_API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"),
    "Referer": "https://data.eastmoney.com/",
}


def _f(v):
    try:
        if v is None or v == "" or v == "-":
            return None
        return float(v)
    except Exception:
        return None


def _yi(v, digits=2):
    if v is None:
        return "—"
    try:
        return f"{v / 1e8:,.{digits}f}亿"
    except Exception:
        return "—"


def _wan(v, digits=0):
    if v is None:
        return "—"
    try:
        return f"{v / 1e4:,.{digits}f}万"
    except Exception:
        return "—"


def _pct(v, digits=2):
    if v is None:
        return "—"
    return f"{v:+.{digits}f}%"


def _pctl(values, cur):
    vals = [v for v in values if v is not None]
    if cur is None or not vals:
        return None
    return 100.0 * sum(1 for v in vals if v <= cur) / len(vals)


def fetch_margin(code: str, force=False, days=750) -> list:
    """返回按日期倒序的两融明细（最多约3年）"""
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(code)
        if hit and not force and now - hit[0] < _TTL:
            return hit[1]
    import requests
    params = {
        "reportName": "RPTA_WEB_RZRQ_GGMX", "columns": "ALL",
        "filter": f'(scode="{code}")', "pageNumber": 1, "pageSize": days,
        "sortColumns": "date", "sortTypes": "-1",
        "source": "WEB", "client": "WEB",
    }
    rows = []
    try:
        r = requests.get(_API, params=params, headers=_HEADERS, timeout=15)
        d = r.json()
        data = (d.get("result") or {}).get("data") or []
        for x in data:
            rows.append({
                "date": str(x.get("DATE") or "")[:10],
                "close": _f(x.get("SPJ")),
                "zdf": _f(x.get("ZDF")),
                "rz_mre": _f(x.get("RZMRE")),
                "rz_che": _f(x.get("RZCHE")),
                "rz_jme": _f(x.get("RZJME")),
                "rz_ye": _f(x.get("RZYE")),
                "rz_zb": _f(x.get("RZYEZB")),
                "rq_ye": _f(x.get("RQYE")),
                "rq_yl": _f(x.get("RQYL")),
                "rq_mcl": _f(x.get("RQMCL")),
                "rq_chl": _f(x.get("RQCHL")),
                "rzrq_ye": _f(x.get("RZRQYE")),
                "rzrq_cz": _f(x.get("RZRQYECZ")),
            })
    except Exception:
        traceback.print_exc()
    with _LOCK:
        _CACHE[code] = (now, rows)
    return rows


class MarginTab:
    def __init__(self, parent, win, app=None):
        self.win = win
        self.app = app
        self.q = queue.Queue()
        self.code = None
        self.name = ""
        self.loading = False
        self.rows = []
        self._build(parent)
        try:
            win.after(150, self._pump)
        except Exception:
            pass

    # ── UI ──
    def _build(self, parent):
        self.frame = parent
        head = tk.Frame(parent, bg="#0f1620")
        head.pack(fill=tk.X)
        self.title_var = tk.StringVar(value="💰 融资融券 · 请先在左侧选择个股")
        tk.Label(head, textvariable=self.title_var, font=("", 13, "bold"),
                 bg="#0f1620", fg=_GOLD).pack(side=tk.LEFT, padx=10, pady=6)
        tk.Button(head, text="🔄 刷新", bg="#455A64",
                  command=lambda: self.load(force=True)).pack(
            side=tk.RIGHT, padx=8, pady=4)
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(head, textvariable=self.status_var, font=("", 9),
                 bg="#0f1620", fg=_DIM).pack(side=tk.RIGHT, padx=6)

        cards = tk.Frame(parent, bg=_PANEL)
        cards.pack(fill=tk.X, padx=6, pady=4)
        self.card_vars = {}
        specs = [("rz_ye", "融资余额"), ("rz_mre", "当日融资买入"),
                 ("rz_zb", "占流通市值"), ("rz_pct", "融资余额分位"),
                 ("rq_ye", "融券余额"), ("rzrq_ye", "两融余额")]
        for i, (key, label) in enumerate(specs):
            cell = tk.Frame(cards, bg=_PANEL, highlightbackground="#263238",
                            highlightthickness=1)
            cell.grid(row=i // 3, column=i % 3, sticky="nsew", padx=3, pady=3)
            cards.grid_columnconfigure(i % 3, weight=1)
            tk.Label(cell, text=label, font=("", 9), bg=_PANEL,
                     fg=_DIM).pack(anchor="w", padx=8, pady=(4, 0))
            v = tk.StringVar(value="—")
            self.card_vars[key] = v
            tk.Label(cell, textvariable=v, font=("", 13, "bold"),
                     bg=_PANEL, fg=_FG).pack(anchor="w", padx=8, pady=(0, 4))

        ana = tk.Frame(parent, bg=_PANEL)
        ana.pack(fill=tk.X, padx=6, pady=(2, 4))
        tk.Label(ana, text="📝 两融分析", font=("", 11, "bold"),
                 bg=_PANEL, fg=_BLUE).pack(anchor="w", padx=8, pady=(4, 0))
        self.ana_text = tk.Text(ana, height=9, font=("", 11), bg=_PANEL,
                                fg=_FG, insertbackground=_FG, relief=tk.FLAT,
                                wrap=tk.WORD, padx=8, pady=4)
        self.ana_text.pack(fill=tk.X, padx=4, pady=(0, 4))
        self.ana_text.insert("1.0", "选择个股后显示融资买入、融资余额及历史分位、"
                                    "融券余额、两融余额环比与分析。")
        self.ana_text.configure(state=tk.DISABLED)

        sub = ttk.Notebook(parent)
        sub.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        self.sub = sub

        trend = tk.Frame(sub, bg=_BG)
        sub.add(trend, text="📈 余额趋势")
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.fig = Figure(figsize=(8, 3.0), dpi=100, facecolor=_BG)
            self.canvas = FigureCanvasTkAgg(self.fig, trend)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            ax = self.fig.add_subplot(111)
            ax.set_facecolor(_BG)
            ax.axis("off")
            ax.text(.5, .5, "融资余额 / 两融余额趋势", transform=ax.transAxes,
                    ha="center", va="center", color=_DIM, fontsize=11,
                    fontname="PingFang SC")
            self.canvas.draw()
        except Exception:
            traceback.print_exc()
            self.fig = self.canvas = None

        table = tk.Frame(sub, bg=_BG)
        sub.add(table, text="📋 近20日明细")
        cols = [("date", "日期", 92), ("mre", "融资买入", 92),
                ("ye", "融资余额", 92), ("zb", "占流通市值", 92),
                ("rq", "融券余额", 92), ("rzrq", "两融余额", 92),
                ("chg", "环比", 76)]
        st = ttk.Style()
        try:
            st.configure("MG.Treeview", background=_PANEL, foreground=_FG,
                         fieldbackground=_PANEL, rowheight=27,
                         font=("", 11, "bold"))
            st.configure("MG.Treeview.Heading", background="#21262d",
                         foreground=_GOLD, font=("", 11, "bold"))
            st.map("MG.Treeview", background=[("selected", "#1f6feb")])
        except Exception:
            pass
        self.tree = ttk.Treeview(table, columns=[c for c, _, _ in cols],
                                 show="headings", style="MG.Treeview", height=9)
        for c, t, w in cols:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center")
        vsb = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True,
                       padx=(6, 0), pady=4)
        vsb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 6), pady=4)

    # ── 泵 ──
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

    # ── 对外 ──
    def set_stock(self, code, name=None):
        if not code:
            return
        changed = code != self.code
        self.code = code
        if name:
            self.name = name
        if changed:
            self.title_var.set(f"💰 {self.name}（{code}）· 融资融券")
            self.rows = []
            self._clear()
            if self._visible():
                self.load()
        elif self._visible() and not self.rows:
            self.load()

    def on_show(self):
        if self.code and (not self.rows or time.time() - self._ts > _TTL):
            self.load()

    def _visible(self):
        try:
            nb = self.frame.master
            return nb.index(nb.select()) == nb.index(str(self.frame))
        except Exception:
            return False

    def _ts(self):
        hit = _CACHE.get(self.code or "")
        return hit[0] if hit else 0

    def _clear(self):
        for v in self.card_vars.values():
            v.set("—")
        self.tree.delete(*self.tree.get_children())
        self._set_ana("⏳ 加载融资融券数据…")

    def _set_ana(self, text):
        try:
            self.ana_text.configure(state=tk.NORMAL)
            self.ana_text.delete("1.0", tk.END)
            self.ana_text.insert("1.0", text)
            self.ana_text.configure(state=tk.DISABLED)
        except Exception:
            pass

    def load(self, force=False):
        if not self.code or self.loading:
            return
        if not force:
            hit = _CACHE.get(self.code)
            if hit and time.time() - hit[0] < _TTL:
                self._apply(self.code, hit[1])
                return
        self.loading = True
        self.status_var.set("⏳ 加载中…")
        code = self.code

        def worker():
            rows = fetch_margin(code, force=force)
            self.q.put(lambda: self._apply(code, rows))
        threading.Thread(target=worker, daemon=True).start()

    # ── 应用 ──
    def _apply(self, code, rows):
        self.loading = False
        if code != self.code:
            return
        self.rows = rows or []
        if not self.rows:
            self.status_var.set("⚠️ 该标的暂无融资融券数据")
            self._set_ana("该标的暂无融资融券明细（可能不是两融标的，或数据未更新）。")
            return
        cur = self.rows[0]
        prev = self.rows[1] if len(self.rows) > 1 else {}
        yz = [r["rz_ye"] for r in self.rows]
        yq = [r["rq_ye"] for r in self.rows]
        yt = [r["rzrq_ye"] for r in self.rows]

        rz_p = _pctl(yz, cur["rz_ye"])
        rq_p = _pctl(yq, cur["rq_ye"])
        tr_p = _pctl(yt, cur["rzrq_ye"])
        rzrq = cur["rzrq_ye"]
        prev_rzrq = prev.get("rzrq_ye")
        chg = ((rzrq - prev_rzrq) / prev_rzrq * 100
               if rzrq and prev_rzrq else None)

        def ago(n):
            return self.rows[n]["rz_ye"] if len(self.rows) > n else None

        def chg_n(n):
            a = ago(n)
            return ((cur["rz_ye"] - a) / a * 100
                    if cur["rz_ye"] and a else None)

        d5, d20 = chg_n(5), chg_n(20)
        span = max(1, int(round(len(self.rows) / 244)))
        streak = 0
        for r in self.rows:
            if (r.get("rz_jme") or 0) > 0:
                streak += 1
            else:
                break

        # 卡片
        self.card_vars["rz_ye"].set(_yi(cur["rz_ye"]))
        jme = cur.get("rz_jme")
        self.card_vars["rz_mre"].set(
            f"{_yi(cur['rz_mre'])}  ({_yi(jme)}净)")
        self.card_vars["rz_zb"].set(
            f"{cur['rz_zb']:.2f}%" if cur.get("rz_zb") is not None else "—")
        self.card_vars["rz_pct"].set(
            f"{rz_p:.0f}% 分位" if rz_p is not None else "—")
        self.card_vars["rq_ye"].set(_wan(cur["rq_ye"]))
        self.card_vars["rzrq_ye"].set(
            f"{_yi(cur['rzrq_ye'])}  ({_pct(chg)})")

        # 文字分析
        md = "—"
        if cur["date"]:
            try:
                md = f"{int(cur['date'][5:7])}月{int(cur['date'][8:10])}日"
            except Exception:
                md = cur["date"]
        mre_sell_amt = ((cur.get("rq_mcl") or 0) * (cur.get("close") or 0))
        pdesc = ("超过历史50%分位水平" if (rz_p or 0) >= 50
                 else "低于历史50%分位水平")
        if (rz_p or 0) >= 80:
            pdesc = "处于历史高位（80%分位以上）"
        elif (rz_p or 0) <= 10:
            pdesc = "低于历史10%分位水平"
        rqdesc = ("低于历史10%分位水平" if (rq_p or 0) <= 10
                  else ("超过历史50%分位水平" if (rq_p or 0) >= 50
                        else "处于历史中位附近"))
        trend_txt = []
        if d5 is not None:
            trend_txt.append(f"近5日 {_pct(d5)}")
        if d20 is not None:
            trend_txt.append(f"近20日 {_pct(d20)}")
        trend_txt.append(f"连续净买入 {streak} 天")

        lines = [
            f"【融资】{md}获融资买入 {_yi(cur['rz_mre'])}，融资偿还 "
            f"{_yi(cur['rz_che'])}，净买入 {_yi(jme)}；当前融资余额 "
            f"{_yi(cur['rz_ye'])}，占流通市值 "
            f"{(cur['rz_zb'] or 0):.2f}%，{pdesc}"
            f"（近{span}年{rz_p:.0f}%分位）。" if rz_p is not None else "",
            f"【融券】融券卖出 {_wan(cur['rq_mcl'], 2)}股，偿还 "
            f"{_wan(cur['rq_chl'], 2)}股，按当日收盘价 "
            f"{(cur.get('close') or 0):.2f}元计算，卖出金额 "
            f"{_wan(mre_sell_amt, 0)}元；融券余额 {_wan(cur['rq_ye'])}，"
            f"{rqdesc}（近{span}年{rq_p:.0f}%分位）。" if rq_p is not None else "",
            f"【两融】两融余额 {_yi(cur['rzrq_ye'])}，较上一交易日 "
            f"{_pct(chg)}；{trend_txt and '，'.join(trend_txt)}；"
            f"两融余额近{span}年{tr_p:.0f}%分位。" if tr_p is not None else "",
        ]
        verdict = self._verdict(d20, rz_p, tr_p, chg, streak, cur)
        lines.append(f"【研判】{verdict}")
        lines.append("")
        lines.append("说明1：融资余额若长期增加时表示投资者心态偏向买方，"
                     "市场人气旺盛属强势市场，反之则属弱势市场。")
        lines.append("说明2：买入金额=主动买入特大单金额+主动买入大单金额+"
                     "主动买入中单金额+主动买入小单金额。")
        self._set_ana("\n".join([x for x in lines if x]))

        # 明细表
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows[:20]):
            if i + 1 < len(self.rows):
                p = self.rows[i + 1].get("rzrq_ye")
                c = ((r["rzrq_ye"] - p) / p * 100
                     if r["rzrq_ye"] and p else None)
            else:
                c = None
            self.tree.insert("", "end", values=(
                r["date"], _yi(r["rz_mre"]), _yi(r["rz_ye"]),
                f"{r['rz_zb']:.2f}%" if r.get("rz_zb") is not None else "—",
                _wan(r["rq_ye"]), _yi(r["rzrq_ye"]), _pct(c)))

        self._draw_trend()
        self.status_var.set(f"✅ {cur['date']} · 共{len(self.rows)}个交易日")

    def _verdict(self, d20, rz_p, tr_p, chg, streak, cur):
        score = 0
        reasons = []
        if d20 is not None:
            if d20 > 5:
                score += 2
                reasons.append(f"融资余额近20日增长{d20:.1f}%")
            elif d20 < -5:
                score -= 2
                reasons.append(f"融资余额近20日下降{abs(d20):.1f}%")
            else:
                reasons.append("融资余额近20日变化不大")
        if rz_p is not None:
            if rz_p >= 70:
                score += 1
                reasons.append("融资分位偏高")
            elif rz_p <= 30:
                score -= 1
                reasons.append("融资分位偏低")
        if chg is not None:
            if chg > 2:
                score += 1
                reasons.append("两融余额明显回升")
            elif chg < -2:
                score -= 1
                reasons.append("两融余额明显回落")
        if streak >= 3:
            score += 1
            reasons.append(f"连续{streak}日融资净买入")
        if score >= 3:
            level = "强势"
        elif score >= 1:
            level = "偏强"
        elif score <= -3:
            level = "弱势"
        elif score <= -1:
            level = "偏弱"
        else:
            level = "中性"
        return f"{level}。{'；'.join(reasons)}。"

    def _draw_trend(self):
        if self.fig is None or not self.rows:
            return
        try:
            try:
                from ui.ene_watch import _setup_mpl_font
                _setup_mpl_font()
            except Exception:
                pass
            data = list(reversed(self.rows[:60]))
            dates = [r["date"][5:] for r in data]
            rz = [((r["rz_ye"] or 0) / 1e8) for r in data]
            rq = [((r["rzrq_ye"] or 0) / 1e8) for r in data]
            self.fig.clear()
            ax = self.fig.add_subplot(111)
            ax.set_facecolor(_BG)
            ax.plot(range(len(dates)), rz, color=_RED, lw=1.8, label="融资余额")
            ax.plot(range(len(dates)), rq, color=_GOLD, lw=1.4, label="两融余额")
            ax.set_title("融资余额 / 两融余额（亿元 · 近60个交易日）",
                         color=_FG, fontsize=11)
            ax.tick_params(colors=_DIM, labelsize=8)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
            for s in ("left", "bottom"):
                ax.spines[s].set_color("#37474F")
            ax.grid(True, color="#263238", lw=.6)
            step = max(1, len(dates) // 6)
            ax.set_xticks(list(range(0, len(dates), step)))
            ax.set_xticklabels([dates[i] for i in range(0, len(dates), step)])
            leg = ax.legend(loc="upper left", fontsize=9, facecolor=_PANEL,
                            edgecolor="#37474F")
            for t in leg.get_texts():
                t.set_color(_FG)
            self.fig.tight_layout()
            self.canvas.draw()
        except Exception:
            traceback.print_exc()