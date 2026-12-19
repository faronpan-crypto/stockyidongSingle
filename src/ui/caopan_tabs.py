"""🎯 操盘计划 — 另外 5 个 Tab（气候情绪 / 主线妖股 / A股祖训 / 量化参考 / 全市场驾驶舱）

全部为静态展示，数据来自操盘计划的当日存档快照（snapshot dict）+ 妖股/主线扫描库存，
不联网；「全市场驾驶舱」的刷新按钮由父窗口触发重算并存档。
"""

from __future__ import annotations

import json
import math
import os
import queue
import sqlite3
import threading
import webbrowser
from datetime import datetime

import numpy as np
import tkinter as tk
from tkinter import ttk

_BG = "#0d1117"
_PANEL = "#161b22"
_CARD = "#1c2430"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_RED = "#ef5350"
_GREEN = "#26a69a"
_BLUE = "#42a5f5"
_PURPLE = "#ab47bc"
_ORANGE = "#ffa726"
_CYAN = "#4dd0e1"


def _num(v, d=0.0):
    try:
        f = float(v)
        return d if f != f else f
    except Exception:
        return d


def _setup(fig):
    fig.clear()
    fig.patch.set_facecolor(_BG)
    return fig


def _style(ax, title=""):
    ax.set_facecolor(_PANEL)
    for s in ax.spines.values():
        s.set_color("#30363d")
    ax.tick_params(colors=_DIM, labelsize=8)
    ax.grid(True, alpha=0.12, color=_DIM, lw=0.5)
    if title:
        ax.set_title(title, color=_FG, fontsize=11, pad=4, loc="left")


# ══════════════════════════════════════════════════════════════
# KPI 说明（❓ 可调窗口）与特殊情况警示（⚠）
# ══════════════════════════════════════════════════════════════
_KPI_HELP = {
    "temp": (
        "市场温度",
        "【是什么】把情绪、广度、赚钱效应、资金、涨停、动量六个维度按\n"
        "0.30 / 0.20 / 0.20 / 0.15 / 0.10 / 0.05 加权后的 0~100 综合分，\n"
        "代表“市场整体有多热”。\n\n"
        "【怎么看】\n"
        "  ≥ 80  过热：主线多在兑现期，减仓\n"
        "  65~80 偏热：持股不加仓\n"
        "  45~65 均衡：常规仓位\n"
        "  30~45 偏冷：轻仓观察\n"
        "  ≤ 30  冰点：可小仓试错，等右侧信号\n\n"
        "【⚠ 警示】出现橙色边框与 ⚠ 时，说明温度落在极端区间，\n"
        "仓位建议要相应下调（过热）或上调（冰点），不要按常规仓位硬做。"),
    "score": (
        "情绪分",
        "【是什么】由涨跌家数、涨停家数、连板高度、炸板率等合成的 0~100\n"
        "短线情绪分，反映“今天敢不敢打板/接力”。\n\n"
        "【怎么看】\n"
        "  ≥ 75  亢奋：连板多但随时兑现，追高危险\n"
        "  55~75 偏强：可做龙头首板/弱转强\n"
        "  40~55 分歧：只做低吸，不打板\n"
        "  ≤ 25  冰点：等修复信号\n\n"
        "【⚠ 警示】≥75 或 ≤25 时卡片会标 ⚠，提示“别在亢奋尾部接力、\n"
        "也别在冰点里割肉”。"),
    "breadth": (
        "上涨 / 下跌家数",
        "【是什么】当日全市场上涨家数与下跌家数，副标题给上涨占比。\n\n"
        "【怎么看】\n"
        "  上涨占比 > 75%：普涨，情绪好但要防高位\n"
        "  45%~75%：结构行情，选板块\n"
        "  < 35%：普跌，指数红盘也可能是权重撑的\n\n"
        "【⚠ 警示】上涨占比 <35% 时标 ⚠——“指数涨、个股跌”是最容易\n"
        "亏钱的组合，此时应降仓而不是加仓。"),
    "limit": (
        "涨停 / 跌停家数",
        "【是什么】当日涨停与跌停家数，副标题给跌停家数。\n\n"
        "【怎么看】\n"
        "  涨停远多于跌停：赚钱效应强，可做接力\n"
        "  涨停/跌停接近 1:1：多空僵持，只做低位\n"
        "  跌停 > 涨停：风险释放中，回避\n\n"
        "【⚠ 警示】跌停数超过涨停数时标 ⚠，说明亏钱效应已经压过\n"
        "赚钱效应，短线应当空仓等待。"),
    "loss": (
        "散户亏钱指数",
        "【是什么】0~100 的“散户体感亏损”指标：综合个股中位数涨跌、\n"
        "下跌家数占比、以及“指数涨但个股跌”的背离程度。数值越高，\n"
        "普通持仓者越难受。\n\n"
        "【怎么看】\n"
        "  < 40  体感尚可\n"
        "  40~60 有人赚钱有人亏，要看持仓结构\n"
        "  > 60  多数人亏钱，追高即被套\n\n"
        "【⚠ 警示】> 60 标 ⚠：此时“越努力越亏”，应降低交易频率。"),
    "amt": (
        "两市成交额",
        "【是什么】沪深两市当日成交金额（亿元）。\n\n"
        "【怎么看】\n"
        "  < 8000 亿：缩量，题材难持续，只做低位\n"
        "  8000~15000 亿：正常，结构性机会\n"
        "  15000~20000 亿：放量，主线容易走强\n"
        "  > 20000 亿：天量，往往是阶段性顶部区域\n\n"
        "【⚠ 警示】<8000 亿或 >2 万亿会标 ⚠，分别提示“缩量难做”\n"
        "与“放量透支”。"),
    "margin": (
        "融资余额（沪）",
        "【是什么】上交所融资余额（亿元），副标题给 5 日增减。\n"
        "杠杆资金的仓位，代表风险偏好。\n\n"
        "【怎么看】\n"
        "  5 日增加：杠杆资金进场，行情有增量\n"
        "  5 日减少 < 100 亿：温和去杠杆\n"
        "  5 日减少 > 100 亿：快速撤杠杆，往往伴随急跌\n\n"
        "【⚠ 警示】5 日减少超 100 亿标 ⚠，提示“杠杆在撤，别逆势加仓”。"),
    "mom": (
        "领涨动量",
        "【是什么】当日最强板块内龙头股的加权涨幅得分（0~100），\n"
        "副标题给热门板块平均涨幅。衡量“最强的那批票还能不能带”。\n\n"
        "【怎么看】\n"
        "  ≥ 70  动量强，主线延续\n"
        "  40~70 一般，注意分化\n"
        "  < 40  动量熄火，主线可能切换\n\n"
        "【⚠ 警示】<40 标 ⚠：领涨股开始滞涨，是题材退潮的先行信号。"),
    "pos": (
        "建议仓位",
        "【是什么】由市场温度换算的仓位档位（冰点 / 防守 / 均衡 /\n"
        "偏多 / 进攻），并给出对应的成数区间。\n\n"
        "【怎么看】\n"
        "  进攻 7~9 成：温度 ≥ 78 且广度健康\n"
        "  偏多 5~7 成：温度 65~78\n"
        "  均衡 3~5 成：温度 45~65\n"
        "  防守 1~3 成：温度 30~45\n"
        "  冰点 0~1 成：温度 ≤ 30，只做试错\n\n"
        "【⚠ 警示】仓位档位与温度背离（如温度很低但仓位仍高）时会标 ⚠。"),
    "abreadth": (
        "6060 广度",
        "【是什么】全市场 6060 只个股中，站上 20 日均线的比例（%）\n"
        "以及该比例的 20 日乖离 z 值。是最诚实的“参与度”指标。\n\n"
        "【怎么看】\n"
        "  > 80% 且 z ≥ 2：过热，随时回落\n"
        "  50%~80%：健康\n"
        "  30%~50%：偏弱，只做强势股\n"
        "  < 30% 或 z ≤ -1：冰点，反转常在附近\n\n"
        "【⚠ 警示】<30% 或 >80% 标 ⚠。特别注意：指数还在涨、广度\n"
        "却先掉头，通常是少数权重撑出来的脆弱阶段。"),
    "zb": (
        "炸板率",
        "【是什么】当日曾涨停但收盘未封住的个股占比。\n"
        "封板质量的反向指标。\n\n"
        "【怎么看】\n"
        "  < 20%：封板质量好，接力安全\n"
        "  20%~35%：一般，需选票\n"
        "  > 35%：炸板严重，打板即亏\n\n"
        "【⚠ 警示】> 35% 标 ⚠：说明资金承接弱，次日大概率低开。"),
    "south": (
        "南向净买",
        "【是什么】当日港股通（南向）净买入金额（亿元）。\n"
        "内资对港股的偏好，也反映风险偏好。\n\n"
        "【怎么看】\n"
        "  持续净买：内资看好港股/中概\n"
        "  大幅净卖：资金避险\n\n"
        "【⚠ 警示】净卖超 50 亿标 ⚠。"),
    "maxlb": (
        "最高连板",
        "【是什么】当日全市场最高连板高度（板数）。\n"
        "情绪周期的“天花板”，决定题材能走多远。\n\n"
        "【怎么看】\n"
        "  ≥ 7 板：高度过热，随时断板\n"
        "  4~6 板：健康，可做中位接力\n"
        "  ≤ 2 板：高度塌陷，情绪冰点\n\n"
        "【⚠ 警示】≥7 板标 ⚠（过热）或 ≤2 板标 ⚠（冰点）。"),
    "netsum": (
        "主力净流入",
        "【是什么】当日全市场超大单/大单净流入合计（亿元）。\n\n"
        "【怎么看】\n"
        "  持续净流入：有增量资金\n"
        "  大幅净流出：机构在减仓\n\n"
        "【⚠ 警示】净流出超 200 亿标 ⚠。"),
    "topind": (
        "主线板块",
        "【是什么】当日资金与涨幅综合最强的板块，来自全量扫描入库。\n\n"
        "【怎么看】主线三天不换才叫主线；一天一换是轮动，不是主线。\n"
        "选股优先在该板块内选龙头与中军，不做跟风补涨。"),
    "stage": (
        "情绪周期阶段",
        "【是什么】把当日情绪分映射到情绪周期（冰点 → 修复 → 启动 →\n"
        "发酵 → 高潮 → 分歧 → 退潮），并给出阶段序号。\n\n"
        "【怎么看】\n"
        "  冰点/修复：小仓试错，选逆势黑马\n"
        "  启动/发酵：主线加仓，做龙头\n"
        "  高潮：只减不加\n"
        "  分歧：低吸不追高\n"
        "  退潮：空仓，等下一个冰点\n\n"
        "【⚠ 警示】落在“冰点/退潮/亢奋”时标 ⚠。\n\n"
        "【延伸】点本页右上「📖 情绪周期」，看赚钱效应/亏钱效应循环与\n"
        "四类情绪指标（涨停家数、连板高度与晋级率、炸板率、昨日涨停股今日表现）。"),
    "main": (
        "主线板块",
        "【是什么】当日涨幅第一的行业板块，副标题给涨幅。\n\n"
        "【怎么看】涨幅 + 成交额同时放大才算真主线；只有涨幅没有量，\n"
        "多为一日游。"),
    "money": (
        "板块资金强度",
        "【是什么】当日成交额最大的板块及其成交额（亿元），代表资金\n"
        "最集中的方向。\n\n"
        "【怎么看】\n"
        "  成交额越大→容纳资金越多→更容易走出持续行情\n"
        "  < 300 亿：资金不认可，谨慎\n\n"
        "【⚠ 警示】<300 亿标 ⚠，说明当日没有能承接大资金的板块。"),
    "pool": (
        "妖股池",
        "【是什么】妖股库存（~/.stockyidong_yaogu_last_yaogu.json）中\n"
        "评分通过（ok=True）的标的数量，副标题给资讯提及的标的数。\n\n"
        "【怎么看】\n"
        "  妖股池越大：短线投机氛围越浓\n"
        "  妖股池为 0：要么没跑扫描，要么市场没有妖股\n\n"
        "【⚠ 警示】为 0 时标 ⚠，提示先跑一次「🐉 妖股弹窗」扫描。"),
    "mood": (
        "分歧度",
        "【是什么】妖股/主线库存的 disc_mood，综合个股情绪词频与\n"
        "连板结构得到的市场共识程度：一致 / 分歧 / 退潮。\n\n"
        "【怎么看】\n"
        "  一致：可持股，但接近高潮\n"
        "  分歧：低吸机会，龙头第一次分歧是买点\n"
        "  退潮：空仓\n\n"
        "【⚠ 警示】退潮时标 ⚠。"),
    "core": (
        "主线核心",
        "【是什么】主线库存中资讯提及次数最高的个股，副标题给提及次数。\n\n"
        "【怎么看】提及次数多 = 市场关注度高，但不等于可买；\n"
        "要结合位置与量能，高位高提及往往是出货。"),
}


def _kpi_nums(s):
    import re as _re
    return [float(x) for x in
            _re.findall(r"-?\d+(?:\.\d+)?", str(s).replace(",", ""))]


def _kpi_signed_yi(s):
    import re as _re
    m = _re.search(r"([+-]\d+(?:\.\d+)?)\s*亿", str(s))
    return float(m.group(1)) if m else None


def _kpi_alert(k, v, sub=""):
    """按指标返回 (级别, 提示)；级别 warn=红 / info=橙。无警示返回 None。"""
    a = _kpi_nums(v)
    x = a[0] if a else None
    y = a[1] if len(a) > 1 else None
    vs, ss = str(v), str(sub)
    if k == "temp":
        if x is None:
            return None
        if x >= 78:
            return ("warn", "过热 → 减仓")
        if x <= 28:
            return ("info", "冰点 → 可小仓试错")
    elif k == "score":
        if x is None:
            return None
        if x >= 75:
            return ("warn", "情绪亢奋，防兑现")
        if x <= 25:
            return ("info", "情绪冰点")
    elif k == "breadth":
        if x is not None and y is not None and y > x:
            return ("warn", "下跌多于上涨，普跌")
        m = _kpi_nums(ss)
        if m and m[0] < 35:
            return ("warn", "上涨占比<35%，普跌")
        if m and m[0] > 75:
            return ("info", "上涨占比>75%，普涨防高位")
    elif k == "limit":
        if x is not None and y is not None:
            if y > x:
                return ("warn", "跌停>涨停，风险释放")
            if y == 0 and x >= 60:
                return ("info", "无跌停，情绪偏强")
    elif k == "loss":
        if x is not None and x >= 60:
            return ("warn", "多数人亏钱，降低频率")
    elif k == "amt":
        if x is None:
            return None
        if x < 8000:
            return ("warn", "缩量<8000亿，难持续")
        if x > 20000:
            return ("info", "天量>2万亿，防透支")
    elif k == "margin":
        ch = _kpi_signed_yi(ss)
        if ch is not None and ch <= -100:
            return ("warn", "5日减>100亿，杠杆撤离")
    elif k == "mom":
        if x is not None and x < 40:
            return ("warn", "动量熄火，主线或切换")
    elif k == "abreadth":
        if x is None:
            return None
        if x < 30:
            return ("info", "广度<30%，冰点区")
        if x > 80:
            return ("warn", "广度>80%，过热易回落")
    elif k == "zb":
        if x is not None and x > 35:
            return ("warn", "炸板>35%，封板质量差")
    elif k == "south":
        if x is not None and x <= -50:
            return ("warn", "南向净卖>50亿，避险")
    elif k == "maxlb":
        if x is not None:
            if x >= 7:
                return ("warn", f"{x:.0f}板高度过热")
            if x <= 2:
                return ("info", "高度塌陷，冰点")
    elif k == "netsum":
        if x is not None and x <= -200:
            return ("warn", "主力净流出>200亿")
    elif k == "stage":
        if "冰点" in vs or "退潮" in vs:
            return ("info", "冰点/退潮 → 空仓或试错")
        if "亢奋" in vs or "高潮" in vs:
            return ("warn", "高潮 → 只减不加")
    elif k == "money":
        if x is not None and x < 300:
            return ("warn", "资金强度<300亿，无主线")
    elif k == "pool":
        if x is not None and x == 0:
            return ("warn", "妖股池为空，先跑扫描")
    elif k == "mood":
        if "退潮" in vs or "冰点" in vs:
            return ("warn", "退潮 → 空仓")
    elif k == "core":
        if vs.strip() in ("—", "-", ""):
            return ("info", "主线库存无数据")
    return None


def _show_kpi_help(win, key):
    """❓ 说明窗口：可滚动、可选中复制的只读文本"""
    it = _KPI_HELP.get(key)
    if not it:
        return
    title, body = it
    try:
        d = tk.Toplevel(win)
    except Exception:
        return
    d.title(f"❓ {title} · 指标说明")
    d.geometry("640x480")
    d.configure(bg=_BG)
    try:
        d.transient(win)
    except Exception:
        pass
    tk.Label(d, text=f"❓ {title}", bg=_PANEL, fg=_GOLD, font=("", 13, "bold"),
             anchor="w", padx=12, pady=8).pack(fill=tk.X)
    wrap = tk.Frame(d, bg=_BG)
    wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 4))
    txt = tk.Text(wrap, bg=_PANEL, fg=_FG, bd=0, font=("", 11), wrap="word",
                  padx=12, pady=10, spacing3=2)
    sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    txt.insert("end", body)
    txt.insert("end", "\n\n（窗口可拖动/放大；文字可选中复制）\n")
    txt.configure(state="disabled")
    tk.Button(d, text="关闭", command=d.destroy, bg=_CARD, fg=_FG,
              relief="flat", font=("", 11), padx=18, pady=3).pack(pady=(0, 8))


def _show_text_dialog(win, title, body, size="720x560",
                      font_size=11, adjustable=False):
    """通用「可滚动 / 可选中复制」的说明窗口

    adjustable=True 时底部带 A- / A+ 字号调节（默认字号由 font_size 指定）
    """
    try:
        d = tk.Toplevel(win)
    except Exception:
        return
    d.title(title)
    d.geometry(size)
    d.configure(bg=_BG)
    try:
        d.transient(win)
    except Exception:
        pass
    tk.Label(d, text=title, bg=_PANEL, fg=_GOLD, font=("", 13, "bold"),
             anchor="w", padx=12, pady=8).pack(fill=tk.X)
    wrap = tk.Frame(d, bg=_BG)
    wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 4))
    _fs = {"v": font_size}
    txt = tk.Text(wrap, bg=_PANEL, fg=_FG, bd=0, font=("", _fs["v"]),
                  wrap="word", padx=12, pady=10, spacing3=2)
    sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    txt.insert("end", body)
    txt.insert("end", "\n\n（窗口可拖动/放大；文字可选中复制）\n")
    txt.configure(state="disabled")

    bottom = tk.Frame(d, bg=_BG)
    bottom.pack(fill=tk.X, pady=(0, 8))
    if adjustable:
        fs_lbl = tk.Label(bottom, text=f"字号 {_fs['v']}", bg=_BG, fg=_DIM,
                          font=("", 11))

        def _zoom(delta):
            _fs["v"] = max(9, min(34, _fs["v"] + delta))
            txt.configure(font=("", _fs["v"]))
            fs_lbl.config(text=f"字号 {_fs['v']}")

        for _t, _d, _cmd in (("A-", -1, lambda: _zoom(-1)),
                             ("A+", 1, lambda: _zoom(1))):
            tk.Button(bottom, text=_t, command=_cmd, bg=_CARD, fg=_FG,
                      relief="flat", font=("", 11, "bold"),
                      padx=12, pady=2).pack(side=tk.LEFT, padx=(8, 4))
        fs_lbl.pack(side=tk.LEFT, padx=4)
    tk.Button(bottom, text="关闭", command=d.destroy, bg=_CARD, fg=_FG,
              relief="flat", font=("", 11), padx=18,
              pady=3).pack(side=tk.RIGHT, padx=10)
    return d


def _kpi_help_widgets(box, bg, key, win):
    """在卡片右上角挂 ❓ 与 ⚠，返回 ⚠ 标签"""
    q = tk.Label(box, text="❓", bg=bg, fg="#5C6BC0", font=("", 10, "bold"),
                 cursor="hand2")
    q.place(relx=1.0, x=-5, y=2, anchor="ne")
    q.bind("<Button-1>", lambda _e, w=win, k=key: _show_kpi_help(w, k))
    q.bind("<Enter>", lambda _e: q.configure(fg="#7986CB"))
    q.bind("<Leave>", lambda _e: q.configure(fg="#5C6BC0"))
    wk = tk.Label(box, text="", bg=bg, fg=_RED, font=("", 11, "bold"))
    wk.place(relx=1.0, x=-24, y=2, anchor="ne")
    return wk


def _apply_kpi_alert(box, wk, k, v, sub=""):
    """应用警示样式，返回提示文字（无警示返回空串）"""
    r = _kpi_alert(k, v, sub)
    if not r:
        try:
            box.configure(highlightthickness=0)
            wk.configure(text="")
        except Exception:
            pass
        return ""
    lv, tip = r
    col = _RED if lv == "warn" else _ORANGE
    try:
        box.configure(highlightbackground=col, highlightcolor=col,
                      highlightthickness=2)
        wk.configure(text="⚠", fg=col)
    except Exception:
        pass
    return tip


# ══════════════════════════════════════════════════════════════
# ① 气候情绪图
# ══════════════════════════════════════════════════════════════
# (分数下限, 分数上限, 季节, 天气/场景, 强度, 建议仓位, 颜色)
_CLIMATE_ROWS = [
    (0, 8, "深冬", "冰雪极寒", 1, "空仓观望", "#1e3a5f"),
    (9, 16, "深冬", "暴雪 / 冻雨", 2, "空仓，等融雪", "#24476b"),
    (17, 24, "冬末", "雷暴", 3, "试错 ≤10%", "#2e5a7d"),
    (25, 32, "早春", "小雨 / 大风", 4, "轻仓 20%，只做超跌", "#2f6b5a"),
    (33, 40, "初春", "阴天多云", 5, "三成，做修复", "#3a6f4e"),
    (41, 48, "春", "微风", 6, "四成，做强势", "#4a7a3d"),
    (49, 56, "春", "晴", 7, "五成，正常做", "#6b8e23"),
    (57, 64, "春末", "晴 / 暖阳", 8, "六成，持股为主", "#a8a32a"),
    (65, 72, "初夏", "彩虹 / 晚霞", 9, "七成，主线加仓", "#d4a017"),
    (73, 80, "盛夏", "过年鞭炮", 10, "七成，不追高", "#e8871e"),
    (81, 88, "盛夏", "烈日", 11, "降至五成", "#e05a1e"),
    (89, 95, "灼热", "闷热雷阵雨", 12, "三成，防退潮", "#c73e1d"),
    (96, 100, "极端", "骄阳 / 预警", 13, "两成，防守", "#8f1d1d"),
]

_CLIMATE_HELP = """【情绪气候分怎么算】
1) 基础分：score = 50 + (上涨家数 / 全市场家数 − 0.5) × 80
   —— 上涨家数占一半时刚好 50 分，全线上涨趋近 90 分，全线下跌趋近 10 分。
2) 涨停溢价：+ min(15, 涨停家数 ÷ 2)
   —— 每 2 只涨停 +1 分，最多 +15 分（涨停 30 家封顶）。
3) 跌停扣分：− min(15, 跌停家数)
   —— 每 1 只跌停 −1 分，最多 −15 分（跌停 15 家封底）。
4) 截断到 0~100 分，得到当日情绪分。

【阶段划分（情绪周期）】
< 25 → ① 冰点       →  空仓/试错，只做冰点修复
25~40 → ② 退潮末期   →  轻仓 20%，等修复信号
40~55 → ③ 分歧       →  三成，做当日主线
55~70 → ④ 修复/发酵  →  五~六成，持股为主
70~85 → ⑤ 高潮       →  七成，不追高、准备兑现
≥ 85  → ⑥ 过热       →  降到三成，防退潮

【气候 → 强度 → 仓位】
温度（情绪分）越高 → 季节越热、天气越烈、强度 1~13 越大；
冰点对应冰雪/雷暴、高潮对应彩虹/鞭炮、过热对应烈日+预警。
强度越大并不代表越能重仓：强度 11 以上转为「高温风险」，反而要降仓。
实战口诀：冰点买恐慌、分歧买主线、高潮不追高、过热先减仓。

【辅助指标】
· 散户亏钱指数 loss_idx = 下跌占比×60 + (跌幅>5% 占比)×400，越高越亏钱
· 中位涨幅 median、强势股强于 5% 家数、弱势股弱于 -5% 家数
· 配合 6060 广度（站上 MA60 占比）与平均乖离 z 值确认方向

【历史回溯口径（代理分）】
历史没有逐日全市场涨跌家数/涨停数，故用可持续回溯的代理分：
  温度 = 0.55×6060广度% + 0.25×(50+乖离z×18) + 0.20×(50+日涨跌%×10)
阈值与正式情绪分一致；今日真实分仍以真实情绪分为准。

【冰点 / 过热 判定规则（已验证的历史经验）】
冰点（可试错加仓）：6060广度 ≤ 32%  或  温度 ≤ 30  或  广度单日骤降 ≥ 8pct
过热（应减至 3 成）：温度 ≥ 78  或  乖离 z ≥ 2 且广度 ≥ 60
                    或  5 日累涨 ≥ 3% 且 z ≥ 1.5 且广度 ≥ 60
奇迹日：指数涨 ≥ 1.5% + 成交额/5日均额 ≥ 1.1 + 广度单日抬升 ≥ 8pct
· 案例：11-03/11-04（冰点→奇迹日 +2.16%）、11-26/11-27（冰点→奇迹日 +3.73%）
· 案例：12-01 起连续冲高不过 → 过热规则命中（z≈1.8、广度 64%、5 日累涨 3%），
  按规则减至 3 成，可避开 12-04 的 -1.24% 与后续回撤
在图上选择任意交易日，可直接看到：当日温度/阶段/建议仓位，以及
若当时按规则加减仓，后面 1/3/5 日的实际涨跌（少亏或多赚多少）。
"""


_CLIMATE_PROXY_HELP = """【什么是「代理温度」】

一、为什么叫「代理」
① 那栏的「真实情绪分」需要当日全市场涨跌家数、涨停数、成交额等实时数据，
这些数据没有历史接口，回溯不了。所以 ② 图用一套能逐日复算的公式去「代理」
它，阈值与真实分一致，用来验证「冰点加仓 / 过热减仓」在历史上到底有没有效。

二、代理温度怎么算（0~100）
代理温度 = 0.55 × 6060广度%
         + 0.25 × (50 + 乖离 z × 18)
         + 0.20 × (50 + 上证当日涨跌% × 10)
结果截断到 0~100。三个因子含义：

· 6060广度%（占 55%，主力项）
  行业 + 宽基指数里「站上 MA20」的占比 —— 有多少板块真的在涨。

· 乖离 z（占 25%）
  6060 平均乖离相对最近 20 日的 z 值（标准化），
  衡量「偏离常态多少」：z = +2 表示明显过热，z = -2 表示明显超跌。

· 上证当日涨跌%（占 20%）
  当日涨跌幅 × 10 再居中到 50 分，代表指数当天的直接温度。

三、图上怎么看
· 橙色细线 = 代理温度（逐日）
· 金色实线 = 5 日均温（短期情绪方向）
· 青色虚线 = 20 日均温（中期基线）
· ≤28 青色带 = 冰点区   → 试错加仓 10%~20%
· ≥78 红色带 = 过热区   → 减到 3 成
· ❄ 冰点  ★ 奇迹日  ▲ 过热  ◇ 缩量回调  ▼ 大亏损日
顶部统计行的意思：例如「冰点 18 次，次日胜率 63%，均 +0.36%」，
就是把每个 ❄ 命中日之后 +1/+3/+5 日的表现汇总，用来看规则的历史胜率。
在图上点选任意一天，会显示当日温度/阶段/建议仓位，以及当时按规则加减仓后
1/3/5 日的实际涨跌（少亏或多赚多少）。

四、两个注意点
1) 代理温度 ≠ 今日真实情绪分。
   同一张图上「今日 60 分」是真实分，「最新 59」是代理分，两者接近但不会完全相等。
2) 代理分里的 6060 广度、乖离都来自存档的 pool 序列，
   若某天存档缺失，该因子按 50 中性值代入，那天温度会偏向中性，别单看某一天。
"""


_EMOTION_CYCLE_HELP = """【情绪周期 · 功能说明】

这条内容来自短线交易的「情绪周期」认知框架（游资“涅槃重升”的三个观点），
核心一句话：退潮期别乱抄底，等待才是最高级的应对。

────────────────────────────────
一、看清赚钱效应与亏钱效应的循环
────────────────────────────────
短线不是预测涨跌，而是紧跟赚钱效应。
多数人亏得最惨的，往往不是大跌那天，而是——
赚钱效应已经退去、亏钱效应已经起来，自己却没察觉，还留在里面。
所以本工具的「情绪温度 / 阶段 / 加减仓建议」，看的正是赚钱效应的强弱，
而不是指数涨跌。

────────────────────────────────
二、退潮期逆着情绪做，必遭反噬
────────────────────────────────
退潮时越赌「到底了」、越赌马上涨回来，亏得越狠。
因为退潮期恐惧比乐观跑得快：
· 你以为的便宜，是别人已经不要的；
· 你以为的机会，是退潮时露出来的礁石。

────────────────────────────────
三、等待是最高级的应对
────────────────────────────────
多数时间好好活着，等那大约三成的确定性行情。
难的不是看懂，是看懂之后管不管得住那颗闲不住的心。
一句话：会冲的是聪明人，会停的才是能活得久的人。
市场热闹时跟大方向走，冷清时安安静静待着。

────────────────────────────────
四、判断涨潮 / 退潮：四类情绪指标
────────────────────────────────
判断情绪周期，主要看赚钱效应与亏钱效应的强弱变化，
不看指数涨跌。常用指标分四类：

1) 涨停家数与跌停家数（最直观的温度计）
   涨停多、跌停少 → 赚钱效应在扩散；
   跌停增多、涨停减少 → 退潮信号。
   ⚠ 重点看趋势变化，单日数字意义不大。

2) 连板高度与晋级率
   市场最高连板几板、次日能否晋级，反映资金敢不敢接力。
   高度被压缩（如 7 板掉到 3 板）→ 情绪在退；
   晋级率低 → 接力资金在撤。

3) 炸板率与封板质量
   涨停被打开比例高 → 抛压大、承接弱。
   同样数量的涨停，一字板与反复炸板含义完全不同。

4) 昨日涨停股今日表现（最能验证真实赚钱效应）
   昨天涨停的票今天平均涨幅为正、红盘比例高 → 打板资金还在赚钱；
   大面积低开走弱 → 赚钱效应已经断了。

辅助参考：两市成交额变化、龙头股走势（龙头先死往往是退潮前兆）、
板块轮动的持续天数。

关键提醒：这些指标要组合看、看趋势，单看任何一个都容易误判；
而且它们是滞后的「确认工具」，不是「预测工具」——
只能帮你确认现在处在哪个阶段，不能告诉你明天会怎样。

────────────────────────────────
五、前提说明
────────────────────────────────
视频开头就强调：25 岁做到过亿是极少数人的结果，跟天赋、时代都分不开，
不代表谁都能复制。这里讲的是认知框架，不是可复制的收益承诺。

提示：本页图表里的「情绪温度 / 阶段 / 建议仓位」就是把这套框架量化，
配合 ❄冰点、▲过热、★奇迹日 等标记，用历史数据回看规则是否有效。
"""


# ── 🎛 方向盘总控台：仓位方向盘数据提供者（由 build_position_tab 注册） ──
_POS_ROWS_PROVIDER = None
_POS_HIST_PROVIDER = None


def register_position_rows_provider(fn):
    """注册「历史情绪温度 → 仓位方向盘 rows」提供者"""
    global _POS_ROWS_PROVIDER
    _POS_ROWS_PROVIDER = fn


def register_position_hist_provider(fn):
    """注册「历史情绪温度原始结构」提供者（底部图直接复用同款画法）"""
    global _POS_HIST_PROVIDER
    _POS_HIST_PROVIDER = fn


def position_wheel_rows():
    """方向盘总控台取仓位方向盘数据；未打开过操盘计划时返回 None"""
    fn = _POS_ROWS_PROVIDER
    if fn is None:
        return None
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        print(f"[方向盘总控台] 仓位数据失败: {e}", flush=True)
        return None


def position_wheel_hist():
    """方向盘总控台取「历史情绪温度」原始结构；没有则返回 None"""
    fn = _POS_HIST_PROVIDER
    if fn is None:
        return None
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


# ── 操盘快照 / 量化指标：供「全市场驾驶舱方向盘」「量化方向盘」取数 ──
_SNAP_PROVIDER = None
_QUANT_PROVIDER = None


def register_snap_provider(fn):
    global _SNAP_PROVIDER
    _SNAP_PROVIDER = fn


def register_quant_metrics_provider(fn):
    global _QUANT_PROVIDER
    _QUANT_PROVIDER = fn


def latest_caopan_snap():
    """最近一份操盘快照：优先当日 provider，其次最近存档"""
    fn = _SNAP_PROVIDER
    if fn is not None:
        try:
            s = fn()
            if s:
                return s
        except Exception:
            pass
    try:
        try:
            from ui import tab_caopan as _tcp
        except ImportError:
            from src.ui import tab_caopan as _tcp
        ds = _tcp.list_archives()
        if ds:
            return _tcp.load_archive(ds[-1])
    except Exception:
        pass
    return None


def quant_metrics():
    """量化方向盘指标包（宽基 20/60 日、广度、量能、波动、风格、集中度）"""
    fn = _QUANT_PROVIDER
    if fn is None:
        return {}
    try:
        return fn() or {}
    except Exception as e:  # noqa: BLE001
        print(f"[方向盘总控台] 量化指标失败: {e}", flush=True)
        return {}


def draw_climate_hist(ax, hist, dark=True, fs=9, sel_i=None):
    """「② 历史情绪温度（代理分）」同款画法 —— 仓位方向盘直接复用，更清晰

    hist = _climate_history(snap) 的返回结构；sel_i = 选中日序号（竖线联动）
    """
    import numpy as _np
    if not hist or not hist.get("dates"):
        return False
    bg = "#0b1220" if dark else "#F5FAFF"
    fg = "#e6edf3" if dark else "#102030"
    card = "#16233a" if dark else "#D6E9FA"
    panel = "#111a2b" if dark else "#FFFFFF"
    dim = "#8b949e" if dark else "#54687C"
    gold = _GOLD if dark else "#A8620A"
    cy = _CYAN if dark else "#1E88E5"
    rd = _RED if dark else "#D32F2F"
    dates = [str(d)[:10] for d in hist["dates"]]
    sc = [float(v) for v in hist["score"]]
    n = len(sc)
    x = _np.arange(n)
    fs = max(7, int(fs))
    ax.set_facecolor(panel)
    for sp in ax.spines.values():
        sp.set_color("#30363d" if dark else "#C7DCEF")
    ax.tick_params(colors=dim, labelsize=max(7, fs - 2))
    ax.grid(True, alpha=0.10, color=dim, lw=0.5)

    ax.axhspan(0, 28, color=cy, alpha=0.10, zorder=0)
    ax.axhspan(78, 100, color=rd, alpha=0.10, zorder=0)
    ax.axhline(28, color=cy, lw=1.0, ls="--", alpha=0.85, zorder=1)
    ax.axhline(78, color=rd, lw=1.0, ls="--", alpha=0.85, zorder=1)
    ax.axhline(50, color=dim, lw=0.6, ls=":", alpha=0.5, zorder=1)

    ma5 = [float(_np.mean(sc[max(0, i - 4):i + 1])) for i in range(n)]
    ma20 = [float(_np.mean(sc[max(0, i - 19):i + 1])) for i in range(n)]
    ax.plot(x, sc, color="#FF8A65" if dark else "#EF6C00", lw=1.2,
            alpha=0.95, zorder=3, label="代理温度")
    ax.plot(x, ma5, color=gold, lw=1.7, zorder=4, label="5 日均温")
    ax.plot(x, ma20, color=cy, lw=1.2, alpha=0.6, ls="--", zorder=2,
            label="20 日均温")
    ax.set_ylim(-16, 126)
    ax.set_xlim(-1.5, n + 4)

    def _mk(i, color, mk, ms, lbl, up=True, dys=22):
        ax.axvline(i, color=color, lw=0.7, alpha=0.28, ls=":", zorder=1)
        ax.plot(i, sc[i], mk, ms=ms, color=color, zorder=7, mec=bg, mew=0.8)
        if lbl:
            off = dys if up else -dys
            ax.annotate(lbl, (i, sc[i]), textcoords="offset points",
                        xytext=(0, off), ha="center",
                        va="bottom" if up else "top",
                        fontsize=max(7, fs - 1), color=color,
                        fontweight="bold", zorder=8,
                        bbox=dict(boxstyle="round,pad=0.18", fc=card,
                                  ec=color, alpha=0.92, lw=0.6))

    for j, i in enumerate((hist.get("ice") or [])[-6:]):
        _mk(i, cy, "v", 10, f"❄{dates[i][5:]}", up=False,
            dys=20 + (j % 2) * 22)
    for j, i in enumerate((hist.get("heat") or [])[-4:]):
        _mk(i, rd, "^", 11, f"▲{dates[i][5:]}", up=True,
            dys=20 + (j % 2) * 22)
    for i in (hist.get("miracle") or []):
        _mk(i, gold, "*", 18, f"★{dates[i][5:]}", up=True, dys=34)
    for i in (hist.get("cold") or []):
        ax.plot(i, sc[i], "D", ms=5.5, mfc="none",
                mec="#90A4AE" if dark else "#607D8B", mew=1.1, zorder=5)
    for i in (hist.get("crash") or []):
        ax.plot(i, max(3, sc[i] - 7), "v", ms=6, color="#78909C", zorder=5)

    ax.text(0.985, 0.97, f"最新 {sc[-1]:.0f}", transform=ax.transAxes,
            ha="right", va="top", fontsize=max(8, fs), color=gold,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.2", fc=card, ec=gold, alpha=0.9))
    if sel_i is not None and 0 <= int(sel_i) < n:
        j = int(sel_i)
        ax.axvspan(j - 0.5, j + 0.5, color=gold, alpha=0.14, zorder=1)
        ax.axvline(j, color=gold, lw=1.4, alpha=0.9, zorder=6)
        near_r = j > n - 6          # 靠右端时标签往左上放，避免压住右下角文字
        ax.annotate(f"{dates[j]}  {sc[j]:.0f} 分", (j, sc[j]),
                    textcoords="offset points",
                    xytext=(-14, 26) if near_r else (0, -36),
                    ha="right" if near_r else "center",
                    fontsize=max(7, fs - 1), color=bg, fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.2", fc=gold, ec=gold,
                              alpha=0.95),
                    arrowprops=dict(arrowstyle="-", color=gold, lw=0.8))

    step = max(1, n // 12)
    ax.set_xticks(list(range(0, n, step)))
    ax.set_xticklabels([dates[k][5:] for k in range(0, n, step)],
                       rotation=0, fontsize=max(7, fs - 2))
    ax.legend(loc="lower left", fontsize=max(7, fs - 2), ncol=3,
              framealpha=0.35, labelcolor=fg, facecolor=panel,
              edgecolor="#30363d" if dark else "#C7DCEF")
    i_s = hist.get("ice_stats") or {}
    h_s = hist.get("heat_stats") or {}
    m_s = hist.get("miracle_stats") or {}
    if i_s and h_s and m_s:
        ax.text(0.985, 0.02,
                f"冰点 {i_s.get('n', 0)} 次：次日胜率 {i_s.get('win1', 0):.0f}%，"
                f"均 {i_s.get('avg1', 0):+.2f}%   ｜   过热 {h_s.get('n', 0)} 次："
                f"次日胜率 {h_s.get('win1', 0):.0f}%，均 {h_s.get('avg1', 0):+.2f}%",
                transform=ax.transAxes, fontsize=max(6, fs - 2), ha="right",
                va="bottom", color=fg, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.22", fc=card, ec=gold,
                          alpha=0.9))
    ax.text(0.985, 0.72, "过热区 ≥78 → 减仓", transform=ax.transAxes,
            ha="right", fontsize=max(6, fs - 2), color=rd, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.16", fc=card, ec=rd, alpha=0.75))
    ax.text(0.985, 0.30, "冰点区 ≤28 → 试错加仓", transform=ax.transAxes,
            ha="right", fontsize=max(6, fs - 2), color=cy, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.16", fc=card, ec=cy, alpha=0.75))
    return True


def _climate_history(snap):
    """由存档里的指数日线 + 6060 序列，还原历史情绪温度（代理分）

    真实情绪分需要当日全市场涨跌家数/涨停数（无历史接口），
    这里用可持续回溯的代理公式（与正式分同阈值）：
      score = 0.55×6060广度% + 0.25×(50+乖离z×18) + 0.20×(50+日涨跌%×10)
    """
    kdf = _kline_df(snap)
    if kdf is None or len(kdf) < 30:
        return None
    pool = {str(r.get("date"))[:10]: r for r in (snap.get("pool") or [])}
    dates = [str(d)[:10] for d in kdf["date"]]
    close = kdf["close"].astype(float).values
    vol = kdf["volume"].astype(float).values
    n = len(close)
    pct = np.zeros(n)
    for i in range(1, n):
        pct[i] = (close[i] / close[i - 1] - 1) * 100 if close[i - 1] else 0.0
    ab = np.full(n, np.nan)
    bias = np.full(n, np.nan)
    for i, d in enumerate(dates):
        r = pool.get(d)
        if r:
            ab[i] = _num(r.get("above_pct"), np.nan)
            bias[i] = _num(r.get("avg_bias"), np.nan)
    bz = np.zeros(n)
    for i in range(n):
        seg = bias[max(0, i - 19):i + 1]
        seg = seg[~np.isnan(seg)]
        if len(seg) >= 5 and not np.isnan(bias[i]):
            mu = float(np.mean(seg)); sd = float(np.std(seg)) or 1e-6
            bz[i] = (bias[i] - mu) / sd
    score = np.zeros(n)
    for i in range(n):
        a = ab[i] if not np.isnan(ab[i]) else 50.0
        score[i] = max(0.0, min(100.0,
                               0.55 * a + 0.25 * max(0, min(100, 50 + bz[i] * 18))
                               + 0.20 * max(0, min(100, 50 + pct[i] * 10))))
    # 量比（成交额对 5 日均额，比纯成交量更贴近"放量"直觉，窗口取前 5 根）
    amt = vol * close
    ar = np.ones(n)
    for i in range(n):
        lo = max(0, i - 4)
        seg = amt[lo:i + 1]
        m = float(np.mean(seg)) if len(seg) else 0.0
        ar[i] = (amt[i] / m) if m > 0 else 1.0
    ab_chg = np.zeros(n)
    for i in range(1, n):
        if not np.isnan(ab[i]) and not np.isnan(ab[i - 1]):
            ab_chg[i] = ab[i] - ab[i - 1]
    # 近 5 日累计涨幅（判断"连涨后过热"）
    cum5 = np.zeros(n)
    for i in range(n):
        lo = max(0, i - 4)
        cum5[i] = (close[i] / close[lo] - 1) * 100 if close[lo] else 0.0

    def _ice(i):
        a = ab[i] if not np.isnan(ab[i]) else 50.0
        return ((a <= 28 and bz[i] <= -1.0) or (score[i] <= 28)
                or (a <= 32 and ab_chg[i] <= -8))

    def _heat(i):
        a = ab[i] if not np.isnan(ab[i]) else 50.0
        return (score[i] >= 78
                or (bz[i] >= 2.0 and a >= 60)
                or (cum5[i] >= 3.0 and a >= 60 and bz[i] >= 1.5))

    ice = [i for i in range(5, n) if _ice(i)]
    heat = [i for i in range(5, n) if _heat(i)]
    cold = [i for i in range(5, n)
            if (i not in ice and pct[i] <= -0.5 and ar[i] <= 1.0
                and cum5[i] <= -1.5 and bz[i] <= 1.0)]
    miracle = [i for i in range(5, n)
               if pct[i] >= 1.5 and ar[i] >= 1.10 and ab_chg[i] >= 8]
    crash = [i for i in range(5, n) if pct[i] <= -2.0]

    def _fwd(i, k):
        j = i + k
        return ((close[j] / close[i] - 1) * 100) if j < n else None

    def _stats(idxs):
        w1 = w3 = w5 = 0
        r1, r3, r5 = [], [], []
        for i in idxs:
            a1, a3, a5 = _fwd(i, 1), _fwd(i, 3), _fwd(i, 5)
            if a1 is not None:
                r1.append(a1); w1 += 1 if a1 > 0 else 0
            if a3 is not None:
                r3.append(a3); w3 += 1 if a3 > 0 else 0
            if a5 is not None:
                r5.append(a5); w5 += 1 if a5 > 0 else 0
        return {"n": len(idxs),
                "win1": (w1 / len(r1) * 100) if r1 else 0,
                "avg1": float(np.mean(r1)) if r1 else 0,
                "win3": (w3 / len(r3) * 100) if r3 else 0,
                "avg3": float(np.mean(r3)) if r3 else 0,
                "win5": (w5 / len(r5) * 100) if r5 else 0,
                "avg5": float(np.mean(r5)) if r5 else 0}

    return {"dates": dates, "score": score, "pct": pct, "ab": ab, "bz": bz,
            "ar": ar, "cum5": cum5, "close": close,
            "ice": ice, "heat": heat, "cold": cold, "miracle": miracle,
            "crash": crash,
            "ice_stats": _stats(ice), "heat_stats": _stats(heat),
            "miracle_stats": _stats(miracle),
            "fwd": _fwd}


def _stage_of(score):
    if score < 25:
        return "① 冰点", "空仓/试错 10%，等放量修复", "#4DD0E1"
    if score < 40:
        return "② 退潮末期", "轻仓 20%，只做超跌修复", "#26A69A"
    if score < 55:
        return "③ 分歧", "三成，做当日最强主线", "#A5D6A7"
    if score < 70:
        return "④ 修复/发酵", "五~六成，持股为主", "#FFD54F"
    if score < 85:
        return "⑤ 高潮", "七成但不追高，准备兑现", "#FFA726"
    return "⑥ 过热", "减到三成，防退潮（次日易冲高回落）", "#EF5350"


_POSITION_HELP = """【仓位管理 · 交易体系说明】

内容来自对游资“校长”交易体系的解析：以仓位风控守住本金，靠时间实现复利。

────────────────────────────────
一、仓位决定长期胜负（00:00）
────────────────────────────────
身边常有人某一年赚得极多，但几年下来却被稳健交易者反超。
问题不在前期赚得少，而在守不住利润。
顶尖游资在下跌通道里同样频繁操作、也有单笔亏损，但资金曲线能持续走高，
关键就是仓位控制：
· 仓位轻时，亏损只是小伤，市场一反弹就迅速回本；
· 遇到大波段，反而能从容吃满。

────────────────────────────────
二、控制回撤才能复利（00:25）
────────────────────────────────
要长期复利，首要前提是避免市值大幅回落，而唯一途径就是控制仓位。
高手与普通人的差距不在单笔赚多少，而在单笔亏多少、亏不亏得起。
普通交易者赢在爆发力，职业高手赢在不回吐：
爆发力决定赚钱速度，不回吐决定在市场上存活的时间。

────────────────────────────────
三、职业高手怎么守住利润（01:17）
────────────────────────────────
顶尖交易者风控极严，回撤很少超过 3%。
· 回撤平滑：浮亏控制在极小范围内，账户曲线平稳，偶有小坑也能迅速填平。
· 避免大幅回吐：普通投资者赚三个月，常在一周内回吐一半，
  根源就是缺乏严格的仓位纪律。

────────────────────────────────
四、仓位失控的代价（01:57）
────────────────────────────────
股票市场犯错尚有纠错机会，带杠杆的品种一次致命错误就可能全盘归零。
很多人积累利润后盲目放大仓位，行情一反转便前功尽弃。
对高杠杆保持敬畏：宁愿低回撤慢慢滚雪球，也不把命运压在单次对赌上。

────────────────────────────────
五、四步构建交易体系（02:37）
────────────────────────────────
账户市值增长与短期行情无关，与时间强相关，时间越长复利越明显：
1) 定方向：以龙头标的确立整体风向。
2) 选战场：依托主线题材筛选核心机会。
3) 管进退：根据市场情绪周期决定买卖节点。
4) 保仓位：严格控仓守住本金，靠时间沉淀复利。

────────────────────────────────
六、防守仓位决定走多远（03:12）
────────────────────────────────
买是进攻，卖是防守，仓位是生命线：
进攻决定能冲多高，防守与保命决定能走多远。
大多数人一生都在研究「买什么」，却极少研究如何防守与守住利润。
方向错误时，频繁操作只会加速亏损——
在纠结买什么之前，先确保仓位处于可控范围。

────────────────────────────────
七、守住本金，等待复利（03:37）
────────────────────────────────
控制住仓位，才能真正控制住风险。守住本金才有以后，活下来才有复利。
短线交易的终极智慧不是单次暴利，而是在不确定性中做好风控，
让账户活得足够久，最终由时间兑现长期价值。

────────────────────────────────
八、本页仓位是怎么算出来的（引用「气候情绪 → 历史回望」这张图）
────────────────────────────────
1) 取情绪温度
   优先用①「当日情绪气候（真实情绪分）」；没有当日数据时用②「历史情绪温度」
   里最后一根代理温度。两套分同阈值（0~100）。
2) 温度 → 13 档表（③ 那张表）→ 基础仓位
   0-8 空仓 / 9-16 空仓 / 17-24 试错≤10% / 25-32 轻仓20% / 33-40 三成
   41-48 四成 / 49-56 五成 / 57-64 六成 / 65-72 七成 / 73-80 七成(不追高)
   81-88 降至五成 / 89-95 三成 / 96-100 两成
3) 当日事件修正（用②图上的标记，命中最新一根才算）
   ❄ 冰点      → +10%（试错加仓）
   ★ 奇迹日    → +10%（放量反包，资金回流）
   ▲ 过热      → −20%（≥78 分或乖离 z≥2）
   ◇ 缩量回调  → −10%
   ▼ 大亏损日  → −10%（当日 ≤−2%）
4) 截断到 0~90%，再由单笔风险约束细分
   单笔 ≤ 总仓位 1/3；单笔亏损 ≤ 账户 2%；回撤 3% 仓位减半。
5) 页面同时给出「代理温度对应的档位」作对照，两者差太多说明
   真实分与代理分口径不一致（例如广度缺数据），此时以真实分为主。

────────────────────────────────
九、本页怎么用
────────────────────────────────
· 上方大数字 = 由上面这张图（情绪温度 13 档 + 当日事件）推断的建议总仓位；
· 刻度条 = 仓位档位（空仓试错 / 轻仓 / 中性 / 进攻 / 重仓）；
· 计算器 = 账户 × 单笔风险% ÷ 止损距离%，算出单笔该下多少；
· 右侧 = 回撤纪律与「今天该出手还是等」的清单。
记住：指标是滞后确认工具，仓位纪律才是你能提前控制的唯一变量。
"""


def build_position_tab(parent, get_analysis, get_snap, win=None):
    """💰 仓位 Tab：建议总仓位 + 档位刻度 + 单笔仓位计算器 + 回撤纪律 + 体系说明"""
    fr = tk.Frame(parent, bg=_BG)
    head = tk.Frame(fr, bg=_BG)
    head.pack(fill=tk.X, padx=10, pady=(10, 2))

    lb_big = tk.Label(head, text="💰 建议总仓位：--", bg=_BG, fg=_GOLD,
                      font=("", 22, "bold"))
    lb_big.pack(side=tk.LEFT)
    lb_tag = tk.Label(head, text="", bg=_BG, fg=_DIM, font=("", 13, "bold"))
    lb_tag.pack(side=tk.LEFT, padx=12)

    def _open_help():
        _show_text_dialog(win or fr.winfo_toplevel(),
                          "📖 仓位管理 · 交易体系说明",
                          _POSITION_HELP, size="820x660",
                          font_size=15, adjustable=True)

    def _build_wheel_rows():
        """历史情绪温度 → 仓位方向盘 rows（本页按钮 + 方向盘总控台共用）"""
        snap = get_snap()
        try:
            hist = _climate_history(snap) or {}
        except Exception as e:  # noqa: BLE001
            print(f"[仓位方向盘] 历史情绪温度失败: {e}", flush=True)
            hist = {}
        sc = hist.get("score")
        if sc is None or len(sc) < 2:
            return None
        dates = [str(d)[:10] for d in (hist.get("dates") or [])]
        ab = hist.get("ab")
        closes = hist.get("close")
        ev = {}
        for _key, _lbl in (("ice", "❄冰点"), ("miracle", "★奇迹日"),
                           ("heat", "▲过热"), ("cold", "◇缩量"),
                           ("crash", "▼大亏")):
            try:
                for _i in hist.get(_key) or []:
                    ev.setdefault(int(_i), []).append(_lbl)
            except Exception:  # noqa: BLE001
                pass
        rows = []
        for i in range(len(sc)):
            a = None
            try:
                if ab is not None and i < len(ab) and ab[i] == ab[i]:
                    a = float(ab[i])
            except Exception:  # noqa: BLE001
                a = None
            c = None
            try:
                if closes is not None and i < len(closes):
                    c = float(closes[i])
            except Exception:  # noqa: BLE001
                c = None
            rows.append({
                "date": dates[i] if i < len(dates) else f"第{i + 1}天",
                "temp": float(sc[i]),
                "ab": a,
                "close": c,
                "pct": _hist_pct(hist, i),
                "events": ev.get(i, []),
            })
        return rows

    def _open_wheel():
        """🎡 仓位方向盘：驾驶舱（山路 + 方向盘 + 筹码/现金）+ 情绪温度图（点日期联动）"""
        root = win or fr.winfo_toplevel()
        rows = _build_wheel_rows()
        if not rows:
            _show_text_dialog(root, "🎡 仓位方向盘",
                              "暂无历史情绪温度数据（需指数日线 ≥30 根 + 6060 池序列）。\n"
                              "请先在操盘计划里点「重算」拉取当日数据后重试。",
                              size="640x320", font_size=13, adjustable=True)
            return
        try:
            from ui.position_wheel import open_position_wheel
        except ImportError:
            from src.ui.position_wheel import open_position_wheel
        hist = None
        try:
            hist = _climate_history(get_snap() or {})
        except Exception:  # noqa: BLE001
            hist = None
        open_position_wheel(root, rows, hist=hist)

    _HIST_PROVIDERS = []

    def _build_wheel_hist():
        """方向盘总控台用：操盘计划的历史情绪温度原始结构（底部图同款画法）"""
        try:
            return _climate_history(get_snap() or {})
        except Exception:  # noqa: BLE001
            return None

    register_position_rows_provider(_build_wheel_rows)
    register_position_hist_provider(_build_wheel_hist)
    register_snap_provider(get_snap)

    tk.Button(head, text="📖 交易体系说明", bg=_CARD, fg=_CYAN, relief="flat",
              font=("", 11, "bold"), padx=12,
              command=_open_help).pack(side=tk.RIGHT, padx=(0, 10))
    tk.Button(head, text="🎡 仓位方向盘", bg="#1b3a5c", fg=_CYAN, relief="flat",
              font=("", 11, "bold"), padx=12,
              command=_open_wheel).pack(side=tk.RIGHT, padx=(0, 10))

    bar = tk.Canvas(fr, height=58, bg=_BG, highlightthickness=0)
    bar.pack(fill=tk.X, padx=10, pady=(4, 6))

    # ── 🌦 气候情绪（代理温度）→ 仓位：图上标关键日期的应持仓位 ──
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure

    mood_fr = tk.Frame(fr, bg=_PANEL, height=334)
    mood_fr.pack(fill=tk.X, padx=10)
    mood_fr.pack_propagate(False)
    fig_m = Figure(figsize=(13.2, 3.3), dpi=100, facecolor=_BG)
    mood_cv = FigureCanvasTkAgg(fig_m, master=mood_fr)
    mood_cv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
    ax_m = fig_m.add_subplot(111)
    fig_m.subplots_adjust(left=0.048, right=0.992, top=0.89, bottom=0.135)

    lb_mood = tk.Label(fr, text="⏳ 情绪温度 → 建议仓位：等待数据…",
                       bg=_BG, fg=_DIM, font=("", 15, "bold"),
                       anchor="w", justify="left")
    lb_mood.pack(fill=tk.X, padx=12, pady=(3, 3))

    info = tk.Label(fr, text="⏳ 等待数据（先点「重算」拉取当日数据）…",
                    bg=_PANEL, fg=_FG, justify="left", anchor="w",
                    font=("", 12), padx=12, pady=8)
    info.pack(fill=tk.X, padx=10)

    mid = tk.Frame(fr, bg=_BG)
    mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
    mid.columnconfigure(0, weight=1, uniform="m")
    mid.columnconfigure(1, weight=1, uniform="m")
    mid.rowconfigure(0, weight=1)

    _state_pct = {"v": 60}

    # ── 左：单笔仓位计算器 ──
    lf = tk.LabelFrame(mid, text="🧮 单笔仓位计算器", bg=_PANEL, fg=_BLUE,
                       font=("", 12, "bold"), bd=1, relief="solid")
    lf.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
    frm = tk.Frame(lf, bg=_PANEL)
    frm.pack(fill=tk.X, padx=10, pady=8)
    vars_ = {}
    for i, (k, lbl, dv) in enumerate((
            ("acct", "账户总资金（万元）", "100"),
            ("risk", "单笔可亏（%账户）", "2"),
            ("sl", "止损距离（%）", "8"),
            ("px", "股价（元）", "10"))):
        tk.Label(frm, text=lbl, bg=_PANEL, fg=_FG,
                 font=("", 12)).grid(row=i, column=0, sticky="w", pady=3)
        v = tk.StringVar(value=dv)
        tk.Entry(frm, textvariable=v, width=10, font=("", 12), bg="#0d1117",
                 fg=_FG, insertbackground=_FG, relief="solid",
                 bd=1).grid(row=i, column=1, sticky="w", padx=10)
        vars_[k] = v
    out = tk.Label(lf, text="", bg=_PANEL, fg=_FG, justify="left", anchor="w",
                   font=("", 12), padx=10, pady=8)
    out.pack(fill="x")

    def _calc(*_a):
        try:
            acct = float(vars_["acct"].get()) * 1e4      # 元
            risk = float(vars_["risk"].get()) / 100
            sl = max(0.1, float(vars_["sl"].get()) / 100)
            px = max(0.01, float(vars_["px"].get()))
        except Exception:
            out.config(text="⚠️ 请输入数字", fg=_ORANGE)
            return
        amt = acct * risk / sl                      # 风险预算 ÷ 止损距离
        ratio = amt / acct * 100
        cap = _state_pct["v"] / 3.0                 # 单笔 ≤ 总仓位 1/3
        capped = False
        if ratio > cap:
            ratio = cap
            amt = acct * cap / 100
            capped = True
        shares = int(amt / px / 100) * 100
        out.config(
            fg=_FG,
            text=(f"风险预算：{acct * risk / 1e4:.2f} 万（账户 {risk * 100:.1f}%）\n"
                  f"单笔金额：{amt / 1e4:.2f} 万 → 占比 {ratio:.1f}%"
                  + ("（已按「总仓位1/3」封顶）" if capped else "") + "\n"
                  f"可买：{shares} 股（{shares // 100} 手）· 止损亏损约 "
                  f"{shares * px * sl / 1e4:.2f} 万\n"
                  f"公式：仓位 = 账户 × 单笔风险% ÷ 止损距离%"))

    for _v in vars_.values():
        _v.trace_add("write", lambda *_a: _calc())
    tk.Button(lf, text="重新计算", command=_calc, bg=_CARD, fg=_FG,
              relief="flat", font=("", 11, "bold"), padx=14,
              pady=2).pack(anchor="w", padx=10, pady=(0, 10))

    # ── 右：回撤纪律 / 等待清单 ──
    rf = tk.LabelFrame(mid, text="🛡 回撤纪律 / 今天该不该出手", bg=_PANEL,
                       fg=_ORANGE, font=("", 12, "bold"), bd=1, relief="solid")
    rf.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
    rule = tk.Text(rf, bg=_PANEL, fg=_FG, bd=0, wrap="word", font=("", 12),
                   padx=10, pady=8, height=14, insertwidth=0, cursor="arrow")
    rule.pack(fill=tk.BOTH, expand=True)
    rule.tag_configure("h", font=("", 13, "bold"), foreground=_GOLD)
    rule.tag_configure("warn", font=("", 12, "bold"), foreground=_RED)
    rule.tag_configure("ok", font=("", 12, "bold"), foreground=_GREEN)
    rule.tag_configure("dim", font=("", 11), foreground=_DIM)

    def _draw_bar(pct):
        bar.delete("all")
        w = max(bar.winfo_width(), 640)
        x0, x1 = 18, w - 18
        segs = ((0, 20, "#455A64", "空仓/试错 0-20%"),
                (20, 40, "#1E88A8", "轻仓 20-40%"),
                (40, 60, "#8D6E00", "中性 40-60%"),
                (60, 80, "#B26500", "进攻 60-80%"),
                (80, 100, "#8E2F2F", "重仓 80-100%"))
        for a, b, c, t in segs:
            xa = x0 + (x1 - x0) * a / 100.0
            xb = x0 + (x1 - x0) * b / 100.0
            bar.create_rectangle(xa, 12, xb, 32, fill=c, outline=_BG)
            bar.create_text((xa + xb) / 2, 44, text=t, fill=_DIM,
                            font=("", 9))
        p = max(0, min(100, float(pct or 0)))
        xp = x0 + (x1 - x0) * p / 100.0
        bar.create_polygon(xp, 8, xp - 8, 0, xp + 8, 0, fill=_RED,
                           outline=_FG)

    bar.bind("<Configure>", lambda _e: _draw_bar(_state_pct["v"]))

    def _advice(pct):
        if pct >= 80:
            return ("warn", "80% 以上属重仓，只在主升确认时使用，次日冲高要减")
        if pct >= 60:
            return ("ok", "可进攻：分 2~3 笔建仓，首笔不超过建议仓位的 1/3")
        if pct >= 40:
            return ("ok", "中性参与：首笔 1/3，只做当日最强主线")
        if pct >= 20:
            return ("warn", "轻仓试错：单笔 ≤10%，跌破止损立即离场")
        return ("warn", "空仓等待：退潮期不抄底，等放量修复/涨停家数回升再试")

    # 13 档「情绪温度 → 建议仓位」基准值（与历史回望③ 表一致）
    _POS_BY_STRENGTH = {1: 0, 2: 0, 3: 10, 4: 20, 5: 30, 6: 40, 7: 50,
                        8: 60, 9: 70, 10: 70, 11: 50, 12: 30, 13: 20}

    def _climate_pos(snap):
        """按「气候情绪 → 历史回望」这张图的情绪温度算仓位

        逻辑：情绪温度(0~100) → ③ 13 档表 → 基础仓位
              → 当日事件（❄冰点/★奇迹日/▲过热/◇缩量回调/▼大亏损）±
              → 截断 0~90%
        """
        snap = snap or {}
        sent = snap.get("sent") or {}
        try:
            hist = _climate_history(snap) or {}
        except Exception:  # noqa: BLE001
            hist = {}
        real = None
        try:
            if sent.get("score") is not None:
                real = float(sent["score"])
        except Exception:  # noqa: BLE001
            real = None
        proxy = None
        try:
            sc = hist.get("score")
            if sc is not None and len(sc):
                proxy = float(sc[-1])
        except Exception:  # noqa: BLE001
            proxy = None
        temp = real if real is not None else proxy
        if temp is None:
            return None
        temp = max(0.0, min(100.0, temp))
        row = _CLIMATE_ROWS[0]
        for r in _CLIMATE_ROWS:
            if r[0] <= temp <= r[1]:
                row = r
                break
        base = _POS_BY_STRENGTH.get(row[4], 40)
        n = 0
        if hist:
            try:
                _sc = hist.get("score")
                n = len(_sc) if _sc is not None else 0
            except Exception:  # noqa: BLE001
                n = 0
        evt, adj = [], 0
        if n:
            for key, dv, txt in (
                    ("ice", 10, "❄ 今日冰点 → 试错加仓 +10"),
                    ("miracle", 10, "★ 今日奇迹日（放量反包）→ 加仓 +10"),
                    ("heat", -20, "▲ 今日过热 → 减仓 −20"),
                    ("cold", -10, "◇ 今日缩量回调 → 减仓 −10"),
                    ("crash", -10, "▼ 今日大亏损日（≤−2%）→ 减仓 −10")):
                try:
                    if hist.get(key) and hist[key][-1] == n - 1:
                        adj += dv
                        evt.append(txt)
                except Exception:  # noqa: BLE001
                    pass
        pct = max(0, min(90, base + adj))
        return {"temp": round(temp, 1), "real": real, "proxy": proxy,
                "row": row, "base": base, "adj": adj, "pct": pct,
                "events": evt,
                "src": ("今日真实情绪分" if real is not None
                        else "代理温度（最新可得）"),
                "hist": hist}

    def _hist_pct(h, i):
        """历史第 i 天按「13 档 + 当日事件」应持有的仓位（%）"""
        try:
            sc_i = float(h["score"][i])
        except Exception:  # noqa: BLE001
            return 0
        row = _CLIMATE_ROWS[0]
        for r in _CLIMATE_ROWS:
            if r[0] <= sc_i <= r[1]:
                row = r
                break
        adj = 0
        for key, dv in (("ice", 10), ("miracle", 10), ("heat", -20),
                        ("cold", -10), ("crash", -10)):
            try:
                if i in (h.get(key) or []):
                    adj += dv
            except Exception:  # noqa: BLE001
                pass
        return int(max(0, min(90, _POS_BY_STRENGTH.get(row[4], 40) + adj)))

    def _pct_color(p):
        """重仓红 / 小仓绿 / 中间橙"""
        return _RED if p >= 60 else _GREEN if p <= 30 else _ORANGE

    def _draw_mood(clim):
        """「气候情绪 → 历史回望 ②」原图 + 关键日期（冰点/过热/奇迹日）应持仓位

        底部一栏 15 号数字 = 该日按 13 档表 + 当日事件算出的仓位，
        红色=重仓（≥六成）/ 绿色=小仓（≤三成）/ 橙色=中间。
        """
        h = (clim or {}).get("hist") or {}
        sc = h.get("score")
        ax_m.clear()
        ax_m.set_facecolor(_PANEL)
        for s in ax_m.spines.values():
            s.set_color("#30363d")
        ax_m.tick_params(colors=_DIM, labelsize=8)
        ax_m.grid(True, alpha=0.12, color=_DIM, lw=0.5)
        if sc is None or len(sc) < 2:
            ax_m.set_xticks([])
            ax_m.set_yticks([])
            ax_m.text(0.5, 0.55, "暂无历史情绪温度（需指数日线 ≥30 根 + 6060 池序列）",
                      transform=ax_m.transAxes, ha="center", va="center",
                      color=_DIM, fontsize=10)
            lb_mood.config(text="⏳ 情绪温度 → 建议仓位：等待数据（先点「重算」）…",
                           fg=_DIM)
            mood_cv.draw_idle()
            return

        n = len(sc)
        x = np.arange(n)
        scf = [float(v) for v in sc]
        ax_m.set_title("② 历史情绪温度（代理分）· ❄冰点  ★奇迹日  ▲过热  "
                       "◇缩量回调  ▼大亏损日 ｜ 下方数字 = 该日应持仓位"
                       "（红=重仓 / 绿=小仓）",
                       color=_FG, fontsize=10, pad=5, loc="left")

        # ① 分档背景 + 阈值线
        ax_m.axhspan(0, 28, color=_CYAN, alpha=0.10, zorder=0)
        ax_m.axhspan(78, 100, color=_RED, alpha=0.10, zorder=0)
        ax_m.axhline(28, color=_CYAN, lw=1.1, ls="--", alpha=0.85, zorder=1)
        ax_m.axhline(78, color=_RED, lw=1.1, ls="--", alpha=0.85, zorder=1)
        ax_m.axhline(50, color=_DIM, lw=0.7, ls=":", alpha=0.55, zorder=1)
        # 底部仓位标注栏底色
        ax_m.axhspan(-40, 0.6, color="#0d1117", alpha=0.55, zorder=0.5)

        # ② 曲线：代理温度 + 5 日 / 20 日均温 + 6060 广度
        ma5 = [float(np.mean(scf[max(0, i - 4):i + 1])) for i in x]
        ma20 = [float(np.mean(scf[max(0, i - 19):i + 1])) for i in x]
        ax_m.plot(x, scf, color="#FFAB91", lw=1.3, alpha=0.9, zorder=3,
                  label="代理温度")
        ax_m.plot(x, ma5, color=_GOLD, lw=1.6, zorder=4, label="5 日均温")
        ax_m.plot(x, ma20, color=_CYAN, lw=1.1, alpha=0.55, ls="--",
                  zorder=2, label="20 日均温")
        ab = h.get("ab")
        try:
            abv = [float(v) if v == v else np.nan for v in ab]
            ax_m.plot(x, abv, color=_BLUE, lw=1.0, alpha=0.55, zorder=2.5,
                      label="6060广度%")
        except Exception:  # noqa: BLE001
            abv = None
        ax_m.set_ylim(-40, 128)
        ax_m.set_xlim(-1.5, n + 11)
        ax_m.set_ylabel("代理温度（0~100）", fontsize=8, color=_DIM)
        ax_m.text(n * 0.52, 92, "过热区 ≥78 → 减仓", ha="center", va="center",
                  fontsize=9, color=_RED, fontweight="bold",
                  bbox=dict(boxstyle="round,pad=0.25", fc=_CARD, ec=_RED,
                            alpha=0.85))
        ax_m.text(n * 0.30, 12, "冰点区 ≤28 → 试错加仓", ha="center", va="center",
                  fontsize=9, color=_CYAN, fontweight="bold",
                  bbox=dict(boxstyle="round,pad=0.25", fc=_CARD, ec=_CYAN,
                            alpha=0.85))

        def _mark(i, color, mk, ms, lbl, up=True, fs=8.5, dy=None):
            ax_m.axvline(i, color=color, lw=0.8, alpha=0.30, ls=":", zorder=2)
            ax_m.plot(i, scf[i], mk, ms=ms, color=color, zorder=7,
                      mec=_BG, mew=0.8)
            if lbl:
                off = dy if dy is not None else (22 if up else -24)
                ax_m.annotate(
                    lbl, (i, scf[i]), textcoords="offset points",
                    xytext=(0, off), ha="center",
                    va="bottom" if up else "top", fontsize=fs, color=color,
                    fontweight="bold", zorder=8,
                    bbox=dict(boxstyle="round,pad=0.22", fc=_CARD, ec=color,
                              alpha=0.92, lw=0.8),
                    arrowprops=dict(arrowstyle="-", color=color, lw=0.7,
                                    alpha=0.6))

        # ③ 事件标记：冰点 / 过热交错两层，奇迹日全标
        for j, i in enumerate(h["ice"][-6:]):
            _mark(i, _CYAN, "v", 11, f"❄{h['dates'][i][5:]}",
                  up=False, dy=-24 - (j % 2) * 26)
        for j, i in enumerate(h["heat"][-4:]):
            _mark(i, _RED, "^", 12, f"▲{h['dates'][i][5:]}",
                  up=True, dy=22 + (j % 2) * 26)
        for i in h["miracle"]:
            _mark(i, _GOLD, "*", 20, f"★{h['dates'][i][5:]}",
                  up=True, fs=9, dy=30)
        for i in h["cold"]:
            ax_m.plot(i, scf[i], "D", ms=6.0, mfc="none", mec="#90A4AE",
                      mew=1.2, zorder=5)
        for i in h["crash"]:
            ax_m.plot(i, max(3, scf[i] - 7), "v", ms=7, color="#78909C",
                      zorder=5)

        # ④ 关键日期的「应持仓位」：15 号，红=重仓 / 绿=小仓
        #    同一行放不下时自动换行，并向右错位（拉细引线指回当日），避免叠字
        _key_days = sorted(set(list(h["ice"][-6:]) + list(h["heat"][-4:])
                               + list(h["miracle"])))
        _rows = (-9, -26)
        _row_end = {}
        _gap = max(9.0, n * 0.048)
        for i in _key_days:
            p = _hist_pct(h, i)
            _cand = []
            for r in range(len(_rows)):
                _xp = max(i, _row_end.get(r, -1e9) + _gap)
                _cand.append((_xp, r))
            _xp, r = min(_cand)
            _row_end[r] = _xp
            _y = _rows[r]
            if _xp - i > 0.4:
                ax_m.plot([i, _xp], [-2.5, _y + 4.5], color=_DIM, lw=0.6,
                          alpha=0.5, zorder=8)
            ax_m.text(_xp, _y, f"{p}%", ha="center", va="center",
                      fontsize=15, color=_pct_color(p), fontweight="bold",
                      zorder=9,
                      bbox=dict(boxstyle="round,pad=0.10", fc=_BG, ec="none",
                                alpha=0.75))

        # ⑤ 最新值 + 图例
        ax_m.annotate(f"最新 {scf[-1]:.0f}", (n - 1, scf[-1]),
                      textcoords="offset points", xytext=(10, 3),
                      ha="left", va="center", fontsize=9.5, color=_GOLD,
                      fontweight="bold",
                      bbox=dict(boxstyle="round,pad=0.22", fc=_CARD, ec=_GOLD,
                                alpha=0.9))
        step = max(1, n // 12)
        ax_m.set_xticks(list(range(0, n, step)))
        ax_m.set_xticklabels([str(h["dates"][k])[5:] for k in
                              range(0, n, step)], rotation=30, fontsize=8,
                             color=_DIM)
        ax_m.legend(loc="lower right", bbox_to_anchor=(1.0, 1.002),
                    fontsize=8, ncol=4, frameon=False, labelcolor=_FG,
                    handlelength=1.6, columnspacing=1.2, borderpad=0.2)

        # ⑥ 回测结论（与小图一致，缩小避免压住曲线）
        i_s, h_s, m_s = (h["ice_stats"], h["heat_stats"], h["miracle_stats"])
        ax_m.text(0.012, 0.985,
                  f"冰点 {i_s['n']} 次：次日胜率 {i_s['win1']:.0f}%，均 "
                  f"{i_s['avg1']:+.2f}%   ｜   过热 {h_s['n']} 次：次日胜率 "
                  f"{h_s['win1']:.0f}%，均 {h_s['avg1']:+.2f}%   ｜   奇迹日 "
                  f"{m_s['n']} 次：次日 {m_s['avg1']:+.2f}% / 3日 "
                  f"{m_s['avg3']:+.2f}% / 5日 {m_s['avg5']:+.2f}%",
                  transform=ax_m.transAxes, fontsize=8, va="top", color=_FG,
                  fontweight="bold",
                  bbox=dict(boxstyle="round,pad=0.3", fc=_CARD, ec=_GOLD,
                            alpha=0.92))
        mood_cv.draw_idle()

        # ⑦ 15 号仓位结论：重仓红 / 小仓绿 / 中性橙
        pct = int(clim["pct"])
        row = clim["row"]
        proxy = clim.get("proxy")
        temp = float(clim["temp"])
        tv = proxy if proxy is not None else temp
        cur_ab = None
        if abv:
            last = [v for v in abv if v == v]
            cur_ab = last[-1] if last else None
        if pct >= 60:
            fg, tag = _RED, "🔥 重仓"
        elif pct <= 30:
            fg, tag = _GREEN, "🌱 小仓"
        else:
            fg, tag = _ORANGE, "⚖ 中性"
        lb_mood.config(
            fg=fg,
            text=(f"{tag}｜代理温度 {tv:.1f} → 建议仓位 {pct}%"
                  f"（第 {row[4]} 档 · {row[2]} · {row[3]}）"
                  f"｜6060广度 "
                  + (f"{cur_ab:.0f}%" if cur_ab is not None else "—")))

    def _draw(snap=None):
        an = get_analysis() or {}
        pos = an.get("pos") or {}
        tom = an.get("tom") or {}
        clim = None
        try:
            clim = _climate_pos(snap if snap is not None else get_snap())
        except Exception as e:  # noqa: BLE001
            print(f"[仓位] 情绪温度算仓位失败: {e}", flush=True)
        if clim is not None:
            pct = int(clim["pct"])
            row = clim["row"]
        else:
            try:
                pct = int(pos.get("pct"))
            except Exception:
                lb_big.config(text="💰 建议总仓位：--")
                lb_tag.config(text="")
                info.config(text="⏳ 等待数据（先点「重算」拉取当日数据）…")
                _state_pct["v"] = 60
                _draw_bar(0)
                _draw_mood(None)
                _calc()
                return
        _state_pct["v"] = pct
        lb_big.config(text=f"💰 建议总仓位：{pct}%",
                      fg=(_RED if pct >= 80 else _ORANGE if pct >= 60
                          else _GREEN if pct >= 20 else _DIM))
        if clim is not None:
            lb_tag.config(text=f"【{row[2]} · {row[3]}（第 {row[4]} 档）】")
        else:
            lb_tag.config(text=f"【{pos.get('tag', '')}】")
        _draw_bar(pct)
        _draw_mood(clim)

        if clim is not None:
            lines = [
                f"· 情绪温度 {clim['temp']}（{clim['src']}）→ 第 {row[4]} 档"
                f"「{row[2]} · {row[3]}」（{row[0]}~{row[1]} 分）",
                f"· 13 档基准仓位：{clim['base']}% → 表内建议「{row[5]}」",
                ("· 事件修正：" + "；".join(clim["events"])
                 + f"（合计 {clim['adj']:+d}%）") if clim["events"]
                else "· 事件修正：今日未触发 ❄冰点 / ★奇迹日 / ▲过热 / "
                     "◇缩量回调 / ▼大亏损",
                f"· 建议总仓位：{pct}%（区间 {max(0, pct - 5)}%~{min(90, pct + 5)}%）",
            ]
            if clim["real"] is not None and clim["proxy"] is not None:
                lines.append(f"· 对照：代理温度 {clim['proxy']:.1f}"
                             f"（真实分与代理分口径不同，差 "
                             f"{clim['real'] - clim['proxy']:+.1f}）")
            if clim["proxy"] is not None:
                lines.append(f"· 代理温度 {clim['proxy']:.1f}；"
                             f"若只看代理分应取第 "
                             f"{next((r[4] for r in _CLIMATE_ROWS if r[0] <= clim['proxy'] <= r[1]), row[4])}"
                             f" 档")
        else:
            lines = [f"· {w}" for w in (pos.get("why") or [])[:6]]
        if tom:
            lines.append(f"\n明日倾向：{tom.get('bias', '—')}"
                         f"（{float(tom.get('score') or 0):+.1f}）")
            if tom.get("why"):
                lines.append("  " + " / ".join(tom["why"][:4]))
        if pos.get("action"):
            lines.append(f"\n执行纪律：{pos['action']}")
        info.config(text="\n".join(lines) or "（暂无依据）")

        acct_txt = vars_["acct"].get()
        try:
            _w = float(acct_txt) * (float(vars_["risk"].get()) / 100)
        except Exception:
            _w = 0.0
        rule.configure(state="normal")
        rule.delete("1.0", "end")
        rule.insert("end", "🛡 回撤纪律（硬规则）\n", "h")
        rule.insert("end", f"· 单笔亏损上限 2% 账户 → 约 {_w:.2f} 万\n")
        rule.insert("end", "· 账户回撤触及 3% → 仓位减半，停止开新仓\n")
        rule.insert("end", "· 连续 3 笔止损 → 降一档，次日只做观察\n")
        rule.insert("end", f"· 单笔 ≤ 当前总仓位的 1/3（≈{pct / 3:.0f}%）\n")
        rule.insert("end", "· 不用杠杆、不摊平亏损单、不追高补仓\n\n")
        rule.insert("end", "⏳ 今天该出手还是等\n", "h")
        _tg, _tx = _advice(pct)
        rule.insert("end", f"· {_tx}\n", _tg)
        if pct < 40:
            rule.insert("end", "\n等待清单（满足 2 项再出手）：\n", "dim")
            for t in ("涨停家数回升且跌停减少", "连板高度不再被压缩",
                      "昨日涨停股今日红盘比例 > 50%", "两市成交额放大"):
                rule.insert("end", f"  □ {t}\n", "dim")
        else:
            rule.insert("end", "\n当前属于可交易环境，但记住：\n"
                               "买是进攻，卖是防守，仓位是生命线。\n"
                               "守住本金才有以后，活下来才有复利。", "dim")
        rule.configure(state="disabled")
        _calc()

    _draw()
    return fr, _draw


def build_climate_tab(parent, get_snap, make_canvas):
    """气候情绪图（静态 + 历史回溯：冰点/过热/奇迹日标注与加减仓说明）"""
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)

    ctl = tk.Frame(fr, bg=_PANEL)
    ctl.pack(fill=tk.X, padx=6, pady=(4, 0))
    tk.Label(ctl, text="🌦 气候情绪图 · 历史回溯", bg=_PANEL, fg=_GOLD,
             font=("", 12, "bold")).pack(side=tk.LEFT, padx=8, pady=6)
    tk.Label(ctl, text="🗓 选日期", bg=_PANEL, fg=_DIM,
             font=("", 10)).pack(side=tk.LEFT, padx=(10, 2))
    hist = {"d": None}
    cb = ttk.Combobox(ctl, width=13, state="readonly", font=("", 10),
                      values=[])
    cb.pack(side=tk.LEFT, padx=4)

    # ── 📈 叠加标的：主要指数 + 自选股（切换后下方图联动）──
    tk.Label(ctl, text="📈 叠加", bg=_PANEL, fg=_DIM,
             font=("", 10)).pack(side=tk.LEFT, padx=(8, 2))
    _SYMS = [("上证指数", "000001", "index"), ("沪深300", "000300", "index"),
             ("中证500", "000905", "index"), ("中证1000", "000852", "index"),
             ("创业板指", "399006", "index"), ("科创50", "000688", "index"),
             ("中证全指", "000985", "index"), ("上证50", "000016", "index")]

    def _sym_values():
        vals = ["（不叠加）"] + [f"{n} {c}" for n, c, _k in _SYMS]
        try:
            _p = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__)))), "data", "ene_watchlist.json")
            with open(_p, "r", encoding="utf-8") as f:
                for it in (json.load(f).get("items") or [])[:40]:
                    _c = str(it.get("code") or "").zfill(6)
                    _n = str(it.get("name") or "").strip()
                    if _c and _n:
                        vals.append(f"{_n} {_c}")
        except Exception:
            pass
        return vals

    cb_sym = ttk.Combobox(ctl, width=16, state="readonly", font=("", 10),
                          values=_sym_values())
    cb_sym.pack(side=tk.LEFT, padx=4)
    try:
        cb_sym.set("（不叠加）")
    except Exception:
        pass

    def _cur_sym():
        v = str(cb_sym.get() or "").strip()
        if not v:
            return None
        for n, c, k in _SYMS:
            if v == f"{n} {c}":
                return n, c, k
        p = v.split()
        if len(p) >= 2 and p[-1].isdigit() and len(p[-1]) == 6:
            c = p[-1]
            k = ("etf" if c.startswith(("51", "52", "56", "58", "15", "16"))
                 else "stock")
            return " ".join(p[:-1]), c, k
        return None

    _PC = {}

    def _prices(code, kind):
        """所选标的日收盘（按日期索引，进程内缓存）。"""
        key = (code, kind)
        if key in _PC:
            return _PC[key]
        m = {}
        try:
            try:
                from ui.tab_index_pattern import fetch_kline
            except Exception:
                from src.ui.tab_index_pattern import fetch_kline
            df = fetch_kline(code, kind=kind, days=400)
            for _, r in df.iterrows():
                m[str(r["date"])[:10]] = float(r["close"])
        except Exception:
            m = {}
        _PC[key] = m
        return m

    info = tk.Label(ctl, text="", bg=_PANEL, fg=_FG, font=("", 10),
                    anchor="w", justify="left", wraplength=760)
    info.pack(side=tk.LEFT, padx=10)

    def _open_help():
        _show_text_dialog(fr.winfo_toplevel(),
                          "🧮 情绪气候分计算逻辑 · 指标定义 · 加减仓规则",
                          _CLIMATE_HELP)

    tk.Button(ctl, text="🧮 计算逻辑", bg=_CARD, fg=_GOLD, relief="flat",
              font=("", 10, "bold"), padx=10,
              command=_open_help).pack(side=tk.RIGHT, padx=6, pady=4)

    def _open_proxy_help():
        _show_text_dialog(fr.winfo_toplevel(),
                          "❓ 什么是「代理温度」",
                          _CLIMATE_PROXY_HELP, size="780x640",
                          font_size=15, adjustable=True)

    tk.Button(ctl, text="❓ 代理温度", bg=_CARD, fg=_CYAN, relief="flat",
              font=("", 10, "bold"), padx=10,
              command=_open_proxy_help).pack(side=tk.RIGHT, padx=6, pady=4)

    def _open_cycle_help():
        _show_text_dialog(fr.winfo_toplevel(),
                          "📖 情绪周期 · 赚钱效应与亏钱效应",
                          _EMOTION_CYCLE_HELP, size="800x660",
                          font_size=15, adjustable=True)

    tk.Button(ctl, text="📖 情绪周期", bg=_CARD, fg=_GREEN, relief="flat",
              font=("", 10, "bold"), padx=10,
              command=_open_cycle_help).pack(side=tk.RIGHT, padx=6, pady=4)

    fig = Figure(figsize=(12.6, 9.4), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, fr)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    # 说明文字保留为隐藏控件（供操盘日志导出一致，不占界面）
    help_fr = tk.Frame(fr, bg=_BG)
    txt = tk.Text(help_fr, height=1, width=1)
    txt.insert("1.0", _CLIMATE_HELP)
    txt.configure(state="disabled")

    def _sel(_e=None):
        h = hist["d"]
        if not h or not h.get("dates"):
            return
        d = cb.get()
        if d not in h["dates"]:
            return
        hist["sel"] = d
        i = h["dates"].index(d)
        sc = float(h["score"][i])
        st, adv, _c = _stage_of(sc)
        fwd = [h["fwd"](i, k) for k in (1, 3, 5)]
        fs = " / ".join("—" if v is None else f"{v:+.2f}%" for v in fwd)
        ab = h["ab"][i]
        ab_txt = f"{ab:.0f}%" if ab == ab else "—"
        is_ice = i in set(h["ice"])
        is_heat = i in set(h["heat"])
        is_mi = i in set(h["miracle"])
        tag = ""
        if is_heat:
            tag = "  🚨 过热规则命中 → 应减至 3 成"
            if fwd[1] is not None and fwd[1] < 0:
                tag += f"，当时减仓可少亏 {abs(fwd[1]):.2f}%"
        elif is_ice:
            tag = "  ✅ 冰点规则命中 → 可试错加仓 10~20%"
            if fwd[0] is not None and fwd[0] > 0:
                tag += f"，次日反弹 {fwd[0]:+.2f}%"
        if is_mi:
            tag += "  ★ 当日为奇迹日"
        elif i in set(h["cold"]):
            tag += "  ❄ 缩量回调（低吸观察，事后看是抄底区）"
        msg = (f"{d}  情绪温度 {sc:.0f} 分（{st}）→ {adv} ｜ 上证 "
               f"{h['pct'][i]:+.2f}% · 6060广度 {ab_txt} · 乖离 z "
               f"{h['bz'][i]:+.2f} ｜ 后续 +1/+3/+5 日：{fs}{tag}")
        info.config(text=msg)
        _draw(get_snap(), sel_date=d)

    def _draw(snap, sel_date=None):
        _setup(fig)
        h = _climate_history(snap) if snap else None
        hist["d"] = h
        sent = (snap or {}).get("sent") or {}
        br = sent.get("breadth") or {}
        score = _num(br.get("score"), 50)
        gs = fig.add_gridspec(3, 1, height_ratios=[0.30, 2.55, 1.30],
                              hspace=0.28, left=0.062, right=0.978,
                              top=0.945, bottom=0.05)
        ax1 = fig.add_subplot(gs[0])
        axh = fig.add_subplot(gs[1])
        ax2 = fig.add_subplot(gs[2])

        # ① 今日温度带
        _style(ax1, "① 当日情绪气候（真实情绪分）")
        ax1.set_xlim(0, 100)
        ax1.set_ylim(0, 1)
        ax1.set_yticks([])
        for lo, hi, _s, _w, _i, _p, col in _CLIMATE_ROWS:
            ax1.axvspan(lo, hi + 0.6, color=col, alpha=0.85)
        ax1.axvline(score, color=_GOLD, lw=3)
        ax1.annotate(f" 今日 {score:.0f} 分  {br.get('step', '')}",
                     xy=(score, 0.82), color=_GOLD, fontsize=11,
                     fontweight="bold", ha="left" if score < 70 else "right",
                     xytext=(8 if score < 70 else -8, 0),
                     textcoords="offset points")

        # ② 历史温度曲线 + 事件标注（更高、更细、信号更醒目）
        _style(axh, "② 历史情绪温度（代理分）· ❄冰点(试错加仓)  ★奇迹日  "
                    "▲过热(减仓)  ◇缩量回调  ▼大亏损日")
        if h:
            n = len(h["dates"])
            x = np.arange(n)
            sc = [float(v) for v in h["score"]]
            # ① 分档背景 + 阈值线
            axh.axhspan(0, 28, color=_CYAN, alpha=0.10)
            axh.axhspan(78, 100, color=_RED, alpha=0.10)
            axh.axhline(28, color=_CYAN, lw=1.1, ls="--", alpha=0.85)
            axh.axhline(78, color=_RED, lw=1.1, ls="--", alpha=0.85)
            axh.axhline(50, color=_DIM, lw=0.7, ls=":", alpha=0.55)
            # ② 曲线：原始 + 5 日 + 20 日均温（前向均值，不含未来数据）
            ma5 = [float(np.mean(sc[max(0, i - 4):i + 1])) for i in x]
            ma20 = [float(np.mean(sc[max(0, i - 19):i + 1])) for i in x]
            axh.plot(x, sc, color="#FFAB91", lw=1.3, alpha=0.9, zorder=3,
                     label="代理温度")
            axh.plot(x, ma5, color=_GOLD, lw=1.7, zorder=4, label="5 日均温")
            axh.plot(x, ma20, color=_CYAN, lw=1.3, alpha=0.55, ls="--",
                     zorder=2, label="20 日均温")
            axh.set_ylim(-16, 102)
            axh.set_ylabel("代理温度（0~100）", fontsize=9, color=_DIM)
            axh.text(n * 0.55, 90, "过热区 ≥78 → 减仓", ha="center",
                     va="center", fontsize=10, color=_RED, fontweight="bold",
                     bbox=dict(boxstyle="round,pad=0.25", fc=_CARD,
                               ec=_RED, alpha=0.85))
            axh.text(n * 0.62, 5, "冰点区 ≤28 → 试错加仓", ha="center",
                     va="center", fontsize=10, color=_CYAN,
                     fontweight="bold",
                     bbox=dict(boxstyle="round,pad=0.25", fc=_CARD,
                               ec=_CYAN, alpha=0.85))
            axh.set_xlim(-1.5, n + 7)

            def _mark(i, color, mk, ms, lbl, up=True, fs=9, dy=None):
                axh.axvline(i, color=color, lw=0.8, alpha=0.32, ls=":")
                axh.plot(i, sc[i], mk, ms=ms, color=color, zorder=7,
                         mec=_BG, mew=0.8)
                if lbl:
                    off = dy if dy is not None else (22 if up else -24)
                    axh.annotate(
                        lbl, (i, sc[i]), textcoords="offset points",
                        xytext=(0, off), ha="center",
                        va="bottom" if up else "top", fontsize=fs,
                        color=color, fontweight="bold", zorder=8,
                        bbox=dict(boxstyle="round,pad=0.22", fc=_CARD,
                                  ec=color, alpha=0.92, lw=0.8),
                        arrowprops=dict(arrowstyle="-", color=color,
                                        lw=0.7, alpha=0.6))

            # ③ 事件：冰点/过热只标最近若干个（交错两层避免重叠），
            #    奇迹日全标大星；缩量回调 / 大亏损只打点
            for j, i in enumerate(h["ice"][-6:]):
                _mark(i, _CYAN, "v", 11, f"❄{h['dates'][i][5:]}",
                      up=False, fs=8.5, dy=-24 - (j % 2) * 26)
            for j, i in enumerate(h["heat"][-4:]):
                _mark(i, _RED, "^", 12, f"▲{h['dates'][i][5:]}",
                      up=True, fs=8.5, dy=22 + (j % 2) * 26)
            for i in h["miracle"]:
                _mark(i, _GOLD, "*", 21, f"★{h['dates'][i][5:]}",
                      up=True, fs=9.5, dy=36)
            # 缩量回调 / 大亏损日：只打点，不加文字（避免拥挤）
            for i in h["cold"]:
                axh.plot(i, sc[i], "D", ms=6.0, mfc="none", mec="#90A4AE",
                         mew=1.2, zorder=5)
            for i in h["crash"]:
                axh.plot(i, max(3, sc[i] - 7), "v", ms=7, color="#78909C",
                         zorder=5)
            # ④ 最新值
            axh.annotate(f"最新 {sc[-1]:.0f}", (n - 1, sc[-1]),
                         textcoords="offset points", xytext=(10, 3),
                         ha="left", va="center", fontsize=10, color=_GOLD,
                         fontweight="bold",
                         bbox=dict(boxstyle="round,pad=0.22", fc=_CARD,
                                   ec=_GOLD, alpha=0.9))
            if sel_date and sel_date in h["dates"]:
                j = h["dates"].index(sel_date)
                axh.axvline(j, color=_GOLD, lw=1.6, ls="-", alpha=0.85)
                axh.annotate(f"选中 {sel_date} {sc[j]:.0f} 分",
                             (j, sc[j]), textcoords="offset points",
                             xytext=(0, -40), ha="center", fontsize=9,
                             color=_BG, fontweight="bold",
                             bbox=dict(boxstyle="round,pad=0.25", fc=_GOLD,
                                       ec=_GOLD, alpha=0.95),
                             arrowprops=dict(arrowstyle="-", color=_GOLD,
                                             lw=0.9))
            step = max(1, n // 12)
            axh.set_xticks(list(range(0, n, step)))
            axh.set_xticklabels([h["dates"][k][5:] for k in
                                 range(0, n, step)], rotation=30,
                                fontsize=8.5, color=_DIM)
            axh.legend(loc="lower left", fontsize=8.5, ncol=3,
                       framealpha=0.30, labelcolor=_FG, facecolor=_PANEL,
                       edgecolor="#30363d")
            # ⑤ 回测结论（缩小，避免压住曲线）
            i_s, h_s, m_s = (h["ice_stats"], h["heat_stats"],
                             h["miracle_stats"])
            axh.text(0.012, 0.972,
                     f"冰点 {i_s['n']} 次：次日胜率 {i_s['win1']:.0f}%，均 "
                     f"{i_s['avg1']:+.2f}%   ｜   过热 {h_s['n']} 次：次日胜率 "
                     f"{h_s['win1']:.0f}%，均 {h_s['avg1']:+.2f}%   ｜   奇迹日 "
                     f"{m_s['n']} 次：次日 {m_s['avg1']:+.2f}% / 3日 "
                     f"{m_s['avg3']:+.2f}% / 5日 {m_s['avg5']:+.2f}%",
                     transform=axh.transAxes, fontsize=9, va="top",
                     color=_FG, fontweight="bold",
                     bbox=dict(boxstyle="round,pad=0.3", fc=_CARD,
                               ec=_GOLD, alpha=0.92))
        else:
            axh.text(0.5, 0.5, "指数日线缺失（需先计算并存档）",
                     transform=axh.transAxes, ha="center", va="center",
                     color=_DIM, fontsize=11)

        # ②b 叠加所选指数 / 自选股收盘（右轴，与情绪温度同 x 轴对照）
        _sy = _cur_sym()
        if h and _sy:
            _nm, _cd, _kd = _sy
            _pm = _prices(_cd, _kd)
            if _pm:
                _last, _px = None, []
                for _d in h["dates"]:
                    _v = _pm.get(_d)
                    if _v is None:
                        _v = _last
                    else:
                        _last = _v
                    _px.append(_v)
                if any(_v is not None for _v in _px):
                    _axp = axh.twinx()
                    _axp.plot(np.arange(len(_px)), _px, color="#B0BEC5",
                              lw=1.2, alpha=0.6, label=f"{_nm} 收盘")
                    _axp.set_ylabel(f"{_nm}（右轴）", fontsize=8,
                                    color="#B0BEC5")
                    _axp.tick_params(colors="#90A4AE", labelsize=7)
                    for _sp in _axp.spines.values():
                        _sp.set_color("#455A64")
                    _r = None
                    for _v in reversed(_px):
                        if _v is not None:
                            _r = _v
                            break
                    _axp.text(0.995, 0.05,
                              f"叠加 {_nm} {'' if _r is None else f'{_r:.2f}'}"
                              "（右轴）", transform=axh.transAxes,
                              ha="right", va="bottom", fontsize=8,
                              color="#B0BEC5")

        # ③ 13 档对照表（含加减仓说明）
        ax2.axis("off")
        ax2.set_title("③ 情绪气候 13 档 → 仓位（冰点加仓 / 过热减仓）",
                      color=_FG, fontsize=11, loc="left", pad=4)
        rows = len(_CLIMATE_ROWS)
        row_h = 1.0 / (rows + 1)
        heads = ((0.005, "分数"), (0.115, "季节"), (0.215, "气候"),
                 (0.40, "强度"), (0.475, "建议仓位 / 操作"))
        for hx, ht in heads:
            ax2.text(hx, 1 - row_h * 0.5, ht, color=_GOLD, fontsize=8.5,
                     fontweight="bold")
        hit = None
        for lo, hi, _s, _w, _i, _p, _c in _CLIMATE_ROWS:
            if lo <= score <= hi:
                hit = lo
        for i, (lo, hi, season, weather, intensity, pos_, col) in enumerate(
                _CLIMATE_ROWS):
            y = 1 - row_h * (i + 1.5)
            act = (hit == lo)
            ax2.add_patch(plt_rect(0.0, y - row_h * 0.4, 1.0, row_h * 0.82,
                                   col, 0.95 if act else 0.34))
            ax2.text(0.005, y, f"{lo}~{hi}", color=_FG, fontsize=8)
            ax2.text(0.115, y, season, color=_FG, fontsize=8)
            ax2.text(0.215, y, weather, color=_FG, fontsize=8)
            ax2.text(0.40, y, str(intensity), color=_GOLD, fontsize=8)
            ax2.text(0.475, y, pos_, color=_GOLD if act else _FG,
                     fontsize=8, fontweight="bold" if act else "normal")
        ax2.set_xlim(0, 1)
        ax2.set_ylim(0, 1)
        canvas.draw()

        # 日期下拉（首次/新数据时刷新）
        if h and cb.cget("values") in ("", (), None):
            cb.configure(values=list(reversed(h["dates"][-90:])))
        elif h:
            cur = list(cb.cget("values"))
            if not cur or cur[0] != h["dates"][-1]:
                cb.configure(values=list(reversed(h["dates"][-90:])))

    _draw(get_snap())
    cb.bind("<<ComboboxSelected>>", _sel)
    cb_sym.bind("<<ComboboxSelected>>",
                lambda _e: _draw(get_snap(), sel_date=hist.get("sel")))
    fr.combo_sym = cb_sym
    fr.figure = fig
    fr.help_text = txt
    fr.combo = cb
    fr.info = info
    return fr, _draw


def plt_rect(x, y, w, h, color, alpha):
    from matplotlib.patches import Rectangle
    return Rectangle((x, y), w, h, facecolor=color, edgecolor="#30363d",
                     alpha=alpha, lw=0.6)


# ══════════════════════════════════════════════════════════════
# ② 指数日走势统计
# ══════════════════════════════════════════════════════════════
def _kline_df(snap):
    import pandas as pd
    recs = (snap or {}).get("kline") or []
    if not recs:
        return None
    try:
        df = pd.DataFrame(recs)
        df["date"] = df["date"].astype(str).str[:10]
        for c in ("open", "high", "low", "close", "volume"):
            df[c] = df[c].astype(float)
        return df
    except Exception:
        return None


def _sina_code(code6):
    c = "".join(ch for ch in str(code6) if ch.isdigit())[-6:]
    if len(c) != 6:
        return ""
    if c[0] in "69":
        return "sh" + c
    if c[0] in "03":
        return "sz" + c
    if c[0] in "48":
        return "bj" + c
    return "sz" + c


def _load_stock_arch():
    """读取妖股 / 主线 上次扫描库存（~/.stockyidong_yaogu_last_*.json）"""
    out = {}
    for key, fn in (("yaogu", "~/.stockyidong_yaogu_last_yaogu.json"),
                    ("mainline", "~/.stockyidong_yaogu_last_mainline.json")):
        try:
            with open(os.path.expanduser(fn), "r", encoding="utf-8") as f:
                out[key] = json.load(f)
        except Exception:
            out[key] = {}
    return out


def _load_news(limit=500):
    """资讯库 crawled_articles → [(source, title, url, publish_time)]（妖股/主线）"""
    try:
        try:
            from data.db import DB_PATH
        except Exception:
            from src.data.db import DB_PATH
    except Exception:
        return []
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            rows = conn.execute(
                "SELECT source,title,url,publish_time FROM crawled_articles "
                "WHERE source LIKE '妖股·%' OR source LIKE '主线·%' "
                "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        finally:
            conn.close()
        return rows or []
    except Exception:
        return []


def build_mainline_tab(parent, get_snap, make_canvas, win=None):
    """🐉 主线妖股：资讯库存（妖股/主线扫描）+ 当日行情快照

    左表 = 主线板块（涨幅 / 成交额=资金强度 / 龙头）
    右表 = 相关妖股与主线核心个股（涨幅 / 连板 / 5日涨停 / 提及 / 评分）
    双击任意一行 → 打开该股一目均衡（复用 _show_stock_ichimoku）
    """
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)
    arch = {"d": _load_stock_arch()}

    bar = tk.Frame(fr, bg=_PANEL)
    bar.pack(fill=tk.X, padx=6, pady=(4, 0))
    tk.Label(bar, text="🐉 主线妖股 · 资讯库存 + 当日盘面", bg=_PANEL,
             fg=_GOLD, font=("", 12, "bold")).pack(side=tk.LEFT, padx=8, pady=6)
    ts_lbl = tk.Label(bar, text="", bg=_PANEL, fg=_DIM, font=("", 10))
    ts_lbl.pack(side=tk.LEFT, padx=8)
    tk.Button(bar, text="📈 一目均衡（选中行）", bg=_CARD, fg=_GOLD,
              relief="flat", font=("", 11), padx=8,
              command=lambda: _open_sel()).pack(side=tk.RIGHT, padx=6, pady=4)
    tk.Button(bar, text="🔄 重载库存", bg=_CARD, fg=_FG, relief="flat",
              font=("", 11), padx=8,
              command=lambda: _reload()).pack(side=tk.RIGHT, padx=4, pady=4)
    tk.Button(bar, text="🐉 妖股弹窗", bg="#4A148C", fg="#F3E5F5",
              relief="flat", font=("", 11, "bold"), padx=10,
              command=lambda: _open_scan("yaogu")).pack(
        side=tk.RIGHT, padx=4, pady=4)
    tk.Button(bar, text="🧭 主线弹窗", bg="#0D47A1", fg="#E3F2FD",
              relief="flat", font=("", 11, "bold"), padx=10,
              command=lambda: _open_scan("mainline")).pack(
        side=tk.RIGHT, padx=4, pady=4)

    # ── 子 Tab：盘面总览 / 资讯流 / 相关股票与词云 ──
    sub = ttk.Notebook(fr)
    sub.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
    tab1 = tk.Frame(sub, bg=_BG)
    tab2 = tk.Frame(sub, bg=_BG)
    tab3 = tk.Frame(sub, bg=_BG)
    sub.add(tab1, text="📊 盘面总览")
    sub.add(tab2, text="📰 资讯流（资讯库）")
    sub.add(tab3, text="☁ 相关股票与词云")

    # ── KPI ──
    kpi = tk.Frame(tab1, bg=_BG)
    kpi.pack(fill=tk.X, padx=8, pady=(4, 2))
    _DEFS = [("stage", "情绪周期阶段", "#FFF3CD", "#8D6E63"),
             ("main", "主线板块", "#E8F5E9", "#2E7D32"),
             ("money", "板块资金强度", "#E0F2F1", "#00695C"),
             ("pool", "妖股池", "#FCE4EC", "#AD1457"),
             ("mood", "分歧度", "#F3E5F5", "#6A1B9A"),
             ("core", "主线核心", "#FFF3E0", "#E65100")]
    cells = {}
    for i, (k, t, bg, fg) in enumerate(_DEFS):
        box = tk.Frame(kpi, bg=bg, highlightthickness=2, highlightbackground=bg)
        box.grid(row=0, column=i, sticky="nsew", padx=3, pady=2)
        tk.Label(box, text=t, bg=bg, fg=fg, font=("", 10)).pack(
            anchor="w", padx=8, pady=(3, 0))
        v = tk.Label(box, text="—", bg=bg, fg=fg, font=("", 15, "bold"))
        v.pack(anchor="w", padx=8)
        s = tk.Label(box, text="", bg=bg, fg="#607D8B", font=("", 9))
        s.pack(anchor="w", padx=8, pady=(0, 3))
        wk = _kpi_help_widgets(box, bg, k, win)
        cells[k] = (v, s, box, wk)
        kpi.columnconfigure(i, weight=1)

    # ── 两张表 ──
    st = ttk.Style()
    try:
        st.configure("ML.Treeview", background=_PANEL, fieldbackground=_PANEL,
                     foreground=_FG, rowheight=23, borderwidth=0)
        st.configure("ML.Treeview.Heading", background=_CARD,
                     foreground=_GOLD, font=("", 10, "bold"))
    except Exception:
        pass

    mid = tk.Frame(tab1, bg=_BG)
    mid.pack(fill=tk.BOTH, expand=False, padx=8, pady=2)
    lf1 = tk.LabelFrame(mid, text="🏭 主线板块（按涨幅 · 成交额=资金强度）",
                        bg=_PANEL, fg=_GOLD, font=("", 10, "bold"))
    lf1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 3))
    cols1 = ("name", "pct", "turn", "lead", "lead_pct")
    tv1 = ttk.Treeview(lf1, columns=cols1, show="headings", height=8,
                       style="ML.Treeview")
    for c, t, w in (("name", "板块", 110), ("pct", "涨幅", 70),
                    ("turn", "成交(亿)", 80), ("lead", "龙头", 90),
                    ("lead_pct", "龙头涨幅", 80)):
        tv1.heading(c, text=t)
        tv1.column(c, width=w, anchor="center")
    tv1.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    tv1.tag_configure("up", foreground=_RED)
    tv1.tag_configure("dn", foreground=_GREEN)

    lf2 = tk.LabelFrame(mid, text="🐉 相关妖股 / 主线核心（双击看一目均衡）",
                        bg=_PANEL, fg=_GOLD, font=("", 10, "bold"))
    lf2.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(3, 0))
    cols2 = ("name", "code", "pct", "boards", "limit5", "mentions",
             "score", "trend")
    tv2 = ttk.Treeview(lf2, columns=cols2, show="headings", height=8,
                       style="ML.Treeview")
    for c, t, w in (("name", "名称", 90), ("code", "代码", 66),
                    ("pct", "涨幅", 62), ("boards", "连板", 52),
                    ("limit5", "5日涨停", 68), ("mentions", "提及", 52),
                    ("score", "评分", 52), ("trend", "趋势", 80)):
        tv2.heading(c, text=t)
        tv2.column(c, width=w, anchor="center")
    tv2.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    tv2.tag_configure("strong", foreground=_RED)
    tv2.tag_configure("weak", foreground=_GREEN)
    tv2.tag_configure("hot", foreground=_GOLD)

    fig = Figure(figsize=(12.8, 3.0), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, tab1)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    def _open_row(tv, code_col_i, name_col_i):
        sel = tv.selection()
        if not sel:
            return
        vals = tv.item(sel[0], "values")
        code = "".join(ch for ch in str(vals[code_col_i]) if ch.isdigit())
        name = str(vals[name_col_i]).strip()
        if len(code) != 6:
            return
        try:
            try:
                from ui.speculator_watch import _show_stock_ichimoku
            except Exception:
                from src.ui.speculator_watch import _show_stock_ichimoku
            _show_stock_ichimoku(win, _sina_code(code), name)
        except Exception as e:
            print(f"[主线妖股] 打开一目均衡失败: {e}")

    def _open_sel():
        for tv, ci, ni in ((tv2, 1, 0), (tv1, 3, 3)):
            if tv.selection():
                _open_row(tv, ci, ni)
                return

    tv2.bind("<Double-1>", lambda _e: _open_row(tv2, 1, 0))
    tv1.bind("<Double-1>", lambda _e: _open_row(tv1, 3, 3))

    # ══════════ 子 Tab 2：资讯流（直接读资讯库 crawled_articles）══════════
    news_url = {}
    info2 = tk.Label(tab2, text="资讯库读取中…", bg=_PANEL, fg=_DIM,
                     font=("", 10), anchor="w")
    info2.pack(fill=tk.X, padx=6, pady=(4, 0))

    nwrap = tk.Frame(tab2, bg=_BG)
    nwrap.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
    lf_n1 = tk.LabelFrame(nwrap, text="🐉 妖股资讯（双击打开原文）", bg=_PANEL,
                          fg=_PURPLE, font=("", 10, "bold"))
    lf_n1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 3))
    lf_n2 = tk.LabelFrame(nwrap, text="🧭 主线资讯（双击打开原文）", bg=_PANEL,
                          fg=_BLUE, font=("", 10, "bold"))
    lf_n2.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(3, 0))

    _ncols = ("time", "src", "title")
    _nhdr = (("time", "时间", 96), ("src", "来源", 66), ("title", "标题", 420))
    tv_n1 = ttk.Treeview(lf_n1, columns=_ncols, show="headings", height=16,
                         style="ML.Treeview")
    tv_n2 = ttk.Treeview(lf_n2, columns=_ncols, show="headings", height=16,
                         style="ML.Treeview")
    for tv_ in (tv_n1, tv_n2):
        for c, t, w in _nhdr:
            tv_.heading(c, text=t)
            tv_.column(c, width=w, anchor="w" if c == "title" else "center")
        tv_.pack(fill=tk.BOTH, expand=True, padx=3, pady=3)

    def _open_url(_e=None):
        for tv_ in (tv_n1, tv_n2):
            sel = tv_.selection()
            if sel:
                u = news_url.get(sel[0], "")
                if u:
                    try:
                        webbrowser.open(u)
                    except Exception as e:
                        print(f"[主线妖股] 打开链接失败: {e}")
                return

    tv_n1.bind("<Double-1>", _open_url)
    tv_n2.bind("<Double-1>", _open_url)

    # ══════════ 子 Tab 3：相关股票 + 词云 ══════════
    s3 = tk.Frame(tab3, bg=_BG)
    s3.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    lf_s = tk.LabelFrame(s3, text="🔥 资讯提及股票（双击看一目均衡）", bg=_PANEL,
                         fg=_GOLD, font=("", 10, "bold"))
    lf_s.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 4))
    _scols = ("name", "code", "mentions", "mood", "score", "boards", "verdict")
    tv_s = ttk.Treeview(lf_s, columns=_scols, show="headings", height=18,
                        style="ML.Treeview")
    for c, t, w in (("name", "名称", 84), ("code", "代码", 62),
                    ("mentions", "提及", 46), ("mood", "情绪", 52),
                    ("score", "评分", 46), ("boards", "连板", 46),
                    ("verdict", "结论", 120)):
        tv_s.heading(c, text=t)
        tv_s.column(c, width=w, anchor="center" if c != "verdict" else "w")
    tv_s.pack(fill=tk.BOTH, expand=True, padx=3, pady=3)
    tv_s.tag_configure("hot", foreground=_GOLD)
    tv_s.tag_configure("strong", foreground=_RED)
    tv_s.tag_configure("weak", foreground=_GREEN)

    lf_c = tk.LabelFrame(s3, text="☁ 资讯词云（双击个股看一目均衡）", bg=_PANEL,
                         fg=_CYAN, font=("", 10, "bold"))
    lf_c.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    wc_cv = tk.Canvas(lf_c, bg=_PANEL, highlightthickness=0)
    wc_cv.pack(fill=tk.BOTH, expand=True, padx=3, pady=3)
    wc_tip = tk.Label(lf_c, text="", bg=_PANEL, fg=_DIM, font=("", 9),
                      anchor="w")
    wc_tip.pack(fill=tk.X, padx=4, pady=(0, 3))

    def _open_stock(code, name):
        if len(code) != 6:
            return
        try:
            try:
                from ui.speculator_watch import _show_stock_ichimoku
            except Exception:
                from src.ui.speculator_watch import _show_stock_ichimoku
            _show_stock_ichimoku(win, _sina_code(code), name)
        except Exception as e:
            print(f"[主线妖股] 打开一目均衡失败: {e}")

    def _fill_news():
        rows = _load_news(600)
        tv_n1.delete(*tv_n1.get_children())
        tv_n2.delete(*tv_n2.get_children())
        news_url.clear()
        ny = nm = 0
        for src, title, url, pt in rows:
            is_y = str(src).startswith("妖股")
            tv_ = tv_n1 if is_y else tv_n2
            iid = tv_.insert("", "end", values=(
                str(pt or "")[:16], str(src).split("·")[-1][:6],
                str(title or "")[:90]))
            news_url[iid] = str(url or "")
            if is_y:
                ny += 1
            else:
                nm += 1
        info2.config(text=f"资讯库共 {len(rows)} 条 · 妖股 {ny} 条 / 主线 {nm} 条"
                          f"（双击行打开原文；来源为多源抓取后按关键词筛选入库）")

    def _fill_stocks():
        tv_s.delete(*tv_s.get_children())
        yg = arch["d"].get("yaogu") or {}
        ml = arch["d"].get("mainline") or {}
        cnt, code_of, disc = {}, {}, {}
        for dd in (yg, ml):
            for k, v in (dd.get("counter") or {}).items():
                cnt[str(k)] = cnt.get(str(k), 0) + int(_num(v))
            for k, v in (dd.get("name_map") or {}).items():
                code_of[str(k)] = str(v)
            for r in (dd.get("disc") or []):
                if r.get("ok"):
                    disc.setdefault(str(r.get("name")), r)
        for name, c in sorted(cnt.items(), key=lambda x: -x[1])[:80]:
            r = disc.get(name) or {}
            pct = _num(r.get("pct"))
            sc = _num(r.get("score"))
            tg = ("hot",) if pct >= 5 else (("strong",) if pct >= 0
                                            else ("weak",))
            tv_s.insert("", "end", values=(
                name[:8], code_of.get(name, "—")[-6:], c,
                str(r.get("mood", "—")), f"{sc:.0f}" if r else "—",
                int(_num(r.get("boards"))), str(r.get("verdict", ""))[:14]),
                tags=tg)

    def _draw_cloud():
        wc_cv.delete("all")
        wc_cv.update_idletasks()
        W = max(320, wc_cv.winfo_width())
        H = max(220, wc_cv.winfo_height())
        yg = arch["d"].get("yaogu") or {}
        ml = arch["d"].get("mainline") or {}
        cnt, code_of = {}, {}
        for dd in (yg, ml):
            for k, v in (dd.get("counter") or {}).items():
                cnt[str(k)] = cnt.get(str(k), 0) + int(_num(v))
            for k, v in (dd.get("name_map") or {}).items():
                code_of[str(k)] = str(v)
        items = sorted(cnt.items(), key=lambda x: -x[1])[:26]
        if not items:
            wc_cv.create_text(W / 2, H / 2, text="库存无资讯个股（先跑一次妖股/主线扫描）",
                              fill=_DIM, font=("", 11))
            wc_tip.config(text="")
            return

        colors = (_PURPLE, _BLUE, _GOLD, _GREEN, _ORANGE, _CYAN, _RED, _FG)
        placed = []

        def _ov(a, b):
            return not (a[2] < b[0] or a[0] > b[2] or
                        a[3] < b[1] or a[1] > b[3])

        for idx, (name, c) in enumerate(items):
            size = min(30, 10 + int(c ** 0.6) * 2)
            code = code_of.get(name, "")
            for i in range(300):
                ang = i * 0.48
                r = 1.9 * i
                x = W / 2 + math.cos(ang) * r * 2.1
                y = H / 2 + math.sin(ang) * r * 1.05
                it = wc_cv.create_text(
                    x, y, text=name, font=("", size, "bold"),
                    fill=colors[idx % len(colors)],
                    tags=("wc", f"{code}"))
                bb = wc_cv.bbox(it)
                if (bb and bb[0] > 4 and bb[1] > 4 and
                        bb[2] < W - 4 and bb[3] < H - 4 and
                        not any(_ov(bb, p) for p in placed)):
                    placed.append(bb)
                    break
                wc_cv.delete(it)
        wc_cv.tag_bind("wc", "<Double-1>", _on_wc)
        wc_cv.tag_bind("wc", "<Button-1>", _on_wc_sel)
        wc_tip.config(text=f"共 {len(items)} 个标的 · 字号=提及次数 · 双击打开一目均衡")

    def _on_wc(_e=None):
        cur = wc_cv.find_withtag("current")
        if not cur:
            return
        tags = wc_cv.gettags(cur[0])
        code = tags[1] if len(tags) > 1 else ""
        name = wc_cv.itemcget(cur[0], "text")
        _open_stock(code, name)

    def _on_wc_sel(_e=None):
        cur = wc_cv.find_withtag("current")
        if not cur:
            return
        tags = wc_cv.gettags(cur[0])
        code = tags[1] if len(tags) > 1 else ""
        wc_cv.itemconfigure(cur[0], underline=True)
        wc_tip.config(text=f"选中 {wc_cv.itemcget(cur[0], 'text')}"
                           f"（{code or '无代码'}）· 双击看一目均衡")

    tv_s.bind("<Double-1>", lambda _e: _open_row(tv_s, 1, 0))

    def _open_scan(mode):
        """跳转到妖股 / 主线扫描弹窗（复用 yaogu_scan.open_*）"""
        try:
            try:
                import ui.yaogu_scan as ys
            except Exception:
                import src.ui.yaogu_scan as ys
            if mode == "mainline":
                ys.open_mainline_scan(win)
            else:
                ys.open_yaogu_scan(win, "yaogu")
        except Exception as e:
            print(f"[主线妖股] 打开 {mode} 弹窗失败: {e}")

    def _on_sub(_e=None):
        try:
            if sub.index(sub.select()) == 2:
                fr.after(60, _draw_cloud)
        except Exception:
            pass

    sub.bind("<<NotebookTabChanged>>", _on_sub)

    def _draw(snap):
        snap = snap or {}
        d = arch["d"]
        yg = d.get("yaogu") or {}
        ml = d.get("mainline") or {}
        sent = snap.get("sent") or {}
        br = sent.get("breadth") or {}
        secs = sorted(snap.get("sectors") or [],
                      key=lambda s: -_num(s.get("pct")))

        def _set(k, v, sub=""):
            c = cells.get(k)
            if c:
                c[0].config(text=str(v))
                t = _apply_kpi_alert(c[2], c[3], k, str(v), str(sub))
                c[1].config(text=(f"{sub}  ⚠ {t}" if t else str(sub)),
                            fg=(_ORANGE if t else "#607D8B"))

        _set("stage", br.get("step", "—"), f"情绪分 {_num(br.get('score')):.0f}")
        if secs:
            _set("main", secs[0]["name"][:6], f"{_num(secs[0]['pct']):+.2f}%")
            top_turn = max(secs, key=lambda s: _num(s.get("turn")))
            _set("money", f"{_num(top_turn.get('turn')):.0f} 亿",
                 f"{top_turn['name'][:6]} 成交")
        pool = [r for r in (yg.get("disc") or []) if r.get("ok")]
        _set("pool", f"{len(pool)} 只",
             f"资讯提及 {len(yg.get('counter') or {})} 个标的")
        _set("mood", yg.get("disc_mood") or ml.get("disc_mood") or "—",
             f"妖股 {str(yg.get('ts', '—'))[5:16]}")
        if ml.get("rows"):
            r0 = ml["rows"][0]
            _set("core", str(r0.get("name"))[:6],
                 f"提及 {int(_num(r0.get('mentions')))} 次")
        ts_lbl.config(text=(
            f"妖股库存 {str(yg.get('ts', '—'))[:16]} · "
            f"主线库存 {str(ml.get('ts', '—'))[:16]} · "
            f"盘面 {snap.get('trade_date', '—')}"))

        # 表 1：板块
        tv1.delete(*tv1.get_children())
        for s in secs[:14]:
            tv1.insert("", "end", values=(
                s.get("name", "")[:10], f"{_num(s.get('pct')):+.2f}%",
                f"{_num(s.get('turn')):.0f}", s.get("lead", "—"),
                f"{_num(s.get('lead_pct')):+.1f}%"),
                tags=("up",) if _num(s.get("pct")) >= 0 else ("dn",))

        # 表 2：妖股 / 主线核心
        tv2.delete(*tv2.get_children())
        mention = {}
        for tag, dd in (("妖", yg), ("主", ml)):
            for r in (dd.get("rows") or []):
                c = "".join(ch for ch in str(r.get("code", "")) if ch.isdigit())
                if len(c) == 6:
                    mention[c] = max(mention.get(c, 0),
                                     int(_num(r.get("mentions"))))
        seen = set()
        rows2 = []
        for tag, dd in (("妖", yg), ("主", ml)):
            for r in (dd.get("disc") or []):
                if not r.get("ok"):
                    continue
                c = "".join(ch for ch in str(r.get("code", "")) if ch.isdigit())
                if len(c) != 6 or c in seen:
                    continue
                seen.add(c)
                rows2.append((c, r))
        rows2.sort(key=lambda x: -_num(x[1].get("score")))
        for c, r in rows2[:40]:
            pct = _num(r.get("pct"))
            sc = _num(r.get("score"))
            tg = ("hot",) if (pct >= 5 or int(_num(r.get("boards"))) >= 2) else (
                ("strong",) if pct >= 0 else ("weak",))
            tv2.insert("", "end", values=(
                str(r.get("name", ""))[:8], c, f"{pct:+.2f}%",
                int(_num(r.get("boards"))), int(_num(r.get("limit5"))),
                mention.get(c, 0), f"{sc:.0f}", str(r.get("trend", ""))[:8]),
                tags=tg)

        # 图：板块强度 + 妖股评分/涨幅
        _setup(fig)
        gs = fig.add_gridspec(1, 2, wspace=0.26, left=0.07, right=0.975,
                              top=0.87, bottom=0.16)
        ax1 = fig.add_subplot(gs[0, 0])
        _style(ax1, "板块强度 Top10（涨幅% · 标注成交额）")
        t10 = secs[:10][::-1]
        if t10:
            ys = np.arange(len(t10))
            vals = [_num(s.get("pct")) for s in t10]
            ax1.barh(ys, vals, color=[_RED if v >= 0 else _GREEN for v in vals],
                     alpha=0.85, height=0.62)
            ax1.set_yticks(ys)
            ax1.set_yticklabels([s["name"][:6] for s in t10], fontsize=8.5,
                                color=_FG)
            for y, v, s in zip(ys, vals, t10):
                ax1.text(v + (0.1 if v >= 0 else -0.1), y,
                         f"{v:+.1f}% · {_num(s.get('turn')):.0f}亿",
                         va="center", ha="left" if v >= 0 else "right",
                         fontsize=7.5, color=_FG)
            ax1.axvline(0, color=_DIM, lw=0.6)
            lo, hi = min(vals + [0.0]), max(vals + [0.0])
            ax1.set_xlim(lo - (abs(lo) * 0.35 + 0.9) if lo < 0 else -0.6,
                         hi + (abs(hi) * 0.35 + 1.9) if hi > 0 else 0.6)

        ax2 = fig.add_subplot(gs[0, 1])
        _style(ax2, "妖股/主线核心：涨幅 vs 评分（点大小=提及次数）")
        if rows2:
            xs = [_num(r.get("pct")) for _c, r in rows2]
            ys = [_num(r.get("score")) for _c, r in rows2]
            ss = [30 + 18 * mention.get(c, 0) for c, _r in rows2]
            mainl = [c for c, _r in rows2
                     if any(str(x.get("code", "")).find(c) >= 0
                            for x in (ml.get("disc") or []))]
            cols = [_GOLD if c in mainl else _BLUE for c, _r in rows2]
            ax2.scatter(xs, ys, s=ss, c=cols, alpha=0.75, edgecolors="none")
            ax2.axvline(0, color=_DIM, lw=0.6)
            ax2.axhline(60, color=_GREEN, lw=0.7, ls=":")
            for _i, (_c, r) in enumerate(rows2[:6]):
                ax2.annotate(str(r.get("name", ""))[:6],
                             (_num(r.get("pct")), _num(r.get("score"))),
                             fontsize=7.5, color=_FG,
                             textcoords="offset points",
                             xytext=(5, 4) if _i % 2 == 0 else (5, -10))
            ax2.set_xlabel("当日涨幅 %", fontsize=8, color=_DIM)
            ax2.set_ylabel("评分", fontsize=8, color=_DIM)
            ax2.text(0.02, 0.96, "金=主线池  蓝=妖股池", transform=ax2.transAxes,
                     fontsize=8, va="top", color=_DIM)
        else:
            ax2.text(0.5, 0.5, "库存无个股数据（先跑一次妖股/主线扫描）",
                     transform=ax2.transAxes, ha="center", va="center",
                     color=_DIM, fontsize=10)
        canvas.draw()
        try:
            _fill_news()
            _fill_stocks()
        except Exception as e:
            print(f"[主线妖股] 资讯/股票填充失败: {e}")

    def _reload():
        arch["d"] = _load_stock_arch()
        _draw(get_snap())
        try:
            _draw_cloud()
        except Exception:
            pass

    _draw(get_snap())
    fr.after(120, _draw_cloud)
    fr.figure = fig
    fr.top_label = ts_lbl
    fr.reload = _reload
    fr._cells = cells
    return fr, _draw


_ZUXUN = [
    ("🌊 趋势篇", _PURPLE, [
        "顺势者赚，逆势者亡：只做多头排列，跌破 MA20 不接飞刀。",
        "长线看周线，短线看日线，买卖点看 30 分钟。",
        "下跌趋势里的每一次反弹都是减仓机会，不是低吸机会。",
        "不猜底：等右侧信号（放量收复 5 日线）再动手，宁可少赚不接刀。",
        "大盘不好不做票，个股再好也扛不住系统性风险。",
    ]),
    ("💰 仓位篇", _GOLD, [
        "永远不满仓：满仓一次就能把一年利润还回去。",
        "分批建仓、分批止盈：一次买入=把命运交给运气。",
        "单票不超 15%，同板块不超 30%（避免同涨同跌）。",
        "空仓也是操作：看不清的时候，现金就是最好的仓位。",
        "盈利加仓要有节奏：先止盈一半，再用利润去博。",
    ]),
    ("🎯 买卖篇", _GREEN, [
        "会买的是徒弟，会卖的是师傅，会空仓的是祖师爷。",
        "买入靠逻辑，卖出靠纪律：破了买入理由就走，不看成本价。",
        "不追涨停板次日高开，不打板不吃面。",
        "量价配合才可信：无量上涨是诱多，放量下跌是出货。",
        "低吸富三代，追高毁一生。",
        "止损设在买入日最低价下方 3%，到了就砍，不找理由。",
    ]),
    ("🔥 题材篇", _ORANGE, [
        "题材只做龙头、中军，不碰跟风补涨。",
        "一个新题材，先看有没有政策（文件/会议），再看有没有资金（龙虎榜）。",
        "主线三天不换，跟风一天就死。",
        "情绪冰点买修复，情绪高潮卖兑现。",
        "龙头的第一次分歧是机会，第二次分歧是风险。",
    ]),
    ("🧠 心态篇", _CYAN, [
        "七亏二平一赚：多数人亏在频繁交易与追涨杀跌。",
        "不预测、只应对：明天涨跌不重要，涨了怎么加、跌了怎么减才重要。",
        "亏损时不要报复性加仓，先离场冷静 24 小时。",
        "赚钱时不要膨胀，回撤 10% 就强制降仓休息。",
        "把每笔交易写进复盘：买入理由、止损位、结果、错误类型。",
    ]),
    ("⚠️ 风险管理篇", _RED, [
        "先算亏多少，再算赚多少：赔率不到 2:1 不做。",
        "一次亏损不超过总资金 2%（单笔风险预算）。",
        "连续 3 笔亏损就停手，检查是不是市场环境变了。",
        "永远留一手：留 20% 现金应对黑天鹅与补仓机会。",
        "不加杠杆、不融资满仓，杠杆会放大错误。",
    ]),
]


def build_zuxun_tab(parent, get_snap=None, make_canvas=None, app=None):
    fr = tk.Frame(parent, bg=_BG)
    head = tk.Label(fr, text="📜 A股祖训 · 用血换来的 30 条铁律（按类别整理）",
                    bg=_PANEL, fg=_GOLD, font=("", 13, "bold"), anchor="w",
                    padx=12, pady=8)
    head.pack(fill=tk.X, padx=6, pady=(4, 0))

    pw = tk.PanedWindow(fr, orient="vertical", sashwidth=6, bg=_BG, bd=0,
                        sashrelief="flat")
    pw.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    body = tk.Frame(pw, bg=_BG, height=300)
    body.pack_propagate(False)
    pw.add(body, minsize=140, stretch="never")
    for i in range(3):
        body.columnconfigure(i, weight=1, uniform="z")

    txt = tk.Text(body, bg=_PANEL, fg=_FG, bd=0, font=("", 12), wrap="word",
                  padx=12, pady=8)
    sb = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set, state="normal")
    txt.grid(row=0, column=0, columnspan=2, sticky="nsew")
    sb.grid(row=0, column=2, sticky="ns")
    body.rowconfigure(0, weight=1)

    txt.tag_configure("cat", font=("", 14, "bold"), foreground=_GOLD,
                      spacing1=10, spacing3=4)
    for title, color, items in _ZUXUN:
        txt.insert("end", f"{title}\n", ("cat",))
        txt.tag_configure(f"c_{title}", foreground=color)
        for s in items:
            txt.insert("end", f"  · {s}\n", (f"c_{title}",))
        txt.insert("end", "\n")
    txt.configure(state="disabled")

    def _wheel(e):
        txt.yview_scroll(-1 if e.delta > 0 else 1, "units")
        return "break"
    txt.bind("<MouseWheel>", _wheel)
    fr.body_text = txt

    # ── 下半：与「📜A股祖训」按钮弹窗同款的分类 Tab ──
    sub = ttk.Notebook(pw)
    pw.add(sub, minsize=220, stretch="always")
    _build_zuxun_sub_tabs(sub, app, tk, ttk)
    return fr, (lambda snap: None)


# 祖训分类（与 tab_dapan._show_zuxun_dialog 的分类完全一致）
_ZUXUN_CATS = [
    ("🆘 高开低开", [0, 1, 2, 3]),
    ("⏰ 盘中时段", [4, 5, 6, 7]),
    ("🔄 做T警示", [8, 9, 10, 11]),
    ("📈 趋势判断", [12, 13, 14, 15]),
    ("🕐 时间窗口", [16, 17, 18, 19]),
    ("💥 去杠杆强平", [20, 21, 22]),
    ("📊 量能观察", [23, 24, 25, 26]),
    ("⛔ 铁律纪律", [27, 28, 29, 30, 31, 32]),
]


def _build_zuxun_sub_tabs(nb, app, tk, ttk):
    """把祖训弹窗的分类 Tab + 今日匹配警示 + 游资 搬进操盘计划的祖训页"""
    from tkinter import scrolledtext

    zx_list = []
    try:
        from ui.tab_dapan import DapanMixin as _DM
        zx_list = list(getattr(_DM, "_ZUXUN_LIST", []) or [])
    except Exception:
        zx_list = []

    diag = None
    if app is not None and hasattr(app, "_diagnose_today_market"):
        try:
            diag = app._diagnose_today_market()
        except Exception:
            diag = None
    matched = set((diag or {}).get("matched_indices") or [])

    font_size = {"v": 13}

    def _add_tab(title, indices, open_):
        frame = ttk.Frame(nb)
        nb.add(frame, text=title)
        if not open_:
            frame = frame
        box = tk.Frame(frame, bg="#FAFAFA")
        box.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        txt = scrolledtext.ScrolledText(box, wrap=tk.WORD,
                                        font=("Menlo", font_size["v"]),
                                        bg="#FAFAFA", fg="#1A237E", padx=12, pady=8)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.tag_configure("hit", background="#FFEBEE", foreground="#C62828",
                          font=("Menlo", font_size["v"], "bold"))
        txt.tag_configure("code", foreground="#B71C1C",
                          font=("Menlo", font_size["v"], "bold"))
        if not zx_list:
            txt.insert("end", "（祖训库未加载：请确认 tab_dapan 模块可用）\n")
        for idx in indices:
            if idx >= len(zx_list):
                continue
            code, title_, slogan, reason, action = zx_list[idx]
            hit = idx in matched
            txt.insert("end", "═" * 58 + "\n")
            txt.insert("end", f"{code}  {title_}" + ("  🎯[今日命中]" if hit else "") + "\n",
                       ("hit",) if hit else ("code",))
            txt.insert("end", f"  📌 口诀: {slogan}\n")
            txt.insert("end", f"  💡 原因: {reason}\n")
            txt.insert("end", f"  🎯 应对: {action}\n")
        txt.configure(state=tk.DISABLED)
        return txt

    for title, idxs in _ZUXUN_CATS:
        _add_tab(title, idxs, True)

    # 今日匹配警示（有实时诊断才有内容）
    f_hit = ttk.Frame(nb)
    nb.add(f_hit, text="🎯 今日匹配警示")
    t_hit = scrolledtext.ScrolledText(f_hit, wrap=tk.WORD, font=("Menlo", font_size["v"]),
                                      bg="#FAFAFA", fg="#C62828", padx=12, pady=8)
    t_hit.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    if diag:
        t_hit.insert("end", f"🎯 今日判断：{diag.get('verdict', '--')}\n\n")
        hits = [zx_list[i] for i in sorted(matched) if i < len(zx_list)]
        if hits:
            for code, title_, slogan, reason, action in hits:
                t_hit.insert("end", f"{code}  {title_}\n  📌 口诀: {slogan}\n"
                                    f"  🎯 应对: {action}\n{'-' * 50}\n")
        else:
            t_hit.insert("end", "（今日无命中条目）\n")
    else:
        t_hit.insert("end", "（未取到实时诊断，请在主界面刷新大盘数据后再看）\n")
    t_hit.configure(state=tk.DISABLED)

    # 游资（批量导入 Word/PDF + 提取 Skill + 图形化）
    try:
        from ui.zuxun_hotmoney import build_hotmoney_tab
        f_hot = ttk.Frame(nb)
        nb.add(f_hot, text="🔥 游资")
        build_hotmoney_tab(f_hot, root=nb.winfo_toplevel())
    except Exception as _e:
        print(f"[📜祖训] 游资Tab加载失败: {_e}", flush=True)


# ══════════════════════════════════════════════════════════════
# 📚 量化参考（指数基准口径 + 工具生态）—— 静态知识页
#    左：四层结构 / 指数对应表 / 大盘状态量 / 选基准四个坑
#    右：工具链路分工 / 场景对号入座 / 三条硬约束 / 来源口径
# ══════════════════════════════════════════════════════════════
_QREF_LEFT = [
    ("h1", "① 四层结构：指数在量化流程里的真实位置"),
    ("key", "量化不靠“看大盘猜涨跌”——指数在它们手里是标尺、股票池和对冲标的，不是择时信号。"),
    ("p", "所以“关注哪些指数”实际问的是“用哪些指数定义 Beta、衡量 Alpha、约束风险”。"
          "国内主流做法是四层结构："),
    ("li", "基准层：中证全指、中证800 —— 定义 Beta，回答“跟谁比”"),
    ("li", "对冲层：IF(沪深300) / IC(中证500) / IM(中证1000) —— 市场中性策略的做空腿与基差成本线"),
    ("li", "风格层：创业板指 / 科创50 / 中证红利 / 中证2000 —— 锁定风格暴露，"
           "防止把风格 Beta 当成 Alpha"),
    ("li", "观察层：万得全A / 上证指数 —— 最宽口径与媒体情绪锚，很少用作正式业绩基准"),

    ("h1", "② 指数对应表（交易所 / 中证标准代码）"),
    ("li", "000985.SH / 399985.SZ  中证全指 —— 研究端标准全市场基准，沪深京可投资口径、"
           "5000+ 成分；有跟踪产品，能当正式基准"),
    ("li", "万得全A（Wind 编制，无交易所代码）—— 覆盖最宽（含 ST、退市整理股），"
           "无跟踪产品，只作观察参照"),
    ("li", "000300.SH  沪深300 —— 300 指增对标，偏价值风格，前 10 大权重约 22%，也是 IF 合约标的"),
    ("li", "000905.SH  中证500 —— 500 指增对标，权重极分散（前 10 大约 8.7%），IC 合约标的"),
    ("li", "000852.SH  中证1000 —— 1000 指增对标，小盘，前 10 大约 3.9%，IM 合约标的"),
    ("li", "000510.SH  中证A500 —— 2024 年发布，行业配比更接近全市场，"
           "越来越多用作“比 300 更中性”的基准"),
    ("li", "000906.SH  中证800 —— = 300 + 500，大中盘合并口径，FOF / 业绩比较基准常用"),
    ("li", "中证2000 / 国证2000 —— 小微盘策略的风格参照；微盘策略不能拿大盘宽基当基准"),
    ("li", "399006.SZ 创业板指、000688.SH 科创50 —— 成长 / 硬科技风格暴露与风控；"
           "创业板指前 10 大权重约 50%，基准波动大"),
    ("li", "中证红利、红利低波 —— 红利 / 主题策略对标，行业中性化时的风格参照"),
    ("li", "000001.SH 上证指数 —— 媒体情绪锚，量化很少用作正式业绩基准"),
    ("li", "恒生指数 / 标普500 SPX / 纳斯达克100 NDX —— 跨市场配置与全球风险因子参照"),
    ("dim", "注：成分、权重与风格占比来自中证指数有限公司指数档案及 2026-11-27 公布的定期调整方案"
            "（2026-12-11 生效，创业板指 12-14 实施）；结构占比为数据服务二次引用口径，需核实原文。"),

    ("h1", "③ 真正决定策略生死的“大盘状态”不是点位"),
    ("li", "成交额与换手率 —— 流动性、策略容量与冲击成本"),
    ("li", "涨跌家数、新高 / 新低家数（市场广度）—— 行情的“参与度”"),
    ("li", "隐含与实现波动率 —— 决定仓位与对冲比例"),
    ("li", "股指期货基差 —— 市场中性策略的生命线（成本线）"),
    ("li", "风格因子收益与策略拥挤度 —— 回撤的先行指标"),
    ("warn", "⚠ 反直觉但关键：指数还在涨、广度却先掉头，通常是少数权重撑出来的脆弱阶段；"
             "广度恶化常先于指数回落。"),

    ("h1", "④ 选基准最容易踩的四个坑"),
    ("li", "① 风格错配 —— 满仓微盘却对标沪深300，赚的是小市值风格溢价，不是 Alpha"),
    ("li", "② 全指 vs 成分指 —— 同一策略对 300/500/中证全指的超额能差几十个点"),
    ("li", "③ 加权方式 —— 小市值策略对市值加权指数天然占便宜，"
           "严格做法是市值加权与等权双基准都赢"),
    ("li", "④ 只比收益不比风险 —— 超额必须配跟踪误差看，信息比率才是公平记分牌"),
    ("dim", "· 长周期回测要用同一版本的成分股与权重，否则调样带来的结构漂移会伪装成 Alpha。"),
]

_QREF_RIGHT = [
    ("h1", "⑤ 工具链路：按环节分工，不是“一个软件打天下”"),
    ("h2", "数据"),
    ("li", "机构 / 专业：Wind、同花顺 iFinD、东方财富 Choice"
           "（第三方媒体口径约 1.3–4 万元/席位/年，需核实当期报价）；"
           "海外 Bloomberg、LSEG、FactSet"),
    ("li", "个人 / 入门：Tushare Pro、AKShare、Baostock、JQData/RQData、yfinance"),
    ("h2", "因子研究"),
    ("li", "机构：Jupyter + pandas、微软 Qlib、Alphalens（IC/分层）、"
           "CVXPY / PyPortfolioOpt / Riskfolio-Lib；聚宽/米筐/BigQuant 企业版"),
    ("li", "个人：聚宽 JoinQuant、米筐 RiceQuant、BigQuant（可视化+AutoML）、"
           "优矿 Uqer、果仁网（零代码）"),
    ("h2", "回测"),
    ("li", "机构：自研为主（行业白皮书口径回测环节自研约 60%）；"
           "RQAlpha、VectorBT、QuantConnect Lean"),
    ("li", "个人：Backtrader、Zipline-reloaded、Hikyuu；期货可用文华 / MultiCharts"),
    ("h2", "实盘"),
    ("li", "机构：迅投 QMT 机构 PB 版、恒生 PTrade/iSee/UF 极速柜台、掘金机构版、"
           "宽睿 / 顶点极速系统"),
    ("li", "个人：MiniQMT、券商 PTrade；期货走 vn.py、TqSdk；海外走 IB API / QuantConnect"),
    ("h2", "风控运维"),
    ("li", "机构：自研风控（白皮书口径约 50%）、CVaR 风险预算、"
           "Prometheus + Docker/K8s"),
    ("li", "个人：组合约束、日志与心跳监控"),

    ("h1", "⑥ 按场景对号入座"),
    ("li", "只想快速验证想法 → 聚宽 / 米筐 / BigQuant 在线平台，零安装"),
    ("li", "会 Python 且要做 A 股实盘 → 研究回测在在线平台，"
           "信号迁移到券商 QMT/MiniQMT 或 PTrade 下单"),
    ("li", "程序员想全掌控 → vn.py + 自建 DuckDB/ClickHouse 数据层 + Backtrader/VectorBT"),
    ("li", "做 AI 因子 → Qlib + Alphalens + PyTorch/XGBoost，数据多源冗余"),

    ("h1", "⑦ 三条容易被忽视的硬约束"),
    ("warn", "⚠ 头部百亿私募的行情接收、因子平台、回测、报单网关、风控基本全栈自研，"
             "Wind/QMT 之类主要做数据与交叉校验——别把个人版 QMT/PTrade "
             "想象成机构主力实盘系统。"),
    ("warn", "⚠ 回测与实盘必须共用同一套代码、同一数据源、同一撮合/滑点口径；"
             "样本外与压力测试必跑，历史回测收益实盘通常打 5–7 折。"),
    ("warn", "⚠ A 股程序化实盘的合规通道只有券商官方终端；在线云平台策略托管在平台服务器"
             "（存在源码泄露风险），且 Tushare Pro 停运、yfinance 401 这类事件说明"
             "单一数据源必须做冗余并本地持久化。"),

    ("h1", "⑧ 来源与口径"),
    ("li", "指数代码与编制：中证指数有限公司档案及 2026-11-27 定期调整公告（2026-12-11 生效）"),
    ("li", "工具清单与行业占比：2025 量化白皮书、券商 / 财经媒体及厂商公开资料，"
           "属非一手来源、需核实原文"),
    ("li", "软件费用与开通门槛以供应商当期口径为准"),
    ("dim", "本页为指数口径与工具生态梳理，不构成投资建议。"),
]


def _render_ref(txt, blocks):
    styles = {
        "h1": dict(font=("", 13, "bold"), foreground=_GOLD,
                   spacing1=12, spacing3=5),
        "h2": dict(font=("", 11, "bold"), foreground=_CYAN, spacing1=6),
        "p": dict(font=("", 11), foreground=_FG, spacing3=2),
        "li": dict(font=("", 11), foreground=_FG, lmargin1=16, lmargin2=28,
                   spacing3=2),
        "key": dict(font=("", 11, "bold"), foreground=_GREEN, lmargin1=6,
                    lmargin2=16, spacing3=3),
        "warn": dict(font=("", 11), foreground=_ORANGE, lmargin1=10,
                     lmargin2=22, spacing1=3, spacing3=3),
        "dim": dict(font=("", 9), foreground=_DIM, lmargin1=10, lmargin2=22,
                    spacing1=3),
    }
    for tag, conf in styles.items():
        txt.tag_configure(tag, **conf)
    for tag, s in blocks:
        txt.insert("end", s + "\n", (tag,))


# ── 宽基基准数据（离线缓存 + 后台拉取，失败自动降级为只画存档上证）──
_QREF_BENCH = [("000001", "上证指数"), ("000300", "沪深300"),
               ("000905", "中证500"), ("000852", "中证1000"),
               ("399006", "创业板指"), ("000688", "科创50")]
_QREF_COLOR = {"000001": _FG, "000300": _GOLD, "000905": _CYAN,
               "000852": _PURPLE, "399006": _RED, "000688": _BLUE}
# 前 10 大权重占比（%，中证指数 2026-11-27 调样口径，二次引用需核实）
_QREF_TOP10 = [("创业板指", 50.0), ("沪深300", 22.0),
               ("中证500", 8.7), ("中证1000", 3.9)]
_QREF_CACHE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "caopan", "bench_cache.json")

_QREF_LINKS = [
    ("指数编制 / 成分与权重", [
        ("中证指数有限公司 · 指数档案与调样公告", "https://www.csindex.com.cn"),
        ("中证A500（000510）指数详情",
         "https://www.csindex.com.cn/#/indices/family/detail?indexCode=000510"),
        ("中金所 · IF / IC / IM 合约规则", "http://www.cffex.com.cn"),
        ("上交所 · 指数列表", "https://www.sse.com.cn/market/sseindex/indexlist/"),
        ("深交所 · 指数专区", "https://www.szse.cn/market/trend/index.html"),
    ]),
    ("数据源（可替代 Wind）", [
        ("Tushare Pro · 开源金融数据", "https://tushare.pro"),
        ("AKShare · 免费财经数据接口", "https://akshare.akfamily.xyz"),
        ("Baostock · 免费证券数据", "http://baostock.com"),
        ("聚宽 JQData · 数据字典", "https://www.joinquant.com/help/api/help"),
        ("yfinance · 海外行情", "https://github.com/ranaroussi/yfinance"),
    ]),
    ("因子研究 / 回测", [
        ("微软 Qlib（AI 量化平台）", "https://github.com/microsoft/qlib"),
        ("Alphalens（因子 IC / 分层）", "https://github.com/quantopian/alphalens"),
        ("Backtrader 文档", "https://www.backtrader.com/docu/"),
        ("VectorBT 文档", "https://vectorbt.dev"),
        ("RQAlpha（米筐开源回测）", "https://github.com/ricequant/rqalpha"),
        ("QuantConnect Lean", "https://github.com/QuantConnect/Lean"),
        ("聚宽 JoinQuant", "https://www.joinquant.com"),
        ("米筐 RiceQuant", "https://www.ricequant.com"),
        ("BigQuant（可视化 + AutoML）", "https://bigquant.com"),
    ]),
    ("实盘 / 交易", [
        ("vn.py 量化交易框架", "https://www.vnpy.com"),
        ("迅投 QMT（券商版）", "https://www.thinktrader.net"),
        ("恒生电子 · PTrade", "https://www.hundsun.com"),
        ("TqSdk（期货）", "https://www.shinnytech.com/tqsdk"),
    ]),
    ("组合优化 / 风险", [
        ("PyPortfolioOpt", "https://github.com/robertmartin8/PyPortfolioOpt"),
        ("Riskfolio-Lib（CVaR 风险预算）",
         "https://github.com/dcajasn/Riskfolio-Lib"),
        ("CVXPY（凸优化）", "https://www.cvxpy.org"),
        ("Prometheus 监控", "https://prometheus.io"),
    ]),
]


def _bench_read():
    try:
        with open(_QREF_CACHE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _bench_write(d):
    try:
        os.makedirs(os.path.dirname(_QREF_CACHE), exist_ok=True)
        with open(_QREF_CACHE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def _bench_fetch(days=140):
    """后台拉 6 个宽基指数日线（复用 tab_index_pattern.fetch_kline）"""
    try:
        try:
            from ui.tab_index_pattern import fetch_kline
        except Exception:
            from src.ui.tab_index_pattern import fetch_kline
    except Exception:
        return {}
    out = {}
    for code, _name in _QREF_BENCH:
        try:
            df = fetch_kline(code, kind="index", days=days)
            if df is None or not len(df):
                continue
            pairs = [[str(r["date"])[:10], _num(r.get("close"))]
                     for _, r in df.iterrows()]
            if len(pairs) > 20:
                out[code] = pairs
        except Exception:
            continue
    return out


def _bench_series(d, code):
    m = {}
    for x in (d or {}).get(code) or []:
        try:
            m[str(x[0])[:10]] = float(x[1])
        except Exception:
            continue
    return m


def _bench_align(d, codes):
    """按日期交集对齐收盘价 → (dates, {code: [close...]})"""
    m = {c: _bench_series(d, c) for c in codes}
    m = {c: s for c, s in m.items() if s}
    if not m:
        return [], {}
    dates = sorted(set.intersection(*[set(s) for s in m.values()]))
    return dates, {c: [m[c][x] for x in dates] for c in m}


# ── 方向盘总控台：不依赖「量化参考」页，直接算量化指标包 ──
_QUANT_AUTO = {"ts": 0.0, "m": {}}


def auto_quant_metrics():
    """量化指标包（自取数版）：优先已注册的量化参考页口径，缺数据就自己拉指数日线算"""
    import time as _t
    now = _t.time()
    m0 = quant_metrics()
    if m0 and (m0.get("ret20") or m0.get("ret60")):
        return m0
    if _QUANT_AUTO["m"] and now - _QUANT_AUTO["ts"] < 300:
        return dict(_QUANT_AUTO["m"])
    name_of = {c: n for c, n in _QREF_BENCH}
    codes = [c for c, _n in _QREF_BENCH]
    d = _bench_fetch(days=200)
    dates, series = _bench_align(d, codes)

    def _ret(code, n):
        s = series.get(code) or []
        if len(s) <= n:
            return None
        try:
            return float((s[-1] / s[-1 - n] - 1) * 100)
        except Exception:
            return None

    r20, r60 = {}, {}
    for c in codes:
        a, b = _ret(c, 20), _ret(c, 60)
        if a is not None:
            r20[name_of[c]] = a
        if b is not None:
            r60[name_of[c]] = b
    base20, base60 = r20.get("沪深300"), r60.get("沪深300")
    ex20 = {k: v - (base20 or 0.0) for k, v in r20.items()}
    ex60 = {k: v - (base60 or 0.0) for k, v in r60.items()}

    sh = _bench_series(d, "000001")
    ss = [sh[k] for k in sorted(sh)]
    vr, vol, sh_chg, sh_close = 1.0, 0.0, 0.0, 0.0
    if len(ss) >= 2:
        sh_close = float(ss[-1])
        sh_chg = float((ss[-1] / ss[-2] - 1) * 100)
        if len(ss) >= 21:
            import numpy as _np
            arr = _np.array(ss[-21:], dtype=float)
            ret = _np.diff(arr) / arr[:-1]
            vol = float(ret.std() * _np.sqrt(252))        # 小数口径（0.18 = 18%）
    # 量能倍数：用上证日线成交量
    try:
        try:
            from ui.tab_index_pattern import fetch_kline as _fk
        except ImportError:
            from src.ui.tab_index_pattern import fetch_kline as _fk
        kdf = _fk("000001", kind="index", days=120)
        v = kdf["volume"].astype(float)
        if len(v) >= 21:
            m20 = v.rolling(20).mean().iloc[-1]
            if m20:
                vr = float(v.iloc[-1] / m20)
    except Exception:
        pass

    # 广度代理：上证相对 20 日均线的位置（无 6060 池时的降级口径）
    br_pct, peak, drop = 50.0, 50.0, 0.0
    if len(ss) >= 20:
        vals = []
        for i in range(len(ss) - 20, len(ss)):
            seg = ss[max(0, i - 19):i + 1]
            ma = sum(seg) / len(seg)
            vals.append(50 + (ss[i] / ma - 1) * 1200 if ma else 50)
        br_pct = max(5.0, min(95.0, float(vals[-1])))
        peak = max(5.0, min(95.0, float(max(vals))))
        drop = max(0.0, peak - br_pct)

    out = {
        "ts": (dates[-1] if dates else "—"),
        "breadth_pct": br_pct, "breadth_peak": peak, "breadth_drop": drop,
        "vr": vr, "vol20": vol, "sh_close": sh_close, "sh_chg": sh_chg,
        "ret20": r20, "ret60": r60, "ex20": ex20, "ex60": ex60,
        "small_big60": _num(ex60.get("中证1000")) - _num(ex60.get("沪深300")),
        "small_big20": _num(ex20.get("中证1000")) - _num(ex20.get("沪深300")),
        "top10": [[n, v] for n, v in _QREF_TOP10],
        "auto": True,
    }
    _QUANT_AUTO.update({"ts": now, "m": out})
    return dict(out)


def _maxdd(v):
    peak, dd = -1e9, 0.0
    for x in v:
        peak = max(peak, x)
        if peak > 0:
            dd = min(dd, x / peak - 1.0)
    return dd * 100.0


def _render_ref_links(txt):
    """右栏：资源链接（可点击）+ 口径速查"""
    txt.tag_configure("lh", font=("", 12, "bold"), foreground=_GOLD,
                      spacing1=10, spacing3=4)
    txt.tag_configure("lh2", font=("", 10, "bold"), foreground=_CYAN,
                      spacing1=6)
    txt.tag_configure("note", font=("", 9), foreground=_DIM, lmargin1=10,
                      lmargin2=22)
    for gi, (grp, items) in enumerate(_QREF_LINKS):
        txt.insert("end", f"【{grp}】\n", ("lh2",))
        for i, (label, url) in enumerate(items):
            tag = f"lnk_{gi}_{i}"
            txt.insert("end", f"  🔗 {label}\n",
                       (tag, "note_link"))
            txt.tag_configure(tag, foreground=_BLUE, underline=True)
            txt.tag_bind(tag, "<Button-1>",
                         lambda _e, u=url: webbrowser.open(u))
            txt.tag_bind(tag, "<Enter>",
                         lambda _e, t=txt: t.configure(cursor="hand2"))
            txt.tag_bind(tag, "<Leave>",
                         lambda _e, t=txt: t.configure(cursor=""))
    txt.insert("end", "\n※ 链接为官方 / 开源项目主页；境内站点可能需要登录。\n",
               ("note",))


def build_quant_ref_tab(parent, get_snap=None, make_canvas=None, win=None):
    """📚 量化参考：基准口径 + 当日大盘体检图 + 资源链接（数据离线缓存）"""
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)
    bench = {"d": {}, "loading": False}
    q = queue.Queue()

    def _quant_metrics():
        """把本页 6 张图的口径 → 量化方向盘指标包"""
        d = bench.get("d") or {}
        dates, series = _bench_align(d, [c for c, _n in _QREF_BENCH])

        def _ret(code, n):
            s = series.get(code) or []
            if len(s) <= n:
                return None
            try:
                return float((s[-1] / s[-1 - n] - 1) * 100)
            except Exception:
                return None

        r20, r60 = {}, {}
        for code, nm in _QREF_BENCH:
            a, b = _ret(code, 20), _ret(code, 60)
            if a is not None:
                r20[nm] = a
            if b is not None:
                r60[nm] = b
        base20, base60 = r20.get("沪深300"), r60.get("沪深300")
        ex20 = {k: v - (base20 or 0.0) for k, v in r20.items()}
        ex60 = {k: v - (base60 or 0.0) for k, v in r60.items()}

        snap = (get_snap() if callable(get_snap) else None) or {}
        kdf = _kline_df(snap)
        br_pct, peak, drop = 50.0, 50.0, 0.0
        pool = snap.get("pool") or []
        if kdf is not None and len(kdf) >= 20 and pool:
            pm = {str(p.get("date"))[:10]: _num(p.get("above_pct"))
                  for p in pool}
            kk = kdf.tail(20)
            yb = [pm.get(x) for x in kk["date"].astype(str)]
            yb = [v for v in yb if v is not None]
            if yb:
                br_pct, peak = float(yb[-1]), float(max(yb))
                drop = max(0.0, peak - br_pct)

        vr, vol, sh_chg, sh_close = 1.0, 0.0, 0.0, 0.0
        if kdf is not None and len(kdf) >= 2:
            c = kdf["close"].astype(float)
            sh_close = float(c.iloc[-1])
            sh_chg = float((c.iloc[-1] / c.iloc[-2] - 1) * 100)
            if len(kdf) >= 21:
                v = kdf["volume"].astype(float)
                m20 = v.rolling(20).mean().iloc[-1]
                if m20:
                    vr = float(v.iloc[-1] / m20)
                ret = c.pct_change().tail(20)
                vol = float(ret.std() * np.sqrt(252))
        return {
            "ts": str(snap.get("trade_date") or "—"),
            "breadth_pct": br_pct, "breadth_peak": peak,
            "breadth_drop": drop, "vr": vr, "vol20": vol,
            "sh_close": sh_close, "sh_chg": sh_chg,
            "ret20": r20, "ret60": r60, "ex20": ex20, "ex60": ex60,
            "small_big60": _num(ex60.get("中证1000"))
            - _num(ex60.get("沪深300")),
            "small_big20": _num(ex20.get("中证1000"))
            - _num(ex20.get("沪深300")),
            "top10": [[n, v] for n, v in _QREF_TOP10],
        }

    def _open_quant_wheel():
        try:
            try:
                from ui.steering_cockpit import open_quant_wheel as _oqw
            except ImportError:
                from src.ui.steering_cockpit import open_quant_wheel as _oqw
            _oqw(fr, _quant_metrics())
        except Exception as e:                      # noqa: BLE001
            import traceback as _tb
            _tb.print_exc()
            print(f"[量化参考] 🎡 量化方向盘打开失败: {e}", flush=True)

    register_quant_metrics_provider(_quant_metrics)

    bar = tk.Frame(fr, bg=_PANEL)
    bar.pack(fill=tk.X, padx=6, pady=(4, 0))
    tk.Label(bar, text="📚 量化参考 · 指数基准口径 + 当日大盘体检 + 资源链接",
             bg=_PANEL, fg=_GOLD, font=("", 12, "bold")).pack(
        side=tk.LEFT, padx=8, pady=6)
    ts_lbl = tk.Label(bar, text="基准数据未加载", bg=_PANEL, fg=_DIM,
                      font=("", 9))
    ts_lbl.pack(side=tk.LEFT, padx=8)
    btn_q = tk.Button(bar, text="🎡 量化方向盘", bg="#4A148C", fg="white",
                      relief="flat", font=("", 10, "bold"), padx=10,
                      command=_open_quant_wheel)
    btn_q.pack(side=tk.RIGHT, padx=6, pady=4)
    tk.Button(bar, text="🔄 拉取基准数据", bg=_CARD, fg=_FG, relief="flat",
              font=("", 10), padx=8,
              command=lambda: _ensure(True)).pack(side=tk.RIGHT, padx=6, pady=4)

    fig = Figure(figsize=(13.2, 4.4), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, fr)
    canvas.get_tk_widget().pack(fill=tk.X, padx=6, pady=(4, 0))

    body = tk.Frame(fr, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
    body.columnconfigure(0, weight=3, uniform="q")
    body.columnconfigure(1, weight=2, uniform="q")
    body.rowconfigure(0, weight=1)

    texts = []
    for col in (0, 1):
        box = tk.Frame(body, bg=_PANEL)
        box.grid(row=0, column=col, sticky="nsew",
                 padx=(0, 3) if col == 0 else (3, 0))
        txt = tk.Text(box, bg=_PANEL, fg=_FG, bd=0, font=("", 10),
                      wrap="word", padx=12, pady=8)
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        def _wheel(e, t=txt):
            t.yview_scroll(-1 if e.delta > 0 else 1, "units")
            return "break"
        txt.bind("<MouseWheel>", _wheel)
        texts.append(txt)

    _render_ref(texts[0], _QREF_LEFT + _QREF_RIGHT)
    texts[0].configure(state="disabled")
    right = texts[1]

    def _right_rebuild(sum_lines=()):
        right.configure(state="normal")
        right.delete("1.0", "end")
        right.tag_configure("sh", font=("", 12, "bold"), foreground=_GOLD,
                            spacing3=4)
        right.tag_configure("si", font=("", 10), foreground=_FG, lmargin1=8,
                            lmargin2=20, spacing3=2)
        right.tag_configure("sw", font=("", 10), foreground=_ORANGE,
                            lmargin1=8, lmargin2=20, spacing3=2)
        right.insert("end", "📌 结合当日大盘的结论\n", ("sh",))
        for tag, s in sum_lines:
            right.insert("end", s + "\n", ("sw",) if tag == "warn" else ("si",))
        right.insert("end", "\n", ("si",))
        right.insert("end", "🔗 资源与文档（点击打开）\n", ("sh",))
        _render_ref_links(right)
        right.configure(state="disabled")

    def _summary(snap, dates, series):
        snap = snap or {}
        kdf = _kline_df(snap)
        out = []
        td = str(snap.get("trade_date") or "—")
        if kdf is not None and len(kdf) >= 2:
            c = kdf["close"].astype(float)
            chg = (c.iloc[-1] / c.iloc[-2] - 1) * 100
            out.append(("li", f"盘面 {td}｜上证 {c.iloc[-1]:.2f}（{chg:+.2f}%）"))
        else:
            out.append(("li", f"盘面 {td}（存档无日线，仅展示静态口径）"))

        if series:
            def _r(code, n):
                s = series.get(code)
                if not s or len(s) <= n:
                    return None
                return (s[-1] / s[-1 - n] - 1) * 100
            r20 = {c: _r(c, 20) for c in series}
            r60 = {c: _r(c, 60) for c in series}
            nm = dict(_QREF_BENCH)
            v60 = {c: v for c, v in r60.items() if v is not None}
            if v60:
                hi = max(v60, key=v60.get)
                lo = min(v60, key=v60.get)
                out.append(("li", f"近60日最强 {nm.get(hi, hi)} {v60[hi]:+.1f}%"
                                 f"｜最弱 {nm.get(lo, lo)} {v60[lo]:+.1f}%"))
            d = None
            if r60.get("000852") is not None and r60.get("000300") is not None:
                d = r60["000852"] - r60["000300"]
                style = "小盘占优" if d > 0 else "大盘占优"
                out.append(("li", f"风格：中证1000 − 沪深300 = {d:+.1f} pp"
                                 f"（{style}）· 近20日 {r20.get('000852', 0) - r20.get('000300', 0):+.1f} pp"))
            vols = {}
            for c, s in series.items():
                if len(s) > 21:
                    arr = np.diff(np.array(s[-61:], dtype=float))
                    base = np.array(s[-61:-1], dtype=float)
                    if len(base):
                        vols[c] = float(np.std(arr / base) * np.sqrt(252) * 100)
            if vols:
                hv = max(vols, key=vols.get)
                lv = min(vols, key=vols.get)
                out.append(("li", f"年化波动：最高 {nm.get(hv, hv)} {vols[hv]:.0f}%"
                                 f"｜最低 {nm.get(lv, lv)} {vols[lv]:.0f}%"))
            if d is not None and abs(d) >= 5:
                out.append(("warn", f"⚠ 若策略偏小盘却对标沪深300，近 60 日 {d:+.1f} pp "
                                    f"里大部分是风格 Beta，不是 Alpha —— 基准该换成中证1000/2000。"))
        else:
            out.append(("li", "宽基数据未就绪 → 点右上「🔄 拉取基准数据」"
                              "（6 个指数，约 10~20 秒，之后走本地缓存）"))

        pool = snap.get("pool") or []
        if kdf is not None and len(kdf) >= 20 and pool:
            pm = {str(p.get("date"))[:10]: _num(p.get("above_pct"))
                  for p in pool}
            kk = kdf.tail(20)
            yb = [pm.get(d) for d in kk["date"].astype(str)]
            yb = [v for v in yb if v is not None]
            if yb:
                close = kk["close"].astype(float).values
                near_hi = close[-1] >= close.max() * 0.995
                drop = max(yb) - yb[-1]
                if near_hi and drop >= 8:
                    out.append(("warn", f"⚠ 广度背离：指数接近 20 日高点，"
                                        f"但 6060 广度较峰值回落 {drop:.0f} pct"
                                        f" → 少数权重撑盘，脆弱阶段。"))
                else:
                    out.append(("li", f"广度：最新 6060 {yb[-1]:.0f}%"
                                     f"（20 日峰值 {max(yb):.0f}%，回落 {drop:.0f} pct）"))
        vol = snap.get("fund") or []
        if kdf is not None and len(kdf) >= 21:
            v = kdf["volume"].astype(float)
            ma20 = v.rolling(20).mean().iloc[-1]
            if ma20 > 0:
                out.append(("li", f"量能：当日成交为 20 日均量的 "
                                 f"{v.iloc[-1] / ma20:.2f} 倍"))
        out.append(("li", "记分牌：超额必须配跟踪误差，用信息比率比较，"
                          "而不是只看收益差。"))
        return out

    def _draw(snap):
        snap = snap or {}
        dates, series = _bench_align(bench["d"], [c for c, _n in _QREF_BENCH])
        _setup(fig)
        gs = fig.add_gridspec(2, 3, wspace=0.26, hspace=0.72,
                              left=0.055, right=0.985, top=0.90, bottom=0.11)

        # ① 宽基相对强弱
        ax = fig.add_subplot(gs[0, 0])
        _style(ax, "① 宽基相对强弱（近60日 · 起点=100）")
        if dates and len(dates) >= 25:
            seg = dates[-61:]
            n = min(len(seg), len(dates))
            for code, name in _QREF_BENCH:
                s = series.get(code)
                if not s or len(s) < n:
                    continue
                v = s[-n:]
                base = v[0] or 1.0
                ax.plot(range(n), [x / base * 100 for x in v],
                        color=_QREF_COLOR.get(code, _DIM), lw=1.3, label=name)
            ax.axhline(100, color=_DIM, lw=0.6, ls=":")
            ax.set_xlim(0, n - 1)
            ax.set_xticks([0, n // 2, n - 1])
            ax.set_xticklabels([seg[0][5:], seg[len(seg) // 2][5:],
                                seg[-1][5:]], fontsize=7.5)
            ax.legend(fontsize=6.5, ncol=2, loc="lower left", framealpha=0.25,
                      labelcolor=_FG, facecolor=_PANEL, edgecolor="#30363d")
        else:
            ax.text(0.5, 0.5, "宽基数据未就绪\n点右上「🔄 拉取基准数据」",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=9)

        # ② 前 10 大权重集中度
        ax = fig.add_subplot(gs[0, 1])
        _style(ax, "② 前10大权重集中度（%）· 越集中越像少数股票")
        ys = np.arange(len(_QREF_TOP10))[::-1]
        vals = [v for _n, v in _QREF_TOP10]
        ax.barh(ys, vals, color=[_RED, _GOLD, _CYAN, _PURPLE],
                alpha=0.85, height=0.6)
        ax.set_yticks(ys)
        ax.set_yticklabels([n for n, _v in _QREF_TOP10], fontsize=8.5,
                           color=_FG)
        for y, v in zip(ys, vals):
            ax.text(v + 1.0, y, f"{v:.1f}%", va="center", fontsize=8,
                    color=_FG)
        ax.set_xlim(0, max(vals) * 1.25 + 2)

        # ③ 小盘 − 大盘 累计超额
        ax = fig.add_subplot(gs[0, 2])
        _style(ax, "③ 小盘−大盘 累计超额（风格溢价 · pp）")
        a, b = series.get("000852"), series.get("000300")
        if a and b and len(a) >= 25:
            n = min(61, len(a), len(b))
            va, vb = a[-n:], b[-n:]
            ca = [x / va[0] * 100 for x in va]
            cb = [x / vb[0] * 100 for x in vb]
            diff = [x - y for x, y in zip(ca, cb)]
            ax.fill_between(range(n), diff, 0, color=_PURPLE, alpha=0.25)
            ax.plot(range(n), diff, color=_PURPLE, lw=1.5)
            ax.axhline(0, color=_DIM, lw=0.7)
            ax.set_xlim(0, n - 1)
            ax.set_xticks([0, n // 2, n - 1])
            ax.set_xticklabels([dates[-n][5:] if len(dates) >= n else "",
                                dates[-n + n // 2][5:] if len(dates) >= n else "",
                                dates[-1][5:] if dates else ""], fontsize=7)
            ax.text(0.02, 0.92 if diff[-1] >= 0 else 0.08,
                    f"近{ n - 1 }日 {diff[-1]:+.1f} pp",
                    transform=ax.transAxes, fontsize=9, color=_PURPLE,
                    va="top" if diff[-1] >= 0 else "bottom")
        else:
            ax.text(0.5, 0.5, "需要 中证1000 / 沪深300 数据",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=9)

        # ④ 广度 vs 上证
        kdf = _kline_df(snap)
        ax = fig.add_subplot(gs[1, 0])
        _style(ax, "④ 市场广度 vs 上证（背离即脆弱）")
        if kdf is not None and len(kdf) >= 10:
            kk = kdf.tail(60)
            xs = list(range(len(kk)))
            ax.plot(xs, kk["close"].astype(float), color=_GOLD, lw=1.4)
            pool = snap.get("pool") or []
            pm = {str(p.get("date"))[:10]: _num(p.get("above_pct"))
                  for p in pool}
            xb, yb = [], []
            for i, d in enumerate(kk["date"].astype(str)):
                if d in pm:
                    xb.append(i)
                    yb.append(pm[d])
            if xb:
                ax2 = ax.twinx()
                ax2.plot(xb, yb, color=_CYAN, lw=1.2)
                ax2.fill_between(xb, yb, color=_CYAN, alpha=0.12)
                ax2.set_ylim(0, 100)
                ax2.tick_params(colors=_CYAN, labelsize=7, pad=1)
                ax2.set_ylabel("")
                ax2.spines["right"].set_color("#30363d")
                ax.text(0.02, 0.06, "青线 = 6060 广度(%)", transform=ax.transAxes,
                        fontsize=7, color=_CYAN, va="bottom")
                if len(yb) >= 12:
                    near_hi = kk["close"].astype(float).iloc[-1] >= \
                        kk["close"].astype(float).max() * 0.995
                    drop = max(yb) - yb[-1]
                    if near_hi and drop >= 8:
                        ax.annotate(f"⚠ 指数近高 / 广度回落 {drop:.0f}pct",
                                    xy=(xb[-1], kk["close"].astype(float).iloc[-1]),
                                    xytext=(-92, -28), textcoords="offset points",
                                    fontsize=7.5, color=_ORANGE,
                                    arrowprops=dict(arrowstyle="->",
                                                    color=_ORANGE, lw=0.8))
            ax.set_xticks([0, len(kk) // 2, len(kk) - 1])
            ax.set_xticklabels([str(kk["date"].iloc[0])[5:],
                                str(kk["date"].iloc[len(kk) // 2])[5:],
                                str(kk["date"].iloc[-1])[5:]], fontsize=7.5)
        else:
            ax.text(0.5, 0.5, "存档日线/广度不足",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=9)

        # ⑤ 量能与滚动波动
        ax = fig.add_subplot(gs[1, 1])
        _style(ax, "⑤ 量能倍数 与 20日年化波动率")
        if kdf is not None and len(kdf) >= 25:
            kk = kdf.tail(60)
            v = kk["volume"].astype(float)
            ratio = (v / v.rolling(20).mean()).values
            ret = kk["close"].astype(float).pct_change()
            vol20 = (ret.rolling(20).std() * np.sqrt(252) * 100).values
            xs = list(range(len(kk)))
            ax.plot(xs, ratio, color=_BLUE, lw=1.3)
            ax.axhline(1.0, color=_DIM, lw=0.7, ls=":")
            ax.fill_between(xs, ratio, 1.0, color=_BLUE, alpha=0.15)
            ax2 = ax.twinx()
            ax2.plot(xs, vol20, color=_ORANGE, lw=1.2, ls="--")
            ax2.tick_params(colors=_ORANGE, labelsize=7, pad=1)
            ax2.set_ylabel("")
            ax2.spines["right"].set_color("#30363d")
            ax.set_xticks([0, len(kk) // 2, len(kk) - 1])
            ax.set_xticklabels([str(kk["date"].iloc[0])[5:],
                                str(kk["date"].iloc[len(kk) // 2])[5:],
                                str(kk["date"].iloc[-1])[5:]], fontsize=7.5)
            ax.text(0.02, 0.94, "蓝=量能倍数  橙虚线=年化波动%",
                    transform=ax.transAxes, fontsize=7, color=_FG, va="top")
        else:
            ax.text(0.5, 0.5, "存档量能不足",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=9)

        # ⑥ 近20/60日涨幅 + 对 300 超额
        ax = fig.add_subplot(gs[1, 2])
        _style(ax, "⑥ 近20/60日涨幅 + 对300超额")
        if series:
            nm = dict(_QREF_BENCH)
            rows = []
            b60 = None
            if series.get("000300") and len(series["000300"]) > 60:
                b60 = (series["000300"][-1] / series["000300"][-61] - 1) * 100
            for c, _n in _QREF_BENCH:
                s = series.get(c)
                if not s or len(s) <= 60:
                    continue
                r20 = (s[-1] / s[-21] - 1) * 100
                r60 = (s[-1] / s[-61] - 1) * 100
                rows.append((nm.get(c, c), r20, r60))
            rows.sort(key=lambda x: x[2])
            if rows:
                ys = np.arange(len(rows))
                ax.barh(ys - 0.18, [r[1] for r in rows], height=0.34,
                        color=_BLUE, alpha=0.8, label="20日")
                ax.barh(ys + 0.18, [r[2] for r in rows], height=0.34,
                        color=_GOLD, alpha=0.85, label="60日")
                ax.set_yticks(ys)
                ax.set_yticklabels([r[0] for r in rows], fontsize=8,
                                   color=_FG)
                ax.axvline(0, color=_DIM, lw=0.6)
                for y, r in zip(ys, rows):
                    extra = f"  ({r[2] - b60:+.1f}pp vs300)" if b60 is not None else ""
                    ax.text(r[2] + (0.4 if r[2] >= 0 else -0.4), y + 0.18,
                            f"{r[2]:+.1f}%{extra}", va="center",
                            ha="left" if r[2] >= 0 else "right",
                            fontsize=6.5, color=_FG)
                lo = min([0] + [r[1] for r in rows] + [r[2] for r in rows])
                hi = max([0] + [r[1] for r in rows] + [r[2] for r in rows])
                ax.set_xlim(lo - max(16.0, abs(lo) * 0.55),
                            hi + max(18.0, abs(hi) * 0.55))
                ax.text(0.02, 0.94, "蓝=20日  金=60日", transform=ax.transAxes,
                        fontsize=7, color=_DIM, va="top")
        else:
            ax.text(0.5, 0.5, "宽基数据未就绪",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=9)

        canvas.draw()
        _right_rebuild(_summary(snap, dates, series))

    def _ensure(force=False):
        if bench["loading"]:
            return
        cache = _bench_read()
        if not bench["d"] and cache.get("series"):
            bench["d"] = cache["series"]
            ts_lbl.config(text=f"基准缓存 {str(cache.get('ts', ''))[:16]}")
            _draw(get_snap())
        today = datetime.now().strftime("%Y-%m-%d")
        fresh = str(cache.get("ts", ""))[:10] == today
        if not force and bench["d"] and fresh:
            return
        bench["loading"] = True
        ts_lbl.config(text="⏳ 正在拉取 6 个宽基指数（约 10~20 秒）…")

        def _w():
            try:
                res = _bench_fetch()
            except Exception:
                res = {}
            q.put(res or {})

        threading.Thread(target=_w, daemon=True).start()

    def _poll():
        try:
            item = q.get_nowait()
        except queue.Empty:
            item = None
        if item is not None:
            bench["loading"] = False
            if item:
                bench["d"] = item
                _bench_write({"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                              "series": item})
                ts_lbl.config(text="基准数据 "
                                   + datetime.now().strftime("%m-%d %H:%M")
                                   + " 更新（已缓存）")
                _draw(get_snap())
            else:
                ts_lbl.config(text="⚠ 基准数据拉取失败（仅用存档上证）")
        fr.after(500, _poll)

    _draw(get_snap())
    fr.after(200, _ensure)
    fr.after(500, _poll)
    fr.figure = fig
    fr.top_label = ts_lbl
    fr.reload = lambda: _ensure(True)
    fr.body_text = texts[0]
    fr.body_text2 = texts[1]
    return fr, _draw


# ══════════════════════════════════════════════════════════════
# ④ 全市场驾驶舱（库存秒开 + 刷新全量扫描入档）
#    布局对齐「全」按钮的驾驶舱：10 项 KPI + 六维方向盘 +
#    风险信号 + 作战计划 + 三张图
# ══════════════════════════════════════════════════════════════
_DIM_CN = {"emotion": "情绪", "breadth": "广度", "money": "赚钱",
           "fund": "资金", "limit": "涨停", "mom": "动量"}


def _clip(x):
    return max(0.0, min(100.0, float(x or 0)))


def build_model(snap, full=None):
    """由存档快照（+可选全量扫描）算出六维模型，口径同 market_cockpit._quant"""
    snap = snap or {}
    br = (snap.get("sent") or {}).get("breadth") or {}
    hot = (snap.get("sent") or {}).get("hot") or []
    fund = snap.get("fund") or []
    total = max(1, _num(br.get("total"), 1))
    up, dn = _num(br.get("up")), _num(br.get("down"))
    up_ratio = up / total
    med = _num(br.get("median"))
    strong, weak = _num(br.get("strong")), _num(br.get("weak"))
    lu, ld = _num(br.get("limit_up")), _num(br.get("limit_dn"))
    score = _num(br.get("score"), 50)
    avg_hot = (sum(_num(h.get("pct")) for h in hot) / len(hot)) if hot else 0.0
    mchg5 = 0.0
    if len(fund) >= 6:
        mchg5 = _num(fund[-1].get("bal")) - _num(fund[-6].get("bal"))

    parts = {
        "emotion": _clip(score),
        "breadth": _clip(up_ratio * 100),
        "money": _clip(50 + med * 18 + (strong - weak) / total * 100 * 2),
        "fund": _clip(50 + mchg5 * 0.03),
        "limit": _clip(50 + (lu - ld) / max(1, lu + ld) * 30),
        "mom": _clip(50 + avg_hot * 2),
    }
    temp = (0.30 * parts["emotion"] + 0.20 * parts["breadth"]
            + 0.20 * parts["money"] + 0.15 * parts["fund"]
            + 0.10 * parts["limit"] + 0.05 * parts["mom"])
    if temp >= 75:
        pos, lvl = "7~8成", "进攻"
    elif temp >= 62:
        pos, lvl = "5~6成", "偏多"
    elif temp >= 48:
        pos, lvl = "3~5成", "均衡"
    elif temp >= 35:
        pos, lvl = "1~3成", "防守"
    else:
        pos, lvl = "0~1成", "冰点观望"

    # 全量扫描优先（含 south / 炸板率 / 连板高度）
    fmodel = ((full or {}).get("model") or {}) if full else {}
    if fmodel:
        parts.update({k: _num(v) for k, v in (fmodel.get("parts") or {}).items()})
        temp = _num(fmodel.get("temp"), temp)
        pos = fmodel.get("pos", pos)
        lvl = fmodel.get("lvl", lvl)

    df = _kline_df(snap)
    idx_pct = 0.0
    if df is not None and len(df) > 1:
        idx_pct = (float(df["close"].iloc[-1])
                   / float(df["close"].iloc[-2]) - 1) * 100

    risks = list(fmodel.get("risks") or [])
    if not risks:
        if idx_pct > 0.3 and up_ratio < 0.45:
            risks.append("指数红盘但个股普跌 → 权重护盘、赚钱效应背离")
        if up_ratio < 0.35:
            risks.append(f"上涨占比仅 {up_ratio * 100:.0f}%，市场广度过弱")
        if ld > lu:
            risks.append("跌停多于涨停，亏钱效应扩散")
        if _num(br.get("loss_idx")) > 60:
            risks.append(f"散户亏钱指数 {br.get('loss_idx')}，情绪脆弱")
        if mchg5 < -100:
            risks.append(f"融资余额 5 日减少 {mchg5:.0f} 亿，杠杆资金退潮")
        if not risks:
            risks.append("未触发明显风险信号（仍需防高位股次日兑现）")

    return {"temp": round(temp, 1), "parts": parts, "pos": pos, "lvl": lvl,
            "risks": risks, "up_ratio": up_ratio, "idx_pct": idx_pct,
            "score": score, "mchg5": mchg5,
            "south": _num((fmodel or {}).get("south")),
            "zb_rate": _num((fmodel or {}).get("zb_rate")),
            "max_lb": int(_num((fmodel or {}).get("max_lb"))),
            "lb2": int(_num((fmodel or {}).get("lb2"))),
            "net_sum": _num((fmodel or {}).get("net_sum"))}


def _plan_text(snap, model):
    """作战计划（由六维 + 板块 + 分时类比拼出可执行动作）"""
    snap = snap or {}
    secs = snap.get("sectors") or []
    analog = snap.get("analog") or {}
    lines = []
    lvl = model.get("lvl", "")
    pos = model.get("pos", "")
    temp = model.get("temp", 0)
    if lvl in ("进攻", "偏多"):
        act = "顺势做多，回踩 5 日线低吸主线龙头"
    elif lvl == "均衡":
        act = "半仓滚动，只做当日最强主线，不做补涨"
    elif lvl == "防守":
        act = "降低仓位，只保留逆势翻红标的，尾盘看情绪修复"
    else:
        act = "空仓等信号，冰点修复确认（放量收复 5 日线）再试错 10%"
    lines.append(f"基调：{lvl}（温度 {temp:.0f}）→ 仓位 {pos}，{act}")
    if secs:
        top = " / ".join(f"{s['name']}({s['pct']:+.1f}%)" for s in secs[:3])
        lines.append(f"方向：优先 {top}；只做板块内龙头与中军，不碰跟风")
    hi = [s for s, _ in (analog.get("hi_top") or [])][:2]
    lo = [s for s, _ in (analog.get("lo_top") or [])][:2]
    if hi or lo:
        lines.append(f"节奏：高点时段 {'、'.join(hi) or '—'} 减仓；"
                     f"低点时段 {'、'.join(lo) or '—'} 低吸")
    if model.get("zb_rate"):
        lines.append(f"封板：炸板率 {model['zb_rate'] * 100:.0f}%，"
                     + ("封板质量差，不打板" if model["zb_rate"] > 0.35
                        else "封板质量尚可，可小仓打板"))
    if model.get("max_lb"):
        lines.append(f"梯队：最高 {model['max_lb']} 连板，"
                     f"2 板以上 {model.get('lb2', 0)} 只，"
                     + ("高度够，可做接力" if model["max_lb"] >= 4
                        else "高度不足，只做低位首板"))
    return "\n".join(lines)


def build_cockpit_tab(parent, get_snap, make_canvas, on_refresh,
                      get_analysis=None, get_full=None):
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)

    def _open_wheel():
        """🎡 方向盘：在本 Tab 内叠加图形驾驶舱（方向盘 + 油门刹车 + 前方路况）"""
        try:
            try:
                from ui.steering_cockpit import open_steering
            except ImportError:
                from src.ui.steering_cockpit import open_steering
            open_steering(fr, get_snap, get_full)
        except Exception as e:                      # noqa: BLE001
            import traceback as _tb
            _tb.print_exc()
            print(f"[操盘计划] 🎡 方向盘打开失败: {e}", flush=True)

    bar = tk.Frame(fr, bg=_PANEL)
    bar.pack(fill=tk.X, padx=6, pady=(4, 0))
    tk.Label(bar, text="🛰 全市场驾驶舱 · 库存秒开", bg=_PANEL,
             fg=_GOLD, font=("", 12, "bold")).pack(side=tk.LEFT, padx=8, pady=6)
    badge = tk.Label(bar, text="", bg=_PANEL, fg=_GOLD, font=("", 12, "bold"))
    badge.pack(side=tk.LEFT, padx=10)
    state = tk.Label(bar, text="", bg=_PANEL, fg=_DIM, font=("", 10))
    state.pack(side=tk.RIGHT, padx=8)
    tk.Button(bar, text="🔄 全量扫描并入库", command=on_refresh, bg=_CARD,
              fg=_GOLD, relief="flat", font=("", 11), padx=10).pack(
        side=tk.RIGHT, padx=6, pady=4)
    tk.Button(bar, text="🎡 方向盘", command=_open_wheel, bg="#1b3a5c",
              fg=_CYAN, relief="flat", font=("", 11, "bold"), padx=12).pack(
        side=tk.RIGHT, padx=6, pady=4)

    # ── KPI 5×2 ──
    kpi = tk.Frame(fr, bg=_BG)
    kpi.pack(fill=tk.X, padx=8, pady=(4, 2))
    _DEFS = [("temp", "市场温度", "#FFF3CD", "#8D6E63"),
             ("score", "情绪分", "#FFEBEE", "#C62828"),
             ("breadth", "上涨 / 下跌", "#E8F5E9", "#2E7D32"),
             ("limit", "涨停 / 跌停", "#FCE4EC", "#AD1457"),
             ("loss", "散户亏钱指数", "#E3F2FD", "#1565C0"),
             ("amt", "两市成交额", "#E0F2F1", "#00695C"),
             ("margin", "融资余额(沪)", "#FFF3E0", "#E65100"),
             ("mom", "领涨动量", "#F3E5F5", "#6A1B9A"),
             ("pos", "建议仓位", "#E8F5E9", "#1B5E20"),
             ("abreadth", "6060 广度", "#EDE7F6", "#4527A0")]
    _cells = {}
    for i, (k, t, bg, fg) in enumerate(_DEFS):
        box = tk.Frame(kpi, bg=bg, bd=0, highlightthickness=2,
                       highlightbackground=bg)
        box.grid(row=i // 5, column=i % 5, sticky="nsew", padx=3, pady=3)
        tk.Label(box, text=t, bg=bg, fg=fg, font=("", 10)).pack(
            anchor="w", padx=8, pady=(4, 0))
        v = tk.Label(box, text="—", bg=bg, fg=fg, font=("", 18, "bold"))
        v.pack(anchor="w", padx=8)
        sub = tk.Label(box, text="", bg=bg, fg="#607D8B", font=("", 9))
        sub.pack(anchor="w", padx=8, pady=(0, 4))
        wk = _kpi_help_widgets(box, bg, k, fr.winfo_toplevel())
        _cells[k] = (v, sub, fg, box, wk)
        kpi.columnconfigure(i % 5, weight=1)
    # 全量扫描独有的 5 项
    _DEFS2 = [("zb", "炸板率", "#FBE9E7", "#BF360C"),
              ("south", "南向净买", "#EDE7F6", "#4527A0"),
              ("maxlb", "最高连板", "#FCE4EC", "#AD1457"),
              ("netsum", "主力净流入", "#E0F2F1", "#00695C"),
              ("topind", "主线板块", "#E8F5E9", "#2E7D32")]
    kpi2 = tk.Frame(fr, bg=_BG)
    kpi2.pack(fill=tk.X, padx=8, pady=(0, 2))
    for i, (k, t, bg, fg) in enumerate(_DEFS2):
        box = tk.Frame(kpi2, bg=bg, bd=0, highlightthickness=2,
                       highlightbackground=bg)
        box.grid(row=0, column=i, sticky="nsew", padx=3, pady=3)
        tk.Label(box, text=t, bg=bg, fg=fg, font=("", 10)).pack(
            anchor="w", padx=8, pady=(4, 0))
        v = tk.Label(box, text="—", bg=bg, fg=fg, font=("", 15, "bold"))
        v.pack(anchor="w", padx=8, pady=(0, 4))
        wk = _kpi_help_widgets(box, bg, k, fr.winfo_toplevel())
        _cells[k] = (v, None, fg, box, wk)
        kpi2.columnconfigure(i, weight=1)

    # ── 六维 + 风险/作战计划 ──
    mid = tk.Frame(fr, bg=_BG)
    mid.pack(fill=tk.X, padx=8, pady=2)
    dim_fr = tk.LabelFrame(mid, text="🎛 六维方向盘", bg=_PANEL, fg=_GOLD,
                           font=("", 10, "bold"))
    dim_fr.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 4))
    _dim_bars = {}
    for k, cn in _DIM_CN.items():
        row = tk.Frame(dim_fr, bg=_PANEL)
        row.pack(fill=tk.X, padx=8, pady=1)
        tk.Label(row, text=cn, bg=_PANEL, fg=_DIM, font=("", 10),
                 width=3).pack(side=tk.LEFT)
        bar_l = tk.Label(row, text="", bg=_PANEL, fg=_FG,
                         font=("Menlo", 12))
        bar_l.pack(side=tk.LEFT, padx=4)
        val_l = tk.Label(row, text="—", bg=_PANEL, fg=_GOLD,
                         font=("", 10, "bold"), width=4)
        val_l.pack(side=tk.LEFT)
        _dim_bars[k] = (bar_l, val_l)

    plan_fr = tk.LabelFrame(mid, text="🧭 作战计划 & ⚠ 风险信号",
                            bg=_PANEL, fg=_GOLD, font=("", 10, "bold"))
    plan_fr.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    plan_txt = tk.Text(plan_fr, height=8, bg=_PANEL, fg=_FG, bd=0,
                       font=("", 11), wrap="word", padx=8, pady=4)
    plan_txt.pack(fill=tk.BOTH, expand=True)
    plan_txt.tag_configure("h", foreground=_GOLD, font=("", 11, "bold"))
    plan_txt.tag_configure("risk", foreground=_RED)
    plan_txt.tag_configure("ok", foreground=_GREEN)
    plan_txt.configure(state="disabled")
    fr.plan_text = plan_txt

    fig = Figure(figsize=(12.8, 3.0), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, fr)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    def _draw(snap):
        snap = snap or {}
        full = (get_full() if get_full else None) or {}
        model = build_model(snap, full)
        br = (snap.get("sent") or {}).get("breadth") or {}
        hot = (snap.get("sent") or {}).get("hot") or []
        pool = sorted([(str(r.get("date"))[:10], _num(r.get("above_pct")),
                        _num(r.get("avg_bias")))
                       for r in (snap.get("pool") or []) if r.get("date")])
        df = _kline_df(snap)
        ab = pool[-1][1] if pool else 0.0
        bz = 0.0
        if len(pool) >= 10:
            arr = [p[2] for p in pool[-60:]]
            mu = float(np.mean(arr)); sd = float(np.std(arr)) or 1e-6
            bz = (arr[-1] - mu) / sd

        def _set(k, val, sub="", color=None):
            cell = _cells.get(k)
            if not cell:
                return
            v, s, fg0, box, wk = cell
            v.config(text=str(val), fg=color or fg0)
            t = _apply_kpi_alert(box, wk, k, str(val), str(sub))
            if s is not None:
                s.config(text=(f"{sub}  ⚠ {t}" if t else str(sub)),
                         fg=(_ORANGE if t else "#607D8B"))

        _set("temp", f"{model['temp']:.0f}", model["lvl"],
             _GOLD if model["temp"] >= 62 else
             (_ORANGE if model["temp"] >= 48 else _GREEN))
        _set("score", f"{model['score']:.0f}", br.get("step", ""))
        _set("breadth", f"{int(_num(br.get('up')))} / {int(_num(br.get('down')))}",
             f"上涨占比 {model['up_ratio'] * 100:.1f}%")
        _set("limit", f"{int(_num(br.get('limit_up')))} / "
                      f"{int(_num(br.get('limit_dn')))}",
             f"跌停 {int(_num(br.get('limit_dn')))} 家")
        _set("loss", f"{_num(br.get('loss_idx')):.0f}", "越高越亏钱",
             _RED if _num(br.get("loss_idx")) > 60 else _FG)
        _set("amt", f"{_num(br.get('amt')):.0f} 亿", "")
        fund = snap.get("fund") or []
        if fund:
            _set("margin", f"{_num(fund[-1].get('bal')):.0f} 亿",
                 f"5日 {model['mchg5']:+.0f} 亿",
                 _RED if model["mchg5"] >= 0 else _GREEN)
        else:
            _set("margin", "—", "无数据")
        _avg_hot = (sum(_num(h.get("pct")) for h in hot) / len(hot)) if hot else 0.0
        _set("mom", f"{model['parts']['mom']:.0f}",
             f"热门板块均涨 {_avg_hot:+.1f}%")
        _set("pos", model["pos"], model["lvl"], _GOLD)
        _set("abreadth", f"{ab:.0f}%", f"乖离 z {bz:+.2f}",
             _RED if ab >= 50 else _GREEN)

        # 全量独有
        fz = model.get("zb_rate") or 0
        _set("zb", f"{fz * 100:.0f}%" if full else "—",
             "封板质量" if full else "需全量扫描")
        _set("south", f"{model.get('south') or 0:+.1f} 亿" if full else "—",
             "跨境资金" if full else "需全量扫描")
        _set("maxlb", f"{model.get('max_lb') or 0} 板" if full else "—",
             "连板高度" if full else "需全量扫描")
        _set("netsum", f"{model.get('net_sum') or 0:+.0f} 亿" if full
             and (full.get("net") or model.get("net_sum")) else "—",
             "净流入合计" if full and (full.get("net") or model.get("net_sum"))
             else ("接口无数据" if full else "需全量扫描"))
        secs = snap.get("sectors") or []
        _set("topind", secs[0]["name"][:6] if secs else "—",
             f"{secs[0]['pct']:+.1f}%" if secs else "")

        badge.config(text=f"仓位 {model['pos']} · {model['lvl']} · "
                          f"温度 {model['temp']:.0f}")

        # 六维条
        for k, (bar_l, val_l) in _dim_bars.items():
            v = model["parts"].get(k, 0)
            n = int(round(v / 10))
            col = _RED if v >= 60 else (_ORANGE if v >= 45 else _GREEN)
            bar_l.config(text="█" * n + "░" * (10 - n), fg=col)
            val_l.config(text=f"{v:.0f}")

        # 作战计划 + 风险
        plan_txt.configure(state="normal")
        plan_txt.delete("1.0", "end")
        for ln in _plan_text(snap, model).split("\n"):
            plan_txt.insert("end", "· " + ln + "\n", ("h",))
        plan_txt.insert("end", "\n⚠ 风险信号\n", ("h",))
        for r in model["risks"]:
            plan_txt.insert("end", "  - " + str(r) + "\n",
                            ("ok",) if "未触发" in str(r) else ("risk",))
        if full.get("zt"):
            rows = sorted(full["zt"], key=lambda r: -_num(r.get("lb")))[:5]
            txt = " / ".join(f"{r.get('name')}({int(_num(r.get('lb')))}板)"
                             for r in rows if r.get("name"))
            if txt:
                plan_txt.insert("end", "\n🔥 涨停梯队\n  - " + txt + "\n", ("h",))
        if full.get("net"):
            rows = sorted(full["net"], key=lambda r: -_num(r.get("net")))[:5]
            txt = " / ".join(f"{r.get('name')} {_num(r.get('net')):+.1f}亿"
                             for r in rows if r.get("name"))
            if txt:
                plan_txt.insert("end", "\n💵 主力净流入 Top5\n  - " + txt + "\n",
                                ("h",))
        plan_txt.configure(state="disabled")

        # 三图
        _setup(fig)
        gs = fig.add_gridspec(1, 3, wspace=0.24, left=0.055, right=0.985,
                              top=0.88, bottom=0.18)
        ax1 = fig.add_subplot(gs[0, 0]); _style(ax1, "6060 广度%（近 40 日）")
        if pool:
            tail = pool[-40:]
            x = np.arange(len(tail)); vals = [p[1] for p in tail]
            ax1.fill_between(x, 0, vals, where=np.array(vals) >= 50,
                             color=_RED, alpha=0.18)
            ax1.fill_between(x, 0, vals, where=np.array(vals) < 50,
                             color=_GREEN, alpha=0.18)
            ax1.plot(x, vals, color="#FFAB91", lw=1.3)
            ax1.axhline(50, color=_DIM, lw=0.6, ls=":")
            ax1.set_ylim(0, 100)
            step = max(1, len(tail) // 5)
            ax1.set_xticks(list(range(0, len(tail), step)))
            ax1.set_xticklabels([tail[i][0][5:] for i in
                                 range(0, len(tail), step)],
                                rotation=30, fontsize=8, color=_DIM)
        else:
            ax1.text(0.5, 0.5, "暂无 6060 数据", transform=ax1.transAxes,
                     ha="center", va="center", color=_DIM, fontsize=10)

        ax2 = fig.add_subplot(gs[0, 1]); _style(ax2, "上证指数（近 60 日 + MA5/MA20）")
        if df is not None and len(df):
            tail = df.tail(60).reset_index(drop=True)
            xx = np.arange(len(tail))
            ax2.plot(xx, tail["close"], color=_FG, lw=1.1, label="上证")
            ax2.plot(xx, tail["close"].rolling(5).mean(), color=_ORANGE,
                     lw=0.9, label="MA5")
            ax2.plot(xx, tail["close"].rolling(20).mean(), color=_BLUE,
                     lw=0.9, label="MA20")
            step = max(1, len(tail) // 5)
            ax2.set_xticks(list(range(0, len(tail), step)))
            ax2.set_xticklabels([str(tail["date"].iloc[i])[5:] for i in
                                 range(0, len(tail), step)],
                                rotation=30, fontsize=8, color=_DIM)
            ax2.legend(fontsize=8, facecolor=_PANEL, edgecolor=_DIM,
                       labelcolor=_FG)
        else:
            ax2.text(0.5, 0.5, "暂无指数数据", transform=ax2.transAxes,
                     ha="center", va="center", color=_DIM, fontsize=10)

        ax3 = fig.add_subplot(gs[0, 2]); _style(ax3, "板块强度 Top8（涨幅%）")
        secs2 = sorted((snap.get("sectors") or []),
                       key=lambda s: -_num(s.get("pct")))[:8][::-1]
        if secs2:
            ys = np.arange(len(secs2))
            vals = [_num(s.get("pct")) for s in secs2]
            cols = [_RED if v >= 0 else _GREEN for v in vals]
            ax3.barh(ys, vals, color=cols, alpha=0.85, height=0.6)
            ax3.set_yticks(ys)
            ax3.set_yticklabels([str(s.get("name"))[:5] for s in secs2],
                                fontsize=8, color=_FG)
            for y, v in zip(ys, vals):
                ax3.text(v + (0.1 if v >= 0 else -0.1), y, f"{v:+.1f}",
                         va="center", ha="left" if v >= 0 else "right",
                         fontsize=8, color=_FG)
            ax3.axvline(0, color=_DIM, lw=0.6)
        else:
            ax3.text(0.5, 0.5, "暂无板块数据", transform=ax3.transAxes,
                     ha="center", va="center", color=_DIM, fontsize=10)
        canvas.draw()

        # 状态栏
        td = snap.get("trade_date") or "—"
        extra = "· 含全量扫描" if full else "· 轻量（点刷新做全量扫描）"
        state.config(text=f"📦 库存 {td} {extra}")

    _draw(get_snap())
    fr.figure = fig
    fr.kpi = {k: v[0] for k, v in _cells.items()}
    fr.state_label = state
    return fr, _draw
