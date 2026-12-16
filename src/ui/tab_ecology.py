# -*- coding: utf-8 -*-
"""🌱 生态位：先站对位置，再谈技术

核心观点（重远投资观）：股市是生态系统。短线群体总体是负和游戏，
中长线者在低位只买不卖、高位只卖不买，短线者总体必然反向，
于是成为食物链底层的「养料」。技术/基本面/系统都依附于生态位，
生态位只决定赚多赚少或亏不亏，方向由位置决定。

本模块把「生态位」落到可执行判断：
  · 大盘位置（200 日分位 + 20/60 日线）→ 该用长线/中线/超短哪套
  · 板块结构（涨跌家数 vs 板块涨幅）→ 普涨扩散 or 权重拉抬（收割盘）
  · 个股标签（强龙库存）→ 长线低位 / 中线波段 / 超短接力 / 高位接盘风险
  · 分层规则：ENE 下轨买上轨卖、尾盘买次日卖、破 20 日线即生态位逆转
"""
import os
import json
import glob
import tkinter as tk
from tkinter import ttk

from ui.tab_kelly import _latest_snap
from ui.tab_certainty import _scan_cache_load

_TEXT = """【🌱 生态位：先站对位置，再谈技术】

一、股市是生态系统，不是提款机
已成交的买盘恒等于卖盘。低位只买不卖的中长线者是净买入，
那么短线者总体必然是净卖出；高位反过来。所以短线群体总体是负和游戏——
个别高手存在，但群体一定向长线者贡献钱财。

二、食物链：能量密度不断提升
阳光 → 植物 → 牛羊 → 人。越往顶端，能支撑的数量越少。
股市里「阳光普照」= 下注即开大小的即时反馈（股瘾）；
被阳光养出来的大量短线交易者，就是食物链底层的植物。
商业同理：免费玩家是付费玩家的体验；免费流量是待售的注意力。

三、决定盈亏的是位置，不是判断
技术、基本面、交易系统都依附于生态位。
位置对了，不做预测也赚钱；位置错了，判断再准也是接盘。
低位只买不卖、高位只卖不买——这是小白唯一需要坚守的法则。

四、三段生态位（来自实战解读）
· 长线（3~5 年）：等「跌无可跌 + 有企稳迹象」买入不动，不预测底部。
  金风科技、诺德股份、白银有色这类在低位长持，最后一起卖掉就赚钱。
· 中线（5~10 天 / 一个指数周期）：做 60/60 通道底部的乖离修复，
  到通道顶部卖掉；等价说法：ENE 下轨买、ENE 上轨卖，个股同样适用。
· 超短（隔日）：尾盘低位买入，次日开盘高开 1~2 个点就一枪头卖掉。
  不看业绩/技术/情绪，只赚流动性给的溢价。

五、生态位什么时候变了
支撑线、20 日线破位不走，往往意味着生态位已经发生转换：
从「高位强势做短线」变成「高位破位往下」，整个方向逆转。
破位即离场，不是看它会不会反抽。

六、一句话
先摆脱底层食物链，再往上走。只应对，不预测。
（以上为方法论梳理，不构成投资建议。）"""

_RULES = [
    ("🐢 长线生态位（3~5 年）",
     "· 只在 200 日分位 <30% 的区域找票，越跌越买，不预测底\n"
     "· 标的：现金流稳、分红连续、行业不会消失\n"
     "· 买入后不看分时，不因短期波动卖出\n"
     "· 卖点：分位 >75% 且跌破 60 日线，分批走\n"
     "· 失效：基本面逻辑破坏（不是股价跌）"),
    ("🐎 中线生态位（5~10 天 / 一个波段）",
     "· 只做 60 日线上方的票，回踩到 ENE 下轨附近买\n"
     "· 买点：ENE 下轨 + 缩量 + 不破 20 日线\n"
     "· 卖点：ENE 上轨，或涨幅达 2R，分两笔\n"
     "· 破 20 日线无条件走（生态位逆转）\n"
     "· 失效：板块退潮（主线板块合力 <55）"),
    ("⚡ 超短生态位（隔日）",
     "· 尾盘 14:45 后买入当日缩量回踩、位置不高的活跃股\n"
     "· 次日 09:30–10:00 有 +1~2% 溢价即卖，不贪\n"
     "· 低开不修复、或涨停打开 → 立刻走\n"
     "· 不做高位连板接力（那是给别人接流动性）\n"
     "· 失效：连续两笔亏损 → 停一天，检查是否站错了位置"),
]


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


class EcologyMixin:
    """🌱 生态位弹窗。"""

    def _show_ecology(self):
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("🌱 生态位 · 先站对位置，再谈技术")
        win.geometry("1280x860")
        win.configure(bg="#FFFFFF")

        hd = tk.Frame(win, bg="#1B5E20")
        hd.pack(fill=tk.X)
        tk.Label(hd, text="🌱 生态位判断 · 长线 / 中线 / 超短，你在食物链的哪一环",
                 bg="#1B5E20", fg="#FFFFFF", font=("", 12, "bold")).pack(
            side=tk.LEFT, padx=12, pady=6)
        tk.Button(hd, text="关闭", bg="#2E7D32", fg="#FFFFFF", relief="flat",
                  command=win.destroy).pack(side=tk.RIGHT, padx=8, pady=4)

        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        self._eco_frame(nb)
        self._eco_now(nb)
        self._eco_rules(nb)
        self._eco_stocks(nb)
        return win

    # ══════════ 📖 认知 ══════════
    def _eco_frame(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="📖 生态位认知")
        bar = tk.Frame(f, bg="#F1F8E9")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="字号", bg="#F1F8E9", fg="#33691E").pack(
            side=tk.LEFT, padx=(8, 2))
        txt = tk.Text(f, wrap="word", bg="#FFFFFF", fg="#212121",
                      font=("", 12), padx=18, pady=12, relief="flat",
                      spacing1=3, spacing3=3)
        sb = ttk.Scrollbar(f, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", _TEXT)
        txt.configure(state="disabled")
        fs = [12]

        def _zoom(d):
            fs[0] = max(9, min(22, fs[0] + d))
            txt.configure(state="normal")
            txt.configure(font=("", fs[0]))
            txt.configure(state="disabled")

        tk.Button(bar, text="A−", command=lambda: _zoom(-1),
                  relief="flat", bg="#DCEDC8", width=3).pack(
            side=tk.LEFT, padx=2, pady=3)
        tk.Button(bar, text="A+", command=lambda: _zoom(1),
                  relief="flat", bg="#DCEDC8", width=3).pack(
            side=tk.LEFT, padx=2, pady=3)

    # ══════════ 🌐 当前生态位 ══════════
    def _eco_ctx(self):
        snap, date = _latest_snap()
        out = {"date": date, "pos": None, "close": None, "ma20": None,
               "ma60": None, "up": 0, "down": 0, "amt": 0.0,
               "secs": [], "emo": None}
        if not snap:
            return out
        sent = snap.get("sent") or {}
        b = sent.get("breadth") or {}
        out["up"] = int(_num(b.get("up")))
        out["down"] = int(_num(b.get("down")))
        out["amt"] = _num(b.get("amt"))
        out["secs"] = snap.get("sectors") or []
        kl = [k for k in (snap.get("kline") or []) if k.get("close")]
        cl = [_num(k["close"]) for k in kl]
        if len(cl) >= 60:
            out["close"] = cl[-1]
            out["ma20"] = sum(cl[-20:]) / 20
            out["ma60"] = sum(cl[-60:]) / 60
            w = cl[-200:] if len(cl) >= 200 else cl
            lo, hi = min(w), max(w)
            out["pos"] = (cl[-1] - lo) / (hi - lo) * 100 if hi > lo else 50
        emo = _scan_cache_load("emo") or {}
        out["emo"] = emo.get("score")
        return out

    def _eco_now(self, nb):
        f = tk.Frame(nb, bg="#FAFAFA")
        nb.add(f, text="🌐 当前生态位")

        band = tk.Frame(f, bg="#FFF8E1")
        band.pack(fill=tk.X, padx=8, pady=(8, 4))
        head = tk.Label(band, text="计算中…", bg="#FFF8E1", fg="#E65100",
                        font=("", 13, "bold"), anchor="w", justify="left")
        head.pack(fill=tk.X, padx=10, pady=(6, 2))
        sub = tk.Label(band, text="", bg="#FFF8E1", fg="#6D4C41",
                       font=("", 10), anchor="w", justify="left")
        sub.pack(fill=tk.X, padx=10, pady=(0, 6))

        box = tk.Frame(f, bg="#FAFAFA")
        box.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        card_lbls = {}
        for i, (k, t) in enumerate([("idx", "大盘位置"), ("sector", "板块结构"),
                                    ("micro", "超短环境")]):
            cf = tk.Frame(box, bg="#FFFFFF", relief="solid", bd=1)
            cf.grid(row=0, column=i, sticky="nsew", padx=4, pady=4)
            box.grid_columnconfigure(i, weight=1)
            tk.Label(cf, text=t, bg="#E8F5E9", fg="#2E7D32",
                     font=("", 10, "bold")).pack(fill=tk.X)
            lb = tk.Label(cf, text="", bg="#FFFFFF", fg="#263238",
                          font=("", 10), justify="left", anchor="nw",
                          wraplength=380)
            lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
            card_lbls[k] = lb

        cols = ("line", "pos", "plan")
        tv = ttk.Treeview(f, columns=cols, show="headings", height=6)
        for c, h, w in (("line", "生态位", 130), ("pos", "当前适配度", 120),
                        ("plan", "怎么做", 900)):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w")
        tv.pack(fill=tk.X, padx=10, pady=(4, 2))
        tv.tag_configure("ok", foreground="#2E7D32")
        tv.tag_configure("warn", foreground="#E65100")
        tv.tag_configure("bad", foreground="#C62828")

        foot = tk.Label(f, text="只应对，不预测：位置决定方向，技术只决定幅度。",
                        bg="#FAFAFA", fg="#78909C", font=("", 9))
        foot.pack(anchor="w", padx=12, pady=(0, 6))

        c = self._eco_ctx()
        pos, cl, m20, m60 = c["pos"], c["close"], c["ma20"], c["ma60"]
        cu = c["up"] + c["down"]
        ratio = c["up"] / cu if cu else 0.5
        secs = [s for s in c["secs"] if s.get("pct") is not None]
        secs.sort(key=lambda s: -_num(s.get("pct")))
        emo = c["emo"]

        # 大盘结论
        if pos is None:
            head.config(text="⚠ 缺少指数 K 线，无法判定位置", fg="#C62828")
            sub.config(text="请先在「操盘计划」里跑一次存档，或等待数据下载。")
            idx_txt = "无数据"
        else:
            above20 = cl > m20
            above60 = cl > m60
            if pos < 30 and above20:
                verdict, color, eco = "低位企稳：长线生态位占优，只买不卖", "#2E7D32", "长线+中线"
            elif pos < 30:
                verdict, color, eco = "低位下行：长线分批，别追短线", "#7CB342", "长线"
            elif pos > 75 and not above20:
                verdict, color, eco = "高位破位：生态位已逆转，超短该撤", "#C62828", "空仓/防御"
            elif pos > 75:
                verdict, color, eco = "高位强势：只做超短，破 20 日线即走", "#E65100", "超短"
            else:
                verdict, color, eco = "中位震荡：做波段，ENE 下轨买上轨卖", "#F9A825", "中线"
            head.config(text=f"{verdict}", fg=color)
            sub.config(text=(
                f"上证 {cl:,.2f}｜200日分位 {pos:.0f}%｜"
                f"MA20 {'上方' if above20 else '下方'}｜"
                f"MA60 {'上方' if above60 else '下方'}｜"
                f"涨/跌 {c['up']}/{c['down']}｜成交 {c['amt']:.0f}亿"
                f"｜数据日 {c['date']}"))
            idx_txt = (f"分位 {pos:.0f}%，{'站上' if above20 else '跌破'} 20 日线、"
                       f"{'站上' if above60 else '跌破'} 60 日线。\n"
                       f"→ {'长线可只买不卖' if pos < 30 else '高位只做超短' if pos > 75 else '按波段做'}"
                       f"；{'守住 20 日线可持有' if above20 else '破位不接，等重新站回'}")
        card_lbls["idx"].config(text=idx_txt)

        # 板块结构
        top = secs[:3]
        bot = secs[-2:] if len(secs) > 3 else []
        disp = "，".join(f"{s['name'][:6]} {_num(s.get('pct')):+.1f}%"
                         for s in top) or "无"
        weak = "，".join(f"{s['name'][:6]} {_num(s.get('pct')):+.1f}%"
                         for s in bot) or "无"
        if top and _num(top[0].get("pct")) > 2 and ratio < 0.5:
            stxt = ("⚠ 权重拉抬/结构分化：指数好看但多数股在跌，属于收割盘结构，"
                    "短线别在这里加仓")
        elif ratio > 0.6:
            stxt = "🌞 普涨扩散：多数股在涨，波段容错高，可正常做中线"
        else:
            stxt = "⛅ 结构市：只有主线能赚钱，跟错板块就是对手盘"
        card_lbls["sector"].config(
            text=f"领涨：{disp}\n落后：{weak}\n{stxt}")

        # 超短环境
        if emo is None:
            mtxt = "情绪温度未入库，先跑「情绪」页"
        elif emo >= 75:
            mtxt = (f"情绪 {emo:.0f}（高潮）：超短溢价还在，但已是后期，"
                    "次日高开就跑，不接力高位连板")
        elif emo >= 45:
            mtxt = f"情绪 {emo:.0f}（均衡）：超短可做，1~2 个点即走"
        else:
            mtxt = f"情绪 {emo:.0f}（冷）：超短空仓或极小仓试错，等修复"
        card_lbls["micro"].config(text=mtxt)

        rows = [
            ("🐢 长线", "★ 极佳（低位）" if pos is not None and pos < 30 else
             "可用（分批）" if pos is not None and pos < 50 else "不宜新开",
             "只买不卖，越跌越买；不预测底，买完不管短期波动"),
            ("🐎 中线", "★ 适配（站稳 20 日线）" if cl and m20 and cl > m20 and
             (pos is None or pos <= 75) else "谨慎（高位）" if pos is not None
             and pos > 75 else "等企稳",
             "回踩 ENE 下轨 + 缩量买；到上轨或 2R 卖；破 20 日线走"),
            ("⚡ 超短", "★ 适配" if emo is not None and emo >= 45 else "空仓",
             "尾盘买、次日 1~2% 溢价即卖；不接高位连板，不追一字"),
            ("🚫 不清仓不做", "—",
             "破位不走 = 生态位逆转，从高位强势变高位下行，反抽也只是逃命"),
        ]
        for a, b, d in rows:
            tag = ("ok" if b.startswith("★") else
                   "warn" if b in ("谨慎", "等企稳", "可用（分批）") else
                   "bad" if b in ("空仓", "不宜新开") else "")
            tv.insert("", "end", values=(a, b, d), tags=(tag,) if tag else ())

    # ══════════ 📋 分层规则 ══════════
    def _eco_rules(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="📋 分层规则")
        for i, (t, body) in enumerate(_RULES):
            cf = tk.Frame(f, bg="#F9FBE7", relief="solid", bd=1)
            cf.grid(row=i, column=0, sticky="ew", padx=10, pady=4)
            f.grid_columnconfigure(0, weight=1)
            tk.Label(cf, text=t, bg="#C5E1A5", fg="#1B5E20",
                     font=("", 11, "bold")).pack(fill=tk.X)
            tk.Label(cf, text=body, bg="#F9FBE7", fg="#263238",
                     font=("", 10), justify="left", anchor="w",
                     wraplength=1180).pack(fill=tk.X, padx=10, pady=6)
        tail = tk.Frame(f, bg="#FFF3E0", relief="solid", bd=1)
        tail.grid(row=len(_RULES), column=0, sticky="ew", padx=10, pady=8)
        tk.Label(tail, text="🔑 三个场景的同一句话", bg="#FFE0B2",
                 fg="#E65100", font=("", 11, "bold")).pack(fill=tk.X)
        tk.Label(tail, text=(
            "长线：跌无可跌 + 企稳 → 买入不动；中线：ENE 下轨买、上轨卖，"
            "破 20 日线走；超短：尾盘买、次日高开 1~2% 一枪头卖。\n"
            "三者共同点：都不预测方向，只在自己占优的位置上动手；"
            "一旦破位，说明生态位已经变了，先出来再讨论。"),
            bg="#FFF3E0", fg="#4E342E", font=("", 10), justify="left",
            anchor="w", wraplength=1180).pack(fill=tk.X, padx=10, pady=6)

    # ══════════ 🏷 个股生态位 ══════════
    def _eco_stocks(self, nb):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="🏷 个股生态位")
        tk.Label(f, text="按强龙库存给个股定性：它是长线低位、中线波段、"
                         "超短接力，还是高位接盘风险",
                 bg="#FFFFFF", fg="#37474F", font=("", 10)).pack(
            anchor="w", padx=10, pady=6)
        cols = ("code", "name", "score", "pos", "eco", "how")
        heads = ("代码", "名称", "综合分", "位置/形态", "生态位", "做法")
        widths = (66, 86, 64, 150, 130, 520)
        tv = ttk.Treeview(f, columns=cols, show="headings", height=18)
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c in ("name", "how") else "center")
        tv.tag_configure("good", foreground="#2E7D32")
        tv.tag_configure("bad", foreground="#C62828")
        tv.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))

        rows = sorted(_scan_cache_load("strong") or [],
                      key=lambda x: -_num(x.get("score")))
        for r in rows:
            nm = r.get("name") or ""
            if "退" in nm or "ST" in nm.upper():
                continue
            tg = r.get("tag_txt") or ""
            score = _num(r.get("score"))
            if "妖股池" in tg:
                eco, how, tag = "⚡ 超短接力", "次日不加速即撤，不接高位连板", ""
            elif "位置透支" in tg:
                eco, how, tag = "🚫 高位接盘风险", "位置>85%，此时买入是给前面的人供流动性", "bad"
            elif "主升段位置" in tg or _num(r.get("lead")) >= 80:
                eco, how, tag = "🐎 中线波段", "回踩 20 日线/ENE 下轨买，破位走", "good"
            elif score >= 75:
                eco, how, tag = "🐎 候选波段", "等回踩缩量再进，不追高", ""
            else:
                eco, how, tag = "👀 观察", "不在主线也不在妖股池，别做对手盘", "bad"
            tv.insert("", "end", values=(
                r.get("code"), r.get("name"), f"{score:.0f}",
                tg[:28] or "—", eco, how), tags=(tag,) if tag else ())
