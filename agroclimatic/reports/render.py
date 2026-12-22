"""Render a Report to Word (.docx) or PDF."""

from __future__ import annotations

import io
import os
from datetime import date
from xml.sax.saxutils import escape

import matplotlib
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, TableStyle
from reportlab.platypus import Table as PdfTable

from .model import Bullets, Figure, Heading, Para, Report, Table, cell

ACCENT = (30, 77, 114)  # heading colour, same blue as the app accent (#1e4d72)
FOOTER = "AgroClimatic · generated {date}"


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------


def render_docx(report: Report) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    for s in doc.sections:
        s.left_margin = s.right_margin = Cm(2)
        s.top_margin = s.bottom_margin = Cm(2)
        s.footer.paragraphs[0].text = FOOTER.format(date=date.today().isoformat())
    t = doc.add_heading(report.title, level=0)
    for run in t.runs:
        run.font.color.rgb = RGBColor(*ACCENT)
    if report.subtitle:
        doc.add_paragraph(report.subtitle).runs[0].italic = True
    for b in report.blocks:
        if isinstance(b, Heading):
            doc.add_heading(b.text, level=b.level)
        elif isinstance(b, Para):
            p = doc.add_paragraph(b.text)
            if b.small:
                for r in p.runs:
                    r.font.size = Pt(8.5)
        elif isinstance(b, Bullets):
            for item in b.items:
                doc.add_paragraph(item, style="List Bullet")
        elif isinstance(b, Table):
            table = doc.add_table(rows=1, cols=len(b.columns))
            table.style = "Light Grid Accent 1"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for c, name in zip(table.rows[0].cells, b.columns, strict=True):
                c.text = str(name)
            for row in b.rows:
                cells = table.add_row().cells
                for c, v in zip(cells, row, strict=True):
                    c.text = cell(v)
            for r in table.rows:
                for c in r.cells:
                    for p in c.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9)
            if b.caption:
                doc.add_paragraph(b.caption).runs[0].italic = True
        elif isinstance(b, Figure):
            doc.add_picture(io.BytesIO(b.png), width=Cm(b.width_cm))
            if b.caption:
                doc.add_paragraph(b.caption).runs[0].italic = True
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

_FONT = "DejaVuSans"


def _register_fonts() -> None:
    """DejaVu Sans (shipped with matplotlib) covers units such as m⁻², CO₂ and µmol."""
    if _FONT in pdfmetrics.getRegisteredFontNames():
        return
    base = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
    pdfmetrics.registerFont(TTFont(_FONT, os.path.join(base, "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(_FONT + "-Bold", os.path.join(base, "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFont(TTFont(_FONT + "-Oblique", os.path.join(base, "DejaVuSans-Oblique.ttf")))
    pdfmetrics.registerFontFamily(_FONT, normal=_FONT, bold=_FONT + "-Bold", italic=_FONT + "-Oblique")


def _col_widths(table: Table, width: float) -> list[float]:
    """
    Column widths (points). Every column first gets room for its longest unbreakable word (header
    or value; numbers and codes such as NB-2024-001 never break), then the space left is shared in
    proportion to how much more each column would need to show its longest value on one line.
    """
    char, pad = 8 * 0.66, 9  # 8 pt DejaVu Sans (bold headers) averages up to about 0.65 em per character
    words, full = [], []
    for i, name in enumerate(table.columns):
        values = [cell(r[i]) for r in table.rows]
        tokens = [w for v in [str(name), *values] for w in v.split()]
        longest_word = max((len(w) for w in tokens), default=1)
        words.append(min(24, longest_word) * char + pad)
        full.append(min(40, max(len(str(name)), *(len(v) for v in values), 1)) * char + pad)
    base = sum(words)
    if base >= width:
        return [width * w / base for w in words]
    extra = [max(0.0, f - w) for f, w in zip(full, words, strict=True)]
    spare, want = width - base, sum(extra)
    if want <= spare:  # everything fits on one line; share the rest evenly
        return [f + (spare - want) / len(full) for f in full]
    return [w + spare * e / want for w, e in zip(words, extra, strict=True)]


def render_pdf(report: Report) -> bytes:
    _register_fonts()
    ss = getSampleStyleSheet()
    accent = colors.Color(*(c / 255 for c in ACCENT))
    st = {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName=_FONT + "-Bold", textColor=accent, alignment=0),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontName=_FONT + "-Oblique", textColor=colors.grey),
        "h1": ParagraphStyle("h1", parent=ss["Heading2"], fontName=_FONT + "-Bold", textColor=accent, spaceBefore=10),
        "h2": ParagraphStyle("h2", parent=ss["Heading3"], fontName=_FONT + "-Bold"),
        "p": ParagraphStyle("p", parent=ss["Normal"], fontName=_FONT, fontSize=9.5, leading=13),
        "small": ParagraphStyle(
            "sm", parent=ss["Normal"], fontName=_FONT, fontSize=8, leading=10, textColor=colors.grey
        ),
        "cell": ParagraphStyle("c", parent=ss["Normal"], fontName=_FONT, fontSize=8, leading=10),
        "head": ParagraphStyle("hd", parent=ss["Normal"], fontName=_FONT + "-Bold", fontSize=8, leading=10),
    }
    flow = [Paragraph(escape(report.title), st["title"])]
    if report.subtitle:
        flow.append(Paragraph(escape(report.subtitle), st["sub"]))
    flow.append(Spacer(1, 6))
    width = A4[0] - 4 * cm
    for b in report.blocks:
        if isinstance(b, Heading):
            flow.append(Paragraph(escape(b.text), st["h1" if b.level <= 1 else "h2"]))
        elif isinstance(b, Para):
            flow.append(Paragraph(escape(b.text), st["small" if b.small else "p"]))
        elif isinstance(b, Bullets):
            flow.append(
                ListFlowable([ListItem(Paragraph(escape(i), st["p"])) for i in b.items], bulletType="bullet", start="•")
            )
        elif isinstance(b, Table):
            data = [[Paragraph(escape(str(c)), st["head"]) for c in b.columns]]
            data += [[Paragraph(escape(cell(v)), st["cell"]) for v in row] for row in b.rows]
            t = PdfTable(data, repeatRows=1, colWidths=_col_widths(b, width))
            t.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.93, 0.945, 0.957)),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.6, accent),
                        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.Color(0.85, 0.85, 0.85)),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            flow.append(t)
            if b.caption:
                flow.append(Paragraph(escape(b.caption), st["small"]))
            flow.append(Spacer(1, 6))
        elif isinstance(b, Figure):
            img = Image(io.BytesIO(b.png))
            scale = min(b.width_cm * cm, width) / img.imageWidth
            img.drawWidth, img.drawHeight = img.imageWidth * scale, img.imageHeight * scale
            flow.append(img)
            if b.caption:
                flow.append(Paragraph(escape(b.caption), st["small"]))
            flow.append(Spacer(1, 6))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(_FONT, 7.5)
        canvas.setFillColor(colors.grey)
        canvas.drawString(2 * cm, 1.2 * cm, FOOTER.format(date=date.today().isoformat()))
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        title=report.title,
    ).build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
