"""🏛️ 沪深指数成分 & 宽基 ETF 面板

嵌入「👁️ 见盘综合」弹窗，新增两个 Tab：

  ① 沪深指数
     - 主要沪深指数（国家队核心宽基 + 大盘指数）
     - 本次成分股调整（2026-12-12 生效）：调入 / 调出名单
     - 当前成分股（按纳入日期倒序，双击看K线）
     - 指数调整规则与国家队托底逻辑

  ② 宽基
     - 国家队常买的 14 只头部宽基 ETF（实时价格/涨跌幅/成交额）
     - 近 20/60 日涨跌、近 250 日价格分位、距一年高点回撤
     - 双击 / 「📈K线」打开 K 线
     - 「🧠 AI 解读」结合《7000亿宽基和你一起套了》的托底逻辑给出持仓/买卖建议

数据源（本机网络实测可用）：
  - 中证指数官网：ak.index_stock_cons_csindex
  - 新浪：ak.index_stock_cons / stock_zh_a_spot / stock_zh_index_spot_sina /
          fund_etf_category_sina / fund_etf_hist_sina
  - 同花顺：ak.fund_etf_spot_ths（ETF 行情兜底）
东财接口在本机常 RemoteDisconnected，故不作为主路径。

Tkinter 非线程安全：所有网络请求走后台线程，UI 更新统一经 queue + after 轮询。
"""

from __future__ import annotations

import queue
import threading
import time
import datetime
import traceback

# ═══════════════════════════════════════════════════════════════
# 静态配置
# ═══════════════════════════════════════════════════════════════

# 本次（2026-12-12 生效）沪深指数成分股调整，来源：中证指数公告截图
ADJUST_DATE = "2026-12-12"
ADJUST = {
    "上证50": {
        "in": ["长飞光纤", "宝丰能源", "中国巨石", "拓荆科技", "源杰科技"],
        "out": ["华电新能", "中航沈飞", "山西汾酒", "中国联通", "邮储银行"],
    },
    "沪深300": {
        "in": [
            "惠科股份", "大族激光", "电投产融", "华润新能", "德明利",
            "通富微电", "光迅科技", "中材科技", "电投能源", "宏桥控股",
            "大族数控", "鼎泰高科", "长川科技", "协创数据", "国际复材",
            "长飞光纤", "景旺电子", "桂冠电力", "西部矿业", "宏和科技",
            "晶合集成", "华虹宏力", "松发股份", "华海清科", "中科飞测",
            "盛科通信", "屹唐股份", "源杰科技", "佰维存储", "西安奕材",
        ],
        "out": [
            "智飞生物", "华润三九", "古井贡酒", "光线传媒", "万科A",
            "软通动力", "亿联网络", "芒果超媒", "国投资本", "国货航",
            "用友网络", "恒生电子", "海南机场", "青岛啤酒", "新产业",
            "春秋航空", "中泰证券", "宝信软件", "赛轮轮胎", "爱美客",
            "上海医药", "首创证券", "中国化学", "浙商证券", "同仁堂",
            "大全能源", "中国通号", "万泰生物", "今世缘", "阿特斯",
        ],
    },
}

# 指数列表：分组 → (代码, 名称, 类型)
INDEX_GROUPS = [
    ("🏛️ 国家队核心宽基", [
        ("000300", "沪深300", "宽基"),
        ("000016", "上证50", "宽基"),
        ("000905", "中证500", "宽基"),
        ("000852", "中证1000", "宽基"),
        ("000510", "中证A500", "宽基"),
        ("000688", "科创50", "宽基"),
        ("399006", "创业板指", "宽基"),
    ]),
    ("📈 大盘指数", [
        ("000001", "上证指数", "综合"),
        ("399001", "深证成指", "综合"),
    ]),
]

# 国家队常买的头部宽基 ETF：(代码, 名称, 跟踪指数)
WIDE_ETFS = [
    ("510300", "沪深300ETF华泰柏瑞", "沪深300"),
    ("510310", "沪深300ETF易方达", "沪深300"),
    ("510330", "沪深300ETF华夏", "沪深300"),
    ("159919", "沪深300ETF嘉实", "沪深300"),
    ("515330", "沪深300ETF天弘", "沪深300"),
    ("510050", "上证50ETF华夏", "上证50"),
    ("510500", "中证500ETF南方", "中证500"),
    ("512100", "中证1000ETF南方", "中证1000"),
    ("588000", "科创50ETF华夏", "科创50"),
    ("588080", "科创50ETF易方达", "科创50"),
    ("159915", "创业板ETF易方达", "创业板指"),
    ("159952", "创业板ETF广发", "创业板指"),
    ("510210", "上证指数ETF富国", "上证指数"),
    ("510760", "上证指数ETF国泰", "上证指数"),
]

# 颜色
BG = "#0f1115"
PANEL = "#161a20"
FG = "#E0E0E0"
UP = "#EF5350"
DN = "#66BB6A"
GOLD = "#FFD54F"
BLUE = "#4FC3F7"
PURPLE = "#CE93D8"
DIM = "#90A4AE"

_TREE_STYLE = "WB.Treeview"
_HEAD_STYLE = "WB.Treeview.Heading"


# ═══════════════════════════════════════════════════════════════
# 通用工具
# ═══════════════════════════════════════════════════════════════
def _to_float(v, default=0.0) -> float:
    try:
        s = str(v).replace(",", "").replace("%", "").strip()
        if s in ("", "--", "nan", "None"):
            return default
        return float(s)
    except Exception:
        return default


def _norm_code(v) -> str:
    s = str(v).strip().split(".")[0]
    if s.isdigit():
        return s.zfill(6)[-6:]
    # 带 sh/sz/bj 前缀
    if len(s) > 6 and s[:2] in ("sh", "sz", "bj"):
        return s[-6:]
    return s


def _norm_name(s) -> str:
    return str(s or "").replace("Ａ", "A").replace("Ｂ", "B").strip()


def _fmt_yi(v) -> str:
    try:
        return f"{float(str(v).replace(',', '')) / 1e8:.1f}亿"
    except Exception:
        return str(v or "—")


def _fmt_pct(v) -> str:
    try:
        v = float(v)
    except Exception:
        return "—"
    return f"{v:+.2f}%"


def _etf_sina_code(code: str) -> str:
    code = _norm_code(code)
    if code.startswith(("5", "6")):
        return f"sh{code}"
    return f"sz{code}"


def _index_sina_code(code: str) -> str:
    code = _norm_code(code)
    if code.startswith(("399", "899")):
        return f"sz{code}"
    return f"sh{code}"


def _open_kline(parent, code, name) -> None:
    code = _norm_code(code)
    if not code or code in ("—", "None"):
        return
    try:
        from ui.high_low_swing import _quick_open_daily_kline
    except Exception:
        from src.ui.high_low_swing import _quick_open_daily_kline
    _quick_open_daily_kline(parent, str(code), str(name))


def _install_pump(widget, interval: int = 120) -> queue.Queue:
    """创建线程安全 UI 更新队列，由主线程 after 轮询执行。"""
    q: queue.Queue = queue.Queue()

    def pump():
        if not widget.winfo_exists():
            return
        try:
            while True:
                fn = q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            widget.after(interval, pump)
        except Exception:
            pass

    widget.after(interval, pump)
    return q


def _make_tree(parent, columns, widths, height=12):
    """统一风格 Treeview：大字体 + 加粗 + 高行高。"""
    import tkinter as tk
    from tkinter import ttk
    style = ttk.Style()
    try:
        style.configure(_TREE_STYLE, font=("", 11, "bold"), rowheight=28)
        style.configure(_HEAD_STYLE, font=("", 11, "bold"))
    except Exception:
        pass
    tv = ttk.Treeview(parent, columns=[c for c, _ in columns],
                      show="headings", height=height, style=_TREE_STYLE)
    for (c, t), w in zip(columns, widths):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="center" if c not in ("name", "title") else "w")
    tv.tag_configure("up", foreground=UP)
    tv.tag_configure("dn", foreground=DN)
    tv.tag_configure("new", foreground=GOLD)
    tv.tag_configure("grp", foreground=GOLD)
    tv.tag_configure("low", foreground=DN)
    tv.tag_configure("high", foreground=UP)
    tv.tag_configure("mid", foreground=GOLD)
    return tv


# ═══════════════════════════════════════════════════════════════
# 数据抓取（带短缓存）
# ═══════════════════════════════════════════════════════════════
_LOCK = threading.Lock()
_INDEX_SPOT_CACHE = {"ts": 0.0, "data": None}
_STOCK_SPOT_CACHE = {"ts": 0.0, "data": None}
_ETF_SPOT_CACHE = {"ts": 0.0, "data": None}


def fetch_index_spot(force: bool = False) -> dict:
    """新浪指数实时行情 → {6位代码: {name, price, pct}}"""
    with _LOCK:
        if not force and _INDEX_SPOT_CACHE["data"] and time.time() - _INDEX_SPOT_CACHE["ts"] < 60:
            return _INDEX_SPOT_CACHE["data"]
    out = {}
    try:
        import akshare as ak
        df = ak.stock_zh_index_spot_sina()
        for _, r in df.iterrows():
            c6 = _norm_code(r.get("代码", ""))
            if not c6:
                continue
            out[c6] = {
                "name": str(r.get("名称", "") or "").strip(),
                "price": _to_float(r.get("最新价")),
                "pct": _to_float(r.get("涨跌幅")),
            }
    except Exception as e:
        print(f"[宽基面板] 指数行情失败: {str(e)[:100]}")
    with _LOCK:
        if out:
            _INDEX_SPOT_CACHE.update(ts=time.time(), data=out)
    return out


def _fetch_sina_market_center() -> dict:
    """新浪行情中心全 A 快照 → {6位代码: {name, price, pct, amount, nmc}}。

    比 hq.sinajs.cn 多出 nmc（流通市值，万元），且一次分页拿全市场（约 5 秒）。
    """
    import requests
    url = ("http://vip.stock.finance.sina.com.cn/quotes_service/api/"
           "json_v2.php/Market_Center.getHQNodeData")
    out = {}
    page = 1
    while page <= 80:
        r = requests.get(url, params={
            "page": page, "num": 100, "sort": "symbol", "asc": 1,
            "node": "hs_a", "symbol": "", "_s_r_a": "page",
        }, timeout=10)
        r.raise_for_status()
        txt = r.text.strip()
        if not txt.startswith("["):
            break
        data = r.json()
        if not data:
            break
        for d in data:
            c6 = _norm_code(d.get("code") or d.get("symbol"))
            if not c6:
                continue
            out[c6] = {
                "name": _norm_name(d.get("name")),
                "price": _to_float(d.get("trade")),
                "pct": _to_float(d.get("changepercent")),
                "amount": _to_float(d.get("amount")),
                "nmc": _to_float(d.get("nmc")),  # 流通市值（万元）
            }
        if len(data) < 100:
            break
        page += 1
    return out


def fetch_stock_spot(force: bool = False) -> dict:
    """全 A 实时行情 → {6位代码: {name, price, pct, amount, nmc}}。

    主路径：新浪行情中心（含流通市值，约 5 秒）；
    兜底：akshare stock_zh_a_spot（无流通市值，nmc=0）。
    """
    with _LOCK:
        if not force and _STOCK_SPOT_CACHE["data"] and time.time() - _STOCK_SPOT_CACHE["ts"] < 90:
            return _STOCK_SPOT_CACHE["data"]
    out = {}
    try:
        out = _fetch_sina_market_center()
    except Exception as e:
        print(f"[宽基面板] 新浪行情中心失败: {str(e)[:100]}")
    if not out:
        try:
            import akshare as ak
            df = ak.stock_zh_a_spot()
            for _, r in df.iterrows():
                c6 = _norm_code(r.get("代码", ""))
                if not c6:
                    continue
                out[c6] = {
                    "name": _norm_name(r.get("名称", "")),
                    "price": _to_float(r.get("最新价")),
                    "pct": _to_float(r.get("涨跌幅")),
                    "amount": _to_float(r.get("成交额")),
                    "nmc": 0.0,
                }
        except Exception as e:
            print(f"[宽基面板] 个股行情失败: {str(e)[:100]}")
    with _LOCK:
        if out:
            _STOCK_SPOT_CACHE.update(ts=time.time(), data=out)
    return out


def fetch_constituents(code: str) -> list[dict]:
    """指数成分股。优先新浪（含真实纳入日期），失败回退中证官网。"""
    import akshare as ak
    rows: list[dict] = []
    try:
        df = ak.index_stock_cons(symbol=code)
        for _, r in df.iterrows():
            c = _norm_code(r.get("品种代码", ""))
            n = _norm_name(r.get("品种名称", ""))
            if c and n:
                rows.append({"code": c, "name": n,
                             "date": str(r.get("纳入日期", "") or "")})
        if rows:
            return rows
    except Exception:
        pass
    try:
        df = ak.index_stock_cons_csindex(symbol=code)
        for _, r in df.iterrows():
            c = _norm_code(r.get("成分券代码", ""))
            n = _norm_name(r.get("成分券名称", ""))
            if c and n:
                rows.append({"code": c, "name": n, "date": ""})
    except Exception as e:
        print(f"[宽基面板] 成分股失败 {code}: {str(e)[:100]}")
    return rows


def fetch_etf_spot(force: bool = False) -> dict:
    """宽基 ETF 实时行情 → {代码: {name, price, pct, amount}}。
    主路径：新浪 fund_etf_category_sina；兜底：同花顺净值。"""
    with _LOCK:
        if not force and _ETF_SPOT_CACHE["data"] and time.time() - _ETF_SPOT_CACHE["ts"] < 45:
            return _ETF_SPOT_CACHE["data"]
    out = {}
    try:
        import akshare as ak
        df = ak.fund_etf_category_sina(symbol="ETF基金")
        for _, r in df.iterrows():
            c6 = _norm_code(r.get("代码", ""))
            if not c6:
                continue
            out[c6] = {
                "name": _norm_name(r.get("名称", "")),
                "price": _to_float(r.get("最新价")),
                "pct": _to_float(r.get("涨跌幅")),
                "amount": _to_float(r.get("成交额")),
            }
    except Exception as e:
        print(f"[宽基面板] 新浪ETF行情失败，转同花顺: {str(e)[:80]}")
    if not out:
        try:
            import akshare as ak
            df = ak.fund_etf_spot_ths()
            for _, r in df.iterrows():
                c6 = _norm_code(r.get("基金代码", ""))
                if not c6:
                    continue
                out[c6] = {
                    "name": _norm_name(r.get("基金名称", "")),
                    "price": _to_float(r.get("当前-单位净值")),
                    "pct": _to_float(r.get("增长率")),
                    "amount": 0.0,
                }
        except Exception as e:
            print(f"[宽基面板] 同花顺ETF行情失败: {str(e)[:80]}")
    with _LOCK:
        if out:
            _ETF_SPOT_CACHE.update(ts=time.time(), data=out)
    return out


def fetch_etf_hist(code: str):
    """新浪 ETF 日线（约 3500 行）。失败返回 None。"""
    try:
        import akshare as ak
        return ak.fund_etf_hist_sina(symbol=_etf_sina_code(code))
    except Exception as e:
        print(f"[宽基面板] ETF日线失败 {code}: {str(e)[:80]}")
        return None


def etf_metrics(code: str) -> dict | None:
    """按需计算：近250日价格分位、距一年高点回撤、20/60日涨跌幅。"""
    df = fetch_etf_hist(code)
    if df is None or len(df) < 30 or "close" not in df.columns:
        return None
    try:
        close = [float(x) for x in df["close"].tolist() if x == x]
    except Exception:
        return None
    if len(close) < 30:
        return None
    last = close[-1]
    win = close[-250:]
    hi, lo = max(win), min(win)
    pctile = sum(1 for x in win if x <= last) / len(win) * 100.0
    drawdown = (last / hi - 1) * 100.0 if hi else 0.0
    ret20 = (last / close[-21] - 1) * 100.0 if len(close) > 21 else None
    ret60 = (last / close[-61] - 1) * 100.0 if len(close) > 61 else None
    if pctile < 20:
        label = "低位"
    elif pctile < 40:
        label = "偏低"
    elif pctile < 60:
        label = "中位"
    elif pctile < 80:
        label = "偏高"
    else:
        label = "高位"
    return {"pctile": pctile, "drawdown": drawdown, "ret20": ret20,
            "ret60": ret60, "label": label, "hi": hi, "lo": lo,
            "last": last, "n": len(win)}


def fetch_etf_holdings(code: str):
    """ETF/基金股票持仓（东财基金档案，取最新季度）。

    返回 (rows, 季度标签)，rows=[{code,name,weight,shares,value}]，
    weight=占净值比例(%)，shares=持股数(万股)，value=持仓市值(万元)。
    """
    try:
        import akshare as ak
    except Exception:
        return [], ""
    year = datetime.date.today().year
    df = None
    for y in (year, year - 1, year - 2):
        try:
            d = ak.fund_portfolio_hold_em(symbol=code, date=str(y))
            if d is not None and len(d):
                df = d
                break
        except Exception as e:
            print(f"[宽基面板] 持仓失败 {code}/{y}: {str(e)[:80]}")
    if df is None or len(df) == 0:
        return [], ""
    try:
        quarters = sorted({str(x) for x in df["季度"].tolist() if str(x).strip()})
        q = quarters[-1] if quarters else ""
        sub = df[df["季度"].astype(str) == q]
        rows = []
        for _, r in sub.iterrows():
            c = _norm_code(r.get("股票代码", ""))
            n = _norm_name(r.get("股票名称", ""))
            if not c or not n:
                continue
            rows.append({
                "code": c, "name": n,
                "weight": _to_float(r.get("占净值比例")),
                "shares": _to_float(r.get("持股数")),
                "value": _to_float(r.get("持仓市值")),
            })
        rows.sort(key=lambda x: x["weight"], reverse=True)
        return rows, q.replace("股票投资明细", "").strip()
    except Exception:
        return [], ""


def _load_name_map() -> dict:
    """名称 → 6位代码（复用主线预警的本地库映射）。"""
    try:
        try:
            from ui.mainline_alert import _load_name_map as _lnm
        except Exception:
            from src.ui.mainline_alert import _load_name_map as _lnm
        raw = _lnm() or {}
        return {_norm_name(k): v for k, v in raw.items()}
    except Exception as e:
        print(f"[宽基面板] 名称库不可用: {str(e)[:80]}")
        return {}


# ═══════════════════════════════════════════════════════════════
# ① 沪深指数面板
# ═══════════════════════════════════════════════════════════════
def show_index_constituent_panel(root, app=None, parent_frame=None):
    import tkinter as tk
    from tkinter import ttk
    from tkinter import scrolledtext

    frame = parent_frame or tk.Frame(root, bg=BG)
    frame.configure(bg=BG)
    q = _install_pump(frame)
    post = q.put

    state = {
        "idx_spot": {},
        "stock_spot": {},
        "name2code": {},
        "cons": [],
        "cur_code": "",
        "cur_name": "",
        "adj_key": "沪深300",
        "gen": 0,
        "loading_code": "",
        "spot_loading": False,
    }

    # ── 顶部 ──
    head = tk.Frame(frame, bg="#101820", height=48)
    head.pack(fill=tk.X)
    head.pack_propagate(False)
    tk.Label(head, text="🏛️ 沪深指数成分 · 调入/调出 · 国家队宽基",
             font=("", 15, "bold"), bg="#101820", fg=GOLD).pack(
        side=tk.LEFT, padx=14, pady=8)
    status_var = tk.StringVar(value="⏳ 正在加载...")
    tk.Label(head, textvariable=status_var, font=("", 10),
             bg="#101820", fg=DIM).pack(side=tk.RIGHT, padx=14)

    # ── 主体 ──
    body = tk.Frame(frame, bg=BG)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    pw = ttk.PanedWindow(body, orient=tk.HORIZONTAL)
    pw.pack(fill=tk.BOTH, expand=True)

    # 左侧指数列表
    left = tk.Frame(pw, bg=PANEL, width=300)
    pw.add(left, weight=1)
    tk.Label(left, text="📚 指数列表（点击加载成分股）", font=("", 12, "bold"),
             bg=PANEL, fg=BLUE).pack(anchor="w", padx=8, pady=(8, 2))
    idx_tree = _make_tree(
        left,
        [("code", "代码"), ("pct", "涨跌幅"), ("type", "类型")],
        [80, 80, 65], height=18)
    idx_tree.configure(show="tree headings")
    idx_tree.heading("#0", text="指数 / 板块")
    idx_tree.column("#0", width=170)
    idx_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    for gi, (gname, items) in enumerate(INDEX_GROUPS):
        gid = f"grp{gi}"
        idx_tree.insert("", "end", iid=gid, text=gname,
                        values=("", "", ""), tags=("grp",), open=True)
        for code, name, typ in items:
            idx_tree.insert(gid, "end", iid=f"idx{code}", text=name,
                            values=(code, "—", typ), tags=("up",))
    state["idx_iids"] = [(f"idx{code}", code) for _, items in INDEX_GROUPS
                         for code, _, _ in items]

    # 右侧 Notebook
    right = ttk.Notebook(pw)
    pw.add(right, weight=4)

    # ── Tab A: 本次调整 ──
    tab_adj = tk.Frame(right, bg=BG)
    right.add(tab_adj, text=" 🧾 本次调整（2026-12-12） ")

    adj_bar = tk.Frame(tab_adj, bg=PANEL)
    adj_bar.pack(fill=tk.X, padx=6, pady=(6, 2))
    tk.Label(adj_bar, text="选择指数：", font=("", 11, "bold"),
             bg=PANEL, fg=FG).pack(side=tk.LEFT, padx=6)
    btn_50 = tk.Button(adj_bar, text="上证50", font=("", 11, "bold"),
                       bg="#37474F", fg=FG, relief=tk.FLAT, padx=12, pady=3)
    btn_50.pack(side=tk.LEFT, padx=4)
    btn_300 = tk.Button(adj_bar, text="沪深300", font=("", 11, "bold"),
                        bg="#1565C0", fg="white", relief=tk.FLAT, padx=12, pady=3)
    btn_300.pack(side=tk.LEFT, padx=4)
    adj_note_var = tk.StringVar(value="")
    tk.Label(adj_bar, textvariable=adj_note_var, font=("", 10),
             bg=PANEL, fg=DIM).pack(side=tk.RIGHT, padx=8)

    adj_pw = ttk.PanedWindow(tab_adj, orient=tk.HORIZONTAL)
    adj_pw.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    in_frame = tk.Frame(adj_pw, bg=PANEL)
    adj_pw.add(in_frame, weight=1)
    in_title = tk.StringVar(value="✅ 调入（新纳入）")
    tk.Label(in_frame, textvariable=in_title, font=("", 12, "bold"),
             bg=PANEL, fg=DN).pack(anchor="w", padx=8, pady=(6, 2))
    in_tree = _make_tree(in_frame, [("code", "代码"), ("name", "名称"),
                                    ("price", "最新价"), ("pct", "涨跌幅")],
                         [75, 130, 80, 80], height=16)
    in_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

    out_frame = tk.Frame(adj_pw, bg=PANEL)
    adj_pw.add(out_frame, weight=1)
    out_title = tk.StringVar(value="❌ 调出（剔除）")
    tk.Label(out_frame, textvariable=out_title, font=("", 12, "bold"),
             bg=PANEL, fg=UP).pack(anchor="w", padx=8, pady=(6, 2))
    out_tree = _make_tree(out_frame, [("code", "代码"), ("name", "名称"),
                                      ("price", "最新价"), ("pct", "涨跌幅")],
                          [75, 130, 80, 80], height=16)
    out_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

    # ── Tab B: 当前成分股 ──
    tab_cons = tk.Frame(right, bg=BG)
    right.add(tab_cons, text=" 📊 当前成分股 ")

    cons_bar = tk.Frame(tab_cons, bg=PANEL)
    cons_bar.pack(fill=tk.X, padx=6, pady=(6, 2))
    cons_title = tk.StringVar(value="当前成分股")
    tk.Label(cons_bar, textvariable=cons_title, font=("", 12, "bold"),
             bg=PANEL, fg=GOLD).pack(side=tk.LEFT, padx=8, pady=4)
    tk.Label(cons_bar, text="按纳入日期倒序 · 双击个股看K线 · 🆕=近90日纳入",
             font=("", 9), bg=PANEL, fg=DIM).pack(side=tk.RIGHT, padx=8)

    cons_tree = _make_tree(
        tab_cons,
        [("i", "序号"), ("code", "代码"), ("name", "名称"),
         ("date", "纳入日期"), ("price", "最新价"),
         ("pct", "涨跌幅"), ("amount", "成交额")],
        [55, 75, 120, 95, 75, 75, 90], height=24)
    cons_tree.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

    # ── Tab C: 逻辑说明 ──
    tab_logic = tk.Frame(right, bg=BG)
    right.add(tab_logic, text=" ℹ️ 指数与托底逻辑 ")
    logic_txt = scrolledtext.ScrolledText(
        tab_logic, wrap="word", bg="#101820", fg=FG, font=("", 13),
        relief="flat", padx=12, pady=10)
    logic_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    logic_txt.tag_configure("h", foreground=GOLD, font=("", 14, "bold"))
    logic_txt.tag_configure("hi", foreground=UP, font=("", 11, "bold"))
    logic_txt.tag_configure("lo", foreground=DN, font=("", 11, "bold"))
    logic_txt.insert("end", "一、沪深指数调整规则\n", "h")
    logic_txt.insert("end",
        "· 上证50 / 沪深300 / 中证500 / 中证1000 等由中证指数公司每半年定期调整，"
        "通常在 6 月、12 月第二个星期五的下一交易日生效。\n"
        "· 本次（2026-12-12 生效）：上证50 调入 5 只 / 调出 5 只；"
        "沪深300 调入 30 只 / 调出 30 只。\n"
        "· 调入多为景气上行、市值扩张的行业龙头；调出多为市值缩水或成交活跃度下降的个股。\n\n")
    logic_txt.insert("end", "二、本次调整看点（据公告截图）\n", "h")
    logic_txt.insert("end", "· 上证50 调入：", "")
    logic_txt.insert("end", "长飞光纤、宝丰能源、中国巨石、拓荆科技、源杰科技", "hi")
    logic_txt.insert("end", "（光通信 / 半导体设备 / 新材料 / 能源）\n", "")
    logic_txt.insert("end",
        "· 沪深300 调入集中在：半导体设备（拓荆、长川、中科飞测、华海清科、晶合集成、华虹宏力）、"
        "光模块/光通信（光迅科技、源杰科技、长飞光纤、盛科通信）、存储（佰维存储）、"
        "电力能源（电投产融、电投能源、华润新能、桂冠电力）等。\n")
    logic_txt.insert("end",
        "· 沪深300 调出集中在：医药（智飞生物、华润三九、上海医药、万泰生物、爱美客）、"
        "券商（中泰证券、首创证券、浙商证券）、消费（古井贡酒、青岛啤酒、今世缘）、"
        "计算机（软通动力、用友网络、恒生电子、宝信软件）等。\n\n")
    logic_txt.insert("end", "三、国家队与宽基\n", "h")
    logic_txt.insert("end",
        "· 国家队（汇金 / 证金等）托底首选流动性最好的宽基 ETF：沪深300、上证50，"
        "其次中证500 / 1000、科创50、创业板指。\n"
        "· 宽基 ETF 的份额 / 规模变化，是判断“托底资金是否在场”的高频指标。\n"
        "· 操作含义：宽基放量、份额增长而指数横盘 → 托底吸筹；"
        "份额下降而指数上涨 → 派发。\n")
    logic_txt.config(state=tk.DISABLED)

    # ── 底部 ──
    foot = tk.Frame(frame, bg="#101820", height=30)
    foot.pack(fill=tk.X)
    foot.pack_propagate(False)
    foot_var = tk.StringVar(value="数据源：中证指数官网 / 新浪财经 · 双击个股看K线")
    tk.Label(foot, textvariable=foot_var, font=("", 9),
             bg="#101820", fg=DIM).pack(side=tk.LEFT, padx=12)
    tk.Button(foot, text="🔄 刷新行情", font=("", 9, "bold"),
              bg="#1565C0", fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _refresh_quotes()).pack(side=tk.RIGHT, padx=8, pady=2)

    # ═══════════ 渲染函数 ═══════════
    def _fill_adjust():
        key = state["adj_key"]
        data = ADJUST.get(key, {"in": [], "out": []})
        spot = state["stock_spot"]
        nm2c = state["name2code"]
        spot_by_name = {v.get("name"): c for c, v in spot.items()} if spot else {}
        in_title.set(f"✅ 调入（新纳入 {len(data['in'])} 只）")
        out_title.set(f"❌ 调出（剔除 {len(data['out'])} 只）")
        for tree, names in ((in_tree, data["in"]), (out_tree, data["out"])):
            tree.delete(*tree.get_children())
            for nm in names:
                nm_n = _norm_name(nm)
                code = nm2c.get(nm_n) or spot_by_name.get(nm_n) or ""
                s = spot.get(code, {}) if code else {}
                price = f"{s.get('price', 0):.3f}" if s.get("price") else "—"
                pct = _fmt_pct(s.get("pct")) if s else "—"
                tag = "up" if (s.get("pct") or 0) >= 0 else "dn"
                tree.insert("", "end", values=(code or "—", nm, price, pct), tags=(tag,))
        adj_note_var.set(f"生效日 {ADJUST_DATE} · 来源：中证指数公告截图 · 当前成分股为调整前数据")

    def _fill_cons(rows, gen):
        if gen != state["gen"]:
            return
        state["cons"] = rows
        spot = state["stock_spot"]
        cutoff = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
        cons_tree.delete(*cons_tree.get_children())
        for i, r in enumerate(rows, 1):
            s = spot.get(r["code"], {}) if spot else {}
            price = f"{s.get('price', 0):.2f}" if s.get("price") else "—"
            pct = _fmt_pct(s.get("pct")) if s else "—"
            amt = _fmt_yi(s.get("amount")) if s.get("amount") else "—"
            d = r.get("date") or ""
            d_txt = f"🆕 {d}" if (d and d >= cutoff) else (d or "—")
            tags = []
            if (s.get("pct") or 0) > 0:
                tags.append("up")
            elif (s.get("pct") or 0) < 0:
                tags.append("dn")
            cons_tree.insert("", "end", values=(
                i, r["code"], r["name"], d_txt, price, pct, amt),
                tags=tuple(tags))
        cons_title.set(f"{state['cur_name']}({state['cur_code']}) 成分股 "
                       f"{len(rows)} 只")

    def _apply_spot_to_cons(gen):
        if gen != state["gen"]:
            return
        _fill_cons(state["cons"], gen)

    def _load_constituents(code, name):
        if state.get("loading_code") == code:
            return
        state["loading_code"] = code
        state["gen"] += 1
        gen = state["gen"]
        state["cur_code"], state["cur_name"] = code, name
        cons_title.set(f"{name}({code}) 成分股 · ⏳ 加载中...")
        status_var.set(f"⏳ 正在拉取 {name} 成分股...")

        def worker():
            try:
                rows = fetch_constituents(code)
                rows.sort(key=lambda r: (r.get("date") or "", r.get("code") or ""),
                          reverse=True)
                post(lambda: _fill_cons(rows, gen))
                post(lambda: status_var.set(
                    f"✅ {name} 成分股 {len(rows)} 只 · 正在补实时行情..."))
                if not state["stock_spot"] and not state["spot_loading"]:
                    state["spot_loading"] = True
                    spot = fetch_stock_spot()
                    post(lambda: state["stock_spot"].update(spot))
                    post(lambda: _apply_spot_to_cons(gen))
                    post(lambda: _fill_adjust())
                    state["spot_loading"] = False
                post(lambda: status_var.set(
                    f"✅ {name} 成分股 {len(rows)} 只 · 已更新实时行情"))
            except Exception as e:
                traceback.print_exc()
                post(lambda: status_var.set(f"❌ 成分股加载失败: {e}"))
            finally:
                state["loading_code"] = ""

        threading.Thread(target=worker, daemon=True).start()

    def _on_idx_select(_evt=None):
        sel = idx_tree.selection()
        if not sel:
            return
        iid = sel[0]
        if iid.startswith("grp"):
            return
        vals = idx_tree.item(iid, "values")
        code = str(vals[0]) if vals else ""
        name = idx_tree.item(iid, "text")
        if code:
            _load_constituents(code, name)

    idx_tree.bind("<<TreeviewSelect>>", _on_idx_select)

    def _on_cons_dbl(_evt=None):
        sel = cons_tree.selection()
        if not sel:
            return
        v = cons_tree.item(sel[0], "values")
        if len(v) >= 3:
            _open_kline(frame, v[1], v[2])

    cons_tree.bind("<Double-Button-1>", _on_cons_dbl)

    def _adj_dbl(tree):
        def _h(_evt=None):
            sel = tree.selection()
            if not sel:
                return
            v = tree.item(sel[0], "values")
            if len(v) >= 2 and v[0] not in ("", "—"):
                _open_kline(frame, v[0], v[1])
        return _h

    in_tree.bind("<Double-Button-1>", _adj_dbl(in_tree))
    out_tree.bind("<Double-Button-1>", _adj_dbl(out_tree))

    def _switch_adj(key):
        state["adj_key"] = key
        btn_50.configure(bg="#1565C0" if key == "上证50" else "#37474F",
                         fg="white" if key == "上证50" else FG)
        btn_300.configure(bg="#1565C0" if key == "沪深300" else "#37474F",
                          fg="white" if key == "沪深300" else FG)
        _fill_adjust()

    btn_50.configure(command=lambda: _switch_adj("上证50"))
    btn_300.configure(command=lambda: _switch_adj("沪深300"))

    def _apply_index_spot(spot):
        state["idx_spot"] = spot
        for iid, code in state["idx_iids"]:
            s = spot.get(code)
            if not s:
                continue
            pct = _to_float(s.get("pct"))
            tag = "up" if pct >= 0 else "dn"
            idx_tree.set(iid, "pct", _fmt_pct(pct))
            idx_tree.item(iid, tags=(tag,))

    def _refresh_quotes():
        status_var.set("⏳ 刷新指数与个股实时行情...")

        def worker():
            try:
                ispot = fetch_index_spot(force=True)
                post(lambda: _apply_index_spot(ispot))
                sspot = fetch_stock_spot(force=True)
                post(lambda: state["stock_spot"].update(sspot))
                post(lambda: _fill_adjust())
                post(lambda: _apply_spot_to_cons(state["gen"]))
                post(lambda: status_var.set("✅ 实时行情已刷新"))
            except Exception as e:
                traceback.print_exc()
                post(lambda: status_var.set(f"❌ 刷新失败: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    # ═══════════ 初始加载 ═══════════
    def _boot():
        status_var.set("⏳ 加载指数行情与名称库...")
        state["name2code"] = _load_name_map()
        post(lambda: _fill_adjust())

        def worker():
            try:
                ispot = fetch_index_spot()
                post(lambda: _apply_index_spot(ispot))
                post(lambda: status_var.set("✅ 指数行情就绪 · 点击左侧指数查看成分股"))
            except Exception as e:
                traceback.print_exc()
                post(lambda: status_var.set(f"❌ 指数行情失败: {e}"))

        threading.Thread(target=worker, daemon=True).start()
        # 默认加载沪深300
        _load_constituents("000300", "沪深300")
        idx_tree.selection_set("idx000300")

    frame.after(100, _boot)
    return frame


# ═══════════════════════════════════════════════════════════════
# ② 宽基 ETF 面板
# ═══════════════════════════════════════════════════════════════
def show_wide_base_panel(root, app=None, parent_frame=None):
    import tkinter as tk
    from tkinter import ttk
    from tkinter import scrolledtext

    frame = parent_frame or tk.Frame(root, bg=BG)
    frame.configure(bg=BG)
    q = _install_pump(frame)
    post = q.put

    state = {"rows": [], "ai_running": False, "font": 11}

    # ── 顶部 ──
    head = tk.Frame(frame, bg="#101820", height=48)
    head.pack(fill=tk.X)
    head.pack_propagate(False)
    tk.Label(head, text="🏛️ 国家队宽基 ETF · 低位分位 · K线 · AI持仓解读",
             font=("", 15, "bold"), bg="#101820", fg=GOLD).pack(
        side=tk.LEFT, padx=14, pady=8)
    status_var = tk.StringVar(value="⏳ 正在加载宽基ETF行情...")
    tk.Label(head, textvariable=status_var, font=("", 10),
             bg="#101820", fg=DIM).pack(side=tk.RIGHT, padx=14)

    # ── 工具条 ──
    bar = tk.Frame(frame, bg=PANEL, height=40)
    bar.pack(fill=tk.X, padx=6, pady=(6, 2))
    bar.pack_propagate(False)
    tk.Label(bar, text="国家队常买宽基（双击看K线+成分股）", font=("", 12, "bold"),
             bg=PANEL, fg=BLUE).pack(side=tk.LEFT, padx=10)

    font_var = tk.IntVar(value=11)

    def _set_font(delta):
        font_var.set(max(9, min(20, font_var.get() + delta)))
        fs = font_var.get()
        try:
            st = ttk.Style()
            st.configure(_TREE_STYLE, font=("", fs, "bold"), rowheight=fs + 17)
            st.configure(_HEAD_STYLE, font=("", fs, "bold"))
        except Exception:
            pass
        # 底部说明与 AI 文本同步调节
        try:
            logic_txt.configure(font=("", fs + 1))
            ai_txt.configure(font=("", fs + 1))
            logic_txt.tag_configure("h", foreground=GOLD, font=("", fs + 2, "bold"))
            ai_txt.tag_configure("h", foreground=GOLD, font=("", fs + 2, "bold"))
        except Exception:
            pass

    tk.Button(bar, text="A-", font=("", 10, "bold"), bg="#37474F", fg=FG,
              relief=tk.FLAT, padx=7,
              command=lambda: _set_font(-1)).pack(side=tk.RIGHT, padx=2, pady=5)
    tk.Button(bar, text="A+", font=("", 10, "bold"), bg="#37474F", fg=FG,
              relief=tk.FLAT, padx=7,
              command=lambda: _set_font(1)).pack(side=tk.RIGHT, padx=2, pady=5)
    tk.Label(bar, text="字体", font=("", 9), bg=PANEL, fg=DIM).pack(
        side=tk.RIGHT, padx=(4, 0))
    tk.Button(bar, text="🧠 AI解读", font=("", 10, "bold"), bg="#6A1B9A",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _ai_analyze()).pack(side=tk.RIGHT, padx=4, pady=5)
    tk.Button(bar, text="📉 分位", font=("", 10, "bold"), bg="#00695C",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _calc_selected()).pack(side=tk.RIGHT, padx=4, pady=5)
    tk.Button(bar, text="📈 K线", font=("", 10, "bold"), bg="#1565C0",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _open_selected()).pack(side=tk.RIGHT, padx=4, pady=5)
    tk.Button(bar, text="🔄 刷新", font=("", 10, "bold"), bg="#455A64",
              fg="white", relief=tk.FLAT, padx=10,
              command=lambda: _load(force=True)).pack(side=tk.RIGHT, padx=4, pady=5)

    # ── ETF 列表 ──
    cols = [("code", "代码"), ("name", "名称"), ("track", "跟踪指数"),
            ("price", "最新价"), ("pct", "涨跌幅"), ("amount", "成交额"),
            ("ret20", "近20日"), ("ret60", "近60日"),
            ("pctile", "1年分位"), ("pos", "位置")]
    tree = _make_tree(frame, cols,
                      [76, 190, 90, 76, 78, 90, 76, 76, 82, 72], height=15)
    tree.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # ── 列头排序（含涨跌幅） ──
    etf_sort = {"col": "", "desc": True}

    def _etf_key(r, col):
        m = r.get("metrics") or {}
        if col == "code":
            return r.get("code", "")
        if col == "name":
            return r.get("name", "")
        if col == "track":
            return r.get("track", "")
        if col == "price":
            return r.get("price") or 0.0
        if col == "pct":
            return r.get("pct") or 0.0
        if col == "amount":
            return r.get("amount") or 0.0
        if col == "ret20":
            return m.get("ret20") if m.get("ret20") is not None else -999.0
        if col == "ret60":
            return m.get("ret60") if m.get("ret60") is not None else -999.0
        if col == "pctile":
            return m.get("pctile") if m.get("pctile") is not None else -1.0
        if col == "pos":
            return {"低位": 0, "偏低": 1, "中位": 2,
                    "偏高": 3, "高位": 4}.get(r.get("pos"), 2)
        return 0.0

    def _sort_etf(col):
        if etf_sort["col"] == col:
            etf_sort["desc"] = not etf_sort["desc"]
        else:
            etf_sort["col"] = col
            etf_sort["desc"] = col not in ("code", "name", "track")
        rows = sorted(state["rows"], key=lambda r: _etf_key(r, col),
                      reverse=etf_sort["desc"])
        for c, t in cols:
            arrow = ""
            if etf_sort["col"] == c:
                arrow = " ▼" if etf_sort["desc"] else " ▲"
            tree.heading(c, text=t + arrow,
                         command=lambda c=c: _sort_etf(c))
        _fill(rows)

    for _c, _t in cols:
        tree.heading(_c, text=_t, command=lambda c=_c: _sort_etf(c))

    # 数据口径（从工具条移出，避免挤压右侧按钮）
    tk.Label(frame, text="口径：价格/涨跌幅=新浪实时；分位=近250交易日收盘价分位；"
                         "点击表头可排序；双击底部说明/AI文字可放大查看",
             font=("", 9), bg=BG, fg=DIM).pack(fill=tk.X, padx=10)

    # ── 底部：逻辑 + AI ──
    bottom = ttk.PanedWindow(frame, orient=tk.HORIZONTAL)
    bottom.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 4))

    logic_frame = tk.Frame(bottom, bg=PANEL)
    bottom.add(logic_frame, weight=2)
    lh = tk.Frame(logic_frame, bg=PANEL)
    lh.pack(fill=tk.X, padx=8, pady=(6, 2))
    tk.Label(lh, text="📚 国家队宽基托底逻辑（7000亿宽基）",
             font=("", 12, "bold"), bg=PANEL, fg=GOLD).pack(side=tk.LEFT)
    tk.Label(lh, text="双击放大", font=("", 9), bg=PANEL, fg=DIM).pack(
        side=tk.RIGHT, padx=(4, 0))
    tk.Button(lh, text="🔍 放大", font=("", 9, "bold"), bg="#37474F", fg=FG,
              relief=tk.FLAT, padx=8,
              command=lambda: _open_detail("📚 国家队宽基托底逻辑（7000亿宽基）",
                                           logic_txt.get("1.0", "end"))).pack(
        side=tk.RIGHT, padx=4)
    logic_txt = scrolledtext.ScrolledText(
        logic_frame, wrap="word", bg="#101820", fg=FG, font=("", 12),
        relief="flat", padx=10, pady=8)
    logic_txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))
    logic_txt.insert("end", "核心结论\n", "h")
    logic_txt.insert("end",
        "· 7月以来 13 只头部宽基ETF规模增长超 6300 亿，按平均约10%浮亏估算，"
        "约 7000 亿资金入市。\n"
        "· 沪深300ETF(510300) 是主战场：7月以来规模增约1300亿；"
        "25年12月—26年6月曾派发约3000亿 → 大资金“稳市”而非长期持有，且仍有弹药。\n"
        "· 中证500/1000：12月起增量明显，中小盘开始获得承接。\n"
        "· 创业板ETF：净值腰斩下规模逆势增约700亿，托底止损意愿强，平均浮亏约20%。\n"
        "· 上证50：规模增约500亿，叠加约3%股息率，托底成本低，重点稳上证指数。\n"
        "· 科创50：规模增超600亿，大资金集中入市力挺科技，平均浮亏约15%。\n\n")
    logic_txt.insert("end", "使用框架（非投资建议）\n", "h")
    logic_txt.insert("end",
        "· 分位<20%（低位）+ 份额增长：可分批/持有，止损参考前低。\n"
        "· 分位40-60%（中位）：持有观察，不追高。\n"
        "· 分位>80%（高位）：分批止盈，警惕大资金派发（份额下降）。\n"
        "· 重点跟踪：510300 份额、科创50/创业板 ETF 份额、宽基成交额是否放大。\n"
        "· 托底≠立刻反转，更可能是“下有底、上需催化”的震荡修复，等待战略级利好。\n")
    logic_txt.tag_configure("h", foreground=GOLD, font=("", 13, "bold"))
    logic_txt.config(state=tk.DISABLED)

    ai_frame = tk.Frame(bottom, bg=PANEL)
    bottom.add(ai_frame, weight=3)
    ah = tk.Frame(ai_frame, bg=PANEL)
    ah.pack(fill=tk.X, padx=8, pady=(6, 2))
    tk.Label(ah, text="🧠 AI 持仓 / 买卖解读", font=("", 12, "bold"),
             bg=PANEL, fg=PURPLE).pack(side=tk.LEFT)
    tk.Label(ah, text="双击放大", font=("", 9), bg=PANEL, fg=DIM).pack(
        side=tk.RIGHT, padx=(4, 0))
    tk.Button(ah, text="🔍 放大", font=("", 9, "bold"), bg="#37474F", fg=FG,
              relief=tk.FLAT, padx=8,
              command=lambda: _open_detail("🧠 AI 持仓 / 买卖解读",
                                           ai_txt.get("1.0", "end"))).pack(
        side=tk.RIGHT, padx=4)
    ai_txt = scrolledtext.ScrolledText(
        ai_frame, wrap="word", bg="#101820", fg=FG, font=("", 12),
        relief="flat", padx=10, pady=8)
    ai_txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))
    ai_txt.tag_configure("h", foreground=GOLD, font=("", 13, "bold"))
    ai_txt.insert("end", "点击「🧠 AI解读」结合托底逻辑生成操作建议。\n", "h")
    ai_txt.config(state=tk.DISABLED)

    # ── 底部文字双击 / 按钮放大 ──
    def _open_detail(title, text):
        win = tk.Toplevel(frame)
        win.title(title)
        win.geometry("1000x720")
        win.configure(bg=BG)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        hd = tk.Frame(win, bg="#101820")
        hd.pack(fill=tk.X)
        tk.Label(hd, text=title, font=("", 15, "bold"),
                 bg="#101820", fg=GOLD).pack(side=tk.LEFT, padx=12, pady=8)
        size = [16]

        def _f(d):
            size[0] = max(11, min(26, size[0] + d))
            body.configure(font=("", size[0]))

        tk.Button(hd, text="关闭", font=("", 10, "bold"), bg="#455A64",
                  fg="white", relief=tk.FLAT, padx=12,
                  command=win.destroy).pack(side=tk.RIGHT, padx=10, pady=6)
        tk.Button(hd, text="A+", font=("", 10, "bold"), bg="#37474F", fg=FG,
                  relief=tk.FLAT, padx=7,
                  command=lambda: _f(1)).pack(side=tk.RIGHT, padx=3, pady=6)
        tk.Button(hd, text="A-", font=("", 10, "bold"), bg="#37474F", fg=FG,
                  relief=tk.FLAT, padx=7,
                  command=lambda: _f(-1)).pack(side=tk.RIGHT, padx=3, pady=6)
        body = scrolledtext.ScrolledText(
            win, wrap="word", bg="#0f1115", fg=FG, font=("", size[0]),
            relief="flat", padx=14, pady=12)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        body.insert("1.0", (text or "").strip() or "（暂无内容）")
        body.focus_set()
        return win

    logic_txt.bind("<Double-Button-1>",
                   lambda _e: _open_detail("📚 国家队宽基托底逻辑（7000亿宽基）",
                                           logic_txt.get("1.0", "end")))
    ai_txt.bind("<Double-Button-1>",
                lambda _e: _open_detail("🧠 AI 持仓 / 买卖解读",
                                        ai_txt.get("1.0", "end")))

    # ═══════════ 渲染 ═══════════
    def _pct_tag(pct):
        """按当日涨跌幅给整行上色：涨=红、跌=绿。"""
        try:
            p = float(pct)
        except Exception:
            return ""
        if p > 0:
            return "up"
        if p < 0:
            return "dn"
        return ""

    def _fill(rows):
        state["rows"] = rows
        tree.delete(*tree.get_children())
        for r in rows:
            tree.insert("", "end", iid=r["code"], values=(
                r["code"], r["name"], r["track"],
                f"{r['price']:.3f}" if r.get("price") else "—",
                _fmt_pct(r.get("pct")),
                _fmt_yi(r.get("amount")) if r.get("amount") else "—",
                r.get("ret20_txt", "—"),
                r.get("ret60_txt", "—"),
                r.get("pctile_txt", "—"),
                r.get("pos", "—"),
            ), tags=(_pct_tag(r.get("pct")),))

    def _update_metrics(code, m):
        for r in state["rows"]:
            if r["code"] == code:
                r["pctile_txt"] = f"{m['pctile']:.0f}%"
                r["pos"] = m["label"]
                r["ret20_txt"] = f"{m['ret20']:+.1f}%" if m["ret20"] is not None else "—"
                r["ret60_txt"] = f"{m['ret60']:+.1f}%" if m["ret60"] is not None else "—"
                r["metrics"] = m
                break
        if tree.exists(code):
            r = next((x for x in state["rows"] if x["code"] == code), None)
            if r:
                tree.item(code, values=(
                    r["code"], r["name"], r["track"],
                    f"{r['price']:.3f}" if r.get("price") else "—",
                    _fmt_pct(r.get("pct")),
                    _fmt_yi(r.get("amount")) if r.get("amount") else "—",
                    r.get("ret20_txt", "—"), r.get("ret60_txt", "—"),
                    r.get("pctile_txt", "—"), r.get("pos", "—"),
                ), tags=(_pct_tag(r.get("pct")),))

    def _load(force=False):
        status_var.set("⏳ 拉取宽基ETF实时行情...")

        def worker():
            try:
                spot = fetch_etf_spot(force=force)
                rows = []
                for code, name, track in WIDE_ETFS:
                    s = spot.get(code, {})
                    rows.append({
                        "code": code,
                        "name": s.get("name") or name,
                        "track": track,
                        "price": s.get("price", 0.0),
                        "pct": s.get("pct", 0.0),
                        "amount": s.get("amount", 0.0),
                    })
                post(lambda: _fill(rows))
                post(lambda: status_var.set(
                    f"✅ 行情就绪 {len(rows)} 只 · 正在计算近1年分位..."))
                # 逐只计算分位（14 只，秒级）
                for i, r in enumerate(rows, 1):
                    m = etf_metrics(r["code"])
                    if m:
                        post(lambda c=r["code"], mm=m: _update_metrics(c, mm))
                    post(lambda i=i: status_var.set(
                        f"⏳ 计算分位 {i}/{len(rows)} ..."))
                post(lambda: status_var.set(
                    f"✅ 完成 · {len(rows)} 只宽基ETF · 分位与回撤已计算"))
            except Exception as e:
                traceback.print_exc()
                post(lambda: status_var.set(f"❌ 加载失败: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _selected_row():
        sel = tree.selection()
        if not sel:
            return None
        return next((r for r in state["rows"] if r["code"] == sel[0]), None)

    def _open_selected():
        r = _selected_row()
        if r:
            show_etf_detail(root, app, r["code"], r["name"])

    def _on_dbl(_evt=None):
        _open_selected()

    tree.bind("<Double-Button-1>", _on_dbl)

    def _calc_selected():
        r = _selected_row()
        if not r:
            status_var.set("⚠️ 请先在列表中选中一只 ETF")
            return
        if r.get("metrics"):
            m = r["metrics"]
            status_var.set(
                f"{r['name']}: 分位 {m['pctile']:.0f}% · {m['label']} · "
                f"回撤 {m['drawdown']:+.1f}% · 20日 {r.get('ret20_txt')}")
            return
        status_var.set(f"⏳ 计算 {r['name']} 分位...")

        def worker():
            m = etf_metrics(r["code"])
            if m:
                post(lambda: _update_metrics(r["code"], m))
                post(lambda: status_var.set(
                    f"{r['name']}: 分位 {m['pctile']:.0f}% · {m['label']} · "
                    f"回撤 {m['drawdown']:+.1f}% · 20日 {r.get('ret20_txt')}"))
            else:
                post(lambda: status_var.set(f"❌ {r['name']} 分位计算失败"))

        threading.Thread(target=worker, daemon=True).start()

    def _set_ai(text):
        ai_txt.config(state=tk.NORMAL)
        ai_txt.delete("1.0", "end")
        if text.startswith("🤖"):
            ai_txt.insert("end", text, "h")
        else:
            ai_txt.insert("end", text)
        ai_txt.config(state=tk.DISABLED)

    def _ai_analyze():
        if state["ai_running"]:
            return
        rows = state["rows"]
        if not rows:
            status_var.set("⚠️ 宽基行情尚未加载完成")
            return
        if app is None or not hasattr(app, "call_ai_model"):
            _set_ai("❌ 当前环境无 AI 接口（app.call_ai_model 不可用）")
            return
        lines = []
        for r in rows:
            m = r.get("metrics") or {}
            lines.append(
                f"- {r['name']}({r['code']}) 跟踪{r['track']} "
                f"涨跌{_fmt_pct(r.get('pct'))} "
                f"近20日{r.get('ret20_txt', '—')} 近60日{r.get('ret60_txt', '—')} "
                f"1年分位{r.get('pctile_txt', '—')} 位置{r.get('pos', '—')} "
                f"回撤{m.get('drawdown', 0):+.1f}%")
        prompt = (
            "你是严谨的A股宽基ETF研究员。今天是 2026-12-02。\n"
            "以下是国家队常买宽基ETF的最新数据（新浪/同花顺实时行情 + 近250日价格分位）：\n"
            + "\n".join(lines) + "\n\n"
            "请参考以下市场逻辑：\n"
            "1) 7月以来13只头部宽基ETF规模增长超6300亿，估算约7000亿资金入市，平均浮亏约10%；\n"
            "2) 国家队托底偏好沪深300、上证50，其次中证500/1000、科创50、创业板指；\n"
            "3) 托底目标是稳定而非长期持有，企稳后修复较快，但需等待战略级利好；\n"
            "4) 宽基份额增长而指数横盘=托底吸筹，份额下降而指数上涨=派发。\n\n"
            "请只基于以上数据输出四段，纯文本、不要Markdown、总字数500字以内：\n"
            "1) 当前宽基整体位置（低位/中位/高位）判断与依据；\n"
            "2) 国家队偏好与最可能继续托底的方向；\n"
            "3) 对持仓者的操作建议（持有/分批/减仓）与触发条件；\n"
            "4) 风险提示。\n"
            "数据不足处明确写“数据不足”，不要编造具体数字。"
        )
        state["ai_running"] = True
        _set_ai("⏳ 正在调用 AI 解读宽基位置与操作策略...")
        status_var.set("⏳ AI 解读中...")

        def worker():
            try:
                ai = app.call_ai_model(
                    prompt,
                    system_prompt="你是严谨的A股宽基ETF研究员，只基于给定数据分析，不编造数据。",
                    max_tokens=1000,
                )
            except Exception as e:
                ai = f"❌ AI 调用失败: {e}"
            ai = (ai or "").strip()
            if not ai or ai.startswith("错误") or "未配置" in ai:
                ai = "🤖 AI 暂不可用（未配置或代理未启动）。\n\n" + ai

            def _done():
                _set_ai(ai)
                status_var.set("✅ AI 解读完成")
                state["ai_running"] = False

            post(_done)

        threading.Thread(target=worker, daemon=True).start()

    frame.after(100, lambda: _load())
    return frame


# ═══════════════════════════════════════════════════════════════
# ③ ETF 明细窗：左侧持仓 + 右侧 K 线
# ═══════════════════════════════════════════════════════════════
def show_etf_detail(root, app=None, code: str = "", name: str = ""):
    """ETF 双击明细：左侧基金持仓，单击持股 → 右侧切换该股票 K 线。

    右侧复用 high_low_swing._quick_open_daily_kline(embed_frame=...)，
    与主程序 K 线功能保持一致（周期切换/指标/支撑线/买卖点）。
    """
    import tkinter as tk
    from tkinter import ttk

    code = _norm_code(code)
    if not code:
        return None

    dlg = tk.Toplevel(root)
    dlg.title(f"📊 {name}({code}) · ETF成分与K线")
    dlg.geometry("1440x880")
    dlg.configure(bg=BG)
    try:
        dlg.attributes("-topmost", True)
    except Exception:
        pass
    q = _install_pump(dlg)
    post = q.put
    state = {"cur": code, "rows": []}

    # ── 顶栏 ──
    head = tk.Frame(dlg, bg="#101820", height=46)
    head.pack(fill=tk.X)
    head.pack_propagate(False)
    tk.Label(head, text=f"📊 {name}（{code}） · ETF成分与K线",
             font=("", 15, "bold"), bg="#101820", fg=GOLD).pack(
        side=tk.LEFT, padx=14, pady=8)
    tk.Button(head, text="关闭", font=("", 10, "bold"), bg="#455A64",
              fg="white", relief=tk.FLAT, padx=12,
              command=dlg.destroy).pack(side=tk.RIGHT, padx=10, pady=6)
    status_var = tk.StringVar(value="⏳ 加载持仓与K线...")
    tk.Label(head, textvariable=status_var, font=("", 10),
             bg="#101820", fg=DIM).pack(side=tk.RIGHT, padx=10)

    # ── 主体 ──
    body = ttk.PanedWindow(dlg, orient=tk.HORIZONTAL)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # 左侧：基金持仓
    left = tk.Frame(body, bg=PANEL, width=660)
    body.add(left, weight=1)

    lh = tk.Frame(left, bg=PANEL)
    lh.pack(fill=tk.X, padx=8, pady=(8, 2))
    tk.Label(lh, text="📦 基金持仓", font=("", 12, "bold"),
             bg=PANEL, fg=BLUE).pack(side=tk.LEFT)
    tk.Button(lh, text="🔄 刷新", font=("", 9, "bold"), bg="#455A64",
              fg="white", relief=tk.FLAT, padx=8,
              command=lambda: _load_holdings()).pack(side=tk.RIGHT, padx=3)
    tk.Button(lh, text="📈 只看ETF", font=("", 9, "bold"), bg="#1565C0",
              fg="white", relief=tk.FLAT, padx=8,
              command=lambda: _render(code, name)).pack(side=tk.RIGHT, padx=3)

    tk.Label(left, text="单击持股 → 右侧切换K线；点击列头排序（涨跌幅/流通市值）；双击 → 独立K线窗",
             font=("", 9), bg=PANEL, fg=DIM).pack(anchor="w", padx=8)

    HOLD_COLS = [("i", "#"), ("code", "代码"), ("name", "名称"),
                 ("weight", "占ETF%"), ("pct", "涨跌幅"),
                 ("nmc", "流通市值"), ("value", "持仓市值")]
    hold_tree = _make_tree(
        left, HOLD_COLS, [40, 66, 110, 68, 66, 86, 86], height=26)
    vsb = ttk.Scrollbar(left, orient="vertical", command=hold_tree.yview)
    hold_tree.configure(yscrollcommand=vsb.set)
    hold_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=(2, 8))
    vsb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(2, 8))

    state["sort"] = {"col": "weight", "desc": True}
    _HOLD_TITLES = {c: t for c, t in HOLD_COLS}

    def _sort_hold(col):
        ss = state["sort"]
        if ss["col"] == col:
            ss["desc"] = not ss["desc"]
        else:
            ss["col"] = col
            ss["desc"] = col not in ("code", "name")
        _render_rows()

    for _c, _t in HOLD_COLS:
        hold_tree.heading(_c, text=_t, command=lambda c=_c: _sort_hold(c))

    # 右侧：K 线宿主
    right = tk.Frame(body, bg=BG)
    body.add(right, weight=4)
    kline_host = tk.Frame(right, bg=BG)
    kline_host.pack(fill=tk.BOTH, expand=True)

    # ── K 线渲染 ──
    def _render(c, n):
        try:
            try:
                from ui.high_low_swing import _quick_open_daily_kline
            except Exception:
                from src.ui.high_low_swing import _quick_open_daily_kline
            _quick_open_daily_kline(dlg, str(c), str(n), embed_frame=kline_host)
            state["cur"] = str(c)
        except Exception as e:
            traceback.print_exc()
            status_var.set(f"❌ K线加载失败: {e}")

    # ── 持仓渲染 / 排序 ──
    def _fmt_mv(wan):
        """流通市值（万元）→ 亿/万亿。"""
        yi = wan / 1e4
        if yi >= 10000:
            return f"{yi / 10000:.2f}万亿"
        if yi >= 100:
            return f"{yi:.0f}亿"
        return f"{yi:.1f}亿"

    def _render_rows():
        ss = state["sort"]
        col, desc = ss["col"], ss["desc"]
        rows = list(state["rows"])

        def _key(r):
            if col == "code":
                return r.get("code", "")
            if col == "name":
                return r.get("name", "")
            if col == "pct":
                v = r.get("pct")
                return v if v is not None else -999.0
            if col == "nmc":
                return r.get("nmc") or 0.0
            if col == "value":
                return r.get("value") or 0.0
            return r.get("weight") or 0.0

        rows.sort(key=_key, reverse=desc)

        for c, t in HOLD_COLS:
            arrow = ""
            if ss["col"] == c:
                arrow = " ▼" if ss["desc"] else " ▲"
            hold_tree.heading(c, text=t + arrow,
                              command=lambda c=c: _sort_hold(c))

        hold_tree.delete(*hold_tree.get_children())
        for i, r in enumerate(rows, 1):
            pct = r.get("pct")
            pct_txt = _fmt_pct(pct) if pct is not None else "—"
            nmc = r.get("nmc") or 0.0
            nmc_txt = _fmt_mv(nmc) if nmc else "—"
            val = r.get("value") or 0.0
            val_txt = f"{val / 1e4:.2f}亿" if val else "—"
            tags = []
            if pct is not None and pct > 0:
                tags.append("up")
            elif pct is not None and pct < 0:
                tags.append("dn")
            hold_tree.insert("", "end", iid=f"h{i}", values=(
                i, r["code"], r["name"], f"{r.get('weight', 0):.2f}%",
                pct_txt, nmc_txt, val_txt), tags=tuple(tags))

    def _fill(rows, quarter):
        state["rows"] = rows
        top10 = sum(x.get("weight", 0) for x in sorted(
            rows, key=lambda r: r.get("weight") or 0, reverse=True)[:10])
        _render_rows()
        status_var.set(
            f"✅ {quarter or '最新季度'} · 持仓 {len(rows)} 只 · "
            f"前十大合计 {top10:.1f}% · 正在补涨跌幅/流通市值...")
        if not rows:
            status_var.set("⚠️ 未获取到持仓数据（部分ETF不披露或接口暂不可用）")

    def _enrich(spot):
        hit = 0
        for r in state["rows"]:
            s = spot.get(r["code"])
            if not s:
                continue
            r["pct"] = s.get("pct")
            r["nmc"] = s.get("nmc") or 0.0
            hit += 1
        _render_rows()
        status_var.set(
            f"✅ 实时行情已更新 {hit}/{len(state['rows'])} 只 · "
            f"点击列头可按涨跌幅/流通市值排序")

    def _load_holdings():
        status_var.set(f"⏳ 拉取 {name}({code}) 基金持仓...")

        def worker():
            try:
                rows, quarter = fetch_etf_holdings(code)
                post(lambda: _fill(rows, quarter))
                if rows:
                    post(lambda: status_var.set("⏳ 补全持股涨跌幅/流通市值..."))
                    spot = fetch_stock_spot()
                    post(lambda: _enrich(spot))
            except Exception as e:
                traceback.print_exc()
                post(lambda: status_var.set(f"❌ 持仓加载失败: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    # ── 交互 ──
    def _on_select(_evt=None):
        sel = hold_tree.selection()
        if not sel:
            return
        v = hold_tree.item(sel[0], "values")
        if len(v) < 3:
            return
        c, n = str(v[1]), str(v[2])
        if c == state["cur"]:
            return
        status_var.set(f"⏳ 切换K线 → {n}({c}) ...")
        dlg.update_idletasks()
        _render(c, n)
        status_var.set(f"✅ 当前K线：{n}({c})　（点击「📈 只看ETF」返回）")

    def _on_dbl(_evt=None):
        sel = hold_tree.selection()
        if not sel:
            return
        v = hold_tree.item(sel[0], "values")
        if len(v) >= 3:
            _open_kline(dlg, v[1], v[2])

    hold_tree.bind("<<TreeviewSelect>>", _on_select)
    hold_tree.bind("<Double-Button-1>", _on_dbl)

    # ── 初始加载 ──
    dlg.update_idletasks()
    _render(code, name)
    _load_holdings()
    return dlg


__all__ = ["show_index_constituent_panel", "show_wide_base_panel", "show_etf_detail"]