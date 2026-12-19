# -*- coding: utf-8 -*-
"""🌦 A股情绪气候控件

把 A 股情绪周期 → 气候：
  乐观：晴 / 晚霞 / 多云 / 微风
  分歧：大风
  退潮：小雨 → 中雨 → 大雨
  冰点：雷暴 / 枝状闪电 / 龙卷风 / 暴雪

情绪指数、涨跌家数、宽广度、量能增减共同决定强度。
配置：“常开 / 常关 / 临时开”按弹窗保存，供见盘、指数日走势、
一目均衡、ENE、Martin 等弹窗自动调用。
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from ui.climate import (KINDS, KIND_ORDER, MUSIC, ClimateAudio,
                        ClimateOverlay, climate_summary, load_climate,
                        music_key_for)

_CFG = os.path.join(os.path.expanduser("~"), ".stockyidong_emotion_climate.json")
_STATE = os.path.join(os.path.expanduser("~"), ".stockyidong_emotion_state.json")
_MAP = os.path.join(os.path.expanduser("~"), ".stockyidong_emotion_mapping.json")
_LAST = os.path.join(os.path.expanduser("~"), ".stockyidong_emotion_last.json")


def save_last_metrics(m: dict) -> None:
    """记录最近一次情绪指标，供下次打开时秒出画面。"""
    try:
        with open(_LAST, "w", encoding="utf-8") as f:
            json.dump({k: m.get(k) for k in (
                "score", "step", "up", "down", "breadth", "vol",
                "vol_label", "median", "limit_up", "limit_dn", "ok")},
                f, ensure_ascii=False)
    except Exception:
        pass


def load_last_metrics() -> dict:
    try:
        with open(_LAST, encoding="utf-8") as f:
            d = json.load(f)
        if d and d.get("score") is not None:
            return d
    except Exception:
        pass
    return {}

DIALOG_KEYS = ("见盘", "指数日走势", "一目均衡", "ENE", "Martin")
MODES = ("常开", "常关", "临时开")

# 情绪严重度阶梯：情绪越差越往后
LADDER = [
    (0, "夏", "festival", "过年鞭炮", 70, "狂欢 · 过年鞭炮"),
    (1, "夏", "beach", "热带海滩", 45, "乐观 · 海滩度假"),
    (2, "春", "clear", "晴", 25, "乐观 · 晴朗"),
    (3, "春", "clear", "多云", 35, "偏乐观 · 多云"),
    (4, "春", "wind", "微风", 40, "中性偏暖 · 微风"),
    (5, "秋", "wind", "大风", 55, "转弱 · 大风"),
    (6, "秋", "rain", "小雨", 55, "退潮 · 小雨"),
    (7, "秋", "rain", "中雨", 65, "退潮 · 中雨"),
    (8, "秋", "rain", "大雨", 75, "低迷 · 大雨"),
    (9, "夏", "thunder", "雷暴", 80, "冰点 · 雷暴"),
    (10, "夏", "lightning", "枝状闪电", 88, "极弱 · 闪电雷击"),
    (11, "夏", "wind", "龙卷风", 92, "恐慌 · 龙卷风"),
    (12, "冬", "snow", "暴雪", 90, "冰封 · 暴雪"),
]

LOWS = [80, 66, 58, 50, 44, 37, 30, 24, 18, 13, 8, 4, 0]

# 配乐中文名
MUSIC_NAMES = {
    "storm": "命运交响曲 · 狂风骤雨",
    "moscow": "莫斯科郊外的晚上 · 舒缓",
    "clair": "月光 · 静谧",
    "spring": "春 · 明媚",
    "jingle": "铃儿响叮当 · 雪夜",
    "lullaby": "摇篮曲 · 安眠",
    "nocturne": "夜曲 · 夜色",
    "festive": "喜庆 · 节庆",
}


def default_mapping() -> list:
    """系统初始化对应表：情绪等级 → 季节/天气/变体/强度/配乐（自动生成）"""
    rows = []
    for (_, season, weather, variant, intensity, label), lo in zip(
            LADDER, LOWS):
        cfg = {"weather": weather, "variant": {weather: variant},
               "intensity": intensity}
        rows.append({"lo": lo, "season": season, "weather": weather,
                     "variant": variant, "intensity": intensity,
                     "music": music_key_for(cfg), "label": label})
    return rows


def load_mapping() -> list:
    """读取人工对应表；无文件/异常时回退到系统自动生成的初始表。"""
    try:
        with open(_MAP, encoding="utf-8") as f:
            data = json.load(f)
        rows = data.get("rows")
        out = []
        for r in rows or []:
            w = r.get("weather")
            if w not in KINDS:
                continue
            vs = KINDS[w][1]
            v = r.get("variant")
            out.append({"lo": float(r.get("lo", 0)),
                        "season": r.get("season", "春"),
                        "weather": w, "variant": v if v in vs else vs[0],
                        "intensity": max(10, min(100, int(
                            r.get("intensity", 60)))),
                        "music": r.get("music") or "自动",
                        "label": str(r.get("label") or "")})
        if len(out) == len(LOWS):
            out.sort(key=lambda x: x["lo"], reverse=True)
            return out
    except Exception:
        pass
    return default_mapping()


def save_mapping(rows: list) -> None:
    try:
        with open(_MAP, "w", encoding="utf-8") as f:
            json.dump({"rows": rows}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[情绪气候] 保存对应表失败: {e}", flush=True)


# ═════════════════════ 配置 ═════════════════════
def load_modes() -> dict:
    out = {k: "常关" for k in DIALOG_KEYS}
    try:
        with open(_CFG, encoding="utf-8") as f:
            data = json.load(f)
        for k in DIALOG_KEYS:
            v = data.get(k)
            if v in MODES:
                out[k] = v
        if data.get("default") in MODES:
            out["default"] = data["default"]
    except Exception:
        pass
    return out


def save_modes(modes: dict) -> None:
    try:
        with open(_CFG, "w", encoding="utf-8") as f:
            json.dump(modes, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[情绪气候] 保存设置失败: {e}", flush=True)


def get_mode(key: str) -> str:
    m = load_modes()
    return m.get(key) or m.get("default", "常关")


# ═════════════════════ 情绪数据 ═════════════════════
def _load_state() -> dict:
    try:
        with open(_STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(st: dict) -> None:
    try:
        with open(_STATE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
    except Exception:
        pass


def _emotion_step(score: float) -> str:
    if score < 25:
        return "① 冰点"
    if score < 40:
        return "② 退潮末期"
    if score < 55:
        return "③ 分歧"
    if score < 70:
        return "④ 修复/发酵"
    if score < 85:
        return "⑤ 高潮"
    return "⑥ 过热"


def _vol_trend(amt_yi: float, st: dict) -> tuple:
    """量能增减：今日估算全天额 vs 最近一个交易日全天额。"""
    try:
        import datetime as dt
        today = dt.date.today().isoformat()
        hist = st.get("amt_hist") or {}
        now = dt.datetime.now()
        mins = max(1, (now.hour * 60 + now.minute) - (9 * 60 + 30))
        frac = min(1.0, max(0.15, mins / 240.0))
        est = amt_yi / frac if amt_yi > 0 else 0.0
        prev_val = 0.0
        for d in sorted(hist):
            if d < today:
                prev_val = float(hist[d])
        hist[today] = round(max(float(hist.get(today, 0) or 0), est), 1)
        st["amt_hist"] = {k: hist[k] for k in sorted(hist)[-10:]}
        if prev_val <= 0 or est <= 0:
            return 1.0, "量能—"
        ratio = max(0.3, min(2.5, est / prev_val))
        label = "放量" if ratio > 1.15 else ("缩量" if ratio < 0.85 else "平量")
        return ratio, label
    except Exception:
        return 1.0, "量能—"


def fetch_metrics(force: bool = False) -> dict:
    """获取情绪指标：优先本地 CACHE，回退实时抓取并有 120 秒缓存。"""
    st = _load_state()
    if not force and st.get("ts") and time.time() - st["ts"] < 120:
        return st["metrics"]
    # 1) 本地情绪 Tab 缓存
    try:
        from ui.tab_emotion import CACHE as EC
        b = EC.get("breadth")
        if b and (not st.get("metrics") or
                  abs(st["metrics"].get("score", -1) - b["score"]) > 0.01):
            m = _metrics_from_breadth(b, st)
            _save_state({"ts": time.time(), "metrics": m,
                         "amt_hist": st.get("amt_hist")})
            return m
        if b:
            return st["metrics"]
    except Exception:
        pass
    # 2) 实时抓取
    try:
        import akshare as ak
        spot = ak.stock_zh_a_spot()
        pct = spot["涨跌幅"].astype(float)
        up = int((pct > 0).sum())
        dn = int((pct < 0).sum())
        total = max(1, len(pct))
        lu = int((pct >= 9.8).sum())
        ld = int((pct <= -9.8).sum())
        amt = float(spot["成交额"].map(
            lambda v: float(v) / 1e8 if not isinstance(v, str)
            else (float(v[:-1]) if v.endswith("亿") else float(v[:-1]) / 1e4)
        ).sum()) if "成交额" in spot.columns else 0.0
        b = {"up": up, "down": dn, "total": total, "limit_up": lu,
             "limit_dn": ld, "amt": amt, "median": float(pct.median()),
             "strong": int((pct >= 5).sum()), "weak": int((pct <= -5).sum())}
        m = _metrics_from_breadth(b, st)
        _save_state({"ts": time.time(), "metrics": m,
                     "amt_hist": st.get("amt_hist")})
        return m
    except Exception as e:
        print(f"[情绪气候] 抓取失败: {e}", flush=True)
    if st.get("metrics"):
        return st["metrics"]
    return {"score": 50.0, "step": "③ 分歧", "up": 0, "down": 0,
            "breadth": 50.0, "vol": 1.0, "vol_label": "量能—",
            "median": 0.0, "limit_up": 0, "limit_dn": 0, "ok": False}


def _metrics_from_breadth(b: dict, st: dict | None = None) -> dict:
    up, dn = int(b.get("up", 0)), int(b.get("down", 0))
    total = max(1, int(b.get("total", up + dn + 1)))
    lu, ld = int(b.get("limit_up", 0)), int(b.get("limit_dn", 0))
    score = 50 + (up / total - 0.5) * 80
    score += min(15.0, lu / 2.0) - min(15.0, ld)
    score = max(0.0, min(100.0, score))
    vol, vol_label = _vol_trend(float(b.get("amt", 0) or 0), st or {})
    return {"score": round(score, 1), "step": _emotion_step(score),
            "up": up, "down": dn,
            "breadth": round(up / total * 100, 1),
            "vol": round(vol, 2), "vol_label": vol_label,
            "median": b.get("median", 0.0),
            "limit_up": lu, "limit_dn": ld, "ok": True}


# ═════════════════════ 映射 ═════════════════════
def map_climate(m: dict) -> dict:
    """情绪指标 → 气候配置。"""
    score = float(m.get("score", 50))
    breadth = float(m.get("breadth", 50))
    vol = float(m.get("vol", 1.0))
    if score >= 80:
        idx = 0
    elif score >= 66:
        idx = 1
    elif score >= 58:
        idx = 2
    elif score >= 50:
        idx = 3
    elif score >= 44:
        idx = 4
    elif score >= 37:
        idx = 5
    elif score >= 30:
        idx = 6
    elif score >= 24:
        idx = 7
    elif score >= 18:
        idx = 8
    elif score >= 13:
        idx = 9
    elif score >= 8:
        idx = 10
    elif score >= 4:
        idx = 11
    else:
        idx = 12
    if breadth < 30:
        idx += 1
    elif breadth > 65:
        idx -= 1
    if score < 55:
        if vol > 1.15:
            idx += 1                 # 放量下跌 → 更恶劣
        elif vol < 0.8:
            idx -= 1                 # 缩量阴跌 → 稍缓
    idx = max(0, min(len(LOWS) - 1, idx))
    rows = load_mapping()
    row = rows[min(idx, len(rows) - 1)]
    weather = row["weather"]
    variant = row["variant"]
    cfg = {"season": row["season"], "weather": weather,
           "intensity": int(row["intensity"]),
           "variant": {k: v[1][0] for k, v in KINDS.items()},
           "sound": True, "music": row.get("music") != "关闭"}
    cfg["variant"][weather] = variant
    mus = row.get("music") or "自动"
    if mus not in ("自动", "关闭"):
        cfg["music_key"] = mus
    cfg["label"] = KINDS[weather][0]
    cfg["note"] = row.get("label") or ""
    # 人物入景：沿用气候系统弹窗里保存的人物设置
    try:
        _cc = load_climate()
        cfg["persona"] = _cc.get("persona", "off")
        cfg["persona_img"] = _cc.get("persona_img", "")
    except Exception:
        cfg["persona"] = "off"
        cfg["persona_img"] = ""
    cfg["severity"] = idx
    cfg["summary"] = climate_summary(cfg)
    return cfg


def metrics_text(m: dict) -> str:
    return (f"{m.get('step', '—')}　情绪分 {m.get('score', 0):.0f}　"
            f"涨 {m.get('up', 0)} / 跌 {m.get('down', 0)}　"
            f"广度 {m.get('breadth', 0):.0f}%　"
            f"{m.get('vol_label', '量能—')} ×{m.get('vol', 1.0):.2f}　"
            f"涨停 {m.get('limit_up', 0)} / 跌停 {m.get('limit_dn', 0)}")


# ═════════════════════ 控件窗口 ═════════════════════
class EmotionClimatePanel:
    _instance = None

    def __init__(self, parent, on_close=None):
        self.parent = parent
        self.on_close = on_close
        self.win = tk.Toplevel(parent)
        self.win.title("🌦 A股情绪气候 — 情绪周期 × 天气")
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.geometry("1400x900")
        self.win.configure(bg="#0b1220")
        self.metrics = None
        self.cfg = None
        self.audio = ClimateAudio()
        self._auto_job = None
        self._closed = False
        self._build()
        self._show_cached()          # 先用上次数据/默认配置出画面，不自动联网

    # ── UI ──
    def _build(self):
        bar = tk.Frame(self.win, bg="#132033")
        bar.pack(fill=tk.X)
        self.lbl_title = tk.Label(
            bar, text="🌦 A股情绪气候", bg="#132033", fg="#ffd54f",
            font=("", 16, "bold"))
        self.lbl_title.pack(side=tk.LEFT, padx=10, pady=6)
        self.lbl_climate = tk.Label(
            bar, text="", bg="#132033", fg="#4fc3f7", font=("", 13, "bold"))
        self.lbl_climate.pack(side=tk.LEFT, padx=8)

        tk.Button(bar, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=self.close).pack(side=tk.RIGHT, padx=6)
        tk.Button(bar, text="⚙ 集成设置", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=self._settings).pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="🗺 对应表", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=self._mapping).pack(side=tk.RIGHT, padx=4)
        self.btn_rec = tk.Button(
            bar, text="🎬 录制", bg="#8E24AA", fg="white", relief=tk.FLAT,
            font=("", 11, "bold"), command=self._toggle_record)
        self.btn_rec.pack(side=tk.RIGHT, padx=4)
        self.btn_sticker = tk.Button(
            bar, text="💟 表情", bg="#D81B60", fg="white", relief=tk.FLAT,
            font=("", 11, "bold"), command=self._save_sticker)
        self.btn_sticker.pack(side=tk.RIGHT, padx=4)
        self.btn_rec_opt = tk.Button(
            bar, text="⚙", bg="#37474F", fg="white", relief=tk.FLAT,
            font=("", 11, "bold"), command=self._rec_options)
        self.btn_rec_opt.pack(side=tk.RIGHT, padx=2)
        self.btn_full = tk.Button(
            bar, text="🖥 全屏", bg="#37474F", fg="white", relief=tk.FLAT,
            font=("", 11, "bold"), command=self._toggle_full)
        self.btn_full.pack(side=tk.RIGHT, padx=4)
        self.btn_sound = tk.Button(
            bar, text="🔊 声音", bg="#2E7D32", fg="white", relief=tk.FLAT,
            font=("", 11, "bold"), command=self._toggle_sound)
        self.btn_sound.pack(side=tk.RIGHT, padx=4)
        self.btn_music = tk.Button(
            bar, text="🎵 配乐", bg="#2E7D32", fg="white", relief=tk.FLAT,
            font=("", 11, "bold"), command=self._toggle_music)
        self.btn_music.pack(side=tk.RIGHT, padx=4)
        tk.Button(bar, text="📥 读取", bg="#1f6feb", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=lambda: self.refresh(force=True)).pack(
            side=tk.RIGHT, padx=4)
        self._rec_stop = None
        self._rec_thread = None
        self._rec_path = None
        self._recording = False
        self._rec_opts = None

        self.lbl_metrics = tk.Label(
            self.win, text="正在读取情绪数据…", bg="#0b1220", fg="#cfd8dc",
            font=("", 14, "bold"), anchor="w")
        self.lbl_metrics.pack(fill=tk.X, padx=12, pady=(8, 2))
        self.lbl_hint = tk.Label(
            self.win, text="", bg="#0b1220", fg="#8b949e",
            font=("", 11), anchor="w", justify=tk.LEFT)
        self.lbl_hint.pack(fill=tk.X, padx=12)

        self.canvas = tk.Canvas(self.win, bg="#0b1220",
                                highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.overlay = ClimateOverlay(self.canvas, {}, self.audio)
        self.overlay.start()
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.canvas.bind("<Double-1>", lambda e: self._toggle_full())
        self.win.bind("<Escape>", lambda e: self._exit_full())

    def _exit_full(self):
        if not getattr(self, "_is_full", False):
            return
        try:
            self.win.attributes("-fullscreen", False)
        except Exception:
            pass
        self._is_full = False
        self.btn_full.config(text="🖥 全屏")

    # ── 数据 ──
    def _show_cached(self):
        """打开即出画面：优先上次情绪快照，否则用默认 50 分档。"""
        m = load_last_metrics()
        if m:
            try:
                self._apply(m)
                self.lbl_metrics.config(
                    text=metrics_text(m) + "　⏸ 上次数据")
                self.lbl_hint.config(
                    text="画面已先行显示上次数据，"
                         "点「📥 读取」按最新行情更新")
                return
            except Exception:
                pass
        try:
            self._apply({"score": 50, "breadth": 50, "vol": 1.0,
                         "step": "分歧", "up": 0, "down": 0,
                         "limit_up": 0, "limit_dn": 0, "ok": True,
                         "median": 0.0, "vol_label": "量能—"})
            self.lbl_metrics.config(text="尚未读取情绪数据（默认 50 分档）")
            self.lbl_hint.config(text="点「📥 读取」获取最新情绪并生成气候")
        except Exception:
            pass

    def refresh(self, force=False):
        self.lbl_metrics.config(text="正在读取情绪数据…（当前画面可继续观看）")
        self.lbl_hint.config(text="")
        self._q = queue.Queue()

        def worker():
            try:
                self._q.put(fetch_metrics(force))
            except Exception as e:
                print(f"[情绪气候] 取数异常: {e}", flush=True)

        threading.Thread(target=worker, daemon=True).start()
        self._poll_results()
        if self._auto_job is None:
            self._schedule_auto()

    def _poll_results(self):
        if self._closed:
            return
        try:
            while True:
                m = self._q.get_nowait()
                self._apply(m)
        except queue.Empty:
            pass
        except Exception:
            pass
        if not self._closed:
            self.win.after(120, self._poll_results)

    def _apply(self, m):
        if self._closed:
            return
        self.metrics = m
        if m.get("up", 0) or m.get("down", 0):
            save_last_metrics(m)      # 供下次打开秒出画面
        cfg = map_climate(m)
        self.cfg = cfg
        self.overlay.configure(cfg)
        self.lbl_metrics.config(text=metrics_text(m))
        self.lbl_climate.config(
            text=f"→ {cfg['label']} · {cfg['season']}季 · "
                 f"{cfg['variant'].get(cfg['weather'], '')}"
                 + (f"（{cfg['note']}）" if cfg.get("note") else ""))
        basis = []
        if not m.get("ok", True):
            basis.append("⚠ 实时数据不可用，使用最近快照")
        basis.append(f"情绪分 {m.get('score', 0):.0f} 决定基础等级，"
                     f"广度 {m.get('breadth', 0):.0f}% 与量能"
                     f"×{m.get('vol', 1):.2f} 调整强度")
        if cfg["severity"] >= 8:
            basis.append("⚠ 极端情绪：雷击/暴雪级风险，控制仓位、避免追高")
        self.lbl_hint.config(text="；".join(basis))
        if cfg["variant"].get(cfg["weather"], "") in (
                "雷暴", "枝状闪电", "龙卷风", "暴雨"):
            self.lbl_title.config(fg="#ff5252")
        else:
            self.lbl_title.config(fg="#ffd54f")
        # 尊重「气候设置」里的 🔊 环境音 / 🎵 配乐 开关：
        # 两个都关掉时不要重启任何声音（否则关掉后每次刷新又会响）
        if self.audio.enabled and (cfg.get("sound", True)
                                   or cfg.get("music", True)):
            self.audio.start(cfg)
        else:
            self.audio.stop()

    def _toggle_sound(self):
        self.audio.enabled = not self.audio.enabled
        if self.audio.enabled:
            self.btn_sound.config(text="🔊 声音", bg="#2E7D32")
            if self.cfg:
                self.audio.start(self.cfg)
        else:
            self.btn_sound.config(text="🔇 已静音", bg="#455A64")
            self.audio.stop()

    def _toggle_music(self):
        self.audio.music_on = not getattr(self.audio, "music_on", True)
        if self.audio.music_on:
            self.btn_music.config(text="🎵 配乐", bg="#2E7D32")
            if self.cfg and self.audio.enabled:
                self.audio.start_music(self.cfg)
        else:
            self.btn_music.config(text="🎵 关", bg="#455A64")
            self.audio.stop_music()

    # ── 全屏 ──
    def _toggle_full(self):
        self._is_full = not getattr(self, "_is_full", False)
        try:
            self.win.attributes("-fullscreen", self._is_full)
        except Exception:
            try:
                self.win.state("zoomed" if self._is_full else "normal")
            except Exception:
                pass
        self.btn_full.config(text="🗗 退出全屏" if self._is_full else "🖥 全屏")

    # ── 录制 ──
    def _save_sticker(self):
        """把当前气候画面保存为微信表情（GIF/PNG/MP4）。"""
        if self._recording:
            self.lbl_hint.config(text="⚠ 正在录像，请先停止录制")
            return
        try:
            from ui.wx_sticker import open_sticker_dialog
            geo = (self.canvas.winfo_rootx(), self.canvas.winfo_rooty(),
                   self.canvas.winfo_width(), self.canvas.winfo_height(),
                   self.win.winfo_screenwidth(),
                   self.win.winfo_screenheight())
            open_sticker_dialog(self.win, geo, "情绪气候表情",
                                pos_fn=self.overlay.persona_pos)
        except Exception as e:
            self.lbl_hint.config(text=f"⚠ 表情保存失败：{e}")

    def _toggle_record(self):
        if self._recording:
            self._stop_record()
        else:
            self._start_record()

    def _start_record(self):
        try:
            from ui.video_record import record_window
            from ui.firework_scan import _fresh_rec_path, _record_options_dialog
        except Exception as e:
            self.lbl_hint.config(text=f"⚠ 录制依赖缺失：{e}")
            return
        if self._rec_opts is None:
            opts = _record_options_dialog(self.win, "录制情绪气候", "情绪气候")
            if not opts:
                return
        else:
            opts = _fresh_rec_path(self._rec_opts, "情绪气候")
        self._rec_opts = opts
        out = opts["path"]
        geo = (self.win.winfo_rootx(), self.win.winfo_rooty(),
               self.win.winfo_width(), self.win.winfo_height(),
               self.win.winfo_screenwidth(), self.win.winfo_screenheight())
        stop = threading.Event()

        def worker():
            ok, msg, frames = record_window(
                self.win, out, fps=opts["fps"], target_h=opts["target_h"],
                crf=opts["crf"], duration=opts["dur"],
                stop_event=stop, geo=geo)
            if ok and frames > 0:
                self._mux_loop_audio(out)
                self._rec_msg = f"🎬 已保存：{out}（{frames} 帧）"
            else:
                self._rec_msg = f"⚠ 录制失败：{msg}"

        self._rec_msg = ""
        self._rec_stop = stop
        self._rec_path = out
        self._recording = True
        self.btn_rec.config(text="⏹ 停止", bg="#C62828")
        self.lbl_hint.config(
            text=f"🎬 录制中… {os.path.basename(out)} · "
                 f"{opts['target_h'] or '原始窗口'} · {opts['fps']}fps")
        self._rec_thread = threading.Thread(target=worker, daemon=True)
        self._rec_thread.start()
        self.win.after(400, self._poll_rec)

    def _rec_options(self):
        """⚙ 修改录制参数（沿用上次填好的值）"""
        try:
            from ui.firework_scan import _record_options_dialog
        except Exception as e:
            self.lbl_hint.config(text=f"⚠ 录制依赖缺失：{e}")
            return
        opts = _record_options_dialog(self.win, "录制情绪气候", "情绪气候",
                                      initial=self._rec_opts)
        if opts:
            self._rec_opts = opts
            self.lbl_hint.config(
                text=f"⚙ 录制参数：{opts['target_h'] or '原始窗口'} · "
                     f"{opts['fps']}fps · CRF {opts['crf']} · "
                     f"{'手动停止' if not opts['dur'] else str(opts['dur']) + ' 秒'} · "
                     f"{os.path.basename(opts['path'])}")

    def _poll_rec(self):
        if self._closed:
            return
        msg = getattr(self, "_rec_msg", "")
        if msg:
            self._rec_msg = ""
            self.lbl_hint.config(text=msg)
            self._recording = False
            self.btn_rec.config(text="🎬 录制", bg="#8E24AA")
            return
        if self._recording or (self._rec_thread and self._rec_thread.is_alive()):
            self.win.after(500, self._poll_rec)

    def _stop_record(self):
        self._recording = False
        self.btn_rec.config(text="🎬 录制", bg="#8E24AA")
        try:
            if self._rec_stop:
                self._rec_stop.set()
        except Exception:
            pass

    def _mux_loop_audio(self, video):
        """把当前气候环境音循环合入视频。"""
        if not self.cfg:
            return
        try:
            kind = self.cfg.get("weather", "rain")
            var = (self.cfg.get("variant") or {}).get(kind, "")
            level = int(self.cfg.get("intensity", 60))
            if kind in ("thunder", "lightning", "clear"):
                wav = self.audio._path("fog", "薄雾", 40)
            else:
                wav = self.audio._path(kind, var, level)
            if not wav or not os.path.exists(wav):
                return
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            tmp = video + ".mux.mp4"
            cmd = [exe, "-y", "-loglevel", "error", "-i", video,
                   "-stream_loop", "-1", "-i", wav,
                   "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                   "-shortest", tmp]
            import subprocess
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=180)
            os.replace(tmp, video)
        except Exception as e:
            print(f"[情绪气候] 混音失败: {e}", flush=True)

    def _schedule_auto(self):
        if self._closed:
            return
        self._auto_job = self.win.after(180000, self._auto_refresh)

    def _auto_refresh(self):
        if self._closed:
            return
        self.refresh(force=True)
        self._schedule_auto()

    def _mapping(self):
        """🗺 情绪 → 场景/天气/烟花/音乐 对应表（自动初始化 + 人工修改）"""
        from tkinter import messagebox

        rows = load_mapping()
        dlg = tk.Toplevel(self.win)
        dlg.title("🗺 情绪 → 场景 / 天气 / 烟花 / 音乐 对应表")
        dlg.geometry("1000x680")
        dlg.configure(bg="#0f1620")
        try:
            dlg.transient(self.win)
            dlg.grab_set()
        except Exception:
            pass
        tk.Label(dlg, text="🗺 情绪与场景 · 天气 · 烟花 · 音乐 对应表",
                 bg="#0f1620", fg="#ffd54f", font=("", 16, "bold")).pack(
            anchor="w", padx=14, pady=(12, 2))
        tk.Label(dlg, text="系统已按情绪等级自动生成初始对应关系（上=乐观，下=极端）。"
                           "选中一档后修改天气类型/变体/强度/配乐，保存立即生效。",
                 bg="#0f1620", fg="#8b949e", font=("", 10)).pack(
            anchor="w", padx=14)

        cols = ("band", "season", "kind", "var", "lvl", "music", "label")
        heads = ("情绪分档", "季节", "天气/场景", "变体", "强度", "配乐", "说明")
        widths = (96, 52, 130, 110, 56, 200, 250)
        tv = ttk.Treeview(dlg, columns=cols, show="headings", height=13)
        for c, t, w in zip(cols, heads, widths):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="center")
        tv.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        form = tk.Frame(dlg, bg="#0f1620")
        form.pack(fill=tk.X, padx=10)
        tk.Label(form, text="季节", bg="#0f1620", fg="#cfd8dc",
                 font=("", 11)).grid(row=0, column=0, padx=4, pady=4)
        season_var = tk.StringVar()
        ttk.Combobox(form, textvariable=season_var, width=6,
                     state="readonly",
                     values=["春", "夏", "秋", "冬"]).grid(
            row=0, column=1, padx=4)
        tk.Label(form, text="天气/场景", bg="#0f1620", fg="#cfd8dc",
                 font=("", 11)).grid(row=0, column=2, padx=4)
        kind_keys = list(KIND_ORDER)
        kind_var = tk.StringVar()
        kind_cb = ttk.Combobox(form, textvariable=kind_var, width=12,
                               state="readonly",
                               values=[KINDS[k][0] for k in kind_keys])
        kind_cb.grid(row=0, column=3, padx=4)
        tk.Label(form, text="变体", bg="#0f1620", fg="#cfd8dc",
                 font=("", 11)).grid(row=0, column=4, padx=4)
        var_var = tk.StringVar()
        var_cb = ttk.Combobox(form, textvariable=var_var, width=16,
                              state="readonly")
        var_cb.grid(row=0, column=5, padx=4)
        tk.Label(form, text="强度", bg="#0f1620", fg="#cfd8dc",
                 font=("", 11)).grid(row=0, column=6, padx=4)
        lvl_var = tk.StringVar()
        tk.Spinbox(form, textvariable=lvl_var, from_=10, to=100, width=5,
                   bg="#1b2735", fg="#e6edf3", relief=tk.FLAT,
                   buttonbackground="#1b2735").grid(row=0, column=7, padx=4)

        form2 = tk.Frame(dlg, bg="#0f1620")
        form2.pack(fill=tk.X, padx=10, pady=(0, 4))
        tk.Label(form2, text="配乐", bg="#0f1620", fg="#cfd8dc",
                 font=("", 11)).grid(row=0, column=0, padx=4)
        mkeys = list(MUSIC.keys())
        music_var = tk.StringVar()
        music_cb = ttk.Combobox(
            form2, textvariable=music_var, width=26, state="readonly",
            values=["自动", "关闭"] + [MUSIC_NAMES.get(k, k) for k in mkeys])
        music_cb.grid(row=0, column=1, padx=4)
        tk.Label(form2, text="说明", bg="#0f1620", fg="#cfd8dc",
                 font=("", 11)).grid(row=0, column=2, padx=4)
        label_var = tk.StringVar()
        tk.Entry(form2, textvariable=label_var, width=34, bg="#1b2735",
                 fg="#e6edf3", insertbackground="#e6edf3",
                 relief=tk.FLAT).grid(row=0, column=3, padx=4)

        def refresh_tree(sel=0):
            tv.delete(*tv.get_children())
            for i, r in enumerate(rows):
                hi = int(rows[i - 1]["lo"]) if i > 0 else 100
                mus = r.get("music", "自动")
                mname = ("自动" if mus == "自动"
                         else "关闭" if mus == "关闭"
                         else MUSIC_NAMES.get(mus, mus))
                tv.insert("", tk.END, iid=str(i), values=(
                    f"{int(r['lo'])}~{hi}", r["season"],
                    KINDS[r["weather"]][0], r["variant"],
                    r["intensity"], mname, r.get("label", "")))
            if rows:
                tv.selection_set(str(sel))
                tv.see(str(sel))

        def fill(_e=None):
            sel = tv.selection()
            if not sel:
                return
            r = rows[int(sel[0])]
            season_var.set(r["season"])
            kind_var.set(KINDS[r["weather"]][0])
            var_cb.config(values=KINDS[r["weather"]][1])
            var_var.set(r["variant"])
            lvl_var.set(str(r["intensity"]))
            mus = r.get("music", "自动")
            music_var.set("自动" if mus == "自动"
                          else "关闭" if mus == "关闭"
                          else MUSIC_NAMES.get(mus, mus))
            label_var.set(r.get("label", ""))

        def kind_changed(_e=None):
            i = kind_cb.current()
            if i < 0:
                return
            vs = KINDS[kind_keys[i]][1]
            var_cb.config(values=vs)
            var_var.set(vs[0])

        kind_cb.bind("<<ComboboxSelected>>", kind_changed)
        tv.bind("<<TreeviewSelect>>", fill)

        def save_row():
            sel = tv.selection()
            if not sel:
                messagebox.showinfo("对应表", "请先选中一档", parent=dlg)
                return
            i = int(sel[0])
            r = rows[i]
            ki = kind_cb.current()
            if ki >= 0:
                r["weather"] = kind_keys[ki]
            vs = KINDS[r["weather"]][1]
            r["variant"] = var_var.get() if var_var.get() in vs else vs[0]
            r["season"] = season_var.get() or "春"
            try:
                r["intensity"] = max(10, min(100, int(float(lvl_var.get()))))
            except Exception:
                r["intensity"] = 60
            mi = music_cb.current()
            r["music"] = "自动" if mi == 0 else (
                "关闭" if mi == 1 else mkeys[mi - 2])
            r["label"] = label_var.get().strip()
            save_mapping(rows)
            rows[:] = load_mapping()          # 以落盘结果为准，避免展示与存档不一致
            r = rows[i]
            refresh_tree(i)
            if self.metrics:
                self._apply(self.metrics)
            score = (self.metrics or {}).get("score")
            lo = float(r["lo"])
            hi = float(rows[i - 1]["lo"]) if i > 0 else 100.0
            if score is None:
                extra = "（未取到实时情绪分，刷新后按该档生效）"
            elif lo <= score < hi:
                extra = "（当前情绪分就在该档，已立即生效）"
            else:
                extra = (f"（当前情绪分 {score:.0f} 不在该档，"
                         f"切到 {int(lo)}~{int(hi)} 档时生效）")
            self.lbl_hint.config(
                text=f"🗺 已保存：{int(lo)}+ 分 → "
                     f"{KINDS[r['weather']][0]} · {r['variant']} · "
                     f"强度 {r['intensity']} · "
                     f"{'关闭配乐' if r['music'] == '关闭' else r['music']}"
                     f"{extra}")

        def restore():
            if not messagebox.askyesno("恢复默认", "用系统自动生成的对应关系"
                                       "覆盖当前人工表？", parent=dlg):
                return
            rows[:] = default_mapping()
            save_mapping(rows)
            refresh_tree(0)
            fill()
            if self.metrics:
                self._apply(self.metrics)
            self.lbl_hint.config(text="🗺 已恢复系统初始对应关系")

        btns = tk.Frame(dlg, bg="#0f1620")
        btns.pack(fill=tk.X, padx=10, pady=8)
        tk.Button(btns, text="💾 保存这一档", bg="#2e7d32", fg="white",
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=save_row).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="↩ 恢复系统默认", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=restore).pack(side=tk.LEFT, padx=4)
        tk.Button(btns, text="关闭", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=dlg.destroy).pack(side=tk.LEFT, padx=4)
        tk.Label(dlg, text="提示：节庆（过年鞭炮/烟花大会/跨年狂欢）就是“烟花”档；"
                           "场景=30 种生活景色；配乐可逐档指定或关闭。",
                 bg="#0f1620", fg="#546e7a", font=("", 10)).pack(
            anchor="w", padx=14, pady=(0, 10))

        refresh_tree(0)
        fill()

    def _settings(self):
        st = tk.Toplevel(self.win)
        st.title("⚙ 情绪控件集成设置")
        st.geometry("620x520")
        st.configure(bg="#0f1620")
        tk.Label(st, text="弹窗自动调用情绪气候控件", bg="#0f1620",
                 fg="#ffd54f", font=("", 14, "bold")).pack(pady=10)
        tk.Label(st, text="常开：打开该弹窗时自动打开气候控件\n"
                          "常关：不自动打开\n"
                          "临时开：本次打开，下次不自动",
                 bg="#0f1620", fg="#90a4ae", font=("", 11),
                 justify=tk.LEFT).pack(padx=16, anchor="w")
        modes = load_modes()
        vars_ = {}
        fr = tk.Frame(st, bg="#0f1620")
        fr.pack(fill=tk.X, padx=20, pady=12)
        for i, k in enumerate(DIALOG_KEYS):
            tk.Label(fr, text=k, bg="#0f1620", fg="#cfd8dc", width=12,
                     anchor="w", font=("", 12)).grid(
                row=i, column=0, pady=6, sticky="w")
            var = tk.StringVar(value=modes.get(k, "常关"))
            vars_[k] = var
            for j, mo in enumerate(MODES):
                tk.Radiobutton(
                    fr, text=mo, value=mo, variable=var, bg="#0f1620",
                    fg="#cfd8dc", selectcolor="#1b2735",
                    activebackground="#0f1620", activeforeground="white",
                    font=("", 11)).grid(row=i, column=1 + j, padx=6,
                                        sticky="w")

        def save():
            data = {k: vars_[k].get() for k in DIALOG_KEYS}
            save_modes(data)
            st.destroy()

        tk.Button(st, text="💾 保存", bg="#2E7D32", fg="white",
                  relief=tk.FLAT, font=("", 13, "bold"),
                  command=save).pack(pady=12)

    def close(self):
        self._closed = True
        try:
            if self._recording:
                self._stop_record()
        except Exception:
            pass
        try:
            if self._auto_job:
                self.win.after_cancel(self._auto_job)
        except Exception:
            pass
        try:
            self.audio.stop()
            self.overlay.stop()
        except Exception:
            pass
        try:
            EmotionClimatePanel._instance = None
        except Exception:
            pass
        if self.on_close:
            try:
                self.on_close()
            except Exception:
                pass
        self.win.destroy()


def open_emotion_climate(parent):
    """打开（唯一）情绪气候窗口。"""
    inst = EmotionClimatePanel._instance
    try:
        if inst and inst.win.winfo_exists():
            inst.win.lift()
            inst.refresh(force=True)
            return inst
    except Exception:
        pass
    EmotionClimatePanel._instance = EmotionClimatePanel(parent)
    return EmotionClimatePanel._instance


_TEMP_USED = set()


def attach_dialog(win, key):
    """在弹窗创建后调用：按设置决定是否自动打开情绪控件。"""
    try:
        mode = get_mode(key)
        if mode == "常关":
            return None
        if mode == "临时开":
            if key in _TEMP_USED:
                return None
            _TEMP_USED.add(key)
        win.after(600, lambda: open_emotion_climate(win))
        return True
    except Exception as e:
        print(f"[情绪气候] 挂载失败({key}): {e}", flush=True)
        return None
