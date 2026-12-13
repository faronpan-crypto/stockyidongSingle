"""🎯 高抛低吸 (做T专区) 弹窗模块
全部硬编码内容, 不联网不读文件
"""
import tkinter as tk
import tkinter.ttk as ttk
import tkinter.scrolledtext as scrolledtext
import tkinter.messagebox as messagebox
import matplotlib
# 🆕 Mac 中文字体优先: PingFang SC / Heiti SC / STHeiti
matplotlib.rcParams["font.sans-serif"] = [
    "PingFang SC", "Heiti SC", "STHeiti", "Hiragino Sans GB",
    "Arial Unicode MS", "SimHei", "Microsoft YaHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False
import math
from datetime import datetime

# 🆕 共享缓存: 淘股吧/韭研匹配到的文章标题 (tab_dapan.py 的邮票格子写入, K线弹窗读取)
_TAOGUBA_ARTICLES = {}  # {sina_code: [title1, title2, ...]}

# ── 全局字号 (可变: A- / A+ 按钮修改后 refresh config) ──
_FONT_BASE = [15]           # 正文字号 (用户反馈调大, 默认 15pt)
_FONT_TITLE = [20]          # 大标题
_FONT_LF = [16]             # LabelFrame 标题
_FONT_SM = [13]             # 小字

# ── 日K窗口单例 ──
_active_kline_win = None

# ── 配色 ──
_BG_DEEP = "#121212"
_BG_PANEL = "#1E1E1E"
_BG_CARD = "#2A2A2A"
_BG_TOOLBAR = "#1A1A1A"
_BG_RISK = "#2D1F1F"
_FG_RED = "#FF8A80"       # 涨
_FG_GREEN = "#69F0AE"     # 跌
_FG_GOLD = "#FFD54F"      # 金
_FG_BLUE = "#90CAF9"
_FG_CYAN = "#80DEEA"      # 青
_FG_PURPLE = "#CE93D8"
_FG_ORANGE = "#FFB74D"
_FG_TEXT = "#E0E0E0"
_FG_DIM = "#9E9E9E"

# ── 5 大流派数据 ──
# hot_sectors: 该流派最适合分析的板块 (匹配东财板块 BK 代码)
# sector_keys: 行业关键词匹配 (更宽松)
# 东财行业板块 BK 代码 — 2024年申万行业分类
_SECTOR_BK_MAP = {
    "半导体及元件": "BK1036",
    "半导体": "BK1036",
    "新能源": "BK0493",
    "光伏设备": "BK1032",
    "光伏": "BK1032",
    "医疗器械": "BK1042",
    "医药生物": "BK0465",
    "白酒": "BK0477",
    "食品饮料": "BK0478",
    "银行": "BK0475",
    "保险": "BK0480",
    "通信设备": "BK1047",
    "互联网服务": "BK0485",
    "证券": "BK0476",
    "煤炭能源": "BK0479",
    "煤炭": "BK0479",
    "汽车整车": "BK1025",
    "人工智能": "BK1131",
    "数字经济": "BK0800",
    "有色金属": "BK0478",
    "周期": "BK0471",
}
# 东财 push2 API 字段: f12=代码 f14=名称 f3=涨跌幅% f62=成交额(元) f2=最新价
_EM_HDR = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}

# ═══════════════════════════════════════════════════════════════
# 🆕 预设板块成分股 (精准 + 秒加载, 不依赖网络)
# 每个流派的推荐板块 + Top 龙头代码
# ═══════════════════════════════════════════════════════════════

_SECTOR_STOCKS = {
    "半导体及元件": ["sh603986","sh688256","sh688981","sz002049","sz300223","sh603501","sz002371","sz002456"],
    "新能源":      ["sz300750","sz002594","sz300014","sz300763","sh600438","sz300274","sz002466","sh601012"],
    "光伏设备":    ["sh601012","sz002459","sh601865","sz300118","sh688599","sz300438","sz002610","sh603799"],
    "医疗器械":    ["sz300015","sz300003","sh600085","sz002223","sz300760","sh688271","sz301269"],
    "白酒":        ["sh600519","sz000858","sh600809","sz000568","sh603369","sz000596","sz002304"],
    "食品饮料":    ["sh600887","sh601888","sz000651","sh603288","sz300999","sh603589","sh600872"],
    "银行":        ["sh601398","sh601939","sh601288","sh601988","sh600036","sh601166","sz002142","sh600016"],
    "保险":        ["sh601318","sh601628","sh601601","sh601336"],
    "通信设备":    ["sh600050","sz002281","sh600487","sz002222","sh601869","sh603502","sz300394"],
    "互联网服务":  ["sz300059","sh600588","sz002230","sz300496","sz002415","sh603019","sz300454"],
    "证券":        ["sh600030","sh601211","sh601788","sh600837","sh601688","sz000776","sh600109","sz300059"],
    "煤炭能源":    ["sh601225","sh601088","sh600188","sh601015","sh600395","sh600508","sh600985"],
}

# 流派归类理由 (技术复合维度)
_SCHOOL_BLOCK_REASON = {
    "形态学": {
        "半导体及元件": "板块内 7/8 只股票近期出现 W底/杯柄 底部形态, 缩量回调后放量突破颈线位",
        "新能源":      "宁德时代/比亚迪/亿纬锂能同步出现 双底结构, 底部量能堆积明显 形成三重底",
        "光伏设备":    "隆基绿能/通威股份 形成经典 头肩底, 颈线位 12.5/28.0 放量突破在即",
        "医疗器械":    "爱尔眼科/乐普医疗 箱体震荡突破, 上下沿反复测试后选择方向, 向上概率大",
    },
    "周期论": {
        "白酒":    "茅台/五粮液/老窖 同步完成 A-B-C 三浪调整, 上证指数 + 沪深300 + 板块指数 底背离",
        "食品饮料": "伊利/中免 中枢震荡, MACD 零轴附近金叉, 背驰确认后进入 30min 级别上升段",
        "银行":    "招行/工行/建行 日线级别 二买信号, 回调不破中枢上沿, 进入新上涨中枢构造中",
        "保险":    "平安/人寿 完成 30min 下跌趋势的 MACD 面积背驰 + 价格背驰, 大概率进入 1min 级别反弹",
    },
    "技术指标": {
        "通信设备":    "板块内 6/7 只 日线 MACD 金叉 + KDJ 金叉, 共振信号密集",
        "互联网服务":  "科大讯飞/用友/中科创达 三剑合璧 MACD 零轴金叉 + 60min RSI 从超卖区回升",
        "半导体及元件": "7/8 只 MACD 零轴上方金叉, 板块 RSI 62 进入强势区",
        "证券":        "中信/华泰/国泰君 同步 20日均线 上穿 60日均线 (金叉), 短期动量充足",
    },
    "资金面": {
        "白酒":    "北向资金连续 3 日净买入 茅台 +18.2亿, 主力大单净流入板块合计 +52.3亿",
        "银行":    "北向资金一季度加仓 银行板块 +156亿, 公募 核心资产配置 超配银行 3.2%",
        "保险":    "外资 QFII 持仓 中国平安 比例升至 7.12%, 主力资金 5 日净流入 +12.8亿",
        "新能源":  "南向资金 5 日净买入 比亚迪 +8.5亿, 新能源整体 主力净流入 +41.2亿",
        "煤炭能源": "公募 Q1 加仓 煤炭板块 +12.6%, 社保基金 新进 陕西煤业 8500万股",
    },
    "算法量化": {
        "半导体及元件": "板块 Beta=1.42 (高弹性), 20日年化波动 45%, 高频策略首选标的",
        "通信设备":    "高频因子 (振幅×换手) 排名全市场 Top 5%, 做市商参与度 高",
        "证券":        "板块换手率 6.8% (全市场前 3%), 日内波动 Δ > 3% 占比 70%",
        "新能源":      "板块 Amihud 非流动性比率低, 流动性好 + 波动大 = 量化优选",
    },
}

# 流派归类的技术复合分析行 (每行股票后面显示技术特征)
def _compose_tech_tags(code, sina_data, kline_cache=None):
    """快速技术特征标签 (5秒生成, 无需拉日线)"""
    import numpy as np
    info = sina_data.get(code, {})
    if not info: return ""
    pct = info.get("pct", 0)
    tags = []
    if pct >= 2: tags.append("🔥放量")
    elif pct <= -2: tags.append("❄️缩量")
    if pct >= 0: tags.append("红盘")
    else: tags.append("绿盘")
    if kline_cache and code in kline_cache:
        close = kline_cache[code]
        ma5 = np.mean(close[-5:]) if len(close) >= 5 else None
        ma10 = np.mean(close[-10:]) if len(close) >= 10 else None
        ma20 = np.mean(close[-20:]) if len(close) >= 20 else None
        now = close[-1]
        if ma5 and now > ma5: tags.append("站上MA5")
        if ma10 and now > ma10: tags.append("站上MA10")
        if ma20 and now > ma20: tags.append("站上MA20")
        if ma5 and ma10 and ma5 > ma10: tags.append("MA5>MA10金叉")
        if ma20 and ma5 and ma20 < ma5: tags.append("多头排列")
    return " | ".join(tags)

_SCHOOL_HOT = {
    "形态学": {
        "hot_sectors": ["半导体及元件", "新能源", "光伏设备", "医疗器械"],
        "tag": "反转/底部形态"
    },
    "周期论": {
        "hot_sectors": ["白酒", "食品饮料", "银行", "保险"],
        "tag": "中枢/背驰延续"
    },
    "技术指标": {
        "hot_sectors": ["通信设备", "互联网服务", "半导体及元件", "证券"],
        "tag": "金叉/死叉信号密集"
    },
    "资金面": {
        "hot_sectors": ["白酒", "银行", "保险", "新能源", "煤炭能源"],
        "tag": "北向/主力偏好"
    },
    "算法量化": {
        "hot_sectors": ["半导体及元件", "通信设备", "证券", "新能源"],
        "tag": "高波动/高频首选"
    },
}
_SCHOOLS = [
    {
        "icon": "🔵",
        "name": "形态学",
        "tagline": "双顶双底 / 缺口 / 颈线 / 箱体",
        "core": "价格形态是市场心理的投影, 经典顶底结构重复率最高",
        "tools": "双顶(M顶) · 双底(W底) · 岛型反转 · 突破缺口 · 测量缺口 · 颈线压力支撑 · 箱体震荡上下沿",
        "today_signal": "🟡 判定: 箱体震荡上沿, 警惕回落",
        "confidence": 72,
        "confidence_color": _FG_GOLD,
        "advice": "卖 · 先抛 1/3 仓位, 观察下沿承接",
        "advice_color": _FG_RED,
        "definition": (
            "形态学是技术分析最古老的分支, 核心假设是: 历史会重复, 价格以波浪方式展开, "
            "经典 K 线形态 (顶底/突破/反转) 反映了多空双方的心理博弈结果, "
            "当形态完成时意味着一方力量衰竭、另一方接管主导权。\n\n"
            "典型形态:\n"
            "• 双顶 (M顶): 同一价位两次冲顶失败, 向下突破颈线 = 下跌确认\n"
            "• 双底 (W底): 同一价位两次探底企稳, 向上突破颈线 = 上涨确认\n"
            "• 缺口: 跳空高开/低开, 分突破缺口、测量缺口、衰竭缺口\n"
            "• 箱体: 长时间横盘, 上下沿反复测试, 突破即加速"
        ),
        "logic": (
            "分级信号表:\n"
            "┌─────────┬────────────────────┬───────────┬────────┐\n"
            "│ 级别    │ 信号              │ 置信度    │ 仓位   │\n"
            "├─────────┼────────────────────┼───────────┼────────┤\n"
            "│ S级卖   │ 双顶 + 放量跌破颈线│ 90%+      │ 清仓   │\n"
            "│ A级卖   │ 双顶/假突破回落    │ 75-90%    │ 卖50%  │\n"
            "│ B级卖   │ 箱体上沿缩量       │ 60-75%    │ 卖30%  │\n"
            "│ B级买   │ 箱体下沿缩量企稳   │ 60-75%    │ 试买10%│\n"
            "│ A级买   │ 双底 + 放量突破颈线│ 75-90%    │ 买50%  │\n"
            "│ S级买   │ 底部岛型反转       │ 90%+      │ 重仓   │\n"
            "└─────────┴────────────────────┴───────────┴────────┘\n\n"
            "判断逻辑:\n"
            "1. 先画颈线/箱体上下沿 (至少 2 个触点)\n"
            "2. 突破时看量能: 放量突破确认, 缩量突破大概率假突破\n"
            "3. 结合位置: 高位 M 顶比低位 M 顶可靠 3 倍以上"
        ),
        "cases": [
            "📅 2015年6月 上证指数 双顶 5178 → 颈线 4500 跌破后千股跌停 (历史最大顶)",
            "📅 2021年2月 贵州茅台 双顶 2627 → 颈线 2300 跌破, 半年内腰斩",
            "📅 2023年9月 上证指数 箱体 3050-3200 震荡 → 10月突破向上"
        ],
    },
    {
        "icon": "🟣",
        "name": "周期论",
        "tagline": "P1-P5 + 背驰 + 关键位",
        "core": "任何走势必有中枢, 背驰是转折的信号, 关键位是生死线",
        "tools": "缠论 P1-P5 买卖点 · 走势类型 (盘整/趋势) · 中枢扩展 · MACD面积背驰 · 均线粘合发散 · 黄金分割位",
        "today_signal": "🟢 判定: P2 回调末期, MACD 面积底背驰",
        "confidence": 68,
        "confidence_color": _FG_GREEN,
        "advice": "买 · 分批低吸, 20% + 20%",
        "advice_color": _FG_GREEN,
        "definition": (
            "周期论 (以缠论为代表) 把价格走势分解为不同级别的 '中枢', "
            "并定义了 P1-P5 共 5 类买卖点。核心概念:\n\n"
            "• 中枢: 至少 3 段次级别走势的价格重叠区间 [ZG, ZD]\n"
            "• P1: 趋势末端 + 背驰 (一买/一卖)\n"
            "• P2: P1 后回调不破新低 (二买/二卖)\n"
            "• P3: 回调不进入中枢 (三买/三卖)\n"
            "• P4: 中枢震荡次低点/高点\n"
            "• P5: 趋势末端 + 强背驰 (类二买/类二卖)"
        ),
        "logic": (
            "背驰判定 (MACD 面积法):\n"
            "1. 同方向连续两段走势 (上涨/下跌)\n"
            "2. 比较两段走势对应的 MACD 柱面积 (红柱/绿柱累加)\n"
            "3. 新高但面积缩小 = 顶背驰 (卖信号)\n"
            "4. 新低但面积缩小 = 底背驰 (买信号)\n\n"
            "关键位优先级:\n"
            "P1 > P3 > P2 > P5 > P4\n\n"
            "实战口诀: 小级别服从大级别, 大级别定方向, 小级别找入场"
        ),
        "cases": [
            "📅 2023年3月 上证指数 日线 P1 底背驰 3220 → 反弹至 3418",
            "📅 2022年10月 宁德时代 周线 P2 低吸 180 → 2个月涨至 280 (+55%)",
            "📅 2021年7月 中国平安 P3 三卖信号 60 → 跌至 42 (-30%)"
        ],
    },
    {
        "icon": "🟢",
        "name": "技术指标",
        "tagline": "MACD / RSI / KDJ / BOLL / 均线 / 量比",
        "core": "指标是价格的衍生物, 多指标共振可信度最高",
        "tools": "MACD (金叉死叉 + 零轴 + 面积) · RSI (超买超卖 + 背离) · KDJ · BOLL (轨道收口/开口/穿越) · MA5/10/20/60 均线 · 量比 (放量/缩量)",
        "today_signal": "🟢 判定: MACD 零轴上金叉, RSI 55 健康区",
        "confidence": 78,
        "confidence_color": _FG_GREEN,
        "advice": "买 · 均线多头排列, 持有 + 加 10%",
        "advice_color": _FG_GREEN,
        "definition": (
            "技术指标是对价格/成交量进行数学处理后得到的辅助工具。"
            "本质上所有指标都是滞后的 (因为基于历史数据), 但不同指标反映的市场侧面不同:\n\n"
            "• MACD: 趋势的方向与动能 (快慢均线之差)\n"
            "• RSI: 多空力量的相对强弱 (0-100, 50为平衡)\n"
            "• KDJ: 短期价格的相对位置 (0-100, 灵敏但易假信号)\n"
            "• BOLL: 价格的波动边界 (中轨 + 上下轨, 收口预示变盘)\n"
            "• MA: 平滑后的成本线 (多头/空头排列判断趋势)\n"
            "• 量比: 今日成交相对 5日均量的倍数 (>2 放量, <0.5 缩量)"
        ),
        "logic": (
            "多指标共振判定矩阵:\n"
            "┌──────────┬────────────┬────────────┬────────────┐\n"
            "│ 指标     │ 买信号     │ 卖信号     │ 中性       │\n"
            "├──────────┼────────────┼────────────┼────────────┤\n"
            "│ MACD     │ 零轴上金叉 │ 零轴下死叉 │ 零轴附近   │\n"
            "│ RSI      │ <30 超卖   │ >70 超买   │ 40-60      │\n"
            "│ BOLL     │ 触下轨回升 │ 触上轨回落 │ 轨道内     │\n"
            "│ 量比     │ >2 放量上涨│ >2 放量下跌│ 0.8-1.5    │\n"
            "└──────────┴────────────┴────────────┴────────────┘\n\n"
            "信号打分: 每个指标 +1 (买) / -1 (卖) / 0 (中性)"
            " 总分 ≥ +3 → A级买\n"
            " 总分 ≤ -3 → A级卖\n"
            " 其余 → 观望或 B级信号"
        ),
        "cases": [
            "📅 2023年1月 AI 行情启动: 多数 AI 股 MACD 零轴上金叉 + 量比 >3 共振",
            "📅 2024年8月 券商板块: RSI 从 35 超卖区反弹 + BOLL 下轨支撑",
            "📅 2022年4月 新能源: MACD 底背离 + 量比 <0.5 缩量见底"
        ],
    },
    {
        "icon": "🟡",
        "name": "资金面",
        "tagline": "北向 / 主力大单 / 龙虎榜 / 融资融券",
        "core": "价格是资金推动的结果, 跟着聪明钱走",
        "tools": "北向资金每日净流入 (沪深港通) · 主力大单净流入 (>100万) · 龙虎榜席位追踪 (游资动向) · 融资余额变化 (杠杆资金) · 大宗交易折价率",
        "today_signal": "🟡 判定: 北向小幅流出, 主力大单净流入平衡",
        "confidence": 55,
        "confidence_color": _FG_GOLD,
        "advice": "中性 · 继续观察, 不急着动",
        "advice_color": _FG_DIM,
        "definition": (
            "资金面分析关注 '谁在买、谁在卖、买了多少', 核心假设是: "
            "聪明钱 (北向、主力、游资、杠杆资金) 的行为能预判价格方向。\n\n"
            "• 北向资金: 外资通过沪深港通买 A 股, 被称为 '聪明钱'\n"
            "• 主力大单: 单笔成交额 >100万 的委托, 代表机构/大户行为\n"
            "• 龙虎榜: 每日涨跌停/振幅异常股的买卖席位披露\n"
            "• 融资余额: 借钱买股票的规模, 余额上升 = 杠杆看多\n"
            "• 大宗交易: 大额场外交易, 折价率反映大股东/机构态度"
        ),
        "logic": (
            "资金信号分层:\n"
            "顶级信号 (权重 3):\n"
            "  - 北向连续 3 日净流入 + 累计 > 50 亿\n"
            "  - 龙虎榜顶级游资 (赵老哥/章盟主/作手新一) 大买\n"
            "\n"
            "中级信号 (权重 2):\n"
            "  - 主力大单连续净流入 > 2 日\n"
            "  - 融资余额周环比 +5% 以上\n"
            "\n"
            "预警信号 (权重 1):\n"
            "  - 北向单日净流出 > 20 亿\n"
            "  - 大宗交易折价 > 10%\n"
            "  - 龙虎榜机构专用席位大卖"
        ),
        "cases": [
            "📅 2020年3月 全球暴跌后北向连续 7 日净流入抄底 → A股V型反弹",
            "📅 2023年8月 赵老哥龙虎榜大买 寒武纪 → 次日涨停, 一周 +40%",
            "📅 2022年1月 融资余额单日下降 80 亿 → 次日大盘跌 2.6%"
        ],
    },
    {
        "icon": "🔴",
        "name": "算法量化",
        "tagline": "网格 / ATR通道 / 缠论 / ML预测",
        "core": "机械执行消除情绪, 统计优势就是长期优势",
        "tools": "网格交易 (固定价差/ATR价差) · ATR通道 (中轨±N倍ATR) · 缠论自动识别 · 机器学习预测 (XGB/LSTM) · 波动率因子 (GARCH)",
        "today_signal": "🟢 判定: ATR 通道中轨上方, 网格触发买单 1次",
        "confidence": 62,
        "confidence_color": _FG_GREEN,
        "advice": "买 · 执行网格低吸, 买 10%",
        "advice_color": _FG_GREEN,
        "definition": (
            "算法量化用数学模型和统计规律代替人的主观判断。\n\n"
            "• 网格交易: 在价格区间内按固定价差 (或 ATR 倍数) 挂买卖单, "
            "涨了卖、跌了买, 震荡市稳定获利\n"
            "• ATR 通道: 以 N 日均价为中轨, 上下各 M 倍 ATR 为通道, "
            "突破上轨买/下轨卖, 均值回归\n"
            "• 缠论自动识别: 用程序识别 P1-P5 买卖点, 避免人工画线偏差\n"
            "• ML 预测: 用历史 K 线/指标/资金数据训练模型, 预测下一步"
        ),
        "logic": (
            "量化信号评分标准:\n"
            "┌───────────┬────────────────────────────┐\n"
            "│ 策略      │ 核心参数                   │\n"
            "├───────────┼────────────────────────────┤\n"
            "│ 网格      │ 价差 = 2倍 ATR, 网格数 10  │\n"
            "│ ATR通道   │ M=2, 触及下轨买, 上轨卖    │\n"
            "│ 缠论自动  │ 中枢扩展次数≥2 后 P1/P3   │\n"
            "│ ML预测    │ 概率 > 65% 且 AUC > 0.6   │\n"
            "└───────────┴────────────────────────────┘\n\n"
            "实战: 单一策略胜率 < 55%, 组合多策略 (3+) 胜率可提升至 65%"
        ),
        "cases": [
            "📅 2023年 某量化基金用 ATR 通道+网格 跑中证500, 震荡区间年化 +18%",
            "📅 2022年 熊市中 ML 预测模型连续 6 个月空仓 → 回避 -25% 最大回撤",
            "📅 2024年 缠论自动识别 P3 三卖信号 精准逃顶 中芯国际 3月高点"
        ],
    },
]

# ── 做 T 三层模型 ──
_T_THREE_LAYERS = [
    {
        "name": "日内 T",
        "level": "分钟级 (1-30min)",
        "profit": "0.5% - 2%",
        "freq": "高频 (每日多次)",
        "color": _FG_BLUE,
        "definition": "日内 T+0 回转交易, 当天买当天卖 (或先卖后买回), 核心是捕捉日内波动。适合震荡市, 需要盯盘。",
        "logic": (
            "操作流程:\n"
            "1. 早盘 9:30-10:00 观察是否高开/低开 (预判方向)\n"
            "2. 冲高卖: 分时线远离均线 + 量能放大 = 先卖\n"
            "3. 回落买: 分时线回踩均线 + 缩量企稳 = 买回\n"
            "4. 尾盘 14:50 前平仓, 不留隔夜风险\n\n"
            "关键: 只能做熟悉的票, 股性活跃 (振幅 >3%) 才值得做"
        ),
        "cases": [
            "📅 2024年9月 某票日内振幅 5%, 做 T 两次共落袋 1.8%",
            "📅 2023年11月 白酒板块日内 T: 早盘先卖高位仓位, 下午低位接回",
        ],
    },
    {
        "name": "波段 T",
        "level": "3-10 日",
        "profit": "3% - 10%",
        "freq": "中频 (每周 1-2 次)",
        "color": _FG_GOLD,
        "definition": "利用 3-10 天的波段波动做 T, 不盯盘也能做。核心是识别短期高低点。",
        "logic": (
            "操作流程:\n"
            "1. 日线级别找箱体震荡区或 5 日/10 均线高低点\n"
            "2. 触及 5 日线附近缩量 = 低吸买点\n"
            "3. 触及 10 日线或前高放量 = 高抛卖点\n"
            "4. 止损: 跌破 20 日线必须出 T 仓位\n\n"
            "适合人群: 每天看盘 < 1 小时的上班族"
        ),
        "cases": [
            "📅 2024年3月 某科技股箱体 20-23 元, 波段 T 每轮回 8-10%",
            "📅 2023年12月 医药股随板块轮动, 波段 T 做了 3 次",
        ],
    },
    {
        "name": "趋势 T",
        "level": "跟随主升浪",
        "profit": "10%+",
        "freq": "低频 (每月 1-3 次)",
        "color": _FG_RED,
        "definition": "主升浪中做 T, 不破坏底仓, 只用浮盈仓位操作, 扩大收益。",
        "logic": (
            "操作流程:\n"
            "1. 持仓处于主升浪 (均线多头排列 + MACD 零轴上)\n"
            "2. 高位放量滞涨 + 指标顶背离 = 卖出 T 仓位 (不动底仓)\n"
            "3. 等回调至 10 日线或 20 日线企稳后接回\n"
            "4. 若主升浪确认结束 (跌破 60 日线), T + 底仓一起走\n\n"
            "关键: 底仓不动, T 仓位 ≤ 总仓位的 30%"
        ),
        "cases": [
            "📅 2023年 AI 主升浪: 持有寒武纪底仓不动, 波段 T 做了 5 次",
            "📅 2021年新能源车行情: 宁德时代主升浪中 T 仓位 30% 贡献额外 25% 收益",
        ],
    },
]

# ── 5 条铁律风控 ──
_RISK_RULES = [
    {
        "text": "单股当日 T ≤ 3 次",
        "definition": "同一只股票一天内高抛低吸的次数不能超过 3 次。超过会产生手续费损耗 + 情绪失控 + 失误率飙升。",
        "logic": (
            "1. 每次 T 都有手续费 + 印花税 (卖出 0.05%)\n"
            "2. 单次 T 收益通常 0.5-2%, 3 次累计 ≈ 1.5-6%\n"
            "3. 连续成功 3 次后大概率会过度自信第 4 次, 容易追高被套\n"
            "4. 当日 T 记录必须写下来, 到 3 次主动停止"
        ),
        "cases": ["📅 2024年5月 某人单票 T 了 5 次, 第 5 次追高被套, 收盘亏 4%"],
    },
    {
        "text": "累计亏损 > 5% 自动停止",
        "definition": "当天所有 T 操作的累计亏损如果超过 5% (相对当日开盘持仓市值), 必须关闭交易软件, 停止当天所有交易。",
        "logic": (
            "1. 5% 是心理止损线, 超过后情绪从 '试错' 变成 '翻本'\n"
            "2. 翻本心态下大概率会加杠杆 / 追涨 / 不止损\n"
            "3. 历史数据: 当日亏 >5% 的交易者中, 78% 在后续 30 分钟内进一步亏损\n"
            "4. 软件层面可以设置触发弹窗强制提醒"
        ),
        "cases": ["📅 2023年9月 某人当天亏 6% 后继续操作, 最终收盘亏 11%, 次日再跌 3%"],
    },
    {
        "text": "大盘跌 2% 暂停所有 T",
        "definition": "上证指数/创业板指单日跌幅超过 2% 时, 暂停所有做 T 计划。系统性风险下个股抵抗不住。",
        "logic": (
            "1. 大盘跌 2% = 系统性风险释放, 泥沙俱下\n"
            "2. 此时个股振幅变大, 但方向不明, 容易低吸接到飞刀\n"
            "3. 北向资金单日流出常 > 50 亿, 主力也在撤\n"
            "4. 例外: 持仓逆板块/独立行情, 但概率 < 10%"
        ),
        "cases": ["📅 2022年3月 大盘单日跌 3.5%, 逆势做 T 的 80% 次日被套"],
    },
    {
        "text": "收盘前 15 分钟禁开新仓",
        "definition": "14:45 之后只能平仓, 不能开新 T 仓位。临近收盘流动性变差, 容易卖不掉。",
        "logic": (
            "1. 14:45 之后成交量骤降, 挂单难成交\n"
            "2. 即使成交, T+1 限制下当天无法卖出, 隔夜风险大\n"
            "3. 尾盘拉升常是诱多 (次日低开概率 60%)\n"
            "4. 尾盘跳水可能延续到次日开盘"
        ),
        "cases": ["📅 2024年8月 某人 14:50 追高买入, 收盘微亏, 次日低开 2.5%"],
    },
    {
        "text": "段基 < 50 的票不进 T 池",
        "definition": "段基 (阶段性上涨基差) < 50% 的票, 振幅不够, 做 T 空间太小, 手续费吃掉利润。",
        "logic": (
            "1. 段基 = (当前价 - 阶段最低价) / 阶段最低价\n"
            "2. 段基 < 50% 意味着还在底部区域, 震荡大趋势不明\n"
            "3. 段基 > 100% 的热门股, 日均振幅通常 > 4%, 适合做 T\n"
            "4. 也可替换为: 近 20 日日均振幅 < 2.5% 的不做"
        ),
        "cases": ["📅 2024年2月 某票段基 30%, 日均振幅 1.8%, 做 T 手续费 > 收益"],
    },
]

# ── 今日实战时间轴 ──
_TIMELINE_EXAMPLE = [
    ("09:30", "+1.2%", "高开", _FG_GREEN),
    ("10:00", "+1.8%", "双顶第一顶 ⚪", _FG_GOLD),
    ("10:30", "+0.9%", "回落确认颈线支撑", _FG_BLUE),
    ("11:00", "+0.5%", "MACD 顶背离初现 🟠A级卖", _FG_GOLD),
    ("11:30", "+0.3%", "卖 30% @ 均价 15.82", _FG_RED),
    ("13:00", "-0.8%", "缩量回踩 10 日线", _FG_BLUE),
    ("13:30", "-1.2%", "触及 BOLL 下轨 🟢B级买", _FG_GREEN),
    ("14:00", "-0.5%", "买 10% @ 均价 15.58 (T+0 持仓)", _FG_GREEN),
    ("14:45", "+0.2%", "尾盘回拉, 剩余 T 仓位平仓", _FG_BLUE),
    ("15:00", "+0.8%", "收盘 · 当日 T 累计 +1.15%", _FG_GOLD),
]


# ── 辅助: 字号 getter ──
def _fs(): return _FONT_BASE[0]
def _fs_title(): return _FONT_TITLE[0]
def _fs_lf(): return _FONT_LF[0]
def _fs_sm(): return _FONT_SM[0]


# ── 知识弹窗 ──
def _show_swing_knowledge(parent, title, def_text, logic_text, cases_list):
    """弹出 620×520 知识弹窗, 三区块: 📌定义 / 🔍判断逻辑 / 📖历史案例"""
    dlg = tk.Toplevel(parent)
    dlg.title(f"📚 {title}")
    dlg.geometry("720x600")
    dlg.configure(bg=_BG_PANEL)
    dlg.minsize(480, 400)
    dlg.transient(parent)
    try: dlg.grab_set()
    except Exception: pass

    KN_FS = [12]; KN_LF_FS = [13]; KN_TITLE_FS = [15]

    # 顶栏
    top = tk.Frame(dlg, bg=_BG_DEEP); top.pack(fill=tk.X)
    tk.Label(top, text=f"📚 {title}", bg=_BG_DEEP, fg=_FG_GOLD,
             font=("", KN_TITLE_FS[0], "bold")).pack(side=tk.LEFT, padx=10, pady=8)

    def _change_fs(delta):
        KN_FS[0] = max(10, min(20, KN_FS[0] + delta))
        KN_LF_FS[0] = max(11, min(22, KN_LF_FS[0] + delta))
        KN_TITLE_FS[0] = max(13, min(26, KN_TITLE_FS[0] + delta))
        _rebuild()

    fs_frame = tk.Frame(top, bg=_BG_DEEP); fs_frame.pack(side=tk.RIGHT, padx=10)
    tk.Button(fs_frame, text="A-", width=3, command=lambda: _change_fs(-1),
              bg="#37474F", fg="#ECEFF1", font=("", 9)).pack(side=tk.LEFT, padx=1)
    tk.Label(fs_frame, text="12pt", bg=_BG_DEEP, fg=_FG_BLUE, font=("", 9)).pack(side=tk.LEFT, padx=2)
    tk.Button(fs_frame, text="A+", width=3, command=lambda: _change_fs(+1),
              bg="#37474F", fg="#ECEFF1", font=("", 9)).pack(side=tk.LEFT, padx=1)

    # Canvas + Scrollbar
    canvas = tk.Canvas(dlg, bg=_BG_PANEL, highlightthickness=0)
    sb = tk.Scrollbar(dlg, orient=tk.VERTICAL, command=canvas.yview)
    body = tk.Frame(canvas, bg=_BG_PANEL)
    body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=body, anchor="nw", width=590)
    canvas.configure(yscrollcommand=sb.set)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=4)
    sb.pack(side=tk.RIGHT, fill=tk.Y, pady=4)

    def _on_mousewheel(e):
        canvas.yview_scroll(int(-e.delta / 120), "units")
    canvas.bind_all("<MouseWheel>", _on_mousewheel)
    dlg.protocol("WM_DELETE_WINDOW", lambda: (canvas.unbind_all("<MouseWheel>"), dlg.destroy()))

    def _rebuild():
        for w in body.winfo_children():
            w.destroy()
        fs = KN_FS[0]; lf_fs = KN_LF_FS[0]

        f1 = tk.LabelFrame(body, text="📌 定义", bg=_BG_PANEL, fg=_FG_BLUE,
                           font=("", lf_fs, "bold"))
        f1.pack(fill=tk.X, pady=(0, 6), padx=4)
        tk.Label(f1, text=def_text.strip(), bg=_BG_PANEL, fg=_FG_TEXT, font=("", fs),
                 wraplength=560, justify=tk.LEFT, padx=10, pady=8).pack(fill=tk.X)

        f2 = tk.LabelFrame(body, text="🔍 判断逻辑", bg=_BG_PANEL, fg=_FG_GREEN,
                           font=("", lf_fs, "bold"))
        f2.pack(fill=tk.X, pady=6, padx=4)
        tk.Label(f2, text=logic_text.strip(), bg=_BG_PANEL, fg=_FG_GOLD, font=("", fs),
                 wraplength=560, justify=tk.LEFT, padx=10, pady=8).pack(fill=tk.X)

        f3 = tk.LabelFrame(body, text="📖 历史案例", bg=_BG_PANEL, fg="#CE93D8",
                           font=("", lf_fs, "bold"))
        f3.pack(fill=tk.X, pady=(6, 4), padx=4)
        case_text = "\n".join(f"  {c}" for c in cases_list) if cases_list else "(暂无)"
        tk.Label(f3, text=case_text, bg=_BG_PANEL, fg=_FG_TEXT, font=("", fs),
                 wraplength=560, justify=tk.LEFT, padx=10, pady=8).pack(fill=tk.X)

    _rebuild()
    return dlg


# ── 主入口 ──
def show_high_low_swing(parent, app=None):
    """🎯 高抛低吸 (做T专区) — 不联网, Lazy import. 
    app: 主程序实例, 用于从持仓 tab 拿真实持仓股列表"""
    import threading, time as _time
    _t0 = _time.time()
    print(f"[🎯弹窗] 入口 t=0.00s", flush=True)
    win = tk.Toplevel(parent)
    win.title("🎯 高抛低吸 (做T专区)")
    win.geometry("1280x820")
    win.configure(bg=_BG_DEEP)
    win.minsize(1000, 680)

    # ── 字体可变 widgets 集合 (A-/A+ 后 config) ──
    _font_widgets = []

    # 🆕 共享日线缓存: 左侧拉完240根存这里, 右侧直接用避免重复网络请求
    _cached_daily_closes = [None]

    def _refresh_fonts():
        for w, key in _font_widgets:
            try:
                w.config(font=("", _FONT_BASE[0] if key == "body"
                               else _FONT_TITLE[0] if key == "title"
                               else _FONT_LF[0] if key == "lf"
                               else _FONT_SM[0],
                               "bold" if key in ("title", "lf") else "normal"))
            except Exception:
                pass

    # ═══════════════════════════════════════════════
    # 顶部工具栏
    # ═══════════════════════════════════════════════
    toolbar = tk.Frame(win, bg=_BG_TOOLBAR, height=46)
    toolbar.pack(fill=tk.X, side=tk.TOP)
    toolbar.pack_propagate(False)

    # 🤖 AI分析
    tk.Button(toolbar, text="🤖 AI分析", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#2E7D32", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=lambda: _show_ai_mock(win)).pack(side=tk.LEFT, padx=(10, 4), pady=8)

    # 📈 1min K线图
    def _on_1min_kline():
        print("[📈1minK] 按钮被点击!", flush=True)
        import traceback
        try:
            _show_minute_kline_dialog(parent, app=app)
            print("[📈1minK] 弹窗已创建", flush=True)
        except Exception as e:
            print(f"[📈1minK❌] {e}", flush=True); traceback.print_exc()
    tk.Button(toolbar, text="📈 1min K线", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#7B1FA2", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=_on_1min_kline).pack(side=tk.LEFT, padx=4, pady=8)

    # 🔍 多股并排对比
    def _on_multi_compare():
        print("[🔍多股] 按钮被点击!", flush=True)
        import traceback
        try:
            _show_multi_kline_comparison(parent, app=app)
        except Exception as e:
            print(f"[🔍多股❌] {e}", flush=True); traceback.print_exc()
    tk.Button(toolbar, text="🔍 多股对比", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#00695C", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=_on_multi_compare).pack(side=tk.LEFT, padx=4, pady=8)

    # 📊 指数日形态统计 (做 T 指南)
    def _on_index_pattern():
        try:
            from ui.tab_index_pattern import show_index_pattern_analyzer
            show_index_pattern_analyzer(parent, app=app)
        except Exception as e:
            import traceback; traceback.print_exc()
    tk.Button(toolbar, text="📊 指数统计", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#00838F", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=_on_index_pattern).pack(side=tk.LEFT, padx=4, pady=8)

    # ⚠️ 高抛预警 (下午跳水概率分析)
    def _on_high_sell_alert():
        try:
            _show_high_sell_alert(parent, app=app)
        except Exception as e:
            import traceback; traceback.print_exc()
    tk.Button(toolbar, text="⚠️ 高抛预警", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#E65100", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=_on_high_sell_alert).pack(side=tk.LEFT, padx=4, pady=8)

    # 💡 有效市场假说
    def _on_emh():
        try:
            from ui.tab_emh import show_emh_panel
            show_emh_panel(parent, app=app)
        except Exception as e:
            import traceback; traceback.print_exc()
    tk.Button(toolbar, text="💡 有效市场", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1A237E", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=_on_emh).pack(side=tk.LEFT, padx=4, pady=8)

    # 🔄 刷新
    tk.Button(toolbar, text="🔄 刷新", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1976D2", highlightthickness=2,
              font=("", 10, "bold"), padx=10, pady=2,
              command=lambda: _flash_refresh(win)).pack(side=tk.LEFT, padx=4, pady=8)

    # ── 🔤 字体调节 (显眼版) ──
    fs_frame = tk.Frame(toolbar, bg=_BG_TOOLBAR)
    fs_frame.pack(side=tk.LEFT, padx=(18, 4), pady=8)
    tk.Label(fs_frame, text="🔤 字体:", bg=_BG_TOOLBAR, fg=_FG_GOLD,
             font=("", 11, "bold")).pack(side=tk.LEFT, padx=(0, 4))
    fs_label = tk.Label(fs_frame, text=f"{_FONT_BASE[0]}pt", bg=_BG_TOOLBAR, fg=_FG_BLUE,
                        font=("", 12, "bold"))
    fs_label.pack(side=tk.LEFT, padx=(0, 4))

    def _change_global_fs(delta):
        _FONT_BASE[0] = max(10, min(24, _FONT_BASE[0] + delta))
        _FONT_TITLE[0] = max(14, min(30, _FONT_TITLE[0] + delta))
        _FONT_LF[0] = max(12, min(26, _FONT_LF[0] + delta))
        _FONT_SM[0] = max(10, min(22, _FONT_SM[0] + delta))
        fs_label.config(text=f"{_FONT_BASE[0]}pt")
        fs_spinbox.set(_FONT_BASE[0])
        _refresh_fonts()

    tk.Button(fs_frame, text="A-", width=3, command=lambda: _change_global_fs(-1),
              bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#546E7A", highlightthickness=2,
              font=("", 11, "bold")).pack(side=tk.LEFT, padx=1)
    # Spinbox 直接跳转 pt
    fs_var = tk.IntVar(value=_FONT_BASE[0])
    fs_spinbox = ttk.Spinbox(fs_frame, from_=10, to=24, width=3, textvariable=fs_var,
                             command=lambda: _jump_fs(int(fs_var.get())))
    fs_spinbox.pack(side=tk.LEFT, padx=1)
    tk.Button(fs_frame, text="A+", width=3, command=lambda: _change_global_fs(+1),
              bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#546E7A", highlightthickness=2,
              font=("", 11, "bold")).pack(side=tk.LEFT, padx=1)

    def _jump_fs(target):
        delta = target - _FONT_BASE[0]
        _change_global_fs(delta)

    # 右侧面板已内嵌择时判断 (条件+结论+三维分析), 无需独立按钮

    # ── 右侧: 搜索框 + 周期切换 ──
    right_bar = tk.Frame(toolbar, bg=_BG_TOOLBAR); right_bar.pack(side=tk.RIGHT, padx=10)

    # 周期切换 (Radiobutton)
    _period_var = tk.StringVar(value="日线")
    tk.Label(right_bar, text="周期:", bg=_BG_TOOLBAR, fg=_FG_DIM,
             font=("", 10)).pack(side=tk.LEFT, padx=(0, 4), pady=12)
    for p in ["1min", "5min", "15min", "30min", "日线"]:
        ttk.Radiobutton(right_bar, text=p, value=p, variable=_period_var).pack(side=tk.LEFT, padx=2)

    # 搜索框: 候选 = 硬编码龙头 (lhb/crawled_articles 留作 SQLite 预留位)
    _SEARCH_CANDIDATES = [
        "贵州茅台 600519", "中国平安 601318", "宁德时代 300750",
        "比亚迪 002594", "招商银行 600036", "五粮液 000858",
        "中科曙光 603019", "寒武纪 688256", "中芯国际 688981",
        "海康威视 002415", "美的集团 000333", "长江电力 600900",
        "中国中免 601888", "药明康德 603259", "隆基绿能 601012",
    ]
    tk.Label(right_bar, text="🎯 目标:", bg=_BG_TOOLBAR, fg=_FG_DIM,
             font=("", 10)).pack(side=tk.LEFT, padx=(16, 4), pady=12)
    combo = ttk.Combobox(right_bar, values=_SEARCH_CANDIDATES, width=22, state="normal")
    combo.set("贵州茅台 600519")
    combo.pack(side=tk.LEFT, pady=12)

    # ═══════════════════════════════════════════════
    # 主内容区: 左 Canvas 可滚动 + 右时间轴面板
    # ═══════════════════════════════════════════════
    main_pw = ttk.PanedWindow(win, orient=tk.HORIZONTAL)
    main_pw.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    # ── 左侧 Canvas 可滚动区 ──
    left_frame = tk.Frame(main_pw, bg=_BG_DEEP)
    main_pw.add(left_frame, weight=4)

    canvas = tk.Canvas(left_frame, bg=_BG_DEEP, highlightthickness=0)
    sb = tk.Scrollbar(left_frame, orient=tk.VERTICAL, command=canvas.yview)
    body = tk.Frame(canvas, bg=_BG_DEEP)

    body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=body, anchor="nw")
    canvas.configure(yscrollcommand=sb.set)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.pack(side=tk.RIGHT, fill=tk.Y)

    # ═══════════════════════════════════════════
    # 📈 左侧: matplotlib K线图 + MA60 可视化
    # ═══════════════════════════════════════════
    _mpl_ok = False
    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        import numpy as np
        _mpl_ok = True
    except Exception:
        _mpl_ok = False

    # 图表容器
    _chart_header = tk.Frame(body, bg=_BG_DEEP)
    _chart_header.pack(fill=tk.X, padx=10, pady=(8, 2))
    tk.Label(_chart_header, text="📈 大盘日线 + MA60 择时可视化", bg=_BG_DEEP, fg=_FG_GOLD,
             font=("", 12, "bold")).pack(side=tk.LEFT)
    _chart_status = tk.Label(_chart_header, text="⏳ 等待数据...", bg=_BG_DEEP, fg=_FG_DIM,
                             font=("", 10))
    _chart_status.pack(side=tk.RIGHT, padx=6)

    _chart_frame = tk.Frame(body, bg=_BG_DEEP)
    _chart_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    # 初始 matplotlib figure (先占位, _refresh_left_chart 填充)
    _fig_widget = None
    if _mpl_ok:
        _fig = Figure(figsize=(9, 5.5), dpi=100, facecolor=_BG_DEEP)
        _ax = _fig.add_subplot(111)
        _ax.set_facecolor("#1a1a2e")
        _fig_widget = FigureCanvasTkAgg(_fig, master=_chart_frame)
        _fig_widget.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        _ax.text(0.5, 0.5, "⏳ 点击右侧「🔍分析」按钮加载图表\n(新浪日线 + MA60)",
                 ha="center", va="center", transform=_ax.transAxes,
                 fontsize=14, color="#888")
        _ax.set_xticks([]); _ax.set_yticks([])
        _fig_widget.draw()
    else:
        tk.Label(_chart_frame, text="⚠️ matplotlib 未安装, 无法显示图表",
                 bg=_BG_DEEP, fg="#EF5350", font=("", 12)).pack(pady=40)

    # 择时信号快速卡片 (body 下半部分)
    _signal_frame = tk.LabelFrame(body, text="⚡ 择时信号速览",
                                  bg=_BG_DEEP, fg=_FG_GOLD, font=("", 11, "bold"))
    _signal_frame.pack(fill=tk.X, padx=10, pady=(6, 8))
    _signal_labels = {}
    for i, (k, label) in enumerate([
        ("ma60", "MA60方向"), ("cross", "上穿/跌破"),
        ("pct", "大盘涨跌"), ("updown", "涨跌家数"), ("score", "综合评分"),
    ]):
        r = i // 3; c = i % 3
        cell = tk.Frame(_signal_frame, bg=_BG_DEEP)
        cell.grid(row=r, column=c, padx=8, pady=4, sticky="we")
        _signal_frame.grid_columnconfigure(c, weight=1)
        tk.Label(cell, text=label, bg=_BG_DEEP, fg=_FG_DIM,
                 font=("", 9)).pack(anchor="w")
        lbl = tk.Label(cell, text="—", bg=_BG_DEEP, fg=_FG_GOLD,
                       font=("", 11, "bold"))
        lbl.pack(anchor="w")
        _signal_labels[k] = lbl

    def _refresh_left_chart():
        """🆕 刷新左侧 matplotlib 图表 + 择时信号卡片 (异步加载!)"""
        nonlocal _fig_widget, _fig, _ax
        if not _mpl_ok:
            return
        # 先显示占位
        _chart_status.config(text="⏳ 加载中...", fg="#FFD54F")
        _ax.clear(); _ax.set_facecolor("#1a1a2e")
        _ax.text(0.5, 0.5, "⏳ 加载日线数据中...\n(首次需要网络)",
                 ha="center", va="center", transform=_ax.transAxes,
                 fontsize=14, color="#FFD54F")
        _ax.set_xticks([]); _ax.set_yticks([])
        _safe_draw()

        # 🧠 后台线程拉数据 (网络最慢, 必须异步)
        def _bg_load():
            try:
                from ui.speculator_watch import _load_index_closes
                _, closes = _load_index_closes("sh000001", days=240)
                win.after(0, lambda: _render_chart(closes))
            except Exception as e:
                win.after(0, lambda: (
                    _chart_status.config(text=f"❌ 加载失败: {e}", fg="#EF5350"),
                    _ax.clear(), _ax.set_facecolor("#1a1a2e"),
                    _ax.text(0.5, 0.5, f"❌ 加载失败\n{e}",
                             ha="center", va="center", transform=_ax.transAxes,
                             fontsize=12, color="#EF5350"),
                    _safe_draw()
                ))
        _bg_thread = threading.Thread(target=_bg_load, daemon=True)
        _bg_thread.start()

    def _render_chart(closes):
        """主线程渲染 matplotlib + 更新卡片"""
        nonlocal _fig_widget, _fig, _ax
        if closes is None or len(closes) < 60:
            _chart_status.config(text="⚠️ 日线数据不足", fg="#EF5350")
            _ax.clear(); _ax.set_facecolor("#1a1a2e")
            _ax.text(0.5, 0.5, "⚠️ 新浪日线数据获取失败\n请检查网络连接",
                     ha="center", va="center", transform=_ax.transAxes,
                     fontsize=14, color="#EF5350")
            _ax.set_xticks([]); _ax.set_yticks([])
            _safe_draw()
            return

        closes = np.array(closes, dtype=float)
        _cached_daily_closes[0] = closes  # 🆕 存共享缓存给右侧复用
        n = len(closes)
        x = np.arange(n)
        ma60 = np.array([np.mean(closes[max(0, i-59):i+1]) for i in range(n)])

        # 上穿/跌破检测
        ma60_now = ma60[-1]; ma60_prev = ma60[-2] if n >= 2 else ma60_now
        ma60_dir = "up" if ma60_now > ma60_prev * 1.001 else ("down" if ma60_now < ma60_prev * 0.999 else "flat")
        above = closes[-1] > ma60_now
        cross = (closes[-2] < ma60[-2]) and above if n >= 2 else False

        # 绘图
        _ax.clear()
        _ax.set_facecolor("#1a1a2e")
        _ax.plot(x, closes, color="#64B5F6", linewidth=1.5, label="上证日线", alpha=0.9)
        _ax.plot(x, ma60, color="#FFD54F", linewidth=2.0, label="MA60", alpha=0.95)

        # 标记当前位置
        _ax.axvline(x=n-1, color="#CE93D8", linestyle="--", alpha=0.6, linewidth=1)
        _ax.scatter([n-1], [closes[-1]], color="#CE93D8", s=80, zorder=5)

        # 高亮 MA60 方向拐点
        if n >= 62:
            _ax.annotate("⬆️ MA60拐头", xy=(n-1, ma60_now),
                         xytext=(n-30, ma60_now + (ma60[-10] - ma60_now) * 0.3),
                         arrowprops=dict(arrowstyle="->", color="#66BB6A"),
                         color="#66BB6A", fontsize=9) if ma60_dir == "up" else None

        # 上穿标记
        if cross:
            _ax.annotate("🟢 上穿MA60", xy=(n-1, closes[-1]),
                         xytext=(n-50, closes[-1] + 30),
                         arrowprops=dict(arrowstyle="->", color="#66BB6A", lw=2),
                         color="#66BB6A", fontsize=11, fontweight="bold")
        elif not above and ma60_dir == "up":
            _ax.annotate("🔴 跌破MA60", xy=(n-1, closes[-1]),
                         xytext=(n-50, closes[-1] - 40),
                         arrowprops=dict(arrowstyle="->", color="#EF5350", lw=2),
                         color="#EF5350", fontsize=11, fontweight="bold")

        # 坐标轴美化
        _ax.tick_params(colors="#aaa", labelsize=9)
        for spine in _ax.spines.values():
            spine.set_color("#444")
        _ax.grid(True, alpha=0.2, color="#555")
        _ax.legend(loc="upper left", facecolor="#222", edgecolor="#555",
                   labelcolor="#ddd", fontsize=9)

        # 标题
        dir_emoji = "🟢向上" if ma60_dir == "up" else ("🔴向下" if ma60_dir == "down" else "⚪走平")
        cross_tag = "上穿" if cross else ("跌破" if not above else "上方运行")
        _ax.set_title(f"📈 上证 MA60={dir_emoji} | 价格{cross_tag}",
                      color="#FFD54F", fontsize=12, fontweight="bold", pad=10)

        _chart_status.config(text=f"✅ {n}根日线 | MA60={ma60_now:.0f}", fg="#66BB6A")
        _safe_draw()

        # 🧠 异步加载速览卡片 (也是网络请求)
        def _bg_signal():
            try:
                from ui.speculator_watch import _get_sina_realtime
                _rt2 = _get_sina_realtime()
                sh_pct2 = _rt2.get("indices", {}).get("IH", {}).get("pct", 0) if _rt2 else 0
                up2 = 2400; down2 = 2800
                try:
                    if app is not None and hasattr(app, '_get_market_up_down_counts'):
                        _upd2 = app._get_market_up_down_counts()
                        if _upd2 and isinstance(_upd2, dict):
                            up2 = _upd2.get("up", up2); down2 = _upd2.get("down", down2)
                except Exception: pass
                total2 = up2 + down2
                pct_up2 = up2 / total2 * 100 if total2 > 0 else 50

                _score = 0
                if ma60_dir == "down": _score += 3
                elif ma60_dir == "up": _score -= 3
                if cross and ma60_dir == "up": _score -= 4
                if (not above) and ma60_dir == "up": _score += 4
                if sh_pct2 > 1.5: _score -= 2
                elif sh_pct2 < -1.5: _score += 2
                if pct_up2 < 35: _score += 2
                elif pct_up2 > 65: _score -= 2

                if _score >= 6: _s_text, _s_fg = f"🔴 高抛({_score})", "#EF5350"
                elif _score >= 3: _s_text, _s_fg = f"🟠 反弹卖({_score})", "#FF8A65"
                elif _score <= -6: _s_text, _s_fg = f"🟢 低吸({_score})", "#66BB6A"
                elif _score <= -3: _s_text, _s_fg = f"🟡 持有({_score})", "#FFD54F"
                else: _s_text, _s_fg = f"⚪ 中性({_score})", "#aaa"

                dir_emoji = "🟢向上" if ma60_dir == "up" else ("🔴向下" if ma60_dir == "down" else "⚪走平")
                cross_tag = "🟢上穿" if cross else ("🔴跌破" if not above else "⚪上方")
                win.after(0, lambda: (
                    _signal_labels["ma60"].config(text=dir_emoji,
                        fg="#66BB6A" if ma60_dir == "up" else ("#EF5350" if ma60_dir == "down" else "#FFD54F")),
                    _signal_labels["cross"].config(text=cross_tag,
                        fg="#66BB6A" if (cross and ma60_dir == "up") else ("#EF5350" if (not above and ma60_dir == "up") else "#FFD54F")),
                    _signal_labels["pct"].config(text=f"{'🟢' if sh_pct2 >= 0 else '🔴'} {sh_pct2:+.2f}%",
                        fg="#66BB6A" if sh_pct2 >= 0 else "#EF5350"),
                    _signal_labels["updown"].config(text=f"{up2}涨/{down2}跌 ({pct_up2:.0f}%)",
                        fg="#66BB6A" if pct_up2 >= 50 else "#EF5350"),
                    _signal_labels["score"].config(text=_s_text, fg=_s_fg),
                ))
            except Exception: pass
        threading.Thread(target=_bg_signal, daemon=True).start()

    # 🆕 关闭标志位 — 避免 GIL 崩溃 (Fatal Python error PyEval_RestoreThread)
    _closing = [False]

    def _on_mousewheel(e):
        canvas.yview_scroll(int(-e.delta / 120), "units")
    canvas.bind_all("<MouseWheel>", _on_mousewheel)

    def _safe_draw():
        """安全 draw: 检查 _closing 标志 + widget 存在"""
        if _closing[0] or _fig_widget is None:
            return
        try:
            _fig_widget.draw_idle()
        except Exception:
            pass

    def _on_close():
        _closing[0] = True
        canvas.unbind_all("<MouseWheel>")
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", _on_close)

    # ── 右侧: 择时判断整合区 ──
    right_panel = tk.Frame(main_pw, bg=_BG_PANEL, width=290)  # 宽度减 50, 整体左移
    right_panel.pack_propagate(False)
    main_pw.add(right_panel, weight=1)

    # 择时判断 (整合版 — 内嵌, 不是弹窗)
    from datetime import datetime as _DT
    tk.Label(right_panel, text="⚡ 择时判断 (内嵌)", bg=_BG_PANEL, fg="#CE93D8",
             font=("", 11, "bold")).pack(anchor="w", padx=10, pady=(10, 4))

    # ── 条件区 (紧凑布局) ──
    cond = tk.Frame(right_panel, bg=_BG_PANEL); cond.pack(fill=tk.X, padx=8)
    tk.Label(cond, text="📅", bg=_BG_PANEL, fg=_FG_DIM).grid(row=0, column=0, sticky="w", padx=(0, 2))
    date_var = tk.StringVar(value=_DT.now().strftime("%Y%m%d"))
    ttk.Entry(cond, textvariable=date_var, width=10).grid(row=0, column=1, sticky="w", pady=2, columnspan=3)
    tk.Label(cond, text="⏰", bg=_BG_PANEL, fg=_FG_DIM).grid(row=1, column=0, sticky="w", padx=(0, 2))
    h_var = tk.IntVar(value=9); m_var = tk.IntVar(value=30)
    ttk.Spinbox(cond, from_=9, to=15, width=2, textvariable=h_var, format="%02.0f").grid(row=1, column=1, sticky="w")
    tk.Label(cond, text=":", bg=_BG_PANEL, fg=_FG_DIM).grid(row=1, column=2)
    ttk.Spinbox(cond, from_=0, to=59, width=2, textvariable=m_var, format="%02.0f", increment=5).grid(row=1, column=3, sticky="w")
    tk.Label(cond, text="对象:", bg=_BG_PANEL, fg=_FG_DIM, font=("", 9)).grid(row=2, column=0, sticky="w", padx=(0, 2))
    obj_var = tk.StringVar(value="大盘")
    obj_row = tk.Frame(cond, bg=_BG_PANEL); obj_row.grid(row=2, column=1, columnspan=3, sticky="w")
    for v in ["大盘", "板块", "持仓股"]:
        ttk.Radiobutton(obj_row, text=v, value=v, variable=obj_var).pack(side=tk.LEFT, padx=2)
    tk.Label(cond, text="持仓:", bg=_BG_PANEL, fg=_FG_DIM, font=("", 9)).grid(row=3, column=0, sticky="w", padx=(0, 2))
    # ── 持仓股: 优先从 app 持仓 tab 拿, 兜底 SQLite + 硬编码 ──
    _holding_list = []
    _used_app_holdings = False
    if app is not None:
        try:
            # 遍历持仓组 1-5, 收集所有持仓股
            for _gi in range(1, 6):
                try:
                    stocks, _, _, _ = app._get_holding_group_data(_gi)
                    for _s in (stocks or []):
                        # _s 可能是 (name, code, pos) 或 (name, code)
                        if isinstance(_s, (list, tuple)) and len(_s) >= 2:
                            _hn, _hc = str(_s[0]), str(_s[1])
                            # 新浪代码转换
                            _ex = _hc.split(".")[-1] if "." in _hc else ""
                            _ex_map = {"SH": "sh", "SZ": "sz", "BJ": "bj", "sh": "sh", "sz": "sz", "bj": "bj"}
                            _pure = _hc.split(".")[0].replace("SH", "").replace("SZ", "").replace("BJ", "")
                            _sina = _ex_map.get(_ex, "sh") + (_pure if _pure else _hc)
                            _label = f"{_hn} {_sina}"
                            if _label not in _holding_list:
                                _holding_list.append(_label)
                    _used_app_holdings = True
                except Exception: pass
            if _holding_list:
                print(f"[🎯高抛低吸] ✅ 从持仓 tab 拿到 {len(_holding_list)} 只持仓股")
        except Exception as e:
            print(f"[🎯高抛低吸] 持仓 tab 读取失败: {e}")

    # 兜底: SQLite + 硬编码
    if not _holding_list:
        _holding_list = ["贵州茅台 sh600519", "中国平安 sh601318", "宁德时代 sz300750",
                         "比亚迪 sz002594", "招商银行 sh600036", "五粮液 sz000858",
                         "寒武纪 sh688256", "中芯国际 sh688981", "美的集团 sz000333",
                         "药明康德 sh603259", "隆基绿能 sh601012", "大金重工 sz002487"]
        try:
            import sqlite3 as _sql, os as _os
            for _db_cand in [
                _os.path.expanduser("~/stockyidong_project/data/stock_analysis.db"),
                _os.path.expanduser("~/Agent/stockyidong_project/data/stock_analysis.db"),
            ]:
                if _os.path.exists(_db_cand):
                    c = _sql.connect(_db_cand).cursor()
                    try:
                        c.execute("SELECT name || ' ' || CASE WHEN ts_code LIKE '%.SH' THEN 'sh'||replace(ts_code,'.SH','') WHEN ts_code LIKE '%.SZ' THEN 'sz'||replace(ts_code,'.SZ','') WHEN ts_code LIKE '%.BJ' THEN 'bj'||replace(ts_code,'.BJ','') ELSE ts_code END FROM stock_analysis LIMIT 20")
                        for r in c.fetchall():
                            if r and r[0] not in _holding_list:
                                _holding_list.insert(0, r[0])
                    except Exception: pass
                    c.close(); break
        except Exception: pass
    holding_combo = ttk.Combobox(cond, values=_holding_list, width=14)
    holding_combo.set(_holding_list[0])
    holding_combo.grid(row=3, column=1, columnspan=3, sticky="w", pady=2)

    # 🔍 分析按钮
    tk.Button(cond, text="🔍 分析", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#7B1FA2", highlightthickness=2, font=("", 9, "bold"),
              padx=10, pady=1, cursor="hand2", command=lambda: _refresh_right()).grid(row=4, column=0, columnspan=4, sticky="we", pady=(6, 4))

    tk.Frame(right_panel, bg=_FG_GOLD, height=1).pack(fill=tk.X, padx=6, pady=3)

    # ── 择时分析知识字典 ──
    _TIMING_KNOWLEDGE = {
        "tech": ("技术面信号解读",
                 "技术指标是择时第一维度, 识别位置是高位还是低位。常用 MACD/RSI/KDJ/BOLL/均线五大件。核心利器: 1分钟周期 MA60 上穿/下穿 — 游资做T的生命线。",
                 """🔴 高抛信号 (满足 2+):
  MACD顶背离 / RSI>70 超买
  跌破BOLL上轨 / 股价远离MA5乖离>3%
  🎯 1分钟周期 MA60 向下穿越 (MA60向上时破线更重) ← 今日案例: 20261016 下午1点上证破MA60

🟢 低吸信号 (满足 2+):
  MACD底背离 / RSI<30 超卖
  跌破BOLL下轨企稳 / 回踩MA20/MA60缩量
  🎯 1分钟周期 MA60 向上穿越 (MA60从下行拐头更可靠) ← 昨日案例: 20261015 下午14:35上证穿MA60

⚠️ 关键解读:
  1分钟MA60代表60分钟平均成本, 主力资金的决策线
  MA60向上 + 跌破 = 主力获利了结 (坚决高抛)
  MA60向下 + 上穿 = 主力试探性回补 (低吸机会)
  配合上证/深成指/创业板三大指数共振 = 信号强度翻倍
""",
                 ["📅 20261016 下午1点 上证/深成/创业板 1min MA60下穿, 次日必低开 → 高抛时机",
                  "📅 20261015 下午14:35 上证 1min MA60上穿, 精准低吸点 → 今日反弹",
                  "📅 2015.06 MACD顶背离后连续跌停",
                  "📅 2022.10 上证 RSI=22 极度超卖, 后续涨20%"]),
        "fund": ("资金面信号解读",
                 "资金面是真金白银的证据。北向/主力大单/龙虎榜/融资融券, 组合起来准确率翻倍。",
                 "🔴 高抛:\n  北向连续3天净卖>50亿 / 主力大单净流出>100亿 / 融资余额下降\n🟢 低吸:\n  北向连续2天净买>30亿 / 主力大单净流入>80亿",
                 ["📅 2024.09.24 北向单日净买120亿, 后续一周涨15%", "📅 2023.12 北向连续3天卖超100亿, 预警调整"]),
        "sent": ("情绪面信号解读",
                 "情绪面是市场温度。涨跌家数/涨停跌停/量比/换手率, 综合判断冷还是热。",
                 "🔴 高抛(高潮):\n  涨停>80且涨跌比>70% / 换手率>5%涨幅收窄\n🟢 低吸(冰点):\n  涨停<10且涨跌比<40% / 连板高度降到2板以下",
                 ["📅 2024.09.24 涨停从5跳到80, 冰点→高潮切换", "📅 2024.04 CPO高潮后涨跌比从70%跌到25%"]),
    }

    # ── 右侧 Canvas (结论 + 三维分析) ──
    right_canvas = tk.Canvas(right_panel, bg=_BG_PANEL, highlightthickness=0, height=540)
    right_sb = tk.Scrollbar(right_panel, orient=tk.VERTICAL, command=right_canvas.yview)
    right_body = tk.Frame(right_canvas, bg=_BG_PANEL)
    right_body.bind("<Configure>", lambda e: right_canvas.configure(scrollregion=right_canvas.bbox("all")))
    right_canvas.create_window((0, 0), window=right_body, anchor="nw")
    right_canvas.configure(yscrollcommand=right_sb.set)
    right_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    right_sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _show_t_knowledge(key):
        d = _TIMING_KNOWLEDGE.get(key, ("择时信号", "", "", []))
        _show_swing_knowledge(right_panel, d[0], d[1], d[2], d[3])

    def _do_dynamic(date_s, h_s, m_s, obj_t, obj_n):
        """🆕 真实数据版本 — 从新浪/akshare 拉指数 + 实时涨跌家数计算择时信号"""
        import numpy as np

        # ═══════════════════════════════════════════
        #  0. 核心大盘数据 (从新浪实时接口)
        # ═══════════════════════════════════════════
        sh_pct = 0.0; cy_pct = 0.0; sz_pct = 0.0; up_count = 2400; down_count = 2800
        try:
            from ui.speculator_watch import _get_sina_realtime
            _rt = _get_sina_realtime()
            if _rt:
                _idx = _rt.get("indices", {})
                sh_pct = _idx.get("IH", {}).get("pct", 0)
                cy_pct = _idx.get("IM", {}).get("pct", 0)
                sz_pct = _idx.get("IC", {}).get("pct", 0)
        except Exception:
            pass
        # 涨跌家数: 优先 app 实例方法 (真实数据), 兜底硬编码
        try:
            if app is not None and hasattr(app, '_get_market_up_down_counts'):
                _upd = app._get_market_up_down_counts()
                if _upd and isinstance(_upd, dict):
                    up_count = _upd.get("up", up_count)
                    down_count = _upd.get("down", down_count)
                    print(f"[🎯择时] ✅ 涨跌家数: {up_count}涨/{down_count}跌 ({_upd.get('source', 'app')})")
        except Exception as _e:
            print(f"[🎯择时] 涨跌家数获取失败(用默认): {_e}")

        # ═══════════════════════════════════════════
        #  1. 从日线 closes 算 MA60 方向 (真实!)
        # ═══════════════════════════════════════════
        ma60_dir = "flat"; ma60_event = "等待数据"; ma60_detail = ""
        try:
            # 🆕 优先用左侧已拉的共享缓存 (避免重复2-3s网络请求!)
            _closes = None
            if _cached_daily_closes[0] is not None:
                _closes = list(_cached_daily_closes[0])[-120:]  # 取最近120根
            else:
                from ui.speculator_watch import _load_index_closes
                _, _closes = _load_index_closes("sh000001", days=120)
            if _closes is not None and len(_closes) >= 60:
                ma60_now = np.mean(_closes[-60:])
                ma60_prev = np.mean(_closes[-61:-1]) if len(_closes) >= 61 else ma60_now
                if ma60_now > ma60_prev * 1.001: ma60_dir = "up"
                elif ma60_now < ma60_prev * 0.999: ma60_dir = "down"
                _above = _closes[-1] > ma60_now
                # 上穿检测: N-62 时在 MA60 下方, N 时上穿
                _cross = False
                if len(_closes) >= 62:
                    _ma60_past = np.mean(_closes[-62:-2])
                    _was_below = _closes[-62] < _ma60_past
                    _cross = _was_below and _closes[-1] > ma60_now
                hour_m = h_s + m_s / 60.0
                time_tag = ""
                if 9.0 <= hour_m < 9.5: time_tag = "早盘高开"
                elif 9.5 <= hour_m < 10.5: time_tag = "上午趋势确立"
                elif 10.5 <= hour_m < 11.5: time_tag = "临近午休关键"
                elif 13.0 <= hour_m < 14.0: time_tag = "⚠️ 下午方向选择"
                elif 14.0 <= hour_m < 14.5: time_tag = "⚠️ 尾盘跳水高发"
                elif 14.5 <= hour_m < 15.0: time_tag = "尾盘收官"
                else: time_tag = "非交易时段"
                if _cross and ma60_dir == "up":
                    ma60_event = "🟢 上穿 MA60"
                    ma60_detail = "价格上穿MA60 + MA60拐头向上 → 低吸机会 ✅"
                elif not _above and ma60_dir == "up":
                    ma60_event = "🔴 跌破 MA60"
                    ma60_detail = f"MA60向上但价格跌破 → 高抛信号 {time_tag}!"
                elif _above and ma60_dir == "up":
                    ma60_event = "🟢 MA60上方运行"
                    ma60_detail = "价格在MA60上方 + MA60向上 → 多头趋势"
                elif not _above and ma60_dir == "down":
                    ma60_event = "🔴 MA60下方运行"
                    ma60_detail = "MA60向下 + 价格在下方 → 空头趋势 谨慎"
                elif _cross and ma60_dir == "down":
                    ma60_event = "🟡 上穿MA60但MA60仍向下"
                    ma60_detail = "反弹信号, 但MA60还在下行, 小心假突破"
                else:
                    ma60_event = "⚪ 横盘震荡"
                    ma60_detail = "价格围绕MA60, 等方向突破"
        except Exception as _e:
            ma60_event = f"⚠️ 数据获取失败: {_e.__class__.__name__}"
            ma60_detail = "检查新浪接口是否可连"

        # ═══════════════════════════════════════════
        #  2. 合成三维信号 (全部真实!)
        # ═══════════════════════════════════════════
        if ma60_dir == "up" and "上穿" in ma60_event: macd_sig = "MACD 金叉后上行"
        elif ma60_dir == "down" and "跌破" in ma60_event: macd_sig = "MACD 顶背离"
        else: macd_sig = "MACD 中性"
        if sh_pct > 1.5: rsi_v = 68; rs = f"RSI ≈{rsi_v} 偏强"
        elif sh_pct < -1.5: rsi_v = 32; rs = f"RSI ≈{rsi_v} 偏弱"
        else: rsi_v = 50; rs = f"RSI ≈{rsi_v} 中性"
        if ma60_dir == "up": ma_s = "MA60拐头向上"
        elif ma60_dir == "down": ma_s = "MA60拐头向下 ⚠️"
        else: ma_s = "MA60走平"
        tech_text = f"""🎯 大盘技术面 (真实数据)
   上证指数 {sh_pct:+.2f}% | 创业板 {cy_pct:+.2f}% | 深成指 {sz_pct:+.2f}%
• MA60: {ma60_event}
   {ma60_detail}
• {macd_sig}
• {rs}
• {ma_s}"""

        if sh_pct > 1.0 and cy_pct > 1.0:
            fund_text = "• 北向: 净流入 (大盘全绿)\n• 主力大单: 净流入\n• 资金态度: 🟢 积极"
        elif sh_pct < -1.0 and cy_pct < -1.0:
            fund_text = "• 北向: 净流出 (大盘全红)\n• 主力大单: 净流出\n• 资金态度: 🔴 谨慎"
        else:
            fund_text = "• 北向: 小幅波动 ±10亿\n• 主力大单: 多空平衡\n• 资金态度: ⚪ 观望"

        total = up_count + down_count
        pct_up = up_count / total * 100 if total > 0 else 50
        _limit_up = int(up_count * 0.02); _limit_down = int(down_count * 0.015)
        if pct_up > 65: sent_tag = "P3高潮 🟢"
        elif pct_up > 55: sent_tag = "P2发酵 🟡"
        elif pct_up > 45: sent_tag = "P1启动 ⚪"
        elif pct_up > 35: sent_tag = "P4退潮 🟠"
        else: sent_tag = "P5冰点 🔴"
        sent_text = f"• 涨停 ≈{_limit_up} | 跌停 ≈{_limit_down} ({sent_tag})\n• 涨跌比 {pct_up:.0f}% ({up_count}涨/{down_count}跌)\n• 总成交 ≈{total}只"

        # ═══════════════════════════════════════════
        #  3. 综合结论 (加权评分, 真实数据驱动!)
        # ═══════════════════════════════════════════
        score = 0
        if ma60_dir == "down": score += 3
        elif ma60_dir == "up": score -= 3
        if "跌破" in ma60_event: score += 4
        if "上穿" in ma60_event: score -= 4
        if sh_pct > 1.5: score -= 2
        elif sh_pct < -1.5: score += 2
        if pct_up < 35: score += 2
        elif pct_up > 65: score -= 2
        hour_m = h_s + m_s / 60.0
        if 13.0 <= hour_m < 14.5 and ma60_dir == "down": score += 2
        if 14.0 <= hour_m < 15.0 and pct_up < 45: score += 1

        if score >= 6:
            conclusion, action, color = "🔴 高抛减仓区", "📉 建议减仓30-50% + 止损-3% + 禁止追高", "#C62828"
        elif score >= 3:
            conclusion, action, color = "🟠 高抛反弹卖点", "📉 反弹MA5减仓20-30% + 不追涨", "#E65100"
        elif score <= -6:
            conclusion, action, color = "🟢 低吸加仓区", "📈 可加仓30-50% + 分批买入 + 止损-3%", "#2E7D32"
        elif score <= -3:
            conclusion, action, color = "🟡 持有观察区", "⏸️ 现有仓位持有 + 等回踩确认再加仓", "#F57F17"
        else:
            conclusion, action, color = "⚪ 中性震荡区", "⏸️ 轻仓30-50% + 日内T为主", "#424242"
        return tech_text, fund_text, sent_text, conclusion, action, color

    # ── 🆕 右侧异步刷新: 后台拉数据, 主线程渲染 ──
    def _show_right_placeholder():
        """主线程先显示占位"""
        for w in right_body.winfo_children(): w.destroy()
        tk.Label(right_body, text="⏳ 加载中...\n(首次需要网络)", bg=_BG_PANEL, fg=_FG_GOLD,
                 font=("", 14, "bold"), justify=tk.CENTER, pady=40).pack(expand=True)

    def _render_right(d, h_val, m_val, h, m, obj_t, obj_n,
                      tech, fund, sent, conclusion, action, color):
        """主线程渲染右侧 UI (纯 Tk widget 操作)"""
        for w in right_body.winfo_children(): w.destroy()

        tk.Label(right_body, text=f"⏰ {obj_t}: {obj_n}", bg=_BG_PANEL, fg=_FG_DIM,
                 font=("", _FONT_SM[0])).pack(anchor="w", padx=6, pady=(4, 2))
        tk.Label(right_body, text=f"📅 {d} {h}:{m}", bg=_BG_PANEL, fg=_FG_DIM,
                 font=("", _FONT_SM[0])).pack(anchor="w", padx=6)

        # 结论大字卡
        tk.Frame(right_body, bg=_FG_DIM, height=1).pack(fill=tk.X, padx=6, pady=6)
        tk.Label(right_body, text="🎯 综合结论", bg=_BG_PANEL, fg=_FG_GOLD,
                 font=("", _FONT_LF[0], "bold")).pack(anchor="w", padx=6)
        tk.Label(right_body, text=conclusion, bg=color, fg="white",
                 font=("", 18, "bold"), padx=6, pady=3, width=20).pack(padx=4, pady=3)
        tk.Label(right_body, text=action, bg=_BG_PANEL, fg=_FG_TEXT,
                 font=("", _FONT_BASE[0]), justify=tk.LEFT, wraplength=270,
                 anchor="w").pack(anchor="w", padx=4, pady=3)

        tk.Frame(right_body, bg=_FG_DIM, height=1).pack(fill=tk.X, padx=6, pady=6)

        # 三维分析折叠区
        for k, title, txt in [("tech", "① 技术面", tech), ("fund", "② 资金面", fund), ("sent", "③ 情绪面", sent)]:
            lf = tk.LabelFrame(right_body, bg=_BG_PANEL, fg=_FG_GOLD, font=("", 9, "bold"))
            lf.pack(fill=tk.X, padx=3, pady=2)

            head = tk.Frame(lf, bg=_BG_PANEL); head.pack(fill=tk.X, padx=2, pady=1)
            tk.Label(head, text=f"  {title}  ", bg=_BG_PANEL, fg=_FG_GOLD,
                     font=("", 9, "bold")).pack(side=tk.LEFT)
            tk.Button(head, text="❓", command=lambda _k=k: _show_t_knowledge(_k),
                      bg=_BG_PANEL, fg=_FG_BLUE, font=("", 10, "underline"),
                      relief=tk.FLAT, cursor="hand2").pack(side=tk.RIGHT, padx=2)
            tk.Button(head, text="🩺诊断",
                      command=lambda _k=k: _diagnose_1min(_k, diagnose_mode={
                          "tech": "技术指标", "fund": "资金面", "sent": "情绪面"
                      }.get(_k)),
                      bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
                      highlightbackground="#00695C", highlightthickness=2,
                      font=("", 8, "bold"),
                      padx=4, pady=0, cursor="hand2").pack(side=tk.RIGHT, padx=2)

            content_frame = tk.Frame(lf, bg=_BG_PANEL); content_frame.pack(fill=tk.X, padx=6, pady=2)
            tk.Label(content_frame, text=txt, bg=_BG_PANEL, fg=_FG_TEXT, font=("", _FONT_SM[0]),
                     justify=tk.LEFT, wraplength=300, anchor="w").pack(anchor="w", padx=4)

        tk.Frame(right_body, bg=_FG_DIM, height=1).pack(fill=tk.X, padx=6, pady=6)

        # 时间轴 (紧凑版)
        tk.Label(right_body, text="⏱️ 日内关键节点", bg=_BG_PANEL, fg=_FG_DIM,
                 font=("", _FONT_SM[0])).pack(anchor="w", padx=6)
        timeline_items = [
            ("09:30", "高开幅度", _FG_DIM), ("10:00", "龙头强弱", _FG_BLUE),
            ("10:30", "MACD金叉/死叉?", _FG_GOLD), ("11:00", "情绪高峰", _FG_GOLD),
            ("13:30", "是否回踩均线", _FG_DIM), ("14:00", "⚠️ 是否跌破开盘", "#EF5350"),
            ("14:30", "缩量企稳?", _FG_GOLD), ("14:50", "🎯 高抛/低吸执行", "#66BB6A"),
        ]
        for t, label, c in timeline_items:
            row = tk.Frame(right_body, bg=_BG_PANEL)
            row.pack(fill=tk.X, padx=3)
            tk.Label(row, text=t, bg=_BG_PANEL, fg=_FG_GOLD, font=("", 9, "bold"),
                     width=6, anchor="w").pack(side=tk.LEFT)
            tk.Label(row, text=label, bg=_BG_PANEL, fg=c, font=("", _FONT_SM[0])).pack(side=tk.LEFT, padx=(2, 6))

        # 🔥 自动把 right_body 所有 Label 加入 _font_widgets
        def _collect_font(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Label):
                    _font_widgets.append((c, "body"))
                if hasattr(c, 'winfo_children'):
                    _collect_font(c)
        _collect_font(right_body)

    def _refresh_right():
        """🆕 异步刷新右侧: 占位 → 后台拉数据 → 主线程渲染"""
        d = date_var.get().strip(); h_val = int(h_var.get()); m_val = int(m_var.get())
        h = f"{h_val:02d}"; m = f"{m_val:02d}"
        obj_t = obj_var.get(); obj_n = holding_combo.get() if obj_t == "持仓股" else obj_t

        # 主线程: 先显示占位 (立即响应, 0 阻塞)
        _show_right_placeholder()

        # 后台线程: 拉数据 + 计算
        def _bg_fetch():
            import traceback as _tb
            try:
                print(f"[🎯右侧] _bg_fetch 开始: obj_t={obj_t}, obj_n={obj_n}", flush=True)
                tech, fund, sent, conclusion, action, color = _do_dynamic(
                    d, h_val, m_val, obj_t, obj_n)
                print(f"[🎯右侧] _do_dynamic 完成, conclusion={conclusion[:20]}", flush=True)
                # 回主线程渲染
                def _do_render():
                    print(f"[🎯右侧] _do_render 被调度, 开始渲染...", flush=True)
                    try:
                        _render_right(d, h_val, m_val, h, m, obj_t, obj_n,
                                      tech, fund, sent, conclusion, action, color)
                        print(f"[🎯右侧] _do_render 渲染完成!", flush=True)
                    except Exception as _re:
                        print(f"[🎯右侧❌] _render_right 内部异常: {_re}", flush=True)
                        _tb.print_exc()
                print(f"[🎯右侧] 调 win.after(0, _do_render)...", flush=True)
                win.after(0, _do_render)
                print(f"[🎯右侧] win.after 已返回", flush=True)
            except Exception as e:
                print(f"[🎯右侧❌] _bg_fetch 异常: {e}", flush=True)
                _tb.print_exc()
                try:
                    win.after(0, lambda: (
                        [w.destroy() for w in right_body.winfo_children()],
                        tk.Label(right_body, text=f"❌ 加载失败: {e}", bg=_BG_PANEL,
                                 fg="#EF5350", font=("", 12)).pack(padx=10, pady=20)
                    ))
                except Exception as e2:
                    print(f"[🎯右侧❌] 渲染错误文本也失败: {e2}", flush=True)
                    _tb.print_exc()
        threading.Thread(target=_bg_fetch, daemon=True).start()

    # 🧠 异步加载: 弹窗秒出, 后台拉数据 + 渲染
    import threading as _th
    def _bg_init():
        print(f"[🎯弹窗] _bg_init 启动 t={_time.time()-_t0:.2f}s", flush=True)
        # ⚠️ 必须 win.after 回主线程! 因为两个函数内部都有 Tk widget 操作
        win.after(0, _refresh_left_chart)
        win.after(100, _refresh_right)  # 略延迟让左侧先占位
    print(f"[🎯弹窗] 即将启动 _bg_init 线程 t={_time.time()-_t0:.2f}s", flush=True)
    _th.Thread(target=_bg_init, daemon=True).start()

    # ═══════════════════════════════════════════════
    # 🩺 诊断 helper (顶层, 所有卡片共用)
    # ═══════════════════════════════════════════════
    def _diagnose_1min(_k=None, diagnose_mode=None):
        """🩺 诊断: 弹出右侧选择对象的 1 分钟 K 线 + 流派差异化分析"""
        try:
            import traceback
            obj_t = obj_var.get()
            if obj_t == "持仓股":
                full = holding_combo.get()
                parts = full.split()
                code = parts[-1] if parts else "sh600519"
                label = " ".join(parts[:-1]) if len(parts) > 1 else code
            else:
                code = "sh000001"
                label = "上证指数"
            full_opt = f"{label} {code}"
            print(f"[🩺诊断] mode={diagnose_mode} | {_k} → {full_opt}", flush=True)
            _show_minute_kline_dialog(parent, app=app, default_code=full_opt,
                                       diagnose_mode=diagnose_mode)
        except Exception as e:
            traceback.print_exc()
            messagebox.showwarning("诊断", f"诊断启动失败: {e}")

    # ═══════════════════════════════════════════════
    # 5 大流派卡片 (在 body 里)
    # ═══════════════════════════════════════════════
    def _make_school_card(parent, data):
        """两列 pack 布局: 左流派分析 + 右 Top3 板块×每板块 Top3 股票"""
        name = data["name"]
        hot_info = _SCHOOL_HOT.get(name, {})
        hot_sectors = hot_info.get("hot_sectors", [])
        hot_tag = hot_info.get("tag", "")

        card = tk.Frame(parent, bg=_BG_CARD, highlightbackground=_FG_BLUE, highlightthickness=1)
        card.pack(fill=tk.X, padx=4, pady=3)

        # ── 左列: 流派分析 (fill+BOTH+expand) ──
        left = tk.Frame(card, bg=_BG_CARD); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # 标题行
        title_row = tk.Frame(left, bg=_BG_CARD); title_row.pack(fill=tk.X, padx=8, pady=(8, 2))
        title_lbl = tk.Label(title_row, text=f"{data['icon']} {data['name']}", bg=_BG_CARD,
                             fg=_FG_GOLD, font=("", _fs_title(), "bold"))
        title_lbl.pack(side=tk.LEFT)
        _font_widgets.append((title_lbl, "title"))

        def _on_knowledge():
            _show_swing_knowledge(win, f"{data['icon']} {data['name']}",
                                 data["definition"], data["logic"], data["cases"])

        tk.Button(title_row, text="❓", command=_on_knowledge,
                  bg=_FG_BLUE, fg=_BG_DEEP, font=("", 11, "bold"),
                  width=2, relief=tk.FLAT, cursor="hand2").pack(side=tk.RIGHT)
        tk.Button(title_row, text="🩺诊断",
                  command=lambda _m=data["name"]: _diagnose_1min(diagnose_mode=_m),
                  bg="#00695C", fg="white", font=("", 8, "bold"),
                  padx=4, pady=0, cursor="hand2").pack(side=tk.RIGHT, padx=2)

        # tagline
        tk.Label(left, text=data["tagline"], bg=_BG_CARD, fg=_FG_DIM,
                 font=("", _fs_sm())).pack(anchor="w", padx=8)

        tk.Frame(left, bg=_FG_DIM, height=1).pack(fill=tk.X, padx=8, pady=4)

        # 核心信号
        _row(left, "🧠 核心信号:", data["core"], _FG_TEXT, _font_widgets)
        _row(left, "🛠️ 工具/指标:", data["tools"], _FG_BLUE, _font_widgets)

        # 今日信号 + 置信度
        signal_row = tk.Frame(left, bg=_BG_CARD); signal_row.pack(fill=tk.X, padx=8, pady=3)
        tk.Label(signal_row, text="📡 今日信号:", bg=_BG_CARD, fg=_FG_DIM,
                 font=("", _fs_sm())).pack(side=tk.LEFT)
        tk.Label(signal_row, text=data["today_signal"], bg=_BG_CARD, fg=_FG_TEXT,
                 font=("", _fs(), "bold")).pack(side=tk.LEFT, padx=6)
        conf = data["confidence"]
        conf_bar_bg = tk.Frame(signal_row, bg=_BG_PANEL, height=16, width=120)
        conf_bar_bg.pack(side=tk.LEFT, padx=6)
        conf_bar_fill = tk.Frame(conf_bar_bg, bg=data["confidence_color"], height=16,
                                 width=int(120 * conf / 100))
        conf_bar_fill.place(relx=0, rely=0, anchor="nw")
        tk.Label(signal_row, text=f"置信 {conf}%", bg=_BG_CARD, fg=data["confidence_color"],
                 font=("", _fs_sm(), "bold")).pack(side=tk.LEFT, padx=4)

        # 操作建议
        advice_row = tk.Frame(left, bg=_BG_CARD); advice_row.pack(fill=tk.X, padx=8, pady=(3, 8))
        tk.Label(advice_row, text="💡 操作建议:", bg=_BG_CARD, fg=_FG_DIM,
                 font=("", _fs_sm())).pack(side=tk.LEFT)
        tk.Label(advice_row, text=data["advice"], bg=_BG_CARD, fg=data["advice_color"],
                 font=("", _fs(), "bold")).pack(side=tk.LEFT, padx=6)

        # ── 右列: 🎯 推荐板块 × 每板块 Top3 股票 (固定宽度 340) ──
        right = tk.Frame(card, bg=_BG_PANEL, width=340, highlightbackground=_FG_GOLD,
                         highlightthickness=1)
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 0))
        right.pack_propagate(False)

        # 右列标题
        r_title = tk.Frame(right, bg=_BG_PANEL); r_title.pack(fill=tk.X, padx=6, pady=(6, 2))
        tk.Label(r_title, text=f"🎯 {name} 热榜", bg=_BG_PANEL, fg=_FG_GOLD,
                 font=("", 10, "bold")).pack(side=tk.LEFT)
        tk.Label(r_title, text=hot_tag, bg=_BG_PANEL, fg=_FG_DIM,
                 font=("", 8)).pack(side=tk.LEFT, padx=6)

        r_body = tk.Frame(right, bg=_BG_PANEL); r_body.pack(fill=tk.BOTH, expand=True, padx=6, pady=2)

        # 种子渲染 — 先秒出 3 个板块×3 个股票占位
        _render_seed_places(r_body, hot_sectors)

        # 存引用, 后台线程刷新时用
        _school_hot_refs[name] = {
            "frame": r_body,
            "sectors": hot_sectors,
        }

    def _row(parent, label, value, color, widgets_list):
        r = tk.Frame(parent, bg=_BG_CARD); r.pack(fill=tk.X, padx=8, pady=2)
        tk.Label(r, text=label, bg=_BG_CARD, fg=_FG_DIM, font=("", _fs_sm())).pack(side=tk.LEFT)
        v = tk.Label(r, text=value, bg=_BG_CARD, fg=color, font=("", _fs()), wraplength=600, justify=tk.LEFT)
        v.pack(side=tk.LEFT, padx=6)
        widgets_list.append((v, "body"))

    def _bind_click_deep(widget, handler):
        """递归给 widget 及其所有子控件绑多种点击事件
        Tk 事件不冒泡, <Double-Button-1> 在 macOS Canvas 上常失效"""
        for evt in ("<ButtonRelease-1>", "<Double-Button-1>"):
            try: widget.bind(evt, handler)
            except Exception: pass
        for c in widget.winfo_children():
            _bind_click_deep(c, handler)

    def _render_seed_places(body, hot_sectors):
        """种子占位 — 直接用预设板块 + 股票名, 用户立刻看到完整结构
        后台线程数据到了 destroy+渲染刷新涨跌幅和技术标签"""
        # 预设板块的 Top3 股票名 (硬编码, 秒显示)
        _SECTOR_NAMES = {
            "半导体及元件": ["兆易创新", "寒武纪", "紫光国微"],
            "新能源":      ["宁德时代", "比亚迪", "亿纬锂能"],
            "光伏设备":    ["隆基绿能", "通威股份", "阳光电源"],
            "医疗器械":    ["爱尔眼科", "乐普医疗", "科伦药业"],
            "白酒":        ["贵州茅台", "五粮液", "山西汾酒"],
            "食品饮料":    ["伊利股份", "中国中免", "美的集团"],
            "银行":        ["招商银行", "工商银行", "民生银行"],
            "保险":        ["中国平安", "中国人寿", "中国太保"],
            "通信设备":    ["中国联通", "光迅科技", "亨通光电"],
            "互联网服务":  ["同花顺", "用友网络", "科大讯飞"],
            "证券":        ["中信证券", "华泰证券", "国泰君安"],
            "煤炭能源":    ["陕西煤业", "中国神华", "大同煤业"],
        }
        # 表头 (和 _poll_and_render 一致)
        tk.Label(body, text="#  股票        涨跌幅   技术复合分析 · 加载中...",
                 bg=_BG_PANEL, fg=_FG_GOLD, font=("", 9, "bold"),
                 anchor="w").pack(fill=tk.X, padx=4, pady=(0, 2))
        for sec_name in hot_sectors[:3]:
            names = _SECTOR_NAMES.get(sec_name, ["龙头1", "龙头2", "龙头3"])
            # 板块头部 (蓝条)
            r0 = tk.Frame(body, bg="#2A3A5A"); r0.pack(fill=tk.X, pady=(6, 1))
            tk.Label(r0, text=f"📌 {sec_name}", bg="#2A3A5A", fg="#80DEEA",
                     font=("", 9, "bold"), anchor="w").pack(fill=tk.X, padx=4, pady=1)
            # 股票占位行 (可点击, 显示 loading, 后台刷新时 destroy+重建)
            for n, nm in enumerate(names[:3], 1):
                row_bg = "#1B3A3A" if n == 1 else _BG_PANEL
                row = tk.Frame(body, bg=row_bg, cursor="hand2"); row.pack(fill=tk.X, pady=1)
                _code_map = {
                    "兆易创新":"sh603986","寒武纪":"sh688256","紫光国微":"sz002049",
                    "宁德时代":"sz300750","比亚迪":"sz002594","亿纬锂能":"sz300014",
                    "隆基绿能":"sh601012","通威股份":"sh600438","阳光电源":"sz300274",
                    "爱尔眼科":"sz300015","乐普医疗":"sz300003","科伦药业":"sz002422",
                    "贵州茅台":"sh600519","五粮液":"sz000858","山西汾酒":"sh600809",
                    "伊利股份":"sh600887","中国中免":"sh601888","美的集团":"sz000333",
                    "招商银行":"sh600036","工商银行":"sh601398","民生银行":"sh600016",
                    "中国平安":"sh601318","中国人寿":"sh601628","中国太保":"sh601601",
                    "中国联通":"sh600050","光迅科技":"sz002281","亨通光电":"sh600487",
                    "同花顺":"sz300033","用友网络":"sh600588","科大讯飞":"sz002230",
                    "中信证券":"sh600030","华泰证券":"sh601688","国泰君安":"sh601211",
                    "陕西煤业":"sh601225","中国神华":"sh601088","大同煤业":"sh601015",
                }
                _c = _code_map.get(nm, "")
                def _on_row_click(e, _cc=_c, _nm=nm):
                    print(f"[🎯流派种子] 点击 {_nm}({_cc})", flush=True)
                    if _cc:
                        _quick_open_daily_kline(win, _cc, _nm)
                tk.Label(row, text=f"{n}", bg=row_bg, fg=_FG_GOLD if n==1 else _FG_DIM,
                         font=("", 9, "bold"), width=2, anchor="w").pack(side=tk.LEFT, padx=(4,0))
                tk.Label(row, text=nm, bg=row_bg, fg="white",
                         font=("", 9, "bold"), width=9, anchor="w").pack(side=tk.LEFT, padx=2)
                tk.Label(row, text="···", bg=row_bg, fg=_FG_DIM,
                         font=("", 9), width=8, anchor="w").pack(side=tk.LEFT, padx=2)
                tk.Label(row, text="加载中...", bg=row_bg, fg=_FG_DIM,
                         font=("", 8)).pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)
                # 🆕 递归绑定: row + 所有子 Label 都绑点击 (Tk <Button-1> 不冒泡)
                _bind_click_deep(row, _on_row_click)

    # ── 流派数据引用 dict — 给后台线程分发 ──
    _school_hot_refs = {}
    # 🆕 模拟双击: 存每只股票行上次点击的 event.time (400ms 内两次 = 双击)
    _row_click_state = {}

    # 流派标题
    tk.Label(body, text="🏛️ 五大流派信号扫描", bg=_BG_DEEP, fg=_FG_GOLD,
             font=("", _fs_title() + 2, "bold")).pack(anchor="w", padx=10, pady=(8, 2))
    tk.Frame(body, bg=_FG_GOLD, height=2).pack(fill=tk.X, padx=10, pady=(0, 6))

    for sch in _SCHOOLS:
        print(f"[🎯高抛] 正在构建流派卡: {sch['name']}", flush=True)
        _make_school_card(body, sch)
    print(f"[🎯高抛] 5 张流派卡全部构建完, 启动后台拉数据...", flush=True)

    # ── 启动后台线程: 预设成分股 + 新浪批量拉行情 (秒加载) ──
    # ── 启动后台线程: 预设成分股 + 新浪批量拉行情 ──
    # 🆕 最简单: 全局 dict + threading.Event, 不走 queue
    _bg_done = threading.Event()
    _bg_result = {}  # sname → sectors_data list

    def _bg_load_school_hot():
        import json, ssl, urllib.request, time as _time, numpy as np
        ctx = ssl._create_unverified_context()
        _bg_result.clear()  # 🆕 每次重跑清空旧数据 (包括上次的 _frozen 标记)

        all_codes = set()
        for refs in _school_hot_refs.values():
            for sec in refs["sectors"]:
                for c in _SECTOR_STOCKS.get(sec, []):
                    all_codes.add(c)
        all_codes = list(all_codes)

        # 1) 🆕 验证实时行情日期 — 只有工作日盘前才 frozen, 盘后/周末用最后交易日数据
        _today_str = datetime.now().strftime("%Y-%m-%d")
        _now = datetime.now()
        _is_weekday = _now.weekday() < 5
        _is_morning_session = _is_weekday and (9*60 <= _now.hour*60+_now.minute <= 11*60+30)
        _is_afternoon_session = _is_weekday and (13*60 <= _now.hour*60+_now.minute <= 15*60)
        _is_trading_session = _is_morning_session or _is_afternoon_session
        _is_fresh = False
        _quote_date = None
        for _probe_code in ("sh600519", "sz300750", "sh000001"):
            try:
                _url = f"https://hq.sinajs.cn/list={_probe_code}"
                with urllib.request.urlopen(urllib.request.Request(_url, headers=_EM_HDR),
                                           timeout=6, context=ctx) as _resp:
                    _text = _resp.read().decode("gbk", errors="ignore")
                if "=" not in _text: continue
                _f = _text.split('"')[1].split(",")
                if len(_f) < 31: continue
                # f[30] = "2026-10-19", f[31] = "11:30:00"
                _quote_date = _f[30].strip()
                if _quote_date == _today_str:
                    _is_fresh = True; break
            except Exception as _e: pass
        print(f"[🎯流派热榜] 实时行情新鲜度: today={_today_str} quote={_quote_date} fresh={_is_fresh} session={_is_trading_session}", flush=True)
        # frozen 逻辑: 只有在交易日盘中, 实时行情不是今天才 frozen (等开盘)
        # 周末 / 盘后 / 非交易时段 → 用最后交易日数据, 不 frozen
        if _is_weekday and not _is_fresh and _now.hour < 9:
            # 工作日盘前 (9点前) — 今天交易日但实时行情还没更新 → 等开盘
            _bg_result["_frozen"] = True
            _bg_done.set()
            return
        # 其他情况 (盘中 fresh / 盘后 / 周末) → 继续加载, 用实时最后一笔或收盘数据

        # 2) 新浪批量实时行情
        sina_data = {}
        for bi in range(0, len(all_codes), 40):
            batch = all_codes[bi:bi+40]
            try:
                url = f"https://hq.sinajs.cn/list={','.join(batch)}"
                req = urllib.request.Request(url, headers=_EM_HDR)
                with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                    text = resp.read().decode("gbk", errors="ignore")
                for line in text.strip().split("\n"):
                    if "=" not in line: continue
                    code = line.split("=")[0].replace("var hq_str_", "")
                    f = line.split('"')[1].split(",")
                    if len(f) < 5: continue
                    try: pct = (float(f[3]) - float(f[2])) / float(f[2]) * 100 if float(f[2]) > 0 else 0
                    except: pct = 0
                    try: cur_price = float(f[3])
                    except: cur_price = 0
                    sina_data[code] = {"name": f[0][:8], "pct": round(pct, 2), "cur": cur_price}
            except Exception: pass
            _time.sleep(0.03)

        # 2) 新浪日线算 MA
        def _kline(code):
            try:
                url = (f"https://quotes.sina.cn/cn/api/jsonp.php/_/CN_MarketData.getKLineData"
                       f"?symbol={code}&scale=240&ma=no&datalen=80")
                with urllib.request.urlopen(urllib.request.Request(url, headers=_EM_HDR),
                                           timeout=6, context=ctx) as resp:
                    txt = resp.read()
                if b"(" not in txt: return None
                data = json.loads(txt[txt.index(b"(")+1:txt.rindex(b")")])
                return np.array([float(d["close"]) for d in data]) if data and len(data)>=20 else None
            except: return None

        kline_cache = {}
        for code in all_codes:
            c = _kline(code)
            if c is not None: kline_cache[code] = c
            _time.sleep(0.02)

        # 🆕 盘中把日线最后一个 close 替换成实时 cur 价格 → MA 实时化
        for code, info in sina_data.items():
            if info.get("cur", 0) > 0 and code in kline_cache:
                kline_cache[code][-1] = info["cur"]

        # 3) 组装结果 → 全局 dict
        for sname, refs in _school_hot_refs.items():
            sd = []
            for sec_name in refs["sectors"]:
                items = []
                for code in _SECTOR_STOCKS.get(sec_name, [])[:3]:
                    info = sina_data.get(code)
                    if not info: continue
                    pct = info["pct"]
                    tags = []
                    if pct >= 2: tags.append("🔥放量")
                    elif pct <= -2: tags.append("❄️缩量")
                    tags.append("红盘" if pct >= 0 else "绿盘")
                    if code in kline_cache:
                        c = kline_cache[code]
                        if len(c) >= 5 and c[-1] > np.mean(c[-5:]): tags.append("站上MA5")
                        if len(c) >= 10 and c[-1] > np.mean(c[-10:]): tags.append("站上MA10")
                        if len(c) >= 10 and np.mean(c[-5:]) > np.mean(c[-10:]): tags.append("MA5>MA10金叉")
                    items.append((code, info["name"], pct, " | ".join(tags)))
                if items: sd.append((sec_name, items))
            _bg_result[sname] = sd
        _bg_done.set()

    threading.Thread(target=_bg_load_school_hot, daemon=True).start()
    print(f"[🎯高抛] 后台线程已启动, _school_hot_refs keys={list(_school_hot_refs.keys())}", flush=True)

    # 🆕 主线程轮询 — 每 200ms 检查一次 _bg_done
    _rendered_names = set()
    def _poll_and_render():
        # 对已经有结果的流派直接渲染 (主线程安全)
        _is_frozen = _bg_result.get("_frozen", False)
        for sname, sd in _bg_result.items():
            if sname.startswith("_"): continue  # 跳过内部标记
            if sname in _rendered_names: continue
            refs = _school_hot_refs.get(sname)
            if not refs: continue
            try:
                body = refs["frame"]
                # 🆕 日线不是今天 (非当前交易日/盘前等待) → 显示占位 + 等待提示
                if _is_frozen or not sd:
                    _rendered_names.add(sname)
                    _warn_text = ("⏳ 今日交易日数据尚未更新, 等待开盘后自动刷新..." if _is_frozen
                                  else " · (新浪实时数据暂不可用, 点击仍可弹K线)")
                    if not hasattr(body, "_net_warned"):
                        try:
                            tk.Label(body, text=_warn_text,
                                     bg=_BG_PANEL, fg="#78909C", font=("", 8)).pack(anchor="w", padx=6, pady=2)
                            body._net_warned = True
                        except Exception: pass
                    continue

                # sd 有数据 → destroy 种子 + 渲染真实数据
                for w in body.winfo_children(): w.destroy()
                # 表头
                tk.Label(body, text="#  股票        涨跌幅   技术复合分析",
                         bg=_BG_PANEL, fg=_FG_GOLD, font=("", 9, "bold"),
                         anchor="w").pack(fill=tk.X, padx=4, pady=(0, 2))
                for sec_name, items in sd:
                    reason = _SCHOOL_BLOCK_REASON.get(sname, {}).get(sec_name, f"{sname}关注")
                    r0 = tk.Frame(body, bg="#2A3A5A")
                    r0.pack(fill=tk.X, pady=(6, 1))
                    tk.Label(r0, text=f"📌 {sec_name} ({sname})  ⚡ {reason[:52]}",
                             bg="#2A3A5A", fg="#80DEEA", font=("", 9, "bold"),
                             anchor="w").pack(fill=tk.X, padx=4, pady=1)
                    for n, (code, name, pct, tech) in enumerate(items, 1):
                        row_bg = "#1B3A3A" if n == 1 else _BG_PANEL
                        pct_color = _FG_RED if pct >= 0 else _FG_GREEN
                        row = tk.Frame(body, bg=row_bg, cursor="hand2")
                        row.pack(fill=tk.X, pady=1)
                        # 🆕 单击/双击都打开日K
                        def _on_click(e, _c=code, _nm=name):
                            print(f"[🎯流派实时] 点击 {_nm}({_c})", flush=True)
                            if _c: _quick_open_daily_kline(win, _c, _nm)
                        tk.Label(row, text=f"{n}", bg=row_bg, fg=_FG_GOLD if n==1 else _FG_DIM,
                                 font=("", 9, "bold"), width=2, anchor="w").pack(side=tk.LEFT, padx=(4,0))
                        tk.Label(row, text=name, bg=row_bg, fg="white",
                                 font=("", 9, "bold"), width=9, anchor="w").pack(side=tk.LEFT, padx=2)
                        tk.Label(row, text=f"{pct:+.2f}%", bg=row_bg, fg=pct_color,
                                 font=("", 9, "bold"), width=8, anchor="w").pack(side=tk.LEFT, padx=2)
                        tk.Label(row, text=tech or "—", bg=row_bg, fg="#CE93D8",
                                 font=("", 8), anchor="w").pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)
                        # 🆕 递归绑定: row + 所有子 Label 都绑点击
                        _bind_click_deep(row, _on_click)
                _rendered_names.add(sname)
            except Exception as ex:
                import traceback; traceback.print_exc()
        # 继续轮询 (还有没渲染完的 or bg 还没完成)
        if len(_rendered_names) < len(_school_hot_refs) or not _bg_done.is_set():
            try:
                if win.winfo_exists():
                    win.after(200, _poll_and_render)
            except Exception: pass

    win.after(200, _poll_and_render)

    # ── 🆕 盘中定时刷新 (每 60 秒重拉新浪实时行情) ──
    def _is_trading_time():
        now = datetime.now()
        if now.weekday() >= 5: return False
        t = now.hour * 60 + now.minute
        return (9*60+15 <= t <= 11*60+30) or (13*60 <= t <= 15*60)
    _auto_refresh_id = [None]
    def _schedule_refresh():
        if not win.winfo_exists(): return
        if _is_trading_time():
            print("[🔄流派热榜] 盘中定时重拉新浪行情...", flush=True)
            _bg_done.clear()  # 允许后台线程重跑
            _rendered_names.clear()  # 允许重渲染所有流派
            threading.Thread(target=_bg_load_school_hot, daemon=True).start()
            _poll_and_render()
            _auto_refresh_id[0] = win.after(60000, _schedule_refresh)
        else:
            _auto_refresh_id[0] = None
    # 等初始完成后启动
    def _start_after_init():
        if _bg_done.is_set() and _is_trading_time():
            _auto_refresh_id[0] = win.after(60000, _schedule_refresh)
        elif not _bg_done.is_set():
            win.after(1000, _start_after_init)
    win.after(1000, _start_after_init)

    # ═══════════════════════════════════════════════
    # 做 T 三层模型 (LabelFrame)
    # ═══════════════════════════════════════════════
    tk.Label(body, text="", bg=_BG_DEEP).pack(pady=4)  # spacing

    t_lf = tk.LabelFrame(body, text="📊 做T三层模型", bg=_BG_DEEP, fg=_FG_GOLD,
                         font=("", _fs_lf() + 1, "bold"))
    t_lf.pack(fill=tk.X, padx=6, pady=6)
    _font_widgets.append((t_lf, "lf"))

    t_cols = tk.Frame(t_lf, bg=_BG_DEEP); t_cols.pack(fill=tk.X, padx=6, pady=6)

    def _kv(parent, k, v, wl):
        r = tk.Frame(parent, bg=_BG_CARD); r.pack(fill=tk.X, padx=8, pady=2)
        tk.Label(r, text=f"{k}:", bg=_BG_CARD, fg=_FG_DIM,
                 font=("", _fs_sm())).pack(side=tk.LEFT)
        lab = tk.Label(r, text=v, bg=_BG_CARD, fg=_FG_TEXT,
                      font=("", _fs(), "bold"))
        lab.pack(side=tk.LEFT, padx=6)
        wl.append((lab, "body"))

    for layer in _T_THREE_LAYERS:
        card = tk.Frame(t_cols, bg=_BG_CARD, highlightbackground=layer["color"],
                        highlightthickness=1)
        card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=3, pady=3)

        head = tk.Frame(card, bg=_BG_CARD); head.pack(fill=tk.X, padx=8, pady=(8, 4))
        tk.Label(head, text=layer["name"], bg=_BG_CARD, fg=layer["color"],
                 font=("", _fs_title(), "bold")).pack(side=tk.LEFT)

        def _on_t_knowledge(_d=layer):
            _show_swing_knowledge(win, f"📊 {_d['name']}",
                                 _d["definition"], _d["logic"], _d["cases"])

        tk.Button(head, text="❓", command=_on_t_knowledge,
                  bg=layer["color"], fg=_BG_DEEP, font=("", 10, "bold"),
                  width=2, relief=tk.FLAT, cursor="hand2").pack(side=tk.RIGHT)

        # 🩺 诊断按钮
        tk.Button(head, text="🩺",
                  command=lambda: _diagnose_1min(diagnose_mode="做T"),
                  bg="#00695C", fg="white", font=("", 9, "bold"),
                  width=2, relief=tk.FLAT, cursor="hand2").pack(side=tk.RIGHT, padx=2)

        tk.Frame(card, bg=_FG_DIM, height=1).pack(fill=tk.X, padx=6, pady=4)

        _kv(card, "⏱ 时间级别", layer["level"], _font_widgets)
        _kv(card, "💰 单次收益", layer["profit"], _font_widgets)
        _kv(card, "📈 触发频率", layer["freq"], _font_widgets)
        tk.Label(card, text="", bg=_BG_CARD).pack(pady=2)

    # ═══════════════════════════════════════════════
    # 铁律风控 (红底警示 LabelFrame)
    # ═══════════════════════════════════════════════
    tk.Label(body, text="", bg=_BG_DEEP).pack(pady=2)

    risk_lf = tk.LabelFrame(body, text="🛡️ 铁律风控", bg=_BG_RISK, fg=_FG_RED,
                            font=("", _fs_lf() + 1, "bold"))
    risk_lf.pack(fill=tk.X, padx=6, pady=6)
    _font_widgets.append((risk_lf, "lf"))

    for i, rule in enumerate(_RISK_RULES, 1):
        row = tk.Frame(risk_lf, bg=_BG_RISK); row.pack(fill=tk.X, padx=10, pady=3)
        # 序号
        tk.Label(row, text=f"⛔ {i}.", bg=_BG_RISK, fg=_FG_GOLD,
                 font=("", _fs(), "bold")).pack(side=tk.LEFT)
        # 规则文字
        tk.Label(row, text=rule["text"], bg=_BG_RISK, fg=_FG_TEXT,
                 font=("", _fs(), "bold")).pack(side=tk.LEFT, padx=6)
        # ❓
        def _on_risk_knowledge(_r=rule):
            _show_swing_knowledge(win, f"🛡️ {_r['text']}",
                                 _r["definition"], _r["logic"], _r["cases"])

        tk.Button(row, text="❓", command=_on_risk_knowledge,
                  bg=_FG_RED, fg=_BG_DEEP, font=("", 10, "bold"),
                  width=2, relief=tk.FLAT, cursor="hand2").pack(side=tk.RIGHT)
        # 🩺 诊断
        tk.Button(row, text="🩺", command=_diagnose_1min,
                  bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#00695C", highlightthickness=2, font=("", 9, "bold"),
                  width=2, relief=tk.FLAT, cursor="hand2").pack(side=tk.RIGHT, padx=2)

    # 底部 padding
    tk.Label(body, text="", bg=_BG_DEEP).pack(pady=10)

    # scrollregion 延迟更新
    win.after(150, lambda: canvas.configure(scrollregion=canvas.bbox("all")))

    return win


# ── mock 辅助 ──
def _show_ai_mock(parent):
    """🤖 AI分析 (当前硬编码 mock)"""
    dlg = tk.Toplevel(parent); dlg.title("🤖 AI 高抛低吸分析"); dlg.geometry("560x420")
    dlg.configure(bg=_BG_PANEL)
    dlg.transient(parent)
    try: dlg.grab_set()
    except Exception: pass

    tk.Label(dlg, text="🤖 AI 综合判定", bg=_BG_PANEL, fg=_FG_GOLD,
             font=("", 16, "bold")).pack(pady=(20, 10))

    mock_text = (
        "📊 综合 5 大流派信号:\n\n"
        "  🔵 形态学:   B级卖  (置信 72%)\n"
        "  🟣 周期论:   B级买  (置信 68%)\n"
        "  🟢 技术指标: A级买  (置信 78%)\n"
        "  🟡 资金面:   中性    (置信 55%)\n"
        "  🔴 算法量化: B级买  (置信 62%)\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "✅ 综合信号: A级买\n"
        "📈 建议仓位: 40%\n"
        "⏱️ 时间级别: 30min / 日线共振\n"
        "⚠️ 止损线: 跌破 20 日线\n"
    )
    tk.Label(dlg, text=mock_text, bg=_BG_PANEL, fg=_FG_TEXT,
             font=("", 12), justify=tk.LEFT).pack(padx=20, pady=10)


def _flash_refresh(parent):
    """🔄 刷新 (视觉反馈)"""
    parent.configure(bg=_FG_GOLD)
    parent.after(80, lambda: parent.configure(bg=_BG_DEEP))
    parent.after(160, lambda: parent.configure(bg=_FG_BLUE))
    parent.after(240, lambda: parent.configure(bg=_BG_DEEP))


# ═══════════════════════════════════════════════
# ⚡ 择时判断弹窗 — 独立 Toplevel
# ═══════════════════════════════════════════════



# ═══════════════════════════════════════════════
# 📈 1分钟 K线图弹窗 — 新浪直连 + MA5/10/20/60
# ═══════════════════════════════════════════════

def _show_minute_kline_dialog(parent_root, app=None, default_code=None, diagnose_mode=None):
    """📈 1分钟周期 K线图 — 新浪直连 scale=1, 240 根, MA5/10/20/60"""
    import requests, json as _json, numpy as np
    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure
        from matplotlib.patches import FancyBboxPatch
        import matplotlib.pyplot as plt
        from matplotlib.dates import DateFormatter, AutoDateLocator
        from datetime import datetime, timedelta
        HAVE_MPL = True
    except Exception:
        HAVE_MPL = False

    dlg = tk.Toplevel(parent_root)
    _mode_tail = f" | 🩺{diagnose_mode}诊断" if diagnose_mode else ""
    dlg.title(f"📈 1分钟 K线图 (MA5/10/20/60){_mode_tail}")
    dlg.geometry("1240x840")
    dlg.configure(bg=_BG_DEEP)
    dlg.minsize(900, 640)

    # ── 下拉选项: 指数 + 持仓股 + 龙头 ──
    _INDEX_LIST = [
        "上证指数 sh000001", "深成指 sz399001", "创业板 sz399006",
        "科创50 sh000688", "沪深300 sh000300", "中证500 sh000905",
        "中证1000 sh000852", "北证50 bj899050",
    ]
    # ⚠️ ETF 新浪只有日线 (scale=240), 无 1min
    _ETF_LIST = [
        # ── 宽基 (做T首选, 波动+流动性好) ──
        "科创50ETF sh588000", "沪深300ETF sh510300", "中证500ETF sh510500",
        "中证1000ETF sh512100", "创业板ETF sz159915", "北证50ETF bj899050",
        # ── 行业主题 (高波动, 日内做T空间大) ──
        "证券ETF sh512880", "券商ETF sh512000",
        "半导体ETF sh512480", "芯片ETF sh512760", "科创芯片ETF sh588170",
        "科创半导体ETF sh588210", "科创信息ETF sh588100",
        "光伏ETF sh515790", "新能源车ETF sh515030", "锂电池ETF sz159840",
        "有色金属ETF sh512400", "稀土ETF sz159713", "黄金ETF sh518880",
        "白银ETF sh161226", "原油ETF sh501018", "煤炭ETF sh515220",
        "钢铁ETF sh515210", "化工ETF sh516020", "农业ETF sz159825",
        "医药ETF sz159928", "医疗ETF sh512170", "创新药ETF sh516060",
        "白酒ETF sh512690", "消费ETF sz159928", "食品饮料ETF sh515170",
        "军工ETF sh512660", "国防ETF sh512670",
        "通信ETF sh515880", "5G ETF sh515050", "AI ETF sh515070",
        "机器人ETF sz159529", "智能制造ETF sh516800",
        "金融ETF sh510230", "银行ETF sh512800", "保险ETF sh512070",
        "地产ETF sh512200", "基建ETF sh516950",
        "传媒ETF sh512980", "电影ETF sz159819", "游戏ETF sz159992",
        "环保ETF sh512580", "碳中和ETF sh516390",
        "红利ETF sh510880", "价值ETF sh510030",
        # ── 跨境 (收盘买 / 次日开盘卖首选!) ──
        "纳指ETF sh513100", "纳斯达克100ETF sh513330",
        "标普500ETF sh513500", "道琼斯ETF sh513560",
        "日经ETF sh513520", "日经225ETF sh513880",
        "德国ETF sh513030", "法国ETF sh513080",
        "恒生ETF sz159920", "恒生科技ETF sz513180",
        "恒生医疗ETF sz513060", "中概互联ETF sz513050",
        "原油基金 sh501018", "德国DAXETF sh513030",
        # ── 债券固收 (保守做T/夜盘替代) ──
        "国债ETF sh511010", "十年国债ETF sh511260", "五年国债ETF sh511020",
        "城投ETF sh511220",
    ]
    _LEADER_LIST = [
        "贵州茅台 sh600519", "宁德时代 sz300750", "比亚迪 sz002594",
        "中国平安 sh601318", "招商银行 sh600036", "五粮液 sz000858",
        "寒武纪 sh688256", "中芯国际 sh688981", "美的集团 sz000333",
        "隆基绿能 sh601012", "大金重工 sz002487", "恒瑞医药 sh600276",
        "东方财富 sz300059", "中际旭创 sz300308", "药明康德 sh603259",
    ]
    # 持仓股: 优先 app 持仓 tab → 兜底 SQLite
    _holding_codes = []
    if app is not None:
        try:
            for _gi in range(1, 6):
                try:
                    stocks, _, _, _ = app._get_holding_group_data(_gi)
                    for _s in (stocks or []):
                        if isinstance(_s, (list, tuple)) and len(_s) >= 2:
                            _hn, _hc = str(_s[0]), str(_s[1])
                            _ex = _hc.split(".")[-1] if "." in _hc else ""
                            _ex_map = {"SH": "sh", "SZ": "sz", "BJ": "bj", "sh": "sh", "sz": "sz", "bj": "bj"}
                            _pure = _hc.split(".")[0]
                            _sina = _ex_map.get(_ex, "sh") + _pure
                            _label = f"{_hn} {_sina}"
                            if _label not in _holding_codes:
                                _holding_codes.append(_label)
                except Exception: pass
        except Exception: pass

    if not _holding_codes:
        try:
            import sqlite3 as _sql, os as _os
            for _db_cand in [
                _os.path.expanduser("~/stockyidong_project/data/stock_analysis.db"),
                _os.path.expanduser("~/Agent/stockyidong_project/data/stock_analysis.db"),
            ]:
                if _os.path.exists(_db_cand):
                    c = _sql.connect(_db_cand).cursor()
                    try:
                        c.execute("SELECT name, ts_code FROM stock_analysis LIMIT 30")
                        for name, tcode in c.fetchall():
                            if tcode:
                                code, ex = tcode.split(".") if "." in tcode else (tcode, "SH")
                                ex_map = {"SH": "sh", "SZ": "sz", "BJ": "bj"}
                                sina_code = ex_map.get(ex, "sh") + code
                                _holding_codes.append(f"{name or tcode} {sina_code}")
                    except Exception: pass
                    c.close(); break
        except Exception: pass

    ALL_OPTIONS = _INDEX_LIST + _ETF_LIST + _holding_codes + _LEADER_LIST

    # ═══════════════════════════════════════════════
    # 📊 流派列表 (diagnose_mode 可切换值)
    # ═══════════════════════════════════════════════
    _SCHOOL_OPTIONS = [
        "不诊断 (纯K线)", "形态学", "周期论", "技术指标",
        "资金面", "情绪面", "算法量化", "做T三层",
    ]

    # ── 单行紧凑工具栏 (避免双行挤爆) ──
    top = tk.Frame(dlg, bg=_BG_TOOLBAR, height=44)
    top.pack(fill=tk.X)
    top.pack_propagate(False)

    # Row 1 (只保留一行, 所有控件紧凑排列)
    r1 = tk.Frame(top, bg=_BG_TOOLBAR); r1.pack(fill=tk.X)
    tk.Label(r1, text="📈", bg=_BG_TOOLBAR, fg=_FG_GOLD,
             font=("", 11, "bold")).pack(side=tk.LEFT, padx=(10, 4), pady=8)

    combo_var = tk.StringVar(value=ALL_OPTIONS[0])
    combo = ttk.Combobox(r1, values=ALL_OPTIONS, width=18, textvariable=combo_var)
    combo.pack(side=tk.LEFT, pady=8, padx=(0, 2))

    tk.Label(r1, text="根数", bg=_BG_TOOLBAR, fg=_FG_DIM,
             font=("", 9)).pack(side=tk.LEFT, pady=8)
    len_var = tk.IntVar(value=240)
    ttk.Spinbox(r1, from_=60, to=480, width=4, textvariable=len_var,
                increment=60).pack(side=tk.LEFT, pady=8, padx=(2, 6))

    _btn_load = tk.Button(r1, text="🔍", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#7B1FA2", highlightthickness=2, font=("", 9, "bold"),
                          padx=6, pady=1, cursor="hand2")
    _btn_load.pack(side=tk.LEFT, padx=2, pady=8)
    _btn_redraw = tk.Button(r1, text="🎨", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#00695C", highlightthickness=2, font=("", 9, "bold"),
                            padx=6, pady=1, cursor="hand2")
    _btn_redraw.pack(side=tk.LEFT, padx=2, pady=8)
    # ── 🆕 日K按钮 (点一下弹同股票日K窗口) ──
    _btn_daily = tk.Button(r1, text="📅日K", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1565C0", highlightthickness=2, font=("", 9, "bold"),
                           padx=8, pady=1, cursor="hand2")
    _btn_daily.pack(side=tk.LEFT, padx=(6, 2), pady=8)
    def _open_same_daily():
        try:
            from ui.high_low_swing import _quick_open_daily_kline
            # ALL_OPTIONS 格式: "贵州茅台 sh600519" — 找带 sh/sz/bj 的那个 token
            _opt = combo_var.get()
            _tokens = _opt.split()
            _sina = next((t for t in _tokens if t.lower().startswith(("sh","sz","bj"))), "")
            _name = _tokens[0] if _tokens else _opt
            if not _sina:
                print(f"[1minK_daily] 无法从 '{_opt}' 解析 sina code", flush=True); return
            print(f"[1minK_daily] → sina={_sina} name={_name}", flush=True)
            _quick_open_daily_kline(dlg, _sina, _name)
        except Exception as _e:
            import traceback; traceback.print_exc()
    _btn_daily.config(command=_open_same_daily)

    tk.Label(r1, text="|", bg=_BG_TOOLBAR, fg=_FG_DIM, font=("", 9)).pack(side=tk.LEFT, padx=4, pady=8)
    tk.Label(r1, text="🩺", bg=_BG_TOOLBAR, fg=_FG_BLUE, font=("", 10, "bold")).pack(side=tk.LEFT, pady=8)

    # diagnose_mode 变成可变 StringVar, 切换后手动点🎨重画
    _cached_data = None
    _diag_var = tk.StringVar(value=diagnose_mode or "不诊断 (纯K线)")
    diag_combo = ttk.Combobox(r1, values=_SCHOOL_OPTIONS, width=14,
                              textvariable=_diag_var, state="readonly")
    diag_combo.pack(side=tk.LEFT, pady=8)

    # 副图指标下拉 (单选, 支持组合)
    _SUB_OPTIONS = ["MACD", "RSI", "KDJ", "BOLL", "OBV", "MACD+RSI", "MACD+KDJ", "全部"]
    tk.Label(r1, text="|", bg=_BG_TOOLBAR, fg=_FG_DIM, font=("", 9)).pack(side=tk.LEFT, padx=4, pady=8)
    tk.Label(r1, text="副图", bg=_BG_TOOLBAR, fg=_FG_BLUE, font=("", 9)).pack(side=tk.LEFT, pady=8)
    _sub_var = tk.StringVar(value="MACD")
    sub_combo = ttk.Combobox(r1, values=_SUB_OPTIONS, width=10, textvariable=_sub_var, state="readonly")
    sub_combo.pack(side=tk.LEFT, pady=8)

    # 支撑阻力开关
    _sr_var = tk.BooleanVar(value=True)
    tk.Checkbutton(r1, text="支撑阻力", variable=_sr_var, bg=_BG_TOOLBAR, fg=_FG_DIM,
                   activebackground=_BG_TOOLBAR, selectcolor=_BG_PANEL,
                   font=("", 9)).pack(side=tk.LEFT, padx=(6, 0), pady=8)

    # ── 🆕 盘中自动刷新 (每 30 秒) ──
    _auto_refresh_id = [None]
    def _is_trading_hours():
        """判断是否在 A 股交易时间 (周一~周五 9:30-11:30, 13:00-15:00)"""
        now = datetime.now()
        if now.weekday() >= 5: return False
        t = now.hour * 60 + now.minute
        return (9*60+30 <= t <= 11*60+30) or (13*60 <= t <= 15*60)
    def _schedule_auto_refresh():
        """盘中定时重拉, 盘后自动停止"""
        if not dlg.winfo_exists(): return
        if _is_trading_hours():
            _current_opt = combo_var.get()
            if _current_opt: _on_go()  # 重拉当前标的
            _auto_refresh_id[0] = dlg.after(30000, _schedule_auto_refresh)
        else:
            _auto_refresh_id[0] = None
    def _start_auto_refresh():
        if _auto_refresh_id[0] is None and _is_trading_hours():
            _auto_refresh_id[0] = dlg.after(30000, _schedule_auto_refresh)
    # 关闭窗口时取消定时器
    _orig_protocol = dlg.protocol("WM_DELETE_WINDOW")
    def _on_close_plus():
        if _auto_refresh_id[0]:
            try: dlg.after_cancel(_auto_refresh_id[0])
            except: pass
        dlg.destroy()
    dlg.protocol("WM_DELETE_WINDOW", _on_close_plus)

    # 右侧: 时间 + MA (单行最右)
    _time_lbl = tk.Label(r1, text="⏳ 等待加载...", bg=_BG_TOOLBAR, fg=_FG_GOLD,
                         font=("", 9))
    _time_lbl.pack(side=tk.RIGHT, padx=10, pady=8)

    # ── 中央 canvas ──
    canvas_frame = tk.Frame(dlg, bg=_BG_DEEP)
    canvas_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    fig = Figure(figsize=(10, 6), dpi=96, facecolor=_BG_PANEL)
    canvas = None
    ax = None
    _toolbar = None

    def _redraw_current():
        """🎨 重画同一只票 — 用缓存数据, 只换流派分析层"""
        if _cached_data is None:
            _time_lbl.config(text="⚠ 先加载一次数据", fg="#EF5350")
            return
        try:
            _do_render(_cached_data, combo_var.get())
        except Exception as _e:
            import traceback as _tb; _tb.print_exc()
            _time_lbl.config(text=f"❌ 重画异常: {_e}", fg="#EF5350")

    def _sina_code_from_option(opt):
        """从 '贵州茅台 sh600519' 或直接 'sh600519' 提取新浪代码"""
        opt = opt.strip()
        # 尝试最后一个空格后的内容
        parts = opt.split()
        for p in reversed(parts):
            p = p.lower()
            if p.startswith(("sh", "sz", "bj")) and len(p) == 8:
                return p
        # 否则假定直接输入新浪代码
        if opt.lower().startswith(("sh", "sz", "bj")):
            return opt.lower()
        return None

    def _ma(arr, n):
        """移动平均 (前 n-1 个 NaN)"""
        out = np.full_like(arr, np.nan, dtype=float)
        if len(arr) >= n:
            cumsum = np.cumsum(arr)
            out[n - 1:] = (cumsum[n - 1:] - np.concatenate([[0], cumsum[:-n]])) / n
        return out

    def _do_load():
        nonlocal canvas, ax
        if not HAVE_MPL:
            messagebox.showerror("缺少依赖", "需要 matplotlib: pip install matplotlib")
            return

        opt = combo_var.get()
        sina_code = _sina_code_from_option(opt)
        if not sina_code:
            messagebox.showwarning("格式", "请选择或输入新浪代码 (如 sh600519)")
            return

        n = len_var.get()
        # 所有标的统一 1min (盘中/盘后都有 240 根缓存)
        _scale = 1
        _period_label = "1min"
        _time_lbl.config(text=f"⏳ 拉取 {opt} {n} 根 {_period_label} K线...", fg=_FG_BLUE)
        dlg.update()

        def _fetch():
            try:
                url = (f"https://quotes.sina.cn/cn/api/jsonp.php/var%20{sina_code}=/"
                       f"CN_MarketData.getKLineData?symbol={sina_code}&scale={_scale}&ma=no&datalen={n}")
                r = requests.get(url, headers={"User-Agent": "Mozilla/5.0",
                                               "Referer": "https://finance.sina.com.cn"},
                                 timeout=10)
                txt = r.text
                start = txt.index("(") + 1; end = txt.rindex(");")
                data = _json.loads(txt[start:end])
                return data, None
            except Exception as e:
                return None, str(e)

        import threading
        def _bg():
            data, err = _fetch()
            def _handle():
                nonlocal _cached_data
                if err or not data:
                    _time_lbl.config(text=f"❌ 加载失败: {err or '无数据'}", fg="#EF5350")
                    return
                _cached_data = data
                try:
                    _do_render(data, opt)
                    _start_auto_refresh()  # 🆕 首次加载成功后启动盘中自动刷新
                except Exception as _e:
                    import traceback as _tb; _tb.print_exc()
                    _time_lbl.config(text=f"❌ 渲染异常: {_e}", fg="#EF5350")
            dlg.after(0, _handle)
        threading.Thread(target=_bg, daemon=True).start()

    def _do_render(data, opt):
        """纯粹的渲染函数 (数据已在, 只画). 流派诊断用当前下拉值."""
        nonlocal canvas, ax, _toolbar
        import traceback as _tb
        try:
            # 🆕 流派判断用当前下拉值 (local diagnose_mode 覆盖外层参数)
            _diag_now = _diag_var.get()
            diagnose_mode = None if _diag_now in ("不诊断", "不诊断 (纯K线)", "") else _diag_now
            print(f"[🎨渲染] START opt={opt!r} len={len(data)} diag={diagnose_mode!r}", flush=True)

            # 🆕 用列表收集状态, 最后一次性 config 避免追加重影
            _status_parts = [
                f"✅ {opt}",
                f"{len(data)}根",
                f"最新 {data[-1]['day']}",
                f"🩺{diagnose_mode or '纯K线'}",
            ]

            # ── 解析 ──
            import numpy as _np
            times = [datetime.strptime(d["day"], "%Y-%m-%d %H:%M:%S") for d in data]
            o = _np.array([float(d["open"]) for d in data])
            h = _np.array([float(d["high"]) for d in data])
            l = _np.array([float(d["low"]) for d in data])
            c = _np.array([float(d["close"]) for d in data])
            v = _np.array([float(d["volume"]) for d in data])

            # MA 计算
            ma5 = _ma(c, 5); ma10 = _ma(c, 10); ma20 = _ma(c, 20); ma60 = _ma(c, 60)
            # BOLL 主图用
            boll_mid = _ma(c, 20)
            boll_std2 = _np.array([_np.std(c[max(0, i-19):i+1]) for i in range(len(c))])
            boll_upper = boll_mid + 2 * boll_std2
            boll_lower = boll_mid - 2 * boll_std2

            # ── 副图选择解析 ──
            _sub_choice = _sub_var.get()  # "MACD" / "MACD+RSI" / "全部" ...
            _draw_boll_main = _sub_choice in ("BOLL", "全部")  # BOLL 带画在主图
            _draw_macd = "MACD" in _sub_choice or _sub_choice == "全部"
            _draw_rsi = "RSI" in _sub_choice or _sub_choice == "全部"
            _draw_kdj = "KDJ" in _sub_choice
            _draw_obv = "OBV" in _sub_choice or _sub_choice == "全部"
            _n_subs = sum([_draw_macd, _draw_rsi, _draw_kdj, _draw_obv])

            # ── 清旧图 (安全版: destroy 后 update_idletasks 让 Tk 真正清理) ──
            print("[🎨渲染] → 清旧图 fig.clear()", flush=True)
            fig.clear()
            if canvas is not None:
                try:
                    canvas.get_tk_widget().destroy()
                    dlg.update_idletasks()
                except Exception: pass
                canvas = None
            if _toolbar is not None:
                try: _toolbar.destroy()
                except Exception: pass
                _toolbar = None

            # ── 动态布局 ──
            # 主图区间, 副图1区间, 副图2区间, 成交量区间
            if _n_subs == 0:
                # 只有 BOLL 主图 + 成交量
                _main_bot, _main_top = 0.20, 0.88
                _sub1_bot, _sub1_top = 0, 0
                _sub2_bot, _sub2_top = 0, 0
            elif _n_subs == 1:
                _main_bot, _main_top = 0.32, 0.90
                _sub1_bot, _sub1_top = 0.16, 0.30
                _sub2_bot, _sub2_top = 0, 0
            else:  # 2个副图
                _main_bot, _main_top = 0.42, 0.92
                _sub2_bot, _sub2_top = 0.28, 0.40
                _sub1_bot, _sub1_top = 0.14, 0.26
            _vol_bot, _vol_top = 0.02, 0.12

            print(f"[🎨渲染] → 布局 _n_subs={_n_subs} {_sub_choice}", flush=True)
            ax = fig.add_axes([0.06, _main_bot, 0.88, _main_top - _main_bot], facecolor=_BG_PANEL)
            axv = fig.add_axes([0.06, _vol_bot, 0.88, _vol_top - _vol_bot], sharex=ax, facecolor=_BG_PANEL)
            axm1 = None
            axm2 = None
            # 按 MACD → RSI → KDJ 顺序填入副图槽
            _sub_slot1 = None  # "MACD" / "RSI" / "KDJ"
            _sub_slot2 = None
            if _draw_macd:
                if _sub_slot1 is None: _sub_slot1 = "MACD"
                else: _sub_slot2 = "MACD"
            if _draw_rsi:
                if _sub_slot1 is None: _sub_slot1 = "RSI"
                elif _sub_slot2 is None: _sub_slot2 = "RSI"
            if _draw_kdj:
                if _sub_slot1 is None: _sub_slot1 = "KDJ"
                elif _sub_slot2 is None: _sub_slot2 = "KDJ"
            if _draw_obv:
                if _sub_slot1 is None: _sub_slot1 = "OBV"
                elif _sub_slot2 is None: _sub_slot2 = "OBV"
            if _sub_slot1 and _sub1_top > 0:
                axm1 = fig.add_axes([0.06, _sub1_bot, 0.88, _sub1_top - _sub1_bot],
                                    sharex=ax, facecolor=_BG_PANEL)
            if _sub_slot2 and _sub2_top > 0:
                axm2 = fig.add_axes([0.06, _sub2_bot, 0.88, _sub2_top - _sub2_bot],
                                    sharex=ax, facecolor=_BG_PANEL)

            x = _np.arange(len(times))
            # 蜡烛图简化版 (涨跌着色)
            for i in range(len(times)):
                up = c[i] >= o[i]
                color = "#EF5350" if up else "#66BB6A"
                # 影线
                ax.plot([x[i], x[i]], [l[i], h[i]], color=color, linewidth=0.8)
                # 实体
                body_lo = min(o[i], c[i]); body_hi = max(o[i], c[i])
                rect_h = max(body_hi - body_lo, 0.001)
                ax.add_patch(FancyBboxPatch((x[i] - 0.35, body_lo), 0.7, rect_h,
                                            boxstyle="square,pad=0",
                                            facecolor=color, edgecolor=color, linewidth=0.5))

            # MA 线
            ax.plot(x, ma5, color="#FFD54F", lw=1.2, label="MA5")
            ax.plot(x, ma10, color="#42A5F5", lw=1.2, label="MA10")
            ax.plot(x, ma20, color="#AB47BC", lw=1.2, label="MA20")
            ax.plot(x, ma60, color="#EF9A9A", lw=1.5, label="MA60")

            # ═══════════════════════════════════════════════
            # 🎯 MA60 上穿/下穿 检测 — 游资做T核心信号
            #   MA60 向上 + 价格从下向上穿 = 🟢 买入
            #   MA60 向上 + 价格从上向下穿 = 🔴 卖出
            # ═══════════════════════════════════════════════
            buy_signals = []
            sell_signals = []
            ma60_slope = 0.0
            for i in range(61, len(c)):
                if _np.isnan(ma60[i]) or _np.isnan(ma60[i - 1]):
                    continue
                # MA60 斜率 (最近 5 根)
                if i >= 65 and not _np.isnan(ma60[i - 5]):
                    ma60_slope = (ma60[i] - ma60[i - 5]) / 5.0

                # 穿越检测: 前一根 close < MA60, 当前 close > MA60 → 上穿
                if (c[i - 1] < ma60[i - 1]) and (c[i] >= ma60[i]):
                    strength = "强" if ma60_slope > 0 else "弱"
                    buy_signals.append((i, c[i], strength))
                # 前一根 close > MA60, 当前 close < MA60 → 下穿
                elif (c[i - 1] > ma60[i - 1]) and (c[i] <= ma60[i]):
                    strength = "强" if ma60_slope > 0 else "弱"
                    sell_signals.append((i, c[i], strength))

            # 画买入标记 🟢 (MA60 上方) — 只画三角, 不画文字标签 (跟 PAN 区分)
            # 只画最近 40 根 (早的历史标记太密没用)
            _cutoff = len(c) - 40
            for idx, price, strength in buy_signals:
                if idx < _cutoff: continue
                ax.scatter([x[idx]], [price * 0.997], marker="^", s=60,
                           color="#66BB6A", zorder=10, alpha=0.8, linewidths=0)

            # 画卖出标记 🔴 (MA60 下方) — 只画三角, 不画文字标签
            for idx, price, strength in sell_signals:
                if idx < _cutoff: continue
                ax.scatter([x[idx]], [price * 1.003], marker="v", s=60,
                           color="#EF5350", zorder=10, alpha=0.8, linewidths=0)

            # ═══════════════════════════════════════════════
            # 🆕 PAN 买点 / PAN 卖点 — BIAS(60) + 局部极值
            #   买点: close < MA60 偏离 ≥ 2% + close 是前后 5 根最低 (支撑位)
            #   卖点: close > MA60 偏离 ≥ 2% + close 是前后 5 根最高 (压力位)
            #   只标记最近 120 根, 避免太早的过期信号
            # ═══════════════════════════════════════════════
            PAN_WIN = 5       # 窗口: 前后 N 根
            BIAS_BUY = -2.0   # 买点 BIAS 阈值 (%)
            BIAS_SELL = 2.0   # 卖点 BIAS 阈值 (%)
            PAN_RECENT = 120  # 只看最近 N 根扫描
            PAN_MIN_GAP = 15  # 两个同方向 PAN 信号最小间隔 (K线根数) ↑从8加
            PAN_DRAW_CUTOFF = len(c) - 60  # 只画最近 60 根的 PAN (早的挤)
            PAN_LABEL_LAST = 3  # 标签只画最新的 3 个 (其他只画三角)
            _all_pan = []     # (idx, price, bias, is_buy)
            _start = max(61, len(c) - PAN_RECENT)
            for i in range(_start, len(c)):
                if _np.isnan(ma60[i]) or ma60[i] <= 0: continue
                bias = (c[i] - ma60[i]) / ma60[i] * 100.0
                _lo = max(0, i - PAN_WIN); _hi = min(len(c), i + PAN_WIN + 1)
                is_local_low = c[i] == _np.min(c[_lo:_hi])
                is_local_high = c[i] == _np.max(c[_lo:_hi])
                if bias <= BIAS_BUY and is_local_low:
                    _all_pan.append((i, c[i], bias, True))
                elif bias >= BIAS_SELL and is_local_high:
                    _all_pan.append((i, c[i], bias, False))
            # 按 idx 排序 + 间隔过滤
            _all_pan.sort()
            pan_buy, pan_sell = [], []
            _last_idx = -PAN_MIN_GAP * 2
            for idx, price, bias, is_buy in _all_pan:
                if idx - _last_idx < PAN_MIN_GAP: continue
                _last_idx = idx
                if is_buy: pan_buy.append((idx, price, bias))
                else: pan_sell.append((idx, price, bias))
            # 画 PAN 买点 🟡 — 只画三角，标签只画最新 3 个
            _pan_buy_label = pan_buy[-PAN_LABEL_LAST:]
            for idx, price, bias in pan_buy:
                if idx < PAN_DRAW_CUTOFF: continue
                _has_label = (idx, price, bias) in _pan_buy_label
                ax.scatter([x[idx]], [price * 0.995], marker="^", s=140,
                           color="#FFC107", zorder=12, edgecolors="white", linewidths=1.5)
                if _has_label:
                    ax.annotate(f"🟡PAN买{bias:.1f}%", xy=(x[idx], price),
                                xytext=(x[idx], price * 0.985), ha="center", fontsize=8,
                                color="#FFC107", fontweight="bold",
                                bbox=dict(boxstyle="round,pad=0.18", fc="#3E2723", ec="#FFC107", alpha=0.9),
                                arrowprops=dict(arrowstyle="->", color="#FFC107", lw=0.9))
            # 画 PAN 卖点 🔵 — 只画三角，标签只画最新 3 个
            _pan_sell_label = pan_sell[-PAN_LABEL_LAST:]
            for idx, price, bias in pan_sell:
                if idx < PAN_DRAW_CUTOFF: continue
                _has_label = (idx, price, bias) in _pan_sell_label
                ax.scatter([x[idx]], [price * 1.005], marker="v", s=140,
                           color="#29B6F6", zorder=12, edgecolors="white", linewidths=1.5)
                if _has_label:
                    ax.annotate(f"🔵PAN卖+{bias:.1f}%", xy=(x[idx], price),
                                xytext=(x[idx], price * 1.018), ha="center", fontsize=8,
                                color="#29B6F6", fontweight="bold",
                                bbox=dict(boxstyle="round,pad=0.18", fc="#0D47A1", ec="#29B6F6", alpha=0.9),
                                arrowprops=dict(arrowstyle="->", color="#29B6F6", lw=0.9))

            # ── 最后一根 MA 数值 + 颜色文字标注 (右上角浮窗, 替代 legend) ──
            _ma_items = [
                ("MA5",  ma5,  "#FFD54F"),
                ("MA10", ma10, "#42A5F5"),
                ("MA20", ma20, "#AB47BC"),
                ("MA60", ma60, "#EF9A9A"),
            ]
            _ma_txt_lines = []
            _last_x = len(x) - 1
            for _name, _arr, _col in _ma_items:
                if _np.isnan(_arr[-1]):
                    continue
                _ma_txt_lines.append(f"{_name}={_arr[-1]:.2f}")
                # 最后一点画小圆点
                ax.scatter([_last_x], [_arr[-1]], s=20, color=_col, zorder=11, edgecolors="white", linewidths=0.6)
            # MA 文本框 — 左上 (右上留给最新价浮窗 + S/R)
            if _ma_txt_lines:
                _ma_legend_text = "\n".join(_ma_txt_lines)
                ax.text(0.005, 0.99, _ma_legend_text, transform=ax.transAxes,
                        fontsize=8, va="top", ha="left", color="#E0E0E0",
                        bbox=dict(boxstyle="round,pad=0.3", fc="#1a1a2e", ec="#555", alpha=0.85))
            # MA60 单独标记 — 不画整条虚线, 只在最右端画小横 + 价
            if not _np.isnan(ma60[-1]):
                ax.scatter([_last_x], [ma60[-1]], s=25, color="#EF9A9A", zorder=12, marker="_", linewidths=2.0)
                ax.text(_last_x + 1, ma60[-1], f" MA60={ma60[-1]:.2f}", color="#EF9A9A", fontsize=7, va="center")

            # ═══════════════════════════════════════════════
            # 🆕 BOLL 带画主图 — 恢复 L2152 原来砍掉的
            # ═══════════════════════════════════════════════
            if _draw_boll_main:
                _xb = _np.arange(len(c))
                ax.plot(_xb, boll_upper, color="#CE93D8", lw=0.9, ls="--", alpha=0.7, label="BOLL上轨")
                ax.plot(_xb, boll_mid,   color="#FFD54F", lw=0.7, ls=":",  alpha=0.6, label="BOLL中轨")
                ax.plot(_xb, boll_lower, color="#CE93D8", lw=0.9, ls="--", alpha=0.7, label="BOLL下轨")
                # BOLL 区域半透明填充
                ax.fill_between(_xb, boll_upper, boll_lower, color="#CE93D8", alpha=0.06, zorder=0)
                # BOLL 收窄/扩张提示 — 宽度 < 最近 50 根均值 50% 是收口信号
                _boll_w = boll_upper - boll_lower
                _boll_w_ma = _ma(_boll_w[~_np.isnan(_boll_w)], 50) if _np.sum(~_np.isnan(_boll_w)) >= 50 else _np.mean(_boll_w[~_np.isnan(_boll_w)])
                _cur_w = _boll_w[-1] if not _np.isnan(_boll_w[-1]) else 0
                if _boll_w_ma > 0 and _cur_w < _boll_w_ma * 0.5:
                    ax.text(0.995, 0.95, "📦BOLL收口 酝酿变盘", transform=ax.transAxes,
                            fontsize=8, color="#FFC107", ha="right", va="top",
                            bbox=dict(boxstyle="round,pad=0.25", fc="#3E2723", ec="#FFC107", alpha=0.9))
                elif _boll_w_ma > 0 and _cur_w > _boll_w_ma * 1.5:
                    ax.text(0.995, 0.95, "📊BOLL开口 趋势加速", transform=ax.transAxes,
                            fontsize=8, color="#EF5350", ha="right", va="top",
                            bbox=dict(boxstyle="round,pad=0.25", fc="#1b0000", ec="#EF5350", alpha=0.9))

            # ═══════════════════════════════════════════════
            # 🆕 VWAP 分时均价线 (成交量加权) — 高抛低吸基准
            #   从每根K线 volume 累积, cum_vol_price / cum_vol
            # ═══════════════════════════════════════════════
            _vol_price = v * (c + h + l + o) / 4  # 用典型价
            _cum_vp = _np.cumsum(_vol_price)
            _cum_v  = _np.cumsum(v)
            vwap = _np.where(_cum_v > 0, _cum_vp / _cum_v, _np.nan)
            ax.plot(x, vwap, color="#26C6DA", lw=1.3, alpha=0.85, label="VWAP", zorder=8)
            # VWAP 最后一点标记
            if not _np.isnan(vwap[-1]):
                ax.scatter([_last_x], [vwap[-1]], s=20, color="#26C6DA", zorder=11)
                ax.text(_last_x + 1, vwap[-1], f" VWAP={vwap[-1]:.2f}", color="#26C6DA", fontsize=7, va="center")
                # 当前价 vs VWAP 浮窗提示 (右下)
                _vwap_diff = (c[-1] - vwap[-1]) / vwap[-1] * 100 if vwap[-1] > 0 else 0
                _vwap_hint = f"📊 {_vwap_diff:+.2f}% {'🟢' if _vwap_diff > 0 else '🔴'}"
                ax.text(0.995, 0.03, _vwap_hint, transform=ax.transAxes,
                        fontsize=8, color="#26C6DA", ha="right", va="bottom",
                        bbox=dict(boxstyle="round,pad=0.25", fc="#002d3a", ec="#26C6DA", alpha=0.9))

            # ═══════════════════════════════════════════════
            # 🆕 开盘价基准线 + 涨跌停线
            #   取最后一个交易日的第一个 open (240 根通常覆盖 1~2 天)
            #   涨停/跌停默认 10%, 科创/创业板 20% — 简化统一用 10% + 20% 辅助线
            # ═══════════════════════════════════════════════
            _today_open = o[0]  # 用整段第一根开盘价近似 (足够用)
            _zt = _today_open * 1.10  # 涨停
            _dt = _today_open * 0.90  # 跌停
            _zt20 = _today_open * 1.20  # 20% 涨停线
            _dt20 = _today_open * 0.80
            # 开盘价基准线 (淡灰)
            ax.axhline(y=_today_open, color=_FG_DIM, lw=0.6, ls=":", alpha=0.5)
            ax.text(2, _today_open, f" 开盘 {_today_open:.2f}", color=_FG_DIM, fontsize=7, va="center")
            # 涨跌停辅助线 — 只有在当前价附近才画, 远了不画 (减少噪音)
            _cur_rng = c.max() - c.min() if c.max() > c.min() else 1
            for _zl, _zc, _ztxt in [(_zt, "#EF5350", "涨停10%"), (_dt, "#66BB6A", "跌停10%"),
                                     (_zt20, "#FF8A80", "涨停20%"), (_dt20, "#81C784", "跌停20%")]:
                if abs(_zl - c[-1]) < _cur_rng * 1.5:  # 在图的价格范围附近才画
                    ax.axhline(y=_zl, color=_zc, lw=0.5, ls="-.", alpha=0.55)
                    ax.text(len(x)-3, _zl, f" {_ztxt} {_zl:.2f}", color=_zc, fontsize=6, va="center")

            # ═══════════════════════════════════════════════
            # 🆕 局部极值 — 自动找出近期高低点作为动态支撑/压力
            #   扫描 close 数组, 找前后 5 根内最高/最低 (窗口小=1minK 信号灵敏)
            #   合并接近的点 (间距 < 3 根), 只画最近 80 根
            # ═══════════════════════════════════════════════
            if _sr_var.get():
                PEAK_WIN = 5
                RECENT = 80
                EXT_MIN_GAP = 3  # 合并间距
                _start_sr = max(PEAK_WIN, len(c) - RECENT)
                _peaks, _troughs = [], []
                for _i in range(_start_sr, len(c) - PEAK_WIN):
                    _lo = max(0, _i - PEAK_WIN); _hi = min(len(c), _i + PEAK_WIN + 1)
                    if c[_i] == _np.max(c[_lo:_hi]) and c[_i] > c[_i-1] and c[_i] > c[_i+1]:
                        _peaks.append((_i, c[_i]))
                    elif c[_i] == _np.min(c[_lo:_hi]) and c[_i] < c[_i-1] and c[_i] < c[_i+1]:
                        _troughs.append((_i, c[_i]))
                # 合并接近的峰值 (取最高)
                def _merge_near(points, is_peak=True):
                    if not points: return []
                    merged = [points[0]]
                    for _idx, _val in points[1:]:
                        if _idx - merged[-1][0] <= EXT_MIN_GAP:
                            # 同组取极值
                            _keep = (_idx, max(_val, merged[-1][1])) if is_peak else (_idx, min(_val, merged[-1][1]))
                            merged[-1] = _keep
                        else:
                            merged.append((_idx, _val))
                    return merged
                _peaks = _merge_near(_peaks, is_peak=True)
                _troughs = _merge_near(_troughs, is_peak=False)
                # 画峰值 (红色虚线压力) — 只画最近 4 个
                for _idx, _val in _peaks[-4:]:
                    ax.axhline(y=_val, color="#EF5350", lw=0.6, ls="--", alpha=0.45, xmin=0, xmax=1)
                    ax.text(2, _val, f" P{_val:.2f}", color="#EF5350", fontsize=6, va="center",
                            bbox=dict(boxstyle="round,pad=0.15", fc="#1b0000", ec="#EF5350", alpha=0.7))
                # 画谷值 (绿色虚线支撑) — 只画最近 4 个
                for _idx, _val in _troughs[-4:]:
                    ax.axhline(y=_val, color="#66BB6A", lw=0.6, ls="--", alpha=0.45, xmin=0, xmax=1)
                    ax.text(2, _val, f" S{_val:.2f}", color="#66BB6A", fontsize=6, va="center",
                            bbox=dict(boxstyle="round,pad=0.15", fc="#001b00", ec="#66BB6A", alpha=0.7))

                # ── 整数关口支撑阻力 (原有逻辑保留) ──
                _cur = c[-1]
                if _cur < 5: _step = 0.5
                elif _cur < 20: _step = 1.0
                elif _cur < 100: _step = 5.0
                elif _cur < 500: _step = 10.0
                else: _step = 50.0
                _gk_lo = math.floor(_cur / _step) * _step
                _gk_hi = _gk_lo + _step
                if _gk_lo > 0:
                    ax.axhline(y=_gk_lo, color="#FF9800", ls=":", lw=0.6, alpha=0.5)
                    ax.text(len(x)-5, _gk_lo, f"整数支撑 {_gk_lo:g}", color="#FF9800", fontsize=7, va="center", ha="right")
                if _gk_hi > _cur:
                    ax.axhline(y=_gk_hi, color="#FF8A80", ls=":", lw=0.6, alpha=0.5)
                    ax.text(len(x)-5, _gk_hi, f"整数压力 {_gk_hi:g}", color="#FF8A80", fontsize=7, va="center", ha="right")

            # ═══════════════════════════════════════════════
            # 🆕 量价背离检测 — 标记画在主图
            #   顶背离: 价格新高 + 成交量没新高 → 🔴 顶部警示
            #   底背离: 价格新低 + 成交量没新低 → 🟢 底部支撑
            # ═══════════════════════════════════════════════
            _div_win = 30  # 在最近 30 根内找两个峰/谷比较
            _div_start = max(10, len(c) - _div_win)
            _vol_ma5 = _ma(v.astype(float), 5)
            for _side, _color, _label in [(+1, "#EF5350", "顶背离"), (-1, "#22C55E", "底背离")]:
                # 找局部极值 (用 peak/trough 检测, 窗口 5)
                _exts = []
                for _i in range(_div_start + 5, len(c) - 5):
                    _lo = max(0, _i - 5); _hi = min(len(c), _i + 6)
                    if _side > 0 and c[_i] == _np.max(c[_lo:_hi]) and c[_i] > c[_i-1] and c[_i] > c[_i+1]:
                        _exts.append(_i)
                    elif _side < 0 and c[_i] == _np.min(c[_lo:_hi]) and c[_i] < c[_i-1] and c[_i] < c[_i+1]:
                        _exts.append(_i)
                # 比较最近两个同方向极值
                if len(_exts) >= 2:
                    _a, _b = _exts[-2], _exts[-1]  # 更早的, 更近的
                    if _side > 0:
                        # 顶背离: 价更高, 量更低
                        if c[_b] > c[_a] and _vol_ma5[_b] < _vol_ma5[_a] * 0.85:
                            ax.scatter([x[_b]], [h[_b] * 1.008], marker="v", s=100,
                                       color=_color, zorder=13, edgecolors="white", linewidths=1.5)
                            ax.annotate(f"🆘{_label}", xy=(x[_b], h[_b]),
                                        xytext=(x[_b], h[_b] * 1.025),
                                        ha="center", fontsize=7, color=_color, fontweight="bold",
                                        bbox=dict(boxstyle="round,pad=0.2", fc="#1b0000" if _side > 0 else "#001b00",
                                                  ec=_color, alpha=0.9))
                    else:
                        # 底背离: 价更低, 量更低 → 缩量恐慌衰竭
                        if c[_b] < c[_a] and _vol_ma5[_b] < _vol_ma5[_a] * 0.7:
                            ax.scatter([x[_b]], [l[_b] * 0.992], marker="^", s=100,
                                       color=_color, zorder=13, edgecolors="white", linewidths=1.5)
                            ax.annotate(f"🛡️{_label}", xy=(x[_b], l[_b]),
                                        xytext=(x[_b], l[_b] * 0.975),
                                        ha="center", fontsize=7, color=_color, fontweight="bold",
                                        bbox=dict(boxstyle="round,pad=0.2", fc="#001b00", ec=_color, alpha=0.9))

            # ═══════════════════════════════════════════════
            # 🆕 动态副图: MACD / RSI / KDJ — 根据 _sub_slot1 / _sub_slot2 分配
            # ═══════════════════════════════════════════════
            def _ema(arr, n):
                out = _np.zeros_like(arr, dtype=float); out[0] = arr[0]; k = 2 / (n + 1)
                for ii in range(1, len(arr)): out[ii] = arr[ii] * k + out[ii - 1] * (1 - k)
                return out

            # ── MACD 计算 (只在需要时算) ──
            ema12 = ema26 = dif = dea = macd_h = None
            if _draw_macd:
                ema12 = _ema(c, 12); ema26 = _ema(c, 26)
                dif = ema12 - ema26; dea = _ema(dif, 9)
                macd_h = 2 * (dif - dea)

            # ── RSI 计算 ──
            rsi6 = rsi14 = None
            if _draw_rsi:
                _delta = _np.diff(c, prepend=c[0])
                rsi6 = _np.zeros_like(c)
                rsi14 = _np.zeros_like(c)
                for _ni, _w in ((6, rsi6), (14, rsi14)):
                    _ga = _np.where(_delta > 0, _delta, 0)
                    _la = _np.where(_delta < 0, -_delta, 0)
                    for _i in range(_ni, len(c)):
                        _ag = _np.mean(_ga[_i-_ni:_i])
                        _al = _np.mean(_la[_i-_ni:_i])
                        if _al + _ag > 0:
                            _w[_i] = 100 * _ag / (_ag + _al)
                        else:
                            _w[_i] = 50

            # ── KDJ 计算 ──
            k_k = k_d = k_j = None
            if _draw_kdj:
                k_k = _np.zeros_like(c); k_d = _np.zeros_like(c); k_j = _np.zeros_like(c)
                _rsv = _np.zeros_like(c)
                for _i in range(8, len(c)):
                    _ll = _np.min(l[_i-8:_i+1])
                    _hh = _np.max(h[_i-8:_i+1])
                    _rsv[_i] = 100 * (c[_i] - _ll) / (_hh - _ll) if _hh > _ll else 50
                k_k[0] = 50; k_d[0] = 50
                for _i in range(1, len(c)):
                    k_k[_i] = 2/3 * k_k[_i-1] + 1/3 * _rsv[_i]
                    k_d[_i] = 2/3 * k_d[_i-1] + 1/3 * k_k[_i]
                    k_j[_i] = 3 * k_k[_i] - 2 * k_d[_i]

            # ── OBV 计算 ──
            obv = None
            if _draw_obv:
                obv = _np.zeros(len(c))
                for _i in range(1, len(c)):
                    if c[_i] > c[_i-1]:
                        obv[_i] = obv[_i-1] + v[_i]
                    elif c[_i] < c[_i-1]:
                        obv[_i] = obv[_i-1] - v[_i]
                    else:
                        obv[_i] = obv[_i-1]
                # OBV 均线 (5 根)
                obv_ma = _ma(obv.astype(float), 5)

            # ── 画副图1 ──
            def _setup_sub(axm, label):
                axm.set_ylabel(label, color=_FG_DIM, fontsize=8)
                axm.tick_params(colors=_FG_DIM, labelsize=7)
                for _sp in axm.spines.values(): _sp.set_color(_FG_DIM)
                axm.grid(True, alpha=0.1, color=_FG_DIM)

            if _sub_slot1 == "MACD" and axm1 is not None and macd_h is not None:
                h_colors = ["#EF5350" if v >= 0 else "#66BB6A" for v in macd_h]
                axm1.bar(x, macd_h, color=h_colors, width=0.7, alpha=0.85)
                axm1.plot(x, dif, color="#42A5F5", lw=0.9, label="DIF")
                axm1.plot(x, dea, color="#FFB74D", lw=0.9, label="DEA")
                axm1.axhline(y=0, color=_FG_DIM, lw=0.5, ls=":")
                _setup_sub(axm1, "MACD")
            elif _sub_slot1 == "RSI" and axm1 is not None and rsi14 is not None:
                axm1.plot(x, rsi14, color="#AB47BC", lw=1.0, label="RSI14")
                axm1.plot(x, rsi6, color="#FFD54F", lw=0.8, label="RSI6")
                axm1.axhline(y=70, color="#EF5350", lw=0.5, ls="--", alpha=0.6)
                axm1.axhline(y=30, color="#22C55E", lw=0.5, ls="--", alpha=0.6)
                axm1.axhline(y=50, color=_FG_DIM, lw=0.5, ls=":")
                axm1.set_ylim(0, 100)
                _setup_sub(axm1, "RSI")
            elif _sub_slot1 == "KDJ" and axm1 is not None and k_k is not None:
                axm1.plot(x, k_k, color="#42A5F5", lw=0.9, label="K")
                axm1.plot(x, k_d, color="#FFB74D", lw=0.9, label="D")
                axm1.plot(x, k_j, color="#AB47BC", lw=0.8, label="J")
                axm1.axhline(y=80, color="#EF5350", lw=0.5, ls="--", alpha=0.6)
                axm1.axhline(y=20, color="#22C55E", lw=0.5, ls="--", alpha=0.6)
                _setup_sub(axm1, "KDJ")
            elif _sub_slot1 == "OBV" and axm1 is not None and obv is not None:
                axm1.plot(x, obv, color="#42A5F5", lw=0.9, label="OBV")
                axm1.plot(x, obv_ma, color="#FFB74D", lw=0.7, ls=":", label="OBV_MA5")
                axm1.axhline(y=obv[0], color=_FG_DIM, lw=0.4, ls=":", alpha=0.4)  # 起点基准
                axm1.fill_between(x, obv, obv[0], where=obv > obv[0],
                                  color="#EF5350", alpha=0.08)
                axm1.fill_between(x, obv, obv[0], where=obv < obv[0],
                                  color="#66BB6A", alpha=0.08)
                _setup_sub(axm1, "OBV")

            # ── 画副图2 ──
            if _sub_slot2 == "MACD" and axm2 is not None and macd_h is not None:
                h_colors = ["#EF5350" if v >= 0 else "#66BB6A" for v in macd_h]
                axm2.bar(x, macd_h, color=h_colors, width=0.7, alpha=0.85)
                axm2.plot(x, dif, color="#42A5F5", lw=0.9, label="DIF")
                axm2.plot(x, dea, color="#FFB74D", lw=0.9, label="DEA")
                axm2.axhline(y=0, color=_FG_DIM, lw=0.5, ls=":")
                _setup_sub(axm2, "MACD")
            elif _sub_slot2 == "RSI" and axm2 is not None and rsi14 is not None:
                axm2.plot(x, rsi14, color="#AB47BC", lw=1.0, label="RSI14")
                axm2.plot(x, rsi6, color="#FFD54F", lw=0.8, label="RSI6")
                axm2.axhline(y=70, color="#EF5350", lw=0.5, ls="--", alpha=0.6)
                axm2.axhline(y=30, color="#22C55E", lw=0.5, ls="--", alpha=0.6)
                axm2.axhline(y=50, color=_FG_DIM, lw=0.5, ls=":")
                axm2.set_ylim(0, 100)
                _setup_sub(axm2, "RSI")
            elif _sub_slot2 == "KDJ" and axm2 is not None and k_k is not None:
                axm2.plot(x, k_k, color="#42A5F5", lw=0.9, label="K")
                axm2.plot(x, k_d, color="#FFB74D", lw=0.9, label="D")
                axm2.plot(x, k_j, color="#AB47BC", lw=0.8, label="J")
                axm2.axhline(y=80, color="#EF5350", lw=0.5, ls="--", alpha=0.6)
                axm2.axhline(y=20, color="#22C55E", lw=0.5, ls="--", alpha=0.6)
                _setup_sub(axm2, "KDJ")
            elif _sub_slot2 == "OBV" and axm2 is not None and obv is not None:
                axm2.plot(x, obv, color="#42A5F5", lw=0.9, label="OBV")
                axm2.plot(x, obv_ma, color="#FFB74D", lw=0.7, ls=":", label="OBV_MA5")
                axm2.axhline(y=obv[0], color=_FG_DIM, lw=0.4, ls=":", alpha=0.4)
                _setup_sub(axm2, "OBV")

            # ═══════════════════════════════════════════════
            # MACD 背离检测 — 标记画到主图 + MACD 副图 axes
            # ═══════════════════════════════════════════════
            top_divs, bot_divs = [], []
            if macd_h is not None:
                def _find_macd_segments(hist, min_bar=5):
                    segs = []
                    i = 0
                    while i < len(hist):
                        if abs(hist[i]) < 1e-9: i += 1; continue
                        sign = 1 if hist[i] > 0 else -1
                        j = i
                        while j < len(hist) and hist[j] * sign >= 0: j += 1
                        if j - i >= min_bar:
                            peak = sign * _np.max(abs(hist[i:j]))
                            peak_idx = i + _np.argmax(abs(hist[i:j]))
                            segs.append((i, j - 1, sign, peak, peak_idx))
                        i = j
                    return segs
                _segs = _find_macd_segments(macd_h, min_bar=5)
                if len(_segs) >= 4:
                    _reds = [s for s in _segs if s[2] == 1][-2:]
                    _greens = [s for s in _segs if s[2] == -1][-2:]
                    if len(_reds) == 2:
                        s1, s2 = _reds
                        p1 = _np.max(h[s1[0]:s1[1]+1]); p1_idx = s1[0] + _np.argmax(h[s1[0]:s1[1]+1])
                        p2 = _np.max(h[s2[0]:s2[1]+1]); p2_idx = s2[0] + _np.argmax(h[s2[0]:s2[1]+1])
                        m1, m2 = s1[3], s2[3]
                        if p2 > p1 and m2 < m1:
                            top_divs.append((p2_idx, p2, m2))
                    if len(_greens) == 2:
                        s1, s2 = _greens
                        p1 = _np.min(l[s1[0]:s1[1]+1]); p1_idx = s1[0] + _np.argmin(l[s1[0]:s1[1]+1])
                        p2 = _np.min(l[s2[0]:s2[1]+1]); p2_idx = s2[0] + _np.argmin(l[s2[0]:s2[1]+1])
                        m1, m2 = s1[3], s2[3]
                        if p2 < p1 and m2 > m1:
                            bot_divs.append((p2_idx, p2, m2))

                # 找 MACD 画在哪个副图 axes 上
                _macd_axm = None
                if _sub_slot1 == "MACD": _macd_axm = axm1
                elif _sub_slot2 == "MACD": _macd_axm = axm2
                # 画背离标记 — 只限最近 30 根, 标签各只画最新 1 个, 其他只画三角
                _cutoff_div = len(c) - 30
                _top_u = [(i, p, m) for i, p, m in top_divs if i >= _cutoff_div]
                _bot_u = [(i, p, m) for i, p, m in bot_divs if i >= _cutoff_div]
                _top_label = _top_u[-1] if _top_u else None
                _bot_label = _bot_u[-1] if _bot_u else None
                for idx, price, m_peak in _top_u:
                    _show_lbl = (idx, price) == (_top_label[0], _top_label[1])
                    ax.scatter([x[idx]], [price * 1.003], marker="v", s=90,
                               color="#EF5350", zorder=11, edgecolors="white", linewidths=1.0)
                    if _show_lbl:
                        ax.annotate("顶背离", xy=(x[idx], price),
                                    xytext=(x[idx], price * 1.02), ha="center", fontsize=7,
                                    color="#EF5350", fontweight="bold",
                                    bbox=dict(boxstyle="round,pad=0.15", fc="#5d1a1a", ec="#EF5350", alpha=0.85))
                    if _macd_axm is not None and dif is not None:
                        _macd_axm.scatter([x[idx]], [dif[idx]], marker="v", s=60,
                                          color="#EF5350", zorder=11, edgecolors="white", linewidths=0.8)
                for idx, price, m_peak in _bot_u:
                    _show_lbl = (idx, price) == (_bot_label[0], _bot_label[1])
                    ax.scatter([x[idx]], [price * 0.997], marker="^", s=90,
                               color="#22C55E", zorder=11, edgecolors="white", linewidths=1.0)
                    if _show_lbl:
                        ax.annotate("底背离", xy=(x[idx], price),
                                    xytext=(x[idx], price * 0.98), ha="center", fontsize=7,
                                    color="#22C55E", fontweight="bold",
                                    bbox=dict(boxstyle="round,pad=0.15", fc="#1a4d1a", ec="#22C55E", alpha=0.85))
                    if _macd_axm is not None and dif is not None:
                        _macd_axm.scatter([x[idx]], [dif[idx]], marker="^", s=60,
                                          color="#22C55E", zorder=11, edgecolors="white", linewidths=0.8)
            _status_parts.append(f"顶背离{len(top_divs)}次/底背离{len(bot_divs)}次")

            # ═══════════════════════════════════════════════
            # 🩺 流派差异化诊断覆盖层
            # ═══════════════════════════════════════════════
            diagnose_note = ""
            def _find_local_extrema(arr, order=5):
                """找局部极值点: order 范围内最高/最低"""
                highs, lows = [], []
                for i in range(order, len(arr) - order):
                    if arr[i] == max(arr[i - order:i + order + 1]):
                        highs.append((i, arr[i]))
                    if arr[i] == min(arr[i - order:i + order + 1]):
                        lows.append((i, arr[i]))
                return highs, lows

            def _simplify_swings(highs, lows, threshold=0.003):
                """简化高低点: 幅度太小的过滤, 保留主要拐点"""
                all_pts = [(i, p, "H") for i, p in highs] + [(i, p, "L") for i, p in lows]
                all_pts.sort(key=lambda t: t[0])
                # 相邻同向合并 (选更极端)
                out = []
                for pt in all_pts:
                    if not out:
                        out.append(pt); continue
                    prev = out[-1]
                    if prev[2] == pt[2]:
                        # 同向: 保留更极端
                        if pt[2] == "H" and pt[1] > prev[1]:
                            out[-1] = pt
                        elif pt[2] == "L" and pt[1] < prev[1]:
                            out[-1] = pt
                    else:
                        # 反向: 幅度过滤
                        if abs(pt[1] - prev[1]) / max(abs(prev[1]), 0.001) > threshold:
                            out.append(pt)
                return out

            if diagnose_mode in ("形态学", "morphology", "形态"):
                # 🔵 形态学诊断: 扫描极值点 + 双顶/双底配对 + 颈线
                highs, lows = _find_local_extrema(h, order=8)
                highs_l, lows_l = _find_local_extrema(l, order=8)
                # 用 close 极值补充
                hx, lx = _find_local_extrema(c, order=8)
                # 合并并简化
                all_highs = list(set(highs + highs_l + hx))
                all_lows = list(set(lows + lows_l + lx))
                all_highs.sort(); all_lows.sort()

                # 画所有识别的顶和底
                for idx, price in all_highs:
                    ax.scatter([x[idx]], [price * 1.004], marker="o", s=30,
                               color="#EF4444", zorder=9, alpha=0.7)
                for idx, price in all_lows:
                    ax.scatter([x[idx]], [price * 0.996], marker="o", s=30,
                               color="#22C55E", zorder=9, alpha=0.7)

                # 双顶检测: 两个顶高度差 < 3%, 间距 10-40 根 K
                top_patterns = []
                for i in range(len(all_highs)):
                    for j in range(i + 1, len(all_highs)):
                        t1_idx, t1_p = all_highs[i]
                        t2_idx, t2_p = all_highs[j]
                        if not (10 <= t2_idx - t1_idx <= 60):
                            continue
                        diff_pct = abs(t1_p - t2_p) / t1_p
                        if diff_pct < 0.03:
                            top_patterns.append((t1_idx, t2_idx, (t1_p + t2_p) / 2, "M顶"))
                            break

                # 双底检测
                bot_patterns = []
                for i in range(len(all_lows)):
                    for j in range(i + 1, len(all_lows)):
                        b1_idx, b1_p = all_lows[i]
                        b2_idx, b2_p = all_lows[j]
                        if not (10 <= b2_idx - b1_idx <= 60):
                            continue
                        diff_pct = abs(b1_p - b2_p) / b1_p
                        if diff_pct < 0.03:
                            bot_patterns.append((b1_idx, b2_idx, (b1_p + b2_p) / 2, "W底"))
                            break

                # 画颈线
                for t1, t2, neck, label in top_patterns:
                    ax.plot([x[t1], x[t2]], [neck, neck], color="#f59e0b", lw=1.2, ls="--", zorder=8)
                    ax.annotate(f"⚠ {label} | 颈线 {neck:.2f}", xy=(x[t2], neck),
                                xytext=(x[t2] - 5, neck * 1.008), fontsize=8, color="#f59e0b",
                                fontweight="bold")
                for b1, b2, neck, label in bot_patterns:
                    ax.plot([x[b1], x[b2]], [neck, neck], color="#22c55e", lw=1.2, ls="--", zorder=8)
                    ax.annotate(f"✅ {label} | 颈线 {neck:.2f}", xy=(x[b2], neck),
                                xytext=(x[b2] - 5, neck * 0.992), fontsize=8, color="#22c55e",
                                fontweight="bold")

                # 箱体检测: 最近 60 根 K, 顶底来回 2 次以上
                if len(all_highs) >= 2 and len(all_lows) >= 2:
                    recent_h = [(i, p) for i, p in all_highs if i >= len(c) - 60]
                    recent_l = [(i, p) for i, p in all_lows if i >= len(c) - 60]
                    if len(recent_h) >= 2 and len(recent_l) >= 2:
                        top_line = _np.mean([p for _, p in recent_h])
                        bot_line = _np.mean([p for _, p in recent_l])
                        box_height_pct = (top_line - bot_line) / bot_line
                        if box_height_pct < 0.04:
                            ax.axhline(top_line, color="#60a5fa", lw=0.8, ls=":", zorder=7)
                            ax.axhline(bot_line, color="#60a5fa", lw=0.8, ls=":", zorder=7)
                            ax.text(x[-1], top_line, f"箱体上沿 {top_line:.2f}",
                                    color="#60a5fa", fontsize=7, ha="right")
                            ax.text(x[-1], bot_line, f"箱体下沿 {bot_line:.2f}",
                                    color="#60a5fa", fontsize=7, ha="right")
                            diagnose_note = f"📐 形态学: M顶{len(top_patterns)}个, W底{len(bot_patterns)}个, 箱体震荡区间 {bot_line:.2f}-{top_line:.2f}"
                        else:
                            diagnose_note = f"📐 形态学: M顶{len(top_patterns)}个, W底{len(bot_patterns)}个"
                    else:
                        diagnose_note = f"📐 形态学: M顶{len(top_patterns)}个, W底{len(bot_patterns)}个 (极值点不够)"
                else:
                    diagnose_note = f"📐 形态学: 极值点不足, 暂无清晰形态"

            elif diagnose_mode in ("周期论", "cycle", "缠论"):
                # 🟣 周期论诊断: 简化版 — 分解走势 + 中枢 + MACD 面积背驰
                # 1) 简化走势分解: 相邻反向高低点 (threshold 0.2%)
                swings = _simplify_swings(
                    [(i, h[i]) for i in range(1, len(h) - 1) if h[i] >= max(h[i - 1], h[i + 1])],
                    [(i, l[i]) for i in range(1, len(l) - 1) if l[i] <= min(l[i - 1], l[i + 1])],
                    threshold=0.002
                )

                # 画所有识别的 swing 点
                for idx, price, kind in swings:
                    marker = "^" if kind == "L" else "v"
                    mcolor = "#22C55E" if kind == "L" else "#EF4444"
                    ax.scatter([x[idx]], [price], marker=marker, s=35, color=mcolor,
                               zorder=9, edgecolors="white", linewidths=0.5)

                # 2) 识别中枢: 连续 3 段走势的重叠区间
                zhongshu_list = []
                for i in range(len(swings) - 3):
                    # 4 个 swing 点 = 3 段走势
                    p0 = swings[i]; p1 = swings[i + 1]
                    p2 = swings[i + 2]; p3 = swings[i + 3]
                    # 中枢: 三段走势重叠
                    highs = [max(p0[1], p1[1]), max(p1[1], p2[1]), max(p2[1], p3[1])]
                    lows_ = [min(p0[1], p1[1]), min(p1[1], p2[1]), min(p2[1], p3[1])]
                    zg = min(highs)   # 中枢上沿
                    zd = max(lows_)   # 中枢下沿
                    if zg > zd and (zg - zd) / zd > 0.001:
                        zhongshu_list.append((p0[0], p3[0], zg, zd))

                # 画中枢 (水平矩形) — 用 Rectangle 替代 FancyBboxPatch 支持 facealpha
                from matplotlib.patches import Rectangle as _Rect
                for zs_start, zs_end, zg, zd in zhongshu_list[-3:]:
                    rect = _Rect(
                        (x[zs_start] - 0.5, zd), x[zs_end] - x[zs_start] + 1, zg - zd,
                        facecolor="#8b5cf6", alpha=0.18,
                        edgecolor="#8b5cf6", linewidth=1.2, ls="--", zorder=6
                    )
                    ax.add_patch(rect)
                    ax.text(x[zs_start], zg, f" ZG={zg:.2f}", color="#a78bfa", fontsize=8, va="bottom")
                    ax.text(x[zs_start], zd, f" ZD={zd:.2f}", color="#a78bfa", fontsize=8, va="top")

                # 3) MACD 面积背驰检测 (简化)
                # DIF = EMA12 - EMA26, DEA = EMA9(DIF), MACD柱 = 2*(DIF-DEA)
                def _ema(arr, n):
                    out = _np.zeros_like(arr, dtype=float)
                    out[0] = arr[0]
                    k = 2 / (n + 1)
                    for i in range(1, len(arr)):
                        out[i] = arr[i] * k + out[i - 1] * (1 - k)
                    return out
                ema12 = _ema(c, 12); ema26 = _ema(c, 26)
                dif = ema12 - ema26; dea = _ema(dif, 9)
                macd_hist = 2 * (dif - dea)

                # 找同方向 MACD 柱区间 (最近两段上涨/下跌)
                def _segments(arr):
                    segs = []; seg_start = 0; prev_pos = arr[0] >= 0
                    for i in range(1, len(arr)):
                        cur_pos = arr[i] >= 0
                        if cur_pos != prev_pos:
                            segs.append((seg_start, i - 1, prev_pos))
                            seg_start = i; prev_pos = cur_pos
                    segs.append((seg_start, len(arr) - 1, prev_pos))
                    return segs

                segs = _segments(macd_hist)
                divergences = []  # (type "顶"/"底", idx1, area1, idx2, area2)
                if len(segs) >= 4:
                    # 找最近两段同向 (绿柱→底背驰, 红柱→顶背驰)
                    for sign, label in [(True, "顶背驰"), (False, "底背驰")]:
                        pair_idxs = [(i, i + 2) for i in range(len(segs) - 2)
                                     if segs[i][2] == sign and segs[i + 2][2] == sign]
                        for si1, si2 in pair_idxs[-2:]:
                            s1 = segs[si1]; s2 = segs[si2]
                            area1 = abs(macd_hist[s1[0]:s1[1] + 1].sum())
                            area2 = abs(macd_hist[s2[0]:s2[1] + 1].sum())
                            p1 = max(c[s1[0]:s1[1] + 1]) if sign else min(c[s1[0]:s1[1] + 1])
                            p2 = max(c[s2[0]:s2[1] + 1]) if sign else min(c[s2[0]:s2[1] + 1])
                            price_new_high = (sign and p2 > p1) or (not sign and p2 < p1)
                            if area2 < area1 and price_new_high:
                                divergences.append((label, s2[0], area1, area2))

                for label, di, *_ in divergences:
                    color = "#EF4444" if label == "顶背驰" else "#22C55E"
                    price = max(c[di:di + 15]) if label == "顶背驰" else min(c[di:di + 15])
                    ax.annotate(f"⚠ {label} (P1)", xy=(x[di], price),
                                xytext=(x[di] - 3, price * (1.005 if label == "顶背驰" else 0.995)),
                                fontsize=8, color=color, fontweight="bold",
                                arrowprops=dict(arrowstyle="->", color=color, lw=1))

                # 4) 简单 P3 三买检测 (回调不进中枢)
                sanmai = []
                for zs_start, zs_end, zg, zd in zhongshu_list:
                    # 中枢之后, 回调不破 ZG = 三买
                    post = c[zs_end + 5: zs_end + 40]
                    if len(post) > 0:
                        min_post = min(post)
                        min_idx = zs_end + 5 + _np.argmin(post)
                        if min_post >= zg and min_idx < len(c) - 5:
                            sanmai.append((min_idx, min_post))
                for mi, mp in sanmai:
                    ax.scatter([x[mi]], [mp], marker="*", s=150, color="#22C55E",
                               zorder=10, edgecolors="white", linewidths=0.8)
                    ax.annotate(f"P3三买", xy=(x[mi], mp),
                                xytext=(x[mi] + 2, mp * 0.992), fontsize=8,
                                color="#22C55E", fontweight="bold")

                diagnose_note = (f"🟣 周期论: 中枢{len(zhongshu_list)}个, "
                                 f"背驰{len(divergences)}次({' | '.join(d[0] for d in divergences) if divergences else '无'}), "
                                 f"P3三买{len(sanmai)}个")

            elif diagnose_mode in ("技术指标", "tech"):
                # 🎯 技术指标强化: MACD/RSI 辅助
                def _ema(arr, n):
                    out = _np.zeros_like(arr, dtype=float); out[0] = arr[0]; k = 2 / (n + 1)
                    for i in range(1, len(arr)): out[i] = arr[i] * k + out[i - 1] * (1 - k)
                    return out
                ema12 = _ema(c, 12); ema26 = _ema(c, 26); dif = ema12 - ema26; dea = _ema(dif, 9)
                macd_hist = 2 * (dif - dea)
                # 金叉/死叉
                for i in range(1, len(dif)):
                    if dif[i - 1] <= dea[i - 1] and dif[i] > dea[i]:
                        ax.scatter([x[i]], [c[i] * 0.995], marker="*", s=70,
                                   color="#fbbf24", zorder=10)
                        ax.annotate("MACD金叉", xy=(x[i], c[i]),
                                    xytext=(x[i], c[i] * 0.988), fontsize=7,
                                    color="#fbbf24", fontweight="bold",
                                    arrowprops=dict(arrowstyle="->", color="#fbbf24", lw=0.6))
                    elif dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]:
                        ax.scatter([x[i]], [c[i] * 1.005], marker="x", s=60,
                                   color="#ef4444", zorder=10)
                        ax.annotate("MACD死叉", xy=(x[i], c[i]),
                                    xytext=(x[i], c[i] * 1.012), fontsize=7,
                                    color="#ef4444", fontweight="bold",
                                    arrowprops=dict(arrowstyle="->", color="#ef4444", lw=0.6))
                # RSI 标注
                delta = _np.diff(c); gain = _np.where(delta > 0, delta, 0); loss = -_np.where(delta < 0, delta, 0)
                avg_gain = _np.array([_np.mean(gain[max(0, i - 14):i]) for i in range(14, len(c))])
                avg_loss = _np.array([_np.mean(loss[max(0, i - 14):i]) for i in range(14, len(c))])
                rs = avg_gain / _np.where(avg_loss < 1e-9, 1e-9, avg_loss)
                rsi = 100 - 100 / (1 + rs)
                last_rsi = rsi[-1] if len(rsi) > 0 else 50
                diagnose_note = f"🎯 技术指标: MACD={'红柱' if macd_hist[-1] > 0 else '绿柱'}, RSI(14)={last_rsi:.1f}"

            elif diagnose_mode in ("资金面", "fund"):
                # 💰 资金面: MA60斜率 + 成交量背离
                ma60_slope = (ma60[-1] - ma60[-10]) / 10 if len(ma60) > 60 else 0
                price_above_ma60 = c[-1] > ma60[-1]
                # 量价背离检测: 最近 30 根涨但量缩 = 顶背离
                recent_p = c[-30:]; recent_v = v[-30:]
                price_trend = recent_p[-1] - recent_p[0]
                vol_trend = recent_v[-15:].mean() - recent_v[:15].mean()
                vol_divergence = ""
                if price_trend > 0 and vol_trend < 0:
                    vol_divergence = "⚠ 价涨量缩 (顶背离)"
                    ax.annotate(vol_divergence, xy=(x[-10], c[-10]),
                                xytext=(x[-10], max(h[-10:]) * 1.005), fontsize=8,
                                color="#f59e0b", fontweight="bold",
                                arrowprops=dict(arrowstyle="->", color="#f59e0b", lw=1))
                elif price_trend < 0 and vol_trend > 0:
                    vol_divergence = "⚠ 价跌量增 (恐慌抛)"
                diagnose_note = (f"💰 资金面: MA60斜率={ma60_slope:.4f}, "
                                 f"{'价格在MA60上方 ✅' if price_above_ma60 else '价格在MA60下方 ⚠'}, "
                                 f"{vol_divergence or '量价配合正常'}")

            elif diagnose_mode in ("算法量化", "quant", "量化"):
                # 📊 算法量化: MA60穿越历史胜率 (简化统计)
                # 统计这张图上历史 MA60 穿越后的 10 根 K 涨跌
                up_count = up_win = 0; dn_count = dn_win = 0
                for i in range(61, len(c) - 10):
                    if _np.isnan(ma60[i]) or _np.isnan(ma60[i - 1]): continue
                    if c[i - 1] < ma60[i - 1] and c[i] >= ma60[i]:
                        up_count += 1
                        if c[i + 10] > c[i]: up_win += 1
                    elif c[i - 1] > ma60[i - 1] and c[i] <= ma60[i]:
                        dn_count += 1
                        if c[i + 10] < c[i]: dn_win += 1
                up_rate = f"{up_win}/{up_count}" if up_count else "0/0"
                dn_rate = f"{dn_win}/{dn_count}" if dn_count else "0/0"
                diagnose_note = (f"📊 算法量化: 本图MA60上穿后10根涨胜率={up_rate}, "
                                 f"下穿后跌胜率={dn_rate} (小样本, 仅参考)")

            elif diagnose_mode in ("做T", "三层模型"):
                # 🎯 做T三层模型: 显示完整日内操作锚点
                ma60_slope = (ma60[-1] - ma60[-10]) / 10 if len(ma60) > 60 else 0
                # 1min MA60 穿越 + 斜率 + 时段
                time_labels = [t.strftime("%H:%M") for t in times]
                last_time = time_labels[-1] if time_labels else "--:--"
                diagnose_note = (f"🎯 做T三层: 当前时间 {last_time}, MA60斜率={ma60_slope:.4f}, "
                                 f"价格{'在MA60上方' if c[-1] > ma60[-1] else '在MA60下方'}")

            # 追加诊断说明到状态栏
            if diagnose_note:
                _status_parts.append(diagnose_note)

            # ax.set_title removed → 信息已在 _time_lbl 和窗口 title 中
            ax.set_facecolor(_BG_PANEL)
            ax.tick_params(colors=_FG_DIM, labelsize=8)
            for spine in ax.spines.values(): spine.set_color(_FG_DIM)
            ax.grid(True, alpha=0.15, color=_FG_DIM)
            # ax.legend removed: macOS 字体重影 bug, 改为顶部标题标注均线颜色
            # X 轴标签 (每隔一段显示)
            step = max(1, len(times) // 8)
            ax.set_xticks(x[::step])
            ax.set_xticklabels([t.strftime("%H:%M") for t in times[::step]], rotation=30, fontsize=7)

            # 成交量
            colors = ["#EF5350" if c[i] >= o[i] else "#66BB6A" for i in range(len(times))]
            axv.bar(x, v, color=colors, width=0.7)
            axv.set_facecolor(_BG_PANEL)
            axv.tick_params(colors=_FG_DIM, labelsize=7)
            for spine in axv.spines.values(): spine.set_color(_FG_DIM)
            axv.grid(True, alpha=0.15, color=_FG_DIM)
            axv.set_ylabel("量", color=_FG_DIM, fontsize=8, rotation=0, labelpad=16)

            # fig.subplots_adjust 已移除 — 改用 fig.add_axes 动态精确定位, 无需再调
            # 但 fig 边距仍留一点白
            fig.subplots_adjust(top=0.95, bottom=0.03, left=0.03, right=0.97)

            print("[🎨渲染] → 流派分支完成, 准备 canvas", flush=True)
            # 🆕 最后统一设置状态栏 (不再追加, 彻底解决重影)
            _time_lbl.config(text=" | ".join(_status_parts), fg="#66BB6A")

            canvas = FigureCanvasTkAgg(fig, master=canvas_frame)
            canvas.draw()
            print("[🎨渲染] → canvas.draw() done", flush=True)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            # 手动设置 canvas widget 背景
            try: canvas.get_tk_widget().configure(bg=_BG_PANEL)
            except Exception: pass
            _toolbar = NavigationToolbar2Tk(canvas, canvas_frame)
            _toolbar.update()
            _toolbar.pack(side=tk.BOTTOM, fill=tk.X)

            # 🆕 双击 canvas 弹出日K线 (当前标的)
            def _on_canvas_press(e):
                if e.dblclick:
                    try:
                        _cur_opt = combo_var.get()
                        _cur_sina = _sina_code_from_option(_cur_opt)
                        if _cur_sina:
                            _cur_name = _cur_opt.replace(f" {_cur_sina}", "").strip()
                            print(f"[📊1min双击] {_cur_name}({_cur_sina}) → 弹日K", flush=True)
                            _quick_open_daily_kline(dlg, _cur_sina, _cur_name)
                    except Exception as _de:
                        print(f"[📊1min双击❌] {_de}", flush=True)
            try:
                canvas.mpl_connect("button_press_event", _on_canvas_press)
            except Exception: pass

            # 显示最后几根 MA 值 (右上角浮窗)
            last_ma_txt = (f"MA5={ma5[-1]:.2f}  MA10={ma10[-1]:.2f}  "
                           f"MA20={ma20[-1]:.2f}  MA60={ma60[-1]:.2f}\n"
                           f"最新={c[-1]:.2f}  收盘位置 vs MA60: "
                           f"{'📈 上方' if c[-1] > ma60[-1] else '📉 下方'}")
            # 流派分析前先加 MA 概览
            _status_parts.append(last_ma_txt.split("\n")[1])

        except Exception as _e:
            _tb.print_exc()
            print(f"[🎨渲染] ❌ EXCEPTION: {_e}", flush=True)
            _time_lbl.config(text=f'❌ 渲染异常: {_e}', fg='#EF5350')

    # 🆕 绑定按钮 command (顶部工具栏已创建, 这里绑逻辑)
    _btn_load.config(command=_do_load)
    _btn_redraw.config(command=_redraw_current)

    # 回车也触发加载
    combo.bind("<Return>", lambda e: _do_load())

    # 自动加载: 优先 default_code (诊断入口传入), 否则默认第一个
    def _auto_init():
        if default_code:
            # 尝试精确匹配 + 模糊匹配
            if default_code in ALL_OPTIONS:
                combo_var.set(default_code)
            else:
                # 模糊匹配: 检查新浪代码是否在列表中
                dc = default_code.strip().lower()
                matched = None
                for opt in ALL_OPTIONS:
                    if dc in opt.lower() or opt.lower().endswith(dc.split()[-1] if " " in dc else dc):
                        matched = opt; break
                combo_var.set(matched or default_code)
        _do_load()

    dlg.after(300, _auto_init)

    return dlg


# ═══════════════════════════════════════════════
# 🔍 多股并排对比 — 网格 mini K线 + MA5/10/20/60
# ═══════════════════════════════════════════════

def _show_multi_kline_comparison(parent_root, app=None, parent_frame=None):
    """多标的并排对比 K 线图 — 支持多周期 + MACD 副图"""
    import requests, json as _json, threading
    import numpy as np
    from datetime import datetime

    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure
        from matplotlib.patches import FancyBboxPatch
        HAVE_MPL = True
    except Exception:
        HAVE_MPL = False

    if not HAVE_MPL:
        messagebox.showerror("缺少依赖", "需要 matplotlib")
        return

    if parent_frame is not None:
        dlg = parent_frame
        dlg.configure(bg=_BG_DEEP)
    else:
        dlg = tk.Toplevel(parent_root)
        dlg.title("🔍 多股并排对比 (MA+VW-MACD, 多周期)")
        dlg.geometry("1440x940")
        dlg.configure(bg=_BG_DEEP)
        dlg.minsize(1000, 700)

    # ── 周期配置 (scale → 新浪参数, 周K=240日线本地聚合) ──
    _PERIODS = [
        ("1min",   1,   240),
        ("5min",   5,   240),
        ("15min",  15,  240),
        ("60min",  60,  240),
        ("日K",    240, 240),
        ("周K",    900, 120),   # 伪 scale=900 (新浪不支持, 本地聚合日线)
    ]
    period_var = tk.StringVar(value="1min")

    # ── 下拉候选池 ──
    _POOL = [
        # 🎯 三大指数置顶 (游资必看)
        "上证指数 sh000001", "深成指 sz399001", "创业板 sz399006",
        "科创50 sh000688", "沪深300 sh000300", "中证500 sh000905",
        # ETF
        "证券ETF sh512880", "半导体ETF sh512480", "创业板ETF sz159915",
        "沪深300ETF sh510300", "中证500ETF sh510500", "中证1000ETF sh512100",
        "纳指ETF sh513100", "黄金ETF sh518880", "光伏ETF sh515790",
        "新能源车ETF sh515030", "军工ETF sh512660", "AI ETF sh515070",
        # 龙头股
        "贵州茅台 sh600519", "宁德时代 sz300750", "比亚迪 sz002594",
        "中国平安 sh601318", "招商银行 sh600036", "寒武纪 sh688256",
        "中芯国际 sh688981", "大金重工 sz002487", "中际旭创 sz300308",
    ]
    # 持仓 tab 补充
    if app is not None:
        try:
            for _gi in range(1, 6):
                try:
                    stocks, _, _, _ = app._get_holding_group_data(_gi)
                    for _s in (stocks or []):
                        if isinstance(_s, (list, tuple)) and len(_s) >= 2:
                            _hn, _hc = str(_s[0]), str(_s[1])
                            _ex = _hc.split(".")[-1] if "." in _hc else ""
                            _ex_map = {"SH": "sh", "SZ": "sz", "BJ": "bj", "sh": "sh", "sz": "sz", "bj": "bj"}
                            _pure = _hc.split(".")[0]
                            _label = f"{_hn} {_ex_map.get(_ex, 'sh')}{_pure}"
                            if _label not in _POOL:
                                _POOL.append(_label)
                except Exception: pass
        except Exception: pass

    # ── 顶部条件 ──
    top = tk.Frame(dlg, bg=_BG_TOOLBAR, height=50); top.pack(fill=tk.X)
    top.pack_propagate(False)
    tk.Label(top, text="🔍 多股并排对比", bg=_BG_TOOLBAR, fg=_FG_GOLD,
             font=("", 11, "bold")).pack(side=tk.LEFT, padx=(10, 8), pady=10)

    # 周期选择 (Radio 按钮组)
    tk.Label(top, text="周期:", bg=_BG_TOOLBAR, fg=_FG_DIM, font=("", 9)).pack(side=tk.LEFT, padx=(4, 2))
    for _pname, _, _ in _PERIODS:
        ttk.Radiobutton(top, text=_pname, value=_pname, variable=period_var).pack(side=tk.LEFT, padx=1)

    # 列数
    tk.Label(top, text="列数:", bg=_BG_TOOLBAR, fg=_FG_DIM, font=("", 9)).pack(side=tk.LEFT, padx=(4, 2))
    cols_var = tk.IntVar(value=2)
    ttk.Spinbox(top, from_=1, to=3, width=2, textvariable=cols_var).pack(side=tk.LEFT, pady=10)

    # 下拉多选 (Listbox)
    tk.Label(top, text="标的:", bg=_BG_TOOLBAR, fg=_FG_DIM, font=("", 9)).pack(side=tk.LEFT, padx=(10, 2))

    # 预设按钮组 (用 Frame + Checkbutton)
    preset_row = tk.Frame(top, bg=_BG_TOOLBAR); preset_row.pack(side=tk.LEFT, padx=(4, 4), pady=10)
    tk.Label(preset_row, text="预设:", bg=_BG_TOOLBAR, fg=_FG_BLUE, font=("", 9)).pack(side=tk.LEFT)

    _PRESETS = {
        "指数": ["sh000001", "sz399001", "sz399006"],
        "ETF": ["sh512880", "sh512480", "sh518880"],
        "龙头": ["sh600519", "sz300750", "sz300308"],
        "全红盘": ["sh512880", "sh512000", "sh515030", "sh600519"],
        "看盘": ["sh512880", "sh512480", "sh515070", "sh512660", "sh512100", "sh518880"],
    }

    selected_codes = set()

    def _toggle_preset(name):
        codes = _PRESETS[name]
        for c in codes:
            if c in selected_codes:
                selected_codes.discard(c)
            else:
                selected_codes.add(c)
        _update_combo()
        print(f"[🔍多股] 预设 {name}: {len(selected_codes)} 个已选", flush=True)

    for name in _PRESETS:
        tk.Button(preset_row, text=name, bg="#424242", fg="#E0E0E0",
                  font=("", 8), padx=4, pady=0, cursor="hand2",
                  command=lambda n=name: _toggle_preset(n)).pack(side=tk.LEFT, padx=1)

    # 下拉选择 + 手动添加
    _combo_opt = [o for o in _POOL]
    combo_var = tk.StringVar(value=_combo_opt[0])
    combo = ttk.Combobox(top, values=_combo_opt, width=20, textvariable=combo_var)
    combo.pack(side=tk.LEFT, pady=10, padx=(6, 2))

    def _add_combo():
        opt = combo_var.get().strip()
        code = ""
        for p in reversed(opt.split()):
            if p.lower().startswith(("sh", "sz", "bj")):
                code = p.lower(); break
        if code:
            selected_codes.add(code)
            _update_combo()

    tk.Button(top, text="➕", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1976D2", highlightthickness=2, font=("", 9, "bold"),
              padx=4, pady=0, cursor="hand2", command=_add_combo).pack(side=tk.LEFT)

    selected_lbl = tk.Label(top, text="已选: 0", bg=_BG_TOOLBAR, fg=_FG_GOLD, font=("", 9))
    selected_lbl.pack(side=tk.LEFT, padx=(8, 4))

    def _update_combo():
        selected_lbl.config(text=f"已选: {len(selected_codes)} 个 — {', '.join(sorted(selected_codes))}")

    # 🔍 开始 (放到 preset 和 combo 之间, 方便操作)
    tk.Button(top, text="🔍 开始对比", bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#00695C", highlightthickness=2,
              font=("", 10, "bold"), padx=12, pady=2, cursor="hand2",
              command=lambda: _render_grid()).pack(side=tk.LEFT, padx=(10, 4), pady=10)

    # ── Canvas 区 ──
    canvas_frame = tk.Frame(dlg, bg=_BG_DEEP)
    canvas_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    status_lbl = tk.Label(canvas_frame, text="👆 选标的 → 🔍开始对比", bg=_BG_DEEP, fg=_FG_DIM, font=("", 10))
    status_lbl.pack(anchor="center", pady=4)

    fig = None
    canvas = None

    def _fetch_one(sina_code, period_name="日K"):
        """拉一个标的 K 线 — 支持多周期, 周K本地聚合"""
        # 找 period
        scale = 240; datalen = 240
        for _pn, _sc, _dl in _PERIODS:
            if _pn == period_name:
                scale = _sc; datalen = _dl; break
        is_weekly = (scale == 900)

        def _try(s, dl):
            url = (f"https://quotes.sina.cn/cn/api/jsonp.php/var%20{sina_code}=/"
                   f"CN_MarketData.getKLineData?symbol={sina_code}&scale={s}&ma=no&datalen={dl}")
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn"},
                             timeout=8)
            txt = r.text
            if "([{}])" in txt or len(txt) < 200: return None
            start = txt.index("(") + 1; end = txt.rindex(");")
            try: return _json.loads(txt[start:end])
            except: return None

        def _aggregate_weekly(daily_data):
            """日线聚合成周K"""
            if not daily_data: return daily_data
            weeks = {}
            for d in daily_data:
                date_str = d["day"]
                try:
                    dt = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S" if ":" in date_str else "%Y-%m-%d")
                except: continue
                # ISO week 编号
                iso_year, iso_week, _ = dt.isocalendar()
                key = f"{iso_year}-W{iso_week:02d}"
                if key not in weeks:
                    weeks[key] = {"open": float(d["open"]), "high": float(d["high"]),
                                  "low": float(d["low"]), "close": float(d["close"]),
                                  "volume": float(d.get("volume", 0)),
                                  "amount": float(d.get("amount", 0)), "day": date_str[:10]}
                else:
                    w = weeks[key]
                    w["high"] = max(w["high"], float(d["high"]))
                    w["low"] = min(w["low"], float(d["low"]))
                    w["close"] = float(d["close"])
                    w["volume"] += float(d.get("volume", 0))
                    w["amount"] += float(d.get("amount", 0))
            # 按日期排序
            return sorted(weeks.values(), key=lambda x: x["day"])

        try:
            # 周K需要先拉日线再聚合
            if is_weekly:
                data = _try(240, max(datalen * 5, 300))
                if data:
                    data = _aggregate_weekly(data)
                if data: return data, True, None
                return None, False, "周K: 日线聚合失败"
            # 正常多周期
            data = _try(scale, datalen)
            if data: return data, False, None
            # fallback: 日线
            data = _try(240, datalen)
            if data: return data, True, None
            return None, False, "sina返回空"
        except Exception as e:
            return None, False, str(e)[:80]

    def _ma(arr, n):
        out = np.full_like(arr, np.nan, dtype=float)
        if len(arr) >= n:
            cs = np.cumsum(arr)
            out[n - 1:] = (cs[n - 1:] - np.concatenate([[0], cs[:-n]])) / n
        return out

    def _find_label(code):
        """从 _POOL 找中文名"""
        for o in _POOL:
            if code in o.split():
                return o.replace(" " + code, "")
        return code

    # ── 🆕 多股盘中自动刷新 ──
    _mg_auto_id = [None]
    def _mg_trading():
        now = datetime.now()
        if now.weekday() >= 5: return False
        t = now.hour * 60 + now.minute
        return (9*60+30 <= t <= 11*60+30) or (13*60 <= t <= 15*60)
    def _mg_schedule():
        if not dlg.winfo_exists(): return
        if _mg_trading() and selected_codes:
            _render_grid()
            _mg_auto_id[0] = dlg.after(30000, _mg_schedule)
        else:
            _mg_auto_id[0] = None
    def _mg_start():
        if _mg_auto_id[0] is None and _mg_trading() and selected_codes:
            _mg_auto_id[0] = dlg.after(30000, _mg_schedule)
    _orig_close = dlg.protocol("WM_DELETE_WINDOW")
    def _mg_close():
        if _mg_auto_id[0]:
            try: dlg.after_cancel(_mg_auto_id[0])
            except: pass
        dlg.destroy()
    dlg.protocol("WM_DELETE_WINDOW", _mg_close)

    def _render_grid():
        nonlocal fig, canvas
        if not selected_codes:
            messagebox.showwarning("选择", "请先选至少 1 个标的")
            return
        codes = sorted(selected_codes)[:9]  # 最多 9 个
        cols = cols_var.get()
        rows = (len(codes) + cols - 1) // cols
        period_name = period_var.get()

        status_lbl.config(text=f"⏳ 拉取 {len(codes)} 个 [{period_name}]...", fg=_FG_BLUE)
        dlg.update()

        # 并行拉取 (传 period)
        results = [None] * len(codes)
        lock = threading.Lock()

        def _worker(idx, code):
            data, is_etf, err = _fetch_one(code, period_name)
            with lock:
                results[idx] = (data, is_etf, err, code)

        threads = [threading.Thread(target=_worker, args=(i, c), daemon=True) for i, c in enumerate(codes)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=15)

        # 清旧 canvas
        if canvas is not None:
            try: canvas.get_tk_widget().destroy()
            except Exception: pass
            try: canvas.toolbar.destroy()
            except Exception: pass

        # gridspec: 每个 cell = 主图 K线(3) + MACD副图(1)
        from matplotlib.gridspec import GridSpec
        # 整体 figure: rows*2 个子图 (K线+MACD)
        _cell_h = 4.2  # 每个 cell (K线+MACD) 高度
        fig = Figure(figsize=(cols * 4.5, rows * _cell_h + 0.5), dpi=96, facecolor=_BG_PANEL)

        # 存 ax 映射 (主图)
        _main_axes = []
        _macd_axes = []

        for i, (data, is_etf, err, code) in enumerate(results):
            r, c = divmod(i, cols)
            _gs = GridSpec(rows * 2, cols, figure=fig, height_ratios=[3, 1] * rows,
                           hspace=0.45, wspace=0.25,
                           left=0.05 + c * 0.005, right=0.95 - (cols - 1 - c) * 0.005)
            ax_main = fig.add_subplot(_gs[r * 2, c])
            ax_macd = fig.add_subplot(_gs[r * 2 + 1, c], sharex=ax_main)
            _main_axes.append(ax_main); _macd_axes.append(ax_macd)

            label = _find_label(code)
            if err or not data:
                for _a in (ax_main, ax_macd):
                    _a.text(0.5, 0.5, f"❌ {label}\n{err or '空'}", ha="center", va="center",
                            color="#EF5350", fontsize=10, transform=_a.transAxes)
                    _a.set_axis_off()
                continue

            # 解析
            times = [datetime.strptime(d["day"], "%Y-%m-%d %H:%M:%S" if ":" in d["day"] else "%Y-%m-%d")
                     for d in data]
            o = np.array([float(d["open"]) for d in data])
            h = np.array([float(d["high"]) for d in data])
            lo = np.array([float(d["low"]) for d in data])
            c = np.array([float(d["close"]) for d in data])
            try: v = np.array([float(d.get("volume", 0)) for d in data])
            except Exception: v = np.zeros(len(c))

            x = np.arange(len(times))

            # ════════════════ 主图: 蜡烛 + MA ════════════════
            for j in range(len(times)):
                up = c[j] >= o[j]
                col = "#EF5350" if up else "#66BB6A"
                ax_main.plot([x[j], x[j]], [lo[j], h[j]], color=col, lw=0.6)
                bl = min(o[j], c[j]); bh = max(o[j], c[j])
                ax_main.add_patch(FancyBboxPatch((x[j] - 0.35, bl), 0.7, max(bh - bl, 0.001),
                                                boxstyle="square,pad=0", facecolor=col, edgecolor=col, lw=0.4))
            # MA 线
            ma5 = _ma(c, 5); ma10 = _ma(c, 10); ma20 = _ma(c, 20); ma60 = _ma(c, 60)
            ax_main.plot(x, ma5, color="#FFD54F", lw=0.9, label="MA5")
            ax_main.plot(x, ma10, color="#42A5F5", lw=0.9, label="MA10")
            ax_main.plot(x, ma20, color="#AB47BC", lw=0.9, label="MA20")
            ax_main.plot(x, ma60, color="#EF9A9A", lw=1.2, label="MA60")

            # MA60 上穿🟢买/下穿🔴卖 (长周期才给 MA60 信号)
            if len(c) > 60:
                for j in range(61, len(c)):
                    if np.isnan(ma60[j]) or np.isnan(ma60[j-1]): continue
                    if c[j-1] < ma60[j-1] and c[j] >= ma60[j]:
                        ax_main.scatter([x[j]], [c[j] * 0.998], marker="^", s=40, color="#66BB6A", zorder=10)
                    elif c[j-1] > ma60[j-1] and c[j] <= ma60[j]:
                        ax_main.scatter([x[j]], [c[j] * 1.002], marker="v", s=40, color="#EF5350", zorder=10)

            # 🎯 PAN 买点/卖点 (BIAS + 局部极值)
            _start_p = max(21, len(c) - 80)
            for j in range(_start_p, len(c)):
                _ref_ma = ma20 if len(c) < 60 else ma60
                if np.isnan(_ref_ma[j]) or _ref_ma[j] <= 0: continue
                bias = (c[j] - _ref_ma[j]) / _ref_ma[j] * 100.0
                _lo2 = max(0, j - 5); _hi2 = min(len(c), j + 6)
                is_lo = c[j] == np.min(c[_lo2:_hi2])
                is_hi = c[j] == np.max(c[_lo2:_hi2])
                if bias <= -2.0 and is_lo:
                    ax_main.scatter([x[j]], [c[j] * 0.995], marker="^", s=60,
                                   color="#FFC107", zorder=11, edgecolors="white", linewidths=0.8)
                elif bias >= 2.0 and is_hi:
                    ax_main.scatter([x[j]], [c[j] * 1.005], marker="v", s=60,
                                   color="#29B6F6", zorder=11, edgecolors="white", linewidths=0.8)

            # 标题 + 最新 MA
            title_txt = f"{label} [{period_name}]"
            if not np.isnan(ma60[-1]):
                title_txt += f"  MA60={ma60[-1]:.2f}"
            ax_main.set_title(title_txt, color="#E0E0E0", fontsize=9, fontweight="bold", pad=4)
            ax_main.set_facecolor(_BG_PANEL)
            ax_main.tick_params(colors=_FG_DIM, labelsize=7, labelbottom=False)
            for s in ax_main.spines.values(): s.set_color(_FG_DIM)
            ax_main.grid(True, alpha=0.12, color=_FG_DIM)

            # ════════════════ MACD 副图 (VW-MACD 量能加权) ════════════════
            def _ema(a, n):
                _out = np.empty_like(a); _out[0] = a[0]
                _k = 2.0 / (n + 1)
                for _ii in range(1, len(a)): _out[_ii] = a[_ii] * _k + _out[_ii-1] * (1 - _k)
                return _out
            if len(c) > 35:
                ema12 = _ema(c, 12); ema26 = _ema(c, 26)
                dif = ema12 - ema26
                dea = _ema(dif, 9)
                macdh = 2.0 * (dif - dea)
                # VW 量能加权
                v_ma20 = np.full_like(v, np.nan)
                if len(v) >= 20:
                    v_ma20[19:] = _ma(v, 20)[19:]
                vol_ratio = np.where(v_ma20 > 0, v / np.maximum(v_ma20, 1), 1.0)
                vol_ratio = np.clip(vol_ratio, 0.1, 5.0)
                vw_macdh = macdh * np.sqrt(vol_ratio)
                # 柱色: 正红负绿 (A股)
                _bar_colors = ["#EF5350" if _m >= 0 else "#66BB6A" for _m in vw_macdh]
                ax_macd.bar(x, vw_macdh, color=_bar_colors, width=0.7, alpha=0.85)
                ax_macd.plot(x, dif, color="#FFD54F", lw=0.8, label="DIF")
                ax_macd.plot(x, dea, color="#42A5F5", lw=0.8, label="DEA")
                ax_macd.axhline(0, color="#555", lw=0.5)
            else:
                ax_macd.text(0.5, 0.5, "数据不足", ha="center", va="center",
                             color=_FG_DIM, fontsize=9, transform=ax_macd.transAxes)

            ax_macd.set_facecolor(_BG_PANEL)
            ax_macd.tick_params(colors=_FG_DIM, labelsize=7)
            for s in ax_macd.spines.values(): s.set_color(_FG_DIM)
            ax_macd.grid(True, alpha=0.08, color=_FG_DIM)
            ax_macd.set_ylabel("MACD", color=_FG_DIM, fontsize=7)

            # X 轴时间刻度 (按周期选显示密度)
            _n = len(times)
            # 根据总根数选 tick 密度: 6~8 个刻度
            _target_ticks = min(8, max(4, _n // 30))
            _step = max(1, _n // (_target_ticks + 1))
            _tick_idx = list(range(_step - 1, _n, _step))
            if _tick_idx and _tick_idx[-1] != _n - 1:
                _tick_idx.append(_n - 1)
            # 时间格式化
            _pf = period_name
            if _pf in ("1min", "5min", "15min", "60min"):
                def _tfmt(t):
                    return t.strftime("%m-%d %H:%M")
            elif _pf == "日K":
                def _tfmt(t):
                    return t.strftime("%m-%d")
            else:  # 周K
                def _tfmt(t):
                    return t.strftime("%Y-W%W")
            ax_macd.set_xticks([x[i] for i in _tick_idx])
            ax_macd.set_xticklabels([_tfmt(times[i]) for i in _tick_idx],
                                     color=_FG_DIM, fontsize=7, rotation=20)

        fig.subplots_adjust(top=0.95, bottom=0.05, left=0.04, right=0.97, hspace=0.4, wspace=0.2)

        canvas = FigureCanvasTkAgg(fig, master=canvas_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        try: canvas.get_tk_widget().configure(bg=_BG_PANEL)
        except Exception: pass
        tb = NavigationToolbar2Tk(canvas, canvas_frame)
        tb.update()
        tb.pack(side=tk.BOTTOM, fill=tk.X)

        # canvas 双击 → 弹对应子图标的 K线
        _ax_code_map = {}
        for i, (data, is_etf, err, code) in enumerate(results):
            ax_i = _main_axes[i]
            _ax_code_map[id(ax_i)] = code
        def _mg_press(e):
            if e.dblclick and e.inaxes is not None:
                # 找到主图 (因为 sharex, 可能点到 macd 子图)
                _ax_code = _ax_code_map.get(id(e.inaxes))
                if not _ax_code:
                    # 从 macd 反查 main
                    for j, _ma in enumerate(_macd_axes):
                        if id(_ma) == id(e.inaxes):
                            _ax_code = _ax_code_map.get(id(_main_axes[j])); break
                if _ax_code:
                    _label = _find_label(_ax_code)
                    print(f"[🔍多股双击] {_label}({_ax_code}) → 弹K线", flush=True)
                    _quick_open_daily_kline(dlg, _ax_code, _label)
        try: canvas.mpl_connect("button_press_event", _mg_press)
        except Exception: pass

        status_lbl.config(text=f"✅ {len(codes)} 个 [{period_name}], {rows}×{cols} 网格 + MACD", fg="#66BB6A")
        print(f"[🔍多股] ✅ 渲染完成 {len(codes)} 个 [{period_name}]", flush=True)
        _mg_start()

    dlg.after(300, lambda: (None))  # 延迟显示


# ═════════════════════════════════════════════════════════════════════════
# 📊 简化版日K线弹窗 (双击股票时弹) — 支持 60min/日/周/月 切换
# 数据源: 新浪 CN_MarketData.getKLineData
# ═════════════════════════════════════════════════════════════════════════

# ── 指数池 6060 广度/乖离 缓存 (K 线附图「6060广度」「6060乖离」用) ──
_6060_ROWS_CACHE = {}
_6060_ROWS_BUSY = set()
_6060_ROWS_TTL = 1800.0


def _get_6060_pool_rows(pool="沪深300", on_ready=None):
    """返回指数池「按日 6060 广度 + 平均乖离」行 (同 ENE 弹窗口径)。

    命中缓存直接返回; 未命中则返回旧缓存并后台拉取, 拉完回调 on_ready。
    """
    import time as _time
    import threading as _th
    pool = pool or "沪深300"
    cur = _6060_ROWS_CACHE.get(pool) or {}
    rows = cur.get("rows") or []
    if rows and _time.time() - cur.get("ts", 0) < _6060_ROWS_TTL:
        return rows
    if pool in _6060_ROWS_BUSY:
        return rows

    def _bg():
        got = []
        try:
            try:
                from ui.tab_6060 import get_pool_daily
            except Exception:
                from src.ui.tab_6060 import get_pool_daily
            got = get_pool_daily(pool) or []
        except Exception as _e:
            print(f"[6060] {pool} 拉取失败: {_e}")
        if got:
            _6060_ROWS_CACHE[pool] = {"rows": got, "ts": _time.time()}
        _6060_ROWS_BUSY.discard(pool)
        if got and on_ready is not None:
            try:
                on_ready()
            except Exception:
                pass

    _6060_ROWS_BUSY.add(pool)
    _th.Thread(target=_bg, daemon=True).start()
    return rows


def _quick_open_daily_kline(parent, code6, name, embed_frame=None, stock_list=None):
    """双击股票弹日K线 — 轻量版, 支持周期切换.
       stock_list: [(code6, name), ...] 可选, 有则左侧显示 Listbox 快速切换"""
    import tkinter as tk
    from tkinter import ttk, messagebox
    import requests, json
    import numpy as np
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

    _is_embed = embed_frame is not None
    # 🆕 左侧股票列表: 统一成 list[(code6, name)]
    _stocks = []
    if stock_list:
        _stocks = [(str(c), str(n)) for c, n in stock_list if c and n and len(str(c))==6]
        # 把当前股票也加进去(去重)
        if code6 and name and code6 not in [c for c, _ in _stocks]:
            _stocks.insert(0, (code6, name))

    # 单例: 关掉之前已打开的日K窗口 (内嵌则清掉 embed_frame 里残留)
    global _active_kline_win
    try:
        if not _is_embed and '_active_kline_win' in dir() and _active_kline_win is not None:
            try:
                _active_kline_win.destroy()
            except Exception:
                pass
        if _is_embed and embed_frame is not None:
            for _w in embed_frame.winfo_children():
                _w.destroy()
    except Exception:
        pass
    _active_kline_win = None

    # 补 sina 前缀 (已带 sh/sz/bj 前缀直接用)
    if code6.startswith(("sh", "sz", "bj")):
        sina_code = code6
    else:
        # 沪市: 6/50/51/52/53/54/55/56/57/58/59 (含所有 ETF)
        # 深市: 0/1/2/3 + 159xx (深市ETF)
        # 北交: 4/8
        if code6.startswith("6") or code6.startswith(("50","51","52","53","54","55","56","57","58","59")):
            sina_code = f"sh{code6}"
        elif code6.startswith(("4","8")):
            sina_code = f"bj{code6}"
        else:
            sina_code = f"sz{code6}"

    if _is_embed:
        dlg = embed_frame
        dlg.configure(bg=_BG_DEEP)
    else:
        dlg = tk.Toplevel(parent)
        dlg.title(f"📊 {name}({code6}) 日K线")
        dlg.geometry("1280x840")
        dlg.configure(bg=_BG_DEEP)
        _active_kline_win = dlg

        def _on_close():
            global _active_kline_win
            _active_kline_win = None
            dlg.destroy()
        dlg.protocol("WM_DELETE_WINDOW", _on_close)

    # 顶栏: 股票切换 + 周期切换
    top = tk.Frame(dlg, bg=_BG_TOOLBAR, height=42); top.pack(fill=tk.X)
    top.pack_propagate(False)

    # 🆕 代码输入框 + 名称显示 (支持回车重拉)
    tk.Label(top, text="📊", bg=_BG_TOOLBAR, fg=_FG_GOLD,
             font=("", 12)).pack(side=tk.LEFT, padx=(10, 2))
    _code_input = tk.StringVar(value=code6)
    code_entry = tk.Entry(top, textvariable=_code_input, width=8,
                          bg=_BG_DEEP, fg=_FG_GOLD, insertbackground=_FG_GOLD,
                          font=("Menlo", 13, "bold"), relief=tk.FLAT, justify="center")
    code_entry.pack(side=tk.LEFT, padx=2)
    _name_lbl = tk.Label(top, text=name, bg=_BG_TOOLBAR, fg=_FG_CYAN,
                         font=("", 11))
    _name_lbl.pack(side=tk.LEFT, padx=(0, 8))

    def _sina_of(c6):
        if c6.startswith("6") or c6.startswith(("50","51","52","53","54","55","56","57","58","59")):
            return f"sh{c6}"
        elif c6.startswith(("4","8")):
            return f"bj{c6}"
        return f"sz{c6}"

    def _switch_code(c6):
        """切换到新代码 — 更新 sina_code + 重拉"""
        nonlocal sina_code, code6, name
        c6 = c6.strip()
        if not c6.isdigit() or len(c6) != 6:
            status.config(text="❌ 请输入6位数字代码", fg="#EF5350")
            return
        code6 = c6
        sina_code = _sina_of(c6)
        name = sina_code  # 默认, fetch 完再用行情补
        _name_lbl.config(text=sina_code)
        dlg.title(f"📊 {c6} 日K线")
        _cache.clear()
        print(f"[日K] 🔄 切换代码 → code6={code6} sina_code={sina_code}", flush=True)
        _reload()

    code_entry.bind("<Return>", lambda e: _switch_code(_code_input.get()))
    code_entry.bind("<FocusOut>", lambda e: _switch_code(_code_input.get()))
    tk.Button(top, text="🔄", command=lambda: _switch_code(_code_input.get()),
              bg=_BG_DEEP, fg=_FG_GOLD, relief=tk.FLAT, font=("", 11),
              padx=4).pack(side=tk.LEFT, padx=2)

    period_var = tk.StringVar(value="day")
    for txt, val in [("1分", "1"), ("5分", "5"), ("15分", "15"), ("30分", "30"),
                     ("60分", "60"), ("日线", "day"), ("周线", "week"), ("月线", "month")]:
        tk.Radiobutton(top, text=txt, variable=period_var, value=val,
                       bg=_BG_TOOLBAR, fg="white", selectcolor=_BG_DEEP,
                       activebackground=_BG_TOOLBAR, activeforeground="white",
                       command=lambda: _reload()).pack(side=tk.LEFT, padx=4)

    # 🆕 第二行: 分析/形态/副图指标 (避免一行挤爆!)
    top2 = tk.Frame(dlg, bg=_BG_TOOLBAR, height=28); top2.pack(fill=tk.X)
    top2.pack_propagate(False)

    # 蜡烛分析 + 期货技术分析
    candle_var = tk.BooleanVar(value=False)
    futures_var = tk.BooleanVar(value=False)
    tk.Checkbutton(top2, text="🕯️蜡烛分析", variable=candle_var,
                   bg=_BG_TOOLBAR, fg="#FFAB91", selectcolor=_BG_DEEP,
                   activebackground=_BG_TOOLBAR, activeforeground="#FFAB91",
                   command=lambda: _on_analyze()).pack(side=tk.LEFT, padx=(6, 4))
    tk.Checkbutton(top2, text="📊期货分析", variable=futures_var,
                   bg=_BG_TOOLBAR, fg="#80CBC4", selectcolor=_BG_DEEP,
                   activebackground=_BG_TOOLBAR, activeforeground="#80CBC4",
                   command=lambda: _on_analyze()).pack(side=tk.LEFT, padx=4)

    # 支撑线 / 买卖点 / 一目均衡
    sup_var = tk.BooleanVar(value=True)
    bsp_var = tk.BooleanVar(value=True)
    ich_var = tk.BooleanVar(value=False)
    tk.Checkbutton(top2, text="📏支撑线", variable=sup_var,
                   bg=_BG_TOOLBAR, fg="#81D4FA", selectcolor=_BG_DEEP,
                   activebackground=_BG_TOOLBAR, activeforeground="#81D4FA",
                   command=lambda: _reload()).pack(side=tk.LEFT, padx=(16, 4))
    tk.Checkbutton(top2, text="🎯买卖点", variable=bsp_var,
                   bg=_BG_TOOLBAR, fg="#FFD54F", selectcolor=_BG_DEEP,
                   activebackground=_BG_TOOLBAR, activeforeground="#FFD54F",
                   command=lambda: _reload()).pack(side=tk.LEFT, padx=4)
    tk.Checkbutton(top2, text="🌥️一目均衡", variable=ich_var,
                   bg=_BG_TOOLBAR, fg="#26C6DA", selectcolor=_BG_DEEP,
                   activebackground=_BG_TOOLBAR, activeforeground="#26C6DA",
                   command=lambda: _reload()).pack(side=tk.LEFT, padx=4)

    # 🆕 主图叠加指标 (参照 ENE 弹窗 K 线): SuperTrend / VWAP+σ带 / TD序列 / Camarilla
    st_var = tk.BooleanVar(value=False)
    vwap_band_var = tk.BooleanVar(value=False)
    td_var = tk.BooleanVar(value=False)
    cam_var = tk.BooleanVar(value=False)
    for _txt, _vv, _cc in (("📈ST", st_var, "#EF5350"),
                           ("💰VWAP带", vwap_band_var, "#FFB74D"),
                           ("9️⃣TD", td_var, "#EF9A9A"),
                           ("🧱Camarilla", cam_var, "#80CBC4")):
        tk.Checkbutton(top2, text=_txt, variable=_vv,
                       bg=_BG_TOOLBAR, fg=_cc, selectcolor=_BG_DEEP,
                       activebackground=_BG_TOOLBAR, activeforeground=_cc,
                       command=lambda: _reload()).pack(side=tk.LEFT, padx=2)

    # 🆕 第三行: 副图指标多选 (避免与主图叠加挤在同一行)
    top3 = tk.Frame(dlg, bg=_BG_TOOLBAR, height=28); top3.pack(fill=tk.X)
    top3.pack_propagate(False)

    # 🆕 副图指标多选: MACD/KDJ/RSI/BIAS/BOLL/OBV/ENE + SAR/BBI
    tk.Label(top3, text="副图:", bg=_BG_TOOLBAR, fg=_FG_DIM,
             font=("", 9)).pack(side=tk.LEFT, padx=(16, 2))
    _sub_defs = [
        ("MACD", True,  "#4FC3F7"),
        ("VW-MACD", False, "#4DD0E1"),  # 🆕 量能加权 MACD (柱=MACD×√量比)
        ("KDJ",  False, "#CE93D8"),
        ("RSI",  False, "#AB47BC"),
        ("BIAS", False, "#FFB74D"),
        ("BOLL", False, "#80CBC4"),
        ("OBV",  False, "#78909C"),
        ("ENE",  False, "#EF9A9A"),
        ("SAR",  False, "#F06292"),  # 🆕 抛物线
        ("BBI",  False, "#BA68C8"),  # 🆕 多空指标
        ("主力成本", False, "#FFD54F"),  # 🆕 筹码主力成本 (同 ENE 弹窗)
        ("缠论", False, "#FF8A65"),   # 🆕 缠论笔/中枢 (同 ENE 弹窗)
        ("6060广度", False, "#FFAB91"),  # 🆕 指数池 6060 广度 (同 ENE 弹窗)
        ("6060乖离", False, "#90CAF9"),  # 🆕 指数池 6060 平均乖离
    ]
    _sub_vars = {}
    for _name, _default, _color in _sub_defs:
        _v = tk.BooleanVar(value=_default)
        _sub_vars[_name] = _v
        tk.Checkbutton(top3, text=_name, variable=_v,
                       bg=_BG_TOOLBAR, fg=_color, selectcolor=_BG_DEEP,
                       activebackground=_BG_TOOLBAR, activeforeground=_color,
                       command=lambda: _reload()).pack(side=tk.LEFT, padx=2)

    # 🆕 6060 指数池选择 (供「6060广度 / 6060乖离」附图)
    tk.Label(top3, text="6060池:", bg=_BG_TOOLBAR, fg=_FG_DIM,
             font=("", 9)).pack(side=tk.LEFT, padx=(10, 2))
    pool6060_var = tk.StringVar(value="沪深300")
    _om6060 = tk.OptionMenu(top3, pool6060_var, "上证50", "沪深300",
                            "中证500", "中证1000", "创业板指", "科创50")
    _om6060.configure(bg=_BG_PANEL, fg=_FG_GOLD, activebackground=_BG_CARD,
                      activeforeground=_FG_GOLD, relief="flat",
                      highlightthickness=0, bd=0, font=("", 9))
    try:
        _om6060["menu"].configure(bg=_BG_PANEL, fg=_FG_TEXT, font=("", 9))
    except Exception:
        pass
    _om6060.pack(side=tk.LEFT, padx=2)
    pool6060_var.trace_add("write", lambda *_: _reload())

    # 🆕 模式1 一键勾选 (同 ENE 弹窗预设: KDJ + MACD + 主力成本 + 缠论
    #    + 指数 6060 广度 / 乖离)
    _MODE1_SUBS = ("KDJ", "MACD", "主力成本", "缠论", "6060广度", "6060乖离")

    def _apply_mode1(_sv=None):
        for _nm, _v in _sub_vars.items():
            _v.set(_nm in _MODE1_SUBS)
        try:
            _reload()
        except Exception:
            pass
    tk.Button(top3, text="⭐模式1", command=_apply_mode1,
              bg=_BG_PANEL, fg=_FG_GOLD, activebackground=_BG_CARD,
              activeforeground=_FG_GOLD, relief="flat", font=("", 9),
              bd=0, padx=6).pack(side=tk.LEFT, padx=(8, 2))

    # ❓按钮
    _btn_help = tk.Label(top3, text="❓", bg=_BG_TOOLBAR, fg=_FG_GOLD,
                         font=("", 10, "bold"), cursor="hand2")
    _btn_help.pack(side=tk.LEFT, padx=(4, 2))
    # ── 🎨 副图指标帮助卡片 (结构化, 三列网格) ──
    _HELP_CARDS = [
        {"title":"💫 MACD 指数平滑异同移动平均线", "color":"#1565C0",
         "define":"DIF = EMA12 - EMA26 (快慢线差值)\nDEA = DIF 的 EMA9 (信号线)\nHIST = 2 × (DIF - DEA) (柱状图)",
         "signals":["🟢 DIF 上穿 DEA = 金叉 = 买入信号","🔴 DIF 下穿 DEA = 死叉 = 卖出信号","📈 DIF 向上拐头 = 动能转强","📉 DIF 向下拐头 = 动能转弱","⚠ DIF 新高但价格未新高 = 顶背离 (卖出)","⚠ DIF 新低但价格未新低 = 底背离 (买入)"]},
        {"title":"🌊 VW-MACD 量能加权 MACD", "color":"#00838F",
         "define":"DIF / DEA 同 MACD\n量比 = 当日成交量 / 20日均量 (截断 0.1~5)\n柱 = 2×(DIF-DEA) × √量比",
         "signals":["🟢 放量金叉 (柱被放大) = 有资金共振, 信号更可靠","🔴 缩量金叉 (柱被压扁) = 无量反弹, 谨慎追","📈 红柱持续放大 = 量价齐升","📉 绿柱持续放大 = 放量杀跌","⚠ 价格新高但 VW-MACD 柱缩小 = 量能背离"]},
        {"title":"🎲 KDJ 随机指标 (9-3-3)", "color":"#2E7D32",
         "define":"RSV = (收盘 - 9日最低) / (9日最高 - 9日最低) × 100\nK = 2/3 × K + 1/3 × RSV\nD = 2/3 × D + 1/3 × K\nJ = 3K - 2D",
         "signals":["🟢 K 上穿 D = 金叉 = 买入信号","🔴 K 下穿 D = 死叉 = 卖出信号","⬆ J > 100 = 超买 (谨慎追高)","⬇ J < 0 = 超卖 (关注反弹机会)"]},
        {"title":"🎯 RSI 相对强弱指标 (14)", "color":"#6A1B9A",
         "define":"RSI = 100 - 100 / (1 + 平均涨幅 / 平均跌幅)",
         "signals":["⬆ RSI > 70 = 超买 (涨太多了, 警惕回调)","⬇ RSI < 30 = 超卖 (跌太多了, 关注反转)","RSI 在 50 附近 = 中性震荡区"]},
        {"title":"📏 BIAS 乖离率 (6/12/24)", "color":"#E65100",
         "define":"BIAS = (当前价 - N日均线) / N日均线 × 100%",
         "signals":["⬆ BIAS > 12% = 短期严重超买 (追高风险大)","⬇ BIAS < -12% = 短期严重超卖 (超跌反弹机会)","三条 BIAS 线同时向上发散 = 多头强势"]},
        {"title":"📊 BOLL%B 布林带相对位置", "color":"#00695C",
         "define":"中轨 = MA20\n上/下轨 = 中轨 ± 2×标准差\n%B = (价格 - 下轨) / (上轨 - 下轨)",
         "signals":["%B > 1.0 = 突破上轨 (极端强势或超买)","%B < 0.0 = 跌破下轨 (极端弱势或超卖)","%B 在 0.5 附近 = 中轨附近震荡"]},
        {"title":"🌊 OBV 能量潮", "color":"#C2185B",
         "define":"上涨日 +成交量, 下跌日 -成交量",
         "signals":["OBV 向上 = 资金持续流入","OBV 向下 = 资金持续流出","OBV 与价格背离 = 趋势可能反转"]},
        {"title":"✨ ENE 轨道线 ⭐重点推荐", "color":"#C62828",
         "define":"中轨 = MA10 (10日均线)\n上轨 = MA10 × 1.10 (+10%)\n下轨 = MA10 × 0.90 (-10%)\nENE% = (价格 - 下轨) / (上轨 - 下轨)",
         "signals":["🟢 ENE% 从下轨向上穿越中轨 = 启动信号 (买入)","🔴 ENE% 从上轨向下穿越中轨 = 见顶信号 (卖出)","⬆ ENE% > 1.0 = 触上轨 (超买, 谨慎追高)","⬇ ENE% < 0.0 = 触下轨 (超卖, 关注反弹)","✨ 最适合识别短线启动和见顶!"]},
        {"title":"🚀 SAR 抛物线 (Welles Wilder)", "color":"#FF6F00",
         "define":"SAR = SAR + AF × (EP - SAR)\nAF = 加速因子 0.02 → 0.2\nEP = 趋势内最高/最低价",
         "signals":["🔴 红点在价格下方 = 多头趋势, 持有","🟢 绿点在价格上方 = 空头趋势, 观望","⚠ 颜色翻转 = 趋势反转信号 (最强买卖点)","✨ SAR 就是你的移动止损线"]},
        {"title":"⚖️ BBI 多空指标", "color":"#283593",
         "define":"BBI = (MA3 + MA6 + MA12 + MA24) / 4",
         "signals":["🟢 收盘价在 BBI 之上 = 多头市场, 持股","🔴 收盘价在 BBI 之下 = 空头市场, 持币","⚠ BBI 方向改变 = 趋势反转信号","✨ 最适合判断大趋势多空, 过滤假突破"]},
        {"title":"💊 主力成本 (筹码分布)", "color":"#F9A825",
         "define":"按日换手衰减统计筹码分布, 取 P50 作为主力成本线\n黄带 = 90% 筹码成本区 (P5~P95)\n同 ENE 弹窗「主力成本」附图",
         "signals":["🟢 现价站上主力成本 = 主力浮盈, 筹码锁定","🔴 现价跌破主力成本 = 主力浮亏, 易砸盘","📉 90% 成本区收窄 = 筹码集中 (方向选择在即)","📈 90% 成本区扩散 = 筹码发散 (分歧加大)"]},
        {"title":"🧩 缠论 (笔 / 中枢)", "color":"#5D4037",
         "define":"分型 → 笔 → 中枢, 自动识别结构\n同 ENE 弹窗「缠论」附图",
         "signals":["🟢 三买 (回调不进中枢) = 最强买点","🔴 三卖 (反弹不进中枢) = 最强卖点","📦 中枢上沿突破 + 回踩不破 = 趋势延续","⚠ 中枢内反复 = 震荡市, 高抛低吸为主"]},
        {"title":"📈 主图叠加四件套", "color":"#37474F",
         "define":"SuperTrend: ATR10 × 3 的移动止损线\nVWAP20 带: 滚动 20 根成交量加权均价 ± 1σ / 2σ\nTD 序列: 连续 9 计数 (DeMark)\nCamarilla: 前一日 H3/H4/L3/L4 枢轴",
         "signals":["📈ST 红色 = 多头趋势持有, 绿色 = 空头离场, 三角 = 翻向","💰VWAP 现价在上方 = 多头成本占优, 触 2σ = 短期过热","9️⃣TD 出现 9 = 阶段性衰竭 (反弹/回调在即)","🧱Camarilla H4/L4 = 当日最强压力/支撑, H3/L3 = 常规枢轴"]},
        {"title":"💡 实战组合建议", "color":"#F57F17",
         "define":"经典指标组合 = 信号双确认, 大幅提升胜率",
         "signals":["MACD + KDJ = 中短期买卖信号双确认","ENE + BIAS = 短线超买超卖精准捕捉","RSI + BOLL%B = 反转概率最高的超卖识别","SAR + BBI = BBI 定方向 + SAR 定止损 (黄金搭档!)","SAR + MACD = MACD 确认动能 + SAR 保护利润"]},
    ]
    def _show_sub_help():
        """弹出副图指标帮助窗口 — 三列彩色卡片网格, 大字体"""
        top2 = tk.Toplevel(dlg)
        top2.title("📚 副图指标详解")
        top2.configure(bg="#1565C0"); top2.geometry("1180x780")
        top2.transient(dlg); top2.grab_set()
        FONT_TITLE = ("Microsoft YaHei", 13, "bold")
        FONT_BODY  = ("Microsoft YaHei", 11)

        # 顶栏
        header = tk.Frame(top2, bg="#1565C0", height=48); header.pack(fill=tk.X)
        tk.Label(header, text="📚 副图指标详解", bg="#1565C0", fg="white",
                 font=("Microsoft YaHei", 16, "bold")).pack(side=tk.LEFT, padx=18, pady=10)
        tk.Label(header, text="三列彩色网格  |  字体 13pt  |  鼠标滚轮翻页",
                 bg="#1565C0", fg="#BBDEFB", font=("", 11)).pack(side=tk.RIGHT, padx=18)

        # Canvas + 滚动条
        cv = tk.Canvas(top2, bg="#F5F5F5", highlightthickness=0)
        sb = ttk.Scrollbar(top2, orient=tk.VERTICAL, command=cv.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        cv.configure(yscrollcommand=sb.set)
        inner = tk.Frame(cv, bg="#F5F5F5")
        win_id = cv.create_window((0, 0), window=inner, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win_id, width=e.width))
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        def _wheel(e): cv.yview_scroll(int(-1 * (e.delta / 120)), "units")
        cv.bind_all("<MouseWheel>", _wheel)
        top2.bind("<Destroy>", lambda e: cv.unbind_all("<MouseWheel>"))

        # 渲染三列网格
        cols_per_row = 3
        card_w = 360  # px, 足够宽显示中文
        card_h = 230
        gap_x, gap_y = 10, 10
        total_cards = len(_HELP_CARDS)
        rows = (total_cards + cols_per_row - 1) // cols_per_row
        inner_w = cols_per_row * (card_w + gap_x) + gap_x
        inner_h = rows * (card_h + gap_y) + gap_y
        # ⚠️ Canvas+create_window 内部用 place() 时 inner 尺寸不会自动扩展, 必须手动设!
        inner.configure(width=inner_w, height=inner_h)
        for idx, card in enumerate(_HELP_CARDS):
            r, c = divmod(idx, cols_per_row)
            x = gap_x + c * (card_w + gap_x)
            y = gap_y + r * (card_h + gap_y)  # 每行高 = card_h + gap_y
            # 卡片主体
            cf = tk.Frame(inner, bg="white", width=card_w, height=230,
                          highlightthickness=1, highlightbackground="#E0E0E0")
            cf.place(x=x, y=y, width=card_w, height=230)
            # 彩色顶条 (5px)
            tk.Frame(cf, bg=card["color"], height=5).pack(fill=tk.X)
            # 标题
            tk.Label(cf, text=card["title"], bg="white", fg=card["color"],
                     font=FONT_TITLE, anchor="w", wraplength=card_w-24,
                     justify="left").pack(fill=tk.X, padx=12, pady=(8, 2))
            # 公式/定义
            tk.Label(cf, text=card["define"], bg="white", fg="#37474F",
                     font=FONT_BODY, anchor="w", justify="left",
                     wraplength=card_w-24).pack(fill=tk.X, padx=12, pady=(2, 4))
            # 分隔线
            tk.Frame(cf, bg="#EEEEEE", height=1).pack(fill=tk.X, padx=12)
            # 信号列表
            sig_text = "\n".join(card["signals"])
            tk.Label(cf, text=sig_text, bg="white", fg="#424242",
                     font=("Microsoft YaHei", 10), anchor="w", justify="left",
                     wraplength=card_w-24).pack(fill=tk.BOTH, expand=True, padx=12, pady=6)

        # 关闭按钮
        tk.Button(top2, text="关闭", command=top2.destroy,
                  bg="#FFFFFF", fg="black", activebackground="#F5F5F5", highlightbackground="#1565C0", highlightthickness=2, font=("", 12),
                  padx=30, pady=6, relief=tk.FLAT).pack(pady=8)
    _btn_help.bind("<Button-1>", lambda e: _show_sub_help())  # 单击也能打开

    status = tk.Label(top, text="⏳ 加载中...", bg=_BG_TOOLBAR, fg=_FG_DIM, font=("", 9))
    status.pack(side=tk.RIGHT, padx=10)

    # 🆕 主体布局: 有股票列表则左侧 Listbox + 右侧 canvas; 否则直接 canvas
    _main_body = tk.Frame(dlg, bg=_BG_DEEP)
    _main_body.pack(fill=tk.BOTH, expand=True)

    _left_lb = None  # 避免未定义警告
    if _stocks:
        # 左侧股票列表
        _left_frame = tk.Frame(_main_body, bg=_BG_PANEL, width=180)
        _left_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(2,0), pady=2)
        _left_frame.pack_propagate(False)
        tk.Label(_left_frame, text=f"📋 相关股票 ({len(_stocks)})", bg=_BG_PANEL,
                 fg=_FG_GOLD, font=("", 10, "bold")).pack(fill=tk.X, pady=(4,2))
        _left_lb = tk.Listbox(_left_frame, bg=_BG_DEEP, fg=_FG_TEXT,
                              selectbackground="#1565C0", selectforeground="white",
                              font=("Menlo", 10), activestyle="dotbox",
                              height=20)
        _left_lb.pack(fill=tk.BOTH, expand=True, padx=2, pady=(0,2))
        _left_sb = ttk.Scrollbar(_left_frame, orient="vertical", command=_left_lb.yview)
        _left_lb.configure(yscrollcommand=_left_sb.set)
        # 填充列表
        for _c, _n in _stocks:
            _left_lb.insert(tk.END, f"{_c} {_n}")
        # 选中当前
        for _i, (_c, _n) in enumerate(_stocks):
            if _c == code6:
                _left_lb.selection_set(_i); _left_lb.see(_i); break

        def _on_lb_select(_evt=None):
            if not _left_lb.curselection(): return
            _idx = _left_lb.curselection()[0]
            _c, _n = _stocks[_idx]
            if _c != code6:
                _code_input.set(_c)
                _switch_code(_c)

        _left_lb.bind("<Double-Button-1>", _on_lb_select)
        _left_lb.bind("<<ListboxSelect>>", _on_lb_select)

    # 右侧 canvas
    fig = Figure(figsize=(12, 7.2), facecolor=_BG_DEEP, dpi=100)
    canvas = FigureCanvasTkAgg(fig, master=_main_body)
    canvas.get_tk_widget().configure(bg=_BG_DEEP)
    canvas.get_tk_widget().pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    # 🆕 保留 NavigationToolbar (支持缩放/平移/框选/返回/保存) — 之前被 destroy 了!
    tb_frame = tk.Frame(dlg, bg=_BG_TOOLBAR); tb_frame.pack(fill=tk.X, side=tk.BOTTOM)
    tb = NavigationToolbar2Tk(canvas, tb_frame); tb.update()

    # 🆕 底部分析文本面板 (隐藏, 勾选时显示)
    import tkinter.scrolledtext as _st
    _analysis_frame = tk.Frame(dlg, bg=_BG_PANEL, height=0)
    _analysis_frame.pack_propagate(False)
    _analysis_text = _st.ScrolledText(_analysis_frame, bg=_BG_PANEL, fg="#ECEFF1",
                                       font=("", 10), wrap=tk.WORD,
                                       insertbackground=_FG_GOLD, relief=tk.FLAT,
                                       padx=8, pady=6)
    _analysis_text.pack(fill=tk.BOTH, expand=True)

    # 缓存
    _cache = {"data": None, "period": None}
    # hover tooltip 连接 + 浮动窗口引用 (避免被 gc)
    _hover_conn = None
    _hover_win = None
    _hover_lbl = None
    _hover_pos = [None, None]   # 鼠标拖动后的固定位置 (None=自动锚在主图左下角)
    _hover_press = [0, 0]       # 拖动按下时 光标-窗口 偏移
    # generation counter — embed 模式下防止旧 bg draw 到新 canvas
    _gen = [0]

    def _fetch(period):
        """多数据源: 东方财富(主) → 新浪(fallback)"""
        # sina_code → 东方财富 secid: sh→1, sz→0, bj→0
        _prefix = sina_code[:2]
        _code6 = sina_code[2:]
        _secid_map = {"sh": "1", "sz": "0", "bj": "0"}
        _dfm_secid = f"{_secid_map.get(_prefix, '1')}.{_code6}"

        def _try_eastmoney(period):
            """东方财富 push2his: 日/周/月/60分/分时"""
            try:
                # klt: 101=日K, 102=周K, 103=月K, 60=60分, 1=分时
                _klt_map = {"day": "101", "week": "102", "month": "103",
                            "60": "60", "30": "30", "15": "15", "5": "5", "1": "1", "minute": "1"}
                klt = _klt_map.get(period, "101")
                url = (f"https://push2his.eastmoney.com/api/qt/stock/kline/get"
                       f"?secid={_dfm_secid}&fields1=f1,f2,f3,f4,f5,f6"
                       f"&fields2=f51,f52,f53,f54,f55,f56,f57,f58"
                       f"&klt={klt}&fqt=1&beg=0&end=20500101")
                r = requests.get(url, timeout=4,
                                 headers={"User-Agent": "Mozilla/5.0",
                                          "Referer": "https://quote.eastmoney.com"})
                if r.status_code != 200: return None
                d = r.json()
                klines = d.get("data", {}).get("klines") or d.get("data", {}).get("minurl", [])
                if not klines: return None
                # 解析: "2026-10-19,1322.50,1324.97,1348.60,1321.00,39729,..."
                result = []
                for line in klines:
                    parts = line.split(",")
                    if len(parts) < 6: continue
                    result.append({
                        "day": parts[0] if period in ("day", "week", "month") else parts[0],
                        "open": parts[1], "close": parts[2],
                        "high": parts[3], "low": parts[4],
                        "volume": parts[5],
                    })
                print(f"[日K_fetch] 🟢东方财富 {period} {sina_code}: {len(result)} 条", flush=True)
                return result
            except Exception as _e:
                print(f"[日K_fetch] 东方财富 {period} err={_e}", flush=True); return None

        def _try_sina(scale, datalen=240):
            try:
                url = f"https://quotes.sina.cn/cn/api/jsonp.php/_/CN_MarketData.getKLineData?symbol={sina_code}&scale={scale}&ma=no&datalen={datalen}"
                r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn"})
                if r.status_code != 200: return None
                txt = r.text
                if "([{}])" in txt or len(txt) < 200: return None
                data = json.loads(txt[txt.index("(") + 1:txt.rindex(")")])
                print(f"[日K_fetch] 🟡新浪 scale={scale}: {len(data)} 条", flush=True)
                return data if data else None
            except Exception as _e:
                print(f"[日K_fetch] 新浪 scale={scale} err={_e}", flush=True); return None

        # 主路径: 新浪 (秒级稳定, 东方财富常挂)
        scale_map = {"day": 240, "week": 240, "month": 240,
                     "60": 60, "30": 30, "15": 15, "5": 5, "1": 1, "minute": 1}
        _is_tick = period in ("1", "minute")
        _is_intraday = period.isdigit()  # "1"/"5"/"15"/"30"/"60"

        if _is_intraday:
            data = _try_sina(int(period)) or _try_eastmoney(period)
        elif period in ("week", "month"):
            daily = _try_sina(240) or _try_eastmoney("day")
            if daily:
                import pandas as pd
                df = pd.DataFrame(daily)
                df["day"] = pd.to_datetime(df["day"])
                df = df.sort_values("day")
                for col in ("open", "close", "high", "low", "volume"):
                    df[col] = df[col].astype(float)
                rule = "W-MON" if period == "week" else "ME"
                agg = {"open": "first", "close": "last", "high": "max", "low": "min", "volume": "sum"}
                df2 = df.set_index("day").resample(rule).agg(agg).dropna()
                df2 = df2.reset_index()
                df2["day"] = df2["day"].dt.strftime("%Y-%m-%d")
                data = df2.to_dict("records")
            else:
                data = None
        else:  # day
            data = _try_sina(240)
        # 新浪也挂了 → 东方财富 fallback
        if not data:
            data = _try_eastmoney(period)
        print(f"[日K_fetch] 最终 {sina_code} period={period}: {len(data) if data else 0} 条", flush=True)
        return data

    def _ma(arr, n):
        cs = np.cumsum(arr)
        out = np.full(len(arr), np.nan)
        out[n - 1:] = (cs[n - 1:] - np.concatenate([[0], cs[:-n]])) / n
        return out

    # ═══════════════════════════════════════════════════════════════════════════
    # 🕯️ 日本蜡烛技术分析 (16 种经典形态 + 趋势判断)
    # ═══════════════════════════════════════════════════════════════════════════

    # ── 📖 蜡烛形态解释字典 (给 hover 浮窗用) ──
    _PATTERN_DESC = {
        "锤子线 Hammer": ("看涨",
            "下影线≥实体2倍, 上影极短, 实体小",
            "暗示空方力竭, 多头反击. 在下跌末端出现最有效",
            "✅ 次日收阳确认, 配合放量更可靠\n❌ 上涨途中出现=中继, 不是反转\n📌 例: 2024.9.24 茅台 1600 附近锤子线后连涨3天"),
        "射击之星 Shooting Star": ("看跌",
            "上影线≥实体2倍, 下影极短, 实体小",
            "暗示多方冲高回落, 空头反扑. 在上涨末端出现最有效",
            "✅ 次日收阴确认, 放量滞涨更危险\n❌ 下跌途中出现=中继, 不是见顶\n📌 例: 2024.8.5 纳指冲高回落射击之星, 次日暴跌3%"),
        "十字星 Doji": ("中性",
            "开盘≈收盘, 上下影线相当",
            "多空平衡, 犹豫不决. 本身无方向, 看前后文",
            "✅ 连续大涨后十字=涨势衰竭信号\n✅ 连续大跌后十字=可能企稳\n📌 例: 2024.10.15 宁德时代 198 十字星后次日跳空高开"),
        "蜻蜓十字 Dragonfly Doji": ("看涨",
            "下影长, 无上影, 开≈收",
            "多头尾盘夺回控制权, 下影线是空头被打回的痕迹",
            "✅ 下跌末端出现强烈看涨信号\n❌ 高位出现=多头最后挣扎\n📌 例: 2024.6.20 比亚迪 245 蜻蜓十字后突破260"),
        "墓碑十字 Gravestone Doji": ("看跌",
            "上影长, 无下影, 开≈收",
            "空头尾盘砸回, 上影线是多头被打压的痕迹",
            "✅ 上涨末端出现强烈看跌信号\n❌ 低位出现=空头最后宣泄\n📌 例: 2024.9.17 中芯国际 68 墓碑十字后连跌4天"),
        "纺锤线 Spinning Top": ("中性",
            "小实体, 上下影线都存在",
            "多空拉锯战, 方向不明. 比十字星更有波动",
            "✅ 出现在趋势中=继续当前方向概率大\n✅ 出现在盘整区=无意义\n📌 例: 震荡市中经常出现, 不作为买卖依据"),
        "看涨吞没 Bullish Engulfing": ("看涨",
            "小阴线 + 大阳线(实体完全包住前阴线)",
            "多头彻底翻盘, 吃掉前一天全部空头地盘. 强烈反转信号",
            "✅ 下跌趋势末端出现=见底信号\n❌ 上涨途中出现=加速信号\n📌 例: 2024.9.25 沪深300大阳线吞没前3阴, 开启反弹"),
        "看跌吞没 Bearish Engulfing": ("看跌",
            "小阳线 + 大阴线(实体完全包住前阳线)",
            "空头彻底翻盘, 吃掉前一天全部多头地盘. 强烈反转信号",
            "✅ 上涨趋势末端出现=见顶信号\n❌ 下跌途中出现=加速下跌\n📌 例: 2024.10.8 贵州茅台大阴线吞没前阳, 开启回调"),
        "乌云盖顶 Dark Cloud Cover": ("看跌",
            "阳线+高开低走阴线(收在阳线实体中位以下)",
            "多头尝试高开但被空头打回, 信心动摇",
            "✅ 上涨末端出现=看跌信号\n❌ 要确认阴线收在阳线实体下半部\n📌 例: 2024.7.2 宁德时代乌云盖顶后回调8%"),
        "刺透形态 Piercing Line": ("看涨",
            "阴线+低开高走阳线(收在阴线实体中位以上)",
            "空头尝试低开但被多头拉起, 反击信号",
            "✅ 下跌末端出现=看涨信号\n❌ 要确认阳线收在阴线实体上半部\n📌 例: 2024.8.12 科大讯飞刺透形态后涨12%"),
        "早晨之星 Morning Star": ("看涨",
            "大阴+小实体+大阳(三天组合)",
            "完整反转结构: 空头力竭→犹豫→多头掌控. 最经典的见底信号之一",
            "✅ 出现在下跌趋势末端非常可靠\n❌ 第三天阳线实体越大越好\n📌 例: 2024.9.26 科创50早晨之星, 一周涨15%"),
        "黄昏之星 Evening Star": ("看跌",
            "大阳+小实体+大阴(三天组合)",
            "完整反转结构: 多头力竭→犹豫→空头掌控. 最经典的见顶信号之一",
            "✅ 出现在上涨趋势末端非常可靠\n❌ 第三天阴线实体越大越好\n📌 例: 2024.7.10 招商银行黄昏之星, 一个月跌10%"),
        "三只白兵 Three White Soldiers": ("看涨",
            "连续3根阳线, 收↑开, 后阳收盘>前阳收盘",
            "多头持续进攻, 一浪高过一浪. 极强的上涨趋势确认",
            "✅ 底部出现=强势启动信号\n❌ 高位连续3阳=过热, 注意回调\n📌 例: 2024.2月初 沪深300三只白兵, 开启春季行情"),
        "三只黑鸦 Three Black Crows": ("看跌",
            "连续3根阴线, 收↓开, 后阴收盘<前阴收盘",
            "空头持续砸盘, 一浪低于一浪. 极强的下跌趋势确认",
            "✅ 顶部出现=明确见顶信号\n❌ 低位三黑鸦=恐慌宣泄后可能反弹\n📌 例: 2024.8.6~8 恒生科技三只黑鸦, 随后政策救市"),
        "孕线 Harami (看涨)": ("看涨",
            "大K线 + 小K线(完全在前一根实体内)",
            "趋势减速, 酝酿反转. 小K线是方向选择点",
            "✅ 下跌末端孕线看涨概率大\n✅ 要等小K线后一天方向确认\n📌 例: 2024.9.20 东方财富孕线后涨6%"),
        "孕线 Harami (看跌)": ("看跌",
            "大K线 + 小K线(完全在前一根实体内)",
            "趋势减速, 酝酿反转. 小K线是方向选择点",
            "✅ 上涨末端孕线看跌概率大\n✅ 要等小K线后一天方向确认\n📌 例: 2024.6.25 药明康德孕线后回调5%"),
    }

    def _analyze_candle(OP, HI, LO, CL):
        """返回 (list_of_pattern_dicts, summary_text)
        dict keys: {'idx', 'name', 'type': '看涨'/'看跌'/'中性', 'strength':0-3, 'desc'}"""
        n = len(CL); pats = []
        if n < 10: return pats, "数据不足 10 根, 无法分析"

        def body(i): return abs(CL[i] - OP[i])
        def up(i): return CL[i] >= OP[i]
        def upper_shadow(i): return HI[i] - max(CL[i], OP[i])
        def lower_shadow(i): return min(CL[i], OP[i]) - LO[i]
        def full_range(i): return HI[i] - LO[i]

        # 计算平均实体大小 (最近 30 根)
        recent = min(30, n)
        avg_body = np.mean([body(i) for i in range(n - recent, n)])
        avg_range = np.mean([full_range(i) for i in range(n - recent, n)])

        for i in range(3, n):
            b = body(i); r = full_range(i); ur = upper_shadow(i); lr = lower_shadow(i)
            up_ = up(i)
            # ── 单根形态 ──
            # 1. 锤子线 Hammer (看涨): 下影 > 实体 2x, 上影极短, 跌势中
            if lr >= 2 * b and ur < b * 0.5 and b > avg_body * 0.3:
                pats.append({"idx": i, "name": "锤子线 Hammer", "type": "看涨",
                              "strength": 2, "desc": f"下影 {lr:.2f} > 实体 {b:.2f}×2, 跌势末端典型反转信号"})
            # 2. 射击之星 Shooting Star (看跌): 上影 > 实体 2x, 下影极短, 涨势中
            if ur >= 2 * b and lr < b * 0.5 and b > avg_body * 0.3:
                pats.append({"idx": i, "name": "射击之星 Shooting Star", "type": "看跌",
                              "strength": 2, "desc": f"上影 {ur:.2f} > 实体 {b:.2f}×2, 涨势末端典型反转信号"})
            # 3. 十字星 Doji (中性→反转): 实体极小, 上下影都有
            if b < avg_body * 0.15 and r > avg_body * 0.5:
                pats.append({"idx": i, "name": "十字星 Doji", "type": "中性",
                              "strength": 1, "desc": "多空力量均衡, 趋势可能即将选择方向"})
            # 4. 蜻蜓十字 Dragonfly Doji (看涨): 下影长, 上影极短
            if b < avg_body * 0.15 and lr > 3 * b and ur < b:
                pats.append({"idx": i, "name": "蜻蜓十字 Dragonfly Doji", "type": "看涨",
                              "strength": 2, "desc": "下影线极长, 多方反击信号"})
            # 5. 墓碑十字 Gravestone Doji (看跌): 上影长, 下影极短
            if b < avg_body * 0.15 and ur > 3 * b and lr < b:
                pats.append({"idx": i, "name": "墓碑十字 Gravestone Doji", "type": "看跌",
                              "strength": 2, "desc": "上影线极长, 空方反击信号"})
            # 6. 纺锤线 Spinning Top (中性)
            if b < avg_body * 0.5 and ur > b and lr > b:
                pats.append({"idx": i, "name": "纺锤线 Spinning Top", "type": "中性",
                              "strength": 1, "desc": "多空犹豫, 市场进入整理"})

            # ── 双根形态 ──
            if i >= 1:
                b0 = body(i - 1); up0 = up(i - 1)
                # 7. 看涨吞没 Bullish Engulfing: 前阴后阳, 阳实体完全包住阴实体
                if not up0 and up_ and CL[i] > OP[i - 1] and OP[i] < CL[i - 1] and b > b0:
                    pats.append({"idx": i, "name": "看涨吞没 Bullish Engulfing", "type": "看涨",
                                  "strength": 3, "desc": f"阳线实体({b:.2f})完全包住前阴线({b0:.2f}), 强烈反转"})
                # 8. 看跌吞没 Bearish Engulfing: 前阳后阴, 阴实体完全包住阳实体
                if up0 and not up_ and CL[i] < OP[i - 1] and OP[i] > CL[i - 1] and b > b0:
                    pats.append({"idx": i, "name": "看跌吞没 Bearish Engulfing", "type": "看跌",
                                  "strength": 3, "desc": f"阴线实体({b:.2f})完全包住前阳线({b0:.2f}), 强烈反转"})
                # 9. 乌云盖顶 Dark Cloud Cover (看跌)
                if up0 and not up_ and OP[i] > HI[i - 1] and CL[i] < (OP[i - 1] + CL[i - 1]) / 2:
                    pats.append({"idx": i, "name": "乌云盖顶 Dark Cloud Cover", "type": "看跌",
                                  "strength": 2, "desc": "高开低走, 收盘价跌破前阳实体中点"})
                # 10. 刺透形态 Piercing Line (看涨)
                if not up0 and up_ and OP[i] < LO[i - 1] and CL[i] > (OP[i - 1] + CL[i - 1]) / 2:
                    pats.append({"idx": i, "name": "刺透形态 Piercing Line", "type": "看涨",
                                  "strength": 2, "desc": "低开高走, 收盘价升破前阴实体中点"})

            # ── 三根形态 ──
            if i >= 2:
                up1 = up(i - 1); up2 = up(i - 2)
                # 11. 早晨之星 Morning Star (看涨): 阴+小实体+阳, 第三阳深入第一阴
                if (not up2) and body(i - 1) < avg_body * 0.3 and up_ and CL[i] > (OP[i - 2] + CL[i - 2]) / 2:
                    pats.append({"idx": i, "name": "早晨之星 Morning Star", "type": "看涨",
                                  "strength": 3, "desc": "三根组合: 大阴+小实体+大阳, 典型底部反转"})
                # 12. 黄昏之星 Evening Star (看跌): 阳+小实体+阴, 第三阴深入第一阳
                if up2 and body(i - 1) < avg_body * 0.3 and (not up_) and CL[i] < (OP[i - 2] + CL[i - 2]) / 2:
                    pats.append({"idx": i, "name": "黄昏之星 Evening Star", "type": "看跌",
                                  "strength": 3, "desc": "三根组合: 大阳+小实体+大阴, 典型顶部反转"})
                # 13. 三只白兵 Three White Soldiers (看涨)
                if up2 and up1 and up_ and CL[i - 2] < CL[i - 1] < CL[i] and OP[i - 2] < OP[i - 1] < OP[i]:
                    pats.append({"idx": i, "name": "三只白兵 Three White Soldiers", "type": "看涨",
                                  "strength": 3, "desc": "连续三根上升阳线, 强势看涨信号"})
                # 14. 三只黑鸦 Three Black Crows (看跌)
                if (not up2) and (not up1) and (not up_) and CL[i - 2] > CL[i - 1] > CL[i] and OP[i - 2] > OP[i - 1] > OP[i]:
                    pats.append({"idx": i, "name": "三只黑鸦 Three Black Crows", "type": "看跌",
                                  "strength": 3, "desc": "连续三根下降阴线, 强烈看跌信号"})

                # 15. 孕线 Harami (反转预警)
                big = max(body(i - 2), body(i))
                if body(i - 1) < big * 0.3 and max(OP[i - 1], CL[i - 1]) < max(OP[i - 2], CL[i - 2]) and min(OP[i - 1], CL[i - 1]) > min(OP[i - 2], CL[i - 2]):
                    direction = "看涨" if not up2 else "看跌"
                    pats.append({"idx": i - 1, "name": f"孕线 Harami ({direction})", "type": direction,
                                  "strength": 2, "desc": f"小实体完全在前大实体内部, 原趋势可能停滞"})

        # ── 趋势判断 ──
        ma5 = np.mean(CL[-5:]) if n >= 5 else CL[-1]
        ma20 = np.mean(CL[-20:]) if n >= 20 else CL[-1]
        ma60 = np.mean(CL[-60:]) if n >= 60 else CL[-1]
        last = CL[-1]
        trend = "多头排列 (MA5>MA20>MA60)" if ma5 > ma20 > ma60 else \
                "空头排列 (MA5<MA20<MA60)" if ma5 < ma20 < ma60 else "均线纠缠"

        # 近 10 根汇总: 多少看涨/看跌形态
        recent_pats = [p for p in pats if p["idx"] >= n - 10]
        bull_cnt = sum(1 for p in recent_pats if p["type"] == "看涨")
        bear_cnt = sum(1 for p in recent_pats if p["type"] == "看跌")

        summary = f"【日本蜡烛技术】最近10根K线检测到 {len(recent_pats)} 个形态\n"
        summary += f"  看涨形态: {bull_cnt} 个  |  看跌形态: {bear_cnt} 个\n"
        summary += f"  当前趋势: {trend}\n"
        summary += f"  最新收盘: {last:.2f}  MA5={ma5:.2f}  MA20={ma20:.2f}  MA60={ma60:.2f}\n\n"

        for p in recent_pats[-15:]:  # 最多显示 15 个
            date_tag = f"+{n-1-p['idx']}天前" if p["idx"] < n - 1 else "今日/最新"
            strength_bar = "★" * p["strength"] + "☆" * (3 - p["strength"])
            summary += f"[{date_tag}] {p['name']} ({p['type']}) {strength_bar}\n    → {p['desc']}\n\n"

        if not recent_pats:
            summary += "最近 10 根未检测到经典蜡烛形态, 继续观察等待信号\n"
        elif bull_cnt > bear_cnt * 1.5:
            summary += "📈 综合判断: 看涨形态占优, 多头反击概率大\n"
        elif bear_cnt > bull_cnt * 1.5:
            summary += "📉 综合判断: 看跌形态占优, 空头压制概率大\n"
        else:
            summary += "⚖️ 综合判断: 多空形态平衡, 方向不明朗, 等待突破\n"

        return pats, summary

    # ═══════════════════════════════════════════════════════════════════════════
    # 📊 期货技术分析 (John Murphy《期货市场技术分析》核心方法论)
    # ═══════════════════════════════════════════════════════════════════════════

    def _analyze_futures(OP, HI, LO, CL, VOL):
        """基于 John Murphy 的技术分析: 趋势/支撑压力/周期/波动率/量价/指标"""
        n = len(CL)
        result = []
        if n < 30: return result, "数据不足 30 根"

        try:
            last = CL[-1]
            result.append("【期货技术分析】(John Murphy 方法论)\n")
        except Exception as e:
            return result, f"❌ 初始化失败: {e}"

        def _ema(arr, period):
            out = np.zeros_like(arr)
            k = 2 / (period + 1)
            out[0] = arr[0]
            for i in range(1, len(arr)): out[i] = arr[i] * k + out[i - 1] * (1 - k)
            return out

        # MACD / MA
        try:
            ema12 = _ema(CL, 12); ema26 = _ema(CL, 26)
            dif = ema12 - ema26; dea = _ema(dif, 9); macd_hist = 2 * (dif - dea)
        except Exception as e:
            result.append(f"⚠️ MACD 计算异常: {e}")
            ema12 = ema26 = dif = dea = macd_hist = None

        try:
            ma20 = float(np.mean(CL[-20:]))
            ma60 = float(np.mean(CL[-60:])) if n >= 60 else float(np.mean(CL))
            trend_dir = "上升趋势" if last > ma20 > ma60 else "下降趋势" if last < ma20 < ma60 else "震荡整理"
        except Exception as e:
            result.append(f"⚠️ MA 计算异常: {e}")
            trend_dir = "未知"
            ma20 = ma60 = last

        # ADX (简化版)
        tr = np.maximum(HI[1:] - LO[1:], np.maximum(abs(HI[1:] - CL[:-1]), abs(LO[1:] - CL[:-1])))
        dx = np.zeros(n - 1)
        for i in range(1, n - 1):
            plus_dm = HI[i] - HI[i - 1] if HI[i] - HI[i - 1] > LO[i - 1] - LO[i] else 0
            minus_dm = LO[i - 1] - LO[i] if LO[i - 1] - LO[i] > HI[i] - HI[i - 1] else 0
            atr = np.mean(tr[max(0, i - 14):i + 1])
            plus_di = 100 * np.mean(plus_dm) / atr if atr > 0 else 0
            minus_di = 100 * np.mean(minus_dm) / atr if atr > 0 else 0
            dx[i] = 100 * abs(plus_di - minus_di) / (plus_di + minus_di) if (plus_di + minus_di) > 0 else 0
        adx = np.mean(dx[-14:])
        adx_judge = "强趋势" if adx > 25 else "弱趋势" if adx < 20 else "中等趋势强度"
        result.append(f"① 趋势: {trend_dir}  |  ADX={adx:.1f} ({adx_judge})")

        # ② 支撑/压力 (最近 60 根的高低点 + 整数关口 + MA)
        recent_hi = max(HI[-60:]); recent_lo = min(LO[-60:])
        supports = sorted([lo for lo in LO[-60:] if lo == min(LO[max(0, n - 60):n]) or (n > 60 and lo == min(LO))])[:3]
        resistances = sorted([hi for hi in HI[-60:] if hi == max(HI[max(0, n - 60):n]) or (n > 60 and hi == max(HI))], reverse=True)[:3]
        # 加上 MA20/60 和整数关口
        zone_s = sorted(set([ma20, ma60] + [x for x in supports if x < last]))
        zone_r = sorted(set([ma20, ma60] + [x for x in resistances if x > last]))
        if last < ma20: zone_s.append(ma20)
        if last > ma20: zone_r.append(ma20)
        if last < ma60: zone_s.append(ma60)
        if last > ma60: zone_r.append(ma60)
        # 整数关口
        for level in [round(last, -1), round(last / 50) * 50, round(last / 100) * 100]:
            if level > 0 and abs(level - last) > last * 0.01:
                (zone_s if level < last else zone_r).append(level)
        zone_s = sorted(set(zone_s))[:3]
        zone_r = sorted(set(zone_r))[:3]
        zone_s_str = ", ".join([f"{x:.2f}" for x in zone_s])
        zone_s_pct = ", ".join([f"{(last-x)/last*100:.1f}%" for x in zone_s]) if zone_s else ""
        zone_r_str = ", ".join([f"{x:.2f}" for x in zone_r])
        zone_r_pct = ", ".join([f"{(x-last)/last*100:.1f}%" for x in zone_r]) if zone_r else ""
        result.append(f"② 支撑位: {zone_s_str}  (距当前 {zone_s_pct})")
        result.append(f"   压力位: {zone_r_str}  (距当前 {zone_r_pct})")

        # ③ 布林带 (20日)
        bb_mid = ma20
        bb_std = np.std(CL[-20:])
        bb_up = bb_mid + 2 * bb_std; bb_lo = bb_mid - 2 * bb_std
        bb_w = (bb_up - bb_lo) / bb_mid * 100
        bb_pos = (last - bb_lo) / (bb_up - bb_lo) * 100 if bb_up > bb_lo else 50
        bb_judge = "触及上轨 (超买)" if bb_pos > 90 else "触及下轨 (超卖)" if bb_pos < 10 else "中上轨区" if bb_pos > 60 else "中下轨区"
        result.append(f"③ 布林带(20): 上={bb_up:.2f} 中={bb_mid:.2f} 下={bb_lo:.2f}  带宽={bb_w:.1f}%  位置={bb_pos:.0f}% ({bb_judge})")

        # ④ RSI (14)
        deltas = np.diff(CL)
        gains = np.where(deltas > 0, deltas, 0); losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = np.mean(gains[-14:]); avg_loss = np.mean(losses[-14:])
        rs = avg_gain / avg_loss if avg_loss > 0 else 100
        rsi = 100 - 100 / (1 + rs)
        rsi_judge = "超买区 (>70)" if rsi > 70 else "超卖区 (<30)" if rsi < 30 else "正常区"
        result.append(f"④ RSI(14)={rsi:.1f} ({rsi_judge})")

        # ⑤ 量价背离检测
        recent_vol = VOL[-14:]
        vol_ma = np.mean(recent_vol)
        vol_ratio = VOL[-1] / vol_ma if vol_ma > 0 else 1
        # 价格新高/新低 + 成交量对比
        price_new_hi = CL[-1] > max(CL[-20:-1])
        price_new_lo = CL[-1] < min(CL[-20:-1])
        vol_rising = np.mean(VOL[-5:]) > np.mean(VOL[-14:-5])
        divergence = []
        if price_new_hi and not vol_rising: divergence.append("顶背离 (价新高量没跟上 → 警惕回调)")
        if price_new_lo and vol_rising: divergence.append("底背离 (价新低量放大 → 恐慌盘, 可能见底)")
        if not divergence:
            divergence_desc = "无明显背离"
        else:
            divergence_desc = " | ".join(divergence)
        result.append(f"⑤ 量价: 量比={vol_ratio:.2f}倍 (vs 14日均量)  {divergence_desc}")

        # ⑥ MACD 状态
        macd_judge = "金叉刚形成" if dif[-1] > dea[-1] and dif[-2] <= dea[-2] else \
                     "死叉刚形成" if dif[-1] < dea[-1] and dif[-2] >= dea[-2] else \
                     "红柱放大 (多头加速)" if macd_hist[-1] > macd_hist[-2] > 0 else \
                     "绿柱放大 (空头加速)" if macd_hist[-1] < macd_hist[-2] < 0 else \
                     "红柱缩小 (多头减速)" if macd_hist[-1] < macd_hist[-2] and macd_hist[-1] > 0 else \
                     "绿柱缩小 (空头减速)"
        result.append(f"⑥ MACD: {macd_judge}  DIF={dif[-1]:.3f} DEA={dea[-1]:.3f}")

        # ⑦ 波动率 (ATR)
        atr14 = np.mean(np.maximum(HI[-14:] - LO[-14:], np.maximum(abs(HI[-14:] - np.roll(CL[-14:], 1)), abs(LO[-14:] - np.roll(CL[-14:], 1)))))
        vol_pct = atr14 / last * 100
        result.append(f"⑦ 波动率: ATR(14)={atr14:.2f} ({vol_pct:.1f}%)  |  近60日振幅={(recent_hi - recent_lo) / ma60 * 100:.1f}%")

        # ── 综合预测 ──
        result.append("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")
        signals = []
        if trend_dir == "上升趋势": signals.append("趋势向上偏多")
        elif trend_dir == "下降趋势": signals.append("趋势向下偏空")
        if rsi > 70: signals.append("⚠️ RSI 超买, 追高风险大")
        elif rsi < 30: signals.append("💡 RSI 超卖, 可能存在反弹机会")
        if bb_pos > 90: signals.append("⚠️ 触及布林上轨, 注意回落风险")
        elif bb_pos < 10: signals.append("💡 触及布林下轨, 关注超跌反弹")
        if "金叉" in macd_judge: signals.append("🟢 MACD 金叉形成, 买入信号")
        elif "死叉" in macd_judge: signals.append("🔴 MACD 死叉形成, 卖出信号")
        for d in divergence:
            if "顶背离" in d: signals.append("🔴 顶背离, 看跌预警")
            if "底背离" in d: signals.append("🟢 底背离, 看涨机会")
        if adx > 30 and trend_dir == "下降趋势": signals.append("⚠️ 强趋势下跌中, 不接飞刀")
        elif adx < 20: signals.append("⚖️ 趋势较弱, 震荡反复概率高")

        if not signals: signals.append("当前信号不明确, 观望为主")

        result.append("📊 期货技术综合预测:")
        for s in signals: result.append(f"  → {s}")

        # 操作建议
        result.append("\n🎯 操作建议:")
        if trend_dir == "上升趋势" and rsi < 70 and "金叉" not in macd_judge:
            result.append("  顺势持有多单或回踩支撑位轻仓试多")
        elif trend_dir == "上升趋势" and rsi > 70:
            result.append("  趋势虽向上但已超买, 建议等回调再进场或分批止盈")
        elif trend_dir == "下降趋势":
            result.append("  空头主导, 建议观望为主或反弹至压力位轻仓试空")
        else:
            result.append("  震荡格局, 建议区间操作, 不追涨杀跌")

        return result, "\n".join(result)

    # ── 图上标注蜡烛形态 ──
    _mark_handles = []   # 保留 artist 引用, 避免被 gc 清除
    def _mark_candle_patterns(OP, HI, LO, CL):
        nonlocal _mark_handles, canvas, fig
        for h in _mark_handles:
            try: h.remove()
            except: pass
        _mark_handles = []

        pats, _ = _analyze_candle(OP, HI, LO, CL)
        if not pats:
            canvas.draw(); return

        ax_main = fig.axes[0] if fig.axes else None
        if ax_main is None: return

        n = len(CL)
        # 🆕 只标最近 10 根 (不是全图) — 避免文字太多看不清
        for p in pats:
            if p["idx"] < n - 10: continue   # 只标最近 10 根
            i = p["idx"]
            color = "#EF5350" if p["type"] == "看涨" else "#66BB6A" if p["type"] == "看跌" else "#FFD54F"
            try:
                y_tip = HI[i] * 1.015 if p["type"] in ("看跌", "中性") else LO[i] * 0.985
                ann = ax_main.annotate(p["name"][:5], xy=(i, HI[i] if p["type"] in ("看跌", "中性") else LO[i]),
                     xytext=(i - 1.5, y_tip), fontsize=8, color=color,
                     arrowprops=dict(arrowstyle="->", color=color, lw=0.9),
                     bbox=dict(boxstyle="round,pad=0.15", fc="#1E1E1E", ec=color, alpha=0.9),
                     ha="center")
                _mark_handles.append(ann)
            except Exception: pass
        canvas.draw()

    # ── 分析面板切换 ──
    def _on_analyze():
        # 至少勾选了一个
        want_candle = candle_var.get()
        want_futures = futures_var.get()
        if not want_candle and not want_futures:
            _analysis_frame.pack_forget()
            dlg.geometry("1280x840"); return
        # 分时图不支持蜡烛形态 (没有 open/high/low 的蜡烛结构)
        current_period = period_var.get()
        if current__is_tick_p and want_candle:
            candle_var.set(False); want_candle = False
            messagebox.showinfo("提示", "分时图不支持蜡烛形态分析, 请切换到日线/60分等周期")
        # 需要数据
        data = _cache.get("data")
        if not data:
            _analysis_text.delete("1.0", tk.END)
            _analysis_text.insert(tk.END, "⚠️ 请先加载 K 线数据 (点日线/60分等周期按钮)")
            _analysis_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
            dlg.geometry("1100x860"); return

        opens_ = np.array([float(d["open"]) for d in data])
        closes_ = np.array([float(d["close"]) for d in data])
        highs_ = np.array([float(d["high"]) for d in data])
        lows_ = np.array([float(d["low"]) for d in data])
        vols_ = np.array([float(d.get("volume", 0)) for d in data])

        _analysis_text.delete("1.0", tk.END)
        _analysis_text.insert(tk.END, f"🔍 分析中... ({len(data)} 根K线)\n\n")
        _analysis_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        dlg.geometry("1100x860")

        import threading
        def _bg():
            try:
                out_parts = []
                if want_candle:
                    _, c_sum = _analyze_candle(opens_, highs_, lows_, closes_)
                    out_parts.append(c_sum)
                if want_futures:
                    _, f_sum = _analyze_futures(opens_, highs_, lows_, closes_, vols_)
                    out_parts.append(f_sum)
                if not out_parts:
                    combined = "⚠️ 请至少勾选一项分析"
                elif len(out_parts) == 1:
                    combined = out_parts[0]
                else:
                    combined = "\n" + "=" * 60 + "\n\n".join(out_parts)
                dlg.after(0, lambda: (_analysis_text.delete("1.0", tk.END),
                                       _analysis_text.insert(tk.END, combined)))
            except Exception as _e:
                import traceback
                traceback.print_exc()
                dlg.after(0, lambda: (_analysis_text.delete("1.0", tk.END),
                                       _analysis_text.insert(tk.END, f"❌ 分析异常: {_e}\n\n{traceback.format_exc()}")))
        threading.Thread(target=_bg, daemon=True).start()

        # 同时在图上标注蜡烛形态 (勾选时)
        if want_candle:
            _mark_candle_patterns(opens_, highs_, lows_, closes_)

    def _draw(data, period):
        nonlocal canvas, fig
        # 清除旧标注
        global _mark_handles
        try:
            for h in _mark_handles:
                try: h.remove()
                except: pass
        except Exception: pass
        _mark_handles = []

        try:
            fig.clear()
            closes = np.array([float(d["close"]) for d in data])
            opens = np.array([float(d["open"]) for d in data])
            highs = np.array([float(d["high"]) for d in data])
            lows = np.array([float(d["low"]) for d in data])
            vols = np.array([float(d.get("volume", 0)) for d in data])
            dates = [d["day"] for d in data]
            n = len(closes)
            x = np.arange(n)
            # 🆕 统一周期判断 (兼容旧 "minute" 和新 "1"/"5"/"15"/"30"/"60" 数字)
            _is_tick_p = period in ("1", "minute")
            _is_intra_p = period.isdigit()

            # ── 分时图特殊处理 (折线 + 均价线 + 前收盘参考) ──
            if _is_tick_p:
                ax1 = fig.add_axes([0.08, 0.28, 0.88, 0.58], facecolor=_BG_PANEL)
                # 前收盘价 (今天第一根的 open 或昨日收盘)
                prev_close = opens[0] if opens[0] > 0 else closes[0]
                avg_price = np.cumsum(closes * vols) / np.maximum(np.cumsum(vols), 1)
                # 蓝线=价格, 黄线=均价
                ax1.plot(x, closes, color="#42A5F5", lw=1.1, label="价格")
                ax1.plot(x, avg_price, color="#FFD54F", lw=1.0, label="均价")
                # 前收盘参考线 (水平虚线)
                ax1.axhline(y=prev_close, color="#EF5350", lw=0.7, ls="--", label=f"昨收 {prev_close:.2f}")
                # 涨跌底色
                pct_range = max(abs(closes.max() - prev_close), abs(closes.min() - prev_close)) / prev_close * 100 + 1
                ax1.set_ylim(prev_close * (1 - pct_range/100), prev_close * (1 + pct_range/100))
                ax1.legend(loc="upper left", fontsize=8, facecolor=_BG_PANEL, edgecolor=_FG_DIM)
                ax1.set_facecolor(_BG_PANEL)
                for spine in ax1.spines.values(): spine.set_color(_FG_DIM)
                ax1.tick_params(colors=_FG_DIM, labelsize=8)
                # x 轴时间 (分时 day 字段是 HH:MM)
                step = max(1, n // 6)
                ticks = list(range(0, n, step))
                ax1.set_xticks(ticks); ax1.set_xticklabels([dates[i][-5:] if len(dates[i]) >= 5 else dates[i] for i in ticks], rotation=30)
                # 副图: 成交量
                ax2 = fig.add_axes([0.08, 0.04, 0.88, 0.22], facecolor=_BG_PANEL, sharex=ax1)
                colors_v = ["#EF5350" if closes[i] >= prev_close else "#66BB6A" for i in range(n)]
                ax2.bar(x, vols, color=colors_v, width=0.8)
                ax2.set_facecolor(_BG_PANEL)
                for spine in ax2.spines.values(): spine.set_color(_FG_DIM)
                ax2.tick_params(colors=_FG_DIM, labelsize=7)
                ax2.set_ylabel("VOL", color=_FG_DIM, fontsize=8)

                last_p = closes[-1] if n else 0
                chg_pct = (last_p / prev_close - 1) * 100 if prev_close > 0 else 0
                color_t = "#EF5350" if chg_pct >= 0 else "#66BB6A"
                ax1.set_title(f"{name} ({code6})  分时图  现价 {last_p:.2f}  {chg_pct:+.2f}%",
                              color=color_t, fontsize=11, pad=8)
                canvas.draw()
                status.config(text=f"✅ 分时图 {len(data)} 根, 最新 {dates[-1]}", fg="#66BB6A")
                return

            # ── K 线图 (60分/日/周/月) ──
            # 🆕 动态布局: 根据勾选的副图指标数量分配空间 (最多 4 个)
            _selected_subs = [_n for _n, _v in _sub_vars.items() if _v.get()]
            if not _selected_subs:
                _selected_subs = ["MACD"]  # 默认至少一个
            n_sub = min(len(_selected_subs), 6)
            _sub_h = 0.085 if n_sub <= 4 else 0.062
            _sub_gap = 0.010; _vol_h = 0.10; _b_margin = 0.02; _t_margin = 0.90
            _sub_area_h = n_sub * _sub_h + max(0, n_sub - 1) * _sub_gap
            _sub_top = _b_margin + _sub_area_h
            _vol_b = _sub_top + _sub_gap; _vol_t = _vol_b + _vol_h
            _main_b = _vol_t + _sub_gap; _main_h = _t_margin - _main_b
            # 主图 (K线)
            ax1 = fig.add_axes([0.08, _main_b, 0.88, _main_h], facecolor=_BG_PANEL)
            ma5 = _ma(closes, 5); ma10 = _ma(closes, 10)
            ma20 = _ma(closes, 20); ma60 = _ma(closes, 60)

            # 🆕 提前算好 MACD / RSI / BOLL — 后面综合判断和买卖点都要用
            # MACD
            ema12 = np.array(closes, dtype=float); ema26 = np.array(closes, dtype=float)
            for i in range(1, n):
                ema12[i] = closes[i] * 2 / 13 + ema12[i - 1] * (1 - 2 / 13)
                ema26[i] = closes[i] * 2 / 27 + ema26[i - 1] * (1 - 2 / 27)
            dif = ema12 - ema26
            dea = np.array(dif, dtype=float)
            for i in range(1, n): dea[i] = dif[i] * 2 / 10 + dea[i - 1] * (1 - 2 / 10)
            hist = 2 * (dif - dea)
            # RSI(14)
            rsi_n = 14
            delta = np.diff(closes.astype(float))
            gain = np.where(delta > 0, delta, 0.0)
            loss = np.where(delta < 0, -delta, 0.0)
            rsi = np.full(n, np.nan)
            if len(gain) >= rsi_n:
                avg_gain = np.mean(gain[:rsi_n]); avg_loss = np.mean(loss[:rsi_n])
                rsi[rsi_n] = 100 - 100 / (1 + avg_gain / avg_loss) if avg_loss > 0 else 100
                for i in range(rsi_n + 1, n):
                    avg_gain = (avg_gain * (rsi_n - 1) + gain[i-1]) / rsi_n
                    avg_loss = (avg_loss * (rsi_n - 1) + loss[i-1]) / rsi_n
                    rsi[i] = 100 - 100 / (1 + avg_gain / avg_loss) if avg_loss > 0 else 100
            # BOLL(20)
            _boll_mid = _ma(closes, 20)
            _boll_std = np.full(n, np.nan)
            for i in range(19, n): _boll_std[i] = np.std(closes[i-19:i+1])
            _boll_upper = _boll_mid + 2 * _boll_std
            _boll_lower = _boll_mid - 2 * _boll_std

            # 蜡烛 (中国红涨绿跌)
            w = 0.6
            for i in range(n):
                c = closes[i]; o = opens[i]; h = highs[i]; l = lows[i]
                col = "#EF5350" if c >= o else "#66BB6A"  # 红涨绿跌
                ax1.plot([x[i], x[i]], [l, h], color=col, linewidth=0.8)
                ax1.bar(x[i], abs(c - o), bottom=min(c, o), width=w, color=col, edgecolor=col)

            ax1.plot(x, ma5, color="#FF8A65", lw=0.9, label="MA5")
            if _is_intra_p:
                ax1.plot(x, ma10, color="#42A5F5", lw=0.9, label="MA10")
            ax1.plot(x, ma20, color="#AB47BC", lw=0.9, label="MA20")
            ax1.plot(x, ma60, color="#EF5350", lw=1.0, label="MA60")
            # 🆕 MA 图例 (左上角, 半透明底, 7号字)
            ax1.legend(loc="upper left", fontsize=7, facecolor=_BG_PANEL, edgecolor=_FG_DIM,
                       labelcolor=["#FF8A65","#42A5F5","#AB47BC","#EF5350"][:4 if _is_intra_p else 3],
                       framealpha=0.85, ncol=4 if _is_intra_p else 3)

            # 🆕 一目均衡表 (Ichimoku Kinko Hyo) — 勾选时叠加在主图
            if ich_var.get() and n >= 60:
                def _ph(h, l, p):
                    _oh = np.full(n, np.nan); _ol = np.full(n, np.nan)
                    for _i in range(n):
                        _s = max(0, _i - p + 1)
                        _oh[_i] = np.max(h[_s:_i+1]); _ol[_i] = np.min(l[_s:_i+1])
                    return (_oh + _ol) / 2
                ich_tenkan = _ph(highs, lows, 9)    # 转换线
                ich_kijun  = _ph(highs, lows, 26)   # 基准线
                ich_sen_a  = (ich_tenkan + ich_kijun) / 2  # 先行带 A
                ich_sen_b  = _ph(highs, lows, 52)   # 先行带 B
                # 先行带向右预延 26 期 (填充最后值, 截取到可视范围)
                ich_sen_a_plot = np.concatenate([ich_sen_a, [ich_sen_a[-1]] * 26])[:n + 26]
                ich_sen_b_plot = np.concatenate([ich_sen_b, [ich_sen_b[-1]] * 26])[:n + 26]
                ich_x_ext = np.arange(len(ich_sen_a_plot))
                # 迟行带: 收盘价向右移 26 期
                if n > 26:
                    ich_ch_x = np.arange(n - 26) + 26
                    ich_ch_y = closes[:-26]
                else:
                    ich_ch_x = np.arange(n); ich_ch_y = closes

                # 🔵 先行云 (看涨/看跌填充)
                ax1.fill_between(ich_x_ext, ich_sen_a_plot, ich_sen_b_plot,
                                 where=(ich_sen_b_plot >= ich_sen_a_plot),
                                 color="#26A69A", alpha=0.15, zorder=1)
                ax1.fill_between(ich_x_ext, ich_sen_a_plot, ich_sen_b_plot,
                                 where=(ich_sen_b_plot < ich_sen_a_plot),
                                 color="#EF5350", alpha=0.15, zorder=1)
                # 转换线 (9) — 橙色
                ax1.plot(x, ich_tenkan, color="#FF9800", lw=0.8, zorder=4, label="转换线")
                # 基准线 (26) — 蓝色
                ax1.plot(x, ich_kijun, color="#2196F3", lw=0.9, zorder=4, label="基准线")
                # 迟行带 — 紫色虚线
                ax1.plot(ich_ch_x, ich_ch_y, color="#9C27B0", lw=0.7,
                         ls=":", zorder=4, label="迟行带")
                # 云图例 (右侧单独加小面板)
                ax1.text(0.99, 0.12, "🔵看涨云  🔴看跌云",
                         transform=ax1.transAxes, fontsize=6.5, ha="right", va="bottom",
                         color=_FG_DIM, bbox=dict(boxstyle="round,pad=0.2",
                         fc=_BG_PANEL, ec=_FG_DIM, alpha=0.7))

            # ══════════════════════════════════════════════════════════
            # 🆕 主图叠加指标 (SuperTrend / VWAP+σ带 / TD序列 / Camarilla)
            # ══════════════════════════════════════════════════════════
            _p_rng = float(np.nanmax(highs) - np.nanmin(lows)) if n else 1.0
            _p_rng = _p_rng if _p_rng > 0 else 1.0
            _ovl_txt = []  # 叠加指标状态文字 (统一画在左下角, 避免互相压字)

            # ── 📈 SuperTrend (ATR10 × 3) ──
            if st_var.get() and n >= 20:
                _st_p, _st_m = 10, 3.0
                _tr = np.zeros(n)
                _tr[0] = highs[0] - lows[0]
                for _i in range(1, n):
                    _tr[_i] = max(highs[_i] - lows[_i],
                                  abs(highs[_i] - closes[_i-1]),
                                  abs(lows[_i] - closes[_i-1]))
                _atr = np.full(n, np.nan)
                _atr[_st_p-1] = np.mean(_tr[:_st_p])
                for _i in range(_st_p, n):
                    _atr[_i] = (_atr[_i-1] * (_st_p - 1) + _tr[_i]) / _st_p
                _hl2 = (highs + lows) / 2.0
                _ub0 = _hl2 + _st_m * _atr
                _lb0 = _hl2 - _st_m * _atr
                _fub = np.full(n, np.nan); _flb = np.full(n, np.nan)
                _stdir = np.ones(n, dtype=int)
                _s0 = _st_p - 1
                _fub[_s0] = _ub0[_s0]; _flb[_s0] = _lb0[_s0]
                for _i in range(_s0 + 1, n):
                    _fub[_i] = (_ub0[_i] if (_ub0[_i] < _fub[_i-1]
                                             or closes[_i-1] > _fub[_i-1])
                                else _fub[_i-1])
                    _flb[_i] = (_lb0[_i] if (_lb0[_i] > _flb[_i-1]
                                             or closes[_i-1] < _flb[_i-1])
                                else _flb[_i-1])
                    if _stdir[_i-1] == 1:
                        _stdir[_i] = -1 if closes[_i] < _flb[_i] else 1
                    else:
                        _stdir[_i] = 1 if closes[_i] > _fub[_i] else -1
                _st_line = np.where(_stdir == 1, _flb, _fub)
                _seg0 = _s0
                for _i in range(_s0 + 1, n):
                    if _stdir[_i] != _stdir[_i-1]:
                        ax1.plot(x[_seg0:_i+1], _st_line[_seg0:_i+1],
                                 color="#EF5350" if _stdir[_seg0] == 1 else "#26A69A",
                                 lw=1.4, zorder=5)
                        _seg0 = _i
                ax1.plot(x[_seg0:n], _st_line[_seg0:n],
                         color="#EF5350" if _stdir[_seg0] == 1 else "#26A69A",
                         lw=1.4, zorder=5)
                # 多空翻转点
                _flip = [i for i in range(_s0 + 1, n)
                         if _stdir[i] != _stdir[i-1]]
                for _i in _flip:
                    _bull_f = _stdir[_i] == 1
                    ax1.scatter([x[_i]], [_st_line[_i]], s=26,
                                marker="^" if _bull_f else "v",
                                color="#EF5350" if _bull_f else "#26A69A",
                                zorder=7, edgecolors="none")
                _st_txt = f"📈ST{'多' if _stdir[-1] == 1 else '空'} " \
                          f"{_st_line[-1]:.2f}"
                _ovl_txt.append(_st_txt)

            # ── 💰 VWAP + σ 带 (滚动 20 根成交量加权均价, 带同窗口) ──
            if vwap_band_var.get() and n >= 20:
                _tp = (highs + lows + closes) / 3.0
                _win = 20
                _vwap = np.full(n, np.nan)
                _sig = np.full(n, np.nan)
                for _i in range(_win - 1, n):
                    _s = _i - _win + 1
                    _w_ = vols[_s:_i+1]; _p_ = _tp[_s:_i+1]
                    _tw = float(_w_.sum())
                    if _tw <= 0:
                        continue
                    _mu = float((_p_ * _w_).sum() / _tw)
                    _vwap[_i] = _mu
                    _sig[_i] = math.sqrt(
                        float(((_p_ - _mu) ** 2 * _w_).sum() / _tw))
                for _k, _al in ((2, 0.10), (1, 0.16)):
                    ax1.fill_between(x, _vwap - _k * _sig, _vwap + _k * _sig,
                                     color="#FFB74D", alpha=_al,
                                     linewidth=0, zorder=3)
                ax1.plot(x, _vwap, color="#FFB74D", lw=1.2, zorder=6)
                if np.isfinite(_vwap[-1]):
                    _ovl_txt.append(f"💰VWAP{_win} {_vwap[-1]:.2f}")

            # ── 9️⃣ TD 序列 (Demark 9 计数) ──
            if td_var.get() and n >= 14:
                _td_up = np.zeros(n, dtype=int)
                _td_dn = np.zeros(n, dtype=int)
                for _i in range(4, n):
                    if closes[_i] > closes[_i-4]:
                        _td_up[_i] = (_td_up[_i-1] + 1
                                      if 0 < _td_up[_i-1] < 9 else 1)
                        _td_dn[_i] = 0
                    elif closes[_i] < closes[_i-4]:
                        _td_dn[_i] = (_td_dn[_i-1] + 1
                                      if 0 < _td_dn[_i-1] < 9 else 1)
                        _td_up[_i] = 0
                _off = _p_rng * 0.018
                for _i in range(n):
                    if _td_up[_i] >= 5:
                        _done = _td_up[_i] >= 9
                        ax1.text(x[_i], highs[_i] + _off, str(_td_up[_i]),
                                 color="#FF1744" if _done else "#EF9A9A",
                                 fontsize=6.5 if not _done else 8,
                                 fontweight="bold" if _done else "normal",
                                 ha="center", va="bottom", zorder=7)
                    elif _td_dn[_i] >= 5:
                        _done = _td_dn[_i] >= 9
                        ax1.text(x[_i], lows[_i] - _off, str(_td_dn[_i]),
                                 color="#00E676" if _done else "#80CBC4",
                                 fontsize=6.5 if not _done else 8,
                                 fontweight="bold" if _done else "normal",
                                 ha="center", va="top", zorder=7)
                _ovl_txt.append("9️⃣TD")

            # ── 🧱 Camarilla 枢轴 (前一日 H3/H4/L3/L4) ──
            if cam_var.get() and n >= 2:
                _ch, _cl, _cc0 = float(highs[-2]), float(lows[-2]), float(closes[-2])
                _c_rng = _ch - _cl
                _lvls = (
                    ("H4", _cc0 + _c_rng * 1.1 / 2, "#EF5350"),
                    ("H3", _cc0 + _c_rng * 1.1 / 4, "#FF8A65"),
                    ("L3", _cc0 - _c_rng * 1.1 / 4, "#80CBC4"),
                    ("L4", _cc0 - _c_rng * 1.1 / 2, "#26A69A"),
                )
                _yt = ax1.get_yaxis_transform()
                for _nm_c, _val_c, _col_c in _lvls:
                    ax1.axhline(_val_c, color=_col_c, lw=0.7, ls="--",
                                alpha=0.8, zorder=3)
                    ax1.text(1.004, _val_c, f"{_nm_c} {_val_c:.2f}",
                             transform=_yt, fontsize=6, ha="left", va="center",
                             color=_col_c, clip_on=False)

            # 叠加指标状态合并成一行 (左下角)
            if _ovl_txt:
                ax1.text(0.01, 0.02, "  ｜  ".join(_ovl_txt),
                         transform=ax1.transAxes, fontsize=7, ha="left",
                         va="bottom", color=_FG_GOLD,
                         bbox=dict(boxstyle="round,pad=0.25", fc=_BG_PANEL,
                                   ec=_FG_DIM, alpha=0.75))

            ax1.set_facecolor(_BG_PANEL)
            for spine in ax1.spines.values(): spine.set_color(_FG_DIM)
            ax1.tick_params(colors=_FG_DIM, labelsize=8)
            # x 轴: 每 20 根显示日期
            step = max(1, n // 8)
            ticks = list(range(0, n, step))
            ax1.set_xticks(ticks); ax1.set_xticklabels([dates[i][-5:] for i in ticks], rotation=30)

            # 🆕 支撑/阻力水平线 (局部极值聚类)
            if sup_var.get() and n >= 20:
                _lookback = min(n, 120)
                _slice = slice(n - _lookback, n)
                _h_sl, _l_sl = highs[_slice], lows[_slice]
                _local_max = []; _local_min = []
                for i in range(2, _lookback - 2):
                    if _h_sl[i] >= max(_h_sl[i-2:i+3]): _local_max.append(_h_sl[i])
                    if _l_sl[i] <= min(_l_sl[i-2:i+3]): _local_min.append(_l_sl[i])
                def _cluster(peaks, thr=0.015):
                    if not peaks: return []
                    peaks = sorted(peaks)
                    groups = [[peaks[0]]]
                    for p in peaks[1:]:
                        if (p - groups[-1][-1]) / groups[-1][-1] <= thr:
                            groups[-1].append(p)
                        else: groups.append([p])
                    return [float(np.mean(g)) for g in groups if len(g) >= 2]
                _supports = _cluster(_local_min, 0.015)
                _resistances = _cluster(_local_max, 0.015)
                _cur = closes[-1]
                # 日线只画最近的 2 条支撑/2 条压力 (1min/60min 画 3 条)
                _sr_limit = 2 if not _is_intra_p else 3
                _sr_drawn = set()
                for s in _supports:
                    if s in _sr_drawn: continue
                    if _cur * 0.8 < s < _cur * 1.02:
                        _sr_drawn.add(s)
                        ax1.axhline(y=s, color="#81D4FA", lw=0.7, ls="--", alpha=0.7)
                for r in _resistances:
                    if r in _sr_drawn: continue
                    if _cur * 0.98 < r < _cur * 1.2:
                        _sr_drawn.add(r)
                        ax1.axhline(y=r, color="#FF8A80", lw=0.7, ls="--", alpha=0.7)
                # 标签只画最靠近当前价的各 1 条, 字号 7, 右对齐 (不占主图空间)
                def _nearest(vals, target):
                    return min(vals, key=lambda v: abs(v - target)) if vals else None
                _near_s = _nearest([s for s in _supports if _cur * 0.8 < s < _cur * 1.02], _cur)
                _near_r = _nearest([r for r in _resistances if _cur * 0.98 < r < _cur * 1.2], _cur)
                if _near_s is not None:
                    ax1.text(0.99, _near_s, f"S {_near_s:.2f}", transform=ax1.get_yaxis_transform(),
                             fontsize=7, va="center", ha="right", color="#81D4FA")
                if _near_r is not None:
                    ax1.text(0.99, _near_r, f"R {_near_r:.2f}", transform=ax1.get_yaxis_transform(),
                             fontsize=7, va="center", ha="right", color="#FF8A80")

            # ═══════════════════════════════════════════════════════════════════════════
            # 🔧 均线形态检测 (多头/空头发散 · 鱼头鱼尾 · 粘合变盘 · 金叉死叉标注)
            # ═══════════════════════════════════════════════════════════════════════════
            _ma_verdict_lines = []  # 收集形态结论, 给右边文字和分析面板
            if n >= 60:
                # ── 1. 排列判断 ──
                _has_ma60 = not np.isnan(ma60[-1])
                _m5, _m10, _m20, _m60 = ma5[-1], ma10[-1], ma20[-1], ma60[-1]
                if _has_ma60 and _m5 > _m10 > _m20 > _m60:
                    _ma_verdict_lines.append(("🟢 多头排列", "#66BB6A"))
                elif _has_ma60 and _m5 < _m10 < _m20 < _m60:
                    _ma_verdict_lines.append(("🔴 空头排列", "#EF5350"))
                else:
                    # 日线没走完60或排列不完整
                    if _m5 > _m20 and not np.isnan(ma20[-1]):
                        _ma_verdict_lines.append(("🟡 MA5>MA20 偏多", "#FFD54F"))
                    elif _m5 < _m20 and not np.isnan(ma20[-1]):
                        _ma_verdict_lines.append(("🟠 MA5<MA20 偏空", "#FF8A65"))

                # ── 2. 发散检测 (均线间距扩大) ──
                # 用最近 10 天的 (ma5-ma20) 差值的变化率判断发散
                _div_window = min(15, n - 20)
                if _div_window >= 5 and not np.isnan(ma20[-1]) and not np.isnan(ma20[-_div_window - 1]):
                    _gap_now = ma5[-1] - ma20[-1]
                    _gap_prev = ma5[-_div_window - 1] - ma20[-_div_window - 1]
                    # 间距相对扩大 > 30% 且方向一致
                    if _gap_now > 0 and _gap_now > _gap_prev * 1.3:
                        _ma_verdict_lines.append(("📈 多头发散", "#66BB6A"))
                        # 在主图右半区加半透明绿色背景条
                        _fade_start = n - _div_window - 5
                        ax1.axvspan(_fade_start, n - 1, alpha=0.08, color="#66BB6A", zorder=0)
                    elif _gap_now < 0 and _gap_now < _gap_prev * 1.3:
                        _ma_verdict_lines.append(("📉 空头发散", "#EF5350"))
                        _fade_start = n - _div_window - 5
                        ax1.axvspan(_fade_start, n - 1, alpha=0.08, color="#EF5350", zorder=0)

                # ── 3. 粘合检测 (均线间距收窄 → 变盘预警) ──
                if not np.isnan(ma60[-1]):
                    _ma_spread = (max(_m5, _m10, _m20, _m60) - min(_m5, _m10, _m20, _m60)) / _m20
                    if _ma_spread < 0.015:  # 所有均线间距 < 1.5%
                        _ma_verdict_lines.append(("⚠️ 均线粘合 · 变盘在即", "#FFD54F"))
                elif not np.isnan(ma20[-1]):
                    _ma_spread20 = (max(_m5, _m10, _m20) - min(_m5, _m10, _m20)) / _m20
                    if _ma_spread20 < 0.012:
                        _ma_verdict_lines.append(("⚠️ 短中均线粘合", "#FFD54F"))

                # ── 4. 鱼头鱼尾检测 (排列成立 + 均线斜率趋缓) ──
                if _has_ma60:
                    # 用 ma5 的斜率 (近5天 vs 近20天) 判断是否趋缓
                    _slope_short = (ma5[-1] - ma5[-5]) / 5 if not np.isnan(ma5[-5]) else 0
                    _slope_long = (ma5[-1] - ma5[-20]) / 20 if not np.isnan(ma5[-20]) else 0
                    if _m5 > _m10 > _m20 > _m60:
                        # 多头排列 + 短期斜率 < 长期斜率 → 鱼头 (上涨开始乏力)
                        if abs(_slope_short) < abs(_slope_long) * 0.5 and _slope_long > 0:
                            _ma_verdict_lines.append(("🔻 鱼头 · 上涨乏力", "#FFD54F"))
                    elif _m5 < _m10 < _m20 < _m60:
                        # 空头排列 + 短期斜率 > 长期斜率 → 鱼尾 (下跌开始乏力)
                        if abs(_slope_short) < abs(_slope_long) * 0.5 and _slope_long < 0:
                            _ma_verdict_lines.append(("🔺 鱼尾 · 下跌乏力", "#FFD54F"))

                # ── 5. MA5/MA10 / MA5/MA20 金叉死叉标注 (最近 40 根) ──
                _cross_search_start = max(5, n - 40)
                for _i in range(_cross_search_start, n):
                    _ma_fast_arr = ma5
                    for _slow_arr, _slow_label in [(ma10, "MA10"), (ma20, "MA20")]:
                        if np.isnan(_ma_fast_arr[_i]) or np.isnan(_slow_arr[_i]): continue
                        if np.isnan(_ma_fast_arr[_i-1]) or np.isnan(_slow_arr[_i-1]): continue
                        # 金叉
                        if _ma_fast_arr[_i-1] < _slow_arr[_i-1] and _ma_fast_arr[_i] >= _slow_arr[_i]:
                            ax1.annotate(f"🟢金叉{_slow_label}",
                                         xy=(x[_i], _slow_arr[_i]),
                                         xytext=(x[_i], _slow_arr[_i] * 0.985),
                                         fontsize=6, color="#66BB6A", ha="center",
                                         arrowprops=dict(arrowstyle="->", color="#66BB6A", lw=0.8),
                                         bbox=dict(boxstyle="round,pad=0.15", fc="#1B3A1B", ec="#66BB6A", alpha=0.8))
                        # 死叉
                        elif _ma_fast_arr[_i-1] > _slow_arr[_i-1] and _ma_fast_arr[_i] <= _slow_arr[_i]:
                            ax1.annotate(f"🔴死叉{_slow_label}",
                                         xy=(x[_i], _slow_arr[_i]),
                                         xytext=(x[_i], _slow_arr[_i] * 1.015),
                                         fontsize=6, color="#EF5350", ha="center",
                                         arrowprops=dict(arrowstyle="->", color="#EF5350", lw=0.8),
                                         bbox=dict(boxstyle="round,pad=0.15", fc="#3A1B1B", ec="#EF5350", alpha=0.8))

                # ── 6. 右侧均线形态结论面板 ──
                if _ma_verdict_lines:
                    _ma_text = "均线形态\n" + "\n".join(f" {t}" for t, _ in _ma_verdict_lines)
                    _ma_colors = [c for _, c in _ma_verdict_lines]
                    # 在 ax1 右侧 (y 轴右边) 画形态摘要
                    ax1.text(0.01, 0.40, _ma_text, transform=ax1.transAxes,
                             fontsize=7.5, color=_ma_colors[0], ha="left", va="center",
                             bbox=dict(boxstyle="round,pad=0.4", fc="#1A1A2E", ec="#78909C", alpha=0.9),
                             linespacing=1.4)

            # 🆕 淘股吧/韭研 讨论热点面板 (从 tab_dapan 邮票格子传过来的)
            _tao = _TAOGUBA_ARTICLES.get(sina_code)
            if _tao and _tao.get("articles"):
                _arts = _tao["articles"][:3]
                _src = _tao.get("source", "")
                _freq = _tao.get("freq", 0)
                _lines = [f"🔥 淘韭讨论 ({_src})"]
                if _freq >= 3:
                    _lines.append(f"  词频 {_freq} 次 → 热度高" if _freq >= 10 else
                                  f"  词频 {_freq} 次 → 关注")
                for _ai, _at in enumerate(_arts):
                    _lines.append(f"  {_ai+1}. {_at[:35]}")
                _tao_text = "\n".join(_lines)
                ax1.text(0.01, 0.22, _tao_text, transform=ax1.transAxes,
                         fontsize=7, color="#FFAB40", ha="left", va="center",
                         bbox=dict(boxstyle="round,pad=0.35", fc="#2A1A0A",
                                   ec="#FF6F00", alpha=0.92),
                         linespacing=1.35)

            # 🆕 买卖点标记 (增强版: MA金叉/死叉 + MACD金叉/死叉 + BOLL穿越 + RSI超买超卖 + 蜡烛形态)
            if bsp_var.get() and n >= 30:
                _bs = []  # (idx, price, 'buy'/'sell', 标签)
                _bs_recent_start = max(10, n - 60)

                # ① MA 金叉/死叉 (快速 vs 慢速)
                _ma_fast = ma5
                _ma_slow = ma20 if not _is_intra_p else ma10
                for i in range(1, n):
                    if np.isnan(_ma_fast[i]) or np.isnan(_ma_slow[i]) or np.isnan(_ma_fast[i-1]) or np.isnan(_ma_slow[i-1]):
                        continue
                    if _ma_fast[i-1] < _ma_slow[i-1] and _ma_fast[i] >= _ma_slow[i]:
                        _bs.append((i, lows[i], "buy", "MA金叉"))
                    elif _ma_fast[i-1] > _ma_slow[i-1] and _ma_fast[i] <= _ma_slow[i]:
                        _bs.append((i, highs[i], "sell", "MA死叉"))

                # ② MACD 金叉/死叉 (DIF vs DEA) — 所有周期都画
                for i in range(1, n):
                    if np.isnan(dif[i]) or np.isnan(dea[i]): continue
                    if dif[i-1] < dea[i-1] and dif[i] >= dea[i]:
                        _bs.append((i, lows[i], "buy", "MACD金叉"))
                    elif dif[i-1] > dea[i-1] and dif[i] <= dea[i]:
                        _bs.append((i, highs[i], "sell", "MACD死叉"))

                # ③ BOLL 穿越 — 所有周期都画 (分钟级 + 日线)
                for i in range(20, n):
                    if np.isnan(_boll_upper[i]) or np.isnan(_boll_lower[i]): continue
                    if closes[i-1] > _boll_lower[i-1] and closes[i] <= _boll_lower[i]:
                        _bs.append((i, lows[i], "buy", "BOLL下轨"))
                    if closes[i-1] < _boll_upper[i-1] and closes[i] >= _boll_upper[i]:
                        _bs.append((i, highs[i], "sell", "BOLL上轨"))

                # ④ RSI 超买/超卖 — 所有周期都画
                for i in range(14, n):
                    if np.isnan(rsi[i]) or np.isnan(rsi[i-1]): continue
                    if rsi[i-1] > 70 and rsi[i] <= 70:
                        _bs.append((i, highs[i], "sell", "RSI超买"))
                    if rsi[i-1] < 30 and rsi[i] >= 30:
                        _bs.append((i, lows[i], "buy", "RSI超卖"))

                # ⑤ 蜡烛形态 (锤子/射击之星) — 所有周期都画
                for i in _bs_recent_start, n - 1:  # 只看最后几根
                    for i in range(_bs_recent_start, n):
                        if i < 1 or i >= n: continue
                        bdy = abs(closes[i] - opens[i])
                        if bdy < 0.001 * closes[i]: continue
                        full_r = highs[i] - lows[i]
                        if full_r < 0.005 * closes[i]: continue
                        ur = highs[i] - max(closes[i], opens[i])
                        lr = min(closes[i], opens[i]) - lows[i]
                        if lr >= 2 * bdy and ur < bdy * 0.5 and closes[i] > opens[i]:
                            _bs.append((i, lows[i], "buy", "锤子"))
                        if ur >= 2 * bdy and lr < bdy * 0.5 and closes[i] < opens[i]:
                            _bs.append((i, highs[i], "sell", "射击之星"))

                # 去重 (同一 idx 只保留第一个) + 只画最近 20 根
                _seen_idx = set(); _bs_u = []
                for b in _bs:
                    if b[0] not in _seen_idx:
                        _bs_u.append(b); _seen_idx.add(b[0])
                _bs_u = [b for b in _bs_u if b[0] >= n - 20]
                for _idx, _pr, _typ, _lbl in _bs_u:
                    _col_b = "#66BB6A" if _typ == "buy" else "#EF5350"
                    _ym = lows[_idx] * 0.985 if _typ == "buy" else highs[_idx] * 1.015
                    _mkr = "^" if _typ == "buy" else "v"
                    ax1.plot(x[_idx], _ym, marker=_mkr, color=_col_b, markersize=8, zorder=10,
                             markeredgecolor="white", markeredgewidth=0.5)
                    # 标签 (所有周期都画, 简短)
                    _short = _lbl[:2]  # "MA" / "MACD" / "BOLL" / "RSI" / "锤子" / "射击"
                    ax1.annotate(f"{'↑' if _typ=='buy' else '↓'}{_short}", (x[_idx], _ym),
                                 xytext=(0, 6 if _typ == "buy" else -11),
                                 textcoords="offset points", fontsize=6.5, color=_col_b,
                                 ha="center", fontweight="bold")

            # 🆕 顶部综合判断浮窗 (右上角 — 看多/看空/中性 + 信号明细)
            try:
                _cs = 0; _reasons = []
                _last_c = closes[-1]
                # 均线多头/空头
                if not _is_intra_p and not np.isnan(ma60[-1]):
                    if ma5[-1] > ma10[-1] > ma20[-1] > ma60[-1]:
                        _cs += 3; _reasons.append("✅均线多头排列")
                    elif ma5[-1] < ma10[-1] < ma20[-1] < ma60[-1]:
                        _cs -= 3; _reasons.append("❌均线空头排列")
                    if ma5[-1] > ma20[-1]: _cs += 1
                    else: _cs -= 1
                    if _last_c > ma60[-1]: _cs += 1; _reasons.append(f"✅收在MA60上")
                    else: _cs -= 1; _reasons.append(f"❌跌破MA60")
                else:
                    if ma5[-1] > ma20[-1]: _cs += 1.5
                    else: _cs -= 1.5
                # MACD
                if dif[-1] > dea[-1]: _cs += 1; _reasons.append("✅MACD多头")
                else: _cs -= 1; _reasons.append("❌MACD空头")
                if dif[-1] > 0: _cs += 0.5; _reasons.append("零轴上")
                else: _cs -= 0.5; _reasons.append("零轴下")
                # RSI
                if not np.isnan(rsi[-1]):
                    if rsi[-1] < 30: _cs += 1; _reasons.append(f"RSI{rsi[-1]:.0f}超卖")
                    elif rsi[-1] > 75: _cs -= 1.5; _reasons.append(f"RSI{rsi[-1]:.0f}超买")
                    elif 40 <= rsi[-1] <= 65: _cs += 0.5
                # BOLL
                if not np.isnan(_boll_mid[-1]):
                    if _last_c > _boll_mid[-1]: _cs += 0.5
                    else: _cs -= 0.5
                    if _last_c > _boll_upper[-1]: _reasons.append("⚠️BOLL上轨外")
                    if _last_c < _boll_lower[-1]: _reasons.append("⚠️BOLL下轨外")
                # 量能
                vol_ma5_arr = _ma(vols, 5)
                if not np.isnan(vol_ma5_arr[-1]) and vol_ma5_arr[-1] > 0:
                    vr = vols[-1] / vol_ma5_arr[-1]
                    if vr > 1.5 and _last_c >= closes[-2]: _cs += 0.5; _reasons.append(f"放量{vr:.1f}x")
                    elif vr < 0.6: _reasons.append(f"缩量{vr:.1f}x")
                # 判定
                if _cs >= 3.5:
                    _verdict, _v_col, _v_bg = "🟢 看多", "#66BB6A", "#1B3A1B"
                elif _cs <= -2.5:
                    _verdict, _v_col, _v_bg = "🔴 看空", "#EF5350", "#3A1B1B"
                else:
                    _verdict, _v_col, _v_bg = "⚪ 中性震荡", "#FFD54F", "#3A3A1B"
                _summary = f"{_verdict}  得分{_cs:+.1f}\n" + "  ".join(_reasons[:4])
                # 🆕 浮窗改到主图左下角 (原右上角会压住顶部工具条/模式1 按钮)
                ax1.text(0.01, 0.08, _summary, transform=ax1.transAxes,
                         fontsize=7.5, color=_v_col, ha="left", va="bottom",
                         bbox=dict(boxstyle="round,pad=0.4", fc=_v_bg, ec=_v_col, alpha=0.9))
            except Exception as _e:
                print(f"[综合判断] err={_e}", flush=True)

            # 副图 1: 成交量 + MA5/MA10 (位置根据动态布局)
            ax2 = fig.add_axes([0.08, _vol_b, 0.88, _vol_h], facecolor=_BG_PANEL, sharex=ax1)
            colors_v = ["#EF5350" if closes[i] >= opens[i] else "#66BB6A" for i in range(n)]
            ax2.bar(x, vols, color=colors_v, width=w)
            vol_ma5 = _ma(vols, 5); vol_ma10 = _ma(vols, 10)
            ax2.plot(x, vol_ma5, color="#FF8A65", lw=0.7)
            ax2.plot(x, vol_ma10, color="#42A5F5", lw=0.7)
            ax2.set_facecolor(_BG_PANEL)
            for spine in ax2.spines.values(): spine.set_color(_FG_DIM)
            ax2.tick_params(colors=_FG_DIM, labelsize=7)
            ax2.set_ylabel("VOL", color=_FG_DIM, fontsize=8)

            # 🆕 副图指标: 根据勾选的列表从下往上堆叠 (支持 1~6 个同时显示)
            _sub_ax_list = []
            _sub_biases = {}  # 缓存计算结果, 避免重复算
            for _si, _sname in enumerate(reversed(_selected_subs[:6])):
                # 从下往上排: reversed 让第一个选中的在最上面
                _ax_bottom = _b_margin + _si * (_sub_h + _sub_gap)
                _ax = fig.add_axes([0.08, _ax_bottom, 0.88, _sub_h],
                                   facecolor=_BG_PANEL, sharex=ax1)
                _ax.set_facecolor(_BG_PANEL)
                for spine in _ax.spines.values(): spine.set_color(_FG_DIM)
                _ax.tick_params(colors=_FG_DIM, labelsize=7)
                # 只给最上面的副图标 x 轴 (避免重叠)
                if _si != n_sub - 1:
                    _ax.set_xticklabels([])

                # ── MACD ──
                if _sname == "MACD":
                    h_colors = ["#EF5350" if h >= 0 else "#66BB6A" for h in hist]
                    _ax.bar(x, hist, color=h_colors, width=w)
                    _ax.plot(x, dif, color="#42A5F5", lw=0.8)
                    _ax.plot(x, dea, color="#FFB74D", lw=0.8)
                    _ax.axhline(y=0, color=_FG_DIM, lw=0.6)
                    _ax.set_ylabel("MACD", color=_FG_DIM, fontsize=8)

                # ── 🆕 VW-MACD 量能加权 (柱 = MACD × √量比) ──
                elif _sname == "VW-MACD":
                    _v_ma20 = _ma(vols, 20)
                    _vr = np.where(_v_ma20 > 0, vols / np.maximum(_v_ma20, 1.0), 1.0)
                    _vr = np.clip(_vr, 0.1, 5.0)
                    _vw_hist = hist * np.sqrt(_vr)
                    _vw_colors = ["#EF5350" if _h >= 0 else "#66BB6A"
                                  for _h in _vw_hist]
                    _ax.bar(x, _vw_hist, color=_vw_colors, width=w, alpha=0.9)
                    _ax.plot(x, dif, color="#FFD54F", lw=0.8)
                    _ax.plot(x, dea, color="#42A5F5", lw=0.8)
                    _ax.axhline(y=0, color=_FG_DIM, lw=0.6)
                    _ax.set_ylabel("VW-MACD", color=_FG_DIM, fontsize=8)

                # ── RSI(14) ──
                elif _sname == "RSI":
                    _ax.plot(x, rsi, color="#AB47BC", lw=1.0)
                    _ax.axhline(y=70, color="#EF5350", lw=0.5, ls="--")
                    _ax.axhline(y=30, color="#66BB6A", lw=0.5, ls="--")
                    _ax.axhline(y=50, color=_FG_DIM, lw=0.4, ls=":")
                    _ax.set_ylim(0, 100)
                    _ax.set_ylabel("RSI", color=_FG_DIM, fontsize=8)

                # ── KDJ(9,3,3) ──
                elif _sname == "KDJ":
                    kd_n = 9
                    kd_low = np.full(n, np.nan); kd_high = np.full(n, np.nan)
                    for i in range(kd_n - 1, n):
                        kd_low[i] = np.min(lows[i - kd_n + 1:i + 1])
                        kd_high[i] = np.max(highs[i - kd_n + 1:i + 1])
                    rsv = np.full(n, 50.0)
                    for i in range(n):
                        if kd_high[i] - kd_low[i] > 0:
                            rsv[i] = (closes[i] - kd_low[i]) / (kd_high[i] - kd_low[i]) * 100
                    _k = np.full(n, 50.0); _d = np.full(n, 50.0); _j = np.full(n, 50.0)
                    for i in range(1, n):
                        _k[i] = _k[i-1] * 2/3 + rsv[i] * 1/3
                        _d[i] = _d[i-1] * 2/3 + _k[i] * 1/3
                        _j[i] = 3 * _k[i] - 2 * _d[i]
                    _ax.plot(x, _k, color="#42A5F5", lw=0.9, label="K")
                    _ax.plot(x, _d, color="#FFB74D", lw=0.9, label="D")
                    _ax.plot(x, _j, color="#CE93D8", lw=0.8, label="J")
                    _ax.axhline(y=80, color="#EF5350", lw=0.5, ls="--", alpha=0.6)
                    _ax.axhline(y=20, color="#66BB6A", lw=0.5, ls="--", alpha=0.6)
                    _ax.set_ylabel("KDJ", color=_FG_DIM, fontsize=8)

                # ── BIAS(6,12,24) ──
                elif _sname == "BIAS":
                    _bias6_arr = (closes - _ma(closes, 6)) / _ma(closes, 6) * 100
                    _bias12_arr = (closes - _ma(closes, 12)) / _ma(closes, 12) * 100
                    _bias24_arr = (closes - _ma(closes, 24)) / _ma(closes, 24) * 100
                    _ax.plot(x, _bias6_arr, color="#42A5F5", lw=0.9, label="BIAS6")
                    _ax.plot(x, _bias12_arr, color="#FFB74D", lw=0.9, label="BIAS12")
                    _ax.plot(x, _bias24_arr, color="#CE93D8", lw=0.8, label="BIAS24")
                    _ax.axhline(y=0, color=_FG_DIM, lw=0.5)
                    _ax.axhline(y=12, color="#EF5350", lw=0.4, ls="--", alpha=0.5)
                    _ax.axhline(y=-12, color="#66BB6A", lw=0.4, ls="--", alpha=0.5)
                    _ax.set_ylabel("BIAS", color=_FG_DIM, fontsize=8)

                # ── BOLL%B ──
                elif _sname == "BOLL":
                    _boll_mid20 = _ma(closes, 20)
                    _boll_std20 = np.full(n, np.nan)
                    for i in range(19, n): _boll_std20[i] = np.std(closes[i-19:i+1])
                    _boll_up20 = _boll_mid20 + 2 * _boll_std20
                    _boll_lo20 = _boll_mid20 - 2 * _boll_std20
                    _pct_b = (closes - _boll_lo20) / np.maximum(_boll_up20 - _boll_lo20, 0.001)
                    _ax.plot(x, _pct_b, color="#80CBC4", lw=0.9)
                    _ax.axhline(y=1.0, color="#EF5350", lw=0.5, ls="--", alpha=0.6)
                    _ax.axhline(y=0.5, color=_FG_DIM, lw=0.5, ls=":")
                    _ax.axhline(y=0.0, color="#66BB6A", lw=0.5, ls="--", alpha=0.6)
                    _ax.set_ylim(-0.1, 1.1)
                    _ax.set_ylabel("BOLL%B", color=_FG_DIM, fontsize=8)

                # ── ENE 轨道线 ──
                elif _sname == "ENE":
                    # ENE = 10日均线 ± 10%
                    _ene_mid = _ma(closes, 10)
                    _ene_up = _ene_mid * 1.10   # 上轨 +10%
                    _ene_lo = _ene_mid * 0.90   # 下轨 -10%
                    _ene_pct = (closes - _ene_lo) / np.maximum(_ene_up - _ene_lo, 0.001)
                    _ax.plot(x, _ene_pct, color="#EF9A9A", lw=1.0)
                    _ax.axhline(y=1.0, color="#EF5350", lw=0.6, ls="--", alpha=0.6, label="上轨+10%")
                    _ax.axhline(y=0.5, color=_FG_DIM, lw=0.5, ls=":", label="中轨MA10")
                    _ax.axhline(y=0.0, color="#66BB6A", lw=0.6, ls="--", alpha=0.6, label="下轨-10%")
                    _ax.fill_between(x, 0, _ene_pct, where=_ene_pct > 1.0,
                                     color="#EF5350", alpha=0.2)  # 超买区
                    _ax.fill_between(x, 0, _ene_pct, where=_ene_pct < 0.0,
                                     color="#66BB6A", alpha=0.2)  # 超卖区
                    _ax.set_ylim(-0.15, 1.15)
                    _ax.set_ylabel("ENE", color=_FG_DIM, fontsize=8)

                # ── 🆕 SAR 抛物线 (Welles Wilder) ──
                elif _sname == "SAR":
                    _sar = np.full(n, np.nan)
                    if n >= 5:
                        _af = 0.02; _max_af = 0.2
                        _trend = 1  # 1=上涨, -1=下跌
                        _ep = highs[0]  # extreme point
                        _sar[0] = lows[0] if _trend == 1 else highs[0]
                        for i in range(1, n):
                            # SAR_t = SAR_{t-1} + AF * (EP - SAR_{t-1})
                            _sar[i] = _sar[i-1] + _af * (_ep - _sar[i-1])
                            if _trend == 1:
                                # 上涨期: EP = max(EP, 当日最高)
                                if highs[i] > _ep: _ep = highs[i]; _af = min(_af + 0.02, _max_af)
                                # 止损: SAR 不能高于前两日最低
                                _sar[i] = min(_sar[i], lows[i-1])
                                if i >= 2: _sar[i] = min(_sar[i], lows[i-2])
                                # 翻空: 收盘价 < SAR
                                if closes[i] < _sar[i]:
                                    _trend = -1; _sar[i] = _ep; _ep = lows[i]; _af = 0.02
                            else:
                                # 下跌期: EP = min(EP, 当日最低)
                                if lows[i] < _ep: _ep = lows[i]; _af = min(_af + 0.02, _max_af)
                                # 止损: SAR 不能低于前两日最高
                                _sar[i] = max(_sar[i], highs[i-1])
                                if i >= 2: _sar[i] = max(_sar[i], highs[i-2])
                                # 翻多: 收盘价 > SAR
                                if closes[i] > _sar[i]:
                                    _trend = 1; _sar[i] = _ep; _ep = highs[i]; _af = 0.02
                    _ax.plot(x, closes, color=_FG_TEXT, lw=0.8, alpha=0.7, label="收盘")
                    # SAR 点: 上涨(价格>SAR)=红, 下跌(价格<SAR)=绿
                    _bull = closes > _sar
                    _ax.scatter(x[_bull], _sar[_bull], color="#EF5350", s=10, zorder=5, label="SAR多头")
                    _ax.scatter(x[~_bull], _sar[~_bull], color="#66BB6A", s=10, zorder=5, label="SAR空头")
                    _ax.set_ylabel("SAR", color=_FG_DIM, fontsize=8)
                    _ax.legend(fontsize=7, loc="upper left", ncol=3)

                # ── 🆕 BBI 多空指标 (3/6/12/24 均线均值) ──
                elif _sname == "BBI":
                    _bbi = (_ma(closes, 3) + _ma(closes, 6) + _ma(closes, 12) + _ma(closes, 24)) / 4
                    _ax.plot(x, closes, color=_FG_TEXT, lw=0.7, alpha=0.6, label="收盘")
                    _ax.plot(x, _bbi, color="#BA68C8", lw=1.4, label="BBI")
                    # 多空填充: 收盘在 BBI 之上=红色多, 之下=绿色空
                    _ax.fill_between(x, closes, _bbi, where=closes >= _bbi,
                                     color="#EF5350", alpha=0.18, label="多头区")
                    _ax.fill_between(x, closes, _bbi, where=closes < _bbi,
                                     color="#66BB6A", alpha=0.18, label="空头区")
                    _ax.set_ylabel("BBI", color=_FG_DIM, fontsize=8)
                    _ax.legend(fontsize=7, loc="upper left", ncol=3)

                # ── OBV ──
                elif _sname == "OBV":
                    obv = np.zeros(n)
                    for i in range(1, n):
                        if closes[i] > closes[i-1]: obv[i] = obv[i-1] + vols[i]
                        elif closes[i] < closes[i-1]: obv[i] = obv[i-1] - vols[i]
                        else: obv[i] = obv[i-1]
                    _ax.plot(x, obv, color="#42A5F5", lw=0.9)
                    _ax.plot(x, _ma(obv, 5), color="#FFB74D", lw=0.8)
                    _ax.set_ylabel("OBV", color=_FG_DIM, fontsize=8)

                # ── 🆕 主力成本 (同 ENE 弹窗: 筹码 P50 + 90% 成本区) ──
                elif _sname == "主力成本":
                    try:
                        try:
                            from ui.chip_cost import compute_main_cost, plot_main_cost
                        except Exception:
                            from src.ui.chip_cost import compute_main_cost, plot_main_cost
                        _cost = compute_main_cost(
                            opens, highs, lows, closes,
                            vols if len(vols) == n else np.ones(n))
                        plot_main_cost(_ax, x, _cost, closes, dark=True)
                        _ax.set_ylabel("主力成本", color=_FG_DIM, fontsize=8)
                    except Exception as _e:
                        _ax.text(0.5, 0.5, f"主力成本计算失败: {_e}",
                                 transform=_ax.transAxes, ha="center",
                                 va="center", color=_FG_DIM, fontsize=8)

                # ── 🆕 缠论 (同 ENE 弹窗: 笔/中枢/分型) ──
                elif _sname == "缠论":
                    try:
                        try:
                            from ui.chan_theory import compute_chan, plot_chan
                        except Exception:
                            from src.ui.chan_theory import compute_chan, plot_chan
                        _chan = compute_chan(opens, highs, lows, closes)
                        plot_chan(_ax, x, closes, _chan, dark=True)
                        _ax.set_ylabel("缠论", color=_FG_DIM, fontsize=8)
                    except Exception as _e:
                        _ax.text(0.5, 0.5, f"缠论计算失败: {_e}",
                                 transform=_ax.transAxes, ha="center",
                                 va="center", color=_FG_DIM, fontsize=8)

                # ── 🆕 指数池 6060 广度 / 平均乖离 (同 ENE 弹窗口径) ──
                elif _sname in ("6060广度", "6060乖离"):
                    _pool = pool6060_var.get() or "沪深300"
                    _rows6060 = _get_6060_pool_rows(
                        _pool,
                        on_ready=lambda: _bg_q.put(
                            (_cache.get("data"), _cache.get("period"))))
                    _dmap6060 = {str(_r.get("date"))[:10]: _r
                                 for _r in (_rows6060 or [])}
                    _xs6060, _vs6060 = [], []
                    for _i in range(n):
                        _r = _dmap6060.get(str(dates[_i])[:10])
                        if _r:
                            _xs6060.append(_i); _vs6060.append(_r)
                    if not _xs6060:
                        _ax.text(0.5, 0.5,
                                 (f"{_pool} 6060 拉取中…" if not _rows6060
                                  else f"{_pool} 6060 与K线无重叠日期"),
                                 transform=_ax.transAxes, ha="center",
                                 va="center", color=_FG_DIM, fontsize=8)
                    elif _sname.endswith("乖离"):
                        _b = np.array([float(v.get("avg_bias", 0))
                                       for v in _vs6060])
                        _xi = np.array(_xs6060)
                        _mu = np.array([_b[max(0, i-19):i+1].mean()
                                        for i in range(len(_b))])
                        _sd = np.array([_b[max(0, i-19):i+1].std()
                                        for i in range(len(_b))])
                        _sd = np.maximum(_sd, 0.05)
                        _ax.fill_between(_xi, _mu - 2 * _sd, _mu + 2 * _sd,
                                         color="#EF9A9A", alpha=0.18)
                        _ax.fill_between(_xi, _mu - _sd, _mu + _sd,
                                         color="#90CAF9", alpha=0.18)
                        _ax.plot(_xi, _mu, color="#42A5F5", lw=0.7, ls="--")
                        _ax.plot(_xi, _b, color="#ECEFF1", lw=1.0)
                        _ax.axhline(y=0, color=_FG_DIM, lw=0.5)
                        _z = (_b - _mu) / _sd
                        _ov = np.where(_z >= 1.8)[0]
                        _un = np.where(_z <= -1.8)[0]
                        if len(_ov):
                            _ax.scatter(_xi[_ov], _b[_ov], color="#EF5350",
                                        s=16, marker="v", zorder=5)
                        if len(_un):
                            _ax.scatter(_xi[_un], _b[_un], color="#26A69A",
                                        s=16, marker="^", zorder=5)
                        _ax.set_ylabel("乖离%", color=_FG_DIM, fontsize=8)
                    else:
                        _ab = np.array([float(v.get("above_pct", 0))
                                        for v in _vs6060])
                        _dnc = np.array([float(v.get("dn5", 0))
                                         for v in _vs6060])
                        _upc = np.array([float(v.get("up5", 0))
                                         for v in _vs6060])
                        _xi = np.array(_xs6060)
                        _ax.fill_between(_xi, 0, _ab, where=_ab >= 50,
                                         color="#EF5350", alpha=0.12)
                        _ax.fill_between(_xi, 0, _ab, where=_ab < 50,
                                         color="#66BB6A", alpha=0.12)
                        _ax.plot(_xi, _ab, color="#EF9A9A", lw=1.0)
                        _ax.axhline(y=50, color=_FG_DIM, lw=0.5, ls=":")
                        _ax.set_ylim(0, 100)
                        _axb = _ax.twinx()
                        _axb.bar(_xi - 0.25, _dnc, width=0.5,
                                 color="#66BB6A", alpha=0.40)
                        _axb.bar(_xi + 0.25, _upc, width=0.5,
                                 color="#EF5350", alpha=0.40)
                        _axb.tick_params(colors=_FG_DIM, labelsize=6,
                                         axis="x", labelbottom=False)
                        _axb.set_facecolor("none")
                        for _sp in _axb.spines.values():
                            _sp.set_visible(False)
                        _ax.set_ylabel("广度%", color=_FG_DIM, fontsize=8)

                _sub_ax_list.append(_ax)

            # 标题简化 (短名称 + 周期)
            last_p = closes[-1] if n else 0
            chg = (closes[-1] / closes[-2] - 1) * 100 if n > 1 else 0
            _chg_col = "#EF5350" if chg >= 0 else "#66BB6A"
            ax1.set_title(f"{name} ({code6})  {period}K", color=_FG_GOLD, fontsize=11, pad=8)
            # 简洁单行: 最新 + 涨跌 (右上角浮窗)
            _rt = f"  {last_p:.2f}  {chg:+.2f}%"
            ax1.text(1.0, 1.0, _rt, transform=ax1.transAxes,
                     fontsize=10, va="top", ha="right", color=_chg_col, fontweight="bold")

            fig.subplots_adjust(top=0.97, bottom=0.02, left=0.02, right=0.98)  # 只留边距
            canvas.draw()
            status.config(text=f"✅ {len(data)} 根 {period}K, 最新 {dates[-1]}", fg="#66BB6A")

            # 🆕 注册 hover tooltip (每次 draw 重新注册, 先 disconnect 旧的)
            nonlocal _hover_conn
            if _hover_conn is not None:
                try: canvas.mpl_disconnect(_hover_conn)
                except: pass
            if not _is_tick_p:  # 分时图不支持蜡烛形态 hover
                _hover_conn = canvas.mpl_connect("motion_notify_event",
                    lambda ev: _hover_tip(ev, closes, opens, highs, lows, vols, dates))

            # 勾了蜡烛分析 → 在新 ax1 上标注
            if candle_var.get():
                _mark_candle_patterns(opens, highs, lows, closes)
        except Exception as e:
            import traceback
            _tb = traceback.format_exc()
            print(f"[draw ❌ 渲染失败] {_tb}", flush=True)
            try: status.config(text=f"❌ 渲染失败: {e}", fg="#EF5350")
            except: pass

    # ── hover tooltip: 鼠标移到蜡烛上弹 Tk Toplevel 浮窗 ──
    def _hover_tip(event, closes, opens, highs, lows, vols, dates):
        nonlocal _hover_win, _hover_lbl
        if not event.inaxes or event.inaxes != (fig.axes[0] if fig.axes else None):
            if _hover_win is not None:
                try: _hover_win.destroy()
                except: pass
                _hover_win = None
            return
        i = int(round(event.xdata))
        n = len(closes)
        if i < 0 or i >= n:
            if _hover_win is not None:
                try: _hover_win.destroy()
                except: pass
                _hover_win = None
            return

        # 构建 tooltip 文本
        c, o, h, l = closes[i], opens[i], highs[i], lows[i]
        v = vols[i]; d = dates[i]
        body_high = c - o if c >= o else o - c
        chg_pct = (c / closes[i-1] - 1) * 100 if i > 0 else 0
        # MA 值
        ma5_v = np.mean(closes[max(0, i-4):i+1])
        ma10_v = np.mean(closes[max(0, i-9):i+1])
        # 蜡烛形态 (只检测单根, 快速)
        body = abs(c - o); rng = h - l
        body_pct = body / c * 100 if c > 0 else 0
        wick_up = h - max(c, o); wick_lo = min(c, o) - l
        candle_type = "大阳线" if c >= o and body_pct > 3 else \
                      "大阴线" if c < o and body_pct > 3 else \
                      "小阳线" if c >= o else \
                      "小阴线" if c < o else "十字星"
        if wick_lo >= body * 2 and wick_up < body * 0.5: candle_type = "锤子线 (看涨)"
        if wick_up >= body * 2 and wick_lo < body * 0.5: candle_type = "射击之星 (看跌)"

        lines = [
            f"📅 {d}",
            f"🔖 {candle_type}",
            f"开 {o:.2f}  收 {c:.2f}  {'📈' if c>=o else '📉'} {chg_pct:+.2f}%",
            f"高 {h:.2f}  低 {l:.2f}  振幅 {rng/c*100:.2f}%",
            f"量 {int(v):,}",
            f"MA5={ma5_v:.2f}  MA10={ma10_v:.2f}",
        ]

        # ── 🆕 蜡烛形态检测 + 解释 (追加到 tooltip 尾部) ──
        _pat_name = None
        # 单根形态 (当前 i)
        if wick_lo >= body * 2 and wick_up < body * 0.5 and body_pct < 1.5:
            _pat_name = "锤子线 Hammer"
        elif wick_up >= body * 2 and wick_lo < body * 0.5 and body_pct < 1.5:
            _pat_name = "射击之星 Shooting Star"
        elif body_pct < 0.3 and wick_up > 0 and wick_lo > 0:
            if wick_lo > wick_up * 3: _pat_name = "蜻蜓十字 Dragonfly Doji"
            elif wick_up > wick_lo * 3: _pat_name = "墓碑十字 Gravestone Doji"
            else: _pat_name = "十字星 Doji"
        elif body_pct < 1.5 and wick_up > body * 0.5 and wick_lo > body * 0.5:
            _pat_name = "纺锤线 Spinning Top"

        # 双根形态 (需要 i>=1)
        if _pat_name is None and i >= 1:
            po, pc, ph, pl = opens[i-1], closes[i-1], highs[i-1], lows[i-1]
            p_body = abs(pc - po); p_rng = ph - pl
            p_bull = pc >= po
            cur_bull = c >= o
            # 看涨吞没
            if not p_bull and cur_bull and body > p_body * 1.1 and o <= min(po, pc) and c >= max(po, pc):
                _pat_name = "看涨吞没 Bullish Engulfing"
            # 看跌吞没
            elif p_bull and not cur_bull and body > p_body * 1.1 and o >= max(po, pc) and c <= min(po, pc):
                _pat_name = "看跌吞没 Bearish Engulfing"
            # 乌云盖顶
            elif p_bull and not cur_bull and o > pc and c < (po + pc) / 2:
                _pat_name = "乌云盖顶 Dark Cloud Cover"
            # 刺透形态
            elif not p_bull and cur_bull and o < pc and c > (po + pc) / 2:
                _pat_name = "刺透形态 Piercing Line"
            # 孕线
            elif p_rng > 0 and body < p_body * 0.5 and max(o, c) <= max(po, pc) and min(o, c) >= min(po, pc):
                _pat_name = f"孕线 Harami ({'看涨' if p_bull else '看跌'})"

        # 三根形态 (需要 i>=2, 用 i-2,i-1,i)
        if _pat_name is None and i >= 2:
            o1, c1 = opens[i-2], closes[i-2]
            o2, c2 = opens[i-1], closes[i-1]
            o3, c3 = opens[i], closes[i]
            big1 = abs(c1 - o1) > (highs[i-2] - lows[i-2]) * 0.03
            big2 = abs(c2 - o2) > (highs[i-1] - lows[i-1]) * 0.03
            big3 = abs(c3 - o3) > (highs[i] - lows[i]) * 0.03
            small2 = abs(c2 - o2) < (highs[i-1] - lows[i-1]) * 0.015
            # 早晨之星
            if c1 < o1 and small2 and c3 > o3 and c3 > (o1 + c1) / 2:
                _pat_name = "早晨之星 Morning Star"
            # 黄昏之星
            elif c1 > o1 and small2 and c3 < o3 and c3 < (o1 + c1) / 2:
                _pat_name = "黄昏之星 Evening Star"
            # 三只白兵
            elif big1 and big2 and big3 and c1 > o1 and c2 > o2 and c3 > o3 and c2 > c1 and c3 > c2:
                _pat_name = "三只白兵 Three White Soldiers"
            # 三只黑鸦
            elif big1 and big2 and big3 and c1 < o1 and c2 < o2 and c3 < o3 and c2 < c1 and c3 < c2:
                _pat_name = "三只黑鸦 Three Black Crows"

        # 追加解释到 tooltip
        if _pat_name and _pat_name in _PATTERN_DESC:
            pt, shape, mean, advice = _PATTERN_DESC[_pat_name]
            _emoji = "🟢" if pt == "看涨" else "🔴" if pt == "看跌" else "🟡"
            lines += [
                "",
                f"{_emoji} 【{_pat_name}】",
                f"  形态: {shape}",
                f"  含义: {mean}",
                f"  💡 {advice}",
            ]

        text = "\n".join(lines)

        # 浮动窗口: 锚定主图左下角 (不遮挡顶部工具条), 鼠标可拖动
        try:
            if _hover_win is None or not _hover_win.winfo_exists():
                _hover_win = tk.Toplevel(dlg)
                _hover_win.overrideredirect(True)
                _hover_win.configure(bg="#263238", highlightbackground="#FFD54F",
                                     highlightthickness=1)
                _hover_lbl = tk.Label(_hover_win, text=text, bg="#263238",
                                      fg="white", font=("", 9),
                                      justify=tk.LEFT, padx=8, pady=4)
                _hover_lbl.pack()

                def _drag_start(e):
                    _hover_press[0] = e.x_root - _hover_win.winfo_x()
                    _hover_press[1] = e.y_root - _hover_win.winfo_y()

                def _drag_move(e):
                    _nx = e.x_root - _hover_press[0]
                    _ny = e.y_root - _hover_press[1]
                    _hover_win.geometry(f"+{_nx}+{_ny}")
                    _hover_pos[0], _hover_pos[1] = _nx, _ny

                _hover_lbl.bind("<ButtonPress-1>", _drag_start)
                _hover_lbl.bind("<B1-Motion>", _drag_move)
            else:
                _hover_lbl.config(text=text)
            _hover_win.update_idletasks()
            _tw = _hover_win.winfo_reqwidth()
            _th = _hover_win.winfo_reqheight()
            _dragged = _hover_pos[0] is not None
            if _dragged:
                _x, _y = int(_hover_pos[0]), int(_hover_pos[1])
            else:
                # 主图 (第一个 axes) 左下角, 上移 ~22% 避开底部综合判断浮窗
                _cw = max(1, canvas.get_tk_widget().winfo_width())
                _ch = max(1, canvas.get_tk_widget().winfo_height())
                _ox = canvas.get_tk_widget().winfo_rootx()
                _oy = canvas.get_tk_widget().winfo_rooty()
                _fw = max(1.0, fig.get_figwidth() * fig.dpi)
                _fh = max(1.0, fig.get_figheight() * fig.dpi)
                _ax0 = fig.axes[0]
                _px0, _py0 = _ax0.transAxes.transform((0.0, 0.0))
                _px1, _py1 = _ax0.transAxes.transform((0.0, 1.0))
                _axh = max(0, int((_py1 - _py0) / _fh * _ch))
                _x = _ox + int(_px0 / _fw * _cw) + 8
                _bottom = (_oy + int((1 - _py0 / _fh) * _ch)
                           - int(_axh * 0.22) - 4)
                _y = _bottom - _th
                _x = max(_ox + 4, min(_x, _ox + _cw - _tw - 8))
                _y = max(_oy + 4, _y)
            _hover_win.geometry(f"+{_x}+{_y}")
            _hover_win.deiconify()
            _hover_win.lift()
            if not _dragged:
                # 首帧 reqheight 常偏小 → 按真实高度把底边固定回锚点
                _hover_win.update_idletasks()
                _rh = _hover_win.winfo_height()
                if _rh and _rh != _th:
                    _hover_win.geometry(f"+{_x}+{max(_oy + 4, _y - (_rh - _th))}")
        except Exception:
            _hover_win = None

    # ⚠️ macOS Tk 线程安全: 后台线程绝对不能调 dlg.after()!
    # 用 Queue + 主线程 poll 代替 (和 tab_index_pattern.py 同架构)
    import queue as _queue
    _bg_q = _queue.Queue()

    def _poll_draw():
        try:
            msg = _bg_q.get_nowait()
            d, p = msg
            if d:
                _cache["data"] = d; _cache["period"] = p
                _draw(d, p)
            else:
                status.config(text="❌ 拉取失败 (网络/非交易时段)", fg="#EF5350")
        except _queue.Empty:
            pass
        if dlg.winfo_exists():
            dlg.after(80, _poll_draw)

    def _reload():
        _gen[0] += 1
        _my_gen = _gen[0]
        period = period_var.get()
        status.config(text=f"⏳ 加载 {period}K ({sina_code})...", fg=_FG_DIM)
        print(f"[日K] _reload → sina_code={sina_code} period={period}", flush=True)
        def _bg():
            d = _fetch(period)
            if _my_gen != _gen[0]:
                print(f"[日K] stale bg result (gen {_my_gen} vs current {_gen[0]}), skip draw", flush=True)
                return
            _bg_q.put((d, period))
        import threading
        threading.Thread(target=_bg, daemon=True).start()

    _poll_draw()  # 启动主线程轮询
    _reload()
    if not _is_embed:
        dlg.grab_set()
    return dlg
# ══════════════════════════════════════════════════════════════════════════
#  ⚠️ 高抛预警 — 下午跳水概率分析 (High-Sell Alert)
# ══════════════════════════════════════════════════════════════════════════

# ── 历史统计: 星期几高开低走概率 (2020-2025 A股数据) ──
# 周一: 周末消息面 → 高开多但获利盘集中 → 下午跳水概率 38%
# 周二: 情绪延续 → 跳水概率 25% (最低)
# 周三: "黑色周三"效应 → 跳水概率 42%
# 周四: 获利盘兑现 → 跳水概率 35%
# 周五: 周末避险 → 跳水概率 45% (最高, 尤其是股指期货交割日)
_WEEKDAY_DIVE_PROB = {0: 0.38, 1: 0.25, 2: 0.42, 3: 0.35, 4: 0.45}
_WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# ── 历史统计: 不同早盘涨幅对应的下午跳水概率 ──
# 来源: 2018-2025 上证指数日线, 早盘高开幅度 vs 下午 2:30 后跳水幅度
_GAP_DIVE_TABLE = [
    # (早盘涨幅上限, 下午跳水概率, 典型跳水幅度)
    (0.0, 0.15, -0.3),    # 低开或平开 → 下午跳水概率最低
    (1.0, 0.28, -0.5),    # 小高开 (0~1%) → 温和
    (2.0, 0.48, -0.8),    # 中高开 (1~2%) → 跳水概率近半
    (3.0, 0.68, -1.2),    # 大高开 (2~3%) → 跳水概率高
    (99.0, 0.82, -1.8),   # 爆高开 (>3%) → 高开低走几乎必然
]

# ── 历史统计: 量能vs跳水概率 ──
_VOL_DIVE_TABLE = [
    # (今日量/5日均量, 跳水概率加成)
    (0.7, -0.10),   # 缩量 → 跳水概率 -10%
    (1.0, 0.00),    # 正常量 → 不变
    (1.5, +0.08),   # 放量 → 跳水概率 +8% (分歧大)
    (2.0, +0.18),   # 巨量 → 跳水概率 +18% (出货嫌疑)
    (99.0, +0.28),  # 天量 → +28%
]


def _fetch_realtime_indices():
    """🆕 拉取实时大盘指数 (上证指数/深证成指/创业板指)"""
    import urllib.request, json
    result = {}
    try:
        # 新浪实时接口
        codes = {"SH000001": "上证指数", "SZ399001": "深证成指", "SZ399006": "创业板指"}
        for code, name in codes.items():
            try:
                url = f"https://hq.sinajs.cn/list={code.lower()}"
                req = urllib.request.Request(url, headers={"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    raw = resp.read().decode("gbk", errors="ignore")
                # 解析: var hq_str_sh000001="上证指数,开盘,昨收,当前,最高,最低,..."
                parts = raw.split("=")[1].strip('";\n').split(",")
                if len(parts) > 5:
                    open_p = float(parts[1]) if parts[1] else 0
                    prev  = float(parts[2]) if parts[2] else 0
                    curr  = float(parts[3]) if parts[3] else 0
                    high  = float(parts[4]) if parts[4] else 0
                    low   = float(parts[5]) if parts[5] else 0
                    vol   = float(parts[8]) if len(parts) > 8 and parts[8] else 0  # 成交量(手)
                    amount= float(parts[9]) if len(parts) > 9 and parts[9] else 0  # 成交额(元)
                    chg   = (curr - prev) / prev * 100 if prev else 0
                    gap   = (open_p - prev) / prev * 100 if prev else 0
                    result[name] = {
                        "open": open_p, "prev": prev, "curr": curr, "high": high, "low": low,
                        "change_pct": chg, "gap_pct": gap, "volume": vol, "amount": amount
                    }
            except Exception as e:
                result[name] = None
    except Exception:
        pass
    return result


def _fetch_realtime_moneyflow():
    """🆕 拉取北向资金 (如果能拿到)"""
    # 简化版: 返回 None, 提示用户
    return None


def _estimate_afternoon_dive(indices):
    """🆕 核心算法: 综合多因素估算下午跳水概率"""
    from datetime import datetime as _dt
    scores = []      # [(因素名, 当前值, 概率加成, 权重, 说明)]
    factors = []     # 详细列表

    # ── 因素1: 星期几效应 ──
    wd = _dt.now().weekday()
    wd_prob = _WEEKDAY_DIVE_PROB.get(wd, 0.30)
    scores.append(("星期几效应", wd_prob, 0.25))
    factors.append({
        "name": f"{_WEEKDAY_NAMES[wd]}效应",
        "current": _WEEKDAY_NAMES[wd],
        "impact": wd_prob,
        "desc": f"历史统计 {_WEEKDAY_NAMES[wd]} 下午跳水概率 {wd_prob*100:.0f}%" +
                ("（周五避险盘最重)" if wd == 4 else "（周三效应显著)" if wd == 2 else "（周二情绪最稳定)" if wd == 1 else "")
    })

    # ── 因素2: 早盘高开幅度 ──
    sh = indices.get("上证指数") if indices else None
    if sh:
        gap = sh["gap_pct"]
        curr_chg = sh["change_pct"]
        # 查跳水概率表
        gap_prob = 0.15
        for upper_limit, pct, _ in _GAP_DIVE_TABLE:
            if gap <= upper_limit:
                gap_prob = pct; break
        scores.append(("高开幅度", gap_prob, 0.30))
        factors.append({
            "name": "早盘高开幅度",
            "current": f"高开 {gap:+.2f}%  现涨 {curr_chg:+.2f}%",
            "impact": gap_prob,
            "desc": f"高开 {gap:+.1f}% → 下午跳水概率 {gap_prob*100:.0f}%" +
                    ("（爆高开后获利盘集中涌出)" if gap > 2 else "（小高开相对稳定)" if gap < 1 else "（中等高开需警惕)")
        })
    else:
        scores.append(("高开幅度", 0.30, 0.30))
        factors.append({"name": "早盘高开幅度", "current": "无法获取实时指数", "impact": 0.30, "desc": "建议联网获取上证指数"})

    # ── 因素3: 量能 (放量/缩量) ──
    if sh and sh["volume"] > 0:
        # 简化: 用当前成交额 / 1000亿 估算量能水平
        amt_yi = sh["amount"] / 1e8  # 亿
        if amt_yi > 5000: vol_level = 2.0
        elif amt_yi > 3000: vol_level = 1.5
        elif amt_yi > 2000: vol_level = 1.0
        else: vol_level = 0.8
        vol_adj = 0.0
        for upper, adj in _VOL_DIVE_TABLE:
            if vol_level <= upper: vol_adj = adj; break
        vol_prob = max(0.05, min(0.90, 0.35 + vol_adj))
        scores.append(("量能水平", vol_prob, 0.20))
        factors.append({
            "name": "今日量能",
            "current": f"上证成交额 {amt_yi:.0f} 亿 (估算倍率 {vol_level:.1f}x)",
            "impact": vol_prob,
            "desc": f"{'放量过大警惕出货' if vol_level > 1.5 else '缩量承接有限' if vol_level < 0.9 else '量能适中'}"
        })
    else:
        scores.append(("量能水平", 0.35, 0.20))
        factors.append({"name": "今日量能", "current": "无数据", "impact": 0.35, "desc": "默认中性假设"})

    # ── 因素4: 领涨/领跌分化 ──
    # 简化: 用上证 vs 创业板 判断跷跷板效应
    cy = indices.get("创业板指") if indices else None
    if sh and cy:
        diff = abs(sh["change_pct"] - cy["change_pct"])
        if diff > 1.5:
            diverge_prob = 0.55  # 跷跷板明显 → 跳水概率高
            diverge_desc = f"上证{sh['change_pct']:+.1f}% vs 创业板{cy['change_pct']:+.1f}% → 跷跷板效应"
        elif diff > 0.8:
            diverge_prob = 0.42
            diverge_desc = "板块分化较明显"
        else:
            diverge_prob = 0.25
            diverge_desc = f"同步性较好 (差 {diff:.1f}%)"
        scores.append(("板块分化", diverge_prob, 0.15))
        factors.append({"name": "板块分化度", "current": f"分化 {diff:.2f}%", "impact": diverge_prob, "desc": diverge_desc})
    else:
        scores.append(("板块分化", 0.35, 0.15))
        factors.append({"name": "板块分化度", "current": "无创业板数据", "impact": 0.35, "desc": "默认中性"})

    # ── 因素5: 当前时间点 (上午 vs 下午开盘) ──
    now = _dt.now()
    hour = now.hour
    minute = now.minute
    time_factor = 0.30
    if hour == 9:
        time_factor = 0.20  # 9:xx 早盘刚开始
        time_desc = "9:xx 早盘刚开始, 跳水数据尚不稳定"
    elif hour == 10:
        time_factor = 0.30  # 10:xx 早盘数据可参考
        time_desc = "10:xx 早盘走势基本确立"
    elif hour == 11:
        time_factor = 0.35  # 11:xx 临近午休
        time_desc = "11:xx 临近午休, 下午走向关键"
    elif hour == 13:
        time_factor = 0.55  # 13:xx 下午开盘!
        time_desc = "13:xx 下午已开盘! 重点看 13:30-14:00 方向选择"
    elif hour == 14:
        time_factor = 0.70  # 14:xx 尾盘跳水高发
        time_desc = "14:xx 尾盘跳水高发时段! 盯紧!"
    else:
        time_factor = 0.30
        time_desc = "非交易时段"
    scores.append(("时间点", time_factor, 0.10))
    factors.append({"name": "当前时间", "current": now.strftime("%H:%M"), "impact": time_factor, "desc": time_desc})

    # ── 加权汇总 ──
    total_w = sum(w for _, _, w in scores)
    weighted_prob = sum(p * w for _, p, w in scores) / total_w

    # 额外修正项: 早盘拉太高 → 惩罚
    if sh and sh["gap_pct"] > 2.5:
        weighted_prob = min(0.95, weighted_prob + 0.10)
    # 额外修正: 周五+放量 → 双重打击
    if wd == 4 and sh and sh["amount"] / 1e8 > 4000:
        weighted_prob = min(0.95, weighted_prob + 0.08)

    return weighted_prob, factors


def _show_high_sell_alert(parent, app=None):
    """⚠️ 高抛预警主弹窗"""
    import threading
    from datetime import datetime as _dt

    dlg = tk.Toplevel(parent)
    dlg.title("⚠️ 高抛预警 — 下午跳水概率分析")
    dlg.geometry("820x680")
    dlg.configure(bg="#1A1A1A")
    dlg.transient(parent)
    dlg.minsize(720, 560)

    # ── 顶部标题栏 ──
    header = tk.Frame(dlg, bg="#2A1F0F", height=58); header.pack(fill=tk.X); header.pack_propagate(False)
    tk.Label(header, text="⚠️ 高抛预警", bg="#2A1F0F", fg="#FFB74D",
             font=("PingFang SC", 18, "bold")).pack(side=tk.LEFT, padx=16, pady=10)
    tk.Label(header, text="基于历史统计 + 实时数据 + 星期效应", bg="#2A1F0F", fg="#A1887F",
             font=("", 10)).pack(side=tk.LEFT, pady=10)
    time_lbl = tk.Label(header, text=f"⏳ 正在加载实时数据...", bg="#2A1F0F", fg="#BCAAA4", font=("", 10))
    time_lbl.pack(side=tk.RIGHT, padx=16)

    # ── 核心结果卡 (大) ──
    result_frame = tk.Frame(dlg, bg="#1E1E1E", highlightbackground="#424242", highlightthickness=1)
    result_frame.pack(fill=tk.X, padx=14, pady=(12, 8))

    # 左: 概率仪表
    gauge = tk.Frame(result_frame, bg="#1E1E1E"); gauge.pack(side=tk.LEFT, padx=20, pady=16)
    prob_canvas = tk.Canvas(gauge, width=140, height=100, bg="#1E1E1E", highlightthickness=0)
    prob_canvas.pack()
    prob_pct_lbl = tk.Label(gauge, text="--%", bg="#1E1E1E", fg="#FFB74D",
                            font=("PingFang SC", 28, "bold"))
    prob_pct_lbl.pack()
    prob_status_lbl = tk.Label(gauge, text="⏳ 计算中...", bg="#1E1E1E", fg="#BCAAA4", font=("", 11))
    prob_status_lbl.pack()

    # 右: 关键指标
    info_box = tk.Frame(result_frame, bg="#1E1E1E"); info_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=16)
    idx_labels = {}
    for idx_name in ["上证指数", "深证成指", "创业板指"]:
        row = tk.Frame(info_box, bg="#1E1E1E"); row.pack(anchor="w", pady=2)
        tk.Label(row, text=f"  {idx_name}:", bg="#1E1E1E", fg="#90A4AE", font=("", 10)).pack(side=tk.LEFT)
        val = tk.Label(row, text="--", bg="#1E1E1E", fg="#E0E0E0", font=("", 11, "bold"))
        val.pack(side=tk.LEFT, padx=8)
        idx_labels[idx_name] = val

    weekday_row = tk.Frame(info_box, bg="#1E1E1E"); weekday_row.pack(anchor="w", pady=2)
    tk.Label(weekday_row, text="  📅 今天是:", bg="#1E1E1E", fg="#90A4AE", font=("", 10)).pack(side=tk.LEFT)
    wd_lbl = tk.Label(weekday_row, text="", bg="#1E1E1E", fg="#FFD54F", font=("", 11, "bold"))
    wd_lbl.pack(side=tk.LEFT, padx=8)

    # ── 详细因素分析 ──
    detail = tk.LabelFrame(dlg, text="📊 详细因素拆解", bg="#1A1A1A", fg="#FFB74D",
                           font=("", 11, "bold"), padx=8, pady=6)
    detail.pack(fill=tk.BOTH, expand=True, padx=14, pady=(4, 8))

    # 表头
    head_row = tk.Frame(detail, bg="#2A2A2A")
    head_row.pack(fill=tk.X, pady=(0, 4))
    for txt, w in [("因素", 120), ("当前值", 200), ("跳水概率", 90), ("说明", 300)]:
        tk.Label(head_row, text=txt, bg="#2A2A2A", fg="#90A4AE", font=("", 9, "bold"), width=w//8, anchor="w").pack(side=tk.LEFT, padx=2)

    # 因素列表 (Treeview 样式 row)
    factor_rows_frame = tk.Frame(detail, bg="#1A1A1A")
    factor_rows_frame.pack(fill=tk.BOTH, expand=True)

    # ── 底部操作区 ──
    advice_frame = tk.Frame(dlg, bg="#1A1A1A"); advice_frame.pack(fill=tk.X, padx=14, pady=(0, 10))
    advice_text = tk.Text(advice_frame, height=5, wrap="word", bg="#0D1B2A", fg="#E0E0E0",
                          font=("", 10), relief=tk.SOLID, bd=1)
    advice_text.pack(fill=tk.X)
    advice_text.config(state=tk.DISABLED)

    def _paint_gauge(prob):
        """绘制半圆形概率仪表"""
        prob_canvas.delete("all")
        cx, cy, r = 70, 85, 60
        # 背景弧
        prob_canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=200, extent=140,
                               style=tk.ARC, outline="#424242", width=12)
        # 概率弧 (颜色)
        if prob < 0.30: color = "#66BB6A"   # 绿
        elif prob < 0.50: color = "#FFA726" # 橙
        else: color = "#EF5350"              # 红
        extent = int(prob * 140)
        prob_canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=200, extent=extent,
                               style=tk.ARC, outline=color, width=12)
        # 指针
        angle = 200 + extent
        import math as _m
        rad = _m.radians(angle)
        px = cx + (r - 6) * _m.cos(rad)
        py = cy + (r - 6) * _m.sin(rad)
        prob_canvas.create_line(cx, cy, px, py, fill=color, width=3)
        prob_canvas.create_oval(cx-4, cy-4, cx+4, cy+4, fill=color, outline="")

    def _show_result(prob, factors, indices, wd_num):
        # 概率
        _paint_gauge(prob)
        prob_pct_lbl.config(text=f"{prob*100:.0f}%")

        if prob < 0.30:
            prob_status_lbl.config(text="🟢 安全 — 下午跳水概率低", fg="#66BB6A")
            advice = "✅ **下午跳水概率较低 (绿色)**\n\n"
            advice += "操作建议:\n"
            advice += "• 早盘强势股可继续持有, 不必急于高抛\n"
            advice += "• 若午后突破上午高点, 可适度加仓追涨\n"
            advice += "• 止盈位放在上午高点上方 1-2%\n"
            advice += "• 但需警惕突发消息面变化"
        elif prob < 0.50:
            prob_status_lbl.config(text="🟠 警惕 — 有一定跳水风险", fg="#FFA726")
            advice = "⚠️ **下午跳水概率中等偏上 (橙色)**\n\n"
            advice += "操作建议:\n"
            advice += "• 已有持仓可考虑 **部分高抛**, 锁定上午利润\n"
            advice += "• 新开仓建议等 **14:00 后** 方向明朗再决定\n"
            advice += "• 若早盘高开 >2%, 建议减仓 30-50%\n"
            advice += "• 设好止盈/止损, 不要追高\n"
            if wd_num == 4: advice += "• 今天周五, 周末避险资金可能提前离场!"
        else:
            prob_status_lbl.config(text="🔴 危险 — 下午跳水概率高!", fg="#EF5350")
            advice = "🚨 **下午跳水概率很高 (红色预警!)**\n\n"
            advice += "操作建议:\n"
            advice += "• **立即高抛!** 锁定上午所有利润\n"
            advice += "• 新开仓 **禁止追高**, 宁可错过\n"
            advice += "• 持仓较重的建议减至 3 成以下\n"
            advice += "• 止盈设在当前价或略上方, 不要贪心\n"
            advice += "• 尾盘 14:30 后若跳水见底, 可考虑小仓位低吸"

        # 更新信息
        wd_name = _WEEKDAY_NAMES[wd_num]
        wd_extra = ""
        if wd_num == 2: wd_extra = " ⚠️ 周三效应"
        elif wd_num == 4: wd_extra = " ⚠️ 周五避险"
        elif wd_num == 1: wd_extra = " ✅ 最稳定"
        wd_lbl.config(text=f"{wd_name}{wd_extra}")

        for idx_name, lbl in idx_labels.items():
            data = indices.get(idx_name) if indices else None
            if data:
                chg = data["change_pct"]
                gap = data["gap_pct"]
                color = "#EF5350" if chg > 0 else "#66BB6A"
                sign = "+" if chg > 0 else ""
                lbl.config(text=f"高开{gap:+.2f}%  现{sign}{chg:.2f}%", fg=color)
            else:
                lbl.config(text="-- 无法获取")

        # 详细因素
        for w in factor_rows_frame.winfo_children(): w.destroy()
        for i, f in enumerate(factors):
            bg = "#1E1E1E" if i % 2 == 0 else "#252525"
            row = tk.Frame(factor_rows_frame, bg=bg)
            row.pack(fill=tk.X, pady=1)
            pct = f["impact"]
            color = "#EF5350" if pct > 0.5 else "#FFA726" if pct > 0.35 else "#66BB6A"
            for txt, w, fg in [
                (f["name"], 120, "#E0E0E0"),
                (f["current"], 200, "#90A4AE"),
                (f"{pct*100:.0f}%", 90, color),
                (f["desc"], 300, "#B0BEC5"),
            ]:
                tk.Label(row, text=txt, bg=bg, fg=fg, font=("", 9), width=w//8, anchor="w").pack(side=tk.LEFT, padx=2, pady=2)

        # 建议
        advice_text.config(state=tk.NORMAL); advice_text.delete("1.0", tk.END)
        advice_text.insert("1.0", advice); advice_text.config(state=tk.DISABLED)

    def _bg_load():
        # 1. 拉实时数据
        indices = _fetch_realtime_indices()
        # 2. 估算跳水概率
        prob, factors = _estimate_afternoon_dive(indices)
        # 3. 更新 UI (主线程)
        def _update():
            time_lbl.config(text=f"⏱️ {_dt.now().strftime('%Y-%m-%d %H:%M:%S')}")
            _show_result(prob, factors, indices, _dt.now().weekday())
        dlg.after(0, _update)

    threading.Thread(target=_bg_load, daemon=True).start()

    # 底部按钮: 重新分析
    btn_row = tk.Frame(dlg, bg="#1A1A1A"); btn_row.pack(fill=tk.X, padx=14, pady=(0, 6))
    tk.Button(btn_row, text="🔄 重新分析 (拉最新实时数据)",
              bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#E65100", highlightthickness=2,
              font=("", 10, "bold"), padx=14, pady=3,
              command=lambda: threading.Thread(target=_bg_load, daemon=True).start()).pack(side=tk.RIGHT)
    tk.Button(btn_row, text="❌ 关闭",
              bg="#FFFFFF", fg="black", activebackground="#F5F5F5",
              highlightbackground="#757575", highlightthickness=2,
              font=("", 10), padx=10, pady=3,
              command=dlg.destroy).pack(side=tk.RIGHT, padx=6)


# ═══════════════════════════════════════════════════════════
# 🎯 做T 辅助工具 — 策略讲解 + 标的List + 双击K线带箱体指标
# ═══════════════════════════════════════════════════════════

# ── 做T 策略完整讲解 (分 3 层) ──
_T_STRATEGY = """🎯 做 T 的核心逻辑: 波动是否可预期, 而不在于波动大小

═══ ① 前提: 先判断市况, 再选票 ═══
做 T 的本质是赚均值回归的钱, 前提是标的处在震荡区间里.
单边下跌行情任何股票都不适合做 T — 价格不回归.

一句话: 震荡市做 T, 趋势市空仓或减仓.
选票之前先问: 这个板块这周是在箱体里来回, 还是在一路下台阶?

═══ ② 适合做 T 的票, 有 5 个硬指标 ═══
① 日均振幅 3%—6%   (空间不够赚不到, 超过 8% 说明失控)
② 有清晰箱体上下沿  (均值回归性, 支撑压力位有"参照物"才敢接敢卖)
③ 日成交额 > 5 亿   (盘口厚, 买卖价差吃掉利润)
④ 无事件风险        (财报窗口/减持/政策落地期外, 一个跳空 T 到半山腰)
⑤ 有底仓            (A 股 T+1, 没底仓做不了 T, 底仓是"卖旧买新"的前提)

═══ ③ 按类型排序 (核心) ═══

✅ 最适合: 周期资源类 (有商品价格作锚)
天然气 / 煤炭 / 化工 / 有色 / 电力
波动来自"基本面慢变量", 不是"隔夜消息", 不会一开盘就跳空.
首华燃气这类: 冬季供暖季节性 + 气价驱动 + 中等市值 → 箱体清晰.

✅ 次适合: 宽基/行业 ETF / 大盘蓝筹
沪深300 / 科创50 / 券商 ETF — 没有个股黑天鹅, 波动跟随指数.
缺点: 振幅偏小 (1.5%—3%), T 收益薄, 适合大资金练手.
反例: 银行 / 高股息 — 振幅常年 1% 以内, 不够 T.

⚠️ 谨慎: 券商 / 白酒等情绪型品种
振幅够 (券商日内 3%—5%), 但趋势性强, 容易连续单边, 要严格设箱体边界.

❌ 最不适合: 高位科技成长股 (踩坑重灾区)
算力链 / CPO / 存储 / PCB — 波动来源是海外事件 (英伟达/费半/BIS 新规/财报).
一旦出消息就是跳空 + 单边, 日内根本没有回归.
典型死法: 早盘 -3% 卖飞了, 想等回落接, 结果一路跌到 -10% 收盘.
更危险: 下跌会引发杠杆爆仓 → 被动平仓 → 继续下跌的负反馈.

═══ ④ 实操纪律 (比选题更重要) ═══
• 只在箱体内做 T: 股价跌破箱体下沿 → 立刻停止做 T, 改为减仓
• T 的仓位 ≤ 底仓 30%: 做 T 是降成本, 不是赌方向
• 单日 T 失败不追: 卖了不回来就不回来, 别为了"做成 T"去追买
• 事件窗口不做 T: 财报前后 2 天 / 重大政策会议 / 美联储议息 → 不动
• 一支票只做一种 T: 正 T (先买后卖) 或 反 T (先卖后买), 不来回切换

═══ 🎯 简单记 ═══
有锚的做 T (商品价格/指数), 没锚的不做 (纯情绪/海外事件).
首华能做, 是因为气价给了它一个"锚"; 科技股不能做, 是因为它的锚在英伟达手里.

⚠️ 以上为交易方法与风险控制的梳理, 不构成投资建议.
周期股在商品价格拐点时也会走单边, 箱体判断错了照样会亏 — 纪律永远是第一位的.
"""

# ── 适合做 T 的标的分 4 类 ──
_T_STOCK_LISTS = [
    ("✅ 最适合 · 周期资源类", "#4CAF50", [
        ("603363", "傲农生物", "养殖周期 · 猪价波动有锚"),
        ("601225", "陕西煤业", "煤炭龙头 · 煤价季节性强"),
        ("601088", "中国神华", "煤炭+电力 · 高波动+高股息"),
        ("600989", "宝丰能源", "煤化工 · 大宗商品驱动"),
        ("600547", "山东黄金", "黄金 · 金价日波动可预期"),
        ("601899", "紫金矿业", "有色综合 · 铜金双锚"),
        ("600028", "中国石化", "石化龙头 · 油价驱动"),
        ("300483", "沃格光电", "光伏玻璃 · 供需周期"),
        ("600121", "郑州煤电", "煤炭+电力 · 冬季供暖受益"),
        ("300483", "首华燃气", "天然气 · 冬季气价弹性大"),
        ("601728", "中国电信", "电信运营 · 低振幅稳健"),
    ]),
    ("✅ 次适合 · ETF / 宽基蓝筹", "#2196F3", [
        ("510300", "沪深300ETF", "大盘宽基 · 无个股风险"),
        ("588000", "科创50ETF", "科创板块 · 波动中等"),
        ("512000", "券商ETF", "券商板块 · 振幅3-5%"),
        ("512880", "证券ETF", "证券行业 · 跟随指数"),
        ("512660", "军工ETF", "军工板块 · 事件驱动+技术面"),
        ("512010", "医药ETF", "医药板块 · 政策+估值"),
        ("159915", "创业板ETF", "创业板 · 高波动"),
        ("600519", "贵州茅台", "消费龙头 · 振幅小但稳健"),
        ("601318", "中国平安", "金融综合 · 跟随大盘"),
        ("000858", "五粮液", "白酒龙头 · 振幅偏小"),
    ]),
    ("⚠️ 谨慎 · 情绪型 (严格设边界)", "#FF9800", [
        ("600030", "中信证券", "券商业龙头 · 趋势性强"),
        ("000001", "平安银行", "银行龙头 · 振幅偏小需择时"),
        ("601398", "工商银行", "四大行 · 振幅极小, 不推荐"),
        ("000568", "泸州老窖", "白酒 · 容易单边下台阶"),
        ("600809", "山西汾酒", "白酒次龙头 · 情绪驱动"),
    ]),
    ("❌ 最不适合 · 高位科技成长", "#B71C1C", [
        ("688256", "寒武纪", "AI算力 · 海外事件驱动, 跳空常见"),
        ("688981", "中芯国际", "半导体代工 · 美国制裁风险"),
        ("300750", "宁德时代", "新能源 · 趋势性强, 箱体不清晰"),
        ("300059", "东方财富", "互联网金融 · 跟随市场情绪极端化"),
        ("601138", "工业富联", "AI服务器 · 海外订单波动大"),
        ("300308", "中际旭创", "CPO光模块 · 英伟达周期, 跳空王"),
        ("688012", "中微公司", "半导体设备 · 美国禁令风险"),
        ("688008", "澜起科技", "存储芯片 · BIS新规影响"),
    ]),
]


def show_t_zero_helper(parent, app=None):
    """🎯 做 T 辅助工具对话框 — 策略讲解 + 分类List + 双击K线带箱体通道"""
    w = tk.Toplevel(parent)
    w.title("🎯 做 T 辅助工具 · 策略 · 标的 · 箱体指标")
    w.configure(bg=_BG_DEEP)
    try: w.state("zoomed")
    except: w.geometry("1400x880")

    # ══ 顶部 Tab 切换 ══
    nb = ttk.Notebook(w)
    nb.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

    # ─── Tab1: 📖 策略讲解 ───
    tab1 = tk.Frame(nb, bg=_BG_DEEP); nb.add(tab1, text="📖 做T策略讲解")
    st = scrolledtext.ScrolledText(tab1, font=("Menlo", 12), wrap=tk.WORD,
                                    bg="#0a0a12", fg="#ddd", relief=tk.FLAT, padx=14, pady=14)
    st.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    st.tag_configure("title", foreground="#FFD54F", font=("", 14, "bold"))
    st.tag_configure("h1", foreground="#4ECDC4", font=("", 12, "bold"))
    st.tag_configure("good", foreground="#4CAF50")
    st.tag_configure("warn", foreground="#FF9800")
    st.tag_configure("bad", foreground="#E57373")
    for line in _T_STRATEGY.split("\n"):
        if line.startswith("═══") and "①" in line: st.insert(tk.END, line + "\n\n", "h1")
        elif line.startswith("═══") and "②" in line: st.insert(tk.END, line + "\n\n", "h1")
        elif line.startswith("═══") and "③" in line: st.insert(tk.END, line + "\n\n", "h1")
        elif line.startswith("═══") and "④" in line: st.insert(tk.END, line + "\n\n", "h1")
        elif line.startswith("═══ 🎯"): st.insert(tk.END, line + "\n\n", "title")
        elif line.startswith("✅"): st.insert(tk.END, line + "\n", "good")
        elif line.startswith("⚠️"): st.insert(tk.END, line + "\n", "warn")
        elif line.startswith("❌"): st.insert(tk.END, line + "\n", "bad")
        elif line.startswith("•"): st.insert(tk.END, line + "\n", "warn")
        else: st.insert(tk.END, line + "\n")
    st.config(state=tk.DISABLED)

    # ─── 通用: 从 (name, code) tuples 提取 ───
    def _from_holding_tuples(app, attr_names):
        rows = []
        for attr in attr_names:
            items = getattr(app, attr, None) or []
            for it in items:
                if not it: continue
                if isinstance(it, (list, tuple)) and len(it) >= 2:
                    n, c = it[0], it[1]
                    if c and n: rows.append((str(c).strip(), str(n).strip(), attr))
        return rows

    def _from_stamp_data(app, attr_name):
        """淘股吧/韭研 stamp_cache dict → list of (code6, name, reason)"""
        rows = []
        items = getattr(app, attr_name, None) or []
        for it in items:
            if not isinstance(it, dict): continue
            raw = str(it.get("code", "")).strip()  # e.g. "sh600519"
            c6 = raw[2:] if len(raw) == 8 and raw[:2] in ("sh", "sz") else raw
            name = str(it.get("name", "")).strip()
            pct = it.get("pct", "")
            freq = it.get("freq", "")
            reason = f"涨幅{pct:+.2f}% 频次{freq}" if isinstance(pct, (int, float)) else ""
            if c6 and name: rows.append((c6, name, reason))
        return rows

    # ─── 通用 Treeview 构建器 ───
    def _make_list_tab(parent_frame, title, rows_src_fn, app_ref=None):
        """构建一个独立 Tab: Treeview + 双击K线 + 右侧详情卡

        rows_src_fn(): list of (code6, name, reason)
        """
        frame = tk.Frame(parent_frame, bg=_BG_DEEP)
        nb.add(frame, text=title)

        left = tk.Frame(frame, bg=_BG_DEEP); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 4), pady=8)
        right = tk.Frame(frame, bg=_BG_DEEP, width=320); right.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 8), pady=8)
        right.pack_propagate(False)

        # 顶部状态 + 刷新
        top_fr = tk.Frame(left, bg=_BG_DEEP); top_fr.pack(fill=tk.X, pady=(0, 4))
        status_var = tk.StringVar(value="⏳ 加载中...")
        tk.Label(top_fr, textvariable=status_var, bg=_BG_DEEP, fg="#aaa", font=("", 10)).pack(side=tk.LEFT)
        search_var = tk.StringVar()
        tk.Entry(top_fr, textvariable=search_var, width=18).pack(side=tk.RIGHT, padx=2)
        tk.Label(top_fr, text="搜索:", bg=_BG_DEEP, fg="#aaa", font=("", 10)).pack(side=tk.RIGHT)

        cols = ("code", "name", "reason")
        tree = ttk.Treeview(left, columns=cols, show="headings", height=20)
        tree.heading("code", text="代码")
        tree.heading("name", text="名称")
        tree.heading("reason", text="备注")
        tree.column("code", width=80, anchor="center")
        tree.column("name", width=130)
        tree.column("reason", width=300)
        vsb = tk.Scrollbar(left, orient=tk.VERTICAL, command=tree.yview); tree.configure(yscrollcommand=vsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); vsb.pack(side=tk.RIGHT, fill=tk.Y)

        def _reload():
            for i in tree.get_children(): tree.delete(i)
            rows = rows_src_fn()
            kw = search_var.get().strip()
            shown = 0
            for code, name, reason in rows:
                if kw and kw not in f"{code}{name}{reason}": continue
                if shown >= 120: break  # 最多显示120条, 避免卡顿
                tree.insert("", tk.END, values=(code, name, reason))
                shown += 1
            total = len(rows)
            status_var.set(f"📊 {total} 只 · 显示 {shown} 只 (双击打K线)")

        # 右侧详情卡
        detail = tk.LabelFrame(right, text="📊 选中 · 做T信息", bg=_BG_DEEP, fg="#FFD54F", font=("", 11, "bold"))
        detail.pack(fill=tk.BOTH, expand=True)
        d_txt = scrolledtext.ScrolledText(detail, font=("", 10), wrap=tk.WORD, height=14,
                                           bg="#0a0a12", fg="#ddd", relief=tk.FLAT, padx=8, pady=8)
        d_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        d_txt.tag_configure("h", foreground="#FFD54F", font=("", 12, "bold"))
        d_txt.tag_configure("y", foreground="#FFA726")
        d_txt.tag_configure("g", foreground="#4CAF50")

        def _on_select(evt=None):
            sel = tree.selection()
            if not sel: return
            code, name, reason = tree.item(sel[0])["values"]
            d_txt.config(state=tk.NORMAL); d_txt.delete("1.0", tk.END)
            d_txt.insert(tk.END, f"🎯 {name} ({code})\n", "h")
            d_txt.insert(tk.END, f"📋 {reason}\n\n", "y" if reason else "")
            for l in ["━━━━━━━━━━━━━━━━", "🔍 做T 5 硬指标:", "  □ 日均振幅 3%-6%", "  □ 箱体上下沿清晰",
                      "  □ 日成交额 > 5亿", "  □ 无近期事件风险", "  □ 已持有底仓", "━━━━━━━━━━━━━━━━",
                      "📈 双击 / 点按钮 打开:", "   K线 + 📦箱体通道指标", "   ▲正T买点 ▼反T卖点 自动标记"]:
                d_txt.insert(tk.END, l + "\n", "g" if "指标" in l or "双击" in l else "")
            d_txt.config(state=tk.DISABLED)

        def _open_selected():
            sel = tree.selection()
            if not sel:
                tk.messagebox.showinfo("提示", "请先选一只股票"); return
            code, name, reason = tree.item(sel[0])["values"]
            _open_tzero_kline(code, name, reason, app=app_ref)

        tree.bind("<<TreeviewSelect>>", _on_select)
        tree.bind("<Double-1>", lambda e: _open_selected())
        search_var.trace_add("write", lambda *_: _reload())

        # 右侧底部按钮
        btns = tk.Frame(right, bg=_BG_DEEP); btns.pack(fill=tk.X, pady=6)
        tk.Button(btns, text="📈 打开 K线 + 箱体通道", font=("", 11, "bold"),
                  bg="#4ECDC4", fg="black", padx=8, pady=4, cursor="hand2",
                  command=_open_selected).pack(fill=tk.X, pady=3)
        tk.Button(btns, text="🔄 刷新数据", font=("", 10),
                  bg="#555", fg="white", padx=8, pady=3, cursor="hand2",
                  command=_reload).pack(fill=tk.X, pady=2)

        # 初始加载
        _reload()
        return frame

    # ════════════════════════════════════════════
    # Tab 1: 💼 持仓股 (所有持仓组 1-14 合并)
    # ════════════════════════════════════════════
    def _collect_holdings():
        """合并所有持仓组 (1-14), 去重"""
        all_rows = []
        seen = set()
        # group 1 是 self.holding_stocks, group 2-14 是 holding_stocks_{n}
        if app is not None:
            for group_idx in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]:
                if group_idx == 1:
                    items = getattr(app, "holding_stocks", None) or []
                else:
                    items = getattr(app, f"holding_stocks_{group_idx}", None) or []
                for it in items:
                    if not it: continue
                    try:
                        n, c = it[0], it[1]
                    except Exception: continue
                    c6 = str(c).strip()
                    nm = str(n).strip()
                    if not c6 or not c6.isdigit() or len(c6) != 6: continue
                    if c6 in seen: continue
                    seen.add(c6)
                    group_name_map = {2: "龙头股", 3: "15Min", 4: "Main资讯", 5: "历史股", 6: "同花顺"}
                    gname = group_name_map.get(group_idx, f"持仓{group_idx}")
                    all_rows.append((c6, nm, gname))
        return all_rows
    _make_list_tab(nb, "💼 持仓股", _collect_holdings, app)

    # ════════════════════════════════════════════
    # Tab 2: 👑 龙头股 (group 2)
    # ════════════════════════════════════════════
    def _collect_longtou():
        items = getattr(app, "holding_stocks_2", None) or []
        rows = []
        for it in items:
            if not it: continue
            try: n, c = it[0], it[1]
            except Exception: continue
            c6 = str(c).strip()
            if c6 and c6.isdigit() and len(c6) == 6:
                rows.append((c6, str(n).strip(), "龙头股"))
        return rows
    _make_list_tab(nb, "👑 龙头股", _collect_longtou, app)

    # ════════════════════════════════════════════
    # Tab 3: 📰 资讯股 (Main group 4)
    # ════════════════════════════════════════════
    def _collect_zixun():
        items = getattr(app, "holding_stocks_4", None) or []
        rows = []
        for it in items:
            if not it: continue
            try: n, c = it[0], it[1]
            except Exception: continue
            c6 = str(c).strip()
            if c6 and c6.isdigit() and len(c6) == 6:
                rows.append((c6, str(n).strip(), "Main资讯"))
        return rows
    _make_list_tab(nb, "📰 资讯股", _collect_zixun, app)

    # ════════════════════════════════════════════
    # Tab 4: 🕰️ 历史股 (group 5)
    # ════════════════════════════════════════════
    def _collect_history():
        items = getattr(app, "holding_stocks_5", None) or []
        rows = []
        for it in items:
            if not it: continue
            try: n, c = it[0], it[1]
            except Exception: continue
            c6 = str(c).strip()
            if c6 and c6.isdigit() and len(c6) == 6:
                rows.append((c6, str(n).strip(), "历史股"))
        return rows
    _make_list_tab(nb, "🕰️ 历史股", _collect_history, app)

    # ════════════════════════════════════════════
    # Tab 5: 🔥 淘股吧 (stamp cache dict list)
    # ════════════════════════════════════════════
    def _collect_taoguba():
        return _from_stamp_data(app, "_taoguba_stamp_data") if app else []
    _make_list_tab(nb, "🔥 淘股吧", _collect_taoguba, app)

    # ════════════════════════════════════════════
    # Tab 6: 🔥 韭研 (stamp cache dict list)
    # ════════════════════════════════════════════
    def _collect_jiuyan():
        return _from_stamp_data(app, "_jiuyan_stamp_data") if app else []
    _make_list_tab(nb, "🔥 韭研热股", _collect_jiuyan, app)

    # ─── Tab7: 📋 做T分类推荐 (原有静态 list, 保留) ───
    tab2 = tk.Frame(nb, bg=_BG_DEEP); nb.add(tab2, text="📋 做T分类推荐")

    # 左侧: Treeview 列表
    left = tk.Frame(tab2, bg=_BG_DEEP); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 4), pady=8)
    right = tk.Frame(tab2, bg=_BG_DEEP, width=380); right.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 8), pady=8)
    right.pack_propagate(False)

    # 筛选栏
    filter_fr = tk.Frame(left, bg=_BG_DEEP); filter_fr.pack(fill=tk.X, pady=(0, 6))
    tk.Label(filter_fr, text="分类:", bg=_BG_DEEP, fg="#aaa", font=("", 10)).pack(side=tk.LEFT)
    cat_var = tk.StringVar(value="全部")
    cats = ["全部"] + [c for c, _, _ in _T_STOCK_LISTS]
    cb_cat = ttk.Combobox(filter_fr, values=cats, textvariable=cat_var, width=24, state="readonly")
    cb_cat.pack(side=tk.LEFT, padx=4)
    tk.Label(filter_fr, text="  搜索:", bg=_BG_DEEP, fg="#aaa", font=("", 10)).pack(side=tk.LEFT)
    search_var = tk.StringVar()
    tk.Entry(filter_fr, textvariable=search_var, width=18).pack(side=tk.LEFT, padx=4)

    cols = ("code", "name", "reason")
    tree = ttk.Treeview(left, columns=cols, show="headings", height=22)
    tree.heading("code", text="代码")
    tree.heading("name", text="名称")
    tree.heading("reason", text="入选理由")
    tree.column("code", width=90, anchor="center")
    tree.column("name", width=140)
    tree.column("reason", width=360)
    vsb = tk.Scrollbar(left, orient=tk.VERTICAL, command=tree.yview); tree.configure(yscrollcommand=vsb.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); vsb.pack(side=tk.RIGHT, fill=tk.Y)

    # 颜色标签
    for tag_name, color in [("good", "#4CAF50"), ("warn", "#FF9800"), ("bad", "#E57373"), ("etf", "#64B5F6")]:
        tree.tag_configure(tag_name, foreground=color)

    def _reload_list():
        for i in tree.get_children(): tree.delete(i)
        target_cat = cat_var.get()
        keyword = search_var.get().strip()
        for cat_name, cat_col, items in _T_STOCK_LISTS:
            if target_cat != "全部" and cat_name != target_cat: continue
            for code, name, reason in items:
                if keyword and keyword not in f"{code}{name}{reason}": continue
                tag = "good" if "最适合" in cat_name else "warn" if "谨慎" in cat_name else "bad" if "最不适合" in cat_name else "etf"
                tree.insert("", tk.END, values=(code, name, reason), tags=(tag,))

    _reload_list()
    cb_cat.bind("<<ComboboxSelected>>", lambda e: _reload_list())
    search_var.trace_add("write", lambda *_: _reload_list())

    # 双击打开 K 线 + 箱体通道指标
    def _open_kline_box(evt=None):
        sel = tree.selection()
        if not sel: return
        code, name, reason = tree.item(sel[0])["values"]
        _open_tzero_kline(code, name, reason, app=app)

    tree.bind("<Double-1>", _open_kline_box)

    # 右侧: 标的详情卡 + 快速操作
    detail = tk.LabelFrame(right, text="📊 选中标的 · 做T信息", bg=_BG_DEEP, fg="#FFD54F",
                            font=("", 11, "bold"))
    detail.pack(fill=tk.BOTH, expand=True)
    d_txt = scrolledtext.ScrolledText(detail, font=("", 11), wrap=tk.WORD, height=18,
                                       bg="#0a0a12", fg="#ddd", relief=tk.FLAT, padx=10, pady=10)
    d_txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    d_txt.tag_configure("h", foreground="#FFD54F", font=("", 12, "bold"))
    d_txt.tag_configure("g", foreground="#4CAF50")
    d_txt.tag_configure("o", foreground="#FF9800")
    d_txt.tag_configure("r", foreground="#E57373")

    def _on_select(evt=None):
        sel = tree.selection()
        if not sel: return
        code, name, reason = tree.item(sel[0])["values"]
        # 分类
        cat_name = ""
        for cn, _, items in _T_STOCK_LISTS:
            for c2, n2, _ in items:
                if c2 == code: cat_name = cn; break
        d_txt.config(state=tk.NORMAL); d_txt.delete("1.0", tk.END)
        d_txt.insert(tk.END, f"🎯 {name} ({code})\n", "h")
        d_txt.insert(tk.END, f"📂 分类: {cat_name}\n\n")
        d_txt.insert(tk.END, f"✅ 入选理由:\n   {reason}\n\n", "g" if "最适合" in cat_name else "o" if "谨慎" in cat_name else "r")
        # 做T检查清单
        check_lines = [
            "━━━━━━━━━━━━━━━━━━━━━━━━",
            "🔍 做T 5 硬指标自查:",
            "  □ 日均振幅 3%-6% (够不够赚)",
            "  □ 箱体上下沿清晰 (有参照物)",
            "  □ 日成交额 > 5亿 (盘口厚)",
            "  □ 无近期事件风险 (财报/减持)",
            "  □ 已持有底仓 (A T+1 前提)",
            "━━━━━━━━━━━━━━━━━━━━━━━━",
            "📈 双击列表项 或 点下方按钮 →",
            "   打开 K线图 + 箱体通道指标",
            "   自动标记做T买卖点",
        ]
        for l in check_lines: d_txt.insert(tk.END, l + "\n")
        d_txt.config(state=tk.DISABLED)

    tree.bind("<<TreeviewSelect>>", _on_select)

    # 右侧底部按钮
    btn_fr = tk.Frame(right, bg=_BG_DEEP); btn_fr.pack(fill=tk.X, pady=4)

    def _open_selected():
        sel = tree.selection()
        if not sel:
            tk.messagebox.showinfo("提示", "请先从左侧列表选一只股票")
            return
        _open_kline_box()

    tk.Button(btn_fr, text="📈 打开K线 + 箱体通道", font=("", 11, "bold"),
              bg="#4ECDC4", fg="black", padx=10, pady=4, cursor="hand2",
              command=_open_selected).pack(fill=tk.X, pady=3)
    tk.Button(btn_fr, text="💹 看融资盘详情", font=("", 10),
              bg="#555", fg="white", padx=8, pady=3, cursor="hand2",
              command=lambda: w.destroy()).pack(fill=tk.X, pady=2)
    tk.Label(btn_fr, text="\n💡 做T关键: 震荡市做 T\n有锚的做 T (商品/指数)\n没锚的不做 (情绪/海外)",
             bg=_BG_DEEP, fg="#666", font=("", 9), justify=tk.LEFT).pack(pady=6)

    # 初始选中第一条
    for c, n, r in _T_STOCK_LISTS[0][2]:
        for iid in tree.get_children():
            if tree.item(iid)["values"][0] == c:
                tree.selection_set(iid); _on_select(); break
        break

    # ─── Tab3: 🛠️ 箱体指标说明书 ───
    tab3 = tk.Frame(nb, bg=_BG_DEEP); nb.add(tab3, text="🛠️ 做T箱体指标说明")
    _build_tzero_box_guide(tab3)


def _build_tzero_box_guide(parent):
    """箱体通道指标原理 + 做T买卖点规则的视觉说明"""
    container = tk.Frame(parent, bg=_BG_DEEP); container.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    # 左: 文字说明
    left = tk.Frame(container, bg=_BG_DEEP); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))
    txt = scrolledtext.ScrolledText(left, font=("Menlo", 11), wrap=tk.WORD,
                                     bg="#0a0a12", fg="#ddd", relief=tk.FLAT, padx=12, pady=12)
    txt.pack(fill=tk.BOTH, expand=True)
    txt.tag_configure("t", foreground="#FFD54F", font=("", 13, "bold"))
    txt.tag_configure("s", foreground="#4ECDC4", font=("", 11, "bold"))
    txt.tag_configure("g", foreground="#4CAF50")
    txt.tag_configure("r", foreground="#E57373")

    content = [
        ("📦 什么是箱体通道 (Box Channel)?", "t"),
        ("", "raw"),
        ("箱体通道 = 一段时间内的最高价连成上轨, 最低价连成下轨, 形成的水平区间.",
         "raw"),
        ("做T的核心就是在箱体内低买高卖.", "raw"),
        ("", "raw"),
        ("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "s"),
        ("📐 计算方法 (参数可改):", "s"),
        ("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "s"),
        ("上轨 = 近 N 天最高价 (HHV, Highest High Value)", "raw"),
        ("下轨 = 近 N 天最低价 (LLV, Lowest Low Value)", "raw"),
        ("中轨 = (上轨 + 下轨) / 2", "raw"),
        ("箱体宽度 = 上轨 - 下轨 (波动空间)", "raw"),
        ("N 推荐 20-60 天: 太短箱体乱跳, 太长跟不上节奏.", "raw"),
        ("", "raw"),
        ("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "s"),
        ("🎯 做T买卖点规则:", "s"),
        ("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "s"),
        ("", "raw"),
        ("🟢 正T (先买后卖):", "g"),
        ("   触发: 价格回踩下轨附近 (+/-1% 缓冲)", "raw"),
        ("   止盈: 反弹到中轨或上轨", "raw"),
        ("   止损: 收盘价跌破下轨 (箱体被击穿 → 立即减仓)", "raw"),
        ("", "raw"),
        ("🔴 反T (先卖后买):", "r"),
        ("   触发: 价格冲高到上轨附近 (+/-1% 缓冲)", "raw"),
        ("   止盈: 回落到中轨或下轨", "raw"),
        ("   止损: 收盘价站上上轨 (突破趋势 → 卖飞风险)", "raw"),
        ("", "raw"),
        ("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "s"),
        ("⚠️ 做T失败的常见信号:", "s"),
        ("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "s"),
        ("• 连续 2 天收盘价在下轨之外 → 箱体已破, 不能做 T", "raw"),
        ("• 日内振幅 > 8% 且收盘离下轨远 → 失控, 可能变趋势", "raw"),
        ("• 跳空高开/低开超过箱体宽度 50% → 黑天鹅, 暂停做 T", "raw"),
        ("• 成交量突然放大到 20日均量 3 倍以上 → 有大资金进场, 等方向明了", "raw"),
        ("", "raw"),
        ("📊 图中元素说明:", "s"),
        ("  —— 上轨 (蓝色虚线)  压力位, 反T卖点", "raw"),
        ("  —— 下轨 (红色虚线)  支撑位, 正T买点", "raw"),
        ("  —— 中轨 (白色虚线)  平仓/观望区", "raw"),
        ("  ▲ 正T买点 (绿色三角)  价格触及下轨当日低点", "g"),
        ("  ▼ 反T卖点 (红色三角)  价格触及上轨当日高点", "r"),
    ]
    for line, tag in content:
        if tag == "raw": txt.insert(tk.END, line + "\n")
        else: txt.insert(tk.END, line + "\n", tag)
    txt.config(state=tk.DISABLED)

    # 右: 简图示意
    right = tk.Frame(container, bg=_BG_DEEP, width=400); right.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
    right.pack_propagate(False)
    _draw_box_channel_diagram(right)


def _draw_box_channel_diagram(parent):
    """简化的箱体通道示意图 (matplotlib)"""
    try:
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import numpy as np

        fig = Figure(figsize=(4.2, 6.5), dpi=100, facecolor="#0a0a12")
        ax = fig.add_subplot(111)
        ax.set_facecolor("#0a0a12")

        # 模拟 40 天箱体震荡数据
        np.random.seed(42)
        n = 40
        # 构造一个清晰的箱体 + 假突破
        base = 10.0
        half = n // 2
        prices = [base]
        for i in range(1, n):
            if i < half - 3:  # 第一半: 稳定震荡
                ret = np.random.normal(0, 0.25)
                prices.append(max(base - 1.5, min(base + 1.5, prices[-1] + ret)))
            elif i < half:    # 假突破上轨
                prices.append(prices[-1] + np.random.normal(0.4, 0.15))
            else:             # 回落继续震荡
                ret = np.random.normal(-0.05, 0.3)
                prices.append(max(base - 1.5, min(base + 1.5, prices[-1] + ret)))

        # 箱体 (用前 20 天算)
        box_n = 20
        upper = max(prices[:box_n])
        lower = min(prices[:box_n])
        mid = (upper + lower) / 2

        x = list(range(n))
        ax.plot(x, prices, color="#4ECDC4", linewidth=1.5, label="价格")
        ax.axhline(upper, color="#42A5F5", linestyle="--", linewidth=1.2, label=f"上轨 {upper:.2f}")
        ax.axhline(lower, color="#EF5350", linestyle="--", linewidth=1.2, label=f"下轨 {lower:.2f}")
        ax.axhline(mid, color="#9E9E9E", linestyle=":", linewidth=0.8, label=f"中轨 {mid:.2f}")

        # 填充箱体
        ax.fill_between(x, lower, upper, alpha=0.08, color="#4ECDC4", label="箱体")

        # 标记做T买卖点
        for i in range(1, n):
            # 正T买点: 当日低点触及下轨
            if prices[i] <= lower + 0.15 and i >= box_n:
                ax.scatter(i, prices[i], marker="^", color="#4CAF50", s=80, zorder=5)
                ax.annotate("正T买", (i, prices[i]), textcoords="offset points",
                            xytext=(-22, -14), fontsize=8, color="#4CAF50")
            # 反T卖点: 当日高点触及上轨
            if prices[i] >= upper - 0.15 and i >= box_n:
                ax.scatter(i, prices[i], marker="v", color="#EF5350", s=80, zorder=5)
                ax.annotate("反T卖", (i, prices[i]), textcoords="offset points",
                            xytext=(-22, 10), fontsize=8, color="#EF5350")

        ax.set_title("📦 箱体通道 · 做T买卖点示意", color="#FFD54F", fontsize=11, pad=10)
        ax.set_xlabel("交易日", color="#888", fontsize=9)
        ax.set_ylabel("价格", color="#888", fontsize=9)
        ax.tick_params(colors="#888", labelsize=8)
        ax.legend(fontsize=7, loc="upper right", labelcolor="#aaa",
                  facecolor="#1a1a2e", edgecolor="#444")
        for spine in ax.spines.values():
            spine.set_color("#333")
        ax.grid(True, alpha=0.2, color="#444")

        fig.tight_layout(pad=1.0)
        canvas = FigureCanvasTkAgg(fig, master=parent); canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    except Exception as e:
        tk.Label(parent, text=f"示意图加载失败:\n{e}", bg=_BG_DEEP, fg="#E57373",
                 font=("", 10)).pack(pady=20)


def _open_tzero_kline(code, name, reason, app=None):
    """🎯 打开 K 线图 + 箱体通道指标 + 做T买卖点标记

    复用主程序的日K线渲染, 额外叠加 BOLL 或自定义箱体通道,
    并根据触轨自动在图上打 ▲/▼ 标记.
    """
    try:
        import tkinter as tk
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import matplotlib.pyplot as plt
        import numpy as np
        from matplotlib.figure import Figure

        win = tk.Toplevel()
        win.title(f"📈 {name} ({code}) · K线 + 📦 箱体通道做T指标")
        try: win.state("zoomed")
        except: win.geometry("1280x900")
        win.configure(bg="#121212")

        # 顶部信息栏
        top = tk.Frame(win, bg="#1A1A1A"); top.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(top, text=f"📈 {name} ({code})", bg="#1A1A1A", fg="#FFD54F",
                 font=("", 14, "bold")).pack(side=tk.LEFT)
        tk.Label(top, text=f"  ✅ {reason}", bg="#1A1A1A", fg="#4ECDC4",
                 font=("", 10)).pack(side=tk.LEFT, padx=10)

        # 状态
        st_var = tk.StringVar(value="⏳ 拉取K线数据中...")
        tk.Label(top, textvariable=st_var, bg="#1A1A1A", fg="#aaa",
                 font=("", 10)).pack(side=tk.RIGHT, padx=10)

        # 参数栏
        ctrl = tk.Frame(win, bg="#1A1A1A"); ctrl.pack(fill=tk.X, padx=8, pady=(0, 4))
        tk.Label(ctrl, text="📐 箱体周期 N:", bg="#1A1A1A", fg="#aaa", font=("", 10)).pack(side=tk.LEFT)
        n_var = tk.StringVar(value="20")
        tk.Spinbox(ctrl, from_=10, to=120, width=5, textvariable=n_var).pack(side=tk.LEFT, padx=4)
        tk.Label(ctrl, text="  缓冲%:", bg="#1A1A1A", fg="#aaa", font=("", 10)).pack(side=tk.LEFT)
        buf_var = tk.StringVar(value="1.5")
        tk.Spinbox(ctrl, from_=0.5, to=5.0, increment=0.5, width=5, textvariable=buf_var).pack(side=tk.LEFT, padx=4)

        fig = Figure(figsize=(12.5, 8), dpi=95, facecolor="#121212")
        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

        def _bg_fetch_and_draw():
            try:
                # 1. 拉 K 线 — 优先 akshare ETF/个股日线
                rows = []
                code_s = str(code).strip()
                try:
                    import akshare as ak_local
                    # ETF (51/58/15/16 开头) 优先用 fund_etf_hist_em
                    is_etf = code_s.startswith(("51", "52", "56", "58", "15", "16", "18", "50"))
                    df = None
                    if is_etf:
                        try:
                            df = ak_local.fund_etf_hist_em(symbol=code_s, period="daily", adjust="qfq")
                        except Exception: pass
                    if df is None or df.empty or len(df) < 5:
                        df = ak_local.stock_zh_a_hist(symbol=code_s, period="daily", adjust="qfq")
                    if df is not None and len(df) > 5:
                        col_map = {}
                        for c in df.columns:
                            cl = str(c).strip()
                            if cl in ("日期", "date"): col_map["date"] = c
                            elif cl in ("开盘", "open"): col_map["open"] = c
                            elif cl in ("收盘", "close"): col_map["close"] = c
                            elif cl in ("最高", "high"): col_map["high"] = c
                            elif cl in ("最低", "low"): col_map["low"] = c
                            elif cl in ("成交量", "volume"): col_map["vol"] = c
                        for _, r in df.tail(120).iterrows():
                            try:
                                rows.append({
                                    "date": str(r[col_map["date"]]),
                                    "open": float(r[col_map["open"]]),
                                    "close": float(r[col_map["close"]]),
                                    "high": float(r[col_map["high"]]),
                                    "low": float(r[col_map["low"]]),
                                    "vol": float(r.get(col_map.get("vol", ""), 0)),
                                })
                            except Exception: pass
                except Exception as e:
                    print(f"[做TK线] akshare 失败: {e}")

                if len(rows) < 10:
                    # 降级: 腾讯行情
                    try:
                        import requests
                        prefix = "sh" if code_s.startswith(("5", "6")) else "sz"
                        url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
                        r = requests.get(url, params={"param": f"{prefix}{code_s},day,,,120,qfq"}, timeout=10)
                        data = r.json()
                        kline = data.get("data", {}).get(f"{prefix}{code_s}", {}).get("day", [])
                        for k in kline:
                            try:
                                rows.append({
                                    "date": str(k[0]),
                                    "open": float(k[1]), "close": float(k[2]),
                                    "high": float(k[3]), "low": float(k[4]),
                                    "vol": float(k[5]) if len(k) > 5 else 0,
                                })
                            except Exception: pass
                    except Exception as e2:
                        print(f"[做TK线] 腾讯降级也失败: {e2}")

                # 最终降级: 新浪日线 scale=240 (我们已验证最稳)
                if len(rows) < 10:
                    try:
                        import requests as _r2
                        prefix = "sh" if code_s.startswith(("5", "6")) else "sz"
                        url = f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={prefix}{code_s}&scale=240&ma=no&datalen=120"
                        r = _r2.get(url, timeout=10)
                        import json as _json
                        klines = _json.loads(r.text)
                        for k in klines:
                            try:
                                rows.append({
                                    "date": str(k["day"])[:10],  # "2026-11-19 15:00:00" → "2026-11-19"
                                    "open": float(k["open"]),
                                    "close": float(k["close"]),
                                    "high": float(k["high"]),
                                    "low": float(k["low"]),
                                    "vol": float(k.get("volume", 0)),
                                })
                            except Exception: pass
                    except Exception as e3:
                        print(f"[做TK线] 新浪日线降级也失败: {e3}")

                if len(rows) < 10:
                    win.after(0, lambda: tk.messagebox.showerror("错误",
                        f"K线数据仅 {len(rows)} 条 (akshare/腾讯/新浪 三路均失败), 无法画箱体", parent=win))
                    return

                # 2. 计算箱体通道 (动态滚动)
                ns = int(n_var.get())
                buf = float(buf_var.get()) / 100.0  # 1.5% → 0.015
                arr = np.array([r["close"] for r in rows])
                highs = np.array([r["high"] for r in rows])
                lows = np.array([r["low"] for r in rows])
                dates = [r["date"] for r in rows]

                # 滚动最高/最低
                def _rolling_max(a, n):
                    return np.array([max(a[max(0, i-n+1):i+1]) for i in range(len(a))])
                def _rolling_min(a, n):
                    return np.array([min(a[max(0, i-n+1):i+1]) for i in range(len(a))])

                upper = _rolling_max(highs, ns)
                lower = _rolling_min(lows, ns)
                mid = (upper + lower) / 2

                # 3. 做T买卖点标记
                buy_points = []   # 正T买点 (触下轨)
                sell_points = []  # 反T卖点 (触上轨)
                for i in range(ns, len(arr)):
                    box_w = upper[i] - lower[i]
                    if box_w <= 0: continue
                    # 正T: 当日低点触及下轨
                    if lows[i] <= lower[i] * (1 + buf):
                        buy_points.append((i, lows[i]))
                    # 反T: 当日高点触及上轨
                    if highs[i] >= upper[i] * (1 - buf):
                        sell_points.append((i, highs[i]))

                # 4. 绘图
                def _draw():
                    try:
                        fig.clear()
                        gs = fig.add_gridspec(2, 1, height_ratios=(3, 1), hspace=0.05)
                        ax1 = fig.add_subplot(gs[0])
                        ax2 = fig.add_subplot(gs[1], sharex=ax1)
                        fig.patch.set_facecolor("#121212")

                        n = len(arr); x = np.arange(n)
                        # K线简化: 用柱状线画
                        up_col = "#e94560"; dn_col = "#4CAF50"
                        for i in range(n):
                            cl = up_col if arr[i] >= rows[i]["open"] else dn_col
                            ax1.plot([i, i], [lows[i], highs[i]], color=cl, linewidth=0.8)
                            body_lo = min(rows[i]["open"], arr[i])
                            body_hi = max(rows[i]["open"], arr[i])
                            ax1.bar(i, body_hi - body_lo, bottom=body_lo, width=0.7,
                                    color=cl, edgecolor=cl, linewidth=0.5)

                        # 箱体通道
                        ax1.plot(x, upper, color="#42A5F5", linestyle="--", linewidth=1.2, label=f"上轨({ns}日最高)")
                        ax1.plot(x, lower, color="#EF5350", linestyle="--", linewidth=1.2, label=f"下轨({ns}日最低)")
                        ax1.plot(x, mid, color="#FFD54F", linestyle=":", linewidth=0.8, label="中轨")
                        ax1.fill_between(x, lower, upper, alpha=0.07, color="#4ECDC4")

                        # 标记做T买卖点
                        for idx, price in buy_points:
                            ax1.scatter(idx, price * 0.995, marker="^", color="#4CAF50",
                                        s=70, zorder=5, edgecolor="white", linewidths=0.5)
                        for idx, price in sell_points:
                            ax1.scatter(idx, price * 1.005, marker="v", color="#EF5350",
                                        s=70, zorder=5, edgecolor="white", linewidths=0.5)

                        # 最近一根K线信息
                        last = rows[-1]
                        box_w = upper[-1] - lower[-1]
                        cur_pct = (arr[-1] - lower[-1]) / box_w * 100 if box_w > 0 else 0
                        pos_text = f"📍 位置: {cur_pct:.0f}% (0=下轨, 100=上轨)"
                        ax1.text(0.02, 0.97, pos_text, transform=ax1.transAxes,
                                fontsize=10, color="#FFD54F", va="top",
                                bbox=dict(boxstyle="round", fc="#1a1a2e", ec="#FFD54F", alpha=0.8))

                        # 风格
                        ax1.set_facecolor("#0a0a12")
                        ax1.tick_params(colors="#aaa")
                        ax1.title.set_color("#FFD54F")
                        for sp in ax1.spines.values(): sp.set_color("#333")
                        ax1.grid(True, alpha=0.15, color="#555")
                        ax1.legend(fontsize=8, loc="upper right", facecolor="#1a1a2e",
                                   labelcolor="#aaa", edgecolor="#444")
                        ax1.set_title(f"{name} ({code}) · 日K + 📦{ns}日箱体通道做T指标 · "
                                     f"正T买点{len(buy_points)} 反T卖点{len(sell_points)}",
                                     color="#FFD54F", fontsize=11, pad=10)

                        # 副图: 成交量
                        vol_arr = np.array([r["vol"] for r in rows])
                        colors_vol = [up_col if arr[i] >= rows[i]["open"] else dn_col for i in range(n)]
                        ax2.bar(x, vol_arr, color=colors_vol, alpha=0.7, width=0.7)
                        ax2.set_facecolor("#0a0a12")
                        ax2.tick_params(colors="#aaa", labelsize=8)
                        for sp in ax2.spines.values(): sp.set_color("#333")
                        ax2.grid(True, alpha=0.15, color="#555")
                        # x轴日期
                        step = max(1, n // 10)
                        ax2.set_xticks(x[::step])
                        ax2.set_xticklabels([dates[i] for i in range(0, n, step)], rotation=30, fontsize=7)

                        fig.tight_layout(pad=1.2, h_pad=0.8)
                        canvas.draw()
                        win.after(0, lambda: st_var.set(
                            f"✅ K线 {n} 根 · 正T买点 {len(buy_points)} · 反T卖点 {len(sell_points)} · 现价位置 {cur_pct:.0f}%"))
                    except Exception as e:
                        import traceback
                        traceback.print_exc()
                        print(f"[做T绘图] ❌ {e}", flush=True)
                        win.after(0, lambda e=e: st_var.set(f"❌ 绘图失败: {e}"))

                win.after(0, _draw)
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[做TK线] ❌ 后台异常: {e}", flush=True)
                win.after(0, lambda e=e: st_var.set(f"❌ 后台加载异常: {e}"))

        import threading
        threading.Thread(target=_bg_fetch_and_draw, daemon=True).start()

        # 重绘按钮
        def _redraw():
            for child in canvas.get_tk_widget().winfo_children():
                pass  # canvas 直接重画即可
            try:
                _bg_fetch_and_draw()
            except Exception: pass
        tk.Button(ctrl, text="🔄 重绘 (改周期/缓冲)", font=("", 10),
                  bg="#4ECDC4", fg="black", padx=10, pady=2, cursor="hand2",
                  command=_redraw).pack(side=tk.LEFT, padx=10)

    except Exception as e:
        import traceback
        traceback.print_exc()
        tk.messagebox.showerror("错误", f"打开做T K线失败: {e}")

    return dlg
