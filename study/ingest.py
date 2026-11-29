"""PDF/text ingestion: pymupdf text extraction -> chunks -> embeddings -> SQLite.

Usage:
    uv run python -m study.ingest path\\to\\book.pdf [more.pdf ...] [--force]
    uv run python -m study.ingest path\\to\\transcript.txt   # M6c transcripts
    uv run python -m study.ingest --reindex        # after changing models
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import replace
from pathlib import Path

from .chunking import chunk_pages, clean_title, embed_text
from .embeddings import StudyError
from .store import StudyStore

TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}
AUDIO_VIDEO_EXTENSIONS = {
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".wma",
    ".mp4", ".mov", ".mkv", ".webm",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _ocr_page(page) -> str:
    """Best-effort OCR of one scanned page via latex_ocr (M6c, optional deps).

    pix2tex is formula-focused, so results on text pages may be partial —
    that is still better than an unreadable scanned PDF.
    """
    try:
        pix = page.get_pixmap(dpi=150)
    except Exception:
        return ""
    try:
        from core.tools.latex_ocr import ocr_image_bytes
    except ImportError:
        return ""
    try:
        return ocr_image_bytes(pix.tobytes("png"))
    except Exception:
        return ""


def extract_pdf(path: Path, min_chars_per_page: int = 40) -> tuple[list[str], str, int]:
    """Return (page texts, title, page count). Raises StudyError if unusable.

    Scanned pages (below min_chars_per_page) are rendered and OCR'd best-effort
    via latex_ocr (M6c); OCR'd text is appended to the page with a marker.
    """
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover
        raise StudyError("pymupdf is not installed; run `uv sync`") from exc

    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001 - bad/corrupt/encrypted PDFs vary
        raise StudyError(f"cannot open PDF '{path.name}': {exc}") from exc
    try:
        raw_pages = [page.get_text("text") for page in doc]
        meta = doc.metadata or {}
        page_count = int(doc.page_count)
        if not raw_pages:
            raise StudyError(f"'{path.name}' has no pages")
        avg_chars = sum(len(p.strip()) for p in raw_pages) / len(raw_pages)
        pages = list(raw_pages)
        ocr_pages = 0
        if avg_chars < min_chars_per_page:
            # Scanned PDF: render each page and OCR it best-effort via
            # latex_ocr (M6c). Partial results are better than none; if OCR
            # is unavailable or produces nothing, fail with a clear hint.
            for index, page in enumerate(doc):
                ocr = _ocr_page(page)
                if ocr.strip():
                    pages[index] = (
                        raw_pages[index] + f"\n[OCR page {index + 1}]\n" + ocr
                    )
                    ocr_pages += 1
            if ocr_pages == 0:
                raise StudyError(
                    f"'{path.name}' has almost no extractable text "
                    f"({avg_chars:.0f} chars/page) — probably a scanned PDF. "
                    "Install pix2tex + pillow for scanned-PDF OCR."
                )
    finally:
        doc.close()

    raw_title = str(meta.get("title") or "")
    title = clean_title(raw_title, path.stem)
    if title.strip().casefold() in {"untitled", "unknown", "document"}:
        title = clean_title("", path.stem)
    return pages, title, page_count


def extract_text_file(path: Path) -> tuple[list[str], str, int]:
    """Return (page texts, title, page count) for a plain text/markdown file.

    Form-feed characters act as page breaks, so a transcript can keep a rough
    page structure; otherwise the whole file is one page.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    pages = [p for p in text.split("\f")] if "\f" in text else [text]
    if not any(p.strip() for p in pages):
        raise StudyError(f"'{path.name}' is empty")
    title = clean_title("", path.stem)
    return pages, title, len(pages)


def _extract_transcript(path: Path) -> tuple[list[str], str, int]:
    """Transcribe audio/video (workspace-scoped, via M6c transcribe tool).

    Returns (one-page text, title, page_count=1). The full transcript is also
    persisted to workspace/transcripts/<stem>.txt by the tool.
    """
    from core.tools.transcribe_tool import _transcribe as transcribe_audio

    text, language, n_segments = transcribe_audio(path, model="base", language=None)
    title = clean_title("", path.stem)
    marker = f"[Transcribed audio/video: {path.name} (model=base, language={language}, segments={n_segments})]"
    return [f"{marker}\n{text}"], title, 1


def _extract_image_text(path: Path) -> tuple[list[str], str, int]:
    """OCR an image of math via pix2tex (M6c latex_ocr tool).

    Returns (one-page LaTeX text, title, page_count=1).
    """
    from core.tools.latex_ocr import ocr_image_bytes

    latex = ocr_image_bytes(path.read_bytes())
    title = clean_title("", path.stem)
    marker = f"[OCR image: {path.name}]"
    return [f"{marker}\n{latex}"], title, 1


def ingest_document(
    path: Path,
    store: StudyStore,
    embedder,
    cfg,
    force: bool = False,
    progress=None,
) -> dict:
    """Ingest one PDF, text, audio/video, or image file.

    Audio/video files are transcribed (M6c `transcribe`); images are OCR'd
    (M6c `latex_ocr`). Either way the resulting text is chunked, embedded and
    stored exactly like a document page, so transcripts feed the study RAG
    pipeline. Returns a summary dict (skipped=True for duplicates).
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in {".pdf", *TEXT_EXTENSIONS, *AUDIO_VIDEO_EXTENSIONS, *IMAGE_EXTENSIONS}:
        raise StudyError(
            f"'{path.name}' is not a PDF, text, audio/video, or image file"
        )
    if not path.is_file():
        raise StudyError(f"file not found: {path}")

    sha = sha256_file(path)
    existing = store.find_document(sha)
    if existing and not force:
        return {
            "skipped": True,
            "doc_id": existing["id"],
            "title": existing["title"],
            "pages": existing["pages"],
            "chunks": existing["chunk_count"],
        }

    if suffix == ".pdf":
        pages, title, page_count = extract_pdf(path, cfg.min_chars_per_page)
    elif suffix in TEXT_EXTENSIONS:
        pages, title, page_count = extract_text_file(path)
    elif suffix in AUDIO_VIDEO_EXTENSIONS:
        pages, title, page_count = _extract_transcript(path)
    else:
        pages, title, page_count = _extract_image_text(path)
    ocr_pages = sum(1 for p in pages if "[OCR page" in p)
    chunks = chunk_pages(pages, chunk_size=cfg.chunk_size, overlap=cfg.chunk_overlap)
    if not chunks:
        raise StudyError(f"no text chunks produced from '{path.name}'")
    if len(chunks) > cfg.max_chunks_per_doc:
        raise StudyError(
            f"'{path.name}' produced {len(chunks)} chunks "
            f"(limit {cfg.max_chunks_per_doc}); increase study.max_chunks_per_doc"
        )

    # Fail before expensive embedding work if the index uses another model.
    store.ensure_model(embedder.name, embedder.dim)

    texts = [embed_text(title, chunk) for chunk in chunks]
    vectors: list[list[float]] = []
    batch = max(1, cfg.batch_size)
    for start in range(0, len(texts), batch):
        vectors.extend(embedder.embed(texts[start : start + batch]))
        if progress:
            progress(min(start + batch, len(texts)), len(texts))

    if existing:  # --force re-ingest: replace the old row only after success
        store.delete_document(existing["id"])

    doc_id = store.add_document(
        sha256=sha,
        path=str(path),
        title=title,
        pages=page_count,
        chunks=chunks,
        embeddings=vectors,
        model=embedder.name,
        dim=embedder.dim,
    )
    return {
        "skipped": False,
        "doc_id": doc_id,
        "title": title,
        "pages": page_count,
        "chunks": len(chunks),
        "ocr_pages": ocr_pages,
    }


# Backwards-compatible alias (PDF-only name kept for existing callers).
ingest_pdf = ingest_document


def main(argv: list[str] | None = None) -> int:
    from core.config import load_config

    parser = argparse.ArgumentParser(
        description="Ingest PDFs (and .txt/.md transcripts) into the local study index"
    )
    parser.add_argument(
        "pdfs", nargs="*", help="PDF or text file(s) to ingest"
    )
    parser.add_argument("--force", action="store_true", help="re-ingest duplicates")
    parser.add_argument(
        "--reindex", action="store_true", help="re-embed all chunks with the current model"
    )
    parser.add_argument("--model", default=None, help="override study.embedding_model")
    parser.add_argument("--db", default=None, help="override study.db path")
    args = parser.parse_args(argv)

    if not args.pdfs and not args.reindex:
        parser.print_help()
        return 1

    cfg = load_config().study_cfg
    if args.model:
        cfg = replace(cfg, embedding_model=args.model)
    if args.db:
        cfg = replace(cfg, db_path=Path(args.db))

    from .service import StudyService

    service = StudyService(cfg, status=lambda msg: print(f"  · {msg}", flush=True))
    try:
        if args.reindex:
            total = service.store.chunk_count()
            print(f"Reindexing {total} chunks with {service.embedder.name} ...", flush=True)
            done = service.reindex(
                progress=lambda d, t: print(f"\r  embedded {d}/{t}", end="", flush=True)
            )
            print(f"\nReindexed {done} chunks.")

        failures = 0
        for pdf in args.pdfs:
            path = Path(pdf).expanduser()
            print(f"Ingesting {path} ...", flush=True)
            try:
                summary = service.ingest(
                    path,
                    force=args.force,
                    progress=lambda d, t: print(
                        f"\r  embedded {d}/{t} chunks", end="", flush=True
                    ),
                )
            except StudyError as exc:
                failures += 1
                print(f"\nERROR: {exc}", file=sys.stderr)
                continue
            if summary["skipped"]:
                print(
                    f"\nAlready ingested: '{summary['title']}' "
                    f"({summary['chunks']} chunks). Use --force to re-ingest."
                )
            else:
                print(
                    f"\nAdded '{summary['title']}': {summary['pages']} pages, "
                    f"{summary['chunks']} chunks."
                )
        return 0 if failures == 0 else 1
    finally:
        service.close()


if __name__ == "__main__":
    raise SystemExit(main())
