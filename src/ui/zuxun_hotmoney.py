# -*- coding: utf-8 -*-
"""🔥 A股祖训 · 游资 Tab

功能:
- 文件夹导入 / 多选文件导入 Word、PDF、TXT、MD；
- 按作者分组，一键从选中文档提取多个 Skill（以作者命名）；
- Skill 支持文本查看 + Canvas 图形化（思维导图式）。
数据表: zuxun_hotmoney_docs / zuxun_hotmoney_skills
"""
from __future__ import annotations

import math
import hashlib
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext, ttk

from data.db import DB_PATH
from ui.tab_wechat_vv import _call_ai_safe_vv, read_document

_DOC_EXTS = (".docx", ".doc", ".pdf", ".txt", ".md", ".markdown")
_COLORS = ["#E3F2FD", "#E8F5E9", "#FFF3E0", "#F3E5F5",
           "#E0F2F1", "#FFEBEE", "#FFFDE7", "#EDE7F6"]
_GENERIC = ("文档", "未命名", "untitled", "新建", "草稿")
GRAPH_MODES = ("思维导图", "卡片流", "时间轴", "网格看板")
graph_mode = {"v": "思维导图"}
SCOPE_DEFAULT = "游资"

# 不同 Tab 的 Skill 提取维度
_SCOPE_DIMS = {
    "游资": ["核心理念", "风格定位", "入场条件", "离场条件", "仓位管理",
             "风控要点", "实战案例", "一句话总结"],
    "书籍": ["核心理念", "方法论框架", "关键原则", "操作步骤", "适用场景",
             "常见误区", "案例", "一句话总结"],
    "学习": ["知识框架", "核心概念", "关键结论", "实操方法", "应用场景",
             "复盘清单", "常见误区", "一句话总结"],
    "大V微信": ["观点体系", "核心逻辑", "择时信号", "操作要点", "风险提示",
              "案例", "一句话总结"],
}


def _migrate(conn):
    """一次性迁移：加 scope 列，并把 docs 的 src_path 全局唯一改为 (scope, src_path)。"""
    for t in ("zuxun_hotmoney_docs", "zuxun_hotmoney_skills"):
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
        if "scope" not in cols:
            conn.execute(
                f"ALTER TABLE {t} ADD COLUMN scope TEXT DEFAULT '{SCOPE_DEFAULT}'")
    idx = [r[1] for r in conn.execute(
        "PRAGMA index_list(zuxun_hotmoney_docs)")]
    if "idx_zx_docs_scope" in idx:
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        # 上次迁移中断的兜底：恢复旧表
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                        "AND name='_zx_docs_old'").fetchone():
            conn.execute("DROP TABLE IF EXISTS zuxun_hotmoney_docs")
            conn.execute("ALTER TABLE _zx_docs_old RENAME TO zuxun_hotmoney_docs")
        conn.execute("ALTER TABLE zuxun_hotmoney_docs RENAME TO _zx_docs_old")
        old_cols = [r[1] for r in conn.execute("PRAGMA table_info(_zx_docs_old)")]
        scope_expr = ("COALESCE(scope,'游资')" if "scope" in old_cols else "'游资'")
        conn.execute("""CREATE TABLE zuxun_hotmoney_docs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            author TEXT NOT NULL,
            title TEXT,
            content TEXT,
            src_path TEXT,
            imported_at TEXT,
            scope TEXT DEFAULT '游资'
        )""")
        conn.execute(
            "INSERT INTO zuxun_hotmoney_docs"
            "(id,author,title,content,src_path,imported_at,scope)"
            " SELECT id,author,title,content,src_path,imported_at,"
            f"{scope_expr} FROM _zx_docs_old")
        conn.execute("DROP TABLE _zx_docs_old")
        conn.execute("DROP INDEX IF EXISTS idx_zx_docs_scope")
        conn.execute("CREATE UNIQUE INDEX idx_zx_docs_scope "
                     "ON zuxun_hotmoney_docs(scope, src_path)")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.isolation_level = None  # 迁移里手动控制事务
    conn.execute("""CREATE TABLE IF NOT EXISTS zuxun_hotmoney_docs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author TEXT NOT NULL,
        title TEXT,
        content TEXT,
        src_path TEXT,
        imported_at TEXT
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS zuxun_hotmoney_skills(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author TEXT NOT NULL,
        skill_content TEXT,
        doc_count INTEGER DEFAULT 0,
        version INTEGER DEFAULT 1,
        created_at TEXT
    )""")
    conn.commit()
    try:
        _migrate(conn)
    except Exception:
        conn.rollback()
        raise
    return conn


def infer_author(path: str, folder_mode: bool = False) -> str:
    """从文件名/文件夹名推断作者名。"""
    if folder_mode:
        return os.path.basename(os.path.dirname(path)).strip() or "未分组"
    base = os.path.splitext(os.path.basename(path))[0].strip()
    for sep in ("：", ":", "—", "-", "_", "·", " "):
        if sep in base:
            head = base.split(sep)[0].strip()
            if 1 < len(head) <= 14:
                return head
    parent = os.path.basename(os.path.dirname(path)).strip()
    return parent or "未分组"


def _doc_title(path: str) -> str:
    base = os.path.splitext(os.path.basename(path))[0].strip()
    if len(base) >= 3 and not any(base.lower().startswith(g) for g in _GENERIC):
        return base[:120]
    return base or "未命名文档"


# ── 图片识别（OCR）──
_IMG_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff",
             ".gif", ".heic")

_OCR_SWIFT = r'''
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count > 1 else { exit(2) }
let url = URL(fileURLWithPath: args[1])
guard let img = NSImage(contentsOf: url),
      let tiff = img.tiffRepresentation,
      let rep = NSBitmapImageRep(data: tiff),
      let cg = rep.cgImage else { exit(3) }
let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"]
req.usesLanguageCorrection = true
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
do {
    try handler.perform([req])
    if let obs = req.results {
        for o in obs {
            if let c = o.topCandidates(1).first { print(c.string) }
        }
    }
} catch { exit(4) }
'''

_OCR_STATE = {"checked": False, "exe": None}


def _ocr_exe():
    """获取（必要时编译）macOS Vision OCR 小工具，失败返回 None。"""
    if _OCR_STATE["checked"]:
        return _OCR_STATE["exe"]
    _OCR_STATE["checked"] = True
    cache = os.path.expanduser("~/Library/Caches/stockyidong_vision_ocr")
    exe = os.path.join(cache, "vision_ocr")
    try:
        os.makedirs(cache, exist_ok=True)
        if not os.path.exists(exe):
            src = os.path.join(cache, "vision_ocr.swift")
            with open(src, "w", encoding="utf-8") as f:
                f.write(_OCR_SWIFT)
            subprocess.run(["swiftc", "-O", "-o", exe, src],
                           check=True, capture_output=True, timeout=240)
        if os.path.exists(exe):
            _OCR_STATE["exe"] = exe
    except Exception:
        _OCR_STATE["exe"] = None
    return _OCR_STATE["exe"]


def is_image_path(path: str) -> bool:
    return str(path).lower().endswith(_IMG_EXTS)


def ocr_image(path: str) -> str:
    """图片 → 文字：优先 macOS Vision，降级 tesseract。"""
    exe = _ocr_exe()
    if exe:
        try:
            r = subprocess.run([exe, path], capture_output=True, text=True,
                               timeout=180)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
        except Exception:
            pass
    try:
        r = subprocess.run(
            ["tesseract", path, "stdout", "-l", "chi_sim+eng", "--psm", "3"],
            capture_output=True, text=True, timeout=180)
        if r.returncode == 0:
            return (r.stdout or "").strip()
    except Exception:
        pass
    return ""


def grab_clipboard_image() -> str:
    """读取剪贴板图片，保存为临时 PNG，返回路径；无图片返回空串。"""
    try:
        from PIL import ImageGrab
        im = ImageGrab.grabclipboard()
        if isinstance(im, list):
            for f in im:
                if is_image_path(str(f)) and os.path.exists(str(f)):
                    return str(f)
        elif im is not None:
            tmp = os.path.join(tempfile.gettempdir(),
                               f"zx_paste_{datetime.now():%Y%m%d_%H%M%S}.png")
            im.convert("RGB").save(tmp)
            return tmp
    except Exception:
        pass
    return ""


def _auto_title(text: str, author: str = "") -> str:
    """标题：第一句核心（≤14字）+ 作者（如有）+ 日期。"""
    t = re.sub(r"^[#>*\-\s　]+", "", (text or "").strip())
    t = re.sub(r"\s+", " ", t)
    core = re.split(r"[。！？!?\n\r;；,，:：]", t, maxsplit=1)[0].strip()
    core = re.sub(r'[\\/:*?"<>|]+', " ", core)[:14].strip(" -—·|")
    day = datetime.now().strftime("%Y-%m-%d")
    parts = [p for p in (core, (author or "").strip(), day) if p]
    return " ".join(parts) if core else f"粘贴内容 {day}"


def detect_author(text: str) -> str:
    """从正文里识别作者/来源署名，识别不到返回空串。"""
    m = re.search(
        r"(?:作者|撰文|文|来源|公众号)\s*[:：/|]\s*([^\s，,。；;：:|｜]{1,12})",
        text or "")
    return m.group(1).strip() if m else ""


def fetch_url_text(url: str) -> str:
    """抓取网页正文（适配公众号 / 常见资讯页）。"""
    import requests
    from bs4 import BeautifulSoup
    headers = {"User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")}
    r = requests.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding or "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "nav", "header",
                     "footer", "aside", "form", "iframe"]):
        tag.decompose()
    node = (soup.find(id="js_content") or soup.find("article")
            or soup.find("main") or soup.body or soup)
    lines = [ln.strip() for ln in node.get_text("\n").splitlines() if ln.strip()]
    body = "\n".join(lines)
    title = (title or "").strip()
    return (title + "\n\n" + body).strip() if title else body


# Skill 提取模型（咨询公司常用框架 + 文章/书籍拆解）
_MODEL_DIMS = {
    "通用要点": None,  # 使用各 Tab 的默认维度
    "金字塔原理": ["结论先行（核心主张）", "关键理由（3-5 条）", "事实与数据支撑",
                 "归类分组（MECE）", "逻辑递进关系", "应用建议", "边界与局限"],
    "鱼骨图(因果)": ["核心问题 / 结果", "人：参与者与能力", "法：方法与流程",
                   "料：信息与素材", "机：工具与环境", "测：指标与验证",
                   "根因排序", "对策与验证方式"],
    "5W2H": ["What 是什么", "Why 为什么", "Who 谁参与", "When 何时",
             "Where 场景", "How 怎么做", "How much 成本/幅度", "行动清单"],
    "SWOT": ["优势 S", "劣势 W", "机会 O", "威胁 T",
             "SO / WO / ST / WT 策略", "结论"],
    "MECE拆解": ["核心议题", "一级拆解", "二级拆解", "互斥性检查",
                "穷尽性检查", "关键假设", "验证方式"],
    "SCQA": ["S 情境", "C 冲突", "Q 问题", "A 答案 / 主张", "支撑论据",
             "行动建议"],
    "文章拆解": ["核心观点", "论据链", "案例与数据", "金句摘录",
               "可执行行动", "反方观点", "一句话总结"],
    "读书笔记": ["书籍主题", "作者与背景", "章节脉络", "核心概念",
               "重要金句", "个人应用", "一句话总结"],
    "咨询报告": ["背景与目标", "现状诊断", "关键发现", "原因分析",
               "方案建议", "实施路径", "风险与对策"],
}


def read_doc_or_image(path: str) -> str:
    """文档走 read_document；图片先 OCR 出文字。"""
    if is_image_path(path):
        return ocr_image(path)
    return read_document(path)


def _ai_fail_reason() -> str:
    """AI 调用失败时给出准确原因（限额 / 限速 / 代理未启动）。"""
    try:
        import requests
        d = requests.get("http://127.0.0.1:8787/health", timeout=2).json()
        if int(d.get("day_left", 1)) <= 0:
            return ("AI 日限额已用完（300 次/天），今天无法再调用。\n"
                    "可重启 AI 代理清零计数，或明天再用。")
        if int(d.get("min_left", 1)) <= 0:
            return "AI 触发分钟限速（30 次/分钟），请稍等 1 分钟再试。"
    except Exception:
        pass
    return "AI 无有效返回（检查 AI 代理 8787 是否在运行）。"


def _analysis_prompt(scope: str, items) -> str:
    """把文档/Skill 汇总成「延伸论述」提示词。"""
    body = ""
    for i, (title, content) in enumerate(items[:6], 1):
        body += f"\n### 资料{i}: {title}\n{(content or '')[:2500]}\n"
    return f"""你是资深的投资研究者。请基于以下资料写一篇结构化的延伸论述（Markdown）。

## 输出结构（每个用二级标题，开头配 emoji）：
1. 作者 / 书籍 / 资料来源介绍：介绍资料提到的作者、书籍、流派背景与地位
2. 核心观点梳理：把资料的关键主张提炼成 5-8 条
3. 引申论述：由核心观点延伸出的更深层逻辑、适用条件与边界
4. 结合 A 股实务的分析：如何落地到选股、择时、仓位与风控
5. 批判与风险：这些观点的局限、容易误用的地方
6. 延伸阅读与行动清单：推荐相关的作者/书籍/经典理论，并给出可执行清单

## 所属板块：{scope}
## 资料：
{body}

要求：论述要有自己的推理而不是复述原文；提到作者与书籍时给出准确的背景介绍；
若资料中信息不足，明确标注「资料未提及」，不要编造。"""


def _extract_prompt(author: str, docs, scope: str = SCOPE_DEFAULT,
                    model: str = "通用要点") -> str:
    art_text = ""
    for i, (title, content) in enumerate(docs[:12], 1):
        art_text += f"\n### 文章{i}: {title}\n{(content or '')[:1200]}\n"
    dims = (_MODEL_DIMS.get(model)
            or _SCOPE_DIMS.get(scope, _SCOPE_DIMS[SCOPE_DEFAULT]))
    dim_txt = "\n".join(f"{i}. {d}" for i, d in enumerate(dims, 1))
    style = ("" if model == "通用要点" else
             f"\n请严格按【{model}】的分析框架组织全文，各层级要逻辑严密、互不重叠；"
             "框架中不适用的项写「资料未提及」，不要删项。")
    return f"""请从以下【{author}】的资料中提取可复用的 Skill（Markdown）。{style}

## 提取维度（每项用二级标题）:
{dim_txt}

## 资料:
{art_text}

要求: 每条结论精炼可执行，标注来源文章编号，开头用 emoji。"""


def _parse_sections(content: str):
    """把 Markdown Skill 拆成 [(标题, [要点...]), ...]，用于图形化。"""
    secs, cur = [], None
    for raw in (content or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#"):
            if cur:
                secs.append(cur)
            cur = [re.sub(r"^#+\s*", "", s), []]
        elif cur is None:
            cur = ["核心要点", []]
            cur[1].append(re.sub(r"^[-*•]\s*", "", s))
        else:
            cur[1].append(re.sub(r"^[-*•]\s*", "", s))
    if cur:
        secs.append(cur)
    # 无小标题的纯文本 Skill：按每 3 条要点拆成多张卡片，图形化更清晰
    if len(secs) == 1 and len(secs[0][1]) > 4:
        bullets = secs[0][1]
        secs = [(f"要点 {i // 3 + 1}", bullets[i:i + 3])
                for i in range(0, len(bullets), 3)]
    return [(t, b) for t, b in secs if b][:8]


# ── 长图 / 图形绘制 ──
_FONT_CANDIDATES = ("/System/Library/Fonts/STHeiti Light.ttc",
                    "/System/Library/Fonts/Supplemental/Songti.ttc",
                    "/System/Library/Fonts/Hiragino Sans GB.ttc")


def _pil_font(size: int):
    from PIL import ImageFont
    for fp in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(fp, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wrap_for_pil(draw, text, font, max_w):
    lines = []
    for raw in (text or "").splitlines():
        if not raw.strip():
            lines.append("")
            continue
        cur = ""
        for ch in raw:
            if draw.textlength(cur + ch, font=font) <= max_w:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def render_text_png(path: str, author: str, content: str,
                    width: int = 1200, font_size: int = 22) -> None:
    """把 Skill 文本渲染成一张长图（PNG）。"""
    from PIL import Image, ImageDraw
    font = _pil_font(font_size)
    title_font = _pil_font(font_size + 8)
    pad, line_h = 40, int(font_size * 1.65)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    lines = _wrap_for_pil(tmp, content or "", font, width - pad * 2)
    height = pad * 2 + int((font_size + 8) * 2.2) + len(lines) * line_h
    img = Image.new("RGB", (width, max(height, 240)), "#FFFDF5")
    draw = ImageDraw.Draw(img)
    y = pad
    draw.text((pad, y), f"{author} · Skill", font=title_font,
              fill="#B71C1C")
    y += int((font_size + 8) * 2.0)
    for ln in lines:
        draw.text((pad, y), ln, font=font, fill="#263238")
        y += line_h
    img.save(path)


def render_graph_png(path: str, author: str, content: str,
                     width: int = 1400, scale: float = 1.0,
                     mode: str = "思维导图") -> None:
    """把 Skill 图形化结果渲染成长图（支持 PNG / JPG / PDF）。"""
    from PIL import Image, ImageDraw
    secs = _parse_sections(content)
    pad = int(32 * scale)
    f_title = _pil_font(int(24 * scale))
    f_sec = _pil_font(int(19 * scale))
    f_body = _pil_font(int(15 * scale))
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    def _snippet(bullets):
        return " · ".join(b for b in bullets if b)[:160]

    if mode == "思维导图":
        row_h = int(170 * scale)
        height = max(int(520 * scale), pad * 2 + row_h * max(1, len(secs)))
        img = Image.new("RGB", (width, height), "#FAFAFA")
        draw = ImageDraw.Draw(img)
        cw, ch = int(230 * scale), int(96 * scale)
        cy = height // 2
        draw.rounded_rectangle([pad, cy - ch // 2, pad + cw, cy + ch // 2],
                               radius=int(18 * scale), fill="#C62828")
        draw.text((pad + cw // 2, cy), author or "作者", font=f_title,
                  fill="white", anchor="mm")
        bx = pad + cw + int(70 * scale)
        bw = width - bx - pad
        for i, (title, bullets) in enumerate(secs):
            y = pad + i * row_h
            draw.line([pad + cw, cy, bx, y + row_h // 2],
                      fill="#90A4AE", width=max(2, int(3 * scale)))
            draw.rounded_rectangle(
                [bx, y, bx + bw, y + row_h - int(18 * scale)],
                radius=int(12 * scale),
                fill=_COLORS[i % len(_COLORS)], outline="#B0BEC5")
            draw.text((bx + 16, y + 12), f"{i + 1}. {title}",
                      font=f_sec, fill="#1A237E")
            for j, ln in enumerate(_wrap_for_pil(
                    draw, _snippet(bullets), f_body, bw - 32)[:4]):
                draw.text((bx + 16, y + int(48 * scale)
                           + j * int(24 * scale)),
                          ln, font=f_body, fill="#37474F")
        img.save(path)
        return

    head_h = int(58 * scale)
    line_step = int(26 * scale)
    body_off = int(40 * scale)

    if mode == "卡片流":
        cw = width - 2 * pad
        cards, y = [], pad + head_h
        for i, (title, bullets) in enumerate(secs):
            lines = _wrap_for_pil(tmp, _snippet(bullets), f_body,
                                  cw - int(40 * scale))
            h = body_off + len(lines) * line_step + int(12 * scale)
            cards.append((i, f"{i + 1}. {title}", lines, y, h))
            y += h + int(12 * scale)
        height = y + pad
        img = Image.new("RGB", (width, max(height, 300)), "#FAFAFA")
        draw = ImageDraw.Draw(img)
        draw.text((pad, pad), f"{author} · Skill", font=f_title,
                  fill="#B71C1C")
        for i, head, lines, y, h in cards:
            draw.rectangle([pad, y, pad + int(10 * scale), y + h],
                           fill=_COLORS[i % len(_COLORS)])
            draw.rounded_rectangle(
                [pad + int(10 * scale), y, pad + cw, y + h],
                radius=int(10 * scale), fill="white", outline="#CFD8DC")
            draw.text((pad + int(24 * scale), y + int(10 * scale)),
                      head, font=f_sec, fill="#1A237E")
            for j, ln in enumerate(lines):
                draw.text((pad + int(24 * scale),
                           y + body_off + j * line_step),
                          ln, font=f_body, fill="#37474F")
        img.save(path)
        return

    if mode == "时间轴":
        sx = pad + int(12 * scale)
        cx = sx + int(34 * scale)
        cw = width - cx - pad
        cards, y = [], pad + head_h
        for i, (title, bullets) in enumerate(secs):
            lines = _wrap_for_pil(tmp, _snippet(bullets), f_body,
                                  cw - int(32 * scale))
            h = body_off + len(lines) * line_step + int(14 * scale)
            cards.append((i, f"{i + 1}. {title}", lines, y, h))
            y += h + int(18 * scale)
        height = y + pad
        img = Image.new("RGB", (width, max(height, 300)), "#FAFAFA")
        draw = ImageDraw.Draw(img)
        draw.text((pad, pad), f"{author} · Skill", font=f_title,
                  fill="#B71C1C")
        if cards:
            draw.line([sx, cards[0][3], sx, cards[-1][3] + cards[-1][4]],
                      fill="#B0BEC5", width=max(2, int(4 * scale)))
        r = int(8 * scale)
        for i, head, lines, y, h in cards:
            cy = y + h // 2
            draw.ellipse([sx - r, cy - r, sx + r, cy + r],
                         fill=_COLORS[i % len(_COLORS)],
                         outline="#607D8B")
            draw.rounded_rectangle(
                [cx, y, cx + cw, y + h], radius=int(10 * scale),
                fill=_COLORS[i % len(_COLORS)], outline="#B0BEC5")
            draw.text((cx + int(16 * scale), y + int(10 * scale)),
                      head, font=f_sec, fill="#1A237E")
            for j, ln in enumerate(lines):
                draw.text((cx + int(16 * scale),
                           y + body_off + j * line_step),
                          ln, font=f_body, fill="#37474F")
        img.save(path)
        return

    # 网格看板
    gap = int(16 * scale)
    cw = (width - 2 * pad - gap) // 2
    items, y = [], pad + head_h
    row_h, row_cards = 0, []
    for i, (title, bullets) in enumerate(secs):
        lines = _wrap_for_pil(tmp, _snippet(bullets), f_body,
                              cw - int(32 * scale))
        h = body_off + len(lines) * line_step + int(14 * scale)
        row_cards.append((i, f"{i + 1}. {title}", lines, h))
        row_h = max(row_h, h)
        if len(row_cards) == 2:
            for k, c in enumerate(row_cards):
                items.append((c[0], c[1], c[2], pad + k * (cw + gap),
                              y, c[3]))
            y += row_h + gap
            row_cards, row_h = [], 0
    if row_cards:
        for k, c in enumerate(row_cards):
            items.append((c[0], c[1], c[2], pad + k * (cw + gap),
                          y, c[3]))
        y += row_h + gap
    height = y + pad
    img = Image.new("RGB", (width, max(height, 300)), "#FAFAFA")
    draw = ImageDraw.Draw(img)
    draw.text((pad, pad), f"{author} · Skill", font=f_title,
              fill="#B71C1C")
    for i, head, lines, x, y, h in items:
        draw.rounded_rectangle([x, y, x + cw, y + h],
                               radius=int(10 * scale),
                               fill=_COLORS[i % len(_COLORS)],
                               outline="#B0BEC5")
        draw.text((x + int(16 * scale), y + int(10 * scale)),
                  head, font=f_sec, fill="#1A237E")
        for j, ln in enumerate(lines):
            draw.text((x + int(16 * scale), y + body_off + j * line_step),
                      ln, font=f_body, fill="#37474F")
    img.save(path)


def _safe_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", (s or "skill").strip())[:60]


def draw_graph_on_canvas(cv, author: str, content: str,
                         scale: float = 1.0,
                         mode: str = "思维导图") -> None:
    """在 Tk Canvas 上绘制 Skill 图形（思维导图 / 卡片流 / 时间轴 / 网格）。"""
    cv.delete("all")
    try:
        W = max(cv.winfo_width(), int(760 * scale))
    except Exception:
        W = int(760 * scale)
    secs = _parse_sections(content)
    f_name = tkfont.Font(family="", size=max(10, int(15 * scale)),
                         weight="bold")
    f_sec = tkfont.Font(family="", size=max(9, int(13 * scale)),
                        weight="bold")
    f_body = tkfont.Font(family="", size=max(8, int(11 * scale)))
    name_lh = f_name.metrics("linespace")
    sec_lh = f_sec.metrics("linespace")
    body_lh = f_body.metrics("linespace")
    txt_pad = int(10 * scale)
    gap = int(12 * scale)
    pad = int(18 * scale)

    def _snippet(bullets):
        return " · ".join(b for b in bullets if b)[:140]

    def _measure(head, snippet, inner):
        inner = max(60, inner)
        t_lines = max(1, math.ceil(f_sec.measure(head) / inner))
        s_lines = max(1, math.ceil(f_body.measure(snippet) / inner))
        h = (t_lines * sec_lh + s_lines * body_lh + int(20 * scale))
        return t_lines, h

    def _card(x, y, w, i, head, snippet, t_lines, h):
        cv.create_rectangle(x, y, x + w, y + h,
                            fill=_COLORS[i % len(_COLORS)],
                            outline="#B0BEC5")
        cv.create_text(x + txt_pad, y + int(7 * scale), anchor="nw",
                       text=head, font=f_sec, fill="#1A237E",
                       width=max(40, w - 2 * txt_pad))
        cv.create_text(
            x + txt_pad,
            y + int(7 * scale) + t_lines * sec_lh + int(3 * scale),
            anchor="nw", font=f_body, fill="#37474F", text=snippet,
            width=max(40, w - 2 * txt_pad))

    if mode == "卡片流":
        cw_ = W - 2 * pad
        cv.create_text(pad, pad, anchor="nw", font=f_name, fill="#B71C1C",
                       text=f"🕸 {author} · Skill", width=cw_)
        y = pad + name_lh + int(16 * scale)
        for i, (title, bullets) in enumerate(secs):
            head, snip = f"{i + 1}. {title}", _snippet(bullets)
            t_lines, h = _measure(head, snip, cw_ - 2 * txt_pad - 8)
            cv.create_rectangle(pad, y, pad + int(8 * scale), y + h,
                                fill="#78909C", outline="")
            _card(pad + int(8 * scale), y, cw_ - int(8 * scale),
                  i, head, snip, t_lines, h)
            y += h + gap
        total_h = y + pad
        cv.configure(scrollregion=(0, 0, W, total_h))
        return

    if mode == "时间轴":
        sx = pad + int(10 * scale)
        cx = sx + int(34 * scale)
        cw_ = W - cx - pad
        cv.create_text(pad, pad, anchor="nw", font=f_name, fill="#B71C1C",
                       text=f"🕸 {author} · Skill", width=W - 2 * pad)
        y = pad + name_lh + int(16 * scale)
        items = []
        for i, (title, bullets) in enumerate(secs):
            head, snip = f"{i + 1}. {title}", _snippet(bullets)
            t_lines, h = _measure(head, snip, cw_ - 2 * txt_pad - 8)
            items.append((i, head, snip, t_lines, h, y))
            y += h + int(18 * scale)
        if items:
            cv.create_line(sx, items[0][5], sx,
                           items[-1][5] + items[-1][4],
                           fill="#B0BEC5", width=max(2, int(4 * scale)))
        r = int(9 * scale)
        for i, head, snip, t_lines, h, y in items:
            cy = y + h // 2
            cv.create_oval(sx - r, cy - r, sx + r, cy + r,
                           fill=_COLORS[i % len(_COLORS)],
                           outline="#607D8B")
            _card(cx, y, cw_, i, head, snip, t_lines, h)
        cv.configure(scrollregion=(0, 0, W, y + pad))
        return

    if mode == "网格看板":
        g = int(16 * scale)
        cw_ = (W - 2 * pad - g) // 2
        cv.create_text(pad, pad, anchor="nw", font=f_name, fill="#B71C1C",
                       text=f"🕸 {author} · Skill", width=W - 2 * pad)
        y = pad + name_lh + int(16 * scale)
        row, row_h = [], 0
        for i, (title, bullets) in enumerate(secs):
            head, snip = f"{i + 1}. {title}", _snippet(bullets)
            t_lines, h = _measure(head, snip, cw_ - 2 * txt_pad - 8)
            row.append((i, head, snip, t_lines, h))
            row_h = max(row_h, h)
            if len(row) == 2:
                for k, (ci, ch_, cs, ct, chh) in enumerate(row):
                    _card(pad + k * (cw_ + g), y, cw_, ci, ch_, cs, ct,
                          chh)
                y += row_h + g
                row, row_h = [], 0
        if row:
            for k, (ci, ch_, cs, ct, chh) in enumerate(row):
                _card(pad + k * (cw_ + g), y, cw_, ci, ch_, cs, ct, chh)
            y += row_h + g
        cv.configure(scrollregion=(0, 0, W, y + pad))
        return

    # ── 思维导图（默认） ──
    x0 = int(24 * scale)
    cw = int(165 * scale)
    bx = x0 + cw + int(56 * scale)
    bw = max(int(360 * scale), W - bx - int(70 * scale))
    inner = bw - 2 * txt_pad - 8
    cards = []
    y = int(26 * scale)
    for i, (title, bullets) in enumerate(secs):
        head, snip = f"{i + 1}. {title}", _snippet(bullets)
        t_lines, h = _measure(head, snip, inner)
        cards.append((i, head, snip, y, h, t_lines))
        y += h + gap
    total_h = max(int(240 * scale), y + int(10 * scale))
    cy = total_h // 2
    name_lines = max(1, math.ceil(f_name.measure(author or "作者")
                                  / max(1, cw - 16)))
    ch = max(int(60 * scale), name_lines * name_lh + int(20 * scale))
    cv.create_oval(x0, cy - ch // 2, x0 + cw, cy + ch // 2,
                   fill="#C62828", outline="#8E0000", width=2)
    cv.create_text(x0 + cw // 2, cy, text=author or "作者",
                   fill="white", font=f_name, width=cw - 16)
    for i, head, snip, cyi, h, t_lines in cards:
        cv.create_line(x0 + cw, cy, bx, cyi + h // 2,
                       fill="#90A4AE", width=2, smooth=True)
        _card(bx, cyi, bw, i, head, snip, t_lines, h)
    cv.configure(scrollregion=(0, 0, W, total_h + int(10 * scale)))


def build_hotmoney_tab(parent, root, scope: str = SCOPE_DEFAULT):
    """构建「导入文档 → 批量提取 Skill」Tab（游资/书籍/学习/大V微信共用）。"""
    status_var = tk.StringVar(
        value=f"就绪：导入文件夹/选文件 → 选中后按「分组」方式提取 Skill（{scope}）")
    cur_skill = {"author": "", "content": "", "iid": ""}
    graph_ready = {"flag": False}

    # ── 顶部工具条 ──
    bar = tk.Frame(parent, bg="#37474F")
    bar.pack(fill=tk.X)
    for text, color, cmd in (
            ("📁 文件夹", "#1565C0", lambda: _import(True)),
            ("📄 选文件", "#2E7D32", lambda: _import(False)),
            ("🖼 图片", "#00838F", lambda: _import_images()),
            ("📋 粘贴图片", "#5D4037", lambda: _paste_image()),
            ("📝 粘贴文字/网址", "#6A1B9A", lambda: _paste_text_url()),
            ("🧠 提取Skill", "#EF6C00", lambda: _extract()),
            ("🗑 删除", "#C62828", lambda: _delete())):

        def _wrap(c=cmd):
            try:
                c()
            except Exception as e:
                messagebox.showerror("出错了", str(e), parent=root)
        tk.Button(bar, text=text, bg="#FFFFFF", fg="black",
                  activebackground="#F5F5F5", highlightbackground=color,
                  highlightthickness=2, bd=1, relief=tk.FLAT, cursor="hand2",
                  font=("", 10, "bold"), padx=6, command=_wrap).pack(
            side=tk.LEFT, padx=4, pady=4)
    tk.Label(bar, text="分组:", bg="#37474F", fg="#FFD54F",
             font=("", 10, "bold")).pack(side=tk.LEFT, padx=(10, 2))
    group_var = tk.StringVar(value="按作者")
    ttk.Combobox(bar, textvariable=group_var, width=9, state="readonly",
                 font=("", 10),
                 values=("按作者", "按文件", "按导入时段")).pack(
        side=tk.LEFT, padx=(0, 6), pady=4)
    tk.Label(bar, text="模型:", bg="#37474F", fg="#FFD54F",
             font=("", 10, "bold")).pack(side=tk.LEFT, padx=(4, 2))
    model_var = tk.StringVar(value="通用要点")
    ttk.Combobox(bar, textvariable=model_var, width=12, state="readonly",
                 font=("", 10),
                 values=tuple(_MODEL_DIMS)).pack(
        side=tk.LEFT, padx=(0, 6), pady=4)
    tk.Label(bar, textvariable=status_var, bg="#37474F", fg="#B0BEC5",
             font=("", 9), anchor="w").pack(side=tk.LEFT, fill=tk.X,
                                            expand=True, padx=8)

    # ── 第二行: 保存 / 导出 ──
    save_bar = tk.Frame(parent, bg="#37474F")
    save_bar.pack(fill=tk.X)
    tk.Label(save_bar, text="💾 保存:", bg="#37474F", fg="#FFD54F",
             font=("", 10, "bold")).pack(side=tk.LEFT, padx=(8, 2))
    for text, color, cmd in (
            ("Word", "#1565C0", lambda: _save_file("word")),
            ("PDF", "#C62828", lambda: _save_file("pdf")),
            ("图形长图", "#6A1B9A", lambda: _save_png("graph")),
            ("文本长图", "#6A1B9A", lambda: _save_png("text")),
            ("批量导出(选中)", "#2E7D32", lambda: _batch_export())):
        def _wrap(c=cmd):
            try:
                c()
            except Exception as e:
                messagebox.showerror("保存失败", str(e), parent=root)
        tk.Button(save_bar, text=text, bg="#FFFFFF", fg="black",
                  activebackground="#F5F5F5", highlightbackground=color,
                  highlightthickness=2, bd=1, relief=tk.FLAT, cursor="hand2",
                  font=("", 10), padx=5, command=_wrap).pack(
            side=tk.LEFT, padx=3, pady=3)
    tk.Label(save_bar, text="💡 双击下方「图形化 / 文本」可弹窗最大化，字号可调",
             bg="#37474F", fg="#90A4AE", font=("", 9)).pack(
        side=tk.RIGHT, padx=8)

    # ── 左右分栏 ──
    paned = ttk.PanedWindow(parent, orient=tk.HORIZONTAL)
    paned.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # 左: 文档列表
    left = ttk.LabelFrame(paned, text=f"📚 已导入文档（{scope}·双击查看原文·Cmd+V 粘贴图片）",
                          padding=3)
    paned.add(left, weight=2)
    doc_tree = ttk.Treeview(left, columns=("author", "title", "chars", "time"),
                            show="headings")
    for c, t, w in (("author", "作者", 90), ("title", "文档标题", 260),
                    ("chars", "字数", 60), ("time", "导入时间", 110)):
        doc_tree.heading(c, text=t)
        doc_tree.column(c, width=w, anchor="center" if c != "title" else "w")
    doc_tree.tag_configure("odd", background="#F5F5F5")
    dvs = ttk.Scrollbar(left, orient=tk.VERTICAL, command=doc_tree.yview)
    doc_tree.configure(yscrollcommand=dvs.set)
    doc_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    dvs.pack(side=tk.RIGHT, fill=tk.Y)

    # 右: Skill 列表 + 图形/文本
    right = ttk.PanedWindow(paned, orient=tk.VERTICAL)
    paned.add(right, weight=3)

    sk_box = ttk.LabelFrame(right, text=f"🧠 已提取 Skill（{scope}·点选查看）", padding=3)
    right.add(sk_box, weight=1)
    sk_tree = ttk.Treeview(sk_box, columns=("author", "ver", "chars", "time"),
                           show="headings", height=6)
    for c, t, w in (("author", "Skill 名称", 130), ("ver", "版本", 50),
                    ("chars", "字数", 60), ("time", "时间", 130)):
        sk_tree.heading(c, text=t)
        sk_tree.column(c, width=w, anchor="center" if c != "author" else "w")
    svs = ttk.Scrollbar(sk_box, orient=tk.VERTICAL, command=sk_tree.yview)
    sk_tree.configure(yscrollcommand=svs.set)
    sk_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    svs.pack(side=tk.RIGHT, fill=tk.Y)

    view_nb = ttk.Notebook(right)
    right.add(view_nb, weight=3)

    # 图形化视图
    graph_fr = ttk.Frame(view_nb)
    view_nb.add(graph_fr, text=" 🕸 图形化 ")
    gbar = tk.Frame(graph_fr, bg="#ECEFF1")
    gbar.pack(fill=tk.X)
    tk.Label(gbar, text="🖼 模式:", bg="#ECEFF1", fg="#37474F",
             font=("", 10, "bold")).pack(side=tk.LEFT, padx=(8, 2))
    mode_var = tk.StringVar(value=graph_mode["v"])
    mode_cb = ttk.Combobox(gbar, textvariable=mode_var, values=GRAPH_MODES,
                           state="readonly", width=9, font=("", 10))
    mode_cb.pack(side=tk.LEFT, padx=2, pady=2)
    tk.Label(gbar, text="思维导图 / 卡片流 / 时间轴 / 网格看板", bg="#ECEFF1",
             fg="#78909C", font=("", 9)).pack(side=tk.LEFT, padx=6)
    canvas = tk.Canvas(graph_fr, bg="#FAFAFA", highlightthickness=0)
    cvs = ttk.Scrollbar(graph_fr, orient=tk.VERTICAL, command=canvas.yview)
    canvas.configure(yscrollcommand=cvs.set)
    cvs.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # 文本视图
    text_fr = ttk.Frame(view_nb)
    view_nb.add(text_fr, text=" 📄 文本 ")
    sk_text = scrolledtext.ScrolledText(text_fr, wrap=tk.WORD,
                                        font=("PingFang SC", 11),
                                        bg="#FFF8E1", padx=8, pady=6)
    sk_text.pack(fill=tk.BOTH, expand=True)
    sk_text.insert("1.0", "导入文档后，选中多个文件点「🧠 提取Skill」，即可按作者生成 Skill。")
    sk_text.config(state=tk.DISABLED)

    # 延伸分析视图
    an_fr = ttk.Frame(view_nb)
    view_nb.add(an_fr, text=" 📝 延伸分析 ")
    an_bar = tk.Frame(an_fr, bg="#ECEFF1")
    an_bar.pack(fill=tk.X)
    an_text = scrolledtext.ScrolledText(an_fr, wrap=tk.WORD,
                                        font=("PingFang SC", 11),
                                        bg="#F1F8E9", padx=8, pady=6)
    an_text.pack(fill=tk.BOTH, expand=True)
    an_text.insert(
        "1.0", "选中左侧文档（或右侧 Skill）→ 点「🧠 生成延伸分析」，"
               "AI 会输出：作者/书籍介绍、核心观点、引申论述、A股实务分析、"
               "批判与风险、延伸阅读。")
    an_text.config(state=tk.DISABLED)
    an_cache = {"title": "", "content": ""}

    # ── 图形绘制 ──
    def _draw_graph(author, content):
        draw_graph_on_canvas(canvas, author, content, 1.0,
                             mode_var.get())

    def _render_current(_e=None):
        if cur_skill["content"]:
            _draw_graph(cur_skill["author"], cur_skill["content"])

    def _on_mode(_e=None):
        graph_mode["v"] = mode_var.get()
        _render_current()
        canvas.yview_moveto(0)

    mode_cb.bind("<<ComboboxSelected>>", _on_mode)
    canvas.bind("<Configure>", _render_current)

    # ── 数据刷新 ──
    def _refresh_docs():
        for iid in doc_tree.get_children():
            doc_tree.delete(iid)
        conn = _db()
        rows = conn.execute(
            "SELECT id, author, title, LENGTH(content), imported_at "
            "FROM zuxun_hotmoney_docs WHERE scope=? "
            "ORDER BY author, id DESC", (scope,)).fetchall()
        conn.close()
        for i, (did, author, title, chars, imp) in enumerate(rows):
            doc_tree.insert("", "end", iid=str(did),
                            values=(author, title, chars or 0, imp or ""),
                            tags=("odd",) if i % 2 else ())
        status_var.set(f"📚 文档 {len(rows)} 篇 · 可多选后提取 Skill")

    def _refresh_skills(keep_author=None):
        for iid in sk_tree.get_children():
            sk_tree.delete(iid)
        conn = _db()
        rows = conn.execute(
            "SELECT id, author, version, LENGTH(skill_content), created_at "
            "FROM zuxun_hotmoney_skills WHERE scope=? "
            "ORDER BY id DESC", (scope,)).fetchall()
        conn.close()
        for sid, author, ver, chars, ct in rows:
            sk_tree.insert("", "end", iid=str(sid),
                           values=(author, f"v{ver}", chars or 0, (ct or "")[:16]))
        if keep_author:
            for iid in sk_tree.get_children():
                if sk_tree.item(iid, "values")[0] == keep_author:
                    sk_tree.selection_set(iid)
                    sk_tree.see(iid)
                    _on_skill_select()
                    break

    def _load_skill(iid):
        conn = _db()
        row = conn.execute(
            "SELECT author, skill_content FROM zuxun_hotmoney_skills "
            "WHERE id=? AND scope=?", (int(iid), scope)).fetchone()
        conn.close()
        if not row:
            return False
        cur_skill["author"], cur_skill["content"] = row[0], row[1] or ""
        cur_skill["iid"] = str(iid)
        sk_text.config(state=tk.NORMAL)
        sk_text.delete("1.0", tk.END)
        sk_text.insert("1.0", cur_skill["content"])
        sk_text.config(state=tk.DISABLED)
        _draw_graph(cur_skill["author"], cur_skill["content"])
        return True

    def _on_skill_select(_e=None):
        sel = sk_tree.selection()
        if sel:
            _load_skill(sel[0])

    sk_tree.bind("<<TreeviewSelect>>", _on_skill_select)

    # ── 保存：文件 / 长图 / 批量 ──
    def _selected_skills():
        sel = sk_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在右侧选中 Skill（可按住 Cmd 多选）",
                                parent=root)
            return []
        conn = _db()
        rows = []
        try:
            for iid in sel:
                r = conn.execute(
                    "SELECT author, version, skill_content "
                    "FROM zuxun_hotmoney_skills WHERE id=? AND scope=?",
                    (int(iid), scope)).fetchone()
                if r:
                    rows.append(r)
        finally:
            conn.close()
        return rows

    def _save_file(kind):
        rows = _selected_skills()
        if not rows:
            return
        author = rows[0][0] if len(rows) == 1 else f"{scope}Skill合集"
        ext = ".docx" if kind == "word" else ".pdf"
        path = filedialog.asksaveasfilename(
            parent=root, title=f"保存 Skill 为 {'Word' if kind == 'word' else 'PDF'}",
            defaultextension=ext,
            initialfile=f"{_safe_name(author)}-Skill-{datetime.now():%Y%m%d}{ext}",
            filetypes=[("Word 文档", "*.docx")] if kind == "word"
            else [("PDF 文件", "*.pdf")])
        if not path:
            return
        items = [(f"{a} Skill v{v}", c or "", "") for a, v, c in rows]
        from ui.tab_wechat_vv import export_rows_to_docx, export_rows_to_pdf
        if kind == "word":
            export_rows_to_docx(path, f"A股祖训·{scope}Skill", items)
        else:
            export_rows_to_pdf(path, f"A股祖训·{scope}Skill", items)
        messagebox.showinfo("✅ 保存成功",
                            f"已保存 {len(items)} 个 Skill 到:\n{path}", parent=root)

    def _save_png(kind):
        rows = _selected_skills()
        if not rows:
            return
        author, _ver, content = rows[0]
        path = filedialog.asksaveasfilename(
            parent=root, title="保存 Skill 长图", defaultextension=".png",
            initialfile=f"{_safe_name(author)}-Skill-{datetime.now():%Y%m%d}.png",
            filetypes=[("PNG 图片", "*.png"), ("JPEG 图片", "*.jpg"),
                       ("PDF 文件", "*.pdf")])
        if not path:
            return
        if kind == "graph":
            render_graph_png(path, author, content, width=1600, scale=1.2,
                             mode=mode_var.get())
        else:
            render_text_png(path, author, content, width=1400, font_size=24)
        messagebox.showinfo("✅ 保存成功", f"长图已保存到:\n{path}", parent=root)

    def _batch_export():
        rows = _selected_skills()
        if not rows:
            return
        folder = filedialog.askdirectory(parent=root,
                                         title="选择批量导出文件夹（Word + 图形长图）")
        if not folder:
            return
        from ui.tab_wechat_vv import export_rows_to_docx
        n = 0
        for author, ver, content in rows:
            base = os.path.join(folder, f"{_safe_name(author)}_v{ver}")
            try:
                export_rows_to_docx(base + ".docx", f"A股祖训·{scope}Skill",
                                    [(f"{author} Skill v{ver}", content or "", "")])
                render_graph_png(base + ".png", author, content,
                                 width=1600, scale=1.2,
                                 mode=mode_var.get())
                n += 1
            except Exception:
                continue
        messagebox.showinfo("📦 批量导出",
                            f"已导出 {n}/{len(rows)} 个 Skill\n每个含 .docx + .png\n{folder}",
                            parent=root)

    # ── 双击最大化弹窗 ──
    def _popup_graph():
        if not cur_skill["content"]:
            messagebox.showinfo("提示", "请先选择一个 Skill", parent=root)
            return
        dlg = tk.Toplevel(root)
        sw, sh = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
        dlg.geometry(f"{int(sw * 0.9)}x{int(sh * 0.86)}+"
                     f"{int(sw * 0.05)}+{int(sh * 0.05)}")
        dlg.configure(bg="#FAFAFA")

        def _sync_title():
            items = sk_tree.get_children()
            cur = cur_skill.get("iid")
            pos = items.index(cur) + 1 if cur in items else 0
            dlg.title(f"🕸 {cur_skill['author']} · Skill 图形化"
                      f"  ({pos}/{len(items)})")

        top = tk.Frame(dlg, bg="#ECEFF1")
        top.pack(fill=tk.X)

        def _step(delta):
            items = sk_tree.get_children()
            if not items:
                return
            cur = cur_skill.get("iid")
            idx = items.index(cur) if cur in items else 0
            iid = items[(idx + delta) % len(items)]
            _load_skill(iid)
            try:
                sk_tree.selection_set(iid)
                sk_tree.see(iid)
            except Exception:
                pass
            _sync_title()
            _redraw()

        tk.Button(top, text="◀ 上一个", bg="white", fg="black",
                  relief=tk.FLAT, command=lambda: _step(-1)).pack(
            side=tk.LEFT, padx=(8, 2), pady=3)
        tk.Button(top, text="下一个 ▶", bg="white", fg="black",
                  relief=tk.FLAT, command=lambda: _step(1)).pack(
            side=tk.LEFT, padx=2, pady=3)

        tk.Label(top, text="  🖼 模式:", bg="#ECEFF1",
                 font=("", 11)).pack(side=tk.LEFT, padx=(8, 2))
        mode_p = tk.StringVar(value=mode_var.get())
        mode_cb_p = ttk.Combobox(top, textvariable=mode_p,
                                 values=GRAPH_MODES, state="readonly",
                                 width=9)
        mode_cb_p.pack(side=tk.LEFT, padx=2, pady=3)

        tk.Label(top, text="  🔤 缩放:", bg="#ECEFF1",
                 font=("", 11)).pack(side=tk.LEFT, padx=(12, 2))
        scale_var = tk.DoubleVar(value=1.25)
        cv = tk.Canvas(dlg, bg="#FAFAFA", highlightthickness=0)
        xs = ttk.Scrollbar(dlg, orient=tk.HORIZONTAL, command=cv.xview)
        ys = ttk.Scrollbar(dlg, orient=tk.VERTICAL, command=cv.yview)
        cv.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
        ys.pack(side=tk.RIGHT, fill=tk.Y)
        xs.pack(side=tk.BOTTOM, fill=tk.X)
        cv.pack(fill=tk.BOTH, expand=True)

        def _redraw(_e=None):
            draw_graph_on_canvas(cv, cur_skill["author"],
                                 cur_skill["content"], scale_var.get(),
                                 mode_p.get())

        def _change_mode(_e=None):
            graph_mode["v"] = mode_p.get()
            mode_var.set(mode_p.get())
            _render_current()
            _redraw()
            cv.yview_moveto(0)

        mode_cb_p.bind("<<ComboboxSelected>>", _change_mode)
        for s in (0.8, 1.0, 1.25, 1.5, 1.8):
            tk.Button(top, text=str(s), width=4, bg="white", fg="black",
                      command=lambda v=s: (scale_var.set(v), _redraw())
                      ).pack(side=tk.LEFT, padx=2, pady=3)

        def _save():
            author = cur_skill["author"]
            path = filedialog.asksaveasfilename(
                parent=dlg, title="保存为长图", defaultextension=".png",
                initialfile=f"{_safe_name(author)}-Skill.png",
                filetypes=[("PNG 图片", "*.png"), ("JPEG 图片", "*.jpg"),
                           ("PDF 文件", "*.pdf")])
            if not path:
                return
            render_graph_png(path, author, cur_skill["content"], width=1800,
                             scale=max(1.2, scale_var.get()),
                             mode=mode_p.get())
            messagebox.showinfo("✅ 已保存", path, parent=dlg)

        tk.Button(top, text="🖼 保存长图", bg="white", fg="black",
                  highlightbackground="#6A1B9A", highlightthickness=2,
                  relief=tk.FLAT, command=_save).pack(side=tk.RIGHT, padx=4)
        tk.Button(top, text="关闭", bg="white", fg="black",
                  relief=tk.FLAT, command=dlg.destroy).pack(side=tk.RIGHT,
                                                            padx=4)
        cv.bind("<Configure>", _redraw)
        dlg.bind("<Left>", lambda _e: _step(-1))
        dlg.bind("<Right>", lambda _e: _step(1))
        _sync_title()
        dlg.after(60, _redraw)
        dlg.focus_set()

    def _popup_text():
        if not cur_skill["content"]:
            messagebox.showinfo("提示", "请先选择一个 Skill", parent=root)
            return
        author, content = cur_skill["author"], cur_skill["content"]
        dlg = tk.Toplevel(root)
        dlg.title(f"📄 {author} · Skill 文本（最大化）")
        sw, sh = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
        dlg.geometry(f"{int(sw * 0.9)}x{int(sh * 0.86)}+"
                     f"{int(sw * 0.05)}+{int(sh * 0.05)}")
        top = tk.Frame(dlg, bg="#ECEFF1")
        top.pack(fill=tk.X)
        size_var = tk.IntVar(value=18)
        bg_var = tk.StringVar(value="#FFF8E1")
        txt = scrolledtext.ScrolledText(dlg, wrap=tk.WORD,
                                        font=("PingFang SC", size_var.get()),
                                        bg=bg_var.get(), padx=14, pady=10)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", content)

        def _apply(*_a):
            fg = "#ECEFF1" if bg_var.get() == "#263238" else "#263238"
            txt.configure(font=("PingFang SC", size_var.get()),
                          bg=bg_var.get(), fg=fg)
        tk.Label(top, text="🔤 字号:", bg="#ECEFF1",
                 font=("", 11)).pack(side=tk.LEFT, padx=(10, 2))
        for s in (14, 16, 18, 22, 26, 30):
            tk.Button(top, text=str(s), width=3, bg="white", fg="black",
                      command=lambda v=s: (size_var.set(v), _apply())
                      ).pack(side=tk.LEFT, padx=1, pady=3)
        tk.Button(top, text="A-", bg="white", fg="black",
                  command=lambda: (size_var.set(max(10, size_var.get() - 2)),
                                   _apply())).pack(side=tk.LEFT, padx=(6, 1))
        tk.Button(top, text="A+", bg="white", fg="black",
                  command=lambda: (size_var.set(size_var.get() + 2),
                                   _apply())).pack(side=tk.LEFT, padx=1)
        tk.Label(top, text="  背景:", bg="#ECEFF1").pack(side=tk.LEFT,
                                                          padx=(10, 2))
        for c in ("#FFF8E1", "#FFFFFF", "#E8F5E9", "#E3F2FD", "#263238"):
            tk.Button(top, bg=c, width=2, relief=tk.RAISED, bd=1,
                      command=lambda col=c: (bg_var.set(col), _apply())
                      ).pack(side=tk.LEFT, padx=1)

        def _save(kind):
            ext = {"word": ".docx", "pdf": ".pdf", "png": ".png"}[kind]
            path = filedialog.asksaveasfilename(
                parent=dlg, title="保存 Skill", defaultextension=ext,
                initialfile=f"{_safe_name(author)}-Skill{ext}",
                filetypes=[("文件", f"*{ext}")])
            if not path:
                return
            if kind == "word":
                from ui.tab_wechat_vv import export_rows_to_docx
                export_rows_to_docx(path, f"A股祖训·{scope}Skill",
                                    [(f"{author} Skill", content, "")])
            elif kind == "pdf":
                from ui.tab_wechat_vv import export_rows_to_pdf
                export_rows_to_pdf(path, f"A股祖训·{scope}Skill",
                                   [(f"{author} Skill", content, "")])
            else:
                render_text_png(path, author, content, width=1400,
                                font_size=size_var.get() + 4)
            messagebox.showinfo("✅ 已保存", path, parent=dlg)

        for text, kind in (("💾 Word", "word"), ("💾 PDF", "pdf"),
                           ("🖼 长图", "png")):
            tk.Button(top, text=text, bg="white", fg="black",
                      highlightbackground="#1565C0", highlightthickness=2,
                      relief=tk.FLAT,
                      command=lambda k=kind: _save(k)).pack(side=tk.RIGHT,
                                                            padx=3)
        tk.Button(top, text="关闭", bg="white", fg="black", relief=tk.FLAT,
                  command=dlg.destroy).pack(side=tk.RIGHT, padx=4)

    canvas.bind("<Double-1>", lambda _e: _popup_graph())
    sk_text.bind("<Double-1>", lambda _e: _popup_text())

    # ── 导入（文档 + 图片）──
    def _run_import(paths, folder_mode=False, author_hint="", title_hint="",
                    auto_title=False):
        total = len(paths)
        imgs = sum(1 for p in paths if is_image_path(p))
        status_var.set(f"⏳ 正在导入 0/{total} ..."
                       + ("（图片自动 OCR 识别文字）" if imgs else ""))

        def _bg():
            if imgs:
                root.after(0, lambda: status_var.set(
                    "⏳ 首次识别图片，正在准备 OCR 引擎（约几秒）…"))
                _ocr_exe()
            ok = skip = fail = 0
            errs = []
            conn = _db()
            batch_ts = datetime.now().strftime("%Y-%m-%d %H:%M")
            try:
                for i, p in enumerate(paths, 1):
                    try:
                        if is_image_path(p):
                            content = ocr_image(p)
                            if not (content or "").strip():
                                raise RuntimeError("未能识别出文字")
                        else:
                            content = read_document(p)
                        author = author_hint or infer_author(
                            p, folder_mode=folder_mode)
                        title = title_hint or _doc_title(p)
                        if auto_title:
                            real = detect_author(content)
                            if real:
                                author = real
                            title = _auto_title(content, real)
                        elif is_image_path(p) and not title_hint:
                            title = (content[:24].replace("\n", " ").strip()
                                     or title)
                        cur = conn.execute(
                            "INSERT OR IGNORE INTO zuxun_hotmoney_docs"
                            "(author,title,content,src_path,imported_at,scope)"
                            " VALUES(?,?,?,?,?,?)",
                            (author, title, content, p, batch_ts, scope))
                        if cur.rowcount:
                            ok += 1
                        else:
                            skip += 1
                        conn.commit()
                    except Exception as e:
                        fail += 1
                        errs.append(f"{os.path.basename(p)}: {str(e)[:40]}")
                    root.after(0, lambda i=i: status_var.set(
                        f"⏳ 正在导入 {i}/{total} ..."))
            finally:
                conn.close()

            def _done():
                _refresh_docs()
                msg = f"✅ 导入完成：成功 {ok} · 重复跳过 {skip} · 失败 {fail}"
                if errs:
                    msg += "\n" + "\n".join(errs[:5])
                status_var.set(msg)
                messagebox.showinfo("📥 导入结果", msg, parent=root)
            root.after(0, _done)

        threading.Thread(target=_bg, daemon=True).start()

    def _import(folder_mode):
        if folder_mode:
            folder = filedialog.askdirectory(parent=root,
                                             title="选择文件夹（含 Word/PDF/图片）")
            if not folder:
                return
            paths = []
            for dirpath, _dirs, files in os.walk(folder):
                for f in files:
                    if f.lower().endswith(_DOC_EXTS + _IMG_EXTS):
                        paths.append(os.path.join(dirpath, f))
            if not paths:
                messagebox.showinfo("提示", "该文件夹下没有 Word/PDF/图片", parent=root)
                return
        else:
            picked = filedialog.askopenfilenames(
                parent=root, title="批量选择 Word / PDF / 图片（可多选）",
                filetypes=[("全部支持", "*.docx *.doc *.pdf *.txt *.md "
                                       "*.png *.jpg *.jpeg *.webp *.bmp"),
                           ("Word", "*.docx *.doc"), ("PDF", "*.pdf"),
                           ("文本", "*.txt *.md"),
                           ("图片", "*.png *.jpg *.jpeg *.webp *.bmp"),
                           ("全部", "*.*")])
            if not picked:
                return
            paths = list(picked)
        _run_import(paths, folder_mode=folder_mode)

    def _import_images():
        picked = filedialog.askopenfilenames(
            parent=root, title="批量选择图片（可多选，自动识别文字）",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
                       ("全部", "*.*")])
        if not picked:
            return
        _run_import(list(picked))

    def _paste_image():
        p = grab_clipboard_image()
        if not p:
            messagebox.showinfo("提示", "剪贴板里没有图片，请先截图或复制图片",
                                parent=root)
            return
        _run_import([p], author_hint="粘贴图片", auto_title=True)

    # ── 粘贴文字 / 网址 ──
    def _save_pasted(content, author, key):
        real = detect_author(content)
        if real:
            author = real
        title = _auto_title(content, real)
        conn = _db()
        cur = conn.execute(
            "INSERT OR IGNORE INTO zuxun_hotmoney_docs"
            "(author,title,content,src_path,imported_at,scope)"
            " VALUES(?,?,?,?,?,?)",
            (author, title, content, key,
             datetime.now().strftime("%Y-%m-%d %H:%M"), scope))
        conn.commit()
        conn.close()
        _refresh_docs()
        if cur.rowcount:
            status_var.set(f"✅ 已保存：{title}")
        else:
            status_var.set("ℹ️ 相同内容已存在，未重复导入")

    def _paste_text_url():
        dlg = tk.Toplevel(root)
        dlg.title("📝 粘贴文字 / 网址")
        dlg.geometry("980x720")
        dlg.configure(bg="#FFFDF5")
        tk.Label(dlg, text="① 直接粘贴正文文字；② 或只粘贴一个网址（http/https），"
                           "自动抓取网页正文后入库",
                 bg="#FFFDF5", fg="#37474F",
                 font=("", 12, "bold")).pack(anchor="w", padx=10, pady=(10, 4))
        txt = scrolledtext.ScrolledText(dlg, wrap=tk.WORD,
                                        font=("PingFang SC", 12),
                                        bg="#FFFFFF", padx=8, pady=8)
        txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        info = tk.StringVar(value="")
        tk.Label(dlg, textvariable=info, bg="#FFFDF5", fg="#C62828",
                 font=("", 11), anchor="w").pack(fill=tk.X, padx=10)

        def _from_clip():
            try:
                txt.delete("1.0", tk.END)
                txt.insert("1.0", root.clipboard_get())
                info.set("✅ 已从剪贴板读入")
            except Exception:
                info.set("剪贴板里没有文字")

        def _ok():
            raw = txt.get("1.0", tk.END).strip()
            if not raw:
                info.set("请先粘贴文字或网址")
                return
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            url = lines[0] if len(lines) == 1 else ""
            if re.match(r"^https?://\S+$", url):
                dlg.destroy()
                status_var.set("⏳ 正在抓取网页正文 ...")

                def _bg():
                    try:
                        text = fetch_url_text(url)
                        if len(text) < 50:
                            raise RuntimeError("正文过短，可能是动态页面或需要登录")
                        key = "url://" + hashlib.md5(
                            url.encode("utf-8")).hexdigest()
                        root.after(0, lambda: _save_pasted(text, "粘贴网址", key))
                    except Exception as e:
                        msg = str(e)[:80]

                        def _err():
                            status_var.set(f"❌ 网页抓取失败：{msg}")
                            messagebox.showerror(
                                "抓取失败",
                                msg + "\n\n可直接复制网页正文文字粘贴进来。",
                                parent=root)
                        root.after(0, _err)
                threading.Thread(target=_bg, daemon=True).start()
            else:
                dlg.destroy()
                key = "text://" + hashlib.md5(
                    raw.encode("utf-8")).hexdigest()
                _save_pasted(raw, "粘贴文字", key)

        for text, color, cmd in (("✅ 导入", "#2E7D32", _ok),
                                 ("📋 从剪贴板读入", "#1565C0", _from_clip),
                                 ("取消", "#9E9E9E", dlg.destroy)):
            tk.Button(dlg, text=text, bg="white", fg="black",
                      highlightbackground=color, highlightthickness=2,
                      relief=tk.FLAT, font=("", 11),
                      command=cmd).pack(side=tk.RIGHT, padx=6, pady=8)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())

    # ── 删除 ──
    def _delete():
        sel = doc_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在左侧选择要删除的文档", parent=root)
            return
        if not messagebox.askyesno("确认", f"删除选中的 {len(sel)} 篇文档？", parent=root):
            return
        conn = _db()
        conn.executemany("DELETE FROM zuxun_hotmoney_docs "
                         "WHERE id=? AND scope=?",
                         [(int(i), scope) for i in sel])
        conn.commit()
        conn.close()
        _refresh_docs()

    # ── 提取 Skill ──
    def _extract():
        sel = doc_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在左侧选中要提取的文档（可多选）", parent=root)
            return
        mode = group_var.get()
        conn = _db()
        rows = []
        for iid in sel:
            r = conn.execute("SELECT author, title, content, imported_at "
                             "FROM zuxun_hotmoney_docs "
                             "WHERE id=? AND scope=?",
                             (int(iid), scope)).fetchone()
            if r:
                rows.append(r)
        conn.close()
        if not rows:
            return
        groups = {}
        for author, title, content, imported_at in rows:
            if mode == "按文件":
                base = (title or "未命名文档").strip()[:40] or "未命名文档"
                label, k = base, 2
                while label in groups:
                    label = f"{base}#{k}"
                    k += 1
            elif mode == "按导入时段":
                label = f"导入批次 {(imported_at or '未知').strip()}"
            else:
                label = author or "未分组"
            groups.setdefault(label, []).append((title, content or ""))

        # Skill 名称 = 左侧文档标题；多篇合并时用「首篇标题 等N篇」
        skill_names = {}
        for g, docs_ in groups.items():
            if mode == "按文件":
                skill_names[g] = g
            elif len(docs_) == 1:
                skill_names[g] = (docs_[0][0] or g).strip()[:60]
            else:
                skill_names[g] = f"{(docs_[0][0] or g).strip()[:16]} 等{len(docs_)}篇"
        names = list(groups.keys())
        model = model_var.get()
        if not messagebox.askyesno(
                "开始提取",
                f"将按「{mode}」分组、用【{model}】模型提取 {len(skill_names)} 个 Skill：\n"
                + "、".join(list(skill_names.values())[:10])
                + "\n\nAI 分析需要一些时间，是否继续？",
                parent=root):
            return

        status_var.set(f"⏳ 正在提取 0/{len(names)} 个 Skill ...")

        def _bg():
            done, fails = 0, []
            for author in names:
                docs = groups[author]
                skill_name = skill_names.get(author) or author
                try:
                    result = _call_ai_safe_vv(
                        _extract_prompt(author, docs, scope, model),
                        system="你是资深交易思维分析师，擅长把大V文章提炼成可执行 Skill。",
                        max_tokens=2600)
                    if not result or len(result.strip()) < 30:
                        raise RuntimeError(_ai_fail_reason())
                    result = f"> 提取模型：{model}\n\n" + result
                    conn = _db()
                    ver = (conn.execute(
                        "SELECT MAX(version) FROM zuxun_hotmoney_skills "
                        "WHERE author=? AND scope=?",
                        (skill_name, scope)).fetchone()[0] or 0) + 1
                    conn.execute(
                        "INSERT INTO zuxun_hotmoney_skills"
                        "(author,skill_content,doc_count,version,created_at,scope)"
                        " VALUES(?,?,?,?,?,?)",
                        (skill_name, result, len(docs), ver,
                         datetime.now().strftime("%Y-%m-%d %H:%M"),
                         scope))
                    conn.commit()
                    conn.close()
                except Exception as e:
                    fails.append(f"{author}: {str(e)[:40]}")
                done += 1
                root.after(0, lambda d=done: status_var.set(
                    f"⏳ 正在提取 {d}/{len(names)} 个 Skill ..."))

            def _done():
                _refresh_skills(keep_author=skill_names.get(names[0]) if names else None)
                msg = f"🧠 提取完成：成功 {len(names) - len(fails)} / {len(names)}"
                if fails:
                    msg += "\n失败：\n" + "\n".join(fails[:5])
                status_var.set(msg)
                messagebox.showinfo("🧠 Skill 提取", msg, parent=root)
            root.after(0, _done)

        threading.Thread(target=_bg, daemon=True).start()

    # ── 文档原文查看 / 编辑（图片 OCR 结果可修正）──
    def _view_doc(_e=None):
        sel = doc_tree.selection()
        if not sel:
            return
        did = int(sel[0])
        conn = _db()
        row = conn.execute(
            "SELECT author, title, content FROM zuxun_hotmoney_docs "
            "WHERE id=? AND scope=?", (did, scope)).fetchone()
        conn.close()
        if not row:
            return
        author, title, content = row
        dlg = tk.Toplevel(root)
        dlg.title(f"📄 {author} · {title}")
        dlg.geometry("1000x760")
        dlg.configure(bg="#FFFDF5")
        top = tk.Frame(dlg, bg="#ECEFF1")
        top.pack(fill=tk.X)
        tk.Label(top, text=f"{author} · {title}", bg="#ECEFF1", fg="#37474F",
                 font=("", 11, "bold")).pack(side=tk.LEFT, padx=8, pady=4)
        txt = scrolledtext.ScrolledText(dlg, wrap=tk.WORD,
                                        font=("PingFang SC", 12),
                                        bg="#FFFDF5", padx=8, pady=6)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", content or "")

        def _save_text():
            new = txt.get("1.0", tk.END).strip()
            conn = _db()
            conn.execute("UPDATE zuxun_hotmoney_docs SET content=? "
                         "WHERE id=? AND scope=?", (new, did, scope))
            conn.commit()
            conn.close()
            _refresh_docs()
            dlg.destroy()
            status_var.set(f"✅ 已保存原文：{title}")

        def _copy_all():
            root.clipboard_clear()
            root.clipboard_append(txt.get("1.0", tk.END).strip())

        tk.Button(top, text="保存文字", bg="white", fg="black",
                  highlightbackground="#2E7D32", highlightthickness=2,
                  relief=tk.FLAT, command=_save_text).pack(
            side=tk.RIGHT, padx=3, pady=3)
        tk.Button(top, text="复制全文", bg="white", fg="black",
                  highlightbackground="#1565C0", highlightthickness=2,
                  relief=tk.FLAT, command=_copy_all).pack(
            side=tk.RIGHT, padx=3, pady=3)
        tk.Button(top, text="关闭", bg="white", fg="black", relief=tk.FLAT,
                  command=dlg.destroy).pack(side=tk.RIGHT, padx=3, pady=3)

    # ── AI 延伸分析 ──
    def _analysis_source():
        items = []
        sel = doc_tree.selection()
        if sel:
            conn = _db()
            for iid in sel:
                r = conn.execute(
                    "SELECT author, title, content FROM zuxun_hotmoney_docs "
                    "WHERE id=? AND scope=?", (int(iid), scope)).fetchone()
                if r:
                    items.append((f"{r[0]}·{r[1]}", r[2] or ""))
            conn.close()
        if not items:
            sk = sk_tree.selection()
            if sk:
                conn = _db()
                r = conn.execute(
                    "SELECT author, skill_content FROM zuxun_hotmoney_skills "
                    "WHERE id=? AND scope=?", (int(sk[0]), scope)).fetchone()
                conn.close()
                if r:
                    items.append((f"{r[0]}·Skill", r[1] or ""))
        return items

    def _analyze():
        items = _analysis_source()
        if not items:
            messagebox.showinfo("提示", "请先选中文档（或 Skill），再生成延伸分析",
                                parent=root)
            return
        title = (items[0][0] if len(items) == 1
                 else f"{scope}延伸分析（{len(items)}篇）")
        status_var.set("⏳ 正在生成 AI 延伸分析 ...")
        view_nb.select(an_fr)

        def _bg():
            try:
                result = _call_ai_safe_vv(
                    _analysis_prompt(scope, items),
                    system="你是资深投资研究者，擅长把资料延展成有深度的论述。",
                    max_tokens=3200)
                if not result or len(result.strip()) < 30:
                    raise RuntimeError(_ai_fail_reason())

                def _show():
                    an_cache["title"], an_cache["content"] = title, result
                    an_text.config(state=tk.NORMAL)
                    an_text.delete("1.0", tk.END)
                    an_text.insert("1.0", result)
                    an_text.config(state=tk.DISABLED)
                    status_var.set(f"✅ 延伸分析完成：{title}")
                root.after(0, _show)
            except Exception as e:
                msg = str(e)[:80]

                def _err():
                    status_var.set(f"❌ 延伸分析失败：{msg}")
                    messagebox.showerror("分析失败", msg, parent=root)
                root.after(0, _err)

        threading.Thread(target=_bg, daemon=True).start()

    def _save_analysis(kind):
        if not an_cache["content"]:
            messagebox.showinfo("提示", "请先生成延伸分析", parent=root)
            return
        ext = ".docx" if kind == "word" else ".pdf"
        path = filedialog.asksaveasfilename(
            parent=root, defaultextension=ext,
            initialfile=f"{_safe_name(an_cache['title'])}-延伸分析{ext}",
            filetypes=[("Word 文档", "*.docx")] if kind == "word"
            else [("PDF 文件", "*.pdf")])
        if not path:
            return
        from ui.tab_wechat_vv import export_rows_to_docx, export_rows_to_pdf
        items = [(an_cache["title"] or "延伸分析", an_cache["content"], "")]
        if kind == "word":
            export_rows_to_docx(path, f"A股祖训·{scope}延伸分析", items)
        else:
            export_rows_to_pdf(path, f"A股祖训·{scope}延伸分析", items)
        messagebox.showinfo("✅ 保存成功", path, parent=root)

    for _t, _c, _cmd in (("🧠 生成延伸分析", "#2E7D32", _analyze),
                         ("💾 Word", "#1565C0",
                          lambda: _save_analysis("word")),
                         ("💾 PDF", "#C62828",
                          lambda: _save_analysis("pdf"))):
        tk.Button(an_bar, text=_t, bg="#FFFFFF", fg="black",
                  activebackground="#F5F5F5", highlightbackground=_c,
                  highlightthickness=2, bd=1, relief=tk.FLAT, cursor="hand2",
                  font=("", 10, "bold") if "生成" in _t else ("", 10),
                  padx=6, command=_cmd).pack(side=tk.LEFT, padx=4, pady=3)
    tk.Label(an_bar, text="提示：先选中左侧文档（可多选）或右侧 Skill，再点生成",
             bg="#ECEFF1", fg="#78909C", font=("", 9)).pack(
        side=tk.LEFT, padx=8)

    doc_tree.bind("<Double-1>", _view_doc)
    for _seq in ("<Command-v>", "<Control-v>"):
        doc_tree.bind(_seq, lambda _e: _paste_image())
        parent.bind(_seq, lambda _e: _paste_image())

    _refresh_docs()
    _refresh_skills()