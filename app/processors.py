"""Local converters. Called only inside a supervised, disposable job process."""
import base64
import gzip
import io
import json
import math
import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from functools import lru_cache
from pathlib import Path, PurePosixPath

from PIL import Image, ImageDraw, ImageOps
import pillow_heif
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

from . import config

Image.MAX_IMAGE_PIXELS = 40_000_000
pillow_heif.register_heif_opener()


def number(options, key, default, low, high):
    value = float(options.get(key, default))
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError("invalid_option")
    return value


def choice(options, key, default, allowed):
    value = options.get(key, default)
    if value not in allowed:
        raise ValueError("invalid_option")
    return value


def report_progress(folder, progress, detail=""):
    (folder / "progress.json").write_text(json.dumps({"progress": int(progress), "detail": str(detail)[:80]}), encoding="utf-8")


def sanitize_log(text):
    cleaned = "".join(ch if 32 <= ord(ch) < 127 or ch in "\n\t" else "?" for ch in (text or ""))
    return cleaned[-800:]


def command(args, stdin=None, log_path=None, ok=(0,)):
    # Never pass a shell; all callers use allowlisted executables and bounded arguments.
    kwargs = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
    result = subprocess.run([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=config.JOB_TIMEOUT, **kwargs)
    log = sanitize_log((result.stderr or b"").decode("utf-8", "replace") + (result.stdout or b"").decode("utf-8", "replace"))
    if log_path is not None and log:
        log_path.write_text(log, encoding="utf-8")
    if result.returncode not in ok:
        lowered = log.lower()
        if "password" in lowered:
            raise ValueError("pdf_password")
        if "invalid data" in lowered or "corrupt" in lowered or "error while decoding" in lowered:
            raise ValueError("damaged_file")
        if "unknown encoder" in lowered or "unsupported codec" in lowered:
            raise ValueError("unsupported_codec")
        raise ValueError("conversion_failed")


def open_image(path):
    if path.suffix == ".svg":
        import cairosvg
        from .storage import validate_file
        validate_file(path, "svg")
        width, height = svg_dimensions(path)
        raw = cairosvg.svg2png(bytestring=path.read_bytes(), output_width=width, output_height=height, unsafe=False)
        image = Image.open(io.BytesIO(raw))
    else:
        image = Image.open(path)
    if image.width * image.height > Image.MAX_IMAGE_PIXELS:
        image.close()
        raise ValueError("image_too_large")
    return ImageOps.exif_transpose(image)


def image_frames(path):
    with Image.open(path) as source:
        count = getattr(source, "n_frames", 1) or 1
        if count > 300:
            raise ValueError("too_many_pages")
        for index in range(count):
            source.seek(index)
            frame = ImageOps.exif_transpose(source.copy())
            if frame.width * frame.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("image_too_large")
            yield index, frame, count


def svg_dimensions(path):
    from defusedxml import ElementTree
    root = ElementTree.parse(path).getroot()
    viewbox = [float(v) for v in root.get("viewBox", "0 0 300 150").replace(",", " ").split()]
    if len(viewbox) != 4 or any(not math.isfinite(v) for v in viewbox) or min(viewbox[2:]) <= 0:
        raise ValueError("invalid_file")
    units = {"": 1, "px": 1, "pt": 96 / 72, "pc": 16, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96}
    def dimension(key, fallback):
        match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt|pc|mm|cm|in)?\s*", root.get(key, ""))
        return float(match[1]) * units[match[2] or ""] if match else fallback
    width, height = dimension("width", viewbox[2]), dimension("height", viewbox[3])
    if not math.isfinite(width + height) or min(width, height) <= 0:
        raise ValueError("invalid_file")
    scale = min(1, 1600 / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def write_image(image, dest, fmt, quality=80):
    if image.mode == "P":
        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
    fmt = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "avif": "AVIF", "tiff": "TIFF", "gif": "GIF", "bmp": "BMP", "ico": "ICO"}[fmt]
    if fmt == "JPEG":
        if image.mode in ("RGBA", "LA"):
            bg = Image.new("RGB", image.size, "white")
            bg.paste(image, mask=image.getchannel("A"))
            image = bg
        else:
            image = image.convert("RGB")
    clean = Image.new(image.mode, image.size)
    clean.paste(image)
    if fmt == "PNG":
        level = max(0, min(9, round((100 - int(quality)) / 11)))
        clean.save(dest, format=fmt, compress_level=level)
    elif fmt == "ICO":
        icon = clean.convert("RGBA")
        icon.thumbnail((256, 256))
        icon.save(dest, format="ICO", sizes=[icon.size])
    elif fmt in {"GIF", "BMP", "TIFF"}:
        if fmt == "GIF" and clean.mode not in {"P", "L"}:
            clean = clean.convert("P", palette=Image.Palette.ADAPTIVE)
        clean.save(dest, format=fmt)
    else:
        clean.save(dest, format=fmt, quality=int(quality), optimize=True)


@lru_cache(maxsize=1)
def background_session():
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = int(os.getenv("PROCESS_THREADS", "2"))
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.add_session_config_entry("session.inter_op.allow_spinning", "0")
    model = config.MODELS / "u2netp.onnx"
    return ort.InferenceSession(str(model), sess_options=opts, providers=["CPUExecutionProvider"])


def saliency(rgb):
    import numpy as np
    session = background_session()
    data = np.asarray(rgb.resize((320, 320), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    data = (data - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    result = session.run(None, {session.get_inputs()[0].name: data.transpose(2, 0, 1)[None]})[0][0, 0]
    return (result - result.min()) / max(float(result.max() - result.min()), 1e-8)


def spread(prob, size):
    import numpy as np
    scaled = Image.fromarray((prob * 255).astype("uint8")).resize(size, Image.Resampling.BILINEAR)
    return np.asarray(scaled, dtype=np.float32) / 255.0


def subject_box(prob, rgb, grow=0.15):
    """Where the subject sits in the full image, with room around it for context."""
    import numpy as np
    ys, xs = np.nonzero(prob > 0.5)
    if len(xs) < 32:
        return None
    sx, sy = rgb.width / 320, rgb.height / 320
    pad = grow * max(xs.max() - xs.min(), ys.max() - ys.min())
    box = (max(0, int((xs.min() - pad) * sx)), max(0, int((ys.min() - pad) * sy)),
           min(rgb.width, int((xs.max() + pad) * sx)), min(rgb.height, int((ys.max() + pad) * sy)))
    width, height = box[2] - box[0], box[3] - box[1]
    if width < 96 or height < 96 or width * height > 0.92 * rgb.width * rgb.height:
        return None
    return box


def background(image):
    """Alpha for the subject. A 320 grid over the whole frame loses thin detail, so the
    subject is measured again on its own before the result is hardened into a matte."""
    import numpy as np
    rgb = image.convert("RGB")
    coarse = saliency(rgb)
    alpha = spread(coarse, image.size)
    box = subject_box(coarse, rgb)
    if box:
        closer = spread(saliency(rgb.crop(box)), (box[2] - box[0], box[3] - box[1]))
        alpha[box[1]:box[3], box[0]:box[2]] = np.maximum(alpha[box[1]:box[3], box[0]:box[2]], closer)
    edge = np.clip((alpha - 0.05) / 0.40, 0, 1)
    matte = edge * edge * (3 - 2 * edge)
    output = rgb.convert("RGBA")
    output.putalpha(Image.fromarray((matte * 255).astype("uint8")))
    return output


def detected_image_ext(path):
    if path.suffix == ".svg":
        return "png"
    with Image.open(path) as source:
        return {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "AVIF": "avif", "TIFF": "tiff", "GIF": "gif", "BMP": "bmp", "ICO": "ico"}.get((source.format or "").upper(), "png")


def image_jobs(paths, output, op, options):
    default = "png" if op == "image_background" else "original" if op in {"image_compress", "image_metadata", "image_rotate", "image_flip", "image_crop"} else "webp"
    selected = choice(options, "format", default, {"original", "jpg", "png", "webp", "avif", "tiff", "gif", "bmp", "ico"})
    if op == "image_background":
        selected = "png"
    quality = number(options, "quality", 95 if op == "image_metadata" else 80, 1, 100)
    for i, path in enumerate(paths):
        frames = list(image_frames(path)) if path.suffix != ".svg" else [(0, open_image(path), 1)]
        for frame_index, im, total in frames:
            fmt = selected if selected != "original" else detected_image_ext(path)
            if op == "image_background":
                im = background(im)
                editor = output.parent / "editor"
                editor.mkdir(exist_ok=True)
                im.getchannel("A").save(editor / f"{i}.mask.png", optimize=True)
                source = im.convert("RGB")
                source.save(editor / f"{i}.source.webp", format="WEBP", quality=95, method=4)
                fill = str(options.get("background_colour", ""))
                if fill:
                    if not re.fullmatch(r"#[0-9a-fA-F]{6}", fill):
                        raise ValueError("invalid_option")
                    plate = Image.new("RGBA", im.size, fill)
                    plate.alpha_composite(im)
                    im = plate
            if op == "image_resize":
                width = int(number(options, "width", 1920, 1, 12000))
                height = int(number(options, "height", 1080, 1, 12000))
                im.thumbnail((width, height), Image.Resampling.LANCZOS)
            if op == "image_rotate":
                angle = int(choice(options, "angle", 90, {90, 180, 270}))
                im = im.rotate(-angle, expand=True)
            if op == "image_flip":
                direction = choice(options, "direction", "horizontal", {"horizontal", "vertical"})
                im = ImageOps.mirror(im) if direction == "horizontal" else ImageOps.flip(im)
            if op == "image_crop":
                left = int(number(options, "left", 0, 0, 20000))
                top = int(number(options, "top", 0, 0, 20000))
                right = int(number(options, "right", im.width, 1, 20000))
                bottom = int(number(options, "bottom", im.height, 1, 20000))
                if not (0 <= left < right <= im.width and 0 <= top < bottom <= im.height):
                    raise ValueError("invalid_option")
                im = im.crop((left, top, right, bottom))
            suffix = f"-{frame_index + 1}" if total > 1 else ""
            write_image(im, output / f"image-{i + 1}{suffix}.{fmt}", fmt, quality)
            im.close()


def edit_order(value, count):
    if not value:
        return list(range(count))
    if not isinstance(value, str) or len(value) > 4000:
        raise ValueError("invalid_pages")
    result = []
    blanks = set()
    for part in value.replace(" ", "").split(","):
        if re.fullmatch(r"b[1-9]\d*", part):
            if part in blanks:
                raise ValueError("invalid_pages")
            blanks.add(part)
            result.append(part)
            continue
        if not re.fullmatch(r"\d+(-\d+)?", part):
            raise ValueError("invalid_pages")
        ends = [int(n) for n in part.split("-")]
        if any(n < 1 or n > count for n in ends):
            raise ValueError("invalid_pages")
        result.extend(range(ends[0] - 1, ends[-1]) if len(ends) == 2 else [ends[0] - 1])
    if not result or len(result) > config.MAX_PAGES:
        raise ValueError("invalid_pages" if not result else "too_many_pages")
    return result


def page_selection(value, count):
    if not value:
        return list(range(count))
    if not isinstance(value, str) or len(value) > 4000:
        raise ValueError("invalid_pages")
    result = []
    for part in value.replace(" ", "").split(","):
        if not re.fullmatch(r"\d+(-\d+)?", part):
            raise ValueError("invalid_pages")
        ends = [int(n) for n in part.split("-")]
        if any(n < 1 or n > count for n in ends):
            raise ValueError("invalid_pages")
        result.extend(range(ends[0] - 1, ends[-1]) if len(ends) == 2 else [ends[0] - 1])
        if len(result) > config.MAX_PAGES:
            raise ValueError("too_many_pages")
    if not result:
        raise ValueError("invalid_pages")
    return result


def pdf_reader(path, options):
    reader = PdfReader(path, strict=False)
    if reader.is_encrypted and not reader.decrypt(str(options.get("password", ""))):
        raise ValueError("pdf_password")
    if len(reader.pages) > config.MAX_PAGES:
        raise ValueError("too_many_pages")
    return reader


def render_page(path, index, password="", scale=1.5):
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(str(path), password=password or None) as doc:
        page = doc[index]
        try:
            width, height = page.get_size()
            if width * height * scale**2 > Image.MAX_IMAGE_PIXELS:
                raise ValueError("image_too_large")
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().copy()
            bitmap.close()
            return image
        finally:
            page.close()


def pdf_to_word(reader, path, output, options):
    from docx import Document
    from docx.shared import Inches, Pt

    document = Document()
    normal = document.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10.5)
    first = True
    total_images = 0
    for index in page_selection(options.get("pages"), len(reader.pages)):
        if not first:
            document.add_page_break()
        page = reader.pages[index]
        text = page.extract_text(extraction_mode="layout") or ""
        lines = [line.rstrip() for line in text.splitlines()]
        if any(line.strip() for line in lines):
            paragraph = document.add_paragraph()
            for line_index, line in enumerate(lines):
                if line_index:
                    paragraph.add_run().add_break()
                paragraph.add_run(line)
        else:
            with render_page(path, index, str(options.get("password", "")), scale=1.5) as image:
                buffer = io.BytesIO()
                image.convert("RGB").save(buffer, "PNG", optimize=True)
                buffer.seek(0)
                paragraph = document.add_paragraph()
                paragraph.add_run().add_picture(buffer, width=Inches(6.3))
            first = False
            continue

        image_count = 0
        for embedded in page.images:
            if image_count >= 50 or total_images >= 200:
                break
            try:
                with Image.open(io.BytesIO(embedded.data)) as image:
                    if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                        continue
                    buffer = io.BytesIO()
                    image.convert("RGB").save(buffer, "PNG", optimize=True)
                    buffer.seek(0)
                    width = min(6.3, max(0.5, image.width / 120))
                    document.add_picture(buffer, width=Inches(width))
                    image_count += 1
                    total_images += 1
            except Exception:
                continue
        first = False
    document.save(output / "document.docx")


def annotation_rect(a, width, height):
    x = number(a, "x", 0, 0, 1) * width
    y = number(a, "y", 0, 0, 1) * height
    w = min(number(a, "w", 0.2, 0.001, 1) * width, width - x)
    h = min(number(a, "h", 0.05, 0.001, 1) * height, height - y)
    return x, y, w, h


def editor_font(family="sans"):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    files = {
        "sans": [
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ],
        "serif": [Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf")],
        "mono": [Path("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf")],
    }
    name = {"sans": "EverydaySans", "serif": "EverydaySerif", "mono": "EverydayMono"}[family if family in files else "sans"]
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    for path in files.get(family, files["sans"]):
        if path.is_file():
            pdfmetrics.registerFont(TTFont(name, str(path)))
            return name
    return "Helvetica"


def page_font_family(path, page_index, password=""):
    try:
        import pikepdf
        from .pdf_text import _fonts
        pdf = pikepdf.open(path, password=password or "")
        fonts = _fonts(pdf.pages[page_index].get("/Resources"))
        families = [font.family for font in fonts.values()]
        pdf.close()
    except Exception:
        return "sans"
    if not families:
        return "sans"
    return max(("sans", "serif", "mono"), key=families.count)


def edit_pdf(reader, path, output, options):
    annotations = options.get("annotations", [])
    if not isinstance(annotations, list) or len(annotations) > 300:
        raise ValueError("invalid_option")
    face = editor_font()
    find = str(options.get("find", ""))
    replacement = str(options.get("replacement", ""))
    if find:
        rewritten = output.parent / "found.pdf"
        from .pdf_text import replace_all
        replace_all(path, rewritten, find, replacement, str(options.get("password", "")))
        path = rewritten
        reader = PdfReader(path)
    replacements = [
        item for item in annotations
        if isinstance(item, dict) and item.get("type") == "replace" and (item.get("original") or item.get("text"))
    ]
    for item in replacements:
        color = item.get("color", "#000000")
        background = item.get("background", "#ffffff")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("invalid_option")
        if not isinstance(background, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", background):
            raise ValueError("invalid_option")
    moves = [item for item in annotations if isinstance(item, dict) and item.get("type") == "move"]
    if moves:
        moved = output.parent / "moved.pdf"
        from .pdf_text import move_drawings
        move_drawings(path, moved, moves, str(options.get("password", "")))
        path = moved
        reader = PdfReader(path)
        annotations = [item for item in annotations if not (isinstance(item, dict) and item.get("type") == "move")]
    if replacements:
        rewritten = output.parent / "rewritten.pdf"
        from .pdf_text import rewrite_text
        rewrite_text(path, rewritten, replacements, str(options.get("password", "")))
        path = rewritten
        reader = PdfReader(path)
        annotations = [
            item for item in annotations
            if not (isinstance(item, dict) and item.get("type") == "replace" and (item.get("original") or item.get("text")))
        ]
    extra_path = options.get("_insert_path")
    if extra_path:
        extra = PdfReader(extra_path)
        if extra.is_encrypted or not extra.pages or len(reader.pages) + len(extra.pages) > config.MAX_PAGES:
            raise ValueError("invalid_pages")
        merged = PdfWriter()
        merged.append(reader)
        merged.append(extra)
        packed = io.BytesIO()
        merged.write(packed)
        path = output.parent / "inserted.pdf"
        path.write_bytes(packed.getvalue())
        reader = PdfReader(path)
    order = edit_order(options.get("pages", ""), len(reader.pages))
    rotations = options.get("rotations", {}) or {}
    try:
        has_forms = bool(reader.get_fields())
    except Exception:
        has_forms = False
    redact_items = [item for item in annotations if isinstance(item, dict) and item.get("type") == "redact" and int(item.get("page", 1)) >= 1]
    stream_redacted = set()
    if redact_items:
        redacted = output.parent / "redacted.pdf"
        from .pdf_text import redact_text
        stream_redacted = redact_text(path, redacted, redact_items, str(options.get("password", "")))
        path = redacted
        reader = PdfReader(path)
    redacts = bool(redact_items)
    keep_forms = has_forms and not redacts and order == list(range(len(reader.pages))) and not any(int(value or 0) for value in rotations.values())
    writer = PdfWriter()
    if keep_forms:
        writer.append(reader)
    for position, idx in enumerate(order):
        blank = isinstance(idx, str)
        if keep_forms:
            page = writer.pages[position]
            width, height = float(page.cropbox.width), float(page.cropbox.height)
        elif blank:
            sample = reader.pages[0]
            width, height = float(sample.cropbox.width), float(sample.cropbox.height)
            page = PdfWriter().add_blank_page(width, height)
        else:
            page = PdfWriter().add_page(reader.pages[idx])
            page.transfer_rotation_to_content()
            from pypdf import Transformation
            left, bottom = float(page.cropbox.left), float(page.cropbox.bottom)
            width, height = float(page.cropbox.width), float(page.cropbox.height)
            page.add_transformation(Transformation().translate(-left, -bottom))
            page.mediabox.lower_left = page.cropbox.lower_left = (0, 0)
            page.mediabox.upper_right = page.cropbox.upper_right = (width, height)
        page_key = -int(idx[1:]) if blank else idx + 1
        items = [a for a in annotations if a.get("page") == page_key]
        if not blank:
            face = editor_font(page_font_family(path, idx, str(options.get("password", ""))))
        flattened = [a for a in items if a.get("type") == "redact"]
        if blank and flattened:
            buf = io.BytesIO()
            blank_canvas = canvas.Canvas(buf, pagesize=(width, height))
            blank_canvas.setFillColorRGB(0, 0, 0)
            for a in flattened:
                x, top, w, h = annotation_rect(a, width, height)
                blank_canvas.rect(x, height - top - h, w, h, fill=1, stroke=0)
            blank_canvas.save()
            page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
            flattened = []
        if flattened and (idx + 1) not in stream_redacted:
            # Rebuild edited pages from pixels. Replaced words and pictures are
            # removed from the page data instead of merely being hidden below an overlay.
            im = render_page(path, idx, str(options.get("password", "")), scale=2)
            draw = ImageDraw.Draw(im)
            for a in flattened:
                x, y, w, h = annotation_rect(a, im.width, im.height)
                fill = "black"
                if a.get("type") == "replace":
                    fill = a.get("background", "#ffffff")
                    if not isinstance(fill, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", fill):
                        raise ValueError("invalid_option")
                draw.rectangle((math.floor(x), math.floor(y), math.ceil(x+w), math.ceil(y+h)), fill=fill)
            buf = io.BytesIO()
            pdf = canvas.Canvas(buf, pagesize=(width, height))
            pdf.drawImage(ImageReader(im), 0, 0, width, height)
            pdf.save()
            page = PdfWriter(clone_from=io.BytesIO(buf.getvalue())).pages[0]
            if keep_forms:
                writer.pages[position] = page
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(width, height))
        for a in items:
            kind = a.get("type")
            if kind == "redact":
                continue
            x, top, w, h = annotation_rect(a, width, height)
            y = height - top - h
            c.saveState()
            color = a.get("color", "#9b2737")
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ValueError("invalid_option")
            c.setFillColor(color)
            c.setStrokeColor(color)
            if kind == "replace":
                # Existing glyphs cannot be rewritten in place, so the original run is
                # covered with the page colour behind it and the new words are drawn on top.
                cover = a.get("background", "#ffffff")
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", cover):
                    raise ValueError("invalid_option")
                c.setFillColor(cover)
                c.rect(x - 0.6, y - 0.6, w + 1.2, h + 1.2, fill=1, stroke=0)
                c.setFillColor(color)
                body = str(a.get("text", ""))[:1000]
                point_size = number(a, "size", 12, 4, 200)
                if body:
                    room = w if w > 1 else width
                    while point_size > 4 and c.stringWidth(body, face, point_size) > room:
                        point_size -= 0.5
                c.setFont(face, point_size)
                c.drawString(x, y + max(0, (h - point_size * 0.72) / 2), body)
            elif kind in ("text", "signature") and not a.get("data"):
                c.setFont(face, number(a, "size", 16, 6, 100))
                c.drawString(x, y, str(a.get("text", ""))[:1000])
            elif kind in ("highlight", "underline", "strike", "note", "link"):
                continue
            elif kind == "signature" and a.get("data"):
                raw = base64.b64decode(str(a.get("data", "")).split(",")[-1], validate=True)
                with Image.open(io.BytesIO(raw)) as im:
                    if im.width * im.height > Image.MAX_IMAGE_PIXELS:
                        raise ValueError("image_too_large")
                    c.drawImage(ImageReader(im), x, y, w, h, mask="auto")
            elif kind == "rect":
                c.rect(x, y, w, h, fill=0, stroke=1)
            elif kind == "draw":
                points = a.get("points", [])
                if len(points) > 5000:
                    raise ValueError("invalid_option")
                p = c.beginPath()
                for n, point in enumerate(points):
                    px = number({"v": point[0]}, "v", 0, 0, 1) * width
                    py = height - number({"v": point[1]}, "v", 0, 0, 1) * height
                    (p.moveTo if n == 0 else p.lineTo)(px, py)
                c.drawPath(p)
            elif kind == "image":
                raw = base64.b64decode(str(a.get("data", "")).split(",")[-1], validate=True)
                with Image.open(io.BytesIO(raw)) as im:
                    if im.width * im.height > Image.MAX_IMAGE_PIXELS:
                        raise ValueError("image_too_large")
                    c.drawImage(ImageReader(im), x, y, w, h, mask="auto")
            else:
                raise ValueError("invalid_option")
            c.restoreState()
        c.save()
        overlay = PdfReader(io.BytesIO(buf.getvalue()))
        if overlay.pages:
            page.merge_page(overlay.pages[0])
        rotation = rotations.get(str(page_key), 0)
        if rotation not in (0, 90, 180, 270):
            raise ValueError("invalid_option")
        if rotation:
            page.rotate(rotation)
        if not keep_forms:
            writer.add_page(page)
    target = output / "edited.pdf"
    writer.write(target)
    from .pdf_marks import MARKUP, apply_marks, stamp_pages
    marks = []
    for position, page_key in enumerate(order, start=1):
        if not isinstance(page_key, int):
            continue
        for item in annotations:
            if isinstance(item, dict) and item.get("type") in MARKUP and int(item.get("page", 1)) == page_key + 1:
                marks.append({**item, "page": position})
    stamp_pages(target, options)
    apply_marks(target, marks)
    fields = options.get("fields")
    if isinstance(fields, dict) and fields:
        filled = PdfReader(target)
        out = PdfWriter()
        out.append(filled)
        for page in out.pages:
            out.update_page_form_field_values(page, {str(k): str(v)[:500] for k, v in fields.items()}, auto_regenerate=False)
        out.write(target)
    if options.get("flatten"):
        flat = PdfReader(target)
        out = PdfWriter()
        out.append(flat)
        if "/AcroForm" in out._root_object:
            del out._root_object["/AcroForm"]
        out.write(target)


def pdf_jobs(paths, output, op, options):
    if op == "images_pdf":
        paper = choice(options, "paper", "a4", {"a4", "letter", "fit"})
        orientation = choice(options, "orientation", "auto", {"auto", "portrait", "landscape"})
        margin = number(options, "margin", 36, 0, 144)
        sizes = {"a4": (595.27, 841.89), "letter": (612, 792)}
        c = canvas.Canvas(str(output / "images.pdf"))
        for path in paths:
            frames = list(image_frames(path)) if path.suffix != ".svg" else [(0, open_image(path), 1)]
            for _, im, _ in frames:
                if paper == "fit":
                    width, height = im.size
                    scale = min(1, 14400 / max(width, height))
                    page = (width * scale, height * scale)
                    c.setPageSize(page)
                    c.drawImage(ImageReader(im), 0, 0, page[0], page[1], mask="auto")
                else:
                    page_w, page_h = sizes[paper]
                    landscape = orientation == "landscape" or (orientation == "auto" and im.width > im.height)
                    if landscape:
                        page_w, page_h = page_h, page_w
                    c.setPageSize((page_w, page_h))
                    box_w, box_h = max(1, page_w - 2 * margin), max(1, page_h - 2 * margin)
                    scale = min(box_w / im.width, box_h / im.height)
                    draw_w, draw_h = im.width * scale, im.height * scale
                    c.drawImage(ImageReader(im), (page_w - draw_w) / 2, (page_h - draw_h) / 2, draw_w, draw_h, mask="auto")
                c.showPage()
                im.close()
        c.save()
        return
    target = output / "document.pdf"
    if op == "pdf_repair":
        password = str(options.get("password", "")).encode("utf-8")
        command(["qpdf", "--password-file=-", str(paths[0]), str(target)], stdin=password + b"\n", log_path=output.parent / "converter.log", ok=(0, 3))
        pdf_reader(target, options)
        return
    if op == "pdf_linearize":
        password = str(options.get("password", "")).encode("utf-8")
        args = ["qpdf", "--linearize"]
        if password:
            args += ["--password-file=-"]
        command(args + [str(paths[0]), str(target)], stdin=(password + b"\n") if password else None, log_path=output.parent / "converter.log", ok=(0, 3))
        pdf_reader(target, options)
        return
    reader = pdf_reader(paths[0], options)
    source_path = paths[0]
    if reader.is_encrypted and op in {"pdf_compress", "pdf_ocr", "pdf_archive"}:
        source_path = output.parent / "decrypted.pdf"
        decrypted = PdfWriter()
        decrypted.append(reader)
        decrypted.write(source_path)
    if op == "pdf_edit":
        options = {key: value for key, value in options.items() if key != "_insert_path"}
        if len(paths) > 1:
            options["_insert_path"] = str(paths[1])
        return edit_pdf(reader, paths[0], output, options)
    if op == "pdf_text":
        with (output / "text.txt").open("w", encoding="utf-8") as out:
            for page in reader.pages:
                out.write((page.extract_text() or "") + "\n")
        return
    if op == "pdf_word":
        pdf_to_word(reader, paths[0], output, options)
        return
    if op == "pdf_extract_images":
        count = 0
        for pi, page in enumerate(reader.pages):
            for im in page.images:
                count += 1
                if count > 2000:
                    raise ValueError("too_many_files")
                (output / f"page-{pi+1}-image-{count}.{Path(im.name).suffix.lstrip('.') or 'bin'}").write_bytes(im.data)
        if not count:
            raise ValueError("no_images")
        return
    if op == "pdf_images":
        fmt = choice(options, "format", "png", {"png", "jpg", "webp"})
        dpi = int(number(options, "dpi", 144, 72, 300))
        quality = number(options, "quality", 90, 1, 100)
        for i in page_selection(options.get("pages"), len(reader.pages)):
            with render_page(paths[0], i, str(options.get("password", "")), dpi / 72) as im:
                write_image(im, output / f"page-{i+1}.{fmt}", fmt, quality)
        return
    if op == "pdf_compress":
        preset = choice(options, "preset", "balanced", {"quality", "balanced", "small"})
        command(["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.7",
                 "-dPDFSETTINGS=" + {"quality": "/printer", "balanced": "/ebook", "small": "/screen"}[preset],
                 "-sOutputFile=" + str(target), source_path])
        return
    if op in {"pdf_ocr", "pdf_archive"}:
        language = choice(options, "language", "por+eng", {"por", "eng", "por+eng"})
        args = ["ocrmypdf", "--jobs", "1", "--output-type", "pdfa-2" if op == "pdf_archive" else "pdf", "-l", language]
        if options.get("force_ocr"):
            args.append("--force-ocr")
        else:
            args.append("--skip-text")
        command(args + [source_path, target], log_path=output.parent / "converter.log")
        return
    writer = PdfWriter()
    if op == "pdf_merge":
        count = 0
        for path in paths:
            source = pdf_reader(path, options)
            count += len(source.pages)
            if count > config.MAX_PAGES:
                raise ValueError("too_many_pages")
            for page in source.pages:
                writer.add_page(page)
    elif op == "pdf_split":
        for index in page_selection(options.get("pages"), len(reader.pages)):
            part = PdfWriter()
            part.add_page(reader.pages[index])
            part.write(output / f"page-{index+1}.pdf")
        return
    elif op == "pdf_forms":
        fields = options.get("fields", {})
        if not isinstance(fields, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in fields.items()):
            raise ValueError("invalid_option")
        writer.append(reader)
        if not reader.get_fields():
            raise ValueError("no_forms")
        for page in writer.pages:
            writer.update_page_form_field_values(page, fields, auto_regenerate=False)
    else:
        indices = page_selection(options.get("pages"), len(reader.pages))
        if options.get("exclude"):
            indices = [i for i in range(len(reader.pages)) if i not in indices]
        if not indices:
            raise ValueError("invalid_pages")
        for position, index in enumerate(indices, start=1):
            page = PdfWriter().add_page(reader.pages[index])
            if op == "pdf_rotate":
                page.rotate(int(choice(options, "angle", 90, {90, 180, 270})))
            if op in {"pdf_watermark", "pdf_number"}:
                page.transfer_rotation_to_content()
                w, h = float(page.mediabox.width), float(page.mediabox.height)
                buf = io.BytesIO()
                c = canvas.Canvas(buf, pagesize=(w, h))
                c.setFillColorRGB(0.35, 0.35, 0.35)
                if op == "pdf_watermark":
                    c.setFillAlpha(0.3)
                    c.setFont("Helvetica", 32)
                    c.translate(w / 2, h / 2)
                    c.rotate(35)
                    c.drawCentredString(0, 0, str(options.get("text", "Everyday Tools"))[:150])
                else:
                    c.drawCentredString(w / 2, 20, str(position))
                c.save()
                page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
            writer.add_page(page)
    if op == "pdf_protect":
        password = str(options.get("new_password", ""))
        if not 6 <= len(password) <= 128:
            raise ValueError("pdf_password")
        writer.encrypt(password, algorithm="AES-256")
    writer.write(target)


def decode_csv(path, encoding):
    raw = path.read_bytes()
    codec = {"utf-8": "utf-8", "utf-8-sig": "utf-8-sig", "latin-1": "latin-1", "cp1252": "cp1252"}[encoding]
    return raw.decode(codec)


def epub_html(path, work):
    parts = []
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith((".xhtml", ".html", ".htm"))]
        if not names or len(names) > 200:
            raise ValueError("damaged_file")
        for name in names[:80]:
            info = archive.getinfo(name)
            if info.file_size > 2_000_000:
                raise ValueError("too_large")
            raw = archive.read(name).decode("utf-8", "replace")
            parts.append(raw)
    target = work / "source.html"
    target.write_text("<html><body>" + "\n".join(parts) + "</body></html>", encoding="utf-8")
    return target


def office_jobs(paths, output, op, options):
    fmt = "pdf" if op == "office_pdf" else choice(options, "format", "xlsx", {"xlsx", "csv", "ods", "json"})
    encoding = choice(options, "encoding", "utf-8", {"utf-8", "utf-8-sig", "latin-1", "cp1252"})
    separator = choice(options, "separator", ",", {",", ";", "\t"})
    split_sheets = bool(options.get("split_sheets")) and fmt == "csv"
    profile = output.parent / "office-profile"
    log_path = output.parent / "converter.log"
    for i, path in enumerate(paths):
        work = output.parent / f"office-{i}"
        work.mkdir()
        source = path
        if path.suffix == ".md":
            import html
            text = path.read_text(encoding="utf-8", errors="replace")[:500000]
            source = work / "source.html"
            source.write_text("<pre>" + html.escape(text) + "</pre>", encoding="utf-8")
        elif path.suffix == ".epub":
            source = epub_html(path, work)
        if path.suffix == ".csv":
            text = decode_csv(path, encoding)
            source = work / "source.csv"
            source.write_text(text, encoding="utf-8")
        elif path.suffix == ".json":
            source = work / "source.csv"
            write_csv(source, json_rows(path), ",", "utf-8")
        if fmt == "json":
            table = source if source.suffix == ".csv" else None
            if table is None:
                command(["libreoffice", "-env:UserInstallation=" + profile.as_uri(), "--headless", "--nologo", "--nodefault", "--nolockcheck", "--convert-to", "csv:Text - txt - csv (StarCalc):44,34,76", "--outdir", work, source], log_path=log_path)
                produced = list(work.glob("*.csv"))
                if len(produced) != 1:
                    raise ValueError("conversion_failed")
                table = produced[0]
            dest = output / f"document-{i+1}.json"
            dest.write_text(json.dumps(csv_records(table), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            continue
        if fmt == "csv" and source.suffix == ".csv":
            dest = output / f"document-{i+1}.csv"
            text = source.read_text(encoding="utf-8", errors="replace")
            if separator != ",":
                text = text.replace(",", separator)
            dest.write_text(text, encoding="utf-8-sig" if encoding == "utf-8-sig" else encoding)
            continue
        convert = fmt
        if fmt == "csv":
            convert = "csv:Text - txt - csv (StarCalc):44,34,76"
        command(["libreoffice", "-env:UserInstallation=" + profile.as_uri(), "--headless", "--nologo", "--nodefault", "--nolockcheck", "--convert-to", convert, "--outdir", work, source], log_path=log_path)
        produced = list(work.glob("*." + fmt))
        if split_sheets and path.suffix in {".xlsx", ".ods", ".xls"}:
            book = work / "book.xlsx"
            if path.suffix != ".xlsx":
                command(["libreoffice", "-env:UserInstallation=" + profile.as_uri(), "--headless", "--nologo", "--nodefault", "--nolockcheck", "--convert-to", "xlsx", "--outdir", work, source], log_path=log_path)
                produced_xlsx = list(work.glob("*.xlsx"))
                if len(produced_xlsx) != 1:
                    raise ValueError("conversion_failed")
                book = produced_xlsx[0]
            else:
                book = path
            sheets = xlsx_sheets(book)
            if not sheets:
                raise ValueError("conversion_failed")
            for index, (name, rows) in enumerate(sheets, start=1):
                dest = output / f"sheet-{i+1}-{index}.csv"
                with dest.open("w", encoding=encoding if encoding != "utf-8-sig" else "utf-8-sig", newline="") as handle:
                    for row in rows:
                        handle.write(separator.join(csv_escape(cell, separator) for cell in row) + "\n")
            continue
        if len(produced) != 1:
            raise ValueError("conversion_failed")
        dest = output / f"document-{i+1}.{fmt}"
        if fmt == "csv":
            text = produced[0].read_text(encoding="utf-8", errors="replace")
            if separator != ",":
                text = text.replace(",", separator)
            dest.write_text(text, encoding="utf-8-sig" if encoding == "utf-8-sig" else encoding)
        else:
            shutil.move(str(produced[0]), dest)


def json_rows(path):
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("damaged_file") from exc
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list) or len(payload) > 5000:
        raise ValueError("invalid_file")
    rows = []
    headers = []
    for item in payload:
        if isinstance(item, dict):
            item = {str(key): value for key, value in item.items()}
            for key in item:
                if key not in headers:
                    headers.append(key)
            rows.append(item)
        elif isinstance(item, list):
            rows.append({str(index): value for index, value in enumerate(item)})
            for index in range(len(item)):
                if str(index) not in headers:
                    headers.append(str(index))
        else:
            raise ValueError("invalid_file")
    if not headers:
        headers = ["value"]
    return [headers] + [[("" if row.get(key) is None else str(row.get(key))) for key in headers] for row in rows]


def write_csv(path, rows, separator, encoding):
    with path.open("w", encoding=encoding if encoding != "utf-8-sig" else "utf-8-sig", newline="") as handle:
        for row in rows:
            handle.write(separator.join(csv_escape(cell, separator) for cell in row) + "\n")


def csv_records(path):
    import csv
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def csv_escape(value, separator):
    text = "" if value is None else str(value)
    if any(ch in text for ch in (separator, '"', "\n", "\r")):
        return '"' + text.replace('"', '""') + '"'
    return text


def xlsx_sheets(path):
    import zipfile
    from defusedxml import ElementTree
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.findall("m:si", ns):
                shared.append("".join(node.text or "" for node in item.findall(".//m:t", ns)))
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        sheets = []
        for sheet in workbook.findall("m:sheets/m:sheet", ns)[:40]:
            title = sheet.get("name") or "Sheet"
            rel = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = "xl/worksheets/sheet1.xml"
            rels = "xl/_rels/workbook.xml.rels"
            if rel and rels in names:
                rel_root = ElementTree.fromstring(archive.read(rels))
                for node in rel_root:
                    if node.get("Id") == rel:
                        target = "xl/" + node.get("Target", "worksheets/sheet1.xml").lstrip("/")
                        break
            if target not in names or ".." in target:
                continue
            xml = ElementTree.fromstring(archive.read(target))
            rows = []
            for row in xml.findall("m:sheetData/m:row", ns)[:5000]:
                values = []
                for cell in row.findall("m:c", ns)[:60]:
                    kind = cell.get("t")
                    raw = cell.find("m:v", ns)
                    text = raw.text if raw is not None and raw.text else ""
                    if kind == "s" and text.isdigit() and int(text) < len(shared):
                        text = shared[int(text)]
                    values.append(text)
                rows.append(values)
            sheets.append((title, rows))
        return sheets


def media_jobs(paths, output, op, options):
    threads = str(int(os.getenv("PROCESS_THREADS", "2")))
    for i, path in enumerate(paths):
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-threads", threads, "-filter_threads", threads, "-filter_complex_threads", threads,
                "-protocol_whitelist", "file,pipe", "-i", path, "-map_metadata", "-1", "-threads", threads]
        if op.startswith("audio"):
            fmt = choice(options, "format", "mp3", {"mp3", "wav", "flac", "aac", "m4a", "ogg", "opus"})
            args += ["-vn"]
            bitrate = int(number(options, "bitrate", 192, 32, 320))
            if fmt == "ogg":
                # libvorbis refuses fixed bitrates that its sample rate cannot carry,
                # so low rate sources are encoded on the quality scale instead.
                args += ["-c:a", "libvorbis", "-q:a", str(min(10, max(0, round((bitrate - 64) / 32 + 2))))]
            elif fmt == "opus":
                args += ["-c:a", "libopus", "-b:a", str(bitrate) + "k"]
            elif fmt not in {"wav", "flac"}:
                args += ["-b:a", str(bitrate) + "k"]
            if op == "audio_normalize":
                args += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
        elif op == "video_gif":
            fmt = "gif"
            args += ["-t", str(int(number(options, "duration", 10, 1, 60))), "-vf", "fps=12,scale=640:-2:flags=lanczos", "-an"]
        elif op == "video_frame":
            # Frame grabs write an image. The video branch only accepts mp4, mkv and webm,
            # so jpg, png and webp have to be handled before that check.
            at = number(options, "start", 0, 0, 24 * 3600)
            fmt = choice(options, "format", "jpg", {"jpg", "png", "webp"})
            args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", str(at),
                    "-protocol_whitelist", "file,pipe", "-i", path, "-frames:v", "1", "-map_metadata", "-1"]
        else:
            fmt = choice(options, "format", "mp4", {"mp4", "mkv", "webm"})
            preset = choice(options, "preset", "balanced", {"quality", "balanced", "small"})
            codec = choice(options, "codec", "auto", {"auto", "h264", "h265", "vp9"})
            if fmt == "webm":
                codec = "vp9"
            elif codec == "auto":
                codec = "h264"
            args += ["-c:v", {"h264": "libx264", "h265": "libx265", "vp9": "libvpx-vp9"}[codec],
                     "-crf", str({"quality": 20, "balanced": 26, "small": 32}[preset])]
            if codec == "h265":
                args += ["-x265-params", f"pools={threads}:frame-threads=1"]
            if codec == "vp9":
                args += ["-b:v", "0", "-cpu-used", "4"]
            if "resolution" in options and options["resolution"] != "original":
                res = choice(options, "resolution", "720", {"480", "720", "1080", "2160"})
                args += ["-vf", "scale=-2:" + res]
            else:
                args += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
            if options.get("fps"):
                args += ["-r", str(int(number(options, "fps", 30, 1, 60)))]
            if options.get("video_bitrate"):
                args += ["-b:v", str(int(number(options, "video_bitrate", 2000, 100, 50000))) + "k"]
            if op == "video_mute":
                args += ["-an"]
            else:
                args += ["-c:a", "libopus" if fmt == "webm" else "aac", "-b:a", "128k"]
            if fmt == "mp4":
                args += ["-movflags", "+faststart", "-pix_fmt", "yuv420p"]
        if op in {"video_trim", "audio_trim"}:
            start = number(options, "start", 0, 0, 24 * 3600)
            duration = number(options, "duration", 10, 0.2, 24 * 3600)
            args += ["-ss", str(start), "-t", str(duration)]
        command(args + [output / f"media-{i+1}.{fmt}"], log_path=output.parent / "converter.log")


def archive_member(name):
    p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or not p.parts or any(":" in part or "\x00" in part for part in p.parts):
        raise ValueError("unsafe_archive")
    return p


def limited_copy(src, dst, remaining):
    count = 0
    while chunk := src.read(min(1024 * 1024, remaining - count + 1)):
        count += len(chunk)
        if count > remaining:
            raise ValueError("archive_limit")
        dst.write(chunk)
    return count


def archive_jobs(paths, output, op, options, files):
    if op == "archive_create":
        fmt = choice(options, "format", "zip", {"zip", "tar", "gz", "7z"})
        if fmt == "gz" and len(paths) != 1:
            raise ValueError("single_file_required")
        if fmt == "zip":
            with zipfile.ZipFile(output / "files.zip", "w", compression=zipfile.ZIP_DEFLATED) as z:
                for i, p in enumerate(paths):
                    z.write(p, f"{i+1}-{files[i]['name']}")
        elif fmt == "tar":
            with tarfile.open(output / "files.tar", "w") as tar:
                for i, p in enumerate(paths):
                    tar.add(p, arcname=f"{i+1}-{files[i]['name']}", recursive=False)
        elif fmt == "gz":
            from .filenames import safe_name
            name = safe_name(files[0]["name"]) if files else "file"
            with paths[0].open("rb") as src, gzip.open(output / (name + ".gz"), "wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        else:
            import py7zr
            with py7zr.SevenZipFile(output / "files.7z", "w") as z:
                for i, p in enumerate(paths):
                    z.write(p, arcname=f"{i+1}-{files[i]['name']}")
        return
    path = paths[0]
    total = 0
    count = 0
    def extract(name, size, source):
        nonlocal total, count
        p = archive_member(name)
        count += 1
        if size < 0 or total + size > config.MAX_EXTRACT or count > 2000:
            raise ValueError("archive_limit")
        # Flatten safely with unique internal names; archive paths never reach the filesystem.
        from .filenames import safe_name
        dest = output / (str(count) + "-" + safe_name(p.name))
        with dest.open("xb") as out:
            total += limited_copy(source, out, config.MAX_EXTRACT - total)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            if len(z.infolist()) > 2000:
                raise ValueError("archive_limit")
            for info in z.infolist():
                archive_member(info.filename)
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("unsafe_archive")
                if info.is_dir():
                    continue
                if info.file_size > config.MAX_EXTRACT or info.file_size / max(1, info.compress_size) > 1000:
                    raise ValueError("archive_limit")
                with z.open(info) as src:
                    extract(info.filename, info.file_size, src)
    elif path.suffix == ".tar":
        with tarfile.open(path, "r|") as tar:
            for info in tar:
                archive_member(info.name)
                if info.isdir():
                    continue
                if not info.isfile():
                    raise ValueError("unsafe_archive")
                with tar.extractfile(info) as src:
                    extract(info.name, info.size, src)
    elif path.suffix == ".gz":
        # GZIP holds a single stream; recover the inner name from the upload, never from the header.
        inner = files[0]["name"] if files else "file"
        inner = inner[:-3] if inner.lower().endswith(".gz") else inner
        with gzip.open(path, "rb") as src:
            extract(inner or "file", 0, src)
    else:
        import py7zr
        from py7zr.io import WriterFactory, Py7zIO
        class Sink(Py7zIO):
            def __init__(self, name):
                nonlocal count
                count += 1
                from .filenames import safe_name
                self.file = (output / (str(count) + "-" + safe_name(archive_member(name).name))).open("w+b")
            def write(self, data):
                nonlocal total
                total += len(data)
                if total > config.MAX_EXTRACT:
                    raise ValueError("archive_limit")
                return self.file.write(data)
            def read(self, size=None):
                return self.file.read(-1 if size is None else size)
            def seek(self, offset, whence=0):
                return self.file.seek(offset, whence)
            def flush(self):
                self.file.flush()
            def size(self):
                return os.fstat(self.file.fileno()).st_size
        class Factory(WriterFactory):
            def __init__(self):
                self.sinks = []
            def create(self, filename):
                sink = Sink(filename)
                self.sinks.append(sink)
                return sink
        factory = Factory()
        try:
            with py7zr.SevenZipFile(path, "r") as z:
                infos = z.list()
                if len(infos) > 2000 or sum(i.uncompressed for i in infos) > config.MAX_EXTRACT:
                    raise ValueError("archive_limit")
                for info in infos:
                    archive_member(info.filename)
                    if info.is_symlink:
                        raise ValueError("unsafe_archive")
                z.extractall(factory=factory)
        finally:
            for sink in factory.sinks:
                sink.file.close()


def process(row, folder, rename=True):
    options, files = json.loads(row["options"]), json.loads(row["files"])
    paths = [folder / "input" / f"{i}.{f['ext']}" for i, f in enumerate(files)]
    output = folder / "output"
    output.mkdir(exist_ok=True)
    op = row["operation"]
    if op in {"compress_target", "clean_share", "scan_pdf", "pdf_find_pii", "pdf_redact_pii", "recipe"}:
        if op == "compress_target":
            from .extra import compress_target
            compress_target(paths, output, options, files)
        elif op == "clean_share":
            from .extra import clean_share
            clean_share(paths, output, files)
        elif op == "scan_pdf":
            from .extra import scan_pdf
            scan_pdf(paths, output, options)
        elif op == "pdf_find_pii":
            from .extra import find_pdf_pii
            find_pdf_pii(paths, output, options)
        elif op == "pdf_redact_pii":
            from .extra import redact_pdf_pii
            redact_pdf_pii(paths, output, options)
        else:
            from .extra import run_recipe
            run_recipe(row, folder)
    elif op.startswith("pdf_") or op == "images_pdf":
        pdf_jobs(paths, output, op, options)
    elif op.startswith("image_"):
        image_jobs(paths, output, op, options)
    elif op == "cad_pdf":
        from .cad import cad_pdf
        cad_pdf(paths, output, options)
    elif op in {"office_pdf", "sheet_convert"}:
        office_jobs(paths, output, op, options)
    elif op.startswith(("video_", "audio_")):
        media_jobs(paths, output, op, options)
        report_progress(folder, 90, "encoding")
    elif op.startswith("archive_"):
        archive_jobs(paths, output, op, options, files)
    else:
        raise ValueError("unsupported_operation")
    produced = sorted(p for p in output.iterdir() if p.is_file())
    if not produced:
        raise ValueError("conversion_failed")
    if rename:
        rename_outputs(produced, files, output)
    produced = sorted(p for p in output.iterdir() if p.is_file())
    if len(produced) > 1:
        with zipfile.ZipFile(output / "all-files.zip", "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in produced:
                z.write(p, p.name)
    outputs = [{"path": p.name, "name": p.name, "size": p.stat().st_size} for p in sorted(output.iterdir()) if p.is_file()]
    report_progress(folder, 100, "done")
    (folder / "result.json").write_text(json.dumps(outputs), encoding="utf-8")


def rename_outputs(produced, files, output):
    from .filenames import safe_name
    if not files:
        return
    original = safe_name(files[0]["name"])
    stem = Path(original).stem or "ficheiro"
    if len(produced) == 1:
        source = produced[0]
        if source.suffix == ".gz":
            dest_name = original if original.lower().endswith(".gz") else original + ".gz"
        else:
            dest_name = f"{stem}{source.suffix}"
        dest = output / dest_name
        if dest != source:
            if dest.exists():
                dest.unlink()
            source.rename(dest)
        return
    for index, path in enumerate(produced, start=1):
        dest = output / f"{stem}-{index}{path.suffix}"
        if dest != path:
            if dest.exists():
                dest.unlink()
            path.rename(dest)
