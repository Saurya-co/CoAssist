"""Session — the UI-agnostic application service layer.

This is the single place where the agent, the scheduler, the quota ledger, the
cache, the session memory, the study subsystem and the student profile are
wired together. It used to live inside the rich CLI (`cli/main.py`); it now
lives here so that *any* front end can drive it.

Two rules:

1. **No printing.** Every method returns plain data (dicts / dataclasses /
   lists) or raises `SessionError`. The front end decides how to render it.
2. **No UI imports.** This module must never import `rich`, `nicegui`, `textual`
   or anything else UI-ish — it is the layer *below* the UI.

Streaming is delivered through `SessionEvents` callbacks so a desktop app can
push deltas into its event loop while the CLI prints them.

Threading: `Session` is **not** thread-safe. A GUI must drive it from a single
worker thread (NiceGUI's `run.io_bound` does exactly that) and marshal the
callbacks back to its own loop.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from core.agent import Agent, AgentResult
from core.cache import Cache
from core.config import AppConfig, load_config
from core.memory import Memory
from core.providers import Provider, ProviderError, build_providers
from core.quota import QuotaLedger
from core.literature import LiteratureService, make_literature_tool
from core.mcp_client import MCPClientManager
from core.scheduler import Scheduler
from core.tools import ToolRegistry, build_default_registry
from core.web import WebService, WebStore, make_web_tools
from ee import (
    CIRCUIT_SPEC,
    CONTROL_SPEC,
    LOGIC_SPEC,
    PHASOR_SPEC,
    PLOTTER_SPEC,
    POWERFLOW_SPEC,
    SIGNALS_SPEC,
    SIM_SPEC,
    SCHEMATIC_SPEC,
    SPICE_SPEC,
)
from study import StudyError, StudyService
from study.citations import verify_citations
from study.planner import adapt_schedule, build_schedule, parse_syllabus
from study.profile import PlanEntry, QuizItem, StudentProfile
from study.prompts import system_prompt_for
from study.quiz import QuizManager, export_apkg, ground_item, parse_quiz_json

__all__ = ["Session", "SessionError", "SessionEvents", "MODES"]

MODES = ("general", "solve", "tutor", "quiz", "plan")


class SessionError(Exception):
    """A user-facing failure.

    The message is safe to show verbatim in any UI — it is already phrased for
    a human, not for a stack trace.
    """


@dataclass
class SessionEvents:
    """Callbacks fired while the session works.

    All callbacks are optional and may be invoked from a worker thread.
    """

    text: Callable[[str], None] | None = None
    tool: Callable[[str, dict], None] | None = None
    tool_done: Callable[[str, str], None] | None = None
    error: Callable[[str], None] | None = None
    status: Callable[[str], None] | None = None

    def fire_text(self, delta: str) -> None:
        if self.text:
            self.text(delta)

    def fire_tool(self, name: str, args: dict) -> None:
        if self.tool:
            self.tool(name, args)

    def fire_tool_done(self, name: str, result: str) -> None:
        if self.tool_done:
            self.tool_done(name, result)

    def fire_error(self, message: str) -> None:
        if self.error:
            self.error(message)

    def fire_status(self, message: str) -> None:
        if self.status:
            self.status(message)


@dataclass
class QuizOutcome:
    """Result of grading one quiz answer."""

    correct: bool
    reason: str
    interval_days: float
    mastery: float
    explanation: str = ""
    citation: str = ""
    item_id: int = 0


class Session:
    """The application service layer.

    Example
    -------
    >>> session = Session()                          # doctest: +SKIP
    >>> session.set_mode("solve")                    # doctest: +SKIP
    >>> session.chat("Find the Thevenin equivalent")  # doctest: +SKIP
    """

    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        events: SessionEvents | None = None,
        state_dir: Path | None = None,
    ):
        self.config = config or load_config()
        self.events = events or SessionEvents()
        self.providers = build_providers(self.config)
        self.model_overrides: dict[str, str] = {}
        self.config.workspace.mkdir(parents=True, exist_ok=True)

        # State lives next to the study database so one directory holds
        # everything (and the desktop app can be started from any cwd).
        self.state_dir = Path(state_dir) if state_dir else self.config.study_cfg.db_path.parent
        self.state_dir.mkdir(parents=True, exist_ok=True)

        self.ledger = QuotaLedger(self.state_dir / "ledger.db")
        self.cache = Cache(self.state_dir / "cache.db", self.config.cache_cfg)
        self.web_store = WebStore(self.state_dir / "web.db")
        self.web = WebService(self.config.web_cfg, self.web_store)
        self.literature = LiteratureService(
            timeout=self.config.web_cfg.timeout,
            contact_email=self.config.web_cfg.contact_email,
            store=self.web_store,
        )
        self.mcp = MCPClientManager(self.config.mcp_cfg)
        self.scheduler = Scheduler(
            self.providers,
            self.config.scheduler_order,
            self.ledger,
            self.config.scheduler_cfg,
            provider_cfgs=self.config.providers,
        )
        self.memory = Memory(self.state_dir / "memory.db")
        self.history = self.memory.recent(self.config.history_window)
        self.session_start = time.time()

        self.mode = "general"
        self.study = StudyService(self.config.study_cfg, status=self._on_study_status)
        self.profile = StudentProfile(self.config.study_cfg.db_path)
        mcp_specs: list = []
        if self.config.mcp_cfg.servers:
            try:
                mcp_specs = self.mcp.refresh()
            except Exception:  # noqa: BLE001 - MCP is additive, never fatal
                mcp_specs = []
        self.registry = build_default_registry(
            self.config.workspace,
            rag_tool=self.study.tool(),
            extra_tools=[
                PHASOR_SPEC,
                CIRCUIT_SPEC,
                SIM_SPEC,
                PLOTTER_SPEC,
                SCHEMATIC_SPEC,
                CONTROL_SPEC,
                SIGNALS_SPEC,
                LOGIC_SPEC,
                POWERFLOW_SPEC,
                SPICE_SPEC,
                *make_web_tools(self.web),
                make_literature_tool(self.literature),
                *mcp_specs,
            ],
            context={"github": self.config.github_cfg},
        )
        self.quiz = QuizManager(self.profile, self.study)
        self.agent = Agent(
            scheduler=self.scheduler,
            tools=self.registry,
            memory=self.memory,
            step_budget=self.config.step_budget,
            cache=self.cache,
            on_text=self.events.fire_text,
            on_tool=self.events.fire_tool,
            on_tool_done=self.events.fire_tool_done,
            on_error=self.events.fire_error,
            on_status=self.events.fire_status,
            history_window=self.config.history_window,
        )

    # ------------------------------------------------------------- internals

    def _on_study_status(self, message: str) -> None:
        self.events.fire_status(message)

    def _close_stream(self) -> None:
        """Hook kept so front ends can reset their streaming state."""

    # ---------------------------------------------------------------- basics

    def active(self) -> Provider | None:
        """The provider the scheduler would pick right now (may be None)."""
        return self.scheduler.pick()

    def model_for(self, provider: Provider) -> str:
        return self.model_overrides.get(
            provider.name, provider.cfg.default_model  # type: ignore[attr-defined]
        )

    def set_mode(self, mode: str) -> str:
        """Switch study mode. Returns the normalized mode name."""
        normalized = (mode or "").lower().strip()
        if normalized in ("chat", "off"):
            normalized = "general"
        if normalized not in MODES:
            raise SessionError(
                f"unknown mode '{mode}' — expected one of {', '.join(MODES)}"
            )
        self.mode = normalized
        return normalized

    def clear_history(self) -> None:
        """Reset the conversation (persisted memory included)."""
        self.memory.clear()
        self.history.clear()

    def history_messages(self) -> list[dict]:
        """User/assistant turns as plain dicts, for rendering on startup."""
        return [
            {"role": m.role, "content": m.content}
            for m in self.history
            if m.role in ("user", "assistant") and m.content
        ]

    def plots_dir(self) -> str:
        """Directory holding generated plot PNGs (created on demand)."""
        target = self.config.workspace / "plots"
        target.mkdir(parents=True, exist_ok=True)
        return str(target)

    def uploads_dir(self) -> str:
        """Directory where the desktop app saves user-uploaded files."""
        target = self.config.workspace / "uploads"
        target.mkdir(parents=True, exist_ok=True)
        return str(target)

    def last_plot_paths(self, limit: int = 20) -> list[str]:
        """Recently generated plot files (newest first), for artifacts panels."""
        plots = self.config.workspace / "plots"
        if not plots.is_dir():
            return []
        files = sorted(
            (p for p in plots.iterdir() if p.suffix.lower() == ".png"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return [str(p) for p in files[:limit]]

    def close(self) -> None:
        """Release every resource (idempotent-ish; safe in a finally block)."""
        for closeable in (
            self.memory,
            self.ledger,
            self.cache,
            self.web_store,
            self.study,
            self.profile,
            *self.providers.values(),
        ):
            try:
                closeable.close()
            except Exception:  # pragma: no cover - best-effort teardown
                pass
        self.mcp.close()

    # ------------------------------------------------------------------ chat

    def chat(self, text: str) -> AgentResult:
        """Send one user turn and return the agent result.

        Streams through `SessionEvents` while it works. Raises `SessionError`
        when no provider is usable or the turn failed.
        """
        text = (text or "").strip()
        if not text:
            raise SessionError("empty message")

        if not self.scheduler.candidates({"tools"}):
            raise SessionError(
                "no provider available (no keys, all cooling down, or quota exhausted)"
            )

        self.study.reset_retrieval()
        verifier = None
        if self.mode in ("solve", "tutor"):
            pairs = self.study.retrieved_pairs
            verifier = lambda answer: verify_citations(answer, pairs())  # noqa: E731

        try:
            result = self.agent.run(
                self.history,
                text,
                model_by_provider=self.model_overrides,
                verify=verifier,
                system_prompt=system_prompt_for(self.mode),
            )
        except ProviderError as exc:
            raise SessionError(str(exc)) from exc
        finally:
            self._close_stream()
        return result

    # ----------------------------------------------------------------- study

    def ingest(
        self,
        path: str | Path,
        *,
        force: bool = False,
        progress: Callable[[int, int], None] | None = None,
    ) -> dict:
        """Ingest a PDF, text file, audio/video or image into the study library.

        Audio/video files are transcribed (M6c `transcribe` tool); images are
        OCR'd (M6c `latex_ocr` tool). The resulting text is chunked, embedded
        and stored like any document page, so transcripts feed the study RAG
        pipeline. Returns the ingestion summary (`title`, `pages`, `chunks`,
        `skipped`).
        """
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = Path.cwd() / p
        if not p.exists():
            raise SessionError(f"not found: {p}")
        try:
            return self.study.ingest(p, force=force, progress=progress)
        except StudyError as exc:
            raise SessionError(str(exc)) from exc

    def reindex(self, progress: Callable[[int, int], None] | None = None) -> int:
        """Re-embed every chunk (after changing the embedding model)."""
        if self.study.stats()["chunks"] == 0:
            raise SessionError("nothing to reindex — no documents ingested")
        try:
            return self.study.reindex(progress=progress)
        except StudyError as exc:
            raise SessionError(str(exc)) from exc

    def docs(self) -> list[dict]:
        """Ingested documents."""
        return self.study.docs()

    def remove_document(self, doc_id: int) -> dict:
        """Remove one document from the study library (index, chunks, vectors).

        Raises `SessionError` if there is no indexed document with that id.
        """
        doc = self.study.remove_document(doc_id)
        if doc is None:
            raise SessionError(f"no indexed document with id {doc_id}")
        return doc

    def study_stats(self) -> dict:
        """Library statistics (documents, chunks, vectors, lexical index)."""
        return self.study.stats()

    # ----------------------------------------------------------------- quiz

    def quiz_pending(self, topic: str = "", limit: int = 5) -> list[QuizItem]:
        """Quiz items due for review (optionally filtered by topic)."""
        return self.profile.due_items(limit=limit, topic=topic or None)

    def quiz_generate(self, topic: str, count: int = 5) -> list[QuizItem]:
        """Generate grounded quiz items for a topic.

        Raises `SessionError` if the model produced nothing usable.
        """
        self.study.reset_retrieval()
        prompt = self.quiz.build_prompt(topic, count)
        try:
            result = self.agent.run(
                self.history,
                prompt,
                model_by_provider=self.model_overrides,
                system_prompt=system_prompt_for("quiz"),
                use_cache=False,
            )
        except ProviderError as exc:
            raise SessionError(str(exc)) from exc

        raw = parse_quiz_json(result.text)
        if not raw:
            raise SessionError(
                "the model did not return usable quiz JSON — try a different topic"
            )
        passages = [getattr(p, "text", str(p)) for p in self.study.last_passages()]
        grounded, rejected = [], 0
        for item in raw:
            ok, _why = ground_item(item, passages)
            if ok:
                grounded.append(item)
            else:
                rejected += 1
        if rejected:
            self.events.fire_status(
                f"{rejected} item(s) dropped — answer not grounded in the retrieved passages"
            )
        if not grounded:
            raise SessionError(
                "could not build grounded quiz items for that topic"
            )
        ids = self.quiz.store_items(grounded, topic, source="generated")
        return [self.profile.get_item(i) for i in ids if i]

    def quiz_answer(self, item: QuizItem, response: str) -> QuizOutcome:
        """Grade one answer and update SM-2 scheduling + topic mastery."""
        correct, reason, updated = self.quiz.record(item, response)
        return QuizOutcome(
            correct=correct,
            reason=reason,
            interval_days=updated.interval_days,
            mastery=self.profile.mastery(item.topic),
            explanation=item.explanation,
            citation=item.citation,
            item_id=item.id,
        )

    def quiz_stats(self) -> dict:
        """Aggregate quiz statistics."""
        return self.profile.quiz_stats()

    def quiz_export(
        self, path: str, topic: str | None = None, deck_name: str = "Agentic AI"
    ) -> dict:
        """Export quiz items to an Anki .apkg package."""
        return export_apkg(self.profile, path, deck_name=deck_name, topic=topic)

    # -------------------------------------------------------------- profile

    def profile_topics(self) -> list[dict]:
        """Every topic with mastery, attempts and last-seen timestamp."""
        return self.profile.topics()

    def weak_topics(self, limit: int = 5) -> list[dict]:
        """Topics with low mastery (drive quiz targeting and plan adaptation)."""
        return self.profile.weak_topics(limit=limit)

    # ----------------------------------------------------------------- plan

    def plan_entries(self) -> list[dict]:
        """The stored study plan."""
        return self.profile.load_plan()

    def plan_build(self, path: str | Path) -> list[dict]:
        """Build a spaced schedule from a syllabus file (txt, md or pdf)."""
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = Path.cwd() / p
        if not p.exists():
            raise SessionError(f"file not found: {p}")
        try:
            if p.suffix.lower() == ".pdf":
                from study.ingest import extract_pdf

                pages, _title, _count = extract_pdf(p, 20)
                text = "\n".join(pages)
            else:
                text = p.read_text(encoding="utf-8", errors="replace")
        except StudyError as exc:
            raise SessionError(str(exc)) from exc
        except OSError as exc:
            raise SessionError(f"cannot read syllabus: {exc}") from exc

        topics = parse_syllabus(text)
        if not topics:
            raise SessionError("could not find any topics in that syllabus")
        weak = [t["topic"] for t in self.profile.weak_topics(limit=5)]
        schedule = build_schedule(topics, weak_topics=weak)
        self.profile.save_plan([e.as_dict() for e in schedule])
        return self.profile.load_plan()

    def plan_adapt(self) -> list[dict]:
        """Re-plan around the student's weak topics."""
        entries = self.profile.load_plan()
        if not entries:
            raise SessionError("no plan yet — build one from a syllabus first")
        weak = [t["topic"] for t in self.profile.weak_topics(limit=5)]
        adapted = adapt_schedule(entries, weak)
        self.profile.save_plan([e.as_dict() for e in adapted])
        return self.profile.load_plan()

    # ---------------------------------------------------------------- status

    def status_rows(self) -> list[dict]:
        """Per-provider quota ledger rows."""
        return self.scheduler.status_rows()

    def status_snapshot(self) -> dict:
        """Everything the status screen needs, in one dict."""
        cache_stats = self.cache.stats()
        study = self.study.stats()
        return {
            "rows": self.status_rows(),
            "allow_paid": self.config.allow_paid,
            "step_budget": self.config.step_budget,
            "history_len": len(self.history),
            "tools_count": len(self.registry.names()),
            "cache": cache_stats,
            "study": study,
            "web": self.web.stats(),
            "mcp": self.mcp.status(),
            "mode": self.mode,
            "session_hits": cache_stats["session_hits"],
            "session_lookups": cache_stats["session_hits"]
            + cache_stats["session_misses"],
        }

    def cost_snapshot(self) -> dict:
        """Session efficiency report (tokens, latency, cache hit rate, $0)."""
        providers = self.scheduler.ledger.session_stats(self.session_start)
        cache_stats = self.cache.stats()
        total = cache_stats["session_hits"] + cache_stats["session_misses"]
        return {
            "providers": providers,
            "cache": cache_stats,
            "cache_lookups": total,
            "cache_hit_rate": (cache_stats["session_hits"] / total * 100) if total else None,
            "api_calls_avoided": cache_stats["session_hits"],
            "allow_paid": self.config.allow_paid,
            "cost": 0.0,
        }

    def keys_snapshot(self) -> list[dict]:
        """Provider key status + signup links."""
        rows = []
        for name, cfg in self.config.providers.items():
            provider = self.providers.get(name)
            rows.append(
                {
                    "provider": name,
                    "env_key": cfg.env_key,
                    "configured": provider is not None and provider.configured(),
                    "signup_url": cfg.signup_url,
                }
            )
        return rows

    def mcp_status(self) -> list[dict]:
        """Per-MCP-server state (transport, connected, tools, error)."""
        return self.mcp.status()

    def mcp_refresh(self) -> list[str]:
        """(Re)discover MCP servers and register their tools in the registry."""
        specs = self.mcp.refresh()
        for spec in specs:
            self.registry.register(spec)
        return [spec.name for spec in specs]

    def models_for(self, provider_name: str) -> list[str]:
        """Free models offered by a provider (live list where available)."""
        provider = self.providers.get(provider_name)
        if provider is None:
            raise SessionError(f"unknown provider: {provider_name}")
        try:
            return provider.list_models()
        except ProviderError as exc:
            raise SessionError(str(exc)) from exc

    def set_model(self, provider_name: str, model: str) -> None:
        """Override the model used for a provider."""
        provider = self.providers.get(provider_name)
        if provider is None:
            raise SessionError(f"unknown provider: {provider_name}")
        check = getattr(provider, "_check_model", None)
        if callable(check):
            try:
                check(model)
            except ProviderError as exc:
                raise SessionError(str(exc)) from exc
        self.model_overrides[provider_name] = model

    def tools_snapshot(self) -> list[dict]:
        """Registered tools with their descriptions."""
        return [
            {"name": spec.name, "description": spec.description}
            for spec in (
                self.registry._tools[name] for name in self.registry.names()  # noqa: SLF001
            )
        ]

    def banner_snapshot(self) -> dict:
        """Header information for the app shell."""
        active = self.scheduler.pick({"tools"})
        study = self.study.stats()
        return {
            "provider": active.name if active else None,
            "model": self.model_for(active) if active else None,
            "mode": self.mode,
            "documents": study["documents"],
            "chunks": study["chunks"],
            "allow_paid": self.config.allow_paid,
            "has_keys": bool(active),
        }
