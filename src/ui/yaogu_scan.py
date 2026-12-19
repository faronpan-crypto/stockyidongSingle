"""🐉 妖股 / 🧭 主线扫描 — 一键抓取资讯、聚合分析、词云与个股评分。

入口：主界面爬取按钮行的「🐉 妖股」。
流程：多源抓取(同花顺/韭研/财联社/东财/雪球) → 关键词过滤 → 入库 crawled_articles
      → 提取提及股票 → 词云 / 思维导图 / 多维图 / 龙头计算 / 游资评分。
"""
from __future__ import annotations

import math
import json
import os
import queue
import re
import socket
import sqlite3
import threading
import time
import traceback
import webbrowser
from collections import Counter
from datetime import datetime, timedelta

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from data.db import DB_PATH
from ui.rss_center import _fetch_adapter, _fetch_feed
from ui.zuxun_hotmoney import draw_graph_on_canvas


def _cal_tag(code, name=""):
    """命中财经日历知识库 → 📅，否则空串"""
    try:
        from ui.tab_finance_calendar import calendar_tag
        return calendar_tag(code, name)
    except Exception:
        return ""


def _open_cal_dialog(parent, code, name=""):
    try:
        from ui.tab_finance_calendar import open_calendar_stock_dialog
        open_calendar_stock_dialog(parent, code, name)
    except Exception as e:
        print(f"[财经日历] 打开失败: {e}", flush=True)


def _fund_tag(code, name=""):
    """命中大基金/机构/牛散/政策/资金流/强势 → 标签(可多个)"""
    tags = []
    try:
        from ui.tab_bigfund import bigfund_tags
        t = bigfund_tags(code, name)
        if t:
            tags.append(t)
    except Exception:
        pass
    try:
        from ui.tab_moneyflow import moneyflow_tags
        t = moneyflow_tags(code)
        if t:
            tags.append(t)
    except Exception:
        pass
    try:
        from ui.tab_emotion import emotion_tags
        t = emotion_tags(code)
        if t:
            tags.append(t)
    except Exception:
        pass
    try:
        from ui.market_cockpit import cockpit_tags
        t = cockpit_tags(code)
        if t:
            tags.append(t)
    except Exception:
        pass
    return " ".join(tags)


def _open_fund_dialog(parent, code, name=""):
    try:
        from ui.tab_bigfund import open_bigfund_stock_dialog
        open_bigfund_stock_dialog(parent, code, name)
    except Exception as e:
        print(f"[大基金] 打开失败: {e}", flush=True)

DEFAULT_KEYWORDS = ("妖股,跨年妖,连板,涨停,晋级,打板,高度板,接力,反包,"
                    "龙头,补涨,地天板,核按钮,情绪周期,断板,换手,加速")

MAINLINE_KEYWORDS = ("主线,题材,风口,催化,政策,产业趋势,景气,订单,涨价,"
                     "资金抱团,中军,龙头,板块,补涨,叙事,预期差,国产替代,"
                     "人工智能,算力,机器人,固态电池,低空经济")

MODES = {
    "yaogu": {
        "title": "🐉 妖股扫描 · 一键抓取与分析",
        "kw": DEFAULT_KEYWORDS,
        "prefix": "妖股",
        "head": "🐉 妖股资讯分析",
        "mind": "妖股扫描",
        "color": "#8E24AA",
    },
    "mainline": {
        "title": "🧭 主线扫描 · 一键抓取与分析",
        "kw": MAINLINE_KEYWORDS,
        "prefix": "主线",
        "head": "🧭 主线资讯分析",
        "mind": "主线扫描",
        "color": "#1565C0",
    },
}

SOURCES = (
    ("同花顺", "adapter://10jqka"),
    ("韭研公社", "adapter://jiuyan"),
    ("财联社", "adapter://cls"),
    ("东方财富·要闻", "http://rss.eastmoney.com/rss_partener.xml"),
    ("东方财富·股票", "http://rss.eastmoney.com/rss_stock.xml"),
    ("雪球", "https://xueqiu.com/hots/topic/rss"),
)


def _last_path(mode):
    """上次扫描结果的本地快照（盘后重开直接读取，不再联网重算）。"""
    return os.path.expanduser(f"~/.stockyidong_yaogu_last_{mode}.json")

# ══════════ 🎯 低位掘金：不看资讯也能挖出妖股苗子 ══════════
def _f(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


_SINA_RANK = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/"
              "json_v2.php/Market_Center.getHQNodeData")


def _sina_rank(page=1, num=80):
    """新浪涨幅榜（比东财稳，字段 nmc 单位万元）。"""
    import requests
    try:
        r = requests.get(
            _SINA_RANK,
            params={"page": page, "num": num, "sort": "changepercent",
                    "asc": 0, "node": "hs_a", "symbol": "", "_s_r_a": "page"},
            timeout=10,
            headers={"User-Agent": "Mozilla/5.0",
                     "Referer": "https://finance.sina.com.cn/"})
        return json.loads(r.text) or []
    except Exception:
        return []


def _pos60(code):
    """近 60 日位置 0~100：低=上方套牢盘少，拉升阻力小。"""
    try:
        try:
            from ui.tab_index_pattern import fetch_kline
        except Exception:
            from src.ui.tab_index_pattern import fetch_kline
        df = fetch_kline(code, kind="stock", days=90)
        if df is None or len(df) < 10:
            return None
        c = [float(v) for v in df["close"].tail(60)]
        lo, hi = min(c), max(c)
        return 50.0 if hi <= lo else (c[-1] - lo) / (hi - lo) * 100
    except Exception:
        return None


def _mention_counts(names):
    """资讯库中每只股票（按名称，≥3 字）被提及次数。"""
    out = {}
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            for nm in names:
                if len(nm) < 3:
                    continue
                n = conn.execute(
                    "SELECT COUNT(*) FROM crawled_articles "
                    "WHERE title LIKE ? OR content LIKE ?",
                    (f"%{nm}%", f"%{nm}%")).fetchone()[0]
                if n:
                    out[nm] = n
        finally:
            conn.close()
    except Exception:
        pass
    return out


def low_start_pick(pages=3, limit=26):
    """低位掘金核心：涨幅榜 → 位置/换手/市值/资讯四维打分。

    事前信号逻辑（为什么能在涨停前看出来）：
      ① 位置低：60 日位置 <40%，上方套牢盘少、拉升阻力小
      ② 首次放量：涨幅 ≥5% 且换手 5~25%，量能刚起来、尚未透支
      ③ 小市值：流通市值 <100 亿，游资更容易撬动
      ④ 资讯苗头：资讯库出现过名称（1~2 次也算），题材在酝酿
      ⑤ 加分：20cm 品种（创业板/科创板）弹性更大
    """
    pool, seen = [], set()
    for pg in range(1, pages + 1):
        data = _sina_rank(pg, 80)
        if not data:
            break
        for x in data:
            code = str(x.get("code") or "").zfill(6)
            nm = str(x.get("name") or "").strip()
            if not code or not nm or code in seen:
                continue
            if "ST" in nm.upper() or "退" in nm:
                continue
            pct = _f(x.get("changepercent"))
            if pct < 4.5:
                continue
            seen.add(code)
            pool.append({
                "code": code, "name": nm, "pct": pct,
                "turn": _f(x.get("turnoverratio")),
                "nmc": _f(x.get("nmc")) / 1e4,
                "amount": _f(x.get("amount")) / 1e8,
                "price": _f(x.get("trade")),
            })
    if not pool:
        return []
    mention = _mention_counts([p["name"] for p in pool])
    # 只对「小盘 + 涨幅够」的前 limit 只算位置，避免拉太多 K 线
    cand = sorted(pool, key=lambda p: -(p["pct"] + (10 if p["nmc"] < 80 else 0)))
    cand = cand[:min(len(cand), max(limit + 8, 24))]
    for p in cand:
        p["pos60"] = _pos60(p["code"]) if p["nmc"] < 160 else None
        p["mentions"] = mention.get(p["name"], 0)
        sc, tags = 0.0, []
        if p["pct"] >= 9.5:
            sc += 38; tags.append("涨停/准涨停")
        elif p["pct"] >= 7:
            sc += 30; tags.append("强势上攻")
        else:
            sc += 20; tags.append("放量异动")
        if p["turn"] >= 5 and p["turn"] <= 25:
            sc += 16; tags.append(f"换手{p['turn']:.0f}%健康")
        elif p["turn"] > 25:
            sc += 7; tags.append(f"换手{p['turn']:.0f}%偏高")
        if p["nmc"] < 60:
            sc += 22; tags.append(f"小盘{p['nmc']:.0f}亿")
        elif p["nmc"] < 100:
            sc += 14; tags.append(f"中小盘{p['nmc']:.0f}亿")
        elif p["nmc"] < 160:
            sc += 6
        else:
            sc -= 8; tags.append("大市值难连板")
        pos = p.get("pos60")
        if pos is not None:
            if pos < 35:
                sc += 26; tags.append(f"低位{pos:.0f}%")
            elif pos < 55:
                sc += 15; tags.append(f"中位{pos:.0f}%")
            elif pos < 75:
                sc += 2
            else:
                sc -= 12; tags.append(f"高位{pos:.0f}%易炸")
        if p["mentions"]:
            sc += min(15, p["mentions"] * 3)
            tags.append(f"资讯{p['mentions']}次")
        if p["code"].startswith(("30", "68")):
            sc += 5; tags.append("20cm")
        p["score"], p["tags"] = round(sc, 1), tags
    cand.sort(key=lambda p: -p["score"])
    return cand[:limit]


def open_low_start(win):
    """🎯 低位掘金窗口：表格 + 事前信号说明，双击看一目均衡。"""
    dlg = tk.Toplevel(win)
    dlg.title("🎯 低位掘金 · 妖股苗子事前信号（位置低 + 首次放量 + 小盘 + 资讯苗头）")
    try:
        dlg.state("zoomed")
    except Exception:
        dlg.geometry("1280x820")

    head = tk.Frame(dlg, bg="#FFF3E0")
    head.pack(fill=tk.X)
    st = tk.StringVar(value="正在扫描涨幅榜并计算 60 日位置…")
    tk.Label(head, textvariable=st, bg="#FFF3E0", fg="#E65100",
             font=("", 12, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
    tip = ("事前信号：① 60 日位置低（上方套牢少）② 首次放量（换手 5~25%）"
           "③ 流通市值小（游资好撬）④ 资讯库有苗头 ⑤ 20cm 弹性大。"
           "双击行看一目均衡")
    tk.Label(dlg, text=tip, bg="#FFFDE7", fg="#5D4037",
             font=("", 10), anchor="w", justify="left",
             wraplength=1200).pack(fill=tk.X, padx=8, pady=(2, 4))

    tf = tk.Frame(dlg)
    tf.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
    cols = ("score", "name", "code", "pct", "turn", "nmc", "pos60",
            "mentions", "tags")
    tv = ttk.Treeview(tf, columns=cols, show="headings")
    for c, t, w in (("score", "评分", 60), ("name", "名称", 110),
                    ("code", "代码", 70), ("pct", "涨幅%", 70),
                    ("turn", "换手%", 70), ("nmc", "流通市值亿", 95),
                    ("pos60", "60日位置%", 90), ("mentions", "资讯", 55),
                    ("tags", "信号", 520)):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="center" if c != "tags" else "w")
    sb = ttk.Scrollbar(tf, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _run():
        try:
            rows = low_start_pick()
        except Exception as e:
            dlg.after(0, lambda: st.set(f"扫描失败：{e}"))
            return

        def _fill():
            for i, p in enumerate(rows):
                tv.insert("", "end", values=(
                    f"{p['score']:.0f}", p["name"], p["code"],
                    f"{p['pct']:+.1f}", f"{p['turn']:.1f}",
                    f"{p['nmc']:.0f}",
                    "—" if p.get("pos60") is None else
                    f"{p['pos60']:.0f}",
                    p["mentions"], " · ".join(p["tags"])))
                if p["score"] >= 85:
                    tv.item(tv.get_children()[-1], tags=("hot",))
            tv.tag_configure("hot", background="#FFF8E1")
            st.set(f"扫描完成：候选 {len(rows)} 只（按评分降序）· "
                   f"评分≥85 高亮 · 双击看一目均衡")
        dlg.after(0, _fill)

    def _open(_e=None):
        s = tv.selection()
        if not s:
            return
        v = tv.item(s[0], "values")
        try:
            _ichimoku(v[1], v[2])
        except Exception as e:
            print(f"[低位掘金] 打开失败: {e}", flush=True)

    tv.bind("<Double-1>", _open)
    threading.Thread(target=_run, daemon=True).start()
    return dlg


POS_WORDS = ("涨停", "大涨", "爆发", "龙头", "晋级", "反包", "新高", "利好",
             "加速", "主升", "放量", "抢筹")
NEG_WORDS = ("跌停", "大跌", "炸板", "退潮", "利空", "减持", "风险", "监管",
             "问询", "核按钮", "跳水")

JUNK_TITLE = ("淘宝", "拼多多", "网盘", "日撸", "日赚", "月入", "副业",
              "引流", "电商", "傻瓜模式", "资源站", "资源群", "撸货")

_INSTANCE = {}
# 🚀 一键流程用：各模式（yaogu / mainline）的对外控制接口
_API = {}


# ══════════════════════════ 抓取与入库 ══════════════════════════

def _normalize(raw, source, kws):
    """统一适配器 / feedparser 条目，返回命中关键词的文章字典。"""
    if isinstance(raw, dict):
        title = raw.get("title", "")
        link = raw.get("link", "")
        content = raw.get("content") or raw.get("summary") or ""
        published = raw.get("published", "")
        author = raw.get("author", "")
    else:
        title = raw.get("title", "")
        link = raw.get("link", "")
        content = raw.get("summary", "") or raw.get("description", "")
        published = raw.get("published", "") or raw.get("updated", "")
        author = raw.get("author", "")
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    content = re.sub(r"<[^>]+>", " ", str(content or ""))
    content = re.sub(r"\s+", " ", content).strip()
    if not title:
        return None
    text = (title + " " + content).lower()
    hits = [k for k in kws if k.lower() in text]
    if not hits:
        return None
    return {"source": source, "title": title[:160], "link": str(link or ""),
            "content": content[:600], "published": str(published or ""),
            "author": str(author or ""), "hits": hits}


def _crawl(kws, log, step, cancel=None):
    """多源抓取，返回命中关键词的文章列表（按标题去重）。"""
    out, seen = [], set()
    total = len(SOURCES)
    for i, (name, url) in enumerate(SOURCES, 1):
        if cancel is not None and cancel.is_set():
            log("⏹ 已终止抓取")
            break
        step(int((i - 1) / total * 55), f"正在抓取 {name} …")
        log(f"🌐 抓取 {name}（{i}/{total}）")
        try:
            raws = (_fetch_adapter(url) if url.startswith("adapter://")
                    else _fetch_feed(url))
        except Exception as e:
            log(f"  ⚠ {name} 失败：{str(e)[:80]}")
            continue
        got = 0
        for raw in raws or []:
            if cancel is not None and cancel.is_set():
                break
            item = _normalize(raw, name, kws)
            if not item:
                continue
            key = item["title"]
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
            got += 1
        log(f"  ✅ {name}：原始 {len(raws or [])} 条，命中 {got} 条")
    return out


def _save_articles(items, prefix="妖股"):
    """写入资讯数据库 crawled_articles，按 (source,title) 去重。"""
    if not items:
        return 0
    n = 0
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS crawled_articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
            title TEXT NOT NULL, author TEXT, content TEXT, url TEXT,
            publish_time TEXT, views INTEGER, likes INTEGER, replies INTEGER,
            crawled_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        for it in items:
            exists = conn.execute(
                "SELECT 1 FROM crawled_articles WHERE source=? AND title=?",
                (f"{prefix}·{it['source']}", it["title"])).fetchone()
            if exists:
                continue
            conn.execute(
                "INSERT INTO crawled_articles "
                "(source,title,author,content,url,publish_time) "
                "VALUES (?,?,?,?,?,?)",
                (f"{prefix}·{it['source']}", it["title"], it["author"],
                 it["content"], it["link"], it["published"]))
            n += 1
        conn.commit()
    finally:
        conn.close()
    return n


# ══════════════════════════ 股票提取 ══════════════════════════

def _load_name_map(log=None, cancel=None, timeout=18):
    """名称→代码；先本地库，再限时补充 akshare 全量，避免网络卡住。"""
    m = {}
    try:
        conn = sqlite3.connect(DB_PATH)
        for c, n in conn.execute(
                "SELECT DISTINCT stock_code, stock_name FROM stock_data"):
            if c and n:
                m[str(n).strip()] = str(c).zfill(6)
        try:
            for c, n in conn.execute("SELECT code, name FROM market_codes"):
                if c and n:
                    m.setdefault(str(n).strip(), str(c).zfill(6))
        except Exception:
            pass
        conn.close()
    except Exception:
        pass
    # 0) 全量名称缓存（首次在线拉取后长期复用，否则本地库常有缺名，
    #    导致「大连热电 / 曲江文旅」这类票在资讯里识别不到）
    _cache_p = os.path.expanduser("~/.stockyidong_code_name.json")
    try:
        with open(_cache_p, "r", encoding="utf-8") as _cf:
            m.update(json.load(_cf))
    except Exception:
        pass
    if log:
        log(f"  📚 本地股票名称 {len(m)} 只")
    if cancel is not None and cancel.is_set():
        return m
    if len(m) > 4500:
        if log:
            log("  ✅ 全量名称表已缓存，跳过在线补充")
        return m
    result = {}

    def _bg():
        try:
            import akshare as ak
            df = ak.stock_info_a_code_name()
            for _, r in df.iterrows():
                name = str(r["name"]).strip()
                code = str(r["code"]).zfill(6)
                if name and code:
                    result[name] = code
        except Exception:
            pass

    th = threading.Thread(target=_bg, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        if log:
            log(f"  ⚠ 在线名称表 {timeout}s 未返回，先用本地 {len(m)} 只识别")
    m.update(dict(result))
    if result:
        try:
            with open(_cache_p, "w", encoding="utf-8") as _cf:
                json.dump(m, _cf, ensure_ascii=False)
        except Exception:
            pass
    if log:
        log(f"  ✅ 股票名称表合计 {len(m)} 只")
    return m


def _extract_stocks(items, name_map):
    """从文章标题/正文提取被提及的股票，返回 Counter 与证据。"""
    if not name_map:
        return Counter(), {}
    codes = {v: k for k, v in name_map.items()}
    names = [n for n in name_map if len(n) >= 2 and n not in ("上证指数", "深证成指")]
    names.sort(key=len, reverse=True)
    pat = re.compile("|".join(re.escape(n) for n in names)) if names else None
    code_re = re.compile(r"(?<!\d)((?:00|30|60|68)\d{4})(?!\d)")
    cnt, ev = Counter(), {}
    for it in items:
        text = (it["title"] + " " + it["content"])[:2500]
        found = set()
        if pat:
            found.update(m.group(0) for m in pat.finditer(text))
        for code in code_re.findall(text):
            nm = codes.get(code)
            if nm:
                found.add(nm)
        for nm in found:
            cnt[nm] += 1
            ev.setdefault(nm, []).append(it["title"][:50])
    return cnt, ev


# ══════════════════════════ 技术面与评分 ══════════════════════════

def _sina(code):
    code = str(code).zfill(6)
    if code.startswith("6"):
        return "sh" + code
    if code.startswith(("0", "3")):
        return "sz" + code
    return "bj" + code


def _spot_tencent(codes):
    """腾讯行情：轻量、稳定，含换手率与量比。"""
    import requests
    q = ",".join(_sina(c) for c in codes)
    r = requests.get("https://qt.gtimg.cn/q=" + q,
                     headers={"User-Agent": "Mozilla/5.0",
                              "Referer": "https://gu.qq.com/"},
                     timeout=15)
    r.encoding = "gbk"
    out = {}
    for line in r.text.split(";"):
        if "~" not in line:
            continue
        p = line.strip().split("~")
        if len(p) < 50:
            continue
        try:
            code = str(p[2]).zfill(6)
            name = p[1]
            price = float(p[3])
            prev = float(p[4])
            pct = float(p[32]) if p[32] else (
                (price / prev - 1) * 100 if prev else 0)
            amt = float(p[37] or 0) * 1e4          # 成交额(万)→元
            if amt <= 0 and price:
                amt = float(p[36] or 0) * 100 * price
            turn = float(p[38] or 0)               # 换手率%
            vr = float(p[49] or 0) if len(p) > 49 else 0
            out[code] = (name, price, pct, turn, amt, vr)
        except Exception:
            continue
    return out


def _quote_detail(code):
    """腾讯个股快照：市盈率 / 市净率 / 总市值 / 换手 / 量比。"""
    try:
        import requests
        r = requests.get("https://qt.gtimg.cn/q=" + _sina(code),
                         headers={"User-Agent": "Mozilla/5.0",
                                  "Referer": "https://gu.qq.com/"},
                         timeout=10)
        r.encoding = "gbk"
        p = r.text.split("~")
        if len(p) < 50:
            return {}

        def fl(i):
            try:
                return round(float(p[i]), 2)
            except Exception:
                return None

        return {"pe": fl(39), "pb": fl(46), "cap": fl(45),
                "turn": fl(38), "vr": fl(49)}
    except Exception:
        return {}


def _spot_em(codes):
    import akshare as ak
    df = ak.stock_zh_a_spot_em()
    want = set(codes)
    out = {}
    for _, r in df.iterrows():
        code = str(r["代码"]).zfill(6)
        if code not in want:
            continue
        try:
            out[code] = (str(r["名称"]), float(r["最新价"]),
                         float(r["涨跌幅"]), float(r["换手率"]),
                         float(r["成交额"]), float(r["量比"]))
        except Exception:
            continue
    return out


_DAY_HEADERS = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/120.0 Safari/537.36"),
                "Referer": "https://gu.qq.com/"}

# 腾讯日线：web.ifzq 常被 WAF 拦（返回 501 HTML），proxy.finance 多可用
_QQ_KLINE_URLS = (
    "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get",
    "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
)


def _sina_kline(code, count=200):
    """新浪日线兜底：返回 [(开,收,高,低,量), ...] 升序；失败返回 []。"""
    try:
        import requests
        r = requests.get(
            "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            "CN_MarketData.getKLineData",
            params={"symbol": _sina(code), "scale": 240, "ma": "no",
                    "datalen": count},
            headers=dict(_DAY_HEADERS, Referer="https://finance.sina.com.cn/"),
            timeout=10)
        out = []
        for row in json.loads(r.text or "[]"):
            try:
                out.append((float(row["open"]), float(row["close"]),
                            float(row["high"]), float(row["low"]),
                            float(row["volume"])))
            except Exception:
                continue
        return out
    except Exception:
        return []


def _tencent_kline(code, count=200):
    """腾讯前复权日线：返回 [(开,收,高,低,量), ...] 升序；失败走新浪兜底。"""
    sym = _sina(code)
    for url in _QQ_KLINE_URLS:
        try:
            import requests
            r = requests.get(url, params={"param": f"{sym},day,,,{count},qfq"},
                             headers=_DAY_HEADERS, timeout=10)
            if r.status_code != 200:
                continue
            data = (r.json().get("data") or {}).get(sym) or {}
            arr = data.get("qfqday") or data.get("day") or []
            out = []
            for row in arr:
                if len(row) < 6:
                    continue
                try:
                    out.append((float(row[1]), float(row[2]), float(row[3]),
                                float(row[4]), float(row[5])))
                except Exception:
                    continue
            if out:
                return out
        except Exception:
            continue
    return _sina_kline(code, count)


def _facts(code):
    """拉取近 200 天日线并计算技术指标。优先腾讯(快)，失败回退 akshare。"""
    o = c = h = l = v = None
    raw = _tencent_kline(code, 200)
    if len(raw) >= 30:
        o = [x[0] for x in raw]
        c = [x[1] for x in raw]
        h = [x[2] for x in raw]
        l = [x[3] for x in raw]
        v = [x[4] for x in raw]
    else:
        df = None
        for i in range(2):
            try:
                import akshare as ak
                end = datetime.now().strftime("%Y%m%d")
                start = (datetime.now() - timedelta(days=160)).strftime("%Y%m%d")
                df = ak.stock_zh_a_hist(symbol=code, period="daily",
                                        start_date=start, end_date=end,
                                        adjust="qfq")
                if df is not None and len(df):
                    break
            except Exception:
                time.sleep(0.8 * (i + 1))
        if df is None or len(df) < 30:
            return None
        try:
            o = df["开盘"].astype(float).tolist()
            c = df["收盘"].astype(float).tolist()
            h = df["最高"].astype(float).tolist()
            l = df["最低"].astype(float).tolist()
            v = df["成交量"].astype(float).tolist()
        except Exception:
            return None
    if not c or len(c) < 30:
        return None
    try:
        n = len(c)
        ma5, ma10, ma20 = (float(sum(c[-k:]) / k) for k in (5, 10, 20))
        trend = ("多头" if c[-1] > ma5 > ma10 > ma20 else
                 "空头" if c[-1] < ma5 < ma10 < ma20 else "震荡")
        d = [c[i] - c[i - 1] for i in range(1, n)][-14:]
        gain = sum(x for x in d if x > 0) / 14
        loss = sum(-x for x in d if x < 0) / 14
        rsi = 100 - 100 / (1 + gain / loss) if loss > 0 else 100
        e12 = e26 = c[0]
        dif = dea = 0.0
        for i in range(1, n):
            e12 = c[i] * 2 / 13 + e12 * 11 / 13
            e26 = c[i] * 2 / 27 + e26 * 25 / 27
            dif = e12 - e26
            dea = dif * 2 / 10 + dea * 8 / 10
        vol_ratio = (float(sum(v[-5:]) / 5) / float(sum(v[-10:-5]) / 5)
                     if n >= 10 and sum(v[-10:-5]) > 0 else 1.0)
        hh60, ll60 = float(max(h[-60:])), float(min(l[-60:]))
        pos60 = ((c[-1] - ll60) / (hh60 - ll60) * 100) if hh60 > ll60 else 50
        pct5 = (c[-1] / c[-6] - 1) * 100 if n >= 6 else 0
        limits = [1 if c[i] / c[i - 1] - 1 >= 0.095 else 0
                  for i in range(1, n)]
        limit5 = sum(limits[-5:])
        boards = 0
        for x in reversed(limits):
            if x:
                boards += 1
            else:
                break
        cost = profit = None
        try:
            try:
                from ui.chip_cost import compute_main_cost
            except Exception:
                from src.ui.chip_cost import compute_main_cost
            _cst = compute_main_cost(o, h, l, c, v)
            if _cst["main"][-1] == _cst["main"][-1]:
                cost = float(_cst["main"][-1])
            if _cst["profit"][-1] == _cst["profit"][-1]:
                profit = float(_cst["profit"][-1])
        except Exception:
            pass
        return {"now": float(c[-1]), "ma5": ma5, "ma10": ma10, "ma20": ma20,
                "trend": trend, "rsi": rsi, "dif": dif, "dea": dea,
                "macd": (dif - dea) * 2, "vol_ratio": vol_ratio,
                "pos60": pos60, "pct5": pct5, "limit5": limit5,
                "boards": boards, "pct": float(c[-1] / c[-2] - 1) * 100,
                "cost": cost, "profit": profit}
    except Exception:
        return None


_BASIC_CACHE = {}


def _basic_info(code):
    """行业/市值：市值取腾讯快照，行业取 akshare(单次，失败即降级)。"""
    code = str(code).zfill(6)
    cached = _BASIC_CACHE.get(code)
    if cached:
        return dict(cached)
    info = {"industry": "-", "cap": 0}
    try:
        q = _quote_detail(code)
        if q.get("cap"):
            info["cap"] = q["cap"]
    except Exception:
        pass
    try:
        import akshare as ak
        df = ak.stock_individual_info_em(symbol=code)
        kv = dict(zip(df["item"], df["value"]))
        ind = str(kv.get("行业", "") or "-").strip() or "-"
        if ind and ind.lower() != "nan":
            info["industry"] = ind
        cap = kv.get("总市值") or 0
        try:
            cap = float(cap) / 1e8
            if cap:
                info["cap"] = cap
        except Exception:
            pass
    except Exception:
        pass
    _BASIC_CACHE[code] = dict(info)
    return info


def _mood_score(items, name, code, mentions):
    rel = [it for it in items
           if name in (it.get("title", "") + it.get("content", ""))
           or code in (it.get("title", "") + it.get("content", ""))]
    pos = neg = 0
    for it in rel:
        t = it.get("title", "") + it.get("content", "")
        pos += sum(t.count(w) for w in POS_WORDS)
        neg += sum(t.count(w) for w in NEG_WORDS)
    if pos > neg * 1.5 and mentions >= 2:
        return 88, f"高涨（正{pos}/负{neg}，{len(rel)}条）"
    if neg > pos:
        return 32, f"谨慎（正{pos}/负{neg}，{len(rel)}条）"
    return 60, f"中性（正{pos}/负{neg}，{len(rel)}条）"


def _rule_verdict(name, f):
    """返回 (符合/中性/不符合, 说明)。"""
    if name == "均线":
        if f["trend"] == "多头":
            return "符合", "均线多头排列"
        if f["trend"] == "空头":
            return "不符合", "均线空头排列"
        return "中性", "均线交织"
    if name == "MACD":
        if f["dif"] > f["dea"] and f["macd"] > 0:
            return "符合", "MACD 金叉红柱"
        if f["dif"] < f["dea"]:
            return "不符合", "MACD 死叉"
        return "中性", "MACD 动能待确认"
    if name == "RSI":
        return (("符合", f"RSI {f['rsi']:.0f} 健康")
                if 30 <= f["rsi"] <= 70 else
                ("不符合", f"RSI {f['rsi']:.0f} 偏极端"))
    if name == "量能":
        if f["vol_ratio"] >= 1.2:
            return "符合", f"近5日量比 {f['vol_ratio']:.2f}，放量"
        if f["vol_ratio"] < 0.8:
            return "中性", f"近5日量比 {f['vol_ratio']:.2f}，缩量"
        return "中性", f"近5日量比 {f['vol_ratio']:.2f}"
    if name == "位置":
        if f["pos60"] > 88:
            return "不符合", f"60日分位 {f['pos60']:.0f}%，高位"
        if f["pos60"] < 35:
            return "符合", f"60日分位 {f['pos60']:.0f}%，低位"
        return "中性", f"60日分位 {f['pos60']:.0f}%"
    if name == "打板":
        if f["limit5"] > 0:
            return "符合", f"近5日 {f['limit5']} 个涨停，当前 {f['boards']} 连板"
        return "不符合", "近5日无涨停"
    return "中性", ""


_SKILL_RULES = (
    ("均线", ("均线", "多头", "趋势", "5日", "10日", "20日")),
    ("MACD", ("macd", "金叉", "死叉", "动能")),
    ("RSI", ("rsi", "超买", "超卖")),
    ("量能", ("放量", "缩量", "量能", "换手", "量比", "成交额")),
    ("位置", ("低位", "高位", "位置", "分位", "低位启动")),
    ("打板", ("涨停", "首板", "连板", "打板", "晋级", "反包")),
)


def _load_skills(limit=3):
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            rows = conn.execute(
                "SELECT author, skill_content FROM zuxun_hotmoney_skills "
                "WHERE COALESCE(scope,'游资')='游资' "
                "ORDER BY id DESC").fetchall()
        except sqlite3.OperationalError:
            rows = conn.execute(
                "SELECT author, skill_content FROM zuxun_hotmoney_skills "
                "ORDER BY id DESC").fetchall()
        conn.close()
    except Exception:
        return []
    scored = []
    for a, c in rows:
        a, c = (a or "佚名"), (c or "")
        if not c.strip() or any(k in a for k in JUNK_TITLE):
            continue
        low = c.lower()
        s = sum(1 for _n, kws in _SKILL_RULES
                if any(k.lower() in low for k in kws))
        s += sum(1 for k in ("妖股", "龙头", "连板", "打板", "低吸")
                 if k in c)
        if s:
            scored.append((s, a, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [(a, c) for _s, a, c in scored[:limit]]


def _skill_score(skills, f):
    if not skills:
        return None, ""
    vals = []
    for a, c in skills:
        low = c.lower()
        matched = [(n, kws) for n, kws in _SKILL_RULES
                   if any(k.lower() in low for k in kws)]
        if not matched:
            continue
        ok = sum(1 for n, _k in matched if _rule_verdict(n, f)[0] == "符合")
        bad = sum(1 for n, _k in matched if _rule_verdict(n, f)[0] == "不符合")
        vals.append((ok + 0.5 * (len(matched) - ok - bad)) / len(matched))
    return (round(sum(vals) / len(vals) * 100) if vals else None,
            "、".join(a for a, _c in skills))


def _xinfa_score(f, mentions, rank):
    checks = (
        ("主线热度", mentions >= 3),
        ("龙头低位", rank <= 3),
        ("强者恒强", f["pct5"] > 6),
        ("量价配合", f["vol_ratio"] >= 1.0),
        ("不追高位", f["pos60"] < 88),
    )
    ok = sum(1 for _n, v in checks if v)
    return round(ok / len(checks) * 100), checks


def _score_stocks(top, counter, items, name_map, skills, log, step,
                  cancel=None):
    rows = []
    codes = {v: k for k, v in name_map.items()}
    total = max(1, len(top))
    for i, (name, cnt) in enumerate(top, 1):
        if cancel is not None and cancel.is_set():
            log("⏹ 已终止评分")
            break
        code = name_map.get(name)
        if not code:
            continue
        step(60 + int(i / total * 30), f"正在评分 {name}({code}) …")
        log(f"  ⏳ {name}({code}) 拉取K线与基本面…")
        f = _facts(code)
        if not f:
            log(f"  ⚠ {name} K线不足，跳过评分")
            continue
        info = _basic_info(code)
        xinfa, checks = _xinfa_score(f, cnt, i)
        skill, skill_names = _skill_score(skills, f)
        mood, mood_txt = _mood_score(items, name, code, cnt)
        hot = min(100, cnt * 8)
        parts = [(xinfa, 0.35), (mood, 0.15), (hot, 0.20)]
        if skill is not None:
            parts.append((skill, 0.30))
        total_score = round(sum(v * w for v, w in parts)
                            / sum(w for _v, w in parts))
        rows.append({
            "name": name, "code": code, "mentions": cnt,
            "limit5": f["limit5"], "boards": f["boards"],
            "pct5": f["pct5"], "pos60": f["pos60"],
            "xinfa": xinfa, "skill": skill, "skill_names": skill_names,
            "mood": mood, "mood_txt": mood_txt, "hot": hot,
            "total": total_score, "checks": checks,
            "industry": info["industry"], "cap": info["cap"],
            "trend": f["trend"], "now": f["now"], "pct": f["pct"],
            "facts": f,
        })
        log(f"  ⭐ {name} 综合 {total_score}（心法 {xinfa} / "
            f"Skill {skill if skill is not None else '-'} / 情绪 {mood}）")
        if len(rows) >= 12:
            break
    rows.sort(key=lambda r: r["total"], reverse=True)
    return rows


# ══════════════════════ 🧭 妖股接力判别 ══════════════════════

_DISC_MOOD_ADJ = {"高潮": 4, "分歧": 0, "退潮": -8, "冰点": -12}


def discriminate_stock(code, name="", mood="分歧"):
    """五维判别：龙头基因 / 今日承接 / 量能健康 / 位置趋势 / 筹码资金。

    用于区分「能接力的妖股」与「一日游/高位坑」。
    """
    f = _facts(code)
    if not f:
        return {"ok": False, "code": code, "name": name or code,
                "error": "K线数据不足"}
    gap = cpos = None
    raw = _tencent_kline(code, 6)
    if len(raw) >= 2:
        prev = raw[-2][1]
        o_, c_, h_, l_ = raw[-1][:4]
        if prev > 0 and h_ > l_:
            gap = (o_ / prev - 1) * 100
            cpos = (c_ - l_) / (h_ - l_) * 100
    q = _spot_tencent([code]).get(code) or ("", 0, 0, 0, 0, 0)
    nm, price, pct, turn, amt, vr = q
    name = name or nm or code
    if not price:
        price = f["now"]
    if not pct:
        pct = f["pct"]
    boards, limit5 = f["boards"], f["limit5"]
    trend, pos60 = f["trend"], f["pos60"]
    macd = f["macd"]
    profit, cost = f.get("profit"), f.get("cost")
    reasons, parts = [], []

    # ① 龙头基因 30 分
    base1 = 12 if (boards == 0 and limit5 >= 1) else {0: 6, 1: 16, 2: 24}.get(boards, 28)
    s1 = min(30, base1 + min(8, limit5 * 2))
    if boards >= 3:
        reasons.append(f"+ 高度板（{boards} 连板），龙头基因强")
    elif boards == 2:
        reasons.append("+ 2 连板晋级中，有人气基础")
    elif boards == 1:
        reasons.append("+ 首板，需看次日能否弱转强")
    elif limit5 >= 1:
        reasons.append(f"+ 近5日 {limit5} 个涨停，有资金记忆")
    else:
        reasons.append("- 无连板，妖股属性弱")
    parts.append(("龙头基因", s1, 30, f"{boards}连板/5日{limit5}板"))

    # ② 今日承接 25 分
    s2 = 8
    if gap is not None:
        if -1 <= gap <= 4:
            s2 += 7
            reasons.append(f"+ 高开 {gap:+.1f}%，开盘承接健康")
        elif gap > 7:
            s2 += 1
            reasons.append(f"- 高开 {gap:+.1f}%，兑现压力大")
        elif gap < -3:
            reasons.append(f"- 低开 {gap:+.1f}%，承接弱")
        else:
            s2 += 4
    if pct > 0:
        s2 += 6
        reasons.append(f"+ 日内红盘 {pct:+.2f}%")
    elif pct < -2:
        s2 -= 6
        reasons.append(f"- 日内翻绿 {pct:+.2f}%，分歧转弱")
    if cpos is not None:
        if cpos >= 70:
            s2 += 6
            reasons.append("+ 收在日内高位，尾盘强")
        elif cpos < 10:
            s2 -= 6
            reasons.append("- 收在日内最低，承接极弱")
        elif cpos < 30:
            s2 -= 3
            reasons.append("- 收在日内低位，冲高回落")
    s2 = max(0, min(25, s2))
    parts.append(("今日承接", s2, 25,
                  f"开{gap:+.1f}%/收{cpos:.0f}%" if gap is not None else "盘前无数据"))

    # ③ 量能健康 20 分
    s3 = 6
    if turn:
        if 5 <= turn <= 25:
            s3 += 8
            reasons.append(f"+ 换手 {turn:.1f}%，量能健康")
        elif turn > 40:
            s3 += 1
            reasons.append(f"- 换手 {turn:.1f}%，过热易炸板")
        else:
            s3 += 4
    else:
        s3 += 4
    if vr:
        if 1.2 <= vr <= 3:
            s3 += 6
            reasons.append(f"+ 量比 {vr:.2f}，温和放量")
        elif vr > 8:
            reasons.append(f"- 量比 {vr:.2f}，爆量分歧，警惕出货")
        elif vr > 5:
            s3 += 1
            reasons.append(f"- 量比 {vr:.2f}，放量偏大")
        else:
            s3 += 3
    parts.append(("量能健康", min(20, s3), 20,
                  f"换手{turn:.1f}%/量比{vr:.2f}"))

    # ④ 位置趋势 15 分
    s4 = 0
    if trend == "多头":
        s4 += 7
        reasons.append("+ 均线多头排列")
    elif trend == "空头":
        reasons.append("- 均线空头，逆势勿追")
    else:
        s4 += 3
    if 40 <= pos60 <= 85:
        s4 += 8
        reasons.append(f"+ 60日位置 {pos60:.0f}%，主升区间")
    elif pos60 > 95:
        reasons.append(f"- 60日位置 {pos60:.0f}%，高位风险")
    else:
        s4 += 4
    _ = macd
    parts.append(("位置趋势", min(15, s4), 15,
                  f"{trend}/位置{pos60:.0f}%"))

    # ⑤ 筹码资金 10 分
    s5 = 5
    if profit is not None:
        if 30 <= profit <= 75:
            s5 = 8
            reasons.append(f"+ 获利盘 {profit:.0f}%，抛压可控")
        elif profit > 90:
            s5 = 2
            reasons.append(f"- 获利盘 {profit:.0f}%，随时兑现")
        else:
            s5 = 6
    if cost and price and cost > 0:
        d_ = (price / cost - 1) * 100
        if d_ <= 12:
            s5 += 2
            reasons.append(f"+ 距主力成本 {d_:+.1f}%，安全垫足")
        elif d_ > 25:
            reasons.append(f"- 距主力成本 {d_:+.1f}%，追高风险")
    parts.append(("筹码资金", min(10, s5), 10,
                  f"获利盘{profit:.0f}%" if profit is not None else "—"))

    score = max(0, min(100, round(sum(p[1] for p in parts)
                                  + _DISC_MOOD_ADJ.get(mood, 0))))
    verdict = ("接力（强）" if score >= 75 else
               "可接力（等回踩）" if score >= 60 else
               "观察" if score >= 45 else "放弃")
    return {"ok": True, "code": code, "name": name, "price": price,
            "pct": pct, "turn": turn, "vr": vr, "boards": boards,
            "limit5": limit5, "trend": trend, "pos60": pos60,
            "score": score, "verdict": verdict, "parts": parts,
            "reasons": reasons, "mood": mood, "gap": gap, "cpos": cpos}


def _disc_lines(r):
    if not r.get("ok"):
        return [(f"❌ {r.get('name')}：{r.get('error')}", "warn")]
    out = [(f"{r['name']}({r['code']})  判别 {r['score']} 分 · "
            f"{r['verdict']}", "score"),
           (f"现价 {r['price']:.2f}  今日 {r['pct']:+.2f}%  "
            f"换手 {r['turn']:.1f}%  量比 {r['vr']:.2f}", "body"),
           (f"连板 {r['boards']}｜5日涨停 {r['limit5']}｜{r['trend']}｜"
            f"60日位置 {r['pos60']:.0f}%｜情绪 {r['mood']}", "body"),
           ("── 分项得分 ──", "h2")]
    for label, val, mx, note in r["parts"]:
        out.append((f"{label}：{val}/{mx}（{note}）", "body"))
    out.append(("── 判别理由 ──", "h2"))
    for s in r["reasons"]:
        out.append((s, "up" if s.startswith("+")
                    else "down" if s.startswith("-") else "body"))
    return out


def _disc_compare_lines(a, b):
    if not (a.get("ok") and b.get("ok")):
        return [("两只都判别成功后，才能对比", "warn")]
    out = [(f"⚖ {a['name']}（{a['score']}分 {a['verdict']}）  vs  "
            f"{b['name']}（{b['score']}分 {b['verdict']}）", "score"),
           ("指标            A            B", "h2")]
    for label, k in (("综合评分", "score"), ("连板", "boards"),
                     ("5日涨停", "limit5"), ("今日涨幅", "pct"),
                     ("换手%", "turn"), ("量比", "vr"),
                     ("60日位置", "pos60")):
        out.append((f"{label:<8}{a[k]:>10}   {b[k]:>10}", "body"))
    out.append(("── 核心差异 ──", "h2"))
    diffs = []
    for idx, (label, _v, _m, _n) in enumerate(a["parts"]):
        va = a["parts"][idx][1]
        vb = b["parts"][idx][1]
        if abs(va - vb) >= 4:
            win = a["name"] if va > vb else b["name"]
            diffs.append(f"· {label}：{win} 占优（{va} vs {vb}）")
    out.extend((d, "body") for d in diffs[:5])
    out.append(("── 结论 ──", "h2"))
    strong = a if a["score"] >= b["score"] else b
    weak = b if strong is a else a
    out.append((f"{strong['name']} 更符合接力条件（{strong['verdict']}）；"
                f"{weak['name']} 风险更高（{weak['verdict']}）", "up"))
    for r_ in weak["reasons"]:
        if r_.startswith("-"):
            out.append((f"{weak['name']} 减分项：{r_[2:]}", "down"))
    return out


# ══════════════════════════ 富文本与板块共振 ══════════════════════════

_TAG_SPECS = {
    "title": {"font": ("PingFang SC", 17, "bold"), "foreground": "#4A148C"},
    "h1": {"font": ("PingFang SC", 16, "bold"), "foreground": "#1B5E20"},
    "h2": {"font": ("PingFang SC", 13, "bold"), "foreground": "#4527A0"},
    "big": {"font": ("PingFang SC", 13, "bold"), "foreground": "#263238"},
    "big_red": {"font": ("PingFang SC", 20, "bold"), "foreground": "#C62828"},
    "big_orange": {"font": ("PingFang SC", 19, "bold"), "foreground": "#EF6C00"},
    "big_gray": {"font": ("PingFang SC", 19, "bold"), "foreground": "#616161"},
    "big_green": {"font": ("PingFang SC", 19, "bold"), "foreground": "#2E7D32"},
    "big_blue": {"font": ("PingFang SC", 19, "bold"), "foreground": "#1565C0"},
    "score": {"font": ("PingFang SC", 15, "bold"), "foreground": "#E65100"},
    "up": {"font": ("PingFang SC", 12, "bold"), "foreground": "#C62828"},
    "down": {"font": ("PingFang SC", 12, "bold"), "foreground": "#2E7D32"},
    "flat": {"font": ("PingFang SC", 12), "foreground": "#757575"},
    "kw": {"font": ("PingFang SC", 12, "bold"), "foreground": "#6A1B9A"},
    "sect": {"font": ("PingFang SC", 12, "bold"), "foreground": "#1565C0"},
    "body": {"font": ("PingFang SC", 11), "foreground": "#263238"},
    "sub": {"font": ("PingFang SC", 10), "foreground": "#546E7A"},
    "warn": {"font": ("PingFang SC", 10), "foreground": "#8D6E63"},
    "sep": {"font": ("PingFang SC", 10), "foreground": "#B0BEC5"},
}


def _setup_text_tags(widget):
    for tag, kw in _TAG_SPECS.items():
        try:
            widget.tag_configure(tag, **kw)
        except Exception:
            pass


# 资讯分析面板专用彩色标签
_NA_TAG_SPECS = {
    "na_title": {"font": ("PingFang SC", 16, "bold"), "foreground": "#4A148C"},
    "na_h": {"font": ("PingFang SC", 12, "bold"), "foreground": "#00695C"},
    "na_body": {"font": ("PingFang SC", 12), "foreground": "#263238"},
    "na_bull": {"font": ("PingFang SC", 12, "bold"), "foreground": "#C62828"},
    "na_bear": {"font": ("PingFang SC", 12, "bold"), "foreground": "#2E7D32"},
    "na_neutral": {"font": ("PingFang SC", 12), "foreground": "#546E7A"},
    "na_stock": {"font": ("PingFang SC", 12, "bold"), "foreground": "#1565C0"},
    "na_sect": {"font": ("PingFang SC", 12, "bold"), "foreground": "#6A1B9A"},
    "na_strong": {"font": ("PingFang SC", 12, "bold"), "foreground": "#D84315"},
    "na_mid": {"font": ("PingFang SC", 12, "bold"), "foreground": "#EF6C00"},
    "na_weak": {"font": ("PingFang SC", 12), "foreground": "#757575"},
    "na_small": {"font": ("PingFang SC", 10), "foreground": "#78909C"},
    "na_link": {"font": ("PingFang SC", 10, "underline"),
                "foreground": "#0277BD"},
}


def _setup_na_tags(widget):
    for tag, kw in _NA_TAG_SPECS.items():
        try:
            widget.tag_configure(tag, **kw)
        except Exception:
            pass


def _na_insight_prompt(lines, freq, market):
    return f"""你是资深 A 股主线与情绪周期分析师。下面是近期采集资讯的逐条 AI 解读摘要、
关联个股提及频次，以及当日大盘盘面信息。请做整体研判，只输出一个 JSON 对象。

JSON 结构：
{{
  "主线名称": "一句话概括当前最强主线（没有就写 无明显主线）",
  "主线判断": "大规模主线 或 中等题材 或 小行情 或 无明显主线",
  "板块": [{{"板块": "板块名", "方向": "利好/利空", "强度": "强/中/弱",
             "逻辑": "一句话催化逻辑", "代表个股": ["名称(代码)"]}}],
  "个股排序": [{{"名称": "", "代码": "", "提及次数": 0,
                "角色": "龙头/中军/跟风", "方向": "利好/利空/中性",
                "理由": "一句话理由（含涨停/连板/市值/资金特征）"}}],
  "判断依据": "为什么是大规模主线或小行情，结合频次、板块扩散度与大盘环境",
  "大盘环境": "结合涨跌家数、情绪周期、指数强弱，40~80字",
  "操作建议": ["", ""],
  "风险提示": ""
}}

要求：
- 个股按重要性排序，最多 10 只；只能使用下面出现过的个股，禁止编造代码。
- 角色判定：龙头=板块内最强、率先涨停/连板的核心票；中军=大市值/权重、跟随龙头稳定军心；跟风=脉冲补涨。
- 如果资讯集中在少数板块且频次高、扩散广，倾向「大规模主线」；只涉及个别个股或单日脉冲，倾向「小行情」。

【资讯摘要】
{lines}

【关联个股提及频次】
{freq}

【大盘盘面】
{market or '（暂无盘面数据）'}
"""


def _na_parse_insight(raw):
    """解析整体研判 JSON。"""
    text = (raw or "").strip()
    data = {}
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        for cand in (m.group(0), re.sub(r"```(?:json)?|```", "", m.group(0))):
            try:
                data = json.loads(cand)
                if isinstance(data, dict) and data:
                    break
            except Exception:
                data = {}
    if not isinstance(data, dict):
        data = {}
    return {
        "主线名称": str(data.get("主线名称") or "").strip(),
        "主线判断": str(data.get("主线判断") or "").strip(),
        "板块": data.get("板块") if isinstance(data.get("板块"), list) else [],
        "个股排序": (data.get("个股排序")
                   if isinstance(data.get("个股排序"), list) else []),
        "判断依据": str(data.get("判断依据") or "").strip(),
        "大盘环境": str(data.get("大盘环境") or "").strip(),
        "操作建议": (data.get("操作建议")
                   if isinstance(data.get("操作建议"), list) else []),
        "风险提示": str(data.get("风险提示") or "").strip(),
        "raw": text,
    }


def _rich(widget, parts):
    """parts: [(text, tag), ...] 写入 Text/ScrolledText。"""
    try:
        widget.config(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        for text, tag in parts:
            widget.insert(tk.END, text, (tag,) if tag else ())
        widget.config(state=tk.DISABLED)
    except Exception:
        pass


SECTOR_ETFS = (
    ("512760", "sh", "芯片ETF"), ("159819", "sz", "人工智能ETF"),
    ("515880", "sh", "通信ETF"), ("562500", "sh", "机器人ETF"),
    ("159667", "sz", "工业母机ETF"), ("515230", "sh", "软件ETF"),
    ("517120", "sh", "新能源车ETF"), ("561910", "sh", "电池ETF"),
    ("159857", "sz", "光伏ETF"), ("512400", "sh", "有色ETF"),
    ("516780", "sh", "稀土ETF"), ("516020", "sh", "化工ETF"),
    ("515220", "sh", "煤炭ETF"), ("159928", "sz", "消费ETF"),
    ("515170", "sh", "食品饮料ETF"), ("512690", "sh", "酒ETF"),
    ("561120", "sh", "家电ETF"), ("512010", "sh", "医药ETF"),
    ("159992", "sz", "创新药ETF"), ("560080", "sh", "中药ETF"),
    ("512880", "sh", "证券ETF"), ("512800", "sh", "银行ETF"),
    ("510880", "sh", "红利ETF"), ("518880", "sh", "黄金ETF"),
    ("159869", "sz", "游戏ETF"), ("512980", "sh", "传媒ETF"),
    ("512660", "sh", "军工ETF"), ("512200", "sh", "房地产ETF"),
    ("516760", "sh", "养殖ETF"),
)

_SECTOR_CACHE = {"ts": 0.0, "data": None}


def _scan_sector_resonance(force=False):
    """扫描板块ETF 周/日/60分 MACD 红柱共振；结果缓存 10 分钟。"""
    now = time.time()
    if (not force) and _SECTOR_CACHE["data"] is not None \
            and now - _SECTOR_CACHE["ts"] < 600:
        return _SECTOR_CACHE["data"]
    try:
        from ui.dialog_market_climate import (
            _analyze_60min, _analyze_daily, _analyze_weekly)
    except Exception:
        try:
            from src.ui.dialog_market_climate import (
                _analyze_60min, _analyze_daily, _analyze_weekly)
        except Exception:
            return []
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def _one(code, prefix, name):
        try:
            r60 = _analyze_60min(code, prefix, name)
            rd = _analyze_daily(code, prefix, name)
            rw = _analyze_weekly(code, prefix, name)
            return {"name": name, "code": code,
                    "w": (bool(rw.get("bar_pos")) if rw.get("ok") else None),
                    "d": (bool(rd.get("bar_pos")) if rd.get("ok") else None),
                    "m60": (bool(r60.get("bar_pos")) if r60.get("ok") else None)}
        except Exception:
            return None

    out = []
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(_one, c, p, n) for c, p, n in SECTOR_ETFS]
        for f in as_completed(futs):
            r = f.result()
            if r:
                out.append(r)

    def _score(r):
        return ((3 if r["w"] else 0) + (2 if r["d"] else 0) +
                (1 if r["m60"] else 0))

    out.sort(key=_score, reverse=True)
    _SECTOR_CACHE["data"] = out
    _SECTOR_CACHE["ts"] = time.time()
    return out


# ══════════════════════════ 界面 ══════════════════════════

# ══════════════════════ 资讯分析（逐条 AI 解读）══════════════════════

def _na_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS yaogu_news_analysis(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        link TEXT NOT NULL DEFAULT '',
        ts TEXT,
        source TEXT,
        senti TEXT,
        level TEXT,
        stocks TEXT,
        result TEXT,
        created_at TEXT,
        UNIQUE(title, link)
    )""")
    conn.commit()
    return conn


def _na_prompt(it):
    body = (it.get("content") or "").strip()
    return f"""请解读下面这条 A 股资讯，只输出一个 JSON 对象（不要 markdown 代码块、不要多余文字）。

JSON 结构：
{{
  "解读": "80~150字通俗解读，说明事件本质、关键数据与影响对象",
  "关联个股": [{{"名称": "股票简称", "代码": "6位代码", "逻辑": "一句话受益/受损逻辑"}}],
  "方向": "利好 或 利空 或 中性",
  "级别": "强 或 中 或 弱",
  "影响": "对板块/大盘的传导路径，60字内",
  "风险": "不确定性或证伪条件，40字内"
}}

要求：只列真正相关的 A 股个股（1~5 只），不确定代码就写空字符串，禁止编造代码。

资讯标题：{it.get('title', '')}
发布时间：{it.get('published', '')}
来源：{it.get('source', '')}
链接：{it.get('link', '')}
正文摘要：{body[:1800] if body else '（未抓取到正文，请基于标题与常识谨慎解读）'}
"""


def _na_fetch_body(link, limit=1800):
    """抓取资讯正文摘要，失败返回空串。"""
    try:
        import requests
        from bs4 import BeautifulSoup
        r = requests.get(link, timeout=8, headers={
            "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/124.0 Safari/537.36")})
        r.raise_for_status()
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for t in soup(["script", "style", "noscript", "iframe"]):
            t.decompose()
        lines = [ln.strip() for ln in soup.get_text("\n").splitlines()
                 if len(ln.strip()) > 10]
        return "\n".join(lines)[:limit]
    except Exception:
        return ""


def _na_parse(raw):
    """解析 AI 返回的 JSON，容错处理。"""
    text = (raw or "").strip()
    data = {}
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        for cand in (m.group(0), re.sub(r"```(?:json)?|```", "", m.group(0))):
            try:
                data = json.loads(cand)
                if isinstance(data, dict) and data:
                    break
            except Exception:
                data = {}
    if not isinstance(data, dict):
        data = {}

    stocks = data.get("关联个股") or data.get("stocks") or []
    names = []
    if isinstance(stocks, list):
        for s in stocks[:5]:
            if isinstance(s, dict):
                nm = str(s.get("名称") or s.get("name") or "").strip()
                cd = str(s.get("代码") or s.get("code") or "").strip()
                if nm:
                    names.append(f"{nm}({cd})" if cd else nm)
            elif s:
                names.append(str(s)[:20])
    elif stocks:
        names = [str(stocks)[:80]]
    stocks_txt = "、".join(names) or "—"

    senti = str(data.get("方向") or data.get("sentiment") or "—").strip()
    for k in ("利好", "利空", "中性"):
        if k in senti:
            senti = k
            break
    level = str(data.get("级别") or data.get("level") or "—").strip()
    for k in ("强", "中", "弱"):
        if level.startswith(k):
            level = k
            break

    return {
        "解读": str(data.get("解读") or data.get("summary") or "").strip(),
        "关联个股": stocks_txt,
        "方向": senti or "—",
        "级别": level or "—",
        "影响": str(data.get("影响") or "").strip(),
        "风险": str(data.get("风险") or "").strip(),
        "raw": text,
    }


def _na_upsert(it, parsed):
    conn = _na_db()
    try:
        conn.execute(
            "INSERT INTO yaogu_news_analysis"
            "(title,link,ts,source,senti,level,stocks,result,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(title,link) DO UPDATE SET"
            " ts=excluded.ts, source=excluded.source, senti=excluded.senti,"
            " level=excluded.level, stocks=excluded.stocks,"
            " result=excluded.result, created_at=excluded.created_at",
            (it.get("title", ""), it.get("link", "") or "",
             it.get("published", ""), it.get("source", ""),
             parsed.get("方向", ""), parsed.get("级别", ""),
             parsed.get("关联个股", ""),
             json.dumps(parsed, ensure_ascii=False),
             datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
    finally:
        conn.close()


def _na_saved(limit=300):
    conn = _na_db()
    try:
        return conn.execute(
            "SELECT ts,title,senti,level,stocks,link,result "
            "FROM yaogu_news_analysis ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
    finally:
        conn.close()


def open_yaogu_scan(parent, mode="yaogu", embed=None):
    cfg = MODES.get(mode, MODES["yaogu"])
    if embed is not None:
        win = embed
    else:
        if _INSTANCE.get(mode) is not None:
            try:
                if _INSTANCE[mode].winfo_exists():
                    _INSTANCE[mode].lift()
                    _INSTANCE[mode].focus_force()
                    return
            except Exception:
                pass

        win = tk.Toplevel(parent)
        _INSTANCE[mode] = win
        win.title(cfg["title"])
        win.geometry("1280x840")
        win.minsize(1000, 680)
        win.configure(bg="#FAFAFA")

    state = {"items": [], "counter": Counter(), "rows": [], "name_map": {},
             "running": False, "stage": "就绪",
             "cancel": threading.Event(), "t0": 0.0,
             "mon_busy": False, "mon_hist": {},
             "mon_alerts": {}, "mon_last": {}, "facts": {},
             "quotes": {}, "quote_busy": set(), "ana_cur": None,
             "sector_busy": False}

    top = tk.Frame(win, bg="#F3E5F5", height=46)
    top.pack(fill=tk.X)
    btn_start = tk.Button(top, text="▶ 开始扫描", bg=cfg["color"], fg="white",
                          font=("", 13, "bold"), relief=tk.FLAT,
                          command=lambda: _start())
    btn_start.pack(side=tk.LEFT, padx=(10, 4), pady=6)
    btn_stop = tk.Button(top, text="■ 终止", bg="#C62828", fg="white",
                         font=("", 13, "bold"), relief=tk.FLAT,
                         state=tk.DISABLED, command=lambda: _stop())
    btn_stop.pack(side=tk.LEFT, padx=(2, 8), pady=6)
    btn_mon = tk.Button(top, text="🔄 刷新监测", bg="#00695C", fg="white",
                        font=("", 13, "bold"), relief=tk.FLAT,
                        state=tk.DISABLED, command=lambda: _refresh_mon())
    btn_mon.pack(side=tk.LEFT, padx=(2, 8), pady=6)
    btn_comp = tk.Button(top, text="🧠 综合判断", bg="#6A1B9A", fg="white",
                         font=("", 13, "bold"), relief=tk.FLAT,
                         state=tk.DISABLED,
                         command=lambda: _comprehensive())
    btn_comp.pack(side=tk.LEFT, padx=(0, 8), pady=6)
    tk.Button(top, text="⚡高频参与", bg="#00897B", fg="white",
              font=("", 12, "bold"), relief=tk.FLAT,
              command=lambda: _hf_participation()).pack(
        side=tk.LEFT, padx=(0, 6), pady=6)
    tk.Button(top, text="🚀 预测大涨", bg="#B71C1C", fg="white",
              font=("", 12, "bold"), relief=tk.FLAT,
              command=lambda: _predict_rise()).pack(
        side=tk.LEFT, padx=(0, 6), pady=6)
    tk.Button(top, text="🐟 个股类比", bg="#1565C0", fg="white",
              font=("", 13, "bold"), relief=tk.FLAT,
              command=lambda: _stock_analog()).pack(
        side=tk.LEFT, padx=(0, 8), pady=6)
    tk.Button(top, text="🎯 低位掘金", bg="#E65100", fg="white",
              font=("", 13, "bold"), relief=tk.FLAT,
              command=lambda: open_low_start(win)).pack(
        side=tk.LEFT, padx=(0, 8), pady=6)
    tk.Button(top, text="📤 提取保存", bg="#00838F", fg="white",
              font=("", 13, "bold"), relief=tk.FLAT,
              command=lambda: _export_watch(win)).pack(
        side=tk.LEFT, padx=(0, 8), pady=6)
    tk.Button(top, text="📁 目录", bg="#455A64", fg="white",
              font=("", 13, "bold"), relief=tk.FLAT,
              command=lambda: _choose_export_dir(win)).pack(
        side=tk.LEFT, padx=(0, 8), pady=6)
    tk.Label(top, text="关键词:", bg="#F3E5F5", fg="#4A148C",
             font=("", 12, "bold")).pack(side=tk.LEFT)
    kw_var = tk.StringVar(value=cfg["kw"])
    tk.Entry(top, textvariable=kw_var, font=("", 12), width=26,
             bg="white", fg="black").pack(side=tk.LEFT, padx=6, pady=6)
    status_var = tk.StringVar(value=f"就绪：点「开始扫描」抓取{cfg['prefix']}资讯")
    tk.Label(top, textvariable=status_var, bg="#F3E5F5", fg="#6A1B9A",
             font=("", 12)).pack(side=tk.LEFT, padx=8)
    prog = ttk.Progressbar(top, mode="determinate", length=150)
    prog.pack(side=tk.RIGHT, padx=10, pady=10)

    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 0))

    # ── 资讯采集 ──
    tab_news = tk.Frame(nb, bg="white")
    nb.add(tab_news, text=" 📰 资讯采集 ")
    news_bar = tk.Frame(tab_news, bg="#E3F2FD")
    news_bar.pack(fill=tk.X)
    tk.Button(news_bar, text="📂 从资讯库获取", bg="#1565C0", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _news_from_library()).pack(
        side=tk.LEFT, padx=6, pady=3)
    tk.Label(news_bar,
             text="盘后重复查看：直接载入已存资讯，不再联网抓取；"
                  "分析时会自动复用已有结果",
             bg="#E3F2FD", fg="#1565C0",
             font=("", 10)).pack(side=tk.LEFT, padx=6)
    cols = ("time", "source", "title", "link")
    tv_news = ttk.Treeview(tab_news, columns=cols, show="headings",
                           height=16)
    for c, t, w in (("time", "时间", 130), ("source", "来源", 110),
                    ("title", "标题", 760), ("link", "链接", 240)):
        tv_news.heading(c, text=t)
        tv_news.column(c, width=w, anchor="w")
    sb1 = ttk.Scrollbar(tab_news, orient=tk.VERTICAL,
                        command=tv_news.yview)
    tv_news.configure(yscrollcommand=sb1.set)
    sb1.pack(side=tk.RIGHT, fill=tk.Y)
    tv_news.pack(fill=tk.BOTH, expand=True)
    tv_news.tag_configure("hot", foreground="#C62828")
    tv_news.bind("<Double-1>", lambda e: _open_link(tv_news))

    # ── 资讯分析（逐条 AI 解读）──
    tab_nana = tk.Frame(nb, bg="white")
    nb.add(tab_nana, text=" 🧠 资讯分析 ")
    na_bar = tk.Frame(tab_nana, bg="#EDE7F6")
    na_bar.pack(fill=tk.X)
    na_status = tk.StringVar(value="选中文讯后点「单条/多条分析」，或点「全部分析」逐条解读")
    btn_na_one = tk.Button(na_bar, text="🔍 单条分析", bg="white", fg="black",
                           font=("", 11, "bold"), relief=tk.FLAT,
                           highlightbackground="#6A1B9A",
                           highlightthickness=2, cursor="hand2",
                           command=lambda: _na_run("one"))
    btn_na_one.pack(side=tk.LEFT, padx=(6, 3), pady=4)
    btn_na_multi = tk.Button(na_bar, text="📚 多条分析", bg="white", fg="black",
                             font=("", 11, "bold"), relief=tk.FLAT,
                             highlightbackground="#1565C0",
                             highlightthickness=2, cursor="hand2",
                             command=lambda: _na_run("multi"))
    btn_na_multi.pack(side=tk.LEFT, padx=3, pady=4)
    btn_na_all = tk.Button(na_bar, text="⚡ 全部分析", bg="#6A1B9A", fg="white",
                           font=("", 11, "bold"), relief=tk.FLAT,
                           cursor="hand2", command=lambda: _na_run("all"))
    btn_na_all.pack(side=tk.LEFT, padx=3, pady=4)
    btn_na_stop = tk.Button(na_bar, text="⏹ 停止", bg="#C62828", fg="white",
                            font=("", 11, "bold"), relief=tk.FLAT,
                            state=tk.DISABLED,
                            command=lambda: _na_stop.set())
    btn_na_stop.pack(side=tk.LEFT, padx=3, pady=4)
    tk.Button(na_bar, text="🔗 打开链接", bg="white", fg="black",
              font=("", 11), relief=tk.FLAT,
              highlightbackground="#00838F", highlightthickness=2,
              command=lambda: _na_open_link()).pack(side=tk.LEFT, padx=3, pady=4)
    btn_na_ai = tk.Button(na_bar, text="🤖 AI解读", bg="#EF6C00", fg="white",
                          font=("", 11, "bold"), relief=tk.FLAT,
                          cursor="hand2", command=lambda: _na_global_insight())
    btn_na_ai.pack(side=tk.LEFT, padx=3, pady=4)
    tk.Label(na_bar, textvariable=na_status, bg="#EDE7F6", fg="#4A148C",
             font=("", 10)).pack(side=tk.LEFT, padx=8)

    # ── 第二行：入库 + 字号调节 ──
    na_bar2 = tk.Frame(tab_nana, bg="#F3E5F5")
    na_bar2.pack(fill=tk.X)
    na_db_status = tk.StringVar(value="")
    tk.Button(na_bar2, text="💾 选中入库", bg="#2E7D32", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _na_store("sel")).pack(
        side=tk.LEFT, padx=(6, 3), pady=3)
    tk.Button(na_bar2, text="📥 全部入库", bg="#00695C", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _na_store("all")).pack(
        side=tk.LEFT, padx=3, pady=3)
    auto_db_var = tk.BooleanVar(value=True)
    tk.Checkbutton(na_bar2, text="自动入库", variable=auto_db_var,
                   bg="#F3E5F5", fg="#1B5E20", font=("", 10, "bold"),
                   activebackground="#F3E5F5", selectcolor="#C8E6C9",
                   cursor="hand2").pack(side=tk.LEFT, padx=(8, 2))
    tk.Button(na_bar2, text="📂 资讯库读取", bg="#455A64", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _na_load_library()).pack(
        side=tk.LEFT, padx=3, pady=3)
    tk.Label(na_bar2, textvariable=na_db_status, bg="#F3E5F5",
             fg="#1B5E20", font=("", 10)).pack(side=tk.LEFT, padx=8)

    na_fs = {"left": 10, "right": 15, "mir": 14}
    na_style = ttk.Style()
    na_style.configure("NA.Treeview",
                       font=("PingFang SC", na_fs["left"]),
                       rowheight=na_fs["left"] + 10)
    na_style.configure("NA.Treeview.Heading",
                       font=("PingFang SC", na_fs["left"] + 1, "bold"))
    tk.Button(na_bar2, text="A+", bg="#37474f", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, width=3,
              command=lambda: _na_font(1)).pack(side=tk.RIGHT, padx=2)
    na_fs_lbl = tk.Label(na_bar2, text=str(na_fs["right"]), bg="#F3E5F5",
                         fg="#4A148C", font=("", 10, "bold"), width=3)
    na_fs_lbl.pack(side=tk.RIGHT)
    tk.Button(na_bar2, text="A-", bg="#37474f", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, width=3,
              command=lambda: _na_font(-1)).pack(side=tk.RIGHT, padx=2)
    tk.Label(na_bar2, text="左表小1号 / 右侧大3号", bg="#F3E5F5",
             fg="#7B1FA2", font=("", 9)).pack(side=tk.RIGHT, padx=6)

    na_pw = tk.PanedWindow(tab_nana, orient=tk.HORIZONTAL, sashwidth=6,
                           bg="#ECEFF1", bd=0)
    na_pw.pack(fill=tk.BOTH, expand=True)
    na_left = tk.Frame(na_pw, bg="white")
    na_pw.add(na_left, minsize=520, stretch="always")
    na_cols = ("time", "title", "senti", "level", "stocks", "link")
    tv_na = ttk.Treeview(na_left, columns=na_cols, show="headings",
                         height=16, style="NA.Treeview")
    for c, t, w in (("time", "时间", 120), ("title", "标题", 430),
                    ("senti", "方向", 60), ("level", "级别", 50),
                    ("stocks", "关联个股", 190), ("link", "链接", 200)):
        tv_na.heading(c, text=t)
        tv_na.column(c, width=w, anchor="w")
    nsb = ttk.Scrollbar(na_left, orient=tk.VERTICAL, command=tv_na.yview)
    tv_na.configure(yscrollcommand=nsb.set)
    nsb.pack(side=tk.RIGHT, fill=tk.Y)
    tv_na.pack(fill=tk.BOTH, expand=True)
    tv_na.tag_configure("bull", foreground="#C62828")
    tv_na.tag_configure("bear", foreground="#2E7D32")
    tv_na.tag_configure("neutral", foreground="#546E7A")
    tv_na.bind("<<TreeviewSelect>>", lambda e: _na_show_selected())
    tv_na.bind("<Double-1>", lambda e: _na_open_link())

    na_right = tk.Frame(na_pw, bg="#FFFDF7", width=520)
    na_pw.add(na_right, minsize=360, stretch="never")
    na_rpw = tk.PanedWindow(na_right, orient=tk.VERTICAL, sashwidth=6,
                            bg="#ECEFF1", bd=0)
    na_rpw.pack(fill=tk.BOTH, expand=True)
    na_text = scrolledtext.ScrolledText(na_rpw, wrap=tk.WORD,
                                        font=("PingFang SC", na_fs["right"]),
                                        bg="#FFFDF7", fg="#263238")
    na_rpw.add(na_text, minsize=160, stretch="always")
    na_text.insert("1.0", "左侧逐条显示 AI 解读结果，选中某条可查看完整分析。")
    na_text.config(state=tk.DISABLED)
    _setup_na_tags(na_text)

    # ── 右下：网页镜像（选中资讯后自动抓取原文）──
    mir = tk.Frame(na_rpw, bg="#F5FAFF")
    na_rpw.add(mir, minsize=200)
    mir_bar = tk.Frame(mir, bg="#E3F2FD")
    mir_bar.pack(fill=tk.X)
    tk.Label(mir_bar, text="🌐 网页镜像", bg="#E3F2FD", fg="#0D47A1",
             font=("", 11, "bold")).pack(side=tk.LEFT, padx=(8, 6))
    mir_status = tk.StringVar(value="选中左侧资讯后自动镜像原文")
    tk.Label(mir_bar, textvariable=mir_status, bg="#E3F2FD", fg="#546E7A",
             font=("", 9), anchor="w").pack(side=tk.LEFT, padx=4)
    tk.Button(mir_bar, text="🔄 重载", bg="#1565C0", fg="white",
              relief=tk.FLAT, font=("", 9, "bold"),
              command=lambda: _mirror_load(_mirror_url["url"])).pack(
        side=tk.RIGHT, padx=4, pady=2)
    tk.Button(mir_bar, text="🔗 浏览器", bg="#455A64", fg="white",
              relief=tk.FLAT, font=("", 9, "bold"),
              command=lambda: (webbrowser.open(_mirror_url["url"])
                               if _mirror_url["url"] else None)).pack(
        side=tk.RIGHT, padx=2, pady=2)
    mir_text = scrolledtext.ScrolledText(mir, wrap=tk.WORD,
                                         font=("PingFang SC", na_fs["mir"]),
                                         bg="#F5FAFF", fg="#263238")
    mir_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 6))
    mir_text.insert("1.0", "网页原文将显示在这里（自动去除导航与广告）。\n"
                           "若页面需登录或为动态加载，内容可能不完整，"
                           "可点「🔗 浏览器」查看原网页。")
    mir_text.config(state=tk.DISABLED)

    _mirror_url = {"url": ""}
    _mq = queue.Queue()

    def _mirror_poll():
        try:
            while True:
                _mq.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            win.after(150, _mirror_poll)
        except Exception:
            pass

    win.after(150, _mirror_poll)

    def _mirror_show(title, body, url, err=""):
        mir_text.config(state=tk.NORMAL)
        mir_text.delete("1.0", "end")
        if title:
            mir_text.insert("end", title + "\n", "t")
            mir_text.tag_configure("t", font=("PingFang SC", 13, "bold"),
                                   foreground="#0D47A1")
            mir_text.insert("end", "─" * 46 + "\n\n")
        if body:
            mir_text.insert("end", body)
            mir_status.set(f"已镜像 · {len(body)} 字")
        else:
            mir_text.insert("end", f"⚠ 镜像失败：{err}\n\n"
                                   f"可点右上「🔗 浏览器」直接查看：{url}")
            mir_status.set("镜像失败，可用浏览器打开")
        mir_text.config(state=tk.DISABLED)

    def _mirror_load(url):
        if not url:
            mir_status.set("该条没有链接")
            return
        _mirror_url["url"] = url
        mir_status.set("正在抓取原文…")
        mir_text.config(state=tk.NORMAL)
        mir_text.delete("1.0", "end")
        mir_text.insert("end", "正在加载：\n" + url)
        mir_text.config(state=tk.DISABLED)

        def work():
            try:
                import requests
                from bs4 import BeautifulSoup
                r = requests.get(url, timeout=12, headers={
                    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X "
                                   "10_15_7) AppleWebKit/605.1.15 "
                                   "(KHTML, like Gecko) Version/17.0 "
                                   "Safari/605.1.15")})
                r.encoding = r.apparent_encoding or r.encoding or "utf-8"
                soup = BeautifulSoup(r.text, "lxml")
                for t in soup(["script", "style", "nav", "footer",
                               "header", "aside", "form"]):
                    t.decompose()
                title = soup.title.get_text(strip=True) if soup.title else ""
                node = (soup.select_one("#ContentBody") or
                        soup.select_one(".article-body") or
                        soup.select_one(".txtinfos") or
                        soup.select_one(".post_content") or
                        soup.select_one("article") or
                        soup.select_one(".content") or soup.body)
                txt = node.get_text("\n", strip=True) if node else ""
                lines = [x.strip() for x in txt.splitlines()
                         if len(x.strip()) > 1]
                body = "\n".join(lines)[:30000]
                if not body:
                    desc = soup.find("meta", attrs={"name": "description"})
                    body = (desc.get("content", "") if desc else "")[:2000]
                _mq.put(lambda: _mirror_show(title, body, url,
                                             "页面为动态加载或无正文"))
            except Exception as e:
                _mq.put(lambda: _mirror_show("", "", url, str(e)[:80]))

        threading.Thread(target=work, daemon=True).start()

    def _na_font(d):
        na_fs["left"] = max(8, min(20, na_fs["left"] + d))
        na_fs["right"] = max(10, min(28, na_fs["right"] + d))
        na_fs["mir"] = max(9, min(26, na_fs["mir"] + d))
        na_style.configure("NA.Treeview",
                           font=("PingFang SC", na_fs["left"]),
                           rowheight=na_fs["left"] + 10)
        na_style.configure("NA.Treeview.Heading",
                           font=("PingFang SC", na_fs["left"] + 1, "bold"))
        na_text.configure(font=("PingFang SC", na_fs["right"]))
        mir_text.configure(font=("PingFang SC", na_fs["mir"]))
        na_fs_lbl.config(text=str(na_fs["right"]))

    _NA_KEYS = ("核心事件", "驱动逻辑", "舆情分析", "股价影响",
                "操作建议", "风险提示", "解读")

    def _na_text(it, parsed):
        parts = [f"标题：{it.get('title', '')}",
                 f"时间：{it.get('published', '')}",
                 f"方向：{parsed.get('方向', '—')} · 级别：{parsed.get('级别', '—')}",
                 f"关联个股：{parsed.get('关联个股', '—')}",
                 f"链接：{it.get('link', '')}"]
        for k in _NA_KEYS:
            val = parsed.get(k)
            if val:
                parts.append(f"【{k}】{val}")
        return "\n".join(parts)

    def _na_record(v):
        title, link = v[1], v[5]
        rec = _na_results.get(f"{title}|{link}") or {}
        return _na_text({"title": title, "published": v[0], "link": link},
                        rec.get("parsed") or {})

    def _na_parse_saved(txt):
        """把资讯库里保存的文本还原成分析字典。"""
        p = {}
        for line in str(txt or "").splitlines():
            if line.startswith("标题："):
                p["_title"] = line[3:]
            elif line.startswith("链接："):
                p["_link"] = line[3:]
            elif line.startswith("方向："):
                seg = line[3:]
                if " · 级别：" in seg:
                    d, lv = seg.split(" · 级别：", 1)
                    p["方向"], p["级别"] = d, lv
                else:
                    p["方向"] = seg
            elif line.startswith("关联个股："):
                p["关联个股"] = line[5:]
            elif line.startswith("【") and "】" in line:
                k, v = line[1:].split("】", 1)
                if k in _NA_KEYS:
                    p[k] = v
        return p

    def _na_cache_all():
        """已分析过的资讯：妖股分析表 + 资讯库（📰资讯分析）"""
        cache = {}
        try:
            for row in _na_saved(2000):
                ts, title, senti, level, stocks, link, result = row
                try:
                    parsed = json.loads(result or "{}")
                except Exception:
                    parsed = {"解读": result or ""}
                if parsed:
                    cache[f"{title}|{link or ''}"] = parsed
        except Exception:
            traceback.print_exc()
        try:
            from data.db import DB_PATH
            conn = sqlite3.connect(DB_PATH)
            rows = conn.execute(
                "SELECT content FROM news_info WHERE tab_name LIKE "
                "'📰资讯分析%' ORDER BY id DESC LIMIT 3000").fetchall()
            conn.close()
            for (content,) in rows:
                p = _na_parse_saved(content)
                t = p.pop("_title", "")
                l = p.pop("_link", "")
                if t and p:
                    cache.setdefault(f"{t}|{l}", p)
        except Exception:
            traceback.print_exc()
        return cache

    def _na_db_save(it, parsed):
        """单条写入资讯库（同标签同内容去重）"""
        try:
            from data.db import save_news_info_to_db, DB_PATH
        except Exception:
            return False
        tab = f"📰资讯分析｜{datetime.now():%Y-%m-%d}"
        txt = _na_text(it, parsed)
        try:
            conn = sqlite3.connect(DB_PATH)
            dup = conn.execute(
                "SELECT 1 FROM news_info WHERE tab_name=? AND content=?",
                (tab, txt)).fetchone()
            conn.close()
        except Exception:
            dup = None
        if dup:
            return 2          # 已存在，跳过
        try:
            return 1 if save_news_info_to_db(tab, txt) else 0
        except Exception:
            return 0

    def _na_load_library():
        """一键读取资讯库里已分析的资讯：不联网、不调 AI。"""
        try:
            cache = _na_cache_all()
        except Exception:
            traceback.print_exc()
            cache = {}
        if not cache:
            na_status.set("📭 资讯库暂无已分析资讯")
            return
        have = set()
        for iid in tv_na.get_children():
            v = tv_na.item(iid, "values")
            if len(v) >= 6:
                have.add(f"{v[1]}|{v[5]}")
        n = 0
        for key, parsed in cache.items():
            if key in have:
                continue
            title, link = (key.split("|", 1) + [""])[:2]
            _na_add_row({"title": title, "link": link,
                         "published": "", "source": ""}, parsed)
            n += 1
        na_status.set(f"📂 已从资讯库读取 {n} 条已分析资讯"
                      + ("（其余已显示）" if n == 0 else "，未调用 AI"))

    def _news_from_library():
        """把资讯库里的标题/链接填回「资讯采集」，免联网抓取。"""
        try:
            cache = _na_cache_all()
        except Exception:
            traceback.print_exc()
            cache = {}
        if not cache:
            status_var.set("资讯库暂无已保存资讯")
            return
        have = {tv_news.item(i, "values")[3]
                for i in tv_news.get_children()}
        n = 0
        for key in cache:
            title, link = (key.split("|", 1) + [""])[:2]
            if not title or link in have:
                continue
            tv_news.insert("", tk.END,
                           values=("—", "资讯库", title, link),
                           tags=("hot",))
            have.add(link)
            n += 1
        status_var.set(f"📂 已从资讯库载入 {n} 条资讯（可直接分析，"
                       "已分析过会自动复用）")

    def _na_store(mode_):
        if mode_ == "sel":
            kids = tv_na.selection()
            if not kids:
                messagebox.showinfo("提示", "请先在左侧选中一条或多条资讯",
                                    parent=win)
                return
        else:
            kids = tv_na.get_children()
            if not kids:
                messagebox.showinfo("提示", "资讯列表为空，请先刷新资讯",
                                    parent=win)
                return
        from data.db import save_news_info_to_db, DB_PATH
        tab = f"📰资讯分析｜{datetime.now():%Y-%m-%d}"
        ok = skip = 0
        for k in kids:
            v = tv_na.item(k, "values")
            txt = _na_record(v)
            try:
                conn = sqlite3.connect(DB_PATH)
                dup = conn.execute(
                    "SELECT 1 FROM news_info WHERE tab_name=? AND content=?",
                    (tab, txt)).fetchone()
                conn.close()
            except Exception:
                dup = None
            if dup:
                skip += 1
                continue
            if save_news_info_to_db(tab, txt):
                ok += 1
        na_db_status.set(
            f"已入库 {ok} 条"
            + (f"，跳过重复 {skip} 条" if skip else "")
            + f"（{tab}）")
    _na_stop = threading.Event()
    _na_results = {}

    # ── 分析结果 ──
    tab_ai = tk.Frame(nb, bg="white")
    nb.add(tab_ai, text=" 🧠 分析结果 ")
    ai_text = scrolledtext.ScrolledText(tab_ai, wrap=tk.WORD,
                                        font=("PingFang SC", 12),
                                        bg="#FFFDF7", fg="#263238")
    ai_text.pack(fill=tk.BOTH, expand=True)
    ai_text.insert("1.0", "点击「开始扫描」后，这里显示个股主线、龙头与情绪总结。")
    ai_text.config(state=tk.DISABLED)

    # ── 思维导图 ──
    tab_mind = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_mind, text=" 🕸 思维导图 ")
    mind_cv = tk.Canvas(tab_mind, bg="#FAFAFA", highlightthickness=0)
    msb = ttk.Scrollbar(tab_mind, orient=tk.VERTICAL, command=mind_cv.yview)
    mind_cv.configure(yscrollcommand=msb.set)
    msb.pack(side=tk.RIGHT, fill=tk.Y)
    mind_cv.pack(fill=tk.BOTH, expand=True)

    # ── 多维图 ──
    tab_chart = tk.Frame(nb, bg="white")
    nb.add(tab_chart, text=" 📊 多维图 ")
    chart_frame = tk.Frame(tab_chart, bg="white")
    chart_frame.pack(fill=tk.BOTH, expand=True)

    # ── 词云 ──
    tab_wc = tk.Frame(nb, bg="white")
    nb.add(tab_wc, text=" ☁ 词云 ")
    pw = tk.PanedWindow(tab_wc, orient=tk.HORIZONTAL, sashwidth=6,
                        bg="#ECEFF1", bd=0)
    pw.pack(fill=tk.BOTH, expand=True)
    wc_left = tk.Frame(pw, bg="#FFFDF7")
    pw.add(wc_left, minsize=420, stretch="always")
    wc_cv = tk.Canvas(wc_left, bg="#FFFDF7", highlightthickness=0,
                      height=230)
    wc_cv.pack(fill=tk.X)
    tk.Label(wc_left,
             text="双击股票词 → 右侧看逻辑/基本面/情绪面",
             bg="#FFFDF7", fg="#8D6E63", font=("", 10)).pack()
    tk.Label(wc_left, text="🌡 当日大盘情绪周期 / 盘面"
                           "（左：情绪与涨跌 · 右：板块共振）",
             bg="#E8F5E9", fg="#1B5E20", font=("", 11, "bold"),
             anchor="w").pack(fill=tk.X, padx=4, pady=(2, 0))
    mkt_row = tk.Frame(wc_left, bg="#F1F8E9")
    mkt_row.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    mkt_txt = scrolledtext.ScrolledText(mkt_row, height=14, wrap=tk.WORD,
                                        font=("PingFang SC", 11),
                                        bg="#F1F8E9", fg="#1B5E20")
    mkt_txt2 = scrolledtext.ScrolledText(mkt_row, height=14, wrap=tk.WORD,
                                         font=("PingFang SC", 11),
                                         bg="#F1F8E9", fg="#1B5E20")
    mkt_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 3))
    mkt_txt2.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(3, 0))
    for _mt in (mkt_txt, mkt_txt2):
        _mt.insert("1.0", "点击「开始扫描」后显示当日情绪周期与盘面数据。")
        _mt.config(state=tk.DISABLED)
        _setup_text_tags(_mt)

    wc_right = tk.Frame(pw, bg="#FAFAFA", width=430)
    pw.add(wc_right, minsize=340, stretch="never")
    tk.Label(wc_right, text="🔎 个股逻辑 · 基本面 · 情绪面", bg="#FAFAFA",
             fg="#4A148C", font=("", 12, "bold"), anchor="w").pack(
        fill=tk.X, padx=6, pady=4)
    ana_txt = scrolledtext.ScrolledText(wc_right, wrap=tk.WORD,
                                        font=("PingFang SC", 11),
                                        bg="#FFFDF7", fg="#263238")
    ana_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
    ana_txt.insert("1.0",
                   "双击左侧词云中的股票，查看逻辑 / 基本面 / 情绪面。")
    ana_txt.config(state=tk.DISABLED)
    _setup_text_tags(ana_txt)
    ana_bar = tk.Frame(wc_right, bg="#FAFAFA")
    ana_bar.pack(fill=tk.X, padx=6, pady=(0, 6))
    tk.Button(ana_bar, text="📈 一目均衡", bg="white", fg="black",
              font=("", 12), relief=tk.FLAT,
              command=lambda: (state.get("ana_cur") and
                               _ichimoku(*state["ana_cur"]))
              ).pack(side=tk.LEFT)
    tk.Button(ana_bar, text="🔁 刷新个股分析", bg="white", fg="black",
              font=("", 12), relief=tk.FLAT,
              command=lambda: (state.get("ana_cur") and
                               _show_stock_analysis(*state["ana_cur"]))
              ).pack(side=tk.LEFT, padx=6)

    # ── 龙头计算 ──
    tab_lt = tk.Frame(nb, bg="white")
    nb.add(tab_lt, text=" 🐲 龙头计算 ")
    cols2 = ("name", "code", "mentions", "limit", "boards", "pct5", "pos",
             "score", "cal", "fund")
    tv_lt = ttk.Treeview(tab_lt, columns=cols2, show="headings")
    for c, t, w in (("name", "名称", 120), ("code", "代码", 80),
                    ("mentions", "提及", 70), ("limit", "5日涨停", 80),
                    ("boards", "连板", 60), ("pct5", "5日涨幅", 90),
                    ("pos", "60日分位", 90), ("score", "龙头分", 80),
                    ("cal", "📅日历", 64), ("fund", "🏛基金", 96)):
        tv_lt.heading(c, text=t)
        tv_lt.column(c, width=w, anchor="center")
    tv_lt.pack(fill=tk.BOTH, expand=True)

    def _cal_dbl(tv, fallback):
        """双击「📅日历」列 → 打开财经日历弹窗；其它列走原逻辑"""
        def _h(e):
            try:
                ci = int(tv.identify_column(e.x).replace("#", "")) - 1
            except Exception:
                ci = -1
            cols = list(tv["columns"])
            if 0 <= ci < len(cols) and cols[ci] in ("cal", "fund"):
                sel = tv.selection()
                if sel:
                    v = tv.item(sel[0], "values")
                    code = v[cols.index("code")]
                    nm = v[cols.index("name")]
                    if cols[ci] == "cal":
                        if _cal_tag(code, nm):
                            _open_cal_dialog(win, code, nm)
                    else:
                        if _fund_tag(code, nm):
                            _open_fund_dialog(win, code, nm)
                return "break"
            return fallback()
        return _h

    def _open_yaogu_detail(tv):
        sel = tv.selection()
        if not sel:
            return
        v = tv.item(sel[0], "values")
        if not v or len(v) < 2:
            return
        try:
            from ui.yaogu_detail import show_yaogu_detail
            show_yaogu_detail(win, str(v[1]), str(v[0]))
        except Exception as e:
            print(f"[妖股详情] 打开失败: {e}", flush=True)

    tv_lt.bind("<Double-1>",
               _cal_dbl(tv_lt, lambda: _open_yaogu_detail(tv_lt)))

    # ── 个股评分 ──
    tab_score = tk.Frame(nb, bg="white")
    nb.add(tab_score, text=" ⭐ 个股评分 ")
    cols3 = ("name", "code", "total", "xinfa", "skill", "mood", "industry",
             "cap", "cal", "fund")
    tv_sc = ttk.Treeview(tab_score, columns=cols3, show="headings")
    for c, t, w in (("name", "名称", 110), ("code", "代码", 75),
                    ("total", "综合", 65), ("xinfa", "游资心法", 80),
                    ("skill", "Skill匹配", 85), ("mood", "情绪面", 70),
                    ("industry", "行业", 110), ("cap", "市值(亿)", 80),
                    ("cal", "📅日历", 64), ("fund", "🏛基金", 96)):
        tv_sc.heading(c, text=t)
        tv_sc.column(c, width=w, anchor="center")
    tv_sc.pack(fill=tk.BOTH, expand=True)
    tv_sc.bind("<Double-1>", _cal_dbl(tv_sc,
                                      lambda: _open_yaogu_detail(tv_sc)))

    # ── 妖股判别 ──
    tab_disc = tk.Frame(nb, bg="white")
    nb.add(tab_disc, text=" 🧭 妖股判别 ")
    disc_bar = tk.Frame(tab_disc, bg="#E8F5E9")
    disc_bar.pack(fill=tk.X)
    tk.Label(disc_bar, text="代码/名称:", bg="#E8F5E9", fg="#1B5E20",
             font=("", 10, "bold")).pack(side=tk.LEFT, padx=(6, 2))
    disc_var = tk.StringVar()
    tk.Entry(disc_bar, textvariable=disc_var, width=28,
             font=("", 11)).pack(side=tk.LEFT, padx=2, pady=4)
    tk.Button(disc_bar, text="🔍 判别", bg="#2E7D32", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _disc_run()).pack(side=tk.LEFT, padx=3)
    tk.Button(disc_bar, text="📥 导入扫描结果", bg="white", fg="black",
              font=("", 10), relief=tk.FLAT, cursor="hand2",
              highlightbackground="#2E7D32", highlightthickness=2,
              command=lambda: _disc_import()).pack(side=tk.LEFT, padx=3)
    tk.Button(disc_bar, text="⚖ 对比选中两只", bg="#1565C0", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _disc_compare()).pack(side=tk.LEFT, padx=3)
    tk.Label(disc_bar, text="情绪:", bg="#E8F5E9").pack(side=tk.LEFT,
                                                       padx=(10, 2))
    disc_mood = ttk.Combobox(disc_bar, values=["高潮", "分歧", "退潮", "冰点"],
                             width=5, state="readonly")
    disc_mood.current(1)
    disc_mood.pack(side=tk.LEFT)
    disc_status = tk.StringVar(value="输入 6 位代码批量判别；或导入扫描结果")
    tk.Label(disc_bar, textvariable=disc_status, bg="#E8F5E9",
             fg="#1B5E20", font=("", 9)).pack(side=tk.LEFT, padx=8)

    disc_pw = tk.PanedWindow(tab_disc, orient=tk.HORIZONTAL, sashwidth=6,
                             bg="#ECEFF1", bd=0)
    disc_pw.pack(fill=tk.BOTH, expand=True)
    disc_left = tk.Frame(disc_pw, bg="white")
    disc_pw.add(disc_left, minsize=560, stretch="always")
    dcols = ("name", "code", "price", "pct", "boards", "limit5",
             "turn", "vr", "pos", "score", "verdict")
    tv_disc = ttk.Treeview(disc_left, columns=dcols, show="headings",
                           height=14)
    for c, t, w in (("name", "名称", 100), ("code", "代码", 72),
                    ("price", "现价", 70), ("pct", "今日%", 70),
                    ("boards", "连板", 55), ("limit5", "5日板", 55),
                    ("turn", "换手%", 65), ("vr", "量比", 60),
                    ("pos", "60日位置", 75), ("score", "评分", 60),
                    ("verdict", "结论", 125)):
        tv_disc.heading(c, text=t)
        tv_disc.column(c, width=w, anchor="center")
    tv_disc.pack(fill=tk.BOTH, expand=True)
    tv_disc.tag_configure("strong", foreground="#C62828")
    tv_disc.tag_configure("mid", foreground="#EF6C00")
    tv_disc.tag_configure("weak", foreground="#2E7D32")
    tv_disc.bind("<<TreeviewSelect>>", lambda e: _disc_show_detail())

    disc_right = tk.Frame(disc_pw, bg="#FFFDF7")
    disc_pw.add(disc_right, minsize=380, stretch="never")
    disc_text = scrolledtext.ScrolledText(disc_right, wrap=tk.WORD,
                                          font=("PingFang SC", 12),
                                          bg="#FFFDF7", fg="#263238")
    disc_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    _setup_text_tags(disc_text)
    disc_text.insert("1.0", "选中左侧个股查看五维评分与判别理由。\n"
                            "提示：按住 Cmd/Ctrl 选中两只，点「⚖ 对比选中两只」可看差异。")
    disc_text.config(state=tk.DISABLED)
    disc_cache = {}

    def _disc_write(lines):
        disc_text.config(state=tk.NORMAL)
        disc_text.delete("1.0", tk.END)
        for _t, _tag in lines:
            disc_text.insert(tk.END, _t + "\n", (_tag,))
        disc_text.config(state=tk.DISABLED)

    def _disc_add(r):
        state.setdefault("disc_rows", []).append(r)   # 供存档 / 盘后回填
        if not r.get("ok"):
            tv_disc.insert("", tk.END, values=(
                r.get("name", ""), r.get("code", ""), "—", "—", "—", "—",
                "—", "—", "—", 0, "数据不足"), tags=("weak",))
            return
        disc_cache[r["code"]] = r
        tag = ("strong" if r["score"] >= 75 else
               "mid" if r["score"] >= 55 else "weak")
        tv_disc.insert("", tk.END, values=(
            r["name"], r["code"], f"{r['price']:.2f}", f"{r['pct']:+.2f}",
            r["boards"], r["limit5"], f"{r['turn']:.1f}",
            f"{r['vr']:.2f}", f"{r['pos60']:.0f}%", r["score"],
            r["verdict"]), tags=(tag,))

    def _disc_show_detail(_e=None):
        sel = tv_disc.selection()
        if not sel:
            return
        v = tv_disc.item(sel[0], "values")
        r = disc_cache.get(v[1])
        if r:
            _disc_write(_disc_lines(r))

    def _disc_run(codes=None):
        if state.get("disc_busy"):
            messagebox.showinfo("提示", "判别进行中，请稍候", parent=win)
            return
        if codes is None:
            raw = (disc_var.get() or "").replace("，", ",").replace("、", ",")
            toks = [t for t in re.split(r"[,\s]+", raw) if t]
            smap = {r["name"]: r["code"]
                    for r in (state.get("scores") or [])}
            codes = [t if re.fullmatch(r"\d{6}", t) else smap.get(t, "")
                     for t in toks]
            codes = [c for c in codes if re.fullmatch(r"\d{6}", c)]
        if not codes:
            messagebox.showinfo(
                "提示", "请输入 6 位股票代码，或点「📥 导入扫描结果」",
                parent=win)
            return
        codes = list(dict.fromkeys(codes))[:12]
        state["disc_busy"] = True
        tv_disc.delete(*tv_disc.get_children())
        disc_cache.clear()
        state["disc_rows"] = []
        mood = disc_mood.get()
        disc_status.set(f"⏳ 判别 0/{len(codes)} ...")

        def _bg():
            ok = 0
            for i, c in enumerate(codes, 1):
                _ui(lambda i=i, c=c: disc_status.set(
                    f"⏳ 判别 {i}/{len(codes)}：{c}"))
                try:
                    r = discriminate_stock(c, mood=mood)
                except Exception as e:
                    r = {"ok": False, "code": c, "name": c,
                         "error": str(e)[:60]}
                if r.get("ok"):
                    ok += 1
                _ui(lambda r=r: _disc_add(r))
            _ui(lambda: disc_status.set(
                f"✅ 判别完成 {ok}/{len(codes)}（红=强 橙=中 绿=弱）"))
            state["disc_busy"] = False
            _ui(lambda: _save_last())     # 判别结果一并存档

        threading.Thread(target=_bg, daemon=True).start()

    def _disc_import():
        rows = state.get("scores") or state.get("comp_rows") or []
        if not rows:
            messagebox.showinfo("提示", "还没有扫描结果，请先「开始扫描」",
                                parent=win)
            return
        _disc_run([r["code"] for r in rows[:12]])

    def _disc_compare():
        sel = tv_disc.selection()
        if len(sel) < 2:
            messagebox.showinfo(
                "提示", "请按住 Cmd/Ctrl 选中两只股票后再点对比", parent=win)
            return
        c1 = tv_disc.item(sel[0], "values")[1]
        c2 = tv_disc.item(sel[1], "values")[1]
        a, b = disc_cache.get(c1), disc_cache.get(c2)
        if not a or not b:
            messagebox.showinfo("提示", "这两只尚未判别成功", parent=win)
            return
        _disc_write(_disc_compare_lines(a, b))
        disc_status.set(f"⚖ {a['name']} vs {b['name']}")

    # ── 实时监测 ──
    tab_mon = tk.Frame(nb, bg="white")
    nb.add(tab_mon, text=" ⏱ 实时监测 ")
    tk.Label(tab_mon,
             text=f"点击顶部「🔄 刷新监测」获取最新行情；3分钟股价+成交量异动会弹窗分析（最多15只）",
             bg="white", fg="#00695C", font=("", 11)).pack(anchor="w",
                                                          padx=8, pady=4)
    cols4 = ("time", "name", "code", "price", "pct", "p3", "turn", "vr",
             "signal", "cal", "fund")
    tv_mon = ttk.Treeview(tab_mon, columns=cols4, show="headings",
                          height=14)
    for c, t, w in (("time", "时间", 90), ("name", "名称", 100),
                    ("code", "代码", 75), ("price", "现价", 75),
                    ("pct", "涨跌幅", 75), ("p3", "3分钟", 75),
                    ("turn", "换手%", 70), ("vr", "量比", 65),
                    ("signal", "异动信号", 160), ("cal", "📅日历", 64),
                    ("fund", "🏛基金", 96)):
        tv_mon.heading(c, text=t)
        tv_mon.column(c, width=w, anchor="center")
    tv_mon.pack(fill=tk.BOTH, expand=True)
    tv_mon.tag_configure("alert", foreground="#C62828")
    tv_mon.bind("<Double-1>",
                _cal_dbl(tv_mon,
                         lambda: _open_wc_stock(tv_mon, "name", "code")))

    # ── 日志 ──
    log_text = tk.Text(win, height=6, font=("PingFang SC", 10),
                       bg="#263238", fg="#B0BEC5")
    log_text.pack(fill=tk.X, padx=6, pady=4)
    log_text.insert("1.0", "🐉 就绪。点击「开始扫描」……")
    log_text.config(state=tk.DISABLED)

    def _ui(fn):
        try:
            if win.winfo_exists():
                win.after(0, fn)
        except Exception:
            pass

    def _log(msg):
        def _do():
            log_text.config(state=tk.NORMAL)
            log_text.insert(tk.END, f"[{datetime.now():%H:%M:%S}] {msg}\n")
            log_text.see(tk.END)
            log_text.config(state=tk.DISABLED)
        _ui(_do)

    def _step(p, msg):
        state["stage"] = msg
        _ui(lambda: (prog.configure(value=p), status_var.set(msg)))

    def _open_link(tv):
        sel = tv.selection()
        if not sel:
            return
        link = tv.item(sel[0], "values")[3]
        if link:
            webbrowser.open(link)

    def _open_wc_stock(tv, name_col="name", code_col="code"):
        sel = tv.selection()
        if not sel:
            return
        vals = tv.item(sel[0], "values")
        # 按列名取，避免不同表列顺序不同（如实时监测首列是时间）
        cols = list(tv["columns"])
        try:
            ni = cols.index(name_col)
            ci = cols.index(code_col)
        except ValueError:
            ni, ci = 0, 1
        try:
            name = str(vals[ni]).strip()
            code = "".join(ch for ch in str(vals[ci]) if ch.isdigit())
        except Exception:
            return
        if len(code) != 6:
            status_var.set("⚠ 该行没有有效股票代码，无法打开一目均衡")
            return
        if not name or ":" in name:
            try:
                from logic.stock_names import get_stock_name_by_code
                name = get_stock_name_by_code(code) or code
            except Exception:
                name = code
        status_var.set(f"正在打开一目均衡：{name} ({code}) …")
        _ichimoku(name, code)

    def _ichimoku(name, code):
        try:
            from ui.speculator_watch import _show_stock_ichimoku
            _show_stock_ichimoku(win, _sina(code), name)
            status_var.set(f"已打开一目均衡：{name} ({code})")
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror(
                "打开一目均衡失败",
                f"{e}\n\n请检查行情网络是否可用（新浪K线接口）。",
                parent=win)

    def _show_score_detail(tv):
        sel = tv.selection()
        if not sel:
            return
        code = tv.item(sel[0], "values")[1]
        row = next((r for r in state["rows"] if r["code"] == code), None)
        if not row:
            return
        dlg = tk.Toplevel(win)
        dlg.title(f"⭐ {row['name']} ({row['code']}) 评分详情")
        dlg.geometry("760x620")
        txt = scrolledtext.ScrolledText(dlg, wrap=tk.WORD,
                                        font=("PingFang SC", 12),
                                        bg="#FFFDF7", fg="#263238")
        txt.pack(fill=tk.BOTH, expand=True)
        checks = "\n".join(f"  {'✅' if v else '⬜'} {n}"
                           for n, v in row["checks"])
        cap_txt = f"{row['cap']:.1f} 亿" if row["cap"] else "—"
        txt.insert("1.0", (
            f"🐉 {row['name']} ({row['code']})\n"
            f"{'─' * 40}\n"
            f"综合评分：{row['total']} 分\n"
            f"游资心法：{row['xinfa']} 分\n{checks}\n\n"
            f"游资 Skill：{row['skill'] if row['skill'] is not None else '未匹配'}"
            f"（{row['skill_names'] or '无'}）\n\n"
            f"基本面：{row['industry']}｜总市值 {cap_txt}｜"
            f"现价 {row['now']:.2f}（{row['pct']:+.2f}%）\n"
            f"情绪面：{row['mood']} 分 · {row['mood_txt']}｜"
            f"资讯提及 {row['mentions']} 次\n\n"
            f"技术面：{row['trend']}｜5日涨幅 {row['pct5']:+.1f}%｜"
            f"近5日涨停 {row['limit5']} 次｜当前 {row['boards']} 连板｜"
            f"60日分位 {row['pos60']:.0f}%\n"
            f"买点：回踩 5/10 日线 "
            f"{row['facts']['ma5']:.2f}/{row['facts']['ma10']:.2f} 不破低吸\n"
            f"卖点：跌破 5 日线或 -5% 止损\n\n"
            f"⚠ 规则化统计结果，仅供研究参考，不构成投资建议。"))
        txt.config(state=tk.DISABLED)

    # ── 实时监测 ──
    def _mon_universe():
        seen, out = set(), []
        for r in state["rows"]:
            if r["code"] not in seen:
                seen.add(r["code"])
                out.append((r["name"], r["code"]))
        if len(out) < 15:
            for n, _c in state["counter"].most_common(20):
                code = state["name_map"].get(n)
                if code and code not in seen:
                    seen.add(code)
                    out.append((n, code))
                if len(out) >= 15:
                    break
        return out[:15]

    def _refresh_mon():
        if state["mon_busy"]:
            _log("⏳ 正在刷新，请稍候…")
            return
        if not _mon_universe():
            messagebox.showwarning("提示", f"还没有采集到{cfg['prefix']}，请先扫描",
                                   parent=win)
            return
        _mon_tick()

    def _mon_tick():
        if state["mon_busy"]:
            return
        uni = _mon_universe()
        if not uni:
            return
        state["mon_busy"] = True
        codes = [c for _n, c in uni]
        _log(f"🔄 刷新行情：{len(codes)} 只…")

        def worker():
            data = {}
            old_to = socket.getdefaulttimeout()
            socket.setdefaulttimeout(20)
            try:
                for i in range(2):
                    try:
                        data = _spot_tencent(codes)
                    except Exception as e:
                        _log(f"⚠ 腾讯行情失败({i + 1}/2)：{str(e)[:50]}")
                    if data:
                        break
                    time.sleep(1.5)
                if not data:
                    try:
                        data = _spot_em(codes)
                    except Exception as e:
                        _log(f"⚠ 东财行情失败：{str(e)[:60]}")
            finally:
                try:
                    socket.setdefaulttimeout(old_to)
                except Exception:
                    pass
            if not data:
                _log("⚠ 本轮未取到行情，60 秒后自动重试")
            _ui(lambda: _mon_apply(data))

        threading.Thread(target=worker, daemon=True).start()

    def _mon_apply(data):
        state["mon_busy"] = False
        if not data:
            _log("⚠ 本轮未取到行情，请稍后再点「刷新监测」")
            return
        now = time.time()
        stamp = datetime.now().strftime("%H:%M")
        for name, code in _mon_universe():
            if code not in data:
                continue
            nm, price, pct, turn, amt, vr = data[code]
            h = state["mon_hist"].setdefault(code, [])
            h.append((now, price, amt, turn))
            del h[:-12]
            dp = (price / h[-2][1] - 1) * 100 if len(h) >= 2 and h[-2][1] else None
            p3 = (price / h[-4][1] - 1) * 100 if len(h) >= 4 and h[-4][1] else None
            dto = (h[-1][3] - h[-4][3]) if len(h) >= 4 else None
            vol_ratio = None
            if len(h) >= 7:
                base = (h[-4][2] - h[-7][2]) / 3
                if base > 0:
                    vol_ratio = (h[-1][2] - h[-4][2]) / 3 / base
            move = p3 if p3 is not None else dp
            heavy = (vr >= 1.8 or turn >= 5 or
                     (vol_ratio is not None and vol_ratio >= 1.8) or
                     (dto is not None and dto >= 1.0))
            sig, bad = "—", False
            if move is None:
                if pct >= 5 and vr >= 1.5:
                    sig = "🔥 强势放量"
                elif pct <= -3:
                    sig = "↓ 弱势回落"
            elif move >= 2 and heavy:
                sig, bad = "🚀 急拉放量", True
            elif move <= -2 and heavy:
                sig, bad = "⚠ 急跌放量", True
            elif pct >= 5 and vr >= 1.5:
                sig = "🔥 强势放量"
            elif pct <= -3:
                sig = "↓ 弱势回落"
            elif vr >= 2.5 or (vol_ratio is not None and vol_ratio >= 2.5):
                sig = "📊 异常放量"
            elif move >= 2:
                sig = "↑ 快速拉升"
            elif move <= -2:
                sig = "↓ 快速回落"
            state["mon_last"][code] = (nm, price, pct, turn, vr,
                                       p3 if p3 is not None else dp, sig)
            tv_mon.insert("", 0, values=(
                stamp, nm, code, f"{price:.2f}", f"{pct:+.2f}%",
                f"{p3:+.2f}%" if p3 is not None else (
                    f"{dp:+.2f}%" if dp is not None else "—"),
                f"{turn:.2f}", f"{vr:.2f}", sig, _cal_tag(code, nm),
                _fund_tag(code, nm)),
                tags=("alert",) if bad else ())
            kids = tv_mon.get_children()
            if len(kids) > 400:
                tv_mon.delete(*kids[400:])
            if bad:
                if now - state["mon_alerts"].get(code, 0) >= 600:
                    state["mon_alerts"][code] = now
                    _log(f"🚨 {name}({code}) {sig}："
                         f"3分钟 {p3:+.2f}% / 今日 {pct:+.2f}%")
                    _alert(code, name, price, pct, turn, vr,
                           p3 if p3 is not None else dp, sig)

    def _alert(code, name, price, pct, turn, vr, p3, sig):
        row = next((r for r in state["rows"] if r["code"] == code), None)
        dlg = tk.Toplevel(win)
        dlg.title(f"🚨 {cfg['prefix']}异动 · {name} ({code})")
        dlg.geometry("760x660")
        dlg.configure(bg="#FFF8E1")
        try:
            dlg.attributes("-topmost", True)
            dlg.after(5000, lambda: dlg.attributes("-topmost", False))
        except Exception:
            pass
        tk.Label(dlg, text=f"{sig}　{name} ({code})", bg="#C62828",
                 fg="white", font=("", 16, "bold")).pack(fill=tk.X)
        txt = scrolledtext.ScrolledText(dlg, wrap=tk.WORD,
                                        font=("PingFang SC", 12),
                                        bg="#FFFDF7", fg="#263238")
        txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        f = (row or {}).get("facts")
        lines = [
            f"⏱ 触发时间：{datetime.now():%Y-%m-%d %H:%M}",
            f"现价 {price:.2f}（{pct:+.2f}%）｜3分钟 {p3:+.2f}%｜"
            f"换手 {turn:.2f}%｜量比 {vr:.2f}",
            "",
        ]
        if row:
            lines += [
                "━━ 综合面 ━━",
                f"综合评分：{row['total']} 分（游资心法 {row['xinfa']} / "
                f"Skill {row['skill'] if row['skill'] is not None else '-'} / "
                f"情绪 {row['mood']}）",
                f"基本面：{row['industry']}｜市值 "
                f"{row['cap']:.1f} 亿" if row["cap"] else
                f"基本面：{row['industry']}",
                f"技术面：{row['trend']}｜5日涨幅 {row['pct5']:+.1f}%｜"
                f"近5日涨停 {row['limit5']} 次｜{row['boards']} 连板｜"
                f"60日分位 {row['pos60']:.0f}%",
                "心法检查：" + "、".join(
                    f"{'✅' if v else '⬜'}{n}" for n, v in row["checks"]),
                "",
            ]
            score = row["total"]
            if "急跌" in sig:
                advice = "不建议买入；持仓者减仓，跌破 5 日线坚决止损"
            elif score >= 80 and row["pos60"] < 88:
                advice = ("可试仓 20%~30%，分 2 笔建仓（首笔 1/3）；"
                          "止损 -5% 或跌破 5 日线")
            elif score >= 65:
                advice = "轻仓 10%~15%，回踩 5/10 日线分批；不追高"
            elif score >= 50:
                advice = "仅 5% 试错仓，等放量突破确认后再加"
            else:
                advice = "不建议买入，观察为主"
            lines += ["━━ 操作建议（参照游资心法/持仓纪律）━━",
                      f"是否值得买入：{'急跌信号，暂不买' if '急跌' in sig else ('值得关注' if score >= 65 else '性价比一般')}",
                      f"建议仓位：{advice}"]
            if f:
                lines.append(
                    f"买点参考：回踩 5/10 日线（{f['ma5']:.2f}/"
                    f"{f['ma10']:.2f}）不破可低吸；放量站稳 "
                    f"{price * 1.015:.2f} 可跟进")
                lines.append(
                    f"卖点参考：跌破 5 日线 {f['ma5']:.2f} 或 -5% 止损；"
                    "冲高不封板/放量滞涨分批止盈")
        else:
            lines += ["该股暂未进入评分列表（提及次数较少），"
                      "建议人工核验题材与承接后再决定。",
                      "建议仓位：不超过 5% 试错。"]
        lines += ["", "⚠ 规则化监测提示，不构成投资建议。"]
        txt.insert("1.0", "\n".join(lines))
        txt.config(state=tk.DISABLED)
        bar = tk.Frame(dlg, bg="#FFF8E1")
        bar.pack(fill=tk.X, padx=8, pady=(0, 8))
        tk.Button(bar, text="📈 一目均衡", bg="white", fg="black",
                  font=("", 12), command=lambda: _ichimoku(name, code)
                  ).pack(side=tk.LEFT)
        tk.Button(bar, text="关闭", bg="white", fg="black",
                  font=("", 12), command=dlg.destroy).pack(side=tk.RIGHT)

    def _mind_text():
        counter = state["counter"]
        rows = state["rows"]
        kws = Counter()
        for it in state["items"]:
            kws.update(it["hits"])
        top_stocks = counter.most_common(6)
        top_kw = kws.most_common(6)
        lead = rows[0] if rows else None

        def _list(pred, fmt, cap=6):
            items = [fmt(r) for r in rows if pred(r)][:cap]
            return "、".join(items) if items else "无"

        zt = _list(lambda r: r["limit5"] > 0, lambda r: r["name"])
        lb = _list(lambda r: r["boards"] >= 2,
                   lambda r: f"{r['name']}({r['boards']}板)")
        sb = _list(lambda r: r["boards"] == 1, lambda r: r["name"])
        js = _list(lambda r: r["boards"] == 0 and r["pct5"] >= 15,
                   lambda r: f"{r['name']}({r['pct5']:+.0f}%)")
        fl = _list(lambda r: bool(r.get("facts")) and
                   r["facts"]["vol_ratio"] >= 1.5,
                   lambda r: f"{r['name']}(量比{r['facts']['vol_ratio']:.1f})")
        dw = _list(lambda r: r["pos60"] <= 35, lambda r: r["name"])
        content = (
            "一、核心个股\n· " + ("；".join(
                f"{n}({state['name_map'].get(n, '?')}) 提及{c}次"
                for n, c in top_stocks) or "暂无") +
            "\n· 热门词：" + ("、".join(
                f"{k}{v}次" for k, v in top_kw) or "暂无") +
            "\n二、涨停 / 连板 / 加速\n"
            f"· 涨停：{zt}\n"
            f"· 连板：{lb}\n"
            f"· 首板：{sb}\n"
            f"· 加速：{js}\n"
            f"· 放量：{fl}\n"
            f"· 低位：{dw}" +
            "\n三、龙头判断\n· " + (
                f"{lead['name']} 综合{lead['total']}分，"
                f"游资心法{lead['xinfa']}分，情绪{lead['mood']}分"
                if lead else "暂无评分") +
            "\n四、情绪温度\n· " + (
                f"{lead['mood_txt']}，资讯共 {len(state['items'])} 条"
                if lead else "暂无") +
            "\n五、操作提示\n· 个股波动大，只做主线龙头，破位即走；"
            "高位不追，仓位控制在试错范围。")
        return content

    def _draw_mindmap():
        """绘制思维导图：优先用存档文本（盘后秒出），否则按当前数据生成。"""
        content = state.get("mind_text") or _mind_text()
        state["mind_text"] = content
        try:
            draw_graph_on_canvas(mind_cv, cfg["mind"], content, 1.0, "思维导图")
        except Exception:
            traceback.print_exc()

    def _draw_chart():
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Arial Unicode MS", "Heiti TC"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            for w in chart_frame.winfo_children():
                w.destroy()
            top = state["counter"].most_common(12)
            fig = Figure(figsize=(11, 5.6), dpi=100)
            ax1 = fig.add_subplot(1, 2, 1)
            if top:
                names = [n for n, _c in top][::-1]
                vals = [c for _n, c in top][::-1]
                ax1.barh(names, vals, color="#8E24AA")
                ax1.set_title("个股资讯提及次数")
                for i, v in enumerate(vals):
                    ax1.text(v, i, f" {v}", va="center", fontsize=9)
            src = Counter(it["source"] for it in state["items"])
            ax2 = fig.add_subplot(1, 2, 2)
            if src:
                ax2.pie(list(src.values()), labels=list(src.keys()),
                        autopct="%1.0f%%", startangle=120)
                ax2.set_title("资讯来源分布")
            fig.tight_layout()
            cv = FigureCanvasTkAgg(fig, master=chart_frame)
            cv.draw()
            cv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        except Exception:
            traceback.print_exc()

    def _draw_wordcloud():
        wc_cv.delete("all")
        wc_cv.update_idletasks()
        W = max(600, wc_cv.winfo_width())
        H = max(200, wc_cv.winfo_height())
        placed = []
        colors = ("#C62828", "#6A1B9A", "#1565C0", "#2E7D32", "#EF6C00",
                  "#00838F", "#4E342E", "#AD1457")

        def _overlap(a, b):
            return not (a[2] < b[0] or a[0] > b[2] or
                        a[3] < b[1] or a[1] > b[3])

        for idx, (name, cnt) in enumerate(
                state["counter"].most_common(22)):
            size = min(25, 9 + int(cnt ** 0.65) * 2)
            item = None
            for i in range(240):
                ang = i * 0.52
                r = 2.0 * i
                x = W / 2 + math.cos(ang) * r * 2.0
                y = H / 2 + math.sin(ang) * r * 1.0
                it = wc_cv.create_text(
                    x, y, text=name, font=("", size, "bold"),
                    fill=colors[idx % len(colors)],
                    tags=("wc", f"s|{state['name_map'].get(name, '')}|{name}"))
                bb = wc_cv.bbox(it)
                if (bb and bb[0] > 4 and bb[1] > 4 and
                        bb[2] < W - 4 and bb[3] < H - 4 and
                        not any(_overlap(bb, p) for p in placed)):
                    placed.append(bb)
                    item = it
                    break
                wc_cv.delete(it)
            if item is None:
                continue
        wc_cv.tag_bind("wc", "<Double-1>", _on_wc_dbl)

    def _fill_market():
        """词云左下：情绪周期 / 盘面 / 阿尔法贝塔 / 板块三周期共振（彩色）。"""
        def _pct(v):
            return f"{v:+.2f}%" if v is not None else "—"

        def _ptag(v):
            return "up" if (v is not None and v > 0) else (
                "down" if (v is not None and v < 0) else "flat")

        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            rs = conn.execute(
                "SELECT snapshot_time,snapshot_date,m1_today,m2_up,m2_down,"
                "m2_flat,m2_total,m3_count,m4_count,m5_hs300,m5_zz500,"
                "m5_kc30,m5_avg FROM sentiment_history "
                "ORDER BY snapshot_time DESC LIMIT 6").fetchall()
            conn.close()
            rows = [dict(x) for x in rs]
        except Exception:
            rows = []
        if not rows:
            _rich(mkt_txt, [("⚠ 未取到情绪周期数据（sentiment_history 为空）。\n"
                             "请先在「情绪周期」Tab 采集后再扫描。", "warn")])
            _rich(mkt_txt2, [("（暂无板块共振数据）", "warn")])
            return
        cur = rows[0]
        up = cur["m2_up"] or 0
        down = cur["m2_down"] or 0
        flat = cur["m2_flat"] or 0
        total = cur["m2_total"] or (up + down + flat)
        up_pct = (up / total * 100) if total else 0.0
        m1 = cur["m1_today"]
        m1_src = "程序情绪指数"
        if m1 is None:
            m1 = up_pct
            m1_src = "上涨占比近似"
        m5 = cur["m5_avg"]
        if m1 >= 80:
            phase, ptag = "🔥 亢奋 / 高潮期", "big_red"
            advice = "5~6成（情绪高位，重兑现、防接力）"
        elif m1 >= 60:
            phase, ptag = "🌊 发酵 / 主升期", "big_orange"
            advice = "5~7成（可积极参与强势主线）"
        elif m1 >= 40:
            phase, ptag = "🌗 震荡 / 分歧期", "big_gray"
            advice = "3~5成（低吸强势、快进快出）"
        elif m1 >= 20:
            phase, ptag = "📉 退潮期", "big_green"
            advice = "2~3成（只做龙头，严格止损）"
        else:
            phase, ptag = "❄️ 冰点期", "big_blue"
            advice = "0~2成（轻仓试错，等待回暖）"
        adjust = ""
        if m5 is not None and m5 < 0:
            adjust = "｜指数走弱，再降约 1 成"
        elif m5 is not None and m5 > 1.5 and m1 < 80:
            adjust = "｜指数配合，可按上限执行"
        recent = []
        for x in rows[:4][::-1]:
            t = str(x["snapshot_time"] or "")[-8:-3]
            u = x["m2_up"] or 0
            tt = x["m2_total"] or 0
            r = (u / tt * 100) if tt else 0
            recent.append(f"{t} {r:.0f}%")
        zt = cur["m3_count"]
        dt = cur["m4_count"]
        # 阿尔法 / 贝塔
        if up_pct >= 65:
            beta_txt, beta_tag = "β 强（普涨，系统性上行）", "up"
            alpha_txt = "α 弱：赚贝塔为主，跟随指数与强势板块"
        elif up_pct <= 35:
            beta_txt, beta_tag = "β 弱（普跌，系统性下行）", "down"
            alpha_txt = "α 弱：系统性风险为主，控制仓位"
        else:
            beta_txt, beta_tag = "β 中性（系统性一般）", "flat"
            alpha_txt = "α 主导（结构分化）：精选板块与个股"

        parts = []

        def add(t, tag="body"):
            parts.append((t, tag))

        add("🌡 当日大盘情绪周期\n", "h1")
        add(phase + "\n", ptag)
        add(f"建议仓位：{advice}{adjust}\n", "big")
        add("─" * 32 + "\n", "sep")
        add(f"🕒 数据时间：{cur['snapshot_time']}\n", "body")
        add("📊 涨跌家数：", "body")
        add(f"涨 {up} ", "up")
        add("/ ", "body")
        add(f"跌 {down} ", "down")
        add(f"/ 平 {flat}　", "flat")
        add(f"上涨占比 {up_pct:.1f}%\n", _ptag(up_pct - 50))
        add("🔴 涨停：", "body")
        add(f"{zt if zt is not None else '未采集'}", "up" if zt else "flat")
        add("　🟢 跌停：", "body")
        add(f"{dt if dt is not None else '未采集'}\n", "down" if dt else "flat")
        add("📈 指数：", "body")
        add(f"沪深300 {_pct(cur['m5_hs300'])}", _ptag(cur['m5_hs300']))
        add("｜", "body")
        add(f"中证500 {_pct(cur['m5_zz500'])}", _ptag(cur['m5_zz500']))
        add("｜", "body")
        add(f"科创50 {_pct(cur['m5_kc30'])}", _ptag(cur['m5_kc30']))
        add("｜均 ", "body")
        add(f"{_pct(m5)}\n", _ptag(m5))
        add(f"🌡 情绪指数：{m1:.1f}（{m1_src}）\n", "big")
        add("⚖ β/α：", "body")
        add(beta_txt + "\n", beta_tag)
        add("　　" + alpha_txt + "\n", "sub")
        add("📉 近期快照：", "body")
        add(" → ".join(recent) + "\n", "sub")
        # 板块三周期共振
        add("─" * 32 + "\n", "sep")
        add("📅 板块 周/日/60分 MACD 共振\n", "h2")
        data = _SECTOR_CACHE["data"]
        if data is None:
            add("⏳ 正在扫描板块共振（首次约 10~20 秒）…\n", "sub")
        else:
            all3 = [r for r in data if r["w"] and r["d"] and r["m60"]]
            wd2 = [r for r in data if r["w"] and r["d"]]
            add("三周期共振 ", "body")
            add(f"{len(all3)}", "up")
            add(" 只｜周+日双红 ", "body")
            add(f"{len(wd2)}", "sect")
            add(" 只\n", "body")
            shown = [r for r in data
                     if r["w"] is not None or r["d"] is not None][:8]
            if not shown:
                add("（板块数据暂不可用）\n", "warn")
            for r in shown:
                hot = bool(r["w"]) and bool(r["d"]) and bool(r["m60"])
                add(f"· {r['name']}  ", "sect" if hot else "body")
                for key, lbl in (("w", "周"), ("d", "日"), ("m60", "60分")):
                    v = r[key]
                    add(lbl, "sub")
                    if v is None:
                        add("— ", "flat")
                    elif v:
                        add("🔴 ", "up")
                    else:
                        add("🟢 ", "down")
                add("\n", "body")
        add("\n⚠ 规则化提示，仅供参考，不构成投资建议。", "warn")
        _split = len(parts) // 2
        for _i, (_t, _tag) in enumerate(parts):
            if "板块 周/日/60分" in _t:
                _split = _i
                break
        _rich(mkt_txt, parts[:_split])
        _rich(mkt_txt2, parts[_split:])
        if _SECTOR_CACHE["data"] is None and not state["sector_busy"]:
            state["sector_busy"] = True

            def _bg_sector():
                try:
                    _scan_sector_resonance()
                except Exception:
                    traceback.print_exc()
                finally:
                    state["sector_busy"] = False
                    _ui(_fill_market)
            threading.Thread(target=_bg_sector, daemon=True).start()

    def _show_stock_analysis(name, code, pe_info=None):
        """词云右侧：逻辑 / 基本面 / 情绪面。"""
        state["ana_cur"] = (name, code)
        row = next((r for r in state["rows"] if r["code"] == code), None)
        f = (row or {}).get("facts") or state["facts"].get(code)
        if f is None:
            _rich(ana_txt, [(f"⏳ 正在获取 {name}（{code}）技术面与基本面…", "sub")])
            if code not in state["quote_busy"]:
                state["quote_busy"].add(code)

                def _worker():
                    ff = None
                    try:
                        ff = _facts(code)
                    except Exception:
                        pass
                    if ff:
                        state["facts"][code] = ff
                    qq = {}
                    try:
                        qq = _quote_detail(code) or {}
                    except Exception:
                        pass
                    state["quotes"][code] = qq
                    state["quote_busy"].discard(code)
                    _ui(lambda: _show_stock_analysis(name, code, qq))
                threading.Thread(target=_worker, daemon=True).start()
            return
        # 腾讯 PE/PB：未取到则后台补拉一次
        q = pe_info if pe_info is not None else state["quotes"].get(code)
        if q is None and code not in state["quote_busy"]:
            state["quote_busy"].add(code)

            def _worker_q():
                qq = {}
                try:
                    qq = _quote_detail(code) or {}
                except Exception:
                    pass
                state["quotes"][code] = qq
                state["quote_busy"].discard(code)
                _ui(lambda: _show_stock_analysis(name, code, qq))
            threading.Thread(target=_worker_q, daemon=True).start()
            q = {}
        if q is None:
            q = {}

        rel = [it for it in state["items"]
               if name in (it["title"] + it["content"])
               or code in (it["title"] + it["content"])]
        rel.sort(key=lambda x: x.get("published", ""), reverse=True)
        hits = Counter()
        for it in rel:
            hits.update(it.get("hits", []))
        pos = neg = 0
        for it in rel:
            t = it["title"] + it["content"]
            pos += sum(t.count(w) for w in POS_WORDS)
            neg += sum(t.count(w) for w in NEG_WORDS)
        mentions = row["mentions"] if row else len(rel)
        boards = f.get("boards", 0)
        limit5 = f.get("limit5", 0)
        pct5 = f.get("pct5", 0.0)
        mood = row["mood"] if row else 60

        parts = []

        def add(t, tag="body"):
            parts.append((t, tag))

        add(f"🔎 {name}（{code}）", "title")
        if row and row.get("industry") not in ("", "-", None):
            add(f"　{row['industry']}", "sect")
        add("\n" + "=" * 40 + "\n\n", "sep")
        # ── 逻辑面 ──
        add("━━ 一、逻辑面（资讯归纳）━━\n", "h2")
        if rel:
            add(f"· 相关资讯 {len(rel)} 条｜情绪提及 ", "body")
            add(f"{mentions}", "score")
            add(" 次\n", "body")
            add("· 关键词：", "body")
            add(("、".join(k for k, _v in hits.most_common(6)) or "—") + "\n", "kw")
            add("· 主要资讯：\n", "body")
            for it in rel[:6]:
                add(f"   · [{it['source']}] ", "sub")
                add(f"{it['title'][:48]}\n", "body")
            pieces = []
            if boards >= 2:
                pieces.append(f"{boards}连板，属情绪高度标的")
            elif limit5 > 0:
                pieces.append(f"近5日 {limit5} 个涨停")
            elif pct5 >= 15:
                pieces.append(f"5日涨 {pct5:+.0f}%，处于加速阶段")
            if any(k in hits for k in ("涨停", "连板", "晋级", "打板")):
                pieces.append("资讯聚焦涨停/连板/晋级，游资博弈氛围浓")
            if "龙头" in hits:
                pieces.append("被提及为板块龙头/中军")
            if any(k in hits for k in ("催化", "政策", "订单", "涨价")):
                pieces.append("存在政策/产业催化叙事")
            add("· 逻辑归纳：", "body")
            add(("；".join(pieces) if pieces
                 else "资讯提及有限，题材逻辑待确认") + "\n", "sect")
        else:
            add("· 暂无直接相关资讯（可能来自词频统计或其他来源）。\n", "sub")
        # ── 基本面 ──
        add("\n━━ 二、基本面 ━━\n", "h2")
        if row:
            add("· 程序评分：综合 ", "body")
            add(f"{row['total']}", "score")
            add(f"｜游资心法 {row['xinfa']}｜Skill "
                f"{row['skill'] if row['skill'] is not None else '-'}\n", "body")
        else:
            add("· 程序评分：未进入评分列表（提及较少）\n", "sub")
        ind = row["industry"] if row else "-"
        cap = row["cap"] if row else None
        cap_txt = f"{cap:.1f} 亿" if cap else "—"
        add("· 行业/市值：", "body")
        add(f"{ind}", "sect")
        add("｜", "body")
        add(cap_txt + "\n", "big")
        if q.get("pe") is not None or q.get("pb") is not None:
            add("· 估值：PE ", "body")
            add(f"{q.get('pe') if q.get('pe') is not None else '—'}", "big")
            add("｜PB ", "body")
            add(f"{q.get('pb') if q.get('pb') is not None else '—'}", "big")
            add("（腾讯）\n", "sub")
        elif code in state["quotes"]:
            add("· 估值：PE/PB —（腾讯未取到）\n", "sub")
        else:
            add("· 估值：PE/PB 加载中…\n", "sub")
        _tr = f.get("trend") or "震荡"
        trend_tag = {"多头": "up", "空头": "down"}.get(_tr, "flat")
        add("· 均线排列：", "body")
        add(_tr, trend_tag)

        def _mv(k):
            v = f.get(k)
            return f"{float(v):.2f}" if v is not None else "—"
        add(f"（MA5 {_mv('ma5')} / MA10 {_mv('ma10')} / "
            f"MA20 {_mv('ma20')}）\n", "sub")
        cost = f.get("cost")
        profit = f.get("profit")
        now = f.get("now") or (row or {}).get("now") or 0
        if cost:
            dev = (now / cost - 1) * 100
            side = "现价在成本线上方" if dev >= 0 else "现价跌破成本线"
            add("· 主力成本线：", "body")
            add(f"{cost:.2f}", "big")
            add(f"｜现价 {now:.2f}（偏离 ", "body")
            add(f"{dev:+.1f}%", "up" if dev >= 0 else "down")
            add(f"，{side}）\n", "body")
        else:
            add("· 主力成本线：—\n", "sub")
        if profit is not None:
            add("· 获利盘：", "body")
            add(f"{profit:.1f}%", "up" if profit >= 50 else "flat")
            add("\n", "body")
        add(f"· 60日分位：{f.get('pos60', 50):.0f}%｜量比(5/10) "
            f"{f.get('vol_ratio', 1.0):.2f}｜RSI {f.get('rsi', 50):.0f}\n", "body")
        # ── 情绪面 ──
        add("\n━━ 三、情绪面 ━━\n", "h2")
        if pos > neg * 1.3:
            nature, ntag = "偏多", "up"
        elif neg > pos:
            nature, ntag = "偏空", "down"
        else:
            nature, ntag = "中性", "flat"
        heat = "高" if mentions >= 5 else "中" if mentions >= 2 else "低"
        add("· 资讯提及：", "body")
        add(f"{mentions}", "score")
        add(f" 次（热度 {heat}）\n", "body")
        add("· 评价性质：正 ", "body")
        add(f"{pos}", "up")
        add(" / 负 ", "body")
        add(f"{neg}", "down")
        add(" → ", "body")
        add(nature + "\n", ntag)
        add("· 情绪评分：", "body")
        add(f"{mood}", "score")
        add(" 分" + (f"（{row['mood_txt']}）" if row else "") + "\n", "sub")
        if boards >= 3:
            phase_s, s_tag = "加速期（高位连板，核心龙头，风险偏高）", "up"
        elif boards >= 1 or limit5 > 0:
            phase_s, s_tag = "发酵期（有涨停，资金关注，可跟踪打板/低吸）", "up"
        elif mood >= 70 and mentions >= 3:
            phase_s, s_tag = "发酵期（热度高，情绪启动）", "up"
        elif pct5 < -3 or mood < 45:
            phase_s, s_tag = "退潮期（走势转弱/偏空，谨慎回避）", "down"
        else:
            phase_s, s_tag = "震荡期（情绪方向不明）", "flat"
        add("· 个股情绪周期：", "body")
        add(phase_s + "\n", s_tag)
        # ── 操作参考 ──
        add("\n━━ 操作参考 ━━\n", "h2")
        if row:
            score = row["total"]
            if score >= 80 and f["pos60"] < 88:
                adv = "可试仓 20%~30%，分 2 笔，止损跌破 5 日线"
            elif score >= 65:
                adv = "轻仓 10%~15%，回踩 5/10 日线低吸，不追高"
            elif score >= 50:
                adv = "5% 试错仓，等放量突破确认再加"
            else:
                adv = "性价比一般，观察为主"
            add("· 建议：", "body")
            add(adv + "\n", "big")
        add("· 买点：回踩 5/10 日线（", "body")
        add(f"{f['ma5']:.2f}/{f['ma10']:.2f}", "up")
        add("）不破可低吸\n", "body")
        add("· 卖点：跌破 5 日线 ", "body")
        add(f"{f['ma5']:.2f}", "down")
        add(" 或 -5% 止损\n", "body")
        add("\n⚠ 规则化归纳，不构成投资建议。", "warn")
        _rich(ana_txt, parts)

    def _on_wc_dbl(_e=None):
        items = wc_cv.find_withtag("current")
        if not items:
            return
        for t in wc_cv.gettags(items[0]):
            if t.startswith("s|"):
                _p, code, name = t.split("|", 2)
                if code:
                    _show_stock_analysis(name, code)
                else:
                    _rich(ana_txt, [(f"⚠ 未能识别股票代码：{name}", "warn")])
                return

    # ── 资讯 AI 逐条分析 ──
    def _na_items_from_tv(tv, iids=None):
        out = []
        for iid in (iids if iids is not None else tv.get_children()):
            v = tv.item(iid, "values")
            if len(v) < 4:
                continue
            out.append({"published": v[0], "source": v[1],
                        "title": v[2], "link": v[3]})
        return out

    def _na_write(parts):
        na_text.config(state=tk.NORMAL)
        na_text.delete("1.0", tk.END)
        for txt, tag in parts:
            na_text.insert(tk.END, txt, (tag,) if tag else ())
        na_text.config(state=tk.DISABLED)

    def _na_show_detail(it, parsed):
        parts = [(f"{it.get('title', '')}\n", "na_title"),
                 (f"🕐 {it.get('published', '')}   "
                  f"📰 {it.get('source', '')}\n", "na_small"),
                 (f"🔗 {it.get('link', '')}\n", "na_link"),
                 ("─" * 48 + "\n", "na_small")]
        d = parsed.get("方向", "—")
        lv = parsed.get("级别", "—")
        parts.append(("【方向】", "na_h"))
        parts.append((f"{d}    ",
                      {"利好": "na_bull", "利空": "na_bear"}.get(d,
                                                                  "na_neutral")))
        parts.append(("【级别】", "na_h"))
        parts.append((f"{lv}\n",
                      {"强": "na_strong", "中": "na_mid"}.get(lv, "na_weak")))

        parts.append(("\n【关联个股】\n", "na_h"))
        stocks = str(parsed.get("关联个股", "—") or "—")
        if stocks.strip() not in ("", "—"):
            for s in re.split(r"[、,，]\s*", stocks):
                if s.strip():
                    parts.append((f"{s.strip()}   ", "na_stock"))
            parts.append(("\n", ""))
        else:
            parts.append(("—\n", "na_neutral"))

        def _body(text, base="na_body"):
            for seg in re.split(r"(利好|利空|涨停|跌停|大涨|大跌)", text or ""):
                if not seg:
                    continue
                tag = {"利好": "na_bull", "利空": "na_bear",
                       "涨停": "na_bull", "跌停": "na_bear",
                       "大涨": "na_bull", "大跌": "na_bear"}.get(seg, base)
                parts.append((seg, tag))

        for label, key in (("【解读】", "解读"), ("【影响路径】", "影响"),
                           ("【风险】", "风险")):
            parts.append((f"\n{label}\n", "na_h"))
            _body(parsed.get(key) or "（无）")
            parts.append(("\n", ""))
        _na_write(parts)

    def _na_add_row(it, parsed):
        key = f"{it.get('title', '')}|{it.get('link', '')}"
        _na_results[key] = {"item": it, "parsed": parsed}
        tag = {"利好": "bull", "利空": "bear"}.get(
            parsed.get("方向"), "neutral")
        iid = tv_na.insert("", tk.END, values=(
            it.get("published", ""), it.get("title", ""),
            parsed.get("方向", "—"), parsed.get("级别", "—"),
            parsed.get("关联个股", "—"), it.get("link", "")), tags=(tag,))
        tv_na.selection_set(iid)
        tv_na.see(iid)
        _na_show_detail(it, parsed)

    def _na_show_selected(_e=None):
        sel = tv_na.selection()
        if not sel:
            return
        v = tv_na.item(sel[0], "values")
        rec = _na_results.get(f"{v[1]}|{v[5]}")
        if rec:
            _na_show_detail(rec["item"], rec["parsed"])
        _mirror_load(v[5])          # 右下同步镜像该条资讯原文

    def _na_open_link():
        if tv_na.selection():
            v = tv_na.item(tv_na.selection()[0], "values")
            link = v[5]
        elif tv_news.selection():
            v = tv_news.item(tv_news.selection()[0], "values")
            link = v[3]
        else:
            return
        if link:
            webbrowser.open(link)

    # ── AI 整体解读：板块主线 + 个股排序 + 龙头/中军 ──
    def _na_collect_rows():
        rows = []
        if tv_na.get_children():
            for iid in tv_na.get_children():
                v = tv_na.item(iid, "values")
                rows.append({"title": v[1], "senti": v[2] or "—",
                             "level": v[3] or "—", "stocks": v[4] or ""})
        else:
            for iid in tv_news.get_children():
                v = tv_news.item(iid, "values")
                rows.append({"title": v[2], "senti": "—", "level": "—",
                             "stocks": ""})
        return rows

    def _na_show_insight(ins, n):
        parts = [("🤖 AI 资讯总解读\n", "na_title"),
                 (f"基于 {n} 条资讯 + 关联个股频次 + 当日盘面\n", "na_small"),
                 ("─" * 48 + "\n", "na_small")]
        main = ins.get("主线判断") or "—"
        parts.append(("\n【主线判断】 ", "na_h"))
        parts.append((main + "  ",
                      "na_strong" if ("大规模" in main or "中等" in main)
                      else "na_weak"))
        parts.append(((ins.get("主线名称") or "") + "\n", "na_sect"))

        if ins.get("板块"):
            parts.append(("\n【板块强弱】\n", "na_h"))
            for b in ins["板块"][:10]:
                if not isinstance(b, dict):
                    continue
                nm = str(b.get("板块", ""))
                d = str(b.get("方向", ""))
                st = str(b.get("强度", ""))
                parts.append((f"• {nm}  ", "na_sect"))
                parts.append((f"{d} ",
                              "na_bull" if "利好" in d else "na_bear"))
                parts.append((f"{st}  ",
                              "na_strong" if "强" in st else "na_mid"))
                if b.get("逻辑"):
                    parts.append((str(b["逻辑"]), "na_body"))
                reps = b.get("代表个股") or []
                if isinstance(reps, list) and reps:
                    parts.append(("  " + "、".join(map(str, reps[:4])),
                                  "na_stock"))
                parts.append(("\n", ""))

        if ins.get("个股排序"):
            parts.append(("\n【个股排序】\n", "na_h"))
            for i, s in enumerate(ins["个股排序"][:10], 1):
                if not isinstance(s, dict):
                    continue
                nm = str(s.get("名称", ""))
                cd = str(s.get("代码", ""))
                role = str(s.get("角色", ""))
                d = str(s.get("方向", ""))
                cnt = s.get("提及次数", "")
                parts.append((f"{i}. {nm}", "na_stock"))
                parts.append((f"({cd}) " if cd else " ", "na_small"))
                parts.append((f"{role} ",
                              "na_strong" if role == "龙头"
                              else "na_sect" if role == "中军"
                              else "na_weak"))
                parts.append((f"{cnt}次 ", "na_neutral"))
                parts.append((f"{d} ",
                              "na_bull" if "利好" in d
                              else "na_bear" if "利空" in d
                              else "na_neutral"))
                parts.append((f"{s.get('理由', '')}\n", "na_body"))

        for label, key in (("【判断依据】", "判断依据"),
                           ("【大盘环境】", "大盘环境"),
                           ("【风险提示】", "风险提示")):
            if ins.get(key):
                parts.append((f"\n{label}\n", "na_h"))
                parts.append((ins[key] + "\n", "na_body"))
        if ins.get("操作建议"):
            parts.append(("\n【操作建议】\n", "na_h"))
            for i, a in enumerate(ins["操作建议"], 1):
                parts.append((f"{i}. {a}\n", "na_body"))
        _na_write(parts)

    def _na_global_insight():
        if state.get("insight_busy"):
            messagebox.showinfo("提示", "AI 解读进行中，请稍候", parent=win)
            return
        rows = _na_collect_rows()
        if not rows:
            messagebox.showinfo(
                "提示", "请先「开始扫描」，最好先做逐条分析再点 AI解读",
                parent=win)
            return
        rows = rows[:60]
        freq = Counter()
        for r in rows:
            for s in re.split(r"[、,，]\s*", r["stocks"] or ""):
                s = s.strip()
                if s and s != "—":
                    freq[s] += 1
        lines = []
        for i, r in enumerate(rows, 1):
            lines.append(f"{i}) [{r['senti']}/{r['level']}] {r['title']}"
                         + (f" | 个股：{r['stocks']}"
                            if r["stocks"] not in ("", "—") else ""))
        freq_txt = "\n".join(f"{k}: {v} 次"
                             for k, v in freq.most_common(30)) or "（无）"
        market = ""
        try:
            market = (mkt_txt.get("1.0", "end").strip() + "\n"
                      + mkt_txt2.get("1.0", "end").strip())[:1200]
        except Exception:
            pass

        state["insight_busy"] = True
        btn_na_ai.config(state=tk.DISABLED)
        na_status.set("🧠 AI 正在研判板块主线与个股排序 ...")

        def _bg():
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                raw = _call_ai_safe_vv(
                    _na_insight_prompt("\n".join(lines), freq_txt, market),
                    system="你是资深A股主线分析师，擅长从资讯密度与个股频次判断主线级别。",
                    max_tokens=1800)
                ins = _na_parse_insight(raw)
                if not (ins.get("板块") or ins.get("个股排序")
                        or ins.get("主线判断")):
                    from ui.zuxun_hotmoney import _ai_fail_reason
                    raise RuntimeError(_ai_fail_reason())
                _ui(lambda: _na_show_insight(ins, len(rows)))
                _ui(lambda: na_status.set(
                    f"✅ AI解读完成：{ins.get('主线判断') or '已生成'}"
                    f"（{len(rows)}条资讯）"))
            except Exception as e:
                msg = str(e)[:90]
                _ui(lambda: na_status.set(f"❌ AI解读失败：{msg}"))
                _ui(lambda: messagebox.showerror("AI解读失败", msg,
                                                 parent=win))
            finally:
                state["insight_busy"] = False
                _ui(lambda: btn_na_ai.config(state=tk.NORMAL))

        threading.Thread(target=_bg, daemon=True).start()

    def _na_load_saved():
        try:
            for row in _na_saved(300):
                ts, title, senti, level, stocks, link, result = row
                try:
                    parsed = json.loads(result or "{}")
                except Exception:
                    parsed = {"解读": result or ""}
                it = {"published": ts, "source": "", "title": title,
                      "link": link or ""}
                tag = {"利好": "bull", "利空": "bear"}.get(senti, "neutral")
                tv_na.insert("", tk.END, values=(
                    ts, title, senti or "—", level or "—", stocks or "—",
                    link or ""), tags=(tag,))
                _na_results[f"{title}|{link or ''}"] = {
                    "item": it, "parsed": parsed}
        except Exception:
            traceback.print_exc()

    def _na_run(mode_, quiet=False, limit=None):
        if state.get("ana_busy"):
            if not quiet:
                messagebox.showinfo("提示", "正在分析中，请稍候或点「停止」",
                                    parent=win)
            return
        if mode_ == "all":
            targets = _na_items_from_tv(tv_news)
        else:
            sel = tv_news.selection()
            if not sel:
                if not quiet:
                    messagebox.showinfo(
                        "提示", "请先在「📰 资讯采集」里选中资讯（可多选）",
                        parent=win)
                return
            if mode_ == "one":
                sel = sel[:1]
            targets = _na_items_from_tv(tv_news, sel)
        targets = [t for t in targets if t.get("title")]
        if limit:
            targets = targets[:limit]          # 一键流程：只分析最新若干条
        if not targets:
            if not quiet:
                messagebox.showinfo("提示", "没有可分析的资讯，请先「开始扫描」",
                                    parent=win)
            return
        cache = _na_cache_all()
        hit_n = sum(1 for t in targets
                    if f"{t['title']}|{t.get('link', '')}" in cache)
        new_n = len(targets) - hit_n
        if not quiet and not messagebox.askyesno(
                "AI 资讯分析",
                f"共 {len(targets)} 条资讯：已有分析结果 {hit_n} 条（直接复用，"
                f"不调用 AI），需新分析 {new_n} 条。\n"
                f"新分析结果会自动保存到资讯库。是否继续？", parent=win):
            return

        state["ana_busy"] = True
        _na_stop.clear()
        btn_na_stop.config(state=tk.NORMAL)
        for b in (btn_na_one, btn_na_multi, btn_na_all):
            b.config(state=tk.DISABLED)
        total = len(targets)
        na_status.set(f"⏳ AI 分析 0/{total} ...")
        prog.configure(value=0, maximum=total)

        def _bg():
            ok = hit = saved = 0
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                for i, it in enumerate(targets, 1):
                    if _na_stop.is_set():
                        break
                    key = f"{it.get('title', '')}|{it.get('link', '')}"
                    parsed = cache.get(key)
                    if parsed:
                        hit += 1
                        if auto_db_var.get():
                            _na_db_save(it, parsed)   # 已在分析表，补齐资讯库
                        _ui(lambda i=i, it=it: na_status.set(
                            f"📂 命中已有分析 {i}/{total}：{it['title'][:26]}"))
                    else:
                        _ui(lambda i=i, it=it: na_status.set(
                            f"🧠 AI 分析 {i}/{total}：{it['title'][:26]}"))
                        try:
                            if (it.get("link") or "").startswith("http") and \
                                    (mode_ != "all" or total <= 40):
                                it = dict(it, content=_na_fetch_body(it["link"]))
                            raw = _call_ai_safe_vv(
                                _na_prompt(it),
                                system="你是资深A股资讯分析师，擅长把新闻快速拆解为影响方向、级别与关联个股。",
                                max_tokens=900)
                            parsed = _na_parse(raw)
                            if not parsed.get("解读"):
                                raise RuntimeError("AI 无有效返回")
                            ok += 1
                        except Exception as e:
                            parsed = {"解读": f"分析失败：{str(e)[:80]}",
                                      "方向": "—", "级别": "—",
                                      "关联个股": "—", "影响": "", "风险": ""}
                        try:
                            _na_upsert(it, parsed)
                        except Exception:
                            traceback.print_exc()
                        if auto_db_var.get() and _na_db_save(it, parsed) == 1:
                            saved += 1
                        cache[key] = parsed
                    _ui(lambda it=it, parsed=parsed: _na_add_row(it, parsed))
                    _ui(lambda i=i: prog.configure(value=i))
            except Exception:
                traceback.print_exc()
                _ui(lambda: na_status.set("❌ 资讯分析异常，中断（详见控制台）"))
            finally:
                _ui(lambda: na_status.set(
                    ("⏹ 已停止 " if _na_stop.is_set() else "✅ 资讯分析完成 ")
                    + f"新分析 {ok} · 复用 {hit} · 自动入库 {saved}"
                    + f"（共 {total} 条）"))
                _ui(lambda: prog.configure(value=0, maximum=100))
                _ui(lambda: btn_na_stop.config(state=tk.DISABLED))
                _ui(lambda: [b.config(state=tk.NORMAL)
                             for b in (btn_na_one, btn_na_multi, btn_na_all)])
                state["ana_busy"] = False

        threading.Thread(target=_bg, daemon=True).start()

    def _na_on_tab(_e=None):
        try:
            if nb.index("current") == nb.index(tab_nana) \
                    and not tv_na.get_children():
                _na_load_saved()
        except Exception:
            pass

    nb.bind("<<NotebookTabChanged>>", _na_on_tab)

    def _load_last():
        """打开弹窗先展示上次完整结果，不必等抓取（妖股 / 主线都支持）。"""
        if _restore_last():
            return
        if mode != "yaogu":
            status_var.set(
                f"就绪：暂无上次{cfg['prefix']}结果，点「开始扫描」抓取资讯")
            return
        try:
            from ui import yaogu_profile as yp
            rows = yp.load_recent(7, 200)
        except Exception as e:
            print(f"[妖股存档] 读取失败: {e}", flush=True)
            return
        if not rows:
            status_var.set(f"就绪：暂无历史存档，点「开始扫描」抓取{cfg['prefix']}资讯")
            return
        tv_lt.delete(*tv_lt.get_children())
        tv_sc.delete(*tv_sc.get_children())
        seen = set()
        synth = []      # 仅骨架存档：给综合判断/妖股判别一个可用的最小行
        for r in rows:
            c = str(r["code"])
            if c in seen:
                continue
            seen.add(c)
            tv_lt.insert("", tk.END, values=(
                r["name"], c, "—", "—", r["boards"],
                f"{float(r['score']):.0f}", r["score"], r["role"],
                _cal_tag(c, r["name"]), _fund_tag(c, r["name"])))
            tv_sc.insert("", tk.END, values=(
                r["name"], c, f"{float(r['score']):.0f}", r["role"],
                r["role"], r["strength"], r["industry"], "—",
                _cal_tag(c, r["name"]), _fund_tag(c, r["name"])))
            synth.append({
                "name": r["name"], "code": c, "mentions": 0,
                "limit5": int(r["boards"] or 0), "boards": int(r["boards"] or 0),
                "pct5": 0.0, "pos60": 50.0, "xinfa": float(r["score"]),
                "skill": None, "skill_names": "", "mood": float(r["score"]),
                "mood_txt": r["strength"] or "", "hot": 0,
                "total": float(r["score"]), "checks": [],
                "industry": r["industry"] or "其他", "cap": 0.0,
                "trend": "", "now": 0.0, "pct": 0.0, "facts": {}})
        state["comp_rows"] = synth      # 不写入完整快照，避免回落成假数据
        top = rows[0]["date"]
        try:
            btn_comp.config(state=tk.NORMAL)   # 已载入存档，也可综合判断
        except Exception:
            pass
        status_var.set(
            f"已载入上次妖股存档 {len(seen)} 只（{top}）；"
            f"双击查看K线+情绪气候，点「开始扫描/刷新监测」实时更新")
        _log(f"📂 已载入历史妖股 {len(seen)} 只（最近日期 {top}）")
        _maybe_auto_disc(synth)         # 妖股判别页别空着

    # ── 🧠 综合判断（Tab，打开先显示上次保存结果）──
    tab_comp = tk.Frame(nb, bg="#0f1620")
    nb.add(tab_comp, text=" 🧠 综合判断 ")
    comp_state = {"built": False}

    win.after(300, _load_last)

    def _comprehensive():
        """🧠 综合判断：龙头/中军/跟风 + 板块强度 + 资金路线 + 市场象限"""
        rows = state.get("rows") or state.get("comp_rows") or []
        if not (rows or state.get("items")):
            _restore_last()                 # 盘后：直接读上次结果
            rows = state.get("rows") or state.get("comp_rows") or []
        if not (rows or state.get("items")):
            messagebox.showinfo(
                "提示", "暂无扫描结果：请点「开始扫描」抓取，"
                        "或先用「📂 从资讯库获取」载入已存数据",
                parent=win)
            return
        try:
            nb.select(tab_comp)
        except Exception:
            pass
        if comp_state["built"]:
            return
        try:
            from ui.comprehensive import show_comprehensive
            show_comprehensive(win, rows, mode=mode, embedded=True,
                               container=tab_comp)
            comp_state["built"] = True
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("综合判断", f"打开失败：{e}", parent=win)

    def _hf_participation():
        """⚡ 高频参与度：大数据建模衡量高频资金在个股中的参与活跃程度"""
        rows = state.get("rows") or []
        if not rows:
            _restore_last()
            rows = state.get("rows") or []
        if not rows:
            messagebox.showinfo(
                "提示", "暂无扫描结果：请点「开始扫描」抓取，"
                        "或先用「📂 从资讯库获取」载入已存数据",
                parent=win)
            return
        focus = None
        for tv in (tv_lt, tv_sc, tv_disc):
            try:
                sel = tv.selection()
            except Exception:
                sel = ()
            if not sel:
                continue
            v = tv.item(sel[0], "values")
            if v and len(v) > 1:
                focus = str(v[1]).zfill(6)
                break
        try:
            from ui.hf_participation import show_hf_participation
            show_hf_participation(win, rows, mode=mode, focus=focus)
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("高频参与度", f"打开失败：{e}", parent=win)

    def _predict_rise():
        """🚀 预测大涨：判断当前选中股（或弹窗内输入）今日是否大涨并溯源信号"""
        rows = state.get("rows") or []
        focus = None
        for tv in (tv_lt, tv_sc, tv_disc):
            try:
                sel = tv.selection()
            except Exception:
                sel = ()
            if not sel:
                continue
            v = tv.item(sel[0], "values")
            if v and len(v) > 1:
                focus = (str(v[1]).zfill(6), str(v[0]))
                break
        try:
            from ui.predict_rise import show_predict_rise
            show_predict_rise(win, pool=rows, focus=focus)
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("预测大涨", f"打开失败：{e}", parent=win)

    def _stock_analog():
        """当前选中个股 → 🐟 个股类比分时弹窗。"""
        row = None
        for tv in (tv_lt, tv_sc, tv_disc):
            try:
                sel = tv.selection()
            except Exception:
                sel = ()
            if not sel:
                continue
            v = tv.item(sel[0], "values")
            if not v:
                continue
            code = str(v[1]).zfill(6)
            row = {"name": v[0], "code": code}
            break
        if row is None:
            rows = state.get("rows") or []
            if rows:
                row = rows[0]
        if not row:
            messagebox.showinfo("提示", "请先扫描或选中一只个股", parent=win)
            return
        try:
            from ui.tab_stock_analog import show_stock_analog_dialog
            show_stock_analog_dialog(
                win, row["code"], row.get("name", ""),
                pool=[(r.get("code", ""), r.get("name", ""))
                      for r in (state.get("rows") or [])][:80])
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("个股类比", f"打开失败：{e}", parent=win)

    def _comp_on_tab(_e=None):
        """切到综合判断 Tab 时按需构建（内部会先显示上次保存结果）。"""
        try:
            if nb.index("current") != nb.index(tab_comp):
                return
            if not comp_state["built"] and (state.get("rows")
                                            or state.get("comp_rows")
                                            or state.get("items")):
                _comprehensive()
        except Exception:
            traceback.print_exc()

    nb.bind("<<NotebookTabChanged>>", _comp_on_tab, add="+")

    def _fill_news(items):
        tv_news.delete(*tv_news.get_children())
        for it in sorted(items, key=lambda x: x.get("published", ""),
                         reverse=True)[:300]:
            tv_news.insert("", tk.END, values=(
                it.get("published", ""), it.get("source", ""),
                it.get("title", ""), it.get("link", "")), tags=("hot",))

    def _ai_lines(items, counter, rows):
        """生成「分析结果」文本（扫描完成 / 无存档时）。"""
        kws = Counter()
        for it in items:
            kws.update(it.get("hits") or [])
        top = counter.most_common(10)
        lines = [cfg["head"], "=" * 46,
                 f"抓取命中：{len(items)} 条｜涉及股票：{len(counter)} 只",
                 f"热门关键词：{'、'.join(f'{k}({v})' for k, v in kws.most_common(8))}",
                 "", "🐲 提及最多的股票："]
        for n, c in top:
            lines.append(f"  {n}（{state['name_map'].get(n, '?')}）  {c} 次")
        lines.append("")
        lines.append("⭐ 评分前列：")
        for r in rows[:8]:
            lines.append(
                f"  {r['name']}  综合{r['total']}｜心法{r['xinfa']}｜"
                f"Skill {r['skill'] if r['skill'] is not None else '-'}｜"
                f"情绪{r['mood']}｜{r['industry']}")

        def _fmt(pred, tmpl):
            xs = [tmpl(r) for r in rows if pred(r)]
            return "、".join(xs) if xs else "无"

        lines += ["", "🏷 涨停 / 连板 / 加速",
                  "  涨停：" + _fmt(lambda r: r["limit5"] > 0,
                                   lambda r: r["name"]),
                  "  连板：" + _fmt(lambda r: r["boards"] >= 2,
                                   lambda r: f"{r['name']}({r['boards']}板)"),
                  "  首板：" + _fmt(lambda r: r["boards"] == 1,
                                   lambda r: r["name"]),
                  "  加速：" + _fmt(lambda r: r["boards"] == 0 and
                                   r["pct5"] >= 15,
                                   lambda r: f"{r['name']}({r['pct5']:+.0f}%)")]
        lines += ["", "⚠ 规则化统计，仅供研究参考，不构成投资建议。"]
        return "\n".join(lines)

    def _fill_ai(text):
        state["ai_text"] = text
        ai_text.config(state=tk.NORMAL)
        ai_text.delete("1.0", tk.END)
        ai_text.insert("1.0", text)
        ai_text.config(state=tk.DISABLED)

    def _fill_tables(rows):
        tv_lt.delete(*tv_lt.get_children())
        tv_sc.delete(*tv_sc.get_children())
        for r in rows:
            try:
                tv_lt.insert("", tk.END, values=(
                    r["name"], r["code"], r["mentions"], r["limit5"],
                    r["boards"], f"{r['pct5']:+.1f}%", f"{r['pos60']:.0f}%",
                    r["total"], _cal_tag(r["code"], r["name"]),
                    _fund_tag(r["code"], r["name"])))
            except Exception:
                traceback.print_exc()
            try:
                tv_sc.insert("", tk.END, values=(
                    r["name"], r["code"], r["total"], r["xinfa"],
                    r["skill"] if r["skill"] is not None else "-",
                    r["mood"], r["industry"],
                    f"{r['cap']:.1f}" if r["cap"] else "—",
                    _cal_tag(r["code"], r["name"]),
                    _fund_tag(r["code"], r["name"])))
            except Exception:
                traceback.print_exc()

    def _fill_mon_snapshot(rows, ts):
        """实时监测先用上次扫描的行情快照占位（不联网），点刷新再取实时。"""
        tv_mon.delete(*tv_mon.get_children())
        tm = (ts or "")[11:16] or "—"
        n = 0
        for r in (rows or [])[:15]:
            f = r.get("facts") or {}
            price = f.get("now") or r.get("now")
            if not price:
                continue
            pct = f.get("pct")
            if pct is None:
                pct = r.get("pct")
            vr = f.get("vol_ratio")
            try:
                tv_mon.insert("", tk.END, values=(
                    tm, r.get("name", ""), r.get("code", ""),
                    f"{float(price):.2f}", f"{float(pct or 0):+.2f}", "—",
                    "—", f"{float(vr):.2f}" if vr else "—", "扫描快照",
                    _cal_tag(r.get("code", ""), r.get("name", "")),
                    _fund_tag(r.get("code", ""), r.get("name", ""))))
                n += 1
            except Exception:
                traceback.print_exc()
        return n

    def _fill_disc(rows):
        tv_disc.delete(*tv_disc.get_children())
        disc_cache.clear()
        state["disc_rows"] = []
        for r in rows or []:
            try:
                _disc_add(r)
            except Exception:
                traceback.print_exc()

    def _maybe_auto_disc(rows):
        """妖股判别页为空/无效时，按扫描结果后台补算一次（本地行情+K线）。"""
        if not rows or state.get("disc_busy"):
            return
        if any(r.get("ok") for r in (state.get("disc_rows") or [])):
            return
        codes = [str(r.get("code", "")) for r in rows][:8]
        codes = [c for c in codes if re.fullmatch(r"\d{6}", c)]
        if not codes:
            return

        def _do():
            if not state.get("disc_busy"):
                _log("🔄 妖股判别页无有效数据，正在按扫描结果补算…")
                _disc_run(codes)
        try:
            win.after(800, _do)
        except Exception:
            pass

    def _paint(items, counter, rows, saved=None, auto_ana=True):
        """把数据铺到各 Tab（扫描完成与盘后读档共用同一套渲染）。"""
        saved = saved or {}
        state["items"] = items
        state["counter"] = counter
        state["rows"] = rows
        state["scores"] = rows
        try:
            btn_comp.config(state=tk.NORMAL)   # 数据已齐，可综合判断
            btn_mon.config(state=tk.NORMAL)
        except Exception:
            pass
        _fill_news(items)
        _fill_ai(saved.get("ai_text") or _ai_lines(items, counter, rows))
        state["mind_text"] = saved.get("mind_text") or ""
        _fill_tables(rows)
        _fill_disc(saved.get("disc"))
        if rows:
            _fill_mon_snapshot(rows, state.get("last_ts") or "")
        state["mon_hist"] = {}
        state["mon_alerts"] = {}
        state["mon_last"] = {}
        try:
            win.update_idletasks()
        except Exception:
            pass
        _draw_mindmap()
        _draw_chart()
        win.after(200, _draw_wordcloud)
        try:
            _fill_market()
        except Exception:
            traceback.print_exc()
        _maybe_auto_disc(rows)
        if not auto_ana:
            return
        try:
            if rows:
                _show_stock_analysis(rows[0]["name"], rows[0]["code"])
            elif counter:
                n0, _c0 = counter.most_common(1)[0]
                c0 = state["name_map"].get(n0)
                if c0:
                    _show_stock_analysis(n0, c0)
        except Exception:
            traceback.print_exc()

    def _save_last():
        """把本次完整结果存入本地快照，盘后重开直接读取（不联网、不重算）。"""
        rows = state.get("rows") or []
        counter = state.get("counter") or Counter()
        if not rows and not counter:
            return
        items = [{"source": it.get("source", ""),
                  "title": it.get("title", ""),
                  "content": (it.get("content") or "")[:300],
                  "link": it.get("link", ""),
                  "published": it.get("published", ""),
                  "hits": list(it.get("hits") or [])}
                 for it in (state.get("items") or [])[:600]]
        names = set(counter.keys()) | {r.get("name") for r in rows}
        payload = {
            "mode": mode,
            "ts": state.get("last_ts") or datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "items": items,
            "counter": dict(counter),
            "rows": rows,
            "name_map": {n: c for n, c in (state.get("name_map") or {}).items()
                         if n in names},
            "ai_text": state.get("ai_text") or "",
            "mind_text": state.get("mind_text") or "",
            "disc": state.get("disc_rows") or [],
            "disc_mood": disc_mood.get(),
        }
        try:
            with open(_last_path(mode), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, default=str)
        except Exception as e:
            print(f"[妖股存档] 写入失败: {e}", flush=True)

    def _restore_last():
        """读取上次扫描快照并完整回填界面（分析结果/词云/思维导图/龙头/评分/判别）。"""
        try:
            with open(_last_path(mode), encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            return False
        rows = d.get("rows") or []
        counter = Counter(d.get("counter") or {})
        items = d.get("items") or []
        for it in items:                    # 兼容早期快照（无 content 字段）
            it.setdefault("content", "")
            it.setdefault("hits", [])
            it.setdefault("source", "")
            it.setdefault("published", "")
        if not rows and not counter:
            return False
        for r in rows:                       # checks 存档后是 list，还原成 tuple
            if isinstance(r.get("checks"), list):
                r["checks"] = [tuple(x) if isinstance(x, list) else x
                               for x in r["checks"]]
            for k in ("mentions", "limit5", "boards", "total", "xinfa",
                      "mood", "hot"):
                try:
                    r[k] = int(float(r.get(k) or 0))
                except Exception:
                    r[k] = 0
            for k in ("pct5", "pos60", "cap"):
                try:
                    r[k] = float(r.get(k) or 0)
                except Exception:
                    r[k] = 0.0
            if r.get("skill") is not None:
                try:
                    r["skill"] = int(float(r["skill"]))
                except Exception:
                    r["skill"] = None
            r.setdefault("industry", "-")
            r.setdefault("facts", {})
        state["name_map"] = d.get("name_map") or {}
        state["last_ts"] = d.get("ts") or ""
        try:
            disc_mood.set(d.get("disc_mood") or "分歧")
        except Exception:
            pass
        _paint(items, counter, rows, saved=d, auto_ana=False)
        ts = state["last_ts"] or "上次"
        status_var.set(
            f"📂 已载入上次扫描结果（{ts}）：资讯 {len(items)} 条 / "
            f"个股 {len(rows)} 只；点「开始扫描」可更新")
        _log(f"📂 已载入上次扫描结果（{ts}）：分析结果·词云·思维导图·"
             f"龙头计算·个股评分·妖股判别·综合判断 均为上次计算值")
        if not rows and counter:
            _rescore()
        return True

    def _rescore():
        """上次评分行为空（日线源当时失败）→ 用存档资讯后台补算评分。"""
        if state.get("rescore_busy"):
            return
        items, counter = state["items"], state["counter"]
        _log("🔄 上次评分缺失，正在按存档资讯补算评分（约 10~30 秒）…")
        status_var.set("🔄 上次评分缺失，正在补算评分…")

        def _bg():
            state["rescore_busy"] = True
            try:
                skills = _load_skills(3)
                new_rows = _score_stocks(counter.most_common(14), counter,
                                         items, state.get("name_map") or {},
                                         skills, _log, _step)
            except Exception:
                traceback.print_exc()
                new_rows = []
            finally:
                state["rescore_busy"] = False
            if new_rows:
                _ui(lambda: _render(items, counter, new_rows,
                                    ts=state.get("last_ts")))
            else:
                _ui(lambda: _log("⚠ 补算评分失败：日线源暂不可用，"
                                 "可稍后点「开始扫描」重试"))

        threading.Thread(target=_bg, daemon=True).start()

    def _render(items, counter, rows, ts=None):
        _step(96, "正在绘制思维导图 / 多维图 / 词云 …")
        _log("🖼 正在绘制图表（首次加载稍慢，请稍候）…")
        state["last_ts"] = ts or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _paint(items, counter, rows)
        try:
            from ui import yaogu_profile as yp
            n_saved = yp.save_rows(rows)
            if n_saved:
                _log(f"💾 妖股画像已落库：{n_saved} 只（供下次打开直接展示）")
        except Exception as e:
            print(f"[妖股存档] 保存失败: {e}", flush=True)
        _save_last()

    def _stop():
        if not state["running"]:
            return
        state["cancel"].set()
        state["stage"] = "正在终止（等待当前请求返回）…"
        status_var.set(state["stage"])
        _log("⏹ 收到终止请求，将在当前请求返回后停止…")
        btn_stop.config(state=tk.DISABLED)

    def _heartbeat():
        if not state["running"]:
            return
        el = int(time.time() - state["t0"])
        status_var.set(f"{state['stage']}（已用 {el}s）")
        win.after(700, _heartbeat)

    def _set_running(on):
        state["running"] = on
        btn_start.config(state=tk.DISABLED if on else tk.NORMAL)
        btn_stop.config(state=tk.NORMAL if on else tk.DISABLED)

    def _start():
        if state["running"]:
            return
        kws = [k.strip() for k in re.split(r"[,，\s]+", kw_var.get())
               if k.strip()]
        if not kws:
            messagebox.showwarning("提示", f"请填写{cfg['prefix']}关键词", parent=win)
            return
        state["cancel"] = threading.Event()
        state["t0"] = time.time()
        state["stage"] = "启动中"
        _set_running(True)
        prog.configure(value=0)
        _log(f"🚀 开始{cfg['prefix']}扫描：" + "、".join(kws))
        win.after(300, _heartbeat)
        cancel = state["cancel"]

        def worker():
            old_to = socket.getdefaulttimeout()
            socket.setdefaulttimeout(15)   # 防止行情/网页请求无限卡住
            try:
                items = _crawl(kws, _log, _step, cancel)
                if cancel.is_set():
                    _step(100, "已终止")
                    _log(f"⏹ 已终止：采集到 {len(items)} 条，未继续分析")
                    if items:
                        nm = _load_name_map(_log, cancel)
                        cnt, _ev = _extract_stocks(items, nm)
                        state["name_map"] = nm
                        _ui(lambda: _render(items, cnt, []))
                    return
                _step(58, "正在写入资讯数据库 …")
                added = _save_articles(items, cfg["prefix"])
                _log(f"💾 入库完成：新增 {added} 条（命中 {len(items)} 条）")
                _step(60, "正在提取提及股票（加载股票名称表）…")
                name_map = _load_name_map(_log, cancel)
                counter, _ev = _extract_stocks(items, name_map)
                state["name_map"] = name_map
                _log(f"🔍 识别股票 {len(counter)} 只，"
                     f"Top: {counter.most_common(5)}")
                skills = _load_skills(3)
                if skills:
                    _log("🧠 已加载游资 Skill：" + "、".join(a for a, _c in skills))
                rows = _score_stocks(counter.most_common(14), counter,
                                     items, name_map, skills, _log, _step,
                                     cancel)
                if cancel.is_set():
                    _step(100, "已终止")
                    _log(f"⏹ 已终止：{len(items)} 条资讯 / {len(rows)} 只评分")
                    if items:
                        _ui(lambda: _render(items, counter, rows))
                    return
                _step(100, f"完成：{len(items)} 条资讯 / {len(rows)} 只评分")
                _ui(lambda: _render(items, counter, rows))
                _log("✅ 扫描完成；可点「🔄 刷新监测」获取行情并判断异动")
            except Exception as e:
                traceback.print_exc()
                _log(f"❌ 扫描失败：{e}")
                _ui(lambda: messagebox.showerror("扫描失败", str(e),
                                                 parent=win))
            finally:
                try:
                    socket.setdefaulttimeout(old_to)
                except Exception:
                    pass
                _ui(lambda: _set_running(False))

        threading.Thread(target=worker, daemon=True).start()

    def _on_close():
        state["mon_busy"] = False
        try:
            _save_last()                    # 关窗前存一次，下次打开直接读取
        except Exception:
            pass
        _INSTANCE.pop(mode, None)
        win.destroy()

    if embed is None:
        win.bind("<Escape>", lambda _e: _on_close())
        win.protocol("WM_DELETE_WINDOW", _on_close)

    # ── 对外控制接口：供「🚀 一键主线妖股」按 采集 → 分析 → 综合判断 串行调用 ──
    def _api_start():
        if not state["running"]:
            _start()
        return True

    def _api_analyze_all():
        if state.get("ana_busy"):
            return False
        _na_run("all", quiet=True, limit=40)
        return bool(state.get("ana_busy"))

    def _api_refresh_comp():
        """重算综合判断（先拆旧内容，保证数据是最新的）"""
        try:
            for w in list(tab_comp.winfo_children()):
                w.destroy()
        except Exception:
            pass
        comp_state["built"] = False
        try:
            _comprehensive()
        except Exception:
            traceback.print_exc()
        return comp_state["built"]

    def _api_refresh_charts():
        """重画思维导图 / 多维图 / 词云（页面隐藏时画不准，显示后补一次）"""
        for fn in (_draw_mindmap, _draw_chart):
            try:
                fn()
            except Exception:
                traceback.print_exc()
        try:
            _draw_wordcloud()
        except Exception:
            pass

    def _api_snapshot():
        """打包本次「股票池 + 资讯 + 综合判断文字」，供历史存档落盘"""
        rows = state.get("rows") or state.get("comp_rows") or []
        items = state.get("items") or []
        lines = []
        try:
            def _walk(w):
                yield w
                for c in w.winfo_children():
                    yield from _walk(c)
            for w in _walk(tab_comp):
                if not isinstance(w, tk.Canvas):
                    continue
                for i in w.find_all():
                    try:
                        if w.type(i) != "text":
                            continue
                        t = w.itemcget(i, "text")
                        if t and str(t).strip():
                            lines.append([str(t), str(w.itemcget(i, "fill")
                                                      or "#e6edf3")])
                    except Exception:
                        pass
        except Exception:
            traceback.print_exc()
        kws = []
        try:
            kws = [k for k in re.split(r"[,，\s]+", kw_var.get().strip()) if k]
        except Exception:
            pass
        return {"mode": mode, "stocks": rows, "news": items,
                "comp_lines": lines, "keywords": kws}

    _api = {"mode": mode, "win": win, "state": state,
            "status": status_var, "progress": prog, "nb": nb,
            "tab_news": tab_news, "tab_nana": tab_nana,
            "tab_mind": tab_mind, "tab_chart": tab_chart,
            "tab_comp": tab_comp,
            "start": _api_start, "analyze_all": _api_analyze_all,
            "refresh_comp": _api_refresh_comp,
            "refresh_charts": _api_refresh_charts,
            "snapshot": _api_snapshot}
    try:
        _API[mode] = _api
        target = embed if embed is not None else win
        target._yaogu_api = _api
    except Exception:
        pass


_EXPORT_CFG = os.path.expanduser("~/.stockyidong_export_dir.json")
_DEFAULT_EXPORT_DIR = os.path.expanduser("~/Desktop")


def _export_dir():
    """导出目录：默认桌面，可在「📁 目录」里改。"""
    d = ""
    try:
        with open(_EXPORT_CFG, "r", encoding="utf-8") as f:
            d = (json.load(f) or {}).get("dir") or ""
    except Exception:
        d = ""
    if not d:
        d = _DEFAULT_EXPORT_DIR
    if not os.path.isdir(d):
        alt = os.path.expanduser("~")
        d = alt if not os.path.isdir(d) else d
    return d


def _choose_export_dir(win):
    from tkinter import filedialog
    cur = _export_dir()
    d = filedialog.askdirectory(parent=win, title="选择导出目录",
                                initialdir=cur, mustexist=True)
    if not d:
        return
    try:
        with open(_EXPORT_CFG, "w", encoding="utf-8") as f:
            json.dump({"dir": d}, f, ensure_ascii=False)
    except Exception:
        pass
    try:
        messagebox.showinfo("导出目录", f"已设置为：\n{d}", parent=win)
    except Exception:
        pass


def _export_watch(win):
    """📤 提取当前窗口所有表格里的股票 → 同花顺自选 / 文本 / 图片（带时间）。"""
    import re
    import os
    import datetime

    pat = re.compile(r"^\d{6}$")
    rows = {}

    def _walk(w):
        yield w
        try:
            ch = w.winfo_children()
        except Exception:
            ch = []
        for c in ch:
            yield from _walk(c)

    for w in _walk(win):
        try:
            if not isinstance(w, ttk.Treeview):
                continue
        except Exception:
            continue
        heads = []
        try:
            for col in w["columns"]:
                heads.append(str(w.heading(col, "text")))
        except Exception:
            pass
        name_col = next((i for i, h in enumerate(heads)
                         if "名称" in h or "股票" in h), 1)
        for iid in w.get_children():
            try:
                vals = list(w.item(iid, "values"))
            except Exception:
                continue
            code = None
            for v in vals:
                s = str(v).strip()
                if pat.match(s):
                    code = s
                    break
            if not code:
                continue
            nm = ""
            if 0 <= name_col < len(vals):
                nm = str(vals[name_col]).strip()
            if not nm or pat.match(nm):
                for v in vals:
                    s = str(v).strip()
                    if 2 <= len(s) <= 10 and not re.search(r"[\d.%¥+]", s):
                        nm = s
                        break
            src = "表格" if "妖股" not in " ".join(heads) else "妖股"
            if any("板块" in h for h in heads):
                src = "板块/主线"
            d = rows.setdefault(code, {"name": nm, "src": set()})
            if nm and not d["name"]:
                d["name"] = nm
            d["src"].add(src)

    if not rows:
        messagebox.showinfo("提取保存", "当前窗口没提取到股票，请先扫描或打开综合判断。",
                            parent=win)
        return

    ts = datetime.datetime.now()
    stamp = ts.strftime("%Y%m%d_%H%M")
    human = ts.strftime("%Y-%m-%d %H:%M:%S")
    outdir = _export_dir()
    try:
        os.makedirs(outdir, exist_ok=True)
    except Exception:
        outdir = os.path.expanduser("~")

    def _mk(c):
        if c.startswith(("6", "9")):
            return "sh" + c
        if c.startswith(("8", "4")):
            return "bj" + c
        return "sz" + c

    items = sorted(rows.items(), key=lambda kv: kv[0])
    p_ths = os.path.join(outdir, f"同花顺自选_{stamp}.txt")
    p_code = os.path.join(outdir, f"代码清单_{stamp}.txt")
    p_read = os.path.join(outdir, f"自选清单_{stamp}.txt")
    p_png = os.path.join(outdir, f"自选清单_{stamp}.png")

    with open(p_ths, "w", encoding="utf-8") as f:
        f.write("\n".join(_mk(c) for c, _ in items) + "\n")
    with open(p_code, "w", encoding="utf-8") as f:
        f.write("\n".join(c for c, _ in items) + "\n")
    with open(p_read, "w", encoding="utf-8") as f:
        f.write(f"提取时间：{human}\n共 {len(items)} 只\n")
        f.write("格式说明：同花顺 → 自选股 → 导入，选 “同花顺自选_*.txt”\n")
        f.write("=" * 56 + "\n")
        for c, d in items:
            f.write(f"{c}  {d['name'] or '—'}  [{'/'.join(sorted(d['src']))}]\n")

    try:
        from PIL import Image as _Img, ImageDraw as _Draw, ImageFont as _Font
        W, rh, pad = 780, 30, 16
        H = 116 + rh * len(items)
        img = _Img.new("RGB", (W, H), "#FFFFFF")
        dr = _Draw.Draw(img)
        try:
            _fp_list = ["/System/Library/Fonts/STHeiti Light.ttc",
                        "/System/Library/Fonts/Hiragino Sans GB.ttc",
                        "/System/Library/Fonts/Supplemental/Songti.ttc",
                        "/Library/Fonts/Arial Unicode.ttf"]
            _fpath = None
            for _p in _fp_list:
                try:
                    _Font.truetype(_p, 20)
                    _fpath = _p
                    break
                except Exception:
                    continue
            if _fpath:
                ft = _Font.truetype(_fpath, 19)
                fb = _Font.truetype(_fpath, 23)
                fs = _Font.truetype(_fpath, 16)
            else:
                ft = fb = fs = _Font.load_default()
        except Exception:
            ft = fb = fs = _Font.load_default()
        dr.rectangle([0, 0, W, 58], fill="#00695C")
        dr.text((pad, 15), f"自选股清单 · 共 {len(items)} 只", font=fb,
                fill="#FFFFFF")
        dr.text((pad, 68), f"提取时间 {human}", font=fs, fill="#37474F")
        dr.text((pad + 420, 68), "同花顺导入：同花顺自选_*.txt",
                font=fs, fill="#37474F")
        dr.line([pad, 94, W - pad, 94], fill="#B0BEC5")
        y = 100
        for i, (c, d) in enumerate(items, 1):
            if i % 2 == 1:
                dr.rectangle([8, y - 3, W - 8, y + rh - 4], fill="#F5F7FA")
            dr.text((pad, y), f"{i:>3}", font=fs, fill="#90A4AE")
            dr.text((pad + 46, y), c, font=ft, fill="#1565C0")
            dr.text((pad + 150, y), (d["name"] or "—")[:10], font=ft,
                    fill="#212121")
            dr.text((pad + 320, y), "/".join(sorted(d["src"])), font=fs,
                    fill="#6D4C41")
            y += rh
        img.save(p_png)
        png_ok = True
    except Exception as e:
        print(f"[提取保存] 图片生成失败: {e}", flush=True)
        png_ok = False

    msg = (f"已提取 {len(items)} 只股票\n\n"
           f"同花顺自选：{p_ths}\n纯代码清单：{p_code}\n"
           + (f"图片：{p_png}\n" if png_ok else "")
           + f"文本：{p_read}\n\n目录：{outdir}\n"
           f"（要换目录点顶部「📁 目录」）")
    try:
        messagebox.showinfo("提取保存完成", msg, parent=win)
    except Exception:
        pass
    try:
        win._export_dir = outdir
    except Exception:
        pass


def open_mainline_scan(parent):
    """🧭 主线扫描：与妖股扫描同一套采集/分析/评分/监测流程。"""
    open_yaogu_scan(parent, "mainline")