"""指数历史行情多源直连 (替代 akshare.index_zh_a_hist)。

背景:
    akshare.index_zh_a_hist 每次调用都会先请求
    https://push2.eastmoney.com/api/qt/clist/get 拉「指数代码 → 市场号」映射表。
    该接口在部分网络环境下会被直接断开 (RemoteDisconnected),
    导致估值走势 / 资金变化 / 市场点位等功能全部报「数据拉取失败」。

数据源优先级:
    1. 雪球 stock.xueqiu.com  (含成交额/换手率, 最完整, 实测最稳)
    2. 东方财富 push2his      (含成交额, 偶发连接被断)
    3. 腾讯 web.ifzq.gtimg.cn (无成交额, 仅价格/成交量兜底)
    4. 原生 akshare           (接口恢复时可用)

对外:
    fetch_index_hist(symbol, period, start_date, end_date) -> DataFrame (列与 akshare 一致)
    install_patch() -> 全局替换 akshare.index_zh_a_hist
"""
from __future__ import annotations

import datetime as _dt
import threading
import time

import pandas as pd
import requests

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

_KLT = {"daily": 101, "weekly": 102, "monthly": 103}

# 与 akshare.index_zh_a_hist 一致的列
_COLS = ["日期", "开盘", "收盘", "最高", "最低", "成交量", "成交额",
         "振幅", "涨跌幅", "涨跌额", "换手率"]

_cache: dict[tuple, pd.DataFrame] = {}
_lock = threading.Lock()

# ── 雪球会话 (需要先访问首页拿 cookie) ──
_xq_session: requests.Session | None = None
_xq_lock = threading.Lock()


# ═════════ 工具 ═════════
def _em_secid(code: str) -> str:
    return f"0.{code}" if str(code).startswith("399") else f"1.{code}"


def _xq_symbol(code: str) -> str:
    return f"SZ{code}" if str(code).startswith("399") else f"SH{code}"


def _tx_code(code: str) -> str:
    return f"sz{code}" if str(code).startswith("399") else f"sh{code}"


def _norm_date(s: str | None, default: str) -> str:
    s = (s or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return default


def _slice(df: pd.DataFrame, start_date: str, end_date: str) -> pd.DataFrame:
    df = df.copy()
    df["日期"] = df["日期"].astype(str)
    lo = _norm_date(start_date, "1970-01-01")
    hi = _norm_date(end_date, "2222-01-01")
    df = df[(df["日期"] >= lo) & (df["日期"] <= hi)]
    return df.reset_index(drop=True)


def _to_period(df: pd.DataFrame, period: str) -> pd.DataFrame:
    """日线 → 周线/月线 (仅雪球/腾讯兜底时使用)"""
    if period == "daily" or df.empty:
        return df
    d = df.copy()
    d["日期"] = pd.to_datetime(d["日期"])
    rule = "W-FRI" if period == "weekly" else "ME"
    g = d.set_index("日期").resample(rule)
    out = pd.DataFrame({
        "开盘": g["开盘"].first(),
        "收盘": g["收盘"].last(),
        "最高": g["最高"].max(),
        "最低": g["最低"].min(),
        "成交量": g["成交量"].sum(),
        "成交额": g["成交额"].sum(),
    }).dropna(subset=["收盘"])
    out.insert(0, "日期", out.index.strftime("%Y-%m-%d"))
    prev = out["收盘"].shift(1)
    out["涨跌额"] = (out["收盘"] - prev).round(3)
    out["涨跌幅"] = ((out["收盘"] / prev - 1) * 100).round(2)
    out["振幅"] = ((out["最高"] - out["最低"]) / prev * 100).round(2)
    out["换手率"] = float("nan")
    out = out[out.index.strftime("%Y-%m-%d") <= _dt.date.today().strftime("%Y-%m-%d")]
    return out[_COLS].reset_index(drop=True)


# ═════════ 源 1: 雪球 ═════════
def _xq_get(url: str, params: dict, referer_sym: str):
    global _xq_session
    with _xq_lock:
        if _xq_session is None:
            s = requests.Session()
            s.headers.update({"User-Agent": _UA})
            s.get("https://xueqiu.com/", timeout=10)
            _xq_session = s
        sess = _xq_session
    return sess.get(url, params=params, timeout=15,
                    headers={"Referer": f"https://xueqiu.com/S/{referer_sym}"})


def _fetch_xueqiu(code: str, period: str, start_date: str, end_date: str) -> pd.DataFrame:
    global _xq_session
    sym = _xq_symbol(code)
    url = "https://stock.xueqiu.com/v5/stock/chart/kline.json"
    params = {"symbol": sym, "begin": int(time.time() * 1000), "period": "day",
              "type": "before", "count": -1400, "indicator": "kline"}

    r = _xq_get(url, params, sym)
    if r.status_code in (401, 403):
        with _xq_lock:  # cookie 失效, 重建会话后重试一次
            _xq_session = None
        r = _xq_get(url, params, sym)
    r.raise_for_status()
    payload = (r.json() or {}).get("data") or {}
    items = payload.get("item") or []
    if not items:
        raise ValueError("empty xueqiu data")

    rows = []
    prev_close = None
    for it in items:
        # 列序: timestamp, volume, open, high, low, close, chg, percent, turnoverrate, amount
        ts, vol, o, h, l, c, chg, pct, turn, amt = it[:10]
        date = _dt.datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d")
        if pct is None and prev_close:
            pct = (c - prev_close) / prev_close * 100
        if chg is None and prev_close:
            chg = c - prev_close
        prev_close = c
        amp = (h - l) / prev_close * 100 if prev_close else None
        rows.append([
            date, o, c, h, l,
            None if vol is None else vol / 100.0,          # 股 → 手
            amt,
            round(amp, 2) if amp is not None else None,
            round(pct, 2) if pct is not None else None,
            round(chg, 3) if chg is not None else None,
            turn,
        ])
    df = pd.DataFrame(rows, columns=_COLS)
    df = _to_period(df, period)
    return _slice(df, start_date, end_date)


# ═════════ 源 2: 东方财富 ═════════
def _fetch_eastmoney(code: str, period: str, start_date: str, end_date: str) -> pd.DataFrame:
    resp = requests.get(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get",
        params={
            "secid": _em_secid(code),
            "ut": "7eea3edcaed734bea9cbfc24409ed989",
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            "klt": str(_KLT.get(period, 101)), "fqt": "1", "beg": "0", "end": "20500101",
        },
        timeout=12,
        headers={"User-Agent": _UA, "Referer": "https://quote.eastmoney.com/"},
    )
    resp.raise_for_status()
    klines = ((resp.json() or {}).get("data") or {}).get("klines") or []
    if not klines:
        raise ValueError("empty eastmoney klines")
    df = pd.DataFrame([k.split(",") for k in klines], columns=_COLS)
    for col in _COLS[1:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return _slice(df, start_date, end_date)


# ═════════ 源 3: 腾讯 ═════════
def _fetch_tencent(code: str, period: str, start_date: str, end_date: str) -> pd.DataFrame:
    resp = requests.get(
        "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
        params={"param": f"{_tx_code(code)},day,,,1400,qfq"},
        timeout=12, headers={"User-Agent": _UA},
    )
    resp.raise_for_status()
    node = (resp.json().get("data") or {}).get(_tx_code(code)) or {}
    klines = node.get("day") or node.get("qfqday") or []
    if not klines:
        raise ValueError("empty tencent klines")
    rows = []
    prev_close = None
    for k in klines:
        d, o, c, h, l, v = k[0], float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])
        pct = (c - prev_close) / prev_close * 100 if prev_close else None
        chg = c - prev_close if prev_close else None
        amp = (h - l) / prev_close * 100 if prev_close else None
        prev_close = c
        rows.append([d, o, c, h, l, v,
                     None,
                     round(amp, 2) if amp is not None else None,
                     round(pct, 2) if pct is not None else None,
                     round(chg, 3) if chg is not None else None,
                     None])
    df = pd.DataFrame(rows, columns=_COLS)
    df = _to_period(df, period)
    return _slice(df, start_date, end_date)


# ═════════ 对外 ═════════
_SOURCES = (
    ("雪球", _fetch_xueqiu),
    ("东方财富", _fetch_eastmoney),
    ("腾讯", _fetch_tencent),
)


def fetch_index_hist(symbol: str, period: str = "daily",
                     start_date: str = "19700101", end_date: str = "22220101") -> pd.DataFrame:
    """指数历史行情, 列与 akshare.index_zh_a_hist 一致 (日期/开盘/收盘/最高/最低/成交量/成交额/振幅/涨跌幅/涨跌额/换手率)。"""
    symbol = str(symbol).strip().replace("sh", "").replace("sz", "")
    key = (symbol, period, start_date, end_date)
    with _lock:
        if key in _cache:
            return _cache[key].copy()

    df = pd.DataFrame()
    for _name, fn in _SOURCES:
        try:
            df = fn(symbol, period, start_date, end_date)
            if df is not None and len(df) > 0:
                break
        except Exception:
            df = pd.DataFrame()

    if df.empty:
        import akshare as ak  # 最后回退原生实现
        df = ak.index_zh_a_hist(symbol=symbol, period=period,
                                start_date=start_date, end_date=end_date)
        df = df.reset_index(drop=True)

    # 兜底源可能缺成交额/换手率, 统一转数值避免下游计算报错
    for _c in _COLS[1:]:
        if _c in df.columns:
            df[_c] = pd.to_numeric(df[_c], errors="coerce")

    with _lock:
        _cache[key] = df
    return df.copy()


def install_patch() -> bool:
    """全局替换 akshare.index_zh_a_hist, 让所有旧调用点自动走多源直连。"""
    try:
        import akshare as ak
    except Exception:
        return False
    if getattr(ak.index_zh_a_hist, "_multi_source", False):
        return True

    def _patched(symbol: str = "000859", period: str = "daily",
                 start_date: str = "19700101", end_date: str = "22220101") -> pd.DataFrame:
        return fetch_index_hist(symbol, period, start_date, end_date)

    _patched._multi_source = True
    ak.index_zh_a_hist = _patched
    return True