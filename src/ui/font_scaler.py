"""🎚️ 弹窗字体缩放器

用途：给「👁️ 见盘综合」等大型多 Tab 弹窗统一放大字体，并提供调节控件。

行为：
  · 打开时把弹窗内所有字体统一放大 3 号（可按 A-/A+ 继续微调）；
  · 顶部工具条提供 A- / A+ / 恢复默认，实时调整弹窗内所有 Tab；
  · 兼容 tk.Label / Button / Text / Entry / Listbox 等，以及
    ttk.Treeview / TNotebook 等使用 style 的控件；
  · 对 Text 内显式设置了 font 的 tag 同步缩放；
  · 弹窗内后续动态创建的控件，会在定时重扫时自动纳入。

注意：ttk.Style 是进程级共享的，调整后会影响其他窗口的同名样式，
      与用户「全局大字体」偏好一致。
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk


_SKIP_CLASSES = {
    "Toplevel", "Tk", "Menu", "Scrollbar", "TScrollbar",
    "Scale", "TScale", "Progressbar", "TProgressbar",
}


def install_font_scaler(container, bar=None, initial_bump: int = 3,
                        extra_min: int = -3, extra_max: int = 12):
    """在 container（Toplevel / Frame）内安装字体缩放。

    container: 需要缩放字体的根容器
    bar:       可选，放置 A-/A+ 按钮的工具条 Frame
    initial_bump: 小字体（<=10号）默认放大的号数
    """
    state = {"extra": 0}
    tk_base: dict = {}          # widget -> {family,size,weight,slant,underline,overstrike}
    text_tags: dict = {}        # (widget, tag) -> 同上
    ttk_styles: dict = {}       # style_name -> 同上 / None

    # ── 字体解析 ──
    def _font_desc(f):
        try:
            if isinstance(f, str) and f.strip() == "":
                fo = tkfont.nametofont("TkDefaultFont")
            else:
                fo = tkfont.Font(font=f)
            a = fo.actual()
            size = int(a.get("size", 0))
            if size <= 0:  # 负数=像素字号，跳过，避免误放大
                return None
            return {
                "family": a.get("family", ""),
                "size": size,
                "weight": a.get("weight", "normal"),
                "slant": a.get("slant", "roman"),
                "underline": a.get("underline", 0),
                "overstrike": a.get("overstrike", 0),
            }
        except Exception:
            return None

    def _scaled_size(base):
        # 所有字号统一 +initial_bump（默认 +3），A-/A+ 在此基础上微调
        return max(8, min(40, base + initial_bump + state["extra"]))

    def _font_tuple(d):
        # macOS Tk 不接受 6 元组里的 0（会报 unknown font style "0"），
        # 只拼接真实生效的样式标记。
        parts = [d.get("family", ""), _scaled_size(d["size"])]
        if d.get("weight") == "bold":
            parts.append("bold")
        if d.get("slant") == "italic":
            parts.append("italic")
        if d.get("underline"):
            parts.append("underline")
        if d.get("overstrike"):
            parts.append("overstrike")
        return tuple(parts)

    def _alive(w):
        try:
            return bool(w.winfo_exists())
        except Exception:
            return False

    def _walk(w):
        yield w
        try:
            for c in w.winfo_children():
                yield from _walk(c)
        except Exception:
            pass

    # ── 采集基准字号（只采集一次） ──
    def _capture_tk(w):
        if w in tk_base:
            return
        try:
            if "font" not in w.keys():
                return
            d = _font_desc(w.cget("font"))
        except Exception:
            return
        if d:
            tk_base[w] = d

    def _capture_text_tags(w):
        try:
            names = w.tag_names()
        except Exception:
            return
        for tag in names:
            if tag == "sel":
                continue
            key = (w, tag)
            if key in text_tags:
                continue
            try:
                f = w.tag_cget(tag, "font")
            except Exception:
                continue
            if not f:
                continue
            d = _font_desc(f)
            if d:
                text_tags[key] = d

    def _capture_ttk_style(w):
        try:
            st = w.cget("style") or w.winfo_class()
        except Exception:
            return
        if st in ttk_styles:
            return
        try:
            f = ttk.Style().lookup(st, "font")
        except Exception:
            f = ""
        ttk_styles[st] = _font_desc(f) if f else _font_desc("TkDefaultFont")

    def _capture_heading(w):
        try:
            st = w.cget("style") or "Treeview"
        except Exception:
            st = "Treeview"
        hs = st + ".Heading"
        if hs in ttk_styles:
            return
        try:
            f = ttk.Style().lookup(hs, "font")
        except Exception:
            f = ""
        ttk_styles[hs] = _font_desc(f) if f else _font_desc("TkDefaultFont")

    def _scan(root):
        # Notebook 标签页字体单独处理
        for name in ("TNotebook.Tab",):
            if name not in ttk_styles:
                try:
                    f = ttk.Style().lookup(name, "font")
                except Exception:
                    f = ""
                ttk_styles[name] = _font_desc(f) if f else _font_desc("TkDefaultFont")
        for w in _walk(root):
            cls = w.winfo_class()
            if cls in _SKIP_CLASSES:
                continue
            if isinstance(w, ttk.Widget):
                _capture_ttk_style(w)
                if cls == "Treeview":
                    _capture_heading(w)
            else:
                _capture_tk(w)
                if cls == "Text":
                    _capture_text_tags(w)

    # ── 应用 ──
    def _apply(_evt=None):
        if not _alive(container):
            return
        _scan(container)

        for w, d in list(tk_base.items()):
            if not _alive(w):
                tk_base.pop(w, None)
                continue
            try:
                w.configure(font=_font_tuple(d))
            except Exception:
                pass

        for (w, tag), d in list(text_tags.items()):
            if not _alive(w):
                text_tags.pop((w, tag), None)
                continue
            try:
                w.tag_configure(tag, font=_font_tuple(d))
            except Exception:
                pass

        st_obj = ttk.Style()
        for name, d in list(ttk_styles.items()):
            if not d:
                continue
            try:
                st_obj.configure(name, font=_font_tuple(d))
            except Exception:
                pass

        # Treeview 行高随字号调整
        for w in _walk(container):
            if w.winfo_class() != "Treeview":
                continue
            try:
                st = w.cget("style") or "Treeview"
            except Exception:
                st = "Treeview"
            d = ttk_styles.get(st)
            if not d:
                continue
            try:
                st_obj.configure(st, rowheight=_scaled_size(d["size"]) + 16)
            except Exception:
                pass

        _update_label()

    # ── 控件 ──
    label_var = tk.StringVar(value="")

    def _update_label():
        try:
            label_var.set(f"字号 +{initial_bump + state['extra']}")
        except Exception:
            pass

    def _step(delta):
        state["extra"] = max(extra_min, min(extra_max, state["extra"] + delta))
        _apply()

    def _reset():
        state["extra"] = 0
        _apply()

    if bar is not None:
        try:
            tk.Label(bar, text="🔠 字体", font=("", 12, "bold"),
                     bg=bar.cget("bg"), fg="#FFD54F").pack(side=tk.LEFT, padx=(10, 4))
            tk.Button(bar, text="A-", font=("", 12, "bold"),
                      bg="#37474F", fg="white", relief=tk.FLAT, padx=10,
                      command=lambda: _step(-1)).pack(side=tk.LEFT, padx=3, pady=4)
            tk.Button(bar, text="A+", font=("", 12, "bold"),
                      bg="#1565C0", fg="white", relief=tk.FLAT, padx=10,
                      command=lambda: _step(1)).pack(side=tk.LEFT, padx=3, pady=4)
            tk.Button(bar, text="恢复默认", font=("", 11, "bold"),
                      bg="#455A64", fg="white", relief=tk.FLAT, padx=10,
                      command=_reset).pack(side=tk.LEFT, padx=6, pady=4)
            tk.Label(bar, textvariable=label_var, font=("", 11),
                     bg=bar.cget("bg"), fg="#B0BEC5").pack(side=tk.LEFT, padx=8)
        except Exception:
            pass

    _update_label()
    # 首次应用 + 定时重扫（捕捉异步创建的控件）
    container.after(120, _apply)
    container.after(1200, _apply)
    container.after(4000, _apply)
    container.after(9000, _apply)
    return {"apply": _apply, "reset": _reset, "step": _step}