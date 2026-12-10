# -*- coding: utf-8 -*-
"""🐉 妖股详情：左侧近几日妖股存档 + 右侧K线与情绪气候

- 左侧来自 yaogu_history（每次扫描自动落库）：日期/板数/评分/角色/强弱/
  偏好游资/特征/逻辑/财经日历。
- 右侧内嵌日K线；右下情绪气候随个股强弱变化，可打开独立窗口、录像、循环。
"""
from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import ttk

from ui import yaogu_profile as yp
from ui.climate import KINDS, ClimateAudio, ClimateOverlay, climate_summary
from ui.emotion_climate import map_climate


def _pseudo_metrics(p: dict) -> dict:
    """把个股画像转成情绪气候所需的指标。"""
    boards = 0
    try:
        boards = int(str(p.get("features", "")).count("连板")) * 2
    except Exception:
        pass
    score = float(p.get("score", 50))
    breadth = max(5.0, min(100.0, 20 + score * 0.7))
    vol = 1.25 if "急涨" in str(p.get("features", "")) else 1.0
    return {"score": score, "breadth": breadth, "vol": vol,
            "step": str(p.get("role", "")), "up": int(score * 20),
            "down": int((100 - score) * 20), "limit_up": boards,
            "limit_dn": 0, "vol_label": "放量" if vol > 1.1 else "平量",
            "ok": True}


class YaoguDetail:
    def __init__(self, parent, code, name):
        self.code, self.name = str(code), str(name)
        self.win = tk.Toplevel(parent)
        self.win.title(f"🐉 妖股详情 — {self.name} {self.code}")
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.geometry("1500x900")
        self.win.configure(bg="#0b1220")
        self.audio = ClimateAudio()
        self.overlay = None
        self.cfg = None
        self._loop_job = None
        self._var_i = 0
        self._recording = False
        self._rec_stop = None
        self._rec_opts = None
        self._rec_msg = ""
        self._build()
        self._load_rows()
        self._switch(self.code, self.name)

    # ══════════ UI ══════════
    def _build(self):
        bar = tk.Frame(self.win, bg="#132033")
        bar.pack(fill=tk.X)
        self.lbl_title = tk.Label(bar, text="", bg="#132033", fg="#ffd54f",
                                  font=("", 15, "bold"))
        self.lbl_title.pack(side=tk.LEFT, padx=10, pady=6)
        tk.Button(bar, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=self.close).pack(side=tk.RIGHT, padx=8)
        tk.Button(bar, text="📺 打开气候", bg="#37474F", fg="white",
                  relief=tk.FLAT, font=("", 11, "bold"),
                  command=self._open_climate_win).pack(side=tk.RIGHT, padx=4)
        self.btn_rec = tk.Button(bar, text="🎬 录像", bg="#8E24AA", fg="white",
                                 relief=tk.FLAT, font=("", 11, "bold"),
                                 command=self._toggle_rec)
        self.btn_rec.pack(side=tk.RIGHT, padx=4)
        self.btn_rec_opt = tk.Button(bar, text="⚙", bg="#37474F", fg="white",
                                     relief=tk.FLAT, font=("", 11, "bold"),
                                     command=self._rec_options)
        self.btn_rec_opt.pack(side=tk.RIGHT, padx=2)
        self.btn_loop = tk.Button(bar, text="🔁 循环", bg="#1b2735",
                                  fg="#90A4AE", relief=tk.FLAT,
                                  font=("", 11, "bold"), command=self._toggle_loop)
        self.btn_loop.pack(side=tk.RIGHT, padx=4)

        pw = tk.PanedWindow(self.win, orient=tk.HORIZONTAL, sashwidth=6,
                            bg="#0b1220", bd=0)
        pw.pack(fill=tk.BOTH, expand=True)

        # ── 左侧：妖股历史 ──
        left = tk.Frame(pw, bg="#0d1117")
        pw.add(left, minsize=420)
        tk.Label(left, text="🐉 近 7 日妖股存档 · 双击切换", bg="#0d1117",
                 fg="#ffd54f", font=("", 12, "bold"),
                 anchor="w").pack(fill=tk.X, padx=6, pady=(6, 2))
        cols = ("date", "name", "boards", "score", "role", "strength")
        self.tv = ttk.Treeview(left, columns=cols, show="headings")
        for c, t, w in (("date", "日期", 84), ("name", "名称", 90),
                        ("boards", "板数", 48), ("score", "评分", 50),
                        ("role", "角色", 96), ("strength", "强弱", 52)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="center")
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tv.pack(fill=tk.BOTH, expand=True, padx=(4, 0))
        self.tv.tag_configure("cur", background="#1f3a5f", foreground="white")
        self.tv.bind("<Double-1>", self._on_pick)
        self.txt = tk.Text(left, height=9, wrap=tk.WORD, bg="#111a26",
                           fg="#cfd8dc", font=("", 11), bd=0)
        self.txt.pack(fill=tk.X, padx=6, pady=(4, 6))
        self.txt.config(state=tk.DISABLED)

        # ── 右侧 ──
        right = tk.Frame(pw, bg="#0b1220")
        pw.add(right, minsize=720)
        self.kf = tk.Frame(right, bg="#0b1220")
        self.kf.pack(fill=tk.BOTH, expand=True)
        self.cl_fr = tk.Frame(right, bg="#0b1220", height=190)
        self.cl_fr.pack(fill=tk.X)
        self.cl_fr.pack_propagate(False)
        self.cl_lbl = tk.Label(self.cl_fr, text="", bg="#0b1220",
                               fg="#8b949e", font=("", 10), anchor="w")
        self.cl_lbl.pack(fill=tk.X, padx=8)
        self.cl_cv = tk.Canvas(self.cl_fr, bg="#0b1220",
                               highlightthickness=0, height=160)
        self.cl_cv.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    # ══════════ 数据 ══════════
    def _load_rows(self):
        rows = yp.load_recent(7, 300)
        self.names = {}
        self.tv.delete(*self.tv.get_children())
        for r in rows:
            self.names[str(r["code"])] = r["name"]
            self.tv.insert("", tk.END, iid=f"{r['date']}|{r['code']}",
                           values=(r["date"], r["name"], r["boards"],
                                   f"{r['score']:.0f}", r["role"],
                                   r["strength"]))
        if not rows:
            self.tv.insert("", tk.END, values=("—", "暂无存档", "—", "—",
                                               "请先扫描一次", "—"))

    def _on_pick(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        try:
            _d, code = sel[0].split("|", 1)
        except Exception:
            return
        self._switch(code, self.names.get(code, code))

    def _switch(self, code, name):
        self.code, self.name = str(code), str(name)
        self.lbl_title.config(text=f"🐉 {self.name} {self.code}")
        rows = yp.rows_for(self.code, 7)
        cur = rows[0] if rows else None
        p = cur or {"score": 50, "role": "—", "strength": "—",
                    "hotmoney": "—", "logic": "—", "features": "—",
                    "calendar": "—", "industry": "—"}
        self._show_text(p, rows)
        # K线
        try:
            from ui.high_low_swing import _quick_open_daily_kline
            _quick_open_daily_kline(self.win, self.code, self.name,
                                    embed_frame=self.kf)
        except Exception as e:
            print(f"[妖股详情] K线加载失败: {e}", flush=True)
        # 气候
        self.cfg = map_climate(_pseudo_metrics(p))
        if self.overlay:
            try:
                self.overlay.stop()
            except Exception:
                pass
        self.overlay = ClimateOverlay(self.cl_cv, self.cfg, self.audio)
        self.overlay.start()
        self.cl_lbl.config(
            text=f"情绪气候：{self.cfg['label']}（{self.cfg['season']}）　"
                 f"{self.cfg['variant'].get(self.cfg['weather'], '')}　"
                 f"评分 {p['score']:.0f} · {p['role']}")
        self.audio.start(self.cfg)
        for iid in self.tv.get_children():
            if iid.endswith("|" + self.code):
                self.tv.selection_set(iid)
                self.tv.see(iid)

    def _show_text(self, p, rows):
        lines = [f"角色：{p.get('role', '—')}　强弱：{p.get('strength', '—')}",
                 f"评分：{float(p.get('score', 0)):.0f}",
                 f"特征：{p.get('features', '—')}",
                 f"偏好资金：{p.get('hotmoney', '—')}",
                 f"财经日历：{p.get('calendar', '—')}",
                 f"入选逻辑：{p.get('logic', '—')}"]
        if len(rows) > 1:
            lines.append("近日：" + "、".join(
                f"{r['date'][5:]}({r['boards']}板/{r['score']:.0f}分)"
                for r in rows[:5]))
        self.txt.config(state=tk.NORMAL)
        self.txt.delete("1.0", tk.END)
        self.txt.insert("1.0", "\n".join(lines))
        self.txt.config(state=tk.DISABLED)

    # ══════════ 气候操作 ══════════
    def _vs(self):
        kind = self.cfg.get("weather", "rain")
        return list(KINDS.get(kind, ("", []))[1]) or [""]

    def _toggle_loop(self):
        if self._loop_job:
            try:
                self.win.after_cancel(self._loop_job)
            except Exception:
                pass
            self._loop_job = None
            self.btn_loop.config(text="🔁 循环", bg="#1b2735", fg="#90A4AE")
        else:
            self.btn_loop.config(text="⏸ 停止循环", bg="#00695C", fg="white")
            self._cycle()

    def _cycle(self):
        if not self.cfg:
            return
        vs = self._vs()
        self._var_i = (self._var_i + 1) % max(1, len(vs))
        kind = self.cfg["weather"]
        self.cfg["variant"][kind] = vs[self._var_i]
        self.cfg["intensity"] = 60 + (20 if self._var_i % 2 else 0)
        try:
            self.overlay.configure(self.cfg)
            self.audio.start(self.cfg)
            self.cl_lbl.config(
                text=f"情绪气候：{self.cfg['label']}（{self.cfg['season']}）　"
                     f"{vs[self._var_i]}　强度 {self.cfg['intensity']}")
        except Exception:
            pass
        self._loop_job = self.win.after(8000, self._cycle)

    def _open_emotion_climate(self):
        pass

    def _open_climate_win(self):
        if not self.cfg:
            return
        w = tk.Toplevel(self.win)
        w.title(f"🌦 情绪气候 — {self.name}")
        try:
            w.state("zoomed")
        except Exception:
            w.geometry("1200x760")
        w.configure(bg="#0b1220")
        top = tk.Frame(w, bg="#132033")
        top.pack(fill=tk.X)
        tk.Label(top, text=self.cl_lbl.cget("text"), bg="#132033",
                 fg="#ffd54f", font=("", 13, "bold")).pack(
            side=tk.LEFT, padx=10, pady=6)
        tk.Button(top, text="✕", bg="#132033", fg="#90A4AE", bd=0,
                  relief=tk.FLAT, font=("", 12, "bold"),
                  command=w.destroy).pack(side=tk.RIGHT, padx=8)
        cv = tk.Canvas(w, bg="#0b1220", highlightthickness=0)
        cv.pack(fill=tk.BOTH, expand=True)
        audio = ClimateAudio()
        ov = ClimateOverlay(cv, self.cfg, audio)
        ov.start()
        audio.start(self.cfg)

        def _close():
            try:
                ov.stop()
                audio.stop()
            except Exception:
                pass
            w.destroy()

        w.protocol("WM_DELETE_WINDOW", _close)

    # ══════════ 录像 ══════════
    def _toggle_rec(self):
        if self._recording:
            self._recording = False
            self.btn_rec.config(text="🎬 录像", bg="#8E24AA")
            if self._rec_stop:
                self._rec_stop.set()
        else:
            self._start_rec()

    def _start_rec(self):
        try:
            from ui.video_record import record_window
            from ui.firework_scan import _fresh_rec_path, _record_options_dialog
        except Exception as e:
            self.cl_lbl.config(text=f"⚠ 录像依赖缺失：{e}")
            return
        if self._rec_opts is None:
            opts = _record_options_dialog(self.win, "录制妖股气候", "妖股气候")
            if not opts:
                return
        else:
            opts = _fresh_rec_path(self._rec_opts, "妖股气候")
        self._rec_opts = opts
        out = opts["path"]
        geo = (self.cl_cv.winfo_rootx(), self.cl_cv.winfo_rooty(),
               self.cl_cv.winfo_width(), self.cl_cv.winfo_height(),
               self.cl_cv.winfo_screenwidth(), self.cl_cv.winfo_screenheight())
        stop = threading.Event()
        cfg = dict(self.cfg or {})

        def worker():
            ok, msg, frames = record_window(
                self.cl_cv, out, fps=opts["fps"],
                target_h=opts["target_h"], crf=opts["crf"],
                duration=opts["dur"], stop_event=stop, geo=geo)
            if ok and frames:
                _mux_loop_audio(out, cfg)
                self._rec_msg = f"🎬 已保存：{out}"
            else:
                self._rec_msg = f"⚠ 录像失败：{msg}"

        self._rec_stop = stop
        self._recording = True
        self.btn_rec.config(text="⏹ 停止", bg="#C62828")
        self.cl_lbl.config(
            text=f"🎬 录制中… {os.path.basename(out)} · "
                 f"{opts['target_h'] or '原始窗口'} · {opts['fps']}fps")
        threading.Thread(target=worker, daemon=True).start()
        self.win.after(500, self._poll_rec)

    def _rec_options(self):
        """⚙ 修改录像参数（沿用上次填好的值）"""
        try:
            from ui.firework_scan import _record_options_dialog
        except Exception as e:
            self.cl_lbl.config(text=f"⚠ 录像依赖缺失：{e}")
            return
        opts = _record_options_dialog(self.win, "录制妖股气候", "妖股气候",
                                      initial=self._rec_opts)
        if opts:
            self._rec_opts = opts
            self.cl_lbl.config(
                text=f"⚙ 录像参数：{opts['target_h'] or '原始窗口'} · "
                     f"{opts['fps']}fps · CRF {opts['crf']} · "
                     f"{'手动停止' if not opts['dur'] else str(opts['dur']) + ' 秒'}")

    def _poll_rec(self):
        if self._rec_msg:
            self.cl_lbl.config(text=self._rec_msg)
            self._rec_msg = ""
            self._recording = False
            self.btn_rec.config(text="🎬 录像", bg="#8E24AA")
            return
        if self._recording:
            self.win.after(600, self._poll_rec)

    # ══════════ 关闭 ══════════
    def close(self):
        try:
            if self._loop_job:
                self.win.after_cancel(self._loop_job)
        except Exception:
            pass
        try:
            if self.overlay:
                self.overlay.stop()
            self.audio.stop()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass


def _mux_loop_audio(video, cfg):
    try:
        kind = cfg.get("weather", "rain")
        var = (cfg.get("variant") or {}).get(kind, "")
        level = int(cfg.get("intensity", 60))
        if kind in ("thunder", "lightning", "clear"):
            kind, var, level = "fog", "薄雾", 40
        audio = ClimateAudio()
        wav = audio._path(kind, var, level)
        if not wav or not os.path.exists(wav):
            return
        import imageio_ffmpeg
        import subprocess
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        tmp = video + ".mux.mp4"
        subprocess.run([exe, "-y", "-loglevel", "error", "-i", video,
                        "-stream_loop", "-1", "-i", wav,
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                        "-shortest", tmp], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=180)
        os.replace(tmp, video)
    except Exception as e:
        print(f"[妖股详情] 混音失败: {e}", flush=True)


_INST = {}


def show_yaogu_detail(parent, code, name):
    key = str(code)
    old = _INST.get(key)
    try:
        if old and old.win.winfo_exists():
            old.win.lift()
            return old
    except Exception:
        pass
    d = YaoguDetail(parent, code, name)
    _INST[key] = d
    return d
