# /// script
# requires-python = "==3.13.*"
# dependencies = ["markitdown[pdf,docx,pptx,xlsx]==0.1.10", "pymupdf4llm==2.3", "pymupdf==2.3"]
# ///
import argparse
import sys
from pathlib import Path

from common import emit, fail, redact, stdout_to_stderr, work_dir, write_chunks

MAX_FIGURES = 20
MAX_EDGE = 1568


def pdf(path: Path, first: int, last: int | None, out: Path) -> tuple[str, list[str]]:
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
    figures = []
    figdir = out / "figures"
    for n in pages:
        if len(figures) >= MAX_FIGURES:
            break
        page = doc[n]
        if not page.get_images() and len(page.get_drawings()) < 20:
            continue
        zoom = MAX_EDGE / max(page.rect.width, page.rect.height)
        figdir.mkdir(exist_ok=True)
        target = figdir / f"page-{n + 1:04d}.png"
        page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(target)
        figures.append(str(target))
    return text, figures


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--id", required=True)
    ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--last", type=int)
    a = ap.parse_args()
    path = Path(a.path)
    out = work_dir(a.id)
    figures = []
    if path.suffix.lower() == ".pdf" or path.open("rb").read(4) == b"%PDF":
        text, figures = pdf(path, a.first, a.last, out)
    else:
        try:
            text = path.read_text(encoding="utf-8")
            if path.suffix.lower() in (".html", ".htm", ".xml") or "\x00" in text:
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
    chunks = write_chunks(text, out / "chunks")
    emit({"ok": True, "chars": len(text), "chunks": chunks, "figures": figures, "secrets_redacted": secrets})


if __name__ == "__main__":
    sys.exit(main())
