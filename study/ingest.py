"""PDF ingestion: pymupdf text extraction -> chunks -> embeddings -> SQLite.

Usage:
    uv run python -m study.ingest path\\to\\book.pdf [more.pdf ...] [--force]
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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def extract_pdf(path: Path, min_chars_per_page: int = 40) -> tuple[list[str], str, int]:
    """Return (page texts, title, page count). Raises StudyError if unusable."""
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover
        raise StudyError("pymupdf is not installed; run `uv sync`") from exc

    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001 - bad/corrupt/encrypted PDFs vary
        raise StudyError(f"cannot open PDF '{path.name}': {exc}") from exc
    try:
        pages = [page.get_text("text") for page in doc]
        meta = doc.metadata or {}
        page_count = int(doc.page_count)
    finally:
        doc.close()

    if not pages:
        raise StudyError(f"'{path.name}' has no pages")
    avg_chars = sum(len(p.strip()) for p in pages) / len(pages)
    if avg_chars < min_chars_per_page:
        raise StudyError(
            f"'{path.name}' has almost no extractable text "
            f"({avg_chars:.0f} chars/page) — probably a scanned PDF. "
            "OCR is not supported in this milestone; use a text-based PDF."
        )
    raw_title = str(meta.get("title") or "")
    title = clean_title(raw_title, path.stem)
    if title.strip().casefold() in {"untitled", "unknown", "document"}:
        title = clean_title("", path.stem)
    return pages, title, page_count


def ingest_pdf(
    path: Path,
    store: StudyStore,
    embedder,
    cfg,
    force: bool = False,
    progress=None,
) -> dict:
    """Ingest one PDF. Returns a summary dict (skipped=True for duplicates)."""
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        raise StudyError(f"'{path.name}' is not a PDF")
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

    pages, title, page_count = extract_pdf(path, cfg.min_chars_per_page)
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
    }


def main(argv: list[str] | None = None) -> int:
    from core.config import load_config

    parser = argparse.ArgumentParser(description="Ingest PDFs into the local study index")
    parser.add_argument("pdfs", nargs="*", help="PDF file(s) to ingest")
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
