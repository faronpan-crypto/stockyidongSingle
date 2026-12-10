# -*- coding: utf-8 -*-
"""🐎 逆势黑马 — 历史大跌日 + 逆势选股 + 回溯统计

选股逻辑提炼自《如何选逆势黑马》（逆势选股法·短线操作）：
  1. 大跌日海选：大盘暴跌当日，从东财强势股池/涨停池取逆势上涨的个股；
  2. 放量确认：当日量比放大、成交量 ≥ 前 5 日均量 1.3 倍（主力借跌加仓）；
  3. 板块联动：同行业至少 2 只逆势走强，单股异动不做；
  4. 趋势闸门：30 日均线走平或多头，跌破不做；
  5. 回溯验证：统计 D+1 / D+3 / D+5 收益、5 日最高涨幅与最大回撤、命中率。

大跌日保存于 ~/.stockyidong_bigdrop_days.json，供下次直接选择回看。
"""
from __future__ import annotations

import json
import os
import queue
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

import tkinter as tk
from tkinter import ttk

_STATE = os.path.join(os.path.expanduser("~"), ".stockyidong_bigdrop_days.json")

_DEFAULT_TH = -1.5
_MAX_PICK = 45          # 单日最多精算个股数（控制网络请求量）
_POOL_WORKERS = 2       # 并发取个股日线的线程数
_HIT_GAIN = 5.0         # 5 日内最高涨幅 ≥5% 视为“命中”


def _f(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


# ═════════════════════ 大跌日存档 ═════════════════════
def load_bigdrop() -> dict:
    try:
        with open(_STATE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data.setdefault("days", [])
            return data
    except Exception:
        pass
    return {"days": [], "threshold": _DEFAULT_TH, "updated": ""}


def save_bigdrop(data: dict) -> None:
    try:
        with open(_STATE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[逆势黑马] 保存大跌日失败: {e}", flush=True)


def sync_bigdrop(threshold: float, log=None) -> dict:
    """拉取上证指数近 600 个交易日，筛出跌幅 ≤ threshold 的大跌日并保存。"""
    import datetime as dt

    import akshare as ak
    import pandas as pd

    df = ak.stock_zh_index_daily(symbol="sh000001")
    df = df.copy()
    df["dt"] = pd.to_datetime(df["date"])
    df = df.sort_values("dt")
    df["pct"] = df["close"].pct_change() * 100
    recent = df.tail(600)
    hits = recent[recent["pct"] <= threshold]
    days = []
    for _, r in hits.iterrows():
        days.append({"date": r["dt"].strftime("%Y-%m-%d"),
                     "pct": round(float(r["pct"]), 2),
                     "close": round(float(r["close"]), 2)})
    days.sort(key=lambda x: x["date"], reverse=True)
    data = {"days": days, "threshold": round(float(threshold), 2),
            "updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    save_bigdrop(data)
    if log:
        log(f"✅ 已保存 {len(days)} 个大跌日（沪指 ≤ {threshold:.1f}%，近 600 交易日）")
    return data


def day_emotion(date: str) -> dict:
    """当日涨停/跌停家数（东财涨停池/跌停池），失败返回 None。"""
    import akshare as ak

    d8 = str(date).replace("-", "")
    out = {"zt": None, "dt": None}
    try:
        out["zt"] = len(ak.stock_zt_pool_em(date=d8))
    except Exception:
        pass
    try:
        out["dt"] = len(ak.stock_zt_pool_dtgc_em(date=d8))
    except Exception:
        pass
    return out


# ═════════════════════ 选股 ═════════════════════
def _fetch_pool(date: str):
    """东财强势股池 + 涨停池，返回合并后的候选 DataFrame。"""
    import akshare as ak
    import pandas as pd

    d8 = str(date).replace("-", "")
    strong = ak.stock_zt_pool_strong_em(date=d8)
    if strong is None or strong.empty:
        return pd.DataFrame()
    strong = strong.copy()
    zt_codes = set()
    try:
        zt = ak.stock_zt_pool_em(date=d8)
        if zt is not None and not zt.empty:
            zt_codes = {str(c).zfill(6) for c in zt["代码"]}
    except Exception:
        pass
    strong["code"] = strong["代码"].map(lambda x: str(x).zfill(6))
    strong["limit_up"] = strong["code"].isin(zt_codes)
    return strong


def _stock_daily(code: str, start: str, end: str):
    """个股日线（前复权）：东财 → 新浪 → 腾讯 依次降级，统一列名。"""
    import akshare as ak
    import pandas as pd

    sym = ("sh" if code.startswith(("6", "9")) else "sz") + code
    errs = []
    try:
        h = ak.stock_zh_a_hist(symbol=code, period="daily",
                               start_date=start, end_date=end,
                               adjust="qfq")
        if h is not None and not h.empty:
            h = h.rename(columns={"日期": "dt", "收盘": "close",
                                  "最高": "high", "最低": "low",
                                  "成交量": "volume"})
            h["dt"] = pd.to_datetime(h["dt"])
            return h[["dt", "close", "high", "low", "volume"]]
    except Exception as e:
        errs.append(f"em:{str(e)[:50]}")
    try:
        h = ak.stock_zh_a_daily(symbol=sym, start_date=start, end_date=end,
                                adjust="qfq")
        if h is not None and not h.empty:
            h = h.rename(columns={"date": "dt"})
            h["dt"] = pd.to_datetime(h["dt"])
            return h[["dt", "close", "high", "low", "volume"]]
    except Exception as e:
        errs.append(f"sina:{str(e)[:50]}")
    try:
        h = ak.stock_zh_a_hist_tx(symbol=sym, start_date=start,
                                  end_date=end, adjust="qfq")
        if h is not None and not h.empty:
            h = h.rename(columns={"date": "dt"})
            h["dt"] = pd.to_datetime(h["dt"])
            return h[["dt", "close", "high", "low", "volume"]]
    except Exception as e:
        errs.append(f"tx:{str(e)[:50]}")
    raise RuntimeError("；".join(errs) or "无日线数据")


def _stock_metrics(code: str, date: str) -> dict | None:
    """个股：放量、30 日线趋势、D+1/3/5 收益与 5 日最高/回撤。"""
    import pandas as pd

    d0 = pd.Timestamp(date)
    start = (d0 - pd.Timedelta(days=130)).strftime("%Y%m%d")
    end = (d0 + pd.Timedelta(days=30)).strftime("%Y%m%d")
    h = _stock_daily(code, start, end)
    if h is None or h.empty:
        return None
    h = h.reset_index(drop=True)
    pos = h.index[h["dt"] == d0]
    if len(pos) == 0:
        return None
    i = int(pos[0])
    if i < 6:
        return None
    close = float(h.loc[i, "close"])
    vol = float(h.loc[i, "volume"])
    prev5 = h["volume"].iloc[max(0, i - 5):i]
    base = float(prev5.mean()) if len(prev5) else 0.0
    vol_ratio = vol / base if base > 0 else 0.0
    ma30 = h["close"].rolling(30).mean()
    trend_ok = False
    if i >= 30 and not pd.isna(ma30.iloc[i]) and not pd.isna(ma30.iloc[i - 5]):
        trend_ok = (close >= float(ma30.iloc[i]) * 0.98
                    and float(ma30.iloc[i]) >= float(ma30.iloc[i - 5]) * 0.995)
    fwd = h.iloc[i + 1:i + 6]

    def _ret(n):
        if len(fwd) >= n:
            return (float(fwd["close"].iloc[n - 1]) / close - 1) * 100
        return None

    gain5 = (float(fwd["high"].max()) / close - 1) * 100 if len(fwd) else None
    dd5 = (float(fwd["low"].min()) / close - 1) * 100 if len(fwd) else None
    return {"vol_ratio": round(vol_ratio, 2), "trend_ok": trend_ok,
            "r1": _ret(1), "r3": _ret(3), "r5": _ret(5),
            "gain5": gain5, "dd5": dd5, "fwd_n": len(fwd)}


def _result_tag(m: dict) -> str:
    if m.get("fwd_n", 0) < 5 or m.get("gain5") is None:
        return "⚪待观察"
    if m["gain5"] >= _HIT_GAIN and (m.get("r5") or 0) > 0:
        return "✅命中"
    if m["gain5"] >= _HIT_GAIN:
        return "🟡冲高回落"
    return "❌未达"


def scan_day(date: str, log=None, max_n: int = _MAX_PICK) -> dict:
    """对指定大跌日做逆势黑马选股 + 回溯。返回 {rows, stats, info}。"""
    import pandas as pd

    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    _log(f"📥 拉取 {date} 强势股池/涨停池…")
    pool = _fetch_pool(date)
    if pool.empty:
        return {"rows": [], "stats": {},
                "info": "当日无强势股池数据（可能休市或接口暂无该日数据）"}
    pool = pool.copy()
    pool["pct"] = pool["涨跌幅"].map(_f)
    pool["vr_pool"] = pool["量比"].map(_f)
    pool["turn"] = pool["换手率"].map(_f)
    pool["ind"] = (pool["所属行业"].astype(str)
                   if "所属行业" in pool.columns else "")
    pool["name"] = pool["名称"].astype(str)
    # 条件：逆势上涨 + 放量 + 排除 ST/退市/北交所/B 股
    ok = pool[
        (pool["pct"] > 0)
        & (pool["vr_pool"] >= 1.2)
        & (~pool["name"].str.contains("ST|退", regex=True))
        & (~pool["code"].str.startswith(("4", "8", "9")))
    ].copy()
    if ok.empty:
        return {"rows": [], "stats": {},
                "info": "该日没有满足“逆势上涨 + 放量”的个股"}
    # 板块联动：同行业逆势走强数量
    ind_cnt = ok["ind"].value_counts().to_dict()
    ok["link"] = ok["ind"].map(lambda x: int(ind_cnt.get(x, 0)))
    # 预排序后限制精算数量
    ok["pre"] = (ok["pct"].clip(0, 20) * 2
                 + ok["vr_pool"].clip(0, 10) * 6
                 + ok["turn"].clip(0, 30) * 0.4)
    ok = ok.sort_values("pre", ascending=False).head(max_n)
    _log(f"🎯 海选 {len(ok)} 只进入精算（逆势上涨·放量·联动）…")

    rows = []
    done = 0
    with ThreadPoolExecutor(max_workers=_POOL_WORKERS) as ex:
        futs = {ex.submit(_stock_metrics, r["code"], date): r
                for _, r in ok.iterrows()}
        for fu in as_completed(futs):
            r = futs[fu]
            done += 1
            if done % 8 == 0:
                _log(f"   …精算进度 {done}/{len(futs)}")
            try:
                m = fu.result()
            except Exception as e:
                print(f"[逆势黑马] {r['code']} 取数失败: {e}", flush=True)
                continue
            if not m:
                continue
            # 放量确认 + 趋势闸门（30 日线走平/多头）+ 板块联动（≥2 只）
            if m["vol_ratio"] < 1.2 or not m["trend_ok"]:
                continue
            link = int(r["link"])
            if link < 2:
                continue
            # 评分：涨幅 / 放量 / 联动 / 趋势 / 换手
            score = min(100.0,
                        min(35.0, float(r["pct"]) * 2.5)
                        + min(25.0, m["vol_ratio"] * 8)
                        + min(15.0, max(0, link - 1) * 7)
                        + (12.0 if m["trend_ok"] else 0)
                        + min(13.0, float(r["turn"]) / 2))
            rows.append({
                "code": r["code"], "name": r["name"],
                "pct": round(float(r["pct"]), 2),
                "vr": m["vol_ratio"], "turn": round(float(r["turn"]), 1),
                "ind": r["ind"], "link": link,
                "trend": m["trend_ok"],
                "score": round(score, 1),
                "r1": m["r1"], "r3": m["r3"], "r5": m["r5"],
                "gain5": m["gain5"], "dd5": m["dd5"],
                "res": _result_tag(m),
                "limit_up": bool(r.get("limit_up", False)),
            })
    rows.sort(key=lambda x: x["score"], reverse=True)
    stats = _stats(rows)
    _log(f"✅ 完成：{len(rows)} 只，5 日胜率 {stats.get('win', 0):.0f}%，"
         f"命中(≥{_HIT_GAIN:.0f}%) {stats.get('hit', 0):.0f}%")
    return {"rows": rows, "stats": stats, "info": ""}


def _stats(rows) -> dict:
    seen = [r for r in rows if r["r5"] is not None]
    if not seen:
        return {}
    n = len(seen)
    win = sum(1 for r in seen if (r["r5"] or 0) > 0) / n * 100
    hit = sum(1 for r in seen if (r["gain5"] or 0) >= _HIT_GAIN) / n * 100
    avg = lambda k: sum(float(r[k] or 0) for r in seen) / n  # noqa: E731
    return {"n": n, "win": win, "hit": hit,
            "r1": avg("r1"), "r3": avg("r3"), "r5": avg("r5"),
            "gain5": avg("gain5"), "dd5": avg("dd5")}


# ═════════════════════ 窗口 ═════════════════════
class CounterTrendPanel:
    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.title("🐎 逆势黑马 — 大跌日逆势选股与回溯")
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.geometry("1500x900")
        self.q = queue.Queue()
        self._closed = False
        self.busy = False
        self.days = []
        self.rows = []
        self._counts = {}
        self._build()
        self._load_days()
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._poll()

    # ── UI ──
    def _build(self):
        bar = tk.Frame(self.win, bg="#132033")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🐎 逆势黑马", bg="#132033", fg="#ffd54f",
                 font=("", 15, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        tk.Label(bar, text="沪指大跌阈值", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(6, 2))
        self.th_var = tk.StringVar(value="-1.5%")
        ttk.Combobox(bar, textvariable=self.th_var, width=7,
                     state="readonly",
                     values=["-1.0%", "-1.5%", "-2.0%", "-2.5%",
                             "-3.0%"]).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="🔄 同步大跌日", bg="#1f6feb", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=self._sync).pack(side=tk.LEFT, padx=6)
        self.btn_scan = tk.Button(
            bar, text="🎯 逆势选股", bg="#8E24AA", fg="white",
            relief=tk.FLAT, font=("", 11, "bold"), command=self._scan)
        self.btn_scan.pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=self.close).pack(side=tk.RIGHT, padx=8)
        self.lbl_status = tk.Label(bar, text="", bg="#132033", fg="#8b949e",
                                   font=("", 10), anchor="e")
        self.lbl_status.pack(side=tk.RIGHT, padx=8)

        pw = tk.PanedWindow(self.win, orient=tk.HORIZONTAL, sashwidth=6,
                            bg="#0b1220", bd=0)
        pw.pack(fill=tk.BOTH, expand=True)

        # 左：历史大跌日
        left = tk.Frame(pw, bg="#0d1117")
        pw.add(left, minsize=330)
        tk.Label(left, text="📉 历史大跌日 · 双击回看选股", bg="#0d1117",
                 fg="#ffd54f", font=("", 12, "bold"),
                 anchor="w").pack(fill=tk.X, padx=6, pady=(6, 2))
        cols = ("date", "pct", "close", "zt", "dt")
        self.tv_day = ttk.Treeview(left, columns=cols, show="headings",
                                   height=22)
        for c, t, w in (("date", "日期", 92), ("pct", "沪指%", 60),
                        ("close", "收盘", 74), ("zt", "涨停", 50),
                        ("dt", "跌停", 50)):
            self.tv_day.heading(c, text=t)
            self.tv_day.column(c, width=w, anchor="center")
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL,
                           command=self.tv_day.yview)
        self.tv_day.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv_day.pack(fill=tk.BOTH, expand=True, padx=(4, 0))
        self.tv_day.bind("<<TreeviewSelect>>", self._on_day_select)
        self.tv_day.bind("<Double-1>", lambda e: self._scan())
        tk.Label(left, text="条件：逆势上涨 + 量比≥1.2 + 板块联动\n"
                            "闸门：30 日均线走平/多头",
                 bg="#0d1117", fg="#8b949e", font=("", 9),
                 justify=tk.LEFT, anchor="w").pack(fill=tk.X, padx=6,
                                                   pady=4)

        # 右：候选黑马 + 回溯
        right = tk.Frame(pw, bg="#0b1220")
        pw.add(right, minsize=900)
        self.lbl_stats = tk.Label(
            right, text="选择左侧大跌日 → 点「🎯 逆势选股」查看逆势黑马与回溯",
            bg="#0b1220", fg="#4fc3f7", font=("", 12, "bold"),
            anchor="w", justify=tk.LEFT)
        self.lbl_stats.pack(fill=tk.X, padx=8, pady=(6, 2))
        cols = ("code", "name", "pct", "vr", "turn", "ind", "link",
                "trend", "score", "d1", "d3", "d5", "gain5", "dd5", "res")
        heads = ("代码", "名称", "涨幅%", "量比", "换手%", "行业", "联动",
                 "30日线", "评分", "D+1", "D+3", "D+5", "5日最高", "最大回撤",
                 "结果")
        widths = (62, 82, 58, 50, 54, 96, 46, 56, 52, 56, 56, 56, 62,
                  66, 82)
        self.tv = ttk.Treeview(right, columns=cols, show="headings")
        for c, t, w in zip(cols, heads, widths):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        self.tv.tag_configure("hit", foreground="#1b5e20")
        self.tv.tag_configure("mid", foreground="#e65100")
        self.tv.tag_configure("miss", foreground="#757575")
        sb2 = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb2.set)
        sb2.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv.pack(fill=tk.BOTH, expand=True, padx=4)
        self.tv.bind("<Double-1>", self._open_kline)

        self.txt = tk.Text(self.win, height=5, wrap=tk.WORD, bg="#111a26",
                           fg="#cfd8dc", font=("", 10), bd=0)
        self.txt.pack(fill=tk.X, padx=6, pady=(0, 6))
        self.txt.config(state=tk.DISABLED)

    # ── 工具 ──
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

    # ── 大跌日 ──
    def _load_days(self):
        data = load_bigdrop()
        self.days = data.get("days") or []
        th = data.get("threshold")
        if th is not None and any(f"{th:.1f}%" == v
                                  for v in ("-1.0%", "-1.5%", "-2.0%",
                                            "-2.5%", "-3.0%")):
            self.th_var.set(f"{th:.1f}%")
        self.tv_day.delete(*self.tv_day.get_children())
        for d in self.days:
            self.tv_day.insert("", tk.END, iid=d["date"],
                               values=(d["date"], f"{d['pct']:.2f}",
                                       d["close"], "—", "—"))
        if self.days:
            self.tv_day.selection_set(self.days[0]["date"])
        else:
            self._log("暂无大跌日存档，请先点「🔄 同步大跌日」")

    def _sync(self):
        th = float(self.th_var.get().replace("%", ""))

        def job():
            return sync_bigdrop(th, log=lambda m: self._post(
                lambda mm=m: self._log(mm)))

        self._set_status("正在同步大跌日…")
        self._log(f"🔄 同步沪指大跌日（≤ {th:.1f}%）…")
        self._run(job, self._on_synced)

    def _on_synced(self, res):
        if isinstance(res, dict) and res.get("err"):
            self._log(f"❌ 同步失败：{res['err']}")
            self._set_status("同步失败")
            return
        self._load_days()
        self._set_status(f"已同步 {len(self.days)} 个大跌日")

    def _current_date(self):
        sel = self.tv_day.selection()
        return sel[0] if sel else None

    def _on_day_select(self, _e=None):
        date = self._current_date()
        if not date or date in self._counts:
            return
        self._counts[date] = {}

        def job():
            return day_emotion(date)

        def done(res):
            self._counts[date] = res or {}
            try:
                self.tv_day.set(date, "zt", res.get("zt") if res else "—")
                self.tv_day.set(date, "dt", res.get("dt") if res else "—")
            except Exception:
                pass

        self._run(job, done)

    def _scan(self):
        date = self._current_date()
        if not date:
            self._log("请先选择左侧一个大跌日")
            return
        self._log(f"\n🎯 开始扫描 {date} 的逆势黑马…")
        self._set_status(f"正在扫描 {date}…")
        self.tv.delete(*self.tv.get_children())
        self.lbl_stats.config(text=f"正在扫描 {date}…")

        def job():
            return scan_day(date, log=lambda m: self._post(
                lambda mm=m: self._log(mm)))

        self._run(job, lambda res: self._on_scanned(date, res))

    def _on_scanned(self, date, res):
        if isinstance(res, dict) and res.get("err"):
            self._log(f"❌ 扫描失败：{res['err']}")
            self._set_status("扫描失败")
            return
        rows = res.get("rows") or []
        self.rows = rows
        self.tv.delete(*self.tv.get_children())
        for r in rows:
            tag = ("hit" if r["res"].startswith("✅")
                   else "mid" if r["res"].startswith("🟡")
                   else "miss")
            self.tv.insert("", tk.END, iid=r["code"], tags=(tag,), values=(
                r["code"], r["name"], f"{r['pct']:+.2f}", f"{r['vr']:.2f}",
                f"{r['turn']:.1f}", r["ind"], r["link"],
                "走平/多" if r["trend"] else "未达标",
                f"{r['score']:.0f}",
                _pct(r["r1"]), _pct(r["r3"]), _pct(r["r5"]),
                _pct(r["gain5"]), _pct(r["dd5"]), r["res"]))
        s = res.get("stats") or {}
        if rows and s:
            self.lbl_stats.config(text=(
                f"{date} 逆势黑马 {len(rows)} 只 · 回溯样本 {s['n']} 只 · "
                f"5日胜率 {s['win']:.0f}% · 命中(≥5%) {s['hit']:.0f}% · "
                f"均涨 D+1 {s['r1']:+.1f}% / D+3 {s['r3']:+.1f}% / "
                f"D+5 {s['r5']:+.1f}% · 5日最高 {s['gain5']:+.1f}% · "
                f"最大回撤 {s['dd5']:+.1f}%"))
        else:
            self.lbl_stats.config(
                text=f"{date}：{res.get('info') or '暂无结果'}")
        self._set_status(f"{date} 扫描完成 · {len(rows)} 只")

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


def _pct(v):
    if v is None:
        return "—"
    return f"{float(v):+.1f}%"


_INST = {}


def show_countertrend_dialog(parent):
    """工具 Tab「🐎 逆势黑马」入口（单例）。"""
    old = _INST.get("win")
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            old.win.focus_force()
            return old
    except Exception:
        pass
    inst = CounterTrendPanel(parent)
    _INST["win"] = inst
    return inst
