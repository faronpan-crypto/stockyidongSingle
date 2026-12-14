# -*- coding: utf-8 -*-
"""🎯 确定性买卖点

四个 Tab：
  1. 📖 作战框架   —— 三层逻辑 / 盈亏比优先 / 交割单四步 / 四类买点 / 量能标准
  2. 🚦 环境闸门   —— 大盘 + 主线板块 + 妖股三源 → 今天允许多大仓位
  3. 🎯 确定性扫描 —— 用真实 K 线 + 量能 + 位置 + 板块打分，右侧 K 线标注买卖点
  4. 📋 交割单复盘 —— 录入/导入交割单，按标签统计胜率、盈亏比、期望值

数据来源：操盘存档（大盘/板块）、妖股库存、AKShare 日 K（东财 → 新浪兜底）
"""
import os
import csv
import json
import time as _t
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime

# ══════════ 缓存 / 文件 ══════════
_CERT_CACHE = {}                       # (code, kind) → (df, ts)
_CERT_TTL = 600
_TRADE_FILE = os.path.expanduser("~/.stockyidong_trades.json")

_CERT_HELP = """【🎯 确定性：三层逻辑】

一、盈亏比优先于胜率（索罗斯）
  判断对错不重要，重要的是对时赚多少、错时亏多少。
  对时赚 1 块、错时亏 10 块，判断再准也撑不住；
  反过来判断平平、盈亏比够厚，长期也能翻身。
  → 下单前顺序：先问「错了亏多少」，再问「对了赚多少」，
    最后才问「有多大概率」。顺序颠倒，仓位一定失控。

二、熊市与牛市，两套打法
  熊市比稳，拼谁活得久：满仓出击的前提是「确定性」，
  是算过账之后的一击，不是情绪上头的一击。
  牛市才在选股和节奏上做文章。
  行情不好时仓位很少超过十分之一——空仓也是一种仓位。

三、小资金先练能力
  一亿以内都算小资金，可以等盘面出现反转动作再出手。
  有天赋：以攻代守，在好行情里把利润垫赚够；
  能力不够：少投入、边学边练，别拿真金白银买还没练成的本领。

四、回撤的数学
  满仓压一只，一次黑天鹅就能把前面十次赚的还回去。
  控仓不是保守，而是让任何模式都不至于被单次失误清零。
  单笔风险 ≤ 总资金 1%~2%，连续三次判断错误也不会出局。

五、评论区最高赞的落地做法
  翻自己的盈利交割单，找出盈利单子的共同点，
  定位「模式内确定性高的买点」，才敢在那一次重仓。

────────────────────────────────
【📋 交割单复盘：四步 + 反向验证】

1. 先筛样本，别全看
   · 只取盈利单，亏损单另开一份，不要混在一起看
   · 样本 ≥30 笔才有统计意义；<20 笔容易把运气当规律
   · 剔除两类干扰单：靠大盘普涨赚的、靠单一消息/一字板赚的（不可复制）

2. 给每笔盈利单打标签（本工具「交割单复盘」Tab 的字段）
   买点类型：突破 / 回踩均线 / 缩量回调 / 首板 / 二板接力 / 反转确认
   买入时点：开盘半小时 / 午盘 / 尾盘
   大盘环境：指数在均线上方还是下方、当日涨跌家数比
   板块状态：主线还是杂毛、板块内第几波
   量能形态：放量突破 / 缩量企稳
   持有天数与最大浮盈回撤

3. 找交集（共同点）
   · 出现频率不低：一个月能遇到几次，不是三年一遇
   · 单笔平均盈利 ÷ 单笔平均亏损 ≥ 2
   · 亏损单里，这个买点出现次数明显偏少
   · 只出现 2 次、每次都大赚 → 幸存者偏差，不能重仓

4. 反向验证（最容易被跳过）
   拿筛出来的买点去亏损单里找：出现过几次、当时为什么失败。
   失败案例同样多 → 你筛出的是「看起来像」，不是真信号。
   补上失败案例的共同特征（板块不在主线、量能不足、大盘走弱），
   买点定义才算完整。

5. 落到执行
   写成可执行的一句话，例如：
   「主线板块内、指数在 20 日线上、缩量回踩 5 日线不破、次日放量确认」
   · 只在这个条件下重仓，其他情况一律轻仓或空仓
   · 先小仓验证 10 笔，胜率和盈亏比达标再放大

⚠ 常见误区：只看「我哪笔赚最多」，总结出的是运气最好的那一笔。
  要看的是分布，不是极值。

────────────────────────────────
【📐 什么叫「确定性」】

不是「一定涨」，而是信号出现后走势分布明显偏向一边。
量化门槛（两条必须同时满足）：
  · 同类信号历史胜率 ≥ 60%
  · 平均盈亏比 ≥ 2
只有胜率高而盈亏比低（赚小亏大）、或盈亏比高而胜率低（靠运气），
都不算确定性。

一、四类可验证买点
  类型      核心特征                  确认信号                         失效条件
  突破      放量越过前高/箱体上沿      量能≥前5日均量1.5倍，收盘站稳   次日缩量回落到突破位下方
  回踩      突破后缩量回抽支撑          量能萎缩至突破日一半以下，不破关键均线  放量跌破支撑
  反转      下跌末端出现止跌结构        长下影/双底、地量后首次放大      再创新低
  趋势延续  均线多头排列中的回调        回调不破20日线，MACD不背离      均线走平或死叉

二、五个加分项（本工具打分已内置）
  ① 大盘环境配合：指数在 20 日线上方，涨跌家数比 > 1
  ② 板块是主线：板块内多只个股同步走强，不是孤军
  ③ 量价一致：上涨放量、回调缩量，没有量价背离
  ④ 位置不高：第一波或第二波启动，不是连续大涨后的高位
  ⑤ 有明确止损位：跌破某个价位就证明判断错了，止损空间 ≤ 5%

三、卖点同样要「可数」
  · 止盈：达到预设盈亏比（如 2:1）分批减，或出现放量滞涨、长上影
  · 止损：跌破买入逻辑的支撑位，无条件走，不找理由
  · 时间止损：买入后 N 天不涨反跌，说明逻辑没被市场认可，也要走

四、量能确认：核心是「相对量」
  基准取前 5 日均量（波动大的用前 10 日），不用单日量对比。
  · 突破：≥1.5 倍均量且量能创近 20 日新高，次日量能 ≥ 突破日 70%
  · 回踩：缩量至突破日 50% 以下，最好接近地量
  · 反转：地量后首次放量 ≥ 前一日 1.5 倍，连续 2 日不衰减
  · 趋势延续：回调缩量、上攻放量；出现价升量减即为背离
  · 强势主线可放宽到 1.2 倍；弱势环境（指数在 20 日线下）要 2 倍以上
  · 超过 3 倍均量要警惕：多为情绪高潮或派发，不是健康突破

  三个坑：
  ① 只看放量不看位置——高位放量常是派发，低位放量才是承接
  ② 把天量当强信号——3 倍以上往往是情绪高潮
  ③ 忽略分时分布——开盘半小时冲高后缩量走弱 = 假放量

五、最容易被忽略的一条：确定性来自「排除」
  先列出所有不该买的情形，命中一条就不做：
  大盘破位 · 板块退潮 · 量能不足 · 位置过高 · 无止损位。
  剩下的机会自然少而质量高。

⚠ 把「形态好看」当确定性是最大误区：
  形态只是必要条件，量能、环境、位置三者不配合时，
  好看的形态失败率一样很高。

以上为方法论梳理，不构成投资建议，股市有风险。
"""


# ══════════ 数据与指标 ══════════

def _cert_sym(code, kind="stock"):
    code = str(code).zfill(6)
    if kind == "index":
        return ("sz" if code.startswith(("399", "899")) else "sh") + code
    return ("sh" if code.startswith(("6", "9")) else "sz") + code


def _cert_kline_fast(code, days=260, kind="stock"):
    """腾讯前复权日 K（0.2 秒级），用于扫描池批量取数。"""
    import requests
    import pandas as pd
    sym = _cert_sym(code, kind)
    hosts = ("https://ifzq.gtimg.cn/appstock/app/fqkline/get",
             "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get")
    for host in hosts:
        url = f"{host}?param={sym},day,,,{days},qfq"
        try:
            r = requests.get(url, timeout=8,
                             headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200 or not r.text.strip().startswith("{"):
                continue
            node = ((r.json() or {}).get("data") or {}).get(sym) or {}
            arr = node.get("qfqday") or node.get("day") or []
            rows = []
            for it in arr:
                if len(it) < 6:
                    continue
                rows.append({"date": str(it[0])[:10],
                             "open": float(it[1]), "close": float(it[2]),
                             "high": float(it[3]), "low": float(it[4]),
                             "volume": float(it[5])})
            if len(rows) >= 30:
                return pd.DataFrame(rows)
        except Exception as e:
            print(f"[确定性] 腾讯K线失败 {code}@{host.split('/')[2]}: {e}",
                  flush=True)
    return None


def _cert_df(code, days=260, kind="stock"):
    """带缓存的日 K：腾讯快接口优先，失败再走 AKShare。"""
    now = _t.time()
    hit = _CERT_CACHE.get((code, kind))
    if hit and now - hit[1] < _CERT_TTL:
        return hit[0].copy()
    df = _cert_kline_fast(code, days, kind)
    if df is None or len(df) < 30:
        try:
            try:
                from ui.tab_index_pattern import fetch_kline
            except Exception:
                from src.ui.tab_index_pattern import fetch_kline
            df = fetch_kline(code, kind=kind, days=days)
        except Exception as e:
            print(f"[确定性] {code} K线失败: {e}", flush=True)
            return None
    if df is None or len(df) < 30:
        return None
    _CERT_CACHE[(code, kind)] = (df.copy(), now)
    return df


def _intraday_prog():
    """当日已交易时长占比（用于盘中量能折算；收盘后为 1.0）。"""
    now = datetime.now()
    if now.weekday() >= 5:
        return 1.0
    hm = now.hour * 60 + now.minute
    if hm < 9 * 60 + 30 or hm >= 15 * 60:
        return 1.0
    if hm < 11 * 60 + 30:
        mins = hm - (9 * 60 + 30)
    elif hm < 13 * 60:
        mins = 120
    else:
        mins = 120 + (hm - 13 * 60)
    return max(0.05, min(1.0, mins / 240.0))


def _cert_ctx():
    """大盘 / 板块 / 妖股三源环境（与合力判定共用存档）。"""
    try:
        from ui.tab_kelly import _heli_judge, _latest_snap
    except Exception:
        from src.ui.tab_kelly import _heli_judge, _latest_snap
    try:
        r = _heli_judge()
    except Exception as e:
        print(f"[确定性] 环境读取失败: {e}", flush=True)
        r = {"market": {"score": 50}, "sectors": [], "sector_avg": 50,
             "yaogu": {"score": 50, "mood": ""}, "date": ""}
    snap, date = _latest_snap()
    b = ((snap or {}).get("sent") or {}).get("breadth") or {}
    up, dn = b.get("up", 0) or 0, b.get("down", 0) or 0
    ratio = (up / dn) if dn else (9.9 if up else 1.0)

    # 上证指数 20 日线 + 量能（盘中按已交易分钟折算）
    above, volx, ma20 = None, None, None
    idx = _cert_df("000001", 120, "index")
    if idx is not None and len(idx) >= 25:
        cl = [float(x) for x in idx["close"].tolist()]
        ma20 = sum(cl[-20:]) / 20
        above = cl[-1] >= ma20
        vols = [float(x) for x in idx["volume"].tolist()][-21:]
        avg = sum(vols[:-1]) / 20 if len(vols) >= 21 else 0
        raw = (vols[-1] / avg) if avg else 0
        prog = _intraday_prog()
        volx = (raw / prog) if (raw and prog < 0.95) else raw

    secs = r.get("sectors") or []
    top = secs[0] if secs else {}
    return {
        "date": date or datetime.now().strftime("%Y-%m-%d"),
        "m_score": float(r.get("market", {}).get("score", 50) or 0),
        "s_avg": float(r.get("sector_avg", 50) or 0),
        "s_top": top,
        "y_score": float(r.get("yaogu", {}).get("score", 50) or 0),
        "y_mood": str(r.get("yaogu", {}).get("mood") or ""),
        "up": up, "dn": dn, "ratio": ratio,
        "above20": above, "ma20": ma20, "volx": volx,
        "prog": _intraday_prog(),
    }


def _cert_universe(limit=26):
    """扫描池：妖股库存 + 主线前 3 个板块的成分股。"""
    try:
        from ui.tab_kelly import _last_yg, _heli_judge, _sector_stocks
    except Exception:
        from src.ui.tab_kelly import _last_yg, _heli_judge, _sector_stocks
    out, seen = [], set()

    try:
        yg = _last_yg("yaogu")
        for d in (yg.get("disc") or []):
            cd = str(d.get("code") or "").zfill(6)
            if not cd or cd in seen:
                continue
            seen.add(cd)
            out.append({"code": cd, "name": d.get("name") or "",
                        "src": "妖股池", "sec": "", "sec_score": None})
    except Exception as e:
        print(f"[确定性] 妖股池读取失败: {e}", flush=True)

    try:
        r = _heli_judge()
    except Exception:
        r = {"sectors": []}
    for s in (r.get("sectors") or [])[:3]:
        try:
            sts = _sector_stocks(s.get("name", ""), limit=6)
        except Exception:
            sts = []
        for st in sts:
            cd = st.get("code") or ""
            if not cd or cd in seen:
                continue
            seen.add(cd)
            out.append({"code": cd, "name": st.get("name") or "",
                        "src": f"主线·{s.get('name', '')}", "sec": s.get("name", ""),
                        "sec_score": s.get("score")})
    return out[:limit]


def _cert_eval(df, ctx, u):
    """对单只股票做四类买点判定 + 确定性打分。"""
    import pandas as pd

    d = df.copy()
    for c in ("open", "high", "low", "close", "volume"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["close", "volume"]).reset_index(drop=True)
    num = ["open", "high", "low", "close", "volume"]
    d[num] = d[num].ffill()
    n = len(d)
    if n < 60:
        return None

    close = d["close"].astype(float)
    high = d["high"].astype(float)
    low = d["low"].astype(float)
    op = d["open"].astype(float)
    vol = d["volume"].astype(float)
    ma5 = close.rolling(5).mean()
    ma10 = close.rolling(10).mean()
    ma20 = close.rolling(20).mean()
    v5 = vol.rolling(5).mean().shift(1)

    i = n - 1
    px = float(close[i])
    v = float(vol[i])
    _v5 = float(v5[i]) if v5[i] == v5[i] else 0.0
    volx = (v / _v5) if _v5 else 0.0
    volx_raw = volx
    # 盘中：今日 bar 只有部分成交，按已交易时长折算，否则会误判「缩量」
    dtn = str(d["date"].iloc[-1])[:10] if "date" in d.columns else ""
    prog = ctx.get("prog", 1.0) or 1.0
    intraday = bool(dtn == ctx.get("date") and prog < 0.95)
    if intraday and volx:
        volx = volx / prog
    v_eff = (v / prog) if intraday else v
    rng = float(high[i] - low[i]) or 1e-6
    cpos = (px - float(low[i])) / rng

    hh20 = float(high[max(0, i - 20):i].max()) if i >= 20 else float(high[:i].max())
    vmax20 = float(vol[max(0, i - 19):i + 1].max())
    lo60 = float(low[max(0, i - 59):i + 1].min())
    hi60 = float(high[max(0, i - 59):i + 1].max())
    pos60 = (px - lo60) / (hi60 - lo60) * 100 if hi60 > lo60 else 50.0

    def _f(x):
        try:
            x = float(x)
            return x if x == x else 0.0
        except Exception:
            return 0.0

    m20 = _f(ma20[i])
    m10 = _f(ma10[i])
    m5 = _f(ma5[i])

    # ── 1) 突破 ──
    brk = (px > hh20 * 0.999) and volx >= 1.5 and cpos >= 0.66
    # ── 1b) 缩量新高（惜售型，不算量能突破，只能按妖股情绪/次日接力看）──
    sq = (px > hh20 * 0.999) and 0 < volx < 1.0 and cpos >= 0.9
    # ── 2) 回踩 ──
    bk_i, bk_vol = None, 0.0
    for j in range(max(21, i - 8), i):
        prior = float(high[max(0, j - 20):j].max())
        _vj5 = _f(v5[j])
        if float(close[j]) > prior and _vj5 and float(vol[j]) >= 1.5 * _vj5:
            bk_i, bk_vol = j, float(vol[j])
    pull = False
    if bk_i is not None and bk_vol:
        near = min(abs(px - m5), abs(px - m10)) / px <= 0.03
        pull = near and px >= m20 * 0.99 and v_eff <= bk_vol * 0.6
    # ── 3) 反转 ──
    below = False
    for k in range(max(0, i - 20), i):
        if _f(ma20[k]) and float(close[k]) < _f(ma20[k]):
            below = True
            break
    body = abs(px - float(op[i]))
    shadow = (min(px, float(op[i])) - float(low[i])) / (body + 1e-6)
    newlow = float(low[i]) <= float(low[max(0, i - 20):i].min()) * 1.01
    vbeat = v_eff >= 1.5 * float(vol[i - 1]) if i >= 1 else False
    rev = below and (shadow >= 1.5 or newlow) and vbeat and px > m5
    # ── 4) 趋势延续 ──
    trend = m5 > m10 > m20 > 0
    pull_v = v_eff < float(vol[i - 1]) * 0.9 if i >= 1 else False
    near20 = abs(px - m20) / px <= 0.04 or abs(px - m10) / px <= 0.03
    cont = trend and px > m20 and near20 and pull_v

    if brk:
        typ = "突破"
    elif sq:
        typ = "缩量新高"
    elif pull:
        typ = "回踩"
    elif rev:
        typ = "反转"
    elif cont:
        typ = "趋势延续"
    else:
        typ = "无形态"

    # ── 止损 / 目标 / 盈亏比 ──
    stop = max(float(low[max(0, i - 4):i + 1].min()),
               m20 * 0.99 if m20 else 0)
    stop_pct = (px - stop) / px * 100 if px else 0
    if stop_pct > 6 or stop_pct <= 0:
        stop = px * 0.95
        stop_pct = 5.0
    target = max(hi60, px * 1.06)
    rr = (target - px) / max(1e-6, px - stop)

    # ── 确定性打分：五维加权（避免单项堆分把总分顶到 100）──
    # 量能 40% / 位置 15% / 环境 20% / 赔率 15% / 形态 10%
    why = []

    # ① 量能（40%）
    if 1.5 <= volx <= 2.5:
        d_vol = 100.0
    elif 2.5 < volx <= 3.5:
        d_vol = 60.0
    elif volx > 3.5:
        d_vol = 45.0
    elif 1.2 <= volx < 1.5:
        d_vol = 75.0
    elif volx >= 1:
        d_vol = 55.0
    else:
        d_vol = 25.0
    if v_eff >= vmax20:
        d_vol = min(100.0, d_vol + 8)
    d_vol = max(0.0, min(100.0, d_vol + (cpos - 0.5) * 30))
    why.append(f"量能 {volx:.2f}× 前5日均量，收盘位置 {cpos * 100:.0f}%"
               f" → 量能项 {d_vol:.0f}/100" +
               ("（天量警戒，疑派发）" if volx > 3.5 else ""))

    # ② 位置（15%）
    if pos60 < 45:
        d_pos = 90.0
    elif pos60 < 60:
        d_pos = 75.0
    elif pos60 < 70:
        d_pos = 60.0
    elif pos60 < 85:
        d_pos = 40.0
    else:
        d_pos = 22.0
    if stop_pct <= 5:
        d_pos = min(100.0, d_pos + 10)
    why.append(f"60 日位置 {pos60:.0f}%，止损空间 {stop_pct:.1f}%"
               f" → 位置项 {d_pos:.0f}/100")

    # ③ 环境（20%）
    d_env = 80.0 if ctx.get("above20") is True else (
        25.0 if ctx.get("above20") is False else 50.0)
    ratio = ctx.get("ratio", 1) or 1
    if ratio >= 1.5:
        d_env += 10
    elif ratio >= 1:
        d_env += 5
    elif ratio < 0.7:
        d_env -= 15
    bsc = u.get("sec_score")
    if bsc is not None:
        if bsc >= 65:
            d_env += 10
        elif bsc < 45:
            d_env -= 15
    d_env = max(0.0, min(100.0, d_env))
    why.append(f"指数{'在' if ctx.get('above20') else '破'} 20 日线，"
               f"涨跌家数比 {ratio:.2f}，板块合力 "
               f"{'—' if bsc is None else f'{bsc:.0f}'}"
               f" → 环境项 {d_env:.0f}/100")

    # ④ 赔率（15%）
    if rr >= 3:
        d_rr = 95.0
    elif rr >= 2:
        d_rr = 85.0
    elif rr >= 1.5:
        d_rr = 65.0
    elif rr >= 1:
        d_rr = 45.0
    else:
        d_rr = 25.0
    if stop_pct <= 5:
        d_rr = min(100.0, d_rr + 5)
    why.append(f"盈亏比 {rr:.2f}:1（目标 {target:.2f} / 止损 {stop:.2f}）"
               f" → 赔率项 {d_rr:.0f}/100")

    # ⑤ 形态（10%）
    d_sig = {"突破": 100.0, "回踩": 95.0, "反转": 85.0,
             "趋势延续": 75.0, "缩量新高": 60.0}.get(typ, 0.0)
    why.append(f"形态「{typ}」 → 形态项 {d_sig:.0f}/100")

    sc = (0.40 * d_vol + 0.15 * d_pos + 0.20 * d_env +
          0.15 * d_rr + 0.10 * d_sig)
    if intraday:
        why.append(f"（盘中折算：原始量能 {volx_raw:.2f}×，"
                   f"已过 {prog * 100:.0f}% 交易时长）")
    # 无形态一律不给 A/B：确定性来自形态可验证，不是靠环境堆分
    if typ == "无形态":
        sc = min(sc, 48.0)
        why.append("无形态封顶 48 分（D 不做）")
    # 缩量新高属惜售型，不符合「放量突破」口径，最高给 B
    if typ == "缩量新高":
        sc = min(sc, 74.0)
        why.append("缩量新高：惜售型，不是量能突破 → 封顶 74（B 级）")
    # 突破日天量（>3.5×）不进 A 级：按方法论「天量多为情绪高潮或派发」
    if typ == "突破" and volx > 3.5:
        sc = min(sc, 79.0)
        why.append("突破日量能 >3.5×（天量）→ 封顶 79（B 级）")

    sc = max(0.0, min(100.0, round(sc, 1)))
    if sc >= 80:
        grade = "A 高确定性·可重仓"
    elif sc >= 65:
        grade = "B 可参与·标准仓"
    elif sc >= 50:
        grade = "C 观察·轻仓"
    else:
        grade = "D 不做"

    return {"code": u["code"], "name": u.get("name") or u["code"],
            "src": u.get("src", ""), "sec": u.get("sec", ""),
            "type": typ, "score": sc, "grade": grade,
            "px": px, "volx": volx, "cpos": cpos, "pos60": pos60,
            "stop": stop, "stop_pct": stop_pct,
            "target": target, "rr": rr, "why": why,
            "ddate": dtn}


def _cert_marks(df):
    """历史买卖点（最近 120 根）：B=放量突破 / S=放量滞涨或跌破 20 日线。"""
    import pandas as pd
    d = df.tail(120).reset_index(drop=True)
    for c in ("open", "high", "low", "close", "volume"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    num = ["open", "high", "low", "close", "volume"]
    d[num] = d[num].ffill()
    d = d.dropna(subset=["close"]).reset_index(drop=True)
    close = d["close"].astype(float)
    v5 = d["volume"].astype(float).rolling(5).mean().shift(1)
    ma20 = close.rolling(20).mean()
    buys, sells = [], []
    for k in range(21, len(d)):
        _v5 = v5[k]
        if not _v5 or _v5 != _v5:
            continue
        volx = float(d["volume"][k]) / float(_v5)
        rng = float(d["high"][k] - d["low"][k]) or 1e-6
        cpos = (float(close[k]) - float(d["low"][k])) / rng
        hh = float(d["high"].iloc[max(0, k - 20):k].max())
        if float(close[k]) > hh and volx >= 1.5 and cpos >= 0.66:
            buys.append((k, "突"))
        if volx >= 1.8 and cpos <= 0.33:
            sells.append((k, "滞"))
        elif ma20[k] == ma20[k] and float(close[k]) < float(ma20[k]) and \
                ma20[k - 1] == ma20[k - 1] and float(close[k - 1]) >= float(ma20[k - 1]):
            sells.append((k, "破"))
    return buys[-6:], sells[-6:]


def _cert_chart(fig, df, sig, name, code, label="★ 确定性买点",
                score_label="确定性"):
    """画日 K（含钱龙风警线）+ 历史买卖点 + 本次确定性买点/止损/目标。"""
    try:
        from ui.ene_watch import draw_ene_chart
    except Exception:
        from src.ui.ene_watch import draw_ene_chart
    fig.clear()
    draw_ene_chart(fig, df, ["风警线"],
                   f"{name}（{code}） · {sig['type'] if sig else '—'} · "
                   f"{score_label} {sig['score']:.0f}" if sig else f"{name}（{code}）", None)
    if not sig:
        return
    ax = fig.axes[0]
    d = df.tail(120).reset_index(drop=True)
    buys, sells = _cert_marks(df)
    for k, lb in buys:
        try:
            ax.annotate("B" + lb, (k, float(d["low"][k])),
                        xytext=(0, -15), textcoords="offset points",
                        color="#00E676", ha="center", fontsize=8,
                        fontweight="bold")
        except Exception:
            pass
    for k, lb in sells:
        try:
            ax.annotate("S" + lb, (k, float(d["high"][k])),
                        xytext=(0, 11), textcoords="offset points",
                        color="#FF5252", ha="center", fontsize=8,
                        fontweight="bold")
        except Exception:
            pass
    last = len(d) - 1
    try:
        ax.annotate(label, (last, float(d["low"][last])),
                    xytext=(-6, -30), textcoords="offset points",
                    color="#FFD54F", fontsize=9, fontweight="bold",
                    arrowprops=dict(arrowstyle="->", color="#FFD54F", lw=1.0))
        ax.axhline(sig["stop"], color="#FF5252", ls="--", lw=1.0, alpha=0.9)
        ax.axhline(sig["target"], color="#69F0AE", ls="--", lw=1.0, alpha=0.9)
        ax.annotate(f'止损 {sig["stop"]:.2f}（-{sig["stop_pct"]:.1f}%）',
                    (last, sig["stop"]), xytext=(-6, -12),
                    textcoords="offset points", color="#FF8A80",
                    fontsize=8, ha="right")
        ax.annotate(f'目标 {sig["target"]:.2f}（{sig["rr"]:.1f}R）',
                    (last, sig["target"]), xytext=(-6, 5),
                    textcoords="offset points", color="#69F0AE",
                    fontsize=8, ha="right")
    except Exception as e:
        print(f"[确定性] 标注失败: {e}", flush=True)


# ══════════ 交割单存储 ══════════

def _trades_load():
    try:
        with open(_TRADE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("rows") or []
    except Exception:
        return []


def _trades_save(rows):
    try:
        with open(_TRADE_FILE, "w", encoding="utf-8") as f:
            json.dump({"rows": rows,
                       "ts": datetime.now().strftime("%Y-%m-%d %H:%M")},
                      f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        print(f"[确定性] 交割单保存失败: {e}", flush=True)
        return False


_DIM_KEYS = [("type", "买点类型"), ("slot", "买入时点"),
             ("mkt", "大盘环境"), ("sec", "板块状态"), ("vol", "量能形态")]


def _trade_stats(rows, key):
    """按某维度分组：笔数 / 胜率 / 平均盈亏 / 盈亏比 / 期望。"""
    groups = {}
    for r in rows:
        lb = str(r.get(key) or "未标注")
        groups.setdefault(lb, []).append(r)
    out = []
    for lb, rs in groups.items():
        wins = [x for x in rs if (x.get("pnl") or 0) > 0]
        loss = [x for x in rs if (x.get("pnl") or 0) < 0]
        n = len(rs)
        wr = len(wins) / n * 100 if n else 0
        aw = sum((x.get("pnl") or 0) for x in wins) / len(wins) if wins else 0
        al = sum((x.get("pnl") or 0) for x in loss) / len(loss) if loss else 0
        ratio = (aw / abs(al)) if al else 0
        exp = (wr / 100) * aw + (1 - wr / 100) * al
        note = ""
        if n < 3:
            note = "样本不足（幸存者偏差风险）"
        elif ratio and ratio < 2:
            note = "盈亏比 < 2，不达标"
        elif wr < 60:
            note = "胜率 < 60%，不达标"
        else:
            note = "✅ 两项达标，可小仓验证"
        out.append({"label": lb, "n": n, "wr": wr, "aw": aw, "al": al,
                    "ratio": ratio, "exp": exp, "note": note})
    out.sort(key=lambda x: (-x["n"], -x["ratio"]))
    return out


# ══════════ 盘外扫描结果缓存（同一交易日且已收盘 → 直接读上次结果） ══════════
_SCAN_CACHE_FILE = os.path.expanduser("~/.stockyidong_scan_cache.json")


def _cert_session_key(now=None):
    """当前数据的「交易日 + 时段」键：盘中 intraday，盘前/收盘后/周末 closed。"""
    from datetime import datetime as _dt, timedelta
    now = now or _dt.now()
    d = now.date()
    hm = now.hour * 60 + now.minute
    if now.weekday() >= 5:                       # 周末 → 回退到上周五
        d = d - timedelta(days=now.weekday() - 4)
        return [d.isoformat(), "closed"]
    if hm < 9 * 60 + 30:                         # 盘前 → 上一交易日
        d = d - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return [d.isoformat(), "closed"]
    if hm < 15 * 60:
        return [d.isoformat(), "intraday"]
    return [d.isoformat(), "closed"]


def _scan_cache_all():
    try:
        with open(_SCAN_CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _scan_cache_load(name):
    """同名 + 同一交易日 + 当前为盘外 → 返回上次保存的 rows，否则 None。"""
    key = _cert_session_key()
    if key[1] != "closed":
        return None
    ent = _scan_cache_all().get(name) or {}
    if ent.get("key") != key:
        return None
    rows = ent.get("rows") or []
    return rows or None


def _scan_cache_ts(name):
    ent = _scan_cache_all().get(name) or {}
    if ent.get("key") == _cert_session_key():
        return str(ent.get("ts") or "")
    return ""


def _scan_cache_save(name, rows):
    data = _scan_cache_all()
    data[name] = {"key": _cert_session_key(),
                  "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                  "rows": rows}
    try:
        with open(_SCAN_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"[扫描缓存] 保存失败: {e}", flush=True)
        return False


def _cert_scan_all(on_prog=None):
    """全量确定性扫描（供扫描Tab与「获取强龙」复用）。"""
    ctx = _cert_ctx()
    uni = _cert_universe()
    rows = []
    for k, u in enumerate(uni):
        if on_prog:
            try:
                on_prog(k + 1, len(uni), u.get("name", ""))
            except Exception:
                pass
        try:
            df = _cert_df(u["code"], 260)
            if df is None:
                continue
            s = _cert_eval(df, ctx, u)
            if s:
                rows.append(s)
        except Exception as e:
            print(f"[确定性] {u.get('code')} 评估失败: {e}", flush=True)
    return rows


class CertaintyMixin:
    """🎯 确定性买卖点"""

    # ══════════ 入口 ══════════
    def _show_certainty(self):
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("🎯 确定性买卖点 · 环境闸门 / 扫描 / K线标注 / 交割单复盘")
        try:
            win.geometry("1500x880")
        except Exception:
            pass
        head = tk.Frame(win, bg="#0D47A1")
        head.pack(fill=tk.X)
        tk.Label(head, text="🎯 确定性买卖点", bg="#0D47A1", fg="#FFFFFF",
                 font=("", 14, "bold")).pack(side=tk.LEFT, padx=12, pady=7)
        tk.Label(head,
                 text="先算错了亏多少，再算对了赚多少，最后才谈概率",
                 bg="#0D47A1", fg="#BBDEFB",
                 font=("", 11)).pack(side=tk.LEFT, padx=8)
        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True)

        # 先显示窗口，再分帧建 Tab（闸门要取指数K线，避免首帧被网络卡住）
        def _s1():
            try:
                self._cert_frame_tab(nb)
            except Exception as e:
                print(f"[确定性] 框架Tab失败: {e}", flush=True)

        def _s2():
            try:
                self._cert_gate_tab(nb)
            except Exception as e:
                print(f"[确定性] 闸门Tab失败: {e}", flush=True)

        def _s3():
            try:
                self._cert_scan_tab(nb)
            except Exception as e:
                print(f"[确定性] 扫描Tab失败: {e}", flush=True)

        def _s4():
            try:
                self._cert_journal_tab(nb)
            except Exception as e:
                print(f"[确定性] 交割单Tab失败: {e}", flush=True)

        win.after(20, _s1)
        win.after(60, _s2)
        win.after(100, _s3)
        win.after(150, _s4)

    # ══════════ 通用小部件 ══════════
    def _cert_head(self, frame, title):
        bar = tk.Frame(frame, bg="#E8F5E9")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=title, bg="#E8F5E9", fg="#1B5E20",
                 font=("", 12, "bold"), anchor="w").pack(
            side=tk.LEFT, padx=10, pady=6)
        return bar

    def _cert_help_dialog(self, parent, title, body):
        dlg = tk.Toplevel(parent)
        dlg.title(title)
        try:
            dlg.geometry("1000x780")
        except Exception:
            pass
        bar = tk.Frame(dlg, bg="#E3F2FD")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=title, bg="#E3F2FD", fg="#0D47A1",
                 font=("", 13, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        wrap = tk.Frame(dlg)
        wrap.pack(fill=tk.BOTH, expand=True)
        txt = tk.Text(wrap, wrap="word", font=("", 12), bg="#FFFFFF",
                      fg="#212121", padx=14, pady=12, spacing1=2,
                      spacing3=2, relief="flat")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", body)
        txt.config(state="disabled")
        fs = [12]
        lab = tk.Label(bar, text="12pt", bg="#E3F2FD", fg="#455A64",
                       font=("", 10))
        lab.pack(side=tk.RIGHT, padx=4)

        def _zoom(d):
            fs[0] = max(9, min(22, fs[0] + d))
            txt.configure(font=("", fs[0]))
            lab.configure(text=f"{fs[0]}pt")
        ttk.Button(bar, text="A+", width=3,
                   command=lambda: _zoom(1)).pack(side=tk.RIGHT, padx=2)
        ttk.Button(bar, text="A−", width=3,
                   command=lambda: _zoom(-1)).pack(side=tk.RIGHT, padx=2)
        ttk.Button(bar, text="关闭", command=dlg.destroy).pack(
            side=tk.RIGHT, padx=8, pady=6)

    # ══════════ 1. 作战框架 ══════════
    def _cert_frame_tab(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="📖 作战框架")
        bar = self._cert_head(
            f, "📖 作战框架 · 盈亏比 → 打法 → 交割单 → 买点定义 → 量能 → 排除法")
        ttk.Button(bar, text="❓ 放大阅读 / 字号可调",
                   command=lambda: self._cert_help_dialog(
                       f, "📖 确定性 · 完整方法论", _CERT_HELP)).pack(
            side=tk.RIGHT, padx=6, pady=6)
        wrap = tk.Frame(f)
        wrap.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        txt = tk.Text(wrap, wrap="word", font=("", 12), bg="#FFFFFF",
                      fg="#212121", padx=14, pady=10, spacing1=2,
                      spacing3=2, relief="flat")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", _CERT_HELP)
        txt.config(state="disabled")
        fs = [12]
        ctl = tk.Frame(f, bg="#FFFFFF")
        ctl.pack(fill=tk.X, padx=6, pady=(0, 6))
        lab = tk.Label(ctl, text="字号 12pt", bg="#FFFFFF", fg="#455A64",
                       font=("", 10))
        lab.pack(side=tk.LEFT, padx=6)

        def _zoom(d):
            fs[0] = max(9, min(22, fs[0] + d))
            txt.configure(font=("", fs[0]))
            lab.configure(text=f"字号 {fs[0]}pt")
        ttk.Button(ctl, text="A+", width=3,
                   command=lambda: _zoom(1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(ctl, text="A−", width=3,
                   command=lambda: _zoom(-1)).pack(side=tk.LEFT, padx=2)

    # ══════════ 2. 环境闸门 ══════════
    def _cert_gate_tab(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="🚦 环境闸门")
        bar = self._cert_head(
            f, "🚦 环境闸门 · 大盘 + 主线板块 + 妖股 三源 → 今天允许多大仓位")
        ttk.Button(bar, text="🔄 重新判定",
                   command=lambda: _build()).pack(side=tk.RIGHT, padx=6, pady=6)
        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        top = tk.Frame(body, bg="#FFFFFF")
        top.pack(fill=tk.X)
        cards = {}
        for key, title in (("m", "🏛 大盘合力"), ("s", "🧩 板块合力"),
                           ("y", "🐉 妖股情绪")):
            card = tk.Frame(top, bg="#F5F5F5", bd=1, relief="solid")
            card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, pady=4)
            tk.Label(card, text=title, bg="#F5F5F5", fg="#37474F",
                     font=("", 11, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
            v = tk.Label(card, text="—", bg="#F5F5F5", fg="#B71C1C",
                         font=("", 22, "bold"))
            v.pack(anchor="w", padx=10)
            sub = tk.Label(card, text="", bg="#F5F5F5", fg="#546E7A",
                           font=("", 10), justify="left", anchor="w")
            sub.pack(fill=tk.X, padx=10, pady=(0, 8))
            cards[key] = (v, sub)

        box = tk.Frame(body, bg="#FFFFFF")
        box.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        left = tk.Frame(box, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(left, text="排除清单（命中一条就不做）", bg="#FFFFFF",
                 fg="#B71C1C", font=("", 12, "bold")).pack(anchor="w", pady=(0, 4))
        tv = ttk.Treeview(left, columns=("ck", "item", "val", "ok"),
                          show="headings", height=12)
        for c, h, w, a in (("ck", "", 34, "center"),
                           ("item", "检查项", 300, "w"),
                           ("val", "当前值", 420, "w"),
                           ("ok", "结论", 100, "center")):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor=a)
        tv.pack(fill=tk.BOTH, expand=True)
        tv.tag_configure("ok", foreground="#2E7D32")
        tv.tag_configure("bad", foreground="#C62828")

        right = tk.Frame(box, bg="#FFFFFF", width=460)
        right.pack(side=tk.LEFT, fill=tk.BOTH, padx=(12, 0))
        right.pack_propagate(False)
        tk.Label(right, text="今日仓位纪律", bg="#FFFFFF", fg="#0D47A1",
                 font=("", 12, "bold")).pack(anchor="w")
        adv = tk.Label(right, text="—", bg="#FFF8E1", fg="#BF360C",
                       font=("", 13, "bold"), justify="left", anchor="w",
                       wraplength=430, padx=10, pady=10, relief="solid", bd=1)
        adv.pack(fill=tk.X, pady=6)
        style = tk.Label(right, text="", bg="#FFFFFF", fg="#37474F",
                         font=("", 11), justify="left", anchor="w",
                         wraplength=430)
        style.pack(fill=tk.X, pady=4)
        src = tk.Label(right, text="", bg="#FFFFFF", fg="#78909C",
                       font=("", 9), justify="left", anchor="w",
                       wraplength=430)
        src.pack(fill=tk.X, pady=4)

        def _build():
            try:
                src.configure(text="判定中… 正在读取指数/板块数据（约 5 秒）")
                f.update_idletasks()
                ctx = _cert_ctx()
            except Exception as e:
                messagebox.showerror("判定失败", str(e))
                return
            ms = ctx["m_score"]
            ss = ctx["s_avg"]
            ys = ctx["y_score"]
            st_m = "合力" if ms >= 70 else ("偏弱" if ms >= 55 else
                                            ("分歧" if ms >= 42 else "退潮"))
            st_s = "合力" if ss >= 65 else ("分歧" if ss >= 45 else "退潮")
            mood = ctx["y_mood"] or "—"
            st_y = "合力" if (ys >= 65 and "退潮" not in mood) else \
                ("退潮" if "退潮" in mood or ys < 45 else "分歧")
            col = lambda s: ("#2E7D32" if s == "合力" else
                             "#F9A825" if s in ("偏弱", "分歧") else "#C62828")
            cards["m"][0].configure(text=f"{ms:.0f}", fg=col(st_m))
            cards["m"][1].configure(
                text=f"{st_m}｜"
                     f"指数{'在' if ctx['above20'] else '跌破'} 20 日线"
                     f"（{ctx['ma20']:.0f}）\n"
                     f"上涨 {ctx['up']} / 下跌 {ctx['dn']} → 家数比 "
                     f"{ctx['ratio']:.2f}\n"
                     f"量能 {ctx['volx']:.2f}× 20 日均量"
                     if ctx["volx"] else
                     f"{st_m}｜均线/量能数据缺失")
            top_sec = ctx["s_top"] or {}
            cards["s"][0].configure(text=f"{ss:.0f}", fg=col(st_s))
            cards["s"][1].configure(
                text=f"{st_s}｜板块均分 {ss:.0f}\n"
                     f"最强：{top_sec.get('name', '—')} "
                     f"{top_sec.get('score', 0):.0f} 分"
                     f"（{top_sec.get('lead', '')}）")
            cards["y"][0].configure(text=f"{ys:.0f}", fg=col(st_y))
            cards["y"][1].configure(text=f"{st_y}｜分歧度 {mood}")

            checks = [
                ("指数在 20 日线上方",
                 f"收盘 {'≥' if ctx['above20'] else '<'} MA20 "
                 f"（{ctx['ma20']:.0f}）" if ctx["ma20"] else "均线缺失",
                 bool(ctx["above20"])),
                ("涨跌家数比 > 1",
                 f"上涨 {ctx['up']} / 下跌 {ctx['dn']} = {ctx['ratio']:.2f}",
                 ctx["ratio"] > 1),
                ("成交额量能 ≥ 0.85× 20 日均量",
                 f"{ctx['volx']:.2f}×" if ctx["volx"] else "量能缺失",
                 bool(ctx["volx"] and ctx["volx"] >= 0.85)),
                ("存在主线板块（最高板块分 ≥ 65）",
                 f"{top_sec.get('name', '—')} {top_sec.get('score', 0):.0f} 分"
                 if top_sec else "无板块数据",
                 bool(top_sec and (top_sec.get("score") or 0) >= 65)),
                ("板块整体合力（均分 ≥ 65）",
                 f"板块均分 {ss:.0f}", ss >= 65),
                ("妖股情绪未退潮",
                 f"{ys:.0f} 分 / {mood or '—'}",
                 ("退潮" not in (mood or "")) and ys >= 55),
            ]
            for t in tv.get_children():
                tv.delete(t)
            hit = 0
            for name, val, ok in checks:
                hit += 1 if ok else 0
                tv.insert("", "end", values=("✅" if ok else "❌", name, val,
                                             "通过" if ok else "不通过"),
                          tags=("ok" if ok else "bad",))

            if hit >= 5:
                pos = ("🟢 允许重仓（确定性一击）\n"
                       "单笔 ≤ 50% 仓位，总仓 ≤ 80%；只做 A 级信号，不追高")
            elif hit >= 3:
                pos = ("🟡 标准仓\n"
                       "单笔 ≤ 30%，总仓 ≤ 50%；只做 A/B 级信号，C 级仅观察")
            elif hit >= 1:
                pos = ("🟠 轻仓试探\n"
                       "单笔 ≤ 10%，总仓 ≤ 20%；空仓也是一种仓位")
            else:
                pos = ("🔴 空仓\n"
                       "六项全不通过：熊市比稳，拼谁活得久，不出手也是操作")
            adv.configure(text=f"命中 {hit}/6 项\n{pos}")

            bull = bool(ctx["above20"]) and ctx["ratio"] > 1
            style.configure(
                text=("🐂 牛市口径：指数在 20 日线上 + 家数比 > 1，"
                      "可以在选股和节奏上做文章（突破、主线接力）。"
                      if bull else
                      "🐻 熊市口径：指数在 20 日线下或家数比 < 1，"
                      "比稳不比快；只在反转动作确认后出手，仓位少于一成。"))
            src.configure(
                text=f"数据源：操盘存档 {ctx['date']}｜统计时间 "
                     f"{datetime.now().strftime('%H:%M:%S')}｜"
                     f"板块数 {len(ctx['s_top']) and '有' or '无'}")

        # 首次切到本 Tab 才判定（要取指数K线，约5~6s；避免拖慢弹窗打开）
        _gate_state = {"done": False, "busy": False}

        def _on_tab(_e=None):
            if _gate_state["done"] or _gate_state["busy"]:
                return
            try:
                if nb.select() != str(f):
                    return
            except Exception:
                return
            _gate_state["done"] = True
            _build()

        try:
            nb.bind("<<NotebookTabChanged>>", _on_tab, add="+")
        except Exception:
            pass

    # ══════════ 3. 确定性扫描 ══════════
    def _cert_scan_tab(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="🎯 确定性扫描")
        bar = self._cert_head(
            f, "🎯 确定性扫描 · 妖股池 + 主线板块成分股 → 四类买点 × 量能 × 位置打分")
        st_lab = tk.Label(bar, text="未扫描", bg="#E8F5E9", fg="#33691E",
                          font=("", 10))
        st_lab.pack(side=tk.RIGHT, padx=8)
        btn = ttk.Button(bar, text="🔍 开始扫描")
        btn.pack(side=tk.RIGHT, padx=6, pady=6)
        rbtn = ttk.Button(bar, text="🔄 刷新")
        rbtn.pack(side=tk.RIGHT, padx=6, pady=6)
        ttk.Button(bar, text="❓ 评分口径",
                   command=lambda: self._cert_help_dialog(
                       f, "🎯 确定性打分口径", _SCAN_HELP)).pack(
            side=tk.RIGHT, padx=6, pady=6)

        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        left = tk.Frame(body, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        cols = ("name", "code", "type", "score", "grade", "volx", "pos60",
                "stop", "rr", "src")
        tv = ttk.Treeview(left, columns=cols, show="headings", height=22)
        for c, h, w, a in (("name", "名称", 82, "w"), ("code", "代码", 62, "center"),
                           ("type", "买点", 74, "center"),
                           ("score", "确定性分", 76, "center"),
                           ("grade", "等级", 138, "w"),
                           ("volx", "量能×", 58, "center"),
                           ("pos60", "60日位置%", 78, "center"),
                           ("stop", "止损%", 58, "center"),
                           ("rr", "盈亏比", 62, "center"),
                           ("src", "来源", 128, "w")):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor=a)
        vs = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vs.set)
        vs.pack(side=tk.RIGHT, fill=tk.Y)
        tv.pack(fill=tk.BOTH, expand=True)
        tv.tag_configure("A", background="#E8F5E9", foreground="#1B5E20")
        tv.tag_configure("B", background="#F1F8E9", foreground="#33691E")
        tv.tag_configure("C", background="#FFFDE7", foreground="#F57F17")
        tv.tag_configure("D", background="#FFEBEE", foreground="#B71C1C")

        right = tk.Frame(body, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig = Figure(figsize=(9.6, 6.0), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, right)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        info = tk.Text(right, height=8, wrap="word", font=("", 10),
                       bg="#FAFAFA", fg="#212121", relief="flat", padx=8, pady=6)
        info.pack(fill=tk.X, pady=(4, 0))
        info.tag_configure("ok", foreground="#2E7D32")
        info.tag_configure("bad", foreground="#C62828")
        info.tag_configure("h", foreground="#0D47A1", font=("", 11, "bold"))

        state = {"rows": {}, "cur": None, "busy": False}

        def _draw(row):
            try:
                df = _cert_df(row["code"], 260)
                if df is None:
                    info.delete("1.0", "end")
                    info.insert("end", "K线数据未取到（网络或代码异常）", "bad")
                    return
                _cert_chart(fig, df, row, row["name"], row["code"])
                canvas.draw()
            except Exception as e:
                print(f"[确定性] 画图失败: {e}", flush=True)
                return
            info.config(state="normal")
            info.delete("1.0", "end")
            info.insert("end", f"{row['name']}（{row['code']}）"
                               f"　{row['type']}　确定性 {row['score']:.0f} 分　"
                               f"{row['grade']}\n", "h")
            info.insert("end",
                        f"现价 {row['px']:.2f}　止损 {row['stop']:.2f}"
                        f"（-{row['stop_pct']:.1f}%）　目标 {row['target']:.2f}"
                        f"　盈亏比 {row['rr']:.2f}:1　"
                        f"60 日位置 {row['pos60']:.0f}%　"
                        f"数据截至 {row.get('ddate', '—')}\n")
            for w in row["why"]:
                tag = "bad" if any(k in w for k in (
                    "天量", "不足", "高位", "无形态", "破 20")) else "ok"
                info.insert("end", "· " + w + "\n", tag)
            info.insert("end",
                        "\n标记说明：B=历史放量突破买点　S=放量滞涨/跌破20日线卖点\n"
                        "红线=止损位　绿线=2R 目标位　🎯=本次确定性买点\n")
            info.config(state="disabled")

        def _sel(_e=None):
            s = tv.selection()
            if not s:
                return
            row = state["rows"].get(s[0])
            if not row or state["cur"] == s[0]:
                return
            state["cur"] = s[0]
            _draw(row)

        tv.bind("<<TreeviewSelect>>", _sel)

        def _fill(rows, cached=False):
            """把结果填进表格（扫描完成与读取缓存共用）。"""
            for t in tv.get_children():
                tv.delete(t)
            state["rows"].clear()
            for r in rows:
                tv.insert("", "end", iid=r["code"], values=(
                    r["name"], r["code"], r["type"],
                    f"{r['score']:.0f}", r["grade"],
                    f"{r['volx']:.2f}",
                    f"{r['pos60']:.0f}",
                    f"{r['stop_pct']:.1f}",
                    f"{r['rr']:.2f}", r["src"]),
                    tags=(r["grade"][0],))
                state["rows"][r["code"]] = r
            a = sum(1 for r in rows if r["grade"].startswith("A"))
            if cached:
                st_lab.configure(
                    text=f"读取保存结果 {len(rows)} 只｜A 级 {a} 只｜"
                         f"{_scan_cache_ts('certainty') or '—'} 生成"
                         f"（要最新请点🔄刷新）",
                    fg="#33691E")
            else:
                st_lab.configure(
                    text=f"完成 {len(rows)} 只｜A 级 {a} 只｜"
                         f"{datetime.now().strftime('%H:%M')}",
                    fg="#2E7D32")
            kids = tv.get_children()
            if kids:
                def _first():
                    try:
                        tv.selection_set(kids[0])
                        tv.see(kids[0])
                    except Exception:
                        pass
                tv.after(150, _first)

        def _scan(force=False):
            if state["busy"]:
                return
            if not force:
                cached = _scan_cache_load("certainty")
                if cached:
                    _fill(sorted(cached, key=lambda x: -x["score"]), cached=True)
                    return
            state["busy"] = True
            btn.config(state="disabled")
            rbtn.config(state="disabled")
            st_lab.configure(text="扫描中…", fg="#F57F17")
            for t in tv.get_children():
                tv.delete(t)
            state["rows"].clear()
            q = queue.Queue()

            def worker():
                try:
                    rows = _cert_scan_all(
                        lambda k, n, nm: q.put(("prog", f"扫描 {k}/{n} {nm}")))
                    q.put(("done", rows))
                except Exception as e:
                    q.put(("err", str(e)))

            threading.Thread(target=worker, daemon=True).start()

            def poll():
                try:
                    while True:
                        kind, payload = q.get_nowait()
                        if kind == "prog":
                            st_lab.configure(text=payload)
                        elif kind == "total":
                            st_lab.configure(text=f"待扫描 {payload} 只…")
                        elif kind == "done":
                            rows = sorted(payload, key=lambda x: -x["score"])
                            _fill(rows, cached=False)
                            _scan_cache_save("certainty", rows)
                            state["busy"] = False
                            btn.config(state="normal")
                            rbtn.config(state="normal")
                            return
                        elif kind == "err":
                            st_lab.configure(text="扫描失败", fg="#C62828")
                            messagebox.showerror("扫描失败", str(payload))
                            state["busy"] = False
                            btn.config(state="normal")
                            rbtn.config(state="normal")
                            return
                except queue.Empty:
                    pass
                try:
                    f.after(300, poll)
                except Exception:
                    pass

            poll()

        btn.config(command=lambda: _scan(False))
        rbtn.config(command=lambda: _scan(True))
        # 打开即尝试读取「同交易日盘外」保存的结果，避免重复取数
        _cached = _scan_cache_load("certainty")
        if _cached:
            f.after(180, lambda: _fill(
                sorted(_cached, key=lambda x: -x["score"]), cached=True))

    # ══════════ 4. 交割单复盘 ══════════
    def _cert_journal_tab(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="📋 交割单复盘")
        bar = self._cert_head(
            f, "📋 交割单复盘 · 只看分布不看极值：按标签找胜率最高、盈亏比 ≥2 的条件")
        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

        btns = tk.Frame(body, bg="#FFFFFF")
        btns.pack(fill=tk.X)
        rows = {"data": _trades_load()}
        summary = tk.Label(btns, text="", bg="#FFFFFF", fg="#0D47A1",
                           font=("", 11, "bold"), anchor="w")
        summary.pack(side=tk.LEFT, padx=4)

        dim = tk.StringVar(value="买点类型")
        ttk.Label(btns, text="统计维度:").pack(side=tk.RIGHT, padx=(8, 2))
        cb = ttk.Combobox(btns, textvariable=dim, width=10, state="readonly",
                          values=[n for _, n in _DIM_KEYS])
        cb.pack(side=tk.RIGHT, padx=2)

        paned = tk.Frame(body, bg="#FFFFFF")
        paned.pack(fill=tk.BOTH, expand=True, pady=6)

        top = tk.Frame(paned, bg="#FFFFFF")
        top.pack(fill=tk.BOTH, expand=True)
        tk.Label(top, text="样本明细", bg="#FFFFFF", fg="#37474F",
                 font=("", 11, "bold")).pack(anchor="w")
        cols = ("date", "code", "name", "type", "slot", "mkt", "sec", "vol",
                "buy", "sell", "pnl", "days", "mdd")
        head = ("日期", "代码", "名称", "买点类型", "时点", "大盘", "板块",
                "量能", "买价", "卖价", "收益%", "持有天", "最大回撤%")
        widths = (88, 60, 78, 82, 86, 118, 66, 82, 60, 60, 66, 56, 76)
        tv1 = ttk.Treeview(top, columns=cols, show="headings", height=11)
        for c, h, w in zip(cols, head, widths):
            tv1.heading(c, text=h)
            tv1.column(c, width=w, anchor="center" if c != "name" else "w")
        s1 = ttk.Scrollbar(top, orient="vertical", command=tv1.yview)
        tv1.configure(yscrollcommand=s1.set)
        s1.pack(side=tk.RIGHT, fill=tk.Y)
        tv1.pack(fill=tk.BOTH, expand=True)
        tv1.tag_configure("win", foreground="#2E7D32")
        tv1.tag_configure("loss", foreground="#C62828")

        mid = tk.Frame(paned, bg="#FFFFFF")
        mid.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        tk.Label(mid, text="分组统计（胜率 ≥60% 且 盈亏比 ≥2 才算确定性买点）",
                 bg="#FFFFFF", fg="#37474F",
                 font=("", 11, "bold")).pack(anchor="w")
        cols2 = ("label", "n", "wr", "aw", "al", "ratio", "exp", "note")
        head2 = ("标签", "笔数", "胜率%", "平均盈利%", "平均亏损%",
                 "盈亏比", "期望%", "结论")
        w2 = (150, 60, 72, 92, 92, 72, 72, 260)
        tv2 = ttk.Treeview(mid, columns=cols2, show="headings", height=8)
        for c, h, w in zip(cols2, head2, w2):
            tv2.heading(c, text=h)
            tv2.column(c, width=w, anchor="w" if c in ("label", "note") else "center")
        tv2.pack(fill=tk.BOTH, expand=True)
        tv2.tag_configure("ok", foreground="#2E7D32")
        tv2.tag_configure("mid", foreground="#F57F17")
        tv2.tag_configure("bad", foreground="#C62828")

        def _refresh():
            for t in tv1.get_children():
                tv1.delete(t)
            for i, r in enumerate(rows["data"]):
                pnl = r.get("pnl")
                tv1.insert("", "end", iid=str(i), values=(
                    r.get("date", ""), r.get("code", ""), r.get("name", ""),
                    r.get("type", ""), r.get("slot", ""), r.get("mkt", ""),
                    r.get("sec", ""), r.get("vol", ""),
                    r.get("buy", ""), r.get("sell", ""),
                    "" if pnl is None else f"{pnl:+.2f}",
                    r.get("days", ""), r.get("mdd", "")),
                    tags=("win" if (pnl or 0) > 0 else
                          ("loss" if (pnl or 0) < 0 else ""),))
            n = len(rows["data"])
            wins = sum(1 for r in rows["data"] if (r.get("pnl") or 0) > 0)
            wr = wins / n * 100 if n else 0
            warn = ""
            if n < 20:
                warn = "　⚠ 样本 <20 笔，容易把运气当规律"
            elif n < 30:
                warn = "　⚠ 样本 <30 笔，统计意义不足"
            summary.configure(
                text=f"样本 {n} 笔｜胜率 {wr:.1f}%｜"
                     f"数据文件 {os.path.basename(_TRADE_FILE)}{warn}")
            key = dict((n2, k) for k, n2 in _DIM_KEYS).get(dim.get(), "type")
            for t in tv2.get_children():
                tv2.delete(t)
            for g in _trade_stats(rows["data"], key):
                tag = ("ok" if g["note"].startswith("✅") else
                       ("bad" if "不达标" in g["note"] else "mid"))
                tv2.insert("", "end", values=(
                    g["label"], g["n"], f"{g['wr']:.1f}",
                    f"{g['aw']:+.2f}", f"{g['al']:+.2f}",
                    f"{g['ratio']:.2f}" if g["ratio"] else "—",
                    f"{g['exp']:+.2f}", g["note"]), tags=(tag,))

        def _add():
            dlg = tk.Toplevel(f)
            dlg.title("➕ 添加交割单样本")
            dlg.geometry("560x520")
            v = {}
            flds = [("日期", "date", datetime.now().strftime("%Y-%m-%d")),
                    ("代码", "code", ""), ("名称", "name", ""),
                    ("买价", "buy", ""), ("卖价", "sell", ""),
                    ("收益%（可留空自动算）", "pnl", ""),
                    ("持有天数", "days", ""), ("最大回撤%", "mdd", "")]
            for i, (lb, k, dv) in enumerate(flds):
                tk.Label(dlg, text=lb, anchor="e", width=20).grid(
                    row=i, column=0, padx=6, pady=4, sticky="e")
                e = ttk.Entry(dlg, width=28)
                e.insert(0, dv)
                e.grid(row=i, column=1, padx=6, pady=4, sticky="w")
                v[k] = e
            combos = [("买点类型", "type",
                       ["突破", "回踩", "缩量回调", "首板", "二板接力", "反转确认"]),
                      ("买入时点", "slot", ["开盘半小时", "午盘", "尾盘"]),
                      ("大盘环境", "mkt", ["指数在20日线上", "指数在20日线下"]),
                      ("板块状态", "sec", ["主线", "非主线"]),
                      ("量能形态", "vol",
                       ["放量突破", "缩量企稳", "缩量回调", "无确认"])]
            r0 = len(flds)
            for j, (lb, k, vals) in enumerate(combos):
                tk.Label(dlg, text=lb, anchor="e", width=20).grid(
                    row=r0 + j, column=0, padx=6, pady=4, sticky="e")
                cv = tk.StringVar(value=vals[0])
                ttk.Combobox(dlg, textvariable=cv, values=vals, width=26,
                             state="readonly").grid(
                    row=r0 + j, column=1, padx=6, pady=4, sticky="w")
                v[k] = cv
            tk.Label(dlg, text="备注", anchor="e", width=20).grid(
                row=r0 + len(combos), column=0, padx=6, pady=4, sticky="ne")
            note = tk.Text(dlg, height=3, width=32)
            note.grid(row=r0 + len(combos), column=1, padx=6, pady=4, sticky="w")

            def _ok():
                def g(k):
                    w = v[k]
                    return (w.get().strip() if hasattr(w, "get")
                            and not isinstance(w, tk.Text) else "")
                row = {"date": g("date"), "code": g("code"), "name": g("name"),
                       "type": g("type"), "slot": g("slot"), "mkt": g("mkt"),
                       "sec": g("sec"), "vol": g("vol"),
                       "buy": g("buy"), "sell": g("sell"),
                       "days": g("days"), "mdd": g("mdd"),
                       "note": note.get("1.0", "end").strip()}
                pnl_s = g("pnl")
                try:
                    if pnl_s:
                        row["pnl"] = float(pnl_s)
                    elif row["buy"] and row["sell"]:
                        b, s2 = float(row["buy"]), float(row["sell"])
                        row["pnl"] = round((s2 - b) / b * 100, 2)
                    else:
                        row["pnl"] = 0.0
                except Exception:
                    messagebox.showerror("数据错误", "买价/卖价/收益需为数字")
                    return
                for k in ("buy", "sell"):
                    try:
                        row[k] = float(row[k]) if row[k] else ""
                    except Exception:
                        row[k] = ""
                for k in ("days", "mdd"):
                    try:
                        row[k] = float(row[k]) if row[k] else ""
                    except Exception:
                        row[k] = ""
                if not row.get("code") and not row.get("name"):
                    messagebox.showerror("数据不足", "代码或名称至少填一个")
                    return
                rows["data"].append(row)
                _trades_save(rows["data"])
                dlg.destroy()
                _refresh()

            ttk.Button(dlg, text="保存", command=_ok).grid(
                row=r0 + len(combos) + 1, column=1, pady=12, sticky="w")
            ttk.Button(dlg, text="取消", command=dlg.destroy).grid(
                row=r0 + len(combos) + 1, column=1, pady=12, padx=(70, 0),
                sticky="w")

        def _del():
            s = tv1.selection()
            if not s:
                return
            if not messagebox.askyesno("确认", f"删除选中 {len(s)} 笔样本？"):
                return
            idx = sorted((int(x) for x in s), reverse=True)
            for i in idx:
                if 0 <= i < len(rows["data"]):
                    rows["data"].pop(i)
            _trades_save(rows["data"])
            _refresh()

        def _import():
            p = filedialog.askopenfilename(
                title="选择交割单 CSV",
                filetypes=[("CSV", "*.csv"), ("所有文件", "*.*")])
            if not p:
                return
            mp = {"日期": "date", "时间": "date", "成交日期": "date",
                  "代码": "code", "证券代码": "code",
                  "名称": "name", "证券名称": "name",
                  "买价": "buy", "买入价": "buy", "成交价格": "buy",
                  "卖价": "sell", "卖出价": "sell",
                  "收益": "pnl", "收益率": "pnl", "盈亏比例": "pnl",
                  "持有天数": "days", "最大回撤": "mdd",
                  "买点类型": "type", "时点": "slot", "大盘环境": "mkt",
                  "板块状态": "sec", "量能形态": "vol"}
            ok, bad = 0, 0
            try:
                with open(p, "r", encoding="utf-8-sig", errors="ignore") as fp:
                    rd = csv.DictReader(fp)
                    for r in rd:
                        row = {}
                        for k, v2 in r.items():
                            key = mp.get((k or "").strip())
                            if not key:
                                continue
                            v2 = (v2 or "").strip().replace("%", "")
                            if key in ("buy", "sell", "pnl", "days", "mdd"):
                                try:
                                    row[key] = float(v2) if v2 else 0.0
                                except Exception:
                                    row[key] = 0.0
                            else:
                                row[key] = v2
                        if not row.get("code") and not row.get("name"):
                            bad += 1
                            continue
                        if not row.get("pnl") and row.get("buy") and row.get("sell"):
                            row["pnl"] = round(
                                (row["sell"] - row["buy"]) / row["buy"] * 100, 2)
                        row.setdefault("pnl", 0.0)
                        rows["data"].append(row)
                        ok += 1
            except Exception as e:
                messagebox.showerror("导入失败", str(e))
                return
            _trades_save(rows["data"])
            _refresh()
            messagebox.showinfo("导入完成", f"成功 {ok} 笔，跳过 {bad} 行")

        def _export():
            p = filedialog.asksaveasfilename(
                title="导出交割单 CSV", defaultextension=".csv",
                initialfile=f"交割单_{datetime.now().strftime('%Y%m%d')}.csv")
            if not p:
                return
            cols3 = ["date", "code", "name", "type", "slot", "mkt", "sec",
                     "vol", "buy", "sell", "pnl", "days", "mdd", "note"]
            try:
                with open(p, "w", encoding="utf-8-sig", newline="") as fp:
                    w = csv.DictWriter(fp, fieldnames=cols3, extrasaction="ignore")
                    w.writeheader()
                    for r in rows["data"]:
                        w.writerow(r)
                messagebox.showinfo("导出完成", p)
            except Exception as e:
                messagebox.showerror("导出失败", str(e))

        ttk.Button(btns, text="➕ 添加样本", command=_add).pack(
            side=tk.LEFT, padx=4)
        ttk.Button(btns, text="🗑 删除选中", command=_del).pack(
            side=tk.LEFT, padx=4)
        ttk.Button(btns, text="📥 导入CSV", command=_import).pack(
            side=tk.LEFT, padx=4)
        ttk.Button(btns, text="📤 导出CSV", command=_export).pack(
            side=tk.LEFT, padx=4)
        ttk.Button(btns, text="🔄 刷新统计", command=lambda: _refresh()).pack(
            side=tk.LEFT, padx=4)
        cb.bind("<<ComboboxSelected>>", lambda _e: _refresh())
        _refresh()


_SCAN_HELP = """【🎯 确定性扫描 · 打分口径】

一、扫描池（自动取，最多 26 只）
  · 妖股库存里的妖股（~/.stockyidong_yaogu_last_yaogu.json 的 disc）
  · 主线合力排名前 3 的板块，各取 6 只成分股（新浪板块接口）
  目的：把「已经在市场焦点里」的票，再过一遍确定性筛选。

二、四类买点判定（当日为最后一根 K 线）
  突破：收盘 > 前 20 日最高，且 量能 ≥ 前 5 日均量 1.5 倍，
        且 收盘在当日振幅上三分位
  回踩：近 8 日内出现过放量突破，当前价在 MA5/MA10 ±3% 内，
        不破 MA20，且 回踩量 ≤ 突破日 60%
  反转：近 20 日曾跌破 MA20，当日放量（≥前日 1.5 倍），
        出现长下影（影线 ≥ 实体 1.5 倍）或创 20 日新低后收回
  趋势延续：MA5 > MA10 > MA20，价格贴 MA10/MA20（±3~4%），
        且当日缩量回调
  缩量新高：收盘创 20 日新高但量能 <1×（惜售型一字/连板），
        不符合「放量突破」口径 → 形态项只给 60，封顶 B 级
  都没命中 → 「无形态」，直接封顶 48 分，不给 A/B 级

  盘中扫描：今日 bar 只有部分成交，量能按已交易时长折算后再比较，
  否则上午会全部误判成「缩量」。

三、确定性分（五维加权，避免单项堆分顶到 100）
  = 量能 40% + 位置 15% + 环境 20% + 赔率 15% + 形态 10%

  ① 量能项（40%）
     1.5~2.5× 前5日均量 → 100      2.5~3.5× → 60
     >3.5×（天量疑派发）  → 45      1.2~1.5× → 75
     1~1.2× → 55                   <1×（量能不足）→ 25
     另：量能创 20 日新高 +8；收盘位置偏离中位按 (收盘位置−50%)×30 加减
  ② 位置项（15%）
     60 日位置 <45% → 90；45~60% → 75；60~70% → 60
     70~85% → 40；>85%（高位易炸）→ 22；止损空间 ≤5% 再 +10
  ③ 环境项（20%）
     指数在 20 日线 → 80，跌破 → 25
     涨跌家数比 ≥1.5 +10；≥1 +5；<0.7 −15
     所属板块合力 ≥65 +10；<45 −15
  ④ 赔率项（15%）
     盈亏比 ≥3 → 95；≥2 → 85；≥1.5 → 65；≥1 → 45；<1 → 25
     止损空间 ≤5% 再 +5
  ⑤ 形态项（10%）
     突破 100 / 回踩 95 / 反转 85 / 趋势延续 75 / 缩量新高 60 / 无形态 0

  ⚠ 无形态一律封顶 48 分（D 级）：环境再好也不给 A/B，
    因为确定性必须来自「可验证的形态」，不能靠大盘分堆出来。
  ⚠ 突破日量能 >3.5×（天量）封顶 79 分（B 级）：按方法论，
    超过 3 倍均量多为情绪高潮或派发，不是健康突破。

四、等级
  A ≥80 高确定性·可重仓      单笔 ≤50%，总仓 ≤80%
  B 65~79 可参与·标准仓      单笔 ≤30%，总仓 ≤50%
  C 50~64 观察·轻仓          单笔 ≤10%，只跟踪不下重手
  D <50 不做                 排除法优先：命中一条不做

五、K 线上的标记
  ★ 确定性买点：当日打分后的买点位置
  B突：历史放量突破买点（收盘创 20 日新高 + 量 ≥1.5× + 上三分位）
  S滞：放量滞涨卖点（量 ≥1.8× 但收盘在下三分位）
  S破：跌破 20 日线卖点
  红虚线：止损位（结构低点或 MA20×0.99，最宽 5~6%）
  绿虚线：2R 目标位 = 买点 + 2 ×(买点 − 止损)
  60 日位置 =（现价 − 60 日最低）÷（60 日最高 − 60 日最低）

六、用它做排除，不是做推荐
  分数高只说明「条件齐」，不代表会涨；
  分数低说明「条件缺」，按纪律就不该重仓。
  真正的确定性来自：胜率 ≥60% + 盈亏比 ≥2 + 失败可识别。

数据源：AKShare 日 K（东财 → 新浪兜底）＋ 操盘存档（大盘/板块）
以上为量化口径梳理，不构成投资建议。
"""
