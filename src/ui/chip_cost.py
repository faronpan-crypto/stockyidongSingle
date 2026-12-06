"""主力成本线（筹码成本）计算与绘图。

口径参照同花顺 / 东方财富的筹码成本：
- 以每日典型价 (O+H+L+C)/4 作为筹码价位；
- 以成交量作为筹码权重，并按时间衰减（越近的交易日权重越高）；
- P50 为 50% 筹码成本，即“主力成本线”；
- P5 / P95 为 90% 成本区上下轨；
- 当前收盘价以下的筹码占比为获利盘比例。

该实现为逐日滚动窗口，O(N²·logN)，120 日窗口下毫秒级，可直接在绘图线程调用。
"""
from __future__ import annotations

import numpy as np


def compute_main_cost(opens, highs, lows, closes, volumes,
                      lookback: int = 120, decay: float = 0.96) -> dict:
    """逐日计算筹码成本。

    返回 dict[str, np.ndarray]：
      main   : P50 筹码成本（主力成本线）
      lo90   : P5 成本（90% 成本区下轨）
      hi90   : P95 成本（90% 成本区上轨）
      avg    : 筹码加权平均成本
      profit : 获利盘比例（0~100）
    数据不足或成交量缺失的位置为 np.nan。
    """
    c = np.asarray(closes, dtype=float)
    n = len(c)
    out = {k: np.full(n, np.nan) for k in ("main", "lo90", "hi90", "avg", "profit")}
    if n == 0:
        return out

    o = np.asarray(opens, dtype=float) if opens is not None else c.copy()
    h = np.asarray(highs, dtype=float) if highs is not None else c.copy()
    lo = np.asarray(lows, dtype=float) if lows is not None else c.copy()
    v = np.asarray(volumes, dtype=float) if volumes is not None else np.ones(n)

    typical = (o + h + lo + c) / 4.0
    win = max(10, int(lookback))

    for i in range(n):
        s = max(0, i - win + 1)
        p = typical[s:i + 1]
        vv = v[s:i + 1]
        mask = np.isfinite(p) & np.isfinite(vv) & (vv > 0)
        if mask.sum() < 5:
            continue
        p = p[mask]
        vv = vv[mask]
        # 时间衰减：当前日权重 1，往前按 decay 递减
        w = vv * (decay ** np.arange(len(vv) - 1, -1, -1))
        total = w.sum()
        if total <= 0:
            continue
        order = np.argsort(p)
        ps = p[order]
        cw = np.cumsum(w[order]) / total
        out["main"][i] = float(np.interp(0.50, cw, ps))
        out["lo90"][i] = float(np.interp(0.05, cw, ps))
        out["hi90"][i] = float(np.interp(0.95, cw, ps))
        out["avg"][i] = float(np.sum(ps * w[order]) / total)
        # 收盘价以下的筹码占比 = 获利盘
        out["profit"][i] = float(np.interp(c[i], ps, cw) * 100.0)
    return out


def plot_main_cost(ax, x, cost: dict, closes, dark: bool = False,
                   legend: bool = True) -> None:
    """在给定轴上绘制主力成本线 + 90% 成本区 + 现价参考线。"""
    x = np.asarray(x, dtype=float)
    c = np.asarray(closes, dtype=float)
    main = np.asarray(cost.get("main"), dtype=float)
    lo = np.asarray(cost.get("lo90"), dtype=float)
    hi = np.asarray(cost.get("hi90"), dtype=float)

    band_ok = np.isfinite(lo) & np.isfinite(hi)
    if band_ok.any():
        ax.fill_between(x, lo, hi, where=band_ok, color="#FFB300",
                        alpha=0.14, linewidth=0, zorder=1)
    if np.isfinite(main).any():
        ax.plot(x, main, color="#FFD54F" if dark else "#E65100",
                lw=1.5, label="主力成本 P50", zorder=3)
    ax.plot(x, c, color="#B0BEC5" if dark else "#607D8B", lw=0.8,
            ls="--", alpha=0.9, label="现价", zorder=2)

    idx = np.where(np.isfinite(main))[0]
    if len(idx):
        i = int(idx[-1])
        txt = f"主力成本 {main[i]:.2f}"
        profit = cost.get("profit")
        if profit is not None:
            pv = float(profit[i])
            if np.isfinite(pv):
                txt += f"   获利盘 {pv:.1f}%"
        ax.text(0.01, 0.96, txt, transform=ax.transAxes, fontsize=8,
                va="top", color="#ECEFF1" if dark else "#37474F",
                bbox=dict(boxstyle="round,pad=0.25",
                          fc="#263238" if dark else "#FFFFFF",
                          ec="#FFB300", alpha=0.88), zorder=6)

    ax.set_ylabel("成本(元)", fontsize=8,
                  color="#B0BEC5" if dark else "#455A64")
    ax.grid(True, alpha=0.25)
    if legend:
        ax.legend(loc="upper right", fontsize=7, ncol=2, framealpha=0.25,
                  facecolor="#263238" if dark else "#FFFFFF",
                  edgecolor="#FFB300",
                  labelcolor="#ECEFF1" if dark else "#37474F")


def plot_main_cost_detail(ax, x, cost: dict, closes, dates=None,
                          dark: bool = False) -> None:
    """放大弹窗专用：主力成本 + 90% 区间 + 现价 + 最新/极值完整标注。"""
    x = np.asarray(x, dtype=float)
    c = np.asarray(closes, dtype=float)
    main = np.asarray(cost.get("main"), dtype=float)
    lo = np.asarray(cost.get("lo90"), dtype=float)
    hi = np.asarray(cost.get("hi90"), dtype=float)
    profit = np.asarray(cost.get("profit"), dtype=float)
    fg = "#ECEFF1" if dark else "#263238"
    bg = "#263238" if dark else "#FFFFFF"
    grid_c = "#546E7A" if dark else "#B0BEC5"

    band_ok = np.isfinite(lo) & np.isfinite(hi)
    if band_ok.any():
        ax.fill_between(x, lo, hi, where=band_ok, color="#FFB300",
                        alpha=0.14, linewidth=0, label="90%成本区")
    ax.plot(x, hi, color="#FFB74D", lw=0.9, ls="--", label="90%上轨")
    ax.plot(x, lo, color="#FFB74D", lw=0.9, ls="--", label="90%下轨")
    ax.plot(x, main, color="#FFD54F" if dark else "#E65100",
            lw=2.0, label="主力成本 P50", zorder=4)
    ax.plot(x, c, color="#B0BEC5" if dark else "#607D8B", lw=1.0,
            ls="--", alpha=0.95, label="现价", zorder=3)

    idx = np.where(np.isfinite(main))[0]
    if len(idx):
        i = int(idx[-1])
        # 标注最新点
        for arr, col, name in ((main, "#FFD54F" if dark else "#E65100", "主力"),
                               (hi, "#FFB74D", "上轨"),
                               (lo, "#FFB74D", "下轨"),
                               (c, "#B0BEC5" if dark else "#607D8B", "现价")):
            v = float(arr[i])
            if np.isfinite(v):
                ax.scatter([x[i]], [v], s=28, color=col, zorder=6,
                           edgecolors=bg, linewidths=0.6)
        # 左上角完整数值框
        pv = float(profit[i]) if np.isfinite(profit[i]) else float("nan")
        lines_txt = [
            f"主力成本 P50 : {main[i]:.2f}",
            f"90%成本上轨 : {hi[i]:.2f}",
            f"90%成本下轨 : {lo[i]:.2f}",
            f"股票现价     : {c[i]:.2f}",
            f"获利筹码     : {pv:.1f}%" if np.isfinite(pv) else "获利筹码     : --",
        ]
        if dates is not None and i < len(dates):
            lines_txt.insert(0, f"日期         : {str(dates[i])[:10]}")
        ax.text(0.012, 0.97, "\n".join(lines_txt), transform=ax.transAxes,
                fontsize=10, va="top", ha="left", color=fg, linespacing=1.45,
                bbox=dict(boxstyle="round,pad=0.45", fc=bg, ec="#FFB300",
                          alpha=0.95), zorder=8)
        # 主力成本极值标注
        if len(idx) >= 2:
            jmax = int(idx[np.nanargmax(main[idx])])
            jmin = int(idx[np.nanargmin(main[idx])])
            dmax = f"  {str(dates[jmax])[:10]}" if dates is not None else ""
            dmin = f"  {str(dates[jmin])[:10]}" if dates is not None else ""
            ax.annotate(f"最高 {main[jmax]:.2f}{dmax}",
                        xy=(x[jmax], main[jmax]), xytext=(0, 14),
                        textcoords="offset points", ha="center", fontsize=8,
                        color="#D84315" if not dark else "#FFAB91",
                        arrowprops=dict(arrowstyle="-", color="#D84315",
                                        lw=0.6, alpha=0.6))
            ax.annotate(f"最低 {main[jmin]:.2f}{dmin}",
                        xy=(x[jmin], main[jmin]), xytext=(0, -20),
                        textcoords="offset points", ha="center", fontsize=8,
                        color="#1565C0" if not dark else "#90CAF9",
                        arrowprops=dict(arrowstyle="-", color="#1565C0",
                                        lw=0.6, alpha=0.6))

    ax.set_ylabel("成本(元)", fontsize=10, color=fg)
    ax.tick_params(labelsize=9, colors=fg)
    for sp in ax.spines.values():
        sp.set_color(grid_c)
    ax.grid(True, color=grid_c, alpha=0.25)
    ax.legend(loc="upper right", fontsize=9, ncol=2, framealpha=0.3,
              facecolor=bg, edgecolor="#FFB300", labelcolor=fg)