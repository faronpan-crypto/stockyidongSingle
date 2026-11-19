# -*- coding: utf-8 -*-
"""
📈 做N战法 Dialog — 均线多头排列 + N型形态买卖点
=================================================
功能:
1. 周K MA5/MA10/MA20 多头排列 + 向上发散的板块ETF + 个股
2. N型形态识别: 第一波上涨 → 回调不破均线 → 第二波突破前高 = 买点
3. Canvas K线图 + 红绿背景 + 买卖点标注
4. Martin 仓位建议 (ATR止损 + 凯利公式仓位)
5. ❓帮助按钮 (N型战法说明)

2026-11-19 — 初版
"""

import sys, os, re, json, math, threading, time
sys.path.insert(0, os.path.dirname(__file__))

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, font as tkfont

import requests
import pandas as pd
import numpy as np
from io import StringIO


# ═══════════════════════════════════════════════════════════════
# 🎯 监控清单 (板块ETF + 个股)
# ═══════════════════════════════════════════════════════════════

ETF_POOL = [
    ("510300", "沪深300ETF", "sh", "宽基"),
    ("510500", "中证500ETF", "sh", "宽基"),
    ("588000", "科创50ETF", "sh", "宽基"),
    ("159915", "创业板ETF", "sz", "宽基"),
    ("512480", "半导体ETF", "sh", "科技"),
    ("515070", "人工智能ETF", "sh", "科技"),
    ("515790", "光伏ETF", "sh", "新能源"),
    ("515030", "新能源车ETF", "sh", "新能源"),
    ("512880", "证券ETF", "sh", "金融"),
    ("512170", "医疗ETF", "sh", "医药"),
    ("510880", "红利ETF", "sh", "红利"),
    ("510690", "消费龙头ETF", "sh", "消费"),
    ("159995", "白酒ETF", "sz", "消费"),
    ("512660", "军工ETF", "sh", "军工"),
    ("515220", "煤炭ETF", "sh", "资源"),
]

DEFENSE_POOL = [
    ("600900", "长江电力", "sh"),
    ("601318", "中国平安", "sh"),
    ("600036", "招商银行", "sh"),
    ("000858", "五粮液", "sz"),
    ("600519", "贵州茅台", "sh"),
    ("000333", "美的集团", "sz"),
    ("601088", "中国神华", "sh"),
    ("601899", "紫金矿业", "sh"),
    ("600276", "恒瑞医药", "sh"),
    ("300760", "迈瑞医疗", "sz"),
    ("600030", "中信证券", "sh"),
    ("300750", "宁德时代", "sz"),
    ("002594", "比亚迪", "sz"),
    ("688981", "中芯国际", "sh"),
    ("600031", "三一重工", "sh"),
]


# ═══════════════════════════════════════════════════════════════
# 🔧 核心: 数据 + 均线 + N型识别
# ═══════════════════════════════════════════════════════════════

def _fetch_daily(code, prefix, datalen=250):
    """新浪日K"""
    url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={prefix}{code}&scale=240&ma=no&datalen={datalen}"
    r = requests.get(url, timeout=10)
    df = pd.read_json(StringIO(r.text))
    df['day'] = pd.to_datetime(df['day'])
    for c in ['open', 'high', 'low', 'close', 'volume']:
        df[c] = df[c].astype(float)
    df = df.sort_values('day').reset_index(drop=True)
    return df


def _to_weekly(df_daily):
    """日K → 周K"""
    d = df_daily.set_index('day')
    wk = d.resample('W').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()
    return wk.reset_index()


def _add_ma(df, periods=(5, 10, 20)):
    for p in periods:
        df[f'MA{p}'] = df['close'].rolling(p).mean()
    return df


def _check_ma_bullish_weekly(df_wk):
    """
    周K MA5 > MA10 > MA20 多头排列 + 向上发散
    return: (is_bullish: bool, score: float, detail: str)
    """
    if len(df_wk) < 25:
        return False, 0, "周K不足25根"
    last = -1
    ma5 = df_wk['MA5'].iloc[last]
    ma10 = df_wk['MA10'].iloc[last]
    ma20 = df_wk['MA20'].iloc[last]

    # 多头排列
    if not (ma5 > ma10 > ma20):
        return False, 0, f"MA5={ma5:.2f} MA10={ma10:.2f} MA20={ma20:.2f} 非多头排列"

    # 向上发散: 近5周间距扩大
    gap_now = (ma5 - ma10) + (ma10 - ma20)
    gap_5w_ago = (df_wk['MA5'].iloc[last-5] - df_wk['MA10'].iloc[last-5]) + \
                 (df_wk['MA10'].iloc[last-5] - df_wk['MA20'].iloc[last-5])
    if gap_now <= gap_5w_ago:
        return True, 30, f"多头排列但发散不足 (gap={gap_now:.2f})"

    # 三条均线斜率向上
    slope_ma5 = (ma5 - df_wk['MA5'].iloc[last-5]) / 5
    slope_ma10 = (ma10 - df_wk['MA10'].iloc[last-5]) / 5
    slope_ma20 = (ma20 - df_wk['MA20'].iloc[last-5]) / 5
    if not (slope_ma5 > 0 and slope_ma10 > 0 and slope_ma20 > 0):
        return True, 50, "多头排列发散, 但均线斜率不够"

    score = min(100, int(70 + gap_now / gap_5w_ago * 30))
    return True, score, f"多头排列+发散+向上 (score={score})"


def _find_n_pattern(df_daily, df_wk):
    """
    N型形态识别 (日K级别):
      1. 第一波上涨: 从近期低点反弹 (20日内涨幅 > 8%)
      2. 回调: 从高点回落但不破 MA20 / 回调幅度 < 第一波的 50%
      3. 第二波上涨: 再次创新高 → 确认N型
    return: dict with buy/sell points, or None
    """
    df = df_daily.tail(120).reset_index(drop=True)
    if len(df) < 40:
        return None

    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    ma20 = df['close'].rolling(20).mean().values

    # 找最近 60 天内的 N 型候选
    n = len(df)
    best = None
    for i in range(n - 30, n - 10):
        # 第一波: 从 i 到 i+15 内找高点
        seg1 = high[i:i+20]
        peak1_idx = i + np.argmax(seg1)
        peak1 = high[peak1_idx]
        start_low = low[i:i+5].min()
        if peak1 <= start_low * 1.08:
            continue  # 第一波涨幅不够 8%

        # 回调: peak1 之后找低点
        seg2 = low[peak1_idx:peak1_idx+15]
        if len(seg2) < 5: break
        trough_idx = peak1_idx + np.argmin(seg2)
        trough = low[trough_idx]

        # 检查回调条件
        retrace = (peak1 - trough) / (peak1 - start_low)
        if retrace > 0.6:
            continue  # 回调过深

        # 不破 MA20
        if not np.isnan(ma20[trough_idx]) and trough < ma20[trough_idx] * 0.98:
            continue

        # 第二波: 从 trough 之后创新高
        seg3 = high[trough_idx:trough_idx+20]
        if len(seg3) < 3: break
        peak2_idx = trough_idx + np.argmax(seg3)
        peak2 = high[peak2_idx]

        if peak2 > peak1:  # 突破前高 = N型确认
            # 买点 = 第二波突破 peak1 的那根 K 线
            buy_idx = peak2_idx
            # 止损 = trough 低点
            stop_loss = trough
            # 目标 = ATR 止损 → 止盈 2R
            atr = _atr(df, 14)
            take_profit = peak2 + atr * 3
            # 胜率估计
            risk = peak2 - stop_loss
            reward = take_profit - peak2
            rr = reward / risk if risk > 0 else 0

            best = {
                'start_date': df['day'].iloc[i],
                'peak1_date': df['day'].iloc[peak1_idx],
                'trough_date': df['day'].iloc[trough_idx],
                'peak2_date': df['day'].iloc[peak2_idx],
                'buy_date': df['day'].iloc[buy_idx],
                'buy_price': close[buy_idx],
                'stop_loss': stop_loss,
                'take_profit': take_profit,
                'rr_ratio': round(rr, 2),
                'retrace_pct': round(retrace * 100, 1),
                'atr': atr,
                'idx': {
                    'start': i, 'peak1': peak1_idx,
                    'trough': trough_idx, 'buy': buy_idx,
                }
            }
            break

    return best


def _atr(df, period=14):
    """ATR 平均真实波幅"""
    high = df['high']
    low = df['low']
    prev_close = df['close'].shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    return tr.tail(period).mean()


def _martin_position(capital, price, stop_loss_pct, confidence=0.7):
    """
    Martin (凯利) 仓位建议
    capital: 总资金
    price: 买入价
    stop_loss_pct: 止损幅度 (0.05 = 5%)
    confidence: 胜率估计 (默认 70%)
    """
    if stop_loss_pct <= 0:
        return 0, "止损幅度无效"
    # 凯利公式: f = (bp - q) / b
    # b = 盈亏比, p = 胜率, q = 1-p
    # 保守版: f = 胜率 / 止损幅度 * 0.25 (四分之一仓)
    fraction = min(0.25, confidence * 0.3) / max(stop_loss_pct, 0.01)
    fraction = min(fraction, 0.5)  # 最多 50%
    shares = int(capital * fraction / price / 100) * 100
    return shares, f"建议仓位 {fraction*100:.1f}% ({shares} 股)"


# ═══════════════════════════════════════════════════════════════
# 🖥️ 主 Dialog
# ═══════════════════════════════════════════════════════════════

def show_n_pattern_dialog(parent=None):
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()

    win_parent = getattr(parent, 'root', None) or \
                 (parent.winfo_toplevel() if hasattr(parent, 'winfo_toplevel') else parent)
    win = tk.Toplevel(win_parent) if hasattr(win_parent, 'winfo_exists') and win_parent.winfo_exists() else tk.Tk()
    win.title("📈 做N战法 — 均线多头排列 + N型形态买卖点")
    win.geometry("1280x800")
    win.configure(bg="#FAFAFA")
    win.attributes('-topmost', True)

    # ── 字体设置 ──
    _font_size = tk.IntVar(value=10)
    _base_font = lambda s=10: ("Menlo", s)

    # ════════ 顶部控制栏 ════════
    ctrl = tk.Frame(win, bg="#FFF3E0", padx=10, pady=8)
    ctrl.pack(fill=tk.X)
    tk.Label(ctrl, text="📈 做N战法筛选", bg="#FFF3E0",
             fg="#E65100", font=("", 14, "bold")).pack(side=tk.LEFT, padx=(0, 8))

    run_btn = tk.Button(ctrl, text="▶ 一键扫描 (50只)", bg="#E65100", fg="white",
                        font=("", 10, "bold"), padx=14, pady=3, relief=tk.FLAT)
    run_btn.pack(side=tk.LEFT, padx=4)

    tk.Label(ctrl, text="标的:", bg="#FFF3E0").pack(side=tk.LEFT, padx=(12, 2))
    scope_var = tk.StringVar(value="ETF+个股")
    ttk.Combobox(ctrl, textvariable=scope_var, width=8, state="readonly",
                 values=["ETF+个股", "仅ETF", "一个股", "自定义"]).pack(side=tk.LEFT)

    tk.Label(ctrl, text="  字体:", bg="#FFF3E0").pack(side=tk.LEFT, padx=(12, 2))
    font_cb = ttk.Combobox(ctrl, textvariable=_font_size, width=4, state="readonly",
                           values=[8, 9, 10, 11, 12, 13, 14])
    font_cb.pack(side=tk.LEFT)
    font_cb.bind("<<ComboboxSelected>>", lambda e: _apply_font())

    help_btn = tk.Button(ctrl, text="❓ 做N战法说明", bg="#FFF3E0", fg="#1565C0",
                         font=("", 10, "bold"), relief=tk.FLAT, underline=0,
                         cursor="hand2")
    help_btn.pack(side=tk.RIGHT, padx=8)

    status_lbl = tk.Label(ctrl, text="点击 ▶ 扫描...", bg="#FFF3E0", fg="#555")
    status_lbl.pack(side=tk.LEFT, padx=10)

    # ════════ 主体: 左列表 + 右K线 Canvas ════════
    body = tk.PanedWindow(win, orient=tk.HORIZONTAL, bg="#FAFAFA", sashwidth=4)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # ── 左侧: 筛选结果列表 ──
    left_frame = tk.Frame(body, bg="#FAFAFA")
    body.add(left_frame, width=340)

    tk.Label(left_frame, text="🏆 多头排列 + N型形态候选", bg="#FAFAFA",
             font=("", 11, "bold"), fg="#E65100").pack(anchor=tk.W, padx=6, pady=(4, 2))

    result_tree = ttk.Treeview(left_frame, columns=("name", "type", "score", "n_type"),
                               show="headings", height=28)
    for col, text, w in [("name", "标的", 110), ("type", "类型", 55),
                          ("score", "均线分", 60), ("n_type", "N型信号", 80)]:
        result_tree.heading(col, text=text)
        result_tree.column(col, width=w, anchor=tk.CENTER)
    vsb = ttk.Scrollbar(left_frame, orient="vertical", command=result_tree.yview)
    result_tree.configure(yscrollcommand=vsb.set)
    result_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=2)
    vsb.pack(side=tk.LEFT, fill=tk.Y, pady=2)

    # ── 右侧: K线 Canvas + 买卖点信息 ──
    right_frame = tk.Frame(body, bg="#FAFAFA")
    body.add(right_frame)

    # Canvas (K线 + 红绿背景 + 均线 + 买卖点标注)
    canvas_frame = tk.Frame(right_frame, bg="#FAFAFA")
    canvas_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    canvas = tk.Canvas(canvas_frame, bg="#FAFAFA", highlightthickness=1,
                       highlightbackground="#DDD", height=380)
    canvas.pack(fill=tk.BOTH, expand=True)

    # 底部买卖点 + Martin 信息面板
    info_frame = tk.LabelFrame(right_frame, text="📋 N型买卖点 + Martin 仓位建议",
                               bg="#FAFAFA", font=("", 10, "bold"))
    info_frame.pack(fill=tk.X, padx=4, pady=(0, 6))
    info_txt = scrolledtext.ScrolledText(info_frame, height=8, font=("", 10), wrap=tk.WORD)
    info_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # ── 全项目存储 ──
    _all_results = {}  # code -> {name, prefix, kind, ma_score, n_info, df_daily, df_wk}

    # ════════ 字体应用 ════════
    def _apply_font():
        s = _font_size.get()
        f = ("Menlo", s)
        info_txt.config(font=f)
        for item in result_tree.get_children():
            pass  # Treeview 字体通过 style 改
        style = ttk.Style()
        style.configure("Treeview", font=f, rowheight=max(22, s*2+4))

    # ════════ 扫描逻辑 ════════
    def _scan():
        run_btn.config(state=tk.DISABLED, text="⏳ 扫描中...")
        scope = scope_var.get()
        pool = []
        if scope in ["ETF+个股", "仅ETF"]:
            pool += [(c, n, p, "ETF", cat) for c, n, p, cat in ETF_POOL]
        if scope in ["ETF+个股", "一个股"]:
            pool += [(c, n, p, "股票", "") for c, n, p in DEFENSE_POOL]

        status_lbl.config(text=f"正在扫描 {len(pool)} 只标的...", fg="#666")
        win.update()

        def _bg():
            results = []
            for i, item in enumerate(pool):
                if len(item) == 5:
                    code, name, prefix, kind, cat = item
                else:
                    code, name, prefix, kind = item
                    cat = ""
                try:
                    df_d = _fetch_daily(code, prefix, datalen=250)
                    df_w = _to_weekly(df_d)
                    df_w = _add_ma(df_w)
                    df_d = _add_ma(df_d, periods=(5, 10, 20))

                    # 多头排列检查
                    is_bull, score, detail = _check_ma_bullish_weekly(df_w)
                    if not is_bull:
                        continue

                    # N 型检查
                    n_info = _find_n_pattern(df_d, df_w)

                    results.append({
                        'code': code, 'name': name, 'prefix': prefix,
                        'kind': kind, 'cat': cat,
                        'ma_score': score, 'ma_detail': detail,
                        'n_info': n_info,
                        'df_daily': df_d, 'df_weekly': df_w,
                    })
                except Exception as e:
                    continue

            # 按 score 排序
            results.sort(key=lambda x: x['ma_score'], reverse=True)
            win.after(0, lambda: _render_list(results))

        threading.Thread(target=_bg, daemon=True).start()

    def _render_list(results):
        for i in result_tree.get_children():
            result_tree.delete(i)
        _all_results.clear()
        for r in results:
            _all_results[r['code']] = r
            n_tag = "🟢有N型" if r['n_info'] else "🟡多头"
            result_tree.insert("", tk.END, iid=r['code'], values=(
                r['name'], r['kind'], r['ma_score'], n_tag
            ))

        if results:
            # 默认选第一个
            first_code = results[0]['code']
            result_tree.selection_set(first_code)
            result_tree.see(first_code)
            _show_kline(first_code)
            status_lbl.config(text=f"✅ 扫到 {len(results)} 只多头排列 (有N型 {sum(1 for r in results if r['n_info'])})",
                              fg="#2E7D32")
        else:
            status_lbl.config(text="⚠️ 没扫到多头排列标的, 市场可能整体偏弱", fg="#E65100")
        run_btn.config(state=tk.NORMAL, text="▶ 一键扫描")

    result_tree.bind("<<TreeviewSelect>>", lambda e: _show_kline(result_tree.selection()[0]) if result_tree.selection() else None)
    result_tree.bind("<Double-1>", lambda e: _show_kline(result_tree.selection()[0]) if result_tree.selection() else None)

    # ════════ K线 Canvas 绘制 ════════
    def _show_kline(code):
        data = _all_results.get(code)
        if not data:
            return
        df_d = data['df_daily'].tail(80).reset_index(drop=True)
        df_w = data['df_weekly']
        n_info = data['n_info']

        canvas.delete("all")
        W = canvas.winfo_width() or 900
        H = canvas.winfo_height() or 380
        margin_left, margin_right, margin_top, margin_bottom = 60, 30, 30, 30
        chart_w = W - margin_left - margin_right
        chart_h = H - margin_top - margin_bottom

        n = len(df_d)
        if n < 5:
            return

        # 价格范围
        pad_ratio = 0.05
        price_min = df_d['low'].min()
        price_max = df_d['high'].max()
        price_span = price_max - price_min
        price_min -= price_span * pad_ratio
        price_max += price_span * pad_ratio

        def y_of(price):
            return margin_top + (price_max - price) / (price_max - price_min) * chart_h

        # ── 红绿背景 (N型区域) ──
        if n_info:
            # 买点之后 = 红色持仓区
            buy_idx = n_info['idx']['buy'] - (len(data['df_daily']) - len(df_d))
            buy_idx = max(0, min(buy_idx, n - 1))
            x_buy = margin_left + (buy_idx + 0.5) / n * chart_w
            canvas.create_rectangle(x_buy, margin_top, W - margin_right,
                                    H - margin_bottom,
                                    fill="#FFEBEE", outline="")
            # 起点到 peak1 = 第一段 (也红, 上涨中)
            start_idx = n_info['idx']['start'] - (len(data['df_daily']) - len(df_d))
            start_idx = max(0, min(start_idx, n - 1))
            x_start = margin_left + (start_idx + 0.5) / n * chart_w
            peak1_idx = n_info['idx']['peak1'] - (len(data['df_daily']) - len(df_d))
            peak1_idx = max(0, min(peak1_idx, n - 1))
            x_peak1 = margin_left + (peak1_idx + 0.5) / n * chart_w
            canvas.create_rectangle(x_start, margin_top, x_peak1,
                                    H - margin_bottom,
                                    fill="#FFFDE7", outline="")
        else:
            # 无 N 型但多头排列: 整体淡红背景
            canvas.create_rectangle(margin_left, margin_top, W - margin_right,
                                    H - margin_bottom,
                                    fill="#FFFBF5", outline="")

        # ── 网格 ──
        for i in range(5):
            y = margin_top + i / 4 * chart_h
            canvas.create_line(margin_left, y, W - margin_right, y,
                               fill="#EEE", dash=(2, 2))
            price = price_max - i / 4 * (price_max - price_min)
            canvas.create_text(margin_left - 5, y, text=f"{price:.2f}",
                               anchor=tk.E, font=("", 8), fill="#888")

        # ── K 线 ──
        cw = max(1, chart_w / n * 0.7)
        for i, row in df_d.iterrows():
            x = margin_left + (i + 0.5) / n * chart_w
            is_up = row['close'] >= row['open']
            body_col = "#E53935" if is_up else "#43A047"  # A股涨红跌绿
            # 影线
            canvas.create_line(x, y_of(row['high']), x, y_of(row['low']), fill=body_col)
            # 实体
            top = y_of(max(row['open'], row['close']))
            bot = y_of(min(row['open'], row['close']))
            canvas.create_rectangle(x - cw/2, top, x + cw/2, bot,
                                    fill=body_col, outline=body_col)

        # ── 均线 ──
        for ma_name, ma_col in [("MA5", "#FF9800"), ("MA10", "#2196F3"), ("MA20", "#9C27B0")]:
            if ma_name not in df_d.columns:
                continue
            pts = []
            for i, row in df_d.iterrows():
                if pd.isna(row[ma_name]): continue
                x = margin_left + (i + 0.5) / n * chart_w
                pts.extend([x, y_of(row[ma_name])])
            if len(pts) >= 4:
                canvas.create_line(*pts, fill=ma_col, width=1.5, smooth=True)

        # ── N 型标注 ──
        if n_info:
            idx_map = {}
            for key in ['start', 'peak1', 'trough', 'buy']:
                raw_idx = n_info['idx'][key]
                adj = raw_idx - (len(data['df_daily']) - len(df_d))
                idx_map[key] = max(0, min(adj, n - 1))

            # 标出 A→B→C→D
            for key, label, color in [
                ('start', 'A', '#757575'),
                ('peak1', 'B', '#E53935'),
                ('trough', 'C', '#43A047'),
                ('buy', 'D★买点', '#FF6F00'),
            ]:
                k = idx_map[key]
                row = df_d.iloc[k]
                x = margin_left + (k + 0.5) / n * chart_w
                y = y_of(row['high'])
                if key == 'buy':
                    canvas.create_text(x, y - 18, text=label, fill='#FF6F00',
                                       font=("", 9, "bold"))
                    canvas.create_line(x, y - 15, x, y - 5, arrow=tk.LAST,
                                       arrowshape=(8, 8, 3), fill='#FF6F00', width=2)
                else:
                    canvas.create_text(x, y - 12, text=label, fill=color,
                                       font=("", 9))

            # 止损 + 止盈线
            sl_y = y_of(n_info['stop_loss'])
            tp_y = y_of(n_info['take_profit'])
            canvas.create_line(margin_left, sl_y, W - margin_right, sl_y,
                               fill="#F44336", width=1.5, dash=(5, 3))
            canvas.create_text(margin_left + 5, sl_y - 6,
                               text=f"止损 {n_info['stop_loss']:.2f}",
                               fill="#F44336", font=("", 9))
            canvas.create_line(margin_left, tp_y, W - margin_right, tp_y,
                               fill="#4CAF50", width=1.5, dash=(5, 3))
            canvas.create_text(margin_left + 5, tp_y + 12,
                               text=f"止盈 {n_info['take_profit']:.2f}",
                               fill="#4CAF50", font=("", 9))

        # ── 标题 ──
        last_close = df_d['close'].iloc[-1]
        canvas.create_text(W // 2, 12,
                           text=f"{data['name']} ({data['code']})  收盘={last_close:.2f}  均线分={data['ma_score']}",
                           fill="#333", font=("", 10, "bold"))

        # ── 信息面板 ──
        info_txt.config(state=tk.NORMAL)
        info_txt.delete("1.0", tk.END)
        now = time.strftime("%Y-%m-%d %H:%M")
        txt = f"🕐 {now}\n"
        txt += f"═══════════════════════════════════\n"
        txt += f"📈 标的: {data['name']} ({data['code']}) [{data['kind']}]\n"
        txt += f"🎯 均线状态: {data['ma_detail']}\n"
        txt += f"═══════════════════════════════════\n"
        if n_info:
            txt += f"🟢 N型形态 ✓ 已识别\n"
            txt += f"   A点(起点): {n_info['start_date'].strftime('%m-%d')}\n"
            txt += f"   B点(第一波峰): {n_info['peak1_date'].strftime('%m-%d')}\n"
            txt += f"   C点(回调底): {n_info['trough_date'].strftime('%m-%d')}  回调幅度={n_info['retrace_pct']:.1f}%\n"
            txt += f"   D点(买点★): {n_info['buy_date'].strftime('%m-%d')}\n\n"
            txt += f"💰 买卖点:\n"
            txt += f"   🟢 买入价: {n_info['buy_price']:.2f}\n"
            txt += f"   🔴 止损价: {n_info['stop_loss']:.2f}  (幅度 {(n_info['buy_price']-n_info['stop_loss'])/n_info['buy_price']*100:.1f}%)\n"
            txt += f"   🟢 止盈价: {n_info['take_profit']:.2f}  (幅度 {(n_info['take_profit']-n_info['buy_price'])/n_info['buy_price']*100:.1f}%)\n"
            txt += f"   ⚖️ 盈亏比 R:R = 1:{n_info['rr_ratio']}\n"
            txt += f"   📊 ATR(14) = {n_info['atr']:.3f}\n\n"
            # Martin 仓位
            stop_pct = (n_info['buy_price'] - n_info['stop_loss']) / n_info['buy_price']
            txt += f"═══════════════════════════════════\n"
            txt += f"🧮 Martin 仓位建议 (凯利保守版):\n"
            for cap in [50000, 100000, 300000]:
                shares, advice = _martin_position(cap, n_info['buy_price'], stop_pct,
                                                    confidence=0.65)
                txt += f"   本金{cap:>7,}: {advice} → 约{shares}股\n"
        else:
            txt += f"🟡 多头排列 ✓  但未形成 N 型形态\n"
            txt += f"   → 等待回调不破 MA20 后再突破前高\n"
        info_txt.insert("1.0", txt)
        info_txt.config(state=tk.DISABLED)

    # ════════ ❓ 帮助弹窗 ════════
    def _show_help():
        help_win = tk.Toplevel(win)
        help_win.title("📖 做N战法说明")
        help_win.geometry("680x520")
        help_win.configure(bg="#FAFAFA")
        help_win.attributes('-topmost', True)
        htxt = scrolledtext.ScrolledText(help_win, font=("", 11), wrap=tk.WORD)
        htxt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        help_text = """\
📖 做N战法 — 使用说明
═══════════════════════════════════════════

🎯 核心原理
────────────
N型走势 = 上涨→回调→再上涨
= 主力资金"点火→洗盘→加速"
= 趋势+确认的高胜率形态

📐 三阶段识别
────────────
A→B:  第一波上涨 (至少+8%, 确认有主力点火)
B→C:  回调洗盘 (不破MA20, 回调幅度<50%, 确认洗盘不出货)
C→D:  第二波上涨 (突破B点新高 → N型确认 = 买入信号★)

✅ 选股条件
────────────
1. 周K MA5 > MA10 > MA20 (多头排列)
2. 三条均线向上发散 (开口扩大)
3. 三条均线斜率为正
4. 日线级别出现 N 型形态

💰 买卖点
────────────
🟢 买点: 第二波突破第一波高点 (D点)
🔴 止损: C点(回调底)下方
🟢 止盈: ATR×3 或 R:R ≥ 2:1 (盈亏比覆盖胜率)

🧮 Martin 仓位建议
────────────
凯利公式保守版: 仓位 = 胜率×30% / 止损幅度
示例: 胜率65% + 止损5% → 建议仓位 ~39% (取上限50%)

⚠️ 风险提示
────────────
• 止损必须严格执行! 跌破C点就离场
• 大盘环境差时 (见盘气候面板为💥), 胜率骤降
• 高波动标的适当缩小止损 (ATR自适应)
• 不要一次重仓, 分批建仓 + 移动止盈

🔗 相关功能
────────────
• 🌤️气候面板: 判断大盘环境 (绿柱多时回避)
• 📈MACD监控: 15min/60min MACD 配合确认
• 🔬做T回测: 日内做T策略 (注意A股T+1)
═══════════════════════════════════════════
"""
        htxt.insert("1.0", help_text)
        htxt.config(state=tk.DISABLED)

    help_btn.config(command=_show_help)
    run_btn.config(command=_scan)

    # 首次自动扫描
    win.after(500, _scan)

    return win


if __name__ == "__main__":
    show_n_pattern_dialog()
    tk.mainloop()
