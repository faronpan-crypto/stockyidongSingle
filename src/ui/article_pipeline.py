# -*- coding: utf-8 -*-
"""
✍️ 写文章 · 数据收集调度器 + AI 分析流水线
"""
import json, time, traceback
from datetime import datetime

FEATURES = {
    "emotion_cycle": {
        "label": "🌊 情绪周期阶段", "group": "📊 大盘",
        "desc": "当前情绪周期位置 (冰点/复苏/活跃/过热)", "weight": 5,
    },
    "breadth": {
        "label": "📈 涨跌家数", "group": "📊 大盘",
        "desc": "上涨/下跌/平盘家数 + 涨停/跌停统计", "weight": 5,
    },
    "northbound": {
        "label": "💰 北向资金净流入", "group": "📊 大盘",
        "desc": "今日北向资金净流入 (亿元)", "weight": 4,
    },
    "etf_climate_60": {
        "label": "🌤️ETF-60Min 气候", "group": "📊 大盘",
        "desc": "58 只 ETF+指数 60min MACD 红/绿", "weight": 3,
    },
    "etf_climate_15": {
        "label": "🌤️ETF-15Min 气候", "group": "📊 大盘",
        "desc": "58 只 ETF+指数 15min MACD 红/绿", "weight": 3,
    },
    "limit_stats": {
        "label": "🔥 涨停/跌停统计", "group": "📊 大盘",
        "desc": "涨停数/连板最高板数", "weight": 4,
    },
    "sector_rise": {
        "label": "🏷️ 板块涨跌 Top10", "group": "📊 大盘",
        "desc": "领涨/领跌各 5 个板块", "weight": 3,
    },
    "stock_pool_climate_60": {
        "label": "💼自持股-60Min MACD", "group": "📈 个股",
        "desc": "自持股池 60min MACD 红/绿", "weight": 3,
    },
    "stock_pool_climate_15": {
        "label": "💼自持股-15Min MACD", "group": "📈 个股",
        "desc": "自持股池 15min MACD 红/绿", "weight": 3,
    },
}

CACHE_FILE = "/tmp/article_pipeline_cache.json"


def _collect_emotion_cycle():
    try:
        import sqlite3, os
        for db in ["/Users/faronpan/Agent/stockyidong_project/data/emotion_history.db",
                   "/Users/faronpan/Agent/stockyidong_project/data/stock_analysis.db"]:
            if os.path.exists(db):
                conn = sqlite3.connect(db)
                cur = conn.cursor()
                cur.execute("SELECT * FROM emotion_history ORDER BY date DESC LIMIT 1")
                row = cur.fetchone()
                if row:
                    cols = [d[0] for d in cur.description]
                    d = dict(zip(cols, row)); conn.close()
                    return {"ok": True, "date": d.get("date",""),
                            "cycle": d.get("cycle","?"), "phase": d.get("phase",""),
                            "narrative": f"情绪周期: {d.get('cycle','?')} | {d.get('phase','')}"}
                conn.close()
    except Exception as e: pass
    return {"ok": False, "narrative": f"情绪周期数据未找到: {str(e)[:30]}"}


def _collect_breadth():
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        up = int((df['涨跌幅'] > 0).sum())
        down = int((df['涨跌幅'] < 0).sum())
        flat = int((df['涨跌幅'] == 0).sum())
        limit_up = int((df['涨跌幅'] >= 9.9).sum())
        limit_dn = int((df['涨跌幅'] <= -9.9).sum())
        return {"ok": True, "up": up, "down": down, "flat": flat,
                "limit_up": limit_up, "limit_dn": limit_dn,
                "narrative": f"📈涨{up} / 📉跌{down} / ➡️平{flat} | 🔥涨停{limit_up} 💥跌停{limit_dn}"}
    except Exception as e:
        return {"ok": False, "narrative": f"涨跌家数失败: {str(e)[:40]}"}


def _collect_northbound():
    try:
        import akshare as ak
        df = ak.stock_hsgt_north_net_flow_in(indicator="今日")
        if df is not None and len(df) > 0:
            val = float(df.iloc[-1].iloc[1])
            return {"ok": True, "net_flow_yi": val,
                    "narrative": f"💰 北向资金净流入: {val:+.2f} 亿元"}
    except Exception as e: pass
    return {"ok": False, "narrative": f"北向资金不可用: {str(e)[:30]}"}


def _collect_etf_climate(scale=60):
    try:
        import sys, os
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from dialog_market_climate import INDEX_LIST, ETF_LIST, _analyze_60min, _analyze_15min
        analyzer = _analyze_60min if scale == 60 else _analyze_15min
        pool = list(INDEX_LIST) + list(ETF_LIST)
        results = []
        for kind, code, prefix, name in pool:
            try: results.append(analyzer(code, prefix, name))
            except Exception: continue
        ok = [r for r in results if r.get("ok")]
        red = sum(1 for r in ok if r["dif_pos"])
        green = len(ok) - red
        if red > green: mood = "🔴 做多气候"
        elif green > red: mood = "🟢 空方主导"
        else: mood = "🟡 多空均衡"
        leaders = [r["name"] for r in sorted(ok, key=lambda x: x["bar"], reverse=True)[:3]]
        laggards = [r["name"] for r in sorted(ok, key=lambda x: x["bar"])[:3]]
        return {"ok": True, "scale": scale, "total": len(ok), "red": red, "green": green,
                "mood": mood, "leaders": leaders, "laggards": laggards,
                "narrative": f"🌤️ETF-{scale}Min: 红{red}/绿{green} → {mood}"}
    except Exception as e:
        return {"ok": False, "narrative": f"ETF-{scale}Min 失败: {str(e)[:40]}"}


def _collect_stock_pool_climate(scale=60, max_stocks=100):
    try:
        import sys, os, json as _j, re
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from dialog_market_climate import _analyze_60min, _analyze_15min
        analyzer = _analyze_60min if scale == 60 else _analyze_15min
        cfg = _j.load(open("src/config/ai_config.json"))
        stocks, seen = [], set()
        for key in ["holding_stocks", "holding_stocks_2"]:
            for item in cfg.get(key, [])[:50]:
                if not isinstance(item, dict): continue
                cd = str(item.get("stock_code", ""))
                nm = str(item.get("stock_name", ""))
                m = re.search(r"(\d{6})", cd)
                if not m or cd in seen: continue
                seen.add(cd); stocks.append((m.group(1), nm))
                if len(stocks) >= max_stocks: break
            if len(stocks) >= max_stocks: break
        results = []
        for code, name in stocks:
            prefix = "sh" if code.startswith(("6","9")) else "sz"
            try: results.append(analyzer(code, prefix, name))
            except Exception: continue
        ok = [r for r in results if r.get("ok")]
        red = sum(1 for r in ok if r["dif_pos"])
        green = len(ok) - red
        mood = "🔴做多" if red > green else "🟢做空" if green > red else "🟡均衡"
        leaders = [r["name"] for r in sorted(ok, key=lambda x: x["bar"], reverse=True)[:5]]
        laggards = [r["name"] for r in sorted(ok, key=lambda x: x["bar"])[:5]]
        return {"ok": True, "scale": scale, "total": len(ok), "red": red, "green": green,
                "mood": mood, "leaders": leaders, "laggards": laggards,
                "narrative": f"💼自持股-{scale}Min: 红{red}/绿{green} → {mood} | 领涨: {', '.join(leaders[:3])}"}
    except Exception as e:
        return {"ok": False, "narrative": f"自持股-{scale}Min 失败: {str(e)[:40]}"}


def _collect_limit_stats():
    try:
        import akshare as ak
        df = ak.stock_zt_pool_em(date=datetime.now().strftime("%Y%m%d"))
        zt_count = len(df) if df is not None else 0
        zt_fz = int(df["连板数"].max()) if df is not None and len(df) > 0 and "连板数" in df.columns else 0
        return {"ok": True, "limit_up": zt_count, "max_board": zt_fz,
                "narrative": f"🔥 今日涨停 {zt_count} 只, 最高 {zt_fz} 板"}
    except Exception as e:
        return {"ok": False, "narrative": f"涨停统计不可用: {str(e)[:30]}"}


def _collect_sector_rise():
    try:
        import akshare as ak
        df = ak.stock_board_industry_name_em()
        if df is not None and len(df) > 0 and "涨跌幅" in df.columns:
            top5 = df.nlargest(5, "涨跌幅")[["板块名称", "涨跌幅"]].to_dict("records")
            bot5 = df.nsmallest(5, "涨跌幅")[["板块名称", "涨跌幅"]].to_dict("records")
            top5_str = ", ".join([f"{r['板块名称']}({r['涨跌幅']:+.1f}%)" for r in top5])
            return {"ok": True, "top5": top5, "bot5": bot5,
                    "narrative": f"🏷️ 领涨: {top5_str}"}
    except Exception as e: pass
    return {"ok": False, "narrative": f"板块数据不可用"}


COLLECTORS = {
    "emotion_cycle": _collect_emotion_cycle,
    "breadth": _collect_breadth,
    "northbound": _collect_northbound,
    "etf_climate_60": lambda: _collect_etf_climate(60),
    "etf_climate_15": lambda: _collect_etf_climate(15),
    "limit_stats": _collect_limit_stats,
    "sector_rise": _collect_sector_rise,
    "stock_pool_climate_60": lambda: _collect_stock_pool_climate(60),
    "stock_pool_climate_15": lambda: _collect_stock_pool_climate(15),
}


class ArticlePipeline:
    def __init__(self, selected_keys=None, progress_cb=None):
        self.selected = selected_keys or list(FEATURES.keys())
        self.progress_cb = progress_cb
        self.results = {}
        self.t0 = time.time()

    def _log(self, msg):
        if self.progress_cb: self.progress_cb(msg)
        print(f"[Pipeline] {msg}", flush=True)

    def collect(self):
        self._log(f"🚀 开始收集 {len(self.selected)} 项功能数据...")
        for key in self.selected:
            if key not in COLLECTORS: continue
            label = FEATURES[key]["label"]
            self._log(f"  ⏳ 收集 {label}...")
            try: self.results[key] = COLLECTORS[key]()
            except Exception as e:
                self.results[key] = {"ok": False, "narrative": f"{label} 异常: {str(e)[:40]}"}
            time.sleep(0.1)
        _elapsed = time.time() - self.t0
        ok_n = sum(1 for r in self.results.values() if r.get("ok"))
        self._log(f"✅ 收集完成: ok={ok_n}/{len(self.selected)} 耗时={_elapsed:.1f}s")
        self.save_cache()
        return self.results

    def save_cache(self):
        try:
            out = {"timestamp": datetime.now().isoformat(),
                   "elapsed": time.time() - self.t0, "results": self.results}
            with open(CACHE_FILE, "w") as f:
                json.dump(out, f, ensure_ascii=False, indent=2, default=str)
            self._log(f"💾 缓存已存: {CACHE_FILE}")
        except Exception as e:
            self._log(f"⚠️ 缓存失败: {e}")

    def load_cache(self):
        try:
            with open(CACHE_FILE) as f: return json.load(f)
        except Exception: return None

    def build_narrative(self):
        lines = [f"# 📊 A股多维度数据报告  ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})\n"]
        for key, r in self.results.items():
            feat = FEATURES.get(key, {"label": key, "group": "其他"})
            lines.append(f"## {feat['group']} · {feat['label']}")
            if r.get("ok"):
                lines.append(r.get("narrative", str(r)))
                for k, v in r.items():
                    if k not in ("ok", "narrative"): lines.append(f"  {k}: {v}")
            else:
                lines.append(f"⚠️ 不可用: {r.get('error', r.get('narrative',''))}")
            lines.append("")
        return "\n".join(lines)

    def build_prompt(self, narrative, style="客观犀利", topic="今日市场综述"):
        return f"""你是资深 A 股分析师 (陈兆文级别)。请基于以下数据, 写一篇"{topic}"。

要求:
1. 结构清晰: 先大盘 → 再板块 → 最后个股 (自持股池)
2. 观点明确: 看多/看空/震荡, 用数据支撑
3. 指出矛盾点 (例如 60min 看多但 15min 看跌)
4. 风格: {style}
5. 给出明日操作建议 (仓位比例 + 观察点)

═══════════════════════════════════
{narrative}
═══════════════════════════════════

请开始写作:"""


if __name__ == "__main__":
    ap = ArticlePipeline(selected_keys=["breadth", "etf_climate_60", "etf_climate_15"], progress_cb=print)
    data = ap.collect()
    print("\n=== 叙述文本 ===")
    print(ap.build_narrative()[:800])
