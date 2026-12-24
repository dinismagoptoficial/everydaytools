import io

from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.pii import cc_ok, find_pii, iban_ok, nif_ok
from conftest import upload
from test_jobs import finish


def test_portuguese_checksums():
    assert nif_ok("123456789") is True
    assert nif_ok("123456780") is False
    assert iban_ok("PT50000000000000000000000") is False
    assert cc_ok("123") is False
    found = find_pii("Contacto ana@example.pt e 912345678")
    kinds = {item["kind"] for item in found}
    assert "email" in kinds and "phone" in kinds


def test_clean_share_writes_a_report(admin_client):
    buf = io.BytesIO()
    Image.new("RGB", (20, 12), "red").save(buf, "JPEG")
    jid = upload(admin_client, buf.getvalue(), "foto.jpg")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "clean_share"})
    folder = finish(jid)
    reports = list((folder / "output").glob("*.txt"))
    assert reports
    assert "foto.jpg" in reports[0].read_text(encoding="utf-8")


def test_find_pii_lists_email_in_pdf(admin_client):
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.drawString(40, 700, "Email ana@example.pt")
    pdf.save()
    jid = upload(admin_client, buf.getvalue(), "dados.pdf")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_find_pii", "options": {"ocr": False}})
    folder = finish(jid)
    text = next((folder / "output").glob("*.json")).read_text(encoding="utf-8")
    assert "ana@example.pt" in text


def test_redact_removes_confirmed_text(admin_client):
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.drawString(40, 700, "Email ana@example.pt")
    pdf.drawString(40, 660, "Keep this sentence")
    pdf.save()
    jid = upload(admin_client, buf.getvalue(), "dados.pdf")
    admin_client.post(
        f"/api/jobs/{jid}/run",
        json={"operation": "pdf_redact_pii", "options": {"matches": [{"value": "ana@example.pt"}]}},
    )
    folder = finish(jid)
    result = PdfReader(next((folder / "output").glob("*.pdf")))
    extracted = result.pages[0].extract_text() or ""
    assert "ana@example.pt" not in extracted
    assert "Keep this sentence" in extracted
    assert len(result.pages[0].images) == 0


def test_pii_redaction_on_a_picture_page_still_becomes_an_image(admin_client):
    from pathlib import Path
    image = io.BytesIO()
    Image.new("RGB", (80, 40), "white").save(image, "PNG")
    scan = Path("/tmp/pii-scan.png")
    scan.write_bytes(image.getvalue())
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.drawImage(str(scan), 40, 740, 80, 40)
    pdf.drawString(40, 700, "Email ana@example.pt")
    pdf.save()
    jid = upload(admin_client, buf.getvalue(), "scan.pdf")
    admin_client.post(
        f"/api/jobs/{jid}/run",
        json={"operation": "pdf_redact_pii", "options": {"matches": [{"value": "ana@example.pt"}]}},
    )
    folder = finish(jid)
    result = PdfReader(next((folder / "output").glob("*.pdf")))
    assert "ana@example.pt" not in (result.pages[0].extract_text() or "")
    assert len(result.pages[0].images) == 1


def test_phone_link_accepts_one_job_only(admin_client):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buf, "PNG")
    created = admin_client.post("/api/jobs", json={"files": [{"name": "foto.png", "size": len(buf.getvalue())}]}).json()
    link = admin_client.post("/api/jobs/" + created["id"] + "/phone-link").json()
    created = {"id": created["id"], "token": link["token"]}
    token = created["token"]
    page = admin_client.get("/phone/" + token)
    assert page.status_code == 200
    expired = admin_client.get("/phone/not-a-real-token")
    assert expired.status_code == 410
    assert "Link expired" in expired.text or "Ligação expirada" in expired.text
    assert "/phone.js" in page.text
    assert "<script>" not in page.text
    assert 'capture=' not in page.text
    script = admin_client.get("/phone.js")
    assert script.status_code == 200
    assert "X-Phone-Token" in script.text
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buf, "PNG")
    response = admin_client.post(
        "/api/phone/" + token + "/files",
        content=buf.getvalue(),
        headers={"X-Phone-Token": token, "X-Filename": "foto.png", "Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    job = admin_client.get("/api/jobs/" + created["id"]).json()
    assert job["files"][0]["uploaded"] is True


def test_phone_upload_accepts_a_photo_without_an_extension(admin_client):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buf, "PNG")
    link = admin_client.post("/api/jobs/phone").json()
    response = admin_client.post(
        "/api/phone/" + link["token"] + "/files",
        content=buf.getvalue(),
        headers={"X-Phone-Token": link["token"], "X-Filename": "image", "Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 200, response.text
    job = admin_client.get("/api/jobs/" + link["id"]).json()
    assert job["files"][0]["name"].endswith(".png")


def test_phone_link_uses_the_lan_host_when_the_browser_is_on_localhost(admin_client, monkeypatch):
    monkeypatch.setenv("LAN_HOST", "everyday-tools.local")
    link = admin_client.post("/api/jobs/phone", headers={"Host": "127.0.0.1:8087"}).json()
    assert link["url"].startswith("http://everyday-tools.local:8087/phone/")
    assert "127.0.0.1" not in link["url"]


def test_phone_link_does_not_keep_loopback_when_a_lan_address_exists(admin_client, monkeypatch):
    monkeypatch.delenv("LAN_HOST", raising=False)
    monkeypatch.setattr("app.main.detected_lan_host", lambda: "192.168.1.20")
    link = admin_client.post("/api/jobs/phone", headers={"Host": "127.0.0.1:8087"}).json()
    assert link["url"].startswith("http://192.168.1.20:8087/phone/")


def phone_png():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buf, "PNG")
    return buf.getvalue()


def phone_headers(token, name="foto.png"):
    return {"X-Phone-Token": token, "X-Filename": name, "Content-Type": "application/octet-stream"}


def test_phone_link_expires_and_cannot_be_reused(admin_client):
    from app.db import connect
    link = admin_client.post("/api/jobs/phone").json()
    token = link["token"]
    assert admin_client.post("/api/phone/" + token + "/files", content=phone_png(), headers=phone_headers(token)).status_code == 200
    assert admin_client.post("/api/phone/" + token + "/done", headers={"X-Phone-Token": token}).status_code == 200
    reused = admin_client.post("/api/phone/" + token + "/files", content=phone_png(), headers=phone_headers(token))
    assert reused.status_code == 410
    again = admin_client.post("/api/jobs/phone").json()
    with connect(True) as db:
        db.execute("UPDATE phone_links SET expires=0 WHERE job_id=?", (again["id"],))
    expired = admin_client.post("/api/phone/" + again["token"] + "/files", content=phone_png(), headers=phone_headers(again["token"]))
    assert expired.status_code == 410
    assert admin_client.get("/phone/" + again["token"]).status_code == 410


def test_phone_status_stays_closed_after_cleanup(admin_client):
    from app.db import connect
    from app.storage import cleanup
    link = admin_client.post("/api/jobs/phone").json()
    token = link["token"]
    assert admin_client.post("/api/phone/" + token + "/files", content=phone_png(), headers=phone_headers(token)).status_code == 200
    assert admin_client.post("/api/phone/" + token + "/done", headers={"X-Phone-Token": token}).status_code == 200
    cleanup()
    with connect() as db:
        row = db.execute("SELECT used FROM phone_links WHERE job_id=?", (link["id"],)).fetchone()
    assert row is not None and row["used"] == 1
    assert admin_client.get("/api/jobs/" + link["id"] + "/phone").json() == {"open": False}
    with connect(True) as db:
        db.execute("DELETE FROM phone_links WHERE job_id=?", (link["id"],))
    assert admin_client.get("/api/jobs/" + link["id"] + "/phone").json() == {"open": False}


def test_phone_status_rejects_another_session(admin_client):
    from fastapi.testclient import TestClient
    from app.main import app
    link = admin_client.post("/api/jobs/phone").json()
    assert admin_client.get("/api/jobs/" + link["id"] + "/phone").json() == {"open": True}
    with TestClient(app, headers={"X-Requested-With": "EverydayTools"}) as other:
        login = other.post("/api/login", json={"email": "admin@example.test", "password": "good-test-password"})
        assert login.status_code == 200
        other.headers["X-CSRF-Token"] = other.get("/api/me").json()["csrf"]
        assert other.get("/api/jobs/" + link["id"] + "/phone").status_code == 404
        assert other.get("/api/jobs/" + link["id"]).status_code == 200


def test_phone_upload_rejects_oversized_and_invalid_files(admin_client):
    prefs = admin_client.get("/api/admin").json()["settings"]
    prefs["max_upload_mb"] = 1
    assert admin_client.put("/api/admin/settings", json=prefs).status_code == 200
    link = admin_client.post("/api/jobs/phone").json()
    token = link["token"]
    huge = admin_client.post("/api/phone/" + token + "/files", content=b"x" * (1024 * 1024 + 10), headers=phone_headers(token))
    assert huge.status_code == 413
    bad = admin_client.post("/api/phone/" + token + "/files", content=b"MZ-not-a-png", headers=phone_headers(token))
    assert bad.status_code == 400
    job = admin_client.get("/api/jobs/" + link["id"]).json()
    assert job["files"] == []


def test_language_choice_is_saved_on_the_account(admin_client):
    assert admin_client.put("/api/me/language", json={"language": "en"}).status_code == 200
    assert admin_client.get("/api/me").json()["language"] == "en"
    assert admin_client.put("/api/me/language", json={"language": "pt-PT"}).status_code == 200
    assert admin_client.get("/api/me").json()["language"] == "pt-PT"


def test_api_token_is_hashed_and_revocable(admin_client):
    created = admin_client.post("/api/tokens", json={"name": "iPhone"}).json()
    assert created["token"]
    listed = admin_client.get("/api/tokens").json()
    assert listed[0]["name"] == "iPhone"
    assert "token" not in listed[0]
    admin_client.delete("/api/tokens/" + created["id"])
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, headers={"X-Requested-With": "EverydayTools", "Authorization": "Bearer " + created["token"]}) as client:
        assert client.get("/api/me").status_code == 401


def test_api_token_cannot_administer_or_change_the_account(admin_client):
    created = admin_client.post("/api/tokens", json={"name": "automation"}).json()
    from fastapi.testclient import TestClient
    from app.main import app
    headers = {"X-Requested-With": "EverydayTools", "Authorization": "Bearer " + created["token"]}
    with TestClient(app, headers=headers) as client:
        assert client.get("/api/me").status_code == 200
        assert client.get("/api/jobs").status_code == 200
        assert client.get("/api/admin").status_code == 403
        assert client.post("/api/tokens", json={"name": "nested"}).status_code == 403
        assert client.post("/api/password", json={"current": "good-test-password", "password": "another-good-password"}).status_code == 403
        assert client.put("/api/me", json={"name": "Nope", "email": "admin@example.test", "language": "en"}).status_code == 403
        job = client.post("/api/jobs", json={"files": [{"name": "note.txt", "size": 4}]})
        assert job.status_code == 201
