"""🎵 驾驶舱背景音乐

- 内置 4 首程序化合成的循环曲（无需素材）：休息慢摇 / 高速爵士 / 高速摇滚 / 巡航轻音乐
- 支持导入本地音频（mp3 / m4a / wav / flac…，交给 macOS 自带 afplay 循环播放）
- 曲库 + 场景分配落盘到 ~/.stockyidong_drive_music.json，可增删改
- 默认关闭：每次启动都不自动播放，由页面「🎵 音乐」按钮打开 / 关闭
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog

import numpy as np

SR = 44100
CFG = os.path.join(os.path.expanduser("~"), ".stockyidong_drive_music.json")
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "stockyidong_drive")

_BG = "#0d1117"
_PANEL = "#161b22"
_CARD = "#1c2430"
_FG = "#e6edf3"
_DIM = "#8b949e"
_GOLD = "#ffd54f"
_RED = "#ef5350"
_GREEN = "#26a69a"
_ORANGE = "#ffa726"
_CYAN = "#4dd0e1"
_BLUE_D = "#17293d"
_BLUE_H = "#22405e"

SCENES = ("休息", "高速", "巡航")

# 内置曲目：id / 显示名 / 合成器 key
BUILTIN = [
    {"id": "rest", "name": "☕ 服务区慢摇（休息）", "key": "rest"},
    {"id": "jazz", "name": "🎷 高速爵士 Swing", "key": "jazz"},
    {"id": "rock", "name": "🎸 高速摇滚 Drive", "key": "rock"},
    {"id": "cruise", "name": "🛣 巡航轻音乐", "key": "cruise"},
]
DEFAULT_ASSIGN = {"休息": "rest", "高速": "auto", "巡航": "cruise"}
AUTO_HW = "auto"                 # 高速：爵士 / 摇滚 轮换

_NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


# ══════════════════════════ 合成器 ══════════════════════════
def _hz(note):
    """音名 → 频率：C4 / Bb3 / F#2"""
    s = str(note).strip()
    letter, i, acc = s[0].upper(), 1, 0
    if i < len(s) and s[i] in "#b":
        acc = 1 if s[i] == "#" else -1
        i += 1
    octv = int(s[i:])
    midi = 12 * (octv + 1) + _NOTE.get(letter, 0) + acc
    return 440.0 * (2 ** ((midi - 69) / 12))


def _tone(f, dur, amp=0.25, timbre="soft", atk=0.01, dec=2.4):
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    env = (1 - np.exp(-t / max(1e-4, atk))) * np.exp(-t * dec)
    if timbre == "saw":
        w = np.tanh((2 * ((f * t) % 1.0) - 1) * 2.2) * 0.7
    elif timbre == "bass":
        w = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)
    elif timbre == "ep":
        w = np.sin(2 * np.pi * f * t
                   + 1.3 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 5))
    elif timbre == "pad":
        w = (np.sin(2 * np.pi * f * t)
             + 0.5 * np.sin(2 * np.pi * f * 1.004 * t)
             + 0.4 * np.sin(2 * np.pi * f * 0.996 * t)
             + 0.2 * np.sin(4 * np.pi * f * t))
    else:
        w = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)
             + 0.12 * np.sin(6 * np.pi * f * t))
    return (w * env * amp).astype(np.float32)


def _kick(amp=0.9):
    n = int(0.30 * SR)
    t = np.arange(n) / SR
    f = 48 + 95 * np.exp(-t * 26)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return (np.sin(ph) * np.exp(-t * 8.5) * amp).astype(np.float32)


def _snare(amp=0.45):
    n = int(0.20 * SR)
    t = np.arange(n) / SR
    nz = np.convolve(np.random.randn(n), np.ones(3) / 3, mode="same")
    body = 0.4 * np.sin(2 * np.pi * 185 * t)
    return ((nz * 0.85 + body) * np.exp(-t * 24) * amp).astype(np.float32)


def _hat(amp=0.16, long=False):
    n = int((0.10 if long else 0.045) * SR)
    t = np.arange(n) / SR
    nz = np.diff(np.random.randn(n), prepend=0.0)
    return (nz * np.exp(-t * (26 if long else 70)) * amp).astype(np.float32)


def _place(buf, data, at, amp=1.0):
    i = max(0, int(at * SR))
    if i >= len(buf) or not len(data):
        return
    j = min(len(buf), i + len(data))
    buf[i:j] += data[:j - i] * amp


def _finish(x, peak=0.85):
    m = float(np.max(np.abs(x))) or 1.0
    x = (x * (peak / m)).astype(np.float32)
    n = int(0.02 * SR)
    if len(x) > 2 * n:                     # 首尾淡入淡出，循环衔接不爆音
        ramp = np.linspace(0, 1, n).astype(np.float32)
        x[:n] *= ramp
        x[-n:] *= ramp[::-1]
    return np.clip(x, -1, 1)


def _build_rest(bars=8):
    """服务区慢摇：电钢琴琶音 + 漫步低音 + 刷子（62 BPM）"""
    beat = 60 / 62.0
    bar = 4 * beat
    prog = [("C3", ["E4", "G4", "B4", "D5"]),
            ("A2", ["C4", "E4", "G4", "B4"]),
            ("F2", ["A3", "C4", "E4", "G4"]),
            ("G2", ["B3", "D4", "F4", "A4"])]
    out = np.zeros(int(bars * bar * SR) + SR, dtype=np.float32)
    for b in range(bars):
        root, chord = prog[b % 4]
        t0 = b * bar
        _place(out, _tone(_hz(root), bar * 0.95, 0.30, "bass", 0.02, 0.7), t0)
        for k, note in enumerate(chord * 2):
            at = t0 + k * beat * 0.5 + (0.06 if k % 2 else 0)
            _place(out, _tone(_hz(note), beat * 1.2, 0.16, "ep", 0.004, 2.6), at)
        for k in range(4):
            _place(out, _hat(0.08, long=True), t0 + k * beat)
    return _finish(out)


def _build_jazz(bars=12):
    """高速爵士：swing 八分 + walking bass + 反拍切分和弦（140 BPM）"""
    beat = 60 / 140.0
    bar = 4 * beat
    sw = 0.66
    prog = [("C3", ["E4", "G4", "Bb4", "D5"]),
            ("F2", ["A3", "C4", "Eb4", "G4"]),
            ("Bb2", ["D4", "F4", "Ab4", "C5"]),
            ("G2", ["B3", "D4", "F4", "Ab4"])]
    out = np.zeros(int(bars * bar * SR) + SR, dtype=np.float32)
    for b in range(bars):
        root, chord = prog[b % 4]
        t0 = b * bar
        rf = _hz(root)
        for k, f in enumerate((rf, rf * 1.5, rf * 2, rf * 1.12)):
            _place(out, _tone(f, beat * 0.9, 0.30, "bass", 0.01, 1.6),
                   t0 + k * beat)
        for at in (beat, 2 * beat + beat * sw, 3 * beat):
            for note in chord[:3]:
                _place(out, _tone(_hz(note), beat * 0.5, 0.11, "ep", 0.004, 3.2),
                       t0 + at)
        for k in range(8):
            at = t0 + (k // 2) * beat + (0 if k % 2 == 0 else beat * sw)
            _place(out, _hat(0.10, long=(k % 2 == 0)), at)
        _place(out, _tone(_hz(chord[3]), beat * 0.8, 0.12, "soft", 0.01, 2.2),
               t0 + 2.5 * beat)
    return _finish(out)


def _build_rock(bars=16):
    """高速摇滚：失真强力和弦 + 四拍鼓（126 BPM）"""
    beat = 60 / 126.0
    bar = 4 * beat
    roots = ["E2", "E2", "C2", "D2"]
    out = np.zeros(int(bars * bar * SR) + SR, dtype=np.float32)
    for b in range(bars):
        t0 = b * bar
        rf = _hz(roots[b % 4])
        for k in range(8):
            at = t0 + k * beat * 0.5
            amp = 0.22 if k % 2 == 0 else 0.15
            _place(out, _tone(rf, beat * 0.48, amp, "saw", 0.003, 3.0), at)
            _place(out, _tone(rf * 1.5, beat * 0.48, amp * 0.8, "saw", 0.003, 3.0),
                   at)
        for k in range(4):
            _place(out, _hat(0.14, long=(k % 2 == 1)), t0 + k * beat)
            _place(out, _hat(0.08), t0 + k * beat + beat * 0.5)
        _place(out, _kick(0.95), t0)
        _place(out, _kick(0.80), t0 + 2 * beat)
        _place(out, _kick(0.70), t0 + 2.5 * beat)
        _place(out, _snare(0.55), t0 + beat)
        _place(out, _snare(0.60), t0 + 3 * beat)
        if b % 2 == 0:
            riff = [("E4", .5), ("G4", .5), ("A4", .5), ("B4", .5),
                    ("A4", .5), ("G4", .5), ("E4", 1.0)]
            for k, (note, d) in enumerate(riff):
                _place(out, _tone(_hz(note), beat * d * 0.9, 0.13, "saw",
                                  0.004, 3.5), t0 + k * beat * 0.5)
    return _finish(out)


def _build_cruise(bars=8):
    """巡航轻音乐：铺底和弦 + 五声音阶旋律（92 BPM）"""
    beat = 60 / 92.0
    bar = 4 * beat
    prog = [("C3", ["C4", "E4", "G4"]), ("G2", ["B3", "D4", "G4"]),
            ("A2", ["A3", "C4", "E4"]), ("F2", ["A3", "C4", "F4"])]
    out = np.zeros(int(bars * bar * SR) + SR, dtype=np.float32)
    mel = [("G4", 1), ("A4", .5), ("C5", .5), ("D5", 1), ("C5", .5),
           ("A4", .5), ("G4", 2)]
    for b in range(bars):
        root, chord = prog[b % 4]
        t0 = b * bar
        _place(out, _tone(_hz(root), bar * 0.95, 0.26, "bass", 0.02, 0.9), t0)
        for note in chord:
            _place(out, _tone(_hz(note), bar * 0.9, 0.10, "pad", 0.12, 0.8), t0)
        for k in range(8):
            _place(out, _hat(0.07, long=(k % 2 == 0)), t0 + k * beat * 0.5)
        pos = 0.0
        for note, d in mel:
            _place(out, _tone(_hz(note), beat * d * 0.9, 0.13, "soft", 0.02, 2.0),
                   t0 + pos * beat)
            pos += d
    return _finish(out)


_BUILDERS = {"rest": _build_rest, "jazz": _build_jazz,
             "rock": _build_rock, "cruise": _build_cruise}


def _write_wav(path, data):
    import wave
    pcm = (np.clip(data, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def builtin_path(key):
    """内置曲目 → 缓存 wav（首次调用时合成）"""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, f"drive_{key}.wav")
    if not os.path.exists(p) or os.path.getsize(p) < 40960:
        data = _BUILDERS.get(key, _build_cruise)()
        _write_wav(p, data)
    return p


# ══════════════════════════ 播放器 ══════════════════════════
class _Player:
    """afplay 循环播放器（可随时停止）"""

    def __init__(self, path, vol=0.35):
        self.path = path
        self.vol = max(0.0, min(1.0, float(vol)))
        self.stop = threading.Event()
        self.proc = None
        self._th = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._th.start()
        return self

    def _run(self):
        while not self.stop.is_set():
            try:
                self.proc = subprocess.Popen(
                    ["afplay", "-v", f"{self.vol:.2f}", self.path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                return
            while self.proc.poll() is None:
                if self.stop.wait(0.2):
                    try:
                        self.proc.terminate()
                    except Exception:
                        pass
                    return

    def close(self):
        self.stop.set()
        try:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.terminate()
        except Exception:
            pass


class DriveMusic:
    """曲库 + 场景分配 + 播放控制（默认关闭）"""

    def __init__(self):
        self.cfg = self._load()
        self.on = False                 # 每次启动都从「关」开始
        self._main = None
        self._pv = None
        self._pv_req = None
        self._scene = None
        self._cur = None
        self._lock = threading.Lock()
        try:
            import atexit
            atexit.register(self.close)     # 退出程序时别留下 afplay 进程
        except Exception:
            pass

    # ── 配置读写 ──
    def _load(self):
        try:
            with open(CFG, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                d.setdefault("tracks", [])
                d.setdefault("assign", dict(DEFAULT_ASSIGN))
                d.setdefault("volume", 0.35)
                return d
        except Exception:
            pass
        return {"tracks": [], "assign": dict(DEFAULT_ASSIGN), "volume": 0.35}

    def save(self):
        try:
            with open(CFG, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:                       # noqa: BLE001
            print(f"[驾驶音乐] 保存失败: {e}", flush=True)

    # ── 曲库 ──
    def tracks(self):
        out = [{"id": t["id"], "name": t["name"], "builtin": True,
                "key": t["key"]} for t in BUILTIN]
        for t in self.cfg.get("tracks", []):
            d = dict(t)
            d["builtin"] = False
            out.append(d)
        return out

    def track(self, tid):
        for t in self.tracks():
            if t["id"] == tid:
                return t
        return None

    def name_of(self, tid):
        if tid == AUTO_HW:
            return "🔀 爵士 / 摇滚 轮换"
        t = self.track(tid)
        return t["name"] if t else "（未指定）"

    def path_of(self, tid):
        t = self.track(tid)
        if not t:
            return ""
        if t.get("builtin"):
            try:
                return builtin_path(t["key"])
            except Exception as e:                   # noqa: BLE001
                print(f"[驾驶音乐] 合成失败 {t['key']}: {e}", flush=True)
                return ""
        p = t.get("path") or ""
        return p if os.path.exists(p) else ""

    def add_file(self, path):
        path = os.path.abspath(path)
        if not os.path.exists(path):
            return ""
        for t in self.cfg.get("tracks", []):
            if os.path.abspath(t.get("path") or "") == path:
                return t.get("id", "")
        tid = f"f{int(os.path.getmtime(path) * 1000)}_{len(self.cfg['tracks'])}"
        name = os.path.splitext(os.path.basename(path))[0]
        self.cfg["tracks"].append({"id": tid, "name": name, "path": path})
        self.save()
        return tid

    def rename(self, tid, name):
        for t in self.cfg.get("tracks", []):
            if t.get("id") == tid:
                t["name"] = str(name).strip() or t.get("name", "")
                self.save()
                return True
        return False

    def remove(self, tid):
        self.cfg["tracks"] = [t for t in self.cfg.get("tracks", [])
                              if t.get("id") != tid]
        for k, v in list(self.cfg["assign"].items()):
            if v == tid:
                self.cfg["assign"][k] = DEFAULT_ASSIGN.get(k, "")
        if self._cur == tid:
            self.stop()
        self.save()
        return True

    def assign_of(self, scene):
        return self.cfg.get("assign", {}).get(scene) or DEFAULT_ASSIGN.get(scene, "")

    def set_assign(self, scene, tid):
        self.cfg.setdefault("assign", {})[scene] = tid
        self.save()

    # ── 播放 ──
    def _resolve_async(self, tid, slot):
        """首个内置曲目要现场合成，放到后台做，避免卡界面。"""
        def _work():
            path = self.path_of(tid)
            if not path:
                return
            with self._lock:
                if slot == "_main" and (not self.on or self._cur != tid):
                    return
                if slot == "_pv" and self._pv_req != tid:
                    return
                old = getattr(self, slot)
                if old is not None:
                    old.close()
                setattr(self, slot,
                        _Player(path, self.cfg.get("volume", 0.35)).start())
        threading.Thread(target=_work, daemon=True).start()

    def play(self, tid):
        with self._lock:
            self._cur = tid
        self._resolve_async(tid, "_main")
        return True

    def preview(self, tid):
        with self._lock:
            self._pv_req = tid
        self._resolve_async(tid, "_pv")
        return True

    def stop_preview(self):
        with self._lock:
            self._pv_req = None
            if self._pv is not None:
                self._pv.close()
                self._pv = None

    def stop(self):
        with self._lock:
            if self._main is not None:
                self._main.close()
                self._main = None
            self._cur = None
            self._scene = None

    def close(self):
        self.stop()
        self.stop_preview()

    def toggle(self):
        self.on = not self.on
        if not self.on:
            self.stop()
        return self.on

    def current_name(self):
        return self.name_of(self._cur) if self._cur else "—"

    def sync(self, scene, force=False):
        """按场景切换曲目；未开启时什么都不做。"""
        if not self.on:
            return None
        if scene == self._scene and not force:
            return self._cur
        self._scene = scene
        tid = self.assign_of(scene)
        if tid == AUTO_HW:
            tid = "jazz" if np.random.rand() < 0.5 else "rock"
        if tid == self._cur and not force:
            return tid
        if tid:
            self.play(tid)
        return tid


# ══════════════════════════ 曲库管理窗 ══════════════════════════
class _Cycler(tk.Frame):
    """点一下切换一个值的「下拉」（自绘，macOS 上颜色可控）"""

    def __init__(self, master, pairs, width=24, on_change=None):
        super().__init__(master, bg=_BLUE_D, highlightthickness=1,
                         highlightbackground="#2b4a66")
        self.pairs = list(pairs)             # [(id, 显示名), ...]
        self.idx = 0
        self._on = on_change
        self.var = tk.StringVar(value=self.pairs[0][1] if self.pairs else "—")
        lb = tk.Label(self, textvariable=self.var, bg=_BLUE_D, fg=_FG, width=width,
                      anchor="w", padx=8, pady=2, font=("", 10), cursor="hand2")
        lb.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ar = tk.Label(self, text="⇄", bg=_BLUE_D, fg=_CYAN, font=("", 10, "bold"),
                      padx=7, cursor="hand2")
        ar.pack(side=tk.RIGHT)
        self._labs = (lb, ar)
        for w in (lb, ar):
            w.bind("<Button-1>", lambda e: self._step(1))
            w.bind("<Button-3>", lambda e: self._step(-1))
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, on):
        bg = _BLUE_H if on else _BLUE_D
        self.configure(bg=bg)
        for w in self._labs:
            w.configure(bg=bg)

    def _step(self, d):
        if not self.pairs:
            return
        self.idx = (self.idx + d) % len(self.pairs)
        self.var.set(self.pairs[self.idx][1])
        if callable(self._on):
            self._on(self.pairs[self.idx][0])

    def get(self):
        return self.pairs[self.idx][0] if self.pairs else ""

    def set_id(self, tid):
        for i, (k, _n) in enumerate(self.pairs):
            if k == tid:
                self.idx = i
                self.var.set(self.pairs[i][1])
                return
        if self.pairs:
            self.idx = 0
            self.var.set(self.pairs[0][1])


def show_manager(root, box, on_close=None):
    """🎼 曲库管理：导入 / 试听 / 重命名 / 删除 / 场景分配"""
    win = tk.Toplevel(root)
    win.title("🎼 驾驶舱音乐 · 曲库管理")
    win.configure(bg=_BG)
    win.geometry("780x600")

    tk.Label(win, text="🎼 曲库：休息 / 高速 / 巡航 三类场景各选一首，点「⇄」切换",
             bg=_BG, fg=_GOLD, font=("", 13, "bold")).pack(anchor="w",
                                                          padx=14, pady=(12, 2))
    tk.Label(win, text=("内置曲目为程序合成（可试听，不可删除）；"
                        "导入的歌曲会记住路径，文件移动后需重新导入"),
             bg=_BG, fg=_DIM, font=("", 10)).pack(anchor="w", padx=14)

    body = tk.Frame(win, bg=_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=14, pady=8)

    left = tk.Frame(body, bg=_BG)
    left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    lst = tk.Listbox(left, bg=_PANEL, fg=_FG, selectbackground=_BLUE_H,
                     selectforeground=_FG, bd=0, highlightthickness=0,
                     font=("", 11), activestyle="none")
    lst.pack(fill=tk.BOTH, expand=True)
    sb = tk.Scrollbar(left, command=lst.yview)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    lst.configure(yscrollcommand=sb.set)

    right = tk.Frame(body, bg=_BG)
    right.pack(side=tk.LEFT, fill=tk.Y, padx=(10, 0))

    status = tk.Label(win, text="", bg=_BG, fg=_CYAN, font=("", 10))
    status.pack(anchor="w", padx=14)

    rows = {}

    def _refresh(sel=None):
        lst.delete(0, "end")
        for t in box.tracks():
            tag = "内置" if t.get("builtin") else "导入"
            miss = "" if (t.get("builtin") or os.path.exists(t.get("path") or "")) \
                else "  ⚠文件丢失"
            lst.insert("end", f"[{tag}] {t['name']}{miss}")
        if sel:
            for i, t in enumerate(box.tracks()):
                if t["id"] == sel:
                    lst.selection_clear(0, "end")
                    lst.selection_set(i)
                    lst.see(i)

    def _picked():
        s = lst.curselection()
        if not s:
            return None
        all_t = box.tracks()
        return all_t[s[0]] if s[0] < len(all_t) else None

    def _do_preview():
        t = _picked()
        if not t:
            status.config(text="先选一首", fg=_RED)
            return
        ok = box.preview(t["id"])
        status.config(text=(f"▶ 试听：{t['name']}" if ok
                            else f"⚠ 无法播放：{t['name']}"),
                      fg=(_GREEN if ok else _RED))

    def _do_stop():
        box.stop_preview()
        status.config(text="⏸ 已停止试听", fg=_DIM)

    def _do_import():
        ps = filedialog.askopenfilenames(
            parent=win, title="导入音乐",
            filetypes=[("音频", "*.mp3 *.m4a *.aac *.wav *.flac *.aiff *.ogg"),
                       ("全部文件", "*.*")])
        if not ps:
            return
        n = 0
        for p in ps:
            if box.add_file(p):
                n += 1
        _refresh()
        status.config(text=f"📂 已导入 {n} 首", fg=_GREEN)

    def _do_rename():
        t = _picked()
        if not t:
            return
        if t.get("builtin"):
            status.config(text="内置曲目不支持改名", fg=_RED)
            return
        dlg = tk.Toplevel(win)
        dlg.title("重命名")
        dlg.configure(bg=_BG)
        dlg.geometry("380x120")
        var = tk.StringVar(value=t["name"])
        ent = tk.Entry(dlg, textvariable=var, bg=_PANEL, fg=_FG, bd=0,
                       insertbackground=_FG, font=("", 12))
        ent.pack(fill=tk.X, padx=14, pady=14)
        ent.focus_set()

        def _ok():
            box.rename(t["id"], var.get())
            dlg.destroy()
            _refresh(t["id"])
            status.config(text="✏ 已改名", fg=_GREEN)

        tk.Button(dlg, text="确定", command=_ok, bg=_CARD, fg=_FG,
                  relief="flat", padx=14).pack(pady=(0, 10))
        dlg.bind("<Return>", lambda e: _ok())

    def _do_delete():
        t = _picked()
        if not t:
            return
        if t.get("builtin"):
            status.config(text="内置曲目不可删除", fg=_RED)
            return
        box.remove(t["id"])
        _refresh()
        status.config(text=f"🗑 已删除：{t['name']}", fg=_ORANGE)

    for txt, fn, col in (("▶ 试听", _do_preview, _GREEN),
                         ("⏸ 停止", _do_stop, _DIM),
                         ("📂 导入…", _do_import, _CYAN),
                         ("✏ 重命名", _do_rename, _GOLD),
                         ("🗑 删除", _do_delete, _RED)):
        b = tk.Button(right, text=txt, command=fn, bg=_CARD, fg=col,
                      relief="flat", font=("", 11), width=10, pady=4,
                      activebackground=_BLUE_H, activeforeground=_FG,
                      cursor="hand2")
        b.pack(pady=3)
        b.configure(fg=col)

    # ── 场景分配 ──
    tk.Frame(win, bg="#30363d", height=1).pack(fill=tk.X, padx=14, pady=6)
    ass = tk.Frame(win, bg=_BG)
    ass.pack(fill=tk.X, padx=14)
    tk.Label(ass, text="场景分配", bg=_BG, fg=_GOLD,
             font=("", 11, "bold")).grid(row=0, column=0, sticky="w", pady=4)

    def _pairs(scene):
        pairs = []
        if scene == "高速":
            pairs.append((AUTO_HW, "🔀 爵士 / 摇滚 轮换"))
        pairs += [(t["id"], t["name"]) for t in box.tracks()]
        return pairs

    for i, sc in enumerate(SCENES):
        tk.Label(ass, text=sc, bg=_BG, fg=_FG, font=("", 11), width=5,
                 anchor="w").grid(row=i + 1, column=0, sticky="w", pady=3)
        cy = _Cycler(ass, _pairs(sc), width=30,
                     on_change=lambda tid, s=sc: box.set_assign(s, tid))
        cy.set_id(box.assign_of(sc))
        cy.grid(row=i + 1, column=1, sticky="w", padx=8, pady=3)
        rows[sc] = cy

    def _close():
        box.stop_preview()
        if callable(on_close):
            on_close()
        win.destroy()

    bar = tk.Frame(win, bg=_BG)
    bar.pack(fill=tk.X, padx=14, pady=10)
    tk.Button(bar, text="💾 保存并关闭", command=_close, bg=_CARD, fg=_GREEN,
              relief="flat", font=("", 11), padx=14, pady=4).pack(side=tk.RIGHT)
    tk.Button(bar, text="▶ 试听当前休息曲", command=lambda: (
        box.preview(box.assign_of("休息")),
        status.config(text="▶ 试听休息曲", fg=_GREEN)), bg=_CARD, fg=_CYAN,
        relief="flat", font=("", 10), padx=10).pack(side=tk.LEFT)

    _refresh()
    win.bind("<Escape>", lambda e: _close())
    win.protocol("WM_DELETE_WINDOW", _close)
    return win
