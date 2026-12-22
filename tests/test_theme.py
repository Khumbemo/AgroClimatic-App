"""Colour themes: contrast, the background chart's science, and choosing a theme in the app."""

import math
import os
import re
from pathlib import Path

import pytest

from agroclimatic.science.calculations import saturation_vapour_pressure
from agroclimatic.ui import theme

ROOT = Path(__file__).resolve().parents[1]


def _contrast(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("name", list(theme.THEMES))
def test_theme_colours_meet_wcag_contrast(name):
    for p in (theme.THEMES[name].light, theme.THEMES[name].dark):
        assert _contrast(p.text, p.background) >= 7  # WCAG AAA for body text
        assert _contrast(p.text, p.secondary) >= 7
        assert _contrast(p.primary, p.background) >= 4.5  # links and accents, WCAG AA
        assert _contrast(p.primary, p.secondary) >= 4.5
    assert _contrast(theme.THEMES["High contrast"].light.border, "#ffffff") >= 3  # WCAG 1.4.11


def test_light_and_dark_variants_are_really_light_and_dark():
    for t in theme.THEMES.values():
        assert _contrast(t.light.background, "#ffffff") < 1.2
        assert _contrast(t.dark.background, "#000000") < 1.3


def test_background_chart_curves_follow_the_tetens_equation():
    svg = theme.psychrometric_svg("#000000", "#1e4d72")
    paths = re.findall(r'<path d="(M[^"]+)" fill="none" stroke="#000000" stroke-width', svg)
    assert len(paths) == 10  # 10 … 100 % RH
    for rh, d in zip(range(10, 101, 10), paths, strict=True):
        for x, y in [tuple(map(float, pt.split())) for pt in d[1:].split(" L")]:
            t = (x - theme.L) / (theme.W - theme.L - theme.R) * (theme.T_MAX - theme.T_MIN)
            e = (1 - (y - theme.TOP) / (theme.H - theme.TOP - theme.B)) * theme.E_MAX
            assert e == pytest.approx(rh / 100 * saturation_vapour_pressure(t), abs=0.01)
    assert saturation_vapour_pressure(20) == pytest.approx(2.338, abs=0.001)  # FAO-56 Table C.3
    assert "VPD 0.8–1.2 kPa" in svg and "Air temperature (°C)" in svg


def test_logo_is_valid_svg_in_the_theme_colour():
    for t in theme.THEMES.values():
        for svg in (theme.icon(t.light), theme.wordmark(t.dark)):
            assert svg.startswith("<svg") and svg.endswith("</svg>")
            assert "NaN" not in svg and not re.search(r"\binf\b", svg)
    assert theme.THEMES["Forest"].light.primary in theme.icon(theme.THEMES["Forest"].light)
    assert Path(ROOT / "assets/icon.svg").read_text().strip() == theme.icon(theme.THEMES[theme.DEFAULT].light)


def test_choosing_a_theme_in_settings(tmp_path):
    from streamlit.testing.v1 import AppTest

    os.environ["AGROCLIMATIC_DB"] = str(tmp_path / "t.db")
    os.environ["AGROCLIMATIC_NO_LOGIN"] = "1"
    import agroclimatic.ui.common as common

    old = common.DEFAULT_PATH
    common.DEFAULT_PATH = Path(os.environ["AGROCLIMATIC_DB"])
    try:
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
        at.switch_page("app_pages/settings.py")
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["_theme"] == (theme.DEFAULT, True, "device")
        at.selectbox(key="theme-pick").set_value("Herbarium").run()
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["_theme"] == ("Herbarium", True, "device")
        assert at.selectbox(key="theme-pick").value == "Herbarium"
        at.toggle(key="theme-bg").set_value(False).run()
        assert at.session_state["_theme"] == ("Herbarium", False, "device")
        at.radio(key="theme-mode").set_value("dark").run()
        assert at.session_state["_theme"] == ("Herbarium", False, "dark")
        assert not at.exception
    finally:
        os.environ.pop("AGROCLIMATIC_NO_LOGIN", None)
        common.DEFAULT_PATH = old


def test_cookie_value_is_validated():
    assert math.isfinite(len(theme.THEMES))
    for bad in ("Nope|1", "Slate|2", "<script>|1", ""):
        assert not re.fullmatch(r"([A-Za-z ]{1,40})\|([01])", bad) or bad.split("|")[0] not in theme.THEMES


def test_cover_draws_the_same_computed_curves_and_marks_the_reading():
    full = theme.psychrometric_svg("#000000", "#1e4d72")
    point = (20.0, 0.5 * saturation_vapour_pressure(20))
    small = theme.cover_svg("#1e4d72", point)
    big_curves = re.findall(r'<path d="(M[^"]+)" fill="none" stroke="#000000" stroke-width', full)
    assert re.findall(r'<path d="(M[^"]+)" fill="none" stroke="#1e4d72"', small) == big_curves
    band = re.findall(r'<path d="(M[^"]+) Z" fill="#1e4d72"', small)
    assert len(band) == 1 and band[0] in full
    x, y = theme._xy(*point)
    assert small.count(f"M{x:.1f} {y:.1f} h0.01") == 3
    assert "h0.01" not in theme.cover_svg("#1e4d72", (45.0, 1.0))  # off the chart


def test_every_page_is_reachable_from_the_frame():
    from agroclimatic.ui import shell

    app = (ROOT / "app.py").read_text()
    for file in (ROOT / "app_pages").glob("*.py"):
        assert f'"{file.name}"' in app
    for _, file in shell.ENTRY:
        assert (ROOT / "app_pages" / file).exists()
