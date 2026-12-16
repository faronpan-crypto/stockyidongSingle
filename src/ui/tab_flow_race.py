# -*- coding: utf-8 -*-
"""🌊 板块资金轮动看板（替代原「🎡 大转盘」）

核心设计（与需求一致）：
    OW_DATA = { dates:[...], sectors:[...], flow{sector:[..]}, pct{sector:[..]},
                ret{sector:[..]}, breadth{sector:[..]}, turnover{sector:[..]} }
    —— sector × day 二维矩阵，一次构建，所有视图共享；
    render(cur) 是唯一驱动入口，时间轴/播放/拖动只改 cur 索引；
    matplotlib 侧复用 artist（set_width / set_offsets / set_data）做增量更新，
    配合 canvas.draw_idle() 得到平滑过渡，避免整页重建。

视图：
    ① 赛马图    窗口累计净占比排名（红涨绿跌，逐日重排）
    ② 轮动散点  横=近5日累计、纵=当日，四象限（持续吸金/新启动/衰减/持续失血），点大小=成交额占比
    ③ 热力图   板块 × 时间净占比（图/表切换）
    ④ 状态徽章 + 告警清单 + 仓位规则表 + 首笔仓位计算器

数据源（多源回退链）：
    东财板块资金流（push2，本机常不通，5s 超时）→ 新浪行业/宽基指数日线代理
    （净流入估算 = 成交额 × CLV，CLV=((C-L)-(H-C))/(H-L)）
    → 上次成功快照 ~/.stockyidong_ow_data.json
"""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

BG = "#FFFFFF"
CARD = "#F5F7FA"
FG = "#1A237E"
RED = "#D32F2F"
GREEN = "#2E7D32"
GOLD = "#F9A825"
SNAP = os.path.expanduser("~/.stockyidong_ow_data.json")

_LOCK = threading.Lock()
_MEM = {"data": None, "ts": 0.0}

GUIDE_TEXT = """🌊 板块资金轮动看板 —— 怎么读、怎么用

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
一、这个看板在回答什么
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
A股每天赚不赚钱，很大程度取决于「钱在哪个板块」。这个看板把
「29 个行业/风格板块 × 最近 60 个交易日」的资金进出做成一张矩阵，
用播放、拖动的方式一天一天看，判断三件事：
  1) 钱在往哪些板块集中（主线）
  2) 主线是刚开始、正在强化，还是快结束了
  3) 现在该进攻还是防守（决定总仓位）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
二、先看右上角「市场状态」徽章（决定你今天的仓位）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  进攻：上涨板块 ≥60% 且主线 5 日累计资金为正  → 总仓位 70%-90%
  精选：上涨板块 40%-60%                        → 总仓位 40%-60%
  控制：上涨板块 20%-40%                        → 总仓位 20%-40%
  观望：上涨板块 <20%                           → 总仓位 0%-20%
（单笔上限、集中度上限见「📏 仓位规则」页；只给规则，不是买卖建议）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
三、四张图分别怎么看
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
① 赛马图（左上）
   横向条形 = 当前窗口内累计净占比，红=净流入、绿=净流出。
   每天条形的长度和顺序会重排 —— 观察「名次变化」比看绝对值更有用：
   · 某板块连续往上爬 → 资金在持续买入，是主线候选
   · 第一名频繁换人 → 没有主线，属于快速轮动，别重仓

② 轮动散点（右上）
   横轴 = 近 5 日累计净占比，纵轴 = 当日净占比；点大小 = 成交额占比。
   四个象限：
   · 右上：持续吸金（既有 5 日底子，今天还在买）→ 最强，优先
   · 右下：新启动（5 日没积累，今天突然进钱）→ 观察是否连续
   · 左上：衰减（5 日有底子，今天开始流出）→ 兑现/减仓
   · 左下：持续失血（两头都流出）→ 回避
   离原点越远，强度越高；贴着原点的一圈基本是噪音。

③ 热力图（下方）
   每一行是一个板块，每一列是一天，颜色 = 当日净占比（红进绿出），
   深蓝色竖线 = 你当前所在的那一天。
   用法：找「连续好几格发红」的行 —— 那才是真主线；
   只有一两格红的，多数是一日游。
   排在最上面的行 = 近 5 日累计最强（会随日期变化）。

④ 告警清单（右侧「⚠ 告警」）
   主线切换、背离（涨了但资金在跑 / 跌了但资金在买）、
   大额异动（超过 40 日 97 分位）、广度收缩、状态跃迁。
   这些是「需要你停下来想一下」的信号，不是自动买卖指令。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
四、新增的三个 Tab
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 当日板块：今天的板块资金总榜，含涨跌幅、净占比、成交额占比、
   近 5/10 日累计、量能倍数，并自动标出「背离」。
   → 用来回答：今天钱到底进了哪 3 个板块？

⚡ 主力高频参与：给每个板块打「高频参与度」（0-100）
   = 量能加速 55% + 连续净流入天数 25% + 当日净流强度 20%
   分档：低 0-15 观望 / 中 15-30 跟踪 / 高 30-80 积极关注 / 超高 80+ 注意风控
   → 用来回答：哪些板块正在被高频资金频繁扫货（放量 + 连续流入）。

🐉 主线妖股回落：把上次「妖股扫描」的名单拉出来，算出每只
   「距近 20 日最高点回撤 %」和当日/近 5 日表现。
   → 用来回答：妖股是不是开始退潮了？
     回撤 ≤ -15% 判定「深度回落·退潮风险」；仍在高位（回撤 <3%）
     提示「警惕补跌」。妖股集体回落 = 主线情绪见顶的重要信号。

🏭 行业实况(真实)：49 个新浪行业的**真实**行情 —— 涨跌幅、成交额（亿元）、
   成分股上涨家数占比（广度）、领涨股及其涨幅，并自动标注
   「普涨·资金真实流入 / 指数涨但多数股票跌 / 指数跌但多数股票涨 / 普跌」。
   双击任意行 → 弹出该行业领涨股的**真实主力净流入**（超大单 + 大单，亿元）。
   → 用来回答：今天哪个行业是真的普涨，还是只有权重在拉指数。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
五、操作流程建议（每天 1 次就够）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. 打开看板 → 看右上角徽章，先定今天的总仓位区间
2. 看「📋 当日板块」：今天净流入前 3 是谁，量能有没有放大
3. 看「⚡ 主力高频参与」：前 5 名是否与第 2 步一致（一致才可信）
4. 看热力图：前三名是不是「连续红」而不是一日游
5. 看「🐉 主线妖股回落」：若集体深回撤，把仓位降一档
6. 点「▶ 播放」把最近 10 天的热力图跑一遍，感受轮动方向

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
六、数据口径与限制（务必知道）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 数据源：东财板块资金流（可用时）→ 新浪指数日线代理（估算）
  估算口径：净流入 ≈ 成交额 × CLV × 0.2，CLV=((收-低)-(高-收))/(高-低)
  因此「净占比」是相对强度（±20% 内），不是真实的主力资金金额。
· 日线数据截至上一交易日收盘；盘中要看当日，请等收盘后刷新。
· 看板只做「状态判断 + 仓位规则映射」，不构成任何买卖建议。
· 右侧「📏 仓位规则」里的计算器：仓位 = 账户 × 单笔风险% ÷ 止损距离%，
  默认 100万 × 2% ÷ 8% = 25万（25%），仅为公式演示。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
七、主线六态状态机（🧭 状态机页）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
每根板块每天都归入六态之一，判定维度：连续净流入(出)天数 +
广度（近5日上涨天数占比）+ 当日净占比 + 与前 3 日均值比较。
  主升：连续吸金 ≥2 日 且 广度 ≥60%      → 仓位 30–40%
  启动：当日转正、前 3 日仍为负、广度≥50% → 仓位 10–20%（试错仓）
  回流：分歧后单日重回净流入、5日为正     → 仓位 10–15%
  观察：异动但深度/广度不足              → 仓位 0–10%
  分歧：5日累计仍为正但当日转负          → 减半 / 不加
  退潮：连续流出 ≥2 日 且 广度 <45%       → 0%，退出观察池
顶部摘要给出：窗口内最强板块、主升个数、吸金板块占比、RISK ON/中性/OFF。
加仓条件：原逻辑强化 + 量价配合 + 环境升级；
减仓条件：逻辑削弱 / 走势偏离 / 出现替代方向 / 环境恶化 / 达目标止盈位。
关键位触碰 ≠ 突破，需收盘确认或次日延续。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
八、方法论要点（避免误读）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
① 不孤立看单日：看连续性、集中度、与指数/情绪的共振，单日流入多是噪音。
② 区分行为性质：趋势性布局（连续多日同向、分布广）/ 事件性交易 / 被动配置 / 短期避险。
③ 看背离：流入但股价跌、流出但股价涨往往是反向信号；净流入不等于必涨。
④ 资金流是「大单/中单/小单」的统计推断，需与涨幅榜、成交额占比、广度、快讯交叉验证。
⑤ 板块轮动是结果不是预测，别用后视镜推「下一个是谁」；过度拥挤的板块短期风险更大。
⑥ 告警分级：盘中级（价位/资金异动）、日级（趋势+收盘复盘）、事件级（公告/停牌）分通道。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
九、数据接入现状（已接真实源）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✅ 已接入（真实，无需 token）：
   · 新浪行业板块 newSinaHy.php —— 49 个行业真实涨跌幅、成交额（亿元）、
     成分股数、领涨股及涨幅
   · 新浪板块成分 Market_Center.getHQNodeData —— 逐行业真实上涨家数占比（广度）
   · 新浪个股资金流 MoneyFlow.ssi_ssfx_flzjtj —— 超大单 + 大单净流入（亿元），
     用于「🏭 行业实况」双击查看领涨股真实主力资金
   · 新浪/腾讯指数日线 —— 历史 60 个交易日的价格/成交量序列（回放用）
⚠️ 仍为估算：
   · 历史逐日「净占比」用 CLV×20 估算（成交额×方向位置），因为逐日板块资金流
     没有可用的公开源；数值是相对强度，不是真实主力金额
❌ 本机不可达（已自动降级）：
   · 东方财富 push2 / push2his（RemoteDisconnected）
   · AKShare 东财系接口（内部同一域名）
   · tushare（token 限频 1 次/小时）
接入方式：所有取数都带 5~8s 超时 + 线程池并发 + 5 分钟缓存 + 快照回退，
任一源失败不会卡住界面，状态栏会标注当前数据源与更新时间。
"""

STATES = [
    ("进攻", "#C62828", "70%-90%", "≤25%", "≤40%")
    , ("精选", "#EF6C00", "40%-60%", "≤20%", "≤35%"),
    ("控制", "#1565C0", "20%-40%", "≤15%", "≤30%"),
    ("观望", "#455A64", "0%-20%", "≤10%", "≤25%"),
]

# 主线六态 → 仓位规则（与需求文档一致）
STATE_RULES = [
    ("主升", "#C62828", "30–40%", "连续吸金 + 内部扩散；受行业集中度上限约束，不加在已大幅浮盈之上"),
    ("启动", "#EF6C00", "10–20%", "由弱转强、广度改善；试错仓，等验证（走势符合预期 + 量价配合）再放大"),
    ("回流", "#6A1B9A", "10–15%", "分歧后重回前列，先小仓验证承接"),
    ("观察", "#1565C0", "0–10%", "只跟踪不重仓，等待状态升级"),
    ("分歧", "#F9A825", "减半 / 不加", "资金转负、承接待验，不做逆势加码"),
    ("退潮", "#37474F", "0%", "持续流出 + 广度收缩 + 负反馈扩大，退出观察池"),
]
_STATE_ORDER = {s: i for i, (s, *_rest) in enumerate(STATE_RULES)}
_STATE_COLOR = {s: c for s, c, *_rest in STATE_RULES}


# ══════════════════════════ 真实行业数据（新浪） ══════════════════════════
_SSL_CTX = None
_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
       "Referer": "https://finance.sina.com.cn"}


def _http(url, timeout=8):
    import ssl as _s
    import urllib.request
    global _SSL_CTX
    if _SSL_CTX is None:
        _SSL_CTX = _s.create_default_context()
        _SSL_CTX.check_hostname = False
        _SSL_CTX.verify_mode = _s.CERT_NONE
    req = urllib.request.Request(url, headers=_UA)
    return urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX).read()


def fetch_sina_industries():
    """新浪行业板块实况（真实）：涨跌幅、成交额、成分数、领涨股"""
    raw = _http("https://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php")
    txt = raw.decode("gbk", "ignore")
    js = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
    out = []
    for code, line in js.items():
        p = str(line).split(",")
        if len(p) < 13:
            continue
        try:
            out.append({"code": code, "name": p[1], "count": int(float(p[2])),
                        "pct": float(p[5]), "amount": float(p[7]),
                        "lead_code": p[8], "lead": p[12],
                        "lead_pct": float(p[9])})
        except Exception:
            continue
    out.sort(key=lambda r: -r["pct"])
    return out


def fetch_industry_breadth(code, num=200):
    """行业成分股上涨家数占比（真实）"""
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"Market_Center.getHQNodeData?page=1&num={num}&sort=changepercent&asc=0"
           f"&node={code}&symbol=&_s_r_a=page")
    try:
        arr = json.loads(_http(url, timeout=6).decode("gbk", "ignore"))
    except Exception:
        return None
    if not arr:
        return None
    up = sum(1 for x in arr if float(x.get("changepercent") or 0) > 0)
    return up, len(arr)


def fetch_industry_constituents(code, num=200):
    """行业成分股（真实）：按成交额降序，返回 [{code,symbol,name,pct,amount}]"""
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"Market_Center.getHQNodeData?page=1&num={num}&sort=amount&asc=0"
           f"&node={code}&symbol=&_s_r_a=page")
    try:
        arr = json.loads(_http(url, timeout=8).decode("gbk", "ignore"))
    except Exception:
        return []
    out = []
    for x in arr or []:
        sym = str(x.get("symbol") or "")
        out.append({"symbol": sym,
                    "code": str(x.get("code") or sym[-6:]),
                    "name": str(x.get("name") or ""),
                    "pct": float(x.get("changepercent") or 0),
                    "amount": float(x.get("amount") or 0)})
    return out


def fetch_stock_main_flow(symbol):
    """个股主力净流入（真实）：超大单 + 大单，单位亿元"""
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"MoneyFlow.ssi_ssfx_flzjtj?daima={symbol}")
    js = json.loads(_http(url, timeout=6).decode("gbk", "ignore"))
    r0 = float(js.get("r0_in", 0)) - float(js.get("r0_out", 0))
    r1 = float(js.get("r1_in", 0)) - float(js.get("r1_out", 0))
    return (r0 + r1) / 1e8


# ══════════ 板块成分股（龙头强弱 + 资金/量比 + 列头排序 + 个股联动） ══════════
_SINA_IND_CACHE = {"t": 0.0, "rows": []}


def _qf(v):
    try:
        return float(v)
    except Exception:
        return 0.0


def _cl01(v):
    return max(0.0, min(1.0, v))


def _sina_inds_cached(ttl=300):
    """新浪行业列表（带 code），本地缓存 5 分钟，用于 板块名 → 板块代码"""
    import time as _t
    now = _t.time()
    if not _SINA_IND_CACHE["rows"] or now - _SINA_IND_CACHE["t"] > ttl:
        try:
            _SINA_IND_CACHE["rows"] = fetch_sina_industries()
            _SINA_IND_CACHE["t"] = now
        except Exception:
            pass
    return _SINA_IND_CACHE["rows"]


def fetch_tencent_batch(symbols):
    """腾讯批量实时：名称 / 涨跌幅 / 换手% / 成交额(万) / 量比"""
    out = {}
    syms = [str(s) for s in symbols if s]
    for i in range(0, len(syms), 40):
        chunk = syms[i:i + 40]
        try:
            txt = _http("https://qt.gtimg.cn/q=" + ",".join(chunk),
                        timeout=8).decode("gbk", "ignore")
        except Exception:
            continue
        for seg in txt.split(";"):
            if "=" not in seg or '"' not in seg:
                continue
            key = seg.split("=")[0].strip().replace("v_", "")
            try:
                p = seg.split('"')[1].split("~")
                if len(p) < 50:
                    continue
                out[key] = {"name": p[1], "pct": _qf(p[32]),
                            "turn": _qf(p[38]), "amt": _qf(p[37]),
                            "vr": _qf(p[49])}
            except Exception:
                continue
    return out


def _safe_flow(symbol):
    try:
        return fetch_stock_main_flow(symbol)
    except Exception:
        return 0.0


# 指数类板块（中证/国证宽基）→ 新浪行业节点近似映射，用于取真实成分股
_SINA_IND_ALIAS = {
    "中证能源": ["煤炭行业", "石油行业", "电力行业"],
    "中证材料": ["有色金属", "化工行业", "钢铁行业", "建筑建材"],
    "中证工业": ["机械行业", "汽车制造", "船舶制造", "飞机制造", "电器行业"],
    "中证可选": ["汽车制造", "家电行业", "商业百货", "服装鞋类", "家具行业"],
    "中证消费": ["食品行业", "酿酒行业", "商业百货", "农林牧渔"],
    "中证医药": ["生物制药", "医疗器械", "化工行业"],
    "中证金融": ["金融行业", "综合行业"],
    "中证信息": ["电子信息", "电子器件", "仪器仪表"],
    "中证电信": ["电子信息", "仪器仪表"],
    "中证公用": ["电力行业", "供水供气", "环保行业"],
    "农林牧渔": ["农林牧渔", "农药化肥"],
    "采矿": ["煤炭行业", "有色金属", "石油行业"],
    "制造": ["机械行业", "电子器件", "汽车制造"],
    "水电": ["电力行业", "供水供气"],
    "建筑": ["建筑建材", "水泥行业"],
    "批零": ["商业百货", "物资外贸"],
    "运输": ["交通运输", "公路桥梁"],
    "房地产": ["房地产", "开发区"],
    "IT": ["电子信息", "电子器件"],
    "金融": ["金融行业", "综合行业"],
    "国证有色": ["有色金属"],
    "国证食品": ["食品行业", "酿酒行业"],
    "国证医药": ["生物制药", "医疗器械"],
    "中证军工": ["飞机制造", "船舶制造", "仪器仪表"],
    "证券公司": ["金融行业"],
    "中证银行": ["金融行业"],
    "中证医疗": ["医疗器械", "生物制药"],
    "医疗健康": ["医疗器械", "生物制药"],
    "中证白酒": ["酿酒行业"],
    "中证新能": ["发电设备", "汽车制造", "化工行业"],
    "中证传媒": ["传媒娱乐"],
    "中证环保": ["环保行业"],
    "CS新能车": ["汽车制造", "电子器件"],
    "国证芯片": ["电子器件", "电子信息"],
    "新能电池": ["电子器件", "化工行业"],
}


def _codes_for_sector(name, code=None):
    """板块名 → 新浪行业节点代码列表（新浪行业直接用；中证/国证按行业近似映射）"""
    if code and str(code).startswith("new_"):
        return [code], False
    inds = _sina_inds_cached()
    by_name = {r["name"]: r["code"] for r in inds if r.get("code")}
    if name in by_name:
        return [by_name[name]], False
    alias = _SINA_IND_ALIAS.get(name)
    approx = True
    if not alias:
        alias = [n for n in by_name if n and (n in name or name in n)]
    if not alias:
        alias = [n for n in by_name
                 if any(k in name for k in (n[:2],)) and len(n) >= 2]
    return [by_name[n] for n in (alias or []) if n in by_name], approx


class MemberPanel:
    """板块成分股面板：默认按龙头强度排序，点列头可按该列排序，单击个股开 ENE 式联动窗口"""

    COLS = (("rank", "#", 42), ("name", "成分股", 104), ("pct", "涨跌%", 66),
            ("flow", "主力净流入(亿)", 108), ("ratio", "净流入占比%", 98),
            ("vr", "量比", 58), ("turn", "换手%", 64), ("amt", "成交额(亿)", 88),
            ("score", "强度", 56), ("tag", "角色", 62))

    def __init__(self, master, app=None, height=8):
        self.app = app
        self.rows = []
        self.sort_key, self.sort_desc = "score", True
        self.cur_code, self.cur_name, self.win_ref = None, None, None

        self.frame = tk.Frame(master, bg=CARD)
        if isinstance(master, tk.PanedWindow):
            master.add(self.frame, minsize=150, stretch="never")
        else:
            self.frame.pack(side="bottom", fill="both", expand=True)

        head = tk.Frame(self.frame, bg=CARD)
        head.pack(fill="x")
        self.lb = tk.Label(head, text="成分股：点击上方板块加载（默认按龙头强度排序）",
                           bg=CARD, fg="#37474F", font=("", 11, "bold"))
        self.lb.pack(side="left", padx=6)
        tk.Label(head, text="点列头排序 · 单击个股看 ENE 式联动窗口",
                 bg=CARD, fg="#78909C", font=("", 9)).pack(side="right", padx=6)

        cols = tuple(c for c, _, _ in self.COLS)
        self.tv = ttk.Treeview(self.frame, columns=cols, show="headings",
                               height=height, style="FR.Treeview")
        for c, t, w in self.COLS:
            self.tv.heading(c, text=t, command=lambda k=c: self._sort_by(k))
            self.tv.column(c, width=w, anchor="center" if c != "name" else "w")
        sb = ttk.Scrollbar(self.frame, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=2)
        sb.pack(side="right", fill="y", pady=2)
        self.tv.tag_configure("lead", foreground=RED)
        self.tv.tag_configure("mid", foreground="#EF6C00")
        self.tv.tag_configure("follow", foreground="#546E7A")
        self.tv.bind("<<TreeviewSelect>>", self._on_pick)

    # ---------- 加载 ----------
    def load(self, sector_name, sector_code=None):
        if not sector_name:
            return
        self.cur_name = sector_name
        self.sort_key, self.sort_desc = "score", True     # 每次加载默认按龙头强度降序
        self.lb.configure(text=f"⏳ {sector_name} 成分股加载中（资金/量比）…")
        self.tv.delete(*self.tv.get_children())

        def _job():
            codes, approx = _codes_for_sector(sector_name, sector_code)
            if not codes:
                self._ui(lambda: self.lb.configure(
                    text=f"❌ 未找到板块「{sector_name}」的成分股（可切到「🏭 行业实况」选新浪行业）"))
                return
            self.cur_code = codes[0] if len(codes) == 1 else None
            merged = {}
            for c in codes[:4]:
                for r in (fetch_industry_constituents(c, num=80) or []):
                    old = merged.get(r["symbol"])
                    if old is None or (r.get("amount") or 0) > (old.get("amount") or 0):
                        merged[r["symbol"]] = r
            rows = sorted(merged.values(), key=lambda x: -(x.get("amount") or 0))[:40]
            if not rows:
                self._ui(lambda: self.lb.configure(text=f"❌ {sector_name} 成分股取数失败"))
                return
            top = rows[:40]
            q = fetch_tencent_batch([r["symbol"] for r in top])
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=10) as ex:
                flows = list(ex.map(lambda r: _safe_flow(r["symbol"]), top))
            out = []
            for r, fl in zip(top, flows):
                amt = (r.get("amount") or 0) / 1e8
                qq = q.get(r["symbol"], {})
                vr, turn = qq.get("vr", 0), qq.get("turn", 0)
                ratio = (fl / amt * 100) if amt > 0 else 0.0
                sc = (40 * _cl01((r["pct"] + 3) / 13)
                      + 30 * _cl01(ratio / 15)
                      + 20 * _cl01((vr - 0.8) / 2.2)
                      + 10 * _cl01(amt / 20))
                tag = "龙头" if sc >= 65 else ("中坚" if sc >= 45 else "跟风")
                out.append({"symbol": r["symbol"], "code": r["code"], "name": r["name"],
                            "pct": r["pct"], "amt": amt, "flow": fl, "ratio": ratio,
                            "vr": vr, "turn": turn, "score": round(sc, 1), "tag": tag})
            self._ui(lambda: self._render(out, sector_name))
            if approx:
                self.approx = True
            else:
                self.approx = False

        threading.Thread(target=_job, daemon=True).start()

    def _ui(self, fn):
        try:
            self.frame.after(0, fn)
        except Exception:
            pass

    # ---------- 渲染 / 排序 ----------
    def _sort_by(self, key):
        if key == "rank":
            key = "score"
        if self.sort_key == key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key, self.sort_desc = key, key in ("pct", "flow", "ratio",
                                                        "vr", "turn", "amt", "score")
        self._render(self.rows, self.cur_name or "")

    def _render(self, rows, sector_name=""):
        self.rows = rows
        k, desc = self.sort_key, self.sort_desc
        data = sorted(rows, key=lambda r: (str(r.get(k, "")) if k == "name" else r.get(k, 0)),
                      reverse=desc)
        self.tv.delete(*self.tv.get_children())
        for i, r in enumerate(data, 1):
            tag = {"龙头": "lead", "中坚": "mid"}.get(r["tag"], "follow")
            self.tv.insert("", "end", iid=r["symbol"], values=(
                i, r["name"], f"{r['pct']:+.2f}", f"{r['flow']:+.2f}",
                f"{r['ratio']:+.1f}", f"{r['vr']:.2f}", f"{r['turn']:.2f}",
                f"{r['amt']:.1f}", f"{r['score']:.0f}", r["tag"]), tags=(tag,))
        arrow = " ↓" if desc else " ↑"
        for c, t, _w in self.COLS:
            self.tv.heading(c, text=t + (arrow if c == k else ""),
                            command=lambda kk=c: self._sort_by(kk))
        note = "（按对应新浪行业成分近似）" if getattr(self, "approx", False) else ""
        self.lb.configure(text=f"📋 {sector_name} 成分股 {len(data)} 只{note}"
                               f"（按「{dict((c, t) for c, t, _ in self.COLS).get(k, k)}」"
                               f"{'降序' if desc else '升序'}）")

    # ---------- 个股联动 ----------
    def _on_pick(self, _e=None):
        sel = self.tv.selection()
        if not sel or not self.rows:
            return
        sym = sel[0]
        rec = next((r for r in self.rows if r["symbol"] == sym), None)
        if not rec:
            return
        try:
            if self.win_ref is not None and self.win_ref.win.winfo_exists():
                self.win_ref.win.lift()
                self.win_ref.focus(sym, rec["name"])
                return
        except Exception:
            pass
        try:
            from ui.sector_kline import show_sector_kline
        except ImportError:
            from src.ui.sector_kline import show_sector_kline
        try:
            self.win_ref = show_sector_kline(self.frame, self.cur_code,
                                             self.cur_name or "板块",
                                             app=self.app, focus=sym,
                                             members=self.rows)
        except Exception as e:
            print(f"[板块成分股] 打开窗口失败: {e}", flush=True)



# ══════════════════════════ 数据层 ══════════════════════════
def _fetch_em_board(timeout=5):
    """东财板块资金流（一级行业）。本机常被断连，失败直接抛异常走代理。"""
    import urllib.request
    url = ("https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=100&po=1&np=1"
           "&fltt=2&invt=2&fid=f62&fs=m%3A90%2Bt%3A2&fields=f12,f14,f3,f62,f184")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        js = json.loads(r.read().decode("utf-8", "ignore"))
    rows = ((js.get("data") or {}).get("diff")) or []
    out = {}
    for it in rows:
        name = str(it.get("f14") or "").strip()
        if not name:
            continue
        out[name] = {"pct": float(it.get("f3") or 0),
                     "flow": float(it.get("f62") or 0) / 1e8,     # 亿元
                     "pct_flow": float(it.get("f184") or 0)}
    return out


def _proxy_matrix(days=60):
    """新浪指数日线代理：真实 OHLCV → 净流入估算（成交额 × CLV）。"""
    try:
        from quant.live_sources import SECTOR_SYMBOLS, fetch_kline
    except ImportError:
        from src.quant.live_sources import SECTOR_SYMBOLS, fetch_kline

    items = list(SECTOR_SYMBOLS)[:40]
    result = {}

    def _one(pair):
        name, sym = pair
        try:
            rows = fetch_kline(sym, 240, days + 20)
            if rows and len(rows) >= 10:
                return name, rows
        except Exception:
            pass
        return name, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        for name, rows in ex.map(_one, items):
            if rows:
                result[name] = rows
    return result


def build_ow_data(days=60, use_em=True):
    """构建 OW_DATA（sector × day）"""
    src = "新浪代理(估算)"
    em = None
    if use_em:
        box = {}
        def _em():
            try:
                box["v"] = _fetch_em_board(5)
            except Exception:
                box["v"] = None
        _th = threading.Thread(target=_em, daemon=True)
        _th.start()
        _th.join(6)                 # 最多等 6 秒，避免东财不可达时卡住
        em = box.get("v")
    raw = _proxy_matrix(days)
    if not raw:
        raise RuntimeError("行情源不可用（新浪代理也失败）")

    # 统一日期轴：取「过半板块都有数据」的最近交易日（个别指数数据陈旧，直接不参与）
    from collections import Counter
    cnt = Counter()
    for rows in raw.values():
        for r in rows[-80:]:
            cnt[str(r.get("day") or r.get("date"))[:10]] += 1
    keep_n = max(1, int(len(raw) * 0.5))
    dates = sorted(d for d, c in cnt.items() if c >= keep_n)[-days:]
    if not dates:
        raise RuntimeError("无可用共同交易日")

    secs, flow, pct, ret, brd, turn, amt = [], {}, {}, {}, {}, {}, {}
    for name, rows in raw.items():
        idx = {str(r.get("day") or r.get("date"))[:10]: r for r in rows}
        if any(d not in idx for d in dates):
            continue                                   # 数据不完整的板块跳过
        seq = [idx[d] for d in dates]
        closes = [float(r.get("close") or 0) for r in seq]
        highs = [float(r.get("high") or r.get("close") or 0) for r in seq]
        lows = [float(r.get("low") or r.get("close") or 0) for r in seq]
        vols = [float(r.get("vol") or r.get("volume") or 0) for r in seq]
        fl, pt, rt, bt, tr = [], [], [], [], []
        for i, d in enumerate(dates):
            c, h, l, v = closes[i], highs[i], lows[i], vols[i]
            rng = max(h - l, 1e-9)
            clv = ((c - l) - (h - c)) / rng if rng > 0 else 0.0
            amount = c * v                                    # 成交额（相对量纲）
            fl.append(amount * clv * 0.2)                     # 净流入估算（CLV×成交额×0.2）
            prev = closes[i - 1] if i else c
            rt.append((c / prev - 1) * 100 if prev else 0.0)  # 当日涨跌%
            upto = closes[max(0, i - 4):i + 1]
            bt.append(sum(1 for k in range(1, len(upto)) if upto[k] > upto[k - 1])
                      / max(1, len(upto) - 1) * 100)          # 近5日上涨天数占比
            tr.append(amount)
        secs.append(name)
        flow[name] = fl
        ret[name] = rt
        brd[name] = bt
        turn[name] = tr
        amt[name] = list(tr)          # 原始成交额（未被占比归一化）
        pt = [0.0] * len(dates)
        pct[name] = pt

    # 净占比：按板块自身成交额归一（= CLV × 100），跨板块可比、不受盘子大小影响
    n = len(dates)
    for s in secs:
        a = amt[s]
        for i in range(n):
            pct[s][i] = (flow[s][i] / a[i] * 100) if a[i] else 0.0
    # 成交额占比
    for i in range(n):
        tot = sum(turn[s][i] for s in secs) or 1.0
        for s in secs:
            turn[s][i] = turn[s][i] / tot * 100

    # 东财当日真实资金流（若有）覆盖最后一天
    if em:
        src = "东财资金流 + 新浪日线"
        for s in secs:
            hit = next((v for k, v in em.items() if k in s or s in k), None)
            if hit:
                pct[s][-1] = hit["pct_flow"]
                flow[s][-1] = hit["flow"]
                ret[s][-1] = hit["pct"]

    return {"dates": dates, "sectors": secs, "flow": flow, "pct": pct,
            "ret": ret, "breadth": brd, "turnover": turn, "amt": amt,
            "src": src, "ts": time.strftime("%Y-%m-%d %H:%M")}


def load_ow_data(days=60):
    """带缓存与快照回退的数据入口"""
    now = time.time()
    with _LOCK:
        if _MEM["data"] and now - _MEM["ts"] < 600:
            return _MEM["data"]
    try:
        data = build_ow_data(days)
        with _LOCK:
            _MEM.update(data=data, ts=now)
        try:
            with open(SNAP, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass
        return data
    except Exception:
        try:
            with open(SNAP, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["src"] = data.get("src", "") + "(上次快照)"
            with _LOCK:
                _MEM.update(data=data, ts=now)
            return data
        except Exception:
            raise


# ══════════════════════════ 分析层 ══════════════════════════
def _win_sum(arr, cur, win):
    return sum(arr[max(0, cur - win + 1):cur + 1])


def market_state(D, cur):
    """根据当日上涨板块占比 + 主线强度给状态徽章"""
    up = sum(1 for s in D["sectors"] if D["ret"][s][cur] > 0)
    ratio = up / max(1, len(D["sectors"])) * 100
    win5 = sorted(((s, _win_sum(D["pct"][s], cur, 5)) for s in D["sectors"]),
                  key=lambda x: -x[1])
    lead = win5[0][1] if win5 else 0
    conc = sum(v for _, v in win5[:5]) or 0          # 前5集中度
    if ratio >= 60 and lead > 0:
        return "进攻", ratio, conc
    if ratio >= 40:
        return "精选", ratio, conc
    if ratio >= 20:
        return "控制", ratio, conc
    return "观望", ratio, conc


def sector_state(D, s, cur):
    """六态状态机：观察 / 启动 / 主升 / 分歧 / 回流 / 退潮

    判定维度：连续净流入(出)天数、广度（近5日上涨天数占比）、当日净占比、
    与前 3 日均值比较（资金是否在加速）。
    """
    pct = D["pct"][s]
    p = pct[cur]
    br = D["breadth"][s][cur]
    prev = pct[max(0, cur - 3):cur]
    avg3 = sum(prev) / len(prev) if prev else 0.0
    d5 = _win_sum(pct, cur, 5)
    s_in = s_out = 0
    for i in range(cur, -1, -1):
        if pct[i] > 0:
            s_in += 1
        else:
            break
    for i in range(cur, -1, -1):
        if pct[i] < 0:
            s_out += 1
        else:
            break
    if s_out >= 2 and p < 0 and br < 45 and p < avg3:
        return "退潮", s_out, "连续流出且广度收缩"
    if s_in >= 2 and p > 0 and br >= 60:
        return "主升", s_in, "连续吸金 + 内部扩散"
    if p > 0 and avg3 <= 0 and br >= 50:
        return "启动", s_in, "由弱转强，广度改善"
    if p > 0 and d5 > 0 and s_in == 1 and prev and prev[-1] <= 0:
        return "回流", s_in, "分歧后重回前列"
    if p < 0 and d5 > 0:
        return "分歧", s_out, "资金转负，承接待验"
    return "观察", max(s_in, s_out), "异动但深度广度不足"


def build_alerts(D, cur):
    """告警清单：主线切换 / 背离 / 广度收缩 / 大额异动 / 状态跃迁"""
    out = []
    secs, pct, ret = D["sectors"], D["pct"], D["ret"]
    dates = D["dates"]

    def ranked(c):
        return [s for s, _ in sorted(((s, _win_sum(pct[s], c, 5)) for s in secs),
                                     key=lambda x: -x[1])]

    if cur >= 5:
        r_now, r_old = ranked(cur), ranked(cur - 5)
        if r_now and r_old and r_now[0] != r_old[0]:
            out.append(("主线切换", f"5日累计资金第一：{r_old[0]} → {r_now[0]}",
                        GOLD))
    # 背离：涨但资金流出 / 跌但资金流入
    div = sorted(secs, key=lambda s: -abs(pct[s][cur]))[:6]
    for s in div:
        if ret[s][cur] > 1 and pct[s][cur] < -2:
            out.append(("背离", f"{s} 涨 {ret[s][cur]:.1f}% 但资金净流出 {pct[s][cur]:.1f}%", RED))
        elif ret[s][cur] < -1 and pct[s][cur] > 2:
            out.append(("背离", f"{s} 跌 {ret[s][cur]:.1f}% 但资金净流入 {pct[s][cur]:.1f}%", GREEN))
    # 大额异动
    hist = [pct[s][i] for s in secs for i in range(max(0, cur - 40), cur)]
    if hist:
        hist.sort()
        thr = abs(hist[int(len(hist) * 0.97)])
        for s in secs:
            if abs(pct[s][cur]) >= thr > 0:
                out.append(("大额异动", f"{s} 净占比 {pct[s][cur]:+.1f}%（超40日97分位）",
                            RED if pct[s][cur] > 0 else GREEN))
    # 广度收缩
    if cur >= 5:
        up_now = sum(1 for s in secs if ret[s][cur] > 0) / len(secs) * 100
        up_old = sum(1 for s in secs if ret[s][cur - 5] > 0) / len(secs) * 100
        if up_old - up_now >= 20:
            out.append(("广度收缩", f"上涨板块占比 {up_old:.0f}% → {up_now:.0f}%（5日）", RED))
    # 状态机信号（退潮 / 启动 / 新进主升）
    for s in secs:
        st, _, _ = sector_state(D, s, cur)
        if st == "退潮":
            out.append(("退潮", f"{s} 连续流出 + 广度收缩，按规则退出观察池", "#37474F"))
        elif st == "启动" and abs(pct[s][cur]) >= 3:
            out.append(("启动", f"{s} 由弱转强，需次日延续确认，首笔仅试错仓", "#EF6C00"))
    # 状态跃迁
    if cur >= 3:
        s_now, _, _ = market_state(D, cur)
        s_old, _, _ = market_state(D, cur - 3)
        if s_now != s_old:
            out.append(("状态跃迁", f"市场状态 {s_old} → {s_now}", GOLD))
    return out[:8]


# ══════════════════════════ 视图层 ══════════════════════════
_SINA_RANK_API = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/"
                  "json_v2.php/Market_Center.getHQNodeData")


def _sina_rank_side(asc=0, pages=2, num=80):
    """新浪 A 股涨跌幅榜（asc=0 涨幅榜 / asc=1 跌幅榜）"""
    import requests
    out = []
    for pg in range(1, pages + 1):
        try:
            r = requests.get(_SINA_RANK_API, params={
                "page": pg, "num": num, "sort": "changepercent", "asc": asc,
                "node": "hs_a", "symbol": "", "_s_r_a": "page"}, timeout=8,
                headers={"User-Agent": "Mozilla/5.0",
                         "Referer": "https://finance.sina.com.cn/"})
            data = r.json() or []
        except Exception:
            break
        for x in data:
            code = str(x.get("code") or "").zfill(6)
            nm = str(x.get("name") or "")
            if len(code) == 6 and nm and "ST" not in nm.upper() and "退" not in nm:
                out.append((code, nm))
    return out


def _live_strong_pool(limit=170):
    """没有本地妖股名单时：实时涨幅榜 + 跌幅榜做候选池（再从里面筛高位回落强势股）"""
    seen, picks = set(), []
    for asc in (0, 1):
        for code, nm in _sina_rank_side(asc):
            if code in seen:
                continue
            seen.add(code)
            picks.append((code, nm))
            if len(picks) >= limit:
                return picks
    return picks


def _local_picks(limit=30):
    """本地已有名单：妖股扫描快照 → 高频参与度档案/历史"""
    picks, seen = [], set()

    def _add(code, nm):
        c = str(code or "").zfill(6)
        if len(c) == 6 and c.isdigit() and c not in seen:
            seen.add(c)
            picks.append((c, str(nm or c)))

    try:
        p = os.path.expanduser("~/.stockyidong_yaogu_last_yaogu.json")
        with open(p, "r", encoding="utf-8") as f:
            js = json.load(f)
        for it in (js.get("items") or js.get("stocks") or js.get("rows") or []):
            _add(it.get("code") or it.get("代码"), it.get("name") or it.get("名称"))
    except Exception:
        pass
    try:
        try:
            from ui.hf_participation import _load_archive, _load_history
        except ImportError:
            from src.ui.hf_participation import _load_archive, _load_history
        for key in ("妖股", "主线"):
            for it in (_load_archive(key) or []):
                _add(it.get("code"), it.get("name"))
        for it in (_load_history() or []):
            _add(it.get("code"), it.get("name"))
    except Exception:
        pass
    return picks[:limit]


class FlowRaceWindow:
    def __init__(self, master, app=None, frame=None):
        self.app = app
        self.data = None
        self.cur = 0
        self.playing = False
        self.job = None
        self.speed = 1
        self.window_len = 1
        self.top_n = 15
        self._rbase = 12          # 右栏（告警 / 仓位规则等）基准字号，可点 A−/A＋ 调节
        self._rwidgets = []

        if frame is not None:                 # 嵌入模式（操盘计划 Tab）
            self.win = frame
            self._embedded = True
        else:
            self._embedded = False
            self.win = tk.Toplevel(master)
            self.win.title("🌊 板块资金轮动看板 · A股主线动态")
            self.win.geometry("1400x860+40+30")
            self.win.configure(bg=BG)
            try:
                self.win.attributes("-topmost", True)
            except Exception:
                pass
        self._build_ui()
        if not self._embedded:
            self.win.protocol("WM_DELETE_WINDOW", self._on_close)
        self.win.after(120, lambda: self._load(async_=True))

    # ---------- UI ----------
    def _build_ui(self):
        bar = tk.Frame(self.win, bg="#0D47A1", height=46)
        bar.pack(fill="x")
        tk.Label(bar, text="🌊 板块资金轮动看板", bg="#0D47A1", fg="white",
                 font=("", 14, "bold")).pack(side="left", padx=10)

        self.btn_play = tk.Button(bar, text="▶ 播放", command=self._toggle_play,
                                  bg="#FFFFFF", fg="#0D47A1", relief="flat",
                                  font=("", 10, "bold"), padx=10)
        self.btn_play.pack(side="left", padx=(6, 2))
        for txt, delta in (("◀", -1), ("▶", +1)):
            tk.Button(bar, text=txt, command=lambda d=delta: self._step(d),
                      bg="#1565C0", fg="white", relief="flat", width=3).pack(side="left", padx=1)

        self.sv_cur = tk.IntVar(value=0)
        self.scale = tk.Scale(bar, from_=0, to=1, orient="horizontal",
                              variable=self.sv_cur, command=self._on_scale,
                              showvalue=False, length=360, bg="#0D47A1",
                              highlightthickness=0, troughcolor="#64B5F6",
                              fg="white")
        self.scale.pack(side="left", padx=6)
        self.lb_date = tk.Label(bar, text="--", bg="#0D47A1", fg="#FFF59D",
                                font=("", 11, "bold"))
        self.lb_date.pack(side="left", padx=6)

        for label, sp in (("1×", 1), ("2×", 2), ("4×", 4)):
            tk.Radiobutton(bar, text=label, value=sp, command=lambda s=sp: self._set_speed(s),
                           bg="#0D47A1", fg="white", selectcolor="#1565C0",
                           activebackground="#0D47A1", activeforeground="white",
                           variable=tk.IntVar(value=1)).pack(side="left", padx=1)

        tk.Label(bar, text="窗口", bg="#0D47A1", fg="#BBDEFB").pack(side="left", padx=(10, 2))
        self.win_var = tk.IntVar(value=1)
        for label, w in (("当日", 1), ("近5日", 5), ("近10日", 10)):
            tk.Radiobutton(bar, text=label, value=w, variable=self.win_var,
                           command=lambda ww=w: self._set_win(ww),
                           bg="#0D47A1", fg="white", selectcolor="#1565C0",
                           activebackground="#0D47A1", activeforeground="white").pack(side="left", padx=1)

        tk.Button(bar, text="🔄 刷新数据", command=lambda: self._load(async_=True),
                  bg="#00897B", fg="white", relief="flat").pack(side="right", padx=6)
        tk.Button(bar, text="📂 载入自有 JSON", command=self._load_json,
                  bg="#6A1B9A", fg="white", relief="flat").pack(side="right", padx=2)

        # 主体：多 Tab（轮动总览 / 当日板块 / 高频参与 / 妖股回落 / 解读）
        self.nb_main = ttk.Notebook(self.win)
        self.nb_main.pack(fill="both", expand=True, padx=2, pady=2)

        tab_ov = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(tab_ov, text="🌊 轮动总览")

        body = tk.PanedWindow(tab_ov, orient="horizontal", sashwidth=6, bg=BG, bd=0)
        body.pack(fill="both", expand=True)

        left = tk.Frame(body, bg=BG)
        right = tk.Frame(body, bg=CARD, width=368)
        body.add(left, minsize=420, stretch="always")
        body.add(right, minsize=300, stretch="never")
        right.pack_propagate(False)

        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        matplotlib.rcParams["font.sans-serif"] = ["PingFang SC", "STHeiti",
                                                  "Heiti TC", "Arial Unicode MS"]
        matplotlib.rcParams["axes.unicode_minus"] = False

        self.fig = Figure(figsize=(9.4, 6.4), dpi=150, facecolor=BG)
        gs = self.fig.add_gridspec(2, 2, height_ratios=[1.15, 1.0],
                                   hspace=0.32, wspace=0.22,
                                   left=0.10, right=0.97, top=0.94, bottom=0.08)
        self.ax_race = self.fig.add_subplot(gs[0, 0])
        self.ax_sc = self.fig.add_subplot(gs[0, 1])
        self.ax_heat = self.fig.add_subplot(gs[1, :])
        for ax in (self.ax_race, self.ax_sc, self.ax_heat):
            ax.set_facecolor("#FFFFFF")
            for sp in ax.spines.values():
                sp.set_color("#CFD8DC")

        self.canvas = FigureCanvasTkAgg(self.fig, master=left)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("button_press_event", self._on_pick)

        # 右栏
        fbar = tk.Frame(right, bg=CARD)
        fbar.pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(fbar, text="字号", bg=CARD, fg="#546E7A",
                 font=("", 10)).pack(side="left")
        self.lb_font = tk.Label(fbar, text=str(self._rbase), bg=CARD, fg="#0D47A1",
                                font=("", 10, "bold"))
        self.lb_font.pack(side="left", padx=4)
        tk.Button(fbar, text="A−", command=lambda: self._rfont(-1), bg="#ECEFF1",
                  fg="#263238", relief="flat", font=("", 10, "bold"),
                  padx=6).pack(side="right")
        tk.Button(fbar, text="A＋", command=lambda: self._rfont(1), bg="#ECEFF1",
                  fg="#263238", relief="flat", font=("", 10, "bold"),
                  padx=6).pack(side="right", padx=2)

        top = tk.Frame(right, bg=CARD)
        top.pack(fill="x", padx=8, pady=(6, 4))
        self._reg(tk.Label(top, text="市场状态", bg=CARD, fg="#546E7A",
                           font=("", 12)), 0).pack(anchor="w")
        self.badge = self._reg(tk.Label(top, text="--", bg="#455A64", fg="white",
                                        font=("", 18, "bold"), padx=8, pady=4), 6, True)
        self.badge.pack(anchor="w", pady=2)
        self.lb_stat = self._reg(tk.Label(top, text="", bg=CARD, fg="#37474F",
                                          font=("", 12), justify="left"), 0)
        self.lb_stat.pack(anchor="w")

        nb = ttk.Notebook(right)
        nb.pack(fill="both", expand=True, padx=6, pady=6)

        f1 = tk.Frame(nb, bg=BG)
        nb.add(f1, text="⚠ 告警")
        self.tx_alert = tk.Text(f1, bg=BG, fg="#263238", font=("", 12),
                                wrap="word", relief="flat", padx=4, pady=4)
        self._reg(self.tx_alert, 0)
        self.tx_alert.pack(fill="both", expand=True)

        f2 = tk.Frame(nb, bg=BG)
        nb.add(f2, text="📏 仓位规则")
        self.tx_rule = tk.Text(f2, bg=BG, fg="#263238", font=("", 12),
                               wrap="word", relief="flat", padx=4, pady=4)
        self._reg(self.tx_rule, 0)
        self.tx_rule.pack(fill="both", expand=True)
        self.tx_rule.insert("end",
                            "状态 → 总仓位 / 单笔上限 / 集中度上限\n"
                            "（规则映射，非买卖建议）\n" + "─" * 26 + "\n")
        for st, _, pos, one, conc in STATES:
            self.tx_rule.insert("end", f"{st}   {pos}  /  {one}  /  {conc}\n")
        self.tx_rule.insert("end", "\n首笔仓位计算器（风险预算法）\n" + "─" * 26 + "\n")
        calc = tk.Frame(f2, bg=BG)
        calc.pack(fill="x", pady=2)
        self.e_acct = self._entry(calc, "账户(万)", "100")
        self.e_risk = self._entry(calc, "单笔风险%", "2")
        self.e_stop = self._entry(calc, "止损距离%", "8")
        self._reg(tk.Button(calc, text="计算", command=self._calc, bg="#0D47A1",
                            fg="white", relief="flat", font=("", 12),
                            padx=8), 0).pack(side="left", padx=4)
        self.lb_calc = self._reg(tk.Label(f2, text="", bg=BG, fg="#C62828",
                                          font=("", 13, "bold"), justify="left"), 1, True)
        self.lb_calc.pack(anchor="w", pady=4)

        f3 = tk.Frame(nb, bg=BG)
        nb.add(f3, text="🔥 热力表")
        cols = ("sector", "d1", "d5", "d10", "state")
        self.tree = ttk.Treeview(f3, columns=cols, show="headings", height=18,
                                 style="FR.Treeview")
        for c, t, w in (("sector", "板块", 110), ("d1", "当日", 60),
                        ("d5", "近5日", 60), ("d10", "近10日", 60),
                        ("state", "状态", 60)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("up", foreground=RED)
        self.tree.tag_configure("dn", foreground=GREEN)

        self._build_extra_tabs()
        self.status = tk.Label(self.win, text="加载中…", bg="#ECEFF1", fg="#455A64",
                               anchor="w", font=("", 9))
        self.status.pack(fill="x", side="bottom")
        self._apply_rfont()

    # ---------- 右栏字号调节 ----------
    def _reg(self, w, delta=0, bold=False):
        """登记右栏控件，供 A−/A＋ 统一调整字号"""
        self._rwidgets.append((w, delta, bold))
        return w

    def _rfont(self, step):
        self._rbase = max(8, min(20, self._rbase + step))
        self._apply_rfont()

    def _apply_rfont(self):
        b = self._rbase
        for w, d, bold in self._rwidgets:
            size = max(7, b + d)
            try:
                w.configure(font=("", size, "bold") if bold else ("", size))
            except Exception:
                pass
        try:
            st = ttk.Style(self.win)
            st.configure("FR.Treeview", font=("", b), rowheight=max(20, int(b * 2.0)))
            st.configure("FR.Treeview.Heading", font=("", b, "bold"))
        except Exception:
            pass
        try:
            self.lb_font.configure(text=str(b))
        except Exception:
            pass

    def _entry(self, parent, label, default):
        fr = tk.Frame(parent, bg=BG)
        fr.pack(side="left", padx=2)
        self._reg(tk.Label(fr, text=label, bg=BG, fg="#546E7A",
                           font=("", 11)), -1).pack(anchor="w")
        e = tk.Entry(fr, width=7, font=("", 12))
        self._reg(e, 0)
        e.insert(0, default)
        e.pack()
        return e

    # ---------- 其它 Tab ----------
    def _mk_tree(self, parent, cols, height=22):
        fr = tk.Frame(parent, bg=BG)
        if isinstance(parent, tk.PanedWindow):
            parent.add(fr, minsize=120, stretch="always")
        else:
            fr.pack(fill="both", expand=True, padx=8, pady=4)
        tv = ttk.Treeview(fr, columns=[c[0] for c in cols], show="headings", height=height)
        for key, title, w in cols:
            tv.heading(key, text=title)
            tv.column(key, width=w, anchor="center")
        sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("up", foreground=RED)
        tv.tag_configure("dn", foreground=GREEN)
        tv.tag_configure("hot", background="#FFF8E1")
        tv.tag_configure("dim", foreground="#78909C")
        return tv

    def _build_extra_tabs(self):
        # ① 当日板块
        t1 = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(t1, text="📋 当日板块")
        tk.Label(t1, text="当日资金强度排序（净占比% = CLV × 20，估算口径，用于板块间横向比较）｜"
                          "红=净流入 绿=净流出｜量能 = 当日成交额 ÷ 近20日均额，>1.5 算放量",
                 bg=BG, fg="#546E7A", font=("", 9), anchor="w").pack(fill="x", padx=8, pady=4)
        pw1 = tk.PanedWindow(t1, orient="vertical", sashwidth=6, bg=BG, bd=0)
        pw1.pack(fill="both", expand=True)
        self.tv_today = self._mk_tree(pw1, [
            ("rank", "排名", 46), ("sector", "板块", 110), ("ret", "涨跌%", 66),
            ("pct", "净占比%", 76), ("turn", "成交额占比%", 96),
            ("d5", "近5日净占比", 92), ("d10", "近10日", 74),
            ("vr", "量能", 62), ("tag", "解读", 170)], height=12)
        self.mp_today = MemberPanel(pw1, app=self.app, height=8)
        self.tv_today.bind("<<TreeviewSelect>>",
                           lambda e: self._on_sector_pick(self.tv_today, self.mp_today, 1))

        # ② 主力高频参与
        t2 = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(t2, text="⚡ 主力高频参与")
        tk.Label(t2, text="高频参与度 0-100 = 量能加速55% + 连续净流入25% + 当日净流强度20%｜"
                          "分档：低0-15 观望 / 中15-30 跟踪 / 高30-80 积极关注 / 超高80+ 注意风控",
                 bg=BG, fg="#546E7A", font=("", 9), anchor="w").pack(fill="x", padx=8, pady=4)
        pw2 = tk.PanedWindow(t2, orient="vertical", sashwidth=6, bg=BG, bd=0)
        pw2.pack(fill="both", expand=True)
        self.tv_hf = self._mk_tree(pw2, [
            ("rank", "排名", 46), ("sector", "板块", 110), ("score", "参与度", 70),
            ("grade", "分档", 70), ("vr", "量能倍数", 82), ("streak", "连续流入(日)", 100),
            ("pct", "当日净占比%", 100), ("d5", "近5日", 74), ("hint", "操作提示", 190)],
            height=12)
        self.mp_hf = MemberPanel(pw2, app=self.app, height=8)
        self.tv_hf.bind("<<TreeviewSelect>>",
                        lambda e: self._on_sector_pick(self.tv_hf, self.mp_hf, 1))

        # ③ 主线妖股回落
        t3 = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(t3, text="🐉 主线妖股回落")
        bar3 = tk.Frame(t3, bg=BG)
        bar3.pack(fill="x", padx=8, pady=4)
        tk.Label(bar3, text="取上次妖股扫描结果，计算「距近20日最高点回撤」与当日表现；"
                            "回撤越深、当日越弱 → 越可能是主线退潮。",
                 bg=BG, fg="#546E7A", font=("", 9), anchor="w").pack(side="left")
        tk.Button(bar3, text="🔄 重新计算", command=self._fill_yaogu_async,
                  bg="#00897B", fg="white", relief="flat").pack(side="right")
        self.tv_yg = self._mk_tree(t3, [
            ("code", "代码", 70), ("name", "名称", 100), ("ret", "当日%", 70),
            ("d5", "近5日%", 74), ("dd", "距20日高%", 90),
            ("pos", "位置", 96), ("tag", "判定", 170)])

        # ⑤ 主线状态机
        t5 = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(t5, text="🧭 主线状态机")
        top5 = tk.Frame(t5, bg="#ECEFF1")
        top5.pack(fill="x", padx=8, pady=(6, 2))
        self.lb_st_lead = tk.Label(top5, text="窗口内最强板块：--", bg="#ECEFF1",
                                   fg="#B71C1C", font=("", 11, "bold"))
        self.lb_st_lead.pack(side="left", padx=6)
        self.lb_st_main = tk.Label(top5, text="主升 -- 个", bg="#ECEFF1",
                                   fg="#C62828", font=("", 10, "bold"))
        self.lb_st_main.pack(side="left", padx=10)
        self.lb_st_in = tk.Label(top5, text="吸金 -- / --", bg="#ECEFF1",
                                 fg="#2E7D32", font=("", 10))
        self.lb_st_in.pack(side="left", padx=10)
        self.lb_st_risk = tk.Label(top5, text="RISK --", bg="#ECEFF1",
                                   fg="#455A64", font=("", 11, "bold"))
        self.lb_st_risk.pack(side="right", padx=10)

        mid5 = tk.PanedWindow(t5, orient="horizontal", sashwidth=6, bg=BG, bd=0)
        mid5.pack(fill="both", expand=True, padx=8, pady=4)
        left5 = tk.Frame(mid5, bg=BG)
        mid5.add(left5, minsize=420, stretch="always")
        pv5 = tk.PanedWindow(left5, orient="vertical", sashwidth=5, bg=BG, bd=0)
        pv5.pack(fill="both", expand=True)
        self.tv_state = self._mk_tree(pv5, [
            ("sector", "板块", 108), ("state", "状态", 66),
            ("pct", "当日净占比%", 96), ("d5", "近5日", 70),
            ("br", "广度", 62), ("streak", "连续天数", 78), ("desc", "判定说明", 190)],
            height=12)
        self.mp_state = MemberPanel(pv5, app=self.app, height=7)
        self.tv_state.bind("<<TreeviewSelect>>",
                           lambda e: self._on_sector_pick(self.tv_state, self.mp_state, 0))
        for st, col, _, _ in STATE_RULES:
            self.tv_state.tag_configure(f"st_{st}", foreground=col)

        right5 = tk.Frame(mid5, bg=BG)
        mid5.add(right5, minsize=280, stretch="never")
        tk.Label(right5, text="状态 → 仓位区间（规则演示，非投资建议）", bg=BG,
                 fg="#1A237E", font=("", 10, "bold")).pack(anchor="w")
        tx5 = tk.Text(right5, bg="#FAFAFA", fg="#263238", font=("", 9),
                      wrap="word", relief="flat", padx=8, pady=6)
        tx5.pack(fill="both", expand=True, pady=4)
        for st, col, pos, note in STATE_RULES:
            tx5.insert("end", f"● {st}：{pos}\n", f"s_{st}")
            tx5.tag_configure(f"s_{st}", foreground=col, font=("", 10, "bold"))
            tx5.insert("end", f"   {note}\n")
        tx5.insert("end", "\n" + "─" * 26 + "\n首笔仓位 = 单笔风险预算 ÷ 止损距离\n"
                                   "（在「📏 仓位规则」页可算）\n")
        tx5.configure(state="disabled")

        # ⑥ 行业实况（真实数据）
        t6 = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(t6, text="🏭 行业实况(真实)")
        bar6 = tk.Frame(t6, bg=BG)
        bar6.pack(fill="x", padx=8, pady=4)
        tk.Label(bar6, text="数据源：新浪行业板块（真实行情）｜广度 = 成分股上涨家数占比｜"
                            "双击任意行看领涨股真实主力净流入",
                 bg=BG, fg="#546E7A", font=("", 9)).pack(side="left")
        tk.Button(bar6, text="🔄 刷新", command=self._load_industry_async,
                  bg="#00897B", fg="white", relief="flat").pack(side="right")
        pw6 = tk.PanedWindow(t6, orient="vertical", sashwidth=6, bg=BG, bd=0)
        pw6.pack(fill="both", expand=True)
        self.tv_ind = self._mk_tree(pw6, [
            ("rank", "排名", 46), ("name", "行业", 112), ("pct", "涨跌%", 66),
            ("amt", "成交额(亿)", 96), ("br", "上涨占比", 88),
            ("lead", "领涨股", 110), ("lp", "领涨幅%", 80),
            ("flag", "资金状态", 150)], height=14)
        self.mp_ind = MemberPanel(pw6, app=self.app, height=8)
        self.tv_ind.bind("<<TreeviewSelect>>",
                         lambda e: self._on_sector_pick(self.tv_ind, self.mp_ind, 1))
        self.tv_ind.bind("<Double-1>", self._open_sector_window)
        self.tv_ind.bind("<Button-3>", self._on_ind_double)

        # ⑦ 解读说明
        t4 = tk.Frame(self.nb_main, bg=BG)
        self.nb_main.add(t4, text="📖 解读说明")
        tx = tk.Text(t4, bg=BG, fg="#263238", font=("", 11), wrap="word",
                     relief="flat", padx=14, pady=10)
        sb = ttk.Scrollbar(t4, orient="vertical", command=tx.yview)
        tx.configure(yscrollcommand=sb.set)
        tx.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tx.insert("end", GUIDE_TEXT)
        tx.configure(state="disabled")

    # ---------- 各 Tab 填充 ----------
    def _fill_today(self, cur):
        D, tv = self.data, self.tv_today
        tv.delete(*tv.get_children())
        amt_all = D.get("amt") or {}
        rows = sorted(D["sectors"], key=lambda s: -D["pct"][s][cur])
        for i, s in enumerate(rows[:30]):
            p, r = D["pct"][s][cur], D["ret"][s][cur]
            a = amt_all.get(s) or [0] * len(D["dates"])
            seg = a[max(0, cur - 20):cur]
            base = sum(seg) / max(1, len(seg))
            vr = a[cur] / base if base else 0
            if r > 0.5 and p < 0:
                tag = "背离：涨但资金流出"
            elif r < -0.5 and p > 0:
                tag = "背离：跌但资金流入"
            elif p > 0:
                tag = "净流入"
            else:
                tag = "净流出"
            tv.insert("", "end", values=(
                i + 1, s, f"{r:+.2f}", f"{p:+.2f}", f"{D['turnover'][s][cur]:.2f}",
                f"{_win_sum(D['pct'][s], cur, 5):+.1f}",
                f"{_win_sum(D['pct'][s], cur, 10):+.1f}", f"{vr:.2f}x", tag),
                tags=("up" if p >= 0 else "dn",))

    def _fill_hf(self, cur):
        D, tv = self.data, self.tv_hf
        tv.delete(*tv.get_children())
        amt_all = D.get("amt") or {}
        res = []
        for s in D["sectors"]:
            a = amt_all.get(s) or [0] * len(D["dates"])
            seg = a[max(0, cur - 20):cur]
            base = sum(seg) / max(1, len(seg))
            vr = a[cur] / base if base else 0
            streak = 0
            for i in range(cur, -1, -1):
                if D["pct"][s][i] > 0:
                    streak += 1
                else:
                    break
            score = (min(max((vr - 0.8) / 2.2, 0), 1) * 55
                     + min(streak, 5) / 5 * 25
                     + min(abs(D["pct"][s][cur]), 12) / 12 * 20)
            res.append((score, s, vr, streak))
        res.sort(reverse=True)
        for i, (score, s, vr, streak) in enumerate(res[:20]):
            if score >= 80:
                grade, hint, tg = "超高", "波动加大，注意风控不追高", "hot"
            elif score >= 30:
                grade, hint, tg = "高", "资金明显介入，可积极关注", "up"
            elif score >= 15:
                grade, hint, tg = "中", "开始活跃，跟踪观察", ""
            else:
                grade, hint, tg = "低", "参与少，观望为主", "dim"
            tv.insert("", "end", values=(
                i + 1, s, f"{score:.1f}", grade, f"{vr:.2f}x",
                f"{streak}", f"{D['pct'][s][cur]:+.2f}",
                f"{_win_sum(D['pct'][s], cur, 5):+.1f}", hint),
                tags=(tg,) if tg else ())

    def _fill_state(self, cur):
        D, tv = self.data, self.tv_state
        tv.delete(*tv.get_children())
        rows = []
        for s in D["sectors"]:
            st, streak, desc = sector_state(D, s, cur)
            rows.append((s, st, streak, desc))
        rows.sort(key=lambda x: (_STATE_ORDER.get(x[1], 9), -D["pct"][x[0]][cur]))
        for s, st, streak, desc in rows:
            tv.insert("", "end", values=(
                s, st, f"{D['pct'][s][cur]:+.2f}",
                f"{_win_sum(D['pct'][s], cur, 5):+.1f}",
                f"{D['breadth'][s][cur]:.0f}%", f"{streak} 日", desc),
                tags=(f"st_{st}",))
        # 顶部摘要
        win = self.window_len
        lead = max(D["sectors"], key=lambda s: _win_sum(D["pct"][s], cur, win))
        lead_v = _win_sum(D["pct"][lead], cur, win)
        n_main = sum(1 for s in D["sectors"] if sector_state(D, s, cur)[0] == "主升")
        n_in = sum(1 for s in D["sectors"] if D["pct"][s][cur] > 0)
        ratio = n_in / max(1, len(D["sectors"])) * 100
        self.lb_st_lead.configure(
            text=f"窗口内最强：{lead}  {lead_v:+.1f}%（{win} 日累计）· {D['dates'][cur]}")
        self.lb_st_main.configure(text=f"主升 {n_main} 个")
        self.lb_st_in.configure(text=f"吸金 {n_in} / {len(D['sectors'])}（{ratio:.0f}%）")
        if ratio >= 50:
            self.lb_st_risk.configure(text="RISK ON", fg="#2E7D32")
        elif ratio >= 30:
            self.lb_st_risk.configure(text="中性", fg="#F9A825")
        else:
            self.lb_st_risk.configure(text="RISK OFF", fg="#C62828")

    # ---------- 行业实况（真实数据） ----------
    def _load_industry_async(self):
        try:
            self.tv_ind.delete(*self.tv_ind.get_children())
            self.tv_ind.insert("", "end", values=("", "加载真实行业数据…", "", "", "", "", "", ""))
        except Exception:
            pass

        def _job():
            try:
                rows = fetch_sina_industries()
            except Exception as e:
                self.win.after(0, lambda: self.status.configure(text=f"❌ 行业实况失败：{e}"))
                return
            br = {}
            codes = [r["code"] for r in rows]

            def _one(c):
                return c, fetch_industry_breadth(c)
            with ThreadPoolExecutor(max_workers=8) as ex:
                for c, res in ex.map(_one, codes):
                    if res:
                        br[c] = res
            self.win.after(0, lambda: self._render_industry(rows, br))

        threading.Thread(target=_job, daemon=True).start()

    def _render_industry(self, rows, br):
        tv = self.tv_ind
        tv.delete(*tv.get_children())
        self._ind_rows = {r["code"]: r for r in rows}
        for i, r in enumerate(rows[:49]):
            b = br.get(r["code"])
            bp = (b[0] / b[1] * 100) if b else None
            if r["pct"] > 0 and bp is not None and bp >= 60:
                flag = "普涨·资金真实流入"
            elif r["pct"] > 0 and bp is not None and bp < 45:
                flag = "指数涨但多数股票跌"
            elif r["pct"] <= 0 and bp is not None and bp >= 55:
                flag = "指数跌但多数股票涨"
            elif r["pct"] <= 0:
                flag = "普跌"
            else:
                flag = "—"
            tv.insert("", "end", values=(
                i + 1, r["name"], f"{r['pct']:+.2f}", f"{r['amount'] / 1e8:.1f}",
                f"{bp:.0f}%" if bp is not None else "--",
                r["lead"], f"{r['lead_pct']:+.2f}", flag),
                tags=("up" if r["pct"] >= 0 else "dn",))
        self.status.configure(
            text=f"✅ 行业实况：{len(rows)} 个新浪行业（真实行情）"
                 f"｜广度已算 {len(br)} 个｜更新 {time.strftime('%H:%M:%S')}")

    def _on_sector_pick(self, tv, panel, idx):
        """选中板块行 → 下方加载该板块成分股（龙头强度排序）"""
        sel = tv.selection()
        if not sel:
            return
        try:
            name = str(tv.item(sel[0])["values"][idx] or "").strip()
        except Exception:
            return
        if name:
            # 350ms 防抖：避免键盘连选板块时反复取数
            job = getattr(self, "_pick_job", None)
            if job:
                try:
                    self.win.after_cancel(job)
                except Exception:
                    pass
            self._pick_job = self.win.after(350, lambda: panel.load(name))

    def _open_sector_window(self, _e=None):
        sel = self.tv_ind.selection()
        if not sel:
            return
        name = self.tv_ind.item(sel[0])["values"][1]
        rec = next((r for r in (getattr(self, "_ind_rows", {}) or {}).values()
                    if r["name"] == name), None)
        if not rec:
            return
        try:
            from ui.sector_kline import show_sector_kline
        except ImportError:
            from src.ui.sector_kline import show_sector_kline
        show_sector_kline(self.win, rec["code"], rec["name"], app=self.app)

    def _on_ind_double(self, _e=None):
        sel = self.tv_ind.selection()
        if not sel:
            return
        name = self.tv_ind.item(sel[0])["values"][1]
        rec = next((r for r in (getattr(self, "_ind_rows", {}) or {}).values()
                    if r["name"] == name), None)
        if not rec:
            return

        def _job():
            try:
                flow = fetch_stock_main_flow(rec["lead_code"])
            except Exception:
                flow = None
            self.win.after(0, lambda: self._show_ind_tip(rec, flow))

        threading.Thread(target=_job, daemon=True).start()

    def _show_ind_tip(self, rec, flow):
        self._close_tip()
        lines = [
            f"{rec['name']}（{rec['count']} 只成分股）",
            "—— 新浪行业实时数据 ——",
            f"行业涨跌     {rec['pct']:+.2f}%",
            f"成交额       {rec['amount'] / 1e8:.1f} 亿元",
            f"领涨股       {rec['lead']}  {rec['lead_pct']:+.2f}%",
            f"领涨股主力净流入  "
            + (f"{flow:+.2f} 亿元（超大单+大单）" if flow is not None else "取数失败"),
            "（双击其它行可继续查看）",
        ]
        tip = tk.Toplevel(self.win)
        tip.overrideredirect(True)
        tip.configure(bg="#1A237E")
        tk.Label(tip, text="\n".join(lines), bg="#1A237E", fg="white",
                 font=("", 10), justify="left", padx=10, pady=8).pack()
        tip.geometry(f"+{self.win.winfo_rootx() + 420}+{self.win.winfo_rooty() + 260}")
        self.tip = tip
        tip.bind("<Button-1>", lambda e: self._close_tip())
        self.win.after(12000, self._close_tip)

    def _fill_yaogu_async(self):
        tv = self.tv_yg
        tv.delete(*tv.get_children())
        tv.insert("", "end", values=("-", "计算中…", "", "", "", "", ""), tags=("dim",))
        local = _local_picks()
        local_codes = {c for c, _ in local}
        picks = list(local)
        live = False
        if len(picks) < 20:               # 本地名单太少时，补入实时强势股池
            seen = set(local_codes)
            for c, n in _live_strong_pool():
                if c in seen:
                    continue
                seen.add(c)
                picks.append((c, n))
                live = True
                if len(picks) >= 120:
                    break
        if not picks:
            tv.delete(*tv.get_children())
            tv.insert("", "end", values=("-", "候选池取数失败（网络/接口），可稍后点「重新计算」",
                                         "", "", "", "", ""), tags=("dim",))
            return
        if live:
            tv.delete(*tv.get_children())
            tv.insert("", "end", values=(
                "-", f"扫描中：本地名单 {len(local)} 只 + 实时强势股池，"
                     f"共 {len(picks)} 只候选…", "", "", "", "", ""), tags=("dim",))

        def _job():
            try:
                from quant.live_sources import fetch_kline
            except ImportError:
                from src.quant.live_sources import fetch_kline
            out = []

            def _one(pair):
                code, name = pair
                sym = ("sh" if code[0] in "65012" else "sz") + code
                try:
                    rows = fetch_kline(sym, 240, 40) or []
                except Exception:
                    rows = []
                if len(rows) < 6:
                    return None
                cl = [float(r.get("close") or 0) for r in rows]
                hi = [float(r.get("high") or r.get("close") or 0) for r in rows]
                hi20 = max(hi[-20:])
                last = cl[-1]
                dd = (last / hi20 - 1) * 100 if hi20 else 0
                d5 = (last / cl[-6] - 1) * 100 if cl[-6] else 0
                ret = (last / cl[-2] - 1) * 100 if cl[-2] else 0
                surge = 0.0
                for i in range(max(0, len(cl) - 16), len(cl) - 4):
                    if cl[i] > 0:
                        surge = max(surge, (cl[i + 4] / cl[i] - 1) * 100)
                # 实时候选池里的票：只留「前期大涨（5日累计≥15%）且已回撤≥8%」
                if code not in local_codes and not (surge >= 15 and dd <= -8):
                    return None
                return (code, name, ret, d5, dd, last / hi20 * 100 if hi20 else 0)

            with ThreadPoolExecutor(max_workers=8) as ex:
                for r in ex.map(_one, picks):
                    if r:
                        out.append(r)
            out.sort(key=lambda x: x[4])          # 回撤最深在前
            self.win.after(0, lambda: self._render_yaogu(out, len(picks), live))

        threading.Thread(target=_job, daemon=True).start()

    def _render_yaogu(self, rows, tried=0, live=False):
        tv = self.tv_yg
        tv.delete(*tv.get_children())
        if not rows:
            msg = ("实时强势股池中暂无「前期大涨后回撤≥8%」标的" if live
                   else "行情取数失败")
            tv.insert("", "end", values=("-", msg, "", "", "", "", ""), tags=("dim",))
            return
        if live:
            tv.insert("", "end", values=(
                "-", f"实时扫描：{tried} 只候选中筛出 {len(rows)} 只高位回落强势股"
                     f"（前期5日涨幅≥15% 且 回撤≥8%）", "", "", "", "", ""),
                tags=("dim",))
        for code, name, ret, d5, dd, pos in rows:
            if dd <= -15:
                tag, tg = "深度回落·退潮风险", "dn"
            elif dd <= -8:
                tag, tg = "回调中·观察承接", "dn"
            elif dd <= -3:
                tag, tg = "小幅回落·正常", ""
            else:
                tag, tg = "仍在高位·警惕补跌", "hot"
            tv.insert("", "end", values=(
                code, name, f"{ret:+.2f}", f"{d5:+.1f}", f"{dd:+.1f}",
                f"{pos:.0f}%", tag), tags=(tg,) if tg else ())

    # ---------- 数据 ----------
    def _load(self, async_=True):
        self.status.configure(text="正在拉取板块资金数据…")
        if not async_:
            try:
                self._set_data(load_ow_data())
            except Exception as e:
                self.status.configure(text=f"❌ {e}")
            return
        def _job():
            try:
                d = load_ow_data()
            except Exception as e:
                self.win.after(0, lambda: self.status.configure(text=f"❌ {e}"))
                return
            self.win.after(0, lambda: self._set_data(d))
        threading.Thread(target=_job, daemon=True).start()

    def _set_data(self, D):
        self.data = D
        self.cur = len(D["dates"]) - 1
        self.scale.configure(to=max(1, len(D["dates"]) - 1))
        self.sv_cur.set(self.cur)
        self.status.configure(
            text=f"✅ {len(D['sectors'])} 个板块 × {len(D['dates'])} 个交易日"
                 f" | 数据源：{D.get('src', '?')} | 更新 {D.get('ts', '')}")
        self._init_artists()
        self.render()
        self._fill_yaogu_async()
        self._load_industry_async()

    def _load_json(self):
        p = filedialog.askopenfilename(
            title="载入自有 OW_DATA", filetypes=[("JSON", "*.json")])
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8") as f:
                D = json.load(f)
            for k in ("dates", "sectors", "flow", "pct", "ret", "breadth", "turnover"):
                if k not in D:
                    raise KeyError(f"缺少字段 {k}")
            D.setdefault("src", "自有 JSON")
            D.setdefault("ts", time.strftime("%Y-%m-%d %H:%M"))
            self._set_data(D)
        except Exception as e:
            messagebox.showerror("载入失败", str(e)[:300])

    # ---------- 增量 artist ----------
    def _init_artists(self):
        D = self.data
        self.n_sec = len(D["sectors"])
        top = min(self.top_n, self.n_sec)

        self.ax_race.clear()
        self.ax_sc.clear()
        self.ax_heat.clear()

        self.bars = self.ax_race.barh(range(top), [0] * top, color="#90A4AE",
                                      height=0.68)
        self.bar_txt = [self.ax_race.text(0, i, "", va="center", fontsize=8)
                        for i in range(top)]
        self.ax_race.set_yticks(range(top))
        self.ax_race.invert_yaxis()
        self.ax_race.set_title("赛马图 · 窗口累计净占比排名（点击条形看明细）", fontsize=10, loc="left")
        self.ax_race.tick_params(labelsize=8)
        self.ax_race.grid(axis="x", alpha=0.25, linestyle=":")

        self.sc = self.ax_sc.scatter([], [], s=[], c=[], cmap="RdYlGn",
                                     edgecolors="#37474F", linewidths=0.4)
        # 板块名标注（8 个，随逐日重算移动）
        self.sc_ann = [self.ax_sc.text(0, 0, "", fontsize=7.5, color="#263238",
                                       bbox=dict(boxstyle="round,pad=0.18",
                                                 fc="#FFFFFF", ec="#B0BEC5",
                                                 lw=0.6, alpha=0.92))
                       for _ in range(8)]
        self.ax_sc.axhline(0, color="#90A4AE", lw=0.8)
        self.ax_sc.axvline(0, color="#90A4AE", lw=0.8)
        self.ax_sc.set_xlabel("近5日累计净占比 %", fontsize=8)
        self.ax_sc.set_ylabel("当日净占比 %", fontsize=8)
        self.ax_sc.set_title("轮动散点 · 持续吸金 / 新启动 / 衰减 / 持续失血（点击圆点看明细）",
                             fontsize=10, loc="left")
        self.ax_sc.tick_params(labelsize=8)

        self.hm = self.ax_heat.imshow([[0] * len(D["dates"])], aspect="auto",
                                      cmap="RdYlGn", vmin=-12, vmax=12)
        self._xline = self.ax_heat.axvline(len(D["dates"]) - 1, color="#0D47A1",
                                           lw=1.2, alpha=0.85)
        self.ax_heat.set_title("热力图 · 板块 × 时间 净占比 %", fontsize=10, loc="left")
        self.ax_heat.tick_params(labelsize=7)
        self.canvas.draw_idle()

    # ---------- 统一渲染 ----------
    def render(self):
        D = self.data
        if not D:
            return
        cur = max(0, min(self.cur, len(D["dates"]) - 1))
        self.cur = cur
        self.lb_date.configure(text=D["dates"][cur])
        win = self.window_len

        # ① 赛马图
        scores = {s: _win_sum(D["pct"][s], cur, win) for s in D["sectors"]}
        order = sorted(scores, key=scores.get, reverse=True)[:len(self.bars)]
        import numpy as np
        vals = [abs(scores[s]) for s in order] or [1.0]
        vmax = max(0.35, float(np.percentile(vals, 88)) * 1.35)
        for i, s in enumerate(order):
            v = scores[s]
            self.bars[i].set_width(max(-vmax, min(vmax, v)))     # 极端值截断，保留数值文本
            self.bars[i].set_color(RED if v >= 0 else GREEN)
            self.bar_txt[i].set_text(f"{s} {v:+.1f}%")
            self.bar_txt[i].set_ha("left" if v >= 0 else "right")
            self.bar_txt[i].set_x(min(vmax * 0.92, v) + (vmax * 0.02 if v >= 0 else -vmax * 0.02))
        self.ax_race.set_yticklabels([f"{i + 1}. {s}" for i, s in enumerate(order)],
                                     fontsize=8)
        self.ax_race.set_xlim(-vmax * 1.35, vmax * 1.35)

        # ② 轮动散点
        import numpy as np
        xs = [_win_sum(D["pct"][s], cur, 5) for s in D["sectors"]]
        ys = [D["pct"][s][cur] for s in D["sectors"]]
        cs = [D["ret"][s][cur] for s in D["sectors"]]
        sz = [40 + D["turnover"][s][cur] * 26 for s in D["sectors"]]
        self.sc.set_offsets(list(zip(xs, ys)))
        self.sc.set_sizes(sz)
        self.sc.set_array(np.array(cs))
        lim = max(2.0, sorted(abs(v) for v in xs + ys)[int(len(xs) * 2 * 0.9)] * 1.8)
        self.ax_sc.set_xlim(-lim * 1.35, lim * 1.35)
        self.ax_sc.set_ylim(-lim * 1.15, lim * 1.15)

        # 板块名标注：挑「离原点最远」的 8 个（最强/最弱），避免堆在中心
        idxs = sorted(range(len(D["sectors"])),
                      key=lambda i: -(abs(xs[i]) + abs(ys[i]) * 2))[:len(self.sc_ann)]
        for k, ann in enumerate(self.sc_ann):
            if k < len(idxs):
                i = idxs[k]
                nm = D["sectors"][i].replace("中证", "").replace("国证", "")
                ann.set_text(f"{nm} {D['pct'][D['sectors'][i]][cur]:+.1f}%")
                ann.set_position((xs[i], ys[i] + (lim * 0.045 if k % 2 == 0 else -lim * 0.06)))
                ann.set_ha("center")
                ann.set_clip_on(False)
                ann.set_visible(True)
            else:
                ann.set_visible(False)

        # ③ 热力图
        rank = sorted(D["sectors"], key=lambda s: -_win_sum(D["pct"][s], cur, 5))
        mat = np.array([[D["pct"][s][i] for i in range(len(D["dates"]))] for s in rank])
        self.hm.set_data(mat)
        self.hm.set_extent((-0.5, len(D["dates"]) - 0.5, len(rank) - 0.5, -0.5))
        m = float(np.percentile(np.abs(mat), 95)) if mat.size else 1.0
        m = max(0.5, m)
        self.hm.set_clim(-m, m)
        self._xline.set_xdata([cur, cur])
        self.ax_heat.set_yticks(range(len(rank)))
        self.ax_heat.set_yticklabels(rank, fontsize=6)
        step = max(1, len(D["dates"]) // 10)
        self.ax_heat.set_xticks(range(0, len(D["dates"]), step))
        self.ax_heat.set_xticklabels([D["dates"][i][5:] for i in range(0, len(D["dates"]), step)],
                                     fontsize=6, rotation=0)
        try:
            self._xline.set_xdata([cur, cur])
        except Exception:
            pass

        # ④ 徽章 / 告警 / 表
        st_name, ratio, conc = market_state(D, cur)
        color = dict((s[0], s[1]) for s in STATES).get(st_name, "#455A64")
        self.badge.configure(text=st_name, bg=color)
        self.lb_stat.configure(
            text=f"上涨板块 {ratio:.0f}% · 前5集中度 {conc:.1f}%\n"
                 f"窗口：{win} 日 · 板块数 {len(D['sectors'])}")

        al = build_alerts(D, cur)
        self.tx_alert.delete("1.0", "end")
        if not al:
            self.tx_alert.insert("end", "（无异常信号）\n")
        for kind, msg, col in al:
            self.tx_alert.insert("end", f"● {kind}\n  {msg}\n")
        for s in self.tree.get_children():
            self.tree.delete(s)
        for s in rank[:24]:
            self.tree.insert("", "end", values=(
                s, f"{D['pct'][s][cur]:+.1f}",
                f"{_win_sum(D['pct'][s], cur, 5):+.1f}",
                f"{_win_sum(D['pct'][s], cur, 10):+.1f}",
                "吸金" if D["pct"][s][cur] > 0 else "流出"),
                tags=("up" if D["pct"][s][cur] >= 0 else "dn",))

        self.canvas.draw_idle()
        try:
            self._fill_today(cur)
            self._fill_hf(cur)
            self._fill_state(cur)
        except Exception:
            pass

    # ---------- 点击浮窗 ----------
    def _on_pick(self, event):
        if not self.data or event.inaxes not in (self.ax_sc, self.ax_race):
            self._close_tip()
            return
        D, cur = self.data, self.cur
        s = None
        try:
            if event.inaxes is self.ax_race:
                scores = {k: _win_sum(D["pct"][k], cur, self.window_len) for k in D["sectors"]}
                order = sorted(scores, key=scores.get, reverse=True)[:len(self.bars)]
                i = int(round(event.ydata or 0))
                if 0 <= i < len(order):
                    s = order[i]
            else:
                xs = [_win_sum(D["pct"][k], cur, 5) for k in D["sectors"]]
                ys = [D["pct"][k][cur] for k in D["sectors"]]
                scale = max(abs(v) for v in xs + ys) or 1.0
                best, bd = None, 1e18
                for i, nm in enumerate(D["sectors"]):
                    d = ((xs[i] - event.xdata) ** 2 + (ys[i] - event.ydata) ** 2) ** 0.5
                    if d < bd:
                        best, bd = nm, d
                if bd <= max(1.2, scale * 0.12):
                    s = best
        except Exception:
            s = None
        if s:
            self._show_tip(s, event)
        else:
            self._close_tip()

    def _close_tip(self):
        t = getattr(self, "tip", None)
        if t:
            try:
                t.destroy()
            except Exception:
                pass
            self.tip = None

    def _show_tip(self, s, event):
        D, cur = self.data, self.cur
        self._close_tip()
        pct = D["pct"][s][cur]
        ret = D["ret"][s][cur]
        rank = sorted(D["sectors"], key=lambda x: -D["pct"][x][cur]).index(s) + 1
        amt = (D.get("amt") or {}).get(s) or [0] * len(D["dates"])
        seg = amt[max(0, cur - 20):cur]
        base = sum(seg) / max(1, len(seg))
        vr = amt[cur] / base if base else 0
        streak = 0
        for i in range(cur, -1, -1):
            if D["pct"][s][i] > 0:
                streak += 1
            else:
                break
        d5 = _win_sum(D["pct"][s], cur, 5)
        d10 = _win_sum(D["pct"][s], cur, 10)
        if ret > 0.5 and pct < 0:
            verdict = "⚠️ 背离：股价涨但资金在流出"
        elif ret < -0.5 and pct > 0:
            verdict = "⚠️ 背离：股价跌但资金在流入"
        elif pct > 0 and d5 > 0:
            verdict = "🔥 持续吸金"
        elif pct > 0:
            verdict = "🚀 新启动（当日转强）"
        elif d5 > 0:
            verdict = "📉 衰减（有底子但今天流出）"
        else:
            verdict = "❄️ 持续失血"
        lines = [
            f"{s}",
            f"—— 资金强度 / 全市场第 {rank} 名 ——",
            f"当日净占比   {pct:+.2f}%",
            f"涨跌幅       {ret:+.2f}%",
            f"近5日累计    {d5:+.1f}%",
            f"近10日累计   {d10:+.1f}%",
            f"量能倍数     {vr:.2f}x（vs 20日均额）",
            f"成交额占比   {D['turnover'][s][cur]:.2f}%",
            f"连续净流入   {streak} 日",
            f"日期         {D['dates'][cur]}",
            verdict,
        ]
        tip = tk.Toplevel(self.win)
        tip.overrideredirect(True)
        tip.configure(bg="#1A237E")
        tk.Label(tip, text="\n".join(lines), bg="#1A237E", fg="white",
                 font=("", 10), justify="left", padx=10, pady=8).pack()
        try:
            gx = event.guiEvent.x_root + 14
            gy = event.guiEvent.y_root + 10
        except Exception:
            gx = self.win.winfo_rootx() + 300
            gy = self.win.winfo_rooty() + 200
        tip.geometry(f"+{gx}+{gy}")
        self.tip = tip
        tip.bind("<Button-1>", lambda e: self._close_tip())
        self.win.after(9000, self._close_tip)

    # ---------- 交互 ----------
    def _on_scale(self, _=None):
        try:
            v = int(float(self.sv_cur.get()))
        except Exception:
            return
        if v != self.cur:
            self.cur = v
            self.render()

    def _step(self, d):
        self.pause()
        self.cur = max(0, min(self.cur + d, len(self.data["dates"]) - 1))
        self.sv_cur.set(self.cur)
        self.render()

    def _set_speed(self, s):
        self.speed = s
        if self.playing:
            self.pause()
            self.play()

    def _set_win(self, w):
        self.window_len = w
        self.render()

    def _toggle_play(self):
        self.pause() if self.playing else self.play()

    def play(self):
        if not self.data:
            return
        self.playing = True
        self.btn_play.configure(text="⏸ 暂停")
        self._tick()

    def pause(self):
        self.playing = False
        self.btn_play.configure(text="▶ 播放")
        if self.job:
            try:
                self.win.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _tick(self):
        if not self.playing or not self.data:
            return
        n = len(self.data["dates"])
        if self.cur >= n - 1:
            self.cur = max(0, n - 60)      # 循环播放最近 60 日
        else:
            self.cur += 1
        self.sv_cur.set(self.cur)
        self.render()
        self.job = self.win.after(max(120, 700 // max(1, self.speed)), self._tick)

    def _calc(self):
        try:
            acct = float(self.e_acct.get()) * 1e4
            risk = float(self.e_risk.get()) / 100
            stop = float(self.e_stop.get()) / 100
            amt = acct * risk / max(stop, 1e-6)
            self.lb_calc.configure(
                text=f"可承受仓位 ≈ {amt / 1e4:.1f} 万（占比 {amt / acct * 100:.0f}%）\n"
                     f"= {acct/1e4:.0f}万 × {risk*100:.1f}% ÷ {stop*100:.0f}%（公式演示）")
        except Exception:
            self.lb_calc.configure(text="请输入数字")

    def _on_close(self):
        self.pause()
        self._close_tip()
        if self._embedded:
            return
        try:
            self.win.destroy()
        except Exception:
            pass


class FlowRaceMixin:
    def _show_flow_race(self):
        try:
            if getattr(self, "_flow_win", None) and self._flow_win.win.winfo_exists():
                self._flow_win.win.lift()
                return
        except Exception:
            pass
        self._flow_win = FlowRaceWindow(self.root if hasattr(self, "root") else self,
                                        app=self)
