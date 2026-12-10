"""🎯 游资K线 — 各路游资操盘模式 + BBIBOLL + 彩带

按钮入口：主界面 Row3「🎯游资K」。
标的来源与「📈一目均衡」弹窗一致：指数 / ETF / 持仓股 / 近期热门股，
支持下拉选择，也支持手动输入 6 位代码（可带 sh/sz 前缀）。

模式说明基于公开流传的游资风格总结整理，仅作学习参考，不构成投资建议。
"""

from __future__ import annotations

import queue
import sqlite3
import threading
import traceback
import webbrowser

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import numpy as np
import pandas as pd

_BG = "#0d1117"
_PANEL = "#141a21"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_CYAN = "#4fc3f7"
_RED = "#ef5350"
_GREEN = "#26a69a"

INDEX_LIST = [
    ("sh000001", "上证指数", True),
    ("sz399001", "深证成指", True),
    ("sz399006", "创业板指", True),
    ("sh000300", "沪深300", True),
    ("sh000905", "中证500", True),
    ("sh000016", "上证50", True),
    ("sz399300", "沪深300(深)", True),
]
ETF_LIST = [
    ("510300", "沪深300ETF", False),
    ("510500", "中证500ETF", False),
    ("510050", "上证50ETF", False),
    ("159915", "创业板ETF", False),
    ("512100", "中证1000ETF", False),
    ("512880", "证券ETF", False),
    ("515050", "5GETF", False),
    ("515790", "光伏ETF", False),
]

# 副图 / 主图指标名称
_SUB_NAMES = {
    "vol": "成交量+量均线", "macd": "MACD", "rsi": "RSI6",
    "kdj": "KDJ", "bias": "乖离BIAS6", "volratio": "量比",
    "ztpanel": "连板高度", "atr": "ATR14波动",
}
_OV_NAMES = {
    "ma": "均线 MA5/10/20/60", "bbi": "BBI 中轨 + BBIBOLL 轨道",
    "ribbon": "红蓝彩带", "zt": "涨停标记", "yizi": "一字板标记",
    "platform20": "20日平台高", "platform60": "60日关键点",
    "pivot": "前高关键点", "bull": "多头排列区", "vollead": "量能领先标记",
}

# 游资模式：公开风格总结 + 本地 Skill 精髓 + 各自独立的主图/副图指标组合
MODES = [
    {"name": "股天乐", "tag": "BBI 彩带流", "trend": "bbi",
     "subs": ("vol", "macd"), "overlays": ("bbi", "ribbon"),
     "core": "中轨彩带定多空，BBIBOLL 负责具体买卖点。",
     "entry": "彩带转红且股价站上 BBI（或回踩 BBIBOLL 下轨回升）→ 试仓/加仓。",
     "exit": "彩带由红转蓝，或有效跌破 BBI → 卖出。",
     "risk": "颜色切换即风控，蓝带不持股、不逆势补仓。",
     "badge": "彩带红=多头 / 蓝=空头\nBBI 中轨定买卖",
     "formula": "BBI=(MA3+MA6+MA12+MA24)/4；上下轨=BBI±2×STD(BBI,11)；"
                "彩带按价格与 BBI、MA20 相对位置红蓝分区",
     "ma": (5, 10, 20, 60)},
    {"name": "赵老哥", "tag": "打板接力", "trend": "ma5",
     "subs": ("vol", "macd"), "overlays": ("ma", "zt"),
     "core": "打板与龙头接力，重势不重价，MA5 为短线生命线。",
     "entry": "涨停且收盘在 MA5 上方，次日强势承接 → 打板/半路。",
     "exit": "收盘跌破 MA5，或高位放量滞涨 → 减仓/离场。",
     "risk": "不接连续加速后的高位板，炸板即走。",
     "badge": "MA5 = 短线生命线\n涨停且站上 MA5 → 打板",
     "formula": "买：当日涨幅≥9.5% 且 收盘>MA5（★标注涨停）；"
                "卖：收盘跌破 MA5；只看强度不看价格高低",
     "ma": (5, 10, 20, 60)},
    {"name": "章盟主", "tag": "趋势波段", "trend": "ma20",
     "subs": ("vol", "macd"), "overlays": ("ma", "bbi"),
     "core": "大市值趋势票，重仓做波段，MA20/MA60 为持仓依据。",
     "entry": "MA20 上行且股价站上 MA20，缩量回踩不破 → 建仓。",
     "exit": "有效跌破 MA60，或 MA20 拐头向下 → 减仓。",
     "risk": "趋势票不追高，跌破关键均线先减一半。",
     "badge": "MA20 上行 = 持仓\n跌破 MA60 → 减仓",
     "formula": "买：上穿 MA20 且 MA20 向上；卖：跌破 MA60；"
                "参考 BBIBOLL 轨道判断波段高低点",
     "ma": (5, 10, 20, 60)},
    {"name": "作手新一", "tag": "低吸半路", "trend": "ma10",
     "subs": ("vol", "rsi"), "overlays": ("ma",),
     "core": "低吸与半路，强调分时强度与情绪拐点。",
     "entry": "回踩 MA10 不破、RSI 低位回升 → 低吸。",
     "exit": "RSI 进入超买或跌破 MA10 → 兑现。",
     "risk": "弱势市场降低仓位，不做退潮期接力。",
     "badge": "MA10 支撑低吸\nRSI 低位拐头 → 进场",
     "formula": "买：收盘>MA10 且 RSI6 上穿 35；"
                "卖：RSI6>75 或 收盘跌破 MA10；副图看 RSI 拐点",
     "ma": (5, 10, 20, 60)},
    {"name": "炒股养家", "tag": "情绪周期", "trend": "ma5",
     "subs": ("vol", "ztpanel"), "overlays": ("ma", "zt"),
     "core": "情绪周期与连板高度，强者恒强。",
     "entry": "情绪修复期出现 2 连板，且板块效应增强 → 参与。",
     "exit": "连板中断、跌破 MA5 或情绪退潮 → 离场。",
     "risk": "退潮期空仓，不接高位断板。",
     "badge": "2 连板起参与\n连板中断 / 破 MA5 → 走",
     "formula": "买：连续涨停≥2 日（副图连板高度）；"
                "卖：连板中断或收盘跌破 MA5；★标注每个涨停",
     "ma": (5, 10, 20, 60)},
    {"name": "佛山无影脚", "tag": "一字秒板", "trend": "ma5",
     "subs": ("vol", "ztpanel"), "overlays": ("zt", "yizi"),
     "core": "一字板/秒板，重封单与开盘强度。",
     "entry": "一字涨停（开盘≈最高）且量能萎缩 → 排队/次日看承接。",
     "exit": "开板放量或收盘跌破前一日实体 → 走。",
     "risk": "开板即风险，绝不恋战。",
     "badge": "◆ 一字板 / 秒板\n开板即走，不恋战",
     "formula": "一字板：涨停且 (最高-最低)/昨收<1.2%；"
                "卖：开板放量或收盘跌破前一日实体；副图看连板高度",
     "ma": (5, 10, 20, 60)},
    {"name": "乔帮主", "tag": "超跌反包", "trend": "ma5",
     "subs": ("vol", "bias"), "overlays": ("ma",),
     "core": "超跌低吸与核按钮反包，重乖离修复。",
     "entry": "BIAS6 深度负乖离后站回 MA5 → 低吸试错。",
     "exit": "BIAS6 正乖离过大或冲高回落 → 卖出。",
     "risk": "只做第一次反包，失败不补仓。",
     "badge": "BIAS6 负乖离见底\n站回 MA5 → 反包",
     "formula": "买：BIAS6 前值<-6 且 上穿 MA5；卖：BIAS6>8；"
                "副图看乖离极值（-6 / +8 两条阈值线）",
     "ma": (5, 10, 20, 60)},
    {"name": "小鳄鱼", "tag": "平台突破", "trend": "ma10",
     "subs": ("vol", "volratio"), "overlays": ("ma", "platform20"),
     "core": "高价股/次新突破，重平台与量能。",
     "entry": "突破 20 日平台高点且放量 1.5 倍 → 跟进。",
     "exit": "跌破 MA10 或突破失败回落 → 止损。",
     "risk": "平台假突破立即认错。",
     "badge": "突破 20 日平台高\n量比 ≥1.5 → 跟进",
     "formula": "买：收盘创 20 日新高 且 量比>1.5；"
                "卖：跌破 MA10；主图金色虚线为 20 日平台高",
     "ma": (5, 10, 20, 60)},
    {"name": "北京炒家", "tag": "低位首板", "trend": "ma5",
     "subs": ("vol", "ztpanel"), "overlays": ("zt",),
     "core": "首板与低位接力，重换手与题材新鲜度。",
     "entry": "低位首板（近 5 日无涨停）且量能放大 → 打板。",
     "exit": "次日不能连板或跌破 MA5 → 卖出。",
     "risk": "只做首板，不接高位一致板。",
     "badge": "近 5 日无涨停的首板\n次日不连板 → 走",
     "formula": "买：涨停 且 前 5 日无涨停；卖：次日未连板或跌破 MA5；"
                "★标注涨停，副图看连板高度确认是否首板",
     "ma": (5, 10, 20, 60)},
    {"name": "退学炒股", "tag": "多头排列", "trend": "ma20",
     "subs": ("vol", "macd"), "overlays": ("ma", "bull"),
     "core": "均线多头排列的趋势波段，重纪律。",
     "entry": "MA5>MA10>MA20 且股价回踩 MA5 不破 → 持有/加仓。",
     "exit": "MA5 下穿 MA10 或跌破 MA20 → 减仓。",
     "risk": "趋势破坏先离场，不猜底。",
     "badge": "MA5>MA10>MA20 = 多头\n回踩 MA5 不破 → 加仓",
     "formula": "买：多头排列 且 上穿 MA5；卖：MA5 下穿 MA10；"
                "红色浅底为多头排列区间",
     "ma": (5, 10, 20, 60)},
    {"name": "方新侠", "tag": "题材锁仓", "trend": "ma5",
     "subs": ("vol", "macd"), "overlays": ("ma", "bbi"),
     "core": "资金雄厚，题材敏锐，引导+锁仓做波段。",
     "entry": "题材放量突破平台后缩量回踩 MA5/MA10 不破 → 锁仓跟随。",
     "exit": "放量跌破 MA10，或 BBIBOLL 上轨滞涨 → 兑现。",
     "risk": "锁仓看承接，跌破 MA10 先减仓。",
     "badge": "放量突破 → 缩量回踩锁仓\n跌破 MA10 → 减仓",
     "formula": "买：突破 20 日平台 且 量比>1.5；"
                "卖：收盘跌破 MA10；用 BBIBOLL 上轨判断波段压力",
     "ma": (5, 10, 20, 60)},
    {"name": "孙哥(古北路)", "tag": "板块联动", "trend": "ma20",
     "subs": ("vol", "volratio"), "overlays": ("ma", "bbi"),
     "core": "大资金引导，板块联动，重势与容量。",
     "entry": "板块效应走强、个股放量站上 MA20 → 跟随主线。",
     "exit": "板块退潮或收盘跌破 MA20 → 离场。",
     "risk": "只做有板块效应的主线，不做孤立个股。",
     "badge": "板块联动 + 站上 MA20\n量比放大 → 跟主线",
     "formula": "买：上穿 MA20 且 量比>1.3；"
                "卖：收盘跌破 MA20；副图量比确认资金介入",
     "ma": (5, 10, 20, 60)},
    {"name": "陈小群", "tag": "龙头跟随", "trend": "ma10",
     "subs": ("vol", "rsi"), "overlays": ("ma",),
     "core": "跟随顶级游资，做龙头补涨与题材跟随。",
     "entry": "龙头走强、跟风股回踩 MA10 且 RSI 回升 → 低吸。",
     "exit": "RSI 超买或跌破 MA10 → 兑现。",
     "risk": "龙头断板即撤，不接最后一棒。",
     "badge": "跟随龙头 · MA10 低吸\nRSI 超买 → 兑现",
     "formula": "买：收盘>MA10 且 RSI6 上穿 35；"
                "卖：RSI6>78 或 跌破 MA10；只跟主线龙头",
     "ma": (5, 10, 20, 60)},
    {"name": "利弗莫尔", "tag": "关键点突破", "trend": "ma20",
     "subs": ("vol", "atr"), "overlays": ("platform60", "pivot"),
     "core": "关键点突破 + 最小阻力线，顺势加仓。",
     "entry": "放量突破 60 日关键点（前高）→ 买入；回踩不破继续持有。",
     "exit": "跌破前高关键点或 MA20 → 止损。",
     "risk": "只做关键点突破，假突破立刻离场。",
     "badge": "突破 60 日关键点 = 最小阻力线\n假突破立即离场",
     "formula": "买：收盘≥60日高×0.999 且 量比>1.5；"
                "卖：跌破 MA20；主图橙线=60日关键点，青点线=前高",
     "ma": (5, 10, 20, 60)},
    {"name": "瑞鹤仙", "tag": "量能领先", "trend": "ma10",
     "subs": ("vol", "volratio"), "overlays": ("ma", "vollead"),
     "core": "量能领先 + 价格结构，先见量后见价。",
     "entry": "量比持续放大、价格站稳 MA5/MA10 → 跟随。",
     "exit": "量能萎缩或跌破 MA10 → 离场。",
     "risk": "量价背离先减仓，不追无量拉升。",
     "badge": "量能领先 → 价格跟随\n量价背离 → 减仓",
     "formula": "买：量比>1.5 且 MA5>MA10 且 收盘>MA5；"
                "卖：跌破 MA10；主图青色圆点为量能领先日",
     "ma": (5, 10, 20, 60)},
    {"name": "温州帮", "tag": "凶悍快打", "trend": "ma5",
     "subs": ("vol", "volratio"), "overlays": ("ma", "zt"),
     "core": "温州帮凶悍，快进快出，擅砸盘与情绪加速。",
     "entry": "放量突破、封板果断时跟随，只做最强主线。",
     "exit": "放量滞涨或炸板，次日低开即走。",
     "risk": "砸盘凶，跟错立即断臂，不接高位。",
     "badge": "快进快出 · 放量跟随\n炸板 / 滞涨即走",
     "formula": "买：涨停 且 量比>1.5；卖：跌破 MA5 或 放量滞涨；"
                "★标注涨停，副图量比确认资金强度",
     "ma": (5, 10, 20, 60)},
    {"name": "成都系", "tag": "题材快打", "trend": "ma5",
     "subs": ("vol", "macd"), "overlays": ("ma", "zt"),
     "core": "成都帮题材快打，快进快出，重情绪与速度。",
     "entry": "题材启动、放量涨停，MA5 上方承接 → 半路/打板。",
     "exit": "断板或跌破 MA5 → 离场。",
     "risk": "只做启动首日，不接连续加速。",
     "badge": "题材启动 · MA5 上方打板\n断板 → 离场",
     "formula": "买：涨停 且 量比>1.3；卖：跌破 MA5；"
                "MACD 红柱放大确认动能",
     "ma": (5, 10, 20, 60)},
    {"name": "苏州帮", "tag": "跟风快进", "trend": "ma10",
     "subs": ("vol", "rsi"), "overlays": ("ma",),
     "core": "苏州帮以跟风为主，快进快出，重节奏。",
     "entry": "主线走强、个股站上 MA10 且 RSI 回升 → 跟风。",
     "exit": "RSI 超买或跌破 MA10 → 兑现。",
     "risk": "跟风不做龙头首阴，退潮即撤。",
     "badge": "主线跟风 · MA10 上方\nRSI 超买 → 兑现",
     "formula": "买：上穿 MA10 且 量比>1.2；"
                "卖：RSI6>75 或 跌破 MA10",
     "ma": (5, 10, 20, 60)},
    {"name": "涅槃重升", "tag": "趋势题材", "trend": "ma20",
     "subs": ("vol", "macd"), "overlays": ("ma", "bbi"),
     "core": "趋势 + 题材共振，波段持有，重势。",
     "entry": "MA20 上行、题材催化，回踩 MA20/MA10 不破 → 建仓。",
     "exit": "跌破 MA20 或 MACD 顶背离 → 减仓。",
     "risk": "趋势破坏先离场，不猜底。",
     "badge": "趋势 + 题材共振\n跌破 MA20 → 减仓",
     "formula": "买：上穿 MA20 且 MA20 向上；"
                "卖：跌破 MA20；MACD 顶背离预警",
     "ma": (5, 10, 20, 60)},
    {"name": "著名刺客", "tag": "龙虎榜跟踪", "trend": "ma5",
     "subs": ("vol", "volratio"), "overlays": ("ma", "zt"),
     "core": "跟踪龙虎榜知名席位，做次日溢价与接力。",
     "entry": "龙虎榜净买靠前、次日站上 MA5 且放量 → 跟随。",
     "exit": "跌破 MA5 或席位转卖 → 离场。",
     "risk": "量化/拉萨席位不跟，次日低开走弱即撤。",
     "badge": "龙虎榜净买 + MA5 上方\n席位转卖 → 撤",
     "formula": "买：涨停 且 收盘>MA5；卖：跌破 MA5；"
                "结合龙虎榜席位识别真假资金",
     "ma": (5, 10, 20, 60)},
    {"name": "呼家楼", "tag": "趋势白马", "trend": "ma20",
     "subs": ("vol", "macd"), "overlays": ("ma", "bull"),
     "core": "呼家楼偏趋势白马，重仓做中长波段。",
     "entry": "多头排列、业绩与赛道支撑，回踩 MA20 不破 → 建仓。",
     "exit": "跌破 MA20 或 MA60 → 减仓。",
     "risk": "白马走坏先减半，不逆势加仓。",
     "badge": "多头排列 · 白马波段\n跌破 MA20 → 减仓",
     "formula": "买：多头排列 且 上穿 MA5；"
                "卖：跌破 MA20/MA60；红色浅底=多头区",
     "ma": (5, 10, 20, 60)},
    {"name": "张素芬", "tag": "牛散低价体系", "trend": "ma20",
     "subs": ("vol", "bias"), "overlays": ("ma", "platform60"),
     "core": "牛散张素芬：低价+国资+横盘买入，长期分散持有。",
     "entry": "低价横盘、缩量筑底后放量站上 MA20 → 分批建仓。",
     "exit": "跌破 MA20 或逻辑破坏 → 减仓，不追高。",
     "risk": "分散持仓、长期纪律，不靠消息与技术。",
     "badge": "低价横盘 · 放量站上 MA20\n分散 + 长期纪律",
     "formula": "买：上穿 MA20 且 量比>1.1；"
                "卖：跌破 MA20；主图橙线=60日平台/成本参考",
     "ma": (5, 10, 20, 60)},
    {"name": "拉萨天团(量化)", "tag": "高频勿跟", "trend": "ma5",
     "subs": ("vol", "volratio"), "overlays": ("ma",),
     "core": "拉萨/量化席位高频 T+0，次日砸盘概率高，作反面参照。",
     "entry": "仅作识别：巨量脉冲、尾盘异动多为量化行为，不建议跟随。",
     "exit": "次日低开或量能骤降 → 远离。",
     "risk": "量化席位不是接力资金，跟买易被砸。",
     "badge": "量化高频 · 反面参照\n勿盲目跟随",
     "formula": "识别：量比>2 的脉冲放量且无持续；"
                "次日低开概率高，仅作风险提示",
     "ma": (5, 10, 20, 60)},
    {"name": "北向资金", "tag": "外资估值", "trend": "ma20",
     "subs": ("vol", "macd"), "overlays": ("ma", "bull"),
     "core": "外资看估值与基本面，不追妖股，偏白马龙头。",
     "entry": "北向连续净买、多头排列，回踩 MA20 不破 → 跟随。",
     "exit": "北向连续净卖或跌破 MA60 → 减仓。",
     "risk": "外资逻辑偏中线，短期波动不追涨杀跌。",
     "badge": "估值 + 基本面 · 中线\n连续净卖 → 减仓",
     "formula": "买：多头排列 且 上穿 MA20 且 量比>1；"
                "卖：跌破 MA60；偏白马与权重",
     "ma": (5, 10, 20, 60)},
    {"name": "机构席位", "tag": "长线连续买入", "trend": "ma20",
     "subs": ("vol", "atr"), "overlays": ("ma", "platform60"),
     "core": "机构专用席位连续净买，中线布局，重确定性。",
     "entry": "机构连续 3 日净买、突破 60 日关键点 → 中线建仓。",
     "exit": "机构转净卖或跌破 MA20 → 减仓。",
     "risk": "看连续性与金额，单日大买不代表趋势。",
     "badge": "机构连续净买 + 关键点突破\n机构转卖 → 减仓",
     "formula": "买：突破 60 日高 且 MA20 向上 且 量比>1.2；"
                "卖：跌破 MA20；副图 ATR 衡量波动",
     "ma": (5, 10, 20, 60)},
]


def _cross_up(a, b):
    return (a > b) & (a.shift(1) <= b.shift(1))


def _cross_dn(a, b):
    return (a < b) & (a.shift(1) >= b.shift(1))


def _stock_options(app):
    opts, seen = [], set()

    def add(sym, name, is_idx):
        if sym in seen:
            return
        seen.add(sym)
        opts.append((sym, name, is_idx))

    for sym, name, is_idx in INDEX_LIST:
        add(sym, name, is_idx)
    for sym, name, is_idx in ETF_LIST:
        add(sym, name, is_idx)
    try:
        if app is not None and hasattr(app, "_get_all_holding_stocks"):
            for sname, scode, gidx, _pos in app._get_all_holding_stocks():
                tag = "持仓" if gidx == 1 else ("龙头" if gidx == 2 else "其他")
                add(str(scode).zfill(6), f"{sname}({scode})[{tag}]", False)
    except Exception:
        pass
    try:
        from logic.stock_names import get_news_stocks_merged_recent_days
        for sname, scode in get_news_stocks_merged_recent_days(ndays=3)[:30]:
            add(str(scode).zfill(6), f"{sname}({scode})[热门]", False)
    except Exception:
        pass
    return opts


def _today_picks():
    """当日主线前 10（强势板块领涨/成分）+ 妖股前 10（涨停池连板）。"""
    out = []
    # 主线：行业板块涨幅前 5，每个板块取涨幅前 2 → 前 10
    try:
        from ui.market_cockpit import _industries
        inds = _industries()[:5]
        import akshare as ak
        cnt = 0
        for ind in inds:
            try:
                df = ak.stock_board_industry_cons_em(symbol=ind["name"])
            except Exception:
                continue
            if df is None or df.empty:
                continue
            df = df.copy()
            code_col = next((c for c in df.columns if "代码" in c), None)
            name_col = next((c for c in df.columns if "名称" in c), None)
            pct_col = next((c for c in df.columns if "涨跌幅" in c), None)
            if not (code_col and name_col):
                continue
            if pct_col:
                df[pct_col] = pd.to_numeric(df[pct_col], errors="coerce")
                df = df.sort_values(pct_col, ascending=False)
            for _, r in df.head(2).iterrows():
                code = str(r[code_col]).zfill(6)
                pct = float(r.get(pct_col) or 0) if pct_col else 0.0
                reason = (f"主线板块「{ind['name']}」涨幅 {ind['pct']:+.2f}%，"
                          f"净流入 {ind['net']:+.2f} 亿，"
                          f"涨/跌 {ind['up']}/{ind['down']} 家，"
                          f"板块领涨 {ind['leader']}"
                          f"（{ind['leader_pct']:+.2f}%）\n"
                          f"该股当日涨幅 {pct:+.2f}%，属板块内涨幅前列，"
                          f"按「主线前 10」自动置顶。")
                out.append({"code": code, "kind": "主线",
                            "sector": ind["name"], "reason": reason,
                            "disp": f"{r[name_col]}({code})[主线·{ind['name']}]"})
                cnt += 1
            if cnt >= 10:
                break
    except Exception as e:
        print(f"[游资K] 主线取数失败: {e}", flush=True)
    # 妖股：涨停池按连板/封单排序前 10
    try:
        from ui.market_cockpit import _zt_pool
        rows = (_zt_pool() or {}).get("rows") or []
        for r in rows[:10]:
            code = str(r["code"]).zfill(6)
            reason = (f"涨停池入选：{r['lb']} 连板，封板资金 {r['fund']:.2f} 亿，"
                      f"换手 {r['turn']:.1f}%，所属 {r['ind']}，"
                      f"妖股分 {r['score']:.0f}"
                      + (f"，炸板 {r['broke']} 次" if r.get("broke") else "，未炸板"))
            out.append({"code": code, "kind": "妖股",
                        "sector": r.get("ind", ""), "reason": reason,
                        "lb": r["lb"], "score": r["score"],
                        "disp": f"{r['name']}({code})[妖股{r['lb']}板]"})
    except Exception as e:
        print(f"[游资K] 妖股取数失败: {e}", flush=True)
    return out


_TAG_COLORS = (
    ("📅", "#7c4dff"), ("🏛", "#26a69a"), ("🏦", "#4fc3f7"),
    ("🧑", "#ffb74d"), ("📜", "#ab47bc"), ("💰", "#66bb6a"),
    ("🌡", "#ef5350"), ("🐉", "#ff5252"), ("🧭", "#ffd54f"),
)


def _tag_color(tag):
    for p, c in _TAG_COLORS:
        if tag.startswith(p):
            return c
    return "#90a4ae"


def _stock_tags(code, name):
    """财经日历 / 大基金机构 / 资金流 等标签。"""
    tags = []
    try:
        from ui.tab_finance_calendar import calendar_tag
        t = calendar_tag(code, name)
        if t:
            tags.append("📅财经日历")
    except Exception:
        pass
    try:
        from ui.tab_bigfund import bigfund_tags
        t = bigfund_tags(code, name)
        if t:
            tags.extend(t.split())
    except Exception:
        pass
    try:
        from ui.tab_moneyflow import moneyflow_tags
        t = moneyflow_tags(code)
        if t:
            tags.append(t)
    except Exception:
        pass
    seen, out = set(), []
    for t in tags:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _stock_news(name, code, limit=24):
    """从本地资讯库抓取与个股相关的新闻标题与链接。"""
    out, seen = [], set()
    try:
        from data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        try:
            rows = conn.execute(
                "SELECT title, url, source, publish_time, crawled_at "
                "FROM crawled_articles "
                "WHERE title LIKE ? OR (content LIKE ? AND title NOT LIKE ?) "
                "ORDER BY id DESC LIMIT ?",
                (f"%{name}%", f"%{name}%", f"%{code}%", limit)).fetchall()
        except Exception:
            rows = []
        for title, url, source, pt, ct in rows:
            title = (title or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            out.append({"title": title, "url": url or "",
                        "source": source or "", "time": (pt or ct or "")[:16]})
        try:
            rows2 = conn.execute(
                "SELECT title, link, source, ts FROM yaogu_news_analysis "
                "WHERE title LIKE ? ORDER BY id DESC LIMIT ?",
                (f"%{name}%", limit)).fetchall()
        except Exception:
            rows2 = []
        for title, link, source, ts in rows2:
            title = (title or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            out.append({"title": title, "url": link or "",
                        "source": source or "资讯分析",
                        "time": str(ts or "")[:16]})
        conn.close()
    except Exception as e:
        print(f"[游资K] 新闻读取失败: {e}", flush=True)
    out.sort(key=lambda r: r["time"], reverse=True)
    return out[:limit]


def _stock_logic_rows(code, name):
    try:
        from data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            "SELECT logic, date, source FROM stock_logic "
            "WHERE stock_name LIKE ? OR stock_name LIKE ? "
            "ORDER BY id DESC LIMIT 6",
            (f"%{name}%", f"%{code}%")).fetchall()
        conn.close()
        return [r for r in rows if r and r[0]]
    except Exception:
        return []


def _hotmoney_docs(key, limit=200):
    """该游资已导入的文档（scope=游资，作者或标题命中）。"""
    out = []
    try:
        from data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            "SELECT id, author, title, COALESCE(length(content),0), "
            "COALESCE(imported_at,'') FROM zuxun_hotmoney_docs "
            "WHERE COALESCE(scope,'游资')='游资' "
            "AND (author LIKE ? OR title LIKE ?) "
            "ORDER BY id DESC LIMIT ?",
            (f"%{key}%", f"%{key}%", limit)).fetchall()
        conn.close()
        out = rows
    except Exception:
        out = []
    return out


def _hotmoney_skills(key, limit=60):
    """该游资已提取的 Skill。"""
    try:
        from data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(
            "SELECT id, author, COALESCE(skill_content,''), "
            "COALESCE(doc_count,0), COALESCE(version,1), "
            "COALESCE(created_at,'') FROM zuxun_hotmoney_skills "
            "WHERE COALESCE(scope,'游资')='游资' "
            "AND (author LIKE ? OR skill_content LIKE ?) "
            "ORDER BY id DESC LIMIT ?",
            (f"%{key}%", f"%{key}%", limit)).fetchall()
        conn.close()
        return rows
    except Exception:
        return []


def _doc_text(doc_id):
    try:
        from data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        r = conn.execute(
            "SELECT title, author, COALESCE(content,''), COALESCE(src_path,'') "
            "FROM zuxun_hotmoney_docs WHERE id=?", (int(doc_id),)).fetchone()
        conn.close()
        return r or ("", "", "", "")
    except Exception:
        return ("", "", "", "")


def _compute(df):
    d = df.copy()
    for col in ("open", "high", "low", "close", "volume"):
        d[col] = pd.to_numeric(d[col], errors="coerce")
    c, o, h, l, v = (d["close"], d["open"], d["high"],
                     d["low"], d["volume"])
    ind = {"c": c, "o": o, "h": h, "l": l, "v": v,
           "date": d["date"].astype(str).str.slice(0, 10)}
    for n in (3, 5, 6, 10, 12, 20, 24, 60):
        ind[f"ma{n}"] = c.rolling(n).mean()
    bbi = (ind["ma3"] + ind["ma6"] + ind["ma12"] + ind["ma24"]) / 4
    std = bbi.rolling(11).std()
    ind["bbi"] = bbi
    ind["bb_up"] = bbi + 2 * std
    ind["bb_dn"] = bbi - 2 * std
    ind["rsi6"] = 100 - 100 / (1 + c.diff().clip(lower=0).rolling(6).mean()
                               / (-c.diff().clip(upper=0)).rolling(6).mean())
    ind["bias6"] = (c - ind["ma6"]) / ind["ma6"] * 100
    ind["zt"] = c.pct_change() >= 0.095
    # MACD
    e12, e26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    dif = e12 - e26
    dea = dif.ewm(span=9, adjust=False).mean()
    ind["dif"], ind["dea"], ind["macd"] = dif, dea, (dif - dea) * 2
    # 成交量均线
    ind["vma5"] = v.rolling(5).mean()
    ind["vma10"] = v.rolling(10).mean()
    # 量比（相对 5 日均量）
    ind["volratio"] = v / ind["vma5"].replace(0, np.nan)
    # KDJ
    low9, high9 = l.rolling(9).min(), h.rolling(9).max()
    rsv = (c - low9) / (high9 - low9).replace(0, np.nan) * 100
    k = rsv.ewm(com=2, adjust=False).mean()
    dd = k.ewm(com=2, adjust=False).mean()
    ind["k"], ind["d"], ind["j"] = k, dd, 3 * k - 2 * dd
    # ATR14
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()],
                   axis=1).max(axis=1)
    ind["atr14"] = tr.rolling(14).mean()
    # 平台 / 关键点
    ind["hh20"] = h.rolling(20).max()
    ind["hh60"] = h.rolling(60).max()
    # 一字板
    ind["yizi"] = ind["zt"] & ((h - l) / c.shift().replace(0, np.nan) < 0.012)
    # 连板高度
    zt_arr = ind["zt"].fillna(False).astype(int).values
    lb = np.zeros(len(zt_arr), dtype=int)
    run = 0
    for i, val in enumerate(zt_arr):
        run = run + 1 if val else 0
        lb[i] = run
    ind["lianban"] = pd.Series(lb, index=c.index)
    return ind


def _trend_mask(mode, ind):
    c = ind["c"]
    t = mode["trend"]
    if t == "bbi":
        return (ind["bbi"] > ind["bbi"].shift(1)) & (c > ind["bbi"])
    if t == "ma5":
        return c > ind["ma5"]
    if t == "ma10":
        return c > ind["ma10"]
    if t == "ma20":
        return (ind["ma20"] > ind["ma20"].shift(1)) & (c > ind["ma20"])
    return c > ind["bbi"]


def _signals(mode, ind):
    c, o, h = ind["c"], ind["o"], ind["h"]
    n = mode["name"]
    if n == "股天乐":
        buy = _cross_up(c, ind["bbi"]) & _trend_mask(mode, ind)
        sell = _cross_dn(c, ind["bbi"])
    elif n == "赵老哥":
        buy = ind["zt"] & (c > ind["ma5"])
        sell = _cross_dn(c, ind["ma5"])
    elif n == "章盟主":
        buy = _cross_up(c, ind["ma20"]) & (ind["ma20"] > ind["ma20"].shift(1))
        sell = _cross_dn(c, ind["ma60"])
    elif n == "作手新一":
        buy = (c > ind["ma10"]) & ((ind["rsi6"] > 35)
                                   & (ind["rsi6"].shift(1) <= 35))
        sell = (ind["rsi6"] > 75) | _cross_dn(c, ind["ma10"])
    elif n == "炒股养家":
        buy = ind["zt"] & ind["zt"].shift(1).fillna(False)
        sell = _cross_dn(c, ind["ma5"])
    elif n == "佛山无影脚":
        buy = ind["zt"] & ((h - o).abs() / c < 0.005)
        sell = (c < o) & ind["zt"].shift(1).fillna(False)
    elif n == "乔帮主":
        buy = _cross_up(c, ind["ma5"]) & (ind["bias6"].shift(1) < -6)
        sell = ind["bias6"] > 8
    elif n == "小鳄鱼":
        hi20 = h.rolling(20).max()
        buy = (c >= hi20 * 0.999) & (ind["v"] > ind["vma5"] * 1.5)
        sell = _cross_dn(c, ind["ma10"])
    elif n == "北京炒家":
        recent_zt = ind["zt"].shift(1).fillna(False).rolling(5).max().astype(bool)
        buy = ind["zt"] & (~recent_zt)
        sell = _cross_dn(c, ind["ma5"])
    elif n == "退学炒股":
        buy = ((ind["ma5"] > ind["ma10"]) & (ind["ma10"] > ind["ma20"])
               & _cross_up(c, ind["ma5"]))
        sell = _cross_dn(ind["ma5"], ind["ma10"])
    elif n == "方新侠":
        hi20 = h.rolling(20).max().shift(1)
        buy = (c > hi20) & (ind["volratio"] > 1.5)
        sell = _cross_dn(c, ind["ma10"])
    elif n == "孙哥(古北路)":
        buy = _cross_up(c, ind["ma20"]) & (ind["volratio"] > 1.3)
        sell = _cross_dn(c, ind["ma20"])
    elif n == "陈小群":
        buy = (c > ind["ma10"]) & ((ind["rsi6"] > 35)
                                   & (ind["rsi6"].shift(1) <= 35))
        sell = (ind["rsi6"] > 78) | _cross_dn(c, ind["ma10"])
    elif n == "利弗莫尔":
        hi60 = h.rolling(60).max().shift(1)
        buy = (c >= hi60 * 0.999) & (ind["volratio"] > 1.5)
        sell = _cross_dn(c, ind["ma20"])
    elif n == "瑞鹤仙":
        buy = ((ind["volratio"] > 1.5) & (c > ind["ma5"])
               & (ind["ma5"] > ind["ma10"]))
        sell = _cross_dn(c, ind["ma10"])
    elif n == "温州帮":
        buy = ind["zt"] & (ind["volratio"] > 1.5)
        sell = _cross_dn(c, ind["ma5"])
    elif n == "成都系":
        buy = ind["zt"] & (ind["volratio"] > 1.3)
        sell = _cross_dn(c, ind["ma5"])
    elif n == "苏州帮":
        buy = _cross_up(c, ind["ma10"]) & (ind["volratio"] > 1.2)
        sell = _cross_dn(c, ind["ma10"])
    elif n == "涅槃重升":
        buy = (_cross_up(c, ind["ma20"])
               & (ind["ma20"] > ind["ma20"].shift(1)))
        sell = _cross_dn(c, ind["ma20"])
    elif n == "著名刺客":
        buy = ind["zt"] & (c > ind["ma5"])
        sell = _cross_dn(c, ind["ma5"])
    elif n == "呼家楼":
        bull = (ind["ma5"] > ind["ma10"]) & (ind["ma10"] > ind["ma20"])
        buy = bull & _cross_up(c, ind["ma5"])
        sell = _cross_dn(c, ind["ma20"])
    elif n == "张素芬":
        buy = (_cross_up(c, ind["ma20"])
               & (ind["volratio"] > 1.1))
        sell = _cross_dn(c, ind["ma20"])
    elif n == "拉萨天团(量化)":
        buy = (ind["volratio"] > 2.0) & (c > o)
        sell = _cross_dn(c, ind["ma5"])
    elif n == "北向资金":
        bull = (ind["ma5"] > ind["ma10"]) & (ind["ma10"] > ind["ma20"])
        buy = bull & _cross_up(c, ind["ma20"])
        sell = _cross_dn(c, ind["ma60"])
    else:  # 机构席位
        hi20 = h.rolling(20).max().shift(1)
        buy = ((c > hi20) & (ind["ma20"] > ind["ma20"].shift(1))
               & (ind["volratio"] > 1.2))
        sell = _cross_dn(c, ind["ma20"])
    return buy.fillna(False), sell.fillna(False)


class HotMoneyDialog:
    def __init__(self, root, app=None):
        self.root = root
        self.app = app
        self.q = queue.Queue()
        self.df = None
        self.ind = None
        self.name = ""
        self.code = ""
        self.is_idx = False
        self.size = 15
        self.mode_idx = 0
        self.after_job = None
        self.busy = False
        self._pick_info = {}
        self._build()
        self._update_sub_label()
        self._refresh_tabs()
        self.win.after(150, self._poll)
        self._load()
        self.win.after(1200, self._load_leaders)

    def _load_leaders(self):
        """异步把当日主线前10与妖股插入标的列表最上方。"""

        def worker():
            try:
                picks = _today_picks()
            except Exception as e:
                print(f"[游资K] 当日主线/妖股取数失败: {e}", flush=True)
                picks = []
            if picks:
                self.q.put(("leaders", picks))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_leaders(self, picks):
        cur = self.symbol_var.get()
        merged = {}
        for p in picks:
            merged.setdefault(p["disp"], (p["code"], False))
        for k, v in self.sym_map.items():
            merged.setdefault(k, v)
        self.sym_map = merged
        self.sym_cb["values"] = list(merged.keys())
        self._pick_info = {p["code"]: p for p in picks}
        if cur in merged:
            self.symbol_var.set(cur)
        code = str(getattr(self, "code", "") or "")[-6:]
        if code:
            self._check_logic(code, self.name)

    # ── UI ──
    def _build(self):
        self.win = tk.Toplevel(self.root)
        self.win.title("🎯 游资K线 · BBIBOLL + 彩带 — DEEPSEA")
        try:
            self.win.state("zoomed")
        except Exception:
            try:
                self.win.geometry(
                    f"{self.win.winfo_screenwidth()}x"
                    f"{self.win.winfo_screenheight() - 40}+0+0")
            except Exception:
                self.win.geometry("1500x920")
        self.win.configure(bg=_BG)

        bar = tk.Frame(self.win, bg="#080d16")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🎯 游资K线", bg="#080d16", fg=_GOLD,
                 font=("", 16, "bold")).pack(side=tk.LEFT, padx=10, pady=8)

        tk.Label(bar, text="模式", bg="#080d16", fg=_DIM,
                 font=("", 11)).pack(side=tk.LEFT, padx=(8, 2))
        self.mode_var = tk.StringVar(value=MODES[0]["name"])
        self.mode_cb = ttk.Combobox(
            bar, textvariable=self.mode_var, state="readonly", width=12,
            values=[m["name"] for m in MODES])
        self.mode_cb.pack(side=tk.LEFT, padx=2)
        self.mode_cb.bind("<<ComboboxSelected>>", lambda e: self._mode_changed())

        tk.Label(bar, text="标的", bg="#080d16", fg=_DIM,
                 font=("", 11)).pack(side=tk.LEFT, padx=(10, 2))
        opts = _stock_options(self.app)
        self.sym_map = {f"{name}": (sym, is_idx)
                        for sym, name, is_idx in opts}
        self.symbol_var = tk.StringVar(
            value="上证指数" if "上证指数" in self.sym_map else "")
        self.sym_cb = ttk.Combobox(
            bar, textvariable=self.symbol_var, width=26, state="normal",
            values=list(self.sym_map.keys()))
        self.sym_cb.pack(side=tk.LEFT, padx=2)
        self.sym_cb.bind("<Return>", lambda e: self._load())

        def shift(d):
            vals = list(self.sym_map.keys())
            if not vals:
                return
            cur = self.symbol_var.get()
            i = vals.index(cur) if cur in vals else -1
            self.symbol_var.set(vals[(i + d) % len(vals)])
            self._load()

        tk.Button(bar, text="◀", width=3, bg="#1f2937", fg="white",
                  relief=tk.FLAT, command=lambda: shift(-1)).pack(
            side=tk.LEFT, padx=1)
        tk.Button(bar, text="▶", width=3, bg="#1f2937", fg="white",
                  relief=tk.FLAT, command=lambda: shift(1)).pack(
            side=tk.LEFT, padx=1)
        tk.Button(bar, text="加载", bg="#1f6feb", fg="white",
                  font=("", 11, "bold"), relief=tk.FLAT,
                  command=self._load).pack(side=tk.LEFT, padx=6)

        self.status = tk.StringVar(value="准备加载…")
        tk.Label(bar, textvariable=self.status, bg="#080d16",
                 fg=_DIM, font=("", 11)).pack(side=tk.LEFT, padx=8)

        tk.Button(bar, text="❓ 说明", bg="#455A64", fg="white",
                  relief=tk.FLAT, command=self._help).pack(
            side=tk.RIGHT, padx=4, pady=8)
        tk.Button(bar, text="A+", bg="#37474F", fg="white", width=3,
                  relief=tk.FLAT,
                  command=lambda: self._font(1)).pack(side=tk.RIGHT, padx=2)
        self.size_lbl = tk.Label(bar, text=str(self.size), bg="#080d16",
                                 fg=_GOLD, font=("", 12, "bold"), width=3)
        self.size_lbl.pack(side=tk.RIGHT)
        tk.Button(bar, text="A-", bg="#37474F", fg="white", width=3,
                  relief=tk.FLAT,
                  command=lambda: self._font(-1)).pack(side=tk.RIGHT, padx=2)

        bar2 = tk.Frame(self.win, bg="#0f1622")
        bar2.pack(fill=tk.X)
        self.opt_vars = {}
        for key, label, default in (
                ("ribbon", "彩带", True), ("bbiboll", "BBIBOLL", True),
                ("ma", "均线", True), ("signals", "买卖点", True)):
            v = tk.BooleanVar(value=default)
            self.opt_vars[key] = v
            tk.Checkbutton(bar2, text=label, variable=v, bg="#0f1622",
                           fg=_FG, selectcolor="#1b2735",
                           activebackground="#0f1622",
                           activeforeground=_GOLD, font=("", 11),
                           command=self._redraw).pack(side=tk.LEFT, padx=6)
        self.sub_lbl = tk.Label(bar2, text="", bg="#0f1622", fg="#ffb74d",
                                font=("", 11))
        self.sub_lbl.pack(side=tk.LEFT, padx=12)
        tk.Label(bar2, text="  彩带：红=多头 / 蓝=空头   ▲买 ▼卖 ★涨停 ◆一字",
                 bg="#0f1622", fg="#80cbc4", font=("", 11)).pack(
            side=tk.LEFT, padx=6)

        body = tk.PanedWindow(self.win, orient=tk.HORIZONTAL, sashwidth=6,
                              bg="#1c2733")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        left = tk.Frame(body, bg=_BG)
        right = tk.Frame(body, bg=_PANEL, width=340)
        body.add(left, stretch="always")
        body.add(right, minsize=300)
        self.body = body
        self._build_logic_panel()

        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            self.nb = ttk.Notebook(left)
            self.nb.pack(fill=tk.BOTH, expand=True)
            chart_tab = tk.Frame(self.nb, bg=_BG)
            self.nb.add(chart_tab, text=" 📈 K线 ")
            self.fig = Figure(figsize=(10, 7.2), dpi=100, facecolor=_BG)
            self.canvas = FigureCanvasTkAgg(self.fig, chart_tab)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            doc_tab = tk.Frame(self.nb, bg=_PANEL)
            self.nb.add(doc_tab, text=" 📚 游资文档 ")
            self._build_doc_tab(doc_tab)
            skill_tab = tk.Frame(self.nb, bg=_PANEL)
            self.nb.add(skill_tab, text=" 🧠 关联Skill ")
            self._build_skill_tab(skill_tab)
        except Exception:
            traceback.print_exc()
            self.fig = self.canvas = None

        tk.Label(right, text="📖 游资模式手册", bg="#132033", fg=_CYAN,
                 font=("", 13, "bold"), anchor="w").pack(fill=tk.X)
        txt_wrap = tk.Frame(right, bg=_PANEL)
        txt_wrap.pack(fill=tk.BOTH, expand=True)
        self.txt = tk.Text(txt_wrap, bg="#0b1220", fg=_FG, bd=0,
                           highlightthickness=0, wrap=tk.WORD,
                           font=("PingFang SC", 12), padx=8, pady=6)
        vs = ttk.Scrollbar(txt_wrap, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=vs.set)
        self.txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vs.pack(side=tk.RIGHT, fill=tk.Y)

        tk.Label(right, text="🧠 模式思维导图（双击放大 · AI 解读）",
                 bg="#132033", fg=_GOLD, font=("", 12, "bold"),
                 anchor="w").pack(fill=tk.X, pady=(4, 0))
        self.mind = tk.Canvas(right, bg="#0b1220", height=310,
                              highlightthickness=0)
        self.mind.pack(fill=tk.X, padx=4, pady=(0, 4))
        self.mind.bind("<Double-1>", lambda e: self._open_mindmap())
        self.mind.bind("<Configure>", lambda e: self._draw_mind())

    # ── 游资文档 / 关联 Skill 页签 ──
    def _build_doc_tab(self, parent):
        st = ttk.Style()
        st.configure("HD.Treeview", font=("PingFang SC", 12), rowheight=30)
        st.configure("HD.Treeview.Heading",
                     font=("PingFang SC", 12, "bold"))
        self.doc_hint = tk.Label(
            parent, text="", bg=_PANEL, fg="#8b949e",
            font=("PingFang SC", 12), anchor="w")
        self.doc_hint.pack(fill=tk.X, padx=6, pady=(6, 2))
        cols = ("title", "words", "time")
        self.doc_tv = ttk.Treeview(parent, columns=cols, show="headings",
                                   style="HD.Treeview")
        for c, t, w, a in (("title", "文档标题", 620, "w"),
                           ("words", "字数", 80, "center"),
                           ("time", "导入时间", 150, "center")):
            self.doc_tv.heading(c, text=t)
            self.doc_tv.column(c, width=w, anchor=a)
        dsb = ttk.Scrollbar(parent, orient="vertical",
                            command=self.doc_tv.yview)
        self.doc_tv.configure(yscrollcommand=dsb.set)
        self.doc_tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0),
                         pady=(0, 6))
        dsb.pack(side=tk.RIGHT, fill=tk.Y, pady=(0, 6))
        self.doc_tv.bind("<Double-1>", lambda e: self._open_doc_text())

    def _build_skill_tab(self, parent):
        self.skill_hint = tk.Label(
            parent, text="", bg=_PANEL, fg="#8b949e",
            font=("PingFang SC", 12), anchor="w")
        self.skill_hint.pack(fill=tk.X, padx=6, pady=(6, 2))
        cols = ("name", "ver", "words", "time")
        self.skill_tv = ttk.Treeview(parent, columns=cols, show="headings",
                                     height=9, style="HD.Treeview")
        for c, t, w, a in (("name", "Skill 名称", 420, "w"),
                           ("ver", "版本", 70, "center"),
                           ("words", "字数", 80, "center"),
                           ("time", "时间", 150, "center")):
            self.skill_tv.heading(c, text=t)
            self.skill_tv.column(c, width=w, anchor=a)
        self.skill_tv.pack(fill=tk.X, padx=6)
        self.skill_tv.bind("<<TreeviewSelect>>",
                           lambda e: self._show_skill())

        inner = ttk.Notebook(parent)
        inner.pack(fill=tk.BOTH, expand=True, padx=6, pady=(4, 6))
        tx = tk.Frame(inner, bg=_BG)
        inner.add(tx, text=" 📄 文本 ")
        self.skill_txt = tk.Text(tx, bg="#0b1220", fg="#c9d1d9", bd=0,
                                 highlightthickness=0, wrap=tk.WORD,
                                 font=("PingFang SC", 12), padx=8, pady=6)
        sb = ttk.Scrollbar(tx, orient="vertical",
                           command=self.skill_txt.yview)
        self.skill_txt.configure(yscrollcommand=sb.set)
        self.skill_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.skill_txt.bind("<Double-1>", lambda e: self._open_skill_text())
        gr = tk.Frame(inner, bg=_BG)
        inner.add(gr, text=" 🧠 图形化 ")
        self.skill_cv = tk.Canvas(gr, bg="#0b1220", highlightthickness=0)
        gsb = ttk.Scrollbar(gr, orient="vertical",
                            command=self.skill_cv.yview)
        self.skill_cv.configure(yscrollcommand=gsb.set)
        self.skill_cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        gsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.skill_cv.bind("<Double-1>", lambda e: self._open_skill_graph())
        self._skill_rows = {}
        self._cur_skill = ""

    def _refresh_tabs(self):
        """按当前游资刷新文档与 Skill 列表。"""
        if not hasattr(self, "doc_tv"):
            return
        name = MODES[self.mode_idx]["name"]
        key = name.split("(")[0]
        try:
            docs = _hotmoney_docs(key)
        except Exception:
            docs = []
        self.doc_tv.delete(*self.doc_tv.get_children())
        for i, (did, author, title, words, ts) in enumerate(docs):
            self.doc_tv.insert(
                "", "end", iid=f"d{did}",
                values=(f"{author}｜{title}", f"{int(words)}",
                        str(ts).replace("T", " ")[:16]))
        self.doc_hint.config(
            text=f"📚 {key} · 已导入文档 {len(docs)} 篇"
                 "（双击查看原文；无数据可在「祖训·游资」页签导入）")

        try:
            skills = _hotmoney_skills(key)
        except Exception:
            skills = []
        self.skill_tv.delete(*self.skill_tv.get_children())
        self._skill_rows = {}
        for sid, author, content, dcnt, ver, ts in skills:
            title = (content.strip().splitlines() or [f"{author} Skill"])[0]
            title = title.lstrip("# ").strip()[:60]
            iid = f"s{sid}"
            self._skill_rows[iid] = content
            self.skill_tv.insert(
                "", "end", iid=iid,
                values=(f"{title}", f"v{ver}", f"{len(content)}",
                        str(ts).replace("T", " ")[:16]))
        self.skill_hint.config(
            text=f"🧠 {key} · 已提取 Skill {len(skills)} 个"
                 "（点选查看；双击文本/图形化可全屏 + 字调）")
        if skills:
            first = f"s{skills[0][0]}"
            self.skill_tv.selection_set(first)
            self.skill_tv.focus(first)
            self._show_skill()
        else:
            self.skill_txt.delete("1.0", "end")
            self.skill_txt.insert("end", "（该游资暂无已提取 Skill）")
            self.skill_cv.delete("all")

    def _show_skill(self):
        sel = self.skill_tv.selection()
        if not sel:
            return
        content = self._skill_rows.get(sel[0], "")
        self._cur_skill = content
        self.skill_txt.delete("1.0", "end")
        self.skill_txt.insert("end", content or "（空）")
        cv = self.skill_cv
        cv.delete("all")
        lines = [ln for ln in (content or "").splitlines()]
        if not lines:
            return
        root = _md_tree(lines, MODES[self.mode_idx]["name"] + " Skill")
        W = max(240, cv.winfo_width())
        H = max(160, cv.winfo_height())
        _mind_tree_draw(cv, root, W, H, max(9, self.size - 6),
                        max(180, int(W / 3.2)), 30, 8, 14)

    def _open_skill_text(self):
        """文本双击 → 全屏弹窗，带字调。"""
        content = getattr(self, "_cur_skill", "") or ""
        name = MODES[self.mode_idx]["name"]
        win = tk.Toplevel(self.win)
        win.title(f"📄 {name} · Skill 文本")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1400x900")
        win.configure(bg="#0b1220")
        state = {"size": max(11, self.size)}
        bar = tk.Frame(win, bg="#132033")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=f"📄 {name} · Skill 文本（双击列表项可全屏）",
                 bg="#132033", fg=_GOLD, font=("", 15, "bold")).pack(
            side=tk.LEFT, padx=10, pady=6)
        box = tk.Frame(win, bg="#0b1220")
        box.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        txt = tk.Text(box, bg="#0b1220", fg="#d5dde5", bd=0,
                      highlightthickness=0, wrap=tk.WORD, padx=10, pady=8)
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.insert("end", content or "（空）")
        txt.config(state="disabled")
        size_lbl = tk.Label(bar, text=str(state["size"]), bg="#132033",
                            fg=_GOLD, font=("", 12, "bold"), width=3)
        size_lbl.pack(side=tk.RIGHT, padx=2)

        def apply():
            txt.configure(font=("PingFang SC", state["size"]))
            txt.configure(state="normal")
            txt.configure(state="disabled")
            size_lbl.config(text=str(state["size"]))

        def bump(d):
            state["size"] = max(10, min(36, state["size"] + d))
            apply()

        for text_, cmd in (("A+", lambda: bump(1)), ("A-", lambda: bump(-1))):
            tk.Button(bar, text=text_, bg="#37474F", fg="white", width=3,
                      relief=tk.FLAT, font=("", 11, "bold"),
                      command=cmd).pack(side=tk.RIGHT, padx=2)
        tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white",
                  relief=tk.FLAT, font=("", 11),
                  command=win.destroy).pack(side=tk.RIGHT, padx=8)
        apply()

    def _open_skill_graph(self):
        """图形化双击 → 全屏弹窗，带字调与滚动。"""
        content = getattr(self, "_cur_skill", "") or ""
        name = MODES[self.mode_idx]["name"]
        win = tk.Toplevel(self.win)
        win.title(f"🧠 {name} · Skill 图形化")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1500x900")
        win.configure(bg="#0b1220")
        state = {"size": max(11, self.size)}
        bar = tk.Frame(win, bg="#132033")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=f"🧠 {name} · Skill 图形化",
                 bg="#132033", fg=_GOLD, font=("", 15, "bold")).pack(
            side=tk.LEFT, padx=10, pady=6)
        wrap = tk.Frame(win, bg="#0b1220")
        wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        cv = tk.Canvas(wrap, bg="#0b1220", highlightthickness=0)
        xsb = ttk.Scrollbar(wrap, orient="horizontal", command=cv.xview)
        ysb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        cv.configure(xscrollcommand=xsb.set, yscrollcommand=ysb.set)
        xsb.pack(side=tk.BOTTOM, fill=tk.X)
        ysb.pack(side=tk.RIGHT, fill=tk.Y)
        cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        root = _md_tree((content or "").splitlines(), name + " Skill")

        def redraw(_e=None):
            cv.delete("all")
            W = max(400, cv.winfo_width())
            H = max(300, cv.winfo_height())
            _mind_tree_draw(cv, root, W, H, max(9, state["size"] - 4),
                            max(200, min(340, int(W / 4.0))), 46, 12, 18)

        def apply():
            size_lbl.config(text=str(state["size"]))
            redraw()

        def bump(d):
            state["size"] = max(10, min(34, state["size"] + d))
            apply()

        size_lbl = tk.Label(bar, text=str(state["size"]), bg="#132033",
                            fg=_GOLD, font=("", 12, "bold"), width=3)
        size_lbl.pack(side=tk.RIGHT, padx=2)
        for text_, cmd in (("A+", lambda: bump(1)), ("A-", lambda: bump(-1))):
            tk.Button(bar, text=text_, bg="#37474F", fg="white", width=3,
                      relief=tk.FLAT, font=("", 11, "bold"),
                      command=cmd).pack(side=tk.RIGHT, padx=2)
        tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white",
                  relief=tk.FLAT, font=("", 11),
                  command=win.destroy).pack(side=tk.RIGHT, padx=8)
        cv.bind("<Configure>", redraw)
        win.after(120, redraw)

    def _open_doc_text(self):
        sel = self.doc_tv.selection()
        if not sel:
            return
        did = sel[0].lstrip("d")
        title, author, content, src = _doc_text(did)
        win = tk.Toplevel(self.win)
        win.title(f"📄 {title or '文档'}")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1100x800")
        win.configure(bg="#0b1220")
        bar = tk.Frame(win, bg="#132033")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=f"{author}｜{title}", bg="#132033", fg=_GOLD,
                 font=("", 14, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white",
                  relief=tk.FLAT, command=win.destroy).pack(side=tk.RIGHT,
                                                            padx=6)
        if src:
            tk.Label(bar, text=src, bg="#132033", fg="#78909c",
                     font=("", 10)).pack(side=tk.RIGHT, padx=8)
        box = tk.Frame(win, bg="#0b1220")
        box.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        t = tk.Text(box, bg="#0b1220", fg="#d5dde5", bd=0,
                    highlightthickness=0, wrap=tk.WORD,
                    font=("PingFang SC", 14), padx=10, pady=8)
        s = ttk.Scrollbar(box, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=s.set)
        t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        s.pack(side=tk.RIGHT, fill=tk.Y)
        t.insert("end", content or "（无正文）")
        t.config(state="disabled")

    # ── 选股逻辑 / 新闻面板（仅妖股、主线个股显示）──
    def _build_logic_panel(self):
        fr = tk.Frame(self.body, bg=_PANEL, width=360)
        self.logic_frame = fr
        head = tk.Frame(fr, bg="#132033")
        head.pack(fill=tk.X)
        self.logic_title = tk.Label(
            head, text="🧩 选股逻辑", bg="#132033", fg=_GOLD,
            font=("", 13, "bold"), anchor="w")
        self.logic_title.pack(side=tk.LEFT, padx=4)
        tk.Button(head, text="✕", bg="#132033", fg=_DIM, bd=0,
                  font=("", 11, "bold"), relief=tk.FLAT,
                  activebackground="#1b2735", activeforeground=_GOLD,
                  command=self._hide_logic).pack(side=tk.RIGHT, padx=4)

        self.tag_bar = tk.Frame(fr, bg=_PANEL)
        self.tag_bar.pack(fill=tk.X, padx=4, pady=(4, 0))

        self.logic_txt = tk.Text(fr, bg="#0b1220", fg=_FG, bd=0,
                                 highlightthickness=0, wrap=tk.WORD,
                                 font=("PingFang SC", 12),
                                 height=8, padx=6, pady=4)
        self.logic_txt.pack(fill=tk.X, padx=4, pady=(4, 2))

        tk.Label(fr, text="📰 相关新闻（双击打开链接）", bg="#132033",
                 fg=_CYAN, font=("", 12, "bold"), anchor="w").pack(
            fill=tk.X, pady=(2, 0))
        news_wrap = tk.Frame(fr, bg=_PANEL)
        news_wrap.pack(fill=tk.BOTH, expand=True)
        self.news_txt = tk.Text(news_wrap, bg="#0b1220", fg="#c9d1d9", bd=0,
                                highlightthickness=0, wrap=tk.WORD,
                                font=("PingFang SC", 12), padx=6, pady=4)
        nsb = ttk.Scrollbar(news_wrap, orient="vertical",
                           command=self.news_txt.yview)
        self.news_txt.configure(yscrollcommand=nsb.set)
        self.news_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        nsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.news_txt.tag_configure(
            "link", foreground="#4fc3f7", underline=True)
        self.news_txt.tag_configure("meta", foreground="#78909c")
        self.news_txt.tag_configure("empty", foreground="#78909c")
        self.news_txt.bind("<Double-1>", self._news_dbl)
        self.news_txt.bind("<Motion>", self._news_hover)
        self._news_urls = {}
        self._logic_shown = False

    def _news_hover(self, e):
        idx = self.news_txt.index(f"@{e.x},{e.y}")
        line = int(idx.split(".")[0])
        self.news_txt.config(cursor="hand2" if line in self._news_urls
                             else "xterm")

    def _news_dbl(self, e):
        idx = self.news_txt.index(f"@{e.x},{e.y}")
        line = int(idx.split(".")[0])
        url = self._news_urls.get(line)
        if url:
            try:
                webbrowser.open(url)
            except Exception as ex:
                print(f"[游资K] 打开链接失败: {ex}", flush=True)

    def _show_logic(self, info, name, code):
        info = info or {}
        kind = info.get("kind", "")
        if kind in ("妖股", "主线"):
            self.logic_title.config(
                text=f"🧩 选股逻辑 · {kind}　{name}({code})")
        else:
            self.logic_title.config(text=f"📰 个股资讯　{name}({code})")
        for w in self.tag_bar.winfo_children():
            w.destroy()
        badges = []
        if kind == "妖股":
            badges.append("🌡妖股")
        elif kind == "主线":
            badges.append("🧭主线")
        try:
            badges += _stock_tags(code, name)
        except Exception:
            pass
        for t in badges:
            tk.Label(self.tag_bar, text=t, bg=_tag_color(t), fg="#0b1220",
                     font=("", 11, "bold"), padx=6, pady=1).pack(
                side=tk.LEFT, padx=2)

        lines = []
        if info.get("reason"):
            lines.append(info["reason"])
        if info.get("sector"):
            lines.append(f"所属方向：{info['sector']}")
        try:
            for logic, d, src in _stock_logic_rows(code, name):
                lines.append(f"【{d or ''} {src or '逻辑库'}】{logic}")
        except Exception:
            pass
        if not lines:
            lines.append("（该股未命中妖股/主线标签，本地暂无逻辑记录；"
                         "下方为相关新闻）")
        self.logic_txt.config(state="normal")
        self.logic_txt.delete("1.0", "end")
        self.logic_txt.insert("end", "\n".join(lines) or "（暂无选股逻辑记录）")
        self.logic_txt.config(state="disabled")

        self.news_txt.delete("1.0", "end")
        self._news_urls = {}
        news = _stock_news(name, code)
        if not news:
            self.news_txt.insert(
                "end", "（本地资讯库暂无该股新闻，可在妖股/主线弹窗抓取后回看）",
                "empty")
        else:
            for i, it in enumerate(news, 1):
                meta = "　".join(x for x in (it["source"], it["time"]) if x)
                start = self.news_txt.index("end-1c")
                line = int(start.split(".")[0])
                self.news_txt.insert("end", f"{i}. {it['title']}\n",
                                     ("link",) if it["url"] else ())
                if it["url"]:
                    self._news_urls[line] = it["url"]
                if meta:
                    self.news_txt.insert("end", f"   {meta}\n", "meta")
        if not self._logic_shown:
            self.body.add(self.logic_frame, minsize=300)
            self._logic_shown = True

    def _hide_logic(self):
        if getattr(self, "_logic_shown", False):
            self.body.forget(self.logic_frame)
            self._logic_shown = False

    def _check_logic(self, code, name):
        info = (getattr(self, "_pick_info", {}) or {}).get(str(code)[-6:])
        try:
            self._show_logic(info or {}, name, str(code)[-6:])
        except Exception as e:
            print(f"[游资K] 资讯面板失败: {e}", flush=True)

    # ── 字体 / 说明 ──
    def _font(self, d):
        self.size = max(10, min(28, self.size + d))
        self.size_lbl.config(text=str(self.size))
        self.txt.config(font=("PingFang SC", self.size - 2))
        try:
            self.logic_txt.config(font=("PingFang SC", self.size - 3))
            self.news_txt.config(font=("PingFang SC", self.size - 3))
        except Exception:
            pass
        self._redraw()
        self._draw_mind()

    def _draw_mind(self):
        cv = getattr(self, "mind", None)
        if cv is None:
            return
        try:
            draw_mindmap(cv, MODES[self.mode_idx], full=False,
                         base=max(8, self.size - 7))
        except Exception as e:
            print(f"[游资K] 绘制思维导图失败: {e}", flush=True)

    def _open_mindmap(self):
        try:
            show_mindmap_dialog(self.win, self.mode_idx, self.size, self)
        except Exception as e:
            print(f"[游资K] 打开思维导图失败: {e}", flush=True)

    def _help(self):
        try:
            show_hotmoney_help(self.win, self.mode_idx, self.size,
                               on_switch=self._goto_mode)
        except Exception as e:
            print(f"[游资K] 打开说明失败: {e}", flush=True)

    def _goto_mode(self, idx):
        self.mode_idx = max(0, min(len(MODES) - 1, idx))
        self.mode_var.set(MODES[self.mode_idx]["name"])
        self._update_sub_label()
        self._render_manual()
        self._redraw()
        self._refresh_tabs()

    def _update_sub_label(self):
        mode = MODES[self.mode_idx]
        sub = " + ".join(_SUB_NAMES.get(k, k)
                         for k in mode.get("subs") or ())
        ov = "、".join(_OV_NAMES.get(k, k)
                      for k in mode.get("overlays") or ())
        self.sub_lbl.config(text=f"主图：{ov}　|　副图：{sub}（随模式切换）")

    def _mode_changed(self):
        self.mode_idx = [m["name"] for m in MODES].index(self.mode_var.get())
        self._update_sub_label()
        self._render_manual()
        self._redraw()
        self._refresh_tabs()

    # ── 数据 ──
    def _parse(self):
        raw = self.symbol_var.get().strip()
        if raw in self.sym_map:
            sym, is_idx = self.sym_map[raw]
            name = raw.split("(")[0]
            return sym, name, is_idx
        m = None
        import re
        m = re.search(r"\d{6}", raw)
        if not m:
            self.status.set("⚠ 请输入 6 位代码或从下拉框选择")
            return None
        code = m.group(0)
        is_idx = bool(re.match(r"^(sh|sz)?(000001|399001|399006|000300|"
                               r"000905|000016|000688|932000)$", code)) and \
            (raw.lower().startswith(("sh", "sz")) or code.startswith("399"))
        sym = code
        name = raw.replace(code, "").strip() or code
        try:
            from logic.stock_names import get_stock_name_by_code
            nm = get_stock_name_by_code(code)
            if nm:
                name = nm
        except Exception:
            pass
        return sym, name, is_idx

    def _load(self):
        if self.busy:
            return
        p = self._parse()
        if not p:
            return
        sym, name, is_idx = p
        self.busy = True
        self.status.set(f"⏳ 加载 {name}…")

        def worker():
            try:
                df = None
                if self.app is not None and hasattr(
                        self.app, "_fetch_ichimoku_kline_data"):
                    df = self.app._fetch_ichimoku_kline_data(
                        sym, "daily", is_index=is_idx)
                if df is None:
                    from ui._akshare_fetcher import (fetch_daily_kline,
                                                     fetch_index_daily)
                    if is_idx:
                        df = fetch_index_daily(sym, days=260)
                    else:
                        code6 = sym[-6:]
                        df = fetch_daily_kline(code6, days=260)
                self.q.put(("data", df, name, sym, is_idx))
            except Exception as e:
                self.q.put(("err", str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "data":
                    _, df, name, sym, is_idx = item
                    self.busy = False
                    if df is None or len(df) < 40:
                        self.status.set(f"⚠ {name} 未取到足够K线")
                        continue
                    self.df = df.copy()
                    for cn, en in (("日期", "date"), ("开盘", "open"),
                                   ("最高", "high"), ("最低", "low"),
                                   ("收盘", "close"), ("成交量", "volume")):
                        if cn in self.df.columns and en not in self.df.columns:
                            self.df = self.df.rename(columns={cn: en})
                    if "date" not in self.df.columns:
                        self.df["date"] = [str(i) for i in range(len(self.df))]
                    for col in ("open", "high", "low", "close", "volume"):
                        if col not in self.df.columns:
                            self.df[col] = 0
                    self.ind = _compute(self.df)
                    self.name, self.code, self.is_idx = name, sym, is_idx
                    self.status.set(
                        f"✅ {name} ({sym}) · {len(df)} 根日K · "
                        f"{str(self.df['date'].iloc[-1])[:10]}")
                    self._render_manual()
                    self._redraw()
                    try:
                        self._check_logic(sym, name)
                    except Exception as e:
                        print(f"[游资K] 逻辑面板: {e}", flush=True)
                elif item[0] == "err":
                    self.busy = False
                    self.status.set(f"⚠ 加载失败：{item[1]}")
                elif item[0] == "leaders":
                    self._apply_leaders(item[1])
        except queue.Empty:
            pass
        try:
            if self.win.winfo_exists():
                self.win.after(160, self._poll)
        except Exception:
            pass

    # ── 绘制 ──
    def _render_manual(self):
        mode = MODES[self.mode_idx]
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.tag_configure("h", foreground=_GOLD,
                               font=("PingFang SC", self.size, "bold"))
        self.txt.tag_configure("k", foreground=_CYAN,
                               font=("PingFang SC", self.size - 2, "bold"))
        self.txt.insert("end", f"【{mode['name']}】 {mode.get('tag', '')}\n", "h")
        for label, key in (("核心", "core"), ("入场", "entry"),
                           ("离场", "exit"), ("风控", "risk")):
            self.txt.insert("end", f"{label}：", "k")
            self.txt.insert("end", mode[key] + "\n\n")
        self.txt.insert("end", "指标组合\n", "h")
        ov = "、".join(_OV_NAMES.get(k, k)
                      for k in mode.get("overlays") or ())
        sub = "、".join(_SUB_NAMES.get(k, k)
                       for k in mode.get("subs") or ())
        self.txt.insert("end", f"主图：{ov}\n副图：{sub}\n")
        self.txt.insert("end", f"图上标注：{mode.get('badge', '')}\n\n")
        if self.ind is not None:
            buy, sell = _signals(mode, self.ind)
            rows = []
            for i in range(len(self.ind) - 1, -1, -1):
                if buy.iloc[i]:
                    rows.append(("▲ 买", self.ind["date"].iloc[i],
                                 float(self.ind["c"].iloc[i])))
                if sell.iloc[i]:
                    rows.append(("▼ 卖", self.ind["date"].iloc[i],
                                 float(self.ind["c"].iloc[i])))
                if len(rows) >= 10:
                    break
            self.txt.insert("end", "最近信号\n", "h")
            if rows:
                for act, d, px in rows:
                    self.txt.insert("end", f"{act}  {d}  {px:.2f}\n")
            else:
                self.txt.insert("end", "近期无信号\n")
        self.txt.insert("end", "\n⚠ 模式总结来自公开游资风格，"
                               "仅供学习，不构成投资建议。")
        self.txt.config(state="disabled")
        self._draw_mind()

    def _redraw(self):
        if self.fig is None or self.ind is None:
            return
        try:
            import matplotlib
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Heiti TC", "Arial Unicode MS", "DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            self.fig.clear()
            ind = self.ind
            mode = MODES[self.mode_idx]
            subs = [s for s in (mode.get("subs") or ())]
            rows = 1 + len(subs)
            ratios = [3.6] + [1.0] * len(subs)
            gs = self.fig.add_gridspec(rows, 1, height_ratios=ratios,
                                       hspace=0.08)
            ax = self.fig.add_subplot(gs[0])
            sub_axes = []
            for i in range(len(subs)):
                sub_axes.append(self.fig.add_subplot(gs[i + 1], sharex=ax))
            for a in [ax] + sub_axes:
                a.set_facecolor(_BG)
                a.tick_params(colors=_DIM, labelsize=max(8, self.size - 5))
                for s in a.spines.values():
                    s.set_color("#263238")

            n = len(ind["c"])
            x = np.arange(n)
            c = ind["c"].values
            o = ind["o"].values
            h = ind["h"].values
            l = ind["l"].values
            v = ind["v"].values
            up = c >= o

            # 蜡烛
            ax.vlines(x[up], l[up], h[up], color=_RED, lw=0.8)
            ax.vlines(x[~up], l[~up], h[~up], color=_GREEN, lw=0.8)
            ax.bar(x[up], (c - o)[up] + 1e-9, bottom=o[up],
                   width=0.62, color=_RED, edgecolor="none")
            ax.bar(x[~up], (o - c)[~up] + 1e-9, bottom=c[~up],
                   width=0.62, color=_GREEN, edgecolor="none")

            self._draw_overlays(ax, x, mode, up)

            # 买卖点
            if self.opt_vars["signals"].get():
                buy, sell = _signals(mode, ind)
                bx = np.where(buy.values)[0]
                sx = np.where(sell.values)[0]
                if len(bx):
                    ax.scatter(bx, l[bx] * 0.985, marker="^", s=44,
                               color="#ff1744", edgecolors="white",
                               linewidths=0.4, zorder=5, label="▲买")
                if len(sx):
                    ax.scatter(sx, h[sx] * 1.015, marker="v", s=44,
                               color="#00e676", edgecolors="white",
                               linewidths=0.4, zorder=5, label="▼卖")
            ax.set_title(f"{self.name} ({self.code}) · {mode['name']}模式 · "
                         f"{mode.get('tag', '')}",
                         color=_FG, fontsize=max(11, self.size - 3),
                         loc="left")
            if ax.get_legend_handles_labels()[0]:
                ax.legend(loc="upper left", fontsize=max(7, self.size - 7),
                          facecolor="#0b1220", edgecolor="#263238",
                          labelcolor=_FG, ncol=4, framealpha=0.8)
            self._badge(ax, mode)

            for i, key in enumerate(subs):
                self._draw_sub(sub_axes[i], key, x, ind, up, v)

            last = sub_axes[-1] if sub_axes else ax
            step = max(1, n // 8)
            ticks = list(range(0, n, step))
            last.set_xticks(ticks)
            last.set_xticklabels(
                [str(ind["date"].iloc[i]) for i in ticks],
                rotation=0, color=_DIM)
            ax.set_xlim(-1, n)
            self.fig.subplots_adjust(left=0.06, right=0.995, top=0.93,
                                     bottom=0.06)
            self.canvas.draw_idle()
        except Exception:
            traceback.print_exc()

    def _draw_overlays(self, ax, x, mode, up):
        ind = self.ind
        ov = set(mode.get("overlays") or ())
        c = ind["c"].values
        h = ind["h"].values
        l = ind["l"].values

        # 均线
        if "ma" in ov and self.opt_vars["ma"].get():
            for nn, col in ((5, "#ffd54f"), (10, "#4fc3f7"),
                            (20, "#ce93d8"), (60, "#90a4ae")):
                ax.plot(x, ind[f"ma{nn}"], color=col, lw=0.9,
                        label=f"MA{nn}", alpha=0.9)

        # 彩带 / BBI
        ribbon_on = ("ribbon" in ov) and self.opt_vars["ribbon"].get()
        if ribbon_on:
            trend = _trend_mask(mode, ind).fillna(False).values
            ax.fill_between(x, ind["bbi"].values, ind["ma20"].values,
                            where=trend, color=_RED, alpha=0.16,
                            interpolate=True)
            ax.fill_between(x, ind["bbi"].values, ind["ma20"].values,
                            where=~trend, color="#42a5f5", alpha=0.16,
                            interpolate=True)
            self._mask_line(ax, x, ind["bbi"].values, trend, _RED, 2.6)
            self._mask_line(ax, x, ind["bbi"].values, ~trend, "#42a5f5", 2.6)
        elif "bbi" in ov or self.opt_vars["bbiboll"].get():
            ax.plot(x, ind["bbi"], color="#b0bec5", lw=1.2, label="BBI")

        if "bbi" in ov or self.opt_vars["bbiboll"].get():
            ax.plot(x, ind["bb_up"], color="#4dd0e1", lw=0.9,
                    ls="--", alpha=0.75, label="BBIBOLL")
            ax.plot(x, ind["bb_dn"], color="#4dd0e1", lw=0.9,
                    ls="--", alpha=0.75)

        # 涨停 / 一字板
        if "zt" in ov:
            zi = np.where(ind["zt"].fillna(False).values)[0]
            if len(zi):
                ax.scatter(zi, h[zi] * 1.03, marker="*", s=46,
                           color="#ffd54f", edgecolors="#7a5a00",
                           linewidths=0.3, zorder=6, label="★涨停")
        if "yizi" in ov:
            yi = np.where(ind["yizi"].fillna(False).values)[0]
            if len(yi):
                ax.scatter(yi, h[yi] * 1.06, marker="D", s=30,
                           color="#ff8a65", zorder=6, label="◆一字")

        # 平台 / 关键点
        if "platform20" in ov:
            ax.plot(x, ind["hh20"], color="#ffd54f", lw=1.0, ls="-.",
                    alpha=.85, label="20日平台高")
        if "platform60" in ov:
            ax.plot(x, ind["hh60"], color="#ffb74d", lw=1.1, ls="-.",
                    alpha=.85, label="60日关键点")
        if "pivot" in ov:
            ax.plot(x, ind["hh60"].shift(1), color="#4dd0e1", lw=1.0,
                    ls=":", alpha=.8, label="前高关键点")

        # 多头排列区
        if "bull" in ov:
            bull = ((ind["ma5"] > ind["ma10"])
                    & (ind["ma10"] > ind["ma20"])).fillna(False).values
            if bull.any():
                ax.fill_between(x, np.nanmin(l) * 0.98, np.nanmax(h) * 1.02,
                                where=bull, color=_RED, alpha=0.06,
                                label="多头排列区")

        # 量能领先
        if "vollead" in ov:
            vl = (ind["volratio"] > 1.5).fillna(False).values
            if vl.any():
                ax.scatter(np.where(vl)[0], l[vl] * 0.975, marker="o", s=14,
                           color="#80cbc4", alpha=.85, label="量能领先")

    def _draw_sub(self, ax, key, x, ind, up, v):
        fs = max(8, self.size - 6)
        if key == "vol":
            ax.bar(x[up], v[up], color=_RED, width=0.62, alpha=0.75)
            ax.bar(x[~up], v[~up], color=_GREEN, width=0.62, alpha=0.75)
            ax.plot(x, ind["vma5"], color="#ffd54f", lw=0.8, label="VMA5")
            ax.plot(x, ind["vma10"], color="#4fc3f7", lw=0.8, label="VMA10")
            ax.set_ylabel("VOL", color=_DIM, fontsize=fs)
        elif key == "macd":
            hist = ind["macd"].values
            ax.bar(x, hist, color=np.where(hist >= 0, _RED, _GREEN),
                   width=0.62, alpha=0.8)
            ax.plot(x, ind["dif"], color="#ffd54f", lw=0.9, label="DIF")
            ax.plot(x, ind["dea"], color="#4fc3f7", lw=0.9, label="DEA")
            ax.axhline(0, color="#37474f", lw=0.6)
            ax.set_ylabel("MACD", color=_DIM, fontsize=fs)
        elif key == "rsi":
            ax.plot(x, ind["rsi6"], color="#ffd54f", lw=1.0, label="RSI6")
            ax.axhline(70, color=_RED, lw=0.6, ls="--")
            ax.axhline(30, color=_GREEN, lw=0.6, ls="--")
            ax.fill_between(x, 30, 70, color="#4fc3f7", alpha=0.06)
            ax.set_ylim(0, 100)
            ax.set_ylabel("RSI6", color=_DIM, fontsize=fs)
        elif key == "kdj":
            ax.plot(x, ind["k"], color="#ffd54f", lw=0.9, label="K")
            ax.plot(x, ind["d"], color="#4fc3f7", lw=0.9, label="D")
            ax.plot(x, ind["j"], color="#ce93d8", lw=0.8, label="J")
            ax.axhline(80, color=_RED, lw=0.5, ls="--")
            ax.axhline(20, color=_GREEN, lw=0.5, ls="--")
            ax.set_ylabel("KDJ", color=_DIM, fontsize=fs)
        elif key == "bias":
            b = ind["bias6"].values
            ax.bar(x, b, color=np.where(b >= 0, _RED, _GREEN),
                   width=0.62, alpha=0.75)
            ax.axhline(8, color=_RED, lw=0.6, ls="--")
            ax.axhline(-6, color=_GREEN, lw=0.6, ls="--")
            ax.axhline(0, color="#37474f", lw=0.5)
            ax.set_ylabel("BIAS6", color=_DIM, fontsize=fs)
        elif key == "volratio":
            r = np.nan_to_num(ind["volratio"].values)
            ax.bar(x, r, color=np.where(r >= 1.5, "#ffb74d", "#546e7a"),
                   width=0.62, alpha=0.85)
            ax.axhline(1.5, color="#ffd54f", lw=0.7, ls="--")
            ax.axhline(1.0, color="#37474f", lw=0.5)
            ax.set_ylabel("量比", color=_DIM, fontsize=fs)
        elif key == "ztpanel":
            lb = ind["lianban"].values
            ax.bar(x, lb, color=np.where(lb > 0, _RED, "#37474f"),
                   width=0.62, alpha=0.85)
            for i, val in enumerate(lb):
                if val >= 2:
                    ax.text(i, val + 0.05, str(int(val)), color=_GOLD,
                            fontsize=fs - 2, ha="center")
            ax.set_ylabel("连板", color=_DIM, fontsize=fs)
        elif key == "atr":
            ax.plot(x, ind["atr14"], color="#4dd0e1", lw=1.0, label="ATR14")
            ax.fill_between(x, 0, np.nan_to_num(ind["atr14"].values),
                            color="#4dd0e1", alpha=0.12)
            ax.set_ylabel("ATR14", color=_DIM, fontsize=fs)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="upper left", fontsize=max(7, self.size - 8),
                      facecolor="#0b1220", edgecolor="#263238",
                      labelcolor=_FG, ncol=3, framealpha=0.7)

    def _badge(self, ax, mode):
        ax.text(0.995, 0.985,
                f"{mode['name']} · {mode.get('tag', '')}\n"
                f"{mode.get('badge', '')}",
                transform=ax.transAxes, ha="right", va="top",
                color=_GOLD, fontsize=max(8, self.size - 6), linespacing=1.5,
                zorder=9,
                bbox=dict(boxstyle="round,pad=0.45", fc="#0b1220",
                          ec=_GOLD, alpha=0.88))

    @staticmethod
    def _mask_line(ax, x, y, mask, color, lw):
        n = len(y)
        i = 0
        while i < n:
            if mask[i] and not np.isnan(y[i]):
                j = i + 1
                while j < n and mask[j] and not np.isnan(y[j]):
                    j += 1
                if j - i > 1:
                    ax.plot(x[i:j], y[i:j], color=color, lw=lw,
                            solid_capstyle="round")
                i = j
            else:
                i += 1


_HELP_THEMES = {
    "暗夜": ("#0f1620", "#e6edf3", "#ffd54f", "#4fc3f7"),
    "深蓝": ("#0b1220", "#cfe3ff", "#ffd54f", "#4fc3f7"),
    "米色": ("#f7f3e8", "#263238", "#8a5a00", "#1565c0"),
}


_SKILL_FILES = {
    "dragon": "~/.qclaw/skills/dragon-lead/SKILL.md",
    "seats": "~/.qclaw/skills/dragon-tiger-analysis/references/seat_reference.md",
    "zhang": "~/.qclaw/skills/zhang-sufen/SKILL.md",
    "sentiment": "~/.qclaw/skills/sentiment-cycle/SKILL.md",
}
_SKILL_CACHE = {}


def _read_skill(key):
    if key in _SKILL_CACHE:
        return _SKILL_CACHE[key]
    lines = []
    try:
        import os
        path = os.path.expanduser(_SKILL_FILES.get(key, ""))
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:
        lines = []
    _SKILL_CACHE[key] = lines
    return lines


def _md_tree(raw_lines, title):
    """把 Skill 的 Markdown 解析成思维导图树（标题/表格/要点）。"""
    root = {"t": title, "ch": []}
    stack = [(0, root)]
    i, n = 0, len(raw_lines)
    while i < n:
        s = raw_lines[i].strip()
        i += 1
        if not s or s.startswith("---") or s.startswith(
                ("name:", "description:", "metadata:")):
            continue
        if s.startswith("#"):
            lvl = len(s) - len(s.lstrip("#"))
            txt = s[lvl:].strip()
            if lvl <= 1:
                continue
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            node = {"t": txt, "ch": []}
            stack[-1][1]["ch"].append(node)
            stack.append((lvl, node))
            continue
        if s.startswith("|"):
            cells = [c.strip().replace("**", "")
                     for c in s.strip("|").split("|")]
            if set(s.replace("|", "").replace(" ", "")) <= set("-:"):
                continue
            nxt = raw_lines[i].strip() if i < n else ""
            if nxt.startswith("|") and set(
                    nxt.replace("|", "").replace(" ", "")) <= set("-:"):
                continue
            head = cells[0] if cells else ""
            if not head:
                continue
            node = {"t": head, "ch": []}
            rest = "；".join(cells[1:]).replace("·", "；")
            for part in rest.split("；"):
                part = part.strip()
                if part:
                    node["ch"].append({"t": part, "ch": []})
            stack[-1][1]["ch"].append(node)
            continue
        if s.startswith(("- ", "* ")):
            txt = s[2:].replace("**", "").strip()
            if txt:
                stack[-1][1]["ch"].append({"t": txt, "ch": []})
            continue
        txt = s.replace("**", "")
        if len(txt) <= 80:
            stack[-1][1]["ch"].append({"t": txt, "ch": []})
    return root


def _skills_for(mode):
    n = mode["name"]
    out = []
    if n in ("张素芬", "机构席位", "北向资金", "呼家楼", "涅槃重升"):
        out.append(("牛散·张素芬体系", "zhang"))
    if n in ("炒股养家", "北京炒家", "著名刺客", "佛山无影脚",
             "拉萨天团(量化)", "温州帮", "成都系", "苏州帮"):
        out.append(("情绪周期", "sentiment"))
    out.append(("龙头技能 v2", "dragon"))
    out.append(("游资席位参考", "seats"))
    return out


def _build_skill_tree(mode):
    ov = "、".join(_OV_NAMES.get(k, k)
                  for k in (mode.get("overlays") or ()))
    sub = "、".join(_SUB_NAMES.get(k, k)
                   for k in (mode.get("subs") or ()))
    root = {"t": f"{mode['name']} · {mode.get('tag', '')}", "ch": []}
    own = {"t": "本模式精髓", "ch": []}
    for label, key in (("🎯 核心", "core"), ("🟢 入场", "entry"),
                       ("🔴 离场", "exit"), ("🛡 风控", "risk")):
        own["ch"].append({"t": label,
                          "ch": [{"t": str(mode.get(key, "")), "ch": []}]})
    own["ch"].append({"t": "📈 主图", "ch": [{"t": ov, "ch": []}]})
    own["ch"].append({"t": "📊 副图", "ch": [{"t": sub, "ch": []}]})
    own["ch"].append({"t": "🧮 公式",
                      "ch": [{"t": str(mode.get("formula", "")), "ch": []}]})
    root["ch"].append(own)
    for title, key in _skills_for(mode):
        lines = _read_skill(key)
        if lines:
            root["ch"].append(_md_tree(lines, title))
    return root


def _tree_compress(root, limit=6):
    """小窗预览：本模式逐条展开，技能按一级分支聚合要点。"""
    out = {"t": root["t"], "ch": []}
    for b in root.get("ch") or ():
        kids = b.get("ch") or []
        if b["t"] == "本模式精髓":
            for c in kids:
                sub = [g["t"] for g in (c.get("ch") or ())]
                txt = c["t"] + ("：" + " · ".join(sub[:2]) if sub else "")
                out["ch"].append({"t": txt, "ch": []})
            continue
        titles = [c["t"] for c in kids]
        txt = b["t"]
        if titles:
            extra = " · ".join(titles[:limit])
            if len(titles) > limit:
                extra += " …"
            txt = f"{txt}\n{extra}"
        out["ch"].append({"t": txt, "ch": []})
    return out


def _tree_layout(root, fs, col_w, vgap):
    font = tkfont.Font(family="PingFang SC", size=fs)
    cursor = [0]

    def visit(n, depth, col):
        n["_d"] = depth
        n["_col"] = col
        n["_lines"] = _wrap_px(n["t"], font, max(40, col_w - 16))
        n["_h"] = 8 + len(n["_lines"]) * (fs + 4) + 4
        if not n["ch"]:
            n["_y"] = cursor[0]
            cursor[0] += n["_h"] + vgap
        else:
            for i, c in enumerate(n["ch"]):
                visit(c, depth + 1, col if depth > 0 else i)
            top = n["ch"][0]["_y"]
            bottom = n["ch"][-1]["_y"] + n["ch"][-1]["_h"]
            n["_y"] = max(top, (top + bottom) / 2 - n["_h"] / 2)

    visit(root, 0, 0)
    return cursor[0]


def _tree_depth(n, d=0):
    return max([d] + [_tree_depth(c, d + 1) for c in n.get("ch") or ()])


def _wrap_px(text, font, max_px):
    out, cur = [], ""
    for ch in str(text):
        if ch == "\n":
            out.append(cur)
            cur = ""
            continue
        if font.measure(cur + ch) > max_px and cur:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out or [""]


def _round_rect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
           x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def draw_mindmap(cv, mode, full=False, base=10):
    cv.delete("all")
    W, H = cv.winfo_width(), cv.winfo_height()
    if W < 80 or H < 60:
        return
    root = _build_skill_tree(mode)
    if full:
        fs = max(8, min(15, base))
        col_w = max(190, min(280, int(W / 4.2)))
        _mind_tree_draw(cv, root, W, H, fs, col_w, 40, 10, 16)
    else:
        fs = max(8, min(12, base))
        _draw_compact(cv, _tree_compress(root), W, H, fs)


def _draw_compact(cv, root, W, H, fs):
    """小窗预览：根节点 + 分支要点卡片，超出部分双击查看。"""
    items = root.get("ch") or []
    font = tkfont.Font(family="PingFang SC", size=fs)
    node_x1 = max(86, min(122, int(W * 0.30)))
    node_w = max(80, W - 10 - node_x1)
    pad = 4
    hs = []
    for it in items:
        lines = _wrap_px(it["t"], font, node_w - 16)
        it["_lines"] = lines
        hs.append(10 + len(lines) * (fs + 3) + 4)
    total = sum(hs) + pad * max(0, len(items) - 1)
    y = 6 + max(0, (H - 12 - total) / 2)
    cy = y + total / 2
    rx2 = 6 + node_x1 - 12
    _round_rect(cv, 6, cy - 28, rx2, cy + 28, 10, fill="#132033",
                outline=_GOLD, width=1.5)
    cv.create_text((6 + rx2) / 2, cy, text=root["t"], fill=_GOLD,
                   width=max(40, node_x1 - 34), justify="center",
                   font=("PingFang SC", fs, "bold"))
    for it, h in zip(items, hs):
        ny2 = y + h
        mid = (y + ny2) / 2
        cv.create_line(rx2, cy, (rx2 + node_x1) / 2, cy, node_x1, mid,
                       fill=_CYAN, width=1.3, smooth=True)
        _round_rect(cv, node_x1, y, node_x1 + node_w, ny2, 7,
                    fill="#0b1220", outline=_CYAN, width=1.1)
        cv.create_text(node_x1 + 8, y + 5, text="\n".join(it["_lines"]),
                       anchor="nw", fill="#d5dde5",
                       font=("PingFang SC", fs))
        y = ny2 + pad


def _mind_tree_draw(cv, root, W, H, fs, col_w, gap_x, vgap, margin):
    total_h = _tree_layout(root, fs, col_w, vgap)
    depth = _tree_depth(root)
    total_w = margin * 2 + (depth + 1) * col_w + depth * gap_x
    cv.configure(scrollregion=(0, 0, max(total_w, W),
                               max(total_h + margin * 2, H)))
    palette = ["#4fc3f7", "#ffd54f", "#66bb6a", "#ef5350",
               "#ba68c8", "#4dd0e1", "#ffb74d", "#90a4ae"]

    def draw(n):
        x = margin + n["_d"] * (col_w + gap_x)
        y = margin + n["_y"]
        col = palette[n.get("_col", 0) % len(palette)]
        for c in n.get("ch") or ():
            cx = margin + c["_d"] * (col_w + gap_x)
            cy = margin + c["_y"] + c["_h"] / 2
            px, py = x + col_w, y + n["_h"] / 2
            mx = (px + cx) / 2
            cv.create_line(px, py, mx, py, mx, cy, cx, cy,
                           fill=col, width=1.2, smooth=True)
            draw(c)
        _round_rect(cv, x, y, x + col_w, y + n["_h"], 6,
                    fill="#132033" if n["_d"] == 0 else "#0b1220",
                    outline=col, width=1.4 if n["_d"] <= 1 else 1.0)
        cv.create_text(x + 8, y + 5, text="\n".join(n["_lines"]),
                       anchor="nw",
                       fill=_GOLD if n["_d"] == 0 else "#d5dde5",
                       font=("PingFang SC", fs,
                             "bold" if n["_d"] <= 1 else "normal"))

    draw(root)
    cv.create_text(W - 6, H - 6, text="滚轮/滚动条查看完整导图",
                   anchor="se", fill="#8b949e",
                   font=("PingFang SC", 9))


def show_mindmap_dialog(parent, mode_idx=0, size=15, host=None):
    """🧠 思维导图弹窗：完整分支 + 🤖 AI 解读 + 字号调节。"""
    win = tk.Toplevel(parent)
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1360x860")
    try:
        win.update_idletasks()
        if win.winfo_width() < 900 or win.winfo_height() < 600:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
    except Exception:
        pass
    win.configure(bg="#0b1220")

    state = {"size": max(10, min(30, int(size))),
             "idx": max(0, min(len(MODES) - 1, mode_idx))}
    bar = tk.Frame(win, bg="#132033")
    bar.pack(fill=tk.X)
    title = tk.Label(bar, text="", bg="#132033", fg=_GOLD,
                     font=("", 16, "bold"))
    title.pack(side=tk.LEFT, padx=10, pady=8)
    tk.Label(bar, text="双击右侧手册下方的导图可再次打开", bg="#132033",
             fg=_DIM, font=("", 10)).pack(side=tk.LEFT, padx=6)

    body = tk.Frame(win, bg="#0b1220")
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    cv_wrap = tk.Frame(body, bg="#0b1220")
    cv_wrap.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    cv = tk.Canvas(cv_wrap, bg="#0b1220", highlightthickness=0)
    xsb = ttk.Scrollbar(cv_wrap, orient="horizontal", command=cv.xview)
    ysb = ttk.Scrollbar(cv_wrap, orient="vertical", command=cv.yview)
    cv.configure(xscrollcommand=xsb.set, yscrollcommand=ysb.set)
    xsb.pack(side=tk.BOTTOM, fill=tk.X)
    ysb.pack(side=tk.RIGHT, fill=tk.Y)
    cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _wheel(e):
        step = -1 if getattr(e, "delta", 0) > 0 else 1
        if getattr(e, "state", 0) & 0x1:
            cv.xview_scroll(step, "units")
        else:
            cv.yview_scroll(step, "units")

    cv.bind("<MouseWheel>", _wheel)

    ai_frame = tk.Frame(body, bg="#0f1620", width=430)
    ai_head = tk.Label(ai_frame, text="🤖 AI 解读", bg="#132033",
                       fg=_GOLD, font=("", 14, "bold"), anchor="w")
    ai_head.pack(fill=tk.X)
    ai_box = tk.Frame(ai_frame, bg="#0f1620")
    ai_box.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    ai_txt = tk.Text(ai_box, bg="#0b1220", fg=_FG, bd=0,
                     highlightthickness=0, wrap=tk.WORD,
                     font=("PingFang SC", 12), padx=8, pady=6)
    aisb = ttk.Scrollbar(ai_box, orient="vertical", command=ai_txt.yview)
    ai_txt.configure(yscrollcommand=aisb.set)
    ai_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    aisb.pack(side=tk.RIGHT, fill=tk.Y)

    def redraw(_e=None):
        draw_mindmap(cv, MODES[state["idx"]], full=True,
                     base=max(10, state["size"] - 3))

    def bump(d):
        state["size"] = max(10, min(30, state["size"] + d))
        size_lbl.config(text=str(state["size"]))
        ai_txt.config(font=("PingFang SC", max(9, state["size"] - 3)))
        redraw()

    def apply_title():
        m = MODES[state["idx"]]
        title.config(text=f"🧠 {m['name']} · {m.get('tag', '')} 思维导图")
        win.title(f"🧠 {m['name']} 模式思维导图 — DEEPSEA")

    def build_prompt():
        m = MODES[state["idx"]]
        ov = "、".join(_OV_NAMES.get(k, k)
                      for k in (m.get("overlays") or ()))
        sub = "、".join(_SUB_NAMES.get(k, k)
                       for k in (m.get("subs") or ()))
        lines = [
            f"游资模式：{m['name']}（{m.get('tag', '')}）",
            f"核心：{m['core']}", f"入场：{m['entry']}",
            f"离场：{m['exit']}", f"风控：{m['risk']}",
            f"主图叠加：{ov}", f"副图指标：{sub}",
            f"公式与判定：{m.get('formula', '')}",
        ]
        if host is not None and getattr(host, "ind", None) is not None:
            try:
                ind = host.ind
                last = len(ind["c"]) - 1
                b, s = _signals(m, ind)
                sig = []
                for i in range(last, -1, -1):
                    if b.iloc[i]:
                        sig.append(f"买 {ind['date'].iloc[i]}")
                    if s.iloc[i]:
                        sig.append(f"卖 {ind['date'].iloc[i]}")
                    if len(sig) >= 5:
                        break
                lines.insert(0, f"当前标的：{host.name}（{host.code}）"
                                f" 最新收盘 {float(ind['c'].iloc[last]):.2f}，"
                                f"日期 {ind['date'].iloc[last]}")
                lines.append("最近信号：" + ("、".join(sig) or "近期无信号"))
            except Exception:
                pass
        return "\n".join(lines) + (
            "\n\n请用中文输出：\n"
            "1. 用一句话概括这个模式的赚钱逻辑；\n"
            "2. 该模式在什么市场环境下最有效、什么环境下应回避；\n"
            "3. 结合当前标的，指出图上买卖点是否成立、风险在哪里；\n"
            "4. 给出可执行的操作建议（入场、止损、止盈、仓位）；\n"
            "5. 用思维导图式的短句列出要点。\n"
            "数据缺失写“需核实”，不要编造。")

    def show_ai(text):
        if not win.winfo_exists():
            return
        ai_txt.config(state="normal")
        ai_txt.delete("1.0", "end")
        ai_txt.insert("end", text or "（AI 无有效返回）")
        ai_txt.config(state="disabled")

    ai_q = queue.Queue()

    def poll_ai():
        try:
            while True:
                show_ai(ai_q.get_nowait())
        except queue.Empty:
            pass
        try:
            if win.winfo_exists():
                win.after(200, poll_ai)
        except Exception:
            pass

    def ai_run():
        if not ai_frame.winfo_ismapped():
            ai_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
            win.after(60, redraw)
        ai_txt.config(state="normal")
        ai_txt.delete("1.0", "end")
        ai_txt.insert("end", "⏳ AI 解读中，请稍候…\n")
        ai_txt.config(state="disabled")
        prompt = build_prompt()

        def worker():
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                res = _call_ai_safe_vv(prompt,
                                       system="你是A股游资交易研究员，"
                                              "擅长把交易模式拆解成可执行规则。")
            except Exception as e:
                res = f"❌ AI 调用失败：{e}"
            ai_q.put(res)

        threading.Thread(target=worker, daemon=True).start()

    win.after(200, poll_ai)

    tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 11), command=win.destroy).pack(side=tk.RIGHT, padx=4)
    tk.Button(bar, text="🤖 AI 解读", bg="#EF6C00", fg="white",
              relief=tk.FLAT, font=("", 12, "bold"),
              command=ai_run).pack(side=tk.RIGHT, padx=6)
    tk.Button(bar, text="A+", width=3, bg="#37474F", fg="white",
              relief=tk.FLAT, command=lambda: bump(1)).pack(
        side=tk.RIGHT, padx=2)
    size_lbl = tk.Label(bar, text=str(state["size"]), bg="#132033",
                        fg=_GOLD, font=("", 12, "bold"), width=3)
    size_lbl.pack(side=tk.RIGHT)
    tk.Button(bar, text="A-", width=3, bg="#37474F", fg="white",
              relief=tk.FLAT, command=lambda: bump(-1)).pack(
        side=tk.RIGHT, padx=2)

    cv.bind("<Configure>", redraw)
    apply_title()
    win.after(120, redraw)
    return win


def show_hotmoney_help(parent, mode_idx=0, size=15, on_switch=None):
    """❓ 游资模式说明：左侧切换模式，右侧展示精髓/指标/公式，支持字调与配色。"""
    win = tk.Toplevel(parent)
    win.title("❓ 游资模式说明 — DEEPSEA")
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1280x860")

    state = {"size": max(10, min(30, int(size))),
             "theme": "暗夜",
             "idx": max(0, min(len(MODES) - 1, mode_idx))}

    bar = tk.Frame(win)
    bar.pack(fill=tk.X, padx=10, pady=8)
    title = tk.Label(bar, text="❓ 游资模式说明",
                     font=("", 16, "bold"))
    title.pack(side=tk.LEFT, padx=(0, 10))
    info = tk.Label(bar, text=f"共 {len(MODES)} 种模式 · 点左侧切换并同步主窗口",
                    font=("", 11))
    info.pack(side=tk.LEFT, padx=6)

    body = tk.Frame(win)
    body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

    lst = tk.Listbox(body, width=20, bd=0, highlightthickness=0,
                     font=("PingFang SC", state["size"]),
                     exportselection=False)
    lst.pack(side=tk.LEFT, fill=tk.Y)
    for m in MODES:
        lst.insert("end", m["name"])

    txt = tk.Text(body, wrap=tk.WORD, bd=0, highlightthickness=0,
                  font=("PingFang SC", state["size"]), padx=14, pady=12,
                  spacing1=2, spacing3=4)
    vs = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=vs.set)
    txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0))
    vs.pack(side=tk.RIGHT, fill=tk.Y)

    size_lbl = tk.Label(bar, text=str(state["size"]), width=3,
                        font=("", 12, "bold"))

    def render(idx, sync=False):
        state["idx"] = idx
        lst.selection_clear(0, "end")
        lst.selection_set(idx)
        lst.see(idx)
        m = MODES[idx]
        txt.config(state="normal")
        txt.delete("1.0", "end")
        txt.insert("end", f"【{m['name']}】 {m.get('tag', '')}\n\n", "h")
        for label, key in (("核心", "core"), ("入场", "entry"),
                           ("离场", "exit"), ("风控", "risk")):
            txt.insert("end", f"{label}：", "k")
            txt.insert("end", m.get(key, "") + "\n\n", "d")
        txt.insert("end", "指标组合（随模式自动切换）\n", "h")
        ov = "、".join(_OV_NAMES.get(k, k)
                      for k in (m.get("overlays") or ()))
        sub = "、".join(_SUB_NAMES.get(k, k)
                       for k in (m.get("subs") or ()))
        txt.insert("end", f"主图叠加：{ov}\n", "k")
        txt.insert("end", f"副图指标：{sub}\n", "k")
        badge = (m.get("badge") or "").replace("\n", " / ")
        txt.insert("end", f"图上标注：{badge}\n\n", "d")
        txt.insert("end", "公式与判定\n", "h")
        txt.insert("end", m.get("formula", "") + "\n\n", "d")
        txt.insert("end",
                   "⚠ 模式总结来自公开游资风格与本地 Skill 整理，"
                   "仅作学习参考，不构成投资建议。", "warn")
        txt.config(state="disabled")
        txt.see("1.0")
        if sync and on_switch is not None:
            try:
                on_switch(idx)
            except Exception as e:
                print(f"[游资K] 同步模式失败: {e}", flush=True)

    def apply_theme():
        bg, fg, gold, key = _HELP_THEMES[state["theme"]]
        win.configure(bg=bg)
        for w in (bar, body, theme_lbl):
            w.configure(bg=bg)
        title.configure(bg=bg, fg=gold)
        info.configure(bg=bg, fg=fg)
        size_lbl.configure(bg=bg, fg=gold)
        lst.configure(bg=bg, fg=fg, selectbackground="#1f6feb",
                      selectforeground="white")
        txt.configure(bg=bg, fg=fg, insertbackground=fg)
        txt.tag_configure("h", foreground=gold,
                          font=("PingFang SC", state["size"] + 2, "bold"))
        txt.tag_configure("k", foreground=key,
                          font=("PingFang SC", state["size"], "bold"))
        txt.tag_configure("d", foreground=fg)
        txt.tag_configure("warn",
                          foreground=("#c62828" if state["theme"] == "米色"
                                      else "#ef5350"))
        render(state["idx"])

    def bump(d):
        state["size"] = max(10, min(30, state["size"] + d))
        lst.config(font=("PingFang SC", state["size"]))
        txt.config(font=("PingFang SC", state["size"]))
        size_lbl.config(text=str(state["size"]))
        apply_theme()

    def set_theme(name):
        state["theme"] = name
        apply_theme()

    def on_pick(_e=None):
        sel = lst.curselection()
        if sel:
            render(sel[0], sync=True)

    lst.bind("<<ListboxSelect>>", on_pick)

    tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 11), command=win.destroy).pack(side=tk.RIGHT, padx=4)
    tk.Button(bar, text="A+", width=3, bg="#37474F", fg="white",
              relief=tk.FLAT, command=lambda: bump(1)).pack(
        side=tk.RIGHT, padx=2)
    size_lbl.pack(side=tk.RIGHT)
    tk.Button(bar, text="A-", width=3, bg="#37474F", fg="white",
              relief=tk.FLAT, command=lambda: bump(-1)).pack(
        side=tk.RIGHT, padx=2)
    for name in ("米色", "深蓝", "暗夜"):
        tk.Button(bar, text=name, bg="#37474F", fg="white", relief=tk.FLAT,
                  font=("", 11),
                  command=lambda n=name: set_theme(n)).pack(
            side=tk.RIGHT, padx=2)
    tk.Label(bar, text="配色", font=("", 11)).pack(side=tk.RIGHT, padx=(10, 2))
    theme_lbl = bar.winfo_children()[-1]

    apply_theme()


def show_hotmoney_dialog(root, app=None):
    return HotMoneyDialog(root, app=app)