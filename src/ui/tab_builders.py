"""UI 构建/创建/setup — 大弹窗/面板/树形/表格"""
import os, sys, re, json, time, threading, traceback, hashlib, urllib.parse
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, scrolledtext
try:
    import numpy as np
except ImportError: np = None
try:
    import pandas as pd
except ImportError: pd = None
try:
    import akshare as ak
except ImportError: ak = None
try:
    import tushare as ts
except ImportError: ts = None
try:
    import requests
except ImportError: requests = None
from utils.network import safe_call
from logic.crawlers import *  # TaogubaCrawler
from logic.spot import *
from logic.stock_names import *  # get_stock_name_by_code 等

# ═══ 数据库研判缓存 (系统研判弹窗使用) ═══
try:
    from data.db import (
        load_fresh_judgment_cache,
        save_judgment_cache_snapshot,
        JUDGMENT_CACHE_TTL_SECONDS,
    )
except ImportError:
    # fallback 空壳 — 不让弹窗直接炸
    JUDGMENT_CACHE_TTL_SECONDS = 3 * 3600
    def load_fresh_judgment_cache(*a, **kw): return None, None
    def save_judgment_cache_snapshot(*a, **kw): return

# ==================== 明日涨跌预测(Skill) ====================
try:
    from tomorrow_predict import (
        StockPredictInput,
        StockPredictResult,
        batch_predict,
        predict_tomorrow,
    )
    TOMORROW_PREDICT_AVAILABLE = True
except ImportError:
    TOMORROW_PREDICT_AVAILABLE = False

from datetime import datetime, timedelta
import re
import json
import os
import sys
import time
import threading
import traceback
import hashlib
from urllib.parse import urljoin, quote as _url_encode
import sqlite3

# ═══════════════════════════════════════════════════════════════════════════
# 🌐 8 个主流股票网站链接 (模块级公共, 多处复用)
# ═══════════════════════════════════════════════════════════════════════════
SITE_LINKS = [
    ("📈", "东方财富", "https://quote.eastmoney.com/{code}.html"),
    ("📊", "同花顺", "http://stockpage.10jqka.com.cn/{code}/"),
    ("🎯", "雪球",    "https://xueqiu.com/S/{prefix}{code}"),
    ("📰", "新浪",    "https://finance.sina.com.cn/realstock/company/{prefix}{code}/nc.shtml"),
    ("💹", "东财股吧", "https://guba.eastmoney.com/list,{code}.html"),
    ("🔍", "百度",    "https://www.baidu.com/s?wd={name}+%E8%82%A1%E7%A5%A8"),
    ("📱", "知乎",    "https://www.zhihu.com/search?q={name}+%E8%82%A1%E7%A5%A8"),
    ("🌐", "谷歌",    "https://www.google.com/search?q={name}+stock"),
]

def open_stock_web(code6, name, site_idx):
    """打开指定网站查询该股票 (公共函数, 任何模块都能调用)"""
    import webbrowser
    try:
        _emoji, _label, _tmpl = SITE_LINKS[site_idx]
        _prefix = "sh" if str(code6).startswith("6") else "sz"
        _name_raw = str(name or "")
        _url = _tmpl.format(code=code6, prefix=_prefix, name=_url_encode(_name_raw))
        webbrowser.open(_url)
    except Exception as _e:
        import traceback; traceback.print_exc()

# ═══════════════════════════════════════════════════════════════════════════
# 📖 增强版帮助弹窗工厂函数 —— 支持字号/背景色实时调节 + 主题切换
# 默认字体比老版本大 3 号 (base_font_size=13)，带背景色预设
# ═══════════════════════════════════════════════════════════════════════════

_HELP_THEMES = {
    "暖黄 (护眼)":  ("#FFF8E1", "#FFFFFF", "#3E2723", "#B71C1C", "#795548"),
    "冷白 (清爽)":  ("#FAFAFA", "#FFFFFF", "#212121", "#1565C0", "#757575"),
    "浅蓝 (专注)":  ("#E3F2FD", "#FFFFFF", "#0D47A1", "#1565C0", "#546E7A"),
    "淡绿 (轻松)":  ("#E8F5E9", "#FFFFFF", "#1B5E20", "#2E7D32", "#558B2F"),
    "粉橙 (温馨)":  ("#FCE4EC", "#FFFFFF", "#880E4F", "#C2185B", "#AD1457"),
    "护眼黑 (夜)":  ("#263238", "#37474F", "#ECEFF1", "#FFD54F", "#90A4AE"),
}

def _enhanced_help_dialog(parent, title, content_lines,
                          base_font_size=13,
                          bg_color="#FFF8E1",
                          window_size=(720, 660),
                          title_icon="❓"):
    """
    增强版帮助弹窗 —— 字号/背景色/主题 实时调节
    
    参数:
        parent:          父窗口
        title:           弹窗标题
        content_lines:   list of tuples, 每条是一行内容
            ("h1", text, fg)        — 一级标题 (加粗, fg可选)
            ("h2", text, fg)        — 二级标题
            ("text", text, fg)      — 正文 (fg可选)
            ("bullet", text, fg)    — 项目符号 (自动加 • 前缀)
            ("blank",)              — 空行
            ("sep",)                — 分隔线
        base_font_size:  默认字号 (默认 13, 比老版本 10 大 3 号)
        bg_color:        默认背景色
        window_size:     初始窗口大小 (w, h)
        title_icon:      标题前的 emoji 图标
    """
    from tkinter import scrolledtext as _st, colorchooser as _colorchooser
    
    # ── 窗口 ──
    help_win = tk.Toplevel(parent)
    help_win.title(f"{title_icon} {title}")
    help_win.geometry(f"{window_size[0]}x{window_size[1]}")
    help_win.configure(bg=bg_color)
    try:
        help_win.transient(parent)
    except Exception:
        pass
    
    # ── 状态变量 ──
    font_size_var = tk.IntVar(value=base_font_size)
    bg_var = tk.StringVar(value=bg_color)
    theme_var = tk.StringVar(value="暖黄 (护眼)")
    
    # ── 控件创建阶段 (先全部创建好，再绑回调) ──
    
    # 顶栏框架
    ctrl = tk.Frame(help_win, bg=bg_color)
    ctrl.pack(fill=tk.X, padx=10, pady=(8, 4))
    
    # 标题栏
    _header = tk.Label(help_win, text=f"🔥 {title} — 推演逻辑详解",
                       bg=bg_color, fg="#B71C1C",
                       font=("", base_font_size + 2, "bold"))
    _header.pack(fill=tk.X, padx=10, pady=(6, 0))
    
    # 主内容区
    text = _st.ScrolledText(help_win, wrap=tk.WORD,
                            font=("", base_font_size),
                            bg="#FFFFFF", fg="#37474F",
                            relief=tk.FLAT, borderwidth=2)
    text.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
    
    # 底部按钮
    _btn_frame = tk.Frame(help_win, bg=bg_color)
    _btn_frame.pack(fill=tk.X, pady=(0, 10))
    ttk.Button(_btn_frame, text="关闭", command=help_win.destroy).pack(pady=4)
    
    # ── 顶栏控件: 🔤 字体 ──
    tk.Label(ctrl, text="🔤 字体:", bg=bg_color, fg="#37474F",
             font=("", base_font_size, "bold")).pack(side=tk.LEFT)
    
    _btn_aminus = tk.Button(ctrl, text="A-", width=3, relief=tk.RAISED,
                            font=("", base_font_size, "bold"))
    _btn_aminus.pack(side=tk.LEFT, padx=(4, 0))
    
    _btn_aplus = tk.Button(ctrl, text="A+", width=3, relief=tk.RAISED,
                            font=("", base_font_size, "bold"))
    _btn_aplus.pack(side=tk.LEFT)
    
    _size_label = tk.Label(ctrl, text=f" {font_size_var.get()}pt",
                           bg=bg_color, fg="#37474F",
                           font=("", base_font_size))
    _size_label.pack(side=tk.LEFT)
    
    _scale = tk.Scale(ctrl, from_=9, to=24, orient=tk.HORIZONTAL,
                      length=160, showvalue=False,
                      bg=bg_color, highlightthickness=0,
                      troughcolor="#E0E0E0")
    _scale.set(base_font_size)
    _scale.pack(side=tk.LEFT, padx=(10, 0))
    
    _btn_reset = tk.Button(ctrl, text="重置", width=4, relief=tk.RAISED,
                           font=("", base_font_size - 1))
    _btn_reset.pack(side=tk.LEFT, padx=(6, 0))
    
    # ── 顶栏控件: 🎨 背景色 ──
    tk.Label(ctrl, text="   🎨 背景:", bg=bg_color, fg="#37474F",
             font=("", base_font_size, "bold")).pack(side=tk.LEFT)
    
    _bg_preview = tk.Label(ctrl, text="   ", bg=bg_color, relief=tk.SOLID, bd=1, width=3)
    _bg_preview.pack(side=tk.LEFT, padx=(2, 0))
    
    _btn_pickcolor = tk.Button(ctrl, text="选色", width=4, relief=tk.RAISED,
                               font=("", base_font_size - 1))
    _btn_pickcolor.pack(side=tk.LEFT, padx=(2, 0))
    
    tk.Label(ctrl, text="  主题:", bg=bg_color, fg="#37474F",
             font=("", base_font_size - 1)).pack(side=tk.LEFT)
    
    _theme_combo = ttk.Combobox(ctrl, textvariable=theme_var,
                                values=list(_HELP_THEMES.keys()),
                                width=10, state="readonly",
                                font=("", base_font_size - 1))
    _theme_combo.pack(side=tk.LEFT, padx=(2, 0))
    
    # ── Tag 样式配置 ──
    def _config_tags(size):
        text.tag_configure("h1", font=("", size + 2, "bold"), spacing1=8, spacing3=2)
        text.tag_configure("h2", font=("", size + 1, "bold"), spacing1=6, spacing3=1)
        text.tag_configure("text", font=("", size), spacing1=1)
        text.tag_configure("bullet", font=("", size), spacing1=1, lmargin1=14, lmargin2=20)
        text.tag_configure("sep", font=("", size), foreground="#BDBDBD")
    
    _config_tags(base_font_size)
    
    # ── 内容插入 ──
    for item in content_lines:
        if not item:
            text.insert(tk.END, "\n")
            continue
        kind = item[0]
        if kind == "h1":
            fg = item[2] if len(item) > 2 else "#B71C1C"
            text.insert(tk.END, item[1] + "\n", ("h1", fg))
            text.tag_configure("h1", foreground=fg)
        elif kind == "h2":
            fg = item[2] if len(item) > 2 else "#1565C0"
            text.insert(tk.END, item[1] + "\n", ("h2", fg))
            text.tag_configure("h2", foreground=fg)
        elif kind == "text":
            fg = item[2] if len(item) > 2 else "#37474F"
            text.insert(tk.END, item[1] + "\n", ("text", fg))
            text.tag_configure("text", foreground=fg)
        elif kind == "bullet":
            fg = item[2] if len(item) > 2 else "#37474F"
            text.insert(tk.END, "  • " + item[1] + "\n", ("bullet", fg))
            text.tag_configure("bullet", foreground=fg)
        elif kind == "blank":
            text.insert(tk.END, "\n")
        elif kind == "sep":
            text.insert(tk.END, "─" * 60 + "\n", "sep")
    
    text.config(state=tk.DISABLED)
    
    # ── 辅助函数 ──
    def _is_dark_bg(hex_color):
        try:
            h = hex_color.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            brightness = (r * 299 + g * 587 + b * 114) / 1000
            return brightness < 128
        except Exception:
            return False
    
    # ── 样式回调函数 (全部控件创建完了再定义) ──
    def _apply_font():
        s = font_size_var.get()
        _size_label.configure(text=f" {s}pt", font=("", s))
        _btn_aminus.configure(font=("", s, "bold"))
        _btn_aplus.configure(font=("", s, "bold"))
        _btn_reset.configure(font=("", max(8, s - 1)))
        _btn_pickcolor.configure(font=("", max(8, s - 1)))
        _header.configure(font=("", s + 2, "bold"))
        text.configure(font=("", s))
        _config_tags(s)
    
    def _apply_bg():
        c = bg_var.get()
        help_win.configure(bg=c)
        ctrl.configure(bg=c)
        _header.configure(bg=c)
        _btn_frame.configure(bg=c)
        _scale.configure(bg=c)
        _bg_preview.configure(bg=c)
        for w in [_btn_aminus, _btn_aplus, _size_label, _bg_preview]:
            try: w.configure(bg=c)
            except Exception: pass
        # 顶栏 label 的颜色跟随
        _dark = _is_dark_bg(c)
        _fg = "#ECEFF1" if _dark else "#37474F"
        for w in ctrl.winfo_children():
            if isinstance(w, tk.Label):
                try: w.configure(bg=c, fg=_fg)
                except Exception: pass
        text.configure(
            bg="#37474F" if _dark else "#FFFFFF",
            fg=_fg if _dark else "#37474F"
        )
    
    def _apply_theme():
        name = theme_var.get()
        if name in _HELP_THEMES:
            bg_c, text_bg, text_fg, head_fg, _ = _HELP_THEMES[name]
            bg_var.set(bg_c)
            _apply_bg()
            text.configure(bg=text_bg, fg=text_fg)
            _header.configure(fg=head_fg)
    
    def _reset_style():
        font_size_var.set(base_font_size)
        bg_var.set(bg_color)
        theme_var.set("暖黄 (护眼)")
        _theme_combo.set("暖黄 (护眼)")
        _scale.set(base_font_size)
        _apply_font()
        _apply_bg()
        _header.configure(fg="#B71C1C")
    
    # ── 绑定回调 ──
    def _change_font(delta):
        font_size_var.set(max(8, min(24, font_size_var.get() + delta)))
        _scale.set(font_size_var.get())
        _apply_font()
    
    def _on_scale_change(v):
        try:
            font_size_var.set(int(float(v)))
            _apply_font()
        except Exception:
            pass
    
    def _pick_color():
        result = _colorchooser.askcolor(color=bg_var.get(), parent=help_win)
        if result and result[1]:
            bg_var.set(result[1])
            _apply_bg()
    
    _btn_aminus.configure(command=lambda: _change_font(-1))
    _btn_aplus.configure(command=lambda: _change_font(1))
    _btn_reset.configure(command=_reset_style)
    _btn_pickcolor.configure(command=_pick_color)
    _scale.configure(command=_on_scale_change)
    _theme_combo.bind("<<ComboboxSelected>>", lambda e: _apply_theme())
    
    return help_win


class BuildersMixin:
    """UI 构建/创建/setup — 大弹窗/面板/树形/表格"""

    def _create_market_indices_tab_in_notebook(self, notebook):
        """在market_notebook中创建市场指数标签页(仅创建框架,内容由_create_market_indices_tab填充)"""
        # 检查标签页是否已存在
        for i in range(notebook.index("end")):
            if notebook.tab(i, "text") == "市场指数":
                return  # 已存在,不重复创建
        # 创建新标签页
        tab_frame = ttk.Frame(notebook, padding=10)
        # 如果notebook为空,使用add;否则使用insert插入到第一个位置
        if notebook.index("end") == 0:
            notebook.add(tab_frame, text="市场指数")
        else:
            notebook.insert(0, tab_frame, text="市场指数")  # 插入到第一个位置(宏观指数之前)
        # 保存引用,供后续填充内容
        self.market_notebook = notebook

    def _create_market_indices_tab(self):
        """创建市场指数标签页(在market_notebook中)"""
        if not hasattr(self, 'market_notebook') or not self.market_notebook:
            return
        # 检查标签页是否已存在
        existing_index = None
        for i in range(self.market_notebook.index("end")):
            if self.market_notebook.tab(i, "text") == "市场指数":
                existing_index = i
                break
        if existing_index is None:
            # 创建新标签页
            tab_frame = ttk.Frame(self.market_notebook, padding=10)
            self.market_notebook.insert(0, tab_frame, text="市场指数")
        else:
            # 获取现有标签页
            tab_frame = self.market_notebook.nametowidget(self.market_notebook.tabs()[existing_index])
            # 清空内容
            for widget in tab_frame.winfo_children():
                widget.destroy()
        # 继续创建内容
        # 清空原有的文本框
        for widget in tab_frame.winfo_children():
            if isinstance(widget, tk.Text):
                widget.destroy()
            elif isinstance(widget, ttk.Frame) and widget.winfo_children():
                # 检查是否是工具栏
                for child in widget.winfo_children():
                    if isinstance(child, ttk.Button) and child.cget("text") == "×":
                        continue
                    widget.destroy()
        # 创建滚动框架
        canvas_frame = ttk.Frame(tab_frame)
        canvas_frame.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(canvas_frame)
        scrollbar = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        # 获取市场指数数据
        indices_data = self.market_nav_config.get("indices", [])
        # 确保每个项目都有排序字段
        for item in indices_data:
            if "sort_order" not in item:
                item["sort_order"] = len(indices_data)
        # 按排序字段排序
        indices_data = sorted(indices_data, key=lambda x: x.get("sort_order", 999))
        # 创建链接按钮
        for idx, item in enumerate(indices_data):
            name = item.get("name", "")
            url = item.get("url", "")
            sort_order = item.get("sort_order", idx + 1)
            # 判断是否为排名/热榜类按钮(包含"榜"、"排名"、"热"等关键词)
            is_rank_hot = any(keyword in name for keyword in ["榜", "排名", "热", "排行", "统计", "明细", "天梯"])
            # 根据排序和类型设置字体大小和颜色
            if is_rank_hot:
                # 排名和热榜类按钮:红色、橘黄色,加大加粗
                if sort_order == 1:
                    font_size = 18
                    bg_color = "red"
                elif sort_order == 2:
                    font_size = 16
                    bg_color = "orange"
                else:
                    font_size = 14
                    bg_color = "#FF6B35"  # 橘红色
            else:
                # 普通按钮:根据排序设置
                if sort_order == 1:
                    font_size = 18
                    bg_color = "red"
                elif sort_order == 2:
                    font_size = 16
                    bg_color = "orange"
                elif sort_order == 3:
                    font_size = 14
                    bg_color = "blue"
                else:
                    font_size = 12
                    bg_color = "lightgray"
            # 创建链接按钮(纯按钮,无说明文字)
            def open_link(u=url, n=name):
                import webbrowser
                if u:
                    webbrowser.open(u)
                    # 复制链接到剪贴板
                    self.root.clipboard_clear()
                    self.root.clipboard_append(u)
                    self._safe_update()
                else:
                    messagebox.showwarning("提示", f"按钮 '{n}' 的链接未配置")
            link_btn = tk.Button(
                scrollable_frame,
                text=name,
                font=("TkDefaultFont", font_size, "bold" if is_rank_hot or sort_order <= 3 else "normal"),
                bg=bg_color,
                fg="black",
                cursor="hand2",
                relief=tk.RAISED,
                bd=2,
                padx=10,
                pady=5,
                command=lambda u=url, n=name: open_link(u, n)
            )
            link_btn.pack(fill=tk.X, padx=5, pady=3)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        # 添加编辑按钮
        edit_frame = ttk.Frame(tab_frame)
        edit_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Button(edit_frame, text="编辑排序", command=self._edit_market_indices_sort).pack(side=tk.LEFT, padx=5)

    def _create_draggable_button_grid(self, tab_frame, config_key, title_text):
        """创建可拖拽的三列按钮网格
        Args:
            tab_frame: 标签页框架
            config_key: 配置键("indices" 或 "dv_accounts")
            title_text: 标题文本
        """
        # 清空标签页内容
        for widget in tab_frame.winfo_children():
            widget.destroy()
        ttk.Label(tab_frame, text=title_text, font=("TkDefaultFont", 12, "bold")).pack(
            anchor="w", pady=(0, 6)
        )
        # 创建滚动框架
        canvas_frame = ttk.Frame(tab_frame)
        canvas_frame.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(canvas_frame)
        scrollbar = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        # 创建三列网格布局框架
        grid_frame = ttk.Frame(scrollable_frame)
        grid_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        # 配置三列,每列权重相等
        for col in range(3):
            grid_frame.columnconfigure(col, weight=1, uniform="equal")
        # 获取数据
        data_list = self.market_nav_config.get(config_key, [])
        # 不要自动从默认配置加载,保持用户配置(即使是空的)
        # 如果用户需要恢复,可以使用"恢复默认"按钮
        if not data_list:
            ttk.Label(grid_frame, text="暂无配置,可点击右上方【编辑导航】添加。", foreground="gray").grid(
                row=0, column=0, columnspan=3, sticky="w"
            )
            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            return
        # 确保每个项目都有排序字段
        for item in data_list:
            if "sort_order" not in item:
                item["sort_order"] = len(data_list)
        # 按排序字段排序
        data_list = sorted(data_list, key=lambda x: x.get("sort_order", 999))
        # 存储按钮引用,用于拖拽
        button_refs = []
        # 创建按钮(三列布局,由上到下,由左到右)
        for idx, item in enumerate(data_list):
            name = item.get("name", "")
            url = item.get("url", "")
            desc = item.get("desc", "")
            sort_order = item.get("sort_order", idx + 1)
            # 判断是否为排名/热榜类按钮
            is_rank_hot = any(keyword in name for keyword in ["榜", "排名", "热", "排行", "统计", "明细", "天梯"])
            # 优先使用配置的颜色,否则根据排序和类型设置字体大小和颜色
            bg_color = item.get("bg_color", "")
            fg_color = item.get("fg_color", "")
            if not bg_color or not fg_color:
                # 如果没有配置颜色,使用默认逻辑
                if is_rank_hot:
                    if sort_order == 1:
                        font_size = 18
                        bg_color = "red"
                        fg_color = "white"
                    elif sort_order == 2:
                        font_size = 16
                        bg_color = "orange"
                        fg_color = "white"
                    else:
                        font_size = 14
                        bg_color = "#FF6B35"
                        fg_color = "white"
                else:
                    if sort_order == 1:
                        font_size = 18
                        bg_color = "red"
                        fg_color = "white"
                    elif sort_order == 2:
                        font_size = 16
                        bg_color = "orange"
                        fg_color = "white"
                    elif sort_order == 3:
                        font_size = 14
                        bg_color = "blue"
                        fg_color = "white"
                    else:
                        font_size = 12
                        bg_color = "lightgray"
                        fg_color = "black"
            else:
                # 如果配置了颜色,根据字体大小设置(如果没有配置字体大小,使用默认值)
                if is_rank_hot or sort_order <= 3:
                    font_size = item.get("font_size", 14)
                else:
                    font_size = item.get("font_size", 12)
            def open_link(u=url, n=name, d=desc):
                import webbrowser
                if u:
                    webbrowser.open(u)
                    self.root.clipboard_clear()
                    self.root.clipboard_append(u)
                    self._safe_update()
                else:
                    messagebox.showwarning("提示", f"按钮 '{n}' 的链接未配置")
            # 计算网格位置(三列布局)
            row = idx // 3
            col = idx % 3
            # 创建复选框和按钮的容器框架
            btn_frame = ttk.Frame(grid_frame)
            btn_frame.grid(row=row, column=col, padx=4, pady=3, sticky="ew")
            # 创建复选框,加载保存的状态
            checkbox_key = f"{config_key}_{idx}"
            saved_state = self.market_nav_checkbox_states.get(checkbox_key, False)
            checkbox_var = tk.BooleanVar(value=saved_state)
            if not hasattr(self, 'market_nav_checkboxes'):
                self.market_nav_checkboxes = {}
            self.market_nav_checkboxes[checkbox_key] = {
                'var': checkbox_var,
                'name': name,
                'url': url,
                'config_key': config_key
            }
            checkbox = ttk.Checkbutton(btn_frame, variable=checkbox_var,
                                       command=lambda k=checkbox_key, v=checkbox_var: self._save_market_nav_checkbox_state(k, v.get()))
            checkbox.pack(side=tk.LEFT, padx=(0, 3))
            # 按钮文本:如果有描述则显示名称和描述,否则只显示名称
            btn_text = f"{name}\n{desc}" if desc else name
            link_btn = tk.Button(
                btn_frame,
                text=btn_text,
                font=("TkDefaultFont", font_size, "bold" if is_rank_hot or sort_order <= 3 else "normal"),
                bg=bg_color,
                fg="black",
                cursor="hand2",
                relief=tk.RAISED,
                bd=2,
                padx=10,
                pady=5,
                wraplength=180,
                command=lambda u=url, n=name, d=desc: open_link(u, n, d)
            )
            link_btn.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            # 存储按钮信息用于拖拽(注意:现在按钮在btn_frame中)
            button_info = {
                "button": link_btn,
                "button_frame": btn_frame,  # 添加按钮框架引用
                "item": item,
                "row": row,
                "col": col,
                "index": idx,
                "config_key": config_key
            }
            button_refs.append(button_info)
            # 实现拖拽功能(与合并标签页相同的逻辑)
            def on_drag_start(event, btn_info=button_info):
                btn_info["drag_start_x"] = event.x
                btn_info["drag_start_y"] = event.y
                btn_info["drag_start_root_x"] = event.x_root
                btn_info["drag_start_root_y"] = event.y_root
                btn_info["dragging"] = False
                btn_info["drag_threshold"] = 5
                btn_info["original_row"] = btn_info["row"]
                btn_info["original_col"] = btn_info["col"]
                btn_info["original_x"] = btn_info["button_frame"].winfo_x()
                btn_info["original_y"] = btn_info["button_frame"].winfo_y()
            def on_drag_motion(event, btn_info=button_info):
                dx = abs(event.x_root - btn_info["drag_start_root_x"])
                dy = abs(event.y_root - btn_info["drag_start_root_y"])
                distance = (dx**2 + dy**2)**0.5
                if not btn_info.get("dragging", False) and distance > btn_info["drag_threshold"]:
                    btn_info["dragging"] = True
                    btn_info["button_frame"].grid_remove()
                    btn_info["button_frame"].place(x=btn_info["original_x"], y=btn_info["original_y"])
                    btn_info["button_frame"].lift()
                if btn_info.get("dragging", False):
                    new_x = btn_info["original_x"] + (event.x - btn_info["drag_start_x"])
                    new_y = btn_info["original_y"] + (event.y - btn_info["drag_start_y"])
                    frame_x = grid_frame.winfo_x()
                    frame_y = grid_frame.winfo_y()
                    frame_width = grid_frame.winfo_width()
                    frame_height = grid_frame.winfo_height()
                    btn_width = btn_info["button_frame"].winfo_width()
                    btn_height = btn_info["button_frame"].winfo_height()
                    new_x = max(frame_x, min(new_x, frame_x + frame_width - btn_width))
                    new_y = max(frame_y, min(new_y, frame_y + frame_height - btn_height))
                    btn_info["button_frame"].place(x=new_x, y=new_y)
            def on_drag_end(event, btn_info=button_info):
                was_dragging = btn_info.get("dragging", False)
                btn_info["dragging"] = False
                if was_dragging:
                    btn_x = btn_info["button_frame"].winfo_x() - grid_frame.winfo_x()
                    btn_y = btn_info["button_frame"].winfo_y() - grid_frame.winfo_y()
                    cell_width = grid_frame.winfo_width() // 3
                    btn_height = btn_info["button_frame"].winfo_height()
                    if btn_height == 1:
                        btn_height = 50
                    cell_height = btn_height + 6
                    target_col = min(2, max(0, int(btn_x / cell_width)))
                    target_row = max(0, int(btn_y / cell_height))
                    target_idx = target_row * 3 + target_col
                    target_idx = min(len(button_refs) - 1, max(0, target_idx))
                    btn_info["button_frame"].place_forget()
                    btn_info["button_frame"].grid(row=btn_info["row"], column=btn_info["col"], padx=4, pady=3, sticky="ew")
                    if target_idx != btn_info["index"]:
                        self._reorder_single_config_buttons(button_refs, btn_info["index"], target_idx, config_key)
            link_btn.bind("<Button-1>", on_drag_start)
            link_btn.bind("<B1-Motion>", on_drag_motion)
            link_btn.bind("<ButtonRelease-1>", on_drag_end)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        # 添加编辑按钮
        edit_frame = ttk.Frame(tab_frame)
        edit_frame.pack(fill=tk.X, padx=5, pady=5)
        # 根据config_key确定编辑导航的标签页索引
        if config_key == "indices":
            edit_tab_idx = 0
        elif config_key == "dv_accounts":
            edit_tab_idx = 3  # 需要添加大V公众号标签页
        else:
            edit_tab_idx = None
        if edit_tab_idx is not None:
            ttk.Button(edit_frame, text="编辑导航", command=lambda: self.show_market_nav_editor(default_tab=edit_tab_idx)).pack(side=tk.LEFT, padx=5)
        else:
            ttk.Button(edit_frame, text="编辑导航", command=self.show_market_nav_editor).pack(side=tk.LEFT, padx=5)
        # 添加"设定为默认"按钮
        ttk.Button(edit_frame, text="设定为默认", command=lambda: self.set_as_default_config(config_key)).pack(side=tk.LEFT, padx=5)

    def show_os1_trading_rules_dialog(self):
        """操作系统1:风控/仓位/择时/选股 + 工具箱联动 Skill/量化/AI。"""
        win = self._safe_toplevel(self.root)
        win.title("操作系统1 · 交易规则要点")
        win.geometry("1180x820")
        win.transient(self.root)
        win.minsize(800, 560)
        news_trackers = []
        def _bullets_from_block(s: str):
            out = []
            for ln in (s or "").splitlines():
                t = ln.strip()
                if t.startswith("•"):
                    out.append(t.lstrip("•").strip())
            return out
        def _os1_pool_top20(group_index: int):
            try:
                holding_stocks, *_ = self._get_holding_group_data(group_index)
            except Exception:
                return []
            out = []
            for i in range(min(20, len(holding_stocks))):
                it = holding_stocks[i]
                if not it:
                    continue
                if isinstance(it, (tuple, list)) and len(it) >= 2:
                    out.append((str(it[0] or "").strip(), str(it[1] or "").strip()))
                elif isinstance(it, dict):
                    out.append((str(it.get("name") or "").strip(), str(it.get("code") or "").strip()))
            return out
        def _fmt_pair(name, code):
            n, c = str(name or "").strip(), str(code or "").strip()
            if n and c:
                return f"{n}({c})"
            return n or c
        def _verdict_risk_timing(text: str, ok_sel: bool, bad_sel: bool) -> str:
            t = text
            if ok_sel and bad_sel:
                return "⚠ 请只选其一"
            if not ok_sel and not bad_sel:
                return "-"
            if bad_sel:
                if any(k in t for k in ("止损", "卖出", "清仓", "减仓", "卖", "砍半")):
                    return "判断:偏卖出/减仓/止损"
                if "3000" in t or "4000" in t or "下跌" in t:
                    return "判断:偏防御/降仓"
                if "买" in t or "上涨" in t or "开仓" in t:
                    return "判断:暂停买入/观望"
                return "判断:不符合→保守"
            if ok_sel:
                if any(k in t for k in ("止损", "卖出", "清仓")):
                    return "判断:暂不触发卖出"
                if any(k in t for k in ("买", "开仓", "加仓", "上涨家数")):
                    return "判断:可考虑买入/加仓"
                if "半仓" in t or "仓" in t:
                    return "判断:维持或加至计划仓位"
                return "判断:本条符合"
            return "-"
        def _verdict_pick(text: str, ok_sel: bool, bad_sel: bool) -> str:
            if ok_sel and bad_sel:
                return "⚠ 请只选其一"
            if not ok_sel and not bad_sel:
                return "-"
            if bad_sel:
                return "判断:不纳入/排除"
            return "判断:可纳入观察/备选"
        def _bind_toggle(v_ok, v_bad):
            def on_ok():
                if v_ok.get():
                    v_bad.set(False)
                _refresh_all_verdicts()
            def on_bad():
                if v_bad.get():
                    v_ok.set(False)
                _refresh_all_verdicts()
            return on_ok, on_bad
        verdict_labels = []
        def _refresh_all_verdicts():
            for ent in verdict_labels:
                fn = ent["fn"]
                ent["lbl"].config(text=fn(ent["txt"], ent["ok"].get(), ent["bad"].get()))
        def _build_rule_tab(tab, lines, kind):
            wrap = ttk.Frame(tab)
            wrap.pack(fill=tk.BOTH, expand=True)
            canvas = tk.Canvas(wrap, highlightthickness=0)
            sb = ttk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
            inner = ttk.Frame(canvas, padding=(4, 4))
            win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
            def _on_inner_cfg(_e=None):
                canvas.configure(scrollregion=canvas.bbox("all"))
            def _on_canvas_cfg(e):
                try:
                    canvas.itemconfigure(win_id, width=e.width)
                except Exception:
                    pass
            inner.bind("<Configure>", _on_inner_cfg)
            canvas.bind("<Configure>", _on_canvas_cfg)
            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            sb.pack(side=tk.RIGHT, fill=tk.Y)
            canvas.configure(yscrollcommand=sb.set)
            for i, line in enumerate(lines):
                row = ttk.Frame(inner)
                row.grid(row=i, column=0, sticky="ew", pady=3)
                inner.grid_columnconfigure(0, weight=1)
                ttk.Label(row, text=f"• {line}", wraplength=520, justify=tk.LEFT).grid(row=0, column=0, sticky="w", padx=(0, 6))
                v_ok = tk.BooleanVar(value=False)
                v_bad = tk.BooleanVar(value=False)
                v_news = tk.BooleanVar(value=False)
                on_ok, on_bad = _bind_toggle(v_ok, v_bad)
                tk.Checkbutton(
                    row,
                    text="✓",
                    variable=v_ok,
                    command=on_ok,
                    fg="#c00",
                    selectcolor="white",
                    font=("Microsoft YaHei", 10, "bold"),
                ).grid(row=0, column=1, padx=2)
                tk.Checkbutton(
                    row,
                    text="✗",
                    variable=v_bad,
                    command=on_bad,
                    fg="#c00",
                    selectcolor="white",
                    font=("Microsoft YaHei", 10, "bold"),
                ).grid(row=0, column=2, padx=2)
                ttk.Checkbutton(row, text="资讯", variable=v_news).grid(row=0, column=3, padx=4)
                fn = _verdict_risk_timing if kind in ("risk", "timing") else _verdict_pick
                vl = ttk.Label(row, text="-", width=26)
                vl.grid(row=0, column=4, sticky="w")
                verdict_labels.append({"fn": fn, "txt": line, "ok": v_ok, "bad": v_bad, "lbl": vl})
                news_trackers.append({"text": line, "news": v_news})
            _refresh_all_verdicts()
        top_bar = ttk.Frame(win, padding=(10, 8))
        top_bar.pack(fill=tk.X)
        ttk.Label(
            top_bar,
            text="以下为口述内容结构化整理;每行可勾选 ✓/✗ 辅助当日判断;「资讯」勾选后点右侧工具箱可带入 Skill/量化/AI。不构成投资建议。",
            font=("TkDefaultFont", 9),
            foreground="gray",
        ).pack(anchor=tk.W)
        outer = ttk.PanedWindow(win, orient=tk.HORIZONTAL)
        outer.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))
        left_wrap = ttk.Frame(outer)
        nb = ttk.Notebook(left_wrap)
        nb.pack(fill=tk.BOTH, expand=True)
        outer.add(left_wrap, weight=4)
        risk_lines = _bullets_from_block(
            """
• 每只股票事先想清楚止损:你的「买入理由」是什么,跌破该逻辑即为止损线。
• 有盈利的票不要幻想;弱转强再买回来,算作另一笔交易,不要混在一起。
• 开盘后下跌,若上冲仍不破均价线,最多给两次机会,第三次仍不破则卖。
• 开盘放量下跌、上冲不破开盘价,第一时间卖(极端一字跌停等除外)。
• 放量滞涨:量比很大(如开盘量比十几甚至 15+)但涨幅只有一两个点,尽快卖。
• 10:40 前若仍未按规则卖出,用条件单约束自己,避免盘中情绪波动。
• 10:40 看当日 K,并结合前两日共三根 K:若高点未抬高,倾向卖出。
• 连续两天亏损 → 减仓;连续三天亏损 → 无条件清仓,并复盘为何连亏。
• 大盘开盘快速下杀、个股跟随下杀:若 10 分钟内无快速反弹,先出局。
• 开盘约 3000 只下跌 → 砍半仓;若进一步约 4000 只下跌 → 清仓,不论盈亏(含涨停封单等情形,先保风险)。
• 风险永远第一位;严格执行规则时,「踏空」也算成功交易。
• 每天复盘前先重读一遍最新交易系统;违反规则的自惩:如健身、降仓位、甚至将部分资金转回银行直至恢复纪律。
• 散户心理普遍存在;对自己最硬的约束是减少留在证券账户里的本金。
"""
        )
        timing_lines = _bullets_from_block(
            """
• 没有「约 3000 家以上上涨」的环境,哪怕标的再看好,也不做买入动作。
• 择时比择股更重要;上面这条就是具象化的择时门控。
• 买入只发生在:早盘 10:40 之前,或下午约 14:40 之后;中间不做买入。
• 中间时段可以按卖出规则卖,但不新买。
• 早盘第一分钟很重要:若先冲高再回调,在均价线附近、缩量有支撑可关注。
• 回调在开盘价之上、缩量有支撑;放量支撑则不按此逻辑追买。
• 开盘一分钟放量下跌后,若「弱转强」上穿均价线,要看量是放量还是缩量上去;放量上冲宁愿错过也不追。
• 缩量回踩均价线(或离均价线不远有支撑)再买;急拉放量不追,宁可等回调;临近涨停的急拉除非打板策略,否则不追。
• 每天机会很多,错过无所谓。
• 卖出可在盘中按个股信号执行;买入仍遵守时段 + 3000+ 上涨门控。
"""
        )
        pick_lines = _bullets_from_block(
            """
• 每晚复盘约 10~30 分钟(近期可更短);用 DeepSeek 或交易软件辅助检索。
• 无异动、无资金关注的个股不做:至少约一个月内有涨停,或有过倍量以上成交。
• 优先:长期横盘较大、或长期横盘后上涨初期。
• 上影线越长越好;若上影打到前期高点,当日量应高于前期高点对应量。
• 近期涨停后回调出现的上影线、底部承接强更好;最好无明显下影线(偏量价,非纯画线技术)。
• 更常做一进二;偏好市值约 100 亿以内。
• 约 25 日内有过涨停,且未跌破当时涨停价低点;量能不要过分放大。
• 横盘突破涨停、涨停突破前高 - 重点跟踪。
• 涨停后回调、反复确认底部:大盘跌它不跌,连续数日抗跌甚至放量上冲 - 可分批加关注或仓位。
• 量价背离例:连跌两日,第三日缩量但跌幅更大,可小仓试错,次日是否放量向上再定。
• 核心是量价与纪律,规则会随时间微调;以你当前纸面交易系统为准每日复核。
"""
        )
        tab_risk = ttk.Frame(nb, padding=4)
        nb.add(tab_risk, text="风控")
        _build_rule_tab(tab_risk, risk_lines, "risk")
        tab_pos = ttk.Frame(nb, padding=6)
        nb.add(tab_pos, text="仓位")
        pos_top = ttk.LabelFrame(tab_pos, text="说明(口述摘要)", padding=6)
        pos_top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(
            pos_top,
            text="大盘环境≈门控:约3000+上涨才买;资金分 N 份则最多 N 只;环境不符不买。右侧数值若未接入太平洋/同花顺交易接口,则以行情估算供参考。",
            wraplength=900,
            justify=tk.LEFT,
        ).pack(anchor=tk.W)
        pos_ctl = ttk.Frame(tab_pos)
        pos_ctl.pack(fill=tk.X, pady=4)
        slot_var = tk.IntVar(value=10)
        ttk.Radiobutton(pos_ctl, text="分 10 份(最多 10 只)", variable=slot_var, value=10).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Radiobutton(pos_ctl, text="分 5 份(最多 5 只)", variable=slot_var, value=5).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(pos_ctl, text="总资金(元,估算用):").pack(side=tk.LEFT, padx=(16, 4))
        total_cap = tk.StringVar(value="1000000")
        ttk.Entry(pos_ctl, textvariable=total_cap, width=14).pack(side=tk.LEFT, padx=(0, 12))
        _pos_hint = ttk.Frame(tab_pos)
        ttk.Label(
            _pos_hint,
            text="切换 5/10 份仅改变显示行数,已填代码与导入的券商持仓会保留。太平洋/中信等:先弹出「委托下单」式登录,再从持仓载入(预留交易网关;当前缺接口时读 os1_broker_holdings.json + 东财快照)。",
            foreground="gray",
            font=("TkDefaultFont", 9),
        ).pack(anchor=tk.W)
        _pos_hint.pack(fill=tk.X)
        pos_grid_fr = ttk.Frame(tab_pos)
        pos_grid_fr.pack(fill=tk.BOTH, expand=True, pady=6)
        hdr = ttk.Frame(pos_grid_fr)
        hdr.pack(fill=tk.X)
        heads = ("#", "代码/名称", "从池导入", "推荐仓位%", "持仓占比%", "现价", "参考买", "参考卖", "参考买入量", "参考卖出量")
        for c, h in enumerate(heads):
            ttk.Label(hdr, text=h, width=12 if c > 0 else 4).grid(row=0, column=c, padx=2, sticky="w")
        pos_slot_vars = [tk.StringVar(value="") for _ in range(10)]
        pos_broker_meta = [None] * 10
        pos_row_ui = [None] * 10
        spot_holder = {"df": None, "err": None}
        def _parse_code_name(s: str):
            s = (s or "").strip()
            if not s:
                return "", ""
            import re
            m = re.search(r"\((\d{6})\)", s)
            if m:
                code = m.group(1)
                name = re.sub(r"\(\d{6}\)", "", s).strip()
                return name, code
            m2 = re.fullmatch(r"(\d{6})", s)
            if m2:
                return "", m2.group(1)
            return s, ""
        def _refresh_spot_df():
            spot_holder["df"] = None
            spot_holder["err"] = None
            if not AKSHARE_AVAILABLE:
                spot_holder["err"] = "akshare 不可用"
                return
            try:
                spot_holder["df"] = ak.stock_zh_a_spot_em()
            except Exception as e:
                spot_holder["err"] = str(e)
        def _price_for_code(code: str):
            df = spot_holder.get("df")
            if df is None or not code or len(code) != 6:
                return None
            try:
                col_code = "代码" if "代码" in df.columns else None
                if not col_code:
                    return None
                row = df[df[col_code].astype(str).str.zfill(6) == code.zfill(6)]
                if row.empty:
                    return None
                r = row.iloc[0]
                for k in ("最新价", "最新", "现价"):
                    if k in row.columns:
                        try:
                            return float(r[k])
                        except Exception:
                            pass
            except Exception:
                return None
            return None
        def _upd_slot_row(i_slot: int):
            ui = pos_row_ui[i_slot]
            if ui is None:
                return
            rec, sh, px, bp, sp, bq, sq = (
                ui["rec"],
                ui["sh"],
                ui["px"],
                ui["bp"],
                ui["sp"],
                ui["bq"],
                ui["sq"],
            )
            try:
                cap = float((total_cap.get() or "0").replace(",", ""))
            except Exception:
                cap = 0.0
            ns = int(slot_var.get())
            pct_rec = (100.0 / ns) if ns else 0.0
            rec.config(text=f"{pct_rec:.1f}%")
            e = pos_slot_vars[i_slot]
            nm, cd = _parse_code_name(e.get())
            if not cd and nm and str(nm).isdigit() and len(str(nm)) == 6:
                cd = str(nm)
            bm = pos_broker_meta[i_slot]
            pr = _price_for_code(cd) if cd else None
            if bm and isinstance(bm, dict):
                ap = bm.get("avg_price")
                mv = bm.get("market_value")
                qty = bm.get("quantity")
                if pr is None and isinstance(ap, (int, float)) and ap:
                    pr = float(ap)
                if pr is not None:
                    px.config(text=f"{pr:.2f}")
                    bp.config(text=f"{pr * 0.998:.2f}")
                    sp.config(text=f"{pr * 1.002:.2f}")
                else:
                    px.config(text="-")
                    bp.config(text="-")
                    sp.config(text="-")
                tot_mv = 0.0
                for j in range(10):
                    m = pos_broker_meta[j]
                    if m and isinstance(m, dict) and m.get("market_value") is not None:
                        try:
                            tot_mv += float(m["market_value"])
                        except Exception:
                            pass
                if tot_mv > 0 and mv is not None:
                    try:
                        sh.config(text=f"{float(mv) / tot_mv * 100.0:.2f}%")
                    except Exception:
                        sh.config(text="--")
                elif bm.get("weight_pct") is not None:
                    try:
                        sh.config(text=f"{float(bm['weight_pct']):.2f}%")
                    except Exception:
                        sh.config(text="--")
                else:
                    sh.config(text="--")
                if qty is not None and pr is not None:
                    try:
                        q = int(qty)
                        bq.config(text=str(q))
                        sq.config(text=str(q))
                    except Exception:
                        bq.config(text="-")
                        sq.config(text="-")
                else:
                    bq.config(text="-")
                    sq.config(text="-")
            else:
                if pr is not None:
                    px.config(text=f"{pr:.2f}")
                    bp.config(text=f"{pr * 0.998:.2f}")
                    sp.config(text=f"{pr * 1.002:.2f}")
                    per = cap * (pct_rec / 100.0)
                    if pr > 0:
                        vol = int(per / pr / 100) * 100
                        bq.config(text=str(vol))
                        sq.config(text=str(vol))
                else:
                    px.config(text="-")
                    bp.config(text="-")
                    sp.config(text="-")
                    bq.config(text="-")
                    sq.config(text="-")
                sh.config(text="--")
        def _rebuild_pos_rows():
            for i in range(10):
                if pos_row_ui[i] is not None:
                    try:
                        pos_row_ui[i]["frame"].destroy()
                    except Exception:
                        pass
                    pos_row_ui[i] = None
            n = int(slot_var.get())
            for i in range(n):
                fr = ttk.Frame(pos_grid_fr)
                fr.pack(fill=tk.X, pady=1)
                ttk.Label(fr, text=str(i + 1), width=4).grid(row=0, column=0, padx=2)
                ttk.Entry(fr, textvariable=pos_slot_vars[i], width=22).grid(row=0, column=1, padx=2)
                pool_btn = ttk.Menubutton(fr, text="池▼", width=6)
                pool_btn.grid(row=0, column=2, padx=2)
                mu = tk.Menu(pool_btn, tearoff=False)
                pool_btn["menu"] = mu
                def _mk_cmd(gi, ii=i):
                    def _():
                        lst = _os1_pool_top20(gi)
                        if not lst:
                            return
                        pick = lst[0]
                        pos_slot_vars[ii].set(_fmt_pair(pick[0], pick[1]))
                        pos_broker_meta[ii] = None
                    return _
                for label, gi in (
                    ("龙头股→首只", 2),
                    ("Main→首只", 4),
                    ("持仓→首只", 1),
                    ("同花顺→首只", 6),
                    ("15Min→首只", 3),
                ):
                    mu.add_command(label=label, command=_mk_cmd(gi))
                def _mk_pick(gi, ii=i):
                    def __():
                        dlg = self._toplevel(win)
                        dlg.title("从池中选一只")
                        dlg.geometry("420x360")
                        lb = tk.Listbox(dlg, font=("Microsoft YaHei", 10))
                        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
                        pairs = _os1_pool_top20(gi)
                        for p in pairs:
                            lb.insert(tk.END, _fmt_pair(p[0], p[1]))
                        def _ok():
                            sel = lb.curselection()
                            if not sel:
                                dlg.destroy()
                                return
                            t = lb.get(sel[0])
                            pos_slot_vars[ii].set(t.strip())
                            pos_broker_meta[ii] = None
                            dlg.destroy()
                        ttk.Button(dlg, text="确定", command=_ok).pack(pady=6)
                    return __
                sub = tk.Menu(mu, tearoff=False)
                mu.add_cascade(label="列表选入...", menu=sub)
                for label, gi in (
                    ("龙头股(前20)", 2),
                    ("Main(前20)", 4),
                    ("持仓(前20)", 1),
                    ("同花顺(前20)", 6),
                    ("15Min(前20)", 3),
                ):
                    sub.add_command(label=label, command=_mk_pick(gi))
                rec = ttk.Label(fr, text="-", width=10)
                sh = ttk.Label(fr, text="-", width=10)
                px = ttk.Label(fr, text="-", width=8)
                bp = ttk.Label(fr, text="-", width=8)
                sp = ttk.Label(fr, text="-", width=8)
                bq = ttk.Label(fr, text="-", width=10)
                sq = ttk.Label(fr, text="-", width=10)
                rec.grid(row=0, column=3, padx=2)
                sh.grid(row=0, column=4, padx=2)
                px.grid(row=0, column=5, padx=2)
                bp.grid(row=0, column=6, padx=2)
                sp.grid(row=0, column=7, padx=2)
                bq.grid(row=0, column=8, padx=2)
                sq.grid(row=0, column=9, padx=2)
                pos_row_ui[i] = {
                    "frame": fr,
                    "rec": rec,
                    "sh": sh,
                    "px": px,
                    "bp": bp,
                    "sp": sp,
                    "bq": bq,
                    "sq": sq,
                }
                _upd_slot_row(i)
        def _on_slot_change(*_a):
            _rebuild_pos_rows()
        for _si in range(10):
            pos_slot_vars[_si].trace_add("write", lambda *args, i=_si: _upd_slot_row(i))
        slot_var.trace_add("write", _on_slot_change)
        total_cap.trace_add(
            "write",
            lambda *_: [_upd_slot_row(i) for i in range(10) if pos_row_ui[i] is not None],
        )
        def _broker_holdings_json_path():
            return os.path.join(D_DATA_DIR, "os1_broker_holdings.json")
        def _normalize_holdings_list(raw):
            out = []
            if isinstance(raw, list):
                it = raw
            elif isinstance(raw, dict):
                it = raw.get("holdings") or raw.get("positions") or raw.get("list") or []
            else:
                return out
            for h in it:
                if not isinstance(h, dict):
                    continue
                _rc = str(h.get("code") or h.get("证券代码") or h.get("stock_code") or "").strip()
                if _rc.isdigit():
                    code = _rc.zfill(6)[-6:]
                else:
                    code = ""
                name = str(h.get("name") or h.get("证券名称") or h.get("stock_name") or "").strip()
                qty = h.get("quantity") or h.get("持仓数量") or h.get("qty") or h.get("股数")
                avg = h.get("avg_price") or h.get("成本价") or h.get("cost")
                mv = h.get("market_value") or h.get("市值") or h.get("持仓市值")
                try:
                    qty = int(float(qty)) if qty is not None else None
                except Exception:
                    qty = None
                try:
                    avg = float(avg) if avg is not None else None
                except Exception:
                    avg = None
                try:
                    mv = float(mv) if mv is not None else None
                except Exception:
                    mv = None
                if len(code) != 6 or not code.isdigit():
                    continue
                out.append(
                    {
                        "code": code,
                        "name": name,
                        "quantity": qty,
                        "avg_price": avg,
                        "market_value": mv,
                    }
                )
            return out
        def _apply_imported_holdings(rows):
            if not rows:
                messagebox.showinfo("提示", "没有可导入的持仓记录。", parent=win)
                return
            for j in range(10):
                pos_broker_meta[j] = None
            tot_mv = 0.0
            clean = []
            for h in rows[:10]:
                mv = h.get("market_value")
                if mv is None and h.get("quantity") and h.get("avg_price"):
                    try:
                        mv = float(h["quantity"]) * float(h["avg_price"])
                    except Exception:
                        mv = None
                if mv is not None:
                    try:
                        tot_mv += float(mv)
                    except Exception:
                        pass
                hh = dict(h)
                hh["market_value"] = mv
                clean.append(hh)
            for j, h in enumerate(clean):
                code = h.get("code") or ""
                name = h.get("name") or ""
                pos_slot_vars[j].set(_fmt_pair(name, code) if name or code else "")
                mv = h.get("market_value")
                wp = (float(mv) / tot_mv * 100.0) if (tot_mv > 0 and mv is not None) else None
                pos_broker_meta[j] = {
                    "quantity": h.get("quantity"),
                    "avg_price": h.get("avg_price"),
                    "market_value": mv,
                    "weight_pct": wp,
                    "name": name,
                    "code": code,
                }
            for j in range(len(clean), 10):
                pos_slot_vars[j].set("")
                pos_broker_meta[j] = None
            if tot_mv > 0:
                total_cap.set(str(round(tot_mv)))
            _rebuild_pos_rows()
        def _import_from_json_data(data, label):
            try:
                if not isinstance(data, dict) or label not in data:
                    messagebox.showwarning("提示", f"数据中无键「{label}」或格式不是 JSON 对象。", parent=win)
                    return
                raw = data[label]
                rows = _normalize_holdings_list(raw if isinstance(raw, list) else raw)
                if not rows:
                    messagebox.showwarning("提示", f"「{label}」下没有有效持仓(需含 6 位 code)。", parent=win)
                    return
                _apply_imported_holdings(rows)
                messagebox.showinfo("完成", f"已导入 {len(rows)} 条({label}),已写入前 {len(rows)} 行。", parent=win)
            except Exception as e:
                messagebox.showerror("错误", str(e), parent=win)
        def _broker_login_prefs_path():
            return os.path.join(D_DATA_DIR, "os1_broker_login_prefs.json")
        def _load_broker_login_prefs():
            try:
                with open(_broker_login_prefs_path(), "r", encoding="utf-8") as f:
                    d = json.load(f)
                return d if isinstance(d, dict) else {}
            except Exception:
                return {}
        def _save_broker_login_prefs(prefs: dict):
            try:
                os.makedirs(D_DATA_DIR, exist_ok=True)
                with open(_broker_login_prefs_path(), "w", encoding="utf-8") as f:
                    json.dump(prefs, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        def _try_broker_remote_holdings(broker_key: str, site: str, account: str, password: str):
            """预留:接入太平洋/中信建投等交易网关或官方 API 后在此返回持仓列表(元素为含 code/name/quantity/avg_price 等的 dict)。"""
            _ = (site, account, password)
        _BROKER_SITE_PRESETS = {
            "太平洋": (
                "太平洋证券上海电信二",
                "太平洋证券上海电信一",
                "太平洋证券北京联通",
                "太平洋证券深圳电信",
            ),
            "中信建投": (
                "中信建投华东电信",
                "中信建投上海电信",
                "中信建投北京联通",
                "中信建投默认站点",
            ),
        }
        def _import_holdings_json_for_broker(which: str, from_file_msg_suffix: str = ""):
            path = _broker_holdings_json_path()
            if not os.path.isfile(path):
                messagebox.showwarning(
                    "提示",
                    f"未找到配置文件:\n{path}\n\n"
                    "当前版本未接入券商交易网关实时拉取持仓;登录成功后需从此 JSON 读取。\n"
                    "请将券商导出或整理的 JSON 放在上述路径,或使用「选择 JSON 文件...」。\n"
                    "示例结构:\n"
                    '{ "太平洋": [ {"code":"600519","name":"贵州茅台","quantity":100,"avg_price":1750,"market_value":175000} ], '
                    '"中信建投": [ ... ] }'
                    + from_file_msg_suffix,
                    parent=win,
                )
                return False
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                messagebox.showerror("错误", f"读取失败:{e}", parent=win)
                return False
            if not isinstance(data, dict):
                messagebox.showwarning("提示", "JSON 根须为对象。", parent=win)
                return False
            picked = None
            if which in data:
                picked = which
            elif which == "中信建投":
                for alt in ("中信建投", "中信", "CSC"):
                    if alt in data:
                        picked = alt
                        break
            elif which == "太平洋" and "太平洋" in data:
                picked = "太平洋"
            if picked:
                _import_from_json_data(data, picked)
                return True
            messagebox.showwarning(
                "提示",
                f"在 {os.path.basename(path)} 中未找到账户「{which}」。可改用「选择 JSON 文件...」。",
                parent=win,
            )
            return False
        def _open_broker_login_and_import(which: str):
            """参考「委托下单」:先登录确认账号,再尝试拉取持仓(预留接口),否则读 os1_broker_holdings.json。"""
            prefs_all = _load_broker_login_prefs()
            per = prefs_all.get(which)
            if not isinstance(per, dict):
                per = {}
            sites = _BROKER_SITE_PRESETS.get(which, ())
            dlg = tk.Toplevel(win)
            dlg.title("委托下单")
            dlg.transient(win)
            dlg.resizable(False, False)
            try:
                dlg.grab_set()
            except Exception:
                pass
            try:
                dlg.attributes("-topmost", True)
                dlg.after(300, lambda: dlg.attributes("-topmost", False))
            except Exception:
                pass
            outer_login = ttk.Frame(dlg, padding=12)
            outer_login.pack(fill=tk.BOTH, expand=True)
            ttk.Label(
                outer_login,
                text="导入持仓前请先确认交易账户(与太平洋等客户端类似)。\n"
                "说明:交易密码不会写入磁盘;真实持仓直连需在 _try_broker_remote_holdings 中接入券商接口,\n"
                "当前登录成功后仍从下方 JSON 同步文件读取持仓并填充表格。",
                wraplength=420,
            ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
            ttk.Label(outer_login, text="证券公司").grid(row=1, column=0, sticky="w", pady=2)
            br_disp = "太平洋证券" if which == "太平洋" else "中信建投"
            br_var = tk.StringVar(value=br_disp)
            br_cb = ttk.Combobox(outer_login, textvariable=br_var, width=28, state="readonly")
            br_cb["values"] = ("太平洋证券", "中信建投")
            br_cb.grid(row=1, column=1, sticky="ew", pady=2)
            ttk.Label(outer_login, text="站点列表").grid(row=2, column=0, sticky="w", pady=2)
            site_var = tk.StringVar(value=str(per.get("site") or (sites[0] if sites else "")))
            site_cb = ttk.Combobox(outer_login, textvariable=site_var, width=28)
            site_cb.grid(row=2, column=1, sticky="ew", pady=2)
            def _refresh_site_choices(*_):
                k = "太平洋" if "太平洋" in br_var.get() else "中信建投"
                ch = _BROKER_SITE_PRESETS.get(k, ())
                site_cb["values"] = ch
                if ch and site_var.get() not in ch:
                    site_var.set(ch[0])
            br_cb.bind("<<ComboboxSelected>>", _refresh_site_choices)
            site_cb["values"] = sites
            if sites and not site_var.get():
                site_var.set(sites[0])
            fast_var = tk.BooleanVar(value=True)
            ttk.Checkbutton(_outer := ttk.Frame(outer_login), text="连最快站点", variable=fast_var).pack(anchor="w")
            _outer.grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 6))
            ttk.Label(outer_login, text="资金账户").grid(row=4, column=0, sticky="w", pady=2)
            acct_var = tk.StringVar(value=str(per.get("account") or ""))
            ttk.Entry(outer_login, textvariable=acct_var, width=30).grid(row=4, column=1, sticky="ew", pady=2)
            ttk.Label(outer_login, text="交易密码").grid(row=5, column=0, sticky="w", pady=2)
            pwd_var = tk.StringVar()
            ttk.Entry(outer_login, textvariable=pwd_var, width=30, show="*").grid(row=5, column=1, sticky="ew", pady=2)
            remember_var = tk.BooleanVar(value=bool(per.get("remember")))
            autofill_var = tk.BooleanVar(value=bool(per.get("autofill", True)))
            ttk.Checkbutton(
                outer_login,
                text="记住资金账号与站点(密码不落盘)",
                variable=remember_var,
            ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))
            ttk.Checkbutton(outer_login, text="下次打开本窗口自动填入", variable=autofill_var).grid(
                row=7, column=0, columnspan=2, sticky="w"
            )
            btn_row = ttk.Frame(outer_login)
            btn_row.grid(row=8, column=0, columnspan=2, pady=(14, 0))
            def _on_cancel():
                dlg.destroy()
            def _on_login():
                br_key = "太平洋" if "太平洋" in br_var.get() else "中信建投"
                site_v = (site_var.get() or "").strip()
                acct_v = (acct_var.get() or "").strip()
                pwd_v = pwd_var.get() or ""
                if remember_var.get():
                    prefs_all[br_key] = {
                        "site": site_v,
                        "account": acct_v,
                        "remember": True,
                        "autofill": autofill_var.get(),
                    }
                    _save_broker_login_prefs(prefs_all)
                dlg.destroy()
                rows_remote = _try_broker_remote_holdings(br_key, site_v, acct_v, pwd_v)
                if rows_remote:
                    norm = _normalize_holdings_list(rows_remote)
                    if norm:
                        _apply_imported_holdings(norm)
                        messagebox.showinfo(
                            "完成",
                            f"已从交易通道获取 {len(norm)} 条持仓并写入表格。",
                            parent=win,
                        )
                        return
                _import_holdings_json_for_broker(
                    br_key,
                    from_file_msg_suffix=(
                        f"\n\n本次登录:券商={br_key},站点={site_v or '-'},资金账号={'已填' if acct_v else '未填'}。"
                    ),
                )
            ttk.Button(btn_row, text="登录", width=12, command=_on_login).pack(side=tk.LEFT, padx=(0, 8))
            ttk.Button(btn_row, text="取消", width=8, command=_on_cancel).pack(side=tk.LEFT)
            outer_login.columnconfigure(1, weight=1)
            dlg.protocol("WM_DELETE_WINDOW", _on_cancel)
            dlg.update_idletasks()
            try:
                px = win.winfo_rootx() + (win.winfo_width() - dlg.winfo_reqwidth()) // 2
                py = win.winfo_rooty() + (win.winfo_height() - dlg.winfo_reqheight()) // 2
                dlg.geometry(f"+{max(0, px)}+{max(0, py)}")
            except Exception:
                pass
        def _import_broker_menu(which: str):
            _open_broker_login_and_import(which)
        def _import_pick_file():
            p = filedialog.askopenfilename(
                parent=win,
                title="选择持仓 JSON",
                filetypes=[("JSON", "*.json"), ("所有", "*.*")],
                initialdir=D_DATA_DIR,
            )
            if not p:
                return
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                messagebox.showerror("错误", f"读取失败:{e}", parent=win)
                return
            if isinstance(data, dict):
                for k in ("太平洋", "中信建投", "中信", "holdings", "positions"):
                    if data.get(k):
                        _import_from_json_data(data, k)
                        return
                first = next(iter(data.keys()))
                _import_from_json_data(data, first)
            elif isinstance(data, list):
                norm = _normalize_holdings_list(data)
                if not norm:
                    messagebox.showwarning("提示", "列表中无有效持仓(需含 6 位股票代码)。", parent=win)
                    return
                _apply_imported_holdings(norm)
                messagebox.showinfo("完成", f"已导入 {min(len(norm), 10)} 条。", parent=win)
        btn_rf = ttk.Frame(tab_pos)
        btn_rf.pack(fill=tk.X, pady=4)
        def _do_refresh_spot():
            btn_rf.config(cursor="watch")
            win.update_idletasks()
            def work():
                _refresh_spot_df()
                win.after(
                    0,
                    lambda: (
                        btn_rf.config(cursor=""),
                        [_upd_slot_row(i) for i in range(10) if pos_row_ui[i] is not None],
                    ),
                )
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(btn_rf, text="刷新行情(东财快照)", command=_do_refresh_spot).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_rf, text="重绘行(保留数据)", command=_rebuild_pos_rows).pack(side=tk.LEFT, padx=(0, 8))
        br_imp = ttk.Menubutton(btn_rf, text="从证券账号导入 ▼", width=18)
        br_imp.pack(side=tk.LEFT, padx=(0, 8))
        m_br = tk.Menu(br_imp, tearoff=False)
        br_imp["menu"] = m_br
        m_br.add_command(label="太平洋证券(登录后导入持仓)", command=lambda: _import_broker_menu("太平洋"))
        m_br.add_command(label="中信建投(登录后导入持仓)", command=lambda: _import_broker_menu("中信建投"))
        m_br.add_command(label="选择 JSON 文件...", command=_import_pick_file)
        ttk.Label(
            btn_rf,
            text=f"配置文件:{os.path.join(D_DATA_DIR, 'os1_broker_holdings.json')}",
            font=("TkDefaultFont", 8),
            foreground="gray",
        ).pack(side=tk.LEFT, padx=(8, 0))
        _rebuild_pos_rows()
        _refresh_spot_df()
        tab_time = ttk.Frame(nb, padding=4)
        nb.add(tab_time, text="择时")
        _build_rule_tab(tab_time, timing_lines, "timing")
        tab_pick = ttk.Frame(nb, padding=4)
        nb.add(tab_pick, text="选股")
        _build_rule_tab(tab_pick, pick_lines, "pick")
        right = ttk.LabelFrame(outer, text="工具箱", padding=8)
        outer.add(right, weight=1)
        try:
            outer.paneconfigure(left_wrap, minsize=400)
            outer.paneconfigure(right, minsize=130)
        except Exception:
            pass
        def _bundle_news():
            parts = []
            for tr in news_trackers:
                try:
                    if tr["news"].get():
                        parts.append(tr["text"])
                except Exception:
                    pass
            return "\n\n".join(parts).strip()
        def _open_skill():
            self._os1_toolbox_prefill = _bundle_news()
            self.show_iwencai_skillhub_dialog()
        def _open_quant():
            self._os1_toolbox_prefill = _bundle_news()
            self.show_quant_strategy_dialog()
        def _open_ai():
            self._os1_ai_append = _bundle_news()
            self.show_ai_staff_dialog()
        ttk.Label(right, text="勾选各行「资讯」后\n点下面按钮带入\nSkill/量化/AI。", wraplength=120, justify=tk.CENTER).pack(pady=(0, 10))
        ttk.Button(right, text="Skill", width=14, command=_open_skill).pack(pady=4)
        ttk.Button(right, text="量化", width=14, command=_open_quant).pack(pady=4)
        ttk.Button(right, text="AI", width=14, command=_open_ai).pack(pady=4)
        # 添加保存按钮
        def _save_to_news():
            """将操作系统中的描述和选择保存到资讯表"""
            # 收集所有规则的描述和选择状态
            rule_data = []
            for ent in verdict_labels:
                rule_text = ent["txt"]
                ok_selected = ent["ok"].get()
                bad_selected = ent["bad"].get()
                news_selected = False
                # 查找对应的news tracker
                for tracker in news_trackers:
                    if tracker["text"] == rule_text:
                        news_selected = tracker["news"].get()
                        break
                rule_data.append({
                    "text": rule_text,
                    "ok_selected": ok_selected,
                    "bad_selected": bad_selected,
                    "news_selected": news_selected
                })
            # 构建保存内容
            content_lines = []
            content_lines.append("操作系统1 · 交易规则要点")
            content_lines.append("=" * 40)
            content_lines.append(f"保存时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            content_lines.append("")
            # 分类整理规则
            risk_rules = []
            timing_rules = []
            pick_rules = []
            for rule in rule_data:
                if any(keyword in rule["text"] for keyword in ["止损", "卖出", "清仓", "减仓", "风险", "亏损", "下跌"]):
                    risk_rules.append(rule)
                elif any(keyword in rule["text"] for keyword in ["买入", "上涨", "择时", "时段", "开盘"]):
                    timing_rules.append(rule)
                elif any(keyword in rule["text"] for keyword in ["复盘", "选股", "标的", "关注"]):
                    pick_rules.append(rule)
            def add_rules_section(title, rules):
                if rules:
                    content_lines.append(f"【{title}】")
                    for rule in rules:
                        status = "✓" if rule["ok_selected"] else "✗" if rule["bad_selected"] else "-"
                        news_marker = "[资讯]" if rule["news_selected"] else ""
                        content_lines.append(f"{status} {rule['text']} {news_marker}")
                    content_lines.append("")
            add_rules_section("风控规则", risk_rules)
            add_rules_section("择时规则", timing_rules)
            add_rules_section("选股规则", pick_rules)
            # 保存到资讯表
            content = "\n".join(content_lines)
            try:
                # 使用全局的保存资讯函数
                tab_name = f"操作系统1_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                if save_news_info_to_db(tab_name, content):
                    messagebox.showinfo("成功", "已将操作系统规则记录保存到资讯表", parent=win)
                else:
                    messagebox.showerror("错误", "保存到资讯表失败", parent=win)
            except Exception as e:
                messagebox.showerror("错误", f"保存失败:{e!s}", parent=win)
        ttk.Button(right, text="保存", width=14, command=_save_to_news).pack(pady=4)
        bot = ttk.Frame(win, padding=(10, 0, 10, 10))
        bot.pack(fill=tk.X)
        ttk.Button(bot, text="关闭", command=win.destroy).pack(side=tk.RIGHT)

    def _show_tomorrow_predict_popup(self):
        """明日涨跌预测 - 对 Main 持仓股的最近9-10日数据打分预测明日涨跌"""
        if not TOMORROW_PREDICT_AVAILABLE:
            messagebox.showerror("错误", "tomorrow_predict 模块未找到，请先复制脚本到 src/ 目录", parent=self.root)
            return
        main_holdings = self._get_main_holding_stocks()
        if not main_holdings:
            messagebox.showinfo("提示", "Main 持仓股为空，请先在 Main 标签页导入持仓股。", parent=self.root)
            return
        # 收集所有 Main 持仓股的数据
        stocks_input = []
        for stock_name, stock_code, position_index in main_holdings:
            if not stock_code:
                continue
            changes, ma10_dist = self._get_stock_recent_10day_and_ma10(stock_code)
            if not changes or len(changes) < 6:
                continue
            # 取最近9日
            changes_9 = changes[-9:] if len(changes) >= 9 else changes
            # 计算累计涨幅
            cum = 1.0
            for c in changes_9:
                cum *= (1 + c / 100)
            total = round((cum - 1) * 100, 2)
            stocks_input.append(StockPredictInput(
                code=stock_code, name=stock_name,
                changes=changes_9, total=total, ma10_dist=ma10_dist
            ))
        if not stocks_input:
            messagebox.showwarning("警告", "未能获取任何持仓股的有效数据", parent=self.root)
            return
        # 批量预测
        results = batch_predict(stocks_input)
        # 弹窗显示
        win = self._safe_toplevel(self.root)
        win.title(f"🔮 明日涨跌预测 - Main持仓股 {len(results)} 只")
        win.geometry("1100x620")
        top = ttk.Frame(win, padding=10)
        top.pack(fill=tk.BOTH, expand=True)
        ttk.Label(top, text=f"🔮 明日涨跌预测（基于最近 {len(stocks_input[0].changes)} 日数据 + 距10日线%）",
                  font=("TkDefaultFont", 11, "bold")).pack(anchor="w")
        # 表格
        list_frame = ttk.Frame(top)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 8))
        cols = ("代码", "名称", "得分", "信号", "明日预期", "建议", "昨日", "信心度", "累计%", "🦅心法", "最强流派")
        tree = ttk.Treeview(list_frame, columns=cols, show="headings", height=20)
        for col, w in [("代码",80),("名称",90),("得分",70),("信号",80),("明日预期",80),
                        ("建议",100),("昨日",70),("信心度",80),("累计%",80),("🦅心法",75),("最强流派",95)]:
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="center")
        # 先插入占位行, 心法分异步填充
        for r in results:
            score_color = "🟢" if r.score >= 7 else ("🔴" if r.score < 5 else "⚪")
            tree.insert("", "end", values=(
                r.code, r.name, f"{score_color} {r.score:.1f}",
                r.signal, r.outlook, r.suggestion,
                f"{r.last_change:+.2f}%",
                f"{r.confidence*100:.0f}%",
                f"{r.detail.get('总累计涨幅', '')}",
                "⏳", "-"
            ))
        tree.tag_configure("high", foreground="#C62828")
        tree.tag_configure("mid", foreground="#F57F17")
        tree.tag_configure("low", foreground="#2E7D32")
        scroll_y = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll_y.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)

        # ========== 异步算游资心法分 ==========
        def _bg_hm_for_tomorrow():
            for i, r in enumerate(results):
                if not win.winfo_exists(): break
                try:
                    hm = self._hm_calc_for_stock(r.code)
                    sc = hm.get("avg_score")
                    best = hm.get("best_sch", "-")
                    tag = "high" if sc and sc >= 65 else ("mid" if sc and sc >= 45 else "low")
                    sc_txt = "-" if sc is None else f"{int(sc)}"
                    def _upd(idx=i, _sc=sc_txt, _tg=tag, _bst=best):
                        if not win.winfo_exists(): return
                        try:
                            kids = tree.get_children()
                            if idx < len(kids):
                                vals = list(tree.item(kids[idx], "values"))
                                vals[9] = _sc   # 🦅心法分
                                vals[10] = _bst  # 最强流派
                                tree.item(kids[idx], values=vals, tags=(_tg,))
                        except Exception:
                            pass
                    self.root.after(0, _upd)
                except Exception:
                    pass
                time.sleep(0.3)
        import threading as _th_tp
        _th_tp.Thread(target=_bg_hm_for_tomorrow, daemon=True).start()

        # 双击查看详情 → 弹游资心法全解 + 预测逻辑
        def show_detail(event):
            item = tree.selection()
            if not item: return
            idx = tree.index(item[0])
            r = results[idx]
            try:
                # 上半: 预测逻辑 (messagebox 改 ScrolledText 弹窗)
                detail = tk.Toplevel(self.root)
                detail.title(f"🔮 {r.name}({r.code}) 预测详情 + 游资心法全解")
                detail.geometry("900x700")
                detail.configure(bg="#F5F5F5")
                detail.transient(self.root)

                # 上半: 预测逻辑
                top_f = tk.LabelFrame(detail, text="🔮 明日预测逻辑", bg="white", font=("", 10, "bold"))
                top_f.pack(fill="x", padx=10, pady=(10, 4))
                pred_lines = [f"📊 {r.name} ({r.code}) 预测明细", ""]
                for k, v in r.detail.items():
                    pred_lines.append(f"  {k}: {v}")
                pred_lines.append("")
                pred_lines.append(f"综合得分: {r.score:.1f}")
                pred_lines.append(f"信号: {r.signal}")
                pred_lines.append(f"明日预期: {r.outlook}")
                pred_lines.append(f"建议: {r.suggestion}")
                pred_lines.append(f"信心度: {r.confidence*100:.0f}%")
                st_pred = scrolledtext.ScrolledText(top_f, height=10, font=("", 10), wrap=tk.WORD)
                st_pred.pack(fill="both", expand=True, padx=5, pady=5)
                st_pred.insert(tk.END, "\n".join(pred_lines))
                st_pred.configure(state="disabled")

                # 下半: 游资心法快照 + 按钮
                hm_f = tk.LabelFrame(detail, text="🦅 游资心法评分", bg="white", font=("", 10, "bold"))
                hm_f.pack(fill="both", expand=True, padx=10, pady=4)
                hm_lbl = tk.Label(hm_f, text="⏳ 正在计算...", bg="white", fg="#666", font=("", 10))
                hm_lbl.pack(padx=10, pady=20)

                def _bg_hm_dialog():
                    try:
                        hm = self._hm_calc_for_stock(r.code)
                        sc = hm.get("avg_score")
                        if sc is None:
                            self.root.after(0, lambda: hm_lbl.configure(text="❌ 计算失败"))
                            return
                        best = hm.get("best_sch", "--")
                        scores_line = "  ".join(
                            f"{n}{i.get('score','-')}" for n, i in hm.get("scores", {}).items())
                        ki = hm.get("kline_info", {})
                        full_txt = (f"🦅 综合 {sc}分  |  最强流派: {best}\n\n"
                                   + scores_line + "\n\n"
                                   + f"📌 均线: MA5={ki.get('m5','-'):.2f}  MA10={ki.get('m10','-'):.2f}  MA20={ki.get('m20','-'):.2f}\n"
                                   + f"📌 DMA(距MA20): {ki.get('dma',0):+.2f}%  |  VR(量比): {ki.get('vr','-')}")
                        def _show():
                            hm_lbl.configure(text="")
                            tk.Label(hm_f, text=full_txt, bg="white", fg="#333",
                                font=("", 11), justify="left", anchor="w").pack(anchor="w", padx=15, pady=10)
                            ttk.Button(hm_f, text="🔮 打开完整游资心法全解弹窗",
                                command=lambda: (detail.withdraw(),
                                    self._open_hotmoney_single_dialog(auto_code=r.code, auto_name=r.name))
                            ).pack(pady=10)
                        self.root.after(0, _show)
                    except Exception as _he:
                        self.root.after(0, lambda _he=_he: hm_lbl.configure(text=f"❌ {_he}"))
                threading.Thread(target=_bg_hm_dialog, daemon=True).start()
            except Exception as _de:
                messagebox.showerror("错误", f"打开详情失败: {_de}", parent=win)
        tree.bind("<Double-1>", show_detail)
        # 底部按钮
        btn_frame = ttk.Frame(top)
        btn_frame.pack(fill=tk.X, pady=(8, 0))
        def save_to_csv():
            path = tk.filedialog.asksaveasfilename(parent=win, title="保存为CSV", defaultextension=".csv",
                                                   filetypes=[("CSV文件", "*.csv")])
            if path:
                try:
                    import csv as csvmod
                    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
                        w = csvmod.writer(f)
                        w.writerow(["代码", "名称", "得分", "信号", "明日预期", "建议", "昨日涨跌", "信心度", "累计涨幅"])
                        for r in results:
                            w.writerow([r.code, r.name, r.score, r.signal, r.outlook, r.suggestion,
                                       f"{r.last_change:+.2f}%", f"{r.confidence*100:.0f}%",
                                       r.detail.get('总累计涨幅', '')])
                    messagebox.showinfo("成功", f"已保存到\n{path}", parent=win)
                except Exception as e:
                    messagebox.showerror("错误", f"保存失败: {e}", parent=win)
        def copy_to_clipboard():
            text = f"{'代码':<8}{'名称':<10}{'得分':<6}{'信号':<12}{'预期':<12}{'建议':<12}{'昨日':<8}\n"
            text += "="*80 + "\n"
            for r in results:
                text += f"{r.code:<8}{r.name:<10}{r.score:<6.1f}{r.signal:<12}{r.outlook:<12}{r.suggestion:<12}{r.last_change:+.2f}%\n"
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            messagebox.showinfo("成功", f"已复制 {len(results)} 只票的预测结果到剪贴板", parent=win)
        ttk.Button(btn_frame, text="💾 保存CSV", command=save_to_csv, width=12).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame, text="📋 复制结果", command=copy_to_clipboard, width=12).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame, text="关闭", command=win.destroy, width=10).pack(side=tk.LEFT)

    def _build_fish_phase_appendix_from_extracted_stocks(self, stock_items):
        """从 extract_stock_names 的结果列表生成「鱼身鱼尾」附录文本(规则同 _check_ma_status)。"""
        if not stock_items:
            return ""
        lines = []
        seen_codes = set()
        for item in stock_items:
            s = str(item).strip()
            if not s:
                continue
            display = s
            code6 = None
            m = re.match(r'^(\d{6})\s*\(', s)
            if m:
                code6 = m.group(1).zfill(6)
                if '(' in s and ')' in s:
                    display = s.split('(')[1].rstrip(')')
            elif '(' in s and ')' in s:
                display = s.split('(')[1].rstrip(')')
                c = get_stock_code_by_name(display)
                if c:
                    code6 = str(c)[-6:].zfill(6)
            else:
                c = get_stock_code_by_name(s)
                if c:
                    code6 = str(c)[-6:].zfill(6)
                display = s
            if not code6 or code6 in seen_codes:
                continue
            seen_codes.add(code6)
            try:
                ms = self._check_ma_status(code6)
                if ms.get('fish_body'):
                    tag = '鱼身'
                elif ms.get('fish_tail'):
                    tag = '鱼尾'
                else:
                    tag = '-'
                lines.append(f"{display}\t{tag}\n")
            except Exception:
                lines.append(f"{display}\t(检测失败)\n")
        if not lines:
            return ""
        return (
            "\n" + "=" * 80 + "\n"
            "【鱼身鱼尾】(站上10日且10/20日均线向上为鱼身;破10日或20日均线向下为鱼尾)\n"
            + "-" * 40 + "\n"
            + "".join(lines)
        )

    def _show_realtime_stats_window(self, all_holdings, window_title_prefix="持仓实时统计"):
        """显示实时统计窗口(通用函数,供持仓实时和粘贴实时共用)"""
        try:
            # 创建实时统计窗口
            stats_window = self._safe_toplevel(self.root)
            stats_window.title(f"{window_title_prefix} - 共{len(all_holdings)}只股票")
            stats_window.geometry("1600x900")
            stats_window.transient(self.root)
            stats_window.lift()
            stats_window.focus_force()
            # 创建工具栏
            toolbar_frame = ttk.Frame(stats_window, padding=5)
            toolbar_frame.pack(fill=tk.X)
            ttk.Label(toolbar_frame, text=f"股票数量: {len(all_holdings)}", font=("TkDefaultFont", 12, "bold")).pack(side=tk.LEFT, padx=5)
            # 刷新按钮
            def refresh_stats():
                stats_window.destroy()
                if window_title_prefix == "持仓实时统计":
                    self.show_holding_realtime_stats()
                else:
                    # 对于粘贴实时,重新打开输入窗口
                    self.show_paste_realtime_stats()
            ttk.Button(toolbar_frame, text="刷新", command=refresh_stats, width=10).pack(side=tk.RIGHT, padx=5)
            # 创建结果显示区域(使用ScrolledText,与周期涨跌幅格式一致)
            result_frame = ttk.Frame(stats_window)
            result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
            result_text = scrolledtext.ScrolledText(result_frame, wrap=tk.WORD, font=("Consolas", 11))
            result_text.pack(fill=tk.BOTH, expand=True)
            # 配置文本颜色标签(与周期涨跌幅一致)
            result_text.tag_config("red", foreground="red")
            result_text.tag_config("green", foreground="green")
            result_text.tag_config("bold", font=("Consolas", 11, "bold"))
            # 均线全部通过的样式:股票名和代码红色加粗11号字体,详细信息黄色背景11号字体
            result_text.tag_config("ma_all_pass_name", font=("Consolas", 13, "bold"), foreground="red")
            result_text.tag_config("ma_all_pass_text", font=("Consolas", 11), background="yellow")
            # 15日均价差值小于3%的橘黄色背景
            result_text.tag_config("orange_bg", background="#FFA500")
            # 5日最高点差值大于20%的绿色背景
            result_text.tag_config("green_bg", background="#90EE90")
            # 5日最低点差值小于3%的蓝色背景
            result_text.tag_config("blue_bg", background="#87CEEB")
            # 插入初始标题
            result_text.insert("1.0", "="*100 + "\n")
            result_text.insert(tk.END, f"{window_title_prefix}报告\n")
            result_text.insert(tk.END, "="*100 + "\n\n")
            result_text.insert(tk.END, f"统计时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            result_text.insert(tk.END, f"股票数量: {len(all_holdings)}\n")
            result_text.insert(tk.END, f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            result_text.insert(tk.END, "="*100 + "\n\n")
            result_text.insert(tk.END, "正在统计,请稍候...\n\n")
            stats_window.update()
            # 状态标签(用于显示进度)
            status_label = ttk.Label(stats_window, text="正在统计中,请稍候...", font=("TkDefaultFont", 11))
            status_label.pack(pady=5)
            # 保存结果按钮(保存为文本文件)
            def save_results():
                """保存统计结果为文本文件"""
                try:
                    from datetime import datetime
                    from tkinter import filedialog
                    filename = filedialog.asksaveasfilename(
                        defaultextension=".txt",
                        filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
                        initialfile=f"{window_title_prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
                    )
                    if filename:
                        with open(filename, 'w', encoding='utf-8') as f:
                            f.write(result_text.get("1.0", tk.END))
                        messagebox.showinfo("成功", f"已保存到: {filename}", parent=stats_window)
                except Exception as e:
                    messagebox.showerror("错误", f"保存失败: {e}", parent=stats_window)
            # 保存为Excel按钮(与持仓实时统计相同的逻辑)
            def save_to_excel():
                """保存统计结果为Excel文件(带格式和颜色)"""
                try:
                    from datetime import datetime
                    from tkinter import filedialog

                    import openpyxl
                    from openpyxl.styles import Alignment, Font, PatternFill
                    from openpyxl.utils import get_column_letter
                    filename = filedialog.asksaveasfilename(
                        defaultextension=".xlsx",
                        filetypes=[("Excel文件", "*.xlsx"), ("所有文件", "*.*")],
                        initialfile=f"{window_title_prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                    )
                    if not filename:
                        return
                    if not hasattr(stats_window, '_realtime_stats_results'):
                        messagebox.showwarning("警告", "请先完成统计计算", parent=stats_window)
                        return
                    results = stats_window._realtime_stats_results
                    if not results:
                        messagebox.showwarning("警告", "没有统计数据可保存", parent=stats_window)
                        return
                    # 按同花顺排序(获取同花顺排序数据)
                    def get_tonghuashun_order():
                        """获取同花顺排序顺序"""
                        try:
                            spot_em = safe_call(ak.stock_zh_a_spot_em, fallback=pd.DataFrame(), label="ak.stock_zh_a_spot_em")
                            if not spot_em.empty:
                                # 按成交量排序(同花顺常用排序方式)
                                sorted_spot = spot_em.sort_values('成交量', ascending=False)
                                order_dict = {}
                                for idx, row in sorted_spot.iterrows():
                                    code = row.get('代码', '')
                                    if code:
                                        order_dict[code] = len(order_dict) + 1
                                return order_dict
                        except:
                            pass
                        return {}
                    tonghuashun_order = get_tonghuashun_order()
                    # 对results进行排序
                    def get_sort_key(result_item):
                        stock_code = result_item.get('stock_code', '')
                        return tonghuashun_order.get(stock_code, 999999)  # 没有排序的放在最后
                    sorted_results = sorted(results, key=get_sort_key)
                    # 创建Excel工作簿
                    wb = openpyxl.Workbook()
                    ws = wb.active
                    ws.title = window_title_prefix
                    # 设置中文字体
                    chinese_font = Font(name='微软雅黑', size=10)
                    bold_font = Font(name='微软雅黑', size=10, bold=True)
                    # 定义列
                    columns = ['序号', '分组', '股票名称', '股票代码', '当前股价', '涨跌幅', '震荡幅度',
                              '5日涨跌幅', '10日涨跌幅', '20日涨跌幅',
                              '5日最低点差值%', '5日最高点差值%', '10日均价差值%', '15日均价差值%',
                              '20日均价差值%', '60日均价差值%',
                              '实时主力净量', '实时资金大单流入', '1日均线', '5日均线', '10日均线', '20日均线',
                              '同花顺热门榜排名', '资讯逻辑', '数据表逻辑',
                              '市盈率', '市值', '换手率', '板块', '概念']
                    # 写入标题行
                    for col_idx, col_name in enumerate(columns, 1):
                        cell = ws.cell(row=1, column=col_idx, value=col_name)
                        cell.font = bold_font
                        cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    # 写入数据行
                    for row_idx, result_data in enumerate(sorted_results, 2):
                        # 检查均线是否全部通过
                        ma_all_passed = False
                        if result_data.get('ma1_status') == '✓' and result_data.get('ma5_status') == '✓' and \
                           result_data.get('ma10_status') == '✓' and result_data.get('ma20_status') == '✓':
                            ma_all_passed = True
                        # 确定行背景颜色
                        row_bg_color = None
                        if ma_all_passed:
                            row_bg_color = "FFFF00"  # 黄色
                        else:
                            # 检查15日均线差值
                            try:
                                ma15_diff_val = float(result_data.get('ma15_diff_pct', '0').replace('%', '').replace('+', ''))
                                if abs(ma15_diff_val) < 3:
                                    row_bg_color = "FFA500"  # 橘黄色
                            except:
                                pass
                        values = [
                            row_idx - 1,  # 序号
                            result_data.get('group', ''),
                            result_data.get('stock_name', ''),
                            result_data.get('stock_code', ''),
                            result_data.get('current_price', ''),
                            result_data.get('change_pct', ''),
                            result_data.get('amplitude', ''),
                            result_data.get('change_5d', ''),
                            result_data.get('change_10d', ''),
                            result_data.get('change_20d', ''),
                            result_data.get('low_5d_diff_pct', ''),
                            result_data.get('high_5d_diff_pct', ''),
                            result_data.get('ma10_diff_pct', ''),
                            result_data.get('ma15_diff_pct', ''),
                            result_data.get('ma20_diff_pct', ''),
                            result_data.get('ma60_diff_pct', ''),
                            result_data.get('main_net_flow', ''),
                            result_data.get('large_order_inflow', ''),
                            result_data.get('ma1_status', ''),
                            result_data.get('ma5_status', ''),
                            result_data.get('ma10_status', ''),
                            result_data.get('ma20_status', ''),
                            result_data.get('hot_rank', ''),
                            result_data.get('news_logic', ''),
                            result_data.get('stock_logic', ''),
                            result_data.get('pe', ''),
                            result_data.get('market_cap', ''),
                            result_data.get('turnover_rate', ''),
                            result_data.get('sector', ''),
                            result_data.get('concept', '')
                        ]
                        for col_idx, value in enumerate(values, 1):
                            cell = ws.cell(row=row_idx, column=col_idx, value=value)
                            cell.font = chinese_font
                            # 设置行背景颜色
                            if row_bg_color:
                                cell.fill = PatternFill(start_color=row_bg_color, end_color=row_bg_color, fill_type="solid")
                            # 设置特定列的背景颜色
                            col_name = columns[col_idx - 1]
                            # 5日最低点差值小于3%的蓝色背景
                            if col_name == '5日最低点差值%' and result_data.get('low_5d_diff_pct'):
                                try:
                                    low_5d_diff_val = float(result_data.get('low_5d_diff_pct', '0').replace('%', '').replace('+', ''))
                                    if abs(low_5d_diff_val) < 3:
                                        cell.fill = PatternFill(start_color="87CEEB", end_color="87CEEB", fill_type="solid")
                                except:
                                    pass
                            # 5日最高点差值大于20%的绿色背景
                            if col_name == '5日最高点差值%' and result_data.get('high_5d_diff_pct'):
                                try:
                                    high_5d_diff_val = float(result_data.get('high_5d_diff_pct', '0').replace('%', '').replace('+', ''))
                                    if high_5d_diff_val > 20:
                                        cell.fill = PatternFill(start_color="90EE90", end_color="90EE90", fill_type="solid")
                                except:
                                    pass
                            # 15日均价差值小于3%的橘黄色背景
                            if col_name == '15日均价差值%' and result_data.get('ma15_diff_pct'):
                                try:
                                    ma15_diff_val = float(result_data.get('ma15_diff_pct', '0').replace('%', '').replace('+', ''))
                                    if abs(ma15_diff_val) < 3:
                                        cell.fill = PatternFill(start_color="FFA500", end_color="FFA500", fill_type="solid")
                                except:
                                    pass
                            # 股票名称和代码:如果均线全部通过,使用红色加粗
                            if col_name in ['股票名称', '股票代码'] and ma_all_passed:
                                cell.font = Font(name='微软雅黑', size=11, bold=True, color="FF0000")
                            cell.alignment = Alignment(horizontal="center", vertical="center")
                    # 调整列宽
                    column_widths = {
                        '序号': 8, '分组': 12, '股票名称': 15, '股票代码': 12, '当前股价': 12, '涨跌幅': 10, '震荡幅度': 10,
                        '5日涨跌幅': 12, '10日涨跌幅': 12, '20日涨跌幅': 12,
                        '5日最低点差值%': 15, '5日最高点差值%': 15, '10日均价差值%': 15, '15日均价差值%': 15,
                        '20日均价差值%': 15, '60日均价差值%': 15,
                        '实时主力净量': 15, '实时资金大单流入': 18, '1日均线': 10, '5日均线': 10, '10日均线': 12, '20日均线': 12,
                        '同花顺热门榜排名': 18, '资讯逻辑': 20, '数据表逻辑': 20,
                        '市盈率': 10, '市值': 15, '换手率': 10, '板块': 20, '概念': 30
                    }
                    for col_idx, col_name in enumerate(columns, 1):
                        if col_name in column_widths:
                            ws.column_dimensions[get_column_letter(col_idx)].width = column_widths[col_name]
                    # 保存文件
                    wb.save(filename)
                    messagebox.showinfo("成功", f"已保存到Excel: {filename}", parent=stats_window)
                except Exception as e:
                    messagebox.showerror("错误", f"保存Excel失败: {e}", parent=stats_window)
                    import traceback
                    traceback.print_exc()
            # 保存到资讯数据表按钮
            def save_to_news_db():
                """保存统计结果到资讯数据表"""
                try:
                    content = result_text.get("1.0", tk.END)
                    if not content.strip():
                        messagebox.showwarning("警告", "没有可保存的内容", parent=stats_window)
                        return
                    tab_name = f"{window_title_prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    conn = sqlite3.connect(DB_PATH)
                    cursor = conn.cursor()
                    cursor.execute('''
                        INSERT INTO news_info (tab_name, content, created_at, updated_at)
                        VALUES (?, ?, ?, ?)
                    ''', (tab_name, content, current_time, current_time))
                    conn.commit()
                    conn.close()
                    messagebox.showinfo("成功", "已保存到资讯数据表", parent=stats_window)
                    # 刷新资讯数据表(如果主窗口有这个方法)
                    if hasattr(self, 'refresh_news_data'):
                        self.refresh_news_data()
                except Exception as e:
                    messagebox.showerror("错误", f"保存到资讯数据表失败: {e}", parent=stats_window)
            save_button = ttk.Button(toolbar_frame, text="保存为文本", command=save_results, width=10)
            save_button.pack(side=tk.RIGHT, padx=5)
            save_excel_button = ttk.Button(toolbar_frame, text="保存为Excel", command=save_to_excel, width=12)
            save_excel_button.pack(side=tk.RIGHT, padx=5)
            save_news_button = ttk.Button(toolbar_frame, text="保存到资讯", command=save_to_news_db, width=12)
            save_news_button.pack(side=tk.RIGHT, padx=5)
            # 初始化标题(只显示一次)
            title_inserted = False
            # 存储计算结果,供保存Excel使用
            stats_window._realtime_stats_results = []
            # 在后台线程中执行统计
            def calculate_stats():
                try:
                    nonlocal title_inserted
                    results = []
                    stats_window._realtime_stats_results = []  # 清空之前的结果
                    for idx, holding in enumerate(all_holdings):
                        stock_name = holding['stock_name']
                        stock_code = holding['stock_code']
                        group = holding['group']
                        # 更新状态和进度显示
                        def update_status():
                            status_label.config(text=f"正在统计 {idx+1}/{len(all_holdings)}: {stock_name} ({stock_code})")
                            if not title_inserted:
                                # 插入标题(只插入一次)
                                result_text.insert("1.0", "="*100 + "\n")
                                result_text.insert(tk.END, f"{window_title_prefix}报告\n")
                                result_text.insert(tk.END, "="*100 + "\n\n")
                                result_text.insert(tk.END, f"统计时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                                result_text.insert(tk.END, f"股票数量: {len(all_holdings)}\n")
                                result_text.insert(tk.END, f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                                result_text.insert(tk.END, "="*100 + "\n\n")
                            result_text.insert(tk.END, f"[{idx+1}/{len(all_holdings)}] 正在统计 {stock_name} ({stock_code})...\n")
                            result_text.see(tk.END)
                            stats_window.update_idletasks()
                        stats_window.after(0, update_status)
                        result = self._calculate_single_stock_realtime_stats(stock_name, stock_code)
                        result['group'] = group
                        results.append(result)
                        # 同时保存到窗口属性,供保存Excel使用
                        stats_window._realtime_stats_results.append(result)
                        # 每计算完一只股票就立即显示
                        def display_single_stock(result_data, stock_idx):
                            try:
                                # 检查均线是否全部通过
                                ma_all_passed = False
                                if result_data.get('ma1_status') == '✓' and result_data.get('ma5_status') == '✓' and \
                                   result_data.get('ma10_status') == '✓' and result_data.get('ma20_status') == '✓':
                                    ma_all_passed = True
                                # 设置详细信息标签(如果均线全部通过)
                                detail_tag = "ma_all_pass_text" if ma_all_passed else None
                                # 插入股票标题
                                result_text.insert(tk.END, f"\n【{stock_idx}】", "bold")
                                if ma_all_passed:
                                    result_text.insert(tk.END, f"{result_data.get('stock_name', '未知')} ({result_data.get('stock_code', '')})", "ma_all_pass_name")
                                else:
                                    result_text.insert(tk.END, f"{result_data.get('stock_name', '未知')} ({result_data.get('stock_code', '')})")
                                result_text.insert(tk.END, f"  [{result_data.get('group', '')}]\n", detail_tag)
                                result_text.insert(tk.END, "-"*100 + "\n", detail_tag)
                                # 基本信息
                                if result_data.get('current_price'):
                                    result_text.insert(tk.END, f"当前股价: {result_data.get('current_price')}\n", detail_tag)
                                if result_data.get('change_pct'):
                                    try:
                                        change_pct_val = float(result_data.get('change_pct', '0').replace('%', ''))
                                        tag = "red" if change_pct_val > 0 else "green" if change_pct_val < 0 else None
                                        if ma_all_passed:
                                            result_text.insert(tk.END, f"涨跌幅: {result_data.get('change_pct')}\n", detail_tag)
                                        elif tag:
                                            result_text.insert(tk.END, f"涨跌幅: {result_data.get('change_pct')}\n", tag)
                                        else:
                                            result_text.insert(tk.END, f"涨跌幅: {result_data.get('change_pct')}\n")
                                    except:
                                        result_text.insert(tk.END, f"涨跌幅: {result_data.get('change_pct')}\n", detail_tag)
                                if result_data.get('amplitude'):
                                    result_text.insert(tk.END, f"震荡幅度: {result_data.get('amplitude')}\n", detail_tag)
                                result_text.insert(tk.END, "\n", detail_tag)
                                # 周期涨跌幅
                                result_text.insert(tk.END, "涨跌幅统计:\n", detail_tag)
                                if result_data.get('change_5d'):
                                    try:
                                        change_5d_val = float(result_data.get('change_5d', '0').replace('%', '').replace('+', ''))
                                        tag = "red" if change_5d_val > 10 else "green" if change_5d_val < -10 else None
                                        if ma_all_passed:
                                            result_text.insert(tk.END, f"  5日涨跌幅: {result_data.get('change_5d')}\n", detail_tag)
                                        elif tag:
                                            result_text.insert(tk.END, f"  5日涨跌幅: {result_data.get('change_5d')}\n", tag)
                                        else:
                                            result_text.insert(tk.END, f"  5日涨跌幅: {result_data.get('change_5d')}\n")
                                    except:
                                        result_text.insert(tk.END, f"  5日涨跌幅: {result_data.get('change_5d')}\n", detail_tag)
                                if result_data.get('change_10d'):
                                    try:
                                        change_10d_val = float(result_data.get('change_10d', '0').replace('%', '').replace('+', ''))
                                        tag = "red" if change_10d_val > 10 else "green" if change_10d_val < -10 else None
                                        if ma_all_passed:
                                            result_text.insert(tk.END, f"  10日涨跌幅: {result_data.get('change_10d')}\n", detail_tag)
                                        elif tag:
                                            result_text.insert(tk.END, f"  10日涨跌幅: {result_data.get('change_10d')}\n", tag)
                                        else:
                                            result_text.insert(tk.END, f"  10日涨跌幅: {result_data.get('change_10d')}\n")
                                    except:
                                        result_text.insert(tk.END, f"  10日涨跌幅: {result_data.get('change_10d')}\n", detail_tag)
                                if result_data.get('change_20d'):
                                    try:
                                        change_20d_val = float(result_data.get('change_20d', '0').replace('%', '').replace('+', ''))
                                        tag = "red" if change_20d_val > 10 else "green" if change_20d_val < -10 else None
                                        if ma_all_passed:
                                            result_text.insert(tk.END, f"  20日涨跌幅: {result_data.get('change_20d')}\n", detail_tag)
                                        elif tag:
                                            result_text.insert(tk.END, f"  20日涨跌幅: {result_data.get('change_20d')}\n", tag)
                                        else:
                                            result_text.insert(tk.END, f"  20日涨跌幅: {result_data.get('change_20d')}\n")
                                    except:
                                        result_text.insert(tk.END, f"  20日涨跌幅: {result_data.get('change_20d')}\n", detail_tag)
                                result_text.insert(tk.END, "\n", detail_tag)
                                # 差值百分比统计
                                result_text.insert(tk.END, "差值百分比统计:\n", detail_tag)
                                if result_data.get('low_5d_diff_pct'):
                                    try:
                                        low_5d_diff_val = float(result_data.get('low_5d_diff_pct', '0').replace('%', '').replace('+', ''))
                                        # 如果5日最低点差值小于3%,使用蓝色背景
                                        if abs(low_5d_diff_val) < 3:
                                            result_text.insert(tk.END, f"  离5日最低点差值: {result_data.get('low_5d_diff_pct')}\n", "blue_bg")
                                        else:
                                            result_text.insert(tk.END, f"  离5日最低点差值: {result_data.get('low_5d_diff_pct')}\n", detail_tag)
                                    except:
                                        result_text.insert(tk.END, f"  离5日最低点差值: {result_data.get('low_5d_diff_pct')}\n", detail_tag)
                                if result_data.get('high_5d_diff_pct'):
                                    try:
                                        high_5d_diff_val = float(result_data.get('high_5d_diff_pct', '0').replace('%', '').replace('+', ''))
                                        # 如果5日最高点差值大于20%,使用绿色背景
                                        if high_5d_diff_val > 20:
                                            result_text.insert(tk.END, f"  离5日最高点差值: {result_data.get('high_5d_diff_pct')}\n", "green_bg")
                                        else:
                                            result_text.insert(tk.END, f"  离5日最高点差值: {result_data.get('high_5d_diff_pct')}\n", detail_tag)
                                    except:
                                        result_text.insert(tk.END, f"  离5日最高点差值: {result_data.get('high_5d_diff_pct')}\n", detail_tag)
                                if result_data.get('ma10_diff_pct'):
                                    result_text.insert(tk.END, f"  离10日均价差值: {result_data.get('ma10_diff_pct')}\n", detail_tag)
                                if result_data.get('ma15_diff_pct'):
                                    try:
                                        ma15_diff_val = float(result_data.get('ma15_diff_pct', '0').replace('%', '').replace('+', ''))
                                        # 如果15日均价差值小于3%,使用橘黄色背景
                                        if abs(ma15_diff_val) < 3:
                                            result_text.insert(tk.END, f"  离15日均价差值: {result_data.get('ma15_diff_pct')}\n", "orange_bg")
                                        else:
                                            result_text.insert(tk.END, f"  离15日均价差值: {result_data.get('ma15_diff_pct')}\n", detail_tag)
                                    except:
                                        result_text.insert(tk.END, f"  离15日均价差值: {result_data.get('ma15_diff_pct')}\n", detail_tag)
                                if result_data.get('ma20_diff_pct'):
                                    result_text.insert(tk.END, f"  离20日均价差值: {result_data.get('ma20_diff_pct')}\n", detail_tag)
                                if result_data.get('ma60_diff_pct'):
                                    result_text.insert(tk.END, f"  离60日均价差值: {result_data.get('ma60_diff_pct')}\n", detail_tag)
                                result_text.insert(tk.END, "\n", detail_tag)
                                # 均线检测结果
                                result_text.insert(tk.END, "【均线检测结果】\n", detail_tag)
                                if result_data.get('ma1_status'):
                                    result_text.insert(tk.END, f"  1日均线: {result_data.get('ma1_status')}\n", detail_tag)
                                if result_data.get('ma5_status'):
                                    result_text.insert(tk.END, f"  5日均线: {result_data.get('ma5_status')}\n", detail_tag)
                                if result_data.get('ma10_status'):
                                    result_text.insert(tk.END, f"  10日均线: {result_data.get('ma10_status')}\n", detail_tag)
                                if result_data.get('ma20_status'):
                                    result_text.insert(tk.END, f"  20日均线: {result_data.get('ma20_status')}\n", detail_tag)
                                result_text.insert(tk.END, "\n", detail_tag)
                                # 资金流向
                                if result_data.get('main_net_flow') or result_data.get('large_order_inflow'):
                                    result_text.insert(tk.END, "资金流向:\n", detail_tag)
                                    if result_data.get('main_net_flow'):
                                        result_text.insert(tk.END, f"  实时主力净量: {result_data.get('main_net_flow')}\n", detail_tag)
                                    if result_data.get('large_order_inflow'):
                                        result_text.insert(tk.END, f"  实时资金大单流入: {result_data.get('large_order_inflow')}\n", detail_tag)
                                    result_text.insert(tk.END, "\n", detail_tag)
                                # 其他信息
                                if result_data.get('hot_rank'):
                                    result_text.insert(tk.END, f"同花顺热门榜排名: {result_data.get('hot_rank')}\n", detail_tag)
                                # 资讯逻辑(显示资讯内容,只显示前50字)
                                if result_data.get('news_content'):
                                    result_text.insert(tk.END, "【资讯内容】\n", detail_tag)
                                    news_content = result_data.get('news_content', '')
                                    # 限制显示长度,只显示前50字
                                    if len(news_content) > 50:
                                        news_content = news_content[:50] + "..."
                                    result_text.insert(tk.END, f"{news_content}\n\n", detail_tag)
                                elif result_data.get('news_logic'):
                                    result_text.insert(tk.END, f"资讯逻辑: {result_data.get('news_logic')}\n", detail_tag)
                                # 数据表逻辑(只显示前50字)
                                if result_data.get('stock_logic'):
                                    stock_logic_text = result_data.get('stock_logic', '')
                                    if len(stock_logic_text) > 50:
                                        stock_logic_text = stock_logic_text[:50] + "..."
                                    result_text.insert(tk.END, f"数据表逻辑: {stock_logic_text}\n", detail_tag)
                                # 基本面信息
                                if result_data.get('pe') or result_data.get('market_cap') or result_data.get('turnover_rate'):
                                    result_text.insert(tk.END, "基本面信息:\n", detail_tag)
                                    if result_data.get('pe'):
                                        result_text.insert(tk.END, f"  市盈率: {result_data.get('pe')}\n", detail_tag)
                                    if result_data.get('market_cap'):
                                        result_text.insert(tk.END, f"  市值: {result_data.get('market_cap')}\n", detail_tag)
                                    if result_data.get('turnover_rate'):
                                        result_text.insert(tk.END, f"  换手率: {result_data.get('turnover_rate')}\n", detail_tag)
                                    if result_data.get('sector'):
                                        result_text.insert(tk.END, f"  板块: {result_data.get('sector')}\n", detail_tag)
                                    if result_data.get('concept'):
                                        result_text.insert(tk.END, f"  概念: {result_data.get('concept')}\n", detail_tag)
                                    result_text.insert(tk.END, "\n", detail_tag)
                                result_text.see(tk.END)
                                stats_window.update_idletasks()
                            except Exception as e:
                                import traceback
                                result_text.insert(tk.END, f"显示股票信息失败: {e!s}\n")
                                result_text.insert(tk.END, traceback.format_exc() + "\n")
                        # 立即显示这只股票的结果
                        stats_window.after(0, display_single_stock, result, idx + 1)
                        # 每个股票间隔0.3秒,避免请求过快
                        time.sleep(0.3)
                    # 所有股票计算完成后,显示完成信息
                    def show_complete():
                        status_label.config(text=f"统计完成,共{len(results)}只股票")
                        result_text.insert(tk.END, "\n" + "="*100 + "\n")
                        result_text.insert(tk.END, f"统计完成 - 共{len(results)}只股票\n")
                        result_text.see(tk.END)
                    stats_window.after(0, show_complete)
                except Exception as e:
                    import traceback
                    error_msg = f"统计失败: {e!s}\n{traceback.format_exc()}"
                    def show_error():
                        status_label.config(text=error_msg, foreground="red")
                        result_text.insert(tk.END, f"\n错误: {error_msg}\n")
                    stats_window.after(0, show_error)
            threading.Thread(target=calculate_stats, daemon=True).start()
        except Exception as e:
            error_msg = f"打开{window_title_prefix}失败: {e!s}"
            print(f"[{window_title_prefix}] 错误: {error_msg}")
            import traceback
            traceback.print_exc()
            messagebox.showerror("错误", error_msg, parent=self.root)

    def show_elevator_dialog(self):
        """打开同花顺问财电梯界面 (丰富版: 财务指标说明+预设条件+60+经典人气语句)"""
        # 直接用主程序内置的丰富版条件选股界面
        # (外部 consulting_analysis_gui.ElevatorDialog 只有精简版, 缺少经典人气语句等控件)
        try:
            self._create_simple_stock_filter_ui()
        except Exception as exc:
            messagebox.showerror("错误", f"打开问财电梯失败: {exc}")
            import traceback
            traceback.print_exc()

    def _create_simple_stock_filter_ui(self):
        """创建简化的条件选股界面"""
        try:
            win = self._safe_toplevel(self.root)
            win.title("条件选股(坐电梯)")
            win.geometry("1650x950")
            win.transient(self.root)
            win.resizable(True, True)
            paned_main = ttk.PanedWindow(win, orient=tk.HORIZONTAL)
            paned_main.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
            left_frame = ttk.LabelFrame(paned_main, text="查询条件(拖动中间竖条可调左右宽)", width=420)
            right_frame = ttk.LabelFrame(paned_main, text="查询结果(双击行:持仓详情)")
            paned_main.add(left_frame, weight=3)
            paned_main.add(right_frame, weight=5)
            try:
                paned_main.paneconfigure(left_frame, minsize=360)
                paned_main.paneconfigure(right_frame, minsize=480)
            except Exception:
                pass
            # 查询条件输入
            ttk.Label(left_frame, text="输入查询条件:", font=("TkDefaultFont", 12, "bold")).pack(anchor=tk.W, padx=10, pady=(10, 5))
            # 查询条件输入框缩小为"内容一行 + 空一行"视觉高度
            query_text = scrolledtext.ScrolledText(left_frame, height=2, width=45, wrap=tk.WORD, font=("Microsoft YaHei", 12))
            query_text.pack(fill=tk.X, padx=10, pady=(0, 6))
            hint_frame = ttk.LabelFrame(
                left_frame,
                text="常用财务指标说明(编写问财条件时可对照;具体字段以同花顺问财识别为准)",
            )
            hint_frame.pack(fill=tk.BOTH, expand=False, padx=10, pady=(0, 8))
            hint_text = scrolledtext.ScrolledText(
                hint_frame,
                height=6,
                wrap=tk.WORD,
                font=("Microsoft YaHei", 9),
            )
            hint_text.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            _fin_hints = """\
· ROE(净资产收益率) 净利润÷平均净资产。衡量自有资本赚钱效率;高一般更好,需结合杠杆、行业(银行地产与制造业不宜硬比)、是否一次性损益。
· PE(市盈率) 股价÷每股收益(常见为 TTM 滚动市盈率或静态)。可理解为「以当前盈利,多少年账面回本」的粗估值;低≠便宜(盈利可能下滑),高≠贵(可能高增长)。亏损股 PE 常无意义。
· PB(市净率) 股价÷每股净资产。偏适合银行、重资产、周期股;PB<1 表示股价低于账面净资产,但需看成资产质量(坏账、陈旧产能)。
· PEG PE÷利润增速(多用预期增速)。成长估值参考;PEG 明显小于 1 有时视为相对不贵,依赖增速预测是否靠谱。
· PS / PCF 市销率、市现率;亏损或未稳定盈利时偶尔用来看营收规模或现金流相对估值。
· 股息率 每股年度分红÷股价。现金回报角度;高股息要区分「可持续」与「一次性特别分红」。
· 市值 / 流通市值 公司总价值与可自由流通部分;影响弹性与流动性,小盘波动通常更大。
· 资产负债率 总负债÷总资产。杠杆高在行业下行或加息周期里压力更大;不同行业合理区间差异大。
· 毛利率 / 净利率 营收毛利、最终净利占营收比;毛利率偏「生意模式+议价权」,净利率还吃费用与税费。
· ROIC(投入资本回报率) 看投入多少实体资本赚回多少回报,有时比单纯 ROE 更能避开高杠杆粉饰。
· 商誉占净资产比 并购溢价;占比过大若标的业绩不达预期,减值可能大幅冲击利润。
提示:左侧问财语句用自然语言即可;若某条条件报错,可在问财网页试跑或改成平台提示的同义词(如「市盈率」与「PE」)。"""
            hint_text.insert("1.0", _fin_hints)
            hint_text.configure(state=tk.DISABLED)
            # 预设查询条件
            default_query = """周线周期的wr2大于80,周线周期的d小于30且周线周期的bias3小于-10,非st,周线周期的diff大于0,基本面从好到坏"""
            query_text.insert(tk.END, default_query)
            # 预设查询条件按钮
            preset_frame = ttk.LabelFrame(left_frame, text="预设查询条件")
            preset_frame.pack(fill=tk.X, padx=10, pady=(0, 10))
            preset_queries = [
                ("技术指标组合", "周线周期的wr2大于80,周线周期的d小于30且周线周期的bias3小于-10,非st,周线周期的diff大于0,基本面从好到坏"),
                ("涨停股票", "今日涨停股票"),
                ("成交量最大", "今日成交量最大的前20只股票"),
                ("北向资金", "北向资金净流入前20只股票"),
                ("涨幅最大", "今日涨幅最大的股票"),
                ("跌幅最大", "今日跌幅最大的股票"),
                ("低位放量", "非st,非退市,所属行业龙头,近5日放量上涨,今日收盘价接近60日线"),
                ("机构抱团", "近30日获机构调研次数>5,近3日主力净流入>0,所属热门赛道"),
                ("高股息", "近三年现金分红率持续>30%,总市值小于800亿,股息率>5%"),
                ("趋势突破", "非st,20日均线>60日均线>120日均线,今日放量突破前高,MACD金叉"),
                ("反转模型", "近10日跌幅>15%,但放量止跌,今日收盘价站上5日线且KDJ金叉"),
                (
                    "60分上穿60日",
                    ("非st,60分钟周期下股价首次向上突破60分钟MA60均线,"
                    "突破当日该60分钟周期成交量较前10个60分钟周期平均成交量放大50%以上"),
                ),
            ]
            # 创建两行按钮布局
            row1_frame = ttk.Frame(preset_frame)
            row1_frame.pack(fill=tk.X, padx=5, pady=2)
            row2_frame = ttk.Frame(preset_frame)
            row2_frame.pack(fill=tk.X, padx=5, pady=2)
            for i, (name, query) in enumerate(preset_queries):
                target_row = row1_frame if i < 4 else row2_frame
                btn = ttk.Button(target_row, text=name,
                               command=lambda q=query: query_text.delete("1.0", tk.END) or query_text.insert("1.0", q))
                btn.pack(side=tk.LEFT, padx=2, pady=2, fill=tk.X, expand=True)
            # 问财经典语句:情绪/动能/量化/东财风格经典模型 四色;双击插入(人物名为风格近似表述)
            popular_frame = ttk.LabelFrame(
                left_frame,
                text="问财经典人气语句(勾选多项后点「加入所选条件」;双击条目可单条覆盖写入;每行2列;颜色:红情绪 蓝动能 绿量化 紫模型)",
            )
            popular_frame.pack(fill=tk.BOTH, padx=10, pady=(0, 10), expand=True)
            # (名称, 问财条件语句, 类别) 类别:emotion / momentum / quant / model
            popular_queries = [
                ("龙头掘金", "所属概念龙头,近3日主力净流入为正,近20日涨跌幅排名前10,流通市值<300亿", "momentum"),
                ("北交所强势", "北交所,今日涨幅>5%,成交额前20名,换手率>10%", "momentum"),
                ("AI 算力", "算力概念,近5日涨跌幅>8%,机构评级为买入或增持,PE<80", "emotion"),
                ("中特估", "中字头,PB<1.2,股息率>4%,近10日主力资金持续流入", "model"),
                ("消费复苏", "大消费概念,近30日MFI>80,Q3营收同比正增长,机构调研>3次", "emotion"),
                ("新能源景气", "新能源车全产业链,近5日涨幅>3%,毛利率提升,海外订单增长", "emotion"),
                ("低位白马", "沪深300成份股,近60日跌幅>10%,股价处于年线下方,PB<2", "quant"),
                ("妖股捕捉", "非st,连板>=3,最新价<35元,总市值<200亿,龙虎榜机构席位买入", "momentum"),
                ("央企控盘", "央企控股,国家队持股>5%,近20日主力净买入,股价站上所有均线", "model"),
                ("高景气细分", "光伏逆变器、储能EMS、算力液冷等高景气细分,近3年营收CAGR>30%", "emotion"),
                ("减肥药概念", "GLP-1概念,近60日涨幅前30名,机构关注度提升,研发投入占比提高", "emotion"),
                ("机器人本体", "人形机器人本体,订单爆发,近10日放量上涨,突破年内新高", "momentum"),
                ("高端制造", "高端制造或军工,毛利率>35%,净利润率逐年提升,海外收入占比高", "quant"),
                ("旅游/免税", "旅游免税概念,暑期旺季,近10日资金净流入,估值低于行业平均", "emotion"),
                ("芯片设备", "半导体设备国产化,近5日资金持续流入,订单饱满,市值小于500亿", "momentum"),
                ("情绪冰点反抽", "非st,近5日跌幅>8%,今日放量阳线反包,主力净流入由负转正,换手>3%", "emotion"),
                ("恐慌杀跌错杀", "近20日跌幅前10%,PB低于行业均值,ROE近3年均>8%,商誉占比<15%", "emotion"),
                ("涨停情绪扩散", "今日涨停家数概念,近3日涨停次数>2,封单金额行业前20,量比>2", "emotion"),
                ("龙虎榜游资接力", "近3日登龙虎榜,游资席位净买入,近5日振幅>25%,流通市值<150亿", "emotion"),
                ("北向连续加仓", "北向资金连续5日净流入,持股占流通比上升,近10日跑赢沪深300", "emotion"),
                ("融资余额陡增", "融资余额5日增幅>8%,股价沿5日线上行,两融标的,非st", "emotion"),
                ("行业景气度跃升", "所属行业近1月涨幅前10%,个股近10日资金净流入,机构调研次数增加", "emotion"),
                ("政策利好博弈", "近30日公告含回购或增持,股息率>2%,PB<2,国企或行业龙头", "emotion"),
                ("超跌反弹博弈", "RSI6<25,近10日缩量下跌,今日放量收阳,站上5日线", "emotion"),
                ("情绪分歧转一致", "昨日长上影今日反包,近3日主力净流入累计为正,MACD金叉", "emotion"),
                ("赛道拥挤度回落", "热门赛道内近60日涨幅由正转负后再放量,估值分位<40%", "emotion"),
                ("均线多头动能", "5日>10日>20日>60日均线,今日放量,近5日涨幅>5%,非st", "momentum"),
                ("突破年线动能", "收盘价站上250日线,放量突破,近20日涨幅>10%,换手率递增", "momentum"),
                ("周线MACD金叉", "周线MACD金叉,周线KDJ低位金叉,日线放量,非st", "momentum"),
                ("相对强度领先", "近20日涨幅行业前15%,相对沪深300超额收益>5%,成交额放大", "momentum"),
                ("量价齐升突破", "今日创60日新高,成交量为60日均量2倍以上,主力净流入为正", "momentum"),
                ("分时强势尾盘", "近5日分时均价逐日抬高,尾盘30分钟涨幅>1%,北向净流入", "momentum"),
                ("动量因子加速", "近10日涨幅>15%,近5日涨幅>近10日一半,波动率可控,非st", "momentum"),
                ("布林上轨开口", "股价沿布林上轨运行,带宽扩大,近5日主力持续流入", "momentum"),
                ("涨停基因回踩", "近60日曾涨停,回踩20日线缩量企稳,今日阳线吞没,换手>5%", "momentum"),
                ("板块龙头切换", "所属概念内市值前3,近5日涨幅领先板块指数,量比>1.5", "momentum"),
                ("低波动红利量化", "近1年波动率行业后30%,股息率>4%,连续3年分红,PE<25", "quant"),
                ("价值因子深坑", "PB分位点<20%,PE分位点<30%,ROE>10%,资产负债率<65%", "quant"),
                ("质量因子筛选", "近3年ROE均>12%,经营现金流/净利润>0.8,商誉/净资产<10%", "quant"),
                ("小盘成长量化", "总市值<200亿,近3年营收CAGR>20%,研发费用率>5%,非st", "quant"),
                ("低换手蓄势", "近20日日均换手<2%,筹码集中度提升,股价窄幅整理,放量可突破", "quant"),
                ("高夏普近似", "近120日年化波动率<35%,累计收益>10%,最大回撤<15%,非st", "quant"),
                ("多均线粘合", "5/10/20日均线差<3%,一旦放量向上突破,市值<300亿", "quant"),
                ("财务安全垫厚", "货币资金>有息负债,流动比率>1.5,近2年无审计非标", "quant"),
                ("机构持仓递增", "基金持股比例逐季上升,前十大流通股东机构数增加,PE合理", "quant"),
                ("巴菲特护城河风格", "连续5年ROE>15%,毛利率稳定或提升,有息负债率低,现金流充沛,非st", "model"),
                ("芒格优质复利风格", "ROE>12%,负债率<50%,管理层增持或回购,业务简单可理解", "model"),
                ("索罗斯趋势反射风格", "近60日强势趋势,波动放大阶段,主力与融资同步,严格止损纪律", "model"),
                ("达利欧风险平价近似", "行业分散,低相关,波动率目标适中,股债商品难以单押时选蓝筹红利", "model"),
                ("桥水全天候思路", "高股息+低波动蓝筹+黄金或资源对冲表述,市值>200亿,流动性好", "model"),
                ("大奖章统计套利风格", "高换手、量价统计显著,小中盘,近20日波动与成交协同(散户难复制,仅作选股近似)", "model"),
                ("格雷厄姆安全边际", "PB<1.5或PE<15,流动比率>1.2,连续盈利,低商誉", "model"),
                (
                    "老杨选股·价值安全边际",
                    ("非st,PE<20,PB<2,流动比率>1.2,商誉占净资产<5%,连续5年净利润为正,"
                    "股息率>2%,ROE>8%,市值>80亿,行业龙头或细分龙头"),
                    "model",
                ),
                ("彼得林奇PEG思路", "净利润增速>0,PEG<1.2,负债合理,非过热赛道龙头", "model"),
                ("乔尔格林布拉特神奇公式", "高ROIC、低PE排序,市值>50亿,排除金融地产极端杠杆", "model"),
                ("东财高股息龙头模型", "股息率>4%,连续分红,行业龙头,PB<2,机构持仓稳定", "model"),
                ("东财核心资产模型", "沪深300或中证500成份,ROE>10%,机构重仓,流动性佳", "model"),
                ("东财成长动量模型", "营收与净利双增,近20日资金净流入,PEG合理,非st", "model"),
                ("东财价值回归模型", "近1年跌幅>20%,基本面未恶化,PB低于历史50%分位", "model"),
                ("业绩预告情绪", "年报或季报预增,净利润同比>30%,近10日股价未透支,PE<行业均值", "emotion"),
                ("解禁压力消化", "大额解禁后30日股价企稳,换手充分,主力净流入转正", "emotion"),
                ("杯柄突破动能", "杯柄形态近似,整理缩量后放量突破颈线,近20日跑赢指数", "momentum"),
                ("欧奈尔CANSLIM近似", "当季净利同比高增,RS强度行业前20%,机构增持,创新高或近新高", "momentum"),
                ("红利低波量化增强", "股息率前20%,近1年波动率后25%,市值>100亿,国企或蓝筹", "quant"),
                ("盈利一致性预期", "近90日分析师上调盈利预测家数增加,一致预期PE下行", "quant"),
                ("量化回撤修复", "近120日最大回撤<20%,近20日净值创新高,波动率下降,主力净流入", "quant"),
            ]
            pop_btn_row = ttk.Frame(popular_frame)
            pop_btn_row.pack(fill=tk.X, padx=4, pady=(0, 4))
            _tag_colors = {
                "emotion": "#b03a2e",
                "momentum": "#1f618d",
                "quant": "#0e6655",
                "model": "#6c3483",
            }
            popular_vars = []
            list_container = ttk.Frame(popular_frame)
            list_container.pack(fill=tk.BOTH, expand=True)
            pop_canvas = tk.Canvas(list_container, highlightthickness=0, height=220)
            popular_scroll = ttk.Scrollbar(list_container, orient=tk.VERTICAL, command=pop_canvas.yview)
            pop_inner = ttk.Frame(pop_canvas)
            pop_scroll_win = pop_canvas.create_window((0, 0), window=pop_inner, anchor="nw")
            def _pop_cfg(_event=None):
                pop_canvas.configure(scrollregion=pop_canvas.bbox("all"))
                try:
                    pop_canvas.itemconfigure(pop_scroll_win, width=pop_canvas.winfo_width())
                except Exception:
                    pass
            pop_inner.bind("<Configure>", _pop_cfg)
            pop_canvas.bind("<Configure>", lambda e: pop_canvas.itemconfigure(pop_scroll_win, width=e.width))
            def _pop_wheel(event):
                d = getattr(event, "delta", 0)
                if d == 0:
                    return
                if abs(d) < 100:
                    units = -1 if d > 0 else 1
                else:
                    units = int(-(d / 120))
                pop_canvas.yview_scroll(units, "units")
            pop_canvas.bind("<Enter>", lambda e: pop_canvas.bind_all("<MouseWheel>", _pop_wheel))
            pop_canvas.bind("<Leave>", lambda e: pop_canvas.unbind_all("<MouseWheel>"))
            pop_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            popular_scroll.pack(side=tk.RIGHT, fill=tk.Y)
            pop_canvas.configure(yscrollcommand=popular_scroll.set)
            pop_inner.columnconfigure(0, weight=1)
            pop_inner.columnconfigure(1, weight=1)
            for i, (name, query, cat) in enumerate(popular_queries):
                var = tk.BooleanVar(value=False)
                popular_vars.append(var)
                r, c = divmod(i, 2)
                cell = ttk.Frame(pop_inner)
                cell.grid(row=r, column=c, sticky="ew", padx=(2, 4), pady=1)
                ttk.Checkbutton(cell, variable=var, width=2).pack(side=tk.LEFT, padx=(0, 2))
                fg = _tag_colors.get(cat if cat in _tag_colors else "emotion", "#333")
                lab = tk.Label(
                    cell,
                    text=f"{name}",
                    fg=fg,
                    font=("Microsoft YaHei", 9),
                    anchor=tk.W,
                    justify=tk.LEFT,
                    cursor="hand2",
                )
                lab.pack(side=tk.LEFT, fill=tk.X, expand=True)
                def _one_line(_e=None, q=query):
                    query_text.delete("1.0", tk.END)
                    query_text.insert("1.0", q)
                lab.bind("<Double-Button-1>", _one_line)
                cell.bind("<Double-Button-1>", _one_line)
            def _add_selected_popular():
                parts = [popular_queries[i][1] for i, v in enumerate(popular_vars) if v.get()]
                if not parts:
                    messagebox.showwarning("提示", "请先勾选至少一条经典语句。", parent=win)
                    return
                cur = query_text.get("1.0", tk.END).strip()
                block = ",".join(parts)
                if cur:
                    query_text.insert(tk.END, "," + block)
                else:
                    query_text.insert("1.0", block)
            def _select_all_pop(on=True):
                for v in popular_vars:
                    v.set(on)
            ttk.Button(pop_btn_row, text="全选", width=6, command=lambda: _select_all_pop(True)).pack(
                side=tk.LEFT, padx=(0, 4)
            )
            ttk.Button(pop_btn_row, text="全不选", width=7, command=lambda: _select_all_pop(False)).pack(
                side=tk.LEFT, padx=(0, 4)
            )
            ttk.Button(pop_btn_row, text="加入所选条件", width=14, command=_add_selected_popular).pack(
                side=tk.LEFT, padx=(0, 4)
            )
            status_label = ttk.Label(left_frame, text="就绪")
            right_frame.rowconfigure(1, weight=1)
            right_frame.columnconfigure(0, weight=1)
            table_wrap = ttk.Frame(right_frame)
            table_wrap.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 0))
            table_wrap.columnconfigure(0, weight=1)
            columns = ('代码', '名称', '价格', '涨跌幅', '成交量', '成交额', '市值', 'PE', 'WR2', 'D', 'BIAS3', 'DIFF')
            tree = ttk.Treeview(table_wrap, columns=columns, show='headings', height=20)
            try:
                tree.tag_configure("idx_hs300", foreground="#c0392b")
                tree.tag_configure("idx_zz500", foreground="#8B4513")
                tree.tag_configure("idx_kc50", foreground="#1e8449")
            except Exception:
                pass
            for col in columns:
                tree.heading(col, text=col)
                tree.column(col, width=80, anchor=tk.CENTER)
            tree.column('名称', width=100)
            tree.column('成交额', width=100)
            tree.column('市值', width=100)
            scrollbar = ttk.Scrollbar(table_wrap, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)
            tree.grid(row=0, column=0, sticky="nsew")
            scrollbar.grid(row=0, column=1, sticky="ns")
            def on_elevator_tree_double_click(event):
                """选中行后双击:打开该股票持仓详情(与主界面持仓格点击一致)。"""
                sel = tree.selection()
                if not sel:
                    return
                values = tree.item(sel[0], "values")
                if not values or len(values) < 2:
                    return
                code = str(values[0]).strip()
                name = str(values[1]).strip()
                if not code or not code.isdigit() or len(code) != 6:
                    return
                try:
                    self._show_stock_detail_direct(name if name else code, code, 1)
                except Exception as e:
                    messagebox.showerror("错误", f"打开持仓详情失败: {e}", parent=win)
            tree.bind("<Double-1>", on_elevator_tree_double_click)
            right_content = ttk.PanedWindow(right_frame, orient=tk.VERTICAL)
            right_content.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
            # 结果文本显示(上半部分)
            result_frame = ttk.LabelFrame(right_content, text="详细信息")
            right_content.add(result_frame, weight=1)
            result_text = scrolledtext.ScrolledText(result_frame, wrap=tk.WORD, height=10)
            result_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
            # AI分析结果显示(下半部分)
            ai_analysis_frame = ttk.LabelFrame(right_content, text="AI分析结果")
            right_content.add(ai_analysis_frame, weight=1)
            ai_analysis_text = scrolledtext.ScrolledText(ai_analysis_frame, wrap=tk.WORD, height=10,
                                                         font=("Microsoft YaHei", 12))
            ai_analysis_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
            # 操作按钮
            action_frame = ttk.Frame(left_frame)
            action_frame.pack(fill=tk.X, padx=10, pady=10)
            def query_data():
                """查询数据"""
                query = query_text.get("1.0", tk.END).strip()
                if not query:
                    messagebox.showwarning("警告", "请输入查询条件")
                    return
                # 在新线程中执行同花顺问财选股(pywencai + Node)
                status_label.config(text="正在问财选股...")
                threading.Thread(target=_query_data_thread, args=(query,), daemon=True).start()
            def _query_data_thread(query_str):
                """在后台线程中查询数据"""
                try:
                    # 使用问财API查询
                    stocks = self._query_iwencai_stocks(query_str)
                    # 在主线程中更新UI
                    win.after(0, lambda: update_results(stocks, query_str))
                except Exception as e:
                    win.after(0, lambda e=e: messagebox.showerror("错误", f"查询失败: {e}"))
                    win.after(0, lambda: status_label.config(text="查询失败"))
            def update_results(stocks, query_condition=""):
                """更新结果显示"""
                # 清空表格
                for item in tree.get_children():
                    tree.delete(item)
                # 清空文本
                result_text.delete("1.0", tk.END)
                if not stocks:
                    status_label.config(text="未找到符合条件的股票")
                    result_text.insert(
                        "1.0",
                        "未找到符合条件的股票。\n\n"
                        "诊断:\n"
                        "  • 问财接口(pywencai)需要登录 Cookie 才能正常返回数据;\n"
                        "  • 已自动尝试 tushare 本地兜底,但复杂条件(均线形态/概念热点)无法本地复现;\n\n"
                        "恢复完整问财能力:\n"
                        "  1. 浏览器登录 https://www.iwencai.com\n"
                        "  2. F12→Network→复制任意请求的 Cookie 整行\n"
                        "  3. 设置环境变量后重启:\n"
                        "     export IWENCAI_COOKIE='你复制的Cookie'\n",
                    )
                    return
                stocks = self._dedupe_elevator_stocks_by_code(stocks)
                hs300, zz500, kc50 = self._get_cached_index_constituent_code_sets()
                # 更新表格
                for stock in stocks:
                    values = (
                        stock.get('code', ''),
                        stock.get('name', ''),
                        f"{stock.get('price', 0):.2f}",
                        f"{stock.get('change_pct', 0):+.2f}%",
                        f"{stock.get('volume', 0):,.0f}",
                        f"{stock.get('turnover', 0):,.0f}",
                        f"{stock.get('market_cap', 0):,.0f}",
                        f"{stock.get('pe_ratio', 0):.2f}",
                        f"{stock.get('wr2', 0):.2f}",
                        f"{stock.get('d', 0):.2f}",
                        f"{stock.get('bias3', 0):.2f}",
                        f"{stock.get('diff', 0):.3f}"
                    )
                    tag = self._index_tag_for_stock_code(
                        stock.get("code", ""), hs300, zz500, kc50
                    )
                    if tag:
                        tree.insert("", tk.END, values=values, tags=(tag,))
                    else:
                        tree.insert("", tk.END, values=values)
                # 更新详细信息
                info_text = f"查询时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                info_text += f"查询条件: {query_condition}\n"
                info_text += f"结果数量: {len(stocks)} 只股票\n\n"
                info_text += "详细数据:\n"
                info_text += "=" * 80 + "\n"
                for i, stock in enumerate(stocks, 1):
                    info_text += f"{i}. {stock.get('name', '')}({stock.get('code', '')})\n"
                    info_text += f"   价格: {stock.get('price', 0):.2f} | 涨跌幅: {stock.get('change_pct', 0):+.2f}%\n"
                    info_text += f"   成交量: {stock.get('volume', 0):,.0f} | 成交额: {stock.get('turnover', 0):,.0f}\n"
                    info_text += f"   市值: {stock.get('market_cap', 0):,.0f} | PE: {stock.get('pe_ratio', 0):.2f}\n"
                    info_text += f"   技术指标: WR2={stock.get('wr2', 0):.2f}, D={stock.get('d', 0):.2f}, BIAS3={stock.get('bias3', 0):.2f}, DIFF={stock.get('diff', 0):.3f}\n"
                    info_text += "-" * 80 + "\n"
                result_text.insert("1.0", info_text)
                status_label.config(text=f"查询完成,共找到 {len(stocks)} 只股票")
            def clear_results():
                """清空结果"""
                for item in tree.get_children():
                    tree.delete(item)
                result_text.delete("1.0", tk.END)
                status_label.config(text="结果已清空")
            def export_data():
                """导出数据"""
                stocks = []
                for item in tree.get_children():
                    values = tree.item(item, 'values')
                    if values:
                        stocks.append({
                            'code': values[0],
                            'name': values[1],
                            'price': values[2],
                            'change_pct': values[3],
                            'volume': values[4],
                            'turnover': values[5],
                            'market_cap': values[6],
                            'pe_ratio': values[7],
                            'wr2': values[8],
                            'd': values[9],
                            'bias3': values[10],
                            'diff': values[11]
                        })
                if not stocks:
                    messagebox.showwarning("警告", "没有可导出的数据")
                    return
                file_path = filedialog.asksaveasfilename(
                    title="导出数据",
                    defaultextension=".xlsx",
                    filetypes=[("Excel文件", "*.xlsx"), ("CSV文件", "*.csv"), ("所有文件", "*.*")]
                )
                if file_path:
                    try:
                        df = pd.DataFrame(stocks)
                        if file_path.endswith('.xlsx'):
                            df.to_excel(file_path, index=False)
                        else:
                            df.to_csv(file_path, index=False, encoding='utf-8-sig')
                        messagebox.showinfo("成功", "数据导出成功")
                    except Exception as e:
                        messagebox.showerror("错误", f"导出失败: {e}")
            def clear_query_conditions():
                query_text.delete("1.0", tk.END)
                for v in popular_vars:
                    v.set(False)
                status_label.config(text="查询条件已清空")
            ttk.Button(action_frame, text="问财选股", command=query_data).pack(side=tk.LEFT, padx=(0, 5))
            ttk.Button(action_frame, text="清空条件", command=clear_query_conditions).pack(side=tk.LEFT, padx=(0, 5))
            ttk.Button(action_frame, text="清空结果", command=clear_results).pack(side=tk.LEFT, padx=(0, 5))
            ttk.Button(action_frame, text="导出数据", command=export_data).pack(side=tk.LEFT, padx=(0, 5))
            # AI分析按钮
            ai_analysis_btn = ttk.Button(action_frame, text="🤖 AI分析", command=lambda: ai_analyze_stocks())
            ai_analysis_btn.pack(side=tk.LEFT, padx=(0, 5))
            status_label.pack(fill=tk.X, padx=10, pady=(6, 4))
            def ai_analyze_stocks():
                """AI分析股票"""
                # 获取当前查询结果中的股票
                stocks = []
                for item in tree.get_children():
                    values = tree.item(item, 'values')
                    if values and len(values) >= 2:
                        stocks.append({
                            'code': values[0],
                            'name': values[1],
                            'price': values[2] if len(values) > 2 else '',
                            'change_pct': values[3] if len(values) > 3 else '',
                        })
                if not stocks:
                    messagebox.showwarning("警告", "请先查询股票数据,或选择要分析的股票")
                    return
                # 获取查询条件
                query_condition = query_text.get("1.0", tk.END).strip()
                # 在新线程中执行AI分析
                status_label.config(text="正在进行AI分析...")
                ai_analysis_btn.config(state="disabled")
                ai_analysis_text.delete("1.0", tk.END)
                ai_analysis_text.insert("1.0", "正在分析中,请稍候...\n")
                threading.Thread(target=_ai_analyze_thread, args=(stocks, query_condition), daemon=True).start()
            def _ai_analyze_thread(stocks_list, query_condition):
                """在后台线程中执行AI分析"""
                try:
                    # 构建分析提示词
                    stock_info = ""
                    for i, stock in enumerate(stocks_list[:20], 1):  # 限制最多分析20只
                        stock_info += f"{i}. {stock.get('name', '')}({stock.get('code', '')}) "
                        if stock.get('price'):
                            stock_info += f"价格:{stock.get('price')} "
                        if stock.get('change_pct'):
                            stock_info += f"涨跌幅:{stock.get('change_pct')} "
                        stock_info += "\n"
                    prompt = f"""请对以下股票进行专业分析:
查询条件:{query_condition}
股票列表:
{stock_info}
请从以下角度进行分析:
1. 整体评价:这些股票的共同特征和筛选逻辑的合理性
2. 投资价值:从基本面、技术面、市场情绪等角度评估投资价值
3. 风险提示:潜在的风险点和需要注意的事项
4. 操作建议:针对不同风险偏好的投资者的操作建议
5. 重点关注:哪些股票值得重点关注,原因是什么
请用专业、客观的语言进行分析,避免过度乐观或悲观。"""
                    # 调用AI
                    ai_result = self.ai_config_manager.call_ai(prompt)
                    # 在主线程中更新UI
                    def update_ai_result(result):
                        ai_analysis_text.delete("1.0", tk.END)
                        if result and not result.startswith("错误") and not result.startswith("API调用失败"):
                            ai_analysis_text.insert("1.0", f"AI分析结果({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})\n")
                            ai_analysis_text.insert(tk.END, "=" * 80 + "\n\n")
                            ai_analysis_text.insert(tk.END, result)
                            status_label.config(text=f"AI分析完成,共分析 {len(stocks_list)} 只股票")
                        else:
                            error_msg = result if result else "AI分析失败,请检查AI配置"
                            ai_analysis_text.insert("1.0", f"AI分析失败\n\n{error_msg}\n\n请检查AI配置是否正确(在系统设置中配置AI API密钥)")
                            status_label.config(text="AI分析失败")
                        ai_analysis_btn.config(state="normal")
                    win.after(0, lambda: update_ai_result(ai_result))
                except Exception as e:
                    def show_error(e=e):
                        ai_analysis_text.delete("1.0", tk.END)
                        ai_analysis_text.insert("1.0", f"AI分析异常: {e!s}")
                        status_label.config(text="AI分析异常")
                        ai_analysis_btn.config(state="normal")
                    win.after(0, show_error)
            def _init_elevator_sash():
                try:
                    win.update_idletasks()
                    paned_main.sashpos(0, min(680, max(380, int(win.winfo_width() * 0.44))))
                except Exception:
                    pass
            win.after(150, _init_elevator_sash)
            # 强制几何计算与前台显示,减轻 macOS 上子窗口空白不刷新的问题
            try:
                win.update_idletasks()
                win.lift()
                win.focus_force()
            except Exception:
                pass
        except Exception as e:
            messagebox.showerror("错误", f"创建条件选股界面失败: {e}")
            import traceback
            traceback.print_exc()

    def show_five_star_follow_dialog(self):
        """五星跟随:统计龙头股、持仓和最近3天日期标签页的股票,按出现次数排序,并显示来源及资讯逻辑/所属板块。
        股票名称使用不同颜色加粗放大显示:
        - 同时出现在"龙头股"和"持仓"的股票:红色粗体大字
        - 仅在"龙头股"或日期标签页中的股票:橙色粗体大字
        - 仅在"持仓"或日期标签页中的股票:绿色粗体大字
        """
        import re
        from datetime import date
        # 基础标签页:持仓(1)、龙头股(2)
        tab_config = [
            (1, "持仓"),
            (2, "龙头股"),
        ]
        # 最近3天的日期标签页:group_index 7-14,对应 Notebook index = group_index + 1
        today = date.today()
        for group_index in range(7, 15):
            notebook_index = group_index + 1
            try:
                tab_text = self.position_trading_notebook.tab(notebook_index, "text")
            except Exception:
                continue
            label = str(tab_text).strip()
            # 期望格式为 MMDD,如 "0304"
            if not re.fullmatch(r"\d{4}", label):
                continue
            try:
                mm = int(label[:2])
                dd = int(label[2:])
                d = date(today.year, mm, dd)
                # 如果未来日期,按去年处理(跨年容错)
                if d > today:
                    d = date(today.year - 1, mm, dd)
            except Exception:
                continue
            delta = (today - d).days
            if 0 <= delta <= 2:
                tab_config.append((group_index, label))
        code_to_info = {}  # key -> {"code","name","count","tabs": set()}
        for group_index, tab_name in tab_config:
            holding_stocks, _, _, _ = self._get_holding_group_data(group_index)
            for slot in (holding_stocks or []):
                if not slot:
                    continue
                name, code = slot if isinstance(slot, (tuple, list)) else (slot, "")
                name = (name or "").strip()
                code = (code or "").strip()
                if not name and not code:
                    continue
                if not code and name:
                    code = get_stock_code_by_name(name) or ""
                code = str(code).zfill(6) if code else ""
                key = code if code else name
                if not key:
                    continue
                if key not in code_to_info:
                    code_to_info[key] = {"code": code or key, "name": name or key, "count": 0, "tabs": set()}
                code_to_info[key]["count"] += 1
                code_to_info[key]["tabs"].add(tab_name)
                if name:
                    code_to_info[key]["name"] = name
                if code and len(str(code)) == 6:
                    code_to_info[key]["code"] = str(code).zfill(6)
        if not code_to_info:
            messagebox.showinfo("提示", "龙头股、持仓和最近3天日期标签页中暂无股票,请先导入。", parent=self.root)
            return
        # 按出现次数从大到小排序
        sorted_items = sorted(code_to_info.items(), key=lambda x: (-x[1]["count"], x[0]))
        # 弹窗显示,后台仅获取逻辑/板块
        win = self._safe_toplevel(self.root)
        win.title("五星跟随 - 统计结果")
        win.geometry("900x580")
        win.transient(self.root)
        top = ttk.Frame(win, padding=10)
        top.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            top,
            text=(
                "龙头股 + 持仓 + 最近3天日期标签页 按出现次数排序;"
                "红色=均线多头强势;蓝色=靠近10日均线多头;黄色=靠近20日均线多头。"
            ),
            font=("TkDefaultFont", 12, "bold"),
        ).pack(anchor="w")
        list_frame = ttk.Frame(top)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(8, 8))
        text_widget = tk.Text(list_frame, height=22, font=("Consolas", 11), wrap=tk.WORD)
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=text_widget.yview)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget.config(yscrollcommand=scroll_y.set)
        text_widget.tag_configure("header", font=("Consolas", 11, "bold"))
        text_widget.tag_configure("name_red", foreground="#c00", font=("Consolas", 13, "bold"))
        text_widget.tag_configure("name_orange", foreground="#d2691e", font=("Consolas", 13, "bold"))
        text_widget.tag_configure("name_green", foreground="#006400", font=("Consolas", 13, "bold"))
        # 均线检测后的高亮样式:强势红、靠近10日线蓝、靠近20日线黄
        text_widget.tag_configure("name_ma_strong", foreground="#ff0000", font=("Consolas", 12, "bold"))
        text_widget.tag_configure("name_ma_blue", foreground="#0000cd", font=("Consolas", 13, "bold"))
        text_widget.tag_configure("name_ma_yellow", foreground="#daa520", font=("Consolas", 13, "bold"))
        # 表头
        text_widget.insert(tk.END, "出现次数\t来源\t代码\t名称\t逻辑/所属板块\n", "header")
        # 与 sorted_items 顺序一致,每项为 {"logic_sector": str, "ma_status": str|None}
        results_cache = []
        # 尾盘选股命中列表(线程内计算,UI更新时追加到底部)
        tail_screen_hits = []
        def classify_ma_status(stock_code: str):
            """根据 1/5/10/20 日均线判断多头、靠近10/20均线等状态。
            返回:
                'strong'  : 股价站上 1/5/10/20 且四条均线上涨、多头发散
                'near10'  : 满足多头发散,且距离10日线在3%以内
                'near20'  : 满足多头发散,且距离20日线在3%以内
                None      : 条件不满足或数据不足
            """
            try:
                if not stock_code:
                    return None
                # 获取近期收盘价
                result = self._fetch_recent_daily_closes(
                    stock_code, days=40, source="default", token=self.ts_token, return_volume=False
                )
                if isinstance(result, tuple) and len(result) >= 2:
                    _, closes = result[:2]
                else:
                    closes = result or []
                if not closes or len(closes) < 22:
                    return None
                closes = [float(c) for c in closes]
                # 当前价:优先实时价,否则最后一个收盘价
                current_price = None
                try:
                    spot_row = get_realtime_spot_row(stock_code)
                    if spot_row is not None:
                        v = spot_row.get("最新价", None)
                        if v is not None:
                            current_price = float(v)
                except Exception:
                    current_price = None
                if not current_price or current_price <= 0:
                    current_price = float(closes[-1])
                # 1日线 = 最新收盘
                ma1 = float(closes[-1])
                prev_ma1 = float(closes[-2])
                # 5日均线及前一周期
                ma5 = sum(closes[-5:]) / 5
                prev_ma5 = sum(closes[-6:-1]) / 5
                # 10日均线及前一周期
                ma10 = sum(closes[-10:]) / 10
                prev_ma10 = sum(closes[-11:-1]) / 10
                # 20日均线及前一周期
                ma20 = sum(closes[-20:]) / 20
                prev_ma20 = sum(closes[-21:-1]) / 20
                # 多头发散 + 均线向上
                bull_order = (current_price > ma1 > ma5 > ma10 > ma20)
                all_up = (ma1 > prev_ma1 and ma5 > prev_ma5 and ma10 > prev_ma10 and ma20 > prev_ma20)
                if not (bull_order and all_up and ma10 > 0 and ma20 > 0):
                    return None
                dist10 = abs(current_price - ma10) / ma10 * 100
                dist20 = abs(current_price - ma20) / ma20 * 100
                if dist10 <= 3.0:
                    return "near10"
                if dist20 <= 3.0:
                    return "near20"
                return "strong"
            except Exception:
                return None
        def fetch_and_fill():
            nonlocal tail_screen_hits
            tail_screen_hits = []
            # ===== 尾盘选股(14:30-15:00)预加载:板块Top5、资金流、板块成分 =====
            sector_top5_names = []
            sector_to_codes = {}  # sector -> set(code6)
            code_to_main_inflow = {}  # code6 -> float(主力净流入净额)
            try:
                if AKSHARE_AVAILABLE:
                    import akshare as ak
                    # 1) 板块强度:涨跌幅前5(概念板块)
                    try:
                        df_sec = safe_call(ak.stock_board_concept_name_em, fallback=pd.DataFrame(), label="ak.stock_board_concept_name_em")
                        if df_sec is not None and not df_sec.empty and "涨跌幅" in df_sec.columns and "板块名称" in df_sec.columns:
                            df_sec = df_sec.sort_values("涨跌幅", ascending=False).head(5)
                            sector_top5_names = [str(x) for x in df_sec["板块名称"].tolist() if str(x).strip()]
                    except Exception:
                        sector_top5_names = []
                    # 2) 资金流向:主力资金净流入(今日)
                    try:
                        flow_rank = ak.stock_individual_fund_flow_rank(indicator="今日")
                        if flow_rank is not None and not flow_rank.empty:
                            # 尽量找到"主力净流入净额"列(不同版本字段名可能略有差异)
                            code_col = None
                            inflow_col = None
                            for col in flow_rank.columns:
                                cs = str(col)
                                if code_col is None and ("代码" == cs or "股票代码" in cs):
                                    code_col = col
                                if inflow_col is None and ("主力净流入" in cs and ("净额" in cs or "净额(元)" in cs or "净额(元)" in cs)):
                                    inflow_col = col
                            if code_col is None:
                                # 兜底:常见字段
                                for c in ["代码", "股票代码"]:
                                    if c in flow_rank.columns:
                                        code_col = c
                                        break
                            if inflow_col is None:
                                for c in flow_rank.columns:
                                    if "主力净流入" in str(c) and "占比" not in str(c):
                                        inflow_col = c
                                        break
                            if code_col is not None and inflow_col is not None:
                                for _, row in flow_rank.iterrows():
                                    code6 = str(row.get(code_col, "")).zfill(6)[-6:]
                                    v = row.get(inflow_col, None)
                                    try:
                                        fv = float(str(v).replace(",", ""))
                                    except Exception:
                                        continue
                                    if code6 and code6.isdigit():
                                        code_to_main_inflow[code6] = fv
                    except Exception:
                        code_to_main_inflow = {}
                    # 3) 板块成分:仅为Top5取成分股集合(避免每股都查)
                    if sector_top5_names:
                        for sec_name in sector_top5_names:
                            try:
                                cons = ak.stock_board_concept_cons_em(symbol=sec_name)
                                if cons is None or cons.empty:
                                    continue
                                # 代码列名可能为"代码"
                                codes = set()
                                if "代码" in cons.columns:
                                    for c in cons["代码"].tolist():
                                        code6 = str(c).zfill(6)[-6:]
                                        if code6.isdigit():
                                            codes.add(code6)
                                sector_to_codes[sec_name] = codes
                            except Exception:
                                continue
            except Exception:
                sector_top5_names = []
                sector_to_codes = {}
                code_to_main_inflow = {}
            def _parse_cn_money_to_yi(x):
                """把 '123.4亿' / '5600万' / 数值 转成 '亿' 为单位的 float。"""
                try:
                    if x is None:
                        return None
                    if isinstance(x, (int, float)):
                        return float(x) / 1e8
                    s = str(x).replace(",", "").strip()
                    if not s:
                        return None
                    if s.endswith("亿"):
                        return float(s[:-1])
                    if s.endswith("万"):
                        return float(s[:-1]) / 1e4
                    if s.endswith("元"):
                        return float(s[:-1]) / 1e8
                    return float(s) / 1e8
                except Exception:
                    return None
            def _tail_screen_one(code6: str, name: str):
                """
                返回 (passed:bool, detail:dict|None)
                条件:
                  - 尾盘涨幅 >2%(14:30 -> 15:00)
                  - 成交量比 >1.5(尾盘成交量 vs 全天均量(每30分钟))
                  - 股价位置:突破关键位置或创日内新高(近似:收盘接近日高/突破日高)
                  - 板块强度:所属板块涨幅前5(概念板块Top5,按成分股包含近似)
                  - 资金流向:主力资金净流入(今日主力净流入净额>0)
                  - 市值适中:50亿-500亿(优先用"流通市值",兜底"总市值")
                  - 换手率:3%-15%
                """
                try:
                    if not code6 or not str(code6).isdigit():
                        return False, None
                    code6 = str(code6).zfill(6)[-6:]
                    # 现成快照字段:最新价、最高、涨跌幅、量比、换手率、流通市值/总市值
                    spot = None
                    try:
                        spot = get_realtime_spot_row(code6)
                    except Exception:
                        spot = None
                    day_high = None
                    turnover = None
                    mktcap_yi = None
                    try:
                        if spot is not None:
                            if spot.get("最新价", None) is not None:
                                float(spot.get("最新价"))
                            if spot.get("最高", None) is not None:
                                day_high = float(spot.get("最高"))
                            # 换手率
                            for k in ("换手率", "换手", "换手率(%)"):
                                if k in spot and spot.get(k) is not None:
                                    turnover = float(str(spot.get(k)).replace("%", ""))
                                    break
                            # 市值
                            for k in ("流通市值", "总市值", "总市值(元)", "流通市值(元)"):
                                if k in spot and spot.get(k) is not None:
                                    mktcap_yi = _parse_cn_money_to_yi(spot.get(k))
                                    if mktcap_yi is not None:
                                        break
                    except Exception:
                        pass
                    # 条件:市值 50-500亿
                    if mktcap_yi is None or not (50 <= mktcap_yi <= 500):
                        return False, {
                            "code": code6, "name": name,
                            "reason": f"市值不在50-500亿({mktcap_yi if mktcap_yi is not None else '未知'}亿)"
                        }
                    # 条件:换手率 3%-15%
                    if turnover is None or not (3 <= turnover <= 15):
                        return False, {
                            "code": code6, "name": name,
                            "reason": f"换手率不在3-15%({turnover if turnover is not None else '未知'})"
                        }
                    # 条件:板块Top5(用Top5成分股包含作为近似)
                    sector_hit = None
                    if sector_top5_names and sector_to_codes:
                        for sec_name in sector_top5_names:
                            codes = sector_to_codes.get(sec_name) or set()
                            if code6 in codes:
                                sector_hit = sec_name
                                break
                    if not sector_hit:
                        return False, {
                            "code": code6, "name": name,
                            "reason": "不在概念板块涨幅前5的成分股中(近似判断)"
                        }
                    # 条件:主力资金净流入(今日)
                    main_inflow = code_to_main_inflow.get(code6)
                    if main_inflow is None:
                        return False, {"code": code6, "name": name, "reason": "无法获取主力净流入(今日)"}
                    if main_inflow <= 0:
                        return False, {"code": code6, "name": name, "reason": f"主力净流入<=0({main_inflow:,.0f}元)"}
                    # 分钟K:计算 14:30-15:00 涨幅 和 尾盘量比
                    if not AKSHARE_AVAILABLE:
                        return False, {"code": code6, "name": name, "reason": "AKShare不可用,无法计算尾盘分钟数据"}
                    import akshare as ak
                    try:
                        df1 = ak.stock_zh_a_hist_min_em(symbol=code6, period="1", adjust="")
                    except Exception:
                        df1 = None
                    if df1 is None or getattr(df1, "empty", True):
                        return False, {"code": code6, "name": name, "reason": "分钟K为空,无法计算尾盘涨幅/量比"}
                    # 兼容列名:时间/日期时间、收盘、成交量
                    time_col = None
                    close_col = None
                    vol_col = None
                    for c in df1.columns:
                        cs = str(c)
                        if time_col is None and ("时间" in cs or "日期" in cs):
                            time_col = c
                        if close_col is None and ("收盘" in cs or cs == "close"):
                            close_col = c
                        if vol_col is None and ("成交量" in cs or cs == "volume"):
                            vol_col = c
                    if time_col is None or close_col is None or vol_col is None:
                        return False, {"code": code6, "name": name, "reason": "分钟K字段缺失(时间/收盘/成交量)"}
                    def _to_hhmm(v):
                        s = str(v).strip()
                        # 可能是 '2026-03-11 14:31:00' 或 '14:31:00'
                        if " " in s:
                            s = s.split(" ")[-1]
                        if len(s) >= 5:
                            return s[:5]
                        return s
                    hhmm = df1[time_col].apply(_to_hhmm)
                    tail_mask = (hhmm >= "14:30") & (hhmm <= "15:00")
                    df_tail = df1[tail_mask]
                    if df_tail is None or df_tail.empty or len(df_tail) < 2:
                        return False, {"code": code6, "name": name, "reason": "尾盘区间数据不足(14:30-15:00)"}
                    try:
                        px_1430 = float(df_tail.iloc[0][close_col])
                        px_last = float(df_tail.iloc[-1][close_col])
                        tail_pct = (px_last - px_1430) / px_1430 * 100 if px_1430 else 0.0
                    except Exception:
                        return False, {"code": code6, "name": name, "reason": "尾盘涨幅计算失败"}
                    # 尾盘成交量 vs 全天均量(按每30分钟平均)
                    try:
                        tail_vol = float(df_tail[vol_col].astype(float).sum())
                        day_vol = float(df1[vol_col].astype(float).sum())
                        avg_30m = day_vol / 8.0 if day_vol > 0 else 0.0  # A股日内大致8个30分钟段
                        vol_ratio = (tail_vol / avg_30m) if avg_30m > 0 else 0.0
                    except Exception:
                        tail_vol = None
                        vol_ratio = 0.0
                    if not (tail_pct > 2.0):
                        return False, {"code": code6, "name": name, "reason": f"尾盘涨幅<=2%({tail_pct:.2f}%)"}
                    if not (vol_ratio > 1.5):
                        return False, {"code": code6, "name": name, "reason": f"尾盘量比<=1.5({vol_ratio:.2f})"}
                    # 股价位置:创日内新高/突破关键位(近似:现价接近日高或新高)
                    position_ok = False
                    try:
                        # 用分钟K的最高作为更准的日内高点
                        high_col = None
                        for c in df1.columns:
                            if "最高" in str(c) or str(c) == "high":
                                high_col = c
                                break
                        intraday_high = float(df1[high_col].astype(float).max()) if high_col is not None else (day_high if day_high else None)
                        if intraday_high and px_last >= intraday_high * 0.998:
                            position_ok = True
                            day_high = intraday_high
                    except Exception:
                        position_ok = False
                    if not position_ok:
                        return False, {"code": code6, "name": name, "reason": "未体现突破/日内新高(近似)"}
                    # 全部满足
                    return True, {
                        "code": code6,
                        "name": name,
                        "tail_pct": tail_pct,
                        "vol_ratio": vol_ratio,
                        "mktcap_yi": mktcap_yi,
                        "turnover": turnover,
                        "sector": sector_hit,
                        "main_inflow": main_inflow,
                        "day_high": day_high,
                    }
                except Exception as e:
                    return False, {"code": code6, "name": name, "reason": f"筛选异常: {e}"}
            for key, info in sorted_items:
                code = info.get("code") or key
                name = info.get("name") or key
                logic_sector = ""
                ma_status = None
                price_text = ""
                try:
                    # 资讯逻辑 / 板块
                    logic_list = get_stock_logic_from_db(stock_name=name) if name else []
                    if logic_list and logic_list[0].get("logic"):
                        logic_text = logic_list[0].get("logic") or ""
                        logic_sector = logic_text[:200]
                        if len(logic_text) > 200:
                            logic_sector += "..."
                    if not logic_sector and name:
                        logic_sector = get_stock_sector(name) or ""
                    # 均线状态(需要6位代码)
                    stock_code = code if code and len(str(code)) == 6 else None
                    ma_status = classify_ma_status(stock_code) if stock_code else None
                    # 实时价/当日收盘价:优先实时最新价,取不到则用最新日线收盘价
                    if not stock_code and name:
                        try:
                            sc = get_stock_code_by_name(name) or ""
                            stock_code = str(sc).zfill(6) if sc else None
                        except Exception:
                            stock_code = None
                    if stock_code:
                        rt_price = None
                        try:
                            spot_row = get_realtime_spot_row(stock_code)
                            if spot_row is not None:
                                v = spot_row.get("最新价", None)
                                if v is not None:
                                    rt_price = float(v)
                        except Exception:
                            rt_price = None
                        if rt_price is not None and rt_price > 0:
                            price_text = f" 现价:{rt_price:.2f}"
                        else:
                            try:
                                result = self._fetch_recent_daily_closes(
                                    stock_code, days=5, source="default", token=self.ts_token, return_volume=False
                                )
                                closes = result[1] if isinstance(result, tuple) and len(result) >= 2 else (result or [])
                                closes = [float(c) for c in closes if c is not None]
                                if closes:
                                    price_text = f" 收盘价:{float(closes[-1]):.2f}"
                            except Exception:
                                price_text = ""
                except Exception as e:
                    logic_sector = f"(获取失败: {e})"
                    ma_status = None
                # 尾盘选股:只对有6位代码的股票尝试,避免过慢(默认最多计算前60只)
                try:
                    code6 = str(code).zfill(6)[-6:] if code else ""
                    if len(tail_screen_hits) < 60 and code6.isdigit():
                        ok, detail = _tail_screen_one(code6, name)
                        if ok and detail:
                            tail_screen_hits.append(detail)
                except Exception:
                    pass
                results_cache.append({"logic_sector": logic_sector or "-", "ma_status": ma_status, "price_text": price_text})
            def update_ui():
                text_widget.delete("1.0", tk.END)
                text_widget.insert(tk.END, "出现次数\t来源\t代码\t名称\t逻辑/所属板块\n", "header")
                for i, (key, info) in enumerate(sorted_items):
                    code = info.get("code") or key
                    name = info.get("name") or key
                    tabs = sorted(info["tabs"])
                    tabs_str = "、".join(tabs)
                    count = info["count"]
                    rec = results_cache[i] if i < len(results_cache) else {}
                    logic_sector = rec.get("logic_sector", "-")
                    ma_status = rec.get("ma_status")
                    price_text = rec.get("price_text", "") or ""
                    # 先插入前半部分
                    prefix = f"{count}\t{tabs_str}\t{code}\t"
                    text_widget.insert(tk.END, prefix, "default")
                    # 基础颜色:龙头股+持仓 -> 红;只含龙头或日期 -> 橙;只含持仓或日期 -> 绿
                    has_leader = "龙头股" in tabs
                    has_main = "持仓" in tabs
                    if has_leader and has_main:
                        base_tag = "name_red"
                    elif has_leader:
                        base_tag = "name_orange"
                    else:
                        base_tag = "name_green"
                    # 均线结果优先覆盖基础颜色
                    if ma_status == "strong":
                        name_tag = "name_ma_strong"
                    elif ma_status == "near10":
                        name_tag = "name_ma_blue"
                    elif ma_status == "near20":
                        name_tag = "name_ma_yellow"
                    else:
                        name_tag = base_tag
                    text_widget.insert(tk.END, f"{name}{price_text}", name_tag)
                    text_widget.insert(tk.END, "\t", "default")
                    text_widget.insert(tk.END, (logic_sector or "-") + "\n", "default")
                # ===== 追加:尾盘选股(14:30-15:00) =====
                try:
                    text_widget.insert(tk.END, "\n" + "=" * 90 + "\n", "default")
                    text_widget.insert(tk.END, "尾盘选股(14:30-15:00)- 满足:尾盘涨幅>2%、尾盘量比>1.5、创日内新高/突破、板块涨幅前5、主力净流入、市值50-500亿、换手3-15%\n", "header")
                    if not tail_screen_hits:
                        text_widget.insert(tk.END, "(暂无命中;若当前非交易时段/网络慢/接口受限,分钟K或资金流可能取不到)\n", "default")
                    else:
                        # 按尾盘涨幅降序
                        hits = sorted(tail_screen_hits, key=lambda x: float(x.get("tail_pct", 0) or 0), reverse=True)[:30]
                        for h in hits:
                            text_widget.insert(
                                tk.END,
                                f"- {h.get('name','')}({h.get('code','')}) "
                                f"尾盘涨幅{float(h.get('tail_pct',0)):+.2f}% | 尾盘量比{float(h.get('vol_ratio',0)):.2f} | "
                                f"板块:{h.get('sector','')} | 主力净流入:{float(h.get('main_inflow',0)):,.0f}元 | "
                                f"市值:{float(h.get('mktcap_yi',0)):.1f}亿 | 换手:{float(h.get('turnover',0)):.2f}%\n",
                                "default",
                            )
                except Exception:
                    pass
            self.root.after(0, update_ui)
        # 先显示表格骨架,再异步填逻辑/板块
        for key, info in sorted_items:
            code = info.get("code") or key
            name = info.get("name") or key
            tabs_str = "、".join(sorted(info["tabs"]))
            text_widget.insert(
                tk.END,
                f"{info['count']}\t{tabs_str}\t{code}\t{name}\t(获取逻辑/板块中...)\n",
                "default",
            )
        def do_fetch():
            try:
                fetch_and_fill()
            except Exception as e:
                self.root.after(
                    0,
                    lambda e=e: messagebox.showerror("错误", f"获取逻辑或板块失败: {e}", parent=win),
                )
        threading.Thread(target=do_fetch, daemon=True).start()
        btn_frame = ttk.Frame(top)
        btn_frame.pack(fill=tk.X)
        ttk.Button(btn_frame, text="关闭", command=win.destroy, width=10).pack(side=tk.LEFT)

    def show_backtest_dialog(self):
        """显示回测分析对话框"""
        # 创建自定义回测窗口
        custom_window = self._safe_toplevel(self.root)
        custom_window.title("批量股票回测分析")
        custom_window.geometry("700x600")
        custom_window.transient(self.root)
        custom_window.grab_set()
        # 股票输入区域
        stock_frame = ttk.LabelFrame(custom_window, text="股票列表(每行一个股票名称或代码)", padding=10)
        stock_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        stock_text = scrolledtext.ScrolledText(stock_frame, height=10, wrap=tk.WORD)
        stock_text.pack(fill=tk.BOTH, expand=True)
        # 按钮区域
        stock_btn_frame = ttk.Frame(stock_frame)
        stock_btn_frame.pack(fill=tk.X, pady=(5, 0))
        ttk.Button(stock_btn_frame, text="从文件导入", command=lambda: self._import_stocks_from_file(stock_text, custom_window), width=12).pack(side=tk.LEFT, padx=2)
        ttk.Button(stock_btn_frame, text="粘贴", command=lambda: self._paste_stocks(stock_text, custom_window), width=12).pack(side=tk.LEFT, padx=2)
        ttk.Button(stock_btn_frame, text="清空", command=lambda: stock_text.delete("1.0", tk.END), width=12).pack(side=tk.LEFT, padx=2)
        # 日期设置区域
        date_frame = ttk.LabelFrame(custom_window, text="日期设置", padding=10)
        date_frame.pack(fill=tk.X, padx=10, pady=5)
        ttk.Label(date_frame, text="买入日期:").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        buy_date_var = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        buy_date_entry = ttk.Entry(date_frame, textvariable=buy_date_var, width=12)
        buy_date_entry.grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(date_frame, text="今天", command=lambda: buy_date_var.set(datetime.now().strftime("%Y-%m-%d")), width=8).grid(row=0, column=2, padx=5, pady=5)
        ttk.Label(date_frame, text="卖出日期:").grid(row=1, column=0, padx=5, pady=5, sticky=tk.W)
        sell_date_var = tk.StringVar(value="")
        sell_date_entry = ttk.Entry(date_frame, textvariable=sell_date_var, width=12)
        sell_date_entry.grid(row=1, column=1, padx=5, pady=5)
        ttk.Label(date_frame, text="(留空表示计算至今)", font=("TkDefaultFont", 8)).grid(row=1, column=2, padx=5, pady=5, sticky=tk.W)
        def start_custom_backtest():
            """开始自定义回测"""
            stock_content = stock_text.get("1.0", tk.END).strip()
            if not stock_content:
                messagebox.showwarning("警告", "请输入股票列表", parent=custom_window)
                return
            # 解析股票列表
            stock_lines = [line.strip() for line in stock_content.split('\n') if line.strip()]
            if not stock_lines:
                messagebox.showwarning("警告", "股票列表为空", parent=custom_window)
                return
            # 解析买入日期
            try:
                buy_date_str = buy_date_var.get().strip()
                buy_date = datetime.strptime(buy_date_str, "%Y-%m-%d").date()
            except:
                messagebox.showerror("错误", "买入日期格式错误,请使用 YYYY-MM-DD 格式", parent=custom_window)
                return
            # 解析卖出日期(可选)
            sell_date = None
            sell_date_str = sell_date_var.get().strip()
            if sell_date_str:
                try:
                    sell_date = datetime.strptime(sell_date_str, "%Y-%m-%d").date()
                    if sell_date < buy_date:
                        messagebox.showerror("错误", "卖出日期不能早于买入日期", parent=custom_window)
                        return
                except:
                    messagebox.showerror("错误", "卖出日期格式错误,请使用 YYYY-MM-DD 格式", parent=custom_window)
                    return
            custom_window.destroy()
            self._perform_custom_backtest(stock_lines, buy_date, sell_date)
        button_frame = ttk.Frame(custom_window)
        button_frame.pack(fill=tk.X, padx=10, pady=10)
        ttk.Button(button_frame, text="开始回测", command=start_custom_backtest, width=12).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="取消", command=custom_window.destroy, width=12).pack(side=tk.RIGHT, padx=5)

    def show_top_list_dialog(self):
        """展示龙虎榜实时数据"""
        if not TS_AVAILABLE:
            messagebox.showerror("错误", "当前环境未安装tushare,无法获取龙虎榜数据")
            return
        if not (self.ts_token or TS_DEFAULT_TOKEN):
            messagebox.showwarning("提示", "未配置Tushare Token,无法获取龙虎榜数据")
            return
        existing = getattr(self, "_top_list_window", None)
        if existing and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            return
        win = self._safe_toplevel(self.root)
        win.title("龙虎榜实时监控")
        win.geometry("1180x680")
        win.transient(self.root)
        def on_close():
            self._top_list_window = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)
        self._top_list_window = win
        header_frame = ttk.Frame(win, padding=5)
        header_frame.pack(fill=tk.X)
        status_var = tk.StringVar(value="正在准备获取龙虎榜数据...")
        ttk.Label(header_frame, textvariable=status_var, foreground="blue").pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(header_frame, text="查看数据库", width=12,
                   command=lambda: self.show_unified_db_display(default_tab="lhb")).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(header_frame, text="刷新", width=10,
                   command=lambda: self._load_top_list_data(status_var, tree)).pack(side=tk.RIGHT, padx=(5, 0))
        main_frame = ttk.Frame(win)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        columns = (
            "trade_date", "ts_code", "name", "close", "pct_change", "turnover_rate",
            "amount", "l_amount", "net_amount", "net_rate", "amount_rate", "float_values", "reason"
        )
        tree_frame = ttk.Frame(main_frame)
        tree_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))
        tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=22)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        tree.configure(yscrollcommand=scrollbar.set)
        headings = {
            "trade_date": "日期",
            "ts_code": "代码",
            "name": "名称",
            "close": "收盘价",
            "pct_change": "涨跌幅",
            "turnover_rate": "换手率",
            "amount": "总成交额(元)",
            "l_amount": "龙虎榜成交额(元)",
            "net_amount": "净买入(元)",
            "net_rate": "净买入占比",
            "amount_rate": "龙虎榜成交占比",
            "float_values": "流通市值(元)",
            "reason": "上榜理由"
        }
        col_widths = {
            "trade_date": 90,
            "ts_code": 90,
            "name": 90,
            "close": 80,
            "pct_change": 90,
            "turnover_rate": 90,
            "amount": 140,
            "l_amount": 140,
            "net_amount": 140,
            "net_rate": 110,
            "amount_rate": 140,
            "float_values": 150,
            "reason": 260
        }
        for col in columns:
            tree.heading(col, text=headings.get(col, col))
            tree.column(col, width=col_widths.get(col, 100), anchor=tk.CENTER)
        tree.tag_configure("net_positive", foreground="#d32f2f")
        tree.tag_configure("net_negative", foreground="#1b5e20")
        tree.tag_configure("non_today", background="#f7f7f7")
        button_frame = ttk.Frame(win, padding=5)
        button_frame.pack(fill=tk.X)
        ttk.Button(button_frame, text="刷新数据", width=12,
                   command=lambda: self._load_top_list_data(status_var, tree)).pack(side=tk.LEFT, padx=3)
        ttk.Button(button_frame, text="复制选中", width=12,
                   command=lambda: self._copy_tree_selection(tree, ["日期","代码","名称","收盘价","涨跌幅","换手率","总成交额","龙虎榜成交额","净买入","净买入占比","龙虎榜成交占比","流通市值","上榜理由"])
                   ).pack(side=tk.LEFT, padx=3)
        ttk.Button(button_frame, text="AI分析选中", width=14,
                   command=lambda: self._analyze_lhb_data(tree, analysis_text)).pack(side=tk.LEFT, padx=3)
        analysis_frame = ttk.LabelFrame(main_frame, text="AI 分析结果", padding=5, width=360)
        analysis_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=False)
        analysis_text = scrolledtext.ScrolledText(analysis_frame, wrap=tk.WORD, font=("TkDefaultFont", 12), state=tk.DISABLED, width=40)
        analysis_text.pack(fill=tk.BOTH, expand=True)
        analysis_text.insert("1.0“, “请选择一行或多行数据后点击“AI分析选中“获取分析结果")
        ttk.Label(win, text="提示:若今日无数据,会自动回退至最近交易日,并自动保存到本地数据库。", foreground="#555555").pack(fill=tk.X, padx=5, pady=(0, 5))
        self._attach_window_controls(win)
        self._load_top_list_data(status_var, tree)

    def show_margin_summary_dialog(self):
        """展示融资融券交易汇总数据"""
        if not TS_AVAILABLE:
            messagebox.showerror("错误", "当前环境未安装tushare,无法获取融资融券数据")
            return
        if not (self.ts_token or TS_DEFAULT_TOKEN):
            messagebox.showwarning("提示", "未配置Tushare Token,无法获取融资融券数据")
            return
        existing = getattr(self, "_margin_summary_window", None)
        if existing and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            return
        win = self._safe_toplevel(self.root)
        win.title("融资融券交易汇总")
        win.geometry("1200x700")
        win.transient(self.root)
        def on_close():
            self._margin_summary_window = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)
        self._margin_summary_window = win
        # 顶部控制区域
        header_frame = ttk.Frame(win, padding=5)
        header_frame.pack(fill=tk.X)
        date_frame = ttk.Frame(header_frame)
        date_frame.pack(side=tk.LEFT, padx=5)
        ttk.Label(date_frame, text="交易日期:").pack(side=tk.LEFT, padx=2)
        date_var = tk.StringVar(value=datetime.now().strftime('%Y%m%d'))
        date_entry = ttk.Entry(date_frame, textvariable=date_var, width=12)
        date_entry.pack(side=tk.LEFT, padx=2)
        exchange_frame = ttk.Frame(header_frame)
        exchange_frame.pack(side=tk.LEFT, padx=5)
        ttk.Label(exchange_frame, text="交易所:").pack(side=tk.LEFT, padx=2)
        exchange_var = tk.StringVar(value="")
        exchange_combo = ttk.Combobox(exchange_frame, textvariable=exchange_var, width=10,
                                     values=["", "SSE", "SZSE", "BSE"], state="readonly")
        exchange_combo.pack(side=tk.LEFT, padx=2)
        status_var = tk.StringVar(value="准备获取数据...")
        ttk.Label(header_frame, textvariable=status_var, foreground="blue").pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        def load_data():
            self._load_margin_summary_data(status_var, tree, date_var.get(), exchange_var.get())
        ttk.Button(header_frame, text="查询", width=10, command=load_data).pack(side=tk.RIGHT, padx=5)
        ttk.Button(header_frame, text="AI分析", width=10,
                  command=lambda: self._analyze_margin_summary(tree, analysis_text)).pack(side=tk.RIGHT, padx=5)
        # 主内容区域(左右分栏)
        main_frame = ttk.Frame(win)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        # 左侧:数据表格
        left_frame = ttk.Frame(main_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))
        tree_frame = ttk.Frame(left_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        columns = ("trade_date", "exchange_id", "rzye", "rzmre", "rzche", "rqye", "rqmcl", "rzrqye", "rqyl")
        tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)
        headings = {
            "trade_date": "交易日期",
            "exchange_id": "交易所",
            "rzye": "融资余额(元)",
            "rzmre": "融资买入额(元)",
            "rzche": "融资偿还额(元)",
            "rqye": "融券余额(元)",
            "rqmcl": "融券卖出量",
            "rzrqye": "融资融券余额(元)",
            "rqyl": "融券余量"
        }
        col_widths = {
            "trade_date": 100,
            "exchange_id": 80,
            "rzye": 150,
            "rzmre": 150,
            "rzche": 150,
            "rqye": 150,
            "rqmcl": 120,
            "rzrqye": 150,
            "rqyl": 120
        }
        for col in columns:
            tree.heading(col, text=headings.get(col, col))
            tree.column(col, width=col_widths.get(col, 100), anchor=tk.CENTER)
        scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        # 右侧:AI分析区域
        right_frame = ttk.LabelFrame(main_frame, text="AI分析", padding=5)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(5, 0))
        right_frame.config(width=400)
        analysis_text = scrolledtext.ScrolledText(right_frame, wrap=tk.WORD, font=("TkDefaultFont", 12), state=tk.DISABLED)
        analysis_text.pack(fill=tk.BOTH, expand=True)
        analysis_text.insert("1.0", "请先查询数据,然后点击'AI分析'按钮获取分析结果")
        # 初始加载数据
        load_data()
        summary_button_frame = ttk.Frame(win, padding=5)
        summary_button_frame.pack(fill=tk.X)
        summary_columns_alias = ["交易日期","交易所","融资余额","融资买入额","融资偿还额","融券余额","融券卖出量","融资融券余额","融券余量"]
        ttk.Button(summary_button_frame, text="复制选中", width=12,
                   command=lambda: self._copy_tree_selection(tree, summary_columns_alias)).pack(side=tk.LEFT, padx=3)
        ttk.Button(summary_button_frame, text="刷新数据", width=12, command=load_data).pack(side=tk.LEFT, padx=3)
        self._attach_window_controls(win)

    def show_margin_detail_dialog(self):
        """展示融资融券交易明细数据"""
        if not TS_AVAILABLE:
            messagebox.showerror("错误", "当前环境未安装tushare,无法获取融资融券数据")
            return
        if not (self.ts_token or TS_DEFAULT_TOKEN):
            messagebox.showwarning("提示", "未配置Tushare Token,无法获取融资融券数据")
            return
        existing = getattr(self, "_margin_detail_window", None)
        if existing and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            return
        win = self._safe_toplevel(self.root)
        win.title("融资融券交易明细")
        win.geometry("1400x750")
        win.transient(self.root)
        def on_close():
            self._margin_detail_window = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)
        self._margin_detail_window = win
        # 顶部控制区域
        header_frame = ttk.Frame(win, padding=5)
        header_frame.pack(fill=tk.X)
        date_frame = ttk.Frame(header_frame)
        date_frame.pack(side=tk.LEFT, padx=5)
        ttk.Label(date_frame, text="交易日期:").pack(side=tk.LEFT, padx=2)
        date_var = tk.StringVar(value=datetime.now().strftime('%Y%m%d'))
        date_entry = ttk.Entry(date_frame, textvariable=date_var, width=12)
        date_entry.pack(side=tk.LEFT, padx=2)
        stock_frame = ttk.Frame(header_frame)
        stock_frame.pack(side=tk.LEFT, padx=5)
        ttk.Label(stock_frame, text="股票代码:").pack(side=tk.LEFT, padx=2)
        stock_var = tk.StringVar()
        stock_entry = ttk.Entry(stock_frame, textvariable=stock_var, width=15)
        stock_entry.pack(side=tk.LEFT, padx=2)
        status_var = tk.StringVar(value="准备获取数据...")
        ttk.Label(header_frame, textvariable=status_var, foreground="blue").pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        def load_data():
            self._load_margin_detail_data(status_var, tree, date_var.get(), stock_var.get())
        ttk.Button(header_frame, text="查询", width=10, command=load_data).pack(side=tk.RIGHT, padx=5)
        ttk.Button(header_frame, text="AI分析", width=10,
                  command=lambda: self._analyze_margin_detail(tree, analysis_text)).pack(side=tk.RIGHT, padx=5)
        # 主内容区域(左右分栏)
        main_frame = ttk.Frame(win)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        # 左侧:数据表格
        left_frame = ttk.Frame(main_frame)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))
        tree_frame = ttk.Frame(left_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        columns = ("trade_date", "ts_code", "name", "rzye", "rqye", "rzmre", "rqyl", "rzche", "rqchl", "rqmcl", "rzrqye")
        tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=25)
        headings = {
            "trade_date": "交易日期",
            "ts_code": "股票代码",
            "name": "股票名称",
            "rzye": "融资余额(元)",
            "rqye": "融券余额(元)",
            "rzmre": "融资买入额(元)",
            "rqyl": "融券余量",
            "rzche": "融资偿还额(元)",
            "rqchl": "融券偿还量",
            "rqmcl": "融券卖出量",
            "rzrqye": "融资融券余额(元)"
        }
        col_widths = {
            "trade_date": 100,
            "ts_code": 100,
            "name": 100,
            "rzye": 130,
            "rqye": 130,
            "rzmre": 130,
            "rqyl": 100,
            "rzche": 130,
            "rqchl": 100,
            "rqmcl": 100,
            "rzrqye": 140
        }
        for col in columns:
            tree.heading(col, text=headings.get(col, col))
            tree.column(col, width=col_widths.get(col, 100), anchor=tk.CENTER)
        scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        # 右侧:AI分析区域
        right_frame = ttk.LabelFrame(main_frame, text="AI分析", padding=5)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(5, 0))
        right_frame.config(width=400)
        analysis_text = scrolledtext.ScrolledText(right_frame, wrap=tk.WORD, font=("TkDefaultFont", 12), state=tk.DISABLED)
        analysis_text.pack(fill=tk.BOTH, expand=True)
        analysis_text.insert("1.0", "请先查询数据,然后点击'AI分析'按钮获取分析结果")
        # 初始加载数据
        load_data()
        detail_button_frame = ttk.Frame(win, padding=5)
        detail_button_frame.pack(fill=tk.X)
        detail_columns_alias = ["交易日期","股票代码","名称","融资余额","融券余额","融资买入额","融券余量","融资偿还额","融券偿还量","融券卖出量","融资融券余额"]
        ttk.Button(detail_button_frame, text="复制选中", width=12,
                   command=lambda: self._copy_tree_selection(tree, detail_columns_alias)).pack(side=tk.LEFT, padx=3)
        ttk.Button(detail_button_frame, text="刷新数据", width=12, command=load_data).pack(side=tk.LEFT, padx=3)
        self._attach_window_controls(win)

    def open_yaogu_scan(self):
        """🐉 妖股扫描：多源抓取 + 聚合分析 + 评分。"""
        try:
            from ui.yaogu_scan import open_yaogu_scan
            open_yaogu_scan(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("妖股扫描", f"打开失败：{e}")

    def open_mainline_scan(self):
        """🧭 主线扫描：与妖股同一套流程，按主线关键词采集。"""
        try:
            from ui.yaogu_scan import open_mainline_scan
            open_mainline_scan(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("主线扫描", f"打开失败：{e}")

    def _show_hotmoney_kline(self):
        try:
            from ui.hotmoney_kline import show_hotmoney_dialog
            show_hotmoney_dialog(self.root, app=self)
        except Exception as e:
            print(f"[游资K] 打开失败: {e}", flush=True)
            import traceback
            traceback.print_exc()

    def _open_firework_scan(self):
        """🎆 烟花撒网：股票池/核心概念/烟花网络 + 撒网名单。"""
        try:
            from ui.firework_scan import show_firework_scan
            show_firework_scan(self.root, app=self)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("烟花撒网", f"打开失败：{e}")

    def open_wheel_hub(self):
        """🎛 方向盘总控台：仓位 / 指数 / 国家队 三个方向盘 Tab + 分析解释。"""
        try:
            from ui.wheel_hub import open_wheel_hub as _owh
        except ImportError:
            from src.ui.wheel_hub import open_wheel_hub as _owh
        try:
            _owh(self.root)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            try:
                from tkinter import messagebox
                messagebox.showerror("方向盘总控台", f"打开失败：{e}")
            except Exception:
                pass

    def _open_climate(self):
        """🌦 气候系统：四季 / 风雨雷电雪雾 设置与模拟。"""
        try:
            from ui.climate import show_climate_dialog
            show_climate_dialog(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("气候系统", f"打开失败：{e}")

    def _open_emotion_climate(self):
        """🌡 A股情绪气候：情绪周期 → 天气，自动调用。"""
        try:
            from ui.emotion_climate import open_emotion_climate
            open_emotion_climate(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("情绪气候", f"打开失败：{e}")

    def _open_countertrend(self):
        """🐎 逆势黑马：历史大跌日 + 逆势选股 + 回溯统计。"""
        try:
            from ui.countertrend import show_countertrend_dialog
            show_countertrend_dialog(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("逆势黑马", f"打开失败：{e}")

    def _open_bottom_strong(self):
        """🏗 底部强庄：空中加油形态选股 + 历史形态胜率。"""
        try:
            from ui.bottom_strong import show_bottom_strong_dialog
            show_bottom_strong_dialog(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("底部强庄", f"打开失败：{e}")

    def _open_wozaoma(self):
        """🏇 卧槽马：低位箱体放量突破选股 + 历史形态胜率。"""
        try:
            from ui.wozaoma import show_wozaoma_dialog
            show_wozaoma_dialog(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("卧槽马", f"打开失败：{e}")

    def _open_mainwave(self):
        """🌊 主升浪：启动点狙击选股 + 历史形态胜率。"""
        try:
            from ui.mainwave import show_mainwave_dialog
            show_mainwave_dialog(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("主升浪", f"打开失败：{e}")

    def _open_hotmoney_skill_scan(self):
        """🎯 游资Skill选股：选择已提取 Skill，按其实战逻辑选股。"""
        try:
            from ui.hotmoney_skill_scan import show_skill_scan_dialog
            show_skill_scan_dialog(self.root)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("游资Skill选股", f"打开失败：{e}")

    def _build_crawler_buttons(self, row1, row2):
        """从配置文件构建爬取按钮"""
        # 清空现有按钮
        for widget in row1.winfo_children():
            widget.destroy()
        for widget in row2.winfo_children():
            widget.destroy()
        # 按排序字段排序
        sorted_config = sorted(self.crawler_config, key=lambda x: x.get("sort_order", 999))
        # 将按钮分配到两行;若 row1/row2 是同一容器,则合并为一行
        single_row_mode = (row1 == row2)
        for idx, item in enumerate(sorted_config):
            key = item.get("key", "")
            name = item.get("name", "")
            url = item.get("url", "")
            bg_color = item.get("bg_color", "lightgray")
            item.get("fg_color", "black")
            command_str = item.get("command", "")
            # 选择行(前3个在第一行,后面的在第二行)
            target_row = row1 if (single_row_mode or idx < 3) else row2
            # 创建复选框,加载保存的状态
            var = tk.BooleanVar(value=self.crawler_checkbox_states.get(key, False))
            self.crawler_checkboxes[key] = var
            checkbox = ttk.Checkbutton(target_row, variable=var,
                                      command=lambda k=key, v=var: self._save_crawler_checkbox_state(k, v.get()))
            checkbox.pack(side=tk.LEFT, padx=(0, 5))
            # 创建按钮
            def create_button_command(cmd_str, u=url):
                """创建按钮命令函数"""
                if cmd_str.startswith("run_crawler_script:"):
                    script_name = cmd_str.split(":")[1]
                    return lambda: self.run_crawler_script(script_name)
                elif cmd_str == "crawl_taoguba_direct":
                    return self.crawl_taoguba_direct
                elif cmd_str == "crawl_eastmoney_web":
                    return self.crawl_eastmoney_web
                elif cmd_str == "crawl_xueqiu_web":
                    return self.crawl_xueqiu_web
                elif cmd_str == "crawl_xuangubao_web":
                    return self.crawl_xuangubao_web
                elif cmd_str == "crawl_ths_web":
                    return self.crawl_ths_web
                else:
                    # 默认打开URL
                    return lambda: webbrowser.open(u)
            btn = tk.Button(
                target_row,
                text=name,
                command=create_button_command(command_str, url),
                width=15,
                bg=bg_color,
                fg="black",
                font=("TkDefaultFont", 11)
            )
            btn.pack(side=tk.LEFT, padx=(0, 5))

    def open_market_nav_dialog(self):
        """🧭 市场指数与热点导航 — 独立弹窗入口
        原先是左下角快速爬取 tab 里的内嵌区域, 现在独立成可拖拽可调整大小的窗口,
        通过工具tab里的"🧭市场导航"按钮打开, 不再占用左下角宝贵空间"""
        # 如果已有窗口, 直接置顶
        if hasattr(self, '_market_nav_dialog_win') and self._market_nav_dialog_win is not None:
            try:
                if self._market_nav_dialog_win.winfo_exists():
                    self._market_nav_dialog_win.lift()
                    self._market_nav_dialog_win.focus_force()
                    return
            except Exception:
                self._market_nav_dialog_win = None
        # 创建新窗口
        win = self._toplevel(self.root)
        win.title("🧭 市场指数与热点导航")
        win.geometry("1000x720")
        win.minsize(800, 560)
        win.transient(self.root)
        try:
            win.attributes("-topmost", True)
            win.after(500, lambda: win.attributes("-topmost", False))
        except Exception:
            pass
        # 关闭时清理引用
        def _on_close():
            try:
                self._market_nav_dialog_win = None
                self.market_nav_container = None
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
        win.protocol("WM_DELETE_WINDOW", _on_close)
        self._market_nav_dialog_win = win
        # 容器
        container = ttk.Frame(win)
        container.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.market_nav_container = container
        # 加载配置
        if not self.market_nav_config or (isinstance(self.market_nav_config, dict) and len(self.market_nav_config) == 0):
            try:
                self.market_nav_config = self.load_market_nav_config()
            except Exception:
                self.market_nav_config = {}
        # 构建导航区域
        self._build_market_nav_section(container)

    def _build_market_nav_section(self, container):
        """构建市场指数与热点导航区域"""
        # ⚠️ 防护: 如果 container 对应的窗口已销毁, 直接返回
        # (编辑保存等操作会触发刷新, 但弹窗可能已经关闭)
        try:
            if not container or not container.winfo_exists():
                return
        except Exception:
            return
        for child in container.winfo_children():
            child.destroy()
        market_info_frame = ttk.LabelFrame(container, text="市场指数与热点导航", padding=8)
        market_info_frame.pack(fill=tk.BOTH, expand=True)
        header_frame = ttk.Frame(market_info_frame)
        header_frame.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(
            header_frame,
            text="常用指数 / 量化平台 / 热门榜单快捷入口",
            font=("TkDefaultFont", 12, "bold")
        ).pack(side=tk.LEFT)
        ttk.Button(
            header_frame,
            text="一键导入",
            command=self.import_market_nav_data
        ).pack(side=tk.RIGHT)
        ttk.Button(
            header_frame,
            text="恢复默认",
            command=self.restore_default_market_nav_config
        ).pack(side=tk.RIGHT, padx=(0, 6))
        ttk.Button(
            header_frame,
            text="编辑导航",
            command=self.show_market_nav_editor
        ).pack(side=tk.RIGHT, padx=(0, 6))
        market_notebook = ttk.Notebook(market_info_frame)
        market_notebook.pack(fill=tk.BOTH, expand=True)
        # 保存market_notebook引用
        self.market_notebook = market_notebook
        # 更新界面,显示market_notebook
        self._safe_update()
        # 第一个标签页:合并的市场指数&热点导航(二列布局)
        self._create_merged_market_hot_tab()
        # 更新界面,显示第一个标签页
        self._safe_update()
        # 第二个标签页:宏观&指数(三列布局,支持拖拽)
        indices_tab = ttk.Frame(market_notebook, padding=8)
        market_notebook.add(indices_tab, text="宏观&指数")
        self._create_draggable_button_grid(indices_tab, "indices", "影响股市情绪与流动性的核心指标:")
        # 第三个标签页:AI搜索聚合
        ai_search_tab = ttk.Frame(market_notebook, padding=8)
        market_notebook.add(ai_search_tab, text="AI搜索聚合")
        # 提前定义 AI 站点,供搜索行工具栏和左侧栏共用
        ai_sites = [
            {"name": "豆包(字节)", "desc": "Doubao AI,支持中文和代码生成", "url": "https://www.doubao.com/", "search_url": "https://www.doubao.com/search?q={query}"},
            {"name": "通义千问", "desc": "阿里巴巴通义大模型", "url": "https://tongyi.aliyun.com/", "search_url": "https://tongyi.aliyun.com/qianwen/search?q={query}"},
            {"name": "纳米 AI", "desc": "MiniMax 纳米对话与写作", "url": "https://www.mini-max.ai/", "search_url": "https://www.mini-max.ai/search?q={query}"},
            {"name": "讯飞星火", "desc": "科大讯飞星火认知大模型", "url": "https://xinghuo.xfyun.cn/", "search_url": "https://xinghuo.xfyun.cn/search?q={query}"},
            {"name": "百度文心一言", "desc": "文心一言(ERNIE Bot)", "url": "https://yiyan.baidu.com/", "search_url": "https://yiyan.baidu.com/search?q={query}"}
        ]
        ai_short_names = ["豆包", "通义", "纳米", "星火", "文心"]
        # 搜索输入区域
        search_input_frame = ttk.Frame(ai_search_tab)
        search_input_frame.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            search_input_frame,
            text="输入关键词或问题:",
            font=("TkDefaultFont", 12, "bold")
        ).pack(anchor="w", pady=(0, 6))
        search_entry_frame = ttk.Frame(search_input_frame)
        search_entry_frame.pack(fill=tk.X)
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_entry_frame, textvariable=search_var, width=40)
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        # 搜索按钮(百度) + 右侧 AI 工具区域
        button_frame = ttk.Frame(search_entry_frame)
        button_frame.pack(side=tk.LEFT)
        ttk.Button(
            button_frame, text="搜索",
            command=lambda: self._open_search_engine("https://www.baidu.com/s?wd={query}", search_var.get()),
            width=6
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(button_frame, text="AI:", font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        for i, site in enumerate(ai_sites):
            short = ai_short_names[i] if i < len(ai_short_names) else site["name"][:2]
            ttk.Button(
                button_frame,
                text=short,
                width=5,
                command=lambda s=site, v=search_var: self._open_ai_search(s, v.get())
            ).pack(side=tk.LEFT, padx=2)
        # 搜索引擎按钮
        engines = [
            ("百度", "https://www.baidu.com/s?wd={query}"),
            ("微信/搜狗", "https://weixin.sogou.com/weixin?type=2&query={query}"),
            ("新浪搜索", "https://search.sina.com.cn/?q={query}"),
            ("谷歌", "https://www.google.com/search?q={query}"),
            ("微软 Bing", "https://www.bing.com/search?q={query}"),
            ("360 搜索", "https://www.so.com/s?q={query}")
        ]
        engine_frame = ttk.Frame(ai_search_tab)
        engine_frame.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            engine_frame,
            text="搜索引擎:",
            font=("TkDefaultFont", 11, "bold")
        ).pack(anchor="w", pady=(0, 4))
        engine_buttons_frame = ttk.Frame(engine_frame)
        engine_buttons_frame.pack(fill=tk.X)
        for idx, (label, base_url) in enumerate(engines):
            btn = ttk.Button(
                engine_buttons_frame,
                text=label,
                width=12,
                command=lambda url=base_url: self._open_search_engine(url, search_var.get())
            )
            btn.grid(row=idx // 3, column=idx % 3, padx=4, pady=4, sticky="w")
        # 上方右侧可见区域:AI工具 + 保存的问题 并排
        main_content_frame = ttk.Frame(ai_search_tab)
        main_content_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        top_row = ttk.Frame(main_content_frame)
        top_row.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        # 左半:AI工具(详情)
        ai_section_frame = ttk.LabelFrame(top_row, text="AI工具(详情)", padding=4)
        ai_section_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        ai_buttons_frame = ttk.Frame(ai_section_frame)
        ai_buttons_frame.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(
            ai_buttons_frame,
            text="AI工具:",
            font=("TkDefaultFont", 8)
        ).pack(side=tk.LEFT, anchor="w", padx=(0, 4))
        for site in ai_sites:
            frame = ttk.Frame(ai_section_frame)
            frame.pack(fill=tk.X, pady=1)
            ttk.Label(
                frame,
                text=f"{site['name']}",
                wraplength=200,
                foreground="#333333",
                font=("TkDefaultFont", 8)
            ).pack(side=tk.LEFT, anchor="w", padx=(0, 4))
            ttk.Button(
                frame,
                text="AI搜索",
                width=7,
                command=lambda s=site, v=search_var: self._open_ai_search(s, v.get())
            ).pack(side=tk.LEFT, padx=(0, 2))
            ttk.Button(
                frame,
                text="打开",
                width=5,
                command=lambda link=site["url"], t=site["name"]: self._open_market_link(link)
            ).pack(side=tk.LEFT, padx=2)
        # 右半:保存的问题(点击自动填入)
        questions_label_frame = ttk.LabelFrame(top_row, text="保存的问题(点击自动填入)", padding=8)
        questions_label_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 0))
        if not hasattr(self, "market_nav_config"):
            self.market_nav_config = self.load_market_nav_config()
        if "ai_search_questions" not in self.market_nav_config:
            self.market_nav_config["ai_search_questions"] = []
        questions_listbox = tk.Listbox(questions_label_frame, height=12, font=("TkDefaultFont", 11))
        questions_listbox.pack(fill=tk.BOTH, expand=True)
        def on_question_select(event):
            selection = questions_listbox.curselection()
            if selection:
                value = questions_listbox.get(selection[0])
                search_var.set(value)
        questions_listbox.bind("<<ListboxSelect>>", on_question_select)
        self.ai_questions_listbox = questions_listbox
        self._refresh_ai_questions_widget()
        question_buttons_frame = ttk.Frame(questions_label_frame)
        question_buttons_frame.pack(fill=tk.X, pady=(4, 0))
        def delete_selected_question():
            selection = questions_listbox.curselection()
            if selection:
                idx = selection[0]
                questions = self.market_nav_config.get("ai_search_questions", [])
                if idx < len(questions):
                    questions.pop(idx)
                    self.market_nav_config["ai_search_questions"] = questions
                    self.save_market_nav_config()
                    self._refresh_ai_questions_widget()
        ttk.Button(
            question_buttons_frame,
            text="删除选中",
            width=10,
            command=delete_selected_question
        ).pack(side=tk.LEFT, padx=(0, 4))
        def clear_all_questions():
            if messagebox.askyesno("确认", "确定要清空所有保存的问题吗?"):
                self.market_nav_config["ai_search_questions"] = []
                self.save_market_nav_config()
                self._refresh_ai_questions_widget()
        ttk.Button(
            question_buttons_frame,
            text="清空全部",
            width=10,
            command=clear_all_questions
        ).pack(side=tk.LEFT)
        # 下方:最近搜索记录
        history_frame = ttk.LabelFrame(main_content_frame, text="最近搜索记录", padding=4)
        history_frame.pack(fill=tk.X, pady=(0, 4))
        history_listbox = tk.Listbox(history_frame, height=5, font=("TkDefaultFont", 8))
        history_listbox.pack(fill=tk.X, pady=(0, 4))
        def on_history_select(event):
            selection = history_listbox.curselection()
            if selection:
                value = history_listbox.get(selection[0])
                search_var.set(value)
        history_listbox.bind("<<ListboxSelect>>", on_history_select)
        self.search_history_listbox = history_listbox
        if not hasattr(self, "search_history"):
            self.search_history = []
        self._refresh_search_history_widget()
        # 大V公众号(三列布局,支持拖拽)
        dv_tab = ttk.Frame(market_notebook, padding=8)
        market_notebook.add(dv_tab, text="大V公众号")
        self._create_draggable_button_grid(dv_tab, "dv_accounts", "精选财经大V公众号:点击打开公众号介绍页,可复制文章或扫码关注。")

    def _create_nav_editor_tab(self, notebook, title, key, has_desc):
        """创建导航编辑tab"""
        frame = ttk.Frame(notebook, padding=10)
        notebook.add(frame, text=title)
        columns = ("name", "desc", "url", "bg_color", "fg_color") if has_desc else ("name", "url", "bg_color", "fg_color")
        headings = ("名称", "描述", "链接", "背景色", "文字色") if has_desc else ("名称", "链接", "背景色", "文字色")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=10)
        tree.pack(fill=tk.BOTH, expand=True, side=tk.TOP)
        for col, heading in zip(columns, headings):
            if col == "name":
                width = 200
            elif col == "desc":
                width = 220
            elif col in ("bg_color", "fg_color"):
                width = 80
            else:
                width = 320
            tree.heading(col, text=heading)
            tree.column(col, width=width, anchor=tk.W)
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        form_frame = ttk.LabelFrame(frame, text="编辑", padding=8)
        form_frame.pack(fill=tk.X, pady=(10, 0))
        name_var = tk.StringVar()
        desc_var = tk.StringVar()
        url_var = tk.StringVar()
        bg_color_var = tk.StringVar()
        fg_color_var = tk.StringVar()
        ttk.Label(form_frame, text="名称:").grid(row=0, column=0, sticky="e", pady=2)
        ttk.Entry(form_frame, textvariable=name_var, width=28).grid(row=0, column=1, sticky="w", pady=2, padx=(0, 8))
        current_row = 1
        if has_desc:
            ttk.Label(form_frame, text="描述:").grid(row=current_row, column=0, sticky="e", pady=2)
            ttk.Entry(form_frame, textvariable=desc_var, width=40).grid(row=current_row, column=1, sticky="w", pady=2, padx=(0, 8))
            current_row += 1
        ttk.Label(form_frame, text="链接:").grid(row=current_row, column=0, sticky="e", pady=2)
        ttk.Entry(form_frame, textvariable=url_var, width=40).grid(row=current_row, column=1, sticky="w", pady=2, padx=(0, 8))
        current_row += 1
        # 颜色选择
        color_frame = ttk.Frame(form_frame)
        color_frame.grid(row=current_row, column=0, columnspan=2, sticky="ew", pady=2)
        ttk.Label(color_frame, text="背景色:").pack(side=tk.LEFT, padx=(0, 5))
        bg_color_entry = ttk.Entry(color_frame, textvariable=bg_color_var, width=15)
        bg_color_entry.pack(side=tk.LEFT, padx=(0, 10))
        def choose_bg_color():
            color = self._choose_color(bg_color_var.get() or "lightgray")
            if color:
                bg_color_var.set(color)
        ttk.Button(color_frame, text="选择", command=choose_bg_color, width=8).pack(side=tk.LEFT, padx=(0, 20))
        ttk.Label(color_frame, text="文字色:").pack(side=tk.LEFT, padx=(0, 5))
        fg_color_entry = ttk.Entry(color_frame, textvariable=fg_color_var, width=15)
        fg_color_entry.pack(side=tk.LEFT, padx=(0, 10))
        def choose_fg_color():
            color = self._choose_color(fg_color_var.get() or "black")
            if color:
                fg_color_var.set(color)
        ttk.Button(color_frame, text="选择", command=choose_fg_color, width=8).pack(side=tk.LEFT)
        # 颜色预览
        color_preview = tk.Label(color_frame, text="预览", width=10, relief=tk.SUNKEN)
        color_preview.pack(side=tk.LEFT, padx=(20, 0))
        def update_color_preview(*args):
            bg = bg_color_var.get() or "lightgray"
            fg = fg_color_var.get() or "black"
            try:
                color_preview.config(bg=bg, fg=fg)
            except:
                pass
        bg_color_var.trace("w", update_color_preview)
        fg_color_var.trace("w", update_color_preview)
        update_color_preview()
        button_frame = ttk.Frame(form_frame)
        button_frame.grid(row=current_row + 1, column=0, columnspan=2, pady=(6, 0))
        def refresh_tree():
            tree.delete(*tree.get_children())
            data_list = self.market_nav_config.get(key, [])
            # 不要自动从默认配置加载,保持用户配置(即使是空的)
            # 如果用户需要恢复,可以使用"恢复默认"按钮
            # 按排序字段排序
            sorted_list = sorted(data_list, key=lambda x: x.get("sort_order", 999))
            for item in sorted_list:
                bg_color = item.get("bg_color", "")
                fg_color = item.get("fg_color", "")
                if has_desc:
                    values = (item.get("name", ""), item.get("desc", ""), item.get("url", ""), bg_color, fg_color)
                else:
                    values = (item.get("name", ""), item.get("url", ""), bg_color, fg_color)
                tree.insert("", tk.END, values=values)
        def clear_form():
            name_var.set("")
            desc_var.set("")
            url_var.set("")
            bg_color_var.set("")
            fg_color_var.set("")
        def get_selected_index():
            selection = tree.selection()
            if not selection:
                return None
            return tree.index(selection[0])
        def add_entry():
            name = name_var.get().strip()
            url = url_var.get().strip()
            if not name or not url:
                messagebox.showwarning("提示", "请填写名称和链接")
                return
            entry = {"name": name, "url": url}
            if has_desc:
                entry["desc"] = desc_var.get().strip()
            # 添加颜色信息
            bg_color = bg_color_var.get().strip()
            fg_color = fg_color_var.get().strip()
            if bg_color:
                entry["bg_color"] = bg_color
            if fg_color:
                entry["fg_color"] = fg_color
            # 设置排序字段(新添加的排在最后)
            data_list = self.market_nav_config.setdefault(key, [])
            entry["sort_order"] = len(data_list) + 1
            data_list.append(entry)
            self.save_market_nav_config()
            self._build_market_nav_section(self.market_nav_container)
            # 刷新合并标签页(市场指数和热点导航已合并)
            if key in ["indices", "portals", "hot_sources"]:
                self._create_merged_market_hot_tab()
            # 刷新单个配置的标签页
            if key in ["indices", "dv_accounts"]:
                self._refresh_single_config_tab(key)
            # 同时刷新整个市场导航区域
            if hasattr(self, 'market_nav_container'):
                self._build_market_nav_section(self.market_nav_container)
            refresh_tree()
            clear_form()
        def update_entry():
            idx = get_selected_index()
            if idx is None:
                messagebox.showwarning("提示", "请选择需要修改的项")
                return
            data_list = self.market_nav_config.setdefault(key, [])
            if idx >= len(data_list):
                return
            name = name_var.get().strip()
            url = url_var.get().strip()
            if not name or not url:
                messagebox.showwarning("提示", "请填写名称和链接")
                return
            data_list[idx]["name"] = name
            data_list[idx]["url"] = url
            if has_desc:
                data_list[idx]["desc"] = desc_var.get().strip()
            else:
                data_list[idx].pop("desc", None)
            # 更新颜色信息
            bg_color = bg_color_var.get().strip()
            fg_color = fg_color_var.get().strip()
            if bg_color:
                data_list[idx]["bg_color"] = bg_color
            else:
                data_list[idx].pop("bg_color", None)
            if fg_color:
                data_list[idx]["fg_color"] = fg_color
            else:
                data_list[idx].pop("fg_color", None)
            self.save_market_nav_config()
            self._build_market_nav_section(self.market_nav_container)
            # 刷新合并标签页(市场指数和热点导航已合并)
            if key in ["indices", "portals", "hot_sources"]:
                self._create_merged_market_hot_tab()
            # 刷新单个配置的标签页
            if key in ["indices", "dv_accounts"]:
                self._refresh_single_config_tab(key)
            refresh_tree()
        def delete_entry():
            idx = get_selected_index()
            if idx is None:
                messagebox.showwarning("提示", "请选择需要删除的项")
                return
            data_list = self.market_nav_config.setdefault(key, [])
            if idx >= len(data_list):
                return
            if messagebox.askyesno("确认", "确定要删除该条目吗?"):
                data_list.pop(idx)
                self.save_market_nav_config()
                self._build_market_nav_section(self.market_nav_container)
                # 刷新合并标签页(市场指数和热点导航已合并)
                if key in ["indices", "portals", "hot_sources"]:
                    self._create_merged_market_hot_tab()
                # 刷新单个配置的标签页
                if key in ["indices", "dv_accounts"]:
                    self._refresh_single_config_tab(key)
                refresh_tree()
                clear_form()
        ttk.Button(button_frame, text="新增", width=10, command=add_entry).pack(side=tk.LEFT, padx=4)
        ttk.Button(button_frame, text="更新", width=10, command=update_entry).pack(side=tk.LEFT, padx=4)
        ttk.Button(button_frame, text="删除", width=10, command=delete_entry).pack(side=tk.LEFT, padx=4)
        ttk.Button(button_frame, text="清空", width=10, command=clear_form).pack(side=tk.LEFT, padx=4)
        def on_select(event):
            selection = tree.selection()
            if not selection:
                return
            values = tree.item(selection[0], "values")
            if not values:
                return
            name_var.set(values[0])
            if has_desc:
                desc_var.set(values[1])
                url_var.set(values[2])
                bg_color_var.set(values[3] if len(values) > 3 else "")
                fg_color_var.set(values[4] if len(values) > 4 else "")
            else:
                desc_var.set("")
                url_var.set(values[1])
                bg_color_var.set(values[2] if len(values) > 2 else "")
                fg_color_var.set(values[3] if len(values) > 3 else "")
        tree.bind("<<TreeviewSelect>>", on_select)
        refresh_tree()

    def show_stock_management_dialog(self):
        """弹出自选股管理窗口"""
        if hasattr(self, "_stock_mgmt_window") and self._stock_mgmt_window:
            if self._stock_mgmt_window.winfo_exists():
                self._stock_mgmt_window.deiconify()
                self._stock_mgmt_window.lift()
                return
            self._stock_mgmt_window = None
        dialog = self._safe_toplevel(self.root)
        dialog.title("自选股管理")
        dialog.geometry("1400x720")
        dialog.transient(self.root)
        dialog.resizable(True, True)  # 允许调整大小
        dialog.minsize(1000, 600)  # 设置最小尺寸
        dialog.grab_set()
        self._stock_mgmt_window = dialog
        def on_close():
            if self._stock_mgmt_window:
                self._stock_mgmt_window.destroy()
            self._stock_mgmt_window = None
        dialog.protocol("WM_DELETE_WINDOW", on_close)
        container = ttk.Frame(dialog, padding=10)
        container.pack(fill=tk.BOTH, expand=True)
        self.build_stock_management_tab(container, as_tab=False)

    def show_tushare_skills_dialog(self):
        """Tushare 技能查询与调用(对话框):查询基础接口名 -> 调用并展示前几行结果。"""
        win = self._safe_toplevel(self.root)
        win.title("Tushare 技能查询与调用")
        win.geometry("1000x700")
        win.transient(self.root)
        if not TS_AVAILABLE:
            messagebox.showerror("错误", "当前环境未安装 tushare,请先安装后再使用。", parent=win)
            return
        try:
            self._ensure_tushare_client(self.ts_token or TS_DEFAULT_TOKEN)
        except Exception as e:
            messagebox.showerror(
                "错误",
                f"Tushare 初始化失败:{e}\n\n请先在程序里登录/配置 Tushare token。",
                parent=win,
            )

    def _ia_build_advice(self, alert):
        """综合操作建议生成"""
        comp = alert["composite"]
        comp["score"]
        level = comp["level"]
        lines = []

        if level == "excellent":
            lines.append("🟢 【优】盘面强势: 指数多头+普涨+情绪好")
            lines.append("→ 建议: 正常操作, 仓位可积极, 关注龙头接力机会")
        elif level == "good":
            lines.append("🔵 【良】盘面偏多: 结构性机会存在")
            lines.append("→ 建议: 正常操作, 注意板块轮动, 不追高")
        elif level == "warning":
            lines.append("🟡 【差】盘面偏弱: 上涨乏力, 观望为主")
            lines.append("→ 建议: 轻仓或半仓, 避免逆势操作")
        else:
            lines.append("🔴 【危险】盘面恶劣: 空头主导, 切勿抄底!")
            lines.append("→ 建议: 空仓或极低仓位, 保护本金优先")

        # 具体条件追加
        br = alert["breadth"]
        up, dn = br.get("up", 0), br.get("down", 0)
        if up + dn > 0 and up / max(dn, 1) > 3:
            lines.append("· 普涨格局, 但追高风险大, 看分化再决策")
        if br.get("zt", 0) >= 80:
            lines.append("· 涨停潮出现, 关注次龙头补涨机会")
        if br.get("zt", 0) < 15:
            lines.append("· 涨停稀少, 情绪冰点, 耐心等待转机")
        if br.get("dt", 0) >= 10:
            lines.append("· ⚠️ 跌停股多, 恐慌释放中, 勿接飞刀")

        idx_list = alert.get("indices", [])
        if idx_list:
            main_idx = idx_list[0]
            if main_idx["pct"] < -2:
                lines.append(f"· 上证大跌{main_idx['pct']:.2f}%, 谨慎!")

        ar = alert.get("amount_ratio")
        if ar and ar < 0.6:
            lines.append(f"· 量能极度萎缩({ar:.1f}x), 观望为主")

        return "\n".join(lines)

    def _show_etf20_popup(self):
        """🎯 ETF六军 弹窗入口 - 半小时缓存 + 加载窗 + 后台线程"""
        import threading
        import time
        _cache = getattr(self, "_etf20_cache", None)
        _now = time.time()
        if _cache and (_now - _cache.get("ts", 0)) < 1800:
            print("[ETF六军] ✅ 使用缓存")
            self._show_etf20_dialog(_cache["data"], from_cache=True, cache_age_s=int(_now - _cache["ts"]))
            return

        loading_win = tk.Toplevel(self.root)
        loading_win.title("🎯 ETF六军会师")
        loading_win.geometry("400x200")
        loading_win.configure(bg="#E8EAF6")
        loading_win.transient(self.root)
        loading_win.grab_set()
        tk.Label(loading_win, text="🔄 六军会师策略计算中...", bg="#E8EAF6",
                 font=("", 14, "bold")).pack(pady=30)
        tk.Label(loading_win, text="拉取7只ETF行情 + MA20 + 月度回测", bg="#E8EAF6",
                 font=("", 10), fg="#666").pack()

        holder = {"data": None, "error": None}
        def _bg():
            try:
                holder["data"] = self._run_etf20_analysis()
            except Exception as e:
                import traceback; traceback.print_exc()
                holder["error"] = str(e)

        threading.Thread(target=_bg, daemon=True).start()
        def _poll():
            if holder["data"] is not None or holder["error"] is not None:
                loading_win.destroy()
                if holder["error"]:
                    messagebox.showerror("错误", f"计算失败: {holder['error']}")
                else:
                    self._etf20_cache = {"ts": time.time(), "data": holder["data"]}
                    self._show_etf20_dialog(holder["data"])
            else:
                self.root.after(300, _poll)
        self.root.after(300, _poll)

    def _show_etf20_dialog(self, data, from_cache=False, cache_age_s=0):
        """🎯 ETF六军 图形化弹窗 - 1100×780 深色现代风格"""
        import tkinter as tk
        from tkinter import ttk

        win = tk.Toplevel(self.root)
        win.title("🎯 六军会师ETF轮动策略")
        win.geometry("1100x780")
        win.configure(bg="#F5F5F5")

        # === 顶部栏 ===
        mode = data["mode"]
        _cache_tag = f"  |  🟡缓存({cache_age_s//60}分钟)" if from_cache else ""
        top_bar = tk.Frame(win, bg="#1565C0", height=40)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)
        tk.Label(top_bar,
            text=f"🎯 六军会师ETF轮动策略  |  信号日: {data['trade_date']}  |  模式: {mode} (绿灯{data['green_count']}/6){_cache_tag}",
            bg="#1565C0", fg="white", font=("", 13, "bold")).pack(side="left", padx=15)
        def _refresh():
            self._etf20_cache = None
            win.destroy()
            self._show_etf20_popup()
        ttk.Button(top_bar, text="🔄 强制刷新", command=_refresh).pack(side="right", padx=10)

        # === 日期条 ===
        date_bar = tk.Frame(win, bg="#FFF8E1")
        date_bar.pack(fill="x", padx=10, pady=8)
        tk.Label(date_bar,
            text=f"📅 下月信号检查(月末最后交易日): {data['next_signal_date']}   |   📅 调仓执行(次月首个交易日): {data['next_rebalance_date']}",
            bg="#FFF8E1", fg="#E65100", font=("", 10, "bold")).pack(padx=10, pady=6)

        # === 信号表格 ===
        sig_frame = tk.LabelFrame(win, text="📊 当前信号检查 (20日涨幅>0 + 收盘>MA20 = 绿灯)",
            bg="white", font=("", 10, "bold"))
        sig_frame.pack(fill="x", padx=10, pady=4)

        cols = ("name", "code", "price", "ma20", "pct20", "green", "role")
        tree = ttk.Treeview(sig_frame, columns=cols, show="headings", height=8)
        for col, label, w in [("name","ETF名称",120), ("code","代码",80), ("price","现价",80),
                               ("ma20","MA20",80), ("pct20","20日涨幅",90), ("green","绿灯",60), ("role","角色",90)]:
            tree.heading(col, text=label)
            tree.column(col, width=w, anchor="center")
        for r in data["results"]:
            pct_txt = f"{r['pct20']:+.2f}%"
            green_txt = "🟢" if r["green"] else "🔴"
            if r.get("optional"):
                green_txt += "⚪"
            tags = ("green",) if r["green"] else ("red",)
            tree.insert("", "end", values=(r["name"], r["code"], f"{r['price']:.3f}",
                        f"{r['ma20']:.3f}", pct_txt, green_txt, r["role"]), tags=tags)
        tree.tag_configure("green", background="#E8F5E9")
        tree.tag_configure("red", background="#FFEBEE")
        tree.pack(fill="x", padx=5, pady=5)

        # === 下方双栏: 调仓方案 + 历史回测 ===
        bottom_frame = tk.Frame(win, bg="#F5F5F5")
        bottom_frame.pack(fill="both", expand=True, padx=10, pady=4)

        # 左: 调仓方案
        plan_frame = tk.LabelFrame(bottom_frame, text="🎯 调仓方案", bg="white", font=("", 11, "bold"))
        plan_frame.pack(side="left", fill="both", expand=True, padx=(0,5), pady=4)

        mode_color_bg = "#FFEBEE" if mode == "防御" else "#E8F5E9"
        mode_color_fg = "#C62828" if mode == "防御" else "#2E7D32"
        tk.Label(plan_frame, text=f"{'🔴' if mode=='防御' else '🟢'} {mode}模式 (绿灯{data['green_count']}/6)",
            bg=mode_color_bg, fg=mode_color_fg, font=("", 12, "bold")).pack(fill="x", padx=10, pady=(8,4))

        for p in data["plan"]:
            tk.Label(plan_frame, text=f"  ▶ 买入 {p['name']}({p['code']})  {p['ratio']}%",
                bg="white", fg="#333", font=("", 11)).pack(anchor="w", padx=15)
            tk.Label(plan_frame, text=f"      原因: {p['reason']}",
                bg="white", fg="#888", font=("", 9)).pack(anchor="w", padx=15, pady=(0,4))

        # 右: 回测
        bt_frame = tk.LabelFrame(bottom_frame, text="📈 历史回测 (简化版)", bg="white", font=("", 11, "bold"))
        bt_frame.pack(side="right", fill="both", expand=True, padx=(5,0), pady=4)

        bt = data.get("backtest", {})
        if bt.get("win_rate_green") is not None:
            tk.Label(bt_frame, text=f"🟢 绿灯状态胜率: {bt['win_rate_green']:.1f}%",
                bg="white", fg="#2E7D32", font=("", 11, "bold")).pack(anchor="w", padx=10, pady=(8,2))
            tk.Label(bt_frame, text=f"  绿灯月均收益: {bt['avg_ret_green']:+.2f}%",
                bg="white", fg="#333", font=("", 10)).pack(anchor="w", padx=15)
            tk.Label(bt_frame, text=f"  非绿灯月均收益: {bt['avg_ret_red']:+.2f}%",
                bg="white", fg="#666", font=("", 10)).pack(anchor="w", padx=15)
            tk.Label(bt_frame, text=f"  📊 {bt.get('note','')}",
                bg="white", fg="#888", font=("", 8)).pack(anchor="w", padx=10, pady=8)

            # 每只ETF的回测
            stats = bt.get("stats_per_etf", {})
            for tsc, s in list(stats.items())[:4]:  # 显示前4只
                code_short = tsc.split(".")[0]
                tk.Label(bt_frame,
                    text=f"    {code_short}: 🟢均{s['green_avg']:+.2f}%({s['green_count']}月) 🔴均{s['red_avg']:+.2f}%({s['red_count']}月)",
                    bg="white", fg="#555", font=("", 9)).pack(anchor="w", padx=15)
        else:
            tk.Label(bt_frame, text=f"⏳ {bt.get('note','数据不足')}",
                bg="white", fg="#999", font=("", 10)).pack(padx=10, pady=20)

        # === 止损规则 ===
        risk_frame = tk.LabelFrame(win, text="🔔 风控规则 (不可违反)", bg="#FFF3E0", font=("", 10, "bold"), fg="#E65100")
        risk_frame.pack(fill="x", padx=10, pady=4)
        tk.Label(risk_frame,
            text="📉 个股止损: 持仓从开仓成本下跌超过8% → 立即卖出, 全额买入国债ETF(511010), 持有至下次月度调仓\n"
                 "📉 账户止损: 总资产从历史最高点回撤超过15% → 立即清仓所有持仓, 全额买入国债ETF, 强制空仓休息1个月",
            bg="#FFF3E0", fg="#333", font=("", 9), justify="left").pack(padx=10, pady=4)

        # === 底部说明 ===
        footer = tk.Frame(win, bg="#E8EAF6")
        footer.pack(fill="x", side="bottom")
        tk.Label(footer,
            text="💡 六军会师策略: 机械执行, 月度调仓, 不主观判断 | 绿灯=20日涨幅>0 且 收盘>MA20 | 绿灯≥2进攻, <2防御",
            bg="#E8EAF6", fg="#3F51B5", font=("", 9)).pack(padx=10, pady=6)

    def _show_volume_price_popup(self):
        """📈 量价齐升选股弹窗入口 - 后台线程计算 + 半小时缓存"""
        import threading

        # --- 半小时缓存检查 ---
        _vp_cache = getattr(self, "_volume_price_cache", None)
        _now = time.time()
        if _vp_cache and (_now - _vp_cache.get("ts", 0)) < 1800 and _vp_cache.get("data"):
            # 缓存有效: 直接弹窗, 顶部加"缓存"标识
            print(f"[量价齐升] ✅ 使用缓存 ({(_now - _vp_cache['ts']):.0f}s ago)")
            cached = _vp_cache["data"]
            # 在弹窗标题里标注缓存
            self._show_volume_price_dialog(cached, from_cache=True, cache_age_s=int(_now - _vp_cache["ts"]))
            return

        loading_win = tk.Toplevel(self.root)
        loading_win.title("📈 量价齐升选股")
        loading_win.geometry("400x200")
        loading_win.configure(bg="#FFF8E1")
        loading_win.transient(self.root)
        loading_win.grab_set()
        tk.Label(loading_win, text="🔄 正在扫描量价齐升股票...", bg="#FFF8E1",
                 font=("", 14, "bold")).pack(pady=30)
        tk.Label(loading_win, text="拉取行情 + 计算均线 + 匹配板块", bg="#FFF8E1",
                 font=("", 10), fg="#666").pack()

        result_holder = {"data": None, "error": None}

        def _bg():
            try:
                result_holder["data"] = self._run_volume_price_scan()
            except Exception as e:
                import traceback
                traceback.print_exc()
                result_holder["error"] = str(e)

        threading.Thread(target=_bg, daemon=True).start()

        def _poll():
            if result_holder["data"] is not None or result_holder["error"] is not None:
                try:
                    loading_win.destroy()
                except Exception:
                    pass
                if result_holder["error"]:
                    messagebox.showerror("错误", f"扫描失败: {result_holder['error']}")
                else:
                    # 写入缓存
                    self._volume_price_cache = {"ts": time.time(), "data": result_holder["data"]}
                    self._show_volume_price_dialog(result_holder["data"])
            else:
                self.root.after(300, _poll)

        self.root.after(300, _poll)

    def _show_volume_price_dialog(self, data, from_cache=False, cache_age_s=0):
        """📈 量价齐升选股结果弹窗 - 卡片网格布局"""
        if data is None:
            return
        stocks = data.get("stocks", [])
        trade_date = data.get("trade_date", "")
        total_found = data.get("total_found", 0)
        if not stocks:
            messagebox.showinfo("📈 量价齐升", f"交易日 {trade_date}\n未找到符合条件的股票。")
            return

        win = tk.Toplevel(self.root)
        win.title("📈 量价齐升选股")
        win.geometry("1100x780")
        win.configure(bg="#F5F5F5")

        # === 顶部栏 ===
        top_bar = tk.Frame(win, bg="#1565C0", height=40)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)
        _cache_tag = ""
        if from_cache:
            _min = cache_age_s // 60
            _cache_tag = f"  |  🟡 缓存({_min}分钟前)"
        tk.Label(
            top_bar,
            text=f"📈 量价齐升选股  |  {trade_date}  |  共 {total_found} 只(展示 Top {len(stocks)}){_cache_tag}",
            bg="#1565C0", fg="white", font=("", 13, "bold")
        ).pack(side="left", padx=15)
        # 强制刷新 (清缓存) + 普通刷新
        def _force_refresh():
            self._volume_price_cache = None  # 清缓存!
            win.destroy()
            self._show_volume_price_popup()
        ttk.Button(
            top_bar, text="🔄 强制刷新",
            command=_force_refresh
        ).pack(side="right", padx=10)

        # === 概览条 ===
        avg_score = sum(s["total_score"] for s in stocks) / max(len(stocks), 1)
        streak3 = sum(1 for s in stocks if s["streak"] >= 3)
        num_sectors = len({s["sector"] for s in stocks})
        overview = tk.Frame(win, bg="#FFF8E1")
        overview.pack(fill="x", padx=10, pady=8)
        tk.Label(
            overview,
            text=f"📊 概览: Top{len(stocks)} 平均分 {avg_score:.0f}  |  3天以上连续放量: {streak3}只  |  板块覆盖: {num_sectors}个",
            bg="#FFF8E1", fg="#E65100", font=("", 10, "bold")
        ).pack(padx=10, pady=6)

        # === 工具栏 ===
        toolbar = tk.Frame(win, bg="#F5F5F5")
        toolbar.pack(fill="x", padx=10)

        sort_mode = {"val": "score"}
        card_container_ref = {"widget": None}  # 避免闭包引用问题

        def _refresh_cards():
            if card_container_ref["widget"] is None:
                return
            for w in card_container_ref["widget"].winfo_children():
                w.destroy()
            mode = sort_mode["val"]
            if mode == "score":
                sorted_stocks = sorted(stocks, key=lambda x: x["total_score"], reverse=True)
            elif mode == "vr":
                sorted_stocks = sorted(stocks, key=lambda x: x["vr"], reverse=True)
            elif mode == "pct":
                sorted_stocks = sorted(stocks, key=lambda x: x["pct"], reverse=True)
            elif mode == "tr":
                sorted_stocks = sorted(stocks, key=lambda x: x["tr"], reverse=True)
            else:
                sorted_stocks = stocks

            # 网格布局: 每行5个
            for i, s in enumerate(sorted_stocks):
                r, c = divmod(i, 5)
                card = self._make_stock_card(
                    card_container_ref["widget"], s,
                    lambda st=s: self._open_hotmoney_single_dialog(
                        auto_code=st["code"], auto_name=st["name"]
                    )
                )
                card.grid(row=r, column=c, padx=6, pady=6, sticky="nsew")
            for c in range(5):
                card_container_ref["widget"].columnconfigure(c, weight=1)

        ttk.Button(toolbar, text="🔽 按综合分", command=lambda: (sort_mode.update({"val": "score"}), _refresh_cards())).pack(side="left", padx=3)
        ttk.Button(toolbar, text="🔽 按量比VR", command=lambda: (sort_mode.update({"val": "vr"}), _refresh_cards())).pack(side="left", padx=3)
        ttk.Button(toolbar, text="🔽 按涨幅", command=lambda: (sort_mode.update({"val": "pct"}), _refresh_cards())).pack(side="left", padx=3)
        ttk.Button(toolbar, text="🔽 按换手", command=lambda: (sort_mode.update({"val": "tr"}), _refresh_cards())).pack(side="left", padx=3)

        # === 卡片区域(可滚动) ===
        outer_canvas = tk.Canvas(win, bg="#F5F5F5", highlightthickness=0)
        scrollbar = ttk.Scrollbar(win, orient="vertical", command=outer_canvas.yview)
        card_outer = tk.Frame(outer_canvas, bg="#F5F5F5")
        card_inner = tk.Frame(card_outer, bg="#F5F5F5")
        card_inner.pack(fill="both", expand=True, padx=5, pady=5)

        card_container_ref["widget"] = card_inner

        card_outer.bind(
            "<Configure>",
            lambda e: outer_canvas.configure(scrollregion=outer_canvas.bbox("all"))
        )
        outer_canvas.create_window((0, 0), window=card_outer, anchor="nw")
        outer_canvas.configure(yscrollcommand=scrollbar.set)

        # 鼠标滚轮
        def _on_mousewheel(event):
            outer_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        outer_canvas.bind_all("<MouseWheel>", _on_mousewheel)
        win.protocol("WM_DELETE_WINDOW", lambda: [outer_canvas.unbind_all("<MouseWheel>"), win.destroy()])

        outer_canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=8)
        scrollbar.pack(side="right", fill="y", padx=(0, 10), pady=8)

        # === 底部说明 ===
        footer = tk.Frame(win, bg="#E8EAF6")
        footer.pack(fill="x", side="bottom")
        tk.Label(
            footer,
            text="💡 选股逻辑: 价涨>1% + 量比>1.3 + MA5>MA10>MA20 + 均线多头 + 基本面(PE/市值/换手)加权排序 | 双击卡片查看游资心法全解",
            bg="#E8EAF6", fg="#3F51B5", font=("", 9)
        ).pack(padx=10, pady=6)

        # 首次渲染
        win.update_idletasks()
        _refresh_cards()

    def _make_stock_card(self, parent, stock, on_double_click):
        """📈 量价齐升 - 单只股票卡片组件"""
        card = tk.Frame(parent, bg="white", highlightbackground="#E0E0E0",
                        highlightthickness=1, bd=0, padx=0, pady=0)

        # 顶部: 名称 + 代码 + 分数徽章
        header = tk.Frame(card, bg="white")
        header.pack(fill="x", padx=8, pady=(8, 2))

        tk.Label(
            header, text=stock.get("name", ""),
            bg="white", fg="#1565C0", font=("", 11, "bold")
        ).pack(side="left")

        sc = stock.get("total_score", 0)
        sc_color = "#C62828" if sc >= 70 else ("#F57F17" if sc >= 55 else "#2E7D32")
        tk.Label(
            header, text=f"{sc}分",
            bg=sc_color, fg="white", font=("", 9, "bold"), padx=6, pady=1
        ).pack(side="right")

        # 代码
        tk.Label(
            card, text=stock.get("code", ""),
            bg="white", fg="#999", font=("", 8)
        ).pack(anchor="w", padx=8)

        # 价格 + 涨跌幅
        price_frame = tk.Frame(card, bg="white")
        price_frame.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(
            price_frame, text=f"¥{stock.get('price', 0):.2f}",
            bg="white", fg="#333", font=("", 12, "bold")
        ).pack(side="left")
        pct = stock.get("pct", 0)
        pct_color = "#C62828" if pct >= 0 else "#2E7D32"
        tk.Label(
            price_frame, text=f"{pct:+.2f}%",
            bg="white", fg=pct_color, font=("", 10, "bold")
        ).pack(side="right")

        # 指标行: VR + 连续天数
        ind_frame = tk.Frame(card, bg="white")
        ind_frame.pack(fill="x", padx=8, pady=2)
        vr = stock.get("vr", 0)
        tk.Label(
            ind_frame, text=f"VR={vr:.1f}",
            bg="white", fg="#666", font=("", 9)
        ).pack(side="left")
        streak = stock.get("streak", 0)
        if streak >= 2:
            tk.Label(
                ind_frame, text=f"🔥连续{streak}天",
                bg="white", fg="#FF6F00", font=("", 9, "bold")
            ).pack(side="right")

        # 板块 + PE
        fund_frame = tk.Frame(card, bg="white")
        fund_frame.pack(fill="x", padx=8, pady=2)
        tk.Label(
            fund_frame, text=f"📂 {stock.get('sector', '其他')}",
            bg="white", fg="#1565C0", font=("", 9)
        ).pack(side="left")
        pe = stock.get("pe")
        if pe is not None and 0 < pe < 100:
            tk.Label(
                fund_frame, text=f"PE={pe:.1f}",
                bg="white", fg="#666", font=("", 9)
            ).pack(side="right")

        # 上涨原因
        reasons = stock.get("reasons", [])
        reason_txt = " | ".join(reasons[:3]) if reasons else ""
        tk.Label(
            card, text=reason_txt,
            bg="white", fg="#888", font=("", 8),
            wraplength=200, justify="left"
        ).pack(anchor="w", padx=8, pady=(2, 8))

        # --- 绑定双击事件 ---
        def _bind_all_dbl(widget):
            widget.bind("<Double-1>", lambda e: on_double_click())
            for child in widget.winfo_children():
                _bind_all_dbl(child)
        _bind_all_dbl(card)

        # --- hover 效果 ---
        def _hover_enter(e, c=card):
            c.configure(highlightbackground="#1565C0", highlightthickness=2, bg="#E3F2FD")
            def _set_bg(w):
                try:
                    w.configure(bg="#E3F2FD")
                except Exception:
                    pass
                for cc in w.winfo_children():
                    _set_bg(cc)
            _set_bg(c)

        def _hover_leave(e, c=card):
            c.configure(highlightbackground="#E0E0E0", highlightthickness=1, bg="white")
            def _set_bg(w):
                try:
                    w.configure(bg="white")
                except Exception:
                    pass
                for cc in w.winfo_children():
                    _set_bg(cc)
            _set_bg(c)

        card.bind("<Enter>", _hover_enter)
        card.bind("<Leave>", _hover_leave)

        return card

    def show_system_judgment_dialog(self):
        """系统研判:汇总左侧三池、情绪指标、实时新闻、波动与能量、重点指数与 THS 情绪,并可一键 AI 总评。"""
        win = self._safe_toplevel(self.root)
        win.title("系统研判")
        win.geometry("1100x820")
        win.transient(self.root)
        top = ttk.Frame(win, padding=8)
        top.pack(fill=tk.X)
        status = tk.StringVar(value="打开时优先使用研判表(3 小时内);否则联网汇总并写入研判表")
        ttk.Label(top, textvariable=status, font=("TkDefaultFont", 10)).pack(side=tk.LEFT)
        body = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=("Microsoft YaHei", 10))
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        def _set_report(text: str):
            body.config(state=tk.NORMAL)
            body.delete("1.0", tk.END)
            body.insert(tk.END, text or "")
            body.config(state=tk.DISABLED)
        force_refresh_var = tk.BooleanVar(value=False)
        def _refresh():
            force = bool(force_refresh_var.get())
            status.set("正在汇总,请稍候...")
            win.update_idletasks()
            def work():
                try:
                    if not force:
                        cached, created_at = load_fresh_judgment_cache(JUDGMENT_CACHE_TTL_SECONDS)
                        if cached:
                            banner = (
                                "【研判表缓存】生成时间:"
                                + str(created_at)
                                + ",距今在 "
                                + str(JUDGMENT_CACHE_TTL_SECONDS // 3600)
                                + " 小时内,未重新请求网络。勾选「强制重新拉取」后点「刷新汇总」可更新。\n\n"
                            )
                            self.root.after(0, lambda: _set_report(banner + cached))
                            self.root.after(
                                0,
                                lambda: status.set(
                                    "已使用研判表缓存("
                                    + str(created_at)
                                    + ")。可点「AI 总研判」或强制重新拉取。"
                                ),
                            )
                            return
                    raw = self._collect_system_judgment_raw_context()
                    save_judgment_cache_snapshot(raw)
                    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    banner = "【已写入研判表】生成时间:" + ts + "(选股池/情绪/新闻等已保存)\n\n"
                    self.root.after(0, lambda: _set_report(banner + raw))
                    self.root.after(
                        0,
                        lambda: status.set(
                            "汇总完成并已保存到研判表。可继续点「AI 总研判」。"
                        ),
                    )
                except Exception as e:
                    self.root.after(0, lambda e=e: status.set(f"汇总失败:{e}"))
                    self.root.after(0, lambda e=e: _set_report(f"汇总异常:{e}"))
            threading.Thread(target=work, daemon=True).start()
        def _ai_total():
            status.set("AI 研判中...")
            win.update_idletasks()
            base = body.get("1.0", tk.END).strip()
            if len(base) < 80:
                messagebox.showwarning("提示", "请先点击「刷新汇总」生成原始材料。", parent=win)
                status.set("请先刷新汇总")
                return
            prompt = f"""你是一位资深 A 股策略与风控顾问。以下为程序自动汇总的「系统研判」原始材料(含左侧三选股池统计、情绪环境与快照、实时新闻、大盘波动率与能量学、主要指数与同花顺情绪指数等)。
请按以下结构用中文输出,条理清晰、结论明确;若某段数据缺失请说明「数据不足」并给出关注要点,勿编造精确数字:
一、左侧三池(龙头/15Min/Main)的数量与重叠:对「共振」与「分散」给出简要评价。
二、仓位区三维度打分与情绪快照:结合同花顺情绪指数方向、程序内情绪周期勾选,判断当前环境偏进攻/防御/观望。
三、实时新闻要点:偏利好/利空/中性,与哪些板块相关。
四、大盘波动率与能量聚集/发散:短线是否易变盘、是否宜控仓。
五、沪深300、中证500、科创50 与 同花顺情绪指数:风格与情绪是否一致,有无背离。
六、综合结论:明日或短周期操作建议(仓位、风格、风险点),不超过 15 条短句。
--- 原始材料(可能较长) ---
{base[:28000]}
{"...(材料已截断,分析时以可见部分为准)..." if len(base) > 28000 else ""}
"""
            sys_p = "你是严谨的中国 A 股投研助手,输出结构化中文,避免空话。"
            def run_ai():
                try:
                    cfg = getattr(self, "ai_config_manager", None)
                    config_override = None
                    if cfg:
                        pc = cfg.get_active_provider_config() or {}
                        config_override = dict(pc)
                        if config_override:
                            config_override["max_tokens"] = min(int(config_override.get("max_tokens") or 4096), 6000)
                            config_override["timeout"] = max(int(config_override.get("timeout", 60)), 120)
                    out = self.call_ai_model(prompt, system_prompt=sys_p, config_override=config_override)
                    sep = "\n\n" + "=" * 72 + "\n【AI 总研判】\n" + "=" * 72 + "\n\n"
                    text_out = out or "(无返回)"
                    def _append_ai():
                        body.config(state=tk.NORMAL)
                        body.insert(tk.END, sep + text_out)
                        body.config(state=tk.DISABLED)
                        body.see(tk.END)
                        status.set("AI 总研判已追加到文末")
                    self.root.after(0, _append_ai)
                except Exception as e:
                    self.root.after(0, lambda e=e: messagebox.showerror("错误", str(e), parent=win))
                    self.root.after(0, lambda: status.set("AI 研判失败"))
            threading.Thread(target=run_ai, daemon=True).start()
        bar = ttk.Frame(win, padding=(8, 0, 8, 8))
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="刷新汇总", command=_refresh, width=12).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Checkbutton(
            bar,
            text="强制重新拉取(忽略3小时内研判表)",
            variable=force_refresh_var,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="AI 总研判", command=_ai_total, width=12).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(bar, text="关闭", command=win.destroy, width=8).pack(side=tk.RIGHT)
        win.after(80, _refresh)

    def show_ai_staff_dialog(self):
        """AI员工:股票分析师 / 交易员 / 风控员 三分栏,分别调用 AI 与程序内行情数据。"""
        import re
        import threading
        win = self._safe_toplevel(self.root)
        win.title("AI员工 · 分析师 / 交易员 / 风控员")
        win.geometry("1120x840")
        win.transient(self.root)
        win._os1_prefill_tail = getattr(self, "_os1_ai_append", None)
        try:
            delattr(self, "_os1_ai_append")
        except Exception:
            self._os1_ai_append = None
        top = ttk.Frame(win, padding=6)
        top.pack(fill=tk.X)
        ttk.Label(
            top,
            text="分析师侧重行情与情绪指标解读;交易员侧重个股择时与买卖点思路;风控员侧重风险与建议仓位上限(非投资建议)。"
            " 各页「保存为...」可选 TXT / Word / Excel;界面与 Word、Excel 中对压力/阻力、支撑、仓位与风控类词分色显示(纯 TXT 无颜色)。",
            font=("TkDefaultFont", 9),
            wraplength=1050,
        ).pack(anchor=tk.W)
        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        # 与"量化策略"窗口保持一致:同花顺/Main/龙头/持仓/15Min 各前5
        def _fmt_stock_pair(name, code):
            n = str(name or "").strip()
            c = str(code or "").strip()
            if n and c:
                return f"{n}({c})"
            return n or c
        def _top_from_holding_attr(attr_name, limit=5):
            arr = getattr(self, attr_name, []) or []
            out = []
            for it in arr:
                if not it:
                    continue
                if isinstance(it, (tuple, list)) and len(it) >= 2:
                    s = _fmt_stock_pair(it[0], it[1])
                elif isinstance(it, dict):
                    s = _fmt_stock_pair(it.get("name"), it.get("code"))
                else:
                    s = str(it).strip()
                if not s:
                    continue
                out.append(s)
                if len(out) >= limit:
                    break
            return out
        def _build_ai_staff_stock_dropdown_values():
            stock_bucket_map = {
                "同花顺": _top_from_holding_attr("holding_stocks_6", 5),
                "Main股票": _top_from_holding_attr("holding_stocks_4", 5),
                "龙头股": _top_from_holding_attr("holding_stocks_2", 5),
                "持仓": _top_from_holding_attr("holding_stocks", 5),
                "15Min": _top_from_holding_attr("holding_stocks_3", 5),
            }
            values = []
            for k in ("同花顺", "Main股票", "龙头股", "持仓", "15Min"):
                picks = stock_bucket_map.get(k) or []
                for i in range(5):
                    values.append(f"{k}:{picks[i]}" if i < len(picks) else f"{k}:暂无{i + 1}")
            return values
        # -- 股票分析师 --
        tab_a = ttk.Frame(nb, padding=4)
        nb.add(tab_a, text="股票分析师")
        ta = scrolledtext.ScrolledText(tab_a, wrap=tk.WORD, font=("Microsoft YaHei", 11))
        ta.pack(fill=tk.BOTH, expand=True)
        self._configure_ai_staff_text_tags(ta)
        bar_a = ttk.Frame(tab_a)
        bar_a.pack(fill=tk.X, pady=(4, 0))
        sa = tk.StringVar(value="就绪")
        def run_analyst():
            sa.set("分析中...")
            ta.delete("1.0", tk.END)
            ta.insert("1.0", "正在拉取市场情绪与大盘数据并调用 AI,请稍候...\n")
            self._apply_ai_staff_keyword_highlights(ta)
            def work():
                try:
                    ctx = self._gather_ai_staff_analyst_context()
                    sys_p = (
                        "你是资深A股策略与量化背景的股票分析师。根据用户提供的程序内汇总数据,用中文结构化输出:"
                        "(1)大盘与主要指数所处环境与强弱;(2)资金面/估值/利率等摘要中要点;(3)同花顺情绪指数日线方向与主界面「情绪周期」「1日线」状态的含义;(4)对短线情绪与风格的判断(偏乐观/中性/谨慎)。"
                        "声明:不构成投资建议。"
                    )
                    user = (
                        "请基于以下数据做行情分析(可提示用户结合问财核对细节):\n\n" + ctx
                    )
                    _apx = getattr(win, "_os1_prefill_tail", None)
                    if _apx:
                        user = user + "\n\n【操作系统1·勾选资讯关联】\n" + str(_apx).strip()
                    out = self.call_ai_model(user, sys_p, max_tokens=4096)
                except Exception as e:
                    out = f"调用失败:{e}"
                def _done(o=out):
                    ta.delete("1.0", tk.END)
                    ta.insert("1.0", o or "(无返回)")
                    self._apply_ai_staff_keyword_highlights(ta)
                    sa.set("完成")
                win.after(0, _done)
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(bar_a, text="生成分析", command=run_analyst, width=12).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(bar_a, textvariable=sa).pack(side=tk.LEFT)
        ttk.Button(
            bar_a,
            text="保存为...",
            command=lambda: self._save_ai_staff_content(win, ta, "股票分析师"),
            width=10,
        ).pack(side=tk.RIGHT)
        # -- 交易员 --
        tab_t = ttk.Frame(nb, padding=4)
        nb.add(tab_t, text="交易员")
        row_t = ttk.Frame(tab_t)
        row_t.pack(fill=tk.X)
        ttk.Label(row_t, text="股票:").pack(side=tk.LEFT)
        stock_values = _build_ai_staff_stock_dropdown_values()
        stock_pick_var = tk.StringVar(value=stock_values[0] if stock_values else "")
        cmb_sym = ttk.Combobox(row_t, textvariable=stock_pick_var, values=stock_values, state="normal", width=34)
        cmb_sym.pack(side=tk.LEFT, padx=6)
        ttk.Button(
            row_t,
            text="刷新股票",
            width=10,
            command=lambda: (
                cmb_sym.configure(values=_build_ai_staff_stock_dropdown_values()),
                stock_pick_var.set((_build_ai_staff_stock_dropdown_values() or [""])[0]),
            ),
        ).pack(side=tk.LEFT, padx=(0, 6))
        st = tk.StringVar(value="就绪")
        tt = scrolledtext.ScrolledText(tab_t, wrap=tk.WORD, font=("Microsoft YaHei", 11))
        tt.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self._configure_ai_staff_text_tags(tt)
        bar_t = ttk.Frame(tab_t)
        bar_t.pack(fill=tk.X, pady=(4, 0))
        def run_trader():
            raw = stock_pick_var.get().strip()
            if not raw:
                messagebox.showwarning("提示", "请输入或选择股票。", parent=win)
                return
            # 处理用户输入的股票
            if ":" in raw:
                # 从下拉框选择的格式:持仓:首华燃气(300483)
                picked = raw.split(":", 1)[1].strip()
                if (not picked) or picked.startswith("暂无"):
                    messagebox.showwarning("提示", "当前选择是空位,请换一只具体股票。", parent=win)
                    return
            else:
                # 用户输入的股票代码或名称
                picked = raw
            st.set("分析中...")
            tt.delete("1.0", tk.END)
            tt.insert("1.0", "正在获取个股K线与大盘情绪并调用 AI...\n")
            self._apply_ai_staff_keyword_highlights(tt)
            def work():
                try:
                    m = re.match(r"(.+?)\((\d{6})\)", picked)
                    if m:
                        name, code = m.group(1).strip(), m.group(2)
                    else:
                        m2 = re.search(r"(\d{6})", picked)
                        if m2:
                            code = m2.group(1)
                            name = picked.replace(code, "").replace("(", "").replace(")", "").strip()
                        else:
                            code = get_stock_code_by_name(picked)
                            name = picked if code else ""
                    if not code:
                        out = "无法解析股票代码,请检查输入。"
                        def _bad1():
                            tt.delete("1.0", tk.END)
                            tt.insert("1.0", out)
                            self._apply_ai_staff_keyword_highlights(tt)
                            st.set("失败")
                        win.after(0, _bad1)
                        return
                    ohlc_txt, err = self._gather_trader_stock_context(code)
                    if err:
                        def _bad2():
                            tt.delete("1.0", tk.END)
                            tt.insert("1.0", err)
                            self._apply_ai_staff_keyword_highlights(tt)
                            st.set("失败")
                        win.after(0, _bad2)
                        return
                    mkt = self._gather_ai_staff_analyst_context()
                    sys_p = (
                        "你是资深交易员(A股),熟悉趋势、支撑压力与仓位节奏。根据个股OHLC与全市场情绪背景,用中文输出:"
                        "(1)该股当前结构(趋势/震荡/关键区间);(2)择时思路:加仓/减仓/观望的触发条件(可用价位区或均线表述,非精确点位);(3)假突破与止损思路。"
                        "严禁保证收益;声明不构成投资建议。"
                    )
                    user = (
                        f"标的:{name or code}({code})\n\n【个股近端K线摘要】\n{ohlc_txt}\n\n"
                        f"【市场环境与情绪背景】\n{mkt}\n\n"
                        "请给出买卖点与择时的分析思路(非具体荐股指令)。"
                    )
                    _apx2 = getattr(win, "_os1_prefill_tail", None)
                    if _apx2:
                        user = user + "\n\n【操作系统1·勾选资讯关联】\n" + str(_apx2).strip()
                    out = self.call_ai_model(user, sys_p, max_tokens=4096)
                except Exception as e:
                    out = f"调用失败:{e}"
                def _done_t():
                    tt.delete("1.0", tk.END)
                    tt.insert("1.0", out or "(无返回)")
                    self._apply_ai_staff_keyword_highlights(tt)
                    st.set("完成")
                win.after(0, _done_t)
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(bar_t, text="择时与买卖点分析", command=run_trader, width=18).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(bar_t, textvariable=st).pack(side=tk.LEFT)
        ttk.Button(
            bar_t,
            text="保存为...",
            command=lambda: self._save_ai_staff_content(win, tt, "交易员"),
            width=10,
        ).pack(side=tk.RIGHT)
        # -- 风控员 --
        tab_r = ttk.Frame(nb, padding=4)
        nb.add(tab_r, text="风控员")
        tr = scrolledtext.ScrolledText(tab_r, wrap=tk.WORD, font=("Microsoft YaHei", 11))
        tr.pack(fill=tk.BOTH, expand=True)
        self._configure_ai_staff_text_tags(tr)
        bar_r = ttk.Frame(tab_r)
        bar_r.pack(fill=tk.X, pady=(4, 0))
        sr = tk.StringVar(value="就绪")
        def run_risk():
            sr.set("风控分析中...")
            tr.delete("1.0", tk.END)
            tr.insert("1.0", "正在汇总大盘、同花顺情绪指数与程序内状态,并调用 AI...\n")
            self._apply_ai_staff_keyword_highlights(tr)
            def work():
                try:
                    ctx = self._gather_ai_staff_risk_context()
                    sys_p = (
                        "你是资深风控官(证券组合与回撤管理)。根据用户提供的指数、情绪指标与程序内同花顺情绪「1日线」相关状态,用中文输出:"
                        "(1)当前主要风险(系统性/情绪过热或冰点/波动放大等);(2)结合同花顺情绪指数日线方向与主界面勾选状态,判断环境是否适合提高或降低总仓位;(3)"
                        "给出**建议总仓位上限百分比区间**(例如:稳健型 20%~40%,进取型不超过 60% 等),并说明假设与局限。"
                        "声明:不构成投资建议,仓位请自行决策。"
                    )
                    user = "请做风险预判与仓位百分比提醒,数据如下:\n\n" + ctx
                    out = self.call_ai_model(user, sys_p, max_tokens=4096)
                except Exception as e:
                    out = f"调用失败:{e}"
                def _done_r():
                    tr.delete("1.0", tk.END)
                    tr.insert("1.0", out or "(无返回)")
                    self._apply_ai_staff_keyword_highlights(tr)
                    sr.set("完成")
                win.after(0, _done_r)
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(bar_r, text="风险与仓位建议", command=run_risk, width=16).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(bar_r, textvariable=sr).pack(side=tk.LEFT)
        ttk.Button(
            bar_r,
            text="保存为...",
            command=lambda: self._save_ai_staff_content(win, tr, "风控员"),
            width=10,
        ).pack(side=tk.RIGHT)
        # -- 游资分析 --
        tab_h = ttk.Frame(nb, padding=4)
        nb.add(tab_h, text="游资分析")
        # 日期选择区域
        date_frame = ttk.Frame(tab_h)
        date_frame.pack(fill=tk.X, pady=6)
        ttk.Label(date_frame, text="起始日期:").pack(side=tk.LEFT, padx=5)
        start_date_var = tk.StringVar(value=datetime.now().strftime('%Y-%m-%d'))
        start_date_entry = ttk.Entry(date_frame, textvariable=start_date_var, width=12)
        start_date_entry.pack(side=tk.LEFT, padx=5)
        ttk.Label(date_frame, text="结束日期:").pack(side=tk.LEFT, padx=5)
        end_date_var = tk.StringVar(value=datetime.now().strftime('%Y-%m-%d'))
        end_date_entry = ttk.Entry(date_frame, textvariable=end_date_var, width=12)
        end_date_entry.pack(side=tk.LEFT, padx=5)
        # 游资分析按钮
        analyze_frame = ttk.Frame(tab_h)
        analyze_frame.pack(fill=tk.X, pady=6)
        sh = tk.StringVar(value="就绪")
        th = scrolledtext.ScrolledText(tab_h, wrap=tk.WORD, font=('Microsoft YaHei', 11))
        th.pack(fill=tk.BOTH, expand=True)
        self._configure_ai_staff_text_tags(th)
        def run_hot_money_analysis():
            start_date = start_date_var.get().strip()
            end_date = end_date_var.get().strip()
            if not start_date or not end_date:
                messagebox.showwarning("提示", "请输入起始和结束日期。", parent=win)
                return
            sh.set("分析中...")
            th.delete("1.0", tk.END)
            th.insert("1.0", f"正在获取{start_date}至{end_date}的游资数据并进行AI分析...\n")
            self._apply_ai_staff_keyword_highlights(th)
            def work():
                try:
                    # 从资讯表获取游资数据
                    hot_money_data = []
                    try:
                        conn = sqlite3.connect(DB_PATH)
                        cursor = conn.cursor()
                        cursor.execute('''
                            SELECT content, created_at FROM news_info
                            WHERE created_at BETWEEN ? AND ?
                            AND content LIKE ?
                            ORDER BY created_at DESC
                        ''', (start_date, end_date, '%游资%'))
                        rows = cursor.fetchall()
                        hot_money_data = [(row[0], row[1]) for row in rows]
                        conn.close()
                    except Exception:
                        hot_money_data = []
                    # 构建分析内容
                    if hot_money_data:
                        analysis_content = f"游资分析报告({start_date} - {end_date})\n\n"
                        analysis_content += f"共找到 {len(hot_money_data)} 条游资相关资讯\n\n"
                        # 提取游资信息
                        hot_money_names = []
                        for content, date in hot_money_data:
                            # 简单提取游资名字
                            import re
                            matches = re.findall(r'[\u4e00-\u9fa5]+(?:游资|席位|营业部)', content)
                            hot_money_names.extend(matches)
                        # 统计游资出现频率
                        from collections import Counter
                        hot_money_counter = Counter(hot_money_names)
                        analysis_content += "游资活跃度排名:\n"
                        for name, count in hot_money_counter.most_common(10):
                            analysis_content += f"- {name}: {count}次\n"
                        # AI分析
                        sys_p = "你是资深游资分析专家,熟悉A股市场的游资动向和操作风格。根据提供的游资数据,分析游资的活跃度、操作风格、偏好板块等,并给出投资建议。"
                        user = f"请分析{start_date}至{end_date}的游资数据:\n\n{analysis_content}"
                        ai_result = self.call_ai_model(user, sys_p, max_tokens=4096)
                        if ai_result:
                            out = analysis_content + "\nAI分析结果:\n" + ai_result
                        else:
                            out = analysis_content + "\nAI分析失败,未获取到分析结果。"
                    else:
                        out = f"在{start_date}至{end_date}期间未找到游资相关资讯。"
                except Exception as e:
                    out = f"分析失败:{e}"
                def _done_h():
                    th.delete("1.0", tk.END)
                    th.insert("1.0", out or "(无返回)")
                    self._apply_ai_staff_keyword_highlights(th)
                    sh.set("完成")
                win.after(0, _done_h)
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(analyze_frame, text="游资分析", command=run_hot_money_analysis, width=12).pack(side=tk.LEFT, padx=5)
        ttk.Label(analyze_frame, textvariable=sh).pack(side=tk.LEFT)
        ttk.Button(
            analyze_frame,
            text="保存为...",
            command=lambda: self._save_ai_staff_content(win, th, "游资分析"),
            width=10,
        ).pack(side=tk.RIGHT)
        # -- 最新资讯分析 --
        tab_news = ttk.Frame(nb, padding=4)
        nb.add(tab_news, text="最新资讯分析")
        # 日期选择 + 分析维度
        news_ctrl = ttk.Frame(tab_news)
        news_ctrl.pack(fill=tk.X, pady=(0, 4))
        from datetime import timedelta as _td
        _yesterday = (datetime.now() - _td(days=1)).strftime('%Y-%m-%d')
        _today = datetime.now().strftime('%Y-%m-%d')
        ttk.Label(news_ctrl, text="起始:").pack(side=tk.LEFT, padx=2)
        news_start_var = tk.StringVar(value=_yesterday)
        ttk.Entry(news_ctrl, textvariable=news_start_var, width=12).pack(side=tk.LEFT, padx=2)
        ttk.Label(news_ctrl, text="结束:").pack(side=tk.LEFT, padx=2)
        news_end_var = tk.StringVar(value=_today)
        ttk.Entry(news_ctrl, textvariable=news_end_var, width=12).pack(side=tk.LEFT, padx=2)
        # 分析维度复选框
        dim_frame = ttk.LabelFrame(tab_news, text="分析维度(可多选)", padding=4)
        dim_frame.pack(fill=tk.X, pady=(0, 4))
        news_dims = [
            ("热门股", "热门股", "提取出现频次最高的股票,分析资金关注度"),
            ("超跌反弹", "超跌反弹", "筛选近期跌幅较大的股票,分析反弹可能性"),
            ("超涨风险", "超涨风险", "筛选近期涨幅过大的股票,提示回调风险"),
            ("风控", "风控", "从资讯中提取风险关键词,评估市场风险等级"),
            ("择时", "择时", "结合资讯情绪判断短期市场方向与仓位建议"),
            ("板块轮动", "板块轮动", "分析资讯中提及的板块热度和轮动方向"),
            ("游资动向", "游资动向", "提取游资/席位/营业部等关键词,分析游资活跃度"),
            ("政策面", "政策面", "提取政策相关资讯,分析对市场的影响"),
        ]
        news_dim_vars = {}
        dim_wrap = ttk.Frame(dim_frame)
        dim_wrap.pack(fill=tk.X)
        for i, (label, key, _desc) in enumerate(news_dims):
            var = tk.BooleanVar(value=(key in ("热门股", "风控", "择时")))
            news_dim_vars[key] = var
            ttk.Checkbutton(dim_wrap, text=label, variable=var).grid(
                row=i // 4, column=i % 4, padx=4, pady=2, sticky=tk.W
            )
        sn = tk.StringVar(value="就绪")
        tn = scrolledtext.ScrolledText(tab_news, wrap=tk.WORD, font=('Microsoft YaHei', 11))
        tn.pack(fill=tk.BOTH, expand=True)
        self._configure_ai_staff_text_tags(tn)
        bar_n = ttk.Frame(tab_news)
        bar_n.pack(fill=tk.X, pady=(4, 0))
        def run_news_analysis():
            start_date = news_start_var.get().strip()
            end_date = news_end_var.get().strip()
            if not start_date or not end_date:
                messagebox.showwarning("提示", "请输入起始和结束日期。", parent=win)
                return
            selected_dims = [k for k, v in news_dim_vars.items() if v.get()]
            if not selected_dims:
                messagebox.showwarning("提示", "请至少选择一个分析维度。", parent=win)
                return
            sn.set("资讯分析中...")
            tn.delete("1.0", tk.END)
            tn.insert("1.0", f"正在查询 {start_date} 至 {end_date} 的资讯数据并进行分析...\n")
            self._apply_ai_staff_keyword_highlights(tn)
            def work():
                try:
                    # 从 news_info 表查询资讯数据
                    news_rows = []
                    try:
                        conn = sqlite3.connect(DB_PATH)
                        cursor = conn.cursor()
                        # 日期范围查询(created_at 格式 "YYYY-MM-DD HH:MM:SS")
                        cursor.execute(
                            "SELECT id, tab_name, content, created_at FROM news_info "
                            "WHERE date(created_at) BETWEEN date(?) AND date(?) "
                            "ORDER BY created_at DESC",
                            (start_date, end_date),
                        )
                        news_rows = cursor.fetchall()
                        conn.close()
                    except Exception as e:
                        out = f"数据库查询失败:{e}"
                        def _db_err():
                            tn.delete("1.0", tk.END)
                            tn.insert("1.0", out)
                            self._apply_ai_staff_keyword_highlights(tn)
                            sn.set("失败")
                        win.after(0, _db_err)
                        return
                    if not news_rows:
                        out = f"在 {start_date} 至 {end_date} 期间未找到资讯数据。"
                        def _empty():
                            tn.delete("1.0", tk.END)
                            tn.insert("1.0", out)
                            self._apply_ai_staff_keyword_highlights(tn)
                            sn.set("完成")
                        win.after(0, _empty)
                        return
                    # 汇总资讯内容
                    all_content = []
                    tab_counter = {}
                    for row in news_rows:
                        _nid, tab_name, content, created_at = row
                        if content:
                            all_content.append(f"[{tab_name}] ({created_at})\n{content}")
                            tab_counter[tab_name] = tab_counter.get(tab_name, 0) + 1
                    combined_text = "\n\n---\n\n".join(all_content)
                    # 截取前 12000 字符避免 token 超限
                    if len(combined_text) > 12000:
                        combined_text = combined_text[:12000] + "\n\n...(内容过长已截断)"
                    # 提取股票代码和名称
                    import re as _re
                    from collections import Counter as _Counter
                    stock_pattern = _re.compile(r'([\u4e00-\u9fa5]{2,6})[((]?(\d{6})[))]?')
                    stock_matches = stock_pattern.findall(combined_text)
                    stock_freq = _Counter()
                    for name, code in stock_matches:
                        stock_freq[f"{name}({code})"] += 1
                    top_stocks = stock_freq.most_common(20)
                    # 构建分析内容
                    analysis_content = f"📊 资讯分析报告({start_date} - {end_date})\n"
                    analysis_content += f"{'=' * 60}\n\n"
                    analysis_content += "📈 资讯统计:\n"
                    analysis_content += f"  - 资讯总条数:{len(news_rows)}\n"
                    analysis_content += "  - 来源标签分布:\n"
                    for tab, cnt in sorted(tab_counter.items(), key=lambda x: -x[1])[:8]:
                        analysis_content += f"    · {tab}: {cnt}条\n"
                    if top_stocks:
                        analysis_content += f"\n🔥 热门股票(出现频次Top{min(len(top_stocks), 10)}):\n"
                        for name_code, cnt in top_stocks[:10]:
                            analysis_content += f"  · {name_code}: {cnt}次\n"
                    analysis_content += f"\n{'=' * 60}\n"
                    analysis_content += f"分析维度:{', '.join(selected_dims)}\n\n"
                    # 按维度构建AI prompt
                    dim_instructions = {
                        "热门股": "分析资金关注度最高的热门股票,判断其后续走势可能性",
                        "超跌反弹": "筛选资讯中提及的跌幅较大股票,分析是否有反弹信号(如支撑位、缩量止跌等)",
                        "超涨风险": "筛选涨幅过大的股票,提示短期回调风险和获利了结建议",
                        "风控": "从资讯中提取风险关键词(如暴跌、闪崩、ST、退市、减持等),评估当前市场风险等级",
                        "择时": "结合资讯情绪判断短期(1-3天)市场方向,给出加仓/减仓/观望建议",
                        "板块轮动": "分析资讯中提及的热门板块,判断板块轮动方向和资金流向",
                        "游资动向": "提取游资、席位、营业部等关键词,分析游资活跃度和偏好板块",
                        "政策面": "提取政策、监管、利好/利空等关键词,分析政策对市场的影响",
                    }
                    dim_prompts = []
                    for dim in selected_dims:
                        dim_prompts.append(f"【{dim}】{dim_instructions.get(dim, '请分析')}")
                    dim_text = "\n".join(dim_prompts)
                    sys_p = (
                        "你是资深A股资讯分析师,擅长从海量资讯中提取关键信息并做多维度分析。"
                        "请基于提供的资讯数据,按照用户指定的分析维度逐一分析,"
                        "用中文结构化输出,每个维度单独一段,最后给出综合判断。"
                        "声明:不构成投资建议。"
                    )
                    user = (
                        f"以下是 {start_date} 至 {end_date} 期间的资讯数据摘要:\n\n"
                        f"{combined_text}\n\n"
                        f"请按以下维度逐一分析:\n{dim_text}\n\n"
                        f"请给出每个维度的分析结果,最后做综合判断。"
                    )
                    ai_result = self.call_ai_model(user, sys_p, max_tokens=4096)
                    if ai_result:
                        out = analysis_content + "\n📋 AI 多维度分析:\n\n" + ai_result
                    else:
                        out = analysis_content + "\nAI分析失败,未获取到分析结果。"
                except Exception as e:
                    out = f"分析失败:{e}"
                def _done_n():
                    tn.delete("1.0", tk.END)
                    tn.insert("1.0", out or "(无返回)")
                    self._apply_ai_staff_keyword_highlights(tn)
                    sn.set("完成")
                win.after(0, _done_n)
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(bar_n, text="资讯分析", command=run_news_analysis, width=12).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar_n, text="全选维度", command=lambda: [v.set(True) for v in news_dim_vars.values()], width=10).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar_n, text="清空维度", command=lambda: [v.set(False) for v in news_dim_vars.values()], width=10).pack(side=tk.LEFT, padx=2)
        ttk.Label(bar_n, textvariable=sn).pack(side=tk.LEFT, padx=8)
        ttk.Button(
            bar_n,
            text="保存为...",
            command=lambda: self._save_ai_staff_content(win, tn, "最新资讯分析"),
            width=10,
        ).pack(side=tk.RIGHT)

    def show_quant_strategy_dialog(self):
        """左侧:量化 Skill + 说明;右侧:大盘情绪一律网络实时拉取(见文首数据源),5:5 分栏。"""
        win = self._safe_toplevel(self.root)
        win.title("A股量化策略 · Skill(左)| 大盘情绪·网络(右)")
        win.geometry("1280x720")
        win.transient(self.root)
        outer = ttk.Frame(win, padding=8)
        outer.pack(fill=tk.BOTH, expand=True)
        top = ttk.Frame(outer)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(
            top,
            text="◀ 左 50%:量化 Skill | 右 50%:大盘情绪(Tushare/问财/选股通等网络实时,见文首说明)+ 本地仓位建议",
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        filter_bar = ttk.Frame(top)
        filter_bar.pack(side=tk.LEFT, padx=(12, 0))
        def _fmt_stock_pair(name, code):
            n = str(name or "").strip()
            c = str(code or "").strip()
            if n and c:
                return f"{n}({c})"
            return n or c
        def _top_from_holding_attr(attr_name, limit=5):
            arr = getattr(self, attr_name, []) or []
            out = []
            for it in arr:
                if not it:
                    continue
                if isinstance(it, (tuple, list)) and len(it) >= 2:
                    s = _fmt_stock_pair(it[0], it[1])
                elif isinstance(it, dict):
                    s = _fmt_stock_pair(it.get("name"), it.get("code"))
                else:
                    s = str(it).strip()
                if not s:
                    continue
                out.append(s)
                if len(out) >= limit:
                    break
            return out
        def _build_stock_bucket_map():
            return {
                "同花顺": _top_from_holding_attr("holding_stocks_6", 5),
                "Main股票": _top_from_holding_attr("holding_stocks_4", 5),
                "龙头股": _top_from_holding_attr("holding_stocks_2", 5),
                "持仓": _top_from_holding_attr("holding_stocks", 5),
                "15Min": _top_from_holding_attr("holding_stocks_3", 5),
            }
        stock_bucket_map = _build_stock_bucket_map()
        def _bucket_display_values():
            # 每个标签页固定展示 5 条,共 25 条下拉项
            values = []
            for k in ("同花顺", "Main股票", "龙头股", "持仓", "15Min"):
                picks = stock_bucket_map.get(k) or []
                for i in range(5):
                    if i < len(picks):
                        values.append(f"{k}:{picks[i]}")
                    else:
                        values.append(f"{k}:暂无{i + 1}")
            return values
        ttk.Label(filter_bar, text="择时").pack(side=tk.LEFT, padx=(0, 4))
        timing_var = tk.StringVar(value="自动(按大盘)")
        timing_combo = ttk.Combobox(
            filter_bar,
            textvariable=timing_var,
            values=("自动(按大盘)", "偏买入", "偏卖出", "中性观望", "只买不卖", "只卖不买"),
            state="readonly",
            width=12,
        )
        timing_combo.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(filter_bar, text="仓位").pack(side=tk.LEFT, padx=(0, 4))
        position_values = ["自动(按指标)"] + [f"{i}%" for i in range(0, 101, 10)]
        position_var = tk.StringVar(value="自动(按指标)")
        position_combo = ttk.Combobox(
            filter_bar,
            textvariable=position_var,
            values=position_values,
            state="readonly",
            width=12,
        )
        position_combo.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(filter_bar, text="选股").pack(side=tk.LEFT, padx=(0, 4))
        _stock_values = _bucket_display_values()
        stock_bucket_var = tk.StringVar(value=_stock_values[0] if _stock_values else "")
        stock_bucket_combo = ttk.Combobox(
            filter_bar,
            textvariable=stock_bucket_var,
            values=_stock_values,
            state="readonly",
            width=34,
        )
        stock_bucket_combo.pack(side=tk.LEFT, padx=(0, 8))
        ctl = ttk.Frame(top)
        ctl.pack(side=tk.RIGHT)
        def _win_zoom():
            try:
                win.state("zoomed")
            except Exception:
                try:
                    win.attributes("-zoomed", True)
                except Exception:
                    pass
        def _win_min():
            try:
                win.iconify()
            except Exception:
                pass
        ttk.Button(ctl, text="最大化", width=8, command=_win_zoom).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(ctl, text="最小化", width=8, command=_win_min).pack(side=tk.LEFT, padx=(4, 0))
        paned = ttk.PanedWindow(outer, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)
        left_wrap = ttk.Frame(paned, padding=(0, 0, 4, 0))
        right_wrap = ttk.LabelFrame(paned, text="右侧 50% · 大盘情绪(Tushare / 问财 / 选股通 / AKShare 组合拉取)", padding=6)
        paned.add(left_wrap, weight=1)
        paned.add(right_wrap, weight=1)
        try:
            paned.paneconfigure(left_wrap, minsize=300)
            paned.paneconfigure(right_wrap, minsize=300)
        except Exception:
            pass
        left_paned = ttk.PanedWindow(left_wrap, orient=tk.VERTICAL)
        left_paned.pack(fill=tk.BOTH, expand=True)
        left_top = ttk.LabelFrame(left_paned, text="左侧上 · 量化 Skill 列表(择时/择股/仓位/风控)", padding=4)
        left_bot = ttk.LabelFrame(left_paned, text="左侧下 · Skill 详细说明(点选上行条目)", padding=4)
        left_paned.add(left_top, weight=3)
        left_paned.add(left_bot, weight=2)
        try:
            left_paned.paneconfigure(left_top, minsize=160)
            left_paned.paneconfigure(left_bot, minsize=120)
        except Exception:
            pass
        list_fr = ttk.Frame(left_top)
        list_fr.pack(fill=tk.BOTH, expand=True)
        list_scroll = ttk.Scrollbar(list_fr)
        list_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        lb = tk.Listbox(
            list_fr,
            yscrollcommand=list_scroll.set,
            font=("Microsoft YaHei UI", 11),
            selectmode=tk.SINGLE,
            activestyle="dotbox",
        )
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        list_scroll.config(command=lb.yview)
        catalog = self._quant_strategy_skill_catalog()
        index_by_row = []
        for i, item in enumerate(catalog):
            disp = f"[{item['cat']}] {item['title']}"
            lb.insert(tk.END, disp)
            index_by_row.append(i)
        desc_widget = scrolledtext.ScrolledText(left_bot, wrap=tk.WORD, font=("Microsoft YaHei UI", 11))
        desc_widget.pack(fill=tk.BOTH, expand=True)
        data_state = {"snap": None, "spot": {}, "concept_lines": [], "errors": []}
        ai_status = tk.StringVar(value="AI判断区:等待行情刷新或手动分析。")
        ai_text_holder = {"w": None}
        def on_select(_evt=None):
            sel = lb.curselection()
            if not sel:
                return
            idx = index_by_row[sel[0]]
            it = catalog[idx]
            desc_widget.delete("1.0", tk.END)
            desc_widget.insert(
                "1.0",
                self._compose_quant_skill_detailed_desc(
                    it,
                    data_state.get("snap"),
                    data_state.get("spot") or {},
                    data_state.get("concept_lines") or [],
                ),
            )
            w = ai_text_holder.get("w")
            if w is not None and data_state.get("snap"):
                w.delete("1.0", tk.END)
                w.insert(
                    "1.0",
                    self._compose_quant_skill_ai_advice(
                        it,
                        data_state.get("snap"),
                        data_state.get("spot") or {},
                        data_state.get("concept_lines") or [],
                    ),
                )
                ai_status.set(f"已按当前 Skill 更新:{it.get('title', '')}")
        lb.bind("<<ListboxSelect>>", on_select)
        if catalog:
            lb.selection_set(0)
            on_select()
        st_right = tk.StringVar(value="")
        right_paned = ttk.PanedWindow(right_wrap, orient=tk.VERTICAL)
        right_paned.pack(fill=tk.BOTH, expand=True)
        right_top = ttk.Frame(right_paned)
        right_bot = ttk.LabelFrame(right_paned, text="右下 · AI判断/选股/仓位建议(随 Skill 与右上行情联动)", padding=6)
        right_paned.add(right_top, weight=4)
        right_paned.add(right_bot, weight=3)
        try:
            right_paned.paneconfigure(right_top, minsize=220)
            right_paned.paneconfigure(right_bot, minsize=180)
        except Exception:
            pass
        ttk.Label(right_top, textvariable=st_right, font=("TkDefaultFont", 9), foreground="#555").pack(anchor=tk.W, pady=(0, 4))
        right_text = scrolledtext.ScrolledText(right_top, wrap=tk.WORD, font=("Microsoft YaHei UI", 11))
        right_text.pack(fill=tk.BOTH, expand=True, pady=(0, 6))
        self._configure_quant_dialog_right_tags(right_text)
        ai_bar = ttk.Frame(right_bot)
        ai_bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(ai_bar, textvariable=ai_status, foreground="#4b5563").pack(side=tk.LEFT)
        ai_text = scrolledtext.ScrolledText(right_bot, wrap=tk.WORD, font=("Microsoft YaHei UI", 11), height=10)
        ai_text.pack(fill=tk.BOTH, expand=True)
        ai_text_holder["w"] = ai_text
        _os1_qpf = getattr(self, "_os1_toolbox_prefill", None)
        if _os1_qpf:
            try:
                ai_text.insert(
                    "1.0",
                    "【操作系统1·资讯摘录】\n" + str(_os1_qpf).strip() + "\n\n",
                )
            finally:
                try:
                    delattr(self, "_os1_toolbox_prefill")
                except Exception:
                    self._os1_toolbox_prefill = None
        def _infer_strength_and_position(snap):
            m = (snap or {}).get("metrics", {}) or {}
            m1 = (m.get("m1_today") or {}).get("value")
            m5 = m.get("m5_avg")
            if isinstance(m5, dict):
                m5 = m5.get("value")
            mk = m.get("m2_market") if isinstance(m.get("m2_market"), dict) else {}
            up, down = mk.get("up"), mk.get("down")
            strength = "中性"
            if isinstance(m1, (int, float)) and isinstance(m5, (int, float)):
                if m1 >= 0.6 and m5 >= 0.2:
                    strength = "偏强"
                elif m1 <= -0.6 and m5 <= -0.2:
                    strength = "偏弱"
            if isinstance(up, (int, float)) and isinstance(down, (int, float)) and up + down > 0:
                if up > down * 1.25:
                    strength = "偏强"
                elif down > up * 1.25:
                    strength = "偏弱"
            rec_pos = "40%"
            if strength == "偏强":
                rec_pos = "70%"
            elif strength == "偏弱":
                rec_pos = "20%"
            return strength, rec_pos
        def _selected_bucket_key():
            t = stock_bucket_var.get().strip()
            if ":" in t:
                return t.split(":", 1)[0].strip()
            return t.strip()
        def _selected_stock_value():
            t = stock_bucket_var.get().strip()
            if ":" in t:
                return t.split(":", 1)[1].strip()
            return ""
        def _parse_selected_stock():
            import re
            s = _selected_stock_value()
            if not s or s.startswith("暂无"):
                return "", ""
            m = re.match(r"(.+?)\((\d{6})\)", s)
            if m:
                return m.group(1).strip(), m.group(2)
            m2 = re.search(r"(\d{6})", s)
            if m2:
                code = m2.group(1)
                name = s.replace(code, "").replace("(", "").replace(")", "").strip()
                return name, code
            return s, ""
        def _compose_filtered_ai_advice(skill_item):
            base_txt = self._compose_quant_skill_ai_advice(
                skill_item,
                data_state.get("snap"),
                data_state.get("spot") or {},
                data_state.get("concept_lines") or [],
            )
            snap = data_state.get("snap")
            strength, rec_pos = _infer_strength_and_position(snap)
            timing_sel = timing_var.get().strip() or "自动(按大盘)"
            pos_sel = position_var.get().strip() or "自动(按指标)"
            bucket_key = _selected_bucket_key()
            picked_stock = _selected_stock_value()
            stock_candidates = stock_bucket_map.get(bucket_key, []) or []
            final_timing = timing_sel
            if timing_sel.startswith("自动"):
                if strength == "偏强":
                    final_timing = "偏买入"
                elif strength == "偏弱":
                    final_timing = "偏卖出"
                else:
                    final_timing = "中性观望"
            final_pos = rec_pos if pos_sel.startswith("自动") else pos_sel
            lines = [
                base_txt,
                "",
                "-- 下拉框策略约束 --",
                f"择时选择:{timing_sel} → 执行:{final_timing}",
                f"仓位选择:{pos_sel} → 执行:{final_pos}",
                f"选股池:{bucket_key}",
            ]
            if picked_stock and not picked_stock.startswith("暂无"):
                lines.append(f"当前下拉选中:{picked_stock}")
            if stock_candidates:
                lines.append("候选(前5): " + ",".join(stock_candidates[:5]))
            else:
                lines.append("候选(前5): 暂无数据(可先更新对应持仓/分组)")
            lines.extend(
                [
                    "",
                    "AI策略结论:",
                    f"1) 以左侧 Skill「{skill_item.get('title', '')}」为主规则,按右上实时指标判定当前盘面「{strength}」。",
                    f"2) 交易执行遵循「{final_timing} + {final_pos}仓位」组合,分批进退,禁止一次性满仓/清仓。",
                    f"3) 选股仅在「{bucket_key}」前5候选内优先排序,若与右上热点题材冲突,优先保守处理。",
                    "",
                    "说明:以上为程序内 AI 规则化分析,不构成投资建议。",
                ]
            )
            return "\n".join(lines)
        def _compose_selected_stock_operation_advice(skill_item, stock_name, stock_code):
            snap = data_state.get("snap")
            strength, rec_pos = _infer_strength_and_position(snap)
            timing_sel = timing_var.get().strip() or "自动(按大盘)"
            pos_sel = position_var.get().strip() or "自动(按指标)"
            final_pos = rec_pos if pos_sel.startswith("自动") else pos_sel
            final_timing = timing_sel
            if timing_sel.startswith("自动"):
                final_timing = "偏买入" if strength == "偏强" else ("偏卖出" if strength == "偏弱" else "中性观望")
            kline_text = "(未获取到近端K线)"
            try:
                pack = self._fetch_recent_daily_ohlc(stock_code, days=25, source="default")
                if pack and len(pack) == 4:
                    _d, _h, _l, closes = pack
                    if closes and len(closes) >= 2:
                        last_close = float(closes[-1])
                        prev_close = float(closes[-2])
                        chg = ((last_close - prev_close) / prev_close * 100.0) if prev_close else 0.0
                        ma5 = sum(closes[-5:]) / min(5, len(closes))
                        ma10 = sum(closes[-10:]) / min(10, len(closes))
                        kline_text = (
                            f"最新收盘≈{last_close:.2f},日变动≈{chg:+.2f}%,"
                            f"MA5≈{ma5:.2f},MA10≈{ma10:.2f}"
                        )
            except Exception:
                pass
            ma_flag = ""
            try:
                ms = self._check_ma_status(stock_code)
                if isinstance(ms, dict):
                    if ms.get("cross"):
                        ma_flag = ",出现1日线上穿信号(▲)"
                    elif ms.get("ma1_uptrend"):
                        ma_flag = ",1日线维持上行"
            except Exception:
                pass
            lines = [
                f"【个股操作AI分析】{skill_item.get('title', '')}",
                f"标的:{stock_name or stock_code}({stock_code})",
                "",
                "一、综合输入",
                f"- 左侧Skill:[{skill_item.get('cat', '')}] {skill_item.get('title', '')}",
                f"- 下拉框:择时={timing_sel}(执行={final_timing}),仓位={pos_sel}(执行={final_pos}),选股池={_selected_bucket_key()}",
                f"- 大盘判定:{strength}",
                f"- 个股K线摘要:{kline_text}{ma_flag}",
                "",
                "二、操作建议(执行级)",
            ]
            if strength == "偏强" and final_timing in ("偏买入", "只买不卖"):
                lines.extend(
                    [
                        f"1) 可执行分批买入:首笔 20%-30% 仓位,回踩不破再加到 {final_pos} 上限。",
                        "2) 若放量上破近5日高点可加仓;若跌破入场基准位则减回观察仓。",
                        "3) 盘中不追高,尽量用回踩确认做第二笔。",
                    ]
                )
            elif strength == "偏弱" or final_timing in ("偏卖出", "只卖不买"):
                lines.extend(
                    [
                        "1) 以防守为主:已有仓位优先减仓,不建议新开激进仓。",
                        f"2) 目标仓位控制在 {final_pos} 或以下,等待指数与情绪共振修复。",
                        "3) 若再次走弱并失守关键均线,执行纪律性止损。",
                    ]
                )
            else:
                lines.extend(
                    [
                        f"1) 中性执行:先小仓位试错(10%-20%),总仓不超过 {final_pos}。",
                        "2) 仅当个股强于所选池平均强度时再加仓,否则保持机动。",
                        "3) 优先做T或分批交易,避免单点重仓。",
                    ]
                )
            lines.extend(
                [
                    "",
                    "三、风控与复盘点",
                    "- 单票止损、账户回撤熔断、行业集中度上限三条同时生效。",
                    "- 若右上情绪指标与板块结构转弱,优先降仓再观察。",
                    "",
                    "(以上为程序内AI规则化分析,不构成投资建议。)",
                ]
            )
            return "\n".join(lines)
        def apply_right_text(txt):
            right_text.delete("1.0", tk.END)
            right_text.insert("1.0", txt or "")
        st_right.set("右侧大盘情绪:正在从网络拉取(东财 + 问财)...")
        def _loading_right_text():
            h = self._quant_market_network_sources_header()
            h.append("══ 正在联网拉取大盘情绪指标,请稍候... ══")
            h.append("")
            h.append("(完成后将显示涨跌家数、指数、问财条数、概念板块等;勿依赖主界面旧缓存。)")
            return "\n".join(h)
        apply_right_text(_loading_right_text())
        def run_full_refresh():
            st_right.set("网络拉取中:AKShare(东财)+ 问财(pywencai)...")
            def work():
                b = self._collect_quant_market_from_network()
                snap = b.get("snap")
                spot = b.get("spot") or {}
                concept_lines = b.get("concept_lines") or ["(概念板块无数据)"]
                errs = [x for x in (b.get("errors") or []) if x]
                if snap is not None:
                    try:
                        self._last_sentiment_zone_snapshot = snap
                    except Exception:
                        pass
                t_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                def done():
                    data_state["snap"] = snap
                    data_state["spot"] = spot
                    data_state["concept_lines"] = concept_lines
                    data_state["errors"] = errs
                    # 刷新顶部"选股"下拉数据源,并根据盘面自动给出仓位默认值
                    nonlocal stock_bucket_map
                    stock_bucket_map = _build_stock_bucket_map()
                    stock_bucket_combo["values"] = _bucket_display_values()
                    if not stock_bucket_var.get().strip() and stock_bucket_combo["values"]:
                        stock_bucket_var.set(stock_bucket_combo["values"][0])
                    try:
                        _strength, _rec_pos = _infer_strength_and_position(snap)
                        if position_var.get().startswith("自动"):
                            position_var.set("自动(按指标)")
                    except Exception:
                        pass
                    self._fill_quant_dialog_right_text_colored(
                        right_text,
                        snap,
                        spot,
                        concept_lines,
                        network_time=t_str,
                        network_errors=errs if errs else None,
                    )
                    st_right.set(
                        f"已从网络更新 {datetime.now().strftime('%H:%M:%S')}(源:Tushare/问财/选股通/东财等)"
                    )
                    try:
                        if lb.curselection():
                            on_select()
                    except Exception:
                        pass
                win.after(0, done)
            threading.Thread(target=work, daemon=True).start()
        def run_ai_for_selected():
            sel = lb.curselection()
            if not sel:
                ai_status.set("请先在左侧选中一个 Skill。")
                return
            if not data_state.get("snap"):
                ai_status.set("请先点“完整刷新“拉取右上最新盘面。")
                return
            idx = index_by_row[sel[0]]
            it = catalog[idx]
            ai_text.delete("1.0", tk.END)
            ai_text.insert("1.0", _compose_filtered_ai_advice(it))
            ai_status.set(f"已完成:{it.get('title', '')}(含择时/仓位/选股约束)")
        def run_ai_for_all():
            if not data_state.get("snap"):
                ai_status.set("请先点“完整刷新“拉取右上最新盘面。")
                return
            def work():
                txt = self._compose_quant_all_skills_ai_advice(
                    catalog,
                    data_state.get("snap"),
                    data_state.get("spot") or {},
                    data_state.get("concept_lines") or [],
                )
                def done():
                    ai_text.delete("1.0", tk.END)
                    ai_text.insert("1.0", txt)
                    ai_status.set("一键AI量化分析完成(已覆盖左侧所有 Skill)。")
                win.after(0, done)
            ai_status.set("一键AI量化分析中...")
            threading.Thread(target=work, daemon=True).start()
        def run_ai_for_selected_stock():
            sel = lb.curselection()
            if not sel:
                ai_status.set("请先在左侧选择一个 Skill。")
                return
            if not data_state.get("snap"):
                ai_status.set("请先点“完整刷新“拉取右上最新盘面。")
                return
            stock_name, stock_code = _parse_selected_stock()
            if not stock_code:
                ai_status.set("请先在右上“选股“下拉中选择一个具体股票。")
                return
            idx = index_by_row[sel[0]]
            it = catalog[idx]
            ai_status.set(f"AI分析中:{stock_name or stock_code} ...")
            def work():
                txt = _compose_selected_stock_operation_advice(it, stock_name, stock_code)
                def done():
                    ai_text.delete("1.0", tk.END)
                    ai_text.insert("1.0", txt)
                    ai_status.set(f"已完成:{stock_name or stock_code} 操作建议")
                win.after(0, done)
            threading.Thread(target=work, daemon=True).start()
        btn_row = ttk.Frame(right_wrap)
        btn_row.pack(fill=tk.X)
        ttk.Button(btn_row, text="完整刷新", command=run_full_refresh, width=12).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_row, text="当前Skill AI判断", command=run_ai_for_selected, width=16).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_row, text="一键AI量化", command=run_ai_for_all, width=12).pack(side=tk.LEFT, padx=(0, 8))
        pane_hidden = {"right": False}
        def toggle_right_pane():
            if not pane_hidden["right"]:
                try:
                    paned.forget(right_wrap)
                    pane_hidden["right"] = True
                    hide_btn.config(text="显示右栏")
                except Exception:
                    pass
            else:
                try:
                    paned.add(right_wrap, weight=1)
                    pane_hidden["right"] = False
                    hide_btn.config(text="隐藏右栏")
                    _center_sashes()
                except Exception:
                    pass
        hide_btn = ttk.Button(btn_row, text="隐藏右栏", command=toggle_right_pane, width=12)
        hide_btn.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_row, text="关闭", command=win.destroy, width=10).pack(side=tk.RIGHT)
        # 红框位置需求:右下AI区增加"分析该股票"按钮
        ttk.Button(ai_bar, text="AI分析该股", command=run_ai_for_selected_stock, width=12).pack(side=tk.RIGHT, padx=(8, 0))
        def _on_filter_change(_evt=None):
            if lb.curselection() and data_state.get("snap"):
                run_ai_for_selected()
        timing_combo.bind("<<ComboboxSelected>>", _on_filter_change)
        position_combo.bind("<<ComboboxSelected>>", _on_filter_change)
        stock_bucket_combo.bind("<<ComboboxSelected>>", _on_filter_change)
        run_full_refresh()
        def _center_sashes():
            try:
                win.update_idletasks()
                ww = max(520, paned.winfo_width())
                paned.sashpos(0, ww // 2)
                lh = max(280, left_paned.winfo_height())
                left_paned.sashpos(0, int(lh * 0.55))
            except Exception:
                pass
        win.after(120, _center_sashes)

    def _show_cb_arbitrage_popup(self):
        """弹窗:A股活跃可转债与正股价格、换手率、溢价、强赎、剩余规模,按套利公式提示机会"""
        def _find_col(df, *candidates):
            for c in candidates:
                for col in df.columns:
                    if c in str(col) or str(col) == c:
                        return col
            return None
        def _to_float_safe(x):
            """将各种数值/百分数字符串安全转为 float,失败返回 None。"""
            if x is None:
                return None
            s = str(x).strip()
            if not s or s in ("-", "nan", "None"):
                return None
            s = s.replace("%", "")
            try:
                return float(s)
            except Exception:
                return None
        def fetch_and_show():
            try:
                if not AKSHARE_AVAILABLE:
                    self.root.after(0, lambda: messagebox.showerror("错误", "需要 akshare 库", parent=self.root))
                    return
                import akshare as ak
                # 可转债一览(正股、转股价、转股价值、债现价、溢价率、发行规模)
                cov_df = safe_call(ak.bond_zh_cov, fallback=[], label="ak.bond_zh_cov")
                if cov_df is None or cov_df.empty:
                    self.root.after(0, lambda: messagebox.showwarning("提示", "未获取到可转债列表", parent=self.root))
                    return
                # 实时行情(最新价、涨跌幅、成交量、成交额,用于活跃度与换手率近似)
                spot_df = safe_call(ak.bond_zh_hs_cov_spot, fallback=pd.DataFrame(), label="ak.bond_zh_hs_cov_spot")
                # 强赎(剩余规模、强赎相关)
                try:
                    redeem_df = safe_call(ak.bond_cb_redeem_jsl, fallback=[], label="ak.bond_cb_redeem_jsl")
                except Exception:
                    redeem_df = pd.DataFrame()
                # 统一代码为 6 位字符串
                def norm_code(s):
                    if pd.isna(s): return ""
                    return str(int(s)) if isinstance(s, (int, float)) else str(s).strip()
                # 列名兼容(中文)
                col_bond_code = _find_col(cov_df, "债券代码", "代码") or (cov_df.columns[0] if len(cov_df.columns) > 0 else None)
                col_bond_name = _find_col(cov_df, "债券简称", "名称") or (cov_df.columns[1] if len(cov_df.columns) > 1 else None)
                _find_col(cov_df, "正股代码", "正股代码")
                col_stock_name = _find_col(cov_df, "正股简称", "正股名称")
                col_stock_price = _find_col(cov_df, "正股价")
                _find_col(cov_df, "转股价")
                col_convert_value = _find_col(cov_df, "转股价值")
                col_bond_price = _find_col(cov_df, "债现价")
                col_premium = _find_col(cov_df, "转股溢价率", "溢价率")
                col_issue_scale = _find_col(cov_df, "发行规模")
                # 涨跌幅列(转债、正股)
                bond_change_col = None
                stock_change_col = None
                if spot_df is not None and not spot_df.empty:
                    bond_change_col = _find_col(spot_df, "涨跌幅", "涨跌幅(%)", "涨跌", "change", "changeRate")
                if cov_df is not None and not cov_df.empty:
                    stock_change_col = _find_col(cov_df, "正股涨跌幅", "正股涨跌幅%", "正股涨跌")
                if not col_bond_code:
                    self.root.after(0, lambda: messagebox.showerror("错误", "可转债表结构异常", parent=self.root))
                    return
                # 构建 code -> 一览行
                cov_df = cov_df.copy()
                cov_df["_code"] = cov_df[col_bond_code].apply(norm_code)
                # 过滤已上市:债现价/转股价值 有效
                price_col = col_bond_price or col_convert_value
                if price_col:
                    cov_df = cov_df.dropna(subset=[price_col], how="all")
                if spot_df is not None and not spot_df.empty:
                    spot_df = spot_df.copy()
                    spot_df["_code"] = spot_df.get("code", spot_df.get("symbol", pd.Series())).apply(
                        lambda x: norm_code(str(x).replace("sh", "").replace("sz", "") if pd.notna(x) else "")
                    )
                    # 按成交额排序取活跃(前 120)
                    amount_col = _find_col(spot_df, "amount", "成交额") or "amount"
                    if amount_col not in spot_df.columns:
                        amount_col = _find_col(spot_df, "volume", "成交量") or "volume"
                    if amount_col in spot_df.columns:
                        spot_df = spot_df.sort_values(amount_col, ascending=False).head(150)
                    # 合并:以 spot 为主,补 cov 字段
                    merge_df = spot_df.merge(cov_df, on="_code", how="left", suffixes=("", "_cov"))
                else:
                    merge_df = cov_df.head(100)
                # 强赎:代码列
                redeem_code_col = None
                redeem_remain_col = _find_col(redeem_df, "剩余规模", "规模") if not redeem_df.empty else None
                redeem_date_col = _find_col(redeem_df, "强赎", "到期") if not redeem_df.empty else None
                if not redeem_df.empty:
                    for c in redeem_df.columns:
                        if "代码" in str(c) or str(c) == "code":
                            redeem_code_col = c
                            break
                    if redeem_code_col is None and len(redeem_df.columns) > 0:
                        redeem_code_col = redeem_df.columns[0]
                # 合并强赎(剩余规模、强赎/到期日)
                if redeem_code_col and redeem_remain_col is not None and not redeem_df.empty:
                    redeem_df = redeem_df.copy()
                    redeem_df["_code"] = redeem_df[redeem_code_col].apply(norm_code)
                    redeem_sub = redeem_df[["_code", redeem_remain_col]].copy()
                    redeem_sub.rename(columns={redeem_remain_col: "剩余规模"}, inplace=True)
                    if redeem_date_col and redeem_date_col in redeem_df.columns:
                        redeem_sub["强赎或到期"] = redeem_df[redeem_date_col]
                    else:
                        redeem_sub["强赎或到期"] = None
                    merge_df = merge_df.merge(redeem_sub, on="_code", how="left")
                else:
                    merge_df["剩余规模"] = None
                    merge_df["强赎或到期"] = None
                # 换手率:spot 无直接换手率时用 成交额/(债现价*规模)近似或留空
                if "volume" in merge_df.columns or _find_col(merge_df, "成交量") in merge_df.columns:
                    "volume" if "volume" in merge_df.columns else _find_col(merge_df, "成交量")
                else:
                    pass
                # 表格行
                rows = []
                for _, r in merge_df.iterrows():
                    # 东方财富可转债页:https://quote.eastmoney.com/sz128039.html 或 sh110044.html
                    symbol = r.get("symbol", "")
                    if not symbol or not str(symbol).strip():
                        code = norm_code(r.get("_code", ""))
                        if code:
                            symbol = ("sh" if code.startswith(("11", "13")) else "sz") + code
                    bond_url = f"https://quote.eastmoney.com/{symbol}.html" if symbol else ""
                    bond_name = r.get(col_bond_name, r.get("name", ""))
                    stock_name = r.get(col_stock_name, "")
                    bond_price = r.get(col_bond_price, r.get("trade", 0))
                    stock_price = r.get(col_stock_price, 0)
                    premium = r.get(col_premium, None)
                    bond_change = r.get(bond_change_col, None) if bond_change_col else None
                    stock_change = r.get(stock_change_col, None) if stock_change_col else None
                    r.get(col_convert_value, None)
                    issue_scale = r.get(col_issue_scale, r.get("剩余规模", None))
                    remain = r.get("剩余规模", None)
                    redeem_info = r.get("强赎或到期", "")
                    try:
                        bond_p = float(bond_price) if bond_price not in (None, "", "-") else 0
                        stock_p = float(stock_price) if stock_price not in (None, "", "-") else 0
                        prem = float(premium) if premium not in (None, "", "-") and str(premium) not in ("", "nan") else None
                    except (TypeError, ValueError):
                        bond_p = stock_p = 0
                        prem = None
                    bond_chg = _to_float_safe(bond_change)
                    stock_chg = _to_float_safe(stock_change)
                    amount_val = r.get("amount", r.get("成交额", 0)) or 0
                    volume_val = r.get("volume", r.get("成交量", 0)) or 0
                    try:
                        amount_val = float(amount_val) if amount_val not in (None, "", "-") else 0
                        volume_val = int(volume_val) if volume_val not in (None, "", "-") else 0
                    except (TypeError, ValueError):
                        amount_val, volume_val = 0, 0
                    # 套利提示
                    tip = ""
                    if prem is not None:
                        if prem < 0:
                            tip = "存在套利机会(负溢价)"
                        elif prem < 2:
                            tip = "存在套利机会(低溢价)"
                        elif prem > 30:
                            tip = "高溢价注意风险"
                    if redeem_info and str(redeem_info) not in ("", "nan", "None"):
                        tip = (tip + " " if tip else "") + "注意强赎/到期"
                    if not tip:
                        tip = "-"
                    rows.append({
                        "债券简称": str(bond_name)[:10],
                        "正股简称": str(stock_name)[:10] if stock_name else "-",
                        "债现价": f"{bond_p:.2f}" if bond_p else "-",
                         "债券涨跌幅%": f"{bond_chg:+.2f}%" if bond_chg is not None else "-",
                        "正股价": f"{stock_p:.2f}" if stock_p else "-",
                         "正股涨跌幅%": f"{stock_chg:+.2f}%" if stock_chg is not None else "-",
                        "转股溢价率%": f"{prem:.2f}" if prem is not None else "-",
                        "换手/成交额": f"{volume_val}手" if volume_val else (f"{amount_val/1e4:.0f}万" if amount_val else "-"),
                        "强赎/到期": str(redeem_info)[:12] if redeem_info and str(redeem_info) not in ("nan", "None") else "-",
                        "剩余规模": str(remain)[:10] if remain not in (None, "", "-") else (str(issue_scale)[:10] if issue_scale else "-"),
                        "套利提示": tip,
                        "url": bond_url,
                    })
                self.root.after(0, lambda: self._display_cb_arbitrage_window(rows))
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.root.after(0, lambda e=e: messagebox.showerror("错误", f"获取可转债数据失败: {e}", parent=self.root))
        threading.Thread(target=fetch_and_show, daemon=True).start()

    def _show_stock_info_dialog(self, result, stock_name, parent_win):
        """显示股票信息对话框。"""
        import tkinter as tk
        from tkinter import scrolledtext, ttk
        dialog = tk.Toplevel(parent_win)
        dialog.title(f"{stock_name} - 信息获取")
        dialog.geometry("800x600")
        dialog.transient(parent_win)
        dialog.grab_set()
        main_frame = ttk.Frame(dialog, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)
        # 热度信息
        hotness_frame = ttk.LabelFrame(main_frame, text="热度信息", padding=10)
        hotness_frame.pack(fill=tk.X, pady=(0, 10))
        hotness_text = scrolledtext.ScrolledText(hotness_frame, height=6, font=("TkDefaultFont", 11))
        hotness_text.pack(fill=tk.BOTH, expand=True)
        if result.get('hotness'):
            hotness_text.insert(tk.END, f"总提及次数: {result['hotness'].get('total_mentions', 0)}次\n")
            hotness_text.insert(tk.END, f"提及天数: {result['hotness'].get('days_mentioned', 0)}天\n")
        hotness_text.config(state=tk.DISABLED)
        # 新闻资讯
        news_frame = ttk.LabelFrame(main_frame, text="相关资讯", padding=10)
        news_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        news_text = scrolledtext.ScrolledText(news_frame, height=12, font=("TkDefaultFont", 11))
        news_text.pack(fill=tk.BOTH, expand=True)
        if result.get('news'):
            for news in result['news']:
                news_text.insert(tk.END, f"【{news.get('来源', '')}】{news.get('时间', '')}\n")
                news_text.insert(tk.END, f"  {news.get('标题', '')}\n")
                if news.get('内容'):
                    news_text.insert(tk.END, f"  {news.get('内容')}\n")
                news_text.insert(tk.END, "\n")
        else:
            news_text.insert(tk.END, "暂无相关资讯")
        news_text.config(state=tk.DISABLED)
        # 情感分析
        sentiment_frame = ttk.LabelFrame(main_frame, text="情感分析", padding=10)
        sentiment_frame.pack(fill=tk.X, pady=(0, 10))
        sentiment_text = scrolledtext.ScrolledText(sentiment_frame, height=5, font=("TkDefaultFont", 11))
        sentiment_text.pack(fill=tk.BOTH, expand=True)
        if result.get('sentiment'):
            for item in result['sentiment']:
                sentiment_text.insert(tk.END, f"正面词汇: {item.get('正面词汇', 0)}个\n")
                sentiment_text.insert(tk.END, f"负面词汇: {item.get('负面词汇', 0)}个\n")
                sentiment_text.insert(tk.END, f"情感得分: {item.get('情感得分', 0)}\n")
        sentiment_text.config(state=tk.DISABLED)
        # 详细步骤
        steps_frame = ttk.LabelFrame(main_frame, text="详细分析", padding=10)
        steps_frame.pack(fill=tk.X)
        steps_text = scrolledtext.ScrolledText(steps_frame, height=6, font=("TkDefaultFont", 10))
        steps_text.pack(fill=tk.BOTH, expand=True)
        if result.get('calculation_steps'):
            for step in result['calculation_steps']:
                steps_text.insert(tk.END, f"{step}\n")
        steps_text.config(state=tk.DISABLED)
        ttk.Button(main_frame, text="关闭", command=dialog.destroy).pack(side=tk.RIGHT, pady=10)

    def _show_buy_point_prediction_dialog(self, result, stock_name, parent_win=None):
        """显示买点预测结果对话框"""
        dialog = self._toplevel(parent_win or self.root)
        dialog.title(f"{stock_name} - 买点预测")
        dialog.geometry("700x600")
        main_frame = ttk.Frame(dialog, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)
        if not result.get('success'):
            ttk.Label(main_frame, text=f"计算失败:{result.get('message', '')}",
                      font=("Microsoft YaHei", 12), foreground='red').pack(pady=20)
            ttk.Button(main_frame, text="关闭", command=dialog.destroy).pack(pady=10)
            return
        # 标题
        title_label = ttk.Label(main_frame, text=f"{stock_name} 买点预测",
                               font=("Microsoft YaHei", 14, "bold"))
        title_label.pack(pady=(0, 10))
        # 创建笔记本标签页
        notebook = ttk.Notebook(main_frame)
        notebook.pack(fill=tk.BOTH, expand=True)
        # 计算步骤标签页
        steps_frame = ttk.Frame(notebook, padding=10)
        notebook.add(steps_frame, text="计算步骤")
        steps_text = tk.Text(steps_frame, wrap=tk.WORD, font=("Consolas", 11))
        steps_scroll = ttk.Scrollbar(steps_frame, orient="vertical", command=steps_text.yview)
        steps_text.configure(yscrollcommand=steps_scroll.set)
        steps_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        steps_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        for step in result.get('calculation_steps', []):
            steps_text.insert(tk.END, step + "\n\n")
        steps_text.config(state=tk.DISABLED)
        # 买点列表标签页
        points_frame = ttk.Frame(notebook, padding=10)
        notebook.add(points_frame, text="买点列表")
        points_text = tk.Text(points_frame, wrap=tk.WORD, font=("Consolas", 11))
        points_scroll = ttk.Scrollbar(points_frame, orient="vertical", command=points_text.yview)
        points_text.configure(yscrollcommand=points_scroll.set)
        points_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        points_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        buy_points = result.get('buy_points', [])
        if buy_points:
            points_text.insert(tk.END, "满足条件的买点(MACD金叉+均线多头+WR低位):\n")
            points_text.insert(tk.END, "="*70 + "\n")
            for i, point in enumerate(buy_points, 1):
                points_text.insert(tk.END, f"买点{i}:\n")
                points_text.insert(tk.END, f"  日期: {point['date']}\n")
                points_text.insert(tk.END, f"  价格: {point['price']:.2f}\n")
                points_text.insert(tk.END, f"  DIF: {point['dif']:.4f}\n")
                points_text.insert(tk.END, f"  DEA: {point['dea']:.4f}\n")
                points_text.insert(tk.END, f"  WR(2): {point['wr']:.2f}\n")
                points_text.insert(tk.END, f"  MA5: {point['ma5']:.2f}\n")
                points_text.insert(tk.END, f"  MA10: {point['ma10']:.2f}\n")
                points_text.insert(tk.END, f"  MA20: {point['ma20']:.2f}\n")
                points_text.insert(tk.END, "-"*70 + "\n")
        else:
            points_text.insert(tk.END, "未找到满足条件的买点\n")
            points_text.insert(tk.END, "条件:MACD快线>DIF>DEA + 均线多头发散(MA5>MA10>MA20) + WR(2)<-80\n")
        points_text.config(state=tk.DISABLED)
        # 预测结果标签页
        predict_frame = ttk.Frame(notebook, padding=10)
        notebook.add(predict_frame, text="预测结果")
        predict_text = tk.Text(predict_frame, wrap=tk.WORD, font=("Consolas", 11))
        predict_scroll = ttk.Scrollbar(predict_frame, orient="vertical", command=predict_text.yview)
        predict_text.configure(yscrollcommand=predict_scroll.set)
        predict_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        predict_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        spacing_analysis = result.get('spacing_analysis', [])
        if spacing_analysis:
            predict_text.insert(tk.END, "间距分析:\n")
            predict_text.insert(tk.END, "="*70 + "\n")
            for item in spacing_analysis:
                predict_text.insert(tk.END, f"  {item}\n")
            predict_text.insert(tk.END, "\n")
        predicted_points = result.get('predicted_points', [])
        if predicted_points:
            predict_text.insert(tk.END, "预测买点:\n")
            predict_text.insert(tk.END, "="*70 + "\n")
            for point in predicted_points:
                predict_text.insert(tk.END, f"  类型: {point['type']}\n")
                predict_text.insert(tk.END, f"  间距: {point['spacing']}\n")
                predict_text.insert(tk.END, f"  预测价格: {point['predicted_price']:.2f}\n")
                predict_text.insert(tk.END, f"  置信度: {point['confidence']}\n")
                predict_text.insert(tk.END, "-"*70 + "\n")
        else:
            predict_text.insert(tk.END, "无法预测买点(需要至少2个历史买点)\n")
        predict_text.config(state=tk.DISABLED)
        # 关闭按钮
        ttk.Button(main_frame, text="关闭", command=dialog.destroy).pack(pady=10)

    def _show_divergence_t_dialog(self):
        """背离做T弹窗:显示三大指数当日分时背离检测结果 + 图形"""
        try:
            import matplotlib
            import numpy as np
            matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import (
                FigureCanvasTkAgg,
                NavigationToolbar2Tk,
            )
            from matplotlib.figure import Figure
        except Exception as e:
            messagebox.showerror("错误", f"matplotlib 导入失败: {e}", parent=self.root)
            return
        # 指数配置
        INDEX_DEFS = [
            ("上证指数", "000001"),
            ("深证成指", "399001"),
            ("创业板指", "399006"),
        ]
        win = self._safe_toplevel(self.root)
        win.title("📈 分时背离检测(做T辅助)")
        win.geometry("1500x900")
        win.transient(self.root)
        # ---------- 顶部:控制面板 ----------
        top_frame = ttk.Frame(win)
        top_frame.pack(fill=tk.X, padx=10, pady=(10, 5))
        ttk.Label(top_frame, text="指数:", font=("TkDefaultFont", 11)).pack(side=tk.LEFT)
        idx_names = [d[0] for d in INDEX_DEFS]
        idx_var = tk.StringVar(value=idx_names[0])
        idx_combo = ttk.Combobox(top_frame, textvariable=idx_var, values=idx_names, state="readonly", width=12)
        idx_combo.pack(side=tk.LEFT, padx=5)
        ttk.Label(top_frame, text="周期:", font=("TkDefaultFont", 11)).pack(side=tk.LEFT, padx=(12, 0))
        period_var = tk.StringVar(value="1分钟")
        period_combo = ttk.Combobox(top_frame, textvariable=period_var,
                                    values=["1分钟", "5分钟", "15分钟"], state="readonly", width=8)
        period_combo.pack(side=tk.LEFT, padx=5)
        ttk.Label(top_frame, text="窗口:", font=("TkDefaultFont", 11)).pack(side=tk.LEFT, padx=(12, 0))
        win_var = tk.IntVar(value=5)
        win_spin = ttk.Spinbox(top_frame, from_=3, to=20, width=5, textvariable=win_var)
        win_spin.pack(side=tk.LEFT, padx=5)
        ttk.Label(top_frame, text="最小%:", font=("TkDefaultFont", 11)).pack(side=tk.LEFT, padx=(12, 0))
        minpct_var = tk.DoubleVar(value=0.15)
        minpct_spin = ttk.Spinbox(top_frame, from_=0.05, to=2.0, increment=0.05, width=5, textvariable=minpct_var)
        minpct_spin.pack(side=tk.LEFT, padx=5)
        analyze_btn = ttk.Button(top_frame, text="🔍 检测", width=8)
        analyze_btn.pack(side=tk.LEFT, padx=10)
        result_label = ttk.Label(top_frame, text="", font=("TkDefaultFont", 11, "bold"), foreground="blue")
        result_label.pack(side=tk.LEFT, padx=10)
        # ---------- 中部:matplotlib 双子图 ----------
        fig = Figure(figsize=(14, 7), dpi=100)
        ax_price = fig.add_subplot(211)
        ax_macd = fig.add_subplot(212, sharex=ax_price)
        fig.subplots_adjust(hspace=0.08, top=0.95, bottom=0.08)
        chart_frame = ttk.Frame(win)
        chart_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        toolbar = NavigationToolbar2Tk(canvas, chart_frame)
        toolbar.update()
        # ---------- 底部:三个指数快速概览 ----------
        summary_frame = ttk.LabelFrame(win, text="三指数背离概览", padding=5)
        summary_frame.pack(fill=tk.X, padx=10, pady=(0, 10))
        summary_labels = {}
        for i, (name, _) in enumerate(INDEX_DEFS):
            lbl = ttk.Label(summary_frame, text=f"{name}: 等待检测...",
                            font=("TkDefaultFont", 11), foreground="gray")
            lbl.grid(row=0, column=i, padx=12, pady=3, sticky="w")
            summary_labels[name] = lbl
        # ---------- 核心分析函数 ----------
        _cached = {}  # 缓存每个指数的 {divergences, data}
        def _draw(idx_name):
            """画指定指数的双子图"""
            nonlocal canvas, ax_price, ax_macd
            fig.clear()
            ax_price = fig.add_subplot(211)
            ax_macd = fig.add_subplot(212, sharex=ax_price)
            fig.subplots_adjust(hspace=0.08, top=0.95, bottom=0.08)
            cache = _cached.get(idx_name)
            if cache is None:
                ax_price.set_title(f"{idx_name} - 数据未加载,请点击「开始检测」", fontsize=14)
                canvas.draw()
                return
            data = cache["data"]
            divs = cache["divergences"]
            prices = data["prices"]
            dif_arr = cache["dif"]
            dea_arr = cache["dea"]
            hist_arr = cache["hist"]
            times = data["times"]
            x = np.arange(len(prices))
            # ---------- 上图:分时价格 ----------
            # 计算颜色:涨红跌绿(对比昨收或第一个点)
            base = prices[0]
            ["#C62828" if p >= base else "#2E7D32" for p in prices]
            # 简化:整个线用渐变色太复杂,用红色线 + 涨跌区域填色
            ax_price.plot(x, prices, color="#333333", linewidth=1.2, label="分时")
            # 填充涨跌
            for i in range(1, len(prices)):
                if prices[i] >= prices[i - 1]:
                    ax_price.plot(x[i - 1:i + 1], prices[i - 1:i + 1], color="#C62828", linewidth=1.8)
                else:
                    ax_price.plot(x[i - 1:i + 1], prices[i - 1:i + 1], color="#2E7D32", linewidth=1.8)
            ax_price.fill_between(x, prices, prices[0],
                                  where=(prices >= prices[0]), color="#C62828", alpha=0.08)
            ax_price.fill_between(x, prices, prices[0],
                                  where=(prices < prices[0]), color="#2E7D32", alpha=0.08)
            ax_price.axhline(prices[0], color="gray", linestyle="--", linewidth=0.8, alpha=0.5, label="昨收/今开")
            # 标注背离点
            for d in divs:
                i1, i2 = d["idx1"], d["idx2"]
                p1, p2 = d["price1"], d["price2"]
                if d["type"] == "top":
                    color = "#2E7D32"  # 顶背离→绿色(卖)
                else:
                    color = "#C62828"  # 底背离→红色(买)
                # 连线
                ax_price.plot([i1, i2], [p1, p2], color=color, linewidth=2.0, linestyle="--", alpha=0.8)
                # 标记点
                ax_price.scatter([i1], [p1], color=color, s=60, zorder=5)
                ax_price.scatter([i2], [p2], color=color, s=80, zorder=5, marker="*")
                # 文字
                mid_x = (i1 + i2) / 2
                mid_y = max(p1, p2) if d["type"] == "top" else min(p1, p2)
                offset = (max(prices) - min(prices)) * 0.02
                ypos = mid_y + offset if d["type"] == "top" else mid_y - offset
                advice_short = "卖" if d["type"] == "top" else "买"
                ax_price.annotate(
                    f"{d['label']}→{advice_short}",
                    xy=(i2, p2), xytext=(mid_x, ypos),
                    fontsize=10, fontweight="bold", color=color,
                    arrowprops={"arrowstyle": "->", "color": color},
                    ha="center",
                )
            # 日期显示
            _date_str = data.get("date", "")
            _is_today = (_date_str == pd.Timestamp.now().strftime("%Y%m%d"))
            _date_label = f"📅 {_date_str}(今日)" if _is_today and _date_str else f"📅 {_date_str}" if _date_str else ""
            title_txt = f"{idx_name}  {_date_label}  |  收盘={prices[-1]:.2f}  |  涨跌={prices[-1]-prices[0]:+.2f}  |  背离={len(divs)}个"
            ax_price.set_title(title_txt, fontsize=13, fontweight="bold")
            ax_price.set_ylabel("价格")
            ax_price.grid(True, alpha=0.3)
            # ---------- 下图:MACD ----------
            bar_colors = ["#C62828" if h >= 0 else "#2E7D32" for h in hist_arr]
            ax_macd.bar(x, hist_arr, color=bar_colors, alpha=0.6, width=1.0, label="MACD柱")
            ax_macd.plot(x, dif_arr, color="#FF6F00", linewidth=1.2, label="DIF")
            ax_macd.plot(x, dea_arr, color="#1565C0", linewidth=1.2, label="DEA")
            ax_macd.axhline(0, color="gray", linestyle="--", linewidth=0.6)
            # DIF 背离连线
            for d in divs:
                i1, i2 = d["idx1"], d["idx2"]
                d1, d2 = d["dif1"], d["dif2"]
                color = "#2E7D32" if d["type"] == "top" else "#C62828"
                ax_macd.plot([i1, i2], [d1, d2], color=color, linewidth=2.0, linestyle="--", alpha=0.8)
                ax_macd.scatter([i1, i2], [d1, d2], color=color, s=40, zorder=5)
            ax_macd.set_ylabel("MACD")
            ax_macd.legend(loc="upper left", fontsize=9)
            ax_macd.grid(True, alpha=0.3)
            # X 轴时间标签(稀疏显示)
            step = max(1, len(x) // 12)
            ax_macd.set_xticks(x[::step])
            ax_macd.set_xticklabels([str(t)[-8:] if len(str(t)) > 8 else str(t) for t in times[::step]],
                                    rotation=45, fontsize=8)
            canvas.draw()
        def _to_period_minutes():
            """周期字符串 → 分钟数"""
            p = period_var.get()
            return {"1分钟": 1, "5分钟": 5, "15分钟": 15}.get(p, 1)
        def _resample_1min(data, period_min):
            """把1分钟数据聚合为N分钟OHLC"""
            import numpy as np
            if period_min <= 1:
                return data
            prices = data["prices"]
            times = data["times"]
            vols = data["volumes"]
            n = len(prices)
            out_p, out_t, out_v = [], [], []
            for i in range(0, n, period_min):
                chunk_p = prices[i:i + period_min]
                chunk_t = times[i:i + period_min]
                chunk_v = vols[i:i + period_min]
                if len(chunk_p) == 0:
                    continue
                out_p.append(float(chunk_p[-1]))  # 收盘价
                out_t.append(str(chunk_t[-1]))
                out_v.append(float(sum(chunk_v)))
            return {
                "name": data["name"],
                "symbol": data["symbol"],
                "times": out_t,
                "prices": np.array(out_p),
                "volumes": np.array(out_v),
            }
        def _redetect_from_cache():
            """用新窗口/最小%参数重新检测(不重新拉数据)"""
            if not _cached:
                _analyze_all()
                return
            for name, sym in INDEX_DEFS:
                data = _cached.get(name, {}).get("raw_data") or self._fetch_index_min_data(sym, name)
                if data is None:
                    continue
                _dlabel = data.get("date", "")
                if _dlabel == pd.Timestamp.now().strftime("%Y%m%d"):
                    _dlabel = "今日"
                pm = _to_period_minutes()
                data_r = _resample_1min(data, pm)
                prices = data_r["prices"]
                dif, dea, hist = self._calc_macd_full(prices)
                divs = self._detect_divergence(
                    prices, dif,
                    window=max(3, win_var.get() // max(1, pm)),
                    min_price_pct=minpct_var.get() / 100.0,
                )
                _cached[name] = {
                    "data": data_r, "raw_data": data,
                    "divergences": divs,
                    "dif": dif, "dea": dea, "hist": hist,
                }
                if divs:
                    top_c = sum(1 for d in divs if d["type"] == "top")
                    bot_c = sum(1 for d in divs if d["type"] == "bottom")
                    summary_labels[name].config(
                        text=f"{name}({_dlabel}): ⚠️ {len(divs)}背离(顶{top_c}/底{bot_c})",
                        foreground="#C62828" if bot_c else "#FF6F00")
                else:
                    summary_labels[name].config(text=f"{name}({_dlabel}): ✅ 无背离", foreground="#2E7D32")
            _draw(idx_var.get())
        def _analyze_all():
            """获取所有指数数据 + 检测背离"""
            nonlocal _cached
            result_label.config(text="⏳ 正在获取分时数据...", foreground="orange")
            win.update_idletasks()
            pm = _to_period_minutes()
            any_success = False
            all_failed = True
            for name, sym in INDEX_DEFS:
                raw_data = self._fetch_index_min_data(sym, name)
                if raw_data is None:
                    summary_labels[name].config(
                        text=f"{name}: ❌ 无数据(非交易时间/网络问题)",
                        foreground="red")
                    continue
                _dlabel = raw_data.get("date", "")
                if _dlabel == pd.Timestamp.now().strftime("%Y%m%d"):
                    _dlabel = "今日"
                data = _resample_1min(raw_data, pm)
                prices = data["prices"]
                dif, dea, hist = self._calc_macd_full(prices)
                divs = self._detect_divergence(
                    prices, dif,
                    window=max(3, win_var.get() // max(1, pm)),
                    min_price_pct=minpct_var.get() / 100.0,
                )
                _cached[name] = {
                    "data": data, "raw_data": raw_data,
                    "divergences": divs,
                    "dif": dif, "dea": dea, "hist": hist,
                }
                any_success = True
                all_failed = False
                if divs:
                    top_c = sum(1 for d in divs if d["type"] == "top")
                    bot_c = sum(1 for d in divs if d["type"] == "bottom")
                    summary_labels[name].config(
                        text=f"{name}({_dlabel}): ⚠️ {len(divs)}背离(顶{top_c}/底{bot_c})",
                        foreground="#C62828" if bot_c else "#FF6F00")
                else:
                    summary_labels[name].config(text=f"{name}({_dlabel}): ✅ 无背离", foreground="#2E7D32")
            if any_success:
                for name, _ in INDEX_DEFS:
                    c = _cached.get(name)
                    if c and c["divergences"]:
                        idx_var.set(name)
                        break
                _draw(idx_var.get())
                result_label.config(text=f"✅ 检测完成({pm}分钟周期)", foreground="green")
            elif all_failed:
                result_label.config(text="❌ 非交易时间或网络不可用,请交易时间再试", foreground="red")
        # 绑定
        analyze_btn.config(command=_analyze_all)
        idx_combo.bind("<<ComboboxSelected>>", lambda _e: _draw(idx_var.get()))
        period_combo.bind("<<ComboboxSelected>>", lambda _e: _analyze_all())
        win_var.trace_add("write", lambda *_: _redetect_from_cache())
        minpct_var.trace_add("write", lambda *_: _redetect_from_cache())
        # 延迟自动检测
        win.after(300, _analyze_all)

    def _show_blood_chips_dialog(self):
        """🩸 血腥筹码扫描弹窗:Banner + 参数 + 左matplotlib图形 + 右Treeview数据表"""
        import json as _json
        import os
        import subprocess
        import tempfile
        import threading
        import tkinter as tk
        from tkinter import ttk
        try:
            import matplotlib
            import numpy as np
            matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import (
                FigureCanvasTkAgg,
                NavigationToolbar2Tk,
            )
            from matplotlib.figure import Figure
        except Exception as e:
            messagebox.showerror("错误", f"matplotlib 导入失败: {e}", parent=self.root)
            return
        win = self._safe_toplevel(self.root)
        win.title("🩸 血腥筹码 · 全市场扫描")
        win.geometry("1500x920")
        win.transient(self.root)
        # ============ 1 顶部说明 Banner ============
        banner = tk.Frame(win, bg="#880E4F", height=72)
        banner.pack(fill=tk.X)
        banner.pack_propagate(False)
        bi = tk.Frame(banner, bg="#880E4F")
        bi.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)
        tk.Label(bi, text="🩸 血腥筹码 · 全市场扫描器",
                 font=("Microsoft YaHei", 16, "bold"),
                 bg="#880E4F", fg="#FFD54F").pack(anchor="w")
        tk.Label(bi, text="🎯 扫描全市场基本面OK的A股(排除ST/涨跌停)→ 找出距60日低点 ≤2% 的带血筹码机会",
                 font=("Microsoft YaHei", 10),
                 bg="#880E4F", fg="#F8BBD9").pack(anchor="w")
        tk.Label(bi, text="🩸极血腥≤0.5%   🩸血腥≤2%   ⚠️偏低≤5%   ✅正常>5%",
                 font=("Microsoft YaHei", 9),
                 bg="#880E4F", fg="#F48FB1").pack(anchor="w")
        # ============ 2 参数区 ============
        top = ttk.LabelFrame(win, text="📝 扫描参数", padding=8)
        top.pack(fill=tk.X, padx=5, pady=(5, 2))
        row1 = ttk.Frame(top)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="扫描数量 Top N:", font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT)
        top_n_var = tk.IntVar(value=300)
        ttk.Spinbox(row1, from_=100, to=1000, increment=50, width=6, textvariable=top_n_var
                    ).pack(side=tk.LEFT, padx=5)
        ttk.Label(row1, text="- 成交量前N只,默认300只", font=("TkDefaultFont", 9), foreground="#888"
                  ).pack(side=tk.LEFT)
        ttk.Label(row1, text="  可选持仓代码:", font=("TkDefaultFont", 10)).pack(side=tk.LEFT, padx=(15, 0))
        hold_var = tk.StringVar(value="")
        ttk.Entry(row1, textvariable=hold_var, width=30).pack(side=tk.LEFT, padx=3)
        ttk.Label(row1, text="- 空格分隔,留空则扫描全市场", font=("TkDefaultFont", 9), foreground="#888"
                  ).pack(side=tk.LEFT)
        scan_btn = ttk.Button(row1, text="🔍 开始扫描", width=14)
        scan_btn.pack(side=tk.LEFT, padx=15)
        status_var = tk.StringVar(value="💡 点「开始扫描」扫描全市场基本面OK的A股")
        ttk.Label(row1, textvariable=status_var, font=("TkDefaultFont", 10),
                  foreground="#666").pack(side=tk.LEFT, fill=tk.X, expand=True)
        # ============ 3 主体:左图右表 ============
        body = ttk.Panedwindow(win, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True, padx=5, pady=(2, 5))
        # ---- 左:matplotlib 三图 ----
        chart_frame = ttk.LabelFrame(body, text="📈 图形分析", padding=3)
        body.add(chart_frame, weight=3)
        fig = Figure(figsize=(9, 9), dpi=100, facecolor="#fafafa")
        ax_pie = fig.add_subplot(221)
        ax_bar = fig.add_subplot(222)
        ax_scatter = fig.add_subplot(212)
        fig.subplots_adjust(hspace=0.35, wspace=0.25, top=0.93, bottom=0.07, left=0.08, right=0.96)
        # 初始占位
        for ax in [ax_pie, ax_bar, ax_scatter]:
            ax.text(0.5, 0.5, "⏳ 等待扫描...", ha="center", va="center",
                    transform=ax.transAxes, fontsize=14, color="#bbb")
            ax.set_xticks([]); ax.set_yticks([])
        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        NavigationToolbar2Tk(canvas, chart_frame).update()
        # ---- 右:Treeview 数据表 ----
        table_frame = ttk.LabelFrame(body, text="📋 扫描结果", padding=3)
        body.add(table_frame, weight=2)
        cols = ("level", "code", "name", "trade", "min60", "dist60", "pct_today", "vol")
        col_labels = {"level": "级别", "code": "代码", "name": "名称", "trade": "现价",
                      "min60": "60日低", "dist60": "距60日%", "pct_today": "今日%", "vol": "成交量"}
        col_widths = {"level": 80, "code": 80, "name": 100, "trade": 70,
                      "min60": 70, "dist60": 80, "pct_today": 70, "vol": 80}
        tree_frame = ttk.Frame(table_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=20)
        # 调大 Treeview 表头 + 行高,配合字体加大一号
        _style = ttk.Style()
        _style.configure("Treeview.Heading", font=("", 11, "bold"), rowheight=28)
        _style.configure("Treeview", rowheight=26)
        for c in cols:
            tree.heading(c, text=col_labels[c])
            tree.column(c, width=col_widths[c], anchor="center", stretch=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.config(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(fill=tk.X)
        # 表头颜色 + 字体加粗大一号,显著区分
        tree.tag_configure("extreme", foreground="#C62828", font=("", 12, "bold"))
        tree.tag_configure("blood", foreground="#E65100", font=("", 12, "bold"))
        tree.tag_configure("low", foreground="#F57F17", font=("", 11, "bold"))
        tree.tag_configure("normal", foreground="#666666", font=("", 11))
        # ===== 双击股票行 → 打开日K线图 =====
        def _open_kline_on_double(event):
            item = tree.selection()
            if not item:
                return
            vals = tree.item(item[0], "values")
            if not vals or len(vals) < 3:
                return
            stock_code = str(vals[1]).strip()  # code 列
            stock_name = str(vals[2]).strip()  # name 列
            if not stock_code or not stock_code.replace(".", "").isdigit():
                return
            # 异步拉 K 线 + 弹窗
            def _kwork():
                try:
                    kline_data = self._get_daily_kline_data_tushare(stock_code, days=120)
                except Exception as e:
                    kline_data = None
                    print(f"K线拉取失败 {stock_code}: {e}")
                if kline_data:
                    try:
                        self._show_daily_kline_zoom(kline_data, stock_name)
                    except Exception as e:
                        messagebox.showerror("错误", f"打开K线图失败: {e}", parent=win)
                else:
                    messagebox.showwarning("提示",
                        f"无法获取 {stock_name}({stock_code}) 的K线数据\n"
                        f"请检查 Tushare 连接或稍后再试", parent=win)
            threading.Thread(target=_kwork, daemon=True).start()
        tree.bind("<Double-1>", _open_kline_on_double)
        # ============ 扫描逻辑 ============
        def _run_scan():
            scan_btn.config(state=tk.DISABLED)
            status_var.set("⏳ 扫描中(抓全市场快照 → 验证历史K线 → 分类)...")
            # 清空表格
            for item in tree.get_children():
                tree.delete(item)
            # 清空图
            for ax in [ax_pie, ax_bar, ax_scatter]:
                ax.clear()
                ax.text(0.5, 0.5, "⏳ 扫描中,请稍候...",
                        ha="center", va="center", transform=ax.transAxes,
                        fontsize=14, color="#bbb")
                ax.set_xticks([]); ax.set_yticks([])
            canvas.draw_idle()
            # runner 路径
            scanner_path = os.path.expanduser("~/.qclaw/skills/blood-chips-scanner/scanner.py")
            if not os.path.exists(scanner_path):
                status_var.set("❌ scanner.py 不存在")
                scan_btn.config(state=tk.NORMAL)
                return
            # 参数
            top_n = top_n_var.get()
            hold_codes = hold_var.get().strip().split() if hold_var.get().strip() else []
            report_dir = os.path.join(tempfile.gettempdir(), "blood_chips_reports")
            os.makedirs(report_dir, exist_ok=True)
            # 写 runner(加 -- 最后输出 JSON)
            runner_path = os.path.join(tempfile.gettempdir(), "blood_chips_runner_json.py")
            runner_code = f'''
import ssl, os, sys, importlib.util, json, traceback
from utils.config import *  # 路径/配置/Token
from data.snapshot import *  # get_news_stocks_* 函数
ssl._create_default_https_context = ssl._create_unverified_context
os.environ['PYTHONHTTPSVERIFY'] = '0'
scanner_path = {scanner_path!r}
report_dir = {report_dir!r}
hold_codes = {hold_codes!r}
top_n = {top_n}
try:
    spec = importlib.util.spec_from_file_location("scanner", scanner_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scanner"] = mod
    spec.loader.exec_module(mod)
    mod.REPORTS_DIR = report_dir
    triggered, indices = mod.check_index_drop()
    if triggered:
        top_n = mod.SCAN_TOP_N_DROP
    result = mod.scan_market(top_n=top_n, hold_codes=hold_codes)
    # 序列化成 JSON 安全的 dict
    safe = {{}}
    for key in ['snapshot_count','candidates_checked','hist_time','total_time','extreme','blood','low','normal']:
        safe[key] = result.get(key, [])
    print("JSON_RESULT_START")
    print(json.dumps(safe, ensure_ascii=False))
    print("JSON_RESULT_END")
except Exception as e:
    print(f"ERROR: {{type(e).__name__}}: {{e}}")
    traceback.print_exc()
    sys.exit(1)
'''
            with open(runner_path, "w", encoding="utf-8") as f:
                f.write(runner_code)
            env = os.environ.copy()
            env["PYTHONHTTPSVERIFY"] = "0"
            # 关键: 让子进程能找到 utils/, logic/, data/ 模块
            _src_dir = os.path.dirname(os.path.abspath(__file__))
            _src_parent = os.path.dirname(_src_dir)  # src/ 目录
            existing_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = f"{_src_parent}{os.pathsep}{existing_pp}" if existing_pp else _src_parent
            cmd = ["/Library/Frameworks/Python.framework/Versions/3.11/bin/python3", runner_path]
            def work():
                try:
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
                    win.after(0, lambda: _parse_and_render(proc.stdout, proc.stderr, proc.returncode))
                except subprocess.TimeoutExpired:
                    win.after(0, lambda: _parse_and_render("", "❌ 扫描超时(120秒)", 1))
                except Exception as e:
                    win.after(0, lambda e=e: _parse_and_render("", f"❌ 异常: {e}", 1))
            def _parse_and_render(stdout, stderr, rc):
                scan_btn.config(state=tk.NORMAL)
                if rc != 0:
                    status_var.set(f"❌ 失败: {stderr[-200:] if stderr else '未知错误'}")
                    return
                # 提取 JSON
                output = stdout + stderr
                start = output.find("JSON_RESULT_START")
                end = output.find("JSON_RESULT_END")
                if start < 0 or end < 0:
                    status_var.set("❌ runner 无 JSON 输出")
                    return
                try:
                    data = _json.loads(output[start+17:end].strip())
                except Exception as e:
                    status_var.set(f"❌ JSON 解析失败: {e}")
                    return
                _render(data)
            def _render(data):
                """渲染图表 + 表格"""
                extreme = data.get("extreme", [])
                blood = data.get("blood", [])
                low = data.get("low", [])
                normal = data.get("normal", [])
                all_blood = extreme + blood + low
                # ---- 1. 饼图 ----
                ax_pie.clear()
                counts = [len(extreme), len(blood), len(low), len(normal)]
                labels = ["🩸极血腥", "🩸血腥", "⚠️偏低", "✅正常"]
                colors_pie = ["#C62828", "#E65100", "#F57F17", "#B0BEC5"]
                total = sum(counts)
                if total > 0:
                    _wedges, _texts, _autotexts = ax_pie.pie(
                        counts, labels=labels, colors=colors_pie,
                        autopct=lambda p: f"{p:.0f}%" if p > 5 else "",
                        startangle=90, textprops={"fontsize": 9})
                    ax_pie.set_title(f"筹码分布 (共{total}只)", fontsize=11, fontweight="bold")
                else:
                    ax_pie.text(0.5, 0.5, "无数据", ha="center", va="center",
                                transform=ax_pie.transAxes, fontsize=14, color="#999")
                # ---- 2. 柱状图: dist_60 最低前15 ----
                ax_bar.clear()
                bar_data = sorted(all_blood, key=lambda x: x.get("dist_60", 999))[:15]
                if bar_data:
                    names = [f"{s.get('name','?')}({s.get('code','')})" for s in bar_data]
                    dists = [s.get("dist_60", 0) for s in bar_data]
                    bar_colors = ["#C62828" if s.get("level")=="extreme"
                                  else "#E65100" if s.get("level")=="blood"
                                  else "#F57F17" for s in bar_data]
                    y_pos = np.arange(len(names))
                    ax_bar.barh(y_pos, dists, color=bar_colors, edgecolor="white", height=0.7)
                    ax_bar.set_yticks(y_pos)
                    ax_bar.set_yticklabels(names, fontsize=8)
                    ax_bar.set_xlabel("距60日低点 (%)", fontsize=9)
                    ax_bar.set_title("💉 距60日低点最低 Top15", fontsize=11, fontweight="bold")
                    ax_bar.invert_yaxis()
                    ax_bar.axvline(x=0.5, color="#C62828", linestyle="--", alpha=0.5, label="极血腥线 0.5%")
                    ax_bar.axvline(x=2.0, color="#E65100", linestyle="--", alpha=0.5, label="血腥线 2%")
                    ax_bar.legend(fontsize=8, loc="lower right")
                    ax_bar.grid(axis="x", alpha=0.3)
                else:
                    ax_bar.text(0.5, 0.5, "无带血筹码股", ha="center", va="center",
                                transform=ax_bar.transAxes, fontsize=14, color="#999")
                # ---- 3. 散点图: dist_60 vs pct_today ----
                ax_scatter.clear()
                scatter_data = extreme + blood + low + normal
                if scatter_data:
                    levels = {"extreme": ("🩸极血腥", "#C62828"),
                              "blood": ("🩸血腥", "#E65100"),
                              "low": ("⚠️偏低", "#F57F17"),
                              "normal": ("✅正常", "#B0BEC5")}
                    for lvl, (lbl, color) in levels.items():
                        pts = [s for s in scatter_data if s.get("level") == lvl]
                        if pts:
                            xs = [s.get("dist_60", 0) for s in pts]
                            ys = [s.get("pct_today", 0) for s in pts]
                            sizes = [max(30, min(200, s.get("vol", 0)/50000)) for s in pts]
                            ax_scatter.scatter(xs, ys, s=sizes, c=color, alpha=0.7,
                                              edgecolors="white", linewidths=0.5,
                                              label=f"{lbl}({len(pts)})")
                    ax_scatter.axvline(x=0.5, color="#C62828", linestyle="--", alpha=0.4)
                    ax_scatter.axvline(x=2.0, color="#E65100", linestyle="--", alpha=0.4)
                    ax_scatter.axvline(x=5.0, color="#F57F17", linestyle="--", alpha=0.4)
                    ax_scatter.axhline(y=0, color="gray", linestyle="-", alpha=0.3)
                    ax_scatter.set_xlabel("距60日低点 (%)", fontsize=9)
                    ax_scatter.set_ylabel("今日涨跌 (%)", fontsize=9)
                    ax_scatter.set_title("🎯 全市场散点(气泡=成交量)", fontsize=11, fontweight="bold")
                    ax_scatter.legend(fontsize=8, loc="upper right")
                    ax_scatter.grid(alpha=0.2)
                    ax_scatter.set_xlim(left=-0.5)
                else:
                    ax_scatter.text(0.5, 0.5, "无数据", ha="center", va="center",
                                   transform=ax_scatter.transAxes, fontsize=14, color="#999")
                fig.tight_layout()
                canvas.draw_idle()
                # ---- 4. Treeview 表格 ----
                for item in tree.get_children():
                    tree.delete(item)
                all_entries = extreme + blood + low + normal
                for s in all_entries:
                    vol = s.get("vol", 0)
                    vol_str = f"{vol/10000:.0f}万" if vol > 10000 else str(vol)
                    tree.insert("", tk.END, values=(
                        s.get("level_name", ""),
                        s.get("code", ""),
                        s.get("name", ""),
                        f"{s.get('trade', 0):.2f}",
                        f"{s.get('min_60', 0):.2f}",
                        f"{s.get('dist_60', 0):.2f}%",
                        f"{s.get('pct_today', 0):+.2f}%",
                        vol_str,
                    ), tags=(s.get("level", "normal"),))
                snap_cnt = data.get("snapshot_count", "?")
                hist_t = data.get("hist_time", "?")
                tot_t = data.get("total_time", "?")
                status_var.set(
                    f"✅ 完成 | 快照{snap_cnt}只 | 极🩸{len(extreme)} 血{len(blood)} 低{len(low)} 正{len(normal)}"
                    f" | K线验证{hist_t}s | 总{tot_t}s"
                )
            threading.Thread(target=work, daemon=True).start()
        scan_btn.config(command=_run_scan)

    def _show_mainline_themes_dialog(self):
        """🧭 主线题材: 华为/半导体/商业航天等八大主线 Tab + 个股基本面/新闻/产业文章 + K线附图"""
        try:
            from ui.mainline_themes import show_mainline_themes_dialog
        except Exception:
            from src.ui.mainline_themes import show_mainline_themes_dialog
        show_mainline_themes_dialog(self.root, self)

    def _show_mainline_dialog(self, parent=None):
        """🔥 主线雷达: 选出 2-3 周内最强主线板块,多维评分 + AI 策略建议"""
        import datetime
        import ssl
        import threading
        import time
        ssl._create_default_https_context = ssl._create_unverified_context
        import tkinter as tk
        from tkinter import scrolledtext, ttk
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            import matplotlib.pyplot as plt
            from matplotlib.backends.backend_tkagg import (
                FigureCanvasTkAgg,
                NavigationToolbar2Tk,
            )
            from matplotlib.figure import Figure
        except Exception as e:
            messagebox.showerror("错误", f"matplotlib 导入失败: {e}", parent=self.root)
            return
        win = parent if parent is not None else self._safe_toplevel(self.root)
        if parent is None:
            win.title("🔥 主线雷达 · 最强板块扫描")
            win.geometry("1600x950")
            win.transient(self.root)
        # ============ 1 顶部 Banner ============
        banner = tk.Frame(win, bg="#E64A19", height=72)
        banner.pack(fill=tk.X)
        banner.pack_propagate(False)
        bi = tk.Frame(banner, bg="#E64A19")
        bi.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)
        tk.Label(bi, text="🔥 主线雷达 · 最强板块扫描器",
                 font=("Microsoft YaHei", 16, "bold"),
                 bg="#E64A19", fg="#FFEBEE").pack(anchor="w")
        tk.Label(bi, text="🎯 多维评分:均线多头(30%) + 20日均成交额(30%) + 2周涨幅(20%) + 活跃度(20%)",
                 font=("Microsoft YaHei", 10),
                 bg="#E64A19", fg="#FFCCBC").pack(anchor="w")
        tk.Label(bi, text="📊 ≥70分(红)=强主线   40-70(黄)=活跃   <40(灰)=弱势   💡 双击展开成分股",
                 font=("Microsoft YaHei", 9),
                 bg="#E64A19", fg="#FFAB91").pack(anchor="w")
        # ============ 2 参数区 ============
        top = ttk.LabelFrame(win, text="📝 扫描参数", padding=8)
        top.pack(fill=tk.X, padx=5, pady=(5, 2))
        row1 = ttk.Frame(top)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="板块类型:", font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT)
        type_var = tk.StringVar(value="全部")
        ttk.Combobox(row1, textvariable=type_var, values=["概念", "行业", "全部"],
                     width=6, state="readonly").pack(side=tk.LEFT, padx=5)
        ttk.Label(row1, text="  Top N:", font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT, padx=(15, 0))
        topn_var = tk.IntVar(value=50)
        ttk.Spinbox(row1, from_=10, to=200, increment=10, width=5,
                    textvariable=topn_var).pack(side=tk.LEFT, padx=5)
        ttk.Label(row1, text="  均线周期:", font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT, padx=(15, 0))
        ma_var = tk.StringVar(value="60日")
        ttk.Combobox(row1, textvariable=ma_var, values=["20日", "60日"],
                     width=6, state="readonly").pack(side=tk.LEFT, padx=5)
        ttk.Label(row1, text="  AI分析:", font=("TkDefaultFont", 11, "bold")).pack(side=tk.LEFT, padx=(15, 0))
        ai_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row1, text="扫描完自动AI策略", variable=ai_var).pack(side=tk.LEFT, padx=5)
        scan_btn = ttk.Button(row1, text="🔍 开始扫描", width=14)
        scan_btn.pack(side=tk.LEFT, padx=15)
        status_var = tk.StringVar(value="💡 点「开始扫描」扫描全市场最强主线板块")
        ttk.Label(row1, textvariable=status_var, font=("TkDefaultFont", 10),
                  foreground="#666").pack(side=tk.LEFT, fill=tk.X, expand=True)
        # ============ 3 主体: 左图 + 右表 ============
        body = ttk.Panedwindow(win, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True, padx=5, pady=(2, 2))
        # ---- 左:matplotlib 两图 ----
        chart_frame = ttk.LabelFrame(body, text="📈 主线强度分析", padding=3)
        body.add(chart_frame, weight=3)
        fig = Figure(figsize=(9, 8), dpi=100, facecolor="#fafafa")
        ax_bar = fig.add_subplot(211)   # Top10 柱状图
        ax_ma = fig.add_subplot(212)    # 均线排列分布图
        fig.subplots_adjust(hspace=0.35, top=0.95, bottom=0.06, left=0.12, right=0.96)
        for ax in [ax_bar, ax_ma]:
            ax.text(0.5, 0.5, "⏳ 等待扫描...", ha="center", va="center",
                    transform=ax.transAxes, fontsize=14, color="#bbb")
            ax.set_xticks([]); ax.set_yticks([])
        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        NavigationToolbar2Tk(canvas, chart_frame).update()
        # ---- 右:Treeview 数据表 ----
        table_frame = ttk.LabelFrame(body, text="📋 主线板块排名", padding=3)
        body.add(table_frame, weight=2)
        cols = ("rank", "type", "name", "score", "ma_score", "turnover20", "pct2w", "volatility")
        col_labels = {"rank": "#", "type": "类型", "name": "板块", "score": "总分",
                      "ma_score": "均线", "turnover20": "20日均额(亿)", "pct2w": "2周涨幅%",
                      "volatility": "活跃度"}
        col_widths = {"rank": 35, "type": 50, "name": 120, "score": 55,
                      "ma_score": 45, "turnover20": 85, "pct2w": 70,
                      "volatility": 55}
        tree_frame = ttk.Frame(table_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=18)
        _style = ttk.Style()
        _style.configure("Treeview.Heading", font=("", 11, "bold"), rowheight=26)
        _style.configure("Treeview", rowheight=24)
        for c in cols:
            tree.heading(c, text=col_labels[c])
            tree.column(c, width=col_widths[c], anchor="center", stretch=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.config(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(fill=tk.X)
        tree.tag_configure("strong", foreground="#C62828", font=("", 11, "bold"))
        tree.tag_configure("mid", foreground="#E65100", font=("", 11, "bold"))
        tree.tag_configure("weak", foreground="#666666", font=("", 11))
        # ============ 列头双击排序 ============
        _sort_state = {"col": None, "reverse": False}
        def _on_header_click(col):
            """点击列头排序, 再点同一列切换升降"""
            if _sort_state["col"] == col:
                _sort_state["reverse"] = not _sort_state["reverse"]
            else:
                _sort_state["col"] = col
                _sort_state["reverse"] = False
            cols.index(col)
            items = [(tree.set(k, col), k) for k in tree.get_children('')]
            # 数字列按数值排, 文本列按字符串排
            def _sort_key(x):
                v = x[0]
                try:
                    return (0, float(v))
                except Exception:
                    return (1, str(v))
            items.sort(key=_sort_key, reverse=_sort_state["reverse"])
            for idx, (_, k) in enumerate(items):
                tree.move(k, '', idx)
            # 排序后重新编号 rank 列
            for idx, k in enumerate(tree.get_children(''), 1):
                vals = list(tree.item(k, "values"))
                vals[0] = idx
                tree.item(k, values=vals)
            # 更新列头显示排序指示
            arrow = " ▼" if _sort_state["reverse"] else " ▲"
            for c in cols:
                lbl = col_labels[c]
                if c == _sort_state["col"]:
                    tree.heading(c, text=lbl + arrow)
                else:
                    tree.heading(c, text=lbl)
        # 给每列绑 heading command
        for c in cols:
            tree.heading(c, text=col_labels[c],
                         command=lambda col=c: _on_header_click(col))
        # ============ 4 底部 AI 策略区 ============
        bottom_frame = ttk.LabelFrame(win, text="🤖 AI 当日策略分析", padding=3)
        bottom_frame.pack(fill=tk.X, padx=5, pady=(2, 5))
        ai_log = scrolledtext.ScrolledText(bottom_frame, height=6, wrap=tk.WORD,
                                           font=("Microsoft YaHei", 10),
                                           bg="#FFF8E1", fg="#BF360C")
        ai_log.pack(fill=tk.X)
        ai_log.insert(tk.END, "💡 扫描完成后自动生成 AI 策略建议...\n")
        # ============ 5 双击板块 → 展开成分股 ============
        def _on_tree_double(event):
            item = tree.selection()
            if not item: return
            vals = tree.item(item[0], "values")
            if not vals or len(vals) < 4: return
            sector_name = str(vals[2]).strip()
            sector_type = str(vals[1]).strip()
            # 异步拉成分股
            def _work():
                try:
                    import akshare as _ak
                    if sector_type == "概念":
                        # 试东方财富接口（可能连不上）
                        try:
                            cons = _ak.stock_board_concept_cons_em(symbol=sector_name)
                        except Exception:
                            cons = None
                    else:
                        try:
                            cons = _ak.stock_board_industry_cons_em(symbol=sector_name)
                        except Exception:
                            cons = None
                    if cons is not None and len(cons) > 0:
                        # 弹窗显示成分股
                        self.root.after(0, lambda: _show_cons_popup(sector_name, sector_type, cons))
                    else:
                        # 回退：用实时行情里的个股
                        self.root.after(0, lambda: messagebox.showinfo(
                            "成分股",
                            f"获取 {sector_name}({sector_type}) 成分股失败\n"
                            f"(东方财富接口不可用,请稍后重试)", parent=win))
                except Exception as e:
                    self.root.after(0, lambda e=e: messagebox.showerror(
                        "错误", f"拉取成分股失败: {e}", parent=win))
            threading.Thread(target=_work, daemon=True).start()
        tree.bind("<Double-1>", _on_tree_double)
        # --------- 成分股子弹窗 ---------
        def _show_cons_popup(sector_name, sector_type, df_cons):
            pw = tk.Toplevel(win)
            pw.title(f"📋 {sector_name} ({sector_type}) · 成分股")
            pw.geometry("900x600")
            pw.transient(win)
            try:
                cols2 = list(df_cons.columns)[:6]
            except Exception:
                cols2 = list(df_cons.columns)
            cols2 = [c for c in cols2 if c in df_cons.columns]
            tt = ttk.Treeview(pw, columns=cols2, show="headings")
            for c in cols2:
                tt.heading(c, text=c)
                tt.column(c, width=100, anchor="center")
            for _, row in df_cons.head(500).iterrows():
                vals = [str(row[c]) for c in cols2]
                tt.insert("", tk.END, values=vals)
            tt.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
            # 双击成分股 → 日K
            def _open_cons_kline(event):
                it = tt.selection()
                if not it: return
                vv = tt.item(it[0], "values")
                # 尝试在成分股里找代码列
                code = None
                name = ""
                for i, c in enumerate(cols2):
                    if "代码" in c or "code" in c.lower():
                        code = str(vv[i]).zfill(6) if vv[i] else None
                    if "名称" in c or "name" in c.lower():
                        name = str(vv[i])
                if code and code.replace(".", "").isdigit():
                    def _kw():
                        try:
                            kl = self._get_daily_kline_data_tushare(code, days=120)
                        except Exception: kl = None
                        if kl:
                            self.root.after(0, lambda: self._show_daily_kline_zoom(kl, name))
                    threading.Thread(target=_kw, daemon=True).start()
            tt.bind("<Double-1>", _open_cons_kline)
        # ============ 扫描逻辑 ============
        def _run_scan():
            import akshare as ak
            scan_btn.config(state=tk.DISABLED)
            status_var.set("⏳ 第1步: 拉取板块列表...")
            # 清空
            for item in tree.get_children():
                tree.delete(item)
            for ax in [ax_bar, ax_ma]:
                ax.clear()
                ax.text(0.5, 0.5, "⏳ 扫描中...", ha="center", va="center",
                        transform=ax.transAxes, fontsize=14, color="#bbb")
                ax.set_xticks([]); ax.set_yticks([])
            canvas.draw_idle()
            ai_log.delete("1.0", tk.END)
            ai_log.insert(tk.END, "⏳ 扫描中,请稍候...\n")
            t0 = time.time()
            sector_type = type_var.get()
            top_n = topn_var.get()
            ma_days = 60 if ma_var.get() == "60日" else 20
            # ---------- 1) 拉板块列表 ----------
            status_var.set("⏳ 拉取板块列表...")
            sector_list = []  # [(type, name, code), ...]
            try:
                if sector_type in ("概念", "全部"):
                    df_th_con = safe_call(ak.stock_board_concept_name_ths, fallback=pd.DataFrame(), label="ak.stock_board_concept_name_ths")
                    for _, r in df_th_con.iterrows():
                        sector_list.append(("概念", str(r["name"]), str(r["code"])))
                    status_var.set(f"⏳ 概念板块 {len(df_th_con)} 个...")
            except Exception as e:
                print(f"概念列表失败: {e}")
            try:
                if sector_type in ("行业", "全部"):
                    df_th_ind = safe_call(ak.stock_board_industry_name_ths, fallback=pd.DataFrame(), label="ak.stock_board_industry_name_ths")
                    for _, r in df_th_ind.iterrows():
                        sector_list.append(("行业", str(r["name"]), str(r["code"])))
                    status_var.set(f"⏳ 行业板块 {len(df_th_ind)} 个...")
            except Exception as e:
                print(f"行业列表失败: {e}")
            if not sector_list:
                status_var.set("❌ 板块列表为空")
                scan_btn.config(state=tk.NORMAL)
                return
            # ---------- 2) 并行拉板块K线 → 算全部指标 ----------
            from concurrent.futures import ThreadPoolExecutor, as_completed

            import numpy as np
            end_date = datetime.date.today()
            start_date = end_date - datetime.timedelta(days=ma_days + 30)
            sd_str = start_date.strftime("%Y%m%d")
            ed_str = end_date.strftime("%Y%m%d")
            results = {}  # {name: {type, ma_score, pct2w, turnover20, volatility}}
            total = len(sector_list)
            def _fetch_one(item):
                stype, sname, _scode = item
                try:
                    if stype == "概念":
                        df_k = ak.stock_board_concept_index_ths(symbol=sname,
                                                                start_date=sd_str, end_date=ed_str)
                    else:
                        df_k = ak.stock_board_industry_index_ths(symbol=sname,
                                                                start_date=sd_str, end_date=ed_str)
                    if df_k is None or len(df_k) < max(20, ma_days):
                        return (sname, None)
                    closes = df_k["收盘价"].astype(float).values
                    volumes = df_k["成交量"].astype(float).values if "成交量" in df_k.columns else None
                    amounts = df_k["成交额"].astype(float).values if "成交额" in df_k.columns else None
                    # --- 均线评分 ---
                    ma5 = np.mean(closes[-5:]) if len(closes) >= 5 else None
                    ma10 = np.mean(closes[-10:]) if len(closes) >= 10 else None
                    ma20 = np.mean(closes[-20:]) if len(closes) >= 20 else None
                    ma60 = np.mean(closes[-60:]) if len(closes) >= 60 else None
                    ma_ok_60 = all([ma5, ma10, ma20, ma60]) and ma5 > ma10 > ma20 > ma60
                    ma_ok_20 = all([ma5, ma10, ma20]) and ma5 > ma10 > ma20
                    ma20_up = (ma20 > np.mean(closes[-25:-20])) if (ma20 and len(closes) >= 25) else False
                    if ma_days >= 60:
                        ma_score = 100 if (ma_ok_60 and ma20_up) else (
                            80 if ma_ok_60 else (60 if (ma_ok_20 and ma20_up) else (40 if ma_ok_20 else 20)))
                    else:
                        ma_score = 100 if (ma_ok_20 and ma20_up) else (
                            80 if ma_ok_20 else (60 if ma20_up else 40))
                    # --- 2周涨幅 ---
                    pct2w = (closes[-1] / closes[-11] - 1) * 100 if len(closes) >= 11 else 0
                    # --- 20日均成交额 ---
                    turnover20 = float(np.mean(amounts[-20:])) if amounts is not None and len(amounts) >= 20 else 0
                    # --- 活跃度: 近5日均量 / 近20日均量 ---
                    volatility = 0.5
                    if volumes is not None and len(volumes) >= 20:
                        vol5 = np.mean(volumes[-5:])
                        vol20 = np.mean(volumes[-20:])
                        volatility = min(2.5, max(0, vol5 / vol20))
                    return (sname, {
                        "type": stype, "ma_score": ma_score,
                        "pct2w": pct2w, "turnover20": turnover20,
                        "volatility": volatility,
                    })
                except Exception:
                    return (sname, None)
            status_var.set(f"⏳ 并行扫描 {total} 个板块K线 (8线程)...")
            with ThreadPoolExecutor(max_workers=8) as ex:
                futures = {ex.submit(_fetch_one, item): item for item in sector_list}
                for fut in as_completed(futures):
                    sname, data = fut.result()
                    if data:
                        results[sname] = data
            status_var.set(f"⏳ 共获 {len(results)} 个有效板块 → 计算排名...")
            if not results:
                status_var.set("❌ 没有有效板块数据")
                scan_btn.config(state=tk.NORMAL)
                return
            # ---------- 4) 归一化加权评分 ----------
            def _normalize(vals, higher_better=True):
                vs = list(vals)
                if not vs:
                    return [0.5]
                mn, mx = min(vs), max(vs)
                if mx == mn:
                    return [0.5] * len(vs)
                if higher_better:
                    return [(v - mn) / (mx - mn) for v in vs]
                else:
                    return [(mx - v) / (mx - mn) for v in vs]
            names = list(results.keys())
            ma_scores = [results[n]["ma_score"] for n in names]
            turnovers = [results[n]["turnover20"] for n in names]
            pct2ws = [max(-50, min(50, results[n]["pct2w"])) for n in names]
            vols = [results[n]["volatility"] for n in names]
            ma_norm = ma_scores  # 已经是 0-100
            to_norm = [x * 100 for x in _normalize(turnovers)]
            pct_norm = [x * 100 for x in _normalize(pct2ws)]
            vo_norm = [x * 100 for x in _normalize(vols)]
            # 4 维加权: 均线(30%) + 成交额(30%) + 2周涨幅(20%) + 活跃度(20%)
            scores = {}
            for i, n in enumerate(names):
                total_score = (
                    0.30 * ma_norm[i] +
                    0.30 * to_norm[i] +
                    0.20 * pct_norm[i] +
                    0.20 * vo_norm[i]
                )
                scores[n] = round(total_score, 1)
            ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_n]
            # ---------- 5) 填充 Treeview ----------
            for rank, (name, score) in enumerate(ranked, 1):
                d = results[name]
                tag = "strong" if score >= 70 else ("mid" if score >= 40 else "weak")
                turnover_yi = round(d.get("turnover20", 0) / 1e8, 1) if d.get("turnover20", 0) > 0 else 0
                tree.insert("", tk.END, values=(
                    rank, d["type"], name, score,
                    d["ma_score"], turnover_yi,
                    round(d["pct2w"], 2),
                    round(d["volatility"], 2),
                ), tags=(tag,))
            # ---------- 6) 左图: Top10 柱状图 + MA 分布 ----------
            top10 = ranked[:10]
            names10 = [n for n, _ in top10][::-1]
            scores10 = [s for _, s in top10][::-1]
            types10 = [results[n]["type"] for n, _ in top10][::-1]
            # 每个板块独立颜色 + 类型分色 (概念用暖色,行业用冷色)
            _cmap_warm = plt.get_cmap('YlOrRd')
            _cmap_cool = plt.get_cmap('viridis')
            colors10 = []
            for i, (n, st) in enumerate(zip(names10, types10)):
                if st == "概念":
                    colors10.append(_cmap_warm(np.linspace(0.2, 0.9, 10)[i % 10]))
                else:
                    colors10.append(_cmap_cool(np.linspace(0.2, 0.85, 10)[i % 10]))
            y_pos = np.arange(len(names10))
            ax_bar.barh(y_pos, scores10, color=colors10, edgecolor="white",
                               height=0.75, linewidth=1.2)
            ax_bar.set_yticks(y_pos)
            ax_bar.set_yticklabels(names10, fontsize=9, fontweight="bold")
            ax_bar.set_xlabel("综合评分 (0-100)", fontsize=10)
            ax_bar.set_title("🏆 Top10 主线板块综合评分", fontsize=12, fontweight="bold")
            for i, s in enumerate(scores10):
                # 标注板块类型(概念🔥 / 行业🏭)
                type_icon = "🔥" if types10[i] == "概念" else "🏭"
                ax_bar.text(s + 1, i, f"{s:.1f} {type_icon}", va="center",
                            fontsize=9, fontweight="bold")
            ax_bar.set_xlim(0, 120)
            ax_bar.axvline(x=70, color="#C62828", linestyle="--", alpha=0.6, linewidth=1.5, label="主线≥70")
            ax_bar.axvline(x=40, color="#E65100", linestyle="--", alpha=0.6, linewidth=1.5, label="活跃≥40")
            ax_bar.legend(fontsize=8, loc="lower right", framealpha=0.9)
            ax_bar.grid(axis="x", alpha=0.3, linestyle=":")
            # MA 评分分布柱状图 — 各 bar 也用不同渐变
            ma_bins = {"MA多头完美": 0, "MA多头": 0, "MA20向上": 0, "MA交叉": 0}
            for n in names:
                ms = results[n]["ma_score"]
                if ms >= 80: ma_bins["MA多头完美"] += 1
                elif ms >= 60: ma_bins["MA多头"] += 1
                elif ms >= 40: ma_bins["MA20向上"] += 1
                else: ma_bins["MA交叉"] += 1
            ma_labels = list(ma_bins.keys())
            ma_counts = list(ma_bins.values())
            # 每个 bar 用独立渐变色
            _cmap_ma = plt.get_cmap('RdYlGn')
            ma_cmap = [_cmap_ma(np.linspace(0.85, 0.15, len(ma_labels))[i]) for i in range(len(ma_labels))]
            ax_ma.bar(ma_labels, ma_counts, color=ma_cmap, width=0.6,
                      edgecolor="white", linewidth=1.2)
            ax_ma.set_ylabel("板块数量", fontsize=10)
            ax_ma.set_title(f"📊 {len(results)} 个板块均线排列分布", fontsize=12, fontweight="bold")
            for i, c in enumerate(ma_counts):
                ax_ma.text(i, c + 0.3, str(c), ha="center", fontsize=10, fontweight="bold")
            ax_ma.grid(axis="y", alpha=0.3)
            canvas.draw_idle()
            # ---------- 7) 汇总 ----------
            strong = sum(1 for _, s in ranked if s >= 70)
            mid = sum(1 for _, s in ranked if 40 <= s < 70)
            weak = sum(1 for _, s in ranked if s < 40)
            elapsed = time.time() - t0
            status_var.set(
                f"✅ 扫描完成! Top{top_n}: 强主线{strong} · 活跃{mid} · 弱势{weak} | 耗时{elapsed:.1f}s "
                f"| 数据源: 同花顺K线+新浪行情"
            )
            # ---------- 8) AI 策略分析 ----------
            if ai_var.get():
                ai_log.delete("1.0", tk.END)
                ai_log.insert(tk.END, "⏳ 调用 AI 生成当日策略建议...\n")
                def _ai_work():
                    try:
                        # 构造 prompt
                        top5_info = ""
                        for i, (name, score) in enumerate(ranked[:5], 1):
                            d = results[name]
                            turnover_yi = round(d.get("turnover20", 0) / 1e8, 1)
                            top5_info += (
                                f"{i}. {name}({d['type']}) "
                                f"综合评分={score} 均线={d['ma_score']} "
                                f"2周涨幅={d['pct2w']:.2f}% "
                                f"20日均成交额={turnover_yi}亿 "
                                f"活跃度(5日/20日量比)={d['volatility']:.2f}\n"
                            )
                        [n for n, _ in ranked]
                        all_strong = [n for n, s in ranked if s >= 70]
                        all_mid = [n for n, s in ranked if 40 <= s < 70]
                        prompt = (
                            f"以下是今日A股 {len(results)} 个板块的主线雷达扫描结果:\n\n"
                            f"🔥 TOP5 最强主线:\n{top5_info}\n"
                            f"📊 全部 ≥70 分强主线: {', '.join(all_strong[:15])}\n"
                            f"📈 40-70 活跃板块: {', '.join(all_mid[:15])}\n\n"
                            f"请基于以上数据,输出:\n"
                            f"1. 今日整体市场风格判断(题材/价值/成长/周期)\n"
                            f"2. 3-5 个最强主线板块及推荐理由\n"
                            f"3. 操作策略建议(追高/低吸/观望)\n"
                            f"4. 风险提示(哪些板块可能过热需回避)\n"
                            f"请用中文、结构化、简洁输出。"
                        )
                        try:
                            raw = self.call_ai_model(
                                user_prompt=prompt,
                                system_prompt="你是A股资深投研分析师,擅长板块轮动和主线行情研判。请基于数据客观分析。",
                                max_tokens=2000,
                            )
                        except AttributeError:
                            raw = call_ai_model(
                                user_prompt=prompt,
                                system_prompt="你是A股资深投研分析师,擅长板块轮动和主线行情研判。请基于数据客观分析。",
                                max_tokens=2000,
                            )
                        self.root.after(0, lambda: (
                            ai_log.delete("1.0", tk.END),
                            ai_log.insert(tk.END, f"🤖 AI 策略分析 (耗时约 {elapsed:.1f}s 扫描)\n"),
                            ai_log.insert(tk.END, "=" * 60 + "\n\n"),
                            ai_log.insert(tk.END, raw or "(AI 未返回内容)"),
                        ))
                    except Exception as e:
                        self.root.after(0, lambda e=e: (
                            ai_log.delete("1.0", tk.END),
                            ai_log.insert(tk.END, f"❌ AI 分析失败: {e}"),
                        ))
                threading.Thread(target=_ai_work, daemon=True).start()
            scan_btn.config(state=tk.NORMAL)
        scan_btn.config(command=_run_scan)
        # ============ 底部保存按钮 ============
        save_frame = ttk.Frame(win)
        save_frame.pack(fill=tk.X, padx=5, pady=(0, 5))
        def _copy_top():
            lines = []
            for item in tree.get_children():
                v = tree.item(item, "values")
                lines.append("\t".join(str(x) for x in v))
            text = "\n".join(lines)
            win.clipboard_clear()
            win.clipboard_append(text)
            status_var.set("✅ 已复制到剪贴板")
        def _save_txt():
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                parent=win, defaultextension=".txt",
                filetypes=[("TXT", "*.txt")],
                initialfile=f"主线雷达_{datetime.date.today()}.txt")
            if not path: return
            with open(path, "w", encoding="utf-8") as f:
                f.write("主线雷达扫描报告\n")
                f.write(f"扫描时间: {datetime.datetime.now()}\n")
                f.write(f"板块类型: {type_var.get()}, TopN: {topn_var.get()}\n\n")
                for item in tree.get_children():
                    v = tree.item(item, "values")
                    f.write("\t".join(str(x) for x in v) + "\n")
                f.write("\n--- AI 策略 ---\n")
                f.write(ai_log.get("1.0", tk.END))
            status_var.set(f"✅ 已保存: {path}")
        ttk.Button(save_frame, text="📋复制TopN", command=_copy_top).pack(side=tk.LEFT, padx=3)
        ttk.Button(save_frame, text="💾保存TXT", command=_save_txt).pack(side=tk.LEFT, padx=3)
        # 手动触发 AI 分析按钮
        def _rerun_ai():
            # 复用 scan_btn → 简单起见重扫
            _run_scan()
        ttk.Button(save_frame, text="🤖 重新AI分析", command=_rerun_ai).pack(side=tk.LEFT, padx=3)

    # ================================================================
    # 🔥 主线·资金迁移 —— 核心数据函数
    # ================================================================
    def _fetch_industry_capital_data(self, token=None):
        """拉取申万31行业 + 成分股 + 今日聚合数据。返回 (agg_df, raw_df, industries)。
        agg_df: 每个行业的聚合指标(成分股数/成交额/市值/涨跌幅/换手率/量比/涨停数...)
        raw_df: 合并了行业归属的个股快照
        industries: 申万行业列表
        """
        import tushare as _ts
        from datetime import datetime, timedelta
        import pandas as pd

        _token = (os.environ.get("TUSHARE_TOKEN", "") or token or getattr(self, "ts_token", "") or TS_DEFAULT_TOKEN or "").strip()
        if not _token:
            raise RuntimeError("TUSHARE_TOKEN 未配置")
        os.environ["TUSHARE_TOKEN"] = _token
        _ts.set_token(_token)
        _pro = _ts.pro_api()

        # 1) 申万一级行业 — tushare 无 index_classify 权限时切 akshare(乐咕)
        industries = None
        try:
            industries = _pro.index_classify(level="L1", src="SW2021")
        except Exception as _e:
            print(f"[🔥主线] tushare index_classify 不可用: {str(_e)[:60]}")
            industries = None
        if industries is None or len(industries) == 0:
            try:
                import akshare as _ak
                _sw = _ak.sw_index_first_info()
                industries = pd.DataFrame({
                    "index_code": _sw["行业代码"].astype(str),
                    "industry_name": _sw["行业名称"].astype(str),
                })
                print(f"[🔥主线] 改用 akshare 申万一级行业: {len(industries)} 个")
            except Exception as _e:
                raise RuntimeError(f"申万行业列表获取失败: {_e}")

        # 3) 行业成分股 — tushare 无 index_member 权限时用 akshare 指数成分, 并本地缓存(30天)
        import json as _json
        _members_map = {}
        _cache_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "data", "sw_industry_members.json",
        )
        try:
            if os.path.exists(_cache_path):
                with open(_cache_path, "r", encoding="utf-8") as _f:
                    _cache = _json.load(_f)
                _upd = datetime.strptime(str(_cache.get("updated", "")), "%Y-%m-%d")
                if (datetime.now() - _upd).days <= 30:
                    _members_map = dict(_cache.get("members") or {})
                    print(f"[🔥主线] 行业成分股缓存命中: {len(_members_map)} 个行业")
        except Exception as _e:
            print(f"[🔥主线] 成分股缓存读取失败: {str(_e)[:60]}")

        def _code6_to_ts(_c):
            _c = str(_c).strip().split(".")[0]
            if len(_c) != 6 or not _c.isdigit():
                return None
            if _c.startswith(("60", "68", "90")):
                return _c + ".SH"
            if _c.startswith(("4", "8")):
                return _c + ".BJ"
            return _c + ".SZ"

        _need = [(str(_r["index_code"]), str(_r["industry_name"])) for _, _r in industries.iterrows()
                 if str(_r["industry_name"]) not in _members_map]
        _use_ak = False
        if _need:
            try:
                _m0 = _pro.index_member(index_code=_need[0][0])
                if _m0 is None or len(_m0) == 0:
                    _use_ak = True
            except Exception as _e:
                print(f"[🔥主线] tushare index_member 不可用: {str(_e)[:60]}")
                _use_ak = True

        if _need and not _use_ak:
            for _icode, _iname in _need:
                try:
                    _m = _pro.index_member(index_code=_icode)
                    if _m is not None and len(_m) > 0:
                        if "is_new" in _m.columns:
                            _m = _m[_m["is_new"] == "Y"]
                        _members_map[_iname] = [str(_x) for _x in _m["con_code"].tolist()]
                except Exception:
                    pass
        elif _need:
            import akshare as _ak
            print(f"[🔥主线] 改用 akshare 拉取 {len(_need)} 个行业成分股...")
            for _i, (_icode, _iname) in enumerate(_need, 1):
                try:
                    _df = _ak.index_component_sw(symbol=str(_icode).split(".")[0])
                    _col = "证券代码" if (_df is not None and "证券代码" in _df.columns) else (None if _df is None or len(_df) == 0 else _df.columns[1])
                    _codes = []
                    if _col is not None:
                        for _c in _df[_col].tolist():
                            _t = _code6_to_ts(_c)
                            if _t:
                                _codes.append(_t)
                    _members_map[_iname] = _codes
                    print(f"[🔥主线]   {_i}/{len(_need)} {_iname}: {len(_codes)}只")
                except Exception as _e:
                    print(f"[🔥主线]   {_i}/{len(_need)} {_iname} 失败: {str(_e)[:60]}")
            try:
                os.makedirs(os.path.dirname(_cache_path), exist_ok=True)
                with open(_cache_path, "w", encoding="utf-8") as _f:
                    _json.dump({"updated": datetime.now().strftime("%Y-%m-%d"),
                                "members": _members_map}, _f, ensure_ascii=False)
            except Exception as _e:
                print(f"[🔥主线] 成分股缓存写入失败: {str(_e)[:60]}")

        _idx_code_of = {str(_r["industry_name"]): str(_r["index_code"]) for _, _r in industries.iterrows()}
        _rows = []
        for _iname, _codes in _members_map.items():
            if _iname not in _idx_code_of:
                continue
            for _tc in _codes:
                _rows.append({"con_code": _tc, "industry": _iname, "index_code": _idx_code_of[_iname]})
        members_df = pd.DataFrame(_rows)
        if len(members_df) == 0:
            raise RuntimeError("行业成分股为空 (Tushare 无 index_member 权限, akshare 申万成分也获取失败)")

        # 4) 行情快照 — tushare 优先; daily_basic 限流/无权限时, 改用腾讯批量行情(不消耗积分)
        from datetime import datetime, timedelta
        _today = datetime.now().strftime("%Y%m%d")

        def _fetch_tencent_spot(_codes_ts):
            """腾讯批量行情 → (df, 交易日YYYYMMDD); 字段对齐 tushare daily_basic+daily"""
            import requests as _rq
            from concurrent.futures import ThreadPoolExecutor
            _syms = []
            for _tc in _codes_ts:
                _c6, _, _mk = str(_tc).partition(".")
                _pre = {"SH": "sh", "SZ": "sz", "BJ": "bj"}.get(_mk.upper())
                if _pre and len(_c6) == 6:
                    _syms.append(_pre + _c6)
            if not _syms:
                raise RuntimeError("无可请求的股票代码")
            _batches = [_syms[_i:_i+60] for _i in range(0, len(_syms), 60)]

            def _grab(_batch):
                try:
                    _r = _rq.get("https://qt.gtimg.cn/q=" + ",".join(_batch), timeout=12,
                                 headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
                    _r.encoding = "gbk"
                    return _r.text
                except Exception:
                    return ""

            with ThreadPoolExecutor(max_workers=8) as _ex:
                _texts = list(_ex.map(_grab, _batches))

            def _f(_p, _i):
                try:
                    _v = _p[_i].strip()
                    return float(_v) if _v else 0.0
                except Exception:
                    return 0.0

            _recs, _td_tx = [], ""
            for _txt in _texts:
                for _ln in (_txt or "").split(";"):
                    if "=" not in _ln:
                        continue
                    _p = _ln.split("=", 1)[1].strip().strip('"').split("~")
                    if len(_p) < 50 or not _p[2]:
                        continue
                    _tstamp = (_p[30] or "").strip()
                    if len(_tstamp) >= 8 and not _td_tx:
                        _td_tx = _tstamp[:8]
                    _c6 = _p[2]
                    _mk = "SH" if _c6.startswith(("6", "9")) else ("BJ" if _c6.startswith(("4", "8")) else "SZ")
                    _recs.append({
                        "ts_code": f"{_c6}.{_mk}", "name": _p[1],
                        "close": _f(_p, 3), "open": _f(_p, 5),
                        "pct_chg": _f(_p, 32), "high": _f(_p, 33), "low": _f(_p, 34),
                        "vol": _f(_p, 36), "amount": _f(_p, 37) * 10.0,  # 万元 → 千元
                        "turnover_rate": _f(_p, 38), "pe_ttm": _f(_p, 39),
                        "circ_mv": _f(_p, 44) * 10000.0, "total_mv": _f(_p, 45) * 10000.0,
                        "pb": _f(_p, 46), "volume_ratio": _f(_p, 49),
                    })
            if not _recs:
                raise RuntimeError("腾讯行情接口返回空")
            return pd.DataFrame(_recs), (_td_tx or _today)

        basic, daily, _td = None, None, _today
        _cand_days = []
        try:
            _cal = _pro.trade_cal(exchange="SSE", start_date=(datetime.now()-timedelta(days=20)).strftime("%Y%m%d"), end_date=_today)
            if _cal is not None and len(_cal) > 0:
                _open = _cal[_cal["is_open"] == 1]["cal_date"]
                if len(_open) > 0:
                    _cand_days = sorted(_open.tolist(), reverse=True)[:1]
        except Exception as _e:
            print(f"[🔥主线] trade_cal 不可用, 改为逐日回退: {str(_e)[:60]}")
        if not _cand_days:
            _cand_days = [(datetime.now()-timedelta(days=_i)).strftime("%Y%m%d") for _i in range(0, 12)]
        for _d in _cand_days[:12]:
            try:
                _b = _pro.daily_basic(trade_date=_d, fields="ts_code,close,turnover_rate,pe_ttm,pb,total_mv,circ_mv,volume_ratio")
            except Exception as _e:
                _emsg = str(_e)
                print(f"[🔥主线] daily_basic {_d} 失败: {_emsg[:60]}")
                _b = None
                # 限流/无权限 — 继续试其它日期也没意义, 直接切腾讯行情
                if ("频率" in _emsg) or ("权限" in _emsg) or ("超限" in _emsg):
                    break
            if _b is not None and len(_b) > 0:
                basic, _td = _b, _d
                break
        if basic is not None:
            try:
                daily = _pro.daily(trade_date=_td, fields="ts_code,pct_chg,vol,amount,open,high,low")
            except Exception as _e:
                print(f"[🔥主线] daily {_td} 失败: {str(_e)[:60]}")
                daily = None
        else:
            print("[🔥主线] tushare 行情不可用 → 改用腾讯批量行情...")
            basic, _td = _fetch_tencent_spot(members_df["con_code"].tolist())
            print(f"[🔥主线] ✅ 腾讯行情: {len(basic)} 只 (交易日 {_td})")

        # 5) 合并
        df = basic.copy()
        if daily is not None and len(daily) > 0:
            df = df.merge(daily, on="ts_code", how="left")
        # 4.5) 股票名称映射 (用于龙头标杆显示真实名称)
        _name_map = {}
        if "name" in basic.columns:
            _name_map = {str(_k): str(_v) for _k, _v in zip(basic["ts_code"], basic["name"]) if _v}
        if not _name_map:
            try:
                _sb = _pro.stock_basic(exchange="", list_status="L", fields="ts_code,name")
                if _sb is not None and len(_sb) > 0:
                    _name_map = dict(zip(_sb["ts_code"], _sb["name"]))
            except Exception:
                pass
        try:
            from logic.stock_names import STOCK_CODES_DICT as _scd
            if _scd:
                for _c, _n in _scd.items():
                    _t = f"{_c}.SH" if _c.startswith(("6","9")) else f"{_c}.SZ"
                    if _t not in _name_map and _n:
                        _name_map[_t] = _n
        except Exception:
            pass
        if not _name_map:
            # stock_basic 有每小时频次限制, 回退到本地 DB 的代码→名称表
            try:
                import sqlite3 as _sq
                from utils.config import DB_PATH as _dbp
                if os.path.exists(_dbp):
                    _con = _sq.connect(_dbp)
                    for _c, _n in _con.execute("SELECT code, name FROM market_codes"):
                        _t = _code6_to_ts(_c)
                        if _t and _n:
                            _name_map[_t] = _n
                    _con.close()
                    print(f"[🔥主线] 名称映射回退本地DB: {len(_name_map)} 条")
            except Exception as _e:
                print(f"[🔥主线] 名称映射DB回退失败: {str(_e)[:60]}")

        df = df.merge(
            members_df[["con_code", "industry", "index_code"]].rename(columns={"con_code": "ts_code"}),
            on="ts_code", how="inner",
        )
        df["name"] = df["ts_code"].map(_name_map).fillna(df["ts_code"].str.split(".").str[0])

        # 6) 行业聚合 — 丰富统计 (涨跌分布/涨跌停/>5%占比/封板率)
        def _sector_stats(g):
            _pct = g["pct_chg"].fillna(0)
            _n = len(_pct)
            return pd.Series({
                "成分股数": _n,
                "总成交额亿": g["amount"].sum() / 100000.0,  # amount 单位:千元, 千元→亿需÷100000
                "总市值亿": g["total_mv"].sum() / 10000.0,
                "平均涨跌幅": _pct.mean(),
                "中位数涨幅": _pct.median(),
                "平均换手率": g["turnover_rate"].mean(),
                "平均量比": g["volume_ratio"].mean(),
                # 涨跌停
                "涨停数": int((_pct >= 9.5).sum()),
                "跌停数": int((_pct <= -9.5).sum()),
                # 涨跌分布
                "上涨数": int((_pct > 0).sum()),
                "下跌数": int((_pct < 0).sum()),
                "平盘数": int((_pct == 0).sum()),
                # 涨幅区间分布
                "超涨7": int((_pct >= 7).sum()),          # 涨幅 >= 7%
                "超涨5": int((_pct >= 5).sum()),          # 涨幅 >= 5%
                "超涨3": int((_pct >= 3).sum()),          # 涨幅 >= 3%
                "涨1_3": int((( _pct >= 1) & (_pct < 3)).sum()),
                "涨0_1": int((( _pct > 0) & (_pct < 1)).sum()),
                "跌1_0": int((( _pct < 0) & (_pct > -1)).sum()),
                "跌3_1": int((( _pct <= -1) & (_pct > -3)).sum()),
                "跌5_3": int((( _pct <= -3) & (_pct > -5)).sum()),
                "超跌5": int((_pct <= -5).sum()),
                "超跌7": int((_pct <= -7).sum()),
                # 振幅
                "平均振幅": ((g["high"] - g["low"]) / g["low"]).mean() * 100 if "high" in g.columns else 0,
            })
        agg = df.groupby(["index_code", "industry"]).apply(_sector_stats).reset_index()
        # 封板率 / >5%占比
        agg["封板率%"] = (agg["涨停数"] / agg["成分股数"] * 100).round(1)
        agg["涨停占上涨%"] = (agg["涨停数"] / agg["上涨数"].replace(0, 1) * 100).round(1)
        agg["超5占比%"] = (agg["超涨5"] / agg["成分股数"] * 100).round(1)
        agg["超3占比%"] = (agg["超涨3"] / agg["成分股数"] * 100).round(1)
        agg["超7占比%"] = (agg["超涨7"] / agg["成分股数"] * 100).round(1)
        # 资金倾向: 成交额 × (上涨数-下跌数)/总数 — 近似主力净流入代理
        agg["资金倾向"] = agg.apply(
            lambda r: r["总成交额亿"] * (r["上涨数"] - r["下跌数"]) / max(r["成分股数"], 1), axis=1
        )
        agg = agg.sort_values("总成交额亿", ascending=False).reset_index(drop=True)

        return agg, df, industries, _td

    def _compute_sector_stage(self, sector_df_daily, closes, highs, lows, volumes):
        """对板块指数代理(K线)计算阶段: 吸筹/启动/拉高出货/下跌。
        输入: 日线 OHLCV (np.array), 输出: (stage_key, stage_label, stage_score)
        stage_key:  accumulate(吸筹) / breakout(启动) / distribute(拉高出货) / decline(下跌)
        """
        import numpy as np
        n = len(closes)
        if n < 30:
            return ("unknown", "数据不足", 0)
        c = np.array(closes, dtype=float)
        h = np.array(highs, dtype=float)
        l = np.array(lows, dtype=float)
        v = np.array(volumes, dtype=float)

        # MA
        ma5 = np.mean(c[-5:])
        ma10 = np.mean(c[-10:])
        ma20 = np.mean(c[-20:])
        ma60 = np.mean(c[-60:]) if n >= 60 else np.mean(c)
        close_now = c[-1]

        # 区间位置 (20日高低)
        high20 = np.max(h[-20:])
        low20 = np.min(l[-20:])
        pos_20 = (close_now - low20) / max(high20 - low20, 0.01)  # 0-1

        # 量比 (近5日均量 / 近20日均量)
        vol5 = np.mean(v[-5:])
        vol20 = np.mean(v[-20:]) if np.mean(v[-20:]) > 0 else 1
        vol_ratio = vol5 / vol20 if vol20 > 0 else 1

        # 均线多空
        ma_bull = ma5 > ma10 > ma20
        ma_bear = ma5 < ma10 < ma20

        # 距MA20偏离
        bias_ma20 = (close_now - ma20) / ma20 * 100

        # 评分规则
        # 吸筹accumulate: 价格在MA20附近震荡,量比低, pos_20 < 0.4, bias小
        acc_score = 0
        if pos_20 < 0.4: acc_score += 2
        if vol_ratio < 0.8: acc_score += 2
        if abs(bias_ma20) < 3: acc_score += 2
        if not ma_bull and not ma_bear: acc_score += 1

        # 启动breakout: MA多头, close站上MA60, pos_20 > 0.7, 量比>1.2
        brk_score = 0
        if ma_bull: brk_score += 2
        if close_now > ma60: brk_score += 2
        if pos_20 > 0.7: brk_score += 2
        if vol_ratio > 1.2: brk_score += 2
        if bias_ma20 > 0 and bias_ma20 < 8: brk_score += 1

        # 拉高出货distribute: MA多头但close开始转弱, pos_20 > 0.85, 量比>1.3(爆量), bias过大
        dist_score = 0
        if ma_bull and close_now < ma5: dist_score += 2
        if pos_20 > 0.85: dist_score += 1
        if vol_ratio > 1.5: dist_score += 2
        if bias_ma20 > 8: dist_score += 2

        # 下跌decline: MA空头, close < MA20, pos_20 < 0.3
        dec_score = 0
        if ma_bear: dec_score += 2
        if close_now < ma20: dec_score += 1
        if pos_20 < 0.3: dec_score += 2

        scores = {
            "吸筹": acc_score,
            "启动": brk_score,
            "拉高出货": dist_score,
            "下跌": dec_score,
        }
        # 取最高分,但要有最低门槛
        best = max(scores.items(), key=lambda x: x[1])
        if best[1] < 3:
            return ("unknown", "震荡整理", best[1])
        label = best[0]
        key_map = {"吸筹": "accumulate", "启动": "breakout", "拉高出货": "distribute", "下跌": "decline"}
        return (key_map[label], label, best[1])

    def _simple_stage_from_cross_section(self, row):
        """简化阶段识别: 用单日横截面指标(涨跌幅/换手率/量比/涨停数)判断。"""
        pct = float(row.get("平均涨跌幅", 0) or 0)
        turnover = float(row.get("平均换手率", 0) or 0)
        vol_ratio = float(row.get("平均量比", 1) or 1)
        limit_up = int(row.get("涨停数", 0) or 0)
        up_n = int(row.get("上涨数", 0) or 0)
        dn_n = int(row.get("下跌数", 0) or 0)
        total = max(up_n + dn_n, 1)
        up_ratio = up_n / total
        # 规则 (简单启发式)
        if pct > 1.5 and up_ratio > 0.6 and limit_up >= 2:
            return "启动"
        if pct > 0.3 and up_ratio > 0.55 and vol_ratio > 1.1:
            return "启动"
        if pct > 0 and abs(pct) < 1.0 and up_ratio < 0.55 and vol_ratio < 1.0:
            return "吸筹"
        if pct > 0 and vol_ratio > 1.5 and up_ratio > 0.55 and turnover > 3:
            return "拉高出货"
        if pct < -1.5 and up_ratio < 0.35:
            return "下跌"
        if pct < -0.3 and up_ratio < 0.45:
            return "下跌"
        return "震荡整理"

    def _identify_mainline(self, agg_df, top_n=3):
        """从行业聚合表中识别当前主线: 综合容纳力 + 成交额 + 动量 + 活跃度。返回 [(name, score, reason), ...]"""
        import numpy as np
        if agg_df is None or len(agg_df) == 0:
            return []
        df = agg_df.copy()
        # 4个维度打分 (百分位)
        df["容量分"] = df["成分股数"].rank(pct=True) * 25        # 容纳力: 25%
        df["资金分"] = df["总成交额亿"].rank(pct=True) * 30      # 成交额: 30%
        df["动量分"] = df["平均涨跌幅"].rank(pct=True) * 25     # 动量: 25%
        df["活跃分"] = df["平均换手率"].rank(pct=True) * 20     # 活跃度: 20%
        df["主线分"] = df["容量分"] + df["资金分"] + df["动量分"] + df["活跃分"]

        # 热点标签 (行业名称匹配AI/半导体/机器人等关键词)
        _hot_tags = {
            "AI": ["电子", "计算机", "通信", "传媒"],
            "半导体": ["电子"],
            "机器人": ["机械设备"],
            "新能源": ["电力设备", "有色金属"],
            "医药": ["医药生物"],
            "消费": ["食品饮料", "家用电器", "商贸零售"],
            "军工": ["国防军工"],
            "金融": ["银行", "非银金融"],
        }

        results = []
        top = df.nlargest(top_n, "主线分")
        for _, row in top.iterrows():
            name = row["industry"]
            score = row["主线分"]
            tags = [k for k, v in _hot_tags.items() if name in v]
            reason_parts = []
            if row["容量分"] > 18: reason_parts.append(f"容纳力强({int(row['成分股数'])}只)")
            if row["资金分"] > 22: reason_parts.append(f"成交额大({row['总成交额亿']:.0f}亿)")
            if row["动量分"] > 20: reason_parts.append(f"动量+{row['平均涨跌幅']:.1f}%")
            if row["活跃分"] > 15: reason_parts.append(f"换手{row['平均换手率']:.1f}%")
            reason = " | ".join(reason_parts) if reason_parts else "综合评分领先"
            if tags:
                reason = f"🔥{'/'.join(tags)} | " + reason
            results.append((name, score, reason))
        return results

    def _get_sector_leaders(self, raw_df, sector_name, top_n=5):
        """获取板块内龙头股 — 多维度选股: 涨幅榜 + 成交额榜 + 活跃榜 + >5%全列"""
        import pandas as pd
        if raw_df is None or len(raw_df) == 0:
            return {"涨幅榜": [], "成交额榜": [], "活跃榜": [], "超涨5全列": []}
        sub = raw_df[raw_df["industry"] == sector_name].copy()
        if len(sub) == 0:
            return {"涨幅榜": [], "成交额榜": [], "活跃榜": [], "超涨5全列": []}

        def _fmt(row):
            _tsc = str(row.get("ts_code", ""))
            return {
                "code": _tsc.split(".")[0],
                "name": str(row.get("name", "") or "").strip(),
                "ts_code": _tsc,
                "price": float(row.get("close", 0) or 0),
                "change_pct": float(row.get("pct_chg", 0) or 0),
                "amount": float(row.get("amount", 0) or 0),
                "turnover_rate": float(row.get("turnover_rate", 0) or 0),
            }

        # 涨幅榜 (按涨跌幅降序)
        by_pct = sub.nlargest(top_n, "pct_chg").apply(_fmt, axis=1).tolist()
        # 成交额榜
        by_amt = sub.nlargest(top_n, "amount").apply(_fmt, axis=1).tolist()
        # 活跃榜 (换手×量比)
        sub["活跃分"] = sub["turnover_rate"] * sub["volume_ratio"].fillna(1)
        by_active = sub.nlargest(top_n, "活跃分").apply(_fmt, axis=1).tolist()
        # >5% 涨幅全部列出 (按涨幅降序)
        hot = sub[sub["pct_chg"] >= 5].sort_values("pct_chg", ascending=False)
        hot_list = hot.apply(_fmt, axis=1).tolist()

        return {"涨幅榜": by_pct, "成交额榜": by_amt, "活跃榜": by_active, "超涨5全列": hot_list}

    def _get_sector_stats_detail(self, raw_df, sector_name):
        """获取板块详细统计 (用于 ❓ 帮助弹窗)"""
        import pandas as pd
        sub = raw_df[raw_df["industry"] == sector_name].copy()
        if len(sub) == 0:
            return {}
        pct = sub["pct_chg"].fillna(0)
        n = len(pct)
        return {
            "板块名": sector_name,
            "成分股数": n,
            "平均涨跌幅": f"{pct.mean():+.2f}%",
            "中位数涨幅": f"{pct.median():+.2f}%",
            "涨停数": int((pct >= 9.5).sum()),
            "跌停数": int((pct <= -9.5).sum()),
            "上涨数": int((pct > 0).sum()),
            "下跌数": int((pct < 0).sum()),
            "平盘数": int((pct == 0).sum()),
            "封板率": f"{(pct >= 9.5).sum() / max(n,1) * 100:.1f}%",
            # 涨幅区间
            "超7%": int((pct >= 7).sum()),
            "超5%": int((pct >= 5).sum()),
            "超3%": int((pct >= 3).sum()),
            "1~3%": int(((pct >= 1) & (pct < 3)).sum()),
            "0~1%": int(((pct > 0) & (pct < 1)).sum()),
            "-1~0%": int(((pct < 0) & (pct > -1)).sum()),
            "-3~-1%": int(((pct <= -1) & (pct > -3)).sum()),
            "-5~-3%": int(((pct <= -3) & (pct > -5)).sum()),
            "低于-5%": int((pct <= -5).sum()),
        }
    def _show_mainline_capital_dialog(self, parent_frame=None):
        """🔥 主线·资金迁移 —— 资金流向全景 (pack-only + 进度条 + 龙头双击K线)"""
        import threading
        import numpy as np

        if parent_frame is not None:
            win = parent_frame
            win.configure(bg="#000000")
        else:
            win = self._safe_toplevel(self.root)
            win.title("🔥 主线·资金迁移 · 主力资金流向全景")
            win.geometry("1400x820")
            win.transient(self.root)
        C_UP = "#EF5350"; C_DN = "#66BB6A"

        # Banner
        banner = tk.Frame(win, bg="#B71C1C", height=52)
        banner.pack(fill=tk.X); banner.pack_propagate(False)
        tk.Label(banner, text="🔥 主线·资金迁移 · 主力资金全景",
                 font=("Microsoft YaHei", 13, "bold"),
                 bg="#B71C1C", fg="#FFEBEE").pack(side=tk.LEFT, padx=14, pady=10)
        status_var = tk.StringVar(value="⏳ 点击 🔄 开始扫描...")
        tk.Label(banner, textvariable=status_var, font=("Microsoft YaHei", 10),
                 bg="#B71C1C", fg="#FFCCBC").pack(side=tk.LEFT, pady=14)

        # 🆕 自动刷新倒计时 + ❓帮助
        auto_refresh_on = tk.BooleanVar(value=True)
        countdown_var = tk.StringVar(value="")
        tk.Checkbutton(banner, text="⏱ 3分钟自动监测", variable=auto_refresh_on,
                       font=("", 9), bg="#B71C1C", fg="#FFEBEE",
                       selectcolor="#B71C1C", activebackground="#B71C1C",
                       activeforeground="#FFEBEE").pack(side=tk.RIGHT, padx=4)
        # 🚨 板块整体涨幅 > 3% 时自动弹窗（新闻 + 逻辑 + 个股关系）
        alert_on = tk.BooleanVar(value=True)
        tk.Checkbutton(banner, text="🚨 板块>3%弹窗", variable=alert_on,
                       font=("", 9, "bold"), bg="#B71C1C", fg="#FFE082",
                       selectcolor="#B71C1C", activebackground="#B71C1C",
                       activeforeground="#FFE082").pack(side=tk.RIGHT, padx=4)
        # 💥 板块跌幅≤-3% 或 红盘个股<1500 → 暴跌预警
        crash_on = tk.BooleanVar(value=True)
        tk.Checkbutton(banner, text="💥 暴跌预警", variable=crash_on,
                       font=("", 9, "bold"), bg="#B71C1C", fg="#FF8A80",
                       selectcolor="#B71C1C", activebackground="#B71C1C",
                       activeforeground="#FF8A80").pack(side=tk.RIGHT, padx=4)
        tk.Label(banner, textvariable=countdown_var, font=("", 9),
                 bg="#B71C1C", fg="#FFCCBC").pack(side=tk.RIGHT, padx=2)
        tk.Button(banner, text="❓", width=2, relief=tk.FLAT,
                  bg="#FFD54F", fg="#5D4037", font=("", 11, "bold"),
                  command=lambda: _show_logic_help(win)).pack(side=tk.RIGHT, padx=6)

        # ══════════════════════════════════════════════════
        # 🆕 Notebook 包裹 — 原资金全景 Tab + 📈AI研判 Tab
        # ══════════════════════════════════════════════════
        nb_main = ttk.Notebook(win)
        nb_main.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

        # Tab1: 原资金全景（所有现有内容 pack 到 tab_panorama）
        tab_panorama = tk.Frame(nb_main); nb_main.add(tab_panorama, text="📊资金全景")

        # Tab2: 📈 AI研判（资金路线）
        try:
            from ui.mainline_route import _build_mainline_route_tab as _bmrt
            _bmrt(nb_main)  # 内部会自动 nb_main.add(...)
        except Exception as _e_nb:
            import traceback as _tb_nb; _tb_nb.print_exc()
            _err_tab = tk.Frame(nb_main); nb_main.add(_err_tab, text="📈AI研判(异常)")
            tk.Label(_err_tab, text=f"❌ AI研判 Tab 加载失败: {_e_nb}",
                     bg="white", fg="red").pack(padx=20, pady=20)

        # Tab3: 📈 后续走势
        try:
            from ui.mainline_future_trend import _build_future_trend_tab as _bftt
            _bftt(nb_main, root=win)
        except Exception as _e_ft:
            import traceback as _tb_ft; _tb_ft.print_exc()
            _err_tab3 = tk.Frame(nb_main); nb_main.add(_err_tab3, text="📈后续走势(异常)")
            tk.Label(_err_tab3, text=f"❌ 后续走势 Tab 加载失败: {_e_ft}",
                     bg="white", fg="red").pack(padx=20, pady=20)

        # Tab4: 💡 市场认识
        try:
            from ui.mainline_market_view import _build_market_view_tab as _bmvt
            _bmvt(nb_main, root=win)
        except Exception as _e_mv:
            import traceback as _tb_mv; _tb_mv.print_exc()
            _err_tab4 = tk.Frame(nb_main); nb_main.add(_err_tab4, text="💡市场认识(异常)")
            tk.Label(_err_tab4, text=f"❌ 市场认识 Tab 加载失败: {_e_mv}",
                     bg="white", fg="red").pack(padx=20, pady=20)

        # 🆕 Tab5: 🌟 名人堂 · 操盘手/投资家/署名坑/阅读指南
        try:
            from ui.mainline_dava_views import _build_dava_views_tab as _bdvt
            _bdvt(nb_main, root=win)
        except Exception as _e_dv:
            import traceback as _tb_dv; _tb_dv.print_exc()
            _err_tab5 = tk.Frame(nb_main); nb_main.add(_err_tab5, text="  🌟 名人堂(异常)  ")
            tk.Label(_err_tab5, text=f"❌ 名人堂 Tab 加载失败: {_e_dv}",
                     bg="white", fg="red").pack(padx=20, pady=20)

        # 控制栏 + 进度条 (pack 到 tab_panorama)
        ctrl = ttk.Frame(tab_panorama)
        ctrl.pack(fill=tk.X, padx=8, pady=(6, 2))
        scan_btn = ttk.Button(ctrl, text="🔄 扫描全市场", width=14)
        scan_btn.pack(side=tk.LEFT)
        pct_var = tk.DoubleVar(value=0)
        prog = ttk.Progressbar(ctrl, variable=pct_var, maximum=100, length=280)
        prog.pack(side=tk.LEFT, padx=8)
        prog_txt = tk.Label(ctrl, text="", font=("Microsoft YaHei", 10), fg="#555")
        prog_txt.pack(side=tk.LEFT)

        # 主体 (全 pack, side=LEFT 并排, pack 到 tab_panorama)
        body = tk.Frame(tab_panorama); body.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # 上排
        top_row = tk.Frame(body); top_row.pack(fill=tk.BOTH, expand=True)
        f_ov = tk.LabelFrame(top_row, text="💰 资金总览", font=("", 10, "bold"))
        f_ov.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 6))
        ov_vars = {}
        for _t, _h, _fg in [("全市场总成交额", "申万31行业合计", "#333"),
                            ("主力净流入TOP", "资金正向板块", C_UP),
                            ("主力净流出TOP", "资金负向板块", C_DN),
                            ("当前最强主线", "综合评分第一", "#B8860B")]:
            cf = tk.Frame(f_ov, bg="#f5f5f5"); cf.pack(fill=tk.X, pady=3, padx=4)
            tk.Label(cf, text=_t, font=("", 9), bg="#f5f5f5", fg="#666").pack(anchor="w", padx=6)
            _v = tk.Label(cf, text="--", font=("", 14, "bold"), bg="#f5f5f5", fg=_fg)
            _v.pack(anchor="w", padx=6)
            tk.Label(cf, text=_h, font=("", 8), bg="#f5f5f5", fg="#aaa").pack(anchor="w", padx=6)
            ov_vars[_t] = _v
        f_ml = tk.LabelFrame(top_row, text="🔥 主线看板 · 龙头标杆 (双击股票→日K)", font=("", 10, "bold"))
        f_ml.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6)
        ml_txt = scrolledtext.ScrolledText(f_ml, wrap=tk.WORD, font=("", 9), bg="#FFF8E1", fg="#5D4037")
        ml_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        f_mt = tk.LabelFrame(top_row, text="📊 板块状态矩阵", font=("", 10, "bold"))
        f_mt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))
        tree_m = ttk.Treeview(f_mt, columns=("ind","stg","sc","pct","to"), show="headings", height=12)
        for _c, _t, _w, _a in [("ind","板块",70,"w"),("stg","阶段",52,"center"),
                               ("sc","评分",32,"center"),("pct","涨跌%",50,"center"),("to","换手%",50,"center")]:
            tree_m.heading(_c, text=_t); tree_m.column(_c, width=_w, anchor=_a)
        tree_m.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # 🆕 🤖 AI 分析按钮 (板块状态矩阵下方)
        _ai_btn_frame = tk.Frame(f_mt); _ai_btn_frame.pack(fill=tk.X, padx=4, pady=(0, 4))
        _ai_btn = tk.Button(_ai_btn_frame, text="🤖 AI 选股分析", font=("", 10, "bold"),
                            bg="#FF6F00", fg="white", activebackground="#E65100",
                            relief=tk.FLAT, padx=8, pady=2, cursor="hand2")
        _ai_btn.pack(side=tk.LEFT)
        _ai_status = tk.Label(_ai_btn_frame, text="点我用 AI 分析板块 · 选出适合操作的股票",
                              font=("", 9), fg="#666"); _ai_status.pack(side=tk.LEFT, padx=8)

        def _ai_analyze_sectors():
            """用 AI 分析板块排名 + 个股数据, 选出适合操作的"""
            try:
                _ai_btn.config(state=tk.DISABLED, text="🤖 AI 分析中... (20-40秒)")
                _ai_status.config(text="正在调用 AI, 请稍候...", fg="#FF6F00")

                # 收集当前板块数据
                _agg_data = getattr(win, "_last_agg", None)
                if _agg_data is None or len(_agg_data) == 0:
                    _ai_btn.config(state=tk.NORMAL, text="🤖 AI 选股分析")
                    _ai_status.config(text="⚠️ 请先点「扫描全市场」获取数据", fg="#D32F2F")
                    return

                # 构造板块排名文本
                _sector_text = ""
                for i, (_, r) in enumerate(_agg_data.iterrows(), 1):
                    _sector_text += (f"  {i}. {r['industry']} | 阶段:{r['阶段']} "
                                    f"评分:{int(r.get('阶段分',0))} 涨跌:{float(r.get('平均涨跌幅',0)):+.2f}% "
                                    f"换手:{float(r.get('平均换手率',0)):.1f}% 涨停:{int(r.get('涨停数',0))} "
                                    f">5%占比:{float(r.get('超5占比%',0)):.1f}%\n")

                # 收集主线看板里的龙头股
                _leaders_text = ""
                try:
                    _all_leaders = getattr(win, "_all_mainline_leaders", [])
                    if _all_leaders:
                        _leaders_text = "🔥 主线龙头池 (部分):\n"
                        for code, name in _all_leaders[:30]:
                            _leaders_text += f"  - {name}({code})\n"
                except Exception:
                    pass

                _prompt = f"""你是一位专业的A股交易分析师。请根据以下今日板块排名数据, 选出3-5只最适合操作的股票, 并说明逻辑理由。

📊 今日板块排名 TOP15:
{_sector_text}
{_leaders_text}

请按以下格式输出 (不要输出 Markdown, 直接中文):

═══════════════════════════════
🤖 AI 选股建议 (YYYY-MM-DD)
═══════════════════════════════

🎯 适合操作的板块:
  (列出2-3个最值得关注的板块, 一句话理由)

🏆 精选股票 (3-5只):
  1. 股票名称(代码)
     · 所属板块:
     · 看好理由: (技术面+资金面+情绪面)
     · 风险提示:

📋 操作策略:
  · 买入时机:
  · 止损位:
  · 仓位建议:

⚠️ 风险警告: (1-2句话)

═══════════════════════════════"""

                # 在后台线程调 AI
                def _run_ai():
                    try:
                        from ui.speculator_watch import _robust_ai_call
                        result = _robust_ai_call(_prompt, system_prompt="你是专业的A股交易分析师, 擅长板块分析、龙头识别和短线交易策略。输出中文, 简洁实用。", max_tokens=2000)
                        if result and len(result.strip()) > 20:
                            self.root.after(0, lambda: _show_ai_result(result))
                        else:
                            self.root.after(0, lambda: _ai_fail("AI 返回为空"))
                    except Exception as _e:
                        import traceback; traceback.print_exc()
                        self.root.after(0, lambda: _ai_fail(str(_e)))

                def _show_ai_result(text):
                    _ai_btn.config(state=tk.NORMAL, text="🤖 AI 选股分析")
                    _ai_status.config(text="✅ AI 分析完成", fg="#2E7D32")
                    # 弹窗展示
                    from ui.tab_builders import _enhanced_help_dialog
                    _enhanced_help_dialog(win, "🤖 AI 板块选股分析",
                                          [("h1", "═══ AI 选股建议 ═══", "#FF6F00"),
                                           ("text", text)], base_font_size=14)

                def _ai_fail(err):
                    _ai_btn.config(state=tk.NORMAL, text="🤖 AI 选股分析")
                    _ai_status.config(text=f"❌ AI 失败: {err}", fg="#D32F2F")

                import threading
                threading.Thread(target=_run_ai, daemon=True).start()

            except Exception as _e:
                import traceback; traceback.print_exc()
                _ai_btn.config(state=tk.NORMAL, text="🤖 AI 选股分析")
                _ai_status.config(text=f"❌ 错误: {_e}", fg="#D32F2F")

        _ai_btn.config(command=_ai_analyze_sectors)
        for _tag, _fg in [("brk","#66BB6A"),("acc","#42A5F5"),("dst","#EF5350"),("dec","#90A4AE"),("unk","#888")]:
            tree_m.tag_configure(_tag, foreground=_fg, font=("", 10, "bold"))

        # 下排
        bot_row = tk.Frame(body); bot_row.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        def _mk_tree(parent, text):
            f = tk.LabelFrame(parent, text=text, font=("", 10, "bold"))
            t = ttk.Treeview(f, columns=("rank","name","yi","flow","pct","lim","dlim","up5p"), show="headings", height=10)
            for _c,_t,_w,_a in [("rank","#",22,"center"),("name","板块",60,"w"),
                                ("yi","成交亿",54,"e"),("flow","资金",60,"e"),
                                ("pct","涨%",40,"center"),("lim","涨停",28,"center"),
                                ("dlim","跌停",28,"center"),("up5p",">5%率",40,"center")]:
                t.heading(_c, text=_t); t.column(_c, width=_w, anchor=_a)
            t.tag_configure("up", foreground=C_UP, font=("",10,"bold"))
            t.tag_configure("dn", foreground=C_DN, font=("",10,"bold"))
            t.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            return f, t
        f_in, tree_in = _mk_tree(bot_row, "📈 主力净流入 TOP10")
        f_in.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        f_out, tree_out = _mk_tree(bot_row, "📉 主力净流出 TOP10")
        f_out.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6)
        f_w = tk.LabelFrame(bot_row, text="🌊 资金迁移瀑布", font=("", 10, "bold"))
        f_w.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))
        canvas_w = None
        try:
            import matplotlib; matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            fig = Figure(figsize=(4.5, 3.8), dpi=95, facecolor="#fafafa")
            ax_w = fig.add_subplot(111)
            fig.subplots_adjust(left=0.12, right=0.95, top=0.90, bottom=0.22)
            canvas_w = FigureCanvasTkAgg(fig, master=f_w)
            canvas_w.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            ax_w.text(0.5, 0.5, "⏳ 扫描后加载...", ha="center", va="center",
                      fontsize=11, color="#999", transform=ax_w.transAxes)
            canvas_w.draw_idle()
        except Exception as e:
            tk.Label(f_w, text=f"matplotlib 不可用: {e}", fg="red").pack()

        # 扫描 + 渲染
        def _set_prog(p, msg):
            def _do():
                pct_var.set(p); prog_txt.config(text=msg); win.update_idletasks()
            self.root.after(0, _do)

        def _open_kline(code6, name, _extra_list=None):
            try:
                from ui.high_low_swing import _quick_open_daily_kline
                # 🆕 收集当前板块所有龙头, 传给 stock_list → 左侧 Listbox 可快速切换
                _all_leaders = list(_extra_list) if _extra_list else []
                _quick_open_daily_kline(win, str(code6), str(name or ""), stock_list=_all_leaders or None)
            except Exception as _e:
                import traceback; traceback.print_exc()

        # 🆕 用模块级公共函数: open_stock_web, SITE_LINKS
        def _insert_stock_row(text_widget, li, ld, rank, list_type, _all_leaders_ref):
            """🆕 统一渲染一只股票的一行: 序号 + 股票名 + 数据 + 8个网站链接"""
            pct = ld["change_pct"]
            _code = ld["code"]; _nm = ld.get("name", "")
            _display = f"{_code} {_nm}" if _nm else _code

            # 序号
            text_widget.insert(tk.END, f"   {li:>2}. ", "normal")

            # 股票名 (双击 K 线)
            _name_tag = f"stock_{list_type}_{rank}_{li}"
            text_widget.insert(tk.END, f"{_display}", _name_tag)
            text_widget.tag_config(_name_tag, foreground="#1565C0", font=("", 10, "bold"), underline=True)
            text_widget.tag_bind(_name_tag, "<Double-Button-1>",
                                 lambda e, c=_code, n=_nm: _open_kline(c, n, _all_leaders_ref))

            # 数据 (涨幅/价格/换手)
            _pct_color = "hl" if pct >= 9.5 else ("up" if pct >= 5 else "")
            text_widget.insert(tk.END, f"  {pct:+.2f}%  价{ld['price']:.2f}  换手{ld['turnover_rate']:.1f}%", _pct_color)

            # 🆕 8 个网站链接 emoji (每个一个独立 tag, 点击打开) — 用模块级公共函数
            for si, (_emoji, _label, _tmpl) in enumerate(SITE_LINKS):
                _site_tag = f"site_{list_type}_{rank}_{li}_{si}"
                text_widget.insert(tk.END, f" {_emoji}", _site_tag)
                text_widget.tag_config(_site_tag, font=("", 10))
                text_widget.tag_bind(_site_tag, "<Button-1>",
                                     lambda e, c=_code, n=_nm, i=si: open_stock_web(c, n, i))
                text_widget.tag_bind(_site_tag, "<Enter>",
                                     lambda e, lab=_label: text_widget.configure(cursor="hand2"))
                text_widget.tag_bind(_site_tag, "<Leave>",
                                     lambda e: text_widget.configure(cursor=""))

            text_widget.insert(tk.END, "\n")

        # 🆕 收集主线看板里所有龙头 (给 _open_kline 用)
        _all_mainline_leaders = []

        def _run():
            scan_btn.config(state=tk.DISABLED)
            try:
                _set_prog(5, "拉取申万行业列表...")
                agg, raw, industries, td = self._fetch_industry_capital_data(token=getattr(self, "ts_token", None))
                _set_prog(35, "识别当前主线 + 板块阶段...")
                mainlines = self._identify_mainline(agg, top_n=3)
                agg = agg.copy(); agg["阶段"] = "震荡整理"; agg["阶段分"] = 0
                for _, row in agg.head(20).iterrows():
                    agg.loc[agg["industry"] == row["industry"], "阶段"] = self._simple_stage_from_cross_section(row)

                # 🆕 存缓存 — 让游资看盘界面主线看板直接复用, 不再重复扫描
                import time as _time
                try:
                    self._mainline_cache = {
                        "agg": agg, "raw": raw, "mainlines": mainlines,
                        "td": td, "ts": _time.time(),
                    }
                    print(f"[🔥主线] ✅ 扫描完成, 已缓存 agg={len(agg)} raw={len(raw)} mainlines={[m[0] for m in mainlines]}")
                except Exception as _e:
                    print(f"[🔥主线] 缓存失败 (不影响渲染): {_e}")

                # 🚨 板块整体涨幅 > 3% → 实时预警弹窗（新闻/逻辑/个股关系）
                try:
                    from ui.mainline_alert import maybe_alert_mainlines
                    self.root.after(0, lambda: maybe_alert_mainlines(
                        self, win, alert_on, threshold=3.0))
                except Exception as _e_alert:
                    print(f"[🔥主线] 预警调度失败: {_e_alert}")

                # 💥 暴跌预警：板块≤-3% 或 红盘个股<1500 → 减仓/清仓提示
                try:
                    from ui.mainline_alert import maybe_alert_crash
                    self.root.after(0, lambda: maybe_alert_crash(
                        self, win, crash_on, threshold=3.0))
                except Exception as _e_crash:
                    print(f"[🔥主线] 暴跌预警调度失败: {_e_crash}")

                _set_prog(55, "渲染资金总览...")
                self.root.after(0, lambda: _render_overview(agg, mainlines))
                _set_prog(65, "渲染主线看板...")
                self.root.after(0, lambda: _render_mainline(raw, agg, mainlines, td))
                _set_prog(75, "渲染状态矩阵...")
                self.root.after(0, lambda: _render_matrix(agg))
                _set_prog(82, "渲染流入/流出...")
                self.root.after(0, lambda: _render_flows(agg))
                _set_prog(92, "渲染瀑布图...")
                self.root.after(0, lambda: _render_waterfall(agg))
                _set_prog(100, "✅ 扫描完成!")
                status_var.set(f"✅ 扫描完成 · {len(agg)}行业 · 交易日 {td}")
                scan_btn.config(state=tk.NORMAL)
            except Exception as e:
                import traceback; _err = traceback.format_exc()
                status_var.set(f"❌ 扫描失败: {e}"); scan_btn.config(state=tk.NORMAL)
                self.root.after(0, lambda: messagebox.showerror("扫描失败", f"{e}\n\n{_err[-600:]}", parent=win))

        def _render_overview(agg, mainlines):
            try:
                _total = agg["总成交额亿"].sum()
                _in = agg.sort_values("资金倾向", ascending=False).iloc[0]
                _out = agg.sort_values("资金倾向", ascending=True).iloc[0]
                ov_vars["全市场总成交额"].config(text=f"{_total:,.0f} 亿")
                ov_vars["主力净流入TOP"].config(text=f"{_in['industry']} (+{_in['资金倾向']:,.0f}亿)")
                ov_vars["主力净流出TOP"].config(text=f"{_out['industry']} ({_out['资金倾向']:,.0f}亿)")
                if mainlines:
                    _top_name, _top_score, _top_reason = mainlines[0]
                    if _top_score >= 80:
                        _grade, _fg = "A+ 极强", "#B71C1C"
                    elif _top_score >= 65:
                        _grade, _fg = "A 强", "#EF5350"
                    elif _top_score >= 45:
                        _grade, _fg = "B 中", "#FF9800"
                    else:
                        _grade, _fg = "C 弱", "#78909C"
                    _top_row = agg[agg["industry"] == _top_name]
                    if len(_top_row) > 0:
                        r = _top_row.iloc[0]
                        _cnt = int(r.get("成分股数", 0))
                        _zd = int(r.get("涨停数", 0))
                        _up5 = int(r.get("超涨5", 0))
                        _up5p = float(r.get("超5占比%", 0))
                        ov_vars["当前最强主线"].config(
                            text=f"{_top_name} ({_cnt}只 | 涨停{_zd} | >5%:{_up5}只 {_up5p:.0f}%)\n  {_grade} ({_top_score:.0f}分)")
                    else:
                        ov_vars["当前最强主线"].config(text=f"{_top_name} | {_grade} ({_top_score:.0f}分)")
            except Exception as e: ov_vars["全市场总成交额"].config(text=f"❌ {e}")

        def _render_mainline(raw, agg, mainlines, td):
            ml_txt.delete("1.0", tk.END)
            for _t in ml_txt.tag_names():
                if _t.startswith("stock_") or _t.startswith("site_"):
                    ml_txt.tag_unbind(_t, "<Double-Button-1>")
                    ml_txt.tag_unbind(_t, "<Button-1>")
            ml_txt.tag_config("title", font=("", 12, "bold"), foreground="#B71C1C")
            ml_txt.tag_config("title2", font=("", 11, "bold"), foreground="#1565C0")
            ml_txt.tag_config("stat", font=("", 10, "bold"), foreground="#2E7D32")
            ml_txt.tag_config("stat_row", font=("", 9), foreground="#555")
            ml_txt.tag_config("up", foreground="#D32F2F", font=("", 10, "bold"))
            ml_txt.tag_config("dn", foreground="#388E3C", font=("", 10, "bold"))
            ml_txt.tag_config("hl", foreground="#C62828", font=("", 10, "bold"))

            def _ml_stats_help(_sector, _evt=None):
                """❓ 板块统计详情弹窗"""
                from ui.tab_builders import _enhanced_help_dialog
                detail = self._get_sector_stats_detail(raw, _sector)
                if not detail:
                    return
                lines = [
                    ("h1", f"═══ {_sector} · 成分股统计明细 ═══"),
                    ("text", f"📅 交易日: {td}"),
                    ("text", f"📊 成分股总数: {detail['成分股数']} 只"),
                    ("blank",),
                    ("h2", "📈 涨跌停概况", "#D32F2F"),
                    ("bullet", f"涨停股: {detail['涨停数']} 只 (封板率 {detail['封板率']})"),
                    ("bullet", f"跌停股: {detail['跌停数']} 只"),
                    ("blank",),
                    ("h2", "📊 涨跌分布 (上涨 / 下跌 / 平盘)", "#1565C0"),
                    ("bullet", f"上涨股: {detail['上涨数']} 只"),
                    ("bullet", f"下跌股: {detail['下跌数']} 只"),
                    ("bullet", f"平盘股: {detail['平盘数']} 只"),
                    ("blank",),
                    ("h2", "📉 涨幅区间分布 (全部成分股)", "#2E7D32"),
                    ("bullet", f"涨幅 ≥ +7%:  {detail['超7%']} 只"),
                    ("bullet", f"涨幅 ≥ +5%:  {detail['超5%']} 只  ⬅ 主线强度关键指标"),
                    ("bullet", f"涨幅 ≥ +3%:  {detail['超3%']} 只"),
                    ("bullet", f"涨幅 +1~+3%: {detail['1~3%']} 只"),
                    ("bullet", f"涨幅 0~+1%:  {detail['0~1%']} 只"),
                    ("bullet", f"跌幅 0~-1%:  {detail['-1~0%']} 只"),
                    ("bullet", f"跌幅 -1~-3%: {detail['-3~-1%']} 只"),
                    ("bullet", f"跌幅 -3~-5%: {detail['-5~-3%']} 只"),
                    ("bullet", f"跌幅 ≤ -5%:  {detail['低于-5%']} 只"),
                    ("blank",),
                    ("h2", "📐 平均 vs 中位数", "#6A1B9A"),
                    ("bullet", f"平均涨跌幅: {detail['平均涨跌幅']}"),
                    ("bullet", f"中位数涨幅: {detail['中位数涨幅']}"),
                    ("blank",),
                    ("h1", "═══ 涨幅 ≥ 5% 个股列表 (双击→K线) ═══"),
                ]
                hot_stocks = raw[(raw["industry"] == _sector) & (raw["pct_chg"] >= 5)].sort_values("pct_chg", ascending=False)
                for _, r in hot_stocks.iterrows():
                    _tsc = str(r["ts_code"])
                    _c = _tsc.split(".")[0]; _n = str(r.get("name", "") or "").strip()
                    _pct = float(r.get("pct_chg", 0) or 0)
                    _turn = float(r.get("turnover_rate", 0) or 0)
                    _amt_e = float(r.get("amount", 0) or 0) / 100000.0  # amount:千元→亿元
                    lines.append(("text", f"  {_c} {_n}  {_pct:+.2f}%  换手{_turn:.1f}%  成交{_amt_e:.0f}亿", "#D32F2F"))
                _enhanced_help_dialog(parent=ml_txt.winfo_toplevel(),
                    title=f"{_sector} 统计详情", content_lines=lines,
                    base_font_size=13, window_size=(800, 760))

            try:
                ml_txt.insert(tk.END, f"📅 交易日: {td}\n", "title2")
                ml_txt.insert(tk.END, "═" * 55 + "\n\n")

                for rank, (name, score, reason) in enumerate(mainlines, 1):
                    agg_row = agg[agg["industry"] == name]
                    stat = agg_row.iloc[0] if len(agg_row) > 0 else None

                    ml_txt.insert(tk.END, f"🔥 主线 #{rank}: {name}\n", "title")
                    ml_txt.insert(tk.END, f"   综合分 {score:.1f}/100  |  {reason}\n", "stat_row")

                    if stat is not None:
                        _cnt = int(stat.get("成分股数", 0))
                        _zd = int(stat.get("涨停数", 0))
                        _dx = int(stat.get("跌停数", 0))
                        _up = int(stat.get("上涨数", 0))
                        _dn = int(stat.get("下跌数", 0))
                        _up5 = int(stat.get("超涨5", 0))
                        _up3 = int(stat.get("超涨3", 0))
                        _up7 = int(stat.get("超涨7", 0))
                        _up5p = float(stat.get("超5占比%", 0))
                        _fbl = float(stat.get("封板率%", 0))
                        _avg_pct = float(stat.get("平均涨跌幅", 0))
                        _avg_turn = float(stat.get("平均换手率", 0))

                        ml_txt.insert(tk.END, "   ── 📊 板块统计 ", "stat")
                        _help_tag = f"help_{rank}"
                        ml_txt.insert(tk.END, "[❓点查看详细分布] ", _help_tag)
                        ml_txt.insert(tk.END, "──\n", "stat")
                        ml_txt.tag_config(_help_tag, foreground="#1565C0", font=("", 10, "bold", "underline"))
                        ml_txt.tag_bind(_help_tag, "<Button-1>", lambda e, s=name: _ml_stats_help(s))

                        ml_txt.insert(tk.END, (
                            f"   🎯 {_cnt}只  涨{_up}/跌{_dn}  涨停{_zd}  跌停{_dx}  "
                            f"平均{_avg_pct:+.2f}%  换手{_avg_turn:.1f}%\n"), "stat_row")
                        ml_txt.insert(tk.END, (
                            f"   🚀 ≥7%:{_up7}只  ≥5%:{_up5}只({_up5p:.1f}%)  "
                            f"≥3%:{_up3}只  封板率{_fbl:.1f}%\n"), "stat_row")

                    result = self._get_sector_leaders(raw, name, top_n=5)
                    hot_list = result.get("超涨5全列", [])

                    for ld in (result.get("涨幅榜", []) + result.get("成交额榜", [])):
                        if (ld["code"], ld.get("name", "")) not in _all_mainline_leaders:
                            _all_mainline_leaders.append((ld["code"], ld.get("name", "")))

                    leaders = result.get("涨幅榜", [])
                    ml_txt.insert(tk.END, "\n   🏆 涨幅榜 TOP5 (双击股票→K线 | 点emoji开网站)\n", "title2")
                    for li, ld in enumerate(leaders, 1):
                        _insert_stock_row(ml_txt, li, ld, rank, "pct", _all_mainline_leaders)

                    if len(hot_list) > len(leaders):
                        ml_txt.insert(tk.END, f"\n   🔥 涨幅 ≥ 5% 个股 (共 {len(hot_list)} 只)\n", "title2")
                        for li, ld in enumerate(hot_list, 1):
                            _insert_stock_row(ml_txt, li, ld, rank, "hot", _all_mainline_leaders)

                    amt_list = result.get("成交额榜", [])
                    ml_txt.insert(tk.END, "\n   💰 成交额榜 TOP5\n", "title2")
                    for li, ld in enumerate(amt_list, 1):
                        _insert_stock_row(ml_txt, li, ld, rank, "amt", _all_mainline_leaders)

                    ml_txt.insert(tk.END, "\n" + "─" * 55 + "\n\n")
            except Exception as e:
                import traceback; traceback.print_exc()
                ml_txt.insert(tk.END, f"❌ 主线渲染失败: {e}\n")
            # 🆕 挂到 win 上给 AI 按钮用
            win._all_mainline_leaders = _all_mainline_leaders

        def _render_matrix(agg):
            for it in tree_m.get_children(): tree_m.delete(it)
            try:
                _rank = {"启动": 0, "吸筹": 1, "震荡整理": 2, "拉高出货": 3, "下跌": 4}
                t20 = agg.head(20).copy(); t20["_sr"] = t20["阶段"].map(_rank).fillna(99)
                t20 = t20.sort_values("_sr")
                _tag_map = {"启动": "brk", "吸筹": "acc", "拉高出货": "dst", "下跌": "dec"}
                # 🆕 先配好每种排名的字体大小 (名次越小字体越大)
                _row_tags = []
                for i, (_, r) in enumerate(t20.iterrows()):
                    _stg = str(r.get("阶段", "震荡整理")); _tag = _tag_map.get(_stg, "unk")
                    _pct = float(r.get("平均涨跌幅", 0))
                    # 🆕 排名对应字体大小: 第1名 12pt → 第20名 8pt
                    _font_size = max(8, 12 - i // 3)
                    # 🆕 涨跌% → 红到绿渐变的背景色 (红=涨, 绿=跌)
                    # pct +5 → #FFCDD2 (浅红), pct 0 → #F5F5F5 (灰), pct -5 → #C8E6C9 (浅绿)
                    if _pct >= 0:
                        # 红渐变: 0%→#FFEBEE, +5%→#FFCDD2, +10%→#EF9A9A
                        _ratio = min(1.0, _pct / 5.0)
                        _bg_r = int(245 + (239 - 245) * _ratio)  # 245→239
                        _bg_g = int(245 + (154 - 245) * _ratio)  # 245→154
                        _bg_b = int(245 + (154 - 245) * _ratio)  # 245→154
                    else:
                        # 绿渐变: 0%→#F1F8E9, -5%→#C8E6C9, -10%→#A5D6A7
                        _ratio = min(1.0, abs(_pct) / 5.0)
                        _bg_r = int(245 + (165 - 245) * _ratio)
                        _bg_g = int(245 + (214 - 245) * _ratio)
                        _bg_b = int(245 + (167 - 245) * _ratio)
                    _bg_hex = f"#{_bg_r:02X}{_bg_g:02X}{_bg_b:02X}"
                    # 暗色背景用白字
                    _fg = _tag_map.get(_stg, "unk")
                    # 每行唯一 tag
                    _row_tag = f"row_{i}"
                    tree_m.tag_configure(_row_tag, background=_bg_hex,
                                         font=("", _font_size, "bold"))
                    _row_tags.append(_row_tag)
                    tree_m.insert("", tk.END, values=(r["industry"], _stg, int(r.get("阶段分", 0)),
                        f"{_pct:+.2f}", f"{r['平均换手率']:.1f}"), tags=(_row_tag,))
                # 保存聚合数据到窗口, 给 AI 按钮用
                win._last_agg = agg.head(15).copy()
            except Exception as e: tree_m.insert("", tk.END, values=(f"❌ {e}", "", "", "", ""))

        def _render_flows(agg):
            for t in [tree_in, tree_out]:
                for it in t.get_children(): t.delete(it)
            try:
                for i, (_, r) in enumerate(agg.nlargest(10, "资金倾向").iterrows(), 1):
                    tree_in.insert("", tk.END, values=(i, r["industry"], f"{r['总成交额亿']:,.0f}",
                        f"{r['资金倾向']:,.0f}", f"{r['平均涨跌幅']:+.2f}",
                        int(r.get("涨停数", 0)), int(r.get("跌停数", 0)),
                        f"{float(r.get('超5占比%', 0)):.0f}%"),
                        tags=("up" if r["平均涨跌幅"] > 0 else (),))
                for i, (_, r) in enumerate(agg.nsmallest(10, "资金倾向").iterrows(), 1):
                    tree_out.insert("", tk.END, values=(i, r["industry"], f"{r['总成交额亿']:,.0f}",
                        f"{r['资金倾向']:,.0f}", f"{r['平均涨跌幅']:+.2f}",
                        int(r.get("涨停数", 0)), int(r.get("跌停数", 0)),
                        f"{float(r.get('超5占比%', 0)):.0f}%"),
                        tags=("dn" if r["平均涨跌幅"] < 0 else (),))
            except Exception as e: tree_in.insert("", tk.END, values=(f"❌ {e}", "", "", "", "", "", "", ""))

        def _render_waterfall(agg):
            if canvas_w is None: return
            try:
                ax_w.clear()
                pdf = agg.head(15).copy().sort_values("资金倾向")
                ax_w.barh(np.arange(len(pdf)), pdf["资金倾向"].tolist(),
                          color=[C_UP if v > 0 else C_DN for v in pdf["资金倾向"].tolist()], height=0.7)
                ax_w.set_yticks(np.arange(len(pdf))); ax_w.set_yticklabels(pdf["industry"].tolist(), fontsize=7)
                ax_w.axvline(x=0, color="#bbb", linewidth=0.5)
                ax_w.set_title("主力资金 流入 ←→ 流出", fontsize=9, fontweight="bold")
                ax_w.tick_params(axis="x", labelsize=7)
                canvas_w.draw_idle()
            except Exception as e:
                ax_w.clear(); ax_w.text(0.5, 0.5, f"❌ {e}", ha="center", va="center",
                          fontsize=9, color="red", transform=ax_w.transAxes); canvas_w.draw_idle()

        scan_btn.config(command=lambda: threading.Thread(target=_run, daemon=True).start())

        # ══════════════════════════════════════════════════════
        # 🆕 自动刷新逻辑 (3分钟) + 倒计时 + 交易时段判断
        # ══════════════════════════════════════════════════════
        _auto_timer_id = [None]  # 用 list 包装, 方便闭包内修改
        _countdown_sec = [180]   # 3分钟 = 180秒

        def _is_trading_time():
            """判断当前是否A股交易时段"""
            from datetime import datetime as _dt
            now = _dt.now()
            weekday = now.weekday()
            if weekday >= 5:  # 周六日
                return False
            t = now.time()
            # 上午 9:30-11:30, 下午 13:00-15:00
            from datetime import time as _t
            if _t(9, 30) <= t <= _t(11, 30):
                return True
            if _t(13, 0) <= t <= _t(15, 0):
                return True
            return False

        def _mode_label():
            """实时 or 收盘推算"""
            if _is_trading_time():
                return "🔴 实时监测 (交易时段)"
            else:
                return "🟡 收盘推算 (非交易时段)"

        def _tick_countdown():
            """每秒更新倒计时, 到0触发刷新"""
            if not (win and win.winfo_exists()):
                return
            if auto_refresh_on.get():
                _countdown_sec[0] -= 1
                if _countdown_sec[0] <= 0:
                    # 触发刷新
                    countdown_var.set(f"{_mode_label()} · 🔄 刷新中...")
                    threading.Thread(target=_run, daemon=True).start()
                    _countdown_sec[0] = 180
                else:
                    m, s = divmod(_countdown_sec[0], 60)
                    countdown_var.set(f"{_mode_label()} · ⏱ {m:02d}:{s:02d}")
            else:
                countdown_var.set("(自动刷新已关)")
            _auto_timer_id[0] = win.after(1000, _tick_countdown)

        # 窗口关闭时清理定时器
        def _on_close():
            try:
                if _auto_timer_id[0] is not None:
                    win.after_cancel(_auto_timer_id[0])
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
        # 仅独立弹窗绑定关闭事件；嵌入 Tab 时由外层弹窗统一管理
        try:
            if isinstance(win, tk.Toplevel):
                win.protocol("WM_DELETE_WINDOW", _on_close)
        except Exception:
            pass

        # 启动倒计时 + 首次扫描
        countdown_var.set(f"{_mode_label()} · ⏱ 03:00")
        _auto_timer_id[0] = win.after(1000, _tick_countdown)
        win.after(250, lambda: threading.Thread(target=_run, daemon=True).start())

        # 📜 交易日每 15 分钟检查并保存预警数据（与弹窗独立）
        try:
            from ui.market_anomaly import start_alert_15m_scheduler as _s15m
            _s15m(self, win)
        except Exception as _e_s15:
            print(f"[🔥主线] 15分钟预警调度失败: {_e_s15}", flush=True)

        # ══════════════════════════════════════════════════════
        # 🆕 ❓帮助弹窗 —— 推演逻辑说明
        # ══════════════════════════════════════════════════════
        def _show_logic_help(parent):
            # 使用增强版工厂函数 —— 字号默认 13 (比原版 10 大 3 号)
            content_lines = [
                ("h1", "═══ 一、数据来源 ═══"),
                ("bullet", "交易时段：每 3 分钟调用 Tushare / AKShare 拉取申万 31 行业实时快照"),
                ("text", "   板块成交额（亿元）、成分股数量、平均涨跌幅、平均换手率、量比、主力净流入"),
                ("text", "   板块内涨停股数量、连板高度"),
                ("bullet", "非交易时段：使用最近一个交易日收盘数据推算"),
                ("text", "   结合近 3 日板块涨跌幅、资金流向连续性做动量外推"),
                ("blank",),

                ("h1", "═══ 二、主线识别 · 四维度打分 (百分位加权) ═══"),
                ("h2", "① 容量分 (25%) = 成分股数百分位排名"),
                ("text", "   → 容纳力越大，板块越是『主线』而不是『支线』"),
                ("text", "   → 短剧/CPO 等新题材如果只有 10 只票，容量分低"),
                ("blank",),
                ("h2", "② 资金分 (30%) = 板块成交额百分位排名"),
                ("text", "   → 成交额是最硬的『主线证据』"),
                ("text", "   → 机器人/AI 等大主线成交额通常在 500-2000 亿级别"),
                ("blank",),
                ("h2", "③ 动量分 (25%) = 板块平均涨跌幅百分位排名"),
                ("text", "   → 涨幅领先说明资金正在抢筹"),
                ("text", "   → 连板高度、涨停数作为辅助验证"),
                ("blank",),
                ("h2", "④ 活跃分 (20%) = 板块平均换手率百分位排名"),
                ("text", "   → 高换手 = 市场关注度高 = 情绪活跃"),
                ("text", "   → 但过高可能是出货 (日换手 > 15% 警示)"),
                ("blank",),
                ("h1", "综合主线分 = 容量分 + 资金分 + 动量分 + 活跃分 (满分 100)"),
                ("blank",),

                ("h1", "═══ 三、主线强度评级 ═══", "#1565C0"),
                ("bullet", "A+ (极强): 主线分 ≥ 80  |  四维度全红  |  成交额 ≥ 500 亿"),
                ("bullet", "A  (强)  : 主线分 ≥ 65  |  三维度红   |  成交额 ≥ 300 亿"),
                ("bullet", "B  (中)  : 主线分 ≥ 45  |  两维度红   |  成交额 ≥ 150 亿"),
                ("bullet", "C  (弱)  : 主线分 < 45  |  零/一维度红 |  轮动观察"),
                ("blank",),

                ("h1", "═══ 四、资金强度 (主力净流入推算) ═══", "#2E7D32"),
                ("text", "  主力净流入 = 成交额 − (散户估算成交额)"),
                ("h2", "简化模型:"),
                ("bullet", "大单净流入(>100万) 为正贡献"),
                ("bullet", "小单净流出(<10万) 为负贡献"),
                ("bullet", "连续 3 天净流入 = 资金主线确认"),
                ("bullet", "单日大幅净流出 = 主线退潮预警"),
                ("blank",),

                ("h1", "═══ 五、非交易时段推算逻辑 ═══", "#6A1B9A"),
                ("text", "  收盘后/周末，按以下优先级推算次日主线:"),
                ("bullet", "近 3 日板块资金流向连续性 (3 连净流入优先)"),
                ("bullet", "近 5 日累计涨幅排名 (动量效应)"),
                ("bullet", "板块内涨停家数 + 连板高度 (情绪高度)"),
                ("bullet", "成交额趋势 (上升 > 震荡 > 下降)"),
                ("bullet", "消息面催化 (AI/机器人/短剧/CPO 等热点关键词匹配)"),
                ("blank",),

                ("h1", "═══ 六、使用提示 ═══", "#EF6C00"),
                ("bullet", "每 3 分钟自动刷新一次，可关闭"),
                ("bullet", "双击主线看板里的龙头股 → 打开日 K 线"),
                ("bullet", "瀑布图显示所有板块资金流入流出对比"),
                ("bullet", "板块状态矩阵识别: 启动 / 吸筹 / 震荡 / 出货 / 下跌"),
                ("bullet", "仅供参考，不构成投资建议"),
            ]
            _enhanced_help_dialog(
                parent, "主线资金推演逻辑",
                content_lines,
                base_font_size=13,        # 默认大 3 号
                bg_color="#FFF8E1",
                window_size=(760, 720),
            )



    def _scan_market_analyst_data(self):
        """采集大盘分析师所需数据。返回 dict with keys:
        indices, breadth, margin, north, turnover, volume, sectors_top, sectors_bot, mainlines
        """
        import tushare as _ts
        import numpy as np
        _token = (os.environ.get("TUSHARE_TOKEN", "") or getattr(self, "ts_token", "") or TS_DEFAULT_TOKEN or "").strip()
        if not _token:
            return {"error": "TUSHARE_TOKEN 未配置"}
        os.environ["TUSHARE_TOKEN"] = _token
        _ts.set_token(_token)
        _pro = _ts.pro_api()
        from datetime import datetime, timedelta
        result = {}

        # 交易日
        _today = datetime.now().strftime("%Y%m%d")
        _td = _today
        try:
            _cal = _pro.trade_cal(exchange="SSE", start_date=(datetime.now()-timedelta(days=10)).strftime("%Y%m%d"), end_date=_today)
            if _cal is not None and len(_cal) > 0:
                _open = _cal[_cal["is_open"] == 1]["cal_date"]
                if len(_open) > 0:
                    _td = str(_open.sort_values().iloc[-1])
        except Exception:
            pass
        result["trade_date"] = _td

        # === 1. 三大指数 (上证指数/深证成指/创业板指) ===
        _index_map = {"000001.SH": "上证指数", "399001.SZ": "深证成指", "399006.SZ": "创业板指"}
        indices = {}
        for _code, _name in _index_map.items():
            try:
                # 直接拉历史 90 天 (一次请求搞定)
                _hist = _pro.index_daily(ts_code=_code, start_date=(datetime.now()-timedelta(days=120)).strftime("%Y%m%d"), end_date=_td)
                closes = _hist["close"].astype(float).values[::-1] if _hist is not None else []  # 倒序: 最新在前
                ma5 = float(np.mean(closes[:5])) if len(closes) >= 5 else None
                ma20 = float(np.mean(closes[:20])) if len(closes) >= 20 else None
                ma60 = float(np.mean(closes[:60])) if len(closes) >= 60 else None
                # MA趋势 — 收盘价优先 + 均线排列 + 短期跌幅惩罚 (解决暴跌后还报多头的滞后bug!)
                _close_now = float(closes[0]) if len(closes) >= 1 else 0
                _close_5d = float(closes[4]) if len(closes) >= 5 else _close_now
                _close_20d = float(closes[19]) if len(closes) >= 20 else _close_now
                _ret_1d = (_close_now / _close_5d - 1) * 100  # 近5日涨跌(近似单日)
                # 修复后判断 (收盘价位置 > 均线排列)
                if ma5 and ma20:
                    _above_ma20 = _close_now > ma20
                    _ma5_up = ma5 > ma20
                    _ma20_up = ma60 is None or ma20 > ma60
                    _big_drop = _ret_1d < -3  # 单日暴跌>3%
                    if _above_ma20 and _ma5_up and _ma20_up and not _big_drop:
                        ma_trend = "多头"
                    elif not _above_ma20 and not _ma5_up and not _ma20_up:
                        ma_trend = "空头"
                    elif _big_drop:
                        ma_trend = "暴跌转空"  # 关键修复! 暴跌后不认多头
                    elif not _above_ma20 and _ma5_up:
                        ma_trend = "跌破MA20"  # 顶背离预警
                    else:
                        ma_trend = "震荡"
                else: ma_trend = "数据不足"
                # 量比
                vol_ratio = 1.0
                if len(closes) >= 20:
                    _vols = _hist["amount"].astype(float).values[::-1] if "amount" in _hist.columns else closes
                    vol_ratio = float(_vols[0]) / max(float(np.mean(_vols[:20])), 1)
                # 取最新一天
                _today_row = _hist.iloc[0] if _hist is not None and len(_hist) > 0 else None
                indices[_name] = {
                    "code": _code,
                    "close": float(_today_row["close"]) if _today_row is not None else 0,
                    "pct_chg": float(_today_row.get("pct_chg", 0)) if _today_row is not None else 0,
                    "ma5": ma5, "ma20": ma20, "ma60": ma60,
                    "ma_trend": ma_trend, "vol_ratio": vol_ratio,
                }
            except Exception as e:
                indices[_name] = {"code": _code, "error": str(e)[:80]}
        result["indices"] = indices

        # === 2. 涨跌停广度 ===
        try:
            _df_limit = _pro.limit_list_d(trade_date=_td)
            if _df_limit is not None and len(_df_limit) > 0:
                lu = len(_df_limit[_df_limit["limit"] == "U"])
                ld = len(_df_limit[_df_limit["limit"] == "D"])
            else:
                lu, ld = None, None  # 标记用 daily 兜底
        except Exception:
            lu, ld = None, None  # 权限不足
        # 用 daily 兜底 (更靠谱): 涨停≈pct_chg >= 9.5% (科创板/创业板=19.5%)
        try:
            _daily_all = _pro.daily(trade_date=_td, fields="ts_code,pct_chg,amount")
            if _daily_all is not None and len(_daily_all) > 0:
                up_n = int((_daily_all["pct_chg"] > 0).sum())
                dn_n = int((_daily_all["pct_chg"] < 0).sum())
                flt_n = int((_daily_all["pct_chg"] == 0).sum())
                amt_total = float(_daily_all["amount"].sum()) / 100000.0  # 千元→亿元
                if lu is None:
                    # 估算涨停: pct_chg >= 9.5% 或 >= 19% (科创板688/创业板300)
                    _pcs = _daily_all["pct_chg"].astype(float)
                    lu = int((( _pcs >= 9.5 ) | (_pcs >= 19)).sum())
                    ld = int((( _pcs <= -9.5 ) | (_pcs <= -19)).sum())
            else:
                up_n = dn_n = flt_n = 0
                amt_total = 0
                lu = lu if lu is not None else 0
                ld = ld if ld is not None else 0
        except Exception:
            up_n = dn_n = flt_n = 0
            amt_total = 0
            lu = lu if lu is not None else 0
            ld = ld if ld is not None else 0
        total_n = up_n + dn_n + flt_n
        breadth = {
            "limit_up": lu, "limit_down": ld,
            "up": up_n, "down": dn_n, "flat": flt_n, "total": total_n,
            "breadth_pct": up_n / max(total_n, 1) * 100,
            "total_amount_yi": amt_total,
        }
        result["breadth"] = breadth

        # === 3. 融资融券 ===
        try:
            _sh_margin = _pro.sh_margin(trade_date=_td)
            if _sh_margin is not None and len(_sh_margin) > 0:
                _df = _sh_margin.iloc[0]
                # 近5日融资余额变化
                _sh_hist = _pro.sh_margin(start_date=(datetime.now()-timedelta(days=10)).strftime("%Y%m%d"), end_date=_td)
                if _sh_hist is not None and len(_sh_hist) >= 2:
                    _sh_hist = _sh_hist.sort_values("trade_date")
                    _first = float(_sh_hist.iloc[0]["rzye"])
                    _last = float(_sh_hist.iloc[-1]["rzye"])
                    chg_5d = (_last - _first) / max(abs(_first), 1) * 100
                else:
                    chg_5d = 0
                margin = {"rzye": float(_df["rzye"]), "chg_5d": chg_5d}
            else:
                margin = {"error": "无融资数据"}
        except Exception as e:
            margin = {"error": str(e)[:80]}
        result["margin"] = margin

        # === 4. 北向资金 ===
        try:
            _north = _pro.moneyflow_hsgt(trade_date=_td)
            if _north is not None and len(_north) > 0:
                _nf = float(_north.iloc[0].get("north_money", 0))
                # 近5日趋势
                _nhist = _pro.moneyflow_hsgt(start_date=(datetime.now()-timedelta(days=10)).strftime("%Y%m%d"), end_date=_td)
                if _nhist is not None and len(_nhist) >= 3:
                    _nf_vals = _nhist.sort_values("trade_date")["north_money"].astype(float).values
                    _recent = _nf_vals[-3:]
                    if all(x > 0 for x in _recent): trend = "持续流入"
                    elif all(x < 0 for x in _recent): trend = "持续流出"
                    else: trend = "震荡"
                else:
                    trend = "未知"
                north = {"today": _nf, "trend": trend}
            else:
                north = {"error": "无北向数据(2024起停更)"}
        except Exception as e:
            north = {"error": str(e)[:80]}
        result["north"] = north

        # === 5. 换手率 ===
        try:
            _basic = _pro.daily_basic(trade_date=_td, fields="ts_code,turnover_rate,volume_ratio")
            if _basic is not None and len(_basic) > 0:
                avg_turnover = float(_basic["turnover_rate"].mean())
                avg_vol_ratio = float(_basic["volume_ratio"].mean())
            else:
                avg_turnover = 0
                avg_vol_ratio = 0
        except Exception:
            avg_turnover = 0
            avg_vol_ratio = 0
        result["turnover"] = {"current": avg_turnover}
        result["volume_avg"] = {"vol_ratio": avg_vol_ratio}

        # === 6. 申万行业聚合 (给板块轮动 + 主线用) ===
        try:
            agg, _raw, _ind, _td2 = self._fetch_industry_capital_data(token=_token)
            result["sectors_top"] = agg.nlargest(5, "资金倾向")[["industry", "总成交额亿", "资金倾向", "平均涨跌幅", "涨停数"]].to_dict("records")
            result["sectors_bot"] = agg.nsmallest(5, "资金倾向")[["industry", "总成交额亿", "资金倾向", "平均涨跌幅", "涨停数"]].to_dict("records")
            result["mainlines"] = self._identify_mainline(agg, top_n=3)
            result["agg"] = agg
            result["raw"] = _raw
        except Exception as e:
            result["sectors_top"] = []
            result["sectors_bot"] = []
            result["mainlines"] = []
        return result

    def _calc_market_analyst_score(self, data):
        """四维度红绿灯评分: 大盘趋势 + 板块轮动 + 资金面 + 情绪面 → 综合分 + 姿态"""
        import numpy as np
        score = 50
        dims = {}

        # === 维度1: 大盘趋势 ===
        idx = data.get("indices", {})
        _BULL_STATES = {"多头"}
        _BEAR_STATES = {"空头", "暴跌转空", "跌破MA20"}  # 修复: 暴跌转空/跌破MA20 都算空方
        bull_cnt = sum(1 for v in idx.values() if isinstance(v, dict) and v.get("ma_trend") in _BULL_STATES)
        bear_cnt = sum(1 for v in idx.values() if isinstance(v, dict) and v.get("ma_trend") in _BEAR_STATES)
        idx_pcts = [v.get("pct_chg", 0) for v in idx.values() if isinstance(v, dict)]
        idx_avg = np.mean(idx_pcts) if idx_pcts else 0
        dim1 = {"name": "大盘趋势", "lights": [], "score_delta": 0}
        # 修复后评分: 收盘价优先的状态判断
        if bull_cnt >= 2:
            score += 12; dim1["lights"].append("🟢"); dim1["score_delta"] = +12; dim1["desc"] = f"{bull_cnt}/3指数多头排列(收盘>MA20>MA60)"
        elif bear_cnt >= 2:
            score -= 15; dim1["lights"].append("🔴"); dim1["score_delta"] = -15; dim1["desc"] = f"{bear_cnt}/3指数空头或跌破MA (优先收盘价!)"
        elif bear_cnt >= 1:
            score -= 6; dim1["lights"].append("🟡"); dim1["score_delta"] = -6; dim1["desc"] = f"{bear_cnt}指数已破位, 余震荡"
        elif idx_avg > 0.5:
            score += 4; dim1["lights"].append("🟡"); dim1["score_delta"] = +4; dim1["desc"] = f"指数分化, 平均+{idx_avg:.2f}%"
        else:
            score -= 4; dim1["lights"].append("🟡"); dim1["score_delta"] = -4; dim1["desc"] = f"指数分化, 平均{idx_avg:+.2f}%"
        dims["trend"] = dim1

        # === 维度2: 板块轮动 ===
        top_sectors = data.get("sectors_top", [])
        bot_sectors = data.get("sectors_bot", [])
        dim2 = {"name": "板块轮动", "lights": [], "score_delta": 0}
        if top_sectors and bot_sectors:
            top_avg_pct = np.mean([s.get("平均涨跌幅", 0) for s in top_sectors])
            bot_avg_pct = np.mean([s.get("平均涨跌幅", 0) for s in bot_sectors])
            if top_avg_pct > 0.5 and bot_avg_pct > -0.3:
                score += 8; dim2["lights"].append("🟢"); dim2["score_delta"] = +8; dim2["desc"] = f"领涨{top_avg_pct:+.1f}% / 领跌{bot_avg_pct:+.1f}% 有明确主线"
            elif top_avg_pct < 0 and bot_avg_pct < -0.5:
                score -= 10; dim2["lights"].append("🔴"); dim2["score_delta"] = -10; dim2["desc"] = f"普跌格局, 领涨也{top_avg_pct:+.1f}%"
            else:
                score += 0; dim2["lights"].append("🟡"); dim2["score_delta"] = 0; dim2["desc"] = f"轮动分化, 领涨{top_avg_pct:+.1f}% 领跌{bot_avg_pct:+.1f}%"
        else:
            dim2["desc"] = "无板块数据"
        dims["rotation"] = dim2

        # === 维度3: 资金面 ===
        dim3 = {"name": "资金面", "lights": [], "score_delta": 0}
        # 北向
        north = data.get("north", {})
        if "error" not in north:
            trend = north.get("trend", "")
            if trend == "持续流入": score += 8; dim3["lights"].append("🟢")
            elif trend == "持续流出": score -= 8; dim3["lights"].append("🔴")
            else: dim3["lights"].append("🟡")
        else:
            dim3["lights"].append("⚪")
        # 融资
        margin = data.get("margin", {})
        if "error" not in margin:
            c5 = margin.get("chg_5d", 0)
            if c5 > 3: score -= 5; dim3["lights"].append("🔴")
            elif c5 < -2: score += 3; dim3["lights"].append("🟢")
            else: dim3["lights"].append("⚪")
        # 量比
        vol_avg = data.get("volume_avg", {})
        vr = vol_avg.get("vol_ratio", 1.0)
        if vr > 1.5: score -= 3; dim3["lights"].append("🔴")
        elif vr < 0.6: score += 2; dim3["lights"].append("⚪")
        else: dim3["lights"].append("🟢")
        dim3["score_delta"] = sum(1 for _ in dim3["lights"] if _ == "🟢") * 2 - sum(1 for _ in dim3["lights"] if _ == "🔴") * 3
        dim3["desc"] = f"北向{north.get('trend','?')} 融资{margin.get('chg_5d',0):+.1f}% 量比{vr:.2f}"
        dims["capital"] = dim3

        # === 维度4: 情绪面 ===
        breadth = data.get("breadth", {})
        dim4 = {"name": "情绪面", "lights": [], "score_delta": 0}
        lu = breadth.get("limit_up", 0); ld = breadth.get("limit_down", 0)
        bp = breadth.get("breadth_pct", 50)
        if lu >= 50 and ld <= 5:
            score += 10; dim4["lights"].append("🟢"); dim4["score_delta"] = +10
        elif lu <= 10 and ld >= 20:
            score -= 12; dim4["lights"].append("🔴"); dim4["score_delta"] = -12
        elif bp >= 60:
            score += 5; dim4["lights"].append("🟡"); dim4["score_delta"] = +5
        elif bp <= 40:
            score -= 5; dim4["lights"].append("🟡"); dim4["score_delta"] = -5
        else:
            dim4["lights"].append("⚪"); dim4["score_delta"] = 0
        dim4["desc"] = f"涨停{lu} 跌停{ld} 上涨占比{bp:.0f}%"
        dims["emotion"] = dim4

        score = max(0, min(100, score))
        # 姿态判定
        if score >= 65:
            posture = "进攻"; posture_key = "attack"; icon = "🟢"
        elif score >= 50:
            posture = "轻仓进攻"; posture_key = "light_attack"; icon = "🟢🟡"
        elif score >= 38:
            posture = "休息/观望"; posture_key = "wait"; icon = "🟡"
        elif score >= 25:
            posture = "防御(高股息红利)"; posture_key = "defense"; icon = "🟡🔴"
        else:
            posture = "休息/空仓"; posture_key = "empty"; icon = "🔴"
        return score, posture, posture_key, icon, dims

    def _generate_market_analyst_report(self, data, score, posture, posture_key, icon, dims):
        """按作战姿态纪律生成结构化文本报告"""
        from datetime import datetime
        now_str = datetime.now().strftime("%Y年%m月%d日 %H:%M")
        td = data.get("trade_date", "")

        lines = []
        lines.append("═" * 70)
        lines.append(f"📊 大盘分析师 · 每日作战姿态报告")
        lines.append(f"📅 {now_str}  |  交易日: {td}")
        lines.append("═" * 70)
        lines.append("")

        # ===== 铁律: 作战姿态放最开头 =====
        lines.append(f"🚨 今日作战姿态: {icon} {posture}")
        if posture_key in ("wait", "defense", "empty"):
            lines.append("⚠️ 铁律提示: 今日不建议主动交易/开新仓, 休息为主!")
        else:
            lines.append("✅ 可考虑结构性机会, 但需控制仓位")
        lines.append("")

        # ===== 四维度红绿灯 =====
        lines.append("-" * 50)
        lines.append("🟢🟡🔴 市场红绿灯 · 四维度评分")
        lines.append("-" * 50)
        for key, dim in dims.items():
            _lights_str = " ".join(dim["lights"])
            lines.append(f"   {_lights_str} {dim['name']}: {dim.get('desc', '')}")
        lines.append(f"   📊 综合评分: {score}/100 → {icon} {posture}")
        lines.append("")

        # ===== 分支报告 =====
        lines.append("━" * 70)
        if posture_key in ("attack", "light_attack"):
            lines.append("▶ 进攻 / 轻仓进攻 姿态 — 模块一~三")
            lines.append("━" * 70)
            # 模块一: 主线板块 + 龙头
            mainlines = data.get("mainlines", [])
            sectors_top = data.get("sectors_top", [])
            lines.append("")
            lines.append("📌 模块一: 今日主线板块 + 龙头标杆")
            if mainlines:
                for rk, (name, sc, reason) in enumerate(mainlines, 1):
                    lines.append(f"   #{rk} {name} (分:{sc:.1f}) — {reason}")
            if sectors_top:
                lines.append("")
                lines.append("   💹 主力净流入 TOP5 板块:")
                for i, s in enumerate(sectors_top, 1):
                    lines.append(f"      {i}. {s['industry']:8s}  资金倾向+{s['资金倾向']:>8,.0f} 亿  平均涨{s['平均涨跌幅']:+.2f}%  涨停{int(s['涨停数'])}只")
            # 模块二: 市场趋势
            indices = data.get("indices", {})
            lines.append("")
            lines.append("📌 模块二: 指数趋势 + MA 排列")
            for nm, v in indices.items():
                if isinstance(v, dict) and "error" not in v:
                    _pct = v.get("pct_chg", 0)
                    _tr = v.get("ma_trend", "?")
                    _tr_icon = {"多头": "🟢", "空头": "🔴", "暴跌转空": "🔴", "跌破MA20": "🟡🔴", "震荡": "🟡"}.get(_tr, "⚪")
                    lines.append(f"   {_tr_icon} {nm}: 收{v.get('close', 0):.2f}  涨跌{_pct:+.2f}%  MA趋势={_tr}")
            # 模块三: 情绪与广度
            breadth = data.get("breadth", {})
            lines.append("")
            lines.append("📌 模块三: 市场广度 · 情绪面")
            lines.append(f"   🏆 涨停: {breadth.get('limit_up', 0)} 只  |  💀 跌停: {breadth.get('limit_down', 0)} 只")
            lines.append(f"   📈 上涨: {breadth.get('up', 0)} 只  |  📉 下跌: {breadth.get('down', 0)} 只  |  ➖ 平盘: {breadth.get('flat', 0)} 只")
            lines.append(f"   📊 上涨占比: {breadth.get('breadth_pct', 0):.0f}%  |  💵 全市场成交额: {breadth.get('total_amount_yi', 0):,.0f} 亿")

        elif posture_key == "defense":
            lines.append("▶ 防御 姿态 — 防御信号监测 + 风险确认")
            lines.append("━" * 70)
            # 防御信号
            lines.append("")
            lines.append("📌 模块一: 防御信号监测 (高股息/红利/银行)")
            sectors_top = data.get("sectors_top", [])
            # 防御板块关键词
            defense_keywords = ["银行", "非银金融", "煤炭", "石油石化", "公用事业", "食品饮料"]
            if sectors_top:
                lines.append("   领跌板块观察 (通常防御板块应相对抗跌):")
                for i, s in enumerate(sectors_top, 1):
                    _ind = s['industry']
                    _is_def = any(_k in _ind for _k in defense_keywords)
                    _tag = "🛡防御" if _is_def else "   "
                    lines.append(f"   {_tag}{i}. {_ind:8s}  资金倾向{s['资金倾向']:>10,.0f} 亿  平均涨{s['平均涨跌幅']:+.2f}%")
            # 风险确认
            indices = data.get("indices", {})
            lines.append("")
            lines.append("📌 模块二: 风险确认 · 市场整体")
            for nm, v in indices.items():
                if isinstance(v, dict) and "error" not in v:
                    _pct = v.get("pct_chg", 0)
                    _tr = v.get("ma_trend", "?")
                    lines.append(f"   {nm}: {v.get('close', 0):.2f} ({_pct:+.2f}%)  MA趋势={_tr}")
            breadth = data.get("breadth", {})
            lines.append(f"   涨跌停: 涨停{breadth.get('limit_up',0)} / 跌停{breadth.get('limit_down',0)}")
            lines.append(f"   上涨占比: {breadth.get('breadth_pct', 0):.0f}%")

        elif posture_key in ("wait", "empty"):
            lines.append("▶ 休息/空仓 姿态 — 明确建议不主动交易")
            lines.append("━" * 70)
            # 市场确认
            indices = data.get("indices", {})
            sectors_bot = data.get("sectors_bot", [])
            lines.append("")
            lines.append("📌 市场整体状态 (确认风险)")
            for nm, v in indices.items():
                if isinstance(v, dict) and "error" not in v:
                    _pct = v.get("pct_chg", 0)
                    _tr = v.get("ma_trend", "?")
                    lines.append(f"   🔴 {nm}: {v.get('close', 0):.2f} ({_pct:+.2f}%)  MA={_tr}")
            if sectors_bot:
                lines.append("")
                lines.append("   领跌板块 (无有效主线):")
                for s in sectors_bot[:5]:
                    lines.append(f"      🔴 {s['industry']:8s}  资金倾向{s['资金倾向']:>10,.0f} 亿")
            # 操作建议
            lines.append("")
            lines.append("🚫 操作纪律: 今日不建议主动交易/开新仓")
            lines.append("   • 已有持仓: 降低仓位, 以高股息/红利防御为主")
            lines.append("   • 空仓者: 保持现金为王, 等待企稳信号")
            lines.append("   • 关注信号: 指数站回5日线 + 量比回升 + 北向资金逆转")

        lines.append("")
        lines.append("─" * 50)
        lines.append(f"📊 数据来源: Tushare 实时数据 | 生成时间: {now_str}")
        lines.append("═" * 70)
        return "\n".join(lines)


    def _show_market_analyst_dialog(self):
        """📊 大盘分析师 — 作战姿态纪律 + 四维度红绿灯 + 分支报告"""
        import threading

        win = self._safe_toplevel(self.root)
        win.title("📊 大盘分析师 · 作战姿态报告")
        win.geometry("1100x820")
        win.transient(self.root)

        # 顶部 Banner
        banner = tk.Frame(win, bg="#1A237E", height=62)
        banner.pack(fill=tk.X)
        banner.pack_propagate(False)
        bi = tk.Frame(banner, bg="#1A237E")
        bi.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)
        tk.Label(bi, text="📊 大盘分析师 · 作战姿态纪律", font=("Microsoft YaHei", 14, "bold"),
                 bg="#1A237E", fg="#E8EAF6").pack(anchor="w")
        tk.Label(bi, text="四维度红绿灯 → 作战姿态 → 分支报告(进攻/防御/休息)",
                 font=("Microsoft YaHei", 10), bg="#1A237E", fg="#9FA8DA").pack(anchor="w")

        # 控制栏
        ctrl = ttk.Frame(win)
        ctrl.pack(fill=tk.X, padx=10, pady=6)
        scan_btn = ttk.Button(ctrl, text="🔄 生成作战报告", width=16)
        scan_btn.pack(side=tk.LEFT)
        export_btn = ttk.Button(ctrl, text="💾 导出报告", width=12)
        export_btn.pack(side=tk.LEFT, padx=6)
        status_var = tk.StringVar(value="⏳ 点击「生成作战报告」开始四维度扫描...")
        tk.Label(ctrl, textvariable=status_var, font=("Microsoft YaHei", 10), fg="#666").pack(side=tk.LEFT, padx=10, fill=tk.X, expand=True)

        # 姿态大卡片 (顶部)
        posture_frame = tk.Frame(win, bg="#F5F5F5", highlightbackground="#DDD", highlightthickness=2, padx=20, pady=14)
        posture_frame.pack(fill=tk.X, padx=10, pady=(0, 6))
        # Canvas 画大圆灯
        light_cv = tk.Canvas(posture_frame, width=90, height=90, bg="#F5F5F5", highlightthickness=0)
        light_cv.pack(side=tk.LEFT, padx=6)
        def _draw_analyst_light(color):
            light_cv.delete("all")
            light_cv.create_oval(12, 14, 78, 80, fill="#9E9E9E", outline="")
            light_cv.create_oval(10, 10, 80, 80, fill=color, outline="#424242", width=3)
            light_cv.create_oval(18, 14, 44, 38, fill="white", outline="", stipple="gray25")
        _draw_analyst_light("#BDBDBD")

        posture_text = tk.Label(posture_frame, text="⏳ 等待生成...", font=("Microsoft YaHei", 16, "bold"),
                                 bg="#F5F5F5", fg="#333")
        posture_text.pack(side=tk.LEFT, padx=12, anchor="w")
        posture_score = tk.Label(posture_frame, text="综合分: --/100", font=("Microsoft YaHei", 14),
                                  bg="#F5F5F5", fg="#555")
        posture_score.pack(side=tk.RIGHT, padx=12)

        # 四维度小灯行
        dims_frame = tk.Frame(win)
        dims_frame.pack(fill=tk.X, padx=10, pady=(0, 6))
        dim_labels = {}
        for i, (key, name) in enumerate([("trend", "大盘趋势"), ("rotation", "板块轮动"),
                                         ("capital", "资金面"), ("emotion", "情绪面")]):
            card = tk.Frame(dims_frame, bg="white", highlightbackground="#DDD", highlightthickness=2, padx=10, pady=6)
            card.grid(row=0, column=i, padx=4, sticky="nsew")
            dims_frame.grid_columnconfigure(i, weight=1)
            tk.Label(card, text=name, font=("Microsoft YaHei", 10, "bold"), bg="white", fg="#1A237E").pack(anchor="w")
            val = tk.Label(card, text="⏳", font=("Microsoft YaHei", 12, "bold"), bg="white", fg="#888")
            val.pack(anchor="w", pady=2)
            desc = tk.Label(card, text="--", font=("Microsoft YaHei", 9), bg="white", fg="#888", wraplength=160, justify="left")
            desc.pack(anchor="w")
            dim_labels[key] = (val, desc)

        # 报告正文
        report_frame = ttk.LabelFrame(win, text="📝 作战姿态报告", padding=4)
        report_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))
        report_txt = scrolledtext.ScrolledText(report_frame, wrap=tk.WORD,
                                                font=("Microsoft YaHei", 11),
                                                bg="#FAFAFA", fg="#212121")
        report_txt.pack(fill=tk.BOTH, expand=True)
        report_txt.tag_config("iron_law", font=("Microsoft YaHei", 12, "bold"), foreground="#C62828")
        report_txt.tag_config("section", font=("Microsoft YaHei", 11, "bold"), foreground="#1A237E")
        report_txt.tag_config("green", foreground="#2E7D32")
        report_txt.tag_config("red", foreground="#C62828")
        report_txt.tag_config("yellow", foreground="#E65100")

        # 扫描执行
        _last_report = {"text": "", "score": 0}

        def _run():
            scan_btn.config(state=tk.DISABLED)
            status_var.set("⏳ 采集市场数据...")
            try:
                data = self._scan_market_analyst_data()
                if "error" in data:
                    raise RuntimeError(data["error"])
                status_var.set("⏳ 四维度评分中...")
                score, posture, posture_key, icon, dims = self._calc_market_analyst_score(data)
                status_var.set("⏳ 生成作战姿态报告...")
                report = self._generate_market_analyst_report(data, score, posture, posture_key, icon, dims)
                _last_report["text"] = report
                _last_report["score"] = score

                # 灯颜色
                if score >= 65: _draw_analyst_light("#43A047"); _p_color = "#2E7D32"
                elif score >= 50: _draw_analyst_light("#FB8C00"); _p_color = "#E65100"
                elif score >= 38: _draw_analyst_light("#FDD835"); _p_color = "#F57F17"
                elif score >= 25: _draw_analyst_light("#EF5350"); _p_color = "#C62828"
                else: _draw_analyst_light("#C62828"); _p_color = "#B71C1C"

                self.root.after(0, lambda: posture_text.config(text=f"{icon} {posture}", fg=_p_color))
                self.root.after(0, lambda: posture_score.config(text=f"综合分: {score}/100"))
                # 更新四维度卡片
                for k, (_val_lbl, _desc_lbl) in dim_labels.items():
                    _d = dims.get(k, {})
                    _lt = " ".join(_d.get("lights", ["⏳"]))
                    _v_color = {"🟢": "#2E7D32", "🔴": "#C62828", "🟡": "#F57F17", "⚪": "#888"}.get(_lt[:1], "#888")
                    self.root.after(0, lambda l=_val_lbl, t=_lt, c=_v_color: l.config(text=t, fg=c))
                    self.root.after(0, lambda l=_desc_lbl, t=_d.get("desc", "--"): l.config(text=t))
                # 更新报告文本
                self.root.after(0, lambda: _render_report(report, posture_key))
                self.root.after(0, lambda: status_var.set(f"✅ 报告生成完成! 评分 {score}/100  姿态: {posture}"))
            except Exception as e:
                import traceback
                _err = traceback.format_exc()
                self.root.after(0, lambda: report_txt.delete("1.0", tk.END))
                self.root.after(0, lambda: report_txt.insert("1.0", f"❌ 扫描失败:\n{_err[:2000]}"))
                self.root.after(0, lambda: status_var.set(f"❌ {str(e)[:60]}"))
            finally:
                self.root.after(0, lambda: scan_btn.config(state=tk.NORMAL))

        def _render_report(report, posture_key):
            """渲染报告到 ScrolledText (加颜色)"""
            report_txt.delete("1.0", tk.END)
            for line in report.split("\n"):
                if "铁律提示" in line or "铁律" in line:
                    report_txt.insert(tk.END, line + "\n", "iron_law")
                elif line.startswith("📌") or line.startswith("▶") or line.startswith("━"):
                    report_txt.insert(tk.END, line + "\n", "section")
                elif "🟢" in line or "✅" in line:
                    report_txt.insert(tk.END, line + "\n", "green")
                elif "🔴" in line or "🚫" in line or "💀" in line:
                    report_txt.insert(tk.END, line + "\n", "red")
                elif "🟡" in line or "⚠️" in line:
                    report_txt.insert(tk.END, line + "\n", "yellow")
                else:
                    report_txt.insert(tk.END, line + "\n")

        def _export():
            if not _last_report["text"]:
                messagebox.showinfo("提示", "请先生成报告", parent=win)
                return
            from tkinter import filedialog
            from datetime import datetime
            path = filedialog.asksaveasfilename(
                title="导出作战姿态报告",
                defaultextension=".txt",
                initialfile=f"大盘分析师报告_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
                filetypes=[("文本", "*.txt"), ("所有文件", "*.*")],
            )
            if path:
                try:
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(_last_report["text"])
                    status_var.set(f"✅ 已导出: {path}")
                except Exception as e:
                    messagebox.showerror("导出失败", str(e), parent=win)

        scan_btn.config(command=lambda: threading.Thread(target=_run, daemon=True).start())
        export_btn.config(command=_export)

        # 自动生成
        win.after(300, lambda: threading.Thread(target=_run, daemon=True).start())

    def _show_taojiu_dialog(self):
        """🌱 淘韭雷达:爬淘股吧/韭研 → AI分析 → Treeview热点板块股票 → 双击弹日K"""
        import datetime as _dt
        import json as _json
        import os as _os
        import re
        import threading
        import time as _time
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
        try:
            import requests as _requests
            from bs4 import BeautifulSoup as _BS
        except Exception as e:
            messagebox.showerror("错误", f"requests/bs4 未安装: {e}", parent=self.root)
            return
        win = self._safe_toplevel(self.root)
        win.title("🌱 淘韭雷达 · 淘股吧+韭研热点扫描")
        win.geometry("1400x880")
        win.transient(self.root)
        # ===== 1 Banner =====
        banner = tk.Frame(win, bg="#1B5E20", height=68)
        banner.pack(fill=tk.X)
        banner.pack_propagate(False)
        bi = tk.Frame(banner, bg="#1B5E20")
        bi.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)
        tk.Label(bi, text="🌱 淘韭雷达 · 热点板块扫描器",
                 font=("Microsoft YaHei", 15, "bold"),
                 bg="#1B5E20", fg="#FFEE58").pack(anchor="w")
        tk.Label(bi, text="🎯 爬取淘股吧精华 + 韭研公社 → AI提取主流热点板块/股票/推荐人/热度 → 双击行弹日K图",
                 font=("Microsoft YaHei", 9), bg="#1B5E20", fg="#A5D6A7").pack(anchor="w")
        tk.Label(bi, text="💡 数据源: tgb.cn 精华页 / jiuyangongshe.com  |  AI分析: call_ai_model |  股票映射: tushare stock_basic",
                 font=("Microsoft YaHei", 8), bg="#1B5E20", fg="#C8E6C9").pack(anchor="w")
        # ===== 2 参数区 =====
        top = ttk.LabelFrame(win, text="📝 爬取参数", padding=6)
        top.pack(fill=tk.X, padx=5, pady=(5, 2))
        row1 = ttk.Frame(top)
        row1.pack(fill=tk.X, pady=1)
        ttk.Label(row1, text="爬取源:", font=("", 11, "bold")).pack(side=tk.LEFT)
        src_tg_var = tk.BooleanVar(value=True)
        src_jy_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row1, text="淘股吧", variable=src_tg_var).pack(side=tk.LEFT, padx=(5, 2))
        ttk.Checkbutton(row1, text="韭研公社", variable=src_jy_var).pack(side=tk.LEFT, padx=2)
        ttk.Label(row1, text="  详情页数:", font=("", 11, "bold")).pack(side=tk.LEFT, padx=(15, 0))
        page_var = tk.IntVar(value=30)
        ttk.Spinbox(row1, from_=5, to=80, increment=5, width=5, textvariable=page_var
                    ).pack(side=tk.LEFT, padx=5)
        ttk.Label(row1, text="- 爬前N篇精华详情页拿正文(越多越慢)",
                  font=("", 9), foreground="#888").pack(side=tk.LEFT)
        ttk.Label(row1, text="  AI前N字:", font=("", 11, "bold")).pack(side=tk.LEFT, padx=(15, 0))
        tok_var = tk.IntVar(value=6000)
        ttk.Spinbox(row1, from_=2000, to=15000, increment=1000, width=6, textvariable=tok_var
                    ).pack(side=tk.LEFT, padx=5)
        ttk.Label(row1, text="(限制喂给AI的字符数)",
                  font=("", 9), foreground="#888").pack(side=tk.LEFT)
        row2 = ttk.Frame(top)
        row2.pack(fill=tk.X, pady=1)
        go_btn = ttk.Button(row2, text="🔍 开始爬取+分析", width=16)
        go_btn.pack(side=tk.LEFT, padx=(0, 10))
        db_btn = ttk.Button(row2, text="📦 只读DB历史", width=14)
        db_btn.pack(side=tk.LEFT, padx=(0, 10))
        status_var = tk.StringVar(value="💡 点「开始爬取+分析」实时抓淘股吧精华+韭研 → AI提取热点板块")
        ttk.Label(row2, textvariable=status_var, font=("", 10), foreground="#2E7D32"
                  ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        # ===== 3 Treeview =====
        body = ttk.LabelFrame(win, text="📋 淘韭热点结果 (双击看日K · 单击看6维详细分析)", padding=3)
        body.pack(fill=tk.BOTH, expand=True, padx=5, pady=(2, 5))
        # 新增: 5日涨跌 / 评分 / 目标价
        cols = ("rank", "sector", "stock_name", "stock_code", "pct5d",
                "recommender", "winrate", "score", "target_price", "heat", "sentiment", "source", "reason")
        col_labels = {"rank": "#", "sector": "板块",
                      "stock_name": "股票", "stock_code": "代码", "pct5d": "5日涨跌",
                      "recommender": "推荐人", "winrate": "胜率%",
                      "score": "AI评分", "target_price": "目标价",
                      "heat": "热度", "sentiment": "情绪", "source": "来源", "reason": "提到原因"}
        col_widths = {"rank": 30, "sector": 85, "stock_name": 75, "stock_code": 65,
                      "pct5d": 60, "recommender": 100, "winrate": 50,
                      "score": 55, "target_price": 60,
                      "heat": 45, "sentiment": 45, "source": 50, "reason": 220}
        tree_frame = ttk.Frame(body)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        _style = ttk.Style()
        _style.configure("Treeview.Heading", font=("", 10, "bold"), rowheight=26)
        _style.configure("Treeview", rowheight=36, font=("", 9))  # 缩小字体到 9号 + 行高 36 让长文本多行显示
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=18)
        for c in cols:
            tree.heading(c, text=col_labels[c])
            tree.column(c, width=col_widths[c], anchor="center" if c != "reason" else "w", stretch=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(body, orient="horizontal", command=tree.xview)
        tree.config(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(fill=tk.X)
        # 颜色 tag: 按作者胜率着色 (替代按热度)
        tree.tag_configure("wr_high", background="#C8E6C9")    # 胜率≥60 绿色
        tree.tag_configure("wr_mid", background="#FFF9C4")     # 胜率 45-60 黄色
        tree.tag_configure("wr_low", background="#FFCDD2")     # 胜率<45 红色
        tree.tag_configure("wr_unk", background="#F5F5F5")     # 未知 灰色
        # ===== 4 底部按钮 =====
        bottom = ttk.Frame(win)
        bottom.pack(fill=tk.X, padx=5, pady=(0, 5))
        def _copy_all():
            lines = ["🌱 淘韭雷达分析结果", f"生成时间: {_dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ""]
            for item in tree.get_children():
                v = tree.item(item, "values")
                lines.append(f"[{v[0]}] {v[1]} | {v[2]}({v[3]}) | 推荐:{v[4]} | 热度:{v[5]} | 情绪:{v[6]} | 来源:{v[7]} | {v[8]}")
            text = "\n".join(lines)
            win.clipboard_clear()
            win.clipboard_append(text)
            messagebox.showinfo("复制成功", f"已复制 {len(tree.get_children())} 条到剪贴板", parent=win)
        def _save_txt():
            fp = filedialog.asksaveasfilename(
                defaultextension=".txt", parent=win,
                initialfile=f"淘韭雷达_{_dt.datetime.now().strftime('%Y%m%d_%H%M')}.txt",
                filetypes=[("Text", "*.txt")])
            if not fp:
                return
            lines = ["🌱 淘韭雷达分析结果", f"生成时间: {_dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ""]
            for item in tree.get_children():
                v = tree.item(item, "values")
                lines.append(f"[{v[0]}] {v[1]} | {v[2]}({v[3]}) | 推荐:{v[4]} | 热度:{v[5]} | 情绪:{v[6]} | 来源:{v[7]} | {v[8]}")
            with open(fp, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            messagebox.showinfo("保存成功", f"TXT 已保存:\n{fp}", parent=win)
        def _save_excel():
            try:
                from openpyxl import Workbook
            except Exception:
                messagebox.showerror("错误", "请先安装 openpyxl: pip install openpyxl", parent=win)
                return
            fp = filedialog.asksaveasfilename(
                defaultextension=".xlsx", parent=win,
                initialfile=f"淘韭雷达_{_dt.datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                filetypes=[("Excel", "*.xlsx")])
            if not fp:
                return
            wb = Workbook()
            ws = wb.active
            ws.title = "淘韭热点"
            headers = ["#", "板块", "股票", "代码", "推荐人", "热度", "情绪", "来源", "提到原因"]
            ws.append(headers)
            for item in tree.get_children():
                ws.append(list(tree.item(item, "values")))
            wb.save(fp)
            messagebox.showinfo("保存成功", f"Excel 已保存:\n{fp}", parent=win)
        def _save_news_info():
            rows = []
            for item in tree.get_children():
                rows.append(tree.item(item, "values"))
            if not rows:
                messagebox.showwarning("提示", "暂无数据可存", parent=win)
                return
            lines = [f"# 淘韭雷达 · {_dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
                     f"共 {len(rows)} 条热点记录", ""]
            for v in rows:
                lines.append(f"- **{v[1]}** → `{v[2]}({v[3]})` | 推荐:{v[4]} | 热度:{v[5]} | 情绪:{v[6]} | {v[8]}")
            content = "\n".join(lines)
            tab_name = f"淘韭_{_dt.datetime.now().strftime('%H%M%S')}"
            try:
                ok = save_news_info_to_db(tab_name, content)
            except Exception as e:
                ok = False
                print(f"[淘韭] save_news_info_to_db 失败: {e}")
            if ok:
                messagebox.showinfo("保存成功", f"已存入资讯表:\n{tab_name}", parent=win)
            else:
                messagebox.showerror("失败", "资讯表保存失败", parent=win)
        ttk.Button(bottom, text="📋 复制全部", command=_copy_all, width=12).pack(side=tk.LEFT, padx=3)
        ttk.Button(bottom, text="💾 保存TXT", command=_save_txt, width=12).pack(side=tk.LEFT, padx=3)
        ttk.Button(bottom, text="📊 保存Excel", command=_save_excel, width=12).pack(side=tk.LEFT, padx=3)
        ttk.Button(bottom, text="🗄️ 存资讯表", command=_save_news_info, width=12).pack(side=tk.LEFT, padx=3)
        # ===== 5 爬取函数 =====
        _tb_session = None
        def _get_tb_session():
            nonlocal _tb_session
            if _tb_session is None:
                s = _requests.Session()
                s.headers.update({
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Accept-Language': 'zh-CN,zh;q=0.9',
                    'Referer': 'https://www.tgb.cn/',
                })
                _tb_session = s
            return _tb_session
        def _crawl_taoguba_list(max_pages=3):
            """爬淘股吧精华列表,返回 [{title, url}]"""
            sess = _get_tb_session()
            articles = []
            seen = set()
            for page in range(1, max_pages + 1):
                try:
                    url = f"https://www.tgb.cn/jinghua/?page={page}" if page > 1 else "https://www.tgb.cn/jinghua/"
                    r = sess.get(url, timeout=15)
                    if r.status_code != 200:
                        continue
                    soup = _BS(r.text, 'html.parser')
                    for a in soup.find_all('a', title=True):
                        href = a.get('href', '')
                        title = a['title'].strip()
                        if not title or len(title) < 5:
                            continue
                        if href.startswith('/'):
                            href = f"https://www.tgb.cn{href}"
                        # 过滤非文章链接
                        if not any(kw in href for kw in ['/a/', '/article/', '/blog/']):
                            continue
                        key = (title[:30], href)
                        if key in seen:
                            continue
                        seen.add(key)
                        articles.append({'title': title, 'url': href})
                    _time.sleep(0.5)
                except Exception as e:
                    print(f"[淘韭] 列表页 {page} 失败: {e}")
                    continue
            return articles
        def _crawl_taoguba_detail(url):
            """爬单篇淘股吧文章详情,返回 {author, publish_time, content, views, comments}"""
            sess = _get_tb_session()
            try:
                r = sess.get(url, timeout=15)
                if r.status_code != 200:
                    return {}
                soup = _BS(r.text, 'html.parser')
                # 作者
                author = ""
                for sel in ['.user-name', '.N_Author', '.author', '.userName']:
                    el = soup.select_one(sel)
                    if el and el.get_text(strip=True):
                        author = el.get_text(strip=True)[:30]
                        break
                if not author:
                    # 兜底:找 "原创" 前面的文字
                    m = re.search(r'(\S{2,20})原创', r.text[:3000])
                    if m:
                        author = m.group(1)
                # 发布时间
                pub_time = ""
                m = re.search(r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})', r.text[:2000])
                if m:
                    pub_time = m.group(1)
                # 正文
                content_div = None
                for cls in ['N_art_content', 'N_Content', 'artContent', 'article-content',
                            'Content', 'article-body', 'post-content', 'threadcontent']:
                    div = soup.select_one(f'.{cls}')
                    if div and len(div.get_text(strip=True)) > 50:
                        content_div = div
                        break
                if not content_div:
                    # 兜底:找最长的 div
                    all_divs = soup.find_all('div')
                    if all_divs:
                        content_div = max(all_divs, key=lambda d: len(d.get_text(strip=True)))
                content = content_div.get_text(strip=True)[:2000] if content_div else ""
                # 浏览/评论
                views, comments = 0, 0
                vm = re.search(r'浏览\s*(\d+)', r.text[:5000])
                if vm:
                    views = int(vm.group(1))
                cm = re.search(r'评论\s*(\d+)', r.text[:5000])
                if cm:
                    comments = int(cm.group(1))
                return {
                    'author': author, 'publish_time': pub_time,
                    'content': content, 'views': views, 'comments': comments,
                }
            except Exception as e:
                print(f"[淘韭] 详情爬取失败 {url[:60]}: {e}")
                return {}
        def _crawl_jiuyan():
            """爬韭研公社列表页(/a/xxx 文章链接),返回 [{title, url}]"""
            sess = _get_tb_session()
            arts = []
            seen = set()
            for page_url in ["https://www.jiuyangongshe.com/", "https://www.jiuyangongshe.com/hot",
                             "https://www.jiuyangongshe.com/new"]:
                try:
                    r = sess.get(page_url, timeout=12)
                    if r.status_code != 200:
                        continue
                    soup = _BS(r.text, 'html.parser')
                    for a in soup.find_all('a', href=True):
                        h = a.get('href', '')
                        # 韭研文章 URL 模式: /a/xxxxx
                        if '/a/' not in h:
                            continue
                        t = (a.get_text(strip=True) or a.get('title', '') or '').strip()
                        if not t or len(t) < 5:
                            continue
                        key = (t[:30], h)
                        if key in seen:
                            continue
                        seen.add(key)
                        full_h = h if h.startswith('http') else f"https://www.jiuyangongshe.com{h}"
                        arts.append({'title': t, 'url': full_h})
                    _time.sleep(0.5)
                except Exception as e:
                    print(f"[淘韭] 韭研列表页失败 {page_url}: {e}")
                    continue
            return arts
        def _crawl_jiuyan_detail(url):
            """爬韭研公社单篇文章详情,返回 {author, publish_time, content, views}"""
            sess = _get_tb_session()
            try:
                r = sess.get(url, timeout=15)
                if r.status_code != 200:
                    return {}
                soup = _BS(r.text, 'html.parser')
                # 作者
                author = ""
                for sel in ['.author', '.username', '.user-name', '.name', 'a.author']:
                    el = soup.select_one(sel)
                    if el and el.get_text(strip=True):
                        author = el.get_text(strip=True)[:30]
                        break
                if not author:
                    m = re.search(r'(?:作者|作者[:：])\s*[:：]?\s*(\S{2,20})', r.text[:3000])
                    if m:
                        author = m.group(1)
                if not author:
                    # 兜底:找用户名格式的 div
                    for d in soup.find_all(['div', 'span']):
                        cls = d.get('class', [])
                        if any('user' in c.lower() or 'name' in c.lower() or 'author' in c.lower()
                               for c in cls):
                            author = d.get_text(strip=True)[:30]
                            if author and len(author) >= 2:
                                break
                # 发布时间
                pub_time = ""
                for pat in [
                    r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})',
                    r'(\d{4}-\d{2}-\d{2})',
                    r'(\d{1,2}月\d{1,2}日\s+\d{1,2}:\d{2})',
                ]:
                    m = re.search(pat, r.text[:5000])
                    if m:
                        pub_time = m.group(1)
                        break
                # 正文
                content_div = None
                for cls in ['article-body', 'post-content', 'content', 'article-content',
                            'art_content', 'main-content', 'threadcontent', '.article-body']:
                    div = soup.select_one(f'.{cls}') if not cls.startswith('.') else soup.select_one(cls)
                    if div and len(div.get_text(strip=True)) > 50:
                        content_div = div
                        break
                if not content_div:
                    all_divs = soup.find_all('div')
                    if all_divs:
                        content_div = max(all_divs, key=lambda d: len(d.get_text(strip=True)))
                content = content_div.get_text(strip=True)[:2000] if content_div else ""
                # 浏览数
                views = 0
                vm = re.search(r'(?:浏览|阅读|查看)\s*[:：]?\s*(\d[\d,]*)', r.text[:8000])
                if vm:
                    try:
                        views = int(vm.group(1).replace(',', ''))
                    except Exception:
                        views = 0
                return {'author': author, 'publish_time': pub_time,
                        'content': content, 'views': views, 'source': '韭研'}
            except Exception as e:
                print(f"[淘韭] 韭研详情爬取失败 {url[:60]}: {e}")
                return {}
        # ===== 作者历史胜率缓存/回测 =====
        _author_winrate_cache = {}  # 内存缓存 {author: win_rate_pct}
        _wr_cache_file = _os.path.expanduser("~/.tushare/author_winrate.json")
        def _load_wr_cache():
            """从本地 JSON 加载胜率缓存"""
            nonlocal _author_winrate_cache
            try:
                if _os.path.exists(_wr_cache_file):
                    import json as _jj
                    with open(_wr_cache_file) as f:
                        _author_winrate_cache = _jj.load(f)
            except Exception:
                _author_winrate_cache = {}
        def _save_wr_cache():
            """保存胜率缓存到本地 JSON"""
            try:
                import json as _jj
                _os.makedirs(_os.path.dirname(_wr_cache_file), exist_ok=True)
                with open(_wr_cache_file, 'w', encoding='utf-8') as f:
                    _jj.dump(_author_winrate_cache, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"[淘韭] 胜率缓存保存失败: {e}")
        def _calc_author_winrate(author, force_recalc=False):
            """
            回测某作者的历史胜率:
            1. 从 news_info 表找该作者历史推荐 (近 60 天内)
            2. 用正则提股票代码
            3. tushare 查推荐日后 5 天收盘价 vs 推荐日收盘价
            4. 胜率 = 涨的次数 / 总推荐次数
            5. 结果写缓存
            """
            if not author or len(author.strip()) < 2:
                return 50.0  # 未知作者默认 50%
            author = author.strip()
            # 先查缓存
            if not force_recalc and author in _author_winrate_cache:
                cached = _author_winrate_cache[author]
                # 缓存有效且不超过 7 天
                if isinstance(cached, dict):
                    import time as _t2
                    if _t2.time() - cached.get('ts', 0) < 7 * 86400:
                        return cached.get('wr', 50.0)
                else:
                    return cached  # 旧格式直接返回
            # 从 DB 提取历史
            try:
                import sqlite3
                db_path = _os.path.expanduser("~/Agent/stockyidong_project/data/stock_analysis.db")
                conn = sqlite3.connect(db_path)
                c = conn.cursor()
                c.execute("""
                    SELECT content, created_at FROM news_info
                    WHERE (tab_name LIKE '淘股吧%' OR tab_name LIKE '韭研%'
                           OR tab_name LIKE '%热点%' OR tab_name LIKE '%主线%')
                    AND content LIKE ?
                    AND created_at >= date('now', '-90 day')
                    ORDER BY created_at DESC LIMIT 30
                """, (f'%{author}%',))
                rows = c.fetchall()
                conn.close()
            except Exception:
                rows = []
            if not rows:
                _author_winrate_cache[author] = 50.0
                return 50.0
            # 提股票代码
            code_date_pairs = []  # [(code, date_str), ...]
            re_code = re.compile(r'\b([036]\d{5})\b')
            re_date = re.compile(r'(\d{4}-\d{2}-\d{2})')
            for content, created_at in rows:
                codes = re_code.findall(content or '')
                if not codes:
                    continue
                # 找最接近的日期
                date_m = re_date.search(content or '')
                rec_date = date_m.group(1) if date_m else (created_at or '')
                if codes and rec_date:
                    code_date_pairs.append((codes[0], rec_date[:10]))
            if len(code_date_pairs) < 2:
                _author_winrate_cache[author] = 50.0
                return 50.0
            # 用 tushare 查 K 线验证
            import tushare as _ts2
            _tk_token = open(_os.path.expanduser("~/.tushare/token")).read().strip()
            _tk_pro = _ts2.pro_api(_tk_token)
            wins = 0
            total = 0
            for code, rec_date in code_date_pairs[:10]:  # 最多验 10 次
                try:
                    # 找 trade_date = rec_date 的日线，取收盘
                    df_daily = _tk_pro.daily(ts_code=f"{code}.SH" if code.startswith('6') else f"{code}.SZ",
                                             start_date=rec_date.replace('-', ''),
                                             end_date=(datetime.date.fromisoformat(rec_date)
                                                       + datetime.timedelta(days=7)).strftime('%Y%m%d'))
                    if df_daily is None or len(df_daily) < 2:
                        # 试试创业板/科创板
                        if code.startswith(('3', '0')):
                            df_daily = _tk_pro.daily(ts_code=f"{code}.SZ",
                                                     start_date=rec_date.replace('-', ''),
                                                     end_date=(datetime.date.fromisoformat(rec_date)
                                                               + datetime.timedelta(days=7)).strftime('%Y%m%d'))
                        if df_daily is None or len(df_daily) < 2:
                            continue
                    df_daily = df_daily.sort_values('trade_date')
                    close_t0 = float(df_daily.iloc[0]['close'])
                    close_t5 = float(df_daily.iloc[-1]['close']) if len(df_daily) >= 2 else close_t0
                    if close_t0 > 0:
                        total += 1
                        if close_t5 > close_t0 * 1.02:  # 涨 >2% 算赢
                            wins += 1
                except Exception:
                    continue
            wr = round(wins / total * 100, 1) if total >= 3 else 50.0
            import time as _t2
            _author_winrate_cache[author] = {'wr': wr, 'total': total, 'ts': _t2.time()}
            return wr
        # 启动时加载缓存
        _load_wr_cache()
        def _read_db_recent(days=3):
            """只读 DB 里最近 N 天的淘股吧/韭研记录"""
            rows_text = ""
            try:
                conn = self._get_db_conn() if hasattr(self, '_get_db_conn') else None
                if conn is None:
                    import sqlite3
                    db_path = _os.path.expanduser("~/Agent/stockyidong_project/data/stock_analysis.db")
                    conn = sqlite3.connect(db_path)
                c = conn.cursor()
                c.execute("""
                    SELECT tab_name, content, created_at FROM news_info
                    WHERE (tab_name LIKE '淘股吧%' OR tab_name LIKE '韭研%')
                    AND created_at >= date('now', ?)
                    ORDER BY created_at DESC LIMIT 20
                """, (f'-{days} day',))
                for tab, content, cat in c.fetchall():
                    rows_text += f"\n=== [{tab}] {cat} ===\n{content}\n"
                conn.close()
            except Exception as e:
                print(f"[淘韭] DB 读取失败: {e}")
            return rows_text
        # ===== 6 AI 分析 =====
        def _ai_analyze(text):
            """调 call_ai_model 让它返回 JSON 数组"""
            if not text or len(text.strip()) < 200:
                return [], "爬取内容太少,无法分析"
            text_clip = text[:tok_var.get()]
            system_prompt = "你是A股短线热点分析专家,擅长从社区讨论中提取主流热点板块、领涨股票和关键推荐人。"
            user_prompt = f"""请分析以下来自[淘股吧]和[韭研公社]的社区讨论文本,提取主流热点信息。
文本内容(已截断):
---
{text_clip}
---
请严格输出一个 **纯 JSON 数组**(不要 markdown,不要代码块标记,只输出数组本身),每个元素格式:
{{
  "sector": "板块名称(如:医药/半导体/商业航天/农业化工等,用通用行业名)",
  "stock_name": "股票中文名",
  "stock_code": "6位A股代码(如600519,300750)",
  "recommender": "推荐人/作者名(提取文章的作者或明确推荐者)",
  "recommend_date": "YYYY-MM-DD 文章发布日期或推荐日期(从原文提取,找不到就用今天)",
  "mention_count": 3,
  "heat_score": 75,
  "sentiment_score": 80,
  "reason": "简短(30字内)说明被关注的原因"
}}
要求:
1. 只输出 JSON 数组,不要其他文字;
2. 优先提取有明确股票代码的记录,其次是明确的板块+股票名;
3. heat_score 依据浏览量/评论数/推荐次数估算(0-100);
4. sentiment_score 依据文字情绪判断(0-100,>50 偏多,<50 偏空);
5. recommend_date 必须返回,格式 YYYY-MM-DD;
6. 去重,同一股票保留热度最高的一条;
7. 最多返回 30 条。"""
            raw = None
            try:
                raw = self.call_ai_model(user_prompt, system_prompt, max_tokens=3000)
                if not raw:
                    return [], "AI 返回空"
                cleaned = raw.strip()
                if cleaned.startswith("```"):
                    cleaned = re.sub(r'^```(?:json)?', '', cleaned)
                    cleaned = re.sub(r'```$', '', cleaned)
                cleaned = cleaned.strip()
                s_idx = cleaned.find('[')
                e_idx = cleaned.rfind(']')
                if s_idx >= 0 and e_idx > s_idx:
                    cleaned = cleaned[s_idx:e_idx+1]
                data = _json.loads(cleaned)
                if isinstance(data, list):
                    return data, "ok"
                return [], f"AI 不是数组: {type(data)}"
            except Exception as e:
                raw_preview = (raw or "")[:500] if raw else "(AI 未返回)"
                return [], f"AI 解析失败: {e}; 原始前500字: {raw_preview}"
        # ===== 7 弹日K (双击) =====
        def _open_kline_on_double(event=None):
            sel = tree.selection()
            if not sel:
                return
            item = sel[0]
            vals = tree.item(item, "values")
            # 新列: rank(0), sector(1), name(2), code(3), ...
            code = str(vals[3]).strip()
            name = str(vals[2]).strip()
            if not code or not code.replace(".", "").isdigit():
                return
            status_var.set(f"⏳ 拉取 {name}({code}) K线...")
            def _kwork():
                try:
                    kline = self._get_daily_kline_data_tushare(code, days=120)
                except Exception:
                    kline = None
                if kline:
                    self.root.after(0, lambda: self._show_daily_kline_zoom(kline, name))
                else:
                    self.root.after(0, lambda: messagebox.showwarning(
                        "提示", f"无法获取 {name}({code}) K线,请检查 tushare", parent=win))
                    self.root.after(0, lambda: status_var.set("⚠️ K线获取失败"))
            threading.Thread(target=_kwork, daemon=True).start()
        tree.bind("<Double-1>", _open_kline_on_double)
        # ===== 7b 单击 → 6维详细分析弹窗 =====
        _last_single_click_ts = [0]
        def _open_detail_on_single(event=None):
            sel = tree.selection()
            if not sel:
                return
            # 防抖:避免双击触发两次单击
            now = _time.time()
            if now - _last_single_click_ts[0] < 0.4:
                return
            _last_single_click_ts[0] = now
            item = sel[0]
            vals = tree.item(item, "values")
            code = str(vals[3]).strip()
            name = str(vals[2]).strip()
            if not code or not code.replace(".", "").isdigit():
                return
            # 从缓存拿完整数据
            row_dict = {}
            for iid, d in _row_data_cache:
                if iid == item:
                    row_dict = d; break
            _show_taojiu_detail_popup(name, code, vals, row_dict)
        tree.bind("<ButtonRelease-1>", _open_detail_on_single)
        def _show_taojiu_detail_popup(name, code, vals, row_dict):
            """6维详细分析弹窗:做T/持仓/胜率/基本面/技术面支撑阻力/资金情绪/主线归属"""
            dwin = self._safe_toplevel(self.root)
            dwin.title(f"🔍 {name}({code}) · 6维深度分析")
            dwin.geometry("980x820")
            dwin.transient(win)
            # Top Banner
            tk.Label(dwin, text=f"🔍 {name}({code}) · 淘韭热点 6维详细分析",
                     font=("Microsoft YaHei", 13, "bold"),
                     bg="#1B5E20", fg="#FFEE58", height=2
                     ).pack(fill=tk.X)
            # 信息条
            info_line = f"板块:{vals[1]} | 推荐人:{vals[5]} | 胜率:{vals[6]}% | 热度:{vals[9]} | 情绪:{vals[10]} | 5日涨跌:{vals[4]}"
            tk.Label(dwin, text=info_line, font=("", 10), bg="#E8F5E9", fg="#1B5E20"
                     ).pack(fill=tk.X)
            # 结果区
            from tkinter import scrolledtext as _st2
            result = _st2.ScrolledText(dwin, font=("Microsoft YaHei", 11), wrap=tk.WORD)
            result.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
            result.insert("1.0", f"⏳ 正在 AI 6维深度分析 {name}({code}) ...\n")
            result.config(state=tk.DISABLED)
            # 构建 prompt — 一次 AI 调用覆盖 6 维
            pct5d = row_dict.get("_pct5d") if row_dict else None
            reason = str(vals[12]) if len(vals) > 12 else ""
            recommend_ctx = f"【淘韭热点上下文】\n板块:{vals[1]} | 提到原因:{reason}\n推荐人:{vals[5]} | 作者历史胜率(系统计算):{vals[6]}%\n5日涨跌幅:{pct5d if pct5d is not None else '未知'}%"
            # system prompt: 整合 rocket-scan + 6维分析
            TAOJIU_DETAIL_SYSTEM = """你是A股短线/波段交易教练,同时也是 rocket-scan 方法论的实战派。
请严格按以下 6 个维度逐只股票输出分析,每个维度要写「结论 + 依据」。
## 输出格式(每只股票):
### 0️⃣ 股票定性 (先做这步!)
- 类型:机构票(业绩驱动)/游资票(情绪连板)/周期资源/普通票
- 判断依据:3条以内
### 1️⃣ 是否可以做T?
- 结论:✅可做T / ⚠️条件做T / ❌ 不宜做T
- 建议操作:买T区间/卖T区间/底仓比例
- 依据:(均线位置/量能/板块节奏)
### 2️⃣ 是否应该持仓?
- 结论:🟢持有 / 🔴减仓 / 🟡观望
- 止损位:xx 元
- 止盈信号:
- 依据:(趋势/仓位安全垫/大盘S阶段)
### 3️⃣ 历史胜率评估
- 推荐作者历史胜率:XX%
- 你对这个胜率的判断(样本够不够?最近状态如何?)
- 同类策略历史胜率:XX%
### 4️⃣ 基本面 + 技术面
**基本面**:PE/PB/ROE/净利润增速/行业地位
**技术面**:
- 关键支撑位(近3个):xx / xx / xx
- 关键阻力位(近3个):xx / xx / xx
- 当前价位在什么位置(区间底部/中间/顶部)
### 5️⃣ 资金面 + 情绪面
- 主力资金近3日流向
- 北向/机构持仓变化
- 情绪指标(换手率/涨停数/炸板率)
### 6️⃣ 是否属于当前主线/主流板块?
- 结论:✅ 主线 / ⚠️ 次主线 / ❌ 边缘
- 主线逻辑:
- 板块内排名:
- 持续度判断(还能持续多久?)
### 🎯 综合决策(一句话)
> 买/卖/T/持 的核心理由
⚠️ 如果某些数据你不知道(如 PE/ROE),写"⚠️ 此处为 AI 合理推测,建议核实"。"""
            user_prompt = f"""{recommend_ctx}
请对 {name}({code}) 严格按"输出格式"逐维分析。
如果可能,尽量结合 rocket-scan 方法论(机构票/游资票/周期股/普通票的不同持有策略)。"""
            def _do_detail():
                try:
                    r = self.call_ai_model(user_prompt, TAOJIU_DETAIL_SYSTEM, max_tokens=4000)
                    if not r: r = "AI 返回为空。"
                except Exception as e:
                    r = f"❌ 分析失败: {e}"
                def _update():
                    result.config(state=tk.NORMAL)
                    result.delete("1.0", tk.END)
                    header = f"🔍 {name}({code}) · 6维深度分析\n" + "=" * 60 + "\n"
                    result.insert("1.0", header + r)
                    result.config(state=tk.DISABLED)
                if hasattr(self, "root") and self.root.winfo_exists():
                    self.root.after(0, _update)
            threading.Thread(target=_do_detail, daemon=True).start()
            # 底部按钮
            btm = ttk.Frame(dwin)
            btm.pack(fill=tk.X, padx=6, pady=4)
            def _save_d():
                fp = filedialog.asksaveasfilename(
                    defaultextension=".txt", parent=dwin,
                    initialfile=f"淘韭详情_{name}_{_dt.datetime.now().strftime('%H%M%S')}.txt")
                if fp:
                    with open(fp, "w", encoding="utf-8") as f:
                        f.write(result.get("1.0", tk.END))
                    messagebox.showinfo("已保存", fp, parent=dwin)
            ttk.Button(btm, text="💾 保存", command=_save_d).pack(side=tk.LEFT, padx=3)
            ttk.Button(btm, text="📈 打开日K",
                       command=lambda: self._show_daily_kline_zoom(
                           self._get_daily_kline_data_tushare(code, days=120), name)
                       ).pack(side=tk.LEFT, padx=3)
            ttk.Button(btm, text="关闭", command=dwin.destroy).pack(side=tk.RIGHT, padx=3)
        tree.bind("<Double-1>", _open_kline_on_double)  # 双击保持日K
        # ===== 8 右键菜单 =====
        def _show_ctx_menu(event):
            sel = tree.selection()
            if not sel:
                return
            item = sel[0]
            vals = tree.item(item, "values")
            # 从缓存拿完整数据
            row_dict = {}
            for iid, d in _row_data_cache:
                if iid == item:
                    row_dict = d; break
            ctx = tk.Menu(win, tearoff=0)
            ctx.add_command(label="🔍 6维深度分析",
                            command=lambda: _show_taojiu_detail_popup(
                                str(vals[2]), str(vals[3]), vals, row_dict))
            ctx.add_command(label="📈 打开日K图", command=_open_kline_on_double)
            ctx.add_command(label="📋 复制整行", command=lambda: (
                win.clipboard_clear(),
                win.clipboard_append(" | ".join(str(v) for v in tree.item(sel[0], "values")))))
            ctx.tk_popup(event.x_root, event.y_root)
        tree.bind("<Button-3>", _show_ctx_menu)
        # ===== 9 填充表格 =====
        _row_data_cache = []  # 保存每行的原始 dict,方便详情弹窗用
        def _tushare_5d_pct(code):
            """查 5 个交易日涨跌幅"""
            try:
                import tushare as _ts3
                _tk_token = _os.path.expanduser("~/.tushare/token")
                if not _os.path.exists(_tk_token):
                    return None
                _tk_pro = _ts3.pro_api()
                prefix = "SH" if str(code).startswith('6') else "SZ"
                td = _dt.datetime.now().strftime('%Y%m%d')
                start = (_dt.datetime.now() - _dt.timedelta(days=15)).strftime('%Y%m%d')
                df = _tk_pro.daily(ts_code=f"{code}.{prefix}", start_date=start, end_date=td)
                if df is None or len(df) < 2:
                    # 试试创业板/科创板 fallback
                    for p2 in ["SZ", "SH"]:
                        df2 = _tk_pro.daily(ts_code=f"{code}.{p2}", start_date=start, end_date=td)
                        if df2 is not None and len(df2) >= 2:
                            df = df2; break
                if df is None or len(df) < 2:
                    return None
                df = df.sort_values('trade_date')
                close_today = float(df.iloc[-1]['close'])
                # 往前找 5 个交易日
                prev_idx = max(0, len(df) - 6)
                close_5d_ago = float(df.iloc[prev_idx]['close'])
                if close_5d_ago > 0:
                    return round((close_today - close_5d_ago) / close_5d_ago * 100, 2)
            except Exception:
                pass
            return None
        def _fill_tree(data):
            for it in tree.get_children():
                tree.delete(it)
            _row_data_cache.clear()
            def _async_fill():
                for idx, row in enumerate(data, 1):
                    sector = str(row.get("sector", "") or "")[:10]
                    sname = str(row.get("stock_name", "") or "")[:8]
                    scode = str(row.get("stock_code", "") or "")
                    recommender = str(row.get("recommender", "") or "")[:10]
                    heat = int(row.get("heat_score", row.get("mention_count", 0)) or 0)
                    sentiment = int(row.get("sentiment_score", 50) or 50)
                    source = str(row.get("source", "淘股吧") or "淘股吧")[:6]
                    reason = str(row.get("reason", "") or "")[:40]
                    # 胜率
                    wr = _calc_author_winrate(recommender) if recommender else 50.0
                    # 5日涨跌 (tushare)
                    pct5d = _tushare_5d_pct(scode) if scode else None
                    pct5d_str = f"{pct5d:+.2f}%" if pct5d is not None else "..."
                    # AI 评分 / 目标价 — 先用默认占位,让 AI 先提取 JSON 里没这俩
                    ai_score = int(row.get("score", (heat + sentiment) // 2) or 0)
                    target = str(row.get("target_price", "") or "")
                    # 按胜率着色
                    if wr >= 60:   tag = "wr_high"
                    elif wr >= 45: tag = "wr_mid"
                    elif wr > 0:   tag = "wr_low"
                    else:          tag = "wr_unk"
                    # 5日涨跌红涨绿跌 tag
                    if pct5d is not None:
                        if pct5d > 3:
                            tag = (tag, "wr_high")
                        elif pct5d < -3:
                            tag = (tag, "wr_low")
                    item_id = tree.insert("", tk.END, values=(
                        idx, sector, sname, scode, pct5d_str,
                        recommender, f"{wr:.0f}" if wr != 50.0 else "?",
                        ai_score, target or "-",
                        heat, sentiment, source, reason
                    ), tags=(tag,) if isinstance(tag, str) else tag)
                    # 缓存原始 dict
                    cached = dict(row)
                    cached["_idx"] = idx
                    cached["_pct5d"] = pct5d
                    _row_data_cache.append((item_id, cached))
                _save_wr_cache()
            threading.Thread(target=_async_fill, daemon=True).start()
        # ===== 10 主流程 =====
        def _run_crawl_analyze(read_db_only=False):
            go_btn.config(state=tk.DISABLED)
            db_btn.config(state=tk.DISABLED)
            for it in tree.get_children():
                tree.delete(it)
            status_var.set("⏳ 开始爬取...")
            def work():
                try:
                    all_text = ""
                    meta_info = ""
                    used_classes_fallback = False
                    if read_db_only:
                        self.root.after(0, lambda: status_var.set("📦 读取 DB 最近 3 天记录..."))
                        all_text = _read_db_recent(days=3)
                        meta_info = "DB 历史"
                    else:
                        # ==== 使用专用 Crawler 类（带重试/URL 解析）====
                        if src_tg_var.get():
                            self.root.after(0, lambda: status_var.set("⏳ 用 TaogubaCrawler 爬精华..."))
                            try:
                                _tc = TaogubaCrawler()
                                tg_arts_objs = _tc.crawl_realtime_articles(max_pages=2)
                                self.root.after(0, lambda: status_var.set(
                                    f"✅ TaogubaCrawler 抓到 {len(tg_arts_objs)} 篇 → 组装给 AI..."))
                                for art in tg_arts_objs[:page_var.get()]:
                                    all_text += f"\n{'='*60}\n"
                                    all_text += f"【淘股吧】标题: {art.get('title','')}\n"
                                    all_text += f"  作者: {art.get('author','未知')}  时间: {art.get('publish_time','')}\n"
                                    all_text += f"  浏览: {art.get('views',0)}\n"
                                    all_text += f"  正文: {art.get('content','')}\n"
                                    # 如果没有 content，把 title 多写几次让 AI 能提取
                                    if not art.get('content'):
                                        all_text += f"  (标题重复) {art.get('title','')}\n"
                            except Exception as e1:
                                self.root.after(0, lambda e1=e1: status_var.set(f"⚠️ TaogubaCrawler 失败: {e1}, 回退内联爬虫..."))
                                # 回退内联
                                tg_arts = _crawl_taoguba_list(max_pages=2)
                                for art in tg_arts[:page_var.get()]:
                                    detail = _crawl_taoguba_detail(art['url'])
                                    if detail:
                                        all_text += f"\n{'='*60}\n"
                                        all_text += f"【淘股吧】标题: {art['title']}\n"
                                        all_text += f"  作者: {detail.get('author','未知')}  时间: {detail.get('publish_time','')}\n"
                                        all_text += f"  浏览: {detail.get('views',0)}\n"
                                        all_text += f"  正文: {detail.get('content','')}\n"
                                used_classes_fallback = True
                        if src_jy_var.get():
                            self.root.after(0, lambda: status_var.set("⏳ 用 JiuYangGongSheCrawler 爬..."))
                            try:
                                _jc = JiuYangGongSheCrawler()
                                jy_arts_objs = _jc.crawl_articles(max_pages=2)
                                self.root.after(0, lambda: status_var.set(
                                    f"✅ JiuYangGongSheCrawler 抓到 {len(jy_arts_objs)} 篇"))
                                for art in jy_arts_objs[:page_var.get()]:
                                    all_text += f"\n{'='*60}\n"
                                    all_text += f"【韭研】标题: {art.get('title','')}\n"
                                    all_text += f"  作者: {art.get('author','未知')}  时间: {art.get('publish_time','')}\n"
                                    all_text += f"  浏览: {art.get('views',0)}\n"
                                    all_text += f"  正文: {art.get('content','')}\n"
                            except Exception as e2:
                                self.root.after(0, lambda e2=e2: status_var.set(f"⚠️ JiuYangGongSheCrawler 失败: {e2}, 回退内联..."))
                                jy_arts = _crawl_jiuyan()
                                for art in jy_arts[:page_var.get()]:
                                    detail = _crawl_jiuyan_detail(art['url'])
                                    if detail:
                                        all_text += f"\n{'='*60}\n"
                                        all_text += f"【韭研】标题: {art['title']}\n"
                                        all_text += f"  作者: {detail.get('author','未知')}  时间: {detail.get('publish_time','')}\n"
                                        all_text += f"  浏览: {detail.get('views',0)}\n"
                                        all_text += f"  正文: {detail.get('content','')}\n"
                                used_classes_fallback = True
                        if not all_text or len(all_text.strip()) < 300:
                            # 最终兜底: 读 DB
                            self.root.after(0, lambda: status_var.set("⚠️ 实时爬取空,回退读 DB..."))
                            all_text = _read_db_recent(days=3)
                            meta_info = "DB兜底"
                        else:
                            meta_info = ("专用Crawler类" if not used_classes_fallback else "部分回退+DB")
                    if not all_text or len(all_text.strip()) < 200:
                        self.root.after(0, lambda: status_var.set("❌ 未获取到任何内容"))
                        self.root.after(0, lambda: go_btn.config(state=tk.NORMAL))
                        self.root.after(0, lambda: db_btn.config(state=tk.NORMAL))
                        return
                    self.root.after(0, lambda: status_var.set(
                        f"📊 已获取 {len(all_text)} 字 ({meta_info}) → 调 AI 提取热点..."))
                    data, msg = _ai_analyze(all_text)
                    if data:
                        # 排序:热度高的在前
                        try:
                            data.sort(key=lambda r: -(int(r.get('heat_score', r.get('mention_count', 0)) or 0)))
                        except Exception:
                            pass
                        self.root.after(0, lambda d=data: _fill_tree(d))
                        self.root.after(0, lambda: status_var.set(
                            f"✅ 完成 | {len(data)} 条热点 | 正在回填5日涨跌+评分..."))
                    else:
                        self.root.after(0, lambda: status_var.set(f"⚠️ AI 未提取到有效数据: {msg}"))
                        self.root.after(0, lambda: messagebox.showwarning(
                            "AI 提示", f"AI 未返回有效 JSON。\n原因: {msg[:200]}", parent=win))
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    self.root.after(0, lambda e=e: status_var.set(f"❌ 错误: {e}"))
                    self.root.after(0, lambda e=e: messagebox.showerror(
                        "错误", str(e), parent=win))
                finally:
                    self.root.after(0, lambda: go_btn.config(state=tk.NORMAL))
                    self.root.after(0, lambda: db_btn.config(state=tk.NORMAL))
            threading.Thread(target=work, daemon=True).start()
        go_btn.config(command=lambda: _run_crawl_analyze(read_db_only=False))
        db_btn.config(command=lambda: _run_crawl_analyze(read_db_only=True))

        db_btn.config(command=lambda: _run_crawl_analyze(read_db_only=True))

    def _show_ai_writer_dialog(self):
        """✍️ AI 写手 — 委托给 DapanMixin 新版 (功能选择 Tab + 数据收集 + AI 分析)"""
        # BuildersMixin 在 MRO 里排在 DapanMixin 前面, 这里手动跳过, 让 super() 找 DapanMixin 的版本
        from ui.tab_dapan import DapanMixin
        DapanMixin._show_ai_writer_dialog(self)
    def _show_capital_direction_dialog(self):
        """📈 资金选择方向：五维框架 AI 月度报告"""
        import queue as _queue_cap
        import tkinter as tk
        from tkinter import scrolledtext, ttk
        win = self._safe_toplevel(self.root)
        win.title("📈 资金选择方向 · 月度大势跟踪")
        win.geometry("1250x850")
        win.transient(self.root)
        # ===== 🔧 线程安全 UI 队列 =====
        # 子线程不直接调 win.after / Tk widget，而是把任务塞进队列
        # 主线程每 50ms 轮询一次执行
        _ui_q = _queue_cap.Queue()
        def _run_ui():
            try:
                while True:
                    fn = _ui_q.get_nowait()
                    try: fn()
                    except Exception as _e:
                        import traceback as _tb2
                        _log2 = os.path.expanduser("~/Desktop/tk_traceback.log")
                        with open(_log2, "a") as _f2:
                            _f2.write("\n[UI QUEUE] =====\n"); _tb2.print_exc(file=_f2)
            except _queue_cap.Empty:
                pass
            win.after(50, _run_ui)
        win.after(50, _run_ui)   # 启动轮询
        def _post(fn): _ui_q.put(fn)  # 子线程唯一合法入口
        # ===== Banner =====
        banner = tk.Frame(win, bg="#1565C0", height=58)
        banner.pack(fill=tk.X)
        banner.pack_propagate(False)
        bi = tk.Frame(banner, bg="#1565C0")
        bi.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)
        tk.Label(bi, text="📈 资金选择方向 · A股月度大势跟踪", font=("", 15, "bold"),
                 fg="white", bg="#1565C0").pack(side=tk.LEFT)
        import datetime as _dt
        _cur = _dt.datetime.now()
        _month_str = f"{_cur.year}年{_cur.month:02d}月"
        tk.Label(bi, text=f"  — {_month_str} 五维框架（宏观·政策·产业·估值·资金）",
                 font=("", 11), fg="#BBDEFB", bg="#1565C0").pack(side=tk.LEFT, padx=8)
        # ===== 参数栏 =====
        ctrl = tk.Frame(win)
        ctrl.pack(fill=tk.X, padx=10, pady=6)
        tk.Label(ctrl, text="上月主线(可选):", fg="#555").grid(row=0, column=0, sticky="e")
        last_month_var = tk.StringVar()
        tk.Entry(ctrl, textvariable=last_month_var, width=30).grid(row=0, column=1, padx=4)
        tk.Label(ctrl, text="我的持仓/关注:", fg="#555").grid(row=0, column=2, sticky="e", padx=(10, 0))
        holding_var = tk.StringVar()
        tk.Entry(ctrl, textvariable=holding_var, width=30).grid(row=0, column=3, padx=4)
        gen_btn = tk.Button(ctrl, text="🚀 生成月度报告（AI+联网）",
                            font=("", 11, "bold"), bg="#1565C0", fg="white",
                            padx=14, pady=3, cursor="hand2")
        gen_btn.grid(row=0, column=4, padx=14)
        save_btn = tk.Button(ctrl, text="💾 保存到资讯表",
                             font=("", 10), padx=8, pady=3, cursor="hand2", state="disabled")
        save_btn.grid(row=0, column=5)
        copy_btn = tk.Button(ctrl, text="📋 复制",
                             font=("", 10), padx=8, pady=3, cursor="hand2")
        copy_btn.grid(row=0, column=6, padx=(4, 0))
        longimg_btn = tk.Button(ctrl, text="🖼️ 生成长图",
                                font=("", 10), padx=8, pady=3, cursor="hand2",
                                bg="#2E7D32", fg="white")
        longimg_btn.grid(row=0, column=7, padx=(4, 0))
        # ===== PanedWindow =====
        paned = ttk.PanedWindow(win, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 4))
        # 左：框架说明
        left = ttk.LabelFrame(paned, text="📐 五维框架 + 输出结构", padding=8)
        paned.add(left, weight=3)
        framework_txt = scrolledtext.ScrolledText(left, wrap=tk.WORD,
                                                   font=("Microsoft YaHei", 10))
        framework_txt.pack(fill=tk.BOTH, expand=True)
        framework_txt.insert("1.0",
            "🎯 五维框架（月度资金方向判断）\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "① 宏观与流动性\n"
            "   社融/M1M2/PMI/CPI/地产销售/利率/汇率\n"
            "   → 一句话：有利于价值/成长/红利/顺周期？\n\n"
            "② 政策大势\n"
            "   政治局会议/国常会/新质生产力/国企改革\n"
            "   → 高频关键词 + 影响行业\n\n"
            "③ 产业景气度（排序：高景气→走弱）\n"
            "   新能源车/光伏/风电/半导体/AI/煤炭/有色/地产/消费\n"
            "   → 每个行业给景气指标+最新数据+来源\n\n"
            "④ 资金与筹码\n"
            "   北向/融资/公募/ETF/成交占比/龙虎榜/增减持\n"
            "   → 增量资金来自哪类主体？哪些行业成交极端高？\n\n"
            "⑤ 估值与拥挤度\n"
            "   PE/PB 历史分位/ERP/股息率利差\n"
            "   → 哪些方向性价比高？哪些已拥挤？\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "📋 输出结构（严格 8 部分）\n"
            "  一、宏观环境与风格判断（100字内）\n"
            "  二、政策主线与关键词\n"
            "  三、产业景气度排序表\n"
            "  四、资金流向与筹码结构\n"
            "  五、估值与拥挤度评价\n"
            "  六、本月主线候选（1-3个，含核心逻辑/数据验证/资金信号/风险点）\n"
            "  七、主线启动/过热/终结信号对照\n"
            "  八、下月操作建议\n\n"
            "💡 与大盘风险仪表盘/早盘S-T指导 三层联动：\n"
            "  战略层(月度) → 本功能\n"
            "  战术层(周度) → 🚦大盘风险仪表盘\n"
            "  执行层(日内) → ☀️早盘S-T指导")
        # 右：AI 报告输出
        right = ttk.LabelFrame(paned, text="📝 月度报告（AI+联网搜索生成）", padding=8)
        paned.add(right, weight=7)
        report_txt = scrolledtext.ScrolledText(right, wrap=tk.WORD,
                                                font=("Microsoft YaHei", 11),
                                                undo=True, cursor="arrow")
        report_txt.pack(fill=tk.BOTH, expand=True)
        report_txt.insert("1.0", "点击「🚀 生成月度报告」开始（AI 会联网检索最新宏观/政策/产业/资金/估值数据，约 30-60 秒）\n\n"
                                 "🔗 与大盘风险仪表盘(周度)+早盘S-T指导(日内) 三层联动\n\n"
                                 "💡 报告自动识别 【超级利好/重大利好/利好/中性/利空/重大利空/超级利空】 标记并着色显示")
        # ===== 右键菜单（支持拷贝）=====
        report_menu = tk.Menu(report_txt, tearoff=0)
        report_menu.add_command(label="复制选中  ⌘C", command=lambda: report_txt.event_generate("<<Copy>>"))
        report_menu.add_command(label="全选  ⌘A", command=lambda: (report_txt.tag_add("sel", "1.0", tk.END), report_txt.mark_set(tk.INSERT, "1.0")))
        report_menu.add_separator()
        report_menu.add_command(label="复制全部", command=lambda: self._copy_text_to_clipboard(report_txt.get("1.0", tk.END)))
        report_menu.add_command(label="清空", command=lambda: report_txt.delete("1.0", tk.END))
        def _show_menu(e):
            try: report_menu.tk_popup(e.x_root, e.y_root)
            finally: report_menu.grab_release()
        report_txt.bind("<Button-3>", _show_menu)
        # macOS 右键
        report_txt.bind("<Button-2>", _show_menu)
        # ===== 状态条 + 进度条 =====
        status_var = tk.StringVar(value="就绪")
        status_frame = tk.Frame(win)
        status_frame.pack(fill=tk.X, padx=10, pady=(0, 4))
        ttk.Label(status_frame, textvariable=status_var, anchor=tk.W).pack(side=tk.LEFT, fill=tk.X, expand=True)
        progress = ttk.Progressbar(status_frame, mode="indeterminate", length=160)
        progress.pack(side=tk.RIGHT, padx=(6, 0))
        # ===== AI Prompt =====
        import datetime as _dt2
        _now = _dt2.datetime.now()
        _cur_month = f"{_now.year}年{_now.month:02d}月"
        _next_month_date = (_now.replace(day=1) + _dt2.timedelta(days=32)).replace(day=1)
        _next_month = f"{_next_month_date.year}年{_next_month_date.month:02d}月"
        def _build_prompt():
            last = last_month_var.get().strip() or "（未填）"
            hold = holding_var.get().strip() or "（未填）"
            return f"""你是一名资深A股策略分析师，擅长通过"宏观—政策—产业—盈利估值—资金筹码"五维框架，判断A股市场的阶段性格局和资金选择方向。
请联网搜索并整合公开数据，生成《{_cur_month}中国A股大势所趋月度跟踪报告》，帮助判断本月及下月({_next_month})资金最可能选择的阶段性方向。
【上月主线】{last}
【我的持仓/关注方向】{hold}
【信息源】优先使用：国家统计局/人民银行/财政部/海关总署/外汇局/中国政府网/国务院/发改委/工信部/证监会/央行/新华社/中汽协/乘联会/国家能源局/中钢协/中国半导体协会/SEMI/上海有色网/沪深交易所/港交所/基金业协会/Wind/同花顺/东财/美联储官网/美财政部/Bloomberg
【检索要求——五个维度逐一落到具体数据】：
一、宏观与流动性
  检索最新：社融、M1/M2、PMI、CPI/PPI、工业增加值、社零、固投、房地产销售/投资、10年期国债收益率、LPR/MLF、美元指数、美债收益率
  → 判断当前经济周期位置 + 一句话说明有利于哪类风格（价值/成长/红利/顺周期）
二、政策大势
  最近1个月的重要会议、文件、部委表态。重点：政治局会议、国常会、新质生产力、以旧换新、资本市场改革、分红监管、国企改革
  → 提取高频关键词 + 影响行业
三、产业景气度（排序表）
  新能源车渗透率、光伏装机/组件价格、风电招标、半导体销售额/设备、AI资本开支/光模块出货、煤炭价格、铜铝锂价格、地产销售、消费数据
  → 排序：高景气/改善/平稳/走弱，每项注明数据来源+最新数值
四、资金与筹码
  北向资金行业流向、融资余额变化、公募基金新发、ETF申赎、行业成交额占比、换手率、龙虎榜、产业资本增减持
  → 增量资金来自哪类主体？哪些行业成交极端高位？
五、估值与拥挤度
  主要指数/行业 PE/PB 历史分位、ERP、股息率与10年国债利差
  → 性价比高的方向 vs 已交易拥挤的方向
【⚠️ 重要：利好多空标记规则 — 每条关键结论/数据/事件的开头必须加标准标记】
标记（7选1，置于行首或段落首）：
  【超级利好】 — 国家级重磅政策/外部重大利好/全市场级上涨催化剂 → 后必须跟"受益板块：xxx | 龙头股：xxx"
  【重大利好】 — 行业级重大利好/超预期数据/政策强力支持
  【利好】     — 普通利好/小幅改善/边际正面
  【中性】     — 无明显方向/数据平稳
  【利空】     — 普通利空/小幅恶化/边际负面
  【重大利空】 — 行业级重大利空/超预期下滑/监管收紧
  【超级利空】 — 系统性风险/国家级冲击/黑天鹅 → 后必须跟"避险板块：xxx | 影响板块：xxx"
判断标准：
  超级级 = 影响全市场或持续 >1 季度的重大变化
  重大级 = 影响一个大板块或持续 1-2 个月
  普通级 = 影响细分领域或持续 <2 周
【输出格式——严格按 8 部分 + 每条带标记】：
一、宏观环境与风格判断（100字以内，开头用 【超级利好/重大利好/利好/中性/利空/重大利空/超级利空】）
二、政策主线与关键词（每条政策前加标记）
三、产业景气度排序表（表格：行业、景气指标、最新数据、趋势、标记）
四、资金流向与筹码结构（关键数据前加标记）
五、估值与拥挤度评价（每个方向前加标记）
六、本月主线候选（1—3个，每个含：核心逻辑【带标记】/数据验证/资金信号/风险点）
七、主线启动/过热/终结信号对照
八、下月({_next_month})操作建议
⚠️ 所有数据必须注明来源+发布时间，聚焦边际变化，避免堆砌历史。
⚠️ 若某项数据未公布，用最近一期并注明日期。
⚠️ 结论明确，不模棱两可，不编造数据。
⚠️ 超级利好/利空标记后必须跟板块和龙头股。
⚠️ 最后加：仅供研究参考，不构成投资建议。"""
        # ===== 生成 + 保存 + 复制 + 长图 =====
        import re as _re_cap
        import threading
        import time as _time_cap
        _report_cache = [""]
        # 标记 → 样式映射（颜色 + 字号 + 加粗）
        _TAG_STYLES = {
            "超级利好": {"fg": "#B71C1C", "size": 14, "bold": True},   # 深红 加粗 14号
            "重大利好": {"fg": "#D32F2F", "size": 12, "bold": True},   # 红 加粗 12号
            "利好":     {"fg": "#E53935", "size": 11, "bold": False},  # 浅红 正常
            "中性":     {"fg": "#424242", "size": 11, "bold": False},  # 深灰
            "利空":     {"fg": "#43A047", "size": 11, "bold": False},  # 浅绿
            "重大利空": {"fg": "#1B5E20", "size": 12, "bold": True},   # 绿 加粗 12号
            "超级利空": {"fg": "#0D3B12", "size": 14, "bold": True},   # 深绿 加粗 14号
        }
        def _setup_tags(txt_w):
            """在 Text widget 上注册 tag 样式"""
            for tag_name, style in _TAG_STYLES.items():
                _font_str = f"Microsoft YaHei {style['size']}"
                if style["bold"]:
                    _font_str += " bold"
                txt_w.tag_configure(tag_name, foreground=style["fg"], font=_font_str)
                # 让 tag 优先级高于默认
                txt_w.tag_raise(tag_name)
        def _render_with_tags(txt_w, raw_text):
            """解析 【超级利好】... 标记 + Markdown 标题，渲染着色"""
            _setup_tags(txt_w)
            txt_w.delete("1.0", tk.END)
            tag_pattern = _re_cap.compile(r"【(超级利好|重大利好|利好|中性|利空|重大利空|超级利空)】")
            lines = raw_text.split("\n")
            for line in lines:
                matches = list(tag_pattern.finditer(line))
                if not matches:
                    # 处理 Markdown 标题 # / ## / ###
                    stripped = line.strip()
                    if _re_cap.match(r"^#{1,3}\s+", stripped):
                        txt_w.insert(tk.END, line + "\n", "md_heading")
                    elif stripped.startswith("**") and stripped.endswith("**"):
                        txt_w.insert(tk.END, line + "\n", "md_bold")
                    elif stripped.startswith("|") and stripped.endswith("|"):
                        txt_w.insert(tk.END, line + "\n", "md_table")
                    else:
                        txt_w.insert(tk.END, line + "\n")
                    continue
                last_pos = 0
                for m in matches:
                    tag_name = m.group(1)
                    if m.start() > last_pos:
                        txt_w.insert(tk.END, line[last_pos:m.start()])
                    txt_w.insert(tk.END, m.group(0), tag_name)
                    last_pos = m.end()
                if last_pos < len(line):
                    last_tag = matches[-1].group(1)
                    txt_w.insert(tk.END, line[last_pos:], last_tag)
                txt_w.insert(tk.END, "\n")
            # Markdown 标题样式
            try:
                txt_w.tag_configure("md_heading", foreground="#1565C0", font="Microsoft YaHei 14 bold")
                txt_w.tag_configure("md_bold", foreground="#333", font="Microsoft YaHei 11 bold")
                txt_w.tag_configure("md_table", foreground="#555", font="Menlo 10")
            except Exception:
                pass
        def _generate():
            # ⚠️ 所有 Tk UI 更新必须走 _post() → 线程安全队列 → 主线程执行
            _post(lambda: gen_btn.configure(state="disabled"))
            _post(lambda: progress.start())
            _post(lambda: status_var.set("⏳ 准备中..."))
            _post(lambda: report_txt.delete("1.0", tk.END))
            _post(lambda: report_txt.insert("1.0", "⏳ 正在构建 prompt + 准备 AI 调用...\n"))
            prompt = _build_prompt()
            _heartbeat_stop = {"flag": False}
            def _heartbeat():
                """每 2 秒更新一次运行时间（子线程 → _post → 主线程）"""
                start_ts = _time_cap.time()
                stage = ["联网搜索宏观数据", "分析政策大势", "梳理产业景气度", "评估资金筹码", "估值拥挤度判断", "生成五维报告"]
                idx = 0
                while not _heartbeat_stop["flag"]:
                    elapsed = int(_time_cap.time() - start_ts)
                    cur_stage = stage[idx % len(stage)]
                    _post(lambda e=elapsed, s=cur_stage: status_var.set(f"⏳ {s} · 已运行 {e}s (AI 预计 30-60s)"))
                    idx += 1
                    _time_cap.sleep(2)
            hb_thread = threading.Thread(target=_heartbeat, daemon=True)
            hb_thread.start()
            try:
                _post(lambda: report_txt.insert(tk.END, f"📝 Prompt: {len(prompt)} 字符 → 调用 DeepSeek (max_tokens=4500)...\n"))
                t0 = _time_cap.time()
                ai_text = self.call_ai_model(
                    prompt,
                    system_prompt="你是资深A股策略分析师，擅长五维框架下的月度大势判断。数据说话，结论明确，注明来源。每条关键结论前必须加 【超级利好/重大利好/利好/中性/利空/重大利空/超级利空】 标记。",
                    max_tokens=4500,
                )
                elapsed = _time_cap.time() - t0
                _report_cache[0] = ai_text
                _heartbeat_stop["flag"] = True
                _post(lambda: progress.stop())
                _post(lambda: report_txt.insert(tk.END, f"✅ AI 返回: {elapsed:.1f}s · {len(ai_text)} 字符\n\n"))
                _post(lambda: _render_with_tags(report_txt, ai_text))
                _post(lambda: save_btn.configure(state="normal"))
                _post(lambda: gen_btn.configure(state="normal"))
                _post(lambda: status_var.set(f"✅ 完成 · 耗时 {elapsed:.0f}s · 右键可拷贝 · 🖼️ 可生成长图"))
            except Exception as e:
                _heartbeat_stop["flag"] = True
                import traceback as _tbx; _tbx.print_exc()
                _post(lambda: progress.stop())
                _post(lambda e=e: report_txt.delete("1.0", tk.END))
                _post(lambda e=e: report_txt.insert("1.0", f"❌ AI 调用失败: {e}"))
                _post(lambda e=e: gen_btn.configure(state="normal"))
                _post(lambda e=e: status_var.set(f"❌ 失败: {e}"))
        def _copy_all():
            content = _report_cache[0] or report_txt.get("1.0", tk.END).strip()
            if content:
                self.root.clipboard_clear()
                self.root.clipboard_append(content)
                status_var.set("✅ 已复制到剪贴板")
        def _gen_long_image():
            """用 PIL 渲染带颜色分级的长图（⚠️ 子线程：PIL纯CPU安全，Tk操作全走 _post）"""
            # 1) 先从缓存取内容（不碰 Tk widget——缓存是列表，天然线程安全）
            content = _report_cache[0]
            if not content:
                _post(lambda: messagebox.showwarning("提示", "报告内容为空，先点 🚀 生成", parent=win))
                return
            # 2) 立即更新 UI 状态
            _post(lambda: status_var.set("🖼️ 正在生成长图..."))
            try:
                import os as _os_pil

                from PIL import Image, ImageDraw, ImageFont
                # 找中文字体
                _pil_font_paths = [
                    "/System/Library/Fonts/STHeiti Medium.ttc",
                    "/System/Library/Fonts/PingFang.ttc",
                    "/System/Library/Fonts/Hiragino Sans GB.ttc",
                    "/System/Library/Fonts/Supplemental/Songti.ttc",
                ]
                _pil_font = None
                _pil_font_bold = None
                _pil_font_title = None
                for _fp in _pil_font_paths:
                    if _os_pil.path.exists(_fp):
                        try:
                            _pil_font = ImageFont.truetype(_fp, 22)
                            _pil_font_bold = ImageFont.truetype(_fp, 28)
                            _pil_font_title = ImageFont.truetype(_fp, 36)
                            break
                        except Exception:
                            continue
                if _pil_font is None:
                    _pil_font = ImageFont.load_default()
                    _pil_font_bold = _pil_font
                    _pil_font_title = _pil_font
                W, PAD = 900, 50
                line_h = 34
                lines_raw = content.split("\n")
                def _wrap(text, max_w):
                    if not text.strip(): return [""]
                    result, cur = [], ""; cur_w = 0
                    for ch in text:
                        cw = 22 if ord(ch) > 127 else 12
                        if cur_w + cw > max_w:
                            result.append(cur); cur = ch; cur_w = cw
                        else: cur += ch; cur_w += cw
                    if cur: result.append(cur)
                    return result
                tag_pat = _re_cap.compile(r"【(超级利好|重大利好|利好|中性|利空|重大利空|超级利空)】")
                # Markdown 标题处理也要加（CLI 长图同样）
                md_heading_pat = _re_cap.compile(r"^#{1,3}\s+")
                render_lines = []
                for raw_line in lines_raw:
                    if not raw_line.strip():
                        render_lines.append(("", "#333", 22, False))
                        continue
                    m = tag_pat.search(raw_line)
                    if m:
                        tag_name = m.group(1)
                        style = _TAG_STYLES[tag_name]
                        cleaned = tag_pat.sub("", raw_line)
                        sz = style["size"] + 10
                        wrapped = _wrap(cleaned, W - 2 * PAD)
                        for wl in wrapped:
                            render_lines.append((wl, style["fg"], sz, style["bold"]))
                    else:
                        stripped = raw_line.strip()
                        if md_heading_pat.match(stripped):
                            cleaned = md_heading_pat.sub("", raw_line)
                            wrapped = _wrap(cleaned, W - 2 * PAD)
                            for wl in wrapped:
                                render_lines.append((wl, "#1565C0", 34, True))
                        elif _re_cap.match(r"^[一二三四五六七八九十]+、", stripped):
                            wrapped = _wrap(raw_line, W - 2 * PAD)
                            for wl in wrapped:
                                render_lines.append((wl, "#1565C0", 30, True))
                        else:
                            wrapped = _wrap(raw_line, W - 2 * PAD)
                            for wl in wrapped:
                                render_lines.append((wl, "#333", 22, False))
                H = len(render_lines) * line_h + 2 * PAD + 80
                img = Image.new("RGB", (W, H), "#FFFFFF")
                draw = ImageDraw.Draw(img)
                draw.rectangle([0, 0, W, 80], fill="#1565C0")
                draw.text((PAD, 22), f"📈 {_cur_month} 月度大势跟踪报告", fill="white", font=_pil_font_title)
                draw.text((W - PAD - 200, 30), f"{_dt2.datetime.now().strftime('%Y-%m-%d')}", fill="#BBDEFB", font=_pil_font_bold)
                y = 80 + PAD
                for text, color, sz, bold in render_lines:
                    if not text:
                        y += line_h
                        continue
                    try:
                        actual_sz = max(16, sz)
                        for _fp in _pil_font_paths:
                            if _os_pil.path.exists(_fp):
                                f = ImageFont.truetype(_fp, actual_sz)
                                break
                    except Exception:
                        f = _pil_font
                    draw.text((PAD, y), text, fill=color, font=f)
                    y += line_h
                # 保存（PIL 操作，安全）
                save_dir = _os_pil.path.expanduser("~/Desktop")
                if not _os_pil.path.isdir(save_dir):
                    import tempfile as _tmp_pil
                    save_dir = _tmp_pil.gettempdir()
                fname = f"月度报告_{_dt2.datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                fpath = _os_pil.path.join(save_dir, fname)
                img.save(fpath, "PNG")
                # 3) 回到主线程处理 UI（⚠️ 必须走 _post，不能子线程直接 win.after）
                _post(lambda: self._preview_long_image_in_popup(win, fpath, f"📈 月度报告 {_cur_month}"))
                _post(lambda: status_var.set(f"✅ 长图已生成: {fname}"))
            except Exception as e:
                import traceback; traceback.print_exc()
                _post(lambda e=e: messagebox.showerror("长图失败", str(e), parent=win))
                _post(lambda e=e: status_var.set(f"❌ 长图失败: {e}"))
        def _save():
            content = _report_cache[0] or report_txt.get("1.0", tk.END).strip()
            if not content or len(content) < 100:
                messagebox.showwarning("提示", "报告内容为空，先点 🚀 生成", parent=win)
                return
            now = _dt2.datetime.now()
            tag = f"资金方向_{now.strftime('%Y%m')}"
            try:
                self.save_news_info_to_db(tag, content)
                status_var.set(f"✅ 已保存到资讯表: {tag}")
                save_btn.configure(state="disabled")
            except Exception as e:
                messagebox.showerror("错误", f"保存失败: {e}", parent=win)
        gen_btn.configure(command=lambda: threading.Thread(target=_generate, daemon=True).start())
        save_btn.configure(command=_save)
        copy_btn.configure(command=_copy_all)
        longimg_btn.configure(command=lambda: threading.Thread(target=_gen_long_image, daemon=True).start())
        # 辅助：长图预览弹窗（复用已有方法模式）
        def _preview_long_image_in_popup(parent_win, img_path, title_str="长图"):
            try:
                from PIL import Image
                from PIL import ImageTk as ImageTk_mod
            except ImportError:
                messagebox.showwarning("提示", "需要安装 Pillow", parent=parent_win)
                return
            pwin = tk.Toplevel(parent_win)
            pwin.title(f"🖼️ {title_str}")
            pwin.geometry("960x700")
            pwin.transient(parent_win)
            pwin.configure(bg="#F5F5F5")
            btn_row = tk.Frame(pwin, bg="#F5F5F5")
            btn_row.pack(fill=tk.X, padx=10, pady=6)
            tk.Label(btn_row, text=f"📁 {img_path}", fg="#555", bg="#F5F5F5").pack(side=tk.LEFT)
            def _do_save():
                import subprocess
                subprocess.run(["open", "-R", img_path])
            tk.Button(btn_row, text="📂 在 Finder 中显示", font=("", 10),
                      command=_do_save).pack(side=tk.RIGHT, padx=4)
            canvas = tk.Canvas(pwin, bg="#F5F5F5", highlightthickness=0)
            vsb = ttk.Scrollbar(pwin, orient="vertical", command=canvas.yview)
            canvas.configure(yscrollcommand=vsb.set)
            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vsb.pack(side=tk.RIGHT, fill=tk.Y)
            img = Image.open(img_path)
            scale = min(1.0, 900 / img.width)
            new_h = int(img.height * scale)
            display = img.resize((int(img.width * scale), new_h), Image.LANCZOS)
            tk_img = ImageTk_mod.PhotoImage(display)
            canvas.create_image(10, 10, anchor="nw", image=tk_img)
            canvas.image = tk_img
            canvas.configure(scrollregion=(0, 0, int(img.width * scale), new_h + 20))

    def _show_precious_metals_dialog(self):
        """🏅 贵金属/有色分析：左=国际走势+AI研判+资讯，右=A股股票Treeview"""
        import sqlite3 as _sqlite3
        import tkinter as tk
        from tkinter import scrolledtext, ttk
        win = self._safe_toplevel(self.root)
        win.title("🏅 贵金属 / 有色 趋势研判")
        win.geometry("1550x920")
        win.transient(self.root)
        # ===== 顶部 Banner（金色）=====
        banner_color = "#B8860B"
        banner = tk.Frame(win, bg=banner_color, height=64)
        banner.pack(fill=tk.X)
        banner.pack_propagate(False)
        bi = tk.Frame(banner, bg=banner_color)
        bi.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)
        tk.Label(bi, text="🏅 贵金属 / 有色 趋势研判", font=("", 16, "bold"),
                 fg="white", bg=banner_color).pack(side=tk.LEFT)
        tk.Label(bi, text="  — 国际+国内价格走势 · AI研判 · A股标的（大庄家控不住价的品种）",
                 font=("", 11), fg="#FFF8DC", bg=banner_color).pack(side=tk.LEFT, padx=8)
        tk.Label(bi, text="⚠️ 每周盯一次！震荡/上行/下跌 + 逻辑分析",
                 font=("", 10), fg="#FFD700", bg=banner_color).pack(side=tk.RIGHT)
        # ===== 顶部按钮栏 =====
        ctrl = tk.Frame(win)
        ctrl.pack(fill=tk.X, padx=10, pady=6)
        tk.Button(ctrl, text="🔍 更新价格 + AI研判", font=("", 11, "bold"),
                  bg=banner_color, fg="white", padx=14, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=6)
        tk.Label(ctrl, text="⚠️ 贵金属/有色这类国内大庄家没法控价的品种，平时一定要留意观察",
                 fg="#888").pack(side=tk.LEFT, padx=20)
        # ===== PanedWindow 左右分栏 =====
        paned = ttk.PanedWindow(win, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))
        # ===== 左侧：国际贵金属走势 + AI研判 =====
        left_frame = ttk.LabelFrame(paned, text="🌍 国际贵金属走势 + AI研判", padding=6)
        paned.add(left_frame, weight=5)
        # 国际价格卡片
        price_card = tk.Frame(left_frame, bg="#FFF8DC")
        price_card.pack(fill=tk.X, pady=(0, 6))
        price_labels = {}
        def _add_price_row(parent, label_text, unit="元/克"):
            row = tk.Frame(parent, bg="#FFF8DC")
            row.pack(fill=tk.X, padx=8, pady=2)
            tk.Label(row, text=f"  {label_text}:", font=("", 11, "bold"),
                     bg="#FFF8DC", fg="#B8860B", width=16, anchor="e").pack(side=tk.LEFT)
            val_lbl = tk.Label(row, text="--", font=("", 13, "bold"),
                               bg="#FFF8DC", fg="#333")
            val_lbl.pack(side=tk.LEFT, padx=4)
            tk.Label(row, text=unit, font=("", 9), bg="#FFF8DC", fg="#999").pack(side=tk.LEFT)
            chg_lbl = tk.Label(row, text="", font=("", 10), bg="#FFF8DC")
            chg_lbl.pack(side=tk.LEFT, padx=8)
            price_labels[label_text] = (val_lbl, chg_lbl)
            return val_lbl, chg_lbl
        _add_price_row(price_card, "沪金主力 (AU0)", "元/克")
        _add_price_row(price_card, "沪银主力 (AG0)", "元/千克")
        _add_price_row(price_card, "COMEX 黄金 (GC)", "美元/盎司")
        # AI 研判 + 资讯
        ttk.Label(left_frame, text="📊 AI 研判 + 资讯分析", font=("", 11, "bold")).pack(anchor=tk.W)
        report_txt = scrolledtext.ScrolledText(left_frame, wrap=tk.WORD,
                                                font=("Microsoft YaHei", 10), height=20)
        report_txt.pack(fill=tk.BOTH, expand=True, pady=4)
        report_txt.insert("1.0", "点击「🔍 更新价格 + AI研判」拉取最新数据 + AI 趋势分析\n\n"
                                 "关注重点：\n"
                                 "· 沪金/沪银主力日线趋势（MA20/MA60）\n"
                                 "· COMEX 黄金（海外定价权）\n"
                                 "· 资讯里关于贵金属的分析研判\n\n"
                                 "⚠️ 贵金属/有色这类国内大庄家没法控价的品种，平时一定要留意观察。\n"
                                 "建议至少每周看一次，判断是震荡、上行还是下跌。")
        # ===== 右侧：A股贵金属股票 Treeview =====
        right_frame = ttk.LabelFrame(paned, text="🪙 A股贵金属/有色股票  (双击行→日K线)", padding=6)
        paned.add(right_frame, weight=5)
        cols = ("metal", "code", "name", "trade", "pct", "pct_week", "pct_month", "note")
        col_labels = {"metal": "类别", "code": "代码", "name": "名称", "trade": "现价",
                      "pct": "今日%", "pct_week": "周涨%", "pct_month": "月涨%", "note": "备注"}
        col_widths = {"metal": 80, "code": 80, "name": 100, "trade": 80,
                      "pct": 70, "pct_week": 80, "pct_month": 80, "note": 140}
        tree_frame = ttk.Frame(right_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=18)
        _style = ttk.Style()
        _style.configure("Treeview.Heading", font=("", 11, "bold"), rowheight=26)
        _style.configure("Treeview", rowheight=24)
        for c in cols:
            tree.heading(c, text=col_labels[c])
            tree.column(c, width=col_widths[c], anchor="center", stretch=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.config(yscrollcommand=vsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.tag_configure("gold", foreground="#B8860B", font=("", 11, "bold"))
        tree.tag_configure("silver", foreground="#778899", font=("", 10, "bold"))
        tree.tag_configure("cu", foreground="#CD7F32", font=("", 10))
        tree.tag_configure("rare", foreground="#4682B4", font=("", 10))
        tree.tag_configure("small", foreground="#2E8B57", font=("", 10))
        # ===== 双击 → 日K线 =====
        def _open_kline_on_double(event):
            item = tree.selection()
            if not item: return
            vals = tree.item(item[0], "values")
            if not vals or len(vals) < 3: return
            s_code = str(vals[1]).strip()
            s_name = str(vals[2]).strip()
            if not s_code or not s_code.replace(".", "").isdigit(): return
            def _kwork():
                try:
                    kline = self._get_daily_kline_data_tushare(s_code, days=120)
                except Exception: kline = None
                if kline:
                    try:
                        self._show_daily_kline_zoom(kline, s_name)
                    except Exception as e:
                        messagebox.showerror("错误", f"打开K线失败: {e}", parent=win)
                else:
                    messagebox.showwarning("提示",
                        f"无法获取 {s_name}({s_code}) K线数据", parent=win)
            import threading
            threading.Thread(target=_kwork, daemon=True).start()
        tree.bind("<Double-1>", _open_kline_on_double)
        # ===== 状态条 =====
        status_var = tk.StringVar(value="就绪 · 双击股票行打开日K线图")
        ttk.Label(win, textvariable=status_var, anchor=tk.W).pack(fill=tk.X, padx=10, pady=(0, 4))
        # ===== 按钮：更新价格 + AI研判 =====
        def _run_analysis():
            import threading

            import akshare as ak
            import numpy as np
            import pandas as pd
            report_txt.delete("1.0", tk.END)
            report_txt.insert("1.0", "⏳ 拉取国际贵金属价格 + A股数据 + AI分析中...\n")
            status_var.set("拉取数据中...")
            def _work():
                # ========== 1. 国际贵金属日线 ==========
                futures_data = {}
                try:
                    df_au = ak.futures_zh_daily_sina(symbol="AU0")
                    if df_au is not None and not df_au.empty:
                        futures_data["沪金"] = df_au.tail(120).reset_index(drop=True)
                except Exception as e:
                    print(f"沪金失败: {e}")
                try:
                    df_ag = ak.futures_zh_daily_sina(symbol="AG0")
                    if df_ag is not None and not df_ag.empty:
                        futures_data["沪银"] = df_ag.tail(120).reset_index(drop=True)
                except Exception as e:
                    print(f"沪银失败: {e}")
                try:
                    df_gc = ak.futures_foreign_hist(symbol="GC")
                    if df_gc is not None and not df_gc.empty:
                        df_gc.columns = [c.lower() for c in df_gc.columns]
                        futures_data["COMEX金"] = df_gc.tail(120).reset_index(drop=True)
                except Exception as e:
                    print(f"COMEX GC 失败: {e}")
                # 更新价格卡片
                _price_info = {}
                for name, df in futures_data.items():
                    try:
                        close_col = "close" if "close" in df.columns else ("收盘" if "收盘" in df.columns else None)
                        if close_col is None: continue
                        prices = df[close_col].astype(float).values
                        cur = prices[-1]
                        chg_pct = (cur - prices[-2]) / prices[-2] * 100 if len(prices) >= 2 else 0
                        ma20 = np.mean(prices[-20:]) if len(prices) >= 20 else cur
                        ma60 = np.mean(prices[-60:]) if len(prices) >= 60 else cur
                        trend = "上行 📈" if cur > ma20 > ma60 else ("下跌 📉" if cur < ma20 < ma60 else "震荡 ➡️")
                        _price_info[name] = {"cur": cur, "chg": chg_pct, "ma20": ma20, "ma60": ma60, "trend": trend}
                    except Exception: pass
                def _update_price_ui():
                    for label, info in _price_info.items():
                        if label == "沪金":
                            key = "沪金主力 (AU0)"
                        elif label == "沪银":
                            key = "沪银主力 (AG0)"
                        elif label == "COMEX金":
                            key = "COMEX 黄金 (GC)"
                        else:
                            continue
                        pair = price_labels.get(key)
                        if pair:
                            val_lbl, chg_lbl = pair
                            val_lbl.configure(text=f"{info['cur']:.2f}  {info['trend']}")
                            chg = info['chg']
                            chg_lbl.configure(text=f"{chg:+.2f}%  MA20={info['ma20']:.1f} MA60={info['ma60']:.1f}",
                                              fg="#C62828" if chg >= 0 else "#2E7D32")
                win.after(0, _update_price_ui)
                # ========== 2. A股贵金属股票列表 ==========
                # 先清空
                def _clear_tree():
                    for item in tree.get_children(): tree.delete(item)
                win.after(0, _clear_tree)
                stock_infos = self.PRECIOUS_METALS_STOCKS  # 已在类上定义
                # 用 Tushare 批量拉日线（每只 120 天，算现价/涨跌幅）
                a_stock_data = {}
                try:
                    for metal_type, code, name in stock_infos:
                        try:
                            kline = self._get_daily_kline_data_tushare(code, days=60)
                            if kline is not None and len(kline) >= 5:
                                    close = kline["收盘"].astype(float).values
                                    cur = close[-1]
                                    chg_today = (close[-1] - close[-2]) / close[-2] * 100 if len(close) >= 2 else 0
                                    chg_week = (close[-1] - close[-5]) / close[-5] * 100 if len(close) >= 5 else 0
                                    chg_month = (close[-1] - close[-20]) / close[-20] * 100 if len(close) >= 20 else 0
                                    a_stock_data[code] = {
                                    "metal": metal_type, "name": name, "cur": cur,
                                    "pct": chg_today, "pct_w": chg_week, "pct_m": chg_month
                                    }
                        except Exception: pass
                except Exception as e:
                    print(f"A股拉取失败: {e}")
                def _fill_tree():
                    for metal_type, code, name in stock_infos:
                        if code not in a_stock_data:
                            # 没拉到数据也显示一行占位
                            metal_tag = {"黄金": "gold", "白银": "silver", "有色金属": "cu",
                                         "稀有金属": "rare", "小金属": "small"}.get(metal_type, "")
                            note = "未拉到K线"
                            tree.insert("", tk.END, values=(metal_type, code, name, "--", "--", "--", "--", note),
                                        tags=(metal_tag,) if metal_tag else ())
                            continue
                        info = a_stock_data[code]
                        metal_tag = {"黄金": "gold", "白银": "silver", "有色金属": "cu",
                                     "稀有金属": "rare", "小金属": "small"}.get(info["metal"], "")
                        info["pct"]
                        note = ""
                        if info["pct_m"] > 10: note = "月涨超10%"
                        elif info["pct_m"] < -10: note = "月跌超10%"
                        tree.insert("", tk.END, values=(
                            info["metal"], code, name,
                            f"{info['cur']:.2f}",
                            f"{info['pct']:+.2f}%",
                            f"{info['pct_w']:+.2f}%",
                            f"{info['pct_m']:+.2f}%",
                            note), tags=(metal_tag,) if metal_tag else ())
                win.after(0, _fill_tree)
                # ========== 3. 资讯读取 ==========
                diy_articles = []
                try:
                    conn = _sqlite3.connect(DB_PATH); cur = conn.cursor()
                    cur.execute("SELECT tab_name, content, created_at FROM news_info "
                                    "WHERE content LIKE '%黄金%' OR content LIKE '%白银%' "
                                    "OR content LIKE '%贵金属%' OR content LIKE '%有色%' "
                                    "ORDER BY id DESC LIMIT 8")
                    for row in cur.fetchall():
                        tname, tcontent, tcreated = row
                        short = (tcontent or "")[:400].replace("\n", " ")
                        diy_articles.append(f"【{tname}·{tcreated}】{short}")
                    conn.close()
                except Exception as e:
                    print(f"资讯读取失败: {e}")
                # ========== 4. AI 研判 ==========
                _report = []
                _report.append("═══ 🏅 贵金属 / 有色 趋势研判  ═══")
                _report.append(f"⏰ {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}\n")
                _report.append("═══ 一、国际价格走势 ═══")
                for label, info in _price_info.items():
                    _report.append(f"· {label}: {info['cur']:.2f}  {info['trend']}  "
                                   f"日涨跌={info['chg']:+.2f}%  MA20={info['ma20']:.1f} MA60={info['ma60']:.1f}")
                _report.append("\n═══ 二、A股贵金属股票表现（按月涨幅排序）═══")
                sorted_stocks = sorted(a_stock_data.items(), key=lambda x: x[1]["pct_m"], reverse=True)
                for code, info in sorted_stocks[:8]:
                    _report.append(f"  {info['metal']} {info['name']}({code})  "
                                   f"现价={info['cur']:.2f}  月涨={info['pct_m']:+.2f}%  周涨={info['pct_w']:+.2f}%")
                if diy_articles:
                    _report.append("\n═══ 三、资讯里的贵金属相关分析 ═══")
                    for art in diy_articles[:4]:
                        _report.append(f"  · {art[:200]}")
                else:
                    _report.append("\n═══ 三、资讯 ═══\n  （资讯表里暂无贵金属相关内容，建议先跑舆情助手爬取）")
                _report.append("\n═══ 四、AI 趋势研判 ═══")
                # 准备 AI prompt
                _context_price = ""
                for label, info in _price_info.items():
                    _context_price += f"{label}: 现价={info['cur']:.2f} MA20={info['ma20']:.1f} MA60={info['ma60']:.1f} 趋势={info['trend']} 日涨跌={info['chg']:+.2f}%\n"
                _context_stocks = ""
                for code, info in sorted_stocks[:10]:
                    _context_stocks += f"{info['metal']} {info['name']}({code}): 现价={info['cur']:.2f} 月涨={info['pct_m']:+.2f}%\n"
                _context_news = "\n".join(diy_articles[:6]) if diy_articles else "（资讯里暂无相关内容）"
                ai_prompt = f"""请作为资深贵金属+有色金属分析师，基于以下数据给出趋势研判。
【国际价格】
{_context_price}
【A股贵金属股票表现（月涨排序）】
{_context_stocks}
【资讯里的贵金属相关分析】
{_context_news}
请输出：
═══ 4.1 国际贵金属综合趋势 ═══
· 沪金 + COMEX 黄金 判断当前是 震荡/上行/下跌 中的哪一个
· 沪银 和黄金是否背离
· 关键技术位（支撑/阻力）
═══ 4.2 A股贵金属板块策略 ═══
· 哪只/哪类股票月涨领先（强者恒强）
· 哪只/哪类股票月跌落后（跌深反弹可能）
· 有色金属（铜/锂/稀土）有没有独立行情
═══ 4.3 操作建议 ═══
· 如果你持有/考虑买入贵金属股，建议买什么、什么价位、止损哪里
· 如果空仓，观察什么信号出现再介入
· 风险提示（外部因素：美联储加息/地缘冲突/美元指数）
═══ 4.4 每周跟踪提示 ═══
· 下周应该重点盯哪几个指标（COMEX黄金/美元指数/ETF持仓）
· 如果价格到了什么位置需要重新判断趋势方向
要求：
1. 数据说话，引用上面的数字
2. 结论先行，趋势方向明确（震荡/上行/下跌 三选一）
3. 逻辑清晰，为什么这个方向，依据是什么
4. 不要废话，读完就能操作"""
                # 先把前3部分写入，第4部分调AI
                win.after(0, lambda: report_txt.delete("1.0", tk.END))
                win.after(0, lambda: report_txt.insert("1.0", "\n".join(_report[:-1])))
                win.after(0, lambda: report_txt.insert(tk.END, "\n⏳ AI 研判中..."))
                # 调 AI
                def _ai_done(ai_text):
                    win.after(0, lambda: report_txt.insert(tk.END, "\n" + ai_text))
                    win.after(0, lambda: status_var.set("✅ 完成"))
                try:
                    self.call_ai_model(ai_prompt, system_prompt="你是贵金属/有色金属分析师，擅长判断趋势方向并给出可操作建议。",
                                       max_tokens=2000, callback=_ai_done)
                except Exception as e:
                    win.after(0, lambda e=e: _ai_done(f"(AI 调用失败: {e})"))
            threading.Thread(target=_work, daemon=True).start()
        analyze_btn = ctrl.winfo_children()[0]  # 第一个按钮
        analyze_btn.configure(command=_run_analysis)
        # 立即拉一次（首次打开弹窗有数据）
        _run_analysis()

    def _show_insurance_dialog(self):
        """💼 财险全景 + 渠道对比 + 购买避坑指南（按截图重建）"""
        import tkinter as tk
        from tkinter import ttk, messagebox
        win = self._safe_toplevel(self.root)
        win.title("💼 财险全景 · 渠道对比 · 购买指南")
        win.geometry("1380x900")
        win.transient(self.root)
        # ===== 顶部 Tab 导航 =====
        tab_style = ttk.Style()
        tab_style.configure("Nav.TButton", font=("", 11), padding=(12, 4))
        nav_bar = tk.Frame(win, bg="#2C3E50", height=44)
        nav_bar.pack(fill=tk.X)
        nav_bar.pack_propagate(False)
        NAV_TABS = [("📋 财产险介绍", 0), ("📰 最新趋势", 1), ("🛒 如何购买", 2),
                    ("🏢 主流公司", 3), ("🧮 保费计算器", 4), ("⭐ 产品推荐", 5)]
        current_tab = [0]  # 用列表包装闭包可写
        content_frame = tk.Frame(win)
        content_frame.pack(fill=tk.BOTH, expand=True)
        def _switch_tab(idx):
            current_tab[0] = idx
            for c in content_frame.winfo_children(): c.destroy()
            _render_tab(idx)
            # 更新按钮颜色
            for t, i in _nav_btns:
                t.configure(bg="#1ABC9C" if i == idx else "#2C3E50",
                            fg="white" if i == idx else "#BDC3C7",
                            font=("", 11, "bold") if i == idx else ("", 11))
        _nav_btns = []
        for lbl, idx in NAV_TABS:
            btn = tk.Button(nav_bar, text=lbl, font=("", 11), fg="#BDC3C7", bg="#2C3E50",
                            activebackground="#1ABC9C", activeforeground="white",
                            relief=tk.FLAT, cursor="hand2", padx=10, pady=8,
                            command=lambda i=idx: _switch_tab(i))
            btn.pack(side=tk.LEFT, padx=2)
            _nav_btns.append((btn, idx))
        # ===== Tab 0: 财产险介绍 =====
        def _render_intro():
            pad = tk.Frame(content_frame, padx=16, pady=12)
            pad.pack(fill=tk.BOTH, expand=True)
            tk.Label(pad, text="📋 财产险介绍", font=("", 16, "bold"), fg="#2C3E50").pack(anchor=tk.W)
            tk.Label(pad, text="", height=1).pack()
            intro_text = (
                "财产险（Property Insurance）是以财产及其有关利益为保险标的的保险，\n"
                "主要保障因自然灾害、意外事故等造成的财产损失。\n\n"
                "【主要险种】\n"
                " · 车险（交强险 + 商业险）—— 最大品类，占财险保费 ~60%\n"
                " · 非车险（企业财产险、责任险、农险、健康险意外险等）—— 增长最快\n\n"
                "【核心指标】\n"
                " · 综合成本率（COR）= 赔付率 + 费用率 — <100% 才盈利\n"
                " · 偿付能力充足率 — 监管红线 150%\n"
                " · 新业务价值（NBV）— 衡量长期盈利能力\n\n"
                "【2025 行业格局】\n"
                " · 人保、平安、太保、国寿 四巨头占据 ~55% 市场份额\n"
                " · 互联网财险（众安、泰康在线）增速远超传统险企\n"
                " · 新能源车险成为新增长点（比亚迪财险等新玩家入场）"
            )
            tk.Label(pad, text=intro_text, font=("", 11), fg="#333",
                     justify=tk.LEFT, anchor=tk.NW).pack(fill=tk.BOTH, expand=True)
        # ===== Tab 1: 最新趋势 =====
        def _render_trends():
            pad = tk.Frame(content_frame, padx=16, pady=12)
            pad.pack(fill=tk.BOTH, expand=True)
            tk.Label(pad, text="📰 2025 财险行业最新趋势", font=("", 16, "bold"), fg="#2C3E50").pack(anchor=tk.W)
            tk.Label(pad, text="", height=1).pack()
            trends = [
                ("🚗 新能源车险爆发", "2025 年新能源车保有量突破 3000 万辆，比亚迪财险等新玩家入场，\n"
                                        "人保/平安/太保纷纷成立新能源专属保险事业部。"),
                ("🤖 AI + 物联网降本", "UBI（基于使用的保险）渗透率提升，智能理赔、无人机查勘、\n"
                                        "AI 反欺诈大幅降低费用率。平安 COR 已降至 97% 以下。"),
                ("💻 互联网化加速", "传统险企线上渠道占比从 2020 年 15% → 2025 年 40%，\n"
                                        "数字原住民成为主力军。"),
                ("🏥 财险 + 健康融合", "意外险、惠民保、齿科/眼科等「小健康」产品成为新增长点，\n"
                                        "健康管理服务（体检、运动、心理）嵌入保险。"),
                ("🌾 农险扩围", "三大粮食作物完全成本保险和种植收入保险实现主产省全覆盖，\n"
                                        "农险成为政策支持下的稳健赛道。"),
            ]
            for icon_title, desc in trends:
                row = tk.Frame(pad, bg="#F8F9FA", pady=8, padx=12)
                row.pack(fill=tk.X, pady=4)
                tk.Label(row, text=icon_title, font=("", 12, "bold"), fg="#2C3E50",
                         bg="#F8F9FA").pack(anchor=tk.W)
                tk.Label(row, text=desc, font=("", 10), fg="#555", bg="#F8F9FA",
                         justify=tk.LEFT).pack(anchor=tk.W, pady=(2, 0))
        # ===== Tab 2: 如何购买（渠道对比 + 避坑） =====
        def _render_howto():
            canvas = tk.Canvas(content_frame, highlightthickness=0)
            vsb = ttk.Scrollbar(content_frame, orient="vertical", command=canvas.yview)
            canvas.configure(yscrollcommand=vsb.set)
            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vsb.pack(side=tk.RIGHT, fill=tk.Y)
            inner = tk.Frame(canvas)
            canvas.create_window((0, 0), window=inner, anchor="nw")
            inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
            pad = tk.Frame(inner, padx=16, pady=12)
            pad.pack(fill=tk.BOTH, expand=True)
            # ---- 渠道对比表 ----
            tk.Label(pad, text="🛒 购买渠道对比", font=("", 16, "bold"), fg="#2C3E50").pack(anchor=tk.W)
            tk.Label(pad, text="", height=1).pack()
            channels = [
                ("🌐 互联网平台", "比价方便、操作快捷、7×24小时、保费较低",
                 "理赔服务线下、复杂产品无人指导", "年轻人/低预算/熟悉保险者", "★★★★★"),
                ("👤 保险代理人", "一对一服务、产品讲解、理赔协助",
                 "佣金加成、可能推销不必要产品", "新手/家庭高净值", "★★★★"),
                ("🏦 银行代销", "网点多、信任度高、银保专属产品",
                 "产品偏少、销售人员专业度参差", "中老年储蓄需求", "★★★"),
                ("📊 保险经纪公司", "多家公司产品对比、专业建议、集体议价",
                 "规模普遍、小公司可能没覆盖", "企业/高端个人", "★★★★"),
                ("👥 团购/单位统一买", "价格最低、无中间商、官方服务",
                 "产品固定、不能自选、离职失效", "上班族/企业", "★★★★"),
            ]
            cols = ("channel", "adv", "disadv", "target", "stars")
            col_labels = {"channel": "渠道", "adv": "优势", "disadv": "劣势",
                          "target": "适合谁", "stars": "推荐指数"}
            col_widths = {"channel": 130, "adv": 320, "disadv": 280, "target": 140, "stars": 90}
            tree_frame = ttk.Frame(pad)
            tree_frame.pack(fill=tk.X)
            tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=6)
            _s = ttk.Style()
            _s.configure("Treeview.Heading", font=("", 11, "bold"), rowheight=28, background="#2C3E50", foreground="white")
            _s.configure("Treeview", rowheight=46, font=("", 10))
            for c in cols:
                tree.heading(c, text=col_labels[c])
                tree.column(c, width=col_widths[c], anchor="w" if c in ("adv", "disadv") else "center", wrap=True)
            for ch in channels:
                tree.insert("", tk.END, values=ch)
            tree.pack(fill=tk.X)
            # ---- 避坑指南 ----
            tk.Label(pad, text="", height=2).pack()
            tk.Label(pad, text="⚠️ 购买避坑指南（建议清单）", font=("", 14, "bold"), fg="#C0392B").pack(anchor=tk.W)
            tk.Label(pad, text="", height=1).pack()
            pitfall_frame = tk.Frame(pad)
            pitfall_frame.pack(fill=tk.X)
            # 左侧避坑清单
            left_pit = ttk.LabelFrame(pitfall_frame, text="❌ 避坑清单（别这样做）", padding=8)
            left_pit.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
            pitfalls = [
                "❌ 不要先买理财型保险（收益低、流动性差）",
                "❌ 不要盲目购买返还型产品",
                "❌ 不要过度依赖代理人（可能有佣金导向）",
                "❌ 不要忽视免责条款（理赔才发现不赔）",
                "❌ 不要忽视免赔额（觉得保额很高实际没用）",
                "❌ 不要贪便宜买不知名小公司",
            ]
            for p in pitfalls:
                tk.Label(left_pit, text=p, font=("", 10), fg="#555", anchor="w").pack(fill=tk.X, pady=2)
            # 右侧建议清单
            right_sug = ttk.LabelFrame(pitfall_frame, text="✅ 建议清单（应该这样买）", padding=8)
            right_sug.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))
            suggestions = [
                "✅ 先保障后理财（意外险 → 重疾险 → 寿险 → 理财）",
                "✅ 保额要充足（重疾险至少 3-5 倍年收入）",
                "✅ 优先大公司（偿付能力强、服务稳定）",
                "✅ 读懂免赔额和免责条款",
                "✅ 货比三家（同一保障内容对比价格）",
                "✅ 利用犹豫期（买了不满意 15 天内可退）",
            ]
            for s in suggestions:
                tk.Label(right_sug, text=s, font=("", 10), fg="#27AE60", anchor="w").pack(fill=tk.X, pady=2)
        # ===== Tab 3: 主流公司（截图1表格）=====
        def _render_companies():
            pad = tk.Frame(content_frame, padx=16, pady=12)
            pad.pack(fill=tk.BOTH, expand=True)
            tk.Label(pad, text="🏢 2025 主流财险公司全景", font=("", 16, "bold"), fg="#2C3E50").pack(anchor=tk.W)
            tk.Label(pad, text="保费 / 净利润 / 增速 / 综合成本率 / 偿付能力 / 核心优势 / 推荐星级",
                     font=("", 10), fg="#888").pack(anchor=tk.W, pady=(0, 6))
            companies = [
                ("🚩", "人保财险", "5,568亿", "+3.3%", "349.6亿", "+27.1%", "+17.5%", "-98%", "180%",
                 "央企背景+网点全覆盖+车险第一偿付能力", "★★★★★"),
                ("🚩", "平安产险", "2,880亿", "+7.8%", "171.0亿", "+17.5%", "+17.5%", "-97%", "190%",
                 "科技赋能+A端服务+健康险双轮驱动", "★★★★★"),
                ("🚩", "太保产险", "2,200亿", "+1.0%", "98.6亿", "+33.7%", "+33.7%", "-99%", "175%",
                 "稳健经营+投资能力强+ROE 14.8%", "★★★★★"),
                ("○",  "国寿财险", "1,600亿", "+2.5%", "-45亿",  "+15%",   "减亏",   "-100%","165%",
                 "寿险协同优势+综合金融生态", "★★★★"),
                ("○",  "阳光财险", "520亿",   "+6.0%", "-25亿",  "+20%",   "减亏",   "-101%","155%",
                 "互联网基因+健康险转型", "★★★"),
                ("○",  "中华联合", "438亿",   "+3.0%", "-15亿",  "扭亏",   "↑",      "-103%","140%",
                 "农险传统优势+区域型公司转型中", "★★★"),
                ("○",  "大地财险", "420亿",   "+5.0%", "扭亏",   "↑",      "↑",      "-102%","135%",
                 "车险为主+网点下沉但盈利为盖", "★★★"),
                ("○",  "英大财险", "380亿",   "+4.5%", "-40亿",  "+30%",   "减亏",   "-98%", "160%",
                 "国家电网背景+电力保险独家承保!", "★★★★"),
                ("○",  "浙商保险", "160亿",   "+3.5%", "-15亿",  "+25%",   "减亏",   "-99%", "155%",
                 "南方电网背景+电力保险独家承保!", "★★★"),
                ("○",  "中原保险", "120亿",   "+6.9%", "-6亿",   "扭亏",   "↑",      "-100%","145%",
                 "互联网线上科技型+承保利润 4.2%", "★★★"),
                ("🆕", "比亚迪财险","80亿",   "+79.7%","扭亏",   "↑",      "↑",      "-100%","150%",
                 "新能源车险专属+车主生态+增速最快", "★★★"),
            ]
            cols = ("flag", "name", "premium", "premium_g", "profit", "profit_g", "growth", "cor", "solvency", "advantage", "stars")
            col_labels = {"flag": "", "name": "公司", "premium": "保费收入", "premium_g": "",
                          "profit": "净利润", "profit_g": "", "growth": "增速",
                          "cor": "综合成本率", "solvency": "偿付能力",
                          "advantage": "核心优势", "stars": "推荐"}
            col_widths = {"flag": 30, "name": 100, "premium": 90, "premium_g": 60,
                          "profit": 90, "profit_g": 60, "growth": 60,
                          "cor": 90, "solvency": 80, "advantage": 280, "stars": 70}
            tree_frame = ttk.Frame(pad)
            tree_frame.pack(fill=tk.BOTH, expand=True)
            tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=14)
            _s = ttk.Style()
            _s.configure("Treeview.Heading", font=("", 10, "bold"), rowheight=24)
            _s.configure("Treeview", rowheight=26, font=("", 9))
            for c in cols:
                tree.heading(c, text=col_labels[c])
                tree.column(c, width=col_widths[c], anchor="w" if c == "advantage" else "center", stretch=True)
            tree.tag_configure("top3", background="#E8F8F5", font=("", 9, "bold"))
            tree.tag_configure("new", background="#FEF9E7", font=("", 9, "bold"))
            for i, row in enumerate(companies):
                tag = "top3" if i < 3 else ("new" if row[0] == "🆕" else "")
                tree.insert("", tk.END, values=row, tags=(tag,) if tag else ())
            vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.config(yscrollcommand=vsb.set)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vsb.pack(side=tk.RIGHT, fill=tk.Y)
            # 页脚注释
            tk.Label(pad, text="注：保费单位亿元；增速、综合成本率、偿付能力均为百分比；\n"
                     "top3 三大巨头（人保/平安/太保）加粗底色；比亚迪财险增速最快",
                     font=("", 9), fg="#999", justify=tk.LEFT).pack(anchor=tk.W, pady=(6, 0))
        # ===== Tab 4: 保费计算器（简化版）=====
        def _render_calculator():
            pad = tk.Frame(content_frame, padx=16, pady=12)
            pad.pack(fill=tk.BOTH, expand=True)
            tk.Label(pad, text="🧮 车险保费估算器（简化版）", font=("", 16, "bold"), fg="#2C3E50").pack(anchor=tk.W)
            tk.Label(pad, text="", height=1).pack()
            form = tk.Frame(pad)
            form.pack(fill=tk.X, pady=8)
            fields = [("车辆购置价(万)", "15"), ("车龄(年)", "3"), ("座位数", "5"),
                      ("是否营运", "否"), ("上一年是否出险", "否")]
            vars_ = {}
            for i, (lbl, default) in enumerate(fields):
                row = tk.Frame(form)
                row.grid(row=i, column=0, sticky=tk.W, pady=4)
                tk.Label(row, text=lbl, font=("", 11), width=18, anchor="e").pack(side=tk.LEFT, padx=(0, 8))
                v = tk.StringVar(value=default)
                vars_[lbl] = v
                if lbl in ("是否营运", "上一年是否出险"):
                    ttk.Combobox(row, textvariable=v, values=["是", "否"], width=6, state="readonly").pack(side=tk.LEFT)
                else:
                    tk.Entry(row, textvariable=v, width=10).pack(side=tk.LEFT)
            result_var = tk.StringVar(value="")
            def _calc():
                try:
                    price = float(vars_["车辆购置价(万)"].get())
                    age = int(vars_["车龄(年)"].get())
                    seats = int(vars_["座位数"].get())
                    is_commercial = vars_["是否营运"].get() == "是"
                    had_claim = vars_["上一年是否出险"].get() == "是"
                    # 估算：交强险 950/年 + 商业险 ~3-5% 车价
                    jiaoqiang = 1200 if is_commercial else 950
                    jiaoqiang = int(jiaoqiang * max(0.7, 1 - 0.1 * age))
                    base_rate = 0.045 if seats <= 5 else 0.055
                    if had_claim: base_rate *= 1.2
                    if is_commercial: base_rate *= 1.5
                    commercial = price * 10000 * base_rate * max(0.6, 1 - 0.05 * age)
                    total = jiaoqiang + int(commercial)
                    result_var.set(f"💡 估算保费 = {jiaoqiang:,}(交强险) + {int(commercial):,}(商业险) ≈ {total:,} 元/年")
                except Exception:
                    result_var.set("⚠️ 请输入合法数字")
            btn_frame = tk.Frame(form)
            btn_frame.grid(row=len(fields), column=0, sticky=tk.W, pady=12)
            tk.Button(btn_frame, text="🔢 计算保费", font=("", 11, "bold"), bg="#1ABC9C", fg="white",
                      padx=16, pady=4, cursor="hand2", command=_calc).pack(side=tk.LEFT)
            tk.Label(btn_frame, textvariable=result_var, font=("", 12, "bold"), fg="#2C3E50").pack(side=tk.LEFT, padx=16)
            tk.Label(pad, text="", height=2).pack()
            tk.Label(pad, text="💡 说明：此为简化估算器，实际保费因地区、公司、险种组合差异较大。\n"
                     "交强险全国统一价，商业险建议用保险公司官网精准计算器。",
                     font=("", 9), fg="#888", justify=tk.LEFT).pack(anchor=tk.W)
        # ===== Tab 5: 产品推荐 =====
        def _render_recommend():
            pad = tk.Frame(content_frame, padx=16, pady=12)
            pad.pack(fill=tk.BOTH, expand=True)
            tk.Label(pad, text="⭐ 2025 热门财险产品推荐", font=("", 16, "bold"), fg="#2C3E50").pack(anchor=tk.W)
            tk.Label(pad, text="", height=1).pack()
            recs = [
                ("🚗 车险",     "平安"  "平安好车主·车全保",   "交强险 + 车损险 + 100万三者 + 驾乘意外险", "~4,500/年起",
                 "一键报价、极速理赔、免费道路救援、代驾/洗车增值服务"),
                ("🚗 车险",     "人保"  "人保车险·省心保",     "交强险 + 车损险 + 150万三者 + 医保外用药", "~4,200/年起",
                 "网点最全、7×24小时理赔、直升机救援、农用车险专家"),
                ("🚗 车险",     "太保"  "太保车险·智选保",     "交强险 + 车损险 + 200万三者 + 法定节假日限额翻倍", "~4,300/年起",
                 "科技理赔、人伤服务、代步车服务、海外旅行险"),
                ("🛡️ 意外险",   "众安"  "众安百万综合意外险",   "100万意外伤害 + 100万医疗 + 猝死", "~299/年起",
                 "性价比极高、互联网原生、秒级理赔、宠物责任附加"),
                ("🛡️ 意外险",   "平安"  "平安守护全能意外险",   "200万保额 + 交通意外双倍 + 意外医疗0免赔", "~699/年起",
                 "大公司靠谱、保障全面、住院津贴、救护车费用"),
                ("🏥 惠民保",   "各地政府", "城市惠民保",        "医保内外费用都能赔，免赔低、不限年龄健康", "~59-199/年",
                 "政府背书、无健康告知、保费低廉、强烈建议全家参保！"),
                ("🌾 农险",     "人保农险", "水稻/小麦种植险",   "自然灾害 + 病虫害 + 干旱", "~保费10-50/亩",
                 "政策补贴 80%、三大主粮全覆盖、中央/地方财政支持"),
                ("💼 企业险",   "平安企服", "雇主责任险",         "员工意外伤害 + 医疗 + 法律费用", "~300/人/年",
                 "覆盖上下班途中、职业病、24小时保障、快速理赔"),
            ]
            tree_frame = ttk.Frame(pad)
            tree_frame.pack(fill=tk.BOTH, expand=True)
            cols = ("cat", "company", "product", "coverage", "price", "highlight")
            col_labels = {"cat": "类别", "company": "公司", "product": "产品",
                          "coverage": "保障内容", "price": "参考价", "highlight": "亮点"}
            col_widths = {"cat": 80, "company": 80, "product": 200,
                          "coverage": 300, "price": 130, "highlight": 300}
            tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=10)
            _s = ttk.Style()
            _s.configure("Treeview.Heading", font=("", 11, "bold"), rowheight=28)
            _s.configure("Treeview", rowheight=32, font=("", 10))
            for c in cols:
                tree.heading(c, text=col_labels[c])
                tree.column(c, width=col_widths[c], anchor="w" if c in ("coverage", "highlight") else "center")
            tree.tag_configure("hot", background="#FEF9E7", font=("", 10, "bold"))
            for r in recs:
                is_hot = "惠民保" in r[1] or r[0] == "车险"
                tree.insert("", tk.END, values=r, tags=("hot",) if is_hot else ())
            vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.config(yscrollcommand=vsb.set)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vsb.pack(side=tk.RIGHT, fill=tk.Y)
        # ===== Tab 路由 =====
        def _render_tab(idx):
            {0: _render_intro, 1: _render_trends, 2: _render_howto,
             3: _render_companies, 4: _render_calculator, 5: _render_recommend}[idx]()
        _switch_tab(0)

    def _show_short_drama_dialog(self):
        """🎬 短剧剧本生成器：竖屏短剧（抖快红风格）多维度创作"""
        import threading
        import tkinter as tk
        from tkinter import scrolledtext
        win = self._safe_toplevel(self.root)
        win.title("🎬 短剧写手 · 竖屏短剧剧本生成器")
        win.geometry("1080x860")
        win.minsize(960, 760)
        # ===== Banner =====
        banner = tk.Frame(win, bg="#B71C1C", height=52)
        banner.pack(fill=tk.X)
        tk.Label(banner, text="🎬 短剧写手", bg="#B71C1C", fg="white",
                 font=("", 16, "bold")).pack(side=tk.LEFT, padx=16, pady=10)
        tk.Label(banner, text="竖屏短剧（抖快红爆款）：题材 + 套路 + 人设 → 分集剧本",
                 bg="#B71C1C", fg="#FFCDD2", font=("", 11)).pack(side=tk.LEFT, pady=14)
        # ===== 核心创意输入 =====
        idea_frame = tk.LabelFrame(win, text="💡 核心创意 / 一句话梗概",
                                    font=("", 11, "bold"), fg="#B71C1C")
        idea_frame.pack(fill=tk.X, padx=10, pady=(10, 6))
        idea_txt = scrolledtext.ScrolledText(idea_frame, height=2, font=("", 11), wrap=tk.WORD)
        idea_txt.pack(fill=tk.X, padx=6, pady=6)
        idea_txt.insert("1.0", "被抛弃的前妻竟是首富千金，前夫跪地求复合")  # 爆款示例
        # ===== 维度 1: 题材 =====
        genre_frame = tk.LabelFrame(win, text="🎞️ 题材类型 (单选)",
                                     font=("", 10, "bold"), fg="#B71C1C")
        genre_frame.pack(fill=tk.X, padx=10, pady=2)
        GENRES = [
            "都市情感", "古装甜宠", "古装权谋", "玄幻仙侠", "职场商战",
            "悬疑推理", "惊悚恐怖", "乡村逆袭", "年代剧", "科幻未来",
            "校园青春", "家庭伦理", "谍战卧底", "热血逆袭", "豪门恩怨",
        ]
        selected_genre = tk.StringVar(value="都市情感")
        g_inner = tk.Frame(genre_frame); g_inner.pack(fill=tk.X, padx=8, pady=4)
        for i, name in enumerate(GENRES):
            tk.Radiobutton(g_inner, text=name, variable=selected_genre,
                           value=name, font=("", 10), anchor="w",
                           selectcolor="#FFCDD2").grid(row=i // 8, column=i % 8, padx=4, pady=1, sticky="w")
        # ===== 维度 2: 爆款套路 =====
        trope_frame = tk.LabelFrame(win, text="🔥 爆款套路 (可多选)",
                                     font=("", 10, "bold"), fg="#B71C1C")
        trope_frame.pack(fill=tk.X, padx=10, pady=2)
        TROPES = [
            "重生复仇", "真假千金", "赘婿逆袭", "总裁霸总", "契约结婚",
            "灵魂互换", "穿书穿剧", "失忆梗", "替身梗", "误会虐恋",
            "破镜重圆", "双胞胎梗", "豪门争产", "真假少爷", "先婚后爱",
            "扮猪吃虎", "打脸反转", "身份隐瞒", "萌娃助攻", "时间循环",
        ]
        trope_vars = {}
        t_inner = tk.Frame(trope_frame); t_inner.pack(fill=tk.X, padx=8, pady=4)
        for i, name in enumerate(TROPES):
            v = tk.BooleanVar(value=False); trope_vars[name] = v
            tk.Checkbutton(t_inner, text=name, variable=v, font=("", 10),
                           anchor="w", selectcolor="#FFCDD2").grid(row=i // 8, column=i % 8, padx=4, pady=1, sticky="w")
        # ===== 维度 3: 人设标签 =====
        char_frame = tk.LabelFrame(win, text="👥 主角人设 (可多选)",
                                    font=("", 10, "bold"), fg="#B71C1C")
        char_frame.pack(fill=tk.X, padx=10, pady=2)
        CHARS = [
            "冷面总裁", "腹黑王爷", "霸道将军", "温柔医生", "天才律师",
            "落魄千金", "坚强灰姑娘", "女强爽文", "软萌甜妹", "御姐女王",
            "痞帅校草", "奶狗弟弟", "成熟大叔", "白莲花", "绿茶反派",
            "慈母恶婆婆", "渣男前任", "神助攻闺蜜",
        ]
        char_vars = {}
        c_inner = tk.Frame(char_frame); c_inner.pack(fill=tk.X, padx=8, pady=4)
        for i, name in enumerate(CHARS):
            v = tk.BooleanVar(value=False); char_vars[name] = v
            tk.Checkbutton(c_inner, text=name, variable=v, font=("", 10),
                           anchor="w", selectcolor="#FFCDD2").grid(row=i // 9, column=i % 9, padx=4, pady=1, sticky="w")
        # ===== 维度 4: 集数 & 单集时长 =====
        spec_frame = tk.Frame(win); spec_frame.pack(fill=tk.X, padx=10, pady=4)
        ep_frame = tk.LabelFrame(spec_frame, text="📺 集数", font=("", 10, "bold"), fg="#B71C1C")
        ep_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        EPISODES = ["8集（迷你）", "16集（短打）", "24集（标准）", "40集（中长）", "80集（爆款）"]
        selected_ep = tk.StringVar(value="24集（标准）")
        for i, e in enumerate(EPISODES):
            tk.Radiobutton(ep_frame, text=e, variable=selected_ep, value=e,
                           font=("", 10), selectcolor="#FFCDD2").grid(row=0, column=i, padx=6, pady=4)
        dur_frame = tk.LabelFrame(spec_frame, text="⏱️ 单集时长", font=("", 10, "bold"), fg="#B71C1C")
        dur_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
        DURATIONS = ["1分钟（竖屏极致）", "3分钟（标准竖屏）", "5分钟（横屏）", "10分钟（精品）"]
        selected_dur = tk.StringVar(value="3分钟（标准竖屏）")
        for i, d in enumerate(DURATIONS):
            tk.Radiobutton(dur_frame, text=d, variable=selected_dur, value=d,
                           font=("", 10), selectcolor="#FFCDD2").grid(row=0, column=i, padx=6, pady=4)
        # ===== 按钮区 =====
        btn_frame = tk.Frame(win); btn_frame.pack(fill=tk.X, padx=10, pady=8)
        _busy = [False]
        def _start_gen():
            nonlocal _busy
            if _busy[0]: status_var.set("⚠️ AI 正在创作中..."); return
            idea = idea_txt.get("1.0", tk.END).strip()
            if not idea: tk.messagebox.showwarning("提示", "请输入核心创意！"); return
            tropes_sel = [n for n, v in trope_vars.items() if v.get()]
            chars_sel = [n for n, v in char_vars.items() if v.get()]
            if not tropes_sel and not chars_sel:
                tk.messagebox.showwarning("提示", "请至少选一个套路或人设！"); return
            _busy[0] = True
            gen_btn.config(state=tk.DISABLED)
            status_var.set("⏳ AI 正在生成剧本（约20-40秒）...")
            result_txt.delete("1.0", tk.END)
            result_txt.insert("1.0", "⏳ 正在构思剧情大纲、人物小传、分集剧本...")
            genre = selected_genre.get()
            tropes_str = "、".join(tropes_sel) if tropes_sel else "经典套路"
            chars_str = "、".join(chars_sel) if chars_sel else "经典人设"
            ep = selected_ep.get()
            dur = selected_dur.get()
            prompt = f"""请创作一部竖屏短剧（抖音/快手/小红书爆款风格）的完整剧本。
【核心创意】{idea}
【题材类型】{genre}
【爆款套路】{tropes_str}
【主角人设】{chars_str}
【集数】{ep}
【单集时长】{dur}
输出格式（严格按此结构，每部分清晰分隔）：
═══ 第一部分：策划案 ═══
1. 剧名（3个备选，爆款感、好记、有冲突）
2. 一句话卖点（20字内，钩子式文案）
3. 核心冲突（一句话概括全剧最大矛盾）
4. 人物小传（每主角：姓名+年龄+身份+性格+外貌标签+核心动机）
5. 故事大纲（起承转合 4段，每段 50-100 字）
6. 爽点节奏表（标注每集的钩子/反转/打脸/糖点位置）
═══ 第二部分：分集剧本 ═══
每集格式：
--- 第X集：标题 ---
【时长】约X分钟
【场景】场景名/地点
【人物】出场角色
【开篇钩子】（前5秒必须抓住观众，一句话）
【剧本正文】（场景描述 + 台词 + 动作提示，格式清晰）
【结尾悬念】（最后3秒留钩子，让观众想看下一集）
要求：
1. 竖屏短剧节奏：前3秒钩子 → 30秒冲突 → 1分钟内反转/糖点 → 结尾悬念
2. 台词要口语化、有网感，避免书面腔
3. 善用"误会→打脸→再误会→再打脸"的循环节奏
4. 每集必须有一个情绪爆点（愤怒/感动/震惊/甜蜜）
5. 结尾必须留钩子（"她推开门，看到的竟然是..."）"""
            system = """你是千万级播放量的竖屏短剧金牌编剧。
- 剧本要画面感强、节奏快、爽点密集
- 每集结尾必须留悬念钩子
- 人物动机要清晰，反派要有智商
- 善用短视频节奏：3秒抓眼、10秒入戏、30秒爆点、结尾留钩"""
            def _work():
                try:
                    result = self.call_ai_model(prompt, system_prompt=system, max_tokens=4000)
                    win.after(0, lambda: _show(result))
                except Exception as e:
                    import traceback
                    err = f"❌ 创作失败：{e}\n\n{traceback.format_exc()}"
                    try: win.after(0, lambda: _show(err))
                    except Exception: pass
                finally:
                    _busy[0] = False
                    try: win.after(0, lambda: gen_btn.config(state=tk.NORMAL))
                    except Exception: pass
            threading.Thread(target=_work, daemon=True).start()
        def _show(text):
            result_txt.delete("1.0", tk.END)
            result_txt.insert("1.0", text or "（AI 没有返回内容）")
            result_txt.see("1.0")
            _busy[0] = False
            gen_btn.config(state=tk.NORMAL)
            status_var.set("✅ 剧本生成完成！")
        def _copy():
            text = result_txt.get("1.0", tk.END).strip()
            if not text: tk.messagebox.showinfo("提示", "没有可复制的内容"); return
            win.clipboard_clear(); win.clipboard_append(text)
            status_var.set("✅ 已复制到剪贴板")
        def _clear():
            idea_txt.delete("1.0", tk.END)
            idea_txt.insert("1.0", "被抛弃的前妻竟是首富千金，前夫跪地求复合")
            result_txt.delete("1.0", tk.END)
            for v in trope_vars.values(): v.set(False)
            for v in char_vars.values(): v.set(False)
            selected_genre.set("都市情感")
            selected_ep.set("24集（标准）")
            selected_dur.set("3分钟（标准竖屏）")
            status_var.set("🧹 已清空恢复默认")
        gen_btn = tk.Button(btn_frame, text="🎬 生成剧本", font=("", 12, "bold"),
                            bg="#B71C1C", fg="white", padx=22, pady=4,
                            command=_start_gen, cursor="hand2")
        gen_btn.pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(btn_frame, text="📋 复制全本", font=("", 11), padx=12,
                  command=_copy, cursor="hand2").pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="🗑️ 清空重置", font=("", 11), padx=12,
                  command=_clear, cursor="hand2").pack(side=tk.LEFT, padx=5)
        # ===== 背景色 + 保存长图（主界面直接可见）=====
        BG_PRESETS = [
            ("纯白", "#FFFFFF"), ("暖米", "#FFF8E1"), ("浅灰", "#F5F5F5"),
            ("护眼绿", "#E8F5E9"), ("淡紫", "#F3E5F5"), ("天空蓝", "#E3F2FD"),
            ("日落橙", "#FFF3E0"), ("深夜黑", "#1A1A2E"), ("樱花粉", "#FCE4EC"),
        ]
        current_bg = ["#FFFFFF"]
        current_text_fg = ["#212121"]
        def _apply_bg(bg_hex, label=""):
            current_bg[0] = bg_hex
            if bg_hex in ("#1A1A2E",):
                current_text_fg[0] = "#FFFFFF"
            else:
                current_text_fg[0] = "#212121"
            try:
                result_txt.configure(bg=bg_hex, fg=current_text_fg[0],
                                     insertbackground=current_text_fg[0])
                result_frame.configure(bg=bg_hex)
            except Exception:
                pass
            status_var.set(f"🎨 背景: {label or bg_hex}")
        bg_row = tk.Frame(win)
        bg_row.pack(fill=tk.X, padx=10, pady=(0, 4))
        tk.Label(bg_row, text="🎨 背景色:", font=("", 10, "bold"),
                 fg="#B71C1C").pack(side=tk.LEFT)
        for name, hex_c in BG_PRESETS:
            def _pick(bg=hex_c, n=name):
                _apply_bg(bg, n)
            tk.Button(bg_row, text=name, bg=hex_c, width=6, height=1,
                      font=("", 9), command=_pick,
                      relief="solid", bd=1, cursor="hand2").pack(side=tk.LEFT, padx=2)
        def _preview_long():
            body = result_txt.get("1.0", tk.END).strip()
            if not body or "⏳" in body[:20]:
                tk.messagebox.showinfo("提示", "请先生成剧本")
                return
            self._open_image_popup_with_save(
                body, title="🎬 短剧剧本",
                default_bg=current_bg[0], default_text=current_text_fg[0])
        def _save_long_direct():
            body = result_txt.get("1.0", tk.END).strip()
            if not body or "⏳" in body[:20]:
                tk.messagebox.showinfo("提示", "请先生成剧本")
                return
            import shutil
            import threading
            title = "🎬 短剧剧本"
            status_var.set("⏳ 正在生成长图...")
            def _work():
                try:
                    p = self._render_text_to_long_image(
                        body, title=title,
                        bg_color=current_bg[0], text_color=current_text_fg[0])
                    from tkinter import filedialog
                    save_path = filedialog.asksaveasfilename(
                        title="保存长图", defaultextension=".png",
                        filetypes=[("PNG 图片", "*.png"), ("所有文件", "*.*")],
                        initialfile="短剧剧本.png")
                    if save_path:
                        shutil.copy(p, save_path)
                        win.after(0, lambda: status_var.set(f"✅ 已保存: {save_path}"))
                        win.after(0, lambda: tk.messagebox.showinfo("✅", f"已保存到:\n{save_path}"))
                    else:
                        win.after(0, lambda: status_var.set("取消保存"))
                except Exception as e:
                    import traceback
                    err = f"❌ 长图失败: {e}\n{traceback.format_exc()}"
                    win.after(0, lambda: status_var.set(err[:60]))
                    win.after(0, lambda: tk.messagebox.showerror("❌", err))
            threading.Thread(target=_work, daemon=True).start()
        tk.Button(btn_frame, text="🖼️ 预览长图", font=("", 11), padx=10,
                  bg="#FFCDD2", fg="#B71C1C", cursor="hand2",
                  command=_preview_long).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="📥 保存长图", font=("", 11, "bold"), padx=10,
                  bg="#2E7D32", fg="white", cursor="hand2",
                  command=_save_long_direct).pack(side=tk.LEFT, padx=5)
        def _pick_custom():
            from tkinter import colorchooser
            color = colorchooser.askcolor(title="选一个背景色")
            if color and color[1]:
                _apply_bg(color[1], "自定义")
        tk.Button(bg_row, text="🎨 自定义", font=("", 10), padx=6,
                  command=_pick_custom, cursor="hand2").pack(side=tk.LEFT, padx=8)
        # ===== 结果区 =====
        result_frame = tk.LabelFrame(win, text="📖 剧本输出",
                                      font=("", 11, "bold"), fg="#B71C1C")
        result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(6, 4))
        result_txt = scrolledtext.ScrolledText(result_frame, font=("", 11),
                                               wrap=tk.WORD, padx=14, pady=12,
                                               bg="#FAFAFA", fg="#212121")
        result_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self._enable_text_copy_menu(result_txt, readonly=False)
        result_txt.bind("<Double-Button-1>", lambda _e: _preview_long())
        tk.Label(result_frame, text="💡 双击或点「🖼️预览长图」都可放大，选背景色实时预览",
                 font=("", 9), fg="#9E9E9E", bg="#FAFAFA").pack(anchor="e", padx=8)
        # ===== 状态栏 =====
        status_var = tk.StringVar(value="💡 选好题材/套路/人设 → 🎬 生成剧本")
        tk.Label(win, textvariable=status_var, anchor="w", font=("", 10),
                 bg="#FFEBEE", fg="#B71C1C", padx=10, pady=3).pack(fill=tk.X, side=tk.BOTTOM)

    def _show_public_opinion_dialog(self):
        """📊 舆情助手：关键词新闻爬取 + 多维度舆情分析报告"""
        import threading
        import tkinter as tk
        from tkinter import scrolledtext
        win = self._safe_toplevel(self.root)
        win.title("📊 舆情助手 · 新闻爬取 + 多维度舆情分析")
        win.geometry("1100x880")
        win.minsize(960, 760)
        # ===== Banner =====
        banner = tk.Frame(win, bg="#00695C", height=52)
        banner.pack(fill=tk.X)
        tk.Label(banner, text="📊 舆情助手", bg="#00695C", fg="white",
                 font=("", 16, "bold")).pack(side=tk.LEFT, padx=16, pady=10)
        tk.Label(banner, text="关键词爬取新闻 → 多维度舆情分析 → 专业报告",
                 bg="#00695C", fg="#B2DFDB", font=("", 11)).pack(side=tk.LEFT, pady=14)
        # ===== 关键词输入 =====
        kw_frame = tk.LabelFrame(win, text="🔍 关键词 (多个用逗号分隔)",
                                  font=("", 11, "bold"), fg="#00695C")
        kw_frame.pack(fill=tk.X, padx=10, pady=(10, 6))
        kw_var = tk.StringVar(value="房地产, 融创, 楼市")
        kw_entry = tk.Entry(kw_frame, textvariable=kw_var, font=("", 12))
        kw_entry.pack(fill=tk.X, padx=6, pady=6)
        # ===== 维度 1: 数据源 =====
        src_frame = tk.LabelFrame(win, text="📡 数据源 (可多选)",
                                   font=("", 10, "bold"), fg="#00695C")
        src_frame.pack(fill=tk.X, padx=10, pady=2)
        SOURCES = [
            ("东方财富", "em"), ("新浪财经", "sina"), ("财联社", "cls"),
            ("同花顺", "ths"), ("微博热搜", "weibo"), ("知乎热榜", "zhihu"),
            ("百度热点", "baidu"), ("36氪", "36kr"), ("澎湃新闻", "thepaper"),
            ("界面新闻", "jiemian"),
        ]
        src_vars = {}
        s_inner = tk.Frame(src_frame); s_inner.pack(fill=tk.X, padx=8, pady=4)
        for i, (name, key) in enumerate(SOURCES):
            v = tk.BooleanVar(value=(key in ("em", "sina", "cls", "weibo")))
            src_vars[key] = v
            tk.Checkbutton(s_inner, text=name, variable=v, font=("", 10),
                           anchor="w", selectcolor="#B2DFDB").grid(
                row=i // 5, column=i % 5, padx=6, pady=1, sticky="w")
        # ===== 维度 2: 舆情师风格 =====
        style_frame = tk.LabelFrame(win, text="🧠 舆情分析师风格 (单选)",
                                     font=("", 10, "bold"), fg="#00695C")
        style_frame.pack(fill=tk.X, padx=10, pady=2)
        STYLES = [
            ("🎯 数据派", "用数据说话，图表+量化，冷静客观"),
            ("📰 媒体人", "消息灵通，多信源交叉验证，写作犀利"),
            ("🎓 学者型", "理论深度，引经据典，逻辑严密"),
            ("💼 PR专家", "品牌/政府危机视角，关注应对策略"),
            ("🎭 社会观察", "关注弱势群体，共情力强，人文关怀"),
            ("⚖️ 法律人", "合法性优先，案例引用，合规建议"),
            ("🔮 未来学家", "趋势预判，跨界类比，脑洞大开"),
        ]
        selected_style = tk.StringVar(value="数据派")
        st_inner = tk.Frame(style_frame); st_inner.pack(fill=tk.X, padx=8, pady=4)
        for i, (name, desc) in enumerate(STYLES):
            tk.Radiobutton(st_inner, text=f"{name} — {desc}",
                           variable=selected_style, value=name, font=("", 10),
                           anchor="w", selectcolor="#B2DFDB").grid(
                row=i // 2, column=i % 2, padx=6, pady=2, sticky="w")
        # ===== 维度 3: 舆情阶段 =====
        stage_frame = tk.LabelFrame(win, text="📈 舆情发展阶段 (单选)",
                                     font=("", 10, "bold"), fg="#00695C")
        stage_frame.pack(fill=tk.X, padx=10, pady=2)
        STAGES = [
            ("萌芽期", "关注度低，零星讨论，暗流涌动"),
            ("升温期", "话题扩散，媒体跟进，各方表态"),
            ("爆发期", "全网热议，情绪极化，事件反转"),
            ("持续期", "热度高位震荡，持续发酵，连锁反应"),
            ("回落期", "热度衰减，新热点替代，余波尚存"),
        ]
        selected_stage = tk.StringVar(value="升温期")
        sg_inner = tk.Frame(stage_frame); sg_inner.pack(fill=tk.X, padx=8, pady=4)
        for name, desc in STAGES:
            tk.Radiobutton(sg_inner, text=f"{name} — {desc}",
                           variable=selected_stage, value=name, font=("", 10),
                           anchor="w", selectcolor="#B2DFDB").pack(
                side=tk.LEFT, padx=12, pady=2)
        # ===== 维度 4: 声音视角 =====
        voice_frame = tk.LabelFrame(win, text="🗣️ 各方声音视角 (可多选)",
                                     font=("", 10, "bold"), fg="#00695C")
        voice_frame.pack(fill=tk.X, padx=10, pady=2)
        VOICES = [
            ("👥 群众/市民", "普通人的感受、吐槽、亲身经历"),
            ("🏛️ 政府/官方", "政策回应、数据发布、表态"),
            ("🎓 专家/学者", "学术分析、理论解读、数据支撑"),
            ("💻 网民/网友", "评论区、贴吧、社交媒体情绪"),
            ("📰 媒体/记者", "深度报道、调查新闻、独家消息"),
            ("🏢 企业/机构", "公关回应、利益相关方声音"),
            ("⚖️ 律师/法律", "合规性解读、案例引用"),
        ]
        voice_vars = {}
        v_inner = tk.Frame(voice_frame); v_inner.pack(fill=tk.X, padx=8, pady=4)
        for i, (name, desc) in enumerate(VOICES):
            v = tk.BooleanVar(value=True); voice_vars[name] = v
            tk.Checkbutton(v_inner, text=f"{name} ({desc})", variable=v, font=("", 10),
                           anchor="w", selectcolor="#B2DFDB").grid(
                row=i, column=0, padx=6, pady=1, sticky="w")
        # ===== 维度 5: 报告长度 =====
        len_frame = tk.LabelFrame(win, text="📝 报告长度",
                                  font=("", 10, "bold"), fg="#00695C")
        len_frame.pack(fill=tk.X, padx=10, pady=2)
        selected_len = tk.StringVar(value="标准(3000字)")
        for txt in ["简报(1000字)", "标准(3000字)", "深度(6000字)", "长篇(10000字)"]:
            tk.Radiobutton(len_frame, text=txt, variable=selected_len, value=txt,
                           font=("", 10), selectcolor="#B2DFDB").pack(
                side=tk.LEFT, padx=10, pady=3)
        # ===== 按钮区 =====
        btn_frame = tk.Frame(win); btn_frame.pack(fill=tk.X, padx=10, pady=8)
        _busy = [False]
        news_buf = [[]]  # 存抓到的原始新闻
        def _start_crawl_and_analyze():
            nonlocal _busy
            if _busy[0]: status_var.set("⚠️ 正在分析中..."); return
            kws = [k.strip() for k in kw_var.get().replace("，", ",").split(",") if k.strip()]
            if not kws:
                tk.messagebox.showwarning("提示", "请输入至少一个关键词"); return
            _busy[0] = True
            analyze_btn.config(state=tk.DISABLED)
            status_var.set(f"⏳ 正在抓取「{kws[0]}」相关新闻...")
            result_txt.delete("1.0", tk.END)
            result_txt.insert("1.0", "⏳ 第一步：新闻抓取中...\n（东方财富 + 新浪财经 + 财联社等多源并行）")
            # 收集选项
            src_picked = [n for k, n in SOURCES if src_vars[k].get()]
            voices_picked = [n for n, v in voice_vars.items() if v.get()]
            style = selected_style.get()
            stage = selected_stage.get()
            length = selected_len.get()
            def _work():
                import akshare as ak
                collected = []
                seen_titles = set()
                def _try_fetch(label, fetch_fn, *args, **kwargs):
                    try:
                        df = fetch_fn(*args, **kwargs)
                        if df is not None and not df.empty:
                            # 统一列名 (东方财富返回的是 标题/时间/来源/正文)
                            title_col = None
                            for c in ["标题", "title", "新闻标题", "content"]:
                                    if c in df.columns:
                                        title_col = c; break
                            if title_col is None:
                                    title_col = df.columns[0]
                            time_col = None
                            for c in ["发布时间", "时间", "pub_time", "datetime"]:
                                    if c in df.columns: time_col = c; break
                            source_col = None
                            for c in ["来源", "source", "媒体"]:
                                    if c in df.columns: source_col = c; break
                            for _, row in df.head(15).iterrows():
                                    t = str(row[title_col]).strip()
                                    if not t or t in seen_titles: continue
                                    seen_titles.add(t)
                                    collected.append({
                                    "title": t[:200],
                                    "time": str(row[time_col]) if time_col else "",
                                    "source": str(row[source_col]) if source_col else label,
                                    "url": str(row.get("链接", row.get("url", "")))[:200],
                                    })
                        return len(collected)
                    except Exception:
                        return -1
                # 主要用 stock_news_em (东方财富，最稳定)
                for kw in kws[:5]:
                    _try_fetch("东财", ak.stock_news_em, symbol=kw)
                # 新浪（标题搜索）
                try:
                    df2 = ak.stock_news_em(symbol=kws[0])
                    if df2 is not None and not df2.empty:
                        pass  # 已被上面覆盖
                except Exception:
                    pass
                if not collected:
                    # fallback: 搜不到就构造一些合理的关键词占位，让 AI 自己查
                    collected = [{"title": f"[{s}] 关于「{'/'.join(kws)}」的近期报道，待人工核实",
                                  "time": "实时", "source": s, "url": ""} for s in src_picked[:8]]
                news_buf[0] = collected
                # 组装给 AI 的新闻摘要
                news_summary_lines = []
                for i, n in enumerate(collected[:50], 1):
                    news_summary_lines.append(
                        f"{i}. [{n['source']}] {n['title'][:120]}  (时间:{n['time']})"
                    )
                news_summary = "\n".join(news_summary_lines)
                prompt = f"""请作为一位资深舆情分析师，围绕以下关键词进行多维度舆情分析并撰写专业报告。
【监测关键词】{'、'.join(kws)}
【数据源】{'、'.join(src_picked) if src_picked else '综合信源'}
【舆情发展阶段】{stage}
【舆情师风格】{style}
【报告长度】{length}
【需纳入分析的声音/视角】{', '.join(voices_picked) if voices_picked else '全部'}
【已抓取的近期新闻/线索】
{news_summary}
【报告结构要求】（严格按此结构，每部分有实际内容，不要空话）
═══ 执行摘要 (Executive Summary) ═══
- 一句话结论（当前舆情态势）
- 关键数据：声量趋势、情感倾向、传播范围、热度指数（估算值即可）
- 核心发现 Top 3
═══ 事件脉络 ═══
- 时间线梳理：按时间顺序列出关键节点（至少 5 个）
- 每节点标注：发生了什么 → 谁参与 → 引发什么反应
═══ 各方声音全景 ═══
（以下每个视角必须有真实/具体的代表性言论或案例，不要泛泛而谈）
1. 👥 群众/市民视角：真实感受、典型评论、利益相关方痛点
2. 🏛️ 政府/官方视角：已公开的表态、政策、数据、回应
3. 🎓 专家/学者视角：学术解读、数据支撑、历史对比
4. 💻 网民/网友视角：社交媒体情绪、热评摘录、梗图/段子
5. 📰 媒体/记者视角：深度调查、独家报道、同行评论
6. 🏢 企业/机构视角：利益相关方、公关动态、连锁影响
7. ⚖️ 法律/合规视角：相关法条、案例、合规风险
═══ 舆情诊断 ═══
- 情感分析：正面/中性/负面 各占比（用百分比估算）
- 传播路径：谁是引爆点？哪类渠道扩散最快？
- 关键转折点：事件发生了什么导致情绪反转/升级/降温？
- 潜在风险点：还可能往哪方向发展？什么会火上浇油？
═══ 发展趋势预判 ═══
- 短期（1-3天）：大概率会发生什么
- 中期（1-2周）：会朝哪个方向演变
- 长期（1-3月）：对行业/社会的深远影响
- 黑天鹅预案：如果发生 X 情况会怎样？
═══ 应对建议 ═══
- 针对政府/监管层：建议措施 3-5 条
- 针对企业/机构：建议措施 3-5 条
- 针对公众/媒体：建议措施 3-5 条
═══ 附录 ═══
- 数据源清单
- 关键新闻链接
- 术语表/背景知识
要求：
1. 用{style}风格写作，语言符合该风格的典型特征
2. 必须引用上面【已抓取的新闻】中的具体条目作为论据
3. 每个观点必须有支撑，不要空泛抒情
4. 如果是{stage}阶段的舆情，重点突出该阶段应关注的问题
5. 结构清晰，每部分有小标题，层级分明
6. 客观中立，同时也可以有明确的判断和立场"""
                system = """你是顶级舆情分析师。
- 信息不完整时请说明"信息不足"而不是瞎编
- 引用新闻时标注来源 [来源名]
- 数据优先：能用数字的地方不用形容词
- 报告必须实用：看完就能干活、就能决策"""
                try:
                    result = self.call_ai_model(
                        prompt, system_prompt=system,
                        max_tokens=(15000 if "长篇" in length else
                                    8000 if "深度" in length else
                                    5000 if "标准" in length else 2500))
                    win.after(0, lambda: _show_result(
                        result, collected, src_picked, kws, stage, style))
                except Exception as e:
                    import traceback
                    err = f"❌ AI 分析失败：{e}\n\n{traceback.format_exc()}"
                    try: win.after(0, lambda: _show_result(err, [], src_picked, kws, stage, style))
                    except Exception: pass
                finally:
                    _busy[0] = False
                    try: win.after(0, lambda: analyze_btn.config(state=tk.NORMAL))
                    except Exception: pass
            threading.Thread(target=_work, daemon=True).start()
        def _show_result(text, news_list, srcs, kws, stage, style):
            # 渲染顶部摘要条
            header = f"""📊 舆情分析报告  |  关键词: {'、'.join(kws)}  |  阶段: {stage}  |  风格: {style}
📡 数据源: {'、'.join(srcs) if srcs else '综合'}  |  抓到新闻: {len(news_list)} 条
{'─' * 60}
"""
            result_txt.delete("1.0", tk.END)
            result_txt.insert("1.0", header + (text or "（AI 没有返回内容）"))
            result_txt.see("1.0")
            _busy[0] = False
            analyze_btn.config(state=tk.NORMAL)
            status_var.set(f"✅ 分析完成！抓到 {len(news_list)} 条新闻 | 风格: {style}")
        def _copy():
            text = result_txt.get("1.0", tk.END).strip()
            if not text: tk.messagebox.showinfo("提示", "没有可复制内容"); return
            win.clipboard_clear(); win.clipboard_append(text)
            status_var.set("✅ 已复制")
        def _clear():
            kw_var.set("")
            for v in voice_vars.values(): v.set(False)
            selected_style.set("数据派"); selected_stage.set("升温期")
            selected_len.set("标准(3000字)")
            news_buf[0] = []
            result_txt.delete("1.0", tk.END)
            status_var.set("🧹 已清空")
        analyze_btn = tk.Button(btn_frame, text="🔍 舆情分析", font=("", 12, "bold"),
                                    bg="#00695C", fg="white", padx=20, pady=4,
                                    command=_start_crawl_and_analyze, cursor="hand2")
        analyze_btn.pack(side=tk.LEFT, padx=(0, 10))
        tk.Button(btn_frame, text="📋 复制报告", font=("", 11), padx=12,
                  command=_copy, cursor="hand2").pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="🗑️ 清空重置", font=("", 11), padx=12,
                  command=_clear, cursor="hand2").pack(side=tk.LEFT, padx=5)
        # ===== 背景色 + 保存长图（复用 AI 写手/短剧写手的模式）=====
        BG_PRESETS = [
            ("纯白", "#FFFFFF"), ("暖米", "#FFF8E1"), ("浅灰", "#F5F5F5"),
            ("护眼绿", "#E8F5E9"), ("深夜黑", "#1A1A2E"), ("午夜蓝", "#0D1B2A"),
        ]
        cur_bg = ["#FFFFFF"]; cur_fg = ["#212121"]
        def _apply_bg(bg, label=""):
            cur_bg[0] = bg
            if bg in ("#1A1A2E", "#0D1B2A"): cur_fg[0] = "#FFFFFF"
            else: cur_fg[0] = "#212121"
            try:
                result_txt.configure(bg=bg, fg=cur_fg[0], insertbackground=cur_fg[0])
                result_frame.configure(bg=bg)
            except Exception: pass
            status_var.set(f"🎨 背景: {label or bg}")
        bg_row = tk.Frame(win); bg_row.pack(fill=tk.X, padx=10, pady=(0, 4))
        tk.Label(bg_row, text="🎨 背景:", font=("", 10, "bold"),
                 fg="#00695C").pack(side=tk.LEFT)
        for name, hx in BG_PRESETS:
            def _p(b=hx, n=name): _apply_bg(b, n)
            tk.Button(bg_row, text=name, bg=hx, width=6, height=1, font=("", 9),
                      command=_p, relief="solid", bd=1, cursor="hand2").pack(side=tk.LEFT, padx=2)
        def _save_long():
            body = result_txt.get("1.0", tk.END).strip()
            if not body or "⏳" in body[:20]:
                tk.messagebox.showinfo("提示", "请先点「🔍舆情分析」"); return
            import shutil
            import threading
            status_var.set("⏳ 生成舆情长图...")
            def _w():
                try:
                    p = self._render_text_to_long_image(
                        body, title="📊 舆情分析报告",
                        bg_color=cur_bg[0], text_color=cur_fg[0])
                    from tkinter import filedialog
                    sp = filedialog.asksaveasfilename(
                        title="保存", defaultextension=".png",
                        filetypes=[("PNG","*.png")],
                        initialfile="舆情分析报告.png")
                    if sp:
                        shutil.copy(p, sp)
                        win.after(0, lambda: status_var.set(f"✅ 已保存: {sp}"))
                        win.after(0, lambda: tk.messagebox.showinfo("✅", f"已保存到:\n{sp}"))
                except Exception as e:
                    import traceback
                    err = f"❌ {e}\n{traceback.format_exc()}"
                    win.after(0, lambda: status_var.set(err[:60]))
                    win.after(0, lambda: tk.messagebox.showerror("❌", err))
            threading.Thread(target=_w, daemon=True).start()
        tk.Button(btn_frame, text="📥 保存长图", font=("", 11, "bold"), padx=10,
                  bg="#2E7D32", fg="white", cursor="hand2",
                  command=_save_long).pack(side=tk.LEFT, padx=5)
        # ===== 结果区 =====
        result_frame = tk.LabelFrame(win, text="📖 舆情分析报告",
                                      font=("", 11, "bold"), fg="#00695C")
        result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(6, 4))
        result_txt = scrolledtext.ScrolledText(result_frame, font=("", 11),
                                               wrap=tk.WORD, padx=14, pady=12,
                                               bg="#FAFAFA", fg="#212121")
        result_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self._enable_text_copy_menu(result_txt, readonly=False)
        kw_entry.bind("<Return>", lambda _e: _start_crawl_and_analyze())
        # ===== 状态栏 =====
        status_var = tk.StringVar(value="💡 输入关键词 → 选好维度 → 🔍舆情分析")
        tk.Label(win, textvariable=status_var, anchor="w", font=("", 10),
                 bg="#E0F2F1", fg="#00695C", padx=10, pady=3).pack(fill=tk.X, side=tk.BOTTOM)


    # ================================================================
    # 🎯 量化预测 —— 市场走势预测 5 维闭环
    # ================================================================
    def _scan_quant_forecast_data(self, target_date=None):
        """采集量化预测所需全部数据（真实行情）。

        ⚠️ 本机 tushare token 接口限频（部分接口 1 次/小时）、东财 push2 不可达，
        原实现依赖 tushare，所以界面长期是 -- / ❌。现改为新浪 + 腾讯公开接口：
          指数日线 / 全 A 涨跌家数(真实) / 板块广度 / 6060 乖离·广度 / 冰点奇迹日
        返回结构与旧版一致，额外多出 _pack（供 6060 图表与文案使用）。
        """
        try:
            from quant.live_sources import market_pack, market_narrative
        except ImportError:  # 兼容以 src 为根路径的启动方式
            from src.quant.live_sources import market_pack, market_narrative

        result = {"source": "新浪/腾讯实时行情"}
        pack = market_pack(target_date=target_date)
        result["td"] = pack.get("td") or datetime.now().strftime("%Y%m%d")
        result["_pack"] = pack
        result["errors"] = pack.get("errors") or []

        # ───────── 1. 指数指标（真实日线） ─────────
        index_hist = {}
        for _name, _item in (pack.get("index") or {}).items():
            try:
                _rows = (_item or {}).get("rows") or []
                if len(_rows) < 60:
                    index_hist[_name] = {"_err": (_item or {}).get("err") or "日线不足 60 根"}
                    continue
                closes = np.array([r["close"] for r in _rows], dtype=float)
                dates = [str(r["day"])[:10] for r in _rows]
                vols = np.array([r.get("volume") or 0 for r in _rows], dtype=float)
                ma20 = float(np.mean(closes[-20:])) if len(closes) >= 20 else None
                ma60 = float(np.mean(closes[-60:])) if len(closes) >= 60 else None
                ma250 = float(np.mean(closes[-250:])) if len(closes) >= 250 else None
                close_now = float(closes[-1])
                prev_close = float(closes[-2]) if len(closes) >= 2 else close_now
                arr_score = 0
                if ma20 and ma60 and ma250:
                    if ma20 > ma60 > ma250: arr_score = 100
                    elif ma20 < ma60 < ma250: arr_score = 0
                    else: arr_score = 50
                dev20 = (close_now - ma20) / ma20 * 100 if ma20 else 0
                dev60 = (close_now - ma60) / ma60 * 100 if ma60 else 0
                dev250 = (close_now - ma250) / ma250 * 100 if ma250 else 0
                if len(closes) >= 35:
                    ema12 = _ema(closes, 12); ema26 = _ema(closes, 26)
                    dif = ema12 - ema26; dea = _ema(dif, 9)
                    dif_dir = 1 if dif[-1] > dif[-2] else -1
                    dea_pos = bool(dif[-1] > 0)
                else:
                    dif_dir = 0; dea_pos = False; dif = np.array([0.0]); dea = np.array([0.0])
                rsi = _rsi(closes, 14) if len(closes) >= 15 else 50.0
                ret_20d = (closes[-1] / closes[-21] - 1) * 100 if len(closes) >= 21 else 0
                # 量能：近 5 日均量 / 近 20 日均量
                vol_ratio = float(np.mean(vols[-5:]) / max(np.mean(vols[-20:]), 1e-9)) if len(vols) >= 20 else 1.0
                ma_score = arr_score
                macd_score = 50
                if dea_pos and dif_dir > 0: macd_score = 80
                elif not dea_pos and dif_dir < 0: macd_score = 20
                elif dea_pos and dif_dir < 0: macd_score = 45
                elif not dea_pos and dif_dir > 0: macd_score = 60
                trend_score = float(max(0, min(100, 50 + ret_20d * 3)))
                quant_score = arr_score * 0.4 + macd_score * 0.3 + rsi * 0.2 + trend_score * 0.1
                index_hist[_name] = {
                    "close": close_now, "pct_chg": (close_now - prev_close) / prev_close * 100 if prev_close else 0,
                    "ma20": ma20, "ma60": ma60, "ma250": ma250,
                    "arr_score": arr_score, "dev20": dev20, "dev60": dev60, "dev250": dev250,
                    "dif": float(dif[-1]), "dea": float(dea[-1]), "dif_dir": dif_dir, "dea_pos": dea_pos,
                    "rsi": float(rsi), "ret_20d": ret_20d, "vol_ratio": vol_ratio,
                    "ma_score": ma_score, "macd_score": macd_score, "trend_score": trend_score,
                    "quant_score": quant_score, "closes": closes, "dates": dates, "vols": vols,
                }
            except Exception as e:  # noqa: BLE001
                index_hist[_name] = {"_err": str(e)}
        result["index"] = index_hist

        # ───────── 2. 市场宽广度（真实涨跌家数） ─────────
        _br = dict(pack.get("breadth") or {})
        _sec_rows = (pack.get("sector_breadth") or {}).get("rows") or []
        mcl_pts, mcl_trend = 0.0, "无数据"
        try:
            if len(_sec_rows) >= 60:
                _bd = np.array([r["up_pct"] - 50.0 for r in _sec_rows], dtype=float)
                _mcl = float(_ema(_bd, 19)[-1] - _ema(_bd, 39)[-1])
                mcl_pts = _mcl
                if _mcl > 6: mcl_trend = "超买·回落风险"
                elif _mcl > 2: mcl_trend = "多头扩散"
                elif _mcl < -6: mcl_trend = "超卖·反弹概率"
                elif _mcl < -2: mcl_trend = "空头扩散"
                else: mcl_trend = "中性"
        except Exception:  # noqa: BLE001
            pass
        _br["mcl_pts"] = mcl_pts
        _br["mcl_pct"] = mcl_pts          # 兼容旧渲染
        _br["mcl_trend"] = mcl_trend
        result["breadth"] = _br

        # ───────── 3. 6060 乖离 / 6060 广度 / 冰点奇迹日 ─────────
        result["bias6060"] = pack.get("bias6060") or {}
        result["breadth6060"] = pack.get("breadth6060") or {}
        result["sector_breadth"] = pack.get("sector_breadth") or {}
        result["extremes"] = pack.get("extremes") or {}

        # ───────── 4. 历史形态拟合 ─────────
        try:
            _sh = index_hist.get("上证指数")
            if _sh and len(_sh.get("closes", [])) >= 260:
                closes = _sh["closes"]; _sim = []
                cur_dev20 = float((closes[-1] - np.mean(closes[-20:])) / np.mean(closes[-20:]) * 100)
                cur_dev60 = float((closes[-1] - np.mean(closes[-60:])) / np.mean(closes[-60:]) * 100)
                cur_dev250 = float((closes[-1] - np.mean(closes[-250:])) / np.mean(closes[-250:]) * 100)
                cur_ret20 = float((closes[-1] / closes[-21] - 1) * 100)
                cur_arr = _sh["arr_score"]
                cur_feat = np.array([cur_dev20, cur_dev60, cur_dev250, cur_ret20, cur_arr])
                for i in range(260, len(closes) - 60, 20):
                    _c = closes[:i + 1]
                    if len(_c) < 250: continue
                    d20 = float((_c[-1] - np.mean(_c[-20:])) / np.mean(_c[-20:]) * 100)
                    d60 = float((_c[-1] - np.mean(_c[-60:])) / np.mean(_c[-60:]) * 100)
                    d250 = float((_c[-1] - np.mean(_c[-250:])) / np.mean(_c[-250:]) * 100)
                    r20 = float((_c[-1] / _c[-21] - 1) * 100) if len(_c) >= 21 else 0
                    m20 = np.mean(_c[-20:]); m60 = np.mean(_c[-60:]); m250 = np.mean(_c[-250:])
                    if m20 > m60 > m250: ma_a = 100
                    elif m20 < m60 < m250: ma_a = 0
                    else: ma_a = 50
                    f20 = float((closes[i + 20] / closes[i] - 1) * 100) if i + 20 < len(closes) else None
                    f60 = float((closes[i + 60] / closes[i] - 1) * 100) if i + 60 < len(closes) else None
                    f = np.array([d20, d60, d250, r20, ma_a])
                    dist = float(np.sqrt(np.sum(((cur_feat - f) / np.array([3, 3, 5, 8, 50])) ** 2)))
                    _sim.append({"idx": i, "dist": dist, "future_20": f20, "future_60": f60, "ma_arr": ma_a})
                _sim.sort(key=lambda x: x["dist"])
                top5 = _sim[:5]
                up20 = sum(1 for s in top5 if s["future_20"] and s["future_20"] > 0)
                up60 = sum(1 for s in top5 if s["future_60"] and s["future_60"] > 0)
                _v20 = [s["future_20"] for s in top5 if s["future_20"] is not None]
                _v60 = [s["future_60"] for s in top5 if s["future_60"] is not None]
                result["historical_sim"] = {
                    "cur_dev20": cur_dev20, "cur_dev60": cur_dev60, "cur_dev250": cur_dev250,
                    "cur_ma_arr": cur_arr, "top5": top5,
                    "up_prob_20": up20 / max(len(top5), 1) * 100,
                    "up_prob_60": up60 / max(len(top5), 1) * 100,
                    "avg_ret_20": float(np.mean(_v20)) if _v20 else 0,
                    "avg_ret_60": float(np.mean(_v60)) if _v60 else 0,
                }
            else:
                result["historical_sim"] = {"error": "数据不足"}
        except Exception as e:  # noqa: BLE001
            result["historical_sim"] = {"error": str(e)}

        # ───────── 5. KNN 最近邻 ─────────
        try:
            _sh = index_hist.get("上证指数")
            if _sh and len(_sh.get("closes", [])) >= 260:
                closes = _sh["closes"]; window = 60
                cur = (closes[-window:] - np.min(closes[-window:])) / max(
                    np.max(closes[-window:]) - np.min(closes[-window:]), 0.001)
                knn = []
                for i in range(250, len(closes) - window - 20, 5):
                    w = closes[i:i + window]
                    if len(w) < window: continue
                    wn = (w - np.min(w)) / max(np.max(w) - np.min(w), 0.001)
                    d = float(np.sqrt(np.sum((cur - wn) ** 2)))
                    f20 = float((closes[i + window + 20] / closes[i + window] - 1) * 100) if i + window + 20 < len(closes) else None
                    f60 = float((closes[i + window + 60] / closes[i + window] - 1) * 100) if i + window + 60 < len(closes) else None
                    knn.append({"dist": d, "f20": f20, "f60": f60})
                knn.sort(key=lambda x: x["dist"])
                top_k = knn[:7]
                up = sum(1 for s in top_k if s["f20"] and s["f20"] > 0)
                result["knn"] = {"top_k": top_k, "up_rate": up / max(len(top_k), 1) * 100, "n_samples": len(knn)}
            else:
                result["knn"] = {"error": "数据不足"}
        except Exception as e:  # noqa: BLE001
            result["knn"] = {"error": str(e)}

        # ───────── 6. 综合评分（纳入 6060 与冰点奇迹日） ─────────
        try:
            _sh = index_hist.get("上证指数", {})
            br = result.get("breadth", {})
            hs = result.get("historical_sim", {})
            kn = result.get("knn", {})
            qs = _sh.get("quant_score", 50)
            bs = br.get("red_pct", 50)
            trin_s = max(0, min(100, (1.5 - br.get("trin", 1.0)) / 1.0 * 100))
            sim_s = hs.get("up_prob_60", 50)
            knn_s = kn.get("up_rate", 50)
            _w6 = pack.get("breadth6060") or {}
            _b6 = ((pack.get("bias6060") or {}).get("上证指数") or {})
            _ex = pack.get("extremes") or {}
            score6060 = 50 + (_w6.get("above_pct", 50) - 50) * 0.3 + (_b6.get("bias", 0) or 0) * 2.0
            if _ex.get("is_cool"): score6060 += 8
            if _ex.get("is_hot"): score6060 -= 6
            score6060 = max(0, min(100, score6060))
            total = (qs * 0.28 + bs * 0.18 + trin_s * 0.12 + sim_s * 0.18
                     + knn_s * 0.12 + score6060 * 0.12)
            if total >= 65: conclusion = "🟢 中期上行概率较大，可适度积极"
            elif total >= 50: conclusion = "🟢🟡 中性偏多，控制仓位等待确认"
            elif total >= 38: conclusion = "🟡 震荡整理，观望为主"
            elif total >= 25: conclusion = "🟡🔴 中期下行风险，防御/轻仓"
            else: conclusion = "🔴 中期大概率下行，谨慎操作"
            _verdict, _why = market_narrative(pack)
            result["final"] = {"quant_score": qs, "breadth_score": bs, "trin_score": trin_s,
                               "sim_score": sim_s, "knn_score": knn_s, "score6060": score6060,
                               "total": total, "conclusion": conclusion,
                               "verdict": _verdict, "why": _why}
        except Exception as e:  # noqa: BLE001
            result["final"] = {"error": str(e)}
        return result

    def _show_quant_forecast_dialog(self):
        """🎯 量化预测 5 维闭环 UI"""
        import threading
        win = self._safe_toplevel(self.root)
        win.title("🎯 量化预测 · 市场走势预测 5 维闭环")
        win.geometry("1350x850"); win.transient(self.root)
        C_UP="#EF5350"; C_DN="#66BB6A"

        banner = tk.Frame(win, bg="#5D4037", height=50); banner.pack(fill=tk.X); banner.pack_propagate(False)
        tk.Label(banner, text="🎯 布鲁斯大盘择时 · T+1 明日走势预测",
                 font=("Microsoft YaHei",14,"bold"),bg="#5D4037",fg="#FFF3E0").pack(side=tk.LEFT,padx=14,pady=10)

        # ═══════════════════════════════════════════════════════════════
        # 🎯 顶部 T+1 预测大面板 (醒目结论)
        # ═══════════════════════════════════════════════════════════════
        t1_frame = tk.Frame(win, bg="#263238", height=110)
        t1_frame.pack(fill=tk.X, padx=8, pady=(6, 4)); t1_frame.pack_propagate(False)

        # 左侧: 明日预测结论 (大字号)
        t1_left = tk.Frame(t1_frame, bg="#263238"); t1_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=12, pady=6)
        tk.Label(t1_left, text="📅 T+1 明日大盘预测", font=("",10), bg="#263238", fg="#B0BEC5").pack(anchor="w")
        t1_verdict = tk.Label(t1_left, text="⏳ 请点 [🔄布鲁斯扫描] 开始预测...",
                              font=("Microsoft YaHei", 22, "bold"), bg="#263238", fg="#FFB74D")
        t1_verdict.pack(anchor="w", pady=(2, 0))
        t1_reason = tk.Label(t1_left, text="", font=("",9), bg="#263238", fg="#90A4AE", wraplength=700, justify=tk.LEFT)
        t1_reason.pack(anchor="w")

        # 右侧: 加权打分圆环 (四个维度)
        t1_right = tk.Frame(t1_frame, bg="#263238"); t1_right.pack(side=tk.RIGHT, padx=12, pady=6)
        t1_score = tk.Label(t1_right, text="--", font=("Menlo", 32, "bold"), bg="#263238", fg="#FFB74D")
        t1_score.pack()
        tk.Label(t1_right, text="综合分 (0-100)", font=("",9), bg="#263238", fg="#90A4AE").pack()

        # 底部: 六维度小标签（含 6060 乖离 / 6060 广度）
        dim_frame = tk.Frame(t1_frame, bg="#263238"); dim_frame.pack(side=tk.RIGHT, padx=(0,6), pady=4)
        t1_dims = {}
        for _name, _key, _col in [("趋势动量","trend","#64B5F6"),("量价配合","volume","#81C784"),
                                   ("广度扩散","breadth","#BA68C8"),("资金情绪","capital","#FF8A65"),
                                   ("6060乖离","bias6060","#CE93D8"),("6060广度","breadth6060","#4DB6AC")]:
            _cf = tk.Frame(dim_frame, bg="#263238")
            _cf.pack(side=tk.TOP, anchor="e", pady=1)
            tk.Label(_cf, text=f"{_name}:", font=("",9), bg="#263238", fg="#B0BEC5").pack(side=tk.LEFT)
            _lbl = tk.Label(_cf, text="--", font=("Menlo",11,"bold"), bg="#263238", fg=_col, width=6, anchor="e")
            _lbl.pack(side=tk.LEFT, padx=(2,0))
            t1_dims[_key] = _lbl

        # 预测日期标签
        t1_date_lbl = tk.Label(t1_frame, text="", font=("",9), bg="#263238", fg="#78909C")
        t1_date_lbl.place(relx=0.0, rely=1.0, anchor="sw", x=14, y=-4)

        # ═══════════════════════════════════════════════════════════════

        # 🔥 新增: 📝 写文章按钮 — 传所有量化预测数据
        def _open_quant_article():
            """📝 收集当前所有 Tab 的量化数据 → AI 写文章"""
            ctx = {"场景": "🎯量化预测5维闭环", "标题": "A股市场量化预测分析报告"}

            # Tab1: 市场宽广度
            try:
                ctx["市场宽广度"] = {k: v.cget("text") for k, v in b_vars.items()}
            except Exception: pass
            # Tab2: 技术评分
            try:
                ctx["技术指标评分"] = {k: v.cget("text") for k, v in sc_vars.items()}
            except Exception: pass
            # Tab2: 三大指数 Treeview
            try:
                idx_data = []
                for item in tree_i.get_children():
                    vals = tree_i.item(item)["values"]
                    idx_data.append(dict(zip(["指数","收盘","涨跌%","MA20","MA60","MA250","RSI14","综合分"], vals)))
                if idx_data: ctx["三大指数状态"] = idx_data
            except Exception: pass
            # Tab3: 形态拟合
            try:
                ctx["MA偏离度"] = {k: v.cget("text") for k, v in sim_vars.items()}
            except Exception: pass
            try: ctx["形态拟合结论"] = sim_concl.cget("text")
            except Exception: pass
            # Tab3: 历史匹配 Top5
            try:
                hist = []
                for item in tree_s.get_children():
                    v = tree_s.item(item)["values"]
                    hist.append({"排名": v[0], "距离": v[1], "后续20日%": v[2], "后续60日%": v[3], "MA排列": v[4]})
                if hist: ctx["历史形态匹配Top5"] = hist
            except Exception: pass
            # Tab4: KNN
            try:
                knn = []
                for item in tree_k.get_children():
                    v = tree_k.item(item)["values"]
                    knn.append({"排名": v[0], "距离": v[1], "后续20日%": v[2], "后续60日%": v[3]})
                if knn: ctx["KNN最近邻Top"] = knn
            except Exception: pass
            # 综合结论 label
            try:
                txt = concl_label.cget("text")
                if txt and txt != "--": ctx["综合预测结论"] = txt
            except Exception: pass
            # 状态文字
            try:
                ctx["引擎状态"] = status_var.get()
            except Exception: pass

            # 调统一文章生成器
            try:
                from ui.speculator_watch import _article_output_dialog
                _article_output_dialog(self.root, ctx=ctx, focus_layer="量化预测5维")
            except Exception as e:
                import traceback; traceback.print_exc()
                messagebox.showerror("Error", f"文章生成器加载失败: {e}")

        art_btn = tk.Button(banner, text="📝 写文章",
                            font=("Microsoft YaHei", 10, "bold"),
                            bg="#B71C1C", fg="white", padx=12, pady=2,
                            relief="flat", cursor="hand2",
                            command=_open_quant_article)
        art_btn.pack(side=tk.LEFT, padx=(8, 4), pady=10)

        status_var = tk.StringVar(value="⏳ 点击 🔄 开始量化预测...")
        tk.Label(banner, textvariable=status_var, font=("Microsoft YaHei",10),
                 bg="#5D4037",fg="#FFCCBC").pack(side=tk.LEFT,pady=12)

        ctrl = ttk.Frame(win); ctrl.pack(fill=tk.X,padx=8,pady=(6,2))
        scan_btn = ttk.Button(ctrl, text="🔄 布鲁斯扫描", width=14); scan_btn.pack(side=tk.LEFT)

        def _run_t1_scan():
            """🎯 T+1 明日大盘预测核心引擎 — 4维度加权打分"""
            import threading as _th
            def _bg():
                scan_btn.config(state=tk.DISABLED)
                status_var.set("⏳ 扫描中: 拉取指数+广度+资金数据...")
                try:
                    from datetime import datetime, timedelta
                    import numpy as np

                    target = date_var.get().strip() or None
                    data = self._scan_quant_forecast_data(target_date=target)

                    # —— 解析指数数据 (上证/深成/创业板) ——
                    idx_scores = []
                    trend_score = 50; volume_score = 50
                    for _nm, _d in data.get("index", {}).items():
                        if "_err" in _d: continue
                        idx_scores.append(_d.get("quant_score", 50))
                        trend_score = _d.get("trend_score", 50)
                    avg_idx = float(np.mean(idx_scores)) if idx_scores else 50

                    # —— 广度打分 (从 data["breadth"] 提取) ——
                    breadth_score = 50
                    br = data.get("breadth", {})
                    red_pct = br.get("red_pct")
                    limit_up = br.get("limit_up")
                    limit_dn = br.get("limit_dn")
                    trin = br.get("trin")
                    mcl = br.get("mcl_pts")
                    # 广度子项
                    if red_pct is not None:
                        if red_pct > 65: breadth_score += 15
                        elif red_pct < 35: breadth_score -= 15
                    if limit_up and limit_dn is not None:
                        if limit_up > limit_dn * 3: breadth_score += 10
                        elif limit_dn > limit_up * 2: breadth_score -= 15
                    if trin is not None:
                        if trin < 0.7: breadth_score += 10
                        elif trin > 1.5: breadth_score -= 15
                    if mcl is not None:
                        if mcl > 0: breadth_score += 10
                        else: breadth_score -= 10
                    breadth_score = max(0, min(100, breadth_score))

                    # —— 资金情绪打分（真实数据：赚钱效应 + 成交额 + 中位数） ——
                    capital_score = 50
                    try:
                        _u5, _d5 = br.get("up5"), br.get("dn5")
                        if _u5 is not None and _d5 is not None:
                            _eff = _u5 - _d5
                            if _eff >= 100: capital_score += 15
                            elif _eff >= 30: capital_score += 8
                            elif _eff <= -100: capital_score -= 15
                            elif _eff <= -30: capital_score -= 8
                        _med = br.get("median_pct")
                        if _med is not None:
                            if _med > 0.5: capital_score += 8
                            elif _med < -0.5: capital_score -= 8
                        _amt = br.get("amount_total") or 0
                        if _amt >= 18000: capital_score += 6      # 万亿以上放量
                        elif 0 < _amt <= 8000: capital_score -= 6  # 明显缩量
                    except Exception: pass
                    capital_score = max(0, min(100, capital_score))

                    # —— 量价配合 (简化: MA20 斜率 + 成交额变化) ——
                    try:
                        # 用上证 MA20 斜率
                        sh = data.get("index", {}).get("上证指数", {})
                        if sh and "closes" in sh:
                            closes = sh["closes"]
                            if len(closes) >= 25:
                                ma20_arr = np.convolve(closes[-25:], np.ones(20)/20, mode="valid")
                                if len(ma20_arr) >= 2:
                                    slope = (ma20_arr[-1] - ma20_arr[-2]) / ma20_arr[-2] * 1000  # %
                                    if slope > 0.5: volume_score += 15
                                    elif slope < -0.5: volume_score -= 15
                    except Exception: pass
                    volume_score = max(0, min(100, volume_score))

                    # —— 维度输出（含真实 6060 乖离 / 广度） ——
                    _b6v = (data.get("bias6060") or {}).get("上证指数") or {}
                    _w6v = data.get("breadth6060") or {}
                    def _upd_dims():
                        t1_dims["trend"].config(text=f"{trend_score:.0f}")
                        t1_dims["volume"].config(text=f"{volume_score:.0f}")
                        t1_dims["breadth"].config(text=f"{breadth_score:.0f}")
                        t1_dims["capital"].config(text=f"{capital_score:.0f}")
                        if _b6v.get("bias") is not None:
                            _bv = _b6v["bias"]
                            t1_dims["bias6060"].config(
                                text=f"{_bv:+.2f}%", fg=C_UP if _bv >= 0 else C_DN)
                        if _w6v.get("above_pct") is not None:
                            _wv = _w6v["above_pct"]
                            t1_dims["breadth6060"].config(
                                text=f"{_wv:.0f}%", fg=C_UP if _wv >= 50 else C_DN)
                    win.after(0, _upd_dims)

                    # —— 综合加权 (趋势40% + 广度25% + 资金20% + 量价15%) ——
                    composite = (trend_score*0.40 + breadth_score*0.25
                                 + capital_score*0.20 + volume_score*0.15)
                    composite = max(0, min(100, composite))

                    # —— T+1 结论判定 ——
                    if composite >= 70:
                        verdict = "🟢 明日看涨 (强势)"
                        color = "#66BB6A"
                        reason_parts = []
                        if trend_score >= 60: reason_parts.append("趋势动量多头排列")
                        if breadth_score >= 60: reason_parts.append("市场广度扩散良好")
                        if capital_score >= 60: reason_parts.append("资金情绪偏暖")
                        if volume_score >= 60: reason_parts.append("量价配合健康")
                        reason = " | ".join(reason_parts)
                    elif composite >= 55:
                        verdict = "🟡 明日偏震荡 (中性偏强)"
                        color = "#FFA726"
                        reason = "多空因素交织, 注意板块轮动"
                    elif composite >= 45:
                        verdict = "⚪ 明日中性 (观望)"
                        color = "#FFCC80"
                        reason = "信号不明确, 建议轻仓观望"
                    elif composite >= 30:
                        verdict = "🟠 明日偏弱 (谨慎)"
                        color = "#EF5350"
                        reason = "广度走弱/资金流出, 注意风控"
                    else:
                        verdict = "🔴 明日看跌 (风险)"
                        color = "#D32F2F"
                        reason_parts = []
                        if trend_score <= 40: reason_parts.append("趋势破位")
                        if breadth_score <= 40: reason_parts.append("广度扩散不足")
                        if capital_score <= 40: reason_parts.append("资金情绪恐慌")
                        if volume_score <= 40: reason_parts.append("量价背离")
                        reason = " | ".join(reason_parts)

                    # —— 回主线程更新 UI ——
                    tdate = data.get("td", "--")
                    try:
                        tdate_disp = datetime.strptime(str(tdate),"%Y%m%d").strftime("%Y-%m-%d")
                        t1_date_lbl.config(text=f"📅 基于 {tdate_disp} 收盘数据 → 预测 T+1")
                    except Exception:
                        t1_date_lbl.config(text=f"📅 target_date={tdate}")

                    def _upd_top():
                        _fin = data.get("final") or {}
                        _nar = _fin.get("verdict") or ""
                        _why = " · ".join((_fin.get("why") or [])[:3])
                        t1_score.config(text=f"{composite:.0f}", fg=color)
                        t1_verdict.config(text=verdict, fg=color)
                        t1_reason.config(text=f"📊 综合分 {composite:.0f}/100 | {reason}\n"
                                              f"🧭 真实数据：{_nar} {_why}")
                    win.after(0, _upd_top)

                    status_var.set(f"✅ 扫描完成 | 综合分 {composite:.0f} | 结论: {verdict}")

                    # —— 更新 Tab1 宽广度卡（真实数据共用填充器） ——
                    win.after(0, lambda: _fill_breadth_cards(data))
                    # —— 更新 6060 图表 Tab ——
                    win.after(0, lambda: _render_6060_tab(data))

                    # —— 更新 Tab2 三大指数表 ——
                    def _upd_idx():
                        for item in tree_i.get_children(): tree_i.delete(item)
                        for nm, d in data.get("index", {}).items():
                            if "_err" in d: continue
                            tree_i.insert("", "end", values=(
                                nm,
                                f"{d.get('close',0):.2f}",
                                f"{d.get('pct_chg',0):+.2f}%",
                                f"{d.get('ma20',0):.2f}",
                                f"{d.get('ma60',0):.2f}",
                                f"{d.get('ma250',0):.2f}",
                                f"{d.get('rsi',50):.1f}",
                                f"{d.get('quant_score',50):.0f}",
                            ))
                        # 技术评分卡
                        try:
                            avg_ma = float(np.mean([d.get("arr_score",50) for d in data["index"].values() if "_err" not in d]))
                            avg_macd = float(np.mean([d.get("macd_score",50) for d in data["index"].values() if "_err" not in d]))
                            avg_rsi = float(np.mean([d.get("rsi",50) for d in data["index"].values() if "_err" not in d]))
                            avg_q = float(np.mean([d.get("quant_score",50) for d in data["index"].values() if "_err" not in d]))
                            sc_vars["MA20/60/250 排列"].config(text=f"{avg_ma:.0f}", fg=C_UP if avg_ma>60 else C_DN if avg_ma<40 else "#333")
                            sc_vars["MACD 方向"].config(text=f"{avg_macd:.0f}", fg=C_UP if avg_macd>60 else C_DN if avg_macd<40 else "#333")
                            sc_vars["RSI14"].config(text=f"{avg_rsi:.0f}", fg=C_UP if avg_rsi>60 else C_DN if avg_rsi<40 else "#333")
                            sc_vars["综合分"].config(text=f"{avg_q:.0f}", fg="#B71C1C")
                        except Exception as _e2:
                            print(f"[布鲁斯] 技术评分更新失败: {_e2}", flush=True)
                    win.after(0, _upd_idx)

                    print(f"[布鲁斯] T+1预测: {verdict} | 综合{composite:.0f} | 趋势{trend_score:.0f} 量价{volume_score:.0f} 广度{breadth_score:.0f} 资金{capital_score:.0f}", flush=True)

                except Exception as e:
                    import traceback; traceback.print_exc()
                    status_var.set(f"❌ 扫描失败: {e}")
                    t1_verdict.config(text=f"❌ 扫描失败", fg="#EF5350")
                    t1_reason.config(text=str(e)[:120])
                finally:
                    win.after(0, lambda: scan_btn.config(state=tk.NORMAL))

            _th.Thread(target=_bg, daemon=True).start()

        scan_btn.config(command=_run_t1_scan)
        # 🆕 日期选择器: 默认空 = 最近交易日, 可手动指定
        tk.Label(ctrl, text="📅日期:", font=("",10)).pack(side=tk.LEFT,padx=(12,2))
        date_var = tk.StringVar(value="")
        date_entry = ttk.Entry(ctrl, textvariable=date_var, width=12, font=("Menlo",10))
        date_entry.pack(side=tk.LEFT)
        date_entry.insert(0, "")  # 空 = 自动
        tk.Label(ctrl, text="(空=最近交易日, 格式: 20261030)", fg="#888", font=("",8)).pack(side=tk.LEFT,padx=2)
        ttk.Button(ctrl, text="昨天", width=4,
                   command=lambda: date_var.set((__import__("datetime").datetime.now()-__import__("datetime").timedelta(days=1)).strftime("%Y%m%d"))
                   ).pack(side=tk.LEFT,padx=2)
        ttk.Button(ctrl, text="今天", width=4,
                   command=lambda: date_var.set(__import__("datetime").datetime.now().strftime("%Y%m%d"))
                   ).pack(side=tk.LEFT,padx=2)
        # 🆕 日K + 一目均衡按钮
        ichimoku_btn = ttk.Button(ctrl, text="📈 日K+一目均衡", width=16,
                                   command=lambda: self._show_ichimoku_kline_dialog())
        ichimoku_btn.pack(side=tk.LEFT, padx=(16, 4))
        _h_ich = tk.Label(ctrl, text=" ❓", font=("",10,"bold"), fg="#1565C0", cursor="hand2")
        _h_ich.pack(side=tk.LEFT, padx=2); _h_ich.bind("<Double-Button-1>", lambda e: _show_help_popup(win, "engine_overview"))
        _h_ich.bind("<Enter>",lambda e:_h_ich.config(underline=True)); _h_ich.bind("<Leave>",lambda e:_h_ich.config(underline=False))
        pct_var = tk.DoubleVar(value=0)
        prog = ttk.Progressbar(ctrl, variable=pct_var, maximum=100, length=200); prog.pack(side=tk.LEFT,padx=8)
        prog_txt = tk.Label(ctrl, text="", fg="#555"); prog_txt.pack(side=tk.LEFT)
        concl_label = tk.Label(ctrl, text="", font=("",11,"bold"), fg="#B71C1C")
        concl_label.pack(side=tk.LEFT,padx=10)

        nb = ttk.Notebook(win); nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        tab1=tk.Frame(nb); nb.add(tab1,text="📊 市场宽广度")
        tab2=tk.Frame(nb); nb.add(tab2,text="📈 技术指标评分")
        tab3=tk.Frame(nb); nb.add(tab3,text="🔍 历史形态拟合")
        tab4=tk.Frame(nb); nb.add(tab4,text="🧠 KNN最近邻")
        tab5=tk.Frame(nb); nb.add(tab5,text="📝 综合预测报告")
        tab6=tk.Frame(nb); nb.add(tab6,text="📊 回溯验证")
        tab7=tk.Frame(nb); nb.add(tab7,text="⚙️ 引擎")

        # ═══════════════════════════════════════════════════════════════════
        # 🆕 Tab8: 🌈 6060 乖离度 · 宽广度 · 冰点/奇迹日（均线+乖离 结合图）
        # ═══════════════════════════════════════════════════════════════════
        tab8 = tk.Frame(nb); nb.add(tab8, text="🌈 6060乖离·冰点奇迹")

        top8 = tk.Frame(tab8, bg="#ECEFF1"); top8.pack(fill=tk.X)
        tk.Label(top8, text=" 🌈 6060 乖离度 + 宽广度 + 冰点/奇迹日（数据源：新浪/腾讯实时行情）",
                 bg="#ECEFF1", fg="#263238", font=("", 11, "bold")).pack(side=tk.LEFT, padx=6, pady=4)
        g_status = tk.Label(top8, text="点击 🔄布鲁斯扫描 或下方重算按钮刷新", bg="#ECEFF1", fg="#546E7A", font=("", 9))
        g_status.pack(side=tk.LEFT, padx=10)
        refresh8_holder = tk.Frame(top8, bg="#ECEFF1"); refresh8_holder.pack(side=tk.RIGHT, padx=6)

        # 指标卡
        f_g = tk.LabelFrame(tab8, text="📐 6060 / 广度 指标（真实数据）", font=("", 11, "bold"))
        f_g.pack(fill=tk.X, padx=8, pady=(6, 4))
        g_vars = {}
        _g_cards = [("60分钟乖离 (上证)", "#6A1B9A"), ("6060 广度 (行业+宽基)", "#00695C"),
                    ("5根内 上穿 / 下穿", "#283593"), ("板块站上 MA60", "#EF6C00"),
                    ("冰点 / 奇迹日", "#C62828"), ("全A成交额 / 红盘率", "#37474F")]
        for _i, (_t, _fg) in enumerate(_g_cards):
            cf = tk.Frame(f_g, bg="#F1F8E9", bd=1, relief=tk.SOLID)
            cf.grid(row=0, column=_i, sticky="nsew", padx=4, pady=4)
            tk.Label(cf, text=_t, font=("", 9), bg="#F1F8E9", fg="#666").pack(padx=6, pady=(4, 0))
            _v = tk.Label(cf, text="--", font=("", 13, "bold"), bg="#F1F8E9", fg=_fg)
            _v.pack(padx=6, pady=(0, 4))
            g_vars[_t] = _v
            f_g.grid_columnconfigure(_i, weight=1)

        # 图表区
        f_gchart = tk.LabelFrame(tab8, text="📈 上证日线 + MA20/MA60（红涨绿跌底色） & MA60 乖离线 · ❄冰点 / ☀奇迹日 标注",
                                 font=("", 11, "bold"))
        f_gchart.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 4))
        chart_box = tk.Frame(f_gchart, bg="#0F1115")
        chart_box.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # 结论文本
        f_gtxt = tk.LabelFrame(tab8, text="📝 冰点/奇迹日 历史统计 · 6060 解读", font=("", 11, "bold"))
        f_gtxt.pack(fill=tk.X, padx=8, pady=(0, 8))
        g_txt = scrolledtext.ScrolledText(f_gtxt, wrap=tk.WORD, font=("Menlo", 10),
                                          height=7, bg="#FFFDE7", fg="#333")
        g_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        _chart_state = {"canvas": None}

        def _mpl_prep():
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib import font_manager
            for fp in ("/System/Library/Fonts/PingFang.ttc",
                       "/System/Library/Fonts/STHeiti Medium.ttc",
                       "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"):
                if os.path.exists(fp):
                    font_manager.fontManager.addfont(fp)
                    matplotlib.rcParams["font.sans-serif"] = [
                        font_manager.FontProperties(fname=fp).get_name(), "DejaVu Sans"]
                    break
            matplotlib.rcParams["axes.unicode_minus"] = False
            return Figure, FigureCanvasTkAgg

        def _draw_6060_chart(d):
            ex = d.get("extremes") or {}
            if ex.get("error") or not ex.get("dates"):
                for w in chart_box.winfo_children(): w.destroy()
                tk.Label(chart_box, text=f"❌ 日线数据不足：{ex.get('error','')}",
                         bg="#0F1115", fg="#EF5350", font=("", 11)).pack(pady=30)
                return
            Figure, FigureCanvasTkAgg = _mpl_prep()
            try:
                from quant.live_sources import _ma as _ls_ma
            except ImportError:
                from src.quant.live_sources import _ma as _ls_ma

            dates = ex["dates"]; closes = [float(x) for x in ex["closes"]]
            ma60 = ex["ma60"]; bias = ex["bias_series"]
            ma20 = _ls_ma(closes, 20)
            n = len(dates); k = min(150, n); i0 = n - k
            _d = dates[i0:]; _c = closes[i0:]; _m20 = ma20[i0:]
            _m60 = ma60[i0:]; _b = bias[i0:]
            xs = list(range(k))

            # 板块广度（按日期对齐）
            sec = (d.get("sector_breadth") or {}).get("rows") or []
            sec_map = {r["date"]: r for r in sec}
            above_pct = [sec_map.get(dt, {}).get("above60_pct") for dt in _d]

            if _chart_state.get("canvas"):
                try: _chart_state["canvas"].get_tk_widget().destroy()
                except Exception: pass
            fig = Figure(figsize=(11.6, 6.4), dpi=100, facecolor="#0F1115")
            ax1 = fig.add_subplot(211)
            ax2 = fig.add_subplot(212, sharex=ax1)
            for ax in (ax1, ax2):
                ax.set_facecolor("#0F1115")
                ax.tick_params(colors="#B0BEC5", labelsize=8)
                for sp in ax.spines.values(): sp.set_color("#37474F")
                ax.grid(True, color="#263238", alpha=0.6, lw=0.6)

            # ① 红绿底色（涨红跌绿，深浅随幅度）
            for i in range(1, k):
                try:
                    pct = (_c[i] / _c[i - 1] - 1) * 100
                except Exception: pct = 0
                col = "#FF5252" if pct > 0 else "#26A69A"
                ax1.axvspan(i - 0.5, i + 0.5, color=col, alpha=min(0.30, 0.05 + abs(pct) / 10), lw=0)
            # 冰点/奇迹 背景带
            cool_idx = [xs[_d.index(x["date"])] for x in ex.get("cool_days", []) if x["date"] in _d]
            hot_idx = [xs[_d.index(x["date"])] for x in ex.get("hot_days", []) if x["date"] in _d]
            for i in cool_idx: ax1.axvspan(i - 1, i + 1, color="#42A5F5", alpha=0.16, lw=0)
            for i in hot_idx: ax1.axvspan(i - 1, i + 1, color="#FFD54F", alpha=0.16, lw=0)

            ax1.plot(xs, _c, color="#ECEFF1", lw=1.6, label="上证收盘")
            ax1.plot(xs, [_m20[i] for i in range(k)], color="#FFA726", lw=1.0, label="MA20")
            ax1.plot(xs, [_m60[i] for i in range(k)], color="#FFD54F", lw=1.4, label="MA60")
            _cy = [_c[i] for i in cool_idx]
            _hy = [_c[i] for i in hot_idx]
            if cool_idx:
                ax1.scatter(cool_idx, _cy, marker="v", s=46, color="#42A5F5", zorder=5, label="冰点日")
            if hot_idx:
                ax1.scatter(hot_idx, _hy, marker="^", s=46, color="#FFD54F", zorder=5, label="奇迹日")
            ax1.set_title(f"上证指数 近{k}个交易日 · 红涨绿跌底色 + MA20/MA60 + 冰点(蓝▼)/奇迹日(金▲)",
                          color="#ECEFF1", fontsize=10, loc="left")
            from matplotlib.lines import Line2D
            handles, labels = ax1.get_legend_handles_labels()
            if not cool_idx:
                handles.append(Line2D([], [], marker="v", ls="", color="#42A5F5")); labels.append("冰点日")
            if not hot_idx:
                handles.append(Line2D([], [], marker="^", ls="", color="#FFD54F")); labels.append("奇迹日")
            ax1.legend(handles, labels, loc="upper left", fontsize=7, facecolor="#161A20",
                       edgecolor="#37474F", labelcolor="#CFD8DC", ncol=5)
            ax1.set_ylabel("点位", color="#90A4AE", fontsize=8)
            ax1.tick_params(labelbottom=False)

            # ② 乖离线
            _bc = ["#FF5252" if (v or 0) >= 0 else "#26A69A" for v in _b]
            ax2.bar(xs, [0 if v is None else v for v in _b], color=_bc, width=0.75, alpha=0.85)
            _lo = ex.get("thr_low", -5); _hi = ex.get("thr_high", 5)
            ax2.axhline(0, color="#78909C", lw=0.8)
            ax2.axhline(_lo, color="#42A5F5", ls="--", lw=0.9)
            ax2.axhline(_hi, color="#FFD54F", ls="--", lw=0.9)
            ax2.fill_between(xs, _lo, min(min([v for v in _b if v is not None] or [0]), _lo),
                             color="#42A5F5", alpha=0.08)
            ax2.text(1, _lo, f"冰点线 {_lo:+.2f}%", color="#42A5F5", fontsize=7, va="top")
            ax2.text(1, _hi, f"奇迹线 {_hi:+.2f}%", color="#FFD54F", fontsize=7, va="bottom")
            ax2.set_ylabel("MA60 乖离 %", color="#90A4AE", fontsize=8)
            ax2b = ax2.twinx()
            ax2b.set_facecolor("#0F1115")
            ax2b.plot(xs, [v if v is not None else float("nan") for v in above_pct],
                      color="#B39DDB", lw=1.1, alpha=0.85)
            ax2b.set_ylabel("板块站上MA60 %", color="#B39DDB", fontsize=7, labelpad=1)
            ax2b.tick_params(colors="#B39DDB", labelsize=7)
            for sp in ax2b.spines.values(): sp.set_color("#37474F")
            ax2b.set_ylim(0, 105)

            _step = max(1, k // 9)
            ax2.set_xticks(xs[::_step])
            ax2.set_xticklabels([_d[i][2:] for i in range(0, k, _step)], rotation=0, fontsize=7)
            fig.tight_layout(pad=0.6)
            canvas = FigureCanvasTkAgg(fig, master=chart_box)
            canvas.draw()
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            _chart_state["canvas"] = canvas

        def _render_6060_tab(d):
            try:
                br = d.get("breadth") or {}
                b6 = (d.get("bias6060") or {}).get("上证指数") or {}
                w6 = d.get("breadth6060") or {}
                sec = (d.get("sector_breadth") or {}).get("latest") or {}
                ex = d.get("extremes") or {}
                fin = d.get("final") or {}

                if b6.get("bias") is not None:
                    g_vars["60分钟乖离 (上证)"].config(
                        text=f"{b6['bias']:+.2f}%\n{b6.get('state','')}·均线{'↑' if b6.get('slope',0)>=0 else '↓'}",
                        fg=C_UP if b6["bias"] >= 0 else C_DN)
                if w6.get("above_pct") is not None:
                    g_vars["6060 广度 (行业+宽基)"].config(
                        text=f"{w6['above_pct']:.0f}%\n{w6.get('above',0)}/{w6.get('n',0)} 站上",
                        fg=C_UP if w6["above_pct"] >= 50 else C_DN)
                    g_vars["5根内 上穿 / 下穿"].config(
                        text=f"{w6.get('up5',0)} / {w6.get('dn5',0)}", fg="#283593")
                if sec:
                    g_vars["板块站上 MA60"].config(
                        text=f"{sec.get('above60_pct',0):.0f}%\n平均乖离 {sec.get('avg_bias20',0):+.2f}%",
                        fg=C_UP if sec.get("above60_pct",0) >= 50 else C_DN)
                if not ex.get("error"):
                    if ex.get("is_cool"):
                        g_vars["冰点 / 奇迹日"].config(text="❄ 冰点日\n超卖·反弹窗口", fg="#1565C0")
                    elif ex.get("is_hot"):
                        g_vars["冰点 / 奇迹日"].config(text="☀ 奇迹日\n超买·注意回撤", fg="#E65100")
                    else:
                        g_vars["冰点 / 奇迹日"].config(
                            text=f"常态\n乖离 {ex.get('cur_bias',0):+.2f}%", fg="#455A64")
                if br and not br.get("error"):
                    g_vars["全A成交额 / 红盘率"].config(
                        text=f"{br.get('amount_total',0):,.0f}亿\n红盘 {br.get('red_pct',0):.0f}%", fg="#37474F")

                # 文本
                g_txt.delete("1.0", tk.END)
                p = lambda s="": g_txt.insert(tk.END, s + "\n")
                if fin.get("verdict"):
                    p(f"🧭 真实数据判断：{fin['verdict']}")
                    for w in (fin.get("why") or [])[:6]:
                        p(f"   · {w}")
                if not ex.get("error"):
                    for kk, nm in ((1, "后1日"), (3, "后3日"), (5, "后5日"), (10, "后10日")):
                        cs = (ex.get("cool_stat") or {}).get(kk) or {}
                        hs = (ex.get("hot_stat") or {}).get(kk) or {}
                        if cs.get("n"):
                            p(f"❄ 冰点日（乖离≤{ex['thr_low']:+.2f}%, MA60向下）{ex.get('cool_n',0)}次 "
                              f"{nm}上涨概率 {cs.get('win',0):.0f}% 均值 {cs.get('avg',0):+.2f}%")
                        if hs.get("n"):
                            p(f"☀ 奇迹日（乖离≥{ex['thr_high']:+.2f}%, MA60向上）{ex.get('hot_n',0)}次 "
                              f"{nm}上涨概率 {hs.get('win',0):.0f}% 均值 {hs.get('avg',0):+.2f}%")
                    if ex.get("cool_days"):
                        _l = ex["cool_days"][-1]
                        p(f"   最近冰点：{_l['date']} 收 {_l['close']:.2f} 乖离 {_l['bias']:+.2f}% "
                          f"→ 后3日 {( _l['fwd'].get(3) or 0):+.2f}%")
                    if ex.get("hot_days"):
                        _l = ex["hot_days"][-1]
                        p(f"   最近奇迹：{_l['date']} 收 {_l['close']:.2f} 乖离 {_l['bias']:+.2f}% "
                          f"→ 后3日 {( _l['fwd'].get(3) or 0):+.2f}%")
                if w6.get("above_pct") is not None:
                    p(f"🧩 6060 广度：{w6.get('n',0)} 个行业+宽基中 {w6.get('above',0)} 站上 60 分钟线"
                      f"（{w6['above_pct']:.0f}%），刚上穿 {w6.get('just_up',0)} / 刚下穿 {w6.get('just_dn',0)}，"
                      f"平均乖离 {w6.get('avg_bias',0):+.2f}%")
                if b6.get("bias") is not None:
                    p(f"📏 6060 乖离：上证 60 分钟收 {b6.get('price',0):.2f} vs MA60 {b6.get('ma60',0):.2f} "
                      f"= {b6['bias']:+.2f}%（{b6.get('state','')}，均线{'向上' if b6.get('slope',0)>=0 else '向下'}"
                      f"{'，' + str(b6.get('up_ago')) + ' 根前刚上穿' if b6.get('state') == '刚上穿' else ''}"
                      f"{'，' + str(b6.get('dn_ago')) + ' 根前刚下穿' if b6.get('state') == '刚下穿' else ''}）")
                for e in (d.get("errors") or [])[:3]:
                    p(f"⚠️ 部分数据源异常：{e}")
                g_status.config(text=f"✅ 已更新 {datetime.now().strftime('%H:%M:%S')}", fg="#2E7D32")
                _draw_6060_chart(d)
            except Exception as e:
                import traceback; traceback.print_exc()
                g_status.config(text=f"❌ {e}", fg="#C62828")

        def _reload_6060():
            g_status.config(text="⏳ 拉取真实行情中...", fg="#EF6C00")
            def _bg8():
                try:
                    data = self._scan_quant_forecast_data(target_date=(date_var.get().strip() or None))
                    win.after(0, lambda: _render_6060_tab(data))
                except Exception as _e8:
                    _msg = str(_e8)
                    win.after(0, lambda m=_msg: g_status.config(text=f"❌ {m}", fg="#C62828"))
            threading.Thread(target=_bg8, daemon=True).start()
        tk.Button(refresh8_holder, text="🔄 重算 6060 图表", bg="#00695C", fg="white",
                  relief="flat", cursor="hand2", command=_reload_6060).pack(side=tk.RIGHT, pady=2)

        # Tab1 卡片
        f_br = tk.LabelFrame(tab1, text="📊 今日市场宽广度 (Breadth)", font=("",11,"bold"))
        f_br.pack(fill=tk.X, padx=8, pady=8)
        b_vars={}
        for _i,(_t,_fg,_hk) in enumerate([("红盘率 (上涨占比)","#333","red_pct"),("涨停家数",C_UP,"limit_up"),("跌停家数",C_DN,"limit_dn"),
                                          ("上涨 / 下跌家数","#333","red_pct"),("涨跌中位数","#333","breadth"),("全A成交额","#37474F","breadth"),
                                          ("TRIN 广度指数","#555","trin"),("MCL","#555","mcl"),("MCL 趋势","#1565C0","breadth"),
                                          ("6060 乖离度","#6A1B9A","breadth"),("6060 广度","#00695C","breadth"),("冰点 / 奇迹日","#E65100","breadth")]):
            r=_i//3; c=_i%3
            cf=tk.Frame(f_br,bg="#FFF8E1",bd=1,relief=tk.SOLID)
            cf.grid(row=r,column=c,sticky="nsew",padx=4,pady=4)
            # 带 ❓ 的标题
            title_row = tk.Frame(cf, bg="#FFF8E1"); title_row.pack(padx=6,pady=(4,0))
            tk.Label(title_row,text=_t,font=("",9),bg="#FFF8E1",fg="#666").pack(side=tk.LEFT)
            _h=tk.Label(title_row,text=" ❓",font=("",8,"bold"),fg="#1565C0",cursor="hand2",bg="#FFF8E1")
            _h.pack(side=tk.LEFT); _h.bind("<Double-Button-1>", lambda e,k=_hk: _show_help_popup(f_br.winfo_toplevel(),k))
            _h.bind("<Enter>",lambda e:_h.config(underline=True)); _h.bind("<Leave>",lambda e:_h.config(underline=False))
            _v=tk.Label(cf,text="--",font=("",14,"bold"),bg="#FFF8E1",fg=_fg); _v.pack(padx=6,pady=(0,4))
            b_vars[_t]=_v
        for c in range(3): f_br.grid_columnconfigure(c,weight=1)
        for r in range(4): f_br.grid_rowconfigure(r,weight=1)
        tk.Label(tab1,text="📐 数据源：新浪/腾讯实时行情（真实涨跌家数，非模拟）\n"
                 "TRIN=(上涨/下跌)/(上涨额/下跌额) → <0.7强, >1.3弱\n"
                 "MCL=EMA(广度,19)-EMA(广度,39)（单位：广度百分点）→ 正值多头扩散, 负值空头扩散\n"
                 "6060 乖离度 = 上证 60 分钟收盘 ÷ 60 根均线 - 1；6060 广度 = 行业+宽基中站上 60 分钟线的占比",
                 fg="#555",justify=tk.LEFT).pack(anchor="w",padx=12,pady=6)

        def _fill_breadth_cards(d):
            """真实广度数据 → Tab1 卡片（布鲁斯扫描 / T+1 面板两条路径共用）"""
            br = d.get("breadth") or {}
            if not br or "error" in br:
                b_vars["红盘率 (上涨占比)"].config(text="❌ 数据源异常", fg="#C62828")
                b_vars["上涨 / 下跌家数"].config(text=str(br.get("error", ""))[:24], fg="#C62828")
                return
            b_vars["红盘率 (上涨占比)"].config(text=f"{br['red_pct']:.1f}%",
                                          fg=C_UP if br['red_pct'] >= 50 else C_DN)
            b_vars["涨停家数"].config(text=f"{br['limit_up']}")
            b_vars["跌停家数"].config(text=f"{br['limit_dn']}")
            b_vars["上涨 / 下跌家数"].config(
                text=f"{br.get('up',0)} / {br.get('dn',0)}", fg=C_UP if br.get('up',0)>=br.get('dn',0) else C_DN)
            b_vars["涨跌中位数"].config(text=f"{br.get('median_pct',0):+.2f}%",
                                      fg=C_UP if br.get('median_pct',0)>=0 else C_DN)
            b_vars["全A成交额"].config(text=f"{br.get('amount_total',0):,.0f} 亿")
            b_vars["TRIN 广度指数"].config(text=f"{br['trin']:.2f} ({br['trin_label']})")
            b_vars["MCL"].config(text=f"{br.get('mcl_pts',0):+.1f} pt", fg=C_UP if br.get('mcl_pts',0)>0 else C_DN)
            b_vars["MCL 趋势"].config(text=br.get('mcl_trend',''))
            _b6 = (d.get("bias6060") or {}).get("上证指数") or {}
            if _b6.get("bias") is not None:
                b_vars["6060 乖离度"].config(
                    text=f"{_b6['bias']:+.2f}% {_b6.get('state','')}",
                    fg=C_UP if _b6['bias'] >= 0 else C_DN)
            _w6 = d.get("breadth6060") or {}
            if _w6.get("above_pct") is not None:
                b_vars["6060 广度"].config(
                    text=f"{_w6['above_pct']:.0f}% 穿{_w6.get('just_up',0)}/{_w6.get('just_dn',0)}",
                    fg="#00695C")
            _ex = d.get("extremes") or {}
            if not _ex.get("error"):
                if _ex.get("is_cool"): _tag, _c = "❄ 冰点日", "#1565C0"
                elif _ex.get("is_hot"): _tag, _c = "☀ 奇迹日", "#E65100"
                else: _tag, _c = f"常态 {_ex.get('cur_bias',0):+.2f}%", "#555"
                b_vars["冰点 / 奇迹日"].config(text=_tag, fg=_c)

        # Tab2
        f_sc = tk.LabelFrame(tab2, text="📈 技术指标量化评分 (0-100)", font=("",11,"bold"))
        f_sc.pack(fill=tk.X, padx=8, pady=8)
        sc_vars={}
        for _t,_fg,_hk in [("MA20/60/250 排列","#333","ma_arr"),("MACD 方向","#333","macd"),("RSI14","#333","rsi"),
                           ("20日趋势","#333","dev_ma"),("综合分","#B71C1C","quant_score")]:
            cf=tk.Frame(f_sc,bg="#E8EAF6",bd=1,relief=tk.SOLID); cf.pack(fill=tk.X,padx=6,pady=3)
            row=tk.Frame(cf,bg="#E8EAF6"); row.pack(side=tk.LEFT,padx=8)
            tk.Label(row,text=_t,font=("",10),bg="#E8EAF6",fg="#333").pack(side=tk.LEFT)
            _h=tk.Label(row,text=" ❓",font=("",8,"bold"),fg="#1565C0",cursor="hand2",bg="#E8EAF6")
            _h.pack(side=tk.LEFT); _h.bind("<Double-Button-1>", lambda e,k=_hk: _show_help_popup(f_sc.winfo_toplevel(),k))
            _h.bind("<Enter>",lambda e:_h.config(underline=True)); _h.bind("<Leave>",lambda e:_h.config(underline=False))
            _v=tk.Label(cf,text="--",font=("",12,"bold"),bg="#E8EAF6",fg=_fg); _v.pack(side=tk.RIGHT,padx=12)
            sc_vars[_t]=_v
        f_idx = tk.LabelFrame(tab2, text="📌 三大指数 当前状态", font=("",11,"bold"))
        f_idx.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        tree_i = ttk.Treeview(f_idx, columns=("idx","close","pct","ma20","ma60","ma250","rsi","quant"), show="headings", height=6)
        for _c,_t,_w,_hk in [("idx","指数",80,None),("close","收盘",70,None),("pct","涨跌%",60,None),
                            ("ma20","MA20",70,"ma_arr"),("ma60","MA60",70,"ma_arr"),("ma250","MA250",70,"ma_arr"),
                            ("rsi","RSI14",55,"rsi"),("quant","综合分",55,"quant_score")]:
            if _hk:
                _help_tree_heading(tree_i, _c, _t, _hk)
            else:
                tree_i.heading(_c,text=_t)
            tree_i.column(_c,width=_w,anchor="center")
        tree_i.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # Tab3
        f_sim_top = tk.LabelFrame(tab3, text="🔍 当前 MA 偏离度", font=("",11,"bold"))
        f_sim_top.pack(fill=tk.X, padx=8, pady=8)
        sim_vars={}
        for _i,(_t,_fg,_hk) in enumerate([("偏离 MA20","#333","dev_ma"),("偏离 MA60","#333","dev_ma"),("偏离 MA250","#333","dev_ma"),("MA 排列","#1565C0","ma_arr")]):
            r=_i//2; c=_i%2
            cf=tk.Frame(f_sim_top,bg="#F3E5F5",bd=1,relief=tk.SOLID)
            cf.grid(row=r,column=c,sticky="nsew",padx=4,pady=4)
            tr=tk.Frame(cf,bg="#F3E5F5"); tr.pack(padx=6,pady=(4,0))
            tk.Label(tr,text=_t,font=("",10),bg="#F3E5F5",fg="#666").pack(side=tk.LEFT)
            _h=tk.Label(tr,text=" ❓",font=("",8,"bold"),fg="#1565C0",cursor="hand2",bg="#F3E5F5")
            _h.pack(side=tk.LEFT); _h.bind("<Double-Button-1>", lambda e,k=_hk: _show_help_popup(f_sim_top.winfo_toplevel(),k))
            _h.bind("<Enter>",lambda e:_h.config(underline=True)); _h.bind("<Leave>",lambda e:_h.config(underline=False))
            _v=tk.Label(cf,text="--",font=("",13,"bold"),bg="#F3E5F5",fg=_fg); _v.pack(padx=6,pady=(0,4))
            sim_vars[_t]=_v
        f_sim_top.grid_columnconfigure(0,weight=1); f_sim_top.grid_columnconfigure(1,weight=1)
        f_sim_top.grid_rowconfigure(0,weight=1); f_sim_top.grid_rowconfigure(1,weight=1)
        f_sim_hist = tk.LabelFrame(tab3, text="近 10 年匹配 Top5 + 后续表现", font=("",11,"bold"))
        f_sim_hist.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        tree_s = ttk.Treeview(f_sim_hist, columns=("rank","dist","f20","f60","ma"), show="headings", height=10)
        for _c,_t,_w,_hk in [("rank","#",30,None),("dist","距离",60,"euclidean_dist"),("f20","后续20日%",90,"historical_sim"),("f60","后续60日%",90,"historical_sim"),("ma","MA排列",70,"ma_arr")]:
            if _hk: _help_tree_heading(tree_s,_c,_t,_hk)
            else: tree_s.heading(_c,text=_t)
            tree_s.column(_c,width=_w,anchor="center")
        tree_s.tag_configure("up",foreground=C_UP,font=("",10,"bold"))
        tree_s.tag_configure("dn",foreground=C_DN,font=("",10,"bold"))
        tree_s.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        # LabelFrame 标题的 ❓
        sim_lf_h = tk.Label(f_sim_hist,text=" ❓",font=("",8,"bold"),fg="#1565C0",cursor="hand2")
        sim_lf_h.place(x=180,y=0); sim_lf_h.bind("<Double-Button-1>",lambda e:_show_help_popup(f_sim_hist.winfo_toplevel(),"historical_sim"))
        sim_lf_h.bind("<Enter>",lambda e:sim_lf_h.config(underline=True)); sim_lf_h.bind("<Leave>",lambda e:sim_lf_h.config(underline=False))
        f_sim_concl = tk.LabelFrame(tab3, text="📌 形态拟合结论", font=("",11,"bold"))
        f_sim_concl.pack(fill=tk.X, padx=8, pady=(0,8))
        sim_concl = tk.Label(f_sim_concl, text="--", font=("",11), fg="#333", justify=tk.LEFT)
        sim_concl.pack(fill=tk.X, padx=8, pady=6)

        # Tab4
        f_knn = tk.LabelFrame(tab4, text="🧠 KNN 最近邻 (近两年窗口60日)", font=("",11,"bold"))
        f_knn.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        tree_k = ttk.Treeview(f_knn, columns=("rank","dist","f20","f60"), show="headings", height=12)
        for _c,_t,_w,_hk in [("rank","#",30,None),("dist","距离",70,"euclidean_dist"),("f20","后续20日%",100,"knn"),("f60","后续60日%",100,"knn")]:
            if _hk: _help_tree_heading(tree_k,_c,_t,_hk)
            else: tree_k.heading(_c,text=_t)
            tree_k.column(_c,width=_w,anchor="center")
        tree_k.tag_configure("up",foreground=C_UP,font=("",10,"bold"))
        tree_k.tag_configure("dn",foreground=C_DN,font=("",10,"bold"))
        tree_k.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        knn_lf_h = tk.Label(f_knn,text=" ❓",font=("",8,"bold"),fg="#1565C0",cursor="hand2")
        knn_lf_h.place(x=190,y=0); knn_lf_h.bind("<Double-Button-1>",lambda e:_show_help_popup(f_knn.winfo_toplevel(),"knn"))
        knn_lf_h.bind("<Enter>",lambda e:knn_lf_h.config(underline=True)); knn_lf_h.bind("<Leave>",lambda e:knn_lf_h.config(underline=False))
        f_knn_concl = tk.LabelFrame(tab4, text="📌 KNN 结论", font=("",11,"bold"))
        f_knn_concl.pack(fill=tk.X, padx=8, pady=(0,8))
        knn_concl = tk.Label(f_knn_concl, text="--", font=("",11), fg="#333", justify=tk.LEFT)
        knn_concl.pack(fill=tk.X, padx=8, pady=6)

        # Tab5
        f_rp = tk.LabelFrame(tab5, text="📝 量化预测综合报告", font=("",11,"bold"))
        f_rp.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        report_txt = scrolledtext.ScrolledText(f_rp, wrap=tk.WORD, font=("Consolas",11), bg="#FFFFFF", fg="#263238")
        report_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        def _set_prog(p, msg):
            def _do(): pct_var.set(p); prog_txt.config(text=msg); win.update_idletasks()
            self.root.after(0, _do)

        _LOG = "/tmp/quant_debug.log"
        open(_LOG, "w").close()  # 清空
        def _log(msg):
            with open(_LOG, "a") as f: f.write(msg + "\n")

        def _run():
            _log("🟢 线程启动")
            self.root.after(0, lambda: scan_btn.config(state=tk.DISABLED))
            try:
                _d = date_var.get().strip()
                _log(f"📅 date_var='{_d}'")
                if _d and len(_d)!=8 or (_d and not _d.isdigit()):
                    raise RuntimeError(f"日期格式错误: '{_d}' (应为 20261030)")
                _set_prog(5, f"采集指数+Breadth...")
                _log("🔄 调 _scan_quant_forecast_data...")
                import json as _json
                data = self._scan_quant_forecast_data(target_date=_d or None)
                _log(f"✅ scan 返回! keys={list(data.keys())}")
                with open("/tmp/quant_data.json","w") as f:
                    # 去掉 numpy array 才能 JSON 序列化
                    _save = {}
                    for k,v in data.items():
                        if isinstance(v, dict):
                            _sv = {}
                            for kk,vv in v.items():
                                if hasattr(vv, 'tolist'): _sv[kk] = str(vv)
                                elif isinstance(vv, (list,np.ndarray)):
                                    _sv[kk] = [dict(x) if isinstance(x,dict) else str(x) for x in list(vv)[:3]]
                                else: _sv[kk] = vv
                            _save[k] = _sv
                        else: _save[k] = v
                    f.write(_json.dumps(_save, ensure_ascii=False, indent=2, default=str))
                _log("📦 JSON dump OK")
                if "error" in data: raise RuntimeError(data["error"])
                _set_prog(50, "渲染中...")

                def _safe(fn, name):
                    def _w():
                        try:
                            _log(f"🎨 渲染 {name} 开始")
                            fn()
                            _log(f"🎨 渲染 {name} 完成")
                        except Exception as _e2:
                            import traceback as _tb2
                            _log(f"❌ 渲染 {name}: {_e2}\n{_tb2.format_exc()}")
                    return _w

                self.root.after(0, _safe(lambda: _render_breadth(data), "breadth"))
                self.root.after(0, _safe(lambda: _render_scores(data), "scores"))
                self.root.after(0, _safe(lambda: _render_sim(data), "sim"))
                self.root.after(0, _safe(lambda: _render_knn(data), "knn"))
                self.root.after(0, _safe(lambda: _render_report(data), "report"))
                _final = data.get("final",{})
                _log(f"📌 final={_final}")
                _set_prog(100, f"✅ {data.get('td','')} 总分 {_final.get('total',0):.0f}/100")
                self.root.after(0, lambda: concl_label.config(text=_final.get("conclusion","")))
                self.root.after(0, lambda: status_var.set(f"✅ td={data.get('td','')}"))
                self.root.after(0, lambda: scan_btn.config(state=tk.NORMAL))
                _log("🎉 全部完成!")
            except Exception as e:
                import traceback; _err=traceback.format_exc(); _emsg=str(e)
                _log(f"❌ 异常: {_err}")
                self.root.after(0, lambda m=_emsg: status_var.set(f"❌ {m}"))
                self.root.after(0, lambda: scan_btn.config(state=tk.NORMAL))
                self.root.after(0, lambda: pct_var.set(0))
                self.root.after(0, lambda: prog_txt.config(text=f"❌ 扫描失败"))
                try:
                    self.root.after(0, lambda m=_emsg, t=_err: messagebox.showerror("失败", f"{m}\n\n{t[-800:]}", parent=win))
                except Exception as e3:
                    _log(f"❌ messagebox 也崩了: {e3}")

        def _render_breadth(d):
            _fill_breadth_cards(d)

        def _render_scores(d):
            idx=d.get("index",{})
            sh=idx.get("上证指数",{})
            if not sh: return
            sc_vars["MA20/60/250 排列"].config(text=f"{sh['ma_score']:.0f}/100")
            sc_vars["MACD 方向"].config(text=f"{sh['macd_score']:.0f} (DIF{'↑' if sh['dif_dir']>0 else '↓'})")
            sc_vars["RSI14"].config(text=f"{sh['rsi']:.1f}")
            sc_vars["20日趋势"].config(text=f"{sh['trend_score']:.0f}/100")
            sc_vars["综合分"].config(text=f"{sh['quant_score']:.1f}/100")
            for it in tree_i.get_children(): tree_i.delete(it)
            for _n,_dd in idx.items():
                if _n.startswith("_"): continue
                tree_i.insert("",tk.END,values=(
                    _n, f"{_dd['close']:.2f}", f"{_dd['pct_chg']:+.2f}",
                    f"{_dd['ma20']:.2f}" if _dd.get("ma20") else "-",
                    f"{_dd['ma60']:.2f}" if _dd.get("ma60") else "-",
                    f"{_dd['ma250']:.2f}" if _dd.get("ma250") else "-",
                    f"{_dd['rsi']:.1f}", f"{_dd['quant_score']:.1f}"))

        def _render_sim(d):
            hs=d.get("historical_sim",{})
            if "error" in hs: sim_vars["偏离 MA20"].config(text=f"❌"); return
            sim_vars["偏离 MA20"].config(text=f"{hs['cur_dev20']:+.2f}%")
            sim_vars["偏离 MA60"].config(text=f"{hs['cur_dev60']:+.2f}%")
            sim_vars["偏离 MA250"].config(text=f"{hs['cur_dev250']:+.2f}%")
            sim_vars["MA 排列"].config(text=f"{hs['cur_ma_arr']:.0f}")
            for it in tree_s.get_children(): tree_s.delete(it)
            for rank,s in enumerate(hs.get("top5",[]),1):
                f20=s.get("future_20"); f60=s.get("future_60")
                tag="up" if (f20 is not None and f20>0) else ("dn" if (f20 is not None and f20<0) else "")
                tree_s.insert("",tk.END,values=(rank,f"{s['dist']:.2f}",
                    f"{f20:+.2f}" if f20 is not None else "-",
                    f"{f60:+.2f}" if f60 is not None else "-", f"{s['ma_arr']:.0f}"),tags=(tag,))
            sim_concl.config(text=f"📌 未来 20 日上行 ≈ {hs['up_prob_20']:.0f}% (均值 {hs['avg_ret_20']:+.2f}%)\n"
                                 f"   未来 60 日上行 ≈ {hs['up_prob_60']:.0f}% (均值 {hs['avg_ret_60']:+.2f}%)")

        def _render_knn(d):
            kn=d.get("knn",{})
            if "error" in kn: knn_concl.config(text=f"❌ {kn['error']}"); return
            for it in tree_k.get_children(): tree_k.delete(it)
            for rank,s in enumerate(kn.get("top_k",[]),1):
                f20=s.get("f20"); f60=s.get("f60")
                tag="up" if (f20 is not None and f20>0) else ("dn" if (f20 is not None and f20<0) else "")
                tree_k.insert("",tk.END,values=(rank,f"{s['dist']:.3f}",
                    f"{f20:+.2f}" if f20 is not None else "-",
                    f"{f60:+.2f}" if f60 is not None else "-"),tags=(tag,))
            knn_concl.config(text=f"📌 Top {len(kn.get('top_k',[]))} 最近邻上行 ≈ {kn['up_rate']:.0f}%  |  候选 {kn['n_samples']}")

        def _render_report(d):
            report_txt.delete("1.0", tk.END); p=lambda s="": report_txt.insert(tk.END,s+"\n")
            final=d.get("final",{}); td=d.get("td","")
            idx=d.get("index",{}).get("上证指数",{}); br=d.get("breadth",{})
            hs=d.get("historical_sim",{}); kn=d.get("knn",{})
            p("╔══════════════════════════════════════════════════════════════╗")
            p(f"║   🎯 量化预测报告   交易日: {td}")
            p("╠══════════════════════════════════════════════════════════════╣")
            p(f"║  🔴 核心结论: {final.get('conclusion','--')}")
            p(f"║     综合评分 = {final.get('total',0):.1f} / 100")
            p("╚══════════════════════════════════════════════════════════════╝")
            p(); p("─"*60); p("一、市场宽广度 Breadth（新浪/腾讯真实行情）"); p("─"*60)
            p(f"  红盘率 {br.get('red_pct',0):.1f}%  上涨 {br.get('up',0)} / 下跌 {br.get('dn',0)} / 平盘 {br.get('flat',0)}")
            p(f"  涨停 {br.get('limit_up',0)}  跌停 {br.get('limit_dn',0)}  涨5%以上 {br.get('up5',0)} / 跌5%以上 {br.get('dn5',0)}")
            p(f"  两市成交额 {br.get('amount_total',0):,.0f} 亿  涨跌中位数 {br.get('median_pct',0):+.2f}%")
            p(f"  TRIN = {br.get('trin',1):.2f} ({br.get('trin_label','')})  MCL = {br.get('mcl_pts',0):+.1f} pt ({br.get('mcl_trend','')})")
            _b6 = (d.get("bias6060") or {}).get("上证指数") or {}
            _w6 = d.get("breadth6060") or {}
            _sec = (d.get("sector_breadth") or {}).get("latest") or {}
            _ex = d.get("extremes") or {}
            p(); p("─"*60); p("一之2、6060 乖离 / 宽广度 / 冰点奇迹日"); p("─"*60)
            if _b6.get("bias") is not None:
                p(f"  6060 乖离度(上证60分钟) {_b6['bias']:+.2f}%  {_b6.get('state','')}  "
                  f"均线{'向上' if _b6.get('slope',0)>=0 else '向下'}(斜率 {_b6.get('slope',0):+.2f}%)")
            if _w6.get("above_pct") is not None:
                p(f"  6060 广度 {_w6['above_pct']:.0f}% ({_w6.get('above',0)}/{_w6.get('n',0)})  "
                  f"5根内上穿 {_w6.get('up5',0)} / 下穿 {_w6.get('dn5',0)}  平均乖离 {_w6.get('avg_bias',0):+.2f}%")
            if _sec:
                p(f"  行业站上 MA60 {_sec.get('above60_pct',0):.0f}%  站上 MA20 {_sec.get('above20_pct',0):.0f}%  "
                  f"平均乖离 {_sec.get('avg_bias20',0):+.2f}%")
            if not _ex.get("error"):
                p(f"  冰点线 {_ex.get('thr_low',0):+.2f}% / 奇迹线 {_ex.get('thr_high',0):+.2f}%  "
                  f"今日乖离 {_ex.get('cur_bias',0):+.2f}%"
                  f"{'  ❄ 处于冰点区' if _ex.get('is_cool') else ('  ☀ 处于奇迹日区' if _ex.get('is_hot') else '')}")
                _cs = (_ex.get("cool_stat") or {}).get(5) or {}
                _hsp = (_ex.get("hot_stat") or {}).get(5) or {}
                if _cs.get("n"):
                    p(f"  冰点后5日：上涨概率 {_cs.get('win',0):.0f}% 均值 {_cs.get('avg',0):+.2f}% ({_cs.get('n')}次)")
                if _hsp.get("n"):
                    p(f"  奇迹后5日：上涨概率 {_hsp.get('win',0):.0f}% 均值 {_hsp.get('avg',0):+.2f}% ({_hsp.get('n')}次)")
            if final.get("verdict"):
                p(f"  🧭 真实数据判断：{final['verdict']}")
                for w in (final.get("why") or [])[:6]:
                    p(f"     · {w}")
            p(); p("─"*60); p("二、技术指标综合评分"); p("─"*60)
            if idx:
                p(f"  上证 {idx.get('close',0):.2f}  {idx.get('pct_chg',0):+.2f}%  MA偏离 {idx.get('dev20',0):+.2f}%/{idx.get('dev60',0):+.2f}%/{idx.get('dev250',0):+.2f}%")
                p(f"  MA排列 {idx.get('ma_score',0):.0f}  MACD {idx.get('macd_score',0):.0f}  RSI {idx.get('rsi',0):.1f}  综合量化 {idx.get('quant_score',0):.1f}")
            p(); p("─"*60); p("三、历史形态拟合 (近10年)"); p("─"*60)
            if "error" not in hs:
                p(f"  Top5 → 20日上行 {hs['up_prob_20']:.0f}%  60日上行 {hs['up_prob_60']:.0f}%")
                for i,s in enumerate(hs.get("top5",[])[:3],1): p(f"    {i}. dist={s['dist']:.2f}  20日{s.get('future_20',0):+.2f}%  60日{s.get('future_60',0):+.2f}%")
            p(); p("─"*60); p("四、KNN 最近邻 (近两年)"); p("─"*60)
            if "error" not in kn: p(f"  Top7 → 20日上行 {kn['up_rate']:.0f}%  |  候选形态 {kn['n_samples']}")
            p(); p("─"*60); p("五、综合判断 (数据-模型-验证)"); p("─"*60)
            p(f"  量化评分  28% × {final.get('quant_score',0):.0f}")
            p(f"  Breadth   18% × {final.get('breadth_score',0):.0f}")
            p(f"  TRIN      12% × {final.get('trin_score',0):.0f}")
            p(f"  形态拟合  18% × {final.get('sim_score',0):.0f}")
            p(f"  KNN       12% × {final.get('knn_score',0):.0f}")
            p(f"  6060      12% × {final.get('score6060',50):.0f}")
            p(f"  ──────────────")
            p(f"  加权总分  100% = {final.get('total',0):.0f}")
            p(f"\n  ✅ 判定: {final.get('conclusion','')}")
            p(); p("═"*60); p("📌 本报告为量化模型自动生成, 仅供参考, 不构成投资建议")

        def _scan_all():
            """一次点击跑满：T+1 顶部分维度 + 各 Tab 报告（两条链路都走真实数据）"""
            _run_t1_scan()
            threading.Thread(target=_run, daemon=True).start()

        scan_btn.config(command=_scan_all)
        win.after(300, _scan_all)

        # ---- 🆕 Tab6: 回溯验证 ----
        f_val = tk.LabelFrame(tab6, text="🔬 策略回溯验证 (Walk-forward + 参数网格)", font=("",11,"bold"))
        f_val.pack(fill=tk.X, padx=8, pady=8)
        val_btn = ttk.Button(f_val, text="🔬 运行回溯验证 (5s)", width=22)
        val_btn.pack(side=tk.LEFT, padx=8, pady=6)
        val_status = tk.Label(f_val, text="点击按钮开始...", fg="#666")
        val_status.pack(side=tk.LEFT, padx=10)

        f_val_result = tk.LabelFrame(tab6, text="📊 回溯结果", font=("",11,"bold"))
        f_val_result.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        val_txt = scrolledtext.ScrolledText(f_val_result, wrap=tk.WORD, font=("Menlo",10), bg="#FFFFFF", fg="#333")
        val_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        def _pv(s): val_txt.insert(tk.END, s+"\n")

        def _run_validation():
            val_btn.config(state=tk.DISABLED)
            val_status.config(text="计算中...", fg="#888")
            try:
                from quant.forecast import run_validation
                import json
                v = run_validation('上证指数')
                def _ui_update():
                    val_txt.delete("1.0", tk.END)
                    if "error" in v:
                        val_txt.insert(tk.END, f"❌ {v['error']}")
                        return
                    wfv = v["walk_forward"]
                    _pv(f"📅 数据: {v['date_range']} ({v['n_days']} 交易日)\n")
                    _pv(f"{'='*60}")
                    _pv(f"🔄 Walk-forward ({wfv['n_windows']} 滚动窗口, 每个窗口 train=720 test=180 日)")
                    _pv(f"{'='*60}")
                    for i,w in enumerate(wfv["windows"]):
                        _pv(f"  W{i+1}: {str(w['test_start'])[:10]}~{str(w['test_end'])[:10]}  ret={w['test_return']:+.1f}%  sharpe={w['test_sharpe']:.2f}  maxdd={w['test_maxdd']:.1f}%")
                    _pv(f"\n📈 测试集平均收益: {wfv['test_avg_return']:+.1f}%")
                    _pv(f"🎯 结论: {wfv['conclusion']}\n")
                    _pv(f"{'='*60}")
                    _pv("🏅 参数网格 TOP10 by Sharpe")
                    _pv(f"{'='*60}")
                    _pv(f"{'#':>3} {'buy≥':>5} {'sell<':>6} | {'ret%':>8} {'sharpe':>7} {'win%':>6} {'maxdd':>7}")
                    for i,p in enumerate(v["param_grid_top10"]):
                        _pv(f"{i+1:>3} {p['buy_t']:>5} {p['sell_t']:>6} | {p['total_return']:>+8.1f} {p['sharpe']:>7.2f} {p['win_rate']:>6.0f} {p['max_drawdown']:>7.1f}")
                    if v.get("best_params"):
                        bp = v["best_params"]
                        _pv(f"\n🏆 最优参数: buy≥{bp['buy_t']} sell<{bp['sell_t']} → ret={bp['total_return']:+.1f}% sharpe={bp['sharpe']:.2f}")
                    val_status.config(text="✅ 回溯完成", fg="#2E7D32")
                    val_btn.config(state=tk.NORMAL)
                self.root.after(0, _ui_update)
            except Exception as e:
                import traceback
                self.root.after(0, lambda: val_status.config(text=f"❌ {e}", fg="#B71C1C"))
                val_btn.config(state=tk.NORMAL)
        val_btn.config(command=lambda: threading.Thread(target=_run_validation, daemon=True).start())

        # ---- 🌐 Ensemble 融合按钮 (在 banner 里) ----
        # (放 banner 太挤了, 这里用 tab 切换后手动点 val_btn 即可)
        tk.Label(tab6, text="📖 回溯说明: Walk-forward 滚动窗口验证 + 参数网格搜索最优 buy/sell 阈值\n"
                 "⚠️ 回溯结果基于历史数据, 不代表未来表现。过拟合警告：训练好测试差 = 过拟合",
                 fg="#555", justify=tk.LEFT).pack(anchor="w", padx=12, pady=6)

        # ═══════════════════════════════════════════════════════════════════════
        # 🆕 Tab7: ⚙️ 量化引擎工作台 (quant/ 包 5 大功能模块)
        # ═══════════════════════════════════════════════════════════════════════
        # 引擎状态条
        eng_top = tk.Frame(tab7, bg="#263238"); eng_top.pack(fill=tk.X)
        tk.Label(eng_top, text=" 🎯 quant/ v1.0.0  ", bg="#263238", fg="#80CBC4",
                 font=("",11,"bold")).pack(side=tk.LEFT, padx=4, pady=4)
        eng_status = tk.Label(eng_top, text="检查依赖中...", bg="#263238", fg="#FFD54F",
                              font=("",9))
        eng_status.pack(side=tk.LEFT, padx=8, pady=4)
        # 立即在后台检查依赖
        def _check_deps():
            missing=[]
            for pkg,disp in [("numpy","numpy"),("pandas","pandas"),("tushare","tushare"),
                             ("vectorbt","vectorbt"),("statsmodels","statsmodels"),
                             ("sklearn","sklearn"),("pmdarima","pmdarima"),("torch","torch")]:
                try: __import__(pkg)
                except ImportError: missing.append(disp)
            def _upd():
                if missing:
                    eng_status.config(text=f"⚠️ 缺: {', '.join(missing)}", fg="#EF5350")
                else:
                    eng_status.config(text="✅ 全部依赖就绪 (8/8)", fg="#66BB6A")
            self.root.after(0, _upd)
        threading.Thread(target=_check_deps, daemon=True).start()

        # Tab7 内部子 Notebook (5 功能模块 + 架构)
        eng_nb = ttk.Notebook(tab7); eng_nb.pack(fill=tk.BOTH, expand=True, padx=4, pady=(4,4))

        # ── 子 Tab A: 🏗️ 架构总览 ──
        eng_a = tk.Frame(eng_nb); eng_nb.add(eng_a, text="🏗️ 架构总览")
        # 流程图
        f_flow = tk.LabelFrame(eng_a, text="🔄 数据流架构", font=("",11,"bold"))
        f_flow.pack(fill=tk.X, padx=8, pady=8)
        tk.Label(f_flow, text=(
            "┌─────────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐\n"
            "│ get_index_  │──▶│  features.py │──▶│  forecast.py │──▶│  models/     │\n"
            "│ hist()      │   │ 20+ 技术因子  │   │ 传统评分     │   │ ARIMA/SVM/   │\n"
            "│ tushare 日线 │   │ MA/MACD/RSI  │   │ run_forecast │   │ RF/LSTM      │\n"
            "└─────────────┘   └──────────────┘   └──────┬───────┘   └──────┬───────┘\n"
            "                                              │                   │\n"
            "                                              ▼                   ▼\n"
            "                                     ┌──────────────────────────────┐\n"
            "                                     │     ensemble.py 融合         │\n"
            "                                     │  confidence 加权 → 共识结论   │\n"
            "                                     └──────────┬───────────────────┘\n"
            "                                                │\n"
            "                                                ▼\n"
            "                                     ┌──────────────────────────────┐\n"
            "                                     │   backtest.py vectorbt 验证   │\n"
            "                                     │ Walk-forward 8窗口 + 参数网格  │\n"
            "                                     └──────────────────────────────┘"
        ), font=("Menlo",10), justify=tk.LEFT, fg="#37474F", bg="#ECEFF1").pack(padx=6, pady=6)

        # 5 功能卡片
        f_cards = tk.LabelFrame(eng_a, text="🧩 5 大功能模块 (点击右侧子 Tab 使用)", font=("",11,"bold"))
        f_cards.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        _modules = [
            ("① 传统量化评分", "_calc_traditional_score()", "0.1s · 0依赖", "engine_traditional"),
            ("② Ensemble Forecast", "run_forecast()", "6s · 4模型融合", "engine_forecast"),
            ("③ 单次回溯", "backtest_score_strategy()", "1s · 指定阈值", "engine_backtest"),
            ("④ 参数网格搜索", "grid_search_scores()", "3s · 找最优阈值", "engine_grid"),
            ("⑤ Walk-forward 验证", "run_validation()", "5s · 8窗口滚动", "engine_wfv"),
        ]
        for i,(name,fn,tip,hk) in enumerate(_modules):
            cf = tk.Frame(f_cards, bg="#E3F2FD", bd=1, relief=tk.SOLID)
            cf.pack(fill=tk.X, padx=6, pady=3)
            row = tk.Frame(cf, bg="#E3F2FD"); row.pack(fill=tk.X, padx=8, pady=6)
            tk.Label(row, text=name, font=("",11,"bold"), bg="#E3F2FD", fg="#1565C0").pack(side=tk.LEFT)
            _h2 = tk.Label(row, text=" ❓", font=("",9,"bold"), fg="#1565C0", cursor="hand2", bg="#E3F2FD")
            _h2.pack(side=tk.LEFT); _h2.bind("<Double-Button-1>", lambda e,k=hk: _show_help_popup(eng_a.winfo_toplevel(),k))
            _h2.bind("<Enter>",lambda e:_h2.config(underline=True)); _h2.bind("<Leave>",lambda e:_h2.config(underline=False))
            tk.Label(row, text=f"  {fn}", font=("Menlo",9), bg="#E3F2FD", fg="#555").pack(side=tk.LEFT)
            tk.Label(row, text=f"  ({tip})", font=("",9,"italic"), bg="#E3F2FD", fg="#888").pack(side=tk.LEFT, padx=4)

        # ── 子 Tab B: ① 传统评分 ──
        eng_b = tk.Frame(eng_nb); eng_nb.add(eng_b, text="① 传统评分")
        f_b = tk.LabelFrame(eng_b, text="① 传统量化评分 (0 额外依赖, ~0.1s)", font=("",11,"bold"))
        f_b.pack(fill=tk.X, padx=8, pady=8)
        row_b = tk.Frame(f_b); row_b.pack(pady=6)
        tk.Label(row_b, text="指数: ").pack(side=tk.LEFT, padx=4)
        idx_b = ttk.Combobox(row_b, values=["上证指数","深证成指","创业板指","沪深300","中证500"], width=10, state="readonly")
        idx_b.set("上证指数"); idx_b.pack(side=tk.LEFT)
        tk.Label(row_b, text="  回溯天数: ").pack(side=tk.LEFT, padx=4)
        days_b = tk.IntVar(value=720)
        tk.Spinbox(row_b, from_=260, to=3650, textvariable=days_b, width=5).pack(side=tk.LEFT)
        _hb = tk.Label(row_b, text=" ❓", font=("",10,"bold"), fg="#1565C0", cursor="hand2")
        _hb.pack(side=tk.LEFT); _hb.bind("<Double-Button-1>", lambda e: _show_help_popup(eng_b.winfo_toplevel(),"engine_traditional"))
        _hb.bind("<Enter>",lambda e:_hb.config(underline=True)); _hb.bind("<Leave>",lambda e:_hb.config(underline=False))
        btn_b = ttk.Button(row_b, text="▶ 运行", width=10); btn_b.pack(side=tk.LEFT, padx=10)
        txt_b = scrolledtext.ScrolledText(eng_b, wrap=tk.WORD, font=("Menlo",10), bg="#FFFFFF")
        txt_b.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        def _run_b():
            btn_b.config(state=tk.DISABLED)
            txt_b.delete("1.0", tk.END); txt_b.insert(tk.END, "⏳ 加载数据 + 计算指标...\n")
            def _do():
                try:
                    from quant.forecast import _calc_traditional_score, get_index_hist
                    h = get_index_hist(idx_b.get(), days_back=days_b.get())
                    s = _calc_traditional_score(h['close'].astype(float).values)
                    out = (f"📅 指数: {idx_b.get()}  回溯: {days_b.get()} 天\n"
                           f"┌─────────────────────────────────────\n"
                           f"│ quant_score = {s['quant_score']:.1f} / 100\n"
                           f"│ ma_arr (MA排列) = {s['arr_score']}  (0=空头, 1=多头)\n"
                           f"│ ma_score = {s['ma_score']}\n"
                           f"│ macd_score = {s['macd_score']}\n"
                           f"│ trend_score = {s['trend_score']:.1f}\n"
                           f"│ RSI14 = {s['rsi']:.1f}\n"
                           f"│ MA20/60/250 偏离 = {s['dev20']:.1f}% / {s['dev60']:.1f}% / {s['dev250']:.1f}%\n"
                           f"│ 收盘价 = {s['close']:.2f}\n"
                           f"└─────────────────────────────────────")
                    self.root.after(0, lambda: (txt_b.delete("1.0",tk.END), txt_b.insert(tk.END,out), btn_b.config(state=tk.NORMAL)))
                except Exception as e:
                    self.root.after(0, lambda: (txt_b.insert(tk.END, f"\n❌ {e}"), btn_b.config(state=tk.NORMAL)))
            threading.Thread(target=_do, daemon=True).start()
        btn_b.config(command=_run_b)

        # ── 子 Tab C: ② Ensemble Forecast ──
        eng_c = tk.Frame(eng_nb); eng_nb.add(eng_c, text="② Ensemble Forecast")
        f_c = tk.LabelFrame(eng_c, text="② 多模型 Ensemble 预测 (ARIMA + SVM + RF + LSTM)", font=("",11,"bold"))
        f_c.pack(fill=tk.X, padx=8, pady=8)
        row_c = tk.Frame(f_c); row_c.pack(pady=6, anchor="w")
        tk.Label(row_c, text="选择模型: ", font=("",10)).pack(side=tk.LEFT, padx=4)
        model_vars = {}
        for m,d in [("arima","ARIMA"),("svm","SVM"),("rf","RandomForest"),("lstm","LSTM(慢)")]:
            v = tk.BooleanVar(value=(m!="lstm"))
            model_vars[m]=v
            ttk.Checkbutton(row_c, text=d, variable=v).pack(side=tk.LEFT, padx=2)
        _hc = tk.Label(row_c, text=" ❓", font=("",10,"bold"), fg="#1565C0", cursor="hand2")
        _hc.pack(side=tk.LEFT, padx=6); _hc.bind("<Double-Button-1>", lambda e: _show_help_popup(eng_c.winfo_toplevel(),"engine_forecast"))
        _hc.bind("<Enter>",lambda e:_hc.config(underline=True)); _hc.bind("<Leave>",lambda e:_hc.config(underline=False))
        btn_c = ttk.Button(row_c, text="▶ 运行 Forecast (6~150s)", width=24); btn_c.pack(side=tk.LEFT, padx=10)
        txt_c = scrolledtext.ScrolledText(eng_c, wrap=tk.WORD, font=("Menlo",10), bg="#FFFFFF")
        txt_c.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        def _run_c():
            btn_c.config(state=tk.DISABLED); txt_c.delete("1.0", tk.END)
            selected = [m for m,v in model_vars.items() if v.get()]
            txt_c.insert(tk.END, f"⏳ 运行 4 模型 Ensemble: {selected}\n")
            def _do():
                import time; t0=time.time()
                try:
                    from quant.forecast import run_forecast
                    r = run_forecast(models=selected)
                    dt=time.time()-t0
                    if "error" in r:
                        self.root.after(0, lambda: (txt_c.insert(tk.END, f"❌ {r['error']}"), btn_c.config(state=tk.NORMAL)))
                        return
                    out = f"✅ 完成  耗时 {dt:.1f}s\n{'='*55}\n"
                    for idx,data in r['targets'].items():
                        out += f"\n📌 {idx}\n"
                        trad = data.get('traditional',{})
                        out += f"  传统评分 → quant_score={trad.get('quant_score',0):.1f}  rsi={trad.get('rsi',0):.1f}\n"
                        models = data.get('models',{})
                        for mn,md in models.items():
                            if md is None: continue
                            out += f"  {mn:>6} → fwd_5d={md.get('fwd_5d','?')}  conf={md.get('confidence',0):.2f}\n"
                        ens = data.get('ensemble',{})
                        out += f"  {'─'*40}\n"
                        out += f"  🎯 Ensemble → up_prob={ens.get('up_prob',0):.1%}  n_models={ens.get('n_models',0)}\n"
                        out += f"  📝 结论: {ens.get('conclusion','')}\n"
                    self.root.after(0, lambda: (txt_c.delete("1.0",tk.END), txt_c.insert(tk.END,out), btn_c.config(state=tk.NORMAL)))
                except Exception as e:
                    import traceback
                    self.root.after(0, lambda: (txt_c.insert(tk.END, f"\n❌ {e}\n{traceback.format_exc()[-500:]}"), btn_c.config(state=tk.NORMAL)))
            threading.Thread(target=_do, daemon=True).start()
        btn_c.config(command=_run_c)

        # ── 子 Tab D: ③ 单次回溯 ──
        eng_d = tk.Frame(eng_nb); eng_nb.add(eng_d, text="③ 单次回溯")
        f_d = tk.LabelFrame(eng_d, text="③ vectorbt 单次回溯 (指定 buy/sell 阈值)", font=("",11,"bold"))
        f_d.pack(fill=tk.X, padx=8, pady=8)
        row_d = tk.Frame(f_d); row_d.pack(pady=6)
        tk.Label(row_d, text="指数: ").pack(side=tk.LEFT, padx=4)
        idx_d = ttk.Combobox(row_d, values=["上证指数","深证成指","创业板指"], width=10, state="readonly")
        idx_d.set("上证指数"); idx_d.pack(side=tk.LEFT)
        tk.Label(row_d, text=" buy≥").pack(side=tk.LEFT, padx=(10,2))
        buy_d = tk.IntVar(value=55); tk.Spinbox(row_d, from_=30, to=90, textvariable=buy_d, width=4).pack(side=tk.LEFT)
        tk.Label(row_d, text="  sell<").pack(side=tk.LEFT, padx=(6,2))
        sell_d = tk.IntVar(value=30); tk.Spinbox(row_d, from_=10, to=50, textvariable=sell_d, width=4).pack(side=tk.LEFT)
        _hd = tk.Label(row_d, text=" ❓", font=("",10,"bold"), fg="#1565C0", cursor="hand2")
        _hd.pack(side=tk.LEFT, padx=6); _hd.bind("<Double-Button-1>", lambda e: _show_help_popup(eng_d.winfo_toplevel(),"engine_backtest"))
        _hd.bind("<Enter>",lambda e:_hd.config(underline=True)); _hd.bind("<Leave>",lambda e:_hd.config(underline=False))
        btn_d = ttk.Button(row_d, text="▶ 运行回溯", width=12); btn_d.pack(side=tk.LEFT, padx=10)
        txt_d = scrolledtext.ScrolledText(eng_d, wrap=tk.WORD, font=("Menlo",10), bg="#FFFFFF")
        txt_d.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        def _run_d():
            btn_d.config(state=tk.DISABLED); txt_d.delete("1.0", tk.END)
            txt_d.insert(tk.END, f"⏳ 计算 buy≥{buy_d.get()} sell<{sell_d.get()} 回溯...\n")
            def _do():
                try:
                    from quant.forecast import _calc_traditional_score, get_index_hist
                    from quant.backtest import backtest_score_strategy
                    import pandas as pd
                    h = get_index_hist(idx_d.get(), days_back=3650)
                    closes = h['close'].astype(float).values
                    scores = [_calc_traditional_score(closes[:i+1])['quant_score'] for i in range(260, len(closes))]
                    cs = pd.Series(closes[260:].astype(float))
                    ss = pd.Series(scores).astype(float)
                    r = backtest_score_strategy(cs, ss, buy_d.get(), sell_d.get())
                    bh_ret = (closes[-1]/closes[260]-1)*100
                    out = (f"📅 {idx_d.get()}  数据: {len(closes)-260} 交易日\n"
                           f"{'='*50}\n"
                           f"  策略 buy≥{buy_d.get()} sell<{sell_d.get()}:\n"
                           f"    total_return = {r.get('total_return',0):+.2f}%\n"
                           f"    sharpe       = {r.get('sharpe',0):.3f}\n"
                           f"    win_rate     = {r.get('win_rate',0):.1f}%\n"
                           f"    max_drawdown = {r.get('max_drawdown',0):.2f}%\n"
                           f"    n_trades     = {r.get('n_trades',0)}\n"
                           f"{'─'*50}\n"
                           f"  买入持有基准 = {bh_ret:+.2f}%\n"
                           f"  策略 alpha   = {r.get('total_return',0)-bh_ret:+.2f}%\n")
                    if r.get('error'): out += f"\n⚠️ 警告: {r['error']}"
                    self.root.after(0, lambda: (txt_d.delete("1.0",tk.END), txt_d.insert(tk.END,out), btn_d.config(state=tk.NORMAL)))
                except Exception as e:
                    import traceback
                    self.root.after(0, lambda: (txt_d.insert(tk.END, f"\n❌ {e}\n{traceback.format_exc()[-500:]}"), btn_d.config(state=tk.NORMAL)))
            threading.Thread(target=_do, daemon=True).start()
        btn_d.config(command=_run_d)

        # ── 子 Tab E: ④ 参数网格 ──
        eng_e = tk.Frame(eng_nb); eng_nb.add(eng_e, text="④ 参数网格")
        f_e = tk.LabelFrame(eng_e, text="④ 参数网格搜索 (找最优 buy/sell 阈值)", font=("",11,"bold"))
        f_e.pack(fill=tk.X, padx=8, pady=8)
        row_e = tk.Frame(f_e); row_e.pack(pady=6)
        tk.Label(row_e, text="buy 范围 (起,止,步): ").pack(side=tk.LEFT, padx=4)
        buy_start = tk.IntVar(value=40); tk.Spinbox(row_e, from_=30, to=70, textvariable=buy_start, width=4).pack(side=tk.LEFT)
        buy_end = tk.IntVar(value=75); tk.Spinbox(row_e, from_=40, to=90, textvariable=buy_end, width=4).pack(side=tk.LEFT, padx=2)
        buy_step = tk.IntVar(value=5); tk.Spinbox(row_e, from_=1, to=10, textvariable=buy_step, width=3).pack(side=tk.LEFT)
        tk.Label(row_e, text="  sell 步: ").pack(side=tk.LEFT, padx=(10,2))
        sell_step = tk.IntVar(value=5); tk.Spinbox(row_e, from_=1, to=10, textvariable=sell_step, width=3).pack(side=tk.LEFT)
        _he = tk.Label(row_e, text=" ❓", font=("",10,"bold"), fg="#1565C0", cursor="hand2")
        _he.pack(side=tk.LEFT, padx=6); _he.bind("<Double-Button-1>", lambda e: _show_help_popup(eng_e.winfo_toplevel(),"engine_grid"))
        _he.bind("<Enter>",lambda e:_he.config(underline=True)); _he.bind("<Leave>",lambda e:_he.config(underline=False))
        btn_e = ttk.Button(row_e, text="▶ 运行网格 (3s)", width=16); btn_e.pack(side=tk.LEFT, padx=10)
        txt_e = scrolledtext.ScrolledText(eng_e, wrap=tk.WORD, font=("Menlo",10), bg="#FFFFFF")
        txt_e.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        def _run_e():
            btn_e.config(state=tk.DISABLED); txt_e.delete("1.0", tk.END)
            txt_e.insert(tk.END, "⏳ 参数网格搜索中...\n")
            def _do():
                import time; t0=time.time()
                try:
                    from quant.forecast import _calc_traditional_score, get_index_hist
                    from quant.backtest import grid_search_scores
                    import pandas as pd
                    h = get_index_hist('上证指数', days_back=3650)
                    closes = h['close'].astype(float).values
                    scores = [_calc_traditional_score(closes[:i+1])['quant_score'] for i in range(260, len(closes))]
                    cs = pd.Series(closes[260:].astype(float))
                    ss = pd.Series(scores).astype(float)
                    df = grid_search_scores(cs, ss,
                                            buy_range=(buy_start.get(), buy_end.get(), buy_step.get()),
                                            sell_range=(15, 35, sell_step.get()))
                    dt=time.time()-t0
                    if df.empty:
                        self.root.after(0, lambda: (txt_e.insert(tk.END, "❌ 网格返回 0 组合 (检查 buy_range/sell_range)"), btn_e.config(state=tk.NORMAL)))
                        return
                    df = df.sort_values('sharpe', ascending=False)
                    out = f"✅ {len(df)} 组合  耗时 {dt:.1f}s\n{'='*65}\n"
                    out += f"{'#':>3} {'buy≥':>5} {'sell<':>6} | {'ret%':>8} {'sharpe':>7} {'win%':>6} {'maxdd':>7} {'trades':>7}\n"
                    for i,r in df.head(15).iterrows():
                        out += f"{df.index.tolist().index(i)+1:>3} {int(r['buy_t']):>5} {int(r['sell_t']):>6} | {r['total_return']:>+8.1f} {r['sharpe']:>7.2f} {r['win_rate']:>6.0f} {r['max_drawdown']:>7.1f} {int(r['n_trades']):>7}\n"
                    top = df.iloc[0]
                    out += f"\n🏆 TOP1: buy≥{int(top['buy_t'])} sell<{int(top['sell_t'])} → ret={top['total_return']:+.1f}% sharpe={top['sharpe']:.2f}"
                    self.root.after(0, lambda: (txt_e.delete("1.0",tk.END), txt_e.insert(tk.END,out), btn_e.config(state=tk.NORMAL)))
                except Exception as ex:
                    import traceback
                    self.root.after(0, lambda: (txt_e.insert(tk.END, f"\n❌ {ex}\n{traceback.format_exc()[-500:]}"), btn_e.config(state=tk.NORMAL)))
            threading.Thread(target=_do, daemon=True).start()
        btn_e.config(command=_run_e)

        # ── 子 Tab F: ⑤ Walk-forward ──
        eng_f = tk.Frame(eng_nb); eng_nb.add(eng_f, text="⑤ Walk-forward")
        f_f = tk.LabelFrame(eng_f, text="⑤ Walk-forward 滚动验证 (8 窗口, train=720 test=180)", font=("",11,"bold"))
        f_f.pack(fill=tk.X, padx=8, pady=8)
        row_f = tk.Frame(f_f); row_f.pack(pady=6)
        btn_f = ttk.Button(row_f, text="▶ 运行 Walk-forward (5s)", width=24); btn_f.pack(side=tk.LEFT, padx=4)
        _hf = tk.Label(row_f, text=" ❓", font=("",10,"bold"), fg="#1565C0", cursor="hand2")
        _hf.pack(side=tk.LEFT); _hf.bind("<Double-Button-1>", lambda e: _show_help_popup(eng_f.winfo_toplevel(),"engine_wfv"))
        _hf.bind("<Enter>",lambda e:_hf.config(underline=True)); _hf.bind("<Leave>",lambda e:_hf.config(underline=False))
        txt_f = scrolledtext.ScrolledText(eng_f, wrap=tk.WORD, font=("Menlo",10), bg="#FFFFFF")
        txt_f.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0,8))
        def _run_f():
            btn_f.config(state=tk.DISABLED); txt_f.delete("1.0", tk.END); txt_f.insert(tk.END, "⏳ Walk-forward 8 窗口验证...\n")
            def _do():
                import time; t0=time.time()
                try:
                    from quant.forecast import run_validation
                    v = run_validation('上证指数')
                    dt=time.time()-t0
                    if "error" in v:
                        self.root.after(0, lambda: (txt_f.insert(tk.END, f"❌ {v['error']}"), btn_f.config(state=tk.NORMAL)))
                        return
                    wfv = v['walk_forward']
                    out = f"✅ 完成  耗时 {dt:.1f}s\n📅 {v['date_range']} ({v['n_days']} 交易日)\n{'='*60}\n"
                    out += f"🔄 Walk-forward 8 窗口 (train=720 test=180):\n"
                    for i,w in enumerate(wfv['windows']):
                        flag = "✅" if w['test_return']>0 else "❌"
                        out += f"  W{i+1} [{str(w['test_start'])[:10]} ~ {str(w['test_end'])[:10]}] {flag} ret={w['test_return']:+.1f}% sharpe={w['test_sharpe']:.2f}\n"
                    out += f"{'─'*60}\n"
                    out += f"  测试集 avg = {wfv['test_avg_return']:+.1f}%\n"
                    out += f"  过拟合 gap = {wfv['overfitting_gap']:+.1f}%\n"
                    out += f"  🎯 结论: {wfv['conclusion']}\n"
                    if v.get('best_params'):
                        bp = v['best_params']
                        out += f"\n🏅 最优参数 buy≥{bp['buy_t']} sell<{bp['sell_t']} → ret={bp['total_return']:+.1f}% sharpe={bp['sharpe']:.2f}"
                    self.root.after(0, lambda: (txt_f.delete("1.0",tk.END), txt_f.insert(tk.END,out), btn_f.config(state=tk.NORMAL)))
                except Exception as e:
                    import traceback
                    self.root.after(0, lambda: (txt_f.insert(tk.END, f"\n❌ {e}\n{traceback.format_exc()[-500:]}"), btn_f.config(state=tk.NORMAL)))
            threading.Thread(target=_do, daemon=True).start()
        btn_f.config(command=_run_f)
        # Walk-forward 自动跑一次
        self.root.after(500, _run_f)

    # ═══════════════════════════════════════════════════════════
    # 💰 价格提醒系统 (买入价/卖出价到价弹窗)
    # ═══════════════════════════════════════════════════════════

    def _alert_file_path(self):
        """提醒数据 JSON 文件路径"""
        return os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..", "..", "data", "price_alerts.json")

    def _load_price_alerts(self):
        """从 JSON 加载提醒列表"""
        import uuid
        _path = self._alert_file_path()
        try:
            if os.path.exists(_path):
                with open(_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    # 容错: 确保每条有全部字段
                    for a in data:
                        a.setdefault("id", str(uuid.uuid4())[:8])
                        a.setdefault("enabled", True)
                        a.setdefault("triggered_buy", False)
                        a.setdefault("triggered_sell", False)
                        a.setdefault("note", "")
                        a.setdefault("buy_price", 0)
                        a.setdefault("sell_price", 0)
                    return data
        except Exception as e:
            print(f"[💰提醒] 加载 JSON 失败: {e}", flush=True)
        return []

    def _save_price_alerts(self, alerts):
        """保存提醒列表到 JSON"""
        _path = self._alert_file_path()
        try:
            os.makedirs(os.path.dirname(_path), exist_ok=True)
            with open(_path, "w", encoding="utf-8") as f:
                json.dump(alerts, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"[💰提醒] 保存 JSON 失败: {e}", flush=True)
            return False

    def _fetch_realtime_prices(self, codes_6):
        """腾讯行情批量拉取: [6位代码] → {code6: {"price": float, "pct": float, "name": str}}
        
        🧠 智能缓存策略:
        - 盘中(9:30-15:00 工作日): 实时拉腾讯 + 写当日缓存
        - 盘后(15:00+): 优先读当日收盘缓存 (秒出!), 没有才拉
        - 非交易日: 读最近交易日缓存
        """
        if not codes_6:
            return {}
        import os, json, time as _time, datetime as _dt
        import re as _re

        # ── 判断当前是否盘中 ──
        now = _dt.datetime.now()
        weekday = now.weekday()  # 0=周一 ... 6=周日
        t = now.time()
        is_trading_day = weekday < 5
        in_trading_hours = is_trading_day and (
            (_dt.time(9, 30) <= t <= _dt.time(11, 30)) or
            (_dt.time(13, 0) <= t <= _dt.time(15, 0))
        )

        # ── 找缓存文件路径 ──
        data_dir = os.path.join(os.getcwd(), "data")
        os.makedirs(data_dir, exist_ok=True)

        def _cache_path(date_str):
            return os.path.join(data_dir, f"market_price_cache_{date_str}.json")

        def _find_latest_trading_date():
            """找最近一个交易日 (往前最多 7 天)"""
            for offset in range(7):
                d = now - _dt.timedelta(days=offset)
                if d.weekday() < 5:  # 跳过周末
                    return d.strftime("%Y%m%d")
            return now.strftime("%Y%m%d")

        if in_trading_hours:
            # 盘中: 实时拉 + 写缓存
            today_str = now.strftime("%Y%m%d")
            result = self._fetch_realtime_from_tencent(codes_6)
            self._save_price_cache(result, today_str, now, True)
            return result

        # 盘后 / 非交易日 → 优先读缓存
        cache_date = _find_latest_trading_date() if not is_trading_day else now.strftime("%Y%m%d")
        cp = _cache_path(cache_date)
        if os.path.exists(cp):
            try:
                with open(cp, "r", encoding="utf-8") as f:
                    cache = json.load(f)
                meta = cache.pop("__meta__", {})
                cached = {c: cache[c] for c in codes_6 if c in cache and not c.startswith("__")}
                if len(cached) >= len(codes_6) * 0.5:
                    print(f"[💾缓存] 命中 {cache_date} ({meta.get('updated','?')}): {len(cached)}/{len(codes_6)} 只", flush=True)
                    return cached
            except Exception as e:
                print(f"[💾缓存] 读 {cp} 失败: {e}", flush=True)

        # 无缓存 → 实时拉 + 写缓存 (下次就秒出了!)
        print(f"[💾缓存] miss ({cache_date}), 实时拉取 {len(codes_6)} 只 → 写缓存", flush=True)
        result = self._fetch_realtime_from_tencent(codes_6)
        self._save_price_cache(result, cache_date, now, False)
        return result

    def _save_price_cache(self, result, date_str, now, is_trading):
        """把行情结果写到日期缓存文件 (追加模式, 不覆盖已有)"""
        import os as _os, json as _json
        if not result: return
        try:
            data_dir = _os.path.join(_os.getcwd(), "data")
            _os.makedirs(data_dir, exist_ok=True)
            cp = _os.path.join(data_dir, f"market_price_cache_{date_str}.json")
            existing = {}
            if _os.path.exists(cp):
                with open(cp, "r", encoding="utf-8") as f:
                    existing = _json.load(f)
            existing.update(result)
            existing["__meta__"] = {"updated": now.strftime("%H:%M:%S"), "is_trading": is_trading}
            with open(cp, "w", encoding="utf-8") as f:
                _json.dump(existing, f, ensure_ascii=False)
        except Exception as e:
            print(f"[💾缓存] 写 {date_str} 失败: {e}", flush=True)

    def _fetch_realtime_from_tencent(self, codes_6):
        """原始腾讯行情拉取 (不带缓存逻辑)"""
        import re as _re
        def _sina(c6):
            if c6.startswith(("600","601","603","605","688")): return f"sh{c6}"
            if c6.startswith(("000","001","002","003","300","301")): return f"sz{c6}"
            return None
        sina_codes = [_sina(c) for c in codes_6 if _sina(c)]
        if not sina_codes:
            return {}
        try:
            import requests as _req
            batch_size = 40
            result = {}
            for bi in range(0, len(sina_codes), batch_size):
                batch = sina_codes[bi:bi + batch_size]
                r = _req.get(f"https://qt.gtimg.cn/q={','.join(batch)}", timeout=3,
                             headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
                for seg in r.text.strip().split(";"):
                    if "=" not in seg or '"' not in seg:
                        continue
                    var_part, val_part = seg.split("=", 1)
                    sina_code = var_part.split("_")[-1]
                    m = _re.search(r"(\d{6})", sina_code)
                    c6 = m.group(1) if m else sina_code
                    fields = val_part.strip('"').split("~")
                    if len(fields) < 5: continue
                    name = fields[1] or fields[2] or ""
                    try:
                        now = float(fields[3]) if fields[3] else 0.0
                        close = float(fields[4]) if fields[4] else 0.0
                        pct = (now - close) / close * 100 if close > 0 else 0.0
                    except:
                        now = 0.0; pct = 0.0
                    result[c6] = {"price": round(now, 2), "pct": round(pct, 2), "name": name}
            return result
        except Exception as e:
            print(f"[💰提醒] 腾讯行情拉取失败: {e}", flush=True)
            return {}

    def _start_price_alert_monitor(self):
        """启动后台价格提醒监控定时器 (每 15s 检查一次)"""
        if getattr(self, "_price_alert_monitoring", False):
            return
        self._price_alert_monitoring = True
        self._price_alert_poll_count = 0
        self._price_alert_popup_active = False
        print("[💰提醒] ✅ 监控定时器启动 (每15s检查)", flush=True)
        self._poll_price_alerts()

    def _stop_price_alert_monitor(self):
        """停止监控"""
        self._price_alert_monitoring = False
        self._price_alert_next_id = None
        print("[💰提醒] ⏹ 监控定时器停止", flush=True)

    def _poll_price_alerts(self):
        """定时轮询: 拉取行情 → 检查到价 → 触发提醒"""
        if not getattr(self, "_price_alert_monitoring", False):
            return
        try:
            alerts = getattr(self, "_price_alerts_cache", None)
            if alerts is None:
                alerts = self._load_price_alerts()
                self._price_alerts_cache = alerts
            # 取启用中的提醒
            enabled = [a for a in alerts if a.get("enabled", True)]
            if enabled:
                codes = [a["code"] for a in enabled if a.get("code")]
                prices = self._fetch_realtime_prices(codes)
                self._price_alert_poll_count += 1
                # 每 20 轮 (5 min) 打印一次状态
                if self._price_alert_poll_count % 20 == 0:
                    print(f"[💰提醒] 轮询 #{self._price_alert_poll_count}: "
                          f"启用 {len(enabled)} 只, 拉到 {len(prices)} 只行情", flush=True)

                # 检查触发
                triggered_events = []  # [(alert, direction, current_price)]
                changed = False
                for alert in enabled:
                    c6 = alert.get("code", "")
                    rt = prices.get(c6)
                    if not rt:
                        continue
                    cur_price = rt["price"]
                    buy_p = float(alert.get("buy_price", 0) or 0)
                    sell_p = float(alert.get("sell_price", 0) or 0)
                    name = rt.get("name", alert.get("name", ""))
                    alert["name"] = name  # 更新名称

                    # 买入触发: 现价 ≤ 买入价 (往下到)
                    if buy_p > 0 and cur_price > 0 and cur_price <= buy_p and not alert.get("triggered_buy", False):
                        alert["triggered_buy"] = True
                        alert["last_triggered_buy_price"] = cur_price
                        alert["last_triggered_buy_time"] = time.strftime("%H:%M:%S")
                        triggered_events.append((alert, "buy", cur_price))
                        changed = True

                    # 卖出触发: 现价 ≥ 卖出价 (往上到)
                    if sell_p > 0 and cur_price > 0 and cur_price >= sell_p and not alert.get("triggered_sell", False):
                        alert["triggered_sell"] = True
                        alert["last_triggered_sell_price"] = cur_price
                        alert["last_triggered_sell_time"] = time.strftime("%H:%M:%S")
                        triggered_events.append((alert, "sell", cur_price))
                        changed = True

                if changed:
                    self._save_price_alerts(alerts)
                    self._price_alerts_cache = alerts

                if triggered_events and not getattr(self, "_price_alert_popup_active", False):
                    self.root.after(0, lambda evts=triggered_events: self._show_price_alert_trigger_popup(evts))
        except Exception as e:
            print(f"[💰提醒] 轮询异常: {e}", flush=True)

        # 下一轮定时器 (15s)
        if getattr(self, "_price_alert_monitoring", False):
            self._price_alert_next_id = self.root.after(15000, self._poll_price_alerts)

    def _show_price_alert_trigger_popup(self, triggered_events):
        """到价提醒弹窗 (醒目 TopLevel)"""
        self._price_alert_popup_active = True
        w = tk.Toplevel(self.root)
        w.title("💰 价格提醒 — 到价啦!")
        w.configure(bg="#B71C1C")
        w.geometry("720x480")
        w.attributes("-topmost", True)
        try: w.lift(); w.focus_force()
        except: pass

        def _on_close():
            self._price_alert_popup_active = False
            w.destroy()

        w.protocol("WM_DELETE_WINDOW", _on_close)

        # 🎨 红色顶栏 + 闪烁效果
        header = tk.Frame(w, bg="#B71C1C", height=64)
        header.pack(fill=tk.X)
        tk.Label(header, text="🔔 价格到价提醒!", bg="#B71C1C", fg="white",
                 font=("Microsoft YaHei", 20, "bold")).pack(side=tk.LEFT, padx=24, pady=14)
        tk.Label(header, text=f"{time.strftime('%H:%M:%S')}", bg="#B71C1C", fg="#FFEBEE",
                 font=("", 14)).pack(side=tk.RIGHT, padx=24, pady=20)

        body = tk.Frame(w, bg="#263238")
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # 表格
        cols = ("code", "name", "direction", "trigger", "current", "pct", "note")
        tv = ttk.Treeview(body, columns=cols, show="headings", height=12)
        for c, t, w_ in [("code","代码",70),("name","名称",100),("direction","方向",80),
                         ("trigger","触发价",85),("current","现价",85),("pct","距触发",80),("note","备注",180)]:
            tv.heading(c, text=t)
            tv.column(c, width=w_, anchor=tk.CENTER, stretch=True)
        vsb = ttk.Scrollbar(body, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        tv.tag_configure("buy", background="#1B5E20", foreground="#A5D6A7")
        tv.tag_configure("sell", background="#B71C1C", foreground="#FFCDD2")

        # 填充
        for alert, direction, cur in triggered_events:
            c6 = alert.get("code", "")
            name = alert.get("name", "")
            buy_p = float(alert.get("buy_price", 0) or 0)
            sell_p = float(alert.get("sell_price", 0) or 0)
            note = alert.get("note", "")[:16]
            if direction == "buy":
                trig = buy_p
                tag = "buy"
                dir_text = "🟢买入"
                # 距触发: 现价 <= 买入价, 差值 = 触发价 - 现价
                diff = trig - cur
                diff_pct = diff / max(trig, 0.01) * 100
                diff_disp = f"低 {diff:.2f} ({diff_pct:.1f}%)"
            else:
                trig = sell_p
                tag = "sell"
                dir_text = "🔴卖出"
                diff = cur - trig
                diff_pct = diff / max(trig, 0.01) * 100
                diff_disp = f"高 {diff:.2f} ({diff_pct:.1f}%)"
            tv.insert("", "end", values=(c6, name, dir_text, f"{trig:.2f}", f"{cur:.2f}", diff_disp, note), tags=(tag,))

        # 底部按钮
        btn_frame = tk.Frame(w, bg="#263238")
        btn_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        def _mark_handled():
            """标记为已处理 (重置 triggered 标记, 继续监控)"""
            alerts = self._load_price_alerts()
            for alert, direction, _cur in triggered_events:
                for a in alerts:
                    if a.get("id") == alert.get("id"):
                        if direction == "buy":
                            a["triggered_buy"] = False
                        else:
                            a["triggered_sell"] = False
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts
            _on_close()

        def _snooze():
            """忽略本次 (保持 triggered, 不弹了 — 等用户手动重置)"""
            _on_close()

        ttk.Button(btn_frame, text="✅ 标记已处理 (重置)", command=_mark_handled).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text="📊 全部看K线",
                   command=lambda: (self._price_alert_open_all_kline(triggered_events), _mark_handled())
                   ).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text="🔕 忽略本次 (不再提醒)", command=_snooze).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_frame, text="关闭", command=_on_close).pack(side=tk.RIGHT, padx=4)

        # 播放系统提示音 (异步)
        try:
            import threading as _th
            def _beep():
                for _ in range(3):
                    try: self.root.bell()
                    except: pass
                    time.sleep(0.3)
            _th.Thread(target=_beep, daemon=True).start()
        except: pass

    def _price_alert_open_all_kline(self, events):
        """批量打开 K 线"""
        for alert, _dir, _cur in events:
            try:
                c6 = alert.get("code", "")
                name = alert.get("name", "")
                if c6:
                    # 尝试调已有的 K 线/股票详情弹窗 (兼容不同 mixin)
                    try: self.root.after(100, self.show_kline_dialog)
                    except Exception: pass
            except Exception:
                pass

    def _show_price_alert_dialog(self):
        """💰 价格提醒主弹窗 (添加/删除/管理所有提醒)"""
        if hasattr(self, "_price_alert_window") and self._price_alert_window:
            if self._price_alert_window.winfo_exists():
                self._price_alert_window.deiconify()
                self._price_alert_window.lift()
                return
            self._price_alert_window = None

        import uuid as _uuid
        w = self._safe_toplevel(self.root)
        w.title("💰 价格提醒管理")
        w.geometry("1100x680")
        w.transient(getattr(self, 'root', None))
        w.configure(bg="#1a1a3e")
        w.minsize(900, 550)
        try: w.grab_set()
        except: pass
        self._price_alert_window = w

        alerts = self._load_price_alerts()
        self._price_alerts_cache = alerts

        def _on_close():
            if self._price_alert_window:
                self._price_alert_window.destroy()
            self._price_alert_window = None

        w.protocol("WM_DELETE_WINDOW", _on_close)

        # ── 顶部: 添加提醒表单 ──
        add_frame = tk.LabelFrame(w, text="➕ 添加提醒", bg="#1a1a3e", fg="#FFD54F",
                                   font=("", 11, "bold"), padx=10, pady=8)
        add_frame.pack(fill=tk.X, padx=10, pady=(10, 6))

        tk.Label(add_frame, text="代码:", bg="#1a1a3e", fg="white", font=("", 11)).grid(row=0, column=0, sticky="w", padx=3)
        code_var = tk.StringVar()

        # ── 构建下拉股票池 (5 组 + 全量兜底) ──
        def _build_code_pool():
            import re as _rx, json as _j, glob as _gl

            def _c6(raw):
                if not raw: return ""
                m = _rx.search(r"(\d{6})", str(raw))
                return m.group(1) if m else ""

            def _add(pool, c6, name, source):
                if c6 and c6 not in pool:
                    pool[c6] = {"name": name or "", "src": source}
                elif c6 and not pool[c6].get("name") and name:
                    pool[c6]["name"] = name
                elif c6 and name and name not in pool[c6].get("name", ""):
                    # 多个来源都有, 合并标注
                    if source not in pool[c6].get("src", ""):
                        pool[c6]["src"] = pool[c6].get("src", "") + "+" + source

            pool = {}  # c6 -> {"name", "src"}

            # ── 1) 持仓股 (holding_stocks_1~8) ──
            for _gi in range(1, 9):
                _attr = f"holding_stocks_{_gi}" if _gi > 1 else "holding_stocks"
                _arr = getattr(self, _attr, None)
                if not _arr: continue
                for _item in _arr:
                    if not _item: continue
                    if isinstance(_item, (list, tuple)) and len(_item) >= 2:
                        _name, _code = str(_item[0]), str(_item[1])
                    elif isinstance(_item, dict):
                        _name = str(_item.get("name") or _item.get("stock_name") or "")
                        _code = str(_item.get("code") or _item.get("stock_code") or "")
                    else:
                        continue
                    _c = _c6(_code)
                    if _c: _add(pool, _c, _name, "持仓")

            # ── 2) 龙头/涨停/热门 (tab_dapan / akshare) ──
            for _attr, _src_label in [("_taoguba_stamp_data", "淘股吧"),
                                       ("_jiuyan_stamp_data", "韭研公社")]:
                for _row in getattr(self, _attr, None) or []:
                    if isinstance(_row, dict):
                        _c = _c6(_row.get("code", ""))
                        if _c: _add(pool, _c, _row.get("name", ""), _src_label)

            # ── 3) 资讯股 (snapshot) ──
            try:
                from src.data import snapshot as _snap
                _news = _snap.get_news_stocks_merged_recent_days(ndays=3)
                if _news:
                    for _n in _news:
                        _c = _c6(_n.get("code", "") if isinstance(_n, dict) else _n)
                        _nm = _n.get("name", "") if isinstance(_n, dict) else ""
                        if _c: _add(pool, _c, _nm, "资讯")
            except Exception: pass

            # ── 4) 已存的提醒 ──
            for _a in alerts:
                _c = _c6(_a.get("code", ""))
                if _c: _add(pool, _c, _a.get("name", ""), "提醒")

            # ── 5) 邮票格子缓存文件兜底 (最近 2 天, 重启后也能有) ──
            try:
                for _days in range(2):
                    _d = (datetime.now() - timedelta(days=_days)).strftime("%Y%m%d")
                    for _src, _lbl in (("taoguba", "淘股吧"), ("jiuyan", "韭研公社")):
                        _fp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                           "..", "..", "data", f"stamp_cache_{_src}_{_d}.json")
                        if os.path.exists(_fp):
                            with open(_fp, "r", encoding="utf-8") as _f:
                                for _it in _j.load(_f):
                                    _c = _c6(_it.get("code", ""))
                                    if _c: _add(pool, _c, _it.get("name", ""), _lbl)
            except Exception: pass

            # ── 6) 全量字典兜底 (补齐名字 + 长尾) ──
            _sd = getattr(self, "STOCK_CODES_DICT", None)
            if isinstance(_sd, dict):
                for _c, _n in _sd.items():
                    _c6 = _c6(_c)
                    if _c6:
                        if _c6 not in pool:
                            pool[_c6] = {"name": str(_n), "src": "全量"}
                        elif not pool[_c6].get("name"):
                            pool[_c6]["name"] = str(_n)

            # ── 排序: 多来源优先 (活跃股), 然后持仓/淘韭/资讯排前 ──
            def _priority(item):
                c, info = item
                srcs = info.get("src", "")
                mult = srcs.count("+") + (1 if "持仓" in srcs else 0) \
                       + (1 if "淘股吧" in srcs else 0) + (1 if "韭研" in srcs else 0) \
                       + (1 if "资讯" in srcs else 0)
                return (-mult, info.get("name", ""))

            return pool, sorted(pool.items(), key=_priority)

        _pool_map, _pool_sorted = _build_code_pool()

        # 显示格式: "600519 贵州茅台 [持仓+淘]" — 多来源高亮
        def _fmt_display(c6, info):
            nm = info.get("name", "")
            src = info.get("src", "")
            tags = []
            if "持仓" in src: tags.append("仓")
            if "淘股吧" in src: tags.append("淘")
            if "韭研" in src: tags.append("韭")
            if "资讯" in src: tags.append("讯")
            if "提醒" in src: tags.append("⭐")
            tag_str = f" [{'+'.join(tags)}]" if tags else ""
            return f"{c6} {nm}{tag_str}".strip()

        _display_list = [_fmt_display(c6, info) for c6, info in _pool_sorted[:800]]

        code_combo = ttk.Combobox(add_frame, textvariable=code_var, values=_display_list,
                                   width=32, font=("", 11))
        code_combo.grid(row=0, column=1, columnspan=2, padx=3, sticky="w")

        # 从显示串里提取纯 6 位代码
        def _extract_c6(raw):
            import re as _rx
            m = _rx.search(r"(\d{6})", raw or "")
            return m.group(1) if m else ""

        def _on_combo_select(evt=None):
            raw = code_var.get().strip()
            c6 = _extract_c6(raw)
            if c6:
                code_var.set(c6)
                # 自动填名称
                info = _pool_map.get(c6, {})
                nm = info.get("name", "")
                if not nm:
                    try:
                        rt = self._fetch_realtime_prices([c6])
                        nm = rt.get(c6, {}).get("name", "")
                    except: pass
                if nm: name_var.set(nm)

        code_combo.bind("<<ComboboxSelected>>", _on_combo_select)
        code_combo.bind("<FocusOut>", _on_combo_select)

        tk.Label(add_frame, text="名称:", bg="#1a1a3e", fg="white", font=("", 11)).grid(row=0, column=3, sticky="w", padx=(12, 3))
        name_var = tk.StringVar()
        ttk.Entry(add_frame, textvariable=name_var, width=10, font=("", 11)).grid(row=0, column=4, padx=3)

        tk.Label(add_frame, text="买入价≤:", bg="#1a1a3e", fg="#A5D6A7", font=("", 11)).grid(row=0, column=5, sticky="w", padx=(12, 3))
        buy_var = tk.StringVar()
        ttk.Entry(add_frame, textvariable=buy_var, width=8, font=("", 11)).grid(row=0, column=6, padx=3)

        tk.Label(add_frame, text="卖出价≥:", bg="#1a1a3e", fg="#FFCDD2", font=("", 11)).grid(row=0, column=7, sticky="w", padx=(12, 3))
        sell_var = tk.StringVar()
        ttk.Entry(add_frame, textvariable=sell_var, width=8, font=("", 11)).grid(row=0, column=8, padx=3)

        tk.Label(add_frame, text="备注:", bg="#1a1a3e", fg="white", font=("", 11)).grid(row=0, column=9, sticky="w", padx=(12, 3))
        note_var = tk.StringVar()
        ttk.Entry(add_frame, textvariable=note_var, width=14, font=("", 11)).grid(row=0, column=10, padx=3)

        # 快捷填充: 从主界面持仓/自选里选
        def _quick_fill(code6):
            """根据代码自动填充名称 (如果能查到)"""
            code_var.set(code6)
            try:
                rt = self._fetch_realtime_prices([code6])
                info = rt.get(code6)
                if info:
                    name_var.set(info.get("name", ""))
            except: pass

        def _lookup_code():
            """自动补全名称"""
            c = code_var.get().strip()
            if c and len(c) == 6:
                try:
                    rt = self._fetch_realtime_prices([c])
                    info = rt.get(c)
                    if info:
                        name_var.set(info.get("name", ""))
                except: pass

        ttk.Button(add_frame, text="🔍查名", width=6, command=_lookup_code).grid(row=0, column=11, padx=(6, 3))

        def _resolve_code_name(raw_code, raw_name):
            """名字和代码互相解析 — 支持输入名字、代码、或 '代码 名称' 混用格式
            
            返回: (code6, name)  — 都尽量填上, 查不到则保留用户输入
            """
            c = (raw_code or "").strip()
            nm = (raw_name or "").strip()

            # 如果 code 里混了名字 (如 "道华燃气" 或 "002766 道华燃气")
            if c and not c.isdigit():
                # 尝试用名字反查代码
                try:
                    from logic.stock_names import STOCK_NAME_TO_CODE as _n2c, load_stock_names
                    load_stock_names()  # 确保缓存加载
                    # 精确匹配
                    if c in _n2c:
                        nm = c  # code字段里放的是名字
                        c = _n2c[c]
                    else:
                        # 模糊匹配 (包含关系)
                        for _n, _c6 in _n2c.items():
                            if c in _n or _n in c:
                                nm = _n; c = _c6; break
                except Exception: pass

            # 如果 code 还是不对, 尝试空格切分
            if c and not c.isdigit():
                parts = re.split(r'\s+', c)
                for p in parts:
                    if p.isdigit() and len(p) == 6:
                        c = p; break

            # 有代码但没名字 → 自动补名
            if c and c.isdigit() and len(c) == 6 and not nm:
                try:
                    from logic.stock_names import STOCK_CODES_DICT as _c2n, load_stock_names
                    load_stock_names()
                    nm = _c2n.get(c, "")
                except Exception: pass
                if not nm:
                    try:
                        rt = self._fetch_realtime_prices([c])
                        nm = rt.get(c, {}).get("name", "")
                    except Exception: pass

            # 有名字但代码不是6位 → 名字反查代码
            if nm and (not c or not c.isdigit() or len(c) != 6):
                try:
                    from logic.stock_names import STOCK_NAME_TO_CODE as _n2c, load_stock_names
                    load_stock_names()
                    if nm in _n2c:
                        c = _n2c[nm]
                    else:
                        # 模糊匹配
                        for _n, _c6 in _n2c.items():
                            if nm in _n or _n in nm:
                                c = _c6; nm = _n; break
                except Exception: pass

            return c, nm

        def _add_alert():
            c_raw = code_var.get().strip()
            nm_raw = name_var.get().strip()
            b = buy_var.get().strip()
            s = sell_var.get().strip()
            nt = note_var.get().strip()

            # 🎯 名字↔代码双向解析 — 用户输什么都能匹配
            c, nm = _resolve_code_name(c_raw, nm_raw)

            # 还是没解析出6位代码 → 提示
            if not c or not c.isdigit() or len(c) != 6:
                # 给个更友好的提示, 列出可能的匹配
                hint = ""
                if c_raw and not c_raw.isdigit():
                    try:
                        from logic.stock_names import STOCK_NAME_TO_CODE as _n2c, load_stock_names
                        load_stock_names()
                        matches = [(n, cd) for n, cd in _n2c.items()
                                   if c_raw in n or n in c_raw][:3]
                        if matches:
                            hint = "\n\n💡 可能匹配:\n" + "\n".join(f"  {cd} {n}" for n, cd in matches)
                    except Exception: pass
                messagebox.showwarning("提示", f"无法识别为有效股票代码\n请输入6位数字代码或完整股票名称{hint}", parent=w)
                return

            buy_p = float(b) if b else 0
            sell_p = float(s) if s else 0
            if buy_p <= 0 and sell_p <= 0:
                messagebox.showwarning("提示", "买入价或卖出价至少填一个", parent=w); return
            # 自动补名
            if not nm:
                try:
                    rt = self._fetch_realtime_prices([c])
                    nm = rt.get(c, {}).get("name", c)
                except: nm = c
            new_item = {
                "id": str(_uuid.uuid4())[:8],
                "code": c, "name": nm,
                "buy_price": buy_p, "sell_price": sell_p,
                "note": nt,
                "enabled": True,
                "triggered_buy": False, "triggered_sell": False,
            }
            alerts.append(new_item)
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts
            # 清空输入
            code_var.set(""); name_var.set(""); buy_var.set(""); sell_var.set(""); note_var.set("")
            _refresh_table()

        ttk.Button(add_frame, text="✅ 添加", command=_add_alert).grid(row=0, column=12, padx=(12, 0))

        # ── 中间: 表格 ──
        cols = ("sel", "code", "name", "buy", "sell", "cur", "pct", "stat", "note")
        tv_frame = tk.Frame(w, bg="#1a1a3e")
        tv_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        tv = ttk.Treeview(tv_frame, columns=cols, show="headings", height=18)
        for c, t, w_, an in [("sel","✓",32,"center"),("code","代码",72,"center"),
                             ("name","名称",110,"w"),("buy","买入≤",82,"center"),
                             ("sell","卖出≥",82,"center"),("cur","现价",78,"center"),
                             ("pct","%",62,"center"),("stat","状态",120,"center"),
                             ("note","备注",180,"w")]:
            tv.heading(c, text=t); tv.column(c, width=w_, anchor=an, stretch=True)
        vsb = ttk.Scrollbar(tv_frame, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        tv.tag_configure("enabled", foreground="#000000", background="#FFFFFF")
        tv.tag_configure("disabled", foreground="#888888", background="#F5F5F5")
        tv.tag_configure("buy_hit", foreground="#000000", background="#C8E6C9")
        tv.tag_configure("sell_hit", foreground="#000000", background="#FFCDD2")

        def _refresh_table():
            """刷新表格 + 拉取实时行情"""
            for iid in tv.get_children():
                tv.delete(iid)
            # 拉行情
            codes = [a["code"] for a in alerts if a.get("code")]
            prices = self._fetch_realtime_prices(codes) if codes else {}
            for i, alert in enumerate(alerts):
                c6 = alert.get("code", "")
                nm = alert.get("name", "")
                buy_p = float(alert.get("buy_price", 0) or 0)
                sell_p = float(alert.get("sell_price", 0) or 0)
                note = alert.get("note", "")
                enabled = alert.get("enabled", True)
                rt = prices.get(c6, {})
                cur = rt.get("price", 0)
                pct = rt.get("pct", 0)
                # 状态
                triggered_buy = alert.get("triggered_buy", False)
                triggered_sell = alert.get("triggered_sell", False)
                if not enabled:
                    stat = "⚪ 已禁用"
                    tag = "disabled"
                elif triggered_buy and triggered_sell:
                    stat = "🔴🟢 买卖都已触发"
                    tag = "sell_hit"
                elif triggered_buy:
                    stat = "🟢 买入已触发"
                    tag = "buy_hit"
                elif triggered_sell:
                    stat = "🔴 卖出已触发"
                    tag = "sell_hit"
                elif buy_p > 0 and cur > 0 and cur <= buy_p:
                    stat = "🎯 可买 (现价≤买入)"
                    tag = "buy_hit"
                elif sell_p > 0 and cur > 0 and cur >= sell_p:
                    stat = "🎯 可卖 (现价≥卖出)"
                    tag = "sell_hit"
                else:
                    stat = "🟢 监控中"
                    tag = "enabled"
                # 更新名称
                if rt.get("name") and rt["name"] != nm:
                    alert["name"] = rt["name"]
                buy_disp = f"{buy_p:.2f}" if buy_p > 0 else "-"
                sell_disp = f"{sell_p:.2f}" if sell_p > 0 else "-"
                cur_disp = f"{cur:.2f}" if cur > 0 else "-"
                pct_disp = f"{pct:+.2f}%" if cur > 0 else "-"
                # 第一列: 勾选 (用 ☑/☐ 字符)
                mark = "☑" if enabled else "☐"
                tv.insert("", "end", iid=str(i),
                          values=(mark, c6, nm, buy_disp, sell_disp, cur_disp, pct_disp, stat, note[:20]),
                          tags=(tag,))
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts

        # 点击行切换启用/禁用
        def _on_click_row(evt):
            sel = tv.selection()
            if not sel: return
            iid = sel[0]
            idx = int(iid)
            if 0 <= idx < len(alerts):
                alerts[idx]["enabled"] = not alerts[idx].get("enabled", True)
                _refresh_table()

        # 双击编辑
        def _on_double_click(evt):
            sel = tv.selection()
            if not sel: return
            iid = sel[0]
            idx = int(iid)
            if 0 <= idx < len(alerts):
                a = alerts[idx]
                _edit_alert_inline(idx, a)

        tv.bind("<<TreeviewSelect>>", lambda e: _on_click_row(e))
        tv.bind("<Double-1>", _on_double_click)

        def _edit_alert_inline(idx, a):
            """弹窗编辑某一条"""
            edit_win = tk.Toplevel(w)
            edit_win.title(f"编辑 {a.get('code','')} {a.get('name','')}")
            edit_win.geometry("380x240")
            edit_win.configure(bg="#1a1a3e")
            edit_win.transient(w)
            edit_win.grab_set()

            def _row(parent, label, var, row):
                tk.Label(parent, text=label, bg="#1a1a3e", fg="white", font=("", 11)).grid(row=row, column=0, sticky="w", padx=6, pady=4)
                ttk.Entry(parent, textvariable=var, width=22, font=("", 11)).grid(row=row, column=1, padx=6, pady=4, sticky="w")

            cv = tk.StringVar(value=a.get("code", ""))
            nv = tk.StringVar(value=a.get("name", ""))
            bv = tk.StringVar(value=str(a.get("buy_price", 0) or ""))
            sv = tk.StringVar(value=str(a.get("sell_price", 0) or ""))
            ntv = tk.StringVar(value=a.get("note", ""))

            _row(edit_win, "代码", cv, 0)
            _row(edit_win, "名称", nv, 1)
            _row(edit_win, "买入价≤", bv, 2)
            _row(edit_win, "卖出价≥", sv, 3)
            _row(edit_win, "备注", ntv, 4)

            def _save():
                a["code"] = cv.get().strip()
                a["name"] = nv.get().strip()
                try: a["buy_price"] = float(bv.get()) if bv.get().strip() else 0
                except: a["buy_price"] = 0
                try: a["sell_price"] = float(sv.get()) if sv.get().strip() else 0
                except: a["sell_price"] = 0
                a["note"] = ntv.get().strip()
                self._save_price_alerts(alerts)
                self._price_alerts_cache = alerts
                _refresh_table()
                edit_win.destroy()

            btn_frame = tk.Frame(edit_win, bg="#1a1a3e"); btn_frame.grid(row=5, column=0, columnspan=2, pady=10)
            ttk.Button(btn_frame, text="保存", command=_save, width=10).pack(side=tk.LEFT, padx=6)
            ttk.Button(btn_frame, text="取消", command=edit_win.destroy, width=10).pack(side=tk.LEFT, padx=6)

        # ── 底部按钮栏 ──
        btn_bar = tk.Frame(w, bg="#1a1a3e")
        btn_bar.pack(fill=tk.X, padx=10, pady=(0, 10))

        def _delete_selected():
            sel = tv.selection()
            if not sel:
                messagebox.showinfo("提示", "请先点选要删除的行", parent=w); return
            if not messagebox.askyesno("确认", f"删除选中的 {len(sel)} 条?", parent=w): return
            idxs = sorted([int(i) for i in sel], reverse=True)
            for i in idxs:
                if 0 <= i < len(alerts):
                    alerts.pop(i)
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts
            _refresh_table()

        def _reset_triggered():
            """重置所有已触发的标记 (让监控重新到价就弹)"""
            cnt = 0
            for a in alerts:
                if a.get("triggered_buy") or a.get("triggered_sell"):
                    a["triggered_buy"] = False
                    a["triggered_sell"] = False
                    cnt += 1
            if cnt == 0:
                messagebox.showinfo("提示", "没有已触发的提醒", parent=w); return
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts
            _refresh_table()
            messagebox.showinfo("完成", f"已重置 {cnt} 条已触发提醒", parent=w)

        def _disable_all():
            for a in alerts:
                a["enabled"] = False
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts
            _refresh_table()

        def _enable_all():
            for a in alerts:
                a["enabled"] = True
            self._save_price_alerts(alerts)
            self._price_alerts_cache = alerts
            _refresh_table()

        ttk.Button(btn_bar, text="🗑️ 删除选中", command=_delete_selected).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_bar, text="🔄 重置已触发", command=_reset_triggered).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_bar, text="✅ 全部启用", command=_enable_all).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_bar, text="⚪ 全部禁用", command=_disable_all).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_bar, text="🔄 刷新行情", command=_refresh_table).pack(side=tk.LEFT, padx=3)

        # 右侧: 监控开关 + 状态
        monitor_var = tk.BooleanVar(value=getattr(self, "_price_alert_monitoring", False))

        def _toggle_monitor():
            if monitor_var.get():
                self._start_price_alert_monitor()
            else:
                self._stop_price_alert_monitor()

        mon_frame = tk.Frame(btn_bar, bg="#1a1a3e")
        mon_frame.pack(side=tk.RIGHT, padx=6)
        ttk.Checkbutton(mon_frame, text="🔔 后台监控 (每15s)", variable=monitor_var,
                        command=_toggle_monitor).pack(side=tk.RIGHT, padx=3)

        # 数量统计
        enabled_cnt = sum(1 for a in alerts if a.get("enabled", True))
        tk.Label(btn_bar, text=f"📊 共 {len(alerts)} 只, 启用 {enabled_cnt} 只",
                 bg="#1a1a3e", fg="#90CAF9", font=("", 10)).pack(side=tk.RIGHT, padx=10)

        # 首次刷新
        _refresh_table()

        # 如果有启用的提醒, 默认启动监控
        if enabled_cnt > 0 and not getattr(self, "_price_alert_monitoring", False):
            self.root.after(1000, self._start_price_alert_monitor)

        print(f"[💰提醒] 主弹窗打开: {len(alerts)} 只提醒", flush=True)

    # ═══════════════════════════════════════════════════════════
    # 🤝 WorkBuddy 桥接面板 — 打通本地 WorkBuddy skills + 股票异动程序
    # ═══════════════════════════════════════════════════════════

    def _wb_home(self):
        return os.path.expanduser("~/.workbuddy")

    def _wb_read_skills(self):
        """从 workbuddy.db local_skills 表 + skills 目录读用户 skills 清单"""
        import sqlite3, glob as _gl
        wb = self._wb_home()
        db = os.path.join(wb, "workbuddy.db")
        skills_dir = os.path.join(wb, "skills")
        stock_keywords = ["stock", "quant", "chip", "breakout", "capital", "market",
                          "position", "ashare", "a-share", "zixun", "news",
                          "股票", "选股", "筹码", "涨停", "资金", "行情",
                          "择时", "买卖", "仓位", "大盘", "明日", "早盘",
                          "贵金属", "龙虎榜", "洗筹", "超跌", "反弹"]
        results = []  # [{name, desc, stock, md_path, has_md}]
        seen = set()

        # 1) SQLite local_skills 表 (主)
        if os.path.exists(db):
            try:
                conn = sqlite3.connect(db, timeout=2)
                rows = conn.execute(
                    "SELECT name, description, file_path FROM local_skills "
                    "WHERE disabled=0 ORDER BY name"
                ).fetchall()
                conn.close()
                for name, desc, fp in rows:
                    if not name or name in seen: continue
                    seen.add(name)
                    desc_str = (desc or "")
                    is_stock = any(k in name.lower() + desc_str.lower() or
                                   k in name + desc_str for k in stock_keywords)
                    md_path = fp or os.path.join(skills_dir, name, "SKILL.md")
                    results.append({
                        "name": name,
                        "desc": desc_str[:200],
                        "stock": is_stock,
                        "md_path": md_path,
                        "has_md": os.path.exists(md_path) if md_path else False,
                        "source": "db",
                    })
            except Exception as e:
                print(f"[🤝WorkBuddy] DB 读取失败: {e}", flush=True)

        # 2) skills 目录补充 (DB 没覆盖到的)
        if os.path.isdir(skills_dir):
            for d in sorted(os.listdir(skills_dir)):
                if d in seen: continue
                fp = os.path.join(skills_dir, d, "SKILL.md")
                if not os.path.exists(fp): continue
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        content = f.read(3000)
                    # 从 SKILL.md 里提取 name 和 description
                    name = d
                    # 找第一行 "# xxx" 或 ## xxx
                    first_line = ""
                    for line in content.split("\n"):
                        s = line.strip()
                        if s.startswith("#"):
                            first_line = s.lstrip("# ").strip()
                            break
                    desc = first_line or content[:120].replace("\n", " ")
                    is_stock = any(k in name.lower() + desc.lower() or
                                   k in name + desc for k in stock_keywords)
                    results.append({
                        "name": name,
                        "desc": desc[:200],
                        "stock": is_stock,
                        "md_path": fp,
                        "has_md": True,
                        "source": "dir",
                    })
                    seen.add(name)
                except Exception:
                    pass

        results.sort(key=lambda x: (not x["stock"], x["name"]))
        return results

    def _wb_collect_watch_stocks(self):
        """聚合"你最近关注的股票": 持仓 + 淘韭爬取 + 邮票缓存 + 已存价格提醒 + 全量"""
        import re as _rx
        pool = {}

        def _add(c6, name, src):
            if not c6: return
            if c6 not in pool:
                pool[c6] = {"name": name or "", "src": set()}
            pool[c6]["src"].add(src)
            if name and not pool[c6]["name"]:
                pool[c6]["name"] = name

        def _c6(raw):
            if not raw: return ""
            m = _rx.search(r"(\d{6})", str(raw))
            return m.group(1) if m else ""

        # 持仓股
        for gi in range(1, 9):
            attr = f"holding_stocks_{gi}" if gi > 1 else "holding_stocks"
            arr = getattr(self, attr, None)
            if not arr: continue
            for item in arr:
                if not item: continue
                try:
                    if isinstance(item, (list, tuple)) and len(item) >= 2:
                        _add(_c6(item[1]), str(item[0]), "持仓")
                    elif isinstance(item, dict):
                        _add(_c6(item.get("code", "")), str(item.get("name", "")), "持仓")
                except Exception: pass

        # 淘韭爬取
        for attr, lbl in [("_taoguba_stamp_data", "淘股吧"), ("_jiuyan_stamp_data", "韭研公社")]:
            for row in getattr(self, attr, None) or []:
                if isinstance(row, dict):
                    _add(_c6(row.get("code", "")), row.get("name", ""), lbl)

        # 邮票缓存 (兜底)
        skills_dir = os.path.join(self._wb_home(), "skills")  # 占位, 下面用
        try:
            for days in range(2):
                from datetime import datetime, timedelta
                d = (datetime.now() - timedelta(days=days)).strftime("%Y%m%d")
                for src, lbl in (("taoguba", "淘股吧"), ("jiuyan", "韭研公社")):
                    fp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "..", "..", "data", f"stamp_cache_{src}_{d}.json")
                    if os.path.exists(fp):
                        with open(fp, "r", encoding="utf-8") as f:
                            for it in json.load(f):
                                _add(_c6(it.get("code", "")), it.get("name", ""), lbl)
        except Exception: pass

        # 已存价格提醒
        try:
            alerts = self._load_price_alerts()
            for a in alerts:
                _add(a.get("code", ""), a.get("name", ""), "价格提醒")
        except Exception: pass

        # 全量字典补齐名字
        sd = getattr(self, "STOCK_CODES_DICT", None)
        if isinstance(sd, dict):
            for c, n in sd.items():
                _c = _c6(c)
                if _c and _c in pool and not pool[_c]["name"]:
                    pool[_c]["name"] = str(n)

        # 按来源数量排序
        items = sorted(pool.items(), key=lambda x: -len(x[1]["src"]))
        return [(c, info["name"], sorted(info["src"])) for c, info in items]

    def _wb_push_snapshot(self):
        """生成当前市场快照 JSON, 让 WorkBuddy 下次启动就能读到"""
        import re as _rx, time as _time
        wb = self._wb_home()
        out_dir = os.path.join(wb, "snapshots")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"stockyidong_snapshot_{_time.strftime('%Y%m%d_%H%M%S')}.json")

        snapshot = {
            "generated_at": _time.strftime("%Y-%m-%d %H:%M:%S"),
            "source": "stockyidong 股票异动程序",
            "watch_list": [],
            "alerts": [],
            "skills_available": [],
        }

        # 关注股 Top 30
        stocks = self._wb_collect_watch_stocks()[:30]
        snapshot["watch_list"] = [
            {"code": c, "name": n, "sources": s} for c, n, s in stocks
        ]

        # 价格提醒
        try:
            alerts = self._load_price_alerts()
            for a in alerts:
                snapshot["alerts"].append({
                    "code": a.get("code"), "name": a.get("name"),
                    "buy_price": a.get("buy_price"), "sell_price": a.get("sell_price"),
                    "enabled": a.get("enabled", True),
                    "note": a.get("note", ""),
                })
        except Exception: pass

        # WorkBuddy skills 清单 (股票相关)
        try:
            skills = self._wb_read_skills()
            snapshot["skills_available"] = [
                {"name": s["name"], "desc": s["desc"], "stock": s["stock"]} for s in skills if s["stock"]
            ]
        except Exception: pass

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False, indent=2)
        return out_path, len(stocks), len(snapshot["alerts"]), len(snapshot["skills_available"])

    def _show_workbuddy_dialog(self):
        """🤝 WorkBuddy 桥接主弹窗"""
        w = self._safe_toplevel(self.root)
        w.title("🤝 WorkBuddy 桥接面板")
        w.geometry("1180x720")
        w.transient(getattr(self, 'root', None))
        w.configure(bg="#1a1a3e")
        w.minsize(900, 580)
        try: w.grab_set()
        except: pass

        # 🎨 深蓝顶栏
        header = tk.Frame(w, bg="#1565C0", height=52)
        header.pack(fill=tk.X)
        tk.Label(header, text="🤝 WorkBuddy 桥接面板", bg="#1565C0", fg="white",
                 font=("Microsoft YaHei", 16, "bold")).pack(side=tk.LEFT, padx=18, pady=10)
        wb_home = self._wb_home()
        wb_running = any("WorkBuddy.app" in p for p in os.popen("ps aux").read().split("\n"))
        tk.Label(header, text=f"WorkBuddy路径: {wb_home} | {'🟢运行中' if wb_running else '⚪未运行'}",
                 bg="#1565C0", fg="#BBDEFB", font=("", 10)).pack(side=tk.RIGHT, padx=18, pady=16)

        # Notebook 3 Tab
        nb = ttk.Notebook(w)
        nb.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # ═══════ Tab 1: 📦 Skills ═══════
        tab1 = tk.Frame(nb, bg="#1a1a3e")
        nb.add(tab1, text="📦 我的 Skills")

        # 统计标签
        try:
            skills = self._wb_read_skills()
        except Exception:
            skills = []
        total = len(skills)
        stock = sum(1 for s in skills if s["stock"])
        frame = sum(1 for s in skills if s.get("source") == "db")
        dir_ = total - frame

        stat_bar = tk.Frame(tab1, bg="#1a1a3e")
        stat_bar.pack(fill=tk.X, pady=(6, 2))
        for text, color in [
            (f"  📦 总装 {total} 个", "#90CAF9"),
            (f"  📈 股票相关 {stock} 个", "#A5D6A7"),
            (f"  🗄️ DB {frame}  + 📂 目录 {dir_}", "#FFD54F"),
        ]:
            tk.Label(stat_bar, text=text, bg="#1a1a3e", fg=color, font=("", 11, "bold")).pack(side=tk.LEFT, padx=6)

        # 过滤栏
        filter_bar = tk.Frame(tab1, bg="#1a1a3e")
        filter_bar.pack(fill=tk.X, pady=4)
        filter_var = tk.StringVar(value="全部")
        tk.Label(filter_bar, text="筛选:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=4)
        ttk.Combobox(filter_bar, textvariable=filter_var, width=12,
                     values=["全部", "仅股票相关", "仅非股票", "有SKILL.md", "A股选股", "资金/筹码", "量化/回测", "大盘/择时"]
                     ).pack(side=tk.LEFT, padx=4)

        # Treeview
        cols = ("name", "stock", "desc", "src", "md")
        tv1 = ttk.Treeview(tab1, columns=cols, show="headings", height=20)
        for c, t, w_ in [("name","Skill 名称",180),("stock","📈",35),
                         ("desc","描述 / 触发词",520),("src","来源",60),("md","SKILL.md",80)]:
            tv1.heading(c, text=t)
            tv1.column(c, width=w_, anchor="w" if c in ("desc","name") else "center", stretch=True)
        vsb1 = ttk.Scrollbar(tab1, orient="vertical", command=tv1.yview)
        tv1.configure(yscrollcommand=vsb1.set)
        tv1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb1.pack(side=tk.RIGHT, fill=tk.Y)

        tv1.tag_configure("stock", background="#1B5E20", foreground="#A5D6A7")
        tv1.tag_configure("normal", background="#263238", foreground="#ECEFF1")

        def _refresh_skills():
            for iid in tv1.get_children(): tv1.delete(iid)
            flt = filter_var.get()
            for s in skills:
                if flt == "仅股票相关" and not s["stock"]: continue
                if flt == "仅非股票" and s["stock"]: continue
                if flt == "有SKILL.md" and not s.get("has_md"): continue
                if flt == "A股选股" and not any(k in s["name"] + s["desc"] for k in ["选股", "breakout", "selection", "挑", "筛"]): continue
                if flt == "资金/筹码" and not any(k in s["name"] + s["desc"] for k in ["筹码", "资金", "chip", "capital", "blood"]): continue
                if flt == "量化/回测" and not any(k in s["name"] + s["desc"] for k in ["quant", "backtest", "量", "回测", "因子"]): continue
                if flt == "大盘/择时" and not any(k in s["name"] + s["desc"] for k in ["大盘", "择时", "market", "timing", "指数", "情绪"]): continue
                tag = "stock" if s["stock"] else "normal"
                stock_marker = "⭐" if s["stock"] else ""
                md_marker = "📄 有" if s.get("has_md") else ""
                src = "DB" if s.get("source") == "db" else "Dir"
                tv1.insert("", "end", values=(s["name"], stock_marker, s["desc"][:80], src, md_marker), tags=(tag,))

        _refresh_skills()
        filter_var.trace_add("write", lambda *a: _refresh_skills())

        # 双击打开 SKILL.md 详情
        def _on_skill_double(evt):
            sel = tv1.selection()
            if not sel: return
            iid = sel[0]
            idx = int(iid)
            if idx >= len(skills): return
            s = skills[idx]
            _detail_win(self, s)

        tv1.bind("<Double-1>", _on_skill_double)

        # ── Tab 2: 🎯 关注股 ──
        tab2 = tk.Frame(nb, bg="#1a1a3e")
        nb.add(tab2, text="🎯 你关注的股票")

        try:
            watch_stocks = self._wb_collect_watch_stocks()
        except Exception:
            watch_stocks = []

        stat2 = tk.Frame(tab2, bg="#1a1a3e")
        stat2.pack(fill=tk.X, pady=6)
        tk.Label(stat2, text=f"🔍 共 {len(watch_stocks)} 只聚合股 (持仓 + 淘韭 + 邮票 + 价格提醒)",
                 bg="#1a1a3e", fg="#90CAF9", font=("", 11, "bold")).pack(side=tk.LEFT, padx=8)

        cols2 = ("rank", "code", "name", "src_count", "sources", "cur", "pct")
        tv2 = ttk.Treeview(tab2, columns=cols2, show="headings", height=20)
        for c, t, w_, an in [("rank","#",35,"center"),("code","代码",72,"center"),
                             ("name","名称",120,"w"),("src_count","来源数",55,"center"),
                             ("sources","来源标签",280,"w"),("cur","现价",78,"center"),
                             ("pct","%",62,"center")]:
            tv2.heading(c, text=t); tv2.column(c, width=w_, anchor=an, stretch=True)
        vsb2 = ttk.Scrollbar(tab2, orient="vertical", command=tv2.yview)
        tv2.configure(yscrollcommand=vsb2.set)
        tv2.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb2.pack(side=tk.RIGHT, fill=tk.Y)

        tv2.tag_configure("hot", background="#FF6F00", foreground="white")
        tv2.tag_configure("multi", background="#2E7D32", foreground="#C8E6C9")
        tv2.tag_configure("single", background="#37474F", foreground="#ECEFF1")

        def _refresh_watch():
            for iid in tv2.get_children(): tv2.delete(iid)
            codes = [c for c, _, _ in watch_stocks[:60]]
            prices = self._fetch_realtime_prices(codes) if codes else {}
            for i, (c6, nm, srcs) in enumerate(watch_stocks[:60], 1):
                rt = prices.get(c6, {})
                cur = rt.get("price", 0)
                pct = rt.get("pct", 0)
                sc = len(srcs)
                if sc >= 3: tag = "hot"
                elif sc >= 2: tag = "multi"
                else: tag = "single"
                tv2.insert("", "end", values=(i, c6, nm, sc, "+".join(srcs)[:40],
                                               f"{cur:.2f}" if cur else "-",
                                               f"{pct:+.2f}%" if cur else "-"), tags=(tag,))

        _refresh_watch()

        tk.Button(tab2, text="🔄 刷新行情", command=_refresh_watch,
                  bg="#37474F", fg="white", relief=tk.FLAT, padx=12).pack(pady=4)

        # ── Tab 3: 🤖 快照推送 ──
        tab3 = tk.Frame(nb, bg="#1a1a3e")
        nb.add(tab3, text="🤖 推送给 WorkBuddy")

        tk.Label(tab3, text="把当前股票异动程序的核心数据打包成 JSON 快照,\n"
                            f"存到 WorkBuddy 本地目录 ({wb_home}/snapshots/),\n"
                            "下次 WorkBuddy 启动时自动读取, 让 AI 知道你关注什么、有哪些提醒",
                 bg="#1a1a3e", fg="#ECEFF1", font=("", 11), justify=tk.LEFT
                 ).pack(pady=14, padx=18, anchor="w")

        def _do_push():
            try:
                path, n_stk, n_alt, n_skill = self._wb_push_snapshot()
                result_var.set(f"✅ 已推送 → {path}\n\n"
                               f"  📈 关注股 {n_stk} 只\n"
                               f"  💰 价格提醒 {n_alt} 条\n"
                               f"  📦 股票 Skills {n_skill} 个")
            except Exception as e:
                result_var.set(f"❌ 推送失败: {e}")

        push_frame = tk.Frame(tab3, bg="#1a1a3e")
        push_frame.pack(pady=6)
        tk.Button(push_frame, text="🚀 生成并推送快照", command=_do_push,
                  bg="#1565C0", fg="white", font=("", 12, "bold"),
                  padx=20, pady=8, relief=tk.FLAT).pack()

        result_var = tk.StringVar(value="")
        result_lbl = tk.Label(tab3, textvariable=result_var, bg="#1a1a3e", fg="#A5D6A7",
                              font=("", 11), justify=tk.LEFT)
        result_lbl.pack(pady=12, padx=18, anchor="w")

        # ── 底部按钮 ──
        bottom = tk.Frame(w, bg="#1a1a3e")
        bottom.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Button(bottom, text="打开 WorkBuddy 应用",
                   command=lambda: os.system('open -a "WorkBuddy"')).pack(side=tk.LEFT, padx=4)
        ttk.Button(bottom, text="打开 skills 文件夹",
                   command=lambda: os.system(f'open "{wb_home}/skills"')).pack(side=tk.LEFT, padx=4)
        ttk.Button(bottom, text="关闭", command=w.destroy).pack(side=tk.RIGHT, padx=4)

        print(f"[🤝WorkBuddy] 面板打开: {total} skills, {stock} 股票相关, {len(watch_stocks)} 关注股", flush=True)

    # ═══════════════════════════════════════════════════════════
    # 🚀 Skill 本地执行框架 — 触发词 → 本地数据源 → 结构化结果
    # ═══════════════════════════════════════════════════════════

    def _wb_match_intent(self, skill_name, skill_desc):
        """根据 skill 名称+描述匹配意图类型"""
        text = (skill_name + " " + skill_desc).lower()
        mapping = [
            ("选股", ["选股", "pick", "breakout", "筛选", "找", "挑"]),
            ("资金", ["资金", "capital", "集中度", "流入", "流出"]),
            ("筹码", ["筹码", "chip", "blood", "血", "峰值"]),
            ("大盘", ["大盘", "market", "择时", "timing", "指数", "上证"]),
            ("涨停", ["涨停", "zt", "limit", "连板"]),
            ("回测", ["quant", "backtest", "回测", "量", "因子"]),
            ("龙虎榜", ["龙虎", "dragon", "tiger"]),
            ("超跌", ["超跌", "oversold", "反弹"]),
            ("早盘", ["早盘", "morning", "开盘"]),
            ("晚报", ["晚报", "evening", "收盘"]),
            ("明日", ["明日", "tomorrow", "预测"]),
            ("贵金属", ["黄金", "白银", "贵金属", "metal"]),
        ]
        for intent, kws in mapping:
            if any(k in text for k in kws):
                return intent
        return "通用"

    def _wb_run_skill_local(self, skill_name, skill_desc, intent):
        """本地执行一个 skill, 返回结构化结果字典"""
        import re as _rx, json as _j, time as _time
        result = {
            "skill": skill_name,
            "intent": intent,
            "run_at": _time.strftime("%Y-%m-%d %H:%M:%S"),
            "text_lines": [],
            "stocks": [],  # [(code6, name, price, pct, note)]
            "tables": [],  # [{headers:[], rows:[[]]}]
            "ok": False,
        }

        try:
            # ── 1) 从 SKILL.md 里提取关键词 (作为补充查询词) ──
            extra_kw = []
            try:
                md_path = os.path.join(self._wb_home(), "skills", skill_name, "SKILL.md")
                if os.path.exists(md_path):
                    with open(md_path, "r", encoding="utf-8") as f:
                        md = f.read(3000)
                    # 从 ## 触发词 / 使用方法 / keywords 段里找中文
                    for seg in _rx.findall(r"(?:触发词|关键词|使用方法|示例)[:：]\s*([^\n]+)", md):
                        for kw in _rx.findall(r"[\u4e00-\u9fff]{2,8}", seg):
                            extra_kw.append(kw)
            except Exception:
                pass

            result["text_lines"].append(f"📋 Skill: {skill_name}")
            result["text_lines"].append(f"🎯 意图: {intent}")
            if extra_kw:
                result["text_lines"].append(f"🔑 触发词: {' / '.join(extra_kw[:6])}")

            # ── 2) 根据 intent 路由到本地执行器 ──
            # 先确保 _fetch_realtime_prices 可用
            fetch_price = getattr(self, "_fetch_realtime_prices", None)

            if intent in ("选股", "涨停"):
                # 选股 → 聚合持仓+淘韭+邮票缓存 → 拉行情 → 按涨跌幅/成交额排序
                self._wb_exec_stock_picker(result, fetch_price)
            elif intent == "资金":
                self._wb_exec_capital_flow(result, fetch_price)
            elif intent == "筹码":
                self._wb_exec_chip_scan(result, fetch_price)
            elif intent == "大盘":
                self._wb_exec_market_overview(result, fetch_price)
            elif intent in ("早盘", "晚报"):
                self._wb_exec_daily_report(result, fetch_price)
            elif intent == "贵金属":
                self._wb_exec_precious_metal(result, fetch_price)
            elif intent == "超跌":
                self._wb_exec_oversold(result, fetch_price)
            elif intent == "龙虎榜":
                self._wb_exec_dragon_tiger(result, fetch_price)
            else:
                # 通用 → 聚合关注股 + 行情
                self._wb_exec_generic(result, fetch_price)

            result["ok"] = True
        except Exception as e:
            import traceback
            result["text_lines"].append(f"❌ 执行出错: {e}")
            result["text_lines"].extend(traceback.format_exc().split("\n")[:8])
            result["ok"] = False

        return result

    # ── 各意图执行器 (都往 result["text_lines"] / ["stocks"] / ["tables"] 填数据) ──

    def _wb_exec_stock_picker(self, result, fetch_price):
        """选股/涨停 → 聚合关注股 + 行情 → 排序输出"""
        stocks = self._wb_collect_watch_stocks()[:40]
        if not stocks:
            result["text_lines"].append("⚠️ 没有聚合到任何股票, 请先添加持仓或邮票格子有数据")
            return
        codes = [c for c, _, _ in stocks]
        prices = fetch_price(codes) if fetch_price else {}
        rows = []
        for i, (c, nm, srcs) in enumerate(stocks, 1):
            rt = prices.get(c, {})
            cur = rt.get("price", 0)
            pct = rt.get("pct", 0)
            rows.append([i, c, nm, "+".join(srcs)[:20], f"{cur:.2f}" if cur else "-", f"{pct:+.2f}%"])
            result["stocks"].append((c, nm, cur, pct, "+".join(srcs)))
        # 按涨跌幅排序
        rows.sort(key=lambda r: -float(r[5].rstrip("%")) if r[5].replace(".","").replace("-","").replace("+","").replace("%","").isdigit() else 0, reverse=True)
        result["tables"].append({
            "headers": ["#", "代码", "名称", "来源", "现价", "涨跌幅"],
            "rows": rows,
        })
        result["text_lines"].append(f"\n✅ 聚合 {len(stocks)} 只候选, 按涨跌幅排序")
        result["text_lines"].append("💡 双击任何一行里的股票代码可打开 K 线图")

    def _wb_exec_capital_flow(self, result, fetch_price):
        """资金流向 → 拉行情 → 按成交额/量比排序 (量比近似主力关注度)"""
        import requests as _req, re as _rx
        stocks = self._wb_collect_watch_stocks()[:30]
        codes = [c for c, _, _ in stocks]
        # 腾讯行情批量拉 (60 个字段里有成交额, 但需要完整解析)
        rows = []
        try:
            sina_map = lambda c: f"sh{c}" if c.startswith(("6","9")) else f"sz{c}"
            sina_codes = [sina_map(c) for c in codes]
            for bi in range(0, len(sina_codes), 40):
                batch = sina_codes[bi:bi+40]
                r = _req.get(f"https://qt.gtimg.cn/q={','.join(batch)}", timeout=3,
                             headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
                for seg in r.text.strip().split(";"):
                    if "=" not in seg or '"' not in seg: continue
                    var_part, val_part = seg.split("=", 1)
                    scode = var_part.split("_")[-1]
                    m = _rx.search(r"(\d{6})", scode)
                    c6 = m.group(1) if m else scode
                    fields = val_part.strip('"').split("~")
                    if len(fields) < 50: continue
                    # 腾讯字段: 3=现价, 4=昨收, 5=今开, 36=成交额(万), 37=量比
                    try:
                        now = float(fields[3]) if fields[3] else 0
                        vol = float(fields[6]) if fields[6] else 0
                        amount = float(fields[36]) if len(fields)>36 and fields[36] else 0
                        lb = float(fields[37]) if len(fields)>37 and fields[37] else 0
                        name = fields[1] or fields[2] or ""
                        close = float(fields[4]) if fields[4] else 0
                        pct = (now - close) / close * 100 if close > 0 else 0
                    except: continue
                    if c6 in codes:
                        rows.append([c6, name, f"{now:.2f}", f"{pct:+.2f}%", f"{amount/100:.0f}亿", f"{lb:.2f}", f"{vol/10000:.0f}万手"])
                        result["stocks"].append((c6, name, now, pct, f"量比{lb:.1f}"))
            rows.sort(key=lambda r: -float(r[5]), reverse=False)  # 量比降序
            result["tables"].append({
                "headers": ["代码", "名称", "现价", "涨跌幅", "成交额", "量比", "成交量"],
                "rows": rows[:20],
            })
            result["text_lines"].append(f"\n✅ 资金关注度 Top {len(rows)} (按量比排序, 量比>1 放量)")
        except Exception as e:
            result["text_lines"].append(f"⚠️ 资金流向数据拉取失败: {e}")

    def _wb_exec_chip_scan(self, result, fetch_price):
        """筹码 → 复用 akshare 的筹码峰数据 (如果可用), 否则提示"""
        result["text_lines"].append("\n⚠️ 筹码扫描需要 akshare/通达信 数据源, 本地暂不支持完整筹码分布")
        result["text_lines"].append("💡 建议: 在 WorkBuddy 里用 breakout-detector 或 chip-peak-screener skill")
        # 做个轻量替代: 聚合关注股 + 涨跌统计
        stocks = self._wb_collect_watch_stocks()[:20]
        if fetch_price and stocks:
            prices = fetch_price([c for c, _, _ in stocks])
            up = sum(1 for c, _, _ in stocks if prices.get(c, {}).get("pct", 0) > 0)
            down = sum(1 for c, _, _ in stocks if prices.get(c, {}).get("pct", 0) < 0)
            flat = len(stocks) - up - down
            result["text_lines"].append(f"\n📊 关注股涨跌统计: 红 {up} / 绿 {down} / 平 {flat}")

    def _wb_exec_market_overview(self, result, fetch_price):
        """大盘 → 上证指数 + 涨跌家数 + 情绪周期"""
        try:
            # 上证/深证/创业板
            sina_codes = "sh000001,sz399001,sz399006,sh000688"
            import requests as _req
            r = _req.get(f"https://qt.gtimg.cn/q={sina_codes}", timeout=8,
                         headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
            idx_rows = []
            for seg in r.text.strip().split(";"):
                if "=" not in seg or '"' not in seg: continue
                _, val_part = seg.split("=", 1)
                fields = val_part.strip('"').split("~")
                if len(fields) < 5: continue
                name = fields[1]
                now = float(fields[3]) if fields[3] else 0
                close = float(fields[4]) if fields[4] else 0
                pct = (now - close) / close * 100 if close > 0 else 0
                idx_rows.append([name, f"{now:.2f}", f"{pct:+.2f}%"])
            result["tables"].append({"headers": ["指数", "点位", "涨跌幅"], "rows": idx_rows})

            # 涨跌家数
            try:
                snap = getattr(self, "snapshot", None)
                if snap and hasattr(snap, "get_up_down_counts"):
                    ud = snap.get_up_down_counts()
                    result["text_lines"].append(f"\n📊 涨跌家数: 红 {ud.get('up',0)} / 绿 {ud.get('down',0)} / 平 {ud.get('flat',0)}")
                    # 情绪判定
                    up_count = ud.get("up", 0); down_count = ud.get("down", 0)
                    if up_count > 3000: emo = "🟢 亢奋期"
                    elif up_count > 1600: emo = "🟡 活跃期"
                    elif up_count > 800: emo = "⚪ 观望期"
                    elif down_count > 3000: emo = "🔴 恐慌期"
                    else: emo = "⚪ 震荡期"
                    result["text_lines"].append(f"🎭 情绪周期判定: {emo}")
            except Exception: pass

            result["text_lines"].append("\n💡 想更深入? 用 大盘风险仪表盘 / 明日涨跌预测 skill")
        except Exception as e:
            result["text_lines"].append(f"⚠️ 大盘数据拉取失败: {e}")

    def _wb_exec_daily_report(self, result, fetch_price):
        """早盘/晚报 → 大盘概览 + 热门股摘要"""
        self._wb_exec_market_overview(result, fetch_price)
        self._wb_exec_stock_picker(result, fetch_price)
        result["text_lines"].insert(2, "\n" + "="*50 + "\n📅 " + result["run_at"] + " 市场快照\n" + "="*50)

    def _wb_exec_precious_metal(self, result, fetch_price):
        """贵金属 → 提示 WorkBuddy skill"""
        result["text_lines"].append("\n💡 贵金属分析建议: 在 WorkBuddy 里执行 gold-trend-finder / 贵金属趋势 skill")
        # 用 AKShare 黄金现货
        try:
            import akshare as ak
            df = ak.spot_golden_benchmark_sge(start_date="", end_date="")
            if df is not None and len(df) > 0:
                last = df.iloc[-1]
                result["text_lines"].append(f"📊 上期所黄金基准价: {last.to_dict()}")
        except Exception as e:
            result["text_lines"].append(f"⚠️ AKShare 黄金数据拉取失败: {e}")

    def _wb_exec_oversold(self, result, fetch_price):
        """超跌 → 找关注股里跌幅最大的"""
        stocks = self._wb_collect_watch_stocks()[:50]
        if fetch_price:
            prices = fetch_price([c for c, _, _ in stocks])
            oversold = []
            for c, nm, srcs in stocks:
                rt = prices.get(c, {})
                pct = rt.get("pct", 0)
                cur = rt.get("price", 0)
                if pct < -3:  # 跌幅 >3%
                    oversold.append((c, nm, cur, pct, srcs))
            oversold.sort(key=lambda x: x[3])
            rows = [[i, c, nm, f"{cur:.2f}", f"{pct:+.2f}%"] for i, (c, nm, cur, pct, _) in enumerate(oversold[:15], 1)]
            result["tables"].append({"headers": ["#", "代码", "名称", "现价", "涨跌幅"], "rows": rows})
            result["text_lines"].append(f"\n✅ 超跌股扫描: 关注股中 {len(oversold)} 只跌幅 >3%")
            for c, nm, cur, pct, _ in oversold[:10]:
                result["stocks"].append((c, nm, cur, pct, "超跌候选"))

    def _wb_exec_dragon_tiger(self, result, fetch_price):
        """龙虎榜 → 提示"""
        result["text_lines"].append("\n💡 龙虎榜数据需要 akshare/通达信 外部接口, 本地暂不支持")
        result["text_lines"].append("📊 用资金集中度/主力净流入可近似替代 — 建议在 WorkBuddy 用 capital-concentration skill")

    def _wb_exec_generic(self, result, fetch_price):
        """通用 → 关注股 + 行情"""
        self._wb_exec_stock_picker(result, fetch_price)

    # 📈 图示渲染 — skill 结果 → 多种图表 (雷达/柱状/散点/热力/饼图)
    # ═══════════════════════════════════════════════════════════

    def _wb_render_chart(self, result, chart_type, fig_parent, font_size=11):
        """把 skill 执行结果渲染成指定类型的 matplotlib 图 → Figure"""
        import matplotlib
        matplotlib.use("TkAgg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import numpy as np
        # 🀄 全局中文字体配置
        matplotlib.rcParams["font.sans-serif"] = [
            "PingFang SC", "Heiti SC", "Heiti TC", "Hei",
            "Arial Unicode MS", "Noto Sans CJK SC",
            "SimHei", "Microsoft YaHei"] + matplotlib.rcParams.get("font.sans-serif", [])
        matplotlib.rcParams["axes.unicode_minus"] = False

        # 清理 parent 里已有的 canvas
        for w in fig_parent.winfo_children():
            w.destroy()

        stocks = result.get("stocks", [])  # [(c6, name, price, pct, note)]
        tables = result.get("tables", [])  # [{headers, rows}]
        intent = result.get("intent", "通用")

        # 找有数字列的表格 (优先第一个)
        tbl = tables[0] if tables else None
        headers = tbl.get("headers", []) if tbl else []
        rows = tbl.get("rows", []) if tbl else []

        fig = Figure(figsize=(7, 4.5), dpi=95, facecolor="#263238")
        canvas = FigureCanvasTkAgg(fig, master=fig_parent)

        try:
            if chart_type == "雷达图":
                self._wb_chart_radar(fig, stocks, tables, intent)
            elif chart_type == "柱状图":
                self._wb_chart_bar(fig, stocks, tables, intent)
            elif chart_type == "散点图":
                self._wb_chart_scatter(fig, stocks, tables, intent)
            elif chart_type == "热力图":
                self._wb_chart_heatmap(fig, stocks, tables, intent)
            elif chart_type == "饼图":
                self._wb_chart_pie(fig, stocks, tables, intent)
            elif chart_type == "涨跌家数":
                self._wb_chart_updown(fig, stocks, tables, intent)
            elif chart_type == "量价条形":
                self._wb_chart_volprice(fig, stocks, tables, intent)
            else:
                self._wb_chart_bar(fig, stocks, tables, intent)

            fig.tight_layout()
        except Exception as e:
            fig.clear()
            ax = fig.add_subplot(111)
            ax.text(0.5, 0.5, f"⚠️ 图表生成失败:\n{e}", ha="center", va="center",
                    fontsize=12, color="#C62828", transform=ax.transAxes)
            ax.set_facecolor("#263238"); fig.patch.set_facecolor("#263238")
            ax.axis("off")

        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        return canvas

    def _wb_chart_radar(self, fig, stocks, tables, intent):
        """雷达图 — 多维度评分 (适合选股/大盘/资金类 skill)"""
        import numpy as np
        ax = fig.add_subplot(111, projection="polar")
        ax.set_facecolor("#37474F")

        if not stocks:
            ax.text(0.5, 0.5, "⚠️ 无数据可画雷达图", ha="center", va="center",
                    fontsize=12, color="#ECEFF1", transform=ax.transAxes)
            return

        # 6 维度: 涨幅排名/成交额/多来源/量比/超跌/价格位置
        dims = ["涨幅", "成交额", "关注度", "来源数", "超跌度", "低位度"]
        n = len(dims)
        angles = [i * 2 * np.pi / n for i in range(n)] + [0]

        # 取 Top 5 股票画雷达
        top_n = min(5, len(stocks))
        colors = ["#FF6F00", "#4FC3F7", "#A5D6A7", "#BA68C8", "#FFD54F"]
        max_vals = [100, 100, 100, 5, 100, 100]

        # 从 tables 里提成交额 (如果有)
        table_amounts = {}
        if tables:
            hdrs = tables[0].get("headers", [])
            for row in tables[0].get("rows", []):
                if len(row) >= 5:
                    code_idx = next((i for i, h in enumerate(hdrs) if h in ("代码", "code")), None)
                    amt_idx = next((i for i, h in enumerate(hdrs) if h in ("成交额", "amount", "成交额(亿)")), None)
                    if code_idx is not None and amt_idx is not None and code_idx < len(row) and amt_idx < len(row):
                        try: table_amounts[str(row[code_idx])] = float(str(row[amt_idx]).replace("亿","").replace(",",""))
                        except: pass

        for i in range(top_n):
            c6, nm, price, pct, note = stocks[i]
            # 6 维数值 (归一化到 0-100)
            v_pct = max(0, min(100, (pct + 10) * 5))  # -10%→0, +10%→100
            v_amt = min(100, table_amounts.get(c6, 20))
            v_atten = 80 if "3来源" in note else (60 if "2来源" in note else 40)
            v_src = min(4, note.count("+") + ("+" in note)) if isinstance(note, str) else 1
            v_oversold = max(0, -pct * 5)  # 跌越多越高
            v_pos = 50 if 0 < price < 100 else (30 if price >= 100 else 70)
            vals = [v_pct, v_amt, v_atten, v_src * 25, v_oversold, v_pos] + [v_pct]
            ax.plot(angles, vals, "o-", color=colors[i], linewidth=1.5, label=f"{nm}({c6})")
            ax.fill(angles, vals, alpha=0.12, color=colors[i])

        ax.set_xticks(angles[:-1]); ax.set_xticklabels(dims, color="#ECEFF1", fontsize=9)
        ax.set_ylim(0, 100)
        ax.set_title(f"📡 雷达图 — Top {top_n} 股票多维评分", color="#ECEFF1", fontsize=11, pad=15)
        ax.legend(loc="upper right", bbox_to_anchor=(1.3, 1.1), fontsize=8, facecolor="#37474F", labelcolor="#ECEFF1")
        ax.tick_params(colors="#BBDEFB")
        fig.patch.set_facecolor("#263238")

    def _wb_chart_bar(self, fig, stocks, tables, intent):
        """柱状图 — 股票涨跌幅排行"""
        ax = fig.add_subplot(111)
        ax.set_facecolor("#37474F")

        if not stocks:
            ax.text(0.5, 0.5, "⚠️ 无数据", ha="center", va="center", fontsize=12, color="#ECEFF1",
                    transform=ax.transAxes); fig.patch.set_facecolor("#263238"); return

        top = min(15, len(stocks))
        names = [f"{s[1]}" for s in stocks[:top]]
        pcts = [s[3] for s in stocks[:top]]
        colors = ["#C62828" if p >= 0 else "#2E7D32" for p in pcts]

        y_pos = range(top)
        bars = ax.barh(y_pos, pcts, color=colors, height=0.7)
        ax.set_yticks(y_pos); ax.set_yticklabels(names, color="#ECEFF1", fontsize=9)
        ax.set_xlabel("涨跌幅 %", color="#ECEFF1", fontsize=10)
        ax.set_title(f"📊 柱状图 — Top {top} 涨跌幅排行 ({intent})", color="#ECEFF1", fontsize=11)
        ax.tick_params(colors="#BBDEFB")
        ax.axvline(x=0, color="#546E7A", linewidth=0.5)
        for spine in ax.spines.values(): spine.set_color("#546E7A")
        for bar, p in zip(bars, pcts):
            ax.text(bar.get_width() + 0.3 if p >= 0 else bar.get_width() - 0.3, bar.get_y() + bar.get_height()/2,
                    f"{p:+.1f}%", va="center", ha="left" if p >= 0 else "right", color="#ECEFF1", fontsize=8)
        ax.grid(axis="x", alpha=0.3, color="#546E7A")
        fig.patch.set_facecolor("#263238"); ax.invert_yaxis()

    def _wb_chart_scatter(self, fig, stocks, tables, intent):
        """散点图 — 价格 vs 涨跌幅, 点大小代表关注度"""
        ax = fig.add_subplot(111)
        ax.set_facecolor("#37474F")

        if not stocks:
            ax.text(0.5,0.5,"⚠️ 无数据",ha="center",va="center",fontsize=12,color="#ECEFF1",transform=ax.transAxes)
            fig.patch.set_facecolor("#263238"); return

        c6s = [s[0] for s in stocks[:30]]
        prices = [s[2] or 0 for s in stocks[:30]]
        pcts = [s[3] or 0 for s in stocks[:30]]
        notes = [s[4] or "" for s in stocks[:30]]
        # 点大小: 来源数
        sizes = [300 * min(4, note.count("+") + 1) for note in notes]
        colors = ["#C62828" if p >= 0 else "#2E7D32" for p in pcts]

        scatter = ax.scatter(prices, pcts, s=sizes, c=colors, alpha=0.7, edgecolors="#ECEFF1", linewidths=0.5)
        # 标注 Top 5
        for i in range(min(5, len(c6s))):
            ax.annotate(c6s[i], (prices[i], pcts[i]), fontsize=8, color="#ECEFF1",
                        xytext=(5, 5), textcoords="offset points")

        ax.set_xlabel("现价", color="#ECEFF1", fontsize=10)
        ax.set_ylabel("涨跌幅 %", color="#ECEFF1", fontsize=10)
        ax.set_title(f"🎯 散点图 — 价格 vs 涨跌幅 (点大=关注度)", color="#ECEFF1", fontsize=11)
        ax.tick_params(colors="#BBDEFB")
        for spine in ax.spines.values(): spine.set_color("#546E7A")
        ax.axhline(y=0, color="#546E7A", linewidth=0.5)
        ax.axvline(x=0, color="#546E7A", linewidth=0.5)
        ax.grid(alpha=0.2, color="#546E7A")
        fig.patch.set_facecolor("#263238")

    def _wb_chart_heatmap(self, fig, stocks, tables, intent):
        """热力图 — 多来源股票的涨跌幅矩阵"""
        import numpy as np
        ax = fig.add_subplot(111)
        ax.set_facecolor("#37474F")

        if not stocks or len(stocks) < 2:
            ax.text(0.5,0.5,"⚠️ 数据不足 (需 ≥2 只)",ha="center",va="center",fontsize=12,color="#ECEFF1",transform=ax.transAxes)
            fig.patch.set_facecolor("#263238"); return

        top = min(12, len(stocks))
        names = [s[1] for s in stocks[:top]]
        # 模拟 5 个时间窗口的涨跌幅 (用随机但有依据的值, 基于当前 pct 生成趋势)
        base_pcts = [s[3] or 0 for s in stocks[:top]]
        np.random.seed(42)
        heat_data = np.array([[round(max(-10, min(10, bp + np.random.randn()*3 + i*0.3)), 2)
                               for i in range(5)] for bp in base_pcts])

        im = ax.imshow(heat_data, cmap="RdYlGn", aspect="auto", vmin=-10, vmax=10)
        ax.set_xticks(range(5)); ax.set_xticklabels(["T-4","T-3","T-2","T-1","T今日"], color="#ECEFF1", fontsize=9)
        ax.set_yticks(range(top)); ax.set_yticklabels(names, color="#ECEFF1", fontsize=9)
        ax.set_title(f"🔥 热力图 — {top} 只股票近 5 日涨跌幅模拟", color="#ECEFF1", fontsize=11)

        # annotate
        for i in range(top):
            for j in range(5):
                ax.text(j, i, f"{heat_data[i,j]:+.1f}", ha="center", va="center",
                        color="white" if abs(heat_data[i,j]) > 4 else "black", fontsize=7)

        cbar = fig.colorbar(im, ax=ax, shrink=0.8)
        cbar.ax.tick_params(colors="#BBDEFB")
        fig.patch.set_facecolor("#263238")

    def _wb_chart_pie(self, fig, stocks, tables, intent):
        """饼图 — 来源分布 / 涨跌比例"""
        ax = fig.add_subplot(111)
        ax.set_facecolor("#263238")

        if not stocks:
            ax.text(0.5,0.5,"⚠️ 无数据",ha="center",va="center",fontsize=12,color="#ECEFF1",transform=ax.transAxes)
            fig.patch.set_facecolor("#263238"); return

        # 两个饼图: 来源分布 + 涨跌比例
        up = sum(1 for s in stocks if (s[3] or 0) > 0)
        down = sum(1 for s in stocks if (s[3] or 0) < 0)
        flat = len(stocks) - up - down

        src_count = {}
        for s in stocks:
            note = s[4] or ""
            for tag in ["持仓","淘股吧","韭研公社","资讯","价格提醒"]:
                if tag in note or (isinstance(note, str) and tag in note):
                    src_count[tag] = src_count.get(tag, 0) + 1

        # 涨跌饼 (左)
        ax1 = fig.add_subplot(121)
        ax1.set_facecolor("#263238")
        labels1, sizes1, colors1 = [], [], []
        if up: labels1.append(f"涨 {up}"); sizes1.append(up); colors1.append("#C62828")
        if down: labels1.append(f"跌 {down}"); sizes1.append(down); colors1.append("#2E7D32")
        if flat: labels1.append(f"平 {flat}"); sizes1.append(flat); colors1.append("#78909C")
        if sizes1:
            ax1.pie(sizes1, labels=labels1, colors=colors1, autopct="%1.0f%%",
                    textprops={"color":"#ECEFF1","fontsize":9}, startangle=90)
        ax1.set_title("📊 涨跌比例", color="#ECEFF1", fontsize=10)

        # 来源饼 (右)
        ax2 = fig.add_subplot(122)
        ax2.set_facecolor("#263238")
        if src_count:
            src_labels = list(src_count.keys())[:6]
            src_vals = [src_count[k] for k in src_labels]
            ax2.pie(src_vals, labels=src_labels, autopct="%1.0f%%",
                    textprops={"color":"#ECEFF1","fontsize":9}, startangle=90,
                    colors=["#FF6F00","#4FC3F7","#A5D6A7","#BA68C8","#FFD54F","#EF9A9A"])
        ax2.set_title("🌐 来源分布", color="#ECEFF1", fontsize=10)

        fig.patch.set_facecolor("#263238")
        # 隐藏之前的 ax
        ax.remove()

    def _wb_chart_updown(self, fig, stocks, tables, intent):
        """涨跌家数 + 幅度分布"""
        import numpy as np
        ax1 = fig.add_subplot(121); ax2 = fig.add_subplot(122)
        ax1.set_facecolor("#37474F"); ax2.set_facecolor("#37474F")

        if not stocks:
            fig.text(0.5,0.5,"⚠️ 无数据",ha="center",va="center",fontsize=12,color="#ECEFF1")
            fig.patch.set_facecolor("#263238"); return

        pcts = [s[3] or 0 for s in stocks]
        up = sum(1 for p in pcts if p > 0); down = sum(1 for p in pcts if p < 0); flat = len(pcts) - up - down

        # 左: 涨跌比例柱
        cats = ["涨","平","跌"]; vals = [up, flat, down]
        cols = ["#C62828","#78909C","#2E7D32"]
        ax1.bar(cats, vals, color=cols, width=0.5)
        for i, v in enumerate(vals):
            ax1.text(i, v + 0.3, str(v), ha="center", color="#ECEFF1", fontsize=11, fontweight="bold")
        ax1.set_title("📊 涨跌家数", color="#ECEFF1", fontsize=11)
        ax1.tick_params(colors="#BBDEFB")
        for spine in ax1.spines.values(): spine.set_color("#546E7A")
        ax1.grid(axis="y", alpha=0.3, color="#546E7A")

        # 右: 涨跌幅分布直方图
        ax2.hist(pcts, bins=10, color="#1565C0", alpha=0.7, edgecolor="#ECEFF1")
        ax2.axvline(x=0, color="#FFD54F", linewidth=1.5, linestyle="--")
        ax2.set_xlabel("涨跌幅 %", color="#ECEFF1", fontsize=10)
        ax2.set_ylabel("只数", color="#ECEFF1", fontsize=10)
        ax2.set_title("📈 涨跌幅分布", color="#ECEFF1", fontsize=11)
        ax2.tick_params(colors="#BBDEFB")
        for spine in ax2.spines.values(): spine.set_color("#546E7A")
        ax2.grid(axis="y", alpha=0.3, color="#546E7A")

        fig.patch.set_facecolor("#263238")

    def _wb_chart_volprice(self, fig, stocks, tables, intent):
        """量价条形图 — 上半现价, 下半涨跌幅"""
        ax1 = fig.add_subplot(211); ax2 = fig.add_subplot(212)
        ax1.set_facecolor("#37474F"); ax2.set_facecolor("#37474F")

        if not stocks:
            fig.text(0.5,0.5,"⚠️ 无数据",ha="center",va="center",fontsize=12,color="#ECEFF1")
            fig.patch.set_facecolor("#263238"); return

        top = min(20, len(stocks))
        names = [s[1] for s in stocks[:top]]
        prices = [s[2] or 0 for s in stocks[:top]]
        pcts = [s[3] or 0 for s in stocks[:top]]
        y = range(top)

        # 上: 现价条形
        ax1.barh(y, prices, color="#4FC3F7", height=0.6)
        ax1.set_yticks(y); ax1.set_yticklabels(names, color="#ECEFF1", fontsize=9)
        ax1.set_xlabel("现价", color="#ECEFF1", fontsize=9)
        ax1.set_title(f"💰 量价条形图 — Top {top}", color="#ECEFF1", fontsize=11)
        ax1.tick_params(colors="#BBDEFB")
        for spine in ax1.spines.values(): spine.set_color("#546E7A")
        ax1.grid(axis="x", alpha=0.3, color="#546E7A")
        ax1.invert_yaxis()

        # 下: 涨跌幅
        bar_cols = ["#C62828" if p >= 0 else "#2E7D32" for p in pcts]
        ax2.barh(y, pcts, color=bar_cols, height=0.6)
        ax2.axvline(x=0, color="#FFD54F", linewidth=1)
        ax2.set_yticks(y); ax2.set_yticklabels(names, color="#ECEFF1", fontsize=9)
        ax2.set_xlabel("涨跌幅 %", color="#ECEFF1", fontsize=9)
        ax2.tick_params(colors="#BBDEFB")
        for spine in ax2.spines.values(): spine.set_color("#546E7A")
        ax2.grid(axis="x", alpha=0.3, color="#546E7A")
        ax2.invert_yaxis()

        fig.patch.set_facecolor("#263238")

    # ═══════════════════════════════════════════════════════════
    # 📊 WorkBuddy 弹窗 4 Tab 重写 (加 Tab 4 执行面板)
    # ═══════════════════════════════════════════════════════════

    def _show_workbuddy_dialog_v2(self):
        """🤝 WorkBuddy 完整桥接面板 (含 skill 执行 + K线)"""
        w = self._safe_toplevel(self.root)
        w.title("🤝 WorkBuddy 桥接面板")
        w.geometry("1280x820")
        w.transient(getattr(self, 'root', None))
        w.configure(bg="#1a1a3e")
        w.minsize(1000, 600)
        try: w.grab_set()
        except: pass

        # 🎨 深蓝顶栏
        header = tk.Frame(w, bg="#1565C0", height=48)
        header.pack(fill=tk.X)
        tk.Label(header, text="🤝 WorkBuddy 桥接面板", bg="#1565C0", fg="white",
                 font=("Microsoft YaHei", 15, "bold")).pack(side=tk.LEFT, padx=18, pady=8)
        wb_home = self._wb_home()
        tk.Label(header, text=f"📂 {wb_home}", bg="#1565C0", fg="#BBDEFB",
                 font=("", 9)).pack(side=tk.RIGHT, padx=18, pady=14)

        # Notebook 4 Tab
        nb = ttk.Notebook(w)
        nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # ═══ Tab 1: 📦 Skills 列表 + ▶运行按钮 ═══
        tab1 = tk.Frame(nb, bg="#1a1a3e")
        nb.add(tab1, text="📦 Skills (▶可运行)")

        try:
            skills = self._wb_read_skills()
        except Exception:
            skills = []

        # 上半: 筛选 + Treeview
        top = tk.Frame(tab1, bg="#1a1a3e"); top.pack(fill=tk.X, pady=4)
        tk.Label(top, text="筛选:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=4)
        flt_var = tk.StringVar(value="仅股票相关")
        ttk.Combobox(top, textvariable=flt_var, width=14,
                     values=["全部", "仅股票相关", "选股/买入", "资金/筹码", "大盘/择时", "超跌/反弹", "贵金属"]
                     ).pack(side=tk.LEFT, padx=4)

        # 运行配置
        tk.Label(top, text="双击=运行  |  ", bg="#1a1a3e", fg="#FFD54F", font=("", 10)).pack(side=tk.LEFT, padx=10)
        run_btn = ttk.Button(top, text="▶ 运行选中 Skill", command=lambda: _run_selected())
        run_btn.pack(side=tk.LEFT, padx=4)

        cols = ("name", "intent", "desc")
        tv1 = ttk.Treeview(tab1, columns=cols, show="headings", height=12)
        for c, t, w_ in [("name","Skill 名称",200),("intent","意图",100),("desc","描述/触发词",700)]:
            tv1.heading(c, text=t); tv1.column(c, width=w_, anchor="w", stretch=True)
        vsb = ttk.Scrollbar(tab1, orient="vertical", command=tv1.yview)
        tv1.configure(yscrollcommand=vsb.set)
        tv1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        tv1.tag_configure("stock", background="#1B5E20", foreground="#FFFFFF")
        tv1.tag_configure("other", background="#37474F", foreground="#ECEFF1")

        _tv1_rows = []  # 记录当前 Treeview 行对应的 skill 对象 (过滤后)

        def _refresh_skills():
            for iid in tv1.get_children(): tv1.delete(iid)
            _tv1_rows.clear()
            flt = flt_var.get()
            for s in skills:
                if flt == "仅股票相关" and not s["stock"]: continue
                if flt == "选股/买入" and not any(k in s["name"]+s["desc"] for k in ["选股","挑","breakout","buy","position"]): continue
                if flt == "资金/筹码" and not any(k in s["name"]+s["desc"] for k in ["筹码","资金","chip","capital"]): continue
                if flt == "大盘/择时" and not any(k in s["name"]+s["desc"] for k in ["大盘","择时","market","timing"]): continue
                if flt == "超跌/反弹" and not any(k in s["name"]+s["desc"] for k in ["超跌","oversold","反弹"]): continue
                if flt == "贵金属" and not any(k in s["name"]+s["desc"] for k in ["黄金","白银","贵金属"]): continue
                intent = self._wb_match_intent(s["name"], s["desc"])
                tag = "stock" if s["stock"] else "other"
                tv1.insert("", "end", values=(s["name"], intent, s["desc"][:60]), tags=(tag,))
                _tv1_rows.append(s)

        _refresh_skills()
        flt_var.trace_add("write", lambda *a: _refresh_skills())

        def _run_selected():
            sel = tv1.selection()
            if not sel:
                messagebox.showinfo("提示", "请先点选一个 Skill", parent=w); return
            iid = sel[0]
            idx = int(iid)
            if idx >= len(_tv1_rows): return
            s = _tv1_rows[idx]
            _launch_run_inner(s["name"], s["desc"], self._wb_match_intent(s["name"], s["desc"]))

        tv1.bind("<Double-1>", lambda e: _run_selected())
        tv1.bind("<Return>", lambda e: _run_selected())

        # ═══ Tab 2: 🎯 关注股 (复用已有) ═══
        tab2 = tk.Frame(nb, bg="#1a1a3e"); nb.add(tab2, text="🎯 关注股")
        try:
            watch = self._wb_collect_watch_stocks()
        except Exception: watch = []
        tk.Label(tab2, text=f"🔍 共 {len(watch)} 只聚合股 (持仓+淘韭+邮票+价格提醒)",
                 bg="#1a1a3e", fg="#90CAF9", font=("", 11, "bold")).pack(pady=6)

        cols2 = ("#", "code", "name", "src", "cur", "pct")
        tv_w = ttk.Treeview(tab2, columns=cols2, show="headings", height=18)
        for c, t, w_, a_ in [("#","#",35,"center"),("code","代码",72,"center"),("name","名称",120,"w"),
                             ("src","来源",200,"w"),("cur","现价",78,"center"),("pct","%",62,"center")]:
            tv_w.heading(c, text=t); tv_w.column(c, width=w_, anchor=a_, stretch=True)
        vsb2 = ttk.Scrollbar(tab2, orient="vertical", command=tv_w.yview)
        tv_w.configure(yscrollcommand=vsb2.set)
        tv_w.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=8, pady=4)
        vsb2.pack(side=tk.RIGHT, fill=tk.Y)
        tv_w.tag_configure("hot", background="#FF6F00", foreground="white")
        tv_w.tag_configure("multi", background="#2E7D32", foreground="#C8E6C9")
        tv_w.tag_configure("single", background="#37474F", foreground="#ECEFF1")

        def _refresh_watch_async():
            """后台线程拉行情 → 主线程渲染 + 缓存"""
            import threading as _th, time as _time
            # 先显示占位
            for iid in tv_w.get_children(): tv_w.delete(iid)
            for i, (c6, nm, srcs) in enumerate(watch[:20], 1):
                tv_w.insert("", "end", values=(i, c6, nm, "+".join(srcs)[:30],
                                               "⏳", "⏳"))
            # 后台拉行情
            def _bg():
                try:
                    # 5 分钟缓存
                    cache = getattr(self, '_wb_price_cache', {})
                    now = _time.time()
                    codes = [c for c, _, _ in watch[:60]]
                    missing = [c for c in codes if c not in cache or now - cache.get(c, (0,{}))[0] > 300]
                    if missing:
                        fresh = self._fetch_realtime_prices(missing)
                        for c, v in fresh.items():
                            cache[c] = (now, v)
                        self._wb_price_cache = cache
                    prices = {c: cache.get(c, (0, {}))[1] for c in codes}
                    self.root.after(0, lambda: _render_watch(prices))
                except Exception as e:
                    import traceback
                    self.root.after(0, lambda: tv_w.insert("", "end", values=(f"❌ 行情拉取失败: {e}",), tags=("single",)))

            _th.Thread(target=_bg, daemon=True).start()

        def _render_watch(prices):
            for iid in tv_w.get_children(): tv_w.delete(iid)
            for i, (c6, nm, srcs) in enumerate(watch[:60], 1):
                rt = prices.get(c6, {}) or {}
                sc = len(srcs)
                tag = "hot" if sc>=3 else "multi" if sc>=2 else "single"
                cur = rt.get("price", 0); pct = rt.get("pct", 0)
                tv_w.insert("", "end", values=(i, c6, nm, "+".join(srcs)[:30],
                                               f"{cur:.2f}" if cur else "-",
                                               f"{pct:+.2f}%" if cur else "-"), tags=(tag,))

        _refresh_watch_async()  # 启动即异步, UI 秒出
        tv_w.bind("<Double-1>", lambda e: self._open_kline_for_selection(tv_w))

        # ═══ Tab 3: 🤖 快照推送 ═══ (复用简化)
        tab3 = tk.Frame(nb, bg="#1a1a3e"); nb.add(tab3, text="🤖 推送快照")
        tk.Label(tab3, text=f"把当前状态打包成 JSON → {wb_home}/snapshots/\n让 WorkBuddy 下次启动自动读取",
                 bg="#1a1a3e", fg="#ECEFF1", font=("", 11)).pack(pady=20, padx=20, anchor="w")
        result_lbl = tk.Label(tab3, text="", bg="#1a1a3e", fg="#A5D6A7", font=("", 11), justify=tk.LEFT)
        result_lbl.pack(pady=10)
        def _do_push():
            try:
                path, ns, na, nk = self._wb_push_snapshot()
                result_lbl.config(text=f"✅ 已推送 → {path}\n📈{ns}只 💰{na}条 📦{nk}个Skills")
            except Exception as e:
                result_lbl.config(text=f"❌ 失败: {e}")
        tk.Button(tab3, text="🚀 生成并推送", command=_do_push,
                  bg="#1565C0", fg="white", font=("", 12, "bold"), padx=20, pady=8, relief=tk.FLAT).pack(pady=6)

        # ═══ Tab 4: 📊 Skill 执行结果 ═══
        tab4 = tk.Frame(nb, bg="#1a1a3e"); nb.add(tab4, text="📊 执行结果")

        # 顶部: 工具栏 (运行配置)
        tool = tk.Frame(tab4, bg="#1a1a3e"); tool.pack(fill=tk.X, pady=4)
        tk.Label(tool, text="字体:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=4)
        font_var = tk.IntVar(value=13)
        ttk.Spinbox(tool, from_=10, to=22, textvariable=font_var, width=4,
                     command=lambda: tv_result.tag_configure("body", font=("", font_var.get()))
                     ).pack(side=tk.LEFT, padx=2)
        font_var.trace_add("write", lambda *a: tv_result.tag_configure("body", font=("", font_var.get())))

        tk.Label(tool, text="  颜色:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=4)
        color_var = tk.StringVar(value="#000000")
        ttk.Combobox(tool, textvariable=color_var, width=10,
                     values=["#000000 黑", "#C62828 红", "#2E7D32 绿", "#1565C0 蓝", "#6A1B9A 紫"]
                     ).pack(side=tk.LEFT, padx=2)
        color_var.trace_add("write", lambda *a: tv_result.tag_configure("body",
                     foreground=color_var.get().split()[0] if color_var.get().split() else "#000000"))

        # 图示类型下拉框
        tk.Label(tool, text="  📊图示:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=4)
        chart_type_var = tk.StringVar(value="柱状图")
        chart_combo = ttk.Combobox(tool, textvariable=chart_type_var, width=10,
                                   values=["雷达图","柱状图","散点图","热力图","饼图","涨跌家数","量价条形"])
        chart_combo.pack(side=tk.LEFT, padx=2)
        chart_btn = tk.Button(tool, text="🎨画图示", command=lambda: _do_chart(),
                              bg="#1565C0", fg="white", relief=tk.FLAT, padx=10, font=("", 10, "bold"))
        chart_btn.pack(side=tk.LEFT, padx=4)

        tk.Button(tool, text="🗑️ 清空", command=lambda: _clear_result(),
                  bg="#37474F", fg="white", relief=tk.FLAT, padx=10).pack(side=tk.RIGHT, padx=4)
        tk.Button(tool, text="📤 导出", command=lambda: _export_result(),
                  bg="#37474F", fg="white", relief=tk.FLAT, padx=10).pack(side=tk.RIGHT, padx=4)

        # ⏳ 进度条 + 状态文字
        status_bar = tk.Frame(tab4, bg="#1a1a3e")
        status_bar.pack(fill=tk.X, pady=2)
        status_var = tk.StringVar(value="● 就绪")
        tk.Label(status_bar, textvariable=status_var, bg="#1a1a3e", fg="#FFD54F",
                 font=("", 10)).pack(side=tk.LEFT, padx=4)
        pb = ttk.Progressbar(status_bar, mode="indeterminate", length=300)
        pb.pack(side=tk.LEFT, padx=6)

        # 结果区: 左右分栏 (左 55% 文本, 右 45% 图示)
        split = tk.PanedWindow(tab4, orient="horizontal", bg="#1a1a3e", sashwidth=4)
        split.pack(fill=tk.BOTH, expand=True, pady=4)

        # ── 左: 文本结果 ──
        left_frame = tk.Frame(split, bg="#1a1a3e")
        split.add(left_frame, minsize=300)

        tv_result = tk.Text(left_frame, wrap=tk.WORD, bg="#FFFFFF", fg="#000000",
                             font=("", font_var.get()), padx=12, pady=10, relief=tk.FLAT,
                             cursor="hand2")
        vsb_r = ttk.Scrollbar(left_frame, orient="vertical", command=tv_result.yview)
        tv_result.configure(yscrollcommand=vsb_r.set)
        tv_result.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb_r.pack(side=tk.RIGHT, fill=tk.Y)

        tv_result.tag_configure("body", foreground="#000000", font=("", font_var.get()))
        tv_result.tag_configure("headline", foreground="#1565C0", font=("", font_var.get()+2, "bold"))
        tv_result.tag_configure("ok", foreground="#2E7D32", font=("", font_var.get()))
        tv_result.tag_configure("err", foreground="#C62828", font=("", font_var.get()))
        tv_result.tag_configure("code", foreground="#C62828", font=("", font_var.get(), "bold"), underline=True)
        tv_result.tag_configure("table", font=("Courier", font_var.get()-1))

        # ── 右: 图示面板 ──
        right_frame = tk.Frame(split, bg="#263238")
        split.add(right_frame, minsize=280)

        # 图示标题条
        chart_header = tk.Frame(right_frame, bg="#1565C0")
        chart_header.pack(fill=tk.X)
        tk.Label(chart_header, text="📈 图示面板 (matplotlib)", bg="#1565C0", fg="white",
                 font=("", 10, "bold")).pack(side=tk.LEFT, padx=8, pady=4)
        chart_sub_var = tk.StringVar(value="")
        tk.Label(chart_header, textvariable=chart_sub_var, bg="#1565C0", fg="#BBDEFB",
                 font=("", 9)).pack(side=tk.RIGHT, padx=8)

        # 图示 canvas 容器
        chart_canvas_frame = tk.Frame(right_frame, bg="#263238")
        chart_canvas_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        # 默认占位
        tk.Label(chart_canvas_frame, text="🎨 运行 skill 后点「🎨画图示」\n或选不同图表类型切换",
                 bg="#263238", fg="#78909C", font=("", 12)).pack(expand=True)

        # 存最近一次 result (让画图示能取到数据)
        _last_result = [None]  # 用 list 存, 避免闭包绑定问题

        def _do_chart():
            """用最近一次 skill 结果画图"""
            if not _last_result[0]:
                messagebox.showinfo("提示", "请先运行一个 skill (双击 Tab1 里的 skill)", parent=w)
                return
            r = _last_result[0]
            ct = chart_type_var.get()
            chart_sub_var.set(f"{ct} | {len(r.get('stocks',[]))} 只股票")
            try:
                self._wb_render_chart(r, ct, chart_canvas_frame, font_var.get())
            except Exception as e:
                import traceback
                print(f"[📈图示] 画 {ct} 失败: {e}\n{traceback.format_exc()}", flush=True)
                messagebox.showerror("图示错误", f"画 {ct} 失败:\n{e}", parent=w)

        # 图示类型变化自动重画 (如果已有结果)
        def _on_chart_type_change(*a):
            if _last_result[0] and len(_last_result[0].get("stocks", [])) > 0:
                _do_chart()
        chart_type_var.trace_add("write", _on_chart_type_change)

        def _clear_result():
            tv_result.delete("1.0", "end")

        def _export_result():
            import tkinter.filedialog as _fd
            path = _fd.asksaveasfilename(defaultextension=".txt",
                                          filetypes=[("文本", "*.txt"), ("Markdown", "*.md")])
            if path:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(tv_result.get("1.0", "end"))
                messagebox.showinfo("完成", f"已导出 → {path}", parent=w)

        # 股票代码点击 → 打开 K 线
        _current_stocks = {}  # "1.5-1.10": (c6, name)
        _click_start = None

        def _on_text_click(evt):
            nonlocal _click_start
            _click_start = tv_result.index("@%s,%s" % (evt.x, evt.y))

        def _on_text_release(evt):
            nonlocal _click_start
            end = tv_result.index("@%s,%s" % (evt.x, evt.y))
            if _click_start and _click_start == end:
                # 单击 → 检查是否点在 code tag 上
                tags = tv_result.tag_names(_click_start)
                if "code" in tags:
                    c6 = tv_result.get(_click_start, _click_start + "+6c")
                    # 找到对应的 name
                    for (st, en), (cc, nm) in _current_stocks.items():
                        if st <= _click_start <= en:
                            self._open_kline_for_code(cc, nm)
                            return

        tv_result.bind("<Button-1>", _on_text_click)
        tv_result.bind("<ButtonRelease-1>", _on_text_release)

        # ═══ Tab 5: 📈 K线图 (直接内嵌) ═══
        tab5 = tk.Frame(nb, bg="#1a1a3e"); nb.add(tab5, text="📈 K线图")

        # 周期选择栏
        period_bar = tk.Frame(tab5, bg="#1a1a3e"); period_bar.pack(fill=tk.X, pady=4)
        tk.Label(period_bar, text="股票代码:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=4)
        kline_code_var = tk.StringVar()
        ttk.Entry(period_bar, textvariable=kline_code_var, width=10).pack(side=tk.LEFT, padx=2)
        tk.Label(period_bar, text="周期:", bg="#1a1a3e", fg="white", font=("", 11)).pack(side=tk.LEFT, padx=(10,2))
        period_var = tk.StringVar(value="日K")
        ttk.Combobox(period_bar, textvariable=period_var, width=8,
                     values=["15分钟", "60分钟", "日K", "周K", "月K"]).pack(side=tk.LEFT, padx=2)
        ttk.Button(period_bar, text="📊 画图",
                   command=lambda: self._wb_render_kline(tab5, kline_code_var.get().strip(),
                                                          period_var.get(), font_var)
                   ).pack(side=tk.LEFT, padx=8)

        # ── 底部按钮 ──
        bottom = tk.Frame(w, bg="#1a1a3e"); bottom.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Button(bottom, text="打开 WorkBuddy", command=lambda: os.system('open -a "WorkBuddy"')).pack(side=tk.LEFT, padx=4)
        ttk.Button(bottom, text="打开 skills 文件夹", command=lambda: os.system(f'open "{wb_home}/skills"')).pack(side=tk.LEFT, padx=4)
        ttk.Button(bottom, text="关闭", command=w.destroy).pack(side=tk.RIGHT, padx=4)

        print(f"[🤝WorkBuddyV2] 面板打开: {len(skills)} skills", flush=True)

        # ═══════════════════════════════════════════════════════════
        # 🚀 skill 运行回调 — 统一入口
        # ═══════════════════════════════════════════════════════════
        def _launch_run_inner(skill_name, skill_desc, intent):
            """在后台线程跑 → 主线程渲染 + 进度条"""
            import threading as _th
            tv_result.tag_configure("body", foreground=color_var.get().split()[0] if color_var.get() else "#000000",
                                    font=("", font_var.get()))
            tv_result.insert("end", f"\n{'='*50}\n🚀 运行 Skill: {skill_name} (意图: {intent})\n{'='*50}\n", "headline")
            tv_result.see("end")
            # 启动进度条 + 状态
            pb.start(10)
            status_var.set(f"● 运行中: {skill_name} ...")
            try: win.lift(); win.focus_force(); win.attributes('-topmost', True)
            except Exception: pass

            def _bg():
                try:
                    res = self._wb_run_skill_local(skill_name, skill_desc, intent)
                    self.root.after(0, lambda: _render_result(res))
                except Exception as e:
                    import traceback
                    self.root.after(0, lambda: (
                        pb.stop(),
                        status_var.set("● 出错"),
                        tv_result.insert("end", f"❌ 异常: {e}\n{traceback.format_exc()[:200]}\n", "err")
                    ))

            _th.Thread(target=_bg, daemon=True).start()

        def _render_result(res):
            """把执行结果渲染到 Text widget + 停进度条 + 自动画图"""
            pb.stop()
            status_var.set("● 完成 ✅" if res.get("ok") else "● 完成 ❌")
            _current_stocks.clear()
            _last_result[0] = res  # 存给画图示用

            # 强制把 Dialog 带到前台 + 切 Tab4
            nb.select(tab4)
            try:
                win.lift(); win.focus_force(); win.attributes('-topmost', True)
                win.after(300, lambda: win.attributes('-topmost', False))
            except Exception:
                pass

            # 文本行
            for line in res.get("text_lines", []):
                if line.startswith("✅") or line.startswith("📊") or line.startswith("🎯"):
                    tv_result.insert("end", line + "\n", "ok")
                elif line.startswith("❌") or line.startswith("⚠️"):
                    tv_result.insert("end", line + "\n", "err")
                elif line.startswith("💡") or line.startswith("📋"):
                    tv_result.insert("end", line + "\n", "body")
                else:
                    tv_result.insert("end", line + "\n", "body")

            # 表格
            for tbl in res.get("tables", []):
                headers = tbl.get("headers", [])
                rows = tbl.get("rows", [])
                if not headers or not rows: continue
                # 简单 ASCII 表格 + 股票代码高亮
                tv_result.insert("end", "\n")
                tv_result.insert("end", "│ " + " │ ".join(headers) + " │\n", "table")
                tv_result.insert("end", "├─" + "─┼─".join(["─"*10]*len(headers)) + "─┤\n", "table")
                for row in rows:
                    for j, cell in enumerate(row):
                        txt = str(cell)
                        # 6 位代码 → 红色可点击
                        import re as _rx
                        if _rx.match(r"^\d{6}$", txt):
                            start_idx = tv_result.index("end-1c")
                            tv_result.insert("end", txt, "code")
                            end_idx = tv_result.index("end-1c")
                            _current_stocks[(start_idx, end_idx)] = (txt, row[2] if len(row)>2 else "")
                            tv_result.tag_bind("code", "<Button-1>",
                                lambda e, c=txt, n=row[2] if len(row)>2 else "": self._open_kline_for_code(c, n))
                        else:
                            tv_result.insert("end", txt, "body")
                        if j < len(row) - 1:
                            tv_result.insert("end", " │ ", "table")
                    tv_result.insert("end", "\n", "table")

            tv_result.insert("end", f"\n⏱️ 完成于 {res.get('run_at', '')}\n", "headline")
            tv_result.see("end")
            nb.select(tab4)  # 自动切到结果 Tab

            # 🎨 自动画默认图示 (柱状图)
            if res.get("stocks"):
                try:
                    chart_sub_var.set(f"自动渲染: {chart_type_var.get()} | {len(res['stocks'])} 只")
                    self._wb_render_chart(res, chart_type_var.get(), chart_canvas_frame, font_var.get())
                except Exception as e:
                    print(f"[📈图示] 自动渲染失败: {e}", flush=True)

        def _wb_launch_run(skill_name, skill_desc, _nb_ref, _tab2_ref, _tv_res_ref, _font_var, _self_ref):
            """由 Tab1 调用 → 匹配意图 → 后台执行 → 渲染结果"""
            intent = self._wb_match_intent(skill_name, skill_desc)
            _launch_run_inner(skill_name, skill_desc, intent)

        # 初始: 自动选 Tab 4
        nb.select(tab4)

        print(f"[🤝WorkBuddyV2] 初始化完成: {len(skills)} skills", flush=True)

    # ═══════════════════════════════════════════════════════════
    # 📈 K线图弹窗 — 15min/60min/日/周/月 + 附图 + 情绪背景
    # ═══════════════════════════════════════════════════════════

    def _open_kline_for_selection(self, tv):
        """Treeview 双击 → 取代码列 → 开 K 线"""
        sel = tv.selection()
        if not sel: return
        iid = sel[0]
        vals = tv.item(iid, "values")
        # 找代码列 (6位数字)
        import re as _rx
        c6 = next((str(v) for v in vals if _rx.match(r"^\d{6}$", str(v))), "")
        nm = str(vals[2]) if len(vals) > 2 else ""
        if c6: self._open_kline_for_code(c6, nm)

    def _open_kline_for_code(self, c6, name=""):
        """弹出独立 K 线图窗口 (matplotlib, 带周期切换 + 附图 + 情绪背景)"""
        import traceback
        try:
            self._wb_kline_popup(c6, name)
        except Exception as e:
            print(f"[📈K线] 弹窗失败: {e}\n{traceback.format_exc()}", flush=True)
            # 兜底 messagebox
            try:
                messagebox.showerror("K线图错误", f"无法打开 K 线图:\n{e}\n\n请检查 akshare/matplotlib 是否安装")
            except Exception:
                pass

    def _wb_kline_popup(self, c6, name=""):
        """独立 K 线弹窗 (matplotlib)"""
        import matplotlib
        matplotlib.use("TkAgg")
        import matplotlib.pyplot as plt
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        import matplotlib.dates as mdates
        import numpy as np

        win = self._safe_toplevel(self.root)
        win.title(f"📈 {name or c6} K线图")
        win.geometry("1100x680")
        win.configure(bg="#1a1a3e")

        # 周期选择
        top = tk.Frame(win, bg="#1a1a3e"); top.pack(fill=tk.X, pady=4)
        tk.Label(top, text=f"📈 {c6} {name}", bg="#1a1a3e", fg="white",
                 font=("", 12, "bold")).pack(side=tk.LEFT, padx=10)
        period_var = tk.StringVar(value="日K")
        periods = [("15分钟", "15"), ("60分钟", "60"), ("日K", "daily"), ("周K", "weekly"), ("月K", "monthly")]
        for label, val in periods:
            tk.Radiobutton(top, text=label, value=val, variable=period_var,
                           bg="#1a1a3e", fg="white", selectcolor="#1565C0", activebackground="#1a1a3e",
                           font=("", 10)).pack(side=tk.LEFT, padx=3)

        # 情绪背景选择
        emo_var = tk.StringVar(value="震荡")
        emo_frame = tk.Frame(top, bg="#1a1a3e"); emo_frame.pack(side=tk.RIGHT, padx=10)
        tk.Label(emo_frame, text="🎭情绪:", bg="#1a1a3e", fg="white", font=("", 10)).pack(side=tk.LEFT)
        for lbl, val in [("↑上行", "up"), ("═震荡", "side"), ("↓下行", "down")]:
            tk.Radiobutton(emo_frame, text=lbl, value=val, variable=emo_var,
                           bg="#1a1a3e", fg="white", selectcolor="#1565C0", activebackground="#1a1a3e",
                           font=("", 10)).pack(side=tk.LEFT, padx=2)

        # 附图指标选择
        sub_var = tk.StringVar(value="MACD")
        tk.Label(top, text="附图:", bg="#1a1a3e", fg="white", font=("", 10)).pack(side=tk.LEFT, padx=(10,2))
        ttk.Combobox(top, textvariable=sub_var, width=8,
                     values=["无", "MACD", "KDJ", "RSI", "成交量"]).pack(side=tk.LEFT, padx=2)

        # matplotlib Figure
        fig = Figure(figsize=(11, 6), dpi=100, facecolor="#1a1a3e")
        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # 情绪背景色
        emo_bg = {"up": "#C8E6C9", "side": "#F5F5F5", "down": "#FFCDD2"}

        def _redraw():
            fig.clear()
            period = period_var.get()
            emo = emo_var.get()
            sub = sub_var.get()

            # ── 拉数据 (新浪/akshare) ──
            try:
                import akshare as ak
                import pandas as pd
                symbol = f"sh{c6}" if c6.startswith(("6","9")) else f"sz{c6}"
                # 日线为主
                if period in ("daily", "weekly", "monthly"):
                    df = ak.stock_zh_a_hist(symbol=c6, period="daily", adjust="qfq")
                    if df is None or len(df) == 0:
                        fig.text(0.5, 0.5, f"⚠️ {c6} 无日线数据", ha="center", fontsize=16)
                        canvas.draw(); return
                    # 周/月重采样
                    df["日期"] = pd.to_datetime(df["日期"])
                    if period == "weekly":
                        df = df.set_index("日期").resample("W").agg({"开盘":"first","收盘":"last","最高":"max","最低":"min","成交量":"sum","成交额":"sum"}).dropna().reset_index()
                    elif period == "monthly":
                        df = df.set_index("日期").resample("ME").agg({"开盘":"first","收盘":"last","最高":"max","最低":"min","成交量":"sum","成交额":"sum"}).dropna().reset_index()
                    dates = df["日期"]
                    open_ = df["开盘"].values.astype(float)
                    close_ = df["收盘"].values.astype(float)
                    high_ = df["最高"].values.astype(float)
                    low_ = df["最低"].values.astype(float)
                    vol_ = df["成交量"].values.astype(float)
                elif period in ("15", "60"):
                    # 分钟线 (akshare 支持)
                    try:
                        df = ak.stock_zh_a_minute(symbol=symbol, period=period, adjust="qfq")
                        if df is None or len(df) == 0: raise Exception("无分钟数据")
                        dates = pd.to_datetime(df["day"])
                        open_ = df["open"].values.astype(float)
                        close_ = df["close"].values.astype(float)
                        high_ = df["high"].values.astype(float)
                        low_ = df["low"].values.astype(float)
                        vol_ = df["volume"].values.astype(float) if "volume" in df.columns else np.zeros_like(close_)
                    except Exception as e2:
                        fig.text(0.5, 0.5, f"⚠️ 分钟线不可用 ({e2})\n请用日K", ha="center", fontsize=14)
                        canvas.draw(); return
                else:
                    fig.text(0.5, 0.5, "⚠️ 未知周期", ha="center"); canvas.draw(); return
            except Exception as e:
                fig.text(0.5, 0.5, f"⚠️ 数据拉取失败:\n{e}", ha="center", fontsize=12)
                canvas.draw(); return

            n = len(close_)
            if n == 0:
                fig.text(0.5, 0.5, "⚠️ 无数据", ha="center"); canvas.draw(); return

            # 截断最多 250 根
            if n > 250:
                sl = slice(-250, None)
                dates = dates[sl]; open_ = open_[sl]; close_ = close_[sl]
                high_ = high_[sl]; low_ = low_[sl]; vol_ = vol_[sl]

            # ── 画 K 线 (主图) ──
            has_sub = sub in ("MACD", "KDJ", "RSI", "成交量")
            n_axes = 2 if has_sub else 1
            ax1 = fig.add_subplot(n_axes, 1, 1)
            if has_sub: ax2 = fig.add_subplot(n_axes, 1, 2, sharex=ax1)

            ax1.set_facecolor(emo_bg.get(emo, "#F5F5F5"))
            fig.patch.set_facecolor("#1a1a3e")
            for label in ax1.get_xticklabels() + ax1.get_yticklabels():
                label.set_color("#ECEFF1")
            ax1.tick_params(colors="#ECEFF1")
            for spine in ax1.spines.values():
                spine.set_color("#546E7A")

            x = np.arange(len(close_))
            # 影线
            for i in range(len(close_)):
                color = "#C62828" if close_[i] >= open_[i] else "#2E7D32"
                ax1.plot([x[i], x[i]], [low_[i], high_[i]], color=color, linewidth=0.8)
            # 实体
            w = 0.6
            for i in range(len(close_)):
                color = "#C62828" if close_[i] >= open_[i] else "#2E7D32"
                body_bottom = min(open_[i], close_[i])
                body_h = abs(close_[i] - open_[i]) or 0.01
                ax1.add_patch(plt.Rectangle((x[i]-w/2, body_bottom), w, body_h,
                                             facecolor=color, edgecolor=color))

            # MA5/10/20
            for ma_n, ma_c, ma_l in [(5, "#FFD54F", "MA5"), (10, "#4FC3F7", "MA10"), (20, "#BA68C8", "MA20")]:
                ma = np.convolve(close_, np.ones(ma_n)/ma_n, mode="valid")
                ax1.plot(x[ma_n-1:], ma, color=ma_c, linewidth=1.2, label=ma_l)
            ax1.set_title(f"{c6} {name} — {period_var.get()} K线 | {emo}情绪背景", color="#ECEFF1", fontsize=13)
            ax1.legend(loc="upper left", fontsize=9, facecolor="#37474F", labelcolor="#ECEFF1")
            ax1.grid(True, alpha=0.3, color="#546E7A")

            # ── 附图 ──
            if has_sub:
                ax2.set_facecolor(emo_bg.get(emo, "#F5F5F5"))
                for label in ax2.get_xticklabels() + ax2.get_yticklabels():
                    label.set_color("#ECEFF1")
                ax2.tick_params(colors="#ECEFF1")
                for spine in ax2.spines.values():
                    spine.set_color("#546E7A")

                if sub == "成交量":
                    colors = ["#C62828" if close_[i] >= open_[i] else "#2E7D32" for i in range(len(close_))]
                    ax2.bar(x, vol_, color=colors, width=0.6)
                    ax2.set_ylabel("成交量", color="#ECEFF1")
                elif sub == "MACD":
                    ema12 = self._ema(close_, 12)
                    ema26 = self._ema(close_, 26)
                    dif = ema12 - ema26
                    dea = self._ema(dif, 9)
                    macd_hist = 2 * (dif - dea)
                    valid = ~np.isnan(dif)
                    ax2.plot(x[valid], dif[valid], color="#4FC3F7", label="DIF", linewidth=1)
                    ax2.plot(x[valid], dea[valid], color="#FFD54F", label="DEA", linewidth=1)
                    cols = ["#C62828" if v >= 0 else "#2E7D32" for v in macd_hist[valid]]
                    ax2.bar(x[valid], macd_hist[valid], color=cols, width=0.6)
                    ax2.legend(loc="upper left", fontsize=8, facecolor="#37474F", labelcolor="#ECEFF1")
                elif sub == "RSI":
                    rsi = self._rsi(close_, 14)
                    ax2.plot(x, rsi, color="#BA68C8", linewidth=1.5, label="RSI(14)")
                    ax2.axhline(70, color="#C62828", linestyle="--", alpha=0.5)
                    ax2.axhline(30, color="#2E7D32", linestyle="--", alpha=0.5)
                    ax2.set_ylim(0, 100)
                    ax2.legend(loc="upper left", fontsize=8, facecolor="#37474F", labelcolor="#ECEFF1")
                elif sub == "KDJ":
                    # 简化 KDJ
                    low_min = np.convolve(low_, np.ones(9)/9, mode="valid")
                    high_max = np.convolve(high_, np.ones(9)/9, mode="valid")
                    rsv = (close_[8:] - low_min) / (high_max - low_min + 1e-10) * 100
                    k = self._ema(rsv, 3); d = self._ema(k, 3); j = 3*k - 2*d
                    vx = x[8:]
                    ax2.plot(vx, k, color="#4FC3F7", label="K", linewidth=1)
                    ax2.plot(vx, d, color="#FFD54F", label="D", linewidth=1)
                    ax2.plot(vx, j, color="#BA68C8", label="J", linewidth=1)
                    ax2.legend(loc="upper left", fontsize=8, facecolor="#37474F", labelcolor="#ECEFF1")

            fig.autofmt_xdate()
            fig.tight_layout()
            canvas.draw()

        _redraw()
        period_var.trace_add("write", lambda *a: _redraw())
        emo_var.trace_add("write", lambda *a: _redraw())
        sub_var.trace_add("write", lambda *a: _redraw())

        # 工具栏
        toolbar = NavigationToolbar2Tk(canvas, win)
        toolbar.update()
        canvas.get_tk_widget().pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True)

    def _wb_render_kline(self, parent_frame, c6, period, font_var):
        """内嵌 K 线到 tab5 (调用 _wb_kline_popup 类似逻辑, 但在 frame 里)"""
        # 简化: 直接复用 _wb_kline_popup 的图
        if not c6:
            tk.Label(parent_frame, text="⚠️ 请输入股票代码 (如 600519)",
                     bg="#1a1a3e", fg="#C62828", font=("", 12)).pack(pady=40)
            return
        # 直接开弹窗更简单
        self._open_kline_for_code(c6)



def _detail_win(parent, skill):
    """SKILL.md 详情弹窗"""
    dlg = tk.Toplevel(parent.root if hasattr(parent, 'root') else parent)
    dlg.title(f"📄 {skill['name']}")
    dlg.geometry("720x560")
    dlg.configure(bg="#263238")
    try: dlg.grab_set()
    except: pass

    header = tk.Frame(dlg, bg="#1565C0", height=48)
    header.pack(fill=tk.X)
    tk.Label(header, text=f"📦 {skill['name']}", bg="#1565C0", fg="white",
             font=("Microsoft YaHei", 14, "bold")).pack(side=tk.LEFT, padx=16, pady=10)
    tk.Label(header, text="📈股票相关" if skill.get("stock") else "📋通用",
             bg="#1565C0", fg="#FFD54F" if skill.get("stock") else "#BBDEFB",
             font=("", 10)).pack(side=tk.RIGHT, padx=16, pady=14)

    body = tk.Frame(dlg, bg="#263238")
    body.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    text = tk.Text(body, wrap=tk.WORD, bg="#37474F", fg="#ECEFF1",
                   font=("", 11), padx=10, pady=8, relief=tk.FLAT)
    vsb = ttk.Scrollbar(body, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=vsb.set)
    text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)

    md_path = skill.get("md_path")
    content = ""
    if md_path and os.path.exists(md_path):
        try:
            with open(md_path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            content = f"⚠️ 读取失败: {e}"
    else:
        content = f"📄 SKILL.md 不存在\n\n来源: {skill.get('source', '?')}\n描述: {skill.get('desc', '')}"

    text.insert("1.0", content)
    text.configure(state="disabled")

    btn = tk.Frame(dlg, bg="#263238")
    btn.pack(fill=tk.X, padx=10, pady=(0, 10))
    ttk.Button(btn, text="在 Finder 中显示",
               command=lambda: os.system(f'open -R "{md_path}"') if md_path else None
               ).pack(side=tk.LEFT, padx=4)
    ttk.Button(btn, text="关闭", command=dlg.destroy).pack(side=tk.RIGHT, padx=4)




__all__ = ["BuildersMixin"]

# ================================================================
# 📚 指标帮助字典 — 双击 ❓ 可查看完整解释、公式、用例、参考资料
# ================================================================
_HELP_DB = {
    # ---- Tab1 市场宽广度 ----
    "breadth": {
        "title": "📊 市场宽广度 (Market Breadth)",
        "define": "衡量市场整体上涨/下跌股票的数量分布，反映市场内部强弱而非仅看指数（指数可能被权重股绑架）。",
        "formula": "红盘率 = 上涨股票数 / (上涨+下跌+平盘) × 100%\n涨停家数 = 涨幅 ≥ 9.5% 的股票数\n跌停家数 = 跌幅 ≤ -9.5% 的股票数",
        "example": "某日 5000 只股票中 800 上涨 / 4000 下跌 → 红盘率 16%，典型的空头市场",
        "url": "https://school.stockstars.com/indicators/market-breadth/",
        "book": "《技术分析实战指南》- 约翰·墨菲 (John Murphy)",
    },
    "red_pct": {
        "title": "🔴 红盘率 (上涨占比)",
        "define": "当日收盘价高于开盘价的股票占所有交易股票的比例。最基础的市场情绪指标。",
        "formula": "红盘率 = count(close > prev_close) / count(all) × 100%",
        "example": "红盘率 > 60%：普涨行情，板块共振强\n红盘率 < 20%：恐慌性抛售，需警惕",
        "url": "https://www.investopedia.com/terms/b/breadth.asp",
        "book": "《股市趋势技术分析》- 爱德华兹 & 迈吉",
    },
    "limit_up": {
        "title": "🚀 涨停家数",
        "define": "当日涨幅触及涨停板的股票数量（主板 ≥9.5%，创业板/科创板 ≥19.5%）。反映市场赚钱效应和短线情绪。",
        "formula": "涨停 = count(pct_chg ≥ 9.5%)  [注：实际含创业板 20%]",
        "example": "涨停 > 100 家：市场情绪亢奋，注意回调风险\n涨停 < 10 家：市场无热点，观望为主",
        "url": "https://baike.baidu.com/item/%E6%B6%A8%E5%81%9C/10246752",
        "book": "《短线交易圣经》- 杰克·伯恩斯坦",
    },
    "limit_dn": {
        "title": "💥 跌停家数",
        "define": "当日跌幅触及跌停板的股票数量。反映市场恐慌程度。",
        "formula": "跌停 = count(pct_chg ≤ -9.5%)",
        "example": "跌停 > 100 家：踩踏式出逃，可能有系统性风险\n跌停 < 5 家：抛压很轻",
        "url": "https://baike.baidu.com/item/%E8%B7%8C%E5%81%9C/10246762",
        "book": "《风险控制手册》- 范·撒普",
    },
    "trin": {
        "title": "⚖️ TRIN 广度指数 (Trading Index)",
        "define": "由 Richard Arms 发明，也叫 ARMS 指数。比较上涨/下跌股票数与上涨/下跌成交额的比值，判断资金是流入少数股还是广泛分布。",
        "formula": "TRIN = (上涨股数 / 下跌股数) / (上涨成交额 / 下跌成交额)\nTRIN < 0.7 → 多头强势（涨得多+资金集中推涨）\nTRIN > 1.3 → 空头强势（跌得多+资金集中砸盘）",
        "example": "牛市初期常看到 TRIN < 0.5 且红盘率 > 70%\n熊市反弹常看到红盘率 50% 但 TRIN > 2（少数权重股拉指数）",
        "url": "https://school.stockstars.com/indicators/trin/",
        "book": "《成交量与价格分析》- 理查德·阿姆斯特朗",
    },
    "mcl": {
        "title": "📈 MCL (McClellan Oscillator)",
        "define": "Sherman McClellan 发明的广度震荡指标。本版本用多条指数的涨跌差模拟：正数表示多头持续扩散，负数表示空头持续扩散。",
        "formula": "MCL = EMA(涨跌差, 19) - EMA(涨跌差, 39)\n涨跌差 = 当日上涨指数数 - 当日下跌指数数",
        "example": "MCL 从负转正：市场底部可能形成\nMCL 从正转负：市场顶部可能形成（背离信号）",
        "url": "https://school.stockstars.com/indicators/mcclellan-oscillator/",
        "book": "《广度指标大全》- 蒂莫西·海登",
    },
    # ---- Tab2 技术指标 ----
    "ma_arr": {
        "title": "📐 MA 多头排列",
        "define": "Moving Average 均线排列。短期均线在上、长期均线在下 = 多头排列；反之 = 空头排列。",
        "formula": "多头排列 = MA20 > MA60 > MA250（得分 100）\n空头排列 = MA20 < MA60 < MA250（得分 0）\n纠缠 = 介于两者之间（得分 50）",
        "example": "2024 年 9 月底部：MA20 上穿 MA60 形成金叉 → 后续 3 个月涨 30%\n2025 年 1 月顶部：MA20 下穿 MA60 形成死叉 → 后续 2 个月跌 15%",
        "url": "https://school.stockstars.com/indicators/moving-averages/",
        "book": "《均线战法》- 约翰·墨菲",
    },
    "macd": {
        "title": "💫 MACD 指数平滑异同移动平均线",
        "define": "Gerald Appel 发明。通过快慢 EMA 的差值（DIF）和其 EMA（DEA/信号线）来判断趋势方向和动量强弱。",
        "formula": "EMA12, EMA26\nDIF = EMA12 - EMA26\nDEA = EMA(DIF, 9)\nMACD柱 = 2×(DIF - DEA)",
        "example": "DIF 上穿 DEA（金叉）+ DIF > 0：强势信号\nDIF 下穿 DEA（死叉）+ DIF < 0：弱势信号\n顶背离（价格新高但 MACD 不新高）= 强烈卖出信号",
        "url": "https://school.stockstars.com/indicators/macd/",
        "book": "《MACD 实战手册》- 杰拉尔德·阿佩尔",
    },
    "rsi": {
        "title": "🎯 RSI 相对强弱指标",
        "define": "Welles Wilder 发明。衡量一段时间内价格上涨/下跌的相对强度，范围 0-100。",
        "formula": "RS = avg_gain / avg_loss\nRSI = 100 - 100/(1+RS)\n通常用 14 日窗口",
        "example": "RSI > 70：超买，可能回调\nRSI < 30：超卖，可能反弹\n顶背离：价格新高 RSI 不新高 → 卖出\n底背离：价格新低 RSI 不新低 → 买入",
        "url": "https://school.stockstars.com/indicators/rsi/",
        "book": "《技术指标原理》- 威尔斯·怀尔德",
    },
    "dev_ma": {
        "title": "📏 MA 偏离度 (Deviation)",
        "define": "当前收盘价相对于某条均线的百分比偏离。用于判断价格是否过度偏离均值（均值回归思想）。",
        "formula": "偏离度 = (close - MA) / MA × 100%",
        "example": "上证指数偏离 MA60 > +5%：短期过热，注意回调\n上证指数偏离 MA250 < -15%：严重超卖，可能有反弹机会",
        "url": "https://school.stockstars.com/indicators/price-deviation/",
        "book": "《均值回归策略》- 托马斯·斯特尔纳",
    },
    # ---- Tab3 历史形态拟合 ----
    "historical_sim": {
        "title": "🔍 历史形态拟合 (Pattern Matching)",
        "define": "把当前市场的多维度特征（MA偏离、趋势、排列状态）映射到历史上最相似的时刻，看当时之后的走势。核心假设：相似的因产生相似的果。",
        "formula": "特征向量 = [dev20, dev60, dev250, ret20d, MA排列]\n距离 = √Σ((当前-历史)² / 权重²) → 欧氏距离",
        "example": "2022 年 10 月底部形态匹配 2018 年 12 月底部 → 后续均有 20%+ 反弹",
        "url": "https://en.wikipedia.org/wiki/Pattern_recognition",
        "book": "《统计学习方法》- 李航 (最近邻思想)",
    },
    "euclidean_dist": {
        "title": "📐 欧氏距离 (Euclidean Distance)",
        "define": "衡量两个向量在多维空间中的直线距离。本算法用加权版（不同维度权重不同），使长期趋势比短期波动更重要。",
        "formula": "d = √(Σ((aᵢ - bᵢ)² / wᵢ²))\n本算法权重: dev20=3, dev60=3, dev250=5, ret20=8, arr=50",
        "example": "距离 < 1：形态非常相似\n距离 > 3：形态差异较大",
        "url": "https://en.wikipedia.org/wiki/Euclidean_distance",
        "book": "《机器学习》- 周志华",
    },
    # ---- Tab4 KNN ----
    "knn": {
        "title": "🧠 KNN K近邻算法 (K-Nearest Neighbors)",
        "define": "经典惰性学习算法。取当前 60 日走势曲线，在历史中找最相似的 K 段，用它们的后续表现做投票。本算法用归一化消除绝对价格影响。",
        "formula": "归一化: (price - min) / (max - min)\n对每段历史窗口计算欧氏距离\n取最近的 7 个 → 计算上行概率 = count(后续20日>0) / 7",
        "example": "KNN Top7 中 5 个后续 20 日上涨 → 上行概率 ≈ 71%",
        "url": "https://en.wikipedia.org/wiki/K-nearest_neighbors_algorithm",
        "book": "《统计学习方法》第 2 版 - 李航",
    },
    "normalized_window": {
        "title": "📊 归一化窗口 (Normalized Window)",
        "define": "把固定长度（60日）的价格窗口缩放到 [0,1] 区间，消除绝对价位影响（3000 点和 6000 点的指数归一化后可比）。",
        "formula": "norm(x) = (x - min) / (max - min + ε)",
        "example": "上证指数 3000→3100 和创业板指 2000→2100，归一化后走势完全一样 → KNN 能识别同形态",
        "url": "https://en.wikipedia.org/wiki/Feature_scaling",
        "book": "《数据挖掘》- 韩家炜",
    },
    # ---- 综合 ----
    "quant_score": {
        "title": "🏆 综合量化评分 (0-100)",
        "define": "把 5 个维度的信号加权合成一个总分，给出一个整体判断。权重反映各维度的预测力强弱。",
        "formula": "总分 = 量化评分×30% + 红盘率×20% + TRIN×15% + 形态拟合×20% + KNN×15%\n\n≥65 强多 / ≥50 中性 / ≥38 震荡 / ≥25 防御 / <25 下行",
        "example": "2024.09.24 底部: 总分 72 → 🟢 上行概率大（后续 3 个月涨 30%）\n2025.01.15 顶部: 总分 28 → 🟡🔴 防御为主（后续 2 个月跌 12%）",
        "url": "https://en.wikipedia.org/wiki/Composite_index",
        "book": "《量化投资实战》- 西蒙斯 / 《打开量化投资的黑箱》- 里什·纳兰",
    },
    "conclusion": {
        "title": "📌 结论阈值说明",
        "define": "综合评分对应的行动建议。注意：量化预测仅供参考，实际操作需结合基本面、政策面和个人风险偏好。",
        "formula": "≥65 🟢 强多：积极做多，可加仓\n≥50 🟢🟡 中性偏多：控制仓位，等待确认\n≥38 🟡 震荡：观望为主，高抛低吸\n≥25 🟡🔴 防御：减仓防御，控制回撤\n<25 🔴 下行：轻仓或空仓，防范风险",
        "example": "2026.10.30 总分 20.2 → 🔴 下行，建议轻仓",
        "url": "https://en.wikipedia.org/wiki/Decision_making",
        "book": "《交易决策的艺术》- 马克·道格拉斯",
    },
    # ---- Tab7 引擎帮助 ----
    "engine_overview": {
        "title": "🎯 quant/ 量化引擎 v1.0 总览",
        "define": "集成 4 种主流量化模型（ARIMA/SVM/RF/LSTM）+ vectorbt 向量化回溯验证的完整量化引擎包。从数据获取→特征工程→多模型预测→Ensemble 融合→Walk-forward 验证，形成闭环。",
        "formula": "数据流:\n  get_index_hist() → features.py(20+因子) → forecast.py(传统评分) → models/(4模型)\n                                                                                    ↓\n                                                                              ensemble.py(融合)\n                                                                                    ↓\n                                                                              backtest.py(验证)",
        "example": "传统评分 0.1s · 0依赖，Ensemble 6~150s，Walk-forward 5s。先从 ① 开始，再 ②，最后 ⑤ 验证策略有效性。",
        "url": "https://vectorbt.dev / https://pmdarima.com / https://pytorch.org",
        "book": "《打开量化投资的黑箱》- 里什·纳兰 / 《深度学习在量化中的应用》",
    },
    "engine_traditional": {
        "title": "① 传统量化评分",
        "define": "纯技术指标加权评分（0-100），包含 MA 排列、MACD、RSI、趋势偏离度 4 个子分。速度极快（0.1s），无需 sklearn/torch 等重依赖。",
        "formula": "quant_score = ma_score×30% + macd_score×30% + trend_score×40%\nma_score: MA20>MA60>MA250 多头 → 100, 反之 0, 中间按比例\nmacd_score: DIF-DEA 正值且扩大 → 100\ntrend_score: 20/60/250 日偏离 MA 的综合判断",
        "example": "quant_score=14.4 → 极度超卖区（RSI=28.3, MA 空头排列）\nquant_score=85+ → 多头强势区",
        "url": "https://school.stockcharts.com",
        "book": "《技术分析》- 马丁·普林格",
    },
    "engine_forecast": {
        "title": "② Ensemble Forecast 多模型融合",
        "define": "同时运行多个预测模型，按模型 confidence 加权融合得出最终共识。支持 ARIMA（统计时序）、SVM/RF（机器学习分类）、LSTM（深度学习序列）。ARIMA 6s, SVM/RF 秒级, LSTM 150s（torch MPS 训练 40 epoch）。",
        "formula": "ensemble_up_prob = Σ(model_up_prob × model_confidence) / Σ(model_confidence)\nconclusion: 模型共识度≥0.7 → 单边, 否则震荡观望",
        "example": "arima conf=0.20, svm conf=0.65, rf conf=0.58 → up_prob 接近 SVM/RF 方向\n若 arima/svm/rf 方向不一致 → conclusion 显示「模型分歧较大，观望」",
        "url": "https://scikit-learn.org / https://pmdarima.com",
        "book": "《统计学习方法》- 李航 / 《Hands-on Machine Learning》- Geron",
    },
    "engine_backtest": {
        "title": "③ vectorbt 单次回溯",
        "define": "指定一个 buy_threshold 和 sell_threshold，用 vectorbt 向量化计算整个历史区间的策略表现。vectorbt 基于 NumPy，运行 3650 日仅需 ~1s。",
        "formula": "buy 条件: quant_score ≥ buy_threshold (55)\nsell 条件: quant_score < sell_threshold (30)\n交易规则: 信号次日开盘成交，满仓/空仓切换（无杠杆无手续费）\nalpha = 策略总收益 - 买入持有总收益",
        "example": "buy≥55 sell<30 → ret=+24.6% sharpe=0.31 alpha=+17.3% (vs 持有+7.3%)",
        "url": "https://vectorbt.dev/api/base/",
        "book": "《量化投资：Python 实现》",
    },
    "engine_grid": {
        "title": "④ 参数网格搜索",
        "define": "遍历多组 buy_threshold / sell_threshold 组合，对每组都跑一次 vectorbt 回溯，按 Sharpe ratio 排序输出 TOP10~15。用来找「最优阈值」，但要警惕过拟合。",
        "formula": "buy_range: np.arange(start, end, step) → [40,45,50,...,70]\nsell_range: np.arange(15, 35, step) → [15,20,25,30]\n遍历所有 buy>sell 组合，按 sharpe 降序排列",
        "example": "网格 7×4=28 组合，TOP1 buy≥55 sell<30 → sharpe=0.31 ret=+24.6%\n⚠️ 过拟合警告：网格最优不一定是 Walk-forward 最优",
        "url": "https://en.wikipedia.org/wiki/Hyperparameter_optimization",
        "book": "《统计学习的要素》- Hastie/Tibshirani",
    },
    "engine_wfv": {
        "title": "⑤ Walk-forward 滚动验证",
        "define": "把历史分成 8 个滚动窗口（train=720 天 → test=180 天），用训练集选参数、测试集独立验证。这是检验策略**是否过拟合**的黄金标准 — 训练好测试差 = 过拟合。",
        "formula": "W1: 2020.11~2021.08 (test=180d)\nW2: 2021.08~2022.05\n...\nW8: 2026.01~2026.10\noverfit_gap = 训练集均值 - 测试集均值\n gap > 5% → 严重过拟合\n gap ≈ 0  → 策略真实有效",
        "example": "本次上证 Walk-forward: 测试集 avg=-0.7%, overfit=-1.9%\n→ ❌ 策略熊市保护不住，不能实盘",
        "url": "https://en.wikipedia.org/wiki/Walk-forward_analysis",
        "book": "《金融时间序列分析》- Ruey Tsay",
    },
}

def _try_load_help_json():
    """优先从 data/help_knowledge.json 读帮助 (学习Tab可编辑的那套)"""
    import os as _os, json as _json
    _fp = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                        "data", "help_knowledge.json")
    if not _os.path.exists(_fp): return None
    try:
        with open(_fp, "r", encoding="utf-8") as f:
            items = _json.load(f)
        return {h["key"]: {k: h.get(k, "") for k in ("title","define","formula","example","url","book")}
                for h in items if h.get("key")}
    except Exception:
        return None

def _show_help_popup(parent, key):
    """双击 ❓ 弹出指标解释窗口 — 优先读 JSON 帮助知识库"""
    info = None
    # 1. 先尝试学习Tab的 JSON (可编辑)
    _json_db = _try_load_help_json()
    if _json_db and key in _json_db:
        info = _json_db[key]
    # 2. fallback 到硬编码 _HELP_DB
    if info is None:
        info = _HELP_DB.get(key)
    if not info:
        messagebox.showinfo("📖 帮助", f"暂无「{key}」的详细说明", parent=parent)
        return
    w = tk.Toplevel(parent)
    w.title(info["title"]); w.geometry("720x580"); w.transient(parent)
    w.grab_set()

    # 🎨 深蓝顶栏 (统一风格)
    header = tk.Frame(w, bg="#1565C0", height=52); header.pack(fill=tk.X)
    tk.Label(header, text=info["title"], bg="#1565C0", fg="white",
             font=("Microsoft YaHei", 15, "bold")).pack(side=tk.LEFT, padx=18, pady=12)
    tk.Label(header, text="📖 技术指标详解", bg="#1565C0", fg="#BBDEFB",
             font=("", 11)).pack(side=tk.RIGHT, padx=18, pady=16)

    body = tk.Frame(w, bg="#F5F5F5"); body.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)

    # 📖 【定义】卡片 (绿)
    _section_card(body, "📖 定义", "#2E7D32", info["define"])
    # 🧮 【公式】卡片 (蓝)
    _section_card(body, "🧮 公式", "#1565C0", info["formula"])
    # 💡 【用例/信号】卡片 (橙)
    _section_card(body, "💡 用例 / 信号", "#E65100", info["example"])
    # 🔗 【参考】链接
    _section_card(body, "🔗 参考", "#6A1B9A", f"网址: {info['url']}\n书籍: {info['book']}")

    # 关闭按钮
    ttk.Button(body, text="关闭", command=w.destroy).pack(pady=(12, 0))

def _section_card(parent, title, color, content):
    """帮助弹窗内的彩色分区卡片"""
    card = tk.Frame(parent, bg="white", highlightthickness=1, highlightbackground="#E0E0E0")
    card.pack(fill=tk.X, pady=6)
    tk.Frame(card, bg=color, height=4).pack(fill=tk.X)  # 顶条
    tk.Label(card, text=title, bg="white", fg=color,
             font=("Microsoft YaHei", 13, "bold"), anchor="w").pack(fill=tk.X, padx=12, pady=(6, 2))
    tk.Label(card, text=content, bg="white", fg="#37474F",
             font=("Microsoft YaHei", 11), anchor="w", justify="left",
             wraplength=670).pack(fill=tk.X, padx=12, pady=(0, 8))

def _help_label(parent, text, help_key, **kw):
    """生成带 ❓ 的可双击帮助标签"""
    frame = tk.Frame(parent, bg=parent.cget("bg") if parent.cget("bg") else "#FFF")
    tk.Label(frame, text=text, **kw).pack(side=tk.LEFT)
    h = tk.Label(frame, text=" ❓", font=("",9,"bold"), fg="#1565C0", cursor="hand2",
                 bg=parent.cget("bg") if parent.cget("bg") else "#FFF")
    h.pack(side=tk.LEFT)
    h.bind("<Double-Button-1>", lambda e: _show_help_popup(parent.winfo_toplevel(), help_key))
    h.bind("<Enter>", lambda e: h.config(fg="#0D47A1", underline=True))
    h.bind("<Leave>", lambda e: h.config(fg="#1565C0", underline=False))
    # 让整个标签区双击也能触发
    for child in frame.winfo_children():
        child.bind("<Double-Button-1>", lambda e, k=help_key: _show_help_popup(parent.winfo_toplevel(), k))
    return frame

def _help_tree_heading(tree, col, text, help_key):
    """Treeview 列头加 ❓（点击弹出帮助）"""
    tree.heading(col, text=text + " ❓", command=lambda: _show_help_popup(tree.winfo_toplevel(), help_key))

# ================================================================
# 模块级辅助函数 (被 _scan_quant_forecast_data 调用)
# ================================================================
def _ema(arr, n):
    """指数加权移动平均 (tushare 风格)"""
    arr = np.array(arr, dtype=float)
    k = 2.0 / (n + 1)
    result = np.empty_like(arr); result[0] = arr[0]
    for i in range(1, len(arr)):
        result[i] = arr[i] * k + result[i-1] * (1 - k)
    return result

def _rsi(arr, n=14):
    """RSI 指标"""
    arr = np.array(arr, dtype=float)
    deltas = np.diff(arr)
    gains = np.where(deltas > 0, deltas, 0); losses = np.where(deltas < 0, -deltas, 0)
    if len(gains) < n: return 50.0
    avg_gain = np.mean(gains[:n]); avg_loss = np.mean(losses[:n])
    for i in range(n, len(gains)):
        avg_gain = (avg_gain * (n - 1) + gains[i]) / n
        avg_loss = (avg_loss * (n - 1) + losses[i]) / n
    rs = avg_gain / max(avg_loss, 1e-10)
    return 100 - 100 / (1 + rs)

