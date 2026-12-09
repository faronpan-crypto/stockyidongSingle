"""字调工具 — 递归放大/缩小 Tk 控件字体

用于驾驶舱 / 资金流 / 情绪等页签的「A- / A+」字号调节。
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk


def _build_font(size, actual):
    style = []
    if actual.get("weight") == "bold":
        style.append("bold")
    if actual.get("slant") == "italic":
        style.append("italic")
    return (actual.get("family") or "PingFang SC", int(size), *style)


def _bump_tree(w, delta, lo, hi, seen):
    try:
        st = ttk.Style()
        sname = w.cget("style") or "Treeview"
        if sname in seen:
            return
        seen.add(sname)
        f = st.lookup(sname, "font")
        if not f:
            return
        a = tkfont.Font(font=f).actual()
        sz = int(a.get("size", 11))
        if sz < 0:
            sz = -sz
        new = max(lo, min(hi, sz + delta))
        try:
            rh = int(st.lookup(sname, "rowheight") or 0)
        except Exception:
            rh = 0
        st.configure(sname, font=_build_font(new, a),
                     rowheight=max(rh + delta * 2, new + 16))
        head = sname + ".Heading"
        hf = st.lookup(head, "font")
        if hf:
            ha = tkfont.Font(font=hf).actual()
            hsz = int(ha.get("size", 11))
            if hsz < 0:
                hsz = -hsz
            hnew = max(lo, min(hi, hsz + delta))
            st.configure(head, font=_build_font(hnew, ha))
    except Exception:
        pass


def _bump_text_tags(w, delta, lo, hi):
    if not isinstance(w, tk.Text):
        return
    try:
        tags = w.tag_names()
    except Exception:
        return
    for tag in tags:
        try:
            f = w.tag_cget(tag, "font")
        except Exception:
            continue
        if not f:
            continue
        try:
            a = tkfont.Font(font=f).actual()
            sz = int(a.get("size", 11))
            if sz < 0:
                sz = -sz
            new = max(lo, min(hi, sz + delta))
            w.tag_configure(tag, font=_build_font(new, a))
        except Exception:
            pass


def bump_widget_fonts(root, delta, lo=8, hi=32):
    """递归调整 root 下所有控件的字体；ttk.Treeview 走独立 style。"""
    stack = [root]
    seen_styles = set()
    while stack:
        w = stack.pop()
        try:
            stack.extend(w.winfo_children())
        except Exception:
            pass
        if isinstance(w, ttk.Treeview):
            _bump_tree(w, delta, lo, hi, seen_styles)
            continue
        _bump_text_tags(w, delta, lo, hi)
        try:
            f = w.cget("font")
        except Exception:
            continue
        if not f:
            continue
        try:
            a = tkfont.Font(font=f).actual()
            sz = int(a.get("size", 11))
            if sz < 0:
                sz = -sz
            new = max(lo, min(hi, sz + delta))
            w.configure(font=_build_font(new, a))
        except Exception:
            pass


def make_font_bar(parent, target, bg="#B71C1C", fg="white",
                  default_text="字调 +3", on_change=None):
    """创建「A- / 字调 / A+」控件组，返回状态 dict。"""
    state = {"delta": 0, "level": 3}
    label = tk.StringVar(value=default_text)

    def step(d):
        nd = state["delta"] + d
        if nd < -3 or nd > 9:
            return
        state["delta"] = nd
        state["level"] = 3 + nd
        bump_widget_fonts(target, d)
        label.set(f"字调 {state['level']:+d}")
        if on_change:
            try:
                on_change()
            except Exception:
                pass

    tk.Button(parent, text="A-", bg=bg, fg=fg, font=("", 11, "bold"),
              relief=tk.FLAT, cursor="hand2", width=3,
              command=lambda: step(-1)).pack(side=tk.RIGHT, padx=2)
    tk.Button(parent, text="A+", bg=bg, fg=fg, font=("", 11, "bold"),
              relief=tk.FLAT, cursor="hand2", width=3,
              command=lambda: step(1)).pack(side=tk.RIGHT, padx=2)
    tk.Label(parent, textvariable=label, bg=bg, fg=fg,
             font=("", 10)).pack(side=tk.RIGHT, padx=2)
    return state