# -*- coding: utf-8 -*-
"""
📱 大V微信 Tab — 游资/价投大V文章管理 + AI Skill 提取 + 思维分析

布局:
  顶栏: 🔍搜索 + 名称/微信号/URL 输入 + 🚀爬 + ➕新增 + 🗑️删
  → PanedWindow(horizontal)
    左: 大V列表 Treeview (名称/分类/文章数/Skill状态)
    右: Notebook 3 子 Tab (📄文章 | 🧠Skill | 🎯思维分析)

数据持久化: SQLite 3 张表 (wechat_vv_authors / wechat_vv_articles / wechat_vv_skills)
"""
import json
import os
import re
import sqlite3 as _sql3
import threading
import tkinter as tk
import tkinter.ttk as ttk
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox

from data.db import DB_PATH, ensure_wechat_vv_tables

# ── 📦 内置种子大V — 游资方向 ──
_SEED_AUTHORS = [
    {"name": "赵老哥", "wechat_id": "zhaolaoge", "url": "", "category": "游资", "note": "八年一万倍 · 低吸流派"},
    {"name": "炒股养家", "wechat_id": "chaogu_yangjia", "url": "", "category": "游资", "note": "情绪周期 · 一字板战法"},
    {"name": "小鳄鱼", "wechat_id": "xiaoeyu", "url": "", "category": "游资", "note": "新生代游资 · 龙头接力"},
    {"name": "炒股的智慧", "wechat_id": "chaogudezhihui", "url": "", "category": "价投", "note": "价投理念 · 长文深度"},
    {"name": "作手新一", "wechat_id": "zuoshouxinyi", "url": "", "category": "游资", "note": "作手回忆录新篇"},
    {"name": "章盟主", "wechat_id": "zhangmengzhu", "url": "", "category": "游资", "note": "老牌游资 · 板上见"},
    {"name": "桑田路", "wechat_id": "sangtianlu", "url": "", "category": "游资", "note": "宁波桑田路席位"},
    {"name": "小散日记", "wechat_id": "xiaoshanriji", "url": "", "category": "散户", "note": "实战复盘 · 小散视角"},
]

# ── 📰 种子文章 — 每个大V给 2-3 篇占位 ──
_SEED_ARTICLES = {
    "赵老哥": [
        ("八年一万倍的心路历程", "赵老哥回顾从10万到1亿的核心转变：理解力 × 执行力 × 仓位管理的平衡。最关键的节点是2015年股灾中的冷静应对，以及之后确立的'只做龙头、只做情绪'原则。", "", "2025-10-15"),
        ("低吸战法三要素", "好的低吸点位需要三个确认：大盘环境不破位、板块龙头不跌停、个股量能缩到位。赵老哥强调左侧低吸是最难也最有爆发力的手法。", "", "2025-09-28"),
    ],
    "炒股养家": [
        ("情绪周期完整版 (2025更新)", "情绪周期7个阶段：试错期→确认期→高潮期→分歧期→退潮期→冰点期→重生期。每个阶段的操作策略完全不同，炒股养家强调不预测、只跟随。", "", "2025-11-01"),
        ("一字板买入法详解", "一字板代表最强确定性，买入需要排队技巧和板块共振确认。养家的核心：只买市场辨识度最高的那个。", "", "2025-10-20"),
    ],
    "小鳄鱼": [
        ("龙头接力的核心是什么", "小鳄鱼认为龙头接力不是最高收益的策略，但风险收益比最好。关键：分时回踩不破均价线 + 板块助攻跟上 + 大盘不配合则立刻撤。", "", "2025-10-30"),
        ("弱转强的识别与应对", "前一日涨停失败或炸板，次日高开3%以上且分时快速回封，就是弱转强。这种票往往是新周期龙头的种子。", "", "2025-10-18"),
    ],
    "炒股的智慧": [
        ("为什么90%的散户最终亏损", "炒股的智慧从概率思维出发：手续费磨损、信息不对称、情绪干扰三个因素叠加，使散户天然处于劣势。破局之道：建立系统 + 控制回撤 + 纪律执行。", "", "2025-10-25"),
    ],
    "作手新一": [
        ("作手回忆录新篇 第3章", "作手新一继续分享交易中的认知升级：从看盘到看周期，从看个股到看板块，从看板块到看宏观。三层思维的转换是质的飞跃。", "", "2025-11-05"),
        ("为什么我总在大涨前卖飞", "核心原因是没有建立仓位递增机制。正确做法：小仓试探 → 确认后加仓 → 高潮期重仓 → 分歧期减仓。", "", "2025-10-12"),
    ],
    "章盟主": [
        ("板上见 — 20年游资感悟", "章盟主总结20年游资生涯，核心感悟：1) 市场永远是对的 2) 控制回撤比盈利重要 3) 龙头是市场选出来的，不是你封出来的。", "", "2025-10-08"),
    ],
    "桑田路": [
        ("宁波桑田路的盘前思考", "桑田路席位代表的是快进快出的短线风格，盘前重点看：隔夜美股、期货夜盘、A50期指、龙虎榜数据、公告利好。", "", "2025-11-03"),
    ],
    "小散日记": [
        ("散户如何建立自己的交易系统", "从胜率、赔率、频率三个维度出发，建立适合自己的系统。最重要的是：先写下来，再去执行，然后复盘迭代。", "", "2025-10-28"),
    ],
}


def _get_conn():
    return _sql3.connect(DB_PATH)


def _seed_if_empty():
    """首次运行时注入种子大V + 种子文章"""
    ensure_wechat_vv_tables()
    conn = _get_conn(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM wechat_vv_authors")
    n = cur.fetchone()[0]
    if n == 0:
        print(f"[📱大V微信] 首次启动, 注入 {len(_SEED_AUTHORS)} 个种子大V...")
        for a in _SEED_AUTHORS:
            cur.execute(
                "INSERT INTO wechat_vv_authors (name, wechat_id, url, category, note, skill_status) VALUES (?, ?, ?, ?, ?, 'none')",
                (a["name"], a["wechat_id"], a["url"], a["category"], a["note"])
            )
            aid = cur.lastrowid
            arts = _SEED_ARTICLES.get(a["name"], [])
            for title, content, url, pt in arts:
                cur.execute(
                    "INSERT INTO wechat_vv_articles (author_id, title, content, url, publish_time) VALUES (?, ?, ?, ?, ?)",
                    (aid, title, content, url, pt)
                )
            cur.execute("UPDATE wechat_vv_authors SET article_count=? WHERE id=?", (len(arts), aid))
        conn.commit()
    conn.close()


# ═══════════════════════════════════════════════════════════════
#  🕷️ 爬取模块 — MVP: 手动 URL + BeautifulSoup + 搜狗微信搜索
# ═══════════════════════════════════════════════════════════════

def _try_crawl_mp_wechat(url: str) -> dict:
    """尝试爬取 mp.weixin.qq.com 文章 — 成功返回 {title, content, publish_time} 失败返回 {}"""
    try:
        import requests as _req
        from bs4 import BeautifulSoup as _BS
        hdrs = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        r = _req.get(url, headers=hdrs, timeout=15)
        if r.status_code != 200:
            return {}
        soup = _BS(r.text, "html.parser")
        title_el = soup.find("h1", id="activity-name")
        title = title_el.get_text(strip=True) if title_el else ""
        content_el = soup.find("div", id="js_content")
        content = content_el.get_text("\n", strip=True)[:8000] if content_el else ""
        time_el = soup.find("em", id="publish_time") or soup.find("span", class_="rich_media_meta_nickname")
        publish_time = time_el.get_text(strip=True) if time_el else ""
        return {"title": title, "content": content, "publish_time": publish_time}
    except Exception as e:
        print(f"[📱爬取] 失败: {e}")
        return {}


def _manual_add_article(author_id: int, title: str, content: str, url: str = "", publish_time: str = ""):
    """手动/爬取 添加文章"""
    if not title.strip():
        return False
    conn = _get_conn(); cur = conn.cursor()
    cur.execute(
        "INSERT INTO wechat_vv_articles (author_id, title, content, url, publish_time) VALUES (?, ?, ?, ?, ?)",
        (author_id, title.strip(), (content or "").strip(), url.strip(), publish_time.strip() or datetime.now().strftime("%Y-%m-%d"))
    )
    cur.execute("UPDATE wechat_vv_authors SET article_count = (SELECT COUNT(*) FROM wechat_vv_articles WHERE author_id=?) WHERE id=?",
                (author_id, author_id))
    conn.commit(); conn.close()
    return True


# ═══════════════════════════════════════════════════════════════
#  📥 文档读取 / 📤 Word、PDF 导出
# ═══════════════════════════════════════════════════════════════

_DOC_EXTS = (".docx", ".doc", ".pdf", ".txt", ".md", ".markdown")


def _read_docx_text(path: str) -> str:
    from docx import Document
    doc = Document(path)
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for tb in doc.tables:  # 表格按行拼接，避免丢内容
        for row in tb.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pdf_text(path: str) -> str:
    from pypdf import PdfReader
    reader = PdfReader(path)
    parts = []
    for pg in reader.pages:
        try:
            parts.append(pg.extract_text() or "")
        except Exception:
            continue
    return "\n".join(parts)


def _read_plain_text(path: str) -> str:
    for enc in ("utf-8", "gb18030", "utf-16"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except Exception:
            continue
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def read_document(path: str) -> str:
    """读取 Word / PDF / TXT / MD 为纯文本。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return _read_docx_text(path)
    if ext == ".pdf":
        return _read_pdf_text(path)
    if ext in (".txt", ".md", ".markdown"):
        return _read_plain_text(path)
    if ext == ".doc":
        import subprocess
        r = subprocess.run(["textutil", "-convert", "txt", "-stdout", path],
                           capture_output=True, timeout=60)
        if r.returncode == 0:
            return r.stdout.decode("utf-8", "ignore")
        raise RuntimeError("无法读取 .doc，请先另存为 .docx")
    raise RuntimeError(f"不支持的格式: {ext or '未知'}")


def guess_doc_title(path: str, text: str) -> str:
    """标题优先取文件名，过短/无意义时回退到正文首行。"""
    base = os.path.splitext(os.path.basename(path))[0].strip()
    generic = ("文档", "未命名", "untitled", "新建", "草稿")
    if len(base) >= 5 and not any(base.lower().startswith(g) for g in generic):
        return base[:120]
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if 4 <= len(ln) <= 60:
            return ln
    return base or "未命名文档"


def export_rows_to_docx(path: str, author: str, rows) -> int:
    """rows: [(title, content, publish_time), ...] → 单个 Word 文件。"""
    from docx import Document
    from docx.shared import Pt
    doc = Document()
    style = doc.styles["Normal"]
    style.font.size = Pt(11)
    for idx, (title, content, pt) in enumerate(rows):
        doc.add_heading(title or "未命名文章", level=1)
        meta = doc.add_paragraph(f"{author} · {pt or ''}")
        meta.runs[0].italic = True
        for para in (content or "").splitlines():
            para = para.strip()
            if para:
                doc.add_paragraph(para)
        if idx < len(rows) - 1:
            doc.add_page_break()
    doc.save(path)
    return len(rows)


def export_rows_to_pdf(path: str, author: str, rows) -> int:
    """rows: [(title, content, publish_time), ...] → 单个 PDF 文件（中文字体）。"""
    from xml.sax.saxutils import escape
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import (PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer)
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    title_style = ParagraphStyle("vv_title", fontName="STSong-Light",
                                 fontSize=17, leading=24, spaceAfter=4,
                                 alignment=TA_LEFT)
    meta_style = ParagraphStyle("vv_meta", fontName="STSong-Light",
                                fontSize=9, leading=14,
                                textColor="#666666", spaceAfter=8)
    body_style = ParagraphStyle("vv_body", fontName="STSong-Light",
                                fontSize=11, leading=19, spaceAfter=5)
    story = []
    for idx, (title, content, pt) in enumerate(rows):
        story.append(Paragraph(escape(title or "未命名文章"), title_style))
        story.append(Paragraph(escape(f"{author} · {pt or ''}"), meta_style))
        story.append(Spacer(1, 4))
        for para in (content or "").splitlines():
            para = para.strip()
            if para:
                story.append(Paragraph(escape(para), body_style))
        if idx < len(rows) - 1:
            story.append(PageBreak())
    SimpleDocTemplate(path, pagesize=A4, leftMargin=18 * mm,
                      rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm).build(story)
    return len(rows)


# ═══════════════════════════════════════════════════════════════
#  🤖 AI Skill 提取
# ═══════════════════════════════════════════════════════════════

def _call_ai_safe_vv(prompt: str, system: str = "", max_tokens: int = 2000) -> str:
    """AI 调用 — 复用 speculator_watch._robust_ai_call"""
    try:
        from ui.speculator_watch import _robust_ai_call
        r = _robust_ai_call(prompt, system_prompt=system, max_tokens=max_tokens)
        if r and isinstance(r, str) and len(r.strip()) > 10:
            return r
    except Exception as e:
        print(f"[📱AI] robust call 失败: {e}")
    # fallback: 简单 HTTP
    try:
        import requests as _req, json as _j, os as _os
        cfg = _os.path.join(_os.path.dirname(__file__), "..", "config", "ai_config.json")
        cfg = _os.path.abspath(cfg)
        if _os.path.exists(cfg):
            with open(cfg) as _f:
                ai_cfg = _j.load(_f)
            for pname in ["deepseek", "doubao"]:
                p = ai_cfg.get("providers", {}).get(pname)
                if not p: continue
                ak = (p.get("api_key") or "").strip()
                bu = p.get("base_url", "")
                md = p.get("model", "")
                _is_proxy = "8787" in bu
                if (not ak and not _is_proxy) or not md or not bu: continue
                url = f"{bu.rstrip('/')}/chat/completions"
                hdrs = {"Authorization": f"Bearer {ak}" if ak else "", "Content-Type": "application/json"}
                msgs = []
                if system: msgs.append({"role": "system", "content": system})
                msgs.append({"role": "user", "content": prompt})
                pl = {"model": md, "messages": msgs, "temperature": 0.3, "max_tokens": max_tokens}
                resp = _req.post(url, json=pl, headers=hdrs, timeout=45)
                if resp.status_code == 200:
                    return resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
    except Exception as e:
        print(f"[📱AI] HTTP fallback 失败: {e}")
    return ""


def _extract_skill_for_author(author_id: int, app=None) -> str:
    """AI 提取某个大V的 Skill — 返回 Markdown 格式的 skill 内容"""
    conn = _get_conn(); cur = conn.cursor()
    cur.execute("SELECT name FROM wechat_vv_authors WHERE id=?", (author_id,))
    row = cur.fetchone()
    if not row:
        conn.close(); return ""
    author_name = row[0]
    cur.execute(
        "SELECT title, content, publish_time FROM wechat_vv_articles WHERE author_id=? ORDER BY publish_time DESC LIMIT 15",
        (author_id,)
    )
    articles = cur.fetchall(); conn.close()
    if not articles:
        return ""

    # 组装 prompt — 喂给 AI
    art_text = ""
    for i, (t, c, pt) in enumerate(articles):
        c_short = (c or "")[:600]
        art_text += f"\n### 文章{i+1}: {t} ({pt})\n{c_short}\n"

    system_prompt = "你是一位专业的交易思维分析师, 擅长从大V文章中提取可复用的交易框架和思维模型。"
    user_prompt = f"""请从以下【{author_name}】的文章中, 提取出他的专属交易 Skill (Markdown 格式)。

## 需要提取的维度:
1. **核心理念**: 这位大V最信奉的1-3条交易原则
2. **风格定位**: 他是短线 / 中线 / 长线? 低吸 / 追高 / 价投?
3. **入场条件**: 他在什么情况下会买入? (具体的形态/信号/指标)
4. **离场条件**: 他在什么情况下会卖出? (止损/止盈/分歧)
5. **仓位管理**: 他如何分配仓位? (试探/加仓/减仓节奏)
6. **风控要点**: 他最强调的风险控制是什么?
7. **实战案例**: 用文中的例子说明他的实际操作
8. **一句话总结**: 用最凝练的话概括这位大V的核心 Skill

## 文章内容:
{art_text}

请输出完整的 Markdown Skill, 用 emoji 开头, 每条结论后面标注文章来源编号。"""

    result = _call_ai_safe_vv(user_prompt, system=system_prompt, max_tokens=3000)

    if result:
        # 保存到数据库
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT id FROM wechat_vv_skills WHERE author_id=? ORDER BY version DESC LIMIT 1", (author_id,))
        existing = cur.fetchone()
        new_v = (existing[0] + 1 if existing else 1)
        cur.execute(
            "INSERT INTO wechat_vv_skills (author_id, skill_content, extracted_from, version) VALUES (?, ?, 'ai_extract', ?)",
            (author_id, result, new_v)
        )
        cur.execute("UPDATE wechat_vv_authors SET skill_status='extracted', updated_at=CURRENT_TIMESTAMP WHERE id=?", (author_id,))
        conn.commit(); conn.close()
        # 🆕 同步到 articles 资讯表
        try:
            _sql3_local = __import__("sqlite3")
            from data.db import DB_PATH as _DB
            conn2 = _sql3_local.connect(_DB); cur2 = conn2.cursor()
            title = f"【Skill】{author_name} 大V思维框架 v{new_v} — AI自动提取"
            cur2.execute(
                """INSERT INTO articles (title, content, source, url, stock_code, stock_name, created_at)
                   VALUES (?, ?, '大VSkill', NULL, '', ?, CURRENT_TIMESTAMP)""",
                (title, result, author_name)
            )
            conn2.commit(); conn2.close()
        except Exception as _e:
            print(f"[📱Skill] AI提取写 articles 表失败: {_e}")
        # 返回 (result, version) 让 UI 层拿到版本号
        return result, new_v

    return result, 0


def _apply_skill_to_analysis(author_id: int, market_context: str) -> str:
    """用某个大V的 Skill 分析当前市场/游资看盘数据"""
    conn = _get_conn(); cur = conn.cursor()
    cur.execute("SELECT name FROM wechat_vv_authors WHERE id=?", (author_id,))
    author_name = (cur.fetchone() or [""])[0]
    cur.execute("SELECT skill_content FROM wechat_vv_skills WHERE author_id=? ORDER BY version DESC LIMIT 1", (author_id,))
    skill_row = cur.fetchone(); conn.close()
    skill_content = (skill_row or [""])[0]

    if not skill_content:
        return f"⚠️ 【{author_name}】还没有提取 Skill, 请先点 🧠提取 Skill"

    system_prompt = f"你正在模拟资深游资【{author_name}】的视角进行分析。请严格按照他的 Skill 和思维框架来给出判断, 不要加入无关的通用分析。"
    user_prompt = f"""## 【{author_name}】的 Skill 框架:
{skill_content}

## 当前市场/游资看盘数据:
{market_context}

请以【{author_name}】的视角, 基于他的 Skill 框架来分析当前市场:
1. 他会认为当前处于什么阶段?
2. 他会选择什么操作? (买/卖/等/空)
3. 他会重点关注哪些板块或个股?
4. 他的风控建议是什么?

输出简洁的 Markdown, 每点 1-3 行, 用 emoji。"""

    return _call_ai_safe_vv(user_prompt, system=system_prompt, max_tokens=1500)


# ═══════════════════════════════════════════════════════════════
#  🎨 UI 主构建函数
# ═══════════════════════════════════════════════════════════════

def build_wechat_vv_tab(parent, root=None, app=None):
    """构建 📱大V微信 Tab 的全部 UI"""
    _seed_if_empty()

    # ── 顶栏 (上): 搜索 + 快捷操作 ──
    toolbar = ttk.Frame(parent); toolbar.pack(fill=tk.X, padx=6, pady=(6, 0))
    ttk.Label(toolbar, text="🔍搜索:", font=("", 10)).pack(side=tk.LEFT)
    search_var = tk.StringVar()
    search_entry = ttk.Entry(toolbar, textvariable=search_var, width=16, font=("", 10))
    search_entry.pack(side=tk.LEFT, padx=2)
    search_entry.bind("<Return>", lambda _e: _refresh_authors())
    ttk.Button(toolbar, text="🔎", width=2, command=lambda: _refresh_authors()).pack(side=tk.LEFT, padx=1)

    ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=6)
    ttk.Label(toolbar, text="👥 大V管理:", font=("", 10, "bold")).pack(side=tk.LEFT)

    # 大V增删改按钮 (彩色 tk.Button 更醒目)
    _btn_add  = tk.Button(toolbar, text="➕ 新增大V", width=10, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#43A047", highlightthickness=2, bd=1,
                          font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2", command=lambda: _add_author())
    _btn_edit = tk.Button(toolbar, text="✏️ 编辑大V", width=10, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#FB8C00", highlightthickness=2, bd=1,
                          font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2", command=lambda: _edit_author())
    _btn_del  = tk.Button(toolbar, text="🗑️ 删除大V", width=10, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#E53935", highlightthickness=2, bd=1,
                          font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2", command=lambda: _delete_author())
    _btn_crawl= tk.Button(toolbar, text="🕷️ 爬文章", width=8, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1E88E5", highlightthickness=2, bd=1,
                          font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2", command=lambda: _crawl_current())
    _btn_refr = tk.Button(toolbar, text="🔄 刷新", width=6, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#757575", highlightthickness=2, bd=1,
                          font=("", 10), relief=tk.FLAT, cursor="hand2", command=lambda: _refresh_authors())
    for b in [_btn_add, _btn_edit, _btn_del, _btn_crawl, _btn_refr]:
        b.pack(side=tk.LEFT, padx=2, pady=2)

    # ── 顶栏 (下): 新增大V输入表单 ──
    form = ttk.LabelFrame(parent, text="➕ 新增大V — 填写下面字段后点绿色「新增大V」按钮", padding=4)
    form.pack(fill=tk.X, padx=6, pady=4)
    ttk.Label(form, text="大V名称*:", font=("", 10, "bold")).pack(side=tk.LEFT)
    name_var = tk.StringVar()
    ttk.Entry(form, textvariable=name_var, width=14).pack(side=tk.LEFT, padx=(2, 10))
    ttk.Label(form, text="微信号:").pack(side=tk.LEFT)
    wxid_var = tk.StringVar()
    ttk.Entry(form, textvariable=wxid_var, width=14).pack(side=tk.LEFT, padx=(2, 10))
    ttk.Label(form, text="分类:").pack(side=tk.LEFT)
    cat_var = tk.StringVar(value="游资")
    ttk.Combobox(form, textvariable=cat_var, width=6, state="readonly",
                 values=["游资", "价投", "量化", "宏观", "行业", "散户"]).pack(side=tk.LEFT, padx=(2, 10))
    ttk.Label(form, text="URL (公众号链接):").pack(side=tk.LEFT)
    url_var = tk.StringVar()
    ttk.Entry(form, textvariable=url_var, width=28).pack(side=tk.LEFT, padx=2)

    # ── 主区 PanedWindow ──
    paned = ttk.PanedWindow(parent, orient=tk.HORIZONTAL)
    paned.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # ── 左侧: 大V列表 ──
    left_frame = ttk.Frame(paned, width=320); paned.add(left_frame, weight=1)
    # 左侧顶栏: 标题 + 排序下拉
    left_head = ttk.Frame(left_frame); left_head.pack(fill=tk.X, padx=4, pady=(2, 2))
    ttk.Label(left_head, text="👥 大V列表", font=("", 11, "bold")).pack(side=tk.LEFT)
    ttk.Label(left_head, text="排序:", font=("", 9)).pack(side=tk.RIGHT, padx=(4, 0))
    sort_col_var = tk.StringVar(value="文章数▼")
    sort_cb = ttk.Combobox(left_head, textvariable=sort_col_var, width=10, state="readonly",
                           values=["文章数▼", "文章数▲", "名称A-Z", "名称Z-A", "分类", "Skill状态", "ID▼", "ID▲"])
    sort_cb.pack(side=tk.RIGHT)
    sort_cb.bind("<<ComboboxSelected>>", lambda _e: _refresh_authors())

    auth_cols = ("id", "name", "cat", "arts", "skill")
    auth_tree = ttk.Treeview(left_frame, columns=auth_cols, show="headings", height=20)
    _sort_state = {"col": "arts", "reverse": True}  # 默认按文章数降序
    _col_map = {"arts": "文章", "name": "名称", "cat": "分类", "skill": "Skill", "id": "#"}
    def _on_header_click(col):
        if _sort_state["col"] == col:
            _sort_state["reverse"] = not _sort_state["reverse"]
        else:
            _sort_state["col"] = col
            _sort_state["reverse"] = True if col in ("arts", "id") else False
        _refresh_authors()
        # 更新下拉显示
        label = _col_map.get(col, col)
        arrow = "▲" if _sort_state["reverse"] else "▼"
        sort_col_var.set(f"{label}{arrow}")

    for c, t, w in [("id", "#", 30), ("name", "名称", 90), ("cat", "分类", 50), ("arts", "文章", 40), ("skill", "Skill", 70)]:
        auth_tree.heading(c, text=f"{t} ⇅", command=lambda col=c: _on_header_click(col))
        auth_tree.column(c, width=w, anchor="center" if c != "name" else "w")
    auth_tree.tag_configure("none", background="#FAFAFA")
    auth_tree.tag_configure("extracted", background="#E8F5E9")
    auth_tree.tag_configure("updated", background="#C8E6C9")
    vs = ttk.Scrollbar(left_frame, orient=tk.VERTICAL, command=auth_tree.yview)
    auth_tree.configure(yscrollcommand=vs.set)
    auth_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); vs.pack(side=tk.RIGHT, fill=tk.Y)

    # ── 🆕 右键菜单: 大V增删改 ──
    auth_menu = tk.Menu(root, tearoff=0)
    auth_menu.add_command(label="✏️ 编辑这个大V", command=lambda: _edit_author(), font=("", 10))
    auth_menu.add_command(label="➕ 新增类似的大V", command=lambda: _add_author(), font=("", 10))
    auth_menu.add_separator()
    auth_menu.add_command(label="🗑️ 删除这个大V (及其文章)", command=lambda: _delete_author(), font=("", 10))
    auth_menu.add_separator()
    auth_menu.add_command(label="🕷️ 爬取这个大V的文章", command=lambda: _crawl_current(), font=("", 10))
    auth_menu.add_command(label="🧠 提取这个大V的 Skill", command=lambda: (right_nb.select(tab_skill), _extract_skill_btn()), font=("", 10))
    auth_menu.add_command(label="🎯 用这个大V Skill 分析", command=lambda: (right_nb.select(tab_analysis), None), font=("", 10))

    def _auth_right_click(event):
        sel = auth_tree.identify_row(event.y)
        if sel:
            auth_tree.selection_set(sel); auth_tree.focus(sel)
        auth_menu.tk_popup(event.x_root, event.y_root)
    auth_tree.bind("<Button-3>", _auth_right_click)

    # ── 右侧: Notebook (文章 | Skill | 分析) ──
    right_nb = ttk.Notebook(paned); paned.add(right_nb, weight=3)

    # === Tab 1: 📄 文章列表 ===
    tab_arts = ttk.Frame(right_nb, padding=4)
    right_nb.add(tab_arts, text=" 📄 文章 ")
    art_top = ttk.Frame(tab_arts); art_top.pack(fill=tk.X, pady=(0, 4))
    art_count_lbl = ttk.Label(art_top, text="请选择左侧大V", font=("", 10))
    art_count_lbl.pack(side=tk.LEFT)
    ttk.Button(art_top, text="➕手动", width=6, command=lambda: _manual_article_dialog()).pack(side=tk.RIGHT, padx=1)
    ttk.Button(art_top, text="🗑️删", width=5, command=lambda: _delete_article()).pack(side=tk.RIGHT, padx=1)
    ttk.Button(art_top, text="✏️编辑", width=5, command=lambda: _edit_article()).pack(side=tk.RIGHT, padx=1)
    ttk.Button(art_top, text="🔗开原文", width=8, command=lambda: _open_article_url()).pack(side=tk.RIGHT, padx=1)
    tk.Button(art_top, text="📥 导入Word/PDF", width=14, bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#2E7D32", highlightthickness=2, bd=1, font=("", 10, "bold"),
              relief=tk.FLAT, cursor="hand2", command=lambda: _batch_import()).pack(side=tk.RIGHT, padx=1)
    tk.Button(art_top, text="📤 PDF", width=7, bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#C62828", highlightthickness=2, bd=1, font=("", 10),
              relief=tk.FLAT, cursor="hand2", command=lambda: _export_pdf()).pack(side=tk.RIGHT, padx=1)
    tk.Button(art_top, text="📤 Word", width=8, bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#1565C0", highlightthickness=2, bd=1, font=("", 10),
              relief=tk.FLAT, cursor="hand2", command=lambda: _export_word()).pack(side=tk.RIGHT, padx=1)

    art_cols = ("id", "title", "time", "preview")
    art_tree = ttk.Treeview(tab_arts, columns=art_cols, show="headings", height=18)
    for c, t, w in [("id", "#", 36), ("title", "标题", 380), ("time", "时间", 100), ("preview", "内容预览", 200)]:
        art_tree.heading(c, text=t); art_tree.column(c, width=w, anchor="w", stretch=True)
    art_vs = ttk.Scrollbar(tab_arts, orient=tk.VERTICAL, command=art_tree.yview)
    art_tree.configure(yscrollcommand=art_vs.set)
    art_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); art_vs.pack(side=tk.RIGHT, fill=tk.Y)

    # 双击打开原文
    def _art_dbl(_evt):
        _open_article_url()
    art_tree.bind("<Double-1>", _art_dbl)

    # 右下: 文章详情预览
    art_preview = tk.Text(tab_arts, wrap="word", font=("PingFang SC", 10), height=10, bg="#FAFAFA")
    art_preview.pack(fill=tk.X, pady=(4, 0))
    art_preview.config(state=tk.DISABLED)

    def _on_art_select(_evt):
        sel = art_tree.selection()
        if not sel: return
        vals = art_tree.item(sel[0], "values")
        if not vals: return
        art_id = vals[0]
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT title, content FROM wechat_vv_articles WHERE id=?", (art_id,))
        row = cur.fetchone(); conn.close()
        if row:
            art_preview.config(state=tk.NORMAL); art_preview.delete("1.0", tk.END)
            art_preview.insert("1.0", f"【{row[0]}】\n\n{(row[1] or '').strip()}")
            art_preview.config(state=tk.DISABLED)
    art_tree.bind("<<TreeviewSelect>>", _on_art_select)

    # === Tab 2: 🧠 Skill ===
    tab_skill = ttk.Frame(right_nb, padding=4)
    right_nb.add(tab_skill, text=" 🧠 Skill ")

    # 布局: PanedWindow (左: Skill 内容 | 右: 版本历史)
    skill_paned = ttk.PanedWindow(tab_skill, orient=tk.HORIZONTAL); skill_paned.pack(fill=tk.BOTH, expand=True)

    # --- 左: Skill 展示区 ---
    skill_left = ttk.Frame(skill_paned); skill_paned.add(skill_left, weight=4)
    skill_top = ttk.Frame(skill_left); skill_top.pack(fill=tk.X, pady=(0, 4))
    skill_status_lbl = ttk.Label(skill_top, text="", font=("", 10))
    skill_status_lbl.pack(side=tk.LEFT)
    tk.Button(skill_top, text="🔍 AI提取Skill", width=14, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#FF6F00", highlightthickness=2, bd=1,
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _extract_skill_btn()).pack(side=tk.RIGHT, padx=2)
    tk.Button(skill_top, text="✏️ 编辑弹窗", width=12, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#FB8C00", highlightthickness=2, bd=1,
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _open_skill_editor_dlg()).pack(side=tk.RIGHT, padx=2)

    skill_text = tk.Text(skill_left, wrap="word", font=("PingFang SC", 10), height=22,
                         bg="#FFF8E1", relief=tk.SOLID, bd=1, cursor="hand2")
    skill_text.pack(fill=tk.BOTH, expand=True)
    # 双击 → 弹出编辑弹窗
    skill_text.bind("<Double-1>", lambda _e: _open_skill_editor_dlg())
    # 底部提示条
    skill_hint = tk.Label(skill_left, text="💡 双击上面 Skill 内容 或 点「✏️ 编辑弹窗」→ 弹窗内可字体调节 + 保存到资讯表",
                          bg="#FFF8E1", fg="#8D6E63", font=("", 9), anchor="w")
    skill_hint.pack(fill=tk.X)

    # --- 右: 版本历史列表 ---
    skill_right = ttk.LabelFrame(skill_paned, text="📜 版本历史 (点任一版本切换)", padding=4)
    skill_paned.add(skill_right, weight=1)
    ver_cols = ("v", "source", "time", "len")
    ver_tree = ttk.Treeview(skill_right, columns=ver_cols, show="headings", height=18)
    for c, t, w in [("v", "版本", 40), ("source", "来源", 60), ("time", "时间", 90), ("len", "字数", 40)]:
        ver_tree.heading(c, text=t); ver_tree.column(c, width=w, anchor="center")
    ver_tree.tag_configure("current", background="#C8E6C9")
    ver_vs = ttk.Scrollbar(skill_right, orient=tk.VERTICAL, command=ver_tree.yview)
    ver_tree.configure(yscrollcommand=ver_vs.set)
    ver_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); ver_vs.pack(side=tk.RIGHT, fill=tk.Y)

    def _refresh_versions():
        """刷新右侧版本历史列表"""
        for iid in ver_tree.get_children(): ver_tree.delete(iid)
        if not _state["author_id"]: return
        conn = _get_conn(); cur = conn.cursor()
        cur.execute(
            "SELECT id, version, extracted_from, created_at, LENGTH(skill_content) FROM wechat_vv_skills WHERE author_id=? ORDER BY version DESC",
            (_state["author_id"],)
        )
        rows = cur.fetchall(); conn.close()
        for rid, v, src, ct, ln in rows:
            label = "AI" if src and src.startswith("ai") else ("手改" if src == "manual_edit" else src or "—")
            ver_tree.insert("", "end", values=(f"v{v}", label, (ct or "")[:16], ln or 0))

    def _on_ver_select(_evt=None):
        """选中某个版本 → 把 skill_text 换成那个版本的内容"""
        sel = ver_tree.selection()
        if not sel or not _state["author_id"]: return
        vals = ver_tree.item(sel[0], "values")
        v_str = vals[0]  # "v3"
        ver_num = int(v_str[1:])
        conn = _get_conn(); cur = conn.cursor()
        cur.execute(
            "SELECT skill_content FROM wechat_vv_skills WHERE author_id=? AND version=?",
            (_state["author_id"], ver_num)
        )
        row = cur.fetchone(); conn.close()
        if not row: return
        skill_text.config(state=tk.NORMAL); skill_text.delete("1.0", tk.END)
        skill_text.insert("1.0", row[0]); skill_text.config(state=tk.DISABLED)
        skill_status_lbl.config(text=f"✅ 切到 Skill v{ver_num} ({len(row[0])}字)")
        # 高亮当前选中的
        for iid in ver_tree.get_children(): ver_tree.item(iid, tags=())
        ver_tree.item(sel[0], tags=("current",))

    ver_tree.bind("<<TreeviewSelect>>", _on_ver_select)

    # === Tab 3: 🎯 思维分析 ===
    tab_analysis = ttk.Frame(right_nb, padding=4)
    right_nb.add(tab_analysis, text=" 🎯 思维分析 ")
    ana_top = ttk.Frame(tab_analysis); ana_top.pack(fill=tk.X, pady=(0, 4))
    ttk.Label(ana_top, text="市场数据/游资看盘上下文 (粘贴或从弹窗复制):", font=("", 10)).pack(anchor="w")
    ana_context = tk.Text(tab_analysis, wrap="word", font=("Menlo", 10), height=6, bg="#F5F5F5")
    ana_context.pack(fill=tk.X, pady=(2, 4))
    ana_btn_box = ttk.Frame(tab_analysis); ana_btn_box.pack(fill=tk.X)
    ana_status_lbl = ttk.Label(ana_btn_box, text="", font=("", 10))
    ana_status_lbl.pack(side=tk.LEFT)
    tk.Button(ana_btn_box, text="🎯 用 Skill 分析", width=14, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1565C0", highlightthickness=2, bd=1,
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=lambda: _skill_analysis_btn()).pack(side=tk.RIGHT, padx=2)

    ana_text = tk.Text(tab_analysis, wrap="word", font=("PingFang SC", 11), height=20,
                       bg="#E3F2FD", relief=tk.SOLID, bd=1)
    ana_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

    # ── 当前选中状态 ──
    _state = {"author_id": None}

    # ═══════════════════════════════════════════════════════
    #  📦 刷新大V列表 (带排序)
    # ═══════════════════════════════════════════════════════
    def _apply_sort_from_combo():
        """🆕 从下拉框选择 → 同步 _sort_state"""
        sel = sort_col_var.get()
        mapping = {
            "文章数▼": ("arts", True), "文章数▲": ("arts", False),
            "名称A-Z": ("name", False), "名称Z-A": ("name", True),
            "分类": ("cat", False),
            "Skill状态": ("skill", False),
            "ID▼": ("id", True), "ID▲": ("id", False),
        }
        if sel in mapping:
            _sort_state["col"], _sort_state["reverse"] = mapping[sel]

    def _refresh_authors():
        # 🆕 如果排序下拉刚被改变, 同步状态
        _apply_sort_from_combo()
        for iid in auth_tree.get_children():
            auth_tree.delete(iid)
        kw = search_var.get().strip()
        conn = _get_conn(); cur = conn.cursor()
        if kw:
            cur.execute(
                "SELECT id, name, category, article_count, skill_status FROM wechat_vv_authors WHERE name LIKE ? OR wechat_id LIKE ?",
                (f"%{kw}%", f"%{kw}%")
            )
        else:
            cur.execute("SELECT id, name, category, article_count, skill_status FROM wechat_vv_authors")
        rows = cur.fetchall(); conn.close()
        # 🆕 按 _sort_state 排序
        col_idx_map = {"id": 0, "name": 1, "cat": 2, "arts": 3, "skill": 4}
        idx = col_idx_map.get(_sort_state["col"], 3)
        if _sort_state["col"] in ("arts", "id"):
            # 数字排序
            rows.sort(key=lambda r: r[idx] or 0, reverse=_sort_state["reverse"])
        elif _sort_state["col"] == "skill":
            # Skill 状态排序: extracted/updated 在 none 前
            _skill_order = {"extracted": 0, "updated": 1, "none": 2}
            rows.sort(key=lambda r: _skill_order.get(r[idx] or "none", 3), reverse=_sort_state["reverse"])
        else:
            # 文字排序
            rows.sort(key=lambda r: (r[idx] or "").lower(), reverse=_sort_state["reverse"])
        for aid, nm, cat, cnt, sk in rows:
            tag = sk if sk in ("extracted", "updated") else "none"
            auth_tree.insert("", "end", values=(aid, nm, cat, cnt, sk or "none"), tags=(tag,))

    # ═══════════════════════════════════════════════════════
    #  📦 刷新文章列表 + Skill
    # ═══════════════════════════════════════════════════════
    def _on_author_select(_evt=None):
        sel = auth_tree.selection()
        if not sel: return
        vals = auth_tree.item(sel[0], "values")
        _state["author_id"] = vals[0]
        # 刷新文章
        for iid in art_tree.get_children():
            art_tree.delete(iid)
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT name FROM wechat_vv_authors WHERE id=?", (_state["author_id"],))
        nm = (cur.fetchone() or [""])[0]
        cur.execute(
            "SELECT id, title, publish_time, COALESCE(content,'') FROM wechat_vv_articles WHERE author_id=? ORDER BY publish_time DESC, id DESC",
            (_state["author_id"],)
        )
        arts = cur.fetchall()
        for aid, t, pt, c in arts:
            prev = (c[:80] + "...") if len(c) > 80 else c
            art_tree.insert("", "end", values=(aid, t, pt or "", prev))
        art_count_lbl.config(text=f"📚 【{nm}】共 {len(arts)} 篇文章")
        # 刷新 Skill
        cur.execute("SELECT skill_content, version FROM wechat_vv_skills WHERE author_id=? ORDER BY version DESC LIMIT 1", (_state["author_id"],))
        sk_row = cur.fetchall(); conn.close()
        skill_text.config(state=tk.NORMAL); skill_text.delete("1.0", tk.END)
        if sk_row:
            skill_text.insert("1.0", sk_row[0][0])
            skill_status_lbl.config(text=f"✅ Skill v{sk_row[0][1]} 已提取 ({len(sk_row[0][0])}字)")
        else:
            skill_text.insert("1.0", "_(还没有 Skill, 点右上「🔍 AI提取Skill」或双击内容)_")
            skill_status_lbl.config(text="⚠️ 还没有 Skill")
        skill_text.config(state=tk.DISABLED)
        # 🆕 刷新版本历史
        _refresh_versions()

    auth_tree.bind("<<TreeviewSelect>>", _on_author_select)

    # ═══════════════════════════════════════════════════════
    #  ➕ 大V增删改
    # ═══════════════════════════════════════════════════════
    def _add_author():
        nm = name_var.get().strip()
        if not nm:
            tk.messagebox.showwarning("提示", "请先在顶部输入大V名称")
            return
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT id FROM wechat_vv_authors WHERE name=?", (nm,))
        if cur.fetchone():
            tk.messagebox.showwarning("提示", f"大V【{nm}】已存在")
            conn.close(); return
        cur.execute(
            "INSERT INTO wechat_vv_authors (name, wechat_id, url, category, skill_status) VALUES (?, ?, ?, ?, 'none')",
            (nm, wxid_var.get().strip(), url_var.get().strip(), cat_var.get())
        )
        conn.commit(); conn.close()
        name_var.set(""); wxid_var.set(""); url_var.set("")
        _refresh_authors()

    def _edit_author():
        sel = auth_tree.selection()
        if not sel: return
        aid = auth_tree.item(sel[0], "values")[0]
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT name, wechat_id, url, avatar, category, note, article_count, skill_status FROM wechat_vv_authors WHERE id=?", (aid,))
        row = cur.fetchone(); conn.close()
        if not row: return
        nm, wxid, u, avatar, cat, note, cnt, sk = row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7]

        dlg = tk.Toplevel(root)
        dlg.title(f"✏️ 编辑大V: {nm}"); dlg.geometry("560x440"); dlg.minsize(500, 400); dlg.transient(root)
        dlg.grab_set()

        # 顶部状态条 — 显示只读的统计信息
        top_info = tk.Frame(dlg, bg="#E3F2FD"); top_info.pack(fill=tk.X, padx=8, pady=(8, 4))
        tk.Label(top_info, text=f"📚 文章: {cnt}篇  |  🧠 Skill: {sk or 'none'}",
                 bg="#E3F2FD", fg="#1565C0", font=("", 10)).pack(side=tk.LEFT, padx=10, pady=4)
        tk.Label(top_info, text=f"(修改这些字段后点下面 💾 保存)",
                 bg="#E3F2FD", fg="#616161", font=("", 9)).pack(side=tk.RIGHT, padx=10)

        form = tk.Frame(dlg); form.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        form.columnconfigure(1, weight=1)

        # 用 StringVar 存值 — 这样 save 时直接取 var.get() 就行
        v_name  = tk.StringVar(value=nm or "")
        v_wxid  = tk.StringVar(value=wxid or "")
        v_url   = tk.StringVar(value=u or "")
        v_avt   = tk.StringVar(value=avatar or "")
        v_cat   = tk.StringVar(value=cat or "游资")
        v_note  = tk.StringVar(value=note or "")

        def _row(parent, lbl, var, row, is_combo=False, combo_vals=None, is_text=False, text_h=5):
            tk.Label(parent, text=lbl, font=("", 10, "bold")).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=4)
            if is_text:
                e = tk.Text(parent, wrap="word", height=text_h, font=("PingFang SC", 10)); e.grid(row=row, column=1, sticky="we", pady=4)
                if var.get(): e.insert("1.0", var.get())
                return e
            elif is_combo:
                e = ttk.Combobox(parent, textvariable=var, values=combo_vals or [], state="readonly", font=("", 10))
                e.grid(row=row, column=1, sticky="we", pady=4); return e
            else:
                e = ttk.Entry(parent, textvariable=var, font=("", 10))
                e.grid(row=row, column=1, sticky="we", pady=4); return e

        _row(form, "大V名称*:", v_name, 0)
        _row(form, "微信号:", v_wxid, 1)
        _row(form, "分类:", v_cat, 2, is_combo=True, combo_vals=["游资", "价投", "量化", "宏观", "行业", "散户"])
        _row(form, "头像URL:", v_avt, 3)
        _row(form, "公众号URL:", v_url, 4)
        _row(form, "备注:", v_note, 5, is_text=True, text_h=4)
        note_text_widget = form.grid_slaves(row=5, column=1)[0]  # Text 控件引用

        # 按钮行
        btns = tk.Frame(dlg); btns.pack(fill=tk.X, padx=10, pady=8)
        def _save():
            # 校验
            name_val = v_name.get().strip()
            if not name_val:
                tk.messagebox.showwarning("提示", "大V名称不能为空"); return
            # 取 note Text 内容
            note_val = note_text_widget.get("1.0", tk.END).strip()
            conn2 = _get_conn(); cur2 = conn2.cursor()
            cur2.execute(
                """UPDATE wechat_vv_authors
                   SET name=?, wechat_id=?, url=?, avatar=?, category=?, note=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (name_val, v_wxid.get().strip(), v_url.get().strip(), v_avt.get().strip(),
                 v_cat.get().strip(), note_val, aid)
            )
            conn2.commit(); conn2.close()
            dlg.destroy()
            _refresh_authors()
            # 如果正在编辑当前选中的大V, 刷新右侧
            if _state["author_id"] == aid:
                kids = auth_tree.get_children()
                for k in kids:
                    if auth_tree.item(k, "values")[0] == aid:
                        auth_tree.selection_set(k); auth_tree.see(k); _on_author_select(); break

        tk.Button(btns, text="💾 保存修改", width=14, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#2E7D32", highlightthickness=2, bd=1,
                  font=("", 11, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=_save).pack(side=tk.RIGHT, padx=4)
        tk.Button(btns, text="❌ 取消", width=8, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#9E9E9E", highlightthickness=2, bd=1,
                  font=("", 10), relief=tk.FLAT, cursor="hand2",
                  command=dlg.destroy).pack(side=tk.RIGHT, padx=4)

    # ═══════════════════════════════════════════════════════
    #  📦 文章增删改 + 打开
    # ═══════════════════════════════════════════════════════
    def _manual_article_dialog():
        if not _state["author_id"]:
            tk.messagebox.showwarning("提示", "请先选择左侧大V")
            return
        dlg = tk.Toplevel(root); dlg.title("➕ 新增文章"); dlg.geometry("600x420"); dlg.transient(root)
        ttk.Label(dlg, text="标题:").pack(anchor="w", padx=10, pady=(8, 0))
        t = tk.StringVar()
        ttk.Entry(dlg, textvariable=t, width=60).pack(fill=tk.X, padx=10)
        ttk.Label(dlg, text="URL (可选):").pack(anchor="w", padx=10, pady=(6, 0))
        u = tk.StringVar()
        ttk.Entry(dlg, textvariable=u, width=60).pack(fill=tk.X, padx=10)
        ttk.Label(dlg, text="发布时间 (YYYY-MM-DD, 可选):").pack(anchor="w", padx=10, pady=(6, 0))
        p = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        ttk.Entry(dlg, textvariable=p, width=20).pack(anchor="w", padx=10)
        ttk.Label(dlg, text="内容 (可直接粘贴大V文章正文):").pack(anchor="w", padx=10, pady=(6, 0))
        c = tk.Text(dlg, wrap="word", height=12, font=("PingFang SC", 10)); c.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)

        def _do_add():
            title = t.get().strip()
            content = c.get("1.0", tk.END).strip()
            if not title:
                tk.messagebox.showwarning("提示", "标题不能为空")
                return
            # 如果 URL 是 mp.weixin.qq.com, 自动爬取内容
            url_val = u.get().strip()
            content_final = content
            if url_val and "mp.weixin.qq.com" in url_val and not content:
                dlg.config(cursor="watch"); dlg.update()
                crawled = _try_crawl_mp_wechat(url_val)
                if crawled.get("title") and not title:
                    title = crawled["title"]
                if crawled.get("content"):
                    content_final = crawled["content"]
                if crawled.get("publish_time"):
                    p.set(crawled["publish_time"])
            _manual_add_article(_state["author_id"], title, content_final, url_val, p.get())
            dlg.destroy(); _on_author_select()

        btns = ttk.Frame(dlg); btns.pack(fill=tk.X, padx=10, pady=8)
        ttk.Button(btns, text="💾 保存", command=_do_add).pack(side=tk.RIGHT, padx=4)
        if url_var.get() and "mp.weixin.qq.com" in url_var.get():
            ttk.Button(btns, text="🕷️ 爬取URL内容", command=_do_add).pack(side=tk.RIGHT, padx=4)

    def _edit_article():
        sel = art_tree.selection();
        if not sel or not _state["author_id"]: return
        art_id = art_tree.item(sel[0], "values")[0]
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT title, content, url, publish_time FROM wechat_vv_articles WHERE id=?", (art_id,))
        row = cur.fetchone(); conn.close()
        if not row: return
        title, content, url, pt = row
        dlg = tk.Toplevel(root); dlg.title("✏️ 编辑文章"); dlg.geometry("600x460"); dlg.transient(root)
        ttk.Label(dlg, text="标题:").pack(anchor="w", padx=10, pady=(8, 0))
        t_var = tk.StringVar(value=title)
        ttk.Entry(dlg, textvariable=t_var, width=60).pack(fill=tk.X, padx=10)
        ttk.Label(dlg, text="URL:").pack(anchor="w", padx=10, pady=(6, 0))
        u_var = tk.StringVar(value=url or "")
        ttk.Entry(dlg, textvariable=u_var, width=60).pack(fill=tk.X, padx=10)
        ttk.Label(dlg, text="发布时间:").pack(anchor="w", padx=10, pady=(6, 0))
        p_var = tk.StringVar(value=pt or "")
        ttk.Entry(dlg, textvariable=p_var, width=20).pack(anchor="w", padx=10)
        ttk.Label(dlg, text="内容:").pack(anchor="w", padx=10, pady=(6, 0))
        c_text = tk.Text(dlg, wrap="word", height=14, font=("PingFang SC", 10))
        c_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        c_text.insert("1.0", content or "")

        def _do_save():
            conn2 = _get_conn(); cur2 = conn2.cursor()
            cur2.execute(
                "UPDATE wechat_vv_articles SET title=?, content=?, url=?, publish_time=? WHERE id=?",
                (t_var.get().strip(), c_text.get("1.0", tk.END).strip(), u_var.get().strip(), p_var.get().strip(), art_id)
            )
            conn2.commit(); conn2.close()
            dlg.destroy(); _on_author_select()
        ttk.Button(dlg, text="💾 保存", command=_do_save).pack(pady=6)

    def _delete_article():
        sel = art_tree.selection()
        if not sel: return
        art_id = art_tree.item(sel[0], "values")[0]
        if not tk.messagebox.askyesno("确认", "确定删除这篇文章?"): return
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("DELETE FROM wechat_vv_articles WHERE id=?", (art_id,))
        cur.execute("UPDATE wechat_vv_authors SET article_count = (SELECT COUNT(*) FROM wechat_vv_articles WHERE author_id=?) WHERE id=?", (_state["author_id"], _state["author_id"]))
        conn.commit(); conn.close()
        _on_author_select()

    def _open_article_url():
        sel = art_tree.selection()
        if not sel: return
        art_id = art_tree.item(sel[0], "values")[0]
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT url FROM wechat_vv_articles WHERE id=?", (art_id,))
        row = cur.fetchone(); conn.close()
        if row and row[0] and row[0].startswith("http"):
            webbrowser.open(row[0], new=2)

    # ═══════════════════════════════════════════════════════
    #  📤 导出 Word / PDF  +  📥 批量导入
    # ═══════════════════════════════════════════════════════
    def _collect_export_rows():
        """返回 (大V名称, [(标题, 正文, 时间), ...])；有勾选则只导选中。"""
        if not _state["author_id"]:
            messagebox.showwarning("提示", "请先选择左侧大V", parent=root)
            return None, []
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT name FROM wechat_vv_authors WHERE id=?", (_state["author_id"],))
        author = (cur.fetchone() or [""])[0] or "大V"
        sel = art_tree.selection()
        rows = []
        if sel:
            for iid in art_tree.get_children():
                if iid not in sel:
                    continue
                aid = art_tree.item(iid, "values")[0]
                cur.execute("SELECT title, content, publish_time FROM wechat_vv_articles WHERE id=?", (aid,))
                r = cur.fetchone()
                if r:
                    rows.append((r[0], r[1] or "", r[2] or ""))
        else:
            cur.execute(
                "SELECT title, content, publish_time FROM wechat_vv_articles "
                "WHERE author_id=? ORDER BY publish_time DESC, id DESC",
                (_state["author_id"],)
            )
            rows = [(t, c or "", pt or "") for t, c, pt in cur.fetchall()]
        conn.close()
        return author, rows

    def _export_word():
        author, rows = _collect_export_rows()
        if not rows:
            messagebox.showinfo("提示", "没有可导出的文章", parent=root)
            return
        safe_author = re.sub(r'[\\/:*?"<>|]', "_", author)
        path = filedialog.asksaveasfilename(
            parent=root, title=f"导出 {len(rows)} 篇为 Word", defaultextension=".docx",
            initialfile=f"{safe_author}-文章-{datetime.now():%Y%m%d}.docx",
            filetypes=[("Word 文档", "*.docx")])
        if not path:
            return
        try:
            root.config(cursor="watch"); root.update_idletasks()
            n = export_rows_to_docx(path, author, rows)
            messagebox.showinfo("✅ 导出成功", f"已导出 {n} 篇到:\n{path}", parent=root)
        except Exception as e:
            messagebox.showerror("❌ 导出失败", str(e), parent=root)
        finally:
            root.config(cursor="")

    def _export_pdf():
        author, rows = _collect_export_rows()
        if not rows:
            messagebox.showinfo("提示", "没有可导出的文章", parent=root)
            return
        safe_author = re.sub(r'[\\/:*?"<>|]', "_", author)
        path = filedialog.asksaveasfilename(
            parent=root, title=f"导出 {len(rows)} 篇为 PDF", defaultextension=".pdf",
            initialfile=f"{safe_author}-文章-{datetime.now():%Y%m%d}.pdf",
            filetypes=[("PDF 文件", "*.pdf")])
        if not path:
            return
        try:
            root.config(cursor="watch"); root.update_idletasks()
            n = export_rows_to_pdf(path, author, rows)
            messagebox.showinfo("✅ 导出成功", f"已导出 {n} 篇到:\n{path}", parent=root)
        except Exception as e:
            messagebox.showerror("❌ 导出失败", str(e), parent=root)
        finally:
            root.config(cursor="")

    def _batch_import():
        if not _state["author_id"]:
            messagebox.showwarning("提示", "请先选择左侧大V\n（可先新建一个「知识库」大V再导入）", parent=root)
            return
        paths = filedialog.askopenfilenames(
            parent=root, title="批量导入 Word / PDF / TXT（可多选）",
            filetypes=[("文档", "*.docx *.doc *.pdf *.txt *.md"),
                       ("Word", "*.docx *.doc"), ("PDF", "*.pdf"),
                       ("文本", "*.txt *.md"), ("全部", "*.*")])
        if not paths:
            return
        author_id = _state["author_id"]
        total = len(paths)

        dlg = tk.Toplevel(root)
        dlg.title("📥 批量导入中")
        dlg.geometry("460x150")
        dlg.transient(root); dlg.grab_set()
        dlg.resizable(False, False)
        tk.Label(dlg, text=f"目标大V: {auth_tree.item(auth_tree.selection()[0], 'values')[1] if auth_tree.selection() else ''}",
                 font=("", 11, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        status_var = tk.StringVar(value=f"0 / {total}")
        tk.Label(dlg, textvariable=status_var, font=("", 10), fg="#1565C0").pack(anchor="w", padx=12)
        prog = ttk.Progressbar(dlg, maximum=total, length=420)
        prog.pack(padx=12, pady=8)

        def _tick(i, name):
            prog["value"] = i
            status_var.set(f"{i} / {total}  {name[:36]}")

        def _done(ok, skip, fail, errs):
            dlg.destroy()
            _refresh_authors()
            # 刷新后重新选中原大V，保证右侧文章列表立即看到导入结果
            for iid in auth_tree.get_children():
                if auth_tree.item(iid, "values")[0] == author_id:
                    auth_tree.selection_set(iid); auth_tree.see(iid)
                    break
            _on_author_select()
            msg = f"✅ 导入完成\n\n成功: {ok} 篇\n重复跳过: {skip} 篇\n失败: {fail} 篇"
            if errs:
                msg += "\n\n失败明细:\n" + "\n".join(errs[:6])
            messagebox.showinfo("📥 批量导入", msg, parent=root)

        def _bg():
            ok = skip = fail = 0
            errs = []
            conn = _get_conn(); cur = conn.cursor()
            try:
                for i, p in enumerate(paths, 1):
                    name = os.path.basename(p)
                    try:
                        text = read_document(p)
                        if len(re.sub(r"\s", "", text or "")) < 20:
                            raise RuntimeError("未提取到文本（扫描版PDF需先OCR）")
                        title = guess_doc_title(p, text)
                        cur.execute(
                            "SELECT 1 FROM wechat_vv_articles WHERE author_id=? AND title=?",
                            (author_id, title))
                        if cur.fetchone():
                            skip += 1
                        else:
                            pt = datetime.fromtimestamp(
                                os.path.getmtime(p)).strftime("%Y-%m-%d")
                            cur.execute(
                                "INSERT INTO wechat_vv_articles "
                                "(author_id, title, content, url, publish_time) "
                                "VALUES (?, ?, ?, '', ?)",
                                (author_id, title, text.strip(), pt))
                            ok += 1
                    except Exception as e:
                        fail += 1
                        errs.append(f"{name}: {str(e)[:50]}")
                    root.after(0, lambda i=i, name=name: _tick(i, name))
                cur.execute(
                    "UPDATE wechat_vv_authors SET article_count="
                    "(SELECT COUNT(*) FROM wechat_vv_articles WHERE author_id=?) WHERE id=?",
                    (author_id, author_id))
                conn.commit()
            finally:
                conn.close()
            root.after(0, lambda: _done(ok, skip, fail, errs))

        threading.Thread(target=_bg, daemon=True).start()

    # ═══════════════════════════════════════════════════════
    #  🕷️ 爬取当前大V
    # ═══════════════════════════════════════════════════════
    def _crawl_current():
        if not _state["author_id"]:
            tk.messagebox.showwarning("提示", "请先选择左侧大V")
            return
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT name, url FROM wechat_vv_authors WHERE id=?", (_state["author_id"],))
        row = cur.fetchall(); conn.close()
        if not row: return
        nm, u = row[0]
        # 如果有 URL 且是 mp.weixin.qq.com — 直接弹新增对话框让用户确认
        if u and "mp.weixin.qq.com" in u:
            tk.messagebox.showinfo("提示", f"大V【{nm}】已有 URL, 建议用「➕手动」对话框粘贴文章链接后自动爬取")
            _manual_article_dialog()
        else:
            tk.messagebox.showinfo("提示", "微信公众号反爬较强,\n建议点「➕手动」按钮, 粘贴 mp.weixin.qq.com 链接, 系统会自动抓取标题+内容。")

    # ═══════════════════════════════════════════════════════
    #  🧠 Skill 提取 / 保存 / 应用
    # ═══════════════════════════════════════════════════════
    def _extract_skill_btn():
        if not _state["author_id"]:
            tk.messagebox.showwarning("提示", "请先选择左侧大V")
            return
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM wechat_vv_articles WHERE author_id=?", (_state["author_id"],))
        n = cur.fetchone()[0]; conn.close()
        if n < 1:
            tk.messagebox.showwarning("提示", "该大V还没有文章, 至少需要 1 篇文章才能提取 Skill")
            return
        skill_status_lbl.config(text=f"⏳ 正在 AI 分析 {n} 篇文章, 提取 Skill...")
        skill_text.config(state=tk.NORMAL); skill_text.delete("1.0", tk.END)
        skill_text.insert("1.0", "_AI 正在分析中... (可能需要 20-60 秒)_"); skill_text.config(state=tk.DISABLED)

        def _bg():
            result, new_v = _extract_skill_for_author(_state["author_id"], app=app)
            def _done():
                skill_text.config(state=tk.NORMAL); skill_text.delete("1.0", tk.END)
                if result:
                    skill_text.insert("1.0", result)
                    skill_status_lbl.config(text=f"✅ Skill 提取成功 v{new_v} ({len(result)}字) 【已同步到资讯表】")
                    _refresh_authors(); _refresh_versions()
                else:
                    skill_text.insert("1.0", "_AI 提取失败, 请检查 AI 代理是否启动 (端口 8787)_")
                    skill_status_lbl.config(text="❌ AI 提取失败")
                skill_text.config(state=tk.DISABLED)
            root.after(0, _done)

        threading.Thread(target=_bg, daemon=True).start()

    def _save_skill_to_articles_table(author_id: int, author_name: str, content: str, version: int, note: str = ""):
        """🆕 把 Skill 同步保存到 articles 资讯表 — 让主程序资讯流也能看到"""
        try:
            import sqlite3 as _sql3
            conn = _sql3.connect(DB_PATH); cur = conn.cursor()
            title = f"【Skill】{author_name} 大V思维框架 v{version}"
            if note: title += f" — {note[:30]}"
            cur.execute(
                """INSERT INTO articles (title, content, source, url, stock_code, stock_name, created_at)
                   VALUES (?, ?, '大VSkill', NULL, '', ?, CURRENT_TIMESTAMP)""",
                (title, content, author_name)
            )
            conn.commit(); conn.close()
            return True
        except Exception as e:
            print(f"[📱Skill] 保存到 articles 表失败: {e}")
            return False

    def _save_skill_edit_inline(content: str, source: str = "manual_edit", note: str = ""):
        """统一的 Skill 保存逻辑 — 版本化 + 写 articles 表"""
        if not _state["author_id"]: return None
        if not content or content.startswith("_"): return None
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT name FROM wechat_vv_authors WHERE id=?", (_state["author_id"],))
        nm = (cur.fetchone() or [""])[0]
        cur.execute("SELECT MAX(version) FROM wechat_vv_skills WHERE author_id=?", (_state["author_id"],))
        v = (cur.fetchone()[0] or 0) + 1
        cur.execute(
            "INSERT INTO wechat_vv_skills (author_id, skill_content, extracted_from, version) VALUES (?, ?, ?, ?)",
            (_state["author_id"], content, source, v)
        )
        cur.execute("UPDATE wechat_vv_authors SET skill_status='updated', updated_at=CURRENT_TIMESTAMP WHERE id=?", (_state["author_id"],))
        conn.commit(); conn.close()
        # 🆕 同步到 articles 资讯表
        _save_skill_to_articles_table(_state["author_id"], nm, content, v, note)
        # 刷新 UI
        _refresh_authors()
        _refresh_versions()
        return v

    def _open_skill_editor_dlg():
        """🆕 Skill 编辑弹窗 — 带字体调节 + 版本化 + 保存到资讯表"""
        if not _state["author_id"]:
            tk.messagebox.showwarning("提示", "请先选择左侧大V")
            return
        conn = _get_conn(); cur = conn.cursor()
        cur.execute("SELECT name FROM wechat_vv_authors WHERE id=?", (_state["author_id"],))
        author_name = (cur.fetchone() or [""])[0]
        cur.execute("SELECT skill_content, version FROM wechat_vv_skills WHERE author_id=? ORDER BY version DESC LIMIT 1", (_state["author_id"],))
        cur_sk = cur.fetchall(); conn.close()
        init_content = (cur_sk[0][0] if cur_sk and cur_sk[0][0] and not cur_sk[0][0].startswith("_") else "")
        cur_version = (cur_sk[0][1] if cur_sk else 0)

        dlg = tk.Toplevel(root); dlg.title(f"✏️ 编辑 Skill — 【{author_name}】当前v{cur_version}"); dlg.geometry("880x680"); dlg.minsize(700, 520); dlg.transient(root); dlg.grab_set()

        # ── 顶部工具栏: 字体调节 ──
        toolbar = tk.Frame(dlg, bg="#F5F5F5"); toolbar.pack(fill=tk.X)
        tk.Label(toolbar, text="  🔤 字体:", bg="#F5F5F5").pack(side=tk.LEFT, padx=(10, 2))
        font_families = ["PingFang SC", "Heiti SC", "Songti SC", "STHeiti", "Menlo", "Courier"]
        font_fam_var = tk.StringVar(value="PingFang SC")
        fam_combo = ttk.Combobox(toolbar, textvariable=font_fam_var, values=font_families, width=12, state="readonly"); fam_combo.pack(side=tk.LEFT, padx=2)

        tk.Label(toolbar, text="  字号:", bg="#F5F5F5").pack(side=tk.LEFT, padx=(8, 2))
        font_size_var = tk.IntVar(value=12)
        size_scale = ttk.Scale(toolbar, from_=8, to=28, orient=tk.HORIZONTAL, variable=font_size_var, length=140)
        size_scale.pack(side=tk.LEFT, padx=2)
        size_lbl = tk.Label(toolbar, text="12px", bg="#F5F5F5", width=5); size_lbl.pack(side=tk.LEFT)

        tk.Label(toolbar, text="  背景:", bg="#F5F5F5").pack(side=tk.LEFT, padx=(8, 2))
        bg_var = tk.StringVar(value="#FFFDE7")
        bg_colors = ["#FFFDE7", "#FFFFFF", "#E8F5E9", "#E3F2FD", "#FFF3E0", "#F3E5F5", "#263238"]
        for c in bg_colors:
            tk.Button(toolbar, bg=c, width=2, relief=tk.RAISED, bd=1,
                      command=lambda col=c: (bg_var.set(col), _apply_style())).pack(side=tk.LEFT, padx=1)

        # 备注输入 (为什么保存这个版本)
        tk.Label(toolbar, text="  📝 版本备注:", bg="#F5F5F5").pack(side=tk.RIGHT, padx=(4, 2))
        note_var = tk.StringVar()
        ttk.Entry(toolbar, textvariable=note_var, width=20).pack(side=tk.RIGHT, padx=2)

        # ── 编辑区 ──
        edit_text = tk.Text(dlg, wrap="word", font=(font_fam_var.get(), font_size_var.get()),
                            bg=bg_var.get(), relief=tk.SOLID, bd=1, undo=True)
        edit_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        if init_content: edit_text.insert("1.0", init_content)

        def _apply_style():
            edit_text.config(font=(font_fam_var.get(), font_size_var.get()), bg=bg_var.get())
            size_lbl.config(text=f"{font_size_var.get()}px")
        fam_combo.bind("<<ComboboxSelected>>", lambda _e: _apply_style())
        size_scale.configure(command=lambda _v: (size_lbl.config(text=f"{int(float(_v))}px"), edit_text.config(font=(font_fam_var.get(), int(float(_v))))))

        # ── 底部按钮 ──
        btns = tk.Frame(dlg); btns.pack(fill=tk.X, padx=10, pady=(0, 10))
        info_lbl = tk.Label(btns, text=f"💡 保存后将创建 v{cur_version + 1} (同时写入资讯表 articles)", fg="#616161")
        info_lbl.pack(side=tk.LEFT)

        def _do_save():
            content = edit_text.get("1.0", tk.END).strip()
            if not content:
                tk.messagebox.showwarning("提示", "Skill 内容不能为空"); return
            note = note_var.get().strip()
            ver = _save_skill_edit_inline(content, source="manual_edit", note=note)
            if ver:
                # 更新主 Tab skill_text 显示新版本
                skill_text.config(state=tk.NORMAL); skill_text.delete("1.0", tk.END)
                skill_text.insert("1.0", content); skill_text.config(state=tk.DISABLED)
                skill_status_lbl.config(text=f"✅ Skill 已保存: v{ver} ({len(content)}字) 【已同步到资讯表】")
                # 提示
                tk.messagebox.showinfo("✅ 保存成功",
                    f"Skill 已保存为 v{ver}\n\n"
                    f"📊 wechat_vv_skills 表: 新增 v{ver}\n"
                    f"📰 articles 资讯表: 新增 1 条 (source='大VSkill')\n\n"
                    f"主程序的「📚文章库」也能搜到这条 Skill 了!")
                dlg.destroy()
            else:
                tk.messagebox.showerror("❌ 保存失败", "保存到数据库时出错")

        tk.Button(btns, text="💾 保存为新版本", width=18, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#2E7D32", highlightthickness=2, bd=1,
                  font=("", 11, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=_do_save).pack(side=tk.RIGHT, padx=4)
        tk.Button(btns, text="🔄 用当前AI提取结果覆盖", width=18, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#FF6F00", highlightthickness=2, bd=1,
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=lambda: (edit_text.delete("1.0", tk.END), edit_text.insert("1.0", skill_text.get("1.0", tk.END)))).pack(side=tk.RIGHT, padx=4)
        tk.Button(btns, text="❌ 取消", width=8, bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#9E9E9E", highlightthickness=2, bd=1,
                  font=("", 10), relief=tk.FLAT, cursor="hand2",
                  command=dlg.destroy).pack(side=tk.RIGHT, padx=4)

    def _skill_analysis_btn():
        if not _state["author_id"]:
            tk.messagebox.showwarning("提示", "请先选择左侧大V")
            return
        ctx = ana_context.get("1.0", tk.END).strip()
        if not ctx:
            tk.messagebox.showinfo("提示", "请先在上方粘贴市场/游资看盘数据")
            return
        ana_status_lbl.config(text="⏳ 正在用大V Skill 分析..."); ana_text.config(state=tk.NORMAL); ana_text.delete("1.0", tk.END)
        ana_text.insert("1.0", "_AI 正在思考..._"); ana_text.config(state=tk.DISABLED)

        def _bg():
            result = _apply_skill_to_analysis(_state["author_id"], ctx)
            def _done():
                ana_text.config(state=tk.NORMAL); ana_text.delete("1.0", tk.END)
                ana_text.insert("1.0", result or "(AI 无回复)"); ana_text.config(state=tk.DISABLED)
                ana_status_lbl.config(text="✅ 分析完成")
            root.after(0, _done)

        threading.Thread(target=_bg, daemon=True).start()

    # ═══════════════════════════════════════════════════════
    #  🚀 初始化渲染
    # ═══════════════════════════════════════════════════════
    _refresh_authors()
    # 选第一个大V
    kids = auth_tree.get_children()
    if kids:
        auth_tree.selection_set(kids[0])
        auth_tree.see(kids[0])
        _on_author_select()


# ═══════════════════════════════════════════════════════════════
#  🧩 Mixin 供主程序继承
# ═══════════════════════════════════════════════════════════════

class WeChatVVMixin:
    """📱大V微信 Tab mixin — 挂到主 GUI 上"""

    def _build_wechat_vv_tab(self, parent):
        build_wechat_vv_tab(parent, root=getattr(self, "root", None), app=self)


__all__ = ["WeChatVVMixin", "build_wechat_vv_tab"]
