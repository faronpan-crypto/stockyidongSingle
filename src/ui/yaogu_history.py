# -*- coding: utf-8 -*-
"""📚 主线 / 妖股 历史存档

- 一键主线妖股跑完后，把「股票池 + 资讯 + 综合判断」整包落盘（含综合判断图 PNG）
- 历史数据弹窗：选择 / 查看综合图 / 编辑备注 / 删除 / 导出
- 对比分析：按周 / 月汇总历史里反复出现的妖股、主线股（多维图）
- MCP 接口：可接 choice / 同花顺 / 知乎 等 MCP 服务，对提及股票补充分析

目录：~/.stockyidong_ml_yao_history/
    index.json                 # 索引（时间 / 类型 / 备注 / 计数）
    <id>/data.json             # 股票池 + 资讯 + 综合判断文字
    <id>/comp.png              # 综合判断图
"""
from __future__ import annotations

import json
import os
import shutil
import time
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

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
_ORANGE = "#ffa726"
_CYAN = "#4dd0e1"

HIST_DIR = os.path.join(os.path.expanduser("~"), ".stockyidong_ml_yao_history")
INDEX = os.path.join(HIST_DIR, "index.json")
MCP_CFG = os.path.join(os.path.expanduser("~"), ".stockyidong_mcp.json")

MODE_NAME = {"mainline": "主线", "yaogu": "妖股", "main": "主线"}


# ══════════════════════════ 基础读写 ══════════════════════════
def _ensure_dir():
    os.makedirs(HIST_DIR, exist_ok=True)


def _safe(o):
    """转成可 json 序列化的结构（截断超长文字，去掉不可序列化对象）"""
    if o is None or isinstance(o, (bool, int, float)):
        return o
    if isinstance(o, str):
        return o if len(o) <= 4000 else o[:4000]
    if isinstance(o, dict):
        return {str(k): _safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [_safe(v) for v in list(o)[:800]]
    return str(o)[:400]


def load_index() -> list:
    try:
        with open(INDEX, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return sorted(data, key=lambda r: r.get("ts", ""), reverse=True)
    except Exception:
        pass
    return []


def _save_index(rows):
    _ensure_dir()
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)


def get_record(rid) -> dict:
    p = os.path.join(HIST_DIR, str(rid), "data.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# ══════════════════════════ 综合判断图（PIL 渲染） ══════════════════════════
_FONT_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]


def _font(size):
    from PIL import ImageFont
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _strip_emoji(s):
    """综合判断文字里带 emoji 时，PIL 中文会画成方块，这里去掉"""
    out = []
    for ch in str(s):
        o = ord(ch)
        if o >= 0x1F000 or o in range(0x2190, 0x2B00) or o in (0xFE0F, 0x200D):
            continue
        out.append(ch)
    return "".join(out)


def render_comp_png(lines, path, title="", width=1400):
    """把综合判断画布上的文字渲染成一张深色图（保留原文字的配色）"""
    from PIL import Image, ImageDraw

    f_title, f_body = _font(30), _font(20)
    pad, lh = 34, 30
    rows = []
    for item in lines or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            txt, col = _strip_emoji(item[0]), str(item[1] or _FG)
        else:
            txt, col = _strip_emoji(item), _FG
        if not txt.strip():
            continue
        rows.append((txt.rstrip(), col))
    if not rows:
        rows = [("（本次未生成综合判断内容）", _DIM)]

    # 先估算换行后的总高度
    max_chars = int((width - pad * 2) / 11)
    wrapped = []
    for txt, col in rows:
        piece, cur = None, ""
        for ch in txt:
            cur += ch
            if len(cur) >= max_chars:
                wrapped.append((cur, col))
                cur = ""
        if cur.strip():
            wrapped.append((cur, col))
        _ = piece
    h = pad * 2 + 52 + len(wrapped) * lh
    h = max(360, min(4200, h))

    im = Image.new("RGB", (width, h), (13, 17, 23))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, width, 46], fill=(28, 36, 48))
    d.text((pad, 12), title or "综合判断", font=f_title, fill=(255, 213, 79))
    y = 46 + pad
    for txt, col in wrapped:
        try:
            c = col if str(col).startswith("#") else _FG
            d.text((pad, y), txt, font=f_body, fill=c)
        except Exception:
            d.text((pad, y), txt, font=f_body, fill=(230, 237, 243))
        y += lh
        if y > h - lh:
            break
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, quality=92)
    return path


# ══════════════════════════ 存档 ══════════════════════════
def _brief_stocks(rows):
    """股票池精简：只留展示/对比需要的字段"""
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        d = {}
        for k in ("code", "name", "pct", "score", "mentions", "board",
                  "seal", "label", "tags", "sector", "industry", "amount",
                  "turnover", "mf", "reason", "src"):
            if k in r and r[k] not in (None, "", []):
                d[k] = _safe(r[k])
        if d.get("code") or d.get("name"):
            out.append(d)
    return out


def _brief_news(items):
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        out.append({"title": _safe(it.get("title")),
                    "link": _safe(it.get("link")),
                    "source": _safe(it.get("source")),
                    "time": _safe(it.get("time") or it.get("pub")),
                    "direction": _safe(it.get("direction")),
                    "sector": _safe(it.get("sector")),
                    "stocks": _safe(it.get("stocks") or [])})
    return out[:300]


def save_record(snap: dict, tag="", note=""):
    """保存一次「主线/妖股」扫描 + 综合判断

    snap 由 yaogu_scan 的 _yaogu_api["snapshot"]() 生成：
    {mode, stocks, news, comp_lines, keywords, ts}
    """
    if not snap:
        return None
    _ensure_dir()
    now = datetime.now()
    mode = str(snap.get("mode") or "yaogu")
    rid = f"{now:%Y%m%d_%H%M%S}_{'main' if mode.startswith('main') else 'yao'}"
    d = os.path.join(HIST_DIR, rid)
    i = 1
    while os.path.exists(d):
        rid = f"{now:%Y%m%d_%H%M%S}_{mode}_{i}"
        d = os.path.join(HIST_DIR, rid)
        i += 1
    os.makedirs(d, exist_ok=True)

    mname = MODE_NAME.get(mode, mode)
    stocks = _brief_stocks(snap.get("stocks"))
    news = _brief_news(snap.get("news"))
    lines = snap.get("comp_lines") or []
    if not lines:                      # 没生成综合判断时，用股票池兜底出一张图
        lines = [[f"{mname} · 股票池快照（{len(stocks)} 只）", "#ffd54f"]]
        for s in stocks[:24]:
            pct = s.get("pct")
            try:
                pv = float(pct)
            except Exception:
                pv = None
            col = ("#ef5350" if (pv or 0) >= 0 else "#26a69a")
            ps = "" if pv is None else f" {pv:+.2f}%"
            lines.append([f"{s.get('name', '')} {s.get('code', '')}{ps}",
                          col])
    rec = {"id": rid, "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
           "date": now.strftime("%Y-%m-%d"), "mode": mode, "mode_name": mname,
           "tag": tag or "", "note": note or "",
           "keywords": _safe(snap.get("keywords") or []),
           "stocks": stocks, "news": news,
           "comp_lines": _safe(lines)}
    png = ""
    try:
        png = os.path.join(d, "comp.png")
        render_comp_png(lines, png, title=f"{mname} · 综合判断 · {rec['ts']}")
    except Exception as e:  # noqa: BLE001
        print(f"[历史存档] 综合图渲染失败: {e}", flush=True)
        png = ""
    rec["png"] = png
    try:
        with open(os.path.join(d, "data.json"), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        print(f"[历史存档] 写 data.json 失败: {e}", flush=True)

    idx = load_index()
    idx.append({"id": rid, "ts": rec["ts"], "date": rec["date"],
                "mode": mode, "mode_name": mname, "tag": rec["tag"],
                "note": rec["note"], "n_stock": len(stocks),
                "n_news": len(news), "has_png": bool(png),
                "png": png, "dir": d,
                "top": [s.get("name") or s.get("code")
                        for s in stocks[:6]]})
    try:
        _save_index(idx)
    except Exception as e:  # noqa: BLE001
        print(f"[历史存档] 写索引失败: {e}", flush=True)
    print(f"[历史存档] 已保存 {mname}：{len(stocks)} 只 / {len(news)} 条资讯 → {d}",
          flush=True)
    return rid


def update_record(rid, **fields):
    """增改：备注 / 标签"""
    idx = load_index()
    for r in idx:
        if r.get("id") == rid:
            for k in ("note", "tag"):
                if k in fields:
                    r[k] = fields[k]
            break
    _save_index(idx)
    p = os.path.join(HIST_DIR, str(rid), "data.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                rec = json.load(f)
            rec.update({k: v for k, v in fields.items() if k in ("note", "tag")})
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
    return True


def delete_record(rid):
    idx = [r for r in load_index() if r.get("id") != rid]
    _save_index(idx)
    d = os.path.join(HIST_DIR, str(rid))
    try:
        if os.path.isdir(d):
            shutil.rmtree(d)
    except Exception as e:  # noqa: BLE001
        print(f"[历史存档] 删除目录失败: {e}", flush=True)
    return True


_IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")


def attach_copy(src, mode=None, app_note=""):
    """把「综合判断」里另存的 📄 文本 / 💾 图片 归档到最近一条同类型历史记录

    历史数据弹窗里可以直接查看这些附件；找不到对应记录时自动新建一条。
    """
    if not src or not os.path.exists(src):
        return None
    _ensure_dir()
    mode = mode or ""
    idx = load_index()
    cand = [r for r in idx if (not mode or r.get("mode") == mode)]
    rid = cand[0]["id"] if cand else f"{datetime.now():%Y%m%d_%H%M%S}_att"
    d = os.path.join(HIST_DIR, rid)
    try:
        os.makedirs(d, exist_ok=True)
        name = os.path.basename(src)
        dst = os.path.join(d, f"att_{datetime.now():%H%M%S}_{name}")
        shutil.copy2(src, dst)
    except Exception as e:  # noqa: BLE001
        print(f"[历史存档] 归档附件失败: {e}", flush=True)
        return None
    now = datetime.now()
    rec = get_record(rid) or {
        "id": rid, "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
        "date": now.strftime("%Y-%m-%d"), "mode": mode,
        "mode_name": MODE_NAME.get(mode, mode or "附件"),
        "tag": "综合判断附件", "note": app_note, "keywords": [],
        "stocks": [], "news": [], "comp_lines": []}
    att = {"name": name, "path": dst,
           "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
           "kind": ("image" if name.lower().endswith(_IMG_EXT) else "text")}
    rec.setdefault("attachments", []).append(att)
    try:
        with open(os.path.join(d, "data.json"), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        print(f"[历史存档] 写附件失败: {e}", flush=True)
        return None

    hit = False
    for r in idx:
        if r.get("id") == rid:
            r["n_att"] = len(rec.get("attachments") or [])
            hit = True
    if not hit:
        idx.append({"id": rid, "ts": rec["ts"], "date": rec["date"],
                    "mode": rec.get("mode", ""),
                    "mode_name": rec.get("mode_name", "附件"),
                    "tag": rec.get("tag", "综合判断附件"),
                    "note": rec.get("note", ""), "n_stock": 0, "n_news": 0,
                    "has_png": False, "png": "", "dir": d, "top": [],
                    "n_att": 1})
    _save_index(idx)
    print(f"[历史存档] 已归档附件 → {dst}", flush=True)
    return dst


# ══════════════════════════ 对比统计 ══════════════════════════
def records_in(period="all", mode=None):
    """按周期（week/month/all）筛选索引"""
    rows = load_index()
    if mode:
        rows = [r for r in rows if r.get("mode") == mode]
    if period == "all":
        return rows
    days = 7 if period == "week" else 30
    cut = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    return [r for r in rows if str(r.get("date", "")) >= cut]


def aggregate(rows):
    """把多条记录里的股票汇总：出现次数 / 日期 / 类型 / 平均涨幅"""
    agg = {}
    for r in rows:
        rec = get_record(r.get("id"))
        for s in rec.get("stocks") or []:
            key = (s.get("code") or "", s.get("name") or "")
            if not key[0] and not key[1]:
                continue
            a = agg.setdefault(key, {"code": key[0], "name": key[1],
                                     "n": 0, "dates": [], "modes": set(),
                                     "pct": []})
            a["n"] += 1
            a["dates"].append(rec.get("date"))
            a["modes"].add(MODE_NAME.get(rec.get("mode"), "妖股"))
            try:
                a["pct"].append(float(s.get("pct")))
            except Exception:
                pass
    out = []
    for a in agg.values():
        out.append({"code": a["code"], "name": a["name"], "n": a["n"],
                    "dates": sorted(set(a["dates"])),
                    "modes": sorted(a["modes"]),
                    "pct": (sum(a["pct"]) / len(a["pct"])) if a["pct"] else None})
    out.sort(key=lambda x: (-x["n"], -(x["pct"] or -999)))
    return out


# ══════════════════════════ MCP 接口 ══════════════════════════
def load_mcp_cfg() -> dict:
    try:
        with open(MCP_CFG, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return {"servers": {"choice": {"url": "", "token": ""},
                        "ifind": {"url": "", "token": ""},
                        "zhihu": {"url": "", "token": ""}},
            "tools": {"choice": "stock_query", "ifind": "stock_query",
                      "zhihu": "search"}}


def save_mcp_cfg(cfg):
    try:
        with open(MCP_CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[MCP] 保存失败: {e}", flush=True)
        return False


def mcp_call(url, token, tool, args, timeout=20):
    """最小 MCP 客户端：JSON-RPC 2.0 / HTTP（兼容 application/json 与 SSE 响应）"""
    import requests
    if not url:
        return {"ok": False, "err": "未配置 URL"}
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = {"jsonrpc": "2.0", "id": int(time.time() * 1000),
               "method": "tools/call",
               "params": {"name": tool, "arguments": args or {}}}
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        txt = r.text or ""
        if "data:" in txt[:200]:            # SSE 流式响应
            for line in txt.splitlines():
                line = line.strip()
                if line.startswith("data:"):
                    try:
                        return {"ok": True, "data": json.loads(line[5:].strip())}
                    except Exception:
                        continue
        return {"ok": True, "data": json.loads(txt) if txt else {}}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "err": str(e)}


# ══════════════════════════ 历史数据弹窗 ══════════════════════════
def show_history_dialog(root, parent=None, app=None):
    win = tk.Toplevel(root)
    win.title("📚 主线 / 妖股 历史数据 — 增删改 · 综合图 · 对比分析 · MCP")
    win.geometry("1320x840")
    win.configure(bg=_BG)
    try:
        win.attributes("-topmost", True)
        win.after(800, lambda: win.attributes("-topmost", False))
    except Exception:
        pass

    state = {"rows": [], "period": "all", "rid": None, "fig": None}

    head = tk.Frame(win, bg=_CARD, height=44)
    head.pack(fill=tk.X)
    tk.Label(head, text="📚 历史数据", bg=_CARD, fg=_GOLD,
             font=("", 14, "bold")).pack(side=tk.LEFT, padx=12, pady=8)

    body = tk.Frame(win, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
    left = tk.Frame(body, bg=_BG)
    left.pack(side=tk.LEFT, fill=tk.BOTH, expand=False)
    right = tk.Frame(body, bg=_BG)
    right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0))

    cols = ("ts", "mode", "tag", "note", "n_stock", "n_news", "n_att")
    tv = ttk.Treeview(left, columns=cols, show="headings", height=26)
    for c, t, w in (("ts", "时间", 150), ("mode", "类型", 56),
                    ("tag", "关键词", 130), ("note", "备注", 120),
                    ("n_stock", "股票", 46), ("n_news", "资讯", 46),
                    ("n_att", "附件", 46)):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="w" if c in ("ts", "tag", "note") else "center")
    sb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.pack(side=tk.LEFT, fill=tk.Y)

    txt = tk.Text(right, bg=_PANEL, fg=_FG, font=("", 11), wrap="word",
                  height=11, relief="flat")
    txt.pack(fill=tk.BOTH, expand=True)
    fig_fr = tk.Frame(right, bg=_BG, height=392)
    fig_fr.pack(fill=tk.BOTH, expand=False, pady=(6, 0))
    fig_fr.pack_propagate(False)

    # ── 对比图（matplotlib） ──
    try:
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        fig = Figure(figsize=(9.2, 3.85), dpi=100, facecolor=_BG)
        fcv = FigureCanvasTkAgg(fig, master=fig_fr)
        fcv.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        state["fig"], state["fcv"] = fig, fcv
    except Exception:
        pass

    def _fill_tree():
        tv.delete(*tv.get_children())
        rows = records_in(state["period"])
        state["rows"] = rows
        for r in rows:
            tv.insert("", "end", iid=r["id"],
                      values=(r.get("ts", ""), r.get("mode_name", ""),
                              r.get("tag", ""), r.get("note", ""),
                              r.get("n_stock", 0), r.get("n_news", 0),
                              r.get("n_att", 0)))
        _status(f"共 {len(rows)} 条 · 周期：{_period_name(state['period'])}")

    def _period_name(p):
        return {"week": "近一周", "month": "近一月"}.get(p, "全部")

    def _status(s):
        lb_status.config(text=s)

    def _sel():
        s = tv.selection()
        rid = s[0] if s else None
        state["rid"] = rid
        return rid

    def _preview(_e=None):
        rid = _sel()
        txt.delete("1.0", "end")
        if not rid:
            return
        rec = get_record(rid)
        if not rec:
            txt.insert("end", "该记录文件缺失")
            return
        txt.insert("end", f"{rec.get('ts')}  {rec.get('mode_name')}  "
                          f"{rec.get('tag')}\n备注：{rec.get('note')}\n")
        txt.insert("end", "─" * 60 + "\n【股票池】\n")
        for s in (rec.get("stocks") or [])[:40]:
            pct = s.get("pct")
            ps = "" if pct is None else f"{float(pct):+.2f}%"
            txt.insert("end", f"  {s.get('name', ''):<8}"
                              f"{s.get('code', ''):<8}{ps}\n")
        txt.insert("end", "\n【资讯】\n")
        for n in (rec.get("news") or [])[:40]:
            txt.insert("end", f"  · {n.get('title')}\n")
        atts = rec.get("attachments") or []
        if atts:
            txt.insert("end", f"\n【附件 {len(atts)} 个】点「📎 附件」查看\n")
            for a in atts:
                txt.insert("end", f"  📎 {a.get('name')}  {a.get('ts')}\n")

    # ── 附件（综合判断里另存的 📄 文本 / 💾 图片）──
    def _show_file(path, title=""):
        if not path or not os.path.exists(path):
            messagebox.showinfo("提示", "文件不存在（可能已被移动或删除）",
                                parent=win)
            return
        if path.lower().endswith(_IMG_EXT):
            try:
                from PIL import Image, ImageTk
                im = Image.open(path)
                w, h = im.size
                sc = min(1.0, 1000 / max(1, w))
                if sc < 1.0:
                    im = im.resize((int(w * sc), int(h * sc)), Image.LANCZOS)
                top = tk.Toplevel(win)
                top.title(f"🖼 {title or os.path.basename(path)}")
                top.configure(bg=_BG)
                ph = ImageTk.PhotoImage(im)
                lb = tk.Label(top, image=ph, bg=_BG)
                lb.image = ph
                lb.pack(fill=tk.BOTH, expand=True)
                tk.Button(top, text="关闭", command=top.destroy, bg="#455A64",
                          fg="white", relief="flat", padx=14).pack(pady=6)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("打开失败", str(e), parent=win)
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                body = f.read()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("打开失败", str(e), parent=win)
            return
        top = tk.Toplevel(win)
        top.title(f"📄 {title or os.path.basename(path)}")
        top.geometry("900x680")
        top.configure(bg=_BG)
        box = tk.Text(top, bg=_PANEL, fg=_FG, font=("", 11), wrap="word",
                      relief="flat")
        box.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        box.insert("1.0", body)
        tk.Button(top, text="关闭", command=top.destroy, bg="#455A64",
                  fg="white", relief="flat", padx=14).pack(pady=6)

    def _attachments():
        rid = _sel()
        if not rid:
            messagebox.showinfo("提示", "先选一条历史记录", parent=win)
            return
        atts = get_record(rid).get("attachments") or []
        if not atts:
            messagebox.showinfo(
                "提示",
                "这条记录没有附件。\n在「综合判断」里点「📄 文本」或「💾 图片」"
                "导出后会自动归档到这里。", parent=win)
            return
        top = tk.Toplevel(win)
        top.title(f"📎 附件 · {rid}")
        top.geometry("640x360")
        top.configure(bg=_BG)
        lb = tk.Listbox(top, bg=_PANEL, fg=_FG, font=("", 11),
                        selectbackground="#1565C0", relief="flat")
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        for a in atts:
            lb.insert("end", f"{a.get('ts', '')}  {'🖼' if a.get('kind') == 'image' else '📄'}  {a.get('name')}")

        def _open(_e=None):
            s = lb.curselection()
            if s:
                _show_file(atts[s[0]].get("path"), atts[s[0]].get("name"))

        lb.bind("<Double-1>", _open)
        tk.Button(top, text="打开", command=_open, bg="#1565C0", fg="white",
                  relief="flat", padx=18).pack(pady=6)

    def _view_png():
        rid = _sel()
        if not rid:
            return
        r = next((x for x in state["rows"] if x["id"] == rid), None) or {}
        p = r.get("png") or os.path.join(HIST_DIR, rid, "comp.png")
        if not os.path.exists(p):
            messagebox.showinfo("提示", "这条记录没有综合判断图", parent=win)
            return
        try:
            from PIL import Image, ImageTk
            im = Image.open(p)
            w, h = im.size
            scale = min(1.0, 1000 / max(1, w))
            if scale < 1.0:
                im = im.resize((int(w * scale), int(h * scale)),
                               Image.LANCZOS)
            top = tk.Toplevel(win)
            top.title(f"🖼 综合判断图 · {rid}")
            top.configure(bg=_BG)
            ph = ImageTk.PhotoImage(im)
            lb = tk.Label(top, image=ph, bg=_BG)
            lb.image = ph
            lb.pack(fill=tk.BOTH, expand=True)
            tk.Button(top, text="关闭", command=top.destroy,
                      bg="#455A64", fg="white", relief="flat",
                      padx=14).pack(pady=6)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("打开失败", str(e), parent=win)

    def _edit_note():
        rid = _sel()
        if not rid:
            return
        r = next((x for x in state["rows"] if x["id"] == rid), None) or {}
        top = tk.Toplevel(win)
        top.title("✏ 编辑备注 / 关键词")
        top.configure(bg=_BG)
        top.geometry("460x200")
        v1, v2 = tk.StringVar(value=r.get("tag", "")), tk.StringVar(
            value=r.get("note", ""))
        for label, var in (("关键词", v1), ("备注", v2)):
            fr = tk.Frame(top, bg=_BG)
            fr.pack(fill=tk.X, padx=12, pady=6)
            tk.Label(fr, text=label, bg=_BG, fg=_DIM, width=6,
                     anchor="w").pack(side=tk.LEFT)
            tk.Entry(fr, textvariable=var, bg=_CARD, fg=_FG,
                     insertbackground=_FG, relief="flat").pack(
                side=tk.LEFT, fill=tk.X, expand=True)

        def _ok():
            update_record(rid, tag=v1.get().strip(), note=v2.get().strip())
            top.destroy()
            _fill_tree()
            _preview()

        tk.Button(top, text="保存", command=_ok, bg="#2E7D32", fg="white",
                  relief="flat", padx=18).pack(pady=10)

    def _del():
        rid = _sel()
        if not rid:
            return
        if not messagebox.askyesno("删除", "确定删除这条历史记录（含综合图）？",
                                   parent=win):
            return
        delete_record(rid)
        _fill_tree()
        txt.delete("1.0", "end")

    def _open_dir():
        rid = _sel() or ""
        p = os.path.join(HIST_DIR, rid) if rid else HIST_DIR
        try:
            import subprocess
            subprocess.Popen(["open", p])
        except Exception:
            pass

    def _compare():
        rows = records_in(state["period"])
        if not rows:
            messagebox.showinfo("提示", "该周期内没有历史数据", parent=win)
            return
        agg = aggregate(rows)
        if not agg:
            messagebox.showinfo("提示", "没有可对比的股票", parent=win)
            return
        top15 = agg[:10][::-1]
        fig = state.get("fig")
        if fig is None:
            return
        fig.clear()
        from matplotlib.ticker import MaxNLocator
        fig.subplots_adjust(left=0.17, right=0.98, top=0.90, bottom=0.11,
                            hspace=0.60)
        gs = fig.add_gridspec(2, 1, height_ratios=[1.55, 1.0])
        ax = fig.add_subplot(gs[0])
        ax.set_facecolor(_PANEL)
        for s in ax.spines.values():
            s.set_color("#30363d")
        ax.tick_params(colors=_DIM, labelsize=9)
        ax.grid(True, axis="x", alpha=0.15, color=_DIM, lw=0.5)
        names = [f"{s['name'] or s['code']}" for s in top15]
        vals = [s["n"] for s in top15]
        cols = [_GOLD if "主线" in (s["modes"] or []) else _CYAN for s in top15]
        ax.barh(names, vals, color=cols, alpha=0.85)
        for i, s in enumerate(top15):
            extra = f"  {s['pct']:+.1f}%" if s["pct"] is not None else ""
            ax.text(s["n"] + 0.02, i, f"{s['n']}次{extra}", va="center",
                    fontsize=8, color=_FG)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_xlim(0, max(1, max(vals)) * 1.35)
        ax.set_ylim(-0.65, max(1, len(top15)) - 0.35)
        ax.set_title(f"① 出现次数 Top{len(top15)} · {_period_name(state['period'])}"
                     f" · {len(rows)} 份存档（金=主线 / 青=妖股）",
                     color=_FG, fontsize=10, loc="left", pad=6)

        # ② 时间维度：每天 主线 / 妖股 的股票数
        ax2 = fig.add_subplot(gs[1])
        ax2.set_facecolor(_PANEL)
        for s in ax2.spines.values():
            s.set_color("#30363d")
        ax2.tick_params(colors=_DIM, labelsize=8)
        ax2.grid(True, axis="y", alpha=0.15, color=_DIM, lw=0.5)
        per = {}
        for r in rows:
            rec = get_record(r.get("id"))
            d = str(rec.get("date") or r.get("date"))
            m = MODE_NAME.get(rec.get("mode") or r.get("mode"), "妖股")
            n = len(rec.get("stocks") or [])
            per.setdefault(d, {"主线": 0, "妖股": 0})["主线" if m == "主线"
                                                     else "妖股"] += n
        ds = sorted(per)[-14:]
        if ds:
            x = np.arange(len(ds))
            main_v = [per[d]["主线"] for d in ds]
            yao_v = [per[d]["妖股"] for d in ds]
            ax2.bar(x, yao_v, width=0.55, color=_CYAN, alpha=0.85, label="妖股")
            ax2.bar(x, main_v, width=0.55, bottom=yao_v, color=_GOLD,
                    alpha=0.85, label="主线")
            ax2.set_xticks(x)
            ax2.set_xticklabels([d[5:] for d in ds], rotation=30, fontsize=8,
                                color=_DIM)
            lg = ax2.legend(loc="upper left", fontsize=8, frameon=False,
                            labelcolor=_FG, ncol=2)
            lg.get_frame().set_alpha(0)
        ax2.set_title("② 时间维度：每次存档的 主线 / 妖股 股票数",
                      color=_FG, fontsize=10, loc="left")
        state["fcv"].draw_idle()
        txt.delete("1.0", "end")
        txt.insert("end", f"📊 对比分析（{_period_name(state['period'])}）\n\n")
        for s in agg[:30]:
            pct = "" if s["pct"] is None else f"{s['pct']:+.2f}%"
            txt.insert("end",
                       f"  {s['name'] or s['code']:<10}{s['code']:<8}"
                       f"出现 {s['n']} 次  类型 {'/'.join(s['modes'])}"
                       f"  平均涨幅 {pct}\n")

    def _mcp_analyze():
        rid = _sel()
        if not rid:
            messagebox.showinfo("提示", "先选一条历史记录", parent=win)
            return
        rec = get_record(rid)
        stocks = (rec.get("stocks") or [])[:6]
        if not stocks:
            return
        cfg = load_mcp_cfg()
        servers = cfg.get("servers") or {}
        used = {k: v for k, v in servers.items() if (v or {}).get("url")}
        if not used:
            _mcp_settings()
            messagebox.showinfo(
                "MCP 未配置",
                "已在 ~/.stockyidong_mcp.json 生成配置模板。\n"
                "把 choice / ifind（同花顺）/ zhihu 的 MCP 服务地址与 Token 填进去，\n"
                "再点「🔌 MCP 分析」即可对历史里的股票补充数据。", parent=win)
            return
        txt.delete("1.0", "end")
        txt.insert("end", "🔌 MCP 分析中…\n")
        win.update_idletasks()

        def _work():
            out = []
            tools = cfg.get("tools") or {}
            for k, sv in used.items():
                tool = tools.get(k) or "stock_query"
                for s in stocks[:4]:
                    q = s.get("name") or s.get("code")
                    r = mcp_call(sv.get("url"), sv.get("token"), tool,
                                 {"query": q, "code": s.get("code")})
                    if r.get("ok"):
                        out.append((k, q, json.dumps(r.get("data"),
                                                     ensure_ascii=False)[:600]))
                    else:
                        out.append((k, q, f"失败：{r.get('err')}"))
            win.after(0, lambda: _show_mcp(out))

        import threading
        threading.Thread(target=_work, daemon=True).start()

    def _show_mcp(out):
        txt.delete("1.0", "end")
        txt.insert("end", "🔌 MCP 分析结果\n\n")
        for k, q, res in out:
            txt.insert("end", f"【{k}】{q}\n{res}\n\n")

    def _mcp_settings():
        cfg = load_mcp_cfg()
        top = tk.Toplevel(win)
        top.title("🔌 MCP 设置（choice / 同花顺 / 知乎）")
        top.geometry("760x520")
        top.configure(bg=_BG)
        tk.Label(top, text="填 MCP 服务地址（JSON-RPC HTTP）与 Token；"
                           "保存后「🔌 MCP 分析」会调用它查询股票",
                 bg=_BG, fg=_DIM, font=("", 10)).pack(anchor="w", padx=10,
                                                     pady=6)
        box = tk.Text(top, bg=_PANEL, fg=_FG, font=("Menlo", 11), relief="flat")
        box.pack(fill=tk.BOTH, expand=True, padx=10)
        box.insert("1.0", json.dumps(cfg, ensure_ascii=False, indent=2))

        def _save():
            try:
                d = json.loads(box.get("1.0", "end"))
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("格式错误", str(e), parent=top)
                return
            save_mcp_cfg(d)
            top.destroy()
            messagebox.showinfo("已保存", f"写入 {MCP_CFG}", parent=win)

        tk.Button(top, text="保存", command=_save, bg="#2E7D32", fg="white",
                  relief="flat", padx=18).pack(pady=8)

    def _export():
        rid = _sel()
        if not rid:
            return
        rec = get_record(rid)
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(
            parent=win, defaultextension=".json",
            initialfile=f"{rid}.json", filetypes=[("JSON", "*.json")])
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
        _status(f"已导出 {p}")

    def _period(v):
        state["period"] = {"近一周": "week", "近一月": "month"}.get(v, "all")
        _fill_tree()

    # ── 顶部按钮 ──
    for label, bg, fn in (("关闭", "#455A64", win.destroy),
                          ("📂 打开目录", "#37474F", _open_dir),
                          ("🔌 MCP 分析", "#00695C", _mcp_analyze),
                          ("⚙ MCP 设置", "#37474F", _mcp_settings),
                          ("📊 对比分析", "#4527A0", _compare),
                          ("🖼 看综合图", "#1565C0", _view_png),
                          ("📎 附件", "#5C6BC0", _attachments),
                          ("✏ 备注", "#00796B", _edit_note),
                          ("🗑 删除", "#B71C1C", _del),
                          ("📤 导出", "#37474F", _export),
                          ("🔄 刷新", "#37474F", _fill_tree)):
        tk.Button(head, text=label, bg=bg, fg="white", relief="flat",
                  font=("", 10), padx=10, command=fn).pack(side=tk.RIGHT,
                                                           padx=4, pady=7)
    cb = ttk.Combobox(head, values=["全部", "近一周", "近一月"], width=8,
                      state="readonly")
    cb.set("全部")
    cb.pack(side=tk.RIGHT, padx=6)
    cb.bind("<<ComboboxSelected>>", lambda _e: _period(cb.get()))

    lb_status = tk.Label(win, text="", bg=_BG, fg=_DIM, font=("", 10),
                         anchor="w")
    lb_status.pack(fill=tk.X, padx=12, pady=(0, 4))

    tv.bind("<<TreeviewSelect>>", _preview)
    tv.bind("<Double-1>", lambda _e: _view_png())
    _fill_tree()
    return win
