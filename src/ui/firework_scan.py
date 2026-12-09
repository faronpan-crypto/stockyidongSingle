"""🎆 烟花撒网 — 选股撒网 · 自动撒网

主界面「🎆烟花」入口。全市场涨跌/涨停池/行业板块 → 烟花网络图：
- 左：股票池（涨幅榜）
- 中：核心概念（行业板块强弱）
- 中图：烟花撒网动画（中心撒网 → 概念节点 → 粒子）
- 右：烟花撒网（涨停/连板/强势股）
底部：监控股票池数量、风口前哨资金、盘口涨跌、涨停/跌停。
双击个股 → 一目均衡图。
"""

from __future__ import annotations

import math
import queue
import random
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import tkinter as tk
from tkinter import ttk

_BG = "#05080f"
_PANEL = "#0b1220"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_CYAN = "#4fc3f7"


def _f(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


def _color(p: float) -> str:
    if p >= 3:
        return "#ff5252"
    if p >= 1:
        return "#ffab40"
    if p >= -1:
        return "#4fc3f7"
    return "#26a69a"


# ── 数据 ──────────────────────────────────────────────────────────────

def _spot() -> dict:
    import akshare as ak
    df = ak.stock_zh_a_spot()
    df = df.copy()
    df["pct"] = df["涨跌幅"].astype(float)
    pct = df["pct"]
    up = int((pct > 0).sum())
    dn = int((pct < 0).sum())
    lu = int((pct >= 9.8).sum())
    ld = int((pct <= -9.8).sum())
    hot = df.sort_values("pct", ascending=False).head(40)
    rows = []
    for _, r in hot.iterrows():
        rows.append({"code": str(r["代码"]), "name": str(r["名称"]),
                     "pct": float(r["pct"]),
                     "turn": _f(r.get("换手率"))})
    return {"rows": rows, "up": up, "down": dn, "limit_up": lu,
            "limit_dn": ld, "total": len(df)}


def scan_market() -> dict:
    from ui.market_cockpit import _industries, _zt_pool

    t0 = time.time()
    res = {"err": [], "elapsed": 0}
    with ThreadPoolExecutor(max_workers=3) as ex:
        fs = ex.submit(_spot)
        fi = ex.submit(_industries)
        fz = ex.submit(_zt_pool)
        try:
            res["spot"] = fs.result()
        except Exception as e:
            res["err"].append(f"行情: {e}")
            res["spot"] = {}
        try:
            res["ind"] = fi.result()
        except Exception as e:
            res["err"].append(f"板块: {e}")
            res["ind"] = []
        try:
            res["zt"] = fz.result()
        except Exception as e:
            res["err"].append(f"涨停池: {e}")
            res["zt"] = {"rows": [], "zb": 0}

    spot = res.get("spot") or {}
    inds = res.get("ind") or []
    zt = (res.get("zt") or {}).get("rows") or []
    lu = spot.get("limit_up", 0)
    zb = (res.get("zt") or {}).get("zb", 0)

    # 撒网名单：连板优先，其次涨停池，再其次涨幅榜
    net_rows = []
    seen = set()
    for r in sorted(zt, key=lambda x: (x["lb"], x["score"]), reverse=True):
        if r["code"] in seen:
            continue
        seen.add(r["code"])
        net_rows.append({"code": r["code"], "name": r["name"],
                         "pct": _f(r.get("pct")),
                         "tag": f"{r['lb']}连板" if r["lb"] >= 2 else "涨停"})
    for r in (spot.get("rows") or []):
        if len(net_rows) >= 24:
            break
        if r["code"] in seen:
            continue
        seen.add(r["code"])
        net_rows.append({"code": r["code"], "name": r["name"],
                         "pct": r["pct"], "tag": "强势"})

    # 核心概念：行业板块前 14
    concepts = inds[:14] if inds else []
    if not concepts:
        from collections import Counter
        cnt = Counter(r.get("ind", "") for r in zt)
        concepts = [{"name": k or "其他", "pct": 0.0, "net": 0.0,
                     "leader": "", "leader_pct": 0.0}
                    for k, _n in cnt.most_common(14)]

    frontier = sum(max(0.0, c["net"]) for c in concepts[:5])

    lu_spot = spot.get("limit_up", 0)
    zb_spot = max(zb, lu_spot - len(zt) if zt else 0)
    seal_rate = (lu_spot / (lu_spot + zb) * 100) if (lu_spot + zb) else 0.0

    alerts = []
    for r in (zt or [])[:3]:
        alerts.append(f"🚀 {r['name']} {r['lb']}连板 · 封单 {r['fund']:.2f}亿")
    if zt:
        alerts.append(f"⚠ 炸板 {zb} 只 · 封板率 {seal_rate:.0f}%")
    if concepts:
        c = concepts[0]
        alerts.append(f"🔥 最强方向 {c['name']} {c['pct']:+.2f}%"
                      + (f" · 领涨 {c['leader']}" if c.get("leader") else ""))
    total = max(1, spot.get("total", 1))
    alerts.append(f"📊 上涨占比 {spot.get('up', 0) / total * 100:.0f}% · "
                  f"涨停 {lu_spot} / 跌停 {spot.get('limit_dn', 0)}")

    res.update({"concepts": concepts, "pool": net_rows,
                "frontier": frontier, "seal_rate": seal_rate,
                "zb": zb, "alerts": alerts})
    res["elapsed"] = round(time.time() - t0, 1)
    return res


# ── 烟花画布 ──────────────────────────────────────────────────────────

class FireworkCanvas(tk.Canvas):
    """夜空 + 城市剪影 + 升空礼花 + 多色爆裂 + 粒子拖尾"""

    LEVELS = (0, 1, 2)  # 关 / 中 / 强

    def __init__(self, parent, **kw):
        super().__init__(parent, bg="#04070e", highlightthickness=0, **kw)
        self.nodes = []
        self.particles = []
        self.rings = []
        self.rockets = []
        self.star_ids = []
        self._tick = 0
        self._level = 2
        self._after = None
        self._resize_after = None
        self.bind("<Configure>", self._on_resize)
        self._loop()

    def set_level(self, level):
        self._level = max(0, min(2, level))
        if self._level == 0:
            self.particles.clear()
            self.rockets.clear()
            self.rings.clear()
            self.delete("fx")
            self.delete("ring")

    def set_data(self, concepts):
        self.nodes = []
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        cx, cy = w / 2, h / 2
        n = max(1, len(concepts))
        r = min(w, h) * 0.38
        for i, c in enumerate(concepts):
            ang = -math.pi / 2 + i * 2 * math.pi / n
            self.nodes.append({
                "name": c.get("name", ""),
                "pct": _f(c.get("pct")),
                "x": cx + r * math.cos(ang),
                "y": cy + r * math.sin(ang),
                "color": _color(_f(c.get("pct"))),
            })
        self._draw_background()
        self._draw_static()

    def _on_resize(self, _e=None):
        if self._resize_after:
            try:
                self.after_cancel(self._resize_after)
            except Exception:
                pass
        self._resize_after = self.after(200, self._relayout)

    def _relayout(self):
        if not self.nodes:
            return
        self.set_data([{"name": n["name"], "pct": n["pct"]}
                       for n in self.nodes])

    def _draw_background(self):
        """夜空渐变 + 星星 + 城市剪影（低对比，保证文字可读）"""
        self.delete("bg")
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        top, bot = (5, 8, 18), (13, 24, 44)
        bands = 42
        for i in range(bands):
            t = i / max(1, bands - 1)
            r = int(top[0] + (bot[0] - top[0]) * t)
            g = int(top[1] + (bot[1] - top[1]) * t)
            b = int(top[2] + (bot[2] - top[2]) * t)
            y0 = h * i / bands
            y1 = h * (i + 1) / bands + 1
            self.create_rectangle(0, y0, w, y1,
                                  fill=f"#{r:02x}{g:02x}{b:02x}",
                                  outline="", tags="bg")
        self.star_ids = []
        for _ in range(max(40, int(w * h / 9000))):
            x = random.uniform(0, w)
            y = random.uniform(0, h * 0.72)
            rr = random.choice((1, 1, 1, 2))
            sid = self.create_oval(x, y, x + rr, y + rr,
                                   fill=random.choice(
                                       ("#22364a", "#3b5875", "#6b8fb5")),
                                   outline="", tags="bg")
            self.star_ids.append(sid)
        # 城市剪影
        base = h - 6
        x = 0
        while x < w:
            bw = random.uniform(18, 46)
            bh = random.uniform(14, 52)
            self.create_rectangle(x, base - bh, x + bw, base,
                                  fill="#060b13", outline="", tags="bg")
            for wy in range(int(base - bh + 6), int(base - 4), 9):
                for wx in range(int(x + 4), int(x + bw - 4), 8):
                    if random.random() < 0.5:
                        self.create_rectangle(wx, wy, wx + 2, wy + 3,
                                              fill="#24374d", outline="",
                                              tags="bg")
            x += bw + random.uniform(1, 5)

    def _label(self, x, y, text, fill, anchor, size=12, bold=False):
        """带深色底衬的文字，防止烟花干扰可读性"""
        fnt = ("PingFang SC", size, "bold" if bold else "normal")
        tw = len(text) * (size * 0.95 if not bold else size)
        if anchor == "w":
            x0, x1 = x - 3, x + tw + 3
        else:
            x0, x1 = x - tw - 3, x + 3
        self.create_rectangle(x0, y - size * 0.75, x1, y + size * 0.75,
                              fill="#0a1424", outline="", tags="labels")
        self.create_text(x, y, text=text, fill=fill, anchor=anchor,
                         font=fnt, tags="labels")

    def _draw_static(self):
        self.delete("static")
        self.delete("beam")
        self.delete("labels")
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        cx, cy = w / 2, h / 2
        # 中心撒网核心
        for rr, cl in ((30, "#14324f"), (21, "#1c4a72"), (12, "#2f7fbf")):
            self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                             outline=cl, width=2, tags="beam")
        self.create_text(cx, cy, text="撒网", fill="#bfe3ff",
                         font=("PingFang SC", 11, "bold"), tags="labels")
        for nd in self.nodes:
            nx, ny = nd["x"], nd["y"]
            mx, my = (cx + nx) / 2, (cy + ny) / 2
            dx, dy = nx - cx, ny - cy
            ln = math.hypot(dx, dy) or 1
            mx += -dy / ln * 30
            my += dx / ln * 30
            self.create_line(cx, cy, mx, my, nx, ny, smooth=True,
                             fill=nd["color"], width=1, dash=(4, 3),
                             tags="beam")
            for rr, wd in ((16, 1), (9, 1)):
                self.create_oval(nx - rr, ny - rr, nx + rr, ny + rr,
                                 outline=nd["color"], width=wd,
                                 tags="beam")
            self.create_oval(nx - 5, ny - 5, nx + 5, ny + 5,
                             fill=nd["color"], outline="", tags="beam")
            tx = nx + (20 if nx >= cx else -20)
            anchor = "w" if nx >= cx else "e"
            self._label(tx, ny - 8, nd["name"], _FG, anchor, 12, True)
            self._label(tx, ny + 9, f"{nd['pct']:+.1f}%", nd["color"],
                        anchor, 12)

    def _spawn(self, x, y, colors=None, n=60, power=1.0):
        palette = colors or random.choice((
            ("#ff5252", "#ffd54f", "#ff8a65"),
            ("#4fc3f7", "#b39ddb", "#80cbc4"),
            ("#ffab40", "#ff7043", "#fff59d"),
            ("#f48fb1", "#ce93d8", "#90caf9"),
        ))
        for _ in range(n):
            ang = random.uniform(0, 2 * math.pi)
            sp = random.uniform(0.7, 4.2) * power
            self.particles.append({
                "x": x, "y": y, "px": x, "py": y,
                "vx": math.cos(ang) * sp, "vy": math.sin(ang) * sp,
                "life": random.randint(26, 52),
                "color": random.choice(palette),
                "size": random.choice((1, 1, 2, 2, 3)),
            })

    def _loop(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._tick += 1
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        lv = self._level

        # 星星闪烁
        if self.star_ids and self._tick % 5 == 0:
            for sid in random.sample(self.star_ids,
                                     min(8, len(self.star_ids))):
                try:
                    self.itemconfig(
                        sid, fill=random.choice(
                            ("#22364a", "#3b5875", "#6b8fb5", "#9fc3e0")))
                except Exception:
                    pass

        if lv > 0:
            # 升空礼花
            rate = 34 if lv == 2 else 70
            if self._tick % rate == 0:
                self.rockets.append({
                    "x": random.uniform(w * 0.12, w * 0.88),
                    "y": h - random.uniform(20, 50),
                    "vy": -random.uniform(5.2, 7.8),
                    "target": random.uniform(h * 0.12, h * 0.42),
                    "color": random.choice(
                        ("#ff5252", "#ffd54f", "#4fc3f7",
                         "#b39ddb", "#f48fb1")),
                })
            alive_rk = []
            for rk in self.rockets:
                rk["y"] += rk["vy"]
                rk["vy"] += 0.05
                if rk["y"] <= rk["target"] or rk["vy"] >= -0.6:
                    self._spawn(rk["x"], rk["y"],
                                n=70 if lv == 2 else 36, power=1.15)
                    self.rings.append({"x": rk["x"], "y": rk["y"],
                                       "r": 6, "a": 1.0,
                                       "color": rk["color"]})
                else:
                    alive_rk.append(rk)
                    self.particles.append({
                        "x": rk["x"], "y": rk["y"], "px": rk["x"],
                        "py": rk["y"] + 6, "vx": 0, "vy": 0.6,
                        "life": 7, "color": "#ffb74d", "size": 1,
                    })
            self.rockets = alive_rk

        # 粒子（带拖尾）
        alive = []
        for p in self.particles:
            p["px"], p["py"] = p["x"], p["y"]
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += 0.055
            p["vx"] *= 0.992
            p["vy"] *= 0.992
            p["life"] -= 1
            if p["life"] > 0 and -20 < p["y"] < h + 20:
                alive.append(p)
        self.particles = alive if lv > 0 else []

        self.delete("fx")
        for p in self.particles:
            col = p["color"] if p["life"] > 12 else "#546e7a"
            try:
                self.create_line(p["px"], p["py"], p["x"], p["y"],
                                 fill=col, width=max(1, p["size"] - 1),
                                 capstyle=tk.ROUND, tags="fx")
            except Exception:
                pass
            r = p["size"] if p["life"] > 10 else 1
            self.create_oval(p["x"] - r, p["y"] - r, p["x"] + r, p["y"] + r,
                             fill=col, outline="", tags="fx")

        # 爆裂冲击环
        for rg in self.rings:
            rg["r"] += 3.2
            rg["a"] -= 0.05
        self.rings = [r for r in self.rings if r["a"] > 0]
        self.delete("ring")
        for rg in self.rings:
            self.create_oval(rg["x"] - rg["r"], rg["y"] - rg["r"],
                             rg["x"] + rg["r"], rg["y"] + rg["r"],
                             outline=rg.get("color", "#2f7fbf"), width=1,
                             tags="ring")

        # 节点烟花（强档更密）
        if self.nodes and lv > 0 and self._tick % (44 if lv == 2 else 90) == 0:
            nd = random.choice(self.nodes)
            self._spawn(nd["x"], nd["y"], n=40 if lv == 2 else 22,
                        power=0.9)
            self.rings.append({"x": nd["x"], "y": nd["y"], "r": 8,
                               "a": .9, "color": nd["color"]})

        # 烟花置于文字标签之下，保证可读性
        try:
            self.tag_lower("fx", "beam")
            self.tag_lower("ring", "beam")
        except Exception:
            pass
        try:
            self._after = self.after(45, self._loop)
        except Exception:
            pass

    def stop(self):
        for aid in (self._after, self._resize_after):
            if aid:
                try:
                    self.after_cancel(aid)
                except Exception:
                    pass


# ── 窗口 ──────────────────────────────────────────────────────────────

class FireworkScan:
    def __init__(self, win, root, app=None):
        self.win = win
        self.root = root
        self.app = app
        self._q = queue.Queue()
        self._busy = False
        self._auto = False
        self._auto_job = None
        self._alert_idx = 0
        self.alerts = []
        self.pool_rows = []
        self._build()
        self.refresh()
        try:
            self.win.after(160, self._poll)
            self.win.after(4000, self._rotate_alert)
        except Exception:
            pass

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
            self.win.after(160, self._poll)
        except Exception:
            pass

    def _build(self):
        win = self.win
        win.configure(bg=_BG)
        head = tk.Frame(win, bg="#080d18", height=48)
        head.pack(fill=tk.X)
        head.pack_propagate(False)
        tk.Label(head, text="🎆 选股撒网 · 自动撒网", bg="#080d18",
                 fg=_GOLD, font=("", 18, "bold")).pack(side=tk.LEFT, padx=12)
        self.status = tk.StringVar(value="准备撒网…")
        tk.Label(head, textvariable=self.status, bg="#080d18", fg=_DIM,
                 font=("", 12)).pack(side=tk.LEFT, padx=10)
        tk.Button(head, text="🔄 重新撒网", bg="#1f6feb", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self.refresh).pack(side=tk.RIGHT, padx=8, pady=8)
        self.auto_btn = tk.Button(
            head, text="⏱ 自动:关", bg="#37474f", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._toggle_auto)
        self.auto_btn.pack(side=tk.RIGHT, padx=4, pady=8)
        self.fx_btn = tk.Button(
            head, text="🎇 烟花:强", bg="#6a1b9a", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._toggle_fx)
        self.fx_btn.pack(side=tk.RIGHT, padx=4, pady=8)
        from ui.font_tools import make_font_bar
        make_font_bar(head, win, bg="#080d18", fg=_GOLD,
                      default_text="字调 +3")

        body = tk.PanedWindow(win, orient=tk.HORIZONTAL, sashwidth=5,
                              bg="#1c2733")
        body.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.body = body

        st = ttk.Style()
        st.configure("FW.Treeview", font=("PingFang SC", 12), rowheight=30)
        st.configure("FW.Treeview.Heading",
                     font=("PingFang SC", 12, "bold"))

        def _panel(title, cols, heads, widths, key):
            f = tk.Frame(body, bg=_PANEL)
            tk.Label(f, text=title, bg="#132033", fg=_CYAN,
                     font=("", 13, "bold"), anchor="w").pack(fill=tk.X)
            tv = ttk.Treeview(f, columns=cols, show="headings",
                              style="FW.Treeview")
            for c, h, w in zip(cols, heads, widths):
                tv.heading(c, text=h)
                tv.column(c, width=w, anchor="center")
            tv.tag_configure("hot", foreground="#ff5252")
            tv.tag_configure("up", foreground="#ff8a65")
            vs = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
            tv.configure(yscrollcommand=vs.set)
            tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vs.pack(side=tk.RIGHT, fill=tk.Y)
            tv.bind("<Double-1>", self._dbl)
            self.tv[key] = tv
            return f

        self.tv = {}
        left = _panel("📋 股票池", ("name", "code", "pct", "turn"),
                      ("名称", "代码", "涨幅", "换手"), (78, 56, 60, 50),
                      "pool")
        mid = _panel("🧠 核心概念", ("name", "pct", "net"),
                     ("概念", "涨幅", "净流入"), (86, 58, 66), "concept")

        center = tk.Frame(body, bg="#070b14")
        self.canvas = FireworkCanvas(center)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        right = tk.Frame(body, bg=_PANEL)
        tk.Label(right, text="🎆 烟花撒网", bg="#132033", fg=_CYAN,
                 font=("", 13, "bold"), anchor="w").pack(fill=tk.X)
        cols = ("name", "code", "pct", "tag")
        self.tv["net"] = ttk.Treeview(right, columns=cols, show="headings",
                                      style="FW.Treeview")
        for c, h, w in (("name", "名称", 80), ("code", "代码", 58),
                        ("pct", "涨幅", 60), ("tag", "标签", 62)):
            self.tv["net"].heading(c, text=h)
            self.tv["net"].column(c, width=w, anchor="center")
        self.tv["net"].tag_configure("hot", foreground="#ff5252")
        vs2 = ttk.Scrollbar(right, orient="vertical",
                            command=self.tv["net"].yview)
        self.tv["net"].configure(yscrollcommand=vs2.set)
        self.tv["net"].pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vs2.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv["net"].bind("<Double-1>", self._dbl)
        self.alert_var = tk.StringVar(value="")
        tk.Label(right, textvariable=self.alert_var, bg="#120b06",
                 fg="#ffcc80", font=("PingFang SC", 10), anchor="w",
                 justify=tk.LEFT, wraplength=230).pack(
            fill=tk.X, pady=(2, 4))

        body.add(left, minsize=210, width=238)
        body.add(mid, minsize=175, width=200)
        body.add(center, minsize=420)
        body.add(right, minsize=225, width=250)

        foot = tk.Frame(win, bg="#080d18", height=30)
        foot.pack(fill=tk.X)
        foot.pack_propagate(False)
        self.foot = tk.StringVar(value="📡 监控中…")
        tk.Label(foot, textvariable=self.foot, bg="#080d18", fg=_DIM,
                 font=("", 12)).pack(side=tk.LEFT, padx=10)

    # ── 刷新 ──
    def refresh(self):
        if self._busy:
            return
        self._busy = True
        self.status.set("⏳ 正在撒网（行情/板块/涨停池）…")

        def worker():
            try:
                res = scan_market()
            except Exception as e:
                res = {"err": [str(e)]}
            self._q.put(lambda: self._apply(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, res):
        self._busy = False
        spot = res.get("spot") or {}
        inds = res.get("concepts") or []
        pool = res.get("pool") or []
        zt = (res.get("zt") or {}).get("rows") or []
        self.pool_rows = pool

        self.tv["pool"].delete(*self.tv["pool"].get_children())
        for i, r in enumerate(spot.get("rows") or []):
            self.tv["pool"].insert("", "end", iid=f"p{i}{r['code']}", values=(
                r["name"], r["code"], f"{r['pct']:+.2f}%",
                f"{r['turn']:.1f}%"),
                tags=("hot",) if r["pct"] >= 9.8 else ("up",))

        self.tv["concept"].delete(*self.tv["concept"].get_children())
        for i, c in enumerate(inds):
            self.tv["concept"].insert(
                "", "end", iid=f"c{i}{c['name']}", values=(
                    c["name"], f"{c['pct']:+.2f}%", f"{c['net']:+.2f}"),
                tags=("hot",) if c["pct"] >= 3 else ())

        self.tv["net"].delete(*self.tv["net"].get_children())
        for i, r in enumerate(pool):
            self.tv["net"].insert("", "end", iid=f"n{i}{r['code']}", values=(
                r["name"], r["code"], f"{r['pct']:+.2f}%", r["tag"]),
                tags=("hot",) if r["tag"] not in ("强势",) else ())

        self.canvas.set_data(inds)
        self.alerts = res.get("alerts") or []
        self._alert_idx = 0
        self._rotate_alert()
        self.status.set(f"✅ 撒网完成 · {res.get('elapsed', '—')}s · "
                        f"概念 {len(inds)} / 撒网 {len(pool)}")
        self.foot.set(
            f"📡 监控股票池 {spot.get('total', 0)} 只 · "
            f"💰 风口前哨 {res.get('frontier', 0):.1f}亿 · "
            f"📈 涨 {spot.get('up', 0)} / 跌 {spot.get('down', 0)} · "
            f"🚀 涨停 {spot.get('limit_up', 0)} / 跌停 {spot.get('limit_dn', 0)} · "
            f"🧨 炸板 {res.get('zb', 0)} · 封板率 {res.get('seal_rate', 0):.0f}%")

        # 标签缓存：供妖股/主线打 🎆 标签
        CACHE_POOL["codes"] = {r["code"] for r in pool}

    def _rotate_alert(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        if self.alerts:
            self.alert_var.set(self.alerts[self._alert_idx % len(self.alerts)])
            self._alert_idx += 1
        try:
            self.win.after(4000, self._rotate_alert)
        except Exception:
            pass

    # ── 交互 ──
    def _toggle_auto(self):
        self._auto = not self._auto
        self.auto_btn.config(
            text="⏱ 自动:开" if self._auto else "⏱ 自动:关",
            bg="#2e7d32" if self._auto else "#37474f")
        if self._auto:
            self._auto_tick()
        elif self._auto_job:
            try:
                self.win.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None

    def _toggle_fx(self):
        self._fx_level = (getattr(self, "_fx_level", 2) - 1) % 3
        names = {2: "强", 1: "中", 0: "关"}
        colors = {2: "#6a1b9a", 1: "#37474f", 0: "#212121"}
        self.canvas.set_level(self._fx_level)
        self.fx_btn.config(text=f"🎇 烟花:{names[self._fx_level]}",
                           bg=colors[self._fx_level])

    def _auto_tick(self):
        if not self._auto:
            return
        self.refresh()
        try:
            self._auto_job = self.win.after(60000, self._auto_tick)
        except Exception:
            self._auto_job = None

    def _dbl(self, event):
        tv = event.widget
        sel = tv.selection()
        if not sel:
            return
        vals = tv.item(sel[0], "values")
        name, code = vals[0], vals[1]
        try:
            from ui.tab_finance_calendar import open_kline_dialog
            peers, seen = [], set()
            for r in self.pool_rows:
                if r["code"] not in seen:
                    seen.add(r["code"])
                    peers.append((r["name"], r["code"]))
            open_kline_dialog(tv.winfo_toplevel(), code, name,
                              peers=peers[:12],
                              subtitle="烟花撒网 · 选股撒网/核心概念")
        except Exception as e:
            print(f"[烟花] 打开K线失败: {e}", flush=True)

    def close(self):
        self.canvas.stop()


CACHE_POOL = {"codes": set()}


def show_firework_scan(root, app=None):
    win = tk.Toplevel(root)
    win.title("🎆 烟花撒网 — DEEPSEA")
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1500x950")
    obj = FireworkScan(win, root, app=app)
    win.protocol("WM_DELETE_WINDOW", lambda: (obj.close(), win.destroy()))
    return win