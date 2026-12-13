# -*- coding: utf-8 -*-
"""🏇 卧槽马 — 低位箱体放量突破选股

逻辑提炼自《形态选股法》（卧槽马 · 低级突破型）：
  「卧槽马」像赛道里一匹黑马，突然出现：短线低位潜伏、主升初期放量突破，
   一旦错过不追。

入场条件（需同时满足）：
  ① 低位：股价经历一段下跌后处于相对低位（近 250 日区间下半区）；
  ② 横盘洗盘：低位长期横盘震荡 ≥ 60 日，箱体宽度 ≤ 28%；
  ③ 换手充分：低位震荡期量能不低于长期均量（筹码交换充分）；
  ④ 放量突破：当日收盘放量（≥前 5 日均量 1.8 倍）站上箱体上沿，
     突破幅度 0.3%~8%，阳线突破。

离场：跌破突破位/回踩箱体上沿支撑即离场；跌回箱体视为假突破。

风控：突破必须放量、止跌必须缩量；量价不配合不入场；
     必须确认无明显利空（避免接飞刀）；大盘破位时不逆势。

本模块同时回溯该股历史同类「箱体放量突破」信号：
形态后 5 日收益、最高涨幅、是否守住箱体上沿，给出历史胜率。
"""
from __future__ import annotations

import datetime as dt
import queue
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

import tkinter as tk
from tkinter import ttk

_MAX_PICK = 60
_WORKERS = 4
_HIT_GAIN = 5.0


def _f(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


# ═════════════════════ 数据 ═════════════════════
def _spot(log=None):
    """全市场快照：东财直连 → 新浪+腾讯 → akshare → 本地缓存。"""
    from ui.spot_all import spot_all
    return spot_all(log)


def _daily(code: str, days: int = 560):
    """个股日线（前复权）：东财 → 腾讯 降级，含 open。

    不使用新浪 stock_zh_a_daily：其内部创建 V8 上下文，多线程并发会崩溃。
    """
    import akshare as ak
    import pandas as pd

    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    s8, e8 = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
    sym = ("sh" if code.startswith(("6", "9")) else "sz") + code
    errs = []
    for fn, kw in (
            (ak.stock_zh_a_hist, dict(symbol=code, period="daily",
                                      start_date=s8, end_date=e8,
                                      adjust="qfq")),
            (ak.stock_zh_a_hist_tx, dict(symbol=sym, start_date=s8,
                                         end_date=e8, adjust="qfq"))):
        try:
            h = fn(**kw)
            if h is None or h.empty:
                continue
            h = h.rename(columns={"日期": "dt", "date": "dt", "开盘": "open",
                                  "open": "open", "收盘": "close",
                                  "最高": "high", "最低": "low",
                                  "成交量": "volume"})
            h["dt"] = pd.to_datetime(h["dt"])
            h = h[["dt", "open", "close", "high", "low", "volume"]]
            h = h.dropna().sort_values("dt").reset_index(drop=True)
            if len(h) >= 120:
                return h
        except Exception as e:
            errs.append(str(e)[:40])
    raise RuntimeError("；".join(errs) or "无日线数据")


# ═════════════════════ 形态 ═════════════════════

def _box_break(df, i, vol_mult=1.8, box_n=60, box_width=28.0):
    """第 i 根 K 线是否为「低位箱体放量突破」。返回指标 dict 或 None。"""
    if i < max(box_n + 5, 120):
        return None
    box = df.iloc[i - box_n:i]
    box_hi = float(box["high"].max())
    box_lo = float(box["low"].min())
    if box_lo <= 0:
        return None
    width = (box_hi - box_lo) / box_lo * 100
    if width > box_width:
        return None
    r = df.iloc[i]
    c, o = float(r["close"]), float(r["open"])
    if c <= o:
        return None
    brk = (c / box_hi - 1) * 100
    if not (0.3 <= brk <= 8.0):
        return None
    base = float(df["volume"].iloc[i - 5:i].mean())
    vr = float(r["volume"]) / base if base > 0 else 0.0
    if vr < vol_mult:
        return None
    # 低位：近 250 日区间下半区，且距区间高点仍有空间
    lo250 = float(df["low"].iloc[max(0, i - 250):i + 1].min())
    hi250 = float(df["high"].iloc[max(0, i - 250):i + 1].max())
    pos = (c - lo250) / (hi250 - lo250) * 100 if hi250 > lo250 else 100.0
    if pos > 45.0:
        return None
    return {"box_hi": box_hi, "box_lo": box_lo, "width": width,
            "brk": brk, "vr": vr, "pos": pos}


def _hist_stats(df, vol_mult, box_width):
    """回溯历史同类箱体突破：5 日收益 / 最高涨幅 / 是否守住箱体上沿。"""
    n = len(df)
    rets, gains, holds = [], [], []
    for i in range(125, n - 6):
        m = _box_break(df, i, vol_mult, box_width=box_width)
        if not m:
            continue
        entry = float(df.iloc[i + 1]["open"])
        if entry <= 0:
            continue
        fwd = df.iloc[i + 1:i + 6]
        if len(fwd) < 5:
            continue
        rets.append((float(fwd.iloc[-1]["close"]) / entry - 1) * 100)
        gains.append((float(fwd["high"].max()) / entry - 1) * 100)
        holds.append(bool(float(fwd["low"].min()) > m["box_hi"] * 0.97))
    if not rets:
        return {"n": 0}
    k = len(rets)
    return {"n": k,
            "win": sum(1 for r in rets if r > 0) / k * 100,
            "hit": sum(1 for g in gains if g >= _HIT_GAIN) / k * 100,
            "r5": sum(rets) / k,
            "gain5": sum(gains) / k,
            "hold": sum(1 for h in holds if h) / k * 100}


def _verify(row, vol_mult, box_width):
    df = _daily(row["code"])
    if df is None or len(df) < 140:
        return None
    i = len(df) - 1
    m = _box_break(df, i, vol_mult, box_width=box_width)
    if not m:
        return None
    r = df.iloc[i]
    c = float(r["close"])
    closes = df["close"].iloc[i - 59:i + 1]
    ma20 = float(closes.iloc[-20:].mean())
    ma60 = float(closes.mean())
    ma20_prev = float(df["close"].iloc[i - 24:i - 4].mean())
    trend = c > ma20 > ma60 and ma20 > ma20_prev
    # 换手充分：箱体期量能不低于长期均量
    box_vol = float(df["volume"].iloc[i - 60:i].mean())
    long_vol = float(df["volume"].iloc[max(0, i - 250):i].mean())
    enough = box_vol >= long_vol * 0.9 if long_vol > 0 else False
    hs = _hist_stats(df.iloc[:-1], vol_mult, box_width)
    score = (max(0.0, 25.0 * (1 - m["pos"] / 45.0))
             + max(0.0, 20.0 * (1 - m["width"] / 28.0))
             + min(25.0, m["vr"] / 1.8 * 25.0)
             + (15.0 if enough else 0.0)
             + (15.0 if trend else 0.0))
    plan = ("✅ 突破确认 · 可分批试仓（跌破箱体上沿止损）"
            if hs.get("win", 0) >= 60 and hs.get("n", 0) >= 2
            else "⏳ 突破当日观察 · 回踩箱体上沿不破再加")
    return {"vr": round(m["vr"], 2), "box_hi": round(m["box_hi"], 2),
            "brk": round(m["brk"], 1), "width": round(m["width"], 1),
            "pos": round(m["pos"], 1), "enough": enough, "trend": trend,
            "score": round(min(100.0, score), 1),
            "hist_n": hs.get("n", 0), "hist_win": hs.get("win"),
            "hist_r5": hs.get("r5"), "hist_hold": hs.get("hold"),
            "plan": plan, "price": round(c, 2)}


def scan(log=None, vol_mult=1.8, box_width=28.0, max_n=_MAX_PICK) -> dict:
    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    _log("📥 拉取全市场快照…")
    df = _spot(_log)
    df = df[(~df["name"].str.contains("ST|退", regex=True))
            & (~df["code"].str.startswith(("4", "8", "9")))
            & (df["pct"] > 2.0)
            & (df["vr_spot"] >= vol_mult * 0.8)
            & (df["turn"] >= 2.0)
            & (df["mcap"] >= 15.0)]
    if df.empty:
        return {"rows": [], "info": "今日暂无「放量上涨」的初筛个股"}
    df = df.sort_values("vr_spot", ascending=False).head(max_n)
    _log(f"🎯 初筛 {len(df)} 只进入精算（涨幅/量比/换手/市值）…")

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=_WORKERS) as ex:
        futs = {ex.submit(_verify, r, vol_mult, box_width): r
                for _, r in df.iterrows()}
        for fu in as_completed(futs):
            r = futs[fu]
            done += 1
            if done % 10 == 0:
                _log(f"   …精算进度 {done}/{len(futs)}")
            try:
                m = fu.result()
            except Exception as e:
                print(f"[卧槽马] {r['code']} 取数失败: {e}", flush=True)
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
            "avg_r5": sum(x["hist_r5"] or 0 for x in hs) / len(hs),
            "avg_hold": sum(x["hist_hold"] or 0 for x in hs) / len(hs)})
    _log(f"✅ 完成：{len(rows)} 只符合「低位箱体放量突破」"
         + (f"，历史样本 {stats.get('hist_n', 0)} 只，"
            f"平均胜率 {stats.get('avg_win', 0):.0f}%"
            if stats.get("hist_n") else ""))
    return {"rows": rows, "stats": stats, "info": ""}


# ═════════════════════ 窗口 ═════════════════════
_RULES = (
    "【核心理念】「卧槽马」像赛道里一匹黑马，突然出现：\n"
    "短线低位潜伏、主升初期放量突破，一旦错过不追。\n\n"
    "【入场条件 · 需同时满足】\n"
    "① 低位：经历一段下跌后处于相对低位（近 250 日区间下半区）；\n"
    "② 横盘洗盘：低位长期横盘 ≥60 日，箱体宽度 ≤28%；\n"
    "③ 换手充分：震荡期量能不低于长期均量，筹码交换充分；\n"
    "④ 放量突破：当日量 ≥ 箱体均量 1.8 倍，收盘站上箱体上沿\n"
    "   （突破幅度 0.3%~8%），阳线突破。\n\n"
    "【离场纪律】\n"
    "· 跌破突破位 / 回踩箱体上沿支撑失败 → 立即离场；\n"
    "· 跌回箱体内部视为假突破，无条件离场。\n\n"
    "【风控要点】\n"
    "· 突破必须放量，止跌必须缩量；量价不配合不入场；\n"
    "· 必须确认无明显利空，避免「接飞刀」；\n"
    "· 大盘破位时不逆势，支撑位是生命线；\n"
    "· 分批试仓，突破确认后再加仓。\n\n"
    "【历史胜率】\n"
    "右侧「历史次数 / 胜率 / 均涨 / 守上沿」= 该股历史上\n"
    "同类箱体突破（次日开盘买入、持有 5 日）的统计，\n"
    "用来判断本次信号可信度，不构成未来收益承诺。"
)


class WozaoMaPanel:
    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.title("🏇 卧槽马 — 低位箱体放量突破")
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
        tk.Label(bar, text="🏇 卧槽马 · 低位箱体突破", bg="#132033",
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
        tk.Label(bar, text="箱体宽度", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(8, 2))
        self.bw_var = tk.StringVar(value="≤28%")
        ttk.Combobox(bar, textvariable=self.bw_var, width=7,
                     state="readonly", values=["≤20%", "≤25%", "≤28%",
                                               "≤30%", "≤35%"]).pack(
            side=tk.LEFT, padx=4)
        self.btn_scan = tk.Button(bar, text="🎯 卧槽马选股", bg="#8E24AA",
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
        pw.add(left, minsize=360)
        tk.Label(left, text="📖 形态要点（卧槽马）", bg="#0d1117",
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
            right, text="点上方「🎯 卧槽马选股」扫描低位箱体放量突破；"
                        "跌破箱体上沿即离场",
            bg="#0b1220", fg="#4fc3f7", font=("", 12, "bold"),
            anchor="w", justify=tk.LEFT)
        self.lbl_stats.pack(fill=tk.X, padx=8, pady=(6, 2))
        cols = ("code", "name", "price", "pct", "vr", "turn", "boxhi",
                "brk", "width", "pos", "score", "hn", "hwin", "hr5",
                "hhold", "plan")
        heads = ("代码", "名称", "现价", "涨幅%", "量比", "换手%",
                 "箱体上沿", "突破%", "箱体宽", "60日位置", "评分",
                 "历史次数", "历史胜率", "历史均涨", "守上沿", "建议")
        widths = (62, 84, 62, 58, 52, 54, 68, 54, 56, 66, 50, 62, 66, 66,
                  60, 210)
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
        bw = float(self.bw_var.get().replace("≤", "").replace("%", "")
                   .strip() or 28)
        self._log(f"\n🎯 扫描低位箱体放量突破（放量 ≥{vm:.1f} 倍，"
                  f"箱体宽 ≤{bw:.0f}%）…")
        self._set_status("正在扫描…")
        self.tv.delete(*self.tv.get_children())
        self.lbl_stats.config(text="正在扫描今日全市场形态…")

        def job():
            return scan(log=lambda m: self._post(
                lambda mm=m: self._log(mm)), vol_mult=vm, box_width=bw)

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
                                   f"{r['turn']:.1f}", f"{r['box_hi']:.2f}",
                                   f"{r['brk']:+.1f}%",
                                   f"{r['width']:.0f}%",
                                   f"{r['pos']:.0f}%",
                                   f"{r['score']:.0f}", r["hist_n"],
                                   ("—" if r["hist_win"] is None
                                    else f"{r['hist_win']:.0f}%"),
                                   ("—" if r["hist_r5"] is None
                                    else f"{r['hist_r5']:+.1f}%"),
                                   ("—" if r["hist_hold"] is None
                                    else f"{r['hist_hold']:.0f}%"),
                                   r["plan"]))
            s = res.get("stats") or {}
            if rows:
                self.lbl_stats.config(text=(
                    f"今日「卧槽马」{len(rows)} 只 · 评分优先 · "
                    + (f"含历史样本 {s.get('hist_n', 0)} 只："
                       f"平均胜率 {s.get('avg_win', 0):.0f}% · "
                       f"5 日均涨 {s.get('avg_r5', 0):+.1f}% · "
                       f"守住上沿 {s.get('avg_hold', 0):.0f}% · "
                       if s.get("hist_n") else "")
                    + "跌破箱体上沿止损"))
            else:
                self.lbl_stats.config(
                    text=res.get("info") or "今日没有同时满足四要素的个股")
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


def show_wozaoma_dialog(parent):
    old = _INST.get("win")
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            old.win.focus_force()
            return old
    except Exception:
        pass
    inst = WozaoMaPanel(parent)
    _INST["win"] = inst
    return inst
