"""Auto-extracted KellyMixin"""
import os, sys, json
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from utils.config import *  # 路径/配置/Token
from data.snapshot import *  # get_news_stocks_* 函数

from datetime import datetime, timedelta
import time
import traceback

# ══════════ 📉 成长 / 🔄 周期 板块池（含板块特征与转折点） ══════════
_GC_SECTORS = [
    {"name": "AI算力 / 光模块",
     "feat": "需求由北美云厂商资本开支驱动，产品代际 400G→800G→1.6T 迭代快、"
             "验证周期长；进入供应链后客户切换成本高，先发者护城河真实，"
             "落后者被代际直接淘汰。研发+代工模式，轻资产、真成长。",
     "up": "云厂商上调 capex 指引 · 800G/1.6T 订单能见度 >2 个季度 · 单价环比不降",
     "down": "capex 增速二阶导转负 · 单价环比下滑（价格战）· 大客户启动自研",
     "stocks": [("中际旭创", "300308", "800G 光模块龙头"),
                ("新易盛", "300502", "海外大客户占比高"),
                ("天孚通信", "300394", "光器件/无源器件")]},
    {"name": "半导体设备",
     "feat": "国产替代 + 晶圆厂扩产双驱动，设备商是「卖铲子」，订单与晶圆厂 "
             "capex 强绑定。壁垒是专利 + 工艺 know-how，砸钱也难在 2-3 年内追平。",
     "up": "晶圆厂招标金额同比转正 · 国产化率提升 · 在手订单/营收比 >1.5",
     "down": "晶圆厂砍 capex · 成熟制程产能过剩 · 设备验证周期拉长",
     "stocks": [("北方华创", "002371", "刻蚀/薄膜沉积平台型"),
                ("中微公司", "688012", "刻蚀设备"),
                ("拓荆科技", "688072", "薄膜沉积 PECVD")]},
    {"name": "晶圆制造 / 封测",
     "feat": "重资产（一条 12 吋线数百亿），折旧压力大、产能利用率是生死线。"
             "周期属性强于成长属性——景气顶点最容易被误当成长股买入。",
     "up": "产能利用率 >90% · ASP 环比提升 · 成熟制程涨价",
     "down": "利用率跌破 80% · 折旧占营收比上升 · 行业库存周期见顶",
     "stocks": [("中芯国际", "688981", "成熟制程代工"),
                ("长电科技", "600584", "封装测试龙头")]},
    {"name": "创新药",
     "feat": "核心是研发转化率，管线价值 = 峰值销售 × 成功率折现。专利是真护城河，"
             "但集采/专利悬崖会让价格断崖；单一品种依赖度高的公司风险集中。",
     "up": "重磅品种获批 · 海外授权 BD 首付款落地 · 医保谈判放量",
     "down": "集采降价 >50% · III 期临床失败 · 专利悬崖临近",
     "stocks": [("恒瑞医药", "600276", "创新药管线最全"),
                ("贝达药业", "300558", "肺癌靶向"),
                ("复星医药", "600196", "创新+仿制+代理")]},
    {"name": "人形机器人",
     "feat": "渗透率 <5% 的试错期，赌的是「会不会成」而不是「赚多少」。"
             "核心零部件（谐波减速器、丝杠、灵巧手）壁垒在精度与量产良率，"
             "良率是概念到业绩的分水岭。",
     "up": "头部厂商量产订单落地 · 单机 BOM 成本下降 · 定点进入供应链",
     "down": "量产时点一再推迟 · 良率上不去 · 估值已透支到 2030 年",
     "stocks": [("汇川技术", "300124", "伺服/运动控制"),
                ("绿的谐波", "688017", "谐波减速器"),
                ("三花智控", "002050", "热管理/执行器")]},
    {"name": "军工 / 低空",
     "feat": "需求由国防预算与型号列装节奏决定，不是市场化供需。订单可见度高但"
             "交付确认慢、现金流差；护城河是资质门槛与型号垄断。",
     "up": "五年规划中期调整 · 新型号定型批产 · 合同负债大幅增长",
     "down": "军品降价 · 订单节奏后移 · 应收与存货周转恶化",
     "stocks": [("中航沈飞", "600760", "歼击机总装"),
                ("航发动力", "600893", "航空发动机"),
                ("中直股份", "600038", "直升机")]},
    {"name": "新能源车 / 储能",
     "feat": "电池环节已从成长滑向周期（产能过剩、价格战），储能仍在渗透率 "
             "10%–20% 的甜蜜期。要区分「电芯制造（重资产、周期）」与"
             "「系统集成/海外渠道（轻资产、成长）」。",
     "up": "储能招标量同比 >50% · 海外大单 · 单位盈利环比企稳",
     "down": "电芯价格环比再降 · 产能利用率下滑 · 行业库存 >2 个月",
     "stocks": [("宁德时代", "300750", "动力+储能电池龙头"),
                ("亿纬锂能", "300014", "储能电池弹性"),
                ("阳光电源", "300274", "逆变器/储能系统")]},
    {"name": "消费电子",
     "feat": "绑定大客户的组装/零组件，本质是精密制造：毛利率薄、议价权弱。"
             "成长来自创新周期（AI 眼镜、折叠屏、AI 手机）带来的单机价值量提升。",
     "up": "大客户新品备货超预期 · 切入高价值模组 · AI 终端放量",
     "down": "大客户砍单 · 份额被替代 · 毛利率连续两季下滑",
     "stocks": [("立讯精密", "002475", "组装+连接器"),
                ("歌尔股份", "002241", "声学/VR 代工"),
                ("蓝思科技", "300433", "玻璃盖板/结构件")]},
    {"name": "软件 / 数据要素",
     "feat": "订阅制、边际成本近零，典型轻资产真成长；但国内付费意愿弱，"
             "政策驱动强于需求驱动，容易出现「有订单没利润」。",
     "up": "付费用户数/ARPU 双升 · 信创订单落地 · 续费率提升",
     "down": "续费率下滑 · 政企预算削减 · 应收账款账期拉长",
     "stocks": [("金山办公", "688111", "WPS 订阅"),
                ("用友网络", "600588", "企业软件/云")]},
    {"name": "低空经济",
     "feat": "渗透率接近 0 的纯主题期，短期靠政策与订单预期，没有利润支撑；"
             "只适合小仓位博弈，不能按成长股给永续估值。",
     "up": "eVTOL 适航证获批 · 地方空域开放 · 采购订单落地",
     "down": "适航延期 · 安全事故 · 主题资金退潮",
     "stocks": [("万丰奥威", "002085", "通航飞机"),
                ("中信海直", "000099", "直升机运营")]},
]

_CY_SECTORS = [
    {"name": "煤炭",
     "feat": "供给受资源禀赋与安监约束，新增产能有限；需求看火电与化工。"
             "高股息、现金流强，是典型的防御型周期。",
     "up": "港口/电厂库存 <15 天 · 动力煤价企稳回升 · 安监收紧限产",
     "down": "库存 >25 天 · 进口煤冲击 · 新能源替代加速",
     "stocks": [("中国神华", "601088", "煤电一体化/高股息"),
                ("陕西煤业", "601225", "低成本动力煤"),
                ("兖矿能源", "600188", "动力煤+煤化工")]},
    {"name": "钢铁",
     "feat": "产能置换政策封顶总产能，盈利看「吨钢毛利」。地产需求下滑后靠"
             "制造业与出口接棒。重资产、折旧高，下行时利润弹性向下极大。",
     "up": "吨钢毛利转正扩大 · 粗钢平控落地 · 地产竣工回暖",
     "down": "吨钢毛利转负 · 库存累积 · 出口反倾销",
     "stocks": [("宝钢股份", "600019", "板材龙头"),
                ("华菱钢铁", "000932", "宽厚板/钢管")]},
    {"name": "有色 / 铜金",
     "feat": "价格由全球宏观（美元、实际利率）+ 供给扰动决定。矿山资本开支周期 "
             "5–8 年，供给刚性最强。真护城河是资源禀赋（品位、储量），不是设备。",
     "up": "美联储降息/美元走弱 · 铜库存 <10 万吨 · 矿山罢工或减产",
     "down": "全球衰退预期 · 库存快速累积 · 实际利率上行",
     "stocks": [("紫金矿业", "601899", "铜金双主业"),
                ("洛阳钼业", "603993", "铜钴"),
                ("山东黄金", "600547", "纯金弹性")]},
    {"name": "化工",
     "feat": "龙头靠成本曲线左侧立足，一体化程度决定穿越周期能力；"
             "新增产能集中投产的那一刻就是价格战开始。",
     "up": "产品价差扩大 · 装置检修减产 · 出口订单回升",
     "down": "新产能集中投产 · 价差收窄至现金成本 · 库存高企",
     "stocks": [("万华化学", "600309", "MDI 全球龙头"),
                ("华鲁恒升", "600426", "煤化工成本优势")]},
    {"name": "航运 / 集运",
     "feat": "运价由供需缺口决定，地缘事件（红海绕行）能短期扭曲供给；"
             "造船周期约 3 年，运力交付天然滞后，形成运价的强周期。",
     "up": "SCFI/BDI 连续 3 周上涨 · 绕行拉长运距 · 旺季提价落地",
     "down": "新船集中交付 · 运价跌破现金成本 · 需求淡季",
     "stocks": [("中远海控", "601919", "集运/高分红"),
                ("招商轮船", "601872", "油运+干散")]},
    {"name": "石油石化",
     "feat": "油价由 OPEC+ 减产与页岩油供给弹性决定；上游看油价、炼化看价差。"
             "高股息属性使其在利率下行期有配置价值。",
     "up": "OPEC+ 延长减产 · 地缘冲突升级 · 炼油价差扩大",
     "down": "需求走弱 · OPEC+ 增产 · 新能源替代加速",
     "stocks": [("中国石油", "601857", "上游油气"),
                ("中国石化", "600028", "炼化+销售")]},
    {"name": "养殖（猪周期）",
     "feat": "核心是能繁母猪存栏，领先猪价约 10 个月；完全成本决定谁能活到最后。"
             "猪价跌破现金成本时是全行业亏损、也是产能去化的起点。",
     "up": "能繁母猪存栏去化 >5% · 猪价站上成本线 · 饲料成本下降",
     "down": "存栏回升 · 二次育肥集中出栏 · 猪价跌破现金成本",
     "stocks": [("牧原股份", "002714", "成本最低的养猪龙头"),
                ("温氏股份", "300498", "公司+农户模式")]},
    {"name": "水泥 / 建材",
     "feat": "需求与地产/基建强绑定，运输半径限制形成区域垄断；"
             "错峰生产是价格维稳工具，一旦执行松动就是价格战。",
     "up": "错峰生产执行到位 · 基建实物工作量落地 · 水泥价格连涨",
     "down": "地产新开工继续下滑 · 库存高位 · 区域价格战",
     "stocks": [("海螺水泥", "600585", "成本+区位优势"),
                ("中国巨石", "600176", "玻纤（更偏成长）")]},
    {"name": "工程机械",
     "feat": "销量周期 8–10 年（更新替换 + 地产基建），挖机开工小时数是先行指标；"
             "出海是当前主要增量，海外收入占比决定估值中枢。",
     "up": "挖机销量同比转正 · 开工小时数回升 · 海外收入占比提升",
     "down": "国内销量连续负增长 · 应收逾期率上升 · 价格战",
     "stocks": [("三一重工", "600031", "挖机/起重机"),
                ("徐工机械", "000425", "起重机/矿机")]},
    {"name": "面板",
     "feat": "供给端寡头格局（大陆占全球约 70%），按需生产可平滑周期；"
             "价格由稼动率决定，是「可控周期」的代表。",
     "up": "面板价格连涨 · 稼动率下调 · 大尺寸化提速",
     "down": "价格转跌 · 新线投产 · 需求淡季",
     "stocks": [("京东方A", "000725", "LCD/OLED 龙头"),
                ("TCL科技", "000100", "大尺寸面板")]},
    {"name": "锂 · 成长滑向周期",
     "feat": "教科书案例：2021–2022 渗透率从 5% 冲到 25%，吨价近 60 万、"
             "单季利润几十亿；2023 后供给大释放，价格跌到 6–8 万，全行业亏损。"
             "重资产扩产 + 资源端高溢价收购，下行时折旧与财务费用双杀——"
             "这正是「用成长股逻辑长拿周期股」最惨的一课。",
     "up": "锂价企稳 >8 万 · 高成本产能出清 · 盐湖新增放缓",
     "down": "澳矿/盐湖复产 · 正极厂去库 · 钠电替代加速",
     "stocks": [("赣锋锂业", "002460", "锂盐+资源"),
                ("天齐锂业", "002466", "锂精矿自给")]},
    {"name": "光伏 · 成长滑向周期",
     "feat": "同样死于「普及率见顶 + 重资产扩产」：全球装机增速从 60% 降到 10% 以下，"
             "硅料从 30 万/吨跌到 4 万，全产业链亏损。技术代际（TOPCon→BC→钙钛矿）"
             "让旧产能加速贬值，护城河被技术迭代直接抹平。",
     "up": "行业自律限产 · 硅料价格止跌 · 落后产能退出",
     "down": "新增装机增速 <10% · 组件价格再创新低 · 技术代际切换",
     "stocks": [("通威股份", "600438", "硅料+电池片"),
                ("隆基绿能", "601012", "一体化组件")]},
]


def _gc_quote(codes):
    """腾讯批量行情：{code: {name,price,pct,amount(亿),turn}}"""
    import requests
    if not codes:
        return {}
    q = ",".join(("sh" if c.startswith(("6", "9")) else "sz") + c
                 for c in codes)
    out = {}
    try:
        r = requests.get("https://qt.gtimg.cn/q=" + q, timeout=8,
                         headers={"User-Agent": "Mozilla/5.0",
                                  "Referer": "https://gu.qq.com/"})
        text = r.content.decode("gbk", "ignore")
        for line in text.strip().split(";"):
            if "=" not in line:
                continue
            body = line.split("=", 1)[1].strip().strip('"')
            p = body.split("~")
            if len(p) < 40:
                continue

            def f(i):
                try:
                    return float(p[i])
                except Exception:
                    return 0.0

            out[p[2]] = {"name": p[1], "price": f(3), "pct": f(32),
                         "amount": f(37) / 1e4, "turn": f(38),
                         "vr": f(49)}
    except Exception as e:
        print(f"[成长周期] 行情失败: {e}", flush=True)
    return out


# ══════════ 📡 合力检测：用存档盘面 + 主线 + 妖股数据实时判定 ══════════
_PROJ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))


def _latest_snap():
    """最新操盘计划存档（data/caopan/YYYY-MM-DD.json）。"""
    import glob
    d = os.path.join(_PROJ, "data", "caopan")
    if not os.path.isdir(d):
        return None, ""
    fs = [f for f in glob.glob(os.path.join(d, "20??-??-??.json"))
          if "cockpit" not in os.path.basename(f)]
    if not fs:
        return None, ""
    f = max(fs)
    try:
        with open(f, "r", encoding="utf-8") as fp:
            return json.load(fp), os.path.basename(f)[:-5]
    except Exception:
        return None, ""


def _last_yg(mode="yaogu"):
    p = os.path.expanduser(f"~/.stockyidong_yaogu_last_{mode}.json")
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _heli_state(sc):
    if sc >= 70:
        return "合力（扩散中）", "#2E7D32"
    if sc >= 55:
        return "合力偏弱（观察）", "#7CB342"
    if sc >= 42:
        return "分歧", "#F9A825"
    return "退潮", "#C62828"


def _heli_judge():
    """结合存档盘面 / 板块 / 妖股三源，给出合力—退潮判定。"""
    snap, date = _latest_snap()
    b = ((snap or {}).get("sent") or {}).get("breadth") or {}
    kl = (snap or {}).get("kline") or []
    secs = (snap or {}).get("sectors") or []

    # ── 大盘 ──
    up_, dn_ = b.get("up", 0) or 0, b.get("down", 0) or 0
    flat = b.get("flat", 0) or 0
    lu, ld = b.get("limit_up", 0) or 0, b.get("limit_dn", 0) or 0
    tot = max(1, up_ + dn_ + flat)
    br = up_ / tot * 100
    closes = [r.get("close", 0) for r in kl if r.get("close")]
    vols = [r.get("volume", 0) for r in kl[-20:] if r.get("volume")]
    ma20 = (sum(closes[-20:]) / len(closes[-20:])) if closes else 0
    avgv = (sum(vols) / len(vols)) if vols else 0
    volx_raw = (vols[-1] / avgv) if (vols and avgv) else 0
    # 盘中快照只有半天成交，按已交易分钟折算，否则会误判「缩量」
    prog = 1.0
    ct = str((snap or {}).get("calc_time") or "")
    try:
        if ct[:10] == date and len(ct) >= 16:
            hh, mi = int(ct[11:13]), int(ct[14:16])
            mins = (hh * 60 + mi) - (9 * 60 + 30)
            if hh >= 13:
                mins = 120 + ((hh * 60 + mi) - 13 * 60)
            prog = max(0.15, min(1.0, mins / 240.0))
    except Exception:
        prog = 1.0
    volx = (volx_raw / prog) if (volx_raw and prog < 0.95) else volx_raw
    above = bool(closes and ma20 and closes[-1] >= ma20)
    m_sc = 50 + (br - 50) * 0.6 + min(15, (lu - ld) * 1.2)
    m_sc += 8 if volx >= 1.05 else (-8 if volx and volx < 0.85 else 0)
    m_sc += 8 if above else -8
    m_sc = max(0, min(100, round(m_sc, 1)))
    _vx = (f"量能 {volx:.2f}× 20 日均量"
           + (f"（盘中折算，原始 {volx_raw:.2f}×，已过 {prog * 100:.0f}% 交易时长）"
              if prog < 0.95 else "")) if volx else "量能数据缺失"
    m_items = [
        f"上涨 {up_} / 下跌 {dn_}（平 {flat}）→ 广度 {br:.0f}%",
        f"涨停 {lu} / 跌停 {ld} → 净 {lu - ld:+d}",
        _vx,
        (f"收盘 {'站上' if above else '跌破'} MA20（{ma20:.0f}）"
         if ma20 else "均线数据缺失"),
    ]

    # ── 板块 ──
    turns = sorted([s.get("turn", 0) or 0 for s in secs])
    med = turns[len(turns) // 2] if turns else 0
    srows = []
    for s in secs:
        pct = s.get("pct", 0) or 0
        su, sd = s.get("up", 0) or 0, s.get("dn", 0) or 0
        st_tot = su + sd
        sbr = (su / st_tot * 100) if st_tot else 50.0
        tt = s.get("turn", 0) or 0
        lead = s.get("lead_pct", 0) or 0
        sc = 50 + pct * 6 + (sbr - 50) * 0.5
        sc += 6 if (med and tt >= med * 1.3) else (-6 if (med and tt < med * 0.6) else 0)
        sc += max(-8, min(8, lead * 2))
        sc = max(0, min(100, round(sc, 1)))
        stt, col = _heli_state(sc)
        srows.append({"name": s.get("name", ""), "pct": pct, "turn": tt,
                      "up": su, "dn": sd, "lead": s.get("lead", ""),
                      "lead_pct": lead, "score": sc,
                      "state": stt, "color": col})
    srows.sort(key=lambda x: -x["score"])
    s_avg = (sum(r["score"] for r in srows) / len(srows)) if srows else 50

    # ── 妖股 ──
    yg = _last_yg("yaogu")
    disc = yg.get("disc") or []
    rows_ = yg.get("rows") or []
    mood = str(yg.get("disc_mood") or "")
    pcts = [d.get("pct", 0) or 0 for d in disc]
    avgp = (sum(pcts) / len(pcts)) if pcts else 0
    boards = [r.get("boards", 0) or 0 for r in rows_]
    maxb = max(boards) if boards else 0
    n2 = sum(1 for x in boards if x >= 2)
    okn = sum(1 for d in disc if d.get("ok"))
    y_sc = 50 + avgp * 2 + (okn - 3) * 3 + min(10, maxb * 3)
    if "退潮" in mood:
        y_sc -= 25
    elif "分歧" in mood:
        y_sc -= 12
    y_sc = max(0, min(100, round(y_sc, 1)))
    y_items = [
        f"妖股池 {okn} 只 · 平均涨幅 {avgp:+.1f}%",
        f"连板梯队：最高 {maxb} 板 · 2 板以上 {n2} 只",
        f"分歧度：{mood or '—'}",
        f"资讯库提及合计 {sum((r.get('mentions', 0) or 0) for r in rows_)} 次",
    ]

    return {"date": date, "has_snap": bool(snap),
            "market": {"score": m_sc, "items": m_items},
            "sectors": srows, "sector_avg": round(s_avg, 1),
            "yaogu": {"score": y_sc, "items": y_items, "mood": mood,
                      "max_boards": maxb, "rows": rows_, "disc": disc},
            "ts": (snap or {}).get("calc_time", ""),
            "yg_ts": yg.get("ts", "")}


# ══════════ 板块成分 / 个股合力分 / 妖股合力分 ══════════
_SEC_LABEL = {"ts": 0.0, "map": {}}


def _sector_label_map():
    """新浪行业：板块名 → label（缓存 30 分钟）。"""
    import time as _t
    if _SEC_LABEL["map"] and _t.time() - _SEC_LABEL["ts"] < 1800:
        return _SEC_LABEL["map"]
    try:
        import akshare as ak
        df = ak.stock_sector_spot(indicator="新浪行业")
        m = {str(r["板块"]): str(r["label"]) for _, r in df.iterrows()}
        if m:
            _SEC_LABEL.update(ts=_t.time(), map=m)
        return m
    except Exception as e:
        print(f"[主线合力] 板块映射失败: {e}", flush=True)
        return {}


def _stock_heli(pct, turn, vr, amount):
    """板块内个股合力分：涨幅为主，换手/量比/成交额做扩散确认。"""
    sc = 50 + min(40.0, pct * 3.5)
    if 3 <= turn <= 20:
        sc += 10
    elif turn > 25:
        sc += 3
    elif turn < 1:
        sc -= 5
    if vr >= 1.5:
        sc += 8
    elif vr and vr < 0.8:
        sc -= 5
    if amount >= 10:
        sc += 5
    elif amount and amount < 1:
        sc -= 3
    return round(max(0, min(100, sc)), 1)


def _yaogu_heli(d):
    """妖股合力分：涨幅 + 连板高度 + 5 日涨停 + 资讯提及 − 高位/空头惩罚。"""
    pct = d.get("pct", 0) or 0
    boards = d.get("boards", 0) or 0
    lim5 = d.get("limit5", 0) or 0
    ment = d.get("mentions", 0) or 0
    pos = d.get("pos60")
    sc = 50 + min(30.0, pct * 2.2) + min(18, boards * 5) + min(10, lim5 * 2)
    sc += min(10, ment * 2)
    if pos is not None:
        if pos > 75:
            sc -= 12
        elif pos > 60:
            sc -= 6
    tr = str(d.get("trend") or "")
    if "空" in tr or "下" in tr:
        sc -= 8
    elif "多" in tr:
        sc += 6
    return round(max(0, min(100, sc)), 1)


def _sector_stocks(name, limit=26):
    """某板块成分股 + 行情 + 个股合力分（新浪板块成分接口）。"""
    label = _sector_label_map().get(name)
    if not label:
        return []
    try:
        import akshare as ak
        df = ak.stock_sector_detail(sector=label)
    except Exception as e:
        print(f"[主线合力] {name} 成分股失败: {e}", flush=True)
        return []
    out = []
    for _, r in df.iterrows():
        def g(k, dv=0.0):
            try:
                v = r.get(k)
                return float(v) if v == v else dv
            except Exception:
                return dv
        code = str(r.get("code", "") or "").zfill(6)
        nm = str(r.get("name", "") or "")
        if not code or not nm:
            continue
        it = {"code": code, "name": nm, "pct": g("changepercent"),
              "turn": g("turnoverratio"), "vr": g("volume_ratio"),
              "amount": g("amount") / 1e8, "price": g("trade")}
        it["score"] = _stock_heli(it["pct"], it["turn"], it["vr"],
                                  it["amount"])
        out.append(it)
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


_HELI_HELP = """【📡 合力分计算逻辑】

一、大盘合力分（0~100，≥70 合力 / 55~70 偏弱 / 42~55 分歧 / <42 退潮）
  基础 50 分，四项加减：
  ① 上涨广度 = 上涨家数 ÷（上涨+下跌+平盘）
     +（广度 − 50%）× 0.6        广度 75% → +15
  ② 涨停净差 = 涨停 − 跌停
     +（净差 × 1.2），上限 +15    净差 +49 → +15（触顶）
  ③ 量能 = 当日成交 ÷ 20 日均量
     ≥1.05× → +8；<0.85× → −8；中间不变
     盘中快照按已交易分钟折算（11:14 ≈ 43%），否则会误判缩量
  ④ 收盘 vs MA20
     站上 → +8；跌破 → −8

二、板块合力分（左侧板块列，0~100）
  基础 50 分：
  ① 板块涨幅 × 6                 +2.2% → +13.2
  ② 上涨占比 = 上涨 ÷（上涨+下跌）
     +（占比 − 50%）× 0.5
  ③ 成交额 vs 全板块中位数
     ≥1.3 倍 → +6；<0.6 倍 → −6
  ④ 龙头涨幅 × 2（上限 ±8）      龙头 +11% → +8（触顶）
  ≥65 判为「合力」，45~65「分歧」，<45「退潮」
  注：新浪行业数据无涨跌家数时，占比按 50% 中性处理

三、板块内个股合力分（右侧个股列，0~100）
  基础 50 分：
  ① 涨幅 × 3.5（上限 +40）       +5% → +17.5；≥+11.5% → +40（触顶）
  ② 换手率：3%~20% → +10（健康换手）
             >25% → +3（过热）   <1% → −5（无人接）
  ③ 量比：≥1.5 → +8（放量扩散）
          <0.8 → −5（缩量）
  ④ 成交额：≥10 亿 → +5
            <1 亿 → −3（流动性差）

四、妖股合力分（妖股列，0~100）
  基础 50 分：
  ① 当日涨幅 × 2.2（上限 +30）    +10% → +22；≥+13.6% → +30（触顶）
  ② 连板高度 × 5（上限 +18）     4 板 → +18（触顶）
  ③ 5 日涨停次数 × 2（上限 +10）
  ④ 资讯提及次数 × 2（上限 +10）  说明市场共识在扩散
  ⑤ 位置惩罚：60 日位置 >75% → −12；>60% → −6（高位易炸）
  ⑥ 趋势：多头 → +6；空头/下行 → −8
  顶部横幅的「妖股池分」是整体口径，另算：
    50 + 平均涨幅×2 +（入场只数−3）×3 + min(10, 最高板×3)
    情绪「退潮」−25；「分歧」−12

五、怎么用
  · 三条（大盘 / 板块 / 个股）同时 ≥65 = 合力最强，可正常参与
  · 大盘高但板块低 = 少数权重撑指数，广度已坏（脆弱阶段）
  · 板块高但个股分普遍低 = 只有龙头在拉，跟风不跟，是单点行为
  · 妖股分高但位置 >75% = 情绪高潮，随时可能炸板
  · 所有分数是「当下可感知」的观察，不是预测工具

数据源：操盘存档（大盘/板块）+ 新浪板块成分（个股）+ 妖股库存（妖股）
"""


class KellyMixin:
    """KellyMixin"""

    def show_kelly_calculator(self):
        """打开凯利公式计算器"""
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            win = self._safe_toplevel(self.root)
            win.title("凯利公式计算器")
            win.geometry("900x650")
            win.resizable(True, True)
            # 图表字体已在文件开头全局设置,这里不需要重复设置
            main_frame = ttk.Frame(win, padding=20)
            main_frame.pack(fill=tk.BOTH, expand=True)
            # 变量
            odds_var = tk.StringVar(value="1.0")
            prob_var = tk.StringVar(value="0.5")
            kelly_result_var = tk.StringVar(value="0.00%")
            suggestion_var = tk.StringVar(value="-")
            risk_var = tk.StringVar(value="-")
            stock_var = tk.StringVar()
            time_var = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d %H:%M"))
            kelly_state = {'kelly': None, 'odds': None, 'prob': None}
            # 输入区域
            input_frame = ttk.LabelFrame(main_frame, text="输入参数", padding=15)
            input_frame.pack(fill=tk.X, pady=(0, 15))
            ttk.Label(input_frame, text="盈亏比 (b):", width=15).grid(row=0, column=0, padx=10, pady=10, sticky=tk.W)
            ttk.Entry(input_frame, textvariable=odds_var, width=20).grid(row=0, column=1, padx=10, pady=10)
            ttk.Label(input_frame, text="(例如盈利2元亏损1元则输入2.0)").grid(row=0, column=2, padx=10, pady=10, sticky=tk.W)
            ttk.Label(input_frame, text="胜率 (p):", width=15).grid(row=1, column=0, padx=10, pady=10, sticky=tk.W)
            ttk.Entry(input_frame, textvariable=prob_var, width=20).grid(row=1, column=1, padx=10, pady=10)
            ttk.Label(input_frame, text="(例如50%胜率输入0.5)").grid(row=1, column=2, padx=10, pady=10, sticky=tk.W)
            # 标的信息
            meta_frame = ttk.LabelFrame(main_frame, text="标的信息与说明", padding=15)
            meta_frame.pack(fill=tk.X, pady=(0, 15))
            ttk.Label(meta_frame, text="股票名称:", width=15).grid(row=0, column=0, padx=10, pady=6, sticky=tk.W)
            ttk.Entry(meta_frame, textvariable=stock_var, width=25).grid(row=0, column=1, padx=10, pady=6, sticky=tk.W)
            ttk.Label(meta_frame, text="分析时间:", width=15).grid(row=0, column=2, padx=10, pady=6, sticky=tk.W)
            time_entry = ttk.Entry(meta_frame, textvariable=time_var, width=20)
            time_entry.grid(row=0, column=3, padx=10, pady=6, sticky=tk.W)
            def reset_time_to_now():
                time_var.set(datetime.now().strftime("%Y-%m-%d %H:%M"))
            ttk.Button(meta_frame, text="设为当前时间", command=reset_time_to_now).grid(row=0, column=4, padx=10, pady=6)
            ttk.Label(meta_frame, text="补充说明:").grid(row=1, column=0, padx=10, pady=(8, 4), sticky=tk.NW)
            notes_text = scrolledtext.ScrolledText(meta_frame, height=4, wrap=tk.WORD, font=("TkDefaultFont", 12))
            notes_text.grid(row=1, column=1, columnspan=4, padx=10, pady=(4, 4), sticky=tk.EW)
            meta_frame.columnconfigure(1, weight=1)
            meta_frame.columnconfigure(3, weight=1)
            # 结果区域
            result_frame = ttk.LabelFrame(main_frame, text="计算结果", padding=15)
            result_frame.pack(fill=tk.X, pady=(0, 15))
            ttk.Label(result_frame, text="凯利百分比 (K):", font=("SimHei", 12)).grid(row=0, column=0, padx=20, pady=10, sticky=tk.W)
            ttk.Label(result_frame, textvariable=kelly_result_var, font=("SimHei", 16, "bold"), foreground="#0066cc").grid(row=0, column=1, padx=20, pady=10, sticky=tk.W)
            ttk.Label(result_frame, text="建议仓位:", font=("SimHei", 12)).grid(row=1, column=0, padx=20, pady=10, sticky=tk.W)
            ttk.Label(result_frame, textvariable=suggestion_var, font=("SimHei", 12)).grid(row=1, column=1, padx=20, pady=10, sticky=tk.W)
            ttk.Label(result_frame, text="风险评估:", font=("SimHei", 12)).grid(row=2, column=0, padx=20, pady=10, sticky=tk.W)
            ttk.Label(result_frame, textvariable=risk_var, font=("SimHei", 12)).grid(row=2, column=1, padx=20, pady=10, sticky=tk.W)
            save_btn = ttk.Button(result_frame, text="保存到数据库", command=lambda: save_kelly_record_action())
            save_btn.grid(row=0, column=2, rowspan=3, padx=20, pady=10)
            # 图表
            chart_frame = ttk.LabelFrame(main_frame, text="凯利比例分析图表", padding=15)
            chart_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7, 3), dpi=100)
            fig.tight_layout(pad=3.0)
            canvas = FigureCanvasTkAgg(fig, master=chart_frame)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            def update_suggestion(kelly_value):
                if kelly_value <= 0:
                    suggestion_var.set("不建议投注 (期望值为负)")
                elif kelly_value <= 0.05:
                    suggestion_var.set(f"保守投注: {kelly_value/2*100:.1f}% 仓位")
                elif kelly_value <= 0.10:
                    suggestion_var.set(f"标准投注: {kelly_value*100:.1f}% 仓位")
                else:
                    suggestion_var.set(f"建议使用部分凯利: {(kelly_value/2)*100:.1f}% (半凯利) 或 {(kelly_value/4)*100:.1f}% (1/4凯利)")
            def update_risk(kelly_value):
                if kelly_value <= 0:
                    risk_var.set("风险: 负期望值,避免投注")
                elif kelly_value <= 0.05:
                    risk_var.set("风险: 低风险,适合保守投资者")
                elif kelly_value <= 0.10:
                    risk_var.set("风险: 中等风险,适合平衡型投资者")
                elif kelly_value <= 0.20:
                    risk_var.set("风险: 中高风险,适合进取型投资者")
                else:
                    risk_var.set("风险: 高风险,建议降低投注比例")
            def update_chart(odds_value, prob_value):
                ax1.clear()
                ax2.clear()
                win_probs = np.linspace(0.01, 0.99, 100)
                kelly_values = win_probs - (1 - win_probs) / odds_value
                ax1.plot(win_probs * 100, kelly_values * 100, 'b-', linewidth=2)
                ax1.axhline(y=0, color='r', linestyle='--', alpha=0.7)
                ax1.axvline(x=prob_value * 100, color='g', linestyle='--', alpha=0.7)
                current_kelly = prob_value - (1 - prob_value) / odds_value
                ax1.plot(prob_value * 100, current_kelly * 100, 'ro', markersize=8)
                ax1.set_title('凯利比例与胜率的关系')
                ax1.set_xlabel('胜率 (%)')
                ax1.set_ylabel('凯利比例 (%)')
                ax1.grid(True, linestyle='--', alpha=0.7)
                ax1.set_xlim(0, 100)
                bet_sizes = np.linspace(0, min(max(current_kelly * 2, 0.5), 1.0), 100)
                growth_rates = []
                for size in bet_sizes:
                    if size <= 0:
                        growth_rates.append(0)
                    else:
                        if size < 1:
                            growth = prob_value * np.log(1 + size * odds_value) + (1 - prob_value) * np.log(1 - size)
                        else:
                            growth = -np.inf
                        growth_rates.append(growth)
                ax2.plot(bet_sizes * 100, growth_rates, 'g-', linewidth=2)
                if current_kelly > 0:
                    max_growth = prob_value * np.log(1 + current_kelly * odds_value) + (1 - prob_value) * np.log(1 - current_kelly)
                    ax2.plot(current_kelly * 100, max_growth, 'ro', markersize=8)
                    half_kelly = current_kelly / 2
                    half_growth = prob_value * np.log(1 + half_kelly * odds_value) + (1 - prob_value) * np.log(1 - half_kelly)
                    ax2.plot(half_kelly * 100, half_growth, 'mo', markersize=6, label='半凯利')
                    quarter_kelly = current_kelly / 4
                    quarter_growth = prob_value * np.log(1 + quarter_kelly * odds_value) + (1 - prob_value) * np.log(1 - quarter_kelly)
                    ax2.plot(quarter_kelly * 100, quarter_growth, 'co', markersize=6, label='1/4凯利')
                ax2.set_title('仓位与长期增长率关系')
                ax2.set_xlabel('投注比例 (%)')
                ax2.set_ylabel('长期增长率')
                ax2.grid(True, linestyle='--', alpha=0.7)
                if current_kelly > 0:
                    ax2.legend()
                fig.tight_layout(pad=3.0)
                canvas.draw()
            def save_kelly_record_action():
                stock_name = stock_var.get().strip()
                if not stock_name:
                    messagebox.showwarning("警告", "请先输入股票名称")
                    return
                if kelly_state['kelly'] is None:
                    messagebox.showwarning("警告", "请先计算凯利比例")
                    return
                calc_time = time_var.get().strip() or datetime.now().strftime("%Y-%m-%d %H:%M")
                notes = notes_text.get("1.0", tk.END).strip()
                success = save_kelly_record_to_db(
                    stock_name=stock_name,
                    calc_time=calc_time,
                    odds=kelly_state['odds'],
                    win_prob=kelly_state['prob'],
                    kelly_ratio=kelly_state['kelly'],
                    suggestion=suggestion_var.get(),
                    notes=notes
                )
                if success:
                    messagebox.showinfo("成功", "凯利计算结果已保存到数据库")
                else:
                    messagebox.showerror("错误", "保存失败,请检查日志")
            def calculate_kelly():
                try:
                    odds_value = float(odds_var.get())
                    prob_value = float(prob_var.get())
                    if odds_value <= 0:
                        messagebox.showerror("输入错误", "盈亏比必须大于0")
                        return
                    if prob_value <= 0 or prob_value >= 1:
                        messagebox.showerror("输入错误", "胜率必须在0到1之间")
                        return
                    kelly_value = prob_value - (1 - prob_value) / odds_value
                    kelly_result_var.set(f"{kelly_value * 100:.2f}%")
                    update_suggestion(kelly_value)
                    update_risk(kelly_value)
                    update_chart(odds_value, prob_value)
                    kelly_state['kelly'] = kelly_value
                    kelly_state['odds'] = odds_value
                    kelly_state['prob'] = prob_value
                except ValueError:
                    messagebox.showerror("输入错误", "请输入有效的数字")
            def reset_fields():
                odds_var.set("1.0")
                prob_var.set("0.5")
                kelly_result_var.set("0.00%")
                suggestion_var.set("-")
                risk_var.set("-")
                kelly_state['kelly'] = None
                kelly_state['odds'] = None
                kelly_state['prob'] = None
                stock_var.set("")
                reset_time_to_now()
                notes_text.delete("1.0", tk.END)
                update_chart(1.0, 0.5)
            ttk.Button(input_frame, text="计算凯利比例", command=calculate_kelly, width=20).grid(row=0, column=3, rowspan=2, padx=20, pady=10)
            ttk.Button(input_frame, text="重置", command=reset_fields, width=15).grid(row=0, column=4, padx=10, pady=10, sticky=tk.N)
            # 初始化图表
            update_chart(1.0, 0.5)
        except Exception as e:
            messagebox.showerror("错误", f"打开凯利公式计算器失败: {e}")


    def _calculate_kelly_params(self, ma_status):
        """根据均线状态计算盈亏比b和胜率p(始终从配置表中读取值)"""
        # 确保ma_status包含所有必要的键
        ma1 = ma_status.get('ma1', False)
        ma5 = ma_status.get('ma5', False)
        ma10 = ma_status.get('ma10', False)
        ma20 = ma_status.get('ma20', False)
        below_ma20 = ma_status.get('below_ma20', False)
        # 如果股价低于20日线,从配置表中读取
        if below_ma20:
            config_key = "below_ma20"
            if config_key in self.kelly_config:
                custom_config = self.kelly_config[config_key]
                b = custom_config.get('b')
                p = custom_config.get('p')
                if b is not None and p is not None:
                    print(f"[凯利参数] 低于20日线,使用配置表: b={b}, p={p}")
                    return b, p
            # 如果配置表中没有,使用默认值 b=1, p=0.5
            print(f"[凯利参数] 配置表中缺少 {config_key},使用默认值: b=1.0, p=0.5")
            return 1.0, 0.5
        # 根据均线状态确定配置键
        config_key = f"{ma1}_{ma5}_{ma10}_{ma20}"
        # 从配置表中读取(优先使用配置表中的值)
        if config_key in self.kelly_config:
            custom_config = self.kelly_config[config_key]
            b = custom_config.get('b')
            p = custom_config.get('p')
            if b is not None and p is not None:
                print(f"[凯利参数] 均线状态 {config_key},使用配置表: b={b}, p={p}")
                return b, p
        # 如果配置表中没有对应配置,使用默认值 b=1, p=0.5
        print(f"[凯利参数] 配置表中缺少 {config_key},使用默认值: b=1.0, p=0.5")
        return 1.0, 0.5


    def _calculate_kelly_ratio(self, b, p):
        """计算凯利公式:f = (bp - q) / b,其中q = 1 - p"""
        try:
            q = 1 - p
            kelly_ratio = (b * p - q) / b
            # 确保结果在0-1之间
            kelly_ratio = max(0.0, min(1.0, kelly_ratio))
            return kelly_ratio
        except Exception as e:
            print(f"计算凯利公式失败: {e}")
            return 0.0


    def _calculate_kelly_position(self, kline_data, stock_name):
        """根据凯利公式计算仓位。
        参考成熟量化系统的参数:
        - 胜率:根据BIAS、均线走向、支撑压力位置综合判断
        - 盈亏比:根据支撑线和压力线的距离计算
        - 使用保守凯利公式,避免过度杠杆
        Returns:
            dict: 包含凯利仓位、胜率、盈亏比、输入参数等详细信息
        """
        result = {
            'success': False,
            'message': '',
            'kelly_fraction': 0.0,
            'kelly_pct': 0.0,
            'conservative_kelly_pct': 0.0,
            'win_probability': 0.0,
            'risk_reward_ratio': 0.0,
            'bias': None,
            'trend_direction': 'neutral',
            'support_price': None,
            'resistance_price': None,
            'current_price': None,
            'stop_loss_price': None,
            'take_profit_price': None,
            'risk_amount': None,
            'reward_amount': None,
            'analysis': [],
            'calculation_steps': []
        }
        try:
            data = kline_data['data']
            ma_values = kline_data['ma_values']
            n = len(data)
            if n < 20:
                result['message'] = '数据不足,至少需要20条K线'
                return result
            closes = data['收盘'].values
            highs = data['最高'].values
            lows = data['最低'].values
            current_price = float(closes[-1])
            result['current_price'] = current_price
            steps = []
            steps.append(f"【步骤1】获取当前价格:current_price = {current_price:.2f}")
            # 计算BIAS(6日乖离率)
            if len(closes) >= 6:
                ma6 = float(sum(closes[-6:]) / 6)
                bias = ((current_price - ma6) / ma6) * 100
                result['bias'] = round(bias, 2)
                steps.append(f"【步骤2】计算BIAS(6日):MA6 = {ma6:.2f},BIAS = (({current_price:.2f} - {ma6:.2f}) / {ma6:.2f}) × 100% = {bias:.2f}%")
            else:
                steps.append("【步骤2】BIAS计算:数据不足,跳过")
            # 分析均线走向
            trend_direction = 'neutral'
            if 'ma20' in ma_values and len(ma_values['ma20']) >= 10:
                ma20 = ma_values['ma20']
                if ma20[-1] > ma20[-5] and ma20[-5] > ma20[-10]:
                    trend_direction = 'up'
                    steps.append(f"【步骤3】趋势判断:MA20({ma20[-1]:.2f}) > MA20[-5]({ma20[-5]:.2f}) > MA20[-10]({ma20[-10]:.2f}) → 上涨趋势")
                elif ma20[-1] < ma20[-5] and ma20[-5] < ma20[-10]:
                    trend_direction = 'down'
                    steps.append(f"【步骤3】趋势判断:MA20({ma20[-1]:.2f}) < MA20[-5]({ma20[-5]:.2f}) < MA20[-10]({ma20[-10]:.2f}) → 下跌趋势")
                else:
                    steps.append("【步骤3】趋势判断:MA20走势不明显 → 震荡走势")
            else:
                steps.append("【步骤3】趋势判断:MA20数据不足 → 震荡走势")
            result['trend_direction'] = trend_direction
            # 获取支撑/压力线
            sr = self._compute_daily_support_resistance_line_prices(kline_data)
            support_price = sr.get('support_price')
            resistance_price = sr.get('resistance_price')
            result['support_price'] = support_price
            result['resistance_price'] = resistance_price
            steps.append(f"【步骤4】支撑/压力线:支撑线 = {support_price:.2f}" if support_price else "【步骤4】支撑/压力线:支撑线 = N/A")
            steps.append(f"【步骤5】支撑/压力线:压力线 = {resistance_price:.2f}" if resistance_price else "【步骤5】支撑/压力线:压力线 = N/A")
            # 额外计算关键支撑/压力位(前期高低点)
            additional_support = None
            additional_resistance = None
            if n >= 10:
                recent_lows = lows[-10:]
                recent_highs = highs[-10:]
                additional_support = float(min(recent_lows))
                additional_resistance = float(max(recent_highs))
            # 确定止损和止盈价格
            stop_loss_price = None
            take_profit_price = None
            if support_price and support_price > 0:
                stop_loss_price = support_price * 0.98
                steps.append(f"【步骤6】止损计算:stop_loss = support_price({support_price:.2f}) × 0.98 = {stop_loss_price:.2f}")
            elif additional_support and additional_support > 0:
                stop_loss_price = additional_support * 0.98
                steps.append(f"【步骤6】止损计算:stop_loss = 前期低点({additional_support:.2f}) × 0.98 = {stop_loss_price:.2f}")
            else:
                steps.append("【步骤6】止损计算:无法确定支撑位,止损 = N/A")
            if resistance_price and resistance_price > 0:
                take_profit_price = resistance_price * 1.02
                steps.append(f"【步骤7】止盈计算:take_profit = resistance_price({resistance_price:.2f}) × 1.02 = {take_profit_price:.2f}")
            elif additional_resistance and additional_resistance > 0:
                take_profit_price = additional_resistance * 1.02
                steps.append(f"【步骤7】止盈计算:take_profit = 前期高点({additional_resistance:.2f}) × 1.02 = {take_profit_price:.2f}")
            else:
                steps.append("【步骤7】止盈计算:无法确定压力位,止盈 = N/A")
            result['stop_loss_price'] = stop_loss_price
            result['take_profit_price'] = take_profit_price
            # 计算风险和回报金额
            if stop_loss_price and stop_loss_price > 0:
                risk_amount = current_price - stop_loss_price
                result['risk_amount'] = round(risk_amount, 2)
                steps.append(f"【步骤8】风险金额:risk = current_price({current_price:.2f}) - stop_loss({stop_loss_price:.2f}) = {risk_amount:.2f}")
            if take_profit_price and take_profit_price > 0:
                reward_amount = take_profit_price - current_price
                result['reward_amount'] = round(reward_amount, 2)
                steps.append(f"【步骤9】回报金额:reward = take_profit({take_profit_price:.2f}) - current_price({current_price:.2f}) = {reward_amount:.2f}")
            # 根据BIAS和趋势计算胜率
            # 参考成熟量化系统的参数,胜率范围调整为 0.50 ~ 0.75
            # 确保大多数情况下有正向预期收益
            win_probability = 0.55
            bias_condition = ""
            if result['bias'] is not None:
                bias = result['bias']
                if trend_direction == 'up':
                    if bias < -3:
                        win_probability = 0.72
                        bias_condition = f"上涨趋势 + BIAS({bias:.2f}%) < -3%"
                    elif bias < -1:
                        win_probability = 0.65
                        bias_condition = f"上涨趋势 + -3% ≤ BIAS({bias:.2f}%) < -1%"
                    elif bias < 1:
                        win_probability = 0.60
                        bias_condition = f"上涨趋势 + -1% ≤ BIAS({bias:.2f}%) < 1%"
                    elif bias < 3:
                        win_probability = 0.55
                        bias_condition = f"上涨趋势 + 1% ≤ BIAS({bias:.2f}%) < 3%"
                    else:
                        win_probability = 0.50
                        bias_condition = f"上涨趋势 + BIAS({bias:.2f}%) ≥ 3%"
                elif trend_direction == 'down':
                    if bias > 3:
                        win_probability = 0.68
                        bias_condition = f"下跌趋势 + BIAS({bias:.2f}%) > 3%"
                    elif bias > 1:
                        win_probability = 0.58
                        bias_condition = f"下跌趋势 + 1% ≤ BIAS({bias:.2f}%) ≤ 3%"
                    else:
                        win_probability = 0.50
                        bias_condition = f"下跌趋势 + BIAS({bias:.2f}%) < 1%"
                else:
                    if bias < -3:
                        win_probability = 0.65
                        bias_condition = f"震荡走势 + BIAS({bias:.2f}%) < -3%"
                    elif bias < -1:
                        win_probability = 0.58
                        bias_condition = f"震荡走势 + -3% ≤ BIAS({bias:.2f}%) < -1%"
                    elif bias < 1:
                        win_probability = 0.55
                        bias_condition = f"震荡走势 + -1% ≤ BIAS({bias:.2f}%) < 1%"
                    elif bias < 3:
                        win_probability = 0.52
                        bias_condition = f"震荡走势 + 1% ≤ BIAS({bias:.2f}%) < 3%"
                    else:
                        win_probability = 0.50
                        bias_condition = f"震荡走势 + BIAS({bias:.2f}%) ≥ 3%"
            result['win_probability'] = round(win_probability * 100, 1)
            steps.append(f"【步骤10】胜率计算:条件 = {bias_condition},胜率 p = {win_probability * 100:.1f}%")
            # 计算盈亏比
            risk_reward_ratio = 1.0
            if result['risk_amount'] and result['reward_amount'] and result['risk_amount'] > 0:
                risk_reward_ratio = result['reward_amount'] / result['risk_amount']
                steps.append(f"【步骤11】盈亏比计算:R = reward({result['reward_amount']:.2f}) / risk({result['risk_amount']:.2f}) = {risk_reward_ratio:.2f}")
            elif resistance_price and stop_loss_price and stop_loss_price > 0:
                risk_reward_ratio = (resistance_price - current_price) / (current_price - stop_loss_price)
                steps.append(f"【步骤11】盈亏比计算:R = (resistance({resistance_price:.2f}) - current({current_price:.2f})) / (current({current_price:.2f}) - stop_loss({stop_loss_price:.2f})) = {risk_reward_ratio:.2f}")
            else:
                steps.append("【步骤11】盈亏比计算:默认 R = 1.0")
            result['risk_reward_ratio'] = round(risk_reward_ratio, 2)
            # 凯利公式计算:f = (bp - q) / b
            # 其中:
            #   b = 赔率(盈亏比)= 盈利/亏损
            #   p = 胜率(盈利概率,0~1)
            #   q = 败率 = 1 - p(亏损概率,0~1)
            p = win_probability
            q = 1 - p
            b = risk_reward_ratio
            if b > 0:
                kelly_fraction = (b * p - q) / b
                steps.append(f"【步骤12】凯利公式:f = (bp - q) / b = ({b:.2f} × {p:.4f} - {q:.4f}) / {b:.2f} = {kelly_fraction:.4f}")
            else:
                kelly_fraction = 0.0
                steps.append("【步骤12】凯利公式:b ≤ 0,凯利仓位 = 0")
            result['kelly_fraction'] = round(kelly_fraction, 4)
            result['kelly_pct'] = round(kelly_fraction * 100, 1)
            # 保守凯利(1/2凯利或1/3凯利)
            conservative_kelly = min(kelly_fraction * 0.5, 0.2)
            result['conservative_kelly_pct'] = round(max(conservative_kelly, 0) * 100, 1)
            steps.append(f"【步骤13】保守凯利:conservative = min({kelly_fraction:.4f} × 0.5, 0.2) = {conservative_kelly:.4f} = {max(conservative_kelly, 0) * 100:.1f}%")
            result['calculation_steps'] = steps
            # 生成分析说明
            analysis = []
            if result['bias'] is not None:
                bias = result['bias']
                if bias < -3:
                    analysis.append(f"BIAS({bias:.1f}%):负乖离较大,可能反弹")
                elif bias > 3:
                    analysis.append(f"BIAS({bias:.1f}%):正乖离较大,注意回调")
                else:
                    analysis.append(f"BIAS({bias:.1f}%):乖离正常")
            trend_desc = {'up': '上涨趋势', 'down': '下跌趋势', 'neutral': '震荡走势'}
            analysis.append(f"趋势方向:{trend_desc[trend_direction]}")
            if support_price:
                analysis.append(f"支撑线:{support_price:.2f}")
            if resistance_price:
                analysis.append(f"压力线:{resistance_price:.2f}")
            if stop_loss_price:
                analysis.append(f"建议止损:{stop_loss_price:.2f}")
            if take_profit_price:
                analysis.append(f"建议止盈:{take_profit_price:.2f}")
            analysis.append(f"预估胜率:{result['win_probability']:.1f}%")
            analysis.append(f"预估盈亏比:{result['risk_reward_ratio']:.2f}")
            if kelly_fraction > 0:
                analysis.append(f"凯利仓位:{result['kelly_pct']:.1f}%(保守:{result['conservative_kelly_pct']:.1f}%)")
            else:
                analysis.append("凯利仓位:0%(当前条件不适合买入)")
            result['analysis'] = analysis
            result['success'] = True
            result['message'] = '计算完成'
        except Exception as e:
            result['message'] = f'计算失败: {e}'
        return result


    def _show_kelly_result_dialog(self, result, stock_name, parent_win=None):
        """显示凯利计算结果对话框"""
        dialog = self._toplevel(parent_win or self.root)
        dialog.title(f"{stock_name} - 凯利仓位计算")
        dialog.geometry("800x600")
        main_frame = ttk.Frame(dialog, padding=15)
        main_frame.pack(fill=tk.BOTH, expand=True)
        if not result.get('success'):
            ttk.Label(main_frame, text=f"计算失败:{result.get('message', '')}",
                      font=("Microsoft YaHei", 14), foreground='red').pack(pady=30)
            ttk.Button(main_frame, text="关闭", command=dialog.destroy).pack(pady=15)
            return
        # 标题
        title_label = ttk.Label(main_frame, text=f"{stock_name} 凯利仓位分析",
                               font=("Microsoft YaHei", 18, "bold"))
        title_label.pack(pady=(0, 15))
        # 左右两列布局
        columns_frame = ttk.Frame(main_frame)
        columns_frame.pack(fill=tk.X, pady=(0, 15))
        # 左列:关键指标
        left_frame = ttk.LabelFrame(columns_frame, text="关键指标", padding=15)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        key_info = [
            ("当前价格", f"{result['current_price']:.2f}"),
            ("BIAS(6日)", f"{result['bias']:.2f}%" if result['bias'] is not None else "N/A"),
            ("趋势方向", {'up': '上涨趋势', 'down': '下跌趋势', 'neutral': '震荡走势'}[result['trend_direction']]),
            ("支撑线", f"{result['support_price']:.2f}" if result['support_price'] else "N/A"),
            ("压力线", f"{result['resistance_price']:.2f}" if result['resistance_price'] else "N/A"),
            ("建议止损", f"{result['stop_loss_price']:.2f}" if result['stop_loss_price'] else "N/A"),
            ("建议止盈", f"{result['take_profit_price']:.2f}" if result['take_profit_price'] else "N/A"),
            ("风险金额", f"{result['risk_amount']:.2f}" if result['risk_amount'] else "N/A"),
            ("回报金额", f"{result['reward_amount']:.2f}" if result['reward_amount'] else "N/A"),
        ]
        for label, value in key_info:
            row = ttk.Frame(left_frame)
            row.pack(fill=tk.X, pady=4)
            ttk.Label(row, text=label, width=12, font=("Microsoft YaHei", 12)).pack(side=tk.LEFT)
            if "BIAS" in label:
                bias_val = float(value.replace('%', '')) if '%' in value else 0
                color = 'green' if bias_val < -2 else 'red' if bias_val > 2 else 'black'
                ttk.Label(row, text=value, font=("Microsoft YaHei", 12, "bold"), foreground=color).pack(side=tk.LEFT, padx=(15, 0))
            else:
                ttk.Label(row, text=value, font=("Microsoft YaHei", 12)).pack(side=tk.LEFT, padx=(15, 0))
        # 右列:凯利仓位计算
        right_frame = ttk.LabelFrame(columns_frame, text="凯利仓位计算", padding=15)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(10, 0))
        kelly_info = [
            ("预估胜率", f"{result['win_probability']:.1f}%"),
            ("预估盈亏比", f"{result['risk_reward_ratio']:.2f}"),
            ("凯利公式仓位", f"{result['kelly_pct']:.1f}%"),
            ("保守凯利仓位", f"{result['conservative_kelly_pct']:.1f}%"),
        ]
        for label, value in kelly_info:
            row = ttk.Frame(right_frame)
            row.pack(fill=tk.X, pady=6)
            ttk.Label(row, text=label, width=15, font=("Microsoft YaHei", 12)).pack(side=tk.LEFT)
            if "凯利" in label:
                kelly_value = float(value.replace('%', ''))
                color = 'red' if kelly_value > 30 else 'orange' if kelly_value > 15 else 'green'
                ttk.Label(row, text=value, font=("Microsoft YaHei", 16, "bold"), foreground=color).pack(side=tk.LEFT, padx=(15, 0))
            else:
                ttk.Label(row, text=value, font=("Microsoft YaHei", 14)).pack(side=tk.LEFT, padx=(15, 0))
        # 仓位建议区域
        advice_frame = ttk.LabelFrame(main_frame, text="仓位建议", padding=15)
        advice_frame.pack(fill=tk.X, pady=(0, 15))
        kelly_pct = result['kelly_pct']
        conservative_pct = result['conservative_kelly_pct']
        if kelly_pct <= 0:
            advice_text = "当前条件不适合买入,建议观望"
            advice_color = 'gray'
        elif kelly_pct < 10:
            advice_text = f"轻仓参与,建议仓位 {conservative_pct:.1f}%(凯利 {kelly_pct:.1f}%)"
            advice_color = 'green'
        elif kelly_pct < 25:
            advice_text = f"中等仓位,建议仓位 {conservative_pct:.1f}%(凯利 {kelly_pct:.1f}%)"
            advice_color = 'orange'
        else:
            advice_text = f"较重仓位,建议使用保守仓位 {conservative_pct:.1f}%(凯利 {kelly_pct:.1f}%)"
            advice_color = 'red'
        ttk.Label(advice_frame, text=advice_text, font=("Microsoft YaHei", 14),
                  foreground=advice_color, wraplength=750).pack(pady=8)
        # 计算步骤区域
        steps_frame = ttk.LabelFrame(main_frame, text="计算过程", padding=15)
        steps_frame.pack(fill=tk.BOTH, expand=True)
        steps_text = tk.Text(steps_frame, height=6, font=("Microsoft YaHei", 11), wrap=tk.WORD)
        steps_text.pack(fill=tk.BOTH, expand=True)
        for step in result.get('calculation_steps', []):
            steps_text.insert(tk.END, step + "\n")
        steps_text.config(state=tk.DISABLED)
        # 分析说明区域
        analysis_frame = ttk.LabelFrame(main_frame, text="分析说明", padding=15)
        analysis_frame.pack(fill=tk.BOTH, expand=True)
        text_widget = tk.Text(analysis_frame, height=4, font=("Microsoft YaHei", 12), wrap=tk.WORD)
        text_widget.pack(fill=tk.BOTH, expand=True)
        for line in result.get('analysis', []):
            text_widget.insert(tk.END, line + "\n")
        text_widget.config(state=tk.DISABLED)
        # 关闭按钮
        ttk.Button(main_frame, text="关闭", command=dialog.destroy).pack(pady=15)


    # ══════════ 📉 成长周期：成长股何时滑向周期股 ══════════
    def _show_growth_cycle(self):
        """成长 vs 周期：三观察点 + 历史数据 + 两套玩法 + 杠铃策略"""
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("📉 成长周期 · 成长股何时滑向周期股（案例：新能源上游材料）")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1100x820")

        bar = tk.Frame(win, bg="#FFF3E0")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="📉 成长周期 · 周期赚的是供需的钱，不是时间的钱",
                 bg="#FFF3E0", fg="#E65100",
                 font=("", 14, "bold")).pack(side=tk.LEFT, padx=10, pady=8)
        ttk.Button(bar, text="关闭", command=win.destroy).pack(
            side=tk.RIGHT, padx=8, pady=8)

        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        f1 = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f1, text="📖 认知框架")

        txt = tk.Text(f1, wrap="word", font=("", 12), bg="#FFFFFF",
                      fg="#212121", padx=18, pady=14, spacing1=3,
                      spacing3=3, relief="flat")
        sb = ttk.Scrollbar(f1, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)

        txt.tag_configure("h1", font=("", 15, "bold"), foreground="#C62828",
                          spacing1=14, spacing3=6)
        txt.tag_configure("h2", font=("", 13, "bold"), foreground="#1565C0",
                          spacing1=12, spacing3=4)
        txt.tag_configure("k", font=("", 12, "bold"), foreground="#2E7D32")
        txt.tag_configure("warn", foreground="#D84315",
                          font=("", 12, "bold"))
        txt.tag_configure("dim", foreground="#757575", font=("", 11))
        txt.tag_configure("case", foreground="#6A1B9A", font=("", 12))

        def w(s, tag=None):
            txt.insert("end", s + "\n", tag)

        w("一句话结论", "h1")
        w("周期赚的是「供需」的钱，不是「时间」的钱。把周期股当成长股长拿，"
          "等于用别人犯错的价格去赌自己的耐心。", "warn")

        w("案例复盘：新能源上游材料", "h1")
        w("某明星基金经理在吨价冲到近 60 万元、企业单季利润几十亿元的顶点，"
          "用成长股的「长拿」逻辑重仓不动；随后供给大释放，价格跌到几万元，"
          "基金净值连续腰斩。", "case")
        w("关键错误不在「看错行业」，而在「用错了估值范式」——顶部那几十亿利润"
          "本身就是周期高点的一次性盈利，把它当成可持续增长去推永续价值，"
          "必然爆掉。", "case")

        w("三个可操作观察点：判断「成长」会不会滑向「周期」", "h1")

        w("① 普及率（S 型曲线）", "h2")
        w("< 5%　　：试错期。技术/产品尚未被验证，赌的是「会不会成」。", "k")
        w("5%–30%　：甜蜜期。渗透率快速抬升，量价齐升，最舒服的一段。", "k")
        w("逼近 50%：增速断崖。此时若还按甜蜜期的预期扩产，就是最危险的时刻。",
          "warn")
        w("提示：看「渗透率同比增速的二阶导」，不是看绝对渗透率；"
          "二阶导转负时，股价往往还在高位。", "dim")

        w("② 轻重资产", "h2")
        w("轻资产：服务翻倍客户不用翻倍建厂，边际成本递减 → 真成长。", "k")
        w("重资产：扩产要砸几十亿，下行时折旧和利息照样要还 → 周期属性重。", "k")
        w("判据：新增产能的「资本开支 / 收入」比例。这个比例越高，"
          "下行周期的杀伤力越大。", "dim")

        w("③ 护城河性质", "h2")
        w("假护城河：壁垒只是「砸钱买设备」——别人也能砸，价格战一打就倒。",
          "warn")
        w("真护城河：技术专利、生态、客户迁移成本——砸钱也跨不过去。", "k")
        w("检验方法：问「如果给对手 100 亿，他多久能追平？」"
          "答案在「一年内」的，都不是护城河。", "dim")

        w("两组历史数据（周期顶部的杀伤力）", "h1")
        w("波罗的海干散货指数 BDI：2008-05 见顶 11,793 点 → 七个月后 663 点，"
          "跌幅约 94%。", "case")
        w("上海出口集装箱运价指数 SCFI：2022-01 见顶 5,109 点 → 当年 11 月底"
          "跌破 1,300 点，跌幅约 75%。", "case")

        w("两套玩法，方向正好相反", "h1")
        w("做周期：盯「供给侧拐点」——库存周期、资本开支、全球供应链、利率周期，"
          "不必纠结企业文化。", "k")
        w("做成长：把八成精力放在「护城河、管理层、研发转化率」上，"
          "供给端不是主要矛盾。", "k")
        w("用错框架的代价：拿周期票研究管理层，拿成长票去数库存。", "warn")

        w("杠铃策略（机构常用）", "h1")
        w("一头：高波动科技成长，博超额收益。", "k")
        w("一头：高股息重资产周期股，做防御。", "k")
        w("中间「半吊子」的不碰——既没有成长的弹性，也没有周期的股息安全垫。",
          "warn")

        w("免责与口径", "h1")
        w("以上为投资认知框架整理，案例中的具体人物与数字未给出可核验来源，"
          "原视频亦标注「仅做科普、不构成投资建议」。使用时请以自己可验证的"
          "行业数据（渗透率、资本开支、库存、价格）为准。", "dim")
        txt.config(state="disabled")

        self._gc_stock_tab(
            nb, _GC_SECTORS, "🌱 成长股",
            "成长：八成精力看护城河 / 管理层 / 研发转化率，盯渗透率 S 曲线与"
            "增速二阶导；供给端不是主要矛盾。点板块行看板块特征与转折点")
        self._gc_stock_tab(
            nb, _CY_SECTORS, "🔄 周期股",
            "周期：盯供给侧拐点（库存 / 资本开支 / 全球供应链 / 利率周期）。"
            "标「成长滑向周期」的是最典型的教训样本。点板块行看板块特征与转折点")

    # ══════════ 📉 成长 / 🔄 周期：个股池 + K 线 ══════════
    def _gc_stock_tab(self, nb, sectors, title, tip):
        """板块 + 个股行情表；右侧上部板块讲解、下部日K + 风警线。"""
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import pandas as _pd

        frame = tk.Frame(nb, bg="#FFFFFF")
        nb.add(frame, text=title)
        tk.Label(frame, text=tip, bg="#E3F2FD", fg="#0D47A1", font=("", 11),
                 anchor="w", justify="left", wraplength=1300).pack(
            fill=tk.X, padx=4, pady=(4, 2))

        body = tk.Frame(frame, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        left = tk.Frame(body, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.Y)
        right = tk.Frame(body, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))

        cols = ("sec", "name", "code", "price", "pct", "amt", "turn", "note")
        tv = ttk.Treeview(left, columns=cols, show="headings", height=26)
        for c, h, wd in (("sec", "板块", 130), ("name", "名称", 86),
                         ("code", "代码", 64), ("price", "现价", 68),
                         ("pct", "涨幅%", 62), ("amt", "成交额亿", 74),
                         ("turn", "换手%", 60), ("note", "属性", 148)):
            tv.heading(c, text=h)
            tv.column(c, width=wd,
                      anchor="w" if c in ("sec", "name", "note")
                      else "center")

        info_of = {}
        for s in sectors:
            sid = "sec:" + s["name"]
            tv.insert("", "end", iid=sid,
                      values=(s["name"], "▸ 板块", "", "", "", "", "",
                              f"{len(s['stocks'])} 只"), tags=("sec",))
            info_of[sid] = ("sector", s, None)
            for nm, cd, nt in s["stocks"]:
                tv.insert("", "end", iid=cd,
                          values=(s["name"], nm, cd, "—", "—", "—", "—", nt))
                info_of[cd] = ("stock", s, nt)
        tv.tag_configure("sec", background="#E8EAF6",
                         foreground="#283593", font=("", 11, "bold"))
        tv.tag_configure("up", foreground="#D32F2F")
        tv.tag_configure("dn", foreground="#2E7D32")
        sb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side=tk.LEFT, fill=tk.Y)
        sb.pack(side=tk.LEFT, fill=tk.Y)

        codes = [cd for s in sectors for _, cd, _ in s["stocks"]]
        try:
            q = _gc_quote(codes)
        except Exception:
            q = {}
        for cd, d in q.items():
            if not tv.exists(cd):
                continue
            old = tv.item(cd, "values")
            tv.item(cd, values=(old[0], d["name"] or old[1], cd,
                                f"{d['price']:.2f}", f"{d['pct']:+.2f}",
                                f"{d['amount']:.1f}", f"{d['turn']:.1f}",
                                old[7]))
            tv.item(cd, tags=("up" if d["pct"] > 0 else
                              ("dn" if d["pct"] < 0 else ""),))

        inf = tk.Text(right, height=7, wrap="word", font=("", 11),
                      bg="#FAFAFA", fg="#212121", relief="solid", bd=1,
                      padx=10, pady=8)
        inf.tag_configure("h", font=("", 13, "bold"), foreground="#1565C0")
        inf.tag_configure("f", foreground="#37474F")
        inf.tag_configure("u", foreground="#2E7D32", font=("", 11, "bold"))
        inf.tag_configure("d", foreground="#C62828", font=("", 11, "bold"))
        inf.pack(fill=tk.X, pady=(0, 4))

        def _show_info(s, role):
            inf.config(state="normal")
            inf.delete("1.0", "end")
            inf.insert("end", f"🧩 {s['name']}\n", "h")
            inf.insert("end", f"特征：{s['feat']}\n", "f")
            inf.insert("end", f"▲ 转折向上：{s['up']}\n", "u")
            inf.insert("end", f"▼ 转折向下：{s['down']}\n", "d")
            if role:
                inf.insert("end", f"该股角色：{role}\n", "f")
            inf.config(state="disabled")

        fig = Figure(figsize=(9.6, 5.2), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, right)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        st = {"key": None}

        def _draw(cd, nm):
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                df = fetch_kline(cd, kind="stock", days=180)
                d = _pd.DataFrame({
                    "date": [str(x)[:10] for x in df["date"]],
                    "open": df["open"].values, "high": df["high"].values,
                    "low": df["low"].values, "close": df["close"].values,
                    "volume": df["volume"].values})
                try:
                    from ui.ene_watch import draw_ene_chart
                except Exception:
                    from src.ui.ene_watch import draw_ene_chart
                fig.clear()
                draw_ene_chart(fig, d, ["风警线"],
                               f"{nm}（{cd}） · 日K · 钱龙风警线", None)
                canvas.draw()
            except Exception as e:
                print(f"[成长周期] {cd} K线失败: {e}", flush=True)

        def _sel(_e=None):
            s_ = tv.selection()
            if not s_:
                return
            key = s_[0]
            if key == st["key"]:
                return
            st["key"] = key
            kind, sec, role = info_of.get(key, (None, None, None))
            if sec is None:
                return
            _show_info(sec, role if kind == "stock" else None)
            if kind == "stock":
                _draw(key, tv.set(key, "name"))

        tv.bind("<<TreeviewSelect>>", _sel)
        first = "sec:" + sectors[0]["name"]
        tv.selection_set(first)
        tv.see(first)
        _show_info(sectors[0], None)
        st["key"] = first
        fcd = sectors[0]["stocks"][0][1]
        _draw(fcd, sectors[0]["stocks"][0][0])

    # ══════════ 🤝 合力：行情是共识推出来的 ══════════
    def _show_heli(self):
        """游资视角「合力」框架：盘面三看 + 分歧/退潮对照 + 转一致判定"""
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("🤝 合力 · 行情是共识推出来的（盘面三看 + 分歧/退潮对照）")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1100x820")

        bar = tk.Frame(win, bg="#E8F5E9")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🤝 合力 · 比「主力控盘」更接近真相的框架",
                 bg="#E8F5E9", fg="#1B5E20",
                 font=("", 14, "bold")).pack(side=tk.LEFT, padx=10, pady=8)
        ttk.Button(bar, text="关闭", command=win.destroy).pack(
            side=tk.RIGHT, padx=8, pady=8)

        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        f1 = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f1, text="📖 认知框架")
        wrap = tk.Frame(f1, bg="#FFFFFF")
        wrap.pack(fill=tk.BOTH, expand=True)
        txt = tk.Text(wrap, wrap="word", font=("", 12), bg="#FFFFFF",
                      fg="#212121", padx=18, pady=14, spacing1=3,
                      spacing3=3, relief="flat")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)

        txt.tag_configure("h1", font=("", 15, "bold"), foreground="#1B5E20",
                          spacing1=14, spacing3=6)
        txt.tag_configure("h2", font=("", 13, "bold"), foreground="#1565C0",
                          spacing1=12, spacing3=4)
        txt.tag_configure("k", font=("", 12, "bold"), foreground="#2E7D32")
        txt.tag_configure("warn", foreground="#D84315",
                          font=("", 12, "bold"))
        txt.tag_configure("dim", foreground="#757575", font=("", 11))
        txt.tag_configure("case", foreground="#6A1B9A", font=("", 12))

        def w(s, tag=None):
            txt.insert("end", s + "\n", tag)

        w("核心观点：行情是共识推出来的", "h1")
        w("股价不是「游资大佬坐庄、有钱想拉就拉」。没有合力，游资自己硬做只会"
          "亏得更多。所谓合力，是大资金、机构和大量普通参与者认可同一方向，"
          "没人刻意操控，行情被自发共识一点点推上去——所以有些行情说不清谁发起，"
          "却一路往上。", "warn")

        w("纪律比技术更值钱", "h1")
        w("陈小群 1995 年生，北京人，大学中途休学入伍，这段经历给他的核心是纪律。"
          "他判断情绪很准：市场热闹时敢靠前，退潮立刻收手，他称之为「顺势」。"
          "难的不是看对，而是看对了也做到——纪律就是管住那只想再赌一把的手。",
          "case")

        w("📌 一个边界", "h1")
        w("合力是事后解释力较强的框架，但「共识形成」本身很难提前量化。"
          "用它替代「猜主力」能少走弯路，但不等于能预测涨跌。", "dim")

        w("盘面怎么看合力：三件事", "h1")

        w("① 看方向是否一致", "h2")
        w("同一板块里，龙头、跟风、补涨是否同一天同向走，而不是只有一只在涨、"
          "其他不动。", "k")
        w("板块指数和个股走势是否同步。只有个别票猛拉、板块整体不跟，"
          "多半是单点行为，不是合力。", "k")
        w("分歧日很关键：大盘或板块回调时，是集体缩量抗跌，还是各走各的。"
          "集体抗跌说明共识还在。", "k")

        w("② 看参与是否扩散", "h2")
        w("上涨过程中，涨停家数、上涨家数、成交额是同步放大还是萎缩。"
          "扩散说明有新人不断加入共识。", "k")
        w("龙头换手是否健康：换手充分、接力顺畅，说明筹码在换手而不是被锁死。", "k")
        w("反过来，只有少数票在涨、成交额集中在极少数个股，那是资金抱团，"
          "不是合力。", "warn")

        w("③ 看退潮是否同步", "h2")
        w("合力散掉的典型信号：龙头先走弱、跟风票跌得更快、板块内涨停打开且"
          "封不回去。", "k")
        w("这时看的是「一起撤」还是「有人还在硬撑」。硬撑的那部分往往就是"
          "亏得最多的。", "k")
        w("「退潮立刻收手」的盘面语言是：板块整体转弱、赚钱效应消失就该撤，"
          "而不是等自己那只票跌了才反应。", "warn")

        w("分歧日 vs 退潮日：对照着看", "h1")

        w("分歧日：共识还在，但开始有人卖", "h2")
        w("板块整体没崩，龙头还在，只是盘中反复打开、换手放大。", "k")
        w("跟风票表现分化：一部分还能跟上，一部分掉队。", "k")
        w("关键看收盘：分歧后能收回、次日能修复，说明合力还在；分歧后一路走弱、"
          "次日低开不修复，就是共识在松动。", "case")

        w("退潮日：共识散了，一起往下走", "h2")
        w("龙头率先走弱，跟风票跌得更快，板块内涨停打开后封不回去。", "k")
        w("赚钱效应消失：昨天涨停的今天大面积低开，接力资金不敢进场。", "k")
        w("成交额萎缩或放量下跌都可能是退潮——前者是没人接，后者是有人夺路而逃，"
          "两种都不适合硬扛。", "warn")
        w("📌 实操提醒：分歧日可以观察、可以小仓试；退潮日的第一原则是不参与。",
          "warn")

        w("判断退潮：盯「共识开始散」的时点，不是等自己的票跌", "h1")
        w("退潮要看的是「共识开始散」的时点，不是等自己那只票跌了才反应。"
          "下面五个信号按先后顺序出现——越往后越确认，但越往后也越晚。", "case")

        w("① 龙头先走弱", "h2")
        w("板块里最先涨、最有辨识度的那只开始炸板、封不住、次日低开不修复。"
          "龙头是合力的锚，锚松了，后面跟风的撑不住。", "k")

        w("② 跟风票跌得比龙头更快", "h2")
        w("退潮的典型特征：涨的时候跟风慢半拍，跌的时候抢跑。跟风票大面积低开、"
          "跌停，说明接力资金已经不敢进场。", "k")

        w("③ 赚钱效应消失", "h2")
        w("昨天涨停的今天大面积低开，打板的人当天就亏、第二天更不敢打。"
          "这个负反馈一旦形成，就是退潮在自我强化。", "k")

        w("④ 涨停打开后封不回去", "h2")
        w("分歧日也会炸板，区别在于：分歧日能收回、次日能修复；退潮日是打开后"
          "一路走弱，封单撤了就不再回来。", "k")

        w("⑤ 板块整体转弱，而不是个别票调整", "h2")
        w("板块指数同步走弱、上涨家数快速萎缩，说明不是某只票的问题，"
          "是共识层面在退。", "k")

        w("📌 执行上的关键", "h2")
        w("退潮信号出现时，第一原则是：不参与、不加仓、不抄底。「退潮立刻收手」"
          "的难点不在识别，而在于信号出现时手能不能停住——很多人是看到了信号，"
          "却想着「再等一根阳线」。", "warn")

        w("顺序与仓位：前两个信号就降仓", "h2")
        w("通常的传导顺序是：龙头松动 → 跟风抢跑 → 赚钱效应消失 → 板块整体转弱。"
          "越往后越确认，但越往后也越晚。", "case")
        w("所以更实用的做法是：前两个信号出现就降低仓位，而不是等全部确认。",
          "warn")

        w("怎么区分「分歧转一致」与「分歧转退潮」", "h1")

        w("① 资金承接逻辑", "h2")
        w("转一致：分歧时是多空博弈（板块冲高回落、个股炸板），随后资金快速回流，"
          "且回流围绕明确的核心方向（主线龙头、高辨识度标的），承接盘坚决，"
          "很快把抛单全部消化，价格拉回甚至封死涨停。", "k")
        w("转退潮：分歧后资金没有回流核心方向，反而开始出逃，承接盘薄弱，"
          "抛单持续涌出，价格一路走弱，甚至带动整个板块情绪降温。", "warn")

        w("② 情绪周期位置", "h2")
        w("转一致：通常出现在情绪周期的上升期或主升段，是上涨过程中的正常换手，"
          "分歧后会延续上涨趋势。", "k")
        w("转退潮：通常出现在情绪周期的高位或见顶阶段，是上涨动能耗尽的信号，"
          "分歧后会进入下跌或调整趋势。", "warn")

        w("③ 标的表现", "h2")
        w("转一致：核心标的（板块龙头、人气股）率先承接，甚至逆势走强，"
          "带动板块整体回暖。", "k")
        w("转退潮：核心标的率先走弱，甚至跌停，带动板块情绪全面走弱。", "warn")

        w("免责与口径", "h1")
        w("以上为投资认知框架整理，原文标注「仅作科普、不构成投资建议」。"
          "三条观察点与分歧/退潮对照都是概率性框架，能减少「猜主力想干嘛」，"
          "但不能提前告诉你顶和底在哪；真正的难点仍在执行——看到退潮信号"
          "能不能真的收手。", "dim")
        txt.config(state="disabled")

        self._heli_live_tab(nb)

    # ══════════ 📡 主线合力 / 🐉 妖股合力 ══════════
    def _heli_live_tab(self, nb):
        self._heli_mainline_tab(nb)
        self._heli_yaogu_tab(nb)

    def _heli_help_dialog(self, parent):
        """❓ 合力分计算逻辑（字号可调）。"""
        dlg = tk.Toplevel(parent)
        dlg.title("❓ 合力分计算逻辑 · 大盘 / 板块 / 个股 / 妖股")
        try:
            dlg.state("zoomed")
        except Exception:
            dlg.geometry("1000x780")
        bar = tk.Frame(dlg, bg="#E3F2FD")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="❓ 合力分计算逻辑", bg="#E3F2FD", fg="#0D47A1",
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
        txt.insert("1.0", _HELI_HELP)
        txt.config(state="disabled")

        fs = [12]
        lab = tk.Label(bar, text="12pt", bg="#E3F2FD", fg="#455A64",
                       font=("", 10))
        lab.pack(side=tk.RIGHT, padx=4)

        def _zoom(d):
            fs[0] = max(9, min(22, fs[0] + d))
            txt.configure(font=("", fs[0]))
            lab.configure(text=f"{fs[0]}pt")
        tk.Button(bar, text="A+", font=("", 10, "bold"),
                  command=lambda: _zoom(1)).pack(side=tk.RIGHT, padx=2)
        tk.Button(bar, text="A−", font=("", 10, "bold"),
                  command=lambda: _zoom(-1)).pack(side=tk.RIGHT, padx=2)
        ttk.Button(bar, text="关闭", command=dlg.destroy).pack(
            side=tk.RIGHT, padx=8, pady=6)

    def _heli_head(self, frame, title):
        head = tk.Frame(frame, bg="#E8F5E9")
        head.pack(fill=tk.X)
        tk.Label(head, text=title, bg="#E8F5E9", fg="#1B5E20",
                 font=("", 12, "bold"), anchor="w").pack(
            side=tk.LEFT, padx=10, pady=6)
        ttk.Button(head, text="❓ 合力分怎么算",
                   command=lambda: self._heli_help_dialog(frame)).pack(
            side=tk.RIGHT, padx=4, pady=6)
        return head

    def _heli_mainline_tab(self, nb):
        frame = tk.Frame(nb, bg="#FFFFFF")
        nb.add(frame, text="🧩 主线合力")
        bar = self._heli_head(
            frame, "🧩 主线合力 · 左：板块合力 ／ 右：板块内个股合力（选中板块自动联动）")
        try:
            r = _heli_judge()
            m = r["market"]
            st, _ = _heli_state(m["score"])
            banner = (f"🏛 大盘 {st} {m['score']:.0f} ｜ {m['items'][0]} ｜ "
                      f"{m['items'][1]} ｜ 盘面 {r['date']}")
        except Exception:
            r = {"sectors": []}
            banner = "未读取到操盘存档，请先生成当日操盘计划"
        tk.Label(frame, text=banner, bg="#FFF8E1", fg="#5D4037",
                 font=("", 10, "bold"), anchor="w", justify="left",
                 wraplength=1400).pack(fill=tk.X, padx=8, pady=4)

        body = tk.Frame(frame, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        left = tk.Frame(body, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(left, text="板块（按合力分降序）", bg="#FFFFFF",
                 fg="#1565C0", font=("", 11, "bold")).pack(anchor="w")
        cols = ("name", "score", "state", "pct", "turn", "lead")
        tv1 = ttk.Treeview(left, columns=cols, show="headings", height=20)
        for c, h, wd in (("name", "板块", 118), ("score", "合力分", 62),
                         ("state", "状态", 112), ("pct", "涨幅%", 62),
                         ("turn", "成交额亿", 76), ("lead", "龙头", 132)):
            tv1.heading(c, text=h)
            tv1.column(c, width=wd,
                       anchor="w" if c in ("name", "state", "lead")
                       else "center")
        tv1.pack(fill=tk.BOTH, expand=True)

        right = tk.Frame(body, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))
        hdr = tk.StringVar(
            value="板块内个股（点左侧板块；双击个股看 K 线 + 合力分析 + 买卖点）")
        tk.Label(right, textvariable=hdr, bg="#FFFFFF", fg="#1565C0",
                 font=("", 11, "bold"), anchor="w").pack(fill=tk.X)
        cols2 = ("name", "code", "pct", "turn", "vr", "amt", "score")
        tv2 = ttk.Treeview(right, columns=cols2, show="headings", height=20)
        for c, h, wd in (("name", "名称", 88), ("code", "代码", 62),
                         ("pct", "涨幅%", 60), ("turn", "换手%", 60),
                         ("vr", "量比", 52), ("amt", "成交额亿", 72),
                         ("score", "个股合力分", 84)):
            tv2.heading(c, text=h)
            tv2.column(c, width=wd,
                       anchor="w" if c == "name" else "center")
        tv2.pack(fill=tk.BOTH, expand=True)

        state = {"rows": {}, "sec": "", "sec_pct": None, "sec_score": None}

        def _refresh_store():
            """重取合力（读存档，不联网）并写入库存。"""
            nonlocal r
            try:
                r = _heli_judge()
            except Exception as e:
                st_lab.configure(text=f"刷新失败：{e}", fg="#C62828")
                return
            for t in tv1.get_children():
                tv1.delete(t)
            for x in (r.get("sectors") or [])[:40]:
                tv1.insert("", "end", iid=x["name"], values=(
                    x["name"], f"{x['score']:.0f}", x["state"],
                    f"{x['pct']:+.2f}", f"{x['turn']:.0f}",
                    f"{x['lead']} {x['lead_pct']:+.1f}%"))
            try:
                from ui.tab_certainty import _scan_cache_save
                _scan_cache_save("heli", {
                    "date": r.get("date", ""),
                    "market": r.get("market") or {},
                    "sectors": r.get("sectors") or [],
                    "sector_avg": r.get("sector_avg"),
                    "yaogu": r.get("yaogu") or {}})
                st_lab.configure(
                    text=f"已入库 {len(r.get('sectors') or [])} 板块｜"
                         f"{datetime.now().strftime('%H:%M')}", fg="#2E7D32")
            except Exception as e:
                st_lab.configure(text=f"入库失败：{e}", fg="#C62828")

        st_lab = tk.Label(bar, text="刷新可入库", bg="#E8F5E9", fg="#33691E",
                          font=("", 9))
        st_lab.pack(side=tk.RIGHT, padx=6)
        ttk.Button(bar, text="🔄 刷新并入库",
                   command=_refresh_store).pack(side=tk.RIGHT, padx=4, pady=4)

        for x in (r.get("sectors") or [])[:40]:
            tv1.insert("", "end", iid=x["name"], values=(
                x["name"], f"{x['score']:.0f}", x["state"],
                f"{x['pct']:+.2f}", f"{x['turn']:.0f}",
                f"{x['lead']} {x['lead_pct']:+.1f}%"))

        def _load(_e=None):
            sel = tv1.selection()
            if not sel:
                return
            nm = sel[0]
            hdr.set(f"{nm} · 板块内个股（按合力分降序；双击看 K 线）")
            for t in tv2.get_children():
                tv2.delete(t)
            state["rows"].clear()
            state["sec"] = nm
            secinfo = next((s for s in (r.get("sectors") or [])
                            if s.get("name") == nm), {})
            state["sec_pct"] = secinfo.get("pct")
            state["sec_score"] = secinfo.get("score")
            try:
                rows = _sector_stocks(nm)
            except Exception as e:
                rows = []
                print(f"[主线合力] {nm} 成分失败: {e}", flush=True)
            if not rows:
                tv2.insert("", "end",
                           values=("（该板块成分数据未取到）", "", "", "",
                                   "", "", ""))
                return
            try:  # 新浪成分接口无量比，用腾讯行情补齐
                q = _gc_quote([x["code"] for x in rows])
                for x in rows:
                    d = q.get(x["code"]) or {}
                    if d.get("vr"):
                        x["vr"] = d["vr"]
            except Exception:
                pass
            for x in rows:
                state["rows"][x["code"]] = x
                tv2.insert("", "end", iid=x["code"], values=(
                    x["name"], x["code"], f"{x['pct']:+.2f}",
                    f"{x['turn']:.1f}",
                    f"{x['vr']:.2f}" if x["vr"] else "—",
                    f"{x['amount']:.1f}", f"{x['score']:.0f}"))

        def _dbl(e):
            iid = tv2.identify_row(e.y)
            if not iid or iid not in state["rows"]:
                return
            tv2.selection_set(iid)
            self._heli_stock_popup(frame, state["rows"][iid],
                                   state.get("sec", ""),
                                   state.get("sec_pct"),
                                   state.get("sec_score"))

        tv1.bind("<<TreeviewSelect>>", _load)
        tv2.bind("<Double-1>", _dbl)
        kids = tv1.get_children()
        if kids:
            tv1.selection_set(kids[0])
            tv1.see(kids[0])

    def _heli_stock_popup(self, parent, row, sec, sec_pct, sec_score):
        """双击个股：K 线 + 合力分析 + 确定性买卖点。"""
        code = str(row.get("code") or "").zfill(6)
        name = row.get("name") or code
        win = tk.Toplevel(parent)
        win.title(f"📈 {name}（{code}） · 合力分析 + 买卖点")
        try:
            win.geometry("1340x840")
        except Exception:
            pass
        bar = tk.Frame(win, bg="#E8F5E9")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=f"📈 {name}（{code}） · {sec or '—'} · "
                           f"个股合力分 {row.get('score', 0):.0f}",
                 bg="#E8F5E9", fg="#1B5E20",
                 font=("", 12, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        ttk.Button(bar, text="关闭", command=win.destroy).pack(
            side=tk.RIGHT, padx=8, pady=6)

        body = tk.Frame(win, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        left = tk.Frame(body, bg="#FFFFFF", width=392)
        left.pack(side=tk.LEFT, fill=tk.Y)
        left.pack_propagate(False)
        info = tk.Text(left, wrap="word", font=("", 10), bg="#FAFAFA",
                       fg="#212121", relief="flat", padx=10, pady=8)
        sb = ttk.Scrollbar(left, orient="vertical", command=info.yview)
        info.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        info.pack(fill=tk.BOTH, expand=True)
        info.tag_configure("h", foreground="#0D47A1", font=("", 11, "bold"))
        info.tag_configure("ok", foreground="#2E7D32")
        info.tag_configure("bad", foreground="#C62828")
        info.tag_configure("dim", foreground="#607D8B")

        right = tk.Frame(body, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0))
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig = Figure(figsize=(9.8, 6.6), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, right)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        info.config(state="normal")
        info.delete("1.0", "end")
        info.insert("end", "🧩 个股合力分析\n", "h")
        info.insert("end",
                    f"合力分 {row.get('score', 0):.0f}／100　"
                    f"涨幅 {row.get('pct', 0):+.2f}%　"
                    f"换手 {row.get('turn', 0):.1f}%　"
                    f"量比 {row.get('vr', 0) or 0:.2f}　"
                    f"成交额 {row.get('amount', 0):.1f} 亿\n")
        info.insert("end", "　打分：50 + 涨幅×3.5（上限40）+ 换手（3~20% +10／>25% +3／<1% −5）"
                           "+ 量比（≥1.5 +8／<0.8 −5）+ 成交额（≥10亿 +5／<1亿 −3）\n", "dim")
        info.insert("end", f"\n🏛 大盘 / 板块\n", "h")
        try:
            ctx = _heli_judge()
            ms = ctx["market"]["score"]
            st_m, _ = _heli_state(ms)
            info.insert("end", f"大盘 {st_m} {ms:.0f}｜")
            info.insert("end", f"{ctx['market']['items'][0]}\n", "dim")
            info.insert("end", f"{ctx['market']['items'][2]}\n", "dim")
        except Exception:
            pass
        info.insert("end",
                    f"板块「{sec or '—'}」合力 {sec_score:.0f}"
                    f"（涨幅 {(sec_pct or 0):+.2f}%）\n"
                    if sec_score is not None else
                    f"板块「{sec or '—'}」（未取到板块分）\n")

        # 确定性 / 买卖点
        try:
            try:
                from ui.tab_certainty import _cert_ctx, _cert_df, _cert_eval, \
                    _cert_chart
            except Exception:
                from src.ui.tab_certainty import _cert_ctx, _cert_df, \
                    _cert_eval, _cert_chart
            cctx = _cert_ctx()
            u = {"code": code, "name": name, "src": f"主线·{sec}",
                 "sec": sec, "sec_pct": sec_pct or 0,
                 "sec_score": sec_score, "mentions": 0,
                 "boards": 0, "limit5": 0}
            df = _cert_df(code, 260)
            if df is None:
                info.insert("end", "\nK 线数据未取到（网络或代码异常）", "bad")
                info.config(state="disabled")
                return
            sig = _cert_eval(df, cctx, u)
            if not sig:
                info.insert("end", "\n数据不足 60 根 K 线，无法评分", "bad")
                _cert_chart(fig, df, None, name, code)
                canvas.draw()
                info.config(state="disabled")
                return
            info.insert("end", "\n🎯 确定性买卖点\n", "h")
            info.insert("end",
                        f"形态 {sig['type']}　确定性 {sig['score']:.0f}　"
                        f"{sig['grade']}　数据截至 {sig.get('ddate', '—')}\n")
            info.insert("end",
                        f"现价 {sig['px']:.2f}　止损 {sig['stop']:.2f}"
                        f"（-{sig['stop_pct']:.1f}%）　目标 {sig['target']:.2f}"
                        f"　盈亏比 {sig['rr']:.2f}:1\n")
            for w in sig["why"]:
                info.insert("end", "· " + w + "\n",
                            "bad" if any(k in w for k in (
                                "天量", "不足", "高位", "无形态", "破 20"))
                            else "ok")
            info.insert("end",
                        "\n图例：B=历史放量突破买点　S=放量滞涨/跌破20日线卖点\n"
                        "★ 合力买点=当下评分位置　红虚线=止损　绿虚线=2R 目标\n",
                        "dim")
            _cert_chart(fig, df, sig, name, code, label="★ 合力买点")
            canvas.draw()
        except Exception as e:
            print(f"[主线合力] 双击K线失败: {e}", flush=True)
            info.insert("end", f"\n画图失败：{e}", "bad")
        info.config(state="disabled")

    def _heli_yaogu_tab(self, nb):
        frame = tk.Frame(nb, bg="#FFFFFF")
        nb.add(frame, text="🐉 妖股合力")
        self._heli_head(
            frame, "🐉 妖股合力 · 左：妖股与合力分 ／ 右：该股日K + 钱龙风警线")
        try:
            y = _heli_judge()["yaogu"]
            st, _ = _heli_state(y["score"])
            banner = (f"🐉 妖股 {st} {y['score']:.0f} ｜ "
                      + " ｜ ".join(y["items"][:3]))
        except Exception:
            banner = "未读取到妖股库存，请先运行妖股扫描"
        tk.Label(frame, text=banner, bg="#FFF8E1", fg="#5D4037",
                 font=("", 10, "bold"), anchor="w", justify="left",
                 wraplength=1400).pack(fill=tk.X, padx=8, pady=4)

        body = tk.Frame(frame, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        left = tk.Frame(body, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(left, text="妖股（按合力分降序）", bg="#FFFFFF",
                 fg="#1565C0", font=("", 11, "bold")).pack(anchor="w")
        cols = ("name", "code", "score", "boards", "pct", "ment")
        tv = ttk.Treeview(left, columns=cols, show="headings", height=22)
        for c, h, wd in (("name", "名称", 92), ("code", "代码", 62),
                         ("score", "妖股合力分", 86), ("boards", "连板", 48),
                         ("pct", "当日%", 60), ("ment", "提及", 48)):
            tv.heading(c, text=h)
            tv.column(c, width=wd,
                      anchor="w" if c == "name" else "center")
        tv.pack(fill=tk.Y)

        right = tk.Frame(body, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        import pandas as _pd
        fig = Figure(figsize=(9.4, 6.2), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, right)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        rows = []
        try:
            yg = _last_yg("yaogu")
            mp = {str(r_.get("code") or "").zfill(6): r_
                  for r_ in (yg.get("rows") or [])}
            for d in (yg.get("disc") or []):
                cd = str(d.get("code") or "").zfill(6)
                base = dict(mp.get(cd) or {})
                base.update({k: v for k, v in d.items() if v is not None})
                base["code"] = cd
                base["mentions"] = (mp.get(cd) or {}).get("mentions", 0)
                base["score_h"] = _yaogu_heli(base)
                rows.append(base)
            rows.sort(key=lambda x: -x["score_h"])
        except Exception as e:
            print(f"[妖股合力] 组装失败: {e}", flush=True)

        for x in rows:
            tv.insert("", "end", iid=x["code"], values=(
                x.get("name", ""), x["code"], f"{x['score_h']:.0f}",
                x.get("boards", ""), f"{(x.get('pct') or 0):+.1f}",
                x.get("mentions", 0)))

        st = {"code": None}

        def _draw(cd, nm):
            try:
                try:
                    from ui.tab_index_pattern import fetch_kline
                except Exception:
                    from src.ui.tab_index_pattern import fetch_kline
                df = fetch_kline(cd, kind="stock", days=180)
                d = _pd.DataFrame({
                    "date": [str(x)[:10] for x in df["date"]],
                    "open": df["open"].values, "high": df["high"].values,
                    "low": df["low"].values, "close": df["close"].values,
                    "volume": df["volume"].values})
                try:
                    from ui.ene_watch import draw_ene_chart
                except Exception:
                    from src.ui.ene_watch import draw_ene_chart
                fig.clear()
                draw_ene_chart(fig, d, ["风警线"],
                               f"{nm}（{cd}） · 日K · 钱龙风警线", None)
                canvas.draw()
            except Exception as e:
                print(f"[妖股合力] {cd} K线失败: {e}", flush=True)

        def _sel(_e=None):
            sel = tv.selection()
            if not sel:
                return
            cd = sel[0]
            if cd == st["code"]:
                return
            st["code"] = cd
            _draw(cd, tv.set(cd, "name"))

        tv.bind("<<TreeviewSelect>>", _sel)
        if rows:
            tv.selection_set(rows[0]["code"])
            st["code"] = rows[0]["code"]
            _draw(rows[0]["code"], rows[0].get("name", ""))

    def _show_kelly_config(self):
        """显示凯利公式设定对话框"""
        print("凯利设定按钮被点击")
        try:
            config_window = self._safe_toplevel(self.root)
            config_window.title("凯利公式设定")
            config_window.geometry("800x600")
            config_window.transient(self.root)  # 设置为模态窗口
            config_window.grab_set()  # 获取焦点
            print("凯利设定窗口已创建")
            # 说明标签
            ttk.Label(config_window,
                     text="设定不同均线状态下的盈亏比(b)和胜率(p)\n" +
                          "盈亏比(b):盈利时获得的收益与亏损时损失的比值\n" +
                          "胜率(p):交易成功的概率(0-1之间)\n" +
                          "保存后的数值将用于三维一体检测中的凯利公式计算",
                     font=("TkDefaultFont", 11), wraplength=750, justify=tk.LEFT).pack(anchor=tk.W, padx=10, pady=(10, 5))
            # 创建滚动框架
            canvas = tk.Canvas(config_window)
            scrollbar = ttk.Scrollbar(config_window, orient="vertical", command=canvas.yview)
            scrollable_frame = ttk.Frame(canvas)
            scrollable_frame.bind(
                "<Configure>",
                lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
            )
            canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
            canvas.configure(yscrollcommand=scrollbar.set)
            canvas.pack(side="left", fill="both", expand=True, padx=10, pady=5)
            scrollbar.pack(side="right", fill="y")
            # 定义默认配置(按照用户要求的5种情况)
            default_configs = [
                {"name": "股价大于1日、5日、10日、20日均线", "key": "True_True_True_True", "b": 3.0, "p": 0.8},
                {"name": "股价大于5日、10日、20日均线", "key": "False_True_True_True", "b": 3.0, "p": 0.8},
                {"name": "股价大于10日、20日均线", "key": "False_False_True_True", "b": 3.0, "p": 0.7},
                {"name": "股价单纯大于20日均线", "key": "False_False_False_True", "b": 2.0, "p": 0.5},
                {"name": "股价小于20日均线", "key": "below_ma20", "b": 0.3, "p": 0.3},
            ]
            config_vars = {}
            # 创建配置项
            for config in default_configs:
                frame = ttk.LabelFrame(scrollable_frame, text=config["name"], padding=10)
                frame.pack(fill=tk.X, padx=10, pady=5)
                # 从配置中读取或使用默认值
                if config["key"] in self.kelly_config:
                    b_val = self.kelly_config[config["key"]].get("b", config["b"])
                    p_val = self.kelly_config[config["key"]].get("p", config["p"])
                else:
                    b_val = config["b"]
                    p_val = config["p"]
                # 盈亏比b
                b_frame = ttk.Frame(frame)
                b_frame.pack(fill=tk.X, pady=2)
                ttk.Label(b_frame, text="盈亏比(b):", width=12).pack(side=tk.LEFT, padx=(0, 5))
                b_var = tk.DoubleVar(value=b_val)
                b_entry = ttk.Entry(b_frame, textvariable=b_var, width=15)
                b_entry.pack(side=tk.LEFT, padx=(0, 10))
                # 胜率p
                p_frame = ttk.Frame(frame)
                p_frame.pack(fill=tk.X, pady=2)
                ttk.Label(p_frame, text="胜率(p):", width=12).pack(side=tk.LEFT, padx=(0, 5))
                p_var = tk.DoubleVar(value=p_val)
                p_entry = ttk.Entry(p_frame, textvariable=p_var, width=15)
                p_entry.pack(side=tk.LEFT, padx=(0, 10))
                # 显示计算示例(实时更新)
                kelly_label = ttk.Label(p_frame, text="",
                         font=("TkDefaultFont", 11), foreground="blue")
                kelly_label.pack(side=tk.LEFT, padx=(10, 0))
                def update_kelly_display():
                    """更新凯利百分比显示"""
                    try:
                        b = b_var.get()
                        p = p_var.get()
                        if b > 0 and 0 <= p <= 1:
                            kelly_ratio = self._calculate_kelly_ratio(b, p)
                            kelly_label.config(text=f"凯利百分比: {kelly_ratio * 100:.2f}%")
                        else:
                            kelly_label.config(text="凯利百分比: 无效")
                    except:
                        kelly_label.config(text="凯利百分比: 计算错误")
                # 绑定输入变化事件
                b_var.trace_add("write", lambda *args: update_kelly_display())
                p_var.trace_add("write", lambda *args: update_kelly_display())
                # 初始显示
                update_kelly_display()
                config_vars[config["key"]] = {"b": b_var, "p": p_var, "name": config["name"]}
            # 按钮区域
            button_frame = ttk.Frame(config_window)
            button_frame.pack(fill=tk.X, padx=10, pady=10)
            def save_kelly_config():
                """保存凯利公式配置"""
                try:
                    print("开始保存凯利公式配置...")
                    for key, vars_dict in config_vars.items():
                        b_val = vars_dict["b"].get()
                        p_val = vars_dict["p"].get()
                        # 验证范围
                        if b_val <= 0 or p_val < 0 or p_val > 1:
                            messagebox.showerror("错误", f"配置项 '{vars_dict['name']}' 的值超出有效范围\n盈亏比(b)必须>0,胜率(p)必须在0-1之间", parent=config_window)
                            return
                        if key not in self.kelly_config:
                            self.kelly_config[key] = {}
                        self.kelly_config[key]["b"] = float(b_val)
                        self.kelly_config[key]["p"] = float(p_val)
                        print(f"保存配置项 {key}: b={b_val}, p={p_val}")
                    # 保存到配置文件(确保保存到初始配置表中)
                    self.ai_config_manager.config["kelly_config"] = self.kelly_config.copy()  # 使用copy确保是新的字典
                    save_result = self.ai_config_manager.save_config()
                    if save_result:
                        # 确保内存中的配置也更新(重新从配置文件读取,确保一致性)
                        self.kelly_config = self.ai_config_manager.config.get("kelly_config", {}).copy()
                        print("凯利公式配置已成功保存到配置文件")
                        print(f"当前内存中的kelly_config: {self.kelly_config}")
                        messagebox.showinfo("成功", "凯利公式配置已保存到配置文件\n持仓股将使用最新的盈亏比和胜率重新计算", parent=config_window)
                        config_window.destroy()
                        # 重新检测所有持仓股以更新凯利结果(使用最新的凯利公式b和p)
                        # 凯利配置是全局的,需要重新检测所有持仓组
                        for gidx in range(1, 6):
                            holding_stocks, _holding_labels, _holding_kelly_results = self._get_holding_group_data(gidx)
                            # 只检测有持仓股的组
                            if any(holding_stocks):
                                print(f"重新检测持仓组 {gidx},使用最新的凯利配置")
                                self._check_holdings(gidx)
                    else:
                        messagebox.showerror("错误", "保存配置文件失败,请检查文件权限", parent=config_window)
                except Exception as e:
                    import traceback
                    error_msg = f"保存配置失败: {e}\n{traceback.format_exc()}"
                    print(error_msg)
                    messagebox.showerror("错误", f"保存配置失败: {e}", parent=config_window)
            ttk.Button(button_frame, text="保存", command=save_kelly_config, width=10).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text="取消", command=config_window.destroy, width=10).pack(side=tk.LEFT, padx=5)
        except Exception as e:
            import traceback
            error_msg = f"打开凯利公式设定对话框失败: {e}\n{traceback.format_exc()}"
            print(error_msg)
            try:
                messagebox.showerror("错误", f"打开凯利公式设定对话框失败: {e}\n\n详细信息请查看控制台输出", parent=self.root)
            except:
                # 如果无法显示消息框,至少打印错误
                print(f"无法显示错误消息框: {e}")


__all__ = ["KellyMixin"]
