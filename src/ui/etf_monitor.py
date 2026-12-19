"""🛡 国家队 ETF 出手监控看板

参照 gopractice.xyz/etf-monitor.html 的逻辑与本机 Tk 界面重做：
  · 15 只核心宽基 ETF 快照（现价 / 涨跌幅 / 成交额 / 换手率 / 总市值 / 量比）
  · 分钟成交额走势 × 上证 / 创业板指 / 科创50（午休折叠，14:40 后单独着色）
  · 量比横向对比（1x 常态、2x 放量阈值）
  · 出手信号明细：量比 ≥2 且成交额 ≥5 亿 = 疑似；量比 ≥3 且 ≥10 亿 = 强
  · ETF 份额变化（本地按「总市值 ÷ 净值」逐日累计，申赎方向代理，T+1 口径）
  · 4 项 KPI（合计成交额 / 放量只数 / 最大量比 / 尾盘成交占比）+ 近 30 日迷你趋势

数据来源：腾讯财经行情接口（实时快照 / 分时），浏览器/本机直连，非 Level-2，
可能有数秒延迟；只能识别「放量」这一公开痕迹，无法确认买家身份。
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import tkinter as tk
from tkinter import ttk

import matplotlib
matplotlib.use("TkAgg")
from matplotlib import rcParams  # noqa: E402
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

rcParams["font.sans-serif"] = ["PingFang SC", "Arial Unicode MS", "SimHei",
                               "DejaVu Sans"]
rcParams["axes.unicode_minus"] = False

# ── 主题 ──
_BG = "#0d1117"
_PANEL = "#161b22"
_CARD = "#1c2430"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_RED = "#ef5350"
_GREEN = "#26a69a"
_BLUE = "#42a5f5"
_PURPLE = "#ab47bc"
_ORANGE = "#ffa726"
_CYAN = "#4dd0e1"
_LINE = "#232c3a"      # 卡片描边

# ── 配置：15 只核心宽基 ETF（secid 与参考看板一致）──
ETFS = [
    {"secid": "1.510300", "code": "510300", "name": "沪深300ETF华泰柏瑞", "short": "300华泰", "grp": "沪深300"},
    {"secid": "1.510310", "code": "510310", "name": "沪深300ETF易方达", "short": "300易方达", "grp": "沪深300"},
    {"secid": "1.510330", "code": "510330", "name": "沪深300ETF华夏", "short": "300华夏", "grp": "沪深300"},
    {"secid": "0.159919", "code": "159919", "name": "沪深300ETF嘉实", "short": "300嘉实", "grp": "沪深300"},
    {"secid": "1.510050", "code": "510050", "name": "上证50ETF华夏", "short": "上证50", "grp": "上证50"},
    {"secid": "1.510500", "code": "510500", "name": "中证500ETF南方", "short": "中证500", "grp": "中证500"},
    {"secid": "1.512100", "code": "512100", "name": "中证1000ETF南方", "short": "中证1000", "grp": "中证1000"},
    {"secid": "0.159915", "code": "159915", "name": "创业板ETF易方达", "short": "创业板易", "grp": "创业板"},
    {"secid": "0.159952", "code": "159952", "name": "创业板ETF广发", "short": "创业板广", "grp": "创业板"},
    {"secid": "1.588000", "code": "588000", "name": "科创50ETF华夏", "short": "科创50", "grp": "科创50"},
    {"secid": "1.588080", "code": "588080", "name": "科创50ETF易方达", "short": "科创50易", "grp": "科创50"},
    {"secid": "0.159977", "code": "159977", "name": "创业板ETF天弘", "short": "创业板天", "grp": "创业板"},
    {"secid": "1.515800", "code": "515800", "name": "中证800ETF汇添富", "short": "中证800", "grp": "中证800"},
    {"secid": "1.560010", "code": "560010", "name": "中证1000ETF广发", "short": "1000广发", "grp": "中证1000"},
    {"secid": "0.159922", "code": "159922", "name": "中证500ETF嘉实", "short": "500嘉实", "grp": "中证500"},
]
INDEXES = [
    {"secid": "1.000001", "key": "sh", "name": "上证指数", "short": "上证"},
    {"secid": "0.399006", "key": "cyb", "name": "创业板指", "short": "创业板指"},
    {"secid": "1.000688", "key": "kc50", "name": "科创50", "short": "科创50"},
]
GRP_ORDER = ["上证50", "沪深300", "中证500", "中证1000", "中证800", "创业板", "科创50"]
GRP_INK = {
    "上证50": "#a78bfa", "沪深300": "#6aa4ff", "中证500": "#2dd4bf",
    "中证1000": "#5fd38d", "中证800": "#fbbf24", "创业板": "#fb923c",
    "科创50": "#f472b6",
}
GRP_BG = {
    "上证50": "#1d1a2b", "沪深300": "#182333", "中证500": "#152a28",
    "中证1000": "#16291d", "中证800": "#2a2414", "创业板": "#2a1d12",
    "科创50": "#2a1620",
}
IDX_COLOR = {"sh": "#b0bec5", "cyb": "#6aa4ff", "kc50": "#fb923c"}

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120 Safari/537.36")
_HDRS = {"User-Agent": _UA, "Referer": "https://gu.qq.com/"}

_HIST = os.path.join(os.path.expanduser("~"), ".stockyidong_etfmon_hist.json")
_SHARE = os.path.join(os.path.expanduser("~"), ".stockyidong_etfmon_share.json")
_SHARE_META = os.path.join(os.path.expanduser("~"),
                          ".stockyidong_etfmon_share_meta.json")
_LAST = os.path.join(os.path.expanduser("~"), ".stockyidong_etfmon_last.json")

_SCOPE_HELP = """【国家队 ETF 出手监控 · 口径说明】

一、数据来源
· 腾讯财经行情接口：15 只宽基 ETF 实时快照 / 量比 / 分时成交额，
  以及上证指数、创业板指、科创50 分时。
· 本机直连，非券商 Level-2 数据，可能有数秒延迟；每 30 秒刷新
  （休市时 5 分钟），盘中未到的时间点留白。

二、放大倍数（量比）口径
采用接口的「量比」字段：当前每分钟平均成交量 ÷ 过去 5 日同期每分钟
平均成交量。用「同期口径」避免全天均量在盘中系统性误判。
分时接口给的是累计成交额，经相邻差分还原为每分钟增量。

三、出手信号
· 疑似：量比 ≥ 2 且成交额 ≥ 5 亿
· 强：量比 ≥ 3 且成交额 ≥ 10 亿
· 多只宽基同时触发 → 升级为强信号（同步放量比单只更有意义）
· 放量时若指数被托住或翻红，是护盘特征；放量而指数下跌，多为承接失败。

四、ETF 份额变化（申赎资金代理）
份额 = 每日清算总份额。沪市 10 只取上交所官方每日份额（首次打开自动补齐
近 60 个交易日，之后每日更新）；深市 5 只接口无历史，按「总市值 ÷ 净值」
本地逐日累计。每日增减 = 当日份额 − 前一交易日份额，正 = 净申购、负 = 净赎回。
只能反映申赎方向，无法区分国家队、其他机构或散户，也不是二级市场买入额。

五、关键局限
本看板只能识别「放量」这一公开痕迹，无法确认买家身份。中央汇金、
诚通、国新等机构不实时披露交易明细。「放量 + 尾盘 + 只买宽基」是市场
公认的推断信号，属概率判断，不等于事实确认；政策底也不等于市场底。

六、价格预处理
价格按接口约定还原到 3 位小数；涨跌幅、量比字段按接口约定放大 100 倍，
展示时已还原。成交额 / 总市值单位：亿元；换手率 = 当日成交量 ÷ 总份额。

七、参考看板（本页照此口径重做）
http://gopractice.xyz/etf-monitor.html
· 顶部 4 个 KPI：15 只合计成交额 / 放量只数（量比≥2）/ 最大量比 /
  尾盘成交占比（14:40 后成交额 ÷ 全天），与参考页完全同口径。
· 分钟成交额走势 × 三大指数（上证 / 创业板指 / 科创50）：蓝色为
  15 只 ETF 合计每分钟成交额，放大倍数 = 量比，指数线看「放量有没有托住指数」。
· 量比对比：每只 ETF 放量柱，1x 为常态基准线，2x 为参考页的放量阈值。
· 出手信号明细：量比≥2 且成交额≥5 亿 = 疑似；≥3 且≥10 亿 = 强；
  多只宽基同步触发视为更强的托底信号。
· ETF 份额变化：按「总市值 ÷ 净值」逐日累计，仅代表申赎方向（T+1 口径），
  参考页同样用它作为申购资金代理，不能当作二级市场买入额。

数据来自公开行情接口，仅供参考，不构成投资建议。
"""


# ══════════════════════════════════════════════════════════════
# 小工具
# ══════════════════════════════════════════════════════════════
def _num(v, d=0.0):
    try:
        f = float(v)
        return d if f != f else f
    except Exception:
        return d


def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path, obj):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        print(f"[国家队] 保存失败 {os.path.basename(path)}: {e}", flush=True)


def _txcode(secid):
    market, code = str(secid).split(".")
    return ("sh" if market == "1" else "sz") + code


def market_state():
    """(是否交易中, 文案) —— 与参考看板一致（9:30-11:30 / 13:00-15:00）。"""
    now = datetime.now()
    if now.weekday() >= 5:
        return False, "休市（周末）"
    hm = now.hour * 60 + now.minute
    if 570 <= hm <= 690 or 780 <= hm <= 900:
        return True, "交易中"
    if hm < 570:
        return False, "盘前"
    if 690 < hm < 780:
        return False, "午间休市"
    return False, "已收盘"


def _tmin(t):
    """'HH:MM' → 当日分钟数（含午休）。"""
    try:
        h, m = str(t).split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def _xratio(t):
    """时间 → 0~240 分钟坐标（午休折叠）。"""
    mins = _tmin(t)
    if mins <= 690:
        return max(0.0, min(120.0, mins - 570))
    return max(120.0, min(240.0, 120 + (mins - 780)))


# ══════════════════════════════════════════════════════════════
# 取数
# ══════════════════════════════════════════════════════════════
def fetch_snapshots():
    """批量快照：一次请求拿 15 只 ETF + 3 个指数（GBK 全局变量）。"""
    import requests
    codes = [_txcode(e["secid"]) for e in ETFS] + \
            [_txcode(i["secid"]) for i in INDEXES]
    r = requests.get("https://qt.gtimg.cn/q=" + ",".join(codes),
                     params={"_r": int(time.time() * 1000)},
                     headers=_HDRS, timeout=9)
    r.raise_for_status()
    text = r.content.decode("gbk", "ignore")
    table = {}
    for seg in text.split(";"):
        seg = seg.strip()
        if "=" not in seg or not seg.startswith("v_"):
            continue
        key, val = seg.split("=", 1)
        table[key[2:]] = val.strip().strip('"').split("~")

    rows, idx = [], {}
    for e in ETFS:
        f = table.get(_txcode(e["secid"]))
        if not f or len(f) < 50:
            continue
        rows.append({
            "code": e["code"], "name": e["name"], "short": e["short"],
            "grp": e["grp"], "price": _num(f[3]), "pre": _num(f[4]),
            "pct": _num(f[32]), "amt": _num(f[37]) * 1e4,
            "vol": _num(f[36]), "turn": _num(f[38]),
            "mcap": _num(f[45]), "ratio": _num(f[49]),
            "ts": str(f[30] or ""),
        })
    for ix in INDEXES:
        f = table.get(_txcode(ix["secid"]))
        if not f or len(f) < 33:
            continue
        idx[ix["key"]] = {"name": f[1] or ix["name"],
                          "last": _num(f[3]), "pre": _num(f[4]),
                          "pct": _num(f[32])}
    if not rows:
        raise RuntimeError("快照无数据（接口可能限流）")
    return rows, idx


def fetch_minute(txcode):
    """腾讯分时：'HHMM 价格 累计量(手) 累计额(元)' → 每分钟增量。"""
    import requests
    r = requests.get(
        "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/minute/query",
        params={"code": txcode, "_r": int(time.time() * 1000)},
        headers=_HDRS, timeout=9)
    r.raise_for_status()
    j = r.json() or {}
    node = ((j.get("data") or {}).get(txcode) or {}).get("data") or {}
    arr = node.get("data") or []
    pts, pv, pa = [], 0.0, 0.0
    for line in arr:
        p = str(line).split()
        if len(p) < 4:
            continue
        t = p[0]
        hm = f"{t[:2]}:{t[2:4]}" if len(t) >= 4 else t
        cv, ca = _num(p[2]), _num(p[3])
        pts.append({"t": hm, "px": _num(p[1]),
                    "vol": max(0.0, cv - pv), "amt": max(0.0, ca - pa)})
        pv, pa = cv, ca
    return pts


def _fetch_all():
    rows, idx = fetch_snapshots()
    minute_codes = [_txcode(e["secid"]) for e in ETFS] + \
                   [_txcode(i["secid"]) for i in INDEXES]
    trends, itrends = {}, {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_minute, c): c for c in minute_codes}
        for fut, code in futs.items():
            try:
                pts = fut.result(timeout=20)
            except Exception:
                continue
            if code in minute_codes[:len(ETFS)]:
                trends[code[2:]] = pts
            else:
                itrends[code] = pts
    return {"rows": rows, "idx": idx, "trends": trends,
            "itrends": itrends, "fetched": time.time()}


# ══════════════════════════════════════════════════════════════
# 指标计算
# ══════════════════════════════════════════════════════════════
def _level(ratio, amt):
    if ratio >= 3 and amt >= 10e8:
        return "s"
    if ratio >= 2 and amt >= 5e8:
        return "w"
    return "n"


def compute_metrics(payload):
    rows = payload.get("rows") or []
    trends = payload.get("trends") or {}
    total = sum(_num(r.get("amt")) for r in rows)
    vol_cnt = sum(1 for r in rows if _num(r.get("ratio")) >= 2)
    strong = [r for r in rows if _level(_num(r.get("ratio")),
                                        _num(r.get("amt"))) == "s"]
    watch = [r for r in rows if _level(_num(r.get("ratio")),
                                       _num(r.get("amt"))) == "w"]
    max_ratio = max([_num(r.get("ratio")) for r in rows] or [0])
    # 合计分钟成交额
    agg = {}
    for pts in trends.values():
        for p in pts:
            agg[p["t"]] = agg.get(p["t"], 0.0) + _num(p.get("amt"))
    day_amt = sum(agg.values()) or total
    tail = sum(v for t, v in agg.items() if _tm(t) >= 14 * 60 + 40)
    tail_pct = (tail / day_amt * 100) if day_amt else 0.0
    # 指数涨跌幅序列
    ipct = {}
    prec = {k: _num(v.get("pre")) for k, v in (payload.get("idx") or {}).items()}
    for code, pts in (payload.get("itrends") or {}).items():
        key = {"sh000001": "sh", "sz399006": "cyb", "sh000688": "kc50"}.get(code)
        if not key or not prec.get(key):
            continue
        ipct[key] = {p["t"]: (p["px"] / prec[key] - 1) * 100
                     for p in pts if _num(p.get("px")) > 0}
    ts = ""
    if rows:
        raw = str(rows[0].get("ts") or "")
        if len(raw) >= 14:
            ts = (f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]} "
                  f"{raw[8:10]}:{raw[10:12]}:{raw[12:14]}")
    last_px = {k: _num(v.get("last")) for k, v in (payload.get("idx") or {}).items()}
    return {"total": total, "vol_cnt": vol_cnt, "max_ratio": max_ratio,
            "tail_pct": tail_pct, "agg": agg, "ipct": ipct, "ts": ts,
            "strong": strong, "watch": watch, "last_px": last_px}


def _tm(t):
    try:
        h, m = str(t).split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def update_history(metrics, rows):
    """按交易日累计 KPI 趋势与 ETF 份额（多日积累后才有迷你趋势/份额图）。"""
    day = ""
    if rows:
        raw = str(rows[0].get("ts") or "")
        if len(raw) >= 8:
            day = f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
    if not day:
        day = datetime.now().strftime("%Y-%m-%d")
    hist = _load_json(_HIST, {})
    hist[day] = {"amt": round(metrics["total"] / 1e8, 1),
                 "vol": metrics["vol_cnt"],
                 "max_ratio": round(metrics["max_ratio"], 2),
                 "tail": round(metrics["tail_pct"], 1)}
    _save_json(_HIST, hist)
    share = _load_json(_SHARE, {})
    cur = {}
    for r in rows:
        px, mc = _num(r.get("price")), _num(r.get("mcap"))
        if px > 0 and mc > 0:
            cur[r["code"]] = round(mc * 1e4 / px, 2)   # 万份
    if cur:
        day_rec = share.get(day) or {}
        for c, v in cur.items():          # 已有官方口径则不覆盖
            day_rec.setdefault(c, v)
        share[day] = day_rec
        _save_json(_SHARE, share)


def backfill_share(days=60):
    """补历史上交所 ETF 份额（沪市官方每日清算口径）；深市接口无历史。

    参考看板：沪市 10 只为上交所官方每日历史，深市 5 只无历史 → 本地累计。
    """
    try:
        import akshare as ak
    except Exception:
        return 0
    try:
        try:
            from quant.live_sources import fetch_kline
        except ImportError:
            from src.quant.live_sources import fetch_kline
        rows = fetch_kline("sh000001", 240, days + 10) or []
        dts = [str(r.get("day"))[:10] for r in rows][-days:]
    except Exception:
        dts = []
    if not dts:
        return 0
    share = _load_json(_SHARE, {})
    codes = [e["code"] for e in ETFS if str(e["code"]).startswith("5")]
    n = 0
    for dt in dts:
        got = share.get(dt) or {}
        if all(c in got for c in codes):
            continue
        try:
            df = ak.fund_etf_scale_sse(dt.replace("-", ""))
        except Exception:
            continue
        if df is None or len(df) == 0:
            continue
        m = {}
        try:
            for _, r in df.iterrows():
                c = str(r.get("基金代码") or "")
                if c in codes:
                    m[c] = round(_num(r.get("基金份额")) / 1e4, 2)
        except Exception:
            m = {}
        if m:
            got.update(m)
            share[dt] = got
            n += 1
        time.sleep(0.05)
    if n:
        _save_json(_SHARE, share)
    _save_json(_SHARE_META, {"last": datetime.now().strftime("%Y-%m-%d"),
                             "days": len(share), "added": n})
    return n


# ══════════════════════════════════════════════════════════════
# 看板 UI
# ══════════════════════════════════════════════════════════════
class _Board:
    """国家队 ETF 出手监控（按 gopractice.xyz/etf-monitor.html 结构与口径重做）"""

    def __init__(self, parent):
        self.parent = parent
        self._alive = True
        self.q = queue.Queue()
        self.payload = None
        self.metrics = None
        self.stale = False
        self.loading = False
        self.remain = 30
        self.sort_key = None
        self.sort_rev = True
        self.share_pick = "ALL"
        self.share_mode = "share"
        self.min_pick = "ALL"
        self.help_open = False
        self.fr = tk.Frame(parent, bg=_BG)
        self._build()
        self._load_cache()
        self._refresh()
        self._backfill_share()
        self.fr.after(200, self._poll)
        self.fr.after(1000, self._tick)

    def _backfill_share(self):
        """首次/每日补齐沪市 ETF 官方份额历史（后台，不阻塞界面）。"""
        meta = _load_json(_SHARE_META, {})
        if meta.get("last") == datetime.now().strftime("%Y-%m-%d"):
            return

        def work():
            try:
                n = backfill_share(60)
                if n:
                    self.q.put(("share", n))
            except Exception as e:  # noqa: BLE001
                print(f"[国家队] 份额历史补齐失败: {e}", flush=True)

        threading.Thread(target=work, daemon=True).start()

    # ══════════════════════════════════════════════════════════
    # 骨架
    # ══════════════════════════════════════════════════════════
    def _build(self):
        outer = tk.Frame(self.fr, bg=_BG)
        outer.pack(fill=tk.BOTH, expand=True)
        self.scv = tk.Canvas(outer, bg=_BG, highlightthickness=0)
        vsb = tk.Scrollbar(outer, orient="vertical", command=self.scv.yview,
                           bg=_CARD, troughcolor=_BG, relief="flat", bd=0,
                           width=10)
        self.scv.configure(yscrollcommand=vsb.set)
        self.scv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.body = tk.Frame(self.scv, bg=_BG)
        self._win = self.scv.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.scv.configure(
            scrollregion=self.scv.bbox("all")))
        self.scv.bind("<Configure>", lambda e: self.scv.itemconfigure(
            self._win, width=e.width))
        for w in (self.scv, self.body):
            w.bind("<MouseWheel>", self._on_wheel)

        self._sec_header()
        self._sec_banner()
        self._sec_kpis()
        self._sec_share()
        self._sec_charts_row()
        self._sec_table_row()
        self._sec_footer()
        self._bind_wheel(self.body)

    def _bind_wheel(self, w):
        for c in w.winfo_children():
            try:
                if not isinstance(c, tk.Text):
                    c.bind("<MouseWheel>", self._on_wheel)
            except Exception:
                pass
            self._bind_wheel(c)

    def _on_wheel(self, e):
        try:
            self.scv.yview_scroll(-1 if e.delta > 0 else 1, "units")
        except Exception:
            pass

    def _card(self, parent, pady=(6, 0), padx=8):
        fr = tk.Frame(parent, bg=_CARD, highlightthickness=1,
                      highlightbackground=_LINE)
        fr.pack(fill=tk.X, padx=padx, pady=pady)
        return fr

    def _chart(self, parent, w_px, h_px):
        """固定像素尺寸的画布（滚动画布内不要用 expand）。"""
        box = tk.Frame(parent, bg=_CARD, height=h_px)
        box.pack(fill=tk.X, padx=8, pady=(2, 8))
        box.pack_propagate(False)
        fig = Figure(figsize=(w_px / 100.0, h_px / 100.0), dpi=100,
                     facecolor=_CARD)
        cv = FigureCanvasTkAgg(fig, master=box)
        cv.get_tk_widget().config(bg=_CARD, highlightthickness=0)
        cv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        return fig, cv

    # ── ① 页头 ──
    def _sec_header(self):
        head = tk.Frame(self.body, bg=_PANEL)
        head.pack(fill=tk.X, padx=8, pady=(8, 0))
        logo = tk.Frame(head, bg="#6d4aff", width=42, height=42)
        logo.pack(side=tk.LEFT, padx=(10, 10), pady=10)
        logo.pack_propagate(False)
        tk.Label(logo, text="ETF", bg="#6d4aff", fg="#ffffff",
                 font=("", 13, "bold")).pack(expand=True)

        tt = tk.Frame(head, bg=_PANEL)
        tt.pack(side=tk.LEFT)
        tk.Label(tt, text="国家队 ETF 出手监控看板", bg=_PANEL, fg=_FG,
                 font=("", 15, "bold")).pack(anchor="w")
        tk.Label(tt, text="15 只核心宽基 ETF · 成交额 / 量比 / 分时放量 · "
                          "数据实时拉取自腾讯财经",
                 bg=_PANEL, fg=_DIM, font=("", 9)).pack(anchor="w")

        # 右侧：状态、时间、倒计时、按钮
        tk.Button(head, text="🔄 立即刷新", command=self._refresh, bg="#2563eb",
                  fg="#ffffff", relief="flat", font=("", 10, "bold"),
                  padx=12, pady=4, cursor="hand2").pack(side=tk.RIGHT,
                                                       padx=(4, 10), pady=8)
        tk.Button(head, text="🏎 国家队方向盘", command=self._open_wheel,
                  bg="#7c3aed", fg="#ffffff", relief="flat",
                  font=("", 10, "bold"), padx=12, pady=4,
                  cursor="hand2").pack(side=tk.RIGHT, padx=4, pady=8)
        self.lb_remain = tk.Label(head, text="30s 后刷新", bg=_PANEL, fg=_DIM,
                                  font=("", 9))
        self.lb_remain.pack(side=tk.RIGHT, padx=6)
        self.lb_ts = tk.Label(head, text="更新 --", bg=_PANEL, fg=_DIM,
                              font=("", 9))
        self.lb_ts.pack(side=tk.RIGHT, padx=6)
        self.lb_state = tk.Label(head, text="● 连接中", bg="#12302a",
                                 fg=_GREEN, font=("", 9, "bold"),
                                 padx=8, pady=2)
        self.lb_state.pack(side=tk.RIGHT, padx=6)
        tip = tk.Label(head, text="❓", bg=_PANEL, fg=_GOLD,
                       font=("", 12, "bold"), cursor="hand2")
        tip.pack(side=tk.RIGHT, padx=(0, 6))
        tip.bind("<Double-Button-1>", lambda e: self._help())
        tip.bind("<Button-1>", lambda e: self._hint_once(tip))
        lnk = tk.Label(head, text="🔗 参考看板", bg=_PANEL, fg="#6aa4ff",
                       font=("", 9, "underline"), cursor="hand2")
        lnk.pack(side=tk.RIGHT, padx=(0, 8))
        lnk.bind("<Button-1>", lambda e: self._open_ref())

    # ── 国家队方向盘（战车驾驶舱 + 警报）──
    def _open_wheel(self):
        try:
            from ui.national_wheel import open_national_wheel
        except ImportError:
            from src.ui.national_wheel import open_national_wheel
        try:
            open_national_wheel(self.parent, self)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            print(f"[国家队] 方向盘打开失败: {e}", flush=True)

    def wheel_data(self):
        """给「国家队方向盘」弹窗取数的快照。"""
        p = self.payload or {}
        return {"rows": p.get("rows") or [],
                "metrics": self.metrics or {},
                "idx": p.get("idx") or {},
                "trends": p.get("trends") or {},
                "itrends": p.get("itrends") or {},
                "ts": (self.metrics or {}).get("ts", "")}

    # ── ② 顶部提示条 ──
    def _sec_banner(self):
        self.banner = tk.Frame(self.body, bg="#33260f", highlightthickness=1,
                               highlightbackground="#5a4218")
        self.banner.pack(fill=tk.X, padx=8, pady=(6, 0))
        row = tk.Frame(self.banner, bg="#33260f")
        row.pack(fill=tk.X, padx=12, pady=10)
        self.bn_icon = tk.Canvas(row, width=38, height=38, bg="#33260f",
                                 highlightthickness=0)
        self.bn_icon.pack(side=tk.LEFT, padx=(0, 10))
        col = tk.Frame(row, bg="#33260f")
        col.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.lb_hero = tk.Label(col, text="⏳ 正在拉取 15 只 ETF 快照与分时…",
                                bg="#33260f", fg=_ORANGE,
                                font=("", 12, "bold"), anchor="w")
        self.lb_hero.pack(fill=tk.X)
        self.lb_hero2 = tk.Label(col, text="", bg="#33260f", fg="#cfd8dc",
                                 font=("", 9), anchor="w", justify="left",
                                 wraplength=1180)
        self.lb_hero2.pack(fill=tk.X, pady=(2, 0))
        self.bn_chip = tk.Label(row, text="观察", bg="#5a4218", fg=_ORANGE,
                                font=("", 9, "bold"), padx=8, pady=1)
        self.bn_chip.pack(side=tk.RIGHT, padx=(8, 0))

    # ── ③ 4 个 KPI ──
    def _sec_kpis(self):
        kpis = tk.Frame(self.body, bg=_BG)
        kpis.pack(fill=tk.X, padx=8, pady=(6, 0))
        self.kpi = {}
        self.kpi_unit = {}
        defs = [("amt", "15 只合计成交额", "亿元 · 截至最近一分钟", "#6aa4ff"),
                ("vol", "放量只数（量比≥2）", "只 · 宽基同步放量是关键", "#ff6b6b"),
                ("max", "最大量比", "倍 · 越大越异常", "#b79cff"),
                ("tail", "尾盘成交占比", "14:40 后成交额 / 全天", "#2dd4bf")]
        for i, (k, label, foot, col) in enumerate(defs):
            card = tk.Frame(kpis, bg=_CARD, highlightthickness=1,
                            highlightbackground=_LINE)
            card.grid(row=0, column=i, sticky="nsew", padx=4)
            kpis.columnconfigure(i, weight=1)
            top = tk.Frame(card, bg=_CARD)
            top.pack(fill=tk.X, padx=12, pady=(8, 0))
            tk.Label(top, text=label, bg=_CARD, fg=_DIM, font=("", 9),
                     anchor="w").pack(side=tk.LEFT)
            ring = tk.Canvas(top, width=16, height=16, bg=_CARD,
                             highlightthickness=0)
            ring.pack(side=tk.RIGHT)
            ring.create_oval(2, 2, 14, 14, outline=col, width=2)
            row = tk.Frame(card, bg=_CARD)
            row.pack(fill=tk.X, padx=12, pady=(2, 0))
            v = tk.Label(row, text="--", bg=_CARD, fg=col,
                         font=("", 25, "bold"), anchor="w")
            v.pack(side=tk.LEFT)
            u = tk.Label(row, text="", bg=_CARD, fg=col, font=("", 11),
                         anchor="sw")
            u.pack(side=tk.LEFT, padx=(3, 0), pady=(0, 6))
            foot_row = tk.Frame(card, bg=_CARD)
            foot_row.pack(fill=tk.X, padx=12, pady=(0, 8))
            sp = tk.Canvas(foot_row, width=92, height=24, bg=_CARD,
                           highlightthickness=0)
            sp.pack(side=tk.RIGHT)
            f = tk.Label(foot_row, text=foot, bg=_CARD, fg=_DIM,
                         font=("", 8), anchor="w", justify="left")
            f.pack(side=tk.LEFT)
            self.kpi[k] = (v, sp, f, col)
            self.kpi_unit[k] = u

    # ── ④ ETF 份额变化 ──
    def _sec_share(self):
        card = self._card(self.body)
        head = tk.Frame(card, bg=_CARD)
        head.pack(fill=tk.X, padx=12, pady=(8, 0))
        tk.Label(head, text="📈 ETF 份额变化", bg=_CARD, fg=_FG,
                 font=("", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(head, text="申赎资金代理", bg="#243447", fg="#8ab4ff",
                 font=("", 8), padx=6, pady=1).pack(side=tk.LEFT, padx=6)
        tk.Label(head, text="本机按「总市值 ÷ 净值」逐日累计 · T+1 口径",
                 bg=_CARD, fg=_DIM, font=("", 8)).pack(side=tk.RIGHT)
        tk.Label(card, bg=_CARD, fg=_DIM, font=("", 8), anchor="w",
                 justify="left", wraplength=1200,
                 text="计算逻辑：份额走势 = 所选 ETF 每日清算总份额（沪市 10 只取上交所"
                      "官方每日历史，深市 5 只接口无历史、按「总市值 ÷ 净值」本地逐日"
                      "累计）；每日增减 = 当日份额 − 前一交易日份额（正 = 净申购，"
                      "负 = 净赎回）。局限：份额变化只能反映申赎方向，无法区分是国家队、"
                      "其他机构还是散户申购，也不是二级市场买入额。"
                 ).pack(fill=tk.X, padx=12, pady=(2, 2))

        self.share_tab = tk.Frame(card, bg=_CARD)
        self.share_tab.pack(fill=tk.X, padx=10)
        self.share_mode_tab = tk.Frame(card, bg=_CARD)
        self.share_mode_tab.pack(fill=tk.X, padx=10, pady=(2, 0))
        self.fig_share, self.cv_share = self._chart(card, 1240, 236)
        self.lb_share_note = tk.Label(card, text="", bg=_CARD, fg=_DIM,
                                      font=("", 8), anchor="w",
                                      justify="left", wraplength=1200)
        self.lb_share_note.pack(fill=tk.X, padx=12, pady=(0, 8))

    def _tabs(self, parent, items, active, on_pick, active_bg="#2b3a52",
              per_row=8):
        for w in parent.winfo_children():
            w.destroy()
        row = None
        for i, (key, label) in enumerate(items):
            if i % per_row == 0:
                row = tk.Frame(parent, bg=parent.cget("bg"))
                row.pack(fill=tk.X, anchor="w")
            on = (key == active)
            b = tk.Button(row, text=label,
                          command=lambda k=key: on_pick(k),
                          bg=(active_bg if on else "#18202c"),
                          fg=(_GOLD if on else _DIM), relief="flat", bd=0,
                          font=("", 8, "bold" if on else "normal"),
                          padx=6, pady=1, cursor="hand2")
            b.pack(side=tk.LEFT, padx=2, pady=1)

    def _share_items(self):
        return [("ALL", "合计")] + [(e["code"], e["short"]) for e in ETFS]

    def _rebuild_share_tabs(self):
        self._tabs(self.share_tab, self._share_items(), self.share_pick,
                   self._pick_share)
        self._tabs(self.share_mode_tab,
                   [("share", "份额走势"), ("chg", "每日增减")],
                   self.share_mode, self._pick_share_mode)

    def _pick_share(self, key):
        self.share_pick = key
        self._rebuild_share_tabs()
        self._draw_share()

    def _pick_share_mode(self, key):
        self.share_mode = key
        self._rebuild_share_tabs()
        self._draw_share()

    # ── ⑤ 分时成交额 + 量比 ──
    def _sec_charts_row(self):
        row = tk.Frame(self.body, bg=_BG)
        row.pack(fill=tk.X, padx=8, pady=(6, 0))
        left = tk.Frame(row, bg=_CARD, highlightthickness=1,
                        highlightbackground=_LINE)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        right = tk.Frame(row, bg=_CARD, highlightthickness=1,
                         highlightbackground=_LINE, width=392)
        right.pack(side=tk.LEFT, fill=tk.Y, padx=(6, 0))
        right.pack_propagate(False)

        head = tk.Frame(left, bg=_CARD)
        head.pack(fill=tk.X, padx=12, pady=(8, 0))
        tk.Label(head, text="📊 分钟成交额走势 × 三大指数", bg=_CARD, fg=_FG,
                 font=("", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(head, text="三轴叠加", bg="#243447", fg="#8ab4ff",
                 font=("", 8), padx=6, pady=1).pack(side=tk.LEFT, padx=6)
        # 指数 chips
        self.idx_chip = {}
        chips = tk.Frame(left, bg=_CARD)
        chips.pack(fill=tk.X, padx=12, pady=(4, 0))
        for key, name in (("sh", "上证"), ("cyb", "创业板指"),
                          ("kc50", "科创50")):
            box = tk.Frame(chips, bg="#18202c")
            box.pack(side=tk.LEFT, padx=(0, 6))
            dot = tk.Canvas(box, width=8, height=8, bg="#18202c",
                            highlightthickness=0)
            dot.pack(side=tk.LEFT, padx=(6, 2))
            dot.create_oval(1, 1, 7, 7, fill=IDX_COLOR[key], outline="")
            tk.Label(box, text=name, bg="#18202c", fg=_DIM,
                     font=("", 8)).pack(side=tk.LEFT)
            lv = tk.Label(box, text="--", bg="#18202c", fg=_FG,
                          font=("", 9, "bold"))
            lv.pack(side=tk.LEFT, padx=4)
            lp = tk.Label(box, text="--", bg="#18202c", fg=_DIM,
                          font=("", 8))
            lp.pack(side=tk.LEFT, padx=(0, 6))
            self.idx_chip[key] = (lv, lp)
        tk.Label(left, bg=_CARD, fg=_DIM, font=("", 8), anchor="w",
                 justify="left", wraplength=860,
                 text="柱状 = 分钟成交额（左轴·亿元）；灰线 = 上证、蓝线 = 创业板指、"
                      "橙线 = 科创50（共用右轴·相对昨收涨跌幅%）。横轴固定 9:30–15:00，"
                      "未到时间留白；西瓜红柱 = 14:40 后成交。放量时若指数被托住或"
                      "翻红，即护盘特征。").pack(fill=tk.X, padx=12, pady=(2, 0))
        self.min_tab = tk.Frame(left, bg=_CARD)
        self.min_tab.pack(fill=tk.X, padx=10, pady=(2, 0))
        self.fig_min, self.cv_min = self._chart(left, 830, 216)

        head2 = tk.Frame(right, bg=_CARD)
        head2.pack(fill=tk.X, padx=12, pady=(8, 0))
        tk.Label(head2, text="📊 量比横向对比", bg=_CARD, fg=_FG,
                 font=("", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(head2, text="放大倍数", bg="#243447", fg="#8ab4ff",
                 font=("", 8), padx=6, pady=1).pack(side=tk.LEFT, padx=6)
        tk.Label(right, bg=_CARD, fg=_DIM, font=("", 8), anchor="w",
                 justify="left", wraplength=352,
                 text="量比 = 当前每分钟均量 ÷ 过去 5 日同期每分钟均量，是「同期口径」"
                      "的放量指标。绿虚线 = 1x 常态基准，橙虚线 = 2x 放量阈值。"
                 ).pack(fill=tk.X, padx=12, pady=(2, 0))
        self.fig_ratio, self.cv_ratio = self._chart(right, 372, 300)

    def _min_items(self):
        return [("ALL", "合计")] + [(e["code"], e["short"]) for e in ETFS]

    def _rebuild_min_tabs(self):
        self._tabs(self.min_tab, self._min_items(), self.min_pick,
                   self._pick_min)

    def _pick_min(self, key):
        self.min_pick = key
        self._rebuild_min_tabs()
        self._draw_minute()

    # ── ⑥ 表格 + 信号 ──
    def _sec_table_row(self):
        row = tk.Frame(self.body, bg=_BG)
        row.pack(fill=tk.X, padx=8, pady=(6, 0))
        left = tk.Frame(row, bg=_CARD, highlightthickness=1,
                        highlightbackground=_LINE)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        right = tk.Frame(row, bg=_CARD, highlightthickness=1,
                         highlightbackground=_LINE, width=392)
        right.pack(side=tk.LEFT, fill=tk.Y, padx=(6, 0))
        right.pack_propagate(False)

        head = tk.Frame(left, bg=_CARD)
        head.pack(fill=tk.X, padx=12, pady=(8, 0))
        tk.Label(head, text="📋 实时数据对比", bg=_CARD, fg=_FG,
                 font=("", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(head, text="15 只宽基 ETF", bg="#243447", fg="#8ab4ff",
                 font=("", 8), padx=6, pady=1).pack(side=tk.LEFT, padx=6)
        tk.Label(head, text="默认按类型分组 · 点表头排序 · 红涨绿跌",
                 bg=_CARD, fg=_DIM, font=("", 8)).pack(side=tk.RIGHT)

        tb = tk.Frame(left, bg=_CARD)
        tb.pack(fill=tk.X, padx=8, pady=(4, 8))
        cols = ("name", "price", "pct", "amt", "turn", "mcap", "ratio", "sig")
        heads = {"name": "ETF 品种", "price": "现价", "pct": "涨跌幅",
                 "amt": "成交额(亿)", "turn": "换手率", "mcap": "总市值(亿)",
                 "ratio": "量比", "sig": "信号"}
        self.heads = heads
        widths = {"name": 168, "price": 74, "pct": 78, "amt": 94,
                  "turn": 74, "mcap": 96, "ratio": 64, "sig": 78}
        st = ttk.Style()
        st.configure("NT.Treeview", background=_CARD, fieldbackground=_CARD,
                     foreground=_FG, rowheight=22, font=("", 9),
                     borderwidth=0)
        st.configure("NT.Treeview.Heading", background=_PANEL,
                     foreground=_GOLD, font=("", 9, "bold"), borderwidth=0)
        st.map("NT.Treeview", background=[("selected", "#24405c")])
        self.tree = ttk.Treeview(tb, columns=cols, show="headings",
                                 style="NT.Treeview", height=10)
        for c in cols:
            self.tree.heading(c, text=heads[c],
                              command=lambda k=c: self._sort_by(k))
            self.tree.column(c, width=widths[c],
                             anchor="w" if c == "name" else "center")
        self.tree.pack(side=tk.LEFT, fill=tk.X, expand=True)

        head2 = tk.Frame(right, bg=_CARD)
        head2.pack(fill=tk.X, padx=12, pady=(8, 0))
        tk.Label(head2, text="⚡ 出手信号明细", bg=_CARD, fg=_FG,
                 font=("", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(head2, text="放量 + 尾盘 + 宽基", bg="#243447", fg="#8ab4ff",
                 font=("", 8), padx=6, pady=1).pack(side=tk.LEFT, padx=6)
        self.sig = tk.Text(right, bg=_CARD, fg=_FG, bd=0, font=("", 9),
                           wrap="word", padx=12, pady=6, height=11,
                           insertwidth=0, cursor="arrow")
        self.sig.pack(fill=tk.BOTH, expand=True, padx=4, pady=(2, 8))
        self.sig.tag_configure("h", foreground=_GOLD, font=("", 9, "bold"))
        self.sig.tag_configure("s", foreground=_RED, font=("", 9, "bold"))
        self.sig.tag_configure("w", foreground=_ORANGE, font=("", 9, "bold"))
        self.sig.tag_configure("dim", foreground=_DIM, font=("", 8))
        self.sig.tag_configure("ok", foreground=_GREEN)
        self.sig.configure(state="disabled")

    # ── ⑦ 页脚：口径说明 + 免责声明 ──
    def _sec_footer(self):
        foot = tk.Frame(self.body, bg=_BG)
        foot.pack(fill=tk.X, padx=8, pady=(8, 12))
        bar = tk.Frame(foot, bg=_BG)
        bar.pack(fill=tk.X)
        tk.Label(bar, bg=_BG, fg=_DIM, font=("", 8), anchor="w",
                 text="数据来源：腾讯财经公开行情接口 · 15 只核心宽基 ETF · "
                      "每 30 秒自动刷新（休市 5 分钟） · 仅供研究，不构成投资建议"
                 ).pack(side=tk.LEFT)
        self.btn_help = tk.Button(bar, text="口径说明与局限（点击展开）",
                                  command=self._toggle_help, bg=_BG,
                                  fg="#6aa4ff", relief="flat", bd=0,
                                  font=("", 8, "underline"), cursor="hand2")
        self.btn_help.pack(side=tk.RIGHT)
        self.help_txt = tk.Text(foot, bg=_CARD, fg="#cfd8dc", bd=0,
                                font=("", 9), wrap="word", padx=12, pady=8,
                                height=12, insertwidth=0, cursor="arrow")
        self.help_txt.insert("1.0", _SCOPE_HELP)
        self.help_txt.configure(state="disabled")
        self.lb_dis = tk.Label(foot, bg=_BG, fg=_DIM, font=("", 8),
                               anchor="w", justify="left", wraplength=1240,
                               text="免责声明：以上内容基于公开数据和量化分析，"
                                    "仅供参考，不构成投资建议。市场有风险，投资需谨慎。")
        self.lb_dis.pack(fill=tk.X, pady=(6, 0))

    def _toggle_help(self):
        self.help_open = not self.help_open
        if self.help_open:
            self.help_txt.pack(fill=tk.X, pady=(6, 0))
            self.btn_help.config(text="口径说明与局限（点击收起）")
        else:
            self.help_txt.pack_forget()
            self.btn_help.config(text="口径说明与局限（点击展开）")

    # ══════════════════════════════════════════════════════════
    # 参考看板网址 / 提示 / 帮助
    # ══════════════════════════════════════════════════════════
    def _open_ref(self):
        try:
            import webbrowser
            webbrowser.open("http://gopractice.xyz/etf-monitor.html")
        except Exception as e:  # noqa: BLE001
            print(f"[国家队] 打开参考网址失败: {e}", flush=True)

    def _hint_once(self, w):
        try:
            top = tk.Toplevel(w)
            top.overrideredirect(True)
            top.geometry(f"+{w.winfo_rootx() + 18}+{w.winfo_rooty() + 20}")
            tk.Label(top, text="双击 ❓ 看口径说明：数据来源 / 量比 / 出手信号 / 局限",
                     bg="#1c2430", fg=_FG, font=("", 10), padx=8, pady=4,
                     highlightthickness=1,
                     highlightbackground="#2b3440").pack()
            top.after(1600, top.destroy)
        except Exception:
            pass

    def _help(self):
        try:
            from ui.caopan_tabs import _show_text_dialog
        except ImportError:
            from src.ui.caopan_tabs import _show_text_dialog
        try:
            _show_text_dialog(self.fr.winfo_toplevel(),
                              "📖 国家队监控 · 口径说明", _SCOPE_HELP,
                              size="860x680", font_size=14, adjustable=True)
        except Exception as e:  # noqa: BLE001
            print(f"[国家队] 打开说明失败: {e}", flush=True)

    # ══════════════════════════════════════════════════════════
    # 数据刷新
    # ══════════════════════════════════════════════════════════
    def _load_cache(self):
        d = _load_json(_LAST, None)
        if not d or not d.get("rows"):
            return
        self.payload = d
        self.metrics = compute_metrics(d)
        self.stale = True
        self._render()

    def _refresh(self):
        if self.loading:
            return
        self.loading = True
        self.lb_remain.config(text="⏳ 拉取中…", fg=_ORANGE)

        def work():
            try:
                payload = _fetch_all()
                payload["fetched_at"] = time.strftime("%H:%M:%S")
                self.q.put(("ok", payload))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        if not self._alive:
            return
        try:
            while True:
                kind, data = self.q.get_nowait()
                self.loading = False
                if kind == "ok":
                    self.payload = data
                    self.metrics = compute_metrics(data)
                    self.stale = False
                    try:
                        update_history(self.metrics, data.get("rows") or [])
                    except Exception as e:  # noqa: BLE001
                        print(f"[国家队] 历史写入失败: {e}", flush=True)
                    try:
                        _save_json(_LAST, dict(data))
                    except Exception:
                        pass
                    self._render()
                elif kind == "share":
                    self._rebuild_share_tabs()
                    self._draw_share()
                else:
                    self._render_error(str(data))
        except queue.Empty:
            pass
        except Exception as e:  # noqa: BLE001
            print(f"[国家队] 渲染异常: {e}", flush=True)
        self.fr.after(300, self._poll)

    def _tick(self):
        if not self._alive:
            return
        try:
            if not self.fr.winfo_exists():
                self._alive = False
                return
            if not self.loading:
                self.remain -= 1
                if self.remain <= 0:
                    self.remain = 30 if market_state()[0] else 300
                    self._refresh()
                self.lb_remain.config(
                    text=(f"{max(0, self.remain)}s 后刷新" if market_state()[0]
                          else f"休市 · {max(0, self.remain)}s 后刷新"),
                    fg=_DIM)
            self.fr.after(1000, self._tick)
        except tk.TclError:
            self._alive = False

    # ══════════════════════════════════════════════════════════
    # 渲染
    # ══════════════════════════════════════════════════════════
    def _render_error(self, msg):
        self.lb_state.config(text="● 接口异常", bg="#3a1114", fg=_RED)
        self.lb_hero.config(text="⚠ 数据拉取失败，展示最近一次缓存", fg=_ORANGE)
        self.lb_hero2.config(text=str(msg)[:180], fg=_DIM)
        if not self.payload:
            self.lb_remain.config(text="可点「🔄 立即刷新」重试", fg=_DIM)

    def _render(self):
        m = self.metrics
        p = self.payload or {}
        if not m:
            return
        ts = m.get("ts") or (p.get("fetched_at") or "--")
        open_now, state_txt = market_state()
        tag = "缓存" if self.stale else "实时"
        self.lb_state.config(
            text=f"● {state_txt}", bg=("#12302a" if open_now else "#20262e"),
            fg=(_GREEN if open_now else _DIM))
        self.lb_ts.config(text=f"更新于 {ts.split(' ')[-1] if ' ' in ts else ts}"
                              f"（{tag}）")

        # KPI
        vals = {"amt": f"{m['total'] / 1e8:.1f}", "vol": f"{m['vol_cnt']:.0f}",
                "max": f"{m['max_ratio']:.2f}", "tail": f"{m['tail_pct']:.1f}"}
        units = {"amt": "亿元", "vol": "只", "max": "倍", "tail": "%"}
        hist = _load_json(_HIST, {})
        days = sorted(hist.keys())[-30:]
        hkeys = {"amt": "amt", "vol": "vol", "max": "max_ratio", "tail": "tail"}
        for k, (v, _sp, _f, _c) in self.kpi.items():
            v.config(text=vals[k])
            self.kpi_unit[k].config(text=units[k])
            series = [_num(hist[d].get(hkeys[k])) for d in days]
            self._spark(_sp, series, _c)

        # 提示条
        strong, watch = m["strong"], m["watch"]
        n_s, n_w = len(strong), len(watch)
        if n_s >= 1 and (n_s + n_w) >= 2:
            bg, bd, col, chip = "#3a1114", "#7f1d1d", _RED, "强"
            ttl = f"⚡ 强势放量 · 多只宽基同步（强 {n_s} / 疑似 {n_w}）"
        elif n_s >= 1:
            bg, bd, col, chip = "#3a1114", "#7f1d1d", _RED, "强"
            ttl = f"⚡ 出现强放量信号（强 {n_s} / 疑似 {n_w}）"
        elif n_w >= 1:
            bg, bd, col, chip = "#33260f", "#5a4218", _ORANGE, "观察"
            ttl = f"👀 出现局部放量迹象（强 {n_s} / 疑似 {n_w}）"
        else:
            bg, bd, col, chip = "#12302a", "#1e4d40", _GREEN, "正常"
            ttl = "未见明显放量（15 只宽基量比均 <2）"
        self.banner.config(bg=bg, highlightbackground=bd)
        for w in (self.lb_hero, self.lb_hero2):
            w.config(bg=bg)
        self.bn_icon.config(bg=bg)
        self.bn_icon.delete("all")
        self.bn_icon.create_oval(2, 2, 36, 36, fill=bd, outline="")
        self.bn_icon.create_text(19, 19, text="⚡" if n_s or n_w else "✓",
                                 fill=col, font=("", 13, "bold"))
        self.lb_hero.config(text=ttl, fg=col)
        self.bn_chip.config(text=chip, bg=bd, fg=col)

        sh_pct = _num((p.get("idx") or {}).get("sh", {}).get("pct"))
        tail_note = ("尾盘成交占比偏高，疑似尾盘加码"
                     if m["tail_pct"] >= 25 else "尾盘暂未明显加码")
        hold = ("放量且指数被托住（上证 %+.2f%%），符合护盘特征" % sh_pct
                if (n_s + n_w) and sh_pct >= -0.2
                else ("放量但指数走弱，承接效果一般" if (n_s + n_w)
                      else "无放量痕迹时，任何“国家队”说法都只是猜测"))
        desc = (f"{n_s + n_w} 只 ETF 触发量比阈值（强 {n_s} / 疑似 {n_w}），"
                f"{tail_note}；{hold}。「放量 + 尾盘 + 只买宽基」属概率推断，"
                "无法确认买家身份。")
        if self.stale:
            desc = "当前显示最近一次缓存数据。 " + desc
        self.lb_hero2.config(text=desc)

        # 指数 chips
        idx = p.get("idx") or {}
        for key, (lv, lp) in self.idx_chip.items():
            d = idx.get(key) or {}
            last, pct = _num(d.get("last")), _num(d.get("pct"))
            lv.config(text=f"{last:,.2f}" if last else "--")
            lp.config(text=f"{pct:+.2f}%",
                      fg=(_RED if pct > 0 else (_GREEN if pct < 0 else _DIM)))

        self._rebuild_share_tabs()
        self._rebuild_min_tabs()
        self._draw_share()
        self._draw_minute()
        self._draw_ratio()
        self._fill_table()
        self._fill_signals()

    def _spark(self, c, series, color):
        c.delete("all")
        w = int(c.winfo_reqwidth()) or 92
        h = int(c.winfo_reqheight()) or 24
        if len(series) < 2:
            c.create_text(w / 2, h / 2, text="近30日趋势 · 数据积累中",
                          fill=_DIM, font=("", 7))
            return
        lo, hi = min(series), max(series)
        rng = (hi - lo) or 1.0
        pts = []
        for i, v in enumerate(series):
            x = 3 + (w - 6) * i / (len(series) - 1)
            y = h - 4 - (h - 10) * ((v - lo) / rng)
            pts += [x, y]
        c.create_line(*pts, fill=color, width=1.6, smooth=True)
        c.create_oval(pts[-2] - 2, pts[-1] - 2, pts[-2] + 2, pts[-1] + 2,
                      fill=color, outline="")

    # ── 图表统一样式 ──
    def _ax(self, fig, title=""):
        ax = fig.add_subplot(111)
        ax.set_facecolor(_CARD)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color("#2a3444")
        ax.tick_params(colors=_DIM, labelsize=7, length=2)
        ax.grid(True, color="#2a3444", alpha=0.55, lw=0.6, ls="--")
        ax.set_axisbelow(True)
        if title:
            ax.set_title(title, color=_FG, fontsize=9, pad=4, loc="left")
        return ax

    # ① 份额变化
    def _draw_share(self):
        fig = self.fig_share
        fig.clear()
        ax = self._ax(fig)
        fig.subplots_adjust(left=0.06, right=0.99, top=0.97, bottom=0.17)
        share = _load_json(_SHARE, {})
        days = sorted(share.keys())[-90:]
        pick = self.share_pick
        sse = [e["code"] for e in ETFS if str(e["code"]).startswith("5")]
        series = []
        if pick == "ALL":
            # 合计只统计沪市 10 只（官方口径齐全），避免与深市本地估算混算
            for d in days:
                row = share.get(d) or {}
                series.append(sum(_num(row.get(c)) for c in sse) / 1e4)
        else:
            days = [d for d in days if pick in (share.get(d) or {})]
            series = [_num((share.get(d) or {}).get(pick)) / 1e4 for d in days]
        if len(series) < 2:
            ax.set_xticks([])
            ax.set_yticks([])
            tip = ("份额数据积累中：每个交易日自动记录一次，满 2 日后显示申赎趋势\n"
                   "（份额 = 总市值 ÷ 净值；正 = 净申购 / 负 = 净赎回）")
            if days:
                tip += f"\n已记录 {days[0]} · {len(days)} 个交易日 · 最新 {series[-1]:.1f} 亿份"
            ax.text(0.5, 0.5, tip, transform=ax.transAxes, ha="center",
                    va="center", color=_DIM, fontsize=9)
            self.lb_share_note.config(
                text="备注：沪市 10 只正在按上交所官方每日份额补齐历史；深市 5 只"
                     "接口无历史，仅本地按日累计。")
            self.cv_share.draw_idle()
            return
        xs = list(range(len(series)))
        if self.share_mode == "share":
            ax.plot(xs, series, color="#8ab4ff", lw=1.6)
            ax.fill_between(xs, series, min(series), color="#8ab4ff", alpha=0.12)
            ax.set_ylabel("总份额(亿份)", color=_DIM, fontsize=8)
            ax.annotate(f"{series[-1]:.1f}", (xs[-1], series[-1]),
                        textcoords="offset points", xytext=(4, 4),
                        color="#8ab4ff", fontsize=8)
        else:
            chg = [series[i] - series[i - 1] for i in range(1, len(series))]
            ax.bar(xs[1:], chg, color=[_RED if v >= 0 else _GREEN for v in chg],
                   width=0.62)
            ax.axhline(0, color=_DIM, lw=0.6)
            ax.set_ylabel("日增减(亿份)", color=_DIM, fontsize=8)
        step = max(1, len(days) // 8)
        ticks = list(range(0, len(days), step))
        ax.set_xticks(ticks)
        ax.set_xticklabels([days[i][5:] for i in ticks], fontsize=7)
        chg_tot = series[-1] - series[0]
        name = ("沪市 10 只合计（官方口径）" if pick == "ALL" else next(
            (e["short"] for e in ETFS if e["code"] == pick), pick))
        src = ("沪市为交易所官方每日份额" if str(pick).startswith("5")
               or pick == "ALL" else "深市 5 只接口无历史，为本地估算")
        self.lb_share_note.config(
            text=f"{name} · {days[0]} ~ {days[-1]}（{len(days)} 个交易日） · "
                 f"最新 {series[-1]:.1f} 亿份 · 区间 {chg_tot:+.1f} 亿份。"
                 f"{src}；仅反映申赎方向，无法区分买家身份。")
        self.cv_share.draw_idle()

    # ② 分钟成交额 × 三大指数
    def _draw_minute(self):
        fig = self.fig_min
        fig.clear()
        ax = self._ax(fig)
        fig.subplots_adjust(left=0.055, right=0.945, top=0.88, bottom=0.14)
        m = self.metrics
        p = self.payload or {}
        trends = p.get("trends") or {}
        if self.min_pick == "ALL":
            agg = m.get("agg") or {}
        else:
            agg = {}
            for pt in (trends.get(self.min_pick) or []):
                agg[pt["t"]] = _num(pt.get("amt"))
        if agg:
            times = sorted(agg.keys(), key=_tmin)
            xs = [_xratio(t) for t in times]
            ys = [agg[t] / 1e8 for t in times]
            cols = ["#ff4d6a" if x >= 220 else "#4f7cff" for x in xs]
            ax.bar(xs, ys, width=0.82, color=cols, alpha=0.9, linewidth=0)
            ax.set_xlim(0, 240)
            ax.set_ylabel("成交额(亿/分钟)", color=_DIM, fontsize=8)
            ax.set_xticks([0, 60, 120, 180, 240])
            ax.set_xticklabels(["09:30", "10:30", "11:30/13:00", "14:00",
                                "15:00"], fontsize=7)
            mx = max(ys) if ys else 1
            ax.set_ylim(0, mx * 1.2 or 1)
        else:
            ax.text(0.5, 0.5, "暂无分时数据", transform=ax.transAxes,
                    ha="center", va="center", color=_DIM, fontsize=9)
        ax2 = ax.twinx()
        ax2.set_facecolor("none")
        for s in ("top", "left"):
            ax2.spines[s].set_visible(False)
        for s in ("right", "bottom"):
            ax2.spines[s].set_color("#2a3444")
        ax2.tick_params(colors=_DIM, labelsize=7, length=2)
        for key, lb in (("sh", "上证"), ("cyb", "创业板指"), ("kc50", "科创50")):
            pts = (m.get("ipct") or {}).get(key) or {}
            if not pts:
                continue
            tt = sorted(pts.keys(), key=_tmin)
            ax2.plot([_xratio(t) for t in tt], [pts[t] for t in tt],
                     color=IDX_COLOR[key], lw=1.2, label=lb)
        ax2.axhline(0, color=_DIM, lw=0.6, ls=":")
        ax2.set_ylabel("涨跌幅(%)", color=_DIM, fontsize=8)
        if ax2.lines:
            h, l = ax2.get_legend_handles_labels()
            ax2.legend(h, l, fontsize=7, loc="lower left",
                       bbox_to_anchor=(0, 1.01), ncol=3, frameon=False,
                       labelcolor=_FG, handlelength=1.6, columnspacing=1.2)
        self.cv_min.draw_idle()

    # ③ 量比横向对比
    def _draw_ratio(self):
        fig = self.fig_ratio
        fig.clear()
        ax = self._ax(fig)
        fig.subplots_adjust(left=0.205, right=0.965, top=0.97, bottom=0.10)
        rows = sorted((self.payload or {}).get("rows") or [],
                      key=lambda r: -_num(r.get("ratio")))
        if not rows:
            ax.text(0.5, 0.5, "暂无数据", transform=ax.transAxes,
                    ha="center", va="center", color=_DIM, fontsize=9)
            self.cv_ratio.draw_idle()
            return
        names = [r.get("short") or r.get("code") for r in rows]
        vals = [_num(r.get("ratio")) for r in rows]
        cols = [_RED if v >= 3 else (_ORANGE if v >= 2 else "#3c4b5c")
                for v in vals]
        ys = list(range(len(vals)))
        ax.barh(ys, vals, color=cols, height=0.62, alpha=0.95, linewidth=0)
        ax.set_yticks(ys)
        ax.set_yticklabels(names, fontsize=7)
        ax.invert_yaxis()
        ax.axvline(1, color=_GREEN, lw=0.9, ls="--", alpha=0.85)
        ax.axvline(2, color=_ORANGE, lw=0.9, ls="--", alpha=0.85)
        top = max(3.2, max(vals) * 1.22)
        ax.set_xlim(0, top)
        ax.text(1, -0.9, "1x", color=_GREEN, fontsize=7, ha="center")
        ax.text(2, -0.9, "2x", color=_ORANGE, fontsize=7, ha="center")
        for y, v in zip(ys, vals):
            ax.text(v + top * 0.015, y, f"{v:.2f}", va="center", fontsize=6.6,
                    color=_FG)
        ax.tick_params(axis="y", length=0)
        self.cv_ratio.draw_idle()

    # ── 表格 ──
    def _fill_table(self):
        rows = list(self.payload.get("rows") or [])
        if self.sort_key:
            keymap = {"name": lambda r: r.get("short") or "",
                      "price": lambda r: _num(r.get("price")),
                      "pct": lambda r: _num(r.get("pct")),
                      "amt": lambda r: _num(r.get("amt")),
                      "turn": lambda r: _num(r.get("turn")),
                      "mcap": lambda r: _num(r.get("mcap")),
                      "ratio": lambda r: _num(r.get("ratio")),
                      "sig": lambda r: {"s": 2, "w": 1}.get(
                          _level(_num(r.get("ratio")), _num(r.get("amt"))), 0)}
            rows.sort(key=keymap.get(self.sort_key, keymap["name"]),
                      reverse=self.sort_rev)
        else:
            rows.sort(key=lambda r: (GRP_ORDER.index(r.get("grp"))
                                     if r.get("grp") in GRP_ORDER else 99,
                                     -_num(r.get("pct"))))
        for it in self.tree.get_children():
            self.tree.delete(it)
        for r in rows:
            ratio, amt = _num(r.get("ratio")), _num(r.get("amt"))
            lv = _level(ratio, amt)
            sig = {"s": "🔴 强", "w": "🟠 疑似"}.get(lv, "正常")
            grp = r.get("grp") or ""
            tag = "g_" + str(GRP_ORDER.index(grp) if grp in GRP_ORDER else 9)
            pct = _num(r.get("pct"))
            self.tree.insert(
                "", "end", iid=r.get("code"),
                values=(f"{r.get('short')}  {r.get('code')}",
                        f"{_num(r.get('price')):.3f}",
                        f"{pct:+.2f}%",
                        f"{amt / 1e8:.1f}",
                        f"{_num(r.get('turn')):.2f}%",
                        f"{_num(r.get('mcap')):.0f}",
                        f"{ratio:.2f}", sig),
                tags=(tag, "lv_" + lv))
        for i, g in enumerate(GRP_ORDER + ["其它"]):
            self.tree.tag_configure(f"g_{i}", background=GRP_BG.get(g, "#1c2430"))
        self.tree.tag_configure("lv_s", foreground="#ffb3b3")
        self.tree.tag_configure("lv_w", foreground="#ffd39b")
        self.tree.tag_configure("lv_n", foreground=_FG)
        for c in ("name", "price", "pct", "amt", "turn", "mcap", "ratio", "sig"):
            mark = ""
            if self.sort_key == c:
                mark = " ↓" if self.sort_rev else " ↑"
            self.tree.heading(c, text=self.heads[c] + mark)

    def _sort_by(self, key):
        if self.sort_key == key:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_key = key
            self.sort_rev = (key != "name")
        self._fill_table()

    # ── 信号面板 ──
    def _fill_signals(self):
        m = self.metrics
        t = self.sig
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", "识别逻辑：单只量比 ≥2 且成交额 ≥5 亿 = 疑似；"
                        "量比 ≥3 且 ≥10 亿 = 强；多只同时触发升级为强信号。\n\n",
                 ("dim",))
        rows = sorted((m["strong"] + m["watch"]),
                      key=lambda r: -_num(r.get("ratio")))
        if not rows:
            t.insert("end", "当前没有 ETF 触发阈值。\n", ("ok",))
            t.insert("end", "宽基不放量时，市场更多是存量博弈；"
                            "别把普通反弹当成国家队进场。\n", ("dim",))
        for r in rows:
            lv = _level(_num(r.get("ratio")), _num(r.get("amt")))
            tag = "s" if lv == "s" else "w"
            head = "🔴 强信号" if tag == "s" else "🟠 疑似放量"
            t.insert("end", f"{head} · {r.get('short')}\n", (tag,))
            t.insert("end", f"   量比 {_num(r.get('ratio')):.2f}倍 · "
                            f"成交 {_num(r.get('amt')) / 1e8:.1f} 亿 · "
                            f"{_num(r.get('pct')):+.2f}%\n", ("dim",))
        if rows:
            t.insert("end", "\n解读\n", ("h",))
            sh = _num((self.payload.get("idx") or {}).get("sh", {}).get("pct"))
            if len(rows) >= 2:
                t.insert("end", "· 多只宽基同步放量，护盘概率高于单只\n",
                         ("dim",))
            if m["tail_pct"] >= 25:
                t.insert("end", "· 尾盘占比偏高，疑似尾盘加码，次日看延续\n",
                         ("dim",))
            if sh >= -0.2:
                t.insert("end", f"· 放量且上证 {sh:+.2f}%，指数被托住\n",
                         ("dim",))
            else:
                t.insert("end", f"· 放量但上证 {sh:+.2f}%，承接失败需谨慎\n",
                         ("dim",))
            t.insert("end", "· 只能确认「放量」，无法确认买家身份\n", ("dim",))
        t.configure(state="disabled")


def build_tab(parent):
    """在操盘计划 Notebook 中构建「🛡 国家队监控」页，返回 Frame。"""
    b = _Board(parent)
    b.fr._board = b
    return b.fr
