"""A report as a list of simple blocks, rendered to Word (render_docx) or PDF (render_pdf)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Heading:
    text: str
    level: int = 1


@dataclass
class Para:
    text: str
    small: bool = False


@dataclass
class Bullets:
    items: list[str]


@dataclass
class Table:
    columns: list[str]
    rows: list[list]
    caption: str = ""


@dataclass
class Figure:
    png: bytes
    caption: str = ""
    width_cm: float = 15.0


@dataclass
class Report:
    title: str
    subtitle: str = ""
    blocks: list = field(default_factory=list)

    def add(self, *blocks) -> Report:
        self.blocks.extend(blocks)
        return self


def cell(v) -> str:
    """Table cell text: numbers to 4 significant figures, missing values as an en dash."""
    if v is None or (isinstance(v, float) and v != v):
        return "–"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:,.1f}" if abs(v) >= 1000 else f"{v:.4g}"
    return str(v)
