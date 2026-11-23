# -*- coding: utf-8 -*-
"""
🏛️ 国家队持仓 Dialog — 宽基 ETF 份额变化 + 250日分位 + 指数对比
===============================================================
核心思路 (来自用户提供的视频方法):
  国家队 (汇金/证金/社保) 进出 → 宽基 ETF 份额变化 (代理指标, 最实时)
  → 250 日分位 = 当前份额 / 过去一年最高份额 → 0-100%
  → 分位高 = 重仓, 分位低 = 清仓
  → 策略: 分位>70% 买入, 持有一年, 超额收益约 10%

数据来源:
  上交所 ETF: akshare.fund_etf_scale_sse(date=YYYYMMDD)
  深交所 ETF: akshare.fund_etf_scale_szse()
  指数K线:   新浪 API
"""

import sys, os, re, json, math, threading, time, datetime
sys.path.insert(0, os.path.dirname(__file__))

import tkinter as tk
from tkinter import ttk, scrolledtext

import requests
import pandas as pd
import numpy as np
from io import StringIO

try:
    import akshare as ak
except ImportError:
    ak = None


# ═══════════════════════════════════════════════════════════════
# 🎯 国家队重点追踪的 20 只宽基 ETF (汇金 23 只样本)
# ═══════════════════════════════════════════════════════════════

TEAM_ETF_LIST = [
    # 沪深主板宽基 (汇金重仓)
    ("510300", "沪深300ETF华泰", "sh", "主板宽基", True),
    ("510310", "沪深300ETF易方达", "sh", "主板宽基", True),
    ("510360", "沪深300ETF广发", "sh", "主板宽基", False),
    ("510500", "中证500ETF南方", "sh", "中盘宽基", True),
    ("510510", "中证500ETF广发", "sh", "中盘宽基", False),
    ("512500", "中证500ETF华夏", "sh", "中盘宽基", False),
    ("510050", "上证50ETF华夏", "sh", "超大盘", True),
    ("510051", "上证50ETF易方达", "sh", "超大盘", False),
    # 科创板/创业板
    ("588000", "科创50ETF华夏", "sh", "科创板", True),
    ("588050", "科创50ETF易方达", "sh", "科创板", True),
    ("588080", "科创板F50ETF易方达", "sh", "科创板", False),
    ("159915", "创业板ETF易方达", "sz", "创业板", True),
    ("159952", "创业板ETF广发", "sz", "创业板", False),
    # 红利/价值 (社保重仓)
    ("510880", "红利ETF华泰柏瑞", "sh", "红利价值", True),
    ("515180", "红利ETF易方达", "sh", "红利价值", True),
    ("515700", "中证红利ETF", "sh", "红利价值", False),
    ("510690", "消费龙头ETF", "sh", "消费", False),
    ("512100", "中证1000ETF南方", "sh", "小盘", True),
    ("159902", "中证1000ETF华夏", "sz", "小盘", False),
    # 跨境
    ("513100", "纳指100ETF华安", "sh", "海外", True),
]

INDEX_LIST = [
    ("000001", "上证指数", "sh"),
    ("399001", "深证成指", "sz"),
    ("399006", "创业板指", "sz"),
    ("000688", "科创50", "sh"),
    ("000016", "上证50", "sh"),
    ("000905", "中证500", "sh"),
    ("000852", "中证1000", "sh"),
]


# ═══════════════════════════════════════════════════════════════
# 🔧 数据抓取
# ═══════════════════════════════════════════════════════════════

CACHE_DIR = os.path.expanduser("~/.stockyidong_team_cache")
os.makedirs(CACHE_DIR, exist_ok=True)


def _fetch_index_daily(code, prefix, datalen=250):
    """新浪指数日K"""
    url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={prefix}{code}&scale=240&ma=no&datalen={datalen}"
    r = requests.get(url, timeout=10)
    df = pd.read_json(StringIO(r.text))
    df['day'] = pd.to_datetime(df['day'])
    for c in ['open', 'high', 'low', 'close', 'volume']:
        df[c] = df[c].astype(float)
    return df.sort_values('day').reset_index(drop=True)


def _fetch_etf_realtime(etf_list):
    """
    新浪实时行情 — 批量拉 ETF 当前价/成交额/量/涨跌
    etf_list: [(code, prefix, name), ...]
    返回: list of dict {code, name, prefix, price, volume, amount, chg_pct}
    """
    codes_str = ",".join(f"{p}{c}" for c, p, _ in etf_list)
    url = f"https://hq.sinajs.cn/list={codes_str}"
    headers = {"Referer": "https://finance.sina.com.cn"}
    try:
        r = requests.get(url, headers=headers, timeout=10)
        results = []
        for line in r.text.strip().split("\n"):
            if "=" not in line: continue
            name_part = line.split('"')[1]
            if not name_part.strip(): continue
            fields = name_part.split(",")
            if len(fields) < 10: continue
            raw_name = fields[0]
            try:
                price = float(fields[3])
                amount = float(fields[9]) / 1e8  # 亿
                # 涨跌: (当前 - 昨收) / 昨收
                prev_close = float(fields[2]) if fields[2] else price
                chg_pct = (price - prev_close) / prev_close * 100 if prev_close > 0 else 0
                # 成交量
                vol = float(fields[8])
                # 代码从 URL 里反推
                sym = line.split("_")[-1].split("=")[0]
                prefix = "sh" if sym.startswith("sh") else "sz"
                code = sym[2:]
                # 找匹配的 name
                name_match = next((n for c, p, n in etf_list if c == code), raw_name)
                results.append({
                    'code': code, 'prefix': prefix, 'name': name_match,
                    'price': price, 'amount_yi': round(amount, 2),
                    'volume': vol, 'chg_pct': round(chg_pct, 2),
                })
            except (ValueError, IndexError):
                continue
        return results
    except Exception:
        return []


def _fetch_etf_history_amount(code, prefix, datalen=60):
    """
    fund_etf_hist_sina 有 amount 列 (成交额)
    返回: Series of amount (亿元)
    """
    try:
        df = ak.fund_etf_hist_sina(symbol=f"{prefix}{code}")
        df['date'] = pd.to_datetime(df['date'])
        df['amount'] = df['amount'].astype(float) / 1e8  # 亿
        return df.sort_values('date').reset_index(drop=True).tail(datalen)
    except Exception:
        return pd.DataFrame(columns=['date', 'close', 'amount'])


def _calc_realtime_signals(etf_list, index_code, index_prefix):
    """
    同花顺"聪明资金"三个核心功能:
    1. 实时成交额放量检测 (今日成交额 / 20日均额 = 量比)
    2. 成交额放量 + 指数异动 = 大资金进场信号
    3. ETF 资金流向明细 (份额变化)

    返回: dict with keys 'realtime', 'volume_signals', 'index_move', 'flow'
    """
    # 实时行情
    realtime = _fetch_etf_realtime(etf_list)

    # 计算每个 ETF 的量比 (今日 / 20日均额)
    signals = []
    for r in realtime:
        try:
            hist = _fetch_etf_history_amount(r['code'], r['prefix'], 60)
            if hist.empty: continue
            amt_20 = hist['amount'].tail(20).mean()
            vol_ratio = r['amount_yi'] / amt_20 if amt_20 > 0 else 0
            # 指数历史涨跌相关性
            last_close = hist['close'].iloc[-1]
            prev_close = hist['close'].iloc[-2] if len(hist) > 1 else last_close
            day_chg = r['price'] / prev_close - 1  # 今日涨跌

            # 放量分级
            if vol_ratio >= 2.0: vol_tag = "🔥🔥巨量 2x+"
            elif vol_ratio >= 1.5: vol_tag = "🔥放量 1.5x"
            elif vol_ratio >= 1.2: vol_tag = "🟡温和 1.2x"
            elif vol_ratio <= 0.5: vol_tag = "❄️缩量"
            else: vol_tag = "✅正常"

            signals.append({
                **r, 'vol_ratio': round(vol_ratio, 2),
                'amt_20': round(amt_20, 2), 'day_chg_pct': round(day_chg * 100, 2),
                'vol_tag': vol_tag,
            })
        except Exception:
            continue

    # 指数对比 (今日涨跌)
    try:
        idx_df = _fetch_index_daily(index_code, index_prefix, 60)
        idx_today = idx_df.iloc[-1]
        idx_prev = idx_df.iloc[-2]
        idx_chg = (idx_today['close'] - idx_prev['close']) / idx_prev['close'] * 100
        index_move = {'name': next((n for c, _, n in INDEX_LIST if c == index_code), ""),
                      'close': idx_today['close'], 'chg_pct': round(idx_chg, 2)}
    except Exception:
        index_move = None

    # 综合信号: 放量 + 指数同向异动 = 国家队进场
    strong_signals = []
    if index_move:
        idx_chg = index_move['chg_pct']
        for s in signals:
            # 条件: 量比>=1.5 且 ETF 涨跌与指数同向
            if s['vol_ratio'] >= 1.5 and ((s['day_chg_pct'] > 0 and idx_chg > 0) or
                                           (s['day_chg_pct'] < 0 and idx_chg < 0)):
                strong_signals.append(s)

    return {
        'realtime': realtime,
        'signals': signals,
        'index': index_move,
        'strong': strong_signals,
    }


def _get_trade_dates(n=250):
    """生成最近 n 个可能的交易日 (跳过周末)"""
    today = datetime.date.today()
    dates = []
    d = today
    while len(dates) < n:
        if d.weekday() < 5:  # 非周末
            dates.append(d.strftime("%Y%m%d"))
        d -= datetime.timedelta(days=1)
    return sorted(dates)


def _fetch_etf_share_history(code, prefix, days_back=120):
    """
    拉 ETF 历史份额 (日度)
    上交所: akshare.fund_etf_scale_sse(date=YYYYMMDD) — 单日快照
    深交所: akshare.fund_etf_scale_szse() — 全量

    返回 DataFrame: date, shares
    """
    cache_file = os.path.join(CACHE_DIR, f"shares_{code}.csv")
    # 缓存有效期: 1 天
    today_str = datetime.date.today().strftime("%Y%m%d")
    need_refresh = True
    if os.path.exists(cache_file):
        mtime = datetime.date.fromtimestamp(os.path.getmtime(cache_file))
        if (datetime.date.today() - mtime).days < 2:
            need_refresh = False

    if not need_refresh:
        try:
            return pd.read_csv(cache_file, parse_dates=['date'])
        except Exception:
            pass

    trade_dates = _get_trade_dates(days_back)
    records = []

    if prefix == "sh":
        # 上交所: 单日循环
        for d in trade_dates:
            try:
                df = ak.fund_etf_scale_sse(date=d)
                row = df[df['基金代码'] == code]
                if not row.empty:
                    shares = float(row.iloc[0]['基金份额'])
                    records.append({'date': pd.to_datetime(d), 'shares': shares})
            except Exception:
                pass
    elif prefix == "sz":
        # 深交所: 全量一次拉
        try:
            df = ak.fund_etf_scale_szse()
            if '基金代码' in df.columns and '基金份额' in df.columns:
                # 只取 code 的最新份额 (深交所接口不一定有历史)
                row = df[df['基金代码'] == code]
                if not row.empty:
                    shares = float(row.iloc[0]['基金份额'])
                    today = trade_dates[-1]
                    records.append({'date': pd.to_datetime(today), 'shares': shares})
        except Exception:
            pass

    if records:
        df = pd.DataFrame(records).sort_values('date').reset_index(drop=True)
        df.to_csv(cache_file, index=False)
        return df
    return pd.DataFrame(columns=['date', 'shares'])


def _calc_percentile(df_shares, lookback=250):
    """
    计算 250 日分位
    当前份额 / max(过去 lookback 天最高份额, 过去最低份额归一化)

    返回: percentile (0-100), current, high_250, low_250, z_score
    """
    if df_shares.empty or len(df_shares) < 5:
        return None, None, None, None, None
    current = df_shares['shares'].iloc[-1]
    look = df_shares.tail(lookback)
    high = look['shares'].max()
    low = look['shares'].min()
    if high == low:
        return 50, current, high, low, 0
    percentile = (current - low) / (high - low) * 100
    # Z-score
    mean = look['shares'].mean()
    std = look['shares'].std()
    z = (current - mean) / std if std > 0 else 0
    return round(percentile, 1), round(current, 2), round(high, 2), round(low, 2), round(z, 2)


def _detect_change(df_shares, window=5):
    """
    检测国家队动作: 近 window 天份额变化
    返回: 日均变化(亿份), 累计变化(亿份), 方向标签
    """
    if df_shares.empty or len(df_shares) < window + 1:
        return 0, 0, "—"
    recent = df_shares.tail(window)['shares'].values
    prev = df_shares.iloc[-(window+1)]['shares']
    total_chg = (recent[-1] - prev) / 1e8  # 亿份
    daily_avg = total_chg / window
    if total_chg > 10:
        tag = "🟢 国家队大幅加仓"
    elif total_chg > 0:
        tag = "🟢 小额流入"
    elif total_chg > -10:
        tag = "🔴 小额流出"
    else:
        tag = "🔴 国家队大幅减持"
    return round(daily_avg, 2), round(total_chg, 2), tag


# ═══════════════════════════════════════════════════════════════
# 🖥️ Dialog 主界面
# ═══════════════════════════════════════════════════════════════

def show_team_national_dialog(parent=None):
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()
    win_parent = getattr(parent, 'root', None) or \
                 (parent.winfo_toplevel() if hasattr(parent, 'winfo_toplevel') else parent)
    win = tk.Toplevel(win_parent) if hasattr(win_parent, 'winfo_exists') and win_parent.winfo_exists() else tk.Tk()
    win.title("🏛️ 国家队持仓追踪 — ETF份额 + 250日分位 + 指数对比")
    win.geometry("1400x880")
    win.configure(bg="#F5F5F5")
    win.attributes('-topmost', True)

    # ════════ 顶部说明栏 ════════
    banner = tk.Frame(win, bg="#1A237E", height=40)
    banner.pack(fill=tk.X)
    banner.pack_propagate(False)
    tk.Label(banner, text="🏛️ 国家队持仓追踪  |  宽基ETF份额 = 大资金进出代理  |  数据滞后1-2天, 仅供参考",
             bg="#1A237E", fg="white", font=("", 11, "bold")).pack(side=tk.LEFT, padx=14, pady=8)

    # 三 Tab
    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # ── Tab1: ETF 份额 + 分位排行榜 ──
    tab1 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab1, text="📊 ETF份额分位排行榜")

    ctrl1 = tk.Frame(tab1, bg="#FAFAFA")
    ctrl1.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(ctrl1, text="🎯 国家队 250 日分位追踪", bg="#FAFAFA",
             fg="#1A237E", font=("", 13, "bold")).pack(side=tk.LEFT, padx=(0, 10))

    run_btn = tk.Button(ctrl1, text="▶ 扫描份额", bg="#1A237E", fg="white",
                        font=("", 10, "bold"), padx=12, pady=2, relief=tk.FLAT)
    run_btn.pack(side=tk.LEFT)
    progress_lbl = tk.Label(ctrl1, text="", bg="#FAFAFA", fg="#555")
    progress_lbl.pack(side=tk.LEFT, padx=10)

    help_btn = tk.Button(ctrl1, text="❓说明", bg="#FAFAFA", fg="#1A237E",
                         font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2")
    help_btn.pack(side=tk.RIGHT, padx=6)

    # 温度计: 国家队整体分位
    thermo_frame = tk.Frame(tab1, bg="#FAFAFA")
    thermo_frame.pack(fill=tk.X, padx=8, pady=(0, 4))
    thermo = tk.Canvas(thermo_frame, height=60, bg="#FAFAFA", highlightthickness=0)
    thermo.pack(fill=tk.X)
    thermo.bind("<Configure>", lambda e: _draw_thermo())

    result_tree = ttk.Treeview(tab1, columns=("code", "name", "cat", "shares", "chg_5d", "pct", "z", "action"),
                               show="headings", height=20)
    for col, text, w, a in [
        ("code", "代码", 60, tk.CENTER),
        ("name", "ETF名称", 150, tk.W),
        ("cat", "类别", 80, tk.CENTER),
        ("shares", "份额(亿)", 85, tk.E),
        ("chg_5d", "5日变化(亿)", 95, tk.E),
        ("pct", "250日分位", 90, tk.CENTER),
        ("z", "Z-score", 75, tk.CENTER),
        ("action", "国家队动作", 140, tk.W),
    ]:
        result_tree.heading(col, text=text)
        result_tree.column(col, width=w, anchor=a)
    result_tree.tag_configure("high", background="#E8F5E9")  # 分位高
    result_tree.tag_configure("low", background="#FFEBEE")   # 分位低
    result_tree.tag_configure("buy", background="#FFF9C4")    # 大幅加仓
    result_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    # ── Tab2: 指数 K 线 + 国家队加仓事件标注 ──
    tab2 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab2, text="📈 指数K线 + 国家队事件")

    ctrl2 = tk.Frame(tab2, bg="#FAFAFA")
    ctrl2.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(ctrl2, text="🗺️ 指数走势 vs 国家队加仓节奏", bg="#FAFAFA",
             fg="#1A237E", font=("", 13, "bold")).pack(side=tk.LEFT, padx=(0, 10))

    idx_var = tk.StringVar(value="000001 上证指数")
    idx_opts = [f"{c} {n}" for c, n, _ in INDEX_LIST]
    ttk.Combobox(ctrl2, textvariable=idx_var, values=idx_opts, width=18, state="readonly").pack(side=tk.LEFT)
    tk.Button(ctrl2, text="▶ 对比", bg="#1A237E", fg="white",
              font=("", 10, "bold"), padx=12, pady=2, relief=tk.FLAT).pack(side=tk.LEFT, padx=8)

    canvas2 = tk.Canvas(tab2, bg="#FAFAFA", height=380, highlightthickness=1, highlightbackground="#DDD")
    canvas2.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    idx_info = tk.Label(tab2, text="", bg="#FAFAFA", fg="#333", font=("", 10))
    idx_info.pack(anchor=tk.W, padx=8, pady=4)

    # ── Tab3: 🔥 盘中放量检测 (同花顺"聪明资金") ──
    tab3 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab3, text="🔥盘中放量+大资金信号")

    ctrl3 = tk.Frame(tab3, bg="#FAFAFA")
    ctrl3.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(ctrl3, text="🔥 宽基 ETF 盘中放量检测  |  放量 + 指数异动 = 国家队进场",
             bg="#FAFAFA", fg="#1A237E", font=("", 12, "bold")).pack(side=tk.LEFT)

    idx3_var = tk.StringVar(value="000001 上证指数")
    idx3_opts = [f"{c} {n}" for c, n, _ in INDEX_LIST]
    tk.Label(ctrl3, text=" 对比指数:", bg="#FAFAFA").pack(side=tk.LEFT, padx=(12, 2))
    ttk.Combobox(ctrl3, textvariable=idx3_var, values=idx3_opts, width=16, state="readonly").pack(side=tk.LEFT)

    scan3_btn = tk.Button(ctrl3, text="▶ 放量扫描", bg="#E65100", fg="white",
                          font=("", 10, "bold"), padx=10, pady=2, relief=tk.FLAT)
    scan3_btn.pack(side=tk.LEFT, padx=8)

    # 指数异动提示
    idx3_alert = tk.Label(tab3, text="", bg="#FFF3E0", fg="#E65100",
                          font=("", 11, "bold"), anchor=tk.W, padx=12, pady=8)
    idx3_alert.pack(fill=tk.X, padx=8, pady=(0, 4))

    # 大资金进场列表
    big_money_frame = tk.LabelFrame(tab3, text="🏆 大资金进场信号 (放量≥1.5x + 指数同向)",
                                    bg="#FAFAFA", fg="#C62828", font=("", 10, "bold"))
    big_money_frame.pack(fill=tk.X, padx=8, pady=4)
    big_money_lbl = tk.Label(big_money_frame, text="▶ 点击扫描...", bg="#FAFAFA",
                             fg="#333", font=("", 10), justify=tk.LEFT, anchor=tk.W)
    big_money_lbl.pack(fill=tk.X, padx=10, pady=8)

    # 全量表格
    tree3 = ttk.Treeview(tab3, columns=("code", "name", "price", "chg", "amount", "amt20", "ratio", "tag"),
                         show="headings", height=16)
    for col, text, w, a in [
        ("code", "代码", 60, tk.CENTER),
        ("name", "ETF名称", 140, tk.W),
        ("price", "现价", 60, tk.CENTER),
        ("chg", "涨跌%", 70, tk.CENTER),
        ("amount", "成交额(亿)", 90, tk.E),
        ("amt20", "20日均额", 85, tk.E),
        ("ratio", "量比", 65, tk.CENTER),
        ("tag", "放量级别", 120, tk.W),
    ]:
        tree3.heading(col, text=text)
        tree3.column(col, width=w, anchor=a)
    tree3.tag_configure("hot", background="#FFEBEE", foreground="#C62828")
    tree3.tag_configure("warm", background="#FFF3E0", foreground="#E65100")
    tree3.tag_configure("cold", background="#E8F5E9", foreground="#2E7D32")
    tree3.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))

    # ── Tab4: 💸 ETF 资金流向明细 ──
    tab4 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab4, text="💸 ETF资金流向(份额)")

    ctrl4 = tk.Frame(tab4, bg="#FAFAFA")
    ctrl4.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(ctrl4, text="💸 ETF 资金流向  |  份额增加=资金流入  份额减少=资金流出",
             bg="#FAFAFA", fg="#1A237E", font=("", 12, "bold")).pack(side=tk.LEFT)

    scan4_btn = tk.Button(ctrl4, text="▶ 扫描份额变化", bg="#1565C0", fg="white",
                          font=("", 10, "bold"), padx=10, pady=2, relief=tk.FLAT)
    scan4_btn.pack(side=tk.LEFT, padx=8)

    flow_info = tk.Label(tab4, text="份额变化数据来自上交所/深交所公开快照 (T+1 发布)",
                         bg="#E3F2FD", fg="#1565C0", font=("", 10), anchor=tk.W, padx=12, pady=6)
    flow_info.pack(fill=tk.X, padx=8, pady=(0, 4))

    # 双列: 流入榜 | 流出榜
    flow_body = tk.Frame(tab4, bg="#FAFAFA")
    flow_body.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    inflow_frame = tk.LabelFrame(flow_body, text="🟢 资金流入榜 (份额增加 Top)",
                                 bg="#FAFAFA", fg="#2E7D32", font=("", 10, "bold"))
    inflow_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
    tree4_in = ttk.Treeview(inflow_frame, columns=("name", "chg", "pct", "action"),
                            show="headings", height=14)
    for col, text, w in [("name", "ETF", 130), ("chg", "份额变(亿)", 80),
                          ("pct", "变化%", 70), ("action", "国家队动作", 110)]:
        tree4_in.heading(col, text=text); tree4_in.column(col, width=w)
    tree4_in.tag_configure("hot", background="#E8F5E9", foreground="#2E7D32")
    tree4_in.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    outflow_frame = tk.LabelFrame(flow_body, text="🔴 资金流出榜 (份额减少 Top)",
                                  bg="#FAFAFA", fg="#C62828", font=("", 10, "bold"))
    outflow_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(4, 0))
    tree4_out = ttk.Treeview(outflow_frame, columns=("name", "chg", "pct", "action"),
                             show="headings", height=14)
    for col, text, w in [("name", "ETF", 130), ("chg", "份额变(亿)", 80),
                          ("pct", "变化%", 70), ("action", "国家队动作", 110)]:
        tree4_out.heading(col, text=text); tree4_out.column(col, width=w)
    tree4_out.tag_configure("hot", background="#FFEBEE", foreground="#C62828")
    tree4_out.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab5: 逻辑说明 + 策略
    tab5 = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab5, text="📖 策略说明 + 回测")
    explain_txt = scrolledtext.ScrolledText(tab5, font=("", 11), wrap=tk.WORD)
    explain_txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    # ── 全局数据 ──
    _ETF_RESULTS = []  # [(code, name, prefix, cat, shares_df, percentile, chg5d, action_tag)]
    _THERMO_DATA = {'avg_pct': 0, 'buy_count': 0, 'sell_count': 0, 'level': "⏳ 等待扫描"}

    # ════════ 温度计绘制 ════════
    def _draw_thermo():
        thermo.delete("all")
        W = thermo.winfo_width() or 1200
        H = thermo.winfo_height() or 60
        t = _THERMO_DATA

        # 标题
        lvl = t['level']
        lvl_color = {
            "重仓": "#2E7D32", "加仓": "#1565C0", "观望": "#6A1B9A",
            "减持": "#E65100", "轻仓": "#C62828", "等待": "#888",
        }
        for k, c in lvl_color.items():
            if k in lvl:
                thermo.create_text(W//2, 14, text=f"🎯 国家队整体仓位: {lvl}",
                                   fill=c, font=("", 11, "bold"))
                break

        # 温度计条
        bar_top = 24; bar_h = 22; pad = 20
        bar_w = W - pad * 2
        x0 = pad; y_top = bar_top

        # 背景
        thermo.create_rectangle(x0, y_top, x0+bar_w, y_top+bar_h,
                                fill="#ECEFF1", outline="#B0BEC5")
        # 分三段色
        pct = t['avg_pct']
        if pct >= 70:
            col1, col2, col3 = "#66BB6A", "#81C784", "#A5D6A7"  # 绿=重仓
        elif pct >= 40:
            col1, col2, col3 = "#42A5F5", "#64B5F6", "#90CAF9"  # 蓝=中等
        else:
            col1, col2, col3 = "#EF5350", "#E57373", "#EF9A9A"  # 红=轻仓
        w1 = int(bar_w * min(pct, 100) / 100)
        thermo.create_rectangle(x0, y_top, x0+w1, y_top+bar_h,
                                fill=col1, outline="")
        thermo.create_rectangle(x0, y_top, x0+w1, y_top+bar_h//2,
                                fill=col2, outline="")  # 高光
        # 刻度
        for i, p in enumerate([0, 25, 50, 75, 100]):
            x = x0 + bar_w * p / 100
            thermo.create_line(x, y_top-2, x, y_top+bar_h+2, fill="#999")
            thermo.create_text(x, y_top+bar_h+14, text=f"{p}%", fill="#666", font=("", 8))
        # 当前值
        thermo.create_text(W-pad, y_top+bar_h+14,
                           text=f"当前均值={pct:.0f}%  |  加仓={t['buy_count']}只  减持={t['sell_count']}只",
                           anchor=tk.E, fill="#333", font=("", 9, "bold"))

    # ════════ 扫描 ════════
    def _scan():
        run_btn.config(state=tk.DISABLED, text="⏳ 扫描中...")
        _ETF_RESULTS.clear()

        def _bg():
            n = len(TEAM_ETF_LIST)
            for i, (code, name, prefix, cat, is_core) in enumerate(TEAM_ETF_LIST):
                try:
                    df = _fetch_etf_share_history(code, prefix, days_back=120)
                    if df.empty:
                        continue
                    pct, cur, high250, low250, z = _calc_percentile(df, 120)
                    d_avg, d_total, action = _detect_change(df, window=5)
                    _ETF_RESULTS.append({
                        'code': code, 'name': name, 'prefix': prefix,
                        'cat': cat, 'is_core': is_core,
                        'df': df, 'pct': pct, 'current_shares': cur,
                        'high': high250, 'low': low250, 'z': z,
                        'chg_daily': d_avg, 'chg_total': d_total, 'action': action,
                    })
                except Exception as e:
                    pass
                win.after(0, lambda k=i, t=n: progress_lbl.config(text=f"{k+1}/{t}"))

            # 排序: 分位降序
            _ETF_RESULTS.sort(key=lambda x: -(x['pct'] or 0))
            win.after(0, _render_tab1)

        threading.Thread(target=_bg, daemon=True).start()

    def _render_tab1():
        for i in result_tree.get_children():
            result_tree.delete(i)
        valid = [r for r in _ETF_RESULTS if r.get('pct') is not None]
        buy_count = sum(1 for r in valid if "加仓" in r['action'])
        sell_count = sum(1 for r in valid if "减持" in r['action'])
        avg_pct = np.mean([r['pct'] for r in valid]) if valid else 0

        _THERMO_DATA['avg_pct'] = avg_pct
        _THERMO_DATA['buy_count'] = buy_count
        _THERMO_DATA['sell_count'] = sell_count
        if avg_pct >= 70:
            _THERMO_DATA['level'] = "🟢 国家队重仓 (分位≥70%)"
        elif avg_pct >= 50:
            _THERMO_DATA['level'] = "🔵 国家队中性偏多 (50-70%)"
        elif avg_pct >= 30:
            _THERMO_DATA['level'] = "🟡 国家队中性 (30-50%)"
        else:
            _THERMO_DATA['level'] = "🔴 国家队轻仓 (分位<30%)"
        win.after(50, _draw_thermo)

        for r in valid:
            tag = ""
            if r['pct'] >= 70: tag = "high"
            elif r['pct'] <= 30: tag = "low"
            if "大幅加仓" in r['action']: tag = "buy"
            result_tree.insert("", tk.END, values=(
                r['code'], r['name'], r['cat'],
                f"{r['current_shares']/1e8:.1f}" if r['current_shares'] else "—",
                f"{r['chg_total']:+.1f}",
                f"{r['pct']:.0f}%",
                f"{r['z']:+.1f}",
                r['action'],
            ), tags=(tag,))
        progress_lbl.config(text=f"✅ 扫出 {len(valid)} 只 | 平均分位 {avg_pct:.0f}%")
        run_btn.config(state=tk.NORMAL, text="▶ 扫描份额")

        # Tab3 策略说明
        _render_tab3(avg_pct, buy_count, sell_count, valid)

    def _render_tab3(avg_pct, buy_c, sell_c, results):
        explain_txt.config(state=tk.NORMAL); explain_txt.delete("1.0", tk.END)
        now = time.strftime("%Y-%m-%d %H:%M")
        lines = [
            f"🕐 诊断时间: {now}",
            f"{'═'*55}",
            f"🏛️ 国家队整体仓位分位: {avg_pct:.0f}%",
            f"   加仓 {buy_c} 只  |  减持 {sell_c} 只",
            f"{'═'*55}",
            "",
            "📚 国家队持仓追踪 — 完整方法论",
            f"{'─'*55}",
            "",
            "一、谁是国家队:",
            "  • 中央汇金 (3.56万亿): 绝对主力, 重仓国有大行 + 宽基ETF, 守底仓",
            "  • 中国证金: 维稳辅助, 持有金融蓝筹及专项ETF",
            "  • 社保基金 (5571亿): 长线价值, 700+家, 偏好高端制造/消费龙头",
            "  • 养老金/外管局: 配置型, 低波动高股息",
            "",
            "二、核心量化方法 (来自视频):",
            "  1️⃣ 宽基ETF份额 = 国家队进出代理指标 (散户极少大额申购)",
            "  2️⃣ 250日分位 = (当前份额 - 250日最低) / (250日最高 - 250日最低) × 100%",
            "      → 解决总市值膨胀导致绝对值不可比的问题",
            "  3️⃣ 分位>70% = 国家队重仓买入信号",
            "      分位<30% = 国家队清仓卖出信号",
            "  4️⃣ 策略: 重仓时买入, 持有一年 → 回测超额收益约 10%",
            "",
            "三、历史对照 (作者视频提到):",
            "  • 2015年牛市顶: 国家队接近满仓 → 后暴跌",
            "  • 2020-2021年顶: 国家队减仓 → 后回调",
            "  • 2024年924行情前: 国家队重仓布局 → 后暴涨",
            "",
            "四、⚠️ 关键限制 (评论区提醒):",
            "  • 持仓数据滞后: 季报披露, 滞后1-2个月",
            "  • ETF份额是代理指标, 不是官方持仓",
            "  • 回测10%超额收益是历史结果, 不保证未来",
            "  • 知道的人多了 → 有效性可能下降",
            "",
            "五、国家队 2026年动作时间线 (作者视频):",
            "  • Q1: 汇金减持 1.18 万亿宽基ETF (沪深300流出最集中)",
            "  • 7月: 国新动用 500亿稳市 + 诚通百亿买入 → 单月净流入 3000亿",
            "  • 8月: 流出 760亿",
            "  • 9月: 净流入 450亿",
            "  • 10月: 单月净流入 3700亿 (比前三月加起来还多!)",
            "  • 11月: 9-13日流出 425亿 → 16-19日流入 956亿",
            "  • 估算下半年净买入 ≈ 4700 亿 (汇金样本)",
            "",
            "六、当前扫描 Top5 国家队重仓:",
        ]
        # 重仓 Top5
        top5 = sorted(results, key=lambda x: -(x['pct'] or 0))[:5]
        for i, r in enumerate(top5, 1):
            lines.append(f"  {i}. {r['name']:20s} 分位={r['pct']:.0f}%  {r['action']}")

        low5 = sorted(results, key=lambda x: (x['pct'] or 0))[:5]
        lines.append("\n七、当前扫描 Top5 国家队轻仓:")
        for i, r in enumerate(low5, 1):
            lines.append(f"  {i}. {r['name']:20s} 分位={r['pct']:.0f}%  {r['action']}")

        lines.extend([
            "",
            f"{'═'*55}",
            "🧭 操作建议:",
            f"{'─'*55}",
        ])
        if avg_pct >= 70:
            lines.append("  ✅ 国家队重仓 → 可以买入宽基ETF + 国家队重仓个股")
            lines.append("     重点: 银行 (中国银行/农行/工行) + 红利 + 白酒龙头")
        elif avg_pct >= 50:
            lines.append("  🟡 国家队中等仓位 → 精选 DIF正 + MACD红柱 的板块")
            lines.append("     回避 DIF负 的下跌通道板块")
        elif avg_pct >= 30:
            lines.append("  🟠 国家队轻仓 → 只做防御 (红利/长江电力/银行)")
            lines.append("     仓位建议 20-30%, 回避进攻")
        else:
            lines.append("  🔴 国家队极轻仓 → 谨慎! 等国家队重新进场再动手")
            lines.append("     仓位建议 0-10%, 空仓等待信号")

        lines.extend([
            "",
            "⚠️  风险提示: 本文档内容仅为行业情况展示, 不构成投资建议。",
            "    ETF份额是国家队持仓的代理指标, 不是官方持仓数据。",
            "    回测收益是历史结果, 不代表未来表现。",
        ])
        explain_txt.insert("1.0", "\n".join(lines))
        explain_txt.config(state=tk.DISABLED)

    # ════════ 帮助 ════════
    def _show_help():
        hw = tk.Toplevel(win)
        hw.title("📖 国家队追踪说明")
        hw.geometry("560x480")
        hw.configure(bg="#FAFAFA")
        hw.attributes('-topmost', True)
        htxt = scrolledtext.ScrolledText(hw, font=("", 11), wrap=tk.WORD)
        htxt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        htxt.insert("1.0", """\
🏛️ 国家队持仓追踪 — 数据源说明
═══════════════════════════════════════════════

📊 数据来源:
  • 上交所 ETF 份额: akshare.fund_etf_scale_sse(date=YYYYMMDD)
    官方公开, 日度更新 (T+1 发布)
  • 深交所 ETF 份额: akshare.fund_etf_scale_szse()
    官方公开, 日度更新
  • 指数K线: 新浪财经 API (实时)

📐 250日分位算法:
  percentile = (当前份额 - 250日最低) / (250日最高 - 250日最低) × 100%
  
  为什么要分位而不是绝对值?
  → ETF 总规模随市场膨胀, 0.5万亿 份额在 2020 年算重仓,
    2024 年只能算中等。分位消除了这个偏差。

🎯 信号规则:
  ≥70% → 国家队重仓买入 → 🟢 买入信号
  40-70% → 国家队中性 → 🔵 观望
  ≤30% → 国家队清仓 → 🔴 卖出信号

🧪 5日变化检测:
  近 5 天累计份额变化 (亿份)
  >10亿 → 大幅加仓 | >0 → 小额流入
  <-10亿 → 大幅减持 | <0 → 小额流出

📁 数据缓存:
  ~/.stockyidong_team_cache/shares_{code}.csv
  自动刷新 (2天)

⚠️  注意事项:
  • ETF 份额 = 代理指标, 不是官方持仓
  • 散户也能申购, 但大额申购几乎都是机构
  • 数据滞后 1-2 天 (T+1 发布)
  • 不构成投资建议
═══════════════════════════════════════════════
""")
        htxt.config(state=tk.DISABLED)
    help_btn.config(command=_show_help)
    run_btn.config(command=_scan)

    # ════════ Tab3: 盘中放量扫描 ════════
    def _scan_volume():
        scan3_btn.config(state=tk.DISABLED, text="⏳ 扫描中...")

        # 取核心 ETF 列表
        core_list = [(c, p, n) for c, n, p, _, _ in TEAM_ETF_LIST if _]

        def _bg():
            # 取指数
            sel = idx3_var.get()
            idx_code, idx_name = sel.split(" ", 1)
            idx_prefix = next((p for c, n, p in INDEX_LIST if c == idx_code), "sh")
            result = _calc_realtime_signals(core_list, idx_code, idx_prefix)
            win.after(0, lambda: _render_tab3_volume(result))

        threading.Thread(target=_bg, daemon=True).start()

    def _render_tab3_volume(result):
        for i in tree3.get_children(): tree3.delete(i)
        for s in result['signals']:
            tag = "hot" if s['vol_ratio'] >= 1.5 else "warm" if s['vol_ratio'] >= 1.0 else "cold"
            tree3.insert("", tk.END, values=(
                s['code'], s['name'], f"{s['price']:.3f}",
                f"{s['day_chg_pct']:+.2f}%",
                f"{s['amount_yi']:.1f}", f"{s['amt_20']:.1f}",
                f"{s['vol_ratio']:.2f}", s['vol_tag'],
            ), tags=(tag,))

        # 指数异动提示
        idx_m = result['index']
        if idx_m:
            idx3_alert.config(
                text=f"📌 对比指数: {idx_m['name']}  收盘={idx_m['close']:.2f}  今日涨跌={idx_m['chg_pct']:+.2f}%",
                fg="#E65100" if abs(idx_m['chg_pct']) > 1 else "#1565C0")
        else:
            idx3_alert.config(text="⚠️ 指数数据拉取失败")

        # 大资金进场信号
        strong = result['strong']
        if strong:
            lines = ["🏆 大资金进场信号 (放量≥1.5x + 指数同向):\n"]
            for s in strong:
                direction = "📈 指数涨 + ETF放量 = 国家队扫货" if s['day_chg_pct'] > 0 else \
                           "📉 指数跌 + ETF放量 = 国家队护盘承接"
                lines.append(f"  🔥 {s['name']:22s} 量比={s['vol_ratio']:.2f}x  成交额={s['amount_yi']:.1f}亿  涨跌={s['day_chg_pct']:+.2f}%")
                lines.append(f"     {direction}")
            big_money_lbl.config(text="\n".join(lines), fg="#C62828")
        else:
            big_money_lbl.config(text="⚠️ 今日无大资金进场信号 (放量不够或方向不一致)", fg="#555")

        scan3_btn.config(state=tk.NORMAL, text="▶ 放量扫描")

    scan3_btn.config(command=_scan_volume)

    # ════════ Tab4: 资金流向 (份额) ════════
    def _scan_flow():
        scan4_btn.config(state=tk.DISABLED, text="⏳ 扫描中...")

        def _bg():
            # 用已有的 ETF 份额缓存 + 计算变化
            flow_list = []
            for etf in TEAM_ETF_LIST[:12]:
                code, name, prefix, cat, is_core = etf
                cache = os.path.join(CACHE_DIR, f"shares_{code}.csv")
                if not os.path.exists(cache):
                    continue
                try:
                    df = pd.read_csv(cache, parse_dates=['date'])
                    if len(df) < 3: continue
                    latest = df['shares'].iloc[-1]
                    prev = df['shares'].iloc[-2]
                    chg = latest - prev
                    pct = chg / prev * 100 if prev > 0 else 0
                    # 国家队动作
                    if chg > 1e8: action = "🟢 国家队大幅加仓"
                    elif chg > 0: action = "🟢 小额流入"
                    elif chg < -1e8: action = "🔴 国家队大幅减持"
                    else: action = "🔴 小额流出"
                    flow_list.append({
                        'name': name, 'code': code, 'chg_yi': round(chg/1e8, 2),
                        'pct': round(pct, 2), 'action': action,
                        'cat': cat, 'is_core': is_core,
                    })
                except Exception:
                    continue
            # 也可以直接调 akshare 拉今天的数据计算
            win.after(0, lambda: _render_tab4_flow(flow_list))

        threading.Thread(target=_bg, daemon=True).start()

    def _render_tab4_flow(flow_list):
        for i in tree4_in.get_children(): tree4_in.delete(i)
        for i in tree4_out.get_children(): tree4_out.delete(i)

        # 从已有的 ETF_RESULTS 也拿数据 (更完整)
        if not flow_list:
            # 用 _ETF_RESULTS
            for r in _ETF_RESULTS:
                if r.get('current_shares') and len(r.get('df', [])) >= 2:
                    df = r['df']
                    chg = df['shares'].iloc[-1] - df['shares'].iloc[-2]
                    pct = chg / df['shares'].iloc[-2] * 100 if df['shares'].iloc[-2] > 0 else 0
                    if chg > 1e8: action = "🟢 大幅加仓"
                    elif chg > 0: action = "🟢 小额流入"
                    elif chg < -1e8: action = "🔴 大幅减持"
                    else: action = "🔴 小额流出"
                    flow_list.append({
                        'name': r['name'], 'code': r['code'],
                        'chg_yi': round(chg/1e8, 2), 'pct': round(pct, 2),
                        'action': action,
                    })

        inflow = sorted([f for f in flow_list if f['chg_yi'] > 0],
                        key=lambda x: -x['chg_yi'])
        outflow = sorted([f for f in flow_list if f['chg_yi'] < 0],
                         key=lambda x: x['chg_yi'])

        for f in inflow:
            tree4_in.insert("", tk.END, values=(
                f"{f['name'][:14]:14s}", f"{f['chg_yi']:+.1f}", f"{f['pct']:+.1f}%",
                f['action']))
        for f in outflow:
            tree4_out.insert("", tk.END, values=(
                f"{f['name'][:14]:14s}", f"{f['chg_yi']:+.1f}", f"{f['pct']:+.1f}%",
                f['action']))

        total_in = sum(f['chg_yi'] for f in inflow)
        total_out = sum(f['chg_yi'] for f in outflow)
        net = total_in + total_out
        flow_info.config(
            text=f"🟢 合计流入 {total_in:+.1f}亿份  |  🔴 合计流出 {total_out:+.1f}亿份  |  净额 {net:+.1f}亿份  |  "
                 f"数据来自上交所/深交所公开快照 (T+1 发布)"
        )
        scan4_btn.config(state=tk.NORMAL, text="▶ 扫描份额变化")

    scan4_btn.config(command=_scan_flow)

    # Tab2: 指数K线
    def _draw_idx_kline():
        sel = idx_var.get()
        code, name = sel.split(" ", 1)
        prefix = next((p for c, n, p in INDEX_LIST if c == code), "sh")
        try:
            df = _fetch_index_daily(code, prefix, 250)
            _draw_kline_on_canvas(canvas2, df, name)
            idx_info.config(text=f"{name} ({prefix}{code})  收盘={df['close'].iloc[-1]:.2f}  250日分位=—")
        except Exception as e:
            idx_info.config(text=f"❌ 拉取失败: {e}")

    def _draw_kline_on_canvas(canvas_w, df, title):
        canvas_w.delete("all")
        W = canvas_w.winfo_width() or 1200
        H = canvas_w.winfo_height() or 380
        ml, mr, mt, mb = 70, 30, 30, 50
        cw, ch = W - ml - mr, H - mt - mb
        n = len(df)
        if n < 5: return

        pad = 0.05
        pmin, pmax = df['low'].min(), df['high'].max()
        ps = pmax - pmin
        pmin -= ps * pad; pmax += ps * pad

        def y_of(p): return mt + (pmax - p) / (pmax - pmin) * ch

        # 背景
        canvas_w.create_rectangle(ml, mt, ml+cw, mt+ch, fill="#FAFAFA", outline="#DDD")
        # 网格
        for i in range(5):
            y = mt + i / 4 * ch
            canvas_w.create_line(ml, y, ml+cw, y, fill="#EEE", dash=(2, 2))
            p = pmax - i / 4 * (pmax - pmin)
            canvas_w.create_text(ml-5, y, text=f"{p:.0f}", anchor=tk.E, font=("", 8), fill="#888")

        # K线
        cw_px = max(1, cw / n * 0.7)
        for i, row in df.iterrows():
            x = ml + (i + 0.5) / n * cw
            up = row['close'] >= row['open']
            col = "#E53935" if up else "#43A047"
            canvas_w.create_line(x, y_of(row['high']), x, y_of(row['low']), fill=col)
            top = y_of(max(row['open'], row['close']))
            bot = y_of(min(row['open'], row['close']))
            canvas_w.create_rectangle(x-cw_px/2, top, x+cw_px/2, bot, fill=col, outline=col)

        # 国家队加仓事件标注 (基于份额变化)
        for r in _ETF_RESULTS:
            if r.get('chg_total', 0) > 10:  # 大幅加仓
                df_sh = r['df']
                if df_sh.empty: continue
                # 找最近加仓时间
                last_grow_date = df_sh.tail(5).iloc[-1]['date']
                # 在指数 df 找对应位置
                for i, row in df.iterrows():
                    if row['day'].date() == last_grow_date.date():
                        x = ml + (i + 0.5) / n * cw
                        y = y_of(row['low'])
                        canvas_w.create_line(x, y-18, x, y-28, arrow=tk.LAST,
                                             arrowshape=(5,5,2), fill="#1A237E", width=2)
                        canvas_w.create_text(x, y-32, text="🏛️国家队加仓",
                                             fill="#1A237E", font=("", 8, "bold"))
                        break

        # MA
        for ma, col in [(df['close'].rolling(20).mean(), "#FF9800"),
                        (df['close'].rolling(60).mean(), "#2196F3")]:
            pts = []
            for i, v in enumerate(ma.values):
                if np.isnan(v): continue
                x = ml + (i + 0.5) / n * cw
                pts.extend([x, y_of(v)])
            if len(pts) >= 4:
                canvas_w.create_line(*pts, fill=col, width=1.5, smooth=True)

        canvas_w.create_text(W//2, 12, text=f"{title}  (250日)  +MA20/MA60  +国家队事件",
                             fill="#1A237E", font=("", 10, "bold"))

    # Tab2 的"对比"按钮已通过 ctrl2 里需要一个 Button
    for child in ctrl2.winfo_children():
        if child.cget('text') == "▶ 对比":
            child.config(command=_draw_idx_kline)
            break

    # Tab3 默认填充策略说明
    _render_tab3(0, 0, 0, [])

    # 首次自动扫描
    win.after(500, _scan)
    return win


if __name__ == "__main__":
    show_team_national_dialog()
    tk.mainloop()
