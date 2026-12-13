# -*- coding: utf-8 -*-
"""🏗 底部强庄 — 空中加油形态选股

逻辑提炼自《底部强庄形态之空中加油》(交易 Skill)：
  核心理念：只做有强庄介入的标的，跟随主力节奏，以「不追高」为铁律；
  「空中加油」= 强庄高位吸筹手法（洗筹 / 吸引跟风盘 / 让浮筹出局）。

入场四要素（同时满足，形态当天严禁追入）：
  ① 放量「离开」：成交量 ≥ 前 5 日均量 4~8 倍；
  ② 长上影线：上影线 ≥ 实体 2 倍，且占振幅 ≥ 45%；
  ③ 不补缺口：当日最低价高于前一日收盘（跳空缺口未回补）；
  ④ 阶段高点：收盘价距 60 日最高不超过 15%。

确认后介入路线（二选一）：
  · 回调低吸：回调缩量（放量回调不买）到关键位承接；
  · 突破回踩：放量突破前高后回踩不破再介入。

风险要点：
  · 形态当天「放量 + 长上影」追入极易被套，必须等确认；
  · 缩量是买入前提，缺口不回补是形态有效性的关键。

本模块同时回溯该股历史上的同类形态：形态后 5 日收益、最高涨幅、
缺口是否守住，给出历史胜率，辅助判断本次信号可信度。
"""
from __future__ import annotations

import queue
import threading
import traceback
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed

import tkinter as tk
from tkinter import ttk

_MAX_PICK = 40          # 单次精算个股上限（控制网络请求量）
_WORKERS = 4
_HIT_GAIN = 5.0         # 形态后 5 日最高涨幅 ≥5% 视为“命中”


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


def _daily(code: str, days: int = 460):
    """个股日线（前复权）：东财 → 腾讯 降级，含 open。"""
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
            if len(h) >= 90:
                return h
        except Exception as e:
            errs.append(str(e)[:40])
    raise RuntimeError("；".join(errs) or "无日线数据")


# ═════════════════════ 形态 ═════════════════════

def _pattern(df, i, vol_mult, shadow_ratio):
    """第 i 根 K 线是否构成空中加油形态：放量 + 长上影 + 跳空不补 + 阶段高点。"""
    if i < 60:
        return False
    r = df.iloc[i]
    prev = df.iloc[i - 1]
    base = df["volume"].iloc[i - 5:i].mean()
    if base <= 0:
        return False
    vr = float(r["volume"]) / float(base)
    if vr < vol_mult:
        return False
    o, c = float(r["open"]), float(r["close"])
    hi, lo = float(r["high"]), float(r["low"])
    up = hi - max(o, c)
    body = abs(c - o)
    rng = max(hi - lo, 1e-6)
    if up / rng < shadow_ratio or up < body * 2:
        return False
    if lo <= float(prev["close"]):        # 补了缺口
        return False
    hi60 = df["high"].iloc[max(0, i - 60):i].max()
    if float(c) < float(hi60) * 0.85:     # 不在阶段高点附近
        return False
    return True


def _hist_stats(df, vol_mult, shadow_ratio):
    """回溯该股历史同类形态：形态后 5 日表现与缺口是否守住。"""
    n = len(df)
    rets, gains, holds = [], [], []
    for i in range(60, n - 6):
        if not _pattern(df, i, vol_mult, shadow_ratio):
            continue
        entry = float(df.iloc[i + 1]["open"])
        if entry <= 0:
            continue
        fwd = df.iloc[i + 1:i + 6]
        if len(fwd) < 5:
            continue
        rets.append((float(fwd.iloc[-1]["close"]) / entry - 1) * 100)
        gains.append((float(fwd["high"].max()) / entry - 1) * 100)
        gap_base = float(df.iloc[i - 1]["close"])
        holds.append(bool(float(fwd["low"].min()) > gap_base))
    if not rets:
        return {"n": 0}
    k = len(rets)
    return {"n": k,
            "win": sum(1 for r in rets if r > 0) / k * 100,
            "hit": sum(1 for g in gains if g >= _HIT_GAIN) / k * 100,
            "r5": sum(rets) / k,
            "gain5": sum(gains) / k,
            "hold": sum(1 for h in holds if h) / k * 100}


def _verify(row, vol_mult, shadow_ratio):
    """精算单只：今日形态四项条件 + 历史同类形态统计。"""
    df = _daily(row["code"])
    if df is None or len(df) < 90:
        return None
    i = len(df) - 1
    r, prev = df.iloc[i], df.iloc[i - 1]
    base = df["volume"].iloc[i - 5:i].mean()
    if base <= 0:
        return None
    vr = float(r["volume"]) / float(base)
    o, c = float(r["open"]), float(r["close"])
    hi, lo = float(r["high"]), float(r["low"])
    up = hi - max(o, c)
    body = abs(c - o)
    rng = max(hi - lo, 1e-6)
    up_r = up / rng
    gap = lo > float(prev["close"])
    hi60 = float(df["high"].iloc[max(0, i - 60):i].max())
    dist60 = (c / hi60 - 1) * 100 if hi60 > 0 else -99.0
    ma20 = float(df["close"].iloc[i - 19:i + 1].mean())
    ma60 = float(df["close"].iloc[i - 59:i + 1].mean())
    trend = c >= ma60 and ma20 >= ma60
    # 四要素
    ok = (vr >= vol_mult and up_r >= shadow_ratio
          and up >= body * 2 and gap and dist60 >= -15.0)
    if not ok:
        return None
    hs = _hist_stats(df.iloc[:-1], vol_mult, shadow_ratio)
    score = (min(35.0, vr * 4)
             + min(20.0, up_r * 20)
             + 15.0                      # 缺口未回补
             + max(0.0, 15.0 + dist60)   # 越贴近 60 日高点分越高
             + (15.0 if trend else 0.0))
    plan = ("✅ 等回调缩量低吸" if hs.get("win", 0) >= 60 and hs.get("n", 0) >= 2
            else "⏳ 等回调缩量 / 突破回踩确认")
    return {"vr": round(vr, 2), "up_r": round(up_r * 100, 1),
            "gap": "是" if gap else "否",
            "dist60": round(dist60, 1), "trend": trend,
            "score": round(min(100.0, score), 1),
            "hist_n": hs.get("n", 0),
            "hist_win": hs.get("win"), "hist_hit": hs.get("hit"),
            "hist_r5": hs.get("r5"), "hist_gain": hs.get("gain5"),
            "hist_hold": hs.get("hold"), "plan": plan,
            "price": round(c, 2)}


def scan(log=None, vol_mult=4.0, shadow_ratio=0.45, max_n=_MAX_PICK) -> dict:
    """全市场扫描：快照初筛 → 日线精算 → 评分与历史胜率。"""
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
            & (df["pct"] > 0)
            & (df["vr_spot"] >= vol_mult * 0.8)
            & (df["turn"] >= 2.0)
            & (df["mcap"] >= 15.0)]
    if df.empty:
        return {"rows": [], "info": "今日暂无满足「放量上涨」的初筛个股"}
    df = df.sort_values("vr_spot", ascending=False).head(max_n)
    _log(f"🎯 初筛 {len(df)} 只进入精算（量比/换手/市值过滤）…")

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=_WORKERS) as ex:
        futs = {ex.submit(_verify, r, vol_mult, shadow_ratio): r
                for _, r in df.iterrows()}
        for fu in as_completed(futs):
            r = futs[fu]
            done += 1
            if done % 8 == 0:
                _log(f"   …精算进度 {done}/{len(futs)}")
            try:
                m = fu.result()
            except Exception as e:
                print(f"[底部强庄] {r['code']} 取数失败: {e}", flush=True)
                continue
            if not m:
                continue
            rows.append({"code": r["code"], "name": r["name"],
                         "pct": round(_f(r["pct"]), 2),
                         "turn": round(_f(r["turn"]), 1),
                         "vr_spot": round(_f(r["vr_spot"]), 2), **m})
    rows.sort(key=lambda x: (x["score"], x.get("hist_win") or 0), reverse=True)
    stats = {"n": len(rows)}
    if rows:
        hs = [x for x in rows if x.get("hist_n", 0) > 0]
        if hs:
            stats.update({
                "hist_n": len(hs),
                "avg_win": sum(x["hist_win"] or 0 for x in hs) / len(hs),
                "avg_hit": sum(x["hist_hit"] or 0 for x in hs) / len(hs),
                "avg_r5": sum(x["hist_r5"] or 0 for x in hs) / len(hs),
                "avg_hold": sum(x["hist_hold"] or 0 for x in hs) / len(hs)})
    _log(f"✅ 完成：{len(rows)} 只符合「空中加油」四要素"
         + (f"，历史形态样本 {stats.get('hist_n', 0)} 只，"
            f"平均胜率 {stats.get('avg_win', 0):.0f}%"
            if stats.get("hist_n") else ""))
    return {"rows": rows, "stats": stats, "info": ""}


# ═════════════════════ 窗口 ═════════════════════
_RULES = (
    "【核心理念】只做有强庄介入的标的，跟随主力节奏，以「不追高」为铁律。\n"
    "「空中加油」= 强庄高位吸筹手法：洗筹 / 吸引跟风盘 / 让浮筹出局。\n\n"
    "【入场四要素 · 需同时满足】\n"
    "① 放量离开：成交量 ≥ 前 5 日均量 4~8 倍；\n"
    "② 长上影线：上影 ≥ 实体 2 倍，且占振幅 ≥ 45%；\n"
    "③ 不补缺口：当日最低价 > 前一日收盘；\n"
    "④ 阶段高点：收盘距 60 日最高 ≤ 15%。\n\n"
    "【介入路线 · 形态当天不买】\n"
    "· 回调低吸：等回调「缩量」到关键位承接（放量回调不买）；\n"
    "· 突破回踩：放量突破前高后回踩不破再介入。\n\n"
    "【风控要点】\n"
    "· 形态当天「巨量 + 长上影」，追入极易被套，严禁当日追入；\n"
    "· 缩量是买入前提；缺口不回补是形态有效性的关键；\n"
    "· 形态未确认前轻仓，不重仓。\n\n"
    "【历史胜率】\n"
    "右侧「历史次数 / 胜率 / 均涨 / 守缺口」= 该股历史上\n"
    "同类形态（形态后第 2 日开盘买入、持有 5 日）的统计，\n"
    "用来判断本次信号可信度，不构成未来收益承诺。"
)


class BottomStrongPanel:
    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.title("🏗 底部强庄 — 空中加油选股")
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
        tk.Label(bar, text="🏗 底部强庄 · 空中加油", bg="#132033",
                 fg="#ffd54f", font=("", 15, "bold")).pack(
            side=tk.LEFT, padx=10, pady=6)
        tk.Label(bar, text="放量倍数", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(6, 2))
        self.vm_var = tk.StringVar(value="4 倍")
        ttk.Combobox(bar, textvariable=self.vm_var, width=6,
                     state="readonly", values=["3 倍", "4 倍", "5 倍",
                                               "6 倍", "8 倍"]).pack(
            side=tk.LEFT, padx=4)
        tk.Label(bar, text="上影占比", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(8, 2))
        self.sh_var = tk.StringVar(value="≥45%")
        ttk.Combobox(bar, textvariable=self.sh_var, width=7,
                     state="readonly", values=["≥40%", "≥45%", "≥50%",
                                               "≥60%"]).pack(side=tk.LEFT,
                                                             padx=4)
        self.btn_scan = tk.Button(bar, text="🎯 底部强庄选股", bg="#8E24AA",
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
        tk.Label(left, text="📖 形态要点（空中加油）", bg="#0d1117",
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
            right, text="点上方「🎯 底部强庄选股」扫描今日空中加油形态；"
                        "形态当天不买，等回调缩量/突破回踩确认",
            bg="#0b1220", fg="#4fc3f7", font=("", 12, "bold"),
            anchor="w", justify=tk.LEFT)
        self.lbl_stats.pack(fill=tk.X, padx=8, pady=(6, 2))
        cols = ("code", "name", "price", "pct", "vr", "shadow", "gap",
                "dist60", "turn", "score", "hn", "hwin", "hr5", "hhold",
                "plan")
        heads = ("代码", "名称", "现价", "涨幅%", "量比", "上影%", "缺口",
                 "距60日高", "换手%", "评分", "历史次数", "历史胜率",
                 "历史均涨", "守缺口", "建议")
        widths = (62, 84, 62, 58, 52, 54, 46, 66, 54, 50, 62, 66, 66, 60,
                  150)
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
        vm = float(self.vm_var.get().replace("倍", "").strip() or 4)
        sh = float(self.sh_var.get().replace("≥", "").replace("%", "")
                   .strip() or 45) / 100
        self._log(f"\n🎯 扫描今日空中加油形态（放量 ≥{vm:.0f} 倍，"
                  f"上影 ≥{sh * 100:.0f}%）…")
        self._set_status("正在扫描…")
        self.tv.delete(*self.tv.get_children())
        self.lbl_stats.config(text="正在扫描今日全市场形态…")

        def job():
            return scan(log=lambda m: self._post(
                lambda mm=m: self._log(mm)), vol_mult=vm, shadow_ratio=sh)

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
                                   f"{r['up_r']:.0f}%", r["gap"],
                                   f"{r['dist60']:+.1f}%",
                                   f"{r['turn']:.1f}", f"{r['score']:.0f}",
                                   r["hist_n"],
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
                    f"今日「空中加油」{len(rows)} 只 · 评分优先 · "
                    + (f"含历史形态样本 {s.get('hist_n', 0)} 只："
                       f"平均胜率 {s.get('avg_win', 0):.0f}% · "
                       f"命中(≥5%) {s.get('avg_hit', 0):.0f}% · "
                       f"5日均涨 {s.get('avg_r5', 0):+.1f}% · "
                       f"守住缺口 {s.get('avg_hold', 0):.0f}% · "
                       if s.get("hist_n") else "")
                    + "形态当天不买，等回调缩量/突破回踩"))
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


def show_bottom_strong_dialog(parent):
    """入口（单例）。"""
    old = _INST.get("win")
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            old.win.focus_force()
            return old
    except Exception:
        pass
    inst = BottomStrongPanel(parent)
    _INST["win"] = inst
    return inst
