"""📐 K线 Tab（指数日走势形态统计弹窗）

展示当前标的日K + ENE 轨道 + 附图指标（KDJ/MACD/RSI），
并可叠加各种指数/ETF 的 6060 乖离、广度（及宏观资金走势）下拉附图。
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
_RED = "#ef5350"

_POOL_CACHE: dict[str, tuple] = {}
_POOL_TTL = 900
_LOCK = threading.Lock()

# 指数/ETF 主力成本可选标的：(代码, 类型)
COST_OPTIONS = {
    "上证指数": ("000001", "index"),
    "深证成指": ("399001", "index"),
    "创业板指": ("399006", "index"),
    "沪深300": ("000300", "index"),
    "上证50": ("000016", "index"),
    "中证500": ("000905", "index"),
    "中证1000": ("000852", "index"),
    "中证2000": ("932000", "index"),
    "科创50": ("000688", "index"),
    "510300 沪深300ETF": ("510300", "etf"),
    "510050 上证50ETF": ("510050", "etf"),
    "510500 中证500ETF": ("510500", "etf"),
    "512100 中证1000ETF": ("512100", "etf"),
    "159915 创业板ETF": ("159915", "etf"),
    "588000 科创50ETF": ("588000", "etf"),
    "512880 证券ETF": ("512880", "etf"),
    "512480 半导体ETF": ("512480", "etf"),
    "515790 光伏ETF": ("515790", "etf"),
    "512690 酒ETF": ("512690", "etf"),
    "512010 医药ETF": ("512010", "etf"),
    "512660 军工ETF": ("512660", "etf"),
    "512800 银行ETF": ("512800", "etf"),
    "513050 中概互联网ETF": ("513050", "etf"),
}


class KlineTab:
    def __init__(self, parent, win, app=None):
        self.win = win
        self.app = app
        self.q = queue.Queue()
        self.code = None
        self.name = ""
        self.kind = "stock"
        self.df = None
        self.loading_code = None
        self.pool_data = {}
        self.pool_busy = set()
        self.extras = []
        self.cost_items = []
        self.cost_data = {}
        self.cost_busy = set()
        self.ind_vars = {}
        self.refresh_cb = None
        self.open_quant_cb = None
        self._build(parent)
        try:
            win.after(150, self._pump)
        except Exception:
            pass

    # ── UI ──
    def _build(self, parent):
        self.frame = parent
        bar = tk.Frame(parent, bg="#E3F2FD")
        bar.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.name_var = tk.StringVar(value="请选择标的后查看 K线")
        tk.Label(bar, textvariable=self.name_var, font=("", 12, "bold"),
                 bg="#E3F2FD", fg="#0D47A1").pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="🔄 刷新", bg="#FFFFFF", fg="black",
                  command=self._manual_refresh).pack(side=tk.RIGHT, padx=6)

        def _open_hf():
            """⚡ 当前 K 线标的 → 高频参与度弹窗"""
            try:
                from ui.hf_participation import show_hf_participation
            except Exception:
                from src.ui.hf_participation import show_hf_participation
            show_hf_participation(self.win, [], mode="kline",
                                  focus=getattr(self, "code", None),
                                  name=getattr(self, "name", "") or "")
        tk.Button(bar, text="⚡ 高频参与度", bg="#00897B", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=_open_hf).pack(side=tk.RIGHT, padx=4)
        self.status_var = tk.StringVar(value="")
        tk.Label(bar, textvariable=self.status_var, font=("", 9),
                 bg="#E3F2FD", fg="#546E7A").pack(side=tk.RIGHT, padx=6)

        bar2 = tk.Frame(parent, bg="#E3F2FD")
        bar2.pack(fill=tk.X, padx=6, pady=(0, 4))
        tk.Label(bar2, text="附图:", bg="#E3F2FD", font=("", 10)).pack(
            side=tk.LEFT, padx=(6, 2))
        for nm in ("KDJ", "MACD", "RSI", "风警线", "融资余额", "资金流",
                   "主力成本", "缠论"):
            v = tk.BooleanVar(value=(nm == "KDJ"))
            self.ind_vars[nm] = v
            tk.Checkbutton(bar2, text=nm, variable=v, bg="#E3F2FD",
                           activebackground="#E3F2FD", font=("", 10),
                           command=self._redraw).pack(side=tk.LEFT, padx=3)

        tk.Label(bar2, text="  指数/ETF 乖离·广度:", bg="#E3F2FD",
                 font=("", 10)).pack(side=tk.LEFT, padx=(10, 2))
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
                     values=list(self.pool_options), width=20).pack(
            side=tk.LEFT, padx=4)
        tk.Button(bar2, text="＋ 添加/移除", bg="#FFFFFF", fg="black",
                  command=self._toggle_pool).pack(side=tk.LEFT, padx=3)
        tk.Button(bar2, text="清空", bg="#FFFFFF", fg="black",
                  command=self._clear_pool).pack(side=tk.LEFT, padx=2)
        self.chips_var = tk.StringVar(value="已加: 无")
        tk.Label(bar2, textvariable=self.chips_var, font=("", 9),
                 bg="#E3F2FD", fg="#E65100").pack(side=tk.LEFT, padx=8)

        bar2b = tk.Frame(parent, bg="#E3F2FD")
        bar2b.pack(fill=tk.X, padx=6, pady=(0, 4))
        tk.Label(bar2b, text="指数/ETF 主力成本:", bg="#E3F2FD",
                 font=("", 10)).pack(side=tk.LEFT, padx=(6, 2))
        self.cost_var = tk.StringVar(value="沪深300")
        ttk.Combobox(bar2b, textvariable=self.cost_var, state="readonly",
                     values=list(COST_OPTIONS), width=20).pack(
            side=tk.LEFT, padx=4)
        tk.Button(bar2b, text="＋ 添加/移除", bg="#FFFFFF", fg="black",
                  command=self._toggle_cost).pack(side=tk.LEFT, padx=3)
        self.cost_chips = tk.StringVar(value="已加成本: 无")
        tk.Label(bar2b, textvariable=self.cost_chips, font=("", 9),
                 bg="#E3F2FD", fg="#6A1B9A").pack(side=tk.LEFT, padx=8)

        bar3 = tk.Frame(parent, bg="#E8F5E9")
        bar3.pack(fill=tk.X, padx=6, pady=(0, 4))
        self.quant_var = tk.StringVar(value="量化: 待计算")
        tk.Label(bar3, textvariable=self.quant_var, font=("", 11, "bold"),
                 bg="#E8F5E9", fg="#1B5E20").pack(side=tk.LEFT, padx=8)
        tk.Button(bar3, text="🧮 完整量化", bg="#FFFFFF", fg="black",
                  command=self._open_quant).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar3, text="❓ 量化说明", bg="#FFFFFF", fg="black",
                  command=self._show_quant_help).pack(side=tk.RIGHT, padx=4)

        host = tk.Frame(parent, bg=_BG)
        host.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.fig = Figure(figsize=(8.6, 5.6), dpi=100, facecolor=_BG)
            self.canvas = FigureCanvasTkAgg(self.fig, host)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            ax = self.fig.add_subplot(111)
            ax.set_facecolor(_BG)
            ax.axis("off")
            ax.text(.5, .5, "选择标的后加载日K、附图指标与 6060 乖离/广度",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=11, fontname="PingFang SC")
            self.canvas.draw()
        except Exception:
            traceback.print_exc()
            self.fig = self.canvas = None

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

    # ── 对外 ──
    def _manual_refresh(self):
        if self.refresh_cb is not None:
            try:
                self.refresh_cb()
                return
            except Exception:
                traceback.print_exc()
        if self.code:
            self.show_stock(self.name, self.code, self.kind, force=True)
        else:
            self.status_var.set("请先在顶部标的框选择股票/指数/ETF")

    def set_status(self, text):
        self.status_var.set(text)

    def _open_quant(self):
        if self.open_quant_cb is not None:
            try:
                self.open_quant_cb()
                return
            except Exception:
                traceback.print_exc()
        self.set_status("请切换到「🧮 量化」Tab 查看完整因子")

    def _show_quant_help(self):
        txt = (
            "K线量化摘要说明\n\n"
            "这里的评分与日K图上看到的趋势一致，便于把「看图」和「量化」对应起来：\n\n"
            "· 趋势：MA20>MA60>MA250 为多头排列（100分），反之为空头（0分）。\n"
            "· 20日动量：近20日涨跌幅，>5% 强，0~5% 偏强，-5%~0% 偏弱。\n"
            "· RSI14：>75 过热、<30 超卖。\n"
            "· 量能比：近5日均量 / 近20日均量，>1.3 放量，<0.8 缩量。\n"
            "· 20日乖离：收盘相对MA20的偏离，>8% 注意回归。\n\n"
            "与K线图的操作对应：\n"
            "· 评分≥70 且价格回踩MA20不破 → 可分批加仓；\n"
            "· 跌破MA20且量能放大 → 先减一档；\n"
            "· RSI>75 且乖离过大 → 不追高，冲高止盈；\n"
            "· 空头排列（趋势0分）→ 反弹不过MA20以减仓为主。\n\n"
            "完整评分（含大盘联动、相对强弱、量能、估值与基本面）"
            "请点「🧮 完整量化」或切换到「🧮 量化」Tab。\n"
            "评分为规则化参考，不构成投资建议。"
        )
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(self.win, "📐 K线量化说明", txt,
                        initial_size=16, width=900, height=680)

    def show_stock(self, name, code, kind="stock", force=False):
        if not code:
            return
        kind = {"自动": "stock", "个股": "stock", "指数": "index",
                "ETF": "etf"}.get(kind, kind or "stock")
        same = (code == self.code and kind == self.kind)
        self.code, self.kind = code, kind
        if name:
            self.name = name
        if not same:
            self.df = None
            try:
                self.quant_var.set("量化: 计算中…")
            except Exception:
                pass
            if self.fig is not None:
                try:
                    self.fig.clear()
                    ax = self.fig.add_subplot(111)
                    ax.set_facecolor(_BG)
                    ax.axis("off")
                    ax.text(.5, .5,
                            f"正在加载 {self.name or code}（{code}）日K…",
                            transform=ax.transAxes, ha="center", va="center",
                            color=_DIM, fontsize=12,
                            fontname="PingFang SC")
                    self.canvas.draw()
                except Exception:
                    traceback.print_exc()
        self.name_var.set(f"{self.name or code}（{code}）· 日K")
        if same and self.df is not None and not force:
            return
        if same and self.loading_code == code and not force:
            return
        self.loading_code = code
        self.status_var.set("⏳ 加载日K…")

        def worker():
            df = None
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                df = fetch_kline(code, kind, days=260)
            except Exception:
                traceback.print_exc()
            self.q.put(lambda: self._apply_df(code, df))
        threading.Thread(target=worker, daemon=True).start()

    def _apply_df(self, code, df):
        if code != self.code:
            return
        self.loading_code = None
        if df is None or len(df) == 0:
            self.status_var.set("❌ 日K获取失败，请稍后重试")
            return
        self.df = df
        self._redraw()
        self.status_var.set(
            f"✅ 日K {len(df)} 根 · 最新 {str(df['date'].iloc[-1])[:10]}")
        try:
            try:
                from ui.quant_tab import quick_score
            except Exception:
                from src.ui.quant_tab import quick_score
            q = quick_score(df)
            trend = ("多头" if q["arr"] == 100 else
                     "空头" if q["arr"] == 0 else "纠缠")
            mom = ("强" if q["ret20"] > 5 else "偏强" if q["ret20"] > 0
                   else "偏弱" if q["ret20"] > -5 else "弱")
            self.quant_var.set(
                f"量化: 评分 {q['score']:.0f} · 趋势{trend} · "
                f"20日动量 {q['ret20']:+.1f}%（{mom}）· "
                f"RSI {q['rsi']:.0f} · 量能比 {q['vr']:.2f} · "
                f"20日乖离 {q['dev20']:+.1f}%")
        except Exception:
            traceback.print_exc()

    # ── 绘图 ──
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
            inds += [f"成本·{l}" for l in self.cost_items]
            if not inds:
                inds = ["KDJ"]
            title = (f"{self.name or ''}（{self.code or ''}）· 日K · "
                     f"ENE(25,6,6)")
            draw_ene_chart(self.fig, self.df, inds, title, self.pool_data,
                           cost_data=self.cost_data)
            self.canvas.draw()
            # 双击附图 → 放大弹窗（每次重绘重新绑定，避免重复回调）
            try:
                if getattr(self, "_popup_cid", None):
                    self.canvas.mpl_disconnect(self._popup_cid)
            except Exception:
                pass
            try:
                try:
                    from ui.subplot_popup import enable_subplot_popup
                except Exception:
                    from src.ui.subplot_popup import enable_subplot_popup
                _dates = ([str(v)[:10] for v in self.df["date"].values]
                          if "date" in self.df.columns else None)
                self._popup_cid = enable_subplot_popup(
                    self.canvas, self.fig,
                    main_axes=lambda ax: bool(self.fig.axes) and ax is self.fig.axes[0],
                    dates=_dates, title=f"{self.name or ''} 附图")
            except Exception:
                self._popup_cid = None
        except Exception:
            traceback.print_exc()

    # ── 指数/ETF 附图 ──
    def _toggle_pool(self):
        label = self.pool_var.get()
        item = self.pool_options.get(label)
        if not item:
            return
        spec = item[1]
        tags = [label + "走势"] if spec.startswith("MACRO:") else [
            label + "乖离", label + "广度"]
        present = [t for t in tags if t in [e[0] for e in self.extras]]
        if present:
            self.extras = [e for e in self.extras if e[0] not in tags]
        else:
            base = sum(1 for v in self.ind_vars.values() if v.get())
            if base + len(self.extras) + len(self.cost_items) + len(tags) > 5:
                self.status_var.set("⚠️ 附图已满(最多5个)，请先移除")
                return
            for t in tags:
                if t not in [e[0] for e in self.extras]:
                    self.extras.append((t, spec))
            self._ensure_pool(label, spec)
        self.chips_var.set(
            "已加: " + ("、".join(l for l, _ in self.extras) or "无"))
        self._redraw()

    def _clear_pool(self):
        self.extras = []
        self.chips_var.set("已加: 无")
        self._redraw()

    def _ensure_pool(self, label, spec):
        if label in self.pool_data or label in self.pool_busy:
            return
        hit = _POOL_CACHE.get(label)
        if hit and time.time() - hit[0] < _POOL_TTL:
            self.pool_data[label] = hit[1]
            return
        self.pool_busy.add(label)
        self.status_var.set(f"⏳ 加载 {label} 6060 数据…")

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
                    self.status_var.set(f"✅ {label} 已加载")
                else:
                    self.status_var.set(f"❌ {label} 数据加载失败")
                self._redraw()
            self.q.put(done)
        threading.Thread(target=worker, daemon=True).start()

    # ── 指数/ETF 主力成本附图 ──
    def _toggle_cost(self):
        label = self.cost_var.get()
        if not label or label not in COST_OPTIONS:
            return
        if label in self.cost_items:
            self.cost_items.remove(label)
        else:
            base = sum(1 for v in self.ind_vars.values() if v.get())
            if base + len(self.extras) + len(self.cost_items) + 1 > 5:
                self.status_var.set("⚠️ 附图已满(最多5个)，请先移除")
                return
            self.cost_items.append(label)
            code, kind = COST_OPTIONS[label]
            self._ensure_cost(label, code, kind)
        self.cost_chips.set(
            "已加成本: " + ("、".join(self.cost_items) or "无"))
        self._redraw()

    def _ensure_cost(self, label, code, kind):
        if label in self.cost_data or label in self.cost_busy:
            return
        self.cost_busy.add(label)
        self.status_var.set(f"⏳ 加载 {label} 主力成本…")

        def worker():
            df = None
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                df = fetch_kline(code, kind, days=260)
            except Exception:
                traceback.print_exc()

            def done():
                self.cost_busy.discard(label)
                if df is not None and len(df):
                    self.cost_data[label] = df
                    self.status_var.set(f"✅ {label} 主力成本已加载")
                else:
                    self.cost_items = [x for x in self.cost_items
                                       if x != label]
                    self.cost_chips.set(
                        "已加成本: " + ("、".join(self.cost_items) or "无"))
                    self.status_var.set(f"❌ {label} 数据加载失败")
                self._redraw()
            self.q.put(done)
        threading.Thread(target=worker, daemon=True).start()