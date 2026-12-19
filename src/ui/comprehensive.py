"""🧠 综合判断 — 妖股 × 主线 × 板块 × 资金 合力研判

把「涨停池 + 龙虎榜席位 + 主力资金 + 板块扩散 + 大盘环境」合成一张判断：
· 谁是龙头 / 中军 / 跟风，以及理由
· 板块强度排序与主力资金进攻路线
· 单兵涨停还是板块合力
· 市场—主线—妖股四象限：市场差抱团妖股，还是市场好主线出妖股
· 结合游资打板思路给出仓位与操作纪律

入口：妖股 / 主线弹窗顶部「🧠 综合判断」（扫描完成后可点）。
"""
from __future__ import annotations

import json
import os
import queue
import threading
import traceback
from datetime import datetime, timedelta

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

_BG = "#0f1620"
_BAR = "#1a2332"
_FG = "#e6edf3"
_STORE = os.path.join(os.path.expanduser("~"),
                      ".stockyidong_comprehensive.json")


def save_result(res, mode="yaogu"):
    """保存最近一次综合判断结果，供下次打开秒出。"""
    try:
        with open(_STORE, "w", encoding="utf-8") as f:
            json.dump({"ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                       "mode": mode, "res": res}, f, ensure_ascii=False)
    except Exception:
        pass


def load_result(mode=None):
    try:
        with open(_STORE, encoding="utf-8") as f:
            d = json.load(f)
        if mode and d.get("mode") and d.get("mode") != mode:
            return None
        return d if d.get("res") else None
    except Exception:
        return None

_TAGS = {
    "h1": {"font": ("PingFang SC", 16, "bold"), "foreground": "#4fc3f7"},
    "h2": {"font": ("PingFang SC", 14, "bold"), "foreground": "#ffd54f"},
    "big": {"font": ("PingFang SC", 17, "bold"), "foreground": "#ffffff"},
    "red": {"font": ("PingFang SC", 12, "bold"), "foreground": "#ff5252"},
    "green": {"font": ("PingFang SC", 12, "bold"), "foreground": "#69f0ae"},
    "orange": {"font": ("PingFang SC", 12, "bold"), "foreground": "#ffab40"},
    "blue": {"font": ("PingFang SC", 12), "foreground": "#82b1ff"},
    "gray": {"font": ("PingFang SC", 11), "foreground": "#90a4ae"},
    "body": {"font": ("PingFang SC", 12), "foreground": _FG},
    "warn": {"font": ("PingFang SC", 12, "bold"), "foreground": "#ff8a65"},
}


def _num(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


def _fmt_seal(t):
    """093015 → 09:30:15"""
    s = str(t or "").strip()
    if len(s) < 4 or not s.isdigit():
        return "—"
    s = s.zfill(6)
    return f"{s[:2]}:{s[2:4]}"


def _seal_minutes(t):
    """首封时间 → 距 9:30 的分钟（越小越强）；无效返回 999"""
    s = str(t or "").strip().zfill(6)
    if len(s) < 4 or not s.isdigit():
        return 999
    h, m = int(s[:2]), int(s[2:4])
    if h < 9 or h > 15:
        return 999
    return max(0, (h - 9) * 60 + m - 30)


# ═════════════════════ 数据获取 ═════════════════════
def _load_pool(days=8):
    """涨停池（取最近一个有数据的交易日）"""
    import akshare as ak
    today = datetime.now()
    for i in range(days):
        d = (today - timedelta(days=i)).strftime("%Y%m%d")
        try:
            df = ak.stock_zt_pool_em(date=d)
            if df is not None and len(df):
                return df, d
        except Exception:
            continue
    return None, ""


def _load_sectors():
    import akshare as ak
    try:
        return ak.stock_board_industry_name_em()
    except Exception:
        return None


def _load_funds():
    import akshare as ak
    try:
        return ak.stock_individual_fund_flow_rank(indicator="今日")
    except Exception:
        return None


def _load_lhb(code, date):
    """龙虎榜买入席位：返回 (机构数, 游资/营业部数, 净买亿)"""
    import akshare as ak
    try:
        df = ak.stock_lhb_stock_detail_em(symbol=str(code), date=date,
                                          flag="买入")
        if df is None or not len(df):
            return 0, 0, 0.0
        col = next((c for c in df.columns if "营业部" in str(c)), None)
        inst = seat = 0
        for _, r in df.iterrows():
            nm = str(r.get(col, "")) if col else ""
            if "机构专用" in nm:
                inst += 1
            elif nm:
                seat += 1
        return inst, seat, 0.0
    except Exception:
        return 0, 0, 0.0


def _market_ctx():
    """上证涨跌幅 + 全市场上涨占比"""
    idx = None
    try:
        import akshare as ak
        df = ak.stock_zh_index_spot_em()
        for _, r in df.iterrows():
            if "上证指数" in str(r.get("名称", "")):
                idx = _num(r.get("涨跌幅"))
                break
    except Exception:
        try:
            import akshare as ak
            df = ak.stock_zh_index_spot_sina()
            for _, r in df.iterrows():
                if "上证指数" in str(r.get("名称", "")):
                    idx = _num(r.get("涨跌幅"))
                    break
        except Exception:
            idx = None
    up_ratio = None
    try:
        from ui.spot_all import spot_all
        sp = spot_all()
        pc = next((c for c in sp.columns if c in ("pct", "涨跌幅")), None)
        if pc:
            vals = [_num(x) for x in sp[pc].tolist()]
            vals = [v for v in vals if v != 0]
            if vals:
                up_ratio = sum(1 for v in vals if v > 0) / len(vals)
    except Exception:
        pass
    return idx, up_ratio


# ═════════════════════ 核心计算 ═════════════════════
def _build(rows, pool, sectors, funds, lhb_map, idx_pct, up_ratio):
    rows = rows or []
    pool_map = {}
    if pool is not None and len(pool):
        for _, r in pool.iterrows():
            code = str(r.get("代码", "")).zfill(6)
            pool_map[code] = {
                "name": str(r.get("名称", "")),
                "boards": int(_num(r.get("连板数"), 1)),
                "first": _fmt_seal(r.get("首次封板时间")),
                "first_min": _seal_minutes(r.get("首次封板时间")),
                "seal": _num(r.get("封板资金")),
                "turn": _num(r.get("换手率")),
                "mcap": _num(r.get("流通市值")),
                "amount": _num(r.get("成交额")),
                "industry": str(r.get("所属行业", "")) or "其他",
                "pct": _num(r.get("涨跌幅")),
            }
    fund_map = {}
    if funds is not None and len(funds):
        for _, r in funds.iterrows():
            fund_map[str(r.get("代码", "")).zfill(6)] = _num(
                r.get("今日主力净流入-净额"))
    sec_rows = {}
    if sectors is not None and len(sectors):
        for _, r in sectors.iterrows():
            sec_rows[str(r.get("板块名称", ""))] = {
                "pct": _num(r.get("涨跌幅")),
                "up": _num(r.get("上涨家数")),
                "down": _num(r.get("下跌家数")),
                "lead": str(r.get("领涨股票", "")),
            }

    stocks = {}
    for r in rows:
        code = str(r.get("code", "")).zfill(6)
        if not code or code == "000000":
            continue
        f = r.get("facts") or {}
        stocks[code] = {
            "code": code, "name": r.get("name", ""),
            "boards": int(_num(r.get("boards", f.get("boards")), 0)),
            "limit5": int(_num(r.get("limit5", f.get("limit5")), 0)),
            "pct": _num(r.get("pct", f.get("pct"))),
            "turn": _num(r.get("turn", f.get("turn"))),
            "vr": _num(r.get("vr", f.get("vol_ratio"))),
            "mcap": _num(r.get("cap"), 0) * 1e8,
            "industry": str(r.get("industry", "")) or "其他",
            "total": _num(r.get("total", r.get("score"))),
            "first": "—", "first_min": 999, "seal": 0.0,
            "inflow": fund_map.get(code, 0.0),
            "inst": 0, "seats": 0, "in_pool": code in pool_map,
        }
    for code, p in pool_map.items():
        s = stocks.get(code)
        if not s:
            s = {"code": code, "name": p["name"], "boards": p["boards"],
                 "limit5": p["boards"], "pct": p["pct"], "turn": p["turn"],
                 "vr": 0.0, "mcap": p["mcap"],
                 "industry": p["industry"] or "其他", "total": 0.0,
                 "inflow": fund_map.get(code, 0.0), "inst": 0, "seats": 0,
                 "in_pool": True}
            stocks[code] = s
            # 涨停池里未进入扫描结果的票，也纳入板块统计
        s["in_pool"] = True
        s["first"] = p["first"]
        s["first_min"] = p["first_min"]
        s["seal"] = p["seal"]
        s["boards"] = max(s["boards"], p["boards"])
        if not s.get("mcap"):
            s["mcap"] = p["mcap"]
        if p["industry"] and p["industry"] != "其他":
            s["industry"] = p["industry"]
    for code, (inst, seats) in (lhb_map or {}).items():
        if code in stocks:
            stocks[code]["inst"] = inst
            stocks[code]["seats"] = seats

    # 板块聚合
    secs = {}
    for s in stocks.values():
        k = s["industry"] or "其他"
        d = secs.setdefault(k, {"name": k, "n": 0, "maxb": 0,
                                "seal": 0.0, "inflow": 0.0,
                                "first": 999, "stocks": []})
        d["n"] += 1
        d["maxb"] = max(d["maxb"], s["boards"])
        d["seal"] += s["seal"]
        d["inflow"] += s["inflow"]
        d["first"] = min(d["first"], s["first_min"])
        d["stocks"].append(s)
    for k, d in secs.items():
        meta = sec_rows.get(k) or {}
        d["pct"] = meta.get("pct", 0.0)
        d["up"] = meta.get("up", 0.0)
        d["down"] = meta.get("down", 0.0)
        d["lead"] = meta.get("lead", "")
        tot = d["up"] + d["down"]
        d["up_ratio"] = (d["up"] / tot) if tot else 0.5
        d["score"] = min(100.0, round(
            d["n"] * 22 + d["maxb"] * 9 + max(0, d["pct"]) * 2.5
            + max(0, d["inflow"] / 1e8) * 1.2 + d["up_ratio"] * 8, 1))
        # 板块内部排序：板数 + 封单/市值 + 首封时间 + 资金 + 席位
        for s in d["stocks"]:
            seal_r = (s["seal"] / s["mcap"] * 100) if s["mcap"] > 0 else 0.0
            s["seal_ratio"] = seal_r
            s["st_score"] = round(
                s["boards"] * 30
                + min(35.0, seal_r * 18)
                + max(0.0, 40 - s["first_min"] * 0.35)
                + max(0.0, s["inflow"] / 1e8) * 5
                + s["inst"] * 4 + s["seats"] * 2, 1)
        d["stocks"].sort(key=lambda x: x["st_score"], reverse=True)
        d["leader"] = d["stocks"][0]["name"] if d["stocks"] else ""
    sec_sorted = sorted(secs.values(), key=lambda x: x["score"], reverse=True)

    # 角色：龙头 / 中军 / 跟风
    for d in sec_sorted:
        ss = d["stocks"]
        if not ss:
            continue
        d["role"] = {}
        d["role"]["龙头"] = ss[0]
        rest = ss[1:]
        mid = max(rest, key=lambda x: x["mcap"], default=None) if rest else None
        if mid is not None:
            d["role"]["中军"] = mid
        d["role"]["跟风"] = [x for x in rest if x is not mid]

    # 合力评分
    for s in stocks.values():
        d = secs.get(s["industry"]) or {"n": 0}
        force = (min(30.0, d.get("n", 0) * 6)
                 + (25.0 if s["seal_ratio"] >= 1.2 else
                    12.0 if s["seal_ratio"] >= 0.5 else 0.0)
                 + (20.0 if s["inflow"] > 3e7 else
                    10.0 if s["inflow"] > 0 else 0.0)
                 + min(25.0, (s["inst"] + s["seats"]) * 5))
        s["force"] = round(force, 1)
        s["force_kind"] = ("✅ 合力" if force >= 65 else
                           "🟡 半合力" if force >= 40 else "⚠ 单兵")

    n_pool = len(pool_map)
    maxb = max([s["boards"] for s in stocks.values()], default=0)
    n2 = sum(1 for s in stocks.values() if s["boards"] >= 2)
    top_sec = sec_sorted[0] if sec_sorted else None
    main_strong = bool(top_sec and top_sec["n"] >= 4
                       and sum(1 for d in sec_sorted[:3] if d["n"] >= 3) >= 2)
    mkt_strong = ((idx_pct is not None and idx_pct > 0.3
                   and (up_ratio or 0) >= 0.55)
                  or (up_ratio or 0) >= 0.62)
    yao_strong = maxb >= 3 or n2 >= 4
    return {"stocks": stocks, "secs": sec_sorted, "pool_n": n_pool,
            "maxb": maxb, "n2": n2, "top_sec": top_sec,
            "main_strong": main_strong, "mkt_strong": mkt_strong,
            "yao_strong": yao_strong, "idx": idx_pct, "up_ratio": up_ratio,
            "pool_date": ""}


def _quadrant(r):
    m, z, y = r["mkt_strong"], r["main_strong"], r["yao_strong"]
    if y and m and z:
        return ("🔥 强势共振", "市场好 + 主线强 + 妖股强",
                "主线中军与龙头同步进攻，可上仓位；优先主线内 2~3 板龙头，"
                "回踩不破 5 日线持有", "7~8 成")
    if y and (not m) and (not z):
        return ("🌪 弱势抱团", "市场差 + 主线缺位 + 妖股强",
                "资金无处可去，只能抱团高标；只做最高板与卡位龙，"
                "快进快出，断板即走", "3~4 成")
    if y and z and not m:
        return ("🧲 结构主线", "市场偏弱 + 主线集中 + 妖股强",
                "聚焦主线龙头，弱市中只买最强分支，避免扩散到跟风", "4~5 成")
    if y and m and not z:
        return ("🌀 普涨轮动", "市场好 + 无主线 + 妖股强",
                "普涨但无主线，轮动快；低吸首板与回踩，不追高位跟风", "5~6 成")
    if not y:
        return ("🧊 妖股退潮", "妖股弱（高度低/连板少）",
                "赚钱效应集中在低位，减少打板，等待新周期启动", "1~3 成")
    return ("⚖ 观察", "信号不完整", "等待涨停池与板块数据齐全再决策", "3 成以内")


# ═════════════════════ 渲染 ═════════════════════
def _render(txt, r, mode):
    txt.config(state=tk.NORMAL)
    txt.delete("1.0", "end")

    def w(s, tag="body"):
        txt.insert("end", s, tag)

    quad, cond, act, pos = _quadrant(r)
    w(f"🧠 综合判断 · {datetime.now():%Y-%m-%d %H:%M}\n", "h1")
    w(f"模式：{'妖股' if mode == 'yaogu' else '主线'}｜"
      f"涨停池 {r['pool_n']} 只｜最高 {r['maxb']} 板｜"
      f"2板以上 {r['n2']} 只\n", "gray")
    w(f"\n{quad}\n", "big")
    w(f"环境：{cond}\n", "orange")
    w(f"策略：{act}\n", "body")
    w(f"建议仓位：{pos}\n", "red")
    idx = r["idx"]
    ur = r["up_ratio"]
    w(f"上证 {('—' if idx is None else f'{idx:+.2f}%')}｜"
      f"上涨占比 {('—' if ur is None else f'{ur * 100:.0f}%')}｜"
      f"涨停 {r['pool_n']} 只\n", "gray")

    # 二、角色
    w("\n━━ 二、龙头 / 中军 / 跟风 ━━\n", "h2")
    shown = 0
    for d in r["secs"][:6]:
        role = d.get("role") or {}
        lead = role.get("龙头")
        if not lead:
            continue
        shown += 1
        w(f"\n【{d['name']}】板块强度 {d['score']}｜涨停 {d['n']} 只｜"
          f"最高 {d['maxb']} 板｜板块涨幅 {d['pct']:+.2f}%\n", "h2")

        def one(s, tag_name):
            why = (f"{s['boards']}板 · 首封 {s['first']} · "
                   f"封单/流通 {s['seal_ratio']:.2f}% · "
                   f"量比 {s['vr']:.2f} · 换手 {s['turn']:.1f}% · "
                   f"主力 {s['inflow'] / 1e8:+.2f}亿 · "
                   f"机构{s['inst']}/游资{s['seats']} · {s['force_kind']}")
            w(f"  {tag_name} {s['name']}({s['code']})：{why}\n",
              "red" if tag_name == "龙头" else
              "orange" if tag_name == "中军" else "body")
            reason = []
            if s["boards"] >= 2 and s["first_min"] <= 60:
                reason.append("连板且早盘封板，卡位靠前")
            if s["seal_ratio"] >= 1.2:
                reason.append("封单厚，承接强")
            if s["inflow"] > 0:
                reason.append("主力净流入")
            if s["inst"] + s["seats"] >= 2:
                reason.append(f"席位合力（机构{s['inst']}/游资{s['seats']}）")
            if tag_name == "中军":
                reason.append("市值大，稳定板块军心")
            if tag_name == "跟风":
                reason.append("跟随补涨，强度弱于龙头")
            w(f"      理由：{'；'.join(reason) or '强度一般，观察为主'}\n",
              "gray")

        one(lead, "龙头")
        if role.get("中军"):
            one(role["中军"], "中军")
        for s in (role.get("跟风") or [])[:3]:
            one(s, "跟风")
    if not shown:
        w("（暂无可归类的板块；多为未涨停或涨停池未覆盖的观察票）\n", "warn")

    # 三、板块强度排序
    w("\n━━ 三、板块强度排序（相对）━━\n", "h2")
    for i, d in enumerate(r["secs"][:8], 1):
        flag = "👑 主线" if i <= 2 and d["n"] >= 3 else ""
        w(f"  {i}. {d['name']}  强度 {d['score']:>5}｜涨停 {d['n']:>2} 只｜"
          f"最高 {d['maxb']} 板｜涨幅 {d['pct']:+.2f}%｜"
          f"上涨 {int(d['up'])}/{int(d['up'] + d['down'])}｜"
          f"领涨 {d['lead'] or '—'} {flag}\n",
          "red" if i == 1 else "body")

    # 四、进攻路线
    w("\n━━ 四、主力资金进攻路线 ━━\n", "h2")
    if r["secs"]:
        path = " → ".join(f"{d['name']}({d['n']}板)" for d in r["secs"][:4])
        w(f"  先 {path}\n", "blue")
        s0 = r["secs"][0]
        w(f"  核心战场：{s0['name']}，涨停 {s0['n']} 只、"
          f"板块资金 {s0['inflow'] / 1e8:+.2f} 亿；\n"
          f"  次战场：{'、'.join(d['name'] for d in r['secs'][1:3]) or '暂无'}；\n", "body")
        if s0["inflow"] < 0:
            w("  ⚠ 最强板块资金为净流出，更多是情绪抱团而非增量资金，"
              "追高需减半仓位\n", "warn")
    else:
        w("  暂无法排序板块（涨停池/板块数据缺失）\n", "warn")

    # 五、合力/单兵
    w("\n━━ 五、合力涨停 or 单兵突进 ━━\n", "h2")
    hs = sorted([s for s in r["stocks"].values() if s["in_pool"]],
                key=lambda x: x["force"], reverse=True)
    for s in hs[:8]:
        w(f"  {s['force_kind']} {s['name']}({s['code']}) "
          f"合力分 {s['force']}｜{s['industry']}｜"
          f"{s['boards']}板｜封单比 {s['seal_ratio']:.2f}%｜"
          f"机构{s['inst']}/游资{s['seats']}｜主力 {s['inflow'] / 1e8:+.2f}亿\n",
          "green" if "合力" in s["force_kind"] and "半" not in s["force_kind"]
          else "body")
    if not hs:
        w("  无涨停池数据，无法判断合力\n", "warn")

    # 六、与主线联动
    w("\n━━ 六、与主线弹窗联动 ━━\n", "h2")
    top_names = [d["name"] for d in r["secs"][:3]]
    inside = sum(1 for s in r["stocks"].values()
                 if s["in_pool"] and s["industry"] in top_names)
    total = sum(1 for s in r["stocks"].values() if s["in_pool"])
    if total:
        ratio = inside / total
        if ratio >= 0.6:
            w(f"  ✅ 主线出妖股：{inside}/{total} 只涨停落在板块强度前三，"
              f"主线与妖股共振，优先做主线内龙头\n", "green")
        elif ratio >= 0.3:
            w(f"  🟡 主线与妖股部分重合：{inside}/{total} 只在主线内，"
              f"其余为支线扩散，控制跟风仓位\n", "orange")
        else:
            w(f"  ⚠ 妖股在主线之外：仅 {inside}/{total} 只在主线板块，"
              f"属于弱势抱团或支线杂毛，只做最强一只\n", "warn")
    w(f"  参考主线：{'、'.join(top_names) or '—'}"
      f"（板块强度由涨停数、最高板、涨幅、资金、上涨占比合成）\n", "gray")

    # 七、纪律
    w("\n━━ 七、操作纪律 ━━\n", "h2")
    w("  · 只做龙头与中军，跟风不接力；龙头断板当日减半，次日不反包即清\n", "body")
    w("  · 首封时间晚于 14:00、封单比 <0.5%、板块涨停 <3 只的，视为单兵，不重仓\n", "body")
    w("  · 大盘破位（上证跌破 20 日线且上涨占比 <40%）时，妖股仓位减半\n", "body")
    w("  · 机构与游资同向买入为合力；机构买、游资卖或反之，按分歧处理\n", "body")

    w("\n━━ 八、数据说明 ━━\n", "h2")
    w(f"  涨停池：{'✅ ' + str(r.get('pool_date', '')) if r['pool_n'] else '⚠ 未取到（使用扫描数据）'}｜"
      f"龙虎榜：{'✅' if any(s['inst'] + s['seats'] for s in r['stocks'].values()) else '⚠ 无席位'}｜"
      f"资金流：{'✅' if any(s['inflow'] for s in r['stocks'].values()) else '⚠ 无'}\n", "gray")
    w("  本页为规则化研判，不构成投资建议；涨停池/龙虎榜以交易所披露为准。\n", "gray")
    txt.config(state=tk.DISABLED)


def show_comprehensive(parent, rows, mode="yaogu", items=None,
                       embedded=False, container=None):
    """展示综合判断；embedded=True 时直接嵌入 container（作为 Tab 使用）。

    打开先用上次保存的结果秒出，点「🔄 重新计算」再联网汇总最新数据。
    """
    if embedded and container is not None:
        win = container
        try:
            win.configure(bg=_BG)
        except Exception:
            pass
    else:
        win = tk.Toplevel(parent)
        win.title("🧠 综合判断 — 妖股 × 主线 × 板块 × 资金 合力研判")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1280x860")
        win.configure(bg=_BG)

    bar = tk.Frame(win, bg=_BAR)
    bar.pack(fill=tk.X)
    tk.Label(bar, text="🧠 综合判断", bg=_BAR, fg="#ffd54f",
             font=("", 16, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
    st = tk.StringVar(value="正在加载上次结果…")
    tk.Label(bar, textvariable=st, bg=_BAR, fg="#90a4ae",
             font=("", 11)).pack(side=tk.LEFT, padx=8)
    tk.Button(bar, text="🔄 重新计算", bg="#6A1B9A", fg="white",
              font=("", 11, "bold"), relief=tk.FLAT,
              command=lambda: _run()).pack(side=tk.RIGHT, padx=6)
    if not embedded:
        tk.Button(bar, text="关闭", command=win.destroy).pack(
            side=tk.RIGHT, padx=6)

    body = tk.Frame(win, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
    pw = tk.PanedWindow(body, orient=tk.HORIZONTAL, sashwidth=6,
                        bg="#1a2332", bd=0)
    pw.pack(fill=tk.BOTH, expand=True)
    left = tk.Frame(pw, bg=_BG)
    pw.add(left, minsize=480, stretch="always")
    txt = scrolledtext.ScrolledText(left, wrap=tk.WORD, bd=0,
                                    font=("PingFang SC", 12),
                                    bg=_BG, fg=_FG, padx=10, pady=8)
    txt.pack(fill=tk.BOTH, expand=True)

    right = tk.Frame(pw, bg="#0b1220", width=640)
    pw.add(right, minsize=420, stretch="never")
    rbar = tk.Frame(right, bg=_BAR)
    rbar.pack(fill=tk.X)
    tk.Label(rbar, text="🗺 图形视图", bg=_BAR, fg="#4fc3f7",
             font=("", 12, "bold")).pack(side=tk.LEFT, padx=(8, 4), pady=4)
    kind_var = tk.StringVar(value="🧠 思维导图")
    cb = ttk.Combobox(rbar, textvariable=kind_var, state="readonly",
                      width=12, values=["🧠 思维导图", "📊 板块强度图"])
    cb.pack(side=tk.LEFT, padx=4)
    tk.Button(rbar, text="💾 图片", bg="#00695C", fg="white",
              font=("", 9, "bold"), relief=tk.FLAT,
              command=lambda: _export_png()).pack(side=tk.RIGHT, padx=3)
    tk.Button(rbar, text="📄 文本", bg="#455A64", fg="white",
              font=("", 9, "bold"), relief=tk.FLAT,
              command=lambda: _save_text()).pack(side=tk.RIGHT, padx=3)
    rbody = tk.Frame(right, bg="#0b1220")
    rbody.pack(fill=tk.BOTH, expand=True)
    cvs = tk.Canvas(rbody, bg="#0b1220", highlightthickness=0)
    vsb = ttk.Scrollbar(rbody, orient="vertical", command=cvs.yview)
    hsb = ttk.Scrollbar(rbody, orient="horizontal", command=cvs.xview)
    cvs.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)
    hsb.pack(side=tk.BOTTOM, fill=tk.X)
    cvs.pack(fill=tk.BOTH, expand=True)
    cvs.create_text(20, 20, anchor="nw", fill="#90a4ae",
                    font=("PingFang SC", 12),
                    text="数据汇总完成后，这里显示思维导图 / 板块强度图")

    state = {"res": None}

    def _node_tree(r):
        quad, _cond, _act, pos = _quadrant(r)
        idx, ur = r["idx"], r["up_ratio"]
        kids = [
            ("🌡 市场环境", [
                (f"上证 {('—' if idx is None else f'{idx:+.2f}%')}", [], "#82b1ff"),
                (f"上涨占比 {('—' if ur is None else f'{ur * 100:.0f}%')}", [], "#82b1ff"),
                (f"涨停 {r['pool_n']} 只 · 最高 {r['maxb']} 板", [], "#82b1ff"),
            ], "#4fc3f7"),
            ("🏆 板块强度", [
                (f"{d['name']}  {d['score']}｜{d['n']}板｜{d['pct']:+.1f}%",
                 [], "#ffd54f") for d in r["secs"][:5]
            ] or [("暂无板块数据", [], "#90a4ae")], "#ffd54f"),
        ]
        rk = []
        for d in r["secs"][:3]:
            role = d.get("role") or {}
            sub = []
            for nm in ("龙头", "中军"):
                s = role.get(nm)
                if s:
                    sub.append((f"{nm} {s['name']}({s['code']}) "
                                f"{s['boards']}板 封单{s['seal_ratio']:.1f}%",
                                [], "#ff8a65" if nm == "龙头" else "#ffb74d"))
            for s in (role.get("跟风") or [])[:2]:
                sub.append((f"跟风 {s['name']} {s['boards']}板",
                            [], "#90a4ae"))
            if sub:
                rk.append((d["name"], sub, "#ffab40"))
        kids.append(("🐲 龙头 / 中军 / 跟风", rk or
                     [("暂无涨停归类", [], "#90a4ae")], "#ffab40"))
        kids.append(("💰 资金进攻路线", [
            (f"{i + 1}. {d['name']}  {d['inflow'] / 1e8:+.1f}亿",
             [], "#69f0ae") for i, d in enumerate(r["secs"][:4])
        ] or [("暂无板块资金", [], "#90a4ae")], "#69f0ae"))
        hs = sorted([s for s in r["stocks"].values() if s["in_pool"]],
                    key=lambda x: x["force"], reverse=True)[:5]
        kids.append(("🤝 合力 / 单兵", [
            (f"{s['name']} {s['force_kind']} {s['force']}",
             [], "#b39ddb") for s in hs
        ] or [("暂无涨停池", [], "#90a4ae")], "#b39ddb"))
        top_names = [d["name"] for d in r["secs"][:3]]
        total = sum(1 for s in r["stocks"].values() if s["in_pool"])
        inside = sum(1 for s in r["stocks"].values()
                     if s["in_pool"] and s["industry"] in top_names)
        if total:
            ratio = inside / total
            link = ("✅ 主线出妖股（共振）" if ratio >= 0.6 else
                    "🟡 主线部分重合" if ratio >= 0.3 else
                    "⚠ 妖股在主线之外")
            link += f"  {inside}/{total}"
        else:
            link = "数据不足"
        kids.append(("🔗 与主线联动", [(link, [], "#4dd0e1")], "#4dd0e1"))
        return (f"{quad}\n建议仓位 {pos}", kids, "#4fc3f7")

    def _outline(node, depth=0, buf=None):
        label, sub, _c = node
        buf = buf if buf is not None else []
        buf.append("  " * depth + "- " + label.replace("\n", " / "))
        for c in sub:
            _outline(c, depth + 1, buf)
        return buf

    def _draw():
        r = state.get("res")
        cvs.delete("all")
        if not r:
            cvs.create_text(20, 20, anchor="nw", fill="#90a4ae",
                            font=("PingFang SC", 12),
                            text="数据汇总完成后，这里显示思维导图 / 板块强度图")
            return
        if kind_var.get().startswith("📊"):
            _draw_bars(r)
        else:
            _draw_mind(r)

    def _draw_mind(r):
        import tkinter.font as tkfont
        f_root = tkfont.Font(family="PingFang SC", size=14, weight="bold")
        f_b = tkfont.Font(family="PingFang SC", size=12, weight="bold")
        f_n = tkfont.Font(family="PingFang SC", size=11)
        root, kids, _c = _node_tree(r)
        vgap = 6
        w0, w1, w2, link = 250, 260, 300, 28

        def measure(node):
            _t, sub, _col = node
            if not sub:
                return 26
            return max(26, sum(measure(c) for c in sub)
                       + vgap * (len(sub) - 1))

        def ell(font, s, w):
            s = str(s)
            while font.measure(s) > w - 18 and len(s) > 4:
                s = s[:-2]
            return s

        def draw(node, x, cy, depth):
            label, sub, col = node
            w = (w0, w1, w2)[min(depth, 2)]
            wrap = label.split("\n") if depth == 0 else [label]
            h = 34 if depth == 0 else 26
            if len(wrap) > 1:
                h = 46
            cvs.create_rectangle(x, cy - h / 2, x + w, cy + h / 2,
                                 fill="#16283f" if depth == 0 else "#121c2b",
                                 outline=col, width=2)
            if len(wrap) > 1:
                cvs.create_text(x + 10, cy - 9, text=ell(f_root, wrap[0], w),
                                anchor="w", fill=col, font=f_root)
                cvs.create_text(x + 10, cy + 10, text=ell(f_b, wrap[1], w),
                                anchor="w", fill="#ffd54f", font=f_b)
            else:
                cvs.create_text(x + 10, cy, text=ell(
                    f_root if depth == 0 else f_b if depth == 1 else f_n,
                    label, w), anchor="w",
                    fill=col if depth == 0 else
                    ("#e6edf3" if depth == 1 else "#b0bec5"),
                    font=f_root if depth == 0 else
                    (f_b if depth == 1 else f_n))
            if sub:
                hy = cy - (sum(measure(c) for c in sub)
                           + vgap * (len(sub) - 1)) / 2
                for c in sub:
                    hc = measure(c)
                    cyc = hy + hc / 2
                    cvs.create_line(x + w, cy, x + w + link, cy,
                                    x + w + link, cyc, x + w + link, cyc,
                                    fill=col, width=2, smooth=False)
                    draw(c, x + w + link, cyc, depth + 1)
                    hy += hc + vgap

        total_h = measure((root, kids, ""))
        y0 = 30
        draw((root, kids, ""), 24, y0 + total_h / 2, 0)
        maxx = 24 + w0 + link + w1 + link + w2 + 40
        cvs.configure(scrollregion=(0, 0, maxx, max(420, total_h + 80)))

    def _draw_bars(r):
        W = 780
        secs = r["secs"][:10]
        y = 26
        if not secs:
            cvs.create_text(20, 20, anchor="nw", fill="#90a4ae",
                            text="暂无板块数据")
            cvs.configure(scrollregion=(0, 0, W, 120))
            return
        for i, d in enumerate(secs):
            bw = int((W - 320) * d["score"] / 100)
            color = ("#ff5252" if i == 0 else "#ffab40" if i <= 2
                     else "#4fc3f7")
            cvs.create_text(16, y + 15, anchor="w", fill="#e6edf3",
                            font=("PingFang SC", 12, "bold"),
                            text=f"{i + 1}. {d['name']}")
            cvs.create_rectangle(220, y, 220 + max(4, bw), y + 30,
                                 fill=color, outline="")
            cvs.create_text(228 + max(4, bw), y + 15, anchor="w",
                            fill="#90a4ae", font=("PingFang SC", 11),
                            text=f"{d['score']}｜{d['n']}板｜"
                                 f"{d['pct']:+.1f}%｜"
                                 f"{d['inflow'] / 1e8:+.1f}亿")
            y += 42
        cvs.configure(scrollregion=(0, 0, W, y + 20))

    def _export_png():
        if not state.get("res"):
            messagebox.showinfo("提示", "数据尚未汇总完成", parent=win)
            return
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(
            parent=win, defaultextension=".png",
            initialfile=f"综合判断_{datetime.now():%Y%m%d_%H%M}.png",
            filetypes=[("PNG 图片", "*.png")])
        if not p:
            return
        try:
            from PIL import ImageGrab
            cvs.update_idletasks()
            x, y = cvs.winfo_rootx(), cvs.winfo_rooty()
            w, h = cvs.winfo_width(), cvs.winfo_height()
            img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            img.save(p)
            try:                       # 归档到「历史数据」，可在历史弹窗里回看
                from ui.yaogu_history import attach_copy
            except ImportError:
                from src.ui.yaogu_history import attach_copy
            try:
                attach_copy(p, mode=mode, app_note="综合判断图片")
            except Exception:          # noqa: BLE001
                pass
            st.set(f"已导出图片：{p}（已归档到历史数据）")
        except Exception as e:
            messagebox.showerror("导出失败",
                                 f"{e}\n（macOS 需在系统设置中允许屏幕录制）",
                                 parent=win)

    def _save_text():
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(
            parent=win, defaultextension=".md",
            initialfile=f"综合判断_{datetime.now():%Y%m%d_%H%M}.md",
            filetypes=[("Markdown", "*.md"), ("文本", "*.txt")])
        if not p:
            return
        try:
            body_txt = txt.get("1.0", "end").strip()
            r = state.get("res")
            outline = "\n".join(_outline(_node_tree(r))) if r else ""
            with open(p, "w", encoding="utf-8") as f:
                f.write(body_txt + "\n\n---\n\n## 导图结构\n\n"
                        + outline + "\n")
            try:                       # 归档到「历史数据」
                try:
                    from ui.yaogu_history import attach_copy
                except ImportError:
                    from src.ui.yaogu_history import attach_copy
                attach_copy(p, mode=mode, app_note="综合判断文本")
            except Exception:          # noqa: BLE001
                pass
            st.set(f"已保存文本：{p}（已归档到历史数据）")
        except Exception as e:
            messagebox.showerror("保存失败", str(e), parent=win)

    cb.bind("<<ComboboxSelected>>", lambda _e: _draw())

    for k, v in _TAGS.items():
        txt.tag_configure(k, **v)
    txt.insert("1.0", "⏳ 正在汇总数据，请稍候…")
    txt.config(state=tk.DISABLED)

    q = queue.Queue()
    busy = {"v": False}

    def _run():
        if busy["v"]:
            return
        busy["v"] = True
        st.set("正在汇总涨停池 / 龙虎榜 / 资金 / 板块…")

        def worker():
            try:
                pool, pdate = _load_pool()
                sectors = _load_sectors()
                funds = _load_funds()
                idx, ur = _market_ctx()
                # 只为前 10 只候选抓席位，避免过多请求
                top = sorted(rows, key=lambda x: _num(
                    x.get("total", x.get("score"))), reverse=True)[:10]
                lhb = {}
                if pool is not None and pdate:
                    for r in top:
                        code = str(r.get("code", "")).zfill(6)
                        lhb[code] = _load_lhb(code, pdate)[:2]
                res = _build(rows, pool, sectors, funds, lhb, idx, ur)
                res["pool_date"] = pdate
                q.put(res)
            except Exception as e:
                traceback.print_exc()
                q.put({"error": f"{e}"})

        threading.Thread(target=worker, daemon=True).start()

    def poll():
        try:
            res = q.get_nowait()
            busy["v"] = False
            if res.get("error"):
                st.set("汇总失败：" + res["error"])
                txt.config(state=tk.NORMAL)
                txt.delete("1.0", "end")
                txt.insert("end", f"⚠ 综合判断失败：{res['error']}\n\n"
                                  "请检查网络后点「🔄 重新计算」。\n", "warn")
                txt.config(state=tk.DISABLED)
            else:
                _render(txt, res, mode)
                state["res"] = res
                try:
                    _draw()
                except Exception:
                    traceback.print_exc()
                save_result(res, mode)
                st.set(f"完成 · 涨停池 {res['pool_n']} 只 · "
                       f"最高 {res['maxb']} 板 · 更新时间 "
                       f"{datetime.now():%H:%M:%S}（已保存）")
        except queue.Empty:
            pass
        except Exception as e:
            traceback.print_exc()
            st.set(f"渲染失败：{e}")
        try:
            win.after(200, poll)
        except Exception:
            pass

    # 先用上次保存的结果秒出，需要最新数据再点「🔄 重新计算」
    saved = load_result(mode)
    if saved:
        try:
            _render(txt, saved["res"], mode)
            state["res"] = saved["res"]
            _draw()
            st.set(f"上次结果 {saved.get('ts', '')} · "
                   "点「🔄 重新计算」按最新行情更新")
        except Exception:
            traceback.print_exc()
    else:
        txt.config(state=tk.NORMAL)
        txt.delete("1.0", "end")
        txt.insert("end", "尚无历史结果，正在自动汇总最新数据…")
        txt.config(state=tk.DISABLED)
        win.after(80, _run)

    win.after(200, poll)
    return win
