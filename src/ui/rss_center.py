"""📡 RSS 订阅中心（本地私有化，无外部服务依赖）。

功能：
- 订阅源管理（增删、启用/停用、独立刷新间隔）；
- 后台定时刷新、失败重试 3 次、按链接去重；
- 文章列表、全文阅读（自动去广告/导航）、历史搜索；
- 关键词预警、规则标签、摘要提炼；
- 数据全部存本地 SQLite。
"""
from __future__ import annotations

import calendar
import hashlib
import os
import re
import sqlite3
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, simpledialog, ttk

import requests
from bs4 import BeautifulSoup

try:
    import feedparser
except Exception:
    feedparser = None

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
DB_PATH = os.path.join(_ROOT, "data", "rss_subscribe.db")

_DEFAULTS = [
    ("东方财富·要闻", "http://rss.eastmoney.com/rss_partener.xml", 15, "财经", 1),
    ("东方财富·股票", "http://rss.eastmoney.com/rss_stock.xml", 15, "股票", 1),
    ("雪球·热帖", "https://xueqiu.com/hots/topic/rss", 30, "社区", 1),
    ("华尔街日报·市场", "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",
     60, "海外", 1),
    ("同花顺·7×24", "adapter://10jqka", 10, "财经", 1),
    ("财联社·电报", "adapter://cls", 10, "财经", 1),
    ("韭研公社·热文", "adapter://jiuyan", 20, "研报", 1),
    ("猫笔刀·公众号", "https://plink.anyfeeder.com/weixin/maobidao",
     60, "公众号", 1),
    ("简放·公众号", "wewerss://jianfang78", 60, "公众号", 0),
]

_TAG_RULES = {
    "AI/算力": ["AI", "算力", "大模型", "GPU", "英伟达", "人工智能", "芯片"],
    "半导体": ["半导体", "晶圆", "光刻", "存储", "封测"],
    "新能源": ["新能源", "锂电", "光伏", "储能", "风电", "充电桩"],
    "医药": ["医药", "创新药", "医疗", "疫苗", "集采"],
    "消费": ["消费", "白酒", "食品", "家电", "零售"],
    "金融": ["银行", "券商", "保险", "利率", "降息", "加息"],
    "宏观": ["GDP", "CPI", "PMI", "社融", "财政", "政策", "关税"],
    "地产": ["地产", "楼市", "房企", "物业"],
    "军工": ["军工", "国防", "航空", "导弹"],
}


def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db():
    conn = _db()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS sources(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        url TEXT UNIQUE NOT NULL,
        interval_min INTEGER DEFAULT 30,
        category TEXT DEFAULT '财经',
        enabled INTEGER DEFAULT 1,
        last_fetch TEXT,
        last_status TEXT DEFAULT ''
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS articles(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_id INTEGER,
        source_name TEXT,
        title TEXT,
        link TEXT UNIQUE,
        author TEXT,
        published TEXT,
        summary TEXT,
        content TEXT,
        tags TEXT,
        is_read INTEGER DEFAULT 0,
        created_at TEXT
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_rss_pub "
              "ON articles(published DESC)")
    c.execute("""CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY, value TEXT)""")
    conn.commit()
    n = c.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    seeded = c.execute("SELECT value FROM settings WHERE key='seed_v2'"
                       ).fetchone()
    if n == 0 or seeded is None:
        for name, url, itv, cat, en in _DEFAULTS:
            c.execute(
                "INSERT OR IGNORE INTO sources"
                "(name,url,interval_min,category,enabled,last_status)"
                " VALUES(?,?,?,?,?,?)",
                (name, url, itv, cat, en,
                 "" if en else "需配置 WeWeRSS/RSSHub 后启用"))
        c.execute("INSERT OR REPLACE INTO settings(key,value)"
                  " VALUES('seed_v2','1')")
    if c.execute("SELECT value FROM settings WHERE key='keywords'"
                 ).fetchone() is None:
        c.execute("INSERT INTO settings(key,value) VALUES('keywords',?)",
                  ("涨价,算力,降息,重组",))
    conn.commit()
    conn.close()


def _strip_html(html: str) -> str:
    if not html:
        return ""
    try:
        soup = BeautifulSoup(html, "html.parser")
        for s in soup(["script", "style"]):
            s.decompose()
        text = soup.get_text("\n", strip=True)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", html or "")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines)


def _auto_tags(text: str) -> str:
    tags = []
    for tag, kws in _TAG_RULES.items():
        if any(k.lower() in (text or "").lower() for k in kws):
            tags.append(tag)
    return ",".join(tags[:4])


def _summarize(text: str, limit: int = 120) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t[:limit] + ("…" if len(t) > limit else "")


def _parse_time(entry) -> str:
    # feedparser 的 *_parsed 为 UTC struct_time，需转成本地时间显示
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        v = getattr(entry, attr, None)
        if v:
            try:
                return time.strftime(
                    "%Y-%m-%d %H:%M",
                    time.localtime(calendar.timegm(v)))
            except Exception:
                pass
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _fetch_feed(url: str):
    """带 UA、3 次重试的 RSS/Atom 拉取。"""
    last = None
    for i in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
            r.raise_for_status()
            if feedparser is None:
                raise RuntimeError("缺少 feedparser 库")
            d = feedparser.parse(r.content)
            if d.entries:
                return d.entries
            if d.bozo and not d.entries:
                raise RuntimeError(str(d.get("bozo_exception", "解析失败"))[:80])
            return []
        except Exception as e:
            last = e
            time.sleep(1.2 * (i + 1))
    raise last


def _fmt_ts(ts) -> str:
    try:
        ts = int(float(ts))
        if ts > 10 ** 12:
            ts //= 1000
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except Exception:
        return datetime.now().strftime("%Y-%m-%d %H:%M")


def _mk_entry(title, link, summary="", content="", published="",
              author="", tags=""):
    """统一内部文章结构（适配器返回 dict 列表）。"""
    return {
        "title": _strip_html(str(title or "")).strip(),
        "link": str(link or "").strip(),
        "summary": str(summary or ""),
        "content": str(content or summary or ""),
        "published": str(published or "") or
        datetime.now().strftime("%Y-%m-%d %H:%M"),
        "author": str(author or ""),
        "tags": str(tags or ""),
    }


def _fetch_10jqka():
    """同花顺 7×24 快讯。"""
    api = ("https://news.10jqka.com.cn/tapp/news/push/stock/"
           "?page=1&tag=&track=website&pagesize=30")
    r = requests.get(api, headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    data = (r.json() or {}).get("data") or {}
    out = []
    for it in (data.get("list") or []):
        title = it.get("title") or ""
        if not title:
            continue
        digest = it.get("digest") or title
        out.append(_mk_entry(
            title, it.get("url") or it.get("shareUrl"),
            summary=digest, content=digest,
            published=_fmt_ts(it.get("ctime")),
            author=it.get("source") or "同花顺",
            tags=it.get("tag") or ""))
    return out


def _fetch_cls():
    """财联社电报（签名接口）。"""
    params = {"app": "CailianpressWeb", "os": "web", "sv": "8.4.6",
              "rn": "30", "last_time": "", "category": "",
              "refresh_type": "1"}
    query = "&".join(f"{k}={params[k]}" for k in sorted(params))
    sign = hashlib.md5(
        hashlib.sha1(query.encode()).hexdigest().encode()).hexdigest()
    url = f"https://www.cls.cn/v1/roll/get_roll_list?{query}&sign={sign}"
    r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    d = r.json() or {}
    if d.get("errno") not in (0, None):
        raise RuntimeError(f'财联社返回 {d.get("errno")}: {d.get("msg")}')
    out = []
    for it in ((d.get("data") or {}).get("roll_data") or []):
        content_html = it.get("content") or it.get("brief") or ""
        title = (it.get("title") or "").strip()
        if not title:
            title = _summarize(_strip_html(content_html), 60)
        if not title:
            continue
        link = (it.get("shareurl")
                or f'https://www.cls.cn/detail/{it.get("id")}')
        out.append(_mk_entry(
            title, link, summary=content_html, content=content_html,
            published=_fmt_ts(it.get("ctime")),
            author=it.get("author") or "财联社"))
    return out


def _fetch_jiuyan():
    """韭研公社热文（解析服务端渲染 HTML）。"""
    url = "https://www.jiuyangongshe.com/live_hot/none_96"
    r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    try:
        r.encoding = r.apparent_encoding or "utf-8"
    except Exception:
        pass
    out, seen = [], set()
    # 页面每个卡片前置一个 "2026-12-04 20:50:09" 时间，按位置就近匹配
    stamps = [(m.start(), m.group(0)) for m in re.finditer(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", r.text)]
    for aid, raw in re.findall(
            r'<a[^>]+href="/a/([0-9a-f]{32})"[^>]*>(.*?)</a>',
            r.text, re.S):
        if aid in seen:
            continue
        seen.add(aid)
        text = re.sub(r"\s+", " ", _strip_html(raw)).strip()
        if len(text) < 8:
            continue
        head = 0
        if text.startswith("【"):
            end = text.find("】")
            if 0 < end <= 60:
                head = end + 1
        m = re.match(r"^(.{8,60}?)[，。；：]", text[head:])
        title = (text[:head] + m.group(1)) if m else text[:60]
        pos = r.text.find(f'/a/{aid}')
        published = ""
        prev = [(p, t) for p, t in stamps if p < pos]
        if prev and pos - prev[-1][0] < 2000:
            published = prev[-1][1][:16]
        out.append(_mk_entry(
            title, f"https://www.jiuyangongshe.com/a/{aid}",
            summary=text[:160], content=text, author="韭研公社",
            published=published))
    return out


_ADAPTERS = {
    "10jqka": _fetch_10jqka,
    "ths": _fetch_10jqka,
    "cls": _fetch_cls,
    "jiuyan": _fetch_jiuyan,
    "jy": _fetch_jiuyan,
}


def _fetch_adapter(url: str):
    key = url.split("://", 1)[1].strip().strip("/").lower()
    fn = _ADAPTERS.get(key)
    if fn is None:
        raise RuntimeError(f"未知适配器: {key}")
    last = None
    for i in range(3):
        try:
            return fn()
        except Exception as e:
            last = e
            time.sleep(1.0 * (i + 1))
    raise last


def _fetch_full_text(url: str) -> str:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    try:
        r.encoding = r.apparent_encoding or r.encoding
    except Exception:
        pass
    soup = BeautifulSoup(r.text, "html.parser")
    for s in soup(["script", "style", "nav", "header", "footer",
                   "aside", "form", "iframe", "noscript"]):
        s.decompose()
    node = (soup.find("article")
            or soup.find("div", class_=re.compile(
                r"(article|content|post|main|detail)", re.I))
            or soup.body)
    text = node.get_text("\n", strip=True) if node else soup.get_text(
        "\n", strip=True)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines[:260])


_INSTANCE = {"win": None}


def open_rss_center(parent):
    """打开（或置顶）RSS 订阅中心。"""
    if _INSTANCE["win"] is not None:
        try:
            if _INSTANCE["win"].winfo_exists():
                _INSTANCE["win"].lift()
                _INSTANCE["win"].focus_force()
                return
        except Exception:
            pass
    _init_db()
    win = tk.Toplevel(parent)
    win.title("📡 RSS 订阅中心 · 本地私有化")
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{int(sw*0.92)}x{int(sh*0.88)}+"
                 f"{int(sw*0.04)}+{int(sh*0.05)}")
    RSSWindow(win)
    _INSTANCE["win"] = win


class RSSWindow:
    def __init__(self, win):
        self.win = win
        self.fetching = False
        self.cur_source = None
        self.auto_job = None
        self.status_var = tk.StringVar(value="就绪")
        self.alert_var = tk.StringVar(value="")
        self._build()
        self._load_sources()
        self._load_articles()
        self.win.protocol("WM_DELETE_WINDOW", self._close)
        self._schedule_auto()

    # ── UI ──
    def _build(self):
        top = tk.Frame(self.win, bg="#E0F2F1")
        top.pack(fill=tk.X, padx=6, pady=(6, 2))
        tk.Label(top, text="📡 RSS 订阅中心", bg="#E0F2F1", fg="#004D40",
                 font=("Microsoft YaHei", 15, "bold")).pack(side=tk.LEFT)
        tk.Label(top, textvariable=self.status_var, bg="#E0F2F1",
                 fg="#00695C", font=("Microsoft YaHei", 10)).pack(
            side=tk.LEFT, padx=12)

        bar = tk.Frame(self.win, bg="#E0F2F1")
        bar.pack(fill=tk.X, padx=6, pady=(0, 4))
        for text, cmd, color in (
                ("➕ 订阅源", self._add_source, "#00695C"),
                ("🗑 删除源", self._delete_source, "#C62828"),
                ("🔄 刷新全部", self._refresh_all, "#1565C0")):
            tk.Button(bar, text=text, command=cmd, bg=color, fg="white",
                      font=("Microsoft YaHei", 10, "bold"), padx=8,
                      cursor="hand2").pack(side=tk.LEFT, padx=3)
        self.auto_var = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="⏱ 自动刷新", variable=self.auto_var,
                       bg="#E0F2F1", fg="#004D40",
                       font=("Microsoft YaHei", 10)).pack(side=tk.LEFT, padx=8)
        tk.Button(bar, text="⚙️ 关键词", command=self._edit_keywords,
                  bg="#FFFFFF", fg="black",
                  font=("Microsoft YaHei", 10)).pack(side=tk.LEFT, padx=3)
        tk.Label(bar, text="🔍", bg="#E0F2F1",
                 font=("Microsoft YaHei", 11)).pack(side=tk.LEFT, padx=(12, 2))
        self.search_var = tk.StringVar()
        ttk.Entry(bar, textvariable=self.search_var, width=22,
                  font=("Microsoft YaHei", 10)).pack(side=tk.LEFT)
        ttk.Button(bar, text="搜索", command=self._load_articles).pack(
            side=tk.LEFT, padx=3)
        tk.Button(bar, text="❓ 说明", command=self._help,
                  bg="#FFFFFF", fg="black",
                  font=("Microsoft YaHei", 10)).pack(side=tk.RIGHT, padx=3)
        tk.Label(bar, textvariable=self.alert_var, bg="#E0F2F1",
                 fg="#C62828", font=("Microsoft YaHei", 10, "bold")).pack(
            side=tk.RIGHT, padx=10)
        self.search_var.trace_add(
            "write", lambda *_: self.win.after(350, self._load_articles))

        pane = ttk.PanedWindow(self.win, orient=tk.HORIZONTAL)
        pane.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        left = ttk.Frame(pane, width=300)
        left.pack_propagate(False)
        pane.add(left, weight=0)
        ttk.Label(left, text="订阅源", font=("Microsoft YaHei", 11, "bold")
                  ).pack(anchor="w", padx=4, pady=(4, 2))
        self.src_tree = ttk.Treeview(
            left, columns=("name", "itv", "unread"), show="headings",
            height=18)
        for col, txt, w in (("name", "名称", 170), ("itv", "间隔", 50),
                            ("unread", "未读", 50)):
            self.src_tree.heading(col, text=txt)
            self.src_tree.column(col, width=w, anchor="center"
                                 if col != "name" else "w")
        ssb = ttk.Scrollbar(left, orient=tk.VERTICAL,
                            command=self.src_tree.yview)
        self.src_tree.configure(yscrollcommand=ssb.set)
        self.src_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True,
                           padx=(4, 0), pady=(0, 4))
        ssb.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 4), pady=(0, 4))
        self.src_tree.bind("<<TreeviewSelect>>", self._on_source_select)
        tk.Button(left, text="📄 全部文章", command=self._show_all,
                  bg="#FFFFFF", fg="black",
                  font=("Microsoft YaHei", 10)).pack(fill=tk.X, padx=4,
                                                     pady=(0, 4))

        right = ttk.PanedWindow(pane, orient=tk.VERTICAL)
        pane.add(right, weight=1)

        art_fr = ttk.Frame(right)
        right.add(art_fr, weight=3)
        self.art_tree = ttk.Treeview(
            art_fr, columns=("time", "source", "tags", "title"),
            show="headings")
        for col, txt, w in (("time", "时间", 130), ("source", "来源", 100),
                            ("tags", "标签", 100), ("title", "标题", 700)):
            self.art_tree.heading(col, text=txt)
            self.art_tree.column(col, width=w,
                                 anchor="center" if col != "title" else "w")
        self.art_tree.tag_configure("unread", font=("Microsoft YaHei", 10,
                                                    "bold"))
        self.art_tree.tag_configure("read", foreground="#78909C",
                                    font=("Microsoft YaHei", 10))
        self.art_tree.tag_configure("alert", foreground="#C62828",
                                    font=("Microsoft YaHei", 10, "bold"))
        asb = ttk.Scrollbar(art_fr, orient=tk.VERTICAL,
                            command=self.art_tree.yview)
        self.art_tree.configure(yscrollcommand=asb.set)
        asb.pack(side=tk.RIGHT, fill=tk.Y)
        self.art_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.art_tree.bind("<<TreeviewSelect>>", self._on_article_select)

        read_fr = ttk.Frame(right)
        right.add(read_fr, weight=2)
        head = tk.Frame(read_fr, bg="#FAFAFA")
        head.pack(fill=tk.X)
        self.title_var = tk.StringVar(value="选中文章后显示正文")
        tk.Label(head, textvariable=self.title_var, bg="#FAFAFA",
                 fg="#0D47A1", font=("Microsoft YaHei", 12, "bold"),
                 wraplength=1100, justify="left").pack(
            side=tk.LEFT, padx=6, pady=4)
        tk.Button(head, text="🌐 打开原文", command=self._open_link,
                  bg="#FFFFFF", fg="black",
                  font=("Microsoft YaHei", 9)).pack(side=tk.RIGHT, padx=4)
        self.meta_var = tk.StringVar(value="")
        tk.Label(read_fr, textvariable=self.meta_var, bg="#FAFAFA",
                 fg="#546E7A", font=("Microsoft YaHei", 9),
                 anchor="w").pack(fill=tk.X, padx=6)
        body = tk.Frame(read_fr, bg="#FAFAFA")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 6))
        self.read_text = tk.Text(body, wrap="word",
                                 font=("Microsoft YaHei", 11), bg="#FFFFFF")
        rsb = ttk.Scrollbar(body, orient=tk.VERTICAL,
                            command=self.read_text.yview)
        self.read_text.configure(yscrollcommand=rsb.set)
        rsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.read_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.read_text.config(state="disabled")

    # ── 数据 ──
    def _keywords(self):
        conn = _db()
        row = conn.execute("SELECT value FROM settings WHERE key='keywords'"
                           ).fetchone()
        conn.close()
        return [k.strip() for k in (row["value"] if row else "").split(",")
                if k.strip()]

    def _load_sources(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        conn = _db()
        rows = conn.execute("""
            SELECT s.*, (SELECT COUNT(*) FROM articles a
                         WHERE a.source_id=s.id AND a.is_read=0) unread
            FROM sources s ORDER BY s.id""").fetchall()
        conn.close()
        self.src_tree.delete(*self.src_tree.get_children())
        for r in rows:
            self.src_tree.insert(
                "", "end", iid=str(r["id"]),
                values=(r["name"], f'{r["interval_min"]}m', r["unread"]))
        self.status_var.set(f"订阅源 {len(rows)} 个")

    def _load_articles(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        kw = self.search_var.get().strip()
        conn = _db()
        sql = ("SELECT * FROM articles WHERE 1=1")
        args = []
        if self.cur_source:
            sql += " AND source_id=?"
            args.append(self.cur_source)
        if kw:
            sql += (" AND (title LIKE ? OR summary LIKE ? OR tags LIKE ?"
                    " OR author LIKE ?)")
            like = f"%{kw}%"
            args += [like, like, like, like]
        sql += " ORDER BY published DESC, id DESC LIMIT 600"
        rows = conn.execute(sql, args).fetchall()
        conn.close()
        self.art_tree.delete(*self.art_tree.get_children())
        alerts = [k.lower() for k in self._keywords()]
        hit = 0
        for r in rows:
            text = f'{r["title"]} {r["summary"]} {r["tags"]}'.lower()
            matched = any(k in text for k in alerts)
            if matched:
                hit += 1
                tag = "alert"
            else:
                tag = "read" if r["is_read"] else "unread"
            self.art_tree.insert(
                "", "end", iid=str(r["id"]),
                values=(str(r["published"])[:16], r["source_name"],
                        r["tags"] or "", r["title"]), tags=(tag,))
        if hit:
            self.alert_var.set(f"🔔 命中关键词 {hit} 条")
        else:
            self.alert_var.set("")
        self.status_var.set(f"文章 {len(rows)} 条"
                            + (f" · 源: {self.cur_source}" if self.cur_source else ""))

    def _on_source_select(self, _e=None):
        sel = self.src_tree.selection()
        self.cur_source = int(sel[0]) if sel else None
        self._load_articles()

    def _show_all(self):
        self.cur_source = None
        try:
            self.src_tree.selection_remove(self.src_tree.selection())
        except Exception:
            pass
        self._load_articles()

    # ── 订阅源管理 ──
    def _add_source(self):
        dlg = tk.Toplevel(self.win)
        dlg.title("➕ 添加订阅源")
        dlg.geometry("620x300")
        dlg.transient(self.win)
        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill=tk.BOTH, expand=True)
        vals = {}
        for i, (key, label, default) in enumerate((
                ("name", "名称", ""),
                ("url", "RSS 地址", ""),
                ("itv", "刷新间隔(分钟)", "30"),
                ("cat", "分类", "财经"))):
            ttk.Label(frm, text=label, font=("Microsoft YaHei", 10)
                      ).grid(row=i, column=0, sticky="w", pady=4)
            var = tk.StringVar(value=default)
            ttk.Entry(frm, textvariable=var, width=52,
                      font=("Microsoft YaHei", 10)).grid(
                row=i, column=1, sticky="ew", pady=4)
            vals[key] = var
        frm.columnconfigure(1, weight=1)
        note = ("支持标准 RSS/Atom；微博/知乎/B站可用 RSSHub 生成地址，"
                "公众号可用 WeWeRSS 生成地址。")
        ttk.Label(frm, text=note, foreground="#546E7A",
                  wraplength=560).grid(row=4, column=0, columnspan=2,
                                       sticky="w", pady=(8, 2))

        def _generate_url():
            gen = tk.Toplevel(dlg)
            gen.title("🧩 生成订阅地址")
            gen.geometry("560x330")
            gen.transient(dlg)
            gf = ttk.Frame(gen, padding=12)
            gf.pack(fill=tk.BOTH, expand=True)
            kind_var = tk.StringVar(value="微博")
            base_var = tk.StringVar(value="http://127.0.0.1:1200")
            id_var = tk.StringVar()
            ttk.Label(gf, text="平台", font=("Microsoft YaHei", 10)
                      ).grid(row=0, column=0, sticky="w", pady=4)
            ttk.Combobox(gf, textvariable=kind_var, state="readonly",
                         values=("微博", "知乎", "B站", "公众号"),
                         width=18).grid(row=0, column=1, sticky="w")
            ttk.Label(gf, text="实例地址", font=("Microsoft YaHei", 10)
                      ).grid(row=1, column=0, sticky="w", pady=4)
            ttk.Entry(gf, textvariable=base_var, width=42).grid(
                row=1, column=1, sticky="ew", pady=4)
            ttk.Label(gf, text="用户/主页 ID", font=("Microsoft YaHei", 10)
                      ).grid(row=2, column=0, sticky="w", pady=4)
            ttk.Entry(gf, textvariable=id_var, width=42).grid(
                row=2, column=1, sticky="ew", pady=4)
            tip = tk.StringVar(value="微博/知乎/B站填用户ID；公众号填 WeWeRSS 的 feed ID")
            ttk.Label(gf, textvariable=tip, foreground="#546E7A",
                      wraplength=500).grid(row=3, column=0, columnspan=2,
                                           sticky="w", pady=6)
            gf.columnconfigure(1, weight=1)

            def _fill():
                base = base_var.get().strip().rstrip("/")
                uid = id_var.get().strip()
                if not base or not uid:
                    messagebox.showwarning("提示", "请填写实例地址和 ID",
                                           parent=gen)
                    return
                kind = kind_var.get()
                if kind == "微博":
                    url = f"{base}/weibo/user/{uid}"
                elif kind == "知乎":
                    url = f"{base}/zhihu/people/activities/{uid}"
                elif kind == "B站":
                    url = f"{base}/bilibili/user/video/{uid}"
                else:
                    url = f"{base}/feeds/{uid}.xml"
                vals["url"].set(url)
                if not vals["name"].get().strip():
                    vals["name"].set(f"{kind} {uid}")
                gen.destroy()
            ttk.Button(gf, text="填入地址", command=_fill).grid(
                row=4, column=1, sticky="e", pady=10)
            gen.grab_set()

        ttk.Button(frm, text="🧩 RSSHub/公众号 生成", command=_generate_url
                   ).grid(row=5, column=0, sticky="w", pady=10)

        def _ok():
            name = vals["name"].get().strip()
            url = vals["url"].get().strip()
            if not name or not url:
                messagebox.showwarning("提示", "名称和 RSS 地址不能为空",
                                       parent=dlg)
                return
            try:
                itv = max(5, int(vals["itv"].get().strip() or "30"))
            except Exception:
                itv = 30
            conn = _db()
            try:
                conn.execute(
                    "INSERT INTO sources(name,url,interval_min,category)"
                    " VALUES(?,?,?,?)",
                    (name, url, itv, vals["cat"].get().strip() or "财经"))
                conn.commit()
            except sqlite3.IntegrityError:
                messagebox.showwarning("提示", "该 RSS 地址已存在", parent=dlg)
                conn.close()
                return
            conn.close()
            dlg.destroy()
            self._load_sources()
            self._refresh_source_by_url(url)
        ttk.Button(frm, text="添加并刷新", command=_ok).grid(
            row=5, column=1, sticky="e", pady=10)
        dlg.grab_set()

    def _delete_source(self):
        sel = self.src_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在左侧选择订阅源", parent=self.win)
            return
        sid = int(sel[0])
        name = self.src_tree.item(sel[0], "values")[0]
        if not messagebox.askyesno("确认", f"删除订阅源「{name}」及其文章？",
                                   parent=self.win):
            return
        conn = _db()
        conn.execute("DELETE FROM articles WHERE source_id=?", (sid,))
        conn.execute("DELETE FROM sources WHERE id=?", (sid,))
        conn.commit()
        conn.close()
        self.cur_source = None
        self._load_sources()
        self._load_articles()

    # ── 刷新 ──
    def _refresh_all(self):
        if self.fetching:
            return
        conn = _db()
        sources = [dict(r) for r in conn.execute(
            "SELECT * FROM sources WHERE enabled=1").fetchall()]
        conn.close()
        if not sources:
            messagebox.showinfo("提示", "还没有订阅源", parent=self.win)
            return
        self._start_refresh(sources)

    def _refresh_source_by_url(self, url):
        conn = _db()
        row = conn.execute("SELECT * FROM sources WHERE url=?",
                           (url,)).fetchone()
        conn.close()
        if row:
            self._start_refresh([dict(row)])

    def _start_refresh(self, sources):
        if self.fetching:
            return
        self.fetching = True
        self.status_var.set(f"⏳ 刷新 {len(sources)} 个源...")
        threading.Thread(target=self._worker_refresh,
                         args=(sources,), daemon=True).start()

    def _worker_refresh(self, sources):
        total_new, errors = 0, []
        for s in sources:
            try:
                if s["url"].startswith("adapter://"):
                    entries = _fetch_adapter(s["url"])
                else:
                    entries = _fetch_feed(s["url"])
                new = self._store_entries(s, entries)
                total_new += new
                conn = _db()
                conn.execute(
                    "UPDATE sources SET last_fetch=?, last_status=? WHERE id=?",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     f"✅ {len(entries)}条/新增{new}", s["id"]))
                conn.commit()
                conn.close()
            except Exception as e:
                errors.append(f'{s["name"]}: {str(e)[:60]}')
                try:
                    conn = _db()
                    conn.execute(
                        "UPDATE sources SET last_fetch=?, last_status=? "
                        "WHERE id=?",
                        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         f"❌ {str(e)[:80]}", s["id"]))
                    conn.commit()
                    conn.close()
                except Exception:
                    pass
        try:
            self.win.after(0, lambda: self._after_refresh(total_new, errors))
        except Exception:
            pass

    def _store_entries(self, source, entries) -> int:
        conn = _db()
        new = 0
        for e in entries:
            # 适配器返回普通 dict；feedparser 的 FeedParserDict 是 dict 子类，
            # 需按原逻辑走属性解析，避免 published 原样入库。
            if type(e) is dict:
                link = str(e.get("link") or "").strip()
                title = str(e.get("title") or "").strip()
                summary_html = str(e.get("summary") or "")
                content_html = str(e.get("content") or summary_html)
                published = str(e.get("published") or "")
                author = str(e.get("author") or source["name"])
                tags = str(e.get("tags") or "")
            else:
                link = str(getattr(e, "link", "") or "").strip()
                title = _strip_html(
                    str(getattr(e, "title", "") or "")).strip()
                summary_html = str(getattr(e, "summary", "") or "")
                content_html = summary_html
                if getattr(e, "content", None):
                    try:
                        content_html = e.content[0].value
                    except Exception:
                        pass
                published = _parse_time(e)
                author = str(getattr(e, "author", "") or source["name"])
                tags = ""
            if not link or not title:
                continue
            summary = _summarize(_strip_html(summary_html))
            content = _strip_html(content_html)
            auto = _auto_tags(title + " " + summary)
            if tags:
                merged = list(dict.fromkeys(
                    [t for t in tags.split(",") if t.strip()]
                    + [t for t in auto.split(",") if t.strip()]))
                tags = ",".join(merged[:5])
            else:
                tags = auto
            cur = conn.execute(
                "INSERT OR IGNORE INTO articles(source_id,source_name,title,"
                "link,author,published,summary,content,tags,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (source["id"], source["name"], title, link, author,
                 published, summary, content, tags,
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            if cur.rowcount:
                new += 1
        conn.commit()
        conn.close()
        return new

    def _after_refresh(self, total_new, errors):
        self.fetching = False
        if errors:
            self.status_var.set(f"✅ 新增 {total_new} 条 · ⚠️ {len(errors)} 个源失败")
            print("[RSS] 刷新失败:", errors, flush=True)
        else:
            self.status_var.set(f"✅ 刷新完成 · 新增 {total_new} 条")
        self._load_sources()
        self._load_articles()

    # ── 阅读 ──
    def _on_article_select(self, _e=None):
        sel = self.art_tree.selection()
        if not sel:
            return
        aid = int(sel[0])
        conn = _db()
        row = conn.execute("SELECT * FROM articles WHERE id=?",
                           (aid,)).fetchone()
        conn.execute("UPDATE articles SET is_read=1 WHERE id=?", (aid,))
        conn.commit()
        conn.close()
        if row is None:
            return
        self.cur_link = row["link"]
        self.title_var.set(row["title"])
        self.meta_var.set(
            f'{row["source_name"]} · {row["author"]} · '
            f'{row["published"]} · 标签: {row["tags"] or "无"}')
        self._set_read_text(row["content"] or row["summary"] or
                            "（正文为空，点击右上角打开原文）")
        try:
            tags = list(self.art_tree.item(sel[0], "tags"))
            if "alert" not in tags:
                self.art_tree.item(sel[0], tags=("read",))
        except Exception:
            pass
        # 正文过短时后台抓全文
        if len((row["content"] or "")) < 200 and row["link"]:
            self._set_read_text("⏳ 正在抓取全文...")
            threading.Thread(target=self._fetch_full_worker,
                             args=(aid, row["link"]), daemon=True).start()

    def _fetch_full_worker(self, aid, link):
        try:
            text = _fetch_full_text(link)
            conn = _db()
            conn.execute("UPDATE articles SET content=? WHERE id=?",
                         (text, aid))
            conn.commit()
            conn.close()
            try:
                self.win.after(
                    0, lambda: self._on_full_text_ready(aid, text))
            except Exception:
                pass
        except Exception as e:
            _msg = str(e)
            try:
                self.win.after(
                    0, lambda m=_msg: self._set_read_text(
                        f"⚠️ 全文抓取失败: {m}"))
            except Exception:
                pass

    def _on_full_text_ready(self, aid, text):
        sel = self.art_tree.selection()
        if sel and int(sel[0]) == aid:
            self._set_read_text(text)

    def _set_read_text(self, text):
        self.read_text.config(state="normal")
        self.read_text.delete("1.0", tk.END)
        self.read_text.insert("1.0", text or "")
        self.read_text.config(state="disabled")
        self.read_text.yview_moveto(0)

    def _open_link(self):
        link = getattr(self, "cur_link", "")
        if link:
            import webbrowser
            webbrowser.open(link)

    # ── 关键词 / 定时 / 帮助 ──
    def _edit_keywords(self):
        cur = ",".join(self._keywords())
        val = simpledialog.askstring(
            "⚙️ 关键词预警", "多个关键词用英文逗号分隔：",
            initialvalue=cur, parent=self.win)
        if val is None:
            return
        conn = _db()
        conn.execute("INSERT OR REPLACE INTO settings(key,value)"
                     " VALUES('keywords',?)", (val.strip(),))
        conn.commit()
        conn.close()
        self._load_articles()
        self.status_var.set("✅ 关键词已更新")

    def _schedule_auto(self):
        try:
            self.auto_job = self.win.after(60000, self._auto_tick)
        except Exception:
            self.auto_job = None

    def _auto_tick(self):
        try:
            if not self.win.winfo_exists():
                return
            if self.auto_var.get() and not self.fetching:
                now = datetime.now()
                conn = _db()
                rows = conn.execute(
                    "SELECT * FROM sources WHERE enabled=1").fetchall()
                conn.close()
                due = []
                for r in rows:
                    try:
                        last = datetime.strptime(
                            r["last_fetch"], "%Y-%m-%d %H:%M:%S")
                    except Exception:
                        last = datetime(2000, 1, 1)
                    if now - last >= timedelta(
                            minutes=max(5, int(r["interval_min"] or 30))):
                        due.append(dict(r))
                if due:
                    self._start_refresh(due)
        except Exception:
            pass
        finally:
            self._schedule_auto()

    def _help(self):
        dlg = tk.Toplevel(self.win)
        dlg.title("❓ RSS 订阅说明")
        dlg.geometry("860x560")
        txt = tk.Text(dlg, wrap="word", font=("Microsoft YaHei", 12),
                      padx=12, pady=12)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", (
            "📡 RSS 订阅中心使用说明\n\n"
            "0) 内置源（首次打开自动导入）：\n"
            "   · 东方财富要闻/股票、雪球热帖、华尔街日报市场；\n"
            "   · 同花顺 7×24、财联社电报、韭研公社热文（内置适配器）；\n"
            "   · 猫笔刀公众号（anyfeeder 镜像）。\n"
            "   · 简放公众号默认停用：需自建 WeWeRSS 或 RSSHub 生成\n"
            "     地址，点「➕ 订阅源」粘贴后启用即可。\n\n"
            "1) 添加订阅源：粘贴标准 RSS/Atom 地址即可。\n"
            "   · 新闻网站：一般站点的 /rss、/feed 路径；\n"
            "   · 微博/知乎/B站：用 RSSHub 将主页转成 RSS 地址；\n"
            "   · 微信公众号：用 WeWeRSS 生成 RSS 地址。\n\n"
            "2) 刷新：每个源可设置独立间隔；点「刷新全部」立即拉取，\n"
            "   「⏱ 自动刷新」开启后按各源间隔在后台检查。\n\n"
            "3) 去重：按文章链接唯一去重，重复文章不会入库。\n\n"
            "4) 阅读：双击/选中文章右侧显示正文；若源只给摘要，\n"
            "   会自动抓取原网页正文并去掉广告、导航。\n\n"
            "5) 关键词预警：右上角「⚙️ 关键词」设置，逗号分隔；\n"
            "   命中文章会标红并显示命中条数。\n\n"
            "6) 标签：按内置行业关键词规则自动打标签；\n"
            "   摘要为正文前 120 字提炼。\n\n"
            "7) 数据位置：data/rss_subscribe.db，全部本地存储。\n"))
        txt.config(state="disabled")

    def _close(self):
        try:
            if self.auto_job:
                self.win.after_cancel(self.auto_job)
        except Exception:
            pass
        try:
            _INSTANCE["win"] = None
        except Exception:
            pass
        self.win.destroy()