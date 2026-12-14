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
    from ui.tab_certainty import (_cert_ctx, _cert_scan_all, _scan_cache_load,
                                  _scan_cache_save, _scan_cache_ts)
    from ui.tab_dragon import _leader_scan_mainline, _leader_scan_yaogu
    from ui.tab_emotion_insight import _emo_snapshot, _emo_heat
    from ui.tab_kelly import _heli_judge, _sector_stocks
except Exception:  # 兼容以 src 为根启动
    from src.ui.tab_certainty import (_cert_ctx, _cert_scan_all,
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

    def _show_strong(self):
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("🐉 获取强龙 · 合力 / 确定性 / 龙头 / 情绪 → 打标签打分选股")
        try:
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
        tv = ttk.Treeview(f1, columns=cols, show="headings", height=14)
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c in ("name", "tag", "src")
                      else "center")
        tv.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        tv.tag_configure("A", background="#E8F5E9", foreground="#1B5E20")
        tv.tag_configure("B", background="#F1F8E9", foreground="#33691E")
        tv.tag_configure("C", background="#FFFDE7", foreground="#F57F17")
        tv.tag_configure("D", background="#FFEBEE", foreground="#B71C1C")
        why = tk.Text(f1, height=10, wrap="word", font=("", 10), bg="#FAFAFA",
                      relief="flat", padx=10, pady=6)
        why.pack(fill=tk.X, padx=4, pady=(0, 4))
        why.tag_configure("h", foreground="#004D40", font=("", 11, "bold"))
        why.tag_configure("ok", foreground="#2E7D32")
        why.tag_configure("bad", foreground="#C62828")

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

        tv.bind("<<TreeviewSelect>>", _show_why)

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
