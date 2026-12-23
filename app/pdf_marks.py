"""Real PDF annotations and page stamps applied after an edit."""
import io
import re

import pikepdf
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas


MARKUP = {"highlight", "underline", "strike", "note", "link"}


def _color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return (0.6, 0.15, 0.2)
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


def apply_marks(path, marks):
    if not marks:
        return
    pdf = pikepdf.open(path, allow_overwriting_input=True)
    try:
        for mark in marks:
            index = int(mark["page"]) - 1
            if index < 0 or index >= len(pdf.pages):
                continue
            page = pdf.pages[index]
            box = page.mediabox
            width = float(box[2] - box[0])
            height = float(box[3] - box[1])
            x = float(mark.get("x", 0)) * width
            top = float(mark.get("y", 0)) * height
            w = max(2, float(mark.get("w", 0.1)) * width)
            h = max(2, float(mark.get("h", 0.02)) * height)
            y1 = height - top - h
            y2 = height - top
            rect = pikepdf.Array([x, y1, x + w, y2])
            kind = mark.get("type")
            color = _color(mark.get("color", "#9b2737"))
            annot = pikepdf.Dictionary(Type=pikepdf.Name.Annot, Rect=rect, C=pikepdf.Array(color), F=4)
            if kind == "highlight":
                annot.Subtype = pikepdf.Name.Highlight
                annot.QuadPoints = pikepdf.Array([x, y2, x + w, y2, x, y1, x + w, y1])
                annot.CA = 0.4
            elif kind == "underline":
                annot.Subtype = pikepdf.Name.Underline
                annot.QuadPoints = pikepdf.Array([x, y2, x + w, y2, x, y1, x + w, y1])
            elif kind == "strike":
                annot.Subtype = pikepdf.Name.StrikeOut
                annot.QuadPoints = pikepdf.Array([x, y2, x + w, y2, x, y1, x + w, y1])
            elif kind == "note":
                annot.Subtype = pikepdf.Name.Text
                annot.Contents = str(mark.get("text", ""))[:1000]
                annot.Name = pikepdf.Name.Comment
            elif kind == "link":
                url = str(mark.get("text", "")).strip()
                if not re.fullmatch(r"https?://[^\s]{1,500}", url):
                    raise ValueError("invalid_option")
                annot.Subtype = pikepdf.Name.Link
                annot.Border = pikepdf.Array([0, 0, 1])
                annot.A = pikepdf.Dictionary(S=pikepdf.Name.URI, URI=url)
            else:
                continue
            annots = page.get("/Annots")
            if annots is None:
                page.Annots = pikepdf.Array([pdf.make_indirect(annot)])
            else:
                annots.append(pdf.make_indirect(annot))
        pdf.save(path)
    finally:
        pdf.close()


def stamp_pages(path, options):
    header = str(options.get("header", ""))[:120]
    footer = str(options.get("footer", ""))[:120]
    watermark = str(options.get("watermark", ""))[:120]
    numbers = bool(options.get("numbers"))
    if not (header or footer or watermark or numbers):
        return
    reader = PdfReader(path)
    writer = PdfWriter()
    for index, page in enumerate(reader.pages, start=1):
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        buf = io.BytesIO()
        draw = canvas.Canvas(buf, pagesize=(width, height))
        draw.setFillColorRGB(0.25, 0.25, 0.25)
        draw.setFont("Helvetica", 9)
        if header:
            draw.drawString(36, height - 28, header)
        if footer:
            draw.drawString(36, 18, footer)
        if numbers:
            draw.drawRightString(width - 36, 18, str(index))
        if watermark:
            draw.saveState()
            draw.setFillColorRGB(0.45, 0.45, 0.45)
            draw.setFillAlpha(0.25)
            draw.setFont("Helvetica", 32)
            draw.translate(width / 2, height / 2)
            draw.rotate(35)
            draw.drawCentredString(0, 0, watermark)
            draw.restoreState()
        draw.save()
        writer.add_page(page)
        writer.pages[-1].merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
    writer.write(path)
