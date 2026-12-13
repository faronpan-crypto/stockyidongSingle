# -*- coding: utf-8 -*-
"""📅 财经日历 Tab — 季节性 / 事件驱动暴涨股图谱

功能:
1. 财经日历: 按月展示历史上的季节性、事件性暴涨窗口(电影、旅游、汛期、供暖、抢装等);
2. 日期查询: 选中任意日期, 列出该日附近处于窗口的主题与代表股;
3. 股票查询: 输入代码/名称, 查看基本面速览、技术面、情绪面、同主题股票、与大盘相关性;
4. 暴涨候选: 汇总当期/临近窗口的代表股, 并给出近期迹象评分;
5. 双击股票 → 一目均衡图(Ichimoku), 左侧联动同主题股票;
6. 双击空白处 / 🔍 放大 → 最大化弹窗;
7. 🤖 AI 预判: 把当期窗口、候选股、历史准确率交给 AI 归纳。

数据表: 无(知识库内置 + 实时行情按需拉取)
"""
from __future__ import annotations

import calendar
import datetime as dt
import math
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

# ═══════════════════════════════════════════════════════════
#  📚 季节/事件主题知识库(内置, 可继续扩充)
#  start/end: MM-DD, 允许跨年(如 12-20 ~ 02-20)
#  acc: 历史窗口上涨年份占比(%), avg: 窗口内平均最大涨幅(%)
# ═══════════════════════════════════════════════════════════
THEMES = [
    {"name": "贺岁档 · 电影", "start": "12-20", "end": "02-20", "acc": 72, "avg": 26,
     "catalyst": "春节档预售/上映票房超预期, 影视院线提前炒作",
     "stocks": [("光线传媒", "300251"), ("万达电影", "002739"), ("中国电影", "600977"),
                ("博纳影业", "001330"), ("上海电影", "601595"), ("横店影视", "603103"),
                ("金逸影视", "002905"), ("幸福蓝海", "300528")]},
    {"name": "暑期档 · 影视", "start": "06-15", "end": "08-31", "acc": 61, "avg": 18,
     "catalyst": "暑期档票房、爆款影片、院线复苏",
     "stocks": [("光线传媒", "300251"), ("万达电影", "002739"), ("奥飞娱乐", "002292"),
                ("华谊兄弟", "300027"), ("上海电影", "601595"), ("中国电影", "600977")]},
    {"name": "国庆/春节 · 旅游", "start": "09-20", "end": "10-08", "acc": 69, "avg": 24,
     "catalyst": "长假出行数据、景区客流、免税消费",
     "stocks": [("西安饮食", "000721"), ("西安旅游", "000610"), ("曲江文旅", "600706"),
                ("丽江股份", "002033"), ("张家界", "000430"), ("桂林旅游", "000978"),
                ("黄山旅游", "600054"), ("峨眉山A", "000888"), ("宋城演艺", "300144"),
                ("中国中免", "601888")]},
    {"name": "春节 · 旅游消费", "start": "01-15", "end": "02-20", "acc": 66, "avg": 21,
     "catalyst": "春节出行/餐饮/免税数据, 消费复苏预期",
     "stocks": [("西安饮食", "000721"), ("西安旅游", "000610"), ("全聚德", "002186"),
                ("同庆楼", "605108"), ("中国中免", "601888"), ("宋城演艺", "300144")]},
    {"name": "汛期 · 水利管网", "start": "05-01", "end": "08-31", "acc": 64, "avg": 31,
     "catalyst": "南方暴雨、防汛应急、水利投资加码",
     "stocks": [("青龙管业", "002457"), ("纳川股份", "300198"), ("龙泉股份", "002671"),
                ("国统股份", "002205"), ("新兴铸管", "000778"), ("钱江水利", "600283"),
                ("安徽建工", "600502"), ("粤水电", "002060")]},
    {"name": "高温 · 电力", "start": "06-15", "end": "08-31", "acc": 63, "avg": 22,
     "catalyst": "迎峰度夏、用电负荷新高、电价上调预期",
     "stocks": [("华银电力", "600744"), ("长源电力", "000966"), ("豫能控股", "001896"),
                ("京能电力", "600578"), ("皖能电力", "000543"), ("建投能源", "000600"),
                ("湖南发展", "000722"), ("韶能股份", "000601")]},
    {"name": "冬季 · 供暖燃气", "start": "11-01", "end": "01-31", "acc": 62, "avg": 17,
     "catalyst": "北方供暖季、LNG涨价、气荒预期",
     "stocks": [("长春燃气", "600333"), ("陕天然气", "002267"), ("贵州燃气", "600903"),
                ("新奥股份", "600803"), ("深圳燃气", "601139"), ("佛燃能源", "002911"),
                ("水发燃气", "603318")]},
    {"name": "冬储 · 煤炭", "start": "10-15", "end": "12-31", "acc": 60, "avg": 15,
     "catalyst": "冬储补库、煤价上行、限产",
     "stocks": [("兖矿能源", "600188"), ("山煤国际", "600546"), ("潞安环能", "601699"),
                ("山西焦煤", "000983"), ("平煤股份", "601666"), ("晋控煤业", "601001")]},
    {"name": "两会 · 政策预期", "start": "02-20", "end": "03-20", "acc": 58, "avg": 19,
     "catalyst": "两会政策: 农业、环保、军工、数字经济",
     "stocks": [("隆平高科", "000998"), ("登海种业", "002041"), ("大北农", "002385"),
                ("碧水源", "300070"), ("首创环保", "600008"), ("中航沈飞", "600760")]},
    {"name": "年报 · 高送转", "start": "01-15", "end": "04-30", "acc": 55, "avg": 28,
     "catalyst": "年报高送转预案、次新+高公积金",
     "stocks": [("信德新材", "301349"), ("华宝新能", "301327"), ("海力风电", "301155"),
                ("中科江南", "301153")]},
    {"name": "618 · 电商快递", "start": "05-25", "end": "06-20", "acc": 57, "avg": 14,
     "catalyst": "618 大促预售、快递单量、代运营",
     "stocks": [("值得买", "300785"), ("若羽臣", "003010"), ("壹网壹创", "300792"),
                ("国联股份", "603613"), ("韵达股份", "002120"), ("申通快递", "002468"),
                ("圆通速递", "600233")]},
    {"name": "双11 · 消费", "start": "10-20", "end": "11-15", "acc": 56, "avg": 16,
     "catalyst": "双11预售、美妆/小家电数据",
     "stocks": [("珀莱雅", "603605"), ("丸美股份", "603983"), ("小熊电器", "002959"),
                ("新宝股份", "002705"), ("值得买", "300785"), ("壹网壹创", "300792")]},
    {"name": "猪周期 · 节前", "start": "11-01", "end": "01-31", "acc": 59, "avg": 23,
     "catalyst": "腌腊需求、猪价反弹、产能去化",
     "stocks": [("牧原股份", "002714"), ("温氏股份", "300498"), ("新希望", "000876"),
                ("巨星农牧", "603477"), ("华统股份", "002840"), ("唐人神", "002567")]},
    {"name": "光伏 · 年末抢装", "start": "11-15", "end": "12-31", "acc": 61, "avg": 20,
     "catalyst": "年度装机抢装、组件涨价、出口数据",
     "stocks": [("隆基绿能", "601012"), ("晶澳科技", "002459"), ("通威股份", "600438"),
                ("阳光电源", "300274"), ("福斯特", "603806"), ("中信博", "688408")]},
    {"name": "军工 · 八一/阅兵", "start": "07-15", "end": "09-05", "acc": 62, "avg": 18,
     "catalyst": "建军节、阅兵、装备列装、订单",
     "stocks": [("中航沈飞", "600760"), ("航发动力", "600893"), ("中航西飞", "000768"),
                ("洪都航空", "600316"), ("航天彩虹", "002389")]},
    {"name": "华为/苹果 · 发布会", "start": "08-25", "end": "09-30", "acc": 66, "avg": 25,
     "catalyst": "秋季新品发布、产业链备货、卫星通信",
     "stocks": [("欧菲光", "002456"), ("光弘科技", "300735"), ("捷荣技术", "002855"),
                ("华力创通", "300045"), ("立讯精密", "002475"), ("歌尔股份", "002241"),
                ("蓝思科技", "300433"), ("领益智造", "002600")]},
    {"name": "AI · 春季躁动", "start": "01-20", "end": "03-31", "acc": 65, "avg": 32,
     "catalyst": "大模型发布、算力订单、应用落地",
     "stocks": [("科大讯飞", "002230"), ("昆仑万维", "300418"), ("三六零", "601360"),
                ("浪潮信息", "000977"), ("中科曙光", "603019"), ("拓尔思", "300229")]},
    {"name": "台风 · 灾后重建", "start": "07-01", "end": "10-15", "acc": 54, "avg": 19,
     "catalyst": "台风灾害、基建修复、水泥需求",
     "stocks": [("塔牌集团", "002233"), ("海螺水泥", "600585"), ("福建水泥", "600802"),
                ("三一重工", "600031"), ("柳工", "000528")]},
    {"name": "干旱 · 节水灌溉", "start": "06-01", "end": "09-30", "acc": 52, "avg": 21,
     "catalyst": "高温干旱、节水灌溉、水利应急",
     "stocks": [("大禹节水", "300021"), ("新疆天业", "600075"), ("国统股份", "002205")]},
    {"name": "稀土 · 收储涨价", "start": "03-01", "end": "04-30", "acc": 57, "avg": 24,
     "catalyst": "稀土收储、价格上调、出口管制",
     "stocks": [("北方稀土", "600111"), ("中国稀土", "000831"), ("盛和资源", "600392"),
                ("广晟有色", "600259")]},
    {"name": "半导体 · 自主可控", "start": "10-01", "end": "11-30", "acc": 63, "avg": 27,
     "catalyst": "制裁/管制、国产替代、三季报",
     "stocks": [("中芯国际", "688981"), ("北方华创", "002371"), ("中微公司", "688012"),
                ("拓荆科技", "688072")]},
    {"name": "冰雪 · 冬季旅游", "start": "11-20", "end": "02-20", "acc": 64, "avg": 29,
     "catalyst": "滑雪季、冰雪旅游订单、冬奥概念",
     "stocks": [("长白山", "603099"), ("大连圣亚", "600593"), ("雪人股份", "002639"),
                ("冰山冷热", "000530")]},
    {"name": "春节前 · 白酒", "start": "12-15", "end": "01-31", "acc": 60, "avg": 14,
     "catalyst": "春节备货、批价上行、开门红",
     "stocks": [("贵州茅台", "600519"), ("五粮液", "000858"), ("泸州老窖", "000568"),
                ("山西汾酒", "600809"), ("迎驾贡酒", "603198")]},
    {"name": "券商 · 春季行情", "start": "01-15", "end": "03-15", "acc": 56, "avg": 18,
     "catalyst": "流动性宽松、成交放大、牛市预期",
     "stocks": [("东方财富", "300059"), ("同花顺", "300033"), ("中信证券", "600030"),
                ("华泰证券", "601688")]},
    {"name": "低空经济 · 政策", "start": "03-01", "end": "05-31", "acc": 58, "avg": 33,
     "catalyst": "低空政策、eVTOL 试飞、订单",
     "stocks": [("万丰奥威", "002085"), ("宗申动力", "001696"), ("中信海直", "000099"),
                ("山河智能", "002097")]},
]

_WEEK_CN = ("一", "二", "三", "四", "五", "六", "日")


# ═══════════════════════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════════════════════
def _mmdd(d: dt.date) -> str:
    return d.strftime("%m-%d")


def _in_window(theme: dict, d: dt.date) -> bool:
    s, e = theme["start"], theme["end"]
    cur = _mmdd(d)
    if s <= e:
        return s <= cur <= e
    return cur >= s or cur <= e          # 跨年


def _window_start_end(theme: dict, d: dt.date):
    """返回距离 d 最近的一次窗口(起, 止)"""
    y = d.year
    try:
        s = dt.date(y, int(theme["start"][:2]), int(theme["start"][3:]))
        e = dt.date(y, int(theme["end"][:2]), int(theme["end"][3:]))
        if e < s:                        # 跨年
            if d.month <= int(theme["end"][:2]):
                s = dt.date(y - 1, s.month, s.day)
            else:
                e = dt.date(y + 1, e.month, e.day)
        if d < s:
            ps, pe = s.replace(year=s.year - 1), e.replace(year=e.year - 1)
            if _in_window(theme, d):
                return ps, pe
        return s, e
    except Exception:
        return d, d


def _days_to_window(theme: dict, d: dt.date) -> int:
    """距窗口开始还有多少天(进行中返回 0, 已结束返回负数)"""
    s, e = _window_start_end(theme, d)
    if s <= d <= e:
        return 0
    if d < s:
        return (s - d).days
    nxt_s = dt.date(s.year + 1, s.month, s.day)
    return (nxt_s - d).days


def _fetch_stock_df(code: str, days: int = 200):
    try:
        from ui._akshare_fetcher import fetch_daily_kline
        return fetch_daily_kline(code, days=days)
    except Exception as e:
        print(f"[财经日历] 拉取 {code} 失败: {e}", flush=True)
        return None


def _fetch_index_df(days: int = 200):
    try:
        from ui.tab_index_pattern import fetch_kline
        return fetch_kline("000001", kind="index", days=days)
    except Exception as e:
        print(f"[财经日历] 拉取上证指数失败: {e}", flush=True)
        return None


def _calc_macd(close):
    import pandas as pd
    e12 = close.ewm(span=12, adjust=False).mean()
    e26 = close.ewm(span=26, adjust=False).mean()
    dif = e12 - e26
    dea = dif.ewm(span=9, adjust=False).mean()
    return dif, dea


def _calc_rsi(close, n=14):
    delta = close.diff()
    up = delta.clip(lower=0).rolling(n).mean()
    dn = (-delta.clip(upper=0)).rolling(n).mean()
    rs = up / dn.replace(0, 1e-9)
    return 100 - 100 / (1 + rs)


def _pct_corr(a, b):
    """两个收益率序列对齐后求相关系数"""
    try:
        import numpy as np
        n = min(len(a), len(b))
        if n < 10:
            return 0.0
        x = np.asarray(a[-n:], dtype=float)
        y = np.asarray(b[-n:], dtype=float)
        if x.std() == 0 or y.std() == 0:
            return 0.0
        return float(np.corrcoef(x, y)[0, 1])
    except Exception:
        return 0.0


def stock_stats(code: str, idx_df=None) -> dict:
    """技术面/情绪面/大盘相关性统计"""
    df = _fetch_stock_df(code, days=220)
    out = {"code": code}
    if df is None or len(df) < 30:
        return out
    try:
        c = df["close"].astype(float)
        h = df["high"].astype(float)
        lo = df["low"].astype(float)
        v = df["volume"].astype(float) if "volume" in df.columns else None
        n = len(c)
        last = float(c.iloc[-1])
        out["last"] = last
        out["pct5"] = (last / float(c.iloc[-6]) - 1) * 100 if n >= 6 else 0
        out["pct20"] = (last / float(c.iloc[-21]) - 1) * 100 if n >= 21 else 0
        ma5 = float(c.tail(5).mean())
        ma20 = float(c.tail(20).mean())
        ma60 = float(c.tail(min(60, n)).mean())
        out["ma5"], out["ma20"], out["ma60"] = ma5, ma20, ma60
        out["ma20_dev"] = (last / ma20 - 1) * 100
        out["ma60_dev"] = (last / ma60 - 1) * 100
        out["vol_ratio"] = (float(v.iloc[-1]) / float(v.tail(20).mean())
                            if v is not None and v.tail(20).mean() > 0 else 0)
        hh = float(h.tail(min(60, n)).max())
        ll = float(lo.tail(min(60, n)).min())
        out["pos60"] = ((last - ll) / (hh - ll) * 100) if hh > ll else 50
        dif, dea = _calc_macd(c)
        out["macd"] = "多头" if float(dif.iloc[-1]) > float(dea.iloc[-1]) else "空头"
        out["macd_gold"] = bool(float(dif.iloc[-1]) > float(dea.iloc[-1])
                                and float(dif.iloc[-2]) <= float(dea.iloc[-2]))
        out["rsi"] = float(_calc_rsi(c).iloc[-1]) if n > 20 else 50
        ret = c.pct_change().dropna()
        # 涨停次数(近60日)
        out["zt60"] = int((ret.tail(60) >= 0.095).sum())
        # 与上证相关性
        if idx_df is not None and len(idx_df) > 30:
            ic = idx_df["close"].astype(float).pct_change().dropna()
            m = min(len(ret), len(ic))
            out["corr20"] = _pct_corr(ret.tail(m), ic.tail(m))
            out["corr60"] = _pct_corr(ret.tail(min(60, m)), ic.tail(min(60, m)))
        # 迹象评分
        sc = 0
        if out["pct5"] > 3:
            sc += 12
        if out["pct5"] > 8:
            sc += 12
        if out["vol_ratio"] >= 1.5:
            sc += 15
        if out["vol_ratio"] >= 2.5:
            sc += 10
        if last > ma20:
            sc += 10
        if ma20 > ma60:
            sc += 10
        if out["pos60"] >= 85:
            sc += 12
        elif out["pos60"] >= 70:
            sc += 6
        if out["zt60"] >= 1:
            sc += 6
        if out.get("corr20", 1) < 0.3:
            sc += 5
        out["signal"] = min(100, sc)
        out["signal_txt"] = ("强势" if sc >= 70 else
                             "偏强" if sc >= 50 else
                             "中性" if sc >= 30 else "偏弱")
        out["last_date"] = str(df["date"].iloc[-1])[:10]
    except Exception as e:
        print(f"[财经日历] 统计 {code} 异常: {e}", flush=True)
    return out


def _periods_note(theme: dict) -> str:
    return f"{theme['start']} ~ {theme['end']}"


def _active_themes(d: dt.date, ahead_days: int = 15):
    """返回 [(theme, 状态, 距窗口天数)]，包含进行中与即将开始"""
    rows = []
    for t in THEMES:
        if _in_window(t, d):
            rows.append((t, "进行中", 0))
        else:
            k = _days_to_window(t, d)
            if 0 < k <= ahead_days:
                rows.append((t, f"{k}天后开启", k))
    return rows


# ═══════════════════════════════════════════════════════════
#  主界面
# ═══════════════════════════════════════════════════════════
class FinanceCalendarTab:
    def __init__(self, parent, root, app=None):
        self.parent = parent
        self.root = root
        self.app = app
        self.today = dt.date.today()
        self.year = self.today.year
        self.month = self.today.month
        self.sel_date = self.today
        self._idx_df = None
        self._df_cache = {}
        self._stock_info = {}
        self._busy = False
        self._q = queue.Queue()

        self._build_ui()
        self._render_calendar()
        self._refresh_side()
        try:
            self.root.after(200, self._poll)
        except Exception:
            pass

    def _poll(self):
        """主线程队列轮询: 后台线程只入队, 不直接操作 Tk"""
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception as e:
                    print(f"[财经日历] 回调异常: {e}", flush=True)
        except queue.Empty:
            pass
        try:
            self.root.after(180, self._poll)
        except Exception:
            pass

    # ── UI ──
    def _build_ui(self):
        wrap = tk.Frame(self.parent, bg="#F5F7FA")
        wrap.pack(fill=tk.BOTH, expand=True)
        self.wrap = wrap

        top = tk.Frame(wrap, bg="#0D47A1", height=40)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Label(top, text="📅 财经日历 · 季节/事件驱动暴涨图谱",
                 bg="#0D47A1", fg="white",
                 font=("", 13, "bold")).pack(side=tk.LEFT, padx=10)

        tk.Button(top, text="🔍 放大", bg="#1565C0", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._open_maximized).pack(side=tk.RIGHT, padx=6, pady=6)
        tk.Button(top, text="🤖 AI预判", bg="#EF6C00", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=self._ai_predict).pack(side=tk.RIGHT, padx=4, pady=6)
        tk.Button(top, text="🔄 刷新迹象", bg="#2E7D32", fg="white",
                  font=("", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                  command=lambda: self._load_signals(force=True)).pack(
            side=tk.RIGHT, padx=4, pady=6)

        # 查询行
        q = tk.Frame(wrap, bg="#E3F2FD")
        q.pack(fill=tk.X)
        tk.Label(q, text="日期", bg="#E3F2FD", fg="#0D47A1",
                 font=("", 10, "bold")).pack(side=tk.LEFT, padx=(10, 2))
        self.date_var = tk.StringVar(value=self.today.strftime("%Y-%m-%d"))
        tk.Entry(q, textvariable=self.date_var, width=12).pack(side=tk.LEFT)
        tk.Button(q, text="查询该日", bg="white", fg="black",
                  font=("", 10, "bold"), relief=tk.FLAT,
                  command=self._query_date).pack(side=tk.LEFT, padx=4)
        tk.Label(q, text="股票", bg="#E3F2FD", fg="#0D47A1",
                 font=("", 10, "bold")).pack(side=tk.LEFT, padx=(16, 2))
        self.stock_var = tk.StringVar()
        tk.Entry(q, textvariable=self.stock_var, width=14).pack(side=tk.LEFT)
        tk.Button(q, text="查询个股", bg="white", fg="black",
                  font=("", 10, "bold"), relief=tk.FLAT,
                  command=self._query_stock).pack(side=tk.LEFT, padx=4)
        self.hint_var = tk.StringVar(value="双击股票 → 一目均衡图；双击空白 → 最大化")
        tk.Label(q, textvariable=self.hint_var, bg="#E3F2FD", fg="#607D8B",
                 font=("", 9)).pack(side=tk.RIGHT, padx=10)

        body = tk.PanedWindow(wrap, orient=tk.HORIZONTAL, sashwidth=6,
                              bg="#90A4AE")
        body.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.body = body

        # ── 左: 日历 ──
        left = tk.Frame(body, bg="white")
        body.add(left, minsize=330, width=380)

        nav = tk.Frame(left, bg="white")
        nav.pack(fill=tk.X, pady=4)
        tk.Button(nav, text="◀", bg="white", fg="black", relief=tk.FLAT,
                  font=("", 11, "bold"),
                  command=lambda: self._shift_month(-1)).pack(side=tk.LEFT, padx=6)
        self.month_lbl = tk.Label(nav, text="", bg="white", fg="#0D47A1",
                                  font=("", 13, "bold"))
        self.month_lbl.pack(side=tk.LEFT, expand=True)
        tk.Button(nav, text="▶", bg="white", fg="black", relief=tk.FLAT,
                  font=("", 11, "bold"),
                  command=lambda: self._shift_month(1)).pack(side=tk.RIGHT, padx=6)
        tk.Button(nav, text="今天", bg="#E3F2FD", fg="black", relief=tk.FLAT,
                  font=("", 9, "bold"),
                  command=self._goto_today).pack(side=tk.RIGHT, padx=4)

        self.cal_frame = tk.Frame(left, bg="white")
        self.cal_frame.pack(fill=tk.X, padx=4)
        self.day_widgets = []
        self._build_calendar_grid()

        tk.Label(left, text="📌 该日附近主题 / 事件", bg="#FFF3E0",
                 fg="#E65100", font=("", 10, "bold"),
                 anchor="w").pack(fill=tk.X, padx=4, pady=(8, 0))
        self.theme_tree = ttk.Treeview(
            left, columns=("theme", "status", "window", "acc"),
            show="headings", height=8)
        for col, txt, w in (("theme", "主题", 130), ("status", "状态", 78),
                            ("window", "窗口", 82), ("acc", "准确率", 52)):
            self.theme_tree.heading(col, text=txt)
            self.theme_tree.column(col, width=w, anchor="center")
        self.theme_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.theme_tree.bind("<Double-Button-1>", self._on_theme_dbl)

        # ── 右: 多视图 ──
        right = ttk.Frame(body)
        body.add(right, minsize=520)
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill=tk.BOTH, expand=True)

        # Tab1 候选
        t1 = ttk.Frame(self.nb)
        self.nb.add(t1, text="📈 暴涨候选")
        cols = ("theme", "name", "code", "window", "avg", "acc",
                "p5", "p20", "vr", "ma20", "corr", "signal")
        heads = ("主题", "股票", "代码", "窗口", "历史均涨", "准确率",
                 "近5日", "近20日", "量比", "距MA20", "20日相关", "迹象")
        widths = (118, 82, 62, 84, 64, 52, 56, 58, 50, 62, 62, 66)
        self.cand = ttk.Treeview(t1, columns=cols, show="headings")
        for c, h, w in zip(cols, heads, widths):
            self.cand.heading(c, text=h)
            self.cand.column(c, width=w, anchor="center")
        self.cand.tag_configure("hot", foreground="#C62828")
        self.cand.tag_configure("warm", foreground="#EF6C00")
        vs = ttk.Scrollbar(t1, orient="vertical", command=self.cand.yview)
        hs = ttk.Scrollbar(t1, orient="horizontal", command=self.cand.xview)
        self.cand.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.cand.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        t1.rowconfigure(0, weight=1)
        t1.columnconfigure(0, weight=1)
        self.cand.bind("<Double-Button-1>", self._on_cand_dbl)

        # Tab2 个股
        t2 = ttk.Frame(self.nb)
        self.nb.add(t2, text="🔎 个股查询")
        self.detail = tk.Text(t2, wrap=tk.WORD, font=("PingFang SC", 11),
                              bg="#FAFAFA", fg="#212121")
        dvs = ttk.Scrollbar(t2, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=dvs.set)
        self.detail.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        dvs.pack(side=tk.RIGHT, fill=tk.Y)
        self.detail.tag_configure("h", font=("PingFang SC", 13, "bold"),
                                  foreground="#0D47A1")
        self.detail.tag_configure("up", foreground="#C62828",
                                  font=("PingFang SC", 11, "bold"))
        self.detail.tag_configure("down", foreground="#2E7D32",
                                  font=("PingFang SC", 11, "bold"))
        self.detail.tag_configure("muted", foreground="#78909C")

        # Tab3 主题库
        t3 = ttk.Frame(self.nb)
        self.nb.add(t3, text="📚 主题库")
        tcols = ("name", "win", "acc", "avg", "cat", "stocks")
        self.lib = ttk.Treeview(t3, columns=tcols, show="headings")
        for c, h, w in zip(tcols, ("主题", "窗口", "准确率", "历史均涨",
                                   "催化逻辑", "代表股"),
                           (128, 92, 56, 64, 250, 280)):
            self.lib.heading(c, text=h)
            self.lib.column(c, width=w,
                            anchor="center" if c != "cat" else "w")
        lvs = ttk.Scrollbar(t3, orient="vertical", command=self.lib.yview)
        self.lib.configure(yscrollcommand=lvs.set)
        self.lib.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lvs.pack(side=tk.RIGHT, fill=tk.Y)
        self.lib.bind("<Double-Button-1>", self._on_theme_dbl)

        # Tab4 AI
        t4 = ttk.Frame(self.nb)
        self.nb.add(t4, text="🤖 AI预判")
        self.ai_txt = tk.Text(t4, wrap=tk.WORD, font=("PingFang SC", 11),
                              bg="#FFFDF7", fg="#263238")
        avs = ttk.Scrollbar(t4, orient="vertical", command=self.ai_txt.yview)
        self.ai_txt.configure(yscrollcommand=avs.set)
        self.ai_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        avs.pack(side=tk.RIGHT, fill=tk.Y)

        # 双击空白最大化
        for w in (wrap, left, self.cal_frame, t1, t2, t3, t4):
            w.bind("<Double-Button-1>", lambda _e: self._open_maximized())

        self._fill_library()

    def _build_calendar_grid(self):
        head = tk.Frame(self.cal_frame, bg="white")
        head.pack(fill=tk.X)
        for i, wd in enumerate(_WEEK_CN):
            tk.Label(head, text=wd, bg="white", fg="#546E7A",
                     font=("", 9, "bold"), width=4).grid(row=0, column=i)
        grid = tk.Frame(self.cal_frame, bg="white")
        grid.pack(fill=tk.X)
        for r in range(6):
            row = []
            for c in range(7):
                lb = tk.Label(grid, text="", bg="white", fg="#37474F",
                              font=("", 10), width=4, height=2,
                              relief=tk.FLAT, cursor="hand2")
                lb.grid(row=r, column=c, padx=1, pady=1, sticky="nsew")
                lb.bind("<Button-1>",
                        lambda _e, rr=r, cc=c: self._on_day_click(rr, cc))
                lb.bind("<Double-Button-1>",
                        lambda _e: self._open_maximized())
                row.append(lb)
            self.day_widgets.append(row)

    # ── 日历渲染 ──
    def _render_calendar(self):
        self.month_lbl.config(text=f"{self.year} 年 {self.month} 月")
        first_wd, ndays = calendar.monthrange(self.year, self.month)
        # 周一为第一列
        lead = (first_wd + 1) % 7
        cells = [None] * lead + [dt.date(self.year, self.month, d)
                                 for d in range(1, ndays + 1)]
        while len(cells) < 42:
            cells.append(None)
        for idx, cell in enumerate(cells[:42]):
            lb = self.day_widgets[idx // 7][idx % 7]
            if cell is None:
                lb.config(text="", bg="white", fg="white")
                continue
            cnt = sum(1 for t in THEMES if _in_window(t, cell))
            if cnt >= 5:
                bg = "#FF8A65"
            elif cnt >= 3:
                bg = "#FFCC80"
            elif cnt >= 1:
                bg = "#FFF9C4"
            else:
                bg = "white"
            fg = "#B71C1C" if cell == self.today else "#37474F"
            if cell == self.sel_date:
                bg = "#90CAF9"
            txt = f"{cell.day}"
            if cnt:
                txt += f"\n{cnt}"
            lb.config(text=txt, bg=bg, fg=fg,
                      font=("", 10, "bold" if cell == self.today else "normal"))

    def _shift_month(self, delta):
        m = self.month + delta
        y = self.year
        if m < 1:
            m, y = 12, y - 1
        elif m > 12:
            m, y = 1, y + 1
        self.month, self.year = m, y
        self._render_calendar()

    def _goto_today(self):
        self.year, self.month = self.today.year, self.today.month
        self.sel_date = self.today
        self.date_var.set(self.today.strftime("%Y-%m-%d"))
        self._render_calendar()
        self._refresh_side()

    def _on_day_click(self, r, c):
        idx = r * 7 + c
        first_wd, ndays = calendar.monthrange(self.year, self.month)
        lead = (first_wd + 1) % 7
        day = idx - lead + 1
        if 1 <= day <= ndays:
            self.sel_date = dt.date(self.year, self.month, day)
            self.date_var.set(self.sel_date.strftime("%Y-%m-%d"))
            self._render_calendar()
            self._refresh_side()

    # ── 左侧主题 + 右侧候选 ──
    def _refresh_side(self):
        d = self.sel_date
        rows = _active_themes(d, ahead_days=20)
        self.theme_tree.delete(*self.theme_tree.get_children())
        for t, st, k in rows:
            self.theme_tree.insert("", "end", iid=t["name"],
                                   values=(t["name"], st,
                                           _periods_note(t), f"{t['acc']}%"))
        self._fill_candidates(rows)

    def _fill_candidates(self, rows):
        self.cand.delete(*self.cand.get_children())
        self._cand_meta = {}
        for t, st, k in rows:
            for name, code in t["stocks"]:
                if code in self._cand_meta:
                    continue
                self._cand_meta[code] = (t, name)
                iid = code
                tag = "hot" if st == "进行中" else "warm"
                self.cand.insert("", "end", iid=iid, tags=(tag,), values=(
                    t["name"], name, code, _periods_note(t),
                    f"+{t['avg']}%", f"{t['acc']}%",
                    "", "", "", "", "", "…"))
        self.hint_var.set(f"{self.sel_date} · 命中 {len(rows)} 个主题 · "
                          f"{len(self._cand_meta)} 只代表股 "
                          f"(双击股票看图)")
        self._load_signals()
        if self._busy:
            self.root.after(1500, self._load_signals)

    # ── 迹象: 后台拉数据 ──
    def _load_signals(self, force=False):
        if self._busy or not getattr(self, "_cand_meta", None):
            return
        self._busy = True
        codes = list(self._cand_meta.keys())[:26]
        if force:
            self._df_cache.clear()
        self.hint_var.set(f"⏳ 正在计算 {len(codes)} 只股票的近期迹象...")

        def worker():
            if self._idx_df is None:
                self._idx_df = _fetch_index_df(200)
            res = {}
            for code in codes:
                st = stock_stats(code, self._idx_df)
                res[code] = st
                self._df_cache[code] = st
            self._q.put(lambda: self._apply_signals(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_signals(self, res):
        for code, st in res.items():
            if not self.cand.exists(code):
                continue
            if not st.get("last"):
                self.cand.set(code, "signal", "无数据")
                continue
            self.cand.set(code, "p5", f"{st['pct5']:+.1f}%")
            self.cand.set(code, "p20", f"{st['pct20']:+.1f}%")
            self.cand.set(code, "vr", f"{st['vol_ratio']:.2f}")
            self.cand.set(code, "ma20", f"{st['ma20_dev']:+.1f}%")
            corr = st.get("corr20")
            self.cand.set(code, "corr", f"{corr:.2f}" if corr is not None else "-")
            self.cand.set(code, "signal",
                          f"{st['signal']}·{st['signal_txt']}")
        self._busy = False
        self.hint_var.set(f"{self.sel_date} · 迹象计算完成 · "
                          f"双击股票 → 一目均衡图")

    # ── 主题库 ──
    def _fill_library(self):
        self.lib.delete(*self.lib.get_children())
        for t in THEMES:
            rep = "、".join(n for n, _c in t["stocks"][:5])
            self.lib.insert("", "end", iid=t["name"], values=(
                t["name"], _periods_note(t), f"{t['acc']}%",
                f"+{t['avg']}%", t["catalyst"], rep))

    def _on_theme_dbl(self, _e=None):
        src = getattr(_e, "widget", None)
        if src is self.lib:
            sel = self.lib.selection()
        else:
            sel = self.theme_tree.selection() or self.lib.selection()
        if not sel:
            return
        name = sel[0]
        t = next((x for x in THEMES if x["name"] == name), None)
        if not t:
            return
        # 打开该主题第一只股票的一目均衡图
        n, c = t["stocks"][0]
        self._open_ichimoku(c, n, t)

    # ── 双击候选股 ──
    def _on_cand_dbl(self, _e=None):
        sel = self.cand.selection()
        if not sel:
            return
        code = sel[0]
        meta = (getattr(self, "_cand_meta", {}) or {}).get(code)
        if not meta:
            return
        t, name = meta
        # 直接打开一目均衡图（右侧内嵌个股查询，不切换 Tab）
        self._open_ichimoku(code, name, t)

    # ── 查询日期 ──
    def _query_date(self):
        s = (self.date_var.get() or "").strip()
        try:
            d = dt.datetime.strptime(s, "%Y-%m-%d").date()
        except Exception:
            messagebox.showwarning("日期格式", "请输入 YYYY-MM-DD，例如 2026-12-09")
            return
        self.sel_date = d
        self.year, self.month = d.year, d.month
        self._render_calendar()
        self._refresh_side()

    # ── 查询个股 ──
    def _query_stock(self):
        kw = (self.stock_var.get() or "").strip()
        if not kw:
            return
        t = next((x for x in THEMES
                  if any(kw == n or kw == c for n, c in x["stocks"])),
                 None)
        if t:
            name, code = next((n, c) for n, c in t["stocks"]
                              if kw in (n, c))
            self._query_stock_by(code, name, t)
            return
        # 纯代码
        if kw.isdigit() and len(kw) == 6:
            self._query_stock_by(kw, kw, None)
        else:
            messagebox.showinfo("未找到", f"知识库中没有「{kw}」，请输入 6 位代码")

    def _query_stock_by(self, code, name, theme):
        self.nb.select(1)
        self.detail.config(state=tk.NORMAL)
        self.detail.delete("1.0", "end")
        self.detail.insert("end", f"⏳ 正在分析 {name}({code}) ...\n", "muted")
        self.detail.config(state=tk.DISABLED)

        def worker():
            if self._idx_df is None:
                self._idx_df = _fetch_index_df(200)
            st = stock_stats(code, self._idx_df)
            info = self._fetch_basic_info(code)
            self._q.put(lambda: self._show_detail(
                code, name, theme, st, info))

        threading.Thread(target=worker, daemon=True).start()

    def _fetch_basic_info(self, code):
        try:
            import akshare as ak
            df = ak.stock_individual_info_em(symbol=code)
            d = dict(zip(df["item"], df["value"]))
            return {"行业": d.get("行业", "-"),
                    "总市值": d.get("总市值", "-"),
                    "流通市值": d.get("流通市值", "-"),
                    "上市时间": d.get("上市时间", "-")}
        except Exception:
            return {}

    def _show_detail(self, code, name, theme, st, info):
        w = self.detail
        w.config(state=tk.NORMAL)
        w.delete("1.0", "end")
        self._fill_detail(w, code, name, theme, st, info)
        w.config(state=tk.DISABLED)

    def _fill_detail(self, w, code, name, theme, st, info):
        """把个股查询报告写入指定 Text（主线程调用，供 Tab 与一目均衡共用）。"""
        w.insert("end", f"【{name}  {code}】\n", "h")
        if theme:
            d = self.sel_date
            status = "进行中" if _in_window(theme, d) else (
                f"{_days_to_window(theme, d)} 天后开启")
            w.insert("end", f"主题：{theme['name']}  "
                            f"窗口 {_periods_note(theme)}  · {status}\n")
            w.insert("end", f"催化：{theme['catalyst']}\n",
                     "muted")
            w.insert("end", f"历史：窗口上涨概率 {theme['acc']}%，"
                            f"平均最大涨幅 +{theme['avg']}%\n\n")
        if not st.get("last"):
            w.insert("end", "⚠ 未取到K线数据（可能停牌/接口异常）\n", "down")
            w.config(state=tk.DISABLED)
            return
        w.insert("end", "【基本面速览】\n", "h")
        if info:
            w.insert("end", f"行业：{info.get('行业', '-')}   "
                            f"总市值：{info.get('总市值', '-')}   "
                            f"流通市值：{info.get('流通市值', '-')}   "
                            f"上市：{info.get('上市时间', '-')}\n\n")
        else:
            w.insert("end", "行业/市值：未取到（接口受限）\n\n", "muted")

        w.insert("end", "【技术面】\n", "h")
        w.insert("end", f"现价 {st['last']:.2f}（{st.get('last_date', '')}）   "
                        f"MA20 {st['ma20']:.2f}（偏离 {st['ma20_dev']:+.1f}%）   "
                        f"MA60 {st['ma60']:.2f}（偏离 {st['ma60_dev']:+.1f}%）\n")
        w.insert("end", f"MACD {st['macd']}"
                        f"{'（刚金叉）' if st.get('macd_gold') else ''}   "
                        f"RSI14 {st['rsi']:.1f}   "
                        f"60日位置 {st['pos60']:.0f}%\n\n")

        w.insert("end", "【情绪面】\n", "h")
        tag5 = "up" if st["pct5"] >= 0 else "down"
        tag20 = "up" if st["pct20"] >= 0 else "down"
        w.insert("end", "近5日 ")
        w.insert("end", f"{st['pct5']:+.1f}%", tag5)
        w.insert("end", "   近20日 ")
        w.insert("end", f"{st['pct20']:+.1f}%", tag20)
        w.insert("end", f"   量比 {st['vol_ratio']:.2f}   "
                        f"近60日涨停 {st['zt60']} 次\n\n")

        w.insert("end", "【与大盘相关性】\n", "h")
        c20 = st.get("corr20", 0) or 0
        c60 = st.get("corr60", 0) or 0
        tone = ("正相关（跟随大盘）" if c20 >= 0.5 else
                "弱正相关（半独立）" if c20 >= 0.2 else
                "负相关（逆势/独立行情）" if c20 < 0 else "低相关（独立行情）")
        w.insert("end", f"20日 {c20:.2f} · 60日 {c60:.2f} → {tone}\n\n")

        if theme:
            peers = [f"{n}({c})" for n, c in theme["stocks"]
                     if c != code]
            w.insert("end", "【同主题股票】\n", "h")
            w.insert("end", "、".join(peers) + "\n\n")

        w.insert("end", "【迹象评分】\n", "h")
        w.insert("end", f"{st['signal']} 分 · {st['signal_txt']}"
                        f"（主题窗口 + 量价 + 位置 + 独立性综合）\n\n")
        w.insert("end", "⚠ 以上为规则化统计与知识库归纳，仅供参考，"
                        "不构成投资建议。\n", "muted")

    # ── 一目均衡图 ──
    def _open_ichimoku(self, code, name, theme=None):
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            matplotlib.rcParams["font.sans-serif"] = [
                "PingFang SC", "Heiti TC", "Arial Unicode MS", "DejaVu Sans"]
            matplotlib.rcParams["axes.unicode_minus"] = False
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import (
                FigureCanvasTkAgg, NavigationToolbar2Tk)
        except Exception as e:
            messagebox.showerror("绘图失败", f"缺少 matplotlib: {e}")
            return
        df = _fetch_stock_df(code, days=280)
        if df is None or len(df) < 60:
            messagebox.showwarning("无法绘图", f"{name}({code}) 未取到足够K线")
            return
        import numpy as np
        import pandas as pd

        win = tk.Toplevel(self.root)
        win.title(f"📈 {name} ({code}) — 一目均衡图 · DEEPSEA")
        win.geometry("1400x860")
        win.configure(bg="#FAFAFA")

        top = tk.Frame(win, bg="#0D47A1", height=36)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Label(top, text=f"📈 {name} ({code})   一目均衡表 + 成交量",
                 bg="#0D47A1", fg="white",
                 font=("", 12, "bold")).pack(side=tk.LEFT, padx=10)
        if theme:
            _sub = f"主题：{theme['name']}"
            if theme.get("start") and theme["start"] != "--":
                _sub += (f"  {_periods_note(theme)}  "
                         f"历史均涨 +{theme['avg']}%")
            tk.Label(top, text=_sub,
                     bg="#0D47A1", fg="#FFE082",
                     font=("", 10, "bold")).pack(side=tk.LEFT, padx=8)

        body = tk.Frame(win, bg="white")
        body.pack(fill=tk.BOTH, expand=True)

        # 左侧: 财经日历相关股票
        left = tk.Frame(body, bg="#F5F5F5", width=230, height=760)
        left.pack(side=tk.LEFT, fill=tk.Y)
        left.pack_propagate(False)
        tk.Label(left, text="📅 日历相关股票（含近阶段）", bg="#FFF3E0",
                 fg="#E65100", font=("", 10, "bold")).pack(fill=tk.X)
        lb = tk.Listbox(left, font=("", 10), activestyle="none",
                        selectbackground="#1565C0", selectforeground="white")
        lb.pack(fill=tk.BOTH, expand=True)
        # 该标签相关个股 + 近阶段其他日历个股
        d0 = getattr(self, "sel_date", None) or self.today
        rel, _seen = [], set()

        def _add_rel(n2, c2):
            if c2 in _seen or len(rel) >= 60:
                return
            _seen.add(c2)
            rel.append((n2, c2))

        if theme:
            for n2, c2 in theme["stocks"]:
                _add_rel(n2, c2)
        else:
            _add_rel(name, code)
        try:
            for _t2, _st2, _k2 in _active_themes(d0, ahead_days=30):
                for n2, c2 in _t2["stocks"][:6]:
                    _add_rel(n2, c2)
        except Exception:
            pass
        for n2, c2 in rel:
            lb.insert("end", f"  {n2}  {c2}")
        try:
            idx = [c for _n, c in rel].index(code)
            lb.selection_set(idx)
        except Exception:
            pass
        tk.Label(left, text="双击切换股票 →", bg="#F5F5F5",
                 fg="#78909C", font=("", 9)).pack()

        # ── 附图指标工具栏 ──
        bar = tk.Frame(win, bg="#E3F2FD")
        bar.pack(fill=tk.X, padx=4, pady=2)
        tk.Label(bar, text="附图:", bg="#E3F2FD", fg="#0D47A1",
                 font=("", 9, "bold")).pack(side=tk.LEFT, padx=(4, 2))
        ind_vars = {}
        _IND_DEFS = [("VOL", "成交量", True), ("MACD", "MACD", True),
                     ("KDJ", "KDJ", False), ("RSI", "RSI(14)", False),
                     ("WR", "WR(14)", False), ("OBV", "OBV", False),
                     ("CCI", "CCI", False), ("ATR", "ATR", False),
                     ("DMI", "DMI", False), ("BIAS", "BIAS", False)]
        for _k, _lbl, _dv in _IND_DEFS:
            _v = tk.BooleanVar(value=_dv)
            ind_vars[_k] = _v
            tk.Checkbutton(bar, text=_lbl, variable=_v, bg="#E3F2FD",
                           font=("", 9), cursor="hand2",
                           command=lambda: draw(state["code"],
                                                state["name"])).pack(
                side=tk.LEFT, padx=1)
        boll_var = tk.BooleanVar(value=False)
        tk.Checkbutton(bar, text="BOLL主图", variable=boll_var, bg="#E3F2FD",
                       font=("", 9), cursor="hand2",
                       command=lambda: draw(state["code"],
                                            state["name"])).pack(
            side=tk.LEFT, padx=1)
        cloud_var = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="云图", variable=cloud_var, bg="#E3F2FD",
                       font=("", 9), cursor="hand2",
                       command=lambda: draw(state["code"],
                                            state["name"])).pack(
            side=tk.LEFT, padx=1)

        def _preset(keys, boll=False):
            for k2, v2 in ind_vars.items():
                v2.set(k2 in keys)
            boll_var.set(boll)
            draw(state["code"], state["name"])

        tk.Button(bar, text="趋势", bg="white", fg="black", relief=tk.FLAT,
                  font=("", 9, "bold"),
                  command=lambda: _preset(("MACD", "DMI", "BIAS"), True)).pack(
            side=tk.RIGHT, padx=2)
        tk.Button(bar, text="做T", bg="white", fg="black", relief=tk.FLAT,
                  font=("", 9, "bold"),
                  command=lambda: _preset(("KDJ", "RSI", "WR"))).pack(
            side=tk.RIGHT, padx=2)
        tk.Button(bar, text="经典", bg="white", fg="black", relief=tk.FLAT,
                  font=("", 9, "bold"),
                  command=lambda: _preset(("VOL", "MACD"))).pack(
            side=tk.RIGHT, padx=2)

        # 右侧: 个股查询内容（内嵌显示，不切换到个股查询 Tab）
        side = tk.Frame(body, bg="#FAFAFA", width=380)
        side.pack(side=tk.RIGHT, fill=tk.Y)
        side.pack_propagate(False)
        tk.Label(side, text="🔎 个股查询 · 自动存入资讯表", bg="#FFF3E0",
                 fg="#E65100", font=("", 10, "bold")).pack(fill=tk.X)
        side_txt = tk.Text(side, wrap=tk.WORD, font=("PingFang SC", 10),
                           bg="#FAFAFA", fg="#212121", width=44)
        svs = ttk.Scrollbar(side, orient="vertical", command=side_txt.yview)
        side_txt.configure(yscrollcommand=svs.set)
        side_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        svs.pack(side=tk.RIGHT, fill=tk.Y)
        for _tg, _cf in (("h", {"font": ("PingFang SC", 12, "bold"),
                                "foreground": "#0D47A1"}),
                         ("up", {"foreground": "#C62828"}),
                         ("down", {"foreground": "#2E7D32"}),
                         ("muted", {"foreground": "#78909C"})):
            side_txt.tag_configure(_tg, **_cf)
        side_txt.insert("end", "⏳ 正在读取个股查询…\n", "muted")
        side_txt.config(state=tk.DISABLED)

        def _theme_for(c2):
            return next((x for x in THEMES
                         if any(cc == c2 for _n, cc in x["stocks"])), None)

        def _load_detail(code2, name2, theme2):
            side_txt.config(state=tk.NORMAL)
            side_txt.delete("1.0", "end")
            side_txt.insert("end", f"⏳ 正在分析 {name2}({code2}) ...\n",
                            "muted")
            side_txt.config(state=tk.DISABLED)

            def worker():
                try:
                    if self._idx_df is None:
                        self._idx_df = _fetch_index_df(200)
                    st2 = stock_stats(code2, self._idx_df)
                    info2 = self._fetch_basic_info(code2)
                except Exception as _e2:
                    st2, info2 = {}, {}
                    print(f"[财经日历] 个股查询失败: {_e2}", flush=True)
                self._q.put(lambda: _apply(st2, info2))

            def _apply(st2, info2):
                try:
                    side_txt.config(state=tk.NORMAL)
                    side_txt.delete("1.0", "end")
                    self._fill_detail(side_txt, code2, name2, theme2,
                                      st2, info2)
                    side_txt.config(state=tk.DISABLED)
                    txt = side_txt.get("1.0", "end").strip()
                    if txt:
                        from data.db import save_news_info_to_db
                        ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                        save_news_info_to_db(
                            f"个股查询_{name2}_{code2}_{ts}", txt)
                except Exception as _e3:
                    print(f"[财经日历] 展示个股查询失败: {_e3}", flush=True)

            threading.Thread(target=worker, daemon=True).start()

        chart = tk.Frame(body, bg="white")
        chart.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        state = {"code": code, "name": name}
        fig = Figure(figsize=(11, 7.6), dpi=100, facecolor="white")
        canvas = FigureCanvasTkAgg(fig, master=chart)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        def _cand(d2, ax):
            n0 = len(d2)
            for i in range(n0):
                o = float(d2["open"][i])
                cl = float(d2["close"][i])
                hi = float(d2["high"][i])
                lo2 = float(d2["low"][i])
                col = "#E53935" if cl >= o else "#2E7D32"
                ax.plot([i, i], [lo2, hi], color=col, linewidth=1)
                ax.add_patch(plt_rect(i, o, cl, col))

        def _draw_ind(key, d2, ax, x):
            import pandas as pd
            c = d2["close"].astype(float)
            h = d2["high"].astype(float)
            lo = d2["low"].astype(float)
            v = d2["volume"].astype(float)
            if key == "MACD":
                dif, dea = _calc_macd(c)
                hist = (dif - dea) * 2
                ax.bar(x, hist, width=0.7,
                       color=["#E53935" if hv >= 0 else "#2E7D32"
                              for hv in hist.fillna(0)])
                ax.plot(x, dif, color="#1E88E5", lw=1, label="DIF")
                ax.plot(x, dea, color="#FB8C00", lw=1, label="DEA")
                ax.legend(loc="upper left", fontsize=7, ncol=2)
                ax.set_ylabel("MACD", fontsize=8)
            elif key == "KDJ":
                low9 = lo.rolling(9).min()
                high9 = h.rolling(9).max()
                rsv = (c - low9) / (high9 - low9).replace(0, 1e-9) * 100
                k = rsv.ewm(com=2, adjust=False).mean()
                dv = k.ewm(com=2, adjust=False).mean()
                j = 3 * k - 2 * dv
                ax.plot(x, k, color="#1E88E5", lw=1, label="K")
                ax.plot(x, dv, color="#FB8C00", lw=1, label="D")
                ax.plot(x, j, color="#8E24AA", lw=1, label="J")
                ax.axhline(80, color="#B0BEC5", lw=.6, ls="--")
                ax.axhline(20, color="#B0BEC5", lw=.6, ls="--")
                ax.legend(loc="upper left", fontsize=7, ncol=3)
                ax.set_ylabel("KDJ", fontsize=8)
            elif key == "RSI":
                r = _calc_rsi(c, 14)
                ax.plot(x, r, color="#8E24AA", lw=1.1, label="RSI14")
                ax.axhline(70, color="#EF9A9A", lw=.7, ls="--")
                ax.axhline(30, color="#A5D6A7", lw=.7, ls="--")
                ax.set_ylim(0, 100)
                ax.legend(loc="upper left", fontsize=7)
                ax.set_ylabel("RSI", fontsize=8)
            elif key == "WR":
                hh = h.rolling(14).max()
                ll = lo.rolling(14).min()
                wr = -(hh - c) / (hh - ll).replace(0, 1e-9) * 100
                ax.plot(x, wr, color="#00897B", lw=1, label="WR14")
                ax.axhline(-80, color="#EF9A9A", lw=.7, ls="--")
                ax.axhline(-20, color="#A5D6A7", lw=.7, ls="--")
                ax.set_ylim(-105, 5)
                ax.legend(loc="upper left", fontsize=7)
                ax.set_ylabel("WR", fontsize=8)
            elif key == "OBV":
                sign = c.diff().apply(
                    lambda z: 1 if z > 0 else (-1 if z < 0 else 0))
                obv = (sign * v).cumsum()
                ax.plot(x, obv, color="#5E35B1", lw=1.1, label="OBV")
                ax.legend(loc="upper left", fontsize=7)
                ax.set_ylabel("OBV", fontsize=8)
            elif key == "CCI":
                tp = (h + lo + c) / 3
                ma = tp.rolling(14).mean()
                md = (tp - ma).abs().rolling(14).mean().replace(0, 1e-9)
                cci = (tp - ma) / (0.015 * md)
                ax.plot(x, cci, color="#EF6C00", lw=1, label="CCI14")
                ax.axhline(100, color="#B0BEC5", lw=.6, ls="--")
                ax.axhline(-100, color="#B0BEC5", lw=.6, ls="--")
                ax.legend(loc="upper left", fontsize=7)
                ax.set_ylabel("CCI", fontsize=8)
            elif key == "ATR":
                pc = c.shift(1)
                tr = pd.concat([h - lo, (h - pc).abs(),
                                (lo - pc).abs()], axis=1).max(axis=1)
                atr = tr.rolling(14).mean()
                ax.plot(x, atr, color="#6D4C41", lw=1.1, label="ATR14")
                ax.legend(loc="upper left", fontsize=7)
                ax.set_ylabel("ATR", fontsize=8)
            elif key == "DMI":
                up = h.diff()
                dn = -lo.diff()
                pdm = up.where((up > dn) & (up > 0), 0.0)
                ndm = dn.where((dn > up) & (dn > 0), 0.0)
                pc = c.shift(1)
                tr = pd.concat([h - lo, (h - pc).abs(),
                                (lo - pc).abs()], axis=1).max(axis=1)
                atr = tr.rolling(14).mean().replace(0, 1e-9)
                pdi = pdm.rolling(14).mean() / atr * 100
                ndi = ndm.rolling(14).mean() / atr * 100
                dx = ((pdi - ndi).abs()
                      / (pdi + ndi).replace(0, 1e-9) * 100)
                adx = dx.rolling(14).mean()
                ax.plot(x, pdi, color="#E53935", lw=1, label="+DI")
                ax.plot(x, ndi, color="#2E7D32", lw=1, label="-DI")
                ax.plot(x, adx, color="#1E88E5", lw=1, label="ADX")
                ax.legend(loc="upper left", fontsize=7, ncol=3)
                ax.set_ylabel("DMI", fontsize=8)
            elif key == "BIAS":
                for span, col in ((6, "#1E88E5"), (12, "#FB8C00"),
                                  (24, "#8E24AA")):
                    ma = c.rolling(span).mean()
                    ax.plot(x, (c - ma) / ma * 100, color=col, lw=1,
                            label=f"BIAS{span}")
                ax.axhline(0, color="#90A4AE", lw=.6)
                ax.legend(loc="upper left", fontsize=7, ncol=3)
                ax.set_ylabel("BIAS%", fontsize=8)
            ax.grid(alpha=0.2)

        def draw(code2, name2):
            d2 = _fetch_stock_df(code2, days=280)
            if d2 is None or len(d2) < 60:
                return
            state["code"], state["name"] = code2, name2
            d2 = d2.reset_index(drop=True).tail(150).reset_index(drop=True)
            h = d2["high"]
            lo = d2["low"]
            c = d2["close"]
            n = len(d2)
            x = np.arange(n)
            sel = [k for k, v in ind_vars.items() if v.get()]
            sub = [k for k in sel if k != "VOL"]
            ratios = [4.2] + ([1.1] if "VOL" in sel else []) + [1.5] * len(sub)
            fig.clear()
            gs = fig.add_gridspec(len(ratios), 1, height_ratios=ratios,
                                  hspace=0.06)
            ax = fig.add_subplot(gs[0])
            _cand(d2, ax)
            tenkan = (h.rolling(9).max() + lo.rolling(9).min()) / 2
            kijun = (h.rolling(26).max() + lo.rolling(26).min()) / 2
            # 先行带：原始值不做 shift，画图时整体 +26（此前 shift(26) 后又 x+26，
            # 等于前移 52 根，云带会多错位 26 根）
            sa = (tenkan + kijun) / 2
            sb = (h.rolling(52).max() + lo.rolling(52).min()) / 2
            # 迟行线：收盘价左移 26 根（此前 shift(-26) 后又 x-26，等于后移 52 根）
            chikou = c
            ax.plot(x, tenkan, color="#1E88E5", lw=1.1, label="转换线(9)")
            ax.plot(x, kijun, color="#8E24AA", lw=1.1, label="基准线(26)")
            if cloud_var.get():
                ax.plot(x + 26, sa, color="#43A047", lw=1.0, label="先行A")
                ax.plot(x + 26, sb, color="#EF6C00", lw=1.0, label="先行B")
                try:
                    ax.fill_between(x + 26, sa, sb, where=sa >= sb,
                                    color="#A5D6A7", alpha=0.35)
                    ax.fill_between(x + 26, sa, sb, where=sa < sb,
                                    color="#FFAB91", alpha=0.35)
                except Exception:
                    pass
            ax.plot(x - 26, chikou, color="#6D4C41", lw=1.0, ls="--",
                    label="迟行线")
            if boll_var.get():
                mid = c.rolling(20).mean()
                sd = c.rolling(20).std()
                ax.plot(x, mid, color="#F9A825", lw=1, label="BOLL中轨")
                ax.plot(x, mid + 2 * sd, color="#90CAF9", lw=.9,
                        label="上轨")
                ax.plot(x, mid - 2 * sd, color="#90CAF9", lw=.9,
                        label="下轨")
                ax.fill_between(x, mid - 2 * sd, mid + 2 * sd,
                                color="#BBDEFB", alpha=0.15)
            ax.set_xlim(-28, n + 28)
            ax.set_title(f"{name2}({code2}) · 一目均衡表 + 附图指标",
                         fontsize=11)
            ax.legend(loc="upper left", fontsize=7, ncol=5)
            ax.grid(alpha=0.25)
            ax.set_ylabel("价格", fontsize=9)
            row = 1
            axes_all = [ax]
            if "VOL" in sel:
                axv = fig.add_subplot(gs[row], sharex=ax)
                colorsv = ["#E53935" if d2["close"][i] >= d2["open"][i]
                           else "#2E7D32" for i in range(n)]
                axv.bar(x, d2["volume"].astype(float), color=colorsv,
                        width=0.7)
                axv.set_ylabel("成交量", fontsize=8)
                axv.grid(alpha=0.2)
                axes_all.append(axv)
                row += 1
            for k in sub:
                axi = fig.add_subplot(gs[row], sharex=ax)
                _draw_ind(k, d2, axi, x)
                axes_all.append(axi)
                row += 1
            step = max(1, n // 10)
            ticks = list(range(0, n, step))
            labs = [str(d2["date"][i])[:10] for i in ticks]
            last = axes_all[-1]
            last.set_xticks(ticks)
            last.set_xticklabels(labs, rotation=30, fontsize=8)
            for a2 in axes_all[:-1]:
                a2.set_xticks([])
            fig.tight_layout()
            canvas.draw_idle()

        def plt_rect(i, o, cl, col):
            from matplotlib.patches import Rectangle
            lo2, hi2 = min(o, cl), max(o, cl)
            if hi2 - lo2 < 0.001:
                hi2 = lo2 + 0.001
            return Rectangle((i - 0.34, lo2), 0.68, hi2 - lo2,
                             facecolor=col, edgecolor=col, alpha=0.9)

        def on_pick(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            i = sel[0]
            if i < len(rel):
                n2, c2 = rel[i]
                draw(c2, n2)
                win.title(f"📈 {n2} ({c2}) — 一目均衡图 · DEEPSEA")
                _load_detail(c2, n2, _theme_for(c2))

        lb.bind("<Double-Button-1>", on_pick)
        draw(code, name)
        _load_detail(code, name, theme)

    # ── AI 预判 ──
    def _ai_predict(self):
        d = self.sel_date
        rows = _active_themes(d, ahead_days=30)
        if not rows:
            messagebox.showinfo("无主题", "该日期附近没有命中的季节/事件主题")
            return
        lines = []
        for t, st, k in rows:
            lines.append(f"- {t['name']}（{_periods_note(t)}，{st}，"
                         f"历史上涨概率 {t['acc']}%，平均最大涨幅 +{t['avg']}%）："
                         f"{t['catalyst']}；代表股：" +
                         "、".join(f"{n}({c})" for n, c in t["stocks"][:6]))
        prompt = f"""你是 A 股事件驱动 / 季节性行情研究员。今天是 {d}。

以下是该日期附近处于【进行中或即将开启】的季节性主题与代表股：
{chr(10).join(lines)}

请输出 Markdown（开头用 emoji，条理清晰）：
1. 未来 1-2 个月最值得关注的 3 个主题（按确定性排序），说明催化、验证指标、时间节奏；
2. 每个主题下：龙头 / 中军 / 跟风候选（结合历史股性与题材纯度，标注名称+代码），并说明理由；
3. 现在处于窗口前 / 窗口中 / 窗口后的应对策略（提前埋伏、确认跟进、兑现离场）；
4. 今年与往年的不同之处（如有资料未提及请写“需核实”，不要编造）；
5. 近期可以验证的 3 个迹象（成交量、龙头强度、政策/事件日程）；
6. 风险提示：季节性失效、题材证伪、大盘系统性风险。

要求：结论精炼可执行，涉及个股必须给出代码；不确定的信息明确标注“需核实”。"""
        self.nb.select(3)
        self.ai_txt.delete("1.0", "end")
        self.ai_txt.insert("end", "⏳ AI 正在归纳...\n")
        self.ai_txt.insert("end", "（需要有效的 AI Key；若失败会提示原因）\n",
                           "muted")

        def worker():
            try:
                from ui.tab_wechat_vv import _call_ai_safe_vv
                res = _call_ai_safe_vv(prompt)
            except Exception as e:
                res = f"❌ AI 调用失败：{e}"
            self._q.put(lambda: self._show_ai(res))

        threading.Thread(target=worker, daemon=True).start()

    def _show_ai(self, text):
        self.ai_txt.delete("1.0", "end")
        self.ai_txt.insert("end", text or "（AI 无有效返回）")

    # ── 最大化 ──
    def _open_maximized(self):
        try:
            win = tk.Toplevel(self.root)
            win.title("📅 财经日历 — DEEPSEA")
            sw = win.winfo_screenwidth()
            sh = win.winfo_screenheight()
            win.geometry(f"{sw}x{sh - 40}+0+0")
            FinanceCalendarTab(win, win, app=self.app)
            win.lift()
        except Exception as e:
            print(f"[财经日历] 最大化失败: {e}", flush=True)


def build_finance_calendar_tab(parent, root, app=None):
    return FinanceCalendarTab(parent, root, app)


# ═══════════════════════════════════════════════════════════
#  供其它模块调用：财经日历命中标签 + 个股日历弹窗
# ═══════════════════════════════════════════════════════════
def calendar_matches(code: str, name: str = "") -> list:
    """返回该股票命中的财经日历主题列表"""
    code = str(code or "").strip()
    name = str(name or "").strip()
    out = []
    for t in THEMES:
        for n, c in t["stocks"]:
            if (code and c == code) or (name and n == name):
                out.append(t)
                break
    return out


def calendar_tag(code: str, name: str = "") -> str:
    """命中财经日历则返回 📅 标签, 否则空串"""
    return "📅" if calendar_matches(code, name) else ""


def open_kline_dialog(parent, code, name="", peers=None, subtitle=""):
    """通用一目均衡图弹窗(带附图指标), 左侧列关联个股

    供财经日历 / 大基金等模块复用。
    """
    from types import SimpleNamespace
    host = SimpleNamespace(root=parent, app=None)
    theme = {"name": subtitle or "关联个股", "start": "--", "end": "--",
             "avg": 0, "stocks": peers or [(name or code, code)]}
    return FinanceCalendarTab._open_ichimoku(host, code, name or code, theme)


def _window_dates(theme: dict, year: int):
    s = dt.date(year, int(theme["start"][:2]), int(theme["start"][3:]))
    e = dt.date(year, int(theme["end"][:2]), int(theme["end"][3:]))
    if e < s:
        e = dt.date(year + 1, e.month, e.day)
    return s, e


def _pct(a, b):
    try:
        if not a:
            return None
        return (b / a - 1) * 100
    except Exception:
        return None


def open_calendar_stock_dialog(parent, code, name="", theme=None):
    """财经日历个股弹窗: 主题 / 历史阶段涨跌幅 / 同主题个股"""
    name = name or code
    matches = calendar_matches(code, name)
    if theme and theme not in matches:
        matches.insert(0, theme)

    win = tk.Toplevel(parent)
    win.title(f"📅 财经日历 · {name}({code})")
    win.geometry("980x700")
    win.configure(bg="#F5F7FA")

    top = tk.Frame(win, bg="#0D47A1", height=40)
    top.pack(fill=tk.X)
    top.pack_propagate(False)
    tk.Label(top, text=f"📅 {name} ({code}) · 财经日历", bg="#0D47A1",
             fg="white", font=("", 13, "bold")).pack(side=tk.LEFT, padx=10)
    tk.Label(top, text="双击下方同主题个股可切换", bg="#0D47A1",
             fg="#BBDEFB", font=("", 9)).pack(side=tk.RIGHT, padx=10)

    info = tk.Frame(win, bg="white")
    info.pack(fill=tk.X, padx=8, pady=(8, 4))
    if matches:
        for t in matches[:3]:
            st = ("进行中" if _in_window(t, dt.date.today())
                  else f"{_days_to_window(t, dt.date.today())} 天后开启")
            tk.Label(info, text=f"{t['name']}", bg="#FFF3E0", fg="#E65100",
                     font=("", 11, "bold")).pack(anchor="w", padx=8, pady=(4, 0))
            tk.Label(info,
                     text=f"窗口 {_periods_note(t)}（{st}） · 历史上涨概率 "
                          f"{t['acc']}% · 平均最大涨幅 +{t['avg']}%\n"
                          f"催化：{t['catalyst']}",
                     bg="white", fg="#455A64", font=("", 10),
                     justify="left").pack(anchor="w", padx=16)
    else:
        tk.Label(info, text="该股暂未收录在财经日历知识库中（可按代码/名称扩充）",
                 bg="white", fg="#78909C", font=("", 10)).pack(
            anchor="w", padx=8, pady=8)

    tk.Label(win, text="📊 历史窗口阶段涨跌幅（近 6 年）", bg="#E8F5E9",
             fg="#1B5E20", font=("", 11, "bold"), anchor="w").pack(
        fill=tk.X, padx=8, pady=(6, 0))
    cols = ("year", "window", "ret", "max", "dd", "idx")
    tv = ttk.Treeview(win, columns=cols, show="headings", height=8)
    for c, t, w in (("year", "年份", 70), ("window", "窗口", 120),
                    ("ret", "窗口涨幅", 90), ("max", "窗口最大涨幅", 100),
                    ("dd", "窗口最大回撤", 100), ("idx", "上证同期", 90)):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="center")
    tv.tag_configure("up", foreground="#C62828")
    tv.tag_configure("down", foreground="#2E7D32")
    tv.pack(fill=tk.X, padx=8)
    tv.insert("", "end", values=("…", "正在拉取历史K线…", "", "", "", ""))

    tk.Label(win, text="👥 同主题相关个股", bg="#FFF3E0", fg="#E65100",
             font=("", 11, "bold"), anchor="w").pack(fill=tk.X, padx=8,
                                                     pady=(8, 0))
    lb = tk.Listbox(win, font=("", 10), activestyle="none",
                    selectbackground="#1565C0", selectforeground="white")
    lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 4))
    rel = []
    seen = set()
    for t in matches:
        for n, c in t["stocks"]:
            if c in seen:
                continue
            seen.add(c)
            rel.append((n, c, t["name"]))
    rel.sort(key=lambda x: x[0] == name, reverse=True)
    for n, c, tn in rel:
        mark = " ← 当前" if c == code else ""
        lb.insert("end", f"  {n}  {c}   [{tn}]{mark}")

    tk.Label(win, text="⚠ 历史统计基于知识库窗口归纳，仅供参考，不构成投资建议。",
             bg="#F5F7FA", fg="#78909C", font=("", 9)).pack(
        fill=tk.X, padx=10, pady=(0, 6))

    holder = {"rows": None, "err": None}

    def worker():
        try:
            df = _fetch_stock_df(code, days=1900)
            idx = _fetch_index_df(1900)
            if df is None or len(df) < 60:
                holder["err"] = "未取到足够历史K线"
                return
            df = df.copy()
            df["date"] = df["date"].astype(str).str[:10]
            imap = {}
            if idx is not None and len(idx) > 10:
                idx = idx.copy()
                idx["date"] = idx["date"].astype(str).str[:10]
                imap = dict(zip(idx["date"], idx["close"].astype(float)))
            today = dt.date.today()
            rows = []
            for t in (matches or []):
                for y in range(today.year - 5, today.year + 1):
                    s, e = _window_dates(t, y)
                    if s > today:
                        continue
                    sub = df[(df["date"] >= s.isoformat())
                             & (df["date"] <= e.isoformat())]
                    if len(sub) < 2:
                        continue
                    first = float(sub["close"].iloc[0])
                    last = float(sub["close"].iloc[-1])
                    mx = float(sub["high"].max())
                    mn = float(sub["low"].min())
                    ret = _pct(first, last)
                    mxp = _pct(first, mx)
                    ddp = _pct(mx, mn)
                    idates = [d for d in sub["date"]
                              if d in imap]
                    ip = None
                    if len(idates) >= 2:
                        ip = _pct(imap[idates[0]], imap[idates[-1]])
                    rows.append((str(y), f"{t['start']}~{t['end']}",
                                 ret, mxp, ddp, ip, t["name"]))
            holder["rows"] = rows
        except Exception as ex:
            holder["err"] = str(ex)

    def poll():
        if not win.winfo_exists():
            return
        if holder["err"]:
            for i in tv.get_children():
                tv.delete(i)
            tv.insert("", "end", values=("—", holder["err"], "", "", "", ""))
            return
        if holder["rows"] is None:
            win.after(250, poll)
            return
        for i in tv.get_children():
            tv.delete(i)
        if not holder["rows"]:
            tv.insert("", "end", values=("—", "该股未命中主题或无历史数据",
                                         "", "", "", ""))
            return
        for y, wd, ret, mxp, ddp, ip, tn in holder["rows"]:
            def f(v, sign=True):
                return "—" if v is None else f"{v:+.1f}%"
            tag = "up" if (ret or 0) >= 0 else "down"
            tv.insert("", "end", tags=(tag,), values=(
                y, wd, f(ret), f(mxp), f(ddp), f(ip)))

    threading.Thread(target=worker, daemon=True).start()
    win.after(250, poll)

    def _switch(_e=None):
        sel = lb.curselection()
        if not sel:
            return
        i = sel[0]
        if i < len(rel):
            n2, c2, _tn = rel[i]
            win.destroy()
            open_calendar_stock_dialog(parent, c2, n2)

    lb.bind("<Double-Button-1>", _switch)
    return win