"""🎆 烟花撒网 — 选股撒网 · 自动撒网

主界面「🎆烟花」入口。全市场涨跌/涨停池/行业板块 → 烟花网络图：
- 左：股票池（涨幅榜）
- 中：核心概念（行业板块强弱）
- 中图：烟花撒网动画（中心撒网 → 概念节点 → 粒子）
- 右：烟花撒网（涨停/连板/强势股）
底部：监控股票池数量、风口前哨资金、盘口涨跌、涨停/跌停。
双击个股 → 一目均衡图。
"""

from __future__ import annotations

import json
import math
import os
import queue
import random
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import tkinter as tk
from tkinter import ttk

_BG = "#05080f"
_PANEL = "#0b1220"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_CYAN = "#4fc3f7"

# 十种烟花效果：名称 / 形状 / 配色 / 密度 / 规模
CITIES = ["上海", "香港", "纽约", "东京", "巴黎", "伦敦", "迪拜",
          "悉尼", "北京", "新加坡", "随机"]

PRESETS = [
    {"name": "春节 · 红金满堂", "rate": 30, "n": 110,
     "speed": 5.0, "life": 58, "gravity": 0.05,
     "shapes": ("peony", "chrysanthemum", "double_ring", "kamuro"),
     "palettes": (("#ff1744", "#ffd54f", "#ff8a65"),
                  ("#ff5252", "#ffab40", "#fff59d"))},
    {"name": "婚庆 · 粉紫爱心", "rate": 34, "n": 120,
     "speed": 4.6, "life": 62, "gravity": 0.035,
     "shapes": ("heart", "halo", "peony"),
     "palettes": (("#f48fb1", "#ce93d8", "#ffffff"),
                  ("#ff80ab", "#b39ddb", "#ffd1dc"))},
    {"name": "元旦 · 蓝白流星", "rate": 30, "n": 100,
     "speed": 5.6, "life": 50, "gravity": 0.04,
     "shapes": ("ring", "crossette", "glitter"),
     "palettes": (("#4fc3f7", "#e3f2fd", "#81d4fa"),
                  ("#29b6f6", "#ffffff", "#b3e5fc"))},
    {"name": "烟火大会 · 七彩齐放", "rate": 20, "n": 150,
     "speed": 5.4, "life": 60, "gravity": 0.05,
     "shapes": ("multi", "chrysanthemum", "palm", "double_ring", "star",
               "peony", "ring", "heart", "willow", "kamuro",
               "waterfall", "glitter", "bees", "halo", "crossette",
               "bouquet", "ball"),
     "palettes": (("#ff5252", "#ffd54f", "#4fc3f7"),
                  ("#b39ddb", "#80cbc4", "#ff8a65"),
                  ("#f48fb1", "#fff59d", "#90caf9"))},
    {"name": "生日 · 彩虹瀑布", "rate": 26, "n": 130,
     "speed": 3.6, "life": 82, "gravity": 0.045,
     "shapes": ("willow", "bouquet", "star"),
     "palettes": (("#ff1744", "#ff9800", "#ffeb3b"),
                  ("#4caf50", "#29b6f6", "#ab47bc"))},
    {"name": "中秋 · 金月流萤", "rate": 32, "n": 110,
     "speed": 3.2, "life": 92, "gravity": 0.03,
     "shapes": ("willow", "halo", "kamuro"),
     "palettes": (("#ffd54f", "#ffb300", "#fff8e1"),
                  ("#ffca28", "#ffe082", "#ff8f00"))},
    {"name": "国庆 · 红黄礼赞", "rate": 26, "n": 120,
     "speed": 5.2, "life": 56, "gravity": 0.05,
     "shapes": ("ring", "double_ring", "star", "crossette"),
     "palettes": (("#ff1744", "#ffd54f", "#ff5252"),
                  ("#ffab00", "#ffeb3b", "#ff6d00"))},
    {"name": "圣诞 · 红绿雪夜", "rate": 30, "n": 105,
     "speed": 4.8, "life": 54, "gravity": 0.055,
     "shapes": ("peony", "glitter", "palm"),
     "palettes": (("#ff1744", "#66bb6a", "#ffffff"),
                  ("#e53935", "#a5d6a7", "#eceff1"))},
    {"name": "星空 · 蓝紫银河", "rate": 36, "n": 95,
     "speed": 4.2, "life": 72, "gravity": 0.025,
     "shapes": ("ball", "glitter", "halo"),
     "palettes": (("#4fc3f7", "#b39ddb", "#e1bee7"),
                  ("#64b5f6", "#9575cd", "#b3e5fc"))},
    {"name": "跨年 · 金色瀑布", "rate": 18, "n": 140,
     "speed": 3.8, "life": 100, "gravity": 0.06,
     "shapes": ("willow", "kamuro", "waterfall"),
     "palettes": (("#ffd54f", "#ffb300", "#fff59d"),
                  ("#ffca28", "#ff8f00", "#ffe082"))},
]


def _f(v, d=0.0):
    try:
        x = float(v)
        return d if x != x else x
    except Exception:
        return d


def _color(p: float) -> str:
    if p >= 3:
        return "#ff5252"
    if p >= 1:
        return "#ffab40"
    if p >= -1:
        return "#4fc3f7"
    return "#26a69a"


# ── 数据 ──────────────────────────────────────────────────────────────

def _spot() -> dict:
    import akshare as ak
    df = ak.stock_zh_a_spot()
    df = df.copy()
    df["pct"] = df["涨跌幅"].astype(float)
    pct = df["pct"]
    up = int((pct > 0).sum())
    dn = int((pct < 0).sum())
    lu = int((pct >= 9.8).sum())
    ld = int((pct <= -9.8).sum())
    hot = df.sort_values("pct", ascending=False).head(40)
    rows = []
    for _, r in hot.iterrows():
        rows.append({"code": str(r["代码"]), "name": str(r["名称"]),
                     "pct": float(r["pct"]),
                     "turn": _f(r.get("换手率"))})
    return {"rows": rows, "up": up, "down": dn, "limit_up": lu,
            "limit_dn": ld, "total": len(df)}


def scan_market() -> dict:
    from ui.market_cockpit import _industries, _zt_pool

    t0 = time.time()
    res = {"err": [], "elapsed": 0}
    with ThreadPoolExecutor(max_workers=3) as ex:
        fs = ex.submit(_spot)
        fi = ex.submit(_industries)
        fz = ex.submit(_zt_pool)
        try:
            res["spot"] = fs.result()
        except Exception as e:
            res["err"].append(f"行情: {e}")
            res["spot"] = {}
        try:
            res["ind"] = fi.result()
        except Exception as e:
            res["err"].append(f"板块: {e}")
            res["ind"] = []
        try:
            res["zt"] = fz.result()
        except Exception as e:
            res["err"].append(f"涨停池: {e}")
            res["zt"] = {"rows": [], "zb": 0}

    spot = res.get("spot") or {}
    inds = res.get("ind") or []
    zt = (res.get("zt") or {}).get("rows") or []
    lu = spot.get("limit_up", 0)
    zb = (res.get("zt") or {}).get("zb", 0)

    # 撒网名单：连板优先，其次涨停池，再其次涨幅榜
    net_rows = []
    seen = set()
    for r in sorted(zt, key=lambda x: (x["lb"], x["score"]), reverse=True):
        if r["code"] in seen:
            continue
        seen.add(r["code"])
        net_rows.append({"code": r["code"], "name": r["name"],
                         "pct": _f(r.get("pct")),
                         "tag": f"{r['lb']}连板" if r["lb"] >= 2 else "涨停"})
    for r in (spot.get("rows") or []):
        if len(net_rows) >= 24:
            break
        if r["code"] in seen:
            continue
        seen.add(r["code"])
        net_rows.append({"code": r["code"], "name": r["name"],
                         "pct": r["pct"], "tag": "强势"})

    # 核心概念：行业板块前 14
    concepts = inds[:14] if inds else []
    if not concepts:
        from collections import Counter
        cnt = Counter(r.get("ind", "") for r in zt)
        concepts = [{"name": k or "其他", "pct": 0.0, "net": 0.0,
                     "leader": "", "leader_pct": 0.0}
                    for k, _n in cnt.most_common(14)]

    frontier = sum(max(0.0, c["net"]) for c in concepts[:5])

    lu_spot = spot.get("limit_up", 0)
    zb_spot = max(zb, lu_spot - len(zt) if zt else 0)
    seal_rate = (lu_spot / (lu_spot + zb) * 100) if (lu_spot + zb) else 0.0

    alerts = []
    for r in (zt or [])[:3]:
        alerts.append(f"🚀 {r['name']} {r['lb']}连板 · 封单 {r['fund']:.2f}亿")
    if zt:
        alerts.append(f"⚠ 炸板 {zb} 只 · 封板率 {seal_rate:.0f}%")
    if concepts:
        c = concepts[0]
        alerts.append(f"🔥 最强方向 {c['name']} {c['pct']:+.2f}%"
                      + (f" · 领涨 {c['leader']}" if c.get("leader") else ""))
    total = max(1, spot.get("total", 1))
    alerts.append(f"📊 上涨占比 {spot.get('up', 0) / total * 100:.0f}% · "
                  f"涨停 {lu_spot} / 跌停 {spot.get('limit_dn', 0)}")

    res.update({"concepts": concepts, "pool": net_rows,
                "frontier": frontier, "seal_rate": seal_rate,
                "zb": zb, "alerts": alerts})
    res["elapsed"] = round(time.time() - t0, 1)
    return res


# ── 烟花画布 ──────────────────────────────────────────────────────────

_MUSIC_CFG = os.path.join(os.path.expanduser("~"),
                          ".stockyidong_firework_music.json")


def _load_music_files():
    """读取用户导入的烟花配乐列表"""
    try:
        with open(_MUSIC_CFG, encoding="utf-8") as f:
            data = json.load(f)
        return [p for p in data.get("files", [])
                if isinstance(p, str) and os.path.exists(p)]
    except Exception:
        return []


def _save_music_files(files):
    try:
        with open(_MUSIC_CFG, "w", encoding="utf-8") as f:
            json.dump({"files": list(files)}, f, ensure_ascii=False,
                      indent=2)
    except Exception as e:
        print(f"[烟花] 保存歌曲列表失败: {e}", flush=True)


# ── 🌐 50 首热门中文歌曲（点歌名可跳正版平台搜索，再导入本地文件）──
POPULAR_50 = [
    ("广岛之恋", "莫文蔚/张洪量"), ("后来", "刘若英"), ("童话", "光良"),
    ("江南", "林俊杰"), ("七里香", "周杰伦"), ("晴天", "周杰伦"),
    ("稻香", "周杰伦"), ("青花瓷", "周杰伦"), ("简单爱", "周杰伦"),
    ("告白气球", "周杰伦"), ("演员", "薛之谦"), ("丑八怪", "薛之谦"),
    ("认真的雪", "薛之谦"), ("小幸运", "田馥甄"), ("岁月神偷", "金玟岐"),
    ("平凡之路", "朴树"), ("生如夏花", "朴树"), ("夜空中最亮的星", "逃跑计划"),
    ("追光者", "岑宁儿"), ("体面", "于文文"), ("说散就散", "袁娅维"),
    ("我们不一样", "大壮"), ("春天里", "汪峰"), ("存在", "汪峰"),
    ("北京北京", "汪峰"), ("怒放的生命", "汪峰"), ("蓝莲花", "许巍"),
    ("曾经的你", "许巍"), ("成都", "赵雷"), ("南方姑娘", "赵雷"),
    ("理想三旬", "陈鸿宇"), ("斑马斑马", "宋冬野"), ("董小姐", "宋冬野"),
    ("安和桥", "宋冬野"), ("消愁", "毛不易"), ("像我这样的人", "毛不易"),
    ("慢慢喜欢你", "莫文蔚"), ("爱情转移", "陈奕迅"), ("十年", "陈奕迅"),
    ("好久不见", "陈奕迅"), ("浮夸", "陈奕迅"), ("红豆", "王菲"),
    ("传奇", "王菲"), ("匆匆那年", "王菲"), ("我愿意", "王菲"),
    ("至少还有你", "林忆莲"), ("爱如潮水", "张信哲"), ("过火", "张信哲"),
    ("朋友", "周华健"), ("花心", "周华健"),
]

_MUSIC_EXTS = (".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".wma")


def _norm_txt(s):
    import re
    return re.sub(r"[\s_\-—·()（）\[\]【】]", "", str(s or "")).lower()


def _music_scan_dirs():
    home = os.path.expanduser("~")
    cands = [os.path.join(home, x) for x in
             ("Music", "Downloads", "Desktop", "Movies", "Documents")]
    return [p for p in cands if os.path.isdir(p)]


def _list_audio_files(dirs, cap=20000):
    out = []
    for d in dirs:
        try:
            for root, _ds, fs in os.walk(d):
                for fn in fs:
                    if fn.lower().endswith(_MUSIC_EXTS):
                        out.append(os.path.join(root, fn))
                        if len(out) >= cap:
                            return out
        except Exception:
            continue
    return out


def _open_popular_library(parent, on_done=None):
    """🌐 50 首热门曲库：搜索正版平台 / 自动匹配本机音乐 / 文件夹批量导入"""
    import threading as _th
    import webbrowser
    from tkinter import filedialog
    from urllib.parse import quote

    dlg = tk.Toplevel(parent)
    dlg.title("🌐 50 首热门曲库")
    dlg.configure(bg="#0f1620")
    dlg.geometry("720x600")
    try:
        dlg.transient(parent)
    except Exception:
        pass

    tk.Label(dlg, text="🌐 50 首热门中文歌曲", bg="#0f1620", fg=_GOLD,
             font=("", 16, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
    tk.Label(dlg, text="版权歌曲请通过 QQ音乐/网易云 等正版平台试听下载，"
                       "再点「导入歌曲」选中本地文件；也可自动匹配你电脑里的音乐。",
             bg="#0f1620", fg=_DIM, font=("", 10), wraplength=680,
             justify=tk.LEFT).pack(anchor="w", padx=16)

    status = tk.Label(dlg, text="双击歌名 = QQ音乐搜索；勾选后可批量搜索",
                      bg="#0f1620", fg="#4fc3f7", font=("", 10))
    status.pack(anchor="w", padx=16, pady=(6, 4))

    mid = tk.Frame(dlg, bg="#0f1620")
    mid.pack(fill=tk.BOTH, expand=True, padx=12)
    cols = ("no", "title", "artist", "state")
    tree = ttk.Treeview(mid, columns=cols, show="headings",
                        selectmode="extended")
    for c, h, w, a in (("no", "#", 38, "center"),
                       ("title", "歌名", 240, "w"),
                       ("artist", "歌手", 170, "w"),
                       ("state", "本地状态", 150, "center")):
        tree.heading(c, text=h)
        tree.column(c, width=w, anchor=a)
    vs = ttk.Scrollbar(mid, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vs.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    vs.pack(side=tk.RIGHT, fill=tk.Y)

    state = {"files": _load_music_files()}

    def _imported(title):
        nt = _norm_txt(title)
        return any(nt and nt in _norm_txt(os.path.basename(p))
                   for p in state["files"])

    def _fill():
        tree.delete(*tree.get_children())
        for i, (t, a) in enumerate(POPULAR_50, 1):
            tree.insert("", "end", iid=str(i),
                        values=(i, t, a,
                                "✅ 已导入" if _imported(t) else "—"))

    _fill()

    def _selected():
        out = []
        for iid in tree.selection():
            try:
                i = int(iid) - 1
                if 0 <= i < len(POPULAR_50):
                    out.append(POPULAR_50[i])
            except Exception:
                pass
        return out

    def _search(netease=False):
        items = _selected()
        if not items:
            status.config(text="请先在列表里选中歌曲")
            return
        for t, a in items[:5]:
            q = quote(f"{t} {a}")
            url = (f"https://music.163.com/#/search/m/?s={q}&type=1"
                   if netease else
                   f"https://y.qq.com/n/ryqq/search?w={q}")
            try:
                webbrowser.open(url)
            except Exception:
                pass
        status.config(text=f"已在浏览器打开 {min(len(items), 5)} 首的搜索页，"
                           "下载后请点「＋ 导入歌曲」")

    def _merge(paths):
        new = list(state["files"])
        n0 = len(new)
        for p in paths:
            if p not in new:
                new.append(p)
        if len(new) != n0:
            state["files"] = new
            _save_music_files(new)
        return len(new) - n0

    def _auto_match():
        status.config(text="🔍 正在扫描本机音乐目录（Music/下载/桌面/影片/文稿）…")
        dirs = _music_scan_dirs()

        def worker():
            files = _list_audio_files(dirs)
            picked = []
            cur = list(state["files"])
            for t, _a in POPULAR_50:
                nt = _norm_txt(t)
                for p in files:
                    if nt and nt in _norm_txt(os.path.basename(p)):
                        if p not in cur and p not in picked:
                            picked.append(p)
                        break
            added = _merge(picked)
            dlg.after(0, lambda: _after_match(added, len(files)))

        _th.Thread(target=worker, daemon=True).start()

    def _after_match(added, scanned):
        _fill()
        status.config(text=f"✅ 匹配到 {added} 首并已导入"
                           f"（扫描音频 {scanned} 个）；可在配乐下拉里选择")

    def _pick_folder():
        d = filedialog.askdirectory(parent=dlg, title="选择音乐文件夹")
        if not d:
            return
        status.config(text="🔍 正在扫描文件夹…")

        def worker():
            files = _list_audio_files([d], cap=600)
            added = _merge(files)
            dlg.after(0, lambda: (_fill(), status.config(
                text=f"✅ 已从文件夹导入 {added} 首（共 {len(files)} 个音频）")))

        _th.Thread(target=worker, daemon=True).start()

    def _close():
        try:
            dlg.destroy()
        except Exception:
            pass
        if on_done:
            try:
                on_done()
            except Exception:
                pass

    tree.bind("<Double-Button-1>", lambda _e: _search(False))

    btns = tk.Frame(dlg, bg="#0f1620")
    btns.pack(fill=tk.X, padx=12, pady=10)
    tk.Button(btns, text="🔍 QQ音乐搜索", bg="#1f6feb", fg="white",
              relief=tk.FLAT, font=("", 11, "bold"),
              command=lambda: _search(False)).pack(side=tk.LEFT, padx=3)
    tk.Button(btns, text="🔍 网易云搜索", bg="#C62828", fg="white",
              relief=tk.FLAT, font=("", 11, "bold"),
              command=lambda: _search(True)).pack(side=tk.LEFT, padx=3)
    tk.Button(btns, text="📥 自动匹配本机音乐", bg="#2E7D32", fg="white",
              relief=tk.FLAT, font=("", 11, "bold"),
              command=_auto_match).pack(side=tk.LEFT, padx=3)
    tk.Button(btns, text="📁 文件夹批量导入…", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 11, "bold"),
              command=_pick_folder).pack(side=tk.LEFT, padx=3)
    tk.Button(btns, text="关闭", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 11, "bold"),
              command=_close).pack(side=tk.RIGHT, padx=3)
    dlg.protocol("WM_DELETE_WINDOW", _close)


def _fresh_rec_path(opts, prefix="烟花"):
    """复用录制参数时，为默认文件名生成新的时间戳，避免覆盖"""
    try:
        from ui.video_record import default_path
        if os.path.basename(opts.get("path", "")).startswith(prefix + "_"):
            o = dict(opts)
            o["path"] = default_path(prefix)
            return o
    except Exception:
        pass
    return opts


def _record_options_dialog(parent, title="录制烟花视频", prefix="烟花",
                           initial=None):
    """录制参数弹窗（烟花 / 气候 / 妖股气候共用），返回 dict 或 None"""
    from ui.video_record import default_path
    pre = dict(initial or {})
    dlg = tk.Toplevel(parent)
    dlg.title("🎬 " + title)
    dlg.configure(bg="#0f1620")
    dlg.geometry("560x380")
    try:
        dlg.transient(parent)
        dlg.grab_set()
    except Exception:
        pass

    tk.Label(dlg, text="🎬 " + title, bg="#0f1620", fg=_GOLD,
             font=("", 16, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 8))

    res_var = tk.StringVar(value={
        1080: "1080P", 720: "720P", 540: "540P",
        0: "原始窗口"}.get(pre.get("target_h"), "720P"))
    q_var = tk.StringVar(value={20: "高清", 24: "标准",
                                28: "流畅"}.get(pre.get("crf"), "标准"))
    fps_var = tk.StringVar(value=str(pre.get("fps", 15)))
    _d = pre.get("dur")
    dur_var = tk.StringVar(
        value=f"{_d}秒" if _d in (15, 30, 60) else
        ("手动停止" if pre else "30秒"))
    path_var = tk.StringVar(value=default_path(prefix))

    def _row(r, label, widget):
        tk.Label(dlg, text=label, bg="#0f1620", fg=_FG,
                 font=("", 12)).grid(row=r, column=0, sticky="e",
                                     padx=(16, 8), pady=4)
        widget.grid(row=r, column=1, sticky="w", padx=(0, 16), pady=4)

    cb1 = ttk.Combobox(dlg, textvariable=res_var, state="readonly",
                       width=14, values=["1080P", "720P", "540P",
                                         "原始窗口"])
    _row(1, "分辨率", cb1)
    cb2 = ttk.Combobox(dlg, textvariable=q_var, state="readonly",
                       width=14, values=["高清", "标准", "流畅"])
    _row(2, "清晰度/大小", cb2)
    cb3 = ttk.Combobox(dlg, textvariable=fps_var, state="readonly",
                       width=14, values=["20", "15", "10"])
    _row(3, "帧率", cb3)
    cb4 = ttk.Combobox(dlg, textvariable=dur_var, state="readonly",
                       width=14, values=["15秒", "30秒", "60秒",
                                         "手动停止"])
    _row(4, "时长", cb4)

    pf = tk.Frame(dlg, bg="#0f1620")
    pf.grid(row=5, column=1, sticky="ew", padx=(0, 16), pady=4)
    pe = tk.Entry(pf, textvariable=path_var, bg="#1b2735", fg=_FG,
                  insertbackground=_FG, font=("", 10), width=32,
                  relief=tk.FLAT)
    pe.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def _browse():
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(
            parent=dlg, title="保存视频", defaultextension=".mp4",
            initialfile=os.path.basename(path_var.get()),
            filetypes=[("MP4 视频", "*.mp4")])
        if p:
            path_var.set(p)

    tk.Button(pf, text="浏览", bg="#37474F", fg="white",
              relief=tk.FLAT, command=_browse).pack(side=tk.LEFT, padx=4)
    tk.Label(dlg, text="保存到", bg="#0f1620", fg=_FG,
             font=("", 12)).grid(row=5, column=0, sticky="e",
                                 padx=(16, 8), pady=4)

    est_var = tk.StringVar(value="")
    tk.Label(dlg, textvariable=est_var, bg="#0f1620", fg="#8b949e",
             font=("", 11)).grid(row=6, column=0, columnspan=2,
                                 sticky="w", padx=16, pady=(2, 2))

    def _est(*_):
        h = {"1080P": 1080, "720P": 720, "540P": 540,
             "原始窗口": 1080}[res_var.get()]
        mbps = {1080: {"高清": 6.0, "标准": 4.0, "流畅": 2.5},
                720: {"高清": 4.0, "标准": 2.8, "流畅": 1.8},
                540: {"高清": 2.5, "标准": 1.8, "流畅": 1.2}}[h][q_var.get()]
        d = 0 if dur_var.get() == "手动停止" else int(
            dur_var.get().replace("秒", ""))
        if d:
            est_var.set(f"预计大小约 {mbps * d / 8:.1f} MB · "
                        f"输出 {h}P · {fps_var.get()} fps")
        else:
            est_var.set(f"按手动停止录制 · 约 {mbps / 8:.2f} MB/秒 · "
                        f"输出 {h}P")

    for cb in (cb1, cb2, cb3, cb4):
        cb.bind("<<ComboboxSelected>>", _est)
    _est()

    result = {}

    def _go():
        path = path_var.get().strip()
        if not path:
            return
        if not path.lower().endswith(".mp4"):
            path += ".mp4"
        result.update({
            "path": path, "fps": int(fps_var.get()),
            "target_h": {"1080P": 1080, "720P": 720, "540P": 540,
                         "原始窗口": 0}[res_var.get()],
            "crf": {"高清": 20, "标准": 24, "流畅": 28}[q_var.get()],
            "dur": (0 if dur_var.get() == "手动停止"
                    else int(dur_var.get().replace("秒", ""))),
        })
        dlg.destroy()

    btns = tk.Frame(dlg, bg="#0f1620")
    btns.grid(row=7, column=0, columnspan=2, pady=14)
    tk.Button(btns, text="● 开始录制", bg="#C62828", fg="white",
              font=("", 12, "bold"), relief=tk.FLAT, width=12,
              command=_go).pack(side=tk.LEFT, padx=6)
    tk.Button(btns, text="取消", bg="#37474F", fg="white",
              font=("", 12), relief=tk.FLAT, width=8,
              command=dlg.destroy).pack(side=tk.LEFT, padx=6)
    dlg.wait_window()
    return result or None


class FireworkCanvas(tk.Canvas):
    """夜空 + 城市剪影 + 升空礼花 + 多色爆裂 + 粒子拖尾"""

    LEVELS = (0, 1, 2)  # 关 / 中 / 强

    def __init__(self, parent, audio=None, **kw):
        super().__init__(parent, bg="#04070e", highlightthickness=0, **kw)
        self.nodes = []
        self.particles = []
        self.rings = []
        self.rockets = []
        self.star_ids = []
        self._tick = 0
        self._preset = 1
        self._off = False
        self.mix_mode = False
        self.city = "上海"
        self.show_stock = True
        self._after = None
        self._resize_after = None
        if audio is not None:
            self.audio = audio
        else:
            try:
                from ui.firework_audio import FireworkAudio
                self.audio = FireworkAudio()
            except Exception:
                self.audio = None
        self.bind("<Configure>", self._on_resize)
        self._loop()

    def set_audio(self, on):
        if self.audio is not None:
            self.audio.enabled = bool(on)

    def set_music(self, on):
        if self.audio is not None:
            self.audio.set_music_enabled(bool(on))

    def set_preset(self, idx):
        """0=关闭；1~10 对应十种烟花效果"""
        self._off = (idx == 0)
        self._preset = max(1, min(len(PRESETS), idx or 1))
        if self._off:
            self.particles.clear()
            self.rockets.clear()
            self.rings.clear()
            self.delete("fx")
            self.delete("ring")

    def set_data(self, concepts):
        self.nodes = []
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        cx, cy = w / 2, h / 2
        n = max(1, len(concepts))
        r = min(w, h) * 0.38
        for i, c in enumerate(concepts):
            ang = -math.pi / 2 + i * 2 * math.pi / n
            self.nodes.append({
                "name": c.get("name", ""),
                "pct": _f(c.get("pct")),
                "x": cx + r * math.cos(ang),
                "y": cy + r * math.sin(ang),
                "color": _color(_f(c.get("pct"))),
            })
        self._draw_background()
        self._draw_static()

    def _on_resize(self, _e=None):
        if self._resize_after:
            try:
                self.after_cancel(self._resize_after)
            except Exception:
                pass
        self._resize_after = self.after(200, self._relayout)

    def _relayout(self):
        if not self.nodes:
            return
        self.set_data([{"name": n["name"], "pct": n["pct"]}
                       for n in self.nodes])

    def _draw_background(self):
        """夜空渐变 + 星星 + 城市剪影（低对比，保证文字可读）"""
        self.delete("bg")
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        top, bot = (5, 8, 18), (13, 24, 44)
        bands = 42
        for i in range(bands):
            t = i / max(1, bands - 1)
            r = int(top[0] + (bot[0] - top[0]) * t)
            g = int(top[1] + (bot[1] - top[1]) * t)
            b = int(top[2] + (bot[2] - top[2]) * t)
            y0 = h * i / bands
            y1 = h * (i + 1) / bands + 1
            self.create_rectangle(0, y0, w, y1,
                                  fill=f"#{r:02x}{g:02x}{b:02x}",
                                  outline="", tags="bg")
        self.star_ids = []
        for _ in range(max(40, int(w * h / 9000))):
            x = random.uniform(0, w)
            y = random.uniform(0, h * 0.72)
            rr = random.choice((1, 1, 1, 2))
            sid = self.create_oval(x, y, x + rr, y + rr,
                                   fill=random.choice(
                                       ("#22364a", "#3b5875", "#6b8fb5")),
                                   outline="", tags="bg")
            self.star_ids.append(sid)
        # 城市剪影
        base = h - 6
        self._draw_city(w, h, base)

    def set_city(self, name):
        self.city = name or "上海"
        try:
            self._draw_background()
        except Exception:
            pass

    def set_show_stock(self, on):
        self.show_stock = bool(on)
        try:
            self._draw_static()
        except Exception:
            pass

    def _draw_city(self, w, h, base):
        """程序化城市剪影：通用楼群 + 地标轮廓"""
        city = self.city
        if city == "随机":
            city = random.choice([c for c in CITIES if c != "随机"])
        # 通用楼群（中间留出地标位置）
        x = 0
        gap0, gap1 = w * 0.36, w * 0.64
        while x < w:
            bw = random.uniform(16, 44)
            if x + bw > gap0 and x < gap1:
                x = gap1
                continue
            bh = random.uniform(14, 52)
            self.create_rectangle(x, base - bh, x + bw, base,
                                  fill="#060b13", outline="", tags="bg")
            for wy in range(int(base - bh + 6), int(base - 4), 9):
                for wx in range(int(x + 4), int(x + bw - 4), 8):
                    if random.random() < 0.45:
                        self.create_rectangle(wx, wy, wx + 2, wy + 3,
                                              fill="#24374d", outline="",
                                              tags="bg")
            x += bw + random.uniform(1, 5)
        self._landmark(city, w, h, base)

    def _landmark(self, city, w, h, base):
        cx = w * 0.5
        mh = h * 0.28
        dark = "#060b13"
        lit = "#2b4057"

        def rect(x0, y0, x1, y1, fill=dark, tag="bg"):
            self.create_rectangle(x0, y0, x1, y1, fill=fill,
                                  outline="", tags=tag)

        def poly(pts, fill=dark):
            self.create_polygon(pts, fill=fill, outline="", tags="bg")

        def line(pts, fill=lit, width=2):
            self.create_line(pts, fill=fill, width=width, tags="bg")

        def oval(x0, y0, x1, y1, fill=dark, outline=lit):
            self.create_oval(x0, y0, x1, y1, fill=fill, outline=outline,
                             width=1, tags="bg")

        if city == "巴黎":  # 埃菲尔铁塔
            top = base - mh * 1.25
            poly([(cx - w * 0.055, base), (cx - w * 0.012, top + mh * 0.45),
                  (cx + w * 0.012, top + mh * 0.45),
                  (cx + w * 0.055, base)])
            rect(cx - w * 0.012, top, cx + w * 0.012, top + mh * 0.48)
            line([(cx, top), (cx, top - 10)])
            for k in (0.25, 0.5, 0.75):
                yy = top + mh * k
                line([(cx - w * 0.045 * k, yy), (cx + w * 0.045 * k, yy)],
                     width=1)
        elif city == "上海":  # 东方明珠 + 上海中心 + 环球金融中心
            top = base - mh * 1.05
            line([(cx - w * 0.035, base), (cx, base - mh * 0.55)], width=3)
            line([(cx + w * 0.035, base), (cx, base - mh * 0.55)], width=3)
            line([(cx, base - mh * 0.35), (cx, base)], width=3)
            oval(cx - w * 0.018, base - mh * 0.62, cx + w * 0.018,
                 base - mh * 0.48)
            oval(cx - w * 0.012, base - mh * 0.85, cx + w * 0.012,
                 base - mh * 0.74)
            line([(cx, top), (cx, top - 12)])
            # 上海中心（扭转高楼）
            px = cx + w * 0.11
            poly([(px - w * 0.028, base), (px - w * 0.016, base - mh * 1.3),
                  (px + w * 0.016, base - mh * 1.3),
                  (px + w * 0.028, base)])
            # 环球金融中心
            qx = cx - w * 0.11
            poly([(qx - w * 0.032, base), (qx - w * 0.022, base - mh * 1.15),
                  (qx + w * 0.022, base - mh * 1.15),
                  (qx + w * 0.032, base)])
            rect(qx - w * 0.006, base - mh * 1.02, qx + w * 0.006,
                 base - mh * 0.94, fill="#0b1524")
        elif city == "纽约":  # 帝国大厦 + 世贸一号
            x0 = cx - w * 0.09
            rect(x0 - w * 0.02, base - mh * 0.95, x0 + w * 0.02, base)
            rect(x0 - w * 0.013, base - mh * 1.1, x0 + w * 0.013,
                 base - mh * 0.95)
            line([(x0, base - mh * 1.1), (x0, base - mh * 1.32)], width=2)
            px = cx + w * 0.08
            poly([(px - w * 0.026, base), (px - w * 0.015, base - mh * 1.45),
                  (px, base - mh * 1.52), (px + w * 0.015, base - mh * 1.45),
                  (px + w * 0.026, base)])
        elif city == "东京":  # 东京塔 + 晴空塔
            top = base - mh * 1.15
            poly([(cx - w * 0.05, base), (cx - w * 0.01, top + mh * 0.4),
                  (cx + w * 0.01, top + mh * 0.4),
                  (cx + w * 0.05, base)])
            rect(cx - w * 0.008, top, cx + w * 0.008, top + mh * 0.42)
            line([(cx, top), (cx, top - 10)])
            sx = cx + w * 0.12
            poly([(sx - w * 0.018, base), (sx - w * 0.005, base - mh * 1.5),
                  (sx + w * 0.005, base - mh * 1.5),
                  (sx + w * 0.018, base)])
            line([(sx, base - mh * 1.5), (sx, base - mh * 1.62)], width=2)
        elif city == "伦敦":  # 大本钟 + 伦敦眼
            x0 = cx - w * 0.07
            rect(x0 - w * 0.018, base - mh * 1.1, x0 + w * 0.018, base)
            poly([(x0 - w * 0.022, base - mh * 1.1),
                  (x0, base - mh * 1.28),
                  (x0 + w * 0.022, base - mh * 1.1)])
            oval(x0 - w * 0.011, base - mh * 1.02, x0 + w * 0.011,
                 base - mh * 0.86, fill="#0b1524")
            ex = cx + w * 0.09
            er = w * 0.055
            oval(ex - er, base - mh * 0.45 - er, ex + er,
                 base - mh * 0.45 + er, fill="", outline=lit)
            for k in range(0, 360, 45):
                a = math.radians(k)
                line([(ex, base - mh * 0.45),
                      (ex + math.cos(a) * er,
                       base - mh * 0.45 + math.sin(a) * er)], width=1)
        elif city == "迪拜":  # 哈利法塔
            poly([(cx - w * 0.035, base), (cx - w * 0.012, base - mh * 1.5),
                  (cx - w * 0.004, base - mh * 1.78),
                  (cx + w * 0.004, base - mh * 1.78),
                  (cx + w * 0.012, base - mh * 1.5),
                  (cx + w * 0.035, base)])
            line([(cx, base - mh * 1.78), (cx, base - mh * 1.95)], width=2)
        elif city == "悉尼":  # 歌剧院 + 海港大桥
            poly([(cx - w * 0.12, base), (cx - w * 0.12, base - mh * 0.35),
                  (cx - w * 0.08, base - mh * 0.55),
                  (cx - w * 0.05, base - mh * 0.32),
                  (cx - w * 0.01, base - mh * 0.5), (cx + w * 0.02, base)])
            self.create_arc(cx + w * 0.03, base - mh * 0.75,
                            cx + w * 0.2, base + mh * 0.15,
                            start=0, extent=180, style="arc",
                            outline=lit, width=2, tags="bg")
            line([(cx + w * 0.03, base), (cx + w * 0.2, base)],
                 fill=lit, width=2)
        elif city == "香港":  # 中银大厦 + IFC
            x0 = cx - w * 0.08
            poly([(x0 - w * 0.03, base), (x0, base - mh * 1.25),
                  (x0 + w * 0.02, base - mh * 0.9),
                  (x0 + w * 0.035, base - mh * 1.05),
                  (x0 + w * 0.035, base)])
            px = cx + w * 0.08
            rect(px - w * 0.022, base - mh * 1.4, px + w * 0.022, base)
            poly([(px - w * 0.022, base - mh * 1.4),
                  (px, base - mh * 1.52), (px + w * 0.022, base - mh * 1.4)])
        elif city == "北京":  # 中国尊 + 央视大楼
            poly([(cx - w * 0.03, base), (cx - w * 0.022, base - mh * 1.2),
                  (cx, base - mh * 1.4), (cx + w * 0.022, base - mh * 1.2),
                  (cx + w * 0.03, base)])
            x0 = cx - w * 0.14
            rect(x0 - w * 0.02, base - mh * 0.7, x0 + w * 0.01, base)
            rect(x0 + w * 0.03, base - mh * 0.7, x0 + w * 0.06, base)
            rect(x0 - w * 0.02, base - mh * 0.7, x0 + w * 0.06,
                 base - mh * 0.6)
        elif city == "新加坡":  # 金沙 + 摩天轮
            for dx in (-0.05, 0, 0.05):
                rect(cx + w * dx - w * 0.012, base - mh * 0.95,
                     cx + w * dx + w * 0.012, base)
            poly([(cx - w * 0.07, base - mh * 0.95),
                  (cx + w * 0.07, base - mh * 0.95),
                  (cx + w * 0.075, base - mh * 1.05),
                  (cx - w * 0.075, base - mh * 1.05)])
            ex = cx + w * 0.14
            er = w * 0.04
            oval(ex - er, base - mh * 0.5 - er, ex + er,
                 base - mh * 0.5 + er, fill="", outline=lit)
        else:  # 通用高塔
            rect(cx - w * 0.02, base - mh, cx + w * 0.02, base)
            line([(cx, base - mh), (cx, base - mh - 14)], width=2)

    def _label(self, x, y, text, fill, anchor, size=12, bold=False):
        """带深色底衬的文字，防止烟花干扰可读性"""
        fnt = ("PingFang SC", size, "bold" if bold else "normal")
        tw = len(text) * (size * 0.95 if not bold else size)
        if anchor == "w":
            x0, x1 = x - 3, x + tw + 3
        else:
            x0, x1 = x - tw - 3, x + 3
        self.create_rectangle(x0, y - size * 0.75, x1, y + size * 0.75,
                              fill="#0a1424", outline="", tags="labels")
        self.create_text(x, y, text=text, fill=fill, anchor=anchor,
                         font=fnt, tags="labels")

    def _draw_static(self):
        self.delete("static")
        self.delete("beam")
        self.delete("labels")
        if not getattr(self, "show_stock", True):
            return
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        cx, cy = w / 2, h / 2
        # 中心撒网核心
        for rr, cl in ((30, "#14324f"), (21, "#1c4a72"), (12, "#2f7fbf")):
            self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                             outline=cl, width=2, tags="beam")
        self.create_text(cx, cy, text="撒网", fill="#bfe3ff",
                         font=("PingFang SC", 11, "bold"), tags="labels")
        for nd in self.nodes:
            nx, ny = nd["x"], nd["y"]
            mx, my = (cx + nx) / 2, (cy + ny) / 2
            dx, dy = nx - cx, ny - cy
            ln = math.hypot(dx, dy) or 1
            mx += -dy / ln * 30
            my += dx / ln * 30
            self.create_line(cx, cy, mx, my, nx, ny, smooth=True,
                             fill=nd["color"], width=1, dash=(4, 3),
                             tags="beam")
            for rr, wd in ((16, 1), (9, 1)):
                self.create_oval(nx - rr, ny - rr, nx + rr, ny + rr,
                                 outline=nd["color"], width=wd,
                                 tags="beam")
            self.create_oval(nx - 5, ny - 5, nx + 5, ny + 5,
                             fill=nd["color"], outline="", tags="beam")
            tx = nx + (20 if nx >= cx else -20)
            anchor = "w" if nx >= cx else "e"
            self._label(tx, ny - 8, nd["name"], _FG, anchor, 12, True)
            self._label(tx, ny + 9, f"{nd['pct']:+.1f}%", nd["color"],
                        anchor, 12)

    def _scale(self):
        try:
            return max(0.7, min(2.2, min(self.winfo_width(),
                                         self.winfo_height()) / 680))
        except Exception:
            return 1.0

    def _spawn(self, x, y, colors=None, n=None, power=1.0, depth=0,
               shape=None, preset_idx=None):
        ps = PRESETS[(preset_idx if preset_idx is not None
                      else self._preset) - 1]
        palette = colors or random.choice(ps["palettes"])
        shapes = ps.get("shapes") or ("peony",)
        shape = shape or random.choice(shapes)
        n = n or ps["n"]
        life0 = ps["life"]
        sp0 = ps["speed"] * power * self._scale()
        g = ps["gravity"]

        # ── 复合型：先递归生成子爆裂，再画主体 ──
        if depth < 1:
            if shape == "multi":
                for dx, dy in ((-26, 12), (28, -10)):
                    self._spawn(x + dx, y + dy, n=max(40, n // 2),
                                power=power * 0.85, depth=depth + 1,
                                preset_idx=preset_idx)
                shape = "peony"
            elif shape == "double_ring":
                self._spawn(x, y, colors=random.choice(ps["palettes"]),
                            n=max(40, n // 2), power=power * 0.55,
                            depth=depth + 1, shape="ring",
                            preset_idx=preset_idx)
                shape = "ring"
            elif shape == "halo":
                self._spawn(x, y, n=max(24, n // 3), power=power * 0.45,
                            depth=depth + 1, shape="ball",
                            preset_idx=preset_idx)
                shape = "ring"
            elif shape == "crossette":
                for k in range(4):
                    a = k * math.pi / 2 + random.uniform(-0.2, 0.2)
                    self._spawn(x + math.cos(a) * 30,
                                y + math.sin(a) * 30, n=max(18, n // 4),
                                power=power * 0.55, depth=depth + 1,
                                shape="ring", preset_idx=preset_idx)
                shape = "ball"
            elif shape == "bouquet":
                for dx in (-34, 0, 34):
                    self._spawn(x + dx, y - 18, n=max(24, n // 3),
                                power=power * 0.7, depth=depth + 1,
                                shape="ball", preset_idx=preset_idx)
                return

        big = 3
        for i in range(n):
            jitter = 0.0
            drag = 0.992
            flicker = False
            extra_g = 1.0
            if shape == "ring":
                ang = (i / n) * 2 * math.pi + random.uniform(-0.06, 0.06)
                sp = sp0 * random.uniform(0.92, 1.02)
            elif shape == "heart":
                t = random.uniform(0, 2 * math.pi)
                hx = 16 * math.sin(t) ** 3
                hy = -(13 * math.cos(t) - 5 * math.cos(2 * t)
                       - 2 * math.cos(3 * t) - math.cos(4 * t))
                ang = math.atan2(hy, hx)
                sp = sp0 * random.uniform(0.55, 0.85)
            elif shape == "star":
                k = random.randint(0, 4)
                ang = k * 2 * math.pi / 5 + random.uniform(-0.09, 0.09)
                sp = sp0 * random.uniform(0.82, 1.0)
            elif shape == "willow":
                ang = random.uniform(0, 2 * math.pi)
                sp = sp0 * random.uniform(0.3, 0.85)
                extra_g = 1.5
            elif shape == "kamuro":
                ang = random.uniform(0, 2 * math.pi)
                sp = sp0 * random.uniform(0.22, 0.72)
                extra_g = 1.7
                flicker = True
            elif shape == "waterfall":
                ang = math.pi / 2 + random.uniform(-0.38, 0.38)
                sp = sp0 * random.uniform(0.25, 0.7)
                extra_g = 1.6
            elif shape == "palm":
                arm = random.randint(0, 8)
                ang = arm * 2 * math.pi / 9 + random.uniform(-0.03, 0.03)
                sp = sp0 * random.uniform(0.85, 1.0)
                extra_g = 1.25
                big = 5
            elif shape == "chrysanthemum":
                ang = random.uniform(0, 2 * math.pi)
                sp = sp0 * random.uniform(0.4, 1.0)
                extra_g = 1.15
            elif shape == "glitter":
                ang = random.uniform(0, 2 * math.pi)
                sp = sp0 * random.uniform(0.25, 0.7)
                flicker = True
                drag = 0.985
            elif shape == "bees":
                ang = random.uniform(0, 2 * math.pi)
                sp = sp0 * random.uniform(0.3, 0.8)
                jitter = 0.22
                drag = 0.975
            else:  # ball / peony
                ang = random.uniform(0, 2 * math.pi)
                sp = sp0 * random.uniform(0.3, 1.0)
            self.particles.append({
                "x": x, "y": y, "px": x, "py": y,
                "vx": math.cos(ang) * sp, "vy": math.sin(ang) * sp,
                "life": int(life0 * random.uniform(0.75, 1.15)),
                "color": random.choice(palette),
                "size": random.choice((1, 2, 2, 3, 3, 4, big)),
                "g": g * extra_g,
                "drag": drag, "jit": jitter, "flicker": flicker,
            })

    def _loop(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._tick += 1
        w = max(10, self.winfo_width())
        h = max(10, self.winfo_height())
        off = self._off
        ps = PRESETS[max(0, min(len(PRESETS) - 1, self._preset - 1))]

        # 星星闪烁
        if self.star_ids and self._tick % 5 == 0:
            for sid in random.sample(self.star_ids,
                                     min(8, len(self.star_ids))):
                try:
                    self.itemconfig(
                        sid, fill=random.choice(
                            ("#22364a", "#3b5875", "#6b8fb5", "#9fc3e0")))
                except Exception:
                    pass

        if not off:
            # 升空礼花（同放模式更密集，每发随机场景）
            rate = ps["rate"]
            if self.mix_mode:
                rate = max(8, int(rate * 0.5))
            if self._tick % rate == 0:
                rp = (random.randint(1, len(PRESETS))
                      if self.mix_mode else self._preset)
                rps = PRESETS[max(0, min(len(PRESETS) - 1, rp - 1))]
                self.rockets.append({
                    "x": random.uniform(w * 0.1, w * 0.9),
                    "y": h - random.uniform(20, 50),
                    "vy": -random.uniform(5.6, 8.6),
                    "target": random.uniform(h * 0.1, h * 0.45),
                    "color": random.choice(rps["palettes"][0]),
                    "preset": rp,
                })
                if self.audio is not None:
                    self.audio.launch()
            alive_rk = []
            for rk in self.rockets:
                rk["y"] += rk["vy"]
                rk["vy"] += ps["gravity"]
                if rk["y"] <= rk["target"] or rk["vy"] >= -0.6:
                    self._spawn(rk["x"], rk["y"], power=1.2,
                                preset_idx=rk.get("preset"))
                    if self.audio is not None:
                        self.audio.boom()
                    self.rings.append({"x": rk["x"], "y": rk["y"],
                                       "r": 8, "a": 1.0,
                                       "color": rk["color"]})
                else:
                    alive_rk.append(rk)
                    self.particles.append({
                        "x": rk["x"], "y": rk["y"], "px": rk["x"],
                        "py": rk["y"] + 7, "vx": 0, "vy": 0.7,
                        "life": 8, "color": rk["color"], "size": 2,
                        "g": 0.02,
                    })
            self.rockets = alive_rk

        # 粒子（带拖尾）
        alive = []
        for p in self.particles:
            p["px"], p["py"] = p["x"], p["y"]
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += p.get("g", ps["gravity"])
            jit = p.get("jit", 0.0)
            if jit:
                p["vx"] += random.uniform(-jit, jit)
                p["vy"] += random.uniform(-jit, jit)
            dr = p.get("drag", 0.992)
            p["vx"] *= dr
            p["vy"] *= dr
            p["life"] -= 1
            if p["life"] > 0 and -20 < p["y"] < h + 20:
                alive.append(p)
        self.particles = alive if not off else []

        self.delete("fx")
        for p in self.particles:
            col = p["color"] if p["life"] > 12 else "#546e7a"
            if p.get("flicker") and p["life"] % 5 < 2:
                col = "#3a4a5a"
            try:
                self.create_line(p["px"], p["py"], p["x"], p["y"],
                                 fill=col, width=max(1, p["size"] - 1),
                                 capstyle=tk.ROUND, tags="fx")
            except Exception:
                pass
            r = p["size"] if p["life"] > 10 else 1
            self.create_oval(p["x"] - r, p["y"] - r, p["x"] + r, p["y"] + r,
                             fill=col, outline="", tags="fx")

        # 爆裂冲击环
        for rg in self.rings:
            rg["r"] += 3.2
            rg["a"] -= 0.05
        self.rings = [r for r in self.rings if r["a"] > 0]
        self.delete("ring")
        for rg in self.rings:
            self.create_oval(rg["x"] - rg["r"], rg["y"] - rg["r"],
                             rg["x"] + rg["r"], rg["y"] + rg["r"],
                             outline=rg.get("color", "#2f7fbf"), width=1,
                             tags="ring")

        # 节点烟花
        if self.nodes and not off and self._tick % max(30, ps["rate"] + 14) == 0:
            nd = random.choice(self.nodes)
            self._spawn(nd["x"], nd["y"], n=max(24, ps["n"] // 3),
                        power=0.9,
                        preset_idx=(random.randint(1, len(PRESETS))
                                    if self.mix_mode else None))
            self.rings.append({"x": nd["x"], "y": nd["y"], "r": 8,
                               "a": .9, "color": nd["color"]})
            if self.audio is not None:
                self.audio.boom(node=True)

        # 烟花置于文字标签之下，保证可读性
        try:
            self.tag_lower("fx", "beam")
            self.tag_lower("ring", "beam")
        except Exception:
            pass
        try:
            self._after = self.after(45, self._loop)
        except Exception:
            pass

    def stop(self):
        for aid in (self._after, self._resize_after):
            if aid:
                try:
                    self.after_cancel(aid)
                except Exception:
                    pass
        try:
            if self.audio is not None:
                self.audio.stop_music()
        except Exception:
            pass


# ── 深色表格（无白色底，文字按行着色） ──────────────────────────────

class DarkTable(tk.Text):
    def __init__(self, parent, header, widths, dbl_cb=None):
        super().__init__(parent, bg="#060b14", fg=_FG,
                         font=("PingFang SC", 12), bd=0,
                         highlightthickness=0, wrap="none", cursor="hand2",
                         padx=6, pady=2, selectbackground="#1f3a5f")
        x, tabs = 0, []
        for w in widths:
            x += w
            tabs.append(x)
        self.configure(tabs=tuple(tabs))
        self.tag_configure("head", foreground=_CYAN,
                           font=("PingFang SC", 12, "bold"))
        self.header = header
        self.widths = widths
        self.rows = []
        self.dbl_cb = dbl_cb
        self.bind("<Double-1>", self._dbl)
        self._reset()

    def _reset(self):
        self.config(state="normal")
        self.delete("1.0", "end")
        self.insert("end", "\t".join(self.header) + "\n", "head")
        self.config(state="disabled")

    def set_rows(self, rows, colors):
        self.config(state="normal")
        self.delete("1.0", "end")
        self.insert("end", "\t".join(self.header) + "\n", "head")
        self.rows = list(zip(rows, colors))
        for i, (vals, col) in enumerate(self.rows):
            tag = f"r{i}"
            self.tag_configure(tag, foreground=col,
                               background="#08101c" if i % 2 else "#060b14")
            self.insert("end", "\t".join(vals) + "\n", tag)
        self.config(state="disabled")

    def _dbl(self, event):
        try:
            ln = int(self.index(f"@{event.x},{event.y}").split(".")[0])
        except Exception:
            return
        idx = ln - 2
        if 0 <= idx < len(self.rows) and self.dbl_cb:
            self.dbl_cb(self.rows[idx][0])


# ── 窗口 ──────────────────────────────────────────────────────────────

class FireworkScan:
    def __init__(self, win, root, app=None):
        self.win = win
        self.root = root
        self.app = app
        self._q = queue.Queue()
        self._busy = False
        self._auto = False
        self._auto_job = None
        self._alert_idx = 0
        self.alerts = []
        self.pool_rows = []
        self._recording = False
        self._rec_stop = None
        self._rec_job = None
        self._rec_t0 = 0.0
        self._pending_rec = None
        self._build()
        try:
            if getattr(self.canvas, "audio", None) is not None:
                self.canvas.audio.play_music(1)
        except Exception:
            pass
        self.refresh()
        try:
            self.win.after(160, self._poll)
            self.win.after(4000, self._rotate_alert)
        except Exception:
            pass

    def _poll(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            self.win.after(160, self._poll)
        except Exception:
            pass

    def _build(self):
        win = self.win
        win.configure(bg=_BG)
        head = tk.Frame(win, bg="#080d18", height=48)
        head.pack(fill=tk.X)
        head.pack_propagate(False)
        tk.Label(head, text="🎆 选股撒网 · 自动撒网", bg="#080d18",
                 fg=_GOLD, font=("", 18, "bold")).pack(side=tk.LEFT, padx=12)
        self.status = tk.StringVar(value="准备撒网…")
        tk.Label(head, textvariable=self.status, bg="#080d18", fg=_DIM,
                 font=("", 12)).pack(side=tk.LEFT, padx=10)
        tk.Button(head, text="🔄 重新撒网", bg="#1f6feb", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self.refresh).pack(side=tk.RIGHT, padx=8, pady=8)
        tk.Button(head, text="❓ 说明", bg="#455A64", fg="white",
                  font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._help).pack(side=tk.RIGHT, padx=4, pady=8)
        head2 = tk.Frame(win, bg="#0a1220")
        head2.pack(fill=tk.X)
        self.rec_btn = tk.Button(
            head2, text="🎬 录制", bg="#C62828", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._record_click)
        self.rec_btn.pack(side=tk.LEFT, padx=4, pady=6)
        tk.Button(head2, text="⚙", bg="#37474F", fg="white",
                  font=("", 11, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._record_settings).pack(
            side=tk.LEFT, padx=(0, 4), pady=6)
        self.auto_btn = tk.Button(
            head2, text="⏱ 自动:关", bg="#37474f", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._toggle_auto)
        self.auto_btn.pack(side=tk.LEFT, padx=4, pady=6)
        # 十种烟花效果切换
        self.fx_var = tk.StringVar(value="🎇 " + PRESETS[0]["name"])
        mb = tk.Menubutton(head2, textvariable=self.fx_var, bg="#6a1b9a",
                           fg="white", font=("", 12, "bold"),
                           relief=tk.FLAT, cursor="hand2", padx=8)
        menu = tk.Menu(mb, tearoff=0, bg="#0b1220", fg=_FG,
                       activebackground="#1f6feb", activeforeground="white",
                       font=("PingFang SC", 12))
        for i, p in enumerate(PRESETS, start=1):
            menu.add_command(label=p["name"],
                             command=lambda i=i: self._set_fx(i))
        menu.add_separator()
        menu.add_command(label="关闭烟花", command=lambda: self._set_fx(0))
        mb["menu"] = menu
        mb.pack(side=tk.LEFT, padx=6, pady=6)
        self.fx_mb = mb
        # 城市背景切换
        self.city_var = tk.StringVar(value="🏙 上海")
        cmb = tk.Menubutton(head2, textvariable=self.city_var, bg="#004D40",
                            fg="white", font=("", 12, "bold"),
                            relief=tk.FLAT, cursor="hand2", padx=8)
        cmenu = tk.Menu(cmb, tearoff=0, bg="#0b1220", fg=_FG,
                        activebackground="#1f6feb",
                        activeforeground="white",
                        font=("PingFang SC", 12))
        for c in CITIES:
            cmenu.add_command(label=c,
                              command=lambda c=c: self._set_city(c))
        cmb["menu"] = cmenu
        cmb.pack(side=tk.LEFT, padx=4, pady=6)
        # 去除股票内容
        self.show_stock = True
        self.stock_btn = tk.Button(
            head2, text="👁 股票", bg="#263238", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._toggle_stock)
        self.stock_btn.pack(side=tk.LEFT, padx=4, pady=6)
        self.snd_on = True
        self.snd_btn = tk.Button(
            head2, text="🔊 声音", bg="#00695C", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._toggle_sound)
        self.snd_btn.pack(side=tk.LEFT, padx=4, pady=6)
        self.music_on = True
        self.music_btn = tk.Button(
            head2, text="🎵 音乐", bg="#4A148C", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._toggle_music)
        self.music_btn.pack(side=tk.LEFT, padx=4, pady=6)
        self.fs_btn = tk.Button(
            head2, text="🖥 全屏烟花", bg="#1A237E", fg="white",
            font=("", 12, "bold"), relief=tk.FLAT, cursor="hand2",
            command=self._fullscreen)
        self.fs_btn.pack(side=tk.LEFT, padx=4, pady=6)
        from ui.font_tools import make_font_bar
        make_font_bar(head, win, bg="#080d18", fg=_GOLD,
                      default_text="字调 +3")

        body = tk.PanedWindow(win, orient=tk.HORIZONTAL, sashwidth=5,
                              bg="#1c2733")
        body.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.body = body

        def _panel(title, heads, widths, key):
            f = tk.Frame(body, bg=_PANEL)
            tk.Label(f, text=title, bg="#132033", fg=_CYAN,
                     font=("", 13, "bold"), anchor="w").pack(fill=tk.X)
            wrapf = tk.Frame(f, bg="#060b14")
            wrapf.pack(fill=tk.BOTH, expand=True)
            tbl = DarkTable(wrapf, heads, widths, dbl_cb=self._open_row)
            vs = tk.Scrollbar(wrapf, orient="vertical", command=tbl.yview,
                              bg="#0b1220", troughcolor="#060b14",
                              activebackground="#1f3a5f", relief=tk.FLAT)
            tbl.configure(yscrollcommand=vs.set)
            tbl.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vs.pack(side=tk.RIGHT, fill=tk.Y)
            self.tv[key] = tbl
            return f

        self.tv = {}
        left = _panel("📋 股票池", ("名称", "代码", "涨幅", "换手"),
                      (76, 54, 58, 48), "pool")
        mid = _panel("🧠 核心概念", ("概念", "涨幅", "净流入"),
                     (78, 56, 64), "concept")

        center = tk.Frame(body, bg="#070b14")
        self.canvas = FireworkCanvas(center)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        right = tk.Frame(body, bg=_PANEL)
        tk.Label(right, text="🎆 烟花撒网", bg="#132033", fg=_CYAN,
                 font=("", 13, "bold"), anchor="w").pack(fill=tk.X)
        wrap_net = tk.Frame(right, bg="#060b14")
        wrap_net.pack(fill=tk.BOTH, expand=True)
        self.tv["net"] = DarkTable(
            wrap_net, ("名称", "代码", "涨幅", "标签"), (78, 56, 58, 58),
            dbl_cb=self._open_row)
        vs2 = tk.Scrollbar(wrap_net, orient="vertical",
                           command=self.tv["net"].yview, bg="#0b1220",
                           troughcolor="#060b14", activebackground="#1f3a5f",
                           relief=tk.FLAT)
        self.tv["net"].configure(yscrollcommand=vs2.set)
        self.tv["net"].pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vs2.pack(side=tk.RIGHT, fill=tk.Y)
        self.alert_var = tk.StringVar(value="")
        tk.Label(right, textvariable=self.alert_var, bg="#120b06",
                 fg="#ffcc80", font=("PingFang SC", 11), anchor="w",
                 justify=tk.LEFT, wraplength=240).pack(
            fill=tk.X, pady=(2, 4))

        body.add(left, minsize=210, width=238)
        body.add(mid, minsize=175, width=200)
        body.add(center, minsize=420)
        body.add(right, minsize=225, width=250)

        foot = tk.Frame(win, bg="#080d18", height=30)
        foot.pack(fill=tk.X)
        foot.pack_propagate(False)
        self.foot = tk.StringVar(value="📡 监控中…")
        tk.Label(foot, textvariable=self.foot, bg="#080d18", fg=_DIM,
                 font=("", 12)).pack(side=tk.LEFT, padx=10)

    # ── 刷新 ──
    def refresh(self):
        if self._busy:
            return
        self._busy = True
        self.status.set("⏳ 正在撒网（行情/板块/涨停池）…")

        def worker():
            try:
                res = scan_market()
            except Exception as e:
                res = {"err": [str(e)]}
            self._q.put(lambda: self._apply(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, res):
        self._busy = False
        spot = res.get("spot") or {}
        inds = res.get("concepts") or []
        pool = res.get("pool") or []
        zt = (res.get("zt") or {}).get("rows") or []
        self.pool_rows = pool

        rows = spot.get("rows") or []
        self.tv["pool"].set_rows(
            [[r["name"], r["code"], f"{r['pct']:+.2f}%",
              f"{r['turn']:.1f}%"] for r in rows],
            [_color(r["pct"]) for r in rows])

        self.tv["concept"].set_rows(
            [[c["name"], f"{c['pct']:+.2f}%", f"{c['net']:+.2f}"]
             for c in inds],
            [_color(_f(c["pct"])) for c in inds])

        net_cols = []
        for r in pool:
            if "板" in r["tag"] or r["tag"] == "涨停":
                h = abs(hash(r["name"]))
                net_cols.append(("#ff1744", "#ff5252", "#ff8a65")[h % 3])
            else:
                net_cols.append(_color(_f(r["pct"])))
        self.tv["net"].set_rows(
            [[r["name"], r["code"], f"{r['pct']:+.2f}%", r["tag"]]
             for r in pool], net_cols)

        self.canvas.set_data(inds)
        self.alerts = res.get("alerts") or []
        self._alert_idx = 0
        self._rotate_alert()
        self.status.set(f"✅ 撒网完成 · {res.get('elapsed', '—')}s · "
                        f"概念 {len(inds)} / 撒网 {len(pool)}")
        self.foot.set(
            f"📡 监控股票池 {spot.get('total', 0)} 只 · "
            f"💰 风口前哨 {res.get('frontier', 0):.1f}亿 · "
            f"📈 涨 {spot.get('up', 0)} / 跌 {spot.get('down', 0)} · "
            f"🚀 涨停 {spot.get('limit_up', 0)} / 跌停 {spot.get('limit_dn', 0)} · "
            f"🧨 炸板 {res.get('zb', 0)} · 封板率 {res.get('seal_rate', 0):.0f}%")

        # 标签缓存：供妖股/主线打 🎆 标签
        CACHE_POOL["codes"] = {r["code"] for r in pool}

    def _rotate_alert(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        if self.alerts:
            self.alert_var.set(self.alerts[self._alert_idx % len(self.alerts)])
            self._alert_idx += 1
        try:
            self.win.after(4000, self._rotate_alert)
        except Exception:
            pass

    # ── 交互 ──
    def _toggle_auto(self):
        self._auto = not self._auto
        self.auto_btn.config(
            text="⏱ 自动:开" if self._auto else "⏱ 自动:关",
            bg="#2e7d32" if self._auto else "#37474f")
        if self._auto:
            self._auto_tick()
        elif self._auto_job:
            try:
                self.win.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None

    def _set_fx(self, idx):
        self.canvas.set_preset(idx)
        self.fx_var.set("🎇 " + (PRESETS[idx - 1]["name"] if idx else "已关闭"))
        audio = getattr(self.canvas, "audio", None)
        if audio is not None:
            if idx == 0 or not getattr(self, "music_on", True):
                audio.stop_music()
            else:
                audio.play_music(idx)

    def _toggle_stock(self):
        self.show_stock = not getattr(self, "show_stock", True)
        self.canvas.set_show_stock(self.show_stock)
        self.stock_btn.config(
            text="👁 股票" if self.show_stock else "🚫 股票",
            bg="#263238" if self.show_stock else "#4E342E")

    def _set_city(self, name):
        self.canvas.set_city(name)
        self.city_var.set("🏙 " + name)

    def _toggle_music(self):
        self.music_on = not getattr(self, "music_on", True)
        self.canvas.set_music(self.music_on)
        audio = getattr(self.canvas, "audio", None)
        if audio is not None:
            if self.music_on and not self.canvas._off:
                audio.play_music(self.canvas._preset)
            else:
                audio.stop_music()
        self.music_btn.config(
            text="🎵 音乐" if self.music_on else "🔕 音乐",
            bg="#4A148C" if self.music_on else "#37474F")

    def _fullscreen(self):
        try:
            exist = getattr(self, "_fs_win", None)
            if exist is not None:
                try:
                    if exist.winfo_exists():
                        exist.lift()
                        exist.focus_force()
                        return
                except Exception:
                    pass
            audio = getattr(self.canvas, "audio", None)
            if audio is not None:
                audio.stop_music()
            restore = bool(getattr(self, "music_on", True))
            self.win.withdraw()

            def back():
                self._fs_win = None
                try:
                    self.win.deiconify()
                    self.win.lift()
                except Exception:
                    pass
                if (restore and self.canvas.audio is not None
                        and not self.canvas._off):
                    self.canvas.audio.play_music(self.canvas._preset)

            try:
                self._fs_win = open_fireworks_fullscreen(
                    self.win, preset_idx=self.canvas._preset,
                    on_close=back)
            except Exception:
                self.win.deiconify()
                raise
        except Exception as e:
            print(f"[烟花] 全屏模式打开失败: {e}", flush=True)
            import traceback
            traceback.print_exc()

    def _toggle_sound(self):
        self.snd_on = not self.snd_on
        self.canvas.set_audio(self.snd_on)
        self.snd_btn.config(
            text="🔊 声音" if self.snd_on else "🔇 静音",
            bg="#00695C" if self.snd_on else "#37474F")

    def _help(self):
        try:
            from ui.help_dialog import show_help_dialog
            show_help_dialog(self.win)
        except Exception as e:
            print(f"[烟花] 打开说明失败: {e}", flush=True)

    # ── 视频录制 ──
    def _record_click(self):
        if self._recording:
            if self._rec_stop is not None:
                self._rec_stop.set()
            self.rec_btn.config(text="⏳ 保存中…", state=tk.DISABLED)
            return
        self._record_dialog()

    def _record_dialog(self):
        opts = getattr(self, "_last_rec_opts", None)
        if opts is None:
            opts = _record_options_dialog(self.win)
            if not opts:
                return
        else:
            opts = _fresh_rec_path(opts)
        self._last_rec_opts = opts
        self._pending_rec = (opts["path"], opts["fps"], opts["target_h"],
                             opts["crf"], opts["dur"])
        self._recording = True
        self.rec_btn.config(text="⏳ 即将开始…", bg="#8E24AA")

        self.win.after(300, self._start_rec)

    def _record_settings(self):
        opts = _record_options_dialog(self.win)
        if opts:
            self._last_rec_opts = opts

    def _start_rec(self):
        if not getattr(self, "_pending_rec", None):
            return
        path, fps, th, crf, dur = self._pending_rec
        self._rec_stop = threading.Event()
        self._rec_t0 = time.time()
        self._recording = True
        self.rec_btn.config(text="⏹ 录制中 0s", bg="#D32F2F",
                            state=tk.NORMAL)
        self.alert_var.set("🎬 录制中… 点击「⏹ 录制中」可提前结束")
        try:
            geo = (self.win.winfo_rootx(), self.win.winfo_rooty(),
                   self.win.winfo_width(), self.win.winfo_height(),
                   self.win.winfo_screenwidth(),
                   self.win.winfo_screenheight())
        except Exception:
            geo = None

        def worker():
            from ui.video_record import record_window, mux_audio
            ok, msg, frames = record_window(
                self.win, path, fps=fps, target_h=th, crf=crf,
                duration=dur, stop_event=self._rec_stop, geo=geo)
            audio = getattr(self.canvas, "audio", None)
            events = audio.stop_record() if audio is not None else []
            music_idx = getattr(audio, "_music_idx", 0) if audio else 0
            music_file = getattr(audio, "_music_file", None) if audio else None
            if ok and (events or music_idx or music_file):
                wav = path + ".wav"
                dur_v = max(1.0, frames / max(1, fps))
                if audio.export_wav(events, dur_v, wav,
                                    music_idx=music_idx or None,
                                    music_file=music_file):
                    mux_audio(path, wav)
                try:
                    os.remove(wav)
                except Exception:
                    pass
            self._q.put(lambda: self._rec_done(ok, msg, frames, path))

        if getattr(self.canvas, "audio", None) is not None:
            self.canvas.audio.start_record()
        threading.Thread(target=worker, daemon=True).start()
        self._rec_tick()

    def _rec_tick(self):
        if not self._recording:
            return
        el = int(time.time() - self._rec_t0)
        try:
            self.rec_btn.config(text=f"⏹ 录制中 {el}s")
        except Exception:
            return
        self._rec_job = self.win.after(500, self._rec_tick)

    def _rec_done(self, ok, msg, frames, path):
        self._recording = False
        self._rec_stop = None
        self._pending_rec = None
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        try:
            self.rec_btn.config(text="🎬 录制", bg="#C62828",
                                state=tk.NORMAL)
        except Exception:
            pass
        from tkinter import messagebox
        if ok:
            try:
                sz = os.path.getsize(path) / 1e6
            except Exception:
                sz = 0
            self.alert_var.set(
                f"🎬 视频已保存：{os.path.basename(path)}（{sz:.1f} MB）")
            messagebox.showinfo(
                "录制完成",
                f"已保存：\n{path}\n\n{frames} 帧 · {sz:.1f} MB",
                parent=self.win)
            try:
                import subprocess
                subprocess.run(["open", "-R", path], check=False)
            except Exception:
                pass
        else:
            messagebox.showerror(
                "录制失败",
                f"{msg}\n\n若录到黑屏，请到 系统设置 → 隐私与安全性 → "
                "屏幕录制 中授权本程序后重试。",
                parent=self.win)

    def _auto_tick(self):
        if not self._auto:
            return
        self.refresh()
        try:
            self._auto_job = self.win.after(60000, self._auto_tick)
        except Exception:
            self._auto_job = None

    def _open_row(self, vals):
        if len(vals) < 2:
            return
        name, code = vals[0], vals[1]
        try:
            from ui.tab_finance_calendar import open_kline_dialog
            peers, seen = [], set()
            for r in self.pool_rows:
                if r["code"] not in seen:
                    seen.add(r["code"])
                    peers.append((r["name"], r["code"]))
            open_kline_dialog(self.win, code, name, peers=peers[:12],
                              subtitle="烟花撒网 · 选股撒网/核心概念")
        except Exception as e:
            print(f"[烟花] 打开K线失败: {e}", flush=True)

    def close(self):
        self.canvas.stop()
        if self._rec_stop is not None:
            self._rec_stop.set()
        for job in (self._rec_job, self._auto_job):
            if job:
                try:
                    self.win.after_cancel(job)
                except Exception:
                    pass


CACHE_POOL = {"codes": set()}


def show_firework_scan(root, app=None):
    win = tk.Toplevel(root)
    win.title("🎆 烟花撒网 — DEEPSEA")
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1500x950")
    obj = FireworkScan(win, root, app=app)
    win.protocol("WM_DELETE_WINDOW", lambda: (obj.close(), win.destroy()))
    return win


def open_fireworks_fullscreen(parent, preset_idx=1, on_close=None):
    """独立全屏烟花：只有烟花画面 + 悬浮控制条"""
    win = tk.Toplevel(parent)
    win.title("🎆 全屏烟花 — DEEPSEA")
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.geometry(
                f"{win.winfo_screenwidth()}x{win.winfo_screenheight() - 40}+0+0")
        except Exception:
            win.geometry("1500x950")
    win.configure(bg="#04070e")

    canvas = FireworkCanvas(win)
    canvas.pack(fill=tk.BOTH, expand=True)
    idx = preset_idx if 1 <= preset_idx <= len(PRESETS) else 1
    canvas.set_preset(idx)
    audio = canvas.audio
    if audio is not None:
        audio.play_music(idx)

    state = {"loop": False, "mix": False, "rand_music": True,
             "auto_music": False, "music_choice": None,
             "music_label": "随机轮换（每 20 秒）",
             "idx": idx, "loop_job": None, "music_job": None,
             "recording": False, "rec_stop": None, "rec_job": None,
             "rec_pending": None, "rec_t0": 0.0, "last_opts": None}

    bar = tk.Frame(win, bg="#0b1220", bd=1, relief=tk.SOLID)
    bar.place(relx=0.995, rely=0.012, anchor="ne")
    hud = tk.Label(bar, text=f"场景：{PRESETS[idx - 1]['name']}",
                   bg="#0b1220", fg="#ffd54f", font=("", 12, "bold"))
    hud.pack(side=tk.LEFT, padx=10, pady=6)

    def set_hud():
        canvas.set_preset(state["idx"])
        hud.config(text=("多场景同放 · 随机烟花" if state["mix"]
                         else f"场景：{PRESETS[state['idx'] - 1]['name']}"))

    def resume_music():
        """按当前模式恢复配乐：随机 / 跟随场景 / 指定内置曲 / 导入歌曲"""
        if audio is None:
            return
        if state["rand_music"]:
            state["music_label"] = "随机轮换（每 20 秒）"
            audio.play_music(random.randint(1, len(PRESETS)))
        elif state["auto_music"]:
            state["music_label"] = "跟随场景（自动切换）"
            audio.play_music(state["idx"])
        elif state["music_choice"]:
            kind, val = state["music_choice"]
            if kind == "preset":
                state["music_label"] = f"内置 {val} · {PRESETS[val - 1]['name']}"
                audio.play_music(val)
            else:
                state["music_label"] = f"我的歌曲 · {os.path.basename(val)}"
                audio.play_file(val)

    def cycle():
        if not state["loop"]:
            return
        # 录制中不切换场景，保证成片画面稳定
        if state["recording"]:
            state["loop_job"] = win.after(interval_ms(), cycle)
            return
        state["idx"] = state["idx"] % len(PRESETS) + 1
        set_hud()
        if audio is not None and state["auto_music"]:
            audio.play_music(state["idx"])
        state["loop_job"] = win.after(
            interval_ms(), cycle)

    def interval_ms():
        try:
            return int(ipt.get().split()[0]) * 1000
        except Exception:
            return 20000

    def toggle_loop():
        state["loop"] = not state["loop"]
        loop_btn.config(text="🔁 循环:开" if state["loop"] else "🔁 循环:关",
                        bg="#00695C" if state["loop"] else "#1b2735")
        if state["loop"]:
            cycle()
        elif state["loop_job"]:
            try:
                win.after_cancel(state["loop_job"])
            except Exception:
                pass
            state["loop_job"] = None

    def toggle_mix():
        state["mix"] = not state["mix"]
        canvas.mix_mode = state["mix"]
        mix_btn.config(text="🎆 同放:开" if state["mix"] else "🎆 同放:关",
                       bg="#E65100" if state["mix"] else "#1b2735")
        set_hud()

    def rotate_music():
        # 录制中不切换配乐
        if (state["rand_music"] and audio is not None
                and not canvas._off and not state["recording"]):
            audio.play_music(random.randint(1, len(PRESETS)))
        state["music_job"] = win.after(20000, rotate_music)

    def toggle_rand_music():
        state["rand_music"] = not state["rand_music"]
        if state["rand_music"]:
            state["auto_music"] = False
            state["music_choice"] = None
        else:
            if not state["auto_music"] and not state["music_choice"]:
                state["auto_music"] = True
        rand_btn.config(
            text="🎲 随机音乐:开" if state["rand_music"] else "🎲 随机音乐:关",
            bg="#4A148C" if state["rand_music"] else "#1b2735")
        resume_music()

    def music_dialog():
        """🎵 选曲：内置旋律 / 跟随场景 / 随机 / 导入本地歌曲"""
        from tkinter import filedialog
        dlg = tk.Toplevel(win)
        dlg.title("🎵 烟花配乐")
        dlg.configure(bg="#0f1620")
        dlg.geometry("560x300")
        try:
            dlg.transient(win)
            dlg.grab_set()
        except Exception:
            pass
        tk.Label(dlg, text="🎵 烟花配乐", bg="#0f1620", fg=_GOLD,
                 font=("", 15, "bold")).pack(anchor="w", padx=16,
                                             pady=(14, 4))
        tk.Label(dlg, text="选择内置旋律，或导入自己喜欢的歌曲（mp3/m4a/wav…）",
                 bg="#0f1620", fg=_DIM, font=("", 10)).pack(
            anchor="w", padx=16)

        files = _load_music_files()
        opts = [("auto", 0, "跟随场景（自动切换）"),
                ("random", 0, "随机轮换（每 20 秒）")]
        for i, p in enumerate(PRESETS):
            opts.append(("preset", i + 1,
                         f"内置 {i + 1} · {p['name']}"))
        for p in files:
            opts.append(("file", p, f"我的歌曲 · {os.path.basename(p)}"))
        labels = [t for _, _, t in opts]

        var = tk.StringVar(value=state["music_label"])
        cb = ttk.Combobox(dlg, textvariable=var, state="readonly",
                          values=labels, width=44)
        cb.pack(anchor="w", padx=16, pady=(10, 6))
        if var.get() not in labels:
            i = 1 if state["rand_music"] else 0
            cb.current(i)
            var.set(labels[i])

        def apply(i):
            if i < 0 or i >= len(opts):
                return
            kind, val, label = opts[i]
            state["music_label"] = label
            state["rand_music"] = (kind == "random")
            state["auto_music"] = (kind == "auto")
            state["music_choice"] = (None if kind in ("auto", "random")
                                     else (kind, val))
            rand_btn.config(
                text="🎲 随机音乐:开" if state["rand_music"]
                else "🎲 随机音乐:关",
                bg="#4A148C" if state["rand_music"] else "#1b2735")
            if audio is None:
                return
            if kind == "random":
                audio.play_music(random.randint(1, len(PRESETS)))
            elif kind == "auto":
                audio.play_music(state["idx"])
            elif kind == "preset":
                audio.play_music(val)
            else:
                audio.play_file(val)

        cb.bind("<<ComboboxSelected>>", lambda e: apply(cb.current()))

        btns = tk.Frame(dlg, bg="#0f1620")
        btns.pack(anchor="w", padx=12, pady=8)

        def import_songs():
            ps = filedialog.askopenfilenames(
                parent=dlg, title="导入喜欢的歌曲",
                filetypes=[("音频文件",
                            "*.mp3 *.m4a *.aac *.wav *.flac *.ogg"),
                           ("所有文件", "*.*")])
            if not ps:
                return
            cur = _load_music_files()
            new = list(cur)
            for p in ps:
                if p not in new:
                    new.append(p)
            if len(new) != len(cur):
                _save_music_files(new)
            dlg.destroy()
            win.after(80, music_dialog)

        def remove_song():
            i = cb.current()
            if i < 0 or i >= len(opts) or opts[i][0] != "file":
                return
            p = opts[i][1]
            _save_music_files([x for x in _load_music_files() if x != p])
            state["music_label"] = "跟随场景（自动切换）"
            apply(0)
            dlg.destroy()
            win.after(80, music_dialog)

        tk.Button(btns, text="🌐 50首热门曲库", bg="#6A1B9A", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=lambda: _open_popular_library(
                      dlg,
                      lambda: (dlg.destroy(),
                               win.after(80, music_dialog)))).pack(
            side=tk.LEFT, padx=4)
        tk.Button(btns, text="＋ 导入歌曲…", bg="#1f6feb", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=import_songs).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="🗑 移除导入", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=remove_song).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="关闭", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=dlg.destroy).pack(side=tk.LEFT, padx=4)

    def rec_click():
        if state["recording"]:
            ev = state["rec_stop"]
            if ev is not None:
                ev.set()
            try:
                rec_btn.config(text="⏳ 保存中…")
            except Exception:
                pass
            return
        opts = state["last_opts"]
        if opts is None:
            opts = _record_options_dialog(win)
            if not opts:
                return
        else:
            opts = _fresh_rec_path(opts)
        state["last_opts"] = opts
        state["rec_pending"] = opts
        state["recording"] = True
        rec_btn.config(text="⏳ 即将开始…", bg="#8E24AA")
        win.after(300, start_rec)

    def rec_settings():
        opts = _record_options_dialog(win)
        if opts:
            state["last_opts"] = opts

    def start_rec():
        opts = state["rec_pending"]
        if not opts:
            return
        state["rec_stop"] = threading.Event()
        state["rec_t0"] = time.time()
        try:
            rec_btn.config(text="⏹ 录制中 0s", bg="#D32F2F")
        except Exception:
            pass
        try:
            geo = (win.winfo_rootx(), win.winfo_rooty(),
                   win.winfo_width(), win.winfo_height(),
                   win.winfo_screenwidth(), win.winfo_screenheight())
        except Exception:
            geo = None
        if audio is not None:
            audio.start_record()

        def worker():
            from ui.video_record import record_window, mux_audio
            ok, msg, frames = record_window(
                win, opts["path"], fps=opts["fps"],
                target_h=opts["target_h"], crf=opts["crf"],
                duration=opts["dur"], stop_event=state["rec_stop"],
                geo=geo)
            ev = audio.stop_record() if audio is not None else []
            mi = getattr(audio, "_music_idx", 0) if audio is not None else 0
            mf = getattr(audio, "_music_file", None) if audio is not None else None
            if ok and (ev or mi or mf):
                wav = opts["path"] + ".wav"
                dv = max(1.0, frames / max(1, opts["fps"]))
                if audio.export_wav(ev, dv, wav, music_idx=mi or None,
                                    music_file=mf):
                    mux_audio(opts["path"], wav)
                try:
                    os.remove(wav)
                except Exception:
                    pass
            try:
                win.after(0, lambda: rec_done(ok, msg, frames,
                                              opts["path"]))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()
        rec_tick()

    def rec_tick():
        if not state["recording"]:
            return
        el = int(time.time() - state["rec_t0"])
        try:
            rec_btn.config(text=f"⏹ 录制中 {el}s")
        except Exception:
            return
        state["rec_job"] = win.after(500, rec_tick)

    def rec_done(ok, msg, frames, path):
        state["recording"] = False
        state["rec_stop"] = None
        state["rec_pending"] = None
        try:
            if not win.winfo_exists():
                return
            rec_btn.config(text="🎬 录制", bg="#C62828")
        except Exception:
            return
        from tkinter import messagebox
        if ok:
            try:
                sz = os.path.getsize(path) / 1e6
            except Exception:
                sz = 0
            messagebox.showinfo(
                "录制完成",
                f"已保存：\n{path}\n\n{frames} 帧 · {sz:.1f} MB",
                parent=win)
            try:
                import subprocess
                subprocess.run(["open", "-R", path], check=False)
            except Exception:
                pass
        else:
            messagebox.showwarning("录制失败", msg or "未知错误", parent=win)

    def close():
        for job in (state["loop_job"], state["music_job"],
                    state["rec_job"]):
            if job:
                try:
                    win.after_cancel(job)
                except Exception:
                    pass
        if state["recording"] and state["rec_stop"] is not None:
            try:
                state["rec_stop"].set()
            except Exception:
                pass
        try:
            canvas.stop()
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass
        if on_close is not None:
            try:
                on_close()
            except Exception:
                pass

    def mk(text, cmd, bg="#1b2735"):
        b = tk.Button(bar, text=text, command=cmd, bg=bg, fg="white",
                      relief=tk.FLAT, font=("", 11, "bold"),
                      activebackground="#263238",
                      activeforeground="#ffd54f", padx=6)
        b.pack(side=tk.LEFT, padx=3, pady=4)
        return b

    ipt = ttk.Combobox(bar, values=["10 秒", "20 秒", "30 秒", "60 秒"],
                       width=6, state="readonly")
    ipt.set("20 秒")
    ipt.pack(side=tk.LEFT, padx=4)
    city_cb = ttk.Combobox(bar, values=CITIES, width=6, state="readonly")
    city_cb.set(canvas.city)
    city_cb.bind("<<ComboboxSelected>>",
                 lambda e: canvas.set_city(city_cb.get()))
    city_cb.pack(side=tk.LEFT, padx=4)
    loop_btn = mk("🔁 循环:关", toggle_loop)
    mix_btn = mk("🎆 同放:关", toggle_mix)
    rand_btn = mk("🎲 随机音乐:开", toggle_rand_music, "#4A148C")
    mk("🎵 选曲", music_dialog, "#4A148C")
    rec_btn = mk("🎬 录制", rec_click, "#C62828")
    mk("⚙", rec_settings, "#37474F")
    mk("↩ 返回", close, "#37474F")

    # 控制条默认展开（点击右上角「☰」收起/展开）
    hint = tk.Button(win, text="☰", bg="#0b1220", fg="#90A4AE",
                     font=("", 14, "bold"), relief=tk.FLAT, bd=0,
                     padx=8, pady=0, cursor="hand2",
                     activebackground="#1f6feb", activeforeground="white")
    hint.place(relx=0.995, rely=0.008, anchor="ne")

    def show_bar():
        try:
            bar.place(relx=0.995, rely=0.055, anchor="ne")
        except Exception:
            pass

    def hide_bar():
        try:
            bar.place_forget()
        except Exception:
            pass

    def toggle_bar():
        try:
            if bar.winfo_ismapped():
                hide_bar()
            else:
                show_bar()
        except Exception:
            pass

    hint.config(command=toggle_bar)
    tk.Button(bar, text="✕ 收起", bg="#37474F", fg="white",
              font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
              command=hide_bar).pack(side=tk.RIGHT, padx=(2, 6))
    show_bar()
    win.bind("<Escape>", lambda e: close())
    win.protocol("WM_DELETE_WINDOW", close)
    state["music_job"] = win.after(20000, rotate_music)
    return win