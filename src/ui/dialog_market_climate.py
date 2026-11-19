# -*- coding: utf-8 -*-
"""
🌤️  大盘气候面板 — MACD 择时诊断
================================
对主要指数 + 主流 ETF 的 60min + 周 K MACD/DIF 做红色比例判断,
给出大盘做多/做空气候判断 + 防御板块提示 + 仓位建议.

用法:
    from ui.dialog_market_climate import show_market_climate_dialog
    show_market_climate_dialog(parent=主程序root)

2026-11-19 — 初版
"""

import sys, os, re, json, threading, time
sys.path.insert(0, os.path.dirname(__file__))

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox

import requests
import pandas as pd
from io import StringIO


# ═══════════════════════════════════════════════════════════════
# 🎯 监控清单
# ═══════════════════════════════════════════════════════════════

INDEX_LIST = [
    ("index", "000001", "sh", "上证指数"),
    ("index", "399001", "sz", "深证成指"),
    ("index", "399006", "sz", "创业板指"),
    ("index", "000688", "sh", "科创50"),
    ("index", "000300", "sh", "沪深300"),
    ("index", "000905", "sh", "中证500"),
    ("index", "000852", "sh", "中证1000"),
]

ETF_LIST = [
    ("etf", "510300", "sh", "沪深300ETF"),
    ("etf", "510500", "sh", "中证500ETF"),
    ("etf", "588000", "sh", "科创50ETF"),
    ("etf", "512480", "sh", "半导体ETF"),
    ("etf", "515070", "sh", "人工智能ETF"),
    ("etf", "512880", "sh", "证券ETF"),
    ("etf", "512170", "sh", "医疗ETF"),
    ("etf", "510880", "sh", "红利ETF"),
]

# 防御/红利板块 — 周 K MACD 走好时提示
DEFENSE_LIST = [
    ("etf", "510880", "sh", "红利ETF", "防御利器"),
    ("etf", "510690", "sh", "消费龙头ETF", "白酒消费防御"),
    ("etf", "159995", "sz", "白酒ETF", "白酒龙头"),
    ("etf", "512760", "sh", "半导体ETF", "硬科技"),
    ("stock", "600900", "sh", "长江电力", "红利股"),
    ("stock", "601318", "sh", "中国平安", "金融龙头"),
    ("stock", "600036", "sh", "招商银行", "银行龙头"),
    ("stock", "000858", "sz", "五粮液", "白酒龙头"),
    ("stock", "600519", "sh", "贵州茅台", "白酒龙头"),
    ("stock", "000333", "sz", "美的集团", "消费白马"),
    ("stock", "601088", "sh", "中国神华", "煤炭红利"),
]


# ═══════════════════════════════════════════════════════════════
# 🔧 核心函数
# ═══════════════════════════════════════════════════════════════

def _calc_macd(close_series, fast=12, slow=26, signal=9):
    """计算 MACD (A股标准 12,26,9), 返回 (dif, dea, bar) Series"""
    ema12 = close_series.ewm(span=fast, adjust=False).mean()
    ema26 = close_series.ewm(span=slow, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=signal, adjust=False).mean()
    bar = (dif - dea) * 2  # A股惯例 ×2
    return dif, dea, bar


def _fetch_sina(code, prefix, scale=60, datalen=300):
    """新浪 K 线拉取"""
    url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={prefix}{code}&scale={scale}&ma=no&datalen={datalen}"
    r = requests.get(url, timeout=10)
    df = pd.read_json(StringIO(r.text))
    return df


def _analyze_60min(code, prefix, name):
    """60min MACD 诊断"""
    try:
        df = _fetch_sina(code, prefix, scale=60, datalen=300)
        close = df['close'].astype(float)
        dif, dea, bar = _calc_macd(close)
        last_d, last_e, last_b = dif.iloc[-1], dea.iloc[-1], bar.iloc[-1]
        red20 = (bar.tail(20) > 0).mean() * 100
        return {
            'code': code, 'name': name, 'period': '60min',
            'dif': last_d, 'dea': last_e, 'bar': last_b,
            'red20': red20, 'dif_pos': last_d > 0, 'bar_pos': last_b > 0,
            'ok': True,
        }
    except Exception as e:
        return {'ok': False, 'error': str(e)[:40], 'name': name}


def _analyze_weekly(code, prefix, name):
    """周 K MACD 诊断 — 日 K scale=240 重采样"""
    try:
        df = _fetch_sina(code, prefix, scale=240, datalen=300)
        df['day'] = pd.to_datetime(df['day'])
        df = df.set_index('day')
        # 重采样周 K (周五收盘)
        weekly = df.resample('W').agg({
            'open': 'first', 'high': 'max', 'low': 'min',
            'close': 'last', 'volume': 'sum'
        }).dropna()
        close_w = weekly['close'].astype(float)
        dif, dea, bar = _calc_macd(close_w)
        last_d, last_b = dif.iloc[-1], bar.iloc[-1]
        red5 = (bar.tail(5) > 0).mean() * 100
        return {
            'code': code, 'name': name, 'period': '周K',
            'dif': last_d, 'bar': last_b,
            'red5': red5, 'dif_pos': last_d > 0, 'bar_pos': last_b > 0,
            'ok': True,
        }
    except Exception as e:
        return {'ok': False, 'error': str(e)[:40], 'name': name}


def _judge_climate(results_60):
    """
    综合判断大盘气候 — 仓位建议

    ⭐ 核心 (按用户要求): DIF 零轴是唯一多空界
    - DIF > 0 → 🔴 红区 (方向做多, 不管 BAR)
    - DIF < 0 → 🟢 绿区 (方向做空, 不管 BAR)
    - BAR 只是动能强弱加成 (红区里 BAR+ 更优, BAR- 顶背离; 绿区里 BAR+ 临时反弹)
    """
    bars = [r for r in results_60 if r.get('ok')]
    if not bars:
        return "UNKNOWN", 0, 0, "⚠️ 数据拉取失败"
    n = len(bars)

    # 三段: 红区(DIF正) 内部再分优/良, 绿区(DIF负) 内部再分反弹/加速
    dif_pos = sum(1 for r in bars if r['dif_pos'])          # DIF正 = 红区
    dif_neg = n - dif_pos                                    # DIF负 = 绿区
    # 红区细分
    dif_pos_bar_pos = sum(1 for r in bars if r['dif_pos'] and r['bar_pos'])   # 红区+BAR红 = 强多
    dif_pos_bar_neg = sum(1 for r in bars if r['dif_pos'] and not r['bar_pos'])  # 红区+BAR绿 = 顶背离
    # 绿区细分
    dif_neg_bar_pos = sum(1 for r in bars if not r['dif_pos'] and r['bar_pos'])  # 绿区+BAR红 = 临时反弹
    dif_neg_bar_neg = sum(1 for r in bars if not r['dif_pos'] and not r['bar_pos'])  # 绿区+BAR绿 = 加速空

    red_ratio = dif_pos / n * 100      # 红区比例
    green_ratio = dif_neg / n * 100    # 绿区比例
    strong_ratio = dif_pos_bar_pos / n * 100   # 红区+BAR红 = 强势做多比例

    # 判定: 以 DIF 正负为唯一多空标准
    if red_ratio >= 70:
        level = "🔴 做多气候 (大多数 DIF 正)"
        advice = (f"✅ 大盘安全 — {dif_pos}/{n} 板块 DIF>0 (红区)\n"
                 f"   其中 {dif_pos_bar_pos} 只 BAR 红柱 (强势)\n"
                 f"   → 建议仓位 80-100%\n"
                 f"   → 积极进攻: 半导体/AI/新能源/券商\n"
                 f"   → 回避 DIF负 的个股 (逆势)")
    elif red_ratio >= 50:
        level = "🟡 中性偏多 (过半 DIF 正)"
        advice = (f"⚠️ 分化 — {dif_pos}/{n} 红区 vs {dif_neg}/{n} 绿区\n"
                 f"   绿区 {dif_neg_bar_pos} 只 BAR 红 = 零轴下临时反弹\n"
                 f"   → 建议仓位 50-70%\n"
                 f"   → 只做 DIF正 的板块, 回避 DIF负 的")
    elif red_ratio >= 30:
        level = "🟠 中性偏空 (多数 DIF 负)"
        advice = (f"⚠️ 谨慎 — {dif_neg}/{n} 板块 DIF<0 (绿区)\n"
                 f"   红区只剩 {dif_pos} 只, 防御为主\n"
                 f"   → 建议仓位 30-50%\n"
                 f"   → 只做 DIF正 + BAR红 的防御板块")
    else:
        level = "🟢 空方主导 (大多数 DIF 负)"
        advice = (f"🔴 风险 — {dif_neg}/{n} 板块 DIF<0 (绿区)\n"
                 f"   绿区 {dif_neg_bar_pos} 只 BAR 红 = 零轴下反弹陷阱!\n"
                 f"   → 建议仓位 0-20% 或空仓\n"
                 f"   → 回避所有 DIF负 板块, 等 DIF 批量转正")

    return level, red_ratio, green_ratio, advice


# ═══════════════════════════════════════════════════════════════
# 🖥️ Dialog 主界面
# ═══════════════════════════════════════════════════════════════

def show_market_climate_dialog(parent=None):
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()

    win_parent = getattr(parent, 'root', None) or (parent.winfo_toplevel() if hasattr(parent, 'winfo_toplevel') else parent)
    win = tk.Toplevel(win_parent) if hasattr(win_parent, 'winfo_exists') and win_parent.winfo_exists() else tk.Tk()
    win.title("🌤️  大盘气候面板 — MACD 择时诊断")
    win.geometry("1000x750")
    win.configure(bg="#FAFAFA")
    win.attributes('-topmost', True)

    # ════════ 顶部控制栏 ════════
    ctrl = tk.Frame(win, bg="#E8F5E9", padx=10, pady=8)
    ctrl.pack(fill=tk.X)
    tk.Label(ctrl, text="🌤️  大盘气候面板", bg="#E8F5E9",
             fg="#1B5E20", font=("", 14, "bold")).pack(side=tk.LEFT, padx=(0, 12))
    run_btn = tk.Button(ctrl, text="▶ 一键诊断 (60min + 周K)",
                        bg="#2E7D32", fg="white", font=("", 10, "bold"),
                        padx=14, pady=3, relief=tk.FLAT)
    run_btn.pack(side=tk.LEFT, padx=8)
    status_lbl = tk.Label(ctrl, text="待诊断...", bg="#E8F5E9",
                          fg="#555", font=("", 10))
    status_lbl.pack(side=tk.LEFT, padx=12)

    # ════════ Notebook 3 个 Tab ════════
    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # Tab1: 60min MACD
    tab1 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab1, text="📊 60min 诊断 (择时)")

    # Tab2: 周K MACD
    tab2 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab2, text="📅 周K 诊断 (中期趋势)")

    # Tab3: 防御板块 + 建议
    tab3 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab3, text="🛡️ 防御板块 + 仓位建议")

    # ── Tab1 内容: 温度计 + 汇总表 ──
    tab1_top = tk.Frame(tab1, bg="#FAFAFA")
    tab1_top.pack(fill=tk.X, padx=8, pady=4)

    # 🌡️ 温度计 Canvas — 真多(红) + 反弹(橙) + 空方(绿) 三段比例
    thermo = tk.Canvas(tab1_top, height=64, bg="#FAFAFA", highlightthickness=0)
    thermo.pack(fill=tk.X, pady=(2, 2))
    thermo.bind("<Configure>", lambda e: _draw_thermo())

    # 下方图例 + 数字
    legend = tk.Frame(tab1_top, bg="#FAFAFA")
    legend.pack(fill=tk.X)
    tk.Label(legend, text="真多 (零轴上金叉)", bg="#FAFAFA", fg="#C62828",
             font=("", 9, "bold")).pack(side=tk.LEFT, padx=(4, 2))
    tk.Label(legend, text="⬛", fg="#C62828", bg="#FAFAFA").pack(side=tk.LEFT)
    tk.Label(legend, text="   反弹 (零轴下金叉)", bg="#FAFAFA", fg="#E65100",
             font=("", 9, "bold")).pack(side=tk.LEFT, padx=(8, 2))
    tk.Label(legend, text="⬛", fg="#E65100", bg="#FAFAFA").pack(side=tk.LEFT)
    tk.Label(legend, text="   空方 (零轴下死叉)", bg="#FAFAFA", fg="#2E7D32",
             font=("", 9, "bold")).pack(side=tk.LEFT, padx=(8, 2))
    tk.Label(legend, text="⬛", fg="#2E7D32", bg="#FAFAFA").pack(side=tk.LEFT)

    summary_lbl = tk.Label(tab1_top, text="⏳ 等待诊断...", bg="#FAFAFA",
                           font=("", 11, "bold"), fg="#333")
    summary_lbl.pack(anchor=tk.W)

    # ── 温度计数据 + 绘制函数 ──
    _THERMO_DATA = {'true': 0, 'fake': 0, 'bear': 0, 'level': ""}

    def _draw_thermo():
        thermo.delete("all")
        W = thermo.winfo_width() or 900
        H = thermo.winfo_height() or 64
        pad = 12
        bar_h = 28
        y_top = (H - bar_h) // 2
        bar_w = max(100, W - pad * 2)
        x0 = pad
        # 背景槽
        thermo.create_rectangle(x0, y_top, x0 + bar_w, y_top + bar_h,
                                fill="#ECEFF1", outline="#B0BEC5", width=1)
        t = _THERMO_DATA
        total = t['true'] + t['fake'] + t['bear']
        if total == 0:
            thermo.create_text(W // 2, H // 2, text="⏳ 等待诊断...", fill="#888")
            return
        w_true = int(bar_w * t['true'] / 100)
        w_fake = int(bar_w * t['fake'] / 100)
        w_bear = bar_w - w_true - w_fake
        # 红 (真多)
        if w_true > 0:
            thermo.create_rectangle(x0, y_top, x0 + w_true, y_top + bar_h,
                                    fill="#EF5350", outline="#E53935")
            thermo.create_rectangle(x0, y_top, x0 + w_true, y_top + bar_h // 2,
                                    fill="#FF8A80", outline="")
            if t['true'] >= 6:
                thermo.create_text(x0 + w_true // 2, y_top + bar_h // 2 + 6,
                                   text=f"🔴真多 {t['true']:.0f}%", fill="white",
                                   font=("", 10, "bold"))
        # 橙 (反弹)
        if w_fake > 0:
            x1 = x0 + w_true
            thermo.create_rectangle(x1, y_top, x1 + w_fake, y_top + bar_h,
                                    fill="#FFA726", outline="#FB8C00")
            thermo.create_rectangle(x1, y_top, x1 + w_fake, y_top + bar_h // 2,
                                    fill="#FFCC80", outline="")
            if t['fake'] >= 6:
                thermo.create_text(x1 + w_fake // 2, y_top + bar_h // 2 + 6,
                                   text=f"🟠反弹 {t['fake']:.0f}%", fill="white",
                                   font=("", 10, "bold"))
        # 绿 (空方)
        if w_bear > 0:
            x1 = x0 + w_true + w_fake
            thermo.create_rectangle(x1, y_top, x1 + w_bear, y_top + bar_h,
                                    fill="#66BB6A", outline="#43A047")
            thermo.create_rectangle(x1, y_top, x1 + w_bear, y_top + bar_h // 2,
                                    fill="#A5D6A7", outline="")
            if t['bear'] >= 6:
                thermo.create_text(x1 + w_bear // 2, y_top + bar_h // 2 + 6,
                                   text=f"🟠空方 {t['bear']:.0f}%", fill="white",
                                   font=("", 10, "bold"))
        # 气候标题
        lvl_color = "#333"
        for k, c in [("做多", "#C62828"), ("反弹", "#E65100"),
                     ("空方", "#2E7D32"), ("中性", "#1565C0")]:
            if k in t['level']:
                lvl_color = c; break
        thermo.create_text(W // 2, y_top - 6,
                           text=f"🎯 {t['level']}", fill=lvl_color,
                           font=("", 11, "bold"))
        # 分隔线
        if w_true > 0 and w_fake > 0:
            thermo.create_line(x0 + w_true, y_top + 2, x0 + w_true, y_top + bar_h - 2,
                               fill="white", width=2)
        if w_fake > 0 and w_bear > 0:
            thermo.create_line(x0 + w_true + w_fake, y_top + 2,
                               x0 + w_true + w_fake, y_top + bar_h - 2,
                               fill="white", width=2)

    # 表格
    tree1 = ttk.Treeview(tab1, columns=("name", "dif", "bar", "red20", "tag"), show="headings", height=18)
    for col, text, w in [("name", "标的", 120), ("dif", "DIF", 90),
                          ("bar", "MACD柱", 90), ("red20", "近20根红柱", 100), ("tag", "状态", 120)]:
        tree1.heading(col, text=text)
        tree1.column(col, width=w, anchor=tk.CENTER)
    vsb1 = ttk.Scrollbar(tab1, orient="vertical", command=tree1.yview)
    tree1.configure(yscrollcommand=vsb1.set)
    tree1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8,0), pady=4)
    vsb1.pack(side=tk.LEFT, fill=tk.Y, pady=4)

    # ── Tab2: 周 K ──
    tree2 = ttk.Treeview(tab2, columns=("name", "dif", "bar", "red5", "tag"), show="headings", height=18)
    for col, text, w in [("name", "标的", 120), ("dif", "DIF", 100),
                          ("bar", "MACD柱", 100), ("red5", "近5周红柱", 110), ("tag", "中期趋势", 120)]:
        tree2.heading(col, text=text)
        tree2.column(col, width=w, anchor=tk.CENTER)
    tree2.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

    # ── Tab3: 防御板块 + 建议 ──
    tab3_top = tk.Frame(tab3, bg="#FAFAFA")
    tab3_top.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(tab3_top, text="🛡️  防御板块周 K 状态", bg="#FAFAFA",
             font=("", 12, "bold"), fg="#1B5E20").pack(side=tk.LEFT)

    # 防御板块表格
    tree3 = ttk.Treeview(tab3, columns=("name", "type", "bar_60", "bar_w", "red5w", "advice"), show="headings", height=12)
    for col, text, w in [("name", "标的", 120), ("type", "类型", 80),
                          ("bar_60", "60min柱", 90), ("bar_w", "周K柱", 90),
                          ("red5w", "近5周红柱", 110), ("advice", "操作建议", 180)]:
        tree3.heading(col, text=text)
        tree3.column(col, width=w, anchor=tk.CENTER)
    tree3.pack(fill=tk.X, padx=8, pady=4)

    # 择时建议文本区
    advice_frame = tk.LabelFrame(tab3, text="📋 择时 & 仓位建议", bg="#FAFAFA", font=("", 10, "bold"))
    advice_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    advice_txt = scrolledtext.ScrolledText(advice_frame, height=10, font=("", 11), wrap=tk.WORD)
    advice_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # ════════ 运行诊断 ════════
    def _run():
        run_btn.config(state=tk.DISABLED, text="⏳ 诊断中...")
        status_lbl.config(text="正在拉取指数+ETF 60min MACD...", fg="#666")
        win.update()

        def _bg():
            # 1. 60min 分析
            results_60 = []
            for kind, code, prefix, name in INDEX_LIST + ETF_LIST:
                r = _analyze_60min(code, prefix, name)
                results_60.append(r)

            # 2. 周 K 分析
            results_wk = []
            for kind, code, prefix, name in INDEX_LIST + ETF_LIST:
                r = _analyze_weekly(code, prefix, name)
                results_wk.append(r)

            # 3. 防御板块分析 (60min + 周K)
            defense = []
            for kind, code, prefix, name, desc in DEFENSE_LIST:
                r60 = _analyze_60min(code, prefix, name)
                rw = _analyze_weekly(code, prefix, name)
                defense.append((kind, name, desc, r60, rw))

            # 4. 综合判定 (返回 5 个值: level, true%, fake%, bear%, advice)
            level, true_r, fake_r, bear_r, advice = _judge_climate(results_60)

            win.after(0, lambda: _render(results_60, results_wk, defense,
                                          level, true_r, fake_r, bear_r, advice))

        threading.Thread(target=_bg, daemon=True).start()

    def _render(results_60, results_wk, defense, level, true_r, fake_r, bear_r, advice):
        # 更新温度计数据 → 重绘
        _THERMO_DATA['true'] = true_r
        _THERMO_DATA['fake'] = fake_r
        _THERMO_DATA['bear'] = bear_r
        _THERMO_DATA['level'] = level
        win.after(50, _draw_thermo)

        # Tab1 — 60min
        for i in tree1.get_children():
            tree1.delete(i)
        for r in results_60:
            if r.get('ok'):
                # ⭐ 关键: DIF 零轴才是多空界
                if r['dif_pos'] and r['bar_pos']:
                    tag = "🔴真多 (DIF+ BAR+)"        # 零轴上金叉
                elif not r['dif_pos'] and r['bar_pos']:
                    tag = "🟠反弹 (DIF- BAR+)"          # 零轴下金叉 = 假多!
                elif r['dif_pos'] and not r['bar_pos']:
                    tag = "🟡高位 (DIF+ BAR-)"
                else:
                    tag = "🟠空方 (DIF- BAR-)"          # 零轴下死叉
                tree1.insert("", tk.END, values=(
                    r['name'],
                    f"{r['dif']:+.3f}",
                    f"{r['bar']:+.3f}",
                    f"{r['red20']:.0f}%",
                    tag,
                ))
            else:
                tree1.insert("", tk.END, values=(r.get('name','?'), "❌", r.get('error','?'), "", "失败"))

        # 汇总
        summary_lbl.config(
            text=f"{level}  |  真多={true_r:.0f}%  反弹={fake_r:.0f}%  空方={bear_r:.0f}%",
            fg="#2E7D32" if "做多" in level else "#C62828" if "空" in level else "#E65100"
        )

        # Tab2
        for i in tree2.get_children():
            tree2.delete(i)
        for r in results_wk:
            if r.get('ok'):
                tag = "🔴多头趋势" if (r['bar_pos'] and r['dif_pos']) else \
                      "🟡金叉中" if r['bar_pos'] else "🟠调整中"
                tree2.insert("", tk.END, values=(
                    r['name'],
                    f"{r['dif']:+.5f}",
                    f"{r['bar']:+.5f}",
                    f"{r['red5']:.0f}%",
                    tag,
                ))

        # Tab3: 防御板块
        for i in tree3.get_children():
            tree3.delete(i)
        defense_good = []
        for kind, name, desc, r60, rw in defense:
            if r60.get('ok') and rw.get('ok'):
                bar60_str = f"{r60['bar']:+.3f}"
                barw_str = f"{rw['bar']:+.5f}"
                red5w_str = f"{rw['red5']:.0f}%"
                # 判断建议
                if rw['bar_pos'] and rw['red5'] >= 60:
                    adv = "🟢 防御首选"
                    defense_good.append(name)
                elif rw['bar_pos']:
                    adv = "🟡 观望"
                else:
                    adv = "🟠 避开"
                type_str = "ETF" if kind == "etf" else "股票"
                tree3.insert("", tk.END, values=(name, type_str, bar60_str, barw_str, red5w_str, adv))

        # 建议文本
        advice_txt.config(state=tk.NORMAL)
        advice_txt.delete("1.0", tk.END)
        now = time.strftime("%Y-%m-%d %H:%M")
        full_text = (
            f"🕐 诊断时间: {now}\n\n"
            f"════════════════════════════════════════════\n"
            f"🌤️  大盘气候判定: {level}\n"
            f"   MACD 红柱比例: {bar_r:.0f}%\n"
            f"   DIF 正方向比例: {dif_r:.0f}%\n\n"
            f"════════════════════════════════════════════\n"
            f"📋 操作建议:\n\n{advice}\n\n"
        )
        if defense_good:
            full_text += (
                f"════════════════════════════════════════════\n"
                f"🛡️  防御板块推荐 (周K红柱+强):\n"
                f"   {' / '.join(defense_good)}\n"
            )
        advice_txt.insert("1.0", full_text)
        advice_txt.config(state=tk.DISABLED)

        status_lbl.config(text="✅ 诊断完成", fg="#1B5E20")
        run_btn.config(state=tk.NORMAL, text="▶ 一键诊断")

    run_btn.config(command=_run)

    # 首次自动运行
    win.after(400, _run)

    return win


if __name__ == "__main__":
    show_market_climate_dialog()
    tk.mainloop()
