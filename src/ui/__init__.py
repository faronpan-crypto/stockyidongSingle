"""UI 包入口。

macOS 上 tk.Button 会忽略自定义 bg, 统一渲染成白色按钮;
若代码里写了 fg="white" 就会变成白字白底看不见。
这里统一把 tk.Button 的文字颜色固定为黑色。
"""

import sys as _sys
import tkinter as _tk

if _sys.platform == "darwin" and not getattr(_tk, "_white_btn_fg_fixed", False):
    _OrigButton = _tk.Button

    class _BlackTextButton(_OrigButton):
        def __init__(self, master=None, cnf={}, **kw):
            if isinstance(cnf, dict):
                cnf = {k: v for k, v in cnf.items()
                       if k not in ("fg", "foreground", "activeforeground")}
            kw.pop("fg", None)
            kw.pop("foreground", None)
            kw.pop("activeforeground", None)
            super().__init__(master, cnf, **kw)
            try:
                self.configure(fg="black", activeforeground="black")
            except Exception:
                pass

    _tk.Button = _BlackTextButton
    _tk._white_btn_fg_fixed = True
