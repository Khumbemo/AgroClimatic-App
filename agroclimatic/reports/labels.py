"""
Printable labels with QR codes: one per plot of an experiment or one per batch.

A4 sheet of 24 labels, 3 × 8 of 70 × 37.1 mm (a common self-adhesive label format). The QR code
holds only identifiers ("AgroClimatic plot <experiment id> <plot>"), never treatment names, so
labels of blind trials stay blind when scanned.
"""

from __future__ import annotations

import io

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from ..science.trial_records import plots_of
from .render import _FONT, _register_fonts

COLS, ROWS = 3, 8
W, H = A4[0] / COLS, A4[1] / ROWS


def _qr(c: canvas.Canvas, text: str, x: float, y: float, size: float) -> None:
    w = QrCodeWidget(text)
    x0, y0, x1, y1 = w.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


def _fit(c: canvas.Canvas, text: str, font: str, size: float, width: float) -> str:
    while text and c.stringWidth(text, font, size) > width:
        text = text[:-2] + "…" if len(text) > 2 else ""
    return text


def _sheet(labels: list[tuple[str, list[str], str]]) -> bytes:
    """labels: (heading, lines, qr text)."""
    _register_fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i, (head, lines, code) in enumerate(labels):
        if i and i % (COLS * ROWS) == 0:
            c.showPage()
        k = i % (COLS * ROWS)
        x, y = (k % COLS) * W, A4[1] - (k // COLS + 1) * H
        qr = H - 8 * mm
        _qr(c, code, x + 3 * mm, y + 4 * mm, qr)
        tx, tw = x + qr + 6 * mm, W - qr - 9 * mm
        c.setFont(_FONT + "-Bold", 11)
        c.drawString(tx, y + H - 9 * mm, _fit(c, head, _FONT + "-Bold", 11, tw))
        c.setFont(_FONT, 7.5)
        for j, line in enumerate(lines[:4]):
            c.drawString(tx, y + H - 14.5 * mm - j * 4.2 * mm, _fit(c, line, _FONT, 7.5, tw))
    c.save()
    return buf.getvalue()


def plot_label_texts(exp: dict, show_treatments: bool) -> list[tuple[str, list[str], str]]:
    """(heading, lines, QR text) per plot; blind trials get codes unless `show_treatments`."""
    blind = exp.get("blindMode") and not show_treatments
    out = []
    for p in plots_of(exp):
        where = f"Row {p['row']} · Col {p['col']}" if p.get("row") else f"Block {p['block']} · position {p['position']}"
        trt = p["code"] if blind else p["treatment"]
        sub = (p.get("subCode") if blind else p.get("subTreatment")) or ""
        out.append(
            (
                f"Plot {p['plotNo']}",
                [exp["name"], where, trt + (f" · {sub}" if sub else "")],
                f"AgroClimatic plot {exp['id']} {p['plotNo']}",
            )
        )
    return out


def plot_labels(exp: dict, show_treatments: bool) -> bytes:
    """One label per plot, as an A4 PDF."""
    return _sheet(plot_label_texts(exp, show_treatments))


def batch_labels(batches: list[dict], species: dict[str, str]) -> bytes:
    """One label per batch: number, species, sowing date, bed/tray."""
    return _sheet(
        [
            (
                b["batchNumber"],
                [
                    species.get(b.get("speciesId"), ""),
                    f"Sown {b.get('sowingDate') or '—'}",
                    f"Bed/tray {b.get('bedTrayNumber') or '—'}",
                ],
                f"AgroClimatic batch {b['id']}",
            )
            for b in batches
        ]
    )
