"""🚨 主线异动实时预警

在「🔥 主线·资金」扫描完成后调用：
  1. 拉取同花顺 概念/行业 资金流（实时）
  2. 找出整体涨幅 > 阈值（默认 3%）的板块
  3. 对尚未预警(冷却期内)的板块弹出预警窗，包含：
     - 板块实时数据（涨幅/净流入/成分数/领涨股）
     - 📊 板块相关股票（涨幅/净额/换手/成交额 + 龙头/中军/跟风/逆势角色）
     - 📰 相关新闻（信息聚合同一套抓取器 + 本地 news_info 库）
     - 🧠 AI 逻辑推演 + 股票之间关系（走 app.call_ai_model）
     - 🔗 规则化关系结论（龙头/中军/跟风/资金集中度）

所有网络请求均在后台线程执行；Tk 更新一律通过 app.root.after 回主线程。
"""

from __future__ import annotations

import datetime
import queue
import threading
import time
import traceback

# ── 预警冷却 & 状态 ──
_COOLDOWN_SEC = 60 * 60          # 同一主题族 60 分钟内不重复弹窗
_GLOBAL_COOLDOWN_SEC = 20 * 60   # 任意两次弹窗至少间隔 20 分钟，避免刷屏
_STATE_LOCK = threading.Lock()
_LAST_ALERT: dict[str, float] = {}
_LAST_ANY_ALERT = [0.0]

_THRESHOLD_DEFAULT = 3.0

# 伪概念 / 宽基，不作为主线预警
_BLACKLIST = (
    "昨日", "融资融券", "转融券", "深股通", "沪股通", "标普", "MSCI", "富时",
    "同花顺漂亮", "证金持股", "社保", "预盈预增", "预亏预减", "高送转",
    "ST板块", "次新股", "破净股", "举牌", "参股", "股权转让",
)


def _to_float(v, default=0.0) -> float:
    try:
        s = str(v).replace(",", "").replace("%", "").strip()
        if s in ("", "--", "nan", "None"):
            return default
        return float(s)
    except Exception:
        return default


def _to_int(v, default=0) -> int:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except Exception:
        return default


def _norm_code(v) -> str:
    """统一成 6 位股票代码（同花顺返回的是 int，需补零）"""
    s = str(v).strip().split(".")[0]
    if s.isdigit():
        return s.zfill(6)[-6:]
    return s


def _fmt_amount(v) -> str:
    """成交额（元）→ 亿元展示；已是字符串（同花顺）则原样返回"""
    try:
        return f"{float(str(v).replace(',', '')) / 1e8:.1f}亿"
    except Exception:
        return str(v or "")


def reset_alerts() -> None:
    """清空冷却记录（调试用）"""
    with _STATE_LOCK:
        _LAST_ALERT.clear()
        _LAST_ANY_ALERT[0] = 0.0


def _family_key(name: str) -> str:
    """主题族：华为昇腾/华为欧拉 → 华为；其余用全名"""
    import re
    if len(name) >= 4 and re.fullmatch(r"[\u4e00-\u9fa5]{2}", name[:2]):
        return name[:2]
    return name


# ═══════════════════════════════════════════════════════════════
# 数据抓取
# ═══════════════════════════════════════════════════════════════
def fetch_sector_flows() -> list[dict]:
    """同花顺 概念 + 行业 即时资金流。

    返回 [{type, name, pct, net, count, leader, leader_pct, source}]
    """
    out: list[dict] = []
    try:
        import akshare as ak
    except Exception as e:
        print(f"[主线预警] akshare 不可用: {e}")
        return out

    def _parse(df, typ):
        if df is None or len(df) == 0:
            return
        for _, r in df.iterrows():
            name = str(r.get("行业", "") or "").strip()
            if not name:
                continue
            pct = _to_float(r.get("行业-涨跌幅"))
            out.append({
                "type": typ,
                "name": name,
                "pct": pct,
                "net": _to_float(r.get("净额")),
                "count": _to_int(r.get("公司家数")),
                "leader": str(r.get("领涨股", "") or "").strip(),
                "leader_pct": _to_float(r.get("领涨股-涨跌幅")),
                "source": f"同花顺{typ}资金流",
            })

    for fn_name, typ in (("stock_fund_flow_concept", "概念"),
                         ("stock_fund_flow_industry", "行业")):
        # 同花顺偶发返回空响应 → 重试一次
        for _attempt in range(2):
            try:
                df = getattr(ak, fn_name)(symbol="即时")
                _parse(df, typ)
                break
            except Exception as e:
                print(f"[主线预警] {fn_name} 失败({_attempt + 1}/2): {str(e)[:100]}")
                time.sleep(1.2)
    return out


def fetch_individual_spot():
    """同花顺 即时个股资金流（用于给新闻中提到的个股补实时数据）"""
    try:
        import akshare as ak
        return ak.stock_fund_flow_individual(symbol="即时")
    except Exception as e:
        print(f"[主线预警] 个股资金流失败: {str(e)[:100]}")
        return None


def fetch_concept_members(name: str, typ: str) -> list[dict]:
    """优先东财板块成分股（限时 8 秒；不可达则返回空，走新闻匹配兜底）"""
    try:
        import akshare as ak
        fn = ak.stock_board_concept_cons_em if typ == "概念" else ak.stock_board_industry_cons_em
    except Exception:
        return []

    q: queue.Queue = queue.Queue()

    def _do():
        try:
            q.put(fn(symbol=name))
        except Exception:
            q.put(None)

    threading.Thread(target=_do, daemon=True).start()
    try:
        df = q.get(timeout=8)
    except queue.Empty:
        print(f"[主线预警] 东财成分股超时，改用新闻匹配: {name}")
        return []
    if df is None or len(df) == 0:
        return []
    try:
        rows = []
        for _, r in df.iterrows():
            code = _norm_code(r.get("代码", ""))
            nm = str(r.get("名称", "") or "").strip()
            if not code or not nm:
                continue
            rows.append({
                "code": code, "name": nm,
                "pct": _to_float(r.get("涨跌幅")),
                "net": None,
                "turnover": _to_float(r.get("换手率")),
                "amount": _fmt_amount(r.get("成交额")),
            })
        rows.sort(key=lambda x: x["pct"], reverse=True)
        return rows[:30]
    except Exception:
        return []


# ═══════════════════════════════════════════════════════════════
# 新闻聚合（复用信息聚合的抓取器 + 本地库）
# ═══════════════════════════════════════════════════════════════
def _news_keywords(sector: dict) -> list[str]:
    import re
    kws = []
    name = sector.get("name", "")
    if name:
        kws.append(name)
        # 「华为昇腾」→「华为」：主题族关键词（仅中文双字前缀，避免 IT/CPO 等过泛）
        if len(name) >= 4 and re.fullmatch(r"[\u4e00-\u9fa5]{2}", name[:2]):
            kws.append(name[:2])
    leader = sector.get("leader", "")
    if leader:
        kws.append(leader)
    return [k for k in dict.fromkeys(kws) if len(k) >= 2]


def collect_news(keywords: list[str], hours: int = 30, limit: int = 25) -> list[dict]:
    """多源新闻抓取 + 本地 DB 近 news_info，按关键词过滤去重。"""
    rows: list[dict] = []
    try:
        try:
            from ui.tab_info import (
                _fetch_em_global_news, _fetch_sina_news, _fetch_cctv_news,
                _fetch_baidu_news, _load_recent_news_from_db, _make_search_link,
            )
        except Exception:
            from src.ui.tab_info import (
                _fetch_em_global_news, _fetch_sina_news, _fetch_cctv_news,
                _fetch_baidu_news, _load_recent_news_from_db, _make_search_link,
            )
    except Exception as e:
        print(f"[主线预警] 新闻模块导入失败: {e}")
        return []

    # 多源并发抓取，总耗时最多 12 秒（东财分页慢，超时则用其他源）
    fns = [_fetch_em_global_news, _fetch_sina_news, _fetch_cctv_news,
           _fetch_baidu_news]
    src_q: queue.Queue = queue.Queue()

    def _grab(i, fn):
        try:
            rs, _fail = fn()
            src_q.put((i, rs or []))
        except Exception:
            src_q.put((i, []))

    for _i, _fn in enumerate(fns):
        threading.Thread(target=_grab, args=(_i, _fn), daemon=True).start()

    deadline = time.time() + 12
    got = 0
    while got < len(fns) and time.time() < deadline:
        try:
            _i, _rs = src_q.get(timeout=max(0.1, deadline - time.time()))
            rows.extend(_rs)
            got += 1
        except queue.Empty:
            break

    # 本地库（近 hours 小时）
    try:
        for d in _load_recent_news_from_db(hours=hours) or []:
            rows.append({
                "time": str(d.get("created_at", ""))[:16],
                "title": str(d.get("title") or d.get("content", ""))[:200],
                "summary": str(d.get("full_text", ""))[:150],
                "link": str(d.get("url", "") or ""),
                "source": str(d.get("source_site", "") or "本地库"),
            })
    except Exception:
        pass

    if not rows:
        return []

    kws = [k.lower() for k in keywords if k]
    matched, seen = [], set()
    for r in rows:
        text = (r.get("title", "") + " " + r.get("summary", "")).lower()
        if not any(k in text for k in kws):
            continue
        key = r.get("title", "")[:60]
        if key in seen:
            continue
        seen.add(key)
        matched.append(r)

    matched.sort(key=lambda x: x.get("time", ""), reverse=True)
    matched = matched[:limit]

    if not matched:
        # 无命中 → 生成搜索引擎跳转行（与信息聚合行为一致）
        for eng, sname in (("baidu", "百度"), ("eastmoney", "东方财富"), ("ths", "同花顺")):
            matched.append({
                "time": "",
                "title": f"🔍 前往{sname}搜索「{keywords[0]}」",
                "summary": "本地新闻未匹配，双击打开搜索",
                "link": _make_search_link(keywords[0], eng),
                "source": sname,
                "_is_fallback": True,
            })
    return matched


def _spot_index(spot_df) -> dict:
    """同花顺个股资金流 → {股票简称: {code,pct,net,turnover,amount}}"""
    idx = {}
    if spot_df is None or len(spot_df) == 0:
        return idx
    for _, r in spot_df.iterrows():
        nm = str(r.get("股票简称", "") or "").strip()
        if not nm:
            continue
        idx[nm] = {
            "code": _norm_code(r.get("股票代码", "")),
            "name": nm,
            "pct": _to_float(r.get("涨跌幅")),
            "net": str(r.get("净额", "") or ""),
            "turnover": _to_float(r.get("换手率")),
            "amount": str(r.get("成交额", "") or ""),
        }
    return idx


_NAME_MAP_CACHE: dict | None = None


def _load_name_map() -> dict:
    """名称 → 6位代码。优先本地 market_codes 库，其次 logic.stock_names。"""
    global _NAME_MAP_CACHE
    if _NAME_MAP_CACHE is not None:
        return _NAME_MAP_CACHE
    name2code: dict[str, str] = {}
    try:
        import sqlite3
        from utils.config import DB_PATH
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        for code, name in con.execute("SELECT code, name FROM market_codes"):
            nm = str(name or "").strip()
            if len(nm) >= 2:
                name2code[nm] = str(code).zfill(6)[-6:]
        con.close()
    except Exception as e:
        print(f"[主线预警] 名称库读取失败: {str(e)[:80]}")
    if not name2code:
        try:
            from logic.stock_names import STOCK_CODES_DICT, load_stock_names
            d = STOCK_CODES_DICT
            if not d:
                d = load_stock_names()[1]
            for code, nm in (d or {}).items():
                nm = str(nm).strip()
                if len(nm) >= 2:
                    name2code[nm] = str(code).zfill(6)[-6:]
        except Exception as e:
            print(f"[主线预警] stock_names 回退失败: {str(e)[:80]}")
    _NAME_MAP_CACHE = name2code
    return name2code


def extract_related_stocks(news_rows, spot_df, sector: dict) -> list[dict]:
    """从新闻标题/摘要中识别个股名，补充实时行情；叠加领涨股。"""
    spot = _spot_index(spot_df)
    name2code = _load_name_map()

    text = " ".join((r.get("title", "") + " " + r.get("summary", ""))
                    for r in news_rows if not r.get("_is_fallback"))

    picked: dict[str, dict] = {}
    leader = sector.get("leader", "")
    if leader and leader in spot:
        picked[leader] = dict(spot[leader])

    for nm, code in name2code.items():
        if len(nm) < 3 or nm not in text:
            continue
        if nm in spot and nm not in picked:
            picked[nm] = dict(spot[nm])
        elif nm not in picked:
            # 无实时行情的股票不纳入（避免虚增逆势梯队）
            continue

    rows = list(picked.values())
    rows.sort(key=lambda x: x.get("pct", 0), reverse=True)
    return rows[:30]


# ═══════════════════════════════════════════════════════════════
# 角色 & 关系
# ═══════════════════════════════════════════════════════════════
def _roles(stocks: list[dict]) -> None:
    """就地写入 role 字段：龙头 / 涨停 / 中军 / 跟风 / 逆势"""
    for i, s in enumerate(stocks):
        pct = s.get("pct", 0) or 0
        if i == 0:
            s["role"] = "龙头"
        elif pct >= 9.5:
            s["role"] = "涨停"
        elif pct >= 5 and i < 6:
            s["role"] = "中军"
        elif pct > 0:
            s["role"] = "跟风"
        else:
            s["role"] = "逆势"


def _relation_text(sector: dict, stocks: list[dict]) -> str:
    if not stocks:
        return "暂无可识别的成分股（东财接口不可达且新闻未提及个股），可点「重新拉取」或查看东财板块页。"
    names = lambda rs: "、".join(f"{s['name']}({s['pct']:+.1f}%)" for s in rs)
    leaders = [s for s in stocks if s.get("role") == "龙头"]
    limit_up = [s for s in stocks if s.get("role") == "涨停"]
    mids = [s for s in stocks if s.get("role") == "中军"]
    followers = [s for s in stocks if s.get("role") == "跟风"]
    against = [s for s in stocks if s.get("role") == "逆势"]
    lines = []
    if leaders:
        lines.append(f"🥇 情绪标杆（龙头）：{names(leaders[:2])} — 最先涨停/领涨，决定板块高度")
    if limit_up:
        lines.append(f"🚀 涨停/前排：{len(limit_up)} 只（{names(limit_up[:6])}）")
    if mids:
        lines.append(f"💰 资金中军：{names(mids[:4])} — 大资金承接，决定板块持续性")
    if followers:
        lines.append(f"📈 跟风梯队：{len(followers)} 只（{names(followers[:6])}）")
    if against:
        lines.append(f"🔻 逆势/掉队：{len(against)} 只（{names(against[:4])}）")
    lines.append(f"🪢 共性：同属「{sector.get('name')}」主题，涨跌同源；"
                 f"龙头强则梯队跟随，龙头炸板则跟风股先退。")
    lines.append(f"📌 板块整体 {sector.get('pct', 0):+.2f}%，"
                 f"净流入 {sector.get('net', 0):+.1f} 亿，"
                 f"领涨 {sector.get('leader', '—')} {sector.get('leader_pct', 0):+.2f}%。")
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════
# 预警窗
# ═══════════════════════════════════════════════════════════════
def show_mainline_alert(app, parent, sector: dict, spot_df, threshold: float):
    """主线程调用：创建预警窗并异步加载新闻/个股/AI"""
    import tkinter as tk
    from tkinter import ttk
    from tkinter import scrolledtext
    import webbrowser

    root = getattr(app, "root", None) or parent.winfo_toplevel()
    try:
        parent_top = parent.winfo_toplevel()
    except Exception:
        parent_top = root

    win = tk.Toplevel(parent_top)
    win.title(f"🚨 主线异动预警 · {sector['type']} {sector['name']} "
              f"{sector['pct']:+.2f}%")
    win.geometry("1280x820")
    win.configure(bg="#0f1115")
    try:
        win.transient(parent_top)
    except Exception:
        pass

    C_UP, C_DN = "#EF5350", "#66BB6A"

    # ── Banner ──
    banner = tk.Frame(win, bg="#B71C1C", height=64)
    banner.pack(fill=tk.X)
    banner.pack_propagate(False)
    tk.Label(banner, text=f"🚨 {sector['type']}异动 · {sector['name']}",
             font=("", 16, "bold"), bg="#B71C1C", fg="#FFEBEE").pack(
        side=tk.LEFT, padx=16, pady=6)
    tk.Label(banner,
             text=f"{sector['pct']:+.2f}%   净流入 {sector.get('net', 0):+.2f} 亿   "
                  f"成分 {sector.get('count', 0)} 家   领涨 {sector.get('leader', '—')} "
                  f"{sector.get('leader_pct', 0):+.2f}%   阈值 {threshold:.1f}%",
             font=("", 12, "bold"), bg="#B71C1C", fg="#FFCDD2").pack(
        side=tk.LEFT, padx=8)
    ts_var = tk.StringVar(value=f"🕐 {datetime.datetime.now():%H:%M:%S}")
    tk.Label(banner, textvariable=ts_var, font=("", 10),
             bg="#B71C1C", fg="#FFCCBC").pack(side=tk.RIGHT, padx=14)

    # ── 主区 ──
    body = tk.Frame(win, bg="#0f1115")
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    pw = ttk.PanedWindow(body, orient=tk.HORIZONTAL)
    pw.pack(fill=tk.BOTH, expand=True)

    # 左：相关股票
    left = tk.Frame(pw, bg="#161a20")
    pw.add(left, weight=2)
    tk.Label(left, text="📊 板块相关股票（双击 → 日K）", font=("", 12, "bold"),
             bg="#161a20", fg="#FFD54F").pack(anchor="w", padx=8, pady=(6, 2))
    cols = ("code", "name", "pct", "net", "turn", "amt", "role")
    tree = ttk.Treeview(left, columns=cols, show="headings")
    for c, t, w, a in (("code", "代码", 70, "center"), ("name", "名称", 100, "w"),
                       ("pct", "涨幅%", 70, "center"), ("net", "净额", 80, "center"),
                       ("turn", "换手%", 65, "center"), ("amt", "成交额", 80, "center"),
                       ("role", "角色", 60, "center")):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor=a)
    tree.tag_configure("up", foreground=C_UP, font=("", 11, "bold"))
    tree.tag_configure("dn", foreground=C_DN, font=("", 11, "bold"))
    tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    rel = tk.Text(left, height=6, wrap="word", bg="#101820", fg="#B0BEC5",
                  font=("", 10), relief="flat", padx=8, pady=4)
    rel.pack(fill=tk.X, padx=8, pady=(0, 6))
    rel.insert("1.0", _relation_text(sector, []))
    rel.config(state=tk.DISABLED)

    # 右：新闻 + AI
    right = ttk.PanedWindow(pw, orient=tk.VERTICAL)
    pw.add(right, weight=3)

    news_frame = tk.Frame(right, bg="#161a20")
    right.add(news_frame, weight=1)
    tk.Label(news_frame, text="📰 相关新闻（双击标题打开）", font=("", 12, "bold"),
             bg="#161a20", fg="#4FC3F7").pack(anchor="w", padx=8, pady=(6, 2))
    news_tree = ttk.Treeview(news_frame, columns=("time", "title", "src"),
                             show="headings")
    for c, t, w, a in (("time", "时间", 105, "center"), ("title", "标题", 520, "w"),
                       ("src", "来源", 80, "center")):
        news_tree.heading(c, text=t)
        news_tree.column(c, width=w, anchor=a)
    news_tree.tag_configure("hi", foreground="#FFD54F", font=("", 11, "bold"))
    news_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    ai_frame = tk.Frame(right, bg="#161a20")
    right.add(ai_frame, weight=1)
    tk.Label(ai_frame, text="🧠 AI 逻辑推演 · 驱动与股票关系", font=("", 12, "bold"),
             bg="#161a20", fg="#CE93D8").pack(anchor="w", padx=8, pady=(4, 2))
    ai_txt = scrolledtext.ScrolledText(ai_frame, wrap="word", bg="#101820",
                                       fg="#E0E0E0", font=("", 11),
                                       relief="flat", padx=8, pady=6)
    ai_txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))
    ai_txt.tag_configure("h", foreground="#FFD54F", font=("", 11, "bold"))
    ai_txt.tag_configure("dim", foreground="#90A4AE", font=("", 9))
    ai_txt.insert("end", "⏳ 正在抓取新闻、关联个股并调用 AI 推演...\n", "dim")
    ai_txt.config(state=tk.DISABLED)

    # ── 底部状态/按钮 ──
    foot = tk.Frame(win, bg="#0f1115")
    foot.pack(fill=tk.X, padx=10, pady=(0, 8))
    status_var = tk.StringVar(value="🔎 正在拉取新闻与关联个股...")
    tk.Label(foot, textvariable=status_var, font=("", 10), bg="#0f1115",
             fg="#B0BEC5").pack(side=tk.LEFT)

    state = {"news": [], "stocks": [], "ai": "", "running": False}

    # 线程 → 主线程安全回调队列（Tkinter 非线程安全）
    ui_q: queue.Queue = queue.Queue()

    def post(fn):
        ui_q.put(fn)

    def _pump():
        if not win.winfo_exists():
            return
        try:
            while True:
                fn = ui_q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            win.after(120, _pump)
        except Exception:
            pass

    win.after(120, _pump)

    def _open_kline(event):
        sel = tree.selection()
        if not sel:
            return
        code, nm = tree.item(sel[0], "values")[:2]
        try:
            from ui.high_low_swing import _quick_open_daily_kline
            _quick_open_daily_kline(win, str(code), str(nm))
        except Exception:
            traceback.print_exc()

    tree.bind("<Double-Button-1>", _open_kline)

    def _open_news(event):
        sel = news_tree.selection()
        if not sel:
            return
        idx = news_tree.index(sel[0])
        if 0 <= idx < len(state["news"]):
            link = state["news"][idx].get("link", "")
            if link:
                webbrowser.open(link)

    news_tree.bind("<Double-Button-1>", _open_news)

    def _fill_stocks(stocks):
        tree.delete(*tree.get_children())
        _roles(stocks)
        for s in stocks:
            tag = "up" if s.get("pct", 0) >= 0 else "dn"
            tree.insert("", "end", values=(
                s.get("code", ""), s.get("name", ""),
                f"{s.get('pct', 0):+.2f}",
                s.get("net") if s.get("net") is not None else "—",
                f"{s.get('turnover', 0):.1f}",
                s.get("amount", "") or "—",
                s.get("role", ""),
            ), tags=(tag,))
        rel.config(state=tk.NORMAL)
        rel.delete("1.0", "end")
        rel.insert("1.0", _relation_text(sector, stocks))
        rel.config(state=tk.DISABLED)

    def _fill_news(rows):
        news_tree.delete(*news_tree.get_children())
        for r in rows:
            tag = ("hi",) if not r.get("_is_fallback") else ()
            news_tree.insert("", "end", values=(
                r.get("time", "")[-16:], r.get("title", "")[:90],
                r.get("source", "")), tags=tag)

    def _set_ai(text):
        ai_txt.config(state=tk.NORMAL)
        ai_txt.delete("1.0", "end")
        if text.startswith("🤖"):
            ai_txt.insert("end", text, "h")
        else:
            ai_txt.insert("end", text)
        ai_txt.config(state=tk.DISABLED)

    def _ai_prompt(news_rows, stocks):
        ntxt = "\n".join(f"- {r.get('title', '')}" for r in news_rows[:12]
                         if not r.get("_is_fallback"))
        stxt = "\n".join(f"- {s.get('name')}({s.get('code')}) {s.get('pct', 0):+.2f}% "
                         f"净额{s.get('net') or '—'} 换手{s.get('turnover', 0):.1f}%"
                         for s in stocks[:15])
        return (
            f"你是严谨的A股主线研究员。以下是今日盘中实时异动数据（数据来源：同花顺资金流）：\n"
            f"板块类型：{sector['type']}\n板块名称：{sector['name']}\n"
            f"板块整体涨幅：{sector['pct']:+.2f}%\n"
            f"净流入：{sector.get('net', 0):+.2f} 亿元\n"
            f"成分股数：{sector.get('count', 0)}\n"
            f"领涨股：{sector.get('leader', '—')} {sector.get('leader_pct', 0):+.2f}%\n\n"
            f"相关个股（按涨幅）：\n{stxt or '（暂无）'}\n\n"
            f"相关新闻标题：\n{ntxt or '（未匹配到新闻）'}\n\n"
            f"请只基于以上数据输出四段，纯文本、不要Markdown、总字数500字以内：\n"
            f"1) 驱动逻辑：今天该板块上涨的核心原因（政策/产业事件/主题归属，如华为系、AI算力等）；\n"
            f"2) 股票关系：谁是龙头、谁是中军、谁在跟风，细分方向及上下游/同主题关联；\n"
            f"3) 持续性：资金与梯队结构看，行情可能延续还是分歧，给出观察条件；\n"
            f"4) 风险：明天最需要警惕的信号。\n"
            f"数据不足的地方明确说“数据不足”，不要编造具体数字。"
        )

    def _worker():
        if state["running"]:
            return
        state["running"] = True
        try:
            keywords = _news_keywords(sector)

            def _status(msg):
                post(lambda: status_var.set(msg))

            _status("🔎 抓取多源新闻...(东财/新浪/央视/百度 + 本地库)")
            news = collect_news(keywords)

            stocks = fetch_concept_members(sector["name"], sector["type"])
            if not stocks:
                stocks = extract_related_stocks(news, spot_df, sector)
            else:
                _roles(stocks)

            state["news"], state["stocks"] = news, stocks
            post(lambda: _fill_news(news))
            post(lambda: _fill_stocks(stocks))
            post(lambda: status_var.set(
                f"✅ 新闻 {len(news)} 条 · 关联个股 {len(stocks)} 只 · 正在调用 AI 推演..."))

            prompt = _ai_prompt(news, stocks)
            try:
                ai = app.call_ai_model(
                    prompt,
                    system_prompt="你是严谨的A股主线研究员，只基于给定数据分析，不编造数据。",
                    max_tokens=1000,
                )
            except Exception as e:
                ai = f"❌ AI 调用失败: {e}"

            ai = (ai or "").strip()
            if not ai or ai.startswith("错误") or "未配置" in ai:
                ai = "🤖 AI 暂不可用（未配置或代理未启动），请查看上方板块数据、新闻与个股关系。\n\n" + ai
            state["ai"] = ai
            post(lambda: _set_ai(ai))
            post(lambda: status_var.set(
                f"✅ 完成 · 新闻 {len(news)} 条 · 关联个股 {len(stocks)} 只 · "
                f"{datetime.datetime.now():%H:%M:%S}"))
        except Exception as e:
            traceback.print_exc()
            post(lambda: status_var.set(f"❌ 加载失败: {e}"))
        finally:
            state["running"] = False

    def _refresh():
        _set_ai("⏳ 正在刷新新闻、个股与 AI 推演...")
        threading.Thread(target=_worker, daemon=True).start()

    tk.Button(foot, text="🔄 重新拉取", bg="#1565C0", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, padx=10,
              command=_refresh).pack(side=tk.RIGHT, padx=4)
    tk.Button(foot, text="关闭", bg="#455A64", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, padx=14,
              command=win.destroy).pack(side=tk.RIGHT, padx=4)

    try:
        win.lift()
        win.focus_force()
    except Exception:
        pass

    threading.Thread(target=_worker, daemon=True).start()
    return win


# ═══════════════════════════════════════════════════════════════
# 触发入口
# ═══════════════════════════════════════════════════════════════
def maybe_alert_mainlines(app, parent, enabled_var=None,
                          threshold: float = _THRESHOLD_DEFAULT,
                          force: bool = False) -> None:
    """主线程调用：判断是否有 >threshold 的板块需要弹窗。

    enabled_var: tk.BooleanVar（主线程读取）
    force: 忽略冷却（调试/手动触发）
    """
    try:
        if enabled_var is not None and not bool(enabled_var.get()):
            return
    except Exception:
        pass

    result_q: queue.Queue = queue.Queue()

    def _worker():
        try:
            flows = fetch_sector_flows()
            cand = [f for f in (flows or [])
                    if f["pct"] >= threshold
                    and not any(b in f["name"] for b in _BLACKLIST)]
            if not cand:
                result_q.put(None)
                return
            cand.sort(key=lambda x: x["pct"], reverse=True)

            now = time.time()
            pick = None
            with _STATE_LOCK:
                # 全局冷却：避免 5 分钟扫描时连续弹多个板块
                if not force and (now - _LAST_ANY_ALERT[0]) < _GLOBAL_COOLDOWN_SEC:
                    result_q.put(None)
                    return
                for f in cand:
                    key = _family_key(f["name"])
                    last = _LAST_ALERT.get(key, 0)
                    if force or (now - last) >= _COOLDOWN_SEC:
                        pick = f
                        _LAST_ALERT[key] = now
                        _LAST_ANY_ALERT[0] = now
                        break
            if pick is None:
                print(f"[主线预警] {len(cand)} 个板块超阈值，均在冷却期内")
                result_q.put(None)
                return

            print(f"[主线预警] 🚨 触发: {pick['type']} {pick['name']} "
                  f"{pick['pct']:+.2f}% → 弹窗")
            result_q.put((pick, fetch_individual_spot()))
        except Exception:
            traceback.print_exc()
            result_q.put(None)

    def _poll():
        """主线程轮询结果 → 在主线程创建 Toplevel"""
        try:
            if not parent.winfo_exists():
                return
        except Exception:
            return
        try:
            item = result_q.get_nowait()
        except queue.Empty:
            parent.after(150, _poll)
            return
        if not item:
            return
        pick, spot_df = item
        try:
            show_mainline_alert(app, parent, pick, spot_df, threshold)
        except Exception:
            traceback.print_exc()

    parent.after(150, _poll)
    threading.Thread(target=_worker, daemon=True).start()