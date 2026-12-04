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


def _in_trading_hours(now=None) -> bool:
    """A 股连续竞价时段：工作日 9:30-11:30、13:00-15:00。

    暴涨/暴跌预警只在交易时段内有效；收盘后、午间休市、周末不弹窗，
    也不发起网络请求（force=True 用于手动调试，不受此限制）。
    """
    now = now or datetime.datetime.now()
    if now.weekday() >= 5:            # 周六/周日
        return False
    hm = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= hm <= 11 * 60 + 30) or (13 * 60 <= hm <= 15 * 60)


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
                "price": _to_float(r.get("最新价")),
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
            "price": _to_float(r.get("最新价")),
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
# 大盘环境 & 当日买点
# ═══════════════════════════════════════════════════════════════
def fetch_index_snapshot() -> list[dict]:
    """上证 / 深成 / 创业板 / 科创50 实时涨跌幅（新浪，失败回退 akshare）。"""
    out = []
    try:
        import requests
        r = requests.get(
            "https://hq.sinajs.cn/list=s_sh000001,s_sz399001,s_sz399006,s_sh000688",
            headers={"Referer": "https://finance.sina.com.cn",
                     "User-Agent": "Mozilla/5.0"},
            timeout=5)
        for line in (r.text or "").splitlines():
            if '="' not in line:
                continue
            payload = line.split('="', 1)[1].rsplit('"', 1)[0]
            p = payload.split(",")
            if len(p) >= 4 and p[0]:
                out.append({"name": p[0], "price": _to_float(p[1]),
                            "pct": _to_float(p[3])})
    except Exception as e:
        print(f"[主线预警] 指数快照失败: {str(e)[:80]}")
    if out:
        return out
    # 不走 akshare 兜底：其分页拉取 17 页会阻塞 20s+，直接返回空，
    # 大盘环境仍可用涨跌家数与上证形态（fetch_kline）判断。
    print("[主线预警] 指数快照为空，跳过（大盘宽度仍可用）")
    return []


def _index_kline_sina(days: int = 120):
    """上证指数日K（新浪单请求，避免 akshare 指数代码映射分页 17 页的冷启动慢）"""
    try:
        import requests
        import pandas as pd
        r = requests.get(
            "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "CN_MarketData.getKLineData",
            params={"symbol": "sh000001", "scale": "240", "ma": "no",
                    "datalen": str(days)},
            headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        data = r.json()
        if not data:
            return None
        df = pd.DataFrame(data).rename(columns={"day": "date"})
        for col in ("open", "high", "low", "close", "volume"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        return df if len(df) > 25 else None
    except Exception as e:
        print(f"[主线预警] 新浪指数K线失败: {str(e)[:60]}")
        return None


def build_market_context(spot_df) -> dict:
    """汇总指数涨跌、涨跌家数、涨停数、上证形态与支撑压力。"""
    ctx = {"quotes": fetch_index_snapshot(), "up": None, "down": None,
           "limit_up": None, "limit_down": None, "median": None,
           "trend": "", "ma20": None, "support": None, "resistance": None}
    # 市场宽度（同花顺个股资金流自带全A涨跌幅）
    try:
        if spot_df is not None and len(spot_df) > 0 and "涨跌幅" in spot_df.columns:
            pcts = [_to_float(v) for v in spot_df["涨跌幅"].tolist()]
            pcts = [p for p in pcts if -30 < p < 30]
            if pcts:
                import statistics
                ctx["up"] = sum(1 for p in pcts if p > 0)
                ctx["down"] = sum(1 for p in pcts if p < 0)
                ctx["limit_up"] = sum(1 for p in pcts if p >= 9.5)
                ctx["limit_down"] = sum(1 for p in pcts if p <= -9.5)
                ctx["median"] = statistics.median(pcts)
    except Exception:
        pass
    # 上证形态（新浪单请求，速度稳定）
    try:
        df = _index_kline_sina(120)
        if df is not None and len(df) > 25:
            c = df["close"]
            last = float(c.iloc[-1])
            ma5 = float(c.rolling(5).mean().iloc[-1])
            ma10 = float(c.rolling(10).mean().iloc[-1])
            ma20 = float(c.rolling(20).mean().iloc[-1])
            ctx["ma20"] = ma20
            ctx["support"] = float(df["low"].tail(20).min())
            ctx["resistance"] = float(df["high"].tail(20).max())
            if last > ma5 > ma10 > ma20:
                ctx["trend"] = "强势多头"
            elif last > ma20 and ma5 >= ma10:
                ctx["trend"] = "偏多震荡"
            elif last < ma20:
                ctx["trend"] = "弱势/破位"
            else:
                ctx["trend"] = "震荡整理"
    except Exception as e:
        print(f"[主线预警] 指数形态失败: {str(e)[:80]}")
    return ctx


def market_context_text(ctx: dict) -> str:
    parts = []
    q = " | ".join(f"{x['name']} {x['pct']:+.2f}%"
                   for x in (ctx.get("quotes") or []))
    if q:
        parts.append(q)
    if ctx.get("up") is not None:
        parts.append(f"涨跌 {ctx['up']}/{ctx['down']}")
        parts.append(f"涨停 {ctx.get('limit_up', 0)} / 跌停 {ctx.get('limit_down', 0)}")
        if ctx.get("median") is not None:
            parts.append(f"中位 {ctx['median']:+.2f}%")
    if ctx.get("trend"):
        s = f"上证形态 {ctx['trend']}"
        if ctx.get("ma20"):
            s += f"（MA20 {ctx['ma20']:.0f}"
            if ctx.get("support"):
                s += f"，20日支撑 {ctx['support']:.0f}"
            if ctx.get("resistance"):
                s += f"，压力 {ctx['resistance']:.0f}"
            s += "）"
        parts.append(s)
    return " · ".join(parts) if parts else "大盘环境数据不足"


def build_trade_plans(sector: dict, stocks: list[dict], limit: int = 6) -> list[dict]:
    """按角色 + 日K均线/ATR，给出当日买点区间、止损、目标与触发条件。"""
    if not stocks:
        return []
    order = {"龙头": 0, "涨停": 1, "中军": 2, "跟风": 3, "逆势": 9}
    cands = [s for s in stocks if (s.get("pct") or 0) > 0]
    cands.sort(key=lambda s: (order.get(s.get("role", ""), 5),
                              -(s.get("pct") or 0)))
    cands = cands[:limit + 4]
    if not cands:
        return []

    def one(s):
        try:
            try:
                from ui.tab_index_pattern import fetch_kline
            except Exception:
                from src.ui.tab_index_pattern import fetch_kline
            df = fetch_kline(s["code"], "stock", days=120)
            if df is None or len(df) < 25:
                return None
            c = df["close"]
            close = float(s.get("price") or c.iloc[-1])
            ma5 = float(c.rolling(5).mean().iloc[-1])
            ma10 = float(c.rolling(10).mean().iloc[-1])
            atr = float((df["high"] - df["low"]).tail(14).mean()) or close * 0.03
            high20 = float(df["high"].tail(20).max())
            pct = float(s.get("pct") or 0)
            role = s.get("role", "")
            if pct >= 9.5:
                lo = max(ma5 * 0.995, close * 0.93)
                hi = max(lo * 1.015, ma5 * 1.015)
                trigger = "涨停不追高：炸板回封，或回踩5日线企稳"
            elif pct >= 4:
                if close >= ma5:
                    lo = max(ma5, close * 0.965)
                    hi = max(lo * 1.015, close * 0.995)
                    trigger = "分时回踩均价/5日线不破，板块维持强势"
                else:
                    lo = close * 0.975
                    hi = close * 0.995
                    trigger = "先看能否站上5日线；回踩不破再低吸"
            else:
                if close >= ma10:
                    lo = max(ma10, close * 0.955)
                    hi = max(lo * 1.015, close * 0.985)
                    trigger = "放量站上5日线再介入，板块不退潮"
                else:
                    lo = close * 0.96
                    hi = close * 0.985
                    trigger = "弱势反抽，站稳10日线再考虑"
            hi = max(hi, lo * 1.015)
            stop = min(ma10, lo * 0.97)
            if stop >= lo:
                stop = lo * 0.97
            target = max(high20, close + 1.5 * atr)
            return {
                "code": s["code"], "name": s["name"], "role": role,
                "pct": pct, "buy_low": lo, "buy_high": hi,
                "stop": stop, "target": target, "trigger": trigger,
                "ma5": ma5, "ma10": ma10,
            }
        except Exception:
            return None

    import time as _t
    out = []
    # 注意：akshare 内部含 JS 引擎，多线程并发易触发原生崩溃 → 串行拉取
    deadline = _t.time() + 15
    for s in cands:
        if _t.time() > deadline:
            break
        try:
            r = one(s)
        except Exception:
            r = None
        if r:
            out.append(r)
    out.sort(key=lambda r: (order.get(r["role"], 5), -r["pct"]))
    return out[:limit]


def plan_text(plans: list[dict], ctx: dict | None = None) -> str:
    if not plans:
        return "⚠️ 暂无可计算买点的个股（日K数据不足或板块内无上涨股）。"
    lines = []
    if ctx and ctx.get("trend") == "弱势/破位":
        lines.append("⚠️ 大盘弱势/破位：只做低吸，不追高，仓位减半。")
    elif ctx and ctx.get("trend") == "偏多震荡":
        lines.append("🌤️ 大盘偏多震荡：优先回踩买点，避免追涨。")
    for i, p in enumerate(plans, 1):
        lines.append(
            f"{i}) {p['name']}({p['code']}) {p['role']} {p['pct']:+.2f}%\n"
            f"   买入 {p['buy_low']:.2f}~{p['buy_high']:.2f}  "
            f"止损 {p['stop']:.2f}  目标 {p['target']:.2f}\n"
            f"   条件：{p['trigger']}")
    lines.append("⚠️ 仅为量化规则推导，不构成投资建议；跌破止损坚决离场。")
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

    # ── 🌡️ 大盘环境（指数形态 + 见盘宽度）──
    ctx_bar = tk.Frame(win, bg="#1A237E", height=34)
    ctx_bar.pack(fill=tk.X)
    ctx_bar.pack_propagate(False)
    ctx_var = tk.StringVar(
        value="🌡️ 大盘环境加载中（指数形态 + 涨跌家数 + 涨停数）...")
    tk.Label(ctx_bar, textvariable=ctx_var, font=("", 11, "bold"),
             bg="#1A237E", fg="#E3F2FD").pack(side=tk.LEFT, padx=14, pady=5)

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

    # 🎯 机会股票 · 当日买入点（规则量化）
    tk.Label(left, text="🎯 机会股票 · 当日买入点（量化规则）",
             font=("", 12, "bold"), bg="#161a20", fg="#81C784").pack(
        anchor="w", padx=8, pady=(2, 2))
    plan_box = tk.Frame(left, bg="#161a20")
    plan_box.pack(fill=tk.X, padx=8, pady=(0, 6))
    plan_txt = tk.Text(plan_box, height=9, wrap="word", bg="#0E1A14",
                       fg="#C8E6C9", font=("", 10), relief="flat",
                       padx=8, pady=4)
    plan_vsb = ttk.Scrollbar(plan_box, orient="vertical",
                             command=plan_txt.yview)
    plan_txt.configure(yscrollcommand=plan_vsb.set)
    plan_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    plan_vsb.pack(side=tk.RIGHT, fill=tk.Y)
    plan_txt.insert("1.0", "⏳ 计算机会股票与当日买点...")
    plan_txt.tag_configure("name", foreground="#FFD54F",
                           font=("", 11, "bold"))
    plan_txt.tag_configure("buy", foreground="#81C784",
                           font=("", 10, "bold"))
    plan_txt.tag_configure("stop", foreground="#EF9A9A")
    plan_txt.tag_configure("warn", foreground="#FFB74D")
    plan_txt.tag_configure("dim", foreground="#90A4AE", font=("", 9))
    plan_txt.config(state=tk.DISABLED)

    # 右：新闻 + AI
    right = ttk.PanedWindow(pw, orient=tk.VERTICAL)
    pw.add(right, weight=3)

    news_frame = tk.Frame(right, bg="#161a20")
    right.add(news_frame, weight=1)
    tk.Label(news_frame, text="📰 相关新闻（双击标题打开）", font=("", 12, "bold"),
             bg="#161a20", fg="#4FC3F7").pack(anchor="w", padx=8, pady=(6, 2))
    news_tree = ttk.Treeview(news_frame, columns=("time", "title", "score", "src"),
                             show="headings")
    for c, t, w, a in (("time", "时间", 100, "center"), ("title", "标题", 440, "w"),
                       ("score", "影响分", 70, "center"),
                       ("src", "来源", 80, "center")):
        news_tree.heading(c, text=t)
        news_tree.column(c, width=w, anchor=a)
    news_tree.tag_configure("hi", foreground="#FFD54F", font=("", 11, "bold"))
    news_tree.tag_configure("pos", foreground="#FF5252", font=("", 11, "bold"))
    news_tree.tag_configure("neg", foreground="#69F0AE", font=("", 11, "bold"))
    news_tree.tag_configure("bigpos", foreground="#FF1744", font=("", 13, "bold"))
    news_tree.tag_configure("bigneg", foreground="#00C853", font=("", 13, "bold"))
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

    def _fill_ctx(ctx):
        try:
            ctx_var.set("🌡️ " + market_context_text(ctx))
        except Exception:
            ctx_var.set("🌡️ 大盘环境数据不足")

    def _fill_plans(plans, ctx):
        plan_txt.config(state=tk.NORMAL)
        plan_txt.delete("1.0", "end")
        if ctx and ctx.get("trend") == "弱势/破位":
            plan_txt.insert("end", "⚠️ 大盘弱势/破位：只做低吸，不追高，仓位减半。\n\n",
                            "warn")
        elif ctx and ctx.get("trend") == "偏多震荡":
            plan_txt.insert("end", "🌤️ 大盘偏多震荡：优先回踩买点，避免追涨。\n\n",
                            "warn")
        if not plans:
            plan_txt.insert("end", "⚠️ 暂无可计算买点的个股（日K不足或板块内无上涨股）。\n",
                            "warn")
        for i, p in enumerate(plans, 1):
            plan_txt.insert(
                "end", f"{i}) {p['name']}({p['code']}) {p['role']} "
                       f"{p['pct']:+.2f}%\n", "name")
            plan_txt.insert(
                "end", f"   买入 {p['buy_low']:.2f}~{p['buy_high']:.2f}   ", "buy")
            plan_txt.insert("end", f"止损 {p['stop']:.2f}   ", "stop")
            plan_txt.insert("end", f"目标 {p['target']:.2f}\n")
            plan_txt.insert("end", f"   条件：{p['trigger']}\n", "dim")
        plan_txt.insert("end",
                        "\n⚠️ 仅为量化规则推导，不构成投资建议；跌破止损坚决离场。\n",
                        "warn")
        plan_txt.config(state=tk.DISABLED)

    def _fill_news(rows):
        news_tree.delete(*news_tree.get_children())
        smap = {}
        try:
            smap = _load_name_map() or {}
        except Exception:
            smap = {}
        for r in rows:
            sc = None
            if not r.get("_is_fallback"):
                try:
                    sc = _score_news_item(r, [sector], smap)
                except Exception:
                    sc = None
            score_txt = f"{sc['score']:+d}" if sc else "—"
            if sc and sc["score"] >= 60:
                tag = ("bigpos",)
            elif sc and sc["score"] <= -60:
                tag = ("bigneg",)
            elif sc and sc["score"] >= 30:
                tag = ("pos",)
            elif sc and sc["score"] <= -30:
                tag = ("neg",)
            elif not r.get("_is_fallback"):
                tag = ("hi",)
            else:
                tag = ()
            news_tree.insert("", "end", values=(
                r.get("time", "")[-16:], r.get("title", "")[:90],
                score_txt, r.get("source", "")), tags=tag)

    def _set_ai(text):
        ai_txt.config(state=tk.NORMAL)
        ai_txt.delete("1.0", "end")
        if text.startswith("🤖"):
            ai_txt.insert("end", text, "h")
        else:
            ai_txt.insert("end", text)
        ai_txt.config(state=tk.DISABLED)

    def _ai_prompt(news_rows, stocks, ctx=None, plans=None):
        ntxt = "\n".join(f"- {r.get('title', '')}" for r in news_rows[:12]
                         if not r.get("_is_fallback"))
        stxt = "\n".join(f"- {s.get('name')}({s.get('code')}) {s.get('pct', 0):+.2f}% "
                         f"净额{s.get('net') or '—'} 换手{s.get('turnover', 0):.1f}%"
                         for s in stocks[:15])
        ctx_text = market_context_text(ctx) if ctx else "（缺失）"
        ptext = plan_text(plans or [], ctx)
        return (
            f"你是严谨的A股主线研究员。以下是今日盘中实时异动数据（数据来源：同花顺资金流）：\n"
            f"板块类型：{sector['type']}\n板块名称：{sector['name']}\n"
            f"板块整体涨幅：{sector['pct']:+.2f}%\n"
            f"净流入：{sector.get('net', 0):+.2f} 亿元\n"
            f"成分股数：{sector.get('count', 0)}\n"
            f"领涨股：{sector.get('leader', '—')} {sector.get('leader_pct', 0):+.2f}%\n\n"
            f"当前大盘环境（指数形态 + 涨跌家数 + 涨停数）：\n{ctx_text}\n\n"
            f"相关个股（按涨幅）：\n{stxt or '（暂无）'}\n\n"
            f"量化规则给出的机会股票与当日买点：\n{ptext}\n\n"
            f"相关新闻标题：\n{ntxt or '（未匹配到新闻）'}\n\n"
            f"请只基于以上数据输出四段，纯文本、不要Markdown、总字数700字以内：\n"
            f"1) 大盘环境：结合指数形态、涨跌家数与涨停数，判断今天适合进攻还是防守，"
            f"以及对该板块持续性的影响；\n"
            f"2) 驱动逻辑：今天该板块上涨的核心原因（政策/产业事件/主题归属，如华为系、AI算力等）；\n"
            f"3) 机会股票与当日买点：从上面个股中挑出1-3只最值得关注的，说明优先顺序、"
            f"买入区间与触发条件（直接引用给出的价位，不要编造具体数字）；\n"
            f"4) 风险：明天最需要警惕的信号。\n"
            f"数据不足的地方明确说“数据不足”，不要编造。"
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

            _status("🌡️ 获取大盘环境（指数形态 + 涨跌家数）...")
            ctx = build_market_context(spot_df)
            post(lambda: _fill_ctx(ctx))

            _status("🎯 计算机会股票与当日买入点...")
            _roles(stocks)
            plans = build_trade_plans(sector, stocks)
            post(lambda: _fill_plans(plans, ctx))
            post(lambda: status_var.set(
                f"✅ 新闻 {len(news)} 条 · 个股 {len(stocks)} 只 · "
                f"买点 {len(plans)} 只 · 正在调用 AI 推演..."))

            prompt = _ai_prompt(news, stocks, ctx, plans)
            try:
                ai = app.call_ai_model(
                    prompt,
                    system_prompt="你是严谨的A股主线研究员，只基于给定数据分析，不编造数据。",
                    max_tokens=1400,
                )
            except Exception as e:
                ai = f"❌ AI 调用失败: {e}"

            ai = (ai or "").strip()
            if not ai or ai.startswith("错误") or "未配置" in ai:
                ai = "🤖 AI 暂不可用（未配置或代理未启动），请查看上方板块数据、新闻与个股关系。\n\n" + ai
            state["ai"] = ai
            post(lambda: _set_ai(ai))

            # 📜 预警弹窗数据入库（独立于 15 分钟检查，可历史调用）
            try:
                from ui.market_anomaly import save_alert_record
                save_alert_record({
                    "category": "popup",
                    "sector_type": sector["type"],
                    "sector_name": sector["name"],
                    "pct": sector["pct"],
                    "net": sector.get("net", 0),
                    "leader": sector.get("leader", ""),
                    "leader_pct": sector.get("leader_pct", 0),
                    "stocks": [
                        {"code": s.get("code"), "name": s.get("name"),
                         "pct": s.get("pct"), "role": s.get("role")}
                        for s in stocks[:30]],
                    "news": [
                        {"time": n.get("time"), "title": n.get("title"),
                         "link": n.get("link"), "source": n.get("source")}
                        for n in news[:20]],
                    "plans": plans,
                    "ai_text": ai,
                    "market_ctx": market_context_text(ctx),
                })
            except Exception as _e_save:
                print(f"[预警] 弹窗数据入库失败: {_e_save}", flush=True)

            post(lambda: status_var.set(
                f"✅ 完成 · 新闻 {len(news)} 条 · 个股 {len(stocks)} 只 · "
                f"当日买点 {len(plans)} 只 · {datetime.datetime.now():%H:%M:%S}"))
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

    # 🕘 暴涨预警仅在交易时段有效
    if not force and not _in_trading_hours():
        print(f"[主线预警] 非交易时段（{datetime.datetime.now():%H:%M}），跳过")
        return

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


# ═══════════════════════════════════════════════════════════════
# 💥 暴跌预警（板块 ≤ -3% 或 红盘个股 < 1500）
# ═══════════════════════════════════════════════════════════════
_CRASH_COOLDOWN_SEC = 20 * 60
_LAST_CRASH_ALERT = [0.0]


def _crash_advice(breadth: dict, drops: list[dict], threshold: float) -> str:
    red = breadth.get("up")
    dn = breadth.get("down")
    ld = breadth.get("limit_down")
    lines = []
    if red is not None and red < 1500:
        lines.append(f"【市场状态】红盘 {red} 家 < 1500 → 暴跌市场，普跌格局。")
        if red < 1000:
            lines.append("【仓位】极端普跌：总仓位降至 1 成以下或空仓，保留现金。")
        else:
            lines.append("【仓位】总仓位降至 3 成以下，禁止加仓与抄底。")
    else:
        lines.append(f"【市场状态】红盘 {red if red is not None else '—'} 家，"
                     f"指数层面未达普跌，但板块出现暴跌。")
        lines.append("【仓位】回避跌幅榜板块，其余持仓按 5 日线纪律执行。")
    lines.append(
        "【个股纪律】\n"
        "1. 持仓跌破 5 日线 → 减仓一半；跌破 10 日线或亏损达 -5% → 清仓。\n"
        "2. 位于跌幅榜板块的持仓：反抽即减，不补仓、不摊低成本。\n"
        "3. 不接飞刀：等指数站回 5 日线、红盘回升至 2500 家以上再考虑。")
    lines.append(
        "【观察】14:30 后是否放量修复；宽基 ETF 是否护盘；跌停家数是否继续扩大。")
    if drops:
        names = "、".join(f"{d['name']}({d['pct']:+.2f}%)" for d in drops[:5])
        lines.append(f"\n【暴跌板块】{names}")
    return "\n".join(lines)


def _historical_fade_stats(days: int = 300):
    """近 N 日「高开≥0.3%、盘中冲高≥1%、收盘低于开盘」的冲高回落日统计。"""
    try:
        df = _index_kline_sina(days)
        if df is None or len(df) < 60:
            return None
        df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
        prev = df["close"].shift(1)
        op = (df["open"] / prev - 1) * 100
        hp = (df["high"] / prev - 1) * 100
        cp = (df["close"] / prev - 1) * 100
        mask = (op >= 0.3) & (hp >= 1.0) & (df["close"] < df["open"])
        n = int(mask.sum())
        if n == 0:
            return None
        sim_close = cp[mask]
        down = int((sim_close < 0).sum())
        nxt = cp.shift(-1)[mask].dropna()
        return {
            "n": n,
            "down": down,
            "down_ratio": down / n * 100,
            "avg": float(sim_close.mean()),
            "worst": float(sim_close.min()),
            "next_avg": float(nxt.mean()) if len(nxt) else 0.0,
        }
    except Exception as e:
        print(f"[暴跌预警] 历史类比失败: {e}", flush=True)
        return None


_NEWS_NEG = {
    "不及预期": 25, "低于预期": 25, "不及目标": 25, "低于目标": 22,
    "未达目标": 22, "未达预期": 22, "未达": 18, "营收不及": 20,
    "跳水": 20, "暴跌": 20, "大跌": 12, "下跌": 6, "跌超": 8,
    "下调": 12, "减持": 12, "亏损": 15, "爆雷": 25, "违约": 25,
    "制裁": 25, "关税": 15, "冲突": 12, "衰退": 20, "砍单": 20,
    "降价": 12, "库存": 8, "裁员": 12, "暂停": 12, "终止": 15,
    "调查": 15, "退市": 25, "警告": 8, "低迷": 10, "侧车": 12,
}
_NEWS_POS = {
    "超预期": 25, "上调": 15, "增长": 8, "突破": 12, "中标": 18,
    "订单": 12, "涨价": 15, "扩产": 10, "政策支持": 18, "补贴": 12,
    "降息": 15, "降准": 15, "回购": 12, "增持": 12, "利好": 15,
    "创新高": 12, "复苏": 12, "扭亏": 15, "预增": 15,
}


def _score_news_item(item, sectors, name_map=None):
    """规则化新闻影响评分：-100（重大负面）~ +100（重大正面）。"""
    text = (item.get("title") or "") + " " + (item.get("summary") or "")
    score = 0
    hits = []
    for w, v in _NEWS_NEG.items():
        if w in text:
            score -= v
            hits.append(f"-{w}")
    for w, v in _NEWS_POS.items():
        if w in text:
            score += v
            hits.append(f"+{w}")

    matched_sectors = []
    for s in (sectors or []):
        nm = s.get("name", "")
        if nm and nm in text:
            matched_sectors.append(nm)
            score -= 12          # 新闻直接点名下跌板块
        elif len(nm) >= 4 and nm[:2] in text:
            matched_sectors.append(nm)
            score -= 6
    matched_sectors = list(dict.fromkeys(matched_sectors))[:5]

    matched_stocks = []
    for s in (sectors or []):
        ld = s.get("leader")
        if ld and ld in text:
            matched_stocks.append(ld)
    if name_map:
        import re
        for code in set(re.findall(r"\b\d{6}\b", text)):
            nm = name_map.get(code)
            if nm:
                matched_stocks.append(nm)
    matched_stocks = list(dict.fromkeys(matched_stocks))[:8]
    if matched_stocks:
        score -= 4 * min(len(matched_stocks), 3)

    score = int(max(-100, min(100, score)))
    if score <= -10:
        direction = "负面"
    elif score >= 10:
        direction = "正面"
    else:
        direction = "中性"
    level = "高" if abs(score) >= 60 else ("中" if abs(score) >= 30 else "低")

    logic_parts = []
    if hits:
        logic_parts.append("关键词 " + "、".join(hits[:6]))
    if matched_sectors:
        logic_parts.append("命中板块 " + "、".join(matched_sectors))
    if matched_stocks:
        logic_parts.append("命中个股 " + "、".join(matched_stocks[:5]))
    logic = "；".join(logic_parts) or "未命中明确多空关键词"

    return {
        "title": item.get("title", ""),
        "time": item.get("time", ""),
        "source": item.get("source", ""),
        "link": item.get("link", ""),
        "score": score, "direction": direction, "level": level,
        "sectors": matched_sectors, "stocks": matched_stocks,
        "logic": logic,
    }


def _news_tag(score):
    if score >= 60:
        return "big_pos"
    if score <= -60:
        return "big_neg"
    if score >= 30:
        return "mid_pos"
    if score <= -30:
        return "mid_neg"
    return "normal"


def _operation_base_text(profile, breadth, drops, hist=None) -> str:
    lines = []
    if profile:
        lines.append(
            f"【今日走势】开盘 {profile.get('open', 0):.2f}"
            f"（{profile.get('open_pct', 0):+.2f}%），"
            f"最高 {profile.get('high', 0):.2f}"
            f"（{profile.get('high_pct', 0):+.2f}%，"
            f"{profile.get('high_slot', '—')}），"
            f"最新 {profile.get('last', 0):.2f}"
            f"（{profile.get('last_pct', 0):+.2f}%）")
    else:
        lines.append("【今日走势】分时数据不足。")

    rows = (profile or {}).get("rows") or []
    open_p = (profile or {}).get("open") or 0
    prev = (profile or {}).get("prev_close") or 0
    first_open = next((r["slot"] for r in rows
                       if open_p and r["close"] < open_p), "")
    first_prev = next((r["slot"] for r in rows
                       if prev and r["close"] < prev), "")
    lines.append("")
    lines.append("【今天已触发的信号】")
    if profile and profile.get("high_slot"):
        lines.append(f"• {profile['high_slot']} 冲高至 {profile.get('high', 0):.2f}"
                     f"（{profile.get('high_pct', 0):+.2f}%）")
    if first_open:
        lines.append(f"• {first_open} 跌破开盘价 {open_p:.2f}"
                     f" → 按规则应减仓 1/3~1/2")
    if first_prev:
        lines.append(f"• {first_prev} 跌破昨收 {prev:.2f}"
                     f" → 按规则应清仓或仅留 1 成底仓")
    if not first_open and not first_prev:
        lines.append("• 目前仍站在开盘价/昨收之上，尚未触发清仓信号")

    lines.append("")
    lines.append("【穿透式操作规则（下次照做）】")
    lines.append("1. 09:45-10:00：冲高≥+0.8% 但量能未放大、10:00 未站稳 → 减仓 1/3")
    lines.append("2. 10:30：跌破开盘价 → 再减 1/3（累计 2/3）")
    lines.append("3. 11:00-11:30：跌破昨收 → 清仓或仅留 1 成底仓")
    lines.append("4. 13:30-14:00：反抽不过分时均价线 → 剩余仓位清掉")
    lines.append("5. 14:30-14:50：仍未收回昨收 → 不留隔夜")
    lines.append("6. 任何时点：持仓跌破 5 日线 → 先减半；跌破 10 日线 → 清仓")

    lines.append("")
    if hist:
        lines.append("【历史类比】近 300 个交易日「高开≥0.3%、冲高≥1%、"
                     "收盘低于开盘」的冲高回落日：")
        lines.append(f"• 共 {hist['n']} 天，其中 {hist['down']} 天收跌"
                     f"（{hist['down_ratio']:.0f}%），平均收盘 {hist['avg']:+.2f}%，"
                     f"最差 {hist['worst']:+.2f}%")
        lines.append(f"• 次日平均 {hist['next_avg']:+.2f}%")
        lines.append("结论：冲高回落日不宜恋战，跌破开盘价即减仓是纪律性选择。")
    else:
        lines.append("【历史类比】样本不足，暂不提供概率结论。")

    if drops:
        lines.append("")
        names = "、".join(f"{d['name']}({d['pct']:+.2f}%)" for d in drops[:6])
        lines.append(f"【暴跌板块】{names}")
    return "\n".join(lines)


def show_crash_alert(app, parent, drops, spot_df, breadth, threshold=3.0):
    import tkinter as tk
    import tkinter.ttk as ttk
    win = tk.Toplevel(parent)
    win.title("💥 暴跌预警 — 控制仓位 / 减仓 / 清仓")
    win.geometry("1180x780")
    win.configure(bg="#1a0505")
    try:
        win.transient(parent.winfo_toplevel())
    except Exception:
        pass

    red = breadth.get("up")
    dn = breadth.get("down")
    ld = breadth.get("limit_down")
    banner = tk.Frame(win, bg="#7F0000")
    banner.pack(fill=tk.X)
    tk.Label(banner, text="💥 暴跌预警", font=("", 22, "bold"),
             bg="#7F0000", fg="#FFFFFF").pack(side=tk.LEFT, padx=16, pady=8)
    tk.Label(banner, text="建议：控制仓位 / 减仓 / 清仓",
             font=("", 14, "bold"), bg="#7F0000", fg="#FFD54F").pack(
        side=tk.LEFT, padx=10)
    tk.Label(banner, text=f"🕐 {datetime.datetime.now():%H:%M:%S}",
             font=("", 10), bg="#7F0000", fg="#FFCDD2").pack(side=tk.RIGHT,
                                                             padx=14)

    ctx_txt = (f"红盘 {red if red is not None else '—'} · "
               f"绿盘 {dn if dn is not None else '—'} · "
               f"跌停 {ld if ld is not None else '—'} · "
               f"板块跌幅 ≤ -{threshold:.0f}%：{len(drops)} 个")
    tk.Label(win, text="🌡️ " + ctx_txt, font=("", 12, "bold"),
             bg="#3E0000", fg="#FFCDD2").pack(fill=tk.X, ipady=6)

    body = tk.Frame(win, bg="#1a0505")
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
    pw = tk.PanedWindow(body, orient=tk.HORIZONTAL, bg="#1a0505",
                        sashwidth=6, bd=0)
    pw.pack(fill=tk.BOTH, expand=True)

    left = tk.Frame(pw, bg="#250808")
    right = tk.Frame(pw, bg="#250808")
    pw.add(left, width=540)
    pw.add(right)

    tk.Label(left, text=f"📉 暴跌板块（{len(drops)} 个，按跌幅排序）",
             font=("", 12, "bold"), bg="#250808", fg="#FF8A80").pack(
        anchor="w", padx=8, pady=(6, 2))
    cols = ("type", "name", "pct", "net", "leader", "lpct")
    tv = ttk.Treeview(left, columns=cols, show="headings", height=16)
    for c, t, w in (("type", "类型", 70), ("name", "板块", 150),
                    ("pct", "跌幅", 90), ("net", "净额(亿)", 90),
                    ("leader", "领跌股", 110), ("lpct", "领跌股跌幅", 100)):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="center")
    try:
        st = ttk.Style()
        st.configure("Crash.Treeview", font=("", 11, "bold"), rowheight=26,
                     background="#2A0B0B", fieldbackground="#2A0B0B",
                     foreground="#ECEFF1")
        st.configure("Crash.Treeview.Heading", font=("", 11, "bold"),
                     background="#4A1010", foreground="#FFCDD2")
        tv.configure(style="Crash.Treeview")
    except Exception:
        pass
    tv.tag_configure("dn", foreground="#66BB6A")
    vsb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=vsb.set)
    tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=4)
    vsb.pack(side=tk.RIGHT, fill=tk.Y, pady=4)
    for f in drops[:40]:
        tv.insert("", "end", values=(
            f["type"], f["name"], f"{f['pct']:+.2f}%",
            f"{f.get('net', 0):+.2f}", f.get("leader", ""),
            f"{f.get('leader_pct', 0):+.2f}%"), tags=("dn",))
    if not drops:
        tv.insert("", "end", values=("—", "无板块跌幅≤-3%", "", "", "", ""),
                  tags=("dn",))

    rnb = ttk.Notebook(right)
    rnb.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    t_rule = tk.Frame(rnb, bg="#250808")
    rnb.add(t_rule, text=" 🧭 减仓/清仓纪律 ")
    adv = tk.Text(t_rule, height=14, wrap="word", bg="#1C0505", fg="#FFEBEE",
                  font=("", 12), relief="flat", padx=10, pady=6)
    adv.pack(fill=tk.BOTH, expand=True)
    adv.insert("1.0", _crash_advice(breadth, drops, threshold))
    adv.config(state=tk.DISABLED)

    t_op = tk.Frame(rnb, bg="#250808")
    rnb.add(t_op, text=" 🎯 操作建议 ")
    op_txt = tk.Text(t_op, height=18, wrap="word", bg="#1C0505", fg="#FFEBEE",
                     font=("", 12), relief="flat", padx=10, pady=6)
    op_vsb = ttk.Scrollbar(t_op, orient="vertical", command=op_txt.yview)
    op_txt.configure(yscrollcommand=op_vsb.set)
    op_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    op_vsb.pack(side=tk.RIGHT, fill=tk.Y)
    op_txt.insert("1.0", "⏳ 生成操作建议（大盘/指数形态/历史类比/外围新闻）...")
    op_txt.config(state=tk.DISABLED)
    t_news = tk.Frame(rnb, bg="#250808")
    rnb.add(t_news, text=" 📰 新闻影响 ")
    news_box = tk.Text(t_news, height=18, wrap="word", bg="#1C0505",
                       fg="#FFEBEE", font=("", 11), relief="flat",
                       padx=10, pady=6)
    news_vsb = ttk.Scrollbar(t_news, orient="vertical", command=news_box.yview)
    news_box.configure(yscrollcommand=news_vsb.set)
    news_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    news_vsb.pack(side=tk.RIGHT, fill=tk.Y)
    news_box.tag_configure("big_pos", font=("", 15, "bold"), foreground="#FF1744")
    news_box.tag_configure("big_neg", font=("", 15, "bold"), foreground="#00C853")
    news_box.tag_configure("mid_pos", font=("", 12, "bold"), foreground="#FF5252")
    news_box.tag_configure("mid_neg", font=("", 12, "bold"), foreground="#69F0AE")
    news_box.tag_configure("normal", font=("", 11))
    news_box.tag_configure("dim", font=("", 10), foreground="#BCAAA4")
    news_box.insert("1.0", "⏳ 抓取并评分与暴跌板块相关的新闻...")
    news_box.config(state=tk.DISABLED)
    try:
        rnb.select(t_news)
    except Exception:
        pass

    bottom = tk.Frame(win, bg="#1a0505")
    bottom.pack(fill=tk.X, padx=8, pady=6)
    status_var = tk.StringVar(value="已保存到预警历史数据库")
    tk.Label(bottom, textvariable=status_var, font=("", 10),
             bg="#1a0505", fg="#BCAAA4").pack(side=tk.LEFT)

    ui_q: queue.Queue = queue.Queue()

    def post(fn):
        ui_q.put(fn)

    def pump():
        try:
            while True:
                ui_q.get_nowait()()
        except queue.Empty:
            pass
        try:
            win.after(150, pump)
        except Exception:
            pass

    win.after(120, pump)

    def _close():
        try:
            win.destroy()
        except Exception:
            pass

    def _refresh():
        _close()
        maybe_alert_crash(app, parent, None, threshold, force=True)

    tk.Button(bottom, text="🔄 重新检查", font=("", 11, "bold"),
              bg="#B71C1C", fg="white", relief=tk.FLAT, padx=14,
              command=_refresh).pack(side=tk.RIGHT, padx=6)
    tk.Button(bottom, text="关闭", font=("", 11, "bold"), bg="#455A64",
              fg="white", relief=tk.FLAT, padx=18,
              command=_close).pack(side=tk.RIGHT, padx=6)

    def worker():
        advice = _crash_advice(breadth, drops, threshold)

        # 1) 今日指数分时画像（关键时间点）
        profile = None
        try:
            from ui.market_anomaly import fetch_index_half_hours
            profile = fetch_index_half_hours("sh000001", 0.6)
        except Exception as e:
            print(f"[暴跌预警] 指数画像失败: {e}", flush=True)

        # 2) 历史类比（高开冲高回落日）
        hist = _historical_fade_stats(300)

        # 3) 与暴跌板块相关的新闻 + 影响评分
        kws = ["A股", "大跌", "跳水"] + [d["name"] for d in (drops or [])[:3]]
        news = []
        try:
            news = [n for n in (collect_news(kws, hours=24, limit=15) or [])
                    if not n.get("_is_fallback")]
        except Exception as e:
            print(f"[暴跌预警] 新闻获取失败: {e}", flush=True)
        name_map = {}
        try:
            name_map = _load_name_map() or {}
        except Exception:
            name_map = {}
        scored = sorted([_score_news_item(n, drops, name_map) for n in news],
                        key=lambda x: -abs(x["score"]))[:8]

        def fill_news():
            news_box.config(state=tk.NORMAL)
            news_box.delete("1.0", "end")
            if not scored:
                news_box.insert("end", "暂无匹配新闻（已尝试东财/新浪/央视/百度+本地库）",
                                "dim")
            else:
                news_box.insert(
                    "end",
                    f"今日与暴跌板块相关新闻 {len(scored)} 条"
                    f"（评分 -100~+100，红=正面 绿=负面）\n\n", "dim")
                for i, s in enumerate(scored, 1):
                    tag = _news_tag(s["score"])
                    news_box.insert(
                        "end",
                        f"{i}. [{s['direction']} {s['score']:+d} · 影响{s['level']}] "
                        f"{s['title']}\n", tag)
                    news_box.insert(
                        "end", f"   {s['time']}  {s['source']}\n", "dim")
                    news_box.insert(
                        "end",
                        f"   影响板块：{'、'.join(s['sectors']) or '—'}\n", "dim")
                    news_box.insert(
                        "end",
                        f"   影响个股：{'、'.join(s['stocks']) or '—'}\n", "dim")
                    news_box.insert(
                        "end", f"   评分逻辑：{s['logic']}\n\n", "dim")
            news_box.config(state=tk.DISABLED)
        post(fill_news)

        base = _operation_base_text(profile, breadth, drops, hist)
        op_news_txt = "【外围/市场新闻】\n" + (
            "\n".join(f"• {s['title']}（{s['score']:+d}）" for s in scored[:8])
            if scored else "• 暂无匹配新闻")

        def fill_first():
            op_txt.config(state=tk.NORMAL)
            op_txt.delete("1.0", "end")
            op_txt.insert("1.0", base + "\n\n" + op_news_txt +
                          "\n\n【AI 操作建议】\n⏳ 生成中...")
            op_txt.config(state=tk.DISABLED)
        post(fill_first)

        # 4) AI 新闻影响解读（先于操作建议，优先让用户看到消息面）
        if scored:
            news_prompt = (
                "以下是今天与A股下跌板块相关的新闻，请逐条判断影响：\n"
                "输出格式：序号｜评分(-100~+100)｜方向｜影响板块｜影响个股｜一句逻辑\n"
                "最后给一句总判断。不要编造，信息不足写“数据不足”。\n"
                + "\n".join(f"[{i}] {s['title']}"
                            for i, s in enumerate(scored[:6], 1)))
            try:
                ai_news = app.call_ai_model(
                    news_prompt,
                    system_prompt="你是严谨的A股新闻影响分析师，只基于给定新闻判断。",
                    max_tokens=700)
            except Exception as e:
                ai_news = f"（AI 新闻解读失败：{e}）"

            def fill_news_ai():
                news_box.config(state=tk.NORMAL)
                news_box.insert("end", "\n【AI 新闻解读】\n" + ai_news + "\n",
                                "normal")
                news_box.config(state=tk.DISABLED)
            post(fill_news_ai)

        # 5) AI 操作建议
        prof_txt = ""
        if profile:
            prof_txt = (f"开盘{profile.get('open_pct', 0):+.2f}%，"
                        f"最高{profile.get('high_pct', 0):+.2f}%"
                        f"（{profile.get('high_slot', '')}），"
                        f"最新{profile.get('last_pct', 0):+.2f}%")
        hist_txt = ""
        if hist:
            hist_txt = (f"近300日相似冲高回落日{hist['n']}天，"
                        f"收跌占比{hist['down_ratio']:.0f}%，"
                        f"平均收盘{hist['avg']:+.2f}%，"
                        f"次日平均{hist['next_avg']:+.2f}%")
        prompt = (
            f"你是A股交易风控教练。今天大盘冲高回落：早盘一度红1%，用户未走，"
            f"现在跌4%。\n"
            f"指数画像：{prof_txt or '数据不足'}\n"
            f"市场宽度：红盘{red}家、绿盘{dn}家、跌停{ld}家。\n"
            f"暴跌板块（≤-{threshold:.0f}%）{len(drops)}个，前列："
            f"{'、'.join(f['name'] for f in drops[:8])}。\n"
            f"历史类比：{hist_txt or '样本不足'}。\n"
            f"新闻标题：{'；'.join(n.get('title', '') for n in news[:5]) or '无'}。\n"
            f"请输出四段，纯文本、400字以内：\n"
            f"1) 今天最应该在哪个时间点减仓/清仓（引用画像中的具体时间），为什么；\n"
            f"2) 现在已经跌4%，剩余仓位怎么处理（反抽减/止损/时间窗口）；\n"
            f"3) 明天开盘如何应对；\n"
            f"4) 一句话纪律总结。不要编造数据。"
        )
        ai = ""
        try:
            ai = app.call_ai_model(
                prompt,
                system_prompt="你是严谨的A股交易风控教练，只基于给定数据给出可执行建议。",
                max_tokens=800)
        except Exception as e:
            ai = f"（AI 解读失败：{e}）"
        text = advice + "\n\n【操作建议】\n" + base + "\n\n" + op_news_txt + \
            "\n\n【AI】\n" + ai

        def fill_ai():
            op_txt.config(state=tk.NORMAL)
            op_txt.delete("1.0", "end")
            op_txt.insert("1.0", base + "\n\n" + op_news_txt +
                          "\n\n【AI 操作建议】\n" + ai)
            op_txt.config(state=tk.DISABLED)
            status_var.set("✅ 已完成 · 已保存到预警历史")
        post(fill_ai)
        try:
            from ui.market_anomaly import save_alert_record
            save_alert_record({
                "category": "crash",
                "sector_type": "暴跌预警",
                "sector_name": (drops[0]["name"] if drops else "市场普跌"),
                "pct": (drops[0]["pct"] if drops else 0),
                "net": (drops[0].get("net", 0) if drops else 0),
                "leader": (drops[0].get("leader", "") if drops else ""),
                "leader_pct": (drops[0].get("leader_pct", 0) if drops else 0),
                "stocks": [], "news": [{"title": n.get("title")} for n in news[:8]],
                "plans": [],
                "ai_text": text,
                "market_ctx": ctx_txt,
            })
        except Exception as e:
            print(f"[暴跌预警] 入库失败: {e}", flush=True)

    threading.Thread(target=worker, daemon=True).start()
    return win


def maybe_alert_crash(app, parent, enabled_var=None, threshold=3.0, force=False):
    """扫描全市场后：板块≤-3% 或 红盘个股<1500 → 暴跌预警弹窗。"""
    try:
        if enabled_var is not None and not bool(enabled_var.get()):
            return
    except Exception:
        pass

    # 🕘 暴跌预警仅在交易时段有效
    if not force and not _in_trading_hours():
        print(f"[暴跌预警] 非交易时段（{datetime.datetime.now():%H:%M}），跳过")
        return

    # 冷却期内直接跳过网络请求（避免每 3 分钟重复拉全市场）
    if not force and (time.time() - _LAST_CRASH_ALERT[0]) < _CRASH_COOLDOWN_SEC:
        print("[暴跌预警] 冷却期内，跳过检查")
        return

    result_q: queue.Queue = queue.Queue()

    def worker():
        try:
            flows = fetch_sector_flows()
            drops = [f for f in (flows or [])
                     if f["pct"] <= -threshold
                     and not any(b in f["name"] for b in _BLACKLIST)]
            drops.sort(key=lambda x: x["pct"])
            spot = fetch_individual_spot()
            breadth = {}
            if spot is not None and len(spot) > 0 and "涨跌幅" in spot.columns:
                pcts = [_to_float(v) for v in spot["涨跌幅"].tolist()]
                pcts = [p for p in pcts if -30 < p < 30]
                if pcts:
                    breadth = {
                        "up": sum(1 for p in pcts if p > 0),
                        "down": sum(1 for p in pcts if p < 0),
                        "flat": sum(1 for p in pcts if p == 0),
                        "limit_down": sum(1 for p in pcts if p <= -9.5),
                    }
            crash_market = (breadth.get("up") is not None
                            and breadth["up"] < 1500)
            if not drops and not crash_market:
                result_q.put(None)
                return
            _LAST_CRASH_ALERT[0] = time.time()
            print(f"[暴跌预警] 🚨 触发: 跌≤-{threshold:.0f}%板块 {len(drops)} 个, "
                  f"红盘 {breadth.get('up')} 家")
            result_q.put((drops, spot, breadth))
        except Exception:
            traceback.print_exc()
            result_q.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def _poll():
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
        drops, spot, breadth = item
        try:
            show_crash_alert(app, parent, drops, spot, breadth, threshold)
        except Exception:
            traceback.print_exc()

    parent.after(150, _poll)