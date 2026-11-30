"""🔎 家教信息搜索 — B站/抖音视频 + 百度/必应 + 教辅网站 + AI 总结

参考「信息聚合」弹窗框架:
  - 顶部关键字搜索 + 多平台一键跳转
  - 结果列表 (双击/单击打开网页或视频)
  - AI 对结果做知识点总结 + 学习建议
"""
from __future__ import annotations

import json
import re
import ssl
import threading
import tkinter as tk
import urllib.parse
import urllib.request
import webbrowser
from tkinter import messagebox, ttk

# macOS 自签名证书兼容 (与 exam_ai 保持一致)
_SSL_CTX = ssl.create_default_context()
try:
    _SSL_CTX.check_hostname = False
    _SSL_CTX.verify_mode = ssl.CERT_NONE
except Exception:
    pass

try:
    from ui.exam_ai import call_deepseek
except Exception:  # pragma: no cover
    call_deepseek = None

# 👤 登录后的搜索/浏览记录 (未登录自动忽略)
try:
    from ui import tutor_account as _acct
except Exception:  # pragma: no cover
    _acct = None

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# (按钮名, 类型, 搜索页模板) — 一键跳转永远可用
PLATFORM_LINKS = [
    ("📺 B站视频", "video", "https://search.bilibili.com/video?keyword={kw}"),
    ("🎵 抖音视频", "video", "https://www.douyin.com/search/{kw}?type=general"),
    ("📕 小红书", "web", "https://www.xiaohongshu.com/search_result?keyword={kw}&type=51"),
    ("🔍 百度", "web", "https://www.baidu.com/s?wd={kw}"),
    ("🔍 必应", "web", "https://cn.bing.com/search?q={kw}"),
    ("💬 知乎", "web", "https://www.zhihu.com/search?type=content&q={kw}"),
    ("📚 学科网", "edu", "https://www.zxxk.com/search?searchKey={kw}"),
    ("📚 菁优网", "edu", "https://www.jyeoo.com/search?q={kw}"),
    ("📚 百度文库", "edu", "https://wenku.baidu.com/search?word={kw}"),
]


def _http_get(url: str, timeout: int = 12, referer: str = "") -> str:
    headers = {"User-Agent": _UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
        raw = resp.read()
    for enc in ("utf-8", "gbk", "gb18030"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "ignore")


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    return (text.replace("&quot;", '"').replace("&amp;", "&").replace("&nbsp;", " ")
            .replace("&#39;", "'").strip())


# ─────────────────────────────────────────────
# 实际抓取: B站(官方搜索接口) + 必应(网页)
# ─────────────────────────────────────────────
def _search_bilibili(keyword: str, limit: int = 10) -> list:
    url = ("https://api.bilibili.com/x/web-interface/search/type?search_type=video&page=1&keyword="
           + urllib.parse.quote(keyword))
    data = json.loads(_http_get(url, referer="https://www.bilibili.com/"))
    if data.get("code") != 0:
        return []
    rows = []
    for it in (data.get("data") or {}).get("result") or []:
        bvid = it.get("bvid") or ""
        if not bvid:
            continue
        rows.append({
            "source": "B站", "kind": "视频",
            "title": _clean(it.get("title", "")),
            "desc": f"UP主 {it.get('author', '?')} · 播放 {it.get('play', '?')}",
            "link": f"https://www.bilibili.com/video/{bvid}",
        })
        if len(rows) >= limit:
            break
    return rows


def _search_bing(keyword: str, limit: int = 10) -> list:
    html = _http_get("https://cn.bing.com/search?q=" + urllib.parse.quote(keyword))
    rows = []
    for block in re.findall(r'<li class="b_algo".*?</li>', html, re.S):
        m = re.search(r'<h2[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        link, title = m.group(1), _clean(m.group(2))
        if not link.startswith("http") or not title:
            continue
        pm = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        rows.append({
            "source": "必应", "kind": "网页", "title": title,
            "desc": _clean(pm.group(1))[:120] if pm else "", "link": link,
        })
        if len(rows) >= limit:
            break
    return rows


def _build_panel(parent, initial_keyword: str = ""):
    """构建信息搜索面板 (Tab 页与弹窗共用)"""
    bg = "#FFF8F0"
    pink = "#FFD6E8"; pink_dark = "#FF6B9D"
    sky = "#A8D8EA"; sky_dark = "#4EA8DE"
    mint = "#C8F0DB"; mint_dark = "#3DBA78"
    sun = "#FFE492"; sun_dark = "#FFB703"
    lavender = "#E0D4F5"; lavender_dark = "#9B7ED8"
    white = "#FFFFFF"; text_c = "#2C3E50"; text_light = "#7F8C8D"

    frame = tk.Frame(parent, bg=bg)
    frame.pack(fill=tk.BOTH, expand=True)

    state = {"rows": []}

    # ── 顶部: 关键字 + 搜索 + AI总结 ──
    top = tk.Frame(frame, bg=bg); top.pack(fill=tk.X, padx=14, pady=(10, 4))
    tk.Label(top, text="🔤 搜索关键词:", bg=bg, fg=text_c,
             font=("Microsoft YaHei", 20, "bold")).pack(side=tk.LEFT)
    kw_var = tk.StringVar(value=initial_keyword or "小学英语 介词 讲解")
    kw_entry = tk.Entry(top, textvariable=kw_var, width=26,
                        font=("Microsoft YaHei", 20))
    kw_entry.pack(side=tk.LEFT, padx=8)

    search_btn = tk.Button(top, text="🔍 搜索", font=("Microsoft YaHei", 20, "bold"),
                           bg=sky, fg="white", relief="flat", padx=16, pady=4,
                           cursor="hand2", activebackground=sky_dark, activeforeground="white")
    search_btn.pack(side=tk.LEFT, padx=6)

    ai_btn = tk.Button(top, text="🤖 AI 总结", font=("Microsoft YaHei", 20, "bold"),
                       bg=lavender, fg=lavender_dark, relief="flat", padx=16, pady=4,
                       cursor="hand2", state="disabled",
                       activebackground="#CDBBEF", activeforeground=lavender_dark)
    ai_btn.pack(side=tk.LEFT, padx=6)

    open_all_btn = tk.Button(top, text="🌐 打开全部搜索页", font=("Microsoft YaHei", 18),
                             bg=white, fg=text_c, relief="flat", padx=12, pady=4,
                             cursor="hand2")
    open_all_btn.pack(side=tk.LEFT, padx=6)

    status_lbl = tk.Label(top, text="输入关键词 → 🔍搜索 (B站视频 + 必应网页)", bg=bg,
                          fg=text_light, font=("Microsoft YaHei", 16))
    status_lbl.pack(side=tk.LEFT, padx=10)

    # ── 平台一键跳转 ──
    plat = tk.LabelFrame(frame, text="🎯 平台直达 (点开即在浏览器搜索)", bg=bg,
                         font=("Microsoft YaHei", 18, "bold"), fg=sky_dark)
    plat.pack(fill=tk.X, padx=14, pady=6)
    plat_row = tk.Frame(plat, bg=bg); plat_row.pack(fill=tk.X, padx=8, pady=6)
    for _name, _kind, _tpl in PLATFORM_LINKS:
        _bgc = pink if _kind == "video" else (sun if _kind == "edu" else white)
        _fgc = pink_dark if _kind == "video" else ("#8B6914" if _kind == "edu" else text_c)
        tk.Button(plat_row, text=_name, font=("Microsoft YaHei", 17, "bold"),
                  bg=_bgc, fg=_fgc, relief="flat", padx=12, pady=3, cursor="hand2",
                  command=lambda t=_tpl: _open_platform(t)).pack(side=tk.LEFT, padx=4, pady=2)

    # ── 结果列表 ──
    res_box = tk.LabelFrame(frame, text="📋 搜索结果 (双击打开网页 / 视频)", bg=bg,
                            font=("Microsoft YaHei", 18, "bold"), fg=pink_dark)
    res_box.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)

    try:
        style = ttk.Style()
        style.configure("TutorInfo.Treeview", font=("Microsoft YaHei", 16), rowheight=36)
        style.configure("TutorInfo.Treeview.Heading", font=("Microsoft YaHei", 16, "bold"))
        _style_name = "TutorInfo.Treeview"
    except Exception:
        _style_name = "Treeview"

    cols = ("source", "kind", "title", "desc")
    tv = ttk.Treeview(res_box, columns=cols, show="headings",
                      style=_style_name, height=12)
    for _c, _t, _w in [("source", "来源", 100), ("kind", "类型", 80),
                       ("title", "标题", 420), ("desc", "简介", 380)]:
        tv.heading(_c, text=_t)
        tv.column(_c, width=_w, anchor="w")
    tv.tag_configure("video", foreground="#C2185B")
    tv.tag_configure("web", foreground="#1565C0")
    vsb = ttk.Scrollbar(res_box, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=vsb.set)
    tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=6)
    vsb.pack(side=tk.RIGHT, fill=tk.Y, pady=6)

    # ── AI 总结区 ──
    ai_box = tk.LabelFrame(frame, text="🤖 AI 学习总结 (知识点梳理 + 推荐 + 练习建议)", bg=bg,
                           font=("Microsoft YaHei", 18, "bold"), fg=mint_dark)
    ai_box.pack(fill=tk.BOTH, expand=False, padx=14, pady=(0, 10))
    ai_txt = tk.Text(ai_box, height=9, font=("Microsoft YaHei", 18), bg=white,
                     fg=text_c, relief="flat", wrap="word", padx=12, pady=8)
    ai_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    ai_txt.insert("1.0", "👉 点 🔍搜索 拿到结果后, 再点 🤖 AI 总结: 自动梳理知识点、推荐看哪个视频/网页、给出练习建议")

    # ── 逻辑 ──
    def _open_platform(tpl):
        kw = kw_var.get().strip()
        if not kw:
            messagebox.showinfo("提示", "请先输入搜索关键词")
            return
        webbrowser.open(tpl.format(kw=urllib.parse.quote(kw)))

    def _open_link(link, title=""):
        if link:
            if _acct:
                _acct.record_view(title, link)
            webbrowser.open(link)

    def _fill(rows):
        tv.delete(*tv.get_children())
        state["rows"] = rows
        for r in rows:
            tv.insert("", "end", values=(r["source"], r["kind"], r["title"], r["desc"]),
                      tags=("video",) if r["kind"] == "视频" else ("web",))
        ai_btn.config(state="normal" if rows else "disabled")

    def _do_search():
        kw = kw_var.get().strip()
        if not kw:
            messagebox.showinfo("提示", "请先输入搜索关键词")
            return
        search_btn.config(state="disabled", text="⏳ 搜索中...")
        status_lbl.config(text="正在搜索 B站 + 必应 ...")
        _fill([])

        def _worker():
            rows, errs = [], []
            for fn, label in ((_search_bilibili, "B站"), (_search_bing, "必应")):
                try:
                    rows.extend(fn(kw))
                    status_lbl.after(0, lambda l=label: status_lbl.config(
                        text=f"✅ {l} 完成, 继续..."))
                except Exception as e:
                    errs.append(f"{label}:{str(e)[:40]}")

            def _back():
                search_btn.config(state="normal", text="🔍 搜索")
                _fill(rows)
                if _acct:
                    _acct.record_search(kw, len(rows))
                if rows:
                    status_lbl.config(text=f"✅ 共 {len(rows)} 条结果 · 双击打开 · 可点 AI 总结")
                else:
                    status_lbl.config(text="⚠️ 未取到结果, 请点上方平台按钮直接搜索")
            frame.after(0, _back)

        threading.Thread(target=_worker, daemon=True).start()

    def _do_ai_summary():
        rows = state["rows"][:15]
        if not rows:
            messagebox.showinfo("提示", "请先搜索")
            return
        if call_deepseek is None:
            messagebox.showwarning("AI 未配置", "未找到 AI 模块 (ui.exam_ai)")
            return
        kw = kw_var.get().strip()
        ai_btn.config(state="disabled", text="⏳ 总结中...")
        ai_txt.delete("1.0", "end")
        ai_txt.insert("1.0", "🤖 AI 正在阅读搜索结果并总结...")
        lines = [f"{i}. [{r['source']}] {r['title']} | {r['desc']}" for i, r in enumerate(rows, 1)]

        def _worker():
            txt = call_deepseek(
                system_prompt="你是上海小学教研老师, 擅长把网络资料提炼成孩子能用的学习要点, 语言简洁。",
                user_prompt=f"""家长搜索了「{kw}」, 下面是搜到的资料:
{chr(10).join(lines)}

请输出 (简洁, 适合家长/小学生):
1. 📌 核心知识点 (3-5 条, 每条一句话)
2. 🎬 推荐优先看的资料 (从上面挑 0-3 个, 说明理由; 用序号对应)
3. ✍️ 练习建议 (3 条可执行)
4. ⚠️ 易错提醒 (1-2 条)
不要编造上面没有的资料。""",
                temperature=0.4, max_tokens=1500)

            def _back():
                ai_btn.config(state="normal", text="🤖 AI 总结")
                ai_txt.delete("1.0", "end")
                ai_txt.insert("1.0", txt or "❌ AI 总结失败 (检查 API Key 配置)")
            frame.after(0, _back)

        threading.Thread(target=_worker, daemon=True).start()

    tv.bind("<Double-1>", lambda e: _open_selected())
    tv.bind("<Return>", lambda e: _open_selected())

    def _open_selected():
        sel = tv.selection()
        if not sel:
            return
        idx = tv.index(sel[0])
        if 0 <= idx < len(state["rows"]):
            _open_link(state["rows"][idx]["link"], state["rows"][idx]["title"])

    search_btn.config(command=_do_search)
    ai_btn.config(command=_do_ai_summary)
    open_all_btn.config(command=lambda: [_open_platform(t) for _n, _k, t in PLATFORM_LINKS])
    kw_entry.bind("<Return>", lambda e: _do_search())

    frame._run_search = _do_search
    return frame


def build_info_search_tab(parent):
    """在家教辅导 Notebook 中构建「🔎 信息搜索」页"""
    return _build_panel(parent)


def open_info_search_popup(master, keyword: str = "", title: str = ""):
    """按知识点弹出搜索窗口 (自动以该知识点搜索)"""
    win = tk.Toplevel(master)
    win.title(title or f"🔎 信息搜索 — {keyword}")
    win.geometry("1120x840")
    win.configure(bg="#FFF8F0")
    panel = _build_panel(win, initial_keyword=keyword)
    if keyword:
        win.after(250, panel._run_search)
    return win
