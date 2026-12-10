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

import math
import random

SCENES = [
    "高山云海", "草原牧歌", "大漠孤烟", "林海雪原", "瀑布飞流",
    "大江东去", "湖光山色", "海底世界", "城市夜景", "古镇水乡",
    "江南烟雨", "雪乡炊烟", "漫天星空", "极光之夜", "月球荒原",
    "太空漫游", "火山熔岩", "樱花小径", "金色稻田", "茶山晨雾",
    "帆船出海", "篝火露营", "云海日出", "黄昏公路", "雨巷伞影",
    "窗边书房", "咖啡馆雨窗", "荷塘月色", "冰川蓝湖", "沙漠星河",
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
}


def draw(c, w, h, name, level, t, state):
    """绘制指定场景；state 用于保存粒子等动态数据（切换场景时清空）。"""
    fn = _DRAWERS.get(name) or _scene_高山云海
    fn(c, w, h, level, t, state)
