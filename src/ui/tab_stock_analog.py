# -*- coding: utf-8 -*-
"""🐟 个股涨跌 — 指数形态类比 + 个股自身分时类比

功能一：按「指数形态类比日」（与当前上证走势最相似的历史日），
        统计选中股票在这些类比日的当日涨跌幅，给出区间与上涨概率。
功能二：按「该股自身历史分时形态」类比：用今日已走完的 30 分钟
        走势，匹配该股历史上最相似的交易日，推算剩余路径、
        全天最高/最低点出现时段与收盘区间（主力做盘节奏）。
"""
from __future__ import annotations

import traceback
import queue
from concurrent.futures import ThreadPoolExecutor

import tkinter as tk
from tkinter import ttk

_SLOTS = ["10:00", "10:30", "11:00", "11:30",
          "13:30", "14:00", "14:30", "15:00"]
_AUTO_REFRESH_MS = 180000   # ⏰ 3 分钟自动刷新（与外围大涨/大跌 Tab 同周期）
_BG = "#F8FAFC"
_CARD = "#FFFFFF"
_TITLE = "#0D47A1"


def _pct(a, b):
    try:
        return (float(b) / float(a) - 1) * 100
    except Exception:
        return None


def _stats(vals):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return {}
    n = len(v)
    q = lambda p: v[min(n - 1, max(0, int(round((n - 1) * p))))]
    return {"n": n, "mean": sum(v) / n, "median": q(0.5),
            "q25": q(0.25), "q75": q(0.75),
            "up": sum(1 for x in v if x > 0) / n * 100,
            "min": v[0], "max": v[-1]}


# ═════════════════ 功能一：指数形态类比 → 个股涨跌 ═════════════════
def stock_daily_pct(code, start="20240101"):
    """个股日涨跌幅映射 {日期: 涨跌幅%}（东财→腾讯降级，前复权）。"""
    from ui.wozaoma import _daily
    df = _daily(code, days=900)
    if df is None or df.empty:
        raise RuntimeError("个股日线为空")
    df = df.sort_values("dt").reset_index(drop=True)
    out = {}
    prev = None
    for _, r in df.iterrows():
        d = str(r["dt"])[:10]
        c = float(r["close"])
        if prev:
            out[d] = (c / prev - 1) * 100
        prev = c
    return out


def index_analog_stock(code, top_k=10):
    """指数形态类比日 → 该股当日涨跌幅。"""
    from ui.tab_index_pattern import analyze_analog_days
    r = analyze_analog_days("000001", kind="index", top_k=top_k)
    analogs = r.get("analogs") or []
    if not analogs:
        return {"rows": [], "summary": {}, "error": r.get("error") or "无类比日"}
    dates = [a["date"] for a in analogs]
    pm = stock_daily_pct(code, start=min(dates).replace("-", ""))
    rows, vals = [], []
    for a in analogs:
        d = a["date"]
        p = pm.get(d)
        rows.append({"date": d, "idx": a.get("close"), "stock": p})
        if p is not None:
            vals.append(p)
    return {"rows": rows, "summary": _stats(vals),
            "idx_summary": _stats([a.get("close") for a in analogs]),
            "error": ""}


def index_analog_index(code, top_k=10):
    """指数模式：上证形态类比日 → 所选指数当日涨跌幅（替代「该股」列）"""
    from ui.tab_index_pattern import analyze_analog_days, fetch_kline
    r = analyze_analog_days("000001", kind="index", top_k=top_k)
    analogs = r.get("analogs") or []
    if not analogs:
        return {"rows": [], "summary": {},
                "error": r.get("error") or "无类比日"}
    try:
        df = fetch_kline(code, kind="index", days=900)
    except Exception as e:
        return {"rows": [], "summary": {}, "error": f"指数日线失败：{e}"}
    pm, prev = {}, None
    for _, row in df.iterrows():
        d = str(row["date"])[:10]
        c = float(row["close"])
        if prev:
            pm[d] = (c / prev - 1) * 100
        prev = c
    rows, vals = [], []
    for a in analogs:
        d = a["date"]
        p = pm.get(d)
        rows.append({"date": d, "idx": a.get("close"), "stock": p})
        if p is not None:
            vals.append(p)
    return {"rows": rows, "summary": _stats(vals),
            "idx_summary": _stats([a.get("close") for a in analogs]),
            "error": ""}


# ═════════════════ 功能二：个股自身分时类比 ═════════════════
_SLOT_WINDOWS = [
    ("10:00", "09:30"), ("10:30", "10:00"), ("11:00", "10:30"),
    ("11:30", "11:00"), ("13:30", "13:00"), ("14:00", "13:30"),
    ("14:30", "14:00"), ("15:00", "14:30"),
]


def _patch_today_5min(code, kind, days, per):
    """🆕 用 5 分钟线补齐「今日已走完的 30 分钟时段」

    新浪 30 分钟线的当日第一根要 10:00 才生成，09:30-10:00 之间直接取 30 分钟
    数据会完全没有今天，只能拿上一交易日整天顶替「今日」——这正是「看着像昨天
    数据」的原因。这里用 5 分钟线把今天已收盘的时段补进来。
    """
    from datetime import datetime as _dt
    from ui.tab_index_pattern import fetch_minute_data_sina
    now = _dt.now()
    today = now.strftime("%Y-%m-%d")
    now_hm = now.strftime("%H:%M")
    d5 = fetch_minute_data_sina(code, kind=kind, scale=5, datalen=1023)
    if d5 is None or getattr(d5, "empty", True):
        return
    g = d5[d5["date"].astype(str) == today]
    if g.empty:
        return
    filled = {}
    for slot, start in _SLOT_WINDOWS:
        if slot > now_hm:          # 该 30 分钟时段还没走完，不补
            break
        seg = g[(g["time"].astype(str) > start) & (g["time"].astype(str) <= slot)]
        if seg.empty:
            continue
        filled[slot] = float(seg["close"].iloc[-1])
    last5 = None
    try:
        last5 = (str(g["time"].astype(str).iloc[-1])[:5],
                 float(g["close"].astype(float).iloc[-1]))
    except Exception:  # noqa: BLE001
        pass
    if not filled and last5 is None:
        return
    if today not in days:
        if not filled:
            return                 # 今日还没有任何完整 30 分钟段，不强行加入
        days.append(today)
        days.sort()
    cur = per.setdefault(today, {"close": {}, "hi": None, "lo": None})
    cur.setdefault("close", {}).update(filled)
    if last5:
        cur["last5"] = last5
    try:
        cur["hi"] = str(g.loc[g["high"].astype(float).idxmax(), "time"])[:5]
        cur["lo"] = str(g.loc[g["low"].astype(float).idxmin(), "time"])[:5]
    except Exception:  # noqa: BLE001
        pass
    if filled:
        print(f"[个股涨跌] 🆕 {today} 用 5 分钟线补齐今日 {len(filled)} 个时段",
              flush=True)


def _load_paths(code, scale=30, kind="stock"):
    from ui.tab_index_pattern import fetch_minute_data_sina
    df = fetch_minute_data_sina(code, kind=kind, scale=scale,
                                datalen=1023)
    if df is None or df.empty:
        raise RuntimeError("分时数据为空")
    days = sorted({str(x) for x in df["date"].unique()})
    per = {}
    for d in days:
        g = df[df["date"].astype(str) == d]
        if g.empty:
            continue
        close = {str(t)[:5]: float(c) for t, c in zip(g["time"], g["close"])}
        try:
            hi_t = str(g.loc[g["high"].astype(float).idxmax(), "time"])[:5]
            lo_t = str(g.loc[g["low"].astype(float).idxmin(), "time"])[:5]
        except Exception:
            hi_t = lo_t = None
        per[d] = {"close": close, "hi": hi_t, "lo": lo_t}
    # 🆕 今日补齐（30 分钟线当日首根要 10:00 才有）
    try:
        _patch_today_5min(code, kind, days, per)
    except Exception as _e:  # noqa: BLE001
        print(f"[个股涨跌] 今日 5 分钟补齐失败: {_e}", flush=True)
    # 前收：用上一交易日 15:00 收盘
    prev = {}
    last = None
    for d in days:
        if last is not None:
            prev[d] = per.get(last, {}).get("close", {}).get("15:00")
        last = d
    vals = {}
    for d in days:
        pc = prev.get(d)
        if not pc:
            continue
        vals[d] = {s: round((c / pc - 1) * 100, 2)
                   for s, c in per[d]["close"].items() if s in _SLOTS}
    # 🆕 今日实时涨跌幅（30 分钟图当日首根 10:00 才出，早盘先用 5 分钟线给实时值）
    live = None
    try:
        from datetime import datetime as _dt
        _t = _dt.now().strftime("%Y-%m-%d")
        l5 = per.get(_t, {}).get("last5")
        _pc = prev.get(_t)
        if l5 and _pc:
            live = {"date": _t, "time": l5[0],
                    "pct": round((l5[1] / _pc - 1) * 100, 2)}
    except Exception:  # noqa: BLE001
        live = None
    return days, per, vals, live


def _cross_signals(tvals, mvals):
    """今日相对类比均线的穿越：上穿=买点，下穿=卖点。"""
    sig = []
    prev = None
    for s in _SLOTS:
        t, m = tvals.get(s), mvals.get(s)
        if t is None or m is None:
            continue
        d = t - m
        if prev is not None:
            pd_, _ps = prev
            if pd_ <= 0 < d:
                sig.append((s, "买"))
            elif pd_ >= 0 > d:
                sig.append((s, "卖"))
        prev = (d, s)
    return sig


def draw_analog_ax(ax, res, title=None, dark=False, fs=9):
    """把「上证 30 分钟分时类比」画到给定 ax —— 个股涨跌 Tab 与今日计划共用

    灰=历史类比日 / 橙=类比日均线 / 粉=今日实际（非今日会改名）/
    ▲买 ▼卖 / 绿虚线=预测最高点 / 绿字高、红字低=历史高低温时段占比。
    """
    import numpy as np
    slots = list(_SLOTS)
    x = list(range(len(slots)))
    c_gray = "#78909C" if dark else "#B0BEC5"
    c_today = "#FF4081" if dark else "#D81B60"
    c_txt = "#E6EDF3" if dark else "#0D47A1"
    c_grid = "#455A64" if dark else "#90A4AE"

    for a in res.get("analogs") or []:
        ys = [a.get("vals", {}).get(s) for s in slots]
        ax.plot(x, [v if v is not None else float("nan") for v in ys],
                color=c_gray, lw=0.6, alpha=0.45)
    my = [res.get("mean_path", {}).get(s) for s in slots]
    ax.plot(x, [v if v is not None else float("nan") for v in my],
            color="#FB8C00", lw=1.6 if dark else 2.2, label="类比日分时均线")
    ty = [res.get("tvals", {}).get(s) for s in slots]
    lbl = ("今日实际" if res.get("is_today", True) else
           f"{str(res.get('today', ''))[5:]} 实际（非今日）")
    ax.plot(x, [v if v is not None else float("nan") for v in ty],
            color=c_today, lw=1.8 if dark else 2.6, marker="o",
            ms=2.5 if dark else 3, label=lbl)

    # 相对类比均线的买卖点
    for s, act in (res.get("signals") or []):
        if s not in slots or s not in (res.get("tvals") or {}):
            continue
        i, y = slots.index(s), res["tvals"][s]
        buy = act == "买"
        ax.scatter([i], [y], marker="^" if buy else "v",
                   s=80 if dark else 110,
                   color="#D32F2F" if buy else "#2E7D32",
                   edgecolors="white", linewidths=1.0, zorder=6)
        ax.annotate(act, xy=(i, y), xytext=(5, 8 if buy else -12),
                    textcoords="offset points", fontsize=fs,
                    fontweight="bold", zorder=7,
                    color="#D32F2F" if buy else "#2E7D32")
    # 推断最高点 / 最低点：虚线 + 贴折线标注（与指数走势图同一套算法）
    _box_fc = "#0B1220" if dark else "#FFFFFF"
    for _key, _txt, _col, _dy in (("pred_hi_slot", "猜高", "#43A047", 13),
                                  ("pred_lo_slot", "猜低", "#1E88E5", -15)):
        _sl = res.get(_key)
        if _sl in slots:
            _i = slots.index(_sl)
            _y = (res.get("mean_path") or {}).get(_sl)
            ax.axvline(_i, color=_col, ls="--", lw=1.0, zorder=3)
            if _y is not None:
                ax.annotate(f"{_txt} {_sl}", xy=(_i, _y), xytext=(0, _dy),
                            textcoords="offset points", ha="center",
                            fontsize=max(6, fs - 1), fontweight="bold",
                            color=_col, zorder=9,
                            bbox=dict(boxstyle="round,pad=0.15",
                                      fc=_box_fc, ec=_col, lw=0.6,
                                      alpha=0.85))
    # 历史类比日的高/低温时段占比
    for s, p in (res.get("hi_top") or [])[:2]:
        if s in slots:
            ax.annotate(f"高{p}%", xy=(slots.index(s), 1.0),
                        xycoords=("data", "axes fraction"), ha="center",
                        va="bottom", fontsize=max(6, fs - 1),
                        color="#66BB6A" if dark else "#2E7D32", zorder=8)
    for s, p in (res.get("lo_top") or [])[:2]:
        if s in slots:
            ax.annotate(f"低{p}%", xy=(slots.index(s), 0.0),
                        xycoords=("data", "axes fraction"), ha="center",
                        va="top", fontsize=max(6, fs - 1),
                        color="#EF5350" if dark else "#D32F2F", zorder=8)

    ax.axhline(0, color=c_grid, lw=0.6)
    ax.grid(alpha=0.22 if dark else 0.25, ls=":")
    ax.set_xticks(x)
    ax.set_xticklabels(slots, fontsize=max(6, fs - 1),
                       rotation=30 if dark else 0)
    ax.set_ylabel("涨跌幅 %", fontsize=fs - 1, color=c_txt)
    ax.tick_params(labelsize=max(6, fs - 1))
    if dark:
        ax.tick_params(colors=c_txt)
        for sp in ax.spines.values():
            sp.set_color("#37474F")
    if title:
        ax.set_title(title, fontsize=fs + 1, loc="left", color=c_txt)
    leg = ax.legend(fontsize=max(6, fs - 1), loc="upper left")
    if dark:
        leg.get_frame().set_facecolor("#0B1220")
        leg.get_frame().set_edgecolor("#37474F")
        for t in leg.get_texts():
            t.set_color("#E6EDF3")


def stock_intraday_analog(code, top_k=10, scale=30, kind="stock", date=None):
    """date: 指定历史日期（YYYY-MM-DD）做回溯，None=今日。"""
    days, per, vals, live = _load_paths(code, scale, kind)
    return _analog_from_paths(days, per, vals, top_k, live=live, today=date)


def _analog_from_paths(days, per, vals, top_k=10, live=None, today=None):
    """通用：给定历史分时路径，做类比、均值、高低点与买卖点统计。

    today: 指定某历史日期作为「目标日」做回溯；None=今日（盘中优先真实今日）。
    """
    days = [d for d in days if d in vals]
    if len(days) < 6:
        raise RuntimeError("历史分时样本不足")
    # 取「今日」：优先真实今日（含 5 分钟线补齐的时段）
    # · 盘中（今天只走到 11:30，共 4 根 30 分钟 bar）也必须用今天，
    #   否则会拿上一交易日的完整数据当"今日"，看起来数据莫名其妙齐了
    # · 今日完全没数据（未开盘/非交易日）才回退到最近有数据的交易日
    from datetime import datetime as _dt
    real_today = _dt.now().strftime("%Y-%m-%d")
    if today:
        td = str(today)
        if td in vals and vals[td]:
            today = td
            is_today = False
        else:
            raise RuntimeError(f"{td} 没有分时数据（可能非交易日）")
    elif real_today in vals and vals[real_today]:
        today = real_today
        is_today = True
    else:
        cand = None
        for d_ in reversed(days[-3:]):
            if len(vals[d_]) >= 2:
                cand = d_
                break
        today = cand or days[-1]
        is_today = today == real_today
    days = [d for d in days if d <= today]
    tvals = vals[today]
    done = [s for s in _SLOTS if s in tvals]
    if not done:
        raise RuntimeError("今日尚无分时数据")
    # 30 分钟接口会先返回「正在走」的那根（如 09:50 时已有 10:00 这根），单独标注
    from datetime import datetime as _dt2
    _now_hm = _dt2.now().strftime("%H:%M")
    ongoing = [] if not is_today else [s for s in done if s > _now_hm]

    scored = []
    _need = max(1, min(2, len(done)))     # 早盘只有 1 个时段时也允许类比
    for d in days[:-1]:
        v = vals[d]
        common = [s for s in done if s in v]
        if len(common) < _need:
            continue
        dist = sum(abs(v[s] - tvals[s]) for s in common) / len(common)
        scored.append((dist, d))
    if not scored:
        raise RuntimeError("没有可比的历史分时")
    scored.sort(key=lambda x: x[0])
    picked = scored[:top_k]

    analogs = []
    for dist, d in picked:
        analogs.append({"date": d, "dist": round(dist, 2),
                        "vals": vals[d],
                        "hi_slot": per[d].get("hi"), "lo_slot": per[d].get("lo")})

    mean_path = {}
    for s in _SLOTS:
        xs = [a["vals"][s] for a in analogs if s in a["vals"]]
        if xs:
            mean_path[s] = round(sum(xs) / len(xs), 2)

    def _top(cnt):
        if not cnt:
            return []
        tot = sum(cnt.values())
        rank = sorted(cnt.items(),
                      key=lambda kv: (-kv[1], _order(kv[0])))
        return [(k, round(v / tot * 100)) for k, v in rank[:3]]

    def _order(s):
        return _SLOTS.index(s) if s in _SLOTS else 99

    hi_cnt, lo_cnt = {}, {}
    for a in analogs:
        if a["hi_slot"] in _SLOTS:
            hi_cnt[a["hi_slot"]] = hi_cnt.get(a["hi_slot"], 0) + 1
        if a["lo_slot"] in _SLOTS:
            lo_cnt[a["lo_slot"]] = lo_cnt.get(a["lo_slot"], 0) + 1

    future = [s for s in _SLOTS if s not in done]
    pred_hi_slot = max(mean_path, key=lambda s: mean_path[s]) if mean_path else None
    pred_lo_slot = min(mean_path, key=lambda s: mean_path[s]) if mean_path else None
    cur_lo = min((tvals[s], s) for s in done)
    cur_hi = max((tvals[s], s) for s in done)

    # 做 T 统计：类比日振幅 + 「先低后高」比例（低吸高抛可成）
    amps, ok_t, t_n = [], 0, 0
    for a in analogs:
        vs = [v for s, v in a["vals"].items() if s in _SLOTS]
        if not vs:
            continue
        t_n += 1
        amps.append(max(vs) - min(vs))
        lo, hi = a["lo_slot"], a["hi_slot"]
        if lo in _SLOTS and hi in _SLOTS and _SLOTS.index(lo) < _SLOTS.index(hi):
            ok_t += 1

    return {
        "today": today, "tvals": tvals, "done": done,
        "data_date": today, "is_today": is_today, "real_today": real_today,
        "live": live, "ongoing": ongoing,
        "analogs": analogs, "mean_path": mean_path,
        "hi_top": _top(hi_cnt), "lo_top": _top(lo_cnt),
        "hi_cnt": hi_cnt, "lo_cnt": lo_cnt, "n": len(analogs),
        "future": future, "pred_hi_slot": pred_hi_slot,
        "pred_lo_slot": pred_lo_slot,
        "cur_hi": cur_hi, "cur_lo": cur_lo,
        "pred_close": mean_path.get("15:00"),
        "pred_hi": max(mean_path.values()) if mean_path else None,
        "pred_lo": min(mean_path.values()) if mean_path else None,
        "match": max(0, min(100, round(100 - (picked[0][0] if picked else 0) * 20))),
        "signals": _cross_signals(tvals, mean_path),
        "t_success": round(ok_t / t_n * 100) if t_n else None,
        "avg_amp": round(sum(amps) / len(amps), 2) if amps else None,
        "t_n": t_n,
    }


def index_intraday_analog(top_k=10, scale=30):
    """上证自身分时类比：当日指数分时 vs 多条类比分时 + 类比均线。"""
    return stock_intraday_analog("000001", top_k=top_k, scale=scale,
                                 kind="index")


def stock_industry(code):
    """个股所属行业：东财个股信息 → 雪球基础信息降级。"""
    code = str(code).zfill(6)
    try:
        import akshare as ak
        df = ak.stock_individual_info_em(symbol=code)
        for _, r in df.iterrows():
            if str(r.iloc[0]).strip() in ("行业", "所属行业"):
                return str(r.iloc[1]).strip()
    except Exception:
        pass
    try:
        import akshare as ak
        pre = "SH" if code.startswith(("6", "68")) else "SZ"
        df = ak.stock_individual_basic_info_xq(symbol=f"{pre}{code}")
        for _, r in df.iterrows():
            if str(r.iloc[0]).strip() in ("所属行业", "行业"):
                return str(r.iloc[1]).strip()
    except Exception:
        pass
    return ""


def sector_members(industry, top_n=6):
    """行业板块成分股，按流通市值取前 N：[(code, name, mcap)]"""
    import akshare as ak
    df = None
    try:
        df = ak.stock_board_industry_cons_em(symbol=industry)
    except Exception:
        df = None
    if df is None or getattr(df, "empty", True):
        fn = getattr(ak, "stock_board_industry_cons_ths", None)
        if fn is not None:
            try:
                df = fn(symbol=industry)
            except Exception:
                df = None
    if df is None or getattr(df, "empty", True):
        return []
    cols = {str(c): c for c in df.columns}

    def pick(*names):
        for n in names:
            if n in cols:
                return cols[n]
        return None

    ccol = pick("代码", "股票代码")
    ncol = pick("名称", "股票简称")
    mcol = pick("流通市值", "市值")
    rows = []
    for _, r in df.iterrows():
        code = str(r.get(ccol, "") if ccol else "").zfill(6)
        name = str(r.get(ncol, "") if ncol else "")
        try:
            mcap = float(r.get(mcol) or 0) if mcol else 0.0
        except Exception:
            mcap = 0.0
        if code and code != "000000" and code.isdigit():
            rows.append((code, name, mcap))
    rows.sort(key=lambda x: x[2], reverse=True)
    return rows[:top_n]


def sector_bundle(code, top_k=10, top_n=8):
    """板块 + 板块龙头分时类比：成分股等权均值路径；龙头=当日涨幅最大。"""
    ind = stock_industry(code)
    if not ind:
        raise RuntimeError("未取到该股所属行业")
    members = sector_members(ind, top_n)
    if len(members) < 2:
        raise RuntimeError(f"板块「{ind}」成分股不足")
    loaded = []
    for c, n, _m in members:
        try:
            days, per, vals, _live = _load_paths(c)
        except Exception:
            continue
        ds = [d for d in days if d in vals]
        if ds:
            loaded.append((c, n, ds, per, vals))
    if len(loaded) < 2:
        raise RuntimeError(f"板块「{ind}」分时取数失败")
    agg = {}
    for _c, _n, _ds, _per, vals in loaded:
        for d, sv in vals.items():
            for s, v in sv.items():
                agg.setdefault(d, {}).setdefault(s, []).append(v)
    vals_avg = {d: {s: round(sum(xs) / len(xs), 2) for s, xs in sv.items()}
                for d, sv in agg.items()}
    per_avg = {}
    for d, sv in vals_avg.items():
        if sv:
            per_avg[d] = {"close": sv,
                          "hi": max(sv, key=lambda s: sv[s]),
                          "lo": min(sv, key=lambda s: sv[s])}
    sec = _analog_from_paths(sorted(vals_avg), per_avg, vals_avg, top_k)
    sec["industry"] = ind
    sec["members"] = [(c, n) for c, n, _ds, _per, _v in loaded]
    best = None
    for c, n, ds, per, vals in loaded:
        tv = vals[ds[-1]]
        pct = tv.get("15:00", max(tv.values()) if tv else None)
        if pct is None:
            continue
        if best is None or pct > best[0]:
            best = (pct, c, n, ds, per, vals)
    ld = None
    if best:
        pct, c, n, ds, per, vals = best
        ld = _analog_from_paths(ds, per, vals, 10)
        ld["industry"] = ind
        ld["leader"] = {"code": c, "name": n, "today": round(pct, 2)}
    return {"sector": sec, "leader": ld, "industry": ind}



# ═════════════════ UI ═════════════════
_DIALOGS = {}

# 相关板块 ETF（下拉框可直接切换）
# 主名单复用「大盘气候」的 51 只主流 ETF（宽基/科技/新能源/消费医药/
# 金融红利/跨境/传媒主题），再补本页原有的 7 只细分行业 ETF。
_EXTRA_ETFS = [
    ("512480", "半导体ETF"), ("512170", "医疗ETF"),
    ("515030", "新能源车ETF"), ("515790", "光伏ETF"),
    ("515050", "5G通信ETF"), ("516950", "基建ETF"),
    ("159825", "农业ETF"),
]


def _etf_universe():
    """51 只气候 ETF + 本页补充（按代码去重）→ [(code, name), ...]"""
    rows, seen = [], set()

    def _add(code, name):
        code = str(code)
        if code in seen:
            return
        seen.add(code)
        rows.append((code, name))

    try:
        from ui.dialog_market_climate import ETF_LIST
        for kind, code, _mkt, name in ETF_LIST:
            if kind == "etf":
                _add(code, name)
    except Exception:
        pass
    for c, n in _EXTRA_ETFS:
        _add(c, n)
    return rows


_SECTOR_ETFS = _etf_universe()


def show_stock_analog_dialog(parent, code, name="", pool=None):
    """独立弹窗：个股类比分时。

    pool: [(code, name), ...] 可切换的妖股/主线股票；
    下拉框另内置常用板块 ETF，选中即切换到其类比分时图。
    """
    key = str(code).zfill(6)
    try:
        w = _DIALOGS.get(key)
        if w is not None and w.winfo_exists():
            w.lift()
            w.focus_force()
            return w
    except Exception:
        pass
    win = tk.Toplevel(parent)
    _DIALOGS[key] = win
    win.title(f"🐟 个股类比分时 — {name}({key})")
    try:
        win.state("zoomed")
    except Exception:
        win.geometry("1500x900")
    win.configure(bg=_BG)

    opts, seen = [], set()

    def _add(c, n, kind):
        c = str(c).zfill(6)
        if not c.isdigit() or len(c) != 6 or c in seen:
            return
        seen.add(c)
        opts.append((c, n or c, kind))

    _add(key, name, "stock")
    for c, n in (pool or []):
        _add(c, n, "stock")
    for c, n in _SECTOR_ETFS:
        _add(c, n, "etf")

    bar = tk.Frame(win, bg="#E3F2FD")
    bar.pack(fill=tk.X)
    tk.Label(bar, text="📌 标的", bg="#E3F2FD", fg="#0D47A1",
             font=("", 12, "bold")).pack(side=tk.LEFT, padx=(10, 4), pady=5)
    labels = [f"{n}({c}){' · ETF' if k == 'etf' else ''}"
              for c, n, k in opts]
    var = tk.StringVar(value=labels[0] if labels else "")
    combo = ttk.Combobox(bar, values=labels, textvariable=var,
                         width=34, state="readonly")
    combo.pack(side=tk.LEFT, padx=4)
    tk.Label(bar, text="可切换妖股/主线个股与板块 ETF，图表随之重算",
             bg="#E3F2FD", fg="#1565C0",
             font=("", 10)).pack(side=tk.LEFT, padx=8)

    body = tk.Frame(win, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True)
    holder = {"frame": None}

    def _show(c, n, kind):
        if holder["frame"] is not None:
            try:
                holder["frame"].destroy()
            except Exception:
                pass
        f = tk.Frame(body, bg=_BG)
        f.pack(fill=tk.BOTH, expand=True)
        holder["frame"] = f
        build_stock_analog_tab(f, win, lambda: (n, c, kind, None))

    def _on_sel(_e=None):
        idx = combo.current()
        if 0 <= idx < len(opts):
            c, n, k = opts[idx]
            win.title(f"🐟 个股类比分时 — {n}({c})")
            _show(c, n, k)

    combo.bind("<<ComboboxSelected>>", _on_sel)
    _show(key, name, "stock")
    return win


def build_stock_analog_tab(parent, win, get_target):
    """在指数形态窗口内新增「🐟 个股涨跌」Tab。"""
    state = {"code": "", "name": "", "busy": False, "loaded": ""}
    q = queue.Queue()

    def _poll():
        try:
            while True:
                q.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            traceback.print_exc()
        try:
            if not parent.winfo_exists():
                return
            win.after(150, _poll)
        except Exception:
            pass

    win.after(150, _poll)

    top = tk.Frame(parent, bg="#E3F2FD")
    top.pack(fill=tk.X)
    tk.Label(top, text="🐟 个股涨跌", bg="#E3F2FD", fg=_TITLE,
             font=("", 12, "bold")).pack(side=tk.LEFT, padx=(8, 10))
    lbl_code = tk.Label(top, text="标的：—", bg="#E3F2FD",
                        font=("", 10, "bold"))
    lbl_code.pack(side=tk.LEFT, padx=4)
    lbl_status = tk.Label(top, text="", bg="#E3F2FD", fg="#00695C",
                          font=("", 10))
    lbl_status.pack(side=tk.LEFT, padx=10)
    btn = tk.Button(top, text="🔄 刷新", bg="#1565C0", fg="white",
                    relief=tk.FLAT, font=("", 10, "bold"))
    btn.pack(side=tk.RIGHT, padx=8, pady=4)

    body = tk.PanedWindow(parent, orient=tk.VERTICAL, bg=_BG, bd=0,
                          sashwidth=6)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

    # ── 上：功能一 ──
    f1 = tk.Frame(body, bg=_BG)
    body.add(f1, minsize=170, height=210)
    tk.Label(f1, text="① 指数形态类比 → 该股当日涨跌幅", bg=_BG,
             fg=_TITLE, font=("", 11, "bold"), anchor="w").pack(
        fill=tk.X, pady=(4, 2))
    lbl_f1 = tk.Label(f1, text="等待刷新…", bg=_BG, fg="#37474F",
                      font=("", 10), anchor="w", justify=tk.LEFT)
    lbl_f1.pack(fill=tk.X, padx=4)
    cols = ("date", "idx", "stock")
    tv1 = ttk.Treeview(f1, columns=cols, show="headings", height=6)
    for c, t, w in zip(cols, ("类比日", "上证当日%", "该股当日%"),
                       (110, 100, 100)):
        tv1.heading(c, text=t)
        tv1.column(c, width=w, anchor="center")
    sb1 = ttk.Scrollbar(f1, orient=tk.VERTICAL, command=tv1.yview)
    tv1.configure(yscrollcommand=sb1.set)
    sb1.pack(side=tk.RIGHT, fill=tk.Y)
    tv1.pack(fill=tk.BOTH, expand=True, padx=4, pady=(2, 4))

    # ── 下：功能二 ──
    f2 = tk.Frame(body, bg=_BG)
    body.add(f2, minsize=430)
    hdr = tk.Frame(f2, bg=_BG)
    hdr.pack(fill=tk.X, pady=(4, 0))
    tk.Label(hdr, text="② 该股 / 指数历史分时类比 → 全天最高/最低点时段",
             bg=_BG, fg=_TITLE, font=("", 11, "bold"), anchor="w").pack(
        side=tk.LEFT)
    font_state = {"size": 13}
    tk.Button(hdr, text="A+", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 10, "bold"), width=3,
              command=lambda: _zoom(1)).pack(side=tk.RIGHT, padx=2)
    size_lbl = tk.Label(hdr, text="13", bg=_BG, fg=_TITLE,
                        font=("", 10, "bold"), width=3)
    size_lbl.pack(side=tk.RIGHT)
    tk.Button(hdr, text="A-", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 10, "bold"), width=3,
              command=lambda: _zoom(-1)).pack(side=tk.RIGHT, padx=2)
    tk.Label(hdr, text="字号", bg=_BG, fg="#607D8B",
             font=("", 10)).pack(side=tk.RIGHT, padx=(6, 2))
    btn_eye = tk.Button(hdr, text="👁 隐藏图", bg="#455A64", fg="white",
                        relief=tk.FLAT, font=("", 10, "bold"))
    btn_eye.pack(side=tk.RIGHT, padx=(2, 8))

    pw = tk.PanedWindow(f2, orient=tk.VERTICAL, bg=_BG, bd=0, sashwidth=5)
    pw.pack(fill=tk.BOTH, expand=True)

    top_row = tk.Frame(pw, bg=_BG)
    pw.add(top_row, minsize=200, stretch="always")

    def _toggle_top():
        """隐藏 / 显示「该股 + 上证」这一行类比图。"""
        if _eye["on"]:
            try:
                pw.forget(top_row)
            except Exception:
                traceback.print_exc()
            btn_eye.config(text="👁 显示图")
        else:
            try:
                # 回到最上面：优先插在板块行前，板块行收起时插在 ETF 前
                if str(bot_row) in [str(w) for w in pw.panes()]:
                    pw.add(top_row, minsize=200, stretch="always",
                           before=bot_row)
                else:
                    pw.add(top_row, minsize=200, stretch="always",
                           before=etf_box)
            except Exception:
                traceback.print_exc()
            btn_eye.config(text="👁 隐藏图")
        _eye["on"] = not _eye["on"]

    _eye = {"on": True}
    btn_eye.config(command=_toggle_top)
    pw1 = tk.PanedWindow(top_row, orient=tk.HORIZONTAL, bg=_BG, bd=0,
                         sashwidth=5)
    pw1.pack(fill=tk.BOTH, expand=True)
    left = tk.Frame(pw1, bg=_BG)
    pw1.add(left, minsize=380)
    idx_holder = tk.Frame(pw1, bg=_BG)      # 上证指数分时类比：与该股同一行
    pw1.add(idx_holder, minsize=280)
    right = tk.Frame(pw1, bg=_CARD)
    pw1.add(right, minsize=270)

    chart_holder = tk.Frame(left, bg=_BG)
    chart_holder.pack(fill=tk.BOTH, expand=True)
    txt = tk.Text(right, wrap=tk.WORD, bg=_CARD, fg="#263238",
                  font=("PingFang SC", 13), bd=0, padx=8, pady=6)
    txt.pack(fill=tk.BOTH, expand=True)
    txt.tag_configure("hi", foreground="#C62828",
                      font=("PingFang SC", 13, "bold"))
    txt.tag_configure("lo", foreground="#2E7D32",
                      font=("PingFang SC", 13, "bold"))
    txt.tag_configure("warn", foreground="#EF6C00")
    txt.tag_configure("goal", foreground="#1565C0")

    bot_row = tk.Frame(pw, bg=_BG)
    pw.add(bot_row, minsize=360)     # 板块/龙头类比：高度为原来 2 倍
    pw2 = tk.PanedWindow(bot_row, orient=tk.HORIZONTAL, bg=_BG, bd=0,
                         sashwidth=5)
    pw2.pack(fill=tk.BOTH, expand=True)
    sector_box = tk.Frame(pw2, bg=_BG)
    pw2.add(sector_box, minsize=320)
    sec_holder = tk.Frame(sector_box, bg=_BG)
    sec_holder.pack(fill=tk.BOTH, expand=True)
    sec_desc = tk.Label(sector_box, text="板块分时类比：等待刷新…",
                        bg=_BG, fg="#37474F", font=("", 9),
                        justify=tk.LEFT, anchor="w", wraplength=330)
    sec_desc.pack(fill=tk.X, padx=2)
    leader_box = tk.Frame(pw2, bg=_BG)
    pw2.add(leader_box, minsize=320)
    lead_holder = tk.Frame(leader_box, bg=_BG)
    lead_holder.pack(fill=tk.BOTH, expand=True)
    lead_desc = tk.Label(leader_box, text="板块龙头分时类比：等待刷新…",
                         bg=_BG, fg="#37474F", font=("", 9),
                         justify=tk.LEFT, anchor="w", wraplength=330)
    lead_desc.pack(fill=tk.X, padx=2)
    stats_box = tk.Frame(pw1, bg=_CARD)      # 情绪周期/做T统计：放到上面一行
    pw1.add(stats_box, minsize=260)
    stats_txt = tk.Text(stats_box, wrap=tk.WORD, bg=_CARD, fg="#263238",
                        font=("PingFang SC", 13), bd=0, padx=8, pady=6)
    stats_txt.pack(fill=tk.BOTH, expand=True)
    stats_txt.tag_configure("hi", foreground="#C62828")
    stats_txt.tag_configure("lo", foreground="#2E7D32")
    stats_txt.tag_configure("warn", foreground="#EF6C00")
    stats_txt.tag_configure("goal", foreground="#1565C0")

    # ── 板块 ETF 分时类比（全量 · 3 列，接在上证指数分时下方）──
    etf_box = tk.Frame(pw, bg=_BG)
    pw.add(etf_box, minsize=430, stretch="always")
    etf_hdr = tk.Frame(etf_box, bg=_BG)
    etf_hdr.pack(fill=tk.X, pady=(2, 0))
    tk.Label(etf_hdr, text=f"③ 板块 ETF 分时类比（{len(_SECTOR_ETFS)} 只 · 3 列）",
             bg=_BG, fg=_TITLE, font=("", 11, "bold")).pack(side=tk.LEFT)
    etf_lbl = tk.Label(etf_hdr, text="刷新后自动加载（双击本区可整块弹窗）",
                       bg=_BG, fg="#607D8B", font=("", 9))
    etf_lbl.pack(side=tk.LEFT, padx=8)
    tk.Label(etf_hdr, text="灰=类比日　橙=类比均线　红=今日　▲买 ▼卖　"
                           "绿虚线=预测最高点",
             bg=_BG, fg="#78909C", font=("", 9)).pack(side=tk.LEFT, padx=6)
    tk.Button(etf_hdr, text="⤢ 整块放大", bg="#455A64", fg="white",
              relief=tk.FLAT, font=("", 9, "bold"),
              command=lambda: _open_etf_popup()).pack(side=tk.RIGHT, padx=4)
    etf_canvas = tk.Canvas(etf_box, bg=_BG, highlightthickness=0, height=560)
    etf_vsb = ttk.Scrollbar(etf_box, orient=tk.VERTICAL,
                            command=etf_canvas.yview)
    etf_canvas.configure(yscrollcommand=etf_vsb.set)
    etf_vsb.pack(side=tk.RIGHT, fill=tk.Y)
    etf_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    etf_grid = tk.Frame(etf_canvas, bg=_BG)
    _etf_win = etf_canvas.create_window((0, 0), window=etf_grid, anchor="nw")
    etf_grid.bind("<Configure>", lambda e: etf_canvas.configure(
        scrollregion=etf_canvas.bbox("all")))
    etf_canvas.bind("<Configure>", lambda e: etf_canvas.itemconfigure(
        _etf_win, width=e.width))
    _ETF_COLS = 3
    for _i in range(_ETF_COLS):
        etf_grid.columnconfigure(_i, weight=1, uniform="etf")
    for _r in range((len(_SECTOR_ETFS) + _ETF_COLS - 1) // _ETF_COLS):
        etf_grid.rowconfigure(_r, weight=1, uniform="etfr")
    etf_cells = []
    for _i, (_c, _n) in enumerate(_SECTOR_ETFS):
        _cell = tk.Frame(etf_grid, bg="#FFFFFF", bd=0,
                         highlightthickness=1,
                         highlightbackground="#E0E0E0")
        _cell.grid(row=_i // _ETF_COLS, column=_i % _ETF_COLS,
                   sticky="nsew", padx=2, pady=2)
        tk.Label(_cell, text=f"{_n}({_c})", bg="#FFFFFF", fg="#0D47A1",
                 font=("", 10, "bold"), anchor="w").pack(fill=tk.X, padx=4)
        _holder = tk.Frame(_cell, bg="#FFFFFF", height=160)
        _holder.pack(fill=tk.BOTH, expand=True, padx=2, pady=(0, 2))
        etf_cells.append((_c, _n, _holder))

    etf_results = {}
    _ETFPOP = {"win": None, "holders": []}

    def _draw_pop(name, res):
        """弹窗已打开时，把小图算好的结果补画到大图格子里。"""
        w = _ETFPOP.get("win")
        if w is None or not w.winfo_exists():
            return
        for n, holder in _ETFPOP.get("holders", []):
            if n == name:
                _draw_etf(holder, res, n, figsize=(4.6, 2.4), dpi=96,
                          key=f"pop:{n}")

    def _open_etf_popup():
        """双击 ETF 区 → 弹窗整块显示 14 只 ETF 分时类比。"""
        w = _ETFPOP.get("win")
        if w is not None and w.winfo_exists():
            w.lift()
            return
        top = tk.Toplevel(win)
        top.title(f"③ 板块 ETF 分时类比 · {len(_SECTOR_ETFS)} 只"
                  "（3 列，双击图关闭）")
        top.geometry("1480x920")
        top.configure(bg=_BG)
        bar = tk.Frame(top, bg=_BG)
        bar.pack(fill=tk.X, padx=6, pady=4)
        tk.Label(bar, text=f"③ 板块 ETF 分时类比 · {len(_SECTOR_ETFS)} 只 · 3 列",
                 bg=_BG, fg=_TITLE, font=("", 12, "bold")).pack(side=tk.LEFT)
        tk.Label(bar, text="灰=类比日　橙=类比均线　红=今日　"
                           "▲买 ▼卖　绿虚线=预测最高点",
                 bg=_BG, fg="#607D8B", font=("", 9)).pack(side=tk.LEFT, padx=10)
        tk.Button(bar, text="✖ 关闭", bg="#455A64", fg="white",
                  relief=tk.FLAT, command=top.destroy).pack(side=tk.RIGHT)
        cv = tk.Canvas(top, bg=_BG, highlightthickness=0)
        vs = ttk.Scrollbar(top, orient=tk.VERTICAL, command=cv.yview)
        cv.configure(yscrollcommand=vs.set)
        vs.pack(side=tk.RIGHT, fill=tk.Y)
        cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        g = tk.Frame(cv, bg=_BG)
        wid = cv.create_window((0, 0), window=g, anchor="nw")
        g.bind("<Configure>",
               lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(wid, width=e.width))
        for i in range(3):
            g.columnconfigure(i, weight=1, uniform="pop")
        for r in range((len(_SECTOR_ETFS) + 2) // 3):
            g.rowconfigure(r, weight=1, uniform="popr")
        _ETFPOP["holders"] = []
        for i, (c, n) in enumerate(_SECTOR_ETFS):
            cell = tk.Frame(g, bg="#FFFFFF", highlightthickness=1,
                            highlightbackground="#E0E0E0")
            cell.grid(row=i // 3, column=i % 3, sticky="nsew",
                      padx=3, pady=3)
            cell.bind("<Double-Button-1>", lambda e: top.destroy())
            tk.Label(cell, text=f"{n}({c})", bg="#FFFFFF", fg="#0D47A1",
                     font=("", 11, "bold"), anchor="w").pack(fill=tk.X, padx=6)
            holder = tk.Frame(cell, bg="#FFFFFF")
            holder.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))
            holder.bind("<Double-Button-1>", lambda e: top.destroy())
            _ETFPOP["holders"].append((n, holder))
            res = etf_results.get(n)
            if res is not None:
                _draw_etf(holder, res, n, figsize=(4.6, 2.4), dpi=96,
                          key=f"pop:{n}")
            else:
                tk.Label(holder, text="正在计算…", bg="#FFFFFF",
                         fg="#90A4AE", font=("", 10)).pack(expand=True)
        _ETFPOP["win"] = top

    for _w in (etf_hdr, etf_canvas, etf_grid):
        _w.bind("<Double-Button-1>", lambda e: _open_etf_popup())
    for _c, _n, _h in etf_cells:
        _h.bind("<Double-Button-1>", lambda e: _open_etf_popup())

    def _apply_font():
        sz = font_state["size"]
        txt.config(font=("PingFang SC", sz))
        stats_txt.config(font=("PingFang SC", sz))
        txt.tag_configure("hi", font=("PingFang SC", sz, "bold"))
        txt.tag_configure("lo", font=("PingFang SC", sz, "bold"))
        stats_txt.tag_configure("hi", font=("PingFang SC", sz, "bold"))
        stats_txt.tag_configure("lo", font=("PingFang SC", sz, "bold"))
        try:
            size_lbl.config(text=str(sz))
        except Exception:
            pass

    def _zoom(d):
        font_state["size"] = max(9, min(26, font_state["size"] + d))
        _apply_font()

    txt.insert("1.0", "点「🔄 刷新」按当前标的加载。\n\n"
                      "② 用今日已走出的 30 分钟走势，匹配该股历史上最像的\n"
                      "交易日，统计全天最高/最低点出现在哪个时段，\n"
                      "用于判断主力惯用的冲高/打压节奏。")
    txt.config(state=tk.DISABLED)
    stats_txt.insert("1.0", "右下将显示：情绪周期、做T成功率、\n"
                            "指数类比高低点与均线买卖点。")
    stats_txt.config(state=tk.DISABLED)

    cv_holder = {"main": None, "idx": None, "sec": None, "lead": None}

    def _set_txt(s):
        txt.config(state=tk.NORMAL)
        txt.delete("1.0", "end")
        txt.insert("1.0", s)
        _tag_colors(txt, s)
        txt.config(state=tk.DISABLED)

    def _set_stats(s):
        stats_txt.config(state=tk.NORMAL)
        stats_txt.delete("1.0", "end")
        stats_txt.insert("1.0", s)
        _tag_colors(stats_txt, s)
        stats_txt.config(state=tk.DISABLED)

    def _tag_colors(widget, s):
        import re as _re
        for i, line in enumerate(s.splitlines(), 1):
            for m in _re.finditer(r"最高[^/／\n]*", line):
                widget.tag_add("hi", f"{i}.{m.start()}", f"{i}.{m.end()}")
            for m in _re.finditer(r"最低[^/／\n]*", line):
                widget.tag_add("lo", f"{i}.{m.start()}", f"{i}.{m.end()}")
            for m in _re.finditer(r"⚠[^\n]*", line):
                widget.tag_add("warn", f"{i}.{m.start()}", f"{i}.{m.end()}")
            for m in _re.finditer(r"[🎯🛒📈🧭🔁][^\n]*", line):
                widget.tag_add("goal", f"{i}.{m.start()}", f"{i}.{m.end()}")

    def _fill_stats(st, idx):
        lines = []
        try:
            from ui.emotion_climate import load_last_metrics
            m = load_last_metrics() or {}
        except Exception:
            m = {}
        sc = m.get("score")
        if sc is not None:
            sc = float(sc)
            cyc = ("冰点" if sc < 25 else "退潮末期/修复初期" if sc < 40 else
                   "分歧" if sc < 55 else "修复/发酵" if sc < 70 else
                   "高潮" if sc < 85 else "过热")
            lines.append(f"🌡 情绪周期：{cyc}（情绪分 {sc:.0f}）")
            lines.append(f"涨 {m.get('up', '—')} / 跌 {m.get('down', '—')}"
                         f" · 广度 {m.get('breadth', '—')}%"
                         f" · 涨停 {m.get('limit_up', '—')}"
                         f"/跌停 {m.get('limit_dn', '—')}")
            lines.append(f"量能 {m.get('vol_label', '—')}"
                         f"（{m.get('vol', '—')}）"
                         f" · 中位涨幅 {m.get('median', '—')}%")
        else:
            lines.append("🌡 情绪周期：暂无数据"
                         "（到「情绪气候」点 📥 读取）")
        lines.append("")
        if st.get("t_success") is not None:
            n_ok = int(round(st["t_success"] * st["t_n"] / 100))
            lines.append(f"🔁 做T成功率：{st['t_success']}%"
                         f"（先低后高 {n_ok}/{st['t_n']} 个类比日）")
            amp = st.get("avg_amp") or 0
            lines.append(f"平均振幅 {amp:.2f}%"
                         + ("（≥2%，适合低吸高抛做T）" if amp >= 2
                            else "（振幅偏小，做T空间有限）"))
        if st.get("signals"):
            lines.append("📈 个股买卖点：" + "、".join(
                f"{s}{a}" for s, a in st["signals"]))
        else:
            lines.append("📈 个股买卖点：暂未穿越类比均线")
        lines.append("")
        if idx:
            if idx.get("pred_close") is not None:
                lines.append(f"🧭 指数预期收盘 {idx['pred_close']:+.2f}%"
                             f"（路径高 {idx['pred_hi']:+.2f}%"
                             f" / 低 {idx['pred_lo']:+.2f}%）")
            if idx.get("hi_top"):
                lines.append("⏰ 指数最高点时段：" + "、".join(
                    f"{s} {p}%" for s, p in idx["hi_top"]))
            if idx.get("lo_top"):
                lines.append("⏰ 指数最低点时段：" + "、".join(
                    f"{s} {p}%" for s, p in idx["lo_top"]))
            if idx.get("signals"):
                lines.append("🛒 指数买卖点：" + "、".join(
                    f"{s}{a}" for s, a in idx["signals"]))
        else:
            lines.append("🧭 指数类比：取数失败")
        _set_stats("\n".join(lines))

    def _draw_any(key, holder, res, title, figsize=(6.4, 2.5)):
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Arial Unicode MS", "Microsoft YaHei",
                "DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            if cv_holder.get(key) is not None:
                cv_holder[key].get_tk_widget().destroy()
            fig = Figure(figsize=figsize, dpi=100, facecolor="#FFFFFF")
            ax = fig.add_subplot(111)
            ax.set_facecolor("#FFFFFF")
            # 与今日计划 ② 图共用同一套画法（灰类比日/橙均线/粉今日/买卖点/高低温）
            draw_analog_ax(ax, res, title=title)
            fig.tight_layout(pad=0.5)
            canvas = FigureCanvasTkAgg(fig, master=holder)
            canvas.draw()
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            cv_holder[key] = canvas
        except Exception:
            traceback.print_exc()

    def _draw_etf(holder, res, name, figsize=(2.6, 1.3), dpi=90,
                  key=None):
        """单只 ETF 分时类比图，与上方指数类比图同一套标注：
        灰=类比日、橙=类比均线、红=今日实际，红▲买 / 绿▼卖（带「买/卖」文字），
        绿虚线=预测最高点（带「预测最高点 HH:MM」文字）；
        图下两行小结：今日低/高时段、相对类比均线买卖点、预测高点、最相似历史日。"""
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Arial Unicode MS", "Microsoft YaHei",
                "DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            key = key or f"etf:{name}"
            old = cv_holder.get(key)
            if old is not None:
                try:
                    old.get_tk_widget().destroy()
                except Exception:
                    pass
            for ch in list(holder.winfo_children()):   # 清占位/旧图/旧小结
                try:
                    ch.destroy()
                except Exception:
                    pass
            big = figsize[0] >= 3.4
            fs_txt = 8.5 if big else 5.5
            fig = Figure(figsize=figsize, dpi=dpi, facecolor="#FFFFFF")
            ax = fig.add_subplot(111)
            ax.set_facecolor("#FFFFFF")
            x = list(range(len(_SLOTS)))
            for a in res.get("analogs") or []:
                ys = [a["vals"].get(s) for s in _SLOTS]
                ax.plot(x, [v if v is not None else float("nan") for v in ys],
                        color="#B0BEC5", lw=0.6, alpha=0.45)
            my = [res.get("mean_path", {}).get(s) for s in _SLOTS]
            ax.plot(x, [v if v is not None else float("nan") for v in my],
                    color="#FB8C00", lw=1.3)
            ty = [res.get("tvals", {}).get(s) for s in _SLOTS]
            ax.plot(x, [v if v is not None else float("nan") for v in ty],
                    color="#D81B60", lw=1.5, marker="o", ms=2)
            # 相对类比均线的买卖点：▲买 / ▼卖 + 文字
            for s, act in (res.get("signals") or []):
                if s not in _SLOTS or s not in (res.get("tvals") or {}):
                    continue
                i = _SLOTS.index(s)
                yv = res["tvals"][s]
                buy = act == "买"
                ax.scatter([i], [yv], marker="^" if buy else "v",
                           s=40 if big else 26,
                           color="#D32F2F" if buy else "#2E7D32",
                           edgecolors="white", linewidths=0.6, zorder=6)
                ax.annotate(act, xy=(i, yv),
                            xytext=(2, 6 if buy else -11),
                            textcoords="offset points",
                            fontsize=fs_txt, fontweight="bold", zorder=7,
                            color="#D32F2F" if buy else "#2E7D32")
            # 预测最高点：绿虚线 + 文字标注
            if res.get("pred_hi_slot") in _SLOTS:
                i = _SLOTS.index(res["pred_hi_slot"])
                ax.axvline(i, color="#43A047", ls="--", lw=0.9, zorder=3)
                ax.annotate(f"预测最高点 {res['pred_hi_slot']}",
                            xy=(i, 1.0), xycoords=("data", "axes fraction"),
                            xytext=(0, -1), textcoords="offset points",
                            ha="center", va="top", fontsize=fs_txt,
                            color="#2E7D32", zorder=8,
                            bbox=dict(boxstyle="round,pad=0.12",
                                      fc="white", ec="none", alpha=0.75))
            ax.axhline(0, color="#90A4AE", lw=0.7)
            ax.set_xticks([0, 2, 5, 7])
            ax.set_xticklabels([_SLOTS[i] for i in (0, 2, 5, 7)], fontsize=6)
            ax.tick_params(labelsize=6, length=0)
            ax.grid(alpha=0.2, ls=":")
            hi = res.get("pred_hi_slot") or "—"
            ax.set_title(f"{name} 匹配{res.get('match', 0)}% · 高点{hi}",
                         fontsize=7.5, loc="left", color="#0D47A1", pad=2)
            fig.tight_layout(pad=0.2)
            canvas = FigureCanvasTkAgg(fig, master=holder)
            canvas.draw()
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            cv_holder[key] = canvas
            # ── 图下文字小结（与图2 右侧说明同一口径）──
            lo = res.get("cur_lo") or (None, None)
            hi_ = res.get("cur_hi") or (None, None)
            sig = res.get("signals") or []
            sig_t = "　".join(f"{a}{s}" for s, a in sig) or "暂无买卖点"
            t1 = (f"今日 低{lo[0]:+.2f}%@{lo[1]}　高{hi_[0]:+.2f}%@{hi_[1]}"
                  f"　{sig_t}" if lo[0] is not None and hi_[0] is not None
                  else sig_t)
            phv = res.get("pred_hi")
            phis = res.get("pred_hi_slot") or "—"
            sim = "—"
            if res.get("analogs"):
                a0 = res["analogs"][0]
                sim = f"{a0.get('date', '—')}(距{a0.get('dist', 0):.2f})"
            t2 = (f"预测高点 {phis}"
                  f"{'' if phv is None else f' {phv:+.2f}%'}　最相似 {sim}")
            tk.Label(holder, text=t1 + "\n" + t2, bg="#FFFFFF", fg="#37474F",
                     font=("", 9 if big else 7), justify="left",
                     anchor="w", wraplength=int(figsize[0] * dpi * 0.92)
                     ).pack(fill=tk.X, padx=3, pady=(0, 2))
        except Exception:
            traceback.print_exc()

    def _load_etfs():
        """后台算全部板块 ETF 的分时类比（与上证/板块类比同一算法）。"""
        etf_lbl.config(text=f"⏳ 正在计算 {len(_SECTOR_ETFS)} 只 ETF 分时类比…")

        def _one(item):
            c, n, holder = item
            try:
                res = stock_intraday_analog(c, top_k=8, kind="etf")
            except Exception:
                return None
            return c, n, holder, res

        def _bg():
            ok = 0
            with ThreadPoolExecutor(max_workers=4) as ex:
                for r in ex.map(_one, etf_cells):
                    if not r:
                        continue
                    ok += 1
                    _c, _n, _h, _res = r

                    def _go(_h=_h, _res=_res, _n=_n):
                        etf_results[_n] = _res
                        _draw_etf(_h, _res, _n)
                        _draw_pop(_n, _res)     # 弹窗已开则同步补大图
                    q.put(_go)
            q.put(lambda: etf_lbl.config(
                text=f"✅ 已加载 {ok}/{len(_SECTOR_ETFS)} 只 ETF 分时类比"
                     f"（双击本区可整块弹窗）"))

        import threading
        threading.Thread(target=_bg, daemon=True).start()

    def _draw_chart(res):
        _draw_any("main", chart_holder, res, "该股 30 分钟类比（红▲买 / 绿▼卖）")

    def _draw_index_chart(res):
        _draw_any("idx", idx_holder, res, "上证分时类比", (4.6, 2.0))

    def _draw_sector(res):
        _draw_any("sec", sec_holder, res, "板块分时类比", (4.6, 4.0))

    def _draw_leader(res):
        _draw_any("lead", lead_holder, res, "板块龙头分时类比", (4.6, 4.0))

    def _sync_bot_row(has_data):
        """板块/龙头有图才显示这一行，没图就收起，避免留一条空白。"""
        panes = [str(w) for w in pw.panes()]
        shown = str(bot_row) in panes
        try:
            if has_data and not shown:
                pw.add(bot_row, minsize=360, before=etf_box)
            elif not has_data and shown:
                pw.forget(bot_row)
        except Exception:
            traceback.print_exc()

    def _fill_sector_desc(res):
        ind = res.get("industry", "")
        lines = [f"板块：{ind}（{len(res.get('members') or [])} 只成分等权）",
                 f"匹配度 {res['match']}% · 今日 "
                 f"{res['cur_hi'][0]:+.2f}%（高 {res['cur_hi'][1]}）"]
        if res.get("pred_close") is not None:
            lines[1] += f" · 预期收盘 {res['pred_close']:+.2f}%"
        if res.get("hi_top"):
            lines.append("最高点时段：" + "、".join(
                f"{s} {p}%" for s, p in res["hi_top"][:2]))
        if res.get("signals"):
            lines.append("买卖点：" + "、".join(
                f"{s}{a}" for s, a in res["signals"]))
        else:
            lines.append("买卖点：暂未穿越类比均线")
        sec_desc.config(text="\n".join(lines))

    def _fill_leader_desc(res):
        ld = res.get("leader") or {}
        lines = [f"龙头：{ld.get('name', '—')}（{ld.get('code', '')}）"
                 f" 今日 {float(ld.get('today') or 0):+.2f}%",
                 f"匹配度 {res['match']}% · 预测高点 "
                 f"{res['pred_hi_slot'] or '—'}"]
        if res.get("hi_top"):
            lines.append("最高点时段：" + "、".join(
                f"{s} {p}%" for s, p in res["hi_top"][:2]))
        if res.get("signals"):
            lines.append("买卖点：" + "、".join(
                f"{s}{a}" for s, a in res["signals"]))
        else:
            lines.append("买卖点：暂未穿越类比均线")
        lead_desc.config(text="\n".join(lines))

    def _fill_f1(res):
        tv1.delete(*tv1.get_children())
        tv1.tag_configure("up", foreground="#C62828")
        tv1.tag_configure("dn", foreground="#2E7D32")
        for r in res.get("rows") or []:
            sp = r.get("stock")
            tag = "up" if (sp is not None and sp > 0) else (
                "dn" if (sp is not None and sp < 0) else "")
            tv1.insert("", tk.END, tags=(tag,) if tag else (), values=(
                r["date"],
                "—" if r.get("idx") is None else f"{r['idx']:+.2f}%",
                "—" if sp is None else f"{sp:+.2f}%"))
        s = res.get("summary") or {}
        if not s:
            lbl_f1.config(text=res.get("error") or "无可用类比日",
                          font=("PingFang SC", 13), fg="#607D8B")
            return
        # 情绪着色：上涨概率与中位涨幅共同决定
        if s["up"] >= 60 and s["median"] > 0:
            fg, mood = "#C62828", "偏多"
        elif s["up"] <= 40 and s["median"] < 0:
            fg, mood = "#2E7D32", "偏空"
        else:
            fg, mood = "#EF6C00", "分歧"
        lbl_f1.config(
            font=("PingFang SC", 13, "bold"), fg=fg, wraplength=1100,
            text=(f"类比情绪 {mood} ｜ 类比日 {s['n']} 个 · "
                  f"该股上涨概率 {s['up']:.0f}% · "
                  f"中位 {s['median']:+.2f}% · 均值 {s['mean']:+.2f}% · "
                  f"区间 {s['q25']:+.2f}% ~ {s['q75']:+.2f}% "
                  f"（最低 {s['min']:+.2f}% / 最高 {s['max']:+.2f}%）"))

    def _fill_f2(res):
        is_today = res.get("is_today", True)
        head = (f"📅 数据日 {res['today']}"
                + ("（今日）" if is_today else "（非今日 · 上一交易日）")
                + f" 分时类比（30 分钟，{res['n']} 个历史日，"
                  f"匹配度 {res['match']}%）")
        lines = [head]
        if not is_today:
            lines.append(f"⚠️ 今日（{res.get('real_today')}）30 分钟数据尚未生成"
                         f"（当日首根 10:00 才出），红线暂为上一交易日走势")
        _lv = res.get("live") or {}
        if _lv.get("pct") is not None:
            lines.append(f"⚡ 今日实时 {_lv['pct']:+.2f}%（{_lv.get('time', '')} · "
                         f"5 分钟线口径，10:00 后并入 30 分钟图）")
        _done_txt = '、'.join(res['done'])
        if res.get("ongoing"):
            _done_txt += f"（{'、'.join(res['ongoing'])} 进行中）"
        lines += [
                 f"已完成时段：{_done_txt}",
                 f"今日当前：最高 {res['cur_hi'][0]:+.2f}%（{res['cur_hi'][1]}）"
                 f" / 最低 {res['cur_lo'][0]:+.2f}%（{res['cur_lo'][1]}）",
                 ""]
        if res.get("pred_close") is not None:
            lines.append(f"🎯 全天预期收盘 {res['pred_close']:+.2f}%"
                         f"（路径最高 {res['pred_hi']:+.2f}% / "
                         f"最低 {res['pred_lo']:+.2f}%）")
        if res.get("hi_top"):
            lines.append("⏰ 全天最高点时段：" + "、".join(
                f"{s} {p}%" for s, p in res["hi_top"]))
        if res.get("lo_top"):
            lines.append("⏰ 全天最低点时段：" + "、".join(
                f"{s} {p}%" for s, p in res["lo_top"]))
        if res.get("pred_hi_slot"):
            lines.append(f"🎯 按类比路径，高点预计在 {res['pred_hi_slot']}")
        if res.get("signals"):
            lines.append("📈 相对类比均线买卖点：" + "、".join(
                f"{s}{a}" for s, a in res["signals"]))
        else:
            lines.append("📈 暂未出现穿越类比均线的买卖点")
        # 高点是否已现
        if res.get("hi_cnt"):
            top = max(res["hi_cnt"], key=lambda s: res["hi_cnt"][s])
            passed = [s for s in res["done"] if s not in res["future"]]
            if top in passed:
                lines.append("⚠ 该股历史高点多出现在已走完的时段，"
                             "今日继续冲高空间有限，注意回落")
            else:
                lines.append(f"✅ 历史高点多在 {top} 出现，今日该时段还没到")
        lines.append("")
        lines.append("最相似的历史交易日：")
        for a in res["analogs"][:5]:
            lines.append(f"· {a['date']} 距离 {a['dist']:.2f}，"
                         f"高点 {a['hi_slot'] or '—'}，"
                         f"收盘 {a['vals'].get('15:00', float('nan')):+.2f}%")
        _set_txt("\n".join(lines))

    def _run():
        if state["busy"]:
            return
        try:
            name, code, kind, _ = get_target()
        except Exception as e:
            lbl_status.config(text=f"标的解析失败：{e}")
            return
        if not code:
            lbl_status.config(text="请先在上方选择标的")
            return
        if kind not in ("stock", "etf", None, "index"):
            lbl_status.config(text="该标的不是个股/ETF/指数，请重新选择")
            return
        is_index = (kind == "index")
        try:
            tv1.heading("stock",
                        text="该指数当日%" if is_index else "该股当日%")
        except Exception:
            pass
        state.update(code=code, name=name, busy=True, loaded=code)
        lbl_code.config(text=f"标的：{name}（{code}）")
        lbl_status.config(text="正在取数计算…")
        btn.config(state=tk.DISABLED)
        tv1.delete(*tv1.get_children())
        lbl_f1.config(text="正在按指数形态类比…")

        def work():
            out = {"f1": None, "f2": None, "f3": None, "f4": None,
                   "e1": "", "e2": "", "e3": "", "e4": ""}
            is_stock = kind in ("stock", None)
            if is_index:
                # 指数模式：① 上证类比日 → 该指数涨跌（替代「该股」列）
                try:
                    out["f1"] = index_analog_index(code)
                except Exception as e:
                    out["e1"] = str(e)
                try:
                    out["f2"] = stock_intraday_analog(code, kind="index")
                except Exception as e:
                    out["e2"] = str(e)
                try:
                    out["f3"] = index_intraday_analog()
                except Exception as e:
                    out["e3"] = str(e)
                out["e4"] = "指数模式不做板块/龙头类比"
                q.put(lambda: done(out))
                return
            if is_stock:
                try:
                    out["f1"] = index_analog_stock(code)
                except Exception as e:
                    out["e1"] = str(e)
            else:
                out["e1"] = "ETF 暂不做指数形态类比"
            try:
                out["f2"] = stock_intraday_analog(
                    code, kind=("stock" if is_stock else "etf"))
            except Exception as e:
                out["e2"] = str(e)
            try:
                out["f3"] = index_intraday_analog()
            except Exception as e:
                out["e3"] = str(e)
            if is_stock:
                try:
                    out["f4"] = sector_bundle(code)
                except Exception as e:
                    out["e4"] = str(e)
            else:
                out["e4"] = "ETF 不做板块/龙头类比"
            q.put(lambda: done(out))

        def done(out):
            state["busy"] = False
            btn.config(state=tk.NORMAL)
            msg = []
            if out["f1"]:
                _fill_f1(out["f1"])
            else:
                lbl_f1.config(text=f"① {out['e1'] or '取数失败'}")
                msg.append("①失败")
            if out["f2"]:
                _fill_f2(out["f2"])
                _draw_chart(out["f2"])
            else:
                _set_txt(f"② 取数失败：{out['e2']}")
                msg.append("②失败")
            if out["f3"]:
                _draw_index_chart(out["f3"])
            else:
                msg.append("指数失败")
            if out["f4"]:
                sec = out["f4"].get("sector")
                ld = out["f4"].get("leader")
                if sec:
                    _draw_sector(sec)
                    _fill_sector_desc(sec)
                if ld:
                    _draw_leader(ld)
                    _fill_leader_desc(ld)
                else:
                    lead_desc.config(text="板块龙头：暂无可用类比")
            else:
                sec_desc.config(text=f"板块类比：{out['e4'] or '不可用'}")
                lead_desc.config(text="板块龙头：不可用")
                if "指数模式" not in str(out["e4"]):
                    msg.append("板块失败")
            _sync_bot_row(bool(out["f4"] and (out["f4"].get("sector")
                                             or out["f4"].get("leader"))))
            _fill_stats(out["f2"] or {}, out["f3"])
            _load_etfs()            # 底部 14 只板块 ETF 当日分时（3 列）
            import time as _t
            _f2 = out["f2"] or {}
            _date_txt = ""
            if _f2:
                _date_txt = (f" · 数据日 {_f2.get('data_date', '')}"
                             + ("（今日）" if _f2.get("is_today") else "（非今日）"))
            lbl_status.config(text="更新完成"
                              + _date_txt
                              + f" · {_t.strftime('%H:%M:%S')}"
                              + ("（" + "/".join(msg) + "）" if msg else ""))

        import threading
        threading.Thread(target=work, daemon=True).start()

    btn.config(command=_run)
    # ⏰ 每 3 分钟自动刷新（仅本 Tab 可见时；正在计算则跳过）
    _auto_id = [None]

    def _schedule_auto():
        try:
            if _auto_id[0]:
                win.after_cancel(_auto_id[0])
        except Exception:
            pass
        try:
            if win.winfo_exists():
                _auto_id[0] = win.after(_AUTO_REFRESH_MS, _auto_tick)
        except Exception:
            pass

    def _auto_tick():
        _auto_id[0] = None
        try:
            if not parent.winfo_exists():
                return
            if parent.winfo_ismapped() and not state["busy"]:
                print("[个股涨跌] ⏰ 3分钟自动刷新…", flush=True)
                _run()
        except Exception:
            pass
        _schedule_auto()

    _schedule_auto()
    # 切到本 Tab 且标的变更时自动刷新
    try:
        nb = parent.nametowidget(parent.winfo_parent())
        nb.bind("<<NotebookTabChanged>>",
                lambda e: (_run() if (nb.select() == str(parent)
                                      and state["loaded"] != _peek()[1])
                           else None), add="+")
    except Exception:
        pass

    def _peek():
        try:
            n, c, k, _ = get_target()
            return n, c
        except Exception:
            return "", ""

    def _initial():
        _run()

    # 供外部（Tab 切换）触发立即刷新
    try:
        parent._sa_refresh = _run
    except Exception:
        pass

    win.after(400, _initial)
    return parent
