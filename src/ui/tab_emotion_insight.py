# -*- coding: utf-8 -*-
"""🧠 情绪：认知 / 情绪冷热 / K线里的情绪与资金

挂在「情绪」弹窗（市场情绪 · 指标快照）底部的 Notebook 里。
数据：操盘存档（涨停/跌停、板块）+ 妖股库存 + 腾讯日 K（AKShare 兜底）
"""
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

try:
    from ui.tab_certainty import _cert_df, _cert_ctx
except Exception:
    from src.ui.tab_certainty import _cert_df, _cert_ctx

_EMO_TEXT = """【📖 情绪是火，资金是柴，指标只是灰】

不颜不语的核心观点：短线盘面里，指标是资金进场后留下的痕迹，
是结果不是原因。真正该看的是——钱为什么来、情绪为什么起。

一、他早年的教训
  做过木工，入市后也认真研究指标。
  结果发现：指标走好了才追进去，永远慢半拍，一追就套。

二、一个常见误解
  很多人以为股价涨是因为技术形态走好。
  其实短线盘面里，是情绪起来带动资金涌入，
  再难看的图形也能被拉强。
  同一只票基本面没变，昨天是香饽饽、今天人人嫌弃，
  变的只是参与者的预期。

三、三者的次序
  情绪（火）→ 资金（柴）→ 指标（灰）
  · 情绪是火：赚钱效应、接力意愿、风险偏好
  · 资金是柴：成交额、量比、换手，把火续上
  · 指标是灰：均线、MACD、形态，是烧完之后留下的痕迹
  顺序反了（先看灰再找火），就永远慢半拍。

四、理解力决定机会标准
  理解力上去了，对机会的辨别标准会跟着升级；
  理解力不够时，才会觉得每只票都有机会。
  觉得「到处是机会」，往往不是市场好，是自己没有标准。

⚠ 短线情绪博弈波动大、风险很高，内容仅作科普，不构成投资建议。
"""

_EMO_HEAT_HELP = """【🌡 情绪冷热：看「钱愿不愿意追」，不看图形好不好看】

一、看赚钱效应，不看指数涨跌
  · 昨天涨停的票今天平均给多少溢价，是情绪最直接的体温计；
    溢价高、开盘就有人抢 → 接力意愿强
  · 涨停家数 vs 跌停家数、连板家数能否继续晋级，
    比大盘涨几个点更有意义
  · 炸板率高、封板反复打开 → 资金在犹豫，情绪在退

  怎么记录（可在「K线里的情绪与资金」Tab 逐日看）：
  涨停溢价 = 昨日涨停股今日平均涨幅；
  连板晋级率 = 今日晋级家数 ÷ 昨日连板家数。

二、看资金愿不愿意「接高位」
  · 高位股是情绪风向标：高位票还能被资金顶住 → 风险偏好高；
    高位票一崩、资金只敢做低位补涨 → 转冷信号
  · 成交额是否放大：情绪起来往往伴随量能同步放大，
    缩量上涨多是存量博弈
  本工具口径：妖股池 3 板以上个股的平均涨幅 vs 全池平均涨幅；
  指数当日量能 ÷ 20 日均量。

三、看题材的扩散与收敛
  · 一个主线能不能带出跟风票、能不能连续几天有新面孔加入，
    是情绪强弱的体现
  · 题材从「百花齐放」收敛到只剩一两个龙头独舞 → 退潮前兆
  本工具口径：板块合力 ≥65 的数量、板块上涨家数占比。

四、看时间节奏
  · 早盘半小时的抢筹力度、尾盘是否有资金愿意持股过夜，
    反映当天情绪温度
  · 连续几天高潮后，往往需要一次分歧来检验；
    分歧后能修复才算真强
  本工具口径：妖股情绪（分歧/退潮）+ 当前时段提示。

两个容易踩的坑
  ① 把「指数红」当情绪好——指数可能只是权重护盘，个股一片绿
  ② 把「个股涨」当情绪好——单票独立行情不代表整体赚钱效应
  本工具会把「指数涨跌」和「家数比」并排显示，专门用来识别这两个坑。

以上为概率性观察，短线情绪博弈波动大、风险很高，不构成投资建议。
"""

_EMO_KLINE_HELP = """【📈 K 线里的「情绪」和「资金」，到底差在哪】

同一根 K 线，可以读出三种完全不同的东西：

一、情绪层（火）——决定要不要参与
  · 涨停：收盘涨幅达到该板涨停幅度（主板 10%、创业/科创 20%、
    北交所 30%，ST 5%）
  · 连板：连续涨停的天数，是接力意愿的直接刻度
  · 炸板：盘中触及涨停价但收盘没封住 → 资金犹豫
  · 溢价：昨日涨停今日的平均表现
  图上的标记：K 线上方红字「情」「情2/3…」，炸板标「炸」

二、资金层（柴）——决定火能烧多久
  · 量能倍数 = 当日成交量 ÷ 前 5 日均量
    ≥1.5× 放量（柴加上了），<0.8× 缩量（柴快没了）
  · 成交额放大但价格滞涨 = 有柴没火（分歧、派发）
  · 价格上涨但量能萎缩 = 有火没柴（存量博弈，走不远）
  图上的标记：K 线下方蓝字「柴」，只标 ≥1.5× 的放量日

三、指标层（灰）——只做确认，不做依据
  均线、MACD、ENE、风警线，都是资金走完之后留下的灰。
  灰可以用来确认「火还在烧」，但不能用来点火。

四、怎么配合看
  · 有火有柴（涨停 + 放量）→ 情绪最健康，可参与
  · 有火没柴（涨停 + 缩量）→ 惜售型，看次日能否放量确认
  · 有柴没火（放量 + 滞涨）→ 最危险，疑似派发
  · 无火无柴（缩量阴跌）→ 不参与，等情绪重新点火

⚠ 情绪是原因，资金是过程，指标是结果。
  先看情绪和资金，再用指标确认，顺序反了就会永远慢半拍。
  以上为方法论梳理，不构成投资建议。
"""


def _emo_code_limit(code, name):
    """该代码的涨停幅度（%）。"""
    if "ST" in str(name or "").upper():
        return 4.8
    c = str(code or "")
    if c.startswith(("300", "301", "688", "689")):
        return 19.8
    if c.startswith(("8", "4")):
        return 29.8
    return 9.8


def _emo_snapshot():
    """大盘/板块/妖股三源原始数据（与合力、确定性共用存档）。"""
    from ui.tab_kelly import _heli_judge, _latest_snap, _last_yg
    try:
        r = _heli_judge()
    except Exception:
        r = {"market": {"score": 50, "items": []}, "sectors": [],
             "sector_avg": 50, "yaogu": {"score": 50, "mood": ""}, "date": ""}
    snap, date = _latest_snap()
    b = ((snap or {}).get("sent") or {}).get("breadth") or {}
    yg = _last_yg("yaogu")
    return {"r": r, "snap": snap or {}, "date": date,
            "breadth": b, "yg": yg,
            "disc": yg.get("disc") or [], "rows": yg.get("rows") or []}


def _emo_heat(s):
    """情绪冷热打分：赚钱效应 40 / 高位承接 20 / 扩散 25 / 节奏 15。"""
    b = s["breadth"]
    lu, ld = b.get("limit_up", 0) or 0, b.get("limit_dn", 0) or 0
    up, dn = b.get("up", 0) or 0, b.get("down", 0) or 0
    ratio = (up / dn) if dn else (9.9 if up else 1.0)
    disc, rows = s["disc"], s["rows"]
    pcts = [d.get("pct", 0) or 0 for d in disc]
    avgp = sum(pcts) / len(pcts) if pcts else 0.0
    board_pcts = [d.get("pct", 0) or 0 for d in disc
                  if (d.get("boards", 0) or 0) >= 3]
    highp = sum(board_pcts) / len(board_pcts) if board_pcts else None
    boards = [r.get("boards", 0) or 0 for r in rows]
    maxb = max(boards) if boards else 0
    n2 = sum(1 for x in boards if x >= 2)
    n3 = sum(1 for x in boards if x >= 3)
    mood = str(s["yg"].get("disc_mood") or "")
    secs = s["r"].get("sectors") or []
    main_n = sum(1 for x in secs if (x.get("score") or 0) >= 65)
    sec_up = sum((x.get("up") or 0) for x in secs)
    sec_all = sec_up + sum((x.get("dn") or 0) for x in secs)
    up_share = (sec_up / sec_all * 100) if sec_all else None
    try:
        idx = _cert_df("000001", 120, "index")
    except Exception:
        idx = None
    volx = None
    if idx is not None and len(idx) >= 25:
        try:
            import pandas as _pd
            vols = _pd.to_numeric(idx["volume"], errors="coerce").tolist()
            avg = sum(vols[-21:-1]) / 20
            raw = vols[-1] / avg if avg else None
            prog = _cert_ctx().get("prog", 1.0) or 1.0
            volx = (raw / prog) if (raw and prog < 0.95) else raw
        except Exception:
            volx = None

    # ① 赚钱效应 40
    net = lu - ld
    if net >= 40:
        d1 = 100.0
    elif net >= 20:
        d1 = 85.0
    elif net >= 5:
        d1 = 65.0
    elif net >= 0:
        d1 = 45.0
    else:
        d1 = 20.0
    if avgp >= 3:
        d1 = min(100.0, d1 + 8)
    elif avgp < 0:
        d1 = max(0.0, d1 - 15)
    # ② 高位承接 20
    if highp is None:
        d2 = 55.0
    elif highp >= 3:
        d2 = 92.0
    elif highp >= 0:
        d2 = 72.0
    elif highp >= -2:
        d2 = 45.0
    else:
        d2 = 20.0
    if volx:
        if volx >= 1.2:
            d2 = min(100.0, d2 + 8)
        elif volx < 0.85:
            d2 = max(0.0, d2 - 12)
    # ③ 扩散 25
    d3 = min(100.0, main_n * 16 + (up_share if up_share is not None else 50) * 0.5)
    # ④ 节奏 15
    if "退潮" in mood:
        d4 = 18.0
    elif "分歧" in mood:
        d4 = 55.0
    else:
        d4 = 88.0
    if maxb >= 5:
        d4 = min(100.0, d4 + 8)

    sc = 0.40 * d1 + 0.20 * d2 + 0.25 * d3 + 0.15 * d4
    sc = max(0.0, min(100.0, round(sc, 1)))
    if sc >= 80:
        verdict, tone = "🔥 情绪高潮（防退潮）", "#C62828"
        advice = ("赚钱效应最强的时候，也是共识最满的时候："
                  "不加仓、不追高，开始准备兑现，等分歧检验")
    elif sc >= 65:
        verdict, tone = "🌤 升温（可参与主线）", "#EF6C00"
        advice = ("钱愿意追、主线在扩散：只做主线龙头与首板/二板，"
                  "单笔按确定性仓位执行")
    elif sc >= 50:
        verdict, tone = "⛅ 均衡（看结构）", "#F9A825"
        advice = "情绪不热不冷：只做确定性 A/B 级，仓位不放大，等方向"
    elif sc >= 35:
        verdict, tone = "❄ 转冷（收缩）", "#1565C0"
        advice = "赚钱效应收缩、高位不受待见：降仓、只留龙头，不做补涨"
    else:
        verdict, tone = "🧊 冰点（试错/空仓）", "#0D47A1"
        advice = ("冰点不是抄底信号，是试错起点：小仓试错等修复，"
                  "空仓也是一种仓位")

    return {"score": sc, "verdict": verdict, "tone": tone, "advice": advice,
            "lu": lu, "ld": ld, "net": net, "up": up, "dn": dn,
            "ratio": ratio, "avgp": avgp, "highp": highp,
            "maxb": maxb, "n2": n2, "n3": n3, "mood": mood,
            "main_n": main_n, "sec_n": len(secs), "up_share": up_share,
            "volx": volx, "d1": d1, "d2": d2, "d3": d3, "d4": d4}


def _emo_marks(df, code, name):
    """逐日标注：情绪（涨停/炸板/连板）与资金（放量/缩量）。"""
    import pandas as pd
    d = df.copy()
    for c in ("open", "high", "low", "close", "volume"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["close", "volume"]).reset_index(drop=True)
    d[["open", "high", "low", "close", "volume"]] = \
        d[["open", "high", "low", "close", "volume"]].ffill()
    lim = _emo_code_limit(code, name)
    v5 = d["volume"].rolling(5).mean().shift(1)
    out, streak = [], 0
    for i in range(1, len(d)):
        prev = float(d["close"][i - 1])
        px = float(d["close"][i])
        pct = (px / prev - 1) * 100 if prev else 0.0
        vx = (float(d["volume"][i]) / float(v5[i])) if (v5[i] == v5[i] and v5[i]) else 0.0
        limit_px = round(prev * (1 + lim / 100), 2)
        is_limit = pct >= lim
        zha = (not is_limit) and float(d["high"][i]) >= limit_px * 0.999
        streak = streak + 1 if is_limit else 0
        tag_e = ("停" + (str(streak) if streak >= 2 else "")) if is_limit else \
            ("炸" if zha else "")
        tag_c = "放" if vx >= 1.5 else ("缩" if 0 < vx < 0.8 else "")
        if is_limit:
            if tag_c == "放":
                concl = "有火有柴（涨停+放量，健康）"
            elif tag_c == "缩":
                concl = "有火没柴（缩量涨停，看次日放量确认）"
            else:
                concl = "涨停（量能常态）"
        elif zha:
            concl = ("炸板+放量（分歧加剧）" if tag_c == "放"
                     else "炸板（情绪动摇）")
        elif tag_c == "放":
            concl = "有柴没火（放量但未涨停，防派发）"
        elif tag_c == "缩":
            concl = "无火无柴（缩量，不参与）"
        else:
            concl = "常态"
        if is_limit and pct > 0 and float(d["low"][i]) >= limit_px * 0.999:
            concl = "一字板（惜售最强）"
        out.append({"i": i, "date": str(d["date"][i])[:10], "pct": pct,
                    "vx": vx, "limit": is_limit, "zha": zha,
                    "streak": streak, "tag_e": tag_e, "tag_c": tag_c,
                    "concl": concl, "close": px})
    return out


def _emo_chart(fig, df, code, name):
    """日 K + 量 + 风警线，情绪标记在上方、资金标记在下方。"""
    from ui.ene_watch import draw_ene_chart
    fig.clear()
    draw_ene_chart(fig, df, ["风警线"],
                   f"{name}（{code}） · 上=情绪(火)  下=资金(柴)  线=指标(灰)", None)
    ax = fig.axes[0]
    d = df.tail(120).reset_index(drop=True)
    marks = _emo_marks(df, code, name)
    n = len(d)
    base = len(marks) + 1 - n          # marks[i] 对应 df 第 i+1 根
    for m in marks[-n:]:
        k = m["i"] - base
        if not (0 <= k < n):
            continue
        if m["limit"]:
            ax.annotate(m["tag_e"] or "停", (k, float(d["high"][k])),
                        xytext=(0, 10), textcoords="offset points",
                        color="#FF5252", ha="center", fontsize=7,
                        fontweight="bold")
        elif m["zha"]:
            ax.annotate("炸", (k, float(d["high"][k])),
                        xytext=(0, 10), textcoords="offset points",
                        color="#FFB300", ha="center", fontsize=7,
                        fontweight="bold")
        if m["tag_c"] == "放" and m["vx"] >= 1.8:
            ax.annotate("柴", (k, float(d["low"][k])),
                        xytext=(0, -14), textcoords="offset points",
                        color="#40C4FF", ha="center", fontsize=7,
                        fontweight="bold")


class EmotionInsightMixin:
    """🧠 情绪：认知 / 冷热 / K线情绪与资金"""

    def _emo_insight_tabs(self, nb, parent):
        self._emo_text_tab(nb, "📖 情绪认知", _EMO_TEXT,
                           "📖 情绪是火，资金是柴，指标只是灰（不颜不语）")
        self._emo_heat_tab(nb, parent)
        self._emo_kline_tab(nb, parent)

    def _emo_text_tab(self, nb, tab, body, title):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text=tab)
        bar = tk.Frame(f, bg="#FFF3E0")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=title, bg="#FFF3E0", fg="#E65100",
                 font=("", 11, "bold")).pack(side=tk.LEFT, padx=8, pady=5)
        ttk.Button(bar, text="❓ 放大阅读 / 字号可调",
                   command=lambda: self._emo_text_popup(f, title, body)).pack(
            side=tk.RIGHT, padx=6, pady=4)
        wrap = tk.Frame(f)
        wrap.pack(fill=tk.BOTH, expand=True)
        txt = tk.Text(wrap, wrap="word", font=("", 11), bg="#FFFFFF",
                      fg="#212121", padx=10, pady=8, relief="flat",
                      spacing1=1, spacing3=1)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", body)
        txt.config(state="disabled")

    def _emo_text_popup(self, parent, title, body):
        dlg = tk.Toplevel(parent)
        dlg.title(title)
        try:
            dlg.geometry("980x760")
        except Exception:
            pass
        bar = tk.Frame(dlg, bg="#FFF3E0")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=title, bg="#FFF3E0", fg="#E65100",
                 font=("", 12, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        wrap = tk.Frame(dlg)
        wrap.pack(fill=tk.BOTH, expand=True)
        txt = tk.Text(wrap, wrap="word", font=("", 12), padx=14, pady=12,
                      spacing1=2, spacing3=2, relief="flat")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert("1.0", body)
        txt.config(state="disabled")
        fs = [12]
        lab = tk.Label(bar, text="12pt", bg="#FFF3E0", fg="#6D4C41",
                       font=("", 10))
        lab.pack(side=tk.RIGHT, padx=4)

        def _zoom(d):
            fs[0] = max(9, min(22, fs[0] + d))
            txt.configure(font=("", fs[0]))
            lab.configure(text=f"{fs[0]}pt")
        ttk.Button(bar, text="A+", width=3,
                   command=lambda: _zoom(1)).pack(side=tk.RIGHT, padx=2)
        ttk.Button(bar, text="A−", width=3,
                   command=lambda: _zoom(-1)).pack(side=tk.RIGHT, padx=2)
        ttk.Button(bar, text="关闭", command=dlg.destroy).pack(
            side=tk.RIGHT, padx=8, pady=6)

    # ══════════ 情绪冷热 ══════════
    def _emo_heat_tab(self, nb, parent):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="🌡 情绪冷热")
        bar = tk.Frame(f, bg="#FFF3E0")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🌡 情绪冷热 · 看钱愿不愿意追（赚钱效应 / 高位承接 / 扩散 / 节奏）",
                 bg="#FFF3E0", fg="#E65100", font=("", 11, "bold")).pack(
            side=tk.LEFT, padx=8, pady=5)
        ttk.Button(bar, text="🔄 刷新",
                   command=lambda: _build()).pack(side=tk.RIGHT, padx=6, pady=4)
        ttk.Button(bar, text="💾 入库",
                   command=lambda: _save()).pack(side=tk.RIGHT, padx=6, pady=4)
        ttk.Button(bar, text="❓ 口径与记录方法",
                   command=lambda: self._emo_text_popup(
                       f, "🌡 情绪冷热口径", _EMO_HEAT_HELP)).pack(
            side=tk.RIGHT, padx=6, pady=4)

        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        top = tk.Frame(body, bg="#FFFFFF")
        top.pack(fill=tk.X)
        big = tk.Label(top, text="—", bg="#FFF8E1", fg="#E65100",
                       font=("", 26, "bold"), width=5)
        big.pack(side=tk.LEFT, padx=(0, 10))
        right = tk.Frame(top, bg="#FFFFFF")
        right.pack(side=tk.LEFT, fill=tk.X, expand=True)
        verdict = tk.Label(right, text="读取中…", bg="#FFFFFF", fg="#37474F",
                           font=("", 14, "bold"), anchor="w")
        verdict.pack(fill=tk.X)
        advice = tk.Label(right, text="", bg="#FFFFFF", fg="#455A64",
                          font=("", 10), anchor="w", justify="left",
                          wraplength=1100)
        advice.pack(fill=tk.X, pady=(2, 0))

        tv = ttk.Treeview(body, columns=("dim", "val", "score", "note"),
                          show="headings", height=6)
        for c, h, w, a in (("dim", "维度", 130, "w"),
                           ("val", "当前数据", 560, "w"),
                           ("score", "得分", 70, "center"),
                           ("note", "解读", 430, "w")):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor=a)
        tv.pack(fill=tk.BOTH, expand=True, pady=(8, 4))
        tv.tag_configure("good", foreground="#2E7D32")
        tv.tag_configure("mid", foreground="#F57F17")
        tv.tag_configure("bad", foreground="#C62828")

        pitfalls = tk.Label(
            body, text="", bg="#FAFAFA", fg="#B71C1C", font=("", 10),
            justify="left", anchor="w", padx=8, pady=6, wraplength=1300)
        pitfalls.pack(fill=tk.X)

        def _build():
            try:
                s = _emo_snapshot()
                h = _emo_heat(s)
            except Exception as e:
                messagebox.showerror("情绪判定失败", str(e))
                return
            big.configure(text=f"{h['score']:.0f}", fg=h["tone"])
            last["h"] = h
            verdict.configure(text=h["verdict"], fg=h["tone"])
            advice.configure(text=h["advice"])
            for t in tv.get_children():
                tv.delete(t)
            rows = [
                ("① 赚钱效应 40%",
                 f"涨停 {h['lu']} / 跌停 {h['ld']}（净 {h['net']:+d}）｜"
                 f"妖股池平均 {h['avgp']:+.2f}%｜连板最高 {h['maxb']} 板，"
                 f"2 板以上 {h['n2']} 只",
                 h["d1"],
                 "涨停溢价高、连板能晋级 = 接力意愿强；"
                 "涨停少、跌停多 = 情绪在退"),
                ("② 高位承接 20%",
                 (f"3 板以上平均 {h['highp']:+.2f}% vs 全池 {h['avgp']:+.2f}%｜"
                  if h["highp"] is not None else "3 板以上样本不足｜") +
                 (f"指数量能 {h['volx']:.2f}× 20 日均量"
                  if h["volx"] else "量能数据缺失"),
                 h["d2"],
                 "高位票还能被顶住 = 风险偏好高；只敢做低位补涨 = 转冷"),
                ("③ 题材扩散 25%",
                 f"主线板块（≥65 分）{h['main_n']} / {h['sec_n']} 个｜" +
                 (f"板块内上涨家数占比 {h['up_share']:.0f}%"
                  if h["up_share"] is not None else "板块涨跌家数缺失"),
                 h["d3"],
                 "有跟风、有新面孔加入 = 扩散；只剩一两个龙头独舞 = 收敛"),
                ("④ 时间节奏 15%",
                 f"妖股情绪：{h['mood'] or '—'}｜"
                 f"统计 {datetime.now().strftime('%H:%M')}",
                 h["d4"],
                 "早盘抢筹、尾盘敢持股 = 温度高；连续高潮后要看一次分歧能否修复"),
            ]
            for dim, val, sc, note in rows:
                tag = "good" if sc >= 70 else ("bad" if sc < 45 else "mid")
                tv.insert("", "end", values=(dim, val, f"{sc:.0f}", note),
                          tags=(tag,))
            pitfalls.configure(
                text="两个坑：① 把「指数红」当情绪好——指数可能只是权重护盘；"
                     f"今日上涨 {h['up']} / 下跌 {h['dn']}，家数比 {h['ratio']:.2f}，"
                     f"指数与家数是否背离请看这里。"
                     " ② 把「个股涨」当情绪好——单票独立行情不代表整体赚钱效应，"
                     f"妖股池平均 {h['avgp']:+.2f}% 才是整体的体温。")

        last = {}
        sv_lab = tk.Label(bar, text="", bg="#FFF3E0", fg="#2E7D32",
                          font=("", 9))
        sv_lab.pack(side=tk.RIGHT, padx=4)

        def _save():
            h = last.get("h")
            if not h:
                try:
                    h = _emo_heat(_emo_snapshot())
                except Exception as e:
                    messagebox.showerror("入库失败", str(e))
                    return
            try:
                from ui.tab_certainty import _scan_cache_save
                _scan_cache_save("emo", {
                    "score": h["score"], "verdict": h["verdict"],
                    "advice": h["advice"], "lu": h["lu"], "ld": h["ld"],
                    "avgp": h["avgp"], "maxb": h["maxb"], "mood": h["mood"],
                    "main_n": h["main_n"], "sec_n": h["sec_n"]})
                sv_lab.configure(
                    text=f"💾 已入库 {datetime.now().strftime('%H:%M')}")
            except Exception as e:
                messagebox.showerror("入库失败", str(e))

        _build()

    # ══════════ K线里的情绪与资金 ══════════
    def _emo_kline_tab(self, nb, parent):
        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="📈 K线情绪与资金")
        bar = tk.Frame(f, bg="#FFF3E0")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="📈 同一根K线：上=情绪(火)　下=资金(柴)　均线/风警线=指标(灰)",
                 bg="#FFF3E0", fg="#E65100", font=("", 11, "bold")).pack(
            side=tk.LEFT, padx=8, pady=5)
        ttk.Button(bar, text="❓ 三者区别",
                   command=lambda: self._emo_text_popup(
                       f, "📈 K线里的情绪与资金", _EMO_KLINE_HELP)).pack(
            side=tk.RIGHT, padx=6, pady=4)
        cb_var = tk.StringVar()
        cb = ttk.Combobox(bar, textvariable=cb_var, width=22, state="readonly")
        cb.pack(side=tk.RIGHT, padx=6, pady=4)
        tk.Label(bar, text="妖股池:", bg="#FFF3E0", fg="#6D4C41").pack(
            side=tk.RIGHT, padx=(8, 2))
        code_var = tk.StringVar(value="603370")
        ttk.Entry(bar, textvariable=code_var, width=9).pack(
            side=tk.RIGHT, padx=2, pady=4)
        draw_btn = ttk.Button(bar, text="📈 画图")
        draw_btn.pack(side=tk.RIGHT, padx=6, pady=4)

        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        left = tk.Frame(body, bg="#FFFFFF")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        right = tk.Frame(body, bg="#FFFFFF", width=420)
        right.pack(side=tk.LEFT, fill=tk.BOTH, padx=(8, 0))
        right.pack_propagate(False)

        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig = Figure(figsize=(8.6, 5.2), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, left)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        tk.Label(right, text="逐日读盘：情绪 / 资金 / 结论", bg="#FFFFFF",
                 fg="#E65100", font=("", 11, "bold"), anchor="w").pack(fill=tk.X)
        tv = ttk.Treeview(right, columns=("d", "pct", "vx", "e", "c", "k"),
                          show="headings", height=16)
        for c, h, w, a in (("d", "日期", 78, "center"),
                           ("pct", "涨跌%", 60, "center"),
                           ("vx", "量能×", 54, "center"),
                           ("e", "情绪", 60, "center"),
                           ("c", "资金", 50, "center"),
                           ("k", "结论", 190, "w")):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor=a)
        tv.pack(fill=tk.BOTH, expand=True)
        tv.tag_configure("hot", foreground="#C62828")
        tv.tag_configure("cold", foreground="#1565C0")

        state = {"code": "603370", "name": ""}

        def _fill_combo():
            try:
                s = _emo_snapshot()
                vals = [f"{d.get('name', '')} {str(d.get('code', '')).zfill(6)}"
                        for d in s["disc"]]
                cb["values"] = vals
                if vals:
                    cb.current(0)
            except Exception:
                pass

        def _pick(_e=None):
            v = cb_var.get()
            if not v:
                return
            parts = v.split()
            if parts:
                code_var.set(parts[-1])

        def _draw(silent=False):
            code = (code_var.get() or "").strip()
            if not code.isdigit() or len(code) != 6:
                if not silent:
                    messagebox.showwarning("代码有误", "请输入 6 位股票代码")
                return
            name = ""
            try:
                import requests
                sym = ("sh" if code.startswith(("6", "9")) else "sz") + code
                r = requests.get(f"https://qt.gtimg.cn/q={sym}", timeout=6,
                                 headers={"User-Agent": "Mozilla/5.0",
                                          "Referer": "https://gu.qq.com/"})
                txt = r.content.decode("gbk", "ignore")
                name = txt.split("~")[1] if "~" in txt else ""
            except Exception:
                pass
            df = _cert_df(code, 260)
            if df is None:
                if not silent:
                    messagebox.showerror("取数失败", f"{code} K线未取到")
                return
            state["code"], state["name"] = code, name or code
            try:
                _emo_chart(fig, df, code, name or code)
                canvas.draw()
            except Exception as e:
                if not silent:
                    messagebox.showerror("画图失败", str(e))
                else:
                    print(f"[情绪K线] 画图失败: {e}", flush=True)
                return
            marks = _emo_marks(df, code, name)
            for t in tv.get_children():
                tv.delete(t)
            for m in marks[-16:][::-1]:
                tv.insert("", "end", values=(
                    m["date"], f"{m['pct']:+.2f}",
                    f"{m['vx']:.2f}" if m["vx"] else "—",
                    m["tag_e"] or "—", m["tag_c"] or "—", m["concl"]),
                    tags=("hot" if m["limit"] else
                          ("cold" if m["tag_c"] == "缩" else ""),))

        cb.bind("<<ComboboxSelected>>", _pick)
        draw_btn.config(command=_draw)
        _fill_combo()
        try:
            _draw(silent=True)
        except Exception as e:
            print(f"[情绪K线] 默认画图失败: {e}", flush=True)
