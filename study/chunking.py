"""PDF text -> citation-friendly chunks.

Design constraints:
- chunks never cross page boundaries (citations stay exact);
- repeated headers/footers and bare page numbers are removed;
- line-break hyphenation is repaired ("conduc-\\ntor" -> "conductor");
- section headings are tracked and stored as metadata (and prefixed to the
  embedded text so "Thevenin" matches a chapter heading even if the chunk
  itself says "the equivalent circuit").
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

_HEADING_NUM = re.compile(r"^\d{1,2}(?:\.\d{1,3}){0,3}\.?\s+\S.{0,90}$")
_HEADING_CHAPTER = re.compile(r"^(?:Chapter|CHAPTER|Section|SECTION)\s+\d+\b.{0,90}$")
_HEADING_CAPS = re.compile(r"^[A-Z][A-Z0-9 ,&'\-/()\.]{3,60}$")
_PAGE_NUMBER = re.compile(r"^[-–—\s]*\d{1,4}[-–—\s]*$")
_SPACE = re.compile(r"[ \t]+")

MIN_HEADING_WORDS = 1


@dataclass
class Chunk:
    page: int
    section: str
    text: str


def _is_heading(line: str) -> bool:
    text = line.strip()
    if not text or len(text) > 110:
        return False
    if text.endswith((".", "?", "!", ";", ",")) and not _HEADING_CHAPTER.match(text):
        return False
    if _HEADING_CHAPTER.match(text):
        return True
    if _HEADING_NUM.match(text) and len(text.split()) <= 14:
        return True
    if _HEADING_CAPS.match(text):
        letters = [c for c in text if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.85:
            return len(text.split()) <= 9
    return False


def clean_text(raw: str) -> str:
    """Repair PDF artifacts: soft hyphens, line-break hyphenation, spacing."""
    text = raw.replace("\xad", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # hyphenated word across lines
    lines = []
    for line in text.split("\n"):
        line = _SPACE.sub(" ", line).strip()
        lines.append(line)
    return "\n".join(lines)


def repeated_margin_lines(pages: list[str]) -> set[str]:
    """Detect running headers/footers: lines repeated in the page margins."""
    if len(pages) < 4:
        return {line for page in pages for line in page.splitlines() if _PAGE_NUMBER.match(line.strip())}
    counts: Counter[str] = Counter()
    for page in pages:
        lines = [ln.strip() for ln in page.splitlines() if ln.strip()]
        margins = set(lines[:2] + lines[-2:])
        for line in margins:
            counts[line] += 1
    threshold = max(3, int(len(pages) * 0.4))
    return {
        line
        for line, count in counts.items()
        if count >= threshold and len(line) < 100
    }


def page_paragraphs(
    page_text: str, drop_lines: set[str]
) -> list[tuple[str, bool]]:
    """Return (paragraph, is_heading) units for one page."""
    paragraphs: list[tuple[str, bool]] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            paragraphs.append((" ".join(buf).strip(), False))
            buf.clear()

    for line in page_text.split("\n"):
        line = line.strip()
        if not line or line in drop_lines or _PAGE_NUMBER.match(line):
            flush()
            continue
        if _is_heading(line):
            flush()
            paragraphs.append((line, True))
            continue
        buf.append(line)
    flush()
    return [(text, heading) for text, heading in paragraphs if text]


def chunk_pages(
    pages: list[str],
    *,
    chunk_size: int = 900,
    overlap: int = 150,
) -> list[Chunk]:
    """Split cleaned pages into overlapping paragraph-aware chunks."""
    cleaned = [clean_text(page) for page in pages]
    drop_lines = repeated_margin_lines(cleaned)
    chunks: list[Chunk] = []

    for page_no, page_text in enumerate(cleaned, start=1):
        paragraphs = page_paragraphs(page_text, drop_lines)
        units: list[tuple[str, str]] = []  # (paragraph, section at this point)
        section = ""
        for text, is_heading in paragraphs:
            if is_heading:
                section = text
                units.append((text, section))
            else:
                units.append((text, section))
        if not units:
            continue

        page_chunks: list[Chunk] = []
        buf: list[tuple[str, str]] = []

        def flush() -> None:
            if not buf:
                return
            text = "\n".join(t for t, _ in buf).strip()
            if text:
                page_chunks.append(Chunk(page=page_no, section=buf[0][1], text=text))

        for unit in units:
            candidate = "\n".join(t for t, _ in buf + [unit])
            if buf and len(candidate) > chunk_size:
                flush()
                carry: list[tuple[str, str]] = []
                carried = 0
                for prev in reversed(buf):
                    if carried >= overlap:
                        break
                    carry.insert(0, prev)
                    carried += len(prev[0]) + 1
                buf = carry
            buf.append(unit)
        flush()

        # merge a tiny trailing sliver into the previous chunk on the same page
        if (
            len(page_chunks) >= 2
            and len(page_chunks[-1].text) < 180
            and len(page_chunks[-2].text) + len(page_chunks[-1].text) <= int(chunk_size * 1.3)
            and page_chunks[-2].section == page_chunks[-1].section
        ):
            page_chunks[-2].text += "\n" + page_chunks[-1].text
            page_chunks.pop()

        chunks.extend(page_chunks)

    return chunks


def embed_text(title: str, chunk: Chunk) -> str:
    """Text actually embedded (title + section give retrieval extra signal)."""
    prefix = " — ".join(part for part in (title, chunk.section) if part)
    return f"{prefix}\n{chunk.text}" if prefix else chunk.text


def clean_title(raw: str, fallback: str) -> str:
    """Normalize PDF metadata titles into short citation labels."""
    title = (raw or "").strip()
    for junk in ("Microsoft Word - ", "Microsoft PowerPoint - "):
        if title.startswith(junk):
            title = title[len(junk):]
    title = re.sub(r"[\[\]\r\n\t]", " ", title)
    title = _SPACE.sub(" ", title).strip(" ._-")
    if len(title) < 3:
        title = fallback.replace("_", " ").replace("-", " ").strip()
    title = re.sub(r"\.pdf$", "", title, flags=re.IGNORECASE)
    return title[:90]
