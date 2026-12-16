# -*- coding: utf-8 -*-
"""📈 模拟盘交易 Tab：强龙选股 → 20 万模拟资金 → T+1 短打 → 自动盯盘

策略（短线量化常用口径，全部可复现）：
  1) 选股：强龙榜综合分前 5；综合≥72 且确定性≥55 为「可交易」，
     不足 3 只时放宽到综合≥62，即「选不出来就选能买的」。
  2) 仓位：单笔风险预算 = 总权益 × 1%，股数 = 风险预算 ÷ (买点−止损)，
     单票市值 ≤ 权益 30%，总仓位 ≤ 80%，不足 1 手则跳过。
  3) 买卖：次日开盘买入（09:30–10:00 现价成交，最高不超过计划价 +2%）；
     次日早盘（09:30–10:00）涨幅 < +3% 且未涨停 → 卖出；
     涨停则持有，最多 3 个交易日；14:45 后仍未卖 → 尾盘出；
     跌破止损无条件卖出。
  4) 自动化：默认 30 分钟刷新一次行情（同一标的 30 分钟内不重复买卖），触发时除记账外弹窗提示。
"""
import os
import json
import time
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, timedelta

_PAPER_FILE = os.path.expanduser("~/.stockyidong_paper.json")
_INIT_CASH = 200000.0


def _paper_load():
    try:
        with open(_PAPER_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    d.setdefault("cash", _INIT_CASH)
    d.setdefault("init", _INIT_CASH)
    d.setdefault("positions", [])
    d.setdefault("trades", [])
    d.setdefault("plan", {})
    d.setdefault("settings", {"max_pos": 5, "risk_pct": 1.0,
                              "max_weight": 30, "auto": True})
    return d


def _paper_save(d):
    try:
        with open(_PAPER_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print(f"[模拟盘] 保存失败: {e}", flush=True)


def _hm():
    return datetime.now().strftime("%H:%M")


def _is_trade_day(dt=None):
    return (dt or datetime.now()).weekday() < 5


def _next_trade_day(days=1):
    d = datetime.now() + timedelta(days=days)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def _fp(v, d=2):
    try:
        return f"{float(v):,.{d}f}"
    except Exception:
        return "—"


class PaperMixin:
    """模拟交易（需 MainWindow 提供 self.root）。"""

    # ══════════ 交易 Tab ══════════
    def _paper_tab(self, nb, state):
        from ui.tab_kelly import _gc_quote
        from ui.tab_certainty import _scan_cache_load

        f = tk.Frame(nb, bg="#FFFFFF")
        nb.add(f, text="💼 模拟交易")

        acct = _paper_load()
        win = nb.winfo_toplevel()
        cur = {"quotes": {}, "win": win}

        # ── 顶部账户条 ──
        top = tk.Frame(f, bg="#E8F5E9")
        top.pack(fill=tk.X)
        lbls = {}
        for i, (k, t) in enumerate([("equity", "总权益"), ("cash", "现金"),
                                    ("mv", "持仓市值"), ("pnl", "累计盈亏"),
                                    ("ret", "累计收益率")]):
            box = tk.Frame(top, bg="#E8F5E9")
            box.pack(side=tk.LEFT, padx=10, pady=4)
            tk.Label(box, text=t, bg="#E8F5E9", fg="#558B2F",
                     font=("", 8)).pack(anchor="w")
            lb = tk.Label(box, text="—", bg="#E8F5E9", fg="#1B5E20",
                          font=("", 12, "bold"))
            lb.pack(anchor="w")
            lbls[k] = lb
        st = tk.Label(top, text="", bg="#E8F5E9", fg="#33691E", font=("", 9))
        st.pack(side=tk.RIGHT, padx=8)

        bar = tk.Frame(f, bg="#F1F8E9")
        bar.pack(fill=tk.X)
        auto_var = tk.BooleanVar(value=bool(acct["settings"].get("auto", True)))

        def _reset():
            if not messagebox.askyesno("重置模拟盘",
                                       f"恢复初始资金 {_fp(_INIT_CASH,0)} 元，"
                                       "清空持仓与成交记录？"):
                return
            acct.clear()
            acct.update({
                "cash": _INIT_CASH, "init": _INIT_CASH, "positions": [],
                "trades": [], "plan": {},
                "settings": {"max_pos": 5, "risk_pct": 1.0,
                             "max_weight": 30, "auto": auto_var.get()}})
            _paper_save(acct)
            _refresh_all()
            _log("已重置为初始 20 万")
        ttk.Button(bar, text="📋 生成计划",
                   command=lambda: _make_plan()).pack(side=tk.LEFT, padx=4,
                                                      pady=4)
        ttk.Button(bar, text="▶ 执行买入",
                   command=lambda: _buy_plan(manual=True)).pack(
            side=tk.LEFT, padx=4)
        ttk.Button(bar, text="⏹ 全部卖出",
                   command=lambda: _sell_all()).pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="♻ 重置20万",
                   command=_reset).pack(side=tk.LEFT, padx=4)
        tk.Checkbutton(bar, text="自动盯盘（30分钟）", variable=auto_var,
                       bg="#F1F8E9", fg="#33691E", selectcolor="#FFFFFF",
                       activebackground="#F1F8E9",
                       command=lambda: _toggle_auto()).pack(side=tk.LEFT,
                                                            padx=8)
        tk.Label(bar, text="规则：次日开盘买｜次日早盘<+3%且未涨停即出｜涨停持有≤3日｜"
                          "止损无条件｜14:45 尾盘出",
                 bg="#F1F8E9", fg="#7CB342", font=("", 8)).pack(
            side=tk.LEFT, padx=4)

        # ── 三张表 ──
        pw = tk.PanedWindow(f, orient=tk.VERTICAL, sashwidth=5,
                            bg="#ECEFF1", bd=0)
        pw.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        pcols = ("name", "code", "buy", "stop", "target", "qty", "amount",
                 "w", "rr", "why")
        pheads = ("股票", "代码", "买点价", "止损", "目标", "股数", "金额",
                  "仓位%", "盈亏比", "入选理由")
        pwid = (76, 70, 66, 60, 60, 60, 80, 54, 54, 520)
        pf = tk.Frame(pw, bg="#FFFFFF")
        tk.Label(pf, text="📋 今日/次日交易计划", bg="#FFFFFF", fg="#004D40",
                 font=("", 10, "bold")).pack(anchor="w", padx=6)
        ptv = ttk.Treeview(pf, columns=pcols, show="headings", height=6)
        for c, h, w in zip(pcols, pheads, pwid):
            ptv.heading(c, text=h)
            ptv.column(c, width=w, anchor="w" if c in ("name", "why")
                       else "center")
        ptv.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 2))
        pw.add(pf, height=175)

        hf = tk.Frame(pw, bg="#FFFFFF")
        tk.Label(hf, text="📦 当前持仓", bg="#FFFFFF", fg="#004D40",
                 font=("", 10, "bold")).pack(anchor="w", padx=6)
        hcols = ("name", "code", "qty", "cost", "price", "pct", "stop",
                 "target", "days", "advice")
        hheads = ("股票", "代码", "股数", "成本", "现价", "盈亏%", "止损",
                  "目标", "持有天数", "建议")
        htv = ttk.Treeview(hf, columns=hcols, show="headings", height=6)
        for c, h, w in zip(hcols, hheads, (76, 70, 56, 64, 64, 64, 60, 60,
                                           64, 220)):
            htv.heading(c, text=h)
            htv.column(c, width=w, anchor="w" if c in ("name", "advice")
                       else "center")
        htv.tag_configure("up", foreground="#C62828")
        htv.tag_configure("dn", foreground="#2E7D32")
        htv.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 2))
        pw.add(hf, height=175)

        lf = tk.Frame(pw, bg="#FFFFFF")
        tk.Label(lf, text="🧾 成交 / 操作日志", bg="#FFFFFF", fg="#004D40",
                 font=("", 10, "bold")).pack(anchor="w", padx=6)
        log = tk.Text(lf, height=6, wrap="word", font=("", 9), bg="#FAFAFA",
                      relief="flat", padx=8, pady=4)
        log.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 2))
        pw.add(lf, height=130)

        def _log(msg, tag=""):
            log.insert("end", f"{datetime.now().strftime('%H:%M:%S')}  {msg}\n",
                       tag)
            log.see("end")

        def _toast(title, lines):
            try:
                t = tk.Toplevel(win)
                t.title(title)
                t.attributes("-topmost", True)
                t.configure(bg="#FFFDE7")
                tk.Label(t, text=title, bg="#FFFDE7", fg="#E65100",
                         font=("", 12, "bold")).pack(padx=16, pady=(10, 2))
                for x in lines:
                    tk.Label(t, text=x, bg="#FFFDE7", fg="#37474F",
                             font=("", 10), justify="left").pack(
                        anchor="w", padx=16)
                tk.Button(t, text="知道了", command=t.destroy,
                          bg="#FFE082", relief="flat").pack(pady=8)
                t.update_idletasks()
                sw, sh = t.winfo_screenwidth(), t.winfo_screenheight()
                t.geometry(f"+{sw - t.winfo_width() - 40}+"
                           f"{sh - t.winfo_height() - 80}")
                t.after(9000, lambda: t.winfo_exists() and t.destroy())
                try:
                    win.bell()
                except Exception:
                    pass
            except Exception as e:
                print(f"[模拟盘] 弹窗失败: {e}", flush=True)

        # ══════════ 定价 / 选股 ══════════
        def _equity(quotes=None):
            qs = quotes if quotes is not None else cur["quotes"]
            mv = 0.0
            for p in acct["positions"]:
                pr = (qs.get(p["code"]) or {}).get("price") or p["cost"]
                mv += pr * p["qty"]
            return acct["cash"] + mv, mv

        def _cands(rs):
            def adj(x):
                tg = x.get("tag_txt") or ""
                b = 3 if "妖股池" in tg else 0
                b += 2 if "龙头确立" in tg else 0
                b += 1 if "确定性A" in tg else 0
                return x["score"] + b

            def is_core(x):
                tg = x.get("tag_txt") or ""
                return "妖股池" in tg or "龙头确立" in tg

            good = [x for x in rs
                    if adj(x) >= 76 and (is_core(x) or
                                         (x.get("cert") or 0) >= 55)]
            if len(good) < 5:
                good = [x for x in rs if adj(x) >= 68]
            if len(good) < 3:
                good = rs[:10]
            good.sort(key=adj, reverse=True)
            seen, out = set(), []
            for x in good:
                if x["code"] in seen:
                    continue
                seen.add(x["code"])
                out.append(x)
                if len(out) >= int(acct["settings"].get("max_pos", 5)) * 3:
                    break
            return out

        def _make_plan():
            rs = sorted(state["rows"].values(), key=lambda x: -x["score"])
            if not rs:
                rs = sorted(_scan_cache_load("strong") or [],
                            key=lambda x: -x["score"])
            if not rs:
                messagebox.showinfo("模拟盘", "强龙榜暂无数据，请先点 🚀 获取并汇总")
                return
            picks = _cands(rs)
            qs = _gc_quote([x["code"] for x in picks])
            cur["quotes"].update(qs)
            eq, _ = _equity()
            risk = eq * float(acct["settings"].get("risk_pct", 1.0)) / 100.0
            maxw = float(acct["settings"].get("max_weight", 30)) / 100.0
            npos = max(1, int(acct["settings"].get("max_pos", 5)))
            cap_w = min(maxw, 0.8 / npos)   # 保证 5 只都能分到仓位
            emo = _scan_cache_load("emo") or {}
            es = emo.get("score")
            if es is not None and es < 45:
                risk *= 0.5
                maxw = min(maxw, 0.15)
            rows, used = [], 0.0
            for x in picks:
                nm = x.get("name") or ""
                if ("退" in nm or "ST" in nm.upper() or "N" == nm[:1]):
                    continue
                q = qs.get(x["code"]) or {}
                price = q.get("price") or x.get("price") or 0
                if not price or price < 2:
                    continue
                buy = round(price * 1.005, 2)
                stop = x.get("stop") or buy * 0.95
                if (buy - stop) / buy > 0.12 or (buy - stop) / buy < 0.012:
                    stop = round(buy * 0.96, 2)   # 结构止损过宽/过窄 → 统一 4%
                stop = round(min(stop, buy * 0.985), 2)
                per = buy - stop
                if per <= 0:
                    continue
                t0 = x.get("target") or 0
                tgt = buy + 2 * per
                if t0 and (t0 - buy) / per >= 1.2 and t0 <= buy * 1.6:
                    tgt = max(tgt, t0)
                tgt = round(min(tgt, buy * 1.25), 2)   # 短线目标上限 +25%
                rr = round((tgt - buy) / per, 2)
                if rr < 1.5:
                    continue
                qty = int(risk / per // 100 * 100)
                cap_qty = int(eq * cap_w / buy // 100 * 100)
                qty = min(qty, cap_qty)
                if used + qty * buy > eq * 0.8:
                    qty = int((eq * 0.8 - used) / buy // 100 * 100)
                if qty < 100 or qty * buy < 3000:
                    continue
                tg = x.get("tag_txt") or ""
                kind = ("妖股" if "妖股池" in tg else
                        "龙头" if "龙头确立" in tg else "主线")
                why = (f"{kind}｜综合{x['score']:.0f}"
                       f"｜确定性{x.get('cert') if x.get('cert') is not None else '—'}"
                       f"｜龙头{x.get('lead') if x.get('lead') is not None else '—'}"
                       f"｜{tg}")[:64]
                rows.append({"code": x["code"], "name": x["name"],
                             "buy": buy, "stop": stop, "target": tgt,
                             "qty": qty, "amount": round(qty * buy, 2),
                             "rr": rr, "score": x["score"], "why": why})
                used += qty * buy
                if len(rows) >= int(acct["settings"].get("max_pos", 5)):
                    break
            if not rows:
                messagebox.showinfo("模拟盘", "候选股都不足 1 手，暂不建仓")
                return
            acct["plan"] = {"date": _next_trade_day(), "rows": rows,
                            "created": datetime.now().strftime(
                                "%Y-%m-%d %H:%M")}
            _paper_save(acct)
            _refresh_plan()
            _log(f"生成计划：{len(rows)} 只，占用 {_fp(used,0)} 元"
                 f"（{used / eq * 100:.0f}% 权益），次日 {acct['plan']['date']} 开盘买入")
            _refresh_acct()

        # ══════════ 买入 ══════════
        # ══════════ 防频繁交易（同一标的 30 分钟内不重复买卖）══════════
        def _within(code, key, mins=30):
            rec = (acct.get("settings") or {}).get(key) or {}
            t = rec.get(code)
            if not t:
                return False
            try:
                dt = datetime.strptime(str(t), "%Y-%m-%d %H:%M")
            except Exception:
                return False
            return datetime.now() - dt < timedelta(minutes=mins)

        def _mark(code, key):
            s = acct.setdefault("settings", {})
            s.setdefault(key, {})[code] = datetime.now().strftime("%Y-%m-%d %H:%M")

        def _buy_plan(manual=False, quiet=False):
            plan = acct.get("plan") or {}
            rows = plan.get("rows") or []
            if not rows:
                if manual:
                    messagebox.showinfo("模拟盘", "请先点「📋 生成计划」")
                return
            today = datetime.now().strftime("%Y-%m-%d")
            hm = _hm()
            if plan.get("date") != today and not manual:
                return
            if not _is_trade_day() and not manual:
                return
            if manual is False and not ("09:30" <= hm <= "10:00"):
                return
            qs = _gc_quote([r["code"] for r in rows])
            cur["quotes"].update(qs)
            done, lines = [], []
            for r in rows:
                if any(p["code"] == r["code"] for p in acct["positions"]):
                    continue
                # 30 分钟内买过 / 卖过的标的直接跳过，避免来回打脸
                if _within(r["code"], "last_buy") or _within(r["code"], "last_sell"):
                    _log(f"跳过 {r['name']}：30 分钟内已交易过，不重复买卖")
                    continue
                q = qs.get(r["code"]) or {}
                px = q.get("price") or r["buy"]
                if (q.get("pct") or 0) >= 9.5 and "09:30" <= hm <= "15:00":
                    _log(f"跳过 {r['name']}：现价涨停买不进，等次日开盘")
                    continue
                if px > r["buy"] * 1.02:
                    _log(f"跳过 {r['name']}：现价 {px:.2f} 高于计划价+2%")
                    continue
                cost = px * r["qty"]
                if cost > acct["cash"]:
                    qty = int(acct["cash"] / px // 100 * 100)
                    if qty < 100:
                        continue
                    r["qty"], cost = qty, qty * px
                acct["cash"] -= cost
                acct["positions"].append({
                    "code": r["code"], "name": r["name"], "qty": r["qty"],
                    "cost": round(px, 2), "buy_date": today,
                    "stop": r["stop"], "target": r["target"], "peak": px,
                    "days": 0, "plan_rr": r["rr"]})
                acct["trades"].append({
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "side": "买入", "code": r["code"], "name": r["name"],
                    "price": round(px, 2), "qty": r["qty"],
                    "amount": round(cost, 2), "pnl": 0})
                done.append(r["name"])
                _mark(r["code"], "last_buy")
                lines.append(f"买入 {r['name']}（{r['code']}）"
                             f"{r['qty']} 股 @ {px:.2f}，金额 {_fp(cost,0)}")
            if done:
                _paper_save(acct)
                _refresh_all()
                _log("；".join(lines), "buy")
                if not quiet:
                    _toast("✅ 模拟买入成交", lines)
            elif manual:
                _log("没有可买入的标的（可能已持仓或价格超出上限）")

        # ══════════ 卖出 ══════════
        def _do_sell(p, px, reason):
            pnl = (px - p["cost"]) * p["qty"]
            acct["cash"] += px * p["qty"]
            acct["trades"].append({
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "side": "卖出", "code": p["code"], "name": p["name"],
                "price": round(px, 2), "qty": p["qty"],
                "amount": round(px * p["qty"], 2),
                "pnl": round(pnl, 2)})
            acct["positions"].remove(p)
            _mark(p["code"], "last_sell")     # 卖出后 30 分钟内不再回买
            return (f"卖出 {p['name']}（{p['code']}）{p['qty']} 股 @ "
                    f"{px:.2f}｜{reason}｜盈亏 {pnl:+,.0f} 元")

        def _sell_all():
            if not acct["positions"]:
                messagebox.showinfo("模拟盘", "当前无持仓")
                return
            if not messagebox.askyesno("全部卖出", "按最新价清空全部持仓？"):
                return
            qs = _gc_quote([p["code"] for p in acct["positions"]])
            cur["quotes"].update(qs)
            lines = []
            for p in list(acct["positions"]):
                px = (qs.get(p["code"]) or {}).get("price") or p["cost"]
                lines.append(_do_sell(p, px, "手动卖出"))
            _paper_save(acct)
            _refresh_all()
            _log("；".join(lines), "sell")
            _toast("💰 模拟卖出成交", lines)

        def _check_positions(quotes):
            hm = _hm()
            lines, fired = [], False
            for p in list(acct["positions"]):
                q = quotes.get(p["code"]) or {}
                px = q.get("price")
                if not px:
                    continue
                p["peak"] = max(p.get("peak", px), px)
                pct = (px / p["cost"] - 1) * 100
                # 持有天数：按自然日差（买入当天记 0）
                try:
                    bd = datetime.strptime(p["buy_date"], "%Y-%m-%d")
                    p["days"] = max(p["days"], (datetime.now() - bd).days)
                except Exception:
                    pass
                reason = ""
                if px <= p["stop"]:
                    reason = "止损"
                elif p["days"] >= 1 and px >= p["target"]:
                    reason = "达标止盈"
                elif (p["days"] >= 1 and "09:30" <= hm <= "10:00"
                      and pct < 3 and (q.get("pct") or 0) < 9.5):
                    reason = "次日早盘出（<+3%且未涨停）"
                elif p["days"] >= 3:
                    reason = "时间止损（持有≥3日）"
                elif p["days"] >= 1 and "14:45" <= hm <= "15:00":
                    reason = "尾盘出"
                if reason:
                    lines.append(_do_sell(p, px, reason))
                    fired = True
            if fired:
                _paper_save(acct)
                _refresh_all()
                _log("；".join(lines), "sell")
                _toast("💰 模拟卖出成交", lines)

        def _tick():
            try:
                codes = [p["code"] for p in acct["positions"]]
                plan = acct.get("plan") or {}
                today = datetime.now().strftime("%Y-%m-%d")
                if plan.get("date") == today:
                    codes += [r["code"] for r in plan.get("rows") or []]
                if codes:
                    qs = _gc_quote(list(dict.fromkeys(codes)))
                    cur["quotes"].update(qs)
                    _check_positions(qs)
                    _buy_plan(quiet=False)
                _refresh_acct()
                _refresh_hold()
                _refresh_plan_live()
            except Exception as e:
                print(f"[模拟盘] tick 失败: {e}", flush=True)
            if auto_var.get():
                try:
                    win.after(1800000, _tick)      # 30 分钟一次，避免频繁买卖
                except Exception:
                    pass

        def _toggle_auto():
            acct["settings"]["auto"] = bool(auto_var.get())
            _paper_save(acct)
            st.configure(text="自动盯盘已开启（30 分钟一次）" if auto_var.get()
                         else "自动盯盘已关闭")
            if auto_var.get():
                win.after(1000, _tick)

        # ══════════ 刷新 ══════════
        def _refresh_acct():
            eq, mv = _equity()
            pnl = eq - acct["init"]
            lbls["equity"].config(text=_fp(eq, 0))
            lbls["cash"].config(text=_fp(acct["cash"], 0))
            lbls["mv"].config(text=_fp(mv, 0))
            lbls["pnl"].config(text=f"{pnl:+,.0f}",
                               fg="#C62828" if pnl >= 0 else "#2E7D32")
            lbls["ret"].config(text=f"{pnl / acct['init'] * 100:+.2f}%",
                               fg="#C62828" if pnl >= 0 else "#2E7D32")

        def _refresh_plan():
            for i in ptv.get_children():
                ptv.delete(i)
            plan = acct.get("plan") or {}
            eq, _ = _equity()
            for r in plan.get("rows") or []:
                w = r["amount"] / eq * 100 if eq else 0
                ptv.insert("", "end", values=(
                    r["name"], r["code"], f"{r['buy']:.2f}",
                    f"{r['stop']:.2f}", f"{r['target']:.2f}", r["qty"],
                    _fp(r["amount"], 0), f"{w:.1f}", r["rr"], r["why"]))
            if plan.get("date"):
                st.configure(text=f"计划买入日 {plan['date']}｜生成于 "
                                  f"{plan.get('created', '')}｜共 "
                                  f"{len(plan.get('rows') or [])} 只")

        def _refresh_plan_live():
            plan = acct.get("plan") or {}
            if not plan.get("rows"):
                return
            eq, _ = _equity()
            for i, r in enumerate(plan["rows"]):
                kids = ptv.get_children()
                if i >= len(kids):
                    break
                q = cur["quotes"].get(r["code"]) or {}
                if q.get("price"):
                    ptv.set(kids[i], "buy", f"{r['buy']:.2f}（现 {q['price']:.2f}）")

        def _refresh_hold():
            for i in htv.get_children():
                htv.delete(i)
            for p in acct["positions"]:
                q = cur["quotes"].get(p["code"]) or {}
                px = q.get("price") or p["cost"]
                pct = (px / p["cost"] - 1) * 100
                adv = "观察"
                if px <= p["stop"]:
                    adv = "触及止损，卖出"
                elif px >= p["target"]:
                    adv = "达标，止盈"
                elif p["days"] >= 2:
                    adv = "持有偏久，次日冲高走"
                elif pct >= 3:
                    adv = "有浮盈，次日早盘看能否加速"
                htv.insert("", "end", tags=("up" if pct >= 0 else "dn",),
                           values=(p["name"], p["code"], p["qty"],
                                   f"{p['cost']:.2f}", f"{px:.2f}",
                                   f"{pct:+.2f}", f"{p['stop']:.2f}",
                                   f"{p['target']:.2f}", p["days"], adv))

        def _refresh_log():
            log.delete("1.0", "end")
            log.tag_configure("buy", foreground="#C62828")
            log.tag_configure("sell", foreground="#2E7D32")
            for t in acct["trades"][-40:]:
                pnl = f"｜{t['pnl']:+,.0f}" if t.get("pnl") else ""
                log.insert("end", f"{t['ts']}  {t['side']} {t['name']}"
                                  f"({t['code']}) {t['qty']}股 @ {t['price']}"
                                  f"{pnl}\n",
                           "buy" if t["side"] == "买入" else "sell")

        def _refresh_all():
            _refresh_acct()
            _refresh_plan()
            _refresh_hold()
            _refresh_log()

        _refresh_all()
        if acct["settings"].get("auto", True):
            win.after(2200, _tick)
        _log("模拟盘就绪：初始 20 万，单笔风险 1%，单票≤30%，总仓≤80%")
