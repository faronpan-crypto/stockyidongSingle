"""附图指标双击放大弹窗。

- 双击任意附图 → 独立大窗口重绘该指标；
- 主力成本附图自动使用完整标注，并带鼠标浮窗（日期/主力成本/现价/获利筹码/90%区间）；
- 其余附图按原图的线、柱、水平线克隆，保留图例与坐标范围。
"""
from __future__ import annotations

import tkinter as tk

import numpy as np
from matplotlib.backends.backend_tkagg import (FigureCanvasTkAgg,
                                               NavigationToolbar2Tk)
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle


def _hex_color(c) -> str:
    try:
        r, g, b = c[:3]
        return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))
    except Exception:
        return "#FFFFFF"


def _is_dark(color) -> bool:
    try:
        r, g, b = color[:3]
        return (0.299 * r + 0.587 * g + 0.114 * b) < 0.5
    except Exception:
        return False


def enable_subplot_popup(canvas, fig, main_axes=(), dates=None,
                         on_main_dblclick=None, title="附图指标"):
    """给图表绑定“双击附图放大”。

    canvas: FigureCanvasTkAgg
    main_axes: 主图轴列表，双击这些轴时调用 on_main_dblclick
    dates: 可选，x 轴日期序列（用于放大后显示日期）
    """
    def _on_click(e):
        if not e.dblclick:
            return
        ax = e.inaxes
        if ax is None:
            return
        is_main = (main_axes(ax) if callable(main_axes)
                   else ax in main_axes)
        if is_main:
            if on_main_dblclick:
                on_main_dblclick()
            return
        try:
            open_axis_popup(canvas.get_tk_widget(), ax, fig,
                            dates=dates, title=title)
        except Exception:
            pass

    try:
        return canvas.mpl_connect("button_press_event", _on_click)
    except Exception:
        return None


def open_axis_popup(parent, src_ax, src_fig=None, dates=None,
                    title="附图指标"):
    """把 src_ax 重绘到一个最大化弹窗中。"""
    top = parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent
    win = tk.Toplevel(top)
    name = src_ax.get_title() or title
    win.title(f"📈 {name} · 放大")
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{int(sw * 0.92)}x{int(sh * 0.86)}+"
                 f"{int(sw * 0.04)}+{int(sh * 0.05)}")

    face = src_ax.get_facecolor()
    dark = _is_dark(face)
    fig_bg = _hex_color(src_fig.get_facecolor()) if src_fig is not None else _hex_color(face)
    fg = "#ECEFF1" if dark else "#263238"
    fig = Figure(figsize=(14, 7), dpi=100, facecolor=fig_bg)
    ax = fig.add_subplot(111)
    ax.set_facecolor(_hex_color(face))

    cost_detail = getattr(src_ax, "_cost_detail", None)
    chan_detail = getattr(src_ax, "_chan_detail", None)
    if cost_detail:
        try:
            try:
                from ui.chip_cost import plot_main_cost_detail
            except Exception:
                from src.ui.chip_cost import plot_main_cost_detail
            cd = cost_detail
            x = np.arange(len(cd["closes"]))
            plot_main_cost_detail(ax, x, cd["data"], cd["closes"],
                                  dates=cd.get("dates"), dark=dark)
            if cd.get("dates") is not None:
                days = cd["dates"]
                tick = np.linspace(0, len(days) - 1, min(14, len(days)),
                                   dtype=int)
                ax.set_xticks(tick)
                ax.set_xticklabels([str(days[i])[:10] for i in tick],
                                   rotation=30, fontsize=9)
        except Exception:
            cost_detail = None

    if not cost_detail and chan_detail:
        try:
            try:
                from ui.chan_theory import plot_chan_detail
            except Exception:
                from src.ui.chan_theory import plot_chan_detail
            cd = chan_detail
            x = np.arange(len(cd["closes"]))
            plot_chan_detail(ax, x, cd["closes"], cd["chan"], dark=dark,
                             dates=cd.get("dates"))
            if cd.get("dates") is not None:
                days = cd["dates"]
                tick = np.linspace(0, len(days) - 1, min(14, len(days)),
                                   dtype=int)
                ax.set_xticks(tick)
                ax.set_xticklabels([str(days[i])[:10] for i in tick],
                                   rotation=30, fontsize=9)
        except Exception:
            chan_detail = None

    if not cost_detail and not chan_detail:
        _clone_axis(src_ax, ax, dark)
        _apply_ticks(src_ax, ax, dates)

    ax.set_title(f"{name}", fontsize=14, fontweight="bold", color=fg,
                 loc="left", pad=10)
    for sp in ax.spines.values():
        sp.set_color("#546E7A" if dark else "#B0BEC5")
    ax.tick_params(colors=fg, labelsize=9)
    ax.grid(True, alpha=0.22)
    handles, labels = ax.get_legend_handles_labels()
    if labels:
        ax.legend(loc="upper right", fontsize=10, ncol=2, framealpha=0.3,
                  facecolor="#263238" if dark else "#FFFFFF",
                  edgecolor="#FFB300" if cost_detail else "#B0BEC5",
                  labelcolor=fg)

    fig.tight_layout()
    canvas = FigureCanvasTkAgg(fig, master=win)
    canvas.draw()
    try:
        tb = NavigationToolbar2Tk(canvas, win, pack_toolbar=False)
        tb.update()
        tb.pack(side=tk.TOP, fill=tk.X)
    except Exception:
        pass
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    if cost_detail:
        _attach_cost_hover(canvas, ax, cost_detail, dark)
    elif chan_detail:
        _attach_chan_hover(canvas, ax, chan_detail, dark)
    return win


def _clone_axis(src, dst, dark: bool) -> None:
    """克隆线、柱、水平/垂直线与坐标范围。"""
    for ln in src.lines:
        try:
            xd = np.asarray(ln.get_xdata(), dtype=float)
            yd = np.asarray(ln.get_ydata(), dtype=float)
            if xd.size == 0 or yd.size == 0:
                continue
            color = ln.get_color()
            lw = max(1.0, float(ln.get_linewidth()))
            ls = ln.get_linestyle()
            alpha = ln.get_alpha() if ln.get_alpha() is not None else 1.0
            label = ln.get_label()
            if label and label.startswith("_"):
                label = None
            # axhline / axvline 使用混合坐标，单独还原
            if xd.size == 2 and yd.size == 2:
                if xd[0] == 0 and xd[1] == 1 and yd[0] == yd[1]:
                    dst.axhline(float(yd[0]), color=color, lw=lw, ls=ls,
                                alpha=alpha, label=label)
                    continue
                if yd[0] == 0 and yd[1] == 1 and xd[0] == xd[1]:
                    dst.axvline(float(xd[0]), color=color, lw=lw, ls=ls,
                                alpha=alpha, label=label)
                    continue
            dst.plot(xd, yd, color=color, lw=lw, ls=ls, alpha=alpha,
                     label=label, drawstyle=ln.get_drawstyle())
        except Exception:
            continue
    for p in src.patches:
        try:
            if isinstance(p, Rectangle):
                dst.add_patch(Rectangle(
                    (p.get_x(), p.get_y()), p.get_width(), p.get_height(),
                    facecolor=p.get_facecolor(), edgecolor=p.get_edgecolor(),
                    linewidth=p.get_linewidth(),
                    alpha=p.get_alpha() if p.get_alpha() is not None else 1.0,
                    zorder=p.get_zorder()))
        except Exception:
            continue
    try:
        dst.set_xlim(src.get_xlim())
        dst.set_ylim(src.get_ylim())
    except Exception:
        pass
    dst.set_ylabel(src.get_ylabel(), fontsize=10,
                   color="#ECEFF1" if dark else "#263238")


def _apply_ticks(src, dst, dates=None) -> None:
    if dates is not None and len(dates):
        n = len(dates)
        tick = np.linspace(0, n - 1, min(14, n), dtype=int)
        dst.set_xticks(tick)
        dst.set_xticklabels([str(dates[i])[:10] for i in tick],
                            rotation=30, fontsize=9)
        return
    try:
        pos = src.get_xticks()
        labels = [t.get_text() for t in src.get_xticklabels()]
        if len(pos) == len(labels) and any(labels):
            dst.set_xticks(pos)
            dst.set_xticklabels(labels, rotation=30, fontsize=9)
    except Exception:
        pass


def _attach_cost_hover(canvas, ax, cd, dark: bool) -> None:
    """主力成本放大弹窗：鼠标移动显示日期/成本/现价/获利筹码。"""
    cost = cd["data"]
    closes = np.asarray(cd["closes"], dtype=float)
    dates = cd.get("dates")
    main = np.asarray(cost.get("main"), dtype=float)
    lo = np.asarray(cost.get("lo90"), dtype=float)
    hi = np.asarray(cost.get("hi90"), dtype=float)
    profit = np.asarray(cost.get("profit"), dtype=float)
    n = len(closes)
    if n == 0:
        return
    fg = "#ECEFF1" if dark else "#263238"
    bg = "#263238" if dark else "#FFFFFF"
    annot = ax.annotate("", xy=(0, 0), xytext=(18, 18),
                        textcoords="offset points", fontsize=10,
                        color=fg, va="bottom",
                        bbox=dict(boxstyle="round,pad=0.45", fc=bg,
                                  ec="#FFB300", alpha=0.96),
                        zorder=20)
    annot.set_visible(False)
    vline = ax.axvline(0, color="#90A4AE", lw=0.7, ls="--",
                       alpha=0.7, visible=False)

    def _motion(e):
        if e.inaxes is not ax or e.xdata is None:
            if annot.get_visible():
                annot.set_visible(False)
                vline.set_visible(False)
                canvas.draw_idle()
            return
        i = int(round(e.xdata))
        if i < 0 or i >= n:
            return
        d = str(dates[i])[:10] if dates is not None and i < len(dates) else str(i)
        m = main[i] if np.isfinite(main[i]) else float("nan")
        c = closes[i] if np.isfinite(closes[i]) else float("nan")
        p = profit[i] if np.isfinite(profit[i]) else float("nan")
        l = lo[i] if np.isfinite(lo[i]) else float("nan")
        h = hi[i] if np.isfinite(hi[i]) else float("nan")
        txt = (f"{d}\n"
               f"主力成本 : {m:.2f}\n"
               f"股票价格 : {c:.2f}\n"
               f"获利筹码 : {p:.1f}%\n"
               f"90%区间  : {l:.2f} ~ {h:.2f}")
        annot.set_text(txt)
        annot.xy = (i, c if np.isfinite(c) else (m if np.isfinite(m) else 0))
        annot.set_visible(True)
        vline.set_xdata([i, i])
        vline.set_visible(True)
        canvas.draw_idle()

    canvas.mpl_connect("motion_notify_event", _motion)


def _attach_chan_hover(canvas, ax, cd, dark: bool) -> None:
    """缠论放大弹窗：鼠标位置显示日期/价格/所属笔/所属中枢。"""
    chan = cd["chan"]
    closes = np.asarray(cd["closes"], dtype=float)
    dates = cd.get("dates")
    n = len(closes)
    if n == 0:
        return
    fg = "#ECEFF1" if dark else "#263238"
    bg = "#263238" if dark else "#FFFFFF"
    annot = ax.annotate("", xy=(0, 0), xytext=(18, 18),
                        textcoords="offset points", fontsize=10,
                        color=fg, va="bottom",
                        bbox=dict(boxstyle="round,pad=0.45", fc=bg,
                                  ec="#FFB300", alpha=0.96),
                        zorder=20)
    annot.set_visible(False)
    vline = ax.axvline(0, color="#90A4AE", lw=0.7, ls="--",
                       alpha=0.7, visible=False)

    def _motion(e):
        if e.inaxes is not ax or e.xdata is None:
            if annot.get_visible():
                annot.set_visible(False)
                vline.set_visible(False)
                canvas.draw_idle()
            return
        i = int(round(e.xdata))
        if i < 0 or i >= n:
            return
        d = str(dates[i])[:10] if dates is not None and i < len(dates) else str(i)
        c = closes[i] if np.isfinite(closes[i]) else 0.0
        stroke_txt = "笔 : —"
        for s in chan.get("strokes", []):
            if s["i0"] <= i <= s["i1"]:
                up = s["dir"] > 0
                stroke_txt = (f"笔 : {'向上' if up else '向下'}  "
                              f"{s['p0']:.2f} → {s['p1']:.2f}")
                break
        pivot_txt = "中枢: —"
        for p in chan.get("pivots", []):
            if p["start"] <= i <= p["end"]:
                pivot_txt = (f"中枢: {p['zd']:.2f} ~ {p['zg']:.2f}"
                             f" ({p['count']}笔)")
                break
        txt = f"{d}\n价格 : {c:.2f}\n{stroke_txt}\n{pivot_txt}"
        annot.set_text(txt)
        annot.xy = (i, c)
        annot.set_visible(True)
        vline.set_xdata([i, i])
        vline.set_visible(True)
        canvas.draw_idle()

    canvas.mpl_connect("motion_notify_event", _motion)