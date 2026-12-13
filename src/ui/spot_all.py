# -*- coding: utf-8 -*-
"""全市场 A 股快照（多源降级）

背景：akshare 的 stock_zh_a_spot_em / stock_sh_a_spot_em 在东财限流时
经常抛 RemoteDisconnected，导致「底部强庄 / 卧槽马 / 主升浪」等选股
全部失败。这里改为：
  ① 直接请求东财 push2 分页接口（pz=50，多主机轮换 + 重试）；
  ② 新浪行情列表（代码/名称/涨跌幅/换手/流通市值）
     + 腾讯批量行情（补真实量比）；
  ③ akshare 原接口兜底；
  ④ 全部失败时读取本机最近一次成功快照（默认 24 小时内）。

统一返回列：code / name / price / pct / vr_spot / turn / mcap(亿元)。
"""
from __future__ import annotations

import math
import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

_PZ = 50
_UT = "bd1d9ddb04089700cf9c27f6f7426281"
_FS = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
_FIELDS = "f2,f3,f6,f8,f10,f12,f14,f20,f21"
_HOSTS = ("https://push2.eastmoney.com",
          "https://82.push2.eastmoney.com",
          "https://23.push2.eastmoney.com")
_HDR = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0 Safari/537.36"),
    "Referer": "https://quote.eastmoney.com/",
}
_CACHE = os.path.join(os.path.expanduser("~"), ".stockyidong_spot_cache.pkl")
_CACHE_TTL = 24 * 3600


def _num(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


def _log(log, msg):
    if log:
        try:
            log(msg)
        except Exception:
            pass


# ═════════════════ ① 东财 push2 直连 ═════════════════
def _em_page(pn, pz=_PZ, host=_HOSTS[0]):
    import requests
    p = {"pn": pn, "pz": pz, "po": 1, "np": 1, "ut": _UT,
         "fltt": 2, "invt": 2, "fid": "f3", "fs": _FS, "fields": _FIELDS}
    r = requests.get(host + "/api/qt/clist/get", params=p,
                     headers=_HDR, timeout=8)
    d = r.json().get("data") or {}
    return int(d.get("total") or 0), (d.get("diff") or [])


def _em_page_retry(pn, tries=3):
    last = None
    for k in range(tries):
        host = _HOSTS[k % len(_HOSTS)]
        try:
            total, diff = _em_page(pn, host=host)
            if diff:
                return total, diff
            last = RuntimeError(f"第 {pn} 页返回空数据")
        except Exception as e:
            last = e
        time.sleep(0.3 * (k + 1))
    raise RuntimeError(f"东财第 {pn} 页失败：{last}")


def _spot_em(log=None):
    total, first = _em_page_retry(1)
    if not total:
        raise RuntimeError("东财快照返回空")
    _log(log, f"   · 东财直连 {total} 只，分 {math.ceil(total / _PZ)} 页拉取…")
    rows = list(first)
    pages = range(2, math.ceil(total / _PZ) + 1)
    bad = 0
    with ThreadPoolExecutor(max_workers=5) as ex:
        futs = {ex.submit(_em_page_retry, pn): pn for pn in pages}
        for fu, pn in futs.items():
            try:
                _, diff = fu.result()
                rows += diff
            except Exception:
                bad += 1
    if len(rows) < total * 0.9:
        raise RuntimeError(f"东财快照不完整（{len(rows)}/{total}，失败 {bad} 页）")
    out = []
    for d in rows:
        code = str(d.get("f12") or "").zfill(6)
        if len(code) != 6 or not code.isdigit():
            continue
        out.append({"code": code, "name": str(d.get("f14") or ""),
                    "price": _num(d.get("f2")), "pct": _num(d.get("f3")),
                    "vr_spot": _num(d.get("f10")), "turn": _num(d.get("f8")),
                    "mcap": _num(d.get("f21")) / 1e8})
    df = pd.DataFrame(out)
    if df.empty:
        raise RuntimeError("东财快照解析为空")
    return df


# ═════════════════ ② 新浪列表 + 腾讯量比 ═════════════════
def _sina_page(pn, num=100):
    import requests
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/"
           "json_v2.php/Market_Center.getHQNodeData")
    p = {"page": pn, "num": num, "sort": "symbol", "asc": 1,
         "node": "hs_a", "symbol": "", "_s_r_a": "page"}
    r = requests.get(url, params=p, timeout=10,
                     headers={**_HDR,
                              "Referer": "https://vip.stock.finance.sina.com.cn/"})
    txt = r.text.strip()
    if not txt or txt in ("null", "[]"):
        return []
    import json
    return json.loads(txt) or []


def _sina_list(log=None):
    rows, pn = [], 1
    while pn <= 80:
        try:
            part = _sina_page(pn)
        except Exception as e:
            print(f"[快照] 新浪第 {pn} 页失败: {e}", flush=True)
            part = []
        if not part:
            break
        rows += part
        if len(part) < 100:
            break
        pn += 1
    if len(rows) < 3000:
        raise RuntimeError(f"新浪列表不足（{len(rows)} 只）")
    _log(log, f"   · 新浪列表 {len(rows)} 只，补腾讯量比…")
    out = []
    for d in rows:
        code = str(d.get("code") or "").zfill(6)
        if len(code) != 6 or not code.isdigit():
            continue
        out.append({"code": code, "name": str(d.get("name") or ""),
                    "price": _num(d.get("trade")),
                    "pct": _num(d.get("changepercent")),
                    "vr_spot": 0.0,
                    "turn": _num(d.get("turnoverratio")),
                    "mcap": _num(d.get("nmc")) / 1e4})
    return pd.DataFrame(out)


def _tencent_batch(codes):
    """腾讯批量行情：价格/涨跌幅/换手/流通市值/量比。"""
    import requests
    syms = [("sh" if c.startswith(("6", "9")) else
             "bj" if c.startswith(("4", "8", "92")) else "sz") + c
            for c in codes]
    r = requests.get("https://qt.gtimg.cn/q=" + ",".join(syms),
                     headers={**_HDR, "Referer": "https://gu.qq.com/"},
                     timeout=12)
    r.encoding = "gbk"
    out = {}
    for line in r.text.split(";"):
        p = line.strip().split("~")
        if len(p) < 50:
            continue
        try:
            code = str(p[2]).zfill(6)
            out[code] = {"price": _num(p[3]), "pct": _num(p[32]),
                         "turn": _num(p[38]), "mcap": _num(p[44]),
                         "vr_spot": _num(p[49])}
        except Exception:
            continue
    return out


def _spot_sina_tencent(log=None):
    df = _sina_list(log)
    codes = df["code"].tolist()
    got, done = {}, 0
    chunks = [codes[i:i + 100] for i in range(0, len(codes), 100)]
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_tencent_batch, c) for c in chunks]
        for fu in futs:
            try:
                got.update(fu.result())
            except Exception:
                pass
            done += 1
    if len(got) < len(codes) * 0.5:
        raise RuntimeError(f"腾讯行情覆盖不足（{len(got)}/{len(codes)}）")
    for k in ("price", "pct", "turn", "mcap", "vr_spot"):
        df[k] = [got.get(c, {}).get(k, v)
                 for c, v in zip(df["code"], df[k])]
    return df


# ═════════════════ ③ akshare 兜底 ═════════════════
def _spot_akshare(log=None):
    import akshare as ak
    df = ak.stock_zh_a_spot_em()
    if df is None or df.empty:
        raise RuntimeError("akshare 快照为空")
    _log(log, f"   · akshare 快照 {len(df)} 只")
    for c in ("代码", "名称", "涨跌幅", "量比", "换手率", "流通市值"):
        if c not in df.columns:
            df[c] = 0
    return pd.DataFrame({
        "code": df["代码"].astype(str).str.zfill(6),
        "name": df["名称"].astype(str),
        "price": df["最新价"].map(_num) if "最新价" in df.columns else 0.0,
        "pct": df["涨跌幅"].map(_num),
        "vr_spot": df["量比"].map(_num),
        "turn": df["换手率"].map(_num),
        "mcap": df["流通市值"].map(_num) / 1e8})


# ═════════════════ 缓存 ═════════════════
def _save_cache(df):
    try:
        with open(_CACHE, "wb") as f:
            pickle.dump({"ts": time.time(), "df": df}, f)
    except Exception:
        pass


def _load_cache(max_age=_CACHE_TTL):
    try:
        with open(_CACHE, "rb") as f:
            obj = pickle.load(f)
        if time.time() - float(obj.get("ts", 0)) > max_age:
            return None
        df = obj.get("df")
        if isinstance(df, pd.DataFrame) and not df.empty:
            return df
    except Exception:
        pass
    return None


# ═════════════════ 统一入口 ═════════════════
def spot_all(log=None):
    """返回全市场快照 DataFrame；失败时抛出汇总错误。"""
    errs = []
    for name, fn in (("新浪+腾讯", _spot_sina_tencent),
                     ("东财直连", _spot_em),
                     ("akshare", _spot_akshare)):
        t0 = time.time()
        try:
            df = fn(log)
            if df is not None and len(df) >= 3000:
                _log(log, f"   · {name} 成功：{len(df)} 只，"
                          f"{time.time() - t0:.1f}s")
                _save_cache(df)
                return df
            errs.append(f"{name}: 数据不足（{0 if df is None else len(df)} 只）")
        except Exception as e:
            errs.append(f"{name}: {str(e)[:80]}")
            _log(log, f"   · {name} 失败，切换下一数据源…")
    df = _load_cache()
    if df is not None:
        _log(log, "   · ⚠ 实时行情不可用，使用本机最近一次快照")
        return df
    raise RuntimeError("；".join(errs))
