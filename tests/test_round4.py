import ezdxf
import pikepdf
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.cad import cad_pdf
from app.pdf_marks import apply_marks, stamp_pages
from app.processors import edit_pdf


def _pdf(path):
    draw = canvas.Canvas(str(path), pagesize=(300, 400))
    draw.drawString(40, 200, "Hello")
    draw.showPage()
    draw.drawString(40, 200, "Second")
    draw.save()


def test_real_annotations_and_stamps(tmp_path):
    source = tmp_path / "in.pdf"
    _pdf(source)
    out = tmp_path / "out"
    out.mkdir()
    edit_pdf(PdfReader(source), source, out, {
        "annotations": [
            {"type": "highlight", "page": 1, "x": 0.1, "y": 0.4, "w": 0.4, "h": 0.05, "color": "#ffdb00"},
            {"type": "underline", "page": 1, "x": 0.1, "y": 0.5, "w": 0.4, "h": 0.02, "color": "#222222"},
            {"type": "strike", "page": 1, "x": 0.1, "y": 0.55, "w": 0.4, "h": 0.02, "color": "#222222"},
            {"type": "note", "page": 1, "x": 0.7, "y": 0.1, "w": 0.05, "h": 0.05, "text": "Check this", "color": "#982b3b"},
            {"type": "link", "page": 1, "x": 0.1, "y": 0.7, "w": 0.3, "h": 0.04, "text": "https://example.com", "color": "#2244aa"},
        ],
        "header": "Header",
        "numbers": True,
        "pages": "1,2",
    })
    pdf = pikepdf.open(out / "edited.pdf")
    subtypes = [str(annot.get("/Subtype")) for annot in pdf.pages[0].get("/Annots", [])]
    assert "/Highlight" in subtypes
    assert "/Underline" in subtypes
    assert "/StrikeOut" in subtypes
    assert "/Text" in subtypes
    assert "/Link" in subtypes
    text = PdfReader(out / "edited.pdf").pages[0].extract_text()
    assert "Header" in text
    assert "1" in text


def test_page_order_and_blank(tmp_path):
    source = tmp_path / "in.pdf"
    _pdf(source)
    out = tmp_path / "out"
    out.mkdir()
    edit_pdf(PdfReader(source), source, out, {"pages": "2,b1,1", "annotations": []})
    assert len(PdfReader(out / "edited.pdf").pages) == 3


def test_insert_pdf_uses_the_job_upload(admin_client, pdf_bytes):
    from conftest import upload
    from test_jobs import finish
    jid = upload(admin_client, pdf_bytes)
    added = admin_client.post(f"/api/jobs/{jid}/files", json={"name": "extra.pdf", "size": len(pdf_bytes)})
    assert added.status_code == 200, added.text
    put = admin_client.put(f"/api/jobs/{jid}/files/1", content=pdf_bytes, headers={"content-type": "application/octet-stream"})
    assert put.status_code == 200, put.text
    run = admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_edit", "options": {"pages": "1,3", "annotations": []}})
    assert run.status_code == 200, run.text
    folder = finish(jid)
    assert len(PdfReader(next((folder / "output").glob("*.pdf"))).pages) == 2


def test_insert_pdf_pages(tmp_path):
    source = tmp_path / "in.pdf"
    extra = tmp_path / "extra.pdf"
    _pdf(source)
    _pdf(extra)
    out = tmp_path / "out"
    out.mkdir()
    edit_pdf(PdfReader(source), source, out, {
        "_insert_path": str(extra),
        "pages": "1,3,2,4",
        "annotations": [],
    })
    assert len(PdfReader(out / "edited.pdf").pages) == 4


def test_dwg_to_pdf(tmp_path):
    import shutil
    from pathlib import Path
    if not shutil.which("dwg2dxf"):
        import pytest
        pytest.skip("LibreDWG is not installed")
    dwg = Path(__file__).parent / "fixtures" / "part.dwg"
    source = tmp_path / "part.dwg"
    source.write_bytes(dwg.read_bytes())
    out = tmp_path / "out"
    out.mkdir()
    cad_pdf([source], out, {})
    assert (out / "drawing.pdf").read_bytes().startswith(b"%PDF")


def test_dxf_to_pdf(tmp_path):
    drawing = tmp_path / "part.dxf"
    doc = ezdxf.new()
    doc.modelspace().add_line((0, 0), (100, 40))
    doc.saveas(drawing)
    out = tmp_path / "out"
    out.mkdir()
    cad_pdf([drawing], out, {})
    assert (out / "drawing.pdf").read_bytes().startswith(b"%PDF")


def test_bad_link_rejected(tmp_path):
    source = tmp_path / "in.pdf"
    _pdf(source)
    try:
        apply_marks(source, [{"type": "link", "page": 1, "x": 0, "y": 0, "w": 0.2, "h": 0.1, "text": "javascript:alert(1)"}])
    except ValueError as exc:
        assert str(exc) == "invalid_option"
    else:
        raise AssertionError("bad link accepted")
    stamp_pages(source, {})
