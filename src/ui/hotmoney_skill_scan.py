# -*- coding: utf-8 -*-
"""🎯 游资Skill选股 — 选择已提取的游资 Skill，按其实战逻辑选股

数据来源：SQLite `zuxun_hotmoney_skills`（祖训·游资 中已提取的 Skill）。
界面：下拉框选择 Skill → 左侧显示思维导图（图形化逻辑）与说明 →
点「执行选股」按该 Skill 的规则扫描全市场。

规则解析：
  · 先按游资名套用内置风格（赵老哥/章盟主/作手新一…）；
  · 再从 Skill 正文识别可量化条件：涨幅、量比、换手、流通市值、
    涨停/首板/连板/一字板、突破 N 日新高、均线支撑、缩量回踩、
    乖离超跌、RSI 等；
  · 板块共振、尾盘/集合竞价、封单、龙虎榜席位等无法用日线量化的
    条件，在说明中标注「需人工确认」。
"""
from __future__ import annotations

import queue
import re
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

import tkinter as tk
from tkinter import ttk

from ui.spot_all import spot_all
from ui.wozaoma import _daily

_MAX_PICK = 80
_WORKERS = 4


def _f(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


# ═════════════════════ Skill 列表 ═════════════════════
def list_skills(limit=400):
    """读取全部「游资」范围 Skill：[(id, author, content), ...] 新→旧。"""
    import sqlite3
    from data.db import DB_PATH
    out = []
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            "SELECT id, COALESCE(author,''), COALESCE(skill_content,'') "
            "FROM zuxun_hotmoney_skills "
            "WHERE COALESCE(scope,'游资')='游资' "
            "AND length(COALESCE(skill_content,''))>50 "
            "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        conn.close()
        out = [(int(i), str(a), str(c)) for i, a, c in rows]
    except Exception:
        out = []
    return out


def skill_title(content, author):
    for ln in (content or "").splitlines():
        t = ln.strip().lstrip("#").strip()
        if t:
            return t[:60] or author
    return author or "未命名 Skill"


# ═════════════════════ 规则解析 ═════════════════════
_PRESETS = {
    "赵老哥": dict(pct_min=9.4, pct_max=20.0, zt=True, ma_support=5,
                   vr_min=1.2, turn_min=3, turn_max=30, mcap_min=50),
    "北京炒家": dict(zt=True, first_board=True, ma_support=5,
                    turn_min=3, turn_max=30),
    "炒股养家": dict(min_boards=2, ma_support=5, pct_min=5, pct_max=20),
    "佛山无影脚": dict(zt=True, yizi=True, pct_min=9.4, pct_max=20),
    "作手新一": dict(ma_support=10, rsi_low=True, pct_min=-3,
                    pct_max=8, pullback=True),
    "章盟主": dict(ma_support=20, mcap_min=100, pct_min=-1, pct_max=8),
    "乔帮主": dict(bias_low=True, ma_support=5, pct_min=-5, pct_max=9.5),
    "小鳄鱼": dict(breakout=20, vr_min=1.5, ma_support=10),
    "退学炒股": dict(ma_support=20, ma_bull=True, pct_min=-1, pct_max=8),
    "方新侠": dict(breakout=20, pullback=True, ma_support=5),
    "孙哥": dict(breakout=20, zt=True, ma_support=5),
}

_DEFAULTS = dict(pct_min=3.0, pct_max=9.8, vr_min=1.5, vr_max=99.0,
                 turn_min=2.0, turn_max=25.0, mcap_min=15.0,
                 mcap_max=2000.0, zt=False, first_board=False,
                 min_boards=0, yizi=False, breakout=0, ma_support=5,
                 ma_bull=False, pullback=False, bias_low=False,
                 rsi_low=False, strong=False, gap=False, vol_up=False,
                 cross=False, price_min=0.0, price_max=9999.0,
                 timing="", generic=False, sig="通用强势")


def _limit_pct(code):
    c = str(code)
    if c.startswith(("30", "68")):
        return 20.0
    if c.startswith(("4", "8", "92")):
        return 30.0
    return 10.0


def parse_skill(content, author=""):
    """把 Skill 正文解析成可执行的选股条件。"""
    text = content or ""
    # 实战案例多为事后描述，不参与规则解析
    body = text.split("实战案例")[0] if "实战案例" in text else text
    # 入场条件段落：关键词规则优先从这里取，避免把离场/风控条款当成入场条件
    m_entry = re.search(r"#{1,4}[^\n]*入场[^\n]*\n(.*?)(?=\n#{1,4}\s|\Z)",
                        text, re.S)
    entry = m_entry.group(1) if m_entry else body
    m_core = re.search(r"#{1,4}[^\n]*(?:核心理念|战法精髓|交易理念)[^\n]*\n"
                       r"(.*?)(?=\n#{1,4}\s|\Z)", text, re.S)
    if m_core:
        entry = entry + "\n" + m_core.group(1)
    plan = dict(_DEFAULTS)
    plan["notes"] = []
    plan["unquant"] = []
    plan["preset"] = ""

    # ① 内置游资风格
    for name, preset in _PRESETS.items():
        if name in (author + text[:800]):
            plan.update(preset)
            plan["preset"] = name
            plan["notes"].append(f"内置风格：{name}")
            break

    def _note(s):
        if s not in plan["notes"]:
            plan["notes"].append(s)

    # ② 涨幅
    pcts = re.findall(r"涨幅[^\d%]{0,8}(\d+(?:\.\d+)?)\s*[%％]", body)
    pcts = [float(x) for x in pcts if 0 < float(x) <= 9.9]
    if pcts:
        v = pcts[0]
        if re.search(r"(?:≤|不超过|不超|小于)\s*涨幅|涨幅[^\d]{0,4}(?:≤|不超过)", body):
            plan["pct_max"] = v
            _note(f"涨幅 ≤{v:g}%")
        else:
            plan["pct_min"] = v
            _note(f"涨幅 ≥{v:g}%")
    for a, b in re.findall(r"涨幅[^\d]{0,4}(\d+(?:\.\d+)?)\s*[%％]?\s*[~～\-至到]\s*(\d+(?:\.\d+)?)\s*[%％]", body):
        plan["pct_min"], plan["pct_max"] = float(a), float(b)
        _note(f"涨幅 {float(a):g}%~{float(b):g}%")

    # ③ 量比 / 放量倍数
    m = re.search(r"量比[^\d]{0,8}(\d+(?:\.\d+)?)", body)
    if m:
        plan["vr_min"] = max(plan["vr_min"], float(m.group(1)))
        _note(f"量比 ≥{float(m.group(1)):g}")
    m = re.search(r"放量[^\d]{0,6}(\d+(?:\.\d+)?)\s*倍", body)
    if m:
        plan["vr_min"] = max(plan["vr_min"], float(m.group(1)))
        _note(f"放量 ≥{float(m.group(1)):g} 倍")
    elif "放量" in body:
        plan["vr_min"] = max(plan["vr_min"], 1.5)
        _note("需放量（≥1.5 倍）")
    if "缩量回踩" in entry or ("缩量" in entry and "回踩" in entry):
        plan["vr_max"] = 1.0
        plan["pullback"] = True
        _note("缩量（≤1.0 倍）回踩")

    # ④ 换手率
    m = re.search(r"换手[^\d]{0,8}(\d+(?:\.\d+)?)\s*[%％]?", body)
    if m:
        v = float(m.group(1))
        if v <= 30:
            plan["turn_min"] = max(plan["turn_min"], v)
            _note(f"换手 ≥{v:g}%")

    # ⑤ 流通市值
    m = re.search(r"流通市值[^\d]{0,10}(\d+(?:\.\d+)?)\s*亿", body)
    if m:
        plan["mcap_min"] = float(m.group(1))
        _note(f"流通市值 ≥{float(m.group(1)):g} 亿")
    if re.search(r"小盘|小市值", body):
        plan["mcap_max"] = min(plan["mcap_max"], 120.0)
        _note("小盘股（≤120 亿）")
    if re.search(r"大盘股|大市值", body) and not m:
        plan["mcap_min"] = max(plan["mcap_min"], 150.0)
        _note("大市值（≥150 亿）")

    # ⑥ 涨停 / 首板 / 连板 / 一字
    if "首板" in entry:
        plan["zt"] = True
        plan["first_board"] = True
        _note("首板（近 5 日无涨停）")
    elif "连板" in entry or "连续涨停" in entry:
        plan["zt"] = True
        n = re.search(r"(\d+)\s*连板", entry)
        plan["min_boards"] = max(2, int(n.group(1))) if n else 2
        _note(f"连板 ≥{plan['min_boards']}")
    elif re.search(r"打板|涨停板|封板|排板", entry):
        plan["zt"] = True
        _note("涨停 / 打板")
    if re.search(r"一字板|秒板", entry):
        plan["zt"] = True
        plan["yizi"] = True
        _note("一字板 / 秒板（振幅 ≤1.2%）")
    if plan["zt"]:
        plan["pct_min"] = min(plan["pct_min"], 9.0)
        plan["pct_max"] = max(plan["pct_max"], 20.0)

    # ⑦ 突破 N 日新高 / 平台
    m = re.search(r"(?:突破|创)[^。\n]{0,8}?(\d{1,3})\s*日", entry)
    if not m:
        m = re.search(r"(?<![月年])(\d{1,3})\s*日(?:平台|新高|最高|高点)", entry)
    if m:
        n = int(m.group(1))
        if 5 <= n <= 250:
            plan["breakout"] = n
            _note(f"突破 {n} 日新高")

    # ⑧ 均线支撑 / 多头排列
    mas = [int(x) for x in re.findall(r"MA(\d{1,3})", entry)]
    mas += [int(x) for x in re.findall(r"(\d{1,3})\s*日(?:线|均线)", entry)]
    mas = [x for x in mas if 5 <= x <= 120]
    if mas:
        plan["ma_support"] = min(mas)
        _note(f"站上/回踩 MA{plan['ma_support']}")
    if "多头排列" in entry:
        plan["ma_bull"] = True
        _note("均线多头排列（MA5>MA10>MA20）")

    # ⑨ 超跌反包 / RSI
    if re.search(r"超跌|反包|乖离", entry):
        plan["bias_low"] = True
        _note("超跌（前一日 BIAS6 ≤ -6）后站回 MA5")
    if "RSI" in entry.upper():
        plan["rsi_low"] = True
        _note("RSI6 低位回升（>35）")

    # ⑩ 无法用日线量化的条件
    for kw in ("板块联动", "板块共振", "板块效应", "≥3股", "3股以上",
               "尾盘", "集合竞价", "分时", "封单", "龙虎榜", "席位",
               "消息面", "题材"):
        if kw in text and kw not in plan["unquant"]:
            plan["unquant"].append(kw)

    # ⑪ 形态关键词：没有数字也能让不同战法筛出不同股票
    if "老鸭头" in entry:
        plan["ma_support"] = max(plan["ma_support"], 60)
        plan["ma_bull"] = True
        plan["pullback"] = True
        _note("老鸭头：MA60 支撑 + 缩量回踩")
    if re.search(r"跳空|缺口", entry):
        plan["gap"] = True
        _note("跳空缺口（开盘 > 昨日最高）")
    if "金叉" in entry:
        plan["cross"] = True
        _note("均线金叉（3 日内 MA5 上穿 MA10）")
    if "地量" in entry:
        plan["vr_max"] = min(plan["vr_max"], 0.8)
        plan["pullback"] = True
        _note("地量（量 ≤0.8 倍）")
    if re.search(r"堆量|连续放量|持续放量|连续增量", entry):
        plan["vol_up"] = True
        plan["vr_min"] = max(plan["vr_min"], 1.2)
        _note("连续放量（三连增）")
    if re.search(r"平台突破|突破平台|箱体突破", entry) and not plan["breakout"]:
        plan["breakout"] = 20
        _note("突破 20 日平台")
    elif "新高" in entry and not plan["breakout"]:
        plan["breakout"] = 60
        _note("创 60 日新高")
    if re.search(r"回踩|低吸", entry) and not plan["pullback"]:
        plan["pullback"] = True
        _note("回踩支撑低吸")
    if re.search(r"龙头|强势股|领涨", entry):
        plan["strong"] = True
        _note("强势 / 龙头（涨幅 ≥5% 或 60 日新高）")
    if re.search(r"低价股|10元以下|低于10元", entry):
        plan["price_max"] = 10.0
        _note("低价股（≤10 元）")
    if re.search(r"高价股|30元以上", entry):
        plan["price_min"] = 30.0
        _note("高价股（≥30 元）")
    for kw, label in (("尾盘", "尾盘时点"), ("集合竞价", "集合竞价"),
                      ("分时", "分时形态"), ("封单", "封单强弱")):
        if kw in text and not plan["timing"]:
            plan["timing"] = label

    # ⑫ 回踩 / 超跌类战法放宽当日涨幅，避免只选强势上涨股
    if plan["pullback"] and not plan["zt"]:
        plan["pct_min"] = min(plan["pct_min"], -2.0)
        plan["pct_max"] = min(max(plan["pct_max"], 5.0), 7.0)
    if plan["bias_low"] and not plan["zt"]:
        plan["pct_min"] = min(plan["pct_min"], -8.0)
    if plan["pct_min"] > plan["pct_max"]:
        plan["pct_max"] = plan["pct_min"]

    # ⑬ 规则签名 + 是否只是通用条件
    sig = []
    if plan["zt"]:
        sig.append("首板" if plan["first_board"] else
                   (f"连板≥{plan['min_boards']}" if plan["min_boards"] > 1
                    else "涨停"))
    if plan["breakout"]:
        sig.append(f"突破{plan['breakout']}日")
    if plan["pullback"]:
        sig.append("缩量回踩")
    if plan["bias_low"]:
        sig.append("超跌反包")
    if plan["ma_bull"]:
        sig.append("多头排列")
    if plan["ma_support"] != 5:
        sig.append(f"MA{plan['ma_support']}")
    if plan["strong"]:
        sig.append("强势龙头")
    if plan["gap"]:
        sig.append("跳空")
    if plan["vol_up"]:
        sig.append("连续放量")
    if plan["cross"]:
        sig.append("金叉")
    if plan["rsi_low"]:
        sig.append("RSI回升")
    if plan["price_max"] < 9999:
        sig.append(f"≤{plan['price_max']:g}元")
    if plan["price_min"] > 0:
        sig.append(f"≥{plan['price_min']:g}元")
    sig.append(f"涨幅{plan['pct_min']:g}~{plan['pct_max']:g}%")
    sig.append(f"量比≥{plan['vr_min']:g}")
    plan["sig"] = " · ".join(sig)
    plan["generic"] = not any((
        plan["preset"], plan["zt"], plan["breakout"], plan["pullback"],
        plan["bias_low"], plan["ma_bull"], plan["strong"], plan["gap"],
        plan["vol_up"], plan["cross"], plan["rsi_low"],
        plan["ma_support"] != 5, plan["vr_min"] > 1.5,
        plan["pct_min"] > 3, plan["turn_min"] > 2,
        plan["mcap_min"] > 15, plan["mcap_max"] < 2000,
        plan["price_max"] < 9999, plan["price_min"] > 0))
    return plan


# ═════════════════════ 形态判定 ═════════════════════
def _ma(closes, i, n):
    if i + 1 < n:
        return 0.0
    return float(closes.iloc[i - n + 1:i + 1].mean())


def _rsi6(closes, i):
    if i < 7:
        return 50.0
    diff = closes.diff()
    up = diff.clip(lower=0).rolling(6).mean().iloc[i]
    dn = (-diff.clip(upper=0)).rolling(6).mean().iloc[i]
    if dn <= 0:
        return 100.0
    return float(100 - 100 / (1 + up / dn))


def _is_zt(df, i, code):
    if i < 1:
        return False
    c, p = float(df["close"].iloc[i]), float(df["close"].iloc[i - 1])
    if p <= 0:
        return False
    return (c / p - 1) * 100 >= _limit_pct(code) * 0.97


def _check(df, i, code, plan):
    """返回 (命中数, 条件数, 指标 dict, 各条件结果 list)。"""
    closes = df["close"]
    c = float(closes.iloc[i])
    pct = (c / float(closes.iloc[i - 1]) - 1) * 100 if i else 0.0
    base = float(df["volume"].iloc[i - 5:i].mean()) if i >= 5 else 0.0
    vr = float(df["volume"].iloc[i]) / base if base > 0 else 0.0
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("涨幅", plan["pct_min"] <= pct <= plan["pct_max"],
        f"{pct:+.1f}%（要求 {plan['pct_min']:g}~{plan['pct_max']:g}%）")
    if plan["vr_min"] > 0:
        add("量能", vr >= plan["vr_min"], f"{vr:.2f} 倍")
    if plan["turn_max"] < 90:
        turn = _f(df.attrs.get("turn"), 0.0)
        add("换手", plan["turn_min"] <= turn <= plan["turn_max"],
            f"{turn:.1f}%")
    if plan["zt"]:
        zt = _is_zt(df, i, code)
        add("涨停", zt, "涨停" if zt else "未涨停")
        if plan["first_board"]:
            prev = [_is_zt(df, k, code) for k in range(max(1, i - 5), i)]
            add("首板", zt and not any(prev), "近 5 日无涨停" if not any(prev)
                else "近 5 日已有涨停")
        if plan["min_boards"] > 1:
            n, k = 0, i
            while k >= 1 and _is_zt(df, k, code):
                n += 1
                k -= 1
            add("连板", n >= plan["min_boards"], f"{n} 连板")
        if plan["yizi"]:
            amp = ((float(df["high"].iloc[i]) - float(df["low"].iloc[i]))
                   / float(closes.iloc[i - 1]) * 100)
            add("一字", zt and amp <= 1.2, f"振幅 {amp:.1f}%")
    if plan["breakout"] >= 5:
        n = plan["breakout"]
        hi = float(df["high"].iloc[max(0, i - n):i].max())
        add(f"突破{n}日", c > hi, f"前高 {hi:.2f}")
    ma_s = plan["ma_support"]
    if ma_s >= 5:
        mv = _ma(closes, i, ma_s)
        add(f"MA{ma_s}", mv > 0 and c >= mv * 0.98,
            f"{c:.2f} vs {mv:.2f}")
    if plan["ma_bull"]:
        m5, m10, m20 = (_ma(closes, i, 5), _ma(closes, i, 10),
                        _ma(closes, i, 20))
        add("多头排列", m5 > m10 > m20 > 0, f"{m5:.1f}/{m10:.1f}/{m20:.1f}")
    if plan["pullback"]:
        m5, m10 = _ma(closes, i, 5), _ma(closes, i, 10)
        add("缩量回踩", vr <= plan["vr_max"] and c >= m10 * 0.97
            and c <= m5 * 1.03, f"{vr:.2f} 倍 / MA10 {m10:.2f}")
    if plan["bias_low"]:
        pm6 = _ma(closes, i - 1, 6)
        prev_bias = ((float(closes.iloc[i - 1]) - pm6) / pm6 * 100
                     if pm6 else 0)
        add("超跌反包", prev_bias <= -6 and c >= _ma(closes, i, 5) * 0.98,
            f"前日 BIAS6 {prev_bias:+.1f}%")
    if plan["rsi_low"]:
        r = _rsi6(closes, i)
        add("RSI回升", r > 35, f"RSI6 {r:.0f}")
    if plan["gap"]:
        ph = float(df["high"].iloc[i - 1])
        add("跳空", float(df["open"].iloc[i]) > ph,
            f"开盘 {float(df['open'].iloc[i]):.2f} / 昨高 {ph:.2f}")
    if plan["vol_up"]:
        v = df["volume"]
        add("连续放量", float(v.iloc[i]) > float(v.iloc[i - 1])
            > float(v.iloc[i - 2]), "三连增")
    if plan["cross"]:
        m5, m10 = _ma(closes, i, 5), _ma(closes, i, 10)
        m5p, m10p = _ma(closes, i - 2, 5), _ma(closes, i - 2, 10)
        add("金叉", m5 > m10 and m5p <= m10p, "MA5 上穿 MA10")
    if plan["strong"]:
        hi60 = float(df["high"].iloc[max(0, i - 60):i + 1].max())
        add("强势", pct >= 5.0 or c >= hi60 * 0.99, f"{pct:+.1f}%")
    if plan["price_max"] < 9999 or plan["price_min"] > 0:
        add("股价", plan["price_min"] <= c <= plan["price_max"],
            f"{c:.2f} 元")

    ok = sum(1 for x in checks if x["ok"])
    ind = {"pct": pct, "vr": vr,
           "dev60": (c / float(df["high"].iloc[max(0, i - 60):i + 1].max())
                     - 1) * 100 if c else 0}
    return ok, len(checks), ind, checks


def scan(plan, log=None, max_n=_MAX_PICK):
    def _log(m):
        if log:
            try:
                log(m)
            except Exception:
                pass

    _log("📥 拉取全市场快照…")
    df = spot_all(_log)
    df = df[(~df["name"].str.contains("ST|退", regex=True))
            & (~df["code"].str.startswith(("4", "8", "9")))
            & (df["pct"] >= plan["pct_min"])
            & (df["pct"] <= max(plan["pct_max"], 20.0 if plan["zt"] else plan["pct_max"]))
            & (df["vr_spot"] >= plan["vr_min"] * 0.8)
            & (df["turn"] >= max(1.0, plan["turn_min"] * 0.7))
            & (df["mcap"] >= plan["mcap_min"] * 0.8)
            & (df["mcap"] <= plan["mcap_max"])
            & (df["price"] >= plan.get("price_min", 0.0))
            & (df["price"] <= plan.get("price_max", 9999.0))]
    if df.empty:
        return {"rows": [], "info": "今日没有进入初筛的个股（条件过严可放宽 Skill）",
                "stats": {"n": 0}}
    if plan["zt"] or plan["strong"] or plan["breakout"]:
        df = df.sort_values("pct", ascending=False)
    else:
        df = df.sort_values("vr_spot", ascending=False)
    df = df.head(max_n)
    _log(f"🎯 初筛 {len(df)} 只进入精算…")

    rows, done = [], 0
    with ThreadPoolExecutor(max_workers=_WORKERS) as ex:
        futs = {ex.submit(_verify, r, plan): r for _, r in df.iterrows()}
        for fu in as_completed(futs):
            r = futs[fu]
            done += 1
            if done % 15 == 0:
                _log(f"   …精算进度 {done}/{len(futs)}")
            try:
                m = fu.result()
            except Exception as e:
                print(f"[游资Skill] {r['code']} 取数失败: {e}", flush=True)
                continue
            if not m:
                continue
            rows.append({"code": r["code"], "name": r["name"],
                         "pct": round(_f(r["pct"]), 2),
                         "turn": round(_f(r["turn"]), 1),
                         "mcap": round(_f(r["mcap"]), 1), **m})
    rows.sort(key=lambda x: (x["score"], x["hit"]), reverse=True)
    _log(f"✅ 完成：{len(rows)} 只符合该 Skill")
    return {"rows": rows, "info": "", "stats": {"n": len(rows)}}


def _verify(row, plan):
    df = _daily(row["code"])
    if df is None or len(df) < 140:
        return None
    df.attrs["turn"] = _f(row.get("turn"), 0.0)
    i = len(df) - 1
    ok, total, ind, checks = _check(df, i, row["code"], plan)
    if total <= 0 or ok < max(1, int(total * 0.6)):
        return None
    score = 40.0 + 60.0 * ok / total
    score += min(8.0, max(0.0, ind["vr"] - plan["vr_min"]) * 4)
    plan_txt = ("✅ 符合 Skill · 可关注"
                if ok == total else f"⏳ 命中 {ok}/{total} · 观察")
    return {"vr": round(ind["vr"], 2), "dev60": round(ind["dev60"], 1),
            "hit": ok, "total": total,
            "score": round(min(100.0, score), 1),
            "miss": "、".join(x["name"] for x in checks if not x["ok"]) or "—",
            "plan": plan_txt,
            "price": round(float(df["close"].iloc[i]), 2)}


# ═════════════════════ 窗口 ═════════════════════
class SkillScanPanel:
    def __init__(self, parent):
        self.win = tk.Toplevel(parent)
        self.win.title("🎯 游资Skill选股")
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.geometry("1600x950")
        self.win.configure(bg="#0b1220")
        self.q = queue.Queue()
        self._closed = False
        self.busy = False
        self.rows = []
        self.skills = []
        self.cur = None
        self._build()
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._poll()
        self._load_skills()

    # ── 界面 ──
    def _build(self):
        bar = tk.Frame(self.win, bg="#132033")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🎯 游资Skill选股", bg="#132033", fg="#ffd54f",
                 font=("", 15, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        tk.Label(bar, text="选择 Skill", bg="#132033", fg="#cfd8dc",
                 font=("", 11)).pack(side=tk.LEFT, padx=(6, 2))
        self.skill_var = tk.StringVar(value="")
        self.cb = ttk.Combobox(bar, textvariable=self.skill_var, width=52,
                               state="readonly", values=[])
        self.cb.pack(side=tk.LEFT, padx=4)
        self.cb.bind("<<ComboboxSelected>>", lambda e: self._show_skill())
        tk.Button(bar, text="🔄", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12),
                  command=self._load_skills).pack(side=tk.LEFT, padx=4)
        self.btn_scan = tk.Button(bar, text="🎯 执行选股", bg="#00695C",
                                  fg="white", relief=tk.FLAT,
                                  font=("", 11, "bold"), command=self._scan)
        self.btn_scan.pack(side=tk.LEFT, padx=8)
        tk.Button(bar, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=self.close).pack(side=tk.RIGHT, padx=8)
        self.lbl_status = tk.Label(bar, text="", bg="#132033", fg="#8b949e",
                                   font=("", 10), anchor="e")
        self.lbl_status.pack(side=tk.RIGHT, padx=8)

        pw = tk.PanedWindow(self.win, orient=tk.HORIZONTAL, sashwidth=6,
                            bg="#0b1220", bd=0)
        pw.pack(fill=tk.BOTH, expand=True)

        left = tk.Frame(pw, bg="#0d1117")
        pw.add(left, minsize=460)
        tk.Label(left, text="🧠 图形化逻辑", bg="#0d1117", fg="#ffd54f",
                 font=("", 12, "bold"), anchor="w").pack(
            fill=tk.X, padx=8, pady=(8, 2))
        cv_box = tk.Frame(left, bg="#0b1220")
        cv_box.pack(fill=tk.BOTH, expand=True, padx=6)
        self.cv = tk.Canvas(cv_box, bg="#0b1220", highlightthickness=0)
        csb = ttk.Scrollbar(cv_box, orient="vertical",
                            command=self.cv.yview)
        hsb = ttk.Scrollbar(left, orient="horizontal", command=self.cv.xview)
        self.cv.configure(yscrollcommand=csb.set, xscrollcommand=hsb.set)
        csb.pack(side=tk.RIGHT, fill=tk.Y)
        self.cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        hsb.pack(fill=tk.X, padx=6)
        self.cv.bind("<Double-1>", lambda e: self._open_full_graph())
        self.cv.bind("<Configure>", lambda e: self._draw_graph())

        tk.Label(left, text="📖 说明 / 识别到的选股条件", bg="#0d1117",
                 fg="#4fc3f7", font=("", 12, "bold"), anchor="w").pack(
            fill=tk.X, padx=8, pady=(6, 2))
        self.txt = tk.Text(left, height=11, wrap=tk.WORD, bg="#0d1117",
                           fg="#cfd8dc", font=("PingFang SC", 11),
                           bd=0, padx=8, pady=4)
        self.txt.pack(fill=tk.X, padx=6, pady=(0, 6))
        self.txt.config(state=tk.DISABLED)

        right = tk.Frame(pw, bg="#0b1220")
        pw.add(right, minsize=820)
        self.lbl_stats = tk.Label(
            right, text="选择 Skill 后点「🎯 执行选股」",
            bg="#0b1220", fg="#4fc3f7", font=("", 12, "bold"),
            anchor="w", justify=tk.LEFT)
        self.lbl_stats.pack(fill=tk.X, padx=8, pady=(6, 2))
        cols = ("code", "name", "price", "pct", "vr", "turn", "mcap",
                "dev60", "hit", "miss", "score", "plan")
        heads = ("代码", "名称", "现价", "涨幅%", "量比", "换手%",
                 "流通市值", "距60日高", "命中", "未满足", "评分", "建议")
        widths = (62, 88, 62, 58, 52, 54, 70, 70, 54, 150, 50, 170)
        self.tv = ttk.Treeview(right, columns=cols, show="headings")
        for c, t, w in zip(cols, heads, widths):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        self.tv.tag_configure("hot", foreground="#c62828")
        self.tv.tag_configure("mid", foreground="#e65100")
        sb = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv.pack(fill=tk.BOTH, expand=True, padx=4)
        self.tv.bind("<Double-1>", self._open_kline)

        self.log_txt = tk.Text(self.win, height=4, wrap=tk.WORD,
                               bg="#111a26", fg="#cfd8dc", font=("", 10),
                               bd=0)
        self.log_txt.pack(fill=tk.X, padx=6, pady=(0, 6))
        self.log_txt.config(state=tk.DISABLED)

    # ── 基础设施 ──
    def _post(self, cb):
        self.q.put(cb)

    def _poll(self):
        if self._closed:
            return
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            traceback.print_exc()
        if not self._closed:
            self.win.after(120, self._poll)

    def _log(self, msg):
        try:
            self.log_txt.config(state=tk.NORMAL)
            self.log_txt.insert(tk.END, msg + "\n")
            self.log_txt.see(tk.END)
            self.log_txt.config(state=tk.DISABLED)
        except Exception:
            pass

    def _set_status(self, msg):
        try:
            self.lbl_status.config(text=msg)
        except Exception:
            pass

    # ── Skill ──
    def _load_skills(self):
        self.skills = list_skills()
        labels = []
        for sid, author, content in self.skills:
            plan = parse_skill(content, author)
            mark = "⚠" if plan["generic"] else "✅"
            labels.append(f"{mark} {author}｜{skill_title(content, author)}")
        self.cb["values"] = labels
        if labels:
            self.cb.current(0)
            self._show_skill()
            self._set_status(f"共 {len(labels)} 个 Skill")
        else:
            self.skill_var.set("")
            self._set_status("暂无已提取 Skill")
            self._show_text("⚠ 暂无「游资」范围的 Skill。\n"
                            "请到主界面「祖训·游资」导入文章并提取 Skill 后再用。")

    def _show_text(self, s):
        self.txt.config(state=tk.NORMAL)
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", s)
        self.txt.config(state=tk.DISABLED)

    def _show_skill(self):
        idx = self.cb.current()
        if idx < 0 or idx >= len(self.skills):
            return
        sid, author, content = self.skills[idx]
        self.cur = {"id": sid, "author": author, "content": content}
        self._plot_skill()
        plan = parse_skill(content, author)
        lines = [f"🧩 已解析条件（{author}）"]
        if plan["preset"]:
            lines.append(f"· 内置游资风格：{plan['preset']}")
        for n in plan["notes"]:
            lines.append(f"· {n}")
        if not plan["notes"]:
            lines.append("· 未识别到明确阈值，按通用强势条件"
                         "（涨幅≥3%、量比≥1.5、站上 MA5）")
        if plan["unquant"]:
            lines.append("· 需人工确认：" + "、".join(plan["unquant"]))
        if plan["timing"]:
            lines.append(f"· 盘中时点条件（{plan['timing']}）按日线近似")
        lines.append(f"🎯 规则签名：{plan['sig']}")
        if plan["generic"]:
            lines.append("⚠ 该 Skill 未识别到具体战法条件"
                         "（多为书籍介绍/理论内容），只能按通用强势条件"
                         "筛选，结果会与其他 Skill 接近；"
                         "建议选择含具体买卖点的战法类 Skill。")
        lines.append("")
        lines.append("📖 Skill 摘要：")
        body = "\n".join(ln for ln in content.splitlines()
                         if ln.strip())[:900]
        lines.append(body)
        self._show_text("\n".join(lines))

    def _plot_skill(self):
        self.cv.delete("all")
        self._draw_graph()

    def _draw_graph(self):
        if not getattr(self, "cur", None):
            return
        try:
            from ui.hotmoney_kline import _md_tree, _mind_tree_draw
            cv = self.cv
            cv.delete("all")
            W = max(420, cv.winfo_width())
            H = max(260, cv.winfo_height())
            root = _md_tree(self.cur["content"].splitlines(),
                            "Skill 逻辑")
            _mind_tree_draw(cv, root, W, H, 10,
                            max(190, int(W / 3.2)), 30, 8, 14)
            cv.configure(scrollregion=cv.bbox("all") or (0, 0, W, H))
        except Exception:
            traceback.print_exc()

    def _open_full_graph(self):
        if not getattr(self, "cur", None):
            return
        try:
            from ui.hotmoney_kline import _md_tree, _mind_tree_draw
            win = tk.Toplevel(self.win)
            win.title("🧠 Skill 图形化逻辑（双击放大）")
            try:
                win.state("zoomed")
            except Exception:
                win.geometry("1500x900")
            win.configure(bg="#0b1220")
            cv = tk.Canvas(win, bg="#0b1220", highlightthickness=0)
            vs = ttk.Scrollbar(win, orient="vertical", command=cv.yview)
            hs = ttk.Scrollbar(win, orient="horizontal", command=cv.xview)
            cv.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
            vs.pack(side=tk.RIGHT, fill=tk.Y)
            hs.pack(side=tk.BOTTOM, fill=tk.X)
            cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            win.update_idletasks()
            W, H = win.winfo_width(), win.winfo_height()
            root = _md_tree(self.cur["content"].splitlines(), "Skill 逻辑")
            _mind_tree_draw(cv, root, W - 30, H - 30, 12,
                            max(240, int(W / 3.2)), 40, 10, 18)
            cv.configure(scrollregion=cv.bbox("all") or (0, 0, W, H))
        except Exception as e:
            self._log(f"图形化失败：{e}")

    # ── 选股 ──
    def _scan(self):
        if not self.cur:
            self._set_status("请先选择 Skill")
            return
        if self.busy:
            return
        plan = parse_skill(self.cur["content"], self.cur["author"])
        title = skill_title(self.cur["content"], self.cur["author"])
        self._log(f"\n🎯 执行 Skill：《{title}》")
        self._log(f"   规则：{plan['sig']}")
        self._log("   条件：" + ("；".join(plan["notes"]) or "通用强势条件"))
        if plan["generic"]:
            self._log("   ⚠ 未识别到该 Skill 的具体战法，本次为通用强势筛选")
        self._set_status("正在扫描…")
        self.tv.delete(*self.tv.get_children())
        self.lbl_stats.config(text="正在按 Skill 规则扫描全市场…")

        def job():
            return scan(plan, log=lambda m: self._post(
                lambda mm=m: self._log(mm)))

        def done(res):
            if isinstance(res, dict) and res.get("err"):
                self._log(f"❌ 扫描失败：{res['err']}")
                self._set_status("扫描失败")
                return
            rows = res.get("rows") or []
            self.rows = rows
            self.tv.delete(*self.tv.get_children())
            for r in rows:
                tag = ("hot" if r["score"] >= 85 else
                       "mid" if r["score"] >= 70 else "")
                self.tv.insert("", tk.END, iid=r["code"], tags=(tag,),
                               values=(r["code"], r["name"], r["price"],
                                       f"{r['pct']:+.2f}",
                                       f"{r['vr']:.2f}", f"{r['turn']:.1f}",
                                       f"{r['mcap']:.0f}亿",
                                       f"{r['dev60']:+.1f}%",
                                       f"{r['hit']}/{r['total']}",
                                       r["miss"], f"{r['score']:.0f}",
                                       r["plan"]))
            if rows:
                avg = sum(x["score"] for x in rows) / len(rows)
                full = sum(1 for x in rows if x["hit"] == x["total"])
                warn = ("⚠ 该 Skill 无可量化战法，以上为通用强势筛选 · "
                        if plan.get("generic") else "")
                self.lbl_stats.config(text=(
                    f"{warn}《{title}》｜规则：{plan['sig']}｜"
                    f"命中 {len(rows)} 只 · 完全符合 {full} 只 · "
                    f"平均评分 {avg:.0f} · 双击看 K 线"))
            else:
                self.lbl_stats.config(text=(
                    f"《{title}》｜规则：{plan['sig']}｜"
                    + (res.get("info") or "今日没有符合该 Skill 的个股")))
            self._set_status(f"完成 · {len(rows)} 只")

        self.busy = True
        self.btn_scan.config(state=tk.DISABLED)

        def worker():
            try:
                res = job()
            except Exception as e:
                traceback.print_exc()
                res = {"err": str(e)}
            self._post(lambda: self._finish(res, done))

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, res, done):
        self.busy = False
        try:
            self.btn_scan.config(state=tk.NORMAL)
        except Exception:
            pass
        done(res)

    def _open_kline(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        code = sel[0]
        name = next((r["name"] for r in self.rows if r["code"] == code),
                    code)
        try:
            from ui.high_low_swing import _quick_open_daily_kline
            _quick_open_daily_kline(self.win, code, name)
        except Exception as e:
            self._log(f"打开K线失败：{e}")

    def close(self):
        self._closed = True
        try:
            self.win.destroy()
        except Exception:
            pass


_INST = {}


def show_skill_scan_dialog(parent):
    old = _INST.get("win")
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            old.win.focus_force()
            return old
    except Exception:
        pass
    inst = SkillScanPanel(parent)
    _INST["win"] = inst
    return inst
