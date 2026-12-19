# -*- coding: utf-8 -*-
"""🌍 气候场景库 — 30 种生活化场景

为气候系统提供“景色”而不只是天气：高山云海、大漠、海底、月球、太空、
大江大河、古镇、雨巷、篝火、冰川……每种场景包含：
  · 程序化 Canvas 绘制（背景 + 动态元素，全部带 "climate" 标签）
  · 环境音映射（复用气候系统已有合成音色）
  · 配乐映射（复用已有旋律）
统一入口：draw(canvas, w, h, name, level, t, state)
"""
from __future__ import annotations

import glob
import math
import os
import random

_FUN_FONT = None


def _fun_font():
    """挑一个活泼的中文字体（娃娃体 / 手写体），没有就用系统默认。"""
    global _FUN_FONT
    if _FUN_FONT is None:
        try:
            import tkinter.font as tkf
            fams = set(tkf.families())
        except Exception:
            fams = set()
        _FUN_FONT = next((f for f in ("Wawati SC", "Hannotate SC", "Yuppy SC",
                                      "Weibei SC", "STKaiti") if f in fams), "")
    return _FUN_FONT


SCENES = ["高山云海", "草原牧歌", "大漠孤烟", "林海雪原", "瀑布飞流",
    "大江东去", "湖光山色", "海底世界", "城市夜景", "古镇水乡",
    "江南烟雨", "雪乡炊烟", "漫天星空", "极光之夜", "月球荒原",
    "太空漫游", "火山熔岩", "樱花小径", "金色稻田", "茶山晨雾",
    "帆船出海", "篝火露营", "云海日出", "黄昏公路", "雨巷伞影",
    "窗边书房", "咖啡馆雨窗", "荷塘月色", "冰川蓝湖", "沙漠星河",
    # 生活类（餐饮 / 娱乐 / 宠物 / 旅游地 / 休息站）
    "餐饮小馆", "娱乐电玩", "萌宠乐园", "热带海岛", "公路服务区",
    # 烟花 / 运动 / 城市（白天）/ 宠物（猫咖）
    "烟花大会", "运动赛场", "城市天际线", "猫咖时光",
    # 实景组图（本地图片轮播）
    "淀山湖老街",
]

# 场景 → (环境音类型, 变体)：复用气候系统已合成的音色
SCENE_AUDIO = {
    "高山云海": ("wind", "大风"), "草原牧歌": ("wind", "微风"),
    "大漠孤烟": ("wind", "微风"), "林海雪原": ("snow", "中雪"),
    "瀑布飞流": ("rain", "中雨"), "大江东去": ("beach", "热带海滩"),
    "湖光山色": ("beach", "海岛日落"), "海底世界": ("fog", "薄雾"),
    "城市夜景": ("wind", "微风"), "古镇水乡": ("beach", "椰风海韵"),
    "江南烟雨": ("rain", "小雨"), "雪乡炊烟": ("snow", "小雪"),
    "漫天星空": ("fog", "薄雾"), "极光之夜": ("wind", "清风"),
    "月球荒原": ("fog", "薄雾"), "太空漫游": ("fog", "平流雾"),
    "火山熔岩": ("wind", "大风"), "樱花小径": ("wind", "微风"),
    "金色稻田": ("wind", "清风"), "茶山晨雾": ("fog", "薄雾"),
    "帆船出海": ("beach", "热带海滩"), "篝火露营": ("wind", "微风"),
    "云海日出": ("wind", "微风"), "黄昏公路": ("wind", "微风"),
    "雨巷伞影": ("rain", "小雨"), "窗边书房": ("rain", "小雨"),
    "咖啡馆雨窗": ("rain", "小雨"), "荷塘月色": ("beach", "海岛日落"),
    "冰川蓝湖": ("wind", "清风"), "沙漠星河": ("wind", "微风"),
    "餐饮小馆": ("rain", "小雨"), "娱乐电玩": ("wind", "微风"),
    "萌宠乐园": ("wind", "微风"), "热带海岛": ("beach", "热带海滩"),
    "公路服务区": ("beach", "椰风海韵"),
    "烟花大会": ("wind", "微风"), "运动赛场": ("wind", "大风"),
    "城市天际线": ("wind", "微风"), "猫咖时光": ("rain", "小雨"),
    "淀山湖老街": ("rain", "小雨"),
}

# 场景 → 配乐（复用已有旋律）
SCENE_MUSIC = {
    "高山云海": "spring", "草原牧歌": "spring", "大漠孤烟": "moscow",
    "林海雪原": "lullaby", "瀑布飞流": "moscow", "大江东去": "moscow",
    "湖光山色": "nocturne", "海底世界": "clair", "城市夜景": "nocturne",
    "古镇水乡": "nocturne", "江南烟雨": "moscow", "雪乡炊烟": "lullaby",
    "漫天星空": "nocturne", "极光之夜": "clair", "月球荒原": "clair",
    "太空漫游": "nocturne", "火山熔岩": "storm", "樱花小径": "spring",
    "金色稻田": "spring", "茶山晨雾": "clair", "帆船出海": "spring",
    "篝火露营": "nocturne", "云海日出": "spring", "黄昏公路": "moscow",
    "雨巷伞影": "clair", "窗边书房": "clair", "咖啡馆雨窗": "clair",
    "荷塘月色": "nocturne", "冰川蓝湖": "lullaby", "沙漠星河": "nocturne",
    "餐饮小馆": "nocturne", "娱乐电玩": "storm", "萌宠乐园": "spring",
    "热带海岛": "spring", "公路服务区": "nocturne",
    "烟花大会": "nocturne", "运动赛场": "storm",
    "城市天际线": "spring", "猫咖时光": "clair",
    "淀山湖老街": "nocturne",
}


# ═══════════════ 基础绘制工具 ═══════════════
def _rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a, b, f):
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    f = max(0.0, min(1.0, f))
    return "#%02x%02x%02x" % (int(ra + (rb - ra) * f),
                              int(ga + (gb - ga) * f),
                              int(ba + (bb - ba) * f))


def _grad(c, w, h, top, bot, bands=16):
    for i in range(bands):
        c.create_rectangle(0, h * i / bands, w, h * (i + 1) / bands + 1,
                           fill=_mix(top, bot, i / (bands - 1)),
                           outline="", tags="climate")


def _stars(c, w, h, n, t, seed=1, color="#e3f2fd"):
    rnd = random.Random(seed)
    for _ in range(n):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        tw = 0.55 + 0.45 * math.sin(t * 1.8 + x * 0.02 + y * 0.01)
        r = 0.4 + rnd.uniform(0, 1.3) * tw
        c.create_oval(x - r, y - r, x + r, y + r, fill=color,
                      outline="", tags="climate")


def _ridge(c, w, h, base, amp, color, seed, phase=0.0, steps=44):
    rnd = random.Random(seed)
    ph = rnd.uniform(0, 6.28)
    pts = [(0, h)]
    for i in range(steps + 1):
        x = w * i / steps
        y = (base - amp * (0.45 + 0.35 * math.sin(i * 0.55 + ph + phase))
             - amp * 0.18 * math.sin(i * 1.7 + ph))
        pts.append((x, y))
    pts.append((w, h))
    c.create_polygon([v for p in pts for v in p], fill=color,
                     outline="", tags="climate")


def _cloud(c, x, y, s, color="#f5f7fa"):
    for dx, dy, r in ((-s * 0.7, 0, s * 0.55), (0, -s * 0.22, s * 0.8),
                      (s * 0.75, 0, s * 0.5)):
        c.create_oval(x + dx - r, y + dy - r, x + dx + r, y + dy + r,
                      fill=color, outline="", tags="climate")


def _sun(c, x, y, r, color="#fff59d", glow="#ffd54f"):
    c.create_oval(x - r * 2, y - r * 2, x + r * 2, y + r * 2,
                  fill=glow, outline="", stipple="gray50", tags="climate")
    c.create_oval(x - r, y - r, x + r, y + r, fill=color,
                  outline="", tags="climate")


def _moon(c, x, y, r, color="#f5f5f5"):
    c.create_oval(x - r * 1.9, y - r * 1.9, x + r * 1.9, y + r * 1.9,
                  fill="#cfd8dc", outline="", stipple="gray25",
                  tags="climate")
    c.create_oval(x - r, y - r, x + r, y + r, fill=color,
                  outline="", tags="climate")
    rnd = random.Random(7)
    for _ in range(5):
        dx, dy = rnd.uniform(-r * .5, r * .5), rnd.uniform(-r * .5, r * .5)
        rr = rnd.uniform(r * .08, r * .2)
        c.create_oval(x + dx - rr, y + dy - rr, x + dx + rr, y + dy + rr,
                      fill="#e0e0e0", outline="", tags="climate")


def _water(c, w, h, y0, top, bot, t, light="#b3e5fc", ripple=18):
    bands = 10
    for i in range(bands):
        c.create_rectangle(0, y0 + (h - y0) * i / bands, w,
                           y0 + (h - y0) * (i + 1) / bands + 1,
                           fill=_mix(top, bot, i / (bands - 1)),
                           outline="", tags="climate")
    for k in range(ripple):
        x = (k * 137 + t * 26) % (w + 60) - 30
        y = y0 + 10 + (k * 53) % max(12, h - y0 - 18)
        c.create_line(x, y, x + 16, y, fill=light, width=1,
                      tags="climate")


def _pine(c, x, base, hgt, color="#1b4332"):
    for i in range(3):
        yy = base - hgt * 0.22 * i
        c.create_polygon(x - hgt * 0.3 + i * hgt * 0.06, yy,
                         x + hgt * 0.3 - i * hgt * 0.06, yy,
                         x, yy - hgt * (0.55 - i * 0.08),
                         fill=color, outline="", tags="climate")
    c.create_rectangle(x - 2, base - 4, x + 2, base + 6,
                       fill="#4e342e", outline="", tags="climate")


def _boat(c, x, y, s, hull="#4e342e", sail="#eceff1"):
    c.create_arc(x - s, y - s * 0.35, x + s, y + s * 0.45,
                 start=180, extent=180, fill=hull, outline="",
                 tags="climate")
    c.create_polygon(x, y - s * 1.5, x, y - s * 0.25,
                     x + s * 0.65, y - s * 0.25, fill=sail,
                     outline="", tags="climate")


def _fish(c, x, y, s, color="#4fc3f7", flip=False):
    d = -1 if flip else 1
    c.create_oval(x - s, y - s * 0.5, x + s, y + s * 0.5, fill=color,
                  outline="", tags="climate")
    c.create_polygon(x - d * s, y, x - d * s * 1.7, y - s * 0.5,
                     x - d * s * 1.7, y + s * 0.5, fill=color,
                     outline="", tags="climate")


def _step(c, parts, grav=0.0, drag=1.0, dec=0.02):
    alive = []
    for p in parts:
        p["x"] += p["vx"]
        p["y"] += p["vy"]
        p["vx"] *= drag
        p["vy"] = p["vy"] * drag + grav
        p["life"] -= dec
        if p["life"] <= 0:
            continue
        r = max(0.4, p["r"] * min(1.0, p["life"] * 1.6))
        if p.get("line"):
            c.create_line(p["x"] - p["vx"] * 2, p["y"] - p["vy"] * 2,
                          p["x"], p["y"], fill=p["c"],
                          width=p.get("w", 1), tags="climate")
        else:
            c.create_oval(p["x"] - r, p["y"] - r, p["x"] + r, p["y"] + r,
                          fill=p["c"], outline="", tags="climate")
        alive.append(p)
    parts[:] = alive


def _spawn(parts, n, x, y, vx, vy, life, color, r, line=False, w=1):
    for _ in range(n):
        parts.append({"x": x, "y": y, "vx": vx, "vy": vy, "life": life,
                      "c": color, "r": r, "line": line, "w": w})


def _wind_shift(w, t, speed=20.0):
    return (t * speed) % w


# ═══════════════ 30 个场景 ═══════════════
def _scene_高山云海(c, w, h, lv, t, st):
    _grad(c, w, h, "#2b5876", "#f7b733")
    _sun(c, w * 0.72, h * 0.34, 34)
    _ridge(c, w, h, h * 0.66, h * 0.30, "#33475b", 11, t * 0.01)
    _ridge(c, w, h, h * 0.78, h * 0.24, "#22303f", 12, -t * 0.008)
    _ridge(c, w, h, h * 0.9, h * 0.2, "#141d27", 13)
    for i in range(5):
        x = (i * w / 4 + t * (8 + i * 2)) % (w + 200) - 100
        _cloud(c, x, h * (0.6 + i * 0.05), 34 + i * 6, "#e8f0f7")


def _scene_草原牧歌(c, w, h, lv, t, st):
    _grad(c, w, h, "#4a90d9", "#bfe3ff")
    _sun(c, w * 0.18, h * 0.2, 30)
    for i in range(3):
        x = (i * w / 2 + _wind_shift(w, t, 6)) % (w + 180) - 90
        _cloud(c, x, h * (0.16 + i * 0.05), 26 + i * 4)
    _ridge(c, w, h, h * 0.62, h * 0.16, "#4caf50", 21, t * 0.004)
    _ridge(c, w, h, h * 0.78, h * 0.12, "#388e3c", 22, -t * 0.003)
    c.create_rectangle(0, h * 0.8, w, h, fill="#2e7d32", outline="",
                       tags="climate")
    rnd = random.Random(23)
    for _ in range(8):
        x, y = rnd.uniform(0, w), rnd.uniform(h * 0.82, h * 0.96)
        for dx in (-7, 0, 7):
            c.create_oval(x + dx - 8, y - 6, x + dx + 8, y + 8,
                          fill="#fafafa", outline="", tags="climate")


def _scene_大漠孤烟(c, w, h, lv, t, st):
    _grad(c, w, h, "#f6d365", "#fda085")
    _sun(c, w * 0.8, h * 0.26, 38, "#fff8e1", "#ffcc80")
    _ridge(c, w, h, h * 0.66, h * 0.18, "#e0a96d", 31, t * 0.003)
    _ridge(c, w, h, h * 0.8, h * 0.16, "#c98b4b", 32, -t * 0.002)
    c.create_rectangle(0, h * 0.9, w, h, fill="#b5733a", outline="",
                       tags="climate")
    # 孤烟
    sx = w * 0.32
    for i in range(7):
        yy = h * 0.86 - i * h * 0.045
        c.create_line(sx + math.sin(t + i) * 4, yy, sx + 2, yy - 6,
                      fill="#efebe9", width=1 + i // 4, tags="climate")
    # 驼队
    for i, dx in enumerate((0, 46, 92)):
        x, y = w * 0.6 + dx, h * 0.9 - (i % 2) * 4
        c.create_arc(x - 12, y - 14, x + 12, y + 10, start=0, extent=180,
                     fill="#5d4037", outline="", tags="climate")
        c.create_oval(x + 8, y - 22, x + 20, y - 8, fill="#5d4037",
                      outline="", tags="climate")


def _scene_林海雪原(c, w, h, lv, t, st):
    _grad(c, w, h, "#8fa7bd", "#e6eef5")
    _ridge(c, w, h, h * 0.68, h * 0.2, "#ffffff", 41)
    c.create_rectangle(0, h * 0.72, w, h, fill="#f4f9fc", outline="",
                       tags="climate")
    rnd = random.Random(42)
    for _ in range(16):
        x = rnd.uniform(0, w)
        _pine(c, x, h * 0.74 + rnd.uniform(-6, 10),
              rnd.uniform(28, 62), "#274b3a")
    parts = st.setdefault("parts", [])
    if len(parts) < 70:
        _spawn(parts, 6, rnd.uniform(0, w), -4, rnd.uniform(-0.5, 0.5),
               rnd.uniform(0.7, 1.7), 1.0, "#ffffff", rnd.uniform(1, 2.2))
    _step(c, parts, drag=1.0, dec=0.004)


def _scene_瀑布飞流(c, w, h, lv, t, st):
    _grad(c, w, h, "#123c4f", "#3f7f8c")
    c.create_rectangle(0, 0, w * 0.34, h, fill="#1c3a2e", outline="",
                       tags="climate")
    c.create_rectangle(w * 0.68, 0, w, h, fill="#1c3a2e", outline="",
                       tags="climate")
    c.create_rectangle(w * 0.34, 0, w * 0.68, h * 0.9, fill="#2a5f66",
                       outline="", tags="climate")
    for i in range(9):
        x = w * 0.37 + i * w * 0.032
        off = (t * 220 + i * 17) % h
        c.create_line(x, off * 0.4, x, off * 0.4 + 90, fill="#e0f7fa",
                      width=2, tags="climate")
    for i in range(5):
        x = w * 0.5 + math.sin(t * 1.4 + i) * w * 0.12
        _cloud(c, x, h * 0.9, 18 + i * 4, "#d7f2f5")
    c.create_rectangle(0, h * 0.92, w, h, fill="#184b52", outline="",
                       tags="climate")


def _scene_大江东去(c, w, h, lv, t, st):
    _grad(c, w, h, "#37474f", "#f8bbd0")
    _sun(c, w * 0.22, h * 0.42, 30, "#ffe0b2", "#ffb74d")
    _ridge(c, w, h, h * 0.55, h * 0.16, "#4e5d6c", 51, t * 0.004)
    _water(c, w, h, h * 0.56, "#6d8fa3", "#274552", t, "#cfd8dc", 24)
    _boat(c, w * 0.3 + (t * 18) % (w * 0.4), h * 0.68, 22)
    _boat(c, w * 0.72 - (t * 12) % (w * 0.3), h * 0.8, 16, "#3e2723")


def _scene_湖光山色(c, w, h, lv, t, st):
    _grad(c, w, h, "#b3e5fc", "#e1f5fe")
    _sun(c, w * 0.78, h * 0.2, 26, "#fffde7", "#fff59d")
    _ridge(c, w, h, h * 0.52, h * 0.22, "#5f7d95", 61)
    c.create_rectangle(0, h * 0.55, w, h, fill="#90caf9", outline="",
                       tags="climate")
    for i in range(9):
        y = h * 0.58 + i * (h * 0.05)
        x0 = (t * 12 + i * 60) % (w + 120) - 60
        c.create_line(x0, y, x0 + 50 + i * 6, y, fill="#e3f2fd", width=1,
                      tags="climate")
    _boat(c, w * 0.62, h * 0.62, 18, "#5d4037", "#fafafa")


def _scene_海底世界(c, w, h, lv, t, st):
    _grad(c, w, h, "#0277bd", "#012a46")
    for i in range(5):
        x = w * (0.15 + i * 0.18)
        c.create_polygon(x, 0, x + 26, 0, x + 70, h, x + 12, h,
                         fill="#4dd0e1", outline="", stipple="gray25",
                         tags="climate")
    rnd = random.Random(71)
    for i in range(6):
        y = h * (0.15 + i * 0.12)
        c.create_line(0, y + math.sin(t + i) * 8, w,
                      y + math.sin(t + i + 1) * 8, fill="#01579b",
                      width=3, tags="climate")
    parts = st.setdefault("parts", [])
    if len(parts) < 26:
        _spawn(parts, 2, rnd.uniform(0, w), rnd.uniform(h * 0.1, h),
               0, rnd.uniform(-0.9, -0.4), 3.0, "#b3e5fc",
               rnd.uniform(1.5, 3.0))
    for p in parts[:6]:
        p["x"] += math.sin(t + p["y"] * 0.02) * 0.3
    _step(c, parts, dec=0.004)
    for i in range(4):
        x = (i * w / 4 + (t * 26 if i % 2 else -t * 20)) % (w + 80) - 40
        y = h * (0.3 + i * 0.14)
        _fish(c, x, y, 12 + i * 2, "#80deea" if i % 2 else "#ffab91",
              i % 2 == 0)
    for i in range(6):
        x = w * (0.08 + i * 0.16)
        c.create_line(x, h, x + math.sin(t + i) * 14, h * 0.68,
                      fill="#1b5e20", width=2, tags="climate")


def _scene_城市夜景(c, w, h, lv, t, st):
    _grad(c, w, h, "#050b14", "#1a2b45")
    _stars(c, w, h, 90, t * 0.6, 81)
    _moon(c, w * 0.84, h * 0.16, 20)
    base = h * 0.92
    rnd = random.Random(82)
    x = 0
    while x < w:
        bw = rnd.uniform(28, 70)
        bh = rnd.uniform(h * 0.12, h * 0.5)
        c.create_rectangle(x, base - bh, x + bw, base, fill="#0b1622",
                           outline="", tags="climate")
        for r in range(int(bh // 16)):
            for cc in range(max(1, int(bw // 16))):
                if rnd.random() > 0.45:
                    wx = x + 5 + cc * 15
                    wy = base - bh + 8 + r * 15
                    c.create_rectangle(wx, wy, wx + 5, wy + 6,
                                       fill="#ffd54f", outline="",
                                       stipple="gray50", tags="climate")
        x += bw + rnd.uniform(4, 12)
    c.create_rectangle(0, base, w, h, fill="#060b12", outline="",
                       tags="climate")
    for i in range(10):
        xx = (i * w / 9 + t * 30) % w
        c.create_line(xx, h * 0.94, xx + 30, h * 0.94, fill="#ffab40",
                      width=1, tags="climate")


def _scene_古镇水乡(c, w, h, lv, t, st):
    _grad(c, w, h, "#2c3e50", "#e0a96d")
    rnd = random.Random(91)
    for i in range(6):
        x = i * w / 6
        bh = rnd.uniform(h * 0.16, h * 0.26)
        c.create_rectangle(x, h * 0.62 - bh, x + w / 6 - 8, h * 0.62,
                           fill="#e8e0d5", outline="", tags="climate")
        c.create_polygon(x - 6, h * 0.62 - bh, x + w / 12 - 4,
                         h * 0.62 - bh - 18, x + w / 6 - 2,
                         h * 0.62 - bh, fill="#37474f", outline="",
                         tags="climate")
        c.create_rectangle(x + 10, h * 0.62 - bh + 12, x + 24,
                           h * 0.62 - bh + 26, fill="#ffb74d",
                           outline="", tags="climate")
    _water(c, w, h, h * 0.63, "#5d7a8c", "#243b4a", t, "#ffe082", 16)
    _boat(c, w * 0.4 + math.sin(t * 0.5) * 8, h * 0.72, 18, "#3e2723")
    for i in range(4):
        x = w * (0.15 + i * 0.22)
        c.create_oval(x - 6, h * 0.6, x + 6, h * 0.65, fill="#e53935",
                      outline="", tags="climate")


def _scene_江南烟雨(c, w, h, lv, t, st):
    _grad(c, w, h, "#78909c", "#cfd8dc")
    rnd = random.Random(101)
    for i in range(5):
        x = i * w / 5
        bh = rnd.uniform(h * 0.18, h * 0.3)
        c.create_rectangle(x, h * 0.6 - bh, x + w / 5 - 8, h * 0.6,
                           fill="#e0e6e8", outline="", tags="climate")
        c.create_polygon(x - 8, h * 0.6 - bh, x + w / 10 - 4,
                         h * 0.6 - bh - 20, x + w / 5, h * 0.6 - bh,
                         fill="#546e7a", outline="", tags="climate")
    c.create_rectangle(0, h * 0.6, w, h, fill="#7b8f96", outline="",
                       tags="climate")
    for i in range(6):
        y = h * 0.6 + i * 8
        c.create_line(0, y, w, y, fill="#90a4ae", width=1,
                      tags="climate")
    parts = st.setdefault("parts", [])
    if len(parts) < 70:
        _spawn(parts, 8, rnd.uniform(0, w), -10, -0.4,
               rnd.uniform(7, 11), 1.0, "#e1f5fe", 1, True, 1)
    _step(c, parts, dec=0.02)
    # 油纸伞
    ux, uy = w * 0.62, h * 0.78
    c.create_arc(ux - 34, uy - 44, ux + 34, uy + 4, start=0, extent=180,
                 fill="#c62828", outline="", tags="climate")
    c.create_line(ux, uy, ux, uy + 36, fill="#4e342e", width=2,
                  tags="climate")


def _scene_雪乡炊烟(c, w, h, lv, t, st):
    _grad(c, w, h, "#263238", "#78909c")
    c.create_rectangle(0, h * 0.72, w, h, fill="#f5f9fc", outline="",
                       tags="climate")
    rnd = random.Random(111)
    for i in range(4):
        x = w * (0.12 + i * 0.24)
        c.create_rectangle(x - 30, h * 0.72 - 40, x + 30, h * 0.73,
                           fill="#5d4037", outline="", tags="climate")
        c.create_polygon(x - 36, h * 0.72 - 40, x, h * 0.72 - 62,
                         x + 36, h * 0.72 - 40, fill="#ffffff",
                         outline="", tags="climate")
        c.create_rectangle(x - 8, h * 0.72 - 28, x + 8, h * 0.72 - 12,
                           fill="#ffd54f", outline="", tags="climate")
        for k in range(4):
            c.create_oval(x - 6 + math.sin(t + k + i) * 6,
                          h * 0.72 - 66 - k * 10, x + 6 + math.sin(
                              t + k + i) * 6, h * 0.72 - 56 - k * 10,
                          fill="#cfd8dc", outline="", stipple="gray50",
                          tags="climate")
    parts = st.setdefault("parts", [])
    if len(parts) < 60:
        _spawn(parts, 5, rnd.uniform(0, w), -4, rnd.uniform(-0.4, 0.4),
               rnd.uniform(0.7, 1.5), 1.0, "#ffffff", rnd.uniform(1, 2))
    _step(c, parts, dec=0.005)


def _scene_漫天星空(c, w, h, lv, t, st):
    _grad(c, w, h, "#02040a", "#0d1b2a")
    _stars(c, w, h, 160, t * 0.8, 121)
    for i in range(40):
        x = w * 0.1 + i * w * 0.02
        y = h * 0.62 - i * h * 0.008 + math.sin(i * 0.7) * 18
        c.create_oval(x, y, x + 2, y + 2, fill="#b3e5fc", outline="",
                      stipple="gray50", tags="climate")
    if int(t * 2) % 7 == 0:
        sx = (t * 220) % w
        c.create_line(sx, h * 0.12, sx + 60, h * 0.2, fill="#ffffff",
                      width=2, tags="climate")
    _ridge(c, w, h, h * 0.86, h * 0.1, "#050a10", 122)


def _scene_极光之夜(c, w, h, lv, t, st):
    _grad(c, w, h, "#01040a", "#0b2a33")
    _stars(c, w, h, 110, t * 0.7, 131)
    colors = ("#69f0ae", "#40c4ff", "#b388ff", "#1de9b6")
    for i, col in enumerate(colors):
        pts = []
        for k in range(41):
            x = w * k / 40
            y = h * (0.18 + i * 0.06) + math.sin(k * 0.35 + t * 1.3
                                                + i) * h * 0.06
            pts.append((x, y))
        for k in range(40, -1, -1):
            x = w * k / 40
            y = h * (0.32 + i * 0.05) + math.sin(k * 0.3 + t + i) * h * 0.05
            pts.append((x, y))
        c.create_polygon([v for p in pts for v in p], fill=col,
                         outline="", stipple="gray25", tags="climate")
    c.create_rectangle(0, h * 0.8, w, h, fill="#e8f0f4", outline="",
                       tags="climate")
    _ridge(c, w, h, h * 0.82, h * 0.08, "#dbe7ee", 132)


def _scene_月球荒原(c, w, h, lv, t, st):
    _grad(c, w, h, "#000000", "#101820")
    _stars(c, w, h, 90, t * 0.5, 141)
    # 地球
    ex, ey = w * 0.78, h * 0.24
    c.create_oval(ex - 52, ey - 52, ex + 52, ey + 52, fill="#90caf9",
                  outline="", stipple="gray12", tags="climate")
    c.create_oval(ex - 34, ey - 34, ex + 34, ey + 34, fill="#1e88e5",
                  outline="", tags="climate")
    c.create_oval(ex - 30, ey - 28, ex - 4, ey - 10, fill="#66bb6a",
                  outline="", tags="climate")
    c.create_oval(ex - 16, ey + 6, ex + 16, ey + 26, fill="#4caf50",
                  outline="", tags="climate", stipple="gray50")
    # 月面
    _ridge(c, w, h, h * 0.72, h * 0.12, "#9e9e9e", 142, t * 0.002)
    c.create_rectangle(0, h * 0.82, w, h, fill="#bdbdbd", outline="",
                       tags="climate")
    rnd = random.Random(143)
    for _ in range(14):
        x, y = rnd.uniform(0, w), rnd.uniform(h * 0.84, h)
        rx, ry = rnd.uniform(10, 34), rnd.uniform(4, 10)
        c.create_oval(x - rx, y - ry, x + rx, y + ry, fill="#8d8d8d",
                      outline="#6d6d6d", tags="climate")


def _scene_太空漫游(c, w, h, lv, t, st):
    _grad(c, w, h, "#000000", "#12051f")
    _stars(c, w, h, 180, t * 0.9, 151)
    for i, col in enumerate(("#3f1b5e", "#0d3b52", "#4a1a3a")):
        cx = w * (0.25 + i * 0.25) + math.sin(t * 0.2 + i) * 20
        cy = h * (0.3 + i * 0.12)
        c.create_oval(cx - 140, cy - 70, cx + 140, cy + 70, fill=col,
                      outline="", stipple="gray12", tags="climate")
    # 行星
    px, py = w * 0.72, h * 0.62
    c.create_oval(px - 58, py - 58, px + 58, py + 58, fill="#ce93d8",
                  outline="", tags="climate")
    c.create_oval(px - 58, py - 58, px + 58, py + 58, fill="#8e24aa",
                  outline="", stipple="gray25", tags="climate")
    c.create_arc(px - 100, py - 26, px + 100, py + 26, start=0,
                 extent=359, style="arc", outline="#f48fb1",
                 width=3, tags="climate")
    # 飞船
    sx = (t * 30) % (w + 200) - 100
    sy = h * 0.4 + math.sin(t * 0.8) * 14
    c.create_polygon(sx, sy, sx + 26, sy + 10, sx, sy + 20,
                     fill="#eceff1", outline="", tags="climate")
    c.create_oval(sx + 6, sy + 6, sx + 14, sy + 14, fill="#4fc3f7",
                  outline="", tags="climate")
    c.create_line(sx - 6, sy + 10, sx, sy + 10, fill="#ffab40", width=3,
                  tags="climate")


def _scene_火山熔岩(c, w, h, lv, t, st):
    _grad(c, w, h, "#1c0f0a", "#4e1c0c")
    _ridge(c, w, h, h * 0.8, h * 0.1, "#241510", 161)
    c.create_polygon(w * 0.3, h * 0.8, w * 0.5, h * 0.3, w * 0.7, h * 0.8,
                     fill="#37474f", outline="", tags="climate")
    c.create_polygon(w * 0.44, h * 0.44, w * 0.5, h * 0.31, w * 0.56,
                     h * 0.44, fill="#ff7043", outline="", tags="climate")
    for i in range(6):
        y = h * 0.42 + i * 8 + math.sin(t * 1.5 + i) * 3
        c.create_line(w * 0.5 - 12 - i * 3, y, w * 0.5 + 12 + i * 3, y,
                      fill="#ff5722", width=2, tags="climate")
    parts = st.setdefault("parts", [])
    rnd = random.Random(162)
    if len(parts) < 50:
        _spawn(parts, 4, w * 0.5 + rnd.uniform(-10, 10), h * 0.36,
               rnd.uniform(-0.6, 0.6), rnd.uniform(-2.2, -0.9),
               rnd.uniform(0.5, 1.0), "#ffab40", rnd.uniform(1.2, 2.6))
    _step(c, parts, grav=0.01, dec=0.015)
    for i in range(5):
        _cloud(c, w * (0.42 + i * 0.04), h * 0.22 - i * 12, 20 + i * 3,
               "#607d8b")


def _scene_樱花小径(c, w, h, lv, t, st):
    _grad(c, w, h, "#f8bbd0", "#fff3e0")
    c.create_polygon(w * 0.34, h, w * 0.46, h * 0.55, w * 0.54, h * 0.55,
                     w * 0.66, h, fill="#e0c9a6", outline="",
                     tags="climate")
    rnd = random.Random(171)
    for side in (0.18, 0.82):
        x = w * side
        c.create_line(x, h * 0.55, x, h * 0.9, fill="#5d4037", width=6,
                      tags="climate")
        for i in range(5):
            cx = x + (i - 2) * 22
            cy = h * (0.34 + i * 0.02)
            c.create_oval(cx - 26, cy - 12, cx + 26, cy + 12,
                          fill="#f48fb1", outline="", tags="climate")
    parts = st.setdefault("parts", [])
    if len(parts) < 50:
        _spawn(parts, 4, rnd.uniform(0, w), -4, rnd.uniform(-0.5, 0.5),
               rnd.uniform(0.6, 1.2), 1.4, "#f8bbd0", rnd.uniform(1.5, 3))
    _step(c, parts, drag=0.995, dec=0.006)


def _scene_金色稻田(c, w, h, lv, t, st):
    _grad(c, w, h, "#ffd54f", "#fff8e1")
    _sun(c, w * 0.78, h * 0.24, 32, "#fffde7", "#ffca28")
    c.create_rectangle(0, h * 0.6, w, h, fill="#c8a415", outline="",
                       tags="climate")
    rnd = random.Random(181)
    for i in range(24):
        x = rnd.uniform(0, w)
        y = h * 0.62 + rnd.uniform(0, h * 0.35)
        sway = math.sin(t * 1.2 + x * 0.02) * 3
        c.create_line(x, y, x + sway, y - 14, fill="#fbc02d", width=1,
                      tags="climate")
    _ridge(c, w, h, h * 0.58, h * 0.08, "#a67c00", 182)
    for i in range(3):
        _cloud(c, (i * w / 3 + t * 5) % (w + 160) - 80, h * 0.16,
               22 + i * 5, "#fffde7")


def _scene_茶山晨雾(c, w, h, lv, t, st):
    _grad(c, w, h, "#d7ccc8", "#a5d6a7")
    _sun(c, w * 0.24, h * 0.26, 24, "#fffde7", "#ffe082")
    for k in range(5):
        base = h * (0.52 + k * 0.1)
        for i in range(30):
            x = i * w / 29
            y = base + math.sin(i * 0.6 + k) * 6
            c.create_arc(x - 14, y - 14, x + 14, y + 14, start=0,
                         extent=180, style="arc", outline="#2e7d32",
                         width=2, tags="climate")
    for i in range(4):
        _cloud(c, (i * w / 3 + t * 4) % (w + 200) - 100,
               h * (0.58 + i * 0.07), 34 + i * 6, "#eceff1")


def _scene_帆船出海(c, w, h, lv, t, st):
    _grad(c, w, h, "#81d4fa", "#e1f5fe")
    _sun(c, w * 0.2, h * 0.22, 28)
    for i in range(3):
        _cloud(c, (i * w / 2.4 + t * 8) % (w + 180) - 90, h * 0.16,
               24 + i * 4)
    _water(c, w, h, h * 0.58, "#4fc3f7", "#01579b", t, "#e1f5fe", 26)
    bx = w * 0.55 + math.sin(t * 0.6) * 10
    by = h * 0.68 + math.sin(t * 1.2) * 4
    _boat(c, bx, by, 30)
    for i in range(3):
        x = w * (0.2 + i * 0.3) + math.sin(t + i) * 12
        c.create_line(x - 6, h * 0.16 + i * 8, x, h * 0.14 + i * 8,
                      fill="#37474f", width=2, tags="climate")
        c.create_line(x, h * 0.14 + i * 8, x + 6, h * 0.16 + i * 8,
                      fill="#37474f", width=2, tags="climate")


def _scene_篝火露营(c, w, h, lv, t, st):
    _grad(c, w, h, "#02060f", "#122029")
    _stars(c, w, h, 120, t * 0.7, 191)
    _moon(c, w * 0.82, h * 0.16, 16)
    _ridge(c, w, h, h * 0.76, h * 0.12, "#0a1410", 192)
    c.create_rectangle(0, h * 0.84, w, h, fill="#101a12", outline="",
                       tags="climate")
    for x in (w * 0.2, w * 0.3):
        _pine(c, x, h * 0.85, 60, "#12291c")
    # 帐篷
    tx = w * 0.66
    c.create_polygon(tx - 50, h * 0.86, tx, h * 0.68, tx + 50, h * 0.86,
                     fill="#2e7d32", outline="", tags="climate")
    c.create_polygon(tx - 16, h * 0.86, tx, h * 0.73, tx + 16, h * 0.86,
                     fill="#1b5e20", outline="", tags="climate")
    # 篝火
    fx, fy = w * 0.45, h * 0.86
    for i in range(3):
        fh = 26 + 8 * math.sin(t * 6 + i)
        c.create_polygon(fx - 10 + i * 8, fy, fx - 4 + i * 8,
                         fy - fh, fx + 2 + i * 8, fy, fill="#ff7043",
                         outline="", tags="climate")
    parts = st.setdefault("parts", [])
    rnd = random.Random(193)
    if len(parts) < 40:
        _spawn(parts, 3, fx + rnd.uniform(-6, 6), fy - 10,
               rnd.uniform(-0.4, 0.4), rnd.uniform(-1.8, -0.7),
               rnd.uniform(0.5, 1.0), "#ffca28", rnd.uniform(1, 2))
    _step(c, parts, grav=0.004, dec=0.02)


def _scene_云海日出(c, w, h, lv, t, st):
    _grad(c, w, h, "#1a237e", "#ff8a65")
    _sun(c, w * 0.5, h * 0.42, 46, "#fff9c4", "#ffb74d")
    _ridge(c, w, h, h * 0.62, h * 0.2, "#283593", 201)
    for i in range(6):
        _cloud(c, (i * w / 5 + t * 6) % (w + 220) - 110,
               h * (0.64 + i * 0.045), 44 + i * 5, "#ffe0b2")
    _ridge(c, w, h, h * 0.84, h * 0.14, "#1a237e", 202)


def _scene_黄昏公路(c, w, h, lv, t, st):
    _grad(c, w, h, "#5c2a55", "#ffb74d")
    _sun(c, w * 0.5, h * 0.56, 34, "#fff3e0", "#ff7043")
    _ridge(c, w, h, h * 0.62, h * 0.1, "#3e2723", 211)
    c.create_polygon(w * 0.42, h * 0.66, w * 0.58, h * 0.66, w * 0.9, h,
                     w * 0.1, h, fill="#263238", outline="", tags="climate")
    for i in range(7):
        y = h * 0.7 + (i * i) * 2
        half = 4 + i * 6
        c.create_rectangle(w * 0.5 - half, y, w * 0.5 + half, y + 3,
                           fill="#ffeb3b", outline="", tags="climate")
    for x in (0.2, 0.8):
        px = w * x
        c.create_line(px, h * 0.66, px, h * 0.44, fill="#37474f",
                      width=3, tags="climate")
        c.create_line(px - 18, h * 0.46, px + 18, h * 0.46,
                      fill="#37474f", width=2, tags="climate")
    for i in range(3):
        x = w * (0.3 + i * 0.12) + math.sin(t * 0.3 + i) * 6
        c.create_line(x - 5, h * 0.28, x, h * 0.26, fill="#efebe9",
                      width=2, tags="climate")
        c.create_line(x, h * 0.26, x + 5, h * 0.28, fill="#efebe9",
                      width=2, tags="climate")


def _scene_雨巷伞影(c, w, h, lv, t, st):
    _grad(c, w, h, "#4e5a63", "#8a99a3")
    c.create_polygon(0, 0, w * 0.32, 0, w * 0.44, h, 0, h,
                     fill="#5d6d75", outline="", tags="climate")
    c.create_polygon(w, 0, w * 0.68, 0, w * 0.56, h, w, h,
                     fill="#54646c", outline="", tags="climate")
    c.create_rectangle(w * 0.44, h * 0.55, w * 0.56, h, fill="#39464d",
                       outline="", tags="climate")
    rnd = random.Random(221)
    parts = st.setdefault("parts", [])
    if len(parts) < 90:
        _spawn(parts, 10, rnd.uniform(0, w), -10, -0.3,
               rnd.uniform(8, 12), 1.0, "#e1f5fe", 1, True, 1)
    _step(c, parts, dec=0.025)
    ux, uy = w * 0.5, h * 0.72
    c.create_arc(ux - 42, uy - 52, ux + 42, uy + 8, start=0, extent=180,
                 fill="#37474f", outline="", tags="climate")
    c.create_line(ux, uy, ux, uy + 40, fill="#263238", width=2,
                  tags="climate")
    for i in range(3):
        y = h * (0.8 + i * 0.05)
        c.create_line(w * 0.46 - i * 6, y, w * 0.54 + i * 6, y,
                      fill="#b0bec5", width=1, tags="climate")


def _scene_窗边书房(c, w, h, lv, t, st):
    c.create_rectangle(0, 0, w, h, fill="#1a1410", outline="",
                       tags="climate")
    # 窗户
    wx0, wy0, wx1, wy1 = w * 0.3, h * 0.1, w * 0.86, h * 0.7
    c.create_rectangle(wx0, wy0, wx1, wy1, fill="#0d1b2a", outline="#5d4037",
                       width=6, tags="climate")
    for i in range(40):
        if i % 2:
            continue
        x = wx0 + (i * 61) % (wx1 - wx0)
        y = wy0 + (i * 37) % (wy1 - wy0)
        c.create_oval(x, y, x + 2, y + 2, fill="#b3e5fc", outline="",
                      stipple="gray50", tags="climate")
    _moon(c, wx1 - 60, wy0 + 50, 18)
    rnd = random.Random(232)
    parts = st.setdefault("parts", [])
    if len(parts) < 60:
        _spawn(parts, 6, rnd.uniform(wx0, wx1), wy0, 0.2,
               rnd.uniform(6, 9), 1.0, "#90caf9", 1, True, 1)
    _step(c, parts, dec=0.02)
    c.create_line((wx0 + wx1) / 2, wy0, (wx0 + wx1) / 2, wy1,
                  fill="#5d4037", width=5, tags="climate")
    # 书架
    for i in range(4):
        y = h * (0.12 + i * 0.13)
        c.create_rectangle(0, y, w * 0.24, y + 8, fill="#4e342e",
                           outline="", tags="climate")
        for k in range(7):
            c.create_rectangle(6 + k * 14, y - 22, 6 + k * 14 + 9, y,
                               fill=("#c62828", "#1565c0", "#2e7d32",
                                     "#6d4c41")[k % 4], outline="",
                               tags="climate")
    # 台灯
    c.create_line(w * 0.12, h * 0.8, w * 0.12, h * 0.9, fill="#90a4ae",
                  width=3, tags="climate")
    c.create_polygon(w * 0.12 - 22, h * 0.8, w * 0.12 + 22, h * 0.8,
                     w * 0.12 + 12, h * 0.74, w * 0.12 - 12, h * 0.74,
                     fill="#ffd54f", outline="", tags="climate")
    c.create_oval(w * 0.02, h * 0.78, w * 0.24, h * 0.98, fill="#ffe082",
                  outline="", stipple="gray12", tags="climate")


def _scene_咖啡馆雨窗(c, w, h, lv, t, st):
    c.create_rectangle(0, 0, w, h, fill="#241a12", outline="",
                       tags="climate")
    wx0, wy0, wx1, wy1 = w * 0.08, h * 0.08, w * 0.72, h * 0.62
    c.create_rectangle(wx0, wy0, wx1, wy1, fill="#243642", outline="#6d4c41",
                       width=6, tags="climate")
    rnd = random.Random(241)
    parts = st.setdefault("parts", [])
    if len(parts) < 80:
        _spawn(parts, 8, rnd.uniform(wx0, wx1), wy0, 0.5,
               rnd.uniform(7, 10), 1.0, "#b3e5fc", 1, True, 1)
    _step(c, parts, dec=0.02)
    for i in range(4):
        y = wy0 + 14 + i * 10
        c.create_line(wx0 + 8, y, wx1 - 8, y, fill="#37474f", width=1,
                      tags="climate")
    # 咖啡杯
    cx, cy = w * 0.78, h * 0.7
    c.create_oval(cx - 34, cy + 20, cx + 34, cy + 40, fill="#3e2723",
                  outline="", tags="climate")
    c.create_rectangle(cx - 26, cy - 18, cx + 26, cy + 26, fill="#efebe9",
                       outline="", tags="climate")
    c.create_arc(cx + 18, cy - 10, cx + 44, cy + 14, start=270,
                 extent=180, style="arc", outline="#efebe9", width=4,
                 tags="climate")
    c.create_oval(cx - 22, cy - 16, cx + 22, cy - 4, fill="#6d4c41",
                  outline="", tags="climate")
    for i in range(3):
        c.create_line(cx - 6 + i * 6, cy - 24,
                      cx - 6 + i * 6 + math.sin(t * 2 + i) * 5,
                      cy - 46, fill="#cfd8dc", width=1, tags="climate")


def _scene_荷塘月色(c, w, h, lv, t, st):
    _grad(c, w, h, "#071a2b", "#123a4d")
    _stars(c, w, h, 70, t * 0.6, 251)
    _moon(c, w * 0.78, h * 0.18, 26)
    _water(c, w, h, h * 0.55, "#0d3b4f", "#061c26", t, "#4dd0e1", 14)
    rnd = random.Random(252)
    for i in range(9):
        x = rnd.uniform(0, w)
        y = h * (0.62 + rnd.uniform(0, 0.3))
        r = rnd.uniform(16, 34)
        c.create_oval(x - r, y - r * 0.42, x + r, y + r * 0.42,
                      fill="#1b5e20", outline="", tags="climate")
        c.create_line(x, y, x + r * 0.5, y - r * 0.35, fill="#123a14",
                      width=1, tags="climate")
    for i in range(3):
        x = w * (0.2 + i * 0.3) + math.sin(t * 0.8 + i) * 8
        y = h * (0.66 + i * 0.08)
        c.create_oval(x - 7, y - 14, x + 7, y + 2, fill="#f48fb1",
                      outline="", tags="climate")
        c.create_oval(x - 4, y - 22, x + 4, y - 10, fill="#f06292",
                      outline="", tags="climate")
    parts = st.setdefault("parts", [])
    if len(parts) < 18:
        _spawn(parts, 1, rnd.uniform(0, w), rnd.uniform(h * 0.5, h * 0.8),
               0, -0.2, 2.2, "#fff59d", 1.8)
    for p in parts:
        p["x"] += math.sin(t * 2 + p["y"]) * 0.3
    _step(c, parts, dec=0.005)


def _scene_冰川蓝湖(c, w, h, lv, t, st):
    _grad(c, w, h, "#e1f5fe", "#81d4fa")
    _sun(c, w * 0.2, h * 0.18, 24, "#ffffff", "#e3f2fd")
    c.create_polygon(w * 0.2, h * 0.6, w * 0.34, h * 0.24, w * 0.5,
                     h * 0.6, fill="#e0f7fa", outline="", tags="climate")
    c.create_polygon(w * 0.5, h * 0.6, w * 0.66, h * 0.3, w * 0.82,
                     h * 0.6, fill="#b3e5fc", outline="", tags="climate")
    c.create_polygon(w * 0.34, h * 0.6, w * 0.42, h * 0.36, w * 0.5,
                     h * 0.6, fill="#ffffff", outline="", tags="climate")
    _water(c, w, h, h * 0.6, "#4fc3f7", "#01579b", t, "#e1f5fe", 20)
    for i in range(3):
        x = w * (0.3 + i * 0.2) + math.sin(t * 0.5 + i) * 5
        c.create_polygon(x - 18, h * 0.72, x - 8, h * 0.64, x + 10,
                         h * 0.68, x + 16, h * 0.74, fill="#e3f2fd",
                         outline="", tags="climate")
    rnd = random.Random(261)
    parts = st.setdefault("parts", [])
    if len(parts) < 40:
        _spawn(parts, 2, rnd.uniform(0, w), -4, rnd.uniform(-0.4, 0.4),
               0.9, 1.0, "#ffffff", rnd.uniform(1, 2))
    _step(c, parts, dec=0.004)


def _scene_沙漠星河(c, w, h, lv, t, st):
    _grad(c, w, h, "#02050d", "#1a1208")
    _stars(c, w, h, 200, t * 0.8, 271)
    for i in range(50):
        x = w * 0.05 + i * w * 0.019
        y = h * 0.5 - i * h * 0.007 + math.sin(i * 0.8) * 16
        c.create_oval(x, y, x + 2.5, y + 2.5, fill="#e1bee7",
                      outline="", stipple="gray50", tags="climate")
    _ridge(c, w, h, h * 0.76, h * 0.14, "#2b1d0e", 272, t * 0.002)
    _ridge(c, w, h, h * 0.9, h * 0.1, "#1a1208", 273)
    # 篝火
    fx, fy = w * 0.62, h * 0.88
    for i in range(3):
        fh = 20 + 6 * math.sin(t * 5 + i)
        c.create_polygon(fx - 8 + i * 6, fy, fx - 3 + i * 6, fy - fh,
                         fx + 2 + i * 6, fy, fill="#ffab40", outline="",
                         tags="climate")
    c.create_oval(fx - 40, fy - 30, fx + 40, fy + 20, fill="#ff8f00",
                  outline="", stipple="gray12", tags="climate")


# ── 生活类场景（餐饮 / 娱乐 / 宠物 / 旅游地 / 休息站）──
def _scene_餐饮小馆(c, w, h, lv, t, st):
    _grad(c, w, h, "#1b110c", "#43291a")
    # 雨棚条纹
    for i in range(14):
        x0 = w * i / 14.0
        c.create_polygon(x0, 0, x0 + w / 14.0, 0, x0 + w / 14.0 - 10,
                         h * 0.10, x0 + 10, h * 0.10,
                         fill=("#b71c1c" if i % 2 else "#efebe9"), outline="")
    # 灯串
    for i in range(13):
        x = w * (i + 0.5) / 13.0
        y = h * 0.17 + 10 * math.sin(i * 0.9)
        c.create_line(x - 16, y - 8, x + 16, y - 8, fill="#3a2a1c")
        c.create_oval(x - 4, y - 3, x + 4, y + 5, fill="#ffca28", outline="")
    # 店内暖光
    c.create_rectangle(w * 0.06, h * 0.22, w * 0.94, h * 0.62, fill="#3b2417",
                       outline="#5d4037")
    c.create_text(w * 0.10, h * 0.30, anchor="w", text="🍜 小馆 · 热汤面",
                  fill="#ffe0b2", font=("", 12, "bold"))
    # 桌面
    ty = h * 0.64
    c.create_rectangle(0, ty, w, h, fill="#2b1a10", outline="")
    c.create_rectangle(w * 0.14, ty - 6, w * 0.52, ty + 8, fill="#795548",
                       outline="#4e342e")
    # 面碗
    c.create_oval(w * 0.22, ty - 26, w * 0.44, ty - 2, fill="#efebe9",
                  outline="#bcaaa4")
    c.create_arc(w * 0.22, ty - 34, w * 0.44, ty - 14, start=0, extent=180,
                 style="arc", outline="#ffb74d", width=3)
    for i in range(5):
        c.create_arc(w * (0.24 + i * 0.04), ty - 30, w * (0.28 + i * 0.04),
                     ty - 20, start=200, extent=120, style="arc",
                     outline="#fff59d", width=2)
    # 热气
    for i in range(4):
        yy = ty - 30 - ((t * 26 + i * 12) % 42)
        c.create_line(w * (0.28 + i * 0.035), yy, w * (0.29 + i * 0.035),
                      yy - 12, fill="#cfd8dc", width=2, smooth=True,
                      tags="climate")
    # 筷子筒 + 茶壶
    c.create_rectangle(w * 0.48, ty - 22, w * 0.52, ty - 2, fill="#4e342e",
                       outline="")
    for i in range(4):
        c.create_line(w * (0.485 + i * 0.009), ty - 22, w * (0.50 + i * 0.009),
                      ty - 40, fill="#d7ccc8")
    c.create_oval(w * 0.78, ty - 24, w * 0.90, ty - 2, fill="#8d6e63",
                  outline="#5d4037")


def _scene_娱乐电玩(c, w, h, lv, t, st):
    _grad(c, w, h, "#08060f", "#1c1033")
    # 霓虹灯管
    for i in range(3):
        y = h * (0.06 + i * 0.03)
        col = ("#ff4d8d", "#4dd0e1", "#ffd54f")[i]
        c.create_line(0, y, w, y + 6, fill=col, width=3)
    c.create_text(w * 0.06, h * 0.13, anchor="w", text="🎮 电玩城 · ARCADE",
                  fill="#f8bbd0", font=("", 12, "bold"))
    # 街机柜
    for i in range(3):
        x0 = w * (0.10 + 0.28 * i)
        x1 = x0 + w * 0.17
        c.create_rectangle(x0, h * 0.34, x1, h * 0.92, fill="#241a3a",
                           outline="#6d4aff", width=2)
        c.create_rectangle(x0 + 8, h * 0.38, x1 - 8, h * 0.56, fill="#0b1f2e",
                           outline="#4dd0e1")
        # 屏幕闪烁像素
        rnd = random.Random(900 + i)
        for k in range(14):
            px = x0 + 12 + (k * 13 + int(t * 26 * (1 + i * 0.2))) % max(1, int(x1 - x0 - 24))
            py = h * 0.40 + rnd.randint(0, int(h * 0.13))
            c.create_rectangle(px, py, px + 4, py + 4,
                               fill=("#ff4d8d", "#ffd54f", "#4dd0e1")[k % 3],
                               outline="", tags="climate")
        # 摇杆 + 按钮
        c.create_oval(x0 + (x1 - x0) * 0.35 - 3, h * 0.60,
                      x0 + (x1 - x0) * 0.35 + 3, h * 0.62, fill="#ff5252",
                      outline="")
        for k in range(3):
            c.create_oval(x0 + (x1 - x0) * (0.55 + k * 0.12) - 4,
                          h * 0.60 - 3, x0 + (x1 - x0) * (0.55 + k * 0.12) + 4,
                          h * 0.60 + 4, fill="#4dd0e1", outline="")
    # 地面反光
    c.create_rectangle(0, h * 0.92, w, h, fill="#120b1f", outline="")


def _scene_萌宠乐园(c, w, h, lv, t, st):
    _grad(c, w, h, "#132a33", "#25493f")
    _sun(c, w * 0.82, h * 0.20, 22)
    _cloud(c, w * 0.2 + _wind_shift(w, t, 6), h * 0.18, 26, "#e3f2fd")
    _ridge(c, w, h, h * 0.62, h * 0.1, "#1b3d33", 611, t * 0.002)
    c.create_rectangle(0, h * 0.66, w, h, fill="#1e3a2a", outline="")
    for i in range(26):
        x = w * i / 25.0
        c.create_line(x, h * 0.68, x + 3, h * 0.72, fill="#2f5d43")
    c.create_text(w * 0.05, h * 0.10, anchor="w", text="🐾 萌宠乐园",
                  fill="#d7f5e3", font=("", 12, "bold"))
    # 小狗（棕色，摇尾巴）
    dx, dy = w * 0.28, h * 0.80
    c.create_oval(dx - 26, dy - 22, dx + 26, dy + 12, fill="#8d6e63",
                  outline="")
    c.create_oval(dx - 46, dy - 46, dx - 8, dy - 8, fill="#a1887f", outline="")
    c.create_oval(dx - 44, dy - 42, dx - 36, dy - 34, fill="#3e2723", outline="")
    c.create_oval(dx - 22, dy - 52, dx - 12, dy - 36, fill="#6d4c41", outline="")
    c.create_oval(dx - 30, dy - 36, dx - 25, dy - 31, fill="#3e2723", outline="")
    wag = 14 * math.sin(t * 8)
    c.create_line(dx + 24, dy - 10, dx + 34 + wag * 0.3, dy - 20 - wag * 0.2,
                  fill="#8d6e63", width=4)
    # 小猫（灰，摇尾）
    cx, cy = w * 0.62, h * 0.82
    c.create_oval(cx - 22, cy - 30, cx + 22, cy + 8, fill="#90a4ae", outline="")
    c.create_oval(cx - 30, cy - 62, cx + 4, cy - 26, fill="#b0bec5", outline="")
    c.create_polygon(cx - 28, cy - 58, cx - 24, cy - 74, cx - 16, cy - 60,
                     fill="#b0bec5", outline="")
    c.create_polygon(cx - 12, cy - 60, cx - 4, cy - 74, cx, cy - 58,
                     fill="#b0bec5", outline="")
    c.create_line(cx + 20, cy - 12, cx + 34 + wag * 0.4, cy - 24,
                  fill="#90a4ae", width=4)
    # 球
    bx = w * 0.46 + 26 * math.sin(t * 1.4)
    c.create_oval(bx - 9, h * 0.90 - 9, bx + 9, h * 0.90 + 9, fill="#ff7043",
                  outline="")


def _scene_热带海岛(c, w, h, lv, t, st):
    _grad(c, w, h, "#0a2436", "#1f7f9c")
    _sun(c, w * 0.78, h * 0.20, 26, "#fff59d", "#ffb74d")
    _ridge(c, w, h, h * 0.56, h * 0.06, "#14505f", 701, t * 0.001)
    c.create_text(w * 0.05, h * 0.10, anchor="w", text="🏝 热带海岛 · 度假",
                  fill="#e0f7fa", font=("", 12, "bold"))
    _water(c, w, h, h * 0.58, "#0b4a6f", "#12a3b8", t)
    _boat(c, w * 0.30, h * 0.64, 18)
    # 沙滩
    c.create_polygon(0, h, 0, h * 0.82, w * 0.55, h * 0.86, w * 0.72, h,
                     fill="#e8d3a3", outline="")
    # 椰树
    tx = w * 0.16
    c.create_line(tx, h * 0.84, tx + 10, h * 0.54, fill="#5d4037", width=6)
    for a in (-140, -110, -70, -40):
        rad = math.radians(a)
        c.create_line(tx + 10, h * 0.54,
                      tx + 10 + 34 * math.cos(rad),
                      h * 0.54 + 26 * math.sin(rad),
                      fill="#2e7d32", width=4, smooth=True)
    c.create_oval(tx + 4, h * 0.56, tx + 16, h * 0.60, fill="#8d6e63",
                  outline="")
    # 海鸟
    for i in range(3):
        bx = (w * 0.5 + i * 46 + t * 12) % w
        by = h * (0.18 + 0.05 * i) + 6 * math.sin(t * 2 + i)
        c.create_line(bx - 6, by, bx, by - 4, bx + 6, by, fill="#eceff1",
                      smooth=True)


def _scene_公路服务区(c, w, h, lv, t, st):
    """休息站：情绪周期差时的「空仓休息」场景 —— 咖啡、薯片、躺椅。"""
    _grad(c, w, h, "#0d1822", "#2a4a63")
    _stars(c, w, h, 40, t * 0.4, 811, "#cfd8dc")
    _ridge(c, w, h, h * 0.52, h * 0.06, "#16303f", 812)
    # 便利店
    c.create_rectangle(w * 0.58, h * 0.22, w * 0.97, h * 0.60,
                       fill="#22303c", outline="#3c5468", width=2)
    c.create_rectangle(w * 0.61, h * 0.30, w * 0.94, h * 0.46,
                       fill="#12324d", outline="#4dd0e1")
    c.create_text(w * 0.775, h * 0.38, text="☕ 服务区 · 24H",
                  fill="#8ff0ff", font=("", 11, "bold"))
    for i in range(4):
        c.create_rectangle(w * (0.63 + i * 0.08), h * 0.50, w * (0.68 + i * 0.08),
                           h * 0.56, fill="#2f4a5e", outline="")
    # 地面与停车线
    c.create_rectangle(0, h * 0.62, w, h, fill="#20262c", outline="")
    for i in range(5):
        x = w * (0.06 + i * 0.13)
        c.create_line(x, h * 0.68, x - 16, h * 0.92, fill="#e0e0e0", width=3)
    # 遮阳伞
    ux, uy = w * 0.22, h * 0.58
    c.create_line(ux, uy, ux, h * 0.88, fill="#b0bec5", width=4)
    for i in range(6):
        a0 = 180 + i * 30
        c.create_arc(ux - 66, uy - 34, ux + 66, uy + 34, start=a0, extent=30,
                     fill=("#ef5350" if i % 2 else "#eceff1"), outline="")
    # 躺椅
    c.create_polygon(ux - 46, h * 0.90, ux + 24, h * 0.88, ux + 30, h * 0.93,
                     ux - 40, h * 0.95, fill="#37474f", outline="#546e7a")
    # 小桌 + 咖啡 + 薯片
    tx, ty = w * 0.40, h * 0.80
    c.create_rectangle(tx - 34, ty, tx + 34, ty + 6, fill="#6d4c41",
                       outline="#4e342e")
    c.create_line(tx - 26, ty + 6, tx - 26, ty + 34, fill="#4e342e", width=3)
    c.create_line(tx + 26, ty + 6, tx + 26, ty + 34, fill="#4e342e", width=3)
    # 咖啡杯
    c.create_oval(tx - 26, ty - 24, tx - 6, ty - 2, fill="#efebe9",
                  outline="#bcaaa4")
    c.create_arc(tx - 8, ty - 20, tx + 2, ty - 8, start=270, extent=180,
                 style="arc", outline="#bcaaa4", width=2)
    for i in range(3):
        yy = ty - 26 - ((t * 24 + i * 13) % 40)
        c.create_line(tx - 20 + i * 5, yy, tx - 18 + i * 5, yy - 10,
                      fill="#eceff1", width=2, smooth=True, tags="climate")
    # 薯片袋
    c.create_polygon(tx + 8, ty - 30, tx + 40, ty - 34, tx + 42, ty - 2,
                     tx + 10, ty - 2, fill="#ffb300", outline="#ef6c00")
    c.create_text(tx + 25, ty - 20, text="薯片", fill="#4e342e",
                  font=("", 8, "bold"))
    # 🅿 大字招牌「空 仓 休 息」：24 号 + 霓虹描边 + 下划光带（醒目提示）
    sign = "🅿 服务区 · 空 仓 休 息"
    fam = _fun_font()
    big = (fam or "", 24, "bold")
    sx = w * 0.04
    sy = max(26.0, h * 0.17)
    for dx, dy, col in ((4, 4, "#1a0d04"), (2, 2, "#b33a00"), (0, 0, "#ffb74d")):
        c.create_text(sx + dx, sy + dy, anchor="w", text=sign,
                      fill=col, font=big)
    tid = c.create_text(sx, sy, anchor="w", text=sign, fill="#fff8e1",
                        font=big)
    try:
        bb = c.bbox(tid)
        if bb:
            c.create_line(bb[0], bb[3] + 6, bb[2], bb[3] + 6,
                          fill="#ff7043", width=3)
            c.create_line(bb[0], bb[3] + 12, bb[0] + (bb[2] - bb[0]) * 0.66,
                          bb[3] + 12, fill="#ffab91", width=2)
    except Exception:
        pass


# ── 烟花 / 运动 / 城市（白天）/ 宠物（猫咖）──
def _scene_烟花大会(c, w, h, lv, t, st):
    """夜空烟花绽放 + 江面倒影 + 城市剪影 + 人群"""
    _grad(c, w, h, "#05060f", "#2a1745")
    _stars(c, w, h, 70, t, seed=771)
    _moon(c, w * 0.86, h * 0.16, 16)
    # 城市剪影 + 零星窗灯
    rnd = random.Random(772)
    x = 0.0
    while x < w:
        bw = rnd.uniform(w * 0.025, w * 0.06)
        bh = rnd.uniform(h * 0.09, h * 0.24)
        c.create_rectangle(x, h * 0.76 - bh, x + bw, h * 0.76,
                           fill="#0b1020", outline="")
        for k in range(int(bh / 16)):
            if rnd.random() < 0.45:
                wx = x + bw * (0.2 + 0.25 * (k % 3))
                c.create_rectangle(wx, h * 0.76 - bh + 6 + k * 14,
                                   wx + 4, h * 0.76 - bh + 11 + k * 14,
                                   fill="#ffd54f", outline="")
        x += bw + 2
    # 江面
    _water(c, w, h, h * 0.76, "#123a63", "#071a33", t, "#3f7fb5", 12)
    # 烟花粒子
    parts = st.setdefault("fw", [])
    if len(parts) < 46 and random.random() < 0.55:
        bx = random.uniform(w * 0.12, w * 0.88)
        by = random.uniform(h * 0.10, h * 0.42)
        col = random.choice(["#ff5252", "#ffd54f", "#4dd0e1", "#e040fb",
                             "#69f0ae", "#ffab40", "#f8bbd0"])
        for _ in range(random.randint(18, 30)):
            ang = random.uniform(0, 6.2832)
            sp = random.uniform(0.9, 2.8)
            parts.append({"x": bx, "y": by, "vx": math.cos(ang) * sp,
                          "vy": math.sin(ang) * sp, "life": 1.0,
                          "c": col, "r": 1.8, "line": True, "w": 2})
    _step(c, parts, grav=0.02, drag=0.982, dec=0.016)
    # 江面倒影
    for p in parts:
        yy = h * 0.78 + (p["y"] - h * 0.55) * 0.22
        if h * 0.76 < yy < h:
            c.create_line(p["x"] - 3, yy, p["x"] + 3, yy, fill=p["c"],
                          width=2, tags="climate")
    # 人群剪影
    rnd2 = random.Random(773)
    for i in range(16):
        px = w * (i + 0.5) / 16.0
        py = h * 0.99
        rr = rnd2.uniform(6, 9)
        c.create_oval(px - rr * 1.6, py - rr * 1.6, px + rr * 1.6, py + rr,
                      fill="#05080f", outline="")
        c.create_oval(px - rr, py - rr * 3, px + rr, py - rr,
                      fill="#05080f", outline="")
    c.create_text(w * 0.03, h * 0.08, anchor="w", text="🎆 烟花大会",
                  fill="#ffe082", font=("", 12, "bold"), tags="climate")


def _scene_运动赛场(c, w, h, lv, t, st):
    """夜场灯光 + 看台观众 + 绿茵场 + 滚动球"""
    _grad(c, w, h, "#071427", "#20456f")
    for i in range(4):
        lx = w * (0.14 + 0.24 * i)
        c.create_polygon(lx - 7, h * 0.02, lx + 7, h * 0.02, lx + 46,
                         h * 0.54, lx - 46, h * 0.54, fill="#dceeff",
                         outline="", stipple="gray12")
        c.create_oval(lx - 9, h * 0.02, lx + 9, h * 0.07, fill="#fffde7",
                      outline="")
    # 看台
    c.create_rectangle(0, h * 0.50, w, h * 0.66, fill="#16263a", outline="")
    rnd = random.Random(181)
    for row in range(3):
        for i in range(34):
            px = w * (i + 0.5) / 34.0 + (6 if row % 2 else 0)
            py = h * (0.525 + row * 0.042)
            c.create_oval(px - 2.2, py - 2.2, px + 2.2, py + 2.2,
                          fill=rnd.choice(["#ffd54f", "#4dd0e1", "#ff8a65",
                                           "#eceff1", "#aed581"]),
                          outline="")
    # 广告板
    c.create_rectangle(0, h * 0.655, w, h * 0.685, fill="#0f1a26",
                       outline="#2f4a63")
    c.create_text(w * 0.5, h * 0.67, text="SPORTS · A股 加油站",
                  fill="#4dd0e1", font=("", 9, "bold"))
    # 绿茵场
    c.create_rectangle(0, h * 0.685, w, h, fill="#1f7a3f", outline="")
    for i in range(6):
        c.create_rectangle(w * i / 6.0, h * 0.685, w * (i + 1) / 6.0, h,
                           fill=("#228a49" if i % 2 else "#1c6f38"),
                           outline="")
    c.create_line(0, h * 0.84, w, h * 0.84, fill="#e8f5e9", width=2)
    c.create_oval(w * 0.36, h * 0.76, w * 0.64, h * 0.94,
                  outline="#e8f5e9", width=2)
    c.create_line(w * 0.5, h * 0.685, w * 0.5, h * 0.94, fill="#e8f5e9",
                  width=2)
    # 滚动球
    bx = (w * 0.12 + t * 58) % (w * 0.8) + w * 0.1
    by = h * 0.90 + 6 * math.sin(t * 6)
    c.create_oval(bx - 11, by - 11, bx + 11, by + 11, fill="#fafafa",
                  outline="#c8e6c9", width=2)
    c.create_polygon(bx - 5, by - 5, bx + 5, by - 5, bx, by + 4,
                     fill="#0b3d20", outline="")
    # 记分牌
    c.create_rectangle(w * 0.40, h * 0.05, w * 0.60, h * 0.15,
                       fill="#0b1218", outline="#4dd0e1", width=2)
    c.create_text(w * 0.5, h * 0.10, text="🏟 2 : 1", fill="#4dd0e1",
                  font=("", 13, "bold"))
    c.create_text(w * 0.03, h * 0.475, anchor="w", text="🏃 运动赛场",
                  fill="#e3f2fd", font=("", 12, "bold"))


def _scene_城市天际线(c, w, h, lv, t, st):
    """白天城市天际线 + 玻璃楼反光 + 车流"""
    _grad(c, w, h, "#8ec9f0", "#e6f4ff")
    _sun(c, w * 0.16, h * 0.20, 26)
    for i in range(3):
        x = (i * w / 2 + _wind_shift(w, t, 5)) % (w + 160) - 80
        _cloud(c, x, h * (0.13 + i * 0.06), 24 + i * 5, "#ffffff")
    rnd = random.Random(301)
    for i in range(20):
        x = w * i / 20.0
        bw = w / 20.0 + 2
        bh = h * rnd.uniform(0.14, 0.30)
        c.create_rectangle(x, h * 0.74 - bh, x + bw, h * 0.74,
                           fill="#a9bccd", outline="")
    for i in range(12):
        x = w * i / 12.0
        bw = w / 12.0 + 4
        bh = h * rnd.uniform(0.20, 0.46)
        c.create_rectangle(x, h * 0.80 - bh, x + bw, h * 0.80,
                           fill="#5f7893", outline="#42586f")
        c.create_polygon(x + bw * 0.15, h * 0.80 - bh, x + bw * 0.42,
                         h * 0.80 - bh, x + bw * 0.15, h * 0.80,
                         fill="#8ea9c4", outline="")
        for r in range(int(bh // 20)):
            for cc in range(3):
                if rnd.random() < 0.4:
                    wx = x + 7 + cc * (bw - 14) / 3.0
                    wy = h * 0.80 - bh + 10 + r * 20
                    c.create_rectangle(wx, wy, wx + 7, wy + 8,
                                       fill="#d8ecff", outline="")
    # 高架 + 双向车流
    c.create_rectangle(0, h * 0.80, w, h, fill="#3f4d5b", outline="")
    c.create_rectangle(0, h * 0.80, w, h * 0.815, fill="#556676",
                       outline="")
    c.create_line(0, h * 0.90, w, h * 0.90, fill="#f5f9ff", width=2,
                  dash=(14, 10))
    cols = ("#e53935", "#fdd835", "#eceff1", "#42a5f5", "#8bc34a")
    for k in range(7):
        cx2 = (k * 191 + t * 52) % (w + 90) - 45
        ccol = cols[k % len(cols)]
        c.create_rectangle(cx2, h * 0.825, cx2 + 24, h * 0.862,
                           fill=ccol, outline="")
        c.create_rectangle(cx2 + 7, h * 0.818, cx2 + 17, h * 0.828,
                           fill=ccol, outline="")
    for k in range(5):
        cx2 = w - ((k * 263 + t * 34) % (w + 90)) + 45
        c.create_rectangle(cx2, h * 0.925, cx2 + 22, h * 0.962,
                           fill="#90a4ae", outline="")
    c.create_text(w * 0.03, h * 0.07, anchor="w", text="🏙 城市天际线",
                  fill="#0d3b66", font=("", 12, "bold"))


def _scene_猫咖时光(c, w, h, lv, t, st):
    """宠物咖啡馆：沙发 + 橘猫（摇尾眨眼）+ 咖啡 + 窗外阳光"""
    _grad(c, w, h, "#3d2b20", "#8a6650")
    for i in range(9):
        c.create_rectangle(0, h * 0.66 + i * h * 0.038, w,
                           h * 0.66 + (i + 1) * h * 0.038,
                           fill=("#8d6e63" if i % 2 else "#795548"),
                           outline="")
    # 窗
    c.create_rectangle(w * 0.60, h * 0.08, w * 0.95, h * 0.56,
                       fill="#bfe3ff", outline="#5d4037", width=3)
    c.create_line(w * 0.775, h * 0.08, w * 0.775, h * 0.56,
                  fill="#5d4037", width=3)
    c.create_line(w * 0.60, h * 0.33, w * 0.95, h * 0.33,
                  fill="#5d4037", width=3)
    _sun(c, w * 0.70, h * 0.18, 14, "#fffde7", "#ffe082")
    # 沙发 + 抱枕
    c.create_rectangle(w * 0.05, h * 0.40, w * 0.43, h * 0.70,
                       fill="#4e342e", outline="#3e2723")
    c.create_rectangle(w * 0.05, h * 0.36, w * 0.43, h * 0.46,
                       fill="#6d4c41", outline="#3e2723")
    for i in range(3):
        px = w * (0.10 + i * 0.10)
        c.create_oval(px, h * 0.38, px + w * 0.06, h * 0.50,
                      fill=("#ef9a9a", "#90caf9", "#a5d6a7")[i],
                      outline="")
    # 橘猫
    dx, dy = w * 0.26, h * 0.53
    c.create_oval(dx - 58, dy - 20, dx + 40, dy + 20, fill="#ffb74d",
                  outline="#ef6c00")
    c.create_oval(dx + 22, dy - 40, dx + 82, dy + 8, fill="#ffcc80",
                  outline="#ef6c00")
    c.create_polygon(dx + 30, dy - 34, dx + 36, dy - 56, dx + 50, dy - 34,
                     fill="#ffcc80", outline="#ef6c00")
    c.create_polygon(dx + 62, dy - 36, dx + 74, dy - 54, dx + 78, dy - 30,
                     fill="#ffcc80", outline="#ef6c00")
    if max(0.0, math.sin(t * 1.4)) > 0.94:            # 眨眼
        c.create_line(dx + 44, dy - 18, dx + 54, dy - 18, fill="#3e2723",
                      width=2)
        c.create_line(dx + 62, dy - 18, dx + 72, dy - 18, fill="#3e2723",
                      width=2)
    else:
        c.create_oval(dx + 44, dy - 22, dx + 54, dy - 12, fill="#3e2723",
                      outline="")
        c.create_oval(dx + 62, dy - 22, dx + 72, dy - 12, fill="#3e2723",
                      outline="")
    c.create_polygon(dx + 55, dy - 8, dx + 62, dy - 8, dx + 58, dy - 2,
                     fill="#ef6c00", outline="")
    wag = 18 * math.sin(t * 2.4)
    c.create_line(dx - 56, dy + 4, dx - 82, dy - 8 - wag * 0.4,
                  dx - 96, dy - 30 - wag, fill="#ffb74d", width=8,
                  smooth=True, capstyle="round")
    # 小奶猫
    kx, ky = w * 0.50, h * 0.62
    c.create_oval(kx - 18, ky - 10, kx + 18, ky + 12, fill="#b0bec5",
                  outline="#78909c")
    c.create_oval(kx - 12, ky - 30, kx + 12, ky - 4, fill="#cfd8dc",
                  outline="#78909c")
    c.create_polygon(kx - 10, ky - 26, kx - 6, ky - 38, kx + 2, ky - 26,
                     fill="#cfd8dc", outline="#78909c")
    c.create_polygon(kx + 2, ky - 26, kx + 10, ky - 38, kx + 12, ky - 24,
                     fill="#cfd8dc", outline="#78909c")
    # 咖啡杯 + 热气
    cxp, cyp = w * 0.64, h * 0.80
    c.create_oval(cxp - 22, cyp - 14, cxp + 22, cyp + 12, fill="#efebe9",
                  outline="#bcaaa4")
    c.create_arc(cxp + 12, cyp - 10, cxp + 30, cyp + 6, start=270,
                 extent=180, style="arc", outline="#bcaaa4", width=2)
    for i in range(3):
        yy = cyp - 20 - ((t * 22 + i * 14) % 38)
        c.create_line(cxp - 10 + i * 7, yy, cxp - 8 + i * 7, yy - 10,
                      fill="#efe6dd", width=2, smooth=True)
    c.create_text(w * 0.03, h * 0.08, anchor="w", text="🐱 猫咖时光 · 宠物咖啡",
                  fill="#ffe0b2", font=("", 12, "bold"))


# ═══════════════ 实景组图：苏州 · 淀山湖老街 ═══════════════
# 组图来源：微信公众号文章（探访｜苏州昆山淀山湖老街）
# 目录：<项目根>/data/scenes/dianshanhu/01.jpg … NN.jpg（可自行增删）
_DSH_DIRS = (
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "data", "scenes", "dianshanhu"),
    os.path.join(os.getcwd(), "data", "scenes", "dianshanhu"),
    os.path.join(os.path.expanduser("~"), ".stockyidong_scenes",
                 "dianshanhu"),
)
_DSH_FILES = None
_DSH_PHOTO = {}          # (idx, w, h) → PhotoImage（canvas 需持引用）


def _dsh_files():
    """组图文件列表（jpg/jpeg/png，按文件名排序）"""
    global _DSH_FILES
    if _DSH_FILES is not None:
        return _DSH_FILES
    files = []
    for d in _DSH_DIRS:
        try:
            fs = []
            for ext in ("*.jpg", "*.jpeg", "*.png"):
                fs += glob.glob(os.path.join(d, ext))
            fs = sorted(x for x in fs if os.path.basename(x)[0].isdigit())
            if fs:
                files = fs
                break
        except Exception:
            continue
    _DSH_FILES = files
    return files


def _dsh_photo(idx, path, w, h):
    """按画布尺寸等比裁切铺满，缓存 PhotoImage"""
    key = (idx, int(w), int(h))
    ph = _DSH_PHOTO.get(key)
    if ph is not None:
        return ph
    from PIL import Image, ImageTk
    im = Image.open(path).convert("RGB")
    iw, ih = im.size
    sc = max(w / max(1, iw), h / max(1, ih))
    nw, nh = max(1, int(iw * sc)), max(1, int(ih * sc))
    if (nw, nh) != (iw, ih):
        im = im.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - int(w)) // 2, (nh - int(h)) // 2
    im = im.crop((left, top, left + max(1, int(w)), top + max(1, int(h))))
    ph = ImageTk.PhotoImage(im)
    if len(_DSH_PHOTO) > 6:       # 只留最近几张，当前这张必须保留
        for k in [x for x in _DSH_PHOTO if x != key]:
            _DSH_PHOTO.pop(k, None)
    _DSH_PHOTO[key] = ph
    return ph


def _scene_淀山湖老街(c, w, h, lv, t, st):
    """苏州淀山湖老街实景组图：约每 5 秒轮播一张，叠加晨雾 / 浮尘 / 暗角"""
    files = _dsh_files()
    if not files:
        _scene_古镇水乡(c, w, h, lv, t, st)
        return
    if not isinstance(st, dict):
        st = {}
    n = int(st.get("dsh_n") or 0) + 1
    st["dsh_n"] = n
    idx = (n // 50) % len(files)
    try:
        ph = _dsh_photo(idx, files[idx], w, h)
    except Exception:
        _scene_古镇水乡(c, w, h, lv, t, st)
        return
    c.create_image(0, 0, anchor="nw", image=ph, tags="climate")
    # 上下暗角（stipple 半透明），让左上角文字 / 底部仪表可读
    for y0, y1, stp in ((0.00, 0.10, "gray50"), (0.10, 0.22, "gray25"),
                        (0.22, 0.34, "gray12"), (0.84, 1.00, "gray25")):
        c.create_rectangle(0, h * y0, w, h * y1, fill="#0b1220",
                           outline="", stipple=stp, tags="climate")
    # 晨雾：缓慢横向漂移
    for i in range(3):
        cx = (w * (0.18 + i * 0.30) + math.sin(t * 0.25 + i * 1.3) * w * 0.10)
        cy = h * (0.54 + 0.09 * i)
        rw, rh = w * 0.30, h * 0.08
        c.create_oval(cx - rw, cy - rh, cx + rw, cy + rh, fill="#ffffff",
                      outline="", stipple="gray12", tags="climate")
    # 浮尘光点
    for k in range(8):
        x = (k * 149 + t * 11) % max(1, w)
        y = h * 0.20 + (h * 0.55 * abs(math.sin(k * 1.7 + t * 0.5)))
        c.create_oval(x - 2, y - 2, x + 2, y + 2, fill="#fff8e1",
                      outline="", tags="climate")
    # 组图序号
    c.create_text(w - 10, h - 8, anchor="se",
                  text=f"苏州 · 淀山湖老街 {idx + 1}/{len(files)}",
                  fill="#e3f2fd", font=("", 9), tags="climate")


_DRAWERS = {
    "高山云海": _scene_高山云海, "草原牧歌": _scene_草原牧歌,
    "大漠孤烟": _scene_大漠孤烟, "林海雪原": _scene_林海雪原,
    "瀑布飞流": _scene_瀑布飞流, "大江东去": _scene_大江东去,
    "湖光山色": _scene_湖光山色, "海底世界": _scene_海底世界,
    "城市夜景": _scene_城市夜景, "古镇水乡": _scene_古镇水乡,
    "江南烟雨": _scene_江南烟雨, "雪乡炊烟": _scene_雪乡炊烟,
    "漫天星空": _scene_漫天星空, "极光之夜": _scene_极光之夜,
    "月球荒原": _scene_月球荒原, "太空漫游": _scene_太空漫游,
    "火山熔岩": _scene_火山熔岩, "樱花小径": _scene_樱花小径,
    "金色稻田": _scene_金色稻田, "茶山晨雾": _scene_茶山晨雾,
    "帆船出海": _scene_帆船出海, "篝火露营": _scene_篝火露营,
    "云海日出": _scene_云海日出, "黄昏公路": _scene_黄昏公路,
    "雨巷伞影": _scene_雨巷伞影, "窗边书房": _scene_窗边书房,
    "咖啡馆雨窗": _scene_咖啡馆雨窗, "荷塘月色": _scene_荷塘月色,
    "冰川蓝湖": _scene_冰川蓝湖, "沙漠星河": _scene_沙漠星河,
    "餐饮小馆": _scene_餐饮小馆, "娱乐电玩": _scene_娱乐电玩,
    "萌宠乐园": _scene_萌宠乐园, "热带海岛": _scene_热带海岛,
    "公路服务区": _scene_公路服务区,
    "烟花大会": _scene_烟花大会, "运动赛场": _scene_运动赛场,
    "城市天际线": _scene_城市天际线, "猫咖时光": _scene_猫咖时光,
    "淀山湖老街": _scene_淀山湖老街,
}


def draw(c, w, h, name, level, t, state):
    """绘制指定场景；state 用于保存粒子等动态数据（切换场景时清空）。"""
    fn = _DRAWERS.get(name) or _scene_高山云海
    fn(c, w, h, level, t, state)


# ═══════════════ 元素库（景点 / 运动 / 娱乐 / 美食 / 饮料 / 宠物 / 节日 / 行动） ═══════════════
# 与 30 个「场景」并列的可选元素，可在气候弹窗中按类别自由组合，叠加到画面上。

# 世界知名景点 100 处
SPOTS = [
    "埃菲尔铁塔", "卢浮宫", "巴黎圣母院", "凡尔赛宫", "圣米歇尔山",
    "大本钟", "伦敦塔桥", "巨石阵", "爱丁堡城堡", "罗马斗兽场",
    "比萨斜塔", "威尼斯水城", "圣马可广场", "米兰大教堂", "圣彼得大教堂",
    "圣家堂", "阿尔罕布拉宫", "马德里王宫", "贝伦塔", "阿姆斯特丹运河",
    "布鲁塞尔大广场", "科隆大教堂", "新天鹅堡", "勃兰登堡门", "布拉格查理大桥",
    "布拉格城堡", "美泉宫", "布达佩斯国会大厦", "雅典卫城", "圣托里尼",
    "莫斯科红场", "圣瓦西里大教堂", "克里姆林宫", "冬宫", "圣索菲亚大教堂",
    "卡帕多奇亚", "冰岛蓝湖", "挪威峡湾", "北极极光", "金字塔",
    "狮身人面像", "卢克索神庙", "阿布辛贝神庙", "佩特拉古城", "死海",
    "哈利法塔", "帆船酒店", "谢赫扎耶德清真寺", "麦加禁寺", "泰姬陵",
    "恒河", "吴哥窟", "下龙湾", "曼谷大皇宫", "普吉岛",
    "巴厘岛海神庙", "婆罗浮屠", "马六甲古城", "鱼尾狮公园", "滨海湾花园",
    "富士山", "京都清水寺", "伏见稻荷大社", "东京塔", "金阁寺",
    "奈良东大寺", "首尔景福宫", "济州岛", "长城", "故宫",
    "天坛", "兵马俑", "布达拉宫", "张家界", "桂林漓江",
    "黄山", "西湖", "九寨沟", "丽江古城", "莫高窟",
    "泰山", "外滩", "维多利亚港", "台北101", "日月潭",
    "悉尼歌剧院", "大堡礁", "乌鲁鲁巨石", "米尔福德峡湾", "自由女神像",
    "帝国大厦", "金门大桥", "科罗拉多大峡谷", "黄石公园", "尼亚加拉瀑布",
    "时代广场", "威基基海滩", "马丘比丘", "复活节岛石像", "伊瓜苏瀑布",
]

# 各种运动
SPORTS = [
    "足球", "篮球", "排球", "沙滩排球", "乒乓球", "羽毛球", "网球", "棒球",
    "垒球", "高尔夫", "台球", "保龄球", "游泳", "跳水", "花样游泳", "水球",
    "冲浪", "帆船", "赛艇", "皮划艇", "划船", "潜水", "浮潜", "滑板",
    "轮滑", "滑雪", "单板滑雪", "滑冰", "花样滑冰", "冰球", "冰壶", "雪橇",
    "跑步", "马拉松", "越野跑", "竞走", "跨栏", "跳高", "跳远", "三级跳远",
    "撑杆跳", "铅球", "铁饼", "标枪", "体操", "艺术体操", "蹦床", "举重",
    "拳击", "散打", "跆拳道", "柔道", "摔跤", "击剑", "射箭", "射击",
    "马术", "自行车", "山地车", "小轮车", "攀岩", "攀冰", "跳伞", "滑翔伞",
    "热气球", "铁人三项", "定向越野", "徒步", "登山", "飞盘", "橄榄球", "板球",
    "曲棍球", "手球", "藤球", "毽子", "跳绳", "太极拳", "瑜伽", "普拉提",
    "健身", "街舞", "霹雳舞", "拉丁舞", "国标舞", "赛车", "卡丁车", "摩托艇",
    "帆板", "龙舟", "飞镖", "电竞",
]

# 娱乐活动
FUNS = [
    "打麻将", "斗地主", "下象棋", "下围棋", "打扑克", "唱KTV", "看电影",
    "看话剧", "听音乐会", "逛博物馆", "逛夜市", "泡温泉", "密室逃脱",
    "剧本杀", "玩桌游", "打游戏", "抓娃娃", "听相声", "跳广场舞", "钓鱼",
    "露营", "野餐", "烧烤", "放风筝",
]

# 世界菜系
FOODS = [
    "川菜", "粤菜", "湘菜", "鲁菜", "苏菜", "浙菜", "闽菜", "徽菜",
    "东北菜", "西北菜", "云南菜", "日式料理", "韩国料理", "泰国菜",
    "越南菜", "印度咖喱", "意大利菜", "法国菜", "西班牙菜", "墨西哥菜",
    "土耳其菜", "希腊菜", "中东烤肉", "美式汉堡", "巴西烤肉",
]

# 饮料
DRINKS = [
    "咖啡", "拿铁", "珍珠奶茶", "绿茶", "红茶", "乌龙茶", "果汁",
    "汽水", "啤酒", "红酒", "香槟", "鸡尾酒", "豆浆", "酸梅汤",
]

# 宠物
PETS = [
    "猫咪", "狗狗", "仓鼠", "兔子", "金鱼", "鹦鹉", "乌龟", "龙猫",
    "荷兰猪", "蜥蜴", "蜘蛛", "小蛇",
]

# 节日（传统 + 现代 + 世界）
HOLIDAYS = [
    "春节", "元宵节", "龙抬头", "清明节", "端午节", "七夕节", "中元节",
    "中秋节", "重阳节", "冬至", "腊八节", "小年", "除夕", "元旦",
    "情人节", "妇女节", "植树节", "愚人节", "劳动节", "母亲节", "儿童节",
    "父亲节", "教师节", "国庆节", "感恩节", "万圣节", "圣诞节", "复活节",
    "狂欢节", "泼水节", "火把节", "那达慕", "啤酒节", "樱花节",
    "盂兰盆节", "光明节", "排灯节", "开斋节", "古尔邦节",
]

# 行动
ACTIONS = [
    "开车", "上班", "开会", "烧饭", "买菜", "洗碗", "扫地", "洗衣服",
    "晾衣服", "遛狗", "带娃", "读书", "写字", "敲代码", "加班", "挤地铁",
    "骑车", "等公交", "点外卖", "逛超市", "理发", "刷牙", "睡觉", "喝咖啡",
    "打电话", "拍照", "刷手机", "排队", "打伞", "挥手",
]
