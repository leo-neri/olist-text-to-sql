"""Renders the chart the agent suggested, from the result of its final SQL."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def render(result: dict, chart: dict, path: str | Path) -> Path | None:
    if chart.get("type") not in ("bar", "line"):
        return None
    cols = result["columns"]
    if chart["x"] not in cols or chart["y"] not in cols:
        return None
    xi, yi = cols.index(chart["x"]), cols.index(chart["y"])
    xv = [r[xi] for r in result["rows"]]
    if xv and all(hasattr(v, "day") and v.day == 1 for v in xv):
        xs = [v.strftime("%Y-%m") for v in xv]  # monthly series
    else:
        xs = [str(v)[:10] if hasattr(v, "year") else str(v) for v in xv]
    ys = [float(r[yi] or 0) for r in result["rows"]]

    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    color = "#2a6fdb"
    if chart["type"] == "bar":
        ax.bar(xs, ys, color=color)
    else:
        ax.plot(xs, ys, color=color, linewidth=2, marker="o", markersize=3)
    ax.set_title(chart["title"], loc="left", fontsize=12)
    ax.set_xlabel(chart["x"])
    ax.set_ylabel(chart["y"])
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"
                                                                 if abs(v) >= 100 else f"{v:g}"))
    plt.setp(ax.get_xticklabels(), rotation=45 if len(xs) > 6 else 0, ha="right" if len(xs) > 6 else "center")
    fig.tight_layout()
    path = Path(path)
    fig.savefig(path)
    plt.close(fig)
    return path
