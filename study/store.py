"""SQLite store for study material: documents, chunks, FTS5 and vectors.

Hybrid retrieval combines:
- dense cosine KNN (sqlite-vec when available, brute force otherwise);
- lexical BM25 via FTS5 (technical terms, symbols, exact phrases);
fused with reciprocal rank fusion (RRF, k=60).

Embeddings are stored twice: as float32 blobs on `chunks` (portable fallback)
and in the `vec_chunks` virtual table (fast KNN). Embedding model/dimension
are recorded in `meta`; mismatches disable vector search until reindexed.
"""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .chunking import Chunk, embed_text
from .embeddings import StudyError

try:  # optional native extension
    import sqlite_vec
except Exception:  # pragma: no cover - exercised on unsupported platforms
    sqlite_vec = None  # type: ignore[assignment]


@dataclass
class StoredChunk:
    chunk_id: int
    doc: str
    page: int
    section: str
    text: str
    score: float = 0.0


RRF_K = 60


class StudyStore:
    def __init__(self, path: Path, enable_vec: bool = True):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self.vec_enabled = False
        self.fts_enabled = True
        self._create_schema()
        if enable_vec and sqlite_vec is not None:
            try:
                self._conn.enable_load_extension(True)
                sqlite_vec.load(self._conn)
                self._conn.enable_load_extension(False)
                self.vec_enabled = True
            except Exception:
                self.vec_enabled = False
        dim = self.embedding_dim
        if dim:
            self._ensure_vec_table(dim)

    # ---------------------------------------------------------------- schema

    def _create_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256 TEXT UNIQUE NOT NULL,
                path TEXT NOT NULL,
                title TEXT NOT NULL,
                pages INTEGER NOT NULL,
                chunk_count INTEGER NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id INTEGER NOT NULL REFERENCES documents(id),
                page INTEGER NOT NULL,
                section TEXT NOT NULL DEFAULT '',
                text TEXT NOT NULL,
                embedding BLOB,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
            """
        )
        try:
            self._conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts "
                "USING fts5(text, section, tokenize='porter unicode61')"
            )
            self.fts_enabled = True
        except sqlite3.OperationalError:
            self.fts_enabled = False
        self._conn.commit()

    def _get_meta(self, key: str, default: str = "") -> str:
        row = self._conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return str(row[0]) if row else default

    def _set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta(k, v) VALUES(?,?) "
            "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
            (key, value),
        )

    def _ensure_vec_table(self, dim: int) -> bool:
        if not self.vec_enabled:
            return False
        exists = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vec_chunks'"
        ).fetchone()
        if exists:
            return True
        try:
            self._conn.execute(
                f"CREATE VIRTUAL TABLE vec_chunks USING vec0("
                f"chunk_id INTEGER PRIMARY KEY, embedding float[{dim}])"
            )
            self._conn.commit()
            return True
        except sqlite3.Error:
            self.vec_enabled = False
            return False

    @property
    def embedding_model(self) -> str:
        return self._get_meta("embedding_model")

    @property
    def embedding_dim(self) -> int:
        try:
            return int(self._get_meta("embedding_dim", "0"))
        except ValueError:
            return 0

    # ------------------------------------------------------------- ingestion

    def find_document(self, sha256: str) -> dict | None:
        row = self._conn.execute(
            "SELECT id, title, pages, chunk_count, path FROM documents WHERE sha256=?",
            (sha256,),
        ).fetchone()
        return dict(row) if row else None

    def ensure_model(self, model: str, dim: int) -> None:
        """Set the store's embedding identity, or refuse a silent model change."""
        count = self.chunk_count()
        current_model = self.embedding_model
        current_dim = self.embedding_dim
        if count == 0:
            with self._conn:
                self._set_meta("embedding_model", model)
                self._set_meta("embedding_dim", str(dim))
            self._ensure_vec_table(dim)
            return
        if current_model != model or current_dim != dim:
            raise StudyError(
                f"embedding model changed (index: {current_model}/{current_dim}-dim, "
                f"current: {model}/{dim}-dim). Run reindex to rebuild vectors: "
                f"`uv run python -m study.ingest --reindex`"
            )
        self._ensure_vec_table(dim)

    def add_document(
        self,
        *,
        sha256: str,
        path: str,
        title: str,
        pages: int,
        chunks: list[Chunk],
        embeddings: list[list[float]],
        model: str,
        dim: int,
    ) -> int:
        if len(chunks) != len(embeddings):
            raise StudyError("internal error: chunk/embedding count mismatch")
        self.ensure_model(model, dim)
        now = time.time()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO documents(sha256, path, title, pages, chunk_count, created_at)"
                " VALUES(?,?,?,?,?,?)",
                (sha256, path, title, pages, len(chunks), now),
            )
            doc_id = int(cur.lastrowid)
            vec_table = self.vec_enabled and self._ensure_vec_table(dim)
            for chunk, vector in zip(chunks, embeddings):
                vec = np.asarray(vector, dtype=np.float32)
                cur = self._conn.execute(
                    "INSERT INTO chunks(doc_id, page, section, text, embedding, created_at)"
                    " VALUES(?,?,?,?,?,?)",
                    (
                        doc_id,
                        chunk.page,
                        chunk.section,
                        chunk.text,
                        vec.tobytes(),
                        now,
                    ),
                )
                chunk_id = int(cur.lastrowid)
                if self.fts_enabled:
                    self._conn.execute(
                        "INSERT INTO chunks_fts(rowid, text, section) VALUES(?,?,?)",
                        (chunk_id, chunk.text, chunk.section),
                    )
                if vec_table:
                    self._conn.execute(
                        "INSERT INTO vec_chunks(chunk_id, embedding) VALUES(?,?)",
                        (chunk_id, vec.tobytes()),
                    )
        return doc_id

    def delete_document(self, doc_id: int) -> dict | None:
        """Delete a document and all of its chunks, FTS rows and vectors.

        Returns the deleted document row, or None if the id is unknown.
        """
        row = self._conn.execute(
            "SELECT id, title, path, pages, chunk_count FROM documents WHERE id=?",
            (doc_id,),
        ).fetchone()
        if row is None:
            return None
        doc = dict(row)
        ids = [
            int(r[0])
            for r in self._conn.execute(
                "SELECT id FROM chunks WHERE doc_id=?", (doc_id,)
            ).fetchall()
        ]
        with self._conn:
            if ids:
                marks = ",".join("?" * len(ids))
                if self.fts_enabled:
                    self._conn.execute(
                        f"DELETE FROM chunks_fts WHERE rowid IN ({marks})", ids
                    )
                if self.vec_enabled:
                    try:
                        self._conn.execute(
                            f"DELETE FROM vec_chunks WHERE chunk_id IN ({marks})", ids
                        )
                    except sqlite3.Error:
                        pass
                self._conn.execute(f"DELETE FROM chunks WHERE id IN ({marks})", ids)
            self._conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        return doc

    def list_documents(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT id, title, path, pages, chunk_count, created_at "
            "FROM documents ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]

    def chunk_count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])

    # ---------------------------------------------------------------- search

    @staticmethod
    def _fts_query(query: str) -> str:
        tokens = [t for t in re.findall(r"[A-Za-z0-9_]+", query) if len(t) >= 2][:12]
        return " OR ".join(f'"{t}"' for t in tokens)

    def lexical_search(self, query: str, k: int) -> list[tuple[int, float]]:
        if not self.fts_enabled:
            return []
        match = self._fts_query(query)
        if not match:
            return []
        try:
            rows = self._conn.execute(
                "SELECT rowid, bm25(chunks_fts) FROM chunks_fts "
                "WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?",
                (match, k),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
        return [(int(r[0]), float(r[1])) for r in rows]

    def vector_search(self, query_vec: list[float], k: int) -> list[tuple[int, float]]:
        dim = len(query_vec)
        if dim == 0 or dim != self.embedding_dim:
            return []
        q = np.asarray(query_vec, dtype=np.float32)
        if self.vec_enabled:
            try:
                rows = self._conn.execute(
                    "SELECT chunk_id, distance FROM vec_chunks "
                    "WHERE embedding MATCH ? AND k=? ORDER BY distance",
                    (q.tobytes(), k),
                ).fetchall()
                # vec0 uses L2; for normalized vectors cos = 1 - d^2/2
                return [(int(r[0]), 1.0 - (float(r[1]) ** 2) / 2.0) for r in rows]
            except sqlite3.Error:
                pass  # extension/table issue -> brute force
        rows = self._conn.execute(
            "SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL"
        ).fetchall()
        qn = float(np.linalg.norm(q)) or 1.0
        scored = []
        for row in rows:
            v = np.frombuffer(row[1], dtype=np.float32)
            denom = qn * (float(np.linalg.norm(v)) or 1.0)
            scored.append((int(row[0]), float(np.dot(q, v) / denom)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:k]

    def hybrid(
        self, query: str, query_vec: list[float] | None, top_k: int, candidate_k: int
    ) -> list[StoredChunk]:
        vec_hits = self.vector_search(query_vec, candidate_k) if query_vec is not None else []
        lex_hits = self.lexical_search(query, candidate_k)
        fused: dict[int, float] = {}
        lex_rank: dict[int, int] = {}
        # Lexical weight slightly above dense: exact technical terms (KVL,
        # Thevenin, part numbers) are high-precision evidence.
        for source, weight in ((vec_hits, 1.0), (lex_hits, 1.15)):
            for rank, (chunk_id, _score) in enumerate(source):
                fused[chunk_id] = fused.get(chunk_id, 0.0) + weight / (RRF_K + rank + 1)
        for rank, (chunk_id, _score) in enumerate(lex_hits):
            lex_rank[chunk_id] = rank
        ordered = sorted(
            fused,
            key=lambda cid: (-fused[cid], lex_rank.get(cid, 10**6)),
        )[:top_k]
        if not ordered:
            return []
        marks = ",".join("?" * len(ordered))
        rows = self._conn.execute(
            f"SELECT c.id, c.page, c.section, c.text, d.title AS doc "
            f"FROM chunks c JOIN documents d ON d.id=c.doc_id "
            f"WHERE c.id IN ({marks})",
            ordered,
        ).fetchall()
        by_id = {
            int(r["id"]): StoredChunk(
                chunk_id=int(r["id"]),
                doc=str(r["doc"]),
                page=int(r["page"]),
                section=str(r["section"]),
                text=str(r["text"]),
            )
            for r in rows
        }
        out = []
        for chunk_id in ordered:
            chunk = by_id.get(chunk_id)
            if chunk:
                chunk.score = fused[chunk_id]
                out.append(chunk)
        return out

    # --------------------------------------------------------------- reindex

    def reindex(self, embedder, batch_size: int = 64, progress=None) -> int:
        """Re-embed every chunk with the current model (model switch recovery)."""
        rows = self._conn.execute(
            "SELECT c.id, c.section, c.text, d.title AS doc "
            "FROM chunks c JOIN documents d ON d.id=c.doc_id ORDER BY c.id"
        ).fetchall()
        if not rows:
            with self._conn:
                self._set_meta("embedding_model", embedder.name)
                self._set_meta("embedding_dim", str(embedder.dim))
            self._ensure_vec_table(embedder.dim)
            return 0
        texts = [
            embed_text(str(r["doc"]), Chunk(page=0, section=str(r["section"]), text=str(r["text"])))
            for r in rows
        ]
        vectors: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            vectors.extend(embedder.embed(texts[i : i + batch_size]))
            if progress:
                progress(min(i + batch_size, len(texts)), len(texts))
        dim = embedder.dim
        with self._conn:
            if self.vec_enabled:
                try:
                    self._conn.execute("DROP TABLE IF EXISTS vec_chunks")
                    self._conn.execute(
                        f"CREATE VIRTUAL TABLE vec_chunks USING vec0("
                        f"chunk_id INTEGER PRIMARY KEY, embedding float[{dim}])"
                    )
                except sqlite3.Error:
                    self.vec_enabled = False
            self._set_meta("embedding_model", embedder.name)
            self._set_meta("embedding_dim", str(dim))
            for row, vector in zip(rows, vectors):
                vec = np.asarray(vector, dtype=np.float32)
                self._conn.execute(
                    "UPDATE chunks SET embedding=? WHERE id=?", (vec.tobytes(), row["id"])
                )
                if self.vec_enabled:
                    self._conn.execute(
                        "INSERT INTO vec_chunks(chunk_id, embedding) VALUES(?,?)",
                        (int(row["id"]), vec.tobytes()),
                    )
        return len(rows)

    # ----------------------------------------------------------------- stats

    def stats(self) -> dict:
        docs = int(self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        return {
            "documents": docs,
            "chunks": self.chunk_count(),
            "embedding_model": self.embedding_model,
            "embedding_dim": self.embedding_dim,
            "vec": self.vec_enabled,
            "fts": self.fts_enabled,
        }

    def close(self) -> None:
        self._conn.close()
