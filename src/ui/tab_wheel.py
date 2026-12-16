# -*- coding: utf-8 -*-
"""🎡 板块大转盘 — 转盘选主线板块 + 前 5 个股

玩法与编码：
  · 一个扇区 = 一个行业板块，**扇区越长 = 成交额（资金量）越大**（玫瑰图）
  · 扇区颜色 = 板块强度（涨跌幅）：红（涨）→ 橙 → 灰（平）→ 青 → 绿（跌）
    普涨整盘通红、普跌整盘通绿，一眼看出强弱
  · 转速 = 两市成交额：成交额越大转得越快（1.5 万亿≈100°/s，3 万亿≈240°/s）
  · 每轮减速停靠 → 指针板块 = 本轮选中主线板块 → 右侧列出该板块前 5 个股
  · 背景 = 气候情绪场景（12 种，可调强度）；全程静音
  · 📹 录像（GIF）／😀 表情包（PNG）自动落到导出目录

数据源：新浪行业板块（成交额/领涨股/成分股）→ 腾讯行业（成交额）降级；
        两市成交额 = 上证 + 深证（腾讯行情）。
"""
from __future__ import annotations

import json
import math
import os
import queue
import random
import subprocess
import threading
import time
import traceback

import tkinter as tk
from tkinter import ttk

# ══════════════════════ 主题配色 ══════════════════════
_DARK = "#0a1220"
_PANEL = "#0e1726"
_LINE = "#24405f"
_TEXT = "#dbe7f3"
_SUB = "#8fa6bd"
_RED = "#ef5350"
_GREEN = "#26a69a"
_GOLD = "#ffd54f"

_FONT_CANDIDATES = (
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
)


def _export_dir():
    """导出目录：沿用「📤 提取保存」里选择的目录，默认桌面。"""
    try:
        with open(os.path.expanduser("~/.stockyidong_export_dir.json"),
                  "r", encoding="utf-8") as f:
            d = (json.load(f) or {}).get("dir") or ""
        if d and os.path.isdir(d):
            return d
    except Exception:
        pass
    d = os.path.expanduser("~/Desktop")
    return d if os.path.isdir(d) else os.path.expanduser("~")


# ══════════════════════ 人物（复用气候人物库）══════════════════════
_WHEEL_CFG = os.path.expanduser("~/.stockyidong_wheel.json")


def _load_cfg():
    try:
        with open(_WHEEL_CFG, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {}
    except Exception:
        return {}


def _save_cfg(cfg):
    try:
        with open(_WHEEL_CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def persona_list():
    """气候系统的人物库（内置默认头像 + personas 目录）。"""
    try:
        from ui.climate import _persona_list as _pl
        rows = [p for p in _pl() if os.path.isfile(p)]
        if rows:
            return rows
    except Exception:
        pass
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "assets", "persona_hippo.jpg")
    return [p] if os.path.isfile(p) else []


def persona_dir():
    try:
        from ui.climate import _PERSONA_DIR
        return _PERSONA_DIR
    except Exception:
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets", "personas")


def import_persona(parent=None):
    """导入一张图片当人物：复制进 personas 目录并返回路径。"""
    from tkinter import filedialog
    p = filedialog.askopenfilename(
        parent=parent, title="选择人物图片",
        filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.gif *.bmp"),
                   ("全部文件", "*.*")])
    if not p:
        return ""
    try:
        import shutil
        d = persona_dir()
        os.makedirs(d, exist_ok=True)
        ext = os.path.splitext(p)[1].lower() or ".png"
        dst = os.path.join(d, f"persona_{time.strftime('%Y%m%d_%H%M%S')}{ext}")
        shutil.copyfile(p, dst)
        return dst
    except Exception as e:
        print(f"[大转盘] 导入人物失败: {e}", flush=True)
        return ""


# ══════════════════════ 数据 ══════════════════════
_SINA_HDR = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
    "Referer": "https://finance.sina.com.cn/",
}
_TX_HDR = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://stockapp.finance.qq.com/",
}
_SINA_NODE = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/"
              "json_v2.php/Market_Center.getHQNodeData")


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def fetch_sectors(timeout=8):
    """行业板块：[{code,name,pct,amt(亿),lead}]，按涨跌幅降序。

    新浪行业 49 个（带成交额、领涨股、成分股可查）→ 腾讯行业 31 个降级。
    """
    rows = []
    try:
        import requests
        r = requests.get("https://vip.stock.finance.sina.com.cn/q/view/"
                         "newSinaHy.php", headers=_SINA_HDR, timeout=timeout)
        r.encoding = "gbk"
        data = json.loads(r.text.split("=", 1)[1].strip().rstrip(";"))
        for _k, raw in data.items():
            f = str(raw).split(",")
            if len(f) < 13:
                continue
            rows.append({"code": f[0], "name": f[1], "pct": _num(f[5]),
                         "amt": round(_num(f[7]) / 1e8, 2),
                         "lead": f[12]})
    except Exception as e:
        print(f"[大转盘] 新浪行业失败: {e}", flush=True)
        rows = []
    if rows:
        rows.sort(key=lambda x: x["pct"], reverse=True)
        return rows
    try:
        import requests
        r = requests.get("https://proxy.finance.qq.com/cgi/cgi-bin/rank/pt/"
                         "getRank",
                         params={"board_type": "hy", "sort_type": "price",
                                 "direct": "down", "offset": 0, "count": 60},
                         headers=_TX_HDR, timeout=timeout)
        for it in ((r.json().get("data") or {}).get("rank_list") or []):
            rows.append({"code": str(it.get("code") or ""),
                         "name": str(it.get("name") or ""),
                         "pct": _num(it.get("zdf")),
                         "amt": round(_num(it.get("turnover")) / 1e4, 2),
                         "lead": str((it.get("lzg") or {}).get("name") or "")})
    except Exception as e:
        print(f"[大转盘] 腾讯行业失败: {e}", flush=True)
        rows = []
    rows = [x for x in rows if x["name"]]
    rows.sort(key=lambda x: x["pct"], reverse=True)
    return rows


def fetch_sector_stocks(node, top=5, timeout=8):
    """板块前 N 强成分股（剔除 ST/退市，按涨幅排序）。"""
    try:
        import requests
        r = requests.get(_SINA_NODE,
                         params={"page": 1, "num": 60, "sort": "changepercent",
                                 "asc": 0, "node": node, "symbol": "",
                                 "_s_r_a": "page"},
                         headers=_SINA_HDR, timeout=timeout)
        lst = json.loads(r.text) or []
    except Exception as e:
        print(f"[大转盘] 成分股失败 {node}: {e}", flush=True)
        return []
    out = []
    for it in lst:
        nm = str(it.get("name") or "")
        if not nm or "ST" in nm.upper() or "退" in nm:
            continue
        px = _num(it.get("trade"))
        if px <= 0:
            continue
        out.append({"code": str(it.get("code") or ""), "name": nm,
                    "price": px, "pct": _num(it.get("changepercent")),
                    "amt": round(_num(it.get("amount")) / 1e8, 2)})
    out.sort(key=lambda x: x["pct"], reverse=True)
    return out[:top]


def fetch_turnover(timeout=6):
    """两市成交额（亿元）= 上证 + 深证。"""
    try:
        import requests
        r = requests.get("https://qt.gtimg.cn/q=sh000001,sz399001",
                         headers=_TX_HDR, timeout=timeout)
        r.encoding = "gbk"
        total = 0.0
        for seg in r.text.split(";"):
            p = seg.split("~")
            if len(p) > 37:
                total += _num(p[37]) / 1e4      # 万元 → 亿元
        return round(total, 1)
    except Exception as e:
        print(f"[大转盘] 成交额失败: {e}", flush=True)
        return 0.0


def _fmt_amt(a):
    a = _num(a)
    if a >= 10000:
        return f"{a / 10000:.2f}万亿"
    return f"{a:.0f}亿"


# ══════════════════════ 颜色 ══════════════════════
def _mix(a, b, f):
    f = max(0.0, min(1.0, f))
    return tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def _hex(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _heat(pct):
    """涨跌幅 → 颜色：红(涨) → 橙 → 灰(平) → 青 → 绿(跌)，±4% 打满。"""
    x = max(-1.0, min(1.0, _num(pct) / 4.0))
    if x >= 0:
        if x > 0.45:
            return _mix((242, 138, 62), (212, 34, 42), (x - 0.45) / 0.55)
        return _mix((186, 190, 196), (242, 138, 62), x / 0.45)
    a = -x
    if a > 0.45:
        return _mix((64, 178, 186), (24, 122, 62), (a - 0.45) / 0.55)
    return _mix((186, 190, 196), (64, 178, 186), a / 0.45)


# ══════════════════════ 气候/场景主题 ══════════════════════
THEMES = {
    "晚霞晴空": ("#0e1a33", "#f4845f", "cloud"),
    "晴朗蓝天": ("#0b2a4a", "#7ec8e3", "spark"),
    "雨中漫步": ("#0d1a24", "#26414f", "rain"),
    "大雪纷飞": ("#0c1622", "#3b5062", "snow"),
    "雷暴夜": ("#05080f", "#1b2534", "storm"),
    "星空银河": ("#03060f", "#0d1730", "star"),
    "极光之夜": ("#02101a", "#0a3b46", "aurora"),
    "海底世界": ("#012531", "#035066", "bubble"),
    "火山熔岩": ("#1a0705", "#4a1505", "lava"),
    "霓虹都市": ("#120620", "#2a0a3c", "neon"),
    "大漠星河": ("#1c1206", "#4a3418", "sand"),
    "樱花小径": ("#1b1020", "#5a2a3a", "petal"),
}
THEME_ORDER = list(THEMES)

def _rv(i, salt=0):
    """确定性伪随机（同一 i/salt 每帧一致，粒子才不会乱跳）。"""
    return random.Random(i * 7919 + salt * 104729).random()


# ══════════════════════ 渲染器 ══════════════════════
class _Board:
    """PIL 渲染：背景（气候场景）+ 转盘 + 指针/HUD。"""

    def __init__(self):
        self.w = self.h = 0
        self.cx = self.cy = 0
        self.r = 200
        self.rot = 0.0
        self.sectors = []
        self.mainline = set()
        self.sel = -1
        self.theme = THEME_ORDER[0]
        self.level = 60
        self.turnover = 0.0
        self.speed = 45.0
        self.up_all = None      # 全市场板块上涨占比（扇区筛选后仍按全量算）
        self.persona = ""       # 人物图片路径
        self.persona_mode = "off"   # off / orbit(骑盘旋转) / hub(中心跳舞)
        self.bounce = False     # 停靠时人物跳一下
        self._pimgs = {}
        self._bg = None
        self._wheel = None
        self._wc = 0
        self._key = None
        self._fonts = {}

    # ── 字体 ──
    def font(self, size, bold=False):
        key = (int(size), bool(bold))
        if key in self._fonts:
            return self._fonts[key]
        from PIL import ImageFont
        paths = list(_FONT_CANDIDATES)
        if bold:
            paths.insert(0, "/System/Library/Fonts/STHeiti Medium.ttc")
        f = None
        for p in paths:
            if os.path.isfile(p):
                try:
                    f = ImageFont.truetype(p, int(size))
                    break
                except Exception:
                    continue
        if f is None:
            f = ImageFont.load_default()
        self._fonts[key] = f
        return f

    # ── 布局 ──
    def layout(self, w, h, panel_w=340):
        if (w, h) == (self.w, self.h):
            return
        self.w, self.h = w, h
        self.cx = int((w - panel_w) / 2)
        self.cy = int(h * 0.52)
        self.r = int(min((w - panel_w) * 0.46, h * 0.42))
        self._bg = None
        self._wheel = None

    # ── 数据 ──
    def set_data(self, sectors, turnover=0.0):
        self.sectors = list(sectors or [])
        self.turnover = _num(turnover)
        self._wheel = None
        self._bg = None
        self._key = None
        amts = [s["amt"] for s in self.sectors] or [1]
        self.amax = max(amts) or 1
        # 主线：强度 60% + 资金 40%
        pmax = max([abs(s["pct"]) for s in self.sectors] or [1]) or 1
        ranked = sorted(
            self.sectors,
            key=lambda s: -((s["pct"] / pmax) * 0.6
                            + math.sqrt(max(0.0, s["amt"]) / self.amax) * 0.4))
        self.mainline = {s["name"] for s in ranked[:5]}

    def up_ratio(self):
        if not self.sectors:
            return 0.5
        return sum(1 for s in self.sectors if s["pct"] > 0) / len(self.sectors)

    def idx_at(self, rot, pointer=90.0):
        n = len(self.sectors)
        if not n:
            return -1
        step = 360.0 / n
        return int(((pointer - rot) % 360.0) // step) % n

    # ── 背景 ──
    def _build_bg(self):
        from PIL import Image, ImageDraw
        w, h = self.w, self.h
        top, bot, _kind = THEMES.get(self.theme, THEMES[THEME_ORDER[0]])
        top, bot = _hex(top), _hex(bot)
        img = Image.new("RGB", (w, h), top)
        d = ImageDraw.Draw(img)
        bands = 72
        for i in range(bands):
            d.rectangle([0, h * i // bands, w, h * (i + 1) // bands + 1],
                        fill=_mix(top, bot, (i / (bands - 1)) ** 0.85))
        # 情绪光晕：普涨 → 红晕，普跌 → 绿晕
        up = self.up_ratio()
        tint = (_hex(_RED) if up >= 0.58 else
                _hex(_GREEN) if up <= 0.42 else (208, 160, 60))
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for k in range(9, 0, -1):
            rr = int(self.r * (0.62 + k * 0.10))
            gd.ellipse([self.cx - rr, self.cy - rr,
                        self.cx + rr, self.cy + rr],
                       outline=(*tint, 9), width=max(2, rr // 16))
        # 暗角
        for i in range(5):
            a = 26 - i * 4
            gd.rectangle([0, 0, w, h], outline=(0, 0, 0, max(0, a)),
                         width=max(1, i * 26))
        self._bg = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

    # ── 粒子 ──
    def _particles(self, img, t):
        from PIL import Image, ImageDraw
        kind = THEMES.get(self.theme, THEMES[THEME_ORDER[0]])[2]
        w, h = self.w, self.h
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        n = int(40 + self.level * 1.5)
        if kind in ("rain", "storm"):
            for i in range(n):
                sp = 0.7 + _rv(i, 3)
                x = (_rv(i, 1) * (w + 140) + 55 * t * sp) % (w + 140) - 70
                y = (_rv(i, 2) * h + 950 * sp * t) % (h + 90) - 45
                d.line([x, y, x - 6, y - 24], fill=(175, 205, 230, 90), width=1)
            if kind == "storm" and int(t * 1.3) % 9 == 2:
                d.rectangle([0, 0, w, h], fill=(255, 255, 255, 26))
        elif kind == "snow":
            for i in range(n):
                x = (_rv(i, 4) * w + math.sin(t * 0.9 + i) * 24 + 14 * t) % w
                y = (_rv(i, 5) * h + 58 * t) % h
                rr = 1 + int(2.4 * _rv(i, 6))
                d.ellipse([x - rr, y - rr, x + rr, y + rr],
                          fill=(236, 245, 252, 150))
        elif kind in ("star", "sand"):
            for i in range(int(n * 0.9)):
                x, y = _rv(i, 7) * w, _rv(i, 8) * h * (0.9 if kind == "star" else 1)
                tw = 0.4 + 0.6 * abs(math.sin(t * 1.5 + i * 1.7))
                c = int(120 + 130 * tw)
                if kind == "star":
                    d.ellipse([x, y, x + 2, y + 2],
                              fill=(c, c, min(255, c + 18), 210))
                else:
                    d.line([x, y, x + 16 + 10 * tw, y - 3],
                           fill=(214, 184, 132, 60), width=1)
        elif kind == "aurora":
            for band in range(4):
                for k in range(18):
                    x = w * (band / 4) + math.sin(t * 0.4 + k * 0.5 + band) * 90
                    y0 = h * 0.05 + k * h * 0.035
                    d.line([x, y0, x + 26, y0 + 34],
                           fill=(60 + band * 12, 170 + band * 14,
                                 150, 24), width=16)
        elif kind == "bubble":
            for i in range(int(n * 0.7)):
                x = _rv(i, 9) * w
                y = h - ((_rv(i, 10) * h + 34 * t) % (h + 60))
                rr = 2 + int(6 * _rv(i, 11))
                d.ellipse([x - rr, y - rr, x + rr, y + rr],
                          outline=(190, 235, 250, 90), width=1)
        elif kind in ("lava", "petal", "spark"):
            col = {"lava": (255, 150, 50), "petal": (255, 183, 197),
                   "spark": (255, 236, 150)}[kind]
            for i in range(int(n * 0.8)):
                x = (_rv(i, 12) * w + math.sin(t + i) * 20) % w
                y = h - ((_rv(i, 13) * h + (40 + 30 * _rv(i, 14)) * t)
                         % (h + 40))
                rr = 1 + int(2 * _rv(i, 15))
                d.ellipse([x - rr, y - rr, x + rr, y + rr],
                          fill=(*col, 150))
        elif kind == "neon":
            for i in range(10):
                x = (i + 0.5) * w / 10
                d.rectangle([x - 2, 0, x + 2, h], fill=(120, 60, 200, 16))
            for i in range(int(n * 0.6)):
                x = _rv(i, 16) * w
                y = (_rv(i, 17) * h + 60 * t * (0.5 + _rv(i, 18))) % h
                d.ellipse([x, y, x + 2, y + 2], fill=(255, 120, 220, 170))
        else:   # cloud：几团柔光
            for i in range(6):
                x = (_rv(i, 19) * w + 12 * t) % (w + 300) - 150
                y = h * (0.12 + 0.1 * _rv(i, 20))
                rr = 90 + 70 * _rv(i, 21)
                d.ellipse([x - rr, y - rr * 0.42, x + rr, y + rr * 0.42],
                          fill=(255, 245, 235, 18))
        img.alpha_composite(ov)

    # ── 转盘本体（预渲染，逐帧整图旋转）──
    def _fit(self, txt, maxw, font):
        """文字超出扇区长度时逐级缩字号。"""
        size = int(getattr(font, "size", 12) or 12)
        f = font
        while f.getlength(txt) > maxw and size > 8:
            size -= 1
            f = self.font(size, True)
        return f

    def _paste_text(self, img, txt, font, x, y, deg, fill, alpha=255):
        from PIL import Image, ImageDraw
        bb = font.getbbox(txt)
        tw, th = max(1, bb[2] - bb[0]), max(1, bb[3] - bb[1])
        tile = Image.new("RGBA", (tw + 8, th + 8), (0, 0, 0, 0))
        sw = 1 if int(getattr(font, "size", 12) or 12) >= 18 else 0
        ImageDraw.Draw(tile).text((4 - bb[0], 4 - bb[1]), txt, font=font,
                                  fill=(*fill, alpha), stroke_width=sw,
                                  stroke_fill=(0, 0, 0, 170))
        ang = deg if (deg <= 90 or deg >= 270) else deg + 180
        tile = tile.rotate(ang, expand=True, resample=Image.BICUBIC)
        img.alpha_composite(tile, (int(x - tile.width / 2),
                                   int(y - tile.height / 2)))

    def _build_wheel(self):
        from PIL import Image, ImageDraw
        r = self.r
        wc = r + 24
        self._wc = wc
        img = Image.new("RGBA", (wc * 2, wc * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        n = len(self.sectors)
        if not n:
            self._wheel = img
            return
        step = 360.0 / n
        dense = n > 28          # 扇区多时只写板块名，涨幅看颜色 + 中心轮毂
        fz = 0.050 if n <= 30 else (0.042 if n <= 42 else 0.034)
        f_name = self.font(max(10, int(r * fz)), True)
        r_in = max(r * (0.34 if n > 42 else (0.30 if dense else 0.27)), 10)
        for i, s in enumerate(self.sectors):
            a0, a1 = i * step, (i + 1) * step
            amt = max(0.0, _num(s["amt"]))
            rr = r * (0.66 + 0.34 * math.sqrt(min(1.0, amt / (self.amax or 1))))
            col = _heat(s["pct"])
            # 资金量越大越亮
            col = _mix(col, (255, 255, 255),
                       0.04 + 0.12 * min(1.0, amt / (self.amax or 1)))
            seg = max(3, int((a1 - a0) / 1.5))
            pts = [(wc, wc)]
            for k in range(seg + 1):
                a = math.radians(a0 + (a1 - a0) * k / seg)
                pts.append((wc + rr * math.cos(a), wc - rr * math.sin(a)))
            d.polygon(pts, fill=(*col, 255), outline=(8, 14, 22, 255))
            # 主线板块加金圈
            if s["name"] in self.mainline:
                d.arc([wc - rr - 5, wc - rr - 5, wc + rr + 5, wc + rr + 5],
                      start=-a1, end=-a0, fill=(255, 213, 79, 255), width=4)
            mid = (a0 + a1) / 2
            rad = math.radians(mid)
            txt = (s["name"] if dense
                   else f"{s['name']} {_num(s['pct']):+.1f}%")
            f = self._fit(txt, (rr - r_in) * 0.94, f_name)
            tw = f.getlength(txt)
            # 右半边从内向外排，左半边从外向内排（避免倒字）
            if mid <= 90 or mid >= 270:
                lr = r_in + tw / 2
            else:
                lr = rr * 0.97 - tw / 2
            lr = max(r_in + tw / 2, min(rr * 0.97 - tw / 2, lr))
            nx = wc + lr * math.cos(rad)
            ny = wc - lr * math.sin(rad)
            self._paste_text(img, txt, f, nx, ny, mid, (255, 255, 255))
        # 外圈刻度
        d.ellipse([wc - r - 12, wc - r - 12, wc + r + 12, wc + r + 12],
                  outline=(120, 170, 215, 120), width=2)
        d.ellipse([wc - r - 22, wc - r - 22, wc + r + 22, wc + r + 22],
                  outline=(120, 170, 215, 40), width=1)
        self._wheel = img

    # ── 人物 ──
    def _persona_img(self, hgt):
        """人物卡片（等比缩放 + 圆角 + 金边），按高度缓存。"""
        key = (self.persona, int(hgt))
        if key in self._pimgs:
            return self._pimgs[key]
        try:
            from PIL import Image, ImageDraw
            im = Image.open(self.persona)
            if im.mode != "RGBA":
                im = im.convert("RGBA")
            nw = max(1, int(im.width * hgt / im.height))
            im = im.resize((nw, int(hgt)), Image.LANCZOS)
            rad = max(6, int(hgt) // 8)
            mask = Image.new("L", im.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                [0, 0, im.size[0] - 1, im.size[1] - 1], radius=rad, fill=255)
            card = Image.new("RGBA", im.size, (0, 0, 0, 0))
            card.paste(im, (0, 0), mask)
            ImageDraw.Draw(card).rounded_rectangle(
                [0, 0, card.size[0] - 1, card.size[1] - 1], radius=rad,
                outline=(255, 213, 79, 255), width=max(2, int(hgt) // 40))
            self._pimgs[key] = card
            return card
        except Exception as e:
            print(f"[大转盘] 人物加载失败: {e}", flush=True)
            self.persona = ""
            return None

    def _draw_persona(self, img, t):
        """跳舞：上下弹跳 + 左右摇摆 + 缩放；骑盘模式随转盘一起转。"""
        from PIL import Image, ImageDraw
        r, cx, cy = self.r, self.cx, self.cy
        if self.persona_mode == "orbit":
            ang = math.radians(90.0 + self.rot)
            px = cx + r * 0.96 * math.cos(ang)
            base_y = cy - r * 0.96 * math.sin(ang) + 6
            hgt = int(r * 0.28)
        else:
            px = cx
            base_y = cy - int(r * 0.245) * 1.02
            hgt = int(r * 0.25)
        im = self._persona_img(hgt)
        if im is None:
            return
        bob = math.sin(t * 3.4) * hgt * 0.07
        if self.bounce:      # 停靠/中奖时蹦一下
            bob -= abs(math.sin(t * 5.2)) * hgt * 0.22
        sway = math.sin(t * 1.7) * 7.0
        im = im.rotate(sway, resample=Image.BICUBIC, expand=True)
        d = ImageDraw.Draw(img)
        shw = max(8, im.width * 0.34)
        d.ellipse([px - shw, base_y - 5, px + shw, base_y + 5],
                  fill=(0, 0, 0, 80))
        x0 = int(px - im.width / 2)
        y0 = int(round(base_y - im.height + bob))
        box = (max(0, -x0), max(0, -y0),
               min(im.width, img.width - x0), min(im.height, img.height - y0))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        img.alpha_composite(im.crop(box), (x0 + box[0], y0 + box[1]))

    # ── 单帧 ──
    def render(self, t=0.0, sel=-1, banner="", rec=False, caption=""):
        from PIL import Image, ImageDraw
        w, h = self.w, self.h
        if self._bg is None:
            self._build_bg()
        if self._wheel is None:
            self._build_wheel()
        img = self._bg.copy().convert("RGBA")
        self._particles(img, t)
        # 转盘（整图旋转）
        if self._wheel is not None:
            tile = self._wheel.rotate(self.rot % 360, resample=Image.BILINEAR,
                                      center=(self._wc, self._wc))
            img.alpha_composite(tile, (self.cx - self._wc, self.cy - self._wc))
        # 人物：骑在转盘上跟着转 / 站在中心跳舞
        if self.persona_mode != "off" and self.persona:
            self._draw_persona(img, t)
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        cx, cy, r = self.cx, self.cy, self.r
        # 选中扇区高亮（贴着扇区本身描一圈金边，不铺满整个圆）
        if 0 <= sel < len(self.sectors):
            s_sel = self.sectors[sel]
            step = 360.0 / len(self.sectors)
            a0 = sel * step + self.rot
            rr_sel = r * (0.66 + 0.34 * math.sqrt(min(
                1.0, max(0.0, _num(s_sel["amt"])) / (self.amax or 1))))
            seg = max(3, int(step / 1.5))
            d.polygon([(cx, cy)] + [
                (cx + (rr_sel + 6) * math.cos(math.radians(a0 + step * k / seg)),
                 cy - (rr_sel + 6) * math.sin(math.radians(a0 + step * k / seg)))
                for k in range(seg + 1)],
                fill=(255, 215, 80, 46), outline=(255, 215, 80, 230))
        # 指针
        py = cy - r - 6
        d.polygon([(cx, py + 40), (cx - 17, py - 16), (cx + 17, py - 16)],
                  fill=(255, 213, 79, 255), outline=(120, 90, 10, 255))
        # 中心轮毂
        hr = int(r * 0.245)
        d.ellipse([cx - hr - 4, cy - hr - 4, cx + hr + 4, cy + hr + 4],
                  fill=(9, 16, 26, 245), outline=(255, 213, 79, 235), width=3)
        d.ellipse([cx - hr, cy - hr, cx + hr, cy + hr],
                  fill=(14, 24, 38, 245))
        sel_s = self.sectors[sel] if 0 <= sel < len(self.sectors) else None
        if sel_s:
            nm = sel_s["name"]
            col = _heat(sel_s["pct"])
            self._ctext(d, cx, cy - hr * 0.42, nm,
                        self.font(max(12, int(hr * 0.52)), True), (255, 255, 255))
            self._ctext(d, cx, cy + hr * 0.18,
                        f"{_num(sel_s['pct']):+.2f}%",
                        self.font(max(12, int(hr * 0.48)), True), col)
            self._ctext(d, cx, cy + hr * 0.62, _fmt_amt(sel_s["amt"]),
                        self.font(max(9, int(hr * 0.30))), (255, 213, 79))
        else:
            self._ctext(d, cx, cy, "等待数据",
                        self.font(max(12, int(hr * 0.4)), True), _SUB_RGB)
        # HUD
        f_title = self.font(max(16, int(h * 0.024)), True)
        f_sub = self.font(max(11, int(h * 0.0145)))
        d.text((22, 16), "板块大转盘", font=f_title, fill=(255, 255, 255, 240))
        d.text((22, 16 + int(h * 0.032)),
               f"场景 {self.theme} · 强度 {self.level} · "
               f"转速 {self.speed:.0f}°/s",
               font=f_sub, fill=(190, 210, 230, 220))
        tr = _fmt_amt(self.turnover) if self.turnover else "—"
        d.text((w - 22, 16), f"两市成交额 {tr}", font=f_title,
               fill=(255, 230, 150, 240), anchor="ra")
        up = (self.up_all if self.up_all is not None
              else self.up_ratio()) * 100
        mood = "通通红" if up >= 58 else ("通通绿" if up <= 42 else "红绿参半")
        d.text((w - 22, 16 + int(h * 0.032)),
               f"上涨板块 {up:.0f}% · {mood}",
               font=f_sub, fill=(210, 225, 240, 220), anchor="ra")
        if banner:
            bw = int(self.font(max(13, int(h * 0.018))).getlength(banner)) + 40
            d.rounded_rectangle([cx - bw // 2, int(h * 0.045),
                                 cx + bw // 2, int(h * 0.045) + int(h * 0.042)],
                                radius=10, fill=(10, 18, 30, 205),
                                outline=(255, 213, 79, 210), width=2)
            self._ctext(d, cx, int(h * 0.045) + int(h * 0.021), banner,
                        self.font(max(13, int(h * 0.018)), True), (255, 255, 255))
        d.text((22, h - 34),
               "红=涨 绿=跌 · 扇区越长=成交额越大 · 点击转盘可锁定板块",
               font=f_sub, fill=(170, 195, 220, 210))
        if rec:
            d.ellipse([w - 132, h - 40, w - 118, h - 26], fill=(255, 60, 60, 255))
            d.text((w - 110, h - 44), "REC", font=f_sub, fill=(255, 120, 120, 240))
        if caption:
            f_cap = self.font(max(20, int(h * 0.05)), True)
            tw = f_cap.getlength(caption)
            by = int(h * 0.88)
            d.rounded_rectangle([cx - tw / 2 - 34, by - 36,
                                 cx + tw / 2 + 34, by + 36], radius=18,
                                fill=(10, 16, 26, 175),
                                outline=(255, 213, 79, 205), width=2)
            self._ctext(d, cx, by, caption, f_cap, (255, 255, 255), stroke=2)
            d.text((w - 22, h - 34), time.strftime("%Y-%m-%d %H:%M"),
                   font=f_sub, fill=(200, 215, 232, 200), anchor="ra")
        return Image.alpha_composite(img, ov).convert("RGB")

    def _ctext(self, d, x, y, txt, font, fill, stroke=0):
        d.text((x, y), txt, font=font, fill=(*fill, 255), anchor="mm",
               stroke_width=stroke, stroke_fill=(0, 0, 0, 200))


_SUB_RGB = (143, 166, 189)


# ══════════════════════ 窗口 ══════════════════════
class WheelMixin:
    """主界面「🎡 大转盘」入口。"""

    def _show_wheel(self):
        try:
            win = self._safe_toplevel(self.root)
        except Exception:
            win = tk.Toplevel(self.root)
        win.title("🎡 板块大转盘 — 转速跟成交额，红绿看强弱")
        try:
            win.state("zoomed")
        except Exception:
            win.geometry("1380x900")
        win.configure(bg=_DARK)

        # ── 顶部控制栏 ──
        bar = tk.Frame(win, bg="#0f1a2b")
        bar.pack(fill=tk.X)
        tk.Label(bar, text="🎡 大转盘", bg="#0f1a2b", fg=_GOLD,
                 font=("", 13, "bold")).pack(side=tk.LEFT, padx=(12, 10), pady=6)

        def _lab(t):
            return tk.Label(bar, text=t, bg="#0f1a2b", fg=_SUB, font=("", 10))

        CFG = _load_cfg()

        _lab("场景").pack(side=tk.LEFT, padx=(6, 2))
        v_theme = tk.StringVar(value=CFG.get("theme")
                               if CFG.get("theme") in THEME_ORDER
                               else THEME_ORDER[0])
        cb_theme = ttk.Combobox(bar, values=THEME_ORDER, textvariable=v_theme,
                                width=9, state="readonly")
        cb_theme.pack(side=tk.LEFT, padx=2)

        _lab("强度").pack(side=tk.LEFT, padx=(8, 2))
        v_level = tk.IntVar(value=int(CFG.get("level", 60) or 60))
        tk.Scale(bar, from_=10, to=100, orient=tk.HORIZONTAL, length=80,
                 variable=v_level, showvalue=False, bg="#0f1a2b",
                 highlightthickness=0, troughcolor="#20344d").pack(
            side=tk.LEFT, padx=2)

        _lab("板块数").pack(side=tk.LEFT, padx=(8, 2))
        v_cnt = tk.StringVar(value=str(CFG.get("count", "36")))
        ttk.Combobox(bar, values=["全部", "36", "24", "18"], textvariable=v_cnt,
                     width=5, state="readonly").pack(side=tk.LEFT, padx=2)

        v_main = tk.BooleanVar(value=bool(CFG.get("main", False)))
        tk.Checkbutton(bar, text="只转主线", variable=v_main, bg="#0f1a2b",
                       fg=_TEXT, selectcolor="#20344d", activebackground="#0f1a2b",
                       activeforeground=_GOLD, font=("", 10)).pack(
            side=tk.LEFT, padx=8)

        def _btn(t, bg, cmd):
            b = tk.Button(bar, text=t, bg=bg, fg="white", relief=tk.FLAT,
                          font=("", 10, "bold"), command=cmd)
            b.pack(side=tk.LEFT, padx=4, pady=4)
            return b

        st = {"paused": False, "recording": False, "rec_on": False,
              "rot": 0.0, "state": "spin", "t": 0.0, "last": time.time(),
              "t_spin": 0.0, "t_land0": 0.0, "rot0": 0.0, "rot1": 0.0,
              "t_show": 0.0, "target": -1, "sel": -1, "frames": [],
              "tick_i": 0, "last_idx": -1, "banner": "", "up": 50.0}

        lbl_msg = tk.Label(bar, text="正在取数…", bg="#0f1a2b", fg=_GOLD,
                           font=("", 10))
        lbl_msg.pack(side=tk.RIGHT, padx=10)

        # ── 画布 ──
        cv = tk.Canvas(win, bg=_DARK, highlightthickness=0)
        cv.pack(fill=tk.BOTH, expand=True)

        board = _Board()
        board.theme = v_theme.get()
        board.level = v_level.get()
        PLIST = persona_list()
        _p0 = CFG.get("persona") or (PLIST[0] if PLIST else "")
        if not (_p0 and os.path.isfile(_p0)):
            _p0 = PLIST[0] if PLIST else ""
        board.persona = _p0
        board.persona_mode = (CFG.get("persona_mode", "orbit")
                              if _p0 else "off")
        q = queue.Queue()
        SEL = {"sectors": [], "all": [], "stocks": {},
               "panel_code": "", "paths": []}
        st["q"] = q

        # ── 右侧信息面板 ──
        panel = tk.Frame(cv, bg=_PANEL, highlightthickness=1,
                         highlightbackground=_LINE)
        panel.place(relx=1.0, x=-10, y=10, anchor="ne", width=330)
        tk.Label(panel, text="🎯 指针板块（每轮停靠即选中）", bg=_PANEL,
                 fg=_SUB, font=("", 10)).pack(anchor="w", padx=12, pady=(10, 2))
        lbl_sec = tk.Label(panel, text="—", bg=_PANEL, fg=_TEXT,
                           font=("PingFang SC", 18, "bold"))
        lbl_sec.pack(anchor="w", padx=12)
        lbl_meta = tk.Label(panel, text="等待转盘停靠…", bg=_PANEL, fg=_SUB,
                            font=("", 10), justify="left", wraplength=300)
        lbl_meta.pack(anchor="w", padx=12, pady=(2, 8))

        tk.Frame(panel, bg=_LINE, height=1).pack(fill=tk.X, padx=10)
        tk.Label(panel, text="🏆 前 5 强势个股（双击看 K 线）", bg=_PANEL,
                 fg=_SUB, font=("", 10)).pack(anchor="w", padx=12, pady=(8, 4))
        rows_box = tk.Frame(panel, bg=_PANEL)
        rows_box.pack(fill=tk.X, padx=8)
        stock_rows = []
        for _ in range(5):
            fr = tk.Frame(rows_box, bg=_PANEL, cursor="hand2")
            fr.pack(fill=tk.X, pady=1)
            n = tk.Label(fr, text="", bg=_PANEL, fg=_TEXT, font=("", 11),
                         anchor="w")
            n.pack(side=tk.LEFT, padx=(4, 0))
            p = tk.Label(fr, text="", bg=_PANEL, fg=_SUB, font=("", 11),
                         anchor="e")
            p.pack(side=tk.RIGHT, padx=(0, 4))
            stock_rows.append((fr, n, p))

        tk.Frame(panel, bg=_LINE, height=1).pack(fill=tk.X, padx=10, pady=8)
        tk.Label(panel, text="🧭 主线板块 TOP5（点击锁定）", bg=_PANEL,
                 fg=_SUB, font=("", 10)).pack(anchor="w", padx=12, pady=(0, 4))
        main_box = tk.Frame(panel, bg=_PANEL)
        main_box.pack(fill=tk.X, padx=8, pady=(0, 10))

        # ── 人物（气候人物库 + 管理）──
        tk.Frame(panel, bg=_LINE, height=1).pack(fill=tk.X, padx=10, pady=(0, 8))
        tk.Label(panel, text="👤 人物（跟着转盘一起转 / 跳舞）", bg=_PANEL,
                 fg=_SUB, font=("", 10)).pack(anchor="w", padx=12, pady=(0, 4))
        prow = tk.Frame(panel, bg=_PANEL)
        prow.pack(fill=tk.X, padx=10)
        v_persona = tk.StringVar(
            value=(os.path.basename(board.persona) if board.persona else "🚫 无"))
        cb_persona = ttk.Combobox(
            prow, textvariable=v_persona, state="readonly", width=16,
            values=["🚫 无"] + [os.path.basename(p) for p in PLIST])
        cb_persona.pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(prow, text="📂", bg="#455A64", fg="white", relief=tk.FLAT,
                  font=("", 10), command=lambda: _import_persona()
                  ).pack(side=tk.LEFT, padx=2)
        tk.Button(prow, text="🗂", bg="#37474F", fg="white", relief=tk.FLAT,
                  font=("", 10), command=lambda: _open_persona_dir()
                  ).pack(side=tk.LEFT, padx=2)
        v_pmode = tk.StringVar(
            value={"orbit": "骑盘旋转", "hub": "中心跳舞"}.get(
                board.persona_mode, "骑盘旋转"))
        cb_pmode = ttk.Combobox(prow, textvariable=v_pmode, state="readonly",
                                width=8, values=["骑盘旋转", "中心跳舞"])
        cb_pmode.pack(side=tk.LEFT, padx=(6, 0))
        lbl_persona = tk.Label(panel, text="", bg=_PANEL, fg=_SUB,
                               font=("", 9), anchor="w")
        lbl_persona.pack(fill=tk.X, padx=12, pady=(2, 10))

        # ── 功能实现 ──
        def _apply_filter():
            allsec = SEL["all"]
            if not allsec:
                SEL["sectors"] = []
                return
            try:
                n = len(allsec) if v_cnt.get() == "全部" else int(v_cnt.get())
            except Exception:
                n = len(allsec)
            # 保留成交额最大的 N 个（红绿都能上榜），再按涨幅排序
            picked = sorted(allsec, key=lambda s: -s["amt"])[:n] if n else allsec
            SEL["sectors"] = sorted(picked, key=lambda s: -s["pct"])
            board.set_data(SEL["sectors"], board.turnover)
            board.up_all = sum(1 for s in allsec if s["pct"] > 0) / len(allsec)
            st["banner"] = ""
            st["sel"] = board.idx_at(st["rot"])
            st["up"] = board.up_all * 100
            _fill_mainline()

        def _fill_mainline():
            for w_ in main_box.winfo_children():
                w_.destroy()
            secs = SEL["sectors"]
            if not secs:
                return
            pmax = max(abs(x["pct"]) for x in secs) or 1.0
            ranked = sorted(
                secs,
                key=lambda s: -(s["pct"] / pmax * 0.6
                                + math.sqrt(max(0.0, s["amt"])
                                            / (board.amax or 1)) * 0.4))
            for i, s in enumerate(ranked[:5]):
                col = "#ef5350" if s["pct"] >= 0 else "#26a69a"
                b = tk.Button(
                    main_box, text=f"{i + 1}. {s['name']}  {s['pct']:+.1f}%  "
                                   f"{_fmt_amt(s['amt'])}",
                    bg=_PANEL, fg=col, relief=tk.FLAT, anchor="w",
                    font=("", 10), activebackground="#16233a",
                    command=lambda nm=s["name"]: _lock_to(nm))
                b.pack(fill=tk.X, pady=1)

        def _lock_to(name):
            idx = next((i for i, s in enumerate(SEL["sectors"])
                        if s["name"] == name), -1)
            if idx >= 0:
                _start_land(idx)

        def _start_land(idx=None):
            n = len(SEL["sectors"])
            if not n:
                return
            if idx is None:
                pool = list(range(n))
                if v_main.get():
                    pool = [i for i in pool
                            if SEL["sectors"][i]["name"] in board.mainline] or pool
                wts = []
                for i in pool:
                    s = SEL["sectors"][i]
                    wts.append(max(0.05,
                                   (s["pct"] / 4.0 + 0.6)
                                   + 0.5 * math.sqrt(max(0.0, s["amt"])
                                                     / (board.amax or 1))))
                idx = random.choices(pool, weights=wts)[0]
            step = 360.0 / n
            mid = (idx + 0.5) * step
            tgt = (90 - mid) % 360
            while tgt < st["rot"] + 560:
                tgt += 360
            st["rot0"], st["rot1"] = st["rot"], tgt
            st["t_land0"] = st["t"]
            st["state"] = "land"
            st["target"] = idx
            st["banner"] = ""

        def _on_landed(idx):
            sec = SEL["sectors"][idx]
            st["sel"] = idx
            st["banner"] = (f"指针板块：{sec['name']}  {sec['pct']:+.2f}%"
                            f"  成交 {_fmt_amt(sec['amt'])}")
            col = _RED if sec["pct"] >= 0 else _GREEN
            lbl_sec.config(text=f"{sec['name']}", fg=col)
            lbl_meta.config(
                text=f"{sec['pct']:+.2f}%　成交 {_fmt_amt(sec['amt'])}\n"
                     f"领涨股 {sec['lead'] or '—'}　"
                     f"{'★ 主线板块' if sec['name'] in board.mainline else '非主线'}")
            board.bounce = True          # 人物中奖蹦一下
            SEL["panel_code"] = sec["code"]
            for _fr, n_, p_ in stock_rows:
                n_.config(text="加载中…", fg=_SUB)
                p_.config(text="")
            threading.Thread(target=_load_stocks, args=(sec,),
                            daemon=True).start()

        def _load_stocks(sec):
            rows = fetch_sector_stocks(sec["code"], 5) if sec["code"] else []
            q.put(("stocks", sec["code"], rows))

        def _fill_stocks(rows):
            for i, (fr, n_, p_) in enumerate(stock_rows):
                if i < len(rows):
                    r = rows[i]
                    n_.config(text=f"{r['name']} {r['code']}", fg=_TEXT)
                    p_.config(text=f"{r['price']:.2f}  {r['pct']:+.2f}%",
                              fg=_RED if r["pct"] >= 0 else _GREEN)
                    for w_ in fr.winfo_children():
                        w_.unbind("<Double-Button-1>")
                    fr.unbind("<Double-Button-1>")
                    code, name = r["code"], r["name"]
                    fr.bind("<Double-Button-1>",
                            lambda e, c=code, nm=name: _open_kline(c, nm))
                    n_.bind("<Double-Button-1>",
                            lambda e, c=code, nm=name: _open_kline(c, nm))
                    p_.bind("<Double-Button-1>",
                            lambda e, c=code, nm=name: _open_kline(c, nm))
                else:
                    n_.config(text="—", fg=_SUB)
                    p_.config(text="")

        def _open_kline(code, name):
            try:
                from ui.ene_watch import show_ene_dialog
                show_ene_dialog(win, app=self, default_code=code,
                                default_name=name)
            except Exception as e:
                lbl_msg.config(text=f"打开 K 线失败：{e}")

        def _reload(manual=False):
            def _bg():
                secs = fetch_sectors()
                turn = fetch_turnover()
                q.put(("data", secs, turn, manual))
            lbl_msg.config(text="正在取数…")
            threading.Thread(target=_bg, daemon=True).start()

        def _rec_toggle():
            if not st["recording"]:
                st["frames"] = []
                st["recording"] = True
                btn_rec.config(text="⏹ 停止录像")
                lbl_msg.config(text="录像中…（约 8 秒后自动保存 GIF）")
            else:
                st["recording"] = False
                btn_rec.config(text="📹 录像")
                _save_gif()

        def _save_gif():
            frames = st["frames"][:]
            st["frames"] = []
            if len(frames) < 6:
                lbl_msg.config(text="录像太短，已取消")
                return

            def _w():
                try:
                    path = os.path.join(
                        _export_dir(),
                        f"大转盘_{time.strftime('%Y%m%d_%H%M%S')}.gif")
                    frames[0].save(path, save_all=True, append_images=frames[1:],
                                   duration=70, loop=0, optimize=True)
                    q.put(("saved", path, len(frames)))
                except Exception as e:
                    q.put(("saved", "", str(e)))
            threading.Thread(target=_w, daemon=True).start()

        def _meme():
            up = st["up"]
            if up >= 75:
                cap = random.choice(["通通红！满仓干！", "今天不买，明天拍腿",
                                     "红盘如虹，冲！"])
            elif up <= 25:
                cap = random.choice(["通通绿…快跑！", "空仓看戏，保住本金",
                                     "一片绿油油"])
            else:
                cap = random.choice(["半红半绿，稳一点", "结构性行情，挑主线",
                                     "红绿参半，看资金"])

            def _w():
                try:
                    board.rot = st["rot"]
                    img = board.render(st["t"], st["sel"], st["banner"],
                                       caption=cap)
                    path = os.path.join(
                        _export_dir(),
                        f"大转盘表情包_{time.strftime('%Y%m%d_%H%M%S')}.png")
                    img.save(path)
                    q.put(("saved", path, 1))
                except Exception as e:
                    q.put(("saved", "", str(e)))
            threading.Thread(target=_w, daemon=True).start()

        def _open_dir():
            try:
                subprocess.Popen(["open", _export_dir()])
            except Exception:
                pass

        btn_rec = _btn("📹 录像", "#B71C1C", _rec_toggle)
        _btn("😀 表情包", "#6A1B9A", _meme)
        _btn("📁 目录", "#37474F", _open_dir)
        _btn("🔄 刷新", "#00695C", lambda: _reload(True))

        # ── 人物选择 / 导入 / 目录 ──
        def _refresh_persona_list():
            rows = ["🚫 无"] + [os.path.basename(p) for p in persona_list()]
            cb_persona.config(values=rows)

        def _import_persona():
            p = import_persona(win)
            if not p:
                return
            _refresh_persona_list()
            v_persona.set(os.path.basename(p))
            _on_persona()
            lbl_msg.config(text=f"✅ 已导入人物：{os.path.basename(p)}")

        def _open_persona_dir():
            try:
                os.makedirs(persona_dir(), exist_ok=True)
                subprocess.Popen(["open", persona_dir()])
            except Exception:
                pass

        def _on_persona(_e=None):
            nm = v_persona.get()
            if nm == "🚫 无":
                board.persona = ""
                board.persona_mode = "off"
                lbl_persona.config(text="未启用人物")
            else:
                p = next((x for x in persona_list()
                          if os.path.basename(x) == nm), "")
                board.persona = p
                board.persona_mode = ("hub" if v_pmode.get() == "中心跳舞"
                                      else "orbit")
                board._pimgs.clear()
                lbl_persona.config(
                    text=f"当前：{nm} · {v_pmode.get()}（随盘旋转 + 弹跳）")
            _persist()

        def _on_pmode(_e=None):
            board.persona_mode = ("hub" if v_pmode.get() == "中心跳舞"
                                  else "orbit") if board.persona else "off"
            lbl_persona.config(
                text=(f"当前：{os.path.basename(board.persona)} · "
                      f"{v_pmode.get()}" if board.persona else "未启用人物"))
            _persist()

        def _persist(*_a):
            _save_cfg({"theme": v_theme.get(), "level": int(v_level.get()),
                       "count": v_cnt.get(), "main": bool(v_main.get()),
                       "persona": board.persona,
                       "persona_mode": board.persona_mode})

        cb_persona.bind("<<ComboboxSelected>>", _on_persona)
        cb_pmode.bind("<<ComboboxSelected>>", _on_pmode)
        lbl_persona.config(
            text=(f"当前：{os.path.basename(board.persona)} · {v_pmode.get()}"
                  if board.persona else "未启用人物（点 📂 导入）"))

        def _pause():
            st["paused"] = not st["paused"]
            btn_pause.config(text="▶ 继续" if st["paused"] else "⏸ 暂停")
        btn_pause = _btn("⏸ 暂停", "#455A64", _pause)

        # ── 交互 ──
        def _hit_click(e):
            n = len(SEL["sectors"])
            if not n:
                return
            dx, dy = e.x - board.cx, board.cy - e.y
            if math.hypot(dx, dy) > board.r * 1.08 or math.hypot(dx, dy) < board.r * 0.24:
                return
            ang = math.degrees(math.atan2(dy, dx)) % 360
            idx = int(((ang - st["rot"]) % 360) // (360.0 / n)) % n
            _start_land(idx)

        cv.bind("<Button-1>", _hit_click)

        def _on_theme(_e=None):
            board.theme = v_theme.get()
            board._bg = None
            _persist()

        def _on_level(_e=None):
            board.level = v_level.get()
            board._bg = None
            _persist()

        cb_theme.bind("<<ComboboxSelected>>", _on_theme)
        v_level.trace_add("write", lambda *a: _on_level())
        v_cnt.trace_add("write", lambda *a: (_apply_filter(), _persist()))
        v_main.trace_add("write", lambda *a: _persist())

        # ── 动画 ──
        def _speed():
            tr = board.turnover or 0.0
            if tr <= 0:
                return 45.0
            return 15.0 + min(1.0, tr / 26000.0) * 235.0

        def _advance(dt):
            board.speed = _speed()
            n = len(SEL["sectors"])
            if not n:
                return
            if st["state"] == "spin":
                st["rot"] += board.speed * dt
                if st["t"] - st["t_spin"] > 8.0:
                    _start_land()
            elif st["state"] == "land":
                dur = 1.8
                p = min(1.0, (st["t"] - st["t_land0"]) / dur)
                e = 1 - (1 - p) ** 3
                st["rot"] = st["rot0"] + (st["rot1"] - st["rot0"]) * e
                board.speed = (st["rot1"] - st["rot0"]) / dur * (1 - p) ** 2
                if p >= 1:
                    st["state"] = "show"
                    st["t_show"] = st["t"]
                    st["rot"] = st["rot1"] % 360
                    _on_landed(st["target"])
            elif st["state"] == "show":
                board.speed = 0.0
                if st["t"] - st["t_show"] > 3.6:
                    st["state"] = "spin"
                    st["t_spin"] = st["t"]
                    st["banner"] = ""
                    st["sel"] = board.idx_at(st["rot"])
                    board.bounce = False

        def _poll():
            try:
                while True:
                    item = q.get_nowait()
                    if item[0] == "data":
                        _secs, turn, manual = item[1], item[2], item[3]
                        if _secs:
                            SEL["all"] = _secs
                            board.turnover = turn
                            _apply_filter()
                            st["up"] = board.up_ratio() * 100
                            lbl_msg.config(
                                text=f"✅ {len(_secs)} 个板块 · 两市成交 "
                                     f"{_fmt_amt(turn)} · {time.strftime('%H:%M:%S')}")
                        else:
                            lbl_msg.config(text="❌ 板块数据获取失败，点刷新重试")
                    elif item[0] == "stocks":
                        if item[1] == SEL["panel_code"]:
                            _fill_stocks(item[2])
                    elif item[0] == "saved":
                        if item[1]:
                            lbl_msg.config(
                                text=f"✅ 已保存 {os.path.basename(item[1])}"
                                     f"（{item[2]} 帧）→ {_export_dir()}")
                        else:
                            lbl_msg.config(text=f"❌ 保存失败：{item[2]}")
            except queue.Empty:
                pass

        def tick():
            if not win.winfo_exists():
                return
            now = time.time()
            dt = min(0.2, now - st["last"])
            st["last"] = now
            st["t"] += dt
            w, h = cv.winfo_width(), cv.winfo_height()
            if w > 200 and h > 200:
                board.layout(w, h, 350)
                if not st["paused"]:
                    _advance(dt)
                cur_idx = board.idx_at(st["rot"])
                st["last_idx"] = cur_idx
                if st["sel"] is None or st["sel"] < 0:
                    st["sel"] = cur_idx
                board.rot = st["rot"]      # 渲染器按这个角度整盘旋转
                img = board.render(st["t"], st["sel"], st["banner"],
                                   rec=st["recording"])
                from PIL import ImageTk
                ph = ImageTk.PhotoImage(img)
                if cv.find_withtag("frame"):
                    cv.itemconfigure("frame", image=ph)
                else:
                    cv.create_image(0, 0, anchor="nw", image=ph, tags="frame")
                cv._ph = ph
                if st["recording"]:
                    st["tick_i"] += 1
                    if st["tick_i"] % 2 == 0:
                        st["frames"].append(
                            img.resize((620, int(620 * h / w))))
                    if len(st["frames"]) >= 120:
                        st["recording"] = False
                        btn_rec.config(text="📹 录像")
                        _save_gif()
            _poll()
            win.after(33, tick)

        def _on_close():
            st["recording"] = False
            try:
                win.destroy()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", _on_close)
        win.bind("<Escape>", lambda _e: _on_close())

        _reload()
        win.after(200, tick)
        return win
