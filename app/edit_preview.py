"""Render one page after the editor's content-stream text replacements."""
import json
import sys
from pathlib import Path

from . import config
from .isolation import isolate
from .pdf_text import redact_text, rewrite_text
from .processors import render_page


def render_preview(folder: Path):
    options = json.loads((folder / "options.json").read_text(encoding="utf-8"))
    source = folder / "input.pdf"
    rewritten = folder / "rewritten.pdf"
    password = str(options.get("password", ""))
    annotations = options.get("annotations", [])
    replacements = [
        item for item in annotations
        if isinstance(item, dict) and item.get("type") == "replace" and (item.get("original") or item.get("text"))
    ]
    redacts = [
        item for item in annotations
        if isinstance(item, dict) and item.get("type") == "redact"
    ]
    current = source
    if replacements:
        rewrite_text(current, rewritten, replacements, password)
        current = rewritten
    if redacts:
        redacted = folder / "redacted.pdf"
        redact_text(current, redacted, redacts, password)
        current = redacted
    page_number = int(options.get("page", 1))
    image = render_page(current, page_number - 1, password, scale=1.4)
    image.save(folder / "page.png", "PNG")
    image.close()


def main():
    folder = Path(sys.argv[1])
    isolate(folder, config.MODELS)
    render_preview(folder)


if __name__ == "__main__":
    main()
