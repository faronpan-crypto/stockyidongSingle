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

from ui.climate_scenes import (ACTIONS, DRINKS, FOODS, FUNS, HOLIDAYS,
                               PETS, SCENES, SCENE_AUDIO, SCENE_MUSIC,
                               SPORTS, SPOTS, draw as draw_scene)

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
    "festival": ("🎆 节庆", ["过年鞭炮", "烟花大会", "跨年狂欢"]),
    "beach": ("🏖 度假", ["热带海滩", "海岛日落", "椰风海韵"]),
    "scene": ("🌍 场景", SCENES),
}
KIND_ORDER = ["rain", "wind", "thunder", "lightning", "snow", "fog", "clear",
              "festival", "beach", "scene"]

# 🖼 元素背景：与天气并存但背景唯一（景点 / 运动 / 娱乐 / 美食 / 饮料 / 宠物 / 节日 / 行动）
#    选中任一类元素 → 用 assets/climate_bg/<key>.jpg 作为整幅背景，替换「场景」背景
EXTRA_KINDS = {
    "spot": ("🏞 景点", SPOTS),
    "sport": ("🏅 运动", SPORTS),
    "fun": ("🎲 娱乐", FUNS),
    "food": ("🍜 美食", FOODS),
    "drink": ("🥤 饮料", DRINKS),
    "pet": ("🐾 宠物", PETS),
    "holiday": ("🎋 节日", HOLIDAYS),
    "action": ("🏃 行动", ACTIONS),
}
EXTRA_ORDER = ["spot", "sport", "fun", "food", "drink", "pet", "holiday",
               "action"]

# 🖼 元素背景图（每类一张代表背景，单选；选中后替换「场景」背景）
_BG_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "assets", "climate_bg")

# 所有存活的画布实例：设置变更时统一刷新（弹窗 / 气候情绪 Tab / 主界面叠加）
_LIVE_OVERLAYS = []


def _register_overlay(ov):
    import weakref
    _LIVE_OVERLAYS.append(weakref.ref(ov))


# ── 每个元素的专属背景（懒生成）：assets/climate_bg/<key>_<元素>.jpg ──
_GEN_BUSY: set = set()
_GEN_FAILED: set = set()


def _item_bg_file(key, item):
    return os.path.join(_BG_DIR, f"{key}_{item}.jpg")


def _item_bg_ready(key, item):
    return bool(item) and os.path.exists(_item_bg_file(key, item))


def _request_item_bg(key, item):
    """该元素没有专属背景时，后台调万相文生图生成并落盘（只试一次）"""
    if not key or not item:
        return
    tag = (key, item)
    if tag in _GEN_BUSY or tag in _GEN_FAILED or _item_bg_ready(key, item):
        return
    _GEN_BUSY.add(tag)
    label = EXTRA_KINDS.get(key, ("", []))[0]
    cat = label.split()[-1] if label else ""

    def work():
        try:
            try:
                from ui.photo_style import _call_wanx_text2image
            except ImportError:
                from src.ui.photo_style import _call_wanx_text2image
            prompt = (f"App 界面背景图：{item}，{cat}主题场景，写实摄影风格，"
                      "广角横构图，自然光线，画面干净、无文字、无人物大特写，"
                      "留白充足，适合作为半透明界面底图")
            url = ""
            for size in ("1280*720", "1024*1024"):
                try:
                    url = _call_wanx_text2image(prompt, size=size) or ""
                    if url:
                        break
                except Exception as e:  # noqa: BLE001
                    print(f"[气候] 文生图失败({size}) {item}: {e}", flush=True)
            if not url:
                _GEN_FAILED.add(tag)
                return
            import io as _io

            import requests
            from PIL import Image
            r = requests.get(url, timeout=45)
            r.raise_for_status()
            im = Image.open(_io.BytesIO(r.content)).convert("RGB")
            # 去掉右下角「AI生成」水印：用左侧同尺寸区域覆盖
            try:
                from PIL import ImageFilter
                w, h = im.size
                dw, dh = int(w * 0.14), int(h * 0.09)
                bx, by = w - dw - int(w * 0.012), h - dh - int(h * 0.014)
                patch = im.crop((max(0, bx - dw - 60), max(0, by - dh - 30),
                                 bx - 60, by - 30)).resize((dw, dh),
                                                           Image.LANCZOS)
                patch = patch.filter(ImageFilter.GaussianBlur(1.2))
                im.paste(patch, (bx, by))
            except Exception:  # noqa: BLE001
                pass
            im.save(_item_bg_file(key, item), quality=88)
            print(f"[气候] 已生成专属背景 {key}_{item}.jpg "
                  f"{im.size[0]}x{im.size[1]}", flush=True)
            notify_climate_changed()
        except Exception as e:  # noqa: BLE001
            print(f"[气候] 生成专属背景异常 {item}: {e}", flush=True)
            _GEN_FAILED.add(tag)
        finally:
            _GEN_BUSY.discard(tag)

    threading.Thread(target=work, daemon=True).start()


def notify_climate_changed(cfg=None):
    """配置变更广播：让所有已打开的气候画布立即重画（换背景/换天气）"""
    if cfg is None:
        cfg = load_climate()
    for ref in list(_LIVE_OVERLAYS):
        ov = ref()
        if ov is None:
            try:
                _LIVE_OVERLAYS.remove(ref)
            except ValueError:
                pass
            continue
        try:
            ov.configure(dict(cfg))
        except Exception as e:  # noqa: BLE001
            print(f"[气候] 广播刷新失败: {e}", flush=True)


def stop_all_climate():
    """彻底关闭气候效果：停所有画布动画、清空画布、停止声音，并记住「已关闭」

    之后任何刷新（含 3 分钟自动刷新）都不会再把动画/声音拉起来；
    用户在设置里重新选天气/季节时会自动解除关闭状态。
    """
    try:
        cfg = load_climate()
    except Exception:  # noqa: BLE001
        cfg = dict(DEFAULT)
    cfg["sound"] = False
    cfg["music"] = False
    cfg["off"] = True
    try:
        save_climate(cfg)
    except Exception as e:  # noqa: BLE001
        print(f"[气候] 保存关闭状态失败: {e}", flush=True)
    for ref in list(_LIVE_OVERLAYS):
        ov = ref()
        if ov is None:
            try:
                _LIVE_OVERLAYS.remove(ref)
            except ValueError:
                pass
            continue
        try:
            ov.cfg = dict(cfg)
            ov.stop()
            ov.cv.delete("climate")
            ov.cv.delete("climbg")
        except Exception as e:  # noqa: BLE001
            print(f"[气候] 停止画布失败: {e}", flush=True)
    print("[气候] ⏹ 已关闭全部气候效果（动画+声音）", flush=True)

DEFAULT = {
    "season": "春",
    "weather": "rain",
    "variant": {"rain": "中雨", "wind": "微风", "thunder": "远雷",
                "lightning": "云闪", "snow": "小雪", "fog": "薄雾",
                "clear": "晴", "scene": "高山云海",
                "spot": "", "sport": "", "fun": "", "food": "",
                "drink": "", "pet": "", "holiday": "", "action": ""},
    "intensity": 60,
    "sound": True,
    "music": True,
    "persona": "off",
    "persona_img": "",
    "persona_list": [],
    "auto_item_bg": True,
    "off": False,
}

# 人物像素材（气候弹窗左侧预览 + 场景内活动/烟花发射）
_PERSONA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets", "persona_hippo.jpg")
_PERSONA_DIR = os.path.join(os.path.dirname(_PERSONA_PATH), "personas")


def _persona_file(cfg=None):
    """当前人物头像：优先配置里选中的（多选时取第一个），其次内置默认头像。"""
    cfg = cfg or {}
    for p in (cfg.get("persona_list") or []):
        if p and os.path.isfile(str(p)):
            return str(p)
    p = str(cfg.get("persona_img") or "")
    if p and os.path.isfile(p):
        return p
    return _PERSONA_PATH


def _persona_paths(cfg=None):
    """当前入景头像：支持多选，返回去重后的绝对路径列表（无选择时用默认头像）。"""
    cfg = cfg or {}
    out, seen = [], set()
    for p in (cfg.get("persona_list") or []):
        ap = os.path.abspath(str(p))
        if os.path.isfile(ap) and ap not in seen:
            out.append(ap)
            seen.add(ap)
    if not out:
        out = [os.path.abspath(_persona_file(cfg))]
    return out[:9]


def _persona_list():
    """头像库：内置 personas 目录 + 默认头像。"""
    out = []
    try:
        if os.path.isdir(_PERSONA_DIR):
            for f in sorted(os.listdir(_PERSONA_DIR)):
                if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    out.append(os.path.join(_PERSONA_DIR, f))
    except Exception:
        pass
    out.insert(0, _PERSONA_PATH)
    return out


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
    """柔和雨声：粉红噪声 + 缓慢起伏，避免刺耳颗粒。"""
    secs = 8
    n = secs * SR
    t = np.arange(n) / SR
    base = np.random.randn(n)
    if var in ("毛毛雨", "小雨"):
        x = _lp(base, 14) * 0.42
    elif var in ("暴雨", "对流雨"):
        x = _lp(base, 8) * 0.72
    elif var == "梅雨":
        x = _lp(base, 18) * 0.55
        x *= 0.7 + 0.3 * np.sin(2 * math.pi * 0.1 * t)
    elif var == "太阳雨":
        x = _lp(base, 12) * 0.45
    else:
        x = _lp(base, 10) * 0.6
    # 缓慢的雨势起伏
    x *= 0.82 + 0.18 * np.sin(2 * math.pi * 0.07 * t + 0.6)
    # 极轻雨滴点缀
    drops = (np.random.rand(n) > 0.9996).astype(np.float32)
    drops = np.convolve(drops, np.exp(-np.arange(240) / 90), mode="same")
    x = x + drops * (0.05 if level < 70 else 0.09)
    return _norm(x, 0.34)


def _wind_loop(var="微风", level=60):
    """柔和风声：阵风包络 + 低音量呼啸，不刺耳。"""
    secs = 8
    n = secs * SR
    t = np.arange(n) / SR
    base = _lp(np.random.randn(n), 26)
    gust = 0.5 + 0.5 * (0.5 + 0.5 * np.sin(2 * math.pi * 0.075 * t))
    if var == "台风":
        gust = gust * (1.0 + 0.5 * np.sin(2 * math.pi * 0.18 * t) ** 2)
        whistle = np.sin(2 * math.pi * 540 * t) * 0.025
    elif var == "飓风":
        gust = gust * 1.15
        whistle = np.sin(2 * math.pi * 620 * t) * 0.032
    elif var == "龙卷风":
        whistle = np.sin(2 * math.pi * (260 + 140 * np.sin(2 * math.pi * 0.3 * t)) * t) * 0.05
    elif var == "沙尘暴":
        whistle = _lp(np.random.randn(n), 6) * 0.08
    elif var == "海风":
        whistle = np.sin(2 * math.pi * 380 * t) * 0.012
    else:
        whistle = np.sin(2 * math.pi * 460 * t) * 0.01
    x = base * gust * 0.9 + whistle
    return _norm(x, 0.3)


def _snow_loop(var="小雪", level=60):
    n = 8 * SR
    t = np.arange(n) / SR
    x = _lp(np.random.randn(n), 34) * 0.16
    if var in ("暴雪", "大雪"):
        x = x * 1.7 + _lp(np.random.randn(n), 20) * 0.22
    if var == "冰雹":
        tick = (np.random.rand(n) > 0.9992).astype(np.float32)
        tick = np.convolve(tick, np.exp(-np.arange(650) / 130), mode="same")
        x = x + tick * 0.35
    if var == "冻雨":
        tick = (np.random.rand(n) > 0.9995).astype(np.float32)
        tick = np.convolve(tick, np.exp(-np.arange(400) / 90), mode="same")
        x = x + tick * 0.2
    x *= 0.8 + 0.2 * np.sin(2 * math.pi * 0.06 * t)
    return _norm(x, 0.26)


def _fog_loop(var="薄雾", level=60):
    n = 8 * SR
    t = np.arange(n) / SR
    x = _lp(np.random.randn(n), 56) * 0.09
    x *= 0.65 + 0.35 * np.sin(2 * math.pi * 0.045 * t)
    if var in ("浓雾", "霾"):
        x = x * 1.3
    return _norm(x, 0.18)


def _festival_loop(var="过年鞭炮", level=60):
    """节庆：鞭炮噼啪 + 远处烟花低鸣。"""
    n = 8 * SR
    t = np.arange(n) / SR
    x = _lp(np.random.randn(n), 24) * 0.05
    pops = np.zeros(n, dtype=np.float32)
    rate = 0.0035 if level < 60 else (0.006 if level < 85 else 0.009)
    idx = np.where(np.random.rand(n) > 1 - rate)[0]
    for i in idx:
        ln = min(n - i, int(0.09 * SR))
        env = np.exp(-np.arange(ln) / (0.016 * SR))
        f = np.random.uniform(900, 1800)
        pops[i:i + ln] += (np.sin(2 * math.pi * f * np.arange(ln) / SR)
                           * env * np.random.uniform(0.25, 0.55))
    x = x + pops + _lp(np.random.randn(n), 40) * 0.03
    return _norm(x, 0.42)


def _beach_loop(var="热带海滩", level=60):
    """海滩：缓慢海浪拍岸 + 轻柔海风。"""
    n = 8 * SR
    t = np.arange(n) / SR
    surf = _lp(np.random.randn(n), 18) * 0.32
    swell = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(2 * math.pi * 0.11 * t))
    x = surf * swell + _lp(np.random.randn(n), 30) * 0.06
    # 浪花拍岸的低频冲击
    hits = (np.sin(2 * math.pi * 0.11 * t) > 0.96).astype(np.float32)
    x += _lp(hits, 6) * 0.22
    return _norm(x, 0.3)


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
    return _norm(low + rumble + crackle * crack, 0.58)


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


# ════════════════ 气候配乐（公有领域/原创旋律，程序化合成） ════════════════
MUSIC = {
    # 命运交响曲（贝多芬，公有领域）— 狂风暴雨/雷暴
    "storm": (104, [("G4", .5), ("G4", .5), ("G4", .5), ("Eb4", 2), ("R", .4),
                    ("F4", .5), ("F4", .5), ("F4", .5), ("D4", 2), ("R", .4),
                    ("G4", .5), ("G4", .5), ("G4", .5), ("Eb4", 2), ("R", .4),
                    ("Ab4", .5), ("Ab4", .5), ("Ab4", .5), ("F4", 2), ("R", .4),
                    ("Bb4", .5), ("Bb4", .5), ("Bb4", .5), ("G4", 2), ("R", .4)]),
    # 莫斯科郊外的晚上（舒缓）— 微风/小雨
    "moscow": (66, [("A4", 1.5), ("C5", .5), ("E5", 1), ("D5", 1), ("C5", 1),
                    ("A4", 1.5), ("C5", .5), ("E5", 1), ("G5", 1.5), ("E5", .5),
                    ("D5", 1), ("C5", 1), ("B4", 1), ("A4", 1.5), ("B4", .5),
                    ("C5", 1), ("D5", 1), ("E5", 1), ("D5", 1.5), ("C5", .5),
                    ("A4", 3), ("R", .5)]),
    # 贝多芬《月光》琶音（公有领域）— 雾
    "clair": (54, [("C4", 1), ("E4", 1), ("G#4", 1), ("C5", 1), ("G#4", 1),
                   ("E4", 1), ("C4", 1), ("E4", 1), ("A4", 1), ("C5", 1),
                   ("E5", 1), ("C5", 1), ("A4", 1), ("E4", 1)]),
    # 维瓦尔第《春》主题（公有领域）— 晴
    "spring": (88, [("E5", .5), ("G#5", .5), ("G#5", .5), ("G#5", .5),
                    ("F#5", .5), ("E5", .5), ("B4", 1.5), ("R", .5),
                    ("E5", .5), ("F#5", .5), ("G#5", .5), ("F#5", .5),
                    ("E5", .5), ("B4", 1.5), ("R", .5)]),
    # 铃儿响叮当（公有领域）— 暴雪
    "jingle": (108, [("E4", 1), ("E4", 1), ("E4", 2), ("E4", 1), ("E4", 1),
                     ("E4", 2), ("E4", 1), ("G4", 1), ("C4", 1.5), ("D4", .5),
                     ("E4", 4)]),
    # 勃拉姆斯摇篮曲（公有领域）— 雪/夜
    "lullaby": (62, [("F4", 1), ("F4", 1), ("G4", 2), ("F4", 1), ("Bb4", 1),
                     ("A4", 2), ("F4", 1), ("F4", 1), ("G4", 1), ("F4", 1),
                     ("C5", 1), ("Bb4", 2)]),
    # 原创五声音阶慢板 — 晚霞/晴好
    "nocturne": (60, [("C5", 1), ("D5", 1), ("E5", 1.5), ("D5", .5),
                      ("C5", 1), ("A4", 1), ("G4", 2), ("A4", 1), ("C5", 1),
                      ("D5", 1.5), ("C5", .5), ("A4", 1), ("G4", 2)]),
    # 原创五声音阶喜庆旋律 — 节庆/过年
    "festive": (120, [("E5", 1), ("D5", .5), ("E5", .5), ("G5", 1), ("A5", 1),
                      ("G5", 1), ("E5", 1), ("D5", 1), ("C5", 1), ("D5", .5),
                      ("E5", .5), ("G5", 1), ("E5", 2), ("R", .5), ("A5", 1),
                      ("G5", .5), ("E5", .5), ("D5", 1), ("E5", 1), ("G5", 2)]),
}


def _music_path(key):
    try:
        from ui.firework_audio import _melody, _write_wav
    except Exception:
        return ""
    bpm, seq = MUSIC.get(key) or MUSIC["nocturne"]
    d = os.path.join(os.path.expanduser("~"), ".cache", "deepsea_climate")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = tempfile.gettempdir()
    p = os.path.join(d, f"music_{key}.wav")
    if not os.path.exists(p):
        try:
            _write_wav(p, _melody(bpm, seq) * 0.9)
        except Exception as e:
            print(f"[气候] 配乐合成失败 {key}: {e}", flush=True)
            return ""
    return p


def music_key_for(cfg):
    """按天气挑选配乐（支持人工对应表指定 music_key）。"""
    if cfg.get("music_key"):
        return cfg["music_key"]
    kind = cfg.get("weather", "rain")
    var = (cfg.get("variant") or {}).get(kind, "")
    lvl = int(cfg.get("intensity", 60))
    if kind == "scene":
        return SCENE_MUSIC.get(var, "nocturne")
    if kind == "festival":
        return "festive"
    if kind == "beach":
        return "nocturne"
    if kind in ("thunder", "lightning"):
        return "storm"
    if kind == "rain":
        if lvl >= 75 or var in ("暴雨", "对流雨"):
            return "storm"
        if lvl >= 55:
            return "moscow"
        return "moscow"
    if kind == "wind":
        if lvl >= 72 or var in ("台风", "飓风", "龙卷风", "沙尘暴"):
            return "storm"
        return "moscow"
    if kind == "snow":
        if var in ("暴雪", "大雪"):
            return "jingle"
        return "lullaby"
    if kind == "fog":
        return "clair"
    if var == "晚霞":
        return "nocturne"
    if var in ("彩虹", "晴"):
        return "spring"
    return "nocturne"


class ClimateAudio:
    """气候环境音：柔和环境音 + 场景配乐 + 雷声/闪电一次性音效。"""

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
        self._m_playing = False
        self._m_proc = None
        self._m_thread = None
        self.music_on = True
        # 所有 afplay 子进程集中登记：关闭/静音时统一终止，
        # 避免线程竞态留下无句柄的进程导致音乐关不掉
        self._lock = threading.Lock()
        self._procs = []
        self._m_procs = []

    # ── 音频文件 ──
    def _path(self, kind, var, level):
        if kind == "scene":
            kind, var = SCENE_AUDIO.get(var, ("wind", "微风"))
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
                elif kind == "festival":
                    data = _festival_loop(var, level)
                elif kind == "beach":
                    data = _beach_loop(var, level)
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
        """按配置开始循环环境音与配乐（尊重 cfg 里的 sound / music 开关）"""
        self.stop()
        if not self.enabled:
            return
        sound_on = bool(cfg.get("sound", True))
        music_on = bool(cfg.get("music", True)) and self.music_on
        if not sound_on:
            # 用户已关掉环境音：不要再起底噪，只在需要时放配乐
            if music_on:
                self.start_music(cfg)
            return
        kind = cfg.get("weather", "rain")
        var = (cfg.get("variant") or {}).get(kind, "")
        level = int(cfg.get("intensity", 60))
        if kind in ("thunder", "lightning", "clear"):
            # 雷/电/晴：仅播放柔和空气底噪
            path = self._path("fog", "薄雾", 40)
        else:
            path = self._path(kind, var, level)
        if path:
            self._playing = True
            self._thread = threading.Thread(target=self._loop, args=(path,),
                                            daemon=True)
            self._thread.start()
        if self.music_on and cfg.get("music", True):
            self.start_music(cfg)

    def start_music(self, cfg):
        self.stop_music()
        if not self.enabled or not self.music_on:
            return
        key = music_key_for(cfg)
        self._m_playing = True
        self._m_thread = threading.Thread(target=self._music_worker,
                                          args=(key,), daemon=True)
        self._m_thread.start()

    def _music_worker(self, key):
        p = _music_path(key)
        if p and self._m_playing:
            self._music_loop(p)

    def _music_loop(self, path):
        while True:
            with self._lock:
                if not self._m_playing:
                    break
                try:
                    p = subprocess.Popen(
                        ["afplay", "-v", "0.22", path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                except Exception:
                    break
                self._m_proc = p
                self._m_procs.append(p)
            while True:
                with self._lock:
                    alive = self._m_playing and p.poll() is None
                if not alive:
                    break
                time.sleep(0.1)
            if not self._m_playing:
                break

    def stop_music(self):
        self._m_playing = False
        with self._lock:
            procs = list(self._m_procs)
            if self._m_proc is not None:
                procs.append(self._m_proc)
            self._m_procs = []
            self._m_proc = None
        for p in procs:
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass

    def _loop(self, path):
        while True:
            with self._lock:
                if not self._playing:
                    break
                try:
                    p = subprocess.Popen(
                        ["afplay", "-v", "0.30", path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                except Exception:
                    break
                self._proc = p
                self._procs.append(p)
            while True:
                with self._lock:
                    alive = self._playing and p.poll() is None
                if not alive:
                    break
                time.sleep(0.1)
            if not self._playing:
                break

    def stop(self):
        self._playing = False
        self._m_playing = False
        with self._lock:
            procs = (list(self._procs) + list(self._m_procs)
                     + list(self._shots))
            for x in (self._proc, self._m_proc):
                if x is not None:
                    procs.append(x)
            self._procs, self._m_procs, self._shots = [], [], []
            self._proc = self._m_proc = None
        for p in procs:
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass

    def thunder(self, var="远雷"):
        if not self.enabled:
            return
        p = self._path("thunder", var, 60)
        if p:
            self._shot(p, 0.42)

    def zap(self, var="云闪"):
        if not self.enabled:
            return
        p = self._path("lightning", var, 60)
        if p:
            self._shot(p, 0.3)

    def _shot(self, path, vol):
        try:
            with self._lock:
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
        self.fx = []
        self.rockets = []
        self.scene_state = {}
        self._scene_key = None
        self._persona_imgs = {}
        self._persona_t0 = 0.0
        self._last_w = 0
        self._last_h = 0
        self._fx_next = 0.2
        self._t = 0.0
        self._next_bolt = random.uniform(0.6, 2.2)
        self._spawn()
        _register_overlay(self)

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
        elif kind == "festival":
            self.fx = []
            self.rockets = []
            self._fx_next = 0.2
        if kind == "clear" and self.cfg.get("variant", {}).get("clear") in (
                "晴", "晚霞"):
            self.stars = [[random.uniform(0, w), random.uniform(0, h * 0.55),
                           random.uniform(0.6, 1.8)] for _ in range(90)]

    # ── 控制 ──
    def start(self):
        if self._running or getattr(self, "_off", False):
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
        self._off = bool(self.cfg.get("off"))
        try:
            self._persona_imgs.clear()   # 头像可能已更换，清空缓存
        except Exception:
            pass
        self._init_particles()

    # ── 绘制 ──
    def _elem_bg_key(self):
        """当前生效的元素背景 key（单选，取第一个非空）"""
        var = self.cfg.get("variant") or {}
        for k in EXTRA_ORDER:
            if var.get(k):
                return k
        return None

    def _elem_bg_photo(self, key, w, h, item=""):
        """加载元素背景图（等比铺满画布）

        优先用该元素的专属背景 `climate_bg/<key>_<元素>.jpg`；
        没有时退回分类代表图，并用确定性「取景+色调」区分同类不同项；
        同时后台请求生成专属背景（生成完成后自动重画）。
        """
        cache = getattr(self, "_bg_imgs", None)
        if cache is None:
            cache = self._bg_imgs = {}
        item = (item or "").strip()
        dedicated = _item_bg_ready(key, item)
        if not dedicated and item and self.cfg.get("auto_item_bg", True):
            _request_item_bg(key, item)      # 懒生成专属背景
        ck = (key, item, w, h, dedicated)
        if ck in cache:
            return cache[ck]
        path = _item_bg_file(key, item) if dedicated \
            else os.path.join(_BG_DIR, f"{key}.jpg")
        if not os.path.exists(path):
            return None
        try:
            from PIL import Image, ImageTk
            im = Image.open(path).convert("RGB")
            iw, ih = im.size
            if dedicated:                     # 专属图：原图铺满，不做抖动
                zoom, px, py = 1.0, 0.0, 0.0
                hsh = 0
            else:
                hsh = abs(hash(item)) if item else 0
                zoom = 1.0 + ((hsh >> 3) % 21) / 100.0    # 1.00~1.20 取景松紧
                px = (((hsh >> 7) % 13) - 6) / 100.0      # 横向平移 ±6%
                py = (((hsh >> 11) % 11) - 5) / 100.0     # 纵向平移 ±5%
            s = max(w / iw, h / ih) * zoom
            im = im.resize((max(w, int(iw * s)), max(h, int(ih * s))),
                           Image.LANCZOS)
            iw, ih = im.size
            x = int((iw - w) / 2 + px * w)
            y = int((ih - h) / 2 + py * h)
            x = max(0, min(iw - w, x))
            y = max(0, min(ih - h, y))
            im = im.crop((x, y, x + w, y + h))
            if item and not dedicated:                     # 每项轻微色调差异
                fr = 0.93 + ((hsh >> 2) % 13) / 100.0
                fg_ = 0.95 + ((hsh >> 5) % 9) / 100.0
                fb = 0.93 + ((hsh >> 9) % 13) / 100.0
                r_, g_, b_ = im.split()
                r_ = r_.point(lambda v: min(255, int(v * fr)))
                g_ = g_.point(lambda v: min(255, int(v * fg_)))
                b_ = b_.point(lambda v: min(255, int(v * fb)))
                im = Image.merge("RGB", (r_, g_, b_))
            ph = ImageTk.PhotoImage(im)
            cache.clear()            # 只保留当前一张，避免内存膨胀
            cache[ck] = ph
            return ph
        except Exception as e:  # noqa: BLE001
            print(f"[气候] 背景图加载失败 {path}: {e}", flush=True)
            return None

    def _draw_bg(self, w, h):
        c = self.cv
        c.delete("climbg")
        key = self._elem_bg_key()
        if key and self._draw_elem_bg(c, w, h, key):
            return
        season = self.cfg.get("season", "春")
        top, bot = SEASON_COLORS.get(season, SEASON_COLORS["春"])
        bands = 36
        for i in range(bands):
            f = i / (bands - 1)
            col = _mix(top, bot, f ** 0.9)
            c.create_rectangle(0, h * i / bands, w, h * (i + 1) / bands + 1,
                               fill=col, outline="", tags="climbg")
        # 地平线柔光
        c.create_oval(-w * 0.3, h * 0.78, w * 1.3, h * 1.35,
                      fill=_mix(bot, "#ffffff", 0.18), outline="",
                      stipple="gray12", tags="climbg")
        # 暗角，增加层次
        vw, vh = max(60, w // 7), max(50, h // 7)
        for x0, y0, x1, y1 in ((0, 0, vw, h), (w - vw, 0, w, h),
                               (0, 0, w, vh), (0, h - vh, w, h)):
            c.create_rectangle(x0, y0, x1, y1, fill="#000000",
                               outline="", stipple="gray12", tags="climbg")
        c.tag_lower("climbg")

    def _draw_elem_bg(self, c, w, h, key):
        """元素背景图铺满画布（替换季节渐变 / 场景背景），加底部压暗保证可读"""
        item = (self.cfg.get("variant") or {}).get(key, "")
        ph = self._elem_bg_photo(key, w, h, item)
        if ph is None:
            return False
        c.create_image(0, 0, image=ph, anchor="nw", tags="climbg")
        for i in range(9):          # 底部渐变压暗
            c.create_rectangle(0, h * (0.74 + 0.03 * i), w, h,
                               fill="#000000", outline="",
                               stipple="gray12" if i < 5 else "gray25",
                               tags="climbg")
        vw, vh = max(70, w // 8), max(60, h // 8)
        for x0, y0, x1, y1 in ((0, 0, vw, h), (w - vw, 0, w, h),
                               (0, 0, w, vh)):   # 左右/顶部暗角
            c.create_rectangle(x0, y0, x1, y1, fill="#000000", outline="",
                               stipple="gray12", tags="climbg")
        if item:                       # 左下角标注当前元素背景
            label = EXTRA_KINDS.get(key, ("", []))[0]
            txt = f"🖼 {label} {item}"
            c.create_text(18, h - 18, text=txt, anchor="sw", fill="#000000",
                          font=("PingFang SC", 13, "bold"), tags="climbg")
            c.create_text(17, h - 19, text=txt, anchor="sw", fill="#ffe082",
                          font=("PingFang SC", 13, "bold"), tags="climbg")
        c.tag_lower("climbg")
        return True

    def _tick(self):
        if not self._running:
            return
        if getattr(self, "_off", False):      # 已在设置里「关闭全部气候效果」
            self._running = False
            try:
                self.cv.delete("climate")
                self.cv.delete("climbg")
            except Exception:  # noqa: BLE001
                pass
            return
        c = self.cv
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50 or h < 50:
            self._after = c.after(60, self._tick)
            return
        self._last_w, self._last_h = w, h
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
        elif kind == "festival":
            self._draw_festival(c, w, h, level, var)
        elif kind == "beach":
            self._draw_beach(c, w, h, var)
        elif kind == "scene" and not self._elem_bg_key():
            # 元素背景优先：选中元素时不再画程序化场景
            if self._scene_key != var:
                self._scene_key = var
                self.scene_state = {}
            draw_scene(c, w, h, var, level, self._t, self.scene_state)
        # 人物入景（活动 / 烟花发射）
        self._draw_persona(c, w, h)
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

    # ── 人物入景 ──
    def persona_pos(self):
        """人物在画布中的归一化位置 (x, y)，无人物时返回 None。

        供表情包「跟随人物」跟拍取景使用；只读数值，可在录制线程调用。
        """
        mode = self.cfg.get("persona", "off")
        w, h = self._last_w, self._last_h
        if mode not in ("walk", "firework") or w <= 1 or h <= 1:
            return None
        if mode == "walk":
            cyc = (self._t / 16.0) % 2.0
            tri = cyc if cyc <= 1 else 2 - cyc
            x = w * (0.08 + 0.84 * tri)
            y = h * 0.86
        else:
            ph = self._t % 5.2
            x = w * 0.5
            if ph < 1.25:
                y = (h - 40) - (h - 40 - h * 0.26) * ((ph / 1.25) ** 0.85)
            else:
                y = h * 0.26
        return (x / w, y / h)

    def _persona_photo(self, height, flip=False, path=None):
        """人物像：等比缩放 + 圆角卡片 + 金色描边，带缓存。"""
        path = path or _persona_file(self.cfg)
        key = (int(height), bool(flip), path)
        if key in self._persona_imgs:
            return self._persona_imgs[key]
        from PIL import Image, ImageDraw, ImageTk
        img = Image.open(path)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (12, 18, 28))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        nw = max(1, int(img.width * height / img.height))
        img = img.resize((nw, int(height)), Image.LANCZOS)
        if flip:
            img = img.transpose(Image.FLIP_LEFT_RIGHT)
        rad = max(8, int(height) // 8)
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, img.size[0] - 1, img.size[1] - 1],
            radius=rad, fill=255)
        card = Image.new("RGBA", img.size, (0, 0, 0, 0))
        card.paste(img, (0, 0), mask)
        ImageDraw.Draw(card).rounded_rectangle(
            [0, 0, img.size[0] - 1, img.size[1] - 1], radius=rad,
            outline=(255, 213, 79, 255), width=max(2, int(height) // 45))
        photo = ImageTk.PhotoImage(card)
        self._persona_imgs[key] = photo
        return photo

    def _draw_persona(self, c, w, h):
        """绘制入景人物：支持多头像（头像库多选）同时出现。"""
        mode = self.cfg.get("persona", "off")
        if mode not in ("walk", "firework"):
            return
        paths = _persona_paths(self.cfg)
        n = len(paths)
        try:
            hgt = int(max(80, min(150, h * 0.24)) // 10 * 10)
        except Exception:
            return
        for idx, path in enumerate(paths):
            try:
                img = self._persona_photo(hgt, False, path)
                img_f = self._persona_photo(hgt, True, path)
            except Exception:
                continue
            if mode == "walk":
                # 往返漫步：三角波 + 上下轻微起伏 + 影子（多头像相位错开）
                cyc = (self._t / 16.0 + idx * (2.0 / n)) % 2.0
                tri = cyc if cyc <= 1 else 2 - cyc
                x = w * (0.08 + 0.84 * tri)
                y = (h * (0.86 - (idx % 2) * 0.05)
                     + math.sin(self._t * 5.5 + idx) * 4)
                c.create_oval(x - hgt * 0.34, y - 8, x + hgt * 0.34, y + 4,
                              fill="#000000", outline="", stipple="gray25",
                              tags="climate")
                c.create_image(x, y, image=img_f if cyc > 1 else img,
                               anchor="s", tags="climate")
            else:
                self._firework_persona(c, w, h, img, idx, n)

    def _firework_persona(self, c, w, h, img, idx, n):
        """烟花发射：升空 → 爆裂 → 等待（多头像并排错峰升空）。"""
        period = 5.2
        ph = (self._t + idx * 0.9) % period
        cx = w * (0.5 + (idx - (n - 1) / 2) * 0.16)
        top_y = h * 0.26
        if ph < 1.25:
            prog = ph / 1.25
            y = (h - 40) - (h - 40 - top_y) * (prog ** 0.85)
            for i in range(9):
                yy = y + i * 15
                r = max(1.0, 3.2 - i * 0.3)
                c.create_oval(cx - r, yy - r, cx + r, yy + r,
                              fill="#ffd54f" if i % 2 else "#ffab40",
                              outline="", tags="climate")
            c.create_image(cx, y, image=img, anchor="s",
                           tags="climate")
        elif ph < 3.6:
            el = ph - 1.25
            cols = ("#ff5252", "#ffd54f", "#4fc3f7", "#b39ddb",
                    "#80cbc4", "#f48fb1")
            for i in range(30):
                ang = i * (math.tau / 30)
                sp = 95 + (i % 5) * 22
                px = cx + math.cos(ang) * sp * el
                py = (top_y + math.sin(ang) * sp * el
                      + 55 * el * el)
                r = max(1.0, 4.2 - el * 1.1)
                c.create_oval(px - r, py - r, px + r, py + r,
                              fill=cols[i % len(cols)], outline="",
                              tags="climate")
            if el < 0.3:
                c.create_oval(cx - 26, top_y - 26, cx + 26,
                              top_y + 26, fill="#ffffff", outline="",
                              stipple="gray50", tags="climate")

    def _draw_rain(self, c, w, h, level, var):
        speed = {"毛毛雨": 0.5, "小雨": 0.7, "中雨": 1.0, "大雨": 1.3,
                 "暴雨": 1.7, "梅雨": 0.9, "太阳雨": 0.9,
                 "对流雨": 1.5}.get(var, 1.0)
        slant = 2.6 if var in ("暴雨", "对流雨") else 1.6
        col = {"梅雨": "#a9c4d4", "毛毛雨": "#c3dceb",
               "暴雨": "#9ec9e6", "对流雨": "#a6d0ea"}.get(var, "#b7d9ea")
        for d in self.drops:
            d[0] += slant * speed
            d[1] += d[3] * speed
            if d[1] > h:
                d[1] = random.uniform(-60, -10)
                d[0] = random.uniform(-h * 0.3, w)
            c.create_line(d[0], d[1], d[0] - slant * 1.6, d[1] - d[2] * 0.8,
                          fill=col, width=1, tags="climate")
        # 地面涟漪
        if var not in ("毛毛雨",):
            for i in range(9):
                rx = (self._t * 26 * (1 + i % 3) + i * 191) % (w + 40) - 20
                ry = h * (0.88 + 0.09 * ((i * 37) % 10) / 10)
                rr = 6 + 4 * math.sin(self._t * 1.6 + i)
                c.create_arc(rx - rr, ry - 2, rx + rr, ry + 5,
                             start=200, extent=140, style="arc",
                             outline=col, width=1, tags="climate")

    def _draw_snow(self, c, w, h, level, var):
        speed = {"小雪": 0.7, "中雪": 1.0, "大雪": 1.3, "暴雪": 1.7,
                 "雨夹雪": 1.1, "冻雨": 1.4, "冰雹": 2.2,
                 "飘雪": 0.8}.get(var, 1.0)
        hail = var == "冰雹"
        for i, f in enumerate(self.flakes):
            f[4] += 0.05
            f[0] += math.sin(f[4]) * 0.9
            f[1] += f[3] * speed
            if f[1] > h or f[0] < -10 or f[0] > w + 10:
                f[0] = random.uniform(0, w)
                f[1] = random.uniform(-40, -10)
            r = (3.2 if hail else f[2] * 0.9)
            col = "#dfeefc" if hail else "#f6fbff"
            x, y = f[0], f[1]
            if i % 7 == 0 and not hail:
                # 六角雪花
                for k in range(3):
                    a = math.pi * k / 3 + self._t * 0.02
                    c.create_line(x - r * 2 * math.cos(a),
                                  y - r * 2 * math.sin(a),
                                  x + r * 2 * math.cos(a),
                                  y + r * 2 * math.sin(a),
                                  fill=col, width=1, tags="climate")
            else:
                c.create_oval(x - r, y - r, x + r, y + r, fill=col,
                              outline="", tags="climate")

    def _draw_wind(self, c, w, h, level, var):
        col = "#b9d3e2"
        if var == "沙尘暴":
            col = "#d2b183"
        strong = var in ("台风", "飓风", "龙卷风", "大风")
        for s in self.streaks:
            s[0] += s[3] * (1.3 + level / 70)
            if s[0] > w + 80:
                s[0] = -random.uniform(30, 200)
                s[1] = random.uniform(0, h)
            x, y, ln = s[0], s[1], s[2]
            c.create_line(x, y, x - ln * .35, y - 4 + math.sin(self._t + y) * 3,
                          x - ln * .7, y + 2, x - ln, y - 2,
                          fill=col, width=1 + (1 if strong else 0),
                          smooth=True, tags="climate")
        # 飘叶 / 花瓣
        season = self.cfg.get("season", "春")
        leaf = {"春": "#f4b6c2", "夏": "#9ccc9c", "秋": "#e0b06a",
                "冬": "#cfd8dc"}.get(season, "#cfd8dc")
        if var == "沙尘暴":
            leaf = "#cbb08a"
        for i in range(16 if level > 60 else 8):
            x = (self._t * 110 * (1 + i % 3) + i * 137) % (w + 80) - 40
            y = (i * 71 + self._t * 26 * (1 + i % 2)
                 + 10 * math.sin(self._t * 1.2 + i)) % h
            c.create_oval(x, y, x + 5, y + 3, fill=leaf, outline="",
                          tags="climate")

    def _draw_fog(self, c, w, h, level, var):
        alpha = {"薄雾": 1, "浓雾": 2, "霾": 2, "平流雾": 1}.get(var, 1)
        tone = "#c3ccd4" if var != "霾" else "#bdb49f"
        for band in self.fog:
            band[0] += 0.28 * alpha
            if band[0] > w:
                band[0] = -band[2]
            c.create_oval(band[0], band[1] - band[3], band[0] + band[2],
                          band[1] + band[3], fill=tone, outline="",
                          stipple="gray12" if alpha == 1 else "gray25",
                          tags="climate")
        # 低层雾带
        for i in range(4):
            y = h * (0.62 + i * 0.08) + 6 * math.sin(self._t * 0.3 + i)
            c.create_rectangle(0, y, w, y + 26, fill=tone, outline="",
                               stipple="gray12", tags="climate")

    def _draw_bolts(self, c, w, h, level, var, kind):
        self._next_bolt -= 0.033
        if self._next_bolt <= 0:
            self._next_bolt = random.uniform(1.6, 4.5) * (100 / max(20, level))
            pts = _bolt_points(random.uniform(w * 0.15, w * 0.85), 0,
                              random.uniform(h * 0.45, h * 0.85), w, h)
            self.bolts.append([pts, 3])
            self._flash = min(0.7, 0.35 + level / 260)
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
            flat = [v for p in pts for v in p]
            c.create_line(*flat, fill="#e3f2fd", width=7,
                          stipple="gray25", tags="climate")
            c.create_line(*flat, fill="#fffde7", width=3, tags="climate")
            c.create_line(*flat, fill="#ffffff", width=1, tags="climate")
            life -= 1
            if life > 0:
                alive.append([pts, life])
        self.bolts = alive

    def _festival_burst(self, x, y, hue, level, var):
        """礼花爆裂：多色牡丹 + 长拖尾柳枝 + 中心闪光。"""
        if var == "过年鞭炮":
            palette = ("#ff5252", "#ffd54f", "#ff8a65", "#fff59d")
        elif var == "烟花大会":
            palette = ("#4fc3f7", "#e1bee7", "#69f0ae", "#ffd54f",
                       "#f48fb1", "#ffffff")
        else:
            palette = ("#ff5252", "#ffd54f", "#4fc3f7", "#ba68c8",
                       "#69f0ae", "#ffab40")
        n = random.randint(20, 32) + int(level / 12)
        for _ in range(n):
            a = random.uniform(0, 2 * math.pi)
            sp = random.uniform(1.4, 4.8) * (1 + level / 280)
            willow = var != "过年鞭炮" and random.random() < 0.4
            self.fx.append({
                "x": x, "y": y,
                "vx": math.cos(a) * sp * (0.55 if willow else 1.0),
                "vy": math.sin(a) * sp * (0.55 if willow else 1.0),
                "life": random.uniform(1.2, 1.6) if willow
                else random.uniform(0.65, 1.0),
                "color": (random.choice(palette) if random.random() > 0.2
                          else hue),
                "r": random.uniform(1.3, 2.4),
                "g": 0.012 if willow else 0.06,
                "px": None, "py": None,
            })
        self.fx.append({"x": x, "y": y, "vx": 0.0, "vy": 0.0,
                        "life": 0.35, "color": "#ffffff", "r": 8.0,
                        "g": 0.0, "px": None, "py": None})

    def _draw_festival(self, c, w, h, level, var):
        """过年鞭炮 / 烟花大会：礼花升空 + 拖尾 + 多色爆裂 + 灯笼。"""
        # 1) 发射礼花火箭（强度越高越密）
        self._fx_next -= 0.033
        if self._fx_next <= 0:
            self._fx_next = random.uniform(0.35, 0.9) * (
                70 / max(35, level))
            rx = random.uniform(w * 0.10, w * 0.90)
            hue = random.choice(("#ff5252", "#ffd54f", "#4fc3f7",
                                 "#ba68c8", "#69f0ae", "#ffab40"))
            self.rockets.append({
                "x": rx, "y": h + 4, "px": rx, "py": h + 4,
                "vy": -random.uniform(3.4, 5.2) * (1 + level / 320),
                "ty": random.uniform(h * 0.10, h * 0.42),
                "hue": hue,
            })

        # 2) 火箭升空 + 尾焰
        alive_r = []
        for r in self.rockets:
            r["px"], r["py"] = r["x"], r["y"]
            r["y"] += r["vy"]
            r["vy"] += 0.055
            for _ in range(2):
                self.fx.append({
                    "x": r["x"] + random.uniform(-1.6, 1.6),
                    "y": r["y"] + random.uniform(0, 4),
                    "vx": random.uniform(-0.6, 0.6),
                    "vy": random.uniform(0.5, 1.6),
                    "life": random.uniform(0.3, 0.55),
                    "color": "#ffb74d", "r": 1.6, "g": 0.0,
                    "px": None, "py": None,
                })
            c.create_line(r["px"], r["py"], r["x"], r["y"],
                          fill="#ffe082", width=2, tags="climate")
            c.create_oval(r["x"] - 2.2, r["y"] - 2.2, r["x"] + 2.2,
                          r["y"] + 2.2, fill="#fffde7", outline="",
                          tags="climate")
            if r["y"] <= r["ty"] or r["vy"] >= 0:
                self._festival_burst(r["x"], r["y"], r["hue"],
                                     level, var)
                continue
            alive_r.append(r)
        self.rockets = alive_r

        # 3) 爆裂粒子：拖尾 + 下落 + 渐隐
        alive = []
        for p in self.fx:
            p["px"], p["py"] = p["x"], p["y"]
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += p["g"]
            p["vx"] *= 0.985
            p["life"] -= 0.02
            if p["life"] <= 0:
                continue
            r = p["r"] * p["life"]
            if r < 0.4:
                continue
            if p["px"] is not None and p["life"] > 0.25:
                c.create_line(p["px"], p["py"], p["x"], p["y"],
                              fill=p["color"], width=1, tags="climate")
            c.create_oval(p["x"] - r, p["y"] - r, p["x"] + r,
                          p["y"] + r, fill=p["color"], outline="",
                          tags="climate")
            alive.append(p)
        self.fx = alive[:1400]

        # 4) 灯笼
        for i in range(4):
            lx = w * (0.12 + i * 0.25)
            ly = h * 0.12 + 8 * math.sin(self._t * 0.9 + i)
            c.create_line(lx, 0, lx, ly, fill="#8d6e63", width=1,
                          tags="climate")
            c.create_oval(lx - 12, ly, lx + 12, ly + 26,
                          fill="#e53935", outline="#ffd54f",
                          width=1, tags="climate")
            c.create_line(lx - 10, ly + 10, lx + 10, ly + 10,
                          fill="#ffd54f", width=1, tags="climate")

    def _draw_beach(self, c, w, h, var):
        """热带海滩度假：阳光、渐变海水、浪花、椰树、海鸥。"""
        # 海水
        sea_top = int(h * 0.55)
        bands = 12
        for i in range(bands):
            f = i / (bands - 1)
            col = _mix("#4dd0e1", "#0277bd", f)
            c.create_rectangle(0, sea_top + (h - sea_top) * i / bands, w,
                               sea_top + (h - sea_top) * (i + 1) / bands + 1,
                               fill=col, outline="", tags="climate")
        # 浪花
        for i in range(6):
            y = sea_top + 10 + i * 16
            amp = 4 + i
            pts = []
            for x in range(0, w + 20, 20):
                pts += [x, y + amp * math.sin(x / 60 + self._t * 1.2 + i)]
            c.create_line(*pts, fill="#e0f7fa", width=1, smooth=True,
                          tags="climate")
        # 太阳
        cx, cy = w * 0.76, h * 0.2
        for rr, st in ((90, "gray12"), (64, "gray25")):
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill="#fff3c4",
                          outline="", stipple=st, tags="climate")
        c.create_oval(cx - 30, cy - 30, cx + 30, cy + 30, fill="#ffe082",
                      outline="", tags="climate")
        # 椰树（左右各一）
        for sx, flip in ((w * 0.06, 1), (w * 0.94, -1)):
            base_y = h * 0.94
            top_y = h * 0.45
            c.create_line(sx, base_y, sx + flip * 14, top_y, fill="#6d4c41",
                          width=6, tags="climate")
            for k in range(5):
                a = -0.9 + k * 0.45
                ex = sx + flip * 14 + flip * 70 * math.cos(a) * 1.2
                ey = top_y + 46 * math.sin(a) - 6
                c.create_line(sx + flip * 14, top_y, ex, ey, fill="#2e7d32",
                              width=4, smooth=True, tags="climate")
        # 海鸥
        for i in range(3):
            gx = (self._t * 40 * (1 + i % 2) + i * 300) % (w + 120) - 60
            gy = h * (0.18 + i * 0.05) + 6 * math.sin(self._t + i)
            c.create_line(gx - 8, gy, gx, gy - 4, gx + 8, gy,
                          fill="#eceff1", width=2, smooth=True, tags="climate")

    def _draw_clear(self, c, w, h, var):
        if var == "晴":
            cx, cy = w * 0.78, h * 0.2
            for k, rr in ((3, 92), (2, 66), (1, 44)):
                c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                              fill="#fff3c4", outline="",
                              stipple="gray12" if k == 3 else "gray25",
                              tags="climate")
            c.create_oval(cx - 26, cy - 26, cx + 26, cy + 26,
                          fill="#ffe9a8", outline="", tags="climate")
        elif var == "晚霞":
            for i in range(12):
                f = i / 11
                c.create_rectangle(0, h * (0.3 + f * 0.28), w,
                                   h * (0.33 + f * 0.28),
                                   fill=_mix("#f7c1c8", "#8e6f9e", f),
                                   outline="", stipple="gray12",
                                   tags="climate")
            cx, cy = w * 0.24, h * 0.42
            c.create_oval(cx - 30, cy - 30, cx + 30, cy + 30,
                          fill="#ffd9a0", outline="", tags="climate")
        elif var == "彩虹":
            cols = ["#f3b6b6", "#ffd7a1", "#fbf3b0", "#bfe3bd", "#b7d7f5",
                    "#d6c4e8"]
            for i, col in enumerate(cols):
                c.create_arc(w * 0.12, h * 0.2, w * 0.88, h * 0.95,
                             start=0, extent=180, style="arc",
                             outline=col, width=8 - i, tags="climate")
        elif var == "多云":
            for i in range(5):
                x = (self._t * 20 + i * 250) % (w + 300) - 150
                y = h * (0.1 + 0.07 * (i % 3))
                for dx, dy, rw, rh in ((0, 22, 210, 64), (40, 0, 130, 66),
                                       (120, 18, 120, 54)):
                    c.create_oval(x + dx, y + dy, x + dx + rw, y + dy + rh,
                                  fill="#f2f5f7", outline="",
                                  stipple="gray25", tags="climate")
        elif var == "阴":
            c.create_rectangle(0, 0, w, h, fill="#5d7480", outline="",
                               stipple="gray25", tags="climate")
            for i in range(4):
                x = (self._t * 14 + i * 300) % (w + 300) - 150
                c.create_oval(x, h * 0.08, x + 260, h * 0.08 + 90,
                              fill="#455a64", outline="", stipple="gray25",
                              tags="climate")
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
    _was_off = bool(cfg.pop("off", None))   # 预览仍可显示；改动后才会真正重新开启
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
    btn_rec = tk.Button(bar, text="🎬 录像", bg="#00695C", fg="white",
                        relief=tk.FLAT, font=("", 11, "bold"),
                        command=lambda: _record())
    btn_rec.pack(side=tk.RIGHT, padx=4)
    tk.Button(bar, text="💟 表情", bg="#D81B60", fg="white", relief=tk.FLAT,
              font=("", 11, "bold"),
              command=lambda: _sticker()).pack(side=tk.RIGHT, padx=4)

    body = tk.Frame(win, bg="#0b1220")
    body.pack(fill=tk.BOTH, expand=True)

    # ── 左：设置（内容较多，做成可滚动面板）──
    pwrap = tk.Frame(body, bg="#0f1620", width=356)
    pwrap.pack(side=tk.LEFT, fill=tk.Y)
    pwrap.pack_propagate(False)
    pcv = tk.Canvas(pwrap, bg="#0f1620", highlightthickness=0, width=338)
    psb = tk.Scrollbar(pwrap, orient=tk.VERTICAL, command=pcv.yview)
    pcv.configure(yscrollcommand=psb.set)
    psb.pack(side=tk.RIGHT, fill=tk.Y)
    pcv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    panel = tk.Frame(pcv, bg="#0f1620")
    pwin = pcv.create_window((0, 0), window=panel, anchor="nw")
    panel.bind("<Configure>",
               lambda e: pcv.configure(scrollregion=pcv.bbox("all")))
    pcv.bind("<Configure>",
             lambda e: pcv.itemconfigure(pwin, width=e.width))

    def _panel_wheel(e):
        """鼠标在左栏时滚轮滚动设置面板。"""
        try:
            over = (pwrap.winfo_rootx() <= e.x_root
                    <= pwrap.winfo_rootx() + pwrap.winfo_width())
        except Exception:
            over = False
        if over:
            pcv.yview_scroll(-1 if getattr(e, "delta", 0) > 0 else 1, "units")

    win.bind("<MouseWheel>", _panel_wheel, add="+")
    cv = tk.Canvas(body, bg="#0b1220", highlightthickness=0)
    cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    ov = ClimateOverlay(cv, cfg, audio)
    ov.start()

    rec_state = {"stop": None, "opts": None}

    def _canvas_geo():
        return (cv.winfo_rootx(), cv.winfo_rooty(),
                cv.winfo_width(), cv.winfo_height(),
                win.winfo_screenwidth(), win.winfo_screenheight())

    def _sticker():
        """把当前场景存成微信表情：默认以人物为中心的固定框。"""
        try:
            from ui.wx_sticker import open_sticker_dialog
            open_sticker_dialog(win, _canvas_geo(), "气候表情",
                                pos_fn=ov.persona_pos)
        except Exception as e:
            print(f"[气候表情] 保存失败: {e}", flush=True)

    def _record():
        """录制当前场景（只录画面区，不含左侧控制面板）。"""
        try:
            from ui.video_record import record_window
            from ui.firework_scan import (_fresh_rec_path,
                                          _record_options_dialog)
        except Exception as e:
            print(f"[气候录像] 依赖缺失: {e}", flush=True)
            return
        stop = rec_state.get("stop")
        if stop is not None and not stop.is_set():
            stop.set()
            btn_rec.config(text="🎬 录像", bg="#00695C")
            return
        if rec_state.get("opts") is None:
            opts = _record_options_dialog(win, "录制气候场景", "气候")
            if not opts:
                return
        else:
            opts = _fresh_rec_path(rec_state["opts"], "气候")
        rec_state["opts"] = opts
        ev = threading.Event()
        rec_state["stop"] = ev
        geo = _canvas_geo()
        btn_rec.config(text="⏹ 停止", bg="#C62828")

        def worker():
            try:
                ok, msg, frames = record_window(
                    None, opts["path"], fps=opts["fps"],
                    target_h=opts["target_h"], crf=opts["crf"],
                    duration=opts["dur"], stop_event=ev, geo=geo)
                print(f"[气候录像] {'✅' if ok else '⚠'} {msg} "
                      f"{frames} 帧 → {opts['path']}", flush=True)
            finally:
                try:
                    btn_rec.config(text="🎬 录像", bg="#00695C")
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def apply(rebuild=True):
        cfg["intensity"] = int(scale.get())
        cfg.pop("off", None)            # 用户重新设置 = 解除「关闭全部效果」
        save_climate(cfg)
        if rebuild:
            ov.configure(cfg)
        notify_climate_changed(cfg)      # 同步其它已打开的气候画布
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

    # ── 人物像（左侧预览 + 入景方式）──
    tk.Label(panel, text="👤 人物入景", bg="#0f1620", fg="#4fc3f7",
             font=("", 13, "bold"), anchor="w").pack(fill=tk.X, padx=10,
                                                     pady=(12, 4))
    prow = tk.Frame(panel, bg="#0f1620")
    prow.pack(fill=tk.X, padx=10)
    thumb = {"w": None}

    def _refresh_thumb():
        """按当前头像刷新左侧预览（换头像后即时生效）。"""
        try:
            from PIL import Image, ImageTk
            _pi = Image.open(_persona_file(cfg)).convert("RGB")
            _th = 86
            _pi = _pi.resize((max(1, int(_pi.width * _th / _pi.height)), _th),
                             Image.LANCZOS)
            _thumb = ImageTk.PhotoImage(_pi)
            if thumb["w"] is None:
                lb = tk.Label(prow, bg="#0f1620", bd=1, relief=tk.SOLID)
                lb.pack(side=tk.LEFT)
                thumb["w"] = lb
            thumb["w"].config(image=_thumb)
            thumb["w"].image = _thumb
            if cnt_ref["lbl"] is not None:
                _n = len(_persona_paths(cfg))
                cnt_ref["lbl"].config(
                    text=f"当前入景头像：{_n} 个"
                         + ("（多头像同时出现）" if _n > 1 else ""))
        except Exception:
            pass

    _refresh_thumb()
    pbox = tk.Frame(prow, bg="#0f1620")
    pbox.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
    pmap = {"不出现": "off", "场景中活动": "walk", "烟花发射": "firework"}
    pvar = tk.StringVar(value={v: k for k, v in pmap.items()}.get(
        cfg.get("persona", "off"), "不出现"))

    def set_persona(_e=None):
        cfg["persona"] = pmap.get(pvar.get(), "off")
        apply()

    from tkinter import ttk as _pttk
    _pcb = _pttk.Combobox(pbox, textvariable=pvar, state="readonly",
                          values=list(pmap.keys()), font=("", 12))
    _pcb.pack(fill=tk.X)
    _pcb.bind("<<ComboboxSelected>>", set_persona)
    tk.Label(pbox, text="选中后人物会走进场景，\n或像烟花一样升空爆裂",
             bg="#0f1620", fg="#78909c", font=("", 10),
             justify=tk.LEFT, anchor="w").pack(fill=tk.X, pady=(4, 0))

    # ── 🗂 头像库：导入 / 重命名 / 删除 / 单选 / 多选（多头像一起入景）──
    pbtns = tk.Frame(panel, bg="#0f1620")
    pbtns.pack(fill=tk.X, padx=10, pady=(4, 0))
    cnt_ref = {"lbl": None}

    def _reset_persona():
        cfg.pop("persona_img", None)
        cfg["persona_list"] = []
        apply()
        _refresh_thumb()

    def _pick_persona():
        from tkinter import filedialog as _fd
        from tkinter import messagebox as _mb
        from tkinter import simpledialog as _sd
        pd = tk.Toplevel(win)
        pd.title("🗂 头像库")
        pd.configure(bg="#0f1620")
        pd.geometry("560x560")
        try:
            pd.transient(win)
            pd.grab_set()
        except Exception:
            pass
        tk.Label(pd, text="🗂 头像库（可多选，多个头像一起入景）",
                 bg="#0f1620", fg="#ffd54f",
                 font=("", 13, "bold"), anchor="w").pack(
            fill=tk.X, padx=12, pady=(10, 2))
        tk.Label(pd, text="导入会复制到 assets/personas；按住 Shift / Cmd 可多选",
                 bg="#0f1620", fg="#78909c", font=("", 10), anchor="w").pack(
            fill=tk.X, padx=12, pady=(0, 6))
        lb = tk.Listbox(pd, bg="#132033", fg="#e6edf3", font=("", 12),
                        selectbackground="#1f6feb", bd=0,
                        selectmode=tk.EXTENDED,
                        highlightthickness=0, activestyle="none")
        lb.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)
        paths = []
        hint = tk.Label(pd, text="", bg="#0f1620", fg="#8bc34a",
                        font=("", 10), anchor="w")
        hint.pack(fill=tk.X, padx=12)

        def _sels():
            return [paths[i] for i in lb.curselection() if i < len(paths)]

        def reload(sel=None):
            lb.delete(0, "end")
            paths.clear()
            cur = {os.path.abspath(p) for p in _persona_paths(cfg)}
            sel_abs = {os.path.abspath(s) for s in (sel or [])}
            for p in _persona_list():
                paths.append(p)
                ap = os.path.abspath(p)
                name = os.path.basename(p)
                if ap == os.path.abspath(_PERSONA_PATH):
                    name = "默认头像（内置）"
                lb.insert("end", ("✅ " if ap in cur else "🖼 ") + name)
                if ap in sel_abs:
                    lb.selection_set("end")
            hint.config(text=f"当前入景：{len(cur)} 个头像")

        def use_sel():
            s = _sels()
            if not s:
                hint.config(text="请先在列表里选择头像（可多选）")
                return
            cfg["persona_list"] = [os.path.abspath(p) for p in s]
            cfg["persona_img"] = os.path.abspath(s[0])
            apply()
            _refresh_thumb()
            pd.destroy()

        def import_img():
            p = _fd.askopenfilename(
                parent=pd, title="选择人物图片",
                filetypes=[("图片", "*.jpg *.jpeg *.png *.webp"),
                           ("所有文件", "*.*")])
            if not p:
                return
            try:
                os.makedirs(_PERSONA_DIR, exist_ok=True)
                ext = (os.path.splitext(p)[1] or ".jpg").lower()
                dst = os.path.join(
                    _PERSONA_DIR,
                    f"persona_{time.strftime('%Y%m%d_%H%M%S')}{ext}")
                import shutil
                shutil.copyfile(p, dst)
                reload([dst])
            except Exception as e:
                print(f"[头像库] 导入失败: {e}", flush=True)
                hint.config(text=f"导入失败：{e}")

        def rename_sel():
            s = _sels()
            if len(s) != 1:
                hint.config(text="重命名请只选 1 个头像")
                return
            p = s[0]
            if os.path.abspath(p) == os.path.abspath(_PERSONA_PATH):
                hint.config(text="内置默认头像不可改名")
                return
            old = os.path.splitext(os.path.basename(p))[0]
            new = _sd.askstring("重命名头像", "新的名称：", initialvalue=old,
                                parent=pd)
            if not new:
                return
            new = new.strip().replace(os.sep, "_")
            if not new or new == old:
                return
            dst = os.path.join(os.path.dirname(p),
                               new + os.path.splitext(p)[1])
            if os.path.exists(dst):
                hint.config(text="同名头像已存在")
                return
            try:
                os.rename(p, dst)
            except Exception as e:
                hint.config(text=f"重命名失败：{e}")
                return
            ap = os.path.abspath(p)
            cfg["persona_list"] = [
                os.path.abspath(dst) if os.path.abspath(x) == ap else x
                for x in (cfg.get("persona_list") or [])]
            if os.path.abspath(cfg.get("persona_img") or "") == ap:
                cfg["persona_img"] = os.path.abspath(dst)
            apply()
            _refresh_thumb()
            reload([dst])

        def del_sel():
            s = _sels()
            rm = [p for p in s
                  if os.path.abspath(p) != os.path.abspath(_PERSONA_PATH)]
            if not rm:
                hint.config(text="请选择要删除的头像（内置默认头像不可删）")
                return
            if not _mb.askyesno("删除头像", f"确定删除 {len(rm)} 个头像图片？",
                                parent=pd):
                return
            rms = {os.path.abspath(p) for p in rm}
            for p in rm:
                try:
                    os.remove(p)
                except Exception as e:
                    hint.config(text=f"删除失败：{e}")
            cfg["persona_list"] = [
                x for x in (cfg.get("persona_list") or [])
                if os.path.abspath(x) not in rms]
            if os.path.abspath(cfg.get("persona_img") or "") in rms:
                cfg["persona_img"] = (cfg["persona_list"][0]
                                      if cfg["persona_list"] else "")
            apply()
            _refresh_thumb()
            reload()

        row = tk.Frame(pd, bg="#0f1620")
        row.pack(fill=tk.X, padx=12, pady=(2, 10))
        tk.Button(row, text="📂 导入", bg="#1565C0", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=import_img).pack(side=tk.LEFT)
        tk.Button(row, text="✏ 重命名", bg="#6A1B9A", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=rename_sel).pack(side=tk.LEFT, padx=6)
        tk.Button(row, text="🗑 删除", bg="#C62828", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=del_sel).pack(side=tk.LEFT)
        tk.Button(row, text="✔ 应用选中", bg="#2E7D32", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=use_sel).pack(side=tk.RIGHT, padx=4)
        tk.Button(row, text="取消", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=pd.destroy).pack(side=tk.RIGHT, padx=4)
        lb.bind("<Double-1>", lambda _e: use_sel())
        reload()

    tk.Button(pbtns, text="🗂 头像库", bg="#6A1B9A", fg="white",
              relief=tk.FLAT, font=("", 10, "bold"),
              command=_pick_persona).pack(side=tk.LEFT)
    tk.Button(pbtns, text="↺ 默认", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 10, "bold"),
              command=_reset_persona).pack(side=tk.LEFT, padx=6)
    cnt_lbl = tk.Label(panel, text="", bg="#0f1620", fg="#78909c",
                       font=("", 10), anchor="w")
    cnt_lbl.pack(fill=tk.X, padx=10, pady=(2, 0))
    cnt_ref["lbl"] = cnt_lbl
    _refresh_thumb()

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
        if k == "scene":
            from tkinter import ttk as _ttk
            cb = _ttk.Combobox(grid, values=KINDS[k][1], state="readonly",
                               font=("", 11))
            cb.set(cur or KINDS[k][1][0])
            cb.pack(fill=tk.X, padx=2, pady=2)
            cb.bind("<<ComboboxSelected>>",
                    lambda e, x=cb: set_variant(k, x.get()))
            tk.Label(grid, text="30 种生活场景 · 月球/太空/大江大河/雨巷…",
                     bg="#0f1620", fg="#546e7a", font=("", 9),
                     anchor="w").pack(fill=tk.X, padx=2)
        else:
            for i, v in enumerate(KINDS[k][1]):
                bb = tk.Button(
                    grid, text=v, bg="#2e7d32" if v == cur else "#1b2735",
                    fg="white" if v == cur else "#cfd8dc", relief=tk.FLAT,
                    font=("", 11), padx=6, pady=2,
                    command=lambda x=v: set_variant(k, x))
                bb.grid(row=i // 3, column=i % 3, padx=2, pady=2,
                        sticky="ew")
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

    # ── 🖼 元素背景：景点 / 运动 / 娱乐 / 美食 / 饮料 / 宠物 / 节日 / 行动 ──
    tk.Label(panel, text="🖼 元素背景（单选，替换场景背景）", bg="#0f1620",
             fg="#4fc3f7", font=("", 13, "bold"), anchor="w").pack(
        fill=tk.X, padx=10, pady=(12, 2))
    ex_frame = tk.Frame(panel, bg="#0f1620")
    ex_frame.pack(fill=tk.X, padx=10)
    ex_note = tk.Label(panel, text="", bg="#0f1620", fg="#78909c",
                       font=("", 10), anchor="w", justify=tk.LEFT,
                       wraplength=310)
    extra_cbs = {}

    def _extra_text():
        var = cfg.get("variant") or {}
        for k in EXTRA_ORDER:
            if var.get(k):
                it = var[k]
                if _item_bg_ready(k, it):
                    state = "专属背景"
                elif cfg.get("auto_item_bg", True):
                    state = "专属背景生成中（先用分类图，完成自动替换）"
                else:
                    state = "分类图（勾选「自动生成专属背景」可获得独立背景）"
                return (f"当前背景：{EXTRA_KINDS[k][0]} {it} · {state}"
                        f"（换选会替换，选「不选」恢复季节背景）")
        return "选一个元素 → 用它当画面背景图（每个元素独立背景）；同一时间只保留一个"

    def _sync_extra_widgets():
        var = cfg.get("variant") or {}
        for kk, cbx in extra_cbs.items():
            cur = var.get(kk, "")
            cbx.set(cur if cur in EXTRA_KINDS[kk][1] else "不选")

    def _set_extra(k, val):
        v = "" if val == "不选" else val
        for kk in EXTRA_ORDER:          # 背景唯一：清掉其它类
            cfg.setdefault("variant", {})[kk] = v if kk == k else ""
        _sync_extra_widgets()
        ex_note.config(text=_extra_text())
        apply()

    for i, k in enumerate(EXTRA_ORDER):
        label, vals = EXTRA_KINDS[k]
        tk.Label(ex_frame, text=label, bg="#0f1620", fg="#cfd8dc",
                 font=("", 11), anchor="w").grid(row=i, column=0,
                                                 sticky="w", pady=2)
        cb = _pttk.Combobox(ex_frame, state="readonly", font=("", 11),
                            width=16, values=["不选"] + list(vals))
        cur = (cfg.get("variant") or {}).get(k, "")
        cb.set(cur if cur in vals else "不选")
        cb.grid(row=i, column=1, sticky="ew", padx=6, pady=2)
        cb.bind("<<ComboboxSelected>>",
                lambda e, kk=k, c=cb: _set_extra(kk, c.get()))
        extra_cbs[k] = cb

    v_auto = tk.BooleanVar(value=bool(cfg.get("auto_item_bg", True)))

    def _toggle_auto():
        cfg["auto_item_bg"] = bool(v_auto.get())
        apply()
        ex_note.config(text=_extra_text())

    tk.Checkbutton(ex_frame, text="自动生成专属背景（首次约 10 秒，之后缓存）",
                   variable=v_auto, command=_toggle_auto, bg="#0f1620",
                   fg="#90a4ae", selectcolor="#1b2735",
                   activebackground="#0f1620", activeforeground="#cfd8dc",
                   font=("", 10), anchor="w").grid(
        row=len(EXTRA_ORDER), column=0, columnspan=2, sticky="w", pady=(6, 0))
    ex_frame.columnconfigure(1, weight=1)
    ex_note.config(text=_extra_text())
    ex_note.pack(fill=tk.X, padx=10, pady=(4, 0))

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
        audio.music_on = cfg["music"]
        apply(rebuild=False)

    tk.Checkbutton(opt, text="🔊 环境音", variable=v_sound, bg="#0f1620",
                   fg="#cfd8dc", selectcolor="#1b2735",
                   activebackground="#0f1620", activeforeground="white",
                   font=("", 12), command=toggle).pack(side=tk.LEFT)
    tk.Checkbutton(opt, text="🎵 配乐", variable=v_music, bg="#0f1620",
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
    tk.Button(panel, text="🎵 试听配乐", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 12),
              command=lambda: (setattr(audio, "music_on", True),
                               audio.start_music(cfg))).pack(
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
    if _was_off:
        tk.Label(win, text="⏹ 气候效果已关闭（动画+声音已停）——"
                           "选任意天气/季节即可重新开启",
                 bg="#8f1d1d", fg="white", font=("", 11, "bold"),
                 padx=10, pady=4).place(relx=0.0, rely=1.0, x=14, y=-12,
                                        anchor="sw")

    def on_close():
        try:
            audio.stop()
            ov.stop()
        except Exception:
            pass
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", on_close)

    # ⏹ 彻底关闭气候效果：停所有画布动画 + 停声音 + 记住「已关闭」
    def _close_all():
        try:
            stop_all_climate()
        except Exception as e:  # noqa: BLE001
            print(f"[气候] 关闭全部失败: {e}", flush=True)
        on_close()

    try:
        btn_close_all = tk.Button(win, text="⏹ 关闭全部气候效果（动画+声音）",
                                  command=_close_all, bg="#8f1d1d", fg="white",
                                  relief="flat", font=("", 11, "bold"),
                                  padx=10, pady=4)
        btn_close_all.place(relx=1.0, rely=1.0, x=-14, y=-12, anchor="se")
    except Exception:
        pass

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

二、头像库（👤 人物入景 → 🗂 头像库）
· 导入：本地图片复制到 assets/personas 目录
· 重命名 / 删除：只作用于库内图片，内置默认头像不可改
· 选择：单击单选，Shift / Cmd 多选后「应用选中」即可多个头像一起入景
· 多头像：场景中活动时相位错开分别行走；烟花发射时并排错峰升空
· 当前入景头像数量显示在按钮下方，↺ 默认可清空选择

三、元素背景（🖼 元素，单选替换场景背景）
· 🏞 景点 100 处世界知名景点（埃菲尔铁塔 / 故宫 / 大峡谷…）
· 🏅 运动 92 项（足球 / 滑雪 / 攀岩…）
· 🎲 娱乐 24 项（打麻将 / 剧本杀 / 泡温泉…）
· 🍜 美食 25 种菜系（川菜 / 日式料理 / 意大利菜…）
· 🥤 饮料 14 种（咖啡 / 珍珠奶茶 / 啤酒…）
· 🐾 宠物 12 种（猫咪 / 狗狗 / 仓鼠…）
· 🎋 节日 39 个（春节 / 中秋 / 圣诞…）
· 🏃 行动 30 种（开车 / 上班 / 烧饭…）
· 背景唯一：选中一个元素即用它作为整幅画面背景图，替换「场景」背景；
  换选会直接替换，选「不选」恢复季节渐变背景
· 天气粒子（雨雪雷雾等）仍叠加在背景图之上，可自由组合

四、操作
· 左侧点选四季与天气类型，再选变体；左栏内容较多可用滚轮滚动
· 强度滑块控制粒子密度与声音强弱
· 「保存并模拟」立即生效并写入配置文件
· 双击画面进入/退出全屏，Esc 返回
· 关闭弹窗时自动停止动画与声音

五、其他模块调用
from ui.climate import get_climate, ClimateOverlay, ClimateAudio
cfg = get_climate()
ov = ClimateOverlay(canvas, cfg, ClimateAudio())
ov.start()

六、声音
· 雨声：滤波白噪声 + 雨滴颗粒
· 风声：阵风包络 + 呼啸音
· 雷声：低频轰鸣 + 爆裂（雷/电自动触发）
· 雪声：极轻空气噪声，冰雹带颗粒敲击
· 全部程序化合成，无外部音频素材
"""
