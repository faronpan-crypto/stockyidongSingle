"""量化因子 Tab：对当前股票/ETF 计算多因子评分，并与大盘指数联动解释。

可被 K线 / 分时 Tab 复用：
    fetch_quant(code, kind)      完整量化（含大盘、相对强弱，联网）
    quick_score(df)              仅用日K本地计算（快速）
    load_quant_cached(code, kind) 只读缓存，不阻塞
"""
from __future__ import annotations

import queue
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk, scrolledtext

_CACHE: dict[str, tuple] = {}
_LOCK = threading.Lock()
_TTL = 600

_COLOR = {"强": "#C62828", "偏强": "#EF6C00", "中性": "#546E7A",
          "偏弱": "#2E7D32", "弱": "#1B5E20", "—": "#90A4AE"}


def _clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, float(v)))


def _ma(arr, n):
    return float(sum(arr[-n:]) / n) if len(arr) >= n else None


def _label(v, strong=70, weak=40):
    if v >= strong:
        return "强"
    if v >= 55:
        return "偏强"
    if v >= weak:
        return "中性"
    if v >= 25:
        return "偏弱"
    return "弱"


def quick_score(df) -> dict:
    """仅根据日K计算传统量化评分（与主程序量化总览口径一致）"""
    import numpy as np
    closes = df["close"].astype(float).values
    highs = df["high"].astype(float).values if "high" in df else closes
    lows = df["low"].astype(float).values if "low" in df else closes
    vols = df["volume"].astype(float).values if "volume" in df else []
    n = len(closes)
    close = float(closes[-1])

    ma20, ma60, ma250 = _ma(closes, 20), _ma(closes, 60), _ma(closes, 250)
    arr = 50.0
    if ma20 and ma60 and ma250:
        arr = 100.0 if ma20 > ma60 > ma250 else (0.0 if ma20 < ma60 < ma250 else 50.0)
    dev20 = (close - ma20) / ma20 * 100 if ma20 else 0.0
    dev60 = (close - ma60) / ma60 * 100 if ma60 else 0.0
    dev250 = (close - ma250) / ma250 * 100 if ma250 else 0.0

    try:
        from quant.features import compute_macd, compute_rsi
    except Exception:
        from src.quant.features import compute_macd, compute_rsi
    dif, dea, hist = compute_macd(closes)
    dif_dir = 1 if len(dif) >= 2 and dif[-1] > dif[-2] else -1
    dea_pos = bool(dif[-1] > 0)
    if dea_pos and dif_dir > 0:
        macd_score = 80.0
    elif not dea_pos and dif_dir < 0:
        macd_score = 20.0
    elif dea_pos and dif_dir < 0:
        macd_score = 45.0
    else:
        macd_score = 60.0
    rsi = compute_rsi(closes) if n >= 15 else 50.0

    def _ret(w):
        return (closes[-1] / closes[-1 - w] - 1) * 100 if n > w else 0.0

    ret1, ret5, ret20, ret60 = _ret(1), _ret(5), _ret(20), _ret(60)
    trend_score = _clamp(50 + ret20 * 3)
    score = arr * 0.4 + macd_score * 0.3 + rsi * 0.2 + trend_score * 0.1

    rets = np.diff(closes) / closes[:-1]
    vol20 = float(np.std(rets[-20:]) * 100) if len(rets) >= 20 else 0.0
    atr = 0.0
    if n >= 15:
        trs = []
        for i in range(max(1, n - 14), n):
            trs.append(max(highs[i] - lows[i],
                           abs(highs[i] - closes[i - 1]),
                           abs(lows[i] - closes[i - 1])))
        atr = sum(trs) / len(trs) / close * 100 if close else 0.0
    vr = 1.0
    if len(vols) >= 20 and sum(vols[-20:]) > 0:
        vr = (sum(vols[-5:]) / 5) / (sum(vols[-20:]) / 20)
    hi250 = float(max(highs[-250:])) if n else close
    lo250 = float(min(lows[-250:])) if n else close
    pos = (close - lo250) / (hi250 - lo250) * 100 if hi250 > lo250 else 50.0
    dd250 = (close / hi250 - 1) * 100 if hi250 else 0.0

    return {
        "close": close, "chg": ret1,
        "ma20": ma20, "ma60": ma60, "ma250": ma250,
        "arr": arr, "dev20": dev20, "dev60": dev60, "dev250": dev250,
        "dif": float(dif[-1]), "dea": float(dea[-1]),
        "macd_hist": float(hist[-1]), "macd_score": macd_score,
        "rsi": float(rsi), "ret1": ret1, "ret5": ret5,
        "ret20": ret20, "ret60": ret60, "trend_score": trend_score,
        "vol20": vol20, "atr": atr, "vr": vr, "pos": pos, "dd250": dd250,
        "score": round(score, 1),
        "date": str(df["date"].iloc[-1]) if "date" in df else "",
    }


def _rate_text(v, good=70, bad=40):
    return _label(v, good, bad)


def fetch_quant(code, kind="stock", name="", force=False) -> dict:
    """完整量化：日K因子 + 沪深300 相对强弱 + 市场估值分位 + 基本面"""
    key = f"{kind}:{code}"
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and not force and now - hit[0] < _TTL:
            return hit[1]
    try:
        try:
            from ui.tab_index_pattern import fetch_kline
        except Exception:
            from src.ui.tab_index_pattern import fetch_kline
        df = fetch_kline(code, kind, days=280)
    except Exception:
        traceback.print_exc()
        df = None
    if df is None or len(df) < 30:
        return {"error": "日K数据不足，无法计算量化因子"}
    q = quick_score(df)
    q.update({"code": code, "kind": kind, "name": name or code})

    # ── 沪深300 联动 ──
    idx_trend = 50.0
    idx_dev20 = 0.0
    idx_ret20 = 0.0
    rs20 = 0.0
    try:
        idx = fetch_kline("000300", "index", days=280)
        ic = idx["close"].astype(float).values
        i_ma20, i_ma60 = _ma(ic, 20), _ma(ic, 60)
        idx_dev20 = (ic[-1] - i_ma20) / i_ma20 * 100 if i_ma20 else 0.0
        idx_ret20 = (ic[-1] / ic[-21] - 1) * 100 if len(ic) > 20 else 0.0
        idx_trend = 70.0 if (i_ma20 and i_ma60 and i_ma20 > i_ma60) else 35.0
        idx_trend = _clamp(idx_trend + idx_dev20 * 2)
        rs20 = q["ret20"] - idx_ret20
    except Exception:
        traceback.print_exc()

    rs_score = _clamp(50 + rs20 * 3)
    vol_score = _clamp(50 + (q["vr"] - 1) * 60)
    mkt_pe = mkt_q10 = None
    try:
        try:
            from ui.tab_6060 import get_market_valuation
        except Exception:
            from src.ui.tab_6060 import get_market_valuation
        val = get_market_valuation()
        if val:
            mkt_pe = val[-1].get("pe")
            mkt_q10 = val[-1].get("q10")
            if mkt_q10 is not None and mkt_q10 <= 1:
                mkt_q10 = mkt_q10 * 100
    except Exception:
        pass
    mkt_val_score = 100 - mkt_q10 if mkt_q10 is not None else 50.0
    market_score = _clamp(idx_trend * 0.6 + mkt_val_score * 0.4)

    # ── 基本面 / 估值 ──
    pe = pb = mcap = turnover = None
    roe = rev_yoy = np_yoy = None
    if kind == "stock":
        try:
            try:
                from ui.mainline_themes import fetch_quotes, fetch_fin
            except Exception:
                from src.ui.mainline_themes import fetch_quotes, fetch_fin
            qt = fetch_quotes([code]).get(code) or {}
            pe, pb = qt.get("pe"), qt.get("pb")
            mcap, turnover = qt.get("mcap"), qt.get("turnover")
            fin = fetch_fin(code) or {}
            roe, rev_yoy, np_yoy = (fin.get("roe"), fin.get("rev_yoy"),
                                    fin.get("np_yoy"))
        except Exception:
            traceback.print_exc()

    score = (q["score"] * 0.50 + rs_score * 0.15 +
             vol_score * 0.15 + market_score * 0.20)
    q.update({
        "idx_trend": idx_trend, "idx_dev20": idx_dev20,
        "idx_ret20": idx_ret20, "rs20": rs20, "rs_score": rs_score,
        "vol_score": vol_score, "market_score": market_score,
        "mkt_pe": mkt_pe, "mkt_q10": mkt_q10,
        "pe": pe, "pb": pb, "mcap": mcap, "turnover": turnover,
        "roe": roe, "rev_yoy": rev_yoy, "np_yoy": np_yoy,
        "trad_score": q["score"], "score": round(score, 1),
    })
    _finish_text(q)
    with _LOCK:
        _CACHE[key] = (now, q)
    return q


def load_quant_cached(code, kind="stock"):
    with _LOCK:
        hit = _CACHE.get(f"{kind}:{code}")
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    return None


def _finish_text(q):
    s = q["score"]
    if s >= 70:
        stance, pos = "强势", 8
    elif s >= 55:
        stance, pos = "偏强", 6
    elif s >= 45:
        stance, pos = "中性", 4
    elif s >= 35:
        stance, pos = "偏弱", 2
    else:
        stance, pos = "弱势", 0
    warns = []
    if q["rsi"] >= 75:
        warns.append(f"RSI {q['rsi']:.0f} 已过热，谨防冲高回落")
    if q["dev20"] > 8:
        warns.append(f"20日乖离 {q['dev20']:+.1f}%，短期偏离过大")
    if q["rsi"] <= 30 and q.get("ma60") and q["close"] > q["ma60"]:
        warns.append(f"RSI {q['rsi']:.0f} 超卖但仍在MA60上方，可留意反弹")
    if q["market_score"] < 40:
        warns.append("大盘环境偏弱，建议在基准仓位上再降一档")
    if q["rs20"] < -5:
        warns.append(f"近20日跑输沪深300 {q['rs20']:.1f}pct，相对弱势")
    if q["vr"] >= 1.5 and q["chg"] > 0:
        warns.append(f"量能放大 {q['vr']:.1f} 倍且上涨，资金参与度提升")

    action = {
        "强势": "趋势与动量共振，持有为主；回踩MA20不破可分批加仓",
        "偏强": "偏多格局，持有；跌破MA20减一档，等重新站上再补",
        "中性": "多空纠缠，区间操作；不追涨杀跌，等量能方向",
        "偏弱": "反弹以减仓为主，控制总仓位，等右侧信号",
        "弱势": "空头排列，规避；已有仓位反弹不过MA20先减",
    }[stance]
    if q["rsi"] >= 75:
        action = "短期过热，不追高；持有者冲高分批止盈，回踩MA20再看"
    elif q["rsi"] <= 30 and q.get("ma60") and q["close"] > q["ma60"]:
        action = "超跌反弹区，可小仓试探；跌破MA60止损"

    q["stance"] = stance
    q["position"] = pos
    q["position_text"] = f"建议仓位 ≤ {pos} 成（风险示例，非投资建议）"
    q["action"] = action
    q["warnings"] = warns
    q["factors"] = _build_factors(q)


def _build_factors(q):
    rows = []

    def add(name, value, rating, desc):
        rows.append({"name": name, "value": value, "rating": rating,
                     "desc": desc})

    arr = q["arr"]
    arr_txt = ("MA20>MA60>MA250" if arr == 100 else
               "MA20<MA60<MA250" if arr == 0 else "均线纠缠")
    add("趋势结构", arr_txt, _label(arr), "多头/空头排列，决定中期方向")
    add("20日乖离", f"{q['dev20']:+.2f}%",
        _label(50 + q["dev20"] * 5, 70, 40), "正=在MA20上方；过大易回归")
    add("60日乖离", f"{q['dev60']:+.2f}%",
        _label(50 + q["dev60"] * 3, 70, 40), "中期偏离度，>15%注意回撤")
    add("5日动量", f"{q['ret5']:+.2f}%",
        _label(50 + q["ret5"] * 5, 70, 40), "短线强弱，连续放大需防过热")
    add("20日动量", f"{q['ret20']:+.2f}%",
        _label(50 + q["ret20"] * 3, 70, 40), "月度趋势，评分的重要权重")
    add("RSI14", f"{q['rsi']:.1f}",
        ("弱" if q["rsi"] >= 75 else "强" if q["rsi"] >= 55 else
         "偏弱" if q["rsi"] < 30 else "中性"),
        ">75 过热，<30 超卖；结合趋势使用")
    macd_txt = ("多头(DIF>0且上行)" if q["macd_score"] == 80 else
                "空头(DIF<0且下行)" if q["macd_score"] == 20 else
                "多头回踩" if q["macd_score"] == 45 else "空头修复")
    add("MACD", macd_txt, _label(q["macd_score"]),
        "DIF/DEA 方向与柱体，判断动能拐点")
    add("20日波动率", f"{q['vol20']:.2f}%",
        "偏弱" if q["vol20"] > 3.5 else "中性",
        "日收益标准差；越高越不适合重仓做T")
    add("ATR14", f"{q['atr']:.2f}%", "中性" if q["atr"] <= 5 else "偏弱",
        "真实波幅，用于止损与仓位换算")
    add("量能比(5/20)", f"{q['vr']:.2f}",
        "强" if q["vr"] >= 1.3 else "偏弱" if q["vr"] < 0.8 else "中性",
        ">1 放量，<0.8 缩量；结合涨跌判断真伪")
    add("相对沪深300(20日)", f"{q['rs20']:+.2f} pct",
        _label(q["rs_score"]), "跑赢大盘为强，落后则降低仓位")
    add("距年内高点", f"{q['dd250']:+.1f}%",
        "偏强" if q["dd250"] > -5 else "中性",
        "回撤越深，上方套牢盘越多")
    if q.get("pe") is not None:
        pb_txt = f"{q['pb']:.2f}" if q.get("pb") is not None else "--"
        add("PE / PB", f"{q['pe']:.1f} / {pb_txt}", "—",
            "估值水平，需结合行业与历史分位")
    if q.get("roe") is not None:
        val = f"{q['roe']:.1f}%"
        if q.get("np_yoy") is not None:
            val += f" / {q['np_yoy']:+.1f}%"
        add("ROE / 净利增速", val, "—", "年度财务摘要，判断基本面质量")
    add("大盘环境",
        f"沪深300 MA20{'上方' if q['idx_dev20'] >= 0 else '下方'}"
        f" · 市场PE {q['mkt_pe']:.1f}（{q['mkt_q10']:.0f}%分位）"
        if q.get("mkt_pe") is not None and q.get("mkt_q10") is not None
        else f"沪深300 20日 {q['idx_ret20']:+.2f}%",
        _label(q["market_score"]), "大盘强弱决定个股仓位上限")
    return rows


class QuantTab:
    def __init__(self, parent, win, app=None):
        self.frame = parent
        self.win = win
        self.app = app
        self.code = None
        self.name = ""
        self.kind = "stock"
        self.q = queue.Queue()
        self.loading = None
        self.data = None
        self.rows = []
        self.refresh_cb = None
        self._build(parent)
        try:
            win.after(200, self._pump)
        except Exception:
            pass

    # ── UI ──
    def _build(self, parent):
        top = tk.Frame(parent, bg="#E8F5E9")
        top.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.title_var = tk.StringVar(value="🧮 量化因子 · 请选择标的")
        tk.Label(top, textvariable=self.title_var, font=("", 13, "bold"),
                 bg="#E8F5E9", fg="#1B5E20").pack(side=tk.LEFT, padx=8)
        tk.Button(top, text="🔄 刷新", bg="#FFFFFF", fg="black",
                  command=lambda: self.show_stock(self.name, self.code,
                                                  self.kind, force=True)
                  ).pack(side=tk.RIGHT, padx=6)
        tk.Button(top, text="❓ 因子说明", bg="#FFFFFF", fg="black",
                  command=self._show_help).pack(side=tk.RIGHT, padx=4)
        self.status_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.status_var, font=("", 9),
                 bg="#E8F5E9", fg="#546E7A").pack(side=tk.RIGHT, padx=8)

        body = tk.Frame(parent, bg="#F8FAFC")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        body.grid_columnconfigure(0, weight=0, minsize=280)
        body.grid_columnconfigure(1, weight=3)
        body.grid_columnconfigure(2, weight=2)
        body.grid_rowconfigure(0, weight=1)

        left = tk.Frame(body, bg="#FFFFFF", bd=1, relief="solid")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.score_var = tk.StringVar(value="--")
        tk.Label(left, textvariable=self.score_var, font=("", 42, "bold"),
                 bg="#FFFFFF", fg="#546E7A").pack(pady=(14, 0))
        self.stance_var = tk.StringVar(value="等待数据")
        tk.Label(left, textvariable=self.stance_var, font=("", 14, "bold"),
                 bg="#FFFFFF", fg="#37474F").pack()
        self.pos_var = tk.StringVar(value="")
        tk.Label(left, textvariable=self.pos_var, font=("", 11),
                 bg="#FFFFFF", fg="#6D4C41", wraplength=260,
                 justify=tk.LEFT).pack(padx=8, pady=(4, 8))
        self.sub_vars = {}
        for key, label in (("trend", "趋势"), ("momentum", "动量"),
                           ("volume", "量能"), ("volatility", "波动"),
                           ("relative", "相对强弱"), ("market", "大盘")):
            row = tk.Frame(left, bg="#FFFFFF")
            row.pack(fill=tk.X, padx=10, pady=2)
            tk.Label(row, text=label, width=6, anchor="w", font=("", 11),
                     bg="#FFFFFF", fg="#37474F").pack(side=tk.LEFT)
            v = tk.StringVar(value="—")
            self.sub_vars[key] = v
            tk.Label(row, textvariable=v, anchor="w", font=("", 11, "bold"),
                     bg="#FFFFFF", fg="#546E7A").pack(side=tk.LEFT, padx=4)

        mid = tk.Frame(body, bg="#F8FAFC")
        mid.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        tk.Label(mid, text="因子明细（双击查看解释）", font=("", 11, "bold"),
                 bg="#F8FAFC", fg="#37474F").pack(anchor="w", pady=(0, 4))
        cols = ("name", "value", "rating", "desc")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings",
                                 height=16)
        for c, txt, w in (("name", "因子", 150), ("value", "数值", 160),
                          ("rating", "评级", 60), ("desc", "解读", 300)):
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill=tk.BOTH, expand=True)
        try:
            style = ttk.Style()
            style.configure("Quant.Treeview", font=("", 11),
                            rowheight=30)
            self.tree.configure(style="Quant.Treeview")
        except Exception:
            pass
        for k, c in _COLOR.items():
            self.tree.tag_configure(k, foreground=c)
        self.tree.bind("<Double-1>", self._row_popup)

        right = tk.Frame(body, bg="#FFFFFF", bd=1, relief="solid")
        right.grid(row=0, column=2, sticky="nsew")
        tk.Label(right, text="量化结论与联动", font=("", 12, "bold"),
                 bg="#FFFFFF", fg="#0D47A1").pack(anchor="w", padx=8,
                                                  pady=(8, 2))
        self.text = scrolledtext.ScrolledText(
            right, wrap=tk.WORD, font=("", 11), bg="#FFFFFF", fg="#263238",
            borderwidth=0, padx=8, pady=6)
        self.text.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

    # ── 数据 ──
    def set_status(self, s):
        self.status_var.set(s)

    def show_stock(self, name, code, kind="stock", force=False):
        if not code:
            return
        if (not force and code == self.code and kind == self.kind):
            return
        self.code, self.kind = code, kind
        self.name = name or code
        if not force and self.data and self.data.get("code") == code:
            return
        self.title_var.set(f"🧮 量化因子 · {self.name}（{code}）")
        self.status_var.set("⏳ 计算因子中…")
        self.loading = code

        def worker():
            try:
                d = fetch_quant(code, kind, self.name, force=force)
            except Exception:
                traceback.print_exc()
                d = {"error": "计算失败"}
            self.q.put(lambda: self._apply(code, d))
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

    def _apply(self, code, d):
        if code != self.code:
            return
        self.loading = None
        if not d or d.get("error"):
            self.status_var.set("⚠️ " + (d or {}).get("error", "无数据"))
            return
        self.data = d
        self.rows = d.get("factors") or []
        self.status_var.set(f"✅ {d.get('date', '')} 计算完成")
        self.score_var.set(f"{d['score']:.0f}")
        self.stance_var.set(d["stance"])
        self.pos_var.set(d["position_text"])
        try:
            self.score_var.set(f"{d['score']:.0f}")
        except Exception:
            pass
        subs = {
            "trend": d["trend_score"],
            "momentum": _clamp(50 + d["ret20"] * 3),
            "volume": d["vol_score"],
            "volatility": _clamp(100 - d["vol20"] * 12),
            "relative": d["rs_score"],
            "market": d["market_score"],
        }
        for key, v in subs.items():
            bar = "█" * int(v / 10) + "░" * (10 - max(0, int(v / 10)))
            lab = _label(v)
            self.sub_vars[key].set(f"{v:3.0f}  {bar}  {lab}")
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        for f in self.rows:
            self.tree.insert("", "end", values=(f["name"], f["value"],
                                                f["rating"], f["desc"]),
                             tags=(f["rating"],))
        self._fill_text(d)

    def _fill_text(self, d):
        lines = [
            f"【量化评分】{d['score']:.1f} / 100 → {d['stance']}",
            f"【操作建议】{d['action']}",
            f"【仓位参考】{d['position_text']}",
            "",
            f"【大盘联动】沪深300 20日 {d['idx_ret20']:+.2f}%，"
            f"20日乖离 {d['idx_dev20']:+.2f}%；"
            f"市场PE {d['mkt_pe']:.1f}，处于近10年 {d['mkt_q10']:.0f}% 分位"
            if d.get("mkt_pe") is not None and d.get("mkt_q10") is not None
            else f"【大盘联动】沪深300 20日 {d['idx_ret20']:+.2f}%，"
                 f"20日乖离 {d['idx_dev20']:+.2f}%",
            f"个股相对沪深300（20日）：{d['rs20']:+.2f} pct",
        ]
        if d.get("pe") is not None:
            mc = (f" / 总市值 {d['mcap']:.0f} 亿"
                  if d.get("mcap") is not None else "")
            lines.append(f"估值：PE {d['pe']:.1f} / PB {d['pb']:.2f}{mc}"
                         if d.get("pb") is not None
                         else f"估值：PE {d['pe']:.1f}{mc}")
        if d.get("roe") is not None:
            extra = ""
            if d.get("np_yoy") is not None:
                extra = f" / 净利增速 {d['np_yoy']:+.1f}%"
            if d.get("rev_yoy") is not None:
                extra = (f" / 营收增速 {d['rev_yoy']:+.1f}%" + extra)
            lines.append(f"基本面：ROE {d['roe']:.1f}%{extra}")
        if d.get("warnings"):
            lines += ["", "【风险/机会提示】"] + ["· " + w for w in d["warnings"]]
        lines += [
            "",
            "【与 K线 / 分时 的联动】",
            "· K线：评分基于日线MA20/60/250、MACD、RSI、20日动量；"
            "评分≥70 且回踩MA20不破可加仓，跌破MA20减一档。",
            "· 分时：分时做T建议会引用本评分；弱势或大盘评分<40 时，"
            "减少正T频率，只做反T或观望。",
            "· 现有量化按钮：本页与主程序「🤖量化总览」「🎯策略」"
            "「🎯量化因子体系」同口径，可把这里的评分作为个股过滤条件，"
            "再用 src/quant/backtest.py 的评分阈值做回测验证。",
        ]
        self.text.delete("1.0", tk.END)
        self.text.insert("1.0", "\n".join(lines))

    def _row_popup(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        name = vals[0]
        row = next((r for r in self.rows if r["name"] == name), None)
        if not row:
            return
        txt = (f"因子：{name}\n当前值：{row['value']}\n"
               f"评级：{row['rating']}\n解读：{row['desc']}\n\n"
               "该因子参与量化评分，并影响 K线/分时 的操作建议。\n"
               "评分口径：趋势40% + MACD30% + RSI20% + 动量10%；"
               "再叠加相对强弱、量能和大盘环境。")
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(self.win, f"因子解释 · {name}", txt,
                        initial_size=16, width=820, height=560)

    def _show_help(self):
        txt = (
            "量化因子说明（当前标的）\n\n"
            "一、评分构成\n"
            "· 趋势结构：MA20/60/250 排列，多头排列100分、空头0分、纠缠50分。\n"
            "· MACD：DIF 与 DEA 的方向和位置，判断动能。\n"
            "· RSI14：>75 过热、<30 超卖，需结合趋势。\n"
            "· 20日动量：月度涨跌幅，映射为0-100分。\n"
            "· 基础分 = 趋势40% + MACD30% + RSI20% + 动量10%。\n\n"
            "二、叠加项\n"
            "· 相对强弱：个股20日涨幅 − 沪深300 20日涨幅，跑赢加分。\n"
            "· 量能比：近5日均量 / 近20日均量，放量上涨加分。\n"
            "· 大盘环境：沪深300 是否在MA20/MA60上方，结合市场PE历史分位。\n"
            "· 综合分 = 基础分50% + 相对强弱15% + 量能15% + 大盘20%。\n\n"
            "三、与K线/分时的交互\n"
            "· K线：用MA20/60判断趋势，放量突破MA20是加仓信号；跌破MA20减仓。\n"
            "· 分时：评分弱或大盘弱时，分时正T降频；强势回踩均价线可低吸。\n"
            "· 双击因子行可查看单项解释；本页评分可作为主程序选股/回测的过滤条件。\n\n"
            "四、使用边界\n"
            "评分为规则化量化参考，不构成投资建议；极端行情需结合消息面与流动性。"
        )
        try:
            from ui.text_popup import show_text_popup
        except Exception:
            from src.ui.text_popup import show_text_popup
        show_text_popup(self.win, "🧮 量化因子说明", txt,
                        initial_size=16, width=940, height=720)