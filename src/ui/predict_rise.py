# -*- coding: utf-8 -*-
"""🚀 预测大涨（技术面 / 情绪面 / 基本面 三面打分）

判定口径：当日涨幅 ≥ 5%  或  近 2 日累计 ≥ 10%  → 大涨

三面数据（全部真实、免 token）：
  技术面：MA5/10/20/60 结构、回调位置、突破临界、量比、缩量、RSI、MACD、
          形态相似 KNN、高频参与度（5 分钟资金活跃度）、破位风险
  情绪面：上证/深成/创业板实时涨跌、49 个新浪行业上涨占比（普涨度）、
          个股相对指数超额收益、高频资金参与度
  基本面：PE(TTM)、PB、总市值、换手率（腾讯实时字段）+ 新浪个股新闻标题情绪

交互：三面各自独立打分并分 Tab 罗列；点击任意一行 / 任意新闻，
      在窗口底部「详情」区显示该项的计算逻辑、数据来源、新闻原文链接（不另开窗口）。
"""
from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from tkinter import ttk

BG = "#FFFFFF"
CARD = "#F5F7FA"
RED = "#D32F2F"
GREEN = "#2E7D32"
GRAY = "#546E7A"
ORANGE = "#EF6C00"

POS_WORDS = ("增长", "预增", "中标", "签约", "回购", "增持", "突破", "新高", "订单",
             "合作", "扩产", "扭亏", "涨停", "利好", "获批", "投产")
NEG_WORDS = ("减持", "亏损", "下滑", "下调", "处罚", "诉讼", "违规", "退市", "质押",
             "商誉", "终止", "解禁", "警示", "问询", "立案", "预亏")


def _sym(code):
    c = str(code)
    if c.startswith("sh") or c.startswith("sz"):
        return c
    return ("sh" if c[0] in "65012" else "sz") + c


def _http(url, timeout=7):
    import ssl
    import urllib.request
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
        "Referer": "https://finance.sina.com.cn"})
    return urllib.request.urlopen(req, timeout=timeout, context=ctx).read()


def _rows(code, days=220):
    try:
        from quant.live_sources import fetch_kline
    except ImportError:
        from src.quant.live_sources import fetch_kline
    try:
        return fetch_kline(_sym(code), 240, days) or []
    except Exception:
        return []


def realtime_quote(code):
    """腾讯实时行情：价格、涨跌幅、换手、PE、PB、市值"""
    try:
        txt = _http(f"https://qt.gtimg.cn/q={_sym(code)}").decode("gbk", "ignore")
        p = txt.split('"')[1].split("~")
        price, prev = float(p[3]), float(p[4])
        if price <= 0 or prev <= 0:
            return None
        def _f(i, d=0.0):
            try:
                return float(p[i])
            except Exception:
                return d
        return {"price": price, "prev": prev, "name": p[1],
                "pct": (price / prev - 1) * 100,
                "turnover": _f(38), "pe": _f(39), "pb": _f(46),
                "mktcap": _f(45), "float_cap": _f(44),
                "time": p[30] if len(p) > 30 else ""}
    except Exception:
        return None


def fetch_stock_news(code, limit=18):
    """新浪个股资讯标题（真实）"""
    sym = _sym(code)
    try:
        html = _http(f"https://vip.stock.finance.sina.com.cn/corp/go.php/"
                     f"vCB_AllNewsStock/symbol/{sym}.phtml", timeout=8).decode("gbk", "ignore")
    except Exception:
        return []
    out, seen = [], set()
    for href, text in re.findall(r"href='(https?://[^']+)'[^>]*>(.*?)</a>", html, re.S):
        t = re.sub(r"<[^>]+>", "", text).strip()
        if len(t) < 8 or t in seen:
            continue
        if "sina.com.cn" not in href:
            continue
        seen.add(t)
        out.append({"title": t, "url": href})
        if len(out) >= limit:
            break
    return out


def _ma(vals, n):
    out, s = [], 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def _rsi(vals, n=14):
    if len(vals) < n + 1:
        return [None] * len(vals)
    gains = losses = 0.0
    out = [None] * len(vals)
    ag = al = 0.0
    for i in range(1, len(vals)):
        d = vals[i] - vals[i - 1]
        g, l = max(d, 0), max(-d, 0)
        if i <= n:
            gains += g
            losses += l
            if i == n:
                ag, al = gains / n, losses / n
                out[i] = 100 - 100 / (1 + ag / al) if al else 100
        else:
            ag = (ag * (n - 1) + g) / n
            al = (al * (n - 1) + l) / n
            out[i] = 100 - 100 / (1 + ag / al) if al else 100
    return out


def _knn(closes, lookback=10, k=5, horizon=2):
    if len(closes) < lookback + 40:
        return None

    def vec(i):
        base = closes[i - lookback]
        return [closes[j] / base for j in range(i - lookback, i)]

    last = vec(len(closes) - 1)
    cands = []
    for i in range(lookback, len(closes) - horizon - 1):
        dist = sum((a - b) ** 2 for a, b in zip(vec(i), last)) ** 0.5
        cands.append((dist, (closes[i + horizon] / closes[i] - 1) * 100))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0])
    top = [f for _, f in cands[:k]]
    return {"k": len(top), "median": sorted(top)[len(top) // 2],
            "win_rate": sum(1 for f in top if f >= 3) / len(top) * 100,
            "best": max(top), "worst": min(top)}


def _knn_detail(closes, lookback=10, k=8, horizon=2):
    """形态相似样本明细：[(样本序号, 之后 horizon 日涨跌%)]"""
    if len(closes) < lookback + 40:
        return []

    def vec(i):
        base = closes[i - lookback]
        return [closes[j] / base for j in range(i - lookback, i)]

    last = vec(len(closes) - 1)
    cands = []
    for i in range(lookback, len(closes) - horizon - 1):
        d = sum((a - b) ** 2 for a, b in zip(vec(i), last)) ** 0.5
        cands.append((d, (closes[i + horizon] / closes[i] - 1) * 100, i))
    cands.sort(key=lambda x: x[0])
    return [{"i": i, "fwd": f} for _, f, i in cands[:k]]


def _macd(vals):
    """DIF / DEA / MACD柱（与 analyze_all 同口径，柱 = 2×(DIF-DEA)）"""
    if len(vals) < 3:
        return [], [], []
    e12 = e26 = vals[0]
    dif = []
    for v in vals:
        e12 = e12 * 11 / 13 + v * 2 / 13
        e26 = e26 * 25 / 27 + v * 2 / 27
        dif.append(e12 - e26)
    dea, deas, hist = dif[0], [], []
    for d in dif:
        dea = dea * 8 / 10 + d * 2 / 10
        deas.append(dea)
        hist.append((d - dea) * 2)
    return dif, deas, hist


def _hist_watch(code):
    hits = []
    try:
        try:
            from ui.hf_participation import _load_archive, _load_history
        except ImportError:
            from src.ui.hf_participation import _load_archive, _load_history
        for key in ("妖股", "主线"):
            try:
                for it in (_load_archive(key) or []):
                    if str(it.get("code", "")).zfill(6) == code:
                        hits.append(key)
                        break
            except Exception:
                pass
        try:
            for it in (_load_history() or []):
                if str(it.get("code", "")).zfill(6) == code:
                    hits.append("高频参与")
                    break
        except Exception:
            pass
    except Exception:
        pass
    return hits


def _market_sentiment():
    """大盘情绪：三大指数 + 49行业上涨占比 + 合计成交额"""
    out = {"index": {}, "breadth": None, "amount": None, "industries": []}
    for key, sym in (("上证", "sh000001"), ("深成", "sz399001"), ("创业板", "sz399006")):
        q = realtime_quote(sym)
        if q:
            out["index"][key] = q["pct"]
    try:
        try:
            from ui.tab_flow_race import fetch_sina_industries
        except ImportError:
            from src.ui.tab_flow_race import fetch_sina_industries
        inds = fetch_sina_industries()
        if inds:
            out["industries"] = inds
            out["breadth"] = sum(1 for x in inds if x["pct"] > 0) / len(inds) * 100
            out["amount"] = sum(x["amount"] for x in inds) / 1e8
    except Exception:
        pass
    return out


def _news_score(news):
    pos = neg = 0
    tags = []
    for n in news:
        t = n["title"]
        p = sum(1 for w in POS_WORDS if w in t)
        q = sum(1 for w in NEG_WORDS if w in t)
        if p > q:
            pos += 1
            tags.append("正面")
        elif q > p:
            neg += 1
            tags.append("负面")
        else:
            tags.append("中性")
    base = 50 + (pos - neg) * 8
    return max(0, min(100, base)), pos, neg, tags


def news_ai_summary(r):
    """近期个股新闻的机器归纳（规则型 AI 总结）：舆情方向 / 关键词 / 催化 / 风险 / 行情互证"""
    news = r.get("news") or []
    tags = r.get("news_tags") or []
    if not news:
        return ("（未取到近期资讯，数据源可能限流；可稍后重试，或在「📰 新闻」Tab 手动核对）")
    pos, neg = tags.count("正面"), tags.count("负面")
    neu = len(tags) - pos - neg
    ns = max(0, min(100, 50 + (pos - neg) * 8))
    from collections import Counter
    cw_p, cw_n = Counter(), Counter()
    for n in news:
        for w in POS_WORDS:
            if w in n["title"]:
                cw_p[w] += 1
        for w in NEG_WORDS:
            if w in n["title"]:
                cw_n[w] += 1
    out = [f"【舆情概览】近 {len(news)} 条资讯：正面 {pos} / 中性 {neu} / 负面 {neg}，"
           f"情绪分 {ns}（50 为中性）。"]
    if cw_p:
        out.append("【利好关键词】" + "、".join(f"{w}×{c}" for w, c in cw_p.most_common(4)))
    if cw_n:
        out.append("【风险关键词】" + "、".join(f"{w}×{c}" for w, c in cw_n.most_common(4)))
    tops = [n["title"] for i, n in enumerate(news) if i < len(tags) and tags[i] == "正面"]
    if tops:
        out.append("【主要催化】" + "；".join(t[:26] for t in tops[:3]))
    negs = [n["title"] for i, n in enumerate(news) if i < len(tags) and tags[i] == "负面"]
    if negs:
        out.append("【潜在风险】" + "；".join(t[:26] for t in negs[:2]))
    pct1 = r.get("pct1") or 0.0
    hf = r.get("hf") or {}
    hp = hf.get("part") if hf and not hf.get("error") else None
    hd = hf.get("div") if hf and not hf.get("error") else None
    line = f"【行情互证】今日 {pct1:+.2f}%"
    if r.get("pct2") is not None:
        line += f"、2日 {r['pct2']:+.2f}%"
    if hp is not None:
        line += f"；高频参与度 {hp:.1f}（{hf.get('level', '')}），多空差 {hd:+.1f}"
    out.append(line + "。")
    if pos - neg >= 2 and (hp or 0) >= 30:
        concl = "消息面与资金面共振，属「有催化的活跃票」——重点跟踪利好能否继续发酵（订单/业绩兑现）。"
    elif pos - neg >= 1:
        concl = "消息面偏暖但资金未显著放大，属「题材预期先行」——需等量能确认，别把预期当业绩。"
    elif pos - neg <= -2:
        concl = "负面消息偏多（减持/亏损/诉讼类），注意利空兑现与情绪退潮，反弹以减仓思维对待。"
    else:
        concl = ("消息面中性、无明确催化，走势更多由大盘与资金决定，按技术面与关键位执行。"
                 if pos == neg else "多空消息混杂，需看正文区分「实质利好」与「例行公告」。")
    out.append(f"【AI 结论】{concl}")
    out.append("（说明：以上为标题关键词 + 行情指标的机器归纳，非投资建议；关键结论请点「📰 新闻」"
               "查看原文核实。）")
    return "\n".join(out)


# ══════════════════════════ 分析 ══════════════════════════
def analyze_all(code, name=""):
    rows = _rows(code, 220)
    if len(rows) < 70:
        return {"ok": False, "error": "日线数据不足（<70 根）"}
    closes = [float(r["close"]) for r in rows]
    highs = [float(r.get("high") or r["close"]) for r in rows]
    vols = [float(r.get("volume") or 0) for r in rows]
    dates = [str(r["day"])[:10] for r in rows]

    today = time.strftime("%Y-%m-%d")
    rt = realtime_quote(code)
    if rt:
        pct1 = rt["pct"]
        ref2 = closes[-2] if len(closes) >= 2 else closes[-1]
        pct2 = (rt["price"] / ref2 - 1) * 100
    else:
        pct1 = (closes[-1] / closes[-2] - 1) * 100 if len(closes) > 1 else 0.0
        pct2 = (closes[-1] / closes[-3] - 1) * 100 if len(closes) > 2 else pct1
    big_rise = pct1 >= 5 or pct2 >= 10

    n_hist = len(rows) - 1 if dates[-1] == today else len(rows)
    c, h, v = closes[:n_hist], highs[:n_hist], vols[:n_hist]

    ma5, ma10, ma20, ma60 = _ma(c, 5), _ma(c, 10), _ma(c, 20), _ma(c, 60)
    rsi = _rsi(c)
    vol_ratio = (v[-1] / (sum(v[-21:-1]) / 20)) if len(v) > 21 else 0
    hi20 = max(h[-20:]) if len(h) >= 20 else h[-1]
    pull = (c[-1] / hi20 - 1) * 100
    dist_high = (hi20 / c[-1] - 1) * 100
    up_trend = bool(ma20[-1] and ma60[-1] and c[-1] > ma20[-1] > ma60[-1]
                    and ma20[-1] > (ma20[-6] or ma20[-1]))
    shrink3 = len(v) > 4 and v[-1] < v[-2] < v[-3]
    macd_up = None
    if len(c) > 35:
        e12 = e26 = c[0]
        dif = []
        for x in c:
            e12 = e12 * 11 / 13 + x * 2 / 13
            e26 = e26 * 25 / 27 + x * 2 / 27
            dif.append(e12 - e26)
        dea, hist = dif[0], []
        for d in dif:
            dea = dea * 8 / 10 + d * 2 / 10
            hist.append(d - dea)
        macd_up = hist[-1] > hist[-2] > hist[-3]
    knn = _knn(c)
    hf = None
    try:
        try:
            from ui.hf_participation import analyze as _hf
        except ImportError:
            from src.ui.hf_participation import analyze as _hf
        hf = _hf(code, name)
    except Exception:
        hf = None

    # ── 技术面 ──
    tech = []

    def add(lst, key, val, hit, w, note, src):
        lst.append({"signal": key, "value": val, "hit": bool(hit),
                    "weight": w, "note": note, "src": src})

    add(tech, "上行趋势", f"MA20 {ma20[-1]:.2f} / MA60 {ma60[-1]:.2f}", up_trend, 18,
        "收盘>MA20>MA60 且 MA20 向上：处于上行阶段", "日线（新浪）")
    add(tech, "回调位置", f"距20日高 {pull:+.1f}%", -12 <= pull <= -1, 14,
        "上行趋势中回调 1%~12%，是常见上车区间", "近20日最高价")
    add(tech, "突破临界", f"距20日高 {dist_high:+.1f}%", 0 <= dist_high <= 3, 12,
        "贴近前高，放量易突破", "近20日最高价")
    add(tech, "量能放大", f"量比 {vol_ratio:.2f}×", vol_ratio >= 1.5, 14,
        "成交量显著高于 20 日均值", "成交量 20 日均值")
    add(tech, "缩量回调", "近3日量能递减" if shrink3 else "未见连续缩量", shrink3, 6,
        "抛压衰减，利于再启动", "成交量")
    add(tech, "均线多头", "MA5>MA10>MA20" if (ma5[-1] and ma10[-1] and ma20[-1]
                                           and ma5[-1] > ma10[-1] > ma20[-1]) else "未形成",
        bool(ma5[-1] and ma10[-1] and ma20[-1] and ma5[-1] > ma10[-1] > ma20[-1]), 10,
        "短中期均线依次向上", "日线")
    add(tech, "RSI 健康", f"RSI14 {rsi[-1]:.1f}" if rsi[-1] else "数据不足",
        bool(rsi[-1] and 50 <= rsi[-1] <= 70), 8, "50-70 属强势不超买", "RSI14")
    add(tech, "MACD 向上", "柱体连续放大" if macd_up else "柱体未连续放大",
        bool(macd_up), 10, "动能仍在增强", "MACD(12,26,9)")
    if knn:
        add(tech, "形态相似(KNN)", f"2日胜率 {knn['win_rate']:.0f}% · 中位 {knn['median']:+.1f}%",
            knn["win_rate"] >= 60, 14, f"最近10日形态匹配 {knn['k']} 个历史窗口",
            "历史日线 KNN")
    if hf and not hf.get("error"):
        add(tech, "高频参与度", f"{hf['part']:.1f}（{hf['level']}）", hf["part"] >= 30, 12,
            "5分钟资金活跃度，越高越可能有资金推动", "新浪 5 分钟线")
    broke = bool(ma20[-1] and c[-1] < ma20[-1] and ma20[-1] < (ma20[-6] or ma20[-1]))
    add(tech, "破位风险", "跌破 MA20 且 MA20 下行" if broke else "未破位", broke, -12,
        "结构性走坏，需先修复", "日线 MA20")
    tech_score = max(0, min(100, sum(s["weight"] for s in tech if s["hit"])))

    # ── 情绪面 ──
    sent = []
    mk = _market_sentiment()
    idx = mk["index"]
    sh = idx.get("上证", 0.0)
    add(sent, "上证指数", f"{sh:+.2f}%", sh > 0, 30,
        "大盘红盘时个股向上弹性更大", "腾讯实时")
    add(sent, "深成指", f"{idx.get('深成', 0):+.2f}%", idx.get("深成", 0) > 0, 20,
        "中小盘活跃度参考", "腾讯实时")
    add(sent, "创业板指", f"{idx.get('创业板', 0):+.2f}%", idx.get("创业板", 0) > 0, 20,
        "成长风格情绪", "腾讯实时")
    br = mk.get("breadth")
    if br is not None:
        add(sent, "行业普涨度", f"{br:.0f}%（{len(mk['industries'])} 行业）", br >= 55, 25,
            "上涨行业占比越高，说明是普涨而非个别拉动", "新浪行业板块")
    if mk.get("amount"):
        add(sent, "两市成交额", f"{mk['amount']:.0f} 亿", mk["amount"] >= 8000, 15,
            "成交额放大代表风险偏好提升（阈值 8000 亿）", "新浪行业汇总")
    excess = pct1 - sh
    add(sent, "个股超额", f"{excess:+.2f}%（个股 - 上证）", excess > 0, 25,
        "跑赢指数说明有独立资金在做", "实时对比")
    if hf and not hf.get("error"):
        add(sent, "资金情绪", f"多空差 {hf['div']:+.1f} · 参与度 {hf['part']:.1f}",
            hf["div"] > 0 and hf["part"] >= 30, 20,
            "5分钟多空资金净差为正且参与度高", "新浪 5 分钟线")
    sent_max = sum(s["weight"] for s in sent if s["weight"] > 0) or 1
    sent_score = int(min(100, max(0, sum(s["weight"] for s in sent if s["hit"]) / sent_max * 100)))

    # ── 基本面 ──
    fund = []
    news = fetch_stock_news(code, 18)
    pe = (rt or {}).get("pe", 0)
    pb = (rt or {}).get("pb", 0)
    cap = (rt or {}).get("mktcap", 0)
    turn = (rt or {}).get("turnover", 0)
    if pe > 0:
        pe_ok = pe < 40
        add(fund, "市盈率 PE(TTM)", f"{pe:.1f}", pe_ok, 25,
            "PE<40 视为估值可接受；过高则对业绩更敏感", "腾讯实时")
    else:
        add(fund, "市盈率 PE(TTM)", "亏损或缺失", False, 25,
            "PE 为负/缺失通常意味着尚未盈利，波动更大", "腾讯实时")
    if pb > 0:
        add(fund, "市净率 PB", f"{pb:.2f}", pb < 6, 15, "PB<6 相对温和", "腾讯实时")
    if cap > 0:
        add(fund, "总市值", f"{cap:.0f} 亿", cap >= 100, 10,
            "市值过小易被资金操纵、波动剧烈", "腾讯实时")
    if turn > 0:
        add(fund, "换手率", f"{turn:.2f}%", 1 <= turn <= 15, 10,
            "1%~15% 属于有活跃度但不极端", "腾讯实时")
    ns, pos, neg, tags = _news_score(news)
    add(fund, "新闻情绪", f"{len(news)} 条 · 正面 {pos} / 负面 {neg}", ns >= 60, 30,
        "按标题关键词（预增/中标/回购 vs 减持/亏损/诉讼）统计", "新浪个股资讯")
    fund_max = sum(s["weight"] for s in fund if s["weight"] > 0) or 1
    fund_ratio = sum(s["weight"] for s in fund if s["hit"]) / fund_max * 100
    fund_score = int(min(100, max(0, fund_ratio * 0.6 + ns * 0.4)))

    total = int(tech_score * 0.5 + sent_score * 0.3 + fund_score * 0.2)
    _t = (rt or {}).get("time", "") or ""
    if len(_t) >= 14:
        _t = f"{_t[:4]}-{_t[4:6]}-{_t[6:8]} {_t[8:10]}:{_t[10:12]}"
    return {"ok": True, "code": code, "name": (rt or {}).get("name") or name or code,
            "pct1": pct1, "pct2": pct2, "big_rise": big_rise, "rt": rt,
            "close": (rt["price"] if rt else closes[-1]), "date": _t or dates[-1],
            "tech": tech, "sent": sent, "fund": fund, "news": news, "news_tags": tags,
            "tech_score": tech_score, "sent_score": sent_score,
            "fund_score": fund_score, "total": total,
            "market": mk, "hf": hf, "knn": knn, "watch": _hist_watch(code),
            "_dates": dates[-60:], "_closes": closes[-60:], "_vols": vols[-60:]}


# ══════════════════════════ 弹窗 ══════════════════════════

# ══════════════════════════ 回调买入分析 ══════════════════════════
def _ene(closes, highs, lows, n=10, k=0.06):
    """ENE 轨道：MA((H+L+C)/3)，上下轨 ±k"""
    mid = [(highs[i] + lows[i] + closes[i]) / 3 for i in range(len(closes))]
    ma = _ma(mid, n)
    up = [(m * (1 + k) if m else None) for m in ma]
    dn = [(m * (1 - k) if m else None) for m in ma]
    return up, dn


def analyze_pullback(code, name=""):
    """大涨后回调：前几日大涨（单日≥15%）→ 现在回撤≥10%，判断能否回调买入"""
    rows = _rows(code, 140)
    if len(rows) < 40:
        return {"ok": False, "error": "日线数据不足"}
    closes = [float(r["close"]) for r in rows]
    highs = [float(r.get("high") or r["close"]) for r in rows]
    lows = [float(r.get("low") or r["close"]) for r in rows]
    vols = [float(r.get("volume") or 0) for r in rows]
    dates = [str(r["day"])[:10] for r in rows]
    rt = realtime_quote(code)
    price = rt["price"] if rt else closes[-1]
    pct1 = rt["pct"] if rt else (closes[-1] / closes[-2] - 1) * 100

    # ① 前几日大涨：近 12 日内最大「5 日累计涨幅」（≥15% 视为大涨段）
    surge_i, surge_pct = -1, 0.0
    for i in range(max(5, len(closes) - 12), len(closes)):
        g = (closes[i] / closes[i - 5] - 1) * 100
        if g > surge_pct:
            surge_pct, surge_i = g, i
    surge_single = 0.0
    for i in range(max(1, len(closes) - 12), len(closes)):
        surge_single = max(surge_single, (closes[i] / closes[i - 1] - 1) * 100)
    # ② 回落幅度
    hi10 = max(highs[-12:])
    dd = (price / hi10 - 1) * 100
    ma5, ma10, ma20 = _ma(closes, 5), _ma(closes, 10), _ma(closes, 20)
    up_e, dn_e = _ene(closes, highs, lows)
    v5 = sum(vols[-5:]) / 5
    v20 = sum(vols[-20:]) / 20
    shrink = v5 < v20 * 0.8
    broke20 = bool(ma20[-1] and price < ma20[-1])
    eco_ok = bool(ma20[-1] and price > ma20[-1])       # 生态位未逆转
    ene_low = dn_e[-1] or price
    ene_up = up_e[-1] or price

    # ③ 新闻与情绪
    news = fetch_stock_news(code, 18)
    ns, pos, neg, tags = _news_score(news)
    hf = None
    try:
        try:
            from ui.hf_participation import analyze as _hf
        except ImportError:
            from src.ui.hf_participation import analyze as _hf
        hf = _hf(code, name)
    except Exception:
        hf = None
    knn = _knn(closes[:-1] if len(closes) > 1 else closes)

    # ④ 触发条件（是否符合「大涨回调」定义）
    is_surge = surge_pct >= 15
    is_pull = dd <= -10
    # ⑤ 买入评分
    score = 0.0
    detail = []

    def add(txt, ok, w):
        nonlocal score
        score += w if ok else 0
        detail.append({"item": txt, "hit": bool(ok), "weight": w})

    add(f"前期出现 ≥15% 大涨段（近12日最大5日累计 {surge_pct:+.1f}%，"
        f"单日最大 {surge_single:+.1f}% @{dates[surge_i] if surge_i >= 0 else '--'}）",
        is_surge, 20)
    add(f"当前回撤 ≥10%（实际 {dd:.1f}%）", is_pull, 15)
    add("回调缩量（近5日均量 < 20日均量 80%）", shrink, 15)
    add("生态位未逆转（价格仍在 MA20 上方）", eco_ok, 15)
    add(f"临近 ENE 下轨（现价距下轨 {(price/ene_low-1)*100:+.1f}%）",
        abs(price / ene_low - 1) <= 0.03, 10)
    add("资金仍有承接（高频参与度 ≥30 或多空差 >0）",
        bool(hf and not hf.get("error") and (hf["part"] >= 30 or hf["div"] > 0)), 10)
    add("新闻情绪未转负（正面≥负面）", pos >= neg, 10)
    add(f"形态相似 2日胜率 ≥50%（实际 {knn['win_rate']:.0f}%）" if knn else "形态样本不足",
        bool(knn and knn["win_rate"] >= 50), 5)
    add("未跌破 MA20（破位则生态位逆转）", not broke20, 10)
    score = max(0, min(100, score))

    if score >= 70:
        advice = "可分批试错：先用计划仓位的 1/3，跌破 MA20 或 ENE 下轨止损"
    elif score >= 50:
        advice = "等企稳信号：出现放量阳线 / 站回 MA5 再介入，暂不追"
    else:
        advice = "暂不参与：生态位或量能不支持，等回撤结束、重新站上 MA20 再看"

    return {"ok": True, "mode": "pullback", "code": code,
            "name": (rt or {}).get("name") or name or code,
            "price": price, "pct1": pct1, "rt": rt,
            "surge_pct": surge_pct, "surge_single": surge_single,
            "surge_date": dates[surge_i] if surge_i >= 0 else "--",
            "dd": dd, "hi10": hi10, "shrink": shrink, "eco_ok": eco_ok,
            "broke20": broke20, "ma20": ma20[-1], "ene_low": ene_low, "ene_up": ene_up,
            "score": score, "advice": advice, "detail": detail,
            "news": news, "news_tags": tags, "pos": pos, "neg": neg,
            "hf": hf, "knn": knn, "dates": dates[-60:],
            "closes": closes[-60:], "highs": highs[-60:], "lows": lows[-60:],
            "vols": vols[-60:]}


# ══════════════════════════ 左侧股票池 ══════════════════════════
def _pool_lists(app=None):
    out = {"妖股": [], "主线龙头": [], "持股": [], "其他": []}
    try:
        try:
            from ui.hf_participation import _load_archive, _load_history, _load_holdings
        except ImportError:
            from src.ui.hf_participation import _load_archive, _load_history, _load_holdings
        out["妖股"] = _load_archive("妖股") or []
        out["主线龙头"] = _load_archive("主线") or []
        out["其他"] = _load_history() or []
        try:
            out["持股"] = _load_holdings(app) or []
        except Exception:
            out["持股"] = []
    except Exception:
        pass
    return out


def _quote_metrics(code):
    """(当日涨幅, 2日涨幅, 价格, 近12日最大单日涨幅, 距12日高回撤)"""
    rt = realtime_quote(code)
    rows = _rows(code, 40)
    if not rt or len(rows) < 5:
        return None
    closes = [float(r["close"]) for r in rows]
    highs = [float(r.get("high") or r["close"]) for r in rows]
    price = rt["price"]
    pct1 = rt["pct"]
    pct2 = (price / closes[-2] - 1) * 100 if len(closes) >= 2 else pct1
    best = 0.0
    for i in range(max(5, len(closes) - 12), len(closes)):
        best = max(best, (closes[i] / closes[i - 5] - 1) * 100)
    hi = max(highs[-12:])
    dd = (price / hi - 1) * 100
    return {"code": code, "name": rt["name"], "pct1": pct1, "pct2": pct2,
            "price": price, "surge": best, "dd": dd}


def scan_group(items, mode="rise", limit=40):
    """mode=rise: 当日≥5% 或 2日≥10%；mode=pullback: 前期≥15% 且 回撤≥10%"""
    uniq, seen = [], set()
    for it in items or []:
        try:
            cd = str(it.get("code", "")).zfill(6)
        except Exception:
            continue
        if len(cd) == 6 and cd.isdigit() and cd not in seen:
            seen.add(cd)
            uniq.append(cd)
    uniq = uniq[:limit]

    def _one(cd):
        try:
            return _quote_metrics(cd)
        except Exception:
            return None

    from concurrent.futures import ThreadPoolExecutor
    out = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for m in ex.map(_one, uniq):
            if not m:
                continue
            if mode == "rise":
                if m["pct1"] >= 5 or m["pct2"] >= 10:
                    out.append(m)
            else:
                if m["surge"] >= 15 and m["dd"] <= -10:
                    out.append(m)
    out.sort(key=lambda x: -(x["pct1"] if mode == "rise" else -x["dd"]))
    return out


# ══════════════════════════ 弹窗 ══════════════════════════
def show_predict_rise(master, app=None, pool=None, focus=None):
    win = tk.Toplevel(master)
    win.title("🚀 预测大涨 · 技术 / 情绪 / 基本面 + 大涨回调")
    win.geometry("1420x880+60+40")
    win.configure(bg=BG)
    _st = ttk.Style(win)
    try:
        _st.configure("PB.Treeview", font=("", 13), rowheight=27)
        _st.configure("PB.Treeview.Heading", font=("", 13, "bold"))
        _st.configure("TNotebook.Tab", font=("", 12), padding=(10, 4))
    except Exception:
        pass

    bar = tk.Frame(win, bg="#B71C1C")
    bar.pack(fill="x")
    tk.Label(bar, text="🚀 预测大涨", bg="#B71C1C", fg="white",
             font=("", 17, "bold")).pack(side="left", padx=10, pady=6)
    tk.Label(bar, text="判定：当日 ≥5% 或 2日 ≥10%｜回调：前期 ≥15% 且回撤 ≥10%",
             bg="#B71C1C", fg="#FFCDD2", font=("", 13)).pack(side="right", padx=10)

    top = tk.Frame(win, bg=CARD)
    top.pack(fill="x", padx=8, pady=6)
    tk.Label(top, text="标的:", bg=CARD, fg=GRAY, font=("", 13)).pack(side="left", padx=6)
    var = tk.StringVar(value=(focus[1] if isinstance(focus, (tuple, list)) and len(focus) > 1
                              else (focus or "")))
    opts = []
    for it in (pool or []):
        try:
            cd = str(it.get("code", "")).zfill(6)
            if len(cd) == 6 and cd.isdigit():
                opts.append(f"{it.get('name') or cd}({cd})")
        except Exception:
            continue
    combo = ttk.Combobox(top, textvariable=var, width=26, values=opts, state="normal")
    combo.pack(side="left", padx=4)
    btn_run = tk.Button(top, text="🚀 分析", bg="#B71C1C", fg="white", relief="flat",
                        padx=12, font=("", 13, "bold"))
    btn_run.pack(side="left", padx=6)
    show_lists = tk.BooleanVar(value=True)

    body = tk.PanedWindow(win, orient="horizontal", sashwidth=6, bg=BG, bd=0)
    body.pack(fill="both", expand=True, padx=4, pady=2)

    # ── 左侧列表区 ──
    left = tk.Frame(body, bg=CARD, width=340)
    body.add(left, minsize=0, stretch="never")
    lhead = tk.Frame(left, bg=CARD)
    lhead.pack(fill="x", padx=4, pady=(4, 0))
    tk.Label(lhead, text="股票池（只显示符合条件）", bg=CARD, fg="#37474F",
             font=("", 12, "bold")).pack(side="left")
    lb_hint = tk.Label(left, text="加载中…", bg=CARD, fg=GRAY, font=("", 11))
    lb_hint.pack(fill="x", padx=4)
    lnb = ttk.Notebook(left)
    lnb.pack(fill="both", expand=True, padx=2, pady=2)
    ltrees = {}
    for key in ("大涨list", "妖股", "主线龙头", "持股", "其他", "大涨回调"):
        fr = tk.Frame(lnb, bg=BG)
        lnb.add(fr, text=key)
        tv = ttk.Treeview(fr, columns=("n", "p1", "p2"), show="headings", height=24,
                          style="PB.Treeview")
        for c, t, w in (("n", "名称", 156), ("p1", "当日%", 76), ("p2", "2日%", 72)):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="center" if c != "n" else "w")
        sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("up", foreground=RED)
        tv.tag_configure("dn", foreground=GREEN)
        tv.bind("<<TreeviewSelect>>", lambda e, k=key: _on_list(k))
        ltrees[key] = tv

    # ── 右侧分析区 ──
    right = tk.Frame(body, bg=BG)
    body.add(right, minsize=620, stretch="always")

    verdict = tk.Label(right, text="从左侧选一只股票，或在上方输入代码/名称", bg=BG,
                       fg="#263238", font=("", 15, "bold"), justify="left",
                       wraplength=1000, anchor="w")
    verdict.pack(fill="x", padx=6, pady=(2, 2))

    cards = tk.Frame(right, bg=BG)
    cards.pack(fill="x", padx=4)
    score_labels = {}
    for key, title, col in (("tech", "技术面", "#1565C0"), ("sent", "情绪面", "#EF6C00"),
                            ("fund", "基本面", "#6A1B9A"), ("total", "综合", "#B71C1C")):
        box = tk.Frame(cards, bg=CARD, bd=1, relief="solid")
        box.pack(side="left", padx=4, pady=2)
        tk.Label(box, text=title, bg=CARD, fg=GRAY, font=("", 11)).pack(padx=12, pady=(2, 0))
        lb = tk.Label(box, text="--", bg=CARD, fg=col, font=("", 18, "bold"))
        lb.pack(padx=12, pady=(0, 2))
        score_labels[key] = lb

    rnb = ttk.Notebook(right)
    rnb.pack(fill="both", expand=True, padx=4, pady=2)
    cols = ("signal", "value", "hit", "weight", "note")
    trees = {}

    def _mk_tab(title):
        fr = tk.Frame(rnb, bg=BG)
        rnb.add(fr, text=title)
        tv = ttk.Treeview(fr, columns=cols, show="headings", height=10,
                          style="PB.Treeview")
        for c, t, w in (("signal", "项目", 150), ("value", "当前值", 260),
                        ("hit", "判定", 72), ("weight", "权重", 64), ("note", "含义", 420)):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="center" if c in ("hit", "weight") else "w")
        tv.pack(fill="both", expand=True, padx=3, pady=3)
        tv.tag_configure("hit", foreground=RED)
        tv.tag_configure("miss", foreground="#90A4AE")
        tv.bind("<<TreeviewSelect>>", lambda e, t=tv: _show_row(t))
        return tv

    # ① 综合分析（第一个 Tab）：左侧评分项可点击，右侧显示该项指标图
    f_all = tk.Frame(rnb, bg=BG)
    rnb.add(f_all, text="🧭 综合分析")
    pw_all = tk.PanedWindow(f_all, orient="horizontal", sashwidth=6, bg=BG, bd=0)
    pw_all.pack(fill="both", expand=True)
    lf_all = tk.Frame(pw_all, bg=BG)
    pw_all.add(lf_all, minsize=320, stretch="never")
    pw_l = tk.PanedWindow(lf_all, orient="vertical", sashwidth=5, bg=BG, bd=0)
    pw_l.pack(fill="both", expand=True)
    tv_score = ttk.Treeview(pw_l, columns=("it",), show="headings", height=9,
                            style="PB.Treeview")
    tv_score.heading("it", text="评分项（点击看对应指标图）")
    tv_score.column("it", width=300, anchor="w")
    tv_score.tag_configure("hit", foreground=RED)
    tv_score.tag_configure("miss", foreground="#78909C")
    pw_l.add(tv_score, minsize=110, stretch="always")
    tx_all = tk.Text(pw_l, bg="#FAFAFA", fg="#263238", font=("", 12), wrap="word",
                     relief="flat", padx=8, pady=6, width=46, height=9)
    pw_l.add(tx_all, minsize=110, stretch="always")
    rp_all = tk.Frame(pw_all, bg=BG)
    pw_all.add(rp_all, minsize=320, stretch="always")
    pw_r = tk.PanedWindow(rp_all, orient="vertical", sashwidth=5, bg=BG, bd=0)
    pw_r.pack(fill="both", expand=True)
    chart_box = tk.Frame(pw_r, bg=BG, height=330)
    pw_r.add(chart_box, minsize=180, stretch="never")
    ai_fr = tk.Frame(pw_r, bg="#FFFDF5")
    pw_r.add(ai_fr, minsize=110, stretch="always")
    tk.Label(ai_fr, text="🤖 近期新闻 AI 分析总结", bg="#FFF3E0", fg="#E65100",
             font=("", 12, "bold"), anchor="w").pack(fill="x")
    ai_row = tk.Frame(ai_fr, bg="#FFFDF5")
    ai_row.pack(fill="both", expand=True)
    sb_ai = ttk.Scrollbar(ai_row, orient="vertical")
    sb_ai.pack(side="right", fill="y")
    tx_ai = tk.Text(ai_row, bg="#FFFDF5", fg="#263238", font=("", 12), wrap="word",
                    relief="flat", padx=8, pady=4, height=7,
                    yscrollcommand=sb_ai.set)
    sb_ai.configure(command=tx_ai.yview)
    tx_ai.pack(side="left", fill="both", expand=True)

    trees["tech"] = _mk_tab("📈 技术面")
    trees["sent"] = _mk_tab("🌡 情绪面")
    trees["fund"] = _mk_tab("📊 基本面")

    # ⑤ 新闻（左列表 + 右详细）
    f_news = tk.Frame(rnb, bg=BG)
    rnb.add(f_news, text="📰 新闻")
    pw_news = tk.PanedWindow(f_news, orient="horizontal", sashwidth=6, bg=BG, bd=0)
    pw_news.pack(fill="both", expand=True)
    tv_news = ttk.Treeview(pw_news, columns=("t", "tag"), show="headings",
                           height=14, style="PB.Treeview")
    tv_news.heading("t", text="标题")
    tv_news.heading("tag", text="情绪")
    tv_news.column("t", width=470, anchor="w")
    tv_news.column("tag", width=66, anchor="center")
    pw_news.add(tv_news, minsize=300, stretch="never")
    tx_news = tk.Text(pw_news, bg="#FAFAFA", fg="#263238", font=("", 13), wrap="word",
                      relief="flat", padx=10, pady=8)
    pw_news.add(tx_news, minsize=320, stretch="always")
    tv_news.bind("<<TreeviewSelect>>", lambda e: _show_news())

    # ⑥ 回调分析
    f_pb = tk.Frame(rnb, bg=BG)
    rnb.add(f_pb, text="🔁 大涨回调")
    tx_pb = tk.Text(f_pb, bg="#FAFAFA", fg="#263238", font=("", 13), wrap="word",
                    relief="flat", padx=10, pady=8)
    sb_pb = ttk.Scrollbar(f_pb, orient="vertical", command=tx_pb.yview)
    tx_pb.configure(yscrollcommand=sb_pb.set)
    tx_pb.pack(side="left", fill="both", expand=True)
    sb_pb.pack(side="right", fill="y")

    state = {"r": None, "mode": "rise", "chart": None}
    item_map = {}

    def _show_news():
        r = state["r"]
        sel = tv_news.selection()
        if not r or not sel:
            return
        idx = tv_news.index(sel[0])
        news = r.get("news") or []
        if idx >= len(news):
            return
        n = news[idx]
        tags = r.get("news_tags") or []
        tx_news.delete("1.0", "end")
        tx_news.insert("end", f"📰 {n['title']}\n\n")
        tx_news.insert("end", f"情绪判定：{tags[idx] if idx < len(tags) else '中性'}\n"
                              f"（正面词：预增/中标/回购/订单…；负面词：减持/亏损/诉讼/下调…）\n\n")
        tx_news.insert("end", f"原文链接：{n['url']}\n\n")
        tx_news.insert("end", "为什么看新闻：大涨通常需要催化（订单、业绩、政策、题材），"
                              "回落也可能是利空或利好兑现。情绪统计只做初筛，需点开原文核实。")

    def _show_row(tv):
        r = state["r"]
        sel = tv.selection()
        if not r or not sel:
            return
        v = tv.item(sel[0])["values"]
        name, val, hit, weight, note = v[0], v[1], v[2], v[3], v[4]
        src = ""
        for key in ("tech", "sent", "fund"):
            for s in (r.get(key) or []):
                if s["signal"] == name and str(s["value"]) == str(val):
                    src = s.get("src", "")
        tx_all.delete("1.0", "end")
        tx_all.insert("end", f"{name}：{val}\n\n判定：{hit}（权重 {weight}）\n\n"
                             f"逻辑：{note}\n\n数据来源：{src or '程序实时行情'}\n\n"
                             f"打分方式：该面命中项权重求和后归一；负权重项命中会扣分。")

    # ── 评分项 → 对应指标图 ──
    def _kind_of(name):
        n = str(name)
        if any(k in n for k in ("上行趋势", "均线多头", "未跌破 MA20", "生态位未逆转",
                                "跌破 MA20", "生态位已逆转", "破位")):
            return "ma"
        if any(k in n for k in ("回调位置", "当前回撤", "前期出现", "前期大涨")):
            return "pull"
        if "突破临界" in n:
            return "break"
        if any(k in n for k in ("量能放大", "缩量回调", "回调缩量", "放量下跌")):
            return "vol"
        if "RSI" in n.upper():
            return "rsi"
        if "MACD" in n.upper():
            return "macd"
        if "形态相似" in n:
            return "knn"
        if any(k in n for k in ("高频参与", "资金仍有承接", "资金情绪")):
            return "hf"
        if "ENE" in n.upper():
            return "ene"
        if any(k in n for k in ("上证", "深成", "创业板", "行业普涨", "成交额",
                                "个股超额", "大盘")):
            return "market"
        if any(k in n for k in ("PE", "PB", "市值", "换手")):
            return "fund"
        if "新闻" in n:
            return "news"
        return "all"

    def _pick_item(evt=None):
        """点击评分项 → 右侧显示该项的指标图"""
        r = state["r"]
        sel = tv_score.selection()
        if not r or not sel:
            return
        kind = item_map.get(sel[0], "all")
        if kind == state.get("chart"):
            return
        _draw_chart(r, kind)

    tv_score.bind("<<TreeviewSelect>>", _pick_item)

    def _draw_chart(r, kind="all"):
        """按评分项绘制对应指标图；kind="all" 为综合分析总览"""
        for w in chart_box.winfo_children():
            w.destroy()
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        matplotlib.rcParams["font.sans-serif"] = ["PingFang SC", "STHeiti", "Heiti TC"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        pb = r.get("mode") == "pullback"
        if pb:
            dates, cl, vs = r["dates"], r["closes"], r["vols"]
            hg = r.get("highs") or cl
        else:
            dates = r.get("_dates") or []
            cl = r.get("_closes") or []
            vs = r.get("_vols") or []
            hg = cl
        xs = list(range(len(cl)))

        def _new(rows=1):
            fig = Figure(figsize=(6.2, 3.5 if rows == 1 else 4.6), dpi=110,
                         facecolor=BG)
            fig.subplots_adjust(left=0.15, right=0.96, top=0.9, bottom=0.13,
                                hspace=0.45)
            return fig

        def _sty(ax):
            ax.set_facecolor("#FFFFFF")
            for sp in ax.spines.values():
                sp.set_color("#CFD8DC")
            ax.grid(alpha=0.25, linestyle=":")
            ax.tick_params(labelsize=10)

        def _xlab(ax):
            if dates:
                step = max(1, len(dates) // 6)
                ax.set_xticks(list(range(0, len(dates), step)))
                ax.set_xticklabels([dates[i][5:] for i in range(0, len(dates), step)],
                                   fontsize=10)

        def _line(ax, vals, color, label, ls="-", lw=1.1):
            ax.plot(xs, [v if v else float("nan") for v in vals], color=color,
                    ls=ls, lw=lw, label=label)

        if kind not in ("ma", "pull", "break", "ene", "vol", "rsi", "macd",
                        "knn", "hf", "market", "fund", "news"):
            kind = "all"
        fig = _new(2 if kind in ("hf", "market") else 1)

        if kind == "all":
            ax = fig.add_subplot(111)
            if pb:
                its = r.get("detail") or []
                labs = [(d["item"].split("（")[0])[:12] for d in its]
                full = [d["weight"] for d in its]
                got = [d["weight"] if d["hit"] else 0 for d in its]
                yy = list(range(len(its)))
                ax.barh(yy, full, color="#ECEFF1", height=0.62, label="满分权重")
                ax.barh(yy, got, color=RED, height=0.62, label="已得分")
                ax.set_yticks(yy)
                ax.set_yticklabels(labs, fontsize=9)
                ax.set_xlabel("权重", fontsize=10)
                ax.invert_yaxis()
                ax.set_title(f"{r['name']} 综合评分构成 {r['score']:.0f} 分"
                             f"（红=命中）", fontsize=12, loc="left")
                ax.legend(fontsize=9, frameon=False, loc="lower right")
                fig.subplots_adjust(left=0.28)
            else:
                names = ["技术面", "情绪面", "基本面", "综合"]
                vals = [r["tech_score"], r["sent_score"], r["fund_score"], r["total"]]
                ax.barh(names, vals, height=0.55,
                        color=["#1565C0", "#EF6C00", "#6A1B9A", "#B71C1C"])
                for i, v in enumerate(vals):
                    ax.text(v + 1.5, i, f"{v:.0f}", va="center", fontsize=11)
                ax.set_xlim(0, 108)
                ax.axvline(60, color="#90A4AE", ls="--", lw=0.9)
                ax.invert_yaxis()
                ax.set_title(f"{r['name']} 三面评分 · 综合=技术50%+情绪30%+基本面20%",
                             fontsize=11, loc="left")
                fig.subplots_adjust(left=0.18)
            _sty(ax)

        elif kind in ("ma", "pull", "break", "ene"):
            ax = fig.add_subplot(111)
            if not cl:
                ax.text(0.5, 0.5, "无日线数据", ha="center", va="center", fontsize=12)
            else:
                ax.plot(xs, cl, color="#1565C0", lw=1.6, label="收盘")
                for n, c in ((5, "#EF6C00"), (10, "#AD1457"),
                             (20, "#00897B"), (60, "#546E7A")):
                    m = _ma(cl, n)
                    if m and m[-1]:
                        _line(ax, m, c, f"MA{n} {m[-1]:.2f}")
                if kind == "ene":
                    up, dn = _ene(cl, hg, r.get("lows") if pb else hg)
                    _line(ax, up, "#AD1457", f"ENE上轨 {up[-1]:.2f}", "--")
                    _line(ax, dn, "#6A1B9A", f"ENE下轨 {dn[-1]:.2f}", ":")
                if kind in ("pull", "break"):
                    hn = 12 if pb else 20
                    hl = max(hg[-hn:]) if len(hg) >= hn else hg[-1]
                    ax.axhline(hl, color="#C62828", ls="--", lw=1.0,
                               label=f"近{hn}日高 {hl:.2f}")
                    ax.fill_between(xs, cl, hl, color="#FFCDD2", alpha=0.35)
                    ax.annotate(f"距前高 {(hl / cl[-1] - 1) * 100:+.1f}%",
                                xy=(xs[-1], cl[-1]), xytext=(-70, 18),
                                textcoords="offset points", fontsize=10, color="#B71C1C")
                t = {"ma": "均线结构（收盘>MA20>MA60 且 MA20 向上 = 上行趋势）",
                     "ene": "ENE 轨道（下轨低吸 / 上轨减仓）",
                     "break": "突破临界（贴近前高、放量易突破）",
                     "pull": "回撤位置（距前高跌幅，衡量回调是否到位）"}[kind]
                ax.set_title(f"{r['name']} {t}", fontsize=11, loc="left")
                _xlab(ax)
                ax.legend(fontsize=9, frameon=False, loc="upper left")
            _sty(ax)

        elif kind == "vol":
            ax = fig.add_subplot(111)
            vv = [v / 1e8 for v in vs]
            ax.bar(xs, vv, color="#90A4AE", width=0.7, label="成交量(亿)")
            _line(ax, [v / 1e8 if v else None for v in _ma(vs, 5)], "#EF6C00", "5日均量")
            _line(ax, [v / 1e8 if v else None for v in _ma(vs, 20)], "#1565C0", "20日均量")
            ratio = vs[-1] / (sum(vs[-21:-1]) / 20) if len(vs) > 21 else 0
            ax.set_ylabel("量(亿)", fontsize=10)
            ax.set_title(f"{r['name']} 量能结构 · 最新量比 {ratio:.2f}×"
                         f"（≥1.5× 放量 / <0.8× 缩量）", fontsize=11, loc="left")
            _xlab(ax)
            ax.legend(fontsize=9, frameon=False, loc="upper left")
            _sty(ax)

        elif kind == "rsi":
            ax = fig.add_subplot(111)
            rs = _rsi(cl)
            _line(ax, rs, "#6A1B9A", "RSI(14)", lw=1.4)
            ax.axhline(70, color="#C62828", ls="--", lw=0.9, label="超买 70")
            ax.axhline(30, color="#2E7D32", ls="--", lw=0.9, label="超卖 30")
            ax.fill_between(xs, 30, 70, color="#F1F8E9", alpha=0.8)
            ax.set_ylim(0, 100)
            cur = next((v for v in reversed(rs) if v), 0)
            ax.set_title(f"{r['name']} RSI(14) 当前 {cur:.1f}"
                         f"（>70 过热 / <30 超卖）", fontsize=11, loc="left")
            _xlab(ax)
            ax.legend(fontsize=9, frameon=False, loc="upper left")
            _sty(ax)

        elif kind == "macd":
            ax = fig.add_subplot(111)
            dif, dea, hist = _macd(cl)
            if hist:
                ax.bar(xs, hist, width=0.7,
                       color=["#C62828" if v >= 0 else "#2E7D32" for v in hist],
                       label="MACD柱")
                ax.plot(xs, dif, color="#1565C0", lw=1.2, label="DIF")
                ax.plot(xs, dea, color="#EF6C00", lw=1.2, label="DEA")
                ax.axhline(0, color="#90A4AE", lw=0.8)
                up = hist[-1] > hist[-2] > hist[-3]
                ax.set_title(f"{r['name']} MACD · 柱体连续放大 "
                             f"{'是（多头发散）' if up else '否'}", fontsize=11, loc="left")
                ax.legend(fontsize=9, frameon=False, loc="upper left")
            _xlab(ax)
            _sty(ax)

        elif kind == "knn":
            ax = fig.add_subplot(111)
            det = _knn_detail(cl)
            if not det:
                ax.text(0.5, 0.5, "历史样本不足", ha="center", va="center", fontsize=12)
            else:
                vals = [d["fwd"] for d in det]
                ax.bar(range(len(vals)), vals, width=0.6,
                       color=["#C62828" if v >= 0 else "#2E7D32" for v in vals])
                med = sorted(vals)[len(vals) // 2]
                win = sum(1 for v in vals if v >= 3) / len(vals) * 100
                ax.axhline(med, color="#1565C0", ls="--", lw=1.0,
                           label=f"中位 {med:+.1f}%")
                ax.axhline(0, color="#90A4AE", lw=0.8)
                ax.set_xticks(range(len(vals)))
                ax.set_xticklabels([f"样本{d['i']}" for d in det], fontsize=9)
                ax.set_ylabel("之后2日涨跌%", fontsize=10)
                ax.set_title(f"{r['name']} 形态相似样本 · 2日胜率 {win:.0f}%",
                             fontsize=11, loc="left")
                ax.legend(fontsize=9, frameon=False, loc="upper left")
            _sty(ax)

        elif kind == "hf":
            hf = r.get("hf") or {}
            if not hf or hf.get("error"):
                ax = fig.add_subplot(111)
                ax.text(0.5, 0.5, "高频参与度取数失败", ha="center", va="center",
                        fontsize=12)
                _sty(ax)
            else:
                ax1 = fig.add_subplot(211)
                labs = ["日线量能加速", "日内脉冲", "大单密集", "振幅放大", "多空分歧"]
                vls = [hf.get("s_vol", 0), hf.get("s_intra", 0), hf.get("s_big", 0),
                       hf.get("s_amp", 0), hf.get("s_div", 0)]
                ax1.barh(labs, vls, height=0.55,
                         color=["#1565C0", "#00897B", "#EF6C00", "#AD1457", "#C62828"])
                for i, v in enumerate(vls):
                    ax1.text(v + 1.5, i, f"{v:.0f}", va="center", fontsize=10)
                ax1.set_xlim(0, 115)
                ax1.invert_yaxis()
                ax1.set_title(f"{r['name']} 高频参与度 {hf.get('part', 0):.1f}"
                              f"（{hf.get('level', '')}）· 五项加权", fontsize=11,
                              loc="left")
                fig.subplots_adjust(left=0.22)
                _sty(ax1)
                ax2 = fig.add_subplot(212)
                act = hf.get("act") or []
                ax2.plot(range(len(act)), act, color="#C62828", lw=1.0)
                ax2.axhline(22, color="#90A4AE", ls="--", lw=0.9, label="22=常态")
                ax2.set_title("5 分钟活跃度脉冲（越高说明大单越集中）", fontsize=10,
                              loc="left")
                ax2.legend(fontsize=9, frameon=False, loc="upper left")
                _sty(ax2)

        elif kind == "market":
            mk = r.get("market") or {}
            ax1 = fig.add_subplot(211)
            idx = mk.get("index") or {}
            labs = [k for k in ("上证", "深成", "创业板") if k in idx]
            vls = [idx[k] for k in labs]
            if r.get("pct1") is not None:
                labs.append("本股")
                vls.append(r["pct1"])
            if labs:
                ax1.barh(labs, vls, height=0.5,
                         color=["#C62828" if v > 0 else "#2E7D32" for v in vls])
                for i, v in enumerate(vls):
                    ax1.text(v + (0.05 if v >= 0 else -0.05), i, f"{v:+.2f}%",
                             va="center", ha="left" if v >= 0 else "right",
                             fontsize=10)
                ax1.invert_yaxis()
            ax1.set_title(f"大盘情绪 · 行业普涨度 {mk.get('breadth') or 0:.0f}% · "
                          f"成交额 {mk.get('amount') or 0:.0f} 亿", fontsize=11,
                          loc="left")
            _sty(ax1)
            ax2 = fig.add_subplot(212)
            inds = mk.get("industries") or []
            if inds:
                ps = sorted([x.get("pct", 0) for x in inds])
                ax2.bar(range(len(ps)), ps, width=0.8,
                        color=["#C62828" if v > 0 else "#2E7D32" for v in ps])
                ax2.axhline(0, color="#90A4AE", lw=0.8)
                ax2.set_title(f"新浪 {len(ps)} 个行业当日涨跌（红=上涨）", fontsize=10,
                              loc="left")
            _sty(ax2)

        elif kind == "fund":
            ax = fig.add_subplot(111)
            rt = r.get("rt") or {}
            pe, pbv = rt.get("pe", 0), rt.get("pb", 0)
            cap, turn = rt.get("mktcap", 0), rt.get("turnover", 0)

            def _cl(v, lo, hi):
                return max(lo, min(hi, v))

            vls = [_cl((40 - pe) / 40 * 100, 0, 100) if pe > 0 else 0,
                   _cl((6 - pbv) / 6 * 100, 0, 100) if pbv > 0 else 0,
                   _cl(cap / 100 * 100, 0, 100) if cap > 0 else 0,
                   100 if 1 <= turn <= 15 else (60 if turn > 15 else 0)]
            labs = [f"PE {pe:.1f}（<40）", f"PB {pbv:.2f}（<6）",
                    f"市值 {cap:.0f}亿（≥100）", f"换手 {turn:.2f}%（1~15）"]
            ax.barh(labs, vls, height=0.55,
                    color=["#1565C0", "#00897B", "#EF6C00", "#6A1B9A"])
            for i, v in enumerate(vls):
                ax.text(v + 1.5, i, f"{v:.0f}", va="center", fontsize=10)
            ax.set_xlim(0, 115)
            ax.invert_yaxis()
            ax.set_title(f"{r['name']} 基本面安全度（各指标归一 0~100，越高越好）",
                         fontsize=11, loc="left")
            fig.subplots_adjust(left=0.3)
            _sty(ax)

        elif kind == "news":
            ax = fig.add_subplot(111)
            tags = r.get("news_tags") or []
            pos = tags.count("正面")
            neg = tags.count("负面")
            neu = len(tags) - pos - neg
            vls = [pos, neu, neg]
            ax.bar(["正面", "中性", "负面"], vls, width=0.55,
                   color=["#C62828", "#90A4AE", "#2E7D32"])
            for i, v in enumerate(vls):
                ax.text(i, v + 0.15, str(v), ha="center", fontsize=12)
            ax.set_ylim(0, max(vls + [1]) * 1.25)
            ns = max(0, min(100, 50 + (pos - neg) * 8))
            ax.set_title(f"{r['name']} 新闻情绪 {ns} 分"
                         f"（共 {len(tags)} 条）", fontsize=11, loc="left")
            _sty(ax)

        canvas = FigureCanvasTkAgg(fig, master=chart_box)
        canvas.get_tk_widget().pack(fill="both", expand=True)
        canvas.draw_idle()
        state["fig"] = fig
        state["chart"] = kind

    def _paint_ai(r):
        """图下方：近期新闻的 AI 归纳总结"""
        tx_ai.delete("1.0", "end")
        tx_ai.insert("end", news_ai_summary(r))

    def _fill_items(r, rows):
        """填充左侧可点击评分项；rows=[(显示文本, 图类型, 是否命中)]，首图=综合图"""
        tv_score.delete(*tv_score.get_children())
        item_map.clear()
        for i, (lab, kind, hit) in enumerate(rows):
            iid = f"k{i}"
            item_map[iid] = kind
            tv_score.insert("", "end", iid=iid, values=(lab,),
                            tags=("hit" if hit else "miss",))
        _draw_chart(r, "all")
        if rows:
            tv_score.selection_set("k0")

    def _paint_rise(r):
        for key in ("tech", "sent", "fund"):
            trees[key].delete(*trees[key].get_children())
            for s in r.get(key) or []:
                trees[key].insert("", "end", values=(
                    s["signal"], s["value"], "命中" if s["hit"] else "未命中",
                    f"{s['weight']:+d}", s["note"]),
                    tags=("hit" if s["hit"] else "miss",))
            score_labels[key].configure(text=str(r.get(f"{key}_score", "--")))
        score_labels["total"].configure(text=str(r.get("total", "--")))
        tv_news.delete(*tv_news.get_children())
        for n, tg in zip(r.get("news") or [], r.get("news_tags") or []):
            tv_news.insert("", "end", values=(n["title"], tg))
        tx_pb.delete("1.0", "end")
        tx_pb.insert("end", "（当前为「预测大涨」分析；点左侧「大涨回调」Tab 的股票可看回调买入分析）")
        hot = [s for s in (r["tech"] + r["sent"] + r["fund"]) if s["hit"] and s["weight"] > 0]
        hot.sort(key=lambda x: -x["weight"])
        tx_all.delete("1.0", "end")
        tx_all.insert("end", f"【综合结论】{r['name']} 综合 {r['total']} 分"
                             f"（技术 {r['tech_score']} / 情绪 {r['sent_score']} / "
                             f"基本面 {r['fund_score']}）\n\n")
        if r["big_rise"]:
            tx_all.insert("end", f"✅ 今日大涨：当日 {r['pct1']:+.2f}%，2日 {r['pct2']:+.2f}%\n\n"
                                 f"提前预示的信号（{len(hot)} 项）：\n")
            for s in hot[:8]:
                tx_all.insert("end", f"  ● {s['signal']}：{s['value']}（{s['note']}）\n")
        else:
            tx_all.insert("end", f"❌ 今日未大涨：当日 {r['pct1']:+.2f}%（阈值5%），"
                                 f"2日 {r['pct2']:+.2f}%（阈值10%）\n\n最值得盯的条件：\n")
            near = [s for s in (r["tech"] + r["sent"] + r["fund"])
                    if not s["hit"] and s["weight"] > 0]
            near.sort(key=lambda x: -x["weight"])
            for s in near[:5]:
                tx_all.insert("end", f"  ○ {s['signal']}：{s['value']}（{s['note']}）\n")
        mk = r.get("market") or {}
        if mk.get("index"):
            tx_all.insert("end", f"\n大盘：上证 {mk['index'].get('上证', 0):+.2f}% · "
                                 f"深成 {mk['index'].get('深成', 0):+.2f}% · "
                                 f"创业板 {mk['index'].get('创业板', 0):+.2f}%"
                                 + (f" · 行业普涨度 {mk['breadth']:.0f}%"
                                    if mk.get("breadth") is not None else "") + "\n")
        if r.get("watch"):
            tx_all.insert("end", f"\n历史关注：{'、'.join(r['watch'])}")
        rows = [("🏁 综合分析总览（三面评分构成）", "all", True)]
        for s in (r["tech"] + r["sent"] + r["fund"]):
            rows.append((f"{'●' if s['hit'] else '○'} {s['signal']}：{s['value']}",
                         _kind_of(s["signal"]), s["hit"]))
        _fill_items(r, rows)
        _paint_ai(r)

    def _paint_pullback(r):
        for key in ("tech", "sent", "fund"):
            trees[key].delete(*trees[key].get_children())
        score_labels["tech"].configure(text="--")
        score_labels["sent"].configure(text="--")
        score_labels["fund"].configure(text="--")
        score_labels["total"].configure(text=str(r["score"]))
        tv_news.delete(*tv_news.get_children())
        for n, tg in zip(r["news"], r["news_tags"]):
            tv_news.insert("", "end", values=(n["title"], tg))
        tx_all.delete("1.0", "end")
        tx_all.insert("end", f"【回调买入评估】{r['name']} 评分 {r['score']} → {r['advice']}\n\n")
        tx_all.insert("end", f"前期大涨：截至 {r['surge_date']} 近12日最大5日累计 "
                             f"{r['surge_pct']:+.1f}%（单日最大 {r.get('surge_single', 0):+.1f}%）\n"
                             f"当前回撤：{r['dd']:+.1f}%（近12日高 {r['hi10']:.2f}）\n"
                             f"生态位：{'仍在 MA20 上方（未逆转）' if r['eco_ok'] else '已跌破 MA20（逆转）'}"
                             f"｜MA20 {r['ma20']:.2f}\n"
                             f"ENE 下轨 {r['ene_low']:.2f} / 上轨 {r['ene_up']:.2f}\n\n"
                             f"评分项：\n")
        for d in r["detail"]:
            tx_all.insert("end", f"  {'●' if d['hit'] else '○'} {d['item']}"
                                 f"（权重 {d['weight']}）\n")
        tx_pb.delete("1.0", "end")
        tx_pb.insert("end", f"【大涨原因推断】{r['name']} 在截至 {r['surge_date']} 的 5 日内累计 "
                            f"{r['surge_pct']:+.1f}%（单日最大 {r.get('surge_single', 0):+.1f}%），"
                            f"通常由题材催化 + 资金集中推动。\n"
                            f"当前 5 分钟资金：")
        hf = r.get("hf") or {}
        if hf and not hf.get("error"):
            tx_pb.insert("end", f"参与度 {hf['part']:.1f}（{hf['level']}），多空差 {hf['div']:+.1f}，"
                                f"量能 {hf['vd']:.2f}×\n")
        else:
            tx_pb.insert("end", "取数失败\n")
        tx_pb.insert("end", f"\n【回落原因】回撤 {r['dd']:+.1f}%："
                            f"{'缩量回调（抛压衰减，偏健康）' if r['shrink'] else '放量下跌（资金离场，偏危险）'}；"
                            f"{'跌破 MA20，生态位逆转' if r['broke20'] else '仍守住 MA20'}；"
                            f"新闻正面 {r['pos']} / 负面 {r['neg']} 条。\n")
        if r.get("knn"):
            k = r["knn"]
            tx_pb.insert("end", f"\n【形态统计】相似 2日胜率 {k['win_rate']:.0f}%，"
                                f"中位 {k['median']:+.1f}%（区间 {k['worst']:+.1f}% ~ {k['best']:+.1f}%）\n")
        tx_pb.insert("end", f"\n【生态位逻辑】先站对位置再谈技术：当前"
                            f"{'位置仍在（MA20 上方），属可低吸区间' if r['eco_ok'] else '位置已破（MA20 下方），本轮生态位逆转，不做逆势'}；"
                            f"ENE 下轨 {r['ene_low']:.2f} 是低吸参考，上轨 {r['ene_up']:.2f} 是减仓参考；"
                            f"破 20 日线即视为生态位逆转。\n")
        tx_pb.insert("end", f"\n【结论】{r['advice']}\n"
                            f"关键位：支撑 {min(r['ma20'], r['ene_low']):.2f}，"
                            f"压力 {r['hi10']:.2f}；止损建议放在 {min(r['ma20'], r['ene_low']) * 0.98:.2f}"
                            f"（支撑下 2%）。")
        rows = [(f"🏁 综合回调评分构成（{r['score']:.0f} 分）", "all", True)]
        for d in r["detail"]:
            rows.append((f"{'●' if d['hit'] else '○'} {d['item'].split('（')[0]}",
                         _kind_of(d["item"]), d["hit"]))
        _fill_items(r, rows)
        _paint_ai(r)

    # ── 左侧列表加载 ──
    pools = {}
    group_src = {"大涨list": [], "妖股": [], "主线龙头": [], "持股": [], "其他": [], "大涨回调": []}

    def _load_lists():
        nonlocal group_src
        raw = _pool_lists(app)
        base = list(pool or []) + raw.get("妖股", [])
        group_src["大涨list"] = base
        for k in ("妖股", "主线龙头", "持股", "其他"):
            group_src[k] = raw.get(k, [])
        group_src["大涨回调"] = (raw.get("妖股", []) + raw.get("主线龙头", [])
                            + raw.get("其他", []) + list(pool or []))
        lb_hint.configure(text="正在筛选符合条件股票…")

        def _job():
            res = {}
            for k in ("大涨list", "妖股", "主线龙头", "持股", "其他"):
                res[k] = scan_group(group_src[k], "rise")
            res["大涨回调"] = scan_group(group_src["大涨回调"], "pullback")
            win.after(0, lambda: _render_lists(res))

        threading.Thread(target=_job, daemon=True).start()

    def _render_lists(res):
        for k, tv in ltrees.items():
            tv.delete(*tv.get_children())
            for m in res.get(k, []):
                tv.insert("", "end", iid=f"{k}:{m['code']}", values=(
                    m["name"], f"{m['pct1']:+.2f}", f"{m['pct2']:+.2f}"),
                    tags=("up" if m["pct1"] >= 0 else "dn",))
        total = sum(len(v) for v in res.values())
        lb_hint.configure(text=f"共 {total} 条（当日≥5% 或 2日≥10%；回调：前期≥15%且回撤≥10%）")

    def _current_code():
        try:
            for k, tv in ltrees.items():
                sel = tv.selection()
                if sel:
                    return sel[0].split(":", 1)[1], k
        except Exception:
            pass
        return None, None

    def _on_list(k):
        tv = ltrees.get(k)
        sel = tv.selection() if tv else ()
        if not sel:
            return
        code = sel[0].split(":", 1)[1]
        var.set(code)
        mode = "pullback" if k == "大涨回调" else "rise"
        _run(mode=mode, code=code)

    def _run(mode="rise", code=None):
        if not code:
            txt = var.get().strip()
            try:
                try:
                    from ui.hf_participation import resolve_symbol
                except ImportError:
                    from src.ui.hf_participation import resolve_symbol
                code, nm = resolve_symbol(txt)
            except Exception:
                code, nm = (txt if txt.isdigit() and len(txt) == 6 else None), ""
            if not code:
                verdict.configure(text=f"❌ 无法识别「{txt}」", fg="#C62828")
                return
            var.set(f"{nm or code}({code})" if nm and nm != code else code)
        verdict.configure(text=f"⏳ 正在分析 {code}（{'回调' if mode == 'pullback' else '大涨'}）…",
                          fg="#1565C0")

        def _job():
            r = analyze_pullback(code) if mode == "pullback" else analyze_all(code)
            win.after(0, lambda: _paint(r, mode))

        threading.Thread(target=_job, daemon=True).start()

    def _paint(r, mode):
        state["r"], state["mode"] = r, mode
        if not r.get("ok"):
            verdict.configure(text=f"❌ {r.get('error')}", fg="#C62828")
            return
        if mode == "pullback":
            verdict.configure(
                text=f"🔁 {r['name']} 回调买入评估：前期 {r['surge_pct']:+.1f}% → "
                     f"当前回撤 {r['dd']:+.1f}%，评分 {r['score']}｜{r['advice']}",
                fg=ORANGE if r["score"] >= 50 else "#2E7D32")
            rnb.select(4)
            _paint_pullback(r)
        else:
            note = "" if r.get("rt") else "（实时不可用，用量日线）"
            if r["big_rise"]:
                verdict.configure(
                    text=f"✅ 今日 {r['name']} 大涨：当日 {r['pct1']:+.2f}%，2日 {r['pct2']:+.2f}%"
                         f"（现价 {r['close']:.2f} · {r['date']}）{note}", fg="#C62828")
            else:
                verdict.configure(
                    text=f"❌ 今日 {r['name']} 未大涨：当日 {r['pct1']:+.2f}%（阈值5%），"
                         f"2日 {r['pct2']:+.2f}%（阈值10%）（现价 {r['close']:.2f} · {r['date']}）{note}",
                    fg="#2E7D32")
            rnb.select(0)
            _paint_rise(r)

    btn_run.configure(command=lambda: _run("rise"))
    combo.bind("<Return>", lambda e: _run("rise"))

    def _toggle_lists():
        if show_lists.get():
            body.add(left, before=right, minsize=240, stretch="never")
        else:
            try:
                body.forget(left)
            except Exception:
                pass
    tk.Checkbutton(top, text="显示左侧列表", variable=show_lists, command=_toggle_lists,
                   bg=CARD, fg="#37474F", selectcolor=CARD,
                   font=("", 13),
                   activebackground=CARD).pack(side="left", padx=8)

    win.after(200, _load_lists)
    if var.get():
        win.after(600, lambda: _run("rise"))
    return win
