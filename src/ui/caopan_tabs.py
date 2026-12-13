"""🎯 操盘计划 — 另外 4 个 Tab（气候情绪 / 指数日走势统计 / A股祖训 / 全市场驾驶舱）

全部为静态展示，数据来自操盘计划的当日存档快照（snapshot dict），
不联网；「全市场驾驶舱」的刷新按钮由父窗口触发重算并存档。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np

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
"""


def build_climate_tab(parent, get_snap, make_canvas):
    """气候情绪图（静态图 + 计算逻辑说明）"""
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)
    fig = Figure(figsize=(12.6, 4.6), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, fr)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    help_fr = tk.LabelFrame(fr, text="📖 情绪气候分计算逻辑与打分规则",
                            bg=_PANEL, fg=_GOLD, font=("", 11, "bold"))
    help_fr.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
    txt = tk.Text(help_fr, height=9, bg=_PANEL, fg=_FG, bd=0,
                  font=("", 12), wrap="word", padx=8, pady=6)
    txt.pack(fill=tk.BOTH, expand=True)
    txt.insert("1.0", _CLIMATE_HELP)
    txt.configure(state="disabled")

    def _draw(snap):
        _setup(fig)
        gs = fig.add_gridspec(2, 1, height_ratios=[1.0, 1.5], hspace=0.35,
                              left=0.06, right=0.97, top=0.92, bottom=0.10)
        ax1 = fig.add_subplot(gs[0])
        ax2 = fig.add_subplot(gs[1])
        sent = (snap or {}).get("sent") or {}
        br = sent.get("breadth") or {}
        score = _num(br.get("score"), 50)

        # 上：0~100 温度带 + 当前指针
        _style(ax1, "当日情绪气候（温度带 + 指针）")
        ax1.set_xlim(0, 100)
        ax1.set_ylim(0, 1)
        ax1.set_yticks([])
        for lo, hi, _s, _w, _i, _p, col in _CLIMATE_ROWS:
            ax1.axvspan(lo, hi + 0.6, color=col, alpha=0.85)
        ax1.axvline(score, color=_GOLD, lw=3)
        ax1.annotate(f" 今日 {score:.0f} 分  {br.get('step', '')}",
                     xy=(score, 0.86), color=_GOLD, fontsize=12,
                     fontweight="bold", ha="left" if score < 70 else "right",
                     xytext=(8 if score < 70 else -8, 0),
                     textcoords="offset points")
        ax1.set_xlabel("情绪分 0 冰点 ───────────── 100 过热", color=_DIM,
                       fontsize=9)

        # 下：13 档气候表
        ax2.axis("off")
        ax2.set_title("情绪气候 13 档对应表（分数区间 → 季节 / 天气 / 强度 / 建议仓位）",
                      color=_FG, fontsize=11, loc="left", pad=6)
        n = len(_CLIMATE_ROWS)
        row_h = 1.0 / (n + 1)
        ax2.text(0.01, 1 - row_h * 0.5, "分数", color=_GOLD, fontsize=9,
                 fontweight="bold")
        ax2.text(0.13, 1 - row_h * 0.5, "季节", color=_GOLD, fontsize=9,
                 fontweight="bold")
        ax2.text(0.24, 1 - row_h * 0.5, "气候 / 天气", color=_GOLD, fontsize=9,
                 fontweight="bold")
        ax2.text(0.47, 1 - row_h * 0.5, "强度", color=_GOLD, fontsize=9,
                 fontweight="bold")
        ax2.text(0.56, 1 - row_h * 0.5, "建议仓位 / 操作", color=_GOLD,
                 fontsize=9, fontweight="bold")
        hit_lo = hit_hi = None
        for lo, hi, _s, _w, _i, _p, col in _CLIMATE_ROWS:
            if lo <= score <= hi:
                hit_lo, hit_hi = lo, hi
        for i, (lo, hi, season, weather, intensity, pos, col) in enumerate(
                _CLIMATE_ROWS):
            y = 1 - row_h * (i + 1.5)
            act = (hit_lo == lo and hit_hi == hi)
            ax2.add_patch(plt_rect(0.0, y - row_h * 0.4, 1.0, row_h * 0.82,
                                   col, 0.95 if act else 0.35))
            ax2.text(0.005, y, f"{lo}~{hi}", color=_FG, fontsize=8.5)
            ax2.text(0.13, y, season, color=_FG, fontsize=8.5)
            ax2.text(0.24, y, weather, color=_FG, fontsize=8.5)
            ax2.text(0.47, y, f"{intensity}", color=_GOLD, fontsize=8.5)
            ax2.text(0.56, y, pos, color=_FG if not act else _GOLD,
                     fontsize=8.5, fontweight="bold" if act else "normal")
        ax2.set_xlim(0, 1)
        ax2.set_ylim(0, 1)
        canvas.draw()

    _draw(get_snap())
    fr.figure = fig
    fr.help_text = txt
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


def build_index_stats_tab(parent, get_snap, make_canvas):
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)
    top = tk.Label(fr, text="", bg=_PANEL, fg=_GOLD, font=("", 12),
                   anchor="w", justify="left", padx=10, pady=6)
    top.pack(fill=tk.X, padx=6, pady=(4, 0))
    fig = Figure(figsize=(12.6, 5.2), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, fr)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    def _draw(snap):
        df = _kline_df(snap)
        _setup(fig)
        if df is None or len(df) < 20:
            ax = fig.add_subplot(111)
            _style(ax)
            ax.text(0.5, 0.5, "指数日线数据缺失（需先计算并存档）",
                    transform=ax.transAxes, ha="center", va="center",
                    color=_DIM, fontsize=12)
            canvas.draw()
            top.config(text="指数日走势统计：暂无数据")
            return

        close = df["close"]
        pct = close.pct_change() * 100
        ret = pct.dropna()
        up = int((ret > 0).sum()); dn = int((ret < 0).sum())
        flat = int((ret == 0).sum())
        # 连涨 / 连跌
        runs_up, runs_dn = [], []
        cu = cd = 0
        for v in ret:
            if v > 0:
                cu += 1
                if cd:
                    runs_dn.append(cd); cd = 0
            elif v < 0:
                cd += 1
                if cu:
                    runs_up.append(cu); cu = 0
            else:
                if cu:
                    runs_up.append(cu); cu = 0
                if cd:
                    runs_dn.append(cd); cd = 0
        if cu:
            runs_up.append(cu)
        if cd:
            runs_dn.append(cd)
        max_up = max(runs_up) if runs_up else 0
        max_dn = max(runs_dn) if runs_dn else 0
        cur_streak = 0
        for v in reversed(list(ret)):
            if v > 0:
                cur_streak = cur_streak + 1 if cur_streak >= 0 else 1
            elif v < 0:
                cur_streak = cur_streak - 1 if cur_streak <= 0 else -1
            else:
                break
        vol = float(ret.std()) * np.sqrt(250)
        wk = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五"}
        try:
            import pandas as pd
            wd = pd.to_datetime(df["date"]).dt.weekday
        except Exception:
            wd = np.zeros(len(df), dtype=int)
        wk_avg = {k: [] for k in wk}
        for i, w in enumerate(wd):
            if i == 0:
                continue
            wk_avg.setdefault(int(w), []).append(pct.iloc[i])
        wk_mean = [(wk.get(k, str(k)), float(np.nanmean(v)) if v else 0.0)
                   for k, v in sorted(wk_avg.items()) if k in wk]

        top.config(text=(
            f"样本 {len(df)} 个交易日（{df['date'].iloc[0]} ~ {df['date'].iloc[-1]}）   "
            f"上涨 {up} 天 / 下跌 {dn} 天 / 平盘 {flat} 天（上涨占比 "
            f"{up / max(1, up + dn) * 100:.1f}%）   平均日涨跌 "
            f"{ret.mean():+.3f}%   年化波动 {vol:.1f}%   "
            f"最大单日 +{ret.max():.2f}% / {ret.min():.2f}%   "
            f"最长连涨 {max_up} 天 / 最长连跌 {max_dn} 天   "
            f"当前{'连涨' if cur_streak > 0 else '连跌'} {abs(cur_streak)} 天"))

        gs = fig.add_gridspec(2, 2, hspace=0.42, wspace=0.18,
                              left=0.06, right=0.975, top=0.93, bottom=0.10)
        ax1 = fig.add_subplot(gs[0, 0]); _style(ax1, "① 单日涨跌幅分布")
        ax1.hist(ret, bins=30, color=_BLUE, alpha=0.75)
        ax1.axvline(0, color=_DIM, lw=0.8)
        ax1.axvline(ret.mean(), color=_GOLD, lw=1.2, ls="--")
        ax1.set_ylabel("天数", color=_DIM, fontsize=8)
        ax1.set_xlabel("日涨跌%", color=_DIM, fontsize=8)

        ax2 = fig.add_subplot(gs[0, 1]); _style(ax2, "② 连涨 / 连跌天数分布")
        keys = sorted(set(runs_up) | set(runs_dn))
        cu_c = [runs_up.count(k) for k in keys]
        cd_c = [runs_dn.count(k) for k in keys]
        x = np.arange(len(keys))
        ax2.bar(x - 0.2, cu_c, width=0.38, color=_RED, alpha=0.8, label="连涨")
        ax2.bar(x + 0.2, cd_c, width=0.38, color=_GREEN, alpha=0.8, label="连跌")
        ax2.set_xticks(x); ax2.set_xticklabels([f"{k}天" for k in keys],
                                               fontsize=8, color=_DIM)
        ax2.legend(fontsize=8, facecolor=_PANEL, edgecolor=_DIM,
                   labelcolor=_FG)

        ax3 = fig.add_subplot(gs[1, 0]); _style(ax3, "③ 星期效应（平均涨跌%）")
        names = [w for w, _ in wk_mean]
        vals = [v for _, v in wk_mean]
        ax3.bar(names, vals, color=[_RED if v >= 0 else _GREEN for v in vals],
                alpha=0.85, width=0.55)
        for i, v in enumerate(vals):
            ax3.text(i, v + (0.01 if v >= 0 else -0.03), f"{v:+.3f}",
                     ha="center", fontsize=8, color=_FG)
        ax3.axhline(0, color=_DIM, lw=0.6)

        ax4 = fig.add_subplot(gs[1, 1]); _style(ax4, "④ 指数走势 + MA5/MA20")
        tail = df.tail(120).reset_index(drop=True)
        xx = np.arange(len(tail))
        c = tail["close"]
        ax4.plot(xx, c, color=_FG, lw=1.2, label="上证")
        ax4.plot(xx, c.rolling(5).mean(), color=_ORANGE, lw=0.9, label="MA5")
        ax4.plot(xx, c.rolling(20).mean(), color=_BLUE, lw=0.9, label="MA20")
        step = max(1, len(tail) // 6)
        ax4.set_xticks(list(range(0, len(tail), step)))
        ax4.set_xticklabels([tail["date"].iloc[i][5:] for i in
                             range(0, len(tail), step)], rotation=30,
                            fontsize=8, color=_DIM)
        ax4.legend(fontsize=8, facecolor=_PANEL, edgecolor=_DIM,
                   labelcolor=_FG)
        canvas.draw()

    _draw(get_snap())
    fr.figure = fig
    fr.top_label = top
    return fr, _draw


# ══════════════════════════════════════════════════════════════
# ③ A股祖训
# ══════════════════════════════════════════════════════════════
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


def build_zuxun_tab(parent, get_snap=None, make_canvas=None):
    fr = tk.Frame(parent, bg=_BG)
    head = tk.Label(fr, text="📜 A股祖训 · 用血换来的 30 条铁律（按类别整理）",
                    bg=_PANEL, fg=_GOLD, font=("", 13, "bold"), anchor="w",
                    padx=12, pady=8)
    head.pack(fill=tk.X, padx=6, pady=(4, 0))

    body = tk.Frame(fr, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
    for i in range(3):
        body.columnconfigure(i, weight=1, uniform="z")

    txt = tk.Text(body, bg=_PANEL, fg=_FG, bd=0, font=("", 12), wrap="word",
                  padx=12, pady=8)
    sb = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set, state="normal")
    txt.grid(row=0, column=0, columnspan=3, sticky="nsew")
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
    return fr, (lambda snap: None)


# ══════════════════════════════════════════════════════════════
# ④ 全市场驾驶舱（库存秒开 + 刷新重算入档）
# ══════════════════════════════════════════════════════════════
def build_cockpit_tab(parent, get_snap, make_canvas, on_refresh,
                      get_analysis=None):
    from matplotlib.figure import Figure

    fr = tk.Frame(parent, bg=_BG)
    bar = tk.Frame(fr, bg=_PANEL)
    bar.pack(fill=tk.X, padx=6, pady=(4, 0))
    lbl = tk.Label(bar, text="🛰 全市场驾驶舱 · 先读库存秒开", bg=_PANEL,
                   fg=_GOLD, font=("", 12, "bold"))
    lbl.pack(side=tk.LEFT, padx=8, pady=6)
    state = tk.Label(bar, text="", bg=_PANEL, fg=_DIM, font=("", 10))
    state.pack(side=tk.RIGHT, padx=8)
    tk.Button(bar, text="🔄 刷新并计算入档", command=on_refresh, bg=_CARD,
              fg=_GOLD, relief="flat", font=("", 11), padx=10).pack(
        side=tk.RIGHT, padx=6, pady=4)

    kpi = tk.Frame(fr, bg=_BG)
    kpi.pack(fill=tk.X, padx=8, pady=4)
    for i in range(6):
        kpi.columnconfigure(i, weight=1, uniform="k")
    _cells = {}
    _KEYS = ["情绪气候", "涨跌家数", "涨停 / 跌停", "6060 广度", "平均乖离 z",
             "连涨 / 连跌", "奇迹日 / 冰点", "明日倾向", "建议仓位",
             "指数收盘", "最强板块", "量能"]
    for i, k in enumerate(_KEYS):
        box = tk.Frame(kpi, bg=_CARD, bd=0, highlightthickness=1,
                       highlightbackground="#30363d")
        box.grid(row=i // 6, column=i % 6, sticky="nsew", padx=3, pady=3)
        tk.Label(box, text=k, bg=_CARD, fg=_DIM, font=("", 9)).pack(
            anchor="w", padx=8, pady=(4, 0))
        v = tk.Label(box, text="—", bg=_CARD, fg=_FG,
                     font=("", 13, "bold"))
        v.pack(anchor="w", padx=8, pady=(0, 6))
        _cells[k] = v

    fig = Figure(figsize=(12.6, 2.9), dpi=96, facecolor=_BG)
    canvas = make_canvas(fig, fr)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

    def _draw(snap):
        snap = snap or {}
        sent = snap.get("sent") or {}
        br = sent.get("breadth") or {}
        pool = snap.get("pool") or []
        df = _kline_df(snap)
        ps = sorted([(str(r.get("date"))[:10], _num(r.get("above_pct")),
                      _num(r.get("avg_bias"))) for r in pool if r.get("date")])
        score = _num(br.get("score"), 50)
        ab = ps[-1][1] if ps else 0.0
        bz = 0.0
        if len(ps) >= 10:
            arr = [p[2] for p in ps[-60:]]
            mu = float(np.mean(arr)); sd = float(np.std(arr)) or 1e-6
            bz = (arr[-1] - mu) / sd
        close = pct = None
        streak = 0
        if df is not None and len(df) > 2:
            close = float(df["close"].iloc[-1])
            pct = (close / float(df["close"].iloc[-2]) - 1) * 100
            for v in reversed(df["close"].pct_change().dropna().tolist()):
                if v > 0:
                    streak = streak + 1 if streak >= 0 else 1
                elif v < 0:
                    streak = streak - 1 if streak <= 0 else -1
                else:
                    break
        sectors = snap.get("sectors") or []
        top_sec = sectors[0] if sectors else None
        amt = _num(br.get("amt"))

        _cells["情绪气候"].config(
            text=f"{score:.0f} 分 {br.get('step', '')}",
            fg=_GOLD if score >= 55 else (_CYAN if score >= 40 else _GREEN))
        _cells["涨跌家数"].config(
            text=f"{int(_num(br.get('up')))} / {int(_num(br.get('down')))}",
            fg=_RED)
        _cells["涨停 / 跌停"].config(
            text=f"{int(_num(br.get('limit_up')))} / {int(_num(br.get('limit_dn')))}",
            fg=_ORANGE)
        _cells["6060 广度"].config(text=f"{ab:.0f}%",
                                   fg=_RED if ab >= 50 else _GREEN)
        _cells["平均乖离 z"].config(text=f"{bz:+.2f}",
                                    fg=_ORANGE if abs(bz) > 1.5 else _FG)
        _cells["连涨 / 连跌"].config(
            text=(f"连涨 {streak} 天" if streak > 0 else
                  (f"连跌 {abs(streak)} 天" if streak < 0 else "—")),
            fg=_RED if streak > 0 else _GREEN)
        _cells["奇迹日 / 冰点"].config(text="—")
        _cells["明日倾向"].config(text="—")
        _cells["建议仓位"].config(text="—")
        an = (get_analysis() if get_analysis else None) or {}
        try:
            sig = an.get("sig") or {}
            if sig.get("today_miracle"):
                _cells["奇迹日 / 冰点"].config(text="奇迹日 ★", fg=_GOLD)
            elif sig.get("today_ice"):
                _cells["奇迹日 / 冰点"].config(text="冰点 ●", fg=_CYAN)
            elif (sig.get("streak") or 0) >= 3:
                _cells["奇迹日 / 冰点"].config(
                    text=f"连跌 {(sig.get('streak'))} 天", fg=_GREEN)
            else:
                _cells["奇迹日 / 冰点"].config(text="无", fg=_DIM)
            tom = an.get("tom") or {}
            if tom.get("bias"):
                _cells["明日倾向"].config(
                    text=f"{tom['bias']} {tom.get('score', 0):+.0f}",
                    fg=_RED if tom["bias"] == "偏多" else
                    (_GREEN if tom["bias"] == "偏空" else _FG))
            pos = an.get("pos") or {}
            if pos:
                _cells["建议仓位"].config(text=f"{pos.get('pct', 0)}%",
                                          fg=_GOLD)
        except Exception:
            pass
        if close is not None:
            _cells["指数收盘"].config(text=f"{close:.2f} {pct:+.2f}%",
                                      fg=_RED if pct >= 0 else _GREEN)
        if top_sec:
            _cells["最强板块"].config(
                text=f"{top_sec['name'][:6]} {top_sec['pct']:+.1f}%",
                fg=_RED if top_sec["pct"] >= 0 else _GREEN)
        _cells["量能"].config(text=f"{amt:.0f} 亿" if amt else "—")
        state.config(text=f"📦 库存 {snap.get('trade_date', '—')} · "
                          f"计算于 {str(snap.get('calc_time', ''))[5:16]}")

        _setup(fig)
        gs = fig.add_gridspec(1, 2, wspace=0.16, left=0.055, right=0.98,
                              top=0.88, bottom=0.16)
        ax1 = fig.add_subplot(gs[0, 0]); _style(ax1, "6060 广度%（近 40 日）")
        if ps:
            tail = ps[-40:]
            x = np.arange(len(tail))
            vals = [p[1] for p in tail]
            ax1.fill_between(x, 0, vals, where=np.array(vals) >= 50,
                             color=_RED, alpha=0.18)
            ax1.fill_between(x, 0, vals, where=np.array(vals) < 50,
                             color=_GREEN, alpha=0.18)
            ax1.plot(x, vals, color="#FFAB91", lw=1.3)
            ax1.axhline(50, color=_DIM, lw=0.6, ls=":")
            ax1.set_ylim(0, 100)
            step = max(1, len(tail) // 6)
            ax1.set_xticks(list(range(0, len(tail), step)))
            ax1.set_xticklabels([tail[i][0][5:] for i in
                                 range(0, len(tail), step)], rotation=30,
                                fontsize=8, color=_DIM)
        else:
            ax1.text(0.5, 0.5, "暂无 6060 数据", transform=ax1.transAxes,
                     ha="center", va="center", color=_DIM, fontsize=10)

        ax2 = fig.add_subplot(gs[0, 1]); _style(ax2, "上证指数（近 60 日）")
        if df is not None and len(df):
            tail = df.tail(60).reset_index(drop=True)
            xx = np.arange(len(tail))
            ax2.plot(xx, tail["close"], color=_FG, lw=1.2, label="上证")
            ax2.plot(xx, tail["close"].rolling(5).mean(), color=_ORANGE, lw=0.9,
                     label="MA5")
            step = max(1, len(tail) // 6)
            ax2.set_xticks(list(range(0, len(tail), step)))
            ax2.set_xticklabels([str(tail["date"].iloc[i])[5:] for i in
                                 range(0, len(tail), step)],
                                rotation=30, fontsize=8, color=_DIM)
            ax2.legend(fontsize=8, facecolor=_PANEL, edgecolor=_DIM,
                       labelcolor=_FG)
        else:
            ax2.text(0.5, 0.5, "暂无指数数据", transform=ax2.transAxes,
                     ha="center", va="center", color=_DIM, fontsize=10)
        canvas.draw()

    _draw(get_snap())
    fr.figure = fig
    fr.kpi = _cells
    fr.state_label = state
    return fr, _draw
