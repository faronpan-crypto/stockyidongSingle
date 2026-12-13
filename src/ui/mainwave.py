# -*- coding: utf-8 -*-
"""🌊 主升浪 — 主升浪启动点狙击选股

逻辑提炼自《快速捕捉主升浪的五堂课》（交易 Skill）：
  只在大趋势向上的环境里，买在主升浪「启动点」，
  吃快速拉升段，不追拉升中后段，不参与横盘与下跌修复。

入场条件（需同时满足）：
  ① 大趋势向上：close > MA20 > MA60，且 MA60 较 10 日前抬升；
  ② 均线刚发散：MA5 > MA10 > MA20 > MA60（多头排列刚形成）；
  ③ 主升浪刚启动：收盘首次突破前 60 日最高，非已拉升中后段
     （距 60 日低点涨幅 ≤ 上限、近 20 日涨幅 ≤ 25%）；
  ④ 锁定暴利区间：收盘处于近 250 日最高价 3% 以内（上方无套牢盘）；
  ⑤ 启动放量：当日量 ≥ 前 5 日均量 1.8 倍，当日涨幅 ≥ 3%。

离场：跌破 MA20（上升趋势破坏）立即离场；熊市以跑赢大盘为纪律。

本模块回溯历史同类「启动点」信号：按「持有 10 日或跌破 MA20 先到先走」
统计胜率、10 日最高涨幅、平均持有天数与破位离场占比。
"""
from __future__ import annotations

import queue
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

import tkinter as tk
from tkinter import ttk

from ui.wozaoma import _daily, _f, _spot

_MAX_PICK = 60
_WORKERS = 4
_HOLD_DAYS = 10
_HIT_GAIN = 8.0


# ═════════════════════ 大盘环境 ═════════════════════
def _index_ok():
    """上证指数是否处于上升趋势（收盘 > MA60 且 MA60 抬升）。

    返回 True / False；取数失败返回 None（不阻断扫描）。
    """
    import akshare as ak

    for fn, kw in ((ak.stock_zh_index_daily, dict(symbol="sh000001")),
                   (ak.stock_zh_index_daily_em, dict(symbol="sh000001"))):
        try:
            df = fn(**kw)
            if df is None or df.empty or len(df) < 80:
                continue
            col = "close" if "close" in df.columns else df.columns[-1]
            closes = df[col].astype(float).reset_index(drop=True)
            n = len(closes)
            ma60 = float(closes.iloc[n - 60:].mean())
            ma60_prev = float(closes.iloc[n - 70:n - 10].mean())
            return bool(closes.iloc[-1] > ma60 and ma60 > ma60_prev)
        except Exception as e:
            print(f"[主升浪] 指数取数失败: {e}", flush=True)
    return None


# ═════════════════════ 形态 ═════════════════════

def _wave_start(df, i, vol_mult=1.8, max_gain=35.0):
    """第 i 根 K 线是否为主升浪「启动点」。返回指标 dict 或 None。"""
    if i < 130:
        return None
    closes = df["close"]
    c = float(closes.iloc[i])
    prev_c = float(closes.iloc[i - 1])
    ma5 = float(closes.iloc[i - 4:i + 1].mean())
    ma10 = float(closes.iloc[i - 9:i + 1].mean())
    ma20 = float(closes.iloc[i - 19:i + 1].mean())
    ma60 = float(closes.iloc[i - 59:i + 1].mean())
    ma60_prev = float(closes.iloc[i - 69:i - 9].mean())
    # ① 大趋势向上 + ② 均线刚发散
    if not (c > ma20 > ma60 and ma60 > ma60_prev):
        return None
    if not (ma5 > ma10 > ma20):
        return None
    # ③ 首次突破前 60 日最高（启动点，而非中后段）
    hi60_prev = float(df["high"].iloc[i - 60:i].max())
    if c <= hi60_prev:
        return None
    if float(closes.iloc[i - 5:i].max()) > hi60_prev:
        return None
    pct = (c / prev_c - 1) * 100 if prev_c > 0 else 0.0
    if pct < 3.0:
        return None
    # ⑤ 启动放量
    base = float(df["volume"].iloc[i - 5:i].mean())
    vr = float(df["volume"].iloc[i]) / base if base > 0 else 0.0
    if vr < vol_mult:
        return None
    # 启动初期：距 60 日低点、近 20 日涨幅都不能太大
    lo60 = float(df["low"].iloc[i - 60:i].min())
    gain60 = (c / lo60 - 1) * 100 if lo60 > 0 else 999.0
    if gain60 > max_gain:
        return None
    c20 = float(closes.iloc[i - 20])
    gain20 = (c / c20 - 1) * 100 if c20 > 0 else 999.0
    if gain20 > 25.0:
        return None
    # ④ 暴利区间：贴近 250 日最高，上方无套牢盘
    hi250 = float(df["high"].iloc[max(0, i - 250):i + 1].max())
    hi_gap = (c / hi250 - 1) * 100 if hi250 > 0 else -99.0
    if hi_gap < -3.0:
        return None
    dev20 = (c / ma20 - 1) * 100 if ma20 > 0 else 99.0
    if dev20 > 15.0:
        return None
    return {"vr": vr, "pct": pct, "gain60": gain60, "gain20": gain20,
            "hi_gap": hi_gap, "dev20": dev20, "ma20": ma20, "ma60": ma60}


def _hist_stats(df, vol_mult, max_gain, hold_days=_HOLD_DAYS):
    """回溯历史启动点：持有 10 日或跌破 MA20 离场。"""
    n = len(df)
    ma20 = df["close"].rolling(20).mean()
    rets, gains, days, brks = [], [], [], 0
    for i in range(130, n - hold_days - 1):
        m = _wave_start(df, i, vol_mult, max_gain)
        if not m:
            continue
        entry = float(df["open"].iloc[i + 1])
        if entry <= 0:
            continue
        exit_px, exit_i, broke = 0.0, i + hold_days, False
        for j in range(i + 1, i + hold_days + 1):
            m20 = ma20.iloc[j]
            if m20 == m20 and float(df["close"].iloc[j]) < float(m20):
                exit_px, exit_i, broke = float(df["close"].iloc[j]), j, True
                break
        if exit_px <= 0:
            exit_px = float(df["close"].iloc[i + hold_days])
        rets.append((exit_px / entry - 1) * 100)
        gains.append((float(df["high"].iloc[i + 1:i + hold_days + 1].max())
                      / entry - 1) * 100)
        days.append(exit_i - i)
        brks += 1 if broke else 0
    if not rets:
        return {"n": 0}
    k = len(rets)
    return {"n": k,
            "win": sum(1 for r in rets if r > 0) / k * 100,
            "hit": sum(1 for g in gains if g >= _HIT_GAIN) / k * 100,
            "r10": sum(rets) / k,
            "gain": sum(gains) / k,
            "days": sum(days) / k,
            "brk": brks / k * 100}


def _verify(row, vol_mult, max_gain):
    df = _daily(row["code"])
    if df is None or len(df) < 140:
        return None
    i = len(df) - 1
    m = _wave_start(df, i, vol_mult, max_gain)
    if not m:
        return None
    hs = _hist_stats(df.iloc[:-1], vol_mult, max_gain)
    score = (25.0
             + max(0.0, 25.0 * (1 - m["gain60"] / max_gain))
             + max(0.0, 20.0 * (1 - abs(m["hi_gap"]) / 3.0))
             + min(15.0, m["vr"] / 1.8 * 15.0)
             + min(15.0, max(0.0, (m["pct"] - 3.0) / 4.0 * 15.0)))
    plan = ("✅ 主升浪启动 · 可集中试仓（跌破 MA20 离场）"
            if hs.get("win", 0) >= 60 and hs.get("n", 0) >= 2
            else "⏳ 启动首日观察 · 站稳前高再集中")
    return {"vr": round(m["vr"], 2), "dev20": round(m["dev20"], 1),
            "hi_gap": round(m["hi_gap"], 1),
            "gain60": round(m["gain60"], 1),
            "score": round(min(100.0, score), 1),
            "hist_n": hs.get("n", 0), "hist_win": hs.get("win"),
            "hist_r10": hs.get("r10"), "hist_gain": hs.get("gain"),
            "hist_days": hs.get("days"), "hist_brk": hs.get("brk"),
            "plan": plan, "price": round(float(df["close"].iloc[i]), 2)}


def scan(log=None, vol_mult=1.8, max_gain=35.0, max_n=_MAX_PICK) -> dict:
    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    idx = _index_ok()
    if idx is True:
        _log("🌏 大盘环境：上证处于上升趋势 ✅（具备入场资格）")
    elif idx is False:
        _log("🌏 大盘环境：上证不在上升趋势 ⚠（只做观察，不宜重仓）")
    else:
        _log("🌏 大盘环境：取数失败，按个股趋势判断")

    _log("📥 拉取全市场快照…")
    df = _spot(_log)
    df = df[(~df["name"].str.contains("ST|退", regex=True))
            & (~df["code"].str.startswith(("4", "8", "9")))
            & (df["pct"] >= 3.0) & (df["pct"] <= 20.0)
            & (df["vr_spot"] >= vol_mult * 0.8)
            & (df["turn"] >= 2.0)
            & (df["mcap"] >= 20.0)]
    if df.empty:
        return {"rows": [], "info": "今日暂无「放量强势启动」的初筛个股",
                "idx_ok": idx}
    df = df.sort_values("vr_spot", ascending=False).head(max_n)
    _log(f"🎯 初筛 {len(df)} 只进入精算（涨幅/量比/换手/市值）…")

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=_WORKERS) as ex:
        futs = {ex.submit(_verify, r, vol_mult, max_gain): r
                for _, r in df.iterrows()}
        for fu in as_completed(futs):
            r = futs[fu]
            done += 1
            if done % 10 == 0:
                _log(f"   …精算进度 {done}/{len(futs)}")
            try:
                m = fu.result()
            except Exception as e:
                print(f"[主升浪] {r['code']} 取数失败: {e}", flush=True)
                continue
            if not m:
                continue
            rows.append({"code": r["code"], "name": r["name"],
                         "pct": round(_f(r["pct"]), 2),
                         "turn": round(_f(r["turn"]), 1), **m})
    rows.sort(key=lambda x: (x["score"], x.get("hist_win") or 0),
              reverse=True)
    stats = {"n": len(rows)}
    hs = [x for x in rows if x.get("hist_n", 0) > 0]
    if hs:
        stats.update({
            "hist_n": len(hs),
            "avg_win": sum(x["hist_win"] or 0 for x in hs) / len(hs),
            "avg_r10": sum(x["hist_r10"] or 0 for x in hs) / len(hs),
            "avg_days": sum(x["hist_days"] or 0 for x in hs) / len(hs)})
    _log(f"✅ 完成：{len(rows)} 只符合「主升浪启动点」"
         + (f"，历史样本 {stats.get('hist_n', 0)} 只，"
            f"平均胜率 {stats.get('avg_win', 0):.0f}%"
            if stats.get("hist_n") else ""))
    return {"rows": rows, "stats": stats, "info": "", "idx_ok": idx}


# ═════════════════════ 窗口 ═════════════════════
_RULES = (
    "【核心理念】\n"
    "只在大趋势向上的环境里做多，逆势不参与；\n"
    "把有限资金集中押注到主升浪「启动」的暴利区间，\n"
    "不分散撒网，只吃快速拉升段。\n\n"
    "【入场条件 · 需同时满足】\n"
    "① 大趋势向上：收盘 > MA20 > MA60，且 MA60 抬升；\n"
    "② 均线刚发散：MA5 > MA10 > MA20 > MA60；\n"
    "③ 主升浪刚启动：首次突破前 60 日最高，\n"
    "   距 60 日低点涨幅 ≤ 上限（默认 35%），近 20 日 ≤25%；\n"
    "④ 锁定暴利区间：收盘在近 250 日最高 3% 以内，\n"
    "   上方无套牢盘；\n"
    "⑤ 启动放量：当日量 ≥ 前 5 日均量 1.8 倍，涨幅 ≥3%。\n\n"
    "【离场纪律】\n"
    "· 跌破 MA20（上升趋势被破坏）→ 立即离场，不恋战；\n"
    "· 熊市不追求暴利，以跑赢大盘为目标，趋势转弱即收手；\n"
    "· 不参与横盘与下跌修复，拉升结束就不持有。\n\n"
    "【仓位与风控】\n"
    "· 集中持仓：资金统一下注暴利区间，不分散；\n"
    "· 牛市可满仓进攻，熊市收缩仓位；\n"
    "· 逆势为第一风控，趋势破坏即离场；\n"
    "· 只做确定性最高的区间，回避低赔率交易。\n\n"
    "【历史胜率】\n"
    "右侧「历史次数 / 胜率 / 10日均涨 / 10日最高 / 平均持有」\n"
    "= 该股历史上同类启动点（次日开盘买入，持有 10 日\n"
    "或跌破 MA20 先到先走）的统计，仅判断信号可信度，\n"
    "不构成未来收益承诺。"
)


class MainWavePanel:
    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.title("🌊 主升浪 — 启动点狙击")
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.geometry("1500x900")
        self.q = queue.Queue()
        self._closed = False
        self.busy = False
        self.rows = []
        self._build()
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._poll()

    def _build(self):
        bar = tk.Frame(self.win, bg="#132033")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🌊 主升浪 · 启动点狙击", bg="#132033",
                 fg="#ffd54f", font=("", 15, "bold")).pack(
            side=tk.LEFT, padx=10, pady=6)
        tk.Label(bar, text="放量倍数", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(6, 2))
        self.vm_var = tk.StringVar(value="1.8 倍")
        ttk.Combobox(bar, textvariable=self.vm_var, width=7,
                     state="readonly", values=["1.5 倍", "1.8 倍",
                                               "2.0 倍", "2.5 倍",
                                               "3.0 倍"]).pack(
            side=tk.LEFT, padx=4)
        tk.Label(bar, text="距起涨", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(8, 2))
        self.gn_var = tk.StringVar(value="≤35%")
        ttk.Combobox(bar, textvariable=self.gn_var, width=7,
                     state="readonly", values=["≤25%", "≤35%", "≤45%",
                                               "≤60%"]).pack(
            side=tk.LEFT, padx=4)
        self.btn_scan = tk.Button(bar, text="🎯 主升浪选股", bg="#00695C",
                                  fg="white", relief=tk.FLAT,
                                  font=("", 11, "bold"), command=self._scan)
        self.btn_scan.pack(side=tk.LEFT, padx=8)
        tk.Button(bar, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=self.close).pack(side=tk.RIGHT, padx=8)
        self.lbl_status = tk.Label(bar, text="", bg="#132033", fg="#8b949e",
                                   font=("", 10), anchor="e")
        self.lbl_status.pack(side=tk.RIGHT, padx=8)

        pw = tk.PanedWindow(self.win, orient=tk.HORIZONTAL, sashwidth=6,
                            bg="#0b1220", bd=0)
        pw.pack(fill=tk.BOTH, expand=True)

        left = tk.Frame(pw, bg="#0d1117")
        pw.add(left, minsize=380)
        tk.Label(left, text="📖 形态要点（主升浪五堂课）", bg="#0d1117",
                 fg="#ffd54f", font=("", 12, "bold"), anchor="w").pack(
            fill=tk.X, padx=8, pady=(8, 4))
        self.rules = tk.Text(left, wrap=tk.WORD, bg="#0d1117", fg="#cfd8dc",
                             font=("PingFang SC", 10), bd=0,
                             padx=8, pady=4)
        self.rules.pack(fill=tk.BOTH, expand=True)
        self.rules.insert("1.0", _RULES)
        self.rules.config(state=tk.DISABLED)

        right = tk.Frame(pw, bg="#0b1220")
        pw.add(right, minsize=900)
        self.lbl_stats = tk.Label(
            right, text="点上方「🎯 主升浪选股」扫描启动点；"
                        "跌破 MA20 即离场",
            bg="#0b1220", fg="#4fc3f7", font=("", 12, "bold"),
            anchor="w", justify=tk.LEFT)
        self.lbl_stats.pack(fill=tk.X, padx=8, pady=(6, 2))
        cols = ("code", "name", "price", "pct", "vr", "turn", "dev20",
                "hi250", "gain60", "score", "hn", "hwin", "hr10",
                "hgain", "hdays", "plan")
        heads = ("代码", "名称", "现价", "涨幅%", "量比", "换手%",
                 "距MA20", "距250高", "起涨%", "评分", "历史次数",
                 "历史胜率", "10日均涨", "10日最高", "平均持有", "建议")
        widths = (62, 84, 62, 58, 52, 54, 62, 66, 58, 50, 62, 66, 66,
                  66, 62, 215)
        self.tv = ttk.Treeview(right, columns=cols, show="headings")
        for c, t, w in zip(cols, heads, widths):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        self.tv.tag_configure("hot", foreground="#c62828")
        self.tv.tag_configure("mid", foreground="#e65100")
        sb = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv.pack(fill=tk.BOTH, expand=True, padx=4)
        self.tv.bind("<Double-1>", self._open_kline)

        self.txt = tk.Text(self.win, height=5, wrap=tk.WORD, bg="#111a26",
                           fg="#cfd8dc", font=("", 10), bd=0)
        self.txt.pack(fill=tk.X, padx=6, pady=(0, 6))
        self.txt.config(state=tk.DISABLED)

    # ── 基础设施 ──
    def _post(self, cb):
        self.q.put(cb)

    def _poll(self):
        if self._closed:
            return
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            traceback.print_exc()
        if not self._closed:
            self.win.after(120, self._poll)

    def _log(self, msg):
        try:
            self.txt.config(state=tk.NORMAL)
            self.txt.insert(tk.END, msg + "\n")
            self.txt.see(tk.END)
            self.txt.config(state=tk.DISABLED)
        except Exception:
            pass

    def _set_status(self, msg):
        try:
            self.lbl_status.config(text=msg)
        except Exception:
            pass

    def _run(self, fn, done):
        if self.busy:
            return
        self.busy = True
        self.btn_scan.config(state=tk.DISABLED)

        def worker():
            try:
                res = fn()
            except Exception as e:
                traceback.print_exc()
                res = {"err": str(e)}
            self._post(lambda: self._finish(res, done))

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, res, done):
        self.busy = False
        try:
            self.btn_scan.config(state=tk.NORMAL)
        except Exception:
            pass
        done(res)

    # ── 扫描 ──
    def _scan(self):
        vm = float(self.vm_var.get().replace("倍", "").strip() or 1.8)
        gn = float(self.gn_var.get().replace("≤", "").replace("%", "")
                   .strip() or 35)
        self._log(f"\n🎯 扫描主升浪启动点（放量 ≥{vm:.1f} 倍，"
                  f"距起涨 ≤{gn:.0f}%）…")
        self._set_status("正在扫描…")
        self.tv.delete(*self.tv.get_children())
        self.lbl_stats.config(text="正在扫描今日全市场启动点…")

        def job():
            return scan(log=lambda m: self._post(
                lambda mm=m: self._log(mm)), vol_mult=vm, max_gain=gn)

        def done(res):
            if isinstance(res, dict) and res.get("err"):
                self._log(f"❌ 扫描失败：{res['err']}")
                self._set_status("扫描失败")
                return
            rows = res.get("rows") or []
            self.rows = rows
            self.tv.delete(*self.tv.get_children())
            for r in rows:
                tag = ("hot" if r["score"] >= 80 else
                       "mid" if r["score"] >= 60 else "")
                self.tv.insert("", tk.END, iid=r["code"], tags=(tag,),
                               values=(
                                   r["code"], r["name"], r["price"],
                                   f"{r['pct']:+.2f}", f"{r['vr']:.2f}",
                                   f"{r['turn']:.1f}", f"{r['dev20']:+.1f}%",
                                   f"{r['hi_gap']:+.1f}%",
                                   f"{r['gain60']:.0f}%",
                                   f"{r['score']:.0f}", r["hist_n"],
                                   ("—" if r["hist_win"] is None
                                    else f"{r['hist_win']:.0f}%"),
                                   ("—" if r["hist_r10"] is None
                                    else f"{r['hist_r10']:+.1f}%"),
                                   ("—" if r["hist_gain"] is None
                                    else f"{r['hist_gain']:+.1f}%"),
                                   ("—" if r["hist_days"] is None
                                    else f"{r['hist_days']:.0f}天"),
                                   r["plan"]))
            s = res.get("stats") or {}
            idx_note = {True: "大盘上升趋势 ✅ · ",
                        False: "大盘非上升趋势 ⚠ · "}.get(
                            res.get("idx_ok"), "")
            if rows:
                self.lbl_stats.config(text=(
                    idx_note + f"今日「主升浪」{len(rows)} 只 · 评分优先 · "
                    + (f"含历史样本 {s.get('hist_n', 0)} 只："
                       f"平均胜率 {s.get('avg_win', 0):.0f}% · "
                       f"10 日均涨 {s.get('avg_r10', 0):+.1f}% · "
                       f"平均持有 {s.get('avg_days', 0):.0f} 天 · "
                       if s.get("hist_n") else "")
                    + "跌破 MA20 止损"))
            else:
                self.lbl_stats.config(
                    text=res.get("info") or "今日没有同时满足五要素的个股")
            self._set_status(f"扫描完成 · {len(rows)} 只")

        self._run(job, done)

    def _open_kline(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        code = sel[0]
        name = next((r["name"] for r in self.rows if r["code"] == code),
                    code)
        try:
            from ui.high_low_swing import _quick_open_daily_kline
            _quick_open_daily_kline(self.win, code, name)
        except Exception as e:
            self._log(f"打开K线失败：{e}")

    def close(self):
        self._closed = True
        try:
            self.win.destroy()
        except Exception:
            pass


_INST = {}


def show_mainwave_dialog(parent):
    old = _INST.get("win")
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            old.win.focus_force()
            return old
    except Exception:
        pass
    inst = MainWavePanel(parent)
    _INST["win"] = inst
    return inst
