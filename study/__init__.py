"""Study subsystem: local PDF RAG with mandatory page citations.

Attributes are imported lazily so that `python -m study.ingest` does not
pre-import the module it is about to execute (runpy warning).
"""

from __future__ import annotations

__all__ = ["StudyError", "StudyService"]


def __getattr__(name: str):
    if name == "StudyError":
        from .embeddings import StudyError

        return StudyError
    if name == "StudyService":
        from .service import StudyService

        return StudyService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
