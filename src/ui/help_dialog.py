"""❓ 功能与术语说明弹窗

三列布局：功能地图 / 指标术语 / 操作与标签。
支持字号调节（A-/A+）与背景色切换。
由驾驶舱、烟花撒网、资金流、情绪等页签的 ❓ 按钮调用。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

_BG = "#0f1620"
_FG = "#e6edf3"

_COLS = [
    ("🧭 功能地图", "#4fc3f7", """【大盘与总览】
🗺️ 大盘分析
  · 大盘走势判断：指数趋势、关键点位、涨跌预测
  · A股综合趋势图：宽度、量能、风格
🛰 全市场驾驶舱（顶部「全」）
  · 10 项 KPI + 半小时类比 + 资金/主线/妖股
  · 六维方向盘 + 作战计划
🎆 烟花撒网（顶部「🎆烟花」）
  · 股票池 / 核心概念 / 撒网名单
  · 10 种烟花场景可切换
  · 17 种传统花型随机组合：牡丹/菊花/柳枝/
    椰树/冠菊/双环/星形/心形/蜂群/闪光/
    瀑布/花束/十字裂变/光晕/多层连爆
  · 「烟火大会」包含全部花型
  · 全屏「🎵 选曲」：10 首内置旋律 / 跟随场景 /
    随机轮换，支持导入本地歌曲（mp3/m4a/wav…），
    列表持久保存，录制时自动混入所选音乐
🌦 气候系统（工具 Tab）
  · 四季：春/夏/秋/冬，影响背景配色
  · 天气：雨/风/雷/电/雪/雾/晴
  · 变体：毛毛雨~暴雨、微风~台风/飓风/
    龙卷风/沙尘暴、远雷~连环雷、云闪~
    球状闪电、小雪~暴雪/冰雹/冻雨、
    薄雾~浓雾/霾、晴/多云/阴/彩虹/晚霞
  · 节庆：过年鞭炮/烟花大会/跨年狂欢，
    礼花升空+拖尾+多色爆裂+柳枝+灯笼；
    海滩：阳光海浪椰树海鸥
  · 🌍 场景（30 种）：高山云海/草原/大漠/林海雪原/
    瀑布/大江东去/湖光/海底/城市夜景/古镇水乡/
    江南烟雨/雪乡/星空/极光/月球荒原/太空漫游/
    火山/樱花/稻田/茶山/帆船/篝火/云海日出/
    黄昏公路/雨巷/书房/咖啡馆/荷塘/冰川/沙漠星河
  · 👤 人物入景：弹窗左侧人物像，可选
    「场景中活动」（往返漫步）或「烟花发射」
    （升空拖尾后爆裂成彩色礼花）
  · 强度滑块、环境音与配乐开关、双击全屏
  · 柔和环境音：雨/风/雪/雾均为低音量
    平滑噪声，雷声已降噪，不刺耳
  · 🎵 配乐随天气切换：
    狂风暴雨/雷暴 → 命运交响曲
    微风/小雨 → 莫斯科郊外的晚上
    雾 → 月光（贝多芬）
    晴 → 维瓦尔第《春》
    暴雪 → 铃儿响叮当；雪夜 → 摇篮曲
    晚霞 → 原创五声音阶慢板
  · 配置持久化，其他模块可 get_climate()
    读取并叠加 ClimateOverlay
🌡 情绪气候（工具 Tab）
  · 情绪周期 → 气候：≥80 过年鞭炮、
    ≥66 海滩度假、≥58 晴、≥44 微风；
    转弱大风/小雨；冰点雷暴/闪电/
    龙卷风/暴雪
  · 情绪分、涨跌家数、宽广度、量能增减
    共同决定气候等级与强度
  · 自动带声音、闪电白光，直观预警风险
  · 🎵 配乐随情绪气候切换，可单独关闭
  · 🖥 全屏：双击画面或按钮切换，Esc 退出
  · 🗺 对应表：13 档情绪分 → 季节/天气或场景/
    变体/强度/配乐（含节庆烟花），系统初始自动
    生成，可逐档人工修改或一键恢复默认
  · 🎬 录制：点「🎬」弹参数窗（分辨率/
    清晰度/帧率/时长/保存位置），之后沿用上次；
    ⚙ 可改参数，点一下开始、再点停止，
    自动混入当前气候环境音
  · 💟 表情：录制画面保存为微信表情，
    可选 GIF/PNG/MP4、时长、尺寸、方形裁剪、
    保存目录；取景支持「跟随人物」自动跟拍、
    「画面居中」或「整幅画面」；录制时设置窗
    自动隐藏；完成可打开文件夹或启动微信发送
  · ⚙ 集成设置：见盘/指数日走势/一目均衡/
    ENE/Martin 可设 常开 / 常关 / 临时开

【板块与资金】
📅 财经日历
  · 事件日历、主题催化、历史阶段涨幅
  · 命中个股打 📅 标签
🏛 大基金
  · 大基金一二三期、社保、公募险资
  · 牛散（葛卫东/赵建平/林园）
  · 产业政策方向、持仓与资金异常
💰 资金流
  · 南向净买、融资余额、开户数说明
  · 净流入前10 / 成交额前10 + 原因

【情绪与选股】
🌡 情绪
  · 情绪分、周期、散户亏钱指数
  · 半小时类比预判 vs 今日实际
  · 右侧驾驶舱方向盘：情绪/广度/赚钱/
    涨停/资金/外围 六维 + 仓位建议
  · 领涨梯队、外围恒指、政策舆情
🐉 妖股 / 🧭 主线
  · 全市场扫描、连板/换手/资金评分
  · 打开先显示上次存档，再实时刷新
  · 画像：龙头/中军/跟风 + 评分 + 强弱
  · 游资偏好：赵老哥/章盟主/佛山系等
  · 双击 → 近7日妖股 + K线 + 情绪气候
    （气候可打开/录像/循环，随强弱变化；
     录像同样弹参数窗并沿用上次设置）
  · 多标签联动、双击打开个股
🐎 逆势黑马（工具 Tab）
  · 保存沪指历史大跌日（可调 -1%~-3% 阈值）
  · 大跌日海选：逆势上涨 + 量比/成交量放大
    + 同板块 ≥2 只联动 + 30 日线走平/多头
  · 回溯 D+1/D+3/D+5 收益、5 日最高/回撤、
    胜率与命中率，验证选股准确性
  · 双击候选看日K线
📊 K线 / 一目均衡
  · 日K + ENE + KDJ/MACD/RSI/缠论
  · 一目均衡 12 项附图、6060 乖离广度
🎯 游资K（Row3）
  · 25 种游资/席位模式：股天乐/赵老哥/
    章盟主/作手新一/炒股养家/佛山无影脚/
    乔帮主/小鳄鱼/北京炒家/退学炒股/方新侠/
    孙哥(古北路)/陈小群/利弗莫尔/瑞鹤仙/
    温州帮/成都系/苏州帮/涅槃重升/著名刺客/
    呼家楼/张素芬/拉萨天团/北向资金/机构席位
  · 每个模式独立主图叠加 + 副图指标：
    副图随模式切换（成交量/MACD/RSI/KDJ/
    乖离/量比/连板高度/ATR）
  · 图上右上角显示模式徽标与核心规则
  · 最右常驻「📰 个股资讯」：本地新闻
    双击打开原文；妖股/主线股自动变为
    「🧩 选股逻辑」并显示彩色标签
  · 图上方三个页签：📈 K线 / 📚 游资文档 /
    🧠 关联Skill
  · 📚 游资文档：该游资已导入的全部文档，
    双击查看原文
  · 🧠 关联Skill：该游资已提取的 Skill，
    点选后可用「文本 / 图形化」查看，
    文本或图形化双击可全屏显示并 A-/A+ 字调
  · ▲买 ▼卖 ★涨停 ◆一字，主图关键位
  · 右侧手册下方内嵌本地 Skill 思维导图
    （龙头技能/席位手册/牛散/情绪周期），
    双击放大为完整导图，可滚动查看
  · 标的列表最上方自动置顶当日主线
    前 10 与妖股前 10，直接选中即可看
  · 选中妖股/主线个股时，右侧新增
    「🧩 选股逻辑」面板：入选原因、
    板块、逻辑库记录 + 相关新闻，
    双击新闻可打开原文链接；
    同时以彩色标签显示 📅财经日历 /
    🏛大基金 / 🏦机构 / 🧑牛散 /
    📜政策 / 💰资金流
  · 导图弹窗带 🤖 AI 解读：结合当前标的
    讲解逻辑、环境、买卖点与操作建议
  · ❓：专属说明弹窗，左侧切换模式、
    右侧看精髓/指标/公式，支持字调与配色

【资讯与学习】
📡 RSS：同花顺7x24/财联社/韭研/猫笔刀
📖 见文：市场阅读与研报聚合
📚 书籍/学习：导入、OCR、Skill、题库
💼 仓位 / 交易：仓位建议与交易记录"""),
    ("📊 指标与术语", "#ffd54f", """【市场温度】
六维加权 0~100：
  30% 情绪分 + 20% 广度 + 20% 赚钱效应
+ 15% 资金面 + 10% 涨停质量 + 5% 动量
分档：≥75 进攻 / 62~75 偏多 / 48~62 均衡
      / 35~48 防守 / <35 冰点

【情绪分】
50 + (上涨占比-0.5)×80
 + min(15, 涨停/2) - min(15, 跌停)

【情绪周期】
<25 冰点 / <40 退潮末期·修复初期
<55 分歧 / <70 修复·发酵
<85 高潮 / ≥85 过热

【广度】
上涨家数 ÷ 全市场家数 ×100%
上涨占比 <35% 视为广度过弱。

【赚钱效应】
50 + 18×中位涨跌幅
 + 2×(强势股%-弱势股%)
强势：涨幅≥5%；弱势：跌幅≤-5%。

【资金面】
50 + 0.15×前十净流入
 + 0.05×南向净买 + 0.03×融资20日变化

【涨停质量】
50 + (涨停-跌停)/(涨停+跌停)×30
 + (25%-炸板率)×40

【炸板率 / 封板率】
炸板率 = 炸板数/(涨停数+炸板数)
封板率 = 涨停数/(涨停数+炸板数)
炸板率 >35% 说明封板质量差。

【散户亏钱指数】
下跌占比×60 + 跌幅<-5%占比×400
数值越高，散户亏钱效应越强。

【连板高度 / 2板以上】
连板高度 = 当日最高连板数
2板以上 = 连板数≥2 的个股数量
用于判断情绪周期与接力强度。

【南向净买 / 融资余额】
南向：内地经港股通流入香港的净买额。
融资余额：沪市杠杆资金余额及20日变化。
北向买卖额自2024-08停止披露，已用南向替代。

【半小时类比】
用历史相似日同时段路径，推算今日剩余时段：
· Q25~Q75：预期收盘区间
· 中位：最可能收盘涨幅
· 上涨概率 / 形态匹配度
· 最高/最低时段及概率

【妖股分】
连板数×12 + 封单/流通市值×400
 + 换手/10×4 + 未炸板加分
用于涨停池内排序，非投资建议。

【游资K副图指标】
量比 = 当日量 ÷ 5日均量，>1.5 为放量
连板高度 = 连续涨停天数
BIAS6 = (收盘-MA6)/MA6×100
  < -6 超跌 / > +8 超买
ATR14 = 14日真实波幅均值（波动）
平台高 = 20/60 日最高价（关键点）
RSI6 <30 超卖 / >70 超买
KDJ >80 超买 / <20 超卖"""),
    ("🎮 操作与标签", "#ff8a65", """【字体与显示】
· 顶部「A- / 字调 +3 / A+」调整字号
· 表格行高、图表随字号同步
· 深色表格无白底，红涨绿跌
· 同一涨跌方向再按个股名区分色阶
· 烟花可切换 10 种场景或关闭

【双击操作】
· 双击个股 → 一目均衡图（带附图）
· 双击妖股表「标签」列：
  📅 → 财经日历股弹窗
  🏛 → 大基金弹窗
  其它 → K线弹窗
· 双击大盘/板块图 → 放大

【标签含义】
📅 财经日历命中
🏛 大基金/机构/牛散/政策
💰 资金流净流入榜
🌡 情绪强势股
🐉 妖股/连板
🧭 主线板块个股
多标签可同时显示。

【刷新与自动化】
· 🔄 重新扫描：重新抓取全市场数据
· ⏱ 自动：烟花撒网每 60 秒刷新
· 🎇 效果：切换烟花场景/关闭
· 🏙 城市：上海/香港/纽约/东京/巴黎/伦敦/
  迪拜/悉尼/北京/新加坡/随机，程序化城市剪影
· 👁 股票：显示/隐藏股票节点与文字标签
· 🔊 声音：开启/静音烟花音效
· 🎵 音乐：开启/关闭场景配乐
  春节喜庆 / 婚礼进行曲 / 生日歌 /
  圣诞 Jingle Bells / 元旦·友谊地久天长 /
  中秋 / 国庆 / 星空 / 跨年，切换场景自动换曲
· 🎬 录制：点一下立即开始，再点一下停止
  首次使用选择分辨率/清晰度/帧率/时长/位置，
  之后沿用上次参数；点 ⚙ 可修改参数
  默认文件名带时间戳，不会覆盖旧视频
  录制中不切换场景与配乐，画面更稳定
  自动混入烟花音效与背景音乐
· 🖥 全屏烟花：只留满屏烟花
  · 全屏时撒网窗口自动隐藏，返回后恢复
  · 同一时间只保留一个烟花窗口
  · 控制条默认收起，点右上角固定「☰」展开，
    再点「☰」或「✕ 收起」隐藏，按钮位置固定
  · 🔁 循环：每 10/20/30/60 秒切换场景
  · 🎆 同放：多种场景同时爆裂，更热闹
  · 🎲 随机音乐：自动轮换配乐
  · 🎬 录制：全屏内直接录制（参数同撒网）
  · ↔ 返回 / Esc 回到撒网界面
· 驾驶舱扫描约 20~30 秒，请勿重复点击

【观盘顺序建议】
1. 看驾驶舱温度与仓位建议
2. 看情绪周期与涨停/炸板率
3. 看主线板块与资金净流入
4. 看妖股连板高度与封单
5. 个股双击看K线/一目均衡
6. 按作战计划执行并设好减仓条件

【数据限制】
· 北向净买额停披露 → 使用南向
· 东财部分接口限流 → 自动降级
· 开户数仅更新至 2023-08
· 大单榜受限时以成交额替代

【风险提示】
本工具所有评分、温度、仓位建议均为
规则化参考，不构成投资建议。
市场有风险，决策需独立判断。"""),
]

_PRESETS = (
    ("暗夜", "#0f1620", "#e6edf3"),
    ("深蓝", "#0b1220", "#cfe3ff"),
    ("纯黑", "#000000", "#e0e0e0"),
    ("米色", "#f7f3e8", "#263238"),
)


def show_help_dialog(parent):
    win = tk.Toplevel(parent)
    win.title("❓ 功能与术语说明 — DEEPSEA")
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1500x900")
    state = {"size": 17, "preset": 0}
    win.configure(bg=_BG)

    bar = tk.Frame(win, bg=_BG)
    bar.pack(fill=tk.X, padx=8, pady=6)
    tk.Label(bar, text="❓ 功能与术语", bg=_BG, fg="#ffd54f",
             font=("", 18, "bold")).pack(side=tk.LEFT, padx=6)

    ttk.Button(bar, text="关闭", command=win.destroy).pack(
        side=tk.RIGHT, padx=4)
    size_lbl = tk.Label(bar, text=str(state["size"]), bg=_BG, fg="#ffd54f",
                        font=("", 13, "bold"), width=3)
    size_lbl.pack(side=tk.RIGHT, padx=2)

    texts = []
    labels = []
    frames = []

    def apply_font(d):
        state["size"] = max(11, min(30, state["size"] + d))
        size_lbl.config(text=str(state["size"]))
        for t in texts:
            t.configure(font=("PingFang SC", state["size"]))
            t.tag_configure("h", font=("PingFang SC", state["size"], "bold"))
        for lb in labels:
            lb.configure(font=("", state["size"] - 2, "bold"))

    tk.Button(bar, text="A-", bg="#37474f", fg="white",
              font=("", 13, "bold"), relief=tk.FLAT, width=3,
              command=lambda: apply_font(-1)).pack(side=tk.RIGHT, padx=2)
    tk.Button(bar, text="A+", bg="#37474f", fg="white",
              font=("", 13, "bold"), relief=tk.FLAT, width=3,
              command=lambda: apply_font(1)).pack(side=tk.RIGHT, padx=2)

    tk.Label(bar, text="背景", bg=_BG, fg="#8b949e",
             font=("", 12)).pack(side=tk.RIGHT, padx=(12, 2))
    bg_var = tk.StringVar(value=_PRESETS[0][0])

    def apply_bg(*_):
        idx = [p[0] for p in _PRESETS].index(bg_var.get())
        state["preset"] = idx
        bg, fg = _PRESETS[idx][1], _PRESETS[idx][2]
        win.configure(bg=bg)
        bar.configure(bg=bg)
        for w in bar.winfo_children():
            try:
                if isinstance(w, tk.Label):
                    w.configure(bg=bg)
            except Exception:
                pass
        for f in frames:
            f.configure(bg=bg)
        for lb in labels:
            lb.configure(bg=bg)
        for t in texts:
            t.configure(bg=bg, fg=fg, insertbackground=fg)

    cb = ttk.Combobox(bar, textvariable=bg_var, state="readonly", width=6,
                      values=[p[0] for p in _PRESETS])
    cb.pack(side=tk.RIGHT, padx=2)
    cb.bind("<<ComboboxSelected>>", apply_bg)

    body = tk.Frame(win, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
    for i, (title, color, content) in enumerate(_COLS):
        f = tk.Frame(body, bg=_BG)
        f.grid(row=0, column=i, sticky="nsew", padx=4)
        body.columnconfigure(i, weight=1)
        lb = tk.Label(f, text=title, bg=_BG, fg=color,
                      font=("", 15, "bold"), anchor="w")
        lb.pack(fill=tk.X, pady=(0, 4))
        labels.append(lb)
        box = tk.Text(f, wrap=tk.WORD, bd=0, highlightthickness=0,
                      font=("PingFang SC", state["size"]),
                      bg=_BG, fg=_FG, insertbackground=_FG,
                      padx=8, pady=6, spacing1=2, spacing3=2)
        vs = ttk.Scrollbar(f, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=vs.set)
        box.tag_configure("h", foreground=color,
                          font=("PingFang SC", state["size"], "bold"))
        for line in content.split("\n"):
            tag = "h" if line.startswith("【") else ()
            box.insert("end", line + "\n", tag)
        box.config(state=tk.DISABLED)
        box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vs.pack(side=tk.RIGHT, fill=tk.Y)
        texts.append(box)
        frames.append(f)

    win.bind("<Escape>", lambda e: win.destroy())
    apply_bg()
    return win