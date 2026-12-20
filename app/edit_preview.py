"""Render one page after the editor's content-stream text replacements."""
import json
import sys
from pathlib import Path

from . import config
from .isolation import isolate
from .pdf_text import rewrite_text
from .processors import render_page


def render_preview(folder: Path):
    options = json.loads((folder / "options.json").read_text(encoding="utf-8"))
    source = folder / "input.pdf"
    rewritten = folder / "rewritten.pdf"
    replacements = [
        item for item in options.get("annotations", [])
        if isinstance(item, dict) and item.get("type") == "replace" and (item.get("original") or item.get("text"))
    ]
    if replacements:
        rewrite_text(source, rewritten, replacements, str(options.get("password", "")))
    else:
        rewritten = source
    page_number = int(options.get("page", 1))
    image = render_page(rewritten, page_number - 1, str(options.get("password", "")), scale=1.4)
    image.save(folder / "page.png", "PNG")
    image.close()


def main():
    folder = Path(sys.argv[1])
    isolate(folder, config.MODELS)
    render_preview(folder)


if __name__ == "__main__":
    main()
