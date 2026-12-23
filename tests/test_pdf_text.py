import io
from pathlib import Path

import pikepdf
from pikepdf import parse_content_stream
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.pdf_text import rewrite_text
from conftest import upload
from test_jobs import finish


def _save(draw):
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    draw(page)
    page.save()
    return buf.getvalue()


def _edit(data, annotation, tmp_path):
    source = tmp_path / "in.pdf"
    dest = tmp_path / "out.pdf"
    source.write_bytes(data)
    rewrite_text(source, dest, [annotation])
    return dest


def test_text_redaction_removes_glyphs_without_an_image(tmp_path):
    from app.pdf_text import redact_text
    source = tmp_path / "secret.pdf"
    dest = tmp_path / "redacted.pdf"
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    page.drawString(40, 750, "Private text on first page")
    page.drawString(40, 700, "Keep this line")
    page.save()
    source.write_bytes(buf.getvalue())
    handled = redact_text(source, dest, [{"page": 1, "x": 0, "y": 0, "w": 1, "h": 0.12}])
    assert handled == {1}
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "Private text" not in text
    assert "Keep this line" in text
    assert len(PdfReader(dest).pages[0].images) == 0


def test_picture_page_redaction_keeps_the_picture_and_the_rest_of_the_text(admin_client):
    from PIL import Image
    image = io.BytesIO()
    Image.new("RGB", (120, 80), "white").save(image, "PNG")
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    scan = Path("/tmp/redact-scan.png")
    scan.write_bytes(image.getvalue())
    page.drawImage(str(scan), 40, 700, 120, 80)
    page.drawString(40, 640, "Secret under the picture")
    page.drawString(40, 600, "Keep this line")
    page.save()
    jid = upload(admin_client, buf.getvalue(), "scan.pdf")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_edit", "options": {"annotations": [
        {"page": 1, "type": "redact", "x": 0, "y": 0.22, "w": 1, "h": 0.05},
    ]}})
    folder = finish(jid)
    edited = PdfReader(next((folder / "output").glob("*.pdf")))
    text = edited.pages[0].extract_text() or ""
    assert "Secret under the picture" not in text
    assert "Keep this line" in text
    assert len(edited.pages[0].images) == 1


def test_find_replace_matches_text_split_across_runs(tmp_path):
    from app.pdf_text import replace_all
    source = tmp_path / "split.pdf"
    dest = tmp_path / "joined.pdf"
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    page.drawString(40, 750, "Fam")
    page.drawString(62, 750, "ily copy")
    page.save()
    source.write_bytes(buf.getvalue())
    replace_all(source, dest, "Family", "Shared")
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "Shared" in text
    assert "Family" not in text


def test_find_replace_rewrites_every_page(tmp_path):
    from app.pdf_text import replace_all
    source = tmp_path / "find.pdf"
    dest = tmp_path / "found.pdf"
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    page.drawString(40, 750, "Family copy")
    page.showPage()
    page.drawString(40, 750, "Family copy")
    page.save()
    source.write_bytes(buf.getvalue())
    replace_all(source, dest, "Family", "Shared")
    reader = PdfReader(dest)
    assert "Shared copy" in (reader.pages[0].extract_text() or "")
    assert "Shared copy" in (reader.pages[1].extract_text() or "")
    assert "Family" not in (reader.pages[0].extract_text() or "")


def test_editor_can_insert_a_blank_page(tmp_path, pdf_bytes):
    from app.processors import pdf_jobs
    source = tmp_path / "in.pdf"
    source.write_bytes(pdf_bytes)
    output = tmp_path / "out"
    output.mkdir()
    pdf_jobs([source], output, "pdf_edit", {"pages": "1,b1,2", "annotations": [
        {"page": -1, "type": "text", "x": 0.1, "y": 0.2, "w": 0.4, "h": 0.05, "text": "Blank page note", "size": 14, "color": "#000000"},
    ]})
    edited = PdfReader(output / "edited.pdf")
    assert len(edited.pages) == 3
    assert "Private text" in (edited.pages[0].extract_text() or "")
    assert "Blank page note" in (edited.pages[1].extract_text() or "")
    assert "Second page" in (edited.pages[2].extract_text() or "")


def test_edit_preview_returns_the_rewritten_page(admin_client):
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    page.drawString(40, 750, "Original heading")
    page.save()
    jid = upload(admin_client, buf.getvalue(), "preview.pdf")
    response = admin_client.post(f"/api/jobs/{jid}/edit-preview", json={
        "page": 1,
        "annotations": [{
            "page": 1, "type": "replace", "x": 0.04, "y": 0.03, "w": 0.5, "h": 0.04,
            "text": "Edited heading", "size": 12, "color": "#000000",
            "original": "Original heading",
        }],
    })
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_moving_a_picture_relocates_the_drawing(tmp_path):
    from app.pdf_text import move_drawings
    source = Path(__file__).resolve().parents[1] / "web" / "e2e" / "fixtures" / "editable.pdf"
    dest = tmp_path / "moved.pdf"
    move_drawings(source, dest, [{
        "page": 1,
        "fromX": 70 / 595,
        "fromY": (842 - 650) / 842,
        "fromW": 140 / 595,
        "fromH": 70 / 842,
        "x": 120 / 595,
        "y": (842 - 650) / 842,
        "w": 140 / 595,
        "h": 70 / 842,
    }])
    # The logo matrix is [140 0 0 70 70 580] on a 595 by 842 page.
    pdf = pikepdf.open(dest)
    matrices = [
        [float(value) for value in operands]
        for operands, operator in parse_content_stream(pdf.pages[0])
        if str(operator) == "cm" and len(operands) == 6 and float(operands[0]) == 140
    ]
    assert matrices and matrices[0][4] == 120
    assert "/FormXob.43d351b313b043fbbc949a6014b8b30c" in str(pdf.pages[0].Resources.XObject.keys()) or any(
        str(name).startswith("/FormXob") for name in pdf.pages[0].Resources.XObject.keys()
    )


def test_form_field_and_form_xobject_text_can_be_rewritten(tmp_path):
    field_pdf = tmp_path / "field.pdf"
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    page.drawString(40, 740, "Page label")
    page.acroForm.textfield(name="name", x=40, y=700, width=200, height=20, value="Everyday")
    page.save()
    field_pdf.write_bytes(buf.getvalue())
    field_out = tmp_path / "field-out.pdf"
    rewrite_text(field_pdf, field_out, [{
        "page": 1, "x": 0.05, "y": 0.12, "w": 0.4, "h": 0.05,
        "text": "Familia", "size": 12, "color": "#000000", "original": "Everyday",
    }])
    fields = PdfReader(field_out).get_fields()
    assert fields["name"]["/V"] == "Familia"
    saved = pikepdf.open(field_out)
    appearance = saved.pages[0].Annots[0].AP.N.read_bytes()
    assert b"Familia" in appearance
    assert b"Everyday" not in appearance

    form_pdf = tmp_path / "form.pdf"
    pdf = pikepdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica,
    ))
    form = pdf.make_stream(
        b"BT /F1 12 Tf 0 0 Td (Inside form) Tj ET",
        pikepdf.Dictionary(
            Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form,
            BBox=[0, 0, 200, 20], Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
        ),
    )
    page = pdf.add_blank_page(page_size=(300, 300))
    page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form))
    page.Contents = pdf.make_stream(b"q 1 0 0 1 40 200 cm /Fm0 Do Q")
    pdf.save(form_pdf)
    form_out = tmp_path / "form-out.pdf"
    rewrite_text(form_pdf, form_out, [{
        "page": 1, "x": 0.1, "y": 0.25, "w": 0.5, "h": 0.08,
        "text": "Edited form", "size": 12, "color": "#000000", "original": "Inside form",
    }])
    saved_form = pikepdf.open(form_out)
    rewritten = saved_form.pages[0].Resources.XObject.Fm0.read_bytes()
    assert b"Edited form" in rewritten
    assert b"Inside form" not in rewritten


def test_type1_rewrite_removes_the_original_words(tmp_path):
    data = _save(lambda page: page.drawString(40, 750, "Private text on first page"))
    dest = _edit(data, {
        "page": 1, "x": 0.04, "y": 0.03, "w": 0.55, "h": 0.04,
        "text": "Texto novo", "size": 12, "color": "#000000",
        "original": "Private text on first page",
    }, tmp_path)
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "Texto novo" in text
    assert "Private text" not in text
    raw = dest.read_bytes()
    assert b"/Subtype /Image" not in raw


def test_truetype_rewrite_keeps_embedded_font_when_glyphs_exist(tmp_path):
    pdfmetrics.registerFont(TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    data = _save(lambda page: (page.setFont("DejaVu", 14), page.drawString(48, 700, "Texto original")))
    dest = _edit(data, {
        "page": 1, "x": 0.05, "y": 0.08, "w": 0.5, "h": 0.05,
        "text": "original", "size": 14, "color": "#000000",
        "original": "Texto original",
    }, tmp_path)
    pdf = pikepdf.open(dest)
    fonts = [str(font.get("/BaseFont", "")) for font in pdf.pages[0].Resources.Font.values()]
    assert any("DejaVu" in name for name in fonts)
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "original" in text
    assert "Texto original" not in text


def test_missing_glyph_uses_a_bundled_font(tmp_path):
    data = _save(lambda page: page.drawString(40, 750, "Hello"))
    dest = _edit(data, {
        "page": 1, "x": 0.04, "y": 0.03, "w": 0.4, "h": 0.04,
        "text": "Ação", "size": 12, "color": "#000000", "original": "Hello",
    }, tmp_path)
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "Ação" in text
    assert "Hello" not in text


def _cid_pdf(path: Path):
    font_bytes = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").read_bytes()
    pdf = pikepdf.Pdf.new()
    fontfile = pdf.make_stream(font_bytes)
    descriptor = pikepdf.Dictionary(
        Type=pikepdf.Name.FontDescriptor,
        FontName=pikepdf.Name("/DejaVuSans"),
        Flags=4,
        FontBBox=[-100, -200, 1000, 900],
        ItalicAngle=0,
        Ascent=800,
        Descent=-200,
        CapHeight=700,
        StemV=80,
        FontFile2=fontfile,
    )
    cid = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.CIDFontType2,
        BaseFont=pikepdf.Name("/DejaVuSans"),
        CIDSystemInfo=pikepdf.Dictionary(Registry="Adobe", Ordering="Identity", Supplement=0),
        FontDescriptor=descriptor,
        DW=600,
        CIDToGIDMap=pikepdf.Name.Identity,
    ))
    # Glyph ids are not identity for DejaVu, so draw with a ToUnicode map built
    # from the characters we actually emit through a TrueType cmap via fontTools-free codes.
    # Use WinAnsi-like sequential codes matching the embedded font's character order is unreliable.
    # Fall back to a Type0 font whose codes are Unicode code points and a matching ToUnicode CMap.
    tounicode = pdf.make_stream(
        b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        b"1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        b"2 beginbfchar\n<0041> <0041>\n<0042> <0042>\nendbfchar\n"
        b"endcmap\nend\nend\n"
    )
    type0 = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type0,
        BaseFont=pikepdf.Name("/DejaVuSans"),
        Encoding=pikepdf.Name("/Identity-H"),
        DescendantFonts=[cid],
        ToUnicode=tounicode,
    ))
    page = pdf.add_blank_page(page_size=(300, 200))
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=type0))
    page.Contents = pdf.make_stream(b"BT /F1 16 Tf 40 120 Td <00410042> Tj ET")
    pdf.save(path)


def test_cid_rewrite_replaces_identity_h_text(tmp_path):
    source = tmp_path / "cid.pdf"
    _cid_pdf(source)
    dest = tmp_path / "cid-out.pdf"
    rewrite_text(source, dest, [{
        "page": 1, "x": 0.05, "y": 0.25, "w": 0.5, "h": 0.2,
        "text": "BA", "size": 16, "color": "#000000", "original": "AB",
    }])
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "BA" in text
    assert "AB" not in text


def test_paragraph_reflow_wraps_inside_the_box(tmp_path):
    def draw(page):
        page.drawString(40, 700, "First line of the paragraph")
        page.drawString(40, 684, "Second line of the paragraph")
    dest = _edit(_save(draw), {
        "page": 1, "x": 0.05, "y": 0.08, "w": 0.28, "h": 0.08,
        "text": "A longer replacement that must wrap",
        "size": 12, "color": "#000000", "wrap": True, "leading": 14,
        "original": "First line of the paragraphSecond line of the paragraph",
    }, tmp_path)
    text = PdfReader(dest).pages[0].extract_text() or ""
    assert "longer replacement" in text
    assert "First line" not in text
    assert text.count("\n") >= 2


def test_form_fields_survive_a_text_rewrite(admin_client):
    buf = io.BytesIO()
    form = canvas.Canvas(buf)
    form.drawString(40, 740, "Keep this label")
    form.acroForm.textfield(name="name", x=30, y=700, width=200, height=20, value="Everyday")
    form.showPage()
    form.save()
    jid = upload(admin_client, buf.getvalue(), "form.pdf")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_edit", "options": {"annotations": [
        {"page": 1, "type": "replace", "x": 0.04, "y": 0.04, "w": 0.4, "h": 0.04,
         "text": "Label edited", "size": 12, "color": "#000000", "original": "Keep this label"},
    ]}})
    folder = finish(jid)
    edited = PdfReader(next((folder / "output").glob("*.pdf")))
    assert edited.get_fields()["name"]["/V"] == "Everyday"
    text = edited.pages[0].extract_text() or ""
    assert "Label edited" in text
    assert "Keep this label" not in text


def test_scanned_page_is_not_rasterised_by_a_text_edit(admin_client):
    from PIL import Image
    image = io.BytesIO()
    Image.new("RGB", (120, 80), "white").save(image, "PNG")
    buf = io.BytesIO()
    page = canvas.Canvas(buf)
    scan = Path("/tmp/scan-page.png")
    scan.write_bytes(image.getvalue())
    page.drawImage(str(scan), 40, 700, 120, 80)
    page.save()
    jid = upload(admin_client, buf.getvalue(), "scan.pdf")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_edit", "options": {"annotations": [
        {"page": 1, "type": "replace", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.05,
         "text": "no text here", "size": 12, "color": "#000000"},
    ]}})
    folder = finish(jid)
    edited = next((folder / "output").glob("*.pdf"))
    pdf = pikepdf.open(edited)
    resources = pdf.pages[0].get("/Resources", {})
    assert "/XObject" in resources
    assert (PdfReader(edited).pages[0].extract_text() or "").strip() == ""
