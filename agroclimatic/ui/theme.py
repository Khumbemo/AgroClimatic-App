"""
Colour themes, the logo and the background chart.

Each theme is a colour family with a light and a dark variant; whether the light or the dark one
shows follows the device setting or the Light / Dark choice in Settings → Appearance, so chart ink and gridlines (charts.py)
always match the background. The chosen theme is remembered in a cookie in this browser.

Streamlit applies one theme from `.streamlit/config.toml` to every visitor. To let each browser
have its own, the theme colours sent to the browser at the start of each run are replaced for that
session (`_install`). If a future Streamlit release changes that internal step, the app keeps working
with the default theme and the Settings page says theme choice is unavailable.

Background: a psychrometric chart (actual vapour pressure against air temperature) with relative
humidity curves e = RH · eₛ(T), eₛ from the Tetens equation used for VPD throughout the app, and the
0.8–1.2 kPa vapour pressure deficit band commonly recommended for seedling growth. It is drawn
at the right end of each page header on screens at least 1000 px wide.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass

import streamlit as st

from agroclimatic.science.calculations import saturation_vapour_pressure

COOKIE = "agroclimatic_theme"


@dataclass(frozen=True)
class Palette:
    primary: str
    background: str
    secondary: str
    text: str
    border: str


@dataclass(frozen=True)
class Theme:
    name: str
    about: str
    light: Palette
    dark: Palette


THEMES: dict[str, Theme] = {
    t.name: t
    for t in (
        Theme(
            "Slate",
            "Neutral grey with a restrained blue accent (default).",
            Palette("#1e4d72", "#ffffff", "#f3f5f7", "#1b2330", "#d0d5dc"),
            Palette("#7fb3e0", "#111418", "#1a1f26", "#e4e7eb", "#2e353f"),
        ),
        Theme(
            "Forest",
            "Muted greens, for nursery and field work.",
            Palette("#2f6b3f", "#f2f7f0", "#e2ebdf", "#17231b", "#c2d0bf"),
            Palette("#8cc79c", "#0f1612", "#18221c", "#e3ebe5", "#2b3a30"),
        ),
        Theme(
            "Herbarium",
            "Warm paper tones with a sepia accent, like a specimen sheet.",
            Palette("#7a4b1e", "#f8f1e3", "#eee3cb", "#2a2418", "#d5c7a8"),
            Palette("#d9a86c", "#17140f", "#221e17", "#ece5d6", "#3a3326"),
        ),
        Theme(
            "Hydrology",
            "Cool blue-green, for irrigation and climate work.",
            Palette("#00616b", "#eff6f7", "#dce9eb", "#132326", "#bacfd2"),
            Palette("#6cc5cc", "#0d1517", "#162123", "#e0ecee", "#28393c"),
        ),
        Theme(
            "High contrast",
            "Black and white with strong borders, for bright light or low vision.",
            Palette("#003d99", "#ffffff", "#f0f0f0", "#000000", "#6b6b6b"),
            Palette("#9cc8ff", "#000000", "#141414", "#ffffff", "#8a8a8a"),
        ),
    )
}
DEFAULT = "Slate"
MODES = {"device": "Match device", "light": "Light", "dark": "Dark"}

# (theme name, mode) chosen for each browser session, read when Streamlit starts each run of it.
_CHOSEN: dict[str, tuple[str, str]] = {}


def _fill(section, p: Palette) -> None:
    section.primary_color = p.primary
    section.link_color = p.primary
    section.background_color = p.background
    section.secondary_background_color = p.secondary
    section.dataframe_header_background_color = p.secondary
    section.text_color = p.text
    section.border_color = p.border
    section.dataframe_border_color = p.border


def _install() -> bool:
    """Replace the theme colours sent at the start of each run, per session. True when active."""
    try:
        from streamlit.runtime.app_session import AppSession
    except ImportError:
        return False
    if getattr(AppSession, "_agroclimatic_theme", False):
        return True
    original = getattr(AppSession, "_create_new_session_message", None)
    if original is None:
        return False

    def with_theme(self, *args, **kwargs):
        msg = original(self, *args, **kwargs)
        choice = _CHOSEN.get(getattr(self, "id", ""))
        if choice is not None:
            theme, forced = THEMES.get(choice[0], THEMES[DEFAULT]), choice[1]
            # The browser shows the light or dark slot by the device setting; a forced mode puts the
            # same variant in both slots.
            light = theme.dark if forced == "dark" else theme.light
            dark = theme.light if forced == "light" else theme.dark
            try:
                custom = msg.new_session.custom_theme
                _fill(custom.light, light)
                _fill(custom.dark, dark)
            except Exception:  # unknown message layout: keep the default theme
                pass
        return msg

    AppSession._create_new_session_message = with_theme
    AppSession._agroclimatic_theme = True
    return True


def _session_id() -> str | None:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        ctx = get_script_run_ctx()
        return ctx.session_id if ctx else None
    except Exception:
        return None


def preferences() -> tuple[str, bool, str]:
    """(theme name, header chart on, mode: device / light / dark) for this browser."""
    if "_theme" not in st.session_state:
        name, background, mode_ = DEFAULT, True, "device"
        try:
            raw = st.context.cookies.get(COOKIE)
        except Exception:
            raw = None
        if isinstance(raw, str):
            m = re.fullmatch(r"([A-Za-z ]{1,40})\|([01])(?:\|(device|light|dark))?", raw)
            if m and m.group(1) in THEMES:
                name, background, mode_ = m.group(1), m.group(2) == "1", m.group(3) or "device"
        st.session_state["_theme"] = (name, background, mode_)
    return st.session_state["_theme"]


def available() -> bool:
    return bool(st.session_state.get("_theme_available"))


def choose(name: str, background: bool, mode_: str = "device") -> None:
    """Remember a choice in this browser and apply it."""
    if name not in THEMES or mode_ not in MODES:
        return
    st.session_state["_theme"] = (name, background, mode_)
    st.session_state["_theme_cookie"] = f"{name}|{int(background)}|{mode_}"
    st.rerun()


def mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


def palette() -> Palette:
    """The colours this session is showing now (the default until the chosen theme has been sent)."""
    name, forced = _CHOSEN.get(_session_id() or "", (DEFAULT, "device"))
    theme = THEMES.get(name, THEMES[DEFAULT])
    shown = forced if forced != "device" else mode()
    return theme.dark if shown == "dark" else theme.light


def sync() -> None:
    """
    Call after st.navigation() and before the page runs. If this session's colours differ from the
    chosen theme, rerun once: the colours are sent at the start of a run. (A rerun before
    st.navigation() would lose the page that was asked for.)
    """
    name, _, mode_ = preferences()
    sid = _session_id()
    if not (sid and available()):
        st.session_state.pop("_theme_cookie", None)
        return
    wanted = None if (name, mode_) == (DEFAULT, "device") else (name, mode_)
    if _CHOSEN.get(sid) != wanted:
        if wanted is None:
            _CHOSEN.pop(sid, None)
        else:
            _CHOSEN[sid] = wanted
            while len(_CHOSEN) > 20_000:  # sessions that ended: drop the oldest entries
                _CHOSEN.pop(next(iter(_CHOSEN)))
        st.rerun()
    st.session_state.pop("_theme_cookie", None)  # this run keeps the cookie element, so it is written


def apply() -> None:
    """Call once per run, before any page content: logo, background chart and the theme cookie."""
    st.session_state["_theme_available"] = _install()
    _, background, _ = preferences()
    # Kept until a run finishes without the theme rerun (sync), which would discard this element.
    cookie = st.session_state.get("_theme_cookie")
    if cookie:
        st.html(
            f"""<script>
document.cookie = {json.dumps(COOKIE)} + "=" + {json.dumps(cookie)} + "; Max-Age=31536000; Path=/; SameSite=Strict"
  + (location.protocol === "https:" ? "; Secure" : "");
</script>""",
            unsafe_allow_javascript=True,
        )
    p = palette()
    st.logo(wordmark(p), icon_image=icon(p), size="large")
    if background:
        uri = "data:image/svg+xml;base64," + base64.b64encode(header_svg(p.text, p.primary).encode()).decode()
        st.html(
            f"""<style>
@media (min-width: 1000px) {{
  /* at the right end of the page header, like a letterhead */
  .st-key-page-header {{
    position: relative;
    min-height: 11rem;
    justify-content: center;
    padding-right: 230px;
    background-image: url("{uri}");
    background-repeat: no-repeat;
    background-position: right 0 top 0.4rem;
    background-size: auto 130px;
  }}
  .st-key-page-header::after {{
    content: "Psychrometric chart · RH 10–100 % · VPD 0.8–1.2 kPa band";
    position: absolute;
    right: 0;
    bottom: 0.45rem;
    width: 165px;
    text-align: center;
    font-size: 0.68rem;
    line-height: 1.2;
    color: {p.text};
    opacity: 0.6;
  }}
}}
</style>"""
        )


# ---------------------------------------------------------------------------
# Logo: a growth curve rising from the soil line into a seedling's two seed leaves, inside a
# circle like a sample plot.
# ---------------------------------------------------------------------------
def _mark(color: str) -> str:
    import math

    def stem(x: float) -> float:  # logistic growth curve
        return 25 - 13 / (1 + math.exp(-(x - 14.5) / 1.8))

    curve = "M" + " L".join(f"{7 + i * 0.5:.2f} {stem(7 + i * 0.5):.2f}" for i in range(27))
    ex, ey = 20.0, stem(20.0)
    k = 1.25  # leaf size

    def leaf(sign: int) -> str:
        # sign −1: leaf to the upper left, +1: to the upper right
        c = (
            [(-2.2, -0.4), (-4.6, -2.4), (-5.2, -5.4), (-2.4, -5.0), (-0.6, -2.8)]
            if sign < 0
            else [(0.6, -2.8), (2.6, -4.6), (5.4, -4.8), (5.0, -2.0), (2.6, -0.2)]
        )
        q = [(ex + dx * k, ey + dy * k) for dx, dy in c]
        return (
            f'<path d="M{ex:.2f} {ey:.2f} C{q[0][0]:.2f} {q[0][1]:.2f} {q[1][0]:.2f} {q[1][1]:.2f} {q[2][0]:.2f} '
            f'{q[2][1]:.2f} C{q[3][0]:.2f} {q[3][1]:.2f} {q[4][0]:.2f} {q[4][1]:.2f} {ex:.2f} {ey:.2f} Z" fill="{color}"/>'
        )

    return (
        f'<circle cx="16" cy="16" r="14.6" fill="none" stroke="{color}" stroke-width="1.5"/>'
        f'<line x1="5.5" y1="25" x2="26.5" y2="25" stroke="{color}" stroke-width="1.2" stroke-linecap="round" '
        'opacity="0.55"/>'
        f'<path d="{curve}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
        + leaf(-1)
        + leaf(1)
    )


def icon(p: Palette) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">{_mark(p.primary)}</svg>'
    )


def wordmark(p: Palette) -> str:
    font = "Source Sans Pro, Segoe UI, Helvetica, Arial, sans-serif"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="190" height="36" viewBox="0 0 190 36" role="img" '
        f'aria-label="AgroClimatic"><g transform="translate(0 2)">{_mark(p.primary)}</g>'
        f'<text x="40" y="24.5" font-family="{font}" font-size="19" font-weight="600" fill="{p.text}">Agro'
        f'<tspan font-weight="400" fill="{p.primary}">Climatic</tspan></text></svg>'
    )


# ---------------------------------------------------------------------------
# Background: psychrometric chart
# ---------------------------------------------------------------------------
T_MIN, T_MAX, E_MAX = 0.0, 40.0, 7.5  # °C, °C, kPa
W, H, L, R, TOP, B = 600, 440, 52, 64, 16, 44


def _xy(t: float, e: float) -> tuple[float, float]:
    x = L + (t - T_MIN) / (T_MAX - T_MIN) * (W - L - R)
    y = TOP + (1 - e / E_MAX) * (H - TOP - B)
    return x, y


def _path(points: list[tuple[float, float]]) -> str:
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points)


def psychrometric_svg(ink: str, accent: str) -> str:
    """The background chart; every curve is computed, nothing is drawn by hand."""
    temps = [T_MIN + i * 0.5 for i in range(int((T_MAX - T_MIN) / 0.5) + 1)]
    font = "Source Sans Pro, Segoe UI, Helvetica, Arial, sans-serif"
    parts = []
    # VPD 0.8–1.2 kPa band: between e = eₛ − 1.2 and e = eₛ − 0.8, where those are positive
    upper = [(t, saturation_vapour_pressure(t) - 0.8) for t in temps]
    lower = [(t, saturation_vapour_pressure(t) - 1.2) for t in temps]
    band = [(t, e) for t, e in upper if e > 0]
    start = band[0][0] if band else T_MAX
    low = [(t, max(e, 0.0)) for t, e in lower if t >= start]
    if band:
        poly = [_xy(t, e) for t, e in band] + [_xy(t, e) for t, e in reversed(low)]
        parts.append(f'<path d="{_path(poly)} Z" fill="{accent}" fill-opacity="0.07"/>')
        # label just below the band, rotated to the band's slope on screen
        import math

        t0 = 30.0
        (ax, ay), (bx, by) = (
            _xy(t0, saturation_vapour_pressure(t0) - 1.2),
            _xy(t0 + 1, saturation_vapour_pressure(t0 + 1) - 1.2),
        )
        angle = math.degrees(math.atan2(by - ay, bx - ax))
        tx, ty = ax + 6, ay + 14
        parts.append(
            f'<text x="{tx:.1f}" y="{ty:.1f}" font-size="11" fill="{accent}" fill-opacity="0.36" '
            f'transform="rotate({angle:.1f} {tx:.1f} {ty:.1f})">VPD 0.8–1.2 kPa</text>'
        )
    # grid and axes
    for t in range(0, 41, 10):
        x, y0 = _xy(t, 0)
        _, y1 = _xy(t, E_MAX)
        parts.append(
            f'<line x1="{x:.1f}" y1="{y0:.1f}" x2="{x:.1f}" y2="{y1:.1f}" stroke="{ink}" stroke-opacity="0.05"/>'
        )
        parts.append(
            f'<text x="{x:.1f}" y="{y0 + 16:.1f}" text-anchor="middle" font-size="11" fill="{ink}" fill-opacity="0.15">{t}</text>'
        )
    for e in range(0, 8):
        x0, y = _xy(T_MIN, e)
        x1, _ = _xy(T_MAX, e)
        parts.append(
            f'<line x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}" stroke="{ink}" stroke-opacity="0.05"/>'
        )
        parts.append(
            f'<text x="{x0 - 8:.1f}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="{ink}" fill-opacity="0.15">{e}</text>'
        )
    x0, y0 = _xy(T_MIN, 0)
    x1, y1 = _xy(T_MAX, E_MAX)
    parts.append(
        f'<path d="M{x0:.1f} {y1:.1f} L{x0:.1f} {y0:.1f} L{x1:.1f} {y0:.1f}" fill="none" stroke="{ink}" stroke-opacity="0.18"/>'
    )
    parts.append(
        f'<text x="{(x0 + x1) / 2:.1f}" y="{y0 + 34:.1f}" text-anchor="middle" font-size="11" fill="{ink}" '
        'fill-opacity="0.17">Air temperature (°C)</text>'
    )
    parts.append(
        f'<text x="14" y="{(y0 + y1) / 2:.1f}" text-anchor="middle" font-size="11" fill="{ink}" fill-opacity="0.17" '
        f'transform="rotate(-90 14 {(y0 + y1) / 2:.1f})">Vapour pressure (kPa)</text>'
    )
    # relative humidity curves e = RH · eₛ(T)
    for rh in range(10, 101, 10):
        pts = [(t, rh / 100 * saturation_vapour_pressure(t)) for t in temps]
        pts = [(t, e) for t, e in pts if e <= E_MAX]
        width, opacity = (1.4, 0.28) if rh == 100 else (0.9, 0.14)
        parts.append(
            f'<path d="{_path([_xy(t, e) for t, e in pts])}" fill="none" stroke="{ink}" '
            f'stroke-width="{width}" stroke-opacity="{opacity}"/>'
        )
        t_end, e_end = pts[-1]
        lx, ly = _xy(t_end, e_end)
        if t_end >= T_MAX - 0.01:
            parts.append(
                f'<text x="{lx + 5:.1f}" y="{ly + 4:.1f}" font-size="10" fill="{ink}" fill-opacity="0.17">{rh} %</text>'
            )
        else:
            parts.append(
                f'<text x="{lx:.1f}" y="{ly - 6:.1f}" text-anchor="middle" font-size="10" fill="{ink}" '
                f'fill-opacity="0.17">{rh} % RH</text>'
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="{font}">{"".join(parts)}</svg>'
    )


def header_svg(ink: str, accent: str) -> str:
    """
    The chart for the page header (about 140 px tall). Text inside the image would be unreadably small
    there, so the axes are unlabelled and a caption is shown under it instead (see apply). Curves are
    computed exactly as in psychrometric_svg: e = RH · eₛ(T) for RH 10–100 %, and the band between
    e = eₛ − 1.2 and e = eₛ − 0.8 kPa.
    """
    temps = [T_MIN + i * 0.5 for i in range(int((T_MAX - T_MIN) / 0.5) + 1)]
    parts = []
    for t in range(0, 41, 10):  # light grid every 10 °C and 1 kPa
        (x, y0), (_, y1) = _xy(t, 0), _xy(t, E_MAX)
        parts.append(
            f'<line x1="{x:.1f}" y1="{y0:.1f}" x2="{x:.1f}" y2="{y1:.1f}" stroke="{ink}" stroke-opacity="0.12" stroke-width="2"/>'
        )
    for e in range(0, 8):
        (x0, y), (x1, _) = _xy(T_MIN, e), _xy(T_MAX, e)
        parts.append(
            f'<line x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}" stroke="{ink}" stroke-opacity="0.12" stroke-width="2"/>'
        )
    upper = [(t, saturation_vapour_pressure(t) - 0.8) for t in temps]
    lower = [(t, saturation_vapour_pressure(t) - 1.2) for t in temps]
    band = [(t, e) for t, e in upper if e > 0]
    low = [(t, max(e, 0.0)) for t, e in lower if t >= band[0][0]]
    poly = [_xy(t, e) for t, e in band] + [_xy(t, e) for t, e in reversed(low)]
    parts.append(f'<path d="{_path(poly)} Z" fill="{accent}" fill-opacity="0.28"/>')
    for rh in range(10, 101, 10):
        pts = [(t, rh / 100 * saturation_vapour_pressure(t)) for t in temps]
        pts = [(t, e) for t, e in pts if e <= E_MAX]
        width, opacity = (6, 0.95) if rh == 100 else (3, 0.5)
        parts.append(
            f'<path d="{_path([_xy(t, e) for t, e in pts])}" fill="none" stroke="{accent}" '
            f'stroke-width="{width}" stroke-opacity="{opacity}" stroke-linecap="round"/>'
        )
    x0, y0 = _xy(T_MIN, 0)
    x1, y1 = _xy(T_MAX, E_MAX)
    parts.append(
        f'<path d="M{x0:.1f} {y1:.1f} L{x0:.1f} {y0:.1f} L{x1:.1f} {y0:.1f}" fill="none" stroke="{ink}" '
        'stroke-opacity="0.55" stroke-width="4"/>'
    )
    x, y, w, h = L - 4, TOP - 4, W - L - R + 8, H - TOP - B + 8
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{x} {y} {w} {h}">'
        + "".join(parts)
        + "</svg>"
    )
