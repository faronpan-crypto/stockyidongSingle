"""一键流水线"""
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
from utils.config import *  # 路径/配置/Token
from data.snapshot import *  # get_news_stocks_* 函数

import os
import time
import threading
import traceback
import hashlib
from urllib.parse import urljoin

class PipelineMixin:
    """一键流水线"""

    def one_click_pipeline(self):
        """依次执行爬取、分析和资讯入库"""
        if self.pipeline_lock.locked():
            messagebox.showwarning("警告", "一键操作正在执行,请稍后再试")
            return
        if not self.pipeline_lock.acquire(blocking=False):
            messagebox.showwarning("警告", "一键操作正在执行,请稍后再试")
            return
        def pipeline_thread():
            try:
                result_widget = self.get_active_result_widget()
                if result_widget:
                    result_widget.insert(tk.END, "\n🚀 开始一键操作...\n")
                    result_widget.see(tk.END)
                # 0) 新增:模拟点击"爬取韭研 / 爬取淘股吧",等待Excel生成 -> 上传到文本控制富媒体 -> 各自保存到资讯DB
                try:
                    import glob
                    import os
                    import time
                    start_ts = time.time()
                    def log(msg):
                        if result_widget and hasattr(self, "root") and self.root.winfo_exists():
                            self.root.after(0, lambda m=msg: result_widget.insert(tk.END, m + "\n"))
                            self.root.after(0, lambda: result_widget.see(tk.END))
                    def run_on_ui_thread(fn, *args, timeout=120, **kwargs):
                        done = threading.Event()
                        box = {"res": None, "err": None}
                        def _wrap():
                            try:
                                box["res"] = fn(*args, **kwargs)
                            except Exception as e:
                                box["err"] = e
                            finally:
                                done.set()
                        self.root.after(0, _wrap)
                        done.wait(timeout=timeout)
                        if box["err"] is not None:
                            raise box["err"]
                        return box["res"]
                    def _latest_excel_if_any(pattern, since_ts):
                        """
                        在多个目录中返回最近一个匹配文件。
                        逻辑:
                          1) 先尝试找 mtime >= since_ts 的最新文件
                          2) 如果没有这样的文件,但目录中有旧文件,则退而求其次返回"当前最新的那个"
                        这样既兼顾"本次新生成"的 Excel,也不会因为爬虫没成功就完全找不到历史最新文件。
                        """
                        try:
                            scan_dirs = []
                            # 1) 爬虫默认输出目录
                            if 'D_EXPORT_DIR' in globals() and D_EXPORT_DIR:
                                scan_dirs.append(D_EXPORT_DIR)
                            # 2) 程序导出目录(若用户改过)
                            if hasattr(self, "export_dir") and self.export_dir:
                                scan_dirs.append(self.export_dir)
                            # 3) 最近选择/保存过的Excel所在目录(配置文件)
                            try:
                                recent_files = self._get_recent_excel_files(max_count=20)
                                for fi in (recent_files or []):
                                    p = fi.get("path", "")
                                    if p and os.path.exists(p):
                                        d = os.path.dirname(os.path.abspath(p))
                                        if d:
                                            scan_dirs.append(d)
                            except Exception:
                                pass
                            # 去重 + 过滤存在目录
                            uniq_dirs = []
                            seen = set()
                            for d in scan_dirs:
                                try:
                                    dd = os.path.abspath(d)
                                except Exception:
                                    continue
                                if dd in seen:
                                    continue
                                seen.add(dd)
                                if os.path.isdir(dd):
                                    uniq_dirs.append(dd)
                            candidates = []
                            for d in uniq_dirs:
                                try:
                                    candidates.extend(glob.glob(os.path.join(d, pattern)))
                                except Exception:
                                    continue
                            candidates = [f for f in candidates if os.path.exists(f)]
                            if not candidates:
                                return None
                            # 1) 优先:本次开始后生成的文件
                            fresh = [
                                f for f in candidates
                                if os.path.getmtime(f) >= since_ts - 1
                            ]
                            fresh = sorted(fresh, key=os.path.getmtime, reverse=True)
                            if fresh:
                                return fresh[0]
                            # 2) 兜底:没有新文件时,使用当前目录中"最新的一个"作为最近Excel
                            candidates = sorted(candidates, key=os.path.getmtime, reverse=True)
                            return candidates[0] if candidates else None
                        except Exception:
                            return None
                    log("🧲 步骤0:模拟点击爬取韭研按钮...")
                    run_on_ui_thread(self.run_crawler_script, "jiuyan", timeout=10)
                    log("🧲 步骤0:模拟点击爬取淘股吧按钮...")
                    run_on_ui_thread(self.run_crawler_script, "taoguba", timeout=10)
                    # 等待Excel:任何一个生成就立刻上传+入库;不再强制等两份都齐(避免"生成了但后续不执行")
                    processed = set()
                    first_found_at = None
                    total_timeout = 320  # 秒,总超时
                    grace_after_first = 12  # 首个文件出现后,再给另一个文件的宽限秒数
                    deadline = time.time() + total_timeout
                    last_tick = 0
                    def process_excel(fp):
                        """解析Excel->写入富媒体->保存资讯DB(不依赖UI切换)"""
                        log(f"📥 解析并上传Excel到富媒体:{os.path.basename(fp)}")
                        text_content = ""
                        # 优先:xlsx 用 openpyxl 读取(更稳,不依赖 pandas 引擎)
                        try:
                            if str(fp).lower().endswith(".xlsx"):
                                from openpyxl import load_workbook
                                wb = load_workbook(fp, data_only=True)
                                ws = wb.active
                                lines = []
                                for row in ws.iter_rows(values_only=True):
                                    vals = []
                                    for v in row:
                                        if v is None:
                                            vals.append("")
                                        else:
                                            vals.append(str(v))
                                    # 去掉末尾空列
                                    while vals and vals[-1] == "":
                                        vals.pop()
                                    if any(x != "" for x in vals):
                                        lines.append("\t".join(vals))
                                text_content = "\n".join(lines).strip()
                        except Exception as e_openpyxl:
                            text_content = ""
                            log(f"⚠️ openpyxl读取失败,回退pandas:{e_openpyxl}")
                        # 回退:pandas(支持多sheet/以及xls)
                        if not text_content:
                            try:
                                import pandas as pd
                                df = pd.read_excel(fp)
                                text_content = df.to_string(index=False).strip()
                            except Exception as e_read:
                                log(f"⚠️ pandas读取Excel失败,跳过:{e_read}")
                                return
                        tab_title = f"Excel_{os.path.basename(fp)}"
                        def _create_tab_ui():
                            try:
                                if hasattr(self, "crawler_control_notebook"):
                                    try:
                                        self.crawler_control_notebook.select(1)
                                    except Exception:
                                        pass
                                tab_id_local = self.create_text_tab(tab_title)
                                if tab_id_local in self.text_widgets:
                                    tw = self.text_widgets[tab_id_local]["widget"]
                                    tw.delete("1.0", tk.END)
                                    tw.insert(tk.END, f"\n{'='*80}\n")
                                    tw.insert(tk.END, f"文件: {os.path.basename(fp)}\n")
                                    tw.insert(tk.END, f"{'='*80}\n\n")
                                    tw.insert(tk.END, text_content)
                                    tw.see("1.0")
                            except Exception as e_ui:
                                try:
                                    result_widget.insert(tk.END, f"⚠️ 创建富媒体标签页失败: {e_ui}\n")
                                    result_widget.see(tk.END)
                                except Exception:
                                    pass
                        self.root.after(0, _create_tab_ui)
                        try:
                            if save_news_info_to_db(tab_title, text_content):
                                log(f"💾 已保存到资讯DB:{tab_title}")
                            else:
                                log(f"⚠️ 保存到资讯DB失败:{tab_title}")
                        except Exception as e_db:
                            log(f"⚠️ 保存到资讯DB异常:{e_db}")
                    while time.time() < deadline:
                        jiuyan_xlsx = (
                            _latest_excel_if_any("jiuyang_gongshe_*.xlsx", start_ts)
                            or _latest_excel_if_any("jiuyang_gongshe_*.xls", start_ts)
                            or _latest_excel_if_any("jiuyang_gongshe_*.xlsx", start_ts)  # 兼容历史拼写
                            or _latest_excel_if_any("jiuyang_gongshe_*.xls", start_ts)
                            or _latest_excel_if_any("jiuyang_gongshe_*.xlsx", start_ts)
                        )
                        if jiuyan_xlsx and jiuyan_xlsx not in processed:
                            processed.add(jiuyan_xlsx)
                            first_found_at = first_found_at or time.time()
                            log(f"✅ 韭研Excel已生成:{os.path.basename(jiuyan_xlsx)}")
                            process_excel(jiuyan_xlsx)
                        # 淘股吧:可能是 taoguba_*.xlsx / taoguba_*.xls / taoguba_100_posts_*.xlsx / taoguba_100_posts_*.xls
                        taoguba_xlsx = (
                            _latest_excel_if_any("taoguba_*.xlsx", start_ts)
                            or _latest_excel_if_any("taoguba_*.xls", start_ts)
                            or _latest_excel_if_any("taoguba_100_posts_*.xlsx", start_ts)
                            or _latest_excel_if_any("taoguba_100_posts_*.xls", start_ts)
                        )
                        if taoguba_xlsx and taoguba_xlsx not in processed:
                            processed.add(taoguba_xlsx)
                            first_found_at = first_found_at or time.time()
                            log(f"✅ 淘股吧Excel已生成:{os.path.basename(taoguba_xlsx)}")
                            process_excel(taoguba_xlsx)
                        # 如果两份都处理了,直接结束等待
                        if jiuyan_xlsx and taoguba_xlsx and jiuyan_xlsx in processed and taoguba_xlsx in processed:
                            break
                        # 如果已经处理到至少一份,宽限一会儿就继续后续动作(不无限等第二份)
                        if first_found_at and time.time() - first_found_at >= grace_after_first:
                            break
                        now = time.time()
                        if now - last_tick >= 10:
                            left = int(deadline - now)
                            log(f"⏳ 等待Excel生成中...(剩余约{left}s)")
                            last_tick = now
                        time.sleep(1.5)
                    if not processed:
                        log("i️ 未找到可上传的Excel文件,跳过“Excel->富媒体->资讯DB“步骤。")
                    else:
                        log("✅ Excel上传/保存步骤执行完毕(韭研/淘股吧,先到先处理)。")
                except Exception as e:
                    if result_widget:
                        try:
                            result_widget.insert(tk.END, f"⚠️ 步骤0执行异常(不中断后续一键操作): {e}\n")
                            result_widget.see(tk.END)
                        except Exception:
                            pass
                self.batch_crawl_and_analyze()
                self.batch_crawl_event.wait()
                self.one_click_analyze_tabs()
                self.one_click_analyze_event.wait()
                self.one_click_save_news()
                self.one_click_news_event.wait()
                if result_widget:
                    result_widget.insert(tk.END, "✅ 一键操作完成,资讯已入库\n")
                    result_widget.see(tk.END)
                messagebox.showinfo("成功", "一键操作完成,资讯已保存到数据库")
            finally:
                self.pipeline_lock.release()
        threading.Thread(target=pipeline_thread, daemon=True).start()

    def show_one_click_thinking(self):
        """打开一键思考界面"""
        try:
            win = self._safe_toplevel(self.root)
            win.title("🧠 一键咨询工作台 | AI 分析 + 股票池 + 实时图表")
            win.geometry("1800x900")
            win.transient(self.root)
            win.resizable(True, True)
            win._is_minimized = False
            win._original_geometry = "1800x900"
            # 3 栏布局: 左(分析) | 中(股票池) | 右(图表+报告)
            win.columnconfigure(0, weight=1, uniform="col")
            win.columnconfigure(1, weight=1, uniform="col")
            win.columnconfigure(2, weight=2, uniform="col")
            win.rowconfigure(1, weight=1)

            # 头部说明
            header = ttk.Label(win,
                text="🧠 一键咨询工作台: 选维度 → AI 自动拉实时数据 → 股票池 → 点击看 K线/一目均衡/引擎/基本面",
                anchor="center", font=("Microsoft YaHei", 12, "bold"), foreground="#1565C0")
            header.grid(row=0, column=0, columnspan=3, sticky="ew", padx=12, pady=6)

            # ── 左栏: 分析条件维度 ──
            left_frame = ttk.LabelFrame(win, text="📝 分析条件维度", padding=8)
            left_frame.grid(row=1, column=0, sticky="nsew", padx=(10, 4), pady=4)
            left_frame.columnconfigure(0, weight=1)
            left_frame.rowconfigure(0, weight=1)
            condition_text = scrolledtext.ScrolledText(left_frame, wrap=tk.WORD, height=12,
                                                       font=("Microsoft YaHei", 10))
            condition_text.grid(row=0, column=0, sticky="nsew")

            # ── 🆕 中栏: Notebook 6 Tab + 进度条 ──
            mid_frame = ttk.Frame(win)
            mid_frame.grid(row=1, column=1, sticky="nsew", padx=4, pady=4)
            mid_frame.columnconfigure(0, weight=1)
            mid_frame.rowconfigure(2, weight=1)

            # 进度条 + 状态栏 (放在中栏顶部)
            prog_frame = ttk.Frame(mid_frame)
            prog_frame.grid(row=0, column=0, sticky="ew", pady=(0, 2))
            prog_frame.columnconfigure(0, weight=1)
            progress_bar = ttk.Progressbar(prog_frame, mode="determinate", maximum=100)
            progress_bar.grid(row=0, column=0, sticky="ew")
            progress_pct_label = ttk.Label(prog_frame, text="0%", width=5, anchor="center")
            progress_pct_label.grid(row=0, column=1, padx=(3, 0))
            status_label = ttk.Label(mid_frame, text="⏳ 等待选择维度并点击「🔄 AI分析」...",
                                     font=("Microsoft YaHei", 9), foreground="#1565C0")
            status_label.grid(row=1, column=0, sticky="ew", pady=(0, 3))

            # ── 中栏 Notebook: 6 Tab ──
            mid_nb = ttk.Notebook(mid_frame)
            mid_nb.grid(row=2, column=0, sticky="nsew")

            # Tab 1: 🧠 AI 推荐池 (原来的, 重命名)
            tab_ai_stock = ttk.Frame(mid_nb); mid_nb.add(tab_ai_stock, text="🧠 AI推荐")
            # Tab 2: 👤 持仓股
            tab_hold = ttk.Frame(mid_nb); mid_nb.add(tab_hold, text="👤 持仓")
            # Tab 3: 🦅 龙头股 (涨停 + 热门板块)
            tab_long = ttk.Frame(mid_nb); mid_nb.add(tab_long, text="🦅 龙头")
            # Tab 4: 📰 资讯热股
            tab_info = ttk.Frame(mid_nb); mid_nb.add(tab_info, text="📰 资讯")
            # Tab 5: 📯 淘股吧
            tab_taoguba = ttk.Frame(mid_nb); mid_nb.add(tab_taoguba, text="📯 淘股吧")
            # Tab 6: 🧭 韭研公社
            tab_jiuyan = ttk.Frame(mid_nb); mid_nb.add(tab_jiuyan, text="🧭 韭研")

            # ── 创建一个通用 Treeview 的辅助函数 ──
            _all_treeviews = []  # 收集所有 tv, 方便统一清空/遍历

            def _make_tv(parent, cols_def, h=14):
                """创建 Treeview + Scrollbar, 返回 (tv, frame)"""
                frm = ttk.Frame(parent)
                frm.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
                cols = [c for c, _ in cols_def]
                tv = ttk.Treeview(frm, columns=cols, show="headings", height=h)
                for c, w in cols_def:
                    tv.heading(c, text=c)
                    tv.column(c, width=w, anchor="center", stretch=False)
                vsb = ttk.Scrollbar(frm, orient="vertical", command=tv.yview)
                tv.configure(yscrollcommand=vsb.set)
                tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                vsb.pack(side=tk.RIGHT, fill=tk.Y)
                tv.tag_configure("up", foreground="#C62828")
                tv.tag_configure("dn", foreground="#2E7D32")
                tv.tag_configure("src", foreground="#1565C0")
                _all_treeviews.append(tv)
                return tv

            # ── 各 Tab Treeview ──
            tv_ai = _make_tv(tab_ai_stock, [("代码", 80), ("名称", 110), ("涨跌幅", 70), ("来源", 100), ("备注", 140)])
            tv_hold = _make_tv(tab_hold, [("代码", 90), ("名称", 130), ("来源", 100)])
            tv_long = _make_tv(tab_long, [("代码", 80), ("名称", 110), ("涨跌%", 70), ("板块", 110), ("来源", 80)])
            tv_info = _make_tv(tab_info, [("代码", 80), ("名称", 110), ("热度", 80), ("来源", 120)])
            tv_tg = _make_tv(tab_taoguba, [("代码", 80), ("名称", 110), ("现价", 65), ("涨跌%", 65), ("提及", 60), ("来源", 90)])
            tv_jy = _make_tv(tab_jiuyan, [("代码", 80), ("名称", 110), ("现价", 65), ("涨跌%", 65), ("提及", 60), ("来源", 90)])

            # AI Tab 专用 (原来的变量名兼容)
            stock_tree = tv_ai

            # ── 底部按钮行 (中栏) ──
            mid_btn_frame = ttk.Frame(mid_frame)
            mid_btn_frame.grid(row=3, column=0, sticky="ew", pady=(4, 0))
            ttk.Button(mid_btn_frame, text="🔄 AI分析", width=12,
                       command=lambda: run_ai_analysis()).pack(side=tk.LEFT, padx=2)
            ttk.Button(mid_btn_frame, text="📥 刷新所有Tab", width=12,
                       command=lambda: _refresh_all_tabs()).pack(side=tk.LEFT, padx=2)
            ttk.Button(mid_btn_frame, text="🗑️ 清空AI推荐", width=12,
                       command=lambda: tv_ai.delete(*tv_ai.get_children())).pack(side=tk.LEFT, padx=2)

            # ── 🆕 右栏: Notebook (5 Tab: K线 / 一目均衡 / 引擎 / 基本面 / AI报告) ──
            right_frame = ttk.Frame(win)
            right_frame.grid(row=1, column=2, sticky="nsew", padx=(4, 10), pady=4)
            right_frame.columnconfigure(0, weight=1)
            right_frame.rowconfigure(0, weight=1)

            notebook = ttk.Notebook(right_frame)
            notebook.grid(row=0, column=0, sticky="nsew")

            # Tab 1: 📊 K线图
            tab_kline = ttk.Frame(notebook)
            notebook.add(tab_kline, text="📊 K线图")

            # Tab 2: 📈 一目均衡
            tab_ichi = ttk.Frame(notebook)
            notebook.add(tab_ichi, text="📈 一目均衡")

            # Tab 3: 🧠 分析引擎
            tab_engine = ttk.Frame(notebook)
            notebook.add(tab_engine, text="🧠 分析引擎")

            # Tab 4: 💼 基本面
            tab_fund = ttk.Frame(notebook)
            notebook.add(tab_fund, text="💼 基本面")

            # Tab 5: 📝 AI 报告
            tab_ai = ttk.Frame(notebook)
            notebook.add(tab_ai, text="📝 AI 报告")

            # ── Tab 5: AI 报告 (ScrolledText) ──
            tab_ai.columnconfigure(0, weight=1)
            tab_ai.rowconfigure(0, weight=1)
            result_text = scrolledtext.ScrolledText(tab_ai, wrap=tk.WORD,
                                                     font=("Microsoft YaHei", 11))
            self._enable_clickable_links(result_text)
            result_text.grid(row=0, column=0, sticky="nsew")

            # ── Tab 3: 分析引擎 ──
            tab_engine.columnconfigure(0, weight=1)
            tab_engine.rowconfigure(1, weight=1)
            eng_top = ttk.Frame(tab_engine)
            eng_top.grid(row=0, column=0, sticky="ew", padx=6, pady=4)
            eng_btn_var = tk.StringVar(value="🧠 点击股票后自动运行")
            ttk.Label(eng_top, textvariable=eng_btn_var,
                      font=("Microsoft YaHei", 10), foreground="#1565C0").pack(side=tk.LEFT)
            eng_text = scrolledtext.ScrolledText(tab_engine, wrap=tk.WORD,
                                                   font=("Microsoft YaHei", 10))
            eng_text.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
            eng_text.tag_configure("title", font=("Microsoft YaHei", 11, "bold"), foreground="#1565C0")
            eng_text.tag_configure("section", font=("Microsoft YaHei", 10, "bold"), foreground="#2E7D32")
            eng_text.insert("1.0", "⏳ 请先在左侧股票池点击一只股票, 系统会自动运行分析引擎...\n")

            # ── Tab 4: 基本面 ──
            tab_fund.columnconfigure(0, weight=1)
            tab_fund.rowconfigure(1, weight=1)
            fund_top = ttk.Frame(tab_fund)
            fund_top.grid(row=0, column=0, sticky="ew", padx=6, pady=4)
            fund_var = tk.StringVar(value="💼 等待股票选择...")
            ttk.Label(fund_top, textvariable=fund_var,
                      font=("Microsoft YaHei", 10), foreground="#2E7D32").pack(side=tk.LEFT)
            fund_text = scrolledtext.ScrolledText(tab_fund, wrap=tk.WORD,
                                                   font=("Microsoft YaHei", 10))
            fund_text.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
            fund_text.tag_configure("title", font=("Microsoft YaHei", 11, "bold"), foreground="#1565C0")
            fund_text.tag_configure("metric", font=("Microsoft YaHei", 10, "bold"), foreground="#2E7D32")
            fund_text.tag_configure("warn", font=("Microsoft YaHei", 10, "bold"), foreground="#C62828")
            fund_text.insert("1.0", "⏳ 请先在左侧股票池点击一只股票...\n")

            # ── Tab 1 & Tab 2: K线图容器 (先放占位, 点击股票后填充) ──
            kline_placeholder = ttk.Label(tab_kline, text="⏳ 请先在左侧股票池点击一只股票\n将自动拉取日线并绘制 K线图",
                                            font=("Microsoft YaHei", 14), foreground="#90A4AE")
            kline_placeholder.pack(expand=True)
            ichi_placeholder = ttk.Label(tab_ichi, text="⏳ 请先在左侧股票池点击一只股票\n将自动绘制一目均衡表",
                                           font=("Microsoft YaHei", 14), foreground="#90A4AE")
            ichi_placeholder.pack(expand=True)

            # ── 底部: 分析维度 Checkbutton (保持不变, columnspan=3) ──
            control_frame = ttk.LabelFrame(win, text="分析维度选择", padding=10)
            control_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 8))
            # 定义所有分析维度选项
            all_dimensions = {
                "咨询分析": {
                    "麦肯锡 7S": "战略、结构、系统、风格、人员、技能、价值观",
                    "波士顿矩阵": "明星、现金牛、问号、瘦狗产品分类",
                    "埃森哲价值地图": "价值创造和价值获取路径",
                    "波特五力": "竞争环境分析:供应商、买方、替代品、潜在进入者、同业竞争",
                    "PESTEL": "政治、经济、社会、技术、环境、法律分析",
                    "SWOT": "优势、劣势、机会、威胁分析",
                    "安索夫矩阵": "市场-产品增长策略",
                    "GE 九宫格": "行业吸引力与竞争地位评估",
                    "3C 模型": "公司、客户、竞争对手分析",
                    "价值链分析": "企业内部价值创造活动分析",
                    "综合推断 (咨询)": "整合多个咨询框架的综合分析",
                    "平衡计分卡": "财务、客户、内部流程、学习成长四个维度",
                    "OKR 对齐": "目标与关键结果对齐分析"
                },
                "投资": {
                    "股票": "股票投资分析,包括个股选择、行业分析、技术面、基本面等",
                    "房地产": "房地产投资分析,包括住宅、商业地产、REITs等投资机会",
                    "债券": "债券投资分析,包括国债、企业债、可转债等固定收益产品",
                    "数字货币": "数字货币投资分析,包括比特币、以太坊等加密货币",
                    "基金": "基金投资分析,包括股票基金、债券基金、混合基金、ETF等",
                    "期货": "期货投资分析,包括商品期货、金融期货等衍生品",
                    "外汇": "外汇投资分析,包括主要货币对、汇率走势等",
                    "黄金": "黄金投资分析,包括实物黄金、黄金ETF、黄金期货等",
                    "大宗商品": "大宗商品投资分析,包括原油、铜、农产品等",
                    "另类投资": "另类投资分析,包括私募股权、对冲基金、艺术品等"
                },
                "系统": {
                    "价值投资": "本杰明·格雷厄姆和沃伦·巴菲特的价值投资体系",
                    "海龟交易法则": "理查德·丹尼斯的海龟交易系统,基于趋势跟踪、仓位管理",
                    "量化投资": "基于数学模型和算法的量化投资策略",
                    "技术分析": "基于价格和成交量图表的技术分析方法",
                    "基本面分析": "基于公司财务数据、行业状况、宏观经济的基本面分析",
                    "成长投资": "菲利普·费雪的成长投资策略,关注高成长性公司",
                    "动量投资": "基于价格动量和相对强度的动量投资策略",
                    "均值回归": "基于价格偏离均值的均值回归投资策略",
                    "因子投资": "基于多因子模型的因子投资策略",
                    "资产配置": "现代投资组合理论,包括马科维茨模型、风险平价等"
                },
                "赌博": {
                    "凯利公式": "计算最优投注比例,基于胜率和赔率",
                    "概率计算": "计算各种概率场景,包括胜率、赔率、期望值等",
                    "风险收益比": "计算风险收益比,评估投资机会的风险调整后收益",
                    "仓位管理": "基于概率和风险的资金管理策略",
                    "期望值分析": "计算投资的期望值,评估长期收益预期",
                    "最大回撤": "分析最大回撤风险,评估资金管理的安全性",
                    "夏普比率": "计算风险调整后的收益指标,评估投资效率",
                    "蒙特卡洛模拟": "使用蒙特卡洛方法模拟投资结果,评估概率分布",
                    "VaR风险值": "计算在险价值,评估投资组合的风险敞口",
                    "压力测试": "进行压力测试,评估极端情况下的投资表现"
                },
                "安全": {
                    "同花顺情绪指数": "分析同花顺情绪指数883404的日K、60分钟周期、15分钟周期的情绪判断,以及情绪指数相关的重要指标和分析",
                    "信用风险": "评估交易对手的信用风险,包括公司财务状况、债务水平",
                    "市场风险": "评估市场波动带来的风险,包括系统性风险、黑天鹅事件",
                    "流动性风险": "评估资产变现的难易程度,包括交易量、买卖价差",
                    "操作风险": "评估操作失误带来的风险,包括下单错误、系统故障",
                    "政策风险": "评估政策变化带来的风险,包括监管政策、税收政策",
                    "汇率风险": "评估汇率波动带来的风险,包括外汇敞口、汇率对冲",
                    "集中度风险": "评估投资过于集中带来的风险",
                    "杠杆风险": "评估使用杠杆带来的风险,包括融资融券、期货杠杆",
                    "估值风险": "评估资产估值过高带来的风险,包括PE/PB过高、泡沫风险"
                },
                "流动性": {
                    "市场流动性": "评估标的物的市场流动性,包括成交量、换手率、买卖盘深度",
                    "跌停板检查": "检查是否处于跌停板状态,跌停板无法买入,缺乏流动性",
                    "涨停板检查": "检查是否处于涨停板状态,涨停板难以买入,流动性受限",
                    "停牌检查": "检查是否处于停牌状态,停牌期间无法交易,无流动性",
                    "ST股票检查": "检查是否为ST股票,ST股票交易受限,流动性较差",
                    "成交量分析": "分析成交量变化,评估市场参与度和流动性状况",
                    "买卖价差": "分析买卖价差,评估交易成本和流动性质量",
                    "大宗交易": "分析大宗交易情况,评估机构参与度和市场深度",
                    "限售解禁": "分析限售股解禁情况,评估潜在抛压和流动性冲击",
                    "不当投资检查": "检查不当投资情况,如跌停板、停牌、ST等流动性陷阱"
                },
                "利润": {
                    "趋势分析": "分析价格趋势,包括月线MACD双金叉、60分钟短线非死叉、15分钟多头排列",
                    "月线MACD双金叉": "月线级别MACD双金叉,确认长期上涨趋势",
                    "60分钟非死叉": "60分钟级别MACD未死叉,确认中期上涨趋势",
                    "15分钟多头排列": "15分钟级别均线多头排列,确认短期上涨趋势",
                    "技术指标": "综合分析各种技术指标,包括MACD、KDJ、RSI、BOLL等",
                    "量价关系": "分析成交量与价格的关系,确认上涨的有效性",
                    "支撑阻力": "分析关键支撑位和阻力位,确定买入和卖出时机",
                    "形态识别": "识别K线形态,包括头肩底、双底、三角形等反转或持续形态",
                    "资金流向": "分析主力资金流向,确认资金是否流入",
                    "盈利预期": "评估盈利预期,包括目标价位、止损价位、风险收益比"
                },

                # ═══════════════════════════════════════════════════════
                # 🆕【8 类实时数据维度 — 可从程序/外部接口自动拉数据】
                # ═══════════════════════════════════════════════════════

                "📡大盘盘面 (实时数据)": {
                    "🆕大盘形势总览": "实时拉取上证指数/深证成指/创业板指/科创50 收盘、涨跌幅、成交额、量比、涨跌家数、涨停/跌停家数、北向资金净流入、融资余额变化。数据源: 东方财富+AKShare。",
                    "🆕盘面气候面板": "实时读取程序 🌤️气候面板 数据,包括量能气候(冰点/复苏/活跃/过热)、情绪周期阶段、赚钱效应、板块轮动速度、炸板率、昨日涨停溢价。",
                    "🆕情绪温度计": "从同花顺情绪指数+涨停+跌停+炸板率+昨日涨停溢价计算情绪温度(0-100°C)。",
                    "🆕涨跌分布": "统计全A股上涨/下跌/平盘/涨停/跌停家数,比值>2:1强势。",
                    "🆕北向资金": "实时拉取沪股通+深股通今日/近5日/近20日净流入。",
                    "🆕融资余额": "实时拉取融资余额变化,上升=乐观,下降=去杠杆。",
                    "🆕新高新低家数": "创20日新高家数vs新低家数,新高>新低=广度健康。",
                    "🆕估值水位": "上证PE/PB近5年历史分位数,>80%高估,<20%低估。"
                },

                "👁️见盘/游资 (实时数据)": {
                    "🆕游资心法信号": "读取 🦅游资心法 最新信号:龙头首阴/N字反包/弱转强/卡位战法命中。",
                    "🆕游资看盘数据": "连板高度/连板家数/炸板率/昨日涨停溢价/情绪周期/板块联动。",
                    "🆕龙头股池": "当前总龙头/板块龙头/趋势龙头,含连板天数/题材/封单金额。",
                    "🆕板块资金流向": "今日主力净流入/净流出 TOP5 板块,净额亿元。",
                    "🆕龙虎榜数据": "今日龙虎榜上榜个股,机构/游资/北向席位动向。"
                },

                "🌐财经网站首页 (实时数据)": {
                    "🆕同花顺热榜": "同花顺今日涨幅/跌幅/换手率/成交额/涨停跌停榜。",
                    "🆕雪球热门讨论": "雪球今日热帖/观点,市场情绪+热门板块。",
                    "🆕淘股吧热帖": "淘股吧今日复盘/龙头讨论,游资/职业选手观点。",
                    "🆕东方财富股吧": "东方财富股吧人气榜/热帖。",
                    "🆕韭研公社热帖": "韭研公社热门研报/行业分析,机构调研。",
                    "🆕财联社电报": "财联社电报/早报/晚报,突发财经新闻和政策。"
                },

                "🌍全球资产/宏观趋势 (实时数据)": {
                    "🆕美股三大指数": "纳指/道指/标普500最新收盘、涨跌幅,全球风险偏好。",
                    "🆕美联储议息": "最近一次FOMC会议结果、利率点阵图、鲍威尔讲话。",
                    "🆕全球经济趋势": "GDP/通胀/失业率/PMI/贸易数据,扩张/过热/收缩/衰退。",
                    "🆕地缘政治": "战争/制裁/大选/贸易战/科技博弈/气候灾害,对A股传导。",
                    "🆕大国博弈": "中美科技/贸易/半导体/AI/能源博弈进展,受影响板块。",
                    "🆕大宗商品": "原油/黄金/铜/农产品,通胀/通缩方向。",
                    "🆕汇率": "美元指数DXY/人民币/日元/欧元,贬值压力和外资流向。",
                    "🆕国债收益率": "中美10年期利差,倒挂=衰退信号,扩大=外资流出。"
                },

                "💡情绪解读 (实时数据)": {
                    "🆕情绪指标综合解读": "综合涨停/跌停/炸板率/溢价/连板/北向/融资/同花顺指数,输出情绪阶段+操作建议。",
                    "🆕冰点检测": "连续3天情绪冰点(涨停<5/跌停>20/炸板率>50),冰点修复机会。",
                    "🆕高潮检测": "连续3天高潮(涨停>50/跌停<5/炸板率<20),兑现区。",
                    "🆕情绪反转信号": "冰点后放量上涨/高潮后缩量下跌,反转成立。",
                    "🆕昨日涨停溢价": "昨日涨停今日平均溢价率,>5%强势,0-5%正常,<0%弱势。"
                },

                "🎯布鲁斯/量化宽广度 (实时数据)": {
                    "🆕Bruce宽广度": "🎯布鲁斯分析宽广度(Breadth):52周新高vs新低,>80%健康,<50%不健康。",
                    "🆕市场广度": "上涨/下跌/平盘家数比例,>60%普涨,<40%结构性行情。",
                    "🆕行业广度": "申万31行业上涨数,>25行业普涨,<10行业结构性。",
                    "🆕板块强度排名": "今日板块涨幅TOP5/BOTTOM5,资金方向。",
                    "🆕量化因子信号": "🤖量化总览:动量/价值/质量/波动因子最新多空信号。"
                },

                "⚔️当前策略推荐 (实时数据)": {
                    "🆕当前适合何种策略": "综合大盘+情绪+量价+板块,判断适合:趋势/均值回归/冰点/Martin/高抛低吸/超跌/龙头。",
                    "🆕Martin操盘适用": "趋势市适用Martin金字塔加仓,震荡市慎用,暴跌市禁用。",
                    "🆕冰点修复适用": "情绪温度<20°C 冰点后修复期,适合右侧分批低吸。",
                    "🆕仓位建议": "估值+情绪+北向+量化因子 → 0-20%观望/20-50%试探/50-80%积极/80-100%进攻。",
                    "🆕择时建议": "MACD周线/月线+MA5斜率+北向趋势 → 建仓/持仓/减仓/清仓。",
                    "🆕选股方向": "板块强度+北向净流入+龙虎榜 → 今日选股TOP3。"
                },

                "📰突发新闻 (实时数据)": {
                    "🆕财联社电报实时": "财联社最新电报滚动,今日突发财经事件/政策/公告。",
                    "🆕新闻爬虫": "🕷️爬虫阅读爬取主流财经网站头条,总结重大新闻。",
                    "🆕政策动向": "央行/财政部/证监会/国务院最新政策,市场影响。",
                    "🆕行业新闻": "AI/半导体/新能源/医药/消费 今日重大新闻。",
                    "🆕公司公告": "业绩预告/定增/回购/减持/停牌/重组,个股机会。"
                },

                "🚀创业/新经济 (实时数据)": {
                    "🆕当前经济是否适合创业": "综合当前经济周期(扩张/过热/收缩/衰退)、利率环境、融资成本、消费信心、劳动力成本、政策导向,判断当前是否适合创业,给出风险评分(1-10)。",
                    "🆕适合创业的行业": "结合当前政策风口/资本投向/技术突破/消费趋势,列出适合当下创业的行业 TOP5 (如:AI应用/半导体设计/新能源/医疗健康/银发经济/预制菜/出海电商/SaaS工具等),每个行业给出理由、竞争格局、进入壁垒。",
                    "🆕不适合创业的行业": "列出当前应该规避的行业(如:传统餐饮/线下零售/房地产教培/传统制造业等),说明为什么(利率高/消费降级/竞争红海/政策受限)。",
                    "🆕创业融资环境": "当前VC/PE融资活跃度、天使轮估值水平、银行创业贷政策、政府补贴情况、科创板/北交所IPO窗口,判断融资难易度。",
                    "🆕创业风口追踪": "最新创业融资案例TOP10/热门赛道/独角兽孵化/大厂新业务线/政策试点(如AI+制造/量子/脑机接口/合成生物/具身智能)。",
                    "🆕新消费趋势": "Z世代消费偏好/下沉市场机会/银发经济/宠物经济/情绪消费/健康消费/国潮/新品牌涌现。",
                    "🆕出海机会": "跨境电商/海外社交媒体/新兴市场(东南亚/拉美/中东)/中国供应链优势+海外本地化。",
                    "🆕创业团队能力模型": "当前最需要的创业能力组合(技术+产品+融资+BD+运营),不同赛道的核心竞争力差异。",
                    "🆕创业风险评估": "当下创业TOP5风险(现金流/融资断裂/政策变化/巨头围剿/团队分裂),给出风控清单。",
                    "🆕国内vs海外创业": "中国创业 vs 美国/欧洲/东南亚创业的优劣势对比(市场规模/竞争/融资/政策/人才/退出路径)。"
                }
            }
            # 存储所有checkbox变量
            checkbox_vars = {}
            # 创建滚动框架
            scroll_frame = ttk.Frame(control_frame)
            scroll_frame.pack(fill=tk.BOTH, expand=True)
            # 添加滚动条
            canvas = tk.Canvas(scroll_frame, height=200)
            scrollbar = ttk.Scrollbar(scroll_frame, orient="vertical", command=canvas.yview)
            scrollable_frame = ttk.Frame(canvas)
            scrollable_frame.bind(
                "<Configure>",
                lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
            )
            canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
            canvas.configure(yscrollcommand=scrollbar.set)
            # 添加鼠标滚轮支持
            def on_mousewheel(event):
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            canvas.bind("<MouseWheel>", on_mousewheel)
            scrollable_frame.bind("<MouseWheel>", on_mousewheel)
            canvas.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # ─── 🆕 股票池 + 点击联动函数 ───
            _seen_codes = set()  # 去重

            def _clear_stock_pool():
                stock_tree.delete(*stock_tree.get_children())
                _seen_codes.clear()

            def _add_to_stock_pool(code, name, chg="", source="", note="", tag="up"):
                """安全添加股票到池中 (去重)"""
                if not code or code in _seen_codes:
                    return
                _seen_codes.add(code)
                tag_use = tag
                try:
                    if chg and chg != "":
                        cv = float(str(chg).replace("%", "").replace("+", "").strip())
                        if cv > 0:
                            tag_use = "up"
                        elif cv < 0:
                            tag_use = "dn"
                except Exception:
                    pass
                stock_tree.insert("", "end", iid=code, values=(code, name, chg, source, note), tags=(tag_use,))

            def _draw_kline_in_tab(code6, name6):
                """在 tab_kline 画 K 线图 (数据拉线程 + 绘图主线程, 防 segfault)"""
                import threading as _th
                import akshare as _ak
                import numpy as _np

                for w in tab_kline.winfo_children():
                    w.destroy()
                ttk.Label(tab_kline, text=f"⏳ 正在拉取 {name6}({code6}) 日线...",
                          font=("Microsoft YaHei", 12)).pack(expand=True)

                def _work():
                    # ── 线程里只拉数据 + 计算 MA, 不碰 matplotlib ──
                    h = None
                    try:
                        h = _ak.stock_zh_a_hist(symbol=code6, period="daily",
                                                start_date="20230101", adjust="qfq")
                    except Exception:
                        pass
                    if h is None or h.empty:
                        try:
                            prefix = "sh" if code6.startswith("6") else "sz"
                            h = _ak.stock_zh_a_daily(symbol=prefix + code6,
                                                      start_date="20230101", adjust="qfq")
                        except Exception:
                            pass
                    if h is None or h.empty:
                        try:
                            h = _ak.stock_zh_a_hist(symbol=code6, period="daily",
                                                    start_date="20200101", adjust="qfq")
                        except Exception:
                            pass
                    if h is None or h.empty:
                        win.after(0, lambda: _show_err("K线拉取失败 (东财+新浪均不可用)"))
                        return

                    cm = {}
                    for c in h.columns:
                        cl = str(c).lower()
                        if "日期" in c or "date" in cl: cm[c] = "date"
                        elif "开盘" in c or "open" in cl: cm[c] = "open"
                        elif "收盘" in c or "close" in cl: cm[c] = "close"
                        elif "最高" in c or "high" in cl: cm[c] = "high"
                        elif "最低" in c or "low" in cl: cm[c] = "low"
                        elif "成交量" in c or "volume" in cl: cm[c] = "volume"
                    h = h.rename(columns=cm).tail(120).reset_index(drop=True)
                    closes = h["close"].astype(float).values
                    opens = h["open"].astype(float).values
                    highs = h["high"].astype(float).values
                    lows = h["low"].astype(float).values
                    vols = h["volume"].astype(float).values
                    dates = h["date"].values
                    n = len(closes)
                    x = _np.arange(n)

                    def _ma(a, w):
                        return _np.convolve(a, _np.ones(w)/w, mode="valid") if len(a)>=w else _np.full(len(a), _np.nan)
                    ma5 = _ma(closes, 5)
                    ma20 = _ma(closes, 20)
                    ma60 = _ma(closes, 60)
                    def _pad(a, n):
                        return _np.concatenate([_np.full(n-len(a), _np.nan), a]) if len(a)<n else a
                    ma5 = _pad(ma5, n); ma20 = _pad(ma20, n); ma60 = _pad(ma60, n)

                    # 把数据打包传给主线程
                    data_pkg = dict(n=n, x=x, closes=closes, opens=opens, highs=highs,
                                    lows=lows, vols=vols, dates=dates,
                                    ma5=ma5, ma20=ma20, ma60=ma60, code6=code6, name6=name6)
                    win.after(0, lambda: _render_kline(data_pkg))

                def _show_err(msg):
                    for w in tab_kline.winfo_children():
                        w.destroy()
                    ttk.Label(tab_kline, text=f"❌ {msg}",
                              font=("Microsoft YaHei", 12),
                              foreground="#C62828").pack(expand=True)

                def _render_kline(pkg):
                    """主线程里 matplotlib 画图 (TkAgg 必须主线程)"""
                    import matplotlib
                    matplotlib.use("TkAgg", force=True)
                    import matplotlib.pyplot as plt
                    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
                    n, x = pkg["n"], pkg["x"]
                    closes, opens, highs, lows = pkg["closes"], pkg["opens"], pkg["highs"], pkg["lows"]
                    vols, dates = pkg["vols"], pkg["dates"]
                    ma5, ma20, ma60 = pkg["ma5"], pkg["ma20"], pkg["ma60"]

                    for w in tab_kline.winfo_children():
                        w.destroy()

                    try:
                        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6),
                                                       gridspec_kw={"height_ratios": [3, 1]},
                                                       facecolor="#f5f5f5")
                        fig.suptitle(f"{pkg['name6']}({pkg['code6']}) K线图 · 近{n}日",
                                     fontsize=13, fontweight="bold")
                        ax1.set_facecolor("#fafafa"); ax2.set_facecolor("#fafafa")

                        colors = ["#C62828" if c >= o else "#2E7D32" for c, o in zip(closes, opens)]
                        for i in range(n):
                            ax1.plot([x[i], x[i]], [lows[i], highs[i]], color=colors[i], linewidth=0.8)
                            ax1.bar(x[i], abs(closes[i] - opens[i]), bottom=min(closes[i], opens[i]),
                                    width=0.6, color=colors[i], edgecolor=colors[i])
                        ax1.plot(x, ma5, color="#FF9800", linewidth=1, label="MA5")
                        ax1.plot(x, ma20, color="#2196F3", linewidth=1, label="MA20")
                        if not _np.isnan(ma60).all():
                            ax1.plot(x, ma60, color="#9C27B0", linewidth=1, label="MA60")
                        ax1.legend(fontsize=8, loc="upper left"); ax1.grid(True, alpha=0.3)

                        ax2.bar(x, vols, color=colors, width=0.6)
                        ax2.set_ylabel("成交量"); ax2.grid(True, alpha=0.3)
                        tick_step = max(1, n // 10)
                        ax2.set_xticks(x[::tick_step])
                        ax2.set_xticklabels([str(d)[:10] for d in dates[::tick_step]], rotation=45, fontsize=7)

                        plt.tight_layout()
                        canvas = FigureCanvasTkAgg(fig, master=tab_kline)
                        canvas.draw()
                        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
                    except Exception as e:
                        for w in tab_kline.winfo_children():
                            w.destroy()
                        ttk.Label(tab_kline, text=f"❌ 绘图异常: {e}",
                                  font=("Microsoft YaHei", 11),
                                  foreground="#C62828").pack(expand=True)

                _th.Thread(target=_work, daemon=True).start()

            def _draw_ichi_in_tab(code6, name6):
                """在 tab_ichi 画 K线 + 一目均衡 (线程只拉数据, 主线程 matplotlib)"""
                import threading as _th
                import akshare as _ak
                import numpy as _np
                import pandas as _pd

                for w in tab_ichi.winfo_children():
                    w.destroy()
                ttk.Label(tab_ichi, text=f"⏳ 正在拉取 {name6}({code6}) 日线...",
                          font=("Microsoft YaHei", 12)).pack(expand=True)

                def _work():
                    h = None
                    try:
                        h = _ak.stock_zh_a_hist(symbol=code6, period="daily",
                                                start_date="20200101", adjust="qfq")
                    except Exception:
                        pass
                    if h is None or h.empty:
                        try:
                            prefix = "sh" if code6.startswith("6") else "sz"
                            h = _ak.stock_zh_a_daily(symbol=prefix + code6,
                                                      start_date="20200101", adjust="qfq")
                        except Exception:
                            pass
                    if h is None or h.empty:
                        win.after(0, lambda: _show_err("东财+新浪均不可用"))
                        return

                    cm = {}
                    for c in h.columns:
                        cl = str(c).lower()
                        if "日期" in c or "date" in cl: cm[c] = "date"
                        elif "开盘" in c or "open" in cl: cm[c] = "open"
                        elif "收盘" in c or "close" in cl: cm[c] = "close"
                        elif "最高" in c or "high" in cl: cm[c] = "high"
                        elif "最低" in c or "low" in cl: cm[c] = "low"
                        elif "成交量" in c or "volume" in cl: cm[c] = "volume"
                    h = h.rename(columns=cm).tail(200).reset_index(drop=True)
                    opens = h["open"].astype(float).values
                    closes = h["close"].astype(float).values
                    highs = h["high"].astype(float).values
                    lows = h["low"].astype(float).values
                    dates = h["date"].values
                    n = len(closes)
                    x = _np.arange(n)

                    # 一目均衡 5 线 (用 rolling)
                    hh9 = _pd.Series(highs).rolling(9).max().values
                    ll9 = _pd.Series(lows).rolling(9).min().values
                    hh26 = _pd.Series(highs).rolling(26).max().values
                    ll26 = _pd.Series(lows).rolling(26).min().values
                    hh52 = _pd.Series(highs).rolling(52).max().values
                    ll52 = _pd.Series(lows).rolling(52).min().values
                    tenkan = (hh9 + ll9) / 2
                    kijun = (hh26 + ll26) / 2
                    span_a = (tenkan + kijun) / 2
                    span_b = (hh52 + ll52) / 2
                    span_a = _np.concatenate([_np.full(26, _np.nan),
                                             span_a[:-26] if len(span_a) > 26 else span_a])
                    span_b = _np.concatenate([_np.full(26, _np.nan),
                                             span_b[:-26] if len(span_b) > 26 else span_b])
                    chikou = _np.concatenate([closes[26:] if len(closes) > 26 else closes,
                                              _np.full(26, _np.nan)])

                    data_pkg = dict(n=n, x=x, opens=opens, closes=closes, highs=highs, lows=lows,
                                    dates=dates, tenkan=tenkan, kijun=kijun,
                                    span_a=span_a, span_b=span_b, chikou=chikou,
                                    code6=code6, name6=name6)
                    win.after(0, lambda: _render_ichi(data_pkg))

                def _show_err(msg):
                    for w in tab_ichi.winfo_children():
                        w.destroy()
                    ttk.Label(tab_ichi, text=f"❌ {msg}",
                              font=("Microsoft YaHei", 12),
                              foreground="#C62828").pack(expand=True)

                def _render_ichi(pkg):
                    """主线程 matplotlib 画图"""
                    import matplotlib
                    matplotlib.use("TkAgg", force=True)
                    import matplotlib.pyplot as plt
                    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

                    n, x = pkg["n"], pkg["x"]
                    opens, closes = pkg["opens"], pkg["closes"]
                    highs, lows = pkg["highs"], pkg["lows"]
                    dates = pkg["dates"]
                    tenkan, kijun = pkg["tenkan"], pkg["kijun"]
                    span_a, span_b, chikou = pkg["span_a"], pkg["span_b"], pkg["chikou"]

                    for w in tab_ichi.winfo_children():
                        w.destroy()
                    try:
                        fig, ax = plt.subplots(figsize=(10, 6), facecolor="#f5f5f5")
                        fig.suptitle(f"{pkg['name6']}({pkg['code6']}) 一目均衡表 · 近{n}日",
                                     fontsize=13, fontweight="bold")
                        ax.set_facecolor("#fafafa")
                        colors = ["#C62828" if closes[i] >= opens[i] else "#2E7D32" for i in range(n)]
                        for i in range(n):
                            ax.plot([x[i], x[i]], [lows[i], highs[i]], color=colors[i], linewidth=0.6)
                            ax.bar(x[i], abs(closes[i] - opens[i]), bottom=min(closes[i], opens[i]),
                                   width=0.6, color=colors[i])
                        ax.fill_between(x, span_a, span_b, where=(span_a >= span_b),
                                        color="#81C784", alpha=0.2, label="先行带A≥B")
                        ax.fill_between(x, span_a, span_b, where=(span_a < span_b),
                                        color="#EF9A9A", alpha=0.2, label="先行带A<B")
                        ax.plot(x, tenkan, color="#FF9800", linewidth=1, label="转换线(9)")
                        ax.plot(x, kijun, color="#2196F3", linewidth=1, label="基准线(26)")
                        ax.plot(x, chikou, color="#9C27B0", linewidth=1, linestyle="--", label="迟行带")
                        ax.legend(fontsize=8, loc="upper left")
                        ax.grid(True, alpha=0.3)
                        tick_step = max(1, n // 12)
                        ax.set_xticks(x[::tick_step])
                        ax.set_xticklabels([str(d)[:10] for d in dates[::tick_step]], rotation=45, fontsize=7)
                        plt.tight_layout()

                        canvas = FigureCanvasTkAgg(fig, master=tab_ichi)
                        canvas.draw()
                        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
                    except Exception as e:
                        for w in tab_ichi.winfo_children():
                            w.destroy()
                        ttk.Label(tab_ichi, text=f"❌ 绘图异常: {e}",
                                  font=("Microsoft YaHei", 11),
                                  foreground="#C62828").pack(expand=True)

                _th.Thread(target=_work, daemon=True).start()

            def _run_engine_in_tab(code6, name6):
                """在 tab_engine 跑分析引擎"""
                import threading as _th
                eng_btn_var.set(f"⏳ 运行 {name6} 分析引擎...")
                eng_text.delete("1.0", tk.END)
                eng_text.insert(tk.END, f"⏳ 正在运行 {name6}({code6}) 分析引擎, 请稍候...\n")

                def _work():
                    try:
                        result = self._run_stock_analysis_engine(code6, name6)

                        def _done():
                            eng_text.delete("1.0", tk.END)
                            eng_text.insert("1.0", result.get("report", "无报告"))
                            eng_btn_var.set(
                                f"✅ {name6} | 买{result.get('buy_count',0)}/卖{result.get('sell_count',0)} | 仓位{result.get('position_pct',0)}%")
                        win.after(0, _done)
                    except Exception as e:
                        def _err(e=e):
                            eng_text.delete("1.0", tk.END)
                            eng_text.insert("1.0", f"❌ 分析引擎失败: {e}")
                            eng_btn_var.set(f"❌ {name6} 分析失败")
                        win.after(0, _err)
                _th.Thread(target=_work, daemon=True).start()

            def _run_fund_in_tab(code6, name6):
                """在 tab_fund 拉基本面"""
                import threading as _th
                import akshare as _ak
                import pandas as _pd

                fund_var.set(f"⏳ 拉取 {name6}({code6}) 基本面...")
                fund_text.delete("1.0", tk.END)
                fund_text.insert(tk.END, f"⏳ 正在拉取 {name6}({code6}) 的基本面数据...\n")

                def _work():
                    lines = [f"═══ {name6}({code6}) 基本面数据 ═══",
                             f"⏱ 更新时间: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ""]
                    try:
                        lines.append("─── ① 个股基本信息 ───")
                        try:
                            info = _ak.stock_individual_info_em(symbol=code6)
                            if info is not None and not info.empty:
                                for _, row in info.iterrows():
                                    k = str(row.iloc[0]).strip() if len(row) > 0 else ""
                                    v = str(row.iloc[1]).strip() if len(row) > 1 else ""
                                    if k and v:
                                        lines.append(f"  {k}: {v}")
                        except Exception as e:
                            lines.append(f"  (个股信息获取失败: {e})")

                        lines.append("\n─── ② 实时估值指标 ───")
                        try:
                            ind = _ak.stock_a_indicator_lg(symbol=code6)
                            if ind is not None and not ind.empty:
                                latest = ind.iloc[-1]
                                for col, cn in [('pe','PE(TTM)'),('pb','PB'),('ps','PS(TTM)'),
                                                ('dv_ratio','股息率(%)'),('total_mv','总市值(亿)')]:
                                    if col in latest.index and _pd.notna(latest[col]):
                                        val = latest[col]
                                        if col == 'total_mv':
                                            val = round(float(val)/1e8, 2) if float(val) > 1e6 else val
                                        lines.append(f"  {cn}: {val}")
                                for col, cn in [('pe_percentile','PE分位(%)'),('pb_percentile','PB分位(%)')]:
                                    if col in latest.index and _pd.notna(latest[col]):
                                        lines.append(f"  {cn}: {latest[col]}")
                        except Exception as e:
                            lines.append(f"  (估值指标获取失败: {e})")

                        lines.append("\n─── ③ 财务分析指标 (近4期) ───")
                        try:
                            fin = _ak.stock_financial_analysis_indicator(symbol=code6)
                            if fin is not None and not fin.empty:
                                recent = fin.head(4)
                                for _, row in recent.iterrows():
                                    row_parts = []
                                    for col, cn in [('日期','日期'),('净资产收益率(%)','ROE'),
                                                    ('销售净利率(%)','净利率'),('销售毛利率(%)','毛利率'),
                                                    ('资产负债率(%)','负债率'),('流动比率','流动比')]:
                                        if col in row.index and _pd.notna(row[col]):
                                            row_parts.append(f"{cn}={row[col]}")
                                    lines.append("  " + " | ".join(row_parts))
                        except Exception as e:
                            lines.append(f"  (财务指标获取失败: {e})")
                    except Exception as e:
                        lines.append(f"\n❌ 异常: {e}")

                    lines.append("\n─── 免责声明 ───")
                    lines.append("  数据来源: AKShare (东方财富), 仅供参考。")

                    def _done():
                        fund_text.delete("1.0", tk.END)
                        fund_text.insert("1.0", "\n".join(lines))
                        fund_var.set(f"✅ {name6} 基本面已更新")
                    win.after(0, _done)
                _th.Thread(target=_work, daemon=True).start()

            def _on_stock_select(event=None):
                """点击任意 Tab 的 Treeview → 联动右栏所有 Tab"""
                # 从事件 widget 或默认第一个
                tv = None
                if event and hasattr(event, "widget"):
                    tv = event.widget
                    if not isinstance(tv, ttk.Treeview):
                        return
                if tv is None:
                    tv = tv_ai
                sel = tv.selection()
                if not sel:
                    return
                iid = sel[0]
                try:
                    item = tv.item(iid)
                    vals = item["values"]
                    code6 = str(vals[0]).strip()
                    name6 = str(vals[1]).strip()
                except Exception:
                    return
                if len(code6) != 6 or not code6.isdigit():
                    return

                # 切换右栏到 K 线 Tab 并自动触发所有拉取
                notebook.select(tab_kline)
                _draw_kline_in_tab(code6, name6)
                _draw_ichi_in_tab(code6, name6)
                _run_engine_in_tab(code6, name6)
                _run_fund_in_tab(code6, name6)

            # 绑定所有 Treeview 的双击事件
            for _tv in _all_treeviews:
                _tv.bind("<Double-1>", _on_stock_select)
                _tv.bind("<<TreeviewSelect>>", _on_stock_select)

            # ── 🆕 刷新所有 Tab 数据 (完全复用 Martin 三级容错机制) ──
            # 🆕 硬编码热点板块 (从 Martin 搬过来)
            _EM_HOT = {
                "🔬半导体": [("688256", "寒武纪"), ("688041", "海光信息"), ("688981", "中芯国际"),
                            ("002371", "北方华创"), ("603501", "韦尔股份"), ("688012", "中微公司"),
                            ("603986", "兆易创新"), ("688008", "澜起科技"), ("002049", "紫光国微")],
                "🔗CPO/光模块": [("300308", "中际旭创"), ("300502", "新易盛"), ("002281", "光迅科技"),
                                ("300394", "天孚通信"), ("000988", "华工科技"), ("603083", "剑桥科技")],
                "🤖机器人": [("002747", "埃斯顿"), ("300124", "汇川技术"), ("601689", "拓普集团"),
                            ("002050", "三花智控"), ("603728", "鸣志电器"), ("688017", "绿的谐波")],
                "📱电子/消费": [("002475", "立讯精密"), ("002241", "歌尔股份"), ("300433", "蓝思科技"),
                              ("600183", "生益科技"), ("300207", "欣旺达"), ("601138", "工业富联")],
                "⛏️有色金属": [("601899", "紫金矿业"), ("600362", "江西铜业"), ("601600", "中国铝业"),
                            ("600489", "中金黄金"), ("600547", "山东黄金"), ("002493", "荣盛石化")],
                "🏦金融/券商": [("601318", "中国平安"), ("600036", "招商银行"), ("600030", "中信证券"),
                            ("601688", "华泰证券"), ("600837", "海通证券"), ("601211", "国泰君安")],
                "🔋储能/新能源": [("300750", "宁德时代"), ("002594", "比亚迪"), ("300014", "亿纬锂能"),
                                ("601012", "隆基绿能"), ("300274", "阳光电源"), ("600438", "通威股份")],
                "🥇黄金": [("600489", "中金黄金"), ("600547", "山东黄金"), ("601899", "紫金矿业"),
                        ("002155", "湖南黄金"), ("000975", "银泰黄金"), ("603993", "洛阳钼业")],
                "💊医药/创新药": [("600276", "恒瑞医药"), ("000538", "云南白药"), ("300760", "迈瑞医疗"),
                                ("002821", "凯莱英"), ("603259", "药明康德"), ("300015", "爱尔眼科")],
                "🛒消费/白酒": [("600519", "贵州茅台"), ("000858", "五粮液"), ("000568", "泸州老窖"),
                              ("600809", "山西汾酒"), ("000729", "燕京啤酒"), ("603288", "海天味业")],
                "🏗️基建/地产": [("601668", "中国建筑"), ("601186", "中国铁建"), ("000002", "万科A"),
                             ("600048", "保利发展"), ("601390", "中国中铁"), ("000425", "徐工机械")],
                "🚗汽车/整车": [("002594", "比亚迪"), ("601127", "赛力斯"), ("600104", "上汽集团"),
                               ("002475", "立讯精密"), ("300750", "宁德时代"), ("601238", "广汽集团")],
            }

            # 🆕 Martin 同款三级容错加载 (self属性 → 缓存文件 → 硬编码兜底)
            def _load_stamp_with_fallback(source):
                """复用 Martin 的容错"""
                import json as _j, os as _os
                import re as _rx
                from datetime import datetime as _dt

                def _normalize(raw_list):
                    out = []
                    for item in raw_list:
                        if not isinstance(item, dict):
                            continue
                        raw_code = str(item.get("code", ""))
                        m = _rx.search(r"(\d{6})", raw_code)
                        c6 = m.group(1) if m else raw_code
                        out.append({
                            "code": c6,
                            "name": item.get("name", ""),
                            "price": item.get("price", item.get("close", 0)),
                            "chg": item.get("chg", item.get("pct", item.get("pct_chg", 0))),
                            "freq": item.get("freq", item.get("count", item.get("mentions", 0))),
                            "source": item.get("source", item.get("src", item.get("origin", ""))),
                        })
                    return out

                # 1) self 属性
                data = getattr(self, f"_{source}_stamp_data", []) or []
                if data:
                    return _normalize(data)
                # 2) 缓存文件
                _today = _dt.now().strftime("%Y%m%d")
                _cache = _os.path.join(
                    _os.path.dirname(_os.path.abspath(__file__)),
                    "..", "..", "data", f"stamp_cache_{source}_{_today}.json")
                _cache = _os.path.normpath(_cache)
                if _os.path.exists(_cache):
                    try:
                        with open(_cache, "r", encoding="utf-8") as f:
                            data = _j.load(f)
                        if isinstance(data, list) and data:
                            return _normalize(data)
                    except Exception:
                        pass
                # 3) 硬编码兜底池
                fallback_map = {
                    "taoguba": [
                        {"code": "688256", "name": "寒武纪", "chg": 0, "freq": 88, "source": "淘股吧"},
                        {"code": "300308", "name": "中际旭创", "chg": 0, "freq": 76, "source": "淘股吧"},
                        {"code": "688981", "name": "中芯国际", "chg": 0, "freq": 65, "source": "淘股吧"},
                        {"code": "300496", "name": "中科创达", "chg": 0, "freq": 58, "source": "淘股吧"},
                        {"code": "002371", "name": "北方华创", "chg": 0, "freq": 52, "source": "淘股吧"},
                        {"code": "300394", "name": "天孚通信", "chg": 0, "freq": 48, "source": "淘股吧"},
                        {"code": "603501", "name": "韦尔股份", "chg": 0, "freq": 45, "source": "淘股吧"},
                        {"code": "300750", "name": "宁德时代", "chg": 0, "freq": 40, "source": "淘股吧"},
                        {"code": "002594", "name": "比亚迪", "chg": 0, "freq": 38, "source": "淘股吧"},
                    ],
                    "jiuyan": [
                        {"code": "600519", "name": "贵州茅台", "chg": 0, "freq": 92, "source": "韭研公社"},
                        {"code": "000858", "name": "五粮液", "chg": 0, "freq": 78, "source": "韭研公社"},
                        {"code": "300750", "name": "宁德时代", "chg": 0, "freq": 72, "source": "韭研公社"},
                        {"code": "002594", "name": "比亚迪", "chg": 0, "freq": 66, "source": "韭研公社"},
                        {"code": "601318", "name": "中国平安", "chg": 0, "freq": 58, "source": "韭研公社"},
                        {"code": "600036", "name": "招商银行", "chg": 0, "freq": 52, "source": "韭研公社"},
                        {"code": "000333", "name": "美的集团", "chg": 0, "freq": 48, "source": "韭研公社"},
                        {"code": "600900", "name": "长江电力", "chg": 0, "freq": 44, "source": "韭研公社"},
                        {"code": "601012", "name": "隆基绿能", "chg": 0, "freq": 42, "source": "韭研公社"},
                    ],
                }
                return fallback_map.get(source, [])

            def _refresh_all_tabs():
                """加载 5 个 Tab 数据 (持仓/龙头/资讯/淘股吧/韭研)"""
                import threading as _th
                import re as _re

                status_label.configure(text="⏳ 正在加载 持仓/龙头/资讯/淘股吧/韭研...")

                def _ec(tup):
                    try:
                        a, b = str(tup[0]), str(tup[1]) if len(tup) > 1 else ""
                        if not _re.match(r"^\d{6}$", a) and _re.match(r"^\d{6}$", b):
                            return (b, a)
                        return (a, b)
                    except Exception:
                        return ("", "")

                def _work():
                    hold_rows, long_rows, info_rows, tg_rows, jy_rows = [], [], [], [], []

                    # 1) 👤 持仓/自选 (self._get_stock_pool, 本地秒出)
                    try:
                        for pool_name, label in [("持仓股", "持仓"), ("自选股", "自选")]:
                            try:
                                items = self._get_stock_pool(pool_name, win)
                                for raw in items[:50]:
                                    code, name = _ec(raw)
                                    if code and len(code) == 6:
                                        hold_rows.append((code, name or code, label))
                            except Exception:
                                pass
                    except Exception:
                        pass

                    # 2) 🦅 龙头 (涨停池 + 热门板块 + 硬编码兜底)
                    try:
                        got_long = False
                        for pool_name, label in [("涨停池", "涨停"), ("热门板块", "热门")]:
                            try:
                                items = self._get_stock_pool(pool_name, win)
                                for raw in items[:30]:
                                    code, name = _ec(raw)
                                    if code and len(code) == 6:
                                        long_rows.append((code, name or code, "", "", label))
                                        got_long = True
                            except Exception:
                                pass
                        # 如果 self._get_stock_pool 拿不到, 用 EM_HOT 硬编码板块
                        if not got_long:
                            for block_name, stocks in list(_EM_HOT.items())[:8]:
                                for code, name in stocks[:5]:
                                    long_rows.append((code, name, "", "", block_name))
                    except Exception:
                        # 兜底
                        for block_name, stocks in list(_EM_HOT.items())[:6]:
                            for code, name in stocks[:4]:
                                long_rows.append((code, name, "", "", block_name))

                    # 3) 📰 资讯 (硬编码热点板块 + 龙头)
                    try:
                        for block_name, stocks in _EM_HOT.items():
                            for code, name in stocks[:3]:
                                info_rows.append((code, name, block_name, block_name))
                    except Exception:
                        pass

                    # 4) 📯 淘股吧 (Martin 三级容错)
                    try:
                        tg_data = _load_stamp_with_fallback("taoguba")
                        for item in tg_data[:80]:
                            c6 = item.get("code", "")
                            if not c6 or len(c6) != 6:
                                continue
                            try:
                                price = f"{float(item.get('price', 0)):.2f}" if float(item.get("price", 0)) > 0 else "-"
                            except Exception:
                                price = "-"
                            try:
                                chg = f"{float(item.get('chg', 0)):+.2f}%" if float(item.get("chg", 0)) != 0 else "-"
                            except Exception:
                                chg = "-"
                            tg_rows.append((c6, item.get("name", c6), price, chg,
                                            str(item.get("freq", "")), str(item.get("source", ""))))
                    except Exception:
                        pass

                    # 5) 🧭 韭研 (Martin 三级容错)
                    try:
                        jy_data = _load_stamp_with_fallback("jiuyan")
                        for item in jy_data[:80]:
                            c6 = item.get("code", "")
                            if not c6 or len(c6) != 6:
                                continue
                            try:
                                price = f"{float(item.get('price', 0)):.2f}" if float(item.get("price", 0)) > 0 else "-"
                            except Exception:
                                price = "-"
                            try:
                                chg = f"{float(item.get('chg', 0)):+.2f}%" if float(item.get("chg", 0)) != 0 else "-"
                            except Exception:
                                chg = "-"
                            jy_rows.append((c6, item.get("name", c6), price, chg,
                                            str(item.get("freq", "")), str(item.get("source", ""))))
                    except Exception:
                        pass

                    # UI 更新
                    def _done():
                        for c, n, l in hold_rows:
                            tv_hold.insert("", "end", values=(c, n, l))
                        for c, n, ch, bl, l in long_rows:
                            tv_long.insert("", "end", values=(c, n, ch, bl, l))
                        for c, n, r, s in info_rows:
                            tv_info.insert("", "end", values=(c, n, r, s))
                        for r in tg_rows:
                            tv_tg.insert("", "end", values=r)
                        for r in jy_rows:
                            tv_jy.insert("", "end", values=r)
                        status_label.configure(
                            text=f"✅ 刷新完成 | 持仓{len(hold_rows)} 龙头{len(long_rows)} "
                                 f"资讯{len(info_rows)} 淘股吧{len(tg_rows)} 韭研{len(jy_rows)}",
                            foreground="#2E7D32")
                    win.after(0, _done)

                _th.Thread(target=_work, daemon=True).start()

            # 启动时自动刷新一次
            try:
                win.after(300, _refresh_all_tabs)
            except Exception:
                pass

            # 先定义run_ai_analysis函数(供checkbox回调使用)
            def run_ai_analysis():
                """运行AI分析 — 先自动拉实时数据,再调 AI"""
                import threading as _th
                import akshare as _ak
                import pandas as _pd

                selected = []
                for option_name, var in checkbox_vars.items():
                    if var.get():
                        selected.append(option_name)
                if not selected:
                    messagebox.showwarning("提示", "请至少选择一个分析维度")
                    return

                # 判断是否有实时维度
                has_realtime = any(s.startswith("🆕") for s in selected)

                # 问题
                if "同花顺情绪指数" in selected:
                    problem = "同花顺情绪指数883404的日K,60分钟周期,15分钟周期的情绪判断如何,情绪指数相关的重要指标和分析有哪些,现在如何。"
                else:
                    problem = condition_text.get("1.0", tk.END).strip()
                    if not problem and not has_realtime:
                        messagebox.showwarning("提示", "请输入分析问题")
                        return

                # ─── 构建数据拉取流水线 (基于选中的维度决定拉什么) ───
                steps = []   # [(step_name, fn_that_returns_str_or_None), ...]

                # 大盘环境 (必拉 — 只要选了任何实时维度都拉)
                if has_realtime:
                    steps.append(("① 大盘环境 (上证/深证/创业板/涨跌家数/情绪)", lambda: self._analyze_market_context()))

                # 北向资金
                if any("北向" in s for s in selected):
                    def _step_north():
                        try:
                            df = _ak.stock_hsgt_hist_em(symbol="北向资金")
                            if df is not None and not df.empty:
                                latest = df.iloc[-1]
                                return f"北向资金: 日期={latest.iloc[0]}, 当日净流入={latest.iloc[1]}, 累计={latest.iloc[-1]}"
                        except Exception as e:
                            return f"北向资金获取失败: {e}"
                        return None
                    steps.append(("② 北向资金历史", _step_north))

                # 融资余额
                if any("融资" in s for s in selected):
                    def _step_margin():
                        try:
                            df = _ak.stock_margin_detail_sse(date=_pd.Timestamp.now().strftime("%Y%m%d"))
                            if df is not None and not df.empty:
                                total_buy = df['融资买入额'].astype(float).sum() / 1e8 if '融资买入额' in df.columns else 0
                                total_bal = df['融资余额'].astype(float).sum() / 1e8 if '融资余额' in df.columns else 0
                                return f"融资余额: 买入={total_bal:.2f}亿, 融资余额合计={total_bal:.2f}亿"
                        except Exception as e:
                            return f"融资数据获取失败(可能非交易时段): {e}"
                        return None
                    steps.append(("③ 融资余额数据", _step_margin))

                # 板块资金流向
                if any("板块" in s or "主线" in s or "题材" in s or "板块资金" in s for s in selected):
                    def _step_sector():
                        try:
                            df = _ak.stock_sector_fund_flow_rank(indicator="今日")
                            if df is not None and not df.empty:
                                top5 = df.head(5)
                                bot5 = df.tail(5)
                                lines = ["今日主力净流入TOP5板块:"]
                                for _, r in top5.iterrows():
                                    lines.append(f"  🟢 {r.iloc[1] if len(r)>1 else ''}: 净流入={r.iloc[2] if len(r)>2 else ''}亿")
                                lines.append("今日主力净流出TOP5板块:")
                                for _, r in bot5.iterrows():
                                    lines.append(f"  🔴 {r.iloc[1] if len(r)>1 else ''}: 净流出={r.iloc[2] if len(r)>2 else ''}亿")
                                return "\n".join(lines)
                        except Exception as e:
                            return f"板块资金获取失败: {e}"
                        return None
                    steps.append(("④ 板块资金流向 TOP5", _step_sector))

                # 龙虎榜
                if any("龙虎榜" in s or "游资" in s for s in selected):
                    def _step_lhb():
                        try:
                            df = _ak.stock_lhb_detail_em(start_date=_pd.Timestamp.now().strftime("%Y%m%d"),
                                                          end_date=_pd.Timestamp.now().strftime("%Y%m%d"))
                            if df is not None and not df.empty:
                                lines = [f"今日龙虎榜上榜个股 ({len(df)}条):"]
                                for _, r in df.head(15).iterrows():
                                    nm = str(r.iloc[0] if len(r) > 0 else "")
                                    code = str(r.iloc[1] if len(r) > 1 else "")
                                    buy = str(r.iloc[6] if len(r) > 6 else "")
                                    lines.append(f"  {nm}({code}): 买入={buy}")
                                    # 🆕 直接加股票池 (主线程安全)
                                    if code and len(code) == 6 and code.isdigit():
                                        def _add(c=code, n=nm):
                                            _add_to_stock_pool(c, n, "", "龙虎榜", f"买入={buy}")
                                        win.after(0, _add)
                                return "\n".join(lines)
                        except Exception as e:
                            return f"龙虎榜获取失败: {e}"
                        return None
                    steps.append(("⑤ 龙虎榜上榜个股", _step_lhb))

                # 美股/全球资产
                if any("美股" in s or "全球" in s or "美联储" in s or "大国" in s for s in selected):
                    def _step_global():
                        try:
                            spx = _ak.index_us_stock_sina(symbol=".INX")  # 标普500
                            ndx = _ak.index_us_stock_sina(symbol=".IXIC")  # 纳指
                            dji = _ak.index_us_stock_sina(symbol=".DJI")   # 道指
                            lines = []
                            for name, df_us in [("标普500", spx), ("纳指100", ndx), ("道指", dji)]:
                                if df_us is not None and not df_us.empty:
                                    latest = df_us.iloc[-1]
                                    chg = latest.iloc[-1] if len(latest) > 0 else ""
                                    lines.append(f"  {name}: 最新={latest.iloc[0]:.2f}  涨跌幅={chg}%")
                            # 黄金 + 原油
                            try:
                                gold = _ak.futures_foreign_hist(symbol="XAU")
                                if gold is not None and not gold.empty:
                                    g = gold.iloc[-1]
                                    lines.append(f"  黄金(XAU): 收盘={g.iloc[4]}  涨跌={g.iloc[-1]}%")
                            except Exception: pass
                            try:
                                oil = _ak.futures_foreign_hist(symbol="CL")
                                if oil is not None and not oil.empty:
                                    o = oil.iloc[-1]
                                    lines.append(f"  原油(CL): 收盘={o.iloc[4]}  涨跌={o.iloc[-1]}%")
                            except Exception: pass
                            return "\n".join(lines) if lines else None
                        except Exception as e:
                            return f"全球资产获取失败: {e}"
                    steps.append(("⑥ 美股三大指数 + 黄金原油", _step_global))

                # 同花顺热榜
                if any("同花顺" in s or "热榜" in s or "热门" in s for s in selected):
                    def _step_hot():
                        try:
                            df = _ak.stock_hot_rank_em()
                            if df is not None and not df.empty:
                                lines = ["今日同花顺热榜TOP10:"]
                                for _, r in df.head(10).iterrows():
                                    nm = r.iloc[1] if len(r) > 1 else ""
                                    rank = r.iloc[0] if len(r) > 0 else ""
                                    lines.append(f"  #{rank} {nm}")
                                return "\n".join(lines)
                        except Exception as e:
                            return f"热榜获取失败: {e}"
                        return None
                    steps.append(("⑦ 同花顺热榜 TOP10", _step_hot))

                # 📡 涨跌分布 (全A股实时) — 加备用接口
                if any("涨跌分布" in s or "新高新低" in s or "广度" in s or "Bruce" in s or "布鲁斯" in s for s in selected):
                    def _step_breath():
                        # 尝试东方财富, 失败回退新浪
                        spot = None
                        try:
                            spot = _ak.stock_zh_a_spot_em()
                        except Exception:
                            pass
                        if spot is None or spot.empty:
                            try:
                                spot = _ak.stock_zh_a_spot()  # 新浪备用
                            except Exception:
                                pass
                        if spot is not None and not spot.empty and '涨跌幅' in spot.columns:
                            up = int((spot['涨跌幅'] > 0).sum())
                            dn = int((spot['涨跌幅'] < 0).sum())
                            flat = int((spot['涨跌幅'] == 0).sum())
                            limit_up = int((spot['涨跌幅'] >= 9.9).sum())
                            limit_dn = int((spot['涨跌幅'] <= -9.9).sum())
                            return f"全A股: 上涨{up}家 / 下跌{dn}家 / 平盘{flat}家 | 涨停{limit_up} / 跌停{limit_dn} | 共{len(spot)}只"
                        return "涨跌分布获取失败 (东方财富+新浪均不可用, 可能非交易时段)"
                    steps.append(("⑧ 涨跌分布 + 涨停/跌停/广度", _step_breath))

                # ─── 准备 UI ───
                progress_bar.configure(value=0, maximum=max(len(steps), 1))
                progress_pct_label.configure(text="0%")
                status_label.configure(text=f"⏳ 准备拉取 {len(steps)} 项实时数据...")
                result_text.config(state=tk.NORMAL)
                result_text.delete("1.0", tk.END)
                result_text.insert(tk.END, f"🔄 开始自动拉取实时数据 (共 {len(steps)} 项)...\n")
                result_text.config(state=tk.DISABLED)

                # ─── 后台线程拉数据 ───
                def _work():
                    raw_data = {}  # step_name -> result_str
                    for idx, (name, fn) in enumerate(steps):
                        # 更新进度 UI
                        def _update_ui(i=idx, n=name):
                            pct = int((i + 1) / len(steps) * 100)
                            progress_bar.configure(value=i + 1)
                            progress_pct_label.configure(text=f"{pct}%")
                            status_label.configure(text=f"⏳ [{i+1}/{len(steps)}] {n}...")
                        win.after(0, _update_ui)
                        # 实际拉取
                        try:
                            res = fn()
                            raw_data[name] = res
                        except Exception as e:
                            raw_data[name] = f"异常: {e}"
                        # 追加到结果预览区
                        def _append_preview(k=name, v=raw_data[name]):
                            result_text.config(state=tk.NORMAL)
                            tag = "✅" if v and "失败" not in str(v) and "异常" not in str(v) else "❌"
                            result_text.insert(tk.END, f"  {tag} {k}: 已拉取\n")
                            if v and v != "None":
                                result_text.insert(tk.END, f"     {str(v)[:300]}\n")
                            result_text.see(tk.END)
                            result_text.config(state=tk.DISABLED)
                        win.after(0, _append_preview)

                    # 拉取完毕, 构建 prompt
                    def _done_collecting():
                        progress_bar.configure(value=len(steps))
                        progress_pct_label.configure(text="100%")
                        status_label.configure(text="✅ 实时数据拉取完成 → 开始 AI 分析...")
                        result_text.config(state=tk.NORMAL)
                        result_text.insert(tk.END, f"\n✅ 实时数据拉取完成 ({len(raw_data)} 项)。正在调用 AI 分析...\n")
                        result_text.config(state=tk.DISABLED)
                    win.after(0, _done_collecting)

                    # 构建真实数据块
                    data_block_lines = []
                    for k, v in raw_data.items():
                        data_block_lines.append(f"─── {k} ───")
                        if v and v != "None":
                            data_block_lines.append(str(v))
                        else:
                            data_block_lines.append("(未获取到)")
                        data_block_lines.append("")
                    realtime_data_block = "\n".join(data_block_lines)

                    # 传统框架部分 (不带 🆕 前缀的)
                    classic_dims = [s for s in selected if not s.startswith("🆕")]
                    classic_block = ""
                    if classic_dims:
                        classic_block = "\n".join(f"📚 {s}" for s in classic_dims)

                    # 构建最终 prompt — 关键: 真实数据在前!
                    prompt = f"""你是一位资深的A股策略分析师 + 投资组合经理。
今天日期: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🆕 程序自动拉取的【真实实时数据】 (请基于这些数据分析,不要编造数字):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{realtime_data_block}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📚 采用的分析框架:
{classic_block if classic_block else "(无)"}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 待分析问题:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{problem if problem else "基于以上真实数据, 对当前大盘、板块、策略、仓位做一份完整分析"}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

请按以下结构输出 (中文, 专业分析师口吻, 所有数字必须来自上面的真实数据块):
1. 🧭 大盘环境判断 (必须引用上面真实数据块的数字)
2. 🌐 全球传导影响 (如果涉及全球数据)
3. 🔥 主线/题材/板块机会 (基于板块资金/热榜/龙虎榜)
4. ⚔️ 当前最适合的交易策略及禁用策略
5. 📊 仓位建议 + 择时信号 (基于情绪 + 北向 + 融资)
6. 🎯 精选个股/ETF池 (3-10只, 必须有板块+逻辑支撑)
7. ⚠️ 风险提示 + 风控铁律
8. 📌 明日重点关注 (事件/板块/时间点)

⚠️ 重要纪律: 
- 所有数字必须来自上面的【真实数据块】, 禁止编造
- 如果某项数据获取失败, 基于其他可得数据继续分析, 不要空泛
- 数据来源: AKShare (东方财富/新浪/同花顺)"""

                    # 调 AI
                    try:
                        system_prompt = "你是一位资深A股策略分析师,只基于真实数据分析,严禁编造数字。"
                        ai_result = self.call_ai_model(prompt, system_prompt)
                        if not ai_result:
                            ai_result = "未获取到AI分析结果,请检查配置。"
                    except Exception as e:
                        ai_result = f"AI分析失败: {e}"

                    # 最终 UI 更新
                    def _show_result(r=ai_result):
                        progress_bar.configure(value=0)
                        progress_pct_label.configure(text="完成")
                        status_label.configure(text="✅ 分析完成", foreground="#2E7D32")
                        result_text.config(state=tk.NORMAL)
                        result_text.delete("1.0", tk.END)
                        result_text.insert(tk.END, f"═══ 📊 综合分析结果 ═══\n\n")
                        result_text.insert(tk.END, f"⏱ 生成时间: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                        result_text.insert(tk.END, f"📡 拉取的实时数据: {len(raw_data)} 项\n")
                        result_text.insert(tk.END, f"🎯 选中维度: {', '.join(selected)}\n")
                        result_text.insert(tk.END, "─" * 40 + "\n\n")
                        result_text.insert(tk.END, r)
                        result_text.config(state=tk.DISABLED)
                        result_text.see("1.0")

                        # 🆕 从 AI 报告解析股票代码 → 加入股票池
                        import re as _re
                        # 格式1: 名称(6位代码) 或 名称（6位代码）
                        for m in _re.finditer(r'([\u4e00-\u9fa5A-Za-z]{2,15})[（(](\d{6})[)）]', r):
                            _add_to_stock_pool(m.group(2), m.group(1), "", "AI推荐", "")
                        # 格式2: 独立的 6 位代码 (开头 6/0/3)
                        for m in _re.finditer(r'\b([603]\d{5})\b', r):
                            code = m.group(1)
                            if code not in _seen_codes:
                                _add_to_stock_pool(code, f"AI未提供名称", "", "AI推荐", "请手动确认名称")
                    win.after(0, _show_result)

                _th.Thread(target=_work, daemon=True).start()
            # 按分类创建checkbox
            row = 0
            for category, options in all_dimensions.items():
                # 分类标题
                category_label = ttk.Label(scrollable_frame, text=f"【{category}】",
                                          font=("TkDefaultFont", 12, "bold"))
                category_label.grid(row=row, column=0, columnspan=5, sticky="w", padx=5, pady=(10, 5))
                row += 1
                # 该分类的选项
                col = 0
                for option_name in options:
                    var = tk.BooleanVar()
                    checkbox_vars[option_name] = var
                    # 为"同花顺情绪指数"添加特殊处理:点击后自动触发AI询问
                    if option_name == "同花顺情绪指数":
                        def make_callback(opt_name, checkbox_var):
                            def on_check():
                                # 当选中时,自动触发AI分析
                                if checkbox_var.get():
                                    # 自动填充问题
                                    condition_text.delete("1.0", tk.END)
                                    condition_text.insert("1.0", "同花顺情绪指数883404的日K,60分钟周期,15分钟周期的情绪判断如何,情绪指数相关的重要指标和分析有哪些,现在如何。")
                                    # 延迟触发AI分析,确保UI已更新
                                    win.after(100, run_ai_analysis)
                            return on_check
                        command = make_callback(option_name, var)
                    else:
                        command = None
                    checkbox = ttk.Checkbutton(
                        scrollable_frame,
                        text=option_name,
                        variable=var,
                        command=command if command else None,
                        width=20
                    )
                    checkbox.grid(row=row, column=col, padx=5, pady=3, sticky="w")
                    col += 1
                    if col >= 5:
                        col = 0
                        row += 1
                if col > 0:
                    row += 1
            # 按钮区域
            button_frame = ttk.Frame(win)
            button_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 12))
            def insert_selected_dimensions():
                """将选中的维度插入到左侧文本框"""
                selected = []
                for option_name, var in checkbox_vars.items():
                    if var.get():
                        selected.append(option_name)
                if not selected:
                    messagebox.showwarning("提示", "请至少选择一个分析维度")
                    return
                # 获取当前活动的左侧文本框
                active_text = self.get_active_text_widget()
                if not active_text:
                    messagebox.showwarning("提示", "请先打开一个文本标签页")
                    return
                # 插入选中的维度
                dimensions_text = "分析条件维度:\n" + "\n".join([f"- {dim}" for dim in selected])
                # 在文本末尾插入
                active_text.insert(tk.END, "\n\n" + dimensions_text + "\n")
                active_text.see(tk.END)
                messagebox.showinfo("成功", f"已插入 {len(selected)} 个分析维度到当前文本标签页")
            def clear_all():
                """清空所有内容"""
                condition_text.delete("1.0", tk.END)
                result_text.config(state=tk.NORMAL)
                result_text.delete("1.0", tk.END)
                result_text.config(state=tk.DISABLED)
                # 取消所有checkbox
                for var in checkbox_vars.values():
                    var.set(False)
            def select_all():
                """全选所有维度"""
                for var in checkbox_vars.values():
                    var.set(True)
            def deselect_all():
                """取消全选"""
                for var in checkbox_vars.values():
                    var.set(False)
            ttk.Button(button_frame, text="插入到左侧", command=insert_selected_dimensions, width=15).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="AI分析", command=run_ai_analysis, width=15).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="全选", command=select_all, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="全不选", command=deselect_all, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="清空", command=clear_all, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="复制结果",
                      command=lambda: self._copy_text_to_clipboard(result_text), width=12).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="添加到咨询",
                      command=lambda: self._add_to_consultation(result_text), width=12).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="添加到警示",
                      command=lambda: self._add_to_warning(result_text), width=12).pack(side=tk.LEFT, padx=5)
            # 窗口控制按钮
            control_btn_frame = ttk.Frame(win)
            control_btn_frame.grid(row=4, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 12))
            def toggle_minimize():
                """切换最小化/恢复"""
                if win._is_minimized:
                    win.geometry(win._original_geometry)
                    win._is_minimized = False
                    minimize_btn.config(text="最小化")
                else:
                    win._original_geometry = win.geometry()
                    win.geometry("200x50")
                    win._is_minimized = True
                    minimize_btn.config(text="恢复")
            def toggle_maximize():
                """切换最大化/恢复"""
                try:
                    # Windows平台使用state('zoomed')
                    if win.state() == 'zoomed':
                        win.state('normal')
                        win.geometry(win._original_geometry)
                        maximize_btn.config(text="最大化")
                    else:
                        win._original_geometry = win.geometry()
                        win.state('zoomed')
                        maximize_btn.config(text="恢复")
                except:
                    # 如果state不支持,尝试使用geometry
                    try:
                        current_geom = win.geometry()
                        if hasattr(win, '_is_maximized') and win._is_maximized:
                            win.geometry(win._original_geometry)
                            win._is_maximized = False
                            maximize_btn.config(text="最大化")
                        else:
                            win._original_geometry = current_geom
                            # 获取屏幕尺寸
                            screen_width = win.winfo_screenwidth()
                            screen_height = win.winfo_screenheight()
                            win.geometry(f"{screen_width}x{screen_height}+0+0")
                            win._is_maximized = True
                            maximize_btn.config(text="恢复")
                    except Exception as e:
                        messagebox.showinfo("提示", f"最大化功能不可用: {e}")
            minimize_btn = ttk.Button(control_btn_frame, text="最小化", command=toggle_minimize, width=10)
            minimize_btn.pack(side=tk.LEFT, padx=5)
            maximize_btn = ttk.Button(control_btn_frame, text="最大化", command=toggle_maximize, width=10)
            maximize_btn.pack(side=tk.LEFT, padx=5)
            ttk.Button(control_btn_frame, text="隐藏", command=win.withdraw, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(control_btn_frame, text="显示", command=win.deiconify, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(control_btn_frame, text="关闭", command=win.destroy, width=10).pack(side=tk.RIGHT, padx=5)
        except Exception as e:
            messagebox.showerror("错误", f"打开一键思考界面失败: {e}")
            import traceback
            traceback.print_exc()


__all__ = ["PipelineMixin"]
