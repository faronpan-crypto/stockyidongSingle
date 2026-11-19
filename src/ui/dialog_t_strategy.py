# ─────────────────────────────────────────────────────────────────────────────
# 🎯 做T策略回测 Dialog — 早买午卖反向买卖 + 量化因子分析 + AI 解读
# ─────────────────────────────────────────────────────────────────────────────
# 入口: show_t_strategy_backtest_dialog(parent)
# 依赖: akshare, requests, pandas, numpy, tkinter
# ─────────────────────────────────────────────────────────────────────────────

import os
import sys
import time
import re
import json
import threading
import traceback
import hashlib
from collections import defaultdict
from datetime import datetime, timedelta

import tkinter as tk
from tkinter import ttk, scrolledtext

import pandas as pd
import numpy as np

# ── 可选用 ttkbootstrap (项目已有) ──
try:
    import ttkbootstrap as _ttkbs
    _USE_BS = True
except Exception:
    _USE_BS = False

# ═══════════════════════════════════════════════════════════════
# 📚 全 A 股代码库 — AKShare + 本地 CSV 缓存 (5500+只)
# ═══════════════════════════════════════════════════════════════

_A_SHARE_CSV = os.path.join(os.path.expanduser("~"), ".stockyidong_a_share.csv")
_A_SHARE_TTL_SEC = 24 * 3600  # 缓存 24h

# 指数 + ETF 补充 (AKShare stock_info_a_code_name 不含)
_INDEX_ETF_EXTRA = [
    # 主要指数 (新浪支持)
    ("000001", "上证指数"), ("399001", "深证成指"), ("399006", "创业板指"),
    ("000688", "科创50"), ("000016", "上证50"), ("000905", "中证500"),
    ("000852", "中证1000"), ("000300", "沪深300"), ("000019", "黄金9999"),
    ("399300", "沪深300(深)"), ("399905", "中证500(深)"),
    # 主流 ETF
    ("510300", "沪深300ETF"), ("510500", "中证500ETF"), ("588000", "科创50ETF"),
    ("510050", "上证50ETF"), ("512100", "中证1000ETF"),
    ("512480", "半导体ETF"), ("515070", "人工智能ETF"), ("512000", "券商ETF"),
    ("512170", "医疗ETF"), ("512660", "军工ETF"), ("515790", "光伏ETF"),
    ("515030", "新能源车ETF"), ("512880", "证券ETF"), ("518880", "黄金ETF"),
    ("513100", "纳指ETF"), ("513500", "标普ETF"), ("513050", "中概ETF"),
    ("159915", "创业板ETF"), ("159949", "创业板50ETF"), ("159919", "沪深300ETF"),
]

def load_all_stocks(force_refresh=False):
    """
    返回 [(code, name), ...] — 含全 A 股 + 指数 + ETF
    优先读本地 CSV (秒开), 过期/强制则 AKShare 刷新 (5s)
    """
    result = []

    # 1. 先加指数+ETF (固定, 不依赖网络)
    result.extend(_INDEX_ETF_EXTRA)

    # 2. 全 A 股: 读缓存 / AKShare 刷新
    need_fetch = force_refresh or not os.path.exists(_A_SHARE_CSV)
    if not need_fetch and os.path.exists(_A_SHARE_CSV):
        mtime = os.path.getmtime(_A_SHARE_CSV)
        if time.time() - mtime > _A_SHARE_TTL_SEC:
            need_fetch = True

    if need_fetch:
        try:
            import akshare as ak
            df = ak.stock_info_a_code_name()
            if df is not None and len(df) > 1000:
                df.to_csv(_A_SHARE_CSV, index=False)
                for _, row in df.iterrows():
                    code = str(row['code']).strip()
                    name = str(row['name']).strip()
                    if len(code) == 6 and name:
                        result.append((code, name))
        except Exception:
            pass  # 网络挂了就只用缓存

    # 3. 读已有缓存兜底
    if not need_fetch or not any(c in ["600519"] for c, _ in result):
        if os.path.exists(_A_SHARE_CSV):
            try:
                df = pd.read_csv(_A_SHARE_CSV, dtype={'code': str})
                for _, row in df.iterrows():
                    code = str(row.get('code', '')).strip()
                    name = str(row.get('name', '')).strip()
                    if len(code) == 6 and name:
                        result.append((code, name))
            except Exception:
                pass

    # 4. 去重 (code 唯一, 指数/ETF 优先)
    seen = set()
    dedup = []
    for code, name in result:
        if code not in seen:
            seen.add(code)
            dedup.append((code, name))

    return dedup

def format_stock_options(stocks):
    """把 [(code, name), ...] 转成下拉框用的 ["code name", ...]"""
    return [f"{c} {n}" for c, n in stocks]

# ═══════════════════════════════════════════════════════════════
# 📡 数据层 — 新浪直连 API (分钟级, 东方财富已挂)
# ═══════════════════════════════════════════════════════════════

_T_MIN_CACHE = {}   # (symbol, scale, datalen) → (df, timestamp)
_T_MIN_CACHE_TTL = 120

def _to_sina_symbol(code, kind="stock"):
    code = str(code).strip()
    if code.startswith("6") or code.startswith("5") or code.startswith("88") or code.startswith("89"):
        return f"sh{code}"
    if code.startswith("399") or code.startswith("899"):
        return f"sz{code}"
    return f"sz{code}"

def fetch_minute(code, kind="stock", scale=15, datalen=500):
    """拉分钟级数据 (新浪直连, 东方财富分钟接口已挂)"""
    import requests as _r
    sym = _to_sina_symbol(code, kind)
    ck = (sym, scale, datalen)
    now = time.time()
    if ck in _T_MIN_CACHE:
        _cdf, _cts = _T_MIN_CACHE[ck]
        if now - _cts < _T_MIN_CACHE_TTL and _cdf is not None:
            return _cdf.copy()

    url = (f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"CN_MarketData.getKLineData?symbol={sym}&scale={scale}&ma=no&datalen={datalen}")
    try:
        resp = _r.get(url, timeout=15,
                      headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'})
        if resp.status_code != 200 or not resp.text.strip():
            return None
        data = json.loads(resp.text)
    except Exception:
        return None
    if not data:
        return None

    df = pd.DataFrame(data)
    for c in ['open', 'high', 'low', 'close', 'volume']:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    df['day'] = pd.to_datetime(df['day'])
    df['date'] = df['day'].dt.date
    df['time'] = df['day'].dt.strftime('%H:%M')
    df = df.sort_values('day').reset_index(drop=True)
    _T_MIN_CACHE[ck] = (df.copy(), now)
    return df


# ═══════════════════════════════════════════════════════════════
# 🔧 回测引擎核心 — A 股合法做 T 两种模式
#
#   模式 A: INTRADAY — 底仓对冲做 T (日内闭环, 合法, 卖老仓买回)
#           day[i] 卖高位 (已有底仓) → 同一天低位买回
#   模式 B: T1_TRADE — T+N 隔日交易 (完全合规 A 股 T+1)
#           day[i] 买入 → day[i+gap] 卖出
# ═══════════════════════════════════════════════════════════════

# 标准 15min 时间戳 (新浪收盘时间)
T_15MIN_TIMES = ['09:45','10:00','10:15','10:30','10:45','11:00','11:15','11:30',
                 '13:15','13:30','13:45','14:00','14:15','14:30','14:45','15:00']

# ── 模式 A: 底仓对冲 (日内) ──
# 合法规则: 你已持有底仓, 当天先卖底仓 (高位), 再买回 (低位)
#          → 本质是"先卖后买"的日内对冲, 卖的是老仓, 合法
INTRADAY_STRATEGIES = [
    # (卖时间, 买时间, 说明) — 卖底仓→低位买回, 卖价>买价 就赚
    ('10:00', '14:30', '开盘30min卖底仓→尾盘低位买回'),
    ('10:15', '14:00', '10点卖底仓→午后低位买回'),
    ('10:30', '13:30', '中段卖底仓→下午初低位买回'),
    ('09:45', '14:45', '开盘卖底仓→尾盘买回 (全天T)'),
    ('11:00', '14:15', '上午末卖底仓→午后低位买回'),
]

# ── 模式 B: T+N 隔日交易 (T+1/T+2 合规) ──
# 合法规则: 当天买入, T+N 日才能卖出 (N≥1 完全合规)
T1_TRADE_STRATEGIES = [
    # (买时间, 卖时间, gap_days, 说明) — T日买 → T+gap 日卖
    ('09:45', '09:45', 1, '早盘买→次日早盘卖 (T+1, 最经典)'),
    ('09:45', '10:00', 1, '早盘买→次日10点卖'),
    ('09:45', '13:15', 1, '早盘买→次日下午第一根卖'),
    ('09:45', '14:45', 1, '早盘买→次日尾盘卖 (T+1持有久)'),
    ('10:00', '14:30', 1, '10点买→次日尾盘卖'),
    ('13:15', '10:00', 1, '下午买→次日早盘卖 (低吸)'),
    ('09:45', '09:45', 2, '早盘买→2日后早盘卖 (T+2)'),
    ('09:45', '10:00', 3, '早盘买→3日后卖 (波段)'),
]

# 旧常量兼容 (让 UI 下拉框可选)
STRATEGIES = (
    [('INTRADAY', s[0], s[1], s[2]) for s in INTRADAY_STRATEGIES]
    + [('T1_TRADE', s[0], s[1], s[2], s[3]) for s in T1_TRADE_STRATEGIES]
)


def _get_price_at(sub_df, time_str, col='open'):
    """在某一天的分钟数据里取指定时间戳的价格"""
    rows = sub_df[sub_df['time'] == time_str]
    if len(rows) == 0:
        return None
    v = rows[col].iloc[0]
    return float(v) if pd.notna(v) else None


def run_t_backtest(code, kind="stock", scale=15, strategy=None,
                   days_limit=None, df_raw=None,
                   mode=None, buy_time=None, sell_time=None, gap_days=None,
                   market_df=None, market_kind="index"):
    """
    🎯 单只股票早买午卖做T回测

    Args:
        code: 6位代码
        kind: stock/etf/index
        scale: 15/30
        strategy: (buy_time, sell_time, label)
        days_limit: 只看最近N天
        df_raw: 已拉好的 df (避免重复拉)
        market_df: 大盘指数 df (用于因子相关性)

    Returns:
        dict: {
            "ok": bool, "code", "kind", "strategy",
            "trade_days": N, "win_rate", "avg_pnl", "expect_pnl",
            "max_win", "max_loss", "profit_factor",
            "records": [每天明细],
            "factor": {振幅分组, 早盘涨跌, 大盘相关, ...},
            "ai_input": {...结构化因子喂AI},
        }
    """
    # ── 解析 strategy ──
    # 支持三种输入格式:
    #   1. ('INTRADAY', sell_t, buy_t, label) — 底仓对冲日内做T
    #   2. ('T1_TRADE', buy_t, sell_t, gap, label) — T+N 隔日交易
    #   3. None → 默认跑 INTRADAY_STRATEGIES[0]
    if strategy is None:
        # 默认同时跑两种模式的默认策略 (让数据说话)
        return run_both_modes_backtest(code, kind, scale, days_limit, df_raw)

    # 判断 strategy 类型
    if len(strategy) >= 2 and strategy[0] in ('INTRADAY', 'T1_TRADE'):
        mode = strategy[0]
        if mode == 'INTRADAY':
            sell_t, buy_t = strategy[1], strategy[2]
            s_label = strategy[3]
            gap_days = 0  # 日内
        else:  # T1_TRADE
            buy_t, sell_t, gap_days = strategy[1], strategy[2], int(strategy[3])
            s_label = strategy[4]
    else:
        # 旧格式 (buy_t, sell_t, label) — 自动判断
        buy_t, sell_t, s_label = strategy
        mode = 'INTRADAY' if mode is None else mode
        gap_days = int(gap_days) if gap_days else 0

    # 跨日参数覆盖
    if buy_time: buy_t = buy_time
    if sell_time: sell_t = sell_time
    if gap_days is not None and gap_days != 0:
        mode = 'T1_TRADE'

    if df_raw is None:
        df_raw = fetch_minute(code, kind=kind, scale=scale, datalen=500)
    if df_raw is None or len(df_raw) < 80:
        return {"ok": False, "error": "分钟数据不足"}

    dates = sorted(df_raw['date'].unique())
    if days_limit and len(dates) > days_limit:
        dates = dates[-days_limit:]

    # ── 按模式构造 records ──
    records = []
    if mode == 'INTRADAY':
        # ═══ 模式 A: 底仓对冲日内做 T ═══
        # 合法: 卖已有底仓 (高位) → 同一天低位买回
        # pnl = (sell_p - buy_p) / buy_p * 100  # 卖高买低赚钱
        for trade_date in dates:
            sub = df_raw[df_raw['date'] == trade_date]
            if len(sub) < 10: continue

            # 卖底仓时刻 + 低位买回时刻 (同一天)
            sp = _get_price_at(sub, sell_t, 'open')  # 卖在该根开盘价
            bp = _get_price_at(sub, buy_t, 'open')   # 买在该根开盘价

            if sp is None or bp is None or bp <= 0: continue

            pnl = (sp - bp) / bp * 100  # 卖底仓 (高位) → 买回 (低位)
            high = float(sub['high'].max()); low = float(sub['low'].min())
            amp = (high - low) / bp * 100

            records.append({
                'date': str(trade_date),
                'sell_p': round(sp, 2),  # 底仓对冲: 先卖
                'buy_p': round(bp, 2),   # 后买
                'pnl_pct': round(pnl, 3),
                'amp': round(amp, 2),
                'win': pnl > 0,
                'mode': 'INTRADAY',
                'day_offset': 0,
            })

    else:
        # ═══ 模式 B: T+N 隔日交易 ═══
        # 完全合规 A 股 T+1: day[i] 买 → day[i+gap] 卖
        for i in range(len(dates) - gap_days):
            buy_date = dates[i]
            sell_date = dates[i + gap_days]
            buy_sub = df_raw[df_raw['date'] == buy_date]
            sell_sub = df_raw[df_raw['date'] == sell_date]
            if len(buy_sub) < 8 or len(sell_sub) < 8: continue

            bp = _get_price_at(buy_sub, buy_t, 'open')
            sp = _get_price_at(sell_sub, sell_t, 'open')

            if bp is None or sp is None or bp <= 0: continue

            pnl = (sp - bp) / bp * 100
            day_high = float(buy_sub['high'].max()); day_low = float(buy_sub['low'].min())
            amp = (day_high - day_low) / bp * 100

            records.append({
                'date': str(buy_date),       # 买入日
                'sell_date': str(sell_date), # 卖出日
                'buy_p': round(bp, 2),
                'sell_p': round(sp, 2),
                'pnl_pct': round(pnl, 3),
                'amp': round(amp, 2),
                'win': pnl > 0,
                'mode': 'T1_TRADE',
                'day_offset': gap_days,
            })

    if not records:
        return {"ok": False,
                "error": (f"无有效交易日 ({mode}: 需要 {sell_t if mode=='INTRADAY' else buy_t}"
                          f"{' 同日 ' + buy_t if mode=='INTRADAY' else ' → T+'+str(gap_days)+' ' + sell_t})")}

    # ── 统一结果结构 ──
    records_processed = []
    for rec in records:
        # 统一字段 (mode A/B 兼容)
        out = dict(rec)
        if mode == 'INTRADAY':
            out['trade_desc'] = f"底仓对冲: {sell_t}卖→{buy_t}买回 (日内)"
        else:
            out['trade_desc'] = f"T+{gap_days}: {buy_t}买→T+{gap_days} {sell_t}卖"
        records_processed.append(out)

    records = records_processed
    rdf = pd.DataFrame(records)
    n = len(rdf)
    wins = rdf[rdf['win']]
    losses = rdf[~rdf['win']]

    win_rate = rdf['win'].mean() * 100
    avg_pnl = rdf['pnl_pct'].mean()
    exp_pnl = win_rate / 100 * avg_pnl * 100   # 胜率×平均 (数学期望)
    max_win = rdf['pnl_pct'].max()
    max_loss = rdf['pnl_pct'].min()
    pf = (wins['pnl_pct'].sum() / abs(losses['pnl_pct'].sum())
          if len(losses) > 0 and losses['pnl_pct'].sum() != 0 else float('inf'))

    # ── 因子分组分析 ──
    factor = {}
    # 振幅分组 (高/低)
    try:
        rdf['amp_grp'] = pd.qcut(rdf['amp'], 2, labels=['低振幅', '高振幅'])
        amp_factor = {}
        for g, s in rdf.groupby('amp_grp'):
            amp_factor[str(g)] = {
                'n': len(s), 'wr': round(s['win'].mean()*100, 1),
                'avg': round(s['pnl_pct'].mean(), 3), 'amp': round(s['amp'].mean(), 2)
            }
        factor['振幅分组'] = amp_factor
    except Exception:
        pass

    # 早盘涨跌因子 (需要原始 records 里有 morning_pnl 字段)
    try:
        if 'morning_pnl' in rdf.columns:
            rdf['early_up'] = rdf['morning_pnl'] > 0
            early_factor = {}
            for g, s in rdf.groupby('early_up'):
                label = '早盘涨' if g else '早盘跌'
                early_factor[label] = {
                    'n': len(s), 'wr': round(s['win'].mean()*100, 1),
                    'avg': round(s['pnl_pct'].mean(), 3),
                }
            factor['早盘涨跌'] = early_factor
    except Exception:
        pass

    # ═══ 新增: 指数 MACD 因子 (用户核心需求) ═══
    try:
        # 拉大盘指数 MACD (直接用新浪拉, 不依赖 dialog_macd_panel)
        mkt_df = fetch_minute('000001', 'index', scale=scale, datalen=500)
        if mkt_df is not None and len(mkt_df) >= 60:
            # MACD (A股标准 12,26,9)
            close_ser = mkt_df['close'].astype(float)
            ema12 = close_ser.ewm(span=12, adjust=False).mean()
            ema26 = close_ser.ewm(span=26, adjust=False).mean()
            mkt_df['dif'] = ema12 - ema26
            mkt_df['dea'] = mkt_df['dif'].ewm(span=9, adjust=False).mean()
            mkt_df['macd'] = (mkt_df['dif'] - mkt_df['dea']) * 2

            # 给每个 record 匹配买入时刻的指数 MACD
            def _market_macd_at(trade_date, buy_time):
                sub = mkt_df[(mkt_df['date'] == trade_date) & (mkt_df['time'] == buy_time)]
                if len(sub) == 0:
                    sub = mkt_df[(mkt_df['date'] == trade_date)]
                if len(sub) == 0:
                    return None, None
                return float(sub.iloc[0]['macd']), float(sub.iloc[0]['dif'])

            macd_records = []
            for _, rec in rdf.iterrows():
                trade_date = rec['date']
                m_macd, m_dif = _market_macd_at(trade_date, buy_t)
                macd_records.append({
                    'index_macd': m_macd if m_macd is not None else 0,
                    'index_dif': m_dif if m_dif is not None else 0,
                })
            macd_df = pd.DataFrame(macd_records)
            rdf['index_macd'] = macd_df['index_macd']
            rdf['index_dif'] = macd_df['index_dif']

            # 分组: 强多(MACD红+DIF正) / 弱多(仅MACD红) / 其他
            def _macd_label(r):
                if r['index_macd'] > 0 and r['index_dif'] > 0:
                    return 'MACD红柱+DIF正'
                elif r['index_macd'] > 0:
                    return 'MACD红柱'
                else:
                    return 'MACD绿柱/中性'

            rdf['macd_label'] = rdf.apply(_macd_label, axis=1)
            macd_factor = {}
            for g, s in rdf.groupby('macd_label'):
                macd_factor[g] = {
                    'n': len(s), 'wr': round(s['win'].mean()*100, 1),
                    'avg': round(s['pnl_pct'].mean(), 3),
                    'index_macd_mean': round(s['index_macd'].mean(), 4),
                    'index_dif_mean': round(s['index_dif'].mean(), 4),
                }
            factor['指数MACD(上证)'] = macd_factor

            # 也加一个简洁标签到 records (UI 里显示 红/绿)
            for i, rec in enumerate(records):
                im = rdf.iloc[i]['index_macd'] if i < len(rdf) else 0
                id_ = rdf.iloc[i]['index_dif'] if i < len(rdf) else 0
                rec['index_macd'] = round(float(im), 4)
                rec['index_dif'] = round(float(id_), 4)
                rec['macd_tag'] = '🔴红柱+' if (im > 0 and id_ > 0) else ('🟢红柱' if im > 0 else '🟢绿')
    except Exception as e_macd:
        factor['指数MACD(上证)'] = {'error': str(e_macd)[:80]}

    # 大盘环境因子 (如果传了 market_df)
    if market_df is not None and len(market_df) > 50:
        try:
            m_dates = sorted(market_df['date'].unique())
            sub_records = []
            for d in dates:
                m_sub = market_df[market_df['date'] == d]
                m_open = _get_price_at(m_sub, buy_t, 'open')
                m_close = _get_price_at(m_sub, sell_t, 'close')
                if m_open and m_close and m_open > 0:
                    m_pnl = (m_close - m_open) / m_open * 100
                    sub_records.append({'date': d, 'm_pnl': m_pnl})
            if sub_records:
                m_rdf = pd.DataFrame(sub_records)
                merged = rdf.merge(m_rdf, on='date', how='inner')
                if len(merged) >= 5:
                    merged['m_up'] = merged['m_pnl'] > 0
                    mk_factor = {}
                    for g, s in merged.groupby('m_up'):
                        label = '大盘涨' if g else '大盘跌'
                        mk_factor[label] = {
                            'n': len(s), 'wr': round(s['win'].mean()*100, 1),
                            'avg': round(s['pnl_pct'].mean(), 3),
                        }
                    factor['大盘涨跌'] = mk_factor
                    # 相关性
                    corr = merged['pnl_pct'].corr(merged['m_pnl'])
                    factor['大盘相关系数'] = round(corr, 3) if pd.notna(corr) else None
        except Exception:
            pass

    # 近期 vs 远期
    near_far = {}
    for label, n in [('近5天', 5), ('近10天', 10), ('近20天', 20), ('全量', n)]:
        s = rdf.tail(min(n, len(rdf)))
        if len(s) >= 3:
            near_far[label] = {
                'wr': round(s['win'].mean()*100, 1),
                'avg': round(s['pnl_pct'].mean(), 3), 'n': len(s),
            }
    factor['近期趋势'] = near_far

    # 振幅中位数 (做T空间判断)
    factor['平均振幅'] = round(rdf['amp'].mean(), 2)
    factor['振幅中位数'] = round(rdf['amp'].median(), 2)

    # ── AI 输入 (结构化 JSON) ──
    ai_input = {
        "code": code, "kind": kind,
        "strategy": f"{buy_t}开买→{sell_t}卖 ({s_label})",
        "trade_days": n,
        "win_rate_pct": round(win_rate, 1),
        "avg_pnl_pct": round(avg_pnl, 3),
        "expect_pnl_pct": round(exp_pnl, 3),
        "max_win_pct": round(max_win, 3),
        "max_loss_pct": round(max_loss, 3),
        "profit_factor": round(pf, 2) if pf != float('inf') else "inf",
        "amplitude_avg_pct": factor.get('平均振幅'),
        "factor": factor,
        "top5_best": (rdf.nlargest(5, 'pnl_pct')
                      [[c for c in ['date','pnl_pct','amp','morning_pnl'] if c in rdf.columns]]
                      .to_dict('records')),
        "top5_worst": (rdf.nsmallest(5, 'pnl_pct')
                       [[c for c in ['date','pnl_pct','amp','morning_pnl'] if c in rdf.columns]]
                       .to_dict('records')),
    }

    return {
        "ok": True, "code": code, "kind": kind,
        "strategy": strategy,
        "strategy_label": s_label,
        "buy_time": buy_t, "sell_time": sell_t,
        "trade_days": n,
        "win_rate": round(win_rate, 1),
        "avg_pnl": round(avg_pnl, 3),
        "expect_pnl": round(exp_pnl, 3),
        "max_win": round(max_win, 3),
        "max_loss": round(max_loss, 3),
        "profit_factor": round(pf, 2) if pf != float('inf') else "inf",
        "avg_amp": round(rdf['amp'].mean(), 2),
        "records": records,
        "factor": factor,
        "ai_input": ai_input,
        "date_range": (str(rdf['date'].min()), str(rdf['date'].max())),
    }


def run_both_modes_backtest(code, kind="stock", scale=15,
                            days_limit=None, df_raw=None, limit_per_mode=3):
    """
    🎯 同时跑 INTRADAY + T1_TRADE 两种模式, 返回最优结果
    (None strategy 默认走这个 — 让数据说话哪种模式更好)
    """
    if df_raw is None:
        df_raw = fetch_minute(code, kind=kind, scale=scale, datalen=500)
    if df_raw is None or len(df_raw) < 80:
        return {"ok": False, "error": "分钟数据不足"}

    all_results = []

    # 跑 INTRADAY 前 limit_per_mode 个策略
    for s in INTRADAY_STRATEGIES[:limit_per_mode]:
        strat = ('INTRADAY',) + s
        r = run_t_backtest(code, kind=kind, scale=scale, df_raw=df_raw,
                           days_limit=days_limit, strategy=strat)
        if r.get('ok'):
            r['_mode_group'] = 'INTRADAY'
            all_results.append(r)

    # 跑 T1_TRADE 前 limit_per_mode 个策略
    for s in T1_TRADE_STRATEGIES[:limit_per_mode]:
        strat = ('T1_TRADE',) + s
        r = run_t_backtest(code, kind=kind, scale=scale, df_raw=df_raw,
                           days_limit=days_limit, strategy=strat)
        if r.get('ok'):
            r['_mode_group'] = 'T1_TRADE'
            all_results.append(r)

    if not all_results:
        return {"ok": False, "error": f"{code} 无有效策略"}

    # 找最优 (胜率 × 均收 最大)
    for r in all_results:
        r['_score'] = r['win_rate'] * abs(r['avg_pnl']) / 100  # 简化评分
    all_results.sort(key=lambda x: -x['_score'])

    # 返回最优 + 所有备选 (挂在 best_of 里)
    best = all_results[0]
    best['best_of'] = all_results
    best['ok'] = True
    best['_is_best_of_multiple'] = True
    return best


def run_multi_t_backtest(codes, kind="stock", strategy=None,
                         scale=15, days_limit=50, progress_cb=None):
    """多标的批量回测 — strategy=None 时自动跑两种模式选最优"""
    results = []
    for i, code in enumerate(codes):
        code = str(code).strip()
        if not code or not code.isdigit() or len(code) != 6:
            continue
        try:
            if strategy is None:
                # 🎯 自动模式: 同时跑 INTRADAY + T1_TRADE, 胜率×均收选最优
                r = run_both_modes_backtest(code, kind=kind, scale=scale,
                                            days_limit=days_limit)
            else:
                df_raw = fetch_minute(code, kind=kind, scale=scale, datalen=500)
                r = run_t_backtest(code, kind=kind, scale=scale,
                                   strategy=strategy, days_limit=days_limit,
                                   df_raw=df_raw)
            results.append(r)
        except Exception as e:
            traceback.print_exc()
            results.append({"ok": False, "code": code, "error": str(e)[:100]})
        if progress_cb:
            progress_cb(i+1, len(codes))

    return results


# ═══════════════════════════════════════════════════════════════
# 🤖 AI 分析 — 调用 ai_proxy 代理
# ═══════════════════════════════════════════════════════════════

def ask_ai_about_t_backtest(ai_input, code=None, name=None):
    """
    把回测结构化数据喂给 AI, 让它生成自然语言分析 + 操作指导
    返回: (success, text)
    """
    try:
        import requests as _r
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
        from logic.ai_proxy import make_token, ensure_secret_file

        secret = ensure_secret_file()
        if not secret:
            return False, "AI 代理 secret 不可用, 无法调用 AI 分析"

        token = make_token(secret)
        ai_input_str = json.dumps(ai_input, ensure_ascii=False, indent=2, default=str)[:6000]

        prompt = f"""你是A股量化做T策略专家。以下是对 {name or code} 的"早买午卖"做T历史回测统计数据(仅近1个月)。请按以下结构输出：

1. **结论** (3-5句话): 这个标的适合做T吗? 为什么?
2. **量化解读**: 解读 win_rate / avg_pnl / expect_pnl / max_win/max_loss 这些数字
3. **因子诊断**: 分析振幅分组 / 早盘涨跌 / 大盘涨跌 / 近期趋势 这几个因子, 哪个是强 alpha, 哪个是无效因子
4. **实战指导**: 基于历史, 给明天的操作建议 (如果胜率高, 建议买点/卖点时间; 如果胜率低, 建议方向或观望)
5. **风险提示**: TOP5 最差日的共性是什么? 下次遇到这种盘面特征怎么办?

历史数据:
```json
{ai_input_str}
```

注意:
- 不要编造数据
- 如果样本量 < 5, 明确说明"统计显著性不足"
- 如果胜率接近 50%, 说明"随机特征", 不要强行找规律"""

        url = "http://127.0.0.1:8787/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "X-Proxy-Token": token,
        }
        payload = {
            "model": "deepseek",
            "messages": [
                {"role": "system", "content": "你是A股量化做T策略分析专家。只基于给定数据说话, 不编造。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.4,
        }
        resp = _r.post(url, headers=headers, json=payload, timeout=30)
        if resp.status_code != 200:
            return False, f"AI 代理返回 {resp.status_code}: {resp.text[:200]}"
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return True, text.strip()
    except Exception as e:
        return False, f"AI 调用失败: {type(e).__name__}: {str(e)[:200]}"


# ═══════════════════════════════════════════════════════════════
# 🖥️ Dialog UI — 完整界面
# ═══════════════════════════════════════════════════════════════

def show_t_strategy_backtest_dialog(parent=None, default_codes=None):
    """
    🎯 主入口: 做T策略回测 Dialog

    Args:
        parent: 主程序 App 实例 (有 .root + .holding_stocks_X) 或 Toplevel
        default_codes: 默认股票列表 ["600519","300750",...]
    """
    if parent is None:
        parent = tk.Tk()
        parent.withdraw()

    # ── 📥 从 parent (App 实例) 挖真实股票池 ──
    _INJECTED_CODES = []   # [(code, name, source), ...]
    _INJECT_HOLDING_COUNT = 0
    _INJECT_HOT_COUNT = 0

    def _collect_from_main_app():
        items = []
        try:
            # parent 可能是 App 实例 (有 root + holding_stocks)
            # 或者是 Toplevel (只有 tk 窗口属性)
            app_obj = parent
            if not hasattr(app_obj, 'holding_stocks'):
                # 试试 parent.app 或 parent.master
                app_obj = getattr(parent, 'app', None) or getattr(parent, 'master', None) or parent

            # 遍历所有 holding_stocks_X 数组 (持仓/龙头/15Min/Main/同花顺/持仓1-8 等)
            nonlocal _INJECT_HOLDING_COUNT
            for attr_name in dir(app_obj):
                if attr_name.startswith('holding_stocks') and isinstance(getattr(app_obj, attr_name, None), list):
                    # 从属性名推断 Tab 来源
                    tab_src = {
                        'holding_stocks': '持仓Tab',
                        'holding_stocks_2': '龙头股Tab',
                        'holding_stocks_3': '15MinTab',
                        'holding_stocks_4': 'MainTab',
                        'holding_stocks_5': '持仓历史股Tab',
                        'holding_stocks_6': '同花顺Tab',
                    }.get(attr_name, attr_name)
                    arr = getattr(app_obj, attr_name)
                    for item in arr:
                        if item and isinstance(item, (tuple, list)) and len(item) >= 2:
                            name, code = str(item[0]).strip(), str(item[1]).strip()
                            if code and re.fullmatch(r"\d{6}", code):
                                items.append((code, name, tab_src))
                                _INJECT_HOLDING_COUNT += 1
        except Exception as e:
            print(f"[做TDialog] 挖持仓失败: {e}")

        # 方案2: 爬东方财富热榜 (索菱股份等在里面) — 后台线程
        try:
            import akshare as _ak
            import threading as _thr
            def _bg_fetch_hot():
                nonlocal _INJECT_HOT_COUNT
                try:
                    hdf = _ak.stock_hot_rank_em()
                    for _, row in hdf.head(30).iterrows():
                        raw_code = str(row.get('代码', ''))  # "SZ002242"
                        m = re.search(r'(\d{6})', raw_code)
                        code = m.group(1) if m else raw_code[-6:]
                        name = str(row.get('股票名称', '')).strip()
                        if code and re.fullmatch(r"\d{6}", code):
                            items.append((code, name, "东方财富热榜"))
                            _INJECT_HOT_COUNT += 1
                except Exception:
                    pass
            _thr.Thread(target=_bg_fetch_hot, daemon=True).start()
        except Exception:
            pass

        return items

    _INJECTED_CODES = _collect_from_main_app()

    # 窗口 parent: 如果 parent 有 .root (App实例), 用它的 root
    win_parent = getattr(parent, 'root', None) or (parent.winfo_toplevel() if hasattr(parent, 'winfo_toplevel') else parent)
    win = tk.Toplevel(win_parent) if hasattr(win_parent, 'winfo_exists') and win_parent.winfo_exists() else tk.Tk()
    win.title(f"🎯 做T策略回测 — 挖了 {_INJECT_HOLDING_COUNT} 只持仓股 + {_INJECT_HOT_COUNT} 只热榜")
    win.geometry("1280x820")
    win.configure(bg="#FAFAFA")
    win.attributes('-topmost', True)

    # ═══════════ 顶部: 配置区 (三独立下拉: 模式 + 买 + 卖 + gap) ═══════════
    ctrl = tk.Frame(win, bg="#E3F2FD", padx=10, pady=8)
    ctrl.pack(fill=tk.X)

    tk.Label(ctrl, text="🎯 做T策略回测", bg="#E3F2FD",
             fg="#01579B", font=("", 13, "bold")).pack(side=tk.LEFT, padx=(0, 12))

    # 模式下拉
    tk.Label(ctrl, text="模式:", bg="#E3F2FD").pack(side=tk.LEFT)
    mode_var = tk.StringVar(value="T+1 隔日")
    mode_cb = ttk.Combobox(ctrl, textvariable=mode_var, state="readonly", width=10,
                           values=["底仓对冲", "T+1 隔日", "T+2 隔日", "T+3 隔日"])
    mode_cb.pack(side=tk.LEFT, padx=(2, 8))

    # 买时刻
    tk.Label(ctrl, text="买时刻:", bg="#E3F2FD", fg="#C62828").pack(side=tk.LEFT)
    buy_var = tk.StringVar(value="09:45")
    buy_cb = ttk.Combobox(ctrl, textvariable=buy_var, state="readonly", width=7,
                          values=T_15MIN_TIMES)
    buy_cb.pack(side=tk.LEFT, padx=(2, 4))

    tk.Label(ctrl, text="→", bg="#E3F2FD", font=("", 12, "bold")).pack(side=tk.LEFT)

    # 卖时刻
    tk.Label(ctrl, text="卖时刻:", bg="#E3F2FD", fg="#2E7D32").pack(side=tk.LEFT)
    sell_var = tk.StringVar(value="14:45")
    sell_cb = ttk.Combobox(ctrl, textvariable=sell_var, state="readonly", width=7,
                           values=T_15MIN_TIMES)
    sell_cb.pack(side=tk.LEFT, padx=(2, 12))

    # gap 天数 (只在 T+N 模式显示, 简化处理: mode 名字里带数字就自动取)

    # 周期
    tk.Label(ctrl, text="窗口:", bg="#E3F2FD").pack(side=tk.LEFT)
    scale_var = tk.StringVar(value="15分钟")
    ttk.Combobox(ctrl, textvariable=scale_var, values=["15分钟", "30分钟"],
                 width=6, state="readonly").pack(side=tk.LEFT, padx=(2, 12))

    # 天数
    tk.Label(ctrl, text="回看天数:", bg="#E3F2FD").pack(side=tk.LEFT)
    days_var = tk.StringVar(value="50")
    ttk.Combobox(ctrl, textvariable=days_var, values=["10", "30", "50", "100"],
                 width=5, state="readonly").pack(side=tk.LEFT, padx=(2, 12))

    # 按钮
    run_btn = tk.Button(ctrl, text="🔄 开始回测", bg="#1565C0", fg="white",
                        font=("", 10, "bold"), cursor="hand2")
    run_btn.pack(side=tk.RIGHT, padx=(8, 0))

    ai_btn = tk.Button(ctrl, text="🤖 AI解读", bg="#7B1FA2", fg="white",
                       font=("", 10, "bold"), cursor="hand2", state="disabled")
    ai_btn.pack(side=tk.RIGHT, padx=(0, 0))

    status_var = tk.StringVar(value="⏳ 输入股票代码 → 开始回测")
    tk.Label(ctrl, textvariable=status_var, bg="#E3F2FD", fg="#555").pack(side=tk.RIGHT, padx=12)

    # ═══════════ 左: 股票输入区 ═══════════
    body = tk.Frame(win, bg="#FAFAFA")
    body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 6))

    left = tk.Frame(body, bg="#FAFAFA", width=260)
    left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
    left.pack_propagate(False)

    # 🛠️ 下拉可输入 Combobox — 全 A 股 5500+ 只 + 指数 + ETF (带搜索过滤)
    tk.Label(left, text="🔍 搜索/输入 (代码或名称)", bg="#FAFAFA",
             font=("", 10, "bold")).pack(anchor="w")

    # 后台加载大列表 (不阻塞 UI)
    _ALL_STOCKS = []
    def _bg_load_stocks():
        nonlocal _ALL_STOCKS
        try:
            _ALL_STOCKS = load_all_stocks()
        except Exception:
            _ALL_STOCKS = []
    threading.Thread(target=_bg_load_stocks, daemon=True).start()

    # 先塞一批 (立刻有下拉箭头, 不依赖后台加载 5606 只)
    # ══ 1. 先放从主程序 parent 挖来的真实股票 (带来源标签) ══
    _injected_opts = []
    _seen = set()
    for code, name, src in _INJECTED_CODES:
        if code not in _seen and len(_injected_opts) < 80:
            _seen.add(code)
            tag = "📦" if "持仓" in src else "🔥" if "热榜" in src else "⭐"
            _injected_opts.append(f"{code} {name} {tag}")

    # ══ 2. 硬编码热门 (挖不到主程序时兜底) ══
    _HOT_INITIAL = [
        # ══ 持仓/资讯/龙头股 (高频出现) ══
        "600519 贵州茅台", "300750 宁德时代", "002594 比亚迪",
        "600900 长江电力", "600036 招商银行", "601318 中国平安",
        "000858 五粮液", "000333 美的集团", "600276 恒瑞医药",
        "002415 海康威视", "601899 紫金矿业", "300014 亿纬锂能",
        "601012 隆基绿能", "002460 赣锋锂业", "000002 万科A",
        "600809 山西汾酒", "000568 泸州老窖", "600030 中信证券",
        "300760 迈瑞医疗", "000538 云南白药", "600196 复星医药",
        "300015 爱尔眼科", "601166 兴业银行", "600031 三一重工",
        "000725 京东方A", "002475 立讯精密", "300059 东方财富",
        # ══ 半导体/AI/新能源热门 ══
        "688981 中芯国际", "603986 兆易创新", "300782 卓胜微",
        "603290 斯达半导", "300223 北京君正", "002049 紫光国微",
        "688012 中微公司", "300274 阳光电源", "002129 中环股份",
        "600438 通威股份", "002218 拓日新能", "300124 汇川技术",
    ]

    # 合并: 主程序注入优先 → 硬编码热门 → 指数/ETF
    _INITIAL_OPTIONS = (
        _injected_opts
        + [o for o in _HOT_INITIAL if not any(o.startswith(c + " ") for c,_,_ in _INJECTED_CODES)]
        + format_stock_options(_INDEX_ETF_EXTRA)
    )

    # 把注入的也加到 _ALL_STOCKS (让搜索过滤能找到)
    for code, name, _src in _INJECTED_CODES:
        if code not in _seen:
            _ALL_STOCKS.append((code, name))
            _seen.add(code)

    _stock_cb = ttk.Combobox(left, values=_INITIAL_OPTIONS, width=32, state="normal")
    _stock_cb.pack(fill=tk.X, pady=(4, 2))

    def _on_cb_key(e):
        """用户键入时动态过滤下拉 (从 5606 只里查)"""
        q = _stock_cb.get().strip()
        if not q or len(_ALL_STOCKS) < 100:
            return  # 后台还没加载完, 保留初始列表
        ql = q.lower()
        matched = [(c, n) for c, n in _ALL_STOCKS
                   if c.startswith(q) or ql in n.lower()]
        if matched:
            _stock_cb['values'] = format_stock_options(matched[:200])

    _stock_cb.bind("<KeyRelease>", _on_cb_key)

    _btn_row = tk.Frame(left, bg="#FAFAFA")
    _btn_row.pack(fill=tk.X, pady=(0, 4))

    _selected_codes = []
    _listbox = None  # 延迟赋值

    def _parse_code():
        val = _stock_cb.get().strip()
        m = __import__('re').search(r"(\d{6})", val)
        return m.group(1) if m else None

    def _add_code():
        code = _parse_code()
        if not code:
            status_var.set("❌ 请先选或输入 6 位代码"); return
        if code in _selected_codes:
            status_var.set(f"⚠️ {code} 已在列表中"); return
        _selected_codes.append(code)
        _refresh_list()
        _stock_cb.set("")
        status_var.set(f"✅ 添加 {code} ({len(_selected_codes)} 只)")

    def _remove_code():
        sel = _listbox.curselection()
        if sel:
            _selected_codes.pop(sel[0]); _refresh_list()

    def _clear_all():
        _selected_codes.clear(); _refresh_list()

    tk.Button(_btn_row, text="＋添加", font=("", 9, "bold"),
              bg="#4CAF50", fg="white", command=_add_code
              ).pack(side=tk.LEFT, padx=(0, 4))
    tk.Button(_btn_row, text="✕删除", font=("", 8),
              command=_remove_code).pack(side=tk.LEFT, padx=(0, 4))
    tk.Button(_btn_row, text="清空", font=("", 8),
              command=_clear_all).pack(side=tk.LEFT)

    # 已选列表
    _lbl_selected = tk.Label(left, text="📋 已选标的 (0)", bg="#FAFAFA",
                              font=("", 10, "bold"))
    _lbl_selected.pack(anchor="w", pady=(6, 2))

    _list_frame = tk.Frame(left)
    _list_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 4))

    _listbox = tk.Listbox(_list_frame, font=("", 10), bg="white",
                          activestyle="dotbox", selectmode=tk.SINGLE)
    _sb = tk.Scrollbar(_list_frame, orient=tk.VERTICAL, command=_listbox.yview)
    _listbox.configure(yscrollcommand=_sb.set)
    _listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    _sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _refresh_list():
        _listbox.delete(0, tk.END)
        # 快速 name lookup (用 dict 避免每次遍历 5500 只)
        name_map = dict(_ALL_STOCKS) if _ALL_STOCKS else {}
        for c in _selected_codes:
            n = name_map.get(c, "")
            _listbox.insert(tk.END, f"{c} {n}".strip())
        _lbl_selected.config(text=f"📋 已选标的 ({len(_selected_codes)})")

    _stock_cb.bind("<Return>", lambda e: _add_code())
    _stock_cb.bind("<<ComboboxSelected>>", lambda e: _add_code())

    # 快捷预设
    presets = [
        ("茅台+白马", ["600519","000858","601318","000333","002415"]),
        ("新能源", ["300750","002594","300014","601012","002460"]),
        ("医药", ["600276","300760","000538","300015","600196"]),
        ("大盘+ETF", ["000001","399001","510300","510500","588000"]),
    ]

    def _load_preset(codes):
        _selected_codes.clear(); _selected_codes.extend(codes); _refresh_list()
        status_var.set(f"📋 预设 {codes[0]}... ({len(codes)} 只)")

    pframe = tk.Frame(left, bg="#FAFAFA")
    pframe.pack(fill=tk.X, pady=(4, 0))
    for i, (lbl, cds) in enumerate(presets):
        tk.Button(pframe, text=lbl, font=("", 8),
                  command=lambda c=cds: _load_preset(c)
                  ).grid(row=i//2, column=i%2, padx=2, pady=1, sticky="ew")
    for c in range(2): pframe.columnconfigure(c, weight=1)

    # 预填默认
    _selected_codes.extend(["600519","300750","002594","000001","399001","510300"])
    _refresh_list()

    # ═══════════ 右: 结果 Notebook ═══════════
    right = tk.Frame(body, bg="#FAFAFA")
    right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

    nb = ttk.Notebook(right)
    nb.pack(fill=tk.BOTH, expand=True)

    # Tab1: 汇总表格
    tab_sum = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_sum, text="📊 回测汇总")

    sum_tv = ttk.Treeview(tab_sum,
        columns=("code","days","wr","avg","exp","pf","maxw","maxl","amp"),
        show="headings", height=18)
    heads = [("code","代码",70),("days","天数",50),("wr","胜率%",55),
             ("avg","均收%",60),("exp","期望%",60),("pf","盈亏比",55),
             ("maxw","最大盈",60),("maxl","最大亏",60),("amp","振幅%",60)]
    for c, t, w in heads:
        sum_tv.heading(c, text=t); sum_tv.column(c, width=w, anchor="center")
    sum_tv.tag_configure("green", background="#E8F5E9")
    sum_tv.tag_configure("red", background="#FFEBEE")
    sum_tv.tag_configure("yellow", background="#FFFDE7")
    sum_tv.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab2: 因子分析
    tab_factor = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_factor, text="🔬 因子分析")
    factor_text = scrolledtext.ScrolledText(tab_factor, font=("", 10),
                                           wrap=tk.WORD, bg="#FAFAFA")
    factor_text.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab3: 明细
    tab_detail = tk.Frame(nb, bg="#FAFAFA")
    nb.add(tab_detail, text="📅 每日明细")
    detail_tv = ttk.Treeview(tab_detail,
        columns=("date","buy","sell","pnl","amp","morning","win"),
        show="headings", height=18)
    for c, t, w in [("date","日期",80),("buy","买价",70),("sell","卖价",70),
                    ("pnl","收益%",65),("amp","振幅%",60),("morning","早盘%",60),
                    ("win","赢",40)]:
        detail_tv.heading(c, text=t); detail_tv.column(c, width=w, anchor="center")
    detail_tv.tag_configure("w", background="#E8F5E9")
    detail_tv.tag_configure("l", background="#FFEBEE")
    detail_tv.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # Tab4: AI 面板
    tab_ai = tk.Frame(nb, bg="#4A148C")
    nb.add(tab_ai, text="🤖 AI 分析")
    ai_text = scrolledtext.ScrolledText(tab_ai, font=("", 11), wrap=tk.WORD,
                                        bg="#F3E5F5", fg="#4A148C")
    ai_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    ai_text.insert(tk.END, "🤖 选择汇总表里一行 → 点 [🤖 AI解读] → 在这里看 AI 分析...")
    ai_text.config(state="disabled")

    # ═══════════ 存储结果 ═══════════
    _RESULTS = []
    _SELECTED_CODE = [None]  # 用 list 包装以便在闭包里修改

    def _parse_codes():
        """从 _selected_codes 列表取 (优先), 兼容外部 default_codes"""
        if _selected_codes:
            return list(_selected_codes)
        return []

    def _resolve_strategy():
        """从三个独立下拉框 (模式 + 买 + 卖) 组合出策略 tuple"""
        m = mode_var.get()
        bt = buy_var.get()
        st = sell_var.get()

        # 底仓对冲: 先卖后买 → INTRADAY(卖时刻, 买时刻, label)
        if "底仓" in m:
            # INTRADAY 模式: 第一个 tuple 元素是 sell_t (先卖底仓), 第二个是 buy_t (后买回)
            return ('INTRADAY', st, bt, f'底仓对冲: {st}卖底仓→{bt}买回')

        # T+N 隔日: 买 → 卖
        import re as _re
        gap = 1
        _m = _re.search(r'T\+(\d+)', m)
        if _m:
            gap = int(_m.group(1))
        return ('T1_TRADE', bt, st, gap, f'T+{gap}: {bt}买→T+{gap} {st}卖')

    def _render_results(results):
        """渲染回测结果到 UI"""
        nonlocal _RESULTS
        _RESULTS = [r for r in results if r.get('ok')]
        errs = [r for r in results if not r.get('ok')]

        # Tab1 汇总
        sum_tv.delete(*sum_tv.get_children())
        for r in _RESULTS:
            vals = (r['code'], r['trade_days'],
                    f"{r['win_rate']:.1f}", f"{r['avg_pnl']:+.3f}",
                    f"{r['expect_pnl']:+.3f}", f"{r['profit_factor']}",
                    f"{r['max_win']:+.2f}", f"{r['max_loss']:+.2f}",
                    f"{r['avg_amp']:.1f}")
            row = sum_tv.insert("", tk.END, values=vals)
            wr = r['win_rate']
            if wr >= 65: sum_tv.item(row, tags=("green",))
            elif wr < 45: sum_tv.item(row, tags=("red",))
            else: sum_tv.item(row, tags=("yellow",))

        # 选中第一行 → 触发因子分析 & 明细 & AI按钮
        if _RESULTS:
            first_code = _RESULTS[0]['code']
            sum_tv.selection_set(sum_tv.get_children()[0])
            _SELECTED_CODE[0] = first_code
            ai_btn.config(state="normal")
            _render_factor_and_detail(first_code)

        status_var.set(f"✅ 完成: {len(_RESULTS)}只有效 | {len(errs)}只失败"
                       + (f" | {errs[0]['error'][:40]}" if errs else ""))

    def _render_factor_and_detail(code):
        """渲染因子分析 + 明细"""
        r = next((x for x in _RESULTS if x['code'] == code), None)
        if not r: return

        # Tab2 因子
        factor_text.config(state="normal"); factor_text.delete("1.0", tk.END)
        f = r.get('factor', {})
        lines = [
            f"📊 {r['code']} | {r['strategy_label']} | {r['trade_days']}天",
            f"   胜率 {r['win_rate']:.1f}% | 均收 {r['avg_pnl']:+.3f}% | 期望 {r['expect_pnl']:+.3f}%",
            f"   盈亏比 {r['profit_factor']} | 均振幅 {r['avg_amp']:.1f}%",
            "", "═"*60, "",
        ]
        for fname, fdata in f.items():
            if isinstance(fdata, dict):
                lines.append(f"【{fname}】")
                for sub, info in fdata.items():
                    if isinstance(info, dict):
                        lines.append(f"  · {sub}: 胜率{float(info.get('wr',0)):.0f}% | 均收{float(info.get('avg',0)):+.3f}% | n={info.get('n','?')}")
                    else:
                        try: lines.append(f"  · {sub}: {float(info)}")
                        except: lines.append(f"  · {sub}: {info}")
            else:
                lines.append(f"【{fname}】: {fdata}")
            lines.append("")
        factor_text.insert(tk.END, "\n".join(lines))
        factor_text.config(state="disabled")

        # Tab3 明细
        detail_tv.delete(*detail_tv.get_children())
        for rec in r.get('records', []):
            win_t = "赢" if rec['win'] else "亏"
            extra_col = f"{rec.get('morning_pnl', 0):+.2f}" if 'morning_pnl' in rec else rec.get('mode','?')
            vals = (rec.get('date',''), rec.get('buy_p',''), rec.get('sell_p',''),
                    f"{rec['pnl_pct']:+.2f}", f"{rec['amp']:.1f}",
                    extra_col, win_t)
            row = detail_tv.insert("", tk.END, values=vals)
            detail_tv.item(row, tags=("w" if rec['win'] else "l",))

    # Tab1 选择 → 联动因子/明细
    def _on_sum_select(e):
        sel = sum_tv.selection()
        if not sel: return
        code = sum_tv.item(sel[0], 'values')[0]
        _SELECTED_CODE[0] = code
        _render_factor_and_detail(code)
        ai_btn.config(state="normal")

    sum_tv.bind("<<TreeviewSelect>>", _on_sum_select)

    # ═══════════ 按钮回调 ═══════════
    def _on_run():
        codes = _parse_codes()
        if not codes:
            status_var.set("❌ 请输入至少一个 6 位股票代码")
            return
        run_btn.config(state="disabled")
        strat = _resolve_strategy()
        sc = 15 if "15" in scale_var.get() else 30
        dl = int(days_var.get())
        strat_label = strat[-1] if strat else "自动选最优 (INTRADAY+T1_TRADE)"
        status_var.set(f"⏳ 回测 {len(codes)} 只 | {strat_label} | {sc}min | 近{dl}天")

        def _worker():
            try:
                results = run_multi_t_backtest(
                    codes, kind="stock", strategy=strat,
                    scale=sc, days_limit=dl,
                )
                win.after(0, lambda: _render_results(results))
            except Exception as e:
                traceback.print_exc()
                win.after(0, lambda: status_var.set(f"❌ 回测异常: {str(e)[:80]}"))
            finally:
                win.after(0, lambda: run_btn.config(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_ai():
        code = _SELECTED_CODE[0]
        if not code:
            status_var.set("❌ 先选中汇总表一行")
            return
        r = next((x for x in _RESULTS if x['code'] == code), None)
        if not r: return

        ai_btn.config(state="disabled")
        ai_text.config(state="normal"); ai_text.delete("1.0", tk.END)
        ai_text.insert(tk.END, f"🤖 正在请求 AI 分析 {code} ...\n")
        ai_text.config(state="disabled")
        nb.select(tab_ai)

        def _worker():
            ok, text = ask_ai_about_t_backtest(r.get('ai_input', {}), code=code)
            win.after(0, lambda: ai_text.config(state="normal"))
            win.after(0, lambda: ai_text.delete("1.0", tk.END))
            if ok:
                win.after(0, lambda: ai_text.insert(tk.END, text))
            else:
                win.after(0, lambda: ai_text.insert(tk.END, f"❌ {text}\n\n(请确认 ai_proxy 代理是否在运行)"))
            win.after(0, lambda: ai_text.config(state="disabled"))
            win.after(0, lambda: ai_btn.config(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    run_btn.config(command=_on_run)
    ai_btn.config(command=_on_ai)

    # 默认填充
    if default_codes:
        _selected_codes.clear()
        _selected_codes.extend([c for c in default_codes if re.fullmatch(r"\d{6}", str(c))])
        _refresh_list()

    return win


# ─────────────────────────────────────────────────────────────────────────────
# 🚀 独立启动入口 (调试用)
# python -m ui.dialog_t_strategy
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default="600519,300750,002594", help="股票代码逗号分隔")
    args = ap.parse_args()
    root = tk.Tk(); root.withdraw()
    dlg = show_t_strategy_backtest_dialog(root, default_codes=args.codes.split(","))
    root.mainloop()
