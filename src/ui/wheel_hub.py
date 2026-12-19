"""🎛 方向盘总控台 — 仓位 / 指数 / 国家队 三个方向盘 Tab + 分析解释

主界面点「🎛 方向盘」打开：
  · 上方 Notebook：🎡 仓位方向盘 / 🎡 指数走势方向盘 / 🏎 国家队方向盘
    （全部内嵌，各自保留背景场景、主题、字号、🎬 录像、💟 表情包、🎵 音乐）
  · 下方统一「🧠 分析解释」框：输出该方向盘的数据、结论、大盘情绪周期，
    并给出三方共振的综合研判
  · 名词用【】标注：点「❓ 名词解释」看全部，或双击文本里的【术语】看单条
  · A- / A+ 调节解析框字体

打包口径：仓位方向盘优先取「操盘计划·仓位」的真实情绪温度（caopan_tabs 注册的
provider）；未打开过操盘计划时降级为上证日线代理口径并在文本里注明。
"""

from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk

try:
    from ui import position_wheel as _PW
    from ui import index_wheel as _IW
    from ui import national_wheel as _NW
    from ui import caopan_tabs as _CT
except Exception:                     # pragma: no cover
    from src.ui import position_wheel as _PW
    from src.ui import index_wheel as _IW
    from src.ui import national_wheel as _NW
    from src.ui import caopan_tabs as _CT

_BG = "#0f172a"
_PANEL = "#111c2e"
_FG = "#e6edf3"
_DIM = "#8b98a5"
_GOLD = "#f2c14e"


# ══════════════════════════════════════════════════════════════
# 名词解释（双击文本里的【术语】或点「❓ 名词解释」查看）
# ══════════════════════════════════════════════════════════════
GLOSSARY = [
    ("情绪温度", "把涨跌家数、涨停/跌停、量能、连板高度等合成 0~100 的冷热分。"
                 "≥66 高位（过热/高潮）、34~66 中位（发酵/修复）、≤34 低位（冰点）。"),
    ("情绪周期", "冰点 → 修复 → 发酵 → 高潮 → 过热 → 退潮 的循环。"
                 "冰点人人亏钱、易反转；高潮人人赚钱、要出货。"),
    ("建议仓位", "由情绪温度 + 6060 广度 + 日涨跌推出来的总仓位档位（0~90%），"
                 "是纪律参考，不是预测。"),
    ("6060 广度", "6060 只个股里上涨家数占比，代理市场广度（赚钱效应）。"),
    ("赚钱效应", "上涨家数占比越高、涨幅中位数越大，说明大家越容易赚钱；"
                 "极高=高潮要跑，极低=冰点可试。"),
    ("上下山路", "以指数收盘 vs 20 日均线判定：站上=上山（多头段），跌破=下山（空头段）。"),
    ("高位/低位", "同一段路里的位置：情绪温度 ≥66 为高位、≤34 为低位、其余中位。"),
    ("油门", "把买/卖信号累加成 0~100 的推进力度。指数方向盘里=做多力度，"
             "国家队方向盘里=加仓力度。"),
    ("猜高", "类比日均值路径的推断最高点时段：这个 30 分钟最容易出全天高点。"),
    ("猜低", "类比日均值路径的推断最低点时段：这个 30 分钟最容易出全天低点。"),
    ("类比匹配度", "今天的 30 分钟走势与历史最相似交易日的相似度（越高越像）。"),
    ("类比日均线", "挑出的历史相似日路径的平均走势，作为当日“正常路径”参照。"),
    ("买点/卖点", "当日分时上穿/下穿类比日均线的时刻：▲买=上穿（加仓），"
                  "▼卖=下穿（减仓/刹车）。"),
    ("量比", "当前分钟成交额 / 过去 5 日同一时刻均量。≥2 疑似放量，"
             "≥3 且成交额≥10 亿为强信号。"),
    ("尾盘占比", "14:40 之后成交额占全天比重；越高越可能是尾盘出手（拉尾盘/护盘）。"),
    ("份额申赎", "沪市官方 ETF 份额日变动（亿份）。增加=净申购（资金借道宽基买入），"
                "减少=净赎回（撤退）。T+1 公布，是“国家队是否真买”的硬证据。"),
    ("国家队", "以中央汇金/证金等为代表的宽基 ETF 大额申购行为；"
               "这里用宽基放量 + 份额变化代理。"),
    ("强信号", "量比 ≥3 且成交额 ≥10 亿，盘中放量最猛的宽基，最可能是出手标的。"),
    ("服务区", "方向盘打到最左（清仓/减仓到位）时的休息状态：咖啡、雪茄、美食，"
               "等下一次机会再上路。"),
    ("三方共振", "仓位（情绪周期）、指数（类比买卖点）、国家队（申赎/放量）"
                 "三个方向盘方向一致时，胜率最高；背离时降低仓位。"),
]
_GLOSS = dict(GLOSSARY)


# ══════════════════════════════════════════════════════════════
# 数据：情绪周期判断 / 综合研判
# ══════════════════════════════════════════════════════════════
def _cycle_of_temp(temp):
    if temp is None:
        return "—"
    if temp >= 82:
        return "🔥 过热（人人赚钱到极点 → 兑现，不接最后一棒）"
    if temp >= 66:
        return "🤑 高潮（赚钱效应强 → 持有但别追高，逐步兑现）"
    if temp >= 48:
        return "🙂 发酵（赚钱回升 → 可顺势，回踩加仓）"
    if temp >= 34:
        return "🌤 修复（多空拉锯 → 轻仓试错，等放量确认）"
    return "😱 冰点（人人亏钱 → 左侧分批，等反转信号）"


def _proxy_position_rows():
    """未打开操盘计划时的降级口径：上证日线 → 代理情绪温度"""
    try:
        from ui.tab_index_pattern import fetch_kline
    except Exception:
        from src.ui.tab_index_pattern import fetch_kline
    try:
        df = fetch_kline("000001", "index", days=120)
    except Exception:
        return []
    closes = [float(x) for x in df["close"].tolist()]
    dates = [str(x)[:10] for x in df["date"].tolist()]
    rows = []
    for i in range(1, len(closes)):
        pct = (closes[i] / closes[i - 1] - 1) * 100
        seg = closes[max(0, i - 19):i + 1]
        ma20 = sum(seg) / len(seg)
        dev = (closes[i] / ma20 - 1) * 100
        temp = max(0.0, min(100.0, 50 + 8 * pct + 6 * dev))
        ab = max(0.0, min(100.0, 50 + 12 * pct))
        rows.append({"date": dates[i], "temp": round(temp, 1),
                     "ab": round(ab, 1), "close": closes[i],
                     "pct": round(max(0.0, min(90.0, temp * 0.8)), 0),
                     "events": ["代理口径"]})
    return rows[-60:]


def _score_of(kind, payload):
    """三方共振打分：+1 偏多 / 0 中性 / -1 偏空"""
    if not payload:
        return 0
    f = payload.get("facts") or {}
    if kind == "pos":
        t = f.get("temp")
        if t is None:
            return 0
        return 1 if t >= 55 else (-1 if t <= 40 else 0)
    if kind == "idx":
        t = f.get("thr")
        s = 1 if (t or 0) >= 60 else (-1 if (t or 0) <= 40 else 0)
        if f.get("act") == "卖":
            s -= 1
        elif f.get("act") == "买":
            s += 1
        return max(-1, min(1, s))
    if kind == "nat":
        ph = f.get("phase")
        return 1 if ph == "attack" else (-1 if ph == "retreat" else 0)
    return 0


def _verdict(total):
    if total >= 2:
        return "✅ 三方共振偏多 → 持有 / 回踩加仓，跌破买点再降"
    if total == 1:
        return "🟡 两多一空 → 持有为主，出现卖点先减一半"
    if total == 0:
        return "⚪ 多空均衡 → 半仓观察，等方向选择"
    if total == -1:
        return "🟠 两空一多 → 降仓防守，只做强势反抽"
    return "⛔ 三方共振偏空 → 减仓避险，等冰点反转信号"


# ══════════════════════════════════════════════════════════════
# 主窗口
# ══════════════════════════════════════════════════════════════
def open_wheel_hub(parent, code="000001", name="上证指数", kind="index"):
    """方向盘总控台（三个方向盘 Tab + 分析解释框）"""
    top = tk.Toplevel(parent)
    top.title("🎛 方向盘总控台 · 仓位 / 指数 / 国家队")
    try:
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"{min(1460, max(1180, int(sw * 0.95)))}x"
                     f"{min(1020, max(880, int(sh * 0.94)))}")
        top.minsize(1120, 860)
    except Exception:
        pass
    try:
        top.transient(parent)
    except Exception:
        pass
    try:
        top.configure(bg=_BG)
    except Exception:
        pass

    S = {"pos": None, "idx": None, "nat": None, "tab": "main", "fs": 12,
         "proxy": False}

    # ── 顶栏 ──
    bar = tk.Frame(top, bg=_PANEL)
    bar.pack(fill=tk.X)
    tk.Label(bar, text="🎛 方向盘总控台", bg=_PANEL, fg=_GOLD,
             font=("", 16, "bold")).pack(side=tk.LEFT, padx=12, pady=8)
    tk.Label(bar, text="仓位 / 指数 / 国家队 · 下方可看结论与情绪周期",
             bg=_PANEL, fg=_DIM, font=("", 10)).pack(side=tk.LEFT, padx=4)

    btn_close = tk.Button(bar, text="关闭", bg=_PANEL, fg=_FG,
                          relief="flat", font=("", 11), padx=14,
                          activebackground=_PANEL)
    btn_close.pack(side=tk.RIGHT, padx=(4, 10), pady=6)
    btn_fs_up = tk.Button(bar, text="A+", relief="flat", bg=_PANEL, fg=_FG,
                          font=("", 11, "bold"), padx=8)
    btn_fs_up.pack(side=tk.RIGHT, padx=2, pady=6)
    lb_fs = tk.Label(bar, text=str(S["fs"]), bg=_PANEL, fg=_DIM,
                     font=("", 10, "bold"))
    lb_fs.pack(side=tk.RIGHT, padx=2)
    btn_fs_dn = tk.Button(bar, text="A-", relief="flat", bg=_PANEL, fg=_FG,
                          font=("", 11, "bold"), padx=8)
    btn_fs_dn.pack(side=tk.RIGHT, padx=2, pady=6)
    tk.Button(bar, text="❓ 名词解释", relief="flat", bg="#1e3a5f", fg="#7dd3fc",
              font=("", 11, "bold"), padx=10,
              command=lambda: _show_glossary()).pack(side=tk.RIGHT, padx=(14, 2),
                                                     pady=6)

    # ── Notebook：三个方向盘 ──
    # 注意 pack 顺序：先 pack 底部解析框，再 pack Notebook（expand），
    # 否则窗口偏小时解析框会被挤到窗口外 → 「综合判断看不到」。
    holder = tk.Frame(top, bg=_BG)
    nb = ttk.Notebook(holder)
    nb.pack(fill=tk.BOTH, expand=True)

    f_pos = tk.Frame(nb, bg="#e8f2fc")
    f_idx = tk.Frame(nb, bg="#e8f2fc")
    f_nat = tk.Frame(nb, bg="#e8f2fc")
    f_main = tk.Frame(nb, bg="#0b1220")
    f_ene = tk.Frame(nb, bg="#0b1220")
    f_quant = tk.Frame(nb, bg="#0b1220")
    nb.add(f_main, text="  🎡 全市场驾驶舱  ")
    nb.add(f_pos, text="  🎡 仓位方向盘  ")
    nb.add(f_idx, text="  🎡 指数走势方向盘  ")
    nb.add(f_nat, text="  🏎 国家队方向盘  ")
    nb.add(f_ene, text="  📐 ENE 方向盘  ")
    nb.add(f_quant, text="  📚 量化方向盘  ")
    _KEYS = ("main", "pos", "idx", "nat", "ene", "quant")
    _STEER = {}

    # ── 分析解释框（先 pack 到底部，保证永远可见） ──
    ana = tk.Frame(top, bg=_BG)
    ana.pack(side=tk.BOTTOM, fill=tk.X, padx=6, pady=(4, 6))
    head2 = tk.Frame(ana, bg=_BG)
    head2.pack(fill=tk.X)
    tk.Label(head2, text="🧠 分析解释 · 数据 / 结论 / 情绪周期 / 综合研判",
             bg=_BG, fg=_GOLD, font=("", 11, "bold")).pack(side=tk.LEFT)
    tk.Label(head2, text="（双击带【】的名词可看解释）", bg=_BG, fg=_DIM,
             font=("", 9)).pack(side=tk.LEFT, padx=8)
    lb_state = tk.Label(head2, text="", bg=_BG, fg=_DIM, font=("", 9))
    lb_state.pack(side=tk.RIGHT)

    def _open_verdict():
        """🌏 综合研判弹窗：三个方向盘逐条打分 + 结论 + 操作建议"""
        w = tk.Toplevel(top)
        w.title("🌏 综合研判 · 仓位 / 指数 / 国家队")
        try:
            w.geometry("760x560")
            w.transient(top)
        except Exception:
            pass
        try:
            w.configure(bg=_BG)
        except Exception:
            pass
        tk.Label(w, text="🌏 三方共振 · 综合研判", bg=_BG, fg=_GOLD,
                 font=("", 16, "bold")).pack(anchor="w", padx=14, pady=10)
        body = tk.Text(w, wrap="word", bg="#0b1220", fg=_FG, relief="flat",
                       padx=12, pady=10, font=("", 12))
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))
        body.tag_configure("h", foreground=_GOLD, font=("", 14, "bold"))
        body.tag_configure("k", foreground="#7dd3fc")
        body.tag_configure("ok", foreground="#86efac")
        body.tag_configure("bad", foreground="#fca5a5")
        body.tag_configure("dim", foreground=_DIM)
        names = {"pos": "🎡 仓位方向盘", "idx": "🎡 指数走势方向盘",
                 "nat": "🏎 国家队方向盘"}
        lines = []
        total = 0
        for k in ("pos", "idx", "nat"):
            p = S.get(k) or {}
            f = p.get("facts") or {}
            sc = _score_of(k, p)
            total += sc
            mark = "✅ 偏多" if sc > 0 else ("⛔ 偏空" if sc < 0 else "⚪ 中性")
            lines.append((names[k], mark, sc, p.get("kpis") or f))
        body.insert("end", "① 逐项打分\n", "h")
        for nm, mark, sc, kp in lines:
            body.insert("end", f"  {nm}：", "k")
            body.insert("end", f"{mark}（{sc:+d}）\n",
                        "ok" if sc > 0 else ("bad" if sc < 0 else "dim"))
            if kp:
                body.insert("end", "      " + "　".join(
                    f"{k}={v}" for k, v in (kp.items() if isinstance(kp, dict)
                                            else kp)) + "\n", "dim")
        body.insert("end", "\n② 综合结论\n", "h")
        body.insert("end", "  " + _verdict(total) + "\n",
                    "ok" if total > 0 else ("bad" if total < 0 else "k"))
        body.insert("end", f"  合计得分 {total:+d}（≥2 共振偏多 / ≤-2 共振偏空）\n",
                    "dim")
        body.insert("end", "\n③ 操作建议\n", "h")
        tips = ("  仓位方向盘：按情绪温度对应 13 档仓位，冰点 ≤28 试错、过热 ≥78 兑现\n"
                "  指数方向盘：类比匹配度高时，猜高/猜低时段做 T，买点加油门、卖点刹车\n"
                "  国家队方向盘：宽基净申购=战车向前，净赎回=🚨 降仓避险\n")
        body.insert("end", tips, "dim")
        body.configure(state="disabled")
        tk.Button(w, text="关闭", command=w.destroy, bg="#1e3a5f", fg=_FG,
                  relief="flat", font=("", 11, "bold"), padx=18,
                  pady=4).pack(pady=(0, 10))

    def _toggle_ana():
        """显示 / 隐藏「综合研判分析」区（收起后驾驶舱占满窗口）"""
        try:
            if txt_fr.winfo_ismapped():
                txt_fr.pack_forget()
                btn_tg.configure(text="▲ 展开分析")
            else:
                txt_fr.pack(fill=tk.X, pady=(2, 0))
                btn_tg.configure(text="▼ 收起分析")
        except Exception:
            pass

    tk.Button(head2, text="🌏 综合研判", relief="flat", bg="#1e3a5f",
              fg="#7dd3fc", font=("", 10, "bold"), padx=10,
              command=_open_verdict).pack(side=tk.RIGHT, padx=6)
    btn_tg = tk.Button(head2, text="▼ 收起分析", relief="flat", bg="#1e3a5f",
                       fg=_FG, font=("", 10, "bold"), padx=10,
                       command=_toggle_ana)
    btn_tg.pack(side=tk.RIGHT, padx=6)
    txt_fr = tk.Frame(ana, bg=_BG)
    txt_fr.pack(fill=tk.X, pady=(2, 0))
    txt = tk.Text(txt_fr, height=8, wrap="word", bg="#0b1220", fg=_FG,
                  insertbackground=_FG, relief="flat", padx=10, pady=8,
                  font=("", S["fs"]))
    sb = tk.Scrollbar(txt_fr, command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    txt.pack(side=tk.LEFT, fill=tk.X, expand=True)
    # 解析框建好后再 pack Notebook —— 保证底部解析区永远可见
    holder.pack(fill=tk.BOTH, expand=True, padx=6, pady=(4, 0))
    # 点「🌏 三方共振 / 综合研判」文字也打开弹窗
    txt.tag_bind("h2", "<Button-1>", lambda e: _open_verdict())
    txt.configure(cursor="arrow")
    txt.tag_configure("h1", foreground=_GOLD, font=("", S["fs"] + 2, "bold"))
    txt.tag_configure("h2", foreground="#7dd3fc", font=("", S["fs"] + 1, "bold"))
    txt.tag_configure("kv", foreground=_FG)
    txt.tag_configure("term", foreground="#fbbf24")
    txt.tag_configure("concl", foreground="#86efac")
    txt.tag_configure("warn", foreground="#fca5a5")
    txt.tag_configure("dim", foreground=_DIM)

    # ══════════════════════════════════════════════════════════
    # 解析框渲染
    # ══════════════════════════════════════════════════════════
    def _kpis_line(payload):
        return "　".join(f"【{k}】{v}" for k, v in (payload.get("kpis") or []))

    def _write_block(key):
        p, i, n = S["pos"], S["idx"], S["nat"]
        _heads = {
            "pos": ("🎡 仓位方向盘 · 情绪周期与仓位", p),
            "idx": ("🎡 指数走势方向盘 · 类比日内高低点", i),
            "nat": ("🏎 国家队方向盘 · 宽基申赎与警报", n),
            "main": ("🎡 全市场驾驶舱方向盘 · 油门 / 刹车 / 路况", None),
            "ene": ("📐 ENE 方向盘 · 低位车流", None),
            "quant": ("📚 量化方向盘 · 广度 / 量能 / 风格", None),
        }
        head = _heads.get(key) or _heads["pos"]
        txt.delete("1.0", "end")
        txt.insert("end", head[0] + "\n", "h1")
        payload = head[1]
        if key in ("main", "ene", "quant"):
            ov = _STEER.get(key)
            if ov is None:
                txt.insert("end", "\n⏳ 正在打开驾驶舱…\n", "dim")
                return
            try:
                badge = str(ov.badge.cget("text") or "")
            except Exception:
                badge = ""
            txt.insert("end", (badge or "—") + "\n", "h2")
            txt.insert("end", "─" * 46 + "\n", "dim")
            try:
                info = str(ov.info.get("1.0", "end")).strip()
            except Exception:
                info = ""
            if info:
                txt.insert("end", info + "\n", "kv")
            txt.insert("end", "\n【说明】", "term")
            txt.insert("end",
                       {"main": "油门=全市场做多力度，刹车=兑现压力，路况=上下山与高低位；"
                                "来自最近一份操盘计划快照（点「🔄 刷新数据」重算）。",
                        "ene": "ENE 观察池个股按上轨/下轨位置排成车流：越贴近下轨、三线向上，"
                               "成功率越高；点右下角名字可看该股驾驶舱。",
                        "quant": "广度（6060 上涨占比）、量能倍数、20 日年化波动、"
                                 "大小盘超额与集中度合成风格判断；需先在「量化参考」页"
                                 "拉取基准数据。"}[key] + "\n", "dim")
            # 综合研判（与三个主方向盘并列展示）
            total = sum(_score_of(kk, S.get(kk))
                        for kk in ("pos", "idx", "nat"))
            txt.insert("end", "\n🌏 三方共振（仓位 / 指数 / 国家队）\n", "h2")
            txt.insert("end", _verdict(total) + "\n",
                       ("concl" if total > 0 else
                        ("warn" if total < 0 else "kv")))
            return
        if not payload:
            txt.insert("end", "\n⏳ 正在读取数据…\n", "dim")
            if key == "pos" and S["proxy"]:
                txt.insert("end", "（当前为上证日线代理口径；打开操盘计划·仓位页可切到真实口径）\n", "dim")
            return
        if payload.get("date"):
            txt.insert("end", f"{payload['date']}\n", "dim")
        txt.insert("end", "─" * 46 + "\n", "dim")
        # KPI 行（术语高亮）
        for k, v in (payload.get("kpis") or []):
            txt.insert("end", f"【{k}】", "term")
            txt.insert("end", f"{v}　", "kv")
        txt.insert("end", "\n\n")
        # 结论 + 情绪周期
        txt.insert("end", "【结论】", "term")
        txt.insert("end", (payload.get("conclusion") or "—") + "\n", "concl")
        f = payload.get("facts") or {}
        if key == "pos":
            temp = f.get("temp")
            txt.insert("end", "【情绪周期】", "term")
            txt.insert("end", f"温度 {temp:.0f} → {_cycle_of_temp(temp)}；",
                       "h2")
            txt.insert("end",
                       f"路况 {'上山' if f.get('up') else '下山'}·{f.get('zone')}，"
                       f"建议仓位 {f.get('pct', 0):.0f}%"
                       f"（股票 {f.get('pct', 0):.0f}% / 现金 "
                       f"{100 - float(f.get('pct') or 0):.0f}%）\n", "kv")
            if S["proxy"]:
                txt.insert("end", "※ 代理口径：仅用上证日线（涨跌 + 20 日乖离），"
                                  "不如操盘计划的 6060 广度真实\n", "dim")
        elif key == "idx":
            chg = f.get("chg")
            chg_txt = f"{chg:+.2f}%" if chg is not None else "—"
            txt.insert("end", "【日内节奏】", "term")
            txt.insert("end",
                       f"鼠标/选中 {f.get('slot')}，当时涨跌 {chg_txt}，"
                       f"油门 {float(f.get('thr') or 0):.0f}%，"
                       f"类比匹配 {f.get('match', '—')}%；"
                       f"猜高 {f.get('hi') or '—'} / 猜低 {f.get('lo') or '—'}\n", "kv")
            if f.get("boards"):
                txt.insert("end", "【主流板块】", "term")
                txt.insert("end", "、".join(f["boards"]) + "\n", "kv")
        elif key == "nat":
            tot = f.get("total")
            txt.insert("end", "【国家队研判】", "term")
            txt.insert("end",
                       f"放量 {f.get('vol', 0)} 只，最大量比 "
                       f"{float(f.get('mr') or 0):.2f}，尾盘占比 "
                       f"{float(f.get('tail') or 0):.1f}%，"
                       + (f"份额申赎 {tot:+.2f} 亿份" if tot is not None
                          else "份额申赎 —")
                       + f"，当前关注 {f.get('focus') or '—'}\n",
                       ("warn" if f.get("phase") == "retreat" else "kv"))
        # 综合研判
        txt.insert("end", "\n🌏 综合研判（三方共振）\n", "h2")
        total = 0
        for kk, label in (("pos", "仓位"), ("idx", "指数"), ("nat", "国家队")):
            payload2 = S.get(kk)
            sc = _score_of(kk, payload2)
            total += sc
            if payload2:
                ff = payload2.get("facts") or {}
                if kk == "pos":
                    desc = (f"情绪温度 {float(ff.get('temp') or 0):.0f}"
                            f"（{ff.get('cycle') or ''}），"
                            f"建议仓位 {float(ff.get('pct') or 0):.0f}%")
                elif kk == "idx":
                    desc = (f"油门 {float(ff.get('thr') or 0):.0f}%·"
                            f"{ff.get('act') or '—'}，"
                            f"猜高 {ff.get('hi') or '—'} / 猜低 {ff.get('lo') or '—'}")
                else:
                    desc = (f"{ff.get('phase_txt') or '—'}·放量 "
                            f"{ff.get('vol', 0)} 只，" +
                            (f"净申购 {ff.get('total'):+.2f} 亿份"
                             if (ff.get("total") or 0) > 0 else
                             (f"净赎回 {ff.get('total'):+.2f} 亿份"
                              if ff.get("total") is not None else "申赎 —")))
                arrow = "＋多" if sc > 0 else ("－空" if sc < 0 else "·中")
                txt.insert("end", f"· {label}：{desc}　{arrow}\n",
                           ("concl" if sc > 0 else
                            ("warn" if sc < 0 else "kv")))
            else:
                txt.insert("end", f"· {label}：数据加载中…\n", "dim")
        txt.insert("end", "\n【综合结论】", "term")
        txt.insert("end", _verdict(total) + "\n",
                   ("concl" if total > 0 else ("warn" if total < 0 else "kv")))
        txt.insert("end",
                   "※ 只是纪律提示，不构成买卖建议；三个方向盘同向时胜率最高，"
                   "背离时先降仓。\n", "dim")

    # ══════════════════════════════════════════════════════════
    # 全市场驾驶舱 / ENE / 量化（steering_cockpit 的 _Steering 内嵌，懒加载）
    # ══════════════════════════════════════════════════════════
    def _ensure_steer(key):
        if key in _STEER:
            return _STEER.get(key)
        try:
            try:
                from ui.steering_cockpit import _Steering
            except ImportError:
                from src.ui.steering_cockpit import _Steering
        except Exception as e:                        # noqa: BLE001
            print(f"[方向盘总控台] 驾驶舱模块不可用: {e}", flush=True)
            _STEER[key] = None
            return None
        fr = {"main": f_main, "ene": f_ene, "quant": f_quant}.get(key)
        if fr is None:
            return None
        kw = {}
        if key == "main":
            kw = dict(get_snap=_CT.latest_caopan_snap, mode="main")
        elif key == "ene":
            items = []
            try:
                try:
                    from ui.ene_watch import load_watchlist
                except ImportError:
                    from src.ui.ene_watch import load_watchlist
                items = [{"code": it["code"], "name": it["name"], "pct": 0.0}
                         for it in load_watchlist()]
            except Exception:
                items = []
            kw = dict(get_snap=_CT.latest_caopan_snap, mode="ene",
                      ene_items=items, ene_cache={})
        else:
            kw = dict(get_snap=lambda: None, mode="quant",
                      quant=_CT.auto_quant_metrics())
        try:
            ov = _Steering(fr, kw.pop("get_snap", None), None, popup=False,
                           **kw)
        except Exception as e:                        # noqa: BLE001
            import traceback
            traceback.print_exc()
            _STEER[key] = None
            print(f"[方向盘总控台] {key} 驾驶舱打开失败: {e}", flush=True)
            return None
        try:
            fr._steering_overlay = ov
        except Exception:
            pass
        _STEER[key] = ov
        # 隐藏「↩ 返回驾驶舱」按钮，避免把内嵌页关掉
        try:
            for w in ov.frame.winfo_children():
                if isinstance(w, tk.Frame):
                    for b in w.winfo_children():
                        if isinstance(b, tk.Button):
                            t = str(b.cget("text"))
                            if "返回" in t or "关闭" in t:
                                b.pack_forget()
                    break
        except Exception:
            pass
        return ov

    def _render():
        try:
            _write_block(S["tab"])
            txt.see("1.0")
        except Exception:
            import traceback
            traceback.print_exc()

    # ══════════════════════════════════════════════════════════
    # 名词解释
    # ══════════════════════════════════════════════════════════
    def _show_glossary():
        w = tk.Toplevel(top)
        w.title("❓ 名词解释 · 方向盘里的这些词")
        w.geometry("760x680")
        w.configure(bg=_BG)
        _f = tk.Frame(w, bg=_BG)
        _f.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        t = tk.Text(_f, wrap="word", bg="#0b1220", fg=_FG, relief="flat",
                    padx=12, pady=10, font=("", S["fs"]))
        s2 = tk.Scrollbar(_f, command=t.yview)
        t.configure(yscrollcommand=s2.set)
        s2.pack(side=tk.RIGHT, fill=tk.Y)
        t.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        t.tag_configure("k", foreground="#fbbf24",
                        font=("", S["fs"] + 1, "bold"))
        t.tag_configure("v", foreground=_FG)
        t.tag_configure("dim", foreground=_DIM)
        for k, v in GLOSSARY:
            t.insert("end", f"❓ {k}\n", "k")
            t.insert("end", f"　　{v}\n\n", "v")
        t.insert("end", "提示：双击主解析框里的【术语】也能看单条解释。\n", "dim")
        t.configure(state="disabled")

    def _show_term(term):
        tip = _GLOSS.get(term)
        if not tip:
            return
        w = tk.Toplevel(top)
        w.title(f"❓ {term}")
        w.geometry("560x280")
        w.configure(bg=_BG)
        tk.Label(w, text=f"❓ {term}", bg=_BG, fg="#fbbf24",
                 font=("", S["fs"] + 3, "bold")).pack(anchor="w",
                                                      padx=14, pady=(12, 4))
        tk.Message(w, text=tip, bg=_BG, fg=_FG, width=520,
                   font=("", S["fs"])).pack(anchor="w", padx=14)
        tk.Label(w, text="用「❓ 名词解释」可看全部术语", bg=_BG, fg=_DIM,
                 font=("", 9)).pack(anchor="w", padx=14, pady=(6, 10))

    def _on_dbl_click(ev):
        try:
            idx = txt.index(f"@{ev.x},{ev.y}")
            line = txt.get(f"{idx} linestart", f"{idx} lineend")
            col = int(str(idx).split(".")[1])
            for m in re.finditer(r"【([^】]{1,14})】", line):
                if m.start() <= col <= m.end():
                    _show_term(m.group(1))
                    return
        except Exception:
            pass

    txt.bind("<Double-Button-1>", _on_dbl_click)

    # ══════════════════════════════════════════════════════════
    # 字体 / Tab 切换
    # ══════════════════════════════════════════════════════════
    def _fs_step(dv):
        S["fs"] = max(9, min(22, S["fs"] + dv))
        try:
            txt.configure(font=("", S["fs"]))
            lb_fs.config(text=str(S["fs"]))
            for tg, delta, bold in (("h1", 2, True), ("h2", 1, True),
                                    ("kv", 0, False), ("term", 0, False),
                                    ("concl", 0, False), ("warn", 0, False),
                                    ("dim", 0, False)):
                txt.tag_configure(tg, font=("", S["fs"] + delta,
                                            "bold" if bold else "normal"))
        except Exception:
            pass

    btn_fs_up.config(command=lambda: _fs_step(1))
    btn_fs_dn.config(command=lambda: _fs_step(-1))

    def _on_tab(_e=None):
        try:
            i = nb.index(nb.select())
        except Exception:
            return
        S["tab"] = _KEYS[i] if 0 <= i < len(_KEYS) else "pos"
        if S["tab"] in ("main", "ene", "quant"):
            _ensure_steer(S["tab"])
        _render()

    nb.bind("<<NotebookTabChanged>>", _on_tab)

    # ══════════════════════════════════════════════════════════
    # 回调与嵌入
    # ══════════════════════════════════════════════════════════
    def _cb_pos(payload):
        S["pos"] = payload
        _render()
        try:
            lb_state.config(text=f"仓位 {payload.get('date', '')}")
        except Exception:
            pass

    def _cb_idx(payload):
        S["idx"] = payload
        _render()
        try:
            lb_state.config(text=f"指数 {payload.get('date', '')}")
        except Exception:
            pass

    def _cb_nat(payload):
        S["nat"] = payload
        _render()
        try:
            lb_state.config(text=f"国家队 {payload.get('date', '')}")
        except Exception:
            pass

    _render()

    # ① 仓位方向盘（真实口径优先，缺失降级代理）
    rows = None
    hist = None
    try:
        rows = _CT.position_wheel_rows()
        hist = _CT.position_wheel_hist()
    except Exception:
        rows = None
    if not rows:
        S["proxy"] = True
        try:
            rows = _proxy_position_rows()
        except Exception:
            rows = []
    try:
        if rows and len(rows) >= 2:
            _PW.open_position_wheel(f_pos, rows, container=f_pos,
                                    analysis_cb=_cb_pos, hist=hist)
        else:
            tk.Label(f_pos, text="暂无情绪温度历史数据（需指数日线 ≥30 根）。\n"
                                "请先在「今日操盘计划 · 仓位」页点一次「重算」。",
                     bg="#e8f2fc", fg="#54687c",
                     font=("", 12)).pack(pady=40)
    except Exception:
        import traceback
        traceback.print_exc()

    # ② 指数走势方向盘
    try:
        _IW.open_index_wheel(f_idx, code=code, name=name, kind=kind,
                             container=f_idx, analysis_cb=_cb_idx)
    except Exception:
        import traceback
        traceback.print_exc()

    # ③ 国家队方向盘（自己拉数据，不依赖操盘计划是否打开）
    try:
        _NW.open_national_wheel(f_nat, provider=None, container=f_nat,
                                analysis_cb=_cb_nat)
    except Exception:
        import traceback
        traceback.print_exc()

    # ④ 首屏就是「全市场驾驶舱」（Tab 第一位）
    try:
        _ensure_steer("main")
        _render()
    except Exception:
        import traceback
        traceback.print_exc()

    # ④ 关闭时统一清理各方向盘的 after / 音乐
    def _on_close():
        for fr in (f_pos, f_idx, f_nat):
            for ch in fr.winfo_children():
                fn = getattr(ch, "_wheel_dispose", None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
        for ov in list(_STEER.values()):
            try:
                if ov is not None:
                    ov.close()
            except Exception:
                pass
        top.destroy()

    for w in bar.winfo_children():
        try:
            if isinstance(w, tk.Button) and w.cget("text") == "关闭":
                w.config(command=_on_close)
        except Exception:
            pass
    try:
        btn_close.config(command=_on_close)
    except Exception:
        pass

    return top
