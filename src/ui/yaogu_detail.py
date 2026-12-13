# -*- coding: utf-8 -*-
"""🐉 妖股详情：左侧近几日妖股存档 + 右侧K线

- 左侧来自 yaogu_history（每次扫描自动落库）：日期/板数/评分/角色/强弱/
  偏好游资/特征/逻辑/财经日历。
- 右侧内嵌日K线（含一目均衡等），不再挂情绪气候控件。
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ui import yaogu_profile as yp


class YaoguDetail:
    def __init__(self, parent, code, name):
        self.code, self.name = str(code), str(name)
        self.win = tk.Toplevel(parent)
        self.win.title(f"🐉 妖股详情 — {self.name} {self.code}")
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.geometry("1500x900")
        self.win.configure(bg="#0b1220")
        self._build()
        self._load_rows()
        self._switch(self.code, self.name)


    # ══════════ UI ══════════
    def _build(self):
        bar = tk.Frame(self.win, bg="#132033")
        bar.pack(fill=tk.X)
        self.lbl_title = tk.Label(bar, text="", bg="#132033", fg="#ffd54f",
                                  font=("", 15, "bold"))
        self.lbl_title.pack(side=tk.LEFT, padx=10, pady=6)
        tk.Button(bar, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=self.close).pack(side=tk.RIGHT, padx=8)

        pw = tk.PanedWindow(self.win, orient=tk.HORIZONTAL, sashwidth=6,
                            bg="#0b1220", bd=0)
        pw.pack(fill=tk.BOTH, expand=True)

        # ── 左侧：妖股历史 ──
        left = tk.Frame(pw, bg="#0d1117")
        pw.add(left, minsize=420)
        tk.Label(left, text="🐉 近 7 日妖股存档 · 双击切换", bg="#0d1117",
                 fg="#ffd54f", font=("", 12, "bold"),
                 anchor="w").pack(fill=tk.X, padx=6, pady=(6, 2))
        cols = ("date", "name", "boards", "score", "role", "strength")
        self.tv = ttk.Treeview(left, columns=cols, show="headings")
        for c, t, w in (("date", "日期", 84), ("name", "名称", 90),
                        ("boards", "板数", 48), ("score", "评分", 50),
                        ("role", "角色", 96), ("strength", "强弱", 52)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv.pack(fill=tk.BOTH, expand=True, padx=(4, 0))
        self.tv.tag_configure("cur", background="#1f3a5f", foreground="white")
        self.tv.bind("<Double-1>", self._on_pick)
        self.txt = tk.Text(left, height=9, wrap=tk.WORD, bg="#111a26",
                           fg="#cfd8dc", font=("", 11), bd=0)
        self.txt.pack(fill=tk.X, padx=6, pady=(4, 6))
        self.txt.config(state=tk.DISABLED)

        # ── 右侧 ──
        right = tk.Frame(pw, bg="#0b1220")
        pw.add(right, minsize=720)
        self.kf = tk.Frame(right, bg="#0b1220")
        self.kf.pack(fill=tk.BOTH, expand=True)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    # ══════════ 数据 ══════════
    def _load_rows(self):
        rows = yp.load_recent(7, 300)
        self.names = {}
        self.tv.delete(*self.tv.get_children())
        for r in rows:
            self.names[str(r["code"])] = r["name"]
            self.tv.insert("", tk.END, iid=f"{r['date']}|{r['code']}",
                           values=(r["date"], r["name"], r["boards"],
                                   f"{r['score']:.0f}", r["role"],
                                   r["strength"]))
        if not rows:
            self.tv.insert("", tk.END, values=("—", "暂无存档", "—", "—",
                                               "请先扫描一次", "—"))

    def _on_pick(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        try:
            _d, code = sel[0].split("|", 1)
        except Exception:
            return
        self._switch(code, self.names.get(code, code))

    def _switch(self, code, name):
        self.code, self.name = str(code), str(name)
        self.lbl_title.config(text=f"🐉 {self.name} {self.code}")
        rows = yp.rows_for(self.code, 7)
        cur = rows[0] if rows else None
        p = cur or {"score": 50, "role": "—", "strength": "—",
                    "hotmoney": "—", "logic": "—", "features": "—",
                    "calendar": "—", "industry": "—"}
        self._show_text(p, rows)
        # K线
        try:
            from ui.high_low_swing import _quick_open_daily_kline
            _quick_open_daily_kline(self.win, self.code, self.name,
                                    embed_frame=self.kf)
        except Exception as e:
            print(f"[妖股详情] K线加载失败: {e}", flush=True)
        for iid in self.tv.get_children():
            if iid.endswith("|" + self.code):
                self.tv.selection_set(iid)
                self.tv.see(iid)

    def _show_text(self, p, rows):
        lines = [f"角色：{p.get('role', '—')}　强弱：{p.get('strength', '—')}",
                 f"评分：{float(p.get('score', 0)):.0f}",
                 f"特征：{p.get('features', '—')}",
                 f"偏好资金：{p.get('hotmoney', '—')}",
                 f"财经日历：{p.get('calendar', '—')}",
                 f"入选逻辑：{p.get('logic', '—')}"]
        if len(rows) > 1:
            lines.append("近日：" + "、".join(
                f"{r['date'][5:]}({r['boards']}板/{r['score']:.0f}分)"
                for r in rows[:5]))
        self.txt.config(state=tk.NORMAL)
        self.txt.delete("1.0", tk.END)
        self.txt.insert("1.0", "\n".join(lines))
        self.txt.config(state=tk.DISABLED)

    # ══════════ 关闭 ══════════
    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


_INST = {}


def show_yaogu_detail(parent, code, name):
    key = str(code)
    old = _INST.get(key)
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            return old
    except Exception:
        pass
    d = YaoguDetail(parent, code, name)
    _INST[key] = d
    return d
