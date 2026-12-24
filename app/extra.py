"""Phase-2 local operations: target size, clean-before-share, scan, PII, recipes."""
import io
import json
import re
import zipfile
from pathlib import Path

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from .pii import find_pii
from .processors import command, open_image, pdf_reader, report_progress, write_image


def target_bytes(options):
    preset = options.get("preset", "custom")
    presets = {"email": 25, "form": 2, "whatsapp": 16, "custom": None}
    if preset not in presets:
        raise ValueError("invalid_option")
    megabytes = presets[preset] if preset != "custom" else float(options.get("target_mb", 5))
    if not 0.2 <= megabytes <= 200:
        raise ValueError("invalid_option")
    return int(megabytes * 1024 * 1024)


def compress_target(paths, output, options, files):
    limit = target_bytes(options)
    path = paths[0]
    ext = path.suffix.lstrip(".").lower()
    dest_dir = output
    if ext in {"jpg", "jpeg", "png", "webp", "avif", "heic", "heif", "gif", "bmp", "tiff"}:
        _compress_image(path, dest_dir, limit)
    elif ext == "pdf":
        _compress_pdf(path, dest_dir, limit, options)
    elif ext in {"mp4", "mov", "mkv", "webm", "avi"}:
        _compress_video(path, dest_dir, limit)
    else:
        raise ValueError("unsupported_operation")
    produced = [p for p in dest_dir.iterdir() if p.is_file()]
    if not produced:
        raise ValueError("conversion_failed")
    size = produced[0].stat().st_size
    note = f"{size} bytes"
    if size > limit:
        note = f"acima do limite: {size} bytes"
    (output.parent / "progress.json").write_text(json.dumps({"progress": 100, "detail": note}), encoding="utf-8")
    if size > limit:
        raise ValueError("target_not_reached")


def _compress_image(path, output, limit):
    with open_image(path) as image:
        quality = 85
        scale = 1.0
        best = None
        for _ in range(8):
            frame = image.copy()
            if scale < 1:
                frame.thumbnail((max(1, int(image.width * scale)), max(1, int(image.height * scale))))
            dest = output / "result.jpg"
            write_image(frame, dest, "jpg", quality)
            best = dest
            if dest.stat().st_size <= limit:
                return
            if quality > 40:
                quality -= 15
            else:
                scale *= 0.75
        if best and best.stat().st_size > limit:
            return


def _compress_pdf(path, output, limit, options):
    dest = output / "result.pdf"
    for preset in ("/printer", "/ebook", "/screen"):
        command(["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.7",
                 "-dPDFSETTINGS=" + preset, "-sOutputFile=" + str(dest), path], log_path=output.parent / "converter.log")
        if dest.exists() and dest.stat().st_size <= limit:
            return
    if not dest.exists():
        raise ValueError("conversion_failed")


def _compress_video(path, output, limit):
    dest = output / "result.mp4"
    for crf, height in ((28, 720), (32, 480), (36, 360)):
        command(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-protocol_whitelist", "file,pipe",
                 "-i", path, "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-crf", str(crf), "-c:a", "aac", "-b:a", "96k",
                 "-movflags", "+faststart", dest], log_path=output.parent / "converter.log")
        if dest.exists() and dest.stat().st_size <= limit:
            return
    if not dest.exists():
        raise ValueError("conversion_failed")


def clean_share(paths, output, files):
    report = []
    for index, path in enumerate(paths):
        ext = path.suffix.lstrip(".").lower()
        dest = output / f"clean-{index + 1}{path.suffix}"
        removed = []
        if ext in {"jpg", "jpeg", "png", "webp", "avif", "heic", "heif", "gif", "bmp", "tiff"}:
            with open_image(path) as image:
                if image.getexif():
                    removed.append("EXIF")
                fmt = "jpg" if ext in {"jpg", "jpeg", "heic", "heif"} else ("png" if ext == "png" else "webp")
                dest = output / f"clean-{index + 1}.{fmt}"
                write_image(image, dest, fmt, 92)
                removed.append("image metadata")
        elif ext == "pdf":
            reader = PdfReader(path, strict=False)
            writer = PdfWriter()
            writer.append(reader)
            if reader.metadata:
                removed.extend(sorted(str(k) for k in reader.metadata.keys()))
            writer.add_metadata({})
            with dest.open("wb") as handle:
                writer.write(handle)
        elif ext in {"docx", "xlsx", "pptx"}:
            removed = _clean_office(path, dest)
        else:
            raise ValueError("unsupported_operation")
        report.append({"file": files[index]["name"], "removed": removed or ["nothing found"]})
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = []
    for item in report:
        lines.append(item["file"] + ": " + ", ".join(item["removed"]))
    (output / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _clean_office(path, dest):
    removed = []
    drop = re.compile(r"(docProps/|word/comments|xl/comments|ppt/comments|word/people|customXml/)", re.I)
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            if drop.search(info.filename):
                removed.append(info.filename)
                continue
            data = source.read(info.filename)
            if info.filename.endswith("document.xml") and b"w:del" in data:
                data = re.sub(br"<w:del\b[^>]*>.*?</w:del>", b"", data, flags=re.S)
                removed.append("alterações registadas")
            target.writestr(info.filename, data)
    return removed or ["metadados Office"]


def scan_pdf(paths, output, options):
    pages = []
    for path in paths:
        pages.append(_scan_page(path))
    if not pages:
        raise ValueError("conversion_failed")
    raw = output / "scan-raw.pdf"
    pages[0].save(raw, save_all=True, append_images=pages[1:], resolution=150)
    language = options.get("language", "por+eng")
    if language not in {"por", "eng", "por+eng"}:
        raise ValueError("invalid_option")
    command(["ocrmypdf", "--jobs", "1", "-l", language, "--force-ocr", raw, output / "scan.pdf"],
            log_path=output.parent / "converter.log")
    raw.unlink(missing_ok=True)
    for page in pages:
        page.close()


def _scan_page(path):
    import numpy as np
    image = open_image(path).convert("RGB")
    image.thumbnail((2000, 2000))
    try:
        import cv2
        array = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(array, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]
        warped = array
        for contour in contours:
            peri = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
            if len(approx) == 4 and cv2.contourArea(approx) > 0.2 * array.shape[0] * array.shape[1]:
                warped = _four_point(array, approx.reshape(4, 2))
                break
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        clean = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11)
        return Image.fromarray(clean)
    except Exception:
        gray = ImageOps.grayscale(image)
        return gray.point(lambda p: 255 if p > 160 else 0)


def _four_point(image, pts):
    import numpy as np
    import cv2
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    width = int(max(np.linalg.norm(rect[2] - rect[3]), np.linalg.norm(rect[1] - rect[0])))
    height = int(max(np.linalg.norm(rect[1] - rect[2]), np.linalg.norm(rect[0] - rect[3])))
    dest = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(rect, dest)
    return cv2.warpPerspective(image, matrix, (max(width, 1), max(height, 1)))


def find_pdf_pii(paths, output, options):
    reader = pdf_reader(paths[0], options)
    matches = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        for item in find_pii(text):
            matches.append({"page": index, "kind": item["kind"], "value": item["value"]})
    if not matches and options.get("ocr", True):
        sidecar = output.parent / "ocr.txt"
        command(["ocrmypdf", "--jobs", "1", "-l", "por+eng", "--sidecar", sidecar, "--force-ocr", paths[0], output.parent / "ocr.pdf"],
                log_path=output.parent / "converter.log")
        text = sidecar.read_text(encoding="utf-8", errors="replace") if sidecar.exists() else ""
        for item in find_pii(text):
            matches.append({"page": 1, "kind": item["kind"], "value": item["value"]})
    (output / "matches.json").write_text(json.dumps(matches, ensure_ascii=False, indent=2), encoding="utf-8")
    if not matches:
        (output / "matches.json").write_text("[]\n", encoding="utf-8")


def redact_pdf_pii(paths, output, options):
    selected = options.get("matches", [])
    if not isinstance(selected, list) or not selected:
        raise ValueError("invalid_option")
    values = [str(item.get("value", ""))[:80] for item in selected if isinstance(item, dict) and item.get("value")]
    if not values:
        raise ValueError("invalid_option")
    import pypdfium2 as pdfium
    from PIL import ImageDraw
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    reader = pdf_reader(paths[0], options)
    writer = PdfWriter()
    password = str(options.get("password", "")) or None
    planned = []
    page_boxes = {}
    with pdfium.PdfDocument(str(paths[0]), password=password) as doc:
        for page_index, page in enumerate(reader.pages):
            pdf_page = doc[page_index]
            textpage = pdf_page.get_textpage()
            boxes = []
            for value in values:
                searcher = textpage.search(value, match_case=False)
                while True:
                    hit = searcher.get_next()
                    if not hit:
                        break
                    start, count = hit
                    textpage.count_rects(start, count)
                    for rect_index in range(textpage.count_rects(start, count)):
                        boxes.append(textpage.get_rect(rect_index))
            page_boxes[page_index] = boxes
            if boxes:
                width, height = pdf_page.get_size()
                for box in boxes:
                    if not box:
                        continue
                    left, bottom, right, top = box
                    planned.append({
                        "page": page_index + 1,
                        "x": max(0, left / width),
                        "y": max(0, (height - top) / height),
                        "w": max(0.001, (right - left) / width),
                        "h": max(0.001, (top - bottom) / height),
                    })
            pdf_page.close()
    source = paths[0]
    handled = set()
    if planned:
        from .pdf_text import redact_text
        rewritten = output.parent / "stream-redacted.pdf"
        handled = redact_text(source, rewritten, planned, password or "")
        source = rewritten
        reader = pdf_reader(source, {})
    with pdfium.PdfDocument(str(source), password=None if source != paths[0] else password) as doc:
        for page_index, page in enumerate(reader.pages):
            boxes = page_boxes.get(page_index) or []
            if not boxes or (page_index + 1) in handled:
                writer.add_page(page)
                continue
            pdf_page = doc[page_index]
            width, height = page.mediabox.width, page.mediabox.height
            bitmap = pdf_page.render(scale=2)
            image = bitmap.to_pil().convert("RGB")
            draw = ImageDraw.Draw(image)
            sx, sy = image.width / float(width), image.height / float(height)
            for box in boxes:
                if not box:
                    continue
                left, bottom, right, top = box
                draw.rectangle((left * sx, (float(height) - top) * sy, right * sx, (float(height) - bottom) * sy), fill="black")
            buffer = io.BytesIO()
            pdf = canvas.Canvas(buffer, pagesize=(float(width), float(height)))
            pdf.drawImage(ImageReader(image), 0, 0, float(width), float(height))
            pdf.save()
            writer.add_page(PdfReader(io.BytesIO(buffer.getvalue())).pages[0])
            image.close()
            bitmap.close()
            pdf_page.close()
    with (output / "redacted.pdf").open("wb") as handle:
        writer.write(handle)
    extracted = "\n".join((page.extract_text() or "") for page in PdfReader(output / "redacted.pdf").pages)
    for value in values:
        if value and value in extracted:
            raise ValueError("conversion_failed")


def run_recipe(row, folder):
    from .catalog import OPERATIONS
    steps = json.loads(row["options"]).get("steps", [])
    if not isinstance(steps, list) or not 1 <= len(steps) <= 6:
        raise ValueError("invalid_option")
    current_files = json.loads(row["files"])
    work = folder / "recipe"
    work.mkdir(exist_ok=True)
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict) or step.get("operation") not in OPERATIONS or step.get("operation") == "recipe":
            raise ValueError("invalid_option")
        report_progress(folder, int(index / len(steps) * 90), step["operation"])
        step_dir = work / str(index)
        step_dir.mkdir()
        (step_dir / "input").mkdir()
        # Each step reads folder/input. The recipe keeps the current files in the job folder.
        for position, item in enumerate(current_files):
            source = folder / "input" / f"{position}.{item['ext']}"
            (step_dir / "input" / f"{position}.{item['ext']}").write_bytes(source.read_bytes())
        fake = dict(row)
        fake["operation"] = step["operation"]
        fake["options"] = json.dumps(step.get("options") or {})
        fake["files"] = json.dumps(current_files)
        from .processors import process
        process(fake, step_dir, rename=False)
        outputs = json.loads((step_dir / "result.json").read_text(encoding="utf-8"))
        current_files = []
        next_input = work / f"next-{index}"
        next_input.mkdir()
        for position, item in enumerate(outputs):
            if item["path"] == "all-files.zip":
                continue
            source = step_dir / "output" / item["path"]
            ext = Path(item["name"]).suffix.lstrip(".").lower() or "bin"
            target = next_input / f"{position}.{ext}"
            target.write_bytes(source.read_bytes())
            current_files.append({"name": item["name"], "ext": ext, "size": target.stat().st_size, "uploaded": True})
        # Move next inputs into the job input for the following step by rewriting process paths.
        for old in (folder / "input").glob("*"):
            old.unlink()
        for item in next_input.iterdir():
            item.rename(folder / "input" / item.name)
    final = folder / "output"
    final.mkdir(exist_ok=True)
    last = work / str(len(steps)) / "output"
    for item in last.iterdir():
        if item.is_file():
            (final / item.name).write_bytes(item.read_bytes())
