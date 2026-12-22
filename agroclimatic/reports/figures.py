"""Static charts (PNG) for reports, drawn with matplotlib in the app's chart style."""

from __future__ import annotations

import io
from collections.abc import Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE, INK, MUTED, GRID = "#0072B2", "#111827", "#4b5563", "#e5e7eb"  # Okabe–Ito blue
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=200)
    plt.close(fig)
    return buf.getvalue()


def bars(labels: Sequence[str], values: Sequence[float], ylabel: str, xlabel: str = "", se=None, letters=None) -> bytes:
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.bar(
        list(labels),
        list(values),
        color=BLUE,
        width=0.6,
        yerr=se,
        capsize=3 if se is not None else 0,
        error_kw={"elinewidth": 1, "ecolor": MUTED},
    )
    if letters:  # Tukey groups above each bar (and its error bar)
        tops = [v + (se[i] if se is not None else 0) for i, v in enumerate(values)]
        gap = 0.02 * max(tops)
        for i, (y, lt) in enumerate(zip(tops, letters, strict=True)):
            ax.text(i, y + gap, lt, ha="center", va="bottom", color=INK)
    ax.set_ylabel(ylabel)
    ax.set_xlabel(xlabel)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    if max((len(str(x)) for x in labels), default=0) > 10:  # long treatment names: slant them
        plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    return _png(fig)


def hbars(labels: Sequence[str], values: Sequence[float], xlabel: str) -> bytes:
    fig, ax = plt.subplots(figsize=(6.4, 0.45 * len(labels) + 0.9))
    ax.barh(list(labels)[::-1], list(values)[::-1], color=BLUE, height=0.6)
    for i, v in enumerate(list(values)[::-1]):
        ax.text(v, i, f" {v:.3g}", va="center", color=INK)
    ax.set_xlabel(xlabel)
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.set_xlim(0, max(values, default=1) * 1.15 or 1)
    return _png(fig)


def lines(x: Sequence, series: dict[str, Sequence[float]], ylabel: str, xlabel: str = "") -> bytes:
    colours = [BLUE, "#D55E00", "#009E73", "#E69F00"]  # Okabe–Ito
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for i, (name, ys) in enumerate(series.items()):
        ax.plot(list(x), list(ys), marker="o", markersize=4, linewidth=1.8, color=colours[i % 4], label=name)
    if len(series) > 1:
        ax.legend(frameon=False)
    ax.set_ylabel(ylabel)
    ax.set_xlabel(xlabel)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    values = [v for ys in series.values() for v in ys if v is not None]
    if values and min(values) >= 0:
        ax.set_ylim(bottom=0)  # amounts and percentages: a truncated axis would exaggerate changes
    return _png(fig)
