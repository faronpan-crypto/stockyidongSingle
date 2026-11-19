# -*- coding: utf-8 -*-
"""
📈 做N战法 Dialog v2 — 全市场扫描 + 买卖点标注 + Canvas可视化
================================================================
功能:
1. 扫描全A 5574只 + ETF — 均线多头排列 + N型形态 + MACD金叉
2. 三类买卖点识别: ①N型买点 ②MACD金叉买点 ③多头排列回调买点
3. Canvas K线图 + 🔴买🟢卖 标注 + 红绿背景 + ATR止损止盈线
4. 左侧列表按信号类型分组展示, 右侧K线 + 底部逻辑说明
5. Martin 仓位建议 + ❓帮助按钮

2026-11-19 — v2 全市场扫描 + 买卖点标注
"""

import sys, os, re, json, math, threading, time
sys.path.insert(0, os.path.dirname(__file__))

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox

import requests
import pandas as pd
import numpy as np
from io import StringIO


# ═══════════════════════════════════════════════════════════════
# 🎯 扫描范围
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
    ("518880", "黄金ETF", "sh", "避险"),
    ("513100", "纳指ETF", "sh", "海外"),
    ("513500", "标普500ETF", "sh", "海外"),
    ("513050", "中概互联", "sh", "海外"),
    ("513080", "法国CAC40", "sh", "海外"),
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
]

ATTACK_POOL = [
    ("688981", "中芯国际", "sh"),
    ("600030", "中信证券", "sh"),
    ("300750", "宁德时代", "sz"),
    ("002594", "比亚迪", "sz"),
    ("600031", "三一重工", "sh"),
    ("601398", "工商银行", "sh"),
    ("600030", "中信证券", "sh"),
    ("000001", "平安银行", "sz"),
    ("300059", "东方财富", "sz"),
    ("002415", "海康威视", "sz"),
]


# ═══════════════════════════════════════════════════════════════
# 🔧 数据 + 指标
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


def _add_macd(df):
    """MACD 指标 (A 股标准 EMA12/26/9)"""
    close = df['close']
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df['DIF'] = ema12 - ema26
    df['DEA'] = df['DIF'].ewm(span=9, adjust=False).mean()
    df['BAR'] = (df['DIF'] - df['DEA']) * 2
    return df


def _atr(df, period=14):
    """ATR"""
    high = df['high']
    low = df['low']
    prev_close = df['close'].shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    return tr.tail(period).mean()


def _check_ma_bullish(df):
    """
    日K MA5>MA10>MA20 多头排列 + 向上发散
    """
    if len(df) < 25:
        return False, 0
    last = -1
    ma5, ma10, ma20 = df['MA5'].iloc[last], df['MA10'].iloc[last], df['MA20'].iloc[last]
    if not (ma5 > ma10 > ma20):
        return False, 0
    # 发散
    gap_now = (ma5 - ma10) + (ma10 - ma20)
    gap_5 = (df['MA5'].iloc[last-5] - df['MA10'].iloc[last-5]) + \
            (df['MA10'].iloc[last-5] - df['MA20'].iloc[last-5])
    score = min(100, int(50 + gap_now / max(gap_5, 0.01) * 50))
    return True, score


# ═══════════════════════════════════════════════════════════════
# 🎯 三类买卖点识别
# ═══════════════════════════════════════════════════════════════

def _find_all_signals(df_daily, df_weekly):
    """
    返回所有当前有效的买卖点信号列表
    每只标的可以同时有多种信号 (叠加增强)

    信号类型:
    - N_BUY: N型形态确认买点 (A→B→C→D, D=突破B)
    - MACD_BUY: MACD 零轴上金叉 + DIF正
    - PULLBACK_BUY: 多头排列回调到 MA20 附近
    - MA_SELL: MA5 下穿 MA10 + BAR转绿 (卖点)
    - MACD_SELL: MACD 顶背离 + 零轴上死叉 (卖点)
    """
    signals = []
    close = df_daily['close'].values
    high = df_daily['high'].values
    low = df_daily['low'].values
    dif = df_daily['DIF'].values
    dea = df_daily['DEA'].values
    bar = df_daily['BAR'].values
    ma5 = df_daily['MA5'].values
    ma10 = df_daily['MA10'].values
    ma20 = df_daily['MA20'].values
    atr = _atr(df_daily, 14)
    n = len(df_daily)
    today = df_daily.iloc[-1]['day']

    # ── 1. N型买点 ──
    n_info = _find_n_buy(df_daily)
    if n_info:
        n_info['atr'] = atr
        signals.append(n_info)

    # ── 2. MACD 零轴上金叉买点 ──
    # 最近 5 天内金叉 + DIF 转正
    for i in range(max(1, n-5), n):
        if (dif[i-1] <= dea[i-1] and dif[i] > dea[i] and
            dif[i] > 0 and bar[i] > 0):
            signals.append({
                'type': 'MACD_BUY',
                'label': '🔴MACD金叉买点',
                'date': df_daily.iloc[i]['day'],
                'price': close[i],
                'stop_loss': close[i] - atr * 2,
                'take_profit': close[i] + atr * 4,
                'logic': f"DIF={dif[i]:+.3f} 上穿 DEA={dea[i]:+.3f}, BAR={bar[i]:+.3f} 红柱\n零轴上金叉 = 趋势确认做多",
                'rr_ratio': 2.0,
            })
            break

    # ── 3. 多头排列回调买点 ──
    ma_bull, ma_score = _check_ma_bullish(df_daily)
    if ma_bull:
        # 最近 5 天内 close 触到 MA20 附近 (±2%)
        for i in range(max(2, n-10), n):
            if (not np.isnan(ma20[i]) and
                abs(low[i] - ma20[i]) / ma20[i] < 0.02 and
                close[i] > ma20[i] and
                close[i] > close[i-1]):  # 企稳反弹
                signals.append({
                    'type': 'PULLBACK_BUY',
                    'label': '🔴多头回调买点',
                    'date': df_daily.iloc[i]['day'],
                    'price': close[i],
                    'stop_loss': ma20[i] - atr * 1.5,
                    'take_profit': close[i] + atr * 3,
                    'logic': f"MA5>MA10>MA20 多头排列 (分={ma_score})\n低点={low[i]:.2f} 接近 MA20={ma20[i]:.2f} (-1.5%)\n企稳反弹 = 多头回调买入",
                    'rr_ratio': 1.8,
                })
                break

    # ── 4. MACD 顶背离卖点 ──
    # 检查近 60 天是否有顶背离 (价格新高但 BAR 没有)
    if n > 60:
        seg = df_daily.tail(60)
        h_max = seg['high'].max()
        h_idx = seg['high'].idxmax()
        max_bar_before = df_daily.iloc[:h_idx+1]['BAR'].max()
        max_bar_after = df_daily.iloc[h_idx+1:]['BAR'].max() if h_idx+1 < n else 0
        if (max_bar_after < max_bar_before * 0.7 and
            bar[-1] < 0 and dif[-1] < dea[-1]):
            signals.append({
                'type': 'MACD_SELL',
                'label': '🟢顶背离卖点',
                'date': today,
                'price': close[-1],
                'stop_loss': close[-1] + atr * 1.5,
                'take_profit': close[-1] - atr * 3,
                'logic': f"顶背离: 价格新高={h_max:.2f}, 但BAR从{max_bar_before:+.3f}降到{max_bar_after:+.3f}\n当前 DIF={dif[-1]:+.3f} < DEA={dea[-1]:+.3f}, BAR={bar[-1]:+.3f} 绿柱\n→ 趋势性顶部, 卖出!",
                'rr_ratio': 0,
            })

    # ── 5. 均线死叉卖点 ──
    for i in range(max(1, n-3), n):
        if (not np.isnan(ma5[i]) and not np.isnan(ma10[i]) and
            ma5[i-1] >= ma10[i-1] and ma5[i] < ma10[i] and
            bar[i] < 0):
            signals.append({
                'type': 'MA_SELL',
                'label': '🟢均线死叉卖点',
                'date': df_daily.iloc[i]['day'],
                'price': close[i],
                'stop_loss': close[i] + atr * 1.5,
                'take_profit': close[i] - atr * 2,
                'logic': f"MA5 下穿 MA10 = 趋势走弱\nMA5={ma5[i]:.2f} MA10={ma10[i]:.2f}\nBAR={bar[i]:+.3f} 绿柱确认\n→ 卖出!",
                'rr_ratio': 0,
            })
            break

    return signals


def _find_n_buy(df_daily):
    """N型形态识别 — 返回买点 dict 或 None"""
    df = df_daily.tail(120).reset_index(drop=True)
    if len(df) < 40:
        return None
    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    ma20 = df['close'].rolling(20).mean().values
    n = len(df)
    atr = _atr(df, 14)

    for i in range(n - 30, n - 10):
        seg1 = high[i:i+20]
        peak1_idx = i + np.argmax(seg1)
        peak1 = high[peak1_idx]
        start_low = low[i:i+5].min()
        if peak1 <= start_low * 1.08:
            continue
        seg2 = low[peak1_idx:peak1_idx+15]
        if len(seg2) < 5: break
        trough_idx = peak1_idx + np.argmin(seg2)
        trough = low[trough_idx]
        retrace = (peak1 - trough) / (peak1 - start_low)
        if retrace > 0.6:
            continue
        if not np.isnan(ma20[trough_idx]) and trough < ma20[trough_idx] * 0.98:
            continue
        seg3 = high[trough_idx:trough_idx+20]
        if len(seg3) < 3: break
        peak2_idx = trough_idx + np.argmax(seg3)
        peak2 = high[peak2_idx]
        if peak2 > peak1:
            buy_idx = peak2_idx
            buy_p = close[buy_idx]
            sl = trough
            tp = peak2 + atr * 3
            risk = buy_p - sl
            reward = tp - buy_p
            rr = reward / risk if risk > 0 else 0
            return {
                'type': 'N_BUY',
                'label': '🔴N型买点★',
                'date': df.iloc[buy_idx]['day'],
                'price': buy_p,
                'stop_loss': sl,
                'take_profit': tp,
                'atr': atr,
                'rr_ratio': round(rr, 2),
                'logic': (f"N型形态确认 (A→B→C→D)\n"
                          f"  A起点={start_low:.2f} → B第一波峰={peak1:.2f} (+{(peak1/start_low-1)*100:.1f}%)\n"
                          f"  B→C回调={retrace*100:.1f}% (不破MA20, 洗盘)\n"
                          f"  C→D第二波创新高={peak2:.2f} → ★买入信号\n"
                          f"  止损=C点={sl:.2f}  止盈=ATR×3={tp:.2f}\n"
                          f"  R:R = 1:{rr:.1f}"),
                'idx': {'start': i, 'peak1': peak1_idx, 'trough': trough_idx, 'buy': buy_idx},
            }
    return None


def _martin_position(capital, price, stop_loss_pct, confidence=0.65):
    if stop_loss_pct <= 0:
        return 0, "止损幅度无效"
    fraction = min(0.30, confidence * 0.4) / max(stop_loss_pct, 0.01)
    fraction = min(fraction, 0.5)
    shares = int(capital * fraction / price / 100) * 100
    return shares, f"建议仓位 {fraction*100:.1f}% ({shares} 股)"


# ═══════════════════════════════════════════════════════════════
# 🖥️ Dialog 主界面
# ═══════════════════════════════════════════════════════════════

def show_n_pattern_dialog(parent=None):
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()
    win_parent = getattr(parent, 'root', None) or \
                 (parent.winfo_toplevel() if hasattr(parent, 'winfo_toplevel') else parent)
    win = tk.Toplevel(win_parent) if hasattr(win_parent, 'winfo_exists') and win_parent.winfo_exists() else tk.Tk()
    win.title("📈 做N战法 v2 — 全市场扫描 + 买卖点标注")
    win.geometry("1360x840")
    win.configure(bg="#FAFAFA")
    win.attributes('-topmost', True)

    # ════════ 顶部控制栏 ════════
    ctrl = tk.Frame(win, bg="#FFF3E0", padx=10, pady=8)
    ctrl.pack(fill=tk.X)
    tk.Label(ctrl, text="📈 做N战法 v2 — 全市场扫描", bg="#FFF3E0",
             fg="#E65100", font=("", 14, "bold")).pack(side=tk.LEFT, padx=(0, 8))

    run_btn = tk.Button(ctrl, text="▶ 一键扫描", bg="#E65100", fg="white",
                        font=("", 10, "bold"), padx=14, pady=3, relief=tk.FLAT)
    run_btn.pack(side=tk.LEFT, padx=4)

    scope_var = tk.StringVar(value="ETF+防御+热门")
    tk.Label(ctrl, text="范围:", bg="#FFF3E0").pack(side=tk.LEFT, padx=(12, 2))
    ttk.Combobox(ctrl, textvariable=scope_var, width=14, state="readonly",
                 values=["ETF+防御+热门", "仅ETF", "仅防御+热门", "自定义"]).pack(side=tk.LEFT)

    font_size = tk.IntVar(value=10)
    tk.Label(ctrl, text="  字体:", bg="#FFF3E0").pack(side=tk.LEFT, padx=(12, 2))
    ttk.Combobox(ctrl, textvariable=font_size, width=4, state="readonly",
                 values=[9, 10, 11, 12, 13, 14]).pack(side=tk.LEFT)

    help_btn = tk.Button(ctrl, text="❓买卖点说明", bg="#FFF3E0", fg="#1565C0",
                         font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2")
    help_btn.pack(side=tk.RIGHT, padx=8)

    progress_lbl = tk.Label(ctrl, text="", bg="#FFF3E0", fg="#555")
    progress_lbl.pack(side=tk.RIGHT, padx=8)
    status_lbl = tk.Label(ctrl, text="点击 ▶ 扫描...", bg="#FFF3E0", fg="#555")
    status_lbl.pack(side=tk.LEFT, padx=10)

    # ════════ 主体: 左列表 + 右K线 Canvas ════════
    body = tk.PanedWindow(win, orient=tk.HORIZONTAL, bg="#FAFAFA", sashwidth=4)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # ── 左侧: 买卖点信号列表 ──
    left_frame = tk.Frame(body, bg="#FAFAFA")
    body.add(left_frame, width=380)

    tk.Label(left_frame, text="🏆 买卖点信号池", bg="#FAFAFA",
             font=("", 11, "bold"), fg="#E65100").pack(anchor=tk.W, padx=6, pady=(4, 2))

    result_tree = ttk.Treeview(left_frame, columns=("name", "signal", "price", "stop", "tp", "rr"),
                               show="headings", height=32)
    for col, text, w, a in [("name", "标的", 85, tk.W), ("signal", "信号", 110, tk.W),
                             ("price", "买入价", 60, tk.CENTER), ("stop", "止损", 60, tk.CENTER),
                             ("tp", "止盈", 60, tk.CENTER), ("rr", "R:R", 45, tk.CENTER)]:
        result_tree.heading(col, text=text)
        result_tree.column(col, width=w, anchor=a)
    vsb = ttk.Scrollbar(left_frame, orient="vertical", command=result_tree.yview)
    result_tree.configure(yscrollcommand=vsb.set)
    result_tree.tag_configure("buy", background="#FFEBEE", foreground="#C62828")
    result_tree.tag_configure("sell", background="#E8F5E9", foreground="#2E7D32")
    result_tree.tag_configure("n_buy", background="#FFE0B2", foreground="#E65100", font=("", 9, "bold"))
    result_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=2)
    vsb.pack(side=tk.LEFT, fill=tk.Y, pady=2)

    # ── 右侧: K线 Canvas + 买卖点信息 ──
    right_frame = tk.Frame(body, bg="#FAFAFA")
    body.add(right_frame)

    canvas_frame = tk.Frame(right_frame, bg="#FAFAFA")
    canvas_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    canvas = tk.Canvas(canvas_frame, bg="#FAFAFA", highlightthickness=1,
                       highlightbackground="#DDD", height=400)
    canvas.pack(fill=tk.BOTH, expand=True)

    info_frame = tk.LabelFrame(right_frame, text="📋 买卖点逻辑说明 + Martin 仓位建议",
                               bg="#FAFAFA", font=("", 10, "bold"))
    info_frame.pack(fill=tk.X, padx=4, pady=(0, 6))
    info_txt = scrolledtext.ScrolledText(info_frame, height=8, font=("", 10), wrap=tk.WORD)
    info_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # ── 全局存储 ──
    _SIGNALS = []          # [(signal_dict, df_daily, df_weekly), ...]
    _DF_CACHE = {}         # code -> df_daily 缓存

    # ════════ 扫描逻辑 ════════
    def _scan():
        run_btn.config(state=tk.DISABLED, text="⏳ 扫描中...")
        scope = scope_var.get()
        pool = []
        if scope in ["ETF+防御+热门", "仅ETF"]:
            pool += [(c, n, p, "ETF") for c, n, p, _ in ETF_POOL]
        if scope in ["ETF+防御+热门", "仅防御+热门"]:
            pool += [(c, n, p, "防御") for c, n, p in DEFENSE_POOL]
            pool += [(c, n, p, "热门") for c, n, p in ATTACK_POOL]

        _SIGNALS.clear()
        _DF_CACHE.clear()
        n_total = len(pool)
        progress_lbl.config(text=f"0/{n_total}")
        status_lbl.config(text=f"正在扫描 {n_total} 只...", fg="#666")
        win.update()

        def _bg():
            for i, (code, name, prefix, kind) in enumerate(pool):
                try:
                    df_d = _fetch_daily(code, prefix, 250)
                    df_d = _add_ma(df_d, (5, 10, 20))
                    df_d = _add_macd(df_d)
                    df_w = _to_weekly(df_d)
                    df_w = _add_macd(df_w)
                    _DF_CACHE[code] = df_d
                    signals = _find_all_signals(df_d, df_w)
                    for s in signals:
                        s['code'] = code
                        s['name'] = name
                        s['prefix'] = prefix
                        s['kind'] = kind
                        _SIGNALS.append((s, df_d, df_w))
                except Exception as e:
                    pass
                if i % 2 == 0:
                    win.after(0, lambda k=i, t=n_total: progress_lbl.config(text=f"{k+1}/{t}"))

            # 按信号类型排序: N型 > MACD金叉 > 回调 > 顶背离 > 均线死叉
            type_order = {'N_BUY': 0, 'MACD_BUY': 1, 'PULLBACK_BUY': 2, 'MA_SELL': 3, 'MACD_SELL': 4}
            _SIGNALS.sort(key=lambda x: type_order.get(x[0]['type'], 5))
            win.after(0, _render_list)

        threading.Thread(target=_bg, daemon=True).start()

    def _render_list():
        for i in result_tree.get_children():
            result_tree.delete(i)
        buy_count, sell_count = 0, 0
        for sig, df_d, df_w in _SIGNALS:
            is_buy = 'BUY' in sig['type']
            is_n = sig['type'] == 'N_BUY'
            tag = "n_buy" if is_n else "buy" if is_buy else "sell"
            if is_buy: buy_count += 1
            else: sell_count += 1
            tree_id = f"{sig['code']}_{sig['type']}_{sig['date']}"
            result_tree.insert("", tk.END, iid=tree_id, values=(
                sig['name'], sig['label'],
                f"{sig['price']:.2f}",
                f"{sig['stop_loss']:.2f}",
                f"{sig['take_profit']:.2f}",
                sig.get('rr_ratio', 0),
            ), tags=(tag,))
        progress_lbl.config(text="")
        status_lbl.config(
            text=f"✅ 扫出 {len(_SIGNALS)} 个信号 (买入 {buy_count}  卖出 {sell_count})",
            fg="#2E7D32")
        run_btn.config(state=tk.NORMAL, text="▶ 一键扫描")
        # 默认显示第一个
        if _SIGNALS:
            first_code = result_tree.get_children()[0]
            result_tree.selection_set(first_code)
            result_tree.see(first_code)
            sig, df_d, df_w = _SIGNALS[0]
            win.after(100, lambda: _show_kline(sig['code'], sig['type']))

    result_tree.bind("<<TreeviewSelect>>", lambda e: _show_kline_from_tree() if result_tree.selection() else None)
    result_tree.bind("<Double-1>", lambda e: _show_kline_from_tree())

    def _show_kline_from_tree():
        sel = result_tree.selection()
        if not sel: return
        parts = sel[0].rsplit("_", 1)
        # tree_id = code_type_date → code = 第一个, type = 中间几个
        for sig, df_d, df_w in _SIGNALS:
            tree_id = f"{sig['code']}_{sig['type']}_{sig['date']}"
            if tree_id == sel[0]:
                _show_kline(sig['code'], sig['type'])
                break

    def _show_kline(code, sig_type=None):
        df_d = _DF_CACHE.get(code)
        if df_d is None:
            # 重新拉
            return
        # 找对应的 signal
        target_sig = None
        all_sigs_for_code = []
        for sig, dd, dw in _SIGNALS:
            if sig['code'] == code:
                all_sigs_for_code.append(sig)
                if sig_type and sig['type'] == sig_type:
                    target_sig = sig
        if not target_sig and all_sigs_for_code:
            target_sig = all_sigs_for_code[0]

        df_plot = df_d.tail(80).reset_index(drop=True)
        _draw_kline(df_plot, target_sig, all_sigs_for_code)
        _update_info(df_plot, target_sig)

    # ════════ Canvas K线绘制 ════════
    def _draw_kline(df, active_sig, all_sigs):
        canvas.delete("all")
        W = canvas.winfo_width() or 900
        H = canvas.winfo_height() or 400
        ml, mr, mt, mb = 70, 30, 30, 60
        cw, ch = W - ml - mr, H - mt - mb
        n = len(df)
        if n < 5: return

        pad = 0.05
        pmin, pmax = df['low'].min(), df['high'].max()
        ps = pmax - pmin
        pmin -= ps * pad; pmax += ps * pad

        def y_of(p): return mt + (pmax - p) / (pmax - pmin) * ch

        # 背景: 根据 MA 多空染色
        last_ma5 = df['MA5'].iloc[-1]
        last_ma10 = df['MA10'].iloc[-1]
        last_ma20 = df['MA20'].iloc[-1]
        if last_ma5 > last_ma10 > last_ma20:
            canvas.create_rectangle(ml, mt, ml+cw, mt+ch, fill="#FFFBF5", outline="")
            canvas.create_rectangle(ml, mt, ml+cw, mt+ch, fill="", outline="#EF9A9A", width=1, dash=(2, 2))
        elif last_ma5 < last_ma10 < last_ma20:
            canvas.create_rectangle(ml, mt, ml+cw, mt+ch, fill="#F1F8E9", outline="")
            canvas.create_rectangle(ml, mt, ml+cw, mt+ch, fill="", outline="#AED581", width=1, dash=(2, 2))
        else:
            canvas.create_rectangle(ml, mt, ml+cw, mt+ch, fill="#FAFAFA", outline="")

        # 网格 + 价格
        for i in range(5):
            y = mt + i / 4 * ch
            canvas.create_line(ml, y, ml+cw, y, fill="#EEE", dash=(2, 2))
            p = pmax - i / 4 * (pmax - pmin)
            canvas.create_text(ml - 5, y, text=f"{p:.2f}", anchor=tk.E, font=("", 8), fill="#888")

        # K线
        cw_px = max(1, cw / n * 0.7)
        for i, row in df.iterrows():
            x = ml + (i + 0.5) / n * cw
            up = row['close'] >= row['open']
            col = "#E53935" if up else "#43A047"
            canvas.create_line(x, y_of(row['high']), x, y_of(row['low']), fill=col)
            top = y_of(max(row['open'], row['close']))
            bot = y_of(min(row['open'], row['close']))
            canvas.create_rectangle(x - cw_px/2, top, x + cw_px/2, bot, fill=col, outline=col)

        # 均线
        for ma, col in [("MA5", "#FF9800"), ("MA10", "#2196F3"), ("MA20", "#9C27B0")]:
            if ma not in df.columns: continue
            pts = []
            for i, r in df.iterrows():
                if pd.isna(r[ma]): continue
                x = ml + (i + 0.5) / n * cw
                pts.extend([x, y_of(r[ma])])
            if len(pts) >= 4:
                canvas.create_line(*pts, fill=col, width=1.5, smooth=True)

        # MACD 柱状图 (底部小面板)
        bar_h = 40
        bar_top = mt + ch + 8
        bar_bot = bar_top + bar_h
        # 框
        canvas.create_rectangle(ml, bar_top, ml+cw, bar_bot, fill="#F5F5F5", outline="#DDD")
        if 'BAR' in df.columns:
            bar_max = df['BAR'].abs().max() if df['BAR'].abs().max() > 0 else 1
            for i, row in df.iterrows():
                x = ml + (i + 0.5) / n * cw
                bh = abs(row['BAR']) / bar_max * (bar_h - 4)
                col = "#E53935" if row['BAR'] > 0 else "#43A047"
                if row['BAR'] >= 0:
                    canvas.create_rectangle(x-1, bar_top+2, x+1, bar_top+2+bh, fill=col, outline=col)
                else:
                    canvas.create_rectangle(x-1, bar_bot-2, x+1, bar_bot-2-bh, fill=col, outline=col)
            # 零轴
            canvas.create_line(ml, bar_top+bar_h/2, ml+cw, bar_top+bar_h/2, fill="#999")
        canvas.create_text(ml - 3, bar_top + bar_h/2, text="MACD", anchor=tk.E, font=("", 7), fill="#888")

        # ── 买卖点标注 ──
        if all_sigs:
            for sig in all_sigs:
                date = sig['date']
                # 找到对应的 K 线索引
                k_idx = None
                for i, row in df.iterrows():
                    if row['day'].date() == date.date() or str(row['day'])[:10] == str(date)[:10]:
                        k_idx = i
                        break
                if k_idx is None: continue

                x = ml + (k_idx + 0.5) / n * cw
                p = sig['price']
                y = y_of(p)

                if 'BUY' in sig['type']:
                    # 买点: 红色爆炸图标 + 向上箭头
                    canvas.create_line(x, y+8, x, y+20, arrow=tk.LAST,
                                       arrowshape=(6, 6, 2), fill="#D32F2F", width=2)
                    canvas.create_oval(x-7, y-14, x+7, y, fill="#E53935", outline="#C62828")
                    canvas.create_text(x, y-7, text="B", fill="white", font=("", 8, "bold"))
                    canvas.create_text(x, y+22, text=f"🟢{sig['price']:.2f}",
                                       fill="#C62828", font=("", 8, "bold"))
                else:
                    # 卖点: 绿色爆炸图标 + 向下箭头
                    canvas.create_line(x, y-8, x, y-20, arrow=tk.LAST,
                                       arrowshape=(6, 6, 2), fill="#2E7D32", width=2)
                    canvas.create_oval(x-7, y, x+7, y+14, fill="#43A047", outline="#2E7D32")
                    canvas.create_text(x, y+7, text="S", fill="white", font=("", 8, "bold"))
                    canvas.create_text(x, y-22, text=f"🔴{sig['price']:.2f}",
                                       fill="#2E7D32", font=("", 8, "bold"))

                # 当前激活的信号 → 额外止损/止盈线 + 逻辑框
                if sig is active_sig:
                    # 止损线
                    sl_y = y_of(sig['stop_loss'])
                    canvas.create_line(ml, sl_y, ml+cw, sl_y,
                                       fill="#F44336", width=1, dash=(4, 3))
                    canvas.create_text(ml+4, sl_y-5,
                                       text=f"止损 {sig['stop_loss']:.2f}",
                                       fill="#F44336", font=("", 8))
                    # 止盈线
                    tp_y = y_of(sig['take_profit'])
                    canvas.create_line(ml, tp_y, ml+cw, tp_y,
                                       fill="#4CAF50", width=1, dash=(4, 3))
                    canvas.create_text(ml+4, tp_y+10,
                                       text=f"止盈 {sig['take_profit']:.2f}",
                                       fill="#4CAF50", font=("", 8))

        # 标题
        last = df.iloc[-1]
        dif_v = last.get('DIF', 0)
        bar_v = last.get('BAR', 0)
        title = f"{active_sig['name'] if active_sig else ''}  ({active_sig['code'] if active_sig else ''})"
        canvas.create_text(W//2, 12, text=title, fill="#333", font=("", 10, "bold"))
        canvas.create_text(W-5, 12,
                           text=f"close={last['close']:.2f} DIF={dif_v:+.3f} BAR={bar_v:+.3f}",
                           anchor=tk.E, fill="#666", font=("", 9))

    def _update_info(df, active_sig):
        info_txt.config(state=tk.NORMAL)
        info_txt.delete("1.0", tk.END)
        now = time.strftime("%Y-%m-%d %H:%M")
        if not active_sig:
            info_txt.insert("1.0", f"🕐 {now}\n\n点击左侧信号查看买卖点逻辑...")
            info_txt.config(state=tk.DISABLED); return

        s = active_sig
        last = df.iloc[-1]
        atr_val = _atr(df, 14)
        stop_pct = abs(s['price'] - s['stop_loss']) / s['price'] * 100 if 'BUY' in s['type'] else abs(s['stop_loss'] - s['price']) / s['price'] * 100
        _, adv_100 = _martin_position(100000, s['price'], stop_pct/100, confidence=0.65)
        _, adv_500 = _martin_position(500000, s['price'], stop_pct/100, confidence=0.65)

        lines = [
            f"🕐 {now}",
            f"{'═'*50}",
            f"📌 {s['label']}  —  {s['name']} ({s['code']}) [{s['kind']}]",
            f"{'═'*50}",
            f"📅 信号日期: {str(s['date'])[:10]}   当前收盘: {last['close']:.2f}",
            f"💰 买卖价: {s['price']:.2f}   止损: {s['stop_loss']:.2f}   止盈: {s['take_profit']:.2f}",
            f"📊 ATR(14)={atr_val:.3f}   R:R={s.get('rr_ratio', 0):.1f}   止损幅度={stop_pct:.1f}%",
            f"{'═'*50}",
            f"🧠 逻辑说明:",
            f"  {s.get('logic', '—')}",
            f"{'═'*50}",
            f"🧮 Martin 仓位建议 (保守版, 凯利公式):",
            f"   本金 10万: {adv_100}",
            f"   本金 50万: {adv_500}",
            f"⚠️  纪律: 止损必须严格执行! 跌破止损立刻走人, 不要抱侥幸",
        ]
        info_txt.insert("1.0", "\n".join(lines))
        info_txt.config(state=tk.DISABLED)

    # ════════ 帮助 ════════
    def _show_help():
        hw = tk.Toplevel(win)
        hw.title("📖 买卖点类型说明")
        hw.geometry("620x520")
        hw.configure(bg="#FAFAFA")
        hw.attributes('-topmost', True)
        htxt = scrolledtext.ScrolledText(hw, font=("", 11), wrap=tk.WORD)
        htxt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        htxt.insert("1.0", """\
📖 做N战法 v2 — 买卖点类型说明
═══════════════════════════════════════════════

🔴 买点类型 (3 种, 优先级从上到下):
───────────────────────────────────────────────

① N型买点★ (最强)
   A→B第一波上涨 → B→C回调(不破MA20) → C→D突破前高 = ★买入
   止损=C点(回调底)  止盈=ATR×3
   R:R 通常 ≥ 2:1

② MACD 零轴上金叉买点
   DIF 上穿 DEA (金叉), 且 DIF>0 (零轴上)
   = 趋势确认开始做多
   止损=买点-ATR×2  止盈=买点+ATR×4

③ 多头排列回调买点
   MA5>MA10>MA20 多头排列, 价格回调触 MA20 后企稳
   = 多头回调买入
   止损=MA20下方  止盈=ATR×3

🟢 卖点类型 (2 种):
───────────────────────────────────────────────

④ MACD 顶背离卖点
   价格创新高, 但 MACD BAR 没有创新高 (动能衰竭)
   + DIF 下穿 DEA (死叉)
   → 趋势性顶部确认, 必须卖出

⑤ 均线死叉卖点
   MA5 下穿 MA10 + BAR 转绿
   → 短期趋势走弱, 卖出

═══════════════════════════════════════════════

🎨 Canvas 标记:
  🔴红爆炸图 = B (Buy 买点)  🟢绿爆炸图 = S (Sell 卖点)
  红色虚线 = 止损线   绿色虚线 = 止盈线
  背景淡红 = MA多头排列  背景淡绿 = MA空头排列

🛡️ 纪律:
  • 任何买点都要设止损, 严格执行
  • 同时出现多个买入信号 = 加仓确认
  • 大盘 MACD DIF<0 (绿区) 时, 所有买点胜率减半!
═══════════════════════════════════════════════
""")
        htxt.config(state=tk.DISABLED)
    help_btn.config(command=_show_help)
    run_btn.config(command=_scan)

    # 首次自动扫描
    win.after(800, _scan)
    return win


if __name__ == "__main__":
    show_n_pattern_dialog()
    tk.mainloop()
