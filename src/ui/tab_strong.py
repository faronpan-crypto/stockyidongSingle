# -*- coding: utf-8 -*-
"""🐉 获取强龙：合力 / 确定性 / 龙头 / 情绪 四源入库 + 刷新 + 汇总打分

流程（数据闭环）：
  1. 四个数据源各自有「库存」（同一交易日盘外复用，盘中每次刷新）
  2. 勾选 = 本次强制刷新；未勾选 = 优先读库存，没库存才取数
  3. 汇总：综合分 = 确定性 30% + 龙头 30% + 合力 20% + 情绪环境 20%
     并对每只票打标签、写原因，输出强龙榜
  4. 汇总结果本身也入库（strong），下次可直接看
"""
import os
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

try:
    from ui.tab_certainty import (_cert_ctx, _cert_df, _cert_scan_all,
                                  _scan_cache_load, _scan_cache_save,
                                  _scan_cache_ts)
    from ui.tab_dragon import _leader_scan_mainline, _leader_scan_yaogu
    from ui.tab_emotion_insight import _emo_snapshot, _emo_heat
    from ui.tab_kelly import _heli_judge, _sector_stocks
except Exception:  # 兼容以 src 为根启动
    from src.ui.tab_certainty import (_cert_ctx, _cert_df, _cert_scan_all,
                                      _scan_cache_load, _scan_cache_save,
                                      _scan_cache_ts)
    from src.ui.tab_dragon import _leader_scan_mainline, _leader_scan_yaogu
    from src.ui.tab_emotion_insight import _emo_snapshot, _emo_heat
    from src.ui.tab_kelly import _heli_judge, _sector_stocks

_STRONG_HELP = """【🐉 强龙汇总口径】

一、四个数据源各自独立入库
  · 🧩 合力：大盘/板块/妖股合力分 + 板块成分股合力分（主线是否在扩散）
  · 🎯 确定性：形态 × 量能 × 位置 × 环境 × 赔率 打分（这一笔值不值得做）
  · 🐲 龙头：持续性 / 强度 / 关注度 / 承接 / 位置 五维龙头分（它是不是核心）
  · 🌡 情绪：赚钱效应 / 高位承接 / 扩散 / 节奏四维情绪温度（今天能不能做）
  库存按「交易日 + 盘外/盘中」标记：同一交易日收盘后重复打开直接复用，
  进入新交易日或盘中会重新取数；勾选「更新」则强制刷新。

二、综合分（缺项按已有权重重算，不补中性分）
  综合 = 确定性 30% + 龙头 30% + 合力 20% + 情绪环境 20%
  · 确定性：30%  —— 决定「这一笔的赔率与胜率」
  · 龙头：30%    —— 决定「它是不是资金共识的核心」
  · 合力：20%    —— 板块合力分与个股合力分均值，决定「顺不顺风」
  · 情绪：20%    —— 全局情绪温度，同一天所有票共用，决定「敢不敢上仓位」

三、标签规则
  确定性 A/B/C：≥80 / 65~79 / 50~64
  龙头确立 / 准龙头：≥80 / 65~79
  主线·板块名：来自主线合力前 4 个板块的成分股
  妖股池：来自妖股合力 disc 池
  量能 ≥1.5×、盈亏比 ≥2、位置 45~75%（主升段）
  ⚠该强不强：放量滞涨 / 冲高回落 / 天量收盘偏弱
  ⚠数据不全：四个维度里少于 3 个有数据

四、怎么用
  · 综合分 ≥80 且无 ⚠ 标签 → 强龙首选，按确定性给的止损/目标执行
  · 80 分但带「该强不强」→ 降一档，等次日承接修复再上
  · 只有龙头分高、确定性低 → 观察不追（共识还在，但买点不好）
  · 只有确定性高、龙头低 → 短线可做，但别当主线核心拿
  · 情绪环境 <50 → 所有票的仓位整体降一档

⚠ 汇总分只是把四个角度摆到一起，不改变任何单一维度的口径，
  更不是买卖建议。股市有风险。
"""


def _news_web(name, code, limit=15):
    """网络资讯：东财搜索（资讯/龙虎榜/研报）+ 东财公告。"""
    import requests
    out, seen = [], set()

    def add(title, url, src, tm):
        t = (title or "").strip()
        if not t or t in seen:
            return
        seen.add(t)
        out.append({"title": t, "url": url or "", "source": src or "网络",
                    "time": str(tm or "")[:16]})

    hdr = {"User-Agent": "Mozilla/5.0", "Referer": "https://so.eastmoney.com/"}
    try:
        param = {"uid": "", "keyword": name,
                 "type": ["cmsArticleWebOld"], "client": "web",
                 "clientType": "web", "clientVersion": "curr",
                 "param": {"cmsArticleWebOld": {
                     "searchScope": "default", "sort": "time",
                     "pageIndex": 1, "pageSize": limit,
                     "preTag": "", "postTag": ""}}}
        r = requests.get("https://search-api-web.eastmoney.com/search/jsonp",
                         params={"cb": "jQuery",
                                 "param": json.dumps(param, ensure_ascii=False)},
                         timeout=8, headers=hdr)
        txt = r.text
        j = json.loads(txt[txt.index("(") + 1:txt.rindex(")")])
        for x in (j.get("result", {}).get("cmsArticleWebOld") or [])[:limit]:
            add(x.get("title"), x.get("url"),
                x.get("mediaName") or "东财资讯", x.get("date"))
    except Exception as e:
        print(f"[强龙] 网络资讯失败: {e}", flush=True)
    try:
        r = requests.get(
            "https://np-anotice-stock.eastmoney.com/api/security/ann",
            params={"sr": -1, "page_size": 8, "page_index": 1,
                    "ann_type": "A", "client_source": "web",
                    "stock_list": code}, timeout=8, headers=hdr)
        for x in ((r.json().get("data") or {}).get("list") or [])[:8]:
            art = x.get("art_code") or ""
            add(x.get("title"),
                (f"https://data.eastmoney.com/notices/detail/{code}/{art}.html"
                 if art else ""),
                "公告", x.get("notice_date"))
    except Exception as e:
        print(f"[强龙] 公告获取失败: {e}", flush=True)
    out.sort(key=lambda r: r["time"], reverse=True)
    return out[:limit]


_NEWS_POS = ["涨停", "中标", "订单", "增持", "回购", "净利润", "预增", "超预期",
             "合作", "获批", "涨价", "提价", "净买入", "创新高", "签约", "扩产",
             "分红", "扭亏", "上调", "龙虎榜", "机构调研", "突破", "量产"]
_NEWS_NEG = ["跌停", "减持", "亏损", "处罚", "问询", "退市", "风险提示", "诉讼",
             "质押", "解禁", "商誉", "下调", "预亏", "立案", "终止", "违规",
             "爆仓", "闪崩", "警示函", "被查", "停牌", "诉讼"]


def _news_sent(title, body):
    """标题+正文关键词打分：返回 (分数, 方向, 命中利好, 命中利空)。"""
    t = (title or "") + " " + (body or "")[:600]
    p = [w for w in _NEWS_POS if w in t]
    n = [w for w in _NEWS_NEG if w in t]
    sc = max(-100, min(100, len(p) * 22 - len(n) * 26))
    return sc, ("利好" if sc > 10 else "利空" if sc < -10 else "中性"), p, n


def _news_body(url, title):
    """从本地资讯库取正文（按标题或链接匹配）。"""
    try:
        import sqlite3
        from data.db import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT content FROM crawled_articles WHERE title=? LIMIT 1",
            (title,)).fetchone()
        if not row and url:
            row = conn.execute(
                "SELECT content FROM crawled_articles WHERE url=? LIMIT 1",
                (url,)).fetchone()
        conn.close()
        return (row[0] or "").strip() if row else ""
    except Exception:
        return ""


def _no_emoji(s):
    """去掉 matplotlib/CJK 字体不支持的 emoji 与符号。"""
    out = []
    for ch in str(s or ""):
        o = ord(ch)
        if 0x1F000 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF:
            continue
        out.append(ch)
    return "".join(out).replace("⚠", "!").strip()


def _sec_of(src, sec=None):
    """从来源字符串里解析板块名。"""
    if sec:
        return sec
    s = str(src or "")
    if s.startswith("主线·"):
        return s[3:].split(" ")[0]
    return ""


def _heli_collect():
    """合力：大盘 / 板块 / 妖股 三源。"""
    try:
        r = _heli_judge()
    except Exception as e:
        print(f"[强龙] 合力取数失败: {e}", flush=True)
        r = {}
    return {"date": r.get("date", ""),
            "market": r.get("market") or {},
            "sectors": r.get("sectors") or [],
            "sector_avg": r.get("sector_avg"),
            "yaogu": r.get("yaogu") or {}}


def _emo_collect():
    try:
        s = _emo_snapshot()
        h = _emo_heat(s)
        return {"score": h["score"], "verdict": h["verdict"],
                "advice": h["advice"], "lu": h["lu"], "ld": h["ld"],
                "avgp": h["avgp"], "maxb": h["maxb"], "mood": h["mood"],
                "main_n": h["main_n"], "sec_n": h["sec_n"]}
    except Exception as e:
        print(f"[强龙] 情绪取数失败: {e}", flush=True)
        return {}


def _merge(cert, lm, ly, heli, emo, stock_cache=None):
    """四源合并：打标签 + 综合分 + 原因。"""
    pool = {}
    stock_cache = stock_cache if stock_cache is not None else {}

    def ensure(code, name):
        d = pool.get(code)
        if not d:
            d = {"code": code, "name": name, "tags": [], "reasons": [],
                 "src": [], "cert": None, "lead": None, "heli": None,
                 "sec": "", "px": None, "rr": None, "stop": None,
                 "stop_pct": None, "target": None, "volx": None,
                 "pos60": None, "grade": "", "type": ""}
            pool[code] = d
        elif name and not d["name"]:
            d["name"] = name
        return d

    # ① 确定性
    for r in (cert or []):
        d = ensure(r["code"], r["name"])
        d["cert"] = r["score"]
        d["grade"] = r["grade"]
        d["type"] = r["type"]
        d["px"] = r["px"]
        d["rr"] = r["rr"]
        d["stop"], d["stop_pct"] = r["stop"], r["stop_pct"]
        d["target"] = r["target"]
        d["volx"] = r["volx"]
        d["pos60"] = r["pos60"]
        d["sec"] = d["sec"] or _sec_of(r.get("src"))
        d["src"].append("确定性")
        d["reasons"].append(
            f"确定性 {r['score']:.0f}（{r['type']}·{r['grade']}），"
            f"止损 {r['stop']:.2f}（-{r['stop_pct']:.1f}%）、"
            f"盈亏比 {r['rr']:.1f}:1")
        if r["score"] >= 80:
            d["tags"].append("确定性A")
        elif r["score"] >= 65:
            d["tags"].append("确定性B")
        elif r["score"] >= 50:
            d["tags"].append("确定性C")

    # ② 龙头（主线 + 妖股）
    for rows in (lm or [], ly or []):
        for r in rows:
            d = ensure(r["code"], r["name"])
            if d["lead"] is None or r["score"] > d["lead"]:
                d["lead"] = r["score"]
            d["sec"] = d["sec"] or _sec_of(r.get("src"), r.get("sec"))
            if "龙头" not in " ".join(d["src"]):
                d["src"].append("龙头")
            if d["px"] is None:
                d["px"] = r["px"]
                d["rr"] = d["rr"] if d["rr"] is not None else r["rr"]
                d["volx"] = d["volx"] if d["volx"] is not None else r["volx"]
                d["pos60"] = d["pos60"] if d["pos60"] is not None else r["pos60"]
                d["stop"], d["stop_pct"] = r["stop"], r["stop_pct"]
                d["target"] = r["target"]
            d["reasons"].append(
                f"{r['type']} {r['score']:.0f}（{r['grade']}）：" +
                "、".join(r["why"][:2]))
            if r["score"] >= 80:
                d["tags"].append("龙头确立")
            elif r["score"] >= 65:
                d["tags"].append("准龙头")
            if r.get("weak"):
                d["tags"].append("⚠该强不强")
            if r["type"] == "妖股龙头":
                d["tags"].append("妖股池")

    # ③ 合力（板块分 + 个股合力分）
    secmap = {s.get("name"): s for s in (heli.get("sectors") or [])}
    for d in pool.values():
        s = secmap.get(d["sec"]) if d["sec"] else None
        sec_sc = s.get("score") if s else None
        st_sc = None
        if d["sec"]:
            if d["sec"] not in stock_cache:
                try:
                    stock_cache[d["sec"]] = {
                        x["code"]: x for x in _sector_stocks(d["sec"], limit=12)}
                except Exception:
                    stock_cache[d["sec"]] = {}
            x = (stock_cache[d["sec"]] or {}).get(d["code"])
            if x:
                st_sc = x.get("score")
        vals = [v for v in (sec_sc, st_sc) if v is not None]
        if vals:
            d["heli"] = sum(vals) / len(vals)
            d["src"].append("合力")
            d["reasons"].append(
                (f"板块「{d['sec']}」合力 {sec_sc:.0f}" if sec_sc is not None
                 else "板块合力缺失") +
                (f"，个股合力 {st_sc:.0f}" if st_sc is not None else "") +
                ("（主线在扩散）" if (sec_sc or 0) >= 65 else ""))
            if (sec_sc or 0) >= 65 and d["sec"]:
                d["tags"].append(f"主线·{d['sec']}")
            elif d["sec"]:
                d["tags"].append(f"非主线·{d['sec']}")

    # ④ 情绪（全局）
    emo_sc = emo.get("score")
    for d in pool.values():
        dims = [(d["cert"], 0.30), (d["lead"], 0.30),
                (d["heli"], 0.20), (emo_sc, 0.20)]
        num = sum(v * w for v, w in dims if v is not None)
        den = sum(w for v, w in dims if v is not None)
        d["score"] = round(num / den, 1) if den else 0.0
        d["cover"] = sum(1 for v, _ in dims if v is not None)
        d["_env"] = emo_sc
        if d["cover"] <= 2:
            d["tags"].append("⚠数据不全")
        if emo_sc is not None:
            d["reasons"].append(
                f"情绪环境 {emo_sc:.0f}（{emo.get('verdict', '')}）")
        if d["rr"] is not None and d["rr"] >= 2:
            d["tags"].append(f"盈亏比{d['rr']:.1f}")
        if d["volx"] is not None and d["volx"] >= 1.5:
            d["tags"].append(f"量能{d['volx']:.1f}×")
        if d["pos60"] is not None and 45 <= d["pos60"] <= 75:
            d["tags"].append("主升段位置")
        elif d["pos60"] is not None and d["pos60"] > 85:
            d["tags"].append("位置透支")
        d["reasons"].append(
            f"综合 {d['score']:.1f} = 确定性 {d['cert'] if d['cert'] is not None else '—'}"
            f"·30% + 龙头 {d['lead'] if d['lead'] is not None else '—'}·30% + "
            f"合力 {d['heli']:.0f}·20% + 情绪 {emo_sc if emo_sc is not None else '—'}·20%"
            if d["heli"] is not None else
            f"综合 {d['score']:.1f}（部分维度缺失，按已有权重重算）")

    out = sorted(pool.values(), key=lambda x: -x["score"])
    for k, d in enumerate(out):
        d["rank"] = k + 1
        d["tag_txt"] = " · ".join(dict.fromkeys(d["tags"]))
    return out


class StrongStockMixin:
    """🐉 获取强龙"""

    def _show_strong(self, parent=None):
        try:
            if parent is not None:
                win = parent
            else:
                try:
                    win = self._safe_toplevel(self.root)
                except Exception:
                    win = tk.Toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        try:
            win.title("🐉 获取强龙 · 合力 / 确定性 / 龙头 / 情绪 → 打标签打分选股")
            win.geometry("1500x900")
        except Exception:
            pass
        head = tk.Frame(win, bg="#004D40")
        head.pack(fill=tk.X)
        tk.Label(head, text="🐉 获取强龙", bg="#004D40", fg="#FFFFFF",
                 font=("", 14, "bold")).pack(side=tk.LEFT, padx=12, pady=7)
        tk.Label(head, text="四源入库 → 勾选刷新或读库存 → 合并打分 → 强龙榜 + 原因",
                 bg="#004D40", fg="#B2DFDB",
                 font=("", 11)).pack(side=tk.LEFT, padx=8)

        def _open_hf_strong():
            """⚡ 强龙榜选中标的 → 高频参与度弹窗"""
            import re as _re
            code = None
            try:
                s = tv.selection()
                if s:
                    vals = tv.item(s[0], "values") or ()
                    for v in vals:
                        m = _re.search(r"(\d{6})", str(v))
                        if m:
                            code = m.group(1)
                            break
            except Exception:
                code = None
            try:
                from ui.hf_participation import show_hf_participation
            except Exception:
                from src.ui.hf_participation import show_hf_participation
            show_hf_participation(win, [], mode="strong", focus=code)

        tk.Button(head, text="⚡ 高频参与度", bg="#00897B", fg="white",
                  font=("", 11, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=_open_hf_strong).pack(side=tk.RIGHT, padx=12, pady=7)

        top = tk.Frame(win, bg="#E0F2F1")
        top.pack(fill=tk.X, padx=6, pady=6)
        src_defs = [("heli", "🧩 合力"), ("cert", "🎯 确定性"),
                    ("leader", "🐲 龙头"), ("emo", "🌡 情绪")]
        vars_ = {}
        st_labs = {}
        for i, (key, label) in enumerate(src_defs):
            box = tk.Frame(top, bg="#E0F2F1")
            box.pack(side=tk.LEFT, padx=(10 if i == 0 else 16))
            v = tk.BooleanVar(value=False)
            vars_[key] = v
            tk.Checkbutton(box, text=label, variable=v, bg="#E0F2F1",
                           fg="#004D40", font=("", 11, "bold"),
                           activebackground="#E0F2F1",
                           selectcolor="#FFFFFF").pack(anchor="w")
            lab = tk.Label(box, text="库存：无", bg="#E0F2F1", fg="#607D8B",
                           font=("", 9), anchor="w")
            lab.pack(anchor="w")
            st_labs[key] = lab

        btns = tk.Frame(top, bg="#E0F2F1")
        btns.pack(side=tk.RIGHT, padx=10)
        run_btn = ttk.Button(btns, text="🚀 获取并汇总")
        run_btn.pack(side=tk.RIGHT, padx=4)
        ttk.Button(btns, text="❓ 口径",
                   command=lambda: self._cert_help_dialog(
                       win, "🐉 强龙汇总口径", _STRONG_HELP)).pack(
            side=tk.RIGHT, padx=4)
        prog = tk.Label(top, text="勾选=强制刷新；不勾=优先读库存",
                        bg="#E0F2F1", fg="#00695C", font=("", 9))
        prog.pack(side=tk.LEFT, padx=12)

        nb = ttk.Notebook(win)
        nb.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        # ── Tab1 强龙榜 ──
        f1 = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f1, text="🏆 强龙榜")
        cols = ("rank", "name", "code", "score", "cert", "lead", "heli",
                "tag", "src")
        heads = ("#", "名称", "代码", "综合", "确定性", "龙头", "合力",
                 "标签", "来源")
        widths = (36, 84, 60, 56, 64, 56, 56, 420, 110)
        pane = tk.PanedWindow(f1, orient=tk.VERTICAL, sashwidth=6,
                              bg="#ECEFF1", bd=0)
        pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        tvw = tk.Frame(pane, bg="#FFFFFF")
        tv = ttk.Treeview(tvw, columns=cols, show="headings", height=14)
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c in ("name", "tag", "src")
                      else "center")
        tv.pack(fill=tk.BOTH, expand=True)
        pane.add(tvw, height=320)
        tv.tag_configure("A", background="#E8F5E9", foreground="#1B5E20")
        tv.tag_configure("B", background="#F1F8E9", foreground="#33691E")
        tv.tag_configure("C", background="#FFFDE7", foreground="#F57F17")
        tv.tag_configure("D", background="#FFEBEE", foreground="#B71C1C")
        why = tk.Text(pane, height=7, wrap="word", font=("", 10), bg="#FAFAFA",
                      relief="flat", padx=10, pady=6)
        why.tag_configure("h", foreground="#004D40", font=("", 11, "bold"))
        why.tag_configure("ok", foreground="#2E7D32")
        why.tag_configure("bad", foreground="#C62828")
        pane.add(why, height=120)

        # ── 消息/资讯（与选股联动） ──
        nf = tk.Frame(pane, bg="#FFFFFF")
        nbar = tk.Frame(nf, bg="#FFF8E1")
        nbar.pack(fill=tk.X)
        tk.Label(nbar, text="📰 个股消息 / 资讯（点选上方股票自动联动）",
                 bg="#FFF8E1", fg="#E65100",
                 font=("", 10, "bold")).pack(side=tk.LEFT, padx=8)
        net_var = tk.BooleanVar(value=False)
        tk.Checkbutton(nbar, text="同时从网络获取", variable=net_var,
                       bg="#FFF8E1", fg="#5D4037", selectcolor="#FFFFFF",
                       activebackground="#FFF8E1",
                       font=("", 9)).pack(side=tk.LEFT, padx=6)
        nst = tk.Label(nbar, text="", bg="#FFF8E1", fg="#8D6E63", font=("", 9))
        nst.pack(side=tk.LEFT, padx=8)
        ttk.Button(nbar, text="🔄 重新获取").pack(side=tk.RIGHT, padx=6, pady=3)
        tk.Label(nbar, text="双击打开链接", bg="#FFF8E1", fg="#BCAAA4",
                 font=("", 8)).pack(side=tk.RIGHT, padx=6)
        ncols = ("time", "src", "title")
        hp = tk.PanedWindow(nf, orient=tk.HORIZONTAL, sashwidth=5,
                            bg="#ECEFF1", bd=0)
        hp.pack(fill=tk.BOTH, expand=True)
        lf = tk.Frame(hp, bg="#FFFFFF")
        ntv = ttk.Treeview(lf, columns=ncols, show="headings", height=7)
        for c, h, w in zip(ncols, ("时间", "来源", "标题"), (128, 90, 560)):
            ntv.heading(c, text=h)
            ntv.column(c, width=w, anchor="w")
        ntv.tag_configure("web", foreground="#1565C0")
        ntv.tag_configure("ann", foreground="#6A1B9A")
        ntv.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        hp.add(lf, width=780)

        rf = tk.Frame(hp, bg="#FFFDE7")
        rbar = tk.Frame(rf, bg="#FFFDE7")
        rbar.pack(fill=tk.X)
        tk.Label(rbar, text="📄 消息详情 + 情绪面解读", bg="#FFFDE7",
                 fg="#E65100", font=("", 10, "bold")).pack(side=tk.LEFT, padx=6)
        ttk.Button(rbar, text="🤖 AI 解读").pack(side=tk.RIGHT, padx=6, pady=2)
        dtw = tk.Frame(rf, bg="#FFFDE7")
        dtw.pack(fill=tk.BOTH, expand=True)
        dtxt = tk.Text(dtw, wrap="word", font=("", 10), bg="#FFFDE7",
                       relief="flat", padx=8, pady=6)
        dsb = ttk.Scrollbar(dtw, orient="vertical", command=dtxt.yview)
        dtxt.configure(yscrollcommand=dsb.set)
        dsb.pack(side=tk.RIGHT, fill=tk.Y)
        dtxt.pack(fill=tk.BOTH, expand=True)
        dtxt.tag_configure("h", foreground="#E65100", font=("", 11, "bold"))
        dtxt.tag_configure("pos", foreground="#C62828")
        dtxt.tag_configure("neg", foreground="#2E7D32")
        dtxt.tag_configure("dim", foreground="#78909C")
        dtxt.tag_configure("ok", foreground="#00695C")
        hp.add(rf, width=640)
        pane.add(nf, height=250)

        # ── Tab2 标签明细 ──
        f2 = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f2, text="🏷 标签明细")
        cols2 = ("name", "code", "cert", "lead", "heli", "env", "cover", "tag")
        heads2 = ("名称", "代码", "确定性", "龙头", "合力", "环境", "维度",
                  "全部标签")
        widths2 = (86, 62, 70, 62, 62, 62, 56, 760)
        tv2 = ttk.Treeview(f2, columns=cols2, show="headings")
        for c, h, w in zip(cols2, heads2, widths2):
            tv2.heading(c, text=h)
            tv2.column(c, width=w, anchor="w" if c in ("name", "tag")
                       else "center")
        tv2.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # ── Tab3 口径 ──
        f3 = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f3, text="📖 打分口径")
        wrap = tk.Frame(f3)
        wrap.pack(fill=tk.BOTH, expand=True)
        t = tk.Text(wrap, wrap="word", font=("", 11), padx=14, pady=10,
                    relief="flat")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        t.pack(fill=tk.BOTH, expand=True)
        t.insert("1.0", _STRONG_HELP)
        t.config(state="disabled")

        state = {"rows": {}, "busy": False}

        def _refresh_status():
            try:
                h = _scan_cache_load("heli")
                st_labs["heli"].configure(
                    text="库存：" + (f"{len(h.get('sectors') or [])} 板块｜"
                                    f"{_scan_cache_ts('heli')}" if h else "无"))
                c = _scan_cache_load("certainty")
                st_labs["cert"].configure(
                    text="库存：" + (f"{len(c)} 只｜{_scan_cache_ts('certainty')}"
                                    if c else "无"))
                m = _scan_cache_load("leader_main")
                y = _scan_cache_load("leader_yaogu")
                if m or y:
                    st_labs["leader"].configure(
                        text=f"库存：主线 {len(m or [])} / 妖股 {len(y or [])}｜"
                             f"{_scan_cache_ts('leader_main')}")
                else:
                    st_labs["leader"].configure(text="库存：无")
                e = _scan_cache_load("emo")
                st_labs["emo"].configure(
                    text="库存：" + (f"{e.get('score', 0):.0f} "
                                    f"{e.get('verdict', '')}｜"
                                    f"{_scan_cache_ts('emo')}" if e else "无"))
            except Exception as ex:
                print(f"[强龙] 状态刷新失败: {ex}", flush=True)

        def _fill(rows):
            state["rows"].clear()
            for t_ in tv.get_children():
                tv.delete(t_)
            for t_ in tv2.get_children():
                tv2.delete(t_)
            for d in rows:
                state["rows"][d["code"]] = d
                tv.insert("", "end", iid=d["code"], values=(
                    d["rank"], d["name"], d["code"], f"{d['score']:.1f}",
                    "—" if d["cert"] is None else f"{d['cert']:.0f}",
                    "—" if d["lead"] is None else f"{d['lead']:.0f}",
                    "—" if d["heli"] is None else f"{d['heli']:.0f}",
                    d["tag_txt"], "+".join(dict.fromkeys(d["src"]))),
                    tags=("A" if d["score"] >= 80 else
                          "B" if d["score"] >= 65 else
                          "C" if d["score"] >= 50 else "D",))
                tv2.insert("", "end", values=(
                    d["name"], d["code"],
                    "—" if d["cert"] is None else f"{d['cert']:.0f}",
                    "—" if d["lead"] is None else f"{d['lead']:.0f}",
                    "—" if d["heli"] is None else f"{d['heli']:.0f}",
                    d.get("_env", "—") if d.get("_env") is not None else "—",
                    d["cover"], d["tag_txt"]))
            kids = tv.get_children()
            if kids:
                def _first():
                    try:
                        tv.selection_set(kids[0])
                        tv.see(kids[0])
                    except Exception:
                        pass
                tv.after(120, _first)

        def _show_why(_e=None):
            s = tv.selection()
            if not s:
                return
            d = state["rows"].get(s[0])
            if not d:
                return
            why.config(state="normal")
            why.delete("1.0", "end")
            why.insert("end", f"{d['name']}（{d['code']}）　综合 "
                              f"{d['score']:.1f}　排名 {d['rank']}\n", "h")
            why.insert("end", "标签：" + (d["tag_txt"] or "—") + "\n")
            for k, x in enumerate(d["reasons"], 1):
                why.insert("end", f"{k}. {x}\n",
                           "bad" if "⚠" in x else "ok")
            why.config(state="disabled")
            _load_news(d["code"], d["name"])

        news_state = {"code": "", "name": "", "urls": {}, "items": {},
                      "cur": None, "seq": 0}
        nq = queue.Queue()
        aq = queue.Queue()

        def _fill_news(items):
            for i in ntv.get_children():
                ntv.delete(i)
            news_state["urls"].clear()
            news_state["items"].clear()
            for it in items:
                src = it.get("source", "") or "—"
                tag = ("ann" if src == "公告" else
                       "web" if src in ("东财资讯", "网络") else "")
                iid = ntv.insert("", "end", values=(
                    it.get("time", ""), src, it.get("title", "")),
                    tags=(tag,) if tag else ())
                news_state["urls"][iid] = it.get("url", "")
                news_state["items"][iid] = it

        def _load_news(code, name, net=None):
            if not code:
                return
            news_state["code"], news_state["name"] = code, name
            news_state["seq"] += 1
            seq = news_state["seq"]
            nst.configure(text=f"读取「{name}」本地资讯库…", fg="#8D6E63")
            try:
                from ui.hotmoney_kline import _stock_news
                loc = _stock_news(name, code, 40)
            except Exception as e:
                loc = []
                print(f"[强龙] 本地资讯读取失败: {e}", flush=True)
            # 时间格式统一 + 标题命中优先
            from email.utils import parsedate_to_datetime
            for it in loc:
                tm = str(it.get("time", ""))
                if "," in tm and len(tm) > 12:
                    try:
                        it["time"] = parsedate_to_datetime(tm).strftime(
                            "%Y-%m-%d %H:%M")
                    except Exception:
                        try:
                            from datetime import datetime as _dt
                            it["time"] = _dt.strptime(
                                tm.strip(), "%a, %d %b %Y").strftime("%Y-%m-%d")
                        except Exception:
                            pass
                it["hit"] = (name in it.get("title", "") or
                             code in it.get("title", ""))
            loc.sort(key=lambda x: (not x.get("hit"), x.get("time", "")),
                     reverse=False)
            loc.sort(key=lambda x: x.get("hit", False), reverse=True)
            if seq != news_state["seq"]:
                return
            _fill_news(loc)
            if net is None:
                net = bool(net_var.get())
            if not net:
                nst.configure(
                    text=f"本地 {len(loc)} 条｜勾选「同时从网络获取」可补充网络资讯",
                    fg="#8D6E63")
                return
            nst.configure(text=f"本地 {len(loc)} 条｜网络获取中…", fg="#EF6C00")

            def work():
                try:
                    web = _news_web(name, code, 15)
                except Exception as e:
                    web = []
                    print(f"[强龙] 网络资讯失败: {e}", flush=True)
                nq.put((seq, loc, web))

            threading.Thread(target=work, daemon=True).start()

        def _poll_news():
            try:
                while True:
                    seq, loc, web = nq.get_nowait()
                    if seq != news_state["seq"]:
                        continue
                    merged, seen = [], set()
                    for it in (web or []) + (loc or []):
                        t = it.get("title", "")
                        if not t or t in seen:
                            continue
                        seen.add(t)
                        merged.append(it)
                    merged.sort(key=lambda r: (bool(r.get("hit")),
                                               r.get("time", "")),
                                reverse=True)
                    _fill_news(merged)
                    nst.configure(
                        text=f"本地 {len(loc)} + 网络 {len(web)} → 去重 "
                             f"{len(merged)} 条", fg="#2E7D32")
            except queue.Empty:
                pass
            try:
                win.after(400, _poll_news)
            except Exception:
                pass

        def _open_news(_e=None):
            s = ntv.selection()
            if not s:
                return
            u = news_state["urls"].get(s[0])
            if not u:
                nst.configure(text="该条没有可用链接", fg="#C62828")
                return
            import webbrowser
            webbrowser.open(u)

        def _show_news_detail(_e=None):
            s = ntv.selection()
            if not s:
                return
            it = news_state["items"].get(s[0])
            if not it:
                return
            news_state["cur"] = it
            d = state["rows"].get(news_state["code"]) or {}
            body = _news_body(it.get("url", ""), it.get("title", ""))
            sc, direc, pos, neg = _news_sent(it.get("title", ""), body)
            dtxt.config(state="normal")
            dtxt.delete("1.0", "end")
            dtxt.insert("end", (it.get("title") or "") + "\n", "h")
            dtxt.insert("end", f"{it.get('time', '')}　{it.get('source', '')}"
                              f"　{d.get('name', '')}（{news_state['code']}）\n\n",
                        "dim")
            if it.get("url"):
                dtxt.insert("end", it["url"] + "\n\n", "dim")
            dtxt.insert("end", "【正文】\n", "h")
            dtxt.insert("end", (body[:1500] if body else
                                "（本地库无正文，双击左侧条目可打开原文）")
                        + "\n\n", "" if body else "dim")
            dtxt.insert("end", "【情绪面解读】\n", "h")
            dtxt.insert("end", f"· 消息倾向：{direc}（{sc:+d}）\n",
                        "pos" if sc > 0 else "neg" if sc < 0 else "dim")
            if pos:
                dtxt.insert("end", f"· 命中利好词：{'、'.join(pos[:5])}\n", "pos")
            if neg:
                dtxt.insert("end", f"· 命中利空词：{'、'.join(neg[:5])}\n", "neg")
            direct = ((d.get("name") and d["name"] in it.get("title", ""))
                      or news_state["code"] in it.get("title", ""))
            dtxt.insert("end", "· 与个股关系：" +
                        ("标题直接点名，属于个股级消息\n" if direct else
                         "板块/市场层面提及，属于间接消息\n"), "dim")
            if d:
                dtxt.insert("end",
                            f"· 该股画像：强龙榜第 {d.get('rank')}｜综合 "
                            f"{d.get('score', 0):.1f}｜"
                            f"{d.get('tag_txt') or '—'}\n", "dim")
            emo = _scan_cache_load("emo") or {}
            es = emo.get("score")
            if es is not None:
                if es >= 75:
                    tip = "利好容易被资金放大，但高潮期也要防「利好兑现」"
                elif es <= 45:
                    tip = "利空杀伤更大，利好也常被当作减仓机会"
                else:
                    tip = "消息影响中性，按原有买卖点执行"
                dtxt.insert("end", f"· 情绪环境 {es:.0f}"
                                   f"（{emo.get('verdict', '')}）：{tip}\n",
                            "dim")
            if sc >= 40:
                dtxt.insert("end", "· 执行提示：偏正面，但只有落在「确定性买点」"
                                   "上才加仓，否则只跟踪\n", "ok")
            elif sc <= -40:
                dtxt.insert("end", "· 执行提示：偏负面，若同时出现放量滞涨或跌破"
                                   "止损位，直接减仓不等反抽\n", "neg")
            else:
                dtxt.insert("end", "· 执行提示：不要因为这条消息改变计划，继续按"
                                   "确定性买点/止损位执行\n", "ok")
            dtxt.config(state="disabled")

        def _ai_news():
            it = news_state["cur"]
            if not it:
                nst.configure(text="先点一条消息", fg="#C62828")
                return
            if not hasattr(self, "call_ai_model"):
                messagebox.showinfo("AI 解读", "当前环境不支持 AI 调用")
                return
            d = state["rows"].get(news_state["code"]) or {}
            body = _news_body(it.get("url", ""), it.get("title", ""))
            emo = _scan_cache_load("emo") or {}
            dtxt.config(state="normal")
            dtxt.insert("end", "\n【AI 情绪解读】\n⏳ 生成中…\n", "dim")
            dtxt.config(state="disabled")
            prompt = (
                "请基于下面这条消息，给出A股短线情绪面解读（不要编造事实，"
                "信息不足就说“信息不足”）：\n"
                f"消息标题：{it.get('title', '')}\n"
                f"来源/时间：{it.get('source', '')} / {it.get('time', '')}\n"
                f"正文节选：{body[:600] or '（无正文）'}\n"
                f"个股画像：{d.get('name', '')}（{news_state['code']}）"
                f" 强龙榜第{d.get('rank', '—')}名，综合{d.get('score', 0):.1f}，"
                f"{d.get('tag_txt') or '—'}\n"
                f"当前市场情绪：{emo.get('score', '—')}"
                f"（{emo.get('verdict', '—')}）\n"
                "输出三段，纯文本、每段不超过80字：\n"
                "1) 这条消息对个股是利好/利空/中性，关键依据是什么；\n"
                "2) 对短线情绪（接力意愿、板块地位）的影响；\n"
                "3) 对交易执行的含义（加仓/观察/减仓，并说明触发条件）。")

            def work():
                try:
                    txt = self.call_ai_model(
                        prompt,
                        system_prompt="你是严谨的A股短线情绪分析师，"
                                      "只基于给定消息与画像推断，不编造数据。",
                        max_tokens=500)
                except Exception as e:
                    txt = f"（AI 调用失败：{e}）"
                aq.put(txt)

            threading.Thread(target=work, daemon=True).start()

        def _poll_ai():
            try:
                while True:
                    txt = aq.get_nowait()
                    dtxt.config(state="normal")
                    dtxt.insert("end", txt.strip() + "\n", "ok")
                    dtxt.config(state="disabled")
            except queue.Empty:
                pass
            try:
                win.after(400, _poll_ai)
            except Exception:
                pass

        ntv.bind("<<TreeviewSelect>>", _show_news_detail)
        ntv.bind("<Double-1>", _open_news)
        for b in rbar.winfo_children():
            if isinstance(b, ttk.Button):
                b.config(command=_ai_news)
        win.after(400, _poll_ai)
        for b in nbar.winfo_children():
            if isinstance(b, ttk.Button):
                b.config(command=lambda: _load_news(
                    news_state["code"], news_state["name"], True))
        win.after(400, _poll_news)

        tv.bind("<<TreeviewSelect>>", _show_why)
        tv.bind("<Double-1>", lambda e: _dbl(e, tv))
        tv2.bind("<Double-1>", lambda e: _dbl(e, tv2))

        def _dbl(e, widget):
            iid = widget.identify_row(e.y)
            if not iid or iid not in state["rows"]:
                return
            d = state["rows"][iid]
            self._strong_kline_popup(win, d, self.root)

        self._strong_chart_tab(nb, state)
        self._paper_tab(nb, state)

        def _run():
            if state["busy"]:
                return
            state["busy"] = True
            run_btn.config(state="disabled")
            flags = {k: bool(v.get()) for k, v in vars_.items()}
            prog.configure(text="取数中…（勾选项刷新，其余读库存）",
                           fg="#EF6C00")
            q = queue.Queue()

            def worker():
                try:
                    # ① 合力
                    heli = None if flags["heli"] else _scan_cache_load("heli")
                    if not heli:
                        q.put(("p", "🧩 合力：取数…"))
                        heli = _heli_collect()
                        _scan_cache_save("heli", heli)
                    # ② 情绪
                    emo = None if flags["emo"] else _scan_cache_load("emo")
                    if not emo:
                        q.put(("p", "🌡 情绪：取数…"))
                        emo = _emo_collect()
                        _scan_cache_save("emo", emo)
                    # ③ 确定性
                    cert = None if flags["cert"] else _scan_cache_load("certainty")
                    if not cert:
                        cert = _cert_scan_all(
                            lambda k, n, nm: q.put(
                                ("p", f"🎯 确定性：扫描 {k}/{n} {nm}")))
                        _scan_cache_save("certainty", cert)
                    # ④ 龙头
                    lm = None if flags["leader"] else _scan_cache_load("leader_main")
                    ly = None if flags["leader"] else _scan_cache_load("leader_yaogu")
                    if not lm or not ly:
                        ctx = _cert_ctx()
                        q.put(("p", "🐲 龙头：主线识别…"))
                        lm = _leader_scan_mainline(ctx)
                        _scan_cache_save("leader_main", lm)
                        q.put(("p", "🐲 龙头：妖股识别…"))
                        ly = _leader_scan_yaogu(ctx)
                        _scan_cache_save("leader_yaogu", ly)
                    q.put(("p", "🧮 合并打分…"))
                    rows = _merge(cert, lm, ly, heli, emo)
                    _scan_cache_save("strong", rows)
                    q.put(("done", rows))
                except Exception as e:
                    q.put(("err", str(e)))

            threading.Thread(target=worker, daemon=True).start()

            def poll():
                try:
                    while True:
                        k, payload = q.get_nowait()
                        if k == "p":
                            prog.configure(text=payload, fg="#EF6C00")
                        elif k == "done":
                            _fill(payload)
                            a = sum(1 for x in payload if x["score"] >= 80)
                            prog.configure(
                                text=f"完成 {len(payload)} 只｜综合≥80 共 {a} 只｜"
                                     f"{datetime.now().strftime('%H:%M')}",
                                fg="#00695C")
                            state["busy"] = False
                            run_btn.config(state="normal")
                            _refresh_status()
                            return
                        elif k == "err":
                            prog.configure(text="失败：" + str(payload)[:80],
                                           fg="#C62828")
                            messagebox.showerror("获取强龙失败", str(payload))
                            state["busy"] = False
                            run_btn.config(state="normal")
                            return
                except queue.Empty:
                    pass
                try:
                    win.after(200, poll)
                except Exception:
                    pass

            poll()

        run_btn.config(command=_run)
        _refresh_status()
        cached = _scan_cache_load("strong")
        if cached:
            _fill(sorted(cached, key=lambda x: -x["score"]))
            prog.configure(
                text=f"已读取上次汇总 {len(cached)} 只｜"
                     f"{_scan_cache_ts('strong')}（要新数据请点🚀）",
                fg="#00695C")

    # ══════════ 📊 图形：多维可视化 ══════════
    def _strong_chart_tab(self, nb, state):
        import matplotlib
        matplotlib.rcParams["font.sans-serif"] = [
            "PingFang SC", "Heiti SC", "Microsoft YaHei", "SimHei",
            "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        import numpy as np
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="📊 图形")
        bar = tk.Frame(f, bg="#E0F2F1")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="📊 多维度可视化 · 个股看各维度 / 维度看各股（可入库 PNG）",
                 bg="#E0F2F1", fg="#004D40", font=("", 11, "bold")).pack(
            side=tk.LEFT, padx=8, pady=5)
        kind_var = tk.StringVar(value="综合榜")
        ttk.Combobox(bar, textvariable=kind_var, state="readonly", width=12,
                     values=["综合榜", "象限气泡", "个股雷达", "多股雷达",
                             "维度分布", "鱼骨图", "网状图", "思维导图"]).pack(
            side=tk.RIGHT, padx=4, pady=4)
        stock_var = tk.StringVar()
        stock_cb = ttk.Combobox(bar, textvariable=stock_var,
                                state="readonly", width=16)
        stock_cb.pack(side=tk.RIGHT, padx=4, pady=4)
        topn_var = tk.StringVar(value="10")
        ttk.Combobox(bar, textvariable=topn_var, state="readonly", width=4,
                     values=["5", "8", "10", "12", "15"]).pack(
            side=tk.RIGHT, padx=4, pady=4)
        st = tk.Label(bar, text="", bg="#E0F2F1", fg="#2E7D32", font=("", 9))
        st.pack(side=tk.RIGHT, padx=6)
        ttk.Button(bar, text="💾 入库",
                   command=lambda: _save()).pack(side=tk.RIGHT, padx=4, pady=4)
        ttk.Button(bar, text="📂 打开目录",
                   command=lambda: _open_dir()).pack(side=tk.RIGHT, padx=4,
                                                     pady=4)
        ttk.Button(bar, text="🖼 绘制",
                   command=lambda: _draw()).pack(side=tk.RIGHT, padx=4, pady=4)

        body = tk.Frame(f, bg="#FFFFFF")
        body.pack(fill=tk.BOTH, expand=True)
        fig = Figure(figsize=(12.6, 6.6), dpi=100, facecolor="#FFFFFF")
        canvas = FigureCanvasTkAgg(fig, body)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        COL = {"cert": "#1E88E5", "lead": "#8E24AA",
               "heli": "#43A047", "_env": "#F4511E", "odds": "#F9A825"}
        DIMS = [("确定性", "cert"), ("龙头", "lead"),
                ("合力", "heli"), ("环境", "_env")]
        chart_dir = os.path.expanduser("~/.stockyidong_charts")
        index_file = os.path.join(chart_dir, "index.json")
        last = {"rows": [], "kind": "综合榜", "rects": [], "points": []}

        def _rows():
            rs = sorted(state["rows"].values(), key=lambda x: -x["score"])
            if not rs:
                rs = sorted(_scan_cache_load("strong") or [],
                            key=lambda x: -x["score"])
            return rs

        def _odds(r):
            rr = r.get("rr")
            return 0.0 if not rr else min(100.0, rr / 3.0 * 100)

        def _v(r, key):
            v = r.get(key)
            return 0.0 if v is None else float(v)

        def _sync_stocks(rs):
            vals = [f"{x['name']} {x['code']}" for x in rs[:20]]
            stock_cb["values"] = vals
            if vals and stock_var.get() not in vals:
                stock_var.set(vals[0])

        def _clean(s):
            """去掉 matplotlib 字体不支持的 emoji / 符号。"""
            return _no_emoji(s)

        def _grade_color(v):
            return ("#1B5E20" if v >= 80 else "#2E7D32" if v >= 65 else
                    "#F9A825" if v >= 50 else "#C62828")

        def _rank_bars(rs, topn):
            top = rs[:topn][::-1]
            names, vals, colors = [], [], []
            for i, x in enumerate(top):
                rk = len(top) - i
                pre = "① " if rk == 1 else "② " if rk == 2 else \
                    "③ " if rk == 3 else ""
                names.append(pre + x["name"])
                vals.append(x["score"])
                colors.append(_grade_color(x["score"]))
            ax = fig.add_subplot(111)
            ax.axvspan(0, 50, color="#FFEBEE", alpha=.55, zorder=0)
            ax.axvspan(50, 65, color="#FFFDE7", alpha=.75, zorder=0)
            ax.axvspan(65, 80, color="#F1F8E9", alpha=.85, zorder=0)
            ax.axvspan(80, 108, color="#E8F5E9", alpha=.95, zorder=0)
            bars = ax.barh(names, vals, height=.62, color=colors,
                           edgecolor="#FFFFFF", linewidth=1.3, zorder=3)
            ax.axvline(80, color="#C62828", ls="--", lw=1.1, alpha=.8,
                       zorder=2)
            for i, (b, x) in enumerate(zip(bars, top)):
                c = colors[i]
                ax.text(b.get_width() + 1.5, b.get_y() + b.get_height() / 2,
                        f"{x['score']:.1f}", va="center", fontsize=9,
                        fontweight="bold", color="#263238", zorder=4,
                        bbox=dict(boxstyle="round,pad=0.22", fc="#FFFFFF",
                                  ec=c, lw=1.1))
                tag = _clean(x.get("tag_txt"))[:28]
                ax.text(1.6, b.get_y() + b.get_height() / 2, tag,
                        va="center", fontsize=7.3, color="#FFFFFF", zorder=4)
                last["rects"].append((b, x))
            for x0, txt in [(25, "50 以下：观察"), (57, "50-65：候选"),
                            (72, "65-80：准龙头"), (94, "80+：强龙")]:
                ax.text(x0, -1.0, txt, ha="center", fontsize=7.4,
                        color="#78909C")
            ax.text(79.4, len(top) - 0.35, "80 强龙线", color="#C62828",
                    fontsize=7.8, va="bottom", ha="right", clip_on=False)
            ax.set_xlim(0, 108)
            ax.set_ylim(-1.15, len(top) - 0.2)
            ax.set_xlabel("综合分（确定性30 + 龙头30 + 合力20 + 情绪20）",
                          fontsize=9)
            ax.grid(axis="x", ls=":", alpha=.35, zorder=0)
            ax.tick_params(labelsize=9)
            ax.set_title(f"强龙综合榜 · Top{len(top)}（点击柱子看K线）",
                         fontsize=12.5, color="#004D40", pad=10)

        def _quadrant(rs, topn):
            ax = fig.add_subplot(111)
            pts = [x for x in rs if x.get("cert") is not None
                   and x.get("lead") is not None][:topn * 2]
            if not pts:
                ax.text(.5, .5, "确定性/龙头维度数据不足", ha="center",
                        va="center", color="#90A4AE")
                ax.axis("off")
                return
            xs = [x["cert"] for x in pts]
            ys = [x["lead"] for x in pts]
            ss = [90 + (x.get("heli") or 40) * 5 for x in pts]
            cs = [x["score"] for x in pts]
            ax.axvline(65, color="#B0BEC5", ls="--", lw=1, zorder=1)
            ax.axhline(65, color="#B0BEC5", ls="--", lw=1, zorder=1)
            sc = ax.scatter(xs, ys, s=ss, c=cs, cmap="RdYlGn", vmin=40,
                            vmax=100, edgecolor="#37474F", linewidth=.7,
                            alpha=.9, zorder=3)
            fig.colorbar(sc, ax=ax, fraction=.03, pad=.02,
                         label="综合分")
            for k, x in enumerate(sorted(pts, key=lambda z: -z["score"])[:7]):
                ax.annotate(_clean(x["name"]), (x["cert"], x["lead"]),
                            xytext=(26 + (k % 3) * 46, 10 - (k % 4) * 13),
                            textcoords="offset points", fontsize=8,
                            color="#37474F",
                            arrowprops=dict(arrowstyle="-", color="#B0BEC5",
                                            lw=.6))
                last["points"].append((x["cert"], x["lead"], x))
            ax.axvspan(65, 108, ymin=.0, ymax=1.0, color="#E8F5E9",
                       alpha=.45, zorder=0)
            ax.text(104, 101, "强龙区\n（买点好 + 核心）", ha="right", va="top",
                    fontsize=9, color="#1B5E20", fontweight="bold")
            ax.text(102, 14, "买点好·非核心", ha="right", fontsize=8,
                    color="#6D4C41")
            ax.text(6, 101, "核心强·买点差", fontsize=8, color="#6D4C41")
            ax.text(8, 16, "观察区", fontsize=8, color="#90A4AE")
            ax.set_xlim(0, 108)
            ax.set_ylim(0, 108)
            ax.set_xlabel("确定性分（这一笔值不值得做）", fontsize=9)
            ax.set_ylabel("龙头分（是不是资金共识核心）", fontsize=9)
            ax.grid(ls=":", alpha=.3)
            ax.text(0.01, -0.13, "确定性≈48 多为「无形态」上限：当日没有合格买点，"
                                "不代表选错股", transform=ax.transAxes,
                    fontsize=7.6, color="#90A4AE")
            ax.set_title("象限气泡：右上=强龙（气泡=合力，颜色=综合分，点击看K线）",
                         fontsize=11.5, color="#004D40", pad=8)

        def _radar_single(rs):
            r = None
            key = stock_var.get().split(" ")[-1]
            for x in rs:
                if x["code"] == key:
                    r = x
                    break
            r = r or rs[0]
            labels = ["确定性", "龙头", "合力", "环境", "赔率"]
            vals = [_v(r, "cert"), _v(r, "lead"), _v(r, "heli"),
                    _v(r, "_env"), _odds(r)]
            ang = np.linspace(0, 2 * np.pi, len(labels), endpoint=False).tolist()
            ang += ang[:1]
            ax = fig.add_subplot(111, polar=True)
            ax.plot(ang, vals + vals[:1], color="#00695C", lw=2)
            ax.fill(ang, vals + vals[:1], color="#26A69A", alpha=.25)
            ax.set_xticks(ang[:-1])
            ax.set_xticklabels(labels, fontsize=11)
            ax.set_ylim(0, 100)
            ax.set_yticks([20, 40, 60, 80, 100])
            ax.set_yticklabels(["20", "40", "60", "80", "100"], fontsize=7,
                               color="#90A4AE")
            ax.set_title(f"{r['name']}（{r['code']}）　综合 {r['score']:.1f}　"
                         f"{_clean(r.get('tag_txt'))}", fontsize=12, pad=18)
            for a, val in zip(ang[:-1], vals):
                ax.annotate(f"{val:.0f}", xy=(a, min(100, val)),
                            xytext=(0, 0), textcoords="offset points",
                            ha="center", va="center", fontsize=8.5,
                            color="#FFFFFF" if val >= 25 else "#37474F",
                            fontweight="bold",
                            bbox=dict(boxstyle="round,pad=0.18",
                                      fc="#00695C" if val >= 25 else "#ECEFF1",
                                      ec="none", alpha=.85))
            ax.text(0, -0.16, "0 = 该维度无数据", transform=ax.transAxes,
                    ha="center", fontsize=8, color="#90A4AE")

        def _radar_multi(rs):
            ax = fig.add_subplot(111, polar=True)
            labels = ["确定性", "龙头", "合力", "环境", "赔率"]
            ang = np.linspace(0, 2 * np.pi, len(labels), endpoint=False).tolist()
            ang += ang[:1]
            palette = ["#00695C", "#1565C0", "#8E24AA", "#EF6C00", "#C62828"]
            for i, r in enumerate(rs[:5]):
                vals = [_v(r, "cert"), _v(r, "lead"), _v(r, "heli"),
                        _v(r, "_env"), _odds(r)]
                c = palette[i % len(palette)]
                ax.plot(ang, vals + vals[:1], color=c, lw=1.8,
                        label=f"{r['name']} {r['score']:.0f}")
                ax.fill(ang, vals + vals[:1], color=c, alpha=.08)
            ax.set_xticks(ang[:-1])
            ax.set_xticklabels(labels, fontsize=11)
            ax.set_ylim(0, 100)
            ax.set_yticks([20, 40, 60, 80, 100])
            ax.set_yticklabels([])
            ax.set_title("多股雷达对比（Top5）", fontsize=12, pad=18)
            ax.legend(loc="upper right", bbox_to_anchor=(1.28, 1.12),
                      fontsize=8, frameon=False)

        def _dim_bars(rs, topn):
            gs = fig.add_gridspec(2, 2, hspace=.55, wspace=.32,
                                  left=.09, right=.97, top=.9, bottom=.1)
            for i, (lab, key) in enumerate(DIMS):
                ax = fig.add_subplot(gs[i // 2, i % 2])
                rr = sorted([x for x in rs if x.get(key) is not None],
                            key=lambda x: -(x.get(key) or 0))[:topn]
                if not rr:
                    ax.text(.5, .5, "无数据", ha="center", va="center",
                            color="#90A4AE")
                    ax.axis("off")
                    continue
                names = [x["name"][:6] for x in rr][::-1]
                vals = [x[key] for x in rr][::-1]
                ax.barh(names, vals, color=COL[key], alpha=.85)
                for y, v in enumerate(vals):
                    ax.text(min(99, v + 1.5), y, f"{v:.0f}", va="center",
                            fontsize=7.5, color="#455A64")
                ax.set_xlim(0, 100)
                ax.set_title(f"{lab} · 前 {len(rr)} 只", fontsize=10,
                             color=COL[key])
                ax.tick_params(labelsize=8)
                ax.grid(axis="x", ls=":", alpha=.4)

        def _fishbone(rs):
            ax = fig.add_subplot(111)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.axis("off")
            ax.annotate("", xy=(0.985, 0.5), xytext=(0.03, 0.5),
                        arrowprops=dict(arrowstyle="-|>", lw=5, color="#263238"))
            ax.text(0.99, 0.55, "综合分", fontsize=11, color="#004D40",
                    ha="right")
            for i, (lab, key) in enumerate(DIMS):
                x = 0.16 + i * 0.2
                up = 1 if i % 2 == 0 else -1
                ax.plot([x, x], [0.5, 0.5 + up * 0.27], color=COL[key], lw=2.4)
                ax.text(x, 0.5 + up * 0.32, lab, ha="center", fontsize=10.5,
                        color=COL[key], fontweight="bold")
                rr = sorted([r for r in rs if r.get(key) is not None],
                            key=lambda r: -(r.get(key) or 0))[:3]
                for k, r in enumerate(rr):
                    yy = 0.5 + up * (0.08 + k * 0.07)
                    ax.plot([x, x + 0.07], [yy, yy], color=COL[key], lw=1,
                            alpha=.6)
                    ax.plot([x + 0.07, x + 0.07], [yy, yy], color=COL[key],
                            lw=.8, alpha=.6)
                    ax.text(x + 0.08, yy, f"{r['name']} {r[key]:.0f}",
                            fontsize=7.5, va="center", color="#455A64")
            ax.set_title("鱼骨图：综合分的四条主因（各维前 3 只；环境为全局值）",
                         fontsize=12, color="#004D40")

        def _network(rs, topn):
            ax = fig.add_subplot(111)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.axis("off")
            top = rs[:topn]
            n = max(1, len(top) - 1)
            for i, (lab, key) in enumerate(DIMS):
                y = 0.86 - i * 0.21
                ax.scatter([0.1], [y], s=1000, color=COL[key], alpha=.9,
                           zorder=3)
                ax.text(0.1, y, lab, ha="center", va="center", fontsize=9,
                        color="white", zorder=4)
                for j, r in enumerate(top):
                    yy = 0.94 - j * (0.86 / n)
                    if i == 0:
                        ax.scatter([0.88], [yy], s=300, color="#B0BEC5",
                                   zorder=3)
                        ax.text(0.9, yy, f"{r['name']} {r['score']:.0f}",
                                fontsize=7.5, va="center", color="#37474F")
                    val = r.get(key)
                    if val is None:
                        continue
                    ax.plot([0.115, 0.865], [y, yy], color=COL[key],
                            alpha=min(.75, val / 130.0),
                            lw=max(.4, val / 45.0), zorder=1)
            ax.set_title(f"网状图：维度 — 股票（线宽/深浅=分数，Top{topn}）",
                         fontsize=12, color="#004D40")

        def _mindmap(rs, topn):
            ax = fig.add_subplot(111)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.axis("off")
            ax.scatter([0.5], [0.5], s=3000, color="#004D40", zorder=3)
            ax.text(0.5, 0.5, f"强龙榜\nTop{topn}", ha="center", va="center",
                    fontsize=9.5, color="white", zorder=4)
            pos = [(0.25, 0.74), (0.25, 0.26), (0.75, 0.74), (0.75, 0.26)]
            for (lab, key), (px, py) in zip(DIMS, pos):
                ax.plot([0.5, px], [0.5, py], color=COL[key], lw=2.2,
                        alpha=.7, zorder=1)
                ax.scatter([px], [py], s=1600, color=COL[key], zorder=3)
                ax.text(px, py, lab, ha="center", va="center", fontsize=9,
                        color="white", zorder=4)
                rr = sorted([r for r in rs if r.get(key) is not None],
                            key=lambda r: -(r.get(key) or 0))[:4]
                dx = -0.19 if px < 0.5 else 0.19
                for k, r in enumerate(rr):
                    cy = py + (0.15 - k * 0.10) * (1 if py > 0.5 else -1)
                    cx = px + dx
                    ax.plot([px, cx], [py, cy], color=COL[key], lw=.9,
                            alpha=.55, zorder=1)
                    ax.scatter([cx], [cy], s=40, color=COL[key], zorder=3)
                    ax.text(cx + (-0.012 if px < 0.5 else 0.012), cy,
                            f"{r['name']} {r[key]:.0f}", fontsize=7.5,
                            ha="right" if px < 0.5 else "left",
                            va="center", color="#455A64")
            ax.set_title("思维导图：强龙榜 → 四维 → 各维前 4 只",
                         fontsize=12, color="#004D40")

        def _draw():
            rs = _rows()
            if not rs:
                st.configure(text="暂无数据，请先点🚀获取并汇总", fg="#C62828")
                return
            _sync_stocks(rs)
            kind = kind_var.get()
            try:
                topn = int(topn_var.get())
            except Exception:
                topn = 10
            last["rows"], last["kind"] = rs, kind
            last["rects"], last["points"] = [], []
            fig.clear()
            fig.set_facecolor("#FFFFFF")
            try:
                if kind == "综合榜":
                    _rank_bars(rs, topn)
                elif kind == "象限气泡":
                    _quadrant(rs, topn)
                elif kind == "个股雷达":
                    _radar_single(rs)
                elif kind == "多股雷达":
                    _radar_multi(rs)
                elif kind == "维度分布":
                    _dim_bars(rs, topn)
                elif kind == "鱼骨图":
                    _fishbone(rs)
                elif kind == "网状图":
                    _network(rs, topn)
                else:
                    _mindmap(rs, topn)
                canvas.draw()
                st.configure(text=f"已绘制「{kind}」｜{len(rs)} 只候选",
                             fg="#00695C")
            except Exception as e:
                print(f"[强龙] 图形绘制失败: {e}", flush=True)
                st.configure(text=f"绘制失败：{e}", fg="#C62828")

        def _save():
            rs = last["rows"] or _rows()
            if not rs:
                st.configure(text="无图可入库", fg="#C62828")
                return
            try:
                os.makedirs(chart_dir, exist_ok=True)
                fn = (f"强龙_{last['kind']}_"
                      f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
                p = os.path.join(chart_dir, fn)
                fig.savefig(p, dpi=120, bbox_inches="tight",
                            facecolor=fig.get_facecolor())
                try:
                    data = (json.load(open(index_file, encoding="utf-8"))
                            if os.path.exists(index_file) else [])
                except Exception:
                    data = []
                data.append({"ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                             "kind": last["kind"], "path": p,
                             "rows": len(rs)})
                with open(index_file, "w", encoding="utf-8") as fp:
                    json.dump(data[-200:], fp, ensure_ascii=False, indent=1)
                st.configure(text=f"💾 已入库 {fn}", fg="#2E7D32")
            except Exception as e:
                messagebox.showerror("入库失败", str(e))

        def _open_dir():
            try:
                os.makedirs(chart_dir, exist_ok=True)
                if os.name == "posix":
                    os.system(f'open "{chart_dir}"' if os.uname().sysname ==
                              "Darwin" else f'xdg-open "{chart_dir}"')
                else:
                    os.startfile(chart_dir)
            except Exception as e:
                messagebox.showerror("打开失败", str(e))

        def _on_pick(event):
            if event.inaxes is None:
                return
            hit = None
            for rect, row in last["rects"]:
                try:
                    if rect.contains(event)[0]:
                        hit = row
                        break
                except Exception:
                    continue
            if hit is None and last["points"]:
                best, bd = None, 1e9
                for px, py, row in last["points"]:
                    dd = ((px - event.xdata) / 3.0) ** 2 + (py - event.ydata) ** 2
                    if dd < bd:
                        best, bd = row, dd
                if bd < 40:
                    hit = best
            if hit:
                self._strong_kline_popup(win, hit, self.root)

        def _on_move(event):
            if event.inaxes is None:
                return
            for rect, row in last["rects"]:
                try:
                    if rect.contains(event)[0]:
                        st.configure(
                            text=f"{row['name']}（{row['code']}）综合 "
                                 f"{row['score']:.1f}｜{row.get('tag_txt') or '—'}"
                                 "｜点击看K线", fg="#00695C")
                        return
                except Exception:
                    continue
            if last["points"]:
                for px, py, row in last["points"]:
                    if abs(px - event.xdata) < 3 and abs(py - event.ydata) < 3:
                        st.configure(
                            text=f"{row['name']}（{row['code']}）确定性 "
                                 f"{row.get('cert', 0):.0f} · 龙头 "
                                 f"{row.get('lead', 0):.0f}｜点击看K线",
                            fg="#00695C")
                        return

        canvas.mpl_connect("button_press_event", _on_pick)
        canvas.mpl_connect("motion_notify_event", _on_move)
        kind_var.trace_add("write", lambda *a: _draw())
        stock_var.trace_add("write", lambda *a: _draw())
        self.root.after(300, _draw) if hasattr(self, "root") else None

    # ══════════ 双击：ENE 风格 K 线弹窗 ══════════
    def _strong_kline_popup(self, parent, d, root=None):
        code = str(d.get("code") or "").zfill(6)
        name = d.get("name") or code
        win = tk.Toplevel(parent)
        win.title(f"📈 {name}（{code}）· ENE 指标 K 线")
        try:
            win.geometry("1460x960")
        except Exception:
            pass
        head = tk.Frame(win, bg="#004D40")
        head.pack(fill=tk.X)
        tk.Label(head, text=f"📈 {name}（{code}）", bg="#004D40", fg="#FFFFFF",
                 font=("", 13, "bold")).pack(side=tk.LEFT, padx=10, pady=6)
        tk.Label(head, text=f"综合 {d.get('score', 0):.1f}｜"
                           f"{d.get('tag_txt') or '—'}",
                 bg="#004D40", fg="#B2DFDB", font=("", 10)).pack(
            side=tk.LEFT, padx=8)
        body = tk.Frame(win, bg="#0D1117")
        body.pack(fill=tk.BOTH, expand=True)
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        fig = Figure(figsize=(14.2, 8.9), dpi=100, facecolor="#0D1117")
        canvas = FigureCanvasTkAgg(fig, body)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        df = _cert_df(code, 260)
        if df is None:
            tk.Label(body, text="K 线数据未取到（网络或代码异常）",
                     bg="#0D1117", fg="#FF8A80", font=("", 12)).pack(pady=30)
            return
        state = {"inds": ["KDJ", "MACD", "主力成本", "缠论"]}

        def _draw():
            from ui.ene_watch import draw_ene_chart
            try:
                fig.clear()
                draw_ene_chart(
                    fig, df, state["inds"],
                    f"{name}（{code}） · 综合 {d.get('score', 0):.1f} · "
                    f"{_no_emoji(d.get('tag_txt'))}", None)
                canvas.draw()
            except Exception as e:
                print(f"[强龙] K线绘制失败: {e}", flush=True)

        def _toggle(extra):
            base = ["KDJ", "MACD", "主力成本", "缠论"]
            state["inds"] = base + ([] if extra in state["inds"] else [extra])
            _draw()

        ttk.Button(head, text="风警线", width=8,
                   command=lambda: _toggle("风警线")).pack(
            side=tk.RIGHT, padx=4, pady=4)
        ttk.Button(head, text="资金流", width=8,
                   command=lambda: _toggle("资金流")).pack(
            side=tk.RIGHT, padx=4, pady=4)
        ttk.Button(head, text="ENE模式1", width=10,
                   command=lambda: (state.update(
                       inds=["KDJ", "MACD", "主力成本", "缠论"]), _draw())).pack(
            side=tk.RIGHT, padx=4, pady=4)
        ttk.Button(head, text="关闭", command=win.destroy).pack(
            side=tk.RIGHT, padx=8, pady=4)
        _draw()
