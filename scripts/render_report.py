"""Преобразует редактируемый report.md в PDF с встраиваемым шрифтом Arial."""
from html import escape
import os
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, Image, NextPageTemplate, PageBreak, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
FONT_ROOT = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
MARGIN = 49
INK = colors.HexColor("#17344a")
MUTED = colors.HexColor("#4f606d")
ACCENT = colors.HexColor("#1e655c")

for name, path in (("Arial", "arial.ttf"), ("Arial-Bold", "arialbd.ttf"),
                   ("Arial-Italic", "ariali.ttf"), ("Arial-BoldItalic", "arialbi.ttf")):
    pdfmetrics.registerFont(TTFont(name, str(FONT_ROOT / path)))
pdfmetrics.registerFontFamily("Arial", normal="Arial", bold="Arial-Bold",
                            italic="Arial-Italic", boldItalic="Arial-BoldItalic")

STYLES = {
    "h1": ParagraphStyle("title", fontName="Arial-Bold", fontSize=29, leading=34,
                         spaceAfter=16, textColor=INK),
    "h2": ParagraphStyle("section", fontName="Arial-Bold", fontSize=22, leading=27,
                         spaceAfter=13, textColor=INK),
    "h3": ParagraphStyle("subsection", fontName="Arial-Bold", fontSize=14, leading=18,
                         spaceBefore=9, spaceAfter=6, textColor=ACCENT),
    "body": ParagraphStyle("body", fontName="Arial", fontSize=10.8, leading=15,
                           spaceAfter=8, textColor=INK, alignment=TA_LEFT),
    "cell": ParagraphStyle("table", fontName="Arial", fontSize=9.1, leading=11.6, textColor=INK),
    "head": ParagraphStyle("header", fontName="Arial-Bold", fontSize=9.1, leading=11.6,
                           textColor=colors.white),
}


def page_decoration(canvas, document):
    width, height = canvas._pagesize
    canvas.setFillColor(ACCENT)
    canvas.setFont("Arial-Bold", 9)
    canvas.drawString(MARGIN, height - 30, "ГРУППОВОЙ ПРОЕКТ ПО ДИСЦИПЛИНЕ «БАЗЫ ДАННЫХ»")
    canvas.setStrokeColor(colors.HexColor("#c7d7dd"))
    canvas.line(MARGIN, height - 39, width - MARGIN, height - 39)
    canvas.line(MARGIN, 38, width - MARGIN, 38)
    canvas.setFillColor(MUTED)
    canvas.setFont("Arial", 9)
    canvas.drawString(MARGIN, 23, "PostgreSQL · Online Retail II")
    canvas.drawRightString(width - MARGIN, 23, str(document.page))


def markup(text):
    text = escape(text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)",
                  r'<link href="\2" color="#1e655c"><u>\1</u></link>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"`([^`]+)`", r'<font color="#1e655c">\1</font>', text)


def paragraph(value, style="body"):
    return Paragraph(markup(value), STYLES[style])


def table(source, width):
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in source]
    if len(rows) > 1 and all(re.fullmatch(r":?-+:?", cell) for cell in rows[1]):
        del rows[1]
    weights = [max(12, min(46, max(len(row[i]) for row in rows))) for i in range(len(rows[0]))]
    columns = [width * weight / sum(weights) for weight in weights]
    formatted = [[paragraph(cell, "head" if i == 0 else "cell") for cell in row]
                 for i, row in enumerate(rows)]
    result = Table(formatted, colWidths=columns, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#f0f6f8"), colors.white]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#d1dee4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return result


def build_story():
    story = []
    lines = (ROOT / "report.md").read_text(encoding="utf-8").splitlines()
    page_size = A4
    position = 0
    while position < len(lines):
        line = lines[position].strip()
        position += 1
        if not line:
            continue
        if line in ("<!-- landscape -->", "<!-- portrait -->"):
            wide = line == "<!-- landscape -->"
            story.extend([NextPageTemplate("landscape" if wide else "portrait"), PageBreak()])
            page_size = landscape(A4) if wide else A4
        elif heading := re.match(r"^(#{1,3}) (.*)$", line):
            story.append(paragraph(heading[2], f"h{len(heading[1])}"))
        elif graphic := re.fullmatch(r"!\[([^\]]+)\]\(([^)]+)\)", line):
            figure = Image(str(ROOT / graphic[2]))
            limit_width = page_size[0] - MARGIN * 2 - 12
            scale = min(limit_width / figure.imageWidth, 375 / figure.imageHeight)
            figure.drawWidth = figure.imageWidth * scale
            figure.drawHeight = figure.imageHeight * scale
            figure.hAlign = "CENTER"
            story.extend([figure, Spacer(1, 8)])
        elif line.startswith("|"):
            rows = [line]
            while position < len(lines) and lines[position].lstrip().startswith("|"):
                rows.append(lines[position].strip())
                position += 1
            story.extend([table(rows, page_size[0] - MARGIN * 2 - 12), Spacer(1, 9)])
        else:
            story.append(paragraph(("• " + line[2:]) if line.startswith("- ") else line))
    return story


def main():
    document = BaseDocTemplate(str(ROOT / "report.pdf"), pagesize=A4,
                               title="База данных интернет-магазина", author="Учебный групповой проект")
    for name, size in (("portrait", A4), ("landscape", landscape(A4))):
        width, height = size
        frame = Frame(MARGIN, 48, width - MARGIN * 2, height - 99, id=name)
        document.addPageTemplates(PageTemplate(id=name, frames=[frame],
                                               pagesize=size, onPage=page_decoration))
    document.build(build_story())


if __name__ == "__main__":
    main()
