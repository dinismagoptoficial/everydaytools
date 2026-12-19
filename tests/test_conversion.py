import io

from PIL import Image

from app import processors
from app.filenames import safe_name
from conftest import upload
from test_jobs import finish


def png_bytes(color="red", size=(24, 16)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def test_png_named_jpg_is_rejected(admin_client):
    jid = admin_client.post("/api/jobs", json={"files": [{"name": "foto.jpg", "size": len(png_bytes())}]}).json()["id"]
    assert admin_client.put(f"/api/jobs/{jid}/files/0", content=png_bytes()).status_code == 400
    job = admin_client.get(f"/api/jobs/{jid}").json()
    assert job["files"][0]["uploaded"] is False


def test_batch_keeps_good_files_when_one_upload_fails(admin_client, pdf_bytes):
    created = admin_client.post("/api/jobs", json={"files": [
        {"name": "ok.pdf", "size": len(pdf_bytes)},
        {"name": "mau.pdf", "size": len(pdf_bytes)},
    ]})
    jid = created.json()["id"]
    assert admin_client.put(f"/api/jobs/{jid}/files/0", content=pdf_bytes).status_code == 200
    assert admin_client.put(f"/api/jobs/{jid}/files/1", content=b"MZ!!").status_code == 400
    job = admin_client.get(f"/api/jobs/{jid}").json()
    assert job["files"][0]["uploaded"] is True
    assert job["files"][1]["uploaded"] is False
    assert admin_client.put(f"/api/jobs/{jid}/files/1", content=pdf_bytes).status_code == 200


def test_completed_job_can_run_again(admin_client, pdf_bytes):
    jid = upload(admin_client, pdf_bytes, "nota.pdf")
    assert admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_text"}).status_code == 200
    finish(jid)
    again = admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "pdf_repair"})
    assert again.status_code == 200


def test_output_keeps_the_original_stem(admin_client):
    jid = upload(admin_client, png_bytes(), "Ferias.png")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "image_convert", "options": {"format": "jpg"}})
    folder = finish(jid)
    names = [p.name for p in (folder / "output").iterdir()]
    assert "Ferias.jpg" in names


def test_gif_frames_are_all_exported(admin_client):
    frames = [Image.new("RGB", (12, 12), color) for color in ("red", "green", "blue")]
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
    jid = upload(admin_client, buf.getvalue(), "anim.gif")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "image_convert", "options": {"format": "png"}})
    folder = finish(jid)
    produced = sorted(p.name for p in (folder / "output").iterdir() if p.suffix == ".png")
    assert produced == ["anim-1.png", "anim-2.png", "anim-3.png"]


def test_png_quality_changes_compression(tmp_path):
    image = Image.new("RGB", (240, 180))
    for x in range(240):
        for y in range(180):
            image.putpixel((x, y), ((x * 17) % 256, (y * 13) % 256, (x * y) % 256))
    low, high = tmp_path / "low.png", tmp_path / "high.png"
    processors.write_image(image, low, "png", 1)
    processors.write_image(image, high, "png", 100)
    assert low.stat().st_size != high.stat().st_size


def test_safe_name_never_keeps_path_parts():
    for raw in ["../etc/passwd", "..\\windows\\x.pdf", "a/b/c.txt", "nome\u202e.pdf", ""]:
        cleaned = safe_name(raw)
        assert "/" not in cleaned and "\\" not in cleaned
        assert cleaned not in {".", ".."}
        assert cleaned


def test_reserve_bytes_are_smaller_than_the_old_floor():
    from app.resources import reserve_bytes
    small = reserve_bytes(1024, "LIGHT")
    assert small < 128 * 1024**2
    heavy = reserve_bytes(10 * 1024**2, "HEAVY")
    assert heavy >= 10 * 1024**2
