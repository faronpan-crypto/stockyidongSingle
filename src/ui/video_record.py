"""🎬 窗口视频录制

将 Tk 窗口区域录制成 MP4（H.264），供分享。
依赖：mss（屏幕抓取）、imageio + imageio-ffmpeg（编码）。
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from datetime import datetime

import numpy as np


def default_path(prefix="烟花"):
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        desktop = os.path.expanduser("~")
    name = prefix + "_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".mp4"
    return os.path.join(desktop, name)


def _region(geo, sct):
    """窗口在屏幕上的物理像素区域（兼容 Retina 缩放）

    geo = (rootx, rooty, width, height, screen_w, screen_h)
    必须在主线程预先取得，避免后台线程调用 Tk。
    """
    rx, ry, rw, rh, sw, sh = geo
    sw = max(1, sw)
    sh = max(1, sh)
    mon = sct.monitors[1]
    kx = mon["width"] / sw
    ky = mon["height"] / sh
    left = int(rx * kx)
    top = int(ry * ky)
    w = int(rw * kx)
    h = int(rh * ky)
    left = max(mon["left"], min(left, mon["left"] + mon["width"] - 2))
    top = max(mon["top"], min(top, mon["top"] + mon["height"] - 2))
    w = max(16, min(w, mon["left"] + mon["width"] - left))
    h = max(16, min(h, mon["top"] + mon["height"] - top))
    return {"left": left, "top": top, "width": w, "height": h}


def record_window(win, out_path, fps=15, target_h=720, crf=24,
                  duration=20, stop_event=None, progress=None, geo=None):
    """录制窗口，返回 (ok, message, frames)

    参数：
      geo       主线程预先取得的窗口几何
                (rootx, rooty, width, height, screen_w, screen_h)
      target_h  输出视频高度（0/None 表示保持原始）
      crf       清晰度（数值越小越清晰、文件越大）
      duration  最长录制秒数（0 表示直到 stop_event）
    """
    stop_event = stop_event or threading.Event()
    if geo is None:
        geo = (win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(),
               win.winfo_height(), win.winfo_screenwidth(),
               win.winfo_screenheight())
    try:
        import mss
        import imageio.v2 as imageio
    except Exception as e:
        return False, f"缺少录制依赖：{e}", 0

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    frames = 0
    writer = None
    t0 = time.time()
    try:
        with mss.mss() as sct:
            region = _region(geo, sct)
            # 先抓一帧，验证权限/尺寸
            probe = np.array(sct.grab(region))
            if probe.size == 0:
                return False, "屏幕抓取为空，请检查屏幕录制权限", 0
            h0, w0 = probe.shape[:2]
            if target_h and h0 > target_h:
                scale = target_h / h0
                tw = max(16, int(w0 * scale) // 2 * 2)
                th = max(16, int(h0 * scale) // 2 * 2)
            else:
                tw, th = w0 // 2 * 2, h0 // 2 * 2

            writer = imageio.get_writer(
                out_path, format="FFMPEG", mode="I", fps=fps,
                codec="libx264", pixelformat="yuv420p",
                macro_block_size=None,
                ffmpeg_params=["-crf", str(crf), "-preset", "ultrafast",
                               "-movflags", "+faststart"])
            try:
                import cv2
                _resize = lambda f: cv2.resize(f, (tw, th),
                                               interpolation=cv2.INTER_AREA)
            except Exception:
                try:
                    from PIL import Image
                    _resize = lambda f: np.array(
                        Image.fromarray(f).resize((tw, th), Image.LANCZOS))
                except Exception:
                    _resize = None

            interval = 1.0 / max(1, fps)
            next_t = time.time()
            last_report = 0.0
            while not stop_event.is_set():
                if duration and (time.time() - t0) >= duration:
                    break
                now = time.time()
                if now < next_t:
                    time.sleep(min(0.05, next_t - now))
                    continue
                next_t += interval
                img = np.array(sct.grab(region))
                frame = img[:, :, :3][:, :, ::-1]  # BGRA -> RGB
                if _resize is not None and (frame.shape[1] != tw
                                            or frame.shape[0] != th):
                    frame = _resize(frame)
                writer.append_data(frame)
                frames += 1
                el = time.time() - t0
                if progress and el - last_report >= 0.5:
                    last_report = el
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


def mux_audio(video_path, wav_path):
    """把音轨合入视频（视频流直接复制，不重新编码）"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        tmp = video_path + ".mux.mp4"
        cmd = [exe, "-y", "-loglevel", "error", "-i", video_path,
               "-i", wav_path, "-c:v", "copy", "-c:a", "aac",
               "-b:a", "128k", "-shortest", tmp]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=120)
        os.replace(tmp, video_path)
        return True
    except Exception as e:
        print(f"[录制] 合入音轨失败: {e}", flush=True)
        try:
            if os.path.exists(video_path + ".mux.mp4"):
                os.remove(video_path + ".mux.mp4")
        except Exception:
            pass
        return False