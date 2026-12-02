"""🀄 资源主线板块库（Martin 弹窗左侧 Tab）

把历史/当前市场的主线整理成可切换的板块库：
  华为昇腾产业链 / 商业航天 / 芯片半导体 / CPO光模块
每只股票带：所属环节、产业链关系、概念标签、实时涨幅/净额/换手/成交额。

双击股票：
  1) 打开 Martin 右侧 K 线；
  2) 弹出「概念详情」窗（概念标签 + 主线逻辑 + 相关新闻 + AI 解读）。

数据来源：
  · 个股资金（净额/换手/成交额）：同花顺即时资金流（复用 mainline_alert）
  · 实时涨跌兜底：新浪批量行情（复用 tab_jianlou）
  · 概念板块联动：同花顺概念资金流（复用 mainline_alert）
所有网络请求均在后台线程执行，Tk 更新通过队列回主线程。
"""

from __future__ import annotations

import datetime
import queue
import threading
import traceback
import webbrowser

BG = "#1a1a3e"
PANEL = "#161a2e"
FG = "#E0E0E0"
DIM = "#90A4AE"
GOLD = "#FFD54F"
BLUE = "#64B5F6"
UP = "#EF5350"
DN = "#66BB6A"

# ═══════════════════════════════════════════════════════════════
# 主线板块库（静态资源，可持续扩充）
# 字段：name/short/concepts/flow_match/desc/segments
#   segments[].stocks = [(6位代码, 名称, 产业链关系)]，代码为空表示未上市
# ═══════════════════════════════════════════════════════════════
THEME_LIBRARY = [
    {
        "key": "huawei_ascend",
        "name": "🀄 华为昇腾产业链",
        "short": "华为昇腾",
        "concepts": ["华为昇腾", "华为概念", "国产算力", "AI算力"],
        "flow_match": ["华为"],
        "desc": "美国限制高端 AI 芯片出口，倒逼国产算力全闭环："
                "昇腾芯片 → 昇腾服务器 → 算力调度 → 384Token工厂 → 光通信 → 连接器。",
        "segments": [
            {
                "name": "昇腾芯片",
                "concepts": ["昇腾芯片", "先进封装", "PCB", "覆铜板", "载板"],
                "stocks": [
                    ("", "盛合晶微", "昇腾封测专供（未上市）"),
                    ("600584", "长电科技", "华为主要客户"),
                    ("002916", "深南电路", "PCB供应商"),
                    ("600601", "方正科技", "PCB供应商"),
                    ("688519", "南亚新材", "华为CCL"),
                    ("603186", "华正新材", "高频覆铜板"),
                    ("002436", "兴森科技", "多层载板"),
                ],
            },
            {
                "name": "昇腾服务器",
                "concepts": ["昇腾服务器", "液冷", "服务器电源", "国产算力"],
                "stocks": [
                    ("600410", "华胜天成", "昇腾服务器"),
                    ("002272", "川润股份", "液冷"),
                    ("301018", "申菱环境", "液冷"),
                    ("002843", "泰嘉股份", "服务器电源"),
                    ("301236", "软通动力", "昇腾服务器"),
                    ("002261", "拓维信息", "昇腾服务器"),
                    ("301316", "慧博云通", "华为服务器"),
                    ("600839", "四川长虹", "昇腾服务器"),
                ],
            },
            {
                "name": "昇腾算力调度",
                "concepts": ["算力调度", "算力网络", "IDC"],
                "stocks": [
                    ("301391", "卡莱特", "昇腾APN钻石伙伴+算力调度"),
                    ("000628", "高新发展", "算力调度"),
                    ("300608", "思特奇", "昇腾算力"),
                    ("003007", "直真科技", "算力调度"),
                    ("603496", "恒为科技", "昇腾算力"),
                    ("300846", "首都在线", "算力调度"),
                    ("688229", "博睿数据", "昇腾算力调度"),
                ],
            },
            {
                "name": "昇腾384Token工厂",
                "concepts": ["Token工厂", "算力运营", "电信"],
                "stocks": [
                    ("300657", "弘信电子", "384 Token工厂"),
                    ("600850", "电科数字", "384代理"),
                    ("603636", "南威软件", "Token工厂"),
                    ("601728", "中国电信", "Token套餐"),
                    ("300166", "东方国信", "电信Token"),
                    ("002929", "润建股份", "Token工厂率先落地"),
                ],
            },
            {
                "name": "光通信",
                "concepts": ["光通信", "光模块", "交换机", "光纤"],
                "stocks": [
                    ("000988", "华工科技", "主供华为"),
                    ("002281", "光迅科技", "主供华为"),
                    ("601869", "长飞光纤", "光纤核心"),
                    ("301191", "菲菱科思", "交换机代工"),
                    ("603118", "共进股份", "交换机代工"),
                    ("688025", "杰普特", "光纤激光器"),
                ],
            },
            {
                "name": "连接器",
                "concepts": ["连接器", "高速铜连接", "哈勃投资"],
                "stocks": [
                    ("688629", "华丰科技", "主供+哈勃"),
                    ("002025", "航天电器", "三供"),
                    ("002897", "意华股份", "已供货"),
                    ("688800", "瑞可达", "已供货"),
                    ("002055", "得润电子", "主管连接器"),
                ],
            },
        ],
    },
    {
        "key": "commercial_space",
        "name": "🚀 商业航天",
        "short": "商业航天",
        "concepts": ["商业航天", "卫星互联网", "低空经济"],
        "flow_match": ["商业航天", "卫星"],
        "desc": "低轨卫星组网 + 可回收火箭降本，卫星制造、发射配套、卫星通信进入放量期。",
        "segments": [
            {
                "name": "卫星制造与应用",
                "concepts": ["卫星制造", "卫星运营", "卫星通信"],
                "stocks": [
                    ("600118", "中国卫星", "卫星制造龙头"),
                    ("601698", "中国卫通", "卫星运营"),
                    ("300342", "天银机电", "星敏感器"),
                    ("300045", "华力创通", "卫星通信芯片"),
                ],
            },
            {
                "name": "火箭与配套",
                "concepts": ["火箭配套", "高温合金", "3D打印"],
                "stocks": [
                    ("603131", "上海沪工", "火箭结构件"),
                    ("688333", "铂力特", "金属3D打印"),
                    ("688239", "航宇科技", "火箭锻件"),
                    ("300034", "钢研高纳", "高温合金"),
                    ("688102", "斯瑞新材", "铜合金材料"),
                    ("301005", "超捷股份", "紧固件"),
                    ("600879", "航天电子", "航天电子配套"),
                    ("002025", "航天电器", "连接器/继电器"),
                ],
            },
        ],
    },
    {
        "key": "semiconductor",
        "name": "🔬 芯片半导体",
        "short": "芯片半导体",
        "concepts": ["芯片半导体", "国产替代", "先进封装"],
        "flow_match": ["芯片", "半导体"],
        "desc": "国产替代 + AI 算力需求双轮驱动，设备/材料 → 制造/封测 → 设计全链条受益。",
        "segments": [
            {
                "name": "设备/材料",
                "concepts": ["半导体设备", "半导体材料", "国产替代"],
                "stocks": [
                    ("002371", "北方华创", "半导体设备平台"),
                    ("688012", "中微公司", "刻蚀设备"),
                    ("688126", "沪硅产业", "大硅片"),
                ],
            },
            {
                "name": "制造/封测",
                "concepts": ["晶圆代工", "封装测试", "先进封装"],
                "stocks": [
                    ("688981", "中芯国际", "晶圆代工龙头"),
                    ("600584", "长电科技", "封测龙头"),
                    ("002156", "通富微电", "封测"),
                ],
            },
            {
                "name": "芯片设计",
                "concepts": ["AI芯片", "存储芯片", "模拟芯片"],
                "stocks": [
                    ("603501", "韦尔股份", "CIS芯片"),
                    ("603986", "兆易创新", "存储/MCU"),
                    ("688041", "海光信息", "CPU/DCU"),
                    ("688256", "寒武纪", "AI芯片"),
                    ("688008", "澜起科技", "内存接口"),
                    ("002049", "紫光国微", "特种芯片"),
                    ("600460", "士兰微", "功率半导体"),
                ],
            },
        ],
    },
    {
        "key": "cpo",
        "name": "🔗 CPO/光模块",
        "short": "CPO",
        "concepts": ["CPO", "光模块", "AI算力"],
        "flow_match": ["CPO", "光模块", "光通信"],
        "desc": "AI 算力集群对 800G/1.6T 光互联需求爆发，光模块、光芯片、光器件量价齐升。",
        "segments": [
            {
                "name": "光模块",
                "concepts": ["光模块", "800G", "1.6T"],
                "stocks": [
                    ("300308", "中际旭创", "光模块龙头"),
                    ("300502", "新易盛", "800G光模块"),
                    ("002281", "光迅科技", "光器件/光模块"),
                    ("300394", "天孚通信", "光引擎/器件"),
                    ("000988", "华工科技", "光模块"),
                    ("603083", "剑桥科技", "光模块"),
                    ("300548", "博创科技", "光模块"),
                ],
            },
            {
                "name": "光芯片/器件",
                "concepts": ["光芯片", "光学元件", "光连接"],
                "stocks": [
                    ("688048", "长光华芯", "光芯片"),
                    ("300570", "太辰光", "光连接"),
                    ("688195", "腾景科技", "光学元件"),
                ],
            },
        ],
    },
]


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════
def _sina_code(code: str) -> str:
    code = str(code or "").strip()
    if not code:
        return ""
    if code.lower().startswith(("sh", "sz", "bj")):
        return code.lower()
    if code.startswith(("60", "68", "90")):
        return "sh" + code
    if code.startswith(("00", "30", "20")):
        return "sz" + code
    return "bj" + code


def _call_timeout(fn, timeout=10, default=None):
    """网络函数限时执行，避免后台线程长期卡住。"""
    q: queue.Queue = queue.Queue(maxsize=1)

    def _run():
        try:
            q.put(fn())
        except Exception:
            q.put(default)

    threading.Thread(target=_run, daemon=True).start()
    try:
        return q.get(timeout=timeout)
    except queue.Empty:
        return default


def _net_yi(v):
    """净额文本 → 亿元(float)；无法解析返回 None"""
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if s in ("", "—", "--", "None", "nan", "NaN"):
        return None
    mult = 1.0
    if "万" in s:
        mult, s = 0.0001, s.replace("万", "")
    if "亿" in s:
        s = s.replace("亿", "")
    try:
        return float(s) * mult
    except Exception:
        return None


def _fmt_amt(v) -> str:
    """成交额 → 亿/万展示；字符串原样返回"""
    if v is None:
        return "—"
    s = str(v).strip()
    if not s or s in ("—", "--", "nan", "None"):
        return "—"
    if any(u in s for u in ("亿", "万")):
        return s
    try:
        f = float(s)
        if f >= 1e8:
            return f"{f / 1e8:.1f}亿"
        if f >= 1e4:
            return f"{f / 1e4:.0f}万"
        return f"{f:.0f}"
    except Exception:
        return s


def _iter_stocks(theme):
    for seg in theme.get("segments", []):
        for code, name, rel in seg.get("stocks", []):
            yield {
                "code": str(code or ""),
                "name": str(name or ""),
                "rel": str(rel or ""),
                "segment": seg.get("name", ""),
                "seg_concepts": list(seg.get("concepts") or []),
            }


def _find_stock(theme, code, name):
    for s in _iter_stocks(theme):
        if (code and s["code"] == code) or (name and s["name"] == name):
            return s
    return {"code": code, "name": name, "rel": "", "segment": "", "seg_concepts": []}


def _theme_names():
    return [t["name"] for t in THEME_LIBRARY]


# ── 资金流/个股资金缓存（切换板块时不重复打接口）──
_CACHE_LOCK = threading.Lock()
_FLOW_CACHE = {"ts": 0.0, "rows": []}
_SPOT_CACHE = {"ts": 0.0, "idx": {}}


def _cached_flows():
    import time
    with _CACHE_LOCK:
        if time.time() - _FLOW_CACHE["ts"] < 60 and _FLOW_CACHE["rows"]:
            return _FLOW_CACHE["rows"]
    rows = []
    try:
        from ui.mainline_alert import fetch_sector_flows
        rows = _call_timeout(fetch_sector_flows, timeout=10, default=[]) or []
    except Exception as e:
        print(f"[🀄主线库] 概念资金流不可用: {str(e)[:100]}", flush=True)
    if rows:
        with _CACHE_LOCK:
            _FLOW_CACHE.update(ts=time.time(), rows=rows)
    return rows


def _cached_spot():
    import time
    with _CACHE_LOCK:
        if time.time() - _SPOT_CACHE["ts"] < 60 and _SPOT_CACHE["idx"]:
            return _SPOT_CACHE["idx"]
    idx = {}
    try:
        from ui.mainline_alert import fetch_individual_spot, _spot_index
        spot = _call_timeout(fetch_individual_spot, timeout=10)
        idx = _spot_index(spot) if spot is not None else {}
    except Exception as e:
        print(f"[🀄主线库] 个股资金流不可用: {str(e)[:100]}", flush=True)
    if idx:
        with _CACHE_LOCK:
            _SPOT_CACHE.update(ts=time.time(), idx=idx)
    return idx


def _theme_by_name(name):
    for t in THEME_LIBRARY:
        if t["name"] == name:
            return t
    return THEME_LIBRARY[0]


# ═══════════════════════════════════════════════════════════════
# 主线板块库 Tab
# ═══════════════════════════════════════════════════════════════
def build_theme_library_tab(nb, app=None, open_kline=None):
    """在 Martin 左侧 Notebook 中创建「🀄 主线库」Tab。

    nb: ttk.Notebook
    app: 主程序（提供 managed_stocks / call_ai_model 等，可为 None）
    open_kline: 可选回调 (code6, name) -> None，用于在右侧打开 K 线
    """
    import tkinter as tk
    from tkinter import ttk, messagebox

    tab = tk.Frame(nb, bg=BG)
    nb.add(tab, text=" 🀄 主线库 ")

    # 线程 → 主线程队列
    ui_q: queue.Queue = queue.Queue()

    def post(fn):
        ui_q.put(fn)

    def _pump():
        if not tab.winfo_exists():
            return
        try:
            while True:
                fn = ui_q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            tab.after(120, _pump)
        except Exception:
            pass

    tab.after(120, _pump)

    state = {"theme": THEME_LIBRARY[0], "rows": []}

    # ── 顶栏：板块选择 + 操作 ──
    top = tk.Frame(tab, bg=BG)
    top.pack(fill=tk.X, padx=4, pady=(6, 2))

    tk.Label(top, text="🀄 主线板块库", font=("", 10, "bold"),
             bg=BG, fg=GOLD).pack(side=tk.LEFT, padx=(2, 6))

    theme_var = tk.StringVar(value=THEME_LIBRARY[0]["name"])
    combo = ttk.Combobox(top, textvariable=theme_var, values=_theme_names(),
                         state="readonly", width=15, font=("", 9))
    combo.pack(side=tk.LEFT)

    def _on_theme_change(_e=None):
        theme = _theme_by_name(theme_var.get())
        state["theme"] = theme
        _render_placeholders(theme)
        status_var.set(f"⏳ {theme['short']} 加载实时资金...")
        threading.Thread(target=_worker, args=(theme,), daemon=True).start()

    refresh_btn = tk.Button(top, text="🔄", font=("", 9, "bold"),
                            bg="#37474F", fg="white", relief=tk.FLAT, padx=6,
                            command=lambda: _on_theme_change())
    refresh_btn.pack(side=tk.LEFT, padx=4)

    add_btn = tk.Button(top, text="⭐加入自选", font=("", 9, "bold"),
                        bg="#6A1B9A", fg="white", relief=tk.FLAT, padx=6,
                        command=lambda: _add_to_watchlist())
    add_btn.pack(side=tk.LEFT, padx=2)

    combo.bind("<<ComboboxSelected>>", _on_theme_change)

    # ── 板块汇总（涨幅/净额/领涨 + 概念联动）──
    summary_var = tk.StringVar(value="")
    summary_lbl = tk.Label(tab, textvariable=summary_var, font=("", 9),
                           bg=PANEL, fg="#FFCC80", justify=tk.LEFT,
                           anchor="w", wraplength=520, padx=6, pady=4)
    summary_lbl.pack(fill=tk.X, padx=4, pady=(2, 2))

    # ── 股票表 ──
    tree_frame = tk.Frame(tab, bg=BG)
    tree_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=(2, 2))

    cols = ("seg", "code", "name", "pct", "net", "turn", "amt", "rel")
    heads = ("环节", "代码", "名称", "涨幅%", "净额", "换手%", "成交额", "关系")
    widths = (66, 52, 66, 52, 62, 46, 60, 88)
    tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=22)
    for c, t, w in zip(cols, heads, widths):
        tree.heading(c, text=t)
        tree.column(c, width=w, minwidth=40, anchor=tk.CENTER, stretch=False)
    vsb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    tree_frame.grid_rowconfigure(0, weight=1)
    tree_frame.grid_columnconfigure(0, weight=1)
    tree.tag_configure("up", foreground=UP)
    tree.tag_configure("dn", foreground=DN)

    # ── 底部提示 / 状态 ──
    foot = tk.Frame(tab, bg=BG)
    foot.pack(fill=tk.X, padx=4, pady=(0, 4))
    hint = tk.Label(foot, text="💡 双击股票 → 右侧K线 + 概念详情", font=("", 8),
                    bg=BG, fg=DIM, anchor="w")
    hint.pack(side=tk.LEFT)
    status_var = tk.StringVar(value="")
    tk.Label(foot, textvariable=status_var, font=("", 8),
             bg=BG, fg=DIM).pack(side=tk.RIGHT)

    # ── 渲染 ──
    def _render_placeholders(theme):
        rows = []
        for s in _iter_stocks(theme):
            rows.append({**s, "pct": None, "net_str": "—", "net_yi": None,
                         "turn_str": "—", "amt_str": "—"})
        _fill_tree(rows)
        summary_var.set(f"📊 {theme['short']} · {theme['desc']}\n⏳ 实时资金加载中...")

    def _fill_tree(rows):
        tree.delete(*tree.get_children())
        state["rows"] = rows
        for r in rows:
            pct = r.get("pct")
            tag = "up" if (pct or 0) > 0 else ("dn" if (pct or 0) < 0 else "")
            tree.insert("", "end", values=(
                r.get("segment", ""),
                r.get("code") or "—",
                r.get("name", ""),
                f"{pct:+.2f}" if pct is not None else "—",
                r.get("net_str", "—"),
                r.get("turn_str", "—"),
                r.get("amt_str", "—"),
                r.get("rel", ""),
            ), tags=(tag,) if tag else ())

    def _summary_text(theme, rows, flows):
        valid = [r for r in rows if r.get("pct") is not None]
        if valid:
            avg = sum(r["pct"] for r in valid) / len(valid)
            leader = max(valid, key=lambda r: r["pct"])
            nets = [r["net_yi"] for r in valid if r.get("net_yi") is not None]
            net_txt = f" · 合计净额 {sum(nets):+.1f}亿" if nets else ""
            head = (f"📊 {theme['short']} {avg:+.2f}%{net_txt} · {len(valid)}只"
                    f" · 领涨 {leader['name']} {leader['pct']:+.2f}%")
        else:
            head = f"📊 {theme['short']} · 实时数据暂不可用"

        kws = theme.get("flow_match") or [theme["short"]]
        linked = []
        for f in flows or []:
            nm = str(f.get("name", ""))
            if any(k and k in nm for k in kws):
                linked.append(f"{nm} {f.get('pct', 0):+.2f}% "
                              f"净额{f.get('net', 0):+.1f}亿 "
                              f"领涨{f.get('leader', '—')}")
                if len(linked) >= 2:
                    break
        text = head + "\n🧩 " + " · ".join(theme.get("concepts", [])[:4])
        if linked:
            text += "\n🔗 概念联动: " + " | ".join(linked)
        return text

    # ── 后台拉数据 ──
    def _worker(theme):
        spot_idx, quotes = _cached_spot(), {}
        flows = _cached_flows()
        try:
            from ui.tab_jianlou import _fetch_hq_batch
            codes = [_sina_code(s["code"]) for s in _iter_stocks(theme) if s["code"]]
            quotes = _call_timeout(lambda: _fetch_hq_batch(codes),
                                   timeout=8, default={}) or {}
        except Exception as e:
            print(f"[🀄主线库] 新浪行情不可用: {str(e)[:100]}", flush=True)

        rows = []
        for s in _iter_stocks(theme):
            d = spot_idx.get(s["name"]) or {}
            qd = quotes.get(_sina_code(s["code"]), {}) if s["code"] else {}
            pct = d.get("pct")
            if pct is None:
                pct = qd.get("chg")
            net_yi = _net_yi(d.get("net"))
            net_str = f"{net_yi:+.2f}亿" if net_yi is not None else (
                str(d.get("net")) if d.get("net") not in (None, "") else "—")
            rows.append({
                **s,
                "pct": float(pct) if pct is not None else None,
                "net_str": net_str,
                "net_yi": net_yi,
                "turn_str": f"{float(d.get('turnover')):.1f}" if d.get("turnover") not in (None, "") else "—",
                "amt_str": _fmt_amt(d.get("amount") or qd.get("amount")),
            })

        def _apply():
            if state["theme"].get("key") != theme.get("key"):
                return  # 用户已切换板块
            _fill_tree(rows)
            summary_var.set(_summary_text(theme, rows, flows))
            status_var.set(f"🕐 {datetime.datetime.now():%H:%M:%S}")

        post(_apply)

    # ── 加入自选（写入主程序 managed_stocks 并落盘）──
    def _add_to_watchlist():
        theme = state["theme"]
        stocks = [s for s in _iter_stocks(theme) if s["code"]]
        if not stocks:
            return
        try:
            if app is None:
                raise RuntimeError("未连接主程序")
            if not hasattr(app, "managed_stocks") or app.managed_stocks is None:
                app.managed_stocks = []
            if not app.managed_stocks and hasattr(app, "_load_managed_stocks_from_file"):
                app._load_managed_stocks_from_file()
            now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            added = skipped = 0
            for s in stocks:
                exists = any(
                    (e.get("code") and e.get("code") == s["code"])
                    or (e.get("name") and e.get("name") == s["name"])
                    for e in app.managed_stocks if isinstance(e, dict)
                )
                if exists:
                    skipped += 1
                    continue
                app.managed_stocks.append({
                    "name": s["name"],
                    "code": s["code"],
                    "source": f"主线库·{theme['short']}",
                    "added_at": now,
                    "remark": s["rel"],
                })
                added += 1
            if len(app.managed_stocks) > 100:
                app.managed_stocks = app.managed_stocks[-100:]
            if hasattr(app, "_save_managed_stocks_to_file"):
                app._save_managed_stocks_to_file()
            messagebox.showinfo(
                "⭐ 加入自选",
                f"{theme['short']}：新增 {added} 只，已存在 {skipped} 只。\n"
                f"可在主界面「自选股管理」查看（上限100只）。",
                parent=tab)
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("加入自选失败", str(e), parent=tab)

    # ── 双击：K线 + 概念详情 ──
    def _on_double(_e=None):
        sel = tree.selection()
        if not sel:
            return
        vals = tree.item(sel[0], "values")
        code, name = str(vals[1]), str(vals[2])
        if not code.isdigit():
            messagebox.showinfo("提示", f"{name} 尚未上市，暂无 K 线。", parent=tab)
            return
        if open_kline:
            try:
                open_kline(code, name)
            except Exception:
                traceback.print_exc()
        info = _find_stock(state["theme"], code, name)
        try:
            show_stock_concept_window(tab, app, state["theme"], info,
                                      open_kline=open_kline)
        except Exception:
            traceback.print_exc()

    tree.bind("<Double-Button-1>", _on_double)

    # 首次渲染 + 异步加载
    _render_placeholders(state["theme"])
    status_var.set("⏳ 加载中...")
    threading.Thread(target=_worker, args=(state["theme"],), daemon=True).start()

    return {"frame": tab, "select_theme": _on_theme_change,
            "reload": _worker, "on_stock_double": _on_double}


# ═══════════════════════════════════════════════════════════════
# 概念详情弹窗（双击股票后弹出）
# ═══════════════════════════════════════════════════════════════
def show_stock_concept_window(parent, app, theme, stock, open_kline=None):
    import tkinter as tk
    from tkinter import ttk, scrolledtext, messagebox

    code = str(stock.get("code") or "")
    name = str(stock.get("name") or "")
    rel = str(stock.get("rel") or "")
    segment = str(stock.get("segment") or "")
    concepts = list(theme.get("concepts", [])[:4]) + list(stock.get("seg_concepts", [])[:3])

    win = tk.Toplevel(parent)
    win.title(f"🧩 概念详情 · {name}({code or '未上市'})")
    win.geometry("900x700")
    win.configure(bg="#0f1115")
    try:
        win.transient(parent.winfo_toplevel())
    except Exception:
        pass

    # Banner
    banner = tk.Frame(win, bg="#1B5E20", height=58)
    banner.pack(fill=tk.X)
    banner.pack_propagate(False)
    tk.Label(banner, text=f"🧩 {name} ({code or '未上市'})",
             font=("", 15, "bold"), bg="#1B5E20", fg="#E8F5E9").pack(
        side=tk.LEFT, padx=14, pady=6)
    tk.Label(banner, text=f"{theme['name']} · {segment or '—'} · {rel or '—'}",
             font=("", 11, "bold"), bg="#1B5E20", fg="#C8E6C9").pack(
        side=tk.LEFT, padx=6)
    tk.Label(banner, text=f"🕐 {datetime.datetime.now():%H:%M:%S}",
             font=("", 9), bg="#1B5E20", fg="#A5D6A7").pack(side=tk.RIGHT, padx=12)

    # 概念标签
    chip_row = tk.Frame(win, bg="#0f1115")
    chip_row.pack(fill=tk.X, padx=10, pady=(6, 2))
    tk.Label(chip_row, text="🏷 概念:", font=("", 10, "bold"),
             bg="#0f1115", fg=GOLD).pack(side=tk.LEFT)
    for i, c in enumerate(dict.fromkeys([c for c in concepts if c])):
        tk.Label(chip_row, text=c, font=("", 9, "bold"),
                 bg="#263238" if i % 2 == 0 else "#37474F", fg="#B3E5FC",
                 padx=7, pady=2).pack(side=tk.LEFT, padx=3)

    # 概念逻辑（即时显示）
    logic = tk.Text(win, height=7, wrap="word", bg="#101820", fg=FG,
                    font=("", 10), relief="flat", padx=10, pady=6)
    logic.pack(fill=tk.X, padx=10, pady=(4, 2))
    logic_text = (
        f"【所属主线】{theme['name']}\n"
        f"【产业链环节】{segment or '—'}\n"
        f"【个股关系】{rel or '—'}\n"
        f"【概念标签】{' · '.join(dict.fromkeys([c for c in concepts if c]))}\n"
        f"【主线逻辑】{theme.get('desc', '')}\n"
        f"【观察要点】关注主线资金净流入与龙头强度；若板块整体走弱、"
        f"个股跌破关键均线，说明概念退潮，需降低预期。"
    )
    logic.insert("1.0", logic_text)
    logic.config(state=tk.DISABLED)

    # 新闻 + AI
    pw = ttk.PanedWindow(win, orient=tk.VERTICAL)
    pw.pack(fill=tk.BOTH, expand=True, padx=10, pady=(2, 4))

    news_frame = tk.Frame(pw, bg=PANEL)
    pw.add(news_frame, weight=1)
    tk.Label(news_frame, text="📰 相关新闻（双击标题打开）", font=("", 11, "bold"),
             bg=PANEL, fg=BLUE).pack(anchor="w", padx=8, pady=(4, 2))
    news_tree = ttk.Treeview(news_frame, columns=("time", "title", "src"),
                             show="headings", height=8)
    for c, t, w, a in (("time", "时间", 100, "center"), ("title", "标题", 600, "w"),
                       ("src", "来源", 80, "center")):
        news_tree.heading(c, text=t)
        news_tree.column(c, width=w, anchor=a)
    news_tree.tag_configure("hi", foreground=GOLD, font=("", 10, "bold"))
    news_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 4))

    ai_frame = tk.Frame(pw, bg=PANEL)
    pw.add(ai_frame, weight=1)
    head = tk.Frame(ai_frame, bg=PANEL)
    head.pack(fill=tk.X, padx=8, pady=(4, 0))
    tk.Label(head, text="🧠 AI 概念解读", font=("", 11, "bold"),
             bg=PANEL, fg="#CE93D8").pack(side=tk.LEFT)
    ai_txt = scrolledtext.ScrolledText(ai_frame, wrap="word", bg="#101820",
                                       fg=FG, font=("", 10), relief="flat",
                                       padx=8, pady=6)
    ai_txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 4))
    ai_txt.insert("end", "⏳ 正在抓取新闻并调用 AI...\n", "dim")
    ai_txt.tag_configure("dim", foreground=DIM, font=("", 9))
    ai_txt.config(state=tk.DISABLED)

    # 底部
    foot = tk.Frame(win, bg="#0f1115")
    foot.pack(fill=tk.X, padx=10, pady=(0, 6))
    status_var = tk.StringVar(value="🔎 抓取相关新闻...")
    tk.Label(foot, textvariable=status_var, font=("", 9),
             bg="#0f1115", fg=DIM).pack(side=tk.LEFT)

    state = {"news": []}
    ui_q: queue.Queue = queue.Queue()

    def post(fn):
        ui_q.put(fn)

    def _pump():
        if not win.winfo_exists():
            return
        try:
            while True:
                fn = ui_q.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            win.after(120, _pump)
        except Exception:
            pass

    win.after(120, _pump)

    def _fill_news(rows):
        news_tree.delete(*news_tree.get_children())
        for r in rows:
            tag = () if r.get("_is_fallback") else ("hi",)
            news_tree.insert("", "end", values=(
                str(r.get("time", ""))[-16:],
                str(r.get("title", ""))[:90],
                str(r.get("source", ""))), tags=tag)

    def _open_news(_e=None):
        sel = news_tree.selection()
        if not sel:
            return
        idx = news_tree.index(sel[0])
        if 0 <= idx < len(state["news"]):
            link = state["news"][idx].get("link", "")
            if link:
                webbrowser.open(link)

    news_tree.bind("<Double-Button-1>", _open_news)

    def _set_ai(text):
        ai_txt.config(state=tk.NORMAL)
        ai_txt.delete("1.0", "end")
        ai_txt.insert("end", text or "（AI 无返回）")
        ai_txt.config(state=tk.DISABLED)

    def _ai_prompt():
        tags = "、".join(dict.fromkeys([c for c in concepts if c]))
        return (
            f"你是严谨的A股产业链研究员。请解读 {name}({code or '未上市'}) "
            f"在「{theme['short']}」主线中的定位。\n"
            f"所属环节：{segment}\n公司关系：{rel}\n概念标签：{tags}\n"
            f"主线逻辑：{theme.get('desc', '')}\n\n"
            f"请用纯文本输出300字以内：\n"
            f"1) 它在产业链中的位置与稀缺性；\n"
            f"2) 与主线龙头/其他环节的联动关系；\n"
            f"3) 近期应跟踪的催化与风险。\n"
            f"不要编造财务数据，数据不足就说明“数据不足”。"
        )

    def _worker():
        try:
            post(lambda: status_var.set("🔎 抓取多源新闻..."))
            try:
                from ui.mainline_alert import collect_news
                kws = [name, theme["short"]] + [c for c in stock.get("seg_concepts", [])[:1] if c]
                news = _call_timeout(lambda: collect_news(kws, limit=20),
                                     timeout=15, default=[]) or []
            except Exception:
                news = []
            state["news"] = news
            post(lambda: _fill_news(news))
            post(lambda: status_var.set(
                f"📰 新闻 {len(news)} 条 · 正在调用 AI 概念解读..."))

            ai = ""
            if app is not None and hasattr(app, "call_ai_model"):
                try:
                    ai = app.call_ai_model(
                        _ai_prompt(),
                        system_prompt="你是严谨的A股产业链研究员，只基于给定信息分析，不编造数据。",
                        max_tokens=700,
                    )
                except Exception as e:
                    ai = f"❌ AI 调用失败: {e}"
            else:
                ai = "（未连接主程序，无法调用 AI）"
            ai = (ai or "").strip() or "（AI 无返回）"
            post(lambda: _set_ai(ai))
            post(lambda: status_var.set(
                f"✅ 完成 · 新闻 {len(news)} 条 · {datetime.datetime.now():%H:%M:%S}"))
        except Exception as e:
            traceback.print_exc()
            post(lambda: status_var.set(f"❌ 加载失败: {e}"))

    def _refresh():
        _set_ai("⏳ 正在刷新...")
        threading.Thread(target=_worker, daemon=True).start()

    tk.Button(foot, text="🔄 重新拉取", bg="#1565C0", fg="white",
              font=("", 9, "bold"), relief=tk.FLAT, padx=8,
              command=_refresh).pack(side=tk.RIGHT, padx=4)
    tk.Button(foot, text="关闭", bg="#455A64", fg="white",
              font=("", 9, "bold"), relief=tk.FLAT, padx=12,
              command=win.destroy).pack(side=tk.RIGHT, padx=4)

    threading.Thread(target=_worker, daemon=True).start()
    try:
        win.lift()
        win.focus_force()
    except Exception:
        pass
    return win