"""通用说明弹窗控件：统一提供大字体、背景色切换、字体调节。

其他界面需要展示说明/分析文本时，直接调用：
    from ui.text_popup import show_text_popup
    show_text_popup(parent, "标题", "正文…", initial_size=15)
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk, scrolledtext

_PRESETS = {
    "深色": ("#0f1620", "#e6edf3"),
    "浅色": ("#ffffff", "#1f2328"),
    "护眼绿": ("#E8F5E9", "#1B5E20"),
    "米黄": ("#FFF8E1", "#4E342E"),
}


def show_text_popup(parent, title="说明", text="", initial_size=15,
                    width=920, height=720):
    """标准说明弹窗：字体 A-/A+、背景切换、复制、Esc 关闭。"""
    win = tk.Toplevel(parent)
    win.title(title)
    win.geometry(f"{width}x{height}")
    win.configure(bg="#0f1620")
    try:
        win.transient(parent)
    except Exception:
        pass

    state = {"size": max(10, int(initial_size)), "preset": "深色"}

    bar = tk.Frame(win, bg="#0f1620")
    bar.pack(fill=tk.X, padx=10, pady=8)

    tk.Label(bar, text="字体", font=("", 11), bg="#0f1620",
             fg="#8b949e").pack(side=tk.LEFT, padx=(0, 4))
    size_lbl = tk.Label(bar, text=str(state["size"]), font=("", 12, "bold"),
                        bg="#0f1620", fg="#ffd54f", width=3)
    size_lbl.pack(side=tk.LEFT, padx=2)

    box = scrolledtext.ScrolledText(win, wrap=tk.WORD, borderwidth=0,
                                    font=("", state["size"]),
                                    bg="#0f1620", fg="#e6edf3",
                                    insertbackground="#e6edf3", padx=14, pady=12)
    box.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
    box.insert("1.0", text or "")

    def _apply():
        bg, fg = _PRESETS[state["preset"]]
        win.configure(bg=bg)
        bar.configure(bg=bg)
        for w in bar.winfo_children():
            try:
                if isinstance(w, tk.Label):
                    w.configure(bg=bg)
            except Exception:
                pass
        size_lbl.configure(text=str(state["size"]))
        box.configure(bg=bg, fg=fg, insertbackground=fg,
                      font=("", state["size"]))
        try:
            box.tag_configure("all", foreground=fg)
            box.tag_add("all", "1.0", "end")
        except Exception:
            pass

    def _step(delta):
        state["size"] = max(9, min(40, state["size"] + delta))
        _apply()

    for txt, dt in (("A-", -2), ("A+", 2)):
        tk.Button(bar, text=txt, font=("", 11, "bold"), padx=8,
                  bg="#21262d", fg="white", relief=tk.FLAT,
                  command=lambda d=dt: _step(d)).pack(side=tk.LEFT, padx=3)

    tk.Label(bar, text="背景", font=("", 11), bg="#0f1620",
             fg="#8b949e").pack(side=tk.LEFT, padx=(14, 4))
    preset_var = tk.StringVar(value=state["preset"])
    cb = ttk.Combobox(bar, textvariable=preset_var, values=list(_PRESETS),
                      state="readonly", width=8, font=("", 10))
    cb.pack(side=tk.LEFT, padx=2)

    def _on_preset(_e=None):
        state["preset"] = preset_var.get() or "深色"
        _apply()
    cb.bind("<<ComboboxSelected>>", _on_preset)

    def _copy():
        try:
            win.clipboard_clear()
            win.clipboard_append(box.get("1.0", "end").strip())
        except Exception:
            pass
    tk.Button(bar, text="复制", font=("", 10), padx=8, bg="#37474F",
              fg="white", relief=tk.FLAT, command=_copy).pack(side=tk.RIGHT, padx=4)
    tk.Button(bar, text="关闭", font=("", 10), padx=8, bg="#455A64",
              fg="white", relief=tk.FLAT, command=win.destroy).pack(
        side=tk.RIGHT, padx=4)

    win.bind("<Escape>", lambda _e: win.destroy())
    box.focus_set()
    return win