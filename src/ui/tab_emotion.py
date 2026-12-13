# -*- coding: utf-8 -*-
"""🌡 情绪 Tab — 大盘情绪 / 情绪周期 / 半小时预判 vs 实际

数据源(失败自动降级):
- 新浪全市场快照(涨跌家数/涨停跌停/成交额)
- 东财沪深港通(南向，北向已停止披露)
- 新浪 30 分钟指数(类比日预判 + 今日实际路径)
- 本地资讯分析库(政策/舆情倾向)
"""
from __future__ import annotations

import datetime as dt
import math
import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import ttk

from data.db import DB_PATH

CACHE = {"hot": set(), "score": None, "step": "—",
         "north": [], "overseas": [], "breadth": None, "tone": None}


def emotion_tags(code: str) -> str:
    try:
        return "🌡强势" if str(code) in CACHE.get("hot", set()) else ""
    except Exception:
        return ""


def _num(s) -> float:
    s = str(s).strip()
    try:
        if s.endswith("亿"):
            return float(s[:-1])
        if s.endswith("万"):
            return float(s[:-1]) / 1e4
        return float(s)
    except Exception:
        return 0.0


def _amt_yi(v) -> float:
    """成交额统一换算为亿元(新浪快照原始单位为元)"""
    if isinstance(v, str) and (v.endswith("亿") or v.endswith("万")):
        return _num(v)
    try:
        return float(v) / 1e8
    except Exception:
        return 0.0


def _news_tone() -> dict:
    out = {"pos": 0, "neg": 0, "samples": []}
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            "SELECT title FROM yaogu_news_analysis ORDER BY id DESC LIMIT 150"
        ).fetchall()
        conn.close()
    except Exception:
        return out
    posw = ("利好", "支持", "加码", "超预期", "突破", "签约", "增长", "回购")
    negw = ("利空", "处罚", "下滑", "风险", "减持", "亏损", "调查", "退市")
    for (t,) in rows:
        t = t or ""
        p = sum(1 for w in posw if w in t)
        n = sum(1 for w in negw if w in t)
        if p > n:
            out["pos"] += 1
        elif n > p:
            out["neg"] += 1
        if len(out["samples"]) < 8 and (p or n):
            out["samples"].append(t[:60])
    return out


def _emotion_step(score: float, limit_up: int, limit_dn: int) -> str:
    if score < 25:
        return "① 冰点"
    if score < 40:
        return "② 退潮末期 / 修复初期"
    if score < 55:
        return "③ 分歧"
    if score < 70:
        return "④ 修复 / 发酵"
    if score < 85:
        return "⑤ 高潮"
    return "⑥ 过热（防退潮）"


def load_data() -> dict:
    import akshare as ak
    out = {"err": [], "breadth": None, "north": [], "analog": None,
           "actual": None, "tone": None, "hot": [], "overseas": []}

    # 1) 全市场宽度
    try:
        spot = ak.stock_zh_a_spot()
        spot = spot.copy()
        spot["pct"] = spot["涨跌幅"].astype(float)
        pct = spot["pct"]
        up = int((pct > 0).sum())
        dn = int((pct < 0).sum())
        total = max(1, len(pct))
        limit_up = int((pct >= 9.8).sum())
        limit_dn = int((pct <= -9.8).sum())
        amt = 0.0
        if "成交额" in spot.columns:
            amt = float(spot["成交额"].map(_amt_yi).sum())
        score = 50 + (up / total - 0.5) * 80
        score += min(15.0, limit_up / 2.0) - min(15.0, limit_dn)
        score = max(0.0, min(100.0, score))
        loss_idx = (dn / total * 60
                    + float((pct < -5).sum()) / total * 40 * 10)
        loss_idx = max(0.0, min(100.0, loss_idx))
        out["breadth"] = {
            "up": up, "down": dn, "flat": total - up - dn,
            "limit_up": limit_up, "limit_dn": limit_dn,
            "total": total, "amt": amt, "score": round(score, 1),
            "loss_idx": round(loss_idx, 1),
            "median": round(float(pct.median()), 2),
            "strong": int((pct >= 5).sum()),
            "weak": int((pct <= -5).sum()),
            "step": _emotion_step(score, limit_up, limit_dn),
        }
        hot = spot.sort_values("pct", ascending=False).head(24)
        for _, r in hot.iterrows():
            code = str(r["代码"])
            name = str(r["名称"])
            try:
                turn = float(r.get("换手率", 0) or 0)
            except Exception:
                turn = 0.0
            out["hot"].append({
                "code": code, "name": name, "pct": float(r["pct"]),
                "turn": turn})
    except Exception as e:
        out["err"].append(f"全市场快照: {e}")

    # 2) 南向（北向已停止披露买卖成交额）
    try:
        north = ak.stock_hsgt_hist_em(symbol="南向资金").tail(6)
        vals = []
        for _, r in north.iterrows():
            try:
                v = float(r.get("当日成交净买额"))
                if v != v:
                    v = 0.0
            except Exception:
                v = 0.0
            vals.append((str(r["日期"])[:10], round(v, 1)))
        out["north"] = vals
    except Exception as e:
        out["err"].append(f"南向资金: {e}")

    # 2b) 外围情绪（港股主要指数）
    try:
        hk = ak.stock_hk_index_spot_sina()
        want = ("恒生指数", "恒生科技指数", "恒生中国企业指数")
        rows = hk[hk["名称"].astype(str).isin(want)]
        out["overseas"] = [(str(r["名称"]), float(r["涨跌幅"]))
                           for _, r in rows.iterrows()]
    except Exception as e:
        out["err"].append(f"外围指数: {e}")

    # 3) 半小时类比预判 + 今日实际
    try:
        from ui.tab_index_pattern import (analyze_analog_days,
                                          fetch_minute_data_sina)
        an = analyze_analog_days("000001", kind="index", target_date=None,
                                 top_k=10)
        if an.get("ok"):
            out["analog"] = {
                "slots": [{"slot": s["slot"], "avg": s["avg"],
                           "up_prob": s["up_prob"]}
                          for s in an["slots"]],
                "summary": an["summary"],
                "suggestions": an["suggestions"],
                "target": an.get("target_date"),
            }
        mdf = fetch_minute_data_sina("000001", kind="index", scale=30,
                                     datalen=400)
        if mdf is not None and len(mdf):
            mdf = mdf.copy()
            mdf["date"] = mdf["date"].astype(str)
            mdf["time"] = mdf["time"].astype(str)
            dates = sorted(mdf["date"].unique())
            last = dates[-1]
            prev = dates[-2] if len(dates) > 1 else None
            g = mdf[mdf["date"] == last]
            pc = None
            if prev:
                gp = mdf[mdf["date"] == prev]
                if len(gp):
                    pc = float(gp["close"].iloc[-1])
            if pc:
                out["actual"] = [{"slot": t, "val": round(
                    (float(c) / pc - 1) * 100, 2)}
                    for t, c in zip(g["time"], g["close"])]
    except Exception as e:
        out["err"].append(f"半小时数据: {e}")

    out["tone"] = _news_tone()
    return out


class EmotionTab:
    def __init__(self, parent, root, app=None):
        self.parent = parent
        self.root = root
        self.app = app
        self._q = queue.Queue()
        self._busy = False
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
                    print(f"[情绪] 回调异常: {e}", flush=True)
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
        top = tk.Frame(wrap, bg="#B71C1C", height=40)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Label(top, text="🌡 情绪 · 周期 / 宽度 / 半小时预判",
                 bg="#B71C1C", fg="white",
                 font=("", 15, "bold")).pack(side=tk.LEFT, padx=10)
        tk.Button(top, text="🔍 放大", bg="#C62828", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._open_maximized).pack(side=tk.RIGHT, padx=6,
                                                     pady=6)
        tk.Button(top, text="🤖 AI研判", bg="#EF6C00", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._ai).pack(side=tk.RIGHT, padx=4, pady=6)
        tk.Button(top, text="🔄 刷新", bg="#2E7D32", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self.refresh).pack(side=tk.RIGHT, padx=4, pady=6)
        from ui.font_tools import make_font_bar
        make_font_bar(top, wrap, bg="#B71C1C", fg="white",
                      default_text="字调 +3",
                      on_change=self._redraw_cached)
        tk.Button(top, text="❓ 说明", bg="#455A64", fg="white",
                  font=("", 11, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._help).pack(side=tk.RIGHT, padx=4, pady=6)

        cards = tk.Frame(wrap, bg="white")
        cards.pack(fill=tk.X, padx=6, pady=(6, 2))
        self.cv = {}
        defs = (("score", "情绪分", "#FFEBEE", "#B71C1C"),
                ("step", "情绪周期", "#FFF3E0", "#E65100"),
                ("breadth", "涨 / 跌", "#E8F5E9", "#1B5E20"),
                ("limit", "涨停 / 跌停", "#FCE4EC", "#AD1457"),
                ("loss", "散户亏钱指数", "#E3F2FD", "#0D47A1"),
                ("north", "南向净买额", "#E0F2F1", "#00695C"),
                ("overseas", "外围(恒指)", "#EDE7F6", "#4527A0"))
        for i, (k, t, bg, fg) in enumerate(defs):
            box = tk.Frame(cards, bg=bg)
            box.grid(row=0, column=i, sticky="nsew", padx=3, pady=3)
            tk.Label(box, text=t, bg=bg, fg=fg,
                     font=("", 12)).pack()
            v = tk.StringVar(value="—")
            tk.Label(box, textvariable=v, bg=bg, fg=fg,
                     font=("", 15, "bold")).pack()
            self.cv[k] = v
            cards.columnconfigure(i, weight=1)

        mid = tk.PanedWindow(wrap, orient=tk.VERTICAL, sashwidth=5,
                             bg="#90A4AE")
        mid.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        chart_box = tk.Frame(mid, bg="white")
        self.chart_box = chart_box
        mid.add(chart_box, minsize=200)

        lower = tk.PanedWindow(mid, orient=tk.HORIZONTAL, sashwidth=5,
                               bg="#90A4AE")
        mid.add(lower, minsize=220)

        lb = tk.Frame(lower, bg="white")
        lower.add(lb, minsize=380)
        tk.Label(lb, text="🔥 领涨 / 涨停梯队（双击看K线）", bg="#FFF3E0",
                 fg="#E65100", font=("", 13, "bold"), anchor="w").pack(
            fill=tk.X)
        cols = ("name", "code", "pct", "turn")
        st = ttk.Style()
        st.configure("EM.Treeview", font=("PingFang SC", 13), rowheight=34)
        st.configure("EM.Treeview.Heading",
                     font=("PingFang SC", 13, "bold"))
        self.hot = ttk.Treeview(lb, columns=cols, show="headings",
                                style="EM.Treeview")
        for c, t, w in (("name", "名称", 120), ("code", "代码", 86),
                        ("pct", "涨跌幅", 86), ("turn", "换手", 76)):
            self.hot.heading(c, text=t)
            self.hot.column(c, width=w, anchor="center")
        self.hot.tag_configure("hot", foreground="#C62828")
        self.hot.pack(fill=tk.BOTH, expand=True)
        self.hot.bind("<Double-1>", self._dbl)

        right = tk.Frame(lower, bg="#0d1117")
        lower.add(right, minsize=430)
        tk.Label(right, text="🧭 驾驶舱方向盘 · 情绪/资金/动量",
                 bg="#0d1117", fg="#ffd54f", font=("PingFang SC", 13, "bold"),
                 anchor="w").pack(fill=tk.X, padx=6, pady=(4, 0))
        self.wheel = tk.Canvas(right, bg="#0d1117", height=250,
                               highlightthickness=0)
        self.wheel.pack(fill=tk.X, padx=2)
        self.plan = tk.Label(right, text="", bg="#0d1117", fg="#ffd54f",
                             font=("PingFang SC", 12, "bold"),
                             justify=tk.LEFT, anchor="w", wraplength=560)
        self.plan.pack(fill=tk.X, padx=8, pady=(0, 2))
        self.note = tk.Text(right, wrap=tk.WORD, font=("PingFang SC", 13),
                            bg="#FFFDF7", fg="#263238")
        self.note.pack(fill=tk.BOTH, expand=True, side=tk.RIGHT)
        self.note.tag_configure("muted", foreground="#78909C")
        self.note.insert("end", "⏳ 正在加载情绪数据…", "muted")
        self.note.config(state=tk.DISABLED)
        self.wheel.bind("<Configure>", lambda e: self._draw_wheel())

    def refresh(self):
        if self._busy:
            return
        self._busy = True
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n⏳ 刷新中…\n", "muted")
        self.note.see("end")
        self.note.config(state=tk.DISABLED)

        def worker():
            res = load_data()
            self._q.put(lambda: self._apply(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, res):
        self._busy = False
        self._last_res = res
        b = res.get("breadth")
        north = res.get("north") or []
        if b:
            self.cv["score"].set(str(b["score"]))
            self.cv["step"].set(b["step"])
            self.cv["breadth"].set(f"{b['up']} / {b['down']}")
            self.cv["limit"].set(f"{b['limit_up']} / {b['limit_dn']}")
            self.cv["loss"].set(str(b["loss_idx"]))
            CACHE["score"] = b["score"]
            CACHE["step"] = b["step"]
        if north:
            self.cv["north"].set(f"{north[-1][1]:+.1f}亿")
        CACHE["north"] = north
        CACHE["overseas"] = res.get("overseas") or []
        CACHE["breadth"] = b
        CACHE["tone"] = res.get("tone") or {}
        ov = res.get("overseas") or []
        for nm, pct in ov:
            if nm == "恒生指数":
                self.cv["overseas"].set(f"{pct:+.2f}%")
                break

        self.hot.delete(*self.hot.get_children())
        CACHE["hot"] = set()
        for r in res.get("hot") or []:
            if r["pct"] < 5:
                continue
            CACHE["hot"].add(r["code"])
            self.hot.insert("", "end", values=(
                r["name"], r["code"], f"{r['pct']:+.2f}%",
                f"{r['turn']:.1f}%"),
                tags=("hot",) if r["pct"] >= 9.8 else ())

        self._draw(res)
        self._write_note(res)

    def _redraw_cached(self):
        if getattr(self, "_last_res", None):
            self._draw(self._last_res)

    def _help(self):
        try:
            from ui.help_dialog import show_help_dialog
            show_help_dialog(self.wrap)
        except Exception as e:
            print(f"[情绪] 打开说明失败: {e}", flush=True)

    def _draw(self, res):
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
        an = res.get("analog")
        actual = res.get("actual") or []
        fig = Figure(figsize=(9, 2.8), dpi=90, facecolor="white")
        ax = fig.add_subplot(111)
        if an:
            slots = an["slots"]
            xs = list(range(len(slots)))
            ys = [s["avg"] for s in slots]
            ax.plot(xs, ys, color="#1E88E5", marker="o", lw=1.6,
                    label="类比日预判(均值%)")
            ax.set_xticks(xs)
            ax.set_xticklabels([s["slot"] for s in slots], rotation=30,
                               fontsize=10)
        if actual:
            xs2 = list(range(len(actual)))
            ax.plot(xs2, [a["val"] for a in actual], color="#E53935",
                    marker="s", lw=1.6, label="今日实际(%)")
        ax.axhline(0, color="#90A4AE", lw=.6)
        ax.set_title("半小时路径：类比日预判 vs 今日实际", fontsize=12)
        ax.legend(fontsize=10, loc="upper left")
        ax.grid(alpha=.2)
        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=self.chart_box)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _write_note(self, res):
        b = res.get("breadth") or {}
        an = res.get("analog")
        tone = res.get("tone") or {}
        self.note.config(state=tk.NORMAL)
        self.note.delete("1.0", "end")
        if res.get("err"):
            self.note.insert("end", "⚠ " + "；".join(res["err"][:3]) + "\n\n",
                             "muted")
        if b:
            self.note.insert("end", f"🌡 今日情绪分 {b['score']} · "
                                    f"周期 {b['step']}\n")
            self.note.insert("end", f"涨跌 {b['up']}/{b['down']}，"
                                    f"涨停 {b['limit_up']} / 跌停 "
                                    f"{b['limit_dn']}，"
                                    f"成交额 {b['amt']:.0f}亿，"
                                    f"散户亏钱指数 {b['loss_idx']}\n\n")
            self.note.insert("end", "📌 周期解读：\n"
                                    "① 冰点→试错；② 退潮末→等修复；"
                                    "③ 分歧→看龙头能否回封；"
                                    "④ 发酵→做主线；⑤ 高潮→兑现；"
                                    "⑥ 过热→降仓。\n\n")
        if an:
            sm = an["summary"]
            self.note.insert("end",
                             f"🕐 半小时预判：预期收盘 {sm['q25']:+.2f}% ~ "
                             f"{sm['q75']:+.2f}%（中位 {sm['median']:+.2f}%），"
                             f"上涨概率 {sm['up_prob']}%，匹配度 {sm['match']}%\n")
            self.note.insert("end", f"最高点时段 {sm['high_slot']}"
                                    f"（{sm['high_prob']}%），最低点时段 "
                                    f"{sm['low_slot']}（{sm['low_prob']}%）\n")
            if sm.get("high_dist"):
                self.note.insert("end", "高点分布 " + " / ".join(
                    f"{s} {p}%" for s, p in sm["high_dist"]) + "\n\n")
        self.note.insert("end", f"📰 政策/舆情情绪：利好标题 {tone.get('pos', 0)} 条，"
                                f"利空 {tone.get('neg', 0)} 条\n")
        for s in (tone.get("samples") or [])[:5]:
            self.note.insert("end", f"  · {s}\n", "muted")
        ov = res.get("overseas") or []
        if ov:
            self.note.insert(
                "end", "🖥 外围情绪：" + "；".join(
                    f"{nm} {pct:+.2f}%" for nm, pct in ov) + "\n")
        else:
            self.note.insert("end", "🖥 外围/海外：接口受限时以 A50、港股盘中为准"
                                    "（后续可接入实时源）。\n", "muted")
        self.note.config(state=tk.DISABLED)
        self._draw_wheel()

    def _wheel_dims(self):
        b = ((getattr(self, "_last_res", None) or {}).get("breadth")
             or CACHE.get("breadth") or {})
        score = float(b.get("score", 50) or 50)
        up = int(b.get("up", 0) or 0)
        dn = int(b.get("down", 0) or 0)
        total = max(1, up + dn)
        breadth = up / total * 100
        med = float(b.get("median", 0) or 0)
        strong = int(b.get("strong", 0) or 0)
        weak = int(b.get("weak", 0) or 0)
        earn = 50 + 18 * med + 2 * ((strong - weak) / total * 100)
        lu = int(b.get("limit_up", 0) or 0)
        ld = int(b.get("limit_dn", 0) or 0)
        qual = 50 + (lu - ld) / max(1, lu + ld) * 30
        nr = CACHE.get("north") or []
        money = 50 + (nr[-1][1] * 1.5 if nr else 0)
        ov = CACHE.get("overseas") or []
        ovp = sum(v for _, v in ov) / len(ov) if ov else 0
        overseas = 50 + ovp * 10

        def cl(v):
            return max(0.0, min(100.0, float(v)))

        return [("情绪", cl(score)), ("广度", cl(breadth)),
                ("赚钱", cl(earn)), ("涨停", cl(qual)),
                ("资金", cl(money)), ("外围", cl(overseas))]

    def _draw_wheel(self):
        c = getattr(self, "wheel", None)
        if c is None:
            return
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 80 or h < 80:
            return
        cx, cy = w / 2, h / 2 + 4
        R = min(w, h) / 2 - 40
        dims = self._wheel_dims()
        score = dims[0][1]
        color = ("#ef5350" if score >= 62 else
                 "#ffd54f" if score >= 48 else "#4dd0e1")
        for frac in (0.25, 0.5, 0.75, 1.0):
            c.create_oval(cx - R * frac, cy - R * frac,
                          cx + R * frac, cy + R * frac,
                          outline="#263238", width=1)
        for i, (lab, val) in enumerate(dims):
            a = math.radians(-90 + i * 60)
            col = ("#ef5350" if val >= 60 else
                   "#ffb74d" if val >= 45 else "#4dd0e1")
            xr = cx + math.cos(a) * (R * val / 100)
            yr = cy + math.sin(a) * (R * val / 100)
            c.create_line(cx, cy, xr, yr, fill=col, width=5,
                          capstyle=tk.ROUND)
            lx = cx + math.cos(a) * (R + 26)
            ly = cy + math.sin(a) * (R + 26)
            c.create_text(lx, ly, text=f"{lab} {val:.0f}",
                          fill="#e6edf3",
                          font=("PingFang SC", 10, "bold"))
        wsum = sum(v for _, v in dims) or 1
        idx = sum(i * v for i, (_, v) in enumerate(dims)) / wsum
        a = math.radians(-90 + idx * 60)
        avg = wsum / len(dims)
        c.create_line(cx, cy, cx + math.cos(a) * R * avg / 100,
                      cy + math.sin(a) * R * avg / 100,
                      fill=color, width=3, arrow=tk.LAST)
        c.create_oval(cx - 5, cy - 5, cx + 5, cy + 5,
                      fill=color, outline="")
        c.create_text(cx, cy - 10, text=f"{score:.0f}", fill=color,
                      font=("PingFang SC", 20, "bold"))
        c.create_text(cx, cy + 14, text=str(CACHE.get("step", "—")),
                      fill="#8b949e", font=("PingFang SC", 9))
        pos = ("7~8成 · 进攻" if score >= 75 else
               "5~6成 · 偏多" if score >= 62 else
               "3~5成 · 均衡" if score >= 48 else
               "1~3成 · 防守" if score >= 35 else "0~1成 · 冰点")
        b = CACHE.get("breadth") or {}
        self.plan.config(
            text=f"仓位建议：{pos}　|　涨停 {b.get('limit_up', 0)} / "
                 f"跌停 {b.get('limit_dn', 0)}　|　"
                 f"领涨 {len(CACHE.get('hot') or [])} 只",
            fg=color)

    def _dbl(self, _e=None):
        sel = self.hot.selection()
        if not sel:
            return
        v = self.hot.item(sel[0], "values")
        try:
            from ui.tab_finance_calendar import open_kline_dialog
            peers = [(r["name"], r["code"]) for r in
                     [{"name": self.hot.item(i, "values")[0],
                       "code": self.hot.item(i, "values")[1]}
                      for i in self.hot.get_children()]][:12]
            open_kline_dialog(self.hot.winfo_toplevel(), v[1], v[0],
                              peers=peers, subtitle="情绪 · 领涨梯队")
        except Exception as e:
            print(f"[情绪] 打开K线失败: {e}", flush=True)

    def _ai(self):
        _b = CACHE.get("breadth") or {}
        ov = CACHE.get("overseas") or []
        nr = CACHE.get("north") or []
        tone = CACHE.get("tone") or {}
        prompt = f"""你是 A 股情绪周期研究员。今日数据：
- 情绪分 {CACHE.get('score')}，周期 {CACHE.get('step')}
- 涨跌 {_b.get('up')}/{_b.get('down')}，涨停 {_b.get('limit_up')} / 跌停 {_b.get('limit_dn')}，散户亏钱指数 {_b.get('loss_idx')}
- 南向净买额最新：{nr[-1][1] if nr else '缺失'} 亿
- 外围：{'；'.join(f'{n} {p:+.2f}%' for n, p in ov) or '缺失'}
- 舆情：利好标题 {tone.get('pos', 0)} 条，利空 {tone.get('neg', 0)} 条
- 领涨梯队（涨幅前24，双击可见）：{('、'.join(sorted(CACHE.get('hot', set()))[:12])) or '见界面'}

请输出 Markdown：
1. 当前情绪周期 step 判断（冰点/退潮/分歧/修复/高潮/过热）与依据；
2. 今日情绪 vs 近期情绪变化，是否出现拐点；
3. 对明日的影响：进攻/防守/观望，仓位建议；
4. 散户亏钱指数与舆情（政策/网络）的解读；
5. 风险：情绪背离、外围冲击、政策低于预期。
缺失数据写“需核实”，不要编造。"""
        self.note.config(state=tk.NORMAL)
        self.note.insert("end", "\n⏳ AI 研判中…\n", "muted")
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
            win.title("🌡 情绪 — DEEPSEA")
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            win.geometry(f"{sw}x{sh - 40}+0+0")
            EmotionTab(win, win, app=self.app)
        except Exception as e:
            print(f"[情绪] 最大化失败: {e}", flush=True)


def build_emotion_tab(parent, root, app=None):
    return EmotionTab(parent, root, app)