"""⚡ 指数异动 / 🚀 大涨大跌 / 📜 预警历史

见盘综合新增两个 Tab：
  1. ⚡ 指数异动：当日每半小时指数涨跌统计，标注异动时间与原因
  2. 🚀 大涨大跌：当日概念/行业大涨大跌板块统计，写入异动数据表，可查历史
另含：
  - 预警弹窗数据入库（mainline_alert 调用 save_alert_record）
  - 交易日 9:30-15:00 每 15 分钟自动检查并保存符合条件的预警数据
"""

from __future__ import annotations

import datetime
import json
import queue
import sqlite3
import threading
import tkinter as tk
import tkinter.ttk as ttk

BG = "#0f1115"
PANEL = "#161a20"
FG = "#ECEFF1"
DIM = "#90A4AE"
RED = "#EF5350"
GREEN = "#66BB6A"
GOLD = "#FFD54F"
BLUE = "#64B5F6"

_SLOTS = ["10:00", "10:30", "11:00", "11:30",
          "13:30", "14:00", "14:30", "15:00"]

_INDEXES = [
    ("上证指数", "sh000001", 0.60),
    ("深证成指", "sz399001", 0.80),
    ("创业板指", "sz399006", 1.00),
    ("科创50", "sh000688", 1.00),
]

_BLACKLIST = (
    "昨日", "融资融券", "转融券", "深股通", "沪股通", "标普", "MSCI", "富时",
    "同花顺漂亮", "证金持股", "社保", "预盈预增", "预亏预减", "高送转",
    "ST板块", "次新股", "破净股", "举牌", "参股", "股权转让",
)


def _to_float(v, default=0.0):
    try:
        s = str(v).replace(",", "").replace("%", "").strip()
        if s in ("", "--", "nan", "None"):
            return default
        return float(s)
    except Exception:
        return default


def _db():
    from utils.config import DB_PATH
    conn = sqlite3.connect(DB_PATH, timeout=8)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS market_anomaly_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, trade_date TEXT, direction TEXT, name TEXT,
            pct REAL, net REAL, extra TEXT
        )""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alert_popup_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, trade_date TEXT, category TEXT,
            sector_type TEXT, sector_name TEXT,
            pct REAL, net REAL, leader TEXT, leader_pct REAL,
            stocks TEXT, news TEXT, plans TEXT,
            ai_text TEXT, market_ctx TEXT
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ma_hist_date "
                 "ON market_anomaly_history(trade_date, direction)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alert_hist_date "
                 "ON alert_popup_history(trade_date, sector_name)")
    conn.commit()
    return conn


# ═══════════════════════════════════════════════════════════════
# 指数半小时
# ═══════════════════════════════════════════════════════════════
def _slot_of(dt: datetime.datetime) -> str | None:
    hm = dt.hour * 60 + dt.minute
    if 570 < hm <= 600:
        return "10:00"
    if 600 < hm <= 630:
        return "10:30"
    if 630 < hm <= 660:
        return "11:00"
    if 660 < hm <= 690:
        return "11:30"
    if 780 < hm <= 810:
        return "13:30"
    if 810 < hm <= 840:
        return "14:00"
    if 840 < hm <= 870:
        return "14:30"
    if 870 < hm <= 900:
        return "15:00"
    return None


def fetch_index_half_hours(symbol: str, threshold: float) -> dict:
    """拉新浪 5min K线 → 当日 8 个半小时的涨跌幅/成交量/异动标记。"""
    import requests
    url = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"CN_MarketData.getKLineData?symbol={symbol}&scale=5&ma=no&datalen=80")
    r = requests.get(url, timeout=8)
    bars = json.loads(r.text or "[]")
    if not bars:
        raise RuntimeError("5min K线为空")
    by_day: dict[str, list] = {}
    for b in bars:
        try:
            dt = datetime.datetime.strptime(b["day"], "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        by_day.setdefault(dt.strftime("%Y-%m-%d"), []).append((dt, b))
    days = sorted(by_day.keys())
    today = days[-1]
    prev_close = None
    if len(days) >= 2:
        prev_bars = sorted(by_day[days[-2]], key=lambda x: x[0])
        if prev_bars:
            prev_close = _to_float(prev_bars[-1][1].get("close"))

    slot_close, slot_vol, slot_dt = {}, {}, {}
    for dt, b in by_day[today]:
        s = _slot_of(dt)
        if not s:
            continue
        slot_close[s] = _to_float(b.get("close"))
        slot_vol[s] = slot_vol.get(s, 0.0) + _to_float(b.get("volume"))
        slot_dt[s] = dt

    rows, prev = [], prev_close
    vols = []
    for s in _SLOTS:
        if s not in slot_close:
            continue
        close = slot_close[s]
        pct = ((close / prev - 1) * 100) if prev else 0.0
        vol = slot_vol.get(s, 0.0)
        rows.append({"slot": s, "close": close, "pct": pct, "vol": vol,
                     "dt": slot_dt[s], "reasons": []})
        if vol > 0:
            vols.append(vol)
        prev = close

    # 成交量基准：当日已完成半小时的中位数
    med = 0.0
    if vols:
        sv = sorted(vols)
        med = sv[len(sv) // 2]
    for r in rows:
        if abs(r["pct"]) >= threshold:
            r["reasons"].append(
                f"半小时{'急涨' if r['pct'] > 0 else '急跌'} "
                f"{r['pct']:+.2f}%（阈值±{threshold:.2f}%）")
        if med > 0 and r["vol"] >= med * 2.2:
            r["reasons"].append(f"放量 {r['vol'] / med:.1f}×（基准 {med / 1e8:.2f}亿股）")
        r["anom"] = bool(r["reasons"])

    today_bars = sorted(by_day[today], key=lambda x: x[0])
    open_price = _to_float(today_bars[0][1].get("open")) if today_bars else 0.0
    hi = 0.0
    lo = 0.0
    hi_slot = lo_slot = ""
    for dt, b in today_bars:
        h = _to_float(b.get("high"))
        l = _to_float(b.get("low"))
        s = _slot_of(dt) or ""
        if h > hi:
            hi, hi_slot = h, s
        if l > 0 and (lo == 0 or l < lo):
            lo, lo_slot = l, s
    last = rows[-1]["close"] if rows else 0.0
    last_pct = (((last / prev_close) - 1) * 100) if prev_close else 0.0
    open_pct = (((open_price / prev_close) - 1) * 100) if prev_close and open_price else 0.0
    hi_pct = (((hi / prev_close) - 1) * 100) if prev_close and hi else 0.0

    return {"day": today, "rows": rows,
            "anomalies": [r for r in rows if r["anom"]],
            "threshold": threshold,
            "open": open_price, "prev_close": prev_close or 0.0,
            "open_pct": open_pct, "high": hi, "low": lo,
            "high_slot": hi_slot, "low_slot": lo_slot,
            "high_pct": hi_pct, "last": last, "last_pct": last_pct}


# ═══════════════════════════════════════════════════════════════
# 大涨大跌板块
# ═══════════════════════════════════════════════════════════════
def scan_big_moves(threshold: float = 3.0):
    try:
        from ui.mainline_alert import fetch_sector_flows
    except Exception:
        from src.ui.mainline_alert import fetch_sector_flows
    flows = fetch_sector_flows() or []
    gains, drops = [], []
    for f in flows:
        if any(b in f["name"] for b in _BLACKLIST):
            continue
        if f["pct"] >= threshold:
            gains.append(f)
        elif f["pct"] <= -threshold:
            drops.append(f)
    gains.sort(key=lambda x: x["pct"], reverse=True)
    drops.sort(key=lambda x: x["pct"])
    return gains, drops


def save_sector_anomalies(gains, drops, threshold):
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    date = ts[:10]
    try:
        conn = _db()
        for direction, rows in (("涨", gains), ("跌", drops)):
            for f in rows:
                conn.execute(
                    "INSERT INTO market_anomaly_history"
                    "(ts,trade_date,direction,name,pct,net,extra) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (ts, date, direction, f["name"], f["pct"], f.get("net", 0),
                     json.dumps({"type": f.get("type"), "leader": f.get("leader"),
                                 "leader_pct": f.get("leader_pct"),
                                 "count": f.get("count")}, ensure_ascii=False)))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[异动] 板块入库失败: {e}")


def load_sector_history(days: int = 3, limit: int = 300):
    try:
        conn = _db()
        since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
        cur = conn.execute(
            "SELECT ts,direction,name,pct,net,extra FROM market_anomaly_history "
            "WHERE trade_date>=? ORDER BY id DESC LIMIT ?", (since, limit))
        rows = cur.fetchall()
        conn.close()
        return rows
    except Exception as e:
        print(f"[异动] 历史读取失败: {e}")
        return []


# ═══════════════════════════════════════════════════════════════
# 预警弹窗数据入库 / 15 分钟自动检查
# ═══════════════════════════════════════════════════════════════
def save_alert_record(rec: dict):
    """mainline_alert 弹窗完成后调用，保存完整弹窗数据。"""
    try:
        ts = rec.get("ts") or datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = _db()
        conn.execute(
            "INSERT INTO alert_popup_history"
            "(ts,trade_date,category,sector_type,sector_name,pct,net,leader,"
            " leader_pct,stocks,news,plans,ai_text,market_ctx) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ts, ts[:10], rec.get("category", "popup"),
             rec.get("sector_type", ""), rec.get("sector_name", ""),
             rec.get("pct", 0), rec.get("net", 0),
             rec.get("leader", ""), rec.get("leader_pct", 0),
             json.dumps(rec.get("stocks") or [], ensure_ascii=False),
             json.dumps(rec.get("news") or [], ensure_ascii=False),
             json.dumps(rec.get("plans") or [], ensure_ascii=False),
             (rec.get("ai_text") or "")[:4000],
             rec.get("market_ctx") or ""))
        conn.commit()
        conn.close()
        print(f"[预警] ✅ 已保存弹窗数据: {rec.get('sector_name')}", flush=True)
    except Exception as e:
        print(f"[预警] ❌ 保存失败: {e}", flush=True)


def load_alert_history(limit: int = 200):
    try:
        conn = _db()
        cur = conn.execute(
            "SELECT ts,category,sector_name,pct,leader,ai_text,market_ctx "
            "FROM alert_popup_history ORDER BY id DESC LIMIT ?", (limit,))
        rows = cur.fetchall()
        conn.close()
        return rows
    except Exception as e:
        print(f"[预警] 历史读取失败: {e}")
        return []


def _is_trading_time(now=None) -> bool:
    now = now or datetime.datetime.now()
    if now.weekday() >= 5:
        return False
    hm = now.hour * 60 + now.minute
    return (570 <= hm <= 690) or (780 <= hm <= 900)


def _alert_exists_recently(name: str, minutes: int = 14) -> bool:
    try:
        conn = _db()
        cur = conn.execute(
            "SELECT ts FROM alert_popup_history WHERE trade_date=? AND sector_name=? "
            "ORDER BY id DESC LIMIT 1",
            (datetime.date.today().isoformat(), name))
        row = cur.fetchone()
        conn.close()
        if not row:
            return False
        t = datetime.datetime.strptime(row[0][:19], "%Y-%m-%d %H:%M:%S")
        return (datetime.datetime.now() - t).total_seconds() < minutes * 60
    except Exception:
        return False


def check_and_save_15m(app=None):
    """交易日每 15 分钟检查一次：板块涨幅>3% 且近14分钟未存 → 入库。"""
    try:
        try:
            from ui.mainline_alert import fetch_sector_flows, fetch_individual_spot
        except Exception:
            from src.ui.mainline_alert import fetch_sector_flows, fetch_individual_spot
        flows = fetch_sector_flows() or []
        cands = [f for f in flows
                 if f["pct"] >= 3.0 and not any(b in f["name"] for b in _BLACKLIST)]
        cands.sort(key=lambda x: x["pct"], reverse=True)
        picked = [f for f in cands[:3] if not _alert_exists_recently(f["name"])]
        if not picked:
            return
        spot = fetch_individual_spot()
        spot_rows = []
        if spot is not None and len(spot) > 0:
            for _, r in spot.iterrows():
                spot_rows.append({
                    "code": str(r.get("股票代码", "")).zfill(6)[-6:],
                    "name": str(r.get("股票简称", "")),
                    "pct": _to_float(r.get("涨跌幅")),
                })
            spot_rows.sort(key=lambda x: x["pct"], reverse=True)
        for f in picked:
            leaders = [s for s in spot_rows if s["name"] == f.get("leader")]
            peers = leaders + [s for s in spot_rows[:8] if s not in leaders]
            save_alert_record({
                "category": "15min", "sector_type": f["type"],
                "sector_name": f["name"], "pct": f["pct"],
                "net": f.get("net", 0), "leader": f.get("leader", ""),
                "leader_pct": f.get("leader_pct", 0),
                "stocks": peers[:5],
                "news": [], "plans": [],
                "ai_text": "（15分钟自动检查：板块涨幅>3%，无弹窗，仅入库）",
                "market_ctx": "",
            })
    except Exception as e:
        print(f"[预警] 15分钟检查失败: {e}", flush=True)


def start_alert_15m_scheduler(app, parent):
    """随见盘综合弹窗启动；窗口销毁自动停止。"""
    try:
        if getattr(app, "_alert15_state", None):
            return
    except Exception:
        pass
    state = {"timer": None}
    try:
        app._alert15_state = state
    except Exception:
        pass

    def tick():
        try:
            if not parent.winfo_exists():
                try:
                    app._alert15_state = None
                except Exception:
                    pass
                return
            if _is_trading_time():
                threading.Thread(target=check_and_save_15m,
                                 args=(app,), daemon=True).start()
        except Exception as e:
            print(f"[预警] 15分钟调度异常: {e}", flush=True)
        try:
            state["timer"] = parent.after(15 * 60 * 1000, tick)
        except Exception:
            pass

    # 首轮延后 20s，避免与 Tab3 主线扫描 / 大涨大跌自动扫描同时打满数据源
    try:
        parent.after(20000, tick)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
# UI 公共
# ═══════════════════════════════════════════════════════════════
def _run_async(root, fn, on_done):
    q: queue.Queue = queue.Queue()

    def work():
        try:
            q.put((True, fn()))
        except Exception as e:
            q.put((False, e))

    threading.Thread(target=work, daemon=True).start()

    def poll():
        try:
            ok, val = q.get_nowait()
        except queue.Empty:
            try:
                root.after(150, poll)
            except Exception:
                pass
            return
        try:
            on_done(ok, val)
        except Exception as e:
            print(f"[异动] UI回调异常: {e}", flush=True)

    try:
        root.after(150, poll)
    except Exception:
        pass


def _style_tree(tv, font_size=11):
    name = "Anomaly.Treeview"
    try:
        st = ttk.Style()
        st.configure(name, font=("", font_size, "bold"),
                     rowheight=font_size + 17, background="#101418",
                     fieldbackground="#101418", foreground=FG)
        st.configure("Anomaly.Treeview.Heading", font=("", font_size, "bold"),
                     background="#1f2937", foreground=GOLD)
        st.map(name, background=[("selected", "#37474F")])
        tv.configure(style=name)
    except Exception:
        pass
    tv.tag_configure("up", foreground=RED)
    tv.tag_configure("dn", foreground=GREEN)
    tv.tag_configure("anom", foreground=GOLD)


# ═══════════════════════════════════════════════════════════════
# ⚡ 指数异动
# ═══════════════════════════════════════════════════════════════
def show_index_anomaly_panel(root, app=None, parent_frame=None):
    frame = parent_frame or tk.Frame(root, bg=BG)
    if parent_frame is None:
        frame.pack(fill=tk.BOTH, expand=True)

    tk.Label(frame, text="⚡ 指数异动 — 当日每半小时统计（红涨绿跌，金色=异动）",
             font=("", 14, "bold"), bg=BG, fg=BLUE).pack(anchor="w", padx=10, pady=(8, 2))

    nb = ttk.Notebook(frame)
    nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    for name, symbol, th in _INDEXES:
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text=f" {name} ")

        bar = tk.Frame(tab, bg=BG)
        bar.pack(fill=tk.X, padx=6, pady=4)
        status = tk.StringVar(value="点『刷新』加载当日半小时数据")
        tk.Label(bar, textvariable=status, font=("", 11, "bold"),
                 bg=BG, fg=DIM).pack(side=tk.LEFT, padx=6)

        tv = ttk.Treeview(tab, columns=("t", "price", "pct", "vol", "flag"),
                          show="headings", height=10)
        for col, label, w in (("t", "时间", 90), ("price", "点位", 120),
                              ("pct", "半小时涨跌", 120),
                              ("vol", "成交量(亿股)", 120),
                              ("flag", "异动", 260)):
            tv.heading(col, text=label)
            tv.column(col, width=w, anchor="center")
        _style_tree(tv, 11)
        tv.pack(fill=tk.X, padx=8)

        detail = tk.Text(tab, height=9, wrap="word", bg="#121820", fg=FG,
                         font=("", 12), relief="flat", padx=10, pady=6)
        detail.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        detail.insert("1.0", "⏳ 尚未加载")
        detail.config(state=tk.DISABLED)

        def _refresh(sym=symbol, thv=th, tvv=tv, dtxt=detail, sv=status):
            sv.set(f"⏳ 拉取 {name} 5min K线...")

            def done(ok, val):
                if not ok:
                    sv.set(f"❌ 失败: {val}")
                    return
                tvv.delete(*tvv.get_children())
                for r in val["rows"]:
                    tag = "anom" if r["anom"] else ("up" if r["pct"] >= 0 else "dn")
                    tvv.insert("", "end", values=(
                        r["slot"], f"{r['close']:.2f}", f"{r['pct']:+.2f}%",
                        f"{r['vol'] / 1e8:.2f}", "、".join(r["reasons"]) or "—",
                    ), tags=(tag,))
                dtxt.config(state=tk.NORMAL)
                dtxt.delete("1.0", "end")
                an = val["anomalies"]
                if not an:
                    dtxt.insert("end", "✅ 今日暂无异动（半小时涨跌未超阈值、无放量）")
                else:
                    dtxt.insert("end", f"⚡ 今日共 {len(an)} 个异动时段：\n\n")
                    for r in an:
                        dtxt.insert("end", f"• {r['slot']}  点位 {r['close']:.2f}  ")
                        dtxt.insert("end", f"{r['pct']:+.2f}%\n", )
                        for why in r["reasons"]:
                            dtxt.insert("end", f"    {why}\n")
                dtxt.config(state=tk.DISABLED)
                sv.set(f"✅ {val['day']} · 异动 {len(an)} 个 · 阈值 ±{val['threshold']:.2f}%")

            _run_async(root, lambda: fetch_index_half_hours(sym, thv), done)

        tk.Button(bar, text="🔄 刷新", font=("", 11, "bold"), bg="#1565C0",
                  fg="white", relief=tk.FLAT, padx=12, command=_refresh).pack(
            side=tk.RIGHT, padx=6)
        tab._refresh = _refresh  # type: ignore[attr-defined]

    # 默认加载第一个指数
    try:
        first = nb.tabs()[0]
        frame.nametowidget(first)._refresh()
    except Exception:
        pass
    return frame


# ═══════════════════════════════════════════════════════════════
# 🚀 大涨大跌 + 📜 预警历史
# ═══════════════════════════════════════════════════════════════
def show_big_move_panel(root, app=None, parent_frame=None):
    frame = parent_frame or tk.Frame(root, bg=BG)
    if parent_frame is None:
        frame.pack(fill=tk.BOTH, expand=True)

    tk.Label(frame, text="🚀 大涨大跌板块 — 概念/行业实时统计（阈值 3%）",
             font=("", 14, "bold"), bg=BG, fg=GOLD).pack(anchor="w", padx=10,
                                                          pady=(8, 2))
    nb = ttk.Notebook(frame)
    nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    def _make_table(parent, cols):
        tv = ttk.Treeview(parent, columns=[c[0] for c in cols],
                          show="headings", height=16)
        for key, label, w in cols:
            tv.heading(key, text=label)
            tv.column(key, width=w, anchor="center")
        _style_tree(tv, 11)
        vsb = ttk.Scrollbar(parent, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        return tv

    # Tab1 大涨
    t_up = tk.Frame(nb, bg=BG); nb.add(t_up, text=" 📈 大涨板块 ")
    bar = tk.Frame(t_up, bg=BG); bar.pack(fill=tk.X, padx=6, pady=4)
    status = tk.StringVar(value="点『刷新』扫描全市场板块")
    tk.Label(bar, textvariable=status, font=("", 11, "bold"), bg=BG,
             fg=DIM).pack(side=tk.LEFT, padx=6)
    tv_up = _make_table(t_up, [("type", "类型", 80), ("name", "板块", 160),
                               ("pct", "涨跌幅", 100), ("net", "净额(亿)", 110),
                               ("leader", "领涨股", 140),
                               ("lpct", "领涨股涨幅", 110)])
    # Tab2 大跌
    t_dn = tk.Frame(nb, bg=BG); nb.add(t_dn, text=" 📉 大跌板块 ")
    tv_dn = _make_table(t_dn, [("type", "类型", 80), ("name", "板块", 160),
                               ("pct", "涨跌幅", 100), ("net", "净额(亿)", 110),
                               ("leader", "领跌股", 140),
                               ("lpct", "领跌股涨幅", 110)])
    # Tab3 历史
    t_hist = tk.Frame(nb, bg=BG); nb.add(t_hist, text=" 🗂️ 历史异动 ")
    tv_hist = _make_table(t_hist, [("ts", "扫描时间", 150), ("dir", "方向", 60),
                                   ("name", "板块", 160), ("pct", "涨跌幅", 90),
                                   ("net", "净额(亿)", 100),
                                   ("leader", "领涨股", 120)])
    # Tab4 预警历史
    t_alert = tk.Frame(nb, bg=BG); nb.add(t_alert, text=" 📜 预警历史 ")
    tv_alert = _make_table(t_alert, [("ts", "时间", 150), ("cat", "类型", 80),
                                     ("name", "板块", 150), ("pct", "涨幅", 80),
                                     ("leader", "领涨股", 110),
                                     ("ai", "AI摘要", 320)])

    def _refresh_history():
        tv_hist.delete(*tv_hist.get_children())
        for ts, direction, name, pct, net, extra in load_sector_history(3):
            tv_hist.insert("", "end", values=(
                ts[5:16], direction, name, f"{pct:+.2f}%", f"{net:+.2f}",
                (json.loads(extra or "{}").get("leader") or "")),
                tags=("up" if direction == "涨" else "dn",))
        tv_alert.delete(*tv_alert.get_children())
        for ts, cat, name, pct, leader, ai, _ctx in load_alert_history(200):
            tv_alert.insert("", "end", values=(
                ts[5:16], "弹窗" if cat == "popup" else "15分钟",
                name, f"{pct:+.2f}%", leader,
                (ai or "").replace("\n", " ")[:120]), tags=("up",))

    def _scan():
        status.set("⏳ 扫描概念/行业资金流...")

        def done(ok, val):
            if not ok:
                status.set(f"❌ 扫描失败: {val}")
                return
            gains, drops = val
            save_sector_anomalies(gains, drops, 3.0)
            tv_up.delete(*tv_up.get_children())
            tv_dn.delete(*tv_dn.get_children())
            for f in gains:
                tv_up.insert("", "end", values=(
                    f["type"], f["name"], f"{f['pct']:+.2f}%",
                    f"{f.get('net', 0):+.2f}", f.get("leader", ""),
                    f"{f.get('leader_pct', 0):+.2f}%"), tags=("up",))
            for f in drops:
                tv_dn.insert("", "end", values=(
                    f["type"], f["name"], f"{f['pct']:+.2f}%",
                    f"{f.get('net', 0):+.2f}", f.get("leader", ""),
                    f"{f.get('leader_pct', 0):+.2f}%"), tags=("dn",))
            status.set(f"✅ 大涨 {len(gains)} 个 · 大跌 {len(drops)} 个 · 已入库")
            _refresh_history()

        _run_async(root, lambda: scan_big_moves(3.0), done)

    tk.Button(bar, text="🔄 刷新", font=("", 11, "bold"), bg="#EF6C00",
              fg="white", relief=tk.FLAT, padx=12, command=_scan).pack(
        side=tk.RIGHT, padx=6)
    _refresh_history()
    try:
        root.after(3000, _scan)
    except Exception:
        pass
    return frame