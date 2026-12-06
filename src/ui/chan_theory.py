"""缠论结构：分型 → 笔 → 中枢。

简化实现，用于附图展示：
- 顶/底分型；
- 交替笔（两端分型间隔至少 min_gap 根K线）；
- 连续三笔重叠形成中枢，后续重叠笔延伸中枢区间。

不包含线段、级别递归与严格买卖点，避免过度复杂；用于观察结构即可。
"""
from __future__ import annotations

import numpy as np
from matplotlib.patches import Rectangle


def compute_chan(opens, highs, lows, closes, min_gap: int = 4) -> dict:
    o = np.asarray(opens, dtype=float)
    h = np.asarray(highs, dtype=float)
    l = np.asarray(lows, dtype=float)
    c = np.asarray(closes, dtype=float)
    n = len(c)

    # 1) 分型
    raw = []
    for i in range(1, n - 1):
        if (h[i] >= h[i - 1] and h[i] >= h[i + 1]
                and (h[i] > h[i - 1] or h[i] > h[i + 1])):
            raw.append((i, 1, float(h[i])))
        elif (l[i] <= l[i - 1] and l[i] <= l[i + 1]
              and (l[i] < l[i - 1] or l[i] < l[i + 1])):
            raw.append((i, -1, float(l[i])))

    # 2) 合并同类分型，保留更极端者
    merged = []
    for idx, kind, price in raw:
        if merged and merged[-1][1] == kind:
            last = merged[-1]
            if (kind == 1 and price >= last[2]) or (
                    kind == -1 and price <= last[2]):
                merged[-1] = (idx, kind, price)
        else:
            merged.append((idx, kind, price))

    # 3) 交替点：间隔不足时跳过或替换
    pts = []
    for idx, kind, price in merged:
        if not pts:
            pts.append((idx, kind, price))
            continue
        last = pts[-1]
        if kind == last[1]:
            if (kind == 1 and price >= last[2]) or (
                    kind == -1 and price <= last[2]):
                pts[-1] = (idx, kind, price)
            continue
        if idx - last[0] < min_gap:
            # 间隔不足，若新点更极端则替换上一点方向（视为同向延伸）
            continue
        pts.append((idx, kind, price))

    # 4) 笔
    strokes = []
    for i in range(len(pts) - 1):
        i0, k0, p0 = pts[i]
        i1, k1, p1 = pts[i + 1]
        strokes.append({
            "i0": i0, "i1": i1, "p0": p0, "p1": p1,
            "dir": 1 if k1 == 1 else -1,
        })

    # 5) 中枢：连续三笔重叠
    pivots = []
    for j in range(len(strokes) - 2):
        trio = strokes[j:j + 3]
        lows3 = [min(s["p0"], s["p1"]) for s in trio]
        highs3 = [max(s["p0"], s["p1"]) for s in trio]
        zd = max(lows3)
        zg = min(highs3)
        if zg <= zd:
            continue
        start = trio[0]["i0"]
        end = trio[-1]["i1"]
        if pivots and start <= pivots[-1]["end"]:
            # 延伸已有中枢
            pivots[-1]["end"] = max(pivots[-1]["end"], end)
            pivots[-1]["count"] += 1
            continue
        # 向后延伸：后续笔与区间有重叠
        count = 3
        k = j + 3
        while k < len(strokes):
            s = strokes[k]
            lo, hi = min(s["p0"], s["p1"]), max(s["p0"], s["p1"])
            if hi < zd or lo > zg:
                break
            end = max(end, s["i1"])
            count += 1
            k += 1
        pivots.append({"start": start, "end": end,
                       "zd": float(zd), "zg": float(zg),
                       "count": count})

    return {"points": pts, "strokes": strokes, "pivots": pivots}


def plot_chan(ax, x, closes, chan: dict, dark: bool = False,
              detail: bool = False) -> None:
    x = np.asarray(x, dtype=float)
    c = np.asarray(closes, dtype=float)
    fg = "#ECEFF1" if dark else "#263238"
    grid = "#546E7A" if dark else "#B0BEC5"

    ax.plot(x, c, color="#90A4AE" if dark else "#B0BEC5",
            lw=0.8, alpha=0.55, zorder=1)

    for s in chan.get("strokes", []):
        up = s["dir"] > 0
        ax.plot([x[s["i0"]], x[s["i1"]]], [s["p0"], s["p1"]],
                color=("#EF5350" if up else "#26A69A"),
                lw=2.0 if detail else 1.5, solid_capstyle="round",
                zorder=4)

    pivots = chan.get("pivots", [])
    for idx, p in enumerate(pivots):
        w = max(1.0, x[p["end"]] - x[p["start"]])
        ax.add_patch(Rectangle(
            (x[p["start"]], p["zd"]), w, p["zg"] - p["zd"],
            facecolor="#FFB300", edgecolor="#FFB300",
            alpha=0.16 if not dark else 0.22, lw=0.8, zorder=2))
        if detail or idx >= len(pivots) - 2:
            ax.text((x[p["start"]] + x[p["end"]]) / 2, p["zg"],
                    f"中枢 {p['zd']:.2f}~{p['zg']:.2f}",
                    fontsize=8 if detail else 7, ha="center", va="bottom",
                    color="#FF8F00", zorder=6)

    # 分型标记（只标最近 12 个，避免拥挤）
    for idx, kind, price in chan.get("points", [])[-12:]:
        if kind == 1:
            ax.scatter([x[idx]], [price], marker="v", s=18,
                       color="#D32F2F", zorder=5)
        else:
            ax.scatter([x[idx]], [price], marker="^", s=18,
                       color="#2E7D32", zorder=5)

    last = len(x) - 1 if len(x) else 0
    txt = (f"笔 {len(chan.get('strokes', []))} · "
           f"中枢 {len(pivots)}")
    ax.text(0.01, 0.95, txt, transform=ax.transAxes, fontsize=9,
            va="top", ha="left", color=fg, zorder=7,
            bbox=dict(boxstyle="round,pad=0.3",
                      fc="#263238" if dark else "#FFFFFF",
                      ec="#FFB300", alpha=0.9))
    ax.set_ylabel("缠论", fontsize=9, color=fg)
    ax.tick_params(labelsize=8, colors=fg)
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.grid(True, color=grid, alpha=0.22)


def plot_chan_detail(ax, x, closes, chan: dict, dark: bool = False,
                     dates=None) -> None:
    """放大弹窗：完整笔/中枢/分型，并标注最近结构与关键区间。"""
    plot_chan(ax, x, closes, chan, dark=dark, detail=True)
    fg = "#ECEFF1" if dark else "#263238"
    bg = "#263238" if dark else "#FFFFFF"
    pivots = chan.get("pivots", [])
    strokes = chan.get("strokes", [])

    if pivots:
        p = pivots[-1]
        if dates is not None and len(dates) > max(p["start"], p["end"]):
            _span = f"{str(dates[p['start']])[:10]} ~ {str(dates[p['end']])[:10]}"
        else:
            _span = f"{p['start']} ~ {p['end']}"
        lines = [
            f"最近中枢 : {p['zd']:.2f} ~ {p['zg']:.2f}",
            f"中枢跨度 : {_span}",
            f"重叠笔数 : {p['count']}",
        ]
        ax.text(0.012, 0.80, "\n".join(lines), transform=ax.transAxes,
                fontsize=10, va="top", ha="left", color=fg,
                linespacing=1.45,
                bbox=dict(boxstyle="round,pad=0.45", fc=bg,
                          ec="#FFB300", alpha=0.95), zorder=9)
    if strokes:
        s = strokes[-1]
        up = s["dir"] > 0
        ax.annotate(
            f"最新一笔 {'向上' if up else '向下'}\n"
            f"{s['p0']:.2f} → {s['p1']:.2f}",
            xy=(x[s["i1"]], s["p1"]), xytext=(12, 12),
            textcoords="offset points", fontsize=9,
            color="#D32F2F" if up else "#2E7D32",
            bbox=dict(boxstyle="round,pad=0.35", fc=bg,
                      ec="#EF9A9A" if up else "#A5D6A7", alpha=0.95),
            arrowprops=dict(arrowstyle="->",
                            color="#D32F2F" if up else "#2E7D32",
                            lw=0.9))