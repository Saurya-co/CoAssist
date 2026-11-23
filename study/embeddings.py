"""Local embedding backends for study RAG.

Default: sentence-transformers `all-MiniLM-L6-v2` on CPU (384-dim, ~90 MB
download once, then fully offline). If torch/sentence-transformers cannot be
loaded, the pure-Python hashing embedder keeps lexical + semantic search
working with zero extra dependencies.

Both backends L2-normalize vectors, so dot product == cosine similarity.
"""

from __future__ import annotations

from collections.abc import Callable

from core.cache import HashingEmbedder

StatusFn = Callable[[str], None]


class StudyError(RuntimeError):
    """User-facing study-subsystem error (bad PDF, model mismatch, ...)."""


class HashingStudyEmbedder:
    """Feature-hashing fallback (384-dim) — no torch, no model download."""

    name = "hashing-v2"
    dim = 384

    def __init__(self) -> None:
        self._inner = HashingEmbedder(dim=self.dim)

    def embed(
        self, texts: list[str], progress: Callable[[int, int], None] | None = None
    ) -> list[list[float]]:
        out: list[list[float]] = []
        for i, text in enumerate(texts):
            out.append(self._inner.embed(text))
            if progress and (i + 1) % 64 == 0:
                progress(i + 1, len(texts))
        return out


class SentenceTransformerEmbedder:
    """Lazy CPU sentence-transformers wrapper.

    The model is loaded on first use (CLI startup stays fast). `name` is the
    stable identifier stored in the study DB; changing models requires a
    reindex.
    """

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        batch_size: int = 64,
        status: StatusFn | None = None,
    ) -> None:
        self.name = model_name
        self.batch_size = batch_size
        self._status = status
        self._model = None
        self._dim: int | None = None

    def _load(self) -> None:
        if self._model is not None:
            return
        if self._status:
            self._status(f"loading embedding model {self.name} (first run downloads ~90 MB)")
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(self.name, device="cpu")
        get = getattr(self._model, "get_embedding_dimension", None)
        self._dim = int(get() if get else self._model.get_sentence_embedding_dimension())  # type: ignore[union-attr]
        if self._status:
            self._status(f"embedding model ready ({self._dim}-dim, CPU)")

    @property
    def dim(self) -> int:
        self._load()
        assert self._dim is not None
        return self._dim

    def embed(
        self, texts: list[str], progress: Callable[[int, int], None] | None = None
    ) -> list[list[float]]:
        if not texts:
            return []
        self._load()
        import numpy as np

        assert self._model is not None
        vecs = self._model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        if progress:
            progress(len(texts), len(texts))
        return np.asarray(vecs, dtype=float).tolist()


def build_embedder(
    model_name: str,
    fallback: str = "hashing",
    batch_size: int = 64,
    status: StatusFn | None = None,
):
    """Build the configured embedder, falling back to hashing if imports fail."""
    if model_name in {"hashing", "hashing-v2", "auto"}:
        return HashingStudyEmbedder()
    try:
        import sentence_transformers  # noqa: F401  (import check only)
    except Exception as exc:  # noqa: BLE001 - broken installs are varied
        if fallback != "hashing":
            raise StudyError(
                f"embedding backend unavailable ({type(exc).__name__}: {exc}). "
                "Install sentence-transformers/torch or set study.embedding_model: hashing"
            ) from exc
        if status:
            status(
                f"embedding model unavailable ({type(exc).__name__}); "
                "using pure-Python hashing fallback"
            )
        return HashingStudyEmbedder()
    return SentenceTransformerEmbedder(model_name, batch_size=batch_size, status=status)
