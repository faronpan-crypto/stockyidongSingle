# -*- coding: utf-8 -*-
"""
📈 指数日走势形态统计工具
用途: 统计指数/ETF/个股 近 N 天 每日的高开高走/高开低走/低开高走/低开低走 分布
      → 指导做 T 时机
数据源: AKShare (东方财富 + 新浪兜底)
"""
import re
import time as _time
import threading
import queue
import tkinter as tk
from tkinter import ttk, scrolledtext
from collections import Counter

# ── 🆕 快速内存缓存 (避免重复拉 K 线) ──
_KLINE_CACHE = {}          # (code, kind, days) → (df, timestamp)
_KLINE_CALL_LOCK = threading.Lock()   # akshare 底层含 V8，K线拉取必须串行
_KLINE_CACHE_TTL = 300     # 5 分钟过期
_CN_MARKETDATA_FAIL = False  # 🆕 标记东方财富 index_zh_a_hist 是否已失败(一直挂则跳过)

# ── 🆕 分钟级缓存 (盘中规律分析用) ──
_MIN_CACHE = {}            # (sina_symbol, scale) → (df, timestamp)
_MIN_CACHE_TTL = 120       # 2 分钟过期 (盘中会变)

# ── ⏰ 3 分钟自动刷新公共周期（外围大涨/外围大跌/个股涨跌共用） ──
AUTO_REFRESH_MS = 180000

# ── 🎯「今日计划」联动刷新 ──
# 指数形态窗口每 3 分钟自动刷新时，一并刷新已打开的「今日计划」各数据。
# 回调约定：返回 True 表示窗口仍存活继续保留；返回 False 自动注销。
_TODAY_PLAN_HOOKS = []


def register_today_plan_refresh(fn):
    """注册「今日计划」刷新回调（由 tab_caopan 的操盘计划窗口调用）"""
    if fn not in _TODAY_PLAN_HOOKS:
        _TODAY_PLAN_HOOKS.append(fn)


def fire_today_plan_refresh():
    """触发所有已注册的「今日计划」刷新，自动清理已关闭窗口的回调"""
    alive = []
    for fn in list(_TODAY_PLAN_HOOKS):
        try:
            if fn():
                alive.append(fn)
        except Exception:  # noqa: BLE001
            continue
    _TODAY_PLAN_HOOKS[:] = alive


# ═══════════════════════════════════════════════════════════════
# 🆕 盘中分钟级数据获取 (新浪直连 API, 东方财富分钟接口已挂)
# ═══════════════════════════════════════════════════════════════

def _to_sina_symbol(code, kind="index"):
    """把 code 转成新浪格式 sh/sz + 6位数字"""
    code = str(code).strip()
    # 指数: 上交所 000xxx / 深交所 399xxx / 北交所 899xxx
    if kind == "index":
        if code.startswith("399") or code.startswith("899"):
            return f"sz{code}"
        return f"sh{code}"  # 上交所指数 (000001/000300/000688 等)
    # ETF: 51/52/58 → sh, 15/16 → sz
    if kind == "etf":
        if code.startswith(("51", "52", "58")):
            return f"sh{code}"
        return f"sz{code}"
    # 个股: 6/68 → sh, 00/30 → sz
    if code.startswith(("6", "68")):
        return f"sh{code}"
    return f"sz{code}"


def fetch_minute_data_sina(code, kind="index", scale=15, datalen=1023):
    """
    🕐 拉分钟级数据 (新浪 CN_MarketData, 东方财富分钟接口已挂)

    Args:
        code: 6位代码, 如 "000001"
        kind: index / etf / stock (用于判断 sh/sz 前缀)
        scale: 1/5/15/30/60 (分钟)
        datalen: 最大 1023 (新浪限制)

    Returns:
        DataFrame with columns: day, date, time, open, high, low, close, volume, pct_change
        or None on failure
    """
    import pandas as _pd
    import requests as _r
    import json as _json

    sina_symbol = _to_sina_symbol(code, kind)
    cache_key = (sina_symbol, scale, datalen)
    now = _time.time()
    if cache_key in _MIN_CACHE:
        _cdf, _cts = _MIN_CACHE[cache_key]
        if now - _cts < _MIN_CACHE_TTL and _cdf is not None:
            print(f"[minute] 🆕 命中缓存 {sina_symbol} {scale}min: {len(_cdf)}行")
            return _cdf.copy()

    url = (f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"CN_MarketData.getKLineData?symbol={sina_symbol}&scale={scale}&ma=no&datalen={datalen}")
    try:
        resp = _r.get(url, timeout=15,
                      headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'})
        if resp.status_code != 200 or not resp.text.strip():
            print(f"[minute] ❌ 新浪 API 失败 status={resp.status_code}")
            return None
        data = _json.loads(resp.text)
    except Exception as e:
        print(f"[minute] ❌ 请求失败: {type(e).__name__}: {str(e)[:120]}")
        return None

    if not data:
        print(f"[minute] ❌ 返回空数据")
        return None

    df = _pd.DataFrame(data)
    for c in ['open', 'high', 'low', 'close', 'volume']:
        if c in df.columns:
            df[c] = _pd.to_numeric(df[c], errors='coerce')
    df['day'] = _pd.to_datetime(df['day'])
    df['date'] = df['day'].dt.date
    df['time'] = df['day'].dt.strftime('%H:%M')
    df = df.sort_values('day').reset_index(drop=True)

    # 计算每根 K 线的涨跌幅 (close vs open)
    df['pct_change'] = (df['close'] - df['open']) / df['open'] * 100

    _MIN_CACHE[cache_key] = (df.copy(), now)
    print(f"[minute] ✅ {sina_symbol} {scale}min: {len(df)}行, "
          f"{df['date'].iloc[0]} → {df['date'].iloc[-1]}")
    return df


# ═══════════════════════════════════════════════════════════════
# 🕐 盘中规律核心分析 — 暴涨暴跌时间段统计 + 做T建议
# ═══════════════════════════════════════════════════════════════

# 交易窗口定义 (不同周期)
_WINDOWS_15 = [
    ('09:30', '09:45', '09:30-09:45'), ('09:45', '10:00', '09:45-10:00'),
    ('10:00', '10:15', '10:00-10:15'), ('10:15', '10:30', '10:15-10:30'),
    ('10:30', '10:45', '10:30-10:45'), ('10:45', '11:00', '10:45-11:00'),
    ('11:00', '11:15', '11:00-11:15'), ('11:15', '11:30', '11:15-11:30'),
    ('13:00', '13:15', '13:00-13:15'), ('13:15', '13:30', '13:15-13:30'),
    ('13:30', '13:45', '13:30-13:45'), ('13:45', '14:00', '13:45-14:00'),
    ('14:00', '14:15', '14:00-14:15'), ('14:15', '14:30', '14:15-14:30'),
    ('14:30', '14:45', '14:30-14:45'), ('14:45', '15:00', '14:45-15:00'),
]

_WINDOWS_30 = [
    ('09:30', '10:00', '09:30-10:00'), ('10:00', '10:30', '10:00-10:30'),
    ('10:30', '11:00', '10:30-11:00'), ('11:00', '11:30', '11:00-11:30'),
    ('13:00', '13:30', '13:00-13:30'), ('13:30', '14:00', '13:30-14:00'),
    ('14:00', '14:30', '14:00-14:30'), ('14:30', '15:00', '14:30-15:00'),
]

_WINDOWS_60 = [
    ('09:30', '10:30', '09:30-10:30'), ('10:30', '11:30', '10:30-11:30'),
    ('13:00', '14:00', '13:00-14:00'), ('14:00', '15:00', '14:00-15:00'),
]


def _assign_window(time_str, scale=15):
    """把 time 字符串归到对应窗口标签"""
    windows = {15: _WINDOWS_15, 30: _WINDOWS_30, 60: _WINDOWS_60}.get(scale, _WINDOWS_15)
    for start, end, label in windows:
        if start <= time_str < end or (end == '15:00' and time_str == '15:00'):
            return label
    return None


def analyze_intraday_patterns(code, kind="index", scale=15, threshold=0.5,
                              windows_list=None, df_raw=None):
    """
    🕐 盘中规律统计核心

    Args:
        code: 6位代码
        kind: index/etf/stock
        scale: 15/30/60 (分钟窗口大小)
        threshold: 暴涨暴跌阈值 (%)
        windows_list: [10, 60, 250] — 不同天数窗口
        df_raw: 已拉好的 df (可选, 不重复拉)

    Returns:
        dict: {
            "code", "kind", "scale", "threshold",
            "date_range": (start, end), "trade_days": N,
            "windows": {窗口标签: {...统计...}},
            "by_days": {10: {...}, 60: {...}, 250: {...}},  # 不同天数窗口
            "suggestions": [...做T建议...],
            "no_trade_periods": [...完全下行窗口...],
            "t_optimal": [...最佳做T时间段...],
        }
    """
    import pandas as pd
    import numpy as np

    if windows_list is None:
        windows_list = [10, 60, 250]

    if df_raw is None:
        df_raw = fetch_minute_data_sina(code, kind=kind, scale=scale, datalen=1023)
    if df_raw is None or len(df_raw) < 100:
        return {"error": "分钟数据不足", "ok": False}

    df = df_raw.copy()
    df['window'] = df['time'].apply(lambda t: _assign_window(t, scale))
    df = df.dropna(subset=['window'])
    df['up_burst'] = df['pct_change'] >= threshold
    df['down_burst'] = df['pct_change'] <= -threshold

    trade_dates = sorted(df['date'].unique())
    trade_days = len(trade_dates)

    result = {
        "ok": True,
        "code": code,
        "kind": kind,
        "scale": scale,
        "threshold": threshold,
        "date_range": (str(trade_dates[0]), str(trade_dates[-1])),
        "trade_days": trade_days,
        "windows": {},
        "by_days": {},
        "suggestions": [],
        "no_trade_periods": [],
        "t_optimal": [],
    }

    # ═══ 1. 全周期窗口统计 ═══
    grouped = df.groupby('window').agg(
        total=('window', 'count'),
        up_count=('up_burst', 'sum'),
        down_count=('down_burst', 'sum'),
        avg_pct=('pct_change', 'mean'),
        max_up=('pct_change', 'max'),
        max_down=('pct_change', 'min'),
        median_pct=('pct_change', 'median'),
    )
    grouped['up_rate'] = (grouped['up_count'] / grouped['total'] * 100).round(1)
    grouped['down_rate'] = (grouped['down_count'] / grouped['total'] * 100).round(1)
    grouped['burst_rate'] = ((grouped['up_count'] + grouped['down_count']) / grouped['total'] * 100).round(1)
    grouped['win_rate'] = (grouped['avg_pct'] > 0).astype(float) * 100  # 窗口上涨率

    # 按窗口时间排序
    window_order = [w[2] for w in {15: _WINDOWS_15, 30: _WINDOWS_30, 60: _WINDOWS_60}.get(scale, _WINDOWS_15)]
    grouped = grouped.reindex([w for w in window_order if w in grouped.index])

    for win_label, row in grouped.iterrows():
        result["windows"][win_label] = {
            "total": int(row['total']),
            "up_count": int(row['up_count']),
            "down_count": int(row['down_count']),
            "up_rate": float(row['up_rate']),
            "down_rate": float(row['down_rate']),
            "burst_rate": float(row['burst_rate']),
            "avg_pct": float(row['avg_pct']),
            "median_pct": float(row['median_pct']),
            "max_up": float(row['max_up']),
            "max_down": float(row['max_down']),
        }

    # ═══ 2. 多天数窗口 (10天/60天/250天) 统计 ═══
    for ndays in windows_list:
        if trade_days < 5:
            continue
        # 取最后 min(ndays, trade_days) 个交易日
        take_dates = trade_dates[-min(ndays, trade_days):]
        sub = df[df['date'].isin(take_dates)].copy()
        sub_trade_days = len(take_dates)

        sub_grouped = sub.groupby('window').agg(
            total=('window', 'count'),
            up_count=('up_burst', 'sum'),
            down_count=('down_burst', 'sum'),
            avg_pct=('pct_change', 'mean'),
            up_rate=('up_burst', 'mean'),
            down_rate=('down_burst', 'mean'),
        )
        sub_grouped['up_rate'] = (sub_grouped['up_rate'] * 100).round(1)
        sub_grouped['down_rate'] = (sub_grouped['down_rate'] * 100).round(1)
        sub_grouped = sub_grouped.reindex([w for w in window_order if w in sub_grouped.index])

        result["by_days"][ndays] = {
            "trade_days": sub_trade_days,
            "date_range": (str(take_dates[0]), str(take_dates[-1])),
            "up_windows": sub_grouped['up_count'].sum(),
            "down_windows": sub_grouped['down_count'].sum(),
            "top_up": sub_grouped.nlargest(3, 'up_rate')[['up_rate', 'avg_pct']].to_dict(),
            "top_down": sub_grouped.nlargest(3, 'down_rate')[['down_rate', 'avg_pct']].to_dict(),
        }

    # ═══ 3. 做T建议 (核心输出) ═══
    suggestions = []
    no_trade_periods = []
    t_optimal = []

    # 按 up_rate 排序找最佳做T窗口
    sorted_up = sorted(result["windows"].items(),
                       key=lambda x: -x[1]['up_rate'])
    sorted_down = sorted(result["windows"].items(),
                         key=lambda x: -x[1]['down_rate'])

    # 完全向下的窗口 (avg_pct < -0.1% 且 up_rate < 15%) → 不建议做T
    for label, stats in result["windows"].items():
        if stats['avg_pct'] < -0.1 and stats['up_rate'] < 15:
            no_trade_periods.append({
                "window": label,
                "avg_pct": stats['avg_pct'],
                "up_rate": stats['up_rate'],
                "max_down": stats['max_down'],
            })

    # 最佳做T窗口: up_rate >= 30% 且 avg_pct > 0.1%
    for label, stats in sorted_up:
        if stats['up_rate'] >= 30 and stats['avg_pct'] > 0.1:
            t_optimal.append({
                "window": label,
                "up_rate": stats['up_rate'],
                "avg_pct": stats['avg_pct'],
                "trigger": f"{stats['up_rate']:.0f}%概率拉涨≥{threshold}%",
            })
        elif stats['up_rate'] >= 20 and stats['avg_pct'] > 0.05:
            # 次级候选
            t_optimal.append({
                "window": label,
                "up_rate": stats['up_rate'],
                "avg_pct": stats['avg_pct'],
                "trigger": f"{stats['up_rate']:.0f}%概率",
            })

    # 生成自然语言建议
    if t_optimal:
        top1 = t_optimal[0]
        suggestions.append(
            f"✅ 🎯 最佳做T窗口: {top1['window']} — 历史 {top1['up_rate']:.0f}% 概率 "
            f"涨 ≥{threshold}%, 均涨幅 {top1['avg_pct']:+.2f}%"
        )
        if len(t_optimal) >= 2:
            top2 = t_optimal[1]
            suggestions.append(
                f"✅ 🥈 次优做T窗口: {top2['window']} — {top2['up_rate']:.0f}% 概率"
            )

    if no_trade_periods:
        worst = sorted(no_trade_periods, key=lambda x: x['avg_pct'])[0]
        suggestions.append(
            f"❌ 🛑 完全下行窗口: {worst['window']} — 均跌 {worst['avg_pct']:+.2f}%, "
            f"暴涨概率仅 {worst['up_rate']:.0f}% → 不建议做T, 观望为主"
        )

    # 早/中/尾盘时段特征
    morning_windows = [w for w in window_order if w and w < '11:30']
    afternoon_windows = [w for w in window_order if w and w >= '13:00']
    early_morning = [w for w in window_order if w and w.startswith('09')]
    late_afternoon = [w for w in window_order if w and w.startswith('14')]

    def _avg_rate(window_labels, metric):
        vals = []
        for w in window_labels:
            s = result["windows"].get(w)
            if s:
                vals.append(s[metric])
        return np.mean(vals) if vals else 0

    morning_up = _avg_rate(morning_windows, 'up_rate')
    afternoon_up = _avg_rate(afternoon_windows, 'up_rate')
    early_up = _avg_rate(early_morning, 'up_rate')
    late_up = _avg_rate(late_afternoon, 'up_rate')

    if morning_up > afternoon_up + 3:
        suggestions.append(f"📊 上午段暴涨概率({morning_up:.0f}%) > 下午段({afternoon_up:.0f}%) → 早盘做T更安全")
    elif afternoon_up > morning_up + 3:
        suggestions.append(f"📊 下午段暴涨概率({afternoon_up:.0f}%) > 上午段({morning_up:.0f}%) → 尾盘做T机会多")

    if early_up > 35:
        suggestions.append(f"🔥 开盘后30分钟暴涨概率 {early_up:.0f}% 最高 → 开盘集合竞价后盯紧, 9:30-10:00 是黄金做T窗口")
    if late_up > 35:
        suggestions.append(f"⏰ 尾盘14点后暴涨概率 {late_up:.0f}% 高 → 尾盘异动多, 适合超短线做T")

    # 暴跌特征
    worst_morning = min((result["windows"].get(w, {}).get('avg_pct', 0) for w in morning_windows), default=0)
    worst_afternoon = min((result["windows"].get(w, {}).get('avg_pct', 0) for w in afternoon_windows), default=0)
    if worst_morning < -0.1:
        suggestions.append(f"⚠️ 上午有窗口均跌 {worst_morning:+.2f}% — 开盘杀跌后不要急着抄底, 等企稳信号")
    if worst_afternoon < -0.1:
        suggestions.append(f"⚠️ 下午有窗口均跌 {worst_afternoon:+.2f}% — 杀尾盘概率高, 收盘前谨慎加仓")

    # 整体市场特征
    total_burst_rate = (df['up_burst'].sum() + df['down_burst'].sum()) / len(df) * 100
    if total_burst_rate > 40:
        suggestions.append(f"⚡ 市场活跃度高 ({total_burst_rate:.0f}%窗口涨跌≥{threshold}%) — 波动率大, 做T机会多但风险也大")
    elif total_burst_rate < 20:
        suggestions.append(f"🌊 市场平静 ({total_burst_rate:.0f}%窗口涨跌≥{threshold}%) — 震荡为主, 做T空间有限")

    # 做多空建议
    positive_windows = sum(1 for s in result["windows"].values() if s['avg_pct'] > 0)
    negative_windows = len(result["windows"]) - positive_windows
    if positive_windows / max(len(result["windows"]), 1) > 0.65:
        suggestions.append(f"📈 整体偏多 ({positive_windows}/{len(result['windows'])}窗口均涨) — 做多做T为主")
    elif negative_windows / max(len(result["windows"]), 1) > 0.65:
        suggestions.append(f"📉 整体偏空 ({negative_windows}/{len(result['windows'])}窗口均跌) — 做空或观望, 谨慎做多T")
        # 清空做T窗口建议 (完全下行不建议做T)
        t_optimal.clear()
        suggestions.append("🚫 当前市场完全下行特征 → 不建议任何方向做T, 以观望/减仓为主")

    result["suggestions"] = suggestions
    result["no_trade_periods"] = no_trade_periods
    result["t_optimal"] = t_optimal

    return result


# ═══════════════════════════════════════════════════════════════
# 📅 类比日统计 — 当日/指定日期与历史相似日对比
# ═══════════════════════════════════════════════════════════════
_AN_SLOTS = ["10:00", "10:30", "11:00", "11:30",
             "13:30", "14:00", "14:30", "15:00"]


def _slot_of(t):
    """把分钟 K 线时间归到最近的半小时槽位。"""
    t = str(t)[:5]
    if t in _AN_SLOTS:
        return t
    try:
        hh, mm = int(t[:2]), int(t[3:5])
        cur = hh * 60 + mm
        best, bestd = _AN_SLOTS[0], 9999
        for s in _AN_SLOTS:
            sh, sm = int(s[:2]), int(s[3:5])
            d = abs(cur - (sh * 60 + sm))
            if d < bestd:
                best, bestd = s, d
        return best
    except Exception:
        return _AN_SLOTS[-1]


def _top_slot(cnt):
    """出现次数最多的槽位；次数相同时取更早的时段。"""
    return max(cnt, key=lambda s: (cnt[s], -_AN_SLOTS.index(s)))


def analyze_analog_days(code, kind="index", target_date=None, top_k=10):
    """按当日（或指定日期）已完成的半小时路径，找历史上最相似的类比日并统计。

    Returns dict: {ok, target_date, trade_days, analogs[], slots[], summary, suggestions}
    """
    import datetime as _dt

    df = fetch_minute_data_sina(code, kind=kind, scale=30, datalen=1023)
    if df is None or len(df) == 0:
        return {"ok": False, "error": "半小时历史数据不足（需联网拉取）"}
    df = df.copy()
    df["date"] = df["date"].astype(str)
    df["time"] = df["time"].astype(str)
    dates = sorted(df["date"].unique())
    last_close = {}
    for d in dates:
        g = df[df["date"] == d]
        if len(g):
            last_close[d] = float(g["close"].iloc[-1])

    rows = []
    for i, d in enumerate(dates):
        pc = last_close.get(dates[i - 1]) if i > 0 else None
        if not pc:
            continue
        g = df[df["date"] == d]
        slots = {str(t): float(c) for t, c in zip(g["time"], g["close"])}
        if not slots:
            continue
        # 盘中最高/最低点用 30 分钟 K 线的 high/low 判定，
        # 不能用收盘价：上午冲高、下午收盘更高的情况会被误判成下午见高点
        hi_slot = lo_slot = None
        try:
            if "high" in g.columns and "low" in g.columns:
                gh = g["high"].astype(float)
                gl = g["low"].astype(float)
                hi_slot = _slot_of(g.loc[gh.idxmax(), "time"])
                lo_slot = _slot_of(g.loc[gl.idxmin(), "time"])
        except Exception:
            hi_slot = lo_slot = None
        try:
            wd = "一二三四五六日"[_dt.date.fromisoformat(d).weekday()]
        except Exception:
            wd = ""
        rows.append({
            "date": d, "wd": wd,
            "hi_slot": hi_slot, "lo_slot": lo_slot,
            "vals": {s: round((slots[s] / pc - 1) * 100, 2)
                     for s in _AN_SLOTS if s in slots},
        })
    if not rows:
        return {"ok": False, "error": "半小时历史数据不足"}

    # ── 确定目标日 ──
    tgt = None
    if target_date:
        td = str(target_date).strip().replace("-", "").replace("/", "")
        for r in rows:
            if str(r["date"]).replace("-", "") == td:
                tgt = r
                break
        if tgt is None:
            return {"ok": False,
                    "error": f"没有 {target_date} 的分钟数据（可能非交易日）"}
    else:
        tgt = rows[-1]
    tvals = tgt.get("vals") or {}
    done = [s for s in _AN_SLOTS if s in tvals]
    if not done:
        return {"ok": False, "error": "目标日无有效半小时数据"}

    # ── 相似度：加权欧氏距离（越靠后的时段权重越高）──
    cands = [r for r in rows if r["date"] != tgt["date"]]

    def _dist(r):
        d = ws = 0.0
        for i, s in enumerate(done):
            v = (r.get("vals") or {}).get(s)
            if v is None:
                continue
            w = 1.0 + i * 0.35
            d += (v - tvals[s]) ** 2 * w
            ws += w
        return (d / ws) ** 0.5 if ws else 9.9

    ranked = sorted(cands, key=_dist)[:max(1, int(top_k))]
    analogs = []
    for r in ranked:
        vals = r.get("vals") or {}
        if not vals:
            continue
        hi_slot = r.get("hi_slot") or max(vals, key=lambda k: vals[k])
        lo_slot = r.get("lo_slot") or min(vals, key=lambda k: vals[k])
        analogs.append({
            "date": r["date"], "wd": r.get("wd", ""),
            "half": vals.get("11:30"), "close": vals.get("15:00"),
            "high_slot": hi_slot, "high": vals.get(hi_slot),
            "low_slot": lo_slot, "low": vals.get(lo_slot),
            "dist": round(_dist(r), 2), "vals": vals,
        })
    if not analogs:
        return {"ok": False, "error": "未找到有效类比日"}

    closes = [a["close"] for a in analogs if a["close"] is not None]
    if not closes:
        return {"ok": False, "error": "类比日缺少收盘数据"}

    # ── 半小时聚合：均值 / 上涨概率 / 最高概率 / 最低概率 ──
    slots = []
    for s in _AN_SLOTS:
        vals = [a["vals"][s] for a in analogs if s in a["vals"]]
        if not vals:
            continue
        n = len(vals)
        slots.append({
            "slot": s,
            "avg": round(sum(vals) / n, 2),
            "up_prob": round(sum(1 for v in vals if v > 0) / n * 100),
            "high_prob": round(sum(1 for a in analogs
                                   if a["high_slot"] == s) / len(analogs) * 100),
            "low_prob": round(sum(1 for a in analogs
                                  if a["low_slot"] == s) / len(analogs) * 100),
        })

    cs = sorted(closes)
    n = len(cs)

    def _q(p):
        return cs[max(0, min(n - 1, int(round((n - 1) * p))))]

    hi_cnt, lo_cnt = {}, {}
    for a in analogs:
        hi_cnt[a["high_slot"]] = hi_cnt.get(a["high_slot"], 0) + 1
        lo_cnt[a["low_slot"]] = lo_cnt.get(a["low_slot"], 0) + 1
    hi_slot = _top_slot(hi_cnt)
    lo_slot = _top_slot(lo_cnt)

    mean_dist = sum(a["dist"] for a in analogs) / len(analogs)
    match = max(0, min(100, int(round(100 - mean_dist * 25))))
    cur = tvals.get(done[-1])
    cur_pos = None
    if cur is not None and cs:
        cur_pos = int(round(sum(1 for v in cs if v <= cur) / n * 100))

    n_an = len(analogs)
    hi_top = sorted(hi_cnt.items(),
                    key=lambda kv: (-kv[1], _AN_SLOTS.index(kv[0])))[:3]
    lo_top = sorted(lo_cnt.items(),
                    key=lambda kv: (-kv[1], _AN_SLOTS.index(kv[0])))[:3]

    up_prob = round(sum(1 for v in closes if v > 0) / n * 100)
    q25, q50, q75 = _q(0.25), _q(0.5), _q(0.75)
    summary = {
        "avg_close": round(sum(closes) / n, 2), "up_prob": up_prob,
        "q25": round(q25, 2), "median": round(q50, 2), "q75": round(q75, 2),
        "high_slot": hi_slot,
        "high_prob": round(hi_cnt[hi_slot] / n_an * 100),
        "low_slot": lo_slot,
        "low_prob": round(lo_cnt[lo_slot] / n_an * 100),
        "high_dist": [(s, round(c / n_an * 100)) for s, c in hi_top],
        "low_dist": [(s, round(c / n_an * 100)) for s, c in lo_top],
        "match": match, "cur": cur, "cur_pos": cur_pos,
        "mean_dist": round(mean_dist, 2),
    }

    sug = []
    sug.append(f"📅 与 {tgt['date']}（周{tgt.get('wd','')}）形态最相似的 "
               f"{len(analogs)} 个历史类比日，形态匹配度 {match}%")
    sug.append(f"🎯 预期收盘区间 {q25:+.2f}% ~ {q75:+.2f}%（中位 {q50:+.2f}%，"
               f"均值 {summary['avg_close']:+.2f}%），上涨概率 {up_prob}%")
    sug.append(f"⏰ 最高点大概率在 {hi_slot}（{summary['high_prob']}%），"
               f"最低点大概率在 {lo_slot}（{summary['low_prob']}%）")
    sug.append("📊 类比日盘中高点分布：" + " / ".join(
        f"{s} {p}%" for s, p in summary["high_dist"]))
    if cur is not None and cur_pos is not None:
        sug.append(f"📈 当前进度 {cur:+.2f}%，位于类比日区间 {cur_pos}% 分位")
        if cur_pos >= 80:
            sug.append("⚠️ 已接近类比日区间上沿 → 冲高乏力时优先减仓/兑现，不追高")
        elif cur_pos <= 20:
            sug.append("💡 处于类比日区间下沿 → 可等回踩确认后低吸，破位则放弃")
        else:
            sug.append("🟨 位于类比日区间中部 → 观望为主，等尾盘方向明确再动手")
    sug.append("🕐 做T参考：以类比日最高/最低时段为窗口，反向操作（高抛低吸）")

    return {
        "ok": True, "code": code, "kind": kind,
        "target_date": tgt["date"], "target_wd": tgt.get("wd", ""),
        "data_until": f"{str(df['date'].iloc[-1])} {str(df['time'].iloc[-1])}",
        "target_cur": tvals.get(done[-1]),
        "trade_days": len(rows), "scale": 30,
        "analogs": analogs, "slots": slots,
        "summary": summary, "suggestions": sug,
    }


# ═══════════════════════════════════════════════════════════════
# 📋 预设标的
# ═══════════════════════════════════════════════════════════════

# 指数 (用 index_zh_a_hist, symbol 不带 sh/sz 前缀)
INDEX_PRESETS = [
    ("上证指数", "000001", "index"),
    ("深证成指", "399001", "index"),
    ("创业板指", "399006", "index"),
    ("沪深300", "000300", "index"),
    ("中证500", "000905", "index"),
    ("中证1000", "000852", "index"),
    ("科创50", "000688", "index"),
    ("北证50", "899050", "index"),
]

# ETF (用 stock_zh_a_hist)
ETF_PRESETS = [
    ("沪深300ETF", "510300", "etf"),
    ("上证50ETF", "510050", "etf"),
    ("中证500ETF", "510500", "etf"),
    ("创业板ETF", "159915", "etf"),
    ("科创50ETF", "588000", "etf"),
    ("证券ETF", "512880", "etf"),
    ("银行ETF", "512800", "etf"),
    ("医药ETF", "512010", "etf"),
    ("半导体ETF", "512480", "etf"),
    ("金融ETF", "510230", "etf"),
    ("新能源ETF", "516160", "etf"),
    ("消费ETF", "159928", "etf"),
    ("军工ETF", "512660", "etf"),
    ("港股通ETF", "513900", "etf"),
    ("纳指ETF", "513100", "etf"),
    ("日经ETF", "513520", "etf"),
]

# 热门个股 (硬编码, 保证下拉框始终有得选)
HOT_STOCKS = [
    # 大消费
    ("贵州茅台", "600519"),
    ("五粮液", "000858"),
    ("泸州老窖", "000568"),
    ("中国中免", "601888"),
    ("海天味业", "603288"),
    ("伊利股份", "600887"),
    # 金融
    ("招商银行", "600036"),
    ("宁波银行", "002142"),
    ("中国平安", "601318"),
    ("东方财富", "300059"),
    ("中信证券", "600030"),
    ("华泰证券", "601688"),
    # 新能源/科技
    ("宁德时代", "300750"),
    ("比亚迪", "002594"),
    ("隆基绿能", "601012"),
    ("阳光电源", "300274"),
    ("亿纬锂能", "300014"),
    # 半导体
    ("中芯国际", "688981"),
    ("韦尔股份", "603501"),
    ("斯达半导", "603290"),
    ("北方华创", "002371"),
    ("中微公司", "688012"),
    # AI/计算机
    ("科大讯飞", "002230"),
    ("海康威视", "002415"),
    ("金山办公", "688111"),
    ("工业富联", "601138"),
    # 医药
    ("恒瑞医药", "600276"),
    ("药明康德", "603259"),
    ("迈瑞医疗", "300760"),
    # 周期/其他
    ("中国神华", "601088"),
    ("紫金矿业", "601899"),
    ("长江电力", "600900"),
    ("美的集团", "000333"),
    ("格力电器", "000651"),
    ("万科A", "000002"),
]


# ═══════════════════════════════════════════════════════════════
# 🔢 核心分析
# ═══════════════════════════════════════════════════════════════

def classify_daily_pattern(prev_close, open_p, close_p, gap_threshold=0.3):
    """
    单日形态分类

    Args:
        prev_close: 前一日收盘价
        open_p: 今日开盘
        close_p: 今日收盘
        gap_threshold: 高开/低开阈值 (%)

    Returns:
        "高开高走🟢" / "高开低走🔴" / "低开高走🟢" / "低开低走🔴" / "平开⚪" / "平走➖"
    """
    if prev_close <= 0 or open_p <= 0:
        return None
    gap_pct = (open_p - prev_close) / prev_close * 100
    body_pct = (close_p - open_p) / open_p * 100

    if gap_pct > gap_threshold:
        # 高开
        return "高开高走🟢" if body_pct >= 0 else "高开低走🔴"
    elif gap_pct < -gap_threshold:
        # 低开
        return "低开高走🟢" if body_pct >= 0 else "低开低走🔴"
    else:
        # 平开
        return "平走高🟢" if body_pct >= 0 else "平走低🔴"


# ═══════════════════════════════════════════════════════
# 🆕 大盘对比分析
# ═══════════════════════════════════════════════════════
def add_index_compare(target_df, index_df):
    """
    给标的 df 加上 vs 大盘对比列
    
    对比维度:
    - index_pattern: 大盘当天形态 (高开高走🟢 / 低开低走🔴 ...)
    - rel_pct:  个股涨幅 - 大盘涨幅 (正=独立强势, 负=弱于大盘)
    - vs_index: 对比结论 emoji
        🟢🔼  强于大盘 (独立行情)
        🔴🔽  弱于大盘 (逆市下跌)  
        ⚪➖  同步大盘 (跟风)
        🔶↕️  逆向 (大盘涨它跌 / 大盘跌它涨)
    
    Returns: target_df 增加 index_pattern, rel_pct, vs_index 三列
    """
    import pandas as pd
    import numpy as np
    
    if target_df is None or index_df is None or len(target_df) == 0 or len(index_df) == 0:
        return target_df
    
    # 确保 date 格式统一
    target_df["date"] = pd.to_datetime(target_df["date"]).dt.strftime("%Y-%m-%d")
    index_df["date"] = pd.to_datetime(index_df["date"]).dt.strftime("%Y-%m-%d")
    
    # 只取 index_df 里和 target_df 日期重合的行
    idx_subset = index_df[index_df["date"].isin(target_df["date"])].copy()
    if len(idx_subset) == 0:
        target_df["index_pattern"] = "—"
        target_df["rel_pct"] = np.nan
        target_df["vs_index"] = "—"
        return target_df
    
    # 选 date, pattern, body_pct 三列, 重命名避免冲突
    idx_subset = idx_subset[["date", "pattern", "body_pct"]].rename(
        columns={"pattern": "index_pattern", "body_pct": "index_body_pct"})
    
    # merge
    merged = target_df.merge(idx_subset, on="date", how="left")
    
    # 计算相对涨幅
    merged["rel_pct"] = merged["body_pct"] - merged["index_body_pct"]
    
    # 🎯 核心: 判定 vs 大盘关系
    def _judge(row):
        mp = str(row.get("index_pattern", ""))
        tp = str(row.get("pattern", ""))
        rb = row.get("rel_pct", 0) or 0
        
        if not mp or mp == "—":
            return "—"
        
        # 大盘涨跌方向 (绿色=涨, 红色=跌)
        idx_up = "🟢" in mp or "↑" in mp or "走高" in mp
        idx_down = "🔴" in mp or "↓" in mp or "走低" in mp
        tgt_up = "🟢" in tp
        tgt_down = "🔴" in tp
        
        # 逆向 = 大盘涨它跌, 或大盘跌它涨
        is_inverse = (idx_up and tgt_down) or (idx_down and tgt_up)
        
        if is_inverse:
            if rb > 2:
                return "🟢🆙 独立强势"     # 大盘跌它狂涨
            elif rb < -2:
                return "🔴🆇 逆势下跌"     # 大盘涨它狂跌
            else:
                return "🔶↕️ 逆向分化"     # 方向相反但幅度不大
        elif abs(rb) >= 1.5:
            if rb > 0:
                return "🟢🔼 强于大盘"     # 同方向但涨更多
            else:
                return "🔴🔽 弱于大盘"     # 同方向但跌更多
        else:
            return "⚪➖ 同步大盘"          # 幅度差不多
    
    merged["vs_index"] = merged.apply(_judge, axis=1)
    
    # 清理: 临时列
    if "index_body_pct" in merged.columns:
        merged = merged.drop(columns=["index_body_pct"])
    
    return merged


def fetch_index_baseline(days=300):
    """🆕 拉上证指数 (sh000001) 作为大盘基准, 带缓存"""
    cache_key = ("index_sh000001", "index", days)
    now = _time.time()
    if cache_key in _KLINE_CACHE:
        _df, _ts = _KLINE_CACHE[cache_key]
        if now - _ts < _KLINE_CACHE_TTL and _df is not None:
            return _df.copy()
    df = fetch_kline("000001", kind="index", days=days)
    return df


def _fetch_kline_unlocked(code, kind="index", days=180):
    """
    拉 K 线数据 (带内存缓存 5 分钟)

    Returns:
        DataFrame with columns: date, open, high, low, close, volume, prev_close, gap_pct, body_pct, pattern
        or None on failure
    """
    import akshare as ak
    import pandas as pd
    import numpy as np
    from datetime import datetime, timedelta

    # ── 🆕 内存缓存检查 ──
    cache_key = (code, kind, days)
    now = _time.time()
    if cache_key in _KLINE_CACHE:
        _df, _ts = _KLINE_CACHE[cache_key]
        if now - _ts < _KLINE_CACHE_TTL and _df is not None:
            print(f"[fetch_kline] 🆕 命中缓存 {code}: {len(_df)} 行")
            return _df.copy()

    end = datetime.now().strftime("%Y%m%d")
    start = (datetime.now() - timedelta(days=days * 2)).strftime("%Y%m%d")

    global _CN_MARKETDATA_FAIL

    try:
        if kind == "index":
            df = None
            # 路径1: akshare index_zh_a_hist (东方财富) — 如果之前已失败则直接跳过
            if not _CN_MARKETDATA_FAIL:
                try:
                    df = ak.index_zh_a_hist(symbol=code, period="daily",
                                            start_date=start, end_date=end)
                except Exception as _e1:
                    print(f"[fetch_kline] index_zh_a_hist 失败: {_e1.__class__.__name__} → 标记跳过")
                    _CN_MARKETDATA_FAIL = True
                    df = None
            # 路径2: 🆕 新浪 stock_zh_index_daily (兜底, 99% 稳定)
            if df is None or len(df) == 0:
                try:
                    # 用 kind 参数判断 (已确定是 index)
                    if kind == "index":
                        if code.startswith("399") or code.startswith("899"):
                            sina_code = f"sz{code}"
                        else:
                            sina_code = f"sh{code}"  # 000xxx 上交所指数
                    else:
                        sina_code = _to_sina_symbol(code, kind)
                    df2 = ak.stock_zh_index_daily(symbol=sina_code)
                    if df2 is not None and len(df2) > 0:
                        df2 = df2.rename(columns={"date": "日期", "open": "开盘",
                                                  "high": "最高", "low": "最低",
                                                  "close": "收盘", "volume": "成交量"})
                        df = df2
                        print(f"[fetch_kline] ✅ 新浪兜底 {sina_code}: {len(df)} 行")
                except Exception as _e2:
                    print(f"[fetch_kline] 新浪兜底也失败: {_e2.__class__.__name__}")
                    df = None
        elif kind == "etf":
            df = None
            try:
                df = ak.fund_etf_hist_em(symbol=code, period="daily",
                                         start_date=start, end_date=end, adjust="qfq")
            except Exception as _e1:
                print(f"[fetch_kline] fund_etf_hist_em 失败: {_e1.__class__.__name__}")
                df = None
            # 🆕 新浪 ETF 日线兜底
            if df is None or len(df) == 0:
                try:
                    df2 = ak.stock_zh_index_daily(symbol=f"sh{code}" if code.startswith("5") else f"sz{code}")
                    if df2 is not None and len(df2) > 0:
                        df2 = df2.rename(columns={"date": "日期", "open": "开盘",
                                                  "high": "最高", "low": "最低",
                                                  "close": "收盘", "volume": "成交量"})
                        df = df2
                except Exception:
                    df = None
        else:
            # stock: stock_zh_a_hist → 新浪兜底
            df = None
            try:
                df = ak.stock_zh_a_hist(symbol=code, period="daily",
                                        start_date=start, end_date=end, adjust="qfq")
            except Exception as _e1:
                print(f"[fetch_kline] stock_zh_a_hist 失败: {_e1.__class__.__name__}")
                df = None
            if df is None or len(df) == 0:
                try:
                    sina_code = f"sh{code}" if code.startswith("6") else f"sz{code}"
                    df2 = ak.stock_zh_index_daily(symbol=sina_code)
                    if df2 is not None and len(df2) > 0:
                        df2 = df2.rename(columns={"date": "日期", "open": "开盘",
                                                  "high": "最高", "low": "最低",
                                                  "close": "收盘", "volume": "成交量"})
                        df = df2
                except Exception:
                    df = None
    except Exception:
        return None

    if df is None or len(df) == 0:
        return None

    # 统一列名
    col_map = {"日期": "date", "date": "date",
               "开盘": "open", "open": "open",
               "收盘": "close", "close": "close",
               "最高": "high", "high": "high",
               "最低": "low", "low": "low",
               "成交量": "volume", "volume": "volume"}
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    # 确保 date 列
    if "date" not in df.columns and "日期" in df.columns:
        df = df.rename(columns={"日期": "date"})

    # 类型转换
    for c in ["open", "high", "low", "close"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    df = df.dropna(subset=["open", "close"]).sort_values("date").reset_index(drop=True)

    # 计算前收 + 形态
    df["prev_close"] = df["close"].shift(1)
    df["gap_pct"] = (df["open"] - df["prev_close"]) / df["prev_close"] * 100
    df["body_pct"] = (df["close"] - df["open"]) / df["open"] * 100
    df["pattern"] = df.apply(
        lambda r: classify_daily_pattern(r["prev_close"], r["open"], r["close"]), axis=1)

    # ═══════════════════════════════════════════════════════════
    # 🆕 超跌/超买 专业判断指标 (Wind AIFin / iFinD 主流框架)
    # ═══════════════════════════════════════════════════════════
    closes = df["close"]; opens = df["open"]; highs = df["high"]; lows = df["low"]
    daily_ret = (closes - closes.shift(1)) / closes.shift(1)  # 日收益率

    # 1️⃣ 连续N日收益率求和 (Cumulative Return) — 核心指标
    df["cr_3"]  = daily_ret.rolling(3).sum() * 100   # 近3天累计%
    df["cr_5"]  = daily_ret.rolling(5).sum() * 100   # 近5天累计%
    df["cr_10"] = daily_ret.rolling(10).sum() * 100  # 近10天累计%
    df["cr_20"] = daily_ret.rolling(20).sum() * 100  # 近20天累计%

    # 2️⃣ 滚动最大回撤 (Rolling Max Drawdown) — 风险指标
    # 过去10/20天内, 从最高点回撤了多少
    for _w in [10, 20, 60]:
        _roll_high = closes.rolling(_w, min_periods=5).apply(lambda x: x.max(), raw=True)
        df[f"dd_{_w}"] = (closes - _roll_high) / _roll_high * 100  # 负数=回撤

    # 3️⃣ 连续涨/跌天数 (Consecutive Up/Down Days)
    _c_ret = daily_ret.fillna(0)
    _c_sign = (_c_ret > 0).astype(int)
    _c_seq = _c_sign.tolist()
    _cons_up = []; _cons_down = []; _cu = 0; _cd = 0
    for _s in _c_seq:
        if _s == 1:
            _cu += 1; _cd = 0
        else:
            _cu = 0; _cd += 1
        _cons_up.append(_cu); _cons_down.append(_cd)
    df["cons_up"] = _cons_up
    df["cons_down"] = _cons_down

    # 4️⃣ 布林带 %B 位置 (0-1, <0 突破下轨超卖)
    _ma20 = closes.rolling(20).mean()
    _std20 = closes.rolling(20).std()
    df["bb_pct_b"] = (closes - (_ma20 - 2 * _std20)) / (4 * _std20)  # %B

    # 5️⃣ RSI(14) — Wilder 平滑
    _delta = closes.diff()
    _gain = _delta.clip(lower=0); _loss = -_delta.clip(upper=0)
    _avg_gain = _gain.rolling(14).mean()
    _avg_loss = _loss.rolling(14).mean()
    _rs = _avg_gain / _avg_loss.replace(0, np.nan)
    df["rsi_14"] = (100 - 100 / (1 + _rs)).fillna(50)

    # 6️⃣ ATR 归一化跌幅 (今日跌幅 / 20日ATR) — 波动率调整的异常程度
    _tr = pd.concat([highs - lows, (highs - closes.shift(1)).abs(), (lows - closes.shift(1)).abs()], axis=1).max(axis=1)
    _atr20 = _tr.rolling(20).mean()
    df["atr_norm"] = (daily_ret.abs() * 100) / (_atr20 / closes * 100).replace(0, np.nan)  # 今日波幅是ATR的几倍

    # ── 🆕 均线系统 (MA1/2/5/10/20/60) ──
    MA_PERIODS = [1, 2, 5, 10, 20, 60]
    for _p in MA_PERIODS:
        df[f"ma{_p}"] = closes.rolling(_p, min_periods=_p).mean()

    # 站上均线数 (score: 每站上1条 +10分, 满分60)
    def _count_above(row):
        cnt = 0
        for _p in MA_PERIODS:
            ma_v = row.get(f"ma{_p}")
            if pd.notna(ma_v) and row["close"] > ma_v:
                cnt += 1
        return cnt
    df["ma_above_cnt"] = df.apply(_count_above, axis=1)
    df["ma_score"] = df["ma_above_cnt"] * 10  # 0-60 分

    # 爬上均线 (cross-up): 今日 close 上穿 MA_P
    # 条件: 昨收 < MA_P[昨] 且 今收 > MA_P[今]
    for _p in MA_PERIODS:
        _ma_col = f"ma{_p}"
        _ma_prev = df[_ma_col].shift(1)
        _close_prev = closes.shift(1)
        df[f"climb_ma{_p}"] = (
            (_close_prev < _ma_prev) & (closes > df[_ma_col])
        ).astype(int)

    # 爬上总数 + 爬上组合符号 (例: "爬5/10/20" 表示同时爬上这三条)
    climb_cols = [f"climb_ma{p}" for p in MA_PERIODS]
    df["climb_total"] = df[climb_cols].sum(axis=1)
    def _climb_label(row):
        parts = []
        for _p in MA_PERIODS:
            if row.get(f"climb_ma{_p}", 0) == 1:
                parts.append(str(_p))
        if not parts:
            return ""
        return "爬" + "/".join(parts)
    df["climb_label"] = df.apply(_climb_label, axis=1)

    # 均线多空排列 (多头=MA5>MA10>MA20>MA60, 空头反之)
    def _ma_trend(row):
        vals = []
        for _p in [5, 10, 20, 60]:
            v = row.get(f"ma{_p}")
            if pd.isna(v):
                return "—"
            vals.append(v)
        if vals[0] > vals[1] > vals[2] > vals[3]:
            return "🔥多头排列"
        elif vals[0] < vals[1] < vals[2] < vals[3]:
            return "❄️空头排列"
        elif vals[0] > vals[1] > vals[2]:
            return "📈短中期多头"
        elif vals[0] < vals[1] < vals[2]:
            return "📉短中期空头"
        else:
            return "➡️交叉震荡"
    df["ma_trend"] = df.apply(_ma_trend, axis=1)

    # 7️⃣ 历史分位数 (Current rolling_sum 在过去500天的百分位)
    # cr_5 当前值 在过去 250 天的分布位置 (0-100, 越低越超跌)
    df["cr5_pctile"] = closes.rolling(1).apply(lambda x: np.nan, raw=True)  # 占位
    _cr5_hist = df["cr_5"].dropna().tolist()
    _pctile_map = {}
    if len(_cr5_hist) >= 60:
        for _idx, _v in enumerate(_cr5_hist):
            if pd.notna(_v):
                # 用过去250天计算当前值的分位
                _start = max(0, len(_cr5_hist) - 250)
                _hist = _cr5_hist[_start:]
                _pctile_map[_idx] = sum(1 for _x in _hist if _x <= _v) / len(_hist) * 100
    # 重新填充
    _cr5_col = df["cr_5"].tolist()
    _cr5_pctile = []
    _valid_idx = [i for i, v in enumerate(_cr5_col) if pd.notna(v)]
    for _i, _v in enumerate(_cr5_col):
        if pd.notna(_v) and _i in _pctile_map:
            _cr5_pctile.append(_pctile_map[_i])
        else:
            _cr5_pctile.append(np.nan)
    df["cr5_pctile"] = _cr5_pctile

    # 8️⃣ 🎯 综合超跌/超买分 (0-100, 50=中性, <30=超跌, >70=超买)
    # Wind AIFin 超跌反弹选股模型 简化版
    def _compute_overall_score(row):
        """从多维度打分: 越低越超跌, 越高越超买"""
        _s = 0; _valid = 0
        # a) cr_5 历史分位 (权重 25%)
        if pd.notna(row.get("cr5_pctile")):
            # 分位数本身就是 0-100
            _s += row["cr5_pctile"] * 0.25; _valid += 0.25
        # b) RSI(14) 权重 20%
        if pd.notna(row.get("rsi_14")):
            # RSI 已在 0-100, 但 <30 超卖, >70 超买
            _s += row["rsi_14"] * 0.20; _valid += 0.20
        # c) 布林 %B (权重 20%, 映射到 0-100)
        if pd.notna(row.get("bb_pct_b")):
            _v = max(0, min(1, row["bb_pct_b"]))
            _s += _v * 100 * 0.20; _valid += 0.20
        # d) dd_20 回撤程度 (权重 20%)
        if pd.notna(row.get("dd_20")):
            # dd_20 是负数, 越负越超跌
            # dd_20=0 → 100分(没回撤); dd_20=-15 → 0分(严重回撤)
            _v = max(0, min(1, 1 + row["dd_20"] / 15))  # -15→0, 0→1
            _s += _v * 100 * 0.20; _valid += 0.20
        # e) cr_10 短期动量 (权重 15%)
        if pd.notna(row.get("cr_10")):
            # cr_10=-10 → 0分(严重超跌); cr_10=+10 → 100分(严重超买)
            _v = max(0, min(1, (row["cr_10"] + 10) / 20))
            _s += _v * 100 * 0.15; _valid += 0.15
        if _valid == 0:
            return np.nan, "—", ""
        _score = _s / _valid  # 归一化到 0-100
        # 综合判断
        if _score <= 25:
            _label = "🐢严重超跌"
            _act = "超跌反弹概率极高, 左侧分批抄底"
        elif _score <= 35:
            _label = "🟠明显超跌"
            _act = "关注反弹信号, 控制仓位试探"
        elif _score <= 45:
            _label = "🟡轻度超跌"
            _act = "可能继续磨底, 耐心等待方向"
        elif _score <= 55:
            _label = "⚪中性震荡"
            _act = "无明显方向, 观望为主"
        elif _score <= 65:
            _label = "🟢轻度超买"
            _act = "短期热度较高, 谨防回调"
        elif _score <= 75:
            _label = "🔴明显超买"
            _act = "追高风险大, 已有仓位考虑减仓"
        else:
            _label = "🚨严重超买"
            _act = "主力出货风险, 坚决不追高"
        return round(_score, 1), _label, _act

    _scores = df.apply(_compute_overall_score, axis=1, result_type="expand")
    df["oversell_score"] = _scores[0]
    df["oversell_label"] = _scores[1]
    df["oversell_action"] = _scores[2]

    _final = df.tail(days).reset_index(drop=True)
    # 🆕 写入缓存
    _KLINE_CACHE[cache_key] = (_final.copy(), _time.time())
    print(f"[fetch_kline] ✅ 缓存写入 {code}: {len(_final)} 行")
    return _final


def fetch_kline(code, kind="index", days=180):
    """K线拉取统一入口：串行执行，避免多线程并发初始化 V8 导致进程崩溃。"""
    with _KLINE_CALL_LOCK:
        return _fetch_kline_unlocked(code, kind=kind, days=days)


def patch_today_daily(df, symbol="sh000001"):
    """盘中日线接口通常不含当日 → 用新浪实时行情补一根「今日」bar

    仅交易日 09:25~16:05 生效；收盘后（数据源已更新）自动不再补。
    返回新 DataFrame（不修改原对象），并附带 df.attrs['today_patched']。
    """
    if df is None or not len(df):
        return df
    try:
        import datetime as _dt

        import pandas as pd
        import requests
        now = _dt.datetime.now()
        today = now.strftime("%Y-%m-%d")
        last = str(df["date"].iloc[-1])[:10]
        if last >= today or now.weekday() >= 5:
            return df
        hm = now.hour * 100 + now.minute
        if hm < 925 or hm > 1605:
            return df
        txt = requests.get(
            "https://hq.sinajs.cn/list=" + symbol,
            headers={"Referer": "https://finance.sina.com.cn",
                     "User-Agent": "Mozilla/5.0"}, timeout=6).text
        body = txt.split('"')[1] if '"' in txt else ""
        p = body.split(",")
        if len(p) < 10:
            return df
        cur = float(p[3] or 0)
        if cur <= 0:
            return df
        row = df.iloc[-1].copy()
        row["date"] = today
        row["open"] = float(p[1] or cur)
        row["high"] = float(p[4] or cur)
        row["low"] = float(p[5] or cur)
        row["close"] = cur
        row["volume"] = float(p[8] or 0)
        out = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
        out.attrs = dict(getattr(df, "attrs", {}))
        out.attrs["today_patched"] = today
        out.attrs["today_partial"] = hm < 1500
        print(f"[日线] 已补今日实时 bar {today} close={cur:.2f}"
              f"（{'盘中' if hm < 1500 else '已收盘'}）", flush=True)
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[日线] 补今日 bar 失败: {e}", flush=True)
        return df


def analyze_pattern_stats(df, windows=[5, 10, 20, 30, 60], gap_threshold=0.3):
    """
    多窗口形态统计

    Returns: {
        "overall": Counter,         # 全部形态计数
        "by_window": {5: Counter, 10: Counter, ...},
        "total_days": 180,
        "pattern_next_day": {pattern: {"up": N, "down": N, "next_avg_pct": x}},
        "suggestions": [...]
    }
    """
    if df is None or len(df) < 10:
        return None

    result = {
        "overall": Counter(),
        "by_window": {},
        "total_days": len(df),
        "pattern_next_day": {},
        "suggestions": [],
    }

    valid = df.dropna(subset=["pattern"]).copy()

    # 1) 整体统计
    for p in valid["pattern"].tolist():
        result["overall"][p] += 1

    # 2) 各窗口统计
    for w in windows:
        tail = valid.tail(w)
        result["by_window"][w] = Counter(tail["pattern"].tolist())

    # 3) 形态 → 次日表现分析 (核心: 哪种形态次日涨概率高)
    valid["next_pct"] = valid["close"].shift(-1) / valid["close"] - 1
    pattern_groups = valid.groupby("pattern")
    for p, g in pattern_groups:
        g_valid = g.dropna(subset=["next_pct"])
        if len(g_valid) < 3:
            continue
        up_count = (g_valid["next_pct"] > 0).sum()
        down_count = (g_valid["next_pct"] < 0).sum()
        avg_next = g_valid["next_pct"].mean() * 100
        result["pattern_next_day"][p] = {
            "count": len(g_valid),
            "up_rate": round(up_count / len(g_valid) * 100, 1),
            "avg_next_pct": round(avg_next, 2),
        }

    # 4) 做 T 建议
    suggestions = []

    # 4a. 高开低走 次日上涨概率
    hd_pattern = result["pattern_next_day"].get("高开低走🔴", {})
    if hd_pattern and hd_pattern.get("up_rate", 0) >= 60:
        suggestions.append(
            f"💡 高开低走🔴 后次日上涨概率 {hd_pattern['up_rate']}%, "
            f"均涨幅 {hd_pattern['avg_next_pct']}% — 高开低走日尾盘低吸做 T 成功率高")

    # 4b. 低开高走 次日延续性
    lu_pattern = result["pattern_next_day"].get("低开高走🟢", {})
    if lu_pattern and lu_pattern.get("up_rate", 0) >= 55:
        suggestions.append(
            f"💡 低开高走🟢 后次日上涨概率 {lu_pattern['up_rate']}%, "
            f"均涨幅 {lu_pattern['avg_next_pct']}% — 低开日开盘买入做 T 成功率高")

    # 4c. 最常见形态 (近60日)
    w60 = result["by_window"].get(60, Counter())
    if w60:
        top_pattern = w60.most_common(1)[0]
        top_pct = top_pattern[1] / sum(w60.values()) * 100
        suggestions.append(
            f"📊 近60日最常见形态: {top_pattern[0]} ({top_pattern[1]}天, 占{top_pct:.0f}%) — 可顺势做 T")

    # 4d. 涨跌交替规律
    hd_count = sum(1 for _ in valid["pattern"] if _ == "高开低走🔴")
    lu_count = sum(1 for _ in valid["pattern"] if _ == "低开高走🟢")
    if hd_count > lu_count * 1.5:
        suggestions.append("⚠️ 高开低走显著多于低开高走 — 市场偏空, 冲高先减仓为主")
    elif lu_count > hd_count * 1.5:
        suggestions.append("✅ 低开高走显著多于高开低走 — 市场偏多, 低开是上车机会")

    # 4e. 平走概率
    flat = sum(1 for _ in valid["pattern"] if _ and _.startswith("平"))
    if flat / len(valid) > 0.3:
        suggestions.append("⚖️ 平开比例 > 30% — 震荡市, 建议高抛低吸为主, 追涨风险大")

    result["suggestions"] = suggestions
    return result

# ═══════════════════════════════════════════════════════════════
# 🎯 反弹信号计算 — 7因子模型 (华泰金工+arXiv拐点识别)
# ═══════════════════════════════════════════════════════════════

def compute_rebound_signal(df_full, lookback=250):
    """
    7 因子反弹信号模型 — 判断"今天是不是抄底反弹日"
    
    核心逻辑 (主流 AI 量化框架):
    ┌─────────────────────────────────────────────────────┐
    │  第1层: 跌够了 (必要条件, 权重最高)                    │
    │    F1 超跌状态 — oversell_score ≤ 35                │
    │  第2层: 跌势衰竭 (关键转折点)                          │
    │    F2 缩量程度 — vol_ma5_ratio < 0.5 (量缩一半)      │
    │    F3 量价背离 — 价格新低但 RSI 没新低 (底背离)       │
    │    F4 RSI 拐头 — 3天内 RSI 从 <30 回升 > 5 点        │
    │  第3层: 承接出现 (确认信号)                            │
    │    F5 首阳确认 — 连跌 2+ 天后收出涨幅 > 1% 的阳线    │
    │    F6 布林下轨支撑 — close 触及下轨后收回到轨内       │
    │    F7 历史共振 — 回测 250 天, 类似形态次日上涨概率高  │
    └─────────────────────────────────────────────────────┘
    
    Returns:
        dict {
            "score": 0-100 综合反弹概率,
            "label": "极大概率反弹" / "大概率反弹" / "可能反弹" / "超跌但继续跌概率大" / "中性" / "非超跌",
            "action": 操作建议,
            "factors": [ {name, value, hit, weight, desc}, ... ],  # 7 个因子详情
            "backtest": {total, hit, hit_rate, samples: [(date, next_ret, hit), ...]}
        }
    """
    import pandas as pd, numpy as np
    
    # 用最近 lookback 天数据
    df = df_full.tail(lookback).reset_index(drop=True)
    n = len(df)
    if n < 30:
        return {"score": 0, "label": "数据不足", "action": "⚠️ K线数据不够", "factors": [], "backtest": {}}
    
    # 确保基础指标都有 (如果没有就现场算)
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    volumes = df.get("volume", pd.Series([1]*n)).values.astype(float)
    opens = df["open"].values
    
    # ── F1: 超跌状态 ──
    oversell_score = df["oversell_score"].iloc[-1] if "oversell_score" in df.columns else 50
    oversell_label = df["oversell_label"].iloc[-1] if "oversell_label" in df.columns else "中性"
    # 归一化: 超跌分越低越容易反弹
    f1_hit = oversell_score <= 35
    f1_score = max(0, min(100, 100 - oversell_score * 2))
    
    # ── F2: 缩量程度 ──
    vol_ma5 = np.array([np.mean(volumes[max(0, i-4):i+1]) for i in range(n)])
    vol_ratio = volumes[-1] / vol_ma5[-1] if vol_ma5[-1] > 0 else 1.0
    f2_hit = vol_ratio < 0.5
    f2_score = max(0, min(100, (0.5 - vol_ratio) * 200)) if vol_ratio < 1.0 else 0
    
    # ── F3: 量价背离 (底背离) ──
    # 价格创新低 vs RSI 没创新低
    rsi_col = df["rsi_14"].values if "rsi_14" in df.columns else None
    if rsi_col is not None and not np.isnan(rsi_col[-1]):
        # 过去 10 天内有没有价格新低但 RSI 没新低
        last10_low = np.min(lows[-10:])
        last10_rsi_min = np.min([r for r in rsi_col[-10:] if not np.isnan(r)])
        price_made_new_low = lows[-1] == last10_low
        rsi_not_new_low = (not np.isnan(rsi_col[-1])) and rsi_col[-1] > last10_rsi_min + 3
        f3_hit = price_made_new_low and rsi_not_new_low
        f3_score = 80 if f3_hit else 20
    else:
        f3_hit = False; f3_score = 30
    
    # ── F4: RSI 拐头 ──
    if rsi_col is not None and n >= 4:
        curr_rsi = rsi_col[-1]
        past_min_rsi = np.min([r for r in rsi_col[-7:] if not np.isnan(r)])
        rsi_surge = curr_rsi - past_min_rsi if not np.isnan(curr_rsi) else 0
        rsi_was_oversold = past_min_rsi < 30
        f4_hit = rsi_was_oversold and rsi_surge >= 5
        f4_score = max(0, min(100, rsi_surge * 15)) if rsi_was_oversold else 10
    else:
        f4_hit = False; f4_score = 20
    
    # ── F5: 首阳确认 ──
    # 连跌 2+ 天后收出涨幅 > 1% 的阳线
    body_pct = (closes - opens) / opens * 100
    cons_down_now = 0
    for i in range(n-1, -1, -1):
        if body_pct[i] < 0: cons_down_now += 1
        else: break
    today_body_pct = body_pct[-1]
    prev_cons_down = cons_down_now  # 今天收盘后统计
    # 昨天之前连跌了多少天
    prev_cons_down_before_today = 0
    for i in range(n-2, -1, -1):
        if body_pct[i] < 0: prev_cons_down_before_today += 1
        else: break
    # 今天是不是首阳? 即昨天之前连跌 + 今天收阳
    f5_hit = (prev_cons_down_before_today >= 2) and (today_body_pct > 1.0)
    f5_score = min(100, 50 + prev_cons_down_before_today * 10) if f5_hit else max(0, 30 - prev_cons_down_before_today * 5)
    
    # ── F6: 布林下轨支撑 ──
    bb_pct = df["bb_pct_b"].iloc[-1] if "bb_pct_b" in df.columns else 0.5
    # %B = (close - lower) / (upper - lower). 触碰下轨 = %B ≈ 0
    # 现在 %B 是多少? 如果之前 < 0.05 现在 > 0.1 = 反弹
    bb_pct_prev = df["bb_pct_b"].iloc[-3] if ("bb_pct_b" in df.columns and n >= 3) else 0.5
    f6_hit = bb_pct_prev < 0.15 and bb_pct > 0.15
    f6_score = max(0, min(100, (0.3 - bb_pct_prev) * 300)) if bb_pct_prev < 0.3 else 10
    
    # ── F7: 历史共振 (回测相似形态) ──
    # 扫 lookback 天, 找"当时满足 4+ 个因子"的日子, 看次日涨跌
    f_sim_hits = []  # 每个历史点满足了几个因子
    for i in range(20, n - 5):
        # 临时子集
        sub = df.iloc[:i+1].reset_index(drop=True)
        sub_close = sub["close"].values
        sub_high = sub["high"].values
        sub_low = sub["low"].values
        sub_vol = sub["volume"].values.astype(float) if "volume" in sub.columns else np.ones(len(sub))
        sub_open = sub["open"].values
        sub_body = (sub_close - sub_open) / sub_open * 100
        
        sim_hits = 0
        # 简化版因子 (只算当日, 不依赖未来)
        # 1. oversell 近似: 5日跌幅 + RSI
        cr5_sim = (sub_close[-1] / sub_close[-6] - 1) * 100 if len(sub_close) > 5 else 0
        rsi_sim = sub["rsi_14"].iloc[-1] if "rsi_14" in sub.columns else 50
        if cr5_sim < -3 or rsi_sim < 35: sim_hits += 1
        # 2. 缩量
        sub_vol_ma5 = np.mean(sub_vol[-5:]) if len(sub_vol) >= 5 else sub_vol[-1]
        if sub_vol[-1] < sub_vol_ma5 * 0.6: sim_hits += 1
        # 3. RSI 拐头
        if "rsi_14" in sub.columns and len(sub) >= 4:
            rsi_past_min = min(r for r in sub["rsi_14"].iloc[-7:].values if not np.isnan(r))
            curr_r = sub["rsi_14"].iloc[-1]
            if curr_r - rsi_past_min > 3 and rsi_past_min < 35: sim_hits += 1
        # 4. 首阳
        cons_d = 0
        for j in range(len(sub_body)-2, -1, -1):
            if sub_body[j] < 0: cons_d += 1
            else: break
        if cons_d >= 2 and sub_body[-1] > 0.5: sim_hits += 1
        # 5. 布林下轨
        if "bb_pct_b" in sub.columns and sub["bb_pct_b"].iloc[-1] < 0.25: sim_hits += 1
        
        f_sim_hits.append((i, sim_hits))
    
    # 统计: 满足 3+ 个因子的日子, 次日涨跌
    backtest_samples = []
    for idx, sim_h in f_sim_hits:
        if sim_h >= 3 and idx + 1 < n:
            next_ret = (closes[idx + 1] / closes[idx] - 1) * 100
            hit = next_ret > 0
            date_str = str(df["date"].iloc[idx])[:10]
            backtest_samples.append((date_str, round(next_ret, 2), hit, sim_h))
    
    bt_total = len(backtest_samples)
    bt_hit = sum(1 for s in backtest_samples if s[2])
    bt_hit_rate = bt_hit / bt_total * 100 if bt_total > 0 else 50
    f7_score = bt_hit_rate if bt_total >= 5 else 50
    
    # ── 综合 7 因子打分 (按主流框架权重) ──
    weights = {
        "F1_超跌状态": 0.25,   # 跌够了 25%
        "F2_缩量程度": 0.15,   # 量能 15%
        "F3_量价背离": 0.15,   # 背离 15%
        "F4_RSI拐头": 0.15,    # RSI 15%
        "F5_首阳确认": 0.12,   # 承接 12%
        "F6_布林支撑": 0.08,   # 布林 8%
        "F7_历史共振": 0.10,   # 历史 10%
    }
    
    factor_scores = {
        "F1_超跌状态": f1_score,
        "F2_缩量程度": f2_score,
        "F3_量价背离": f3_score,
        "F4_RSI拐头": f4_score,
        "F5_首阳确认": f5_score,
        "F6_布林支撑": f6_score,
        "F7_历史共振": f7_score,
    }
    
    factor_hit = {
        "F1_超跌状态": f1_hit,
        "F2_缩量程度": f2_hit,
        "F3_量价背离": f3_hit,
        "F4_RSI拐头": f4_hit,
        "F5_首阳确认": f5_hit,
        "F6_布林支撑": f6_hit,
        "F7_历史共振": bt_hit_rate >= 60,
    }
    
    score = sum(factor_scores[k] * weights[k] for k in weights)
    score = round(score, 1)
    
    # ── 标签 ──
    total_hits = sum(1 for v in factor_hit.values() if v)
    if score >= 70 and total_hits >= 5:
        label = "🟢 极大概率反弹"
        action = "🔥 可积极承接, 反弹概率 > 70%"
    elif score >= 55 and total_hits >= 4:
        label = "🟢 大概率反弹"
        action = "✅ 可以试仓, 设好止损"
    elif score >= 40:
        label = "🟡 可能反弹"
        action = "⚠️ 轻仓试探, 确认后加码"
    elif score >= 25:
        label = "🟠 超跌但不确定"
        action = "⏸️ 观望为主, 等首阳确认"
    elif oversell_score <= 35:
        label = "🔴 超跌但可能继续跌"
        action = "⚠️ 熊市不言底, 别抄底接飞刀"
    else:
        label = "⚪ 中性 (非超跌状态)"
        action = "📊 观望"
    
    # ── 因子详情 ──
    factor_details = [
        {
            "key": "F1_超跌状态", "name": "超跌状态", "weight": "25%",
            "value": f"超跌分={oversell_score:.1f} 状态={oversell_label}",
            "hit": f1_hit, "desc": "跌够了是反弹的前提 — 超跌分≤35 视为跌透"
        },
        {
            "key": "F2_缩量程度", "name": "缩量程度", "weight": "15%",
            "value": f"今日量/5日均量={vol_ratio:.2f}×",
            "hit": f2_hit, "desc": "抛压衰竭信号 — 量缩到50%以下说明没人卖了"
        },
        {
            "key": "F3_量价背离", "name": "量价背离", "weight": "15%",
            "value": f"{'价格新低但RSI没新低' if f3_hit else '无背离信号'}",
            "hit": f3_hit, "desc": "经典底背离 — 价格创新低但RSI没创新低, 空头力竭"
        },
        {
            "key": "F4_RSI拐头", "name": "RSI拐头", "weight": "15%",
            "value": f"RSI从{last10_rsi_min:.0f}回升到{curr_rsi:.0f}(+{rsi_surge:.0f})" if rsi_col is not None else "RSI数据缺失",
            "hit": f4_hit, "desc": "RSI<30 后回升 5 点以上 — 动能从空转多"
        },
        {
            "key": "F5_首阳确认", "name": "首阳确认", "weight": "12%",
            "value": f"连跌{prev_cons_down_before_today}天后收阳 {today_body_pct:+.2f}%" if f5_hit else f"连跌{prev_cons_down_before_today}天但未收阳",
            "hit": f5_hit, "desc": "连跌 2+ 天后首根阳线 + 涨幅>1% — 多头开始反击"
        },
        {
            "key": "F6_布林支撑", "name": "布林下轨支撑", "weight": "8%",
            "value": f"%B从 {bb_pct_prev:.2f} → {bb_pct:.2f}",
            "hit": f6_hit, "desc": "价格触布林下轨(%B<0.15)后回升到轨内 — 有支撑"
        },
        {
            "key": "F7_历史共振", "name": "历史共振", "weight": "10%",
            "value": f"回测{bt_total}次 次日上涨率={bt_hit_rate:.0f}%",
            "hit": bt_hit_rate >= 60, "desc": f"过去{lookback}天相似形态次日上涨率{(bt_hit_rate):.0f}% — {'历史支持反弹' if bt_hit_rate >= 60 else '历史反弹概率一般'}"
        },
    ]
    
    return {
        "score": score,
        "label": label,
        "action": action,
        "factors": factor_details,
        "backtest": {
            "total": bt_total, "hit": bt_hit, "hit_rate": round(bt_hit_rate, 1),
            "samples": backtest_samples[-20:]  # 最近 20 个样本
        },
        "hits": total_hits,
        "oversell_score": oversell_score,
        "vol_ratio": round(vol_ratio, 3),
        "rsi_curr": round(curr_rsi, 1) if rsi_col is not None else None,
    }


# ═══════════════════════════════════════════════════════════════
# 🦅 奇迹日识别 — 5维度量化模型
# ═══════════════════════════════════════════════════════════════

def identify_miracle_day(df_daily, target_date=None):
    """
    5 维度奇迹日识别 — 判断某一天是否是大奇迹日
    
    定义: 大奇迹日 = 早盘强势特征 + 全天大涨 (历史上能改变短期趋势的关键日)
    
    维度 (参考华泰金工《行情"奇点"识别与跟踪》):
    ┌─────────────────────────────────────────────────────────┐
    │ D1 高开幅度 (20%)    — 开盘涨幅 vs 昨日收盘             │
    │ D2 早盘承接 (25%)    — 10:00 前是否持续上涨不回落        │
    │ D3 5min阳线比 (20%)  — 早盘 5min K线阳线占比            │
    │ D4 量能放大 (20%)    — 全天量/20日均量                   │
    │ D5 全天涨幅 (15%)    — 收盘涨幅                          │
    └─────────────────────────────────────────────────────────┘
    
    评分 ≥ 60 且 D2+D3 同时命中 → 🦅 大奇迹日
    评分 ≥ 45 且 D2 命中 → 🟡 可能是奇迹日
    
    Returns:
        dict {date, score, label, dimensions: [{name, value, hit, weight, desc, detail}], reason}
    """
    import pandas as pd, numpy as np
    
    if target_date is None:
        target_date = df_daily["date"].iloc[-1]
    target_date = str(target_date)[:10]
    
    # 找到目标日 + 前一日
    df_d = df_daily.copy()
    df_d["date_str"] = df_d["date"].astype(str).str[:10]
    row_idx = df_d[df_d["date_str"] == target_date].index
    if len(row_idx) == 0:
        return {"score": 0, "label": f"❌ 找不到 {target_date} 的数据",
                "reason": "日期不在 K 线覆盖范围内", "dimensions": [], "date": target_date}
    
    i = row_idx[0]
    if i == 0:
        return {"score": 0, "label": f"❌ {target_date} 是第一根K线, 无前日参考",
                "reason": "需要前一日数据才能计算高开", "dimensions": [], "date": target_date}
    
    today = df_d.iloc[i]
    yest = df_d.iloc[i-1]
    
    o = float(today["open"]); h = float(today["high"]); l = float(today["low"])
    c = float(today["close"]); v = float(today.get("volume", 0))
    yc = float(yest["close"])
    
    # ── D1: 高开幅度 (20%) ──
    gap_pct = (o - yc) / yc * 100
    # 理想奇迹日: 高开 0.5-2% (太高容易低走, 太低不够强势)
    if 0.3 <= gap_pct <= 2.0:
        d1_hit = True
        d1_score = 100
    elif 0 <= gap_pct < 0.3:
        d1_hit = False; d1_score = 50
    elif 2.0 < gap_pct <= 4.0:
        d1_hit = False; d1_score = 70  # 高开太多反而有风险
    elif gap_pct < 0:
        d1_hit = False; d1_score = 20  # 低开
    else:
        d1_hit = False; d1_score = 40
    
    # ── D2: 早盘承接 (25%) — 用 pattern + body_pct 推断 ──
    pattern = str(today.get("pattern", ""))
    high_slot = str(today.get("high_slot", "—"))
    body_pct = (c - o) / o * 100
    gap_check = gap_pct > 0  # 高开
    
    # 高开高走 + 实体 > 1% = 承接强
    d2_hit = ("高开高走" in pattern) and body_pct > 0.5
    if d2_hit:
        d2_score = 100
    elif "高开高走" in pattern:
        d2_score = 75
    elif "低开高走" in pattern and body_pct > 0.5:
        d2_score = 70  # 低开高走也是承接好
    elif "低开高走" in pattern:
        d2_score = 60
    elif "高开低走" in pattern:
        d2_score = 20
    else:
        d2_score = 40
    
    # ── D3: 5min 阳线比 (20%) — 用 body_pct + 大盘对比推断 ──
    rel_pct = today.get("rel_pct", 0)
    if pd.isna(rel_pct): rel_pct = 0
    
    d3_hit = (body_pct > 1.0) and (rel_pct > 0)
    if d3_hit:
        d3_score = 100
    elif body_pct > 0:
        d3_score = 65
    else:
        d3_score = 30
    
    # ── D4: 量能放大 (20%) ──
    vol_ma20 = df_d["volume"].iloc[max(0,i-20):i+1].astype(float).mean()
    vol_ratio = v / vol_ma20 if vol_ma20 > 0 else 1.0
    
    d4_hit = vol_ratio >= 1.2
    if vol_ratio >= 1.5: d4_score = 100
    elif vol_ratio >= 1.2: d4_score = 80
    elif vol_ratio >= 0.8: d4_score = 50
    else: d4_score = 25
    
    # ── D5: 全天涨幅 (15%) ──
    full_pct = (c - yc) / yc * 100
    
    d5_hit = full_pct >= 2.0
    if full_pct >= 5.0: d5_score = 100
    elif full_pct >= 3.0: d5_score = 85
    elif full_pct >= 2.0: d5_score = 70
    elif full_pct >= 1.0: d5_score = 50
    elif full_pct >= 0: d5_score = 30
    else: d5_score = 10
    
    # ── 综合得分 ──
    weights = {"D1": 0.20, "D2": 0.25, "D3": 0.20, "D4": 0.20, "D5": 0.15}
    score = round(d1_score*weights["D1"] + d2_score*weights["D2"] + d3_score*weights["D3"] + d4_score*weights["D4"] + d5_score*weights["D5"], 1)
    
    total_hits = sum([d1_hit, d2_hit, d3_hit, d4_hit, d5_hit])
    
    if score >= 60 and d2_hit and d3_hit:
        label = "🦅🦅🦅 大奇迹日!!!"
    elif score >= 55 and total_hits >= 4:
        label = "🦅🦅 大概率奇迹日"
    elif score >= 45 and total_hits >= 3:
        label = "🦅 可能是奇迹日"
    elif score >= 35:
        label = "🟡 偏强但不够"
    else:
        label = "⚪ 普通交易日"
    
    # ── 原因分析 ──
    reasons = []
    if d1_hit:
        reasons.append(f"✅ 理想高开 {gap_pct:+.2f}% (0.3-2% 是奇迹日黄金区间)")
    else:
        reasons.append(f"{'⚠️' if abs(gap_pct) > 0.5 else 'ℹ️'} 高开 {gap_pct:+.2f}% ({'太高易低走' if gap_pct > 2 else '低开' if gap_pct < 0 else '偏低'})")
    
    if d2_hit:
        reasons.append(f"✅ 早盘承接强: {pattern} + 高点在{high_slot[:5]}")
    else:
        reasons.append(f"{'⚠️' if d2_score < 50 else 'ℹ️'} 早盘承接一般: 形态={pattern[:8]} 高点={high_slot[:5]}")
    
    if d3_hit:
        reasons.append(f"✅ 5min阳线密集: 收阳 {body_pct:+.2f}% + 相对大盘 {rel_pct:+.2f}%")
    else:
        reasons.append(f"{'⚠️' if d3_score < 50 else 'ℹ️'} 阳线比一般: 实体 {body_pct:+.2f}%")
    
    if d4_hit:
        reasons.append(f"✅ 量能放大 {vol_ratio:.2f}× (20日均量)")
    else:
        reasons.append(f"{'⚠️' if vol_ratio < 0.8 else 'ℹ️'} 量能 {vol_ratio:.2f}× ({'缩量' if vol_ratio < 0.8 else '温和'})")
    
    if d5_hit:
        reasons.append(f"✅ 全天涨幅 {full_pct:+.2f}% ≥ 2%")
    else:
        reasons.append(f"{'⚠️' if full_pct < 0 else 'ℹ️'} 全天涨幅 {full_pct:+.2f}%")
    
    # 关键判断
    if score >= 60 and d2_hit and d3_hit:
        key_msg = "🔥 核心三要素全中! 高开承接+早盘阳线+量能配合 = 典型大奇迹日"
    elif d2_hit and d3_hit and not d1_hit:
        key_msg = "✅ 承接+阳线都有, 但高开不理想 — 低开高走型奇迹日"
    elif score >= 45:
        key_msg = "⚡ 接近奇迹日阈值, 差一点"
    else:
        key_msg = "📊 不太像奇迹日"
    
    dimensions = [
        {"key": "D1_高开幅度", "name": "D1 高开幅度", "weight": "20%",
         "value": f"{gap_pct:+.2f}% (open={o:.2f} vs 昨收={yc:.2f})",
         "hit": d1_hit, "score": d1_score,
         "desc": "高开 0.3-2% 是奇迹日黄金区间 — 太低不强势, 太高容易低走",
         "detail": f"昨日收盘 {yc:.2f} → 今日开盘 {o:.2f} → 高开 {gap_pct:+.2f}%"},
        {"key": "D2_早盘承接", "name": "D2 早盘承接", "weight": "25%",
         "value": f"形态={pattern[:10]} 高点={high_slot[:5]}",
         "hit": d2_hit, "score": d2_score,
         "desc": "高开高走 + 高点在上午(09-11点) = 多头持续进攻, 不是冲高回落",
         "detail": f"今日形态 {pattern} + 高点时段 {high_slot[:8]}"},
        {"key": "D3_5min阳线比", "name": "D3 5min阳线比", "weight": "20%",
         "value": f"实体={body_pct:+.2f}% 相对大盘={rel_pct:+.2f}%",
         "hit": d3_hit, "score": d3_score,
         "desc": "实体涨幅>1% + 跑赢大盘 → 早盘5min K线大概率阳线密集",
         "detail": f"开盘 {o:.2f} → 收盘 {c:.2f} → 实体 {body_pct:+.2f}%"},
        {"key": "D4_量能放大", "name": "D4 量能放大", "weight": "20%",
         "value": f"{vol_ratio:.2f}× (20日均量={vol_ma20:.0f})",
         "hit": d4_hit, "score": d4_score,
         "desc": "量能 ≥ 1.2× 20日均量 → 有增量资金进场配合",
         "detail": f"今日成交 {v:.0f} vs 20日均 {vol_ma20:.0f} → 放大 {vol_ratio:.1%}"},
        {"key": "D5_全天涨幅", "name": "D5 全天涨幅", "weight": "15%",
         "value": f"{full_pct:+.2f}%",
         "hit": d5_hit, "score": d5_score,
         "desc": "全天涨幅 ≥ 2% 才算有赚钱效应, 能吸引跟风资金",
         "detail": f"昨收 {yc:.2f} → 今收 {c:.2f} → 涨 {full_pct:+.2f}%"},
    ]
    
    return {
        "date": target_date,
        "score": score,
        "label": label,
        "reason": key_msg,
        "dimensions": dimensions,
        "reasons": reasons,
        "hits": total_hits,
        "full_pct": round(full_pct, 2),
        "gap_pct": round(gap_pct, 2),
        "pattern": pattern,
        "volume_ratio": round(vol_ratio, 2),
        "high_slot": high_slot,
    }


def scan_miracle_days(df_daily, days=60):
    """扫描最近 N 天, 找出所有奇迹日"""
    import pandas as pd
    
    results = []
    df = df_daily.tail(days).reset_index(drop=True)
    
    for i in range(1, len(df)):
        date_str = str(df.iloc[i]["date"])[:10]
        try:
            r = identify_miracle_day(df, target_date=date_str)
            if r["score"] >= 45:
                results.append(r)
        except Exception:
            pass
    
    # 按分数排序
    results.sort(key=lambda x: x["score"], reverse=True)
    return results


# ═══════════════════════════════════════════════════════════════
# 🔮 明日形态推断 — A股量化主流因子体系
# ═══════════════════════════════════════════════════════════════

def predict_next_day_pattern(df, code="000001", app=None):
    """
    基于 A股量化主流因子 + 大数法则 推断明日开盘形态
    6 种形态: 高开高走🟢 / 高开低走🔴 / 低开高走🟢 / 低开低走🔴 / 平走高🟢 / 平走低🔴

    因子权重:
      1. 大数法则 · 历史条件概率  40%  ← 最核心, 相似状态次日分布
      2. 指数位置 · MA多空        15%  ← 价格 vs MA20/60/120
      3. 量能 · 相对均量          15%  ← 今日量 / 60日均量
      4. MA5 动量斜率            10%  ← 短期趋势方向
      5. 北向/涨跌家数           10%  ← 资金情绪
      6. 情绪 · 连板高度          10%  ← 涨停数/炸板率
    """
    import numpy as np
    pattern_keys = ["高开高走🟢", "高开低走🔴", "低开高走🟢", "低开低走🔴",
                    "平走高🟢", "平走低🔴"]
    n = len(df)
    if n < 60:
        return {"error": f"历史数据不足 60 天 (当前 {n})", "ok": False}

    closes = df["close"].values.astype(float)
    highs = df["high"].values.astype(float) if "high" in df.columns else closes.copy()
    lows = df["low"].values.astype(float) if "low" in df.columns else closes.copy()
    opens = df["open"].values.astype(float)
    volumes = df["volume"].values.astype(float) if "volume" in df.columns else np.ones(n) * np.nan

    # 今日状态 (T日)
    price_t = closes[-1]
    price_t1 = closes[-2] if n >= 2 else price_t
    ret_t = (price_t - price_t1) / price_t1 * 100

    # ═══════════════════════════════════════════════════════
    # 因子1: 大数法则 — 找历史上"跟今日状态相似"的日子, 看次日形态分布
    # ═══════════════════════════════════════════════════════
    scores = {p: 0.0 for p in pattern_keys}
    reasons = []

    # 今日状态标签 (3 个维度各 3 档 → 最多 27 种组合, 取 top5 相似)
    def _bucket(val, lo, mid, hi):
        """把连续值切成 3 档"""
        if val <= lo: return -1
        elif val <= mid: return 0
        else: return 1

    # 计算历史各指标
    ma20 = np.array([np.mean(closes[max(0, i-19):i+1]) for i in range(n)])
    ma60 = np.array([np.mean(closes[max(0, i-59):i+1]) for i in range(n)])
    vol_ma60 = np.array([np.mean(volumes[max(0, i-59):i+1]) if not np.isnan(volumes[i]) and volumes[i] > 0 else np.nan for i in range(n)])

    # 今日分桶
    pos_t = (price_t - ma60[-1]) / ma60[-1] * 100  # 距 MA60 %
    pos_bucket_t = _bucket(pos_t, -3, 3, 3)  # -1=低位, 0=中位, 1=高位
    # 量能分桶
    vol_ratio_t = volumes[-1] / vol_ma60[-1] if vol_ma60[-1] and not np.isnan(volumes[-1]) and volumes[-1] > 0 else 1.0
    vol_bucket_t = _bucket(vol_ratio_t, 0.7, 1.3, 1.3)  # -1=缩量, 0=平量, 1=放量
    # 动量分桶 (MA5 斜率)
    ma5_now = np.mean(closes[-5:]) if n >= 5 else price_t
    ma5_prev = np.mean(closes[-10:-5]) if n >= 10 else ma5_now
    mom_bucket_t = _bucket((ma5_now - ma5_prev) / ma5_prev * 100, -0.3, 0.3, 0.3)

    # 找历史相似日子 (排除最后一天, 因为它没有 next pattern)
    sim_count = {p: 0 for p in pattern_keys}
    sim_total = 0
    weights_by_dist = []  # (距离, pattern)

    for i in range(60, n - 1):  # 从 60 天开始 (MA60 有意义), 到倒数第2天 (有次日)
        # 历史日 i 的分桶
        pos_i = (closes[i] - ma60[i]) / ma60[i] * 100 if ma60[i] else 0
        pos_b_i = _bucket(pos_i, -3, 3, 3)
        vol_ratio_i = volumes[i] / vol_ma60[i] if vol_ma60[i] and not np.isnan(volumes[i]) and volumes[i] > 0 else 1.0
        vol_b_i = _bucket(vol_ratio_i, 0.7, 1.3, 1.3)
        ma5_i = np.mean(closes[max(0, i-4):i+1])
        ma5_p_i = np.mean(closes[max(0, i-9):i-4]) if i >= 10 else ma5_i
        mom_b_i = _bucket((ma5_i - ma5_p_i) / ma5_p_i * 100 if ma5_p_i else 0, -0.3, 0.3, 0.3)

        # 计算距离 (0~3, 越小越相似)
        dist = abs(pos_b_i - pos_bucket_t) + abs(vol_b_i - vol_bucket_t) + abs(mom_b_i - mom_bucket_t)
        if dist <= 2:  # 只看相似的 (dist=0 最像, 最多12%的日子)
            # 次日形态 = df["pattern"][i+1]
            pattern_next = df["pattern"].iloc[i + 1]
            if pattern_next in sim_count:
                w = 1.0 / (1.0 + dist * 0.3)  # 越像权重越高
                weights_by_dist.append((dist, pattern_next, w))
                sim_count[pattern_next] += w
                sim_total += w

    # 大数法则得分
    if sim_total >= 5:  # 至少 5 个相似样本
        for p in pattern_keys:
            scores[p] += (sim_count.get(p, 0) / sim_total) * 0.40
        top_p = max(sim_count, key=sim_count.get)
        top_ratio = sim_count[top_p] / sim_total
        reasons.append(f"📊【大数法则】找了 {int(sim_total)} 个历史相似状态 (位置{['低','中','高'][pos_bucket_t+1]}位+量能{['缩','平','放'][vol_bucket_t+1]}量+动量{['下','平','上'][mom_bucket_t+1]}) → 次日「{top_p[:4]}」胜率 {top_ratio*100:.0f}%")
    else:
        # 样本太少 → 降级用整体统计
        reasons.append(f"📊【大数法则】相似样本不足 5 (仅找到 {int(sim_total)}), 降级用整体形态分布")

    # ═══════════════════════════════════════════════════════
    # 因子2: 指数位置 — MA 多空排列
    # ═══════════════════════════════════════════════════════
    if ma60[-1] and ma20[-1]:
        above_ma20 = price_t > ma20[-1]
        above_ma60 = price_t > ma60[-1]
        # 多空排列 → 高开形态概率
        if above_ma20 and above_ma60:
            # 多头排列, 高开高走概率高
            scores["高开高走🟢"] += 0.12
            scores["平走高🟢"] += 0.03
            reasons.append(f"📈【指数位置】多空排列 (价{price_t:.0f}>MA20={ma20[-1]:.0f}>MA60={ma60[-1]:.0f}) → 高开高走偏好")
        elif not above_ma20 and not above_ma60:
            # 空头排列, 低开低走概率高
            scores["低开低走🔴"] += 0.12
            scores["高开低走🔴"] += 0.03
            reasons.append(f"📉【指数位置】空头排列 (价{price_t:.0f}<MA20={ma20[-1]:.0f}<MA60={ma60[-1]:.0f}) → 低开低走偏好")
        elif above_ma20 and not above_ma60:
            # 反弹中, 平开高走概率
            scores["平走高🟢"] += 0.08
            scores["低开高走🟢"] += 0.07
            reasons.append(f"🔄【指数位置】反弹期 (价在MA60下方但MA20上方) → 平开/低开高走偏好")
        else:
            # 回踩中
            scores["高开低走🔴"] += 0.07
            scores["平走低🔴"] += 0.08
            reasons.append(f"🔻【指数位置】回踩期 (价在MA20下方但MA60上方) → 高开/平开低走偏好")

    # ═══════════════════════════════════════════════════════
    # 因子3: 量能 — 相对均量
    # ═══════════════════════════════════════════════════════
    if vol_ratio_t > 0:
        if vol_ratio_t > 1.5:
            # 天量 → 次日大概率高开或低开高走 (情绪延续)
            if ret_t >= 0:
                scores["高开高走🟢"] += 0.10; scores["高开低走🔴"] += 0.05
            else:
                scores["低开高走🟢"] += 0.10; scores["平走高🟢"] += 0.05
            reasons.append(f"📊【量能】放量 ({vol_ratio_t:.1f}x 60日均量) 今日{'涨' if ret_t >= 0 else '跌'} → {'情绪延续' if ret_t >= 0 else '恐慌出清后反弹'}")
        elif vol_ratio_t < 0.6:
            # 地量 → 次日大概率平走高/低开高走 (变盘信号)
            scores["低开高走🟢"] += 0.08; scores["平走高🟢"] += 0.07
            reasons.append(f"📉【量能】缩量 ({vol_ratio_t:.1f}x 60日均量) → 变盘信号, 低开/平走高概率高")
        else:
            reasons.append(f"📊【量能】平量 ({vol_ratio_t:.1f}x 60日均量) → 中性, 看其他因子")

    # ═══════════════════════════════════════════════════════
    # 因子4: MA5 动量斜率
    # ═══════════════════════════════════════════════════════
    if ma5_now and ma5_prev:
        mom_pct = (ma5_now - ma5_prev) / ma5_prev * 100
        if mom_pct > 0.5:
            scores["高开高走🟢"] += 0.07; scores["平走高🟢"] += 0.03
            reasons.append(f"📈【动量】MA5 上拐 (斜率 +{mom_pct:.2f}%) → 高开延续")
        elif mom_pct < -0.5:
            scores["低开低走🔴"] += 0.07; scores["高开低走🔴"] += 0.03
            reasons.append(f"📉【动量】MA5 下拐 (斜率 {mom_pct:.2f}%) → 低开延续")
        else:
            reasons.append(f"⚖️【动量】MA5 走平 (斜率 {mom_pct:+.2f}%) → 方向不明")

    # ═══════════════════════════════════════════════════════
    # 因子5+6: 北向/涨跌家数 + 情绪 (尝试从 app 拿, 拿不到用硬编码)
    # ═══════════════════════════════════════════════════════
    sentiment_up = None
    up_count = down_count = None
    sh_pct = 0.0

    try:
        if app is not None and hasattr(app, '_get_market_up_down_counts'):
            upd = app._get_market_up_down_counts()
            if upd and isinstance(upd, dict):
                up_count = upd.get("up")
                down_count = upd.get("down")
                if up_count and down_count:
                    total = up_count + down_count
                    sentiment_up = up_count / total
    except Exception:
        pass

    try:
        from ui.speculator_watch import _get_sina_realtime
        rt = _get_sina_realtime()
        if rt:
            sh_pct = rt.get("indices", {}).get("IH", {}).get("pct", 0)
    except Exception:
        pass

    if sentiment_up is not None:
        # 涨跌家数比例 → 情绪指标
        if sentiment_up > 0.65:
            scores["高开高走🟢"] += 0.06; scores["平走高🟢"] += 0.04
            reasons.append(f"🔥【情绪】涨跌家数 {up_count}涨/{down_count}跌 ({sentiment_up*100:.0f}%) → 情绪高涨, 高开")
        elif sentiment_up < 0.35:
            scores["低开低走🔴"] += 0.06; scores["高开低走🔴"] += 0.04
            reasons.append(f"❄️【情绪】涨跌家数 {up_count}涨/{down_count}跌 ({sentiment_up*100:.0f}%) → 冰点, 低开")
        else:
            reasons.append(f"⚖️【情绪】涨跌家数平衡 ({sentiment_up*100:.0f}% 上涨)")

    # 实时大盘涨跌 → 辅助
    if sh_pct > 1.5:
        scores["高开高走🟢"] += 0.05
    elif sh_pct < -1.5:
        scores["低开低走🔴"] += 0.05

    # ═══════════════════════════════════════════════════════
    # 每个因子对每个形态的 raw score 贡献 (给 UI 展示用)
    # ═══════════════════════════════════════════════════════
    factor_contrib = {}  # factor_key → {pattern: delta}
    # 大数法则
    _fc1 = {p: (sim_count.get(p, 0) / sim_total * 0.40) if sim_total >= 5 else 0.0
            for p in pattern_keys}
    factor_contrib["①大数法则"] = _fc1

    # 指数位置
    _fc2 = {p: 0.0 for p in pattern_keys}
    if ma60[-1] and ma20[-1]:
        above_ma20 = price_t > ma20[-1]
        above_ma60 = price_t > ma60[-1]
        if above_ma20 and above_ma60:
            _fc2["高开高走🟢"] = 0.12; _fc2["平走高🟢"] = 0.03
        elif not above_ma20 and not above_ma60:
            _fc2["低开低走🔴"] = 0.12; _fc2["高开低走🔴"] = 0.03
        elif above_ma20 and not above_ma60:
            _fc2["平走高🟢"] = 0.08; _fc2["低开高走🟢"] = 0.07
        else:
            _fc2["高开低走🔴"] = 0.07; _fc2["平走低🔴"] = 0.08
    factor_contrib["②指数位置"] = _fc2

    # 量能
    _fc3 = {p: 0.0 for p in pattern_keys}
    if vol_ratio_t > 0:
        if vol_ratio_t > 1.5:
            if ret_t >= 0:
                _fc3["高开高走🟢"] = 0.10; _fc3["高开低走🔴"] = 0.05
            else:
                _fc3["低开高走🟢"] = 0.10; _fc3["平走高🟢"] = 0.05
        elif vol_ratio_t < 0.6:
            _fc3["低开高走🟢"] = 0.08; _fc3["平走高🟢"] = 0.07
    factor_contrib["③量能"] = _fc3

    # 动量
    _fc4 = {p: 0.0 for p in pattern_keys}
    if ma5_now and ma5_prev:
        mom_pct = (ma5_now - ma5_prev) / ma5_prev * 100
        if mom_pct > 0.5:
            _fc4["高开高走🟢"] = 0.07; _fc4["平走高🟢"] = 0.03
        elif mom_pct < -0.5:
            _fc4["低开低走🔴"] = 0.07; _fc4["高开低走🔴"] = 0.03
    factor_contrib["④动量"] = _fc4

    # 情绪
    _fc5 = {p: 0.0 for p in pattern_keys}
    if sentiment_up is not None:
        if sentiment_up > 0.65:
            _fc5["高开高走🟢"] = 0.06; _fc5["平走高🟢"] = 0.04
        elif sentiment_up < 0.35:
            _fc5["低开低走🔴"] = 0.06; _fc5["高开低走🔴"] = 0.04
    if sh_pct > 1.5:
        _fc5["高开高走🟢"] += 0.05
    elif sh_pct < -1.5:
        _fc5["低开低走🔴"] += 0.05
    factor_contrib["⑤情绪"] = _fc5

    # ═══════════════════════════════════════════════════════
    # 归一化 probs (6 因子加总 → 归一化)
    # ═══════════════════════════════════════════════════════
    total_score = sum(scores.values())
    if total_score < 0.01:
        total_score = 0.01
    probs = {p: scores[p] / total_score for p in pattern_keys}

    best = max(probs, key=probs.get)
    sorted_p = sorted(probs.items(), key=lambda x: -x[1])

    # 置信度
    top_prob = sorted_p[0][1]
    conf_level = "高" if top_prob >= 0.30 else ("中" if top_prob >= 0.22 else "低")

    return {
        "ok": True,
        "best": best,
        "confidence": conf_level,
        "probs": sorted_p,
        "factor_contrib": factor_contrib,  # 🆕 因子贡献拆解
        "reasons": reasons,
        "today_state": {
            "price": price_t, "ret_pct": ret_t,
            "ma20": ma20[-1], "ma60": ma60[-1],
            "pos_bucket": ["低位", "中位", "高位"][pos_bucket_t + 1],
            "vol_ratio": vol_ratio_t,
            "vol_bucket": ["缩量", "平量", "放量"][vol_bucket_t + 1],
            "mom_bucket": ["向下", "平", "向上"][mom_bucket_t + 1],
            "sh_pct": sh_pct,
            "sentiment_up": sentiment_up,
        }
    }


def predict_today_from_yesterday(df, code="000001", app=None):
    """
    🔮 今日回看 — 用昨天(T-1)收盘数据推断今天(T)形态, 跟实际对比验证模型

    返回:
      - predicted: 完整推断结果 (best, probs, factor_contrib...)
      - actual: 今天实际形态
      - hit: bool — 推断第一名是否命中
      - top3_hit: bool — 实际形态是否在 Top3 概率里
      - accuracy: 模型历史回测胜率 (相似样本条件概率)
    """
    n = len(df)
    if n < 61:
        return {"ok": False, "error": "历史数据不足"}

    # 用 yesterday 的状态做推断 (T-1 的所有值)
    # 复用同一个 predict 函数的逻辑 — 把 df 去掉最后一行, 就相当于 "今天变成了昨天"
    # 但更清晰的做法: 直接改 predict 的查询索引
    import numpy as np
    from collections import Counter

    pattern_keys = ["高开高走🟢", "高开低走🔴", "低开高走🟢", "低开低走🔴",
                    "平走高🟢", "平走低🔴"]
    closes = df["close"].values.astype(float)
    highs = df["high"].values.astype(float) if "high" in df.columns else closes.copy()
    lows = df["low"].values.astype(float) if "low" in df.columns else closes.copy()
    opens = df["open"].values.astype(float)
    volumes = df["volume"].values.astype(float) if "volume" in df.columns else np.ones(n) * np.nan

    def _bucket(val, lo, mid, hi):
        if val <= lo: return -1
        elif val <= mid: return 0
        else: return 1

    # ═══════════════════════════════════════════════════════
    # 关键: 用 T-1 (昨天) 的状态
    # ═══════════════════════════════════════════════════════
    idx_yesterday = n - 2  # T-1
    idx_today = n - 1      # T

    ma20 = np.array([np.mean(closes[max(0, i-19):i+1]) for i in range(n)])
    ma60 = np.array([np.mean(closes[max(0, i-59):i+1]) for i in range(n)])
    vol_ma60 = np.array([np.mean(volumes[max(0, i-59):i+1]) if not np.isnan(volumes[i]) and volumes[i] > 0 else np.nan for i in range(n)])

    # 昨天状态
    price_y = closes[idx_yesterday]
    pos_y = (price_y - ma60[idx_yesterday]) / ma60[idx_yesterday] * 100
    pos_bucket_y = _bucket(pos_y, -3, 3, 3)
    vol_ratio_y = volumes[idx_yesterday] / vol_ma60[idx_yesterday] if vol_ma60[idx_yesterday] and not np.isnan(volumes[idx_yesterday]) and volumes[idx_yesterday] > 0 else 1.0
    vol_bucket_y = _bucket(vol_ratio_y, 0.7, 1.3, 1.3)
    ma5_now_y = np.mean(closes[idx_yesterday-4:idx_yesterday+1]) if idx_yesterday >= 4 else price_y
    ma5_prev_y = np.mean(closes[idx_yesterday-9:idx_yesterday-4]) if idx_yesterday >= 10 else ma5_now_y
    mom_bucket_y = _bucket((ma5_now_y - ma5_prev_y) / ma5_prev_y * 100 if ma5_prev_y else 0, -0.3, 0.3, 0.3)
    ret_y = (price_y - closes[idx_yesterday-1]) / closes[idx_yesterday-1] * 100 if idx_yesterday >= 1 else 0

    # 实际今天形态
    actual_pattern = str(df["pattern"].iloc[idx_today]) if "pattern" in df.columns else "未知"
    price_today = closes[idx_today]
    ret_today = (price_today - price_y) / price_y * 100

    # ═══════════════════════════════════════════════════════
    # 大数法则: 在历史 i=60..idx_yesterday-1 中找相似 (排除昨天和今天!)
    # ═══════════════════════════════════════════════════════
    scores = {p: 0.0 for p in pattern_keys}
    reasons = []

    sim_count = {p: 0.0 for p in pattern_keys}
    sim_total = 0
    for i in range(60, idx_yesterday):  # 到 idx_yesterday 为止 (不含昨天)
        pos_i = (closes[i] - ma60[i]) / ma60[i] * 100 if ma60[i] else 0
        pos_b_i = _bucket(pos_i, -3, 3, 3)
        vol_ratio_i = volumes[i] / vol_ma60[i] if vol_ma60[i] and not np.isnan(volumes[i]) and volumes[i] > 0 else 1.0
        vol_b_i = _bucket(vol_ratio_i, 0.7, 1.3, 1.3)
        ma5_i = np.mean(closes[max(0, i-4):i+1])
        ma5_p_i = np.mean(closes[max(0, i-9):i-4]) if i >= 10 else ma5_i
        mom_b_i = _bucket((ma5_i - ma5_p_i) / ma5_p_i * 100 if ma5_p_i else 0, -0.3, 0.3, 0.3)
        dist = abs(pos_b_i - pos_bucket_y) + abs(vol_b_i - vol_bucket_y) + abs(mom_b_i - mom_bucket_y)
        if dist <= 2:
            p_next = df["pattern"].iloc[i + 1]  # 历史上 i 的次日 (对应 "今天" 的角色)
            if p_next in sim_count:
                w = 1.0 / (1.0 + dist * 0.3)
                sim_count[p_next] += w; sim_total += w

    # 计算因子贡献 (跟 predict_next_day_pattern 一模一样的逻辑, 只是查询对象是昨天)
    # 因子1 大数法则 (40%)
    _fc1 = {p: (sim_count.get(p, 0) / sim_total * 0.40) if sim_total >= 5 else 0.0 for p in pattern_keys}
    for p in pattern_keys: scores[p] += _fc1[p]
    factor_contrib = {"①大数法则": _fc1}

    top_sim = max(sim_count, key=sim_count.get) if sim_total >= 5 else None
    if sim_total >= 5:
        reasons.append(f"📊 找了 {int(sim_total)} 个历史相似状态 → 次日「{top_sim[:4]}」最高")
    else:
        reasons.append(f"📊 相似样本不足, 降级用整体分布")

    # 因子2 指数位置 (15%)
    above_ma20 = price_y > ma20[idx_yesterday]
    above_ma60 = price_y > ma60[idx_yesterday]
    _fc2 = {p: 0.0 for p in pattern_keys}
    if ma60[idx_yesterday] and ma20[idx_yesterday]:
        if above_ma20 and above_ma60:
            _fc2["高开高走🟢"] = 0.12; _fc2["平走高🟢"] = 0.03
        elif not above_ma20 and not above_ma60:
            _fc2["低开低走🔴"] = 0.12; _fc2["高开低走🔴"] = 0.03
        elif above_ma20 and not above_ma60:
            _fc2["平走高🟢"] = 0.08; _fc2["低开高走🟢"] = 0.07
        else:
            _fc2["高开低走🔴"] = 0.07; _fc2["平走低🔴"] = 0.08
    for p in pattern_keys: scores[p] += _fc2[p]
    factor_contrib["②指数位置"] = _fc2

    # 因子3 量能 (15%)
    _fc3 = {p: 0.0 for p in pattern_keys}
    if vol_ratio_y > 0:
        if vol_ratio_y > 1.5:
            if ret_y >= 0: _fc3["高开高走🟢"] = 0.10; _fc3["高开低走🔴"] = 0.05
            else: _fc3["低开高走🟢"] = 0.10; _fc3["平走高🟢"] = 0.05
        elif vol_ratio_y < 0.6:
            _fc3["低开高走🟢"] = 0.08; _fc3["平走高🟢"] = 0.07
    for p in pattern_keys: scores[p] += _fc3[p]
    factor_contrib["③量能"] = _fc3

    # 因子4 动量 (10%)
    _fc4 = {p: 0.0 for p in pattern_keys}
    mom_pct_y = (ma5_now_y - ma5_prev_y) / ma5_prev_y * 100 if ma5_prev_y else 0
    if mom_pct_y > 0.5:
        _fc4["高开高走🟢"] = 0.07; _fc4["平走高🟢"] = 0.03
    elif mom_pct_y < -0.5:
        _fc4["低开低走🔴"] = 0.07; _fc4["高开低走🔴"] = 0.03
    for p in pattern_keys: scores[p] += _fc4[p]
    factor_contrib["④动量"] = _fc4

    # 归一化
    total = sum(scores.values())
    probs = {p: scores[p] / total if total > 0 else 1/6 for p in pattern_keys}
    sorted_p = sorted(probs.items(), key=lambda x: -x[1])
    best = sorted_p[0][0]
    top3 = [p for p, _ in sorted_p[:3]]

    # 判定
    hit = (best == actual_pattern)
    top3_hit = (actual_pattern in top3)
    top1_prob = sorted_p[0][1]
    top3_sum = sum(probs.get(p, 0) for p in top3)
    actual_prob = probs.get(actual_pattern, 0)

    # 回测胜率: 相似样本的条件概率分布中 "实际形态" 出现的频率
    # 这就是模型的"理论胜率" — 历史上同样状态下, 发生这种形态的频率
    historical_hit_rate = (sim_count.get(actual_pattern, 0) / sim_total * 100) if sim_total >= 5 else None

    return {
        "ok": True,
        # 推断
        "predicted_best": best,
        "predicted_probs": sorted_p,
        "factor_contrib": factor_contrib,
        "confidence": "高" if top1_prob >= 0.30 else ("中" if top1_prob >= 0.22 else "低"),
        # 实际
        "actual_pattern": actual_pattern,
        "actual_date": str(df["date"].iloc[idx_today])[:10] if "date" in df.columns else "今天",
        "today_ret_pct": ret_today,
        "yesterday_state": {
            "date": str(df["date"].iloc[idx_yesterday])[:10] if "date" in df.columns else "昨天",
            "price": price_y, "ret_pct": ret_y,
            "ma20": ma20[idx_yesterday], "ma60": ma60[idx_yesterday],
            "pos_bucket": ["低位", "中位", "高位"][pos_bucket_y + 1],
            "vol_ratio": vol_ratio_y,
            "vol_bucket": ["缩量", "平量", "放量"][vol_bucket_y + 1],
            "mom_bucket": ["向下", "平", "向上"][mom_bucket_y + 1],
        },
        # 判定
        "hit_top1": hit,
        "hit_top3": top3_hit,
        "top3_list": top3,
        "actual_prob": actual_prob,
        "top1_prob": top1_prob,
        "top3_prob_sum": top3_sum,
        "historical_hit_rate": historical_hit_rate,
        "reasons": reasons,
        "sim_count": int(sim_total),
    }


# ═══════════════════════════════════════════════════════════════
# 🌍 外围大涨 → 当日A股走势统计
#   隔夜美股大涨 / 早上日经高开 → A股当日涨跌、盘中最高点及出现时段
# ═══════════════════════════════════════════════════════════════
_OVERSEAS_CACHE = {}          # (kind, symbol) → (df, ts)
_OVERSEAS_TTL = 1800          # 30 分钟

# 60分钟K线 → 最高点所属时段
_OS_TIME_LABEL = {
    "10:30": "10:30前", "11:30": "10:30-11:30",
    "14:00": "13:00-14:00", "15:00": "14:00后",
}


def _fetch_us_index_daily(symbol=".IXIC"):
    """美股指数日线 (新浪, 20年+)。symbol: .IXIC 纳指 / .DJI 道指 / .INX 标普500"""
    import pandas as _pd
    key = ("us", symbol)
    now = _time.time()
    if key in _OVERSEAS_CACHE and now - _OVERSEAS_CACHE[key][1] < _OVERSEAS_TTL:
        return _OVERSEAS_CACHE[key][0].copy()
    try:
        import akshare as ak
        df = ak.index_us_stock_sina(symbol=symbol)
        df = df[["date", "open", "high", "low", "close"]].copy()
        df["date"] = _pd.to_datetime(df["date"])
        for c in ["open", "high", "low", "close"]:
            df[c] = _pd.to_numeric(df[c], errors="coerce")
        df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
        df["pct"] = df["close"].pct_change() * 100
    except Exception as e:
        print(f"[外围大涨] 美股 {symbol} 获取失败: {e}", flush=True)
        return None
    _OVERSEAS_CACHE[key] = (df, now)
    return df.copy()


def _fetch_nikkei_daily():
    """日经225期货日线 (新浪 GlobalFutures) — 含开盘价, 可算东京早盘高开幅度"""
    import pandas as _pd
    key = ("nk",)
    now = _time.time()
    if key in _OVERSEAS_CACHE and now - _OVERSEAS_CACHE[key][1] < _OVERSEAS_TTL:
        return _OVERSEAS_CACHE[key][0].copy()
    try:
        import requests as _rq
        import json as _json
        url = ("https://stock2.finance.sina.com.cn/futures/api/jsonp.php/"
               "var%20_NK=/GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=NK")
        resp = _rq.get(url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn"})
        m = re.search(r"=\((.*)\);", resp.text, re.S)
        if not m or m.group(1).strip() in ("", "null"):
            return None
        rows = _json.loads(m.group(1))
        df = _pd.DataFrame(rows)[["date", "open", "high", "low", "close"]].copy()
        df["date"] = _pd.to_datetime(df["date"])
        for c in ["open", "high", "low", "close"]:
            df[c] = _pd.to_numeric(df[c], errors="coerce")
        df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
        df["gap"] = (df["open"] - df["close"].shift(1)) / df["close"].shift(1) * 100
        df["pct"] = df["close"].pct_change() * 100
        # 数据清洗：① open 不在 [low, high] 内 → 开盘价不可信（新浪偶发脏数据，
        # 会把「开盘跳空」算成几个点的假高开）；② 丢弃周末 bar（期货周末无交易）
        bad = (df["open"] < df["low"]) | (df["open"] > df["high"])
        df.loc[bad, "gap"] = float("nan")
        df = df[df["date"].dt.weekday < 5].reset_index(drop=True)
    except Exception as e:
        print(f"[外围大涨] 日经获取失败: {e}", flush=True)
        return None
    _OVERSEAS_CACHE[key] = (df, now)
    return df.copy()


def _time_bucket(t):
    """把 15 分钟时间点(如 10:15) 归入时段；已是时段标签则原样返回"""
    if not t:
        return t
    if t in _OS_TIME_LABEL:
        return _OS_TIME_LABEL[t]
    try:
        hh, mm = t.split(":")[:2]
        mins = int(hh) * 60 + int(mm)
    except Exception:
        return t
    if mins <= 630:      # ≤10:30
        return "10:30前"
    if mins <= 690:      # ≤11:30
        return "10:30-11:30"
    if mins <= 840:      # ≤14:00
        return "13:00-14:00"
    return "14:00后"


def _intraday_extremes_map(code, kind):
    """盘中最高/最低点 → {日期: {"hi","hi_t","lo","lo_t","precise"}}

    15分钟K线(约64个交易日)可给出精确时间点(如 10:15)；
    更早日期用60分钟K线(约1年)，只能给时段(如 10:30前)。
    """
    out = {}
    for scale, datalen, precise in ((15, 1023, True), (30, 1023, True), (60, 1023, False)):
        try:
            dfm = fetch_minute_data_sina(code, kind, scale, datalen)
        except Exception:
            continue
        if dfm is None or len(dfm) == 0:
            continue
        for d, g in dfm.groupby("date"):
            if d in out or len(g) == 0:
                continue
            gg = g.dropna(subset=["high", "low"])
            if len(gg) == 0:
                continue
            ih, il = gg["high"].idxmax(), gg["low"].idxmin()
            th, tl = str(gg.loc[ih, "time"]), str(gg.loc[il, "time"])
            if not precise:
                th = _OS_TIME_LABEL.get(th, th)
                tl = _OS_TIME_LABEL.get(tl, tl)
            out[d] = {"hi": float(gg.loc[ih, "high"]), "hi_t": th,
                      "lo": float(gg.loc[il, "low"]), "lo_t": tl, "precise": precise}
    return out


def _os_group_stats(rows):
    """对一组事件日做统计"""
    import numpy as _np
    n = len(rows)
    if n == 0:
        return {"n": 0}
    chg = _np.array([r["chg"] for r in rows], dtype=float)
    hi = _np.array([r["high_chg"] for r in rows], dtype=float)
    lo = _np.array([r["low_chg"] for r in rows], dtype=float)
    gap = _np.array([r["gap"] for r in rows], dtype=float)
    retr = hi - chg
    times = Counter(_time_bucket(r.get("time")) for r in rows if r.get("time"))
    low_times = Counter(_time_bucket(r.get("low_time")) for r in rows if r.get("low_time"))
    top_time, top_cnt = (times.most_common(1)[0] if times else ("—", 0))
    low_common, low_cnt = (low_times.most_common(1)[0] if low_times else ("—", 0))
    n_t = sum(times.values())
    n_lt = sum(low_times.values())
    return {
        "n": n,
        "up_prob": float((chg > 0).mean() * 100),
        "avg_chg": float(_np.nanmean(chg)),
        "med_chg": float(_np.nanmedian(chg)),
        "avg_high": float(_np.nanmean(hi)),
        "avg_low": float(_np.nanmean(lo)),
        "avg_gap": float(_np.nanmean(gap)),
        "avg_retrace": float(_np.nanmean(retr)),
        "avg_span": float(_np.nanmean(hi - lo)),
        "gap_up_prob": float((gap > 0).mean() * 100),
        "gap_dn_prob": float((gap < 0).mean() * 100),
        # 高开低走比例: 高开且收盘下跌
        "gap_up_fade": float((((gap > 0) & (chg < 0)).sum()) / n * 100),
        # 低开高走比例: 低开且收盘上涨
        "gap_dn_rally": float((((gap < 0) & (chg > 0)).sum()) / n * 100),
        "time_dist": times,
        "time_n": n_t,
        "top_time": top_time,
        "top_time_share": (top_cnt / n_t * 100) if n_t else 0.0,
        "before_1030": (times.get("10:30前", 0) / n_t * 100) if n_t else 0.0,
        "low_time_dist": low_times,
        "low_time_n": n_lt,
        "low_time": low_common,
        "low_time_share": (low_cnt / n_lt * 100) if n_lt else 0.0,
        "low_before_1030": (low_times.get("10:30前", 0) / n_lt * 100) if n_lt else 0.0,
    }


_OS_SLOTS = ["10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00"]


def _system_operation_advice(inf: dict) -> list[tuple[str, str]]:
    """把走势推断翻译成「操作工」式动作清单：何时减/清/买回/做T。"""
    if not inf:
        return [("暂无推断，无法给出操作建议。", "dim")]

    out: list[tuple[str, str]] = []
    conf = inf.get("conf", 0) or 0
    exp = inf.get("exp_close", 0.0) or 0.0
    hi = inf.get("pred_hi", 0.0) or 0.0
    lo = inf.get("pred_lo", 0.0) or 0.0
    q25 = inf.get("q25", 0.0) or 0.0
    q75 = inf.get("q75", 0.0) or 0.0
    hi_win = inf.get("hi_win", "") or "10:30-11:00"
    lo_win = inf.get("lo_win", "") or "13:30-14:00"
    cur = inf.get("cur_pct")
    done = inf.get("done") or []
    n = len(done)
    now_t = done[-1] if done else "10:00 前"
    pctile = inf.get("pctile", 50) or 50
    cur_hi = inf.get("cur_hi", 0.0) or 0.0
    stop_line = min(lo, -0.3)

    out.append(("🎯 操作建议（按表执行，不用猜）", "act"))
    if conf < 45:
        out.append((f"⚠️ 匹配度 {conf}% 偏低：只做减仓，不进攻，动作减半", "warn"))

    if n == 0 or cur is None:
        if exp >= 0.3 and q25 >= -0.2:
            out.append((f"【现在 {now_t}】开盘初期：不追高，等 10:00 第一根半小时确认", "k"))
            out.append((f"【卖】{hi_win} 冲高到 {hi:+.2f}% 附近：先卖一半锁利", "hi"))
            out.append((f"【防守】跌破开盘价或 {stop_line:+.2f}%：清仓", "lo"))
            out.append((f"【买回】14:40 仍在 {exp:+.2f}% 上方：可买回 3 成", "k"))
            out.append(("【做T】只做正T（先卖后买），不追涨", "k"))
        elif exp <= -0.3 or q75 <= 0:
            out.append((f"【现在 {now_t}】开盘初期：以卖出为主，不抄底", "k"))
            out.append((f"【卖】反抽到 {max(q75, 0):+.2f}% 附近：清仓或留 1 成", "hi"))
            out.append((f"【防守】跌破 {lo:+.2f}%：无条件清", "lo"))
            out.append(("【买回】尾盘不买，等次日确认", "k"))
            out.append(("【做T】只卖不做T", "warn"))
        else:
            out.append((f"【现在 {now_t}】开盘初期：先观察，不重仓", "k"))
            out.append((f"【卖】冲高 {hi:+.2f}% 减半；跌破 {stop_line:+.2f}% 清", "hi"))
            out.append(("【做T】不做T，等方向明确", "warn"))
        return out

    if cur >= hi - 0.15 and pctile >= 70:
        out.append((f"【现在 {now_t} {cur:+.2f}%】已到预期最高区（{hi:+.2f}%）", "hi"))
        out.append(("【动作】先清一半；个股放量滞涨/冲高乏力 → 直接清仓", "hi"))
        out.append((f"【剩余】跌破 {max(cur_hi - 0.4, 0):+.2f}% 清掉", "lo"))
    elif exp < 0 and cur > 0:
        out.append((f"【现在 {now_t} {cur:+.2f}%】预期收盘 {exp:+.2f}%：冲高是减仓窗口", "warn"))
        out.append(("【动作】卖一半；剩余跌破 0% 全部清掉", "hi"))
    elif cur <= lo + 0.1 and pctile <= 30:
        out.append((f"【现在 {now_t} {cur:+.2f}%】已到预期最低区（{lo:+.2f}%）", "lo"))
        out.append((f"【动作】不恐慌割；等反抽到 {max(q25, 0):+.2f}% 减仓", "k"))
        out.append((f"【防守】跌破 {lo - 0.3:+.2f}% 清仓", "lo"))
    elif exp >= 0.3 and cur < exp - 0.3:
        out.append((f"【现在 {now_t} {cur:+.2f}%】低于预期收盘 {exp:+.2f}%：回踩机会", "k"))
        out.append((f"【买】回踩不破 {max(lo, -0.6):+.2f}% 可买/加", "hi"))
        out.append((f"【卖】{hi_win} 冲高 {hi:+.2f}% 减半", "k"))
    else:
        out.append((f"【现在 {now_t} {cur:+.2f}%】持有，按关键位执行", "k"))
        out.append((f"【卖】{hi_win} 触及 {hi:+.2f}% 减半；"
                    f"{lo_win} 跌破 {lo:+.2f}% 清", "hi"))

    if n >= 5:
        if cur > exp + 0.5:
            out.append((f"【尾盘】冲高到 {cur:+.2f}%，先卖一半，14:50 不破均线留一半", "hi"))
        elif cur < q25:
            out.append((f"【尾盘】弱于四分位下沿 {q25:+.2f}%：减至 2 成，不买", "lo"))
        else:
            out.append((f"【尾盘】14:50 按预期收盘 {exp:+.2f}% 决定：强留弱减", "k"))
    else:
        can_t = exp > 0.2 and cur < hi - 0.3
        out.append((f"【做T】{'可做正T：先卖后买，回踩不破 0% 接回' if can_t else '只卖不做T'}",
                    "k" if can_t else "warn"))

    out.append(("【个股】个股弱于指数、跌破 5 日线 → 优先减；不因指数红盘死扛", "dim"))
    out.append(("【纪律】14:50 前必须执行完，不把减仓拖到明天", "dim"))
    return out


def _infer_path(events, today, g, mode, today_evt=None, k=10):
    """类比法推断当日走势

    未开盘: 直接用历史事件日均值；
    已开盘: 用当日已完成半小时路径做 kNN 相似度匹配，取最相似的 k 个历史日，
    按相似度加权推断当日最高/最低点、收盘区间、出现时段及剩余空间。
    """
    import numpy as _np
    from collections import Counter as _C

    slots = _OS_SLOTS
    today_hh = dict((today or {}).get("hh") or {})
    done = [s for s in slots if s in today_hh]
    cands = [e for e in events
             if e.get("hh") and (not today or e["date"] != today["date"])]
    if not cands:
        return None

    if done:
        def _dist(e):
            d = wsum = 0.0
            for i, s in enumerate(done):
                v = e["hh"].get(s)
                if v is None:
                    continue
                w = 1.0 + i * 0.35          # 越靠近当前的时点权重越大
                d += (v - today_hh[s]) ** 2 * w
                wsum += w
            return (d / wsum) ** 0.5 if wsum else 9.9
        ranked = sorted(cands, key=_dist)[:k]
        dists = [_dist(e) for e in ranked]
    else:
        ranked = cands[-k:]                 # 未开盘: 取最近的 k 个历史日
        dists = [0.0] * len(ranked)

    ws = [1.0 / (1.0 + d) for d in dists]
    wsum = sum(ws) or 1.0

    def _wavg(vals):
        return sum(v * w for v, w in zip(vals, ws)) / wsum

    hi_vals = [e["high_chg"] for e in ranked]
    lo_vals = [e["low_chg"] for e in ranked]
    close_vals = [e["chg"] for e in ranked]
    pred_hi = _wavg(hi_vals)
    pred_lo = _wavg(lo_vals)
    cur_hi = max(today_hh.values()) if today_hh else None
    cur_lo = min(today_hh.values()) if today_hh else None
    cur_pct = today_hh[done[-1]] if done else None
    if cur_hi is not None:
        pred_hi = max(pred_hi, cur_hi)
    if cur_lo is not None:
        pred_lo = min(pred_lo, cur_lo)

    q25, q75 = ((float(_np.percentile(close_vals, 25)),
                 float(_np.percentile(close_vals, 75))) if close_vals else (0.0, 0.0))
    # 时段统计：优先用分钟级精确高/低点；60 分钟K线只能给粗时段，
    # 少量粗数据会把 11:00-11:30 的高点误报成 13:00-14:00
    _prec = [e for e in ranked if e.get("precise")]
    _use = _prec if len(_prec) >= max(3, len(ranked) // 2) else ranked
    _order = ["10:30前", "10:30-11:30", "13:00-14:00", "14:00后"]
    hb, lb = _C(), _C()
    for e, w in zip(ranked, ws):
        th = _time_bucket(e.get("time"))
        tl = _time_bucket(e.get("low_time"))
        if e in _use and th in _order:
            hb[th] += w
        if e in _use and tl in _order:
            lb[tl] += w
    if not hb:
        hb = _C(_time_bucket(e.get("time")) for e in _use if e.get("time"))
    if not lb:
        lb = _C(_time_bucket(e.get("low_time")) for e in _use
                if e.get("low_time"))

    def _pick(cnt):
        if not cnt:
            return "—", 0.0
        tot = sum(cnt.values()) or 1.0
        # 权重相近时取更早的时段，避免同票时随机落到下午
        best = max(cnt, key=lambda k: (round(cnt[k], 6),
                                       -_order.index(k) if k in _order else -9))
        return best, cnt[best] / tot * 100

    hi_win, hi_share = _pick(hb)
    lo_win, lo_share = _pick(lb)
    hi_dist = sorted(((k, round(v / (sum(hb.values()) or 1) * 100))
                      for k, v in hb.items() if k in _order),
                     key=lambda kv: (-kv[1], _order.index(kv[0])))[:3]
    lo_dist = sorted(((k, round(v / (sum(lb.values()) or 1) * 100))
                      for k, v in lb.items() if k in _order),
                     key=lambda kv: (-kv[1], _order.index(kv[0])))[:3]

    if cur_pct is not None:
        remain = _wavg([e["hh"].get("15:00", e["chg"]) - cur_pct for e in ranked])
        span = pred_hi - pred_lo
        pctile = (cur_pct - pred_lo) / span * 100 if span > 0.05 else 50.0
    else:
        remain = _wavg([e["hh"].get("15:00", e["chg"]) for e in ranked])
        pctile = None
    exp_close = (cur_pct + remain) if cur_pct is not None else remain

    disp = float(_np.std(hi_vals)) + float(_np.std(lo_vals))
    conf = 92 - disp * 10
    if not done:
        conf -= 8
    if today_evt is not None and not today_evt.get("hit"):
        conf -= 10
    conf = int(max(30, min(92, conf)))

    def _wd(d):
        try:
            return "一二三四五六日"[_time.strptime(d, "%Y-%m-%d").tm_wday]
        except Exception:
            return ""

    return {
        "date": (today or {}).get("date", ""),
        "n_cand": len(cands),
        "n_analog": len(ranked),
        "done": done,
        "cur_pct": cur_pct,
        "cur_hi": cur_hi,
        "cur_lo": cur_lo,
        "pred_hi": pred_hi,
        "pred_lo": pred_lo,
        "q25": q25, "q75": q75,
        "hi_win": hi_win, "hi_share": hi_share,
        "lo_win": lo_win, "lo_share": lo_share,
        "hi_dist": hi_dist, "lo_dist": lo_dist,
        "remain": remain,
        "exp_close": exp_close,
        "pctile": pctile,
        "conf": conf,
        "analog_dates": [f"{e['date'][5:]}({_wd(e['date'])})"
                         for e in ranked[:5]],
        "analog_rows": [{"date": e["date"], "wd": _wd(e["date"]),
                         "hh": e.get("hh") or {}}
                        for e in ranked[:10]],
        "today_evt": today_evt,
        "hist_hi": g.get("avg_high", 0),
        "hist_lo": g.get("avg_low", 0),
        "mode": mode,
    }


def analyze_overseas_rally(a_code="000001", a_kind="index", days=730,
                           us_th=1.0, jp_th=1.0, us_symbol=".IXIC", mode="up"):
    """核心分析: 外围大涨/大跌日 → A股当日走势

    mode="up"   外围大涨: 美股涨幅≥us_th 或 日经早盘高开≥jp_th
    mode="down" 外围大跌: 美股跌幅≥us_th 或 日经早盘低开≥jp_th

    Returns:
        dict: {"events": [...], "groups": {...}, "baseline": {...},
               "us_name": str, "narrative": [str], "conclusion": [str]}
    """
    import pandas as _pd
    import numpy as _np
    import bisect

    a = fetch_kline(a_code, a_kind, days)
    if a is None or len(a) == 0:
        return {"error": "A股K线获取失败"}
    us = _fetch_us_index_daily(us_symbol)
    if us is None or len(us) == 0:
        return {"error": "美股数据获取失败"}
    nk = _fetch_nikkei_daily()

    a = a.copy()
    a["_d"] = _pd.to_datetime(a["date"]).dt.date
    a = a.dropna(subset=["prev_close"]).reset_index(drop=True)
    a = a[a["prev_close"] > 0]
    a["chg"] = (a["close"] / a["prev_close"] - 1) * 100
    a["high_chg"] = (a["high"] / a["prev_close"] - 1) * 100
    a["low_chg"] = (a["low"] / a["prev_close"] - 1) * 100
    a["gap"] = (a["open"] / a["prev_close"] - 1) * 100

    ex_map = _intraday_extremes_map(a_code, a_kind)

    # 每半小时收盘涨跌幅 (30分钟K线, 近约 128 个交易日), 用于与最高/最低点对照
    hh_map = {}
    df30 = None
    prev_by_date = {}
    try:
        df30 = fetch_minute_data_sina(a_code, a_kind, 30, 1023)
        if df30 is not None and len(df30):
            prev_by_date = {r["_d"]: float(r["prev_close"]) for _, r in a.iterrows()}
            fallback_pc = float(a["close"].iloc[-1]) if len(a) else None
            for d, g in df30.groupby("date"):
                pc = prev_by_date.get(d)
                if not pc:
                    # 当日日线尚未更新时, 用最近一个收盘价作昨收
                    pc = fallback_pc
                    if not pc:
                        continue
                    prev_by_date[d] = pc
                hh_map[d] = {str(t): round((float(c) / pc - 1) * 100, 2)
                             for t, c in zip(g["time"], g["close"])}
    except Exception:
        hh_map = {}

    us_dates = [d.date() for d in us["date"]]
    nk_dates = [d.date() for d in nk["date"]] if nk is not None and len(nk) else []

    events = []
    for _, r in a.iterrows():
        d = r["_d"]
        j = bisect.bisect_left(us_dates, d) - 1      # 昨夜美股 = 最近一个 < 当日 的美股交易日
        if j < 0:
            continue
        u = float(us["pct"].iloc[j]) if not _pd.isna(us["pct"].iloc[j]) else None
        if u is None:
            continue

        nk_gap = nk_pct = float("nan")
        if nk_dates:
            k = bisect.bisect_left(nk_dates, d)
            if k < len(nk_dates) and nk_dates[k] == d:
                nk_gap = float(nk["gap"].iloc[k]); nk_pct = float(nk["pct"].iloc[k])

        if mode == "down":
            us_hit = u <= -us_th
            jp_hit = (not _np.isnan(nk_gap)) and nk_gap <= -jp_th
        else:
            us_hit = u >= us_th
            jp_hit = (not _np.isnan(nk_gap)) and nk_gap >= jp_th
        if not (us_hit or jp_hit):
            continue

        ex = ex_map.get(d) or {}
        events.append({
            "date": d.strftime("%Y-%m-%d"),
            "us": round(u, 2),
            "nk_gap": None if _np.isnan(nk_gap) else round(nk_gap, 2),
            "nk_pct": None if _np.isnan(nk_pct) else round(nk_pct, 2),
            "gap": round(float(r["gap"]), 2),
            "chg": round(float(r["chg"]), 2),
            "high_chg": round(float(r["high_chg"]), 2),
            "low_chg": round(float(r["low_chg"]), 2),
            "retrace": round(float(r["high_chg"] - r["chg"]), 2),
            "time": ex.get("hi_t", ""),
            "low_time": ex.get("lo_t", ""),
            "precise": bool(ex.get("precise")),
            "hh": hh_map.get(d),
            "us_only": us_hit and not jp_hit,
            "jp_only": jp_hit and not us_hit,
            "both": us_hit and jp_hit,
        })

    groups = {
        "all": _os_group_stats(events),
        "both": _os_group_stats([e for e in events if e["both"]]),
        "us_only": _os_group_stats([e for e in events if e["us_only"]]),
        "jp_only": _os_group_stats([e for e in events if e["jp_only"]]),
    }
    baseline = _os_group_stats([{
        "chg": float(r["chg"]), "high_chg": float(r["high_chg"]),
        "low_chg": float(r["low_chg"]), "gap": float(r["gap"]),
        "time": "", "low_time": "",
    } for _, r in a.iterrows()])

    # 当日(最新交易日)已完成的半小时路径
    today = None
    try:
        if df30 is not None and len(df30):
            # 取最后一个「有时点数据」的交易日作为今日：盘中半天（≥2 个
            # 时点）也要用今天；仅当是残 bar（非交易日脏数据）才回退。
            # 今日日线尚未落库时，用日线最后一根收盘价当前收。
            cand, pbd = None, dict(prev_by_date)
            for d_ in sorted(set(df30["date"]), reverse=True)[:4]:
                if len(hh_map.get(d_, {})) < 2:
                    continue
                if d_ not in pbd and pbd:
                    pbd[d_] = pbd[max(pbd)]
                if d_ in pbd:
                    cand = d_
                break
            if cand:
                today = {"date": str(cand), "hh": hh_map.get(cand, {}),
                         "prev_close": pbd[cand]}
    except Exception:
        today = None

    # 当日是否满足外围大涨/大跌条件
    today_evt = None
    if today:
        try:
            import datetime as _dt
            td = _dt.date.fromisoformat(str(today["date"]))
            j = bisect.bisect_left(us_dates, td) - 1
            u = (float(us["pct"].iloc[j])
                 if j >= 0 and not _pd.isna(us["pct"].iloc[j]) else None)
            nkg = None
            if nk_dates:
                k2 = bisect.bisect_left(nk_dates, td)
                if k2 < len(nk_dates) and nk_dates[k2] == td:
                    nkg = float(nk["gap"].iloc[k2])
            hit = ((u is not None and (u <= -us_th if mode == "down" else u >= us_th))
                   or (nkg is not None
                       and (nkg <= -jp_th if mode == "down" else nkg >= jp_th)))
            today_evt = {"us": None if u is None else round(u, 2),
                         "nk_gap": None if nkg is None else round(nkg, 2),
                         "hit": bool(hit)}
        except Exception:
            today_evt = None

    infer = _infer_path(events, today, groups["all"], mode, today_evt)

    # ── 逻辑推测 + 结论 (基于实际算出的数字生成, 非模板套话) ──
    narrative, conclusion = [], []
    g = groups["all"]
    us_name = {".IXIC": "纳指", ".DJI": "道指", ".INX": "标普500"}.get(us_symbol, us_symbol)
    is_down = (mode == "down")
    if is_down:
        cond_txt = f"{us_name}隔夜跌幅≥{us_th}% 或 日经早盘低开≥{jp_th}%"
        outer_word, gap_word = "利空", "低开"
    else:
        cond_txt = f"{us_name}隔夜涨幅≥{us_th}% 或 日经早盘高开≥{jp_th}%"
        outer_word, gap_word = "利好", "高开"

    if g.get("n", 0) == 0:
        narrative.append(f"区间内没有出现「{cond_txt}」的样本。")
    else:
        gap_hit = g["gap_dn_prob"] if is_down else g["gap_up_prob"]
        fade = g["gap_dn_rally"] if is_down else g["gap_up_fade"]
        fade_txt = "低开高走" if is_down else "高开低走"
        narrative.append(
            f"① 「{cond_txt}」共 {g['n']} 天，A股当日上涨概率 {g['up_prob']:.0f}%，"
            f"平均涨跌 {g['avg_chg']:+.2f}%（全样本基准 {baseline['avg_chg']:+.2f}%，"
            f"差 {g['avg_chg']-baseline['avg_chg']:+.2f}pp）。")
        narrative.append(
            f"② 开盘{gap_word}概率 {gap_hit:.0f}%（平均 {g['avg_gap']:+.2f}%），"
            f"其中「{fade_txt}」占 {fade:.0f}% —— 外围{outer_word}"
            f"{'更容易被低位承接' if is_down else '更可能被用来兑现'}，"
            f"{'不宜恐慌割肉' if is_down else '不宜盲目追高'}。")
        narrative.append(
            f"③ 盘中平均最高 {g['avg_high']:+.2f}%、平均最低 {g['avg_low']:+.2f}%，"
            f"日内平均振幅 {g['avg_span']:.2f}pp；收盘距最高点平均回落 {g['avg_retrace']:.2f}pp。")
        if g.get("time_n", 0) >= 5:
            dist = "、".join(f"{k}{v}次" for k, v in g["time_dist"].most_common())
            narrative.append(
                f"④ 最高点出现时段（{g['time_n']}个有效样本）：{dist}；"
                f"10:30 前见高占 {g['before_1030']:.0f}%，最常见于「{g['top_time']}」。")
        if g.get("low_time_n", 0) >= 5:
            ldist = "、".join(f"{k}{v}次" for k, v in g["low_time_dist"].most_common())
            narrative.append(
                f"⑤ 最低点出现时段（{g['low_time_n']}个有效样本）：{ldist}；"
                f"10:30 前见低占 {g['low_before_1030']:.0f}%，最常见于「{g['low_time']}」。")

        if groups["both"].get("n", 0) >= 5:
            b = groups["both"]; uo = groups["us_only"]; jo = groups["jp_only"]
            narrative.append(
                f"⑥ 美股+日经共振（{b['n']}天）平均 {b['avg_chg']:+.2f}%、胜率 {b['up_prob']:.0f}%；"
                f"仅美股（{uo.get('n',0)}天）{uo.get('avg_chg', 0):+.2f}% / {uo.get('up_prob', 0):.0f}%；"
                f"仅日经（{jo.get('n',0)}天）{jo.get('avg_chg', 0):+.2f}% / {jo.get('up_prob', 0):.0f}%。"
                f"共振日{'冲击更明显' if abs(b['avg_chg']) >= max(abs(uo.get('avg_chg', 0)), abs(jo.get('avg_chg', 0))) else '并无明显放大'}。")
        elif groups["us_only"].get("n", 0) >= 5:
            uo = groups["us_only"]
            narrative.append(
                f"⑥ 仅美股{'大跌' if is_down else '大涨'}（日经未跟）{uo['n']}天："
                f"平均 {uo['avg_chg']:+.2f}%、"
                f"{fade_txt} {uo.get('gap_dn_rally' if is_down else 'gap_up_fade', 0):.0f}% —— "
                f"外围单边{'利空对A股杀伤有限' if is_down else '利好对A股拉动有限'}。")

        conclusion.append(f"📌 历史胜率：{g['up_prob']:.0f}%（样本 {g['n']} 天），平均收盘 {g['avg_chg']:+.2f}%。")
        conclusion.append(
            f"📌 日内空间：平均最高 {g['avg_high']:+.2f}%、平均最低 {g['avg_low']:+.2f}%，"
            f"振幅 {g['avg_span']:.2f}pp，收盘回落 {g['avg_retrace']:.2f}pp。")
        if g.get("time_n", 0) >= 5:
            if g["before_1030"] >= 45:
                conclusion.append(
                    f"📌 节奏结论：{g['before_1030']:.0f}% 的样本在 10:30 前就见到日内最高点 → "
                    f"外围{outer_word}日应「早盘冲高减仓/T出」，不宜等下午。")
            elif g["top_time"] == "14:00后":
                conclusion.append(
                    f"📌 节奏结论：最高点多在「14:00后」出现（占 {g['top_time_share']:.0f}%）→ "
                    f"日内多为先抑后扬，可等午后确认再动手。")
            else:
                conclusion.append(
                    f"📌 节奏结论：最高点较分散（10:30前 {g['before_1030']:.0f}%、"
                    f"最常见「{g['top_time']}」{g['top_time_share']:.0f}%）→ 宜分段止盈，不赌单一时点。")
        if g.get("low_time_n", 0) >= 5:
            if g["low_before_1030"] >= 45:
                conclusion.append(
                    f"📌 低点结论：{g['low_before_1030']:.0f}% 的样本在 10:30 前见到日内最低点 → "
                    f"早盘急杀是主要低吸窗口，午后多为修复。")
            elif g["low_time"] == "14:00后":
                conclusion.append(
                    f"📌 低点结论：最低点多在「14:00后」（占 {g['low_time_share']:.0f}%）→ "
                    f"尾盘跳水风险大，低吸不宜过早满仓。")
            else:
                conclusion.append(
                    f"📌 低点结论：最低点较分散（最常见「{g['low_time']}」占 {g['low_time_share']:.0f}%）→ "
                    f"分批承接，勿一次打满。")
        conclusion.append(
            f"⚠️ 以上为历史统计规律，非预测；外围{outer_word}{'≠必跌' if is_down else '≠必涨'}，"
            f"需结合当日量能与消息面确认。")

    return {
        "events": events, "groups": groups, "baseline": baseline,
        "us_name": us_name, "us_th": us_th, "jp_th": jp_th, "mode": mode,
        "today": today, "today_evt": today_evt, "infer": infer,
        "narrative": narrative, "conclusion": conclusion,
    }


def _build_overseas_tab(tab, win, mode="up", get_target=None):
    """🌍 外围大涨/大跌 Tab — 隔夜美股/日经早盘异动 → A股当日走势统计"""
    is_down = mode == "down"
    TITLE = "🌍 外围大跌 → A股当日走势" if is_down else "🌍 外围大涨 → A股当日走势"
    BG_CTRL = "#FFE0B2" if is_down else "#C8E6C9"
    FG_CTRL = "#BF360C" if is_down else "#1B5E20"
    BTN_BG = "#BF360C" if is_down else "#1B5E20"
    BTN_ABG = "#E64A19" if is_down else "#2E7D32"
    BG_BODY = "#FFF3E0" if is_down else "#F1F8E9"
    WORD = "大跌" if is_down else "大涨"

    OSR_TARGETS = [("上证指数", "000001"), ("深证成指", "399001"), ("创业板指", "399006")]
    OSR_PERIODS = {"近1年": 365, "近2年": 730, "近3年": 1095}
    OSR_US = {"纳指 (.IXIC)": ".IXIC", "道指 (.DJI)": ".DJI", "标普500 (.INX)": ".INX"}

    ctrl = tk.Frame(tab, bg=BG_CTRL)
    ctrl.pack(fill=tk.X, padx=6, pady=(6, 4))

    tk.Label(ctrl, text=TITLE, bg=BG_CTRL, fg=FG_CTRL,
             font=("", 10, "bold")).pack(side=tk.LEFT, padx=(6, 12))

    tk.Label(ctrl, text="A股标的:", bg=BG_CTRL).pack(side=tk.LEFT)
    osr_tgt = ttk.Combobox(ctrl, values=[n for n, _ in OSR_TARGETS], width=9,
                           state="readonly")
    osr_tgt.current(0); osr_tgt.pack(side=tk.LEFT, padx=(2, 6))
    osr_follow = tk.BooleanVar(value=True)
    tk.Checkbutton(ctrl, text="跟随当前标的", variable=osr_follow,
                   bg=BG_CTRL, activebackground=BG_CTRL,
                   font=("", 9)).pack(side=tk.LEFT, padx=(0, 8))
    osr_eff = tk.StringVar(value="")
    tk.Label(ctrl, textvariable=osr_eff, bg=BG_CTRL, fg=FG_CTRL,
             font=("", 9, "bold")).pack(side=tk.LEFT, padx=(0, 8))

    tk.Label(ctrl, text="隔夜美股:", bg=BG_CTRL).pack(side=tk.LEFT)
    osr_us = ttk.Combobox(ctrl, values=list(OSR_US), width=12, state="readonly")
    osr_us.current(0); osr_us.pack(side=tk.LEFT, padx=(2, 10))

    tk.Label(ctrl, text="区间:", bg=BG_CTRL).pack(side=tk.LEFT)
    osr_per = ttk.Combobox(ctrl, values=list(OSR_PERIODS), width=6, state="readonly")
    osr_per.current(1); osr_per.pack(side=tk.LEFT, padx=(2, 10))

    tk.Label(ctrl, text="美股阈值:", bg=BG_CTRL).pack(side=tk.LEFT)
    osr_uth = ttk.Combobox(ctrl, values=["0.8", "1.0", "1.5", "2.0"], width=5,
                           state="readonly")
    osr_uth.current(1); osr_uth.pack(side=tk.LEFT, padx=(2, 2))
    tk.Label(ctrl, text="%", bg=BG_CTRL).pack(side=tk.LEFT)

    tk.Label(ctrl, text=" 日经阈值:", bg=BG_CTRL).pack(side=tk.LEFT)
    osr_jth = ttk.Combobox(ctrl, values=["0.5", "1.0", "1.5", "2.0"], width=5,
                           state="readonly")
    osr_jth.current(1); osr_jth.pack(side=tk.LEFT, padx=(2, 2))
    tk.Label(ctrl, text="%", bg=BG_CTRL).pack(side=tk.LEFT)

    osr_status = tk.StringVar(value="💡 选好参数后点「开始统计」")
    tk.Label(ctrl, textvariable=osr_status, bg=BG_CTRL, fg="#4E342E",
             font=("", 9)).pack(side=tk.RIGHT, padx=8)

    osr_btn = tk.Button(ctrl, text="🔄 开始统计", bg=BTN_BG, fg="white",
                        activebackground=BTN_ABG, font=("", 9, "bold"), cursor="hand2")
    osr_btn.pack(side=tk.RIGHT, padx=4)

    # ── 可滚动正文 ──
    wrap = tk.Frame(tab, bg=BG_BODY)
    wrap.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))
    canvas = tk.Canvas(wrap, bg=BG_BODY, highlightthickness=0)
    vsb = ttk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=vsb.set)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    body = tk.Frame(canvas, bg=BG_BODY)
    body_id = canvas.create_window((0, 0), window=body, anchor="nw")
    body.bind("<Configure>",
              lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",
                lambda e: canvas.itemconfigure(body_id, width=e.width))

    def _bind_wheel(w):
        w.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * e.delta), "units"))
        for c in w.winfo_children():
            _bind_wheel(c)

    def _render(res):
        for w in body.winfo_children():
            w.destroy()
        if res.get("error"):
            tk.Label(body, text=f"❌ {res['error']}", bg=BG_BODY, fg="#C62828",
                     font=("", 11, "bold")).pack(pady=20)
            return

        g = res["groups"]["all"]
        base = res["baseline"]
        us_name = res["us_name"]

        # ── ① 统计卡片 ──
        cards = tk.Frame(body, bg=BG_BODY)
        cards.pack(fill=tk.X, padx=6, pady=(6, 2))
        card_defs = [
            ("样本天数", f"{g.get('n', 0)}", FG_CTRL),
            ("当日上涨概率", f"{g.get('up_prob', 0):.0f}%",
             "#C62828" if g.get("up_prob", 0) >= 50 else "#2E7D32"),
            ("平均收盘", f"{g.get('avg_chg', 0):+.2f}%",
             "#C62828" if g.get("avg_chg", 0) >= 0 else "#2E7D32"),
            ("平均最高", f"{g.get('avg_high', 0):+.2f}%",
             "#C62828" if g.get("avg_high", 0) >= 0 else "#2E7D32"),
            ("平均最低", f"{g.get('avg_low', 0):+.2f}%",
             "#C62828" if g.get("avg_low", 0) >= 0 else "#2E7D32"),
            ("振幅", f"{g.get('avg_span', 0):.2f}pp", "#6D4C41"),
            ("最高点时段", f"{g.get('top_time', '—')}", "#1565C0"),
            ("最低点时段", f"{g.get('low_time', '—')}", "#6A1B9A"),
        ]
        for i, (t, v, col) in enumerate(card_defs):
            c = tk.Frame(cards, bg="white", relief="solid", bd=1)
            c.grid(row=0, column=i, padx=2, pady=2, sticky="nsew")
            cards.grid_columnconfigure(i, weight=1)
            tk.Label(c, text=t, bg="white", fg="#616161", font=("", 8)).pack(pady=(4, 0))
            tk.Label(c, text=v, bg="white", fg=col, font=("", 12, "bold")).pack(pady=(0, 4))

        tk.Label(body, text=f"（对比基准：全样本平均 {base.get('avg_chg', 0):+.2f}%、"
                            f"上涨概率 {base.get('up_prob', 0):.0f}%）",
                 bg=BG_BODY, fg="#757575", font=("", 8)).pack(anchor="w", padx=10)

        # ── ② 事件明细表 ──
        evt_title = tk.Label(body, text=f"📋 事件明细（外围{WORD}日 → A股当日表现）", bg=BG_BODY,
                             fg=FG_CTRL, font=("", 10, "bold"))
        evt_title.pack(anchor="w", padx=8, pady=(8, 2))
        cols = [("date", "日期", 84), ("us", f"{us_name}%", 62),
                ("nk_gap", "日经开盘%", 72), ("gap", "A股高开%", 66),
                ("chg", "A股涨跌%", 66),
                ("high_chg", "盘中最高%", 70), ("time", "最高点时间/时段", 100),
                ("low_chg", "盘中最低%", 70), ("low_time", "最低点时间/时段", 100),
                ("span", "振幅", 56), ("mark", "类型", 60)]
        tv_fr = tk.Frame(body, bg=BG_BODY)
        tv_fr.pack(fill=tk.X, padx=8)
        tv = ttk.Treeview(tv_fr, columns=[c[0] for c in cols], show="headings",
                          height=min(max(len(res["events"]), 3), 14))
        for k, txt, w in cols:
            tv.heading(k, text=txt)
            tv.column(k, width=w, anchor="center")
        tv.tag_configure("up", foreground="#C62828")
        tv.tag_configure("dn", foreground="#2E7D32")
        vsb2 = ttk.Scrollbar(tv_fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb2.set)
        vsb2.pack(side=tk.RIGHT, fill=tk.Y)
        tv.pack(side=tk.LEFT, fill=tk.X, expand=True)
        for e in reversed(res["events"]):
            mark = "共振" if e["both"] else ("仅美股" if e["us_only"] else "仅日经")
            tv.insert("", "end", values=(
                e["date"], f"{e['us']:+.2f}",
                "—" if e["nk_gap"] is None else f"{e['nk_gap']:+.2f}",
                f"{e['gap']:+.2f}", f"{e['chg']:+.2f}",
                f"{e['high_chg']:+.2f}", e["time"] or "—",
                f"{e.get('low_chg', 0):+.2f}", e.get("low_time") or "—",
                f"{e['high_chg'] - e.get('low_chg', 0):.2f}", mark,
            ), tags=("up" if e["chg"] >= 0 else "dn",))

        # ── ②b 半小时收盘涨跌幅（与最高/最低点对照） ──
        hh_events = [e for e in res["events"] if e.get("hh")]
        if hh_events:
            hh_title = tk.Label(body, text=f"⏱️ 每半小时收盘涨跌幅（{len(hh_events)} 天有分时数据，"
                                f"右侧与当日最高/最低点对照）",
                     bg=BG_BODY, fg="#1565C0",
                     font=("", 10, "bold"))
            hh_title.pack(anchor="w", padx=8, pady=(10, 2))
            slots = ["10:00", "10:30", "11:00", "11:30",
                     "13:30", "14:00", "14:30", "15:00"]
            hh_hint = tk.Label(body, text="🔴 靠近当日最高点 → 红色大字 ｜ 🟢 靠近当日最低点 → 绿色大字 ｜ "
                                "灰色小字 = 中间位置 ｜ 右两列为当日最高/最低点 ｜ "
                                "🟡 黄底红字闪烁「不确认卖一半」= 该日有半小时收盘已到当日最高点的 92% 以上",
                     bg=BG_BODY, fg="#78909C", font=("", 8))
            hh_hint.pack(anchor="w", padx=10)

            hh_row = tk.Frame(body, bg=BG_BODY)
            hh_row.pack(fill=tk.X, padx=8)
            # 把「半小时 + 当日走势推断」整体上移到事件明细之前
            try:
                hh_title.pack(before=evt_title)
                hh_hint.pack(before=evt_title)
                hh_row.pack(before=evt_title)
            except Exception:
                pass
            txt_hh = tk.Text(hh_row, height=min(len(hh_events), 60) + 1, wrap="none",
                             bg="white", fg="#37474F", font=("", 10), relief="solid",
                             bd=1, padx=6, pady=4)
            txt_hh.pack(side=tk.LEFT, fill=tk.Y)
            # 制表位: 日期 84px, 8个半小时各 64px, 最高/最低 74px
            stops = [84 + 64 * i for i in range(9)]
            stops += [stops[-1] + 78, stops[-1] + 156, stops[-1] + 330]
            tabs = " ".join(f"{s} {'left' if i == 0 else 'right'}"
                            for i, s in enumerate(stops))
            txt_hh.tag_configure("row", tabs=tabs, font=("", 10), foreground="#37474F")
            txt_hh.tag_configure("hdr", tabs=tabs, font=("", 9, "bold"),
                                 foreground="#455A64")
            txt_hh.tag_configure("hi", foreground="#C62828", font=("", 10, "bold"))
            txt_hh.tag_configure("lo", foreground="#2E7D32", font=("", 10, "bold"))
            _cell_tags = {}

            def _cell_tag(color, size):
                key = (color, size)
                if key not in _cell_tags:
                    name = f"c{len(_cell_tags)}"
                    txt_hh.tag_configure(name, foreground=color,
                                         font=("", size, "bold"))
                    _cell_tags[key] = name
                return _cell_tags[key]

            txt_hh.insert("end", "日期", "hdr")
            for s in slots:
                txt_hh.insert("end", "\t" + s, "hdr")
            txt_hh.insert("end", "\t最高点%\t最低点%\t操作提醒\n", "hdr")
            for e in reversed(hh_events):
                hiv, lov = e["high_chg"], e.get("low_chg", 0)
                span = hiv - lov
                txt_hh.insert("end", e["date"], "row")
                near_high = False      # 该行是否有靠近当日最高点的时点
                for s in slots:
                    v = e["hh"].get(s)
                    if v is None:
                        txt_hh.insert("end", "\t—", "row")
                        continue
                    if span < 0.05:
                        col, size = ("#C62828" if v >= 0 else "#2E7D32"), 11
                        if v >= hiv - 0.02:
                            near_high = True
                    else:
                        p = min(1.0, max(0.0, (v - lov) / span))
                        d = abs(p - 0.5) * 2          # 0=中间, 1=两极
                        if d < 0.18:
                            col, size = "#616161", 9
                        else:
                            col = "#C62828" if p >= 0.5 else "#2E7D32"
                            size = 9 + int(round(d * 9))   # 9~18
                        if p >= 0.92:
                            near_high = True
                    txt_hh.insert("end", f"\t{v:+.2f}", _cell_tag(col, size))
                txt_hh.insert("end", f"\t{hiv:+.2f}", "hi")
                txt_hh.insert("end", f"\t{lov:+.2f}", "lo")
                if near_high:
                    txt_hh.insert("end", "\t⚠ 不确认卖一半", "blink")
                txt_hh.insert("end", "\n", "row")
            txt_hh.tag_configure("blink", foreground="#D32F2F",
                                 background="#FFEB3B",
                                 font=("", 11, "bold"))
            txt_hh.config(state=tk.DISABLED)

            def _blink_hh(i=0):
                """高点提醒闪烁：黄底红字 ↔ 浅黄底深红字"""
                try:
                    txt_hh.tag_configure(
                        "blink",
                        background="#FFEB3B" if i % 2 == 0 else "#FFF9C4",
                        foreground="#D32F2F" if i % 2 == 0 else "#B71C1C")
                    txt_hh.after(600, lambda: _blink_hh(i + 1))
                except Exception:
                    pass

            txt_hh.after(600, _blink_hh)

            # ── 右侧: 当日走势推断 ──
            pnl = tk.Frame(hh_row, bg="#FFFDE7", relief="solid", bd=1)
            pnl.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), anchor="n")

            ph = tk.Frame(pnl, bg="#FFFDE7")
            ph.pack(fill=tk.X, padx=8, pady=(6, 0))
            tk.Label(ph, text="🎯 当日走势推断", bg="#FFFDE7", fg="#00695C",
                     font=("", 16, "bold")).pack(side=tk.LEFT)
            tk.Label(ph, text="  左：外围大涨 ｜ 右：外围大跌",
                     bg="#FFFDE7", fg="#78909C",
                     font=("", 10)).pack(side=tk.LEFT, padx=(4, 0))

            inf_fs = [14]

            def _apply_inf_font(delta):
                inf_fs[0] = max(10, min(24, inf_fs[0] + delta))
                fs = inf_fs[0]
                try:
                    for _pt in (pt_up, pt_dn):
                        _pt.configure(font=("", fs))
                        _pt.tag_configure("t", foreground="#00695C",
                                          font=("", fs + 1, "bold"))
                        _pt.tag_configure("s", foreground="#1565C0",
                                          font=("", fs, "bold"))
                        _pt.tag_configure("hi", foreground="#C62828",
                                          font=("", fs, "bold"))
                        _pt.tag_configure("lo", foreground="#2E7D32",
                                          font=("", fs, "bold"))
                        _pt.tag_configure("warn", foreground="#E65100",
                                          font=("", fs))
                        _pt.tag_configure("dim", foreground="#757575",
                                          font=("", max(9, fs - 1)))
                        _pt.tag_configure("k", foreground="#37474F",
                                          font=("", fs))
                    adv_txt.configure(font=("", max(10, fs - 1)))
                    adv_txt.tag_configure("act", foreground="#B71C1C",
                                          font=("", fs + 1, "bold"))
                    adv_txt.tag_configure("hi", foreground="#C62828",
                                          font=("", max(10, fs - 1), "bold"))
                    adv_txt.tag_configure("lo", foreground="#2E7D32",
                                          font=("", max(10, fs - 1), "bold"))
                    adv_txt.tag_configure("k", foreground="#263238",
                                          font=("", max(10, fs - 1)))
                    adv_txt.tag_configure("warn", foreground="#E65100",
                                          font=("", max(10, fs - 1), "bold"))
                    adv_txt.tag_configure("dim", foreground="#757575",
                                          font=("", max(9, fs - 2)))
                except Exception:
                    pass

            def _open_infer_detail():
                w = tk.Toplevel(pnl)
                w.title("🎯 当日走势推断 — 放大查看")
                w.geometry("980x780")
                w.configure(bg="#FFFDE7")
                try:
                    w.attributes("-topmost", True)
                except Exception:
                    pass
                hd = tk.Frame(w, bg="#00695C")
                hd.pack(fill=tk.X)
                tk.Label(hd, text="🎯 当日走势推断", font=("", 16, "bold"),
                         bg="#00695C", fg="white").pack(side=tk.LEFT, padx=12, pady=8)
                size = [17]

                def _fs(d):
                    size[0] = max(11, min(28, size[0] + d))
                    body.configure(font=("", size[0]))

                tk.Button(hd, text="关闭", font=("", 10, "bold"), bg="#455A64",
                          fg="white", relief=tk.FLAT, padx=12,
                          command=w.destroy).pack(side=tk.RIGHT, padx=8, pady=6)
                tk.Button(hd, text="A+", font=("", 10, "bold"), bg="#37474F",
                          fg="white", relief=tk.FLAT, padx=8,
                          command=lambda: _fs(1)).pack(side=tk.RIGHT, padx=3, pady=6)
                tk.Button(hd, text="A-", font=("", 10, "bold"), bg="#37474F",
                          fg="white", relief=tk.FLAT, padx=8,
                          command=lambda: _fs(-1)).pack(side=tk.RIGHT, padx=3, pady=6)
                body = scrolledtext.ScrolledText(
                    w, wrap="word", bg="#FFFDE7", fg="#263238",
                    font=("", size[0]), relief="flat", padx=14, pady=12)
                body.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
                _lt = pt_up.get("1.0", "end").strip() or "（暂无推断）"
                _dt = pt_dn.get("1.0", "end").strip() or "（暂无推断）"
                _rt = adv_txt.get("1.0", "end").strip()
                body.insert("1.0", "🌍 外围大涨 → A股\n" + _lt)
                body.insert("end", "\n\n" + "━" * 24 + " 🌍 外围大跌 → A股 "
                            + "━" * 24 + "\n\n" + _dt)
                if _rt:
                    body.insert("end", "\n\n" + "━" * 24 + " 🎯 操作建议 "
                                + "━" * 24 + "\n\n")
                    body.insert("end", _rt)
                body.focus_set()

            def _mk_inf_btn(text, bg_, cmd):
                return tk.Button(ph, text=text, font=("", 9, "bold"), bg=bg_,
                                 fg="white", relief=tk.FLAT, padx=6, command=cmd)

            _mk_inf_btn("A-", "#607D8B",
                        lambda: _apply_inf_font(-1)).pack(side=tk.RIGHT, padx=2)
            _mk_inf_btn("A+", "#607D8B",
                        lambda: _apply_inf_font(1)).pack(side=tk.RIGHT, padx=2)
            _mk_inf_btn("🔍 放大", "#00695C",
                        _open_infer_detail).pack(side=tk.RIGHT, padx=2)

            # ── 左右两列：外围大涨 | 外围大跌 ──
            res_up = res if mode == "up" else (res.get("opposite") or {})
            res_dn = res if mode == "down" else (res.get("opposite") or {})

            def _draw_an_table(parent_, title_txt, infer_res):
                rows_ = (infer_res or {}).get("analog_rows") or []
                if not rows_:
                    return
                tk.Label(parent_, text=title_txt, bg="#FFFDE7", fg="#00695C",
                         font=("", 10, "bold")).pack(anchor="w", padx=4,
                                                     pady=(3, 0))
                t_ = tk.Text(parent_, height=min(len(rows_), 5) + 1,
                             wrap="none", bg="white", fg="#37474F",
                             font=("", 9), relief="solid", bd=1,
                             padx=3, pady=1)
                t_.pack(fill=tk.X, padx=4)
                stops_ = [60 + 26 * i for i in range(9)]
                tabs_ = " ".join(
                    f"{s} {'left' if i == 0 else 'right'}"
                    for i, s in enumerate(stops_))
                t_.tag_configure("hdr", tabs=tabs_, font=("", 8, "bold"),
                                 foreground="#455A64")
                t_.tag_configure("row", tabs=tabs_, font=("", 8),
                                 foreground="#37474F")
                t_.tag_configure("up", foreground="#C62828",
                                 font=("", 8, "bold"))
                t_.tag_configure("dn", foreground="#2E7D32",
                                 font=("", 8, "bold"))
                t_.insert("end", "日期", "hdr")
                for s_ in slots:
                    t_.insert("end", "\t" + s_, "hdr")
                t_.insert("end", "\n", "hdr")
                for r_ in rows_[:5]:
                    t_.insert(
                        "end",
                        f"{str(r_.get('date', ''))[5:]}({r_.get('wd', '')})",
                        "row")
                    for s_ in slots:
                        v_ = (r_.get("hh") or {}).get(s_)
                        if v_ is None:
                            t_.insert("end", "\t—", "row")
                        else:
                            t_.insert("end", f"\t{v_:+.2f}",
                                      "up" if v_ >= 0 else "dn")
                    t_.insert("end", "\n")
                t_.config(state=tk.DISABLED)

            pbox = tk.Frame(pnl, bg="#FFFDE7")
            pbox.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 4))
            pbox.grid_columnconfigure(0, weight=1, uniform="c")
            pbox.grid_columnconfigure(1, weight=1, uniform="c")
            pbox.grid_rowconfigure(0, weight=1)

            def _make_col(col_, title_, bg_h_, fg_h_, res_side_):
                f_ = tk.Frame(pbox, bg="#FFFDE7", relief="solid", bd=1)
                f_.grid(row=0, column=col_, sticky="nsew",
                        padx=(0, 2) if col_ == 0 else (2, 0))
                tk.Label(f_, text=title_, bg=bg_h_, fg=fg_h_,
                         font=("", 12, "bold")).pack(fill=tk.X)
                _draw_an_table(f_, "📅 类比日半小时走势（红涨绿跌）",
                               (res_side_ or {}).get("infer"))
                box_ = tk.Frame(f_, bg="#FFFDE7")
                box_.pack(fill=tk.BOTH, expand=True, padx=3, pady=2)
                t_ = tk.Text(box_, height=13, width=24, wrap="word",
                             bg="#FFFDE7", relief="flat", font=("", 12),
                             padx=3, pady=2, highlightthickness=0, bd=0)
                sb_ = ttk.Scrollbar(box_, orient="vertical", command=t_.yview)
                t_.configure(yscrollcommand=sb_.set)
                t_.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                sb_.pack(side=tk.RIGHT, fill=tk.Y)
                for tag_, kw_ in (
                        ("t", dict(foreground="#00695C",
                                   font=("", 13, "bold"))),
                        ("s", dict(foreground="#1565C0",
                                   font=("", 12, "bold"))),
                        ("hi", dict(foreground="#C62828",
                                    font=("", 12, "bold"))),
                        ("lo", dict(foreground="#2E7D32",
                                    font=("", 12, "bold"))),
                        ("warn", dict(foreground="#E65100", font=("", 12))),
                        ("dim", dict(foreground="#757575", font=("", 11))),
                        ("k", dict(foreground="#37474F", font=("", 12)))):
                    t_.tag_configure(tag_, **kw_)
                return t_

            pt_up = _make_col(0, "🌍 外围大涨 → A股",
                              "#C8E6C9", "#1B5E20", res_up)
            pt_dn = _make_col(1, "🌍 外围大跌 → A股",
                              "#FFE0B2", "#BF360C", res_dn)

            # ── 操作建议（当前情景）──
            adv_box = tk.Frame(pnl, bg="#FFFDE7")
            adv_box.pack(fill=tk.X, padx=6, pady=(0, 6))
            tk.Label(adv_box, text=f"🎯 操作建议（当前：外围{WORD}）",
                     bg="#FFFDE7", fg="#B71C1C",
                     font=("", 11, "bold")).pack(anchor="w")
            adv_txt = tk.Text(adv_box, height=7, wrap="word", bg="#FFFDE7",
                              relief="flat", font=("", 12), padx=4, pady=2,
                              highlightthickness=0, bd=0)
            adv_txt.pack(fill=tk.X)
            adv_txt.tag_configure("act", foreground="#B71C1C",
                                  font=("", 13, "bold"))
            adv_txt.tag_configure("hi", foreground="#C62828",
                                  font=("", 12, "bold"))
            adv_txt.tag_configure("lo", foreground="#2E7D32",
                                  font=("", 12, "bold"))
            adv_txt.tag_configure("k", foreground="#263238", font=("", 12))
            adv_txt.tag_configure("warn", foreground="#E65100",
                                  font=("", 12, "bold"))
            adv_txt.tag_configure("dim", foreground="#757575", font=("", 11))
            adv_txt.insert("1.0", "⏳ 等待推断...", "dim")
            adv_txt.config(state=tk.DISABLED)
            for _w in (pt_up, pt_dn, adv_txt):
                _w.bind("<Double-Button-1>", lambda _e: _open_infer_detail())

            def _fill_infer(w_, inf_, word_):
                w_.config(state=tk.NORMAL)
                w_.delete("1.0", "end")

                def _w(t, tag="k"):
                    w_.insert("end", t + "\n", tag)

                if not inf_:
                    _w("历史分时样本不足，暂无推断。", "dim")
                else:
                    _w(f"📅 {inf_['date']}  已完成 "
                       f"{len(inf_['done'])}/8 个半小时", "dim")
                    _w(f"样本：{inf_['n_cand']} 个历史{word_}日 → 类比 "
                       f"{inf_['n_analog']} 个", "dim")
                    if inf_["analog_dates"]:
                        _w("类比日：" + "、".join(
                            d[5:] for d in inf_["analog_dates"]), "dim")
                    _w("")
                    _w("—— 区间预测 ——", "s")
                    _w(f"预期最高 {inf_['pred_hi']:+.2f}%"
                       f"（均值 {inf_['hist_hi']:+.2f}%）", "hi")
                    _w(f"预期最低 {inf_['pred_lo']:+.2f}%"
                       f"（均值 {inf_['hist_lo']:+.2f}%）", "lo")
                    _ec = inf_["exp_close"]
                    if abs(_ec) < 0.005:
                        _ec = 0.0
                    _w(f"预期收盘 {_ec:+.2f}%"
                       f"（{inf_['q25']:+.2f}% ~ {inf_['q75']:+.2f}%）")
                    _w("")
                    _w("—— 时点预测 ——", "s")
                    _w(f"最高点 {inf_['hi_win']}"
                       f"（{inf_['hi_share']:.0f}%）", "hi")
                    _w("高点分布 " + " / ".join(
                        f"{b} {p}%" for b, p in inf_.get("hi_dist") or []),
                       "dim")
                    _w(f"最低点 {inf_['lo_win']}"
                       f"（{inf_['lo_share']:.0f}%）", "lo")
                    if inf_["cur_pct"] is not None:
                        _w("")
                        _w("—— 当前进度 ——", "s")
                        _w(f"当前 {inf_['cur_pct']:+.2f}%｜高 "
                           f"{inf_['cur_hi']:+.2f}% / 低 "
                           f"{inf_['cur_lo']:+.2f}%")
                        _w(f"剩余上行 "
                           f"{inf_['pred_hi']-inf_['cur_hi']:+.2f}% / 下行 "
                           f"{inf_['pred_lo']-inf_['cur_lo']:+.2f}%")
                        _w(f"区间分位 {inf_['pctile']:.0f}%")
                    else:
                        _w("")
                        _w("⏳ 尚未开盘，按历史均值推断", "warn")
                    _w("")
                    _w(f"形态匹配度 {inf_['conf']}%", "t")
                    _te = inf_.get("today_evt")
                    if _te:
                        _jg = ("—" if _te.get("nk_gap") is None
                               else f"{_te.get('nk_gap')}%")
                        _us = ("—" if _te.get("us") is None
                               else f"{_te.get('us')}%")
                        if _te.get("hit"):
                            _w(f"✅ 今日触发：美 {_us} / 日经开 {_jg}", "k")
                        else:
                            _w(f"⚠️ 今日未满足{word_}条件（美 {_us} / "
                               f"日经开 {_jg}）", "warn")
                    else:
                        _w("⚠️ 未取到今日外围数据", "warn")
                w_.config(state=tk.DISABLED)

            _fill_infer(pt_up, (res_up or {}).get("infer"), "大涨")
            _fill_infer(pt_dn, (res_dn or {}).get("infer"), "大跌")

            adv_txt.config(state=tk.NORMAL)
            adv_txt.delete("1.0", "end")
            if res.get("infer"):
                for _a, _tag in _system_operation_advice(res["infer"]):
                    adv_txt.insert("end", _a + "\n", _tag)
            else:
                adv_txt.insert("1.0", "暂无推断，无法给出操作建议。", "dim")
            adv_txt.config(state=tk.DISABLED)

        # ── ③ 逻辑推测 ──
        tk.Label(body, text="🧠 逻辑推测", bg=BG_BODY, fg=FG_CTRL,
                 font=("", 10, "bold")).pack(anchor="w", padx=8, pady=(10, 2))
        txt1 = tk.Text(body, height=10, wrap=tk.WORD, bg="white", fg="#263238",
                       font=("", 9), relief="solid", bd=1, padx=8, pady=6)
        txt1.pack(fill=tk.X, padx=8)
        txt1.insert("1.0", "\n".join(res["narrative"]) or "（无数据）")
        txt1.config(state=tk.DISABLED)

        # ── ④ 结论 ──
        tk.Label(body, text="✅ 结果与操作含义", bg=BG_BODY, fg=FG_CTRL,
                 font=("", 10, "bold")).pack(anchor="w", padx=8, pady=(10, 2))
        txt2 = tk.Text(body, height=8, wrap=tk.WORD, bg="#FFFDE7", fg="#33691E",
                       font=("", 9), relief="solid", bd=1, padx=8, pady=6)
        txt2.pack(fill=tk.X, padx=8, pady=(0, 10))
        txt2.insert("1.0", "\n".join(res["conclusion"]) or "（无数据）")
        txt2.config(state=tk.DISABLED)

        _bind_wheel(body)
        canvas.yview_moveto(0)

    def _run():
        # 已在统计中则直接跳过，避免 Tab 反复点击时重复拉取
        if str(osr_btn.cget("state")) == "disabled":
            return
        osr_btn.config(state=tk.DISABLED)
        osr_status.set("⏳ 拉取美股/日经/A股数据中...")
        a_name = osr_tgt.get()
        a_code = dict(OSR_TARGETS)[a_name]
        a_kind = "index"
        if osr_follow.get() and get_target is not None:
            try:
                tgt = get_target()
                if tgt and tgt[1]:
                    a_name, a_code, a_kind, _need = tgt
                    a_kind = a_kind or "stock"
            except Exception:
                traceback.print_exc()
        osr_eff.set(f"分析：{a_name}({a_code})")
        params = dict(
            a_code=a_code, a_kind=a_kind,
            days=OSR_PERIODS[osr_per.get()],
            us_th=float(osr_uth.get()), jp_th=float(osr_jth.get()),
            us_symbol=OSR_US[osr_us.get()], mode=mode,
        )

        def _work():
            try:
                res = analyze_overseas_rally(**params)
            except Exception as exc:
                import traceback
                traceback.print_exc()
                res = {"error": f"统计异常: {exc}"}

            # 同时计算相反情景，供「当日走势推断」对照查看
            if not res.get("error"):
                try:
                    p2 = dict(params)
                    p2["mode"] = "down" if mode == "up" else "up"
                    res["opposite"] = analyze_overseas_rally(**p2)
                except Exception:
                    traceback.print_exc()
                    res["opposite"] = None

            def _done():
                _render(res)
                if res.get("error"):
                    osr_status.set(f"❌ {res['error']}")
                else:
                    osr_status.set(f"✅ 完成：{res['groups']['all'].get('n', 0)} 个样本")
                osr_btn.config(state=tk.NORMAL)
            try:
                win.after(0, _done)
            except Exception:
                pass

        threading.Thread(target=_work, daemon=True).start()

    osr_btn.config(command=_run)

    # ── ⏰ 每 3 分钟自动刷新（仅当前可见的外围 Tab，右下推断同步更新） ──
    _ov_auto = [None]

    def _schedule_ov_auto():
        try:
            if _ov_auto[0]:
                win.after_cancel(_ov_auto[0])
        except Exception:
            pass
        try:
            if win.winfo_exists():
                _ov_auto[0] = win.after(AUTO_REFRESH_MS, _ov_auto_tick)
        except Exception:
            pass

    def _ov_auto_tick():
        _ov_auto[0] = None
        try:
            if not win.winfo_exists():
                return
            if not tab.winfo_ismapped():
                _schedule_ov_auto()
                return
            if osr_btn.cget("state") != "disabled":
                print(f"[📊index_pattern] ⏰ 外围{WORD}Tab 3分钟自动刷新...",
                      flush=True)
                _run()
        except Exception:
            pass
        _schedule_ov_auto()

    _schedule_ov_auto()

    def _init_eff():
        try:
            if get_target is not None:
                t = get_target()
                if t and t[1]:
                    osr_eff.set(f"分析：{t[0]}({t[1]})")
        except Exception:
            pass
    try:
        tab.after(800, _init_eff)
    except Exception:
        pass

    tk.Label(body, text=f"点击右上角「🔄 开始统计」，统计历史上外围{WORD}后 A股当日走势、"
                        f"盘中最高点/最低点及各自出现的时间点。",
             bg=BG_BODY, fg="#6D4C41", font=("", 10)).pack(pady=40)

    # 供外部（Tab 切换）触发立即统计
    return _run


def _build_overseas_rally_tab(tab, win):
    """🌍 外围大涨 Tab"""
    _build_overseas_tab(tab, win, mode="up")


def show_index_pattern_analyzer(parent, app=None, parent_frame=None,
                                default_code=None, default_name=None):
    """📈 指数日走势形态统计 — 独立弹窗 或 嵌入 parent_frame
    
    Args:
        default_code: 从 K 线图弹窗传入的股票代码, 自动选中
        default_name: 从 K 线图弹窗传入的股票名称
    """
    import threading
    import queue as _queue
    from datetime import datetime as _DT

    if parent_frame is not None:
        win = parent_frame
        win.configure(bg="#F8FAFC")
    else:
        win = tk.Toplevel(parent)
        win.title("📈 指数日走势形态统计 — 做 T 指南")
        _sw, _sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{min(1180, max(1000, int(_sw * 0.86)))}x"
                     f"{min(920, max(780, int(_sh * 0.88)))}")
        win.minsize(980, 700)
        win.configure(bg="#F8FAFC")
        win.transient(parent)
        try:
            from ui.emotion_climate import attach_dialog
            attach_dialog(win, "指数日走势")
        except Exception:
            pass

    # ── 顶栏: 选择标的 + 时间窗口 + 阈值 ──
    top = tk.Frame(win, bg="#1565C0", height=56)
    top.pack(fill=tk.X)
    tk.Label(top, text="📈 指数日走势形态统计",
             font=("", 13, "bold"), bg="#1565C0", fg="white").pack(side=tk.LEFT, padx=14, pady=14)

    # 标的选择
    ctrl = tk.Frame(win, bg="#E3F2FD")
    ctrl.pack(fill=tk.X, padx=6, pady=6)

    tk.Label(ctrl, text="标的:", bg="#E3F2FD").pack(side=tk.LEFT, padx=(10, 2))

    # ── 收集所有下拉项 ──
    all_items = []
    # 1) 预设指数
    for n, c, _ in INDEX_PRESETS:
        all_items.append(f"🗂 指数 · {n} ({c})")
    # 2) 预设 ETF
    for n, c, _ in ETF_PRESETS:
        all_items.append(f"🗂 ETF · {n} ({c})")
    # 3) 热门个股 (硬编码, 保证有得选)
    for n, c in HOT_STOCKS:
        all_items.append(f"🔥 个股 · {n} ({c})")

    # 4) 从 app 注入持仓/龙头/资讯股 (有数据才加)
    if app is not None:
        group_map = [
            ("💼 持仓", "holding_stocks"),
            ("🐉 龙头", "holding_stocks_2"),
            ("📰 资讯", "holding_stocks_3"),
        ]
        for group_label, attr in group_map:
            stocks = getattr(app, attr, None)
            if not stocks:
                continue
            count = 0
            for item in stocks:
                if item is None:
                    continue
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    s_name, s_code = str(item[0]).strip(), str(item[1]).strip()
                    if s_code and s_name and s_code.isdigit() and len(s_code) == 6:
                        all_items.append(f"{group_label} · {s_name} ({s_code})")
                        count += 1
            if count > 0:
                pass  # 这个组有数据了就保留
            else:
                # 整个组都是 None, 不加 "💼 持仓 · ..." 这些
                pass

    # 🆕 默认选中: 如果 K 线图弹窗传了 default_code, 优先匹配
    default_item = None
    if default_code and str(default_code).strip():
        default_code = str(default_code).strip()
        default_name = str(default_name or "").strip()
        # 1. 在现有 all_items 里找
        for item in all_items:
            if f"({default_code})" in item:
                default_item = item
                break
        # 2. 找不到就加一条 "🆕 当前K线" 到最前面
        if default_item is None and len(default_code) == 6 and default_code.isdigit():
            label_name = default_name or default_code
            default_item = f"🆕 当前K线 · {label_name} ({default_code})"
            all_items.insert(0, default_item)
            # 自动识别类型
            if default_code.startswith(("51", "56", "58")):
                type_var_default = "ETF"
            elif default_code.startswith(("00", "30", "60", "83", "87")):
                type_var_default = "个股"
            else:
                type_var_default = "自动"
    
    combo_var = tk.StringVar(value=default_item or all_items[0])
    cb = ttk.Combobox(ctrl, textvariable=combo_var, values=all_items,
                      width=34)  # 可编辑
    cb.pack(side=tk.LEFT, padx=4)

    # 标的类型 (自定义时需要)
    if default_item is not None and locals().get("type_var_default"):
        type_var = tk.StringVar(value=type_var_default)
    else:
        type_var = tk.StringVar(value="自动")
    ttk.Combobox(ctrl, textvariable=type_var,
                 values=["自动", "指数", "ETF", "个股"],
                 width=6, state="readonly").pack(side=tk.LEFT, padx=(4, 0))

    # 时间窗口
    tk.Label(ctrl, text="窗口:", bg="#E3F2FD").pack(side=tk.LEFT, padx=(14, 2))
    win_var = tk.StringVar(value="60天")
    win_cb = ttk.Combobox(ctrl, textvariable=win_var,
                          values=["5天", "10天", "20天", "30天", "60天", "120天"],
                          width=8, state="readonly")
    win_cb.pack(side=tk.LEFT, padx=4)

    # 高开阈值
    tk.Label(ctrl, text="高开阈值:", bg="#E3F2FD").pack(side=tk.LEFT, padx=(14, 2))
    gap_var = tk.StringVar(value="0.3")
    gap_cb = ttk.Combobox(ctrl, textvariable=gap_var,
                          values=["0.1", "0.2", "0.3", "0.5", "1.0"],
                          width=5, state="readonly")
    gap_cb.pack(side=tk.LEFT, padx=4)
    tk.Label(ctrl, text="%", bg="#E3F2FD").pack(side=tk.LEFT)

    # 🔧 拆成两行, 按钮独立一行不挤!
    # 第一行已由上面的 combo/type_var/window/gap 组成 (LEFT pack)
    
    # 第二行: 状态 + 进度条 + 按钮
    row2 = tk.Frame(ctrl, bg="#E3F2FD")
    row2.pack(fill=tk.X, pady=(2, 0))

    status_var = tk.StringVar(value="⏳ 就绪 — 选好标的点▶开始统计")
    tk.Label(row2, textvariable=status_var, bg="#E3F2FD", fg="#1565C0").pack(side=tk.LEFT, padx=4)

    prog_var = tk.DoubleVar(value=0)
    prog_bar = ttk.Progressbar(row2, variable=prog_var, maximum=100, length=140, mode="determinate")
    prog_bar.pack(side=tk.RIGHT, padx=(4, 6))

    analyze_btn = ttk.Button(row2, text="▶ 开始统计", width=12)
    analyze_btn.pack(side=tk.RIGHT, padx=6)

    miracle_btn = tk.Button(row2, text="🦅 奇迹日", width=8,
                            bg="#FFFFFF", fg="#E65100", activebackground="#FFF3E0",
                            highlightbackground="#FB8C00", highlightthickness=2,
                            font=("", 10, "bold"), cursor="hand2")
    miracle_btn.pack(side=tk.RIGHT, padx=4)

    rebound_btn = tk.Button(row2, text="🎯 反弹信号", width=12,
                            bg="#FFFFFF", fg="#2E7D32", activebackground="#E8F5E9",
                            highlightbackground="#4CAF50", highlightthickness=2,
                            font=("", 10, "bold"), cursor="hand2")
    rebound_btn.pack(side=tk.RIGHT, padx=4)

    predict_btn = tk.Button(row2, text="🔮 明日推断", width=12,
                            bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
                            highlightbackground="#7B1FA2", highlightthickness=2,
                            font=("", 10, "bold"), cursor="hand2")
    predict_btn.pack(side=tk.RIGHT, padx=4)

    review_btn = tk.Button(row2, text="🔙 今日回看", width=10,
                           bg="#FFFFFF", fg="black", activebackground="#FFF3E0",
                           highlightbackground="#FB8C00", highlightthickness=2,
                           font=("", 10, "bold"), cursor="hand2")
    review_btn.pack(side=tk.RIGHT, padx=4)

    # 🎡 指数走势方向盘（参照仓位方向盘：驾驶舱 + 类比日分时图 + 历史回溯）
    wheel_btn = tk.Button(row2, text="🎡 指数走势方向盘", width=16,
                          bg="#FFFFFF", fg="#0D47A1", activebackground="#E3F2FD",
                          highlightbackground="#1E88E5", highlightthickness=2,
                          font=("", 10, "bold"), cursor="hand2")
    wheel_btn.pack(side=tk.RIGHT, padx=4)

    # ── Notebook: 统计图 + 建议 + 每日明细 ──
    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

    # Tab 1: 统计卡片 + 建议
    tab1 = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab1, text="📊 统计与建议")

    # Tab 2: 每日明细表格
    tab2 = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab2, text="📅 每日明细")

    # 🆕 Tab 3: 📐 K线 (日K + 附图指标 + 指数/ETF 乖离/6060广度)
    tab_kline = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab_kline, text="📐 K线")
    try:
        from ui.kline_tab import KlineTab
    except Exception:
        from src.ui.kline_tab import KlineTab
    kline_tab = KlineTab(tab_kline, win, app)

    # 🆕 Tab 4: ⏱️ 分时 (价格/均价线/量/资金/指数对比 + 做T建议)
    tab_intra = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab_intra, text="⏱️ 分时")
    try:
        from ui.intraday_tab import IntradayTab
    except Exception:
        from src.ui.intraday_tab import IntradayTab
    intraday_tab = IntradayTab(tab_intra, win, app)

    # 🆕 Tab: 🧮 量化 (多因子评分 + 大盘联动 + 因子解释)
    tab_quant = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab_quant, text="🧮 量化")
    try:
        from ui.quant_tab import QuantTab
    except Exception:
        from src.ui.quant_tab import QuantTab
    quant_tab = QuantTab(tab_quant, win, app)

    # 🆕 Tab: 🎠 走马灯 (多标的半小时走势 + 相关性分组)
    tab_car = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab_car, text="🎠 走马灯")
    try:
        from ui.carousel_tab import CarouselTab
    except Exception:
        from src.ui.carousel_tab import CarouselTab
    carousel_tab = CarouselTab(tab_car, win, app)
    try:
        kline_tab.open_quant_cb = lambda: nb.select(tab_quant)
        intraday_tab.open_quant_cb = lambda: nb.select(tab_quant)
    except Exception:
        pass

    # 🆕 Tab 4: 多维可视化图表
    tab3 = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab3, text="🕸️ 多维可视化")

    # 🆕 Tab 5: 明日走势
    tab4 = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab4, text="🎯 明日走势")

    # 🆕 Tab 5: 盘中规律 (暴涨暴跌时间段统计 + 做T建议)
    tab5 = tk.Frame(nb, bg="#F8FAFC")
    nb.add(tab5, text="🕐 盘中规律")

    # 🆕 Tab 6: 🦅 大奇迹日预警 (早盘特征扫描 + 历史奇迹日图谱)
    tab6 = tk.Frame(nb, bg="#FFF3E0")
    nb.add(tab6, text="🦅 奇迹日预警")

    # 🆕 Tab 7: 🌍 外围大涨 (置顶第 1 个)
    tab7 = tk.Frame(nb, bg="#F1F8E9")
    nb.insert(0, tab7, text="🌍 外围大涨")
    _ov_run_up = None
    try:
        _ov_run_up = _build_overseas_tab(tab7, win, mode="up",
                        get_target=lambda: _parse_selection(combo_var.get()))
    except Exception as _e_osr:
        print(f"[📊index_pattern] ❌ Tab7 外围大涨构建失败: {_e_osr}", flush=True)
    # 打开窗口默认显示「外围大涨」
    try:
        nb.select(tab7)
    except Exception:
        pass

    # 🆕 Tab 8: 🌍 外围大跌 (置顶第 2 个)
    tab8 = tk.Frame(nb, bg="#FFF3E0")
    nb.insert(1, tab8, text="🌍 外围大跌")
    _ov_run_down = None
    try:
        _ov_run_down = _build_overseas_tab(tab8, win, mode="down",
                        get_target=lambda: _parse_selection(combo_var.get()))
    except Exception as _e_osd:
        print(f"[📊index_pattern] ❌ Tab8 外围大跌构建失败: {_e_osd}", flush=True)

    # 🆕 Tab: 🐟 个股涨跌 (指数形态类比 + 个股自身分时类比)
    tab_stock = tk.Frame(nb, bg="#F8FAFC")
    nb.insert(2, tab_stock, text="🐟 个股涨跌")
    try:
        from ui.tab_stock_analog import build_stock_analog_tab
        build_stock_analog_tab(
            tab_stock, win,
            lambda: _parse_selection(combo_var.get()))
    except Exception as _e_sa:
        print(f"[📊index_pattern] ❌ Tab 个股涨跌构建失败: {_e_sa}", flush=True)

    # ⏰ 每 3 分钟：本窗口存活时，连带刷新「今日计划」各数据（情绪/广度/类比/卡片/图）
    _plan_tick_id = [None]

    def _schedule_plan_tick():
        try:
            if _plan_tick_id[0]:
                win.after_cancel(_plan_tick_id[0])
        except Exception:
            pass
        try:
            if win.winfo_exists():
                _plan_tick_id[0] = win.after(AUTO_REFRESH_MS, _plan_tick)
        except Exception:
            pass

    def _plan_tick():
        _plan_tick_id[0] = None
        try:
            if win.winfo_exists() and win.winfo_ismapped():
                fire_today_plan_refresh()
        except Exception:
            pass
        _schedule_plan_tick()

    _schedule_plan_tick()

    # ── Tab5 配置控件 ──
    t5_ctrl = tk.Frame(tab5, bg="#E0F2F1")
    t5_ctrl.pack(fill=tk.X, padx=6, pady=(6, 4))

    tk.Label(t5_ctrl, text="🕐 盘中规律统计", bg="#E0F2F1",
             fg="#00695C", font=("", 10, "bold")).pack(side=tk.LEFT, padx=(6, 12))

    tk.Label(t5_ctrl, text="窗口:", bg="#E0F2F1").pack(side=tk.LEFT)
    t5_scale_var = tk.StringVar(value="30分钟")
    t5_scale_cb = ttk.Combobox(t5_ctrl, textvariable=t5_scale_var,
                               values=["15分钟", "30分钟", "60分钟"],
                               width=7, state="readonly")
    t5_scale_cb.pack(side=tk.LEFT, padx=(2, 10))

    tk.Label(t5_ctrl, text="暴涨阈值:", bg="#E0F2F1").pack(side=tk.LEFT)
    t5_th_var = tk.StringVar(value="0.5")
    t5_th_cb = ttk.Combobox(t5_ctrl, textvariable=t5_th_var,
                            values=["0.3", "0.5", "0.8", "1.0"],
                            width=5, state="readonly")
    t5_th_cb.pack(side=tk.LEFT, padx=(2, 4))
    tk.Label(t5_ctrl, text="%", bg="#E0F2F1").pack(side=tk.LEFT)

    tk.Label(t5_ctrl, text=" 对比窗口:", bg="#E0F2F1").pack(side=tk.LEFT, padx=(10, 2))
    t5_days_var = tk.StringVar(value="10/60/250")
    t5_days_lbl = tk.Label(t5_ctrl, text=t5_days_var.get(), bg="#E0F2F1",
                           fg="#00695C", font=("", 9, "bold"))
    t5_days_lbl.pack(side=tk.LEFT)

    t5_status = tk.StringVar(value="⏳ 点击按钮分析")
    t5_status_lbl = tk.Label(t5_ctrl, textvariable=t5_status,
                             bg="#E0F2F1", fg="#795548", font=("", 9))
    t5_status_lbl.pack(side=tk.RIGHT, padx=8)

    t5_btn = tk.Button(t5_ctrl, text="🔄 分析盘中规律",
                       bg="#00695C", fg="white", activebackground="#00897B",
                       font=("", 9, "bold"), cursor="hand2")
    t5_btn.pack(side=tk.RIGHT, padx=6)

    # ── Tab5 第二行: 分析模式 (多日窗口对比 / 类比日统计) ──
    t5_ctrl2 = tk.Frame(tab5, bg="#E0F2F1")
    t5_ctrl2.pack(fill=tk.X, padx=6, pady=(0, 4))
    tk.Label(t5_ctrl2, text="模式:", bg="#E0F2F1", fg="#00695C",
             font=("", 9, "bold")).pack(side=tk.LEFT, padx=(6, 2))
    t5_mode_var = tk.StringVar(value="多日窗口对比")
    t5_mode_cb = ttk.Combobox(t5_ctrl2, textvariable=t5_mode_var,
                              values=["多日窗口对比", "类比日统计"],
                              width=11, state="readonly")
    t5_mode_cb.pack(side=tk.LEFT, padx=(0, 10))

    tk.Label(t5_ctrl2, text="类比目标日:", bg="#E0F2F1").pack(side=tk.LEFT)
    t5_date_var = tk.StringVar(value="当日")
    t5_date_ent = tk.Entry(t5_ctrl2, textvariable=t5_date_var, width=12,
                           font=("", 9))
    t5_date_ent.pack(side=tk.LEFT, padx=(2, 2))
    tk.Label(t5_ctrl2, text="(当日 或 2026-12-05)", bg="#E0F2F1",
             fg="#78909C", font=("", 8)).pack(side=tk.LEFT, padx=(0, 10))

    tk.Label(t5_ctrl2, text="类比日数:", bg="#E0F2F1").pack(side=tk.LEFT)
    t5_k_var = tk.StringVar(value="10")
    t5_k_cb = ttk.Combobox(t5_ctrl2, textvariable=t5_k_var,
                           values=["5", "10", "20", "30"],
                           width=4, state="readonly")
    t5_k_cb.pack(side=tk.LEFT, padx=(2, 10))
    t5_date_ent.config(state="disabled")
    t5_k_cb.config(state="disabled")

    # Tab5 主体: 热力图 + 表格 + 建议区
    t5_body = tk.Frame(tab5, bg="#F8FAFC")
    t5_body.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

    # 左侧: 热力图/建议
    t5_left = tk.Frame(t5_body, bg="#F8FAFC")
    t5_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # 右侧: 多天数窗口对比 + 总览
    t5_right = tk.Frame(t5_body, bg="#F8FAFC", width=380)
    t5_right.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
    t5_right.pack_propagate(False)

    # ── 左侧: 做T建议区 (顶部) ──
    t5_sug_fr = tk.LabelFrame(t5_left, text="💡 做T时机建议",
                              font=("", 10, "bold"), bg="#F8FAFC", fg="#00695C")
    t5_sug_fr.pack(fill=tk.X, padx=4, pady=(0, 4))
    t5_sug_text = scrolledtext.ScrolledText(t5_sug_fr, font=("", 10),
                                            wrap=tk.WORD, height=6, state="disabled",
                                            bg="#F1F8E9")
    t5_sug_text.pack(fill=tk.X, padx=4, pady=4)

    # ── 左侧: 热力图 (中部) ──
    t5_heat_fr = tk.LabelFrame(t5_left, text="🔥 暴涨暴跌概率热力图 (时间窗口 × 概率%)",
                               font=("", 10, "bold"), bg="#F8FAFC", fg="#00695C")
    t5_heat_fr.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # ── 右侧: 多天数窗口对比 ──
    t5_days_fr = tk.LabelFrame(t5_right, text="📊 多天数窗口对比",
                               font=("", 10, "bold"), bg="#F8FAFC", fg="#00695C")
    t5_days_fr.pack(fill=tk.X, padx=4, pady=(0, 4))

    # ── 右侧: 全窗口统计表 ──
    t5_table_fr = tk.LabelFrame(t5_right, text="📋 窗口明细 (按暴涨概率排序)",
                                font=("", 10, "bold"), bg="#F8FAFC", fg="#00695C")
    t5_table_fr.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    t5_tv = ttk.Treeview(t5_table_fr,
                         columns=("win", "up%", "down%", "avg%", "burst%"),
                         show="headings", height=10)
    t5_tv.heading("win", text="时间段")
    t5_tv.heading("up%", text="暴涨%")
    t5_tv.heading("down%", text="暴跌%")
    t5_tv.heading("avg%", text="均涨%")
    t5_tv.heading("burst%", text="活跃%")
    t5_tv.column("win", width=90, anchor="center")
    for c in ["up%", "down%", "avg%", "burst%"]:
        t5_tv.column(c, width=55, anchor="center")
    t5_tv.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    # ── 右侧: 类比日统计 (仅类比日模式显示) ──
    t5_an_fr = tk.LabelFrame(t5_right, text="📅 类比日统计（按已完成半小时路径匹配）",
                             font=("", 10, "bold"), bg="#F8FAFC", fg="#00695C")
    t5_an_tv = ttk.Treeview(
        t5_an_fr,
        columns=("date", "wd", "half", "close", "hi", "lo", "dist"),
        show="headings", height=12)
    for c, t, w in (("date", "日期", 82), ("wd", "星期", 40),
                    ("half", "半日%", 55), ("close", "全日%", 55),
                    ("hi", "最高时段", 68), ("lo", "最低时段", 68),
                    ("dist", "相似偏差", 60)):
        t5_an_tv.heading(c, text=t)
        t5_an_tv.column(c, width=w, anchor="center")
    t5_an_tv.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

    def _apply_t5_mode():
        analog = t5_mode_var.get() == "类比日统计"
        t5_scale_cb.config(state="disabled" if analog else "readonly")
        t5_th_cb.config(state="disabled" if analog else "readonly")
        if analog:
            t5_days_fr.pack_forget()
            t5_table_fr.pack_forget()
            t5_an_fr.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            t5_date_ent.config(state="normal")
            t5_k_cb.config(state="readonly")
        else:
            t5_an_fr.pack_forget()
            t5_days_fr.pack(fill=tk.X, padx=4, pady=(0, 4))
            t5_table_fr.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            t5_date_ent.config(state="disabled")
            t5_k_cb.config(state="disabled")

    t5_mode_cb.bind("<<ComboboxSelected>>", lambda e: _apply_t5_mode())

    # ── Tab1: 统计卡片 ──
    cards_fr = tk.Frame(tab1, bg="#F8FAFC")
    cards_fr.pack(fill=tk.X, padx=8, pady=8)

    # 6 种形态的卡片
    pattern_keys = ["高开高走🟢", "高开低走🔴", "低开高走🟢", "低开低走🔴",
                    "平走高🟢", "平走低🔴"]
    card_labels = {
        "高开高走🟢": "高开高走",
        "高开低走🔴": "高开低走",
        "低开高走🟢": "低开高走",
        "低开低走🔴": "低开低走",
        "平走高🟢": "平走高",
        "平走低🔴": "平走低",
    }
    pattern_cards = {}  # key → (count_lbl, pct_lbl, next_lbl)

    for i, p in enumerate(pattern_keys):
        card = tk.Frame(cards_fr, bg="white", highlightbackground="#CBD5E1",
                        highlightthickness=1)
        card.grid(row=i // 3, column=i % 3, sticky="nsew", padx=4, pady=4)
        cards_fr.grid_columnconfigure(i % 3, weight=1)

        tk.Label(card, text=card_labels[p], bg="white", fg="#475569",
                 font=("", 10, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
        count_lbl = tk.Label(card, text="—", bg="white", fg="#1565C0",
                             font=("", 18, "bold"))
        count_lbl.pack(anchor="w", padx=10)
        pct_lbl = tk.Label(card, text="占比 —%", bg="white", fg="#64748B",
                           font=("", 9))
        pct_lbl.pack(anchor="w", padx=10)
        next_lbl = tk.Label(card, text="次日涨 — 均 —%", bg="white", fg="#94A3B8",
                            font=("", 9))
        next_lbl.pack(anchor="w", padx=10, pady=(0, 8))
        pattern_cards[p] = (count_lbl, pct_lbl, next_lbl)

    # 窗口对比
    win_fr = tk.LabelFrame(tab1, text="📊 各窗口形态对比", font=("", 10, "bold"),
                           bg="#F8FAFC")
    win_fr.pack(fill=tk.X, padx=8, pady=(8, 4))

    # Treeview 表格
    cols = ("window", "高开高走", "高开低走", "低开高走", "低开低走", "平走高", "平走低", "总计")
    tv = ttk.Treeview(win_fr, columns=cols, show="headings", height=8)
    for c in cols:
        tv.heading(c, text=c)
        tv.column(c, width=78 if c != "window" else 80, anchor="center")
    tv.pack(fill=tk.X, padx=6, pady=6)

    # 建议区
    sug_fr = tk.LabelFrame(tab1, text="💡 做 T 时机建议", font=("", 10, "bold"),
                           bg="#F8FAFC")
    sug_fr.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    sug_text = scrolledtext.ScrolledText(sug_fr, font=("", 10), wrap=tk.WORD,
                                         height=10, state="disabled")
    sug_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    # ── Tab2: 每日明细 ──
    # 帮助弹窗函数
    def _show_help(topic):
        help_win = tk.Toplevel(win)
        help_win.title("❓ 指标说明")
        help_win.geometry("620x560")
        help_win.configure(bg="#FFFDE7")
        help_win.transient(win)

        # 根据主题显示不同内容
        helps = {
            "gap": {
                "title": "gap_pct — 高开/低开幅度",
                "color": "#F57F17",
                "content": """
gap_pct = (今日开盘价 − 昨日收盘价) / 昨日收盘价 × 100%

═══════════════════════════════════

  正  → 高开 (跳空高开)
  负  → 低开 (跳空低开)
  0   → 平开

  例:
    昨收 10.00 → 今开 10.30 → gap_pct = +3.0%  高开
    昨收 10.00 → 今开  9.80 → gap_pct = −2.0%  低开
    昨收 10.00 → 今开 10.01 → gap_pct = +0.1%  基本平开

═══════════════════════════════════

⚙️ 高开阈值 (用户可配, 默认 0.3%)

  |gap_pct| > 阈值 → 判定为"高开"或"低开"
  |gap_pct| ≤ 阈值 → 判定为"平开"

  阈值越大 → 平开越多, 高开/低开越少
  阈值越小 → 高开/低开区分越敏感
""",
            },
            "body": {
                "title": "body_pct — 实体涨跌幅",
                "color": "#1565C0",
                "content": """
body_pct = (今日收盘价 − 今日开盘价) / 今日开盘价 × 100%

═══════════════════════════════════

  正  → 收盘 > 开盘 (阳线, 上影或锤子)
  负  → 收盘 < 开盘 (阴线, 下影或射击之星)
  0   → 收盘 = 开盘 (十字星)

  例:
    开盘 10.00 → 收盘 10.50 → body_pct = +5.0%  大阳线
    开盘 10.00 → 收盘  9.90 → body_pct = −1.0%  小阴线
    开盘 10.00 → 收盘 10.00 → body_pct =  0.0%  十字星

═══════════════════════════════════

💡 body_pct 回答的问题:
   "今天盘中是买盘赢还是卖盘赢？"
   不管高开低开, 只要收盘比开盘高 → 多方胜出 🟢
""",
            },
            "pattern": {
                "title": "pattern — 日走势形态分类逻辑",
                "color": "#2E7D32",
                "content": """
═══════════════════════════════════
  分类公式 (两步判定)
═══════════════════════════════════

  第一步: 看 gap_pct → 判定高开/低开/平开
  第二步: 看 body_pct → 判定高走/低走

═══════════════════════════════════

  gap_pct >  +阈值  → 高开组
    body ≥ 0 → 高开高走 🟢   (跳空向上, 盘中继续涨)
    body < 0 → 高开低走 🔴   (跳空向上, 盘中回落)

  gap_pct <  −阈值  → 低开组
    body ≥ 0 → 低开高走 🟢   (跳空向下, 盘中拉起)
    body < 0 → 低开低走 🔴   (跳空向下, 继续杀跌)

  |gap| ≤ 阈值      → 平开组
    body ≥ 0 → 平走高 🟢     (无跳空, 盘中收阳)
    body < 0 → 平走低 🔴     (无跳空, 盘中收阴)

═══════════════════════════════════
  做 T 实战意义
═══════════════════════════════════

  高开低走 🔴 → 多头试盘失败 → 次日低开概率高 → 尾盘低吸
  低开高走 🟢 → 空头施压被承接 → 次日延续概率高 → 低开买入
  平开多     → 震荡市, 追涨风险大 → 高抛低吸为主
""",
            },
            "next": {
                "title": "next_pct — 次日涨跌幅",
                "color": "#6A1B9A",
                "content": """
next_pct = 次日收盘价 / 当日收盘价 − 1

═══════════════════════════════════

  正  → 今日买入, 次日卖出可盈利
  负  → 今日买入, 次日卖出亏损

═══════════════════════════════════

💡 核心用途: 做 T 时机评估

  统计每种 pattern 出现后, next_pct > 0 的比例 → "次日上涨概率"

  例: 历史上 高开低走 出现 20 次, 次日涨 13 次
      → 高开低走后次日上涨概率 = 65%
      → 做 T 建议: 高开低走日尾盘低吸

  注意: 这是历史统计, 不构成投资建议
""",
            },
            "rel": {
                "title": "相对大盘涨幅 — 个股 − 大盘",
                "color": "#6A1B9A",
                "content": """
rel_pct = 个股 body_pct − 上证指数 body_pct

═══════════════════════════════════

  正  → 个股涨幅 > 大盘 (独立强势)
  负  → 个股涨幅 < 大盘 (弱于大盘)
  0   → 同步大盘

═══════════════════════════════════

  |rel_pct| ≥ 1.5% 才认为有意义

  例:
    大盘涨 +1.0%, 个股涨 +3.5% → rel = +2.5% 独立强势 🟢
    大盘涨 +1.0%, 个股跌 -0.5% → rel = -1.5% 逆市下跌 🔴
    大盘跌 -2.0%, 个股跌 -1.5% → rel = +0.5% 相对抗跌

═══════════════════════════════════
💡 实战意义:
  选股时优先找"独立行情"的票, 做 T 更安全
""",
            },
            "vs": {
                "title": "vs大盘 — 综合关系判定",
                "color": "#00695C",
                "content": """
综合判定 个股当天走势 vs 大盘 (上证指数 sh000001)

═══════════════════════════════════
判定结果及含义
═══════════════════════════════════

🟢🆙 独立强势  → 大盘跌, 个股反而大涨 (>2%)
                独立行情, 板块可能有催化剂
🔴🆇 逆势下跌  → 大盘涨, 个股反而大跌 (>2%)
                个股有隐藏利空, 谨慎
🔶↕️ 逆向分化  → 方向相反但幅度不大
                分歧大, 观察
🟢🔼 强于大盘  → 同方向但涨更多 (>1.5%)
                领涨龙头
🔴🔽 弱于大盘  → 同方向但跌更多 (>1.5%)
                跟风或有卖压
⚪➖ 同步大盘  → 幅度差不多
                纯大盘 beta, 没有独立 alpha

═══════════════════════════════════
💡 做 T 实战:
  优先 → 🟢🆙 🟢🔼 独立/强势
  回避 → 🔴🆇 🔴🔽 逆势/弱于大盘
""",
            },
            "oversell": {
                "title": "🎯 超跌/超买综合分 (Wind AIFin 主流量化框架)",
                "color": "#6A1B9A",
                "content": """
═══════════════════════════════════
多维度超跌/超买判断 (0-100分)
═══════════════════════════════════

权重:
  • cr_5 历史分位数 (25%) — 近5日涨跌在过去250天的位置
  • RSI(14) (20%) — Wilder 平滑相对强弱指数
  • 布林带 %B (20%) — 价格在布林带内的相对位置
  • 20日最大回撤 (20%) — 过去20天从高点回撤程度
  • cr_10 动量 (15%) — 近10日累计涨跌

═══════════════════════════════════
分值区间 → 状态标签 → 操作建议
═══════════════════════════════════

≤25  🐢严重超跌  → 反弹概率极高, 左侧分批抄底
25-35 🟠明显超跌  → 关注反弹信号, 控制仓位试探
35-45 🟡轻度超跌  → 可能继续磨底, 耐心等待方向
45-55 ⚪中性震荡  → 无明显方向, 观望为主
55-65 🟢轻度超买  → 短期热度较高, 谨防回调
65-75 🔴明显超买  → 追高风险大, 已有仓位考虑减仓
≥75 🚨严重超买  → 主力出货风险, 坚决不追高

═══════════════════════════════════
每日明细新增列说明
═══════════════════════════════════

• 连涨/连跌天数 — 连续几个交易日上涨/下跌
• 📅5日涨跌 (cr_5) — 近5天累计收益率求和 (%)
• 📉20日回撤 (dd_20) — 过去20天从最高点回撤了多少 (%)
• RSI(14) — <30 超卖, >70 超买, 50 中性
• 🎯超跌分 — 综合上述指标计算的 0-100 分
• 状态 — 综合判断标签

⚠️ 主流量化结论:
  连续5天累计跌超 5% (cr_5 ≤ -5%) 且 RSI ≤ 30
  且 cr_5 在历史 5% 分位以下 → 典型超跌反弹信号!
  但如果同时出现 🚨严重超买标签 → 坚决不追高!
""",
            },
            "ma_score": {
                "title": "📈 均线分 — 站上 MA1/2/5/10/20/60 的得分",
                "color": "#1565C0",
                "content": """
═══════════════════════════════════
均线分 = 站上的 MA 数量 × 10
═══════════════════════════════════

MA 列表 (6 条):
  MA1   = 1 日均线 (≈ 昨收, 接近)
  MA2   = 2 日均线
  MA5   = 5 日均线 (周线级别)
  MA10  = 10 日均线 (半月级别)
  MA20  = 20 日均线 (月线, 牛熊分界)
  MA60  = 60 日均线 (季线, 大趋势)

═══════════════════════════════════
计算方式:
  对每条 MA: 若 今日收盘价 > MA值 → +1 条
  均线分 = 站上条数 × 10 (满分 60)

═══════════════════════════════════
解读:
  50-60分  → 多头强势, 几乎所有均线都站上 → 主升浪
  30-40分  → 中等偏多, 站上周线/月线 → 可持股
  10-20分  → 偏空, 只站上短期 MA → 反弹性质
   0 分   → 全线破位 → 极弱, 坚决回避

⚠️ 注意:
  MA60 需要 60 天数据, 新股/次新股可能是 NaN
  MA1 和 MA2 敏感度极高, 噪音大
  MA20/MA60 更有趋势参考价值
""",
            },
            "climb": {
                "title": "🔥 爬上均线 — 当日首次上穿 MA (金叉信号)",
                "color": "#2E7D32",
                "content": """
═══════════════════════════════════
爬上均线 (Cross-Up / 金叉)
═══════════════════════════════════

定义: 今日收盘价 从下方 穿越 MA_P 到上方

条件 (同时满足):
  昨收 < MA_P[昨日]    → 昨天还在均线下方
  今收 > MA_P[今日]    → 今天跳到均线上方

═══════════════════════════════════
爬上的 MA 组合示例:
  "爬5"       → 仅爬上 MA5
  "爬5/10"    → 同时爬上 MA5 和 MA10 (双金叉, 强信号!)
  "爬5/10/20" → 三线齐上穿 (爆发级信号! 主力大规模进场)

═══════════════════════════════════
实战意义:
  爬上 MA5   → 短线反弹启动
  爬上 MA10  → 半月级别反弹, 更可靠
  爬上 MA20  → 月线级别趋势反转! 最有价值
  爬上 MA60  → 季线级别牛熊转换, 罕见但极重要

🚀 最强信号: 同时爬上 MA5 + MA10 + MA20
  = 三线金叉共振, 往往对应一波主升浪起点

⚠️ 假突破过滤:
  爬上后次日又跌回均线下方 = 假突破
  最好配合成交量放大验证
""",
            },
            "ma_trend": {
                "title": "📊 均线排列 — 多空趋势判定",
                "color": "#6A1B9A",
                "content": """
═══════════════════════════════════
均线排列 (MA5 / MA10 / MA20 / MA60)
═══════════════════════════════════

判定规则:
  🔥多头排列  → MA5 > MA10 > MA20 > MA60
     = 完美多头, 趋势最强, 主升浪
  ❄️空头排列  → MA5 < MA10 < MA20 < MA60
     = 完美空头, 下跌趋势中, 坚决回避
  📈短中期多头 → MA5 > MA10 > MA20 (MA60 没确认)
     = 反弹初期, 还没完全反转
  📉短中期空头 → MA5 < MA10 < MA20
     = 回调中, 还没跌透
  ➡️交叉震荡  → 均线互相缠绕
     = 震荡市, 无明显趋势

═══════════════════════════════════
多头排列的威力:
  股票进入多头排列后, 往往有 30%-50% 涨幅空间
  这是技术分析中胜率最高的形态之一

识别方式:
  🔥🔥🔥 完美多头排列 + 爬上 MA20/60 = 最佳买点
""",
            },
            # ═══════════════════════════════════════
            # 🆕 资金流帮助 topic
            # ═══════════════════════════════════════
            "net_mf": {
                "title": "💰 主力净流入 — 数据来源 & 如何理解",
                "color": "#E65100",
                "content": """
═══════════════════════════════════
  一、数据来源
═══════════════════════════════════

  【个股】: akshare.stock_individual_fund_flow
           → 东方财富主力资金接口
           → 单位: 元 (渲染时 ÷1亿 显示)
           → 字段: "主力净流入-净额"

  【指数/大盘】: akshare.stock_market_fund_flow
           → 东方财富全市场资金接口
           → 单位: 元 (渲染时 ÷1亿 显示)
           → 字段: "主力净流入-净额"

  ⚠️ 数据源只有东方财富 (akshare)
     偶尔接口限流 → 数据暂时为 0 → 等待恢复

═══════════════════════════════════
  二、量级参考 (大致多少)
═══════════════════════════════════

  【个股】正常量级: 0.1亿 ~ 5亿
    · 小盘股: 0.1-0.5亿/天
    · 中盘股: 0.5-2亿/天
    · 大盘股 (茅台/宁德): 2-10亿/天
    · 极端行情 (涨跌停): 可能 ±10亿

  【大盘指数】正常量级: 500亿 ~ 2000亿
    · 震荡日: 300-800亿
    · 大奇迹日 (2026-11-27): 1076亿
    · 暴跌日: -500~-1000亿

  ⚠️ 如果个股显示超过 100 亿 → 肯定有问题!
     大概率是接口返回了"全市场口径"的数据

═══════════════════════════════════
  三、如何理解主力净流入
═══════════════════════════════════

  📌 定义: 超大单 + 大单 买入额 − 卖出额

  📌 资金类型分层 (东方财富):
    · 超大单 ≥ 100万/笔
    · 大单  20-100万/笔
    · 中单  5-20万/笔
    · 小单  < 5万/笔 (散户)

  📌 市场平衡: 超大单+大单 = 中单+小单 的相反数
    即: 主力净流入 ≈ − (散户净流入)
    主力流入 → 散户流出 (接盘)
    主力流出 → 散户流入 (套牢)

═══════════════════════════════════
  四、实战判断口诀
═══════════════════════════════════

  ✅ 主力净流入 + 股价上涨 → 上涨健康, 可追
  ✅ 主力净流入 + 股价下跌 → 洗盘吸筹, 低吸机会
  ❌ 主力净流出 + 股价上涨 → 散户接盘, 谨防回落
  ❌ 主力净流出 + 股价下跌 → 主力出货, 远离

  🔑 连续 3 天主力净流入 → 大概率有行情
  🔑 连续 3 天主力净流出 → 大概率下跌通道
  🔑 单日 ±200% 异动 → 警惕诱多/诱空

═══════════════════════════════════
  五、常见误区
═══════════════════════════════════

  ❌ 误区1: "主力净流入 = 股价一定涨"
     ✅ 错! 主力也会被套牢。看连续3-5天趋势

  ❌ 误区2: "大单净额 = 主力净流入"
     ✅ 主力 = 超大单+大单。大单净额只算大单, 不含超大单

  ❌ 误区3: "流出越多越跌"
     ✅ 极端流出日往往是散户恐慌砸盘, 反而可能是底部

  ❌ 误区4: "个股和大盘资金流可以比较"
     ✅ 不能! 个股是单票口径, 大盘是全市场口径, 量级差1000倍
""",
            },
            "big_net": {
                "title": "💵 大单净额 — 超大单 + 大单 合计",
                "color": "#880E4F",
                "content": """
═══════════════════════════════════
  一、数据来源 & 计算公式
═══════════════════════════════════

  公式: 大单净额 = 超大单净流入 + 大单净流入

  【个股】: akshare.stock_individual_fund_flow
    · "超大单净流入-净额" (单笔 ≥ 100万)
    · "大单净流入-净额"   (单笔 20-100万)

  【大盘】: akshare.stock_market_fund_flow
    · 同上, 全市场汇总

  ⚠️ 和"主力净流入"关系:
    主力净流入 = 大单净额 (几乎相等!)
    因为"主力"定义就是 超大单+大单
    所以这两列数据应该几乎一样

═══════════════════════════════════
  二、量级参考
═══════════════════════════════════

  【个股】: 同上主力净流入, 正常 0.1-5亿/天
  【大盘】: 同主力净流入, 正常 500-2000亿/天

═══════════════════════════════════
  三、大单 vs 主力的细微差异
═══════════════════════════════════

  📌 理论上应该完全相等
     但 akshare 偶尔会出现 ±1-2% 的小差异
     可能是接口内部四舍五入导致

  📌 如果两列数据差很大 (>50%)
     → 说明数据源接口返回有问题
     → 刷新一次或等待接口恢复

═══════════════════════════════════
  四、如何理解大单净额的变化
═══════════════════════════════════

  📈 大单净额持续流入 (连续3天+)
     → 机构/游资在悄悄建仓
     → 股价可能还在低位, 是布局机会

  📉 大单净额持续流出 (连续3天+)
     → 机构在减仓/出货
     → 即使股价没跌, 也要警惕补跌风险

  🔄 大单净额大幅波动 (±100% 日变化)
     → 多空博弈激烈
     → 短期容易有大波动, 控制仓位

  🧐 大单流入 + 中单/小单流出
     → 主力接盘散户抛压
     → 行情有望延续 (健康上涨)

  🚨 大单流出 + 中单/小单流入
     → 主力派发, 散户接盘
     → 上涨不可持续, 见好就收

═══════════════════════════════════
  五、数据可信度说明
═══════════════════════════════════

  ✅ 数据来源: 东方财富 (akshare) — 国内最权威的资金流数据之一
  ✅ 盘后更新: 每天 16:00 后数据完整, 盘中为实时估算
  ⚠️ 限流提示: akshare 接口偶尔会因高频调用被限流
     → 此时数据显示 0, 等待几分钟自动恢复
  ⚠️ 数据口径: 以成交时的大单/超大单统计, 不包含未成交挂单
""",
            },
        }

        info = helps.get(topic, {"title": "帮助", "color": "#333", "content": ""})

        header = tk.Frame(help_win, bg=info["color"], height=44)
        header.pack(fill=tk.X)
        tk.Label(header, text=f"❓ {info['title']}",
                 font=("", 12, "bold"), bg=info["color"], fg="white",
                 pady=10).pack(side=tk.LEFT, padx=14)

        body = tk.LabelFrame(help_win, text="", bg="#FFFDE7", fg="#333")
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        tk.Label(body, text=info["content"], bg="#FFFDE7", fg="#212121",
                 font=("Menlo", 10), justify="left", anchor="w",
                 padx=10, pady=10).pack(fill=tk.BOTH, expand=True)

        tk.Button(help_win, text="关闭", bg="#333", fg="white",
                  font=("", 10), padx=20, pady=4,
                  command=help_win.destroy).pack(pady=(0, 12))

    # 列定义: (内部key, 显示名, 帮助topic或None, 宽度)
    col_defs = [
        ("date",          "日期",         None,      90),
        ("open",          "开盘价",       None,      70),
        ("close",         "收盘价",       None,      70),
        ("gap_pct",       "gap_pct ❓",   "gap",     80),
        ("body_pct",      "body_pct ❓",  "body",    80),
        ("cons_up",       "连涨",         None,      50),
        ("cons_down",     "连跌",         None,      50),
        ("cr_5",          "📅5日涨跌",    None,      80),
        ("dd_20",         "📉20日回撤",   None,      85),
        ("rsi_14",        "RSI(14)",      None,      70),
        ("oversell_score","🎯超跌分 ❓",  "oversell", 85),
        ("oversell_label","状态",         None,      90),
        ("high_slot",     "🔴高点时段",   None,     120),
        ("low_slot",      "🟢低点时段",   None,     120),
        ("pattern",       "形态 ❓",      "pattern", 110),
        ("index_pattern", "大盘形态",     None,      90),
        ("rel_pct",       "相对大盘 ❓",  "rel",     90),
        ("next_pct",      "次日涨跌 ❓",  "next",    90),
        ("net_mf",        "💰主力净流入(亿)❓", "net_mf",  150),
        ("big_net",       "💵大单净额(亿)❓",   "big_net", 150),
        ("ma_score",      "📈均线分 ❓",  "ma_score", 75),
        ("ma_above_cnt",  "站上/60",     None,       55),
        ("climb_label",   "🔥爬上 ❓",    "climb",    120),
        ("ma_trend",      "均线排列 ❓",  "ma_trend", 110),
    ]
    cols2 = tuple(c[0] for c in col_defs)

    # ═══════════════════════════════════
    # 🆕 Treeview + 水平/垂直双滚动条
    # ═══════════════════════════════════
    tv_frame = tk.Frame(tab2, bg="#FFFDE7")
    tv_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    tv2 = ttk.Treeview(tv_frame, columns=cols2, show="headings", height=20)
    vsb2 = ttk.Scrollbar(tv_frame, orient="vertical", command=tv2.yview)
    hsb2 = ttk.Scrollbar(tv_frame, orient="horizontal", command=tv2.xview)
    tv2.configure(yscrollcommand=vsb2.set, xscrollcommand=hsb2.set)

    # grid 布局: Treeview 占主区域, 右侧纵向滚动条, 底部横向滚动条
    tv2.grid(row=0, column=0, sticky="nsew")
    vsb2.grid(row=0, column=1, sticky="ns")
    hsb2.grid(row=1, column=0, sticky="ew")
    tv_frame.rowconfigure(0, weight=1)
    tv_frame.columnconfigure(0, weight=1)

    # 帮助 topic 映射: key → topic
    col_topic_map = {c[0]: c[2] for c in col_defs}

    for key, disp, topic, w in col_defs:
        tv2.heading(key, text=disp)
        tv2.column(key, width=w, anchor="center")

    # macOS ttk.Treeview heading 的 command= 不生效!
    # 改用 <Button-1> + identify_column() 手动判定
    def _on_tv2_click(event):
        col_id = tv2.identify_column(event.x)  # 返回 "#1", "#2" ...
        try:
            idx = int(col_id.replace("#", "")) - 1
            key = cols2[idx]
            topic = col_topic_map.get(key)
            if topic:
                _show_help(topic)
        except (ValueError, IndexError):
            pass

    tv2.bind("<Button-1>", _on_tv2_click)

    # tv2 已用 grid 布局在 tv_frame, 不要 pack!

    # 底部提示
    hint = tk.Frame(tab2, bg="#E3F2FD")
    hint.pack(fill=tk.X, padx=6, pady=(0, 6))
    tk.Label(hint,
             text="💡 点击带 ❓ 的列标题查看公式与逻辑说明",
             bg="#E3F2FD", fg="#1565C0", font=("", 9)).pack(pady=4)

    # 队列 + worker
    _q = _queue.Queue()
    _stop = threading.Event()

    def _render_complete(df, stats, label_text, miracle_data=None):
        """主线程渲染结果"""
        import pandas as pd  # 🆕 补: 函数内用了 pd.notna()
        import numpy as np
        try:
            if not win.winfo_exists():
                print("[📊index_pattern] win 已销毁, 跳过渲染", flush=True)
                return
            # 🆕 DEBUG: 打印 df 里有没有资金流列
            has_mf = "net_mf" in df.columns and df["net_mf"].sum() != 0
            has_big = "big_net" in df.columns and df["big_net"].sum() != 0
            print(f"[📊index_pattern] 🎨 开始渲染: df={len(df)}行, cols_net_mf={'net_mf' in df.columns}, "
                  f"net_mf_nonzero={int((df.get('net_mf', pd.Series([0]*len(df)))!=0).sum())}, "
                  f"big_net_nonzero={int((df.get('big_net', pd.Series([0]*len(df)))!=0).sum())}", flush=True)
            # 🆕 根据数据来源动态改列头标注
            _dk = str(df.get("_data_kind", pd.Series(["stock"]))).split("\n")[0] if "_data_kind" in df.columns else "stock"
            # 取实际值 (df 里全是同一个值)
            _dk_actual = df["_data_kind"].iloc[0] if "_data_kind" in df.columns and len(df) > 0 else "stock"
            if _dk_actual in ("index", "etf"):
                tv2.heading("net_mf", text="💰主力净流入(全市场亿)")
                tv2.heading("big_net", text="💵大单净额(全市场亿)")
            else:
                tv2.heading("net_mf", text="💰主力净流入(个股亿)")
                tv2.heading("big_net", text="💵大单净额(个股亿)")
            # 嵌入 Tab 时 win 是 Frame，没有 title()；仅独立弹窗才改标题
            try:
                win.title(f"📈 指数日走势统计 — {label_text}")
            except Exception:
                pass
            status_var.set(f"✅ 完成: {label_text} · {stats['total_days']} 天有效数据")
            analyze_btn.config(state="normal")

            # Tab1: 卡片
            for p, (c_lbl, p_lbl, n_lbl) in pattern_cards.items():
                cnt = stats["overall"].get(p, 0)
                total = sum(stats["overall"].values())
                pct = cnt / total * 100 if total > 0 else 0
                c_lbl.config(text=f"{cnt} 天")
                p_lbl.config(text=f"占比 {pct:.1f}%")
                nxt = stats["pattern_next_day"].get(p, {})
                if nxt:
                    up = nxt.get("up_rate", 0)
                    avg = nxt.get("avg_next_pct", 0)
                    n_lbl.config(text=f"次日涨 {up}% 均{avg:+.2f}%",
                                 fg="#2E7D32" if avg > 0 else "#C62828")
                else:
                    n_lbl.config(text="数据不足", fg="#94A3B8")

            # Tab1: 窗口表格
            tv.delete(*tv.get_children())
            for w in [5, 10, 20, 30, 60]:
                wc = stats["by_window"].get(w, Counter())
                row = [f"近 {w} 天"]
                for p in pattern_keys:
                    row.append(wc.get(p, 0))
                row.append(sum(wc.values()))
                tv.insert("", tk.END, values=row)

            # Tab1: 建议
            sug_text.config(state="normal")
            sug_text.delete("1.0", tk.END)
            sug_text.insert(tk.END, f"📊 统计标的: {label_text}\n")
            sug_text.insert(tk.END, f"📅 数据区间: {str(df['date'].iloc[0])[:10]} ~ {str(df['date'].iloc[-1])[:10]} "
                                    f"({stats['total_days']} 个交易日)\n")
            sug_text.insert(tk.END, f"📈 高开阈值: {gap_var.get()}%\n")
            sug_text.insert(tk.END, "═" * 50 + "\n\n")
            for i, s in enumerate(stats["suggestions"], 1):
                sug_text.insert(tk.END, f"{i}. {s}\n\n")
            sug_text.config(state="disabled")

            # Tab2: 每日明细
            tv2.delete(*tv2.get_children())
            tail_days = int(win_var.get().replace("天", ""))
            show_df = df.tail(tail_days).reset_index(drop=True)

            # 🆕 硬兜底: 如果 df 里的 net_mf 全 0 (说明 worker 的资金流环节丢了)
            # 直接在渲染层重新拉一次 market_fund_flow 合并进去!
            try:
                _mf_nz = int((show_df.get("net_mf", pd.Series([0]*len(show_df))) != 0).sum())
                print(f"[📊index_pattern] show_df 资金流: 非零={_mf_nz}/{len(show_df)}", flush=True)
                if _mf_nz == 0:
                    print(f"[📊index_pattern] ⚠️ worker 的资金流全 0, 渲染层重新拉 market_fund_flow...", flush=True)
                    import akshare as _ak2
                    _mf2 = _ak2.stock_market_fund_flow()
                    if _mf2 is not None and len(_mf2) > 0:
                        _mf2["_td"] = pd.to_datetime(_mf2["日期"]).dt.strftime("%Y%m%d")
                        show_df["_td"] = pd.to_datetime(show_df["date"]).dt.strftime("%Y%m%d")
                        if "主力净流入-净额" in _mf2.columns:
                            _m1 = dict(zip(_mf2["_td"], _mf2["主力净流入-净额"].astype(float)))
                            show_df["net_mf"] = show_df["_td"].map(_m1).fillna(0.0)
                        if "超大单净流入-净额" in _mf2.columns and "大单净流入-净额" in _mf2.columns:
                            _mf2["_big"] = (_mf2["超大单净流入-净额"].astype(float) + _mf2["大单净流入-净额"].astype(float))
                            _m2 = dict(zip(_mf2["_td"], _mf2["_big"]))
                            show_df["big_net"] = show_df["_td"].map(_m2).fillna(0.0)
                        show_df.drop(columns=["_td"], inplace=True)
                        _nz2 = int((show_df.get("net_mf", pd.Series([0]*len(show_df))) != 0).sum())
                        print(f"[📊index_pattern] ✅ 渲染层兜底成功: 非零={_nz2}/{len(show_df)}", flush=True)
            except Exception as _e_fb:
                print(f"[📊index_pattern] ⚠️ 渲染层资金流兜底失败: {_e_fb}", flush=True)

            for _, r in show_df.iterrows():
                nxt = r.get("next_pct", None)
                nxt_str = f"{nxt * 100:+.2f}%" if nxt and nxt == nxt else "—"
                
                # 🆕 大盘对比三列
                idx_pt = str(r.get("index_pattern", "—"))
                rp = r.get("rel_pct", None)
                rp_str = f"{rp:+.2f}%" if rp is not None and rp == rp else "—"
                vi = str(r.get("vs_index", "—"))
                # 🆕 分钟高低点时段 (合并显示)
                hs = str(r.get("high_slot", "—"))
                ht = str(r.get("high_time", ""))
                hs_str = f"{hs}({ht})" if hs != "—" and ht else hs
                ls = str(r.get("low_slot", "—"))
                lt = str(r.get("low_time", ""))
                ls_str = f"{ls}({lt})" if ls != "—" and lt else ls
                
                vals = (str(r["date"])[:10],
                        f"{r['open']:.2f}", f"{r['close']:.2f}",
                        f"{r['gap_pct']:+.2f}%", f"{r['body_pct']:+.2f}%",
                        int(r.get("cons_up", 0)) if pd.notna(r.get("cons_up")) else "0",
                        int(r.get("cons_down", 0)) if pd.notna(r.get("cons_down")) else "0",
                        f"{r.get('cr_5', 0):+.2f}%" if pd.notna(r.get("cr_5")) else "—",
                        f"{r.get('dd_20', 0):+.2f}%" if pd.notna(r.get("dd_20")) else "—",
                        f"{r.get('rsi_14', 0):.1f}" if pd.notna(r.get("rsi_14")) else "—",
                        f"{r.get('oversell_score', 0):.1f}" if pd.notna(r.get("oversell_score")) else "—",
                        str(r.get("oversell_label", "—")),
                        hs_str, ls_str,
                        r["pattern"], idx_pt, rp_str, nxt_str,
                        f"{r.get('net_mf', 0)/100_000_000:.3f}亿" if r.get("net_mf", 0) != 0 else "—",
                        f"{r.get('big_net', 0)/100_000_000:.3f}亿" if r.get("big_net", 0) != 0 else "—",
                        int(r.get("ma_score", 0)) if pd.notna(r.get("ma_score")) else "—",
                        f"{int(r.get('ma_above_cnt', 0)) if pd.notna(r.get('ma_above_cnt')) else 0}/6",
                        r.get("climb_label", "") or "—",
                        r.get("ma_trend", "—"),
                )
                row_id = tv2.insert("", tk.END, values=vals)

                # 行背景: 超跌/超买 优先, 其次 标的形态
                _os_label = str(r.get("oversell_label", ""))
                _tags = ()
                if "严重超买" in _os_label:
                    tv2.tag_configure("sev_overbuy", background="#FFCDD2")
                    _tags = ("sev_overbuy",)
                elif "明显超买" in _os_label:
                    tv2.tag_configure("overbuy", background="#FFE0B2")
                    _tags = ("overbuy",)
                elif "严重超跌" in _os_label:
                    tv2.tag_configure("sev_oversell", background="#B2EBF2")  # 浅青蓝
                    _tags = ("sev_oversell",)
                elif "明显超跌" in _os_label:
                    tv2.tag_configure("oversell", background="#C8E6C9")  # 浅绿
                    _tags = ("oversell",)
                elif "🟢" in str(r["pattern"]):
                    tv2.tag_configure("up", background="#E8F5E9")
                    _tags = ("up",)
                elif "🔴" in str(r["pattern"]):
                    tv2.tag_configure("down", background="#FFEBEE")
                    _tags = ("down",)
                if _tags:
                    tv2.item(row_id, tags=_tags)
            print(f"[📊index_pattern] ✅ 渲染完成: {len(show_df)}行明细", flush=True)

            # 🆕 Tab3: 多维可视化图表
            try:
                import matplotlib
                matplotlib.use("TkAgg")
                from matplotlib.figure import Figure
                from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
                import matplotlib.pyplot as plt
                import numpy as np

                # 清理旧 canvas
                for _w in tab3.winfo_children():
                    _w.destroy()

                fig = Figure(figsize=(14, 13), dpi=100, facecolor="#F8FAFC")
                gs = fig.add_gridspec(4, 3, hspace=0.65, wspace=0.35, height_ratios=[3, 3, 3.5, 3.5])

                # ── 图1: 形态分布柱状图 ──
                ax1 = fig.add_subplot(gs[0, 0])
                all_patterns = ["高开高走🟢", "高开低走🔴", "低开高走🟢",
                                "低开低走🔴", "平走高🟢", "平走低🔴"]
                p_counts = [stats["overall"].get(p, 0) for p in all_patterns]
                p_labels = [p.replace("🟢", "").replace("🔴", "") for p in all_patterns]
                colors1 = ["#2E7D32" if "🟢" in p else "#C62828" for p in all_patterns]
                bars = ax1.bar(p_labels, p_counts, color=colors1, edgecolor="white")
                ax1.set_title("📊 形态分布", fontsize=11, fontweight="bold")
                ax1.set_ylabel("天数")
                ax1.tick_params(axis="x", rotation=30, labelsize=8)
                for b, v in zip(bars, p_counts):
                    ax1.text(b.get_x() + b.get_width()/2, b.get_height(),
                             str(v), ha="center", va="bottom", fontsize=9, fontweight="bold")

                # ── 图2: 次日上涨概率对比 ──
                ax2 = fig.add_subplot(gs[0, 1])
                up_rates = []
                avg_pcts = []
                for p in all_patterns:
                    nd = stats["pattern_next_day"].get(p, {})
                    up_rates.append(nd.get("up_rate", 0) * 100)
                    avg_pcts.append(nd.get("avg_next_pct", 0) * 100)
                x = np.arange(len(all_patterns))
                w = 0.35
                ax2.bar(x - w/2, up_rates, w, label="上涨概率%", color="#1565C0", alpha=0.85)
                ax2.bar(x + w/2, avg_pcts, w, label="平均涨幅%", color="#F57F17", alpha=0.85)
                ax2.axhline(y=50, color="gray", linestyle="--", linewidth=0.8, alpha=0.6)
                ax2.set_title("📈 次日表现对比", fontsize=11, fontweight="bold")
                ax2.set_xticks(x)
                ax2.set_xticklabels(p_labels, rotation=30, fontsize=8)
                ax2.legend(fontsize=7)
                ax2.tick_params(axis="y", labelsize=8)

                # ── 图3: 雷达图 (多维度评分) ──
                ax3 = fig.add_subplot(gs[0, 2], projection="polar")
                # 维度: 上涨概率、平均涨幅、最大单日涨幅、胜率综合评分
                dims = ["上涨概率", "平均涨幅", "出现频次", "胜率评分"]
                N_dims = len(dims)
                angles = np.linspace(0, 2*np.pi, N_dims, endpoint=False).tolist()
                angles += angles[:1]  # 闭合
                # 每种形态一条线
                for pi, p in enumerate(all_patterns):
                    nd = stats["pattern_next_day"].get(p, {})
                    rate = nd.get("up_rate", 0) * 100
                    avg_g = max(0, nd.get("avg_next_pct", 0) * 100)  # 只取正
                    freq = p_counts[pi] / max(p_counts) * 100 if max(p_counts) > 0 else 0
                    score = rate * 0.5 + avg_g * 10 + freq * 0.2  # 综合分
                    score_norm = min(100, score)
                    vals = [rate, avg_g*10, freq, score_norm]
                    vals = [min(100, max(0, v)) for v in vals]
                    vals += vals[:1]
                    color = "#2E7D32" if "🟢" in p else "#C62828"
                    label_short = p_labels[pi]
                    ax3.plot(angles, vals, "o-", linewidth=1.8, label=label_short, color=color, markersize=3)
                    ax3.fill(angles, vals, alpha=0.08, color=color)
                ax3.set_xticks(angles[:-1])
                ax3.set_xticklabels(dims, fontsize=8)
                ax3.set_ylim(0, 100)
                ax3.set_title("🕸️ 多维度雷达", fontsize=11, fontweight="bold", pad=15)
                ax3.legend(loc="upper right", bbox_to_anchor=(1.35, 1.15), fontsize=7)

                # ── 图4: vs大盘 关系分布饼图 ──
                ax4 = fig.add_subplot(gs[1, 0])
                if "vs_index" in df.columns:
                    vi_counts = df["vs_index"].value_counts()
                    vi_map = {
                        "🟢🆙 独立强势": 1, "🟢🔼 强于大盘": 1,
                        "⚪➖ 同步大盘": 0,
                        "🔴🔽 弱于大盘": -1, "🔴🆇 逆势下跌": -1, "🔶↕️ 逆向分化": -1,
                        "—": 0,
                    }
                    # 简化三类
                    strong = sum(c for k, c in vi_counts.items() if vi_map.get(k, 0) > 0)
                    weak = sum(c for k, c in vi_counts.items() if vi_map.get(k, 0) < 0)
                    sync = sum(c for k, c in vi_counts.items() if vi_map.get(k, 0) == 0 and k != "—")
                    total = strong + weak + sync
                    if total > 0:
                        sizes = [strong, sync, weak]
                        lbs = [f"🟢强 {strong}", f"⚪同步 {sync}", f"🔴弱 {weak}"]
                        clr = ["#2E7D32", "#9E9E9E", "#C62828"]
                        explode = (0.05, 0, 0.05)
                        ax4.pie(sizes, labels=lbs, colors=clr, explode=explode,
                                autopct="%1.0f%%", startangle=90, textprops={"fontsize": 9})
                        ax4.set_title("🔥 vs大盘 关系分布", fontsize=11, fontweight="bold")
                    else:
                        ax4.text(0.5, 0.5, "无大盘对比数据", ha="center", va="center",
                                 fontsize=10, transform=ax4.transAxes)
                else:
                    ax4.text(0.5, 0.5, "大盘对比未启用", ha="center", va="center",
                             fontsize=10, transform=ax4.transAxes)

                # ── 图5: 累计收益曲线 (不同形态) ──
                ax5 = fig.add_subplot(gs[1, 1:])
                if "next_pct" in df.columns:
                    for p in all_patterns:
                        mask = df["pattern"] == p
                        rets = df.loc[mask, "next_pct"].dropna().values
                        if len(rets) >= 3:
                            cum = np.cumprod(1 + rets) - 1
                            cum = np.insert(cum, 0, 0)
                            color = "#2E7D32" if "🟢" in p else "#C62828"
                            ax5.plot(cum*100, linewidth=1.5, label=p_labels[all_patterns.index(p)], color=color, alpha=0.85)
                    ax5.axhline(y=0, color="gray", linestyle="-", linewidth=0.8, alpha=0.5)
                    ax5.set_title("📉 不同形态入场累计收益", fontsize=11, fontweight="bold")
                    ax5.set_xlabel("交易次数 (按时间序)")
                    ax5.set_ylabel("累计收益 %")
                    ax5.legend(fontsize=8, loc="best")
                    ax5.grid(True, alpha=0.3)
                else:
                    ax5.text(0.5, 0.5, "无 next_pct 数据", ha="center", va="center",
                             fontsize=10, transform=ax5.transAxes)

                # ── 图6: 每日涨跌幅柱状图 (跨前2列) ──
                ax6 = fig.add_subplot(gs[2, 0:2])
                if "body_pct" in df.columns:
                    dates_pct = df["date"].values[-60:]  # 近 60 天
                    pcts = df["body_pct"].values.astype(float)[-60:]
                    colors6 = ["#2E7D32" if p >= 0 else "#C62828" for p in pcts]
                    x6 = np.arange(len(pcts))
                    ax6.bar(x6, pcts, color=colors6, width=0.8, edgecolor="white", linewidth=0.3)
                    ax6.axhline(y=0, color="gray", linestyle="-", linewidth=0.8, alpha=0.6)
                    # MA5/MA20 叠加
                    ma5_line = np.convolve(pcts, np.ones(5)/5, mode="valid")
                    ma20_line = np.convolve(pcts, np.ones(20)/20, mode="valid")
                    ax6.plot(np.arange(2, len(pcts)-2), ma5_line, color="#1565C0",
                             linewidth=1.2, label="MA5", alpha=0.85)
                    ax6.plot(np.arange(9, len(pcts)-10), ma20_line, color="#F57F17",
                             linewidth=1.2, label="MA20", alpha=0.85)
                    ax6.set_title("📈 每日涨跌幅 (近60日)", fontsize=11, fontweight="bold")
                    ax6.set_xlabel("日期")
                    ax6.set_ylabel("涨跌幅 %")
                    ax6.legend(fontsize=8, loc="upper left")
                    ax6.grid(True, alpha=0.3, axis="y")
                    # x 轴日期标签 (稀疏显示, 每 10 个标一个)
                    tick_positions = list(range(0, len(dates_pct), max(1, len(dates_pct)//10)))
                    tick_labels = [str(dates_pct[i])[:10][5:] if i < len(dates_pct) else "" for i in tick_positions]
                    ax6.set_xticks(tick_positions)
                    ax6.set_xticklabels(tick_labels, rotation=30, fontsize=8)
                    # 在 y=0 正负区域加浅色背景
                    ymin, ymax = ax6.get_ylim()
                    ax6.axhspan(0, ymax, alpha=0.08, color="#2E7D32")
                    ax6.axhspan(ymin, 0, alpha=0.08, color="#C62828")
                else:
                    ax6.text(0.5, 0.5, "无 body_pct 数据", ha="center", va="center",
                             fontsize=10, transform=ax6.transAxes)

                # ── 图7: 💰 主力净流入柱状图 (近60日, gs[2, 2]) ──
                ax7 = fig.add_subplot(gs[2, 2])
                if "net_mf" in df.columns and df["net_mf"].sum() != 0:
                    _mf60_raw = df["net_mf"].values.astype(float)[-60:]
                    _mf60 = _mf60_raw / 1e8  # 元 → 亿
                    _mf_x = np.arange(len(_mf60))
                    _mf_colors = ["#D32F2F" if v >= 0 else "#388E3C" for v in _mf60]
                    ax7.bar(_mf_x, _mf60, color=_mf_colors, width=0.8, edgecolor="white", linewidth=0.3)
                    ax7.axhline(0, color="gray", linestyle="-", linewidth=0.8, alpha=0.6)
                    # MA5 叠加
                    if len(_mf60) >= 5:
                        _mf_ma5 = np.convolve(_mf60, np.ones(5)/5, mode="valid")
                        ax7.plot(np.arange(2, len(_mf60)-2), _mf_ma5, color="#FFC107",
                                 linewidth=1.2, label="MA5", alpha=0.85)
                    ax7.set_title("💰 主力净流入(亿元)", fontsize=11, fontweight="bold")
                    ax7.set_ylabel("亿元")
                    ax7.legend(fontsize=7, loc="upper left")
                    ax7.grid(True, alpha=0.3, axis="y")
                else:
                    ax7.text(0.5, 0.5, "资金流仅个股可用", ha="center", va="center",
                             fontsize=10, transform=ax7.transAxes, color="#9E9E9E")
                    ax7.set_title("💰 主力净流入", fontsize=11, fontweight="bold")

                # ── 图8: 📈 资金趋势 + 价格背离 (跨3列, gs[3, :]) ──
                ax8 = fig.add_subplot(gs[3, :])
                if "net_mf" in df.columns and df["net_mf"].sum() != 0 and "mf_cumsum" in df.columns:
                    _dates_mf = df["date"].values[-120:]
                    _closes_mf = df["close"].values.astype(float)[-120:]
                    _mf_cum = df["mf_cumsum"].values.astype(float)[-120:]
                    _x8 = np.arange(len(_closes_mf))
                    # 左 Y 轴: 价格
                    ax8.plot(_x8, _closes_mf, color="#1565C0", linewidth=1.5, label="收盘价", zorder=3)
                    ax8.set_ylabel("价格", color="#1565C0", fontsize=10)
                    ax8.tick_params(axis="y", labelcolor="#1565C0")
                    # 右 Y 轴: 资金趋势累积 (归一化)
                    ax8r = ax8.twinx()
                    _c_min, _c_max = _closes_mf.min(), _closes_mf.max()
                    _mf_min, _mf_max = _mf_cum.min(), _mf_cum.max()
                    if _mf_max > _mf_min and _c_max > _c_min:
                        _mf_norm = (_mf_cum - _mf_min) / (_mf_max - _mf_min)
                        _mf_scaled = _c_min + _mf_norm * (_c_max - _c_min)
                        ax8r.plot(_x8, _mf_scaled, color="#E91E63", linewidth=1.3,
                                  label="📈资金趋势(归一)", linestyle="--", zorder=2, alpha=0.85)
                        ax8r.fill_between(_x8, _closes_mf, _mf_scaled,
                                          where=(_mf_scaled >= _closes_mf),
                                          color="#E91E63", alpha=0.10, label="资金强于价格")
                        ax8r.fill_between(_x8, _closes_mf, _mf_scaled,
                                          where=(_mf_scaled < _closes_mf),
                                          color="#00BCD4", alpha=0.10, label="资金弱于价格")
                    ax8r.set_ylabel("资金累积(归一)", color="#E91E63", fontsize=10)
                    ax8r.tick_params(axis="y", labelcolor="#E91E63")
                    # 合并图例
                    _h1, _l1 = ax8.get_legend_handles_labels()
                    _h2, _l2 = ax8r.get_legend_handles_labels()
                    ax8.legend(_h1 + _h2, _l1 + _l2, fontsize=8, loc="upper left")
                    ax8.set_title("📈 资金趋势 vs 价格背离 (近120日)", fontsize=11, fontweight="bold")
                    ax8.grid(True, alpha=0.3)
                    # x 轴日期标签
                    _tick_pos8 = list(range(0, len(_dates_mf), max(1, len(_dates_mf)//12)))
                    _tick_labels8 = [str(_dates_mf[i])[:10][5:] for i in _tick_pos8]
                    ax8.set_xticks(_tick_pos8)
                    ax8.set_xticklabels(_tick_labels8, rotation=30, fontsize=8)
                else:
                    ax8.text(0.5, 0.5, "资金流仅个股可用 (tushare moneyflow)",
                             ha="center", va="center", fontsize=11, transform=ax8.transAxes,
                             color="#9E9E9E")
                    ax8.set_title("📈 资金趋势 vs 价格背离", fontsize=11, fontweight="bold")

                # 总标题
                fig.suptitle(f"🕸️ {label_text} — 多维形态可视化",
                             fontsize=13, fontweight="bold", y=0.98)

                # 渲染到 Tk
                canvas = FigureCanvasTkAgg(fig, master=tab3)
                canvas.draw()
                canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
                print(f"[📊index_pattern] ✅ Tab3 多维图表渲染完成", flush=True)
            except Exception as _e3:
                import traceback; traceback.print_exc()
                print(f"[📊index_pattern] ❌ Tab3 渲染失败: {_e3}", flush=True)

            # 🆕 Tab4: 明日走势分析
            try:
                print(f"[📊index_pattern] 🎯 Tab4 开始渲染...", flush=True)

                # 清理旧
                for _w in tab4.winfo_children():
                    _w.destroy()

                # ── 1. 今日状态卡片 (顶部, 3列) ──
                today = df.iloc[-1]
                today_pat = str(today.get("pattern", "—"))
                today_pct = float(today.get("body_pct", 0))
                today_gap = float(today.get("gap_pct", 0))
                today_vol = float(today.get("volume", 0)) if "volume" in df.columns else 0
                vol_ma60 = df["volume"].tail(60).mean() if "volume" in df.columns else 1
                vol_ratio = today_vol / vol_ma60 if vol_ma60 and today_vol else 1.0
                today_vi = str(today.get("vs_index", "—"))
                today_idx_pat = str(today.get("index_pattern", "—"))
                today_rel = today.get("rel_pct", None)

                # 计算当前 MA 多空
                closes_now = df["close"].values.astype(float)
                ma20_now = np.mean(closes_now[-20:])
                ma60_now = np.mean(closes_now[-60:])
                price_now = closes_now[-1]
                if price_now > ma20_now > ma60_now:
                    ma_state = "🟢 多头排列"
                elif price_now < ma20_now < ma60_now:
                    ma_state = "🔴 空头排列"
                elif price_now > ma60_now and price_now < ma20_now:
                    ma_state = "🔄 回踩期"
                else:
                    ma_state = "🔄 反弹期"

                cards4 = tk.Frame(tab4, bg="#F8FAFC")
                cards4.pack(fill=tk.X, padx=8, pady=(8, 4))

                def _today_card(parent, title, value, color="#2196F3", sub=""):
                    f = tk.Frame(parent, bg="white", relief="solid", bd=1)
                    f.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=4)
                    tk.Label(f, text=title, bg="white", fg="#757575",
                             font=("", 9)).pack(pady=(6, 0))
                    tk.Label(f, text=value, bg="white", fg=color,
                             font=("", 14, "bold")).pack()
                    if sub:
                        tk.Label(f, text=sub, bg="white", fg="#9E9E9E",
                                 font=("", 8)).pack(pady=(0, 6))

                _today_card(cards4, "今日走势形态", today_pat,
                           color="#2E7D32" if "🟢" in today_pat else "#C62828",
                           sub=f"gap {today_gap:+.2f}% | body {today_pct:+.2f}%")
                _today_card(cards4, "量能对比",
                           f"{vol_ratio:.1f}× 60日均量",
                           color="#F57F17",
                           sub="放量" if vol_ratio > 1.3 else ("缩量" if vol_ratio < 0.7 else "平量"))
                _today_card(cards4, "大盘形态",
                           today_idx_pat,
                           sub=f"vs: {today_vi}")
                _today_card(cards4, "MA多空", ma_state,
                           color="#1565C0",
                           sub=f"价{price_now:.0f} / MA20={ma20_now:.0f} / MA60={ma60_now:.0f}")

                # ── 2. 预测结果区 ──
                pred_fr = tk.LabelFrame(tab4, text="🎯 明日走势预测 (多因子加权)",
                                        bg="#F8FAFC", fg="#1565C0",
                                        font=("", 11, "bold"))
                pred_fr.pack(fill=tk.BOTH, expand=False, padx=8, pady=6)

                # 后台线程跑预测 (可能要几秒)
                import threading as _th
                import queue as _q4
                _q4 = _q4.Queue()

                def _pred_worker():
                    try:
                        from ui.tab_index_pattern import predict_next_day_pattern
                        _res = predict_next_day_pattern(df,
                                                        code=current_code_for_pred, app=app)
                        _q4.put(("ok", _res))
                    except Exception as _e:
                        import traceback; traceback.print_exc()
                        _q4.put(("err", str(_e)))

                # 先显示 loading
                loading_lbl = tk.Label(pred_fr, text="⏳ 多因子计算中... (大数法则 + MA位置 + 量能 + 动量 + 情绪)",
                                       bg="#F8FAFC", fg="#757575",
                                       font=("", 10))
                loading_lbl.pack(pady=10)

                # 启动后台
                current_code_for_pred = None
                try:
                    for _it in all_items:
                        if f"🆕 当前K线" in _it or str(default_code or "") and f"({default_code})" in _it:
                            _c = _it.split("(")[-1].rstrip(")")
                            if _c.isdigit() and len(_c) == 6:
                                current_code_for_pred = _c
                                break
                except Exception:
                    pass
                if not current_code_for_pred:
                    current_code_for_pred = "000001"

                _th.Thread(target=_pred_worker, daemon=True).start()

                def _poll_pred():
                    try:
                        while True:
                            _msg = _q4.get_nowait()
                            for _c in pred_fr.winfo_children():
                                _c.destroy()

                            if _msg[0] == "err":
                                tk.Label(pred_fr, text=f"❌ 预测失败: {_msg[1]}",
                                         bg="#F8FAFC", fg="#C62828",
                                         font=("", 10)).pack(pady=10)
                                break

                            res = _msg[1]
                            if not res.get("ok", True) and "error" in res:
                                tk.Label(pred_fr, text=f"⚠️ {res['error']}",
                                         bg="#F8FAFC", fg="#F57F17",
                                         font=("", 10)).pack(pady=10)
                                break

                            best = res.get("best", "")
                            conf = res.get("confidence", "低")
                            probs_raw = res.get("probs", [])
                            factors = res.get("factor_contrib", {})
                            ts = res.get("today_state", {})

                            if not probs_raw:
                                tk.Label(pred_fr, text="⚠️ 预测数据为空",
                                         bg="#F8FAFC", fg="#F57F17",
                                         font=("", 10)).pack(pady=10)
                                break

                            # probs → dict
                            probs = dict(probs_raw) if isinstance(probs_raw, list) else probs_raw
                            total_p = sum(probs.values()) or 1
                            max_p = max(probs.values()) or 1

                            # 上涨概率 = 所有绿形态之和 / 总和 (归一化!)
                            up_prob_raw = sum(v for k, v in probs.items() if "🟢" in k)
                            up_prob = up_prob_raw / total_p  # 归一到 [0,1]

                            # ── 1. 综合判定卡 ──
                            concl_fr = tk.Frame(pred_fr, bg="#E3F2FD", relief="solid", bd=1)
                            concl_fr.pack(fill=tk.X, padx=8, pady=(6, 4))
                            tk.Label(concl_fr, text="🎯 明日走势综合判定", bg="#1565C0",
                                     fg="white", font=("", 11, "bold")).pack(fill=tk.X, padx=6, pady=4)

                            v_color = "#2E7D32" if "🟢" in best else ("#C62828" if "🔴" in best else "#1565C0")
                            verdict_line = f"最可能形态: {best}    |    置信度: {conf}"
                            tk.Label(concl_fr, text=verdict_line, bg="#E3F2FD", fg=v_color,
                                     font=("", 15, "bold")).pack(anchor="w", padx=10, pady=3)

                            # 操作建议 (根据 best + conf + today_state)
                            sent_up = ts.get("sentiment_up", 0.5) if isinstance(ts, dict) else 0.5
                            vol_b = ts.get("vol_bucket", "") if isinstance(ts, dict) else ""
                            mom_b = ts.get("mom_bucket", "") if isinstance(ts, dict) else ""

                            if "🟢" in best and conf in ("高", "中高"):
                                action = f"✅ 明日偏多, 可考虑低吸或持仓待涨"
                            elif "🔴" in best and conf in ("高", "中高"):
                                action = f"⚠️ 明日偏空, 建议减仓或观望"
                            elif "🟢" in best:
                                action = f"🔶 概率偏多但置信度一般, 轻仓试探"
                            elif "🔴" in best:
                                action = f"🔶 概率偏空但置信度一般, 谨慎操作"
                            else:
                                action = f"➖ 震荡概率大, 观望为主"

                            tk.Label(concl_fr, text=f"📈 上涨概率: {up_prob*100:.1f}%    |    💡 {action}",
                                     bg="#E3F2FD", fg="#6A1B9A",
                                     font=("", 10, "bold")).pack(anchor="w", padx=10, pady=(0, 6))

                            # ── 2. 明日形态概率横条 ──
                            grid_fr = tk.Frame(pred_fr, bg="#F8FAFC")
                            grid_fr.pack(fill=tk.X, padx=8, pady=4)
                            tk.Label(grid_fr, text="📊 明日 6 种形态概率分布:", bg="#F8FAFC",
                                     fg="#333", font=("", 10, "bold")).pack(anchor="w")

                            for pk, pv in sorted(probs.items(), key=lambda x: -x[1]):
                                pct = pv / total_p * 100
                                bar_w = int(pv / max_p * 350)
                                color = "#2E7D32" if "🟢" in pk else "#C62828"
                                row = tk.Frame(grid_fr, bg="#F8FAFC")
                                row.pack(fill=tk.X, pady=1)
                                tk.Label(row, text=f"{pk[:9]}", bg="#F8FAFC", width=11,
                                         anchor="w", font=("", 9)).pack(side=tk.LEFT)
                                bar = tk.Frame(row, bg=color, width=max(4, bar_w), height=14)
                                bar.pack(side=tk.LEFT)
                                tk.Label(row, text=f"  {pct:.1f}%", bg="#F8FAFC", width=7,
                                         anchor="e", font=("", 9, "bold"), fg=color).pack(side=tk.LEFT)

                            # ── 3. 多因子贡献 (哪个因子推哪个方向) ──
                            factor_fr = tk.LabelFrame(pred_fr, text="📚 5 因子贡献分析",
                                                      bg="#F8FAFC", fg="#6A1B9A",
                                                      font=("", 10, "bold"))
                            factor_fr.pack(fill=tk.X, padx=8, pady=6)

                            factor_desc = {
                                "①大数法则": "该形态在历史同位置出现频率 (基础概率)",
                                "②指数位置": "当前股价在 MA20/MA60 的相对位置影响",
                                "③量能": "今日量能 vs 60 日均量 (放量=趋势确认)",
                                "④动量": "最近 5 日涨跌动量 (惯性延续)",
                                "⑤情绪": "市场整体情绪/连板高度对次日的传导",
                            }

                            for fname, fscores in factors.items():
                                top_p = max(fscores, key=fscores.get)
                                top_v = fscores[top_p] * 100
                                top_color = "#2E7D32" if "🟢" in top_p else "#C62828"
                                # 计算这个因子的看涨倾向 (绿 - 红)
                                green_sum = sum(v for k, v in fscores.items() if "🟢" in k)
                                red_sum = sum(v for k, v in fscores.items() if "🔴" in k)
                                bias = green_sum - red_sum
                                bias_txt = "🟢偏多" if bias > 0.01 else ("🔴偏空" if bias < -0.01 else "⚪中性")
                                bias_color = "#2E7D32" if bias > 0 else ("#C62828" if bias < 0 else "#757575")

                                row2 = tk.Frame(factor_fr, bg="#F8FAFC")
                                row2.pack(fill=tk.X, padx=6, pady=1)
                                tk.Label(row2, text=f"{fname}", bg="#F8FAFC", width=10,
                                         anchor="w", font=("", 9, "bold")).pack(side=tk.LEFT)
                                tk.Label(row2, text=f"最倾向: {top_p[:9]} ({top_v:.1f}%)", bg="#F8FAFC",
                                         fg=top_color, font=("", 9)).pack(side=tk.LEFT, padx=(4, 8))
                                tk.Label(row2, text=bias_txt, bg="#F8FAFC", fg=bias_color,
                                         font=("", 9, "bold")).pack(side=tk.LEFT)

                            # ── 4. 历史同形态次日查表 ──
                            table_fr = tk.Frame(pred_fr, bg="#F8FAFC")
                            table_fr.pack(fill=tk.X, padx=8, pady=4)
                            tk.Label(table_fr, text="📋 历史上「今日形态」的次日表现:",
                                     bg="#F8FAFC", fg="#333", font=("", 10, "bold")).pack(anchor="w")
                            _nd2 = stats["pattern_next_day"].get(today_pat, {})
                            if _nd2:
                                _ur = _nd2.get("up_rate", 0) * 100
                                _avg = _nd2.get("avg_next_pct", 0) * 100
                                _cnt = _nd2.get("count", 0)
                                tk.Label(table_fr,
                                         text=f"  {today_pat[:10]} → 次日涨概率 {_ur:.0f}% | 平均 {_avg:+.2f}% | 样本 {_cnt} 次",
                                         bg="#F8FAFC", fg="#1565C0", font=("", 9, "bold")).pack(anchor="w", padx=4)

                            # ── 5. vs 大盘 历史次日查表 ──
                            if "vs_index" in df.columns and today_vi not in ("—", ""):
                                vi_table_fr = tk.Frame(pred_fr, bg="#F8FAFC")
                                vi_table_fr.pack(fill=tk.X, padx=8, pady=4)
                                tk.Label(vi_table_fr,
                                         text=f"🔥 历史上「今日 vs大盘: {today_vi}」的次日表现:",
                                         bg="#F8FAFC", fg="#333", font=("", 10, "bold")).pack(anchor="w")
                                same_vi = df[df["vs_index"] == today_vi].dropna(subset=["next_pct"])
                                if len(same_vi) >= 3:
                                    vi_up = (same_vi["next_pct"] > 0).mean() * 100
                                    vi_avg = same_vi["next_pct"].mean() * 100
                                    tk.Label(vi_table_fr,
                                             text=f"  {len(same_vi)} 次样本 → 次日涨概率 {vi_up:.0f}% | 平均 {vi_avg:+.2f}%",
                                             bg="#F8FAFC", fg="#F57F17", font=("", 9, "bold")).pack(anchor="w", padx=4)
                                else:
                                    tk.Label(vi_table_fr,
                                             text=f"  样本不足 ({len(same_vi)} 次, 需要 ≥3)",
                                             bg="#F8FAFC", fg="#9E9E9E", font=("", 9)).pack(anchor="w", padx=4)

                            # ── 6. 今日状态速览 (辅助判断) ──
                            ts_fr = tk.LabelFrame(pred_fr, text="📉 今日状态 (辅助判断)",
                                                  bg="#F8FAFC", fg="#37474F",
                                                  font=("", 10, "bold"))
                            ts_fr.pack(fill=tk.X, padx=8, pady=6)
                            if isinstance(ts, dict):
                                row3 = tk.Frame(ts_fr, bg="#F8FAFC")
                                row3.pack(fill=tk.X, padx=6, pady=3)
                                tk.Label(row3, text=f"位置: {ts.get('pos_bucket','—')}  ", bg="#F8FAFC",
                                         font=("", 9)).pack(side=tk.LEFT)
                                tk.Label(row3, text=f"量能: {ts.get('vol_bucket','—')} (×{ts.get('vol_ratio',0):.1f})  ",
                                         bg="#F8FAFC", font=("", 9)).pack(side=tk.LEFT)
                                tk.Label(row3, text=f"动量: {ts.get('mom_bucket','—')}  ", bg="#F8FAFC",
                                         font=("", 9)).pack(side=tk.LEFT)
                                sent = ts.get("sentiment_up", 0.5)
                                tk.Label(row3,
                                         text=f"情绪: {sent:.0%}看多",
                                         bg="#F8FAFC",
                                         fg="#2E7D32" if sent > 0.5 else "#C62828",
                                         font=("", 9, "bold")).pack(side=tk.LEFT)

                            print(f"[📊index_pattern] ✅ Tab4 明日走势渲染完成", flush=True)
                            break
                    except Exception:
                        try:
                            win.after(120, _poll_pred)
                        except Exception:
                            pass
                        return

                win.after(100, _poll_pred)

            except Exception as _e4:
                import traceback; traceback.print_exc()
                print(f"[📊index_pattern] ❌ Tab4 渲染失败: {_e4}", flush=True)

            # ── 🆕 Tab6: 🦅 大奇迹日预警 ──
            try:
                for _w in tab6.winfo_children(): _w.destroy()
                md = miracle_data or {}

                # 顶部标题 + 今日预警卡片
                t6_top = tk.Frame(tab6, bg="#FFF3E0")
                t6_top.pack(fill=tk.X, padx=8, pady=(8, 4))
                tk.Label(t6_top, text="🦅 大奇迹日早盘预警系统", bg="#FFF3E0", fg="#E65100",
                         font=("", 13, "bold")).pack(side=tk.LEFT)
                tk.Label(t6_top, text="  (基于5minK线早盘特征 vs 历史奇迹日阈值对比)",
                         bg="#FFF3E0", fg="#BF360C", font=("", 9)).pack(side=tk.LEFT)

                # 今日预警分卡片 (水平排列)
                today_scores = md.get("today_scores", [])
                if today_scores:
                    score_fr = tk.Frame(tab6, bg="#FFF3E0")
                    score_fr.pack(fill=tk.X, padx=8, pady=4)
                    tk.Label(score_fr, text="📊 今日早盘特征 vs 历史奇迹日阈值:",
                             bg="#FFF3E0", fg="#E65100", font=("", 10, "bold")).pack(anchor="w", pady=(0,4))
                    row_sc = tk.Frame(score_fr, bg="#FFF3E0")
                    row_sc.pack(fill=tk.X)
                    for _ts in today_scores:
                        _nm = _ts.get("index", "?")
                        _f = _ts.get("features", {})
                        _sc = _f.get("miracle_score", 0)
                        if _sc >= 70: _sc_col = "#2E7D32"; _sc_txt = "🦅奇迹"
                        elif _sc >= 50: _sc_col = "#1565C0"; _sc_txt = "⚡强势"
                        elif _sc >= 30: _sc_col = "#F57F17"; _sc_txt = "🔄一般"
                        else: _sc_col = "#9E9E9E"; _sc_txt = "🐢弱"
                        _card = tk.Frame(row_sc, bg="white", relief="solid", bd=1)
                        _card.pack(side=tk.LEFT, padx=4, pady=2, expand=True, fill=tk.X)
                        tk.Label(_card, text=_nm, bg="white", font=("", 9, "bold")).pack(anchor="center", pady=(3,0))
                        tk.Label(_card, text=f"{_sc}/100 [{_sc_txt}]", bg="white", fg=_sc_col,
                                 font=("", 11, "bold")).pack(anchor="center")
                        # 前15分
                        _f3 = _f.get("f3_chg", 0); _f3b = _f.get("f3_bull", 0)
                        tk.Label(_card, text=f"前15分: {_f3:+.2f}% 阳{_f3b}/3", bg="white",
                                 font=("", 8)).pack(anchor="center")
                        tk.Label(_card, text=f"前30分: {_f.get('fh_chg',0):+.2f}%", bg="white",
                                 font=("", 8)).pack(anchor="center")
                else:
                    tk.Label(tab6, text="⚠️ 今日分时数据不足 (需盘中刷新)",
                             bg="#FFF3E0", fg="#BF360C", font=("", 10)).pack(pady=10)

                # 历史大奇迹日图谱 (matplotlib)
                try:
                    from matplotlib.figure import Figure
                    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
                    import matplotlib.pyplot as plt
                    fig6 = Figure(figsize=(14, 7), dpi=100, facecolor="#FFF3E0")
                    n_idx = len(md.get("miracle_days", []))
                    if n_idx > 0:
                        cols = min(3, n_idx); rows = (n_idx + cols - 1) // cols
                        gs6 = fig6.add_gridspec(rows, cols, hspace=0.5, wspace=0.35)
                        for _i, _md_idx in enumerate(md.get("miracle_days", [])):
                            _nm2 = _md_idx.get("index", "?")
                            _days = _md_idx.get("days", [])
                            ax6 = fig6.add_subplot(gs6[_i // cols, _i % cols])
                            if _days:
                                # 柱状图: 历史奇迹日全天涨幅
                                _labels = [str(d["date"])[5:] for d in _days[:10]]
                                _vals = [d["day_chg"] for d in _days[:10]]
                                _colors = ["#C62828" if v >= 10 else "#E65100" if v >= 5 else "#F57F17" for v in _vals]
                                ax6.bar(_labels, _vals, color=_colors, edgecolor="white", linewidth=0.5)
                                ax6.axhline(3, color="gray", ls="--", lw=0.5, label="阈值3%")
                                ax6.set_title(f"{_nm2} ({len(_days)}次奇迹)", fontsize=9, fontweight="bold")
                                ax6.set_ylabel("全天涨幅%", fontsize=8)
                                ax6.tick_params(axis="x", rotation=45, labelsize=7)
                                ax6.legend(fontsize=7)
                                ax6.grid(True, alpha=0.3, axis="y")
                                # 标注最高分
                                for _b, _v in zip(ax6.patches, _vals):
                                    ax6.text(_b.get_x()+_b.get_width()/2, _v, f"{_v:.1f}%",
                                            ha="center", va="bottom", fontsize=7)
                            else:
                                ax6.text(0.5, 0.5, "暂无奇迹日\n(全天≥3%)",
                                         ha="center", va="center", fontsize=9, transform=ax6.transAxes)
                                ax6.set_title(_nm2, fontsize=9, fontweight="bold")
                        fig6.suptitle("🦅 历史大奇迹日图谱 (全天涨幅≥3%)", fontsize=12, fontweight="bold", color="#E65100")
                    else:
                        fig6.text(0.5, 0.5, "暂无足够5分钟K线数据",
                                  ha="center", va="center", fontsize=12, color="#9E9E9E",
                                  transform=fig6.transAxes)

                    canvas6 = FigureCanvasTkAgg(fig6, master=tab6)
                    canvas6.draw()
                    canvas6.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
                except Exception as _e6f:
                    print(f"[📊index_pattern] Tab6 图表渲染失败: {_e6f}", flush=True)

                # ── 🆕 盘后回测命中率热力图 ──
                try:
                    hit_rate = md.get("hit_rate", {})
                    backtest = md.get("backtest", {})
                    if hit_rate:
                        hb_fr = tk.LabelFrame(tab6, text="📈 盘后回测: 各时刻信号命中率 (score≥50 → 预测奇迹日)",
                                              bg="#FFF3E0", fg="#BF360C", font=("", 10, "bold"))
                        hb_fr.pack(fill=tk.X, padx=8, pady=6)
                        cols_h = ("指数","时刻","样本数","TP真阳","FP假阳","FN漏报","精确率","召回率","F1")
                        from tkinter import ttk as _ttk2
                        hb_tv = _ttk2.Treeview(hb_fr, columns=cols_h, show="headings", height=min(6, len(hit_rate)*4+1))
                        for _col, _w in zip(cols_h, (100,70,70,60,60,60,70,70,70)):
                            hb_tv.heading(_col, text=_col); hb_tv.column(_col, width=_w, anchor="center")
                        for _nm2, _hits in hit_rate.items():
                            for _cut in ["9:45","10:00","10:30","11:30"]:
                                _h = _hits.get(_cut, {})
                                _tp = _h.get("tp",0); _fp = _h.get("fp",0); _fn = _h.get("fn",0); _tot = _h.get("total",0)
                                _prec = _tp/(_tp+_fp) if (_tp+_fp)>0 else 0
                                _rec = _tp/(_tp+_fn) if (_tp+_fn)>0 else 0
                                _f1 = 2*_prec*_rec/(_prec+_rec) if (_prec+_rec)>0 else 0
                                hb_tv.insert("", "end", values=(_nm2,_cut,_tot,_tp,_fp,_fn,f"{_prec:.1%}",f"{_rec:.1%}",f"{_f1:.1%}"))
                        hb_tv.pack(fill=tk.X, padx=4, pady=4)
                        # 奇迹日样本预测曲线 (matplotlib 小图)
                        bt_indices = [("科创50","sh000688"),("科创芯片ETF","sh588170"),("上证指数","sh000001")]
                        fig6b = Figure(figsize=(14, 5), dpi=100, facecolor="#FFF3E0")
                        gs6b = fig6b.add_gridspec(1, 3, wspace=0.35)
                        for _bi, (_bn, _bsym) in enumerate(bt_indices):
                            _ax = fig6b.add_subplot(gs6b[0, _bi])
                            _bt_data = backtest.get(_bn, [])
                            _miracle_rows = [r for r in _bt_data if r["is_miracle"]]
                            if _miracle_rows:
                                # 每个奇迹日画一条 打分-时间 曲线
                                import matplotlib.pyplot as plt2
                                for _d in sorted(set(r["date"] for r in _miracle_rows))[-8:]:
                                    _day_pts = sorted([r for r in _miracle_rows if r["date"] == _d], key=lambda x: x["cut_label"])
                                    _xs = [r["cut_label"] for r in _day_pts]
                                    _ys = [r["score"] for r in _day_pts]
                                    _final = _day_pts[0]["final_chg"]
                                    _ax.plot(_xs, _ys, marker="o", lw=1.2, label=f"{str(_d)[5:]}({_final:+.0f}%)")
                                _ax.axhline(50, color="gray", ls="--", lw=0.6, label="阈值50")
                                _ax.set_title(f"{_bn} 奇迹日打分曲线", fontsize=9, fontweight="bold")
                                _ax.set_ylabel("信号分 (0-100)", fontsize=8)
                                _ax.set_ylim(0, 100)
                                _ax.legend(fontsize=6, loc="upper left")
                                _ax.grid(True, alpha=0.3)
                            else:
                                _ax.text(0.5, 0.5, "无数据", ha="center", va="center", fontsize=10, transform=_ax.transAxes)
                                _ax.set_title(_bn, fontsize=9)
                        fig6b.suptitle("🕐 盘后回测: 历史奇迹日早盘信号打分曲线 (越早上50分=可入场)", fontsize=11, fontweight="bold", color="#E65100")
                        canvas6b = FigureCanvasTkAgg(fig6b, master=tab6)
                        canvas6b.draw()
                        canvas6b.get_tk_widget().pack(fill=tk.BOTH, expand=False, height=280, padx=8, pady=(0,6))
                except Exception as _ebt:
                    print(f"[📊index_pattern] Tab6 回测渲染失败: {_ebt}", flush=True)

                # ── 🆕 舆情分析面板 (情感打分 + 热词 + 热门板块) ──
                try:
                    sentiment = md.get("sentiment", {})
                    sent_fr = tk.LabelFrame(tab6, text="📰 舆情分析 (东方财富+百度热搜+热门板块)",
                                            bg="#FFF3E0", fg="#1565C0", font=("", 10, "bold"))
                    sent_fr.pack(fill=tk.X, padx=8, pady=(0, 6))

                    # 情感打分卡片
                    sent_cards = tk.Frame(sent_fr, bg="#FFF3E0")
                    sent_cards.pack(fill=tk.X, padx=4, pady=4)
                    for _sn, _snt in sentiment.items():
                        _sum = _snt.get("summary", {})
                        _sc = _sum.get("score", 50); _trend = _sum.get("trend","中性")
                        _bc = _sum.get("bull_count",0); _bec = _sum.get("bear_count",0)
                        if _sc >= 65: _sc_col = "#2E7D32"; _sc_txt = "多偏🔥"
                        elif _sc <= 35: _sc_col = "#C62828"; _sc_txt = "空偏⚠️"
                        else: _sc_col = "#F57F17"; _sc_txt = "中性⚖️"
                        _card = tk.Frame(sent_cards, bg="white", relief="solid", bd=1)
                        _card.pack(side=tk.LEFT, padx=3, pady=2, expand=True, fill=tk.X)
                        tk.Label(_card, text=_sn, bg="white", font=("", 9, "bold")).pack(anchor="center", pady=(2,0))
                        tk.Label(_card, text=f"{_sc}/100 [{_sc_txt}]", bg="white", fg=_sc_col, font=("", 11, "bold")).pack(anchor="center")
                        tk.Label(_card, text=f"多关键词={_bc} 空关键词={_bec}", bg="white", font=("", 8)).pack(anchor="center")
                        # 奇迹日相关关键词
                        _mr = _sum.get("miracle_related", [])
                        if _mr:
                            _mr_txt = " | ".join(sorted(set(h[1] for h in _mr))[:5])
                            tk.Label(_card, text=f"🦅奇迹关键词: {_mr_txt}", bg="white", fg="#E65100", font=("", 8)).pack(anchor="center")

                    # 热门板块 Top5
                    hp_list = []
                    for _sn, _snt in sentiment.items():
                        for _pl in _snt.get("hot_plates", [])[:5]:
                            hp_list.append(_pl)
                    if hp_list:
                        hp_fr = tk.Frame(sent_fr, bg="#FFF3E0")
                        hp_fr.pack(fill=tk.X, padx=4, pady=(0,4))
                        tk.Label(hp_fr, text="🔥 今日热门板块 (涨幅前5):", bg="#FFF3E0", fg="#E65100", font=("", 9, "bold")).pack(anchor="w")
                        hp_row = tk.Frame(hp_fr, bg="#FFF3E0")
                        hp_row.pack(fill=tk.X, pady=2)
                        for _pl in hp_list[:5]:
                            _pn = _pl.get("板块名称","?"); _pp = _pl.get("涨跌幅",0); _pls = _pl.get("领涨股票","?")
                            _col = "#C62828" if _pp > 0 else "#388E3C" if _pp < 0 else "#333"
                            _c = tk.Frame(hp_row, bg="white", relief="solid", bd=1)
                            _c.pack(side=tk.LEFT, padx=3, pady=2, expand=True, fill=tk.X)
                            tk.Label(_c, text=f"🔥 {_pn}", bg="white", font=("", 9, "bold")).pack(anchor="center", pady=(2,0))
                            tk.Label(_c, text=f"{_pp:+.2f}%", bg="white", fg=_col, font=("", 10, "bold")).pack(anchor="center")
                            tk.Label(_c, text=f"领涨: {_pls}", bg="white", font=("", 8)).pack(anchor="center")

                    # 全球要闻最近10条 (滚动列表)
                    gnews_list = []
                    for _sn, _snt in sentiment.items():
                        for _gn in _snt.get("global_news", [])[:15]:
                            gnews_list.append(_gn)
                    if gnews_list:
                        gnews_fr = tk.LabelFrame(sent_fr, text="📰 全球财经要闻 (滚动)", bg="#FFF3E0", fg="#1565C0", font=("", 9))
                        gnews_fr.pack(fill=tk.X, padx=4, pady=(0,4))
                        from tkinter import scrolledtext as _st2
                        gnews_txt = _st2.ScrolledText(gnews_fr, height=5, font=("", 9), wrap="word", bg="white")
                        gnews_txt.pack(fill=tk.X, padx=2, pady=2)
                        for _gn in gnews_list[:20]:
                            _tm = str(_gn.get("time",""))[-8:]; _tt = str(_gn.get("title",""))[:80]
                            gnews_txt.insert("end", f"  [{_tm}] {_tt}\n")
                        gnews_txt.config(state="disabled")
                except Exception as _es6:
                    print(f"[📊index_pattern] Tab6 舆情渲染失败: {_es6}", flush=True)

                # 阈值参考 + 使用说明
                tip_fr = tk.Frame(tab6, bg="#FFF3E0")
                tip_fr.pack(fill=tk.X, padx=8, pady=(0, 6))
                tips = [
                    "💡 使用指南:",
                    "   1️⃣ 盘后: 点指数形态按钮→选科创50/科创芯片ETF→🦅奇迹日预警 Tab",
                    "      看 盘后回测曲线: 历史奇迹日在 10:00 前能打多少分 → 越高越早识别",
                    "   2️⃣ 盘中: 9:35/10:00/10:30 分别点击统计, 观察今日评分是否上升至 50+",
                    "      → 科创系评分 ≥ 50 + 舆情多偏 = 大概率奇迹日, 不要执行祖训'高开就走'!",
                    "   3️⃣ 舆情面板: 奇迹日关键词(暴涨/大涨/拉升/涨停)出现 + 热门板块匹配 = 催化剂已到位",
                    "⚠️ 注意: 阈值基于近2个月历史, 仅供参考, 不构成投资建议!",
                ]
                for _t in tips:
                    _fg = "#BF360C" if _t.startswith("⚠️") else "#1565C0" if "盘后" in _t or "盘中" in _t else "#5D4037"
                    tk.Label(tip_fr, text=_t, bg="#FFF3E0", fg=_fg,
                             font=("", 9), anchor="w").pack(fill=tk.X)

                print(f"[📊index_pattern] ✅ Tab6 奇迹日预警渲染完成", flush=True)
            except Exception as _e6:
                import traceback; traceback.print_exc()
                print(f"[📊index_pattern] ❌ Tab6 渲染失败: {_e6}", flush=True)

        except Exception as _e:
            import traceback; traceback.print_exc()
            print(f"[📊index_pattern] ❌ 渲染总流程失败: {_e}", flush=True)

    def _poll():
        try:
            while True:
                msg = _q.get_nowait()
                print(f"[📊index_pattern] _poll 收到 msg[0]={msg[0]}", flush=True)
                if msg[0] == "progress":
                    # 兼容两参数 ("progress", msg) 和三参数 ("progress", pct, msg)
                    if len(msg) >= 3:
                        prog_var.set(float(msg[1]))
                        status_var.set(f"[{msg[1]}%] {msg[2]}")
                    else:
                        status_var.set(msg[1])
                elif msg[0] == "done":
                    prog_var.set(100)
                    df, stats, label = msg[1], msg[2], msg[3]
                    miracle_data = msg[4] if len(msg) > 4 else {}
                    print(f"[📊index_pattern] ✅ done: df={len(df)}行, label={label}", flush=True)
                    _predict_store["df"] = df.copy()  # 🆕 存推断用 df
                    try:
                        if "(" in label and label.endswith(")"):
                            _predict_store["name"] = label.rsplit("(", 1)[0]
                            _predict_store["code"] = label.rsplit("(", 1)[1][:-1]
                    except Exception:
                        pass
                    _render_complete(df, stats, label, miracle_data)
                    analyze_btn.config(state="normal")
                    return
                elif msg[0] == "error":
                    prog_var.set(0)
                    print(f"[📊index_pattern] ❌ error: {msg[1]}", flush=True)
                    status_var.set(f"❌ {msg[1]}")
                    analyze_btn.config(state="normal"); predict_btn.config(state="normal")
                    return
                elif msg[0] == "predict_done":
                    result = msg[1]
                    print(f"[📊index_pattern] 🔮 predict_done: best={result.get('best')}", flush=True)
                    predict_btn.config(state="normal")
                    status_var.set("🔮 推断完成")
                    _show_predict_result(result)
                    return
                elif msg[0] == "predict_error":
                    print(f"[📊index_pattern] ❌ predict_error: {msg[1]}", flush=True)
                    predict_btn.config(state="normal")
                    status_var.set(f"❌ 推断失败: {msg[1]}")
                    return
                elif msg[0] == "review_done":
                    result = msg[1]
                    print(f"[📊index_pattern] 🔙 review_done: hit_top1={result.get('hit_top1')}", flush=True)
                    review_btn.config(state="normal")
                    status_var.set("🔙 回看完成")
                    _show_review_result(result)
                    return
                elif msg[0] == "review_error":
                    print(f"[📊index_pattern] ❌ review_error: {msg[1]}", flush=True)
                    review_btn.config(state="normal")
                    status_var.set(f"❌ 回看失败: {msg[1]}")
                    return
        except _queue.Empty:
            try:
                if win.winfo_exists():
                    win.after(150, _poll)
                else:
                    print("[📊index_pattern] win 已销毁, 停止轮询", flush=True)
            except RuntimeError as _re:
                print(f"[📊index_pattern] ⚠️ main loop 未就绪: {_re}", flush=True)
                try:
                    win.after(500, _poll)
                except Exception:
                    pass

    def _auto_detect_kind(code):
        """根据代码自动判断类型 (先查预设, 再 fallback)"""
        code = str(code).strip()
        # 1️⃣ 先查预设列表 — 这才是最准的
        for _name, _c, _kind in INDEX_PRESETS + ETF_PRESETS:
            if _c == code:
                return _kind
        # 2️⃣ 硬编码指数代码 (防止预设没覆盖)
        INDEX_HARD = {"000001", "000300", "000905", "000852", "000688",
                      "399001", "399006", "399005", "399016", "399300",
                      "899050"}
        if code in INDEX_HARD:
            return "index"
        # 3️⃣ 纯 startswith 兜底 (深市个股 000xxx 要排除!)
        if code.startswith("399") or code.startswith("899"):
            return "index"
        # ETF: 51/52 (沪) 58 (科创) → 51xxxx 52xxxx 58xxxx
        if code.startswith(("51", "52", "58")) and len(code) == 6:
            return "etf"
        # 深市 ETF: 15/16 → 15xxxx 16xxxx
        if code.startswith(("15", "16")) and len(code) == 6:
            return "etf"
        # 个股: 60/68 (沪) 00/30/001 (深) 都算
        return "stock"

    # 模块级名字→代码缓存 (后台填充)
    _name_code_cache = {}
    _name_code_loaded = False

    def _ensure_name_cache():
        """首次调用时从 AKShare 拉全量名字映射 (东方财富 → 新浪 → 本地缓存文件)"""
        nonlocal _name_code_loaded
        if _name_code_loaded:
            return
        import os as _os
        _cache_file = _os.path.expanduser("~/.stockyidong_name_cache.json")
        try:
            import akshare as ak
            import json as _json
            _loaded = False
            # 1️⃣ 东方财富
            try:
                df = ak.stock_zh_a_spot_em()
                for _, row in df.iterrows():
                    _name_code_cache[row["名称"]] = row["代码"]
                _loaded = True
            except Exception:
                pass
            # 2️⃣ 新浪兜底 (注意: 新浪代码带 sh/sz 前缀, 要 strip)
            if not _loaded:
                try:
                    df = ak.stock_zh_a_spot()
                    for _, row in df.iterrows():
                        _nm = row["名称"]; _cd = row["代码"]
                        # 去掉 sh/sz 前缀 (新浪独有)
                        if _cd.startswith(("sh", "sz", "SH", "SZ")) and len(_cd) == 8:
                            _cd = _cd[2:]
                        _name_code_cache[_nm] = _cd
                    _loaded = True
                    print(f"[📊index_pattern] ✅ 新浪兜底名字缓存: {len(_name_code_cache)} 个", flush=True)
                except Exception as _e_sina:
                    print(f"[📊index_pattern] ⚠️ 新浪名字缓存失败: {_e_sina}", flush=True)
            # 3️⃣ 本地 JSON 缓存文件 (上次成功的)
            if not _loaded and _os.path.exists(_cache_file):
                try:
                    with open(_cache_file) as _f:
                        _name_code_cache.update(_json.load(_f))
                    _loaded = True
                except Exception:
                    pass
            # 4️⃣ 还不行 → 从预设 + 硬编码常见名单
            if not _loaded:
                _fallback = {
                    "贵州茅台": "600519", "五粮液": "000858", "宁德时代": "300750",
                    "比亚迪": "002594", "中国平安": "601318", "招商银行": "600036",
                    "兴业银行": "601166", "伊利股份": "600887", "恒瑞医药": "600276",
                    "中信证券": "600030", "海康威视": "002415", "美的集团": "000333",
                    "格力电器": "000651", "腾讯控股": "00700", "阿里巴巴": "09988",
                    "科创50": "000688", "上证指数": "000001", "沪深300": "000300",
                    "深证成指": "399001", "创业板指": "399006", "中证500": "000905",
                    "中证1000": "000852", "科创50ETF": "588000", "沪深300ETF": "510300",
                    "创业板ETF": "159915", "上证指数ETF": "510050",
                    "京东方A": "000725", "中国中铁": "601390", "紫金矿业": "601899",
                    "中国石化": "600028", "中国石油": "601857", "中国人寿": "601628",
                    "中国银行": "601988", "工商银行": "601398", "农业银行": "601288",
                    "建设银行": "601939", "交通银行": "601328", "浦发银行": "600000",
                }
                _name_code_cache.update(_fallback)
                _loaded = True
            # 成功拉到就写 JSON 缓存
            if _loaded and len(_name_code_cache) > 100 and not _os.path.exists(_cache_file):
                try:
                    with open(_cache_file, "w") as _f:
                        _json.dump(_name_code_cache, _f, ensure_ascii=False)
                except Exception:
                    pass
            _name_code_loaded = True
        except Exception:
            pass

    def _lookup_code_by_name(name):
        """名字→代码 (精确→模糊)"""
        if not _name_code_loaded:
            _ensure_name_cache()
        if name in _name_code_cache:
            return _name_code_cache[name]  # 精确
        # 模糊: 名字包含或被包含
        for n, c in _name_code_cache.items():
            if name in n or n in name:
                return c
        return None

    def _parse_selection(sel_text):
        """
        解析用户输入 → (name, code, kind, need_akshare_lookup)
        支持格式:
          1. "🗂 指数 · 上证指数 (000001)"   — 带分类前缀的预设
          2. "上证指数 (000001)"             — 原始预设格式
          3. "💼 持仓 · 贵州茅台 (600519)"   — app注入的持仓/龙头/资讯
          4. "600519" 或 "贵州茅台 600519"    — 纯代码 / 名字+代码
          5. "贵州茅台"                      — 纯名字 (需AKShare查询)
        """
        sel = sel_text.strip()

        # 统一正则: 提取末尾的 "名称 (6位代码)" 格式
        # 允许前面有 emoji 和分类前缀
        m = re.search(r"(.+?)\s*\((\d{6})\)\s*$", sel)
        if m:
            full_name_with_prefix = m.group(1).strip()
            code = m.group(2)
            # 去掉前缀 emoji 和 "xxx · " 部分
            # 例: "💼 持仓 · 贵州茅台" → "贵州茅台"
            # 例: "🗂 指数 · 上证指数" → "上证指数"
            name = re.sub(r"^[^\s]*\s+[^\s]*\s*·\s*", "", full_name_with_prefix).strip()
            if not name:
                name = full_name_with_prefix

            # 判断 kind — 先看文本标签, 再 fallback 代码特征
            kind = "stock"  # 默认个股
            if "指数" in sel or "🗂" in sel and "指数" in sel:
                kind = "index"
            elif "ETF" in sel:
                kind = "etf"
            elif "个股" in sel or "💼" in sel or "🐉" in sel or "📰" in sel or "🔥" in sel:
                kind = "stock"
            else:
                # 没明确标签才看代码特征
                if code.startswith("399") or code.startswith("899") or code.startswith("000688"):
                    kind = "index"  # 深证/北证/科创50
                elif code.startswith("51") or code.startswith("52") or code.startswith("15") or code.startswith("16") or code.startswith("58"):
                    kind = "etf"
                # 000xxx / 600xxx / 300xxx / 688xxx 都是个股
                else:
                    # 最后查预设确认 (覆盖 000001 这种)
                    for n, c, k in INDEX_PRESETS + ETF_PRESETS:
                        if c == code:
                            kind = k; break
            return name, code, kind, False

        # 2) 纯6位代码
        cm = re.search(r"(\d{6})", sel)
        if cm:
            code = cm.group(1)
            name = sel.replace(code, "").strip(" ·-— \t") or f"标的{code}"
            t = type_var.get()
            if t == "自动":
                kind = _auto_detect_kind(code)
            elif t == "指数":
                kind = "index"
            elif t == "ETF":
                kind = "etf"
            else:
                kind = "stock"
            return name, code, kind, False

        # 3) 纯名字 → 需要 AKShare 查询
        return sel, None, type_var.get(), True

    def _refresh_kline(force=False):
        try:
            name, code, kind, _need = _parse_selection(combo_var.get())
            if code:
                kline_tab.show_stock(name or code, code, kind, force=force)
            else:
                kline_tab.set_status("请在标的框输入6位代码后刷新")
        except Exception as _e_k:
            import traceback as _tb
            _tb.print_exc()

    kline_tab.refresh_cb = lambda: _refresh_kline(force=True)

    # 🎡 指数走势方向盘：驾驶舱 + 类比日分时图 + 历史回溯
    def _open_wheel_ui():
        try:
            name_, code_, kind_, _need = _parse_selection(combo_var.get())
        except Exception as _e:
            status_var.set(f"⚠ 标的解析失败：{_e}")
            return
        if not code_:
            status_var.set("⚠ 请先在标的框选择/输入有 6 位代码的标的")
            return
        if kind_ not in ("index", "etf", "stock"):
            try:
                kind_ = _auto_detect_kind(code_)
            except Exception:
                kind_ = "stock"
        try:
            from ui.index_wheel import open_index_wheel
        except Exception:
            from src.ui.index_wheel import open_index_wheel
        try:
            open_index_wheel(win, code=code_, name=name_ or code_,
                             kind=kind_)
            status_var.set(f"🎡 已打开走势方向盘：{name_ or code_} ({code_})")
        except Exception as _e:
            import traceback as _tb
            _tb.print_exc()
            status_var.set(f"⚠ 打开走势方向盘失败：{_e}")

    wheel_btn.config(command=_open_wheel_ui)

    def _refresh_intra(force=False):
        try:
            name, code, kind, _need = _parse_selection(combo_var.get())
            if code:
                intraday_tab.show_stock(name or code, code, kind, force=force)
            else:
                intraday_tab.set_status("请在标的框输入6位代码后刷新")
        except Exception:
            import traceback as _tb
            _tb.print_exc()

    intraday_tab.refresh_cb = lambda: _refresh_intra(force=True)

    def _refresh_quant(force=False):
        try:
            name, code, kind, _need = _parse_selection(combo_var.get())
            if code:
                quant_tab.show_stock(name or code, code, kind, force=force)
            else:
                quant_tab.set_status("请在标的框输入6位代码后刷新")
        except Exception:
            import traceback as _tb
            _tb.print_exc()

    quant_tab.refresh_cb = lambda: _refresh_quant(force=True)

    def _refresh_carousel(force=False):
        try:
            name, code, kind, _need = _parse_selection(combo_var.get())
            if code:
                try:
                    _dates = sorted(getattr(intraday_tab, "hh_sel", set()) or [])
                except Exception:
                    _dates = []
                carousel_tab.set_analog_dates(_dates)
                carousel_tab.show_stock(name or code, code, kind, force=force)
            else:
                carousel_tab.set_status("请在标的框输入6位代码后刷新")
        except Exception:
            import traceback as _tb
            _tb.print_exc()

    carousel_tab.refresh_cb = lambda: _refresh_carousel(force=True)

    # ── 🖱 子 Tab 点击 → 立即更新该 Tab 数据 ──
    _tab_refresh = {}          # str(tab_frame) → (刷新函数, 最小间隔秒)
    _tab_last = {}

    def _register_refresh(tab_frame, fn, min_interval=20.0):
        try:
            _tab_refresh[str(tab_frame)] = (fn, float(min_interval))
        except Exception:
            pass

    def _refresh_tab(tab_frame, force=False):
        item = _tab_refresh.get(str(tab_frame))
        if not item:
            return
        fn, need_gap = item
        now = _time.time()
        prev = _tab_last.get(str(tab_frame), 0.0)
        if now - prev < 0.35:      # 0.35s 内重复触发直接忽略（TabChanged + 点击双触发）
            return
        if not force and need_gap > 0 and now - prev < need_gap:
            return
        _tab_last[str(tab_frame)] = now
        try:
            fn()
        except Exception:
            import traceback as _tb
            _tb.print_exc()

    def _on_view_tab(_e=None):
        try:
            cur = nb.select()
            if cur:
                _refresh_tab(cur)
        except Exception:
            pass

    # 4 个详情页 Tab: 切换即刷新 (数据层自带缓存)
    _register_refresh(tab_kline, lambda: _refresh_kline(force=False), 0)
    _register_refresh(tab_intra, lambda: _refresh_intra(force=False), 0)
    _register_refresh(tab_quant, lambda: _refresh_quant(force=False), 0)
    _register_refresh(tab_car, lambda: _refresh_carousel(force=False), 0)

    def _on_combo_change(_e=None):
        try:
            idx = nb.index(nb.select())
            if idx == nb.index(str(tab_kline)):
                _refresh_kline(force=True)
            elif idx == nb.index(str(tab_intra)):
                _refresh_intra(force=True)
            elif idx == nb.index(str(tab_car)):
                # 当前就停在走马灯时切换标的，必须立即刷新，否则会停留在上一只股票
                _refresh_carousel(force=True)
        except Exception:
            pass

    nb.bind("<<NotebookTabChanged>>", _on_view_tab)

    def _on_nb_click(_e=None):
        """点击「已选中」的子 Tab 时 ttk 不触发 TabChanged，这里补一次刷新"""
        try:
            cur_sel = nb.select()

            def _later():
                try:
                    if nb.select() == cur_sel:
                        _refresh_tab(cur_sel, force=True)
                except Exception:
                    pass
            win.after(220, _later)
        except Exception:
            pass

    nb.bind("<Button-1>", _on_nb_click, add="+")
    cb.bind("<<ComboboxSelected>>", _on_combo_change)
    cb.bind("<Return>", _on_combo_change)

    # 主统计（统计与建议/每日明细/多维可视化/明日走势/奇迹日预警）上次完成时间
    _stats_ref = {"ts": 0.0}

    def _on_analyze():
        print(f"[📊index_pattern] 🖱️ _on_analyze 被触发! analyze_btn state={analyze_btn.cget('state')}", flush=True)
        _stats_ref["ts"] = _time.time()
        # 若当前停留在走马灯，先确保它跟手输入的标的一致（手输后直接点开始分析时不会触发下拉事件）
        try:
            if nb.index(nb.select()) == nb.index(str(tab_car)):
                _refresh_carousel(force=False)
        except Exception:
            pass
        # 防重入: 已经在跑就忽略
        if analyze_btn.cget("state") == "disabled":
            print(f"[📊index_pattern] ⏭️ 防重入跳过", flush=True)
            return
        analyze_btn.config(state="disabled")

        # ⚠️ 关键修复: tk StringVar 不能在后台线程读!
        # 必须在主线程先全部读出来, 作为普通值传给 worker
        sel_text = combo_var.get()
        gap_th = float(gap_var.get())
        window_days = int(win_var.get().replace("天", ""))

        name, code, kind, need_lookup = _parse_selection(sel_text)

        if code is None and not need_lookup:
            status_var.set("❌ 无法识别标的")
            analyze_btn.config(state="normal"); return

        # ═══════════════════════════════════════════════════════════════
        # 🔵 辅助: 拉 sh000001 5min K线 → 每天 high_slot / low_slot
        # ═══════════════════════════════════════════════════════════════
        def _fetch_intraday_highlow_slots(days=120):
            """拉上证 5min K线, 计算近 N 天每天的高点/低点集中时段"""
            import time as _time
            import requests as _req, json as _j
            from datetime import datetime as _dt
            from collections import defaultdict
            url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh000001&scale=5&ma=no&datalen={days*48}"
            # 带重试 (3次)
            raw = None
            for attempt in range(3):
                try:
                    resp = _req.get(url, timeout=10)
                    resp.raise_for_status()
                    raw = _j.loads(resp.text)
                    break
                except Exception as _e_retry:
                    print(f"[📊index_pattern] 5min K线 第{attempt+1}次失败: {_e_retry}", flush=True)
                    if attempt < 2: _time.sleep(0.5)
            if not raw: return {}
            daily_bars = defaultdict(list)
            for bar in raw:
                day = bar["day"][:10]
                bar["_ts"] = _dt.strptime(bar["day"], "%Y-%m-%d %H:%M:%S")
                daily_bars[day].append(bar)
            slots_map = {}
            for day, bars in daily_bars.items():
                if len(bars) < 30: continue
                highs = [float(b["high"]) for b in bars]
                lows = [float(b["low"]) for b in bars]
                max_h_idx = highs.index(max(highs))
                min_l_idx = lows.index(min(lows))
                h_ts = bars[max_h_idx]["_ts"]; l_ts = bars[min_l_idx]["_ts"]
                def _slot(ts):
                    h, m = ts.hour, ts.minute
                    if h == 9: return "9:30-10:00"
                    elif h == 10 and m <= 30: return "10:00-10:30"
                    elif h == 10: return "10:30-11:00"
                    elif h == 11: return "11:00-11:30"
                    elif h == 13 and m <= 30: return "13:00-13:30"
                    elif h == 13: return "13:30-14:00"
                    elif h == 14 and m <= 30: return "14:00-14:30"
                    else: return "14:30-15:00"
                slots_map[day] = {
                    "high_slot": _slot(h_ts), "low_slot": _slot(l_ts),
                    "high_time": h_ts.strftime("%H:%M"), "low_time": l_ts.strftime("%H:%M"),
                }
            return slots_map

        def _worker():
            nonlocal name, code, kind
            try:
                # 3) 纯名字 → 后台查代码
                if need_lookup:
                    _q.put(("progress", 10, f"🔍 搜索「{name}」的股票代码..."))
                    found_code = _lookup_code_by_name(name)
                    if found_code is None:
                        _q.put(("error", f"找不到「{name}」的代码，请输入6位代码")); return
                    code = found_code
                    # 确定 kind (type_var 的值已经在 _parse_selection 里处理了)
                    _q.put(("progress", 15, f"✅ {name} → {code} ({kind})"))

                _q.put(("progress", 25, f"📥 拉取 {name}({code}) K 线..."))
                full_df = fetch_kline(code, kind=kind, days=300)
                if full_df is None or len(full_df) < 30:
                    _q.put(("error", f"{name}({code}) 数据不足")); return

                # 🆕 额外拉分钟级高低点时段
                _q.put(("progress", 35, "📥 拉分钟高低点时段 (sh000001 基准)..."))
                slots_map = {}
                try:
                    slots_map = _fetch_intraday_highlow_slots(days=120)
                    print(f"[📊index_pattern] ✅ 分钟高低点: {len(slots_map)} 天可用", flush=True)
                except Exception as _e_slot:
                    print(f"[📊index_pattern] ⚠️ 分钟高低点失败(不影响): {_e_slot}", flush=True)
                if slots_map:
                    full_df["_day_str"] = full_df["date"].astype(str).str[:10]
                    full_df["high_slot"] = full_df["_day_str"].map(lambda d: slots_map.get(d, {}).get("high_slot", "—"))
                    full_df["low_slot"] = full_df["_day_str"].map(lambda d: slots_map.get(d, {}).get("low_slot", "—"))
                    full_df["high_time"] = full_df["_day_str"].map(lambda d: slots_map.get(d, {}).get("high_time", ""))
                    full_df["low_time"] = full_df["_day_str"].map(lambda d: slots_map.get(d, {}).get("low_time", ""))
                    full_df.drop(columns=["_day_str"], inplace=True)

                # 🆕 拉上证指数大盘基准 + 合并对比
                _q.put(("progress", 50, "📥 拉大盘基准(上证 sh000001)..."))
                try:
                    idx_df = fetch_index_baseline(days=300)
                    if idx_df is not None and len(idx_df) >= 30:
                        full_df = add_index_compare(full_df, idx_df)
                        print(f"[📊index_pattern] ✅ 大盘对比已合并: {len(full_df)}行, vs_index 样例={full_df.get('vs_index', pd.Series(['—'])).iloc[-3:].tolist()}", flush=True)
                    else:
                        print(f"[📊index_pattern] ⚠️ 大盘基准数据不足, 跳过对比", flush=True)
                except Exception as _e_idx:
                    print(f"[📊index_pattern] ⚠️ 大盘对比失败(不影响主流程): {_e_idx}", flush=True)

                # ── 🆕 拉资金流 (个股用 individual_fund_flow, 指数用 market_fund_flow) ──
                _q.put(("progress", 65, "💰 拉资金流指标..."))
                print(f"[📊index_pattern] 资金流分支: kind={kind}, code={code}", flush=True)
                if kind == "stock":
                    # ── 个股: 先试 stock_individual_fund_flow (单位: 元), 再兜底 tushare ──
                    full_df["net_mf"] = 0.0; full_df["big_net"] = 0.0; full_df["mf_cumsum"] = 0.0
                    try:
                        _market = "sh" if code.startswith(("6","9","5")) else "sz"
                        _mf_ind = ak.stock_individual_fund_flow(stock=code, market=_market)
                        if _mf_ind is not None and len(_mf_ind) > 0:
                            _mf_ind["日期"] = pd.to_datetime(_mf_ind["日期"]).dt.strftime("%Y%m%d")
                            full_df["_td"] = pd.to_datetime(full_df["date"]).dt.strftime("%Y%m%d")
                            _m1 = dict(zip(_mf_ind["日期"], _mf_ind["主力净流入-净额"].astype(float)))
                            full_df["net_mf"] = full_df["_td"].map(_m1).fillna(0.0)
                            if "超大单净流入-净额" in _mf_ind.columns and "大单净流入-净额" in _mf_ind.columns:
                                _mf_ind["_big"] = (_mf_ind["超大单净流入-净额"].astype(float) + _mf_ind["大单净流入-净额"].astype(float))
                                _m2 = dict(zip(_mf_ind["日期"], _mf_ind["_big"]))
                                full_df["big_net"] = full_df["_td"].map(_m2).fillna(0.0)
                            full_df["mf_cumsum"] = full_df["net_mf"].cumsum()
                            full_df.drop(columns=["_td"], inplace=True)
                            _nz = int((full_df["net_mf"] != 0).sum())
                            _latest = full_df["net_mf"].iloc[-1]
                            print(f"[📊index_pattern] ✅ 个股资金流(individual): 非零={_nz}天, 最新={_latest/1e8:.3f}亿", flush=True)
                        else:
                            print(f"[📊index_pattern] ⚠️ individual_fund_flow 空, 兜底 tushare...", flush=True); raise Exception("empty")
                    except Exception as _e_stock:
                        # tushare 兜底
                        try:
                            import tushare as _ts_mf
                            from utils.config import TS_DEFAULT_TOKEN as _TOK
                            _pro_mf = None
                            if app is not None and getattr(app, "_ts_mf_init", False):
                                _pro_mf = app._ts_mf_pro
                            elif app is not None and getattr(app, "_ts_pro_init", False):
                                _pro_mf = app._ts_pro
                            else:
                                _ts_mf.set_token(_TOK); _pro_mf = _ts_mf.pro_api()
                            _ts_code_mf = code + (".SH" if code.startswith(("6","9","5")) else ".SZ" if code.startswith(("0","3","2")) else ".BJ")
                            _mf_df = _pro_mf.moneyflow(ts_code=_ts_code_mf,
                                start_date=(pd.Timestamp.now()-pd.Timedelta(days=500)).strftime("%Y%m%d"),
                                end_date=pd.Timestamp.now().strftime("%Y%m%d"))
                            if _mf_df is not None and len(_mf_df) > 0 and "net_mf_amount" in _mf_df.columns:
                                _mf_df = _mf_df.sort_values("trade_date").reset_index(drop=True)
                                full_df["_td"] = pd.to_datetime(full_df["date"]).dt.strftime("%Y%m%d")
                                # tushare moneyflow 单位是万元 → ×10000 = 元
                                _mf_map = dict(zip(_mf_df["trade_date"], _mf_df["net_mf_amount"].astype(float) * 10000))
                                full_df["net_mf"] = full_df["_td"].map(_mf_map).fillna(0.0)
                                if all(c in _mf_df.columns for c in ("buy_elg_amount","sell_elg_amount","buy_lg_amount","sell_lg_amount")):
                                    _mf_df["_big_net"] = (
                                        (_mf_df["buy_elg_amount"].astype(float) - _mf_df["sell_elg_amount"].astype(float)) +
                                        (_mf_df["buy_lg_amount"].astype(float)  - _mf_df["sell_lg_amount"].astype(float))
                                    ) * 10000  # 万元 → 元
                                    _big_map = dict(zip(_mf_df["trade_date"], _mf_df["_big_net"]))
                                    full_df["big_net"] = full_df["_td"].map(_big_map).fillna(0.0)
                                full_df["mf_cumsum"] = full_df["net_mf"].cumsum()
                                full_df.drop(columns=["_td"], inplace=True)
                                print(f"[📊index_pattern] ✅ tushare moneyflow 兜底: 最新={full_df['net_mf'].iloc[-1]/1e8:.3f}亿", flush=True)
                        except Exception as _e_ts:
                            print(f"[📊index_pattern] ⚠️ tushare 也失败: {_e_ts}", flush=True)
                else:
                    # ── 🆕 指数/ETF: stock_market_fund_flow (东方财富, 大盘主力) ──
                    try:
                        full_df["net_mf"] = 0.0
                        full_df["big_net"] = 0.0
                        full_df["mf_cumsum"] = 0.0
                        _mf_idx_df = ak.stock_market_fund_flow()
                        if _mf_idx_df is not None and len(_mf_idx_df) > 0:
                            # 日期统一
                            _mf_idx_df["_td"] = pd.to_datetime(_mf_idx_df["日期"]).dt.strftime("%Y%m%d")
                            full_df["_td"] = pd.to_datetime(full_df["date"]).dt.strftime("%Y%m%d")
                            # net_mf = 主力净流入-净额 (元 → 直接存元)
                            if "主力净流入-净额" in _mf_idx_df.columns:
                                _m1 = dict(zip(_mf_idx_df["_td"],
                                              _mf_idx_df["主力净流入-净额"].astype(float)))
                                full_df["net_mf"] = full_df["_td"].map(_m1).fillna(0.0)
                            # big_net = 超大单+大单净额 (元)
                            if "超大单净流入-净额" in _mf_idx_df.columns and "大单净流入-净额" in _mf_idx_df.columns:
                                _mf_idx_df["_big"] = (
                                    _mf_idx_df["超大单净流入-净额"].astype(float) +
                                    _mf_idx_df["大单净流入-净额"].astype(float)
                                )
                                _m2 = dict(zip(_mf_idx_df["_td"], _mf_idx_df["_big"]))
                                full_df["big_net"] = full_df["_td"].map(_m2).fillna(0.0)
                            full_df["mf_cumsum"] = full_df["net_mf"].cumsum()
                            full_df.drop(columns=["_td"], inplace=True)
                            _nz = int((full_df["net_mf"] != 0).sum())
                            _latest = full_df["net_mf"].iloc[-1] if len(full_df) > 0 else 0
                            print(f"[📊index_pattern] ✅ 指数/ETF资金流(大盘): 非零={_nz}天, 最新={_latest/1e8:.3f}亿", flush=True)
                        else:
                            print(f"[📊index_pattern] ⚠️ market_fund_flow 空数据 → 全0", flush=True)
                    except Exception as _e_mfi:
                        full_df["net_mf"] = 0.0
                        full_df["big_net"] = 0.0
                        full_df["mf_cumsum"] = 0.0
                        print(f"[📊index_pattern] ⚠️ 指数资金流失败(不影响): {_e_mfi}", flush=True)

                # ── 🆕🦅 奇迹日+舆情: 临时禁用内联执行(原代码卡 30-60s timeout=15) ──
                # TODO: Tab6 改成独立按钮触发刷新, 不阻塞主分析链路
                miracle_data = {"index_5min": {}, "miracle_days": [], "today_score": None, "thresholds": {}}


                work_df = full_df.tail(window_days + 60).copy()
                work_df["next_pct"] = work_df["close"].shift(-1) / work_df["close"] - 1

                _q.put(("progress", 90, "🔍 分析形态分布..."))
                stats = analyze_pattern_stats(work_df, gap_threshold=gap_th)
                if stats is None:
                    _q.put(("error", "分析失败")); return

                full_df["next_pct"] = full_df["close"].shift(-1) / full_df["close"] - 1
                full_df["_data_kind"] = kind  # 🆕 标记数据来源: stock/index/etf
                _q.put(("progress", 95, "✅ 分析完成, 正在渲染界面..."))
                _q.put(("done", full_df, stats, f"{name}({code})", miracle_data))
            except Exception as e:
                import traceback; traceback.print_exc()
                _q.put(("error", str(e)))

        threading.Thread(target=_worker, daemon=True).start()
        status_var.set("⏳ 启动中...")
        _poll()

    analyze_btn.config(command=_on_analyze)

    # ── 🔮 明日推断 ──
    _predict_store = {"df": None, "code": None, "name": None}

    def _predict_click():
        """🔮 点击推断按钮"""
        if _predict_store["df"] is None:
            status_var.set("⚠️ 请先等统计完再推断 (自动统计中...)")
            return
        predict_btn.config(state="disabled")
        status_var.set("🔮 计算明日形态概率...")
        win.update_idletasks()

        def _pred_worker():
            try:
                result = predict_next_day_pattern(
                    _predict_store["df"],
                    code=_predict_store["code"] or "000001",
                    app=app
                )
                _q.put(("predict_done", result))
            except Exception as e:
                import traceback; traceback.print_exc()
                _q.put(("predict_error", str(e)))

        threading.Thread(target=_pred_worker, daemon=True).start()

    predict_btn.config(command=_predict_click)

    # ── 🎯 反弹信号弹窗 ──
    def _show_rebound_popup():
        """弹窗展示 7 因子反弹信号分析"""
        _pd = _predict_store.get("df")
        if _pd is None or len(_pd) < 30:
            status_var.set("⚠️ 请先点「▶ 开始统计」加载数据")
            # 立即触发一次分析
            _on_analyze()
            return
        
        # 算反弹信号
        try:
            signal = compute_rebound_signal(_pd)
        except Exception as e:
            import traceback; traceback.print_exc()
            tk.messagebox.showerror("反弹信号", f"计算失败: {e}")
            return

        # 弹窗
        top = tk.Toplevel(win)
        top.title("🎯 反弹信号分析 — 7 因子量化模型")
        top.geometry("780x620")
        top.configure(bg="#FAFAFA")

        # 头部: 综合得分
        head = tk.Frame(top, bg="#FAFAFA")
        head.pack(fill=tk.X, padx=12, pady=(12, 6))

        score_color = "#2E7D32" if signal["score"] >= 55 else "#F57C00" if signal["score"] >= 35 else "#C62828"
        tk.Label(head, text=f"🎯 反弹概率: {signal['score']}", font=("", 26, "bold"),
                 bg="#FAFAFA", fg=score_color).pack(side=tk.LEFT)
        tk.Label(head, text=signal["label"], font=("", 14, "bold"),
                 bg="#FAFAFA", fg=score_color).pack(side=tk.LEFT, padx=10)

        hits = signal["hits"]
        tk.Label(head, text=f"命中 {hits}/7 因子", font=("", 11),
                 bg="#FAFAFA", fg="#555").pack(side=tk.RIGHT)

        # 操作建议
        tk.Label(top, text=f"💡 {signal['action']}", font=("", 12, "bold"),
                 bg="#FFF8E1", fg="#E65100", anchor="w",
                 padx=10, pady=6).pack(fill=tk.X, padx=12, pady=(0, 8))

        # 7 因子表格
        nb2 = ttk.Notebook(top)
        nb2.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

        # Tab1: 因子详情
        tab_f = tk.Frame(nb2, bg="#FFFFFF"); nb2.add(tab_f, text="📊 7 因子详情")
        cols_f = ("#", "因子", "权重", "状态", "数值", "判断逻辑")
        tv_f = ttk.Treeview(tab_f, columns=cols_f, show="headings", height=8)
        for c, w in zip(cols_f, (30, 110, 55, 70, 200, 350)):
            tv_f.heading(c, text=c); tv_f.column(c, width=w, anchor="w")
        sb_f = ttk.Scrollbar(tab_f, orient="vertical", command=tv_f.yview)
        tv_f.configure(yscrollcommand=sb_f.set)
        sb_f.pack(side=tk.RIGHT, fill=tk.Y); tv_f.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        for i, f in enumerate(signal["factors"], 1):
            hit_str = "✅ 命中" if f["hit"] else "❌ 未命中"
            bg = "#E8F5E9" if f["hit"] else "#FFEBEE"
            tv_f.insert("", tk.END, values=(i, f["name"], f["weight"], hit_str, f["value"], f["desc"]))

        # Tab2: 历史回测
        tab_b = tk.Frame(nb2, bg="#FFFFFF"); nb2.add(tab_b, text="📈 历史回测 (类似形态次日涨跌)")
        bt = signal["backtest"]
        tk.Label(tab_b, text=f"过去 250 天中, 满足 ≥3 个反弹因子的日子共 {bt['total']} 天, "
                            f"次日上涨 {bt['hit']} 天, 上涨率 = {bt['hit_rate']:.1f}%",
                 bg="#FFFFFF", font=("", 11)).pack(anchor="w", padx=10, pady=(8, 4))

        if bt["samples"]:
            cols_b = ("日期", "次日涨跌", "命中因子数", "预测正确")
            tv_b = ttk.Treeview(tab_b, columns=cols_b, show="headings", height=10)
            for c, w in zip(cols_b, (110, 100, 90, 100)):
                tv_b.heading(c, text=c); tv_b.column(c, width=w, anchor="center")
            sb_b = ttk.Scrollbar(tab_b, orient="vertical", command=tv_b.yview)
            tv_b.configure(yscrollcommand=sb_b.set)
            sb_b.pack(side=tk.RIGHT, fill=tk.Y); tv_b.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            for date, ret, hit, sim_h in bt["samples"][::-1]:  # 最新在前
                ok = "✅ 对" if hit else "❌ 错"
                ret_s = f"+{ret:.2f}%" if ret > 0 else f"{ret:.2f}%"
                tv_b.insert("", tk.END, values=(date, ret_s, sim_h, ok))

        # Tab3: 方法说明
        tab_m = tk.Frame(nb2, bg="#FFFFFF"); nb2.add(tab_m, text="📖 方法说明")
        method_text = """🎯 反弹信号 7 因子模型

基于华泰金工《多维择时模型的拆解与重构》+ arXiv《Predicting Market Troughs》
主流 AI 量化拐点识别框架, 三层漏斗逻辑:

第1层: 跌够了 (必要条件)
  F1 超跌状态 (25%) — oversell_score ≤ 35 视为跌透
     光有这个不够! 熊市可以连跌 10 天都是超跌

第2层: 跌势衰竭 (关键转折点)
  F2 缩量程度 (15%) — 量能缩到 5日均量的 50% 以下
  F3 量价背离 (15%) — 价格创新低但 RSI 没创新低 (底背离)
  F4 RSI 拐头 (15%) — RSI 从 <30 回升 >5 点

第3层: 承接出现 (确认信号)
  F5 首阳确认 (12%) — 连跌 2+ 天后收阳 + 涨幅>1%
  F6 布林支撑 (8%) — 价格触布林下轨(%B<0.15)后回升
  F7 历史共振 (10%) — 回测 250 天类似形态次日上涨率

★ 使用建议
  score ≥ 70 且命中 ≥5 因子 → 积极承接, 反弹概率 > 70%
  score 55-70 且命中 ≥4  → 可以试仓, 设好止损
  score 40-55             → 轻仓试探
  score < 25 但 oversell  → ⚠️ 超跌但可能继续跌! 熊市不言底
  非超跌状态              → 观望, 不要追涨杀跌

★ 局限性
  1. 历史回测 ≠ 未来收益保证
  2. 黑天鹅事件 (政策/战争/流动性危机) 完全不可预测
  3. 模型仅用技术面, 不包含基本面/政策面/资金面数据"""
        tk.Label(tab_m, text=method_text, bg="#FFFFFF", fg="#333",
                 font=("", 10), justify=tk.LEFT, wraplength=740,
                 anchor="nw").pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

    rebound_btn.config(command=_show_rebound_popup)

    # ── 🦅 奇迹日分析弹窗 (4 Tab + 字体调节) ──
    _miracle_font_size = [14]  # 闭包里的可变字体大小 (默认放大)

    def _miracle_apply_styles(size):
        """弹窗内 ttk 控件字号 (Notebook标签/Treeview/Combobox)"""
        try:
            st = ttk.Style()
            st.configure("Miracle.TNotebook.Tab", font=("", size, "bold"), padding=[10, 4])
            st.configure("Miracle.Treeview", font=("", size), rowheight=int(size * 2.1))
            st.configure("Miracle.Treeview.Heading", font=("", size, "bold"))
            st.configure("Miracle.TCombobox", font=("", size))
        except Exception:
            pass

    def _miracle_apply_fonts(top, size):
        """递归放大弹窗内所有控件字体 (保留原来粗细)"""
        from tkinter import font as _tkfont
        _miracle_apply_styles(size)

        def _walk(w):
            for ch in w.winfo_children():
                if getattr(ch, "_no_scale", False):
                    _walk(ch)
                    continue
                try:
                    f = ch.cget("font")
                    if f:
                        try:
                            ff = _tkfont.Font(font=f)
                            ch.configure(font=(ff.actual("family"), size, ff.actual("weight")))
                        except Exception:
                            ch.configure(font=("", size))
                except Exception:
                    pass
                _walk(ch)

        _walk(top)

    def _show_miracle_popup():
        """奇迹日分析: 今日判断 + 日期回溯 + 区间扫描 + 方法说明"""
        _pd = _predict_store.get("df")
        if _pd is None or len(_pd) < 30:
            status_var.set("⚠️ 请先点「▶ 开始统计」加载数据")
            _on_analyze(); return
        try:
            df_local = _pd.copy()
        except Exception as e:
            tk.messagebox.showerror("奇迹日", f"数据不可用: {e}"); return

        top = tk.Toplevel(win)
        top.title("🦅 大奇迹日分析系统 — 5维度量化模型")
        top.geometry("1060x820")
        top.configure(bg="#FFF3E0")

        # 字体调节 (全局, 影响所有子控件)
        ctrl_fr = tk.Frame(top, bg="#FFF3E0")
        ctrl_fr.pack(fill=tk.X, padx=12, pady=(8, 4))
        tk.Label(ctrl_fr, text="🔤 字体大小:", bg="#FFF3E0").pack(side=tk.LEFT)
        size_lbl = tk.Label(ctrl_fr, text=f"{_miracle_font_size[0]}pt", bg="#FFF3E0", width=5)
        size_lbl.pack(side=tk.LEFT, padx=(4, 0))

        def _on_scale(v):
            size = int(float(v))
            if size == _miracle_font_size[0]:
                return
            _miracle_font_size[0] = size
            size_lbl.config(text=f"{size}pt")
            _miracle_apply_fonts(top, size)
            try:
                _update_day_view(date_var.get())
            except Exception:
                pass

        font_scale = ttk.Scale(ctrl_fr, from_=9, to=28, orient="horizontal",
                               length=150, command=_on_scale)
        font_scale.set(_miracle_font_size[0])
        font_scale.pack(side=tk.LEFT, padx=4)
        tk.Button(ctrl_fr, text="A+", width=3,
                  command=lambda: (font_scale.set(min(28, _miracle_font_size[0] + 2)))).pack(side=tk.LEFT, padx=(4, 0))
        tk.Button(ctrl_fr, text="A-", width=3,
                  command=lambda: (font_scale.set(max(9, _miracle_font_size[0] - 2)))).pack(side=tk.LEFT, padx=2)

        name = _predict_store.get("name", "标的")
        code = _predict_store.get("code", "")
        tk.Label(ctrl_fr, text=f"  📊 {name}({code})", bg="#FFF3E0", fg="#E65100",
                 font=("", _miracle_font_size[0], "bold")).pack(side=tk.RIGHT)

        # Notebook (4 Tab)
        nb_m = ttk.Notebook(top, style="Miracle.TNotebook"); nb_m.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

        # ═══════════════════════════════════════════════════
        # Tab1: 今日分析
        # ═══════════════════════════════════════════════════
        t1 = tk.Frame(nb_m, bg="#FFFFFF"); nb_m.add(t1, text="🦅 今日/指定日分析")

        # 日期行
        date_fr = tk.Frame(t1, bg="#FFFFFF"); date_fr.pack(fill=tk.X, padx=10, pady=6)
        tk.Label(date_fr, text="📅 指定日期:", bg="#FFFFFF").pack(side=tk.LEFT)
        date_var = tk.StringVar(value=str(df_local["date"].iloc[-1])[:10])
        tk.Entry(date_fr, textvariable=date_var, width=14).pack(side=tk.LEFT, padx=4)
        tk.Button(date_fr, text="🔍 判断这天", bg="#FB8C00", fg="white", font=("", 10, "bold"),
                  command=lambda: _update_day_view(date_var.get())).pack(side=tk.LEFT, padx=6)
        tk.Button(date_fr, text="📌 今天", command=lambda: date_var.set(str(df_local["date"].iloc[-1])[:10])).pack(side=tk.LEFT)

        # 头部: 综合得分
        head_fr = tk.Frame(t1, bg="#FFF8E1"); head_fr.pack(fill=tk.X, padx=10, pady=(0, 6))
        head_fr.pack_propagate(False)

        # 维度表格 (Treeview)
        cols_d = ("#", "维度", "权重", "得分", "命中", "数值", "判断依据")
        tv_d = ttk.Treeview(t1, columns=cols_d, show="headings", height=6,
                            style="Miracle.Treeview")
        for c, w in zip(cols_d, (30, 120, 60, 50, 60, 220, 300)):
            tv_d.heading(c, text=c); tv_d.column(c, width=w, anchor="w")
        tv_d.pack(fill=tk.X, padx=10, pady=4)

        # 原因列表
        reason_fr = tk.LabelFrame(t1, text="📝 判断原因", bg="#FFFFFF", fg="#E65100")
        reason_fr.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        reason_txt = tk.Text(reason_fr, height=10, wrap=tk.WORD, font=("", _miracle_font_size[0]))
        reason_txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        def _update_day_view(target_date):
            """刷新指定日期的奇迹日判断"""
            for c in head_fr.winfo_children(): c.destroy()
            for iid in tv_d.get_children(): tv_d.delete(iid)
            
            r = identify_miracle_day(df_local, target_date=target_date)
            score = r["score"]; label = r["label"]
            color = "#C62828" if "🦅🦅🦅" in label else "#E65100" if "🦅🦅" in label else "#F57C00" if "🦅" in label else "#9E9E9E"
            
            _fs = _miracle_font_size[0]
            _l1 = tk.Label(head_fr, text=f"🦅 奇迹日评分: {score}", bg="#FFF8E1", fg=color,
                           font=("", _fs + 8, "bold"))
            _l1._no_scale = True
            _l1.pack(side=tk.LEFT, padx=10, pady=6)
            _l2 = tk.Label(head_fr, text=label, bg="#FFF8E1", fg=color,
                           font=("", _fs, "bold"))
            _l2._no_scale = True
            _l2.pack(side=tk.LEFT, padx=4)
            _l3 = tk.Label(head_fr, text=f"命中 {r['hits']}/5 维度 | {r['date']}", bg="#FFF8E1", fg="#555",
                           font=("", max(9, _fs - 3)))
            _l3._no_scale = True
            _l3.pack(side=tk.RIGHT, padx=10)

            # 维度表格
            for i, d in enumerate(r["dimensions"], 1):
                hit_s = "✅" if d["hit"] else "❌"
                bg = "#E8F5E9" if d["hit"] else "#FFEBEE"
                tv_d.insert("", tk.END, values=(
                    i, d["name"], d["weight"], f"{d['score']:.0f}", hit_s, d["value"], d["desc"]
                ))
            
            # 原因
            reason_txt.config(state=tk.NORMAL)
            reason_txt.delete("1.0", tk.END)
            reason_txt.insert(tk.END, f"🎯 核心判断: {r['reason']}\n\n")
            reason_txt.insert(tk.END, "📝 详细分析:\n")
            for i, reason in enumerate(r["reasons"], 1):
                reason_txt.insert(tk.END, f"  {i}. {reason}\n")
            reason_txt.insert(tk.END, f"\n📊 关键数据:\n")
            reason_txt.insert(tk.END, f"   高开 {r['gap_pct']:+.2f}% | 形态 {r['pattern'][:10]} | 量能 {r['volume_ratio']:.2f}× | 全天 {r['full_pct']:+.2f}%\n")
            reason_txt.config(state=tk.DISABLED)

        # 初始加载今日
        _update_day_view(date_var.get())

        # ═══════════════════════════════════════════════════
        # Tab2: 区间扫描
        # ═══════════════════════════════════════════════════
        t2 = tk.Frame(nb_m, bg="#FFFFFF"); nb_m.add(t2, text="📅 区间扫描 (近N天哪些是奇迹日)")
        
        scan_fr = tk.Frame(t2, bg="#FFFFFF"); scan_fr.pack(fill=tk.X, padx=10, pady=6)
        tk.Label(scan_fr, text="扫描近:", bg="#FFFFFF").pack(side=tk.LEFT)
        days_var = tk.StringVar(value="60")
        ttk.Combobox(scan_fr, textvariable=days_var, values=["30", "60", "120", "250"], width=5,
                     state="readonly", style="Miracle.TCombobox").pack(side=tk.LEFT, padx=4)
        tk.Label(scan_fr, text="天, 找出 score ≥ 45 的日子", bg="#FFFFFF").pack(side=tk.LEFT, padx=2)
        
        cols_s = ("排名", "日期", "评分", "标签", "命中", "高开", "形态", "量能", "全天涨幅")
        tv_s = ttk.Treeview(t2, columns=cols_s, show="headings", height=15,
                            style="Miracle.Treeview")
        for c, w in zip(cols_s, (40, 110, 60, 160, 60, 70, 100, 60, 80)):
            tv_s.heading(c, text=c); tv_s.column(c, width=w, anchor="center")
        vsb_s = ttk.Scrollbar(t2, orient="vertical", command=tv_s.yview)
        tv_s.configure(yscrollcommand=vsb_s.set)
        vsb_s.pack(side=tk.RIGHT, fill=tk.Y); tv_s.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        def _run_scan():
            for iid in tv_s.get_children(): tv_s.delete(iid)
            try:
                n = int(days_var.get())
            except: n = 60
            status_var.set(f"🔍 扫描近 {n} 天奇迹日...")
            top.update()
            results = scan_miracle_days(df_local, days=n)
            for rank, r in enumerate(results, 1):
                tv_s.insert("", tk.END, values=(
                    rank, r["date"], f"{r['score']}", r["label"],
                    f"{r['hits']}/5", f"{r['gap_pct']:+.2f}%",
                    r["pattern"][:10], f"{r['volume_ratio']:.2f}×",
                    f"{r['full_pct']:+.2f}%"
                ))
            status_var.set(f"✅ 扫描完成: {len(results)} 个 score≥45 的日子 (最高={results[0]['score'] if results else 0})")

        tk.Button(scan_fr, text="🔍 扫描", bg="#FB8C00", fg="white", font=("", 10, "bold"),
                  command=_run_scan).pack(side=tk.RIGHT, padx=4)
        
        # 自动跑一次
        _run_scan()

        # ═══════════════════════════════════════════════════
        # Tab3: 判断维度说明
        # ═══════════════════════════════════════════════════
        t3 = tk.Frame(nb_m, bg="#FFFFFF"); nb_m.add(t3, text="📖 5维度判断方法说明")
        
        help_text = """🦅 大奇迹日 — 5维度量化判断体系

参考华泰金工《行情"奇点"识别与跟踪》+ 游资实战总结

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
维度         权重   判断标准                      核心逻辑
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
D1 高开幅度   20%   理想区间 0.3% ~ 2.0%          太低不强势, 太高容易低走
                                                    低开直接扣分, 高开太高也扣分

D2 早盘承接   25%   高开高走 + 实体 > 0.5%        承接是最关键的!
                                                    高开高走=多头持续进攻
                                                    高开低走=冲高回落, 不是奇迹日

D3 5min阳线比 20%   收阳 > 1% + 跑赢大盘           阳线密集 = 多头在抢筹
                                                    这是用日线数据推断的

D4 量能放大   20%   ≥ 1.2× 20日均量               增量资金进场配合
                                                    缩量大涨大概率是假奇迹日

D5 全天涨幅   15%   ≥ 2.0%                        有赚钱效应才能吸引跟风
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🎯 奇迹日定义
  score ≥ 60 且 D2 + D3 同时命中 → 🦅🦅🦅 大奇迹日!!!
  score ≥ 55 且 命中 ≥ 4 维       → 🦅🦅 大概率奇迹日
  score ≥ 45 且 命中 ≥ 3 维       → 🦅 可能是奇迹日

🔥 核心洞察
  1. D2 (早盘承接) 权重最高 25% — 承接是奇迹日的灵魂
     高开低走哪怕全天涨 3% 也不是奇迹日 (高开就跑的人会砸盘)
     
  2. D1 高开幅度是黄金区间 (0.3-2%) — 太高高开容易低走
     2026.11.27 科创50 高开 0.62% + 高开高走 → 完美!
     
  3. 量能要配合 — 没有量能的大涨大概率是假突破

⚠️ 局限性
  1. 纯技术面模型, 不包含政策/消息/资金面
  2. 11.27 这种千股涨停级别的奇迹日会被识别 (score=89.8)
  3. 但个股奇迹日还需要看涨停家数/板块联动/龙虎榜等
"""
        tk.Label(t3, text=help_text, bg="#FFFFFF", fg="#333",
                 font=("", _miracle_font_size[0]), justify=tk.LEFT,
                 wraplength=820, anchor="nw").pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        # 首次打开即统一按当前字号渲染
        _miracle_apply_fonts(top, _miracle_font_size[0])

        # 窗口关闭时还原按钮状态
        top.protocol("WM_DELETE_WINDOW", lambda: top.destroy())

    miracle_btn.config(command=_show_miracle_popup)

    # ── 🔙 今日回看 ──
    def _review_click():
        """🔙 点击今日回看"""
        if _predict_store["df"] is None:
            status_var.set("⚠️ 请先等统计完再回看 (自动统计中...)")
            return
        review_btn.config(state="disabled")
        status_var.set("🔙 对比昨天→今天 推断 vs 实际...")
        win.update_idletasks()

        def _rev_worker():
            try:
                result = predict_today_from_yesterday(
                    _predict_store["df"],
                    code=_predict_store["code"] or "000001",
                    app=app
                )
                _q.put(("review_done", result))
            except Exception as e:
                import traceback; traceback.print_exc()
                _q.put(("review_error", str(e)))

        threading.Thread(target=_rev_worker, daemon=True).start()

    review_btn.config(command=_review_click)

    def _show_review_result(result):
        """🔙 弹出今日回看结果 — 推断 vs 实际 + 模型胜率"""
        dlg = tk.Toplevel(win)
        dlg.title(f"🔙 今日回看 — 昨天→今天 推断 vs 实际")
        dlg.geometry("740x700")
        dlg.configure(bg="#1a1a2e")
        dlg.transient(win)
        dlg.grab_set()

        if not result.get("ok"):
            tk.Label(dlg, text=f"❌ {result.get('error', '回看失败')}",
                     bg="#1a1a2e", fg="#EF5350",
                     font=("", 14)).pack(pady=40)
            return

        # 🎯 标题
        head = tk.Frame(dlg, bg="#1a1a2e")
        head.pack(fill=tk.X, pady=(14, 4))
        tk.Label(head, text=f"🔙 {result['actual_date']} 今日回看",
                 bg="#1a1a2e", fg="#FF8A65",
                 font=("", 16, "bold")).pack()
        tk.Label(head, text=f"用 {result['yesterday_state']['date']} 收盘数据 推断 {result['actual_date']} 走势",
                 bg="#1a1a2e", fg="#78909C", font=("", 10)).pack(pady=(2, 6))

        # ── 📊 三卡对比: 昨天 → 推断 → 实际 ──
        compare = tk.Frame(dlg, bg="#1a1a2e")
        compare.pack(fill=tk.X, padx=14, pady=6)

        # 昨天状态卡
        c1 = tk.Frame(compare, bg="#263238", width=220, highlightbackground="#546E7A", highlightthickness=1)
        c1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=3)
        tk.Label(c1, text="📅 昨天 (T-1)", bg="#263238", fg="#90CAF9",
                 font=("", 11, "bold")).pack(pady=(8, 2))
        ys = result["yesterday_state"]
        tk.Label(c1, text=f"收盘: {ys['price']:.0f}", bg="#263238", fg="#E0E0E0",
                 font=("", 14, "bold")).pack()
        tk.Label(c1, text=f"{ys['ret_pct']:+.2f}%  位置{ys['pos_bucket']}",
                 bg="#263238", fg="#B0BEC5", font=("", 10)).pack()
        tk.Label(c1, text=f"量能{ys['vol_bucket']}({ys['vol_ratio']:.1f}x)  动量{ys['mom_bucket']}",
                 bg="#263238", fg="#78909C", font=("", 9)).pack(pady=(0, 8))

        # 箭头
        tk.Label(compare, text="→", bg="#1a1a2e", fg="#FFD54F",
                 font=("", 20, "bold")).pack(side=tk.LEFT, padx=4)

        # 推断卡
        predicted = result["predicted_best"]
        pred_emoji = "🟢" if "高走" in predicted else ("🔴" if "低走" in predicted else "⚪")
        pred_color = "#66BB6A" if "高走" in predicted else ("EF5350" if "低走" in predicted else "#FFD54F")
        c2 = tk.Frame(compare, bg="#263238", width=220, highlightbackground="#7B1FA2", highlightthickness=2)
        c2.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=3)
        tk.Label(c2, text="🔮 模型推断", bg="#263238", fg="#CE93D8",
                 font=("", 11, "bold")).pack(pady=(8, 2))
        tk.Label(c2, text=f"{pred_emoji} {predicted[:4]}", bg="#263238", fg=pred_color,
                 font=("", 18, "bold")).pack()
        tk.Label(c2, text=f"置信度 {result['confidence']}  胜率 {result['top1_prob']*100:.0f}%",
                 bg="#263238", fg="#B0BEC5", font=("", 10)).pack()
        tk.Label(c2, text=f"相似样本 {result['sim_count']} 个",
                 bg="#263238", fg="#78909C", font=("", 9)).pack(pady=(0, 8))

        tk.Label(compare, text="→", bg="#1a1a2e", fg="#FFD54F",
                 font=("", 20, "bold")).pack(side=tk.LEFT, padx=4)

        # 实际卡
        actual = result["actual_pattern"]
        actual_emoji = "🟢" if "高走" in actual else ("🔴" if "低走" in actual else "⚪")
        actual_color = "#66BB6A" if "高走" in actual else ("EF5350" if "低走" in actual else "#FFD54F")
        hit_color = "#66BB6A" if result["hit_top1"] else "#EF5350"
        hit_text = "✅ 命中!" if result["hit_top1"] else ("🟡 Top3命中" if result["hit_top3"] else "❌ 未命中")
        c3 = tk.Frame(compare, bg="#263238", width=220,
                      highlightbackground=hit_color, highlightthickness=3)
        c3.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=3)
        tk.Label(c3, text="📌 今天实际", bg="#263238", fg="#FFD54F",
                 font=("", 11, "bold")).pack(pady=(8, 2))
        tk.Label(c3, text=f"{actual_emoji} {actual[:4]}", bg="#263238", fg=actual_color,
                 font=("", 18, "bold")).pack()
        tk.Label(c3, text=f"涨跌 {result['today_ret_pct']:+.2f}%",
                 bg="#263238", fg="#B0BEC5", font=("", 10)).pack()
        tk.Label(c3, text=hit_text,
                 bg="#263238", fg=hit_color, font=("", 12, "bold")).pack(pady=(0, 6))

        # ── 模型评估卡 ──
        ev = tk.Frame(dlg, bg="#1a1a2e")
        ev.pack(fill=tk.X, padx=14, pady=6)

        # 评估指标
        metrics = [
            ("🎯 Top1 命中", "✅" if result["hit_top1"] else "❌", hit_color),
            ("🥉 Top3 命中", "✅" if result["hit_top3"] else "❌", "#66BB6A" if result["hit_top3"] else "#EF5350"),
            ("📈 推断胜率", f"{result['top1_prob']*100:.0f}%", "#FFD54F"),
            ("🎲 实际概率", f"{result['actual_prob']*100:.0f}%", actual_color),
            ("📊 Top3 概率和", f"{result['top3_prob_sum']*100:.0f}%", "#B0BEC5"),
            ("🏛️ 历史条件胜率",
             f"{result['historical_hit_rate']:.1f}%" if result['historical_hit_rate'] is not None else "N/A",
             "#64B5F6"),
        ]
        for i, (k, v, c) in enumerate(metrics):
            cell = tk.Frame(ev, bg="#2d2d4a", highlightbackground="#37474F", highlightthickness=1)
            cell.grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky="nsew")
            ev.grid_columnconfigure(i % 3, weight=1)
            tk.Label(cell, text=k, bg="#2d2d4a", fg="#78909C", font=("", 9)).pack(anchor="w", padx=8, pady=(6, 0))
            tk.Label(cell, text=v, bg="#2d2d4a", fg=c, font=("", 14, "bold")).pack(anchor="w", padx=8, pady=(0, 6))

        # ── 因子贡献拆解表 (跟推断弹窗一模一样) ──
        contrib = result.get("factor_contrib", {})
        if contrib:
            fc_fr = tk.LabelFrame(dlg, text="🧩 因子贡献拆解", bg="#1a1a2e", fg="#CE93D8", font=("", 11, "bold"))
            fc_fr.pack(fill=tk.X, padx=14, pady=6)
            pattern_keys_full = [p for p, _ in result["predicted_probs"]]  # 概率排序
            pattern_keys_short = [p[:4] for p in pattern_keys_full]
            factor_names = list(contrib.keys())
            fc_wrap = tk.Frame(fc_fr, bg="#1a1a2e")
            fc_wrap.pack(fill=tk.X, padx=6, pady=4)
            tk.Label(fc_wrap, text="", width=9, bg="#1a1a2e").grid(row=0, column=0)
            for j, pk in enumerate(pattern_keys_short):
                color = "#FFD54F" if pk == predicted[:4] else "#B0BEC5"
                tk.Label(fc_wrap, text=pk, width=8, bg="#1a1a2e", fg=color,
                         font=("", 9, "bold")).grid(row=0, column=j+1)
            row_totals = {j: 0.0 for j in range(len(pattern_keys_short))}
            for i, fn in enumerate(factor_names):
                tk.Label(fc_wrap, text=fn, width=9, bg="#1a1a2e", fg="#A5D6A7",
                         font=("", 9)).grid(row=i+1, column=0, sticky="w")
                for j, pk in enumerate(pattern_keys_full):
                    v = contrib[fn].get(pk, 0.0)
                    row_totals[j] += v
                    if v > 0.001:
                        bg = "#4A148C" if pk == predicted else "#263238"
                        fg = "#FFD54F" if pk == predicted else "#E0E0E0"
                        tk.Label(fc_wrap, text=f"+{v*100:.0f}%", width=8, bg=bg, fg=fg,
                                 font=("", 9, "bold")).grid(row=i+1, column=j+1)
                    else:
                        tk.Label(fc_wrap, text="·", width=8, bg="#1a1a2e", fg="#37474F"
                                 ).grid(row=i+1, column=j+1)
            tk.Label(fc_wrap, text="合计", width=9, bg="#1a1a2e", fg="#FFD54F",
                     font=("", 9, "bold")).grid(row=len(factor_names)+1, column=0, sticky="w")
            for j, pk in enumerate(pattern_keys_full):
                v = row_totals[j]
                bg = "#311B92" if pk == predicted else "#1a1a2e"
                fg = "#FFD54F" if pk == predicted else "#E0E0E0"
                tk.Label(fc_wrap, text=f"{v*100:.0f}%", width=8, bg=bg, fg=fg,
                         font=("", 10, "bold")).grid(row=len(factor_names)+1, column=j+1)

        # ── 实际形态在概率分布的位置 ──
        actual_pos = next((i for i, (p, _) in enumerate(result["predicted_probs"]) if p.startswith(actual[:4])), -1)
        if actual_pos >= 0:
            pos_str = f"第 {actual_pos + 1} 名"
            pos_color = "#66BB6A" if actual_pos < 3 else ("#FFD54F" if actual_pos == 3 else "#EF5350")
        else:
            pos_str = "不在预测列表中"
            pos_color = "#EF5350"

        hint_fr = tk.Frame(dlg, bg="#1a1a2e")
        hint_fr.pack(fill=tk.X, padx=14, pady=(2, 10))
        hints = [
            f"📌 实际形态「{actual[:4]}」在概率分布中排名: {pos_str}  (概率 {result['actual_prob']*100:.1f}%)",
            f"🏛️ 历史回测: 相似状态 {result['sim_count']} 个, 其中次日为「{actual[:4]}」的频率 = {result['historical_hit_rate']:.1f}%",
        ]
        if result["hit_top1"]:
            hints.append(f"🎉 模型推断准确! 相似样本里的 Top1 就是实际发生的形态")
        elif result["hit_top3"]:
            hints.append(f"🟡 模型推断部分准确: 实际在 Top3 内, 但不是最优解")
        else:
            hints.append(f"❌ 模型这次没命中 — 可能受突发消息/板块异动影响 (条件概率本身就是分布, 不是确定性)")
        for h in hints:
            tk.Label(hint_fr, text=h, bg="#1a1a2e", fg="#B0BEC5",
                     font=("", 9), anchor="w").pack(fill=tk.X)

    def _show_predict_result(result):
        """🔮 弹出推断结果窗口"""
        dlg = tk.Toplevel(win)
        dlg.title(f"🔮 明日形态推断 — {_predict_store['name'] or ''}")
        dlg.geometry("720x640")
        dlg.configure(bg="#1a1a2e")
        dlg.transient(win)
        dlg.grab_set()

        # ═══════════════════════════════════════════════════════
        # 🆕 帮助弹窗 — 点击 ❓ 显示详细说明
        # ═══════════════════════════════════════════════════════
        HELP_TEXT = """🔮 明日形态推断 — 完整说明
═══════════════════════════════════════════════════════

❶ 六种形态是什么意思？
───────────────────────
  🟢 = 阳线（收盘 > 开盘，当天买方占优）
  🔴 = 阴线（收盘 < 开盘，当天卖方占优）

  高开  = 今日开盘  > 昨日收盘 + 0.3%
  低开  = 今日开盘  < 昨日收盘 - 0.3%
  平开  = 开盘价在 ±0.3% 以内

  高开高走🟢 / 高开低走🔴
  低开高走🟢 / 低开低走🔴
  平走高🟢   / 平走低🔴

❷ 为什么"大数法则"第一名不是最终结论？
──────────────────────────────────────────────────────
  大数法则只占 40% 权重，是核心但不是全部。
  最终结论 = 6 因子加权评分 归一化 取 argmax。

  举个例子：今天上证指数
  ┌─────────┬──────────┬──────────┬──────────┬─────────┐
  │  形态    │ ①大数法则 │ ②指数位置 │ ③量能  │ ④动量  │
  ├─────────┼──────────┼──────────┼──────────┼─────────┤
  │ 平走高🟢 │ +13.8%   │   +0%    │  +0%    │   +0%   │
  │ 低开低走🔴│  +4.8%   │ +12.0%   │  +0%    │   +0%   │
  └─────────┴──────────┴──────────┴──────────┴─────────┘
  平走高有大数支持，但空头排列（价<MA20<MA60）只给
  低开低走打 12% 加成 → 低开低走胜出 3%。

❸ 六大因子详解（按权重排序）
──────────────────────────────────────────────────────
  ① 大数法则 · 历史条件概率（权重 40%）
    把今日状态拆 3 维度（位置 高/中/低、量能 缩/平/放、
    动量 上/平/下），在全部 300 天历史里找"相似状态"
    （距离 ≤ 2，约 12% 的日子），统计这些相似日子的
    次日形态分布。越像的样本权重越高。

    ⚠️ 这是最核心的因子，但不保证结论正确。比如今日
    102 个相似状态里平走高占 34%，但低开低走也占 12%。

  ② 指数位置 · MA 多空排列（权重 15%）
    价 > MA20 > MA60 → 多头排列 → 高开高走 +12%, 平走高 +3%
    价 < MA20 < MA60 → 空头排列 → 低开低走 +12%, 高开低走 +3%
    MA20 < 价 < MA60 → 反弹期 → 平走高 +8%, 低开高走 +7%
    价 < MA20 但 > MA60 → 回踩期 → 高开低走 +7%, 平走低 +8%

  ③ 量能 · 相对均量（权重 15%）
    今日量 / 60 日均量 > 1.5 倍（天量）
      今日涨 → 高开高走 +10%, 高开低走 +5%（情绪延续）
      今日跌 → 低开高走 +10%, 平走高 +5%（恐慌出清反弹）
    < 0.6 倍（地量）→ 低开高走 +8%, 平走高 +7%（变盘信号）

  ④ MA5 动量斜率（权重 10%）
    MA5 最近 5 天 vs 再往前 5 天
    斜率 > +0.5% → 高开高走 +7%, 平走高 +3%
    斜率 < -0.5% → 低开低走 +7%, 高开低走 +3%

  ⑤ 情绪 · 涨跌家数（权重 10%）
    实时 up/(up+down)
    > 65% 上涨 → 高开高走 +6%, 平走高 +4%
    < 35% 上涨 → 低开低走 +6%, 高开低走 +4%
    拿不到数据 → 跳过

  ⑥ 实时大盘涨跌（辅助）
    上证实时 pct > +1.5% → 高开高走 +5%
    上证实时 pct < -1.5% → 低开低走 +5%

❹ 置信度是怎么来的？
──────────────────────────────────────────────────────
  把各因子的得分加起来归一化得到 6 种形态的概率。
  最高那个概率就是胜率。

  ≥ 30% → 高置信度（多因子同向共振，值得重视）
  ≥ 22% → 中置信度（有因子支持但有分歧）
  < 22% → 低置信度（形态模糊，6 种都差不多）

❺ 如何使用推断结果？
──────────────────────────────────────────────────────
  ✅ 置信度高 + 多个因子共振 → 可以做盘前预案
  ✅ 大数法则 vs 指数位置冲突 → 以位置因子为准
  ✅ 情绪因子拿不到 → 降低 10% 可信度
  ❌ 低置信度 → 不做任何预判，等开盘 15 分钟再看

❻ 局限性（必读！）
──────────────────────────────────────────────────────
  ⚠️ 这是条件概率推断，不是确定性预测
  ⚠️ 没有考虑：美联储加息、IPO 密集、节假日效应
  ⚠️ 相似样本 ≥ 5 个才可信，否则降级用整体分布
  ⚠️ 回测验证：相似状态胜率 ≈ 28%（A股整体水平）
  ⚠️ 股市有风险，下注需谨慎！

═══════════════════════════════════════════════════════
数据源：新浪日线(300天) + 新浪实时 + app 实例方法"""

        def _open_help():
            """弹出帮助说明 (带字体调节 + 背景色)"""
            hd = tk.Toplevel(dlg)
            hd.title("❓ 帮助 · 推断说明")
            hd.geometry("780x620")
            hd.configure(bg="#ECEFF1")
            hd.transient(dlg)
            hd.grab_set()

            # 字体状态
            _fs = [13]  # 列表存可变字体大小
            _bg = ["#FFFFFF"]
            _fg = ["#1A1A2E"]

            def _apply_font():
                try:
                    st.configure(font=("", _fs[0]))
                except Exception:
                    pass

            # 工具栏: A-/A+ + 背景色
            bar = tk.Frame(hd, bg="#CFD8DC", height=32)
            bar.pack(fill=tk.X)

            tk.Label(bar, text="帮助说明字体:", bg="#CFD8DC",
                     fg="#1A1A2E", font=("", 10)).pack(side=tk.LEFT, padx=8)

            tk.Button(bar, text="A-", width=3,
                      bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
                      highlightbackground="#546E7A", highlightthickness=1,
                      font=("", 10, "bold"),
                      command=lambda: (_fs.__setitem__(0, max(9, _fs[0] - 1)), _apply_font())
                      ).pack(side=tk.LEFT, padx=2)

            tk.Button(bar, text="A+", width=3,
                      bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
                      highlightbackground="#546E7A", highlightthickness=1,
                      font=("", 10, "bold"),
                      command=lambda: (_fs.__setitem__(0, min(24, _fs[0] + 1)), _apply_font())
                      ).pack(side=tk.LEFT, padx=2)

            tk.Label(bar, text=f"({_fs[0]}pt)", bg="#CFD8DC", fg="#37474F",
                     font=("", 9)).pack(side=tk.LEFT, padx=2)

            # 背景色
            tk.Label(bar, text=" 背景:", bg="#CFD8DC", fg="#1A1A2E",
                     font=("", 10)).pack(side=tk.LEFT, padx=(14, 2))
            for col, name in [("#FFFFFF", "白"), ("#F5F5F5", "浅灰"),
                              ("#FFFDE7", "米黄"), ("#E3F2FD", "浅蓝"),
                              ("#1A1A2E", "深色")]:
                def _set_bg(c=col):
                    _bg[0] = c
                    _fg[0] = "#ECEFF1" if c == "#1A1A2E" else "#1A1A2E"
                    try:
                        st.configure(bg=_bg[0], fg=_fg[0])
                        hd.configure(bg=_bg[0])
                    except Exception:
                        pass
                tk.Button(bar, text=name, width=3,
                          bg=col, fg="#1A1A2E" if col != "#1A1A2E" else "#FFFFFF",
                          activebackground=col,
                          highlightbackground="#546E7A", highlightthickness=1,
                          font=("", 9), command=_set_bg
                          ).pack(side=tk.LEFT, padx=1)

            # 滚动文本
            txt_frame = tk.Frame(hd, bg=_bg[0])
            txt_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

            sb = tk.Scrollbar(txt_frame)
            sb.pack(side=tk.RIGHT, fill=tk.Y)

            st = tk.Text(txt_frame, wrap="word", bg=_bg[0], fg=_fg[0],
                         font=("", _fs[0]), borderwidth=0, padx=16, pady=12,
                         yscrollcommand=sb.set)
            st.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            sb.config(command=st.yview)

            st.insert(tk.END, HELP_TEXT)
            st.configure(state="disabled")

        # 🎯 标题行 — 加 ❓ 按钮
        head = tk.Frame(dlg, bg="#1a1a2e")
        head.pack(fill=tk.X, pady=(14, 6))
        tk.Label(head, text="🔮 明日开盘形态推断",
                 bg="#1a1a2e", fg="#FFD54F",
                 font=("", 16, "bold")).pack(side=tk.LEFT, padx=(14, 4))
        tk.Button(head, text="❓", width=3,
                  bg="#FFFFFF", fg="black", activebackground="#FFF9C4",
                  highlightbackground="#FFD54F", highlightthickness=2,
                  font=("", 12, "bold"), cursor="hand2",
                  command=_open_help).pack(side=tk.LEFT, padx=4)
        tk.Label(head, text="点此查看详细说明",
                 bg="#1a1a2e", fg="#78909C", font=("", 9)).pack(side=tk.LEFT)

        # 🎯 大结论
        concl = tk.Frame(dlg, bg="#2d2d4a", highlightbackground="#7B1FA2", highlightthickness=2)
        concl.pack(fill=tk.X, padx=14, pady=8)
        emoji = "🟢" if "高走" in best else ("🔴" if "低走" in best else "⚪")
        color = "#66BB6A" if "高走" in best else ("#EF5350" if "低走" in best else "#FFD54F")
        tk.Label(concl, text=f"{emoji} {best[:4]}", bg="#2d2d4a", fg=color,
                 font=("", 28, "bold")).pack(pady=(10, 0))
        tk.Label(concl, text=f"置信度: {conf}  ·  胜率 {probs[0][1]*100:.0f}%",
                 bg="#2d2d4a", fg="#B0BEC5", font=("", 12)).pack(pady=(0, 10))

        # 📊 概率分布条形图
        bar_fr = tk.LabelFrame(dlg, text="📊 6种形态概率分布", bg="#1a1a2e", fg="#FFD54F", font=("", 11, "bold"))
        bar_fr.pack(fill=tk.X, padx=14, pady=8)
        max_p = probs[0][1] if probs else 0.3
        for pattern, prob in probs:
            row = tk.Frame(bar_fr, bg="#1a1a2e")
            row.pack(fill=tk.X, padx=10, pady=2)
            tk.Label(row, text=pattern[:4], width=8, bg="#1a1a2e", fg="#E0E0E0",
                     font=("", 10)).pack(side=tk.LEFT)
            bar_w = int(prob / max_p * 380) if max_p > 0 else 0
            bar_color = "#7B1FA2" if pattern == best else "#546E7A"
            bar = tk.Frame(row, bg=bar_color, height=18, width=bar_w)
            bar.pack(side=tk.LEFT)
            tk.Label(row, text=f"{prob*100:.1f}%", width=7,
                     bg="#1a1a2e", fg="#FFD54F" if pattern == best else "#B0BEC5",
                     font=("", 10, "bold")).pack(side=tk.LEFT, padx=6)

        # 🧩 因子贡献拆解表 — 让用户看清为什么是这个结论
        contrib = result.get("factor_contrib", {})
        if contrib:
            fc_fr = tk.LabelFrame(dlg, text="🧩 因子贡献拆解 (每个因子给每个形态的加分)",
                                   bg="#1a1a2e", fg="#CE93D8", font=("", 11, "bold"))
            fc_fr.pack(fill=tk.X, padx=14, pady=6)

            # 表头 + 网格布局
            fc_wrap = tk.Frame(fc_fr, bg="#1a1a2e")
            fc_wrap.pack(fill=tk.X, padx=6, pady=4)

            pattern_keys = [p[:4] for p, _ in probs]  # 用概率分布里的顺序 (从高到低)
            factor_names = list(contrib.keys())

            # 第一格空白
            tk.Label(fc_wrap, text="", width=9, bg="#1a1a2e").grid(row=0, column=0)
            for j, pk in enumerate(pattern_keys):
                color = "#FFD54F" if pk == best[:4] else "#B0BEC5"
                tk.Label(fc_wrap, text=pk, width=8, bg="#1a1a2e", fg=color,
                         font=("", 9, "bold")).grid(row=0, column=j+1)

            # 数据行
            row_totals = {j: 0.0 for j in range(len(pattern_keys))}
            for i, fn in enumerate(factor_names):
                tk.Label(fc_wrap, text=fn, width=9, bg="#1a1a2e", fg="#A5D6A7",
                         font=("", 9)).grid(row=i+1, column=0, sticky="w")
                for j, pk in enumerate(pattern_keys):
                    # 找完整 key
                    full_key = None
                    for k in contrib[fn]:
                        if k.startswith(pk): full_key = k; break
                    v = contrib[fn].get(full_key, 0.0) if full_key else 0.0
                    row_totals[j] += v
                    if v > 0.001:
                        cell_bg = "#4A148C" if pk == best[:4] else "#263238"
                        cell_fg = "#FFD54F" if pk == best[:4] else "#E0E0E0"
                        tk.Label(fc_wrap, text=f"+{v*100:.0f}%", width=8,
                                 bg=cell_bg, fg=cell_fg, font=("", 9, "bold")
                                 ).grid(row=i+1, column=j+1)
                    else:
                        tk.Label(fc_wrap, text="·", width=8, bg="#1a1a2e", fg="#37474F"
                                 ).grid(row=i+1, column=j+1)

            # 合计行
            tk.Label(fc_wrap, text="合计", width=9, bg="#1a1a2e", fg="#FFD54F",
                     font=("", 9, "bold")).grid(row=len(factor_names)+1, column=0, sticky="w")
            for j, pk in enumerate(pattern_keys):
                v = row_totals[j]
                final_fg = "#FFD54F" if pk == best[:4] else "#E0E0E0"
                tk.Label(fc_wrap, text=f"{v*100:.0f}%", width=8,
                         bg="#311B92" if pk == best[:4] else "#1a1a2e",
                         fg=final_fg, font=("", 10, "bold")
                         ).grid(row=len(factor_names)+1, column=j+1)

            # 💡 关键发现行
            fc_hint = tk.Label(fc_fr, text="", bg="#1a1a2e", fg="#90CAF9",
                               font=("", 9), wraplength=680, justify="left")
            # 自动生成对比 hint
            if len(pattern_keys) >= 2:
                top1 = pattern_keys[0]; top2 = pattern_keys[1]
                t1_total = row_totals[0]; t2_total = row_totals[1]
                gap = (t1_total - t2_total) * 100
                # 找出哪个因子贡献了最大差距
                max_gap_factor = ""
                max_gap_val = 0
                for fn in factor_names:
                    full1 = full2 = None
                    for k in contrib[fn]:
                        if k.startswith(top1): full1 = k
                        if k.startswith(top2): full2 = k
                    v1 = contrib[fn].get(full1, 0) if full1 else 0
                    v2 = contrib[fn].get(full2, 0) if full2 else 0
                    if v1 - v2 > max_gap_val:
                        max_gap_val = v1 - v2
                        max_gap_factor = fn
                if gap > 0:
                    fc_hint.config(text=f"💡 {top1} 胜出 {gap:.0f}% 主要来自「{max_gap_factor}」贡献 {max_gap_val*100:.0f}%")
            fc_hint.pack(anchor="w", padx=8, pady=(2, 4))

        # 📍 今日状态
        state_fr = tk.LabelFrame(dlg, text="📍 今日市场状态 (T日)", bg="#1a1a2e", fg="#64B5F6", font=("", 11, "bold"))
        state_fr.pack(fill=tk.X, padx=14, pady=6)
        s = state
        items = [
            ("收盘价", f"{s['price']:.0f}  ({s['ret_pct']:+.2f}%)"),
            ("MA20 / MA60", f"{s['ma20']:.0f} / {s['ma60']:.0f}"),
            ("指数位置", s["pos_bucket"]),
            ("量能", f"{s['vol_bucket']} ({s['vol_ratio']:.1f}x)"),
            ("动量", s["mom_bucket"]),
            ("上证涨跌", f"{s['sh_pct']:+.2f}%"),
            ("情绪", f"{s['sentiment_up']*100:.0f}% 上涨" if s['sentiment_up'] is not None else "N/A"),
        ]
        for i, (k, v) in enumerate(items):
            r = i // 3; c = i % 3
            cell = tk.Frame(state_fr, bg="#1a1a2e")
            cell.grid(row=r, column=c, padx=10, pady=4, sticky="w")
            state_fr.grid_columnconfigure(c, weight=1)
            tk.Label(cell, text=k, bg="#1a1a2e", fg="#78909C",
                     font=("", 9)).pack(anchor="w")
            tk.Label(cell, text=v, bg="#1a1a2e", fg="#E0E0E0",
                     font=("", 11, "bold")).pack(anchor="w")

        # 📋 因子分析
        reason_fr = tk.LabelFrame(dlg, text="📋 因子分析 (按权重排列)", bg="#1a1a2e", fg="#A5D6A7", font=("", 11, "bold"))
        reason_fr.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)
        text = tk.Text(reason_fr, bg="#0d0d1a", fg="#E0E0E0", font=("", 10),
                      height=10, wrap="word", borderwidth=0, padx=10, pady=8)
        sb = tk.Scrollbar(reason_fr, command=text.yview)
        text.configure(yscrollcommand=sb.set)
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        for r in reasons:
            text.insert(tk.END, r + "\n\n")
        text.configure(state="disabled")

        # 底部
        tip = tk.Label(dlg,
                       text="⚠️ 推断仅供参考, 股市有风险, 下注需谨慎  |  回测验证: 相似状态胜率",
                       bg="#1a1a2e", fg="#78909C", font=("", 9))
        tip.pack(pady=4)

    # 下拉框切换 → 自动重跑 (macOS ttk.Combobox 用 <<ComboboxSelected>>)
    cb.bind("<<ComboboxSelected>>", lambda e: _on_analyze())
    gap_cb.bind("<<ComboboxSelected>>", lambda e: _on_analyze())
    win_cb.bind("<<ComboboxSelected>>", lambda e: _on_analyze())

    # ═══════════════════════════════════════════════════════
    # 🆕 Tab5: 盘中规律独立分析 (不阻塞主流程)
    # ═══════════════════════════════════════════════════════
    def _scale_str_to_int(s):
        return {"15分钟": 15, "30分钟": 30, "60分钟": 60}.get(s, 30)

    def _render_tab5_result(result):
        """Tab5 渲染: 热力图 + 表格 + 建议 + 多天数对比"""
        try:
            # 🛡️ 从 result 取 name/code, 不依赖闭包
            _name = result.get("name", "标的")
            _code = result.get("code", "")

            # 清空旧内容
            for _w in t5_heat_fr.winfo_children():
                _w.destroy()
            t5_tv.delete(*t5_tv.get_children())

            if not result.get("ok"):
                tk.Label(t5_heat_fr,
                         text=f"❌ {result.get('error', '分析失败')}",
                         bg="#F8FAFC", fg="#C62828", font=("", 11)
                         ).pack(pady=20)
                return

            windows = result.get("windows", {})
            threshold = result.get("threshold", 0.5)
            scale = result.get("scale", 30)

            # ── 1. 建议区 ──
            t5_sug_text.config(state="normal")
            t5_sug_text.delete("1.0", tk.END)
            _dr = result.get('date_range', ('?', '?'))
            if len(_dr) < 2:
                _dr = ('?', '?')
            header = (f"🕐 {_name}({_code}) 盘中规律 · {scale}min窗口 · 涨跌≥{threshold}%\n"
                      f"📅 {_dr[0]} ~ {_dr[1]} "
                      f"({result.get('trade_days', '?')}个交易日)\n" + "═" * 55 + "\n\n")
            t5_sug_text.insert(tk.END, header)
            for i, s in enumerate(result.get("suggestions", []), 1):
                t5_sug_text.insert(tk.END, f"{i}. {s}\n\n")
            if not result.get("suggestions"):
                t5_sug_text.insert(tk.END, "📊 暂无明确规律特征, 观察为主\n")
            t5_sug_text.config(state="disabled")

            # ── 2. 热力图 (用 matplotlib imshow) ──
            try:
                import matplotlib
                matplotlib.use("TkAgg")
                from matplotlib.figure import Figure
                from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
                import matplotlib.pyplot as plt
                import numpy as np

                fig = Figure(figsize=(8, 3.5), dpi=100, facecolor="#F8FAFC")
                ax = fig.add_subplot(111)

                from ui.tab_index_pattern import _WINDOWS_15, _WINDOWS_30, _WINDOWS_60
                w_def = {15: _WINDOWS_15, 30: _WINDOWS_30, 60: _WINDOWS_60}.get(scale, _WINDOWS_30)
                window_labels = [w[2] for w in w_def]

                # 构造 3 行热力图: up_rate, down_rate, burst_rate
                heat = np.zeros((3, len(window_labels)))
                for j, wl in enumerate(window_labels):
                    s = windows.get(wl, {})
                    heat[0, j] = s.get('up_rate', 0)
                    heat[1, j] = s.get('down_rate', 0)
                    heat[2, j] = s.get('burst_rate', 0)

                # 归一化到 0-1 给 colormap
                vmax = max(heat.max(), 1)

                # 3 行分别用红色(暴涨)、紫色(暴跌)、橙色(活跃)
                row_colors = ['YlGn', 'YlOrRd', 'BuPu']
                row_titles = ['🟢 暴涨概率%', '🔴 暴跌概率%', '⚡ 活跃(暴涨+暴跌)%']

                # 拼一个大热力图
                im = ax.imshow(heat, aspect='auto', cmap='RdYlGn',
                               vmin=0, vmax=vmax, interpolation='nearest')

                # 每行用不同颜色叠加 (实际用 RGB 混合)
                ax.set_yticks(range(3))
                ax.set_yticklabels(row_titles, fontsize=9)
                ax.set_xticks(range(len(window_labels)))
                ax.set_xticklabels(window_labels, fontsize=7, rotation=30, ha='right')

                # 每个格子里写数值
                for i in range(3):
                    for j in range(len(window_labels)):
                        val = heat[i, j]
                        txt_color = "white" if val > vmax * 0.5 else "black"
                        ax.text(j, i, f"{val:.0f}%", ha='center', va='center',
                                fontsize=8, fontweight='bold', color=txt_color)

                # 自定义 colormap: 上行绿, 下行红
                from matplotlib.colors import LinearSegmentedColormap
                green_cm = LinearSegmentedColormap.from_list('up_green',
                            ['#E8F5E9', '#66BB6A', '#1B5E20'])
                red_cm = LinearSegmentedColormap.from_list('down_red',
                            ['#FFEBEE', '#EF5350', '#B71C1C'])
                purple_cm = LinearSegmentedColormap.from_list('burst_purple',
                            ['#F3E5F5', '#AB47BC', '#4A148C'])

                # 画三个小热力图替代 (更直观)
                fig.clear()
                axes_arr = [
                    fig.add_subplot(3, 1, 1),
                    fig.add_subplot(3, 1, 2),
                    fig.add_subplot(3, 1, 3),
                ]
                cms = [green_cm, red_cm, purple_cm]
                row_titles = ['🟢 暴涨概率 (涨≥' + str(threshold) + '%)',
                              '🔴 暴跌概率 (跌≥' + str(threshold) + '%)',
                              '⚡ 活跃窗口概率 (|涨跌幅|≥' + str(threshold) + '%)']

                for ri, (ax_i, cm_i, title_i) in enumerate(zip(axes_arr, cms, row_titles)):
                    row_data = heat[ri:ri+1, :]
                    im_i = ax_i.imshow(row_data, aspect='auto', cmap=cm_i,
                                       vmin=0, vmax=max(vmax, 2))
                    ax_i.set_title(title_i, fontsize=10, fontweight='bold', loc='left', pad=3)
                    ax_i.set_yticks([])
                    if ri == 2:  # 最后一行才显示 x 轴
                        ax_i.set_xticks(range(len(window_labels)))
                        ax_i.set_xticklabels(window_labels, fontsize=7, rotation=30, ha='right')
                    else:
                        ax_i.set_xticks([])
                    # 格子数值
                    for j in range(len(window_labels)):
                        val = heat[ri, j]
                        txt_color = "white" if val > vmax * 0.4 else "black"
                        ax_i.text(j, 0, f"{val:.0f}", ha='center', va='center',
                                  fontsize=7, fontweight='bold', color=txt_color)
                fig.tight_layout(h_pad=0.3)

                canvas = FigureCanvasTkAgg(fig, master=t5_heat_fr)
                canvas.draw()
                canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

            except Exception as _e_heat:
                import traceback; traceback.print_exc()
                tk.Label(t5_heat_fr, text=f"❌ 热力图渲染失败: {_e_heat}",
                         bg="#F8FAFC", fg="#C62828").pack(pady=10)

            # ── 3. 右侧表格 (按 up_rate 排序) ──
            sorted_w = sorted(windows.items(), key=lambda x: -x[1].get('up_rate', 0))
            for wl, s in sorted_w:
                vals = (wl,
                        f"{s['up_rate']:.1f}%",
                        f"{s['down_rate']:.1f}%",
                        f"{s['avg_pct']:+.2f}%",
                        f"{s['burst_rate']:.1f}%")
                row_id = t5_tv.insert("", tk.END, values=vals)
                # 行颜色: up_rate 高 → 绿色背景, down_rate 高 → 红色背景
                if s['up_rate'] >= 30:
                    t5_tv.tag_configure("best", background="#E8F5E9")
                    t5_tv.item(row_id, tags=("best",))
                elif s['down_rate'] >= 20:
                    t5_tv.tag_configure("worst", background="#FFEBEE")
                    t5_tv.item(row_id, tags=("worst",))

            # ── 4. 右侧: 多天数窗口对比 ──
            for _w in t5_days_fr.winfo_children():
                _w.destroy()
            tk.Label(t5_days_fr, text="近N天暴涨/暴跌窗口数对比:",
                     bg="#F8FAFC", fg="#00695C", font=("", 9, "bold")
                     ).pack(anchor="w", padx=4, pady=(4, 2))
            for ndays, info in sorted(result.get("by_days", {}).items()):
                row = tk.Frame(t5_days_fr, bg="#F8FAFC")
                row.pack(fill=tk.X, padx=4, pady=1)
                tk.Label(row, text=f"近{ndays}天 ({info.get('trade_days', '?')}日)",
                         bg="#F8FAFC", fg="#555", font=("", 9)
                         ).pack(side=tk.LEFT)
                tk.Label(row, text=f"🟢{info.get('up_windows', 0)}  🔴{info.get('down_windows', 0)}",
                         bg="#F8FAFC", fg="#00695C", font=("", 9, "bold")
                         ).pack(side=tk.RIGHT)
                _dr2 = info.get('date_range', ('', ''))
                _dr_label = _dr2[0][5:] if isinstance(_dr2, (tuple, list)) and len(_dr2) >= 2 else ''
                tk.Label(row, text=f"  {_dr_label}",
                         bg="#F8FAFC", fg="#9E9E9E", font=("", 8)
                         ).pack(side=tk.RIGHT)

            t5_status.set(f"✅ 完成 | {result['trade_days']}日 | {scale}min | 阈值≥{threshold}%"
                          f" | 数据截至 {result.get('data_until', '?')}")

        except Exception as _e:
            import traceback; traceback.print_exc()
            # 🆕 写入完整 traceback 到 status, 方便用户截图定位
            tb_str = traceback.format_exc()
            t5_status.set(f"❌ 渲染失败: {_e}")
            print(f"[Tab5_Render_Error]\n{tb_str}")

    def _render_analog_result(res):
        """类比日统计渲染: 建议 + 半小时均值表 + 类比日明细"""
        try:
            _name = res.get("name", "标的")
            _code = res.get("code", "")
            for _w in t5_heat_fr.winfo_children():
                _w.destroy()
            t5_an_tv.delete(*t5_an_tv.get_children())

            if not res.get("ok"):
                tk.Label(t5_heat_fr,
                         text=f"❌ {res.get('error', '分析失败')}",
                         bg="#F8FAFC", fg="#C62828", font=("", 11)
                         ).pack(pady=20)
                t5_status.set(f"❌ {res.get('error', '类比日分析失败')}")
                return

            target = res.get("target_date", "")
            wd = res.get("target_wd", "")
            t5_sug_text.config(state="normal")
            t5_sug_text.delete("1.0", tk.END)
            t5_sug_text.insert(
                tk.END,
                f"📅 {_name}({_code}) 类比日统计 · 目标 {target}（周{wd}）"
                f" · {res.get('trade_days', '?')}个交易日"
                f" · 数据截至 {res.get('data_until', '?')}\n" + "═" * 55 + "\n\n")
            for i, s in enumerate(res.get("suggestions", []), 1):
                t5_sug_text.insert(tk.END, f"{i}. {s}\n\n")
            t5_sug_text.config(state="disabled")

            # 半小时聚合表
            tk.Label(t5_heat_fr, text="📊 类比日半小时均值路径",
                     bg="#F8FAFC", fg="#00695C",
                     font=("", 10, "bold")).pack(anchor="w", padx=6, pady=(4, 2))
            tv = ttk.Treeview(
                t5_heat_fr,
                columns=("slot", "avg", "up", "hi", "lo"),
                show="headings", height=9)
            for c, t, w in (("slot", "时段", 90), ("avg", "均值%", 70),
                            ("up", "上涨概率%", 85), ("hi", "最高点概率%", 95),
                            ("lo", "最低点概率%", 95)):
                tv.heading(c, text=t)
                tv.column(c, width=w, anchor="center")
            tv.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
            for s in res.get("slots", []):
                tv.insert("", "end", values=(
                    s["slot"], f"{s['avg']:+.2f}", f"{s['up_prob']}%",
                    f"{s['high_prob']}%", f"{s['low_prob']}%"))

            # 类比日明细
            for a in res.get("analogs", []):
                t5_an_tv.insert("", "end", values=(
                    a["date"], a.get("wd", ""),
                    f"{a['half']:+.2f}" if a.get("half") is not None else "—",
                    f"{a['close']:+.2f}" if a.get("close") is not None else "—",
                    a.get("high_slot", "—"), a.get("low_slot", "—"),
                    f"{a.get('dist', 0):.2f}"))

            sm = res.get("summary", {})
            t5_status.set(f"✅ 类比日完成 | 目标 {target} | 匹配度 "
                          f"{sm.get('match', '?')}% | 上涨概率 "
                          f"{sm.get('up_prob', '?')}%")
        except Exception as _e:
            import traceback
            traceback.print_exc()
            t5_status.set(f"❌ 类比日渲染失败: {_e}")

    def _on_tab5_click():
        """独立触发 Tab5 盘中规律分析"""
        if t5_btn.cget("state") == "disabled":
            return
        t5_btn.config(state="disabled")
        t5_status.set("⏳ 拉分钟级数据... 新浪API...")

        # 先从 combo_var 拿到当前选中的标的
        sel_text = combo_var.get()
        _sel_name, _sel_code, _sel_kind, _need = _parse_selection(sel_text)
        if _sel_code is None:
            t5_status.set("❌ 请先选择有效标的"); t5_btn.config(state="normal")
            return

        scale = _scale_str_to_int(t5_scale_var.get())
        threshold = float(t5_th_var.get())
        _mode = t5_mode_var.get()
        _tgt_raw = (t5_date_var.get() or "").strip()
        _target_date = (None if _tgt_raw in ("", "当日", "今日", "今天")
                        else _tgt_raw)
        _top_k = int(t5_k_var.get() or 10)

        def _worker5():
            try:
                if _mode == "类比日统计":
                    _result = analyze_analog_days(
                        _sel_code, kind=_sel_kind,
                        target_date=_target_date, top_k=_top_k)
                    _result["name"] = _sel_name
                    win.after(0, lambda: _render_analog_result(_result))
                else:
                    # 日线级别走 fetch_kline, 分钟级走新浪
                    _result = analyze_intraday_patterns(
                        _sel_code, kind=_sel_kind, scale=scale, threshold=threshold
                    )
                    # 🛡️ 把 name 塞进 result 避免闭包变量失效
                    _result["name"] = _sel_name
                    win.after(0, lambda: _render_tab5_result(_result))
            except Exception as _e5:
                import traceback; traceback.print_exc()
                win.after(0, lambda: t5_status.set(f"❌ {_e5}"))
                win.after(0, lambda: t5_btn.config(state="normal"))
            else:
                win.after(0, lambda: t5_btn.config(state="normal"))

        threading.Thread(target=_worker5, daemon=True).start()

    t5_btn.config(command=_on_tab5_click)
    # 切换标的/窗口/阈值时自动重新分析
    t5_scale_cb.bind("<<ComboboxSelected>>", lambda e: _on_tab5_click())
    t5_th_cb.bind("<<ComboboxSelected>>", lambda e: _on_tab5_click())

    # 自动跑一次 (默认选中项) — 延迟到 mainloop 稳定后
    try:
        win.after(500, _on_analyze)
    except RuntimeError:
        try:
            win.after(1000, _on_analyze)
        except Exception:
            pass

    # ── ⏰ 每 3 分钟自动统计最新数据（窗口/标签仍打开时） ──
    _auto_id = [None]

    def _schedule_auto():
        try:
            if _auto_id[0]:
                win.after_cancel(_auto_id[0])
        except Exception:
            pass
        try:
            if win.winfo_exists():
                _auto_id[0] = win.after(180000, _auto_tick)
        except Exception:
            pass

    def _auto_tick():
        _auto_id[0] = None
        try:
            if not win.winfo_exists():
                return
            if analyze_btn.cget("state") != "disabled":
                print("[📊index_pattern] ⏰ 指数统计 3分钟自动刷新最新数据...",
                      flush=True)
                _on_analyze()
        except Exception:
            pass
        _schedule_auto()

    _schedule_auto()

    # ═══════════════════════════════════════════════════════════════
    # 🖱 各子 Tab 点击 → 立即重新统计并刷新显示
    # ═══════════════════════════════════════════════════════════════
    def _refresh_stats():
        """统计与建议 / 每日明细 / 多维可视化 / 明日走势 / 奇迹日预警"""
        if str(analyze_btn.cget("state")) == "disabled":
            return
        if _time.time() - _stats_ref.get("ts", 0.0) < 45:
            return
        print("[📊index_pattern] 🖱 子Tab切换 → 重新统计主数据", flush=True)
        _on_analyze()

    def _refresh_stock_analog():
        fn = getattr(tab_stock, "_sa_refresh", None)
        if callable(fn):
            fn()

    for _tf in (tab1, tab2, tab3, tab4, tab6):
        _register_refresh(_tf, _refresh_stats, 0)
    _register_refresh(tab5, _on_tab5_click, 20)
    if callable(_ov_run_up):
        _register_refresh(tab7, _ov_run_up, 20)
    if callable(_ov_run_down):
        _register_refresh(tab8, _ov_run_down, 20)
    _register_refresh(tab_stock, _refresh_stock_analog, 20)

    # 打开后自动跑一次当前可见子 Tab（默认「🌍 外围大涨」）
    try:
        win.after(2000, lambda: _refresh_tab(nb.select(), force=True))
    except Exception:
        pass

    # 供外部（操盘计划「📈 指数形态」Tab 再次点击）触发刷新
    try:
        win._ip_refresh = lambda: _refresh_tab(nb.select(), force=True)
    except Exception:
        pass

    return win
