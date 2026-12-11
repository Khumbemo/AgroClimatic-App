"""
Variance-stabilising transformations for trial data (Gomez & Gomez 1984, ch. 7) and their
back-transformations, so analyses run on the transformed scale and means are reported on both.
"""

from __future__ import annotations

import math

TRANSFORMS = {
    "none": "None",
    "log10": "log₁₀(x) — positive data with spread growing with the mean",
    "log10p1": "log₁₀(x + 1) — counts that include zeros",
    "sqrt": "√(x + 0.5) — small counts",
    "arcsine": "arcsin √(p), p = % / 100 — percentages and proportions (degrees)",
}


class TransformError(ValueError):
    pass


def forward(name: str, x: float) -> float:
    if name == "none":
        return x
    if name == "log10":
        if x <= 0:
            raise TransformError("log₁₀(x) needs all values above zero; use log₁₀(x + 1) for data with zeros.")
        return math.log10(x)
    if name == "log10p1":
        if x <= -1:
            raise TransformError("log₁₀(x + 1) needs values above −1.")
        return math.log10(x + 1)
    if name == "sqrt":
        if x < -0.5:
            raise TransformError("√(x + 0.5) needs values of at least −0.5.")
        return math.sqrt(x + 0.5)
    if name == "arcsine":
        if not 0 <= x <= 100:
            raise TransformError("The arcsine transformation needs percentages between 0 and 100.")
        return math.degrees(math.asin(math.sqrt(x / 100)))
    raise TransformError(f"Unknown transformation: {name}")


def back(name: str, y: float) -> float:
    """Back-transformed value (for means this is a median-like estimate, not the arithmetic mean)."""
    if name == "none":
        return y
    if name == "log10":
        return 10**y
    if name == "log10p1":
        return 10**y - 1
    if name == "sqrt":
        return y * y - 0.5
    if name == "arcsine":
        return math.sin(math.radians(y)) ** 2 * 100
    raise TransformError(f"Unknown transformation: {name}")
