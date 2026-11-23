"""Exact + semantic response cache — repeated questions cost zero API calls.

- Exact: sha256 over system prompt + full conversation (incl. tool turns) →
  replay. Safe because the entire input state is the key.
- Semantic: embedding of the user question → cosine match above threshold →
  replay. Only single-turn Q&A without tools is stored/read (multi-turn
  follow-ups and tool-dependent answers would go stale).

Embeddings are pluggable. Default is a pure-Python hashing embedder (token +
char n-gram features, stable blake2b hashing, L2-normalized) — zero deps,
zero downloads, works offline. M3 can drop in sentence-transformers by
passing any object with `.embed(text) -> list[float]`; the cache detects an
embedder change and clears stale vectors automatically.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

from .config import CacheCfg

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Question-framing words carry no topic signal for dedup — dropping them makes
# "State Ohm's law" and "What is Ohm's law?" identical feature sets.
_STOP = set(
    "a an the is are was were be been being of to in on at for with and or but if "
    "then that this these those it its i you we they he she my your our their me us "
    "them do does did can could would should will shall may might must what which whos "
    "whose how why when where please explain state define describe tell give show find "
    "calculate compute determine".split()
)


def _stem(token: str) -> str:
    """Plural s only (ohms->ohm, watts->watt); leave -ss/-us/-is/-es alone."""
    if len(token) > 3 and token.endswith("s") and not token.endswith(
        ("ss", "us", "is", "es")
    ):
        return token[:-1]
    return token


class HashingEmbedder:
    """Stable feature-hashing embedder: content words (w=1) + char trigrams (w=0.3).

    Calibrated on EE-style questions: verbatim/near-verbatim re-asks score
    ~0.8–1.0; topic-adjacent but different questions (Norton vs Thevenin,
    inductor vs capacitor) stay below 0.75.
    """

    name = "hashing-v2"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        tokens = [
            _stem(t)
            for t in _TOKEN_RE.findall(text.lower())
            if t not in _STOP and len(t) > 1
        ]
        feats: Counter[str] = Counter()
        for tok in tokens:
            feats["w:" + tok] += 1.0
            padded = f"#{tok}#"
            for i in range(len(padded) - 2):
                feats["c:" + padded[i : i + 3]] += 0.3
        vec = [0.0] * self.dim
        for feat, count in feats.items():
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign * count
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return -1.0
    return sum(x * y for x, y in zip(a, b))


def exact_key(system_prompt: str, messages) -> str:
    parts = [system_prompt]
    for m in messages:
        parts.append(f"{m.role}\x1f{m.content}")
        if m.tool_calls:
            parts.append(
                "tc\x1f"
                + "|".join(
                    f"{c.id}:{c.name}:{json.dumps(c.arguments, sort_keys=True)}"
                    for c in m.tool_calls
                )
            )
        if m.tool_call_id:
            parts.append(f"tcr\x1f{m.tool_call_id}:{m.name or ''}")
    raw = "\x1e".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Cache:
    def __init__(self, db_path: Path, cfg: CacheCfg, embedder=None):
        self.cfg = cfg
        self.embedder = embedder or HashingEmbedder()
        self.session_hits = 0
        self.session_misses = 0
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS exact_cache (
                key TEXT PRIMARY KEY,
                answer TEXT NOT NULL,
                created_at REAL NOT NULL,
                hits INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS semantic_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_text TEXT NOT NULL,
                answer TEXT NOT NULL,
                embedding TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL)
            """
        )
        self._init_meta()
        self._conn.commit()

    def _init_meta(self) -> None:
        row = self._conn.execute(
            "SELECT v FROM meta WHERE k='embedder'"
        ).fetchone()
        current = f"{self.embedder.name}:{self.embedder.dim}"
        if row is None:
            self._conn.execute(
                "INSERT INTO meta(k, v) VALUES('embedder', ?)", (current,)
            )
        elif row[0] != current:  # embedder changed — vectors are meaningless
            self._conn.execute("DELETE FROM semantic_cache")
            self._conn.execute("UPDATE meta SET v=? WHERE k='embedder'", (current,))

    # ---------------------------------------------------------------- exact

    def exact_get(self, key: str) -> str | None:
        if not self.cfg.exact:
            return None
        row = self._conn.execute(
            "SELECT answer FROM exact_cache WHERE key=?", (key,)
        ).fetchone()
        if row is None:
            self.session_misses += 1
            return None
        self._conn.execute(
            "UPDATE exact_cache SET hits=hits+1 WHERE key=?", (key,)
        )
        self._conn.commit()
        self.session_hits += 1
        return row[0]

    def exact_put(self, key: str, answer: str) -> None:
        if not self.cfg.exact or not answer:
            return
        self._conn.execute(
            "INSERT OR REPLACE INTO exact_cache(key, answer, created_at, hits)"
            " VALUES(?,?,?,0)",
            (key, answer, time.time()),
        )
        self._prune("exact_cache")
        self._conn.commit()

    # ------------------------------------------------------------- semantic

    def semantic_get(self, user_text: str) -> str | None:
        if not self.cfg.semantic or not user_text.strip():
            return None
        vec = self.embedder.embed(user_text)
        rows = self._conn.execute(
            "SELECT id, embedding, created_at FROM semantic_cache ORDER BY id DESC",
        ).fetchall()
        best_id, best_score = None, -1.0
        for row_id, emb_json, _ in rows:
            try:
                stored = json.loads(emb_json)
            except json.JSONDecodeError:
                continue
            score = cosine(vec, stored)
            if score > best_score:
                best_id, best_score = row_id, score
        if best_id is None or best_score < self.cfg.threshold:
            self.session_misses += 1
            return None
        row = self._conn.execute(
            "SELECT answer FROM semantic_cache WHERE id=?", (best_id,)
        ).fetchone()
        self.session_hits += 1
        return row[0] if row else None

    def semantic_put(self, user_text: str, answer: str) -> None:
        if not self.cfg.semantic or not user_text.strip() or not answer:
            return
        vec = self.embedder.embed(user_text)
        if not any(vec):  # no lexical signal (e.g. "2+2") — nothing to match on
            return
        self._conn.execute(
            "INSERT INTO semantic_cache(user_text, answer, embedding, created_at)"
            " VALUES(?,?,?,?)",
            (user_text, answer, json.dumps(vec), time.time()),
        )
        self._prune("semantic_cache")
        self._conn.commit()

    # ---------------------------------------------------------------- misc

    def _prune(self, table: str) -> None:
        count = self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if count > self.cfg.max_entries:
            self._conn.execute(
                f"DELETE FROM {table} WHERE rowid IN ("
                f"SELECT rowid FROM {table} ORDER BY rowid ASC LIMIT ?)",
                (count - self.cfg.max_entries,),
            )

    def stats(self) -> dict:
        exact = self._conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(hits),0) FROM exact_cache"
        ).fetchone()
        semantic = self._conn.execute(
            "SELECT COUNT(*) FROM semantic_cache"
        ).fetchone()
        return {
            "exact_entries": exact[0],
            "exact_hits_total": exact[1],
            "semantic_entries": semantic[0],
            "session_hits": self.session_hits,
            "session_misses": self.session_misses,
        }

    def close(self) -> None:
        self._conn.close()
