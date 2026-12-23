"""Rewrite existing PDF text in the content stream.

Original glyphs are removed from the page operators. Replacement text reuses the
embedded font when that font can encode every new character; otherwise a bundled
Liberation or DejaVu face is embedded. Pages are not rasterised.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import pikepdf
from pikepdf import parse_content_stream, unparse_content_stream
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT_FILES = {
    ("sans", False, False): "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ("sans", True, False): "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ("sans", False, True): "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
    ("sans", True, True): "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
    ("serif", False, False): "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    ("serif", True, False): "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    ("serif", False, True): "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
    ("serif", True, True): "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",
    ("mono", False, False): "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ("mono", True, False): "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ("mono", False, True): "/usr/share/fonts/truetype/liberation/LiberationMono-Italic.ttf",
    ("mono", True, True): "/usr/share/fonts/truetype/liberation/LiberationMono-BoldItalic.ttf",
}
FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _mul(m, n):
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2, a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def _point(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def _parse_tounicode(stream):
    text = stream.read_bytes().decode("latin1", "replace")
    mapping = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            mapping[int(src, 16)] = bytes.fromhex(dst).decode("utf-16-be", "replace")
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for start, end, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            base = int(dst, 16)
            for code in range(int(start, 16), int(end, 16) + 1):
                mapping[code] = chr(base + code - int(start, 16))
    return mapping


class FontInfo:
    def __init__(self, name, font):
        self.name = str(name)
        self.font = font
        self.base = str(font.get("/BaseFont", name)).lstrip("/")
        self.subtype = str(font.get("/Subtype", ""))
        self.encoding = str(font.get("/Encoding", ""))
        self.two_byte = self.subtype == "/Type0" or "Identity" in self.encoding
        self.to_unicode = {}
        if "/ToUnicode" in font:
            self.to_unicode = _parse_tounicode(font["/ToUnicode"])
        self.widths = {}
        self.default_width = 500
        target = font
        if self.subtype == "/Type0" and "/DescendantFonts" in font:
            target = font["/DescendantFonts"][0]
            self.default_width = float(target.get("/DW", 1000))
            raw = target.get("/W", [])
            index = 0
            while index < len(raw):
                start = int(raw[index])
                nxt = raw[index + 1]
                if isinstance(nxt, pikepdf.Array):
                    for offset, width in enumerate(nxt):
                        self.widths[start + offset] = float(width)
                    index += 2
                else:
                    end = int(nxt)
                    width = float(raw[index + 2])
                    for code in range(start, end + 1):
                        self.widths[code] = width
                    index += 3
        elif "/Widths" in font and "/FirstChar" in font:
            first = int(font["/FirstChar"])
            for offset, width in enumerate(font["/Widths"]):
                self.widths[first + offset] = float(width)
        descriptor = target.get("/FontDescriptor", {})
        flags = int(descriptor.get("/Flags", 0) or 0)
        self.bold = "Bold" in self.base or bool(flags & 262144)
        self.italic = "Italic" in self.base or "Oblique" in self.base or abs(float(descriptor.get("/ItalicAngle", 0) or 0)) > 0.1
        lower = self.base.lower()
        if "courier" in lower or "mono" in lower:
            self.family = "mono"
        elif "times" in lower or "serif" in lower or "roman" in lower:
            self.family = "serif"
        else:
            self.family = "sans"
        self.reverse = {value: key for key, value in self.to_unicode.items()}

    def decode(self, raw):
        data = bytes(raw)
        chars = []
        codes = []
        if self.two_byte:
            for index in range(0, len(data) - 1, 2):
                code = int.from_bytes(data[index:index + 2], "big")
                codes.append(code)
                chars.append(self.to_unicode.get(code, ""))
        else:
            for code in data:
                codes.append(code)
                if code in self.to_unicode:
                    chars.append(self.to_unicode[code])
                else:
                    chars.append(bytes([code]).decode("cp1252", "replace"))
        return "".join(chars), codes

    def width(self, codes, size):
        total = 0
        for code in codes:
            total += self.widths.get(code, self.default_width)
        return total * size / 1000

    def encode(self, text):
        out = bytearray()
        for char in text:
            if char in self.reverse:
                code = self.reverse[char]
            elif not self.to_unicode and not self.two_byte:
                try:
                    code = char.encode("cp1252")[0]
                except UnicodeEncodeError:
                    return None
            else:
                return None
            if self.two_byte:
                out += int(code).to_bytes(2, "big")
            else:
                if code > 255:
                    return None
                out.append(code)
        return bytes(out)


def _fonts(resources):
    found = {}
    if resources is None or "/Font" not in resources:
        return found
    for name, font in resources["/Font"].items():
        found[str(name)] = FontInfo(name, font)
    return found


def _shows_in(instructions, resources, ctm, owner, shows, depth=0):
    fonts = _fonts(resources)
    stack = []
    tm = (1, 0, 0, 1, 0, 0)
    tlm = tm
    font = None
    size = 12
    leading = 0
    fill = (0, 0, 0)
    for index, (operands, operator) in enumerate(instructions):
        op = str(operator)
        if op == "q":
            stack.append(ctm)
        elif op == "Q" and stack:
            ctm = stack.pop()
        elif op == "cm" and len(operands) == 6:
            ctm = _mul(ctm, tuple(float(v) for v in operands))
        elif op == "Do" and operands and depth < 4 and resources is not None and "/XObject" in resources:
            target = resources["/XObject"].get(operands[0])
            if target is not None and str(target.get("/Subtype", "")) == "/Form":
                matrix = tuple(float(v) for v in target.get("/Matrix", [1, 0, 0, 1, 0, 0]))
                form_resources = target.get("/Resources", resources)
                _shows_in(list(parse_content_stream(target)), form_resources, _mul(ctm, matrix), target, shows, depth + 1)
        elif op == "BT":
            tm = tlm = (1, 0, 0, 1, 0, 0)
        elif op == "Tf" and len(operands) >= 2:
            font = fonts.get(str(operands[0]))
            size = float(operands[1])
        elif op == "TL" and operands:
            leading = float(operands[0])
        elif op == "Tm" and len(operands) == 6:
            tm = tlm = tuple(float(v) for v in operands)
        elif op == "Td" and len(operands) == 2:
            tlm = _mul(tlm, (1, 0, 0, 1, float(operands[0]), float(operands[1])))
            tm = tlm
        elif op == "TD" and len(operands) == 2:
            leading = -float(operands[1])
            tlm = _mul(tlm, (1, 0, 0, 1, float(operands[0]), float(operands[1])))
            tm = tlm
        elif op == "T*":
            tlm = _mul(tlm, (1, 0, 0, 1, 0, -leading))
            tm = tlm
        elif op in {"rg", "RG"} and len(operands) == 3:
            fill = tuple(float(v) for v in operands)
        elif op == "g" and operands:
            fill = (float(operands[0]),) * 3
        elif op in {"Tj", "TJ", "'", '"'} and font is not None:
            if op == "'":
                tlm = _mul(tlm, (1, 0, 0, 1, 0, -leading))
                tm = tlm
            raw = b""
            if op == "TJ":
                for item in operands[0]:
                    if isinstance(item, pikepdf.String):
                        raw += bytes(item)
            elif operands:
                raw = bytes(operands[-1] if op == '"' else operands[0])
            text, codes = font.decode(raw)
            x, y = _point(_mul(ctm, tm), 0, 0)
            width = font.width(codes, size)
            shows.append({
                "index": index,
                "text": text,
                "x": x,
                "y": y,
                "w": width,
                "size": size,
                "font": font,
                "color": fill,
                "owner": owner,
                "instructions": instructions,
            })
            tm = _mul(tm, (1, 0, 0, 1, width, 0))


def _widget_shows(page, shows):
    for annot in page.get("/Annots", []) or []:
        if str(annot.get("/Subtype", "")) != "/Widget" or "/AP" not in annot or "/N" not in annot["/AP"]:
            continue
        appearance = annot["/AP"]["/N"]
        if not isinstance(appearance, pikepdf.Stream):
            continue
        rect = [float(v) for v in annot.get("/Rect", [0, 0, 0, 0])]
        left, bottom = min(rect[0], rect[2]), min(rect[1], rect[3])
        matrix = tuple(float(v) for v in appearance.get("/Matrix", [1, 0, 0, 1, 0, 0]))
        ctm = _mul((1, 0, 0, 1, left, bottom), matrix)
        before = len(shows)
        resources = appearance.get("/Resources", page.get("/Resources", {}))
        _shows_in(list(parse_content_stream(appearance)), resources, ctm, appearance, shows)
        for show in shows[before:]:
            show["field"] = annot


def _shows(page):
    instructions = list(parse_content_stream(page))
    shows = []
    _shows_in(instructions, page.get("/Resources", {}), (1, 0, 0, 1, 0, 0), page, shows)
    _widget_shows(page, shows)
    return instructions, shows


def _box(edit, width, height):
    x = float(edit.get("x", 0)) * width
    top = float(edit.get("y", 0)) * height
    w = float(edit.get("w", 0)) * width
    h = float(edit.get("h", 0)) * height
    return x, height - top - h, w, h


def _hits(show, box, original):
    x, y, w, h = box
    baseline_inside = (x - 2) <= show["x"] <= (x + w + 2) and (y - 2) <= show["y"] <= (y + h + show["size"])
    if not baseline_inside:
        return False
    if original:
        compact = re.sub(r"\s+", "", original)
        shown = re.sub(r"\s+", "", show["text"])
        return shown != "" and (shown in compact or compact in shown or shown == compact)
    return True


def _fallback_path(font):
    path = FONT_FILES.get((font.family, font.bold, font.italic), FONT_FILES[("sans", False, False)])
    if Path(path).is_file():
        return path
    return FALLBACK


def _register(path):
    name = "Edit" + Path(path).stem.replace("-", "")
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, path))
    return name


def _wrap(text, face, size, width):
    lines = []
    for paragraph in text.splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            trial = current + " " + word
            if pdfmetrics.stringWidth(trial, face, size) <= width:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def redact_text(source, destination, boxes, password=""):
    pdf = pikepdf.open(source, password=password or "")
    handled = set()
    by_page = {}
    for box in boxes:
        by_page.setdefault(int(box.get("page", 1)), []).append(box)
    for page_number, page_boxes in by_page.items():
        if page_number < 1 or page_number > len(pdf.pages):
            raise ValueError("invalid_option")
        page = pdf.pages[page_number - 1]
        if int(page.get("/Rotate", 0) or 0) % 360:
            continue
        crop = [float(value) for value in page.cropbox]
        left, bottom, right, top = crop
        width, height = right - left, top - bottom
        instructions, shows = _shows(page)
        if not shows and any(str(operator) in {"Tj", "TJ", "'", '"'} for _, operator in instructions):
            continue
        drop = set()
        rects = []
        for box in page_boxes:
            rx = left + float(box.get("x", 0)) * width
            rh = float(box.get("h", 0)) * height
            ry = top - (float(box.get("y", 0)) * height) - rh
            rw = float(box.get("w", 0)) * width
            rects.append((rx, ry, rw, rh))
            for show in shows:
                overlaps = show["x"] < rx + rw and show["x"] + show["w"] > rx and show["y"] < ry + rh and show["y"] + show["size"] > ry
                if overlaps:
                    drop.add(show["index"])
        rewritten = []
        for index, (operands, operator) in enumerate(instructions):
            if index not in drop:
                rewritten.append((operands, operator))
                continue
            show = next(item for item in shows if item["index"] == index)
            rewritten.append(([show["w"], 0], pikepdf.Operator("Td")))
        for rx, ry, rw, rh in rects:
            rewritten.append(([], pikepdf.Operator("q")))
            rewritten.append(([0, 0, 0], pikepdf.Operator("rg")))
            rewritten.append(([rx, ry, rw, rh], pikepdf.Operator("re")))
            rewritten.append(([], pikepdf.Operator("f")))
            rewritten.append(([], pikepdf.Operator("Q")))
        page.Contents = pdf.make_stream(unparse_content_stream(rewritten))
        handled.add(page_number)
    pdf.save(destination)
    pdf.close()
    return handled


def _line_groups(shows):
    groups = []
    for show in shows:
        if groups and abs(groups[-1][-1]["y"] - show["y"]) <= max(groups[-1][-1]["size"], show["size"]) * 0.35 and show["x"] + 1 >= groups[-1][-1]["x"]:
            groups[-1].append(show)
        else:
            groups.append([show])
    return groups


def replace_all(source, destination, find, replacement, password=""):
    if not find or len(find) > 200 or len(replacement) > 1000:
        raise ValueError("invalid_option")
    pdf = pikepdf.open(source, password=password or "")
    overlays = {}
    for page_number, page in enumerate(pdf.pages, start=1):
        instructions, shows = _shows(page)
        planned = {}
        for line in _line_groups(shows):
            joined = "".join(show["text"] for show in line)
            if find not in joined:
                continue
            offsets = []
            cursor = 0
            for show in line:
                offsets.append((cursor, cursor + len(show["text"]), show))
                cursor += len(show["text"])
            start = 0
            pieces = {show["index"]: show["text"] for show in line}
            while True:
                at = joined.find(find, start)
                if at < 0:
                    break
                end = at + len(find)
                involved = [show for left, right, show in offsets if left < end and right > at]
                if len(involved) == 1:
                    show = involved[0]
                    pieces[show["index"]] = pieces[show["index"]].replace(find, replacement, 1)
                else:
                    first, last = involved[0], involved[-1]
                    prefix = first["text"][: max(0, at - next(left for left, _, show in offsets if show is first))]
                    suffix_at = end - next(left for left, _, show in offsets if show is last)
                    suffix = last["text"][max(0, suffix_at) :]
                    pieces[first["index"]] = prefix + replacement
                    for show in involved[1:-1]:
                        pieces[show["index"]] = ""
                    if last is not first:
                        pieces[last["index"]] = suffix
                    joined = "".join(pieces[show["index"]] for show in line)
                    offsets = []
                    cursor = 0
                    for show in line:
                        offsets.append((cursor, cursor + len(pieces[show["index"]]), show))
                        cursor += len(pieces[show["index"]])
                    start = at + len(replacement)
                    continue
                start = at + len(find)
            for show in line:
                if pieces[show["index"]] != show["text"]:
                    planned[show["index"]] = (show, pieces[show["index"]])
        if not planned:
            continue
        rewritten = []
        for index, (operands, operator) in enumerate(instructions):
            item = planned.get(index)
            if item is None:
                rewritten.append((operands, operator))
                continue
            show, new_text = item
            encoded = show["font"].encode(new_text) if new_text else b""
            if encoded is not None:
                rewritten.append(([pikepdf.String(encoded)], pikepdf.Operator("Tj")))
            else:
                rewritten.append(([show["w"], 0], pikepdf.Operator("Td")))
                if new_text:
                    overlays.setdefault(page_number, []).append({
                        "text": new_text,
                        "x": show["x"],
                        "y": show["y"],
                        "w": max(show["w"], 12),
                        "size": show["size"],
                        "color": show["color"],
                        "font": show["font"],
                        "leading": show["size"] * 1.2,
                        "align": "left",
                        "wrap": False,
                    })
        page.Contents = pdf.make_stream(unparse_content_stream(rewritten))
    if overlays:
        _paint(pdf, overlays)
    pdf.save(destination)
    pdf.close()


def _drawing_box(ctm, page_height):
    corners = [_point(ctm, x, y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
    xs = [point[0] for point in corners]
    ys = [point[1] for point in corners]
    left, right = min(xs), max(xs)
    bottom, top = min(ys), max(ys)
    return left, page_height - top, right - left, top - bottom


def move_drawings(source, destination, moves, password=""):
    pdf = pikepdf.open(source, password=password or "")
    by_page = {}
    for move in moves:
        by_page.setdefault(int(move.get("page", 1)), []).append(move)
    for page_number, page_moves in by_page.items():
        if page_number < 1 or page_number > len(pdf.pages):
            raise ValueError("invalid_option")
        page = pdf.pages[page_number - 1]
        height = float(page.cropbox[3] - page.cropbox[1])
        width = float(page.cropbox[2] - page.cropbox[0])
        instructions = list(parse_content_stream(page))
        ctm = (1, 0, 0, 1, 0, 0)
        stack = []
        last_cm = None
        for index, (operands, operator) in enumerate(instructions):
            op = str(operator)
            if op == "q":
                stack.append(ctm)
            elif op == "Q" and stack:
                ctm = stack.pop()
            elif op == "cm" and len(operands) == 6:
                ctm = _mul(ctm, tuple(float(value) for value in operands))
                last_cm = index
            elif op == "Do" and last_cm is not None:
                left, top, box_w, box_h = _drawing_box(ctm, height)
                for move in page_moves:
                    source_box = (
                        float(move.get("fromX", 0)) * width,
                        float(move.get("fromY", 0)) * height,
                        float(move.get("fromW", 0)) * width,
                        float(move.get("fromH", 0)) * height,
                    )
                    if abs(left - source_box[0]) > 3 or abs(top - source_box[1]) > 3:
                        continue
                    dx = (float(move.get("x", 0)) - float(move.get("fromX", 0))) * width
                    dy = (float(move.get("fromY", 0)) - float(move.get("y", 0))) * height
                    operands_cm, cm_op = instructions[last_cm]
                    values = [float(value) for value in operands_cm]
                    values[4] += dx
                    values[5] += dy
                    instructions[last_cm] = (values, cm_op)
                    move["done"] = True
                    break
        if any(not move.get("done") for move in page_moves):
            pdf.close()
            raise ValueError("conversion_failed")
        page.Contents = pdf.make_stream(unparse_content_stream(instructions))
    pdf.save(destination)
    pdf.close()


def rewrite_text(source, destination, edits, password=""):
    pdf = pikepdf.open(source, password=password or "")
    overlays = {}
    for edit in edits:
        page_number = int(edit.get("page", 1))
        if page_number < 1 or page_number > len(pdf.pages):
            raise ValueError("invalid_option")
        page = pdf.pages[page_number - 1]
        width = float(page.cropbox[2] - page.cropbox[0])
        height = float(page.cropbox[3] - page.cropbox[1])
        box = _box(edit, width, height)
        original = str(edit.get("original", ""))
        instructions, shows = _shows(page)
        matched = [show for show in shows if _hits(show, box, original)]
        if not matched and original:
            matched = [show for show in shows if re.sub(r"\s+", "", show["text"]) and re.sub(r"\s+", "", show["text"]) in re.sub(r"\s+", "", original)]
        if not matched:
            continue
        owner = matched[0].get("owner", page)
        matched = [show for show in matched if show.get("owner", page).objgen == owner.objgen]
        instructions = matched[0].get("instructions", instructions)
        font = matched[0]["font"]
        size = float(edit.get("size") or matched[0]["size"])
        color = matched[0]["color"]
        if isinstance(edit.get("color"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", edit["color"]):
            color = tuple(int(edit["color"][i:i + 2], 16) / 255 for i in (1, 3, 5))
        new_text = str(edit.get("text", ""))[:1000]
        encoded = font.encode(new_text) if "\n" not in new_text and not edit.get("wrap") else None
        same_line = len(matched) == 1 and encoded is not None and not edit.get("wrap")
        drop = {show["index"] for show in matched}
        rewritten = []
        for index, (operands, operator) in enumerate(instructions):
            if index not in drop:
                rewritten.append((operands, operator))
                continue
            show = next(item for item in matched if item["index"] == index)
            if same_line and index == matched[0]["index"]:
                rewritten.append(([pikepdf.String(encoded)], pikepdf.Operator("Tj")))
            else:
                # Keep later relative moves in place after the glyphs are gone.
                rewritten.append(([show["w"], 0], pikepdf.Operator("Td")))
        stream = pdf.make_stream(unparse_content_stream(rewritten))
        if owner.objgen == page.objgen:
            page.Contents = stream
        else:
            owner.write(unparse_content_stream(rewritten))
            field = matched[0].get("field")
            if field is not None:
                field["/V"] = pikepdf.String(new_text)
                if "/Parent" in field:
                    field["/Parent"]["/V"] = pikepdf.String(new_text)
        if not same_line and new_text:
            overlays.setdefault(page_number, []).append({
                "text": new_text,
                "x": matched[0]["x"],
                "y": matched[0]["y"],
                "w": max(box[2], matched[0]["w"]),
                "size": size,
                "color": color,
                "font": font,
                "leading": float(edit.get("leading") or size * 1.2),
                "align": edit.get("align") if edit.get("align") in {"left", "center", "right", "justify"} else "left",
                "wrap": bool(edit.get("wrap")),
            })
    if overlays:
        _paint(pdf, overlays)
    pdf.save(destination)
    pdf.close()


def _paint(pdf, overlays):
    for page_number, items in overlays.items():
        page = pdf.pages[page_number - 1]
        width = float(page.cropbox[2] - page.cropbox[0])
        height = float(page.cropbox[3] - page.cropbox[1])
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(width, height))
        for item in items:
            path = _fallback_path(item["font"])
            face = _register(path)
            c.setFillColorRGB(*item["color"])
            c.setFont(face, item["size"])
            lines = _wrap(item["text"], face, item["size"], item["w"]) if item["wrap"] else item["text"].splitlines() or [item["text"]]
            y = item["y"]
            for line in lines:
                line_width = pdfmetrics.stringWidth(line, face, item["size"])
                x = item["x"]
                if item["align"] == "center":
                    x += max(0, (item["w"] - line_width) / 2)
                elif item["align"] == "right":
                    x += max(0, item["w"] - line_width)
                if item["align"] == "justify" and line != lines[-1] and " " in line:
                    words = line.split()
                    extra = max(0, item["w"] - line_width)
                    gap = extra / (len(words) - 1)
                    cursor = item["x"]
                    space = pdfmetrics.stringWidth(" ", face, item["size"])
                    for word in words:
                        c.drawString(cursor, y, word)
                        cursor += pdfmetrics.stringWidth(word, face, item["size"]) + space + gap
                else:
                    c.drawString(x, y, line)
                y -= item["leading"]
        c.save()
        overlay = pikepdf.open(io.BytesIO(buf.getvalue()))
        page.add_overlay(overlay.pages[0])
        overlay.close()
