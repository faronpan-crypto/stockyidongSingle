# -*- coding: utf-8 -*-
"""板块窗口右侧附加 Tab：💰 融资 / ☁ 一目均衡 / 🧬 生态位 / 📰 资讯

由 sector_kline.SectorKLine 调用：右侧 Notebook 除「📈 K线」外再挂这 4 个 Tab。
数据：
  · 一目均衡 / 生态位：复用已取到的日线（新浪），纯本地计算
  · 融资：akshare 交易所每日融资明细（按该股 K 线交易日回溯），真实数据
  · 资讯：新浪个股资讯（标题关键词判情绪），点标题看详情与原文链接
"""
from __future__ import annotations

import re
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

BG = "#FFFFFF"
CARD = "#F5F7FA"
RED = "#D32F2F"
GREEN = "#2E7D32"
_NEWS_FONT = [14]      # 资讯详情字号（可点 A−/A＋ 调节）


def fetch_article(url, limit=6000):
    """抓取原文正文（新浪等资讯页），返回纯文本"""
    try:
        import ssl
        import urllib.request
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            "Referer": "https://finance.sina.com.cn"})
        raw = urllib.request.urlopen(req, timeout=9, context=ctx).read()
    except Exception:
        return ""
    html = ""
    for enc in ("utf-8", "gbk", "gb18030"):
        try:
            html = raw.decode(enc)
            break
        except Exception:
            continue
    if not html:
        html = raw.decode("gbk", "ignore")
    m = (re.search(r'id="artibody"(.*?)(?:<div class="page-tools|<!-- 正文 end)',
                   html, re.S)
         or re.search(r'id="artibody"(.*)', html, re.S)
         or re.search(r'<div[^>]+class="article"[^>]*>(.*?)</div>\s*</div>', html, re.S))
    seg = m.group(1) if m else html
    seg = re.sub(r"<script.*?</script>|<style.*?</style>", "", seg, flags=re.S)
    seg = re.sub(r"<br\s*/?>|</p>|</div>", "\n", seg)
    seg = re.sub(r"<[^>]+>", "", seg)
    seg = (seg.replace("&nbsp;", " ").replace("&#160;", " ").replace("&quot;", '"')
              .replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))
    seg = re.sub(r"[ \t]+", " ", seg)
    seg = re.sub(r"(?m)^\s*>\s*", "", seg)
    seg = re.sub(r"\n\s*\n+", "\n\n", seg).strip()
    return seg[:limit]


def _sym(code):
    """6 位代码 → 带市场前缀（sh/sz），已带前缀则原样归一"""
    c = str(code).lower()
    c = c[2:] if c[:2] in ("sh", "sz", "bj") else c
    c = c.zfill(6)
    if c[:1] in ("5", "6", "9") or c[:3] == "688":
        return "sh" + c
    return "sz" + c


def _ma(vals, n):
    out, s = [], 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def _macd(vals):
    if len(vals) < 3:
        return [], [], []
    e12 = e26 = vals[0]
    dif = []
    for v in vals:
        e12 = e12 * 11 / 13 + v * 2 / 13
        e26 = e26 * 25 / 27 + v * 2 / 27
        dif.append(e12 - e26)
    dea, deas, hist = dif[0], [], []
    for d in dif:
        dea = dea * 8 / 10 + d * 2 / 10
        deas.append(dea)
        hist.append((d - dea) * 2)
    return dif, deas, hist


def ichimoku(highs, lows, closes, n1=9, n2=26, n3=52):
    """一目均衡表：转换线 / 基准线 / 先行A / 先行B（先行带默认画到当前，不做右移）"""
    def mid(i, n):
        if i + 1 < n:
            return None
        return (max(highs[i - n + 1:i + 1]) + min(lows[i - n + 1:i + 1])) / 2

    tenkan = [mid(i, n1) for i in range(len(closes))]
    kijun = [mid(i, n2) for i in range(len(closes))]
    span_a = [(tenkan[i] + kijun[i]) / 2 if (tenkan[i] and kijun[i]) else None
              for i in range(len(closes))]
    span_b = [mid(i, n3) for i in range(len(closes))]
    return tenkan, kijun, span_a, span_b


def model1_signals(closes, sentan, kijun, span_a, span_b, shift=26):
    """模型1（三役好转）：① 转换线>基准线 ② 收盘>云层上沿 ③ 迟行线(收盘)>26日前收盘"""
    out = []
    for i in range(len(closes)):
        if not (sentan[i] and kijun[i] and span_a[i] and span_b[i]):
            out.append(None)
            continue
        cloud_top = max(span_a[i], span_b[i])
        lag_ok = None
        if i - shift >= 0:
            lag_ok = closes[i] > closes[i - shift]
        c1 = sentan[i] > kijun[i]
        c2 = closes[i] > cloud_top
        hits = sum([c1, c2, bool(lag_ok)])
        out.append({"c1": c1, "c2": c2, "c3": lag_ok, "hits": hits,
                    "ok": hits == 3})
    return out


def _margin_series(symbol, dates, maxn=18):
    """个股融资余额 / 融资买入额（真实，akshare 交易所每日明细）"""
    try:
        import akshare as ak
    except Exception:
        return []
    is_sz = str(symbol).lower().startswith("sz")
    code = str(symbol)[-6:]
    out = []
    for d in reversed(dates[-maxn:]):
        ds = str(d).replace("-", "")
        try:
            df = (ak.stock_margin_detail_szse(date=ds) if is_sz
                  else ak.stock_margin_detail_sse(date=ds))
        except Exception:
            continue
        try:
            if is_sz:
                col = "证券代码"
                row = df[df[col].astype(str).str.zfill(6) == code]
                if row.empty:
                    continue
                r = row.iloc[0]
                out.append({"date": d, "bal": float(r.get("融资余额", 0)) / 1e8,
                            "buy": float(r.get("融资买入额", 0)) / 1e8})
            else:
                col = "标的证券代码"
                row = df[df[col].astype(str).str.zfill(6) == code]
                if row.empty:
                    continue
                r = row.iloc[0]
                out.append({"date": d, "bal": float(r.get("融资余额", 0)) / 1e8,
                            "buy": float(r.get("融资买入额", 0)) / 1e8})
        except Exception:
            continue
    return sorted(out, key=lambda x: x["date"])


def _cost_line(rows, n=60):
    """主力成本线（成本均线）：近 n 日「典型价 × 成交量」加权的累计均价"""
    tps = [(float(r["high"]) + float(r["low"]) + float(r["close"])) / 3
           for r in rows]
    vols = [float(r.get("volume") or 0) for r in rows]
    out, num, den = [], 0.0, 0.0
    for i, (tp, v) in enumerate(zip(tps, vols)):
        num += tp * v
        den += v
        if i >= n:
            num -= tps[i - n] * vols[i - n]
            den -= vols[i - n]
        out.append(num / den if den > 0 else None)
    return out


# ── 生态位附图：大盘上下文（上证 6060 乖离 / 行业宽广度，30 分钟缓存）──
_MKT = {"ts": 0.0, "bias": {}, "breadth": {}, "loading": False}
_MKT_TTL = 1800
_MKT_LOCK = threading.Lock()


def _mkt_context():
    """上证 6060 乖离度日序列 + 行业宽广度日序列（真实数据，后台线程调用）"""
    with _MKT_LOCK:
        if _MKT["bias"] and time.time() - _MKT["ts"] < _MKT_TTL:
            return _MKT
        if _MKT["loading"]:
            return _MKT
        _MKT["loading"] = True
    bias, breadth = {}, {}
    try:
        from quant.live_sources import _ma as _lsma, fetch_kline, sector_breadth
    except ImportError:
        from src.quant.live_sources import _ma as _lsma, fetch_kline, sector_breadth
    # ① 上证 6060 乖离度：60 分钟收盘 vs 60 根 MA，每日取最后一根
    try:
        rows = fetch_kline("sh000001", 60, 800)
        closes = [r["close"] for r in rows]
        ma = _lsma(closes, 60)
        for i, r in enumerate(rows):
            if ma[i]:
                bias[str(r["day"])[:10]] = (closes[i] / ma[i] - 1) * 100
    except Exception as e:  # noqa: BLE001
        print(f"[生态位] 上证6060乖离加载失败: {e}", flush=True)
    # ② 宽广度：行业 + 宽基指数站上 MA20 的占比（日序列）
    try:
        bd = sector_breadth(datalen=300)
        for r in (bd or {}).get("rows", []):
            breadth[str(r.get("date", ""))[:10]] = float(r.get("above20_pct") or 0)
    except Exception as e:  # noqa: BLE001
        print(f"[生态位] 宽广度加载失败: {e}", flush=True)
    with _MKT_LOCK:
        if bias or breadth:
            _MKT.update({"ts": time.time(), "bias": bias, "breadth": breadth})
        _MKT["loading"] = False
    return _MKT


class ExtraTabs:
    """右侧 4 个 Tab：融资 / 一目均衡 / 生态位 / 资讯"""

    def __init__(self, nb, app=None, with_kline=False, with_ichimoku=True):
        self.nb = nb
        self.app = app
        self.with_kline = with_kline
        self.with_ichimoku = with_ichimoku
        self.symbol, self.name, self.rows = "", "", []
        self._margin_cache = {}
        self._build()

    # ---------- UI ----------
    def _tab(self, title):
        fr = tk.Frame(self.nb, bg=BG)
        self.nb.add(fr, text=title)
        holder = tk.Frame(fr, bg=BG)
        holder.pack(fill="both", expand=True)
        return fr, holder

    def _build(self):
        self.f_kline = self.h_kline = None
        self.lb_kline = None
        if self.with_kline:
            self.f_kline, self.h_kline = self._tab("📈 K线")
            self.f_ene, self.h_ene = self._tab("📐 ENE")
            self.lb_ene = tk.Label(self.f_ene, text="", bg=BG, fg="#37474F",
                                   font=("", 10), anchor="w", justify="left")
            self.lb_ene.pack(fill="x", side="bottom")
        self.f_margin, self.h_margin = self._tab("💰 融资")
        self.lb_margin = tk.Label(self.f_margin, text="选择个股后加载融资曲线",
                                  bg=BG, fg="#546E7A", font=("", 9), anchor="w")
        self.lb_margin.pack(fill="x", side="bottom")

        self.f_ichi, self.h_ichi = self._tab("☁ 一目均衡")
        self.lb_ichi = tk.Label(self.f_ichi, text="", bg=BG, fg="#37474F",
                                font=("", 10), anchor="w", justify="left")
        self.lb_ichi.pack(fill="x", side="bottom")
        if not self.with_ichimoku:      # 外部窗口已有自己的一目均衡 Tab
            self.nb.forget(self.f_ichi)
            self.f_ichi = self.h_ichi = None
            self.lb_ichi = None

        # 生态位：主图 + 4 个附图（融资 / 上证6060乖离 / 宽广度 / 主力成本），
        # 图较高，外层包一层可滚动容器
        self.f_eco = tk.Frame(self.nb, bg=BG)
        self.nb.add(self.f_eco, text="🧬 生态位")
        self.lb_eco = tk.Label(self.f_eco, text="", bg=BG, fg="#37474F",
                               font=("", 10), anchor="w", justify="left")
        self.lb_eco.pack(fill="x", side="bottom")
        self.eco_scroll = tk.Canvas(self.f_eco, bg=BG, highlightthickness=0)
        _eco_sb = ttk.Scrollbar(self.f_eco, orient="vertical",
                                command=self.eco_scroll.yview)
        self.eco_scroll.configure(yscrollcommand=_eco_sb.set)
        _eco_sb.pack(side="right", fill="y")
        self.eco_scroll.pack(side="left", fill="both", expand=True)
        self.h_eco = tk.Frame(self.eco_scroll, bg=BG)
        self._eco_win = self.eco_scroll.create_window((0, 0), window=self.h_eco,
                                                      anchor="nw")
        self.h_eco.bind("<Configure>",
                        lambda e: self.eco_scroll.configure(
                            scrollregion=self.eco_scroll.bbox("all")))
        self.eco_scroll.bind("<Configure>",
                             lambda e: self.eco_scroll.itemconfigure(
                                 self._eco_win, width=e.width))

        self.f_hf, self.h_hf = self._tab("⚡ 高频参与度")
        self.lb_hf = tk.Label(self.f_hf, text="选择个股后加载高频参与度",
                              bg=BG, fg="#37474F", font=("", 10), anchor="w",
                              justify="left")
        self.lb_hf.pack(fill="x", side="bottom")

        # 资讯：左列表 + 右详情（原文正文 + 字号可调 + 双击打开原文）
        self.f_news = tk.Frame(self.nb, bg=BG)
        self.nb.add(self.f_news, text="📰 资讯")
        nbar = tk.Frame(self.f_news, bg=BG)
        nbar.pack(fill="x")
        tk.Label(nbar, text="字号", bg=BG, fg="#78909C",
                 font=("", 9)).pack(side="left", padx=(4, 2))
        self.lb_nfont = tk.Label(nbar, text=str(_NEWS_FONT[0]), bg=BG, fg="#37474F",
                                 font=("", 9, "bold"))
        self.lb_nfont.pack(side="left")
        tk.Button(nbar, text="A−", command=lambda: _set_news_font(-1),
                  relief="flat", bg="#ECEFF1", fg="#37474F", font=("", 9, "bold"),
                  padx=6).pack(side="right", padx=2)
        tk.Button(nbar, text="A＋", command=lambda: _set_news_font(1),
                  relief="flat", bg="#ECEFF1", fg="#37474F", font=("", 9, "bold"),
                  padx=6).pack(side="right")
        tk.Label(nbar, text="（双击标题/链接打开浏览器）", bg=BG, fg="#90A4AE",
                 font=("", 9)).pack(side="right", padx=6)
        pw = tk.PanedWindow(self.f_news, orient="horizontal", sashwidth=6, bg=BG, bd=0)
        pw.pack(fill="both", expand=True)
        self.tv_news = ttk.Treeview(pw, columns=("t", "tag"), show="headings",
                                    height=12, style="NW.Treeview")
        self.tv_news.heading("t", text="标题")
        self.tv_news.heading("tag", text="情绪")
        self.tv_news.column("t", width=420, anchor="w")
        self.tv_news.column("tag", width=60, anchor="center")
        pw.add(self.tv_news, minsize=260, stretch="never")
        self.tx_news = tk.Text(pw, bg="#FAFAFA", fg="#263238", font=("", _NEWS_FONT[0]),
                               wrap="word", relief="flat", padx=10, pady=8,
                               cursor="arrow")
        nsc = ttk.Scrollbar(pw, orient="vertical", command=self.tx_news.yview)
        self.tx_news.configure(yscrollcommand=nsc.set)
        pw.add(self.tx_news, minsize=260, stretch="always")
        self.tx_news.tag_configure("h", font=("", _NEWS_FONT[0] + 2, "bold"),
                                   foreground="#37474F", spacing3=6)
        self.tx_news.tag_configure("meta", foreground="#78909C", spacing3=4)
        self.tx_news.tag_configure("link", foreground="#1565C0", underline=True)
        self.tx_news.tag_configure("body", spacing1=2, spacing3=6)
        self.tv_news.bind("<<TreeviewSelect>>", self._on_news)
        self.tv_news.bind("<Double-Button-1>", self._open_news_url)
        self.tx_news.bind("<Double-Button-1>", self._open_news_url)
        self.tx_news.tag_bind("link", "<Double-Button-1>", self._open_news_url)

        def _apply_news_font():
            f = _NEWS_FONT[0]
            self.tx_news.configure(font=("", f))
            self.tx_news.tag_configure("h", font=("", f + 2, "bold"))
            self.lb_nfont.configure(text=str(f))
            try:
                st = ttk.Style(self.f_news)
                st.configure("NW.Treeview", font=("", max(9, f - 2)), rowheight=f + 12)
                st.configure("NW.Treeview.Heading", font=("", max(9, f - 2), "bold"))
            except Exception:
                pass

        def _set_news_font(step):
            _NEWS_FONT[0] = max(9, min(30, _NEWS_FONT[0] + step))
            _apply_news_font()

        self._apply_news_font = _apply_news_font
        _apply_news_font()

    # ---------- 加载 ----------
    def load(self, symbol, name, rows):
        self.symbol, self.name = _sym(symbol), name
        self.rows = rows or []
        if self.with_kline:
            self._draw_kline()
            self._draw_ene()
        if self.with_ichimoku:
            self._draw_ichi()
        self._draw_eco()
        key = symbol
        if key in self._margin_cache:
            self._draw_margin(self._margin_cache[key])
        else:
            self.lb_margin.configure(text=f"⏳ {name} 融资余额加载中…（交易所每日明细）")
            threading.Thread(target=self._job_margin, daemon=True).start()
        threading.Thread(target=self._job_news, daemon=True).start()
        self.lb_hf.configure(text=f"⏳ {name} 高频参与度计算中…（5分钟资金活跃度）")
        threading.Thread(target=self._job_hf, daemon=True).start()

    def _job_margin(self):
        dates = [str(r["day"])[:10] for r in self.rows] or []
        data = _margin_series(self.symbol, dates) if dates else []
        self._margin_cache[self.symbol] = data
        self._ui(lambda: (self._draw_margin(data), self._draw_eco()))

    def _job_news(self):
        try:
            try:
                from ui.predict_rise import fetch_stock_news, POS_WORDS, NEG_WORDS
            except ImportError:
                from src.ui.predict_rise import fetch_stock_news, POS_WORDS, NEG_WORDS
        except Exception:
            self._ui(lambda: self.lb_margin.configure(text="资讯模块不可用"))
            return
        news = fetch_stock_news(self.symbol[-6:], 18) or []
        tags = []
        for n in news:
            t = n["title"]
            p = sum(1 for w in POS_WORDS if w in t)
            q = sum(1 for w in NEG_WORDS if w in t)
            tags.append("正面" if p > q else ("负面" if q > p else "中性"))
        self._ui(lambda: self._fill_news(news, tags))

    def _ui(self, fn):
        try:
            self.f_news.after(0, fn)
        except Exception:
            pass

    # ---------- ⚡ 高频参与度 ----------
    def _job_hf(self):
        try:
            try:
                from ui.hf_participation import analyze as _hfa
            except ImportError:
                from src.ui.hf_participation import analyze as _hfa
            res = _hfa(self.symbol, self.name)
        except Exception as e:
            res = {"error": str(e)}
        self._ui(lambda: self._draw_hf(res))

    def _draw_hf(self, hf):
        """直接复用「⚡ 高频参与度」弹窗右侧的 5 分钟图（K线 + 逐根活跃度柱）"""
        for w in self.h_hf.winfo_children():
            w.destroy()
        if not hf or hf.get("error"):
            tk.Label(self.h_hf, text=f"{self.name} 高频参与度取数失败", bg=BG, fg="#C62828",
                     font=("", 12)).pack(expand=True)
            tk.Label(self.h_hf, text=str((hf or {}).get("error", "")), bg=BG,
                     fg="#78909C", font=("", 9)).pack()
            self.lb_hf.configure(text="⚠️ 5 分钟数据不足，无法计算高频参与度")
            return
        try:
            try:
                from ui.hf_participation import _draw_chart
            except ImportError:
                from src.ui.hf_participation import _draw_chart
            _draw_chart(self.h_hf, hf)
        except Exception as e:
            tk.Label(self.h_hf, text=f"绘图失败：{e}", bg=BG, fg="#C62828",
                     font=("", 10), wraplength=600).pack(expand=True)
        self.lb_hf.configure(
            text=f"⚡ 参与度 {hf.get('part', 0):.1f}（{hf.get('level', '')}）：{hf.get('advice', '')}"
                 f"｜多空差 {hf.get('div', 0):+.1f}｜量能 {hf.get('vd', 0):.2f}×"
                 f"｜大单占比 {hf.get('big_ratio', 0) * 100:.0f}%"
                 f"｜振幅放大 {hf.get('r_mult', 0):.2f}×")

    # ---------- 画布 ----------
    def _new_fig(self, holder, rows=1, height=6.0):
        for w in holder.winfo_children():
            w.destroy()
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        matplotlib.rcParams["font.sans-serif"] = ["PingFang SC", "STHeiti", "Heiti TC"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        fig = Figure(figsize=(8.6, height), dpi=110, facecolor=BG)
        fig.subplots_adjust(left=0.08, right=0.97, top=0.93, bottom=0.1, hspace=0.45)
        canvas = FigureCanvasTkAgg(fig, master=holder)
        canvas.get_tk_widget().pack(fill="both", expand=True)
        return fig, canvas

    def _candles(self, ax, rows):
        cols = []
        for i, r in enumerate(rows):
            o, c = float(r["open"]), float(r["close"])
            h, l = float(r["high"]), float(r["low"])
            col = RED if c >= o else GREEN
            cols.append(col)
            ax.plot([i, i], [l, h], color=col, lw=0.8)
            ax.add_patch(__import__("matplotlib").patches.Rectangle(
                (i - 0.32, min(o, c)), 0.64, max(abs(c - o), 1e-6 * c),
                color=col, lw=0))
        return cols

    @staticmethod
    def _xticks(ax, dates):
        if not dates:
            return
        step = max(1, len(dates) // 8)
        ax.set_xticks(list(range(0, len(dates), step)))
        ax.set_xticklabels([dates[i][5:] for i in range(0, len(dates), step)],
                           fontsize=8)

    # ---------- 📈 K线 ----------
    def _draw_kline(self):
        rows = self.rows
        fig, canvas = self._new_fig(self.h_kline, height=6.2)
        if len(rows) < 30:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, "日线数据不足", ha="center", fontsize=12)
            ax.axis("off")
            canvas.draw_idle()
            return
        gs = fig.add_gridspec(2, 1, height_ratios=[3.2, 1.0], hspace=0.08,
                              left=0.08, right=0.97, top=0.93, bottom=0.08)
        ax = fig.add_subplot(gs[0])
        axv = fig.add_subplot(gs[1], sharex=ax)
        closes = [float(r["close"]) for r in rows]
        dates = [str(r["day"])[:10] for r in rows]
        xs = list(range(len(rows)))
        self._candles(ax, rows)
        nan = float("nan")
        for n, col in ((5, "#EF6C00"), (10, "#1565C0"), (20, "#6A1B9A"), (60, "#455A64")):
            ma = _ma(closes, n)
            ax.plot(xs, [v if v else nan for v in ma], color=col, lw=1.1, label=f"MA{n}")
        ax.legend(fontsize=9, frameon=False, ncol=4, loc="upper left")
        ax.set_title(f"{self.name} 日K + 均线（近 {len(rows)} 根）", fontsize=11, loc="left")
        ax.grid(alpha=0.25, linestyle=":")
        ax.tick_params(labelsize=9)
        vols = [float(r.get("volume") or 0) / 1e8 for r in rows]
        axv.bar(xs, vols, width=0.7,
                color=[RED if closes[i] >= float(rows[i]["open"]) else GREEN
                       for i in range(len(rows))])
        axv.set_ylabel("量(亿)", fontsize=8)
        axv.tick_params(labelsize=8)
        axv.grid(alpha=0.2, linestyle=":")
        self._xticks(axv, dates)
        canvas.draw_idle()

    # ---------- 📐 ENE ----------
    def _draw_ene(self):
        rows = self.rows
        fig, canvas = self._new_fig(self.h_ene, height=5.8)
        if len(rows) < 25:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, "日线数据不足", ha="center", fontsize=12)
            ax.axis("off")
            canvas.draw_idle()
            return
        ax = fig.add_subplot(111)
        closes = [float(r["close"]) for r in rows]
        highs = [float(r["high"]) for r in rows]
        lows = [float(r["low"]) for r in rows]
        dates = [str(r["day"])[:10] for r in rows]
        xs = list(range(len(rows)))
        self._candles(ax, rows)
        tp = [(highs[i] + lows[i] + closes[i]) / 3 for i in range(len(rows))]
        mid = _ma(tp, 10)
        up = [(m * 1.06 if m else None) for m in mid]
        dn = [(m * 0.94 if m else None) for m in mid]
        nan = float("nan")
        ax.plot(xs, [v if v else nan for v in up], color="#C62828", lw=1.2, label="ENE 上轨")
        ax.plot(xs, [v if v else nan for v in mid], color="#455A64", lw=1.2, label="ENE 中轨")
        ax.plot(xs, [v if v else nan for v in dn], color="#2E7D32", lw=1.2, label="ENE 下轨")
        ax.legend(fontsize=9, frameon=False, ncol=3, loc="upper left")
        ax.grid(alpha=0.25, linestyle=":")
        ax.tick_params(labelsize=9)
        self._xticks(ax, dates)
        cur, mid0, up0, dn0 = closes[-1], mid[-1], up[-1], dn[-1]
        if dn0 and cur <= dn0 * 1.02:
            pos = "贴近 ENE 下轨（观察低吸买点）"
        elif up0 and cur >= up0 * 0.98:
            pos = "贴近 ENE 上轨（观察减仓卖点）"
        elif mid0 and cur > mid0:
            pos = "ENE 中轨上方（轨道内偏强）"
        else:
            pos = "ENE 中轨下方（轨道内偏弱）"
        ax.set_title(f"{self.name} ENE(10,6,6)｜{pos}", fontsize=11, loc="left")
        dev = (cur / mid0 - 1) * 100 if mid0 else 0
        self.lb_ene.configure(text=f"📐 {pos}｜现价 {cur:.2f}｜中轨 {mid0:.2f}｜上轨 {up0:.2f}"
                                    f"｜下轨 {dn0:.2f}｜偏离中轨 {dev:+.2f}%")
        canvas.draw_idle()

    # ---------- 💰 融资 ----------
    def _draw_margin(self, data):
        fig, canvas = self._new_fig(self.h_margin, height=5.6)
        ax = fig.add_subplot(211)
        ax2 = fig.add_subplot(212, sharex=ax)
        if not data:
            ax.text(0.5, 0.55, f"{self.name} 近 18 个交易日无融资明细", ha="center",
                    fontsize=12, transform=ax.transAxes)
            ax.text(0.5, 0.42, "可能非融资融券标的，或交易所文件仅返回部分标的",
                    ha="center", fontsize=10, color="#78909C", transform=ax.transAxes)
            ax.axis("off")
            self.lb_margin.configure(text="⚠️ 无个股融资明细（非两融标的 / 交易所接口仅部分标的）")
            canvas.draw_idle()
            return
        xs = list(range(len(data)))
        dates = [d["date"] for d in data]
        bal = [d["bal"] for d in data]
        buy = [d["buy"] for d in data]
        ax.plot(xs, bal, color="#1565C0", lw=1.8, marker="o", ms=3, label="融资余额(亿)")
        ax.fill_between(xs, bal, min(bal) * 0.99, color="#BBDEFB", alpha=0.5)
        ax.set_title(f"{self.name} 融资余额曲线（融资余额 {bal[-1]:.2f} 亿，"
                     f"较 {len(bal)} 日前 {bal[-1] - bal[0]:+.2f} 亿）", fontsize=11, loc="left")
        ax.legend(fontsize=9, frameon=False, loc="upper left")
        ax.grid(alpha=0.25, linestyle=":")
        ax.tick_params(labelsize=9)
        ax2.bar(xs, buy, color="#EF6C00", width=0.6)
        ax2.set_ylabel("融资买入(亿)", fontsize=9)
        ax2.grid(alpha=0.25, linestyle=":")
        ax2.tick_params(labelsize=9)
        self._xticks(ax2, dates)
        trend = "融资资金持续加仓" if bal[-1] > bal[0] else "融资资金小幅撤离"
        self.lb_margin.configure(text=f"✅ 融资余额 {bal[-1]:.2f} 亿｜区间变化 "
                                      f"{bal[-1] - bal[0]:+.2f} 亿（{trend}）｜"
                                      f"最近买入 {buy[-1]:.2f} 亿（{dates[-1]}）")
        canvas.draw_idle()

    # ---------- ☁ 一目均衡 ----------
    def _draw_ichi(self):
        rows = self.rows
        fig, canvas = self._new_fig(self.h_ichi, height=6.4)
        if len(rows) < 60:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, "日线数据不足（<60 根）", ha="center", fontsize=12)
            ax.axis("off")
            canvas.draw_idle()
            return
        gs = fig.add_gridspec(3, 1, height_ratios=[3.0, 1.0, 0.9], hspace=0.12,
                              left=0.08, right=0.97, top=0.93, bottom=0.08)
        ax = fig.add_subplot(gs[0])
        axm = fig.add_subplot(gs[1], sharex=ax)
        axv = fig.add_subplot(gs[2], sharex=ax)
        highs = [float(r["high"]) for r in rows]
        lows = [float(r["low"]) for r in rows]
        closes = [float(r["close"]) for r in rows]
        dates = [str(r["day"])[:10] for r in rows]
        xs = list(range(len(rows)))
        self._candles(ax, rows)
        tk9, kj26, sa, sb = ichimoku(highs, lows, closes)
        nan = float("nan")
        ax.plot(xs, [v if v else nan for v in tk9], color="#D32F2F", lw=1.2, label="转换线(9)")
        ax.plot(xs, [v if v else nan for v in kj26], color="#1565C0", lw=1.2, label="基准线(26)")
        ax.plot(xs, [v if v else nan for v in sa], color="#2E7D32", lw=1.0, ls="--", label="先行A")
        ax.plot(xs, [v if v else nan for v in sb], color="#EF6C00", lw=1.0, ls="--", label="先行B")
        top = [(max(a, b) if (a and b) else None) for a, b in zip(sa, sb)]
        bot = [(min(a, b) if (a and b) else None) for a, b in zip(sa, sb)]
        ax.fill_between(xs, [v if v else nan for v in bot], [v if v else nan for v in top],
                        color="#A5D6A7", alpha=0.35, label="云层")
        # 模型1 信号（三役好转）
        sig = model1_signals(closes, tk9, kj26, sa, sb)
        buy_x = [i for i, s in enumerate(sig) if s and s["ok"]]
        if buy_x:
            ax.scatter(buy_x, [lows[i] * 0.985 for i in buy_x], marker="^", s=46,
                       color="#C62828", label=f"模型1 信号({len(buy_x)})", zorder=5)
        # 压力阻力线
        hi60, lo60 = max(highs[-60:]), min(lows[-60:])
        ax.axhline(hi60, color="#B71C1C", ls=":", lw=1.0, label=f"压力 {hi60:.2f}")
        ax.axhline(lo60, color="#1B5E20", ls=":", lw=1.0, label=f"支撑 {lo60:.2f}")
        c0, h0, l0 = closes[-1], highs[-1], lows[-1]
        p = (h0 + l0 + c0) / 3
        ax.axhline(2 * p - l0, color="#6A1B9A", ls="-.", lw=0.9,
                   label=f"R1 {2 * p - l0:.2f}")
        ax.axhline(2 * p - h0, color="#00897B", ls="-.", lw=0.9,
                   label=f"S1 {2 * p - h0:.2f}")
        ax.legend(fontsize=8, frameon=False, ncol=4, loc="upper left")
        ax.grid(alpha=0.25, linestyle=":")
        ax.tick_params(labelsize=9)
        ax.set_title(f"{self.name} 一目均衡（转换/基准/先行带 + 模型1 三役好转 + 压力阻力）",
                     fontsize=11, loc="left")
        # 附图：MACD + 成交量
        dif, dea, hist = _macd(closes)
        axm.bar(xs, hist, color=[RED if v >= 0 else GREEN for v in hist], width=0.7)
        axm.plot(xs, dif, color="#1565C0", lw=1.0, label="DIF")
        axm.plot(xs, dea, color="#EF6C00", lw=1.0, label="DEA")
        axm.axhline(0, color="#90A4AE", lw=0.7)
        axm.legend(fontsize=7, frameon=False, ncol=3, loc="upper left")
        axm.set_ylabel("MACD", fontsize=8)
        axm.tick_params(labelsize=8)
        axm.grid(alpha=0.2, linestyle=":")
        vols = [float(r.get("volume") or 0) / 1e8 for r in rows]
        axv.bar(xs, vols, color=[RED if closes[i] >= float(rows[i]["open"]) else GREEN
                                for i in range(len(rows))], width=0.7)
        axv.set_ylabel("量(亿)", fontsize=8)
        axv.tick_params(labelsize=8)
        axv.grid(alpha=0.2, linestyle=":")
        self._xticks(axv, dates)
        s = sig[-1] or {}
        state = []
        state.append("①转换>基准 " + ("✅" if s.get("c1") else "❌"))
        state.append("②收盘>云层 " + ("✅" if s.get("c2") else "❌"))
        state.append("③迟行>26日前 " + ("✅" if s.get("c3") else "❌"))
        verdict = ("模型1 成立（三役好转，趋势偏多）" if s.get("ok")
                   else f"模型1 {s.get('hits', 0)}/3 条件满足，尚未完全成立")
        self.lb_ichi.configure(text=f"☁ {verdict}｜" + "｜".join(state) +
                                    f"｜云层 {bot[-1]:.2f}~{top[-1]:.2f}｜"
                                    f"压力 {hi60:.2f} / 支撑 {lo60:.2f}")
        canvas.draw_idle()

    # ---------- 🧬 生态位 ----------
    def _draw_eco(self):
        rows = self.rows
        fig, canvas = self._new_fig(self.h_eco, height=10.6)
        if len(rows) < 30:
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, "日线数据不足", ha="center", fontsize=12)
            ax.axis("off")
            canvas.draw_idle()
            return
        gs = fig.add_gridspec(5, 1, height_ratios=[3.0, 1.0, 1.0, 1.0, 1.0],
                              hspace=0.18, left=0.08, right=0.97,
                              top=0.955, bottom=0.055)
        ax = fig.add_subplot(gs[0])          # 主图：生态位 K 线
        axm = fig.add_subplot(gs[1], sharex=ax)   # 附图①：融资
        axb = fig.add_subplot(gs[2], sharex=ax)   # 附图②：上证 6060 乖离度
        axw = fig.add_subplot(gs[3], sharex=ax)   # 附图③：宽广度
        axc = fig.add_subplot(gs[4], sharex=ax)   # 附图④：主力成本线
        nan = float("nan")
        closes = [float(r["close"]) for r in rows]
        dates = [str(r["day"])[:10] for r in rows]
        xs = list(range(len(rows)))
        self._candles(ax, rows)
        ma20 = _ma(closes, 20)
        ax.plot(xs, [v if v else nan for v in ma20], color="#EF6C00",
                lw=1.4, label="MA20")
        n = min(60, len(closes))
        win = closes[-n:]
        lo, hi = min(win), max(win)
        q20 = sorted(win)[int(n * 0.2)]
        q80 = sorted(win)[int(n * 0.8)]
        ax.axhspan(q20, q80, color="#E3F2FD", alpha=0.6, label=f"生态位舒适区 {q20:.2f}~{q80:.2f}")
        ax.axhline(hi, color="#B71C1C", ls="--", lw=1.0, label=f"{n}日高 {hi:.2f}")
        ax.axhline(lo, color="#1B5E20", ls="--", lw=1.0, label=f"{n}日低 {lo:.2f}")
        cur = closes[-1]
        pos = (cur - lo) / (hi - lo) * 100 if hi > lo else 50
        ax.axhline(cur, color="#6A1B9A", lw=1.0, ls=":", label=f"现价 {cur:.2f}")
        zone = ("高位区（追高风险大）" if pos >= 80
                else ("低位区（生态位修复机会）" if pos <= 20 else "中位区（生态位健康）"))
        above = bool(ma20[-1] and cur > ma20[-1])
        ax.set_title(f"{self.name} 生态位 K线（{n}日分位 {pos:.0f}% · "
                     f"{'MA20 上方' if above else 'MA20 下方'} · {zone}）",
                     fontsize=11, loc="left")
        ax.legend(fontsize=8, frameon=False, ncol=3, loc="upper left")
        ax.grid(alpha=0.25, linestyle=":")
        ax.tick_params(labelsize=9)
        ax.tick_params(labelbottom=False)

        # ── 附图① 融资：余额(线) + 融资买入额(柱，右轴) ──
        mdata = self._margin_cache.get(self.symbol) or []
        md = {str(x["date"])[:10]: x for x in mdata}
        if md:
            bal = [md[d]["bal"] if d in md else nan for d in dates]
            buy = [md[d]["buy"] if d in md else nan for d in dates]
            axm.plot(xs, bal, color="#1565C0", lw=1.4, label="融资余额(亿)")
            axm.set_ylabel("融资余额(亿)", fontsize=7, color="#1565C0")
            ax_b = axm.twinx()
            ax_b.bar(xs, [v if v == v else 0 for v in buy], width=0.7,
                     color="#90CAF9", alpha=0.8, label="融资买入额(亿)")
            ax_b.set_ylabel("买入(亿)", fontsize=7, color="#42A5F5")
            ax_b.tick_params(labelsize=7, colors="#64B5F6")
            axm.legend(fontsize=7, frameon=False, loc="upper left", ncol=2)
        else:
            axm.text(0.5, 0.5, "融资明细加载中…（交易所每日明细）",
                     transform=axm.transAxes, ha="center", va="center",
                     fontsize=8, color="#90A4AE")
            axm.set_ylabel("融资", fontsize=7)

        # ── 附图② 上证 6060 乖离度（60分钟收盘 vs 60根MA，取每日最后一根）──
        ctx = _MKT
        if not ctx["bias"] and not ctx["loading"]:
            threading.Thread(
                target=lambda: (_mkt_context(), self._ui(self._draw_eco)),
                daemon=True).start()
        bias = ctx["bias"]
        bs = [bias.get(d, nan) for d in dates]
        axb.axhline(0, color="#90A4AE", lw=0.7)
        for _y, _c in ((3, "#C62828"), (-3, "#2E7D32")):
            axb.axhline(_y, color=_c, ls=":", lw=0.7, alpha=0.7)
        if any(v == v for v in bs):
            _lastb = next((v for v in reversed(bs) if v == v), nan)
            axb.plot(xs, bs, color="#6A1B9A", lw=1.3,
                     label=f"上证6060乖离 {_lastb:+.2f}%")
            axb.fill_between(xs, 0, [v if v == v else 0 for v in bs],
                             color="#CE93D8", alpha=0.25)
            axb.legend(fontsize=7, frameon=False, loc="upper left")
        else:
            axb.text(0.5, 0.5, "上证6060乖离加载中…",
                     transform=axb.transAxes, ha="center", va="center",
                     fontsize=8, color="#90A4AE")
        axb.set_ylabel("6060乖离%", fontsize=7)

        # ── 附图③ 宽广度：行业+宽基指数站上 MA20 占比 ──
        bw = [ctx["breadth"].get(d, nan) for d in dates]
        axw.axhline(50, color="#90A4AE", ls="--", lw=0.8)
        if any(v == v for v in bw):
            _lastw = next((v for v in reversed(bw) if v == v), nan)
            axw.plot(xs, bw, color="#00897B", lw=1.4,
                     label=f"宽广度 {_lastw:.0f}%（50% 为多空分界）")
            axw.fill_between(xs, 50, [v if v == v else 50 for v in bw],
                             color="#80CBC4", alpha=0.35)
            axw.legend(fontsize=7, frameon=False, loc="upper left")
        else:
            axw.text(0.5, 0.5, "宽广度加载中…（行业+宽基指数）",
                     transform=axw.transAxes, ha="center", va="center",
                     fontsize=8, color="#90A4AE")
        axw.set_ylim(0, 100)
        axw.set_ylabel("宽广度%", fontsize=7)

        # ── 附图④ 主力成本线（近 60 日成交量加权均价）──
        cost = _cost_line(rows)
        axc.plot(xs, closes, color="#B0BEC5", lw=0.9, label="收盘")
        axc.plot(xs, [v if v else nan for v in cost], color="#EF6C00",
                 lw=1.5, label="主力成本(60日)")
        c_last = cost[-1] if cost else None
        if c_last:
            dev = (cur / c_last - 1) * 100
            axc.set_title(f"主力成本线：现价 {cur:.2f} / 成本 {c_last:.2f}"
                          f"（乖离 {dev:+.2f}%）",
                          fontsize=9, loc="left", color="#37474F")
        axc.legend(fontsize=7, frameon=False, loc="upper left", ncol=2)
        axc.set_ylabel("价格", fontsize=7)

        for _a in (axm, axb, axw):
            _a.tick_params(labelsize=8)
            _a.tick_params(labelbottom=False)
            _a.grid(alpha=0.2, linestyle=":")
        axc.tick_params(labelsize=8)
        axc.grid(alpha=0.2, linestyle=":")
        try:
            canvas.get_tk_widget().bind(
                "<MouseWheel>",
                lambda e: self.eco_scroll.yview_scroll(
                    -1 if e.delta > 0 else 1, "units"))
        except Exception:
            pass
        self._xticks(axc, dates)

        _m_bal = md.get(dates[-1], {}).get("bal") if md else None
        _b_last = next((v for v in reversed(bs) if v == v), None)
        _w_last = next((v for v in reversed(bw) if v == v), None)
        _dev = (cur / c_last - 1) * 100 if c_last else None
        _parts = [f"🧬 生态位：现价 {cur:.2f}，{n}日分位 {pos:.0f}%（{zone}）；"
                  f"{'仍在 MA20 上方，生态位未逆转' if above else '已跌破 MA20，生态位逆转'}；"
                  f"舒适区 {q20:.2f}~{q80:.2f}（回落至下沿可视作低吸区，上沿视作减仓区）"]
        _sub = []
        if _m_bal is not None:
            _sub.append(f"融资余额 {_m_bal:.2f} 亿")
        if _b_last is not None:
            _sub.append(f"上证6060乖离 {_b_last:+.2f}%")
        if _w_last is not None:
            _sub.append(f"宽广度 {_w_last:.0f}%")
        if _dev is not None:
            _sub.append(f"主力成本乖离 {_dev:+.2f}%")
        if _sub:
            _parts.append("附图：" + "｜".join(_sub))
        self.lb_eco.configure(text="\n".join(_parts))
        canvas.draw_idle()

    # ---------- 📰 资讯 ----------
    def _fill_news(self, news, tags):
        self.tv_news.delete(*self.tv_news.get_children())
        self.news = news
        for n, t in zip(news, tags):
            self.tv_news.insert("", "end", values=(n["title"], t),
                                tags=("up" if t == "正面" else
                                      ("dn" if t == "负面" else "mid"),))
        self.tv_news.tag_configure("up", foreground=RED)
        self.tv_news.tag_configure("dn", foreground=GREEN)
        self.tv_news.tag_configure("mid", foreground="#78909C")
        self.tx_news.delete("1.0", "end")
        pos, neg = tags.count("正面"), tags.count("负面")
        self.tx_news.insert("end", f"{self.name} 近 {len(news)} 条资讯："
                                   f"正面 {pos} / 负面 {neg} / 中性 {len(tags) - pos - neg}\n\n",
                            "h")
        self.tx_news.insert("end", "☞ 单击左侧标题：右下抓取并显示原文正文；"
                                   "双击标题或链接：用浏览器打开原文。\n", "meta")

    def _on_news(self, _e=None):
        sel = self.tv_news.selection()
        if not sel or not getattr(self, "news", None):
            return
        i = self.tv_news.index(sel[0])
        if i >= len(self.news):
            return
        n = self.news[i]
        self._cur_url = n["url"]
        tag = self.tv_news.item(sel[0])["values"][1]
        self._cur_tag = tag
        self.tx_news.delete("1.0", "end")
        self.tx_news.insert("end", "⏳ 正在采集原文正文…\n", "meta")
        threading.Thread(target=self._job_body,
                         args=(n["url"], n["title"], tag), daemon=True).start()

    def _job_body(self, url, title, tag):
        body = fetch_article(url)

        def show():
            if getattr(self, "_cur_url", "") != url:
                return
            self.tx_news.delete("1.0", "end")
            # 只显示原文正文
            if body:
                self.tx_news.insert("end", body, "body")
            else:
                self.tx_news.insert("end", "⚠️ 原文正文采集失败（可能为跳转页/付费页），"
                                           "可双击此处用浏览器打开原文。\n", "meta")

        self._ui(show)

    def _open_news_url(self, _e=None):
        url = getattr(self, "_cur_url", "")
        if not url:
            return
        try:
            webbrowser.open(url)
        except Exception as e:
            print(f"[资讯] 打开链接失败: {e}", flush=True)
