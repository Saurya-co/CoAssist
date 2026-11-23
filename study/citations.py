"""Citation extraction and verification for study-mode answers.

The model is required to cite retrieved passages as `[Book Title p.12]`.
The verifier fails an answer when:
- sources were retrieved but the answer contains no citation at all;
- a citation's page is not among the retrieved passages;
- a citation names a document that is not among the retrieved passages.

Fuzzy document matching tolerates shortened titles ("Sedra" vs "Microelectronic
Circuits") but never tolerates invented page numbers with a matching title.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from collections.abc import Iterable

_CITATION = re.compile(
    r"\[([^\[\]\n]{1,160}?)\s*(?:,\s*|[-–—:]\s*)?(?:p\.|page)\s*(\d{1,4})\]",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Citation:
    doc: str
    page: int


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def extract_citations(answer: str) -> list[Citation]:
    out: list[Citation] = []
    for match in _CITATION.finditer(answer):
        doc = match.group(1).strip().strip(",;:")
        page = int(match.group(2))
        if doc and 0 < page < 100000:
            out.append(Citation(doc=doc, page=page))
    return out


def _doc_matches(cited: str, allowed: str) -> bool:
    c, a = _norm(cited), _norm(allowed)
    if not c or not a:
        return False
    return c == a or c in a or a in c


def verify_citations(
    answer: str, retrieved: Iterable[tuple[str, int]]
) -> tuple[bool, str]:
    """Return (ok, reason). `retrieved` = (document title, page) pairs."""
    retrieved_pairs = {(doc, int(page)) for doc, page in retrieved}
    citations = extract_citations(answer)
    if not retrieved_pairs:
        return True, "no retrieval performed"
    if not citations:
        return (
            False,
            "study answer has no citations; cite retrieved sources as [Book Title p.N]",
        )
    unmatched = [
        f"{c.doc} p.{c.page}"
        for c in citations
        if not any(
            c.page == page and _doc_matches(c.doc, doc) for doc, page in retrieved_pairs
        )
    ]
    if unmatched:
        return (
            False,
            "citations not backed by retrieved sources: " + "; ".join(unmatched[:3]),
        )
    return True, f"{len(citations)} citation(s) verified"
