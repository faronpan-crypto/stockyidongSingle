# -*- coding: utf-8 -*-
"""💟 微信表情 — 把气候画面保存成微信自定义表情

录制画布区域 → GIF（动图）/ PNG（静图）/ MP4。
可设置格式、时长、尺寸、方形裁剪与保存目录；
保存完成后可直接打开所在文件夹，或启动微信发送。
微信自定义表情建议：GIF ≤ 5MB、方形 240×240。
"""

from __future__ import annotations

import os
import queue
import subprocess
import tempfile
import threading
import time
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, ttk

_BG = "#0f1620"
_FG = "#e6edf3"
_DIM = "#78909c"
_GOLD = "#ffd54f"


def _default_dir() -> str:
    base = os.path.join(os.path.expanduser("~"), "Pictures")
    if not os.path.isdir(base):
        base = os.path.join(os.path.expanduser("~"), "Desktop")
    return os.path.join(base, "气候表情")


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _crop_scale(size: str, square: bool) -> str:
    """生成 ffmpeg 滤镜片段（裁剪 + 缩放）。"""
    if size == "原始比例":
        if square:
            return "crop='min(iw,ih)':'min(iw,ih)'"
        return "null"
    px = {"240×240": 240, "320×320": 320, "600×600": 600}[size]
    if square:
        return ("crop='min(iw,ih)':'min(iw,ih)',"
                f"scale={px}:{px}:flags=lanczos")
    return f"scale={px}:-2:flags=lanczos"


def _to_gif(mp4: str, out: str, size: str, square: bool,
            fps: int = 12, colors: int = 200) -> None:
    vf = (f"fps={fps},{_crop_scale(size, square)},"
          f"split[a][b];[a]palettegen=max_colors={colors}"
          f":stats_mode=diff[p];"
          f"[b][p]paletteuse=dither=bayer:bayer_scale=3")
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-i", mp4,
           "-filter_complex", vf, "-loop", "0", out]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=180)


def _to_png(mp4: str, out: str, size: str, square: bool) -> None:
    vf = _crop_scale(size, square)
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-ss", "0.4",
           "-i", mp4, "-frames:v", "1"]
    if vf != "null":
        cmd += ["-vf", vf]
    cmd.append(out)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=120)


def _to_mp4(mp4: str, out: str, size: str, square: bool) -> None:
    vf = _crop_scale(size, square)
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-i", mp4]
    if vf != "null":
        cmd += ["-vf", vf]
    cmd += ["-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-an", out]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=180)


def _trim_dark_border(path, thr=14, keep=2):
    """裁掉四周接近纯黑的边（录屏偏移 / 窗口黑边），GIF 逐帧同步裁切。

    只按「全帧并集」算一次包围盒，保证动图各帧不抖动；
    内容本身是深蓝底色（#0b1220，max 通道 32）不会被误裁。
    """
    try:
        from PIL import Image, ImageSequence
        im = Image.open(path)
        frames = [f.convert("RGB") for f in ImageSequence.Iterator(im)]
        if not frames:
            return False
        dur = im.info.get("duration", 80)
        w, h = frames[0].size
        step = max(1, len(frames) // 8)
        mask = None
        import numpy as np
        for f in frames[::step]:
            m = np.asarray(f).max(axis=2) > thr
            mask = m if mask is None else (mask | m)
        ys, xs = np.where(mask)
        if len(xs) == 0:
            return False
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        if x0 <= keep and y0 <= keep and x1 >= w - 1 - keep \
                and y1 >= h - 1 - keep:
            return False                       # 没有黑边
        box = (max(0, x0 - keep), max(0, y0 - keep),
               min(w, x1 + keep + 1), min(h, y1 + keep + 1))
        if box[2] - box[0] < 32 or box[3] - box[1] < 32:
            return False
        cropped = [f.crop(box) for f in frames]
        if path.lower().endswith(".gif"):
            cropped[0].save(path, save_all=True, append_images=cropped[1:],
                            duration=dur, loop=0, disposal=2, optimize=True)
        else:
            cropped[0].save(path, optimize=True)
        print(f"[表情] 已裁掉黑边 {w}x{h} → "
              f"{cropped[0].size[0]}x{cropped[0].size[1]}", flush=True)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[表情] 裁黑边失败（保留原图）: {e}", flush=True)
        return False


def _open_folder(path: str) -> None:
    try:
        subprocess.Popen(["open", "-R", path])
    except Exception:
        try:
            subprocess.Popen(["open", os.path.dirname(path)])
        except Exception:
            pass


def _open_wechat() -> None:
    for app in ("WeChat", "微信"):
        try:
            if subprocess.run(["open", "-a", app], check=False,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                return
        except Exception:
            continue


def record_follow(out_path, geo, duration, pos_fn, fps=15, side=480,
                  stop_event=None, progress=None, fixed=False):
    """人物取景录制：裁一个围绕人物的正方形，输出 square 视频。

    pos_fn: 返回 (nx, ny) 归一化坐标（画布内）；None 表示画面居中。
    fixed:  True 时框固定（按第一帧人物位置定框，人物在框内活动），
             False 时每帧跟着人物移动（自动跟拍）。
    """
    import threading as _th
    stop_event = stop_event or _th.Event()
    try:
        import mss
        import numpy as np
        import imageio.v2 as imageio
        from ui.video_record import _region
    except Exception as e:
        return False, f"缺少录制依赖：{e}", 0

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    writer = None
    frames = 0
    t0 = time.time()
    try:
        with mss.mss() as sct:
            region = _region(geo, sct)
            probe = np.array(sct.grab(region))
            if probe.size == 0:
                return False, "屏幕抓取为空，请检查屏幕录制权限", 0
            fh, fw = probe.shape[:2]
            cw = max(64, min(fw, fh))
            try:
                import cv2
                _resize = lambda f: cv2.resize(f, (side, side),
                                               interpolation=cv2.INTER_AREA)
            except Exception:
                from PIL import Image
                _resize = lambda f: np.array(
                    Image.fromarray(f).resize((side, side), Image.LANCZOS))
            writer = imageio.get_writer(
                out_path, format="FFMPEG", mode="I", fps=fps,
                codec="libx264", pixelformat="yuv420p",
                macro_block_size=None,
                ffmpeg_params=["-crf", "23", "-preset", "ultrafast",
                               "-movflags", "+faststart"])
            interval = 1.0 / max(1, fps)
            next_t = time.time()
            last = 0.0
            fixed_lt = None
            while not stop_event.is_set():
                el = time.time() - t0
                if duration and el >= duration:
                    break
                now = time.time()
                if now < next_t:
                    time.sleep(min(0.05, next_t - now))
                    continue
                next_t += interval
                img = np.array(sct.grab(region))
                frame = img[:, :, :3][:, :, ::-1]
                if fixed and fixed_lt is not None:
                    left, top = fixed_lt
                else:
                    pos = None
                    try:
                        pos = pos_fn() if pos_fn else None
                    except Exception:
                        pos = None
                    nx, ny = pos if pos else (0.5, 0.45)
                    cx = int(max(0.0, min(1.0, nx)) * fw)
                    cy = int(max(0.0, min(1.0, ny)) * fh)
                    left = max(0, min(cx - cw // 2, fw - cw))
                    top = max(0, min(cy - cw // 2, fh - cw))
                    if fixed:
                        fixed_lt = (left, top)   # 首帧定框，之后框不动
                crop = frame[top:top + cw, left:left + cw]
                writer.append_data(_resize(crop))
                frames += 1
                if progress and el - last >= 0.5:
                    last = el
                    try:
                        progress(frames, el)
                    except Exception:
                        pass
        return True, out_path, frames
    except Exception as e:
        try:
            os.remove(out_path)
        except Exception:
            pass
        return False, str(e), frames
    finally:
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass


def open_sticker_dialog(parent, geo, prefix="气候表情", pos_fn=None):
    """打开「保存为微信表情」弹窗。

    geo:    (rootx, rooty, width, height, screen_w, screen_h) 画布区域几何
    pos_fn: 可选，返回人物归一化坐标 (nx, ny)，用于「跟随人物」跟拍
    """
    dlg = tk.Toplevel(parent)
    dlg.title("💟 保存为微信表情")
    dlg.configure(bg=_BG)
    dlg.geometry("600x420")
    try:
        dlg.transient(parent)
        dlg.grab_set()
    except Exception:
        pass

    tk.Label(dlg, text="💟 保存为微信表情", bg=_BG, fg=_GOLD,
             font=("", 16, "bold")).grid(
        row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(14, 4))
    tk.Label(dlg, text="GIF 动图不超过 5MB；方形 240×240 最适合微信表情",
             bg=_BG, fg=_DIM, font=("", 10)).grid(
        row=1, column=0, columnspan=3, sticky="w", padx=16, pady=(0, 8))

    fmt_var = tk.StringVar(value="GIF（动图）")
    dur_var = tk.StringVar(value="3秒")
    size_var = tk.StringVar(value="240×240")
    view_var = tk.StringVar(
        value="人物固定框（框不动）" if pos_fn else "画面居中")
    sq_var = tk.BooleanVar(value=True)
    dir_var = tk.StringVar(value=_default_dir())

    def _row(r, label, widget):
        tk.Label(dlg, text=label, bg=_BG, fg=_FG,
                 font=("", 12)).grid(row=r, column=0, sticky="e",
                                     padx=(16, 8), pady=4)
        widget.grid(row=r, column=1, columnspan=2, sticky="w",
                    padx=(0, 16), pady=4)

    cb1 = ttk.Combobox(dlg, textvariable=fmt_var, state="readonly",
                       width=16, values=["GIF（动图）", "PNG（静图）",
                                         "MP4（短视频）"])
    _row(2, "格式", cb1)
    cb2 = ttk.Combobox(dlg, textvariable=dur_var, state="readonly",
                       width=16, values=["2秒", "3秒", "5秒"])
    _row(3, "时长", cb2)
    cb3 = ttk.Combobox(dlg, textvariable=size_var, state="readonly",
                       width=16, values=["240×240", "320×320",
                                         "600×600", "原始比例"])
    _row(4, "尺寸", cb3)
    cb4 = ttk.Combobox(dlg, textvariable=view_var, state="readonly",
                       width=22, values=["人物固定框（框不动）",
                                         "跟随人物（自动跟拍）",
                                         "画面居中", "整幅画面"])
    _row(5, "取景", cb4)
    ttk.Checkbutton(dlg, text="居中裁成方形（更像表情；人物取景已自动方形）",
                    variable=sq_var).grid(
        row=6, column=1, sticky="w", padx=(0, 16), pady=4)

    df = tk.Frame(dlg, bg=_BG)
    df.grid(row=7, column=1, columnspan=2, sticky="ew",
            padx=(0, 16), pady=4)
    tk.Entry(df, textvariable=dir_var, bg="#1b2735", fg=_FG,
             insertbackground=_FG, font=("", 10), width=38,
             relief=tk.FLAT).pack(side=tk.LEFT, fill=tk.X, expand=True)

    def _pick_dir():
        p = filedialog.askdirectory(parent=dlg, initialdir=dir_var.get()
                                    if os.path.isdir(dir_var.get())
                                    else os.path.expanduser("~"))
        if p:
            dir_var.set(p)

    tk.Button(df, text="选择…", bg="#37474F", fg="white", relief=tk.FLAT,
              font=("", 10, "bold"), command=_pick_dir).pack(
        side=tk.LEFT, padx=(6, 0))

    status = tk.Label(dlg, text="", bg=_BG, fg="#4fc3f7", font=("", 11),
                      anchor="w", justify=tk.LEFT)
    status.grid(row=8, column=0, columnspan=3, sticky="w",
                padx=16, pady=(8, 2))

    btns = tk.Frame(dlg, bg=_BG)
    btns.grid(row=9, column=0, columnspan=3, sticky="e", padx=16, pady=10)
    start_btn = tk.Button(btns, text="💾 开始保存", bg="#2E7D32", fg="white",
                          relief=tk.FLAT, font=("", 12, "bold"))
    start_btn.pack(side=tk.LEFT, padx=4)
    tk.Button(btns, text="关闭", bg="#37474F", fg="white", relief=tk.FLAT,
              font=("", 12, "bold"), command=dlg.destroy).pack(
        side=tk.LEFT, padx=4)

    q: queue.Queue = queue.Queue()
    alive = {"v": True}

    def _poll():
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == "progress":
                    status.config(text=f"🎬 正在录制… {payload:.1f} 秒")
                elif kind == "convert":
                    status.config(text="🎨 正在生成表情…")
                elif kind == "done":
                    alive["v"] = False
                    ok, path, msg = payload
                    start_btn.config(state=tk.NORMAL, bg="#2E7D32",
                                     text="💾 开始保存")
                    if ok:
                        try:
                            dlg.destroy()
                        except Exception:
                            pass
                        _result(parent, path)
                    else:
                        try:
                            dlg.deiconify()
                        except Exception:
                            pass
                        status.config(text=f"❌ 失败：{msg}", fg="#ff5252")
        except queue.Empty:
            pass
        if alive["v"]:
            try:
                dlg.after(150, _poll)
            except Exception:
                pass

    def _work(fmt, dur, size, square, view, outdir, geodata):
        tmp = tempfile.mkdtemp(prefix="wx_sticker_")
        raw = os.path.join(tmp, "raw.mp4")
        follow = view.startswith("跟随")
        person = follow or view.startswith("人物固定")
        try:
            from ui.video_record import record_window
            secs = 0.8 if fmt == "PNG（静图）" else dur
            if person:
                ok, res, _frames = record_follow(
                    raw, geodata, secs, pos_fn, fps=15, fixed=not follow,
                    progress=lambda n, el: q.put(("progress", el)))
            else:
                ok, res, _frames = record_window(
                    None, raw, fps=15, target_h=600, crf=23,
                    duration=secs, geo=geodata,
                    progress=lambda n, el: q.put(("progress", el)))
            if not ok:
                q.put(("done", (False, "", res)))
                return
            q.put(("convert", None))
            os.makedirs(outdir, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            ext = {"GIF（动图）": ".gif", "PNG（静图）": ".png",
                   "MP4（短视频）": ".mp4"}[fmt]
            out = os.path.join(outdir, f"{prefix}_{stamp}{ext}")
            sq = False if person else square     # 人物取景画面已是方形
            if fmt == "GIF（动图）":
                _to_gif(raw, out, size, sq)
                if os.path.getsize(out) > 4_800_000:
                    os.remove(out)
                    _to_gif(raw, out, size, sq, fps=9, colors=128)
                if os.path.getsize(out) > 4_800_000:
                    raise RuntimeError("GIF 超过微信 5MB 限制，请缩短时长或选更小尺寸")
            elif fmt == "PNG（静图）":
                _to_png(raw, out, size, sq)
            else:
                _to_mp4(raw, out, size, sq)
            if fmt != "MP4（短视频）":
                _trim_dark_border(out)     # 去掉四周黑边（录屏偏移/窗口黑边）
            q.put(("done", (True, out, "")))
        except Exception as e:
            q.put(("done", (False, "", str(e))))
        finally:
            try:
                import shutil
                shutil.rmtree(tmp, ignore_errors=True)
            except Exception:
                pass

    def _start():
        fmt = fmt_var.get()
        dur = int(dur_var.get().replace("秒", ""))
        size = size_var.get()
        square = bool(sq_var.get())
        view = view_var.get()
        outdir = dir_var.get().strip() or _default_dir()
        try:
            os.makedirs(outdir, exist_ok=True)
        except Exception as e:
            status.config(text=f"❌ 目录不可用：{e}", fg="#ff5252")
            return
        start_btn.config(state=tk.DISABLED, bg="#455A64", text="⏳ 保存中…")
        status.config(text="🎬 正在录制…", fg="#4fc3f7")
        try:
            dlg.withdraw()          # 录制时隐藏设置窗，避免被录进去
        except Exception:
            pass
        threading.Thread(target=_work, daemon=True,
                         args=(fmt, dur, size, square, view, outdir,
                               geo)).start()

    start_btn.config(command=_start)
    dlg.after(150, _poll)
    return dlg


def _result(parent, path: str):
    """保存完成：打开文件夹 / 启动微信 / 复制路径。"""
    win = tk.Toplevel(parent)
    win.title("✅ 表情已保存")
    win.configure(bg=_BG)
    win.geometry("520x220")
    try:
        win.transient(parent)
        win.grab_set()
    except Exception:
        pass
    size_kb = max(1, os.path.getsize(path) // 1024)
    tk.Label(win, text="✅ 表情已保存", bg=_BG, fg=_GOLD,
             font=("", 15, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
    tk.Label(win, text=os.path.basename(path), bg=_BG, fg=_FG,
             font=("", 12)).pack(anchor="w", padx=16)
    tk.Label(win, text=f"{size_kb} KB · {os.path.dirname(path)}",
             bg=_BG, fg=_DIM, font=("", 10)).pack(anchor="w", padx=16,
                                                  pady=(2, 10))
    row = tk.Frame(win, bg=_BG)
    row.pack(fill=tk.X, padx=16, pady=4)
    tk.Button(row, text="📂 打开文件夹", bg="#1565C0", fg="white",
              relief=tk.FLAT, font=("", 12, "bold"),
              command=lambda: _open_folder(path)).pack(side=tk.LEFT, padx=4)
    tk.Button(row, text="💬 打开微信发送", bg="#2E7D32", fg="white",
              relief=tk.FLAT, font=("", 12, "bold"),
              command=_open_wechat).pack(side=tk.LEFT, padx=4)
    tk.Button(row, text="📋 复制路径", bg="#37474F", fg="white",
              relief=tk.FLAT, font=("", 12, "bold"),
              command=lambda: _copy(win, path)).pack(side=tk.LEFT, padx=4)
    tk.Button(row, text="关闭", bg="#37474F", fg="white", relief=tk.FLAT,
              font=("", 12, "bold"), command=win.destroy).pack(
        side=tk.RIGHT, padx=4)
    tk.Label(win, text="提示：在微信聊天框点「表情」→ 设置 → 添加表情，"
                       "选择刚保存的文件即可。", bg=_BG, fg=_DIM,
             font=("", 10), wraplength=470, justify=tk.LEFT).pack(
        anchor="w", padx=16, pady=(8, 0))


def _copy(win, path: str):
    try:
        win.clipboard_clear()
        win.clipboard_append(path)
    except Exception:
        pass
