"""InfoHubMixin - 信息聚合查询中心 v2
整合多数据源: 东方财富 / 百度财经 / 新浪财经 / 央视 / 知乎 / 热门板块
提供统一搜索框 + 历史记录 + 字体调节 + 接口降级 + 缓存
"""
import os, sys, re, json, time, threading, traceback, hashlib, urllib.parse
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, scrolledtext

try:
    import numpy as np
except ImportError:
    np = None
try:
    import pandas as pd
except ImportError:
    pd = None
try:
    import akshare as ak
    AKSHARE_OK = True
except ImportError:
    ak = None
    AKSHARE_OK = False

from datetime import datetime, timedelta

HISTORY_PATH = os.path.join(os.path.expanduser("~"), ".stockyidong_info_hub_history.json")
CACHE_DIR = os.path.join(os.path.expanduser("~"), ".stockyidong_info_cache")
MAX_HISTORY = 50

os.makedirs(CACHE_DIR, exist_ok=True)


# ═══════════════════════════════════════════════════════════════
# 通用重试装饰器
# ═══════════════════════════════════════════════════════════════
def _retry(fn, max_retries=3, base_sleep=1.5, label=""):
    """带指数退避的重试"""
    last_err = None
    for attempt in range(max_retries):
        try:
            return fn(), None
        except Exception as e:
            last_err = e
            if attempt < max_retries - 1:
                slp = base_sleep * (2 ** attempt)
                time.sleep(slp)
    return None, last_err


# ═══════════════════════════════════════════════════════════════
# 缓存读写
# ═══════════════════════════════════════════════════════════════
def _cache_get(key, max_age_hours=24):
    try:
        fp = os.path.join(CACHE_DIR, f"{key}.json")
        if not os.path.exists(fp):
            return None
        mtime = os.path.getmtime(fp)
        if time.time() - mtime > max_age_hours * 3600:
            return None
        with open(fp, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _cache_put(key, data):
    try:
        fp = os.path.join(CACHE_DIR, f"{key}.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def _make_search_link(keyword, engine="baidu"):
    """为没有原始链接的新闻构造搜索引擎链接"""
    if not keyword:
        return ""
    kw = urllib.parse.quote(keyword)
    templates = {
        # ── 主流搜索引擎 ──
        "baidu":     f"https://www.baidu.com/s?wd={kw}",
        "bing":      f"https://www.bing.com/search?q={kw}",
        "google":    f"https://www.google.com/search?q={kw}",
        # ── 财经新闻搜索 ──
        "eastmoney": f"https://so.eastmoney.com/news/s?keyword={kw}",
        "ths":       f"http://search.10jqka.com.cn/search?query={kw}",
        "sina":      f"https://search.sina.com.cn/?q={kw}&c=news",
        "cctv":      f"https://so.cctv.com/sousuo?wd={kw}",
        "cls":       f"https://www.cls.cn/searchPage?keyword={kw}&type=all",
        "xueliu":    f"https://xueqiu.com/k?q={kw}",
        "zhihu":     f"https://www.zhihu.com/search?q={kw}&type=content",
        "taoguba":   f"https://www.taoguba.com.cn/search?keyword={kw}",
        "jiuyan":    f"https://www.jiuyangongshe.com/search?q={kw}",
        "xuanstock": f"https://www.xuanstock.com/search?keyword={kw}",
        "akshare":   f"https://akshare.akfamily.xyz/data/stock/stock.html",
    }
    return templates.get(engine, templates["baidu"])


# ═══════════════════════════════════════════════════════════════
# 搜索历史持久化
# ═══════════════════════════════════════════════════════════════
def _load_history():
    try:
        if os.path.exists(HISTORY_PATH):
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []


def _save_history(queries):
    try:
        queries = queries[:MAX_HISTORY]
        with open(HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(queries, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _push_history(query):
    if not query or not query.strip():
        return
    query = query.strip()
    hist = _load_history()
    hist = [q for q in hist if q != query]
    hist.insert(0, query)
    _save_history(hist[:MAX_HISTORY])


# ═══════════════════════════════════════════════════════════════
# 数据源采集函数 (返回 list[dict], 失败时返回空列表 + 状态标记)
# ═══════════════════════════════════════════════════════════════

def _fetch_em_global_news():
    """东方财富全球财经要闻 — 加重试"""
    if not AKSHARE_OK:
        return [], False
    df, err = _retry(lambda: ak.stock_info_global_em(), max_retries=3, base_sleep=1.0, label="em_global")
    if df is None or df.empty or err is not None:
        # 降级: 用缓存
        cached = _cache_get("em_global_news", max_age_hours=6)
        if cached:
            return cached, False  # 缓存命中, 不算失败
        return [], True
    results = []
    title_col = next((c for c in df.columns if "标题" in str(c)), df.columns[0] if len(df.columns) else None)
    time_col = next((c for c in df.columns if "时间" in str(c) or "发布" in str(c) or "日期" in str(c)), None)
    link_col = next((c for c in df.columns if "链接" in str(c) or "url" in str(c).lower()), None)
    summary_col = next((c for c in df.columns if "摘要" in str(c) or "内容" in str(c)), None)
    for _, row in df.iterrows():
        results.append({
            "time": str(row[time_col])[:16] if time_col else "",
            "title": str(row[title_col]).strip()[:200] if title_col else "",
            "summary": str(row[summary_col])[:150] if summary_col else "",
            "link": str(row[link_col]) if link_col else "",
            "source": "东方财富",
        })
    _cache_put("em_global_news", results)
    return results, False


def _fetch_baidu_news():
    """百度财经新闻"""
    if not AKSHARE_OK:
        return [], False
    df, err = _retry(lambda: ak.news_economic_baidu(), max_retries=2, base_sleep=0.8, label="baidu")
    if df is None or df.empty or err is not None:
        cached = _cache_get("baidu_news", max_age_hours=24)
        if cached:
            return cached, False
        return [], True
    results = []
    for _, row in df.iterrows():
        event = str(row.get("事件", row.iloc[3] if len(row) > 3 else "")).strip()
        results.append({
            "time": f"{row.get('日期','')} {row.get('时间','')}".strip()[:16],
            "title": event[:200],
            "summary": f"地区:{row.get('地区','')} 公布:{row.get('公布','')} 预期:{row.get('预期','')}"[:180],
            "link": _make_search_link(event[:60], engine="baidu"),
            "source": "百度财经",
        })
    _cache_put("baidu_news", results)
    return results, False


def _fetch_sina_news():
    """新浪财经"""
    if not AKSHARE_OK:
        return [], False
    df, err = _retry(lambda: ak.stock_info_global_sina(), max_retries=2, base_sleep=0.6, label="sina")
    if df is None or df.empty or err is not None:
        cached = _cache_get("sina_news", max_age_hours=24)
        if cached:
            return cached, False
        return [], True
    results = []
    for _, row in df.iterrows():
        content = str(row.get("内容", row.iloc[1] if len(row) > 1 else "")).strip()
        results.append({
            "time": str(row.get("时间", row.iloc[0] if len(row) > 0 else ""))[:16],
            "title": content[:200],
            "summary": content[200:380] if len(content) > 200 else "",
            "link": _make_search_link(content[:60], engine="sina"),
            "source": "新浪财经",
        })
    _cache_put("sina_news", results)
    return results, False


def _fetch_cctv_news():
    """央视新闻"""
    if not AKSHARE_OK:
        return [], False
    df, err = _retry(lambda: ak.news_cctv(), max_retries=2, base_sleep=0.8, label="cctv")
    if df is None or df.empty or err is not None:
        cached = _cache_get("cctv_news", max_age_hours=24)
        if cached:
            return cached, False
        return [], True
    results = []
    title_col = next((c for c in df.columns if "标题" in str(c)), df.columns[0])
    link_col = next((c for c in df.columns if "链接" in str(c)), None)
    for _, row in df.iterrows():
        title = str(row[title_col]).strip()
        link = str(row[link_col]) if link_col else ""
        if not link or link == "nan":
            link = _make_search_link(title[:60], engine="cctv")
        results.append({
            "time": str(row.get("日期", row.get("时间", "")))[:16],
            "title": title[:200],
            "summary": "",
            "link": link,
            "source": "央视新闻",
        })
    _cache_put("cctv_news", results)
    return results, False


def _fetch_hot_sectors():
    """热门板块涨幅榜 — 多重试 + 多兜底 (新浪行业=0.1s极快兜底)"""
    if not AKSHARE_OK:
        return [], False

    def _parse_em_df(df):
        """解析东方财富板块格式"""
        results = []
        for rank, (_, row) in enumerate(df.iterrows(), 1):
            results.append({
                "rank": rank,
                "name": str(row.get("板块名称", row.iloc[1] if len(row) > 1 else ""))[:30],
                "pct": float(row.get("涨跌幅", row.iloc[3] if len(row) > 3 else 0) or 0),
                "leader": str(row.get("领涨股票", ""))[:15],
                "leader_pct": str(row.get("领涨股票涨幅", "")),
                "turnover": str(row.get("成交额", "")),
                "source": "板块",
            })
        return results

    def _parse_sina_df(df):
        """解析新浪行业板块格式"""
        results = []
        for rank, (_, row) in enumerate(df.iterrows(), 1):
            results.append({
                "rank": rank,
                "name": str(row.get("板块", ""))[:30],
                "pct": float(row.get("涨跌幅", 0) or 0),
                "leader": str(row.get("股票名称", ""))[:15],
                "leader_pct": f"{float(row.get('个股-涨跌幅', 0) or 0):.2f}%",
                "turnover": str(row.get("总成交额", "")),
                "source": "新浪行业",
            })
        return results

    # 1. 先试新浪板块 (极快 0.1s, 不太被限流)
    try:
        df_sina = ak.stock_sector_spot(indicator="新浪行业")
        if df_sina is not None and not df_sina.empty:
            results = _parse_sina_df(df_sina)
            if results:
                _cache_put("hot_sectors", results)
                return results, False
    except Exception:
        pass

    # 2. 东方财富概念板块
    df, err = _retry(lambda: ak.stock_board_concept_name_em(), max_retries=1, base_sleep=1.0, label="concept")
    if df is not None and not df.empty:
        results = _parse_em_df(df)
        if results:
            _cache_put("hot_sectors", results)
            return results, False

    # 3. 东方财富行业板块
    df2, err2 = _retry(lambda: ak.stock_board_industry_name_em(), max_retries=1, base_sleep=1.0, label="industry")
    if df2 is not None and not df2.empty:
        results = _parse_em_df(df2)
        if results:
            _cache_put("hot_sectors", results)
            return results, False

    # 4. 最终兜底: 本地缓存
    cached = _cache_get("hot_sectors", max_age_hours=6)
    if cached:
        return cached, False
    return [], True


# ═══════════════════════════════════════════════════════════════
# Keyword 过滤 — 带降级
# ═══════════════════════════════════════════════════════════════
def _apply_keyword_filter(rows, keyword, search_engines=None):
    """严格过滤 + 空结果降级为搜索链接行"""
    if not keyword or not keyword.strip():
        return rows, None
    if search_engines is None:
        search_engines = []
    kw = keyword.strip().lower()
    matched = []
    for r in rows:
        text = (r.get("title", "") + " " + r.get("summary", "") + " " + r.get("source", "")).lower()
        if kw in text:
            matched.append(r)
    if not matched:
        sub_words = [w for w in re.split(r"[\s,，;；/\\]+", keyword) if w]
        if len(sub_words) > 1:
            for r in rows:
                text = (r.get("title", "") + " " + r.get("summary", "") + " " + r.get("source", "")).lower()
                if any(w.lower() in text for w in sub_words):
                    matched.append(r)
    if matched:
        return matched, f"命中 {len(matched)} 条 (keyword='{keyword}')"
    # 完全没命中 → 返回搜索引擎跳转行
    fallback_rows = []
    site_names = {
        "baidu": "百度", "bing": "必应", "eastmoney": "东方财富",
        "ths": "同花顺", "sina": "新浪财经", "cls": "财联社",
        "xueliu": "雪球", "zhihu": "知乎", "taoguba": "淘股吧",
        "jiuyan": "韭研公社", "xuanstock": "选股宝",
    }
    for eng in search_engines:
        sname = site_names.get(eng, eng)
        fallback_rows.append({
            "title": f"🔍 前往{sname}搜索 '{keyword}'",
            "summary": "本地新闻未匹配, 双击打开搜索引擎",
            "link": _make_search_link(keyword, eng),
            "source": sname,
            "_is_fallback": True,
        })
    return fallback_rows, f"本地未匹配 '{keyword}', 已生成 {len(fallback_rows)} 条搜索跳转"


# ═══════════════════════════════════════════════════════════════
# 情感词典
# ═══════════════════════════════════════════════════════════════
_BULL_KW = ["暴涨", "涨停", "大涨", "突破", "新高", "反弹", "利好", "增持", "回购", "买入",
             "放量", "拉升", "爆发", "强势", "领涨", "超跌反弹", "飙升", "冲高", "封板", "加仓",
             "增长", "盈利", "利润", "超预期", "利好消息", "政策支持", "监管松绑", "奇迹日"]
_BEAR_KW = ["暴跌", "跌停", "大跌", "破位", "新低", "利空", "减持", "卖出", "缩量", "跳水",
             "崩盘", "弱势", "领跌", "风险", "退市", "清仓", "下跌", "回调", "杀跌", "处罚",
             "立案", "亏损", "商誉减值", "诉讼", "爆雷", "监管问询", "减持计划", "熔断"]
_MIRACLE_KW = ["暴涨", "大涨", "拉升", "奇迹", "爆发", "强势领涨", "涨停", "封板", "飙升", "放量突破", "集体爆发"]


def _classify_impact(txt):
    if not txt:
        return "⚪中性", set()
    b = sum(1 for k in _BULL_KW if k in txt)
    r = sum(1 for k in _BEAR_KW if k in txt)
    m = sum(1 for k in _MIRACLE_KW if k in txt)
    hits = set()
    for k in _MIRACLE_KW + _BULL_KW + _BEAR_KW:
        if k in txt:
            hits.add(k)
    if m >= 2:
        return "🦅强利好", hits
    if b > r:
        return "📈利好", hits
    if r > b:
        return "📉利空", hits
    return "⚪中性", hits


# ═══════════════════════════════════════════════════════════════
# InfoHubMixin
# ═══════════════════════════════════════════════════════════════
class InfoHubMixin:
    """信息聚合查询中心 Mixin"""

    def show_info_hub_dialog(self):
        """📰信息聚合: 统一搜索 + 多数据源 Tab + 历史记录"""
        _impl_info_hub(self)


# ═══════════════════════════════════════════════════════════════
# 主弹窗实现
# ═══════════════════════════════════════════════════════════════
def _impl_info_hub(self):
    import threading as _thr
    import webbrowser
    import urllib.parse

    win = self._safe_toplevel(self.root)
    win.title("📰信息聚合查询中心 · 多源数据 + 历史遍历 v2")
    win.geometry("1320x820")
    win.transient(self.root)

    # ── 顶部工具栏 ──
    top = ttk.Frame(win, padding=6)
    top.pack(fill=tk.X)

    # 默认 13pt = 比标准大 3 号 (电视机显示)
    DEFAULT_SIZE = 16  # +3 号, 电视机显示
    font_size_holder = [DEFAULT_SIZE]

    # ── Style 方案: Treeview 字体调节 ──
    try:
        style = ttk.Style()  # 不传 parent, 全局 style
        try:
            style.configure("InfoHub.Treeview", font=("Menlo", DEFAULT_SIZE), rowheight=DEFAULT_SIZE * 2 + 8)
            style.configure("InfoHub.Treeview.Heading", font=("Menlo", DEFAULT_SIZE, "bold"))
        except Exception:
            # 部分 macOS aqua 主题下 rowheight 不生效也没关系
            style.configure("InfoHub.Treeview", font=("Menlo", DEFAULT_SIZE))
            style.configure("InfoHub.Treeview.Heading", font=("Menlo", DEFAULT_SIZE, "bold"))
    except Exception:
        style = None  # 降级: 不创建 style, Treeview 用默认字体

    ttk.Label(top, text="🔤字号:").pack(side=tk.LEFT, padx=(0, 4))
    font_lbl = ttk.Label(top, text=f"{DEFAULT_SIZE}pt", font=("Menlo", DEFAULT_SIZE))
    font_lbl.pack(side=tk.LEFT, padx=(0, 12))
    font_scale = ttk.Scale(top, from_=9, to=20, orient=tk.HORIZONTAL, length=140,
                           command=lambda v: _update_font(int(float(v))))
    font_scale.set(DEFAULT_SIZE)
    font_scale.pack(side=tk.LEFT, padx=(0, 4))

    ttk.Label(top, text="🔍搜索关键字:").pack(side=tk.LEFT, padx=(12, 4))
    search_var = tk.StringVar(value="")
    search_entry = ttk.Entry(top, textvariable=search_var, width=28, font=("Menlo", DEFAULT_SIZE))
    search_entry.pack(side=tk.LEFT, padx=(0, 6))

    hist_btn = ttk.Button(top, text="📜历史", width=6,
                           command=lambda: _toggle_hist())
    hist_btn.pack(side=tk.LEFT, padx=(0, 4))

    # 用 lambda 包裹 + win.after(0, ...) 延迟执行, 避免闭包 UnboundLocalError
    search_btn = ttk.Button(top, text="🔍搜索",
                             command=lambda: _do_search())
    search_btn.pack(side=tk.LEFT, padx=(0, 4))
    ttk.Button(top, text="🔄刷新",
               command=lambda: _do_search()).pack(side=tk.LEFT, padx=(0, 4))
    ttk.Button(top, text="🗑️清空",
               command=lambda: search_var.set("")).pack(side=tk.LEFT, padx=(0, 4))

    # 🔬 深度分析按钮 (把当前数据存 DB → 弹窗)
    def _open_deep_analysis():
        _ensure_news_info_schema()
        # 把当前 win._all_rows 里有 link 的行存 DB
        for tab_key in ["em", "mix", "zhihu"]:
            for r in (win._all_rows.get(tab_key) or [])[:20]:
                if r.get("_is_fallback"):
                    continue
                url = r.get("link", "")
                if not url or not url.startswith("http"):
                    continue
                title = r.get("title", "")[:200]
                content = (r.get("title", "") + " " + r.get("summary", ""))[:500]
                src = r.get("source", "") or _detect_source(url)
                _save_news_to_db(title=title, content=content, url=url, source_site=src)
        # 拉完整数据
        all_local = []
        for rows in win._all_rows.values():
            if rows:
                all_local.extend(rows)
        import threading
        # 后台线程: 爬正文 → 存 DB, 同时立即开分析弹窗
        def _bg_crawl():
            for tab_key in ["em", "mix", "zhihu"]:
                for r in (win._all_rows.get(tab_key) or [])[:15]:
                    url = r.get("link", "")
                    if not url or not url.startswith("http"):
                        continue
                    if any(s in url for s in ["baidu.com/s", "bing.com/search", "search.eastmoney", "xueqiu.com/k", "taoguba.com.cn/search"]):
                        continue
                    title, full_text = _crawl_article_content(url)
                    if full_text and len(full_text) > 200:
                        score, label, bh, beh = _compute_sentiment(full_text)
                        themes = _detect_themes(full_text)
                        kws = _extract_keywords(full_text, top_n=15)
                        _save_news_to_db(
                            title=(r.get("title") or title)[:200],
                            content=(r.get("title") or title)[:500],
                            url=url, source_site=r.get("source") or _detect_source(url),
                            sentiment_score=score, sentiment_label=label,
                            keywords=[w for w,_ in kws],
                            bull_tags=list(bh.keys()), bear_tags=list(beh.keys()),
                            themes=[t for t,_ in themes],
                            hot_level=len(bh)+len(beh)+len(themes),
                            full_text=full_text,
                        )
        threading.Thread(target=_bg_crawl, daemon=True).start()
        # 先关信息聚合窗口 (可选, 不强制)
        keyword = search_var.get().strip()
        show_deep_analysis_dialog(self, news_rows=None, keyword=keyword)

    ttk.Button(top, text="🔬深度分析", width=10,
               command=lambda: _open_deep_analysis()).pack(side=tk.LEFT, padx=(4, 8))

    def _open_deep_analysis_v2():
        """主力视角深度分析 — 只针对本次搜索结果"""
        # 收集本次搜索结果 (跨 3 个 Tab: em/mix/zhihu)
        this_rows = []
        seen_urls = set()
        for tab_key in ["em", "mix", "zhihu"]:
            for r in (win._all_rows.get(tab_key) or []):
                if r.get("_is_fallback"):
                    continue  # 搜索引擎跳转行不算
                url = r.get("link", "") or r.get("url", "")
                # 搜索引擎链接不算 (baidu/s/bing/search.eastmoney/...)
                if url and any(s in url for s in ["baidu.com/s", "bing.com/search", "xueqiu.com/k", "taoguba.com.cn/search", "search.sina.com", "search.10jqka", "so.eastmoney.com"]):
                    continue
                dedup = (r.get("title", "") or r.get("content", "") or "")[:50] + url[:60]
                if dedup in seen_urls:
                    continue
                seen_urls.add(dedup)
                row_copy = dict(r)
                row_copy["url"] = url
                this_rows.append(row_copy)
        if not this_rows:
            # 兜底: 拉 DB 最近
            from ui.tab_info import _load_recent_news_from_db
            this_rows = _load_recent_news_from_db(hours=48)[:40]
        # 后台爬正文
        import threading
        def _bg_crawl():
            for r in this_rows[:20]:
                url = r.get("url", "")
                if not url or not url.startswith("http"):
                    continue
                try:
                    title, ft = _crawl_article_content(url)
                    if ft and len(ft) > 200:
                        r["full_text"] = ft
                        if not r.get("title"):
                            r["title"] = title
                        # 存库
                        _save_news_to_db(
                            title=(r.get("title") or title)[:200],
                            content=(r.get("title") or title)[:500],
                            url=url, source_site=r.get("source", "") or _detect_source(url),
                            full_text=ft,
                        )
                except Exception:
                    pass
        threading.Thread(target=_bg_crawl, daemon=True).start()
        keyword = search_var.get().strip()
        show_deep_analysis_dialog(self, news_rows=this_rows, keyword=keyword)

    # 替换原来的 _open_deep_analysis 为主力视角版本
    _open_deep_analysis = _open_deep_analysis_v2

    status_var = tk.StringVar(value="点击「🔍搜索」或按 Enter 开始采集多源数据 (不填关键字则展示全部)")
    ttk.Label(top, textvariable=status_var, foreground="#1565C0").pack(side=tk.RIGHT)

    search_entry.bind("<Return>", lambda e: _do_search())

    # ── 历史记录 Listbox ──
    hist_frame = ttk.Frame(win)
    hist_visible = [False]

    def _toggle_hist():
        if hist_visible[0]:
            hist_frame.pack_forget()
            hist_visible[0] = False
            hist_btn.configure(text="📜历史")
        else:
            hist_frame.pack(fill=tk.X, padx=6, pady=(0, 2))
            hist_visible[0] = True
            hist_btn.configure(text="📜收起")
            _refresh_hist_list()

    hist_title = ttk.Label(hist_frame, text="📜 搜索历史 (点击=重新搜索 / 双击=删除)",
                           foreground="#555", font=("Menlo", DEFAULT_SIZE))
    hist_title.pack(anchor="w")
    hist_list = tk.Listbox(hist_frame, height=4, font=("Menlo", DEFAULT_SIZE), bg="#FFFDE7")
    hist_list.pack(fill=tk.X, pady=2)

    def _refresh_hist_list():
        hist_list.delete(0, tk.END)
        for q in _load_history():
            hist_list.insert(tk.END, q)

    def _on_hist_click(event):
        sel = hist_list.curselection()
        if not sel:
            return
        search_var.set(hist_list.get(sel[0]))
        _do_search()

    def _on_hist_double(event):
        sel = hist_list.curselection()
        if not sel:
            return
        q = hist_list.get(sel[0])
        _save_history([h for h in _load_history() if h != q])
        _refresh_hist_list()

    hist_list.bind("<<ListboxSelect>>", _on_hist_click)
    hist_list.bind("<Double-Button-1>", _on_hist_double)

    # ── Notebook ──
    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # Tab 1: 🌐 全球财经要闻
    tab_em = ttk.Frame(nb, padding=4)
    nb.add(tab_em, text="🌐 全球财经要闻")
    tv_em = _make_tree(tab_em, [
        ("time", "时间", 100, "center"),
        ("title", "标题", 480, "w"),
        ("impact", "盘面影响", 110, "center"),
        ("kw_hit", "命中关键词", 160, "w"),
        ("source", "来源", 80, "center"),
        ("link", "🔗双击打开", 120, "w"),
    ], tags_cfg={
        "bull": ("background", "#E8F5E9"),
        "bear": ("background", "#FFEBEE"),
        "miracle": ("background", "#FFF3E0"),
        "neutral": ("background", "#FAFAFA"),
    })
    tv_em.tag_configure("link", foreground="#1976D2")

    # Tab 2: 📰 百度+新浪+央视
    tab_mix = ttk.Frame(nb, padding=4)
    nb.add(tab_mix, text="📰 百度+新浪+央视")
    tv_mix = _make_tree(tab_mix, [
        ("time", "时间", 130, "center"),
        ("title", "标题/事件", 500, "w"),
        ("summary", "摘要", 200, "w"),
        ("source", "来源", 90, "center"),
        ("link", "🔗双击打开", 120, "w"),
    ], tags_cfg={
        "baidu": ("background", "#E3F2FD"),
        "sina": ("background", "#F3E5F5"),
        "cctv": ("background", "#FFF8E1"),
    })

    # Tab 3: 🔥 热门板块
    tab_sector = ttk.Frame(nb, padding=4)
    nb.add(tab_sector, text="🔥 热门板块涨幅榜")
    tv_sector = _make_tree(tab_sector, [
        ("rank", "#", 45, "center"),
        ("name", "板块名称", 200, "w"),
        ("pct", "涨跌幅", 100, "center"),
        ("leader", "领涨股票", 140, "w"),
        ("leader_pct", "领涨涨幅", 85, "center"),
        ("turnover", "成交额", 140, "w"),
    ], tags_cfg={
        "bull": ("background", "#E8F5E9"),
        "bear": ("background", "#FFEBEE"),
    })

    # Tab 4: 💬 知乎热议
    tab_zhihu = ttk.Frame(nb, padding=4)
    nb.add(tab_zhihu, text="💬 知乎热议")
    tv_zhihu = _make_tree(tab_zhihu, [
        ("title", "标题/问题", 550, "w"),
        ("summary", "摘要/回答", 250, "w"),
        ("source", "来源", 90, "center"),
        ("link", "🔗双击打开", 120, "w"),
    ], tags_cfg={
        "zhihu": ("background", "#E1F5FE"),
    })

    # Tab 5: 🔗 全网快速搜索 (一键打开所有财经网站)
    tab_web = ttk.Frame(nb, padding=4)
    nb.add(tab_web, text="🔗 全网快速搜索")

    WEB_SITES = [
        {"eng": "eastmoney", "name": "东方财富", "icon": "🔴"},
        {"eng": "ths",       "name": "同花顺",   "icon": "🟢"},
        {"eng": "sina",      "name": "新浪财经", "icon": "🔵"},
        {"eng": "cls",       "name": "财联社",   "icon": "📰"},
        {"eng": "xueliu",    "name": "雪球",     "icon": "🏔️"},
        {"eng": "zhihu",     "name": "知乎",     "icon": "💬"},
        {"eng": "taoguba",   "name": "淘股吧",   "icon": "🍜"},
        {"eng": "jiuyan",    "name": "韭研公社", "icon": "🥬"},
        {"eng": "xuanstock", "name": "选股宝",   "icon": "📋"},
        {"eng": "baidu",     "name": "百度搜索", "icon": "🔍"},
        {"eng": "bing",      "name": "必应",     "icon": "🅱️"},
    ]

    web_hint = ttk.Label(tab_web,
                         text="💡 输入关键字后点下方按钮 → 自动在 11 个财经网站打开搜索结果页",
                         font=("Menlo", DEFAULT_SIZE), foreground="#555")
    web_hint.pack(anchor="w", pady=(0, 6))

    web_btn_row = ttk.Frame(tab_web)
    web_btn_row.pack(fill=tk.X, pady=4)

    web_kw_var = tk.StringVar()
    ttk.Label(web_btn_row, text="关键字:", font=("Menlo", DEFAULT_SIZE)).pack(side=tk.LEFT, padx=(0, 4))
    web_kw_entry = ttk.Entry(web_btn_row, textvariable=web_kw_var, width=24, font=("Menlo", DEFAULT_SIZE))
    web_kw_entry.pack(side=tk.LEFT, padx=(0, 8))

    import webbrowser as _wb2

    def _open_all_web():
        kw = (web_kw_var.get() or search_var.get()).strip()
        if not kw:
            return
        for site in WEB_SITES:
            url = _make_search_link(kw, site["eng"])
            try:
                _wb2.open(url, new=2)
            except Exception:
                pass

    def _open_single(eng, name):
        kw = (web_kw_var.get() or search_var.get()).strip()
        if not kw:
            return
        url = _make_search_link(kw, eng)
        try:
            _wb2.open(url, new=2)
        except Exception:
            pass

    ttk.Button(web_btn_row, text="🚀 一键打开全部 11 站", command=lambda: _open_all_web()).pack(side=tk.LEFT, padx=(0, 8))
    web_kw_entry.bind("<Return>", lambda e: _open_all_web())

    # 单站按钮组 (2 行 Grid)
    web_btn_grid = ttk.Frame(tab_web)
    web_btn_grid.pack(fill=tk.X, pady=6)
    col = 0
    row = 0
    for site in WEB_SITES:
        b = ttk.Button(web_btn_grid,
                       text=f"{site['icon']} {site['name']}",
                       command=lambda e=site["eng"], n=site["name"]: _open_single(e, n))
        b.grid(row=row, column=col, padx=4, pady=4, sticky="ew")
        col += 1
        if col >= 6:
            col = 0
            row += 1
    for c in range(6):
        web_btn_grid.columnconfigure(c, weight=1)

    # 当前搜索关键词的快捷跳转行
    web_dynamic = ttk.LabelFrame(tab_web, text="📌 当前搜索快捷跳转 (自动跟随顶栏关键字)")
    web_dynamic.pack(fill=tk.X, pady=4)
    web_dyn_row = ttk.Frame(web_dynamic)
    web_dyn_row.pack(fill=tk.X, padx=4, pady=4)

    def _refresh_dynamic():
        for ch in web_dyn_row.winfo_children():
            ch.destroy()
        kw = search_var.get().strip()
        if not kw:
            ttk.Label(web_dyn_row, text="(顶栏输入关键字后自动生成跳转按钮)",
                      font=("Menlo", DEFAULT_SIZE), foreground="#aaa").pack(anchor="w")
            return
        ttk.Label(web_dyn_row, text=f"keyword='{kw}':",
                  font=("Menlo", DEFAULT_SIZE, "bold")).pack(side=tk.LEFT, padx=(0, 8))
        for site in WEB_SITES:
            url = _make_search_link(kw, site["eng"])
            b = ttk.Button(web_dyn_row,
                           text=f"{site['icon']}{site['name']}",
                           command=lambda u=url: _wb2.open(u, new=2))
            b.pack(side=tk.LEFT, padx=2)

    # 把 refresh 挂到 search button
    _orig_do_search_refresh = _refresh_dynamic

    # Tab 6: 🦅 AI 综合分析
    tab_ai = ttk.Frame(nb, padding=4)
    nb.add(tab_ai, text="🦅 AI 综合分析")
    from tkinter import scrolledtext as _st
    txt_ai = _st.ScrolledText(tab_ai, font=("Menlo", DEFAULT_SIZE), wrap="word", bg="#FFF8E1")
    txt_ai.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    txt_ai.insert("end", "⏳ 点击「🔍搜索」后这里会生成 AI 综合分析 (多源情感汇总 + 板块推断 + 操作建议)...\n\n")
    txt_ai.config(state="disabled")

    # Tab 7: 📋 原始数据汇总
    tab_raw = ttk.Frame(nb, padding=4)
    nb.add(tab_raw, text="📋 原始数据汇总")
    tv_raw = _make_tree(tab_raw, [
        ("source", "数据源", 100, "center"),
        ("time", "时间", 130, "center"),
        ("title", "标题", 500, "w"),
        ("summary", "摘要", 220, "w"),
    ])

    # 存储引用
    win._tab_tvs = {"em": tv_em, "mix": tv_mix, "sector": tv_sector, "zhihu": tv_zhihu, "raw": tv_raw}
    win._txt_ai = txt_ai
    win._all_rows = {"em": [], "mix": [], "sector": [], "zhihu": [], "raw": []}
    win._fetch_status = {}  # 记录每个源是否成功
    # iid → link 映射, 用于双击打开
    win._item_links = {"em": {}, "mix": {}, "zhihu": {}}

    # ── 双击打开链接 ──
    import webbrowser as _wb
    def _bind_dbl_click(tv, key):
        def _on_dbl(event):
            sel = tv.selection()
            if not sel:
                return
            iid = sel[0]
            link_map = win._item_links.get(key, {})
            link = link_map.get(iid, "")
            if not link:
                vals = tv.item(iid, "values")
                link = vals[-1] if vals else ""
            if link and link.startswith("http"):
                try:
                    _wb.open(link)
                except Exception:
                    pass
        tv.bind("<Double-1>", _on_dbl)

    _bind_dbl_click(tv_em, "em")
    _bind_dbl_click(tv_mix, "mix")
    _bind_dbl_click(tv_zhihu, "zhihu")

    # ── 清空函数 ──
    def _clear_all():
        for tv in win._tab_tvs.values():
            for iid in tv.get_children():
                tv.delete(iid)
        txt_ai.config(state="normal")
        txt_ai.delete("1.0", "end")
        txt_ai.config(state="disabled")
        win._all_rows = {k: [] for k in win._all_rows}
        win._fetch_status = {}

    # ── 字体更新 (Treeview 走 Style, 其他递归 configure) ──
    def _update_font(sz):
        sz = int(sz)
        font_size_holder[0] = sz
        font_lbl.configure(text=f"{sz}pt")
        # 1. 更新 Style (Treeview 必走这条路)
        if style is not None:
            try:
                style.configure("InfoHub.Treeview", font=("Menlo", sz), rowheight=sz * 2 + 8)
                style.configure("InfoHub.Treeview.Heading", font=("Menlo", sz, "bold"))
            except Exception:
                try:
                    style.configure("InfoHub.Treeview", font=("Menlo", sz))
                    style.configure("InfoHub.Treeview.Heading", font=("Menlo", sz, "bold"))
                except Exception:
                    pass
        # 2. 递归更新其他控件 (Listbox/Entry/Label/ScrolledText)
        _walk_font(win, sz)

    def _walk_font(w, sz):
        try:
            cur = w.cget("font")
            if cur and ("Menlo" in str(cur) or isinstance(w, (tk.Listbox, tk.Entry, tk.Label))):
                w.configure(font=("Menlo", sz))
        except Exception:
            pass
        for ch in w.winfo_children():
            _walk_font(ch, sz)

    def _status(msg):
        win.after(0, lambda: status_var.set(msg))

    # ── 并发采集 ──
    def _do_search():
        kw = search_var.get().strip()
        if kw:
            _push_history(kw)
            _refresh_hist_list()
        # 刷新全网搜索 Tab 的动态跳转按钮
        try:
            _refresh_dynamic()
        except Exception:
            pass
        _clear_all()
        _status(f"⏳ 正在采集数据源 keyword='{kw or '(无,展示全部)'}' ...")
        # 预塞状态到 AI Tab
        txt_ai.config(state="normal")
        txt_ai.delete("1.0", "end")
        txt_ai.insert("end", f"⏳ 正在采集 keyword='{kw or '(无)'}' ...\n\n将在全部源返回后生成分析报告。\n")
        txt_ai.config(state="disabled")

        # 采集结果容器
        result = {"em": None, "mix": None, "sector": None, "zhihu": None}

        def worker_em():
            rows, failed = _fetch_em_global_news()
            win._fetch_status["em"] = not failed
            result["em"] = rows

        def worker_mix():
            baidu_rows, fb = _fetch_baidu_news()
            sina_rows, fs = _fetch_sina_news()
            cctv_rows, fc = _fetch_cctv_news()
            win._fetch_status["mix"] = not (fb and fs and fc)  # 至少一个成功就算ok
            combined = []
            for r in baidu_rows:
                r["_tag"] = "baidu"
                combined.append(r)
            for r in sina_rows:
                r["_tag"] = "sina"
                combined.append(r)
            for r in cctv_rows:
                r["_tag"] = "cctv"
                combined.append(r)
            result["mix"] = combined

        def worker_sector():
            rows, failed = _fetch_hot_sectors()
            win._fetch_status["sector"] = not failed
            result["sector"] = rows

        def worker_zhihu():
            """知乎搜索 — 真实接口返回 data['Items'] (大写I)"""
            if hasattr(self, "_zhihu_search_zhihu") and kw:
                try:
                    r = self._zhihu_search_zhihu(kw, count=8)
                    zh = []
                    if isinstance(r, dict) and r.get("ok"):
                        data = r.get("data", {})
                        # 兼容 data["Items"] (大写) 和 data["items"] (小写)
                        items = data.get("Items") or data.get("items") or []
                        for it in items:
                            zh.append({
                                "title": str(it.get("Title", it.get("title", "")))[:200],
                                "summary": str(it.get("ContentText", it.get("answer", "")))[:300],
                                "link": str(it.get("Url", it.get("url", ""))),
                                "source": "知乎",
                                "_tag": "zhihu",
                            })
                    if zh:
                        win._fetch_status["zhihu"] = True
                        result["zhihu"] = zh
                    else:
                        # 再试 search_global 作为兜底
                        try:
                            r2 = self._zhihu_search_global(kw, count=8)
                            items2 = []
                            if isinstance(r2, dict) and r2.get("ok"):
                                data2 = r2.get("data", {})
                                items2 = data2.get("Items") or data2.get("items") or []
                            zh2 = []
                            for it in items2:
                                zh2.append({
                                    "title": str(it.get("Title", it.get("title", "")))[:200],
                                    "summary": str(it.get("ContentText", ""))[:300],
                                    "link": str(it.get("Url", "")),
                                    "source": "知乎(全站)",
                                    "_tag": "zhihu",
                                })
                            win._fetch_status["zhihu"] = True
                            result["zhihu"] = zh2 or [{"title": f"知乎未找到'{kw}'相关结果, 请尝试其他关键字", "summary": "", "link": _make_search_link(kw, engine="baidu"), "source": "知乎", "_tag": "zhihu"}]
                        except Exception:
                            win._fetch_status["zhihu"] = True
                            result["zhihu"] = [{"title": f"知乎'{kw}'无结果", "summary": "", "link": _make_search_link(kw, engine="baidu"), "source": "知乎", "_tag": "zhihu"}]
                except Exception as e:
                    win._fetch_status["zhihu"] = False
                    result["zhihu"] = [{"title": f"知乎接口异常: {e}", "summary": "", "link": _make_search_link(kw, engine="baidu"), "source": "知乎", "_tag": "zhihu"}]
            else:
                # 无关键字时自动拉知乎热榜
                try:
                    if hasattr(self, "_zhihu_hot"):
                        r = self._zhihu_hot(limit=10)
                        zh = []
                        if isinstance(r, dict) and r.get("ok"):
                            data = r.get("data", {})
                            items = data.get("Items") or data.get("items") or []
                            for it in items:
                                zh.append({
                                    "title": str(it.get("Title", it.get("title", "")))[:200],
                                    "summary": str(it.get("ContentText", ""))[:300],
                                    "link": str(it.get("Url", "")),
                                    "source": "知乎热榜",
                                    "_tag": "zhihu",
                                })
                        win._fetch_status["zhihu"] = True
                        result["zhihu"] = zh or []
                    else:
                        win._fetch_status["zhihu"] = True
                        result["zhihu"] = []
                except Exception:
                    win._fetch_status["zhihu"] = True
                    result["zhihu"] = []

        threads = []
        for fn in [worker_em, worker_mix, worker_sector, worker_zhihu]:
            t = _thr.Thread(target=fn, daemon=True)
            threads.append(t)
            t.start()

        def wait_and_render():
            for t in threads:
                t.join(timeout=60)
            _render_all(result, kw)

        _thr.Thread(target=wait_and_render, daemon=True).start()

    def _render_all(result, kw):
        """把各源结果应用 keyword 过滤 + 渲染到 Treeview"""
        win._all_rows = {"em": [], "mix": [], "sector": [], "zhihu": [], "raw": []}
        win._item_links = {"em": {}, "mix": {}, "zhihu": {}}

        # 各 Tab 对应的搜索引擎降级列表
        ENGINES_GLOBAL = ["baidu", "bing", "eastmoney", "ths", "sina", "cls", "xueliu", "zhihu", "taoguba", "jiuyan", "xuanstock"]
        ENGINES_NEWS = ["baidu", "eastmoney", "sina", "cls", "ths"]
        ENGINES_ZH = ["zhihu", "baidu", "bing"]

        # EM 全球要闻
        em_rows = result.get("em") or []
        em_filtered, em_note = _apply_keyword_filter(em_rows, kw, ENGINES_GLOBAL)
        win._all_rows["em"] = em_filtered
        for r in em_filtered:
            imp, hits = _classify_impact(r.get("title", "") + " " + r.get("summary", ""))
            tag = {"🦅强利好": "miracle", "📈利好": "bull", "📉利空": "bear"}.get(imp, "neutral")
            if r.get("_is_fallback"):
                tag = "link"  # 蓝色提示行
            iid = tv_em.insert("", tk.END, values=(
                r.get("time", ""),
                r.get("title", ""),
                imp if not r.get("_is_fallback") else "🔗跳转",
                ",".join(list(hits))[:30] if hits else "",
                r.get("source", ""),
                "🔗打开" if r.get("link") else "",
            ), tags=(tag,))
            link = r.get("link", "")
            if link:
                win._item_links["em"][iid] = link

        # Mix 百度+新浪+央视
        mix_rows = result.get("mix") or []
        mix_filtered, mix_note = _apply_keyword_filter(mix_rows, kw, ENGINES_NEWS)
        win._all_rows["mix"] = mix_filtered
        for r in mix_filtered:
            tag = r.get("_tag", "")
            if r.get("_is_fallback"):
                tag = "link"
            link = r.get("link", "")
            vals = (r.get("time", ""), r.get("title", ""), r.get("summary", "")[:120],
                    r.get("source", ""), "🔗打开" if link else "")
            if tag:
                iid = tv_mix.insert("", tk.END, values=vals, tags=(tag,))
            else:
                iid = tv_mix.insert("", tk.END, values=vals)
            if link:
                win._item_links["mix"][iid] = link

        # 板块
        sec_rows = result.get("sector") or []
        win._all_rows["sector"] = sec_rows
        for r in sec_rows:
            pct = r.get("pct", 0)
            tag = "bull" if isinstance(pct, (int, float)) and pct > 0 else ("bear" if isinstance(pct, (int, float)) and pct < 0 else "")
            vals = (r.get("rank", ""), r.get("name", ""),
                    f"{pct:+.2f}%" if isinstance(pct, (int, float)) else str(pct),
                    r.get("leader", ""), r.get("leader_pct", ""), r.get("turnover", ""))
            if tag:
                tv_sector.insert("", tk.END, values=vals, tags=(tag,))
            else:
                tv_sector.insert("", tk.END, values=vals)

        # 知乎
        zh_rows = result.get("zhihu") or []
        zh_filtered, zh_note = _apply_keyword_filter(zh_rows, kw, ENGINES_ZH)
        win._all_rows["zhihu"] = zh_filtered
        for r in zh_filtered:
            tag = r.get("_tag", "") or "zhihu"
            if r.get("_is_fallback"):
                tag = "link"
            link = r.get("link", "")
            vals = (r.get("title", ""), r.get("summary", "")[:200],
                    r.get("source", ""), "🔗打开" if link else "")
            iid = tv_zhihu.insert("", tk.END, values=vals, tags=(tag,))
            if link:
                win._item_links["zhihu"][iid] = link

        # 汇总 Tab (排除板块)
        for tab_key in ["em", "mix", "zhihu"]:
            for r in win._all_rows.get(tab_key, []):
                win._all_rows["raw"].append(r)
        for r in win._all_rows["raw"]:
            tv_raw.insert("", tk.END, values=(
                r.get("source", ""), r.get("time", ""),
                r.get("title", ""), r.get("summary", "")[:120]
            ))

        # 状态
        parts = []
        if em_note: parts.append(f"🌐{len(em_filtered)}条")
        else: parts.append(f"🌐{len(em_filtered)}")
        if mix_note: parts.append(f"📰{len(mix_filtered)}条")
        else: parts.append(f"📰{len(mix_filtered)}")
        parts.append(f"🔥{len(sec_rows)}")
        parts.append(f"💬{len(zh_filtered)}")
        _status(f"✅ 采集完成: {' '.join(parts)} · {'全部' if not kw else f'kw={kw}'}")

        # AI 分析
        _generate_ai_summary(kw, result, [em_note, mix_note, zh_note])

    def _generate_ai_summary(keyword, result, filter_notes):
        """多源情感汇总 + 板块推断 + 接口状态 + 操作建议"""
        all_news = []
        for k in ["em", "mix", "zhihu"]:
            all_news.extend(win._all_rows.get(k, []))
        sectors = win._all_rows.get("sector", [])

        # 接口状态
        status_lines = []
        fetch = win._fetch_status
        source_map = {"em": "🌐东方财富全球要闻", "mix": "📰百度/新浪/央视",
                      "sector": "🔥热门板块", "zhihu": "💬知乎"}
        for key, label in source_map.items():
            if fetch.get(key) is True:
                status_lines.append(f"  ✅ {label}: OK")
            elif fetch.get(key) is False:
                status_lines.append(f"  ⚠️  {label}: 接口限流/异常 (已降级使用本地缓存或跳过)")

        # 情感统计
        bull_count = bear_count = miracle_count = neutral_count = 0
        all_hits = set()
        for r in all_news:
            impact, hits = _classify_impact(r.get("title", "") + " " + r.get("summary", ""))
            all_hits.update(hits)
            if "强利好" in impact:
                miracle_count += 1
            elif "利好" in impact:
                bull_count += 1
            elif "利空" in impact:
                bear_count += 1
            else:
                neutral_count += 1

        # Top5 板块
        top_sectors = []
        if sectors:
            sorted_sec = sorted([s for s in sectors if isinstance(s.get("pct"), (int, float))],
                                key=lambda x: x["pct"], reverse=True)
            top_sectors = sorted_sec[:5]

        lines = []
        lines.append("=" * 60)
        lines.append(f"🦅 AI 综合分析  keyword='{keyword or '无(展示全部)'}'")
        lines.append(f"⏰ 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("=" * 60)
        lines.append("")

        # 接口状态区
        lines.append("📡 数据源状态:")
        for s in status_lines:
            lines.append(s)
        total_rows = sum(len(win._all_rows.get(k, [])) for k in ["em", "mix", "zhihu", "sector"])
        lines.append(f"  📊 合计: {total_rows} 条数据")
        lines.append("")

        # keyword 降级提示
        filter_hints = [n for n in filter_notes if n]
        if filter_hints:
            lines.append("🔍 搜索提示:")
            for n in filter_hints:
                lines.append(f"  • {n}")
            lines.append("")

        # 情感分布
        lines.append(f"📊 情感分布 (新闻 {len(all_news)} 条, 板块 {len(sectors)} 个):")
        lines.append(f"  🦅 强利好: {miracle_count} 条")
        lines.append(f"  📈 利好  : {bull_count} 条")
        lines.append(f"  📉 利空  : {bear_count} 条")
        lines.append(f"  ⚪ 中性  : {neutral_count} 条")
        lines.append("")

        total_sent = bull_count + bear_count + miracle_count
        if total_sent > 0:
            bull_ratio = (bull_count + miracle_count) / total_sent * 100
            bear_ratio = bear_count / total_sent * 100
            lines.append(f"💡 多空比: 多头 {bull_ratio:.0f}% vs 空头 {bear_ratio:.0f}%")
            if bull_ratio >= 70:
                lines.append("  → 市场情绪偏强, 利好面占优")
            elif bear_ratio >= 60:
                lines.append("  → 市场情绪偏弱, 注意风险控制")
            else:
                lines.append("  → 多空交织, 等待方向明朗")
        lines.append("")

        if all_hits:
            lines.append(f"🔑 高频关键词: {', '.join(sorted(list(all_hits))[:15])}")
            lines.append("")

        if top_sectors:
            lines.append("🔥 热门板块 Top5:")
            for s in top_sectors:
                pct_str = f"{s.get('pct', 0):+.2f}%" if isinstance(s.get("pct"), (int, float)) else str(s.get("pct", ""))
                lines.append(f"  #{s.get('rank','')} {s.get('name','')} {pct_str}  领涨:{s.get('leader','')}")
            lines.append("")

        # 操作建议
        lines.append("📋 操作建议:")
        if miracle_count >= 2:
            lines.append("  🦅🦅🦅 市场出现多条强利好信号, 关注领涨板块龙头, 注意奇迹日确认条件")
        elif bull_count > bear_count * 2:
            lines.append("  📈 利好主导, 可考虑顺势布局强势板块, 但需警惕追高风险")
        elif bear_count > bull_count * 2:
            lines.append("  📉 利空集中, 建议控制仓位, 关注防御性板块")
        else:
            lines.append("  ⚖️ 多空平衡, 建议观望为主, 等待明确方向信号")
        lines.append("")
        lines.append("⚠️ 本分析仅为辅助参考, 不构成投资建议")

        text = "\n".join(lines)

        def _ui():
            txt_ai.config(state="normal")
            txt_ai.delete("1.0", "end")
            txt_ai.insert("end", text)
            txt_ai.config(state="disabled")

        win.after(0, _ui)


# ═══════════════════════════════════════════════════════════════
# 辅助: 创建 Treeview
# ═══════════════════════════════════════════════════════════════
def _make_tree(parent, cols_def, tags_cfg=None):
    cols = tuple(c[0] for c in cols_def)
    tv = ttk.Treeview(parent, columns=cols, show="headings", height=16,
                      style="InfoHub.Treeview")
    for col_name, heading, width, anchor in cols_def:
        tv.heading(col_name, text=heading)
        tv.column(col_name, width=width, anchor=anchor)
    sb = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    if tags_cfg:
        for tname, (attr, val) in tags_cfg.items():
            try:
                tv.tag_configure(tname, **{attr: val})
            except Exception:
                pass
    return tv


# ═══════════════════════════════════════════════════════════════════
# 第二部分: 深度分析 (爬取 + 存库 + 多维度分析 + 弹窗)
# ═══════════════════════════════════════════════════════════════════

import hashlib
import re as _re
from collections import Counter, defaultdict
from datetime import datetime, timedelta


# ── 1. 数据库扩展 ──
def _ensure_news_info_schema():
    """确保 news_info 表有足够的列用于深度分析"""
    try:
        import sqlite3
        from utils.config import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(news_info)")
        existing = {r[1] for r in cur.fetchall()}
        new_cols = {
            "url": "TEXT",
            "source_site": "TEXT",
            "title": "TEXT",
            "full_text": "TEXT",
            "sentiment_score": "REAL",
            "sentiment_label": "TEXT",
            "keywords": "TEXT",  # JSON list
            "bull_tags": "TEXT",
            "bear_tags": "TEXT",
            "themes": "TEXT",
            "hot_level": "INTEGER",
            "crawl_status": "TEXT",
        }
        for col, typ in new_cols.items():
            if col not in existing:
                cur.execute(f"ALTER TABLE news_info ADD COLUMN {col} {typ}")
        # 建索引
        for idx_sql in [
            "CREATE INDEX IF NOT EXISTS idx_news_info_source ON news_info(source_site)",
            "CREATE INDEX IF NOT EXISTS idx_news_info_created ON news_info(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_news_info_sentiment ON news_info(sentiment_score)",
        ]:
            try:
                cur.execute(idx_sql)
            except Exception:
                pass
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[_ensure_news_info_schema] {e}")


# ── 2. 爬取文章正文 ──
def _crawl_article_content(url, timeout=8):
    """从新闻 URL 抓取正文内容 (requests+BS4)"""
    if not url or not url.startswith("http"):
        return "", ""
    try:
        import requests
        from bs4 import BeautifulSoup
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        resp.encoding = resp.apparent_encoding or "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")

        # 移除 script/style
        for tag in soup(["script", "style", "noscript", "iframe"]):
            tag.decompose()

        title = ""
        title_tag = soup.find("title")
        if title_tag:
            title = title_tag.get_text(strip=True)[:200]

        # 多策略抓正文
        candidates = []
        # 东方财富
        for sel in [
            "div.ContentBody", "div.NewsContent", "div.content",
            "article", "div.post-content", "div.article-content",
            "div#art_content", "div.rich_media_content",
            "div.panel-body", "div#main_content",
        ]:
            el = soup.select_one(sel)
            if el and len(el.get_text(strip=True)) > 200:
                candidates.append(el.get_text("\n", strip=True))
        if not candidates:
            # fallback: 直接 body
            body = soup.find("body")
            if body:
                candidates.append(body.get_text("\n", strip=True))

        text = max(candidates, key=len) if candidates else ""
        # 清洗: 合并空行
        text = _re.sub(r"\n{3,}", "\n\n", text).strip()
        return title, text[:10000]
    except Exception as e:
        return "", f"[crawl_failed: {str(e)[:60]}]"


def _detect_source(url):
    """从 URL 判断来源"""
    if not url:
        return "unknown"
    url_l = url.lower()
    if "eastmoney" in url_l: return "东方财富"
    if "zhihu.com" in url_l: return "知乎"
    if "cls.cn" in url_l: return "财联社"
    if "xueqiu.com" in url_l: return "雪球"
    if "taoguba" in url_l: return "淘股吧"
    if "jiuyangongshe" in url_l: return "韭研"
    if "sina.com" in url_l: return "新浪"
    if "10jqka" in url_l or "ths" in url_l: return "同花顺"
    if "baidu.com" in url_l: return "百度"
    if "cctv.com" in url_l: return "央视"
    if "bing.com" in url_l or "google.com" in url_l: return "搜索引擎"
    return "其他"


# ── 3. 存库 ──
def _save_news_to_db(title, content, url="", source_site="",
                     sentiment_score=None, sentiment_label=None,
                     keywords=None, bull_tags=None, bear_tags=None,
                     themes=None, hot_level=0, full_text=""):
    """存一条资讯到 news_info 表, 带扩展字段"""
    try:
        import sqlite3
        from utils.config import DB_PATH
        _ensure_news_info_schema()
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO news_info
            (tab_name, content, url, source_site, title, full_text,
             sentiment_score, sentiment_label, keywords, bull_tags, bear_tags,
             themes, hot_level, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            source_site or "info_hub",
            content[:500],
            url[:500] if url else None,
            source_site,
            title[:200] if title else None,
            full_text[:10000] if full_text else None,
            sentiment_score, sentiment_label,
            json.dumps(keywords or [], ensure_ascii=False),
            json.dumps(bull_tags or [], ensure_ascii=False),
            json.dumps(bear_tags or [], ensure_ascii=False),
            json.dumps(themes or [], ensure_ascii=False),
            hot_level,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ))
        conn.commit()
        nid = cur.lastrowid
        conn.close()
        return nid
    except Exception as e:
        print(f"[_save_news_to_db] {e}")
        return None


# ── 4. 深度分析核心 ──
# 扩展情感词典 (从项目已有 wordcloud.py 复制+扩展)
_SENTI_POS = [
    "上涨", "涨停", "突破", "利好", "买入", "推荐", "看好", "机会", "强势",
    "拉升", "反弹", "增长", "盈利", "收益", "成功", "新高", "放量", "赚钱",
    "牛", "大奇迹日", "共振", "起爆", "主升", "领涨", "加仓", "看多",
    "政策底", "市场底", "估值低", "资金流入", "国家队", "平准基金",
]
_SENTI_NEG = [
    "下跌", "跌停", "回调", "利空", "卖出", "看空", "风险", "亏损", "弱势",
    "打压", "洗盘", "出货", "下降", "失败", "新低", "缩量", "亏钱",
    "熊", "暴雷", "退市", "ST", "减持", "解禁", "停牌", "熔断",
    "恐慌", "暴跌", "崩盘", "清仓", "割肉", "逃顶", "估值高", "泡沫",
]

_THEMES = {
    "AI算力/芯片": ["AI", "算力", "芯片", "半导体", "人工智能", "光刻机", "存储", "英伟达", "昇腾"],
    "新能源": ["新能源", "光伏", "风电", "储能", "锂电池", "宁德", "比亚迪", "特斯拉"],
    "医药": ["医药", "医疗", "生物", "创新药", "CXO", "药明"],
    "消费": ["消费", "白酒", "食品", "茅台", "饮料", "零售"],
    "军工": ["军工", "航天", "航空", "导弹", "国防"],
    "金融": ["银行", "券商", "保险", "基金", "证券", "信托"],
    "地产": ["地产", "房地产", "万科", "保利", "楼市"],
    "机器人": ["机器人", "自动化", "减速器", "伺服"],
    "量化/对冲": ["量化", "对冲", "CTA", "私募"],
    "宏观/政策": ["央行", "美联储", "降息", "加息", "GDP", "CPI", "国常会"],
}


def _compute_sentiment(text):
    """情感打分 -1.0 ~ +1.0"""
    if not text:
        return 0.0, "中性", {}, {}
    low = text.lower()
    pos = sum(1 for w in _SENTI_POS if w in low)
    neg = sum(1 for w in _SENTI_NEG if w in low)
    total = pos + neg
    score = (pos - neg) / max(total, 1)
    if total < 2:
        if score > 0.5:
            label = "偏多"
        elif score < -0.5:
            label = "偏空"
        else:
            label = "中性"
    elif score > 0.3:
        label = "🦅强利好"
    elif score > 0.1:
        label = "📈利好"
    elif score < -0.3:
        label = "💣强利空"
    elif score < -0.1:
        label = "📉利空"
    else:
        label = "中性"
    return round(score, 3), label, {w: low.count(w) for w in _SENTI_POS if w in low}, {w: low.count(w) for w in _SENTI_NEG if w in low}


def _extract_keywords(text, top_n=30):
    """本地分词取 top N 关键词 (不用 jieba 就用 2-4gram 高频)"""
    if not text:
        return []
    # 尝试 jieba
    try:
        import jieba
        jieba.setLogLevel(50)
        words = [w.strip() for w in jieba.cut(text) if w.strip() and len(w.strip()) >= 2]
        stopwords = set("的了是和在有我就不人都一上也很到说要去你会着没有看好自己这那里他她它".split())
        words = [w for w in words if w not in stopwords and len(w) >= 2]
    except Exception:
        # fallback: 2-4gram
        words = []
        for n in [2, 3, 4]:
            for i in range(len(text) - n + 1):
                w = text[i:i+n]
                if w.strip() and all('\u4e00' <= c <= '\u9fff' for c in w):
                    words.append(w)
    cnt = Counter(words)
    return cnt.most_common(top_n)


def _detect_themes(text):
    """识别所属主题板块"""
    if not text:
        return []
    low = text.lower()
    hits = []
    for theme, kws in _THEMES.items():
        score = sum(1 for k in kws if k.lower() in low)
        if score > 0:
            hits.append((theme, score))
    hits.sort(key=lambda x: -x[1])
    return hits[:5]


def _analyze_all_news(rows):
    """对一批 news_info 行做完整分析, 返回多维 dict"""
    results = {
        "total": len(rows),
        "sentiment_dist": Counter(),
        "sentiment_scores": [],
        "top_themes": Counter(),
        "top_keywords": Counter(),
        "bull_signals": [],
        "bear_signals": [],
        "source_dist": Counter(),
        "time_dist": Counter(),
        "hot_list": [],
    }
    for r in rows:
        content = (r.get("content", "") or "") + "\n" + (r.get("full_text", "") or "")
        title = r.get("title") or r.get("content", "")[:60]
        url = r.get("url", "")
        src = r.get("source_site", "") or r.get("tab_name", "")
        created = r.get("created_at", "")

        score, label, bull_hits, bear_hits = _compute_sentiment(content)
        results["sentiment_dist"][label] += 1
        results["sentiment_scores"].append(score)

        themes = _detect_themes(content)
        for t, s in themes:
            results["top_themes"][t] += s

        kws = _extract_keywords(content, top_n=10)
        for w, c in kws:
            results["top_keywords"][w] += c

        results["source_dist"][src] += 1
        if created:
            t = created.split(" ")[1] if " " in created else created
            hour = t[:2] if len(t) >= 2 else "??"
            results["time_dist"][hour] += 1

        hot_level = len(bull_hits) + len(bear_hits) + len(themes)
        results["hot_list"].append({
            "title": title[:80], "url": url, "source": src,
            "score": score, "label": label, "themes": [t for t, _ in themes[:3]],
            "hot": hot_level, "created": created,
        })

        if bull_hits:
            results["bull_signals"].append({
                "title": title[:80], "url": url, "source": src,
                "score": score, "keywords": dict(list(bull_hits.items())[:5]),
            })
        if bear_hits:
            results["bear_signals"].append({
                "title": title[:80], "url": url, "source": src,
                "score": score, "keywords": dict(list(bear_hits.items())[:5]),
            })

    # 汇总
    results["avg_sentiment"] = round(sum(results["sentiment_scores"]) / max(len(results["sentiment_scores"]), 1), 3)
    bull_cnt = results["sentiment_dist"].get("🦅强利好", 0) + results["sentiment_dist"].get("📈利好", 0)
    bear_cnt = results["sentiment_dist"].get("💣强利空", 0) + results["sentiment_dist"].get("📉利空", 0)
    results["bull_ratio"] = round(bull_cnt / max(len(rows), 1), 2)
    results["bear_ratio"] = round(bear_cnt / max(len(rows), 1), 2)
    results["top_themes"] = results["top_themes"].most_common(10)
    results["top_keywords"] = results["top_keywords"].most_common(40)
    results["hot_list"].sort(key=lambda x: -x["hot"])
    results["hot_list"] = results["hot_list"][:20]
    return results


def _load_recent_news_from_db(hours=24, source_filter=None):
    """从 news_info 表加载近期数据"""
    try:
        import sqlite3
        from utils.config import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        if source_filter:
            cur.execute("SELECT * FROM news_info WHERE created_at >= ? AND source_site LIKE ? ORDER BY created_at DESC",
                        (since, f"%{source_filter}%"))
        else:
            cur.execute("SELECT * FROM news_info WHERE created_at >= ? ORDER BY created_at DESC", (since,))
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        print(f"[_load_recent_news_from_db] {e}")
        return []


# ── 5. 跨模块联动数据拉取 ──
def _fetch_cross_module_hints(self):
    """尝试从其他模块拉数据 (游资/Martin/国家队/大盘气候)"""
    hints = {}
    # 5a. 游资看盘
    try:
        if hasattr(self, "_get_speculator_data"):
            sd = self._get_speculator_data()
            if sd:
                hints["speculator"] = sd
        snap_table = None
        try:
            import sqlite3
            from utils.config import DB_PATH
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [r[0] for r in cur.fetchall()]
            if "speculator_watch_snapshots" in tables:
                cur.execute("SELECT * FROM speculator_watch_snapshots ORDER BY created_at DESC LIMIT 5")
                cols = [d[0] for d in cur.description]
                snaps = [dict(zip(cols, r)) for r in cur.fetchall()]
                if snaps:
                    hints["游资快照"] = snaps
            if "lhb_records" in tables:
                cur.execute("SELECT * FROM lhb_records ORDER BY trade_date DESC LIMIT 10")
                cols = [d[0] for d in cur.description]
                lhb = [dict(zip(cols, r)) for r in cur.fetchall()]
                if lhb:
                    hints["龙虎榜"] = lhb
            if "sentiment_history" in tables:
                cur.execute("SELECT * FROM sentiment_history ORDER BY created_at DESC LIMIT 20")
                cols = [d[0] for d in cur.description]
                sent = [dict(zip(cols, r)) for r in cur.fetchall()]
                if sent:
                    hints["情绪历史"] = sent
            conn.close()
        except Exception:
            pass
    except Exception:
        pass
    # 5b. Martin 标的
    try:
        if hasattr(self, "_martin_snapshot"):
            ms = self._martin_snapshot()
            if ms:
                hints["Martin标的"] = ms
    except Exception:
        pass
    # 5c. Bruce 广度 (尝试从指数形态)
    try:
        if hasattr(self, "_index_breadth_status"):
            bs = self._index_breadth_status()
            if bs:
                hints["Bruce广度"] = bs
    except Exception:
        pass
    return hints


# ── 6. 分析弹窗 ──
def show_deep_analysis_dialog(self, news_rows=None, keyword=""):
    """主力视角深度分析 — 7 步决策流程"""
    _ensure_news_info_schema()
    if news_rows is None or len(news_rows) == 0:
        news_rows = _load_recent_news_from_db(hours=48)[:40]

    # 先算一次
    analysis = _analyze_all_news(news_rows)
    cross_hints = _fetch_cross_module_hints(self)
    avg_s = analysis["avg_sentiment"]
    avg_label = "💣偏空" if avg_s < -0.2 else "🦅偏多" if avg_s > 0.2 else "⚖️中性"

    # 弹窗
    win = tk.Toplevel(getattr(self, "root", tk.Tk()))
    win.title(f"🔬 主力视角分析{' | ' + keyword if keyword else ''} | 本次 {analysis['total']} 条新闻")
    win.geometry("1440x860")
    DEFAULT_SIZE = 16  # +3 号, 电视机显示
    try:
        style = ttk.Style()
        style.configure("InfoHub.Treeview", font=("Menlo", DEFAULT_SIZE), rowheight=DEFAULT_SIZE * 2 + 6)
        style.configure("InfoHub.Treeview.Heading", font=("Menlo", DEFAULT_SIZE, "bold"))
    except Exception:
        pass

    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # ══════════════════════════════════════════════════════════════════
    # Tab 1: 📯 Step 1 — 一眼扫描 (仪表盘 + 一句话决策结论)
    # ══════════════════════════════════════════════════════════════════
    tab1 = ttk.Frame(nb, padding=8)
    nb.add(tab1, text="📯 S1·一眼扫描")

    # 仪表盘
    grid = ttk.Frame(tab1); grid.pack(fill=tk.X, pady=4)
    # Big number card
    big_color = "#C62828" if avg_s < -0.2 else "#2E7D32" if avg_s > 0.2 else "#1565C0"
    ttk.Label(grid, text=f"📊 整体情感: {avg_s:+.3f}",
              font=("Menlo", 32, "bold"), foreground=big_color).grid(row=0, column=0, sticky="w", padx=(0, 30))
    ttk.Label(grid, text=f"  {avg_label}  |  总 {analysis['total']} 条",
              font=("Menlo", 18)).grid(row=0, column=1, sticky="w", padx=10)

    # 情绪分布条 (每行一种)
    dist = ttk.LabelFrame(tab1, text="📊 情绪分布 (一眼看多空比)")
    dist.pack(fill=tk.X, pady=6)
    for i, (k, color) in enumerate([("🦅强利好", "#2E7D32"), ("📈利好", "#66BB6A"),
                                    ("⚖️中性", "#90A4AE"),
                                    ("📉利空", "#EF9A9A"), ("💣强利空", "#C62828")]):
        cnt = analysis["sentiment_dist"].get(k, 0)
        pct = cnt / max(analysis["total"], 1) * 100
        bar = "█" * max(int(pct / 2), 1)
        ttk.Label(dist, text=f"{k}:", font=("Menlo", DEFAULT_SIZE + 1), width=12).grid(row=i, column=0, sticky="w", padx=4, pady=1)
        ttk.Label(dist, text=bar, foreground=color, font=("Menlo", DEFAULT_SIZE + 1)).grid(row=i, column=1, sticky="w")
        ttk.Label(dist, text=f"{cnt}条 ({pct:.0f}%)", font=("Menlo", DEFAULT_SIZE)).grid(row=i, column=2, sticky="w", padx=6)

    # 主力一句话结论
    concl = ttk.LabelFrame(tab1, text="🧠 主力决策结论 (自动生成)")
    concl.pack(fill=tk.BOTH, expand=True, pady=6)
    from tkinter import scrolledtext as _st
    txt_concl = _st.ScrolledText(concl, font=("Menlo", DEFAULT_SIZE + 1), wrap="word", bg="#FFF9C4")
    txt_concl.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    top_themes_str = ", ".join(t for t, _ in analysis["top_themes"][:3]) or "无明显主题"
    bull_th = sum(c for t, c in analysis["top_themes"][:3])
    bear_th = 0  # 简化

    if avg_s > 0.3 and analysis["bull_ratio"] > 0.5:
        conclusion = f"""## 🦅 判断: 偏多进攻 ({avg_s:+.3f}, 利好占比 {analysis['bull_ratio']:.0%})

### 这批新闻告诉我:
- 主流资金在讲 **{top_themes_str}** 的故事
- 情绪升温, 利好信号集中, 无明显利空地雷

### 主力可操作方向:
1. 主升浪 — 集中攻最强主题的龙头
2. 回踩加仓 — 等板块内强势股回踩 5 日线
3. **必须结合 Bruce 广度** → 若广度也在扩张 → 确认主升

### 风险控制:
- 止损: 板块龙头破 10 日线减半仓
- 警惕: 如果资讯有国家队/平准基金信号 → 注意政策底≠市场底"""

    elif avg_s < -0.2 and analysis["bear_ratio"] > 0.4:
        conclusion = f"""## 💣 判断: 偏空防守 ({avg_s:+.3f}, 利空占比 {analysis['bear_ratio']:.0%})

### 这批新闻告诉我:
- 主流资金在撤, 热点不明朗, 利空信号集中
- **{top_themes_str}** 可能是最后残留, 不宜追高

### 主力应对:
1. 缩仓 30%-50%
2. 只做 Martin 动量最强标的 (破 5 日线必走)
3. 等国家队信号: 如果资讯里有平准基金/国家队进场关键词 → 关注救仓板块

### 回避:
- 所有连板高位股
- 涨幅过大的主题补涨"""

    else:
        conclusion = f"""## ⚖️ 判断: 震荡结构性 ({avg_s:+.3f}, 利好 {analysis['bull_ratio']:.0%} / 利空 {analysis['bear_ratio']:.0%})

### 这批新闻告诉我:
- 多空博弈, 无明显主线
- **{top_themes_str}** 里可能藏着局部机会

### 主力操作:
1. 轻仓快进快出, 不恋战
2. Martin 动量标的如果刚突破 → 可以小仓位试错
3. **Bruce 广度是关键** → 广度在收窄 → 小心一天游

### 观察:
- 资讯里是否出现新的强主题 (比如国家队/政策底信号)
- 游资看盘里热股是否和资讯热点一致"""

    txt_concl.insert("end", conclusion)
    txt_concl.config(state="disabled")

    # ══════════════════════════════════════════════════════════════════
    # Tab 2: 📚 S2·叙事理解 (关键词 + 主题)
    # ══════════════════════════════════════════════════════════════════
    tab2 = ttk.Frame(nb, padding=6)
    nb.add(tab2, text="📚 S2·叙事理解")

    hint2 = ttk.Label(tab2, text="💡 这批新闻在讲什么故事? 主力必须理解市场叙事才能选对方向",
                      font=("Menlo", DEFAULT_SIZE), foreground="#555")
    hint2.pack(anchor="w")

    cols = ttk.Frame(tab2); cols.pack(fill=tk.BOTH, expand=True, pady=4)
    # 左: Top40 关键词
    left = ttk.LabelFrame(cols, text="🏷️ 高频关键词 (越大=越热)")
    left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
    tv_kw = ttk.Treeview(left, columns=("rank", "word", "cnt", "bar"), show="headings", height=18)
    for col, w in [("rank", 40), ("word", 140), ("cnt", 55), ("bar", 280)]:
        tv_kw.heading(col, text=col); tv_kw.column(col, width=w)
    tv_kw.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    if analysis["top_keywords"]:
        max_c = analysis["top_keywords"][0][1]
        for i, (w, c) in enumerate(analysis["top_keywords"]):
            bar = "█" * int(c / max(max_c, 1) * 35)
            tv_kw.insert("", tk.END, values=(i+1, w, c, bar))

    # 右: 主题分类 + 叙事
    right = ttk.LabelFrame(cols, text="🎯 主题板块热度")
    right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 0))
    tv_theme = ttk.Treeview(right, columns=("rank", "theme", "cnt", "bull", "bear", "净分"), show="headings", height=18)
    for col, w in [("rank", 40), ("theme", 160), ("cnt", 55), ("bull", 55), ("bear", 55), ("净分", 65)]:
        tv_theme.heading(col, text=col); tv_theme.column(col, width=w, anchor="center")
    tv_theme.column("theme", anchor="w", width=180)
    tv_theme.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    # 重新统计板块 bull/bear (用 news_rows)
    t_bull = Counter(); t_bear = Counter(); t_total = Counter()
    for r in news_rows:
        full = (r.get("content", "") or "") + "\n" + (r.get("full_text", "") or "")
        thes = _detect_themes(full)
        _, _, bh, beh = _compute_sentiment(full)
        for t, _ in thes:
            t_total[t] += 1
            t_bull[t] += len(bh)
            t_bear[t] += len(beh)
    ranked = sorted(t_total.items(), key=lambda x: -x[1])
    for i, (t, cnt) in enumerate(ranked):
        net = t_bull[t] - t_bear[t]
        tag = "bull" if net > 0 else ("bear" if net < 0 else "")
        tv_theme.insert("", tk.END, values=(i+1, t, cnt, t_bull[t], t_bear[t], f"{net:+d}"), tags=(tag,) if tag else ())
    tv_theme.tag_configure("bull", background="#E8F5E9")
    tv_theme.tag_configure("bear", background="#FFEBEE")

    # 底部: 叙事一句话
    if ranked:
        hot_theme = ranked[0][0]
        story_tk = [w for w, _ in analysis["top_keywords"][:10]]
        ttk.Label(tab2, text=f"📖 当前叙事: **{hot_theme}** 最热 | 高频词: {' · '.join(story_tk[:5])}",
                  font=("Menlo", DEFAULT_SIZE + 1, "bold"), foreground="#1565C0").pack(anchor="w", pady=4)

    # ══════════════════════════════════════════════════════════════════
    # Tab 3: 🔥 S3·板块主攻方向 (热度矩阵 + 利好/利空高频词)
    # ══════════════════════════════════════════════════════════════════
    tab3 = ttk.Frame(nb, padding=6)
    nb.add(tab3, text="🔥 S3·板块主攻")

    tv3 = ttk.Treeview(tab3, columns=("rank", "theme", "news", "bull_kw_top", "bear_kw_top", "净分", "可攻? "), show="headings")
    for col, w in [("rank", 40), ("theme", 160), ("news", 50), ("bull_kw_top", 320), ("bear_kw_top", 200), ("净分", 55), ("可攻? ", 80)]:
        tv3.heading(col, text=col); tv3.column(col, width=w, anchor="w")
    tv3.column("rank", anchor="center"); tv3.column("news", anchor="center"); tv3.column("净分", anchor="center"); tv3.column("可攻? ", anchor="center")
    tv3.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    theme_bull_kw = defaultdict(Counter)
    theme_bear_kw = defaultdict(Counter)
    for r in news_rows:
        full = (r.get("content", "") or "") + "\n" + (r.get("full_text", "") or "")
        thes = _detect_themes(full)
        _, _, bh, beh = _compute_sentiment(full)
        for t, _ in thes:
            for ww, cc in bh.items(): theme_bull_kw[t][ww] += cc
            for ww, cc in beh.items(): theme_bear_kw[t][ww] += cc

    for i, (t, cnt) in enumerate(ranked):
        bk = theme_bull_kw[t].most_common(4)
        bek = theme_bear_kw[t].most_common(3)
        net = t_bull[t] - t_bear[t]
        attack = "✅主攻" if net >= 3 and bk else ("⚠️观察" if net > 0 else "❌回避")
        tag = "bull" if net > 0 else ("bear" if net < 0 else "")
        tv3.insert("", tk.END, values=(
            i+1, t, cnt,
            " ".join(f"{w}({c})" for w, c in bk) or "-",
            " ".join(f"{w}({c})" for w, c in bek) or "-",
            f"{net:+d}", attack
        ), tags=(tag,) if tag else ())
    tv3.tag_configure("bull", background="#E8F5E9")
    tv3.tag_configure("bear", background="#FFEBEE")

    # ══════════════════════════════════════════════════════════════════
    # Tab 4: 🦅 S4·龙头/起爆点 (板块共振 = 主力进场信号)
    # ══════════════════════════════════════════════════════════════════
    tab4 = ttk.Frame(nb, padding=6)
    nb.add(tab4, text="🦅 S4·龙头起爆")

    hint4 = ttk.Label(tab4, text="💡 识别: 当一个板块同时出现 ①多源新闻 ②高频利好词聚集 ③无对冲利空 → 即为主力可操作起爆点",
                      font=("Menlo", DEFAULT_SIZE), foreground="#555")
    hint4.pack(anchor="w")

    tv4 = ttk.Treeview(tab4, columns=("rank", "theme", "bull_density", "bear_density", "source_coverage", "起爆分", "建议"), show="headings")
    for col, w in [("rank", 40), ("theme", 160), ("bull_density", 180), ("bear_density", 160), ("source_coverage", 180), ("起爆分", 70), ("建议", 100)]:
        tv4.heading(col, text=col); tv4.column(col, width=w, anchor="w")
    tv4.column("rank", anchor="center"); tv4.column("起爆分", anchor="center")
    tv4.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # 计算起爆分 = f(news_cnt, bull_cnt, bear_cnt, source_cnt)
    theme_sources = defaultdict(set)
    for r in news_rows:
        full = (r.get("content", "") or "") + "\n" + (r.get("full_text", "") or "")
        thes = _detect_themes(full)
        src = r.get("source", "")
        for t, _ in thes: theme_sources[t].add(src)

    leaders = []
    for t in t_total.keys():
        cnt = t_total[t]
        net = t_bull[t] - t_bear[t]
        bk = theme_bull_kw[t].most_common(5)
        bek = theme_bear_kw[t].most_common(3)
        src_cnt = len(theme_sources[t])
        # 起爆分: 新闻多+净利多+多源覆盖 → 越高越好
        score = (cnt * 2) + (net * 3) + (src_cnt * 5)
        leaders.append((t, cnt, net, bk, bek, src_cnt, score))
    leaders.sort(key=lambda x: -x[6])

    for i, (t, cnt, net, bk, bek, src_cnt, score) in enumerate(leaders[:15]):
        tag = "bull" if net >= 3 and bk else ("bear" if net < 0 else "")
        sug = "🔥龙头" if score >= 20 else ("📈跟随" if score >= 10 else "👀观察")
        tv4.insert("", tk.END, values=(
            i+1, t,
            " ".join(f"{w}({c})" for w, c in bk[:4]) or "-",
            " ".join(f"{w}({c})" for w, c in bek[:3]) or "-",
            f"{cnt}条/{src_cnt}源", score, sug
        ), tags=(tag,) if tag else ())
    tv4.tag_configure("bull", background="#E8F5E9")
    tv4.tag_configure("bear", background="#FFEBEE")

    # ══════════════════════════════════════════════════════════════════
    # Tab 5: ⚡ S5·交易系统验证 (Martin/Bruce/游资/国家队)
    # ══════════════════════════════════════════════════════════════════
    tab5 = ttk.Frame(nb, padding=6)
    nb.add(tab5, text="⚡ S5·交易系统验证")
    from tkinter import scrolledtext as _st5
    txt5 = _st5.ScrolledText(tab5, font=("Menlo", DEFAULT_SIZE + 1), wrap="word")
    txt5.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    hot_themes_list = [t for t, _ in analysis["top_themes"][:3]]
    top_bull_theme = leaders[0][0] if leaders else "待观察"

    lines = [f"# ⚡ 主力下单前必查: 资讯 ↔ 交易系统 交叉验证\n"]
    lines.append(f"## 📰 当前资讯侧")
    lines.append(f"- 情感: {avg_s:+.3f} ({avg_label})  |  利好 {analysis['bull_ratio']:.0%}  利空 {analysis['bear_ratio']:.0%}")
    lines.append(f"- 主攻方向: **{top_bull_theme}**  |  主流叙事: {hot_themes_list}")

    # Bruce 广度
    lines.append(f"\n## 🎯 Bruce 广度 (市场宽度) — 关键!")
    if avg_s > 0.2:
        lines.append(f"- 🦅 资讯偏多 → 去找「指数形态」Tab 看 Bruce 广度")
        lines.append(f"- ✅ 如果广度 > 70% (上涨家数占优) → **确认主升浪, 可以进攻**")
        lines.append(f"- ⚠️ 如果广度 < 30% → 资讯是滞后的, 实际市场还在跌, 不要追高")
    elif avg_s < -0.2:
        lines.append(f"- 💣 资讯偏空 → 看 Bruce 广度是否也在恶化")
        lines.append(f"- ✅ 如果广度 < 30% → **确认恐慌, 国家队可能进场**")
        lines.append(f"- ⚠️ 如果广度还在扩张 → 资讯偏空但大盘可能在反弹, 小心踏空")
    else:
        lines.append(f"- ⚖️ 资讯中性 → Bruce 广度比资讯更准, 优先看广度方向")

    # Martin 动量
    lines.append(f"\n## 📈 Martin 动量标的")
    lines.append(f"→ 资讯情绪 + Martin 动量 = 高胜率组合")
    if avg_s > 0.2 and leaders:
        lines.append(f"- ✅ 资讯支持 Martin 动量突破!")
        lines.append(f"- 可集中 Martin 选股到 **{top_bull_theme}** 板块的强势股")
        lines.append(f"- 找: 突破 20 日线 + 放量 + 资讯高频利好词命中的标的")
    elif avg_s < -0.2:
        lines.append(f"- ⚠️ 资讯偏空, Martin 动量容易逆势亏损")
        lines.append(f"- 缩仓到 30%, 只做最强势的那 1-2 只 Martin 标的")
    else:
        lines.append(f"- ⚖️ 资讯中性, Martin 正常执行, 但止损必须严")

    # 游资看盘
    lines.append(f"\n## 🐟 游资看盘 / 热股扫描")
    lines.append(f"→ **共振验证**: 资讯热点主题 + 游资热股板块 = 最高胜率起爆点")
    lines.append(f"- 资讯热门: {hot_themes_list}")
    lines.append(f"- 打开「游资看盘」Tab 看热股扫描, 找是否有对应板块的放量连板")
    lines.append(f"- 如果有 → 游资在进, 资讯是真实驱动, 可以跟随")
    lines.append(f"- 如果没有 → 资讯可能是假突破/一日游, 不要追")

    # 国家队
    lines.append(f"\n## 🏦 国家队 / 平准基金信号")
    national_hits = sum(1 for w in ["国家队", "平准基金", "护盘", "政策底"] if w in "".join(r.get("content", "") + " " + r.get("full_text", "") for r in news_rows))
    if national_hits > 0:
        lines.append(f"- 🦅 检测到国家队相关关键词 {national_hits} 处!")
        lines.append(f"- 关注救仓板块: 银行/券商/大盘蓝筹/高股息")
        lines.append(f"- 国家队进场初期不要追, 等二次回踩再进")
    else:
        lines.append(f"- 暂无明确国家队信号 → 按正常情绪操作")

    # 龙虎榜 (本地 DB 有就提一句, 不强行拉)
    try:
        import sqlite3 as _sqlite3
        from utils.config import DB_PATH as _DBP
        _conn5 = _sqlite3.connect(_DBP)
        _tables5 = [r[0] for r in _conn5.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        _conn5.close()
        if "lhb_records" in _tables5:
            lines.append(f"\n## 🐉 龙虎榜 (主力行踪)")
            lines.append(f"→ 资讯热门主题 + 龙虎榜主力买入 = 真金白银验证")
            lines.append(f"- 打开「主力净量」「龙虎榜」Tab 看主力在买什么板块")
    except Exception:
        pass

    # 最终决策表
    lines.append(f"\n## 🧭 最终决策矩阵")
    lines.append(f"| 资讯情绪 | Bruce广度 | 游资热股 | Martin建议 | 仓位 |")
    lines.append(f"|---------|----------|---------|-----------|------|")
    lines.append(f"| 🦅强多 | 扩张 | 共振 | 集中做多 | 70-90% |")
    lines.append(f"| 🦅强多 | 收缩 | 不共振 | 小仓位试探 | 30-50% |")
    lines.append(f"| 💣强空 | 恶化 | 无 | 观望/缩仓 | 10-30% |")
    lines.append(f"| ⚖️中性 | 震荡 | 局部 | 快进快出 | 30-50% |")

    txt5.insert("end", "\n".join(lines))
    txt5.config(state="disabled")

    # ══════════════════════════════════════════════════════════════════
    # Tab 6: ⏰ S6·情绪演变 (升温还是降温)
    # ══════════════════════════════════════════════════════════════════
    tab6 = ttk.Frame(nb, padding=6)
    nb.add(tab6, text="⏰ S6·情绪演变")
    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from collections import defaultdict as dd
        fig = Figure(figsize=(12, 5), dpi=100)
        ax = fig.add_subplot(111)
        hour_scores = dd(list)
        hour_counts = dd(int)
        for r in news_rows:
            created = r.get("created_at", "")
            if not created or " " not in created: continue
            hour = created.split(" ")[1][:2]
            full = (r.get("content", "") or "") + "\n" + (r.get("full_text", "") or "")
            s, _, _, _ = _compute_sentiment(full)
            hour_scores[hour].append(s)
            hour_counts[hour] += 1
        xs = sorted(hour_scores.keys())
        ys = [sum(hour_scores[h]) / max(len(hour_scores[h]), 1) for h in xs]
        counts = [hour_counts[h] for h in xs]
        colors = ["#2E7D32" if y > 0.1 else "#C62828" if y < -0.1 else "#90A4AE" for y in ys]
        ax.bar(xs, ys, color=colors, alpha=0.75)
        ax.axhline(y=0, color="black", linewidth=0.8, linestyle="--")
        ax.set_xlabel("发布小时")
        ax.set_ylabel("平均情感得分")
        ax.set_title("⏰ 本次搜索结果情感时序 (绿多红空, 柱高=情感强度, 括号内=条数)")
        for i, (h, y, c) in enumerate(zip(xs, ys, counts)):
            ax.text(h, y + 0.02 if y >= 0 else y - 0.05, f"({c})", ha="center", fontsize=8)
        fig.autofmt_xdate()
        _canvas6 = FigureCanvasTkAgg(fig, master=tab6)
        _canvas6.draw()
        _canvas6.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        # 趋势提示
        if len(ys) >= 2:
            trend = "升温 📈" if ys[-1] > ys[0] + 0.1 else "降温 📉" if ys[-1] < ys[0] - 0.1 else "稳定 ➡️"
            ttk.Label(tab6, text=f"情绪趋势: {trend}  (首小时 {ys[0]:+.2f} → 末小时 {ys[-1]:+.2f})",
                      font=("Menlo", DEFAULT_SIZE + 1, "bold")).pack(anchor="w", pady=4)
    except Exception as e:
        ttk.Label(tab6, text=f"时序图渲染失败: {e}", foreground="red").pack(padx=4, pady=20)

    # ══════════════════════════════════════════════════════════════════
    # Tab 7: 💣 S7·风险排雷池
    # ══════════════════════════════════════════════════════════════════
    tab7 = ttk.Frame(nb, padding=6)
    nb.add(tab7, text="💣 S7·风险排雷")
    tv7 = ttk.Treeview(tab7, columns=("rank", "score", "bear_keywords", "themes", "source", "title"), show="headings")
    for col, w in [("rank", 40), ("score", 70), ("bear_keywords", 220), ("themes", 140), ("source", 90), ("title", 500)]:
        tv7.heading(col, text=col); tv7.column(col, width=w, anchor="w")
    tv7.column("rank", anchor="center"); tv7.column("score", anchor="center")
    tv7.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    bear_list = []
    for r in news_rows:
        full = (r.get("content", "") or "") + "\n" + (r.get("full_text", "") or "")
        s, label, bh, beh = _compute_sentiment(full)
        if beh or s < -0.1:
            themes = _detect_themes(full)
            bear_list.append((s, beh, [t for t, _ in themes[:2]], r))
    bear_list.sort(key=lambda x: x[0])
    for i, (s, beh, themes, r) in enumerate(bear_list[:30]):
        title = r.get("title") or r.get("content", "")[:60]
        tag = "bear" if s < -0.2 else ""
        tv7.insert("", tk.END, values=(
            i+1, f"{s:+.2f}",
            " ".join(f"{w}({c})" for w, c in beh.items()) or "-",
            ",".join(themes) or "-",
            r.get("source", "") or r.get("tab_name", ""),
            title
        ), tags=(tag,) if tag else ())
    tv7.tag_configure("bear", background="#FFEBEE")
    if not bear_list:
        ttk.Label(tab7, text="✅ 本次搜索结果无明显利空信号 — 可以放心做多",
                  font=("Menlo", DEFAULT_SIZE + 2, "bold"), foreground="#2E7D32").pack(pady=40)

    # ══════════════════════════════════════════════════════════════════
    # Tab 8: 📊 总分析 (主力速查一页纸)
    # ══════════════════════════════════════════════════════════════════
    tab8 = ttk.Frame(nb, padding=6)
    nb.add(tab8, text="📊 总分析")

    from tkinter import scrolledtext as _st8
    txt8 = _st8.ScrolledText(tab8, font=("Menlo", DEFAULT_SIZE + 1), wrap="word", bg="#1a1a2e", fg="#e0e0e0",
                             insertbackground="white")
    txt8.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    # 配色 tag
    txt8.tag_config("title", font=("Menlo", DEFAULT_SIZE + 4, "bold"), foreground="#FFD700")
    txt8.tag_config("hawk", font=("Menlo", DEFAULT_SIZE + 2, "bold"), foreground="#2E7D32")
    txt8.tag_config("bull", font=("Menlo", DEFAULT_SIZE + 1), foreground="#66BB6A")
    txt8.tag_config("bear", font=("Menlo", DEFAULT_SIZE + 1), foreground="#EF5350")
    txt8.tag_config("section", font=("Menlo", DEFAULT_SIZE + 2, "bold"), foreground="#64B5F6")
    txt8.tag_config("normal", font=("Menlo", DEFAULT_SIZE + 1), foreground="#E0E0E0")
    txt8.tag_config("warn", font=("Menlo", DEFAULT_SIZE + 1), foreground="#FFA726")
    txt8.tag_config("buy", font=("Menlo", DEFAULT_SIZE + 3, "bold"), foreground="#66FF66")
    txt8.tag_config("sell", font=("Menlo", DEFAULT_SIZE + 3, "bold"), foreground="#FF5252")
    txt8.tag_config("hold", font=("Menlo", DEFAULT_SIZE + 3, "bold"), foreground="#FFD700")

    # 计算各数据
    bull_cnt = analysis["sentiment_dist"].get("🦅强利好", 0) + analysis["sentiment_dist"].get("📈利好", 0)
    bear_cnt = analysis["sentiment_dist"].get("💣强利空", 0) + analysis["sentiment_dist"].get("📉利空", 0)
    bull_ratio_now = bull_cnt / max(analysis["total"], 1)
    bear_ratio_now = bear_cnt / max(analysis["total"], 1)
    top_theme_name = ranked[0][0] if ranked else "—"
    top_theme_net = (t_bull[top_theme_name] - t_bear[top_theme_name]) if ranked else 0
    top3_themes_str = " → ".join(t for t, _ in ranked[:3]) if ranked else "—"
    nat_hit = sum(1 for w in ["国家队", "平准基金", "护盘", "政策底"]
                  if w in "".join((r.get("content", "") or "") + (r.get("full_text", "") or "") for r in news_rows))

    # 建议仓位 & 操作
    if avg_s > 0.2 and bull_ratio_now > 0.5 and top_theme_net > 0:
        position = "70-90% 🦅 重仓进攻"
        action = f"主力方向: **{top_theme_name}** | 集中做龙头 + 回踩加仓"
        decision_tag = "buy"
        decision_text = "✅ 看多进攻"
    elif avg_s < -0.2 and bear_ratio_now > 0.4:
        position = "10-30% 💣 极轻仓观望"
        action = "主力方向: 无 | 只做最强 Martin 动量 1-2 只"
        decision_tag = "sell"
        decision_text = "❌ 减仓防守"
    else:
        position = "30-50% ⚖️ 中等仓位"
        action = f"主力方向: 观察 **{top_theme_name}** 是否有资金共振"
        decision_tag = "hold"
        decision_text = "🤔 震荡观察"

    # 写入
    txt8.insert("end", "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n", "normal")
    txt8.insert("end", " 📊 主力视角 · 本次搜索总分析速查\n", "title")
    txt8.insert("end", "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n", "normal")

    txt8.insert("end", "🎯 决策结论\n", "section")
    txt8.insert("end", f"  {decision_text}\n\n", decision_tag)

    txt8.insert("end", "📌 核心数据\n", "section")
    txt8.insert("end", f"  • 本次搜索总条数: {analysis['total']}\n", "normal")
    txt8.insert("end", f"  • 平均情感得分: {avg_s:+.3f} ({avg_label})\n", "normal")
    txt8.insert("end", f"  • 利好/利空比: {bull_ratio_now:.0%}  :  {bear_ratio_now:.0%}\n", "normal")
    txt8.insert("end", f"  • 热门主题链: {top3_themes_str}\n", "normal")
    txt8.insert("end", f"  • 主攻方向: **{top_theme_name}** (净利多 {top_theme_net:+d})\n", "bull" if top_theme_net > 0 else "bear")
    if nat_hit > 0:
        txt8.insert("end", f"  • 🏦 国家队/平准基金关键词命中 {nat_hit} 次!\n", "hawk")
    txt8.insert("end", "\n", "normal")

    txt8.insert("end", "💰 仓位建议\n", "section")
    txt8.insert("end", f"  {position}\n\n", decision_tag)

    txt8.insert("end", "🎯 主力操作方向\n", "section")
    txt8.insert("end", f"  {action}\n\n", "normal")

    txt8.insert("end", "⚠️ 风险警戒\n", "section")
    if bear_list:
        txt8.insert("end", f"  • 检测到 {len(bear_list)} 条利空信号 — 详见 S7 Tab\n", "warn")
    else:
        txt8.insert("end", "  • ✅ 无明显利空 — 可以放心做多\n", "bull")
    txt8.insert("end", f"  • Bruce 广度: 请手动核对指数形态 Tab\n", "normal")
    txt8.insert("end", f"  • Martin 动量: 结合 S5 Tab 交叉验证\n\n", "normal")

    txt8.insert("end", "📋 最终操作清单\n", "section")
    txt8.insert("end", "  □ 确认 Bruce 广度方向\n", "normal")
    txt8.insert("end", f"  □ Martin 动量选股聚焦 {top_theme_name}\n", "normal")
    txt8.insert("end", "  □ 游资看盘热股是否共振?\n", "normal")
    txt8.insert("end", "  □ 设好止损: 板块龙头破 10 日线减半\n", "normal")

    txt8.config(state="disabled")

    # ══════════════════════════════════════════════════════════════════
    # Tab 9: 📈 图像分析 (matplotlib 4 合 1)
    # ══════════════════════════════════════════════════════════════════
    tab9 = ttk.Frame(nb, padding=6)
    nb.add(tab9, text="📈 图像分析")
    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig9 = Figure(figsize=(14, 8), dpi=100)
        # ── 左上: 情绪分布饼图 ──
        ax_pie = fig9.add_subplot(221)
        pie_data = []; pie_colors = []; pie_labels = []
        for k, c in [("🦅强利好", "#2E7D32"), ("📈利好", "#66BB6A"), ("⚖️中性", "#90A4AE"),
                     ("📉利空", "#EF9A9A"), ("💣强利空", "#C62828")]:
            cnt = analysis["sentiment_dist"].get(k, 0)
            if cnt > 0:
                pie_data.append(cnt); pie_colors.append(c); pie_labels.append(f"{k}\n{cnt}条")
        if pie_data:
            ax_pie.pie(pie_data, labels=pie_labels, colors=pie_colors, autopct="%1.0f%%",
                       startangle=90, textprops={"fontsize": 9})
            ax_pie.set_title("🎭 情绪分布", fontsize=12, fontweight="bold")
        else:
            ax_pie.text(0.5, 0.5, "无数据", ha="center", va="center")

        # ── 右上: 板块热度水平柱状图 ──
        ax_bar = fig9.add_subplot(222)
        if ranked:
            bar_names = [t for t, _ in ranked[:8]]
            bar_nets = [t_bull[t] - t_bear[t] for t, _ in ranked[:8]]
            bar_colors = ["#2E7D32" if n > 0 else "#C62828" for n in bar_nets]
            y_pos = range(len(bar_names))
            ax_bar.barh(y_pos, bar_nets, color=bar_colors, alpha=0.8)
            ax_bar.set_yticks(y_pos); ax_bar.set_yticklabels(bar_names, fontsize=9)
            ax_bar.axvline(x=0, color="black", linewidth=0.8)
            ax_bar.invert_yaxis()
            ax_bar.set_title("🔥 板块净利多/空", fontsize=12, fontweight="bold")
            ax_bar.grid(True, alpha=0.3, axis="x")
        else:
            ax_bar.text(0.5, 0.5, "无数据", ha="center", va="center")

        # ── 左下: 高频关键词散点气泡 ──
        ax_bubble = fig9.add_subplot(223)
        kws = analysis["top_keywords"][:15]
        if kws and len(ranked) >= 1:
            import random as _rnd
            _rnd.seed(7)
            for i, (w, c) in enumerate(kws):
                x = _rnd.uniform(0, 100); y = _rnd.uniform(0, 100)
                sz = c * 30 + 10
                score_w = 0
                for r in news_rows:
                    full = (r.get("content", "") or "") + (r.get("full_text", "") or "")
                    if w in full:
                        s, _, _, _ = _compute_sentiment(full)
                        score_w += s
                color_b = "#2E7D32" if score_w > 0 else "#C62828" if score_w < 0 else "#90A4AE"
                ax_bubble.scatter(x, y, s=sz, alpha=0.6, c=color_b, edgecolors="white", linewidth=0.8)
                ax_bubble.annotate(w, (x, y), fontsize=8, ha="center", va="center")
            ax_bubble.set_xlim(-5, 105); ax_bubble.set_ylim(-5, 105)
            ax_bubble.set_xticks([]); ax_bubble.set_yticks([])
            ax_bubble.set_title("💡 关键词气泡 (大小=频次 颜色=情绪)", fontsize=12, fontweight="bold")
        else:
            ax_bubble.text(0.5, 0.5, "无数据", ha="center", va="center")

        # ── 右下: 情绪-时间散点 ──
        ax_scatter = fig9.add_subplot(224)
        xs_pts = []; ys_pts = []; cs_pts = []
        for r in news_rows:
            created = r.get("created_at", "")
            if not created or " " not in created: continue
            hour = int(created.split(" ")[1][:2])
            full = (r.get("content", "") or "") + (r.get("full_text", "") or "")
            s, _, _, _ = _compute_sentiment(full)
            xs_pts.append(hour); ys_pts.append(s)
            cs_pts.append("#2E7D32" if s > 0.1 else "#C62828" if s < -0.1 else "#90A4AE")
        if xs_pts:
            ax_scatter.scatter(xs_pts, ys_pts, c=cs_pts, alpha=0.6, s=40, edgecolors="white", linewidth=0.5)
            ax_scatter.axhline(y=0, color="black", linewidth=0.8, linestyle="--")
            ax_scatter.set_xlabel("发布小时"); ax_scatter.set_ylabel("情感得分")
            ax_scatter.set_title("⏰ 情感-时间散点", fontsize=12, fontweight="bold")
            ax_scatter.grid(True, alpha=0.3)
        else:
            ax_scatter.text(0.5, 0.5, "无时间数据", ha="center", va="center")

        fig9.suptitle("📈 图像分析四合一 — 主力视角可视化", fontsize=14, fontweight="bold", y=1.01)
        fig9.tight_layout()
        _c9 = FigureCanvasTkAgg(fig9, master=tab9)
        _c9.draw(); _c9.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
    except Exception as e:
        ttk.Label(tab9, text=f"图像渲染失败: {e}", foreground="red",
                  font=("Menlo", DEFAULT_SIZE)).pack(pady=40)

    # ══════════════════════════════════════════════════════════════════
    # Tab 10: 🧊 多维度分析 (8 维评分 + 雷达图 + 综合决策分)
    # ══════════════════════════════════════════════════════════════════
    tab10 = ttk.Frame(nb, padding=6)
    nb.add(tab10, text="🧊 多维度分析")
    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import numpy as np

        # ── 8 维度评分 (0-100) ──
        dims = {}
        # D1: 情绪面
        d1 = max(0, min(100, (avg_s + 1) * 50))
        dims["情绪面"] = d1
        # D2: 主题集中度 (10主题分越高越集中)
        if ranked:
            top3_cnt = sum(c for _, c in ranked[:3])
            total_th = sum(c for _, c in ranked)
            d2 = max(0, min(100, top3_cnt / max(total_th, 1) * 100))
        else:
            d2 = 50
        dims["主题集中"] = d2
        # D3: 利多密度 (bull_ratio)
        d3 = int(bull_ratio_now * 100)
        dims["利多密度"] = d3
        # D4: 利空压力 (越高越危险, 但评分 = 100 - 利空率*100)
        d4 = int((1 - bear_ratio_now) * 100)
        dims["利空可控"] = d4
        # D5: 国家队信号
        d5 = 70 if nat_hit > 0 else 40
        dims["国家队信号"] = d5
        # D6: 龙头起爆分 (取最高的)
        if leaders:
            max_score = max(s for _, _, _, _, _, _, s in leaders)
            d6 = max(0, min(100, max_score * 2))
        else:
            d6 = 30
        dims["龙头起爆"] = d6
        # D7: 新闻量 (越多信息越充分)
        d7 = max(20, min(100, analysis["total"] * 2))
        dims["信息密度"] = d7
        # D8: 跨源覆盖 (多新闻源交叉验证)
        src_set = set()
        for r in news_rows:
            s = r.get("source", "") or r.get("tab_name", "")
            if s: src_set.add(s)
        d8 = max(30, min(100, len(src_set) * 20))
        dims["多源覆盖"] = d8

        # 综合分 = 加权平均
        weights = {"情绪面": 0.20, "主题集中": 0.15, "利多密度": 0.15, "利空可控": 0.15,
                   "国家队信号": 0.05, "龙头起爆": 0.15, "信息密度": 0.05, "多源覆盖": 0.10}
        overall = sum(dims[k] * weights[k] for k in dims)
        overall = int(round(overall))

        # 左: 雷达图
        fig10 = Figure(figsize=(7, 6), dpi=100)
        ax_r = fig10.add_subplot(111, polar=True)
        cats = list(dims.keys())
        vals = [dims[c] for c in cats]
        N = len(cats)
        angles = np.linspace(0, 2 * np.pi, N, endpoint=False).tolist()
        vals_plot = vals + [vals[0]]
        angles_plot = angles + [angles[0]]
        ax_r.fill(angles_plot, vals_plot, alpha=0.3, color="#2196F3")
        ax_r.plot(angles_plot, vals_plot, "o-", linewidth=2, color="#1565C0")
        ax_r.set_xticks(angles); ax_r.set_xticklabels(cats, fontsize=10)
        ax_r.set_ylim(0, 100)
        ax_r.set_yticks([20, 40, 60, 80, 100])
        ax_r.set_yticklabels(["20", "40", "60", "80", "100"], fontsize=8)
        score_color = "#2E7D32" if overall >= 65 else "#FFA726" if overall >= 45 else "#C62828"
        ax_r.set_title(f"🧊 8 维度雷达图 · 综合分 = {overall}/100", fontsize=13, fontweight="bold", pad=20, color=score_color)
        _c10 = FigureCanvasTkAgg(fig10, master=tab10)
        _c10.draw()
        _c10.get_tk_widget().pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)

        # 右: 评分表 + 建议
        right10 = ttk.Frame(tab10); right10.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        tv_dim = ttk.Treeview(right10, columns=("dim", "score", "weight", "weighted", "level"), show="headings", height=10)
        for col, w in [("dim", 120), ("score", 80), ("weight", 80), ("weighted", 80), ("level", 100)]:
            tv_dim.heading(col, text=col); tv_dim.column(col, width=w, anchor="center")
        tv_dim.column("dim", anchor="w", width=140)
        tv_dim.pack(fill=tk.X, pady=2)
        for i, k in enumerate(cats):
            ws = weights[k] * 100
            weighted = dims[k] * weights[k]
            level = "✅优" if dims[k] >= 70 else ("⚠️中" if dims[k] >= 45 else "❌弱")
            tv_dim.insert("", tk.END, values=(k, f"{dims[k]:.0f}", f"{ws:.0f}%", f"{weighted:.1f}", level))
        # 综合分大字
        ov_frame = ttk.LabelFrame(right10, text="🎯 综合决策分")
        ov_frame.pack(fill=tk.X, pady=6)
        ov_text = ttk.Label(ov_frame, text=str(overall), font=("Menlo", 48, "bold"), foreground=score_color)
        ov_text.pack()
        if overall >= 70:
            ov_sug = ttk.Label(ov_frame, text="🏆 强进攻信号 — 可以集中 Martin 动量 + 游资共振",
                               font=("Menlo", DEFAULT_SIZE + 1), foreground="#2E7D32").pack()
        elif overall >= 55:
            ov_sug = ttk.Label(ov_frame, text="⚖️ 中等偏多 — 选择性做多主力板块龙头",
                               font=("Menlo", DEFAULT_SIZE + 1), foreground="#1565C0").pack()
        elif overall >= 40:
            ov_sug = ttk.Label(ov_frame, text="⚠️ 中性震荡 — 轻仓快进快出, 严格止损",
                               font=("Menlo", DEFAULT_SIZE + 1), foreground="#F57C00").pack()
        else:
            ov_sug = ttk.Label(ov_frame, text="❌ 偏空信号 — 缩仓观望, 等国家队或政策底信号",
                               font=("Menlo", DEFAULT_SIZE + 1), foreground="#C62828").pack()
    except Exception as e:
        ttk.Label(tab10, text=f"多维度分析失败: {e}", foreground="red",
                  font=("Menlo", DEFAULT_SIZE)).pack(pady=40)

    # ══════════════════════════════════════════════════════════════════
    # 底部: 状态栏 + 重新分析 + 字体
    # ══════════════════════════════════════════════════════════════════
    status_row = ttk.Frame(win); status_row.pack(fill=tk.X, padx=4, pady=(2, 2))
    ttk.Label(status_row,
              text=f"📌 数据来源: 本次搜索 {analysis['total']} 条  |  关键词: '{keyword or '无 (全部资讯)'}'",
              font=("Menlo", DEFAULT_SIZE - 1), foreground="#666").pack(side=tk.LEFT)
    ttk.Button(status_row, text="🔄 重新分析",
               command=lambda: win.destroy() or show_deep_analysis_dialog(self, news_rows=news_rows, keyword=keyword)).pack(side=tk.RIGHT)

    def _walk_font(w, sz):
        try: w.configure(font=("Menlo", sz))
        except Exception: pass
        try:
            for c in w.winfo_children(): _walk_font(c, sz)
        except Exception: pass

    font_row = ttk.Frame(win); font_row.pack(fill=tk.X, padx=4, pady=(0, 4))
    ttk.Label(font_row, text="🔤字体:").pack(side=tk.LEFT)
    font_var = tk.IntVar(value=DEFAULT_SIZE)
    def _on_font(sz):
        try:
            style.configure("InfoHub.Treeview", font=("Menlo", sz), rowheight=sz * 2 + 6)
            style.configure("InfoHub.Treeview.Heading", font=("Menlo", sz, "bold"))
        except Exception: pass
        _walk_font(win, sz)
    ttk.Scale(font_row, from_=10, to=26, orient="horizontal", length=240,
              command=lambda v: _on_font(int(float(v))), variable=font_var).pack(side=tk.LEFT, padx=4)
    ttk.Label(font_row, textvariable=font_var, width=3).pack(side=tk.LEFT)
    _on_font(DEFAULT_SIZE)

    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.focus_set()
    win.grab_set()
    return win
