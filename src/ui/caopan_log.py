"""📝 操盘计划日志 —— 把各个 Tab 合成一张长图 / 一份 HTML

优先逐 Tab 截图（需要系统「屏幕录制」权限），失败则自动降级为
「图表直接导出 + 文字重新排版」的方式合成，保证任何环境都能出图。
"""

from __future__ import annotations

import base64
import html as _html
import io
import os
from datetime import datetime

_BG = "#0d1117"
_PANEL = "#161b22"
_FG = "#e6edf3"
_DIM = "#9aa4b2"
_GOLD = "#ffd54f"
_RED = "#ef5350"
_GREEN = "#26a69a"
_BLUE = "#42a5f5"

_FONT_CANDIDATES = [
    ("/System/Library/Fonts/PingFang.ttc", 0),
    ("/System/Library/Fonts/PingFang.ttc", 1),
    ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
    ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
    ("/Library/Fonts/Arial Unicode.ttf", 0),
]


def _font(size):
    from PIL import ImageFont
    for path, idx in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size, index=idx)
        except Exception:
            continue
    try:
        return ImageFont.truetype("/System/Library/Fonts/PingFang.ttc", size)
    except Exception:
        return ImageFont.load_default()


import re as _re
_EMOJI_RE = _re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u21A0-\u21FF]")


def _clean(s):
    """PIL 字体无 emoji，绘制前去掉，避免出现方框。"""
    return _EMOJI_RE.sub("", str(s)).replace("  ", " ").strip()


def _wrap(text, font, width):
    """按像素宽度换行（中文逐字断行）。"""
    out = []
    for para in str(text).split("\n"):
        if not para.strip():
            out.append("")
            continue
        cur = ""
        for ch in para:
            if font.getlength(cur + ch) <= width:
                cur += ch
            else:
                out.append(cur)
                cur = ch
        out.append(cur)
    return out


def grab_widget(win, widget):
    """截取指定控件区域；无权限时返回 None。"""
    try:
        from PIL import ImageGrab
        widget.update_idletasks()
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        if w < 50 or h < 50:
            return None
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        if img.size[0] < 50:
            return None
        return img
    except Exception:
        return None


def _fig_to_image(fig, target_w):
    try:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=140,
                    facecolor=fig.get_facecolor())
        buf.seek(0)
        from PIL import Image
        im = Image.open(buf).convert("RGB")
        if im.size[0] != target_w:
            ratio = target_w / im.size[0]
            im = im.resize((target_w, max(1, int(im.size[1] * ratio))),
                           Image.LANCZOS)
        return im
    except Exception:
        return None


def compose_long_image(sections, trade_date, width=1080, pad=36):
    """sections: [{tab, shots:[Image], texts:[(title, body)], figs:[Figure],
                   kpis:[(k,v)]}]"""
    from PIL import Image, ImageDraw

    f_title = _font(46)
    f_sub = _font(22)
    f_tab = _font(30)
    f_body = _font(21)
    f_cap = _font(18)
    f_kpi_k = _font(17)
    f_kpi_v = _font(24)

    inner_w = width - pad * 2
    ops = []          # (kind, payload, height)

    # 头图
    ops.append(("header", None, 190))
    for sec in sections:
        ops.append(("tab", sec.get("tab", ""), 68))
        for shot in (sec.get("shots") or []):
            try:
                ratio = inner_w / shot.size[0]
                im = shot.resize((inner_w, max(1, int(shot.size[1] * ratio))),
                                 Image.LANCZOS)
                ops.append(("img", im, im.size[1] + 12))
            except Exception:
                pass
        kpis = sec.get("kpis") or []
        if kpis:
            rows = (len(kpis) + 2) // 3
            ops.append(("kpi", kpis, rows * 74 + 12))
        for title, body in (sec.get("texts") or []):
            lines = _wrap(_clean(body), f_body, inner_w)
            h = 34 + len(lines) * 32 + 16
            ops.append(("text", (title, lines), h))
        for fig in (sec.get("figs") or []):
            im = _fig_to_image(fig, inner_w)
            if im is not None:
                ops.append(("img", im, im.size[1] + 14))

    ops.append(("footer", "本日志由 StockYiDong 自动生成，仅为量化复盘记录，不构成投资建议。",
                110))

    total_h = sum(o[2] for o in ops) + pad
    canvas = Image.new("RGB", (width, total_h), _BG)
    d = ImageDraw.Draw(canvas)
    y = pad // 2

    for kind, payload, h in ops:
        if kind == "header":
            d.rectangle([pad // 2, y, width - pad // 2, y + h - 18],
                        fill="#132033", outline=_GOLD, width=2)
            d.text((pad, y + 26), "A股操盘计划日志", font=f_title,
                   fill=_GOLD)
            d.text((pad, y + 92), _clean(f"{trade_date} · 仓位 / 选股 / 择时 + 情绪气候 + 指数统计"),
                   font=f_sub, fill=_FG)
            d.text((pad, y + 128),
                   datetime.now().strftime("生成于 %Y-%m-%d %H:%M"),
                   font=f_cap, fill=_DIM)
            y += h
        elif kind == "tab":
            d.rectangle([pad // 2, y + 8, width - pad // 2, y + 58],
                        fill=_PANEL)
            d.rectangle([pad // 2, y + 8, pad // 2 + 6, y + 58], fill=_GOLD)
            d.text((pad, y + 20), _clean(payload), font=f_tab, fill=_GOLD)
            y += h
        elif kind == "img":
            canvas.paste(payload, (pad, y))
            y += h
        elif kind == "kpi":
            cw = inner_w // 3
            for i, (k, v) in enumerate(payload):
                cx = pad + (i % 3) * cw
                cy = y + (i // 3) * 74
                d.rectangle([cx + 4, cy, cx + cw - 8, cy + 64],
                            fill=_PANEL, outline="#30363d")
                d.text((cx + 14, cy + 8), _clean(k), font=f_kpi_k, fill=_DIM)
                d.text((cx + 14, cy + 28), _clean(v), font=f_kpi_v, fill=_GOLD)
            y += h
        elif kind == "text":
            title, lines = payload
            if title:
                d.text((pad, y + 2), _clean(title), font=f_sub, fill=_GOLD)
                y += 34
            else:
                y += 8
            for ln in lines:
                d.text((pad, y), ln, font=f_body, fill=_FG)
                y += 32
            y += 12
        elif kind == "footer":
            d.line([pad // 2, y + 6, width - pad // 2, y + 6], fill="#30363d")
            for i, ln in enumerate(_wrap(_clean(payload), f_cap, inner_w)):
                d.text((pad, y + 18 + i * 26), ln, font=f_cap, fill=_DIM)
            y += h

    return canvas


def save_log(sections, trade_date, out_dir):
    """生成 长图 + HTML，返回 {"png": path, "html": path, "shots": n}"""
    os.makedirs(out_dir, exist_ok=True)
    img = compose_long_image(sections, trade_date)
    base = f"操盘计划日志_{trade_date}"
    png = os.path.join(out_dir, base + ".png")
    img.save(png, "PNG")
    html_path = os.path.join(out_dir, base + ".html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(_build_html(img, sections, trade_date))
    n_shot = sum(len(s.get("shots") or []) for s in sections)
    return {"png": png, "html": html_path, "shots": n_shot,
            "size": img.size}


def _build_html(img, sections, trade_date):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    body = []
    for sec in sections:
        body.append(f"<h2>{_html.escape(sec.get('tab', ''))}</h2>")
        kpis = sec.get("kpis") or []
        if kpis:
            body.append("<table>" + "".join(
                f"<tr><th>{_html.escape(str(k))}</th><td>{_html.escape(str(v))}</td></tr>"
                for k, v in kpis) + "</table>")
        for title, txt in (sec.get("texts") or []):
            if title:
                body.append(f"<h3>{_html.escape(title)}</h3>")
            body.append("<pre>" + _html.escape(txt) + "</pre>")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>A股操盘计划日志 {trade_date}</title>
<style>
 body{{margin:0;background:{_BG};color:{_FG};
   font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}}
 .wrap{{max-width:1080px;margin:0 auto;padding:28px 16px 60px}}
 h1{{color:{_GOLD};font-size:28px;margin:8px 0 4px}}
 .meta{{color:{_DIM};font-size:13px;margin-bottom:18px}}
 img{{width:100%;border-radius:10px;border:1px solid #30363d}}
 h2{{color:{_BLUE};font-size:20px;margin:28px 0 10px;
   border-left:4px solid {_GOLD};padding-left:10px}}
 h3{{color:{_GOLD};font-size:16px;margin:18px 0 6px}}
 pre{{white-space:pre-wrap;background:{_PANEL};border:1px solid #30363d;
   border-radius:8px;padding:12px 14px;font-size:14px;line-height:1.7;
   font-family:inherit;margin:0 0 12px}}
 table{{border-collapse:collapse;width:100%;font-size:14px}}
 th,td{{border:1px solid #30363d;padding:8px 10px;text-align:left}}
 th{{color:{_DIM};width:34%;background:{_PANEL}}}
 td{{color:{_GOLD};font-weight:600}}
 .tags{{margin-top:24px;color:{_DIM};font-size:13px;line-height:1.9}}
</style></head><body><div class="wrap">
<h1>🎯 A股操盘计划日志 · {trade_date}</h1>
<div class="meta">仓位 / 选股方向 / 择时 + 情绪气候 + 指数日走势统计 + A股祖训 + 全市场驾驶舱
 · 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
<img src="data:image/png;base64,{b64}" alt="操盘计划长图">
{''.join(body)}
<div class="tags">
发布用文案：<br>
【{trade_date} A股操盘计划】仓位建议 · 方向选择 · 择时窗口一次看完；
情绪气候 {trade_date}；指数走势统计与奇迹日/冰点信号同步更新。<br>
话题标签：#A股 #操盘计划 #情绪周期 #量化交易 #复盘
</div>
<div class="tags">本日志由 StockYiDong 自动生成，仅为量化复盘记录，不构成投资建议。</div>
</div></body></html>"""
