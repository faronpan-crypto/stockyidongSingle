# -*- coding: utf-8 -*-
"""🧾 税法速览 · 审计视角

面向税法审计工作的快速知识框架：税种地图、核心/次要税种、
审计工作内容与方法论、相关单位与公司、学习科目、近年税改与国际比较。
"""
from __future__ import annotations

import math
import re
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import ttk

SECTIONS = [
    ("📌 学习路径", """📌 税法学习路径（审计视角）

一、先建立「税种地图」
全国税收收入中，增值税、企业所得税、消费税、个人所得税四大税种
合计约 90%，是绝对重点；其余小税种按「交易场景」记忆即可。

第一梯队（核心，必须精通）
  · 增值税
  · 企业所得税
  · 消费税
  · 个人所得税

第二梯队（常用，理解概念 + 会算）
  · 印花税
  · 城市维护建设税及教育费附加
  · 房产税
  · 契税
  · 资源税

补充（按行业/场景掌握）
  · 土地增值税（房地产核心）
  · 关税、环境保护税、车辆购置税、车船税
  · 耕地占用税、烟叶税、船舶吨税

二、推荐学习顺序
  1) 增值税 —— 链条抵扣 + 发票管理，审计出现频率最高
  2) 企业所得税 —— 税会差异 + 汇算清缴，复杂度最高
  3) 个人所得税 —— 综合所得 + 专项附加扣除
  4) 消费税 —— 15 个税目 + 生产/批发/零售环节
  5) 小税种 —— 按合同、房产、土地、资源等场景归类记忆

三、税法审计的三条主线
  ① 计税依据是否完整：收入、增值额、所得额有没有漏
  ② 税率与优惠是否正确：行业、规模、区域、资格条件
  ③ 纳税义务发生时间与申报是否匹配：延迟确认、跨期调节

四、学习资料
  · 《中华人民共和国税法》年度版（政策原文汇编）
  · 注册会计师《税法》官方教材（只看核心税种章节即可）
  · 国家税务总局官网：http://www.chinatax.gov.cn
  · 中国税务报、税务总局政策解读、12366 问答库
"""),

    ("💵 四大核心税种", """💵 第一梯队：四大核心税种

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. 增值税（第一大税种，流转税核心）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
核心概念：对商品和服务在流转过程中产生的增值额征税，最终由消费者承担；
采用链条抵扣，上游已纳税额下游可抵扣，避免重复征税。

税率结构：
  · 13%：绝大多数货物销售、加工修理修配劳务、有形动产租赁
  · 9% ：交通运输、建筑、不动产销售/租赁、农产品、水电燃气等
  · 6% ：现代服务、金融服务、生活服务、电信增值服务
  · 3% ：小规模纳税人征收率（阶段性减免政策另计）
  · 0% ：出口货物/部分跨境应税行为（适用退免税）

关键节点：2016 年全面营改增；2018、2019 年两次降率；近年留抵退税、
小微企业减免、数电发票推广。

审计关注：销项是否完整、进项是否真实可抵扣、视同销售、混合销售、
价外费用、发票三流一致、留抵退税条件。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
2. 消费税（特殊调节税种）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
核心概念：对高耗能、高污染、高档消费品在增值税基础上再加征一道，
用于引导消费、调节收入分配。

15 个税目：烟、酒、化妆品、贵重首饰及珠宝玉石、鞭炮焰火、成品油、
摩托车、小汽车、高尔夫球及球具、高档手表、游艇、木制一次性筷子、
实木地板、电池、涂料。

征收环节：多数在生产/进口环节；卷烟在批发环节加征，
超豪华小汽车在零售环节加征。

审计关注：税目归类、计税价格（自产自用/委托加工/进口组成计税价格）、
从量从价复合计征、连续生产领用抵扣。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
3. 企业所得税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
核心概念：对境内企业和其他取得收入组织的生产经营所得及其他所得
征收的直接税，第二大税种。

基础规则：
  · 标准税率 25%
  · 高新技术企业 15%
  · 小型微利企业阶段性优惠
  · 应纳税所得额 = 收入总额 - 不征税收入 - 免税收入 - 各项扣除
                    - 允许弥补的以前年度亏损

征管特点：按年计征、分月/分季预缴，次年 5 月 31 日前汇算清缴。

审计关注：收入确认时点、成本费用真实性、关联交易转让定价、
资产损失税前扣除、研发费用加计扣除、税收优惠资格、税会差异台账。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
4. 个人所得税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
核心概念：对个人各类应税所得征收的直接税；2019 年起由分类征收
转向「综合与分类相结合」。

征税范围：
  · 综合所得：工资薪金、劳务报酬、稿酬、特许权使用费（3%-45% 超额累进）
  · 经营所得（5%-35%）
  · 利息股息红利、财产租赁、财产转让、偶然所得（多为 20%）

关键机制：
  · 基本减除费用 6 万元/年（5000 元/月）
  · 专项附加扣除：子女教育、继续教育、大病医疗、住房贷款利息、
    住房租金、赡养老人、3 岁以下婴幼儿照护
  · 次年 3-6 月综合所得年度汇算

审计关注：工资与劳务界限、股权激励、股东借款、分红代扣代缴、
高收入人群个税合规、外籍人员税收协定适用。
"""),

    ("🧾 小税种", """🧾 第二梯队：常用小税种 + 补充税种

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
印花税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 对合同、产权转移书据、营业账簿、证券交易等应税凭证征收的行为税
· 税率低、范围广；股票交易、股权转让、借款合同、租赁合同高频出现
· 2022 年 7 月 1 日《印花税法》施行，税目税率法定化

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
城市维护建设税 + 教育费附加
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 附加税，计税依据为实际缴纳的增值税、消费税税额
· 城建税：市区 7%、县城/镇 5%、其他 1%
· 教育费附加 3%，地方教育附加 2%
· 审计关注：随增值税/消费税同步核对，减免与退还的联动

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
房产税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 征税对象：城市、县城、建制镇、工矿区的经营性房屋
· 从价计征：房产原值减除 10%-30% 后按 1.2%
· 从租计征：租金收入按 12%
· 个人非营业用自住住房免征

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
契税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 土地、房屋权属转移时向承受方征收的财产税
· 税率 3%-5%（各省在规定幅度内确定）
· 2021 年 9 月 1 日《契税法》施行
· 房产交易、土地出让、股权重组中的不动产划转高频涉及

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
资源税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 对境内开采应税矿产品、生产盐的单位和个人征收
· 覆盖原油、天然气、煤炭、有色金属矿、砂石等
· 目的：调节资源级差收入、促进资源节约利用

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
补充：土地增值税（房地产核心）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 转让国有土地使用权、地上建筑物及附着物，按增值额超率累进
· 税率 30%-60%，四级超率累进
· 房地产开发项目清算复杂，是房企审计与并购尽调的重点

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
其他：关税、环境保护税、车辆购置税、车船税、耕地占用税、烟叶税
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 关税：进出口环节，2024 年 12 月 1 日《关税法》施行
· 环保税：大气/水污染物、固体废物、噪声
· 车购税 10%（新能源阶段性减免）
· 耕地占用税、烟叶税：按占用面积/收购金额计征
"""),

    ("🔍 审计实务", """🔍 税法审计：主要工作内容与方法论

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
一、主要工作内容
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1) 税务合规审计 / 税务健康检查
   · 全税种申报数据与账面数据比对
   · 发票开具、取得、作废、红冲合规性
   · 税收优惠适用条件与备案资料复核

2) 企业所得税汇算清缴复核
   · 收入完整性、成本费用真实性、纳税调整事项
   · 资产损失、研发加计扣除、弥补亏损台账

3) 增值税专项核查
   · 销项完整性（视同销售、价外费用、未开票收入）
   · 进项真实性（三流一致、不得抵扣项目、留抵退税）
   · 税率适用、差额征税、简易计税备案

4) 税务尽职调查（并购/重组/IPO）
   · 历史税务风险、欠税与处罚、关联交易转让定价
   · 重组特殊性税务处理条件

5) 税务稽查应对与争议解决
   · 稽查底稿准备、陈述申辩、行政复议/诉讼支持

6) 税务筹划的合规性审查
   · 商业实质、合理商业目的、反避税条款（一般反避税 GAAR）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
二、核心知识点
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 纳税义务发生时间与收入确认时点
· 税会差异（永久性差异 / 暂时性差异）
· 发票管理与三流一致（合同流、发票流、资金流）
· 进项税额转出与不得抵扣情形
· 视同销售、混合销售、兼营
· 关联交易与转让定价
· 税收优惠资格与备案/留存备查
· 跨期事项、以前年度损益调整

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
三、方法论
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 风险导向审计：先识别高风险税种、高风险交易
· 穿行测试：从合同 → 发票 → 资金 → 账务 → 申报全流程走一遍
· 控制测试 + 实质性程序：抽样凭证、复算、函证、访谈
· 三流一致核验：合同、发票、银行流水相互印证
· 税会差异分析：账面利润 → 应纳税所得额调整表
· 行业对标：毛利率、税负率、费用率与同业比较
· 政策检索：税务总局法规库、12366、地方口径
· 数据比对：金税系统、电子税务局申报数据与账面核对
· 场景推演：重组、股权转让、跨境支付等特殊交易的税务处理

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
四、常见风险点
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 收入跨期、未开票收入未申报
· 虚开发票、接受虚开、发票与业务不匹配
· 成本费用无合法凭证、白条入账
· 关联交易定价不公允
· 税收优惠不符合条件仍享受
· 个税代扣代缴遗漏（劳务、分红、股权激励）
· 印花税、房产税等小税种长期漏报

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
五、交付物
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
税务健康检查报告、税务风险清单、汇算清缴复核底稿、
尽调税务章节、稽查应对方案、整改建议与时间表。
"""),

    ("🏢 单位·公司·科目", """🏢 相关单位、公司与学习科目

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
一、上游 / 监管与服务单位
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 国家税务总局及省/市/区税务局（征管、稽查、纳服）
· 海关（进出口关税、保税监管）
· 财政部（税政、会计准则）
· 市场监管总局（登记、股权变更）
· 外汇管理局（跨境资金）
· 银行（资金流水、扣税凭证）
· 电子发票服务平台（百望、航天信息等）
· 供应商与客户（三流一致的业务对手方）
· 产业园区 / 招商部门（区域税收优惠）
· 代理记账公司、税务师事务所、会计师事务所、律所

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
二、主要服务机构（就业/合作对象）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
国际四大：德勤、普华永道、安永、毕马威（税务与转让定价团队）
本土大型所：立信、天健、信永中和、致同、大华、中审众环、容诚、大信
专业税务所：华税、中汇、尤尼泰、京洲联信等
律所税务团队：金杜、中伦、君合等

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
三、企业侧（用人单位 / 被审计对象）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 央国企与大型集团：财务共享中心、税务管理部
· 互联网与科技公司：阿里、腾讯、字节跳动、华为等税务部
· 消费税敏感行业：白酒（茅台、五粮液）、烟草（中国烟草）、
  成品油（中石化、中石油）、汽车（比亚迪、特斯拉）
· 房地产：保利、万科等（土地增值税清算重点）
· 跨境电商：SHEIN、Temu、亚马逊卖家（关税/VAT/转让定价）
· 金融：银行、保险、券商（金融商品增值税、资管产品）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
四、专业学习科目
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
核心：税法、会计学、财务管理、审计学、经济法
扩展：财政学、国际税收、税务筹划、成本会计、管理会计、
      公司战略与风险管理、统计学、法律基础
证书：CPA（税法必考）、税务师、ACCA、法律职业资格

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
五、能力结构
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
政策检索与解读能力 + 财务数据敏感度 + 合同与业务理解 +
沟通谈判（税企）+ 底稿与报告写作 + Excel/SQL 数据处理
"""),

    ("🕒 税改·国际", """🕒 近年税改时间线 & 国际税法差异

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
一、国内近年主要变化（大致）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
2012  营改增试点（上海交通运输业、部分现代服务业）
2016  营改增全面推开，营业税退出历史舞台
2018  增值税 17%→16%、11%→10%；个税起征点提高至 5000 元/月
2019  增值税 16%→13%、10%→9%、6% 档保留；
      个税综合与分类相结合，6 项专项附加扣除实施
2020  疫情期间阶段性减免社保、增值税小规模减免
2021  契税法施行（9 月 1 日）
2022  印花税法施行（7 月 1 日）；大规模增值税留抵退税
2023  小微企业、个体工商户所得税优惠延续至 2027 年底
2024  关税法施行（12 月 1 日）；
      增值税法通过（12 月 25 日），2026 年 1 月 1 日施行
2025  增值税法配套规则落地；数电发票全面推广
2026  增值税法正式施行（1 月 1 日），税率与抵扣框架法定化

征管趋势：金税四期、以数治税、电子发票全流程、跨部门数据共享，
税务合规从「申报合规」走向「数据合规」。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
二、国际税法主要差异
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🇺🇸 美国
· 无增值税，采用州级 Sales Tax（销售税），各州税率不同
· 联邦企业所得税 21% + 州所得税
· 全球征税 + GILTI/CFC 规则，境外利润有最低税负安排
· 征管以自行申报 + 强稽查为主

🇪🇺 欧盟
· 增值税为主体，标准税率一般 17%-27%，各国自定
· 跨境 B2C 电商适用 OSS 一站式申报
· 数字服务税（DST）在多国推行
· ATAD 反避税指令、转让定价文档要求严格

🌏 全球规则
· BEPS 2.0 支柱二：全球最低企业税率 15%（2024 年起主要经济体落地）
· 支柱一：大型跨国企业利润分配新规则
· 转让定价：独立交易原则 + 主体文档/本地文档/国别报告三层文档
· 税收协定：常设机构、预提税、受益所有人、协定优惠

🇨🇳 中国 vs 国际
· 税制结构：中国以流转税（增值税/消费税）为主体；
  美国以所得税为主体；欧盟以增值税为主体
· 征管数字化：金税系统 + 数电发票，数据比对能力强
· 税收优惠：中国产业政策导向明显（高新、小微、区域优惠）
· 国际反避税：中国已落地 CFC、GAAR、转让定价同期资料、
  受控外国企业、资本弱化等规则

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
三、审计人需要跟踪的信息源
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 国家税务总局：政策文件、解读、征管公告
· 财政部：税政司、会计司
· 海关总署：关税、加工贸易
· 中国税务报 / 12366
· 四大与本土所《中国税务快讯》
· OECD：BEPS、支柱二进展
"""),
]


# ── 单页布局渲染（全部章节一页显示，正文按窗口宽度自动折行） ──
_H2_CN = re.compile(r"^[一二三四五六七八九十]+、")
_H2_NUM = re.compile(r"^\d+\.\s")
_BULLET = re.compile(r"^([·•]|\d+\)|[①-⑳]|-\s)")
_YEAR = re.compile(r"^\d{4}\s")
_EMOJI_HEAD = re.compile(
    r"^[\U0001F000-\U0001FAFF\u2600-\u27BF\U0001F1E6-\U0001F1FF]")


def _layout(text):
    """把手工换行的短行重排为可整页折行的段落。

    返回 [(style, line), ...]，style: h2 / bullet / body / sep / blank
    """
    rows, buf = [], []
    lines = text.splitlines()

    def flush():
        if buf:
            rows.append(("body", "".join(buf)))
            buf.clear()

    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            flush()
            rows.append(("blank", ""))
            continue
        if s.startswith("━"):
            flush()
            rows.append(("sep", ""))
            continue
        nxt = ""
        for j in range(i + 1, min(i + 4, len(lines))):
            if lines[j].strip():
                nxt = lines[j].strip()
                break
        prev_sep = i > 0 and lines[i - 1].strip().startswith("━")
        # 小税种章节：短标题夹在两条分隔线之间
        if prev_sep and nxt.startswith("━") and len(s) <= 24:
            flush()
            rows.append(("h2", s))
            continue
        if s.startswith("📌"):
            flush()
            rows.append(("h2", s))
            continue
        if _EMOJI_HEAD.match(s) and len(s) <= 30:
            flush()
            rows.append(("h2", s))
            continue
        if _H2_CN.match(s) or (_H2_NUM.match(s) and len(s) <= 42):
            flush()
            rows.append(("h2", s))
            continue
        if _BULLET.match(s) or _YEAR.match(s):
            flush()
            rows.append(("bullet", s))
            continue
        buf.append(s)
    flush()
    return rows


# ── 三列分栏渲染（保留页签，每页文字分三列铺满整页） ──
def _estimate_lines(entries, body_f, h2_f, col_px):
    est = []
    for style, line in entries:
        if style == "blank":
            est.append(0.45)
            continue
        if style == "sep":
            est.append(0.8)
            continue
        f = h2_f if style == "h2" else body_f
        wrapped = max(1, math.ceil(f.measure(line) / max(120, col_px)))
        est.append(wrapped * (1.3 if style == "h2" else 1.0))
    return est


def _split_columns(entries, est):
    total = sum(est)
    target = total / 3.0
    buckets = [[], [], []]
    bi, acc = 0, 0.0
    for e, n in zip(entries, est):
        if bi < 2 and acc + n > target and buckets[bi]:
            bi += 1
            acc = 0.0
            if e[0] == "blank":
                continue
        buckets[bi].append(e)
        acc += n
    return buckets


def show_tax_law_dialog(parent=None):
    """打开 🧾 税法速览弹窗（保留页签，每页三列铺满整页）。"""
    root = parent or tk._default_root
    win = tk.Toplevel(root)
    win.title("🧾 税法速览 · 审计视角")
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{int(sw * 0.94)}x{int(sh * 0.92)}+"
                 f"{int(sw * 0.03)}+{int(sh * 0.03)}")
    win.configure(bg="#ECEFF1")

    # ── 顶栏 ──
    top = tk.Frame(win, bg="#004D40")
    top.pack(fill=tk.X)
    tk.Label(top, text="🧾 税法速览 · 审计视角", bg="#004D40", fg="white",
             font=("", 15, "bold")).pack(side=tk.LEFT, padx=12, pady=6)
    tk.Button(top, text="🌐 国家税务总局", bg="white", fg="black",
              relief=tk.FLAT, cursor="hand2",
              command=lambda: webbrowser.open("http://www.chinatax.gov.cn")
              ).pack(side=tk.RIGHT, padx=6)
    tk.Button(top, text="关闭", bg="white", fg="black", relief=tk.FLAT,
              cursor="hand2", command=win.destroy).pack(side=tk.RIGHT, padx=4)

    # ── 工具条 ──
    bar = tk.Frame(win, bg="#37474F")
    bar.pack(fill=tk.X)
    size = {"v": 12}
    bg_var = tk.StringVar(value="#FFFDF7")

    nb = ttk.Notebook(win)
    nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
    tabs = []          # (title, [text1,text2,text3], entries)
    render_jobs = {}

    def _render_one(tab):
        title, texts, entries = tab
        s = size["v"]
        body_f = tkfont.Font(family="PingFang SC", size=s)
        h2_f = tkfont.Font(family="PingFang SC", size=s + 2, weight="bold")
        for t in texts:
            t.configure(bg=bg_var.get())
            t.tag_configure("h2", font=h2_f)
            t.tag_configure("body", font=body_f)
            t.tag_configure("bullet", font=body_f)
            t.tag_configure("sep", font=body_f)
        width = texts[0].winfo_width()
        if width <= 50:
            width = max(240, (win.winfo_width() - 60) // 3)
        col_px = max(180, width - 28)
        buckets = _split_columns(
            entries, _estimate_lines(entries, body_f, h2_f, col_px))
        for t, bucket in zip(texts, buckets):
            t.config(state=tk.NORMAL)
            t.delete("1.0", tk.END)
            for style, line in bucket:
                if style == "blank":
                    t.insert(tk.END, "\n")
                elif style == "sep":
                    t.insert(tk.END, "─" * 26 + "\n", "sep")
                elif style == "h2":
                    t.insert(tk.END, line + "\n", "h2")
                elif style == "bullet":
                    t.insert(tk.END, line + "\n", "bullet")
                else:
                    t.insert(tk.END, line + "\n", "body")
            t.config(state=tk.DISABLED)
            t.yview_moveto(0)

    def _render_all():
        for tab in tabs:
            _render_one(tab)

    def _schedule(tab):
        job = render_jobs.get(tab[0])
        if job:
            try:
                win.after_cancel(job)
            except Exception:
                pass
        render_jobs[tab[0]] = win.after(180, lambda: _render_one(tab))

    # ── 创建 6 个页签，每页 3 列 ──
    for title, content in SECTIONS:
        fr = tk.Frame(nb, bg=bg_var.get())
        nb.add(fr, text=title)
        texts = []
        for ci in range(3):
            if ci:
                tk.Frame(fr, width=1, bg="#CFD8DC").pack(
                    side=tk.LEFT, fill=tk.Y, pady=8)
            t = tk.Text(fr, wrap=tk.WORD, bd=0, highlightthickness=0,
                        bg=bg_var.get(), fg="#263238", padx=10, pady=10,
                        font=("PingFang SC", size["v"]), cursor="arrow",
                        selectbackground="#B2DFDB", width=1, height=1)
            t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            t.tag_configure("h2", foreground="#00695C",
                            spacing1=8, spacing3=4)
            t.tag_configure("body", foreground="#263238",
                            lmargin1=2, lmargin2=2, spacing3=5)
            t.tag_configure("bullet", foreground="#37474F",
                            lmargin1=18, lmargin2=30, spacing3=3)
            t.tag_configure("sep", foreground="#CFD8DC")
            texts.append(t)
        tabs.append((title, texts, _layout(content)))

    # 字号
    def _set_size(v):
        size["v"] = v
        _render_all()
    tk.Label(bar, text="🔤 字号:", bg="#37474F", fg="#ECEFF1",
             font=("", 10)).pack(side=tk.LEFT, padx=(10, 2))
    for s in (11, 12, 13, 15, 17):
        tk.Button(bar, text=str(s), width=3, bg="#546E7A", fg="white",
                  command=lambda v=s: _set_size(v)).pack(side=tk.LEFT, padx=1)
    # 背景
    tk.Label(bar, text="  背景:", bg="#37474F", fg="#ECEFF1").pack(
        side=tk.LEFT, padx=(8, 2))
    for c in ("#FFFDF7", "#FFFFFF", "#FFF8E1", "#E8F5E9", "#E3F2FD"):
        tk.Button(bar, bg=c, width=2, relief=tk.RAISED, bd=1,
                  command=lambda col=c: (bg_var.set(col),
                                         _render_all())).pack(
            side=tk.LEFT, padx=1)

    # 当前页复制
    def _copy_current():
        idx = nb.index(nb.select())
        _title, texts, _entries = tabs[idx]
        content = "\n\n".join(t.get("1.0", "end-1c").rstrip()
                              for t in texts)
        win.clipboard_clear()
        win.clipboard_append(content)
        win.bell()

    tk.Button(bar, text="📋 复制当前页", bg="white", fg="black",
              relief=tk.FLAT, cursor="hand2",
              command=_copy_current).pack(side=tk.RIGHT, padx=8, pady=3)

    # 切换页签 / 改变窗口大小时按实际列宽重排
    def _on_tab(_e=None):
        idx = nb.index(nb.select())
        _schedule(tabs[idx])

    def _on_cfg(e):
        if e.widget is win:
            win.after(260, _render_all)

    nb.bind("<<NotebookTabChanged>>", _on_tab)
    win.bind("<Configure>", _on_cfg)

    # ── 底栏 ──
    bottom = tk.Frame(win, bg="#ECEFF1")
    bottom.pack(fill=tk.X, padx=8, pady=3)
    tk.Label(bottom,
             text="💡 每页按三列排版，从左列向下读，再读中列、右列；字号 / 背景可调",
             bg="#ECEFF1", fg="#546E7A", font=("", 9)).pack(side=tk.LEFT)
    tk.Label(bottom,
             text="⚠️ 仅供学习与审计参考，以最新法规和主管税务机关口径为准",
             bg="#ECEFF1", fg="#C62828", font=("", 9)).pack(side=tk.LEFT,
                                                             padx=12)

    # 首屏渲染（等控件拿到实际宽度）
    win.after(120, _render_all)
