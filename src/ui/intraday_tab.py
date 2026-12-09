"""⏱️ 分时 Tab（指数日走势形态统计弹窗）

分时主图：价格 / 分时均价线(VWAP) / 昨收 / 操盘计划支撑压力
附图可选：成交量、资金净流入(估算)、指数形态对比
另附：做T建议（趋势阶段 + 早盘15分钟 + 均价线 + 时间窗口）、❓做T技巧弹窗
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
_GREEN = "#26a69a"

_CACHE: dict[str, tuple] = {}
_TTL = 60
_LOCK = threading.Lock()

_CMP_OPTIONS = {
    "上证指数": "sh000001",
    "深证成指": "sz399001",
    "创业板指": "sz399006",
    "科创50": "sh000688",
    "沪深300": "sh000300",
    "半导体ETF": "sh512480",
    "证券ETF": "sh512880",
}

_SLOTS = ["10:00", "10:30", "11:00", "11:30",
          "13:30", "14:00", "14:30", "15:00"]
_SLOT_POS = [30, 60, 90, 120, 150, 180, 210, 240]
_HH_CACHE: dict[str, tuple] = {}
_HH_TTL = 600


def fetch_halfhour(code, kind="stock", force=False) -> list:
    """近约250个交易日的半小时收盘路径（相对前收盘的累计涨跌幅）"""
    key = f"{kind}:{code}"
    now = time.time()
    with _LOCK:
        hit = _HH_CACHE.get(key)
        if hit and not force and now - hit[0] < _HH_TTL:
            return hit[1]
    rows = []
    try:
        import datetime as _dt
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
                if len(slots) < len(_SLOTS):
                    continue
                wd = "一二三四五六日"[_dt.date.fromisoformat(d).weekday()]
                rows.append({
                    "date": d, "wd": wd,
                    "vals": {s: (slots[s] / pc - 1) * 100 for s in _SLOTS},
                })
    except Exception:
        traceback.print_exc()
    if rows:
        with _LOCK:
            _HH_CACHE[key] = (now, rows)
    return rows


def _analog_select(rows, today_vals, k=10):
    """按已完成半小时路径做相似度匹配，返回 (类比日列表, 距离)"""
    if not rows:
        return [], []
    done = [s for s in _SLOTS if s in (today_vals or {})]
    today_date = None
    for r in rows:
        if r["vals"] == today_vals:
            today_date = r["date"]
    cands = [r for r in rows if r["date"] != today_date] or rows

    if done:
        def _dist(r):
            d = ws = 0.0
            for i, s in enumerate(done):
                v = r["vals"].get(s)
                if v is None:
                    continue
                w = 1.0 + i * 0.35
                d += (v - today_vals[s]) ** 2 * w
                ws += w
            return (d / ws) ** 0.5 if ws else 9.9
        ranked = sorted(cands, key=_dist)[:k]
        dists = [_dist(r) for r in ranked]
    else:
        ranked = cands[-k:]
        dists = [1.0] * len(ranked)
    return ranked, dists


def _analog_stats(rows):
    """所选类比日的收盘/低点分布与下一半小时概率"""
    if not rows:
        return None
    import statistics as _st
    closes = [r["vals"].get("15:00") for r in rows
              if r["vals"].get("15:00") is not None]
    lows = [min(r["vals"].values()) for r in rows if r["vals"]]
    if not closes:
        return None
    closes_sorted = sorted(closes)
    n = len(closes_sorted)

    def _q(p):
        idx = max(0, min(n - 1, int(round((n - 1) * p))))
        return closes_sorted[idx]

    return {"n": len(rows), "exp_close": sum(closes) / len(closes),
            "q25": _q(.25), "q75": _q(.75),
            "exp_low": sum(lows) / len(lows) if lows else None}


def _tq_symbol(code: str, kind="stock") -> str:
    if kind == "index":
        return ("sz" if code.startswith(("399", "899")) else "sh") + code
    if code.startswith("6") or code.startswith("5"):
        return "sh" + code
    if code.startswith(("4", "8")):
        return "bj" + code
    return "sz" + code


def fetch_minute(code: str, kind="stock", force=False, symbol=None) -> dict:
    key = f"{kind}:{code}:{symbol or ''}"
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and not force and now - hit[0] < _TTL:
            return hit[1]
    import requests
    sym = symbol or _tq_symbol(code, kind)
    out = {"symbol": sym, "date": "", "prev": None, "times": [],
           "prices": [], "vols": [], "amts": []}
    try:
        r = requests.get(
            "https://web.ifzq.gtimg.cn/appstock/app/minute/query",
            params={"code": sym}, timeout=10)
        d = r.json()
        node = (d.get("data") or {}).get(sym) or {}
        dd = node.get("data") or {}
        out["date"] = str(dd.get("date") or "")
        qt = (node.get("qt") or {}).get(sym) or []
        if len(qt) > 4:
            try:
                out["prev"] = float(qt[4])
            except Exception:
                pass
        prev_cum_v, prev_cum_a = 0.0, 0.0
        for item in dd.get("data") or []:
            p = str(item).split()
            if len(p) < 4:
                continue
            hhmm = p[0]
            try:
                t = int(hhmm)
            except Exception:
                continue
            if not ((930 <= t <= 1130) or (1300 <= t <= 1500)):
                continue
            try:
                price = float(p[1])
                cum_v = float(p[2])
                cum_a = float(p[3])
            except Exception:
                continue
            vol = max(0.0, cum_v - prev_cum_v)
            prev_cum_v, prev_cum_a = cum_v, cum_a
            out["times"].append(f"{hhmm[:2]}:{hhmm[2:]}")
            out["prices"].append(price)
            out["vols"].append(vol)
            out["amts"].append(cum_a)
        if out["prev"] is None and out["prices"]:
            out["prev"] = out["prices"][0]
    except Exception:
        traceback.print_exc()
    with _LOCK:
        _CACHE[key] = (now, out)
    return out


def _vwap(data):
    vols = []
    cum = 0.0
    for v in data["vols"]:
        cum += v
        vols.append(cum)
    out = []
    for i, cv in enumerate(vols):
        shares = cv * 100.0
        if shares <= 0:
            out.append(data["prices"][i] if i < len(data["prices"]) else None)
        else:
            out.append(data["amts"][i] / shares)
    return out


def _daily_plan(code, kind):
    """由日K推导趋势阶段 / 支撑压力 / 做T区间"""
    try:
        try:
            from ui.tab_index_pattern import fetch_kline
        except Exception:
            from src.ui.tab_index_pattern import fetch_kline
        df = fetch_kline(code, kind, days=80)
        if df is None or len(df) < 25:
            return None
        close = df["close"].astype(float)
        ma5 = close.rolling(5).mean().iloc[-1]
        ma10 = close.rolling(10).mean().iloc[-1]
        ma20s = close.rolling(20).mean()
        ma20 = ma20s.iloc[-1]
        slope = (ma20s.iloc[-1] / ma20s.iloc[-6] - 1) * 100 \
            if len(ma20s) > 6 else 0
        last = df.iloc[-1]
        p = float(last["close"])
        if p < ma20 and slope < -0.5:
            stage = "下降"
        elif p > ma20 and slope > 0.5:
            stage = "上升"
        else:
            stage = "震荡"
        support = float(last["low"])
        pressure = float(last["high"])
        if not (p > 0 and support > 0 and pressure > 0):
            return None
        if support > pressure:
            support, pressure = pressure, support
        return {"stage": stage, "slope": slope, "ma5": float(ma5),
                "ma10": float(ma10), "ma20": float(ma20),
                "support": support, "pressure": pressure,
                "close": p}
    except Exception:
        traceback.print_exc()
        return None


def _build_advice(data, plan):
    prices = data["prices"]
    if not prices:
        return "⚠️ 暂无分时数据", []
    vw = _vwap(data)
    price = prices[-1]
    vwap = vw[-1] or price
    prev = data["prev"] or price
    pct = (price / prev - 1) * 100 if prev else 0.0
    stage = (plan or {}).get("stage", "未知")

    early = [(p, v) for t, p, v in zip(data["times"], prices, vw)
             if t <= "09:45"]
    early_weak = bool(early) and early[-1][0] < early[-1][1] * 0.999
    below = price < vwap * 0.999
    late = data["times"][-1] >= "14:30" if data["times"] else False

    if stage == "下降":
        rec = "❌ 下降阶段不适合做T：优先减仓/观望；只能反T（先卖后买），且底仓要足"
        color = _RED
    elif stage == "上升":
        rec = "✅ 上升阶段适合正T：回踩均价线/支撑低吸，冲压力位高抛"
        color = _GREEN
    else:
        rec = "⚪ 震荡阶段可小仓位做T：支撑低吸、压力高抛，不追涨"
        color = _GOLD

    notes = []
    # 大涨/大跌当日的针对性操作建议（直接显示在主图上）
    if pct >= 5:
        notes.append("🔥 大涨日：不追高，冲高分批高抛；做T只做反T（先卖后买）")
        color = _GREEN
    elif pct >= 3:
        notes.append("涨幅较大：不追高，等回踩均价线再考虑低吸")
    elif pct <= -5:
        notes.append("💥 大跌日：不抄底、不摊薄；反抽均价线不过先减仓")
        color = _RED
    elif pct <= -3:
        notes.append("跌幅较大：谨慎低吸，等企稳并站回均价线")
    if below:
        notes.append("当前跌破分时均价线：不宜正T，等重新站上再考虑")
    else:
        notes.append("当前运行在均价线上方：分时偏强，回踩均价线可低吸")
    if early_weak:
        notes.append("早盘15分钟未站上均价线：弱势，重仓者反抽不过均价线可减仓")
    if late:
        notes.append("14:30后不建议新开T，避免隔夜风险")
    if plan:
        notes.append(f"支撑 {plan['support']:.2f} / 压力 {plan['pressure']:.2f}"
                     f"（MA20 {plan['ma20']:.2f}，斜率 {plan['slope']:+.1f}%）")
    return rec, [f"现价 {price:.2f}（{pct:+.2f}%）· 均价 {vwap:.2f}"] + notes, color


def _strip_emoji(s):
    for e in ("✅", "❌", "⚪", "⚠️", "⚠", "🔥", "💥", "⏰", "📌"):
        s = s.replace(e, "")
    return s.strip()


class IntradayTab:
    def __init__(self, parent, win, app=None):
        self.win = win
        self.app = app
        self.q = queue.Queue()
        self.code = None
        self.name = ""
        self.kind = "stock"
        self.data = None
        self.plan = None
        self.cmp_data = None
        self.loading_code = None
        self.refresh_cb = None
        self.opt = {}
        self.hh_rows = []
        self.hh_analogs = []
        self.hh_today = None
        self.hh_sel = set()
        self.hh_busy = False
        self._axh = None
        self._sub_axes = {}
        self.quant_data = None
        self._quant_loading = None
        self.open_quant_cb = None
        self._build(parent)
        try:
            win.after(150, self._pump)
        except Exception:
            pass

    def _build(self, parent):
        self.frame = parent
        bar = tk.Frame(parent, bg="#E3F2FD")
        bar.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.name_var = tk.StringVar(value="请选择标的后查看分时")
        tk.Label(bar, textvariable=self.name_var, font=("", 12, "bold"),
                 bg="#E3F2FD", fg="#0D47A1").pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="🔄 刷新", bg="#FFFFFF", fg="black",
                  command=self._manual_refresh).pack(side=tk.RIGHT, padx=6)
        tk.Button(bar, text="⛶ 放大", bg="#FFFFFF", fg="black",
                  command=self._open_big_chart).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="❓ 做T技巧", bg="#FFFFFF", fg="#E65100",
                  command=self._show_tips).pack(side=tk.RIGHT, padx=4)
        self.status_var = tk.StringVar(value="")
        tk.Label(bar, textvariable=self.status_var, font=("", 9),
                 bg="#E3F2FD", fg="#546E7A").pack(side=tk.RIGHT, padx=6)

        bar2 = tk.Frame(parent, bg="#E3F2FD")
        bar2.pack(fill=tk.X, padx=6, pady=(0, 2))
        tk.Label(bar2, text="附图:", bg="#E3F2FD", font=("", 10)).pack(
            side=tk.LEFT, padx=(6, 2))
        specs = [("vol", "成交量", True), ("funds", "资金净流入", True),
                 ("plan", "操盘计划", True), ("cmp", "指数形态对比", False)]
        for key, label, default in specs:
            v = tk.BooleanVar(value=default)
            self.opt[key] = v
            tk.Checkbutton(bar2, text=label, variable=v, bg="#E3F2FD",
                           activebackground="#E3F2FD", font=("", 10),
                           command=self._redraw).pack(side=tk.LEFT, padx=3)
        self.cmp_var = tk.StringVar(value="上证指数")
        ttk.Combobox(bar2, textvariable=self.cmp_var, state="readonly",
                     values=list(_CMP_OPTIONS), width=10).pack(
            side=tk.LEFT, padx=4)
        tk.Button(bar2, text="应用对比", bg="#FFFFFF", fg="black",
                  command=self._reload_cmp).pack(side=tk.LEFT, padx=3)
        v = tk.BooleanVar(value=False)
        self.opt["hh"] = v
        tk.Checkbutton(bar2, text="类比半小时", variable=v, bg="#E3F2FD",
                       activebackground="#E3F2FD", font=("", 10),
                       command=self._on_hh_toggle).pack(side=tk.LEFT, padx=(8, 2))
        tk.Button(bar2, text="选择类比日", bg="#FFFFFF", fg="black",
                  command=self._pick_analog_days).pack(side=tk.LEFT, padx=2)
        v2 = tk.BooleanVar(value=False)
        self.opt["hh_main"] = v2
        tk.Checkbutton(bar2, text="主图类比", variable=v2, bg="#E3F2FD",
                       activebackground="#E3F2FD", font=("", 10),
                       command=self._on_hh_main_toggle).pack(side=tk.LEFT, padx=2)

        self.advice_var = tk.StringVar(value="选择标的后给出做T建议")
        self.advice_lbl = tk.Label(parent, textvariable=self.advice_var,
                                   font=("", 11, "bold"), bg="#FFF8E1",
                                   fg="#E65100", anchor="w", justify="left",
                                   wraplength=920)
        self.advice_lbl.pack(fill=tk.X, padx=8, pady=(2, 4))

        barq = tk.Frame(parent, bg="#E8F5E9")
        barq.pack(fill=tk.X, padx=6, pady=(0, 4))
        self.quant_var = tk.StringVar(value="量化: 待计算")
        tk.Label(barq, textvariable=self.quant_var, font=("", 10, "bold"),
                 bg="#E8F5E9", fg="#1B5E20").pack(side=tk.LEFT, padx=8)
        tk.Button(barq, text="🧮 完整量化", bg="#FFFFFF", fg="black",
                  command=self._open_quant).pack(side=tk.RIGHT, padx=3)
        tk.Button(barq, text="❓ 量化说明", bg="#FFFFFF", fg="black",
                  command=self._show_quant_help).pack(side=tk.RIGHT, padx=3)

        host = tk.Frame(parent, bg=_BG)
        host.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.fig = Figure(figsize=(8.6, 5.4), dpi=100, facecolor=_BG)
            self.canvas = FigureCanvasTkAgg(self.fig, host)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            self.canvas.mpl_connect("button_press_event",
                                    self._on_canvas_click)
            ax = self.fig.add_subplot(111)
            ax.set_facecolor(_BG)
            ax.axis("off")
            ax.text(.5, .5, "选择标的后加载分时：价格/均价线/量/资金/指数对比",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=11, fontname="PingFang SC")
            self.canvas.draw()
        except Exception:
            traceback.print_exc()
            self.fig = self.canvas = None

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

    def _draw_placeholder(self, text):
        try:
            if self.fig is None:
                return
            self.fig.clear()
            self._axh = None
            self._sub_axes = {}
            ax = self.fig.add_subplot(111)
            ax.set_facecolor(_BG)
            ax.axis("off")
            ax.text(.5, .5, text, transform=ax.transAxes,
                    ha="center", va="center", color="#8b949e",
                    fontsize=14, fontname="PingFang SC")
            self.canvas.draw()
        except Exception:
            traceback.print_exc()

    def show_stock(self, name, code, kind="stock", force=False):
        if not code:
            return
        kind = {"自动": "stock", "个股": "stock", "指数": "index",
                "ETF": "etf"}.get(kind, kind or "stock")
        same = (code == self.code and kind == self.kind)
        self.code, self.kind = code, kind
        if not same:
            self.hh_rows, self.hh_analogs = [], []
            self.hh_today, self.hh_sel = None, set()
            self.data = self.plan = self.cmp_data = None
            self.quant_data = None
            try:
                self.quant_var.set("量化: 计算中…")
            except Exception:
                pass
            self._draw_placeholder(
                f"正在加载 {self.name or code}（{code}）分时数据…")
            try:
                self.advice_var.set("⏳ 正在加载分时数据，请稍候…")
            except Exception:
                pass
        if name:
            self.name = name
        self.name_var.set(f"{self.name or code}（{code}）· 分时")
        if same and self.data is not None and not force:
            return
        if same and self.loading_code == code and not force:
            return
        self.loading_code = code
        self.status_var.set("⏳ 加载分时…")
        cmp_sym = _CMP_OPTIONS.get(self.cmp_var.get()) \
            if self.opt["cmp"].get() else None
        want_cmp = bool(cmp_sym)

        def worker():
            data = fetch_minute(code, kind, force=force)
            cmp_data = fetch_minute(cmp_sym, "index", force=force,
                                    symbol=cmp_sym) \
                if want_cmp else None
            plan = _daily_plan(code, kind)
            self.q.put(lambda: self._apply(code, data, plan, cmp_data))
        threading.Thread(target=worker, daemon=True).start()
        self._kick_quant(code, kind)
        if self.opt["hh"].get():
            self._load_hh(force=force)

    def _apply(self, code, data, plan, cmp_data):
        if code != self.code:
            return
        expect = _tq_symbol(code, self.kind)
        sym = (data or {}).get("symbol")
        if data and sym and sym != expect:
            self.status_var.set(
                f"⚠️ 数据标的不匹配（{sym} ≠ {expect}），已忽略")
            return
        self.loading_code = None
        self.data, self.plan, self.cmp_data = data, plan, cmp_data
        if not data or not data["prices"]:
            self.status_var.set("❌ 分时数据获取失败（可能非交易时段）")
            return
        self._redraw()
        self.status_var.set(
            f"✅ {data['date']} · {len(data['prices'])} 个分钟点 · 双击图表可放大")

    def _reload_cmp(self):
        if not self.code:
            return
        if not self.opt["cmp"].get():
            self.opt["cmp"].set(True)
        self.show_stock(self.name, self.code, self.kind, force=True)

    # ── 量化联动 ──
    def _kick_quant(self, code, kind):
        try:
            try:
                from ui.quant_tab import load_quant_cached, fetch_quant
            except Exception:
                from src.ui.quant_tab import load_quant_cached, fetch_quant
            cached = load_quant_cached(code, kind)
            if cached and not cached.get("error"):
                self.quant_data = cached
                self._update_quant_label()
                return
            if self._quant_loading == code:
                return
            self._quant_loading = code

            def worker():
                try:
                    d = fetch_quant(code, kind, self.name)
                except Exception:
                    traceback.print_exc()
                    d = None
                self.q.put(lambda: self._apply_quant(code, d))
            threading.Thread(target=worker, daemon=True).start()
        except Exception:
            traceback.print_exc()

    def _apply_quant(self, code, d):
        if code != self.code:
            self._quant_loading = None
            return
        self._quant_loading = None
        if d and not d.get("error"):
            self.quant_data = d
            self._update_quant_label()
            self._redraw()

    def _update_quant_label(self):
        d = self.quant_data
        if not d or d.get("error"):
            self.quant_var.set("量化: --")
            return

        def lab(v):
            return ("强" if v >= 70 else "偏强" if v >= 55 else
                    "中性" if v >= 40 else "偏弱" if v >= 25 else "弱")
        self.quant_var.set(
            f"量化: 评分 {d['score']:.0f}（{d['stance']}）· "
            f"趋势{lab(d['trend_score'])} · 大盘{lab(d['market_score'])} · "
            f"相对沪深300 {d['rs20']:+.1f}pct · {d['position_text']}")

    def _open_quant(self):
        if self.open_quant_cb is not None:
            try:
                self.open_quant_cb()
                return
            except Exception:
                traceback.print_exc()
        self.status_var.set("请切换到「🧮 量化」Tab 查看完整因子")

    def _show_quant_help(self):
        txt = (
            "分时量化联动说明\n\n"
            "分时上方的量化评分来自日线因子，用来决定「今天该不该积极做T」：\n\n"
            "· ≥70 强势：回踩分时均价线可低吸，冲高可高抛，正常做T；\n"
            "· 55~70 偏强：正常做T，跌破均价线暂停正T；\n"
            "· 45~55 中性：轻仓做T，快进快出；\n"
            "· <45 偏弱：减少正T，只做反T或观望；\n"
            "· 大盘评分<40：即使个股强，也把仓位降一档，避免系统性回撤。\n\n"
            "量化评分还会参考：\n"
            "· 相对沪深300强弱（20日），跑输大盘时降低做T频率；\n"
            "· 20日波动率与ATR，波动过大不适合重仓做T；\n"
            "· 市场PE历史分位，极端偏贵时控制仓位上限。\n\n"
            "主图左上角建议栏会把量化结论与做T建议合并显示；"
            "点「🧮 完整量化」查看全部因子、基本面与大盘联动。\n"
            "评分为规则化参考，不构成投资建议。"
        )
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(self.win, "⏱️ 分时量化说明", txt,
                        initial_size=16, width=900, height=680)

    # ── 类比半小时 ──
    def _on_hh_toggle(self):
        if self.opt["hh"].get():
            self._load_hh()
        else:
            self._redraw()

    def _on_hh_main_toggle(self):
        if self.opt["hh_main"].get() and not self.opt["hh"].get():
            self.opt["hh"].set(True)
            self._load_hh()
        else:
            self._redraw()

    def _load_hh(self, force=False):
        if not self.code or self.hh_busy:
            return
        if self.hh_rows and not force:
            self._redraw()
            return
        self.hh_busy = True
        self.status_var.set("⏳ 加载半小时历史并匹配类比日…")
        code, kind = self.code, self.kind

        def worker():
            rows = fetch_halfhour(code, kind, force=force)
            today = rows[-1] if rows else None
            tv = today["vals"] if today else {}
            analogs, _dists = _analog_select(rows, tv)
            self.q.put(lambda: self._apply_hh(code, rows, today, analogs))
        threading.Thread(target=worker, daemon=True).start()

    def _apply_hh(self, code, rows, today, analogs):
        self.hh_busy = False
        if code != self.code:
            return
        self.hh_rows, self.hh_today, self.hh_analogs = rows, today, analogs
        if not rows:
            self.status_var.set("⚠️ 半小时历史数据不足，无法类比")
            return
        valid = {r["date"] for r in analogs}
        self.hh_sel = {d for d in self.hh_sel if d in valid}
        if not self.hh_sel:
            self.hh_sel = {r["date"] for r in analogs[:3]}
        self._redraw()
        self.status_var.set(
            f"✅ 类比{len(analogs)}日已加载（双击下方类比附图可放大）")

    def _hh_sel_rows(self):
        return [r for r in self.hh_analogs if r["date"] in self.hh_sel]

    def _analog_note(self):
        sel = self._hh_sel_rows()
        st = _analog_stats(sel)
        if not st:
            return ""
        cur = None
        try:
            prev = self.data["prev"] or self.data["prices"][0]
            cur = (self.data["prices"][-1] / prev - 1) * 100
        except Exception:
            pass
        probs = ""
        today_vals = (self.hh_today or {}).get("vals") or {}
        done = [s for s in _SLOTS if s in today_vals]
        if done:
            idx = _SLOTS.index(done[-1])
            if idx + 1 < len(_SLOTS):
                nxt = _SLOTS[idx + 1]
                base = today_vals[done[-1]]
                vals = [r["vals"].get(nxt) for r in sel
                        if r["vals"].get(nxt) is not None]
                if vals:
                    up = sum(1 for v in vals if v > base) / len(vals) * 100
                    probs = f"，下一半小时上涨概率{up:.0f}%"
        exp = st["exp_close"]
        stage = (self.plan or {}).get("stage")
        try:
            below = (self.data["prices"][-1] < _vwap(self.data)[-1] * 0.999)
        except Exception:
            below = False
        if cur is None:
            act = "按类比均值执行，跌破均价线停止"
        elif stage == "下降" and exp > cur:
            act = "反抽减仓为主，仅做反T，不低吸"
        elif exp < cur - 0.3:
            act = "尾盘预期弱于现价：反弹减仓，不追高"
        elif exp > cur + 0.3:
            act = "回踩可低吸，需站回均价线" if below else "回踩可低吸"
        else:
            act = "预期持平：区间做T，跌破均价线停止"
        low = (f"，预期低点{st['exp_low']:+.2f}%"
               if st.get("exp_low") is not None else "")
        return (f"类比{st['n']}日：预期收盘{exp:+.2f}%"
                f"（{st['q25']:+.2f}~{st['q75']:+.2f}%）{low}{probs}；{act}")

    def _pick_analog_days(self):
        if not self.hh_analogs:
            self.opt["hh"].set(True)
            self._load_hh()
            self.status_var.set("类比日加载中，稍后再点「选择类比日」")
            return
        w = tk.Toplevel(self.win)
        w.title("选择类比日（可多选）")
        w.geometry("620x560")
        w.configure(bg="#FFFDE7")
        try:
            w.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(w, text="📅 选择要对比的类比日（可多选）",
                 font=("", 13, "bold"), bg="#FFFDE7",
                 fg="#00695C").pack(anchor="w", padx=10, pady=8)
        lb = tk.Listbox(w, selectmode=tk.MULTIPLE, font=("", 11),
                        height=14, exportselection=False,
                        bg="#FFFEF5", fg="#263238")
        lb.pack(fill=tk.BOTH, expand=True, padx=10)
        for i, r in enumerate(self.hh_analogs):
            vals = r["vals"]
            close = vals.get("15:00")
            low = min(vals.values()) if vals else None
            txt = (f"{r['date']} 周{r['wd']}   收盘 "
                   f"{close:+.2f}%   低点 {low:+.2f}%")
            lb.insert("end", txt)
            if r["date"] in self.hh_sel:
                lb.selection_set(i)
        btns = tk.Frame(w, bg="#FFFDE7")
        btns.pack(fill=tk.X, padx=10, pady=8)

        def _all():
            lb.selection_set(0, tk.END)

        def _none():
            lb.selection_clear(0, tk.END)

        def _ok():
            self.hh_sel = {self.hh_analogs[i]["date"]
                           for i in lb.curselection()}
            self._redraw()
            w.destroy()

        for text, cmd in (("全选", _all), ("清空", _none),
                          ("取消", w.destroy), ("确定", _ok)):
            tk.Button(btns, text=text, font=("", 10, "bold"),
                      bg="#FFFFFF", fg="black", padx=12,
                      command=cmd).pack(side=tk.RIGHT, padx=4)

    def _open_big_chart(self):
        """⛶ 双击/按钮：新窗口最大化显示分时图。"""
        if not (self.data and self.data.get("prices")):
            try:
                self.status_var.set("暂无分时数据，先点「🔄 刷新」")
            except Exception:
                pass
            return
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except Exception:
            return
        w = tk.Toplevel(self.win)
        w.title(f"⏱️ {self.name_var.get()} · 分时放大")
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"{int(sw * 0.94)}x{int(sh * 0.9)}+"
                   f"{int(sw * 0.03)}+{int(sh * 0.04)}")
        w.configure(bg=_BG)
        fig = Figure(figsize=(16, 9), dpi=100, facecolor=_BG)
        canvas = FigureCanvasTkAgg(fig, w)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        # 临时把绘图目标切到弹窗，复用同一套 _redraw 布局
        saved = (self.fig, self.canvas, self._axh, dict(self._sub_axes))
        self.fig, self.canvas = fig, canvas
        try:
            self._redraw()
            canvas.draw()
        except Exception:
            traceback.print_exc()
        finally:
            self.fig, self.canvas = saved[0], saved[1]
            self._axh, self._sub_axes = saved[2], saved[3]

    def _on_canvas_click(self, event):
        try:
            if not getattr(event, "dblclick", False) or event.inaxes is None:
                return
            if event.inaxes is self._axh:
                self._open_analog_window()
                return
            for key, ax in self._sub_axes.items():
                if event.inaxes is ax:
                    self._open_sub_window(key)
                    return
            # 双击主图空白/价格区域 → 最大化分时
            self._open_big_chart()
        except Exception:
            traceback.print_exc()

    def _draw_analog(self, ax, sel_rows, tv, big=False):
        xs = list(range(len(_SLOTS)))
        palette = ["#ef5350", "#42a5f5", "#ab47bc", "#26a69a",
                   "#ffa726", "#8d6e63", "#ec407a", "#7e57c2",
                   "#66bb6a", "#29b6f6"]
        ax.set_facecolor(_BG)
        for i, r in enumerate(sel_rows):
            ys = [r["vals"].get(s) for s in _SLOTS]
            ax.plot(xs, ys, lw=1.7 if big else .9,
                    alpha=.85 if big else .65,
                    color=palette[i % len(palette)],
                    label=(f"{r['date'][5:]} 周{r['wd']}" if big else None))
        mean_ys = []
        for s in _SLOTS:
            vs = [r["vals"].get(s) for r in sel_rows
                  if r["vals"].get(s) is not None]
            mean_ys.append(sum(vs) / len(vs) if vs else None)
        ax.plot(xs, mean_ys, color=_GOLD, lw=2.5 if big else 1.8,
                label="类比均值")
        ax.plot(xs, [tv.get(s) for s in _SLOTS], color=_FG,
                lw=2.6 if big else 2.2, label="今日路径")
        ax.axhline(0, color=_DIM, lw=.7, ls="--")
        ax.set_xlim(-0.3, len(xs) - 0.7)
        ax.set_ylabel("涨跌幅%", color=_DIM, fontsize=10 if big else 8)
        ax.set_xticks(xs)
        ax.set_xticklabels(_SLOTS, fontsize=9 if big else 7, color=_DIM)
        ax.tick_params(colors=_DIM, labelsize=9 if big else 8)
        ax.grid(True, color="#263238", lw=.5, alpha=.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#37474F")
        st = _analog_stats(sel_rows)
        if st:
            ax.text(.008, .97,
                    f"类比{st['n']}日 · 预期收盘 {st['exp_close']:+.2f}%",
                    transform=ax.transAxes, va="top", color=_FG,
                    fontsize=11 if big else 8,
                    bbox=dict(boxstyle="round,pad=0.3", fc="#16202a",
                              ec="#37474F", alpha=.9))
        legh = ax.legend(loc="best", fontsize=9 if big else 7,
                         ncol=1 if len(sel_rows) < 6 else 2,
                         facecolor=_PANEL, edgecolor="#37474F")
        for t in legh.get_texts():
            t.set_color(_FG)

    def _open_analog_window(self):
        sel = self._hh_sel_rows()
        if not sel:
            self.status_var.set("请先勾选「类比半小时」并选择类比日")
            return
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except Exception:
            traceback.print_exc()
            return
        w = tk.Toplevel(self.win)
        title = f"📊 类比半小时 · {self.name}（{self.code}）"
        w.title(title)
        try:
            sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
            w.geometry(f"{min(1180, int(sw * .8))}x"
                       f"{min(760, int(sh * .8))}")
        except Exception:
            w.geometry("1120x700")
        w.configure(bg=_BG)
        try:
            w.attributes("-topmost", True)
        except Exception:
            pass
        top = tk.Frame(w, bg=_BG)
        top.pack(fill=tk.X)
        tk.Label(top, text=title + " · 参考对比（Esc 关闭）",
                 font=("", 13, "bold"), bg=_BG, fg=_FG).pack(
            side=tk.LEFT, padx=10, pady=6)
        tk.Button(top, text="关闭", bg="#FFFFFF", fg="black",
                  command=w.destroy).pack(side=tk.RIGHT, padx=10, pady=4)
        fig = Figure(figsize=(10.8, 5.2), dpi=100, facecolor=_BG)
        ax = fig.add_subplot(111)
        self._draw_analog(ax, sel,
                          (self.hh_today or {}).get("vals") or {},
                          big=True)
        canvas = FigureCanvasTkAgg(fig, w)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8)
        canvas.draw()
        note = self._analog_note()
        if note:
            tk.Label(w, text=note, font=("", 12), bg=_BG, fg=_GOLD,
                     justify=tk.LEFT, anchor="w", wraplength=1050).pack(
                fill=tk.X, padx=10, pady=(4, 8))
        w.bind("<Escape>", lambda _e: w.destroy())

    def _open_sub_window(self, key):
        if not self.data or not self.data["prices"]:
            return
        titles = {"vol": "📊 成交量", "funds": "💰 资金净流入(估算)",
                  "cmp": "📈 指数形态对比"}
        title = f"{titles.get(key, key)} · {self.name}（{self.code}）"
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except Exception:
            traceback.print_exc()
            return
        w = tk.Toplevel(self.win)
        w.title(title)
        try:
            sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
            w.geometry(f"{min(1180, int(sw * .8))}x"
                       f"{min(720, int(sh * .8))}")
        except Exception:
            w.geometry("1120x680")
        w.configure(bg=_BG)
        try:
            w.attributes("-topmost", True)
        except Exception:
            pass
        top = tk.Frame(w, bg=_BG)
        top.pack(fill=tk.X)
        tk.Label(top, text=title + " · 参考对比（Esc 关闭）",
                 font=("", 13, "bold"), bg=_BG, fg=_FG).pack(
            side=tk.LEFT, padx=10, pady=6)
        tk.Button(top, text="关闭", bg="#FFFFFF", fg="black",
                  command=w.destroy).pack(side=tk.RIGHT, padx=10, pady=4)

        data = self.data
        times, prices = data["times"], data["prices"]
        x = list(range(len(times)))
        fig = Figure(figsize=(10.8, 5.2), dpi=100, facecolor=_BG)
        ax = fig.add_subplot(111)
        ax.set_facecolor(_BG)
        summary = ""
        if key == "vol":
            prevp = prices[0]
            colors = []
            for p in prices:
                colors.append(_RED if p >= prevp else _GREEN)
                prevp = p
            ax.bar(x, data["vols"], color=colors, width=.8)
            ax.set_ylabel("成交量(手)", color=_DIM, fontsize=10)
            total = sum(data["vols"]) or 1
            last30 = sum(data["vols"][-30:])
            summary = (f"总量 {total / 1e4:.1f} 万手 · "
                       f"最近30分钟占 {last30 / total * 100:.0f}%")
        elif key == "funds":
            prevp = prices[0]
            net = 0.0
            funds = []
            for i, p in enumerate(prices):
                up = i == 0 or p >= prevp
                net += data["vols"][i] if up else -data["vols"][i]
                funds.append(net)
                prevp = p
            ax.plot(x, funds, color="#29b6f6", lw=1.8)
            ax.fill_between(x, funds, 0, color="#29b6f6", alpha=.2)
            ax.axhline(0, color=_DIM, lw=.7)
            ax.set_ylabel("净流入(手,估算)", color=_DIM, fontsize=10)
            summary = (f"当前净流入 {funds[-1] / 1e4:+.1f} 万手 · "
                       f"峰值 {max(funds) / 1e4:+.1f} · "
                       f"谷值 {min(funds) / 1e4:+.1f}")
        else:
            prev = data["prev"] or prices[0]
            sp = [(p / prev - 1) * 100 for p in prices]
            ax.plot(x, sp, color=_GOLD, lw=1.8,
                    label=f"{self.name or self.code}")
            cd = self.cmp_data
            cvals = None
            if cd and cd.get("prices"):
                cmap = {t: p for t, p in zip(cd["times"], cd["prices"])}
                cprev = cd["prev"] or cd["prices"][0]
                cvals = [((cmap.get(t, cprev) / cprev) - 1) * 100
                         for t in times]
                ax.plot(x, cvals, color="#42a5f5", lw=1.5,
                        label=self.cmp_var.get())
            ax.axhline(0, color=_DIM, lw=.7)
            ax.set_ylabel("涨跌幅%", color=_DIM, fontsize=10)
            leg = ax.legend(loc="best", fontsize=10, facecolor=_PANEL,
                            edgecolor="#37474F")
            for t in leg.get_texts():
                t.set_color(_FG)
            if cvals is not None:
                summary = (f"个股 {sp[-1]:+.2f}% · {self.cmp_var.get()} "
                           f"{cvals[-1]:+.2f}% · 相对 "
                           f"{sp[-1] - cvals[-1]:+.2f} pct")
            else:
                summary = f"个股 {sp[-1]:+.2f}% · 未加载指数数据"
        ax.set_xlim(0, max(1, len(x) - 1))
        ax.tick_params(colors=_DIM, labelsize=9)
        ax.grid(True, color="#263238", lw=.5, alpha=.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#37474F")
        self._time_ticks(ax, times, x, labels=True)
        canvas = FigureCanvasTkAgg(fig, w)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8)
        canvas.draw()
        if summary:
            tk.Label(w, text=summary, font=("", 12), bg=_BG, fg=_GOLD,
                     anchor="w").pack(fill=tk.X, padx=10, pady=(4, 8))
        w.bind("<Escape>", lambda _e: w.destroy())

    def _show_tips(self):
        try:
            try:
                from ui.text_popup import show_text_popup
            except Exception:
                from src.ui.text_popup import show_text_popup
            show_text_popup(self.win, "⏱️ 分时做T技巧（主流方法）",
                            _T_TIPS, initial_size=14, width=940, height=720)
        except Exception:
            traceback.print_exc()

    # ── 绘图 ──
    def _redraw(self):
        if self.fig is None or not self.data or not self.data["prices"]:
            return
        try:
            rec, notes, rec_color = _build_advice(self.data, self.plan)
            qd = self.quant_data
            if qd and not qd.get("error"):
                qs = qd.get("score", 0)
                if qs >= 70:
                    qtip = "强势，回踩均价线可低吸，正常做T"
                elif qs >= 55:
                    qtip = "偏强，可正常做T，跌破均价线暂停正T"
                elif qs >= 45:
                    qtip = "中性，轻仓做T，快进快出"
                else:
                    qtip = "偏弱，减少正T，只做反T或观望"
                mk = ("强" if qd.get("market_score", 50) >= 70 else
                      "偏强" if qd.get("market_score", 50) >= 55 else
                      "中性" if qd.get("market_score", 50) >= 40 else "偏弱")
                notes.insert(0, f"量化 {qs:.0f}分（{qd.get('stance', '')}"
                                f"·大盘{mk}）：{qtip}")
            hh_sel_rows = self._hh_sel_rows()
            show_hh_any = self.opt["hh"].get() and bool(hh_sel_rows)
            hh_main = show_hh_any and self.opt["hh_main"].get()
            show_hh = show_hh_any and not hh_main
            if show_hh_any:
                _hh_note = self._analog_note()
                if _hh_note:
                    notes.insert(1 if notes else 0, _hh_note)
            self.advice_var.set(rec)
            try:
                self.advice_lbl.config(fg=rec_color)
            except Exception:
                pass
            try:
                from ui.ene_watch import _setup_mpl_font
                _setup_mpl_font()
            except Exception:
                pass
            fig = self.fig
            fig.clear()
            self._axh = None
            self._sub_axes = {}
            data = self.data
            times = data["times"]
            prices = data["prices"]
            vw = _vwap(data)
            prev = data["prev"] or prices[0]
            x = list(range(len(times)))

            show_vol = self.opt["vol"].get()
            show_funds = self.opt["funds"].get()
            show_cmp = self.opt["cmp"].get() and bool(self.cmp_data)
            n = 1 + int(show_vol) + int(show_funds) + int(show_cmp) + int(show_hh)
            import matplotlib.gridspec as gridspec
            hr = [4.6] + [1.0] * (n - 1)
            if show_hh:
                hr[-1] = 1.7
            gs = gridspec.GridSpec(n, 1, height_ratios=hr, hspace=0.05)

            ax = fig.add_subplot(gs[0])
            ax.set_facecolor(_BG)
            ax.plot(x, prices, color=_FG, lw=1.4, label="价格")
            ax.plot(x, vw, color=_GOLD, lw=1.1, label="分时均价")
            ax.axhline(prev, color=_DIM, lw=.8, ls="--")
            ax.fill_between(x, prices, prev, where=[p >= prev for p in prices],
                            color=_RED, alpha=.12, interpolate=True)
            ax.fill_between(x, prices, prev, where=[p < prev for p in prices],
                            color=_GREEN, alpha=.12, interpolate=True)

            # 主图类比：把所选类比日的半小时路径换算成价格叠加到主图
            if hh_main:
                palette = ["#ef5350", "#42a5f5", "#ab47bc", "#26a69a",
                           "#ffa726", "#8d6e63", "#ec407a", "#7e57c2",
                           "#66bb6a", "#29b6f6"]
                for i, r in enumerate(hh_sel_rows):
                    ys = [prev * (1 + r["vals"].get(s, 0) / 100)
                          for s in _SLOTS]
                    ax.plot(_SLOT_POS, ys, lw=.9, alpha=.5,
                            color=palette[i % len(palette)], zorder=1)
                mean_ys = []
                for s in _SLOTS:
                    vs = [r["vals"].get(s) for r in hh_sel_rows
                          if r["vals"].get(s) is not None]
                    mean_ys.append(prev * (1 + (sum(vs) / len(vs)) / 100)
                                   if vs else None)
                ax.plot(_SLOT_POS, mean_ys, color=_GOLD, lw=1.5, ls="--",
                        zorder=1, label=f"类比均值({len(hh_sel_rows)}日)")
                _st = _analog_stats(hh_sel_rows)
                if _st:
                    ax.axhline(prev * (1 + _st["exp_close"] / 100),
                               color=_GOLD, lw=.8, ls=":", alpha=.9)

            # 操盘计划线：只采用与昨收同量级的值，避免异常值把纵轴拉扁
            def _sane(v):
                try:
                    v = float(v)
                except Exception:
                    return None
                return v if prev * 0.90 <= v <= prev * 1.10 else None

            pl = self.plan if self.opt["plan"].get() else None
            sup = _sane(pl.get("support")) if pl else None
            pres = _sane(pl.get("pressure")) if pl else None
            ma20v = _sane(pl.get("ma20")) if pl else None
            for v, c, txt in ((sup, _GREEN, "支撑"),
                              (pres, _RED, "压力"),
                              (ma20v, "#42a5f5", "MA20")):
                if v is None:
                    continue
                ax.axhline(v, color=c, lw=.9, ls=":")
                ax.text(len(x) * .01, v, f" {txt} {v:.2f}", color=c,
                        fontsize=8, va="bottom")

            # 同花顺式：以昨收为中心对称定纵轴，按当日最大偏离留边距
            dev = max([abs(p - prev) for p in prices] +
                      [abs((vw[-1] or prev) - prev), prev * 0.004])
            for v in (sup, pres, ma20v):
                if v is not None:
                    dev = max(dev, abs(v - prev))
            if hh_main:
                for r in hh_sel_rows:
                    for v in r["vals"].values():
                        dev = max(dev, abs(prev * (1 + v / 100) - prev))
            lo, hi = prev - dev * 1.15, prev + dev * 1.15
            ax.set_ylim(lo, hi)
            ax.set_xlim(0, 240 if hh_main else max(1, len(x) - 1))

            # 主图直接显示完整操作建议（含大涨/大跌专项）
            adv_lines = [_strip_emoji(x) for x in ([rec] + notes) if x][:5]
            ax.text(.008, .985, "\n".join(adv_lines),
                    transform=ax.transAxes, va="top", ha="left",
                    fontsize=8, color=_FG, linespacing=1.5, zorder=10,
                    bbox=dict(boxstyle="round,pad=0.32", fc="#16202a",
                              ec="#37474F", alpha=.9))
            ax.tick_params(colors=_DIM, labelsize=8)
            ax.grid(True, color="#263238", lw=.5, alpha=.6)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
            for s in ("left", "bottom"):
                ax.spines[s].set_color("#37474F")
            leg = ax.legend(loc="upper right", fontsize=8, facecolor=_PANEL,
                            edgecolor="#37474F")
            for t in leg.get_texts():
                t.set_color(_FG)

            # 右侧涨跌幅坐标（同花顺风格）
            ax2 = ax.twinx()
            ax2.set_ylim(lo, hi)
            ticks = [t for t in ax.get_yticks() if lo <= t <= hi]
            ax2.set_yticks(ticks)
            ax2.set_yticklabels([f"{(t / prev - 1) * 100:+.1f}%"
                                 for t in ticks], fontsize=8, color=_DIM)
            ax2.tick_params(length=0, colors=_DIM)
            for s in ax2.spines.values():
                s.set_visible(False)
            ax2.grid(False)

            axes_list = [ax]

            row = 1
            prev_price = prices[0]
            colors, funds = [], [0.0]
            net = 0.0
            for i, p in enumerate(prices):
                up = i == 0 or p >= prev_price
                colors.append(_RED if up else _GREEN)
                net += (data["vols"][i] if up else -data["vols"][i])
                funds.append(net)
                prev_price = p
            funds = funds[1:]

            if show_vol:
                axv = fig.add_subplot(gs[row], sharex=ax)
                axv.set_facecolor(_BG)
                axv.bar(x, data["vols"], color=colors, width=.75)
                self._sub_axes["vol"] = axv
                axv.set_ylabel("量", color=_DIM, fontsize=8)
                axv.tick_params(colors=_DIM, labelsize=8)
                axv.grid(True, color="#263238", lw=.4, alpha=.5)
                for s in ("top", "right"):
                    axv.spines[s].set_visible(False)
                axes_list.append(axv)
                row += 1

            if show_funds:
                axf = fig.add_subplot(gs[row], sharex=ax)
                axf.set_facecolor(_BG)
                axf.plot(x, funds, color="#29b6f6", lw=1.1)
                axf.fill_between(x, funds, 0, color="#29b6f6", alpha=.18)
                self._sub_axes["funds"] = axf
                axf.axhline(0, color=_DIM, lw=.6)
                axf.set_ylabel("资金", color=_DIM, fontsize=8)
                axf.tick_params(colors=_DIM, labelsize=8)
                axf.grid(True, color="#263238", lw=.4, alpha=.5)
                for s in ("top", "right"):
                    axf.spines[s].set_visible(False)
                axes_list.append(axf)
                row += 1

            if show_cmp:
                axc = fig.add_subplot(gs[row], sharex=ax)
                axc.set_facecolor(_BG)
                self._sub_axes["cmp"] = axc
                sp = [(p / prev - 1) * 100 for p in prices]
                axc.plot(x, sp, color=_GOLD, lw=1.1,
                         label=f"{self.name or self.code}")
                cd = self.cmp_data
                cmap = {t: p for t, p in zip(cd["times"], cd["prices"])}
                cprev = cd["prev"] or (cd["prices"][0] if cd["prices"] else 1)
                cvals = [((cmap.get(t, cprev) / cprev) - 1) * 100
                         for t in times]
                axc.plot(x, cvals, color="#42a5f5", lw=1.0,
                         label=self.cmp_var.get())
                axc.axhline(0, color=_DIM, lw=.6)
                axc.set_ylabel("涨跌%", color=_DIM, fontsize=8)
                axc.tick_params(colors=_DIM, labelsize=8)
                axc.grid(True, color="#263238", lw=.4, alpha=.5)
                for s in ("top", "right"):
                    axc.spines[s].set_visible(False)
                legc = axc.legend(loc="upper left", fontsize=8,
                                  facecolor=_PANEL, edgecolor="#37474F")
                for t in legc.get_texts():
                    t.set_color(_FG)
                axes_list.append(axc)
                row += 1

            for a in axes_list:
                self._time_ticks(a, times, x, labels=False)
            self._time_ticks(axes_list[-1], times, x, labels=True)

            if show_hh:
                axh = fig.add_subplot(gs[row])
                self._axh = axh
                self._draw_analog(
                    axh, self._hh_sel_rows(),
                    (self.hh_today or {}).get("vals") or {},
                    big=False)
                row += 1
            else:
                self._axh = None

            fig.subplots_adjust(left=0.07, right=0.925, top=0.975,
                                bottom=0.075, hspace=0.06)
            self.canvas.draw()
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _time_ticks(ax, times, x, labels=False):
        if not times:
            return
        targets = ["09:30", "10:30", "11:30", "13:00", "14:00", "15:00"]
        idx, labs = [], []
        used = set()
        if "11:30" in times and "13:00" in times:
            idx.append(times.index("11:30"))
            labs.append("11:30/13:00")
            used = {"11:30", "13:00"}
        for t in targets:
            if t in used or t not in times:
                continue
            idx.append(times.index(t))
            labs.append(t)
        if len(idx) < 3:
            idx = [i for i, t in enumerate(times)
                   if t.endswith(":00") or t.endswith(":30")]
            if len(idx) > 6:
                step = max(1, len(idx) // 6)
                idx = idx[::step]
            labs = [times[i] for i in idx]
        ax.set_xticks(idx)
        if labels:
            ax.set_xticklabels(labs, fontsize=8, color=_DIM)
        else:
            ax.set_xticklabels([])


_T_TIPS = """⏱️ 分时做T技巧（主流方法）

一、前提
• A股 T+1，做T必须已有底仓；本质是"用底仓做差价"，不是无仓买入。
• 只用底仓的 20%~30% 做T，保留核心仓位，避免做飞。

二、两种做法
• 正T（先低吸后高抛）：适合上升趋势或震荡箱体，回踩均价线/支撑低吸，冲压力位卖出同量。
• 反T（先高抛后低吸）：适合下降趋势或高开冲高，先卖部分底仓，回落再买回；下降阶段只做反T或不作。

三、分时均价线（VWAP）
• 价格在均价线上方运行 = 分时偏强，回踩均价线不破可低吸。
• 价格跌破均价线且反抽不过 = 分时转弱，正T停止；重仓者可减仓。
• 均价线向上、价格围绕其上 = 健康；均价线走平/向下 = 只做反T。

四、早盘 15 分钟（9:30-9:45）
• 观察是否站上分时均价线、是否守住昨收。
• 15 分钟仍爬不上均价线：弱势信号，不宜做正T；若持仓重，反抽均价线不过可先减仓。
• 是否"清仓"取决于成本、仓位与个股逻辑，主流做法是先减短线仓、保留底仓，避免一刀切。

五、量价与资金
• 放量上攻 + 资金净流入 = 可做正T；缩量反弹 = 不追。
• 放量下跌、资金持续流出 = 不做正T，反T也要等反抽。
• 本Tab资金为分钟涨跌方向估算，仅作辅助。

六、时间窗口
• 9:45 前以观察为主；10:00-11:00、13:30-14:30 是做T较活跃时段。
• 14:30 后不建议新开T，避免隔夜与尾盘异动。

七、纪律
• 做T前预设：低吸价、高抛价、止损价（一般 -1%~-2%）。
• 当天做不完就承认失败，不把做T变成加仓。
• 连续两次做反，当天停止，避免情绪化。

八、下降阶段特别提示
• 均线空头、价格在 MA20 下方且 MA20 下行：不适合正T。
• 只考虑反T（先卖后买）或直接观望；不要用"越跌越买"摊低成本。"""