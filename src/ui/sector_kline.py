# -*- coding: utf-8 -*-
"""🏭 板块 K 线窗口 —— 左边成分股列表，右边 K 线联动

入口：板块轮动「🏭 行业实况」表双击某行业。
     · 右侧默认显示「等权合成板块指数」（成分股归一后等权平均，真实日线合成）
     · 左表单点某只股票 → 右侧切换为该股 K 线（红涨绿跌 + MA5/10/20/60 + 成交量）
     · 左表双击某只股票 → 弹出该股票的独立 K 线窗口
数据：新浪行业成分（真实）+ 新浪/腾讯日线（fetch_kline）
"""
from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor

BG = "#FFFFFF"
CARD = "#F5F7FA"
RED = "#D32F2F"
GREEN = "#2E7D32"


def _sym(code):
    c = str(code)
    if c.startswith("sh") or c.startswith("sz"):
        return c
    return ("sh" if c[0] in "65012" else "sz") + c


def _ma(vals, n):
    out, s = [], 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def _fetch_rows(symbol, days=160):
    try:
        from quant.live_sources import fetch_kline
    except ImportError:
        from src.quant.live_sources import fetch_kline
    try:
        return fetch_kline(_sym(symbol), 240, days) or []
    except Exception:
        return []


class SectorKLine:
    def __init__(self, master, code, name, app=None, focus=None, members=None):
        self.app = app
        self.code = code
        self.name = name
        self.focus_sym = focus
        self.pre_members = members
        self._board = None          # 当前选中的同花顺行业板块（含评分）；None=外部新浪行业
        self._board_labels = {}
        self.win = tk.Toplevel(master)
        self.win.title(f"{name} · 板块K线（左边选股，右边联动）")
        self.win.geometry("1240x780+60+40")
        self.win.configure(bg=BG)
        self._build()
        self.win.after(100, self._load_constituents)
        self.win.after(600, self._load_sector_options)

    # ---------- UI ----------
    def _build(self):
        head = tk.Frame(self.win, bg="#0D47A1")
        head.pack(fill="x")
        self.lb_head = tk.Label(head, text=f"🏭 {self.name}", bg="#0D47A1", fg="white",
                                font=("", 14, "bold"))
        self.lb_head.pack(side="left", padx=10, pady=6)
        self.lb_info = tk.Label(head, text="统计窗口快速浏览：单击看单股，双击开独立K线",
                                bg="#0D47A1", fg="#BBDEFB", font=("", 9))
        self.lb_info.pack(side="right", padx=10)
        tk.Button(head, text="📊 板块指数", command=self._back_to_board_index,
                  relief="flat", bg="#1565C0", fg="white",
                  font=("", 9, "bold")).pack(side="right", padx=(0, 8))

        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)

        left = tk.Frame(body, bg=CARD, width=340)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.nb_left = ttk.Notebook(left)
        self.nb_left.pack(fill="both", expand=True)

        # ① 板块成分股（顶部可选板块）
        t1 = tk.Frame(self.nb_left, bg=CARD)
        self.nb_left.add(t1, text="🏭 成分股")
        sbar = tk.Frame(t1, bg=CARD)
        sbar.pack(fill="x", padx=4, pady=(4, 0))
        tk.Label(sbar, text="板块", bg=CARD, fg="#546E7A",
                 font=("", 9)).pack(side="left")
        self.sv_sector = tk.StringVar(value=self.name)
        self.cb_sector = ttk.Combobox(sbar, textvariable=self.sv_sector,
                                      state="readonly", width=16, font=("", 10))
        self.cb_sector.pack(side="left", padx=4, fill="x", expand=True)
        self.cb_sector.bind("<<ComboboxSelected>>", self._on_sector_change)
        tf1 = tk.Frame(t1, bg=CARD)
        tf1.pack(fill="both", expand=True)
        cols = ("name", "pct", "amt")
        self.tv = ttk.Treeview(tf1, columns=cols, show="headings", height=32)
        for c, t, w in (("name", "成分股", 150), ("pct", "涨跌%", 66), ("amt", "成交额亿", 74)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        sb = ttk.Scrollbar(tf1, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        sb.pack(side="right", fill="y", pady=4)
        self.tv.tag_configure("up", foreground=RED)
        self.tv.tag_configure("dn", foreground=GREEN)
        self.tv.bind("<<TreeviewSelect>>", self._on_pick)
        self.tv.bind("<Double-1>", self._on_double)

        # ②-⑤ 持股 / 大基金 / 妖股 / 主线（每个 Tab 都是个股列表，点击联动右侧）
        self.tv_hold = self._make_stock_tab("💼 持股", self._load_hold_pool,
                                            editable=True)
        self.tv_big = self._make_stock_tab("🏛 大基金", self._load_bigfund_pool)
        self.tv_yg = self._make_stock_tab("🐉 妖股", lambda: self._load_archive_pool("妖股"))
        self.tv_ml = self._make_stock_tab("🧭 主线", lambda: self._load_archive_pool("主线"))

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.nb_right = ttk.Notebook(right)
        self.nb_right.pack(fill="both", expand=True)
        tab_k = tk.Frame(self.nb_right, bg=BG)
        self.nb_right.add(tab_k, text="📈 K线")
        self.chart = tk.Frame(tab_k, bg=BG)
        self.chart.pack(fill="both", expand=True)
        try:
            try:
                from ui.sector_stock_tabs import ExtraTabs
            except ImportError:
                from src.ui.sector_stock_tabs import ExtraTabs
            self.extra = ExtraTabs(self.nb_right, app=self.app)
        except Exception as e:
            self.extra = None
            print(f"[板块窗口] 附加 Tab 构建失败: {e}", flush=True)

        self.status = tk.Label(self.win, text="加载中…", bg="#ECEFF1", fg="#45564A",
                               anchor="w", font=("", 9))
        self.status.pack(fill="x", side="bottom")

    # ---------- 左侧其它 Tab：持股 / 大基金 / 妖股 / 主线 ----------
    def _make_stock_tab(self, title, loader, editable=False):
        fr = tk.Frame(self.nb_left, bg=CARD)
        self.nb_left.add(fr, text=title)
        bar = tk.Frame(fr, bg=CARD)
        bar.pack(fill="x", padx=4, pady=(4, 0))
        tv = ttk.Treeview(fr, columns=("n", "c"), show="headings", height=30)
        tv.heading("n", text="名称")
        tv.heading("c", text="代码")
        tv.column("n", width=180, anchor="w")
        tv.column("c", width=80, anchor="center")
        sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        sb.pack(side="right", fill="y", pady=4)
        tv.bind("<<TreeviewSelect>>", lambda _e, t=tv: self._on_pool_pick(t))
        tv.bind("<Double-1>", lambda _e, t=tv: self._on_pool_double(t))

        def _fill():
            try:
                picks = loader() or []
            except Exception as e:  # noqa: BLE001
                print(f"[板块窗口] {title} 名单加载失败: {e}", flush=True)
                picks = []
            tv.delete(*tv.get_children())
            if not picks:
                tip = "点 ➕ 添加" if editable else "点 🔄 重载名单"
                tv.insert("", "end", iid=f"{title}:empty",
                          values=(f"{title[2:]} 暂无名单", tip))
                return
            for code, name in picks:
                c = str(code).zfill(6)
                tv.insert("", "end", iid=f"{title}:{c}", values=(name or c, c))

        if editable:
            self._hold_toolbar(bar, tv, _fill)
        else:
            tk.Button(bar, text="🔄 重载名单", command=_fill, relief="flat",
                      bg="#ECEFF1", fg="#37474F",
                      font=("", 9)).pack(side="left")
        self.win.after(400, _fill)
        return tv

    # ---------- 💼 持股：增 / 删 / 改（写回主程序 holding_stocks） ----------
    def _hold_toolbar(self, bar, tv, refresh):
        """持股 Tab 工具条：➕添加 ✏修改 🗑删除 🔄重载（保存到配置文件）"""
        for txt, bg, cmd in (("➕ 添加", "#2E7D32", lambda: self._hold_edit(None, refresh)),
                             ("✏ 修改", "#1565C0", lambda: self._hold_edit(tv, refresh)),
                             ("🗑 删除", "#C62828", lambda: self._hold_delete(tv, refresh)),
                             ("🔄 重载", "#ECEFF1", refresh)):
            tk.Button(bar, text=txt, command=cmd, relief="flat", bg=bg,
                      fg="white" if bg != "#ECEFF1" else "#37474F",
                      font=("", 9, "bold"), padx=6).pack(side="left", padx=(0, 4))

    def _hold_list(self):
        lst = getattr(self.app, "holding_stocks", None) if self.app else None
        if lst is None and self.app is not None:
            lst = [None] * 80
            try:
                self.app.holding_stocks = lst
            except Exception:
                return None
        return lst

    @staticmethod
    def _parse_hold(text):
        """'拓普集团,601689' / '601689 拓普集团' → (code, name)"""
        parts = [p for p in re.split(r"[,，、\s]+", (text or "").strip()) if p]
        if not parts:
            return None
        code = ""
        names = []
        for p in parts:
            q = p.zfill(6)
            if len(q) == 6 and q.isdigit() and not code:
                code = q
            else:
                names.append(p)
        if not code:
            return None
        return code, (names[0] if names else code)

    def _hold_resolve_name(self, code, name):
        """没填名称时，尝试用本地股票名缓存补全；失败就用代码"""
        if name and name != code:
            return name
        try:
            try:
                from logic.stock_names import get_stock_name_by_code as _gname
            except ImportError:
                from src.logic.stock_names import get_stock_name_by_code as _gname
            nm = _gname(code)
            return nm or code
        except Exception:
            return code

    def _hold_edit(self, tv, refresh):
        from tkinter import simpledialog
        lst = self._hold_list()
        if lst is None:
            return
        idx, init = None, ""
        if tv is not None:
            sel = tv.selection()
            if not sel:
                return
            code = str(sel[0]).split(":")[-1]
            if len(code) != 6:
                return
            for i, h in enumerate(lst):
                if h and str(h[1]).zfill(6) == code:
                    idx, init = i, f"{h[0]},{h[1]}"
                    break
        text = simpledialog.askstring(
            "持仓股", "输入「名称,代码」（如 拓普集团,601689）：",
            initialvalue=init, parent=self.win)
        if not text:
            return
        parsed = self._parse_hold(text)
        if not parsed:
            from tkinter import messagebox
            messagebox.showwarning("持仓股", "请填写 6 位股票代码", parent=self.win)
            return
        code, name = parsed
        name = self._hold_resolve_name(code, name)
        if idx is None:
            slot = next((i for i, h in enumerate(lst) if not h), None)
            if slot is None:
                lst.append((name, code))
            else:
                lst[slot] = (name, code)
        else:
            lst[idx] = (name, code)
        self._save_holdings()
        refresh()

    def _hold_delete(self, tv, refresh):
        from tkinter import messagebox
        lst = self._hold_list()
        if lst is None:
            return
        sel = tv.selection()
        if not sel:
            return
        code = str(sel[0]).split(":")[-1]
        if len(code) != 6:
            return
        for i, h in enumerate(lst):
            if h and str(h[1]).zfill(6) == code:
                if not messagebox.askyesno("删除持仓股", f"删除 {h[0]}({code})？",
                                           parent=self.win):
                    return
                lst[i] = None
                break
        self._save_holdings()
        refresh()

    def _save_holdings(self):
        """写回 ai_config_manager 的 holding_stocks 并落盘（与仓位 Tab 一致）"""
        lst = self._hold_list() or []
        data = []
        for i, h in enumerate(lst):
            if not h:
                continue
            try:
                nm, cd = str(h[0] or ""), str(h[1] or "").zfill(6)
            except Exception:
                continue
            if nm or cd:
                data.append({"index": i, "stock_name": nm, "stock_code": cd})
        mgr = getattr(self.app, "ai_config_manager", None)
        if mgr is None:
            print("[持仓] 未找到 ai_config_manager，仅在内存生效", flush=True)
            return
        try:
            mgr.config["holding_stocks"] = data
            mgr.save_config()
            print(f"[持仓] 已保存 {len(data)} 只", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[持仓] 保存失败: {e}", flush=True)

    def _load_hold_pool(self):
        try:
            try:
                from ui.hf_participation import _load_holdings
            except ImportError:
                from src.ui.hf_participation import _load_holdings
            return _load_holdings(self.app)
        except Exception:
            return []

    def _load_bigfund_pool(self):
        try:
            try:
                from ui.tab_bigfund import GROUPS
            except ImportError:
                from src.ui.tab_bigfund import GROUPS
        except Exception:
            return []
        out, seen = [], set()
        for g in GROUPS:
            for nm, code in (g.get("stocks") or []):
                c = str(code).zfill(6)
                if len(c) == 6 and c.isdigit() and c not in seen:
                    seen.add(c)
                    out.append((c, nm))
        return out

    def _load_archive_pool(self, key):
        try:
            try:
                from ui.hf_participation import _load_archive
            except ImportError:
                from src.ui.hf_participation import _load_archive
            items = _load_archive(key) or []
        except Exception as e:  # noqa: BLE001
            print(f"[板块窗口] {key} 库存读取失败: {e}", flush=True)
            return []
        out, seen = [], set()
        for it in items:
            # _load_archive 返回 (code, name) 元组；这里兼容 dict 写法
            if isinstance(it, dict):
                code, name = it.get("code"), it.get("name")
            elif isinstance(it, (tuple, list)) and len(it) >= 2:
                code, name = it[0], it[1]
            else:
                continue
            c = str(code or "").zfill(6)
            if len(c) == 6 and c.isdigit() and c not in seen:
                seen.add(c)
                out.append((c, str(name or c)))
        return out

    def _on_pool_pick(self, tv):
        sel = tv.selection()
        if not sel:
            return
        code = str(sel[0]).split(":")[-1]
        name = str(tv.item(sel[0], "values")[0])
        if len(code) != 6:
            return
        self.show_symbol(("sh" if code[0] in "65012" else "sz") + code, name)

    def _on_pool_double(self, tv):
        """持股/大基金/妖股/主线：双击 → 独立K线窗口（与成分股 Tab 一致）"""
        sel = tv.selection()
        if not sel:
            return
        code = str(sel[0]).split(":")[-1]
        if len(code) != 6:
            return
        name = str(tv.item(sel[0], "values")[0])
        sym = ("sh" if code[0] in "65012" else "sz") + code
        show_stock_kline(self.win, sym, name, app=self.app)

    def show_symbol(self, sym, name=""):
        """显示任意个股（不在成分股表里时直接取数画图）"""
        self.focus_sym = sym
        try:
            if self.tv.exists(sym):
                self.tv.selection_set(sym)
                self.tv.see(sym)
                return
        except Exception:
            pass

        def _job():
            rows = _fetch_rows(sym, 160)
            self.win.after(0, lambda: self._paint_stock(sym, name or sym, rows))

        threading.Thread(target=_job, daemon=True).start()

    # ---------- 板块选择（同花顺行业，含半导体；按近 2 年综合评分降序） ----------
    def _rank_mod(self):
        try:
            import quant.board_rank as br
        except ImportError:
            import src.quant.board_rank as br
        return br

    def _load_sector_options(self):
        self.status.configure(text="正在加载板块目录（同花顺行业 90 个，含半导体）…")

        def _job():
            boards, ranked = [], False
            br = None
            try:
                br = self._rank_mod()
                quick = br.ths_boards() or []
            except Exception as e:  # noqa: BLE001
                print(f"[板块窗口] 板块目录读取失败: {e}", flush=True)
                quick = []
            if quick:
                try:
                    self.win.after(0, lambda: self._apply_boards(quick, False))
                except Exception:  # noqa: BLE001
                    pass
            try:
                boards = (br.board_list() if br else []) or []
            except Exception as e:  # noqa: BLE001
                print(f"[板块窗口] 综合评分读取失败: {e}", flush=True)
                boards = []
            if not boards and not quick:
                self._fallback_sina_options()
                return
            if boards:
                try:
                    self.win.after(0, lambda: self._apply_boards(boards, True))
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=_job, daemon=True).start()

    def _apply_boards(self, boards, ranked):
        """填充下拉：ranked=True 时按综合评分排序并显示分数"""
        cur_name, cur_code = self.name, self.code
        labels, mp = [], {}
        # 当前板块若不在榜内（例如从板块轮动双击新浪行业打开），置顶保留
        if not any(b.get("name") == cur_name for b in boards):
            ext = {"name": cur_name, "code": cur_code, "source": "sina", "score": None}
            boards = [ext] + list(boards)
        for b in boards:
            score = b.get("score")
            lb = f'{b["name"]} · {score:.0f}分' if (ranked and score is not None) else b["name"]
            labels.append(lb)
            mp[lb] = b
        self._board_labels = mp
        self._sectors = {b["name"]: b.get("code") for b in boards}
        try:
            self.cb_sector.configure(values=labels)
        except Exception:  # noqa: BLE001
            return
        hit = next((lb for b, lb in zip(boards, labels) if b.get("name") == cur_name), None)
        if hit:
            self.sv_sector.set(hit)
            self._board = mp.get(hit) if mp.get(hit, {}).get("source") == "ths" else None
        elif ranked and labels:
            self.sv_sector.set(labels[0])
        if ranked:
            self.status.configure(
                text=f"✅ {len(boards)} 个板块已按近 2 年综合评分降序（动量30% 资金20% 基金15% "
                     f"热钱20% 热点15%）｜切换板块即看该板块指数与成分股")
            self.lb_info.configure(text="板块下拉＝近2年综合评分排名（含半导体等新行业）")

    def _fallback_sina_options(self):
        """兜底：同花顺不可用时退回新浪行业（老分类）"""
        try:
            try:
                from ui.tab_flow_race import fetch_sina_industries
            except ImportError:
                from src.ui.tab_flow_race import fetch_sina_industries
            inds = fetch_sina_industries() or []
        except Exception:  # noqa: BLE001
            inds = []

        def _apply():
            boards = [{"name": str(x["name"]), "code": str(x["code"]), "source": "sina"}
                      for x in inds if x.get("name") and x.get("code")]
            if boards:
                self._apply_boards(boards, False)
                self.status.configure(text="⚠ 同花顺板块不可用，已退回新浪行业（老分类，无半导体）")

        try:
            self.win.after(0, _apply)
        except Exception:  # noqa: BLE001
            pass

    def _on_sector_change(self, _e=None):
        label = self.sv_sector.get()
        b = (getattr(self, "_board_labels", {}) or {}).get(label)
        if not b:
            return
        self._board = b if b.get("source") == "ths" else None
        self.name = b.get("name") or ""
        self.code = b.get("code") or ""
        self.pre_members = None
        self.focus_sym = None
        try:
            self.lb_head.configure(text=f'🏭 {self.name}')
            self.win.title(f"{self.name} · 板块K线（左边选股，右边联动）")
        except Exception:  # noqa: BLE001
            pass
        self.members = []
        self.tv.delete(*self.tv.get_children())
        if self._board:
            if b.get("score") is not None:
                try:
                    self.status.configure(text=self._rank_mod().score_text(b))
                except Exception:  # noqa: BLE001
                    pass
            self._draw_board_index_async()
        self._load_constituents()

    # ---------- 数据 ----------
    def _load_constituents(self):
        if self.pre_members:
            # 外部（板块轮动成分股面板）已带数据，直接用，避免重复取数
            self._render_constituents(list(self.pre_members))
            return

        if getattr(self, "_board", None):
            self.status.configure(text=f"正在加载 {self.name} 成分股…")

            def _job():
                rows, note = [], ""
                try:
                    rows, note = self._rank_mod().board_members(self._board)
                except Exception as e:  # noqa: BLE001
                    note = f"成分股取数失败: {e}"
                self.win.after(0, lambda: self._render_constituents(rows, note))
            threading.Thread(target=_job, daemon=True).start()
            return

        def _job():
            try:
                try:
                    from ui.tab_flow_race import fetch_industry_constituents
                except ImportError:
                    from src.ui.tab_flow_race import fetch_industry_constituents
                rows = fetch_industry_constituents(self.code, num=200)
            except Exception:  # noqa: BLE001
                rows = []
            self.win.after(0, lambda: self._render_constituents(rows))
        threading.Thread(target=_job, daemon=True).start()

    def _render_constituents(self, rows, note=""):
        self.members = rows
        self.tv.delete(*self.tv.get_children())
        for r in rows:
            amt = r["amt"] if "amt" in r else (r.get("amount") or 0) / 1e8
            self.tv.insert("", "end", iid=r["symbol"], values=(
                f"{r['name']} {r['code']}", f"{r['pct']:+.2f}",
                f"{amt:.1f}"),
                tags=("up" if r["pct"] >= 0 else "dn",))
        src = f"｜{note}" if note else ""
        score_txt = ""
        b = getattr(self, "_board", None)
        if b and b.get("score") is not None:
            p = b.get("parts") or {}
            score_txt = (f"｜近2年综合评分 {b['score']:.0f}（动量{p.get('动量', 0):.0f} "
                         f"资金{p.get('资金', 0):.0f} 基金{p.get('基金', 0):.0f} "
                         f"热钱{p.get('热钱', 0):.0f} 热点{p.get('热点', 0):.0f}）")
        if rows:
            self.status.configure(text=f"✅ {self.name}：{len(rows)} 只成分股{src}{score_txt}")
        else:
            self.status.configure(text=f"⚠ {self.name}：{note or '成分股暂无数据'}{score_txt}")
        if self.focus_sym:
            # 带焦点打开时直接显示该股 K 线，不再覆盖为板块指数
            try:
                if self.tv.exists(self.focus_sym):
                    self.tv.selection_set(self.focus_sym)
                    self.tv.see(self.focus_sym)
            except Exception:  # noqa: BLE001
                pass
        elif rows and not getattr(self, "_board", None):
            self._draw_sector_index()

    def focus(self, symbol, name=""):
        """外部联动：选中并显示某只成分股"""
        self.focus_sym = symbol
        try:
            if self.tv.exists(symbol):
                self.tv.selection_set(symbol)
                self.tv.see(symbol)
                return
        except Exception:
            pass
        self._on_pick()

    # ---------- 板块指数（同花顺真实板块指数日线） ----------
    def _draw_board_index_async(self):
        b = getattr(self, "_board", None)
        if not b:
            return
        nm = b.get("name") or self.name
        self.status.configure(text=f"正在加载 {nm} 板块指数（同花顺真实日线）…")

        def _job():
            rows = []
            try:
                rows = self._rank_mod().board_kline(nm, 200) or []
            except Exception as e:  # noqa: BLE001
                print(f"[板块窗口] {nm} 板块指数取数失败: {e}", flush=True)
            self.win.after(0, lambda: self._paint_board(b, rows))

        threading.Thread(target=_job, daemon=True).start()

    def _paint_board(self, b, rows):
        nm = b.get("name") or self.name
        if not rows or len(rows) < 20:
            # 板块指数拿不到时退回「成分股等权合成」
            if self.members:
                self._draw_sector_index()
            else:
                self.status.configure(text=f"❌ {nm} 板块指数取数失败")
            return
        rows = rows[-160:]
        cl = [float(r["close"]) for r in rows]
        dates = [str(r["day"])[:10] for r in rows]
        fig, ax1, ax2 = self._new_fig()
        import matplotlib
        for i, r in enumerate(rows):
            o, c = float(r["open"]), float(r["close"])
            h, l = float(r["high"]), float(r["low"])
            col = RED if c >= o else GREEN
            ax1.plot([i, i], [l, h], color=col, lw=0.7)
            ax1.add_patch(matplotlib.patches.Rectangle(
                (i - 0.32, min(o, c)), 0.64, max(abs(c - o), 1e-6 * c),
                color=col, lw=0))
        for n, col in ((5, "#616161"), (10, "#1565C0"), (20, "#EF6C00"), (60, "#6A1B9A")):
            ma = _ma(cl, n)
            ax1.plot(range(len(ma)), [v if v else float("nan") for v in ma],
                     lw=1.0, color=col, label=f"MA{n}")
        score = b.get("score")
        title = f"{nm} 板块指数 · 近2年综合评分 {score:.0f}（第{b.get('rank', '-')}名）" \
            if score is not None else f"{nm} 板块指数"
        ax1.set_title(title, fontsize=11, loc="left")
        ax1.legend(loc="lower left", fontsize=8, frameon=False, ncol=4)
        ax1.grid(alpha=0.25, linestyle=":")
        amts = [float(r.get("amount") or 0) / 1e8 for r in rows]
        cols = [RED if float(r["close"]) >= float(r["open"]) else GREEN for r in rows]
        ax2.bar(range(len(amts)), amts, color=cols, width=0.7)
        ax2.set_ylabel("成交额(亿)", fontsize=8)
        self._set_xticks(ax2, dates)
        self.canvas.draw_idle()
        last, prev = cl[-1], cl[-2]
        chg = (last / prev - 1) * 100 if prev else 0
        try:
            sub = self._rank_mod().score_text(b)
        except Exception:  # noqa: BLE001
            sub = ""
        self.status.configure(text=f"✅ {nm} 板块指数 {last:.2f}（{chg:+.2f}%）｜{sub}")

    def _back_to_board_index(self):
        """顶部「📊 板块指数」按钮：从个股 K 线切回板块指数"""
        if getattr(self, "_board", None):
            self._draw_board_index_async()
        elif self.members:
            self._draw_sector_index()
        else:
            self.status.configure(text="当前板块无指数数据")

    # ---------- 板块等权合成指数 ----------
    def _draw_sector_index(self):
        top = [r for r in (getattr(self, "members", []) or [])][:28]

        def _job():
            series = {}
            with ThreadPoolExecutor(max_workers=8) as ex:
                for r, rows in zip(top, ex.map(lambda x: _fetch_rows(x["symbol"]), top)):
                    if len(rows) >= 30:
                        series[r["symbol"]] = rows
            if not series:
                self.win.after(0, lambda: self.status.configure(
                    text="❌ 成分股日线取数失败，可单击左侧个股查看单股K线"))
                return
            # 以最短长度对齐
            n = min(len(v) for v in series.values())
            n = min(n, 120)
            dates = [str(series[list(series)[0]][-n + i]["day"])[:10] for i in range(n)]
            idx, vol = [], []
            for i in range(n):
                acc = 0.0
                vsum = 0.0
                for rows in series.values():
                    seg = rows[-n:]
                    base = float(seg[0]["close"]) or 1.0
                    acc += float(seg[i]["close"]) / base
                    vsum += float(seg[i].get("volume") or 0)
                idx.append(acc / len(series) * 100)
                vol.append(vsum / 1e8)
            self.win.after(0, lambda: self._paint_index(dates, idx, vol))

        threading.Thread(target=_job, daemon=True).start()
        self.status.configure(text=f"正在合成 {self.name} 等权指数（{len(top)} 只成分股）…")

    def _paint_index(self, dates, idx, vol):
        fig, ax1, ax2 = self._new_fig()
        ax1.plot(range(len(idx)), idx, color="#1565C0", lw=1.6, label="等权指数")
        for n, col in ((20, "#EF6C00"), (60, "#6A1B9A")):
            ma = _ma(idx, n)
            ax1.plot(range(len(ma)), [v if v else float("nan") for v in ma],
                     color=col, lw=1.1, label=f"MA{n}")
        ax1.set_title(f"{self.name} · 等权合成板块指数（成分股归一平均）", fontsize=11, loc="left")
        ax1.legend(loc="lower left", fontsize=8, frameon=False, ncol=4)
        ax1.grid(alpha=0.25, linestyle=":")
        ax2.bar(range(len(vol)), vol, color="#90A4AE", width=0.7)
        ax2.set_ylabel("成交量(亿)", fontsize=8)
        self._set_xticks(ax2, dates)
        self.canvas.draw_idle()
        self.status.configure(text=f"✅ {self.name} 等权指数 · {len(dates)} 个交易日"
                                   f"（{dates[0]} ~ {dates[-1]}）｜单击左侧个股看单股K线")

    # ---------- 单股 ----------
    def _on_pick(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        sym = sel[0]
        rec = next((r for r in (self.members or []) if r["symbol"] == sym), None)
        name = rec["name"] if rec else sym
        self.status.configure(text=f"正在加载 {name} K线…")

        def _job():
            rows = _fetch_rows(sym, 160)
            self.win.after(0, lambda: self._paint_stock(sym, name, rows))
        threading.Thread(target=_job, daemon=True).start()

    def _paint_stock(self, sym, name, rows):
        if not rows or len(rows) < 5:
            self.status.configure(text=f"❌ {name} 日线取数失败")
            return
        rows = rows[-120:]
        fig, ax1, ax2 = self._new_fig()
        cl = [float(r["close"]) for r in rows]
        for i, r in enumerate(rows):
            o, c = float(r["open"]), float(r["close"])
            h, l = float(r["high"]), float(r["low"])
            col = RED if c >= o else GREEN
            ax1.plot([i, i], [l, h], color=col, lw=0.7)
            ax1.add_patch(__import__("matplotlib").patches.Rectangle(
                (i - 0.32, min(o, c)), 0.64, max(abs(c - o), 1e-6 * c),
                color=col, lw=0))
        for n, col in ((5, "#616161"), (10, "#1565C0"),
                       (20, "#EF6C00"), (60, "#6A1B9A")):
            ma = _ma(cl, n)
            ax1.plot(range(len(ma)), [v if v else float("nan") for v in ma],
                     lw=1.0, color=col, label=f"MA{n}")
        # ENE(25,6,6) 轨道：与「📐 ENE 轨道交易工作台」同口径
        mid = _ma(cl, 25)
        up = [(m * 1.06 if m else None) for m in mid]
        dn = [(m * 0.94 if m else None) for m in mid]
        ax1.plot(range(len(up)), [v if v else float("nan") for v in up],
                 color="#AD1457", lw=1.1, ls="--", label="ENE上轨")
        ax1.plot(range(len(mid)), [v if v else float("nan") for v in mid],
                 color="#FFA726", lw=1.1, label="ENE中轨")
        ax1.plot(range(len(dn)), [v if v else float("nan") for v in dn],
                 color="#6A1B9A", lw=1.1, ls=":", label="ENE下轨")
        ax1.set_title(f"{name} {sym} · 日K + ENE(25,6,6)", fontsize=11, loc="left")
        ax1.legend(loc="lower left", fontsize=8, frameon=False, ncol=4)
        ax1.grid(alpha=0.25, linestyle=":")
        dates = [str(r["day"])[:10] for r in rows]
        vols = [float(r.get("volume") or 0) / 1e8 for r in rows]
        cols = [RED if float(r["close"]) >= float(r["open"]) else GREEN for r in rows]
        ax2.bar(range(len(vols)), vols, color=cols, width=0.7)
        ax2.set_ylabel("成交量(亿)", fontsize=8)
        self._set_xticks(ax2, dates)
        self.canvas.draw_idle()
        last = cl[-1]
        chg = (last / cl[-2] - 1) * 100 if len(cl) > 1 else 0
        e_up, e_dn, e_mid = up[-1], dn[-1], mid[-1]
        pos = "数据不足"
        if e_up and e_dn and e_mid:
            if last < e_dn:
                pos = f"跌破 ENE 下轨 {e_dn:.2f}（超跌观察）"
            elif last <= e_dn * 1.01:
                pos = f"贴 ENE 下轨 {e_dn:.2f}（观察买点）"
            elif last >= e_up * 1.02:
                pos = f"远高于 ENE 上轨 {e_up:.2f}（强势/过热）"
            elif last >= e_up * 0.99:
                pos = f"贴 ENE 上轨 {e_up:.2f}（观察卖点）"
            else:
                pos = f"ENE 中轨 {e_mid:.2f} 附近（轨道内运行）"
        self.status.configure(text=f"✅ {name}（{sym}）最新 {last:.2f}  {chg:+.2f}%｜{pos}"
                                   f"｜单击左侧其他成分股可联动")
        # 右侧附加 Tab：融资 / 一目均衡 / 生态位 / 资讯
        try:
            if getattr(self, "extra", None):
                self.extra.load(sym, name, rows)
        except Exception as e:
            print(f"[板块窗口] 附加 Tab 渲染失败: {e}", flush=True)

    def _on_double(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        sym = sel[0]
        rec = next((r for r in (self.members or []) if r["symbol"] == sym), None)
        show_stock_kline(self.win, sym, rec["name"] if rec else sym, app=self.app)

    # ---------- 画布工具 ----------
    def _new_fig(self):
        for w in self.chart.winfo_children():
            w.destroy()
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        matplotlib.rcParams["font.sans-serif"] = ["PingFang SC", "STHeiti", "Heiti TC"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        fig = Figure(figsize=(8.6, 6.4), dpi=120, facecolor=BG)
        gs = fig.add_gridspec(2, 1, height_ratios=[3.2, 1], hspace=0.12,
                              left=0.07, right=0.98, top=0.94, bottom=0.08)
        ax1 = fig.add_subplot(gs[0])
        ax2 = fig.add_subplot(gs[1], sharex=ax1)
        for ax in (ax1, ax2):
            ax.set_facecolor("#FFFFFF")
            for sp in ax.spines.values():
                sp.set_color("#CFD8DC")
        canvas = FigureCanvasTkAgg(fig, master=self.chart)
        canvas.get_tk_widget().pack(fill="both", expand=True)
        self.fig, self.ax1, self.ax2, self.canvas = fig, ax1, ax2, canvas
        return fig, ax1, ax2

    @staticmethod
    def _set_xticks(ax, dates):
        step = max(1, len(dates) // 8)
        ax.set_xticks(range(0, len(dates), step))
        ax.set_xticklabels([dates[i][5:] for i in range(0, len(dates), step)],
                           fontsize=7, rotation=0)


def show_sector_kline(master, code, name, app=None, focus=None, members=None):
    return SectorKLine(master, code, name, app=app, focus=focus, members=members)


def show_stock_kline(master, symbol, name, app=None):
    """独立个股 K 线窗口（板块窗口里双击成分股时调用）"""
    win = tk.Toplevel(master)
    win.title(f"{name} {symbol} · 日K")
    win.geometry("1000x680+120+80")
    win.configure(bg=BG)
    holder = tk.Frame(win, bg=BG)
    holder.pack(fill="both", expand=True)
    st = tk.Label(win, text="加载中…", bg="#ECEFF1", fg="#45564A", anchor="w", font=("", 9))
    st.pack(fill="x", side="bottom")

    helper = SectorKLine.__new__(SectorKLine)
    helper.chart = holder
    helper.status = st

    def _job():
        rows = _fetch_rows(symbol, 160)
        def _paint():
            if not rows or len(rows) < 5:
                st.configure(text="❌ 日线取数失败")
                return
            helper._paint_stock(symbol, name, rows)
            st.configure(text=f"✅ {name} {symbol} 日K（红涨绿跌）")
        win.after(0, _paint)

    threading.Thread(target=_job, daemon=True).start()
    return win
