"""🛰 全市场驾驶舱 — 信息流 / 资金流 / 情绪流 / 动量广度 一屏总览

「全」按钮入口。启动后并行执行：
- 全市场宽度与涨跌停（新浪快照，复用情绪 Tab 数据）
- 个股资金流 / 南向 / 两融（复用资金流 Tab 数据）
- 行业板块强弱（同花顺行业汇总）
- 涨停池（连板数/封板资金 → 妖股）
- 指数现价、概念事件、资讯标题

量化模型：市场温度 = 0.30×情绪分 + 0.20×广度 + 0.20×赚钱效应
                        + 0.15×资金面 + 0.10×涨停质量 + 0.05×动量
输出仓位建议、风险信号与操作纪律。

供妖股/主线打标签: cockpit_tags(code)。
"""

from __future__ import annotations

import math
import queue
import threading
import time
import traceback

import tkinter as tk
from tkinter import ttk

CACHE = {"yaogu": set(), "mainline": set(), "temp": None, "res": {}}


def cockpit_tags(code: str) -> str:
    """妖股/主线打标签用: 返回如 '🐉妖股 🧭主线'，可多个"""
    try:
        c = str(code)
        t = []
        if c in CACHE.get("yaogu", set()):
            t.append("🐉妖股")
        if c in CACHE.get("mainline", set()):
            t.append("🧭主线")
        return " ".join(t)
    except Exception:
        return ""


def _f(v, d=0.0) -> float:
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


# 个股名/情绪着色：红涨、绿跌，强势股再按名称区分色阶
_WARM = ("#ff5252", "#ff7043", "#ff8a65", "#ffab40", "#ffd54f")
_COOL = ("#26a69a", "#4db6ac", "#4fc3f7", "#81d4fa", "#80cbc4")
_NEUTRAL_COLORS = ("#b0bec5", "#cfd8dc")
ALL_TAGS = set(_WARM) | set(_COOL) | set(_NEUTRAL_COLORS) | {"#ff1744"}


def row_color(pct: float, name: str = "") -> str:
    """按情绪(涨跌)与个股名给出行颜色"""
    h = abs(hash(name or ""))
    if pct >= 9.8:
        return "#ff1744"
    if pct >= 3:
        return _WARM[h % 3]
    if pct > 0:
        return _WARM[2 + h % 3]
    if pct == 0:
        return _NEUTRAL_COLORS[h % len(_NEUTRAL_COLORS)]
    if pct > -3:
        return _COOL[h % 3]
    if pct > -9.8:
        return _COOL[2 + h % 3]
    return "#26a69a"


def _setup_row_tags(tv):
    for c in ALL_TAGS:
        tv.tag_configure(c, foreground=c)


# ── 数据抓取 ──────────────────────────────────────────────────────────

def _industries() -> list:
    import akshare as ak
    df = ak.stock_board_industry_summary_ths()
    rows = []
    for _, r in df.iterrows():
        rows.append({
            "name": str(r.get("板块", "")),
            "pct": _f(r.get("涨跌幅")),
            "net": _f(r.get("净流入")),
            "up": int(_f(r.get("上涨家数"))),
            "down": int(_f(r.get("下跌家数"))),
            "leader": str(r.get("领涨股", "")),
            "leader_pct": _f(r.get("领涨股-涨跌幅")),
        })
    rows.sort(key=lambda x: x["pct"], reverse=True)
    return rows


def _zt_pool() -> dict:
    """涨停池 → 妖股候选；同时取炸板池数量"""
    import akshare as ak
    import datetime as dt
    rows, used, zb = [], "", 0
    for i in range(7):
        d = (dt.date.today() - dt.timedelta(days=i)).strftime("%Y%m%d")
        try:
            df = ak.stock_zt_pool_em(date=d)
        except Exception:
            continue
        if df is None or df.empty:
            continue
        used = d
        for _, r in df.iterrows():
            lb = int(_f(r.get("连板数"), 1))
            fund = _f(r.get("封板资金")) / 1e8
            fmv = _f(r.get("流通市值")) / 1e8
            turn = _f(r.get("换手率"))
            broke = int(_f(r.get("炸板次数")))
            score = (min(40.0, lb * 12.0)
                     + min(25.0, (fund / fmv * 100 if fmv else 0) * 4)
                     + min(20.0, turn / 10 * 4)
                     + (8.0 if broke == 0 else 0.0))
            ind = str(r.get("所属行业", ""))
            rows.append({
                "code": str(r.get("代码", "")), "name": str(r.get("名称", "")),
                "pct": _f(r.get("涨跌幅")),
                "lb": lb, "fund": fund, "turn": turn, "ind": ind,
                "broke": broke, "score": round(score, 1),
                "reason": f"{lb}连板 · 封单{fund:.2f}亿 · {ind}"
                          + (f" · 炸板{broke}次" if broke else ""),
            })
        break
    try:
        if used:
            dfz = ak.stock_zt_pool_zbgc_em(date=used)
            zb = len(dfz) if dfz is not None else 0
    except Exception:
        zb = 0
    rows.sort(key=lambda x: (x["lb"], x["score"]), reverse=True)
    return {"rows": rows[:20], "zb": zb, "date": used}


def _index_spot() -> list:
    import akshare as ak
    df = ak.stock_zh_index_spot_sina()
    want = ("上证指数", "深证成指", "创业板指")
    out = []
    for _, r in df.iterrows():
        nm = str(r.get("名称", ""))
        if nm in want:
            out.append({"name": nm, "pct": _f(r.get("涨跌幅")),
                        "price": _f(r.get("最新价"))})
    return out


def _concepts() -> list:
    import akshare as ak
    df = ak.stock_board_concept_summary_ths()
    out = []
    for _, r in df.head(12).iterrows():
        out.append({"date": str(r.get("日期", ""))[:10],
                    "name": str(r.get("概念名称", "")),
                    "event": str(r.get("驱动事件", "")),
                    "leader": str(r.get("龙头股", ""))})
    return out


def scan_market(progress=None) -> dict:
    """扫描全市场，返回驾驶舱全部数据

    注意：同花顺系接口内部使用 V8（mini_racer），并发调用会崩溃，
    因此同花顺/东财请求串行执行；情绪 Tab（新浪数据）单独线程并行。
    """
    from ui.tab_moneyflow import load_data as mf_load, _news_titles
    from ui.tab_emotion import load_data as em_load

    t0 = time.time()
    res = {"err": [], "elapsed": 0}
    em_box = {}

    def _em_worker():
        try:
            em_box["em"] = em_load()
        except Exception as e:
            em_box["err"] = str(e)

    em_thread = threading.Thread(target=_em_worker, daemon=True)
    em_thread.start()

    tasks = (("mf", "资金流", mf_load),
             ("ind", "行业板块", _industries),
             ("zt", "涨停池", _zt_pool),
             ("idx", "指数", _index_spot),
             ("cp", "概念事件", _concepts),
             ("news", "资讯", lambda: _news_titles()[:40]))
    for k, nm, fn in tasks:
        if progress:
            try:
                progress(nm)
            except Exception:
                pass
        try:
            res[k] = fn()
        except Exception as e:
            res["err"].append(f"{nm}: {e}")
            res[k] = None

    em_thread.join(timeout=180)
    res["em"] = em_box.get("em")
    if em_box.get("err"):
        res["err"].append(f"情绪: {em_box['err']}")
    mf = res.get("mf") or {}
    if mf.get("err"):
        res["err"].append(mf["err"])
    if isinstance(res.get("em"), dict):
        res["err"].extend((res["em"].get("err") or [])[:3])

    res["model"], res["yaogu"], res["mainline_codes"] = _quant(res)
    res["elapsed"] = round(time.time() - t0, 1)
    return res


# ── 量化模型 ──────────────────────────────────────────────────────────

def _quant(res: dict):
    em = res.get("em") or {}
    b = em.get("breadth") or {}
    hot = em.get("hot") or []
    mf = res.get("mf") or {}
    net = mf.get("net") or []
    mg = mf.get("margin") or {}
    north = mf.get("north") or []
    inds = res.get("ind") or []
    zt = (res.get("zt") or {}).get("rows") or []
    zb = (res.get("zt") or {}).get("zb", 0)
    idx = res.get("idx") or []

    total = max(1, b.get("total") or 1)
    up, dn = b.get("up", 0), b.get("down", 0)
    up_ratio = up / total
    med = _f(b.get("median"))
    strong, weak = b.get("strong", 0), b.get("weak", 0)
    net_sum = sum(_f(r.get("net")) for r in net)
    south = north[-1][1] if north else 0.0
    mchg = _f(mg.get("chg5"))
    lu, ld = b.get("limit_up", 0), b.get("limit_dn", 0)
    zb_rate = zb / (zb + lu) if (zb + lu) else 0.0
    avg_hot = (sum(_f(h.get("pct")) for h in hot) / len(hot)) if hot else 0.0

    def clip(x):
        return max(0.0, min(100.0, x))

    parts = {
        "emotion": clip(_f(b.get("score"), 50)),
        "breadth": clip(up_ratio * 100),
        "money": clip(50 + med * 18 + (strong - weak) / total * 100 * 2),
        "fund": clip(50 + net_sum * 0.15 + south * 0.05 + mchg * 0.03),
        "limit": clip(50 + (lu - ld) / max(1, lu + ld) * 30
                      + (0.25 - zb_rate) * 40),
        "mom": clip(50 + avg_hot * 2),
    }
    temp = (0.30 * parts["emotion"] + 0.20 * parts["breadth"]
            + 0.20 * parts["money"] + 0.15 * parts["fund"]
            + 0.10 * parts["limit"] + 0.05 * parts["mom"])

    if temp >= 75:
        pos, lvl = "7~8成", "进攻"
    elif temp >= 62:
        pos, lvl = "5~6成", "偏多"
    elif temp >= 48:
        pos, lvl = "3~5成", "均衡"
    elif temp >= 35:
        pos, lvl = "1~3成", "防守"
    else:
        pos, lvl = "0~1成", "冰点观望"

    idx_pct = idx[0]["pct"] if idx else 0.0
    risks = []
    if idx_pct > 0.3 and up_ratio < 0.45:
        risks.append("指数红盘但个股普跌 → 权重护盘/赚钱效应背离")
    if up_ratio < 0.35:
        risks.append(f"上涨占比仅 {up_ratio * 100:.0f}%，市场广度过弱")
    if zb_rate > 0.35:
        risks.append(f"炸板率 {zb_rate * 100:.0f}%，封板质量差")
    if ld > lu:
        risks.append("跌停多于涨停，亏钱效应扩散")
    if _f(b.get("loss_idx")) > 60:
        risks.append(f"散户亏钱指数 {b.get('loss_idx')}，情绪脆弱")
    if south < -30:
        risks.append(f"南向净卖 {south:+.1f}亿，跨境资金偏谨慎")
    if mchg < -100:
        risks.append(f"融资余额20日减少 {mchg:.0f}亿，杠杆资金退潮")
    if not risks:
        risks.append("未触发明显风险信号（仍需防高位股次日兑现）")

    top_ind = [r["name"] for r in inds[:10]]
    top20 = {r["name"] for r in inds[:20]}
    leaders = {r["leader"] for r in inds[:16]}
    ml_codes = {r["code"] for r in zt if r.get("ind") in top20}
    ml_codes |= {r["code"] for r in net if r.get("name") in leaders}
    max_lb = max((r["lb"] for r in zt), default=0)
    lb2 = sum(1 for r in zt if r["lb"] >= 2)
    if max_lb >= 5 and temp < 50:
        risks.append(f"连板高度 {max_lb} 板但市场温度仅 {temp:.0f} → 高位抱团与弱广度背离")
    model = {
        "temp": round(temp, 1), "parts": parts, "pos": pos, "lvl": lvl,
        "risks": risks, "up_ratio": up_ratio, "net_sum": net_sum,
        "avg_hot": avg_hot, "zb_rate": zb_rate, "idx_pct": idx_pct,
        "top_ind": top_ind, "south": south, "mchg": mchg,
        "max_lb": max_lb, "lb2": lb2,
    }
    return model, zt, ml_codes


# ── UI ────────────────────────────────────────────────────────────────

_BG = "#0d1117"
_PANEL = "#161b22"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_RED = "#ef5350"
_GREEN = "#26a69a"


class MarketCockpit:
    def __init__(self, win, root, app=None):
        self.win = win
        self.root = root
        self.app = app
        self._q = queue.Queue()
        self._busy = False
        self._peers = []
        self.cards = {}
        self.tv = {}
        self._build()
        self.refresh()
        try:
            self.win.after(150, self._poll)
        except Exception:
            pass

    # ── 线程泵 ──
    def _poll(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            self.win.after(150, self._poll)
        except Exception:
            pass

    # ── 构建 ──
    def _build(self):
        win = self.win
        win.configure(bg=_BG)
        head = tk.Frame(win, bg="#0b1220", height=48)
        head.pack(fill=tk.X)
        head.pack_propagate(False)
        tk.Label(head, text="🛰 全市场驾驶舱 · DEEPSEA",
                 bg="#0b1220", fg=_GOLD,
                 font=("", 20, "bold")).pack(side=tk.LEFT, padx=12)
        self.status = tk.StringVar(value="准备扫描…")
        tk.Label(head, textvariable=self.status, bg="#0b1220", fg=_DIM,
                 font=("", 13)).pack(side=tk.LEFT, padx=10)
        tk.Button(head, text="🔄 刷新扫描", bg="#1f6feb", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self.refresh).pack(side=tk.RIGHT, padx=8, pady=8)
        tk.Button(head, text="🤖 AI研判", bg="#EF6C00", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._ai).pack(side=tk.RIGHT, padx=4, pady=8)
        tk.Button(head, text="❓ 说明", bg="#455A64", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._help).pack(side=tk.RIGHT, padx=4, pady=8)

        # 字调 + 着色说明（单独一行，避免被标题栏挤压）
        ctrl = tk.Frame(win, bg="#0b1220")
        ctrl.pack(fill=tk.X)
        tk.Label(ctrl, text="字号", bg="#0b1220", fg=_DIM,
                 font=("", 12, "bold")).pack(side=tk.LEFT, padx=(12, 2))
        from ui.font_tools import make_font_bar
        make_font_bar(ctrl, win, bg="#0b1220", fg=_GOLD,
                      default_text="字调 +3",
                      on_change=self._redraw_cached)
        tk.Label(ctrl, text="  颜色：红=上涨 / 绿=下跌 · 同涨跌按个股名区分色阶",
                 bg="#0b1220", fg="#78909C", font=("", 12)).pack(
            side=tk.LEFT, padx=8)

        # KPI 卡片 5×2
        kpi = tk.Frame(win, bg=_BG)
        kpi.pack(fill=tk.X, padx=6, pady=(6, 2))
        defs = (("temp", "市场温度", "#FFF8E1", "#F57F17"),
                ("emotion", "情绪分", "#FFEBEE", "#B71C1C"),
                ("breadth", "上涨 / 下跌", "#E8F5E9", "#1B5E20"),
                ("limit", "涨停 / 跌停", "#FCE4EC", "#AD1457"),
                ("loss", "散户亏钱指数", "#E3F2FD", "#0D47A1"),
                ("amt", "两市成交额", "#E0F2F1", "#00695C"),
                ("south", "南向净买额", "#EDE7F6", "#4527A0"),
                ("margin", "融资余额(沪)", "#FFF3E0", "#E65100"),
                ("momentum", "领涨动量", "#F3E5F5", "#6A1B9A"),
                ("position", "建议仓位", "#E8F5E9", "#2E7D32"))
        for i, (k, t, bg, fg) in enumerate(defs):
            box = tk.Frame(kpi, bg=bg, bd=0)
            box.grid(row=i // 5, column=i % 5, sticky="nsew", padx=3, pady=3)
            tk.Label(box, text=t, bg=bg, fg=fg, font=("", 14)).pack(
                anchor="w", padx=6, pady=(3, 0))
            v = tk.StringVar(value="—")
            tk.Label(box, textvariable=v, bg=bg, fg=fg,
                     font=("", 24, "bold")).pack(anchor="w", padx=6)
            s = tk.StringVar(value="")
            tk.Label(box, textvariable=s, bg=bg, fg="#546E7A",
                     font=("", 13)).pack(anchor="w", padx=6, pady=(0, 3))
            self.cards[k] = (v, s, fg)
            kpi.columnconfigure(i % 5, weight=1)

        main = tk.PanedWindow(win, orient=tk.HORIZONTAL, sashwidth=6,
                              bg="#30363d")
        main.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        left = tk.Frame(main, bg=_BG)
        right = tk.Frame(main, bg=_BG)
        main.add(left, minsize=640)
        main.add(right, minsize=360)

        # 左：半小时图 + 表格
        chart_box = tk.Frame(left, bg="#ffffff")
        chart_box.pack(fill=tk.BOTH, expand=False)
        self.chart_box = chart_box
        self.intraday_var = tk.StringVar(value="⏳ 正在计算半小时类比路径…")
        tk.Label(left, textvariable=self.intraday_var, bg="#FFFDF7",
                 fg="#37474F", font=("PingFang SC", 12), justify=tk.LEFT,
                 anchor="w", wraplength=980).pack(fill=tk.X, padx=2, pady=2)

        nb = ttk.Notebook(left)
        nb.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        self.nb = nb
        st = ttk.Style()
        st.configure("CP.Treeview", font=("PingFang SC", 13), rowheight=34)
        st.configure("CP.Treeview.Heading",
                     font=("PingFang SC", 13, "bold"))
        cols = ("name", "code", "pct", "net", "amt", "reason")
        heads = ("名称", "代码", "涨跌幅", "净额(亿)", "成交额(亿)", "原因")
        widths = (90, 66, 70, 80, 90, 320)
        for key, title in (("net", "💵 净流入前10"),
                           ("amt", "📊 成交额前10")):
            f = ttk.Frame(nb)
            nb.add(f, text=title)
            tv = ttk.Treeview(f, columns=cols, show="headings",
                              style="CP.Treeview")
            _setup_row_tags(tv)
            for c, h, w in zip(cols, heads, widths):
                tv.heading(c, text=h)
                tv.column(c, width=w,
                          anchor="w" if c == "reason" else "center")
            tv.tag_configure("hot", foreground="#C62828")
            tv.tag_configure("up", foreground="#B71C1C")
            vs = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
            tv.configure(yscrollcommand=vs.set)
            tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vs.pack(side=tk.RIGHT, fill=tk.Y)
            tv.bind("<Double-1>", lambda e, k=key: self._dbl_stock(e, k))
            self.tv[key] = tv

        f_ind = ttk.Frame(nb)
        nb.add(f_ind, text="🧭 主线板块")
        cols2 = ("name", "pct", "net", "ud", "leader", "lpct")
        heads2 = ("板块", "涨跌幅", "净流入(亿)", "涨/跌", "领涨股", "领涨%")
        widths2 = (130, 80, 90, 90, 120, 80)
        tv_ind = ttk.Treeview(f_ind, columns=cols2, show="headings",
                              style="CP.Treeview")
        _setup_row_tags(tv_ind)
        for c, h, w in zip(cols2, heads2, widths2):
            tv_ind.heading(c, text=h)
            tv_ind.column(c, width=w, anchor="center")
        tv_ind.tag_configure("hot", foreground="#C62828")
        tv_ind.pack(fill=tk.BOTH, expand=True)
        self.tv["ind"] = tv_ind

        f_y = ttk.Frame(nb)
        nb.add(f_y, text="🐉 妖股 / 连板")
        cols3 = ("name", "code", "lb", "fund", "turn", "ind", "score")
        heads3 = ("名称", "代码", "连板", "封单(亿)", "换手", "行业", "妖股分")
        widths3 = (100, 70, 60, 80, 70, 110, 70)
        tv_y = ttk.Treeview(f_y, columns=cols3, show="headings",
                            style="CP.Treeview")
        _setup_row_tags(tv_y)
        for c, h, w in zip(cols3, heads3, widths3):
            tv_y.heading(c, text=h)
            tv_y.column(c, width=w, anchor="center")
        tv_y.tag_configure("lb3", foreground="#B71C1C")
        tv_y.pack(fill=tk.BOTH, expand=True)
        tv_y.bind("<Double-1>", lambda e: self._dbl_stock(e, "yaogu"))
        self.tv["yaogu"] = tv_y

        f_news = ttk.Frame(nb)
        nb.add(f_news, text="📰 信息流")
        self.news = tk.Text(f_news, wrap=tk.WORD, font=("PingFang SC", 13),
                            bg="#0f1620", fg=_FG, insertbackground=_FG)
        self.news.tag_configure("muted", foreground=_DIM)
        self.news.tag_configure("pos", foreground=_RED)
        self.news.tag_configure("neg", foreground=_GREEN)
        self.news.pack(fill=tk.BOTH, expand=True)

        # 右：方向盘 + 作战计划 + 量化明细
        tk.Label(right, text="🎛 方向盘 · 作战计划", bg="#0b1220", fg=_GOLD,
                 font=("", 16, "bold")).pack(fill=tk.X)
        self.wheel = tk.Canvas(right, height=240, bg="#0b1220",
                               highlightthickness=0)
        self.wheel.pack(fill=tk.X)
        self.wheel.bind(
            "<Configure>",
            lambda e: self._draw_wheel(
                (getattr(self, "_last_res", {}) or {}).get("model") or {}))
        self.plan_var = tk.StringVar(value="⏳ 等待方向盘数据…")
        self.plan_lbl = tk.Label(
            right, textvariable=self.plan_var, bg="#101b2b", fg="#ffd54f",
            font=("PingFang SC", 13, "bold"), justify=tk.LEFT,
            anchor="w", wraplength=430)
        self.plan_lbl.pack(fill=tk.X, padx=2, pady=(2, 4))
        tk.Label(right, text="📐 量化明细", bg="#0b1220", fg=_DIM,
                 font=("", 12, "bold"), anchor="w").pack(fill=tk.X, padx=2)
        self.model = tk.Text(right, wrap=tk.WORD, font=("PingFang SC", 13),
                             bg="#FFFDF7", fg="#263238")
        self.model.tag_configure("h", foreground="#0D47A1",
                                 font=("PingFang SC", 14, "bold"))
        self.model.tag_configure("k", foreground="#B71C1C",
                                 font=("PingFang SC", 13, "bold"))
        self.model.tag_configure("muted", foreground="#78909C")
        self.model.tag_configure("risk", foreground="#C62828")
        self.model.pack(fill=tk.BOTH, expand=True)
        self.model.insert("end", "⏳ 正在扫描全市场…\n"
                                 "并行执行：宽度/资金/情绪/板块/涨停池/半小时类比",
                         "muted")
        self.model.config(state=tk.DISABLED)

    # ── 刷新 ──
    def refresh(self):
        if self._busy:
            return
        self._busy = True
        self.status.set("⏳ 全市场扫描中（约 20~40 秒）…")
        self.model.config(state=tk.NORMAL)
        self.model.insert("end", "\n⏳ 重新扫描中…\n", "muted")
        self.model.see("end")
        self.model.config(state=tk.DISABLED)

        def worker():
            def prog(nm):
                self._q.put(lambda n=nm: self.status.set(f"⏳ 正在获取 {n}…"))
            try:
                res = scan_market(progress=prog)
            except Exception as e:
                res = {"err": [str(e)], "model": {}, "yaogu": []}
            self._q.put(lambda: self._apply(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, res):
        self._busy = False
        self._last_res = res
        m = res.get("model") or {}
        em = res.get("em") or {}
        b = em.get("breadth") or {}
        mf = res.get("mf") or {}
        mg = mf.get("margin") or {}
        north = mf.get("north") or []
        zt = res.get("yaogu") or []
        net = mf.get("net") or []
        amt = mf.get("amt") or []
        inds = res.get("ind") or []
        idx = res.get("idx") or []
        err = res.get("err") or []

        # 卡片
        if m:
            v, s, _ = self.cards["temp"]
            v.set(f"{m['temp']:.0f}")
            s.set(f"温度档位 · {m['lvl']}")
            v, s, _ = self.cards["position"]
            v.set(m["pos"])
            s.set("按温度分档（非投资建议）")
        if b:
            v, s, _ = self.cards["emotion"]
            v.set(f"{b.get('score', 0):.1f}")
            s.set(str(b.get("step", "")))
            v, s, _ = self.cards["breadth"]
            v.set(f"{b.get('up', 0)} / {b.get('down', 0)}")
            s.set(f"上涨占比 {m.get('up_ratio', 0) * 100:.0f}% · "
                  f"中位 {b.get('median', 0):+.2f}%")
            v, s, _ = self.cards["limit"]
            v.set(f"{b.get('limit_up', 0)} / {b.get('limit_dn', 0)}")
            s.set(f"炸板率 {m.get('zb_rate', 0) * 100:.0f}% · "
                  f"强势 {b.get('strong', 0)} / 弱势 {b.get('weak', 0)}")
            v, s, _ = self.cards["loss"]
            v.set(str(b.get("loss_idx", "—")))
            s.set("越高越脆弱")
            v, s, _ = self.cards["amt"]
            av = b.get("amt", 0) or 0
            v.set(f"{av / 1e4:.2f}万亿" if av >= 1e4 else f"{av:.0f}亿")
            s.set("全市场成交额")
        if north:
            v, s, _ = self.cards["south"]
            v.set(f"{north[-1][1]:+.1f}亿")
            s.set(f"{north[-1][0]} · 近5日 "
                  f"{sum(x[1] for x in north[-5:]):+.1f}亿")
        if mg:
            v, s, _ = self.cards["margin"]
            v.set(f"{mg.get('bal', 0):.0f}亿")
            s.set(f"20日 {mg.get('chg5', 0):+.0f}亿 · {mg.get('date', '')}")
        if m:
            v, s, _ = self.cards["momentum"]
            v.set(f"{m.get('avg_hot', 0):+.2f}%")
            s.set("领涨梯队24只均涨")

        # 表格
        self._fill_flow(net, amt)
        self._fill_ind(inds)
        self._fill_yaogu(zt)
        self._fill_news(res)

        # 图 + 文字
        self._draw(res)
        self._fill_intraday(res)
        self._fill_model(res, idx, err)
        if m:
            self._battle_plan(res, m)

        CACHE["yaogu"] = {r["code"] for r in zt}
        CACHE["mainline"] = res.get("mainline_codes") or set()
        CACHE["temp"] = m.get("temp")
        CACHE["res"] = res
        self._peers = [{"name": r["name"], "code": r["code"]}
                       for r in (net + zt)][:14]
        self.status.set(f"✅ 扫描完成 · 耗时 {res.get('elapsed', '—')}s · "
                        f"妖股 {len(zt)} / 主线 {len(CACHE['mainline'])} 只")

    def _fill_flow(self, net, amt):
        for key, rows in (("net", net), ("amt", amt)):
            tv = self.tv[key]
            tv.delete(*tv.get_children())
            for i, r in enumerate(rows):
                tv.insert("", "end", iid=f"{key}{i}{r['code']}", values=(
                    r["name"], r["code"], f"{r['pct']:+.2f}%",
                    f"{r['net']:+.2f}", f"{r['amt']:.1f}", r.get("reason", "")),
                    tags=(row_color(r["pct"], r["name"]),))

    def _fill_ind(self, inds):
        tv = self.tv["ind"]
        tv.delete(*tv.get_children())
        for i, r in enumerate(inds[:16]):
            tv.insert("", "end", iid=f"ind{i}{r['name']}", values=(
                r["name"], f"{r['pct']:+.2f}%", f"{r['net']:+.2f}",
                f"{r['up']} / {r['down']}", r["leader"],
                f"{r['leader_pct']:+.2f}%"),
                tags=(row_color(r["pct"], r["name"]),))

    def _fill_yaogu(self, zt):
        tv = self.tv["yaogu"]
        tv.delete(*tv.get_children())
        for i, r in enumerate(zt):
            h = abs(hash(r["name"]))
            if r["lb"] >= 5:
                c = "#ff1744"
            elif r["lb"] == 4:
                c = "#ff5252"
            elif r["lb"] == 3:
                c = _WARM[h % 3]
            elif r["lb"] == 2:
                c = "#ffab40"
            else:
                c = _WARM[2 + h % 3]
            tv.insert("", "end", iid=f"yg{i}{r['code']}", values=(
                r["name"], r["code"], f"{r['lb']}板",
                f"{r['fund']:.2f}", f"{r['turn']:.1f}%", r["ind"],
                f"{r['score']:.0f}"), tags=(c,))

    def _fill_news(self, res):
        tone = (res.get("em") or {}).get("tone") or {}
        self.news.config(state=tk.NORMAL)
        self.news.delete("1.0", "end")
        self.news.insert("end", f"📰 舆情统计：利好标题 {tone.get('pos', 0)} 条，"
                                f"利空 {tone.get('neg', 0)} 条\n\n", "muted")
        cps = res.get("cp") or []
        if cps:
            self.news.insert("end", "【概念事件 / 主线催化】\n", "muted")
            for c in cps:
                self.news.insert("end", f"· {c['date']} {c['name']}："
                                        f"{c['event'][:70]}\n")
            self.news.insert("end", "\n")
        titles = res.get("news") or []
        self.news.insert("end", "【近期资讯标题】\n", "muted")
        posw = ("利好", "支持", "加码", "超预期", "突破", "签约", "增长", "回购")
        negw = ("利空", "处罚", "下滑", "风险", "减持", "亏损", "调查", "退市")
        for t in titles[:30]:
            tag = ""
            if any(w in t for w in posw):
                tag = "pos"
            elif any(w in t for w in negw):
                tag = "neg"
            self.news.insert("end", f"· {t[:70]}\n", tag)
        self.news.config(state=tk.DISABLED)

    def _redraw_cached(self):
        res = getattr(self, "_last_res", None)
        if res:
            self._draw(res)
            self._draw_wheel(res.get("model") or {})

    def _draw_wheel(self, m):
        c = self.wheel
        c.delete("all")
        w = max(300, c.winfo_width() or 420)
        h = max(200, c.winfo_height() or 240)
        cx, cy = w / 2, h / 2 + 6
        R = min(w, h) * 0.33
        if not m:
            c.create_text(cx, cy, text="⏳ 等待数据…", fill=_DIM,
                          font=("PingFang SC", 13))
            return
        p = m.get("parts") or {}
        dims = (("情绪", p.get("emotion", 50)),
                ("广度", p.get("breadth", 50)),
                ("赚钱", p.get("money", 50)),
                ("资金", p.get("fund", 50)),
                ("涨停", p.get("limit", 50)),
                ("动量", p.get("mom", 50)))
        n = len(dims)
        c.create_oval(cx - R, cy - R, cx + R, cy + R,
                      outline="#22364a", width=2)
        c.create_oval(cx - R * .72, cy - R * .72, cx + R * .72, cy + R * .72,
                      outline="#16283a", width=1)
        c.create_oval(cx - R * .44, cy - R * .44, cx + R * .44, cy + R * .44,
                      outline="#16283a", width=1)
        vx = vy = 0.0
        for i, (nm, val) in enumerate(dims):
            ang = -math.pi / 2 + i * 2 * math.pi / n
            ux, uy = math.cos(ang), math.sin(ang)
            x0, y0 = cx + ux * R * .45, cy + uy * R * .45
            x1 = cx + ux * (R * .45 + R * .48 * max(0, min(100, val)) / 100)
            y1 = cy + uy * (R * .45 + R * .48 * max(0, min(100, val)) / 100)
            col = ("#ff5252" if val >= 62 else
                   "#ffab40" if val >= 48 else "#26a69a")
            c.create_line(x0, y0, x1, y1, fill=col, width=7,
                          capstyle=tk.ROUND)
            lx = cx + ux * (R + 16)
            ly = cy + uy * (R + 16)
            c.create_text(lx, ly, text=nm, fill="#c9d1d9",
                          font=("PingFang SC", 12, "bold"))
            c.create_text(lx, ly + 16, text=f"{val:.0f}", fill=col,
                          font=("PingFang SC", 12, "bold"))
            vx += (val - 50) / 50 * ux
            vy += (val - 50) / 50 * uy
        # 指针：六维合力方向
        if abs(vx) + abs(vy) > 0.05:
            ang = math.atan2(vy, vx)
        else:
            ang = -math.pi / 2
        nx, ny = cx + math.cos(ang) * R * .68, cy + math.sin(ang) * R * .68
        needle = ("#ff5252" if m.get("temp", 0) >= 62 else
                  "#ffab40" if m.get("temp", 0) >= 48 else "#26a69a")
        c.create_line(cx, cy, nx, ny, fill=needle, width=5,
                      arrow=tk.LAST)
        c.create_oval(cx - 30, cy - 30, cx + 30, cy + 30,
                      fill="#0f1b29", outline=needle, width=2)
        c.create_text(cx, cy - 8, text=f"{m.get('temp', 0):.0f}",
                      fill=_GOLD, font=("", 20, "bold"))
        c.create_text(cx, cy + 14, text=str(m.get("lvl", "")),
                      fill="#c9d1d9", font=("", 11))
        c.create_text(cx, h - 10,
                      text=f"仓位建议 {m.get('pos', '—')} · 指针=六维合力方向",
                      fill="#8b949e", font=("PingFang SC", 12))

    def _battle_plan(self, res, m):
        inds = res.get("ind") or []
        zt = res.get("yaogu") or []
        net = (res.get("mf") or {}).get("net") or []
        b = (res.get("em") or {}).get("breadth") or {}
        tops = "、".join(x["name"] for x in inds[:3]) or "主线未明"
        leaders = "、".join(f"{r['name']}({r['lb']}板)" for r in zt[:2]) or "暂无连板"
        flows = "、".join(r["name"] for r in net[:2]) or "—"
        t = m.get("temp", 50)
        if t >= 70:
            act = "进攻：主攻主线龙头，分歧回踩不破5日线加仓，不追加速板"
        elif t >= 62:
            act = "偏多：半仓主线，低吸首板/二板，回避高位加速"
        elif t >= 48:
            act = "均衡：3~5成，只做最强方向低吸，冲高兑现"
        elif t >= 35:
            act = "防守：1~3成，试错首板，反弹减仓，不接高位"
        else:
            act = "冰点：0~1成观望，等涨停回升 + 炸板率下降再试错"
        lu = b.get("limit_up", 0)
        verify = (f"涨停≥{lu}家、炸板率<25%、前十净流入不转负；"
                  "任一转弱降一档")
        risk = (m.get("risks") or ["—"])[0]
        txt = (f"【主攻方向】{tops}\n"
               f"【先锋标的】连板 {leaders} ｜ 资金 {flows}\n"
               f"【今日动作】{act}\n"
               f"【防守/风险】{risk}\n"
               f"【验证/减仓】{verify}")
        self.plan_var.set(txt)
        col = ("#ff8a80" if t >= 62 else "#ffd54f" if t >= 48 else "#80cbc4")
        self.plan_lbl.config(fg=col)
        self._draw_wheel(m)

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
        em = res.get("em") or {}
        an = em.get("analog")
        actual = em.get("actual") or []
        fig = Figure(figsize=(9.2, 2.35), dpi=90, facecolor="white")
        ax = fig.add_subplot(111)
        if an:
            slots = an.get("slots") or []
            xs = list(range(len(slots)))
            ax.plot(xs, [s["avg"] for s in slots], color="#1E88E5",
                    marker="o", lw=1.5, label="类比日预判(均值%)")
            ax.set_xticks(xs)
            ax.set_xticklabels([s["slot"] for s in slots], rotation=30,
                               fontsize=10)
        if actual:
            ax.plot(list(range(len(actual))), [a["val"] for a in actual],
                    color="#E53935", marker="s", lw=1.6, label="今日实际(%)")
        ax.axhline(0, color="#90A4AE", lw=.6)
        ax.set_title("半小时路径：类比日预判 vs 今日实际", fontsize=12)
        ax.legend(fontsize=10, loc="upper left")
        ax.grid(alpha=.2)
        fig.tight_layout()
        canvas = FigureCanvasTkAgg(fig, master=self.chart_box)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _fill_intraday(self, res):
        em = res.get("em") or {}
        an = em.get("analog") or {}
        sm = an.get("summary") or {}
        actual = em.get("actual") or []
        if not sm:
            self.intraday_var.set("⚠ 半小时类比数据暂不可用（新浪分钟接口受限）")
            return
        last = actual[-1]["val"] if actual else None
        txt = (f"区间预测：预期收盘 {sm.get('q25', 0):+.2f}% ~ "
               f"{sm.get('q75', 0):+.2f}%（中位 {sm.get('median', 0):+.2f}%） | "
               f"上涨概率 {sm.get('up_prob', 0)}% | 形态匹配 {sm.get('match', 0)}% | "
               f"最高时段 {sm.get('high_slot', '—')}（{sm.get('high_prob', 0)}%） | "
               f"最低时段 {sm.get('low_slot', '—')}（{sm.get('low_prob', 0)}%）")
        if last is not None:
            txt += f"\n当前进度：今日实际 {last:+.2f}%"
        self.intraday_var.set(txt)

    def _fill_model(self, res, idx, err):
        m = res.get("model") or {}
        b = (res.get("em") or {}).get("breadth") or {}
        p = m.get("parts") or {}
        self.model.config(state=tk.NORMAL)
        self.model.delete("1.0", "end")
        if err:
            self.model.insert("end", "⚠ " + "；".join(str(e) for e in err[:3])
                                     + "\n\n", "muted")
        if not m:
            self.model.insert("end", "数据不足，无法生成结论。\n", "muted")
            self.model.config(state=tk.DISABLED)
            return
        self.model.insert("end", f"市场温度 {m['temp']:.1f} / 100 · {m['lvl']}\n",
                          "h")
        self.model.insert("end", f"建议仓位：{m['pos']}\n\n", "k")
        if idx:
            self.model.insert("end", "【指数】" + "；".join(
                f"{i['name']} {i['pct']:+.2f}%" for i in idx) + "\n\n")
        self.model.insert("end", "【分项得分】\n", "muted")
        items = (("情绪分", "emotion", 0.30), ("市场广度", "breadth", 0.20),
                 ("赚钱效应", "money", 0.20), ("资金面", "fund", 0.15),
                 ("涨停质量", "limit", 0.10), ("动量", "mom", 0.05))
        for nm, k, w in items:
            self.model.insert("end", f"  {nm:<6} {p.get(k, 0):5.1f}  ×{w:.2f}\n")
        self.model.insert(
            "end", "\n【判定公式】\n"
                   "温度 = 0.30×情绪分 + 0.20×广度 + 0.20×赚钱效应\n"
                   "       + 0.15×资金面 + 0.10×涨停质量 + 0.05×动量\n"
                   "广度 = 上涨家数占比×100\n"
                   "赚钱效应 = 50 + 18×中位涨跌幅 + 2×(强势%-弱势%)\n"
                   "资金面 = 50 + 0.15×前十净流入 + 0.05×南向净买 + 0.03×融资20日变化\n"
                   "涨停质量 = 50 + (涨停-跌停)/(涨停+跌停)×30 + (25%-炸板率)×40\n"
                   "动量 = 50 + 2×领涨梯队均涨\n\n", "muted")
        self.model.insert("end", "【风险信号】\n", "muted")
        for r in m.get("risks") or []:
            self.model.insert("end", f"  ⚠ {r}\n", "risk")
        self.model.insert(
            "end", "\n【操作纪律】\n"
                   "  · 温度≥70：进攻，主线龙头回踩不破 5 日线可加；\n"
                   "  · 48~70：均衡，半仓做主线，避免追高连板；\n"
                   "  · 35~48：防守，只做低吸，反弹减仓；\n"
                   "  · <35：冰点观望，等涨停家数回升与炸板率下降。\n"
                   "  · 个股弱于指数且跌破 5 日线 → 优先减，不因指数红盘死扛。\n")
        if b:
            self.model.insert("end", f"\n周期：{b.get('step', '')} · "
                                     f"涨停 {b.get('limit_up', 0)} / 跌停 "
                                     f"{b.get('limit_dn', 0)} · 炸板率 "
                                     f"{m.get('zb_rate', 0) * 100:.0f}%\n"
                                     f"连板高度 {m.get('max_lb', 0)} 板 · "
                                     f"2板以上 {m.get('lb2', 0)} 家 · 强势股占比 "
                                     f"{b.get('strong', 0) / max(1, b.get('total', 1)) * 100:.1f}%\n",
                          "muted")
        src = (("宽度>情绪", bool(b)),
               ("资金流", bool((res.get("mf") or {}).get("net"))),
               ("行业板块", bool(res.get("ind"))),
               ("涨停池", bool(res.get("yaogu"))),
               ("指数", bool(res.get("idx"))),
               ("资讯", bool(res.get("news"))))
        self.model.insert(
            "end", "数据源：" + " · ".join(
                ("✅" if ok else "⚠") + nm for nm, ok in src) + "\n", "muted")
        self.model.config(state=tk.DISABLED)

    # ── 交互 ──
    def _dbl_stock(self, event, key):
        tv = event.widget
        sel = tv.selection()
        if not sel:
            return
        vals = tv.item(sel[0], "values")
        name, code = vals[0], vals[1]
        try:
            from ui.tab_finance_calendar import open_kline_dialog
            seen, peers = set(), []
            for p in self._peers:
                if p["code"] not in seen:
                    seen.add(p["code"])
                    peers.append((p["name"], p["code"]))
            if not peers:
                peers = [(name, code)]
            open_kline_dialog(tv.winfo_toplevel(), code, name, peers=peers[:12],
                              subtitle="全市场驾驶舱 · 主线/妖股/资金流")
        except Exception as e:
            print(f"[驾驶舱] 打开K线失败: {e}", flush=True)

    def _help(self):
        try:
            from ui.help_dialog import show_help_dialog
            show_help_dialog(self.win)
        except Exception as e:
            print(f"[驾驶舱] 打开说明失败: {e}", flush=True)

    def _ai(self):
        res = CACHE.get("res") or {}
        m = res.get("model") or {}
        if not m:
            return
        b = (res.get("em") or {}).get("breadth") or {}
        zt = res.get("yaogu") or []
        net = (res.get("mf") or {}).get("net") or []
        inds = res.get("ind") or []
        prompt = f"""你是 A 股全市场策略研究员。今日驾驶舱数据：
- 市场温度 {m['temp']}（{m['lvl']}），建议仓位 {m['pos']}
- 情绪分 {b.get('score')}，周期 {b.get('step')}；涨跌 {b.get('up')}/{b.get('down')}；涨停 {b.get('limit_up')} / 跌停 {b.get('limit_dn')}；炸板率 {m['zb_rate']*100:.0f}%
- 连板高度 {m.get('max_lb', 0)} 板，2板以上 {m.get('lb2', 0)} 家
- 前十净流入合计 {m['net_sum']:.1f}亿；南向 {m['south']:+.1f}亿；融资20日 {m['mchg']:+.0f}亿
- 主线板块：{'、'.join(m['top_ind'][:6])}
- 妖股/连板（前8）：{'；'.join(f"{r['name']}({r['code']}) {r['lb']}板" for r in zt[:8])}
- 资金净流入（前6）：{'；'.join(f"{r['name']} {r['net']:+.1f}亿" for r in net[:6])}

请输出 Markdown：
1. 今日市场主线与妖股结构（龙头/中军/跟风，附代码）；
2. 资金面 + 情绪面 + 动量的组合判断（进攻/均衡/防守），仓位区间；
3. 明日关键观察点（涨停家数、炸板率、净流入是否延续、南向）；
4. 主要风险与应对（若信息不足写“需核实”，不要编造）。"""
        self.model.config(state=tk.NORMAL)
        self.model.insert("end", "\n⏳ AI 研判中…\n", "muted")
        self.model.see("end")
        self.model.config(state=tk.DISABLED)

        def worker():
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                out = _call_ai_safe_vv(prompt)
            except Exception as ex:
                out = f"❌ AI 调用失败：{ex}"
            self._q.put(lambda: self._show_ai(out))

        threading.Thread(target=worker, daemon=True).start()

    def _show_ai(self, text):
        self.model.config(state=tk.NORMAL)
        self.model.insert("end", "\n" + (text or "（AI 无有效返回）") + "\n")
        self.model.see("end")
        self.model.config(state=tk.DISABLED)


def show_market_cockpit(root, app=None):
    win = tk.Toplevel(root)
    win.title("🛰 全市场驾驶舱 — DEEPSEA")
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1500x950")
    MarketCockpit(win, root, app=app)
    return win