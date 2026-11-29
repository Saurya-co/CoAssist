"""StudyService — lazy wiring for ingestion, retrieval and the rag tool.

Creating the service is cheap (opens SQLite). Torch/the embedding model load
only on the first ingest/search, so normal CLI startup stays fast.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

from core.config import StudyCfg
from core.tools.registry import ToolSpec

from .embeddings import build_embedder
from .ingest import ingest_document
from .rag import RAGService, make_rag_tool
from .store import StudyStore

StatusFn = Callable[[str], None]


class StudyService:
    def __init__(self, cfg: StudyCfg, status: StatusFn | None = None):
        self.cfg = cfg
        self.status = status or (lambda _msg: None)
        self.store = StudyStore(cfg.db_path)
        self.retrieval_log: list[tuple[str, int]] = []
        self.last_results: list = []
        self._lock = threading.Lock()
        self._embedder = None
        self._rag: RAGService | None = None
        self._tool: ToolSpec | None = None

    # ------------------------------------------------------------- retrieval

    @property
    def embedder(self):
        if self._embedder is None:
            self._embedder = build_embedder(
                self.cfg.embedding_model,
                self.cfg.embedding_fallback,
                self.cfg.batch_size,
                self.status,
            )
        return self._embedder

    def rag(self) -> RAGService:
        if self._rag is None:
            self._rag = RAGService(
                self.store, self.embedder, self.cfg.top_k, self.cfg.candidate_k
            )
        return self._rag

    def tool(self) -> ToolSpec:
        if self._tool is None:
            self._tool = make_rag_tool(self, self.retrieval_log, self._lock)
        return self._tool

    def reset_retrieval(self) -> None:
        with self._lock:
            self.retrieval_log.clear()

    def retrieved_pairs(self) -> list[tuple[str, int]]:
        with self._lock:
            return list(self.retrieval_log)

    def last_passages(self) -> list:
        """Passages returned by the most recent rag_search (for grounding checks)."""
        return list(self.last_results)

    # ------------------------------------------------------------- ingestion

    def ingest(self, path: Path, force: bool = False, progress=None) -> dict:
        """Ingest a PDF or a text file (e.g. a transcript from the transcribe tool)."""
        return ingest_document(
            Path(path),
            self.store,
            self.embedder,
            self.cfg,
            force=force,
            progress=progress,
        )

    def reindex(self, progress=None) -> int:
        return self.store.reindex(
            self.embedder, batch_size=self.cfg.batch_size, progress=progress
        )

    def docs(self) -> list[dict]:
        return self.store.list_documents()

    def remove_document(self, doc_id: int) -> dict | None:
        return self.store.delete_document(doc_id)

    def stats(self) -> dict:
        return self.store.stats()

    def close(self) -> None:
        self.store.close()
