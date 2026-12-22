# /// script
# requires-python = "==3.13.*"
# dependencies = ["markitdown[pdf,docx,pptx,xlsx]==0.1.10", "pymupdf4llm==2.3", "pymupdf==2.3"]
# ///
import argparse
import base64
import json
import re
import sys
from collections import Counter
from pathlib import Path

from common import emit, fail, redact, stdout_to_stderr, user_path, work_dir, write_chunks

MAX_FIGURES = 20
FIGURE_EDGE, SCAN_EDGE = 1200, 1568
MIN_FIGURE_SHARE = 0.05
MIN_DRAWINGS = 20
SCAN_TEXT_CHARS = 40
MAX_OUTPUT_CHARS = 2000
PLAIN_SUFFIXES_NEEDING_CONVERSION = (".html", ".htm", ".xml")


def notebook(path: Path, out: Path) -> tuple[str, list[str]]:
    parts, figures = [], []
    for n, cell in enumerate(json.loads(path.read_text(encoding="utf-8"))["cells"], 1):
        source = "".join(cell["source"])
        parts.append(f"<!-- cell {n} -->\n" + (source if cell["cell_type"] == "markdown" else f"```\n{source}\n```"))
        for output in cell.get("outputs", []):
            data = output.get("data", {})
            text = "".join(output.get("text") or data.get("text/plain") or output.get("traceback") or [])
            if text:
                parts.append(f"Output:\n```\n{re.sub(chr(27) + r'\[[0-9;]*m', '', text)[:MAX_OUTPUT_CHARS]}\n```")
            if "image/png" in data and len(figures) < MAX_FIGURES:
                target = out / "figures" / f"cell-{n:04d}-{len(figures) + 1:02d}.png"
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(base64.b64decode("".join(data["image/png"])))
                figures.append(str(target))
    return "\n\n".join(parts), figures


def figure_shares(doc, pages: list[int]) -> dict[int, float]:
    uses = Counter(xref for n in pages for xref in {image[0] for image in doc[n].get_images()})
    repeated = {xref for xref, count in uses.items() if count > max(3, len(pages) * 0.2)}
    shares = {}
    for n in pages:
        page = doc[n]
        area = abs(page.rect) or 1
        images = sum(abs(rect & page.rect) for image in page.get_images() if image[0] not in repeated for rect in page.get_image_rects(image[0]))
        drawings = page.get_drawings()
        drawn = 0.0
        if len(drawings) >= MIN_DRAWINGS:
            left, top, right, bottom = zip(*(drawing["rect"] for drawing in drawings))
            drawn = abs(type(page.rect)(min(left), min(top), max(right), max(bottom)) & page.rect)
        shares[n] = max(images, drawn) / area
    return shares


def pdf(path: Path, first: int, last: int | None, out: Path) -> tuple[str, list[str], dict]:
    import pymupdf

    with stdout_to_stderr():
        import pymupdf4llm

    doc = pymupdf.open(path)
    if doc.needs_pass:
        fail("pdf is password-protected", locked=True)
    last = min(last or doc.page_count, doc.page_count)
    pages = list(range(first - 1, last))
    with stdout_to_stderr():
        parts = pymupdf4llm.to_markdown(doc, pages=pages, page_chunks=True)
    text = "\n\n".join(f"<!-- page {p['metadata'].get('page', i + first)} -->\n{p['text']}" for i, p in enumerate(parts))
    shares = figure_shares(doc, pages)
    scanned = {n for n in pages if shares[n] > 0.5 and len(doc[n].get_text().strip()) < SCAN_TEXT_CHARS}
    candidates = sorted((n for n in pages if n in scanned or shares[n] >= MIN_FIGURE_SHARE), key=lambda n: (n not in scanned, -shares[n]))
    figures = []
    figdir = out / "figures"
    for n in sorted(candidates[:MAX_FIGURES]):
        page = doc[n]
        zoom = (SCAN_EDGE if n in scanned else FIGURE_EDGE) / max(page.rect.width, page.rect.height)
        figdir.mkdir(exist_ok=True)
        target = figdir / f"page-{n + 1:04d}.png"
        page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(target)
        figures.append(str(target))
    return text, figures, {"scanned_pages": len(scanned), "figure_pages_not_rendered": sorted(n + 1 for n in candidates[MAX_FIGURES:])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--id", required=True)
    ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--last", type=int)
    a = ap.parse_args()
    path = user_path(a.path)
    out = work_dir(a.id)
    figures, notes = [], {}
    for old in (out / "figures").glob("*.png"):
        old.unlink()
    if path.suffix.lower() == ".pdf" or path.open("rb").read(4) == b"%PDF":
        text, figures, notes = pdf(path, a.first, a.last, out)
    elif path.suffix.lower() == ".ipynb":
        text, figures = notebook(path, out)
    else:
        try:
            text = path.read_text(encoding="utf-8")
            if path.suffix.lower() in PLAIN_SUFFIXES_NEEDING_CONVERSION or "\x00" in text:
                raise UnicodeDecodeError("utf-8", b"", 0, 1, "convert")
        except UnicodeDecodeError:
            from markitdown import MarkItDown

            try:
                text = MarkItDown().convert(str(path)).text_content
            except Exception as e:
                fail(f"could not convert: {e}")
    if not text.strip() and not figures:
        emit({"ok": True, "empty": True})
        return
    text, secrets = redact(text)
    (out / "text.md").write_text(text, encoding="utf-8")
    emit({"ok": True, "text": str(out / "text.md"), "chunks": write_chunks(text, out / "chunks"), "figures": figures, **notes, "secrets_redacted": secrets})


if __name__ == "__main__":
    sys.exit(main())
