# -*- coding: utf-8 -*-
"""🫧 洗盘分析 —— 特征标注 + 逻辑说明 + 结合指数与情绪周期

入口：工具 Tab →「🫧 洗盘」

做三件事：
    ① 自动判定环境项（指数位置/缩量/跌停家数/红盘比例），实时打分
    ② 人工勾选手法特征（长下影、尾盘拉回、龙头断板但板块活…）
    ③ 输出「洗盘概率 / 出货风险」结论 + 仓位纪律（游资“校长”体系）

数据：新浪全市场涨跌家数（stock_breadth）+ 上证日线（fetch_kline），
全部在后台线程拉取，失败时按“数据缺失”降级，不影响窗口打开。
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

try:
    from quant.live_sources import fetch_kline, stock_breadth
except ImportError:                                    # 兼容直接运行脚本
    from src.quant.live_sources import fetch_kline, stock_breadth

BG = "#0f1620"
CARD = "#16202c"
FG = "#e6edf3"
DIM = "#90a4ae"
BLUE = "#4fc3f7"
RED = "#ef5350"
GREEN = "#66bb6a"
GOLD = "#ffca28"

# 人工勾选的手法特征（每项 8 分）
MANUAL_FEATS = [
    ("长下影线（盘中急跌被买回）", "尾盘收在当日高位，说明下方有承接"),
    ("跌破 5/10 日线后当日快速收回", "假破位是洗盘最典型的手法"),
    ("尾盘 30 分钟放量拉回", "尾盘承接 = 主力不愿丢筹码"),
    ("龙头断板，但同板块多数仍红盘", "只杀龙头不杀板块 → 洗而非出"),
    ("跌停家数没有增加", "亏钱效应未扩散，情绪没坏"),
    ("成交量萎缩到 5 日均量 85% 以下", "缩量回调是洗盘，放量下跌是出货"),
    ("次日重新放量站回关键均线", "洗盘结束的确认信号"),
    ("情绪温度仍在 40~70 的均衡区", "情绪没进入退潮，洗盘才有意义"),
]

LOGIC_TEXT = """【一、洗盘到底是什么】

洗盘 = 主力在拉升途中，用急跌/横盘/假破位把不坚定的浮筹赶走，
     降低后续拉升的抛压。它的目的不是出货，而是换手。

判断的核心只有一句话：
    「跌，是为了更好地涨；所以跌的时候，钱不能真跑。」

────────────────────────────────
二、洗盘 vs 出货：四个维度对照
────────────────────────────────
1) 量能
   洗盘：缩量下跌（恐慌盘卖出，主力不接也不砸）
   出货：放量下跌（主力借反弹派发，越跌量越大）
2) 位置
   洗盘：发生在涨幅中段、均线多头排列、离前高不远
   出货：发生在累计涨幅巨大、高位滞涨、跌破中期均线后
3) 时间
   洗盘：3~8 个交易日，快速砸快速收
   出货：拖很久，反弹一波比一波弱
4) 情绪
   洗盘：涨停家数不减、跌停家数不增、赚钱效应还在
   出货：涨停锐减、跌停扩散、昨日涨停股集体低开

────────────────────────────────
三、和指数、情绪周期怎么结合
────────────────────────────────
· 指数在 MA20 上方、5 日回调 <3%：属于强趋势中的正常回踩，洗盘概率高
· 指数跌破 MA20 且成交额放大：先按出货处理，别急着“抄洗盘”
· 情绪温度 40~70（均衡/修复）：洗盘最容易成功，因为还有资金愿意接
· 情绪温度 <30（退潮/冰点）：所谓“洗盘”多半是下跌中继，
  退潮期越赌“到底了”亏得越狠——等待比抄底更重要
· 情绪温度 >80（过热）：急跌往往是真出货，先减仓再谈洗盘

────────────────────────────────
四、操作纪律（游资“校长”仓位体系）
────────────────────────────────
· 洗盘未经确认（未放量收回关键均线）前，只用 1/3 试错仓
· 单笔亏损上限 2% 账户；止损距离 8% → 单笔仓位 ≈ 25%
· 账户回撤触及 3% → 仓位减半，停止开新仓
· 连续 3 笔止损 → 降一档，次日只观察
· 不用杠杆、不摊平亏损单：方向错了，频繁操作只会加速亏损

────────────────────────────────
五、一句话结论
────────────────────────────────
会冲的是聪明人，会停的才是活得久的人。
洗盘能不能拿住，取决于仓位能不能让你睡得着；
仓位轻，急跌只是小伤；仓位重，洗盘也会变成灾难。
"""


VOL_RULES = """【成交量怎么判断洗盘结束】

核心一句话：缩量到极致后重新放量。
洗盘过程中量能持续萎缩，说明浮筹被清洗得差不多了；
一旦放量向上突破洗盘区间上沿，才算洗盘结束、资金重新进场。

────────────────────────────────
① 洗盘期间看「缩量」
────────────────────────────────
箱体、下降三角形、收敛三角形洗盘时，成交量应逐步萎缩，
K 线实体小、阴阳相间、不出现连续大阴线。
如果下跌过程中反而放量 → 说明是真出货，不是洗盘。

────────────────────────────────
② 缩量到地量是前提
────────────────────────────────
量能萎缩到近期最低水平（地量）＝ 抛压基本释放完，
是洗盘接近尾声的信号；但地量本身不等于结束，只是必要条件。

────────────────────────────────
③ 突破时看「放量」
────────────────────────────────
股价向上突破洗盘区间压力线（箱体上沿 / 三角形上边）时，
成交量要明显放大：通常要求突破当日量能大于前几日均量，且站稳不回落。
缩量突破多为假突破。

────────────────────────────────
④ 量价配合验证
────────────────────────────────
突破后回踩不破压力线、回踩时缩量，再放量上攻——
「放量突破 → 缩量回踩 → 再放量」的节奏可靠性更高。

────────────────────────────────
⑤ 形态与趋势前提
────────────────────────────────
必须先确认处于上升趋势、结构未破位。
下降趋势中的底部震荡，缩量、放量都不算洗盘结束，
那是建仓或复杂震荡。

────────────────────────────────
⑥ 边界提醒
────────────────────────────────
· 收敛三角形最隐蔽：末端放量既可能向上突破，也可能是主力借震荡出货；
  此时单看量能容易误判，要结合是否跌破下轨、是否出现连续大阴线一起判断。
· 也有观点认为「所谓洗盘常是主力边拉边出做 T」——
  量能信号只是概率工具，不能当成确定结论。

────────────────────────────────
⑦ 放量突破后怎么设止损
────────────────────────────────
· 止损位：突破日最低点，或箱体上沿下方 1%~2%（两者取更近的）
· 单笔亏损 ≤ 账户 2%，仓位 = 账户 × 2% ÷ 止损距离%
· 跌破上沿且放量 = 突破失败，无条件离场，不摊平
"""

PATTERNS = [
    ("箱体整理", "量能逐级萎缩、K 线实体小、阴阳相间",
     "放量突破上沿（量 > 前5日均量×1.3）并站稳",
     "缩量突破 / 冲高回落收在上沿下方"),
    ("下降三角形", "反抽量能递减、下轨附近缩量",
     "放量突破上边，回踩不破上边",
     "跌破下轨且放量（转下跌）"),
    ("收敛三角形", "末端量能极度萎缩（最隐蔽）",
     "向上放量突破上边，量价同步",
     "借震荡出货：跌破下轨 + 连续大阴"),
    ("旗形 / 上升旗", "旗面缩量、旗杆放量",
     "放量突破旗面上沿，回踩缩量不破",
     "跌破旗面下沿，量能放大"),
]


def _vol_metrics(rows):
    """量能三步判定：缩量 → 地量 → 放量突破（含趋势前提与回踩验证）"""
    if not rows or len(rows) < 40:
        return {}
    closes = [r["close"] for r in rows]
    vols = [float(r["volume"] or 0) for r in rows]
    last, v_last = closes[-1], vols[-1]
    base5 = sum(vols[-6:-1]) / 5.0 if len(vols) >= 6 else v_last
    v5 = sum(vols[-5:]) / 5.0
    v20 = sum(vols[-20:]) / 20.0
    v60 = sum(vols[-60:]) / 60.0 if len(vols) >= 60 else v20
    ma20 = sum(closes[-20:]) / 20.0
    ma60 = sum(closes[-60:]) / 60.0 if len(closes) >= 60 else ma20
    ma20_prev = sum(closes[-25:-5]) / 20.0
    trend_ok = last > ma60 and ma20 >= ma20_prev

    shrink_ratio = v5 / v20 if v20 else 1.0
    shrink_ok = shrink_ratio <= 0.90

    dry_ratio = min(vols[-10:]) / v60 if v60 else 1.0
    dry_ok = dry_ratio <= 0.60

    upper = max(closes[-21:-1])
    vol_mult = v_last / base5 if base5 else 1.0
    break_up = last >= upper * 1.002
    break_ok = break_up and vol_mult >= 1.30
    fake = break_up and vol_mult < 1.00
    retest_ok = (last >= upper * 0.995) and (vol_mult <= 0.95)
    dump_risk = (last < ma20) and vol_mult >= 1.30

    if not trend_ok:
        concl = ("❌ 不是上升趋势 / 结构已破位：这里的缩量与放量都不算洗盘结束，"
                 "先当反弹或建仓震荡处理")
        color = RED
    elif break_ok:
        concl = (f"✅ 放量突破洗盘区间上沿（量比 {vol_mult:.2f}）→ "
                 f"洗盘结束，资金重新进场")
        color = GREEN
    elif fake:
        concl = (f"⚠️ 缩量突破（量比 {vol_mult:.2f}）→ 多为假突破，"
                 f"等放量站稳上沿再确认")
        color = GOLD
    elif dump_risk:
        concl = (f"❌ 下跌过程中放量（量比 {vol_mult:.2f}）→ 更像真出货，不是洗盘")
        color = RED
    elif dry_ok and not break_up:
        concl = ("⏳ 已出现地量：抛压释放接近尾声；但地量只是必要条件，"
                 "等放量突破上沿才算结束")
        color = GOLD
    else:
        concl = "🫧 仍在洗盘区间内：量能未到极致，继续等放量突破信号"
        color = DIM

    return {
        "trend": trend_ok,
        "steps": {
            "shrink": (shrink_ok,
                       f"近5日均量/近20日均量 = {shrink_ratio:.2f}"
                       f"（≤0.90 为缩量）"),
            "dry": (dry_ok,
                    f"近10日最低量/近60日均量 = {dry_ratio:.2f}"
                    f"（≤0.60 为地量）"),
            "break": (break_ok or fake,
                      f"收盘 {last:.2f} vs 箱体上沿 {upper:.2f}"
                      f"（{'已突破' if break_up else '未突破'}）· "
                      f"当日量比 {vol_mult:.2f}（≥1.30 才算放量）"),
            "retest": (retest_ok,
                       f"现价距上沿 {(last / upper - 1) * 100:+.2f}% · "
                       f"当日量/前5日均量 {vol_mult:.2f}"
                       f"（回踩缩量 ≤0.95 为健康）"),
        },
        "concl": concl,
        "color": color,
    }


def _market():
    """拉取指数与全市场情绪数据（失败返回空 dict 的对应字段）"""
    out = {}
    try:
        rows = fetch_kline("sh000001", 240, 90) or []
        closes = [r["close"] for r in rows]
        vols = [r["volume"] for r in rows]
        if len(closes) >= 21:
            ma20 = sum(closes[-20:]) / 20.0
            ma5 = sum(closes[-5:]) / 5.0
            out["last"] = closes[-1]
            out["ma20"] = ma20
            out["ma5"] = ma5
            out["above20"] = closes[-1] >= ma20
            out["pct5"] = (closes[-1] / closes[-6] - 1) * 100
            out["pct1"] = (closes[-1] / closes[-2] - 1) * 100
            if len(vols) >= 6:
                base = sum(vols[-6:-1]) / 5.0
                out["vol_ratio"] = vols[-1] / base if base else 1.0
    except Exception as e:  # noqa: BLE001
        print(f"[洗盘] 指数数据失败: {e}", flush=True)
    try:
        b = stock_breadth() or {}
        if b and not b.get("error"):
            out.update({
                "up": b.get("up"), "dn": b.get("dn"),
                "red_pct": b.get("red_pct"),
                "limit_up": b.get("limit_up"),
                "limit_dn": b.get("limit_dn"),
                "amount": b.get("amount_total"),
                "median_pct": b.get("median_pct"),
                "ts": b.get("ts"),
            })
    except Exception as e:  # noqa: BLE001
        print(f"[洗盘] 情绪数据失败: {e}", flush=True)
    # 简化情绪温度（0~100）：红盘比例 60% + 涨停/跌停结构 40%
    if out.get("red_pct") is not None:
        lu, ld = out.get("limit_up") or 0, out.get("limit_dn") or 0
        struct = max(0.0, min(100.0, 50 + (lu - ld * 2) * 1.2))
        out["temp"] = out["red_pct"] * 0.6 + struct * 0.4
    return out


def show_washout_dialog(parent):
    """打开洗盘分析窗口"""
    win = tk.Toplevel(parent)
    win.title("🫧 洗盘分析 · 特征 / 逻辑 / 指数与情绪")
    win.geometry("1080x760+120+60")
    win.configure(bg=BG)
    win.attributes("-topmost", False)

    head = tk.Frame(win, bg="#0b1723")
    head.pack(fill=tk.X)
    lb_big = tk.Label(head, text="🫧 洗盘概率：--", bg="#0b1723", fg=GOLD,
                      font=("", 20, "bold"))
    lb_big.pack(side=tk.LEFT, padx=12, pady=8)
    lb_sub = tk.Label(head, text="正在读取指数与情绪…", bg="#0b1723",
                      fg=DIM, font=("", 11))
    lb_sub.pack(side=tk.LEFT, padx=6)

    body = tk.Frame(win, bg=BG)
    body.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
    body.columnconfigure(0, weight=3, uniform="c")
    body.columnconfigure(1, weight=4, uniform="c")
    body.rowconfigure(0, weight=1)

    # ── 左：特征勾选 ──
    left = tk.LabelFrame(body, text=" ✅ 特征标注（勾选命中项）", bg=CARD,
                         fg=BLUE, font=("", 12, "bold"), bd=1, relief="solid")
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

    env_box = tk.Frame(left, bg=CARD)
    env_box.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(env_box, text="自动判定（指数 / 量能 / 情绪）", bg=CARD, fg=GOLD,
             font=("", 12, "bold"), anchor="w").pack(fill=tk.X)
    env_labels = {}
    for k in ("指数", "均线", "量能", "跌停", "红盘", "温度"):
        lb = tk.Label(env_box, text=f"· {k}：--", bg=CARD, fg=FG,
                      font=("", 11), anchor="w", justify="left")
        lb.pack(fill=tk.X)
        env_labels[k] = lb

    tk.Label(left, text="人工确认（按下影/尾盘/龙头观察勾选）", bg=CARD, fg=GOLD,
             font=("", 12, "bold"), anchor="w").pack(fill=tk.X, padx=8,
                                                     pady=(6, 2))
    vars_ = []
    for txt, hint in MANUAL_FEATS:
        v = tk.BooleanVar(value=False)
        cb = tk.Checkbutton(left, text=txt, variable=v, bg=CARD, fg=FG,
                            selectcolor="#0b1723", activebackground=CARD,
                            font=("", 11), anchor="w", justify="left",
                            command=lambda: _score())
        cb.pack(fill=tk.X, padx=10, pady=(1, 0))
        tk.Label(left, text="   " + hint, bg=CARD, fg=DIM, font=("", 10),
                 anchor="w", justify="left", wraplength=380).pack(
            fill=tk.X, padx=14)
        vars_.append(v)

    concl = tk.Label(left, text="", bg=CARD, fg=FG, font=("", 12, "bold"),
                     anchor="w", justify="left", wraplength=400,
                     padx=8, pady=6)
    concl.pack(fill=tk.X, side=tk.BOTTOM)

    # ── 右：三个子页（逻辑 / 量能判定 / 四形态对照）──
    rnb = ttk.Notebook(body)
    rnb.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

    tab_logic = tk.Frame(rnb, bg=CARD)
    rnb.add(tab_logic, text=" 📖 逻辑 ")
    txt = tk.Text(tab_logic, bg=CARD, fg=FG, bd=0, wrap="word", font=("", 11),
                  padx=10, pady=8, spacing3=2)
    sb = ttk.Scrollbar(tab_logic, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    txt.insert("end", LOGIC_TEXT)
    txt.configure(state="disabled")

    # 📉 量能判定（缩量 → 地量 → 放量突破 → 缩量回踩）
    tab_vol = tk.Frame(rnb, bg=CARD)
    rnb.add(tab_vol, text=" 📉 量能判定 ")
    vbar = tk.Frame(tab_vol, bg=CARD)
    vbar.pack(fill=tk.X, padx=8, pady=(8, 2))
    tk.Label(vbar, text="标的", bg=CARD, fg=DIM,
             font=("", 11)).pack(side=tk.LEFT)
    v_sym = tk.StringVar(value="sh000001")
    tk.Entry(vbar, textvariable=v_sym, width=12, font=("", 11), bg="#0b1723",
             fg=FG, insertbackground=FG, relief="solid",
             bd=1).pack(side=tk.LEFT, padx=6)
    tk.Button(vbar, text="🔍 量能判定", command=lambda: _vol_judge(),
              bg="#1b2735", fg=FG, relief="flat", font=("", 11, "bold"),
              padx=10).pack(side=tk.LEFT)
    tk.Label(tab_vol, text="指数 / 个股 / 板块代码均可（如 sz399006、sh600519）",
             bg=CARD, fg=DIM, font=("", 10), anchor="w").pack(
        fill=tk.X, padx=12, pady=(0, 4))

    vsteps = {}
    for key, name in (("shrink", "① 洗盘期缩量"), ("dry", "② 缩量到地量"),
                      ("break", "③ 放量突破上沿"), ("retest", "④ 缩量回踩不破")):
        lb = tk.Label(tab_vol, text=f"· {name}：--", bg=CARD, fg=FG,
                      font=("", 11), anchor="w", justify="left",
                      wraplength=430)
        lb.pack(fill=tk.X, padx=10, pady=1)
        vsteps[key] = lb
    vconcl = tk.Label(tab_vol, text="点「🔍 量能判定」读取近 160 日量价",
                      bg=CARD, fg=DIM, font=("", 11, "bold"), anchor="w",
                      justify="left", wraplength=440, padx=8, pady=6)
    vconcl.pack(fill=tk.X, padx=6, pady=(4, 0))
    tk.Label(tab_vol,
             text="判定链：缩量 → 地量（必要不充分）→ 放量突破"
                  "（量 > 前5日均量×1.3）→ 缩量回踩不破再放量。",
             bg=CARD, fg=DIM, font=("", 10), anchor="w", justify="left",
             wraplength=440).pack(fill=tk.X, padx=12, pady=(0, 6))

    # 📐 四形态量能对照
    tab_pat = tk.Frame(rnb, bg=CARD)
    rnb.add(tab_pat, text=" 📐 四形态 ")
    pv = ttk.Treeview(tab_pat, columns=("a", "b", "c", "d"),
                      show="headings", height=8)
    for cid, t, w in (("a", "形态", 84), ("b", "量能特征", 148),
                      ("c", "突破确认", 138), ("d", "失败 / 边界", 148)):
        pv.heading(cid, text=t)
        pv.column(cid, width=w, anchor="w", stretch=True)
    for _r in PATTERNS:
        pv.insert("", "end", values=_r)
    pv.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    tk.Label(tab_pat,
             text="收敛三角形最隐蔽：末端放量既可能真突破，也可能是借震荡出货；"
                  "要同时看是否跌破下轨、是否连续大阴。量能只是概率工具。",
             bg=CARD, fg=DIM, font=("", 10), anchor="w", justify="left",
             wraplength=440).pack(fill=tk.X, padx=8, pady=(0, 6))

    state = {"m": {}, "busy": False, "done": False}
    vstate = {"busy": False, "done": False, "res": {}, "sym": ""}

    def _vol_fill(res, sym):
        if not res:
            vconcl.config(text=f"⚠️ {sym or '该标的'} 数据不足（<40 根日线）",
                          fg=GOLD)
            return
        names = {"shrink": "① 洗盘期缩量", "dry": "② 缩量到地量",
                 "break": "③ 放量突破上沿", "retest": "④ 缩量回踩不破"}
        for k, (ok, desc) in res["steps"].items():
            mark = "✅" if ok else "❌"
            if k == "break" and not ok and "已突破" in desc:
                mark = "⚠️"
            vsteps[k].config(text=f"{mark} {names[k]}：{desc}",
                             fg=GREEN if mark == "✅" else
                             (RED if mark == "❌" else GOLD))
        vconcl.config(
            text=f"{res['concl']}\n趋势前提："
                 f"{'✅ 上升趋势（价在 MA60 上、MA20 向上）' if res['trend'] else '❌ 非上升趋势 / 结构破位'}"
                 f"（{sym}）", fg=res["color"])

    def _vol_work(sym):
        try:
            rows = fetch_kline(sym, 240, 160) or []
        except Exception as e:  # noqa: BLE001
            print(f"[洗盘] 量能数据失败 {sym}: {e}", flush=True)
            rows = []
        vstate["res"] = _vol_metrics(rows)
        vstate["sym"] = sym
        vstate["done"] = True

    def _vol_judge():
        if vstate["busy"]:
            return
        sym = (v_sym.get() or "").strip()
        if not sym:
            return
        if not (sym.startswith("sh") or sym.startswith("sz")):
            sym = ("sh" if sym[0] in "65012" else "sz") + sym
            v_sym.set(sym)
        vstate["busy"] = True
        vconcl.config(text=f"⏳ 正在读取 {sym} 的量价…", fg=DIM)
        threading.Thread(target=_vol_work, args=(sym,), daemon=True).start()

    def _env_items():
        m = state["m"] or {}
        items = []
        if m.get("pct1") is not None:
            items.append(("指数", m["pct1"] >= -1.5,
                          f"上证 {m.get('pct1', 0):+.2f}%（昨日收盘）"))
        if m.get("above20") is not None:
            items.append(("均线", m["above20"],
                          f"收盘 {m.get('last', 0):.0f} vs MA20 "
                          f"{m.get('ma20', 0):.0f}"
                          f"（{'上方' if m['above20'] else '下方'}）"))
        if m.get("vol_ratio") is not None:
            items.append(("量能", m["vol_ratio"] <= 0.9,
                          f"量能比 {m['vol_ratio']:.2f}"
                          f"（{'缩量' if m['vol_ratio'] <= 0.9 else '放量'}）"))
        if m.get("limit_dn") is not None:
            items.append(("跌停", m["limit_dn"] <= 10,
                          f"涨停 {m.get('limit_up')} / 跌停 {m['limit_dn']}"))
        if m.get("red_pct") is not None:
            items.append(("红盘", m["red_pct"] >= 40,
                          f"红盘比例 {m['red_pct']:.0f}%"
                          f"（{m.get('up')}涨 / {m.get('dn')}跌）"))
        if m.get("temp") is not None:
            t = m["temp"]
            items.append(("温度", 40 <= t <= 78, f"情绪温度 {t:.0f}"
                          f"（{'均衡' if 40 <= t <= 78 else '偏冷' if t < 40 else '过热'}）"))
        return items

    def _score():
        items = _env_items()
        for k, ok, desc in items:
            lb = env_labels.get(k)
            if lb:
                lb.config(text=f"{'✅' if ok else '❌'} {k}：{desc}",
                          fg=GREEN if ok else RED)
        auto_hit = sum(1 for _k, ok, _d in items if ok)
        manual_hit = sum(1 for v in vars_ if v.get())
        if not items and manual_hit == 0:      # 数据未到位：不给假分数
            lb_big.config(text="🫧 洗盘概率：--", fg=GOLD)
            concl.config(text="⏳ 正在读取指数与情绪数据…", fg=DIM)
            return
        total = len(items) + len(MANUAL_FEATS)
        raw = (auto_hit * 1.4 + manual_hit) / max(1.0, len(items) * 1.4
                                                  + len(MANUAL_FEATS) * 0.75)
        prob = max(0.0, min(100.0, raw * 100))
        m = state["m"] or {}
        temp = m.get("temp")
        if temp is not None and temp < 32:
            prob *= 0.55          # 退潮期：所谓洗盘多半是下跌中继
        lb_big.config(text=f"🫧 洗盘概率：{prob:.0f}%",
                      fg=GREEN if prob >= 70 else GOLD if prob >= 45 else RED)
        if prob >= 70:
            tag, color = "洗盘概率高：可按「试错仓」参与，等放量收回关键均线再加", GREEN
        elif prob >= 45:
            tag, color = "待确认：特征未凑齐，先观察，别用重仓赌“到底了”", GOLD
        else:
            tag, color = "更像出货 / 下跌中继：退潮期等待才是最高级的应对", RED
        concl.config(text=f"{tag}\n（自动命中 {auto_hit}/{len(items)} 项，"
                          f"人工命中 {manual_hit}/{len(MANUAL_FEATS)} 项，"
                          f"合计参考 {total} 项）", fg=color)
        ts = m.get("ts") or "--"
        lb_sub.config(text=f"上证 {m.get('last', 0):.0f} · 红盘 {m.get('red_pct', 0):.0f}%"
                           f" · 涨停 {m.get('limit_up', '--')} 家"
                           f" · 成交额 {m.get('amount', 0):.0f} 亿 · {ts}")

    def _work():
        try:
            state["m"] = _market()
        except Exception as e:  # noqa: BLE001
            print(f"[洗盘] 数据异常: {e}", flush=True)
            state["m"] = {}
        state["done"] = True          # 交给主线程轮询，避免跨线程调 Tk

    def _poll():
        if state.get("done"):
            state["done"] = False
            state["busy"] = False
            try:
                btn_refresh.config(text="🔄 刷新数据")
            except Exception:         # noqa: BLE001
                pass
            _score()
        if vstate.get("done"):
            vstate["done"] = False
            vstate["busy"] = False
            _vol_fill(vstate.get("res") or {}, vstate.get("sym") or "")
        try:
            win.after(200, _poll)
        except Exception:             # noqa: BLE001
            pass

    def _refresh():
        if state["busy"]:
            return
        state["busy"] = True
        btn_refresh.config(text="⏳ 读取中…")
        threading.Thread(target=_work, daemon=True).start()

    def _open_help():
        d = tk.Toplevel(win)
        d.title("📖 洗盘逻辑说明")
        d.geometry("820x640+160+80")
        d.configure(bg=BG)
        fs = {"v": 15}
        t = tk.Text(d, bg=CARD, fg=FG, bd=0, wrap="word", font=("", fs["v"]),
                    padx=12, pady=10)
        t.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        t.insert("end", LOGIC_TEXT + "\n\n" + VOL_RULES)
        t.configure(state="disabled")
        bar = tk.Frame(d, bg=BG)
        bar.pack(fill=tk.X, pady=(0, 8))
        lbl = tk.Label(bar, text=f"字号 {fs['v']}", bg=BG, fg=DIM, font=("", 11))

        def _zoom(dv):
            fs["v"] = max(9, min(34, fs["v"] + dv))
            t.configure(font=("", fs["v"]))
            lbl.config(text=f"字号 {fs['v']}")

        for txt_, dv in (("A-", -1), ("A+", 1)):
            tk.Button(bar, text=txt_, command=lambda v=dv: _zoom(v), bg=CARD,
                      fg=FG, relief="flat", font=("", 11, "bold"),
                      padx=12).pack(side=tk.LEFT, padx=(8, 4))
        lbl.pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="关闭", command=d.destroy, bg=CARD, fg=FG,
                  relief="flat", font=("", 11), padx=18).pack(side=tk.RIGHT,
                                                              padx=10)

    btn_refresh = tk.Button(head, text="🔄 刷新数据", command=_refresh,
                            bg=CARD, fg=FG, relief="flat",
                            font=("", 11, "bold"), padx=12)
    btn_refresh.pack(side=tk.RIGHT, padx=(6, 12))
    tk.Button(head, text="📖 说明（15号字）", command=_open_help, bg=CARD,
              fg=BLUE, relief="flat", font=("", 11, "bold"),
              padx=12).pack(side=tk.RIGHT, padx=6)

    _score()
    win.after(150, _refresh)
    win.after(250, _poll)
    win.after(400, _vol_judge)
    return win
