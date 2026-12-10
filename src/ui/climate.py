# -*- coding: utf-8 -*-
"""🌦 气候系统 — 四季 / 风雨雷电雪雾

- 设置弹窗：四季、天气类型、具体变体（台风/飓风、暴雨/梅雨、暴雪/冰雹…）、强度
- 实时模拟：Canvas 粒子动画 + 程序化合成风雨雷电雪声音
- 配置持久化，其他功能单元可直接调用：
    from ui.climate import get_climate, ClimateOverlay, ClimateAudio
    cfg = get_climate()          # 读取当前气候设置
    ov = ClimateOverlay(canvas, cfg)   # 在任意 Canvas 上叠加气候
    ov.start()
"""
from __future__ import annotations

import json
import math
import os
import random
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import wave

import numpy as np

SR = 44100
_CFG_PATH = os.path.join(os.path.expanduser("~"), ".stockyidong_climate.json")

SEASONS = ["春", "夏", "秋", "冬"]
SEASON_COLORS = {
    "春": ("#1b3a2f", "#2e6b4f"),
    "夏": ("#0d2438", "#12507a"),
    "秋": ("#2d1f12", "#5c3a14"),
    "冬": ("#101827", "#2b3a52"),
}
KINDS = {
    "rain": ("🌧 雨", ["毛毛雨", "小雨", "中雨", "大雨", "暴雨", "梅雨",
                       "太阳雨", "对流雨"]),
    "wind": ("🌪 风", ["微风", "清风", "大风", "台风", "飓风", "龙卷风",
                       "西北风", "海风", "沙尘暴"]),
    "thunder": ("⛈ 雷", ["远雷", "近雷", "闷雷", "雷暴", "连环雷"]),
    "lightning": ("⚡ 电", ["云闪", "枝状闪电", "球状闪电", "频闪"]),
    "snow": ("❄ 雪", ["小雪", "中雪", "大雪", "暴雪", "雨夹雪", "冻雨",
                      "冰雹", "飘雪"]),
    "fog": ("🌫 雾", ["薄雾", "浓雾", "霾", "平流雾"]),
    "clear": ("☀ 晴", ["晴", "多云", "阴", "彩虹", "晚霞"]),
}
KIND_ORDER = ["rain", "wind", "thunder", "lightning", "snow", "fog", "clear"]

DEFAULT = {
    "season": "春",
    "weather": "rain",
    "variant": {"rain": "中雨", "wind": "微风", "thunder": "远雷",
                "lightning": "云闪", "snow": "小雪", "fog": "薄雾",
                "clear": "晴"},
    "intensity": 60,
    "sound": True,
    "music": True,
}


def load_climate() -> dict:
    cfg = json.loads(json.dumps(DEFAULT))
    try:
        with open(_CFG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULT})
            if not isinstance(cfg.get("variant"), dict):
                cfg["variant"] = dict(DEFAULT["variant"])
    except Exception:
        pass
    return cfg


def save_climate(cfg: dict) -> None:
    try:
        with open(_CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[气候] 保存失败: {e}", flush=True)


def get_climate() -> dict:
    """供其他功能单元调用：读取当前气候配置。"""
    return load_climate()


def climate_summary(cfg: dict | None = None) -> str:
    cfg = cfg or load_climate()
    k = cfg.get("weather", "rain")
    name = KINDS.get(k, ("天气", []))[0]
    var = (cfg.get("variant") or {}).get(k, "")
    return f"{cfg.get('season', '春')}季 · {name} · {var} · 强度{cfg.get('intensity', 0)}"


# ═══════════════════════════ 声音合成 ═══════════════════════════
def _norm(x, peak=0.85):
    m = float(np.max(np.abs(x))) or 1.0
    return (x / m * peak).astype(np.float32)


def _lp(x, k=24):
    return np.convolve(x, np.ones(k) / k, mode="same")


def _write_wav(path, data):
    pcm = (np.clip(data, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def _rain_loop(var="中雨", level=60):
    secs = 8
    n = secs * SR
    t = np.arange(n) / SR
    base = np.random.randn(n)
    if var in ("毛毛雨", "小雨"):
        x = _lp(base, 8) * 0.5
    elif var in ("暴雨", "对流雨"):
        x = _lp(base, 3) * 1.0 + np.random.randn(n) * 0.15
    elif var == "梅雨":
        x = _lp(base, 10) * 0.75
        x *= 0.6 + 0.4 * np.sin(2 * math.pi * 0.12 * t)
    elif var == "太阳雨":
        x = _lp(base, 6) * 0.6
    else:
        x = _lp(base, 5) * 0.85
    # 雨滴颗粒
    drops = (np.random.rand(n) > 0.9988).astype(np.float32)
    drops = np.convolve(drops, np.exp(-np.arange(160) / 28), mode="same")
    x = x + drops * (0.15 if level < 70 else 0.35)
    return _norm(x, 0.55)


def _wind_loop(var="微风", level=60):
    secs = 8
    n = secs * SR
    t = np.arange(n) / SR
    base = _lp(np.random.randn(n), 18)
    gust = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(2 * math.pi * 0.09 * t))
    if var == "台风":
        gust = gust * (1.0 + 0.7 * np.sin(2 * math.pi * 0.21 * t) ** 2)
        whistle = np.sin(2 * math.pi * 620 * t) * 0.06
    elif var == "飓风":
        gust = gust * 1.25
        whistle = np.sin(2 * math.pi * 760 * t) * 0.08
    elif var == "龙卷风":
        whistle = np.sin(2 * math.pi * (300 + 260 * np.sin(2 * math.pi * 0.4 * t)) * t) * 0.12
    elif var == "沙尘暴":
        whistle = _lp(np.random.randn(n), 2) * 0.25
    elif var == "海风":
        whistle = np.sin(2 * math.pi * 420 * t) * 0.03
    else:
        whistle = np.sin(2 * math.pi * 520 * t) * 0.02
    x = base * gust * 1.1 + whistle
    return _norm(x, 0.5)


def _snow_loop(var="小雪", level=60):
    n = 8 * SR
    t = np.arange(n) / SR
    x = _lp(np.random.randn(n), 20) * 0.25
    if var in ("暴雪", "大雪"):
        x = x * 2.0 + _lp(np.random.randn(n), 12) * 0.4
    if var == "冰雹":
        tick = (np.random.rand(n) > 0.9975).astype(np.float32)
        tick = np.convolve(tick, np.exp(-np.arange(500) / 70), mode="same")
        x = x + tick * 0.9
    if var == "冻雨":
        tick = (np.random.rand(n) > 0.9988).astype(np.float32)
        tick = np.convolve(tick, np.exp(-np.arange(300) / 50), mode="same")
        x = x + tick * 0.5
    x *= 0.7 + 0.3 * np.sin(2 * math.pi * 0.08 * t)
    return _norm(x, 0.4)


def _fog_loop(var="薄雾", level=60):
    n = 8 * SR
    t = np.arange(n) / SR
    x = _lp(np.random.randn(n), 40) * 0.12
    x *= 0.6 + 0.4 * np.sin(2 * math.pi * 0.05 * t)
    if var in ("浓雾", "霾"):
        x = x * 1.6
    return _norm(x, 0.25)


def _thunder_shot(var="远雷"):
    if var == "闷雷":
        dur, base, crack = 3.2, 42, 0.0
    elif var == "近雷":
        dur, base, crack = 1.8, 78, 0.5
    elif var in ("雷暴", "连环雷"):
        dur, base, crack = 1.5, 90, 0.8
    else:
        dur, base, crack = 2.6, 55, 0.2
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = base * np.exp(-t * 0.6) + 30
    low = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 1.6)
    rumble = _lp(np.random.randn(n), 30) * np.exp(-t * 1.2) * 0.8
    crackle = (np.random.rand(n) > 0.999).astype(np.float32)
    crackle = np.convolve(crackle, np.exp(-np.arange(300) / 40), mode="same")
    return _norm(low + rumble + crackle * crack, 0.9)


def _lightning_shot(var="云闪"):
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    x = np.random.randn(n) * np.exp(-t * 26)
    x = _lp(x, 4) * 1.0
    if var == "球状闪电":
        x += np.sin(2 * math.pi * 120 * t) * np.exp(-t * 3) * 0.4
    if var == "频闪":
        x += (np.sin(2 * math.pi * 18 * t) > 0.7) * np.exp(-t * 6) * 0.5
    return _norm(x, 0.6)


class ClimateAudio:
    """气候环境音：循环环境音 + 雷声/闪电一次性音效。"""

    def __init__(self):
        self._dir = os.path.join(os.path.expanduser("~"), ".cache",
                                 "deepsea_climate")
        try:
            os.makedirs(self._dir, exist_ok=True)
        except Exception:
            self._dir = tempfile.gettempdir()
        self._playing = False
        self._proc = None
        self._thread = None
        self._shots = []
        self.enabled = True
        self._paths = {}

    # ── 音频文件 ──
    def _path(self, kind, var, level):
        key = f"{kind}_{var}_{int(level // 20)}"
        p = os.path.join(self._dir, f"{key}.wav")
        if key in self._paths:
            return self._paths[key]
        if not os.path.exists(p):
            try:
                if kind == "rain":
                    data = _rain_loop(var, level)
                elif kind == "wind":
                    data = _wind_loop(var, level)
                elif kind == "snow":
                    data = _snow_loop(var, level)
                elif kind == "fog":
                    data = _fog_loop(var, level)
                elif kind == "thunder":
                    data = _thunder_shot(var)
                elif kind == "lightning":
                    data = _lightning_shot(var)
                else:
                    data = None
                if data is None:
                    return ""
                _write_wav(p, data)
            except Exception as e:
                print(f"[气候] 合成失败 {key}: {e}", flush=True)
                return ""
        self._paths[key] = p
        return p

    def start(self, cfg):
        """按配置开始循环播放环境音。"""
        self.stop()
        if not self.enabled:
            return
        kind = cfg.get("weather", "rain")
        var = (cfg.get("variant") or {}).get(kind, "")
        level = int(cfg.get("intensity", 60))
        if kind in ("thunder", "lightning", "clear"):
            # 雷/电/晴：仅播放轻风声底噪
            path = self._path("fog", "薄雾", 40)
        else:
            path = self._path(kind, var, level)
        if not path:
            return
        self._playing = True
        self._thread = threading.Thread(target=self._loop, args=(path,),
                                        daemon=True)
        self._thread.start()

    def _loop(self, path):
        while self._playing:
            try:
                self._proc = subprocess.Popen(
                    ["afplay", "-v", "0.45", path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                break
            while self._playing and self._proc.poll() is None:
                time.sleep(0.1)
            if not self._playing:
                break

    def stop(self):
        self._playing = False
        try:
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()
        except Exception:
            pass
        self._proc = None

    def thunder(self, var="远雷"):
        if not self.enabled:
            return
        p = self._path("thunder", var, 60)
        if p:
            self._shot(p, 0.7)

    def zap(self, var="云闪"):
        if not self.enabled:
            return
        p = self._path("lightning", var, 60)
        if p:
            self._shot(p, 0.5)

    def _shot(self, path, vol):
        try:
            self._shots = [p for p in self._shots if p.poll() is None]
            if len(self._shots) >= 3:
                return
            self._shots.append(subprocess.Popen(
                ["afplay", "-v", f"{vol:.2f}", path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except Exception:
            pass


# ═══════════════════════════ Canvas 模拟 ═══════════════════════════
class ClimateOverlay:
    """可在任意 Canvas 上叠加的气候动画。"""

    def __init__(self, canvas, cfg=None, audio=None, on_event=None):
        self.cv = canvas
        self.cfg = dict(cfg or load_climate())
        self.audio = audio
        self.on_event = on_event
        self._after = None
        self._running = False
        self._w = self._h = 0
        self._flash = 0.0
        self._bg_done = False
        self._init_particles()

    # ── 粒子初始化 ──
    def _init_particles(self):
        level = self.cfg.get("intensity", 60)
        self.drops, self.flakes, self.streaks = [], [], []
        self.bolts, self.fog, self.stars = [], [], []
        self._t = 0.0
        self._next_bolt = random.uniform(0.6, 2.2)
        self._spawn()

    def _spawn(self):
        w = max(self.cv.winfo_width(), 400)
        h = max(self.cv.winfo_height(), 300)
        kind = self.cfg.get("weather", "rain")
        level = self.cfg.get("intensity", 60)
        n_rain = int(w * h / 2600 * level / 100)
        if kind == "rain":
            self.drops = [[random.uniform(-h, w), random.uniform(-h, h),
                           random.uniform(8, 22), random.uniform(9, 20)]
                          for _ in range(n_rain)]
        elif kind == "snow":
            n = int(w * h / 9000 * level / 100)
            self.flakes = [[random.uniform(0, w), random.uniform(0, h),
                            random.uniform(1.2, 4.2),
                            random.uniform(0.6, 2.2),
                            random.uniform(0, 6.28)] for _ in range(n)]
        elif kind == "wind":
            n = int(30 + level * 0.8)
            self.streaks = [[random.uniform(0, w), random.uniform(0, h),
                             random.uniform(28, 90), random.uniform(6, 18)]
                            for _ in range(n)]
        elif kind == "fog":
            n = 7
            self.fog = [[random.uniform(-w * 0.3, w), random.uniform(0, h),
                         random.uniform(w * 0.4, w * 0.9),
                         random.uniform(30, 90)] for _ in range(n)]
        if kind == "clear" and self.cfg.get("variant", {}).get("clear") in (
                "晴", "晚霞"):
            self.stars = [[random.uniform(0, w), random.uniform(0, h * 0.55),
                           random.uniform(0.6, 1.8)] for _ in range(90)]

    # ── 控制 ──
    def start(self):
        if self._running:
            return
        self._running = True
        self._tick()

    def stop(self):
        self._running = False
        if self._after:
            try:
                self.cv.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        try:
            self.cv.delete("climate")
        except Exception:
            pass

    def configure(self, cfg):
        self.cfg = dict(cfg)
        self._bg_done = False
        self._init_particles()

    # ── 绘制 ──
    def _draw_bg(self, w, h):
        c = self.cv
        c.delete("climbg")
        season = self.cfg.get("season", "春")
        top, bot = SEASON_COLORS.get(season, SEASON_COLORS["春"])
        bands = 24
        for i in range(bands):
            f = i / (bands - 1)
            col = _mix(top, bot, f)
            c.create_rectangle(0, h * i / bands, w, h * (i + 1) / bands + 1,
                               fill=col, outline="", tags="climbg")
        c.tag_lower("climbg")

    def _tick(self):
        if not self._running:
            return
        c = self.cv
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50 or h < 50:
            self._after = c.after(60, self._tick)
            return
        if (w, h) != (self._w, self._h) or not self._bg_done:
            self._w, self._h = w, h
            self._bg_done = True
            self._draw_bg(w, h)
            self._spawn()
        c.delete("climate")
        self._t += 0.033
        kind = self.cfg.get("weather", "rain")
        level = self.cfg.get("intensity", 60)
        var = (self.cfg.get("variant") or {}).get(kind, "")
        # 天气元素
        if kind == "rain":
            self._draw_rain(c, w, h, level, var)
        elif kind == "snow":
            self._draw_snow(c, w, h, level, var)
        elif kind == "wind":
            self._draw_wind(c, w, h, level, var)
        elif kind == "fog":
            self._draw_fog(c, w, h, level, var)
        elif kind == "thunder":
            self._draw_rain(c, w, h, max(20, level * 0.6), "中雨")
            self._draw_bolts(c, w, h, level, var, "thunder")
        elif kind == "lightning":
            self._draw_bolts(c, w, h, level, var, "lightning")
        elif kind == "clear":
            self._draw_clear(c, w, h, var)
        # 闪电白光
        if self._flash > 0:
            c.create_rectangle(0, 0, w, h, fill="white",
                               stipple="gray12" if self._flash < 0.5 else "gray25",
                               outline="", tags="climate")
            self._flash = max(0.0, self._flash - 0.14)
        # 季节角标
        c.create_text(w - 14, 14, text=climate_summary(self.cfg),
                      anchor="ne", fill="#cfd8dc", tags="climate",
                      font=("PingFang SC", 13, "bold"))
        self._after = c.after(33, self._tick)

    def _draw_rain(self, c, w, h, level, var):
        speed = {"毛毛雨": 0.5, "小雨": 0.7, "中雨": 1.0, "大雨": 1.3,
                 "暴雨": 1.7, "梅雨": 0.9, "太阳雨": 0.9,
                 "对流雨": 1.5}.get(var, 1.0)
        slant = 3.5 if var in ("暴雨", "对流雨") else 2.0
        col = "#8ecbe8" if level < 75 else "#b3dff5"
        for d in self.drops:
            d[0] += slant * speed
            d[1] += d[3] * speed
            if d[1] > h:
                d[1] = random.uniform(-40, 0)
                d[0] = random.uniform(-h, w)
            c.create_line(d[0], d[1], d[0] - slant * 2, d[1] - d[2],
                          fill=col, width=1, tags="climate")

    def _draw_snow(self, c, w, h, level, var):
        speed = {"小雪": 0.7, "中雪": 1.0, "大雪": 1.3, "暴雪": 1.7,
                 "雨夹雪": 1.1, "冻雨": 1.4, "冰雹": 2.2,
                 "飘雪": 0.8}.get(var, 1.0)
        r_base = 3.0 if var == "冰雹" else 2.4
        for f in self.flakes:
            f[4] += 0.05
            f[0] += math.sin(f[4]) * 0.9
            f[1] += f[3] * speed
            if f[1] > h or f[0] < -10 or f[0] > w + 10:
                f[0] = random.uniform(0, w)
                f[1] = random.uniform(-30, 0)
            r = f[2] * r_base / 2.4
            c.create_oval(f[0] - r, f[1] - r, f[0] + r, f[1] + r,
                          fill="#e8f4ff", outline="", tags="climate")

    def _draw_wind(self, c, w, h, level, var):
        col = "#b0bec5"
        if var == "沙尘暴":
            col = "#c9a26b"
        for s in self.streaks:
            s[0] += s[3] * (1.5 + level / 60)
            if s[0] > w + 60:
                s[0] = -random.uniform(20, 160)
                s[1] = random.uniform(0, h)
            c.create_line(s[0], s[1], s[0] - s[2], s[1] + 3,
                          fill=col, width=1, tags="climate")
        # 飘叶/沙
        for i in range(14 if level > 60 else 7):
            x = (self._t * 120 * (1 + i % 3) + i * 137) % (w + 80) - 40
            y = (i * 71 + self._t * 30 * (1 + i % 2)) % h
            c.create_oval(x, y, x + 4, y + 4, fill=col, outline="",
                          tags="climate")

    def _draw_fog(self, c, w, h, level, var):
        alpha = {"薄雾": 1, "浓雾": 2, "霾": 2, "平流雾": 1}.get(var, 1)
        for band in self.fog:
            band[0] += 0.35 * alpha
            if band[0] > w:
                band[0] = -band[2]
            c.create_oval(band[0], band[1] - band[3], band[0] + band[2],
                          band[1] + band[3], fill="#cfd8dc", outline="",
                          stipple="gray25" if alpha == 1 else "gray50",
                          tags="climate")

    def _draw_bolts(self, c, w, h, level, var, kind):
        self._next_bolt -= 0.033
        if self._next_bolt <= 0:
            self._next_bolt = random.uniform(0.5, 3.0) * (100 / max(20, level))
            pts = _bolt_points(random.uniform(w * 0.15, w * 0.85), 0,
                              random.uniform(h * 0.45, h * 0.85), w, h)
            self.bolts.append([pts, 2])
            self._flash = min(1.0, 0.6 + level / 200)
            if kind == "thunder":
                if self.audio:
                    self.audio.thunder(var)
                if self.on_event:
                    self.on_event("thunder", var)
            else:
                if self.audio:
                    self.audio.zap(var)
                if self.on_event:
                    self.on_event("lightning", var)
        alive = []
        for pts, life in self.bolts:
            c.create_line(*[v for p in pts for v in p], fill="white",
                          width=2, tags="climate")
            c.create_line(*[v for p in pts for v in p], fill="#fff59d",
                          width=1, tags="climate")
            life -= 1
            if life > 0:
                alive.append([pts, life])
        self.bolts = alive

    def _draw_clear(self, c, w, h, var):
        if var == "晴":
            cx, cy = w * 0.8, h * 0.18
            c.create_oval(cx - 34, cy - 34, cx + 34, cy + 34,
                          fill="#ffe082", outline="", tags="climate")
        elif var == "晚霞":
            for i in range(10):
                c.create_rectangle(0, h * (0.35 + i * 0.03), w,
                                   h * (0.38 + i * 0.03),
                                   fill="#ef9a9a", outline="",
                                   stipple="gray12", tags="climate")
        elif var == "彩虹":
            cols = ["#e57373", "#ffb74d", "#fff176", "#81c784", "#64b5f6",
                    "#ba68c8"]
            for i, col in enumerate(cols):
                c.create_arc(w * 0.15, h * 0.18, w * 0.85, h * 0.9,
                             start=0, extent=180, style="arc",
                             outline=col, width=10 - i, tags="climate")
        elif var == "多云":
            for i in range(5):
                x = (self._t * 22 + i * 260) % (w + 260) - 130
                y = h * (0.12 + 0.06 * (i % 3))
                c.create_oval(x, y, x + 190, y + 70, fill="#eceff1",
                              outline="", stipple="gray50", tags="climate")
        elif var == "阴":
            c.create_rectangle(0, 0, w, h, fill="#546e7a", outline="",
                               stipple="gray25", tags="climate")
        # 星
        for x, y, r in self.stars:
            c.create_oval(x - r, y - r, x + r, y + r, fill="#ffffff",
                          outline="", tags="climate")


def _mix(c1, c2, f):
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * f)
                                   for i in range(3))


def _bolt_points(x, y, end_y, w, h):
    pts = [(x, y)]
    cy = y
    cx = x
    while cy < end_y:
        cx += random.uniform(-26, 26)
        cy += random.uniform(18, 46)
        pts.append((cx, cy))
        if random.random() < 0.22:
            pts.append((cx + random.uniform(-50, 50), cy + random.uniform(10, 40)))
            pts.append((cx, cy))
    return pts


# ═══════════════════════════ 设置弹窗 ═══════════════════════════
def show_climate_dialog(parent):
    cfg = load_climate()
    audio = ClimateAudio()
    win = tk.Toplevel(parent)
    win.title("🌦 气候系统 — 四季 · 风雨雷电雪")
    try:
        win.state("zoomed")
    except Exception:
        win.geometry("1500x900")
    win.configure(bg="#0b1220")

    bar = tk.Frame(win, bg="#132033")
    bar.pack(fill=tk.X)
    tk.Label(bar, text="🌦 气候系统 · 四季 / 风雨雷电雪", bg="#132033",
             fg="#ffd54f", font=("", 15, "bold")).pack(side=tk.LEFT, padx=10)
    tk.Label(bar, text=climate_summary(cfg), bg="#132033", fg="#8b949e",
             font=("", 12)).pack(side=tk.LEFT, padx=6)
    tk.Button(bar, text="❓ 说明", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 11, "bold"),
              command=lambda: _cli_help(win)).pack(side=tk.RIGHT, padx=4)
    tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white", relief=tk.FLAT,
              font=("", 11, "bold"),
              command=win.destroy).pack(side=tk.RIGHT, padx=4)

    body = tk.Frame(win, bg="#0b1220")
    body.pack(fill=tk.BOTH, expand=True)

    # ── 左：设置 ──
    panel = tk.Frame(body, bg="#0f1620", width=340)
    panel.pack(side=tk.LEFT, fill=tk.Y)
    panel.pack_propagate(False)
    cv = tk.Canvas(body, bg="#0b1220", highlightthickness=0)
    cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    ov = ClimateOverlay(cv, cfg, audio)
    ov.start()

    def apply(rebuild=True):
        cfg["intensity"] = int(scale.get())
        save_climate(cfg)
        if rebuild:
            ov.configure(cfg)
        if cfg.get("sound") or cfg.get("music"):
            audio.start(cfg)
        else:
            audio.stop()
        head_lbl.config(text=climate_summary(cfg))

    def set_season(s):
        cfg["season"] = s
        for k, b in season_btns.items():
            b.config(bg="#1f6feb" if k == s else "#1b2735",
                     fg="white" if k == s else "#90a4ae")
        apply()

    tk.Label(panel, text="🍃 四季", bg="#0f1620", fg="#4fc3f7",
             font=("", 13, "bold"), anchor="w").pack(fill=tk.X, padx=10,
                                                     pady=(10, 4))
    srow = tk.Frame(panel, bg="#0f1620")
    srow.pack(fill=tk.X, padx=10)
    season_btns = {}
    for s in SEASONS:
        b = tk.Button(srow, text=s, width=5, bg="#1b2735", fg="#90a4ae",
                      relief=tk.FLAT, font=("", 12, "bold"),
                      command=lambda x=s: set_season(x))
        b.pack(side=tk.LEFT, padx=3)
        season_btns[s] = b

    tk.Label(panel, text="🌤 天气类型", bg="#0f1620", fg="#4fc3f7",
             font=("", 13, "bold"), anchor="w").pack(fill=tk.X, padx=10,
                                                     pady=(12, 4))
    krow = tk.Frame(panel, bg="#0f1620")
    krow.pack(fill=tk.X, padx=10)
    kind_btns = {}
    var_frame = tk.Frame(panel, bg="#0f1620")
    var_frame.pack(fill=tk.X, padx=10, pady=(8, 0))

    def set_kind(k):
        cfg["weather"] = k
        for kk, b in kind_btns.items():
            b.config(bg="#1f6feb" if kk == k else "#1b2735",
                     fg="white" if kk == k else "#90a4ae")
        for w in var_frame.winfo_children():
            w.destroy()
        tk.Label(var_frame, text="变体（可组合选择）", bg="#0f1620",
                 fg="#8b949e", font=("", 11), anchor="w").pack(fill=tk.X)
        grid = tk.Frame(var_frame, bg="#0f1620")
        grid.pack(fill=tk.X)
        cur = cfg["variant"].get(k, "")
        for i, v in enumerate(KINDS[k][1]):
            bb = tk.Button(
                grid, text=v, bg="#2e7d32" if v == cur else "#1b2735",
                fg="white" if v == cur else "#cfd8dc", relief=tk.FLAT,
                font=("", 11), padx=6, pady=2,
                command=lambda x=v: set_variant(k, x))
            bb.grid(row=i // 3, column=i % 3, padx=2, pady=2, sticky="ew")
        for cc in range(3):
            grid.columnconfigure(cc, weight=1)
        apply()

    def set_variant(k, v):
        cfg["variant"][k] = v
        for w in var_frame.winfo_children():
            w.destroy()
        set_kind(k)

    for i, k in enumerate(KIND_ORDER):
        b = tk.Button(krow, text=KINDS[k][0], width=5, bg="#1b2735",
                      fg="#90a4ae", relief=tk.FLAT, font=("", 11, "bold"),
                      command=lambda x=k: set_kind(x))
        b.grid(row=i // 4, column=i % 4, padx=2, pady=2, sticky="ew")
        kind_btns[k] = b
    for cc in range(4):
        krow.columnconfigure(cc, weight=1)

    tk.Label(panel, text="📊 强度", bg="#0f1620", fg="#4fc3f7",
             font=("", 13, "bold"), anchor="w").pack(fill=tk.X, padx=10,
                                                     pady=(14, 0))
    scale = tk.Scale(panel, from_=10, to=100, orient=tk.HORIZONTAL,
                     bg="#0f1620", fg="#e6edf3", troughcolor="#1b2735",
                     highlightthickness=0, font=("", 11),
                     command=lambda v: None)
    scale.set(cfg.get("intensity", 60))
    scale.pack(fill=tk.X, padx=10)

    opt = tk.Frame(panel, bg="#0f1620")
    opt.pack(fill=tk.X, padx=10, pady=(8, 0))
    v_sound = tk.BooleanVar(value=cfg.get("sound", True))
    v_music = tk.BooleanVar(value=cfg.get("music", True))

    def toggle():
        cfg["sound"] = bool(v_sound.get())
        cfg["music"] = bool(v_music.get())
        apply(rebuild=False)

    tk.Checkbutton(opt, text="🔊 环境音", variable=v_sound, bg="#0f1620",
                   fg="#cfd8dc", selectcolor="#1b2735",
                   activebackground="#0f1620", activeforeground="white",
                   font=("", 12), command=toggle).pack(side=tk.LEFT)
    tk.Checkbutton(opt, text="🎵 雷声", variable=v_music, bg="#0f1620",
                   fg="#cfd8dc", selectcolor="#1b2735",
                   activebackground="#0f1620", activeforeground="white",
                   font=("", 12), command=toggle).pack(side=tk.LEFT, padx=8)

    head_lbl = tk.Label(panel, text=climate_summary(cfg), bg="#0f1620",
                        fg="#ffd54f", font=("", 12, "bold"), anchor="w",
                        wraplength=310, justify=tk.LEFT)
    head_lbl.pack(fill=tk.X, padx=10, pady=(12, 0))

    tk.Button(panel, text="💾 保存并模拟", bg="#2e7d32", fg="white",
              relief=tk.FLAT, font=("", 13, "bold"),
              command=lambda: apply()).pack(fill=tk.X, padx=10, pady=(10, 4))
    tk.Button(panel, text="🔊 试听雷声", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 12),
              command=lambda: audio.thunder(
                  cfg["variant"].get("thunder", "远雷"))).pack(
        fill=tk.X, padx=10, pady=2)
    tk.Button(panel, text="⏹ 停止声音", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 12),
              command=audio.stop).pack(fill=tk.X, padx=10, pady=2)

    tk.Label(panel, text="提示：本天气配置已持久化，其他功能单元可通过\n"
                         "get_climate() / ClimateOverlay 直接调用。",
             bg="#0f1620", fg="#78909c", font=("", 10),
             anchor="w", justify=tk.LEFT).pack(fill=tk.X, padx=10,
                                               pady=(10, 6))

    # 初始化选中状态
    for k, b in kind_btns.items():
        b.config(bg="#1f6feb" if k == cfg["weather"] else "#1b2735",
                 fg="white" if k == cfg["weather"] else "#90a4ae")
    for k, b in season_btns.items():
        b.config(bg="#1f6feb" if k == cfg["season"] else "#1b2735",
                 fg="white" if k == cfg["season"] else "#90a4ae")
    set_kind(cfg["weather"])
    if cfg.get("sound", True) or cfg.get("music", True):
        audio.start(cfg)

    def on_close():
        try:
            audio.stop()
            ov.stop()
        except Exception:
            pass
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", on_close)

    # 双击画布全屏切换
    def toggle_full(_e=None):
        try:
            full = bool(int(win.attributes("-fullscreen")))
        except Exception:
            full = False
        try:
            win.attributes("-fullscreen", not full)
        except Exception:
            pass

    cv.bind("<Double-1>", toggle_full)
    win.bind("<Escape>", lambda e: toggle_full())
    cv.bind("<Configure>", lambda e: ov.configure(cfg))
    return win


def _cli_help(parent):
    win = tk.Toplevel(parent)
    win.title("❓ 气候系统说明")
    try:
        win.state("zoomed")
    except Exception:
        win.geometry("1100x760")
    win.configure(bg="#0f1620")
    state = {"size": 14}
    bar = tk.Frame(win, bg="#132033")
    bar.pack(fill=tk.X)
    tk.Label(bar, text="❓ 气候系统 · 功能与术语", bg="#132033",
             fg="#ffd54f", font=("", 15, "bold")).pack(side=tk.LEFT, padx=10)
    txt = tk.Text(win, bg="#0b1220", fg="#d5dde5", bd=0,
                  highlightthickness=0, wrap=tk.WORD, padx=16, pady=12,
                  font=("PingFang SC", state["size"]))
    txt.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
    txt.insert("end", HELP_TEXT)
    txt.config(state="disabled")

    def bump(d):
        state["size"] = max(11, min(30, state["size"] + d))
        txt.config(font=("PingFang SC", state["size"]))

    tk.Button(bar, text="A+", bg="#37474F", fg="white", width=3,
              relief=tk.FLAT, command=lambda: bump(1)).pack(side=tk.RIGHT, padx=2)
    tk.Button(bar, text="A-", bg="#37474F", fg="white", width=3,
              relief=tk.FLAT, command=lambda: bump(-1)).pack(side=tk.RIGHT, padx=2)
    tk.Button(bar, text="✕ 关闭", bg="#455A64", fg="white",
              relief=tk.FLAT, command=win.destroy).pack(side=tk.RIGHT, padx=8)


HELP_TEXT = """🌦 气候系统

一、功能
· 四季：春 / 夏 / 秋 / 冬，影响背景配色与氛围
· 天气类型：雨、风、雷、电、雪、雾、晴
· 变体：每种天气可选择具体形态，例如
  雨：毛毛雨 / 小雨 / 中雨 / 大雨 / 暴雨 / 梅雨 / 太阳雨 / 对流雨
  风：微风 / 清风 / 大风 / 台风 / 飓风 / 龙卷风 / 西北风 / 海风 / 沙尘暴
  雷：远雷 / 近雷 / 闷雷 / 雷暴 / 连环雷
  电：云闪 / 枝状闪电 / 球状闪电 / 频闪
  雪：小雪 / 中雪 / 大雪 / 暴雪 / 雨夹雪 / 冻雨 / 冰雹 / 飘雪
  雾：薄雾 / 浓雾 / 霾 / 平流雾
  晴：晴 / 多云 / 阴 / 彩虹 / 晚霞

二、操作
· 左侧点选四季与天气类型，再选变体
· 强度滑块控制粒子密度与声音强弱
· 「保存并模拟」立即生效并写入配置文件
· 双击画面进入/退出全屏，Esc 返回
· 关闭弹窗时自动停止动画与声音

三、其他模块调用
from ui.climate import get_climate, ClimateOverlay, ClimateAudio
cfg = get_climate()
ov = ClimateOverlay(canvas, cfg, ClimateAudio())
ov.start()

四、声音
· 雨声：滤波白噪声 + 雨滴颗粒
· 风声：阵风包络 + 呼啸音
· 雷声：低频轰鸣 + 爆裂（雷/电自动触发）
· 雪声：极轻空气噪声，冰雹带颗粒敲击
· 全部程序化合成，无外部音频素材
"""
