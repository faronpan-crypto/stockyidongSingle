# -*- coding: utf-8 -*-
"""🐲 龙头

五个 Tab：
  1. 📖 交易认知   —— 方新侠：龙头是走出来的，不是预判出来的
  2. ✅ 确认龙头   —— 五条共识标准 + 反证法 + 实操提醒
  3. 🧩 主线龙头   —— 从主线板块里按「持续性/强度/关注度/承接/位置」选龙头
  4. 🐉 妖股龙头   —— 从妖股池里选龙头，K 线标注买卖点与原因
  5. ⚠️ 见顶信号   —— 共识反向瓦解的六个信号，组合判断降仓

数据：操盘存档（大盘/板块）+ 妖股库存 + 腾讯日 K（AKShare 兜底）
"""
import time as _t
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

try:
    from ui.tab_certainty import (_cert_df, _cert_ctx, _cert_chart,
                                  _intraday_prog, _scan_cache_load,
                                  _scan_cache_save, _scan_cache_ts)
except Exception:  # 兼容以 src 为根启动
    from src.ui.tab_certainty import (_cert_df, _cert_ctx, _cert_chart,
                                      _intraday_prog, _scan_cache_load,
                                      _scan_cache_save, _scan_cache_ts)

_LEADER_HELP = """【📖 方新侠交易认知：龙头是走出来的，不是预判出来的】

一、从 3 万到 50 亿不可复制，但底层逻辑可学
  这是时代、运气与个人天赋共同作用的极少数结果。
  可以学的是：理解市场运行的客观规律，而不是模仿仓位和标的。

二、主观预判的三个无法克服的缺陷
  ① 信息边界有限：个人认知与信息获取注定有盲区，看不到市场全局
  ② 混淆主客观：容易把「我希望它是龙头」等同于「市场认为它是龙头」
  ③ 时间成本失控：过早介入 → 逻辑迟迟不兑现 → 时间拉长 → 心态崩溃
  结论：提前锁定标的，绝大多数成不了真正的市场核心。

三、市场共识是怎么形成的
  龙头不是喊出来的，是资金在博弈中自然凝聚出来的共识，两个特征：
  ① 持续的市场焦点：单日强势、隔日沉寂的站不住；
     真正的龙头「天天都无法让人忽视」，强度与稳定性兼具
  ② 正循环的自我强化：位置越高 → 被看见越多 → 关注度越高 →
     核心地位越稳，自带运行惯性

四、龙头地位的锚定
  地位一旦确立，就是全市场的定价锚点与风向标，极难被替代。
  如同竞技比赛，大众记住的永远是冠军。
  此时它的起落不再由个股持有者决定，而是与整个市场情绪周期深度绑定——
  命运掌握在市场合力与整体情绪里，这是客观规律，不是个人意志。

五、顺应市场的交易格局
  核心从「比谁更聪明、比谁猜得更早」，
  转成「顺应市场演化、接纳市场给出的答案」。
  格局不是仓位重、胆子大，而是纪律与克制：
  · 等得起：不抢跑、不急于证明自己，等市场走完分歧给出方向
  · 看得懂：敏锐感知资金与情绪变化，在共识加速时及时识别
  · 不抢功：放弃买在绝对最低点的执念，专注跟随确定性最高的主升段

六、总结
  面对不确定性，最好的应对是承认个人认知的局限：
  停止强行预判，安静等待市场自己把答案摆出来。

以上为交易认知梳理，不构成投资建议，股市有风险。
"""

_LEADER_CONFIRM = """【✅ 确认龙头：看「共识」是否形成，不看它涨了多少】

判断标准不是涨幅，而是「市场资金在博弈中自然凝聚出共识，
且这个共识能持续自我强化」。五个角度验证：

一、持续性
  单日强势、隔日沉寂的不算。
  真正站得住的是「天天都无法让人忽视、一直稳在那个位置」的标的，
  强度要能连续维持，而不是脉冲式表现。
  数据对应：近 5 日上涨天数、近 5 日累计涨幅、是否连续创阶段新高。

二、关注度正循环
  位置越高被看见得越多，被看见得越多位置越稳。
  表现为成交活跃度、讨论热度、资金反复回流，形成自我强化的循环，
  而不是靠一次拉升撑场面。
  数据对应：成交额 ÷ 前 5 日均额、换手活跃度、资讯提及次数。

三、成为定价锚点
  它一旦确立，就成了全市场风向标：
  同板块其他标的的强弱开始围绕它参照，别的再好也抢不走它已占的位置。
  数据对应：板块内涨幅排名第 1 的次数、超额涨幅、板块内排名。

四、起落与市场情绪绑定
  它的走势不再由个股自身持有者决定，而跟随整体情绪周期：
  情绪在，它就在；情绪退，它也退——这本身就是它已成为核心的标志。
  数据对应：龙头与妖股池/板块平均涨幅的联动与背离。

五、反证法（最有用的一条）
  如果你需要靠「猜」和「提前认定」来说服自己它是龙头，
  那大概率还不是。
  真正的确立是市场已经把答案摆出来了，你只需要识别，不需要预判。

⚠ 实操提醒：确认往往意味着错过最低点。
  这就是「不抢功」——放弃买在绝对低点的执念，
  专注跟随确定性最高的主升阶段，用确定性换价格。

以上为方法论梳理，不构成投资建议。
"""

_LEADER_TOP = """【⚠️ 龙头见顶：看共识是否开始反向瓦解】

龙头确立后，顶部不是看它涨了多少，而是看共识有没有开始散。
六个信号，出现两项以上同步恶化就降仓：

一、龙头「该强不强」
  原本天天被资金抢的位置，开始出现：
  放量滞涨、冲高回落、封板反复打开、次日大幅低开不修复。
  这是共识第一次被质疑，但单日不算，
  要看是否连续两三天承接力递减。

二、跟风先死、龙头后死
  情绪见顶通常不是龙头先崩，而是中位股、跟风股先大面积炸板、
  断板、跌停，梯队断层。
  当「只有龙头还站着、其他全趴下」，
  说明赚钱效应已从扩散转为收缩——最典型的顶部前兆。

三、赚钱效应指标转向
  涨停家数下降、连板高度压缩、炸板率上升、
  昨日涨停今日表现（打板溢价）转负。
  这几个指标同步走弱，比看指数更灵敏。

四、分歧无法再转一致
  健康周期里分歧后能迅速修复、次日再一致；
  见顶阶段的分歧会变成「分歧 — 再分歧 — 退潮」，
  修复一次比一次弱，反包失败率明显升高。

五、情绪与龙头脱钩
  龙头还在硬撑但市场情绪已明显退潮，
  或龙头一倒全场无接力——说明周期已到尾声。

六、量能与关注度衰减
  成交额从峰值持续萎缩、讨论热度退去，
  正循环变成负循环：位置越高越没人接。

⚠ 实操提醒：顶部是区间不是点位，别指望卖在最高。
  更稳的做法是把「龙头承接力 + 梯队完整度 + 打板溢价」
  当组合信号，出现两项以上同步恶化就降仓，而不是等确认。

以上为方法论梳理，不构成投资建议。
"""


def _leader_eval(df, ctx, u):
    """龙头分：持续性 25% / 强度 25% / 关注度 20% / 承接 20% / 位置 10%。"""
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
    prog = ctx.get("prog", 1.0) or 1.0
    dtn = str(d["date"].iloc[-1])[:10] if "date" in d.columns else ""
    intraday = bool(dtn == ctx.get("date") and prog < 0.95)
    v_eff = (v / prog) if intraday else v
    volx = (v_eff / _v5) if _v5 else 0.0

    rng = float(high[i] - low[i]) or 1e-6
    cpos = (px - float(low[i])) / rng
    today = (px / float(close[i - 1]) - 1) * 100 if i >= 1 else 0.0
    ret5 = (px / float(close[i - 5]) - 1) * 100 if i >= 5 else 0.0
    up5 = sum(1 for k in range(max(1, i - 4), i + 1)
              if float(close[k]) > float(close[k - 1]))
    hh20 = float(high[max(0, i - 20):i].max())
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

    m5, m10, m20 = _f(ma5[i]), _f(ma10[i]), _f(ma20[i])
    newhigh = px > hh20 * 0.999
    hold5 = bool(m5 and px >= m5 * 0.995)
    hold10 = bool(m10 and px >= m10 * 0.995)
    trend = bool(m5 > m10 > m20 > 0)
    sec_pct = u.get("sec_pct") or 0.0
    excess = today - sec_pct
    amt_x = (v_eff / float(vol[max(0, i - 5):i].mean())) if i >= 5 and \
        float(vol[max(0, i - 5):i].mean()) else 0.0
    shrink_pull = bool(px < float(close[i - 1]) and v_eff < 0.85 * float(vol[i - 1])) \
        if i >= 1 else False

    # 「该强不强」：放量滞涨 / 冲高回落 / 尾盘走弱
    weak = False
    weak_why = ""
    if volx > 1.5 and cpos < 0.33:
        weak, weak_why = True, "放量滞涨（量能放大但收在下三分位）"
    elif float(high[i]) / px - 1 > 0.03:
        weak, weak_why = True, f"冲高回落（最高点回落 {(float(high[i]) / px - 1) * 100:.1f}%）"
    elif float(high[i]) >= hi60 * 0.999 and px < float(high[i]) * 0.97:
        weak, weak_why = True, "触及 60 日高点后回落，封板不稳"
    elif volx > 4 and cpos < 0.55:
        weak, weak_why = True, f"天量 {volx:.1f}× 但收盘位置 {cpos * 100:.0f}%（派发嫌疑）"

    why = []
    # ① 持续性 25%
    d_keep = min(100.0, up5 / 5 * 60 + max(0.0, min(40.0, ret5 * 1.2)))
    if newhigh:
        d_keep = min(100.0, d_keep + 10)
    why.append(f"持续：近 5 日上涨 {up5}/5 天，累计 {ret5:+.1f}%"
               f"{'，创 20 日新高' if newhigh else ''} → {d_keep:.0f}/100")

    # ② 强度 / 领涨 25%
    d_pow = 40 + excess * 8 + max(0.0, min(30.0, ret5 * 0.8))
    d_pow += (_f(u.get("boards")) * 6) + (_f(u.get("limit5")) * 4)
    d_pow = max(0.0, min(100.0, d_pow))
    why.append(f"强度：当日 {today:+.2f}%（板块 {sec_pct:+.2f}%，超额 "
               f"{excess:+.2f}%），连板 {u.get('boards', 0)}，5 日涨停 "
               f"{u.get('limit5', 0)} → {d_pow:.0f}/100")

    # ③ 关注度 20%
    d_foc = 45 + (min(35.0, (amt_x - 1) * 25) if amt_x > 1 else 0)
    d_foc += min(20.0, _f(u.get("mentions")) * 3)
    if v_eff >= vmax20:
        d_foc += 8
    d_foc = max(0.0, min(100.0, d_foc))
    why.append(f"关注度：成交额为前 5 日均额 {amt_x:.2f}×，资讯提及 "
               f"{u.get('mentions', 0)} 次"
               f"{'，量能创 20 日新高' if v_eff >= vmax20 else ''} → {d_foc:.0f}/100")

    # ④ 承接 / 锚定 20%
    d_hold = 50 + (20 if hold5 else -15) + (15 if hold10 else -15)
    d_hold += 10 if shrink_pull else 0
    d_hold += 10 if excess > 0 else -8
    d_hold += 5 if trend else -5
    d_hold = max(0.0, min(100.0, d_hold))
    why.append(f"承接：{'守住' if hold5 else '失守'} MA5、"
               f"{'守住' if hold10 else '失守'} MA10，"
               f"{'回调缩量（承接强）' if shrink_pull else '未出现缩量回调'} → "
               f"{d_hold:.0f}/100")

    # ⑤ 位置 10%
    if 45 <= pos60 <= 75:
        d_pos = 90.0
    elif pos60 < 30:
        d_pos = 58.0
    elif pos60 < 45:
        d_pos = 75.0
    elif pos60 <= 85:
        d_pos = 55.0
    else:
        d_pos = 30.0
    why.append(f"位置：60 日位置 {pos60:.0f}%"
               f"{'（主升段）' if 45 <= pos60 <= 75 else '（偏高透支）' if pos60 > 85 else ''}"
               f" → {d_pos:.0f}/100")

    sc = 0.25 * d_keep + 0.25 * d_pow + 0.20 * d_foc + 0.20 * d_hold + 0.10 * d_pos
    if weak:
        sc = min(sc, 74.0)
        why.append(f"⚠ 该强不强：{weak_why} → 封顶 74（共识首次被质疑）")
    if not hold10:
        sc = min(sc, 69.0)
        why.append("⚠ 已失守 MA10 → 封顶 69（龙头破位，先降级）")
    sc = max(0.0, min(100.0, round(sc, 1)))

    if sc >= 80:
        grade = "龙头确立"
    elif sc >= 65:
        grade = "准龙头·观察"
    elif sc >= 50:
        grade = "跟风/候选"
    else:
        grade = "非龙头"

    # 止损：MA10 与近 5 日低点取高者；空间 >6% 则按 5% 纪律
    stop = max(float(low[max(0, i - 4):i + 1].min()), m10 * 0.99 if m10 else 0)
    stop_pct = (px - stop) / px * 100 if px else 0
    if stop_pct <= 0 or stop_pct > 6:
        stop = px * 0.95
        stop_pct = 5.0
    target = max(hi60, px + 2 * (px - stop))
    rr = (target - px) / max(1e-6, px - stop)

    return {"code": u.get("code", ""), "name": u.get("name") or u.get("code", ""),
            "src": u.get("src", ""), "sec": u.get("sec", ""),
            "score": sc, "grade": grade, "type": u.get("type", "龙头"),
            "px": px, "volx": volx, "pos60": pos60, "ret5": ret5,
            "today": today, "excess": excess, "stop": stop,
            "stop_pct": stop_pct, "target": target, "rr": rr,
            "weak": weak, "why": why, "ddate": dtn}


def _leader_scan_mainline(ctx, sectors=4, per=8):
    """主线板块里选龙头：每个板块取成分股，算龙头分，标注板块内排名。"""
    try:
        from ui.tab_kelly import _heli_judge, _sector_stocks
    except Exception:
        from src.ui.tab_kelly import _heli_judge, _sector_stocks
    try:
        r = _heli_judge()
    except Exception:
        r = {"sectors": []}
    out = []
    for s in (r.get("sectors") or [])[:sectors]:
        nm = s.get("name", "")
        try:
            sts = _sector_stocks(nm, limit=per)
        except Exception:
            sts = []
        got = []
        for st in sts:
            cd = st.get("code") or ""
            if not cd:
                continue
            df = _cert_df(cd, 260)
            if df is None:
                continue
            row = _leader_eval(df, ctx, {
                "code": cd, "name": st.get("name", ""),
                "src": f"主线·{nm}", "sec": nm, "type": "主线龙头",
                "sec_pct": s.get("pct", 0), "sec_score": s.get("score"),
                "mentions": 0, "boards": 0, "limit5": 0})
            if row:
                row["sec_score"] = s.get("score")
                got.append(row)
        got.sort(key=lambda x: -x["score"])
        for k, row in enumerate(got):
            row["rank_sec"] = k + 1
        out.extend(got[:3])
    out.sort(key=lambda x: -x["score"])
    return out


def _leader_scan_yaogu(ctx):
    """妖股池里选龙头：连板 + 5 日涨停 + 资讯提及 + 承接。"""
    try:
        from ui.tab_kelly import _last_yg
    except Exception:
        from src.ui.tab_kelly import _last_yg
    yg = _last_yg("yaogu")
    mp = {str(x.get("code") or "").zfill(6): x for x in (yg.get("rows") or [])}
    out = []
    for dd in (yg.get("disc") or []):
        cd = str(dd.get("code") or "").zfill(6)
        if not cd:
            continue
        base = dict(mp.get(cd) or {})
        base.update({k: v for k, v in dd.items() if v is not None})
        df = _cert_df(cd, 260)
        if df is None:
            continue
        row = _leader_eval(df, ctx, {
            "code": cd, "name": base.get("name") or cd,
            "src": "妖股池", "sec": "", "type": "妖股龙头",
            "sec_pct": 0, "mentions": base.get("mentions", 0),
            "boards": base.get("boards", 0),
            "limit5": base.get("limit5", 0)})
        if row:
            out.append(row)
    out.sort(key=lambda x: -x["score"])
    return out


def _leader_top_signals(ctx=None):
    """共识反向瓦解的六（七）个信号，能自动算的直接算。

    只用操盘存档 + 妖股库存（纯本地 JSON，毫秒级），不取指数 K 线，
    避免弹窗打开时被网络请求阻塞。
    """
    try:
        from ui.tab_kelly import _last_yg, _latest_snap
    except Exception:
        from src.ui.tab_kelly import _last_yg, _latest_snap
    snap, date = _latest_snap()
    b = ((snap or {}).get("sent") or {}).get("breadth") or {}
    lu, ld = b.get("limit_up", 0) or 0, b.get("limit_dn", 0) or 0
    up, dn = b.get("up", 0) or 0, b.get("down", 0) or 0
    yg = _last_yg("yaogu")
    disc = yg.get("disc") or []
    rows = yg.get("rows") or []
    boards = [r.get("boards", 0) or 0 for r in rows]
    maxb = max(boards) if boards else 0
    n2 = sum(1 for x in boards if x >= 2)
    pcts = [d.get("pct", 0) or 0 for d in disc]
    avgp = sum(pcts) / len(pcts) if pcts else 0.0
    leadp = max(pcts) if pcts else 0.0
    mood = str(yg.get("disc_mood") or "")
    ratio = (up / dn) if dn else (9.9 if up else 1.0)
    nrows = max(1, len(rows))

    items = [
        ("① 龙头该强不强",
         f"妖股池最强 {leadp:+.1f}%，平均 {avgp:+.1f}%",
         "bad" if (leadp > 3 and avgp < 0) else
         ("warn" if (leadp < 0 and avgp < 0) else "ok"),
         "放量滞涨 / 冲高回落 / 封板反复 / 次日低开不修复；"
         "单日不算，看连续 2~3 日承接递减"),
        ("② 跟风先死、龙头后死",
         f"2 板以上 {n2} 只 / 妖股池 {len(rows)} 只，最高 {maxb} 板",
         "bad" if n2 / nrows < 0.15 else ("warn" if n2 <= 1 else "ok"),
         "中位股大面积断板、梯队断层；只剩龙头站着 = 赚钱效应收缩"),
        ("③ 赚钱效应转向",
         f"涨停 {lu} / 跌停 {ld}（净 {lu - ld:+d}），妖股平均 {avgp:+.1f}%",
         "bad" if (lu - ld < 10 or avgp < -1) else
         ("warn" if avgp < 0.5 else "ok"),
         "涨停家数下降、连板高度压缩、打板溢价转负，比指数更灵敏"),
        ("④ 分歧无法再转一致",
         f"妖股情绪：{mood or '—'}",
         "bad" if "退潮" in mood else ("warn" if "分歧" in mood else "ok"),
         "分歧后修复一次比一次弱、反包失败率升高 → 分歧转退潮"),
        ("⑤ 情绪与龙头脱钩",
         f"龙头 {leadp:+.1f}% vs 妖股池平均 {avgp:+.1f}%",
         "bad" if (leadp > 5 and avgp < -1) else "ok",
         "龙头硬撑但情绪已退 / 龙头一倒全场无接力 = 周期尾声"),
        ("⑥ 量能与关注度衰减",
         f"上涨 {up} / 下跌 {dn}，家数比 {ratio:.2f}",
         "warn" if ratio < 0.8 else "ok",
         "成交额从峰值萎缩、讨论热度退去；需人工核对龙头成交额曲线"),
        ("⑦ 炸板率 / 打板溢价",
         "程序无逐笔炸板数据，需人工看盘或同花顺",
         "manual",
         "炸板率上升、昨日涨停今日溢价转负，与③一起看"),
    ]
    bad = sum(1 for x in items if x[2] == "bad")
    warn = sum(1 for x in items if x[2] == "warn")
    if bad >= 2:
        concl = ("🔴 共识已在瓦解：出现 %d 项恶化 → 降仓/兑现，"
                 "不接最后一棒" % bad)
    elif bad >= 1 or warn >= 2:
        concl = ("🟡 共识开始松动：恶化 %d 项 / 走弱 %d 项 → "
                 "降一档仓位，停止加仓" % (bad, warn))
    else:
        concl = "🟢 共识仍在强化：未见明显瓦解信号，可按纪律持有龙头"
    return {"items": items, "concl": concl, "bad": bad, "warn": warn,
            "date": date, "mood": mood, "maxb": maxb, "n2": n2,
            "avgp": avgp, "leadp": leadp, "lu": lu, "ld": ld}


class DragonMixin:
    """🐲 龙头（认知 / 确认 / 主线龙头 / 妖股龙头 / 见顶信号）"""

    def _show_leader(self):
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("🐲 龙头 · 认知 / 确认 / 主线龙头 / 妖股龙头 / 见顶信号")
        try:
            win.geometry("1500x880")
        except Exception:
            pass
        head = tk.Frame(win, bg="#4A148C")
        head.pack(fill=tk.X)
        tk.Label(head, text="🐲 龙头", bg="#4A148C", fg="#FFFFFF",
                 font=("", 14, "bold")).pack(side=tk.LEFT, padx=12, pady=7)
        tk.Label(head, text="龙头是走出来的，不是预判出来的 —— 等得起 · 看得懂 · 不抢功",
                 bg="#4A148C", fg="#E1BEE7",
                 font=("", 11)).pack(side=tk.LEFT, padx=8)
        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True)

        # 先把窗口显示出来，再分帧建 Tab，避免网络/绘图把首帧卡住
        def _stage1():
            try:
                self._leader_text_tab(
                    nb, "📖 交易认知", _LEADER_HELP,
                    "📖 方新侠认知 · 预判的局限 / 共识形成 / 地位锚定 / 交易格局")
                self._leader_text_tab(
                    nb, "✅ 确认龙头", _LEADER_CONFIRM,
                    "✅ 确认龙头 · 持续性 / 关注度正循环 / 定价锚点 / 情绪绑定 / 反证法")
            except Exception as e:
                print(f"[龙头] 文本Tab失败: {e}", flush=True)

        def _stage2():
            try:
                self._leader_scan_tab(nb, "main")
                self._leader_scan_tab(nb, "yaogu")
            except Exception as e:
                print(f"[龙头] 识别Tab失败: {e}", flush=True)

        def _stage3():
            try:
                self._leader_top_tab(nb)
            except Exception as e:
                print(f"[龙头] 见顶Tab失败: {e}", flush=True)

        win.after(20, _stage1)
        win.after(80, _stage2)
        win.after(140, _stage3)

    # ══════════ 文本 Tab ══════════
    def _leader_text_tab(self, nb, tab, body, title):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text=tab)
        bar = self._cert_head(f, title)
        ttk.Button(bar, text="❓ 放大阅读 / 字号可调",
                   command=lambda: self._cert_help_dialog(f, title, body)).pack(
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
        txt.insert("1.0", body)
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

    # ══════════ 龙头识别 Tab ══════════
    def _leader_scan_tab(self, nb, kind):
        title = "🧩 主线龙头" if kind == "main" else "🐉 妖股龙头"
        sub = ("主线板块内按龙头分排序，选中看 K 线买卖点与原因"
               if kind == "main" else
               "妖股池内按龙头分排序，选中看 K 线买卖点与原因")
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text=title)
        bar = self._cert_head(f, f"{title} · {sub}")
        st_lab = tk.Label(bar, text="未识别", bg="#E8F5E9", fg="#33691E",
                          font=("", 10))
        st_lab.pack(side=tk.RIGHT, padx=8)
        btn = ttk.Button(bar, text="🔍 识别龙头")
        btn.pack(side=tk.RIGHT, padx=6, pady=6)
        rbtn = ttk.Button(bar, text="🔄 刷新")
        rbtn.pack(side=tk.RIGHT, padx=6, pady=6)
        ttk.Button(bar, text="❓ 龙头分口径",
                   command=lambda: self._cert_help_dialog(
                       f, f"{title} · 龙头分口径", _LEADER_SCAN_HELP)).pack(
            side=tk.RIGHT, padx=6, pady=6)

        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        left = tk.Frame(body, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        cols = ("name", "code", "score", "grade", "today", "ret5",
                "volx", "pos60", "rr", "sec")
        heads = ("名称", "代码", "龙头分", "状态", "当日%", "5日%",
                 "量能×", "位置%", "盈亏比", "板块/来源")
        widths = (86, 62, 62, 104, 60, 56, 56, 56, 60, 140)
        tv = ttk.Treeview(left, columns=cols, show="headings", height=22)
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c in ("name", "sec") else "center")
        vs = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vs.set)
        vs.pack(side=tk.RIGHT, fill=tk.Y)
        tv.pack(fill=tk.BOTH, expand=True)
        tv.tag_configure("A", background="#F3E5F5", foreground="#4A148C")
        tv.tag_configure("B", background="#EDE7F6", foreground="#512DA8")
        tv.tag_configure("C", background="#FFFDE7", foreground="#F57F17")
        tv.tag_configure("D", background="#FFEBEE", foreground="#B71C1C")

        right = tk.Frame(body, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig = Figure(figsize=(9.6, 6.0), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, right)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        info = tk.Text(right, height=9, wrap="word", font=("", 10),
                       bg="#FAFAFA", fg="#212121", relief="flat",
                       padx=8, pady=6)
        info.pack(fill=tk.X, pady=(4, 0))
        info.tag_configure("ok", foreground="#2E7D32")
        info.tag_configure("bad", foreground="#C62828")
        info.tag_configure("h", foreground="#4A148C", font=("", 11, "bold"))

        state = {"rows": {}, "cur": None, "busy": False}

        def _draw(row):
            try:
                df = _cert_df(row["code"], 260)
                if df is None:
                    info.config(state="normal")
                    info.delete("1.0", "end")
                    info.insert("end", "K线数据未取到（网络或代码异常）", "bad")
                    info.config(state="disabled")
                    return
                _cert_chart(fig, df, row, row["name"], row["code"],
                            label="★ 龙头买点", score_label="龙头分")
                canvas.draw()
            except Exception as e:
                print(f"[龙头] 画图失败: {e}", flush=True)
                return
            info.config(state="normal")
            info.delete("1.0", "end")
            info.insert("end", f"{row['name']}（{row['code']}）　"
                               f"{row['type']}　龙头分 {row['score']:.0f}　"
                               f"{row['grade']}　数据截至 {row.get('ddate', '—')}\n",
                        "h")
            info.insert("end",
                        f"现价 {row['px']:.2f}　止损 {row['stop']:.2f}"
                        f"（-{row['stop_pct']:.1f}%）　目标 {row['target']:.2f}"
                        f"　盈亏比 {row['rr']:.2f}:1　"
                        f"当日 {row['today']:+.2f}%（超额 {row['excess']:+.2f}%）\n")
            for w in row["why"]:
                info.insert("end", "· " + w + "\n",
                            "bad" if "⚠" in w else "ok")
            info.insert("end",
                        "\n标记：B=历史放量突破买点　S=放量滞涨/跌破20日线卖点\n"
                        "★ 龙头买点=当前龙头分确认位置　红线=止损　"
                        "绿线=2R 目标\n")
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

        cache_name = "leader_main" if kind == "main" else "leader_yaogu"

        def _fill(rows, cached=False):
            for t in tv.get_children():
                tv.delete(t)
            state["rows"].clear()
            for r in rows:
                src_txt = r["src"]
                if kind == "main" and r.get("rank_sec"):
                    src_txt += f" 第{r['rank_sec']}名"
                tv.insert("", "end", iid=r["code"], values=(
                    r["name"], r["code"], f"{r['score']:.0f}",
                    r["grade"], f"{r['today']:+.2f}",
                    f"{r['ret5']:+.1f}", f"{r['volx']:.2f}",
                    f"{r['pos60']:.0f}", f"{r['rr']:.2f}", src_txt),
                    tags=("A" if r["score"] >= 80 else
                          "B" if r["score"] >= 65 else
                          "C" if r["score"] >= 50 else "D",))
                state["rows"][r["code"]] = r
            top = rows[0] if rows else None
            if cached:
                st_lab.configure(
                    text="读取保存结果 {} 只｜{}｜{} 生成（要最新请点🔄刷新）".format(
                        len(rows),
                        "龙头 {} {:.0f} 分".format(top["name"], top["score"])
                        if top else "无数据",
                        _scan_cache_ts(cache_name) or "—"),
                    fg="#512DA8")
            else:
                st_lab.configure(
                    text="识别 {} 只｜{}｜{}".format(
                        len(rows),
                        "龙头 {} {:.0f} 分".format(top["name"], top["score"])
                        if top else "无数据",
                        datetime.now().strftime("%H:%M")),
                    fg="#4A148C")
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
                cached = _scan_cache_load(cache_name)
                if cached:
                    _fill(cached, cached=True)
                    return
            state["busy"] = True
            btn.config(state="disabled")
            rbtn.config(state="disabled")
            st_lab.configure(text="识别中…", fg="#F57F17")
            for t in tv.get_children():
                tv.delete(t)
            state["rows"].clear()
            q = queue.Queue()

            def worker():
                try:
                    ctx = _cert_ctx()
                    if kind == "main":
                        rows = _leader_scan_mainline(ctx)
                    else:
                        rows = _leader_scan_yaogu(ctx)
                    q.put(("done", rows))
                except Exception as e:
                    q.put(("err", str(e)))

            threading.Thread(target=worker, daemon=True).start()

            def poll():
                try:
                    while True:
                        k, payload = q.get_nowait()
                        if k == "done":
                            rows = payload
                            _fill(rows)
                            _scan_cache_save(cache_name, rows)
                            state["busy"] = False
                            btn.config(state="normal")
                            rbtn.config(state="normal")
                            return
                        if k == "err":
                            st_lab.configure(text="识别失败", fg="#C62828")
                            messagebox.showerror("识别失败", str(payload))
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
        _cached = _scan_cache_load(cache_name)
        if _cached:
            f.after(180, lambda: _fill(_cached, cached=True))

    # ══════════ 见顶信号 Tab ══════════
    def _leader_top_tab(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="⚠️ 见顶信号")
        bar = self._cert_head(
            f, "⚠️ 见顶信号 · 共识反向瓦解：六项信号，两项以上恶化就降仓")
        ttk.Button(bar, text="🔄 重新判定",
                   command=lambda: _build()).pack(side=tk.RIGHT, padx=6, pady=6)
        ttk.Button(bar, text="❓ 怎么看",
                   command=lambda: self._cert_help_dialog(
                       f, "⚠️ 龙头见顶：共识反向瓦解", _LEADER_TOP)).pack(
            side=tk.RIGHT, padx=6, pady=6)
        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        tv = ttk.Treeview(body, columns=("s", "item", "val", "desc"),
                          show="headings", height=9)
        for c, h, w, a in (("s", "", 40, "center"),
                           ("item", "信号", 210, "w"),
                           ("val", "当前值", 320, "w"),
                           ("desc", "含义", 640, "w")):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor=a)
        tv.pack(fill=tk.BOTH, expand=True)
        tv.tag_configure("bad", foreground="#B71C1C")
        tv.tag_configure("warn", foreground="#F57F17")
        tv.tag_configure("ok", foreground="#2E7D32")
        tv.tag_configure("manual", foreground="#546E7A")
        concl = tk.Label(body, text="—", bg="#FFF8E1", fg="#BF360C",
                         font=("", 13, "bold"), justify="left", anchor="w",
                         wraplength=1340, padx=12, pady=10, relief="solid",
                         bd=1)
        concl.pack(fill=tk.X, pady=(8, 4))
        src = tk.Label(body, text="", bg="#FFFFFF", fg="#78909C",
                       font=("", 9), anchor="w")
        src.pack(fill=tk.X)

        def _build():
            try:
                r = _leader_top_signals()
            except Exception as e:
                messagebox.showerror("判定失败", str(e))
                return
            for t in tv.get_children():
                tv.delete(t)
            icon = {"bad": "🔴", "warn": "🟠", "ok": "🟢", "manual": "⚪"}
            for s, val, stt, desc in r["items"]:
                tv.insert("", "end", values=(icon.get(stt, ""), s, val, desc),
                          tags=(stt,))
            concl.configure(text=r["concl"])
            src.configure(
                text=f"数据源：操盘存档 {r['date']}｜妖股情绪 {r['mood'] or '—'}"
                     f"｜最高 {r['maxb']} 板｜涨停 {r['lu']} / 跌停 {r['ld']}"
                     f"｜统计 {datetime.now().strftime('%H:%M:%S')}")

        f.after(120, _build)


_LEADER_SCAN_HELP = """【🐲 龙头分口径（五维加权）】

一、持续性 25%
  近 5 日上涨天数（满分 60）+ 近 5 日累计涨幅（最多 40）+ 创 20 日新高 +10
  含义：单日强势、隔日沉寂的不算，强度要能连续维持

二、强度 / 领涨 25%
  基础 40 +（当日涨幅 − 板块涨幅）×8 + 近 5 日涨幅×0.8（上限 30）
  + 连板高度×6 + 5 日涨停次数×4

三、关注度正循环 20%
  基础 45 + 成交额 ÷ 前 5 日均额 的放大倍数（最多 35）
  + 资讯提及×3（最多 20）+ 量能创 20 日新高 +8

四、承接 / 定价锚定 20%
  基础 50：守住 MA5 +20、失守 −15；守住 MA10 +15、失守 −15
  回调缩量（承接强）+10；跑赢板块 +10、跑输 −8；多头排列 +5

五、位置 10%
  60 日位置 45%~75%（主升段）→ 90；<30%（未成势）→ 58
  75%~85% → 55；>85%（透支）→ 30

硬约束
  ⚠「该强不强」（放量滞涨 / 冲高回落 >3% / 触 60 日高点后回落）→ 封顶 74
  ⚠ 失守 MA10 → 封顶 69（龙头破位先降级）

等级
  ≥80 龙头确立 · 65~79 准龙头（观察）· 50~64 跟风/候选 · <50 非龙头

主线龙头 vs 妖股龙头
  · 主线：取主线合力前 4 个板块，每板块前 8 只成分股，标注板块内排名
  · 妖股：妖股池 disc 全量，叠加连板高度与 5 日涨停
  · 两边都复用同一套五维口径，唯一差别是「强度项」是否含连板

K 线标记
  B 历史放量突破买点 / S 放量滞涨或跌破 20 日线卖点
  ★ 龙头买点（当前确认位置）/ 红线止损 / 绿线 2R 目标

⚠ 龙头分是「当下共识强度」的量化近似，不是预测；
  真正的确认靠市场把答案摆出来，分数只是帮你缩小观察范围。

以上为口径梳理，不构成投资建议。
"""
