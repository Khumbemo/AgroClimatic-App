"""
Plotly figures with the app's chart conventions: one y-axis per chart (two measures with
different units get two charts), fixed categorical hue order, thin marks, hover on every mark,
and colours stepped separately for the light and dark themes.
"""

from __future__ import annotations

from collections.abc import Sequence

import plotly.graph_objects as go
import streamlit as st

# Categorical slots in fixed order: the Okabe–Ito colour-blind-safe palette (Okabe & Ito 2008;
# Wong 2011, Nature Methods 8:441). On the dark theme the dark blue and black, which would vanish,
# are swapped for sky blue and light grey; the other hues are the same in both themes.
_SERIES = {
    "light": ["#0072B2", "#D55E00", "#009E73", "#E69F00", "#CC79A7", "#56B4E9", "#000000", "#F0E442"],
    "dark": ["#56B4E9", "#D55E00", "#009E73", "#E69F00", "#CC79A7", "#F0E442", "#D0D0D0", "#0072B2"],
}
# (text, axis labels and error bars, gridlines)
_INK = {"light": ("#111827", "#4b5563", "#e5e7eb"), "dark": ("#f3f4f6", "#9ca3af", "#374151")}


def mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


def series_color(i: int) -> str:
    return _SERIES[mode()][i % 8]


def _layout(fig: go.Figure, y_title: str, x_title: str = "", height: int = 300, legend: bool = False) -> go.Figure:
    primary, secondary, grid = _INK[mode()]
    fig.update_layout(
        height=height,
        margin=dict(l=64, r=16, t=16, b=56),
        showlegend=legend,
        hovermode="x unified",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=secondary, size=12),
        bargap=0.35,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(color=primary)),
    )
    fig.update_xaxes(
        title=x_title or None,
        showgrid=False,
        linecolor=secondary,
        ticks="outside",
        tickcolor=secondary,
        automargin=True,
    )
    fig.update_yaxes(
        title=y_title or None,
        gridcolor=grid,
        showline=True,
        linecolor=secondary,
        ticks="outside",
        tickcolor=secondary,
        zeroline=False,
        rangemode="tozero",
        automargin=True,
    )
    return fig


def bar(
    x: Sequence,
    y: Sequence[float],
    y_title: str,
    x_title: str = "",
    name: str = "",
    hover: str = "%{y}",
    color: int = 0,
) -> go.Figure:
    fig = go.Figure(
        go.Bar(
            x=list(x),
            y=list(y),
            name=name,
            marker=dict(color=series_color(color), cornerradius=0),
            hovertemplate=hover + "<extra></extra>",
        )
    )
    return _layout(fig, y_title, x_title)


def lines(
    x: Sequence,
    series: dict[str, Sequence[float]],
    y_title: str,
    x_title: str = "",
    hover_unit: str = "",
    height: int = 300,
) -> go.Figure:
    fig = go.Figure()
    for i, (name, ys) in enumerate(series.items()):
        fig.add_trace(
            go.Scatter(
                x=list(x),
                y=list(ys),
                name=name,
                mode="lines+markers",
                line=dict(color=series_color(i), width=2),
                marker=dict(size=8, line=dict(width=2, color="rgba(0,0,0,0)")),
                hovertemplate=f"{name}: %{{y:.2f}}{hover_unit}<extra></extra>",
            )
        )
    return _layout(fig, y_title, x_title, height, legend=len(series) > 1)


def means_with_se(
    levels: Sequence[str], means: Sequence[float], se: Sequence[float], letters: Sequence[str], y_title: str
) -> go.Figure:
    """Treatment means ± SE with compact letters above each bar."""
    fig = go.Figure(
        go.Bar(
            x=list(levels),
            y=list(means),
            marker=dict(color=series_color(0), cornerradius=0),
            error_y=dict(type="data", array=list(se), color=_INK[mode()][1], thickness=1.5, width=4),
            text=list(letters),
            textposition="outside",
            cliponaxis=False,
            textfont=dict(color=_INK[mode()][0]),
            customdata=list(zip(se, letters, strict=True)),
            hovertemplate="%{x}<br>mean %{y:.3g} ± %{customdata[0]:.2g} SE<br>group %{customdata[1]}<extra></extra>",
        )
    )
    fig = _layout(fig, y_title, height=320)
    fig.update_layout(hovermode="closest")
    return fig


def scatter(
    x: Sequence[float],
    y: Sequence[float],
    x_title: str,
    y_title: str,
    ref_line: tuple | None = None,
    zero_line: bool = False,
) -> go.Figure:
    fig = go.Figure(
        go.Scatter(
            x=list(x),
            y=list(y),
            mode="markers",
            marker=dict(size=8, color=series_color(0), line=dict(width=1, color="white")),
            hovertemplate=f"{x_title}: %{{x:.3g}}<br>{y_title}: %{{y:.3g}}<extra></extra>",
        )
    )
    grid = _INK[mode()][1]
    if ref_line:
        (x0, y0), (x1, y1) = ref_line
        fig.add_shape(type="line", x0=x0, y0=y0, x1=x1, y1=y1, line=dict(color=grid, width=1, dash="dot"))
    if zero_line:
        fig.add_hline(y=0, line=dict(color=grid, width=1, dash="dot"))
    fig = _layout(fig, y_title, x_title, height=280)
    fig.update_layout(hovermode="closest")
    fig.update_yaxes(rangemode="normal")
    fig.update_xaxes(zeroline=False)
    return fig


def show(fig: go.Figure, key: str | None = None) -> None:
    st.plotly_chart(
        fig,
        theme=None,
        key=key,
        config={"displayModeBar": False},  # on touch screens the bar would sit over the chart
    )


def hbar(labels: Sequence[str], values: Sequence[float], x_title: str, hover: str = "%{x}") -> go.Figure:
    """Horizontal bars, largest first (labels read left to right)."""
    fig = go.Figure(
        go.Bar(
            y=list(labels),
            x=list(values),
            orientation="h",
            marker=dict(color=series_color(0), cornerradius=0),
            text=[f"{v:g}" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: " + hover + "<extra></extra>",
        )
    )
    fig = _layout(fig, "", height=max(160, 44 * len(labels) + 40))
    fig.update_layout(hovermode="closest")
    top = max(values, default=0)
    # 15 % headroom so the value label after the longest bar is not cut off on narrow screens
    fig.update_xaxes(title=x_title, range=[0, top * 1.15 if top > 0 else 1], gridcolor=_INK[mode()][2], showgrid=True)
    fig.update_yaxes(autorange="reversed", showgrid=False, title=None)
    return fig


def site_map(units: Sequence[dict], width: float, length: float, height: int = 460) -> go.Figure:
    """Survey layout to scale: quadrats as squares, points as dots, transect lines; hover shows the unit."""
    primary, secondary, grid = _INK[mode()]
    fig = go.Figure()
    fig.add_shape(type="rect", x0=0, y0=0, x1=width, y1=length, line=dict(color=secondary, width=1.5))
    # All quadrats go in one filled trace (outlines separated by gaps) and all lines in another, so
    # drawing time grows linearly with the number of units; one Plotly shape per quadrat grows
    # quadratically (about 90 s for 1,000 quadrats). Nested quadrats share a corner, so the smaller
    # ones show inside the larger.
    qx: list[float | None] = []
    qy: list[float | None] = []
    for u in (u for u in units if u["kind"] == "quadrat"):
        x0, y0, x1, y1 = u["x"], u["y"], u["x"] + u["w"], u["y"] + u["h"]
        qx += [x0, x1, x1, x0, x0, None]
        qy += [y0, y0, y1, y1, y0, None]
    if qx:
        fig.add_trace(
            go.Scatter(
                x=qx,
                y=qy,
                mode="lines",
                fill="toself",
                fillcolor=series_color(0),
                opacity=0.4,
                line=dict(color=series_color(0), width=1),
                hoverinfo="skip",
            )
        )
    lx: list[float | None] = []
    ly: list[float | None] = []
    for u in (u for u in units if u["kind"] == "line"):
        lx += [u["x"], u["x"], None]
        ly += [u["y"], u["y"] + u["h"], None]
    if lx:
        fig.add_trace(go.Scatter(x=lx, y=ly, mode="lines", line=dict(color=series_color(0), width=2), hoverinfo="skip"))
    hover = [u for u in units if u["kind"] != "line"] + [u for u in units if u["kind"] == "line"]
    fig.add_trace(
        go.Scatter(
            x=[u["x"] + u["w"] / 2 for u in hover],
            y=[u["y"] + (u["h"] / 2 if u["kind"] != "line" else 0) for u in hover],
            mode="markers",
            marker=dict(
                size=[8 if u["kind"] == "point" else 6 for u in hover],
                color=series_color(0),
                opacity=[1 if u["kind"] == "point" else 0 for u in hover],
            ),
            text=[u["id"] for u in hover],
            customdata=[[u["x"], u["y"], u["w"]] for u in hover],
            hovertemplate="%{text}<br>x %{customdata[0]:.1f} m, y %{customdata[1]:.1f} m<extra></extra>",
        )
    )
    fig = _layout(fig, "Length (m)", "Width (m)", height=height)
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(
        range=[-0.02 * width, 1.02 * width], showgrid=True, gridcolor=grid, zeroline=False, constrain="domain"
    )
    fig.update_yaxes(
        range=[-0.02 * length, 1.02 * length], scaleanchor="x", scaleratio=1, zeroline=False, rangemode="normal"
    )
    return fig
