"""🎆 烟花音效

程序化合成「升空 whoosh / 爆裂 boom / 噼啪 crackle」，无需外部音频素材。
macOS 使用系统自带 afplay 异步播放；其他平台自动静默降级。
录制视频时可导出音轨并与 MP4 合成。
"""

from __future__ import annotations

import math
import os
import random
import subprocess
import tempfile
import threading
import time
import wave

import numpy as np

SR = 44100


def _norm(x, peak=0.88):
    m = float(np.max(np.abs(x))) or 1.0
    return (x / m * peak).astype(np.float32)


def _whoosh():
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    noise = np.random.randn(n)
    # 简易低通，去掉刺耳高频
    k = np.ones(12) / 12
    noise = np.convolve(noise, k, mode="same")
    env = (1 - np.exp(-t * 60)) * np.exp(-t * 5.5)
    sweep = np.sin(2 * math.pi * (260 + 900 * t) * t) * 0.25
    return _norm((noise * 0.9 + sweep) * env, 0.55)


def _boom(base=70.0, length=1.3, crackle=0.35):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = base * np.exp(-t * 0.7) + 34
    phase = 2 * math.pi * np.cumsum(f) / SR
    low = np.sin(phase) * np.exp(-t * 2.2)
    noise = np.random.randn(n)
    k = np.ones(26) / 26
    noise = np.convolve(noise, k, mode="same")
    env_n = (1 - np.exp(-t * 90)) * np.exp(-t * 2.8)
    # 噼啪：随机脉冲
    imp = (np.random.rand(n) > 0.9985).astype(np.float32)
    imp = np.convolve(imp, np.exp(-np.arange(400) / 60), mode="same")
    return _norm(low * 1.0 + noise * 0.55 * env_n
                 + imp * crackle, 0.9)


def _write_wav(path, data):
    pcm = np.clip(data, -1, 1)
    pcm = (pcm * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


_NOTE_BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _freq(note):
    if not note or note == "R":
        return 0.0
    s = note.strip()
    letter, i, acc = s[0].upper(), 1, 0
    if i < len(s) and s[i] in "#b":
        acc = 1 if s[i] == "#" else -1
        i += 1
    try:
        octv = int(s[i:])
    except Exception:
        return 0.0
    midi = 12 * (octv + 1) + _NOTE_BASE.get(letter, 0) + acc
    return 440.0 * (2 ** ((midi - 69) / 12))


def _tone(freq, dur, amp=0.3):
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    env = (1 - np.exp(-t * 300)) * np.exp(-t * 3.0)
    w = (np.sin(2 * math.pi * freq * t)
         + 0.35 * np.sin(4 * math.pi * freq * t)
         + 0.15 * np.sin(6 * math.pi * freq * t))
    return (w * env * amp).astype(np.float32)


def _melody(bpm, seq):
    beat = 60.0 / bpm
    total = sum(d for _, d in seq) * beat
    n = int(total * SR) + SR // 2
    out = np.zeros(n, dtype=np.float32)
    pos = 0
    for note, beats in seq:
        k = int(beats * beat * SR)
        if note != "R" and k > 0:
            f = _freq(note)
            if f > 0:
                data = _tone(f, beats * beat * 1.25, 0.3)
                m = min(k, len(data))
                out[pos:pos + m] += data[:m]
        pos += k
    # 轻回声，增加氛围
    d = int(0.18 * SR)
    if d < n:
        echo = np.zeros(n, dtype=np.float32)
        echo[d:] = out[:-d] * 0.22
        out += echo
    peak = float(np.max(np.abs(out))) or 1.0
    if peak > 0.92:
        out *= 0.92 / peak
    return out


# 10 个场景对应的旋律（公开版权/原创），顺序与 PRESETS 一致
MELODIES = [
    # 1 春节：原创五声音阶喜庆旋律
    (116, [("E5", 1), ("D5", .5), ("E5", .5), ("G5", 1), ("A5", 1),
           ("G5", 1), ("E5", 1), ("D5", 1), ("C5", 1), ("D5", .5),
           ("E5", .5), ("G5", 1), ("E5", 2), ("R", .5), ("A5", 1),
           ("G5", .5), ("E5", .5), ("D5", 1), ("E5", 1), ("G5", 2)]),
    # 2 婚庆：瓦格纳《婚礼进行曲》主题（公有领域）
    (82, [("F4", 1), ("F4", 1), ("F4", 1.5), ("C4", .5), ("F4", 1),
          ("F4", 1), ("F4", 1.5), ("C4", .5), ("F4", 1), ("A4", 1),
          ("C5", 1.5), ("Bb4", .5), ("A4", 1), ("G4", 1), ("F4", 2)]),
    # 3 元旦：Auld Lang Syne（公有领域）
    (92, [("C4", 1), ("F4", 1.5), ("F4", .5), ("F4", 1), ("A4", 1),
          ("G4", 1.5), ("F4", .5), ("G4", 1), ("A4", 1),
          ("F4", 1.5), ("F4", .5), ("A4", 1), ("C5", 1), ("D5", 2)]),
    # 4 烟火大会：原创快节奏
    (132, [("G4", .5), ("G4", .5), ("A4", .5), ("G4", .5), ("C5", 1),
           ("B4", .5), ("A4", .5), ("G4", 1), ("E4", .5), ("G4", .5),
           ("A4", .5), ("C5", .5), ("D5", 1), ("C5", 2), ("R", .5),
           ("E5", .5), ("D5", .5), ("C5", .5), ("A4", 1), ("G4", 2)]),
    # 5 生日：Happy Birthday（旋律公有领域）
    (100, [("G4", .75), ("G4", .25), ("A4", 1), ("G4", 1), ("C5", 1),
           ("B4", 2), ("G4", .75), ("G4", .25), ("A4", 1), ("G4", 1),
           ("D5", 1), ("C5", 2), ("G4", .75), ("G4", .25), ("G5", 1),
           ("E5", 1), ("C5", 1), ("B4", 1), ("A4", 2),
           ("F5", .75), ("F5", .25), ("E5", 1), ("C5", 1), ("D5", 1),
           ("C5", 2)]),
    # 6 中秋：原创五声音阶慢板
    (72, [("A4", 1), ("C5", 1), ("D5", 1.5), ("C5", .5), ("A4", 1),
          ("G4", 1), ("A4", 2), ("C5", 1), ("D5", 1), ("E5", 1.5),
          ("D5", .5), ("C5", 1), ("A4", 2)]),
    # 7 国庆：原创进行曲
    (112, [("C5", 1), ("C5", 1), ("C5", .5), ("G4", .5), ("A4", 1),
           ("C5", 1), ("G4", 2), ("F4", 1), ("G4", 1), ("A4", 1),
           ("G4", 1), ("C5", 2), ("D5", 1), ("C5", 1), ("G4", 2)]),
    # 8 圣诞：Jingle Bells（公有领域）
    (122, [("E4", 1), ("E4", 1), ("E4", 2), ("E4", 1), ("E4", 1),
           ("E4", 2), ("E4", 1), ("G4", 1), ("C4", 1.5), ("D4", .5),
           ("E4", 4), ("F4", 1), ("F4", 1), ("F4", 1.5), ("F4", .5),
           ("F4", 1), ("E4", 1), ("E4", 1), ("E4", .5), ("E4", .5),
           ("E4", 1), ("D4", 1), ("D4", 1), ("E4", 1), ("D4", 2),
           ("G4", 2)]),
    # 9 星空：原创琶音氛围
    (70, [("C5", 1), ("E5", 1), ("G5", 1), ("B5", 1), ("G5", 1),
          ("E5", 1), ("C5", 2), ("A4", 1), ("C5", 1), ("E5", 1),
          ("G5", 1), ("E5", 1), ("C5", 2)]),
    # 10 跨年：Auld Lang Syne 高八度慢板
    (78, [("C5", 1), ("F5", 1.5), ("F5", .5), ("F5", 1), ("A5", 1),
          ("G5", 1.5), ("F5", .5), ("G5", 1), ("A5", 1),
          ("F5", 1.5), ("F5", .5), ("A5", 1), ("C6", 1), ("D6", 2)]),
]


class FireworkAudio:
    def __init__(self):
        self.enabled = True
        self._dir = os.path.join(os.path.expanduser("~"), ".cache",
                                 "deepsea_sfx")
        try:
            os.makedirs(self._dir, exist_ok=True)
        except Exception:
            self._dir = tempfile.gettempdir()
        self._lock = threading.Lock()
        self._procs = []
        self._recording = False
        self._rec_t0 = 0.0
        self._events = []
        self._samples = {}
        self._paths = {}
        self.music_enabled = True
        self._music_idx = 0
        self._music_file = None
        self._music_stop = None
        self._build()

    # ── 合成 ──
    def _build(self):
        try:
            specs = {
                "whoosh": (_whoosh(), 0.55),
                "boom_a": (_boom(72, 1.3), 1.0),
                "boom_b": (_boom(56, 1.5), 1.0),
                "boom_c": (_boom(92, 1.1, 0.5), 1.0),
            }
            for name, (data, _v) in specs.items():
                p = os.path.join(self._dir, f"{name}.wav")
                if not os.path.exists(p):
                    _write_wav(p, data)
                self._samples[name] = data
                self._paths[name] = p
        except Exception as e:
            print(f"[音效] 初始化失败: {e}", flush=True)

    # ── 播放 ──
    def _play(self, name, volume):
        if not self.enabled:
            return
        path = self._paths.get(name)
        if not path:
            return
        try:
            self._procs = [p for p in self._procs if p.poll() is None]
            if len(self._procs) >= 5:
                return
            self._procs.append(subprocess.Popen(
                ["afplay", "-v", f"{max(0.0, min(1.0, volume)):.2f}", path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except Exception:
            pass

    def launch(self):
        if not self.enabled:
            return
        self._play("whoosh", 0.5)
        self._log("whoosh", 0.5)

    def boom(self, power=1.0, node=False):
        if not self.enabled:
            return
        name = random.choice(("boom_a", "boom_b", "boom_c"))
        vol = min(1.0, 0.85 * power)
        if node:
            vol *= 0.5
        self._play(name, vol)
        self._log(name, vol)

    # ── 背景音乐 ──
    def set_music_enabled(self, on):
        self.music_enabled = bool(on)
        if not on:
            self.stop_music()

    def play_music(self, idx):
        """idx: 1~10 对应十种场景；0 停止"""
        self.stop_music()
        if not self.music_enabled or idx < 1:
            return
        self._music_idx = idx
        stop = threading.Event()
        self._music_stop = stop
        threading.Thread(target=self._music_loop, args=(idx, stop),
                         daemon=True).start()

    def play_file(self, path):
        """循环播放导入的歌曲（mp3/m4a/aac/wav/flac 等，交给 afplay）"""
        self.stop_music()
        if not self.music_enabled or not path or not os.path.exists(path):
            return
        self._music_file = path
        stop = threading.Event()
        self._music_stop = stop
        threading.Thread(target=self._file_loop, args=(path, stop),
                         daemon=True).start()

    def stop_music(self):
        self._music_idx = 0
        self._music_file = None
        ev = self._music_stop
        self._music_stop = None
        if ev is not None:
            ev.set()

    def _music_path(self, idx):
        p = os.path.join(self._dir, f"music_{idx}.wav")
        if not os.path.exists(p):
            bpm, seq = MELODIES[idx - 1]
            _write_wav(p, _melody(bpm, seq))
        return p

    def _music_loop(self, idx, stop):
        try:
            path = self._music_path(idx)
        except Exception as e:
            print(f"[音效] 生成音乐失败: {e}", flush=True)
            return
        while not stop.is_set() and self.music_enabled:
            try:
                p = subprocess.Popen(
                    ["afplay", "-v", "0.32", path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                return
            while p.poll() is None:
                if stop.wait(0.2):
                    try:
                        p.terminate()
                    except Exception:
                        pass
                    return

    def _file_loop(self, path, stop):
        """循环播放本地歌曲文件（单曲循环）。"""
        while not stop.is_set() and self.music_enabled:
            try:
                p = subprocess.Popen(
                    ["afplay", "-v", "0.5", path],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                return
            while p.poll() is None:
                if stop.wait(0.2):
                    try:
                        p.terminate()
                    except Exception:
                        pass
                    return

    def _decode_to_wav(self, src):
        """把 mp3/m4a 等解码为 44.1k 单声道 wav，供录制混音。"""
        out = os.path.join(self._dir, "import_music_dec.wav")
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            subprocess.run([exe, "-y", "-loglevel", "error", "-i", src,
                            "-ac", "1", "-ar", str(SR), out],
                           check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=180)
            return out
        except Exception as e:
            print(f"[音效] 解码歌曲失败: {e}", flush=True)
            return None

    # ── 录制音轨 ──
    def start_record(self):
        with self._lock:
            self._recording = True
            self._rec_t0 = time.time()
            self._events = []

    def stop_record(self):
        with self._lock:
            self._recording = False
            ev = list(self._events)
            self._events = []
            return ev

    def _log(self, name, vol):
        with self._lock:
            if self._recording:
                self._events.append((time.time() - self._rec_t0, name, vol))

    def export_wav(self, events, duration, out_path, music_idx=None,
                   music_file=None, music_vol=0.3):
        """把事件 + 循环背景音乐混成一条音轨（用于给录制视频配音）

        music_idx  内置旋律序号（1~10）
        music_file 导入的歌曲路径（优先于 music_idx）
        """
        try:
            total = max(0.5, float(duration))
            n = int(total * SR) + SR // 2
            mix = np.zeros(n, dtype=np.float32)
            for t0, name, vol in events:
                data = self._samples.get(name)
                if data is None:
                    continue
                i = int(t0 * SR)
                if i >= n:
                    continue
                j = min(n, i + len(data))
                mix[i:j] += data[:j - i] * float(vol)
            mpath, mvol = None, music_vol
            if music_file and os.path.exists(music_file):
                mpath, mvol = self._decode_to_wav(music_file), 0.45
            elif music_idx:
                try:
                    mpath = self._music_path(music_idx)
                except Exception:
                    mpath = None
            if mpath:
                try:
                    with wave.open(mpath) as w:
                        raw = np.frombuffer(w.readframes(w.getnframes()),
                                            dtype=np.int16)
                    mdata = (raw.astype(np.float32) / 32768.0) * mvol
                    i = 0
                    while i < n and len(mdata):
                        j = min(n, i + len(mdata))
                        mix[i:j] += mdata[:j - i]
                        i = j
                except Exception as e:
                    print(f"[音效] 混入背景音乐失败: {e}", flush=True)
            peak = float(np.max(np.abs(mix)))
            if peak > 0.98:
                mix *= 0.98 / peak
            _write_wav(out_path, mix)
            return True
        except Exception as e:
            print(f"[音效] 导出音轨失败: {e}", flush=True)
            return False