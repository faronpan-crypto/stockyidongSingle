# ─────────────────────────────────────────────────────────────────────────────
# 📈 MACD 15分钟周期监控 — 主流指数 + 板块 ETF 实时红柱预警
#
# 入口: show_macd_panel_dialog(parent)
# ─────────────────────────────────────────────────────────────────────────────

import os, sys, time, re, json, threading, traceback, hashlib
from datetime import datetime, timedelta
from collections import defaultdict

import tkinter as tk
from tkinter import ttk, scrolledtext

import pandas as pd
import numpy as np

# 复用 dialog_t_strategy 的新浪分钟数据源
sys.path.insert(0, os.path.dirname(__file__))
from dialog_t_strategy import fetch_minute, _to_sina_symbol

# ═══════════════════════════════════════════════════════════════
# 🎯 监控清单 — 主流指数 + 板块 ETF
# ═══════════════════════════════════════════════════════════════
# 新浪不支持申万行业指数 (88xxx), 板块用 ETF 替代
MACO_MONITOR_LIST = [
    # ── 大盘指数 ──
    ("index", "000001", "上证指数"),
    ("index", "399001", "深证成指"),
    ("index", "399006", "创业板指"),
    ("index", "000688", "科创50"),
    ("index", "000016", "上证50"),
    ("index", "000905", "中证500"),
    ("index", "000852", "中证1000"),
    # ── 宽基 ETF ──
    ("etf", "510300", "沪深300ETF"),
    ("etf", "510500", "中证500ETF"),
    ("etf", "588000", "科创50ETF"),
    # ── 主题板块 ETF ──
    ("etf", "512480", "半导体ETF"),
    ("etf", "515070", "人工智能ETF"),
    ("etf", "562500", "机器人ETF"),
    ("etf", "512000", "券商ETF"),
    ("etf", "515790", "光伏ETF"),
    ("etf", "512170", "医疗ETF"),
    ("etf", "515220", "煤炭ETF"),
    ("etf", "512660", "军工ETF"),
    ("etf", "515030", "新能源车ETF"),
    ("etf", "512880", "证券ETF"),
]


# ═══════════════════════════════════════════════════════════════
# 🔧 MACD 计算 (A股标准 12, 26, 9)
# ═══════════════════════════════════════════════════════════════

def calc_macd(close_series, fast=12, slow=26, signal=9):
    """计算 MACD → 返回 (dif, dea, macd_bar) 三个 Series"""
    close_series = close_series.astype(float)
    ema_fast = close_series.ewm(span=fast, adjust=False).mean()
    ema_slow = close_series.ewm(span=slow, adjust=False).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=signal, adjust=False).mean()
    macd_bar = (dif - dea) * 2  # A股惯例: (DIF-DEA) × 2
    return dif, dea, macd_bar


def fetch_and_calc_macd(code, kind="index", scale=15, datalen=500):
    """拉分钟数据 + 算 MACD + 返回最新状态"""
    df = fetch_minute(code, kind=kind, scale=scale, datalen=datalen)
    if df is None or len(df) < 30:
        return None
    df['dif'], df['dea'], df['macd'] = calc_macd(df['close'])
    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else latest

    # 金叉/死叉判断 (DIF 上穿/下穿 DEA)
    golden_cross = (prev['dif'] <= prev['dea']) and (latest['dif'] > latest['dea'])
    death_cross = (prev['dif'] >= prev['dea']) and (latest['dif'] < latest['dea'])

    # MACD 红柱/绿柱放大/缩短
    bar_expand = abs(latest['macd']) > abs(prev['macd'])

    return {
        "code": code,
        "kind": kind,
        "time": latest['time'],
        "date": latest['date'],
        "close": round(float(latest['close']), 3),
        "dif": round(float(latest['dif']), 3),
        "dea": round(float(latest['dea']), 3),
        "macd": round(float(latest['macd']), 3),
        "prev_macd": round(float(prev['macd']), 3),
        "macd_red": bool(latest['macd'] > 0),
        "dif_pos": bool(latest['dif'] > 0),
        "golden_cross": bool(golden_cross),
        "death_cross": bool(death_cross),
        "bar_expand": bool(bar_expand),
        # 预警等级
        "alert_level": _classify_alert(latest, prev),
    }


def _classify_alert(cur, prev):
    """预警等级: 🔴强 → 🟡中 → 没信号"""
    # 强信号: MACD红柱 + DIF>0 + 金叉刚发生
    if cur['macd'] > 0 and cur['dif'] > 0 and cur['dif'] > cur['dea']:
        # 刚金叉 (上一根还是 DIF<=DEA)
        if prev['dif'] <= prev['dea']:
            return "🔴金叉"
        return "🟢强多"
    # 中信号: MACD红柱 + DIF正 (但 DIF<=DEA)
    if cur['macd'] > 0 and cur['dif'] > 0:
        return "🟡中多"
    # MACD红柱但 DIF 负
    if cur['macd'] > 0:
        return "🟢弱多"
    # 绿柱 + DIF负
    if cur['macd'] < 0 and cur['dif'] < 0 and cur['dif'] < cur['dea']:
        if prev['dif'] >= prev['dea']:
            return "🟠死叉"
        return "🔴空方"
    return "⚪中性"


def scan_all_macd(code_list=None, scale=15, progress_cb=None):
    """批量扫描所有监控项"""
    if code_list is None:
        code_list = MACO_MONITOR_LIST
    results = []
    for i, (kind, code, name) in enumerate(code_list):
        try:
            r = fetch_and_calc_macd(code, kind=kind, scale=scale, datalen=500)
            if r:
                r['name'] = name
                results.append(r)
        except Exception as e:
            results.append({"code": code, "name": name, "kind": kind,
                            "alert_level": "❌", "error": str(e)[:60]})
        if progress_cb:
            progress_cb(i+1, len(code_list))
    return results


# ═══════════════════════════════════════════════════════════════
# 🖥️ Dialog UI — 实时 MACD 面板 + 预警
# ═══════════════════════════════════════════════════════════════

def show_macd_panel_dialog(parent=None):
    """📈 MACD 15分钟周期监控面板"""
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()

    win = tk.Toplevel(parent) if parent.winfo_exists() else tk.Tk()
    win.title("📈 MACD 15分钟周期监控 — 主流指数 + 板块 ETF")
    win.geometry("1180x720")
    win.configure(bg="#FAFAFA")
    win.attributes('-topmost', True)

    # ═══════ 顶部控制栏 ═══════
    ctrl = tk.Frame(win, bg="#E8EAF6", padx=10, pady=6)
    ctrl.pack(fill=tk.X)

    tk.Label(ctrl, text="📈 MACD 15min 监控", bg="#E8EAF6",
             fg="#1A237E", font=("", 13, "bold")).pack(side=tk.LEFT, padx=(0, 12))

    tk.Label(ctrl, text="周期:", bg="#E8EAF6").pack(side=tk.LEFT)
    scale_var = tk.StringVar(value="15分钟")
    ttk.Combobox(ctrl, textvariable=scale_var, values=["15分钟", "30分钟", "60分钟"],
                 width=7, state="readonly").pack(side=tk.LEFT, padx=(2, 12))

    auto_var = tk.BooleanVar(value=True)
    tk.Checkbutton(ctrl, text="🔄 自动刷新 (60s)", variable=auto_var,
                   bg="#E8EAF6", activebackground="#E8EAF6").pack(side=tk.LEFT, padx=(0, 8))

    run_btn = tk.Button(ctrl, text="🔄 立即扫描", bg="#1A237E", fg="white",
                        font=("", 10, "bold"), cursor="hand2")
    run_btn.pack(side=tk.RIGHT, padx=(8, 0))

    status_var = tk.StringVar(value="⏳ 等待扫描...")
    tk.Label(ctrl, textvariable=status_var, bg="#E8EAF6", fg="#333").pack(side=tk.RIGHT, padx=12)

    # ═══════ 主区: Notebook ═══════
    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=8, pady=(6, 6))

    # Tab1: 汇总表
    tab_sum = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_sum, text="📊 汇总表")

    tv = ttk.Treeview(tab_sum,
        columns=("name","code","kind","time","close","dif","dea","macd","alert"),
        show="headings", height=22)
    heads = [("name","名称",100),("code","代码",70),("kind","类型",55),
             ("time","时间",60),("close","收盘",70),
             ("dif","DIF",75),("dea","DEA",75),("macd","MACD柱",85),
             ("alert","信号",80)]
    for c, t, w in heads:
        tv.heading(c, text=t); tv.column(c, width=w, anchor="center")

    # 行颜色 tag
    tv.tag_configure("strong_red", background="#FFEBEE", foreground="#B71C1C")
    tv.tag_configure("weak_red", background="#FFCDD2")
    tv.tag_configure("strong_green", background="#E8F5E9")
    tv.tag_configure("neutral", background="#FAFAFA")
    tv.tag_configure("golden", background="#FFF3E0", foreground="#E65100")  # 金叉高亮

    # 滚动条
    sb = ttk.Scrollbar(tab_sum, orient=tk.VERTICAL, command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 0), pady=4)
    sb.pack(side=tk.RIGHT, fill=tk.Y, pady=4)

    # Tab2: 预警中心 (只显示红柱+DIF正的)
    tab_alert = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_alert, text="🚨 预警中心 (红柱↑)")

    alert_text = scrolledtext.ScrolledText(tab_alert, font=("", 11), wrap=tk.WORD,
                                           bg="#FFFDE7", fg="#E65100")
    alert_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # Tab3: 金叉/死叉日志
    tab_cross = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_cross, text="⚡ 金叉/死叉日志")
    cross_text = scrolledtext.ScrolledText(tab_cross, font=("", 11), wrap=tk.WORD,
                                            bg="#FFF8E1", fg="#BF360C")
    cross_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # Tab4: 说明
    tab_help = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_help, text="📖 说明")
    help_text = scrolledtext.ScrolledText(tab_help, font=("", 10), wrap=tk.WORD,
                                          bg="#FAFAFA", fg="#333")
    help_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    help_text.insert(tk.END, """📈 MACD 15分钟周期监控面板
══════════════════════════════════════════════

【MACD 基本概念】
  DIF (快线) = EMA12 - EMA26
  DEA (慢线) = EMA9(DIF)
  MACD 柱 = (DIF - DEA) × 2

【信号含义】
  🔴金叉  : DIF 上穿 DEA + 红柱 → 最强买入信号
  🟢强多  : 红柱 + DIF>0 + DIF>DEA → 做多趋势确认
  🟡中多  : 红柱 + DIF>0 → 偏多
  🟢弱多  : 红柱但 DIF<0 → 反弹/诱多
  🟠死叉  : DIF 下穿 DEA + 绿柱 → 卖出信号
  🔴空方  : 绿柱 + DIF<0 + DIF<DEA → 做空趋势
  ⚪中性  : 其他 → 观望

【使用方法】
  · Row4 按钮区 → 📈MACD监控 打开本 Dialog
  · 勾选 🔄自动刷新 → 每 60 秒重新扫描
  · Tab 切换: 汇总表 / 预警中心 / 金叉日志

【板块 ETF 替代说明】
  新浪接口不支持申万行业指数 (88xxx)
  → 板块改用主流 ETF 替代 (半导体512480/AI 515070/机器人562500 等)
""")
    help_text.config(state="disabled")

    # ═══════ 扫描 + 渲染 ═══════
    _LAST_RESULTS = []

    def _render(results):
        nonlocal _LAST_RESULTS
        _LAST_RESULTS = results
        tv.delete(*tv.get_children())

        alerts = []
        crosses = []
        n_red = 0; n_green = 0

        for r in results:
            if r.get("error"):
                vals = (r['name'], r['code'], r.get('kind',''), "-", "-", "-", "-", "-", "❌")
                tv.insert("", tk.END, values=vals)
                continue

            vals = (r['name'], r['code'], r.get('kind',''),
                    r.get('time',''), r.get('close',''),
                    f"{r['dif']:+.3f}", f"{r['dea']:+.3f}",
                    f"{r['macd']:+.3f}", r.get('alert_level',''))
            row_id = tv.insert("", tk.END, values=vals)

            # 行染色
            lvl = r.get('alert_level', '')
            if "金叉" in lvl:
                tv.item(row_id, tags=("golden",))
                crosses.append(f"⚡金叉: {r['name']}({r['code']}) DIF={r['dif']:+.3f} 上穿 DEA={r['dea']:+.3f} @ {r['time']}")
            elif "强多" in lvl or lvl.startswith("🟢"):
                tv.item(row_id, tags=("strong_green",))
            elif "死叉" in lvl:
                crosses.append(f"⚡死叉: {r['name']}({r['code']}) DIF={r['dif']:+.3f} 下穿 DEA={r['dea']:+.3f} @ {r['time']}")
            elif "空方" in lvl or lvl.startswith("🔴"):
                tv.item(row_id, tags=("strong_red",))
            elif "中多" in lvl or lvl.startswith("🟡"):
                tv.item(row_id, tags=("weak_red",))

            # 预警收集 (红柱 + DIF正)
            if r.get('macd', 0) > 0 and r.get('dif', 0) > 0:
                n_red += 1
                bar_trend = "放大" if r.get('macd', 0) > r.get('prev_macd', 0) else "缩短"
                alerts.append(
                    f"🔴 {r['name']}({r['code']})  [{r.get('time','')}] "
                    f"DIF={r['dif']:+.3f} DEA={r['dea']:+.3f} MACD={r['macd']:+.3f} "
                    f"柱{bar_trend} | 信号: {lvl}"
                )
            elif r.get('macd', 0) < 0 and r.get('dif', 0) < 0:
                n_green += 1

        # Tab2 预警中心
        alert_text.config(state="normal"); alert_text.delete("1.0", tk.END)
        alert_text.insert(tk.END,
            f"🚨 MACD 红柱 + DIF 正: {len(alerts)} 项\n"
            f"📊 扫描完成: 红柱+DIF正={n_red} | 绿柱+DIF负={n_green} | 总={len(results)}\n"
            f"⏰ 扫描时间: {datetime.now().strftime('%H:%M:%S')}\n"
            + "═" * 55 + "\n\n")
        for a in alerts:
            alert_text.insert(tk.END, a + "\n\n")
        if not alerts:
            alert_text.insert(tk.END, "😴 当前无符合「MACD红柱 + DIF>0」条件的标的\n")
        alert_text.config(state="disabled")

        # Tab3 金叉/死叉日志
        cross_text.config(state="normal"); cross_text.delete("1.0", tk.END)
        cross_text.insert(tk.END,
            f"⚡ 金叉/死叉日志 (本轮扫描)\n" + "═" * 50 + "\n\n")
        for c in crosses:
            cross_text.insert(tk.END, c + "\n\n")
        if not crosses:
            cross_text.insert(tk.END, "当前无金叉/死叉信号\n")
        cross_text.config(state="disabled")

        # 状态栏
        ok_count = sum(1 for x in results if not x.get('error'))
        status_var.set(f"✅ 扫描完成 | {ok_count}/{len(results)} 成功 | 红柱+DIF正={n_red} | 绿柱+DIF负={n_green}")

    def _run_scan():
        sc = 15 if "15" in scale_var.get() else 30 if "30" in scale_var.get() else 60
        run_btn.config(state="disabled")
        status_var.set(f"⏳ 扫描 {len(MACO_MONITOR_LIST)} 项... {sc}min")

        def _worker():
            try:
                results = scan_all_macd(scale=sc)
                win.after(0, lambda: _render(results))
            except Exception as e:
                traceback.print_exc()
                win.after(0, lambda: status_var.set(f"❌ 扫描异常: {str(e)[:80]}"))
            finally:
                win.after(0, lambda: run_btn.config(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    run_btn.config(command=_run_scan)

    # 自动刷新循环
    def _auto_loop():
        if auto_var.get():
            _run_scan()
        win.after(60000, _auto_loop)  # 60秒一轮

    # 首次扫描延迟启动 (让 UI 先画好)
    win.after(800, _run_scan)
    win.after(5000, _auto_loop)  # 5 秒后进入自动循环

    return win


# ─────────────────────────────────────────────────────────────────────────────
# 🚀 独立启动
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk(); root.withdraw()
    dlg = show_macd_panel_dialog(root)
    root.mainloop()
