"""RAG retrieval service + the `rag_search` tool."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.tools.registry import ToolSpec

from .store import StoredChunk, StudyStore

MAX_CONTEXT_CHARS = 3400
MAX_RESULT_CHARS = 3200


@dataclass
class RAGService:
    store: StudyStore
    embedder: object
    top_k: int = 4
    candidate_k: int = 12
    last_results: list[StoredChunk] = field(default_factory=list)

    def search(self, query: str, top_k: int | None = None) -> list[StoredChunk]:
        if not query.strip() or self.store.chunk_count() == 0:
            self.last_results = []
            return []
        k = max(1, min(top_k or self.top_k, 8))
        query_vec = None
        # Only embed when the index was built with the same model; otherwise
        # fall back to lexical search instead of comparing incompatible spaces.
        if (
            self.store.embedding_model == getattr(self.embedder, "name", "")
            and self.store.embedding_dim
        ):
            try:
                query_vec = self.embedder.embed([query])[0]  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001 - embedding failure must not kill search
                query_vec = None
        results = self.store.hybrid(query, query_vec, k, self.candidate_k)
        self.last_results = results
        return results


def format_results(results: list[StoredChunk]) -> str:
    if not results:
        return (
            "NO_RESULTS: no relevant passages in the ingested documents. "
            "Tell the student the material does not cover this, then answer from "
            "first principles and mark it as not from the ingested material."
        )
    lines = ["Source passages from the student's textbooks:"]
    used = len(lines[0])
    for i, r in enumerate(results, start=1):
        head = f"\n{i}. [{r.doc} p.{r.page}]"
        if r.section:
            head += f" section: {r.section}"
        body = r.text.strip()
        remaining = MAX_RESULT_CHARS - used - len(head) - 2
        if remaining <= 120:
            break
        body = body[:remaining]
        block = f"{head}\n{body}"
        lines.append(block)
        used += len(block)
    lines.append(
        "\nCite these as [Book Title p.N]. Do not cite sources that are not listed here."
    )
    return "\n".join(lines)[:MAX_RESULT_CHARS]


def make_rag_tool(service, retrieval_log: list[tuple[str, int]], lock) -> ToolSpec:
    """Build the `rag_search` tool bound to a study service + citation log."""

    def handler(args: dict) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "ERROR: 'query' is required (key technical terms to search for)."
        stats = service.store.stats()
        if stats["documents"] == 0:
            return (
                "NO_DOCUMENTS: no PDFs have been ingested yet. "
                "Ask the user to run /ingest <path-to-pdf>."
            )
        try:
            top_k = int(args.get("top_k") or service.cfg.top_k)
        except (TypeError, ValueError):
            top_k = service.cfg.top_k
        try:
            results = service.rag().search(query, top_k)
        except Exception as exc:  # noqa: BLE001 - tools must never crash the loop
            return f"ERROR in rag_search: {type(exc).__name__}: {exc}"
        if not results:
            return format_results([])
        try:
            service.last_results = results
        except Exception:  # noqa: BLE001 - doubles without the attribute are fine
            pass
        with lock:
            for r in results:
                pair = (r.doc, r.page)
                if pair not in retrieval_log:
                    retrieval_log.append(pair)
        return format_results(results)

    return ToolSpec(
        name="rag_search",
        description=(
            "Search the student's ingested textbooks/PDFs. Returns ranked passages "
            "with exact citations ([Book Title p.N]). Use this BEFORE answering "
            "questions about course material; cite the returned sources only."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Key technical terms, e.g. 'Thevenin equivalent circuit'.",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 8,
                    "description": "Passages to return (default from config).",
                },
            },
            "required": ["query"],
        },
        handler=handler,
    )
