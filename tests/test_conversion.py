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


def test_image_convert_writes_tiff_gif_bmp_and_ico(admin_client):
    jid = upload(admin_client, png_bytes(size=(32, 32)), "mark.png")
    for fmt in ("tiff", "gif", "bmp", "ico"):
        admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "image_convert", "options": {"format": fmt}})
        folder = finish(jid)
        produced = next((folder / "output").glob(f"*.{fmt}"))
        with Image.open(produced) as image:
            assert image.size[0] > 0


def test_ico_upload_converts_to_png(admin_client):
    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), "navy").save(buf, format="ICO", sizes=[(32, 32)])
    jid = upload(admin_client, buf.getvalue(), "favicon.ico")
    admin_client.post(f"/api/jobs/{jid}/run", json={"operation": "image_convert", "options": {"format": "png"}})
    folder = finish(jid)
    with Image.open(next((folder / "output").glob("*.png"))) as image:
        assert image.size == (32, 32)


def test_json_and_csv_convert_both_ways(tmp_path):
    source = tmp_path / "rows.json"
    source.write_text('[{"name":"Everyday Tools","count":"42"}]', encoding="utf-8")
    output = tmp_path / "out"
    output.mkdir()
    processors.office_jobs([source], output, "sheet_convert", {"format": "csv"})
    csv_text = (output / "document-1.csv").read_text(encoding="utf-8")
    assert "Everyday Tools" in csv_text and "42" in csv_text
    second = tmp_path / "second"
    second.mkdir()
    back = second / "rows.csv"
    back.write_text(csv_text, encoding="utf-8")
    again = second / "json-out"
    again.mkdir()
    processors.office_jobs([back], again, "sheet_convert", {"format": "json"})
    rows = __import__("json").loads((again / "document-1.json").read_text(encoding="utf-8"))
    assert rows[0]["name"] == "Everyday Tools"


def test_recipe_runs_each_step_on_the_previous_output(tmp_path, pdf_bytes):
    import json
    folder = tmp_path / "job"
    (folder / "input").mkdir(parents=True)
    (folder / "input" / "0.pdf").write_bytes(pdf_bytes)
    processors.process({
        "operation": "recipe",
        "options": json.dumps({"steps": [
            {"operation": "pdf_rotate", "options": {}},
            {"operation": "pdf_text", "options": {}},
        ]}),
        "files": json.dumps([{"name": "document.pdf", "ext": "pdf", "size": len(pdf_bytes), "uploaded": True}]),
    }, folder)
    text = next((folder / "output").glob("*.txt")).read_text(encoding="utf-8")
    assert "Private text" in text


def test_video_frame_writes_the_chosen_image_format(tmp_path):
    import subprocess
    source = tmp_path / "clip.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=64x48:d=1",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)],
        check=True,
    )
    output = tmp_path / "out"
    output.mkdir()
    processors.media_jobs([source], output, "video_frame", {"start": 0, "format": "png"})
    frame = output / "media-1.png"
    assert frame.is_file() and frame.stat().st_size > 0
    with Image.open(frame) as image:
        assert image.format == "PNG"


def test_old_pdf_page_redirects_to_convert(client):
    response = client.get("/pdf", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/#convert"


def test_reserve_bytes_are_smaller_than_the_old_floor():
    from app.resources import reserve_bytes
    small = reserve_bytes(1024, "LIGHT")
    assert small < 128 * 1024**2
    heavy = reserve_bytes(10 * 1024**2, "HEAVY")
    assert heavy >= 10 * 1024**2
