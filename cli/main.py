"""Agentic AI CLI — M4: EE tools, study RAG, tutor/solve/quiz/plan modes.

Commands: /ingest /docs /mode /quiz /plan /profile /cost /tools /keys /model
/status /clear /help
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Legacy Windows consoles default to cp1252 and crash on Unicode (✓, ›, ...).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

from core.agent import Agent
from core.cache import Cache
from core.config import load_config
from core.memory import Memory
from core.providers import (
    AuthError,
    Provider,
    ProviderError,
    RateLimitError,
    build_providers,
)
from core.quota import QuotaLedger
from core.scheduler import Scheduler
from core.tools import build_default_registry
from ee import CIRCUIT_SPEC, PHASOR_SPEC, PLOTTER_SPEC, SIM_SPEC
from study import StudyError, StudyService
from study.citations import verify_citations
from study.planner import adapt_schedule, build_schedule, parse_syllabus
from study.prompts import system_prompt_for
from study.profile import StudentProfile
from study.quiz import QuizManager, ground_item, parse_quiz_json

console = Console()

HELP = """\
[bold]/mode[/]            show study mode (general | solve | tutor | quiz | plan)
[bold]/mode <name>[/]     switch mode — study modes ground answers in your PDFs
[bold]/ingest <pdf>[/]    add a textbook PDF to the local study library (--force re-ingest)
[bold]/docs[/]            list ingested documents
[bold]/reindex[/]         re-embed all chunks (after changing embedding model)
[bold]/quiz <topic>[/]    generate + run a quiz from your material (SM-2 spaced repetition)
[bold]/quiz stats[/]      quiz statistics (items, attempts, accuracy, due)
[bold]/plan <file>[/]     build a study schedule from a syllabus file
[bold]/plan show|adapt[/] show the current plan / re-plan for weak topics
[bold]/profile[/]         topic mastery, weak topics, progress
[bold]/cost[/]            session efficiency report (tokens, latency, cache, $0)
[bold]/tools[/]           list registered tools
[bold]/keys[/]            show provider key status + signup links
[bold]/model[/]           list free models for the active provider
[bold]/model <id>[/]      switch model (free models only)
[bold]/status[/]          quota ledger + cooldowns + cache + study state
[bold]/clear[/]           reset conversation history (persisted)
[bold]/help[/]            this help
[bold]/exit[/]            quit (Ctrl+C also works)"""


class ChatApp:
    def __init__(self):
        self.config = load_config()
        self.providers = build_providers(self.config)
        self.model_overrides: dict[str, str] = {}
        self.config.workspace.mkdir(parents=True, exist_ok=True)

        state_dir = Path("data")
        self.ledger = QuotaLedger(state_dir / "ledger.db")
        self.cache = Cache(state_dir / "cache.db", self.config.cache_cfg)
        self.scheduler = Scheduler(
            self.providers,
            self.config.scheduler_order,
            self.ledger,
            self.config.scheduler_cfg,
            provider_cfgs=self.config.providers,
        )
        self.memory = Memory(state_dir / "memory.db")
        self.history = self.memory.recent(self.config.history_window)
        self.session_start = time.time()

        self.mode = "general"
        self.study = StudyService(self.config.study_cfg, status=self._study_status)
        self.profile = StudentProfile(self.config.study_cfg.db_path)
        self.registry = build_default_registry(
            self.config.workspace,
            rag_tool=self.study.tool(),
            extra_tools=[PHASOR_SPEC, CIRCUIT_SPEC, SIM_SPEC, PLOTTER_SPEC],
        )
        self._stream_open = False
        self.agent = Agent(
            scheduler=self.scheduler,
            tools=self.registry,
            memory=self.memory,
            step_budget=self.config.step_budget,
            cache=self.cache,
            on_text=self._on_text,
            on_tool=self._on_tool,
            on_tool_done=self._on_tool_done,
            on_error=self._on_error,
        )

    # ------------------------------------------------------------------ callbacks

    def _on_text(self, delta: str) -> None:
        self._stream_open = True
        console.print(delta, end="", markup=False, highlight=False, soft_wrap=True)

    def _close_stream(self) -> None:
        if self._stream_open:
            console.print()
            self._stream_open = False

    def _on_tool(self, name: str, args: dict) -> None:
        self._close_stream()
        shown = json.dumps(args, ensure_ascii=False)
        if len(shown) > 70:
            shown = shown[:70] + "…"
        console.print(f"[dim]⚙ {name} {shown}[/]")

    def _on_tool_done(self, name: str, result: str) -> None:
        first = result.strip().splitlines()[0] if result.strip() else ""
        if len(first) > 100:
            first = first[:100] + "…"
        console.print(f"[dim]   ↳ {first}[/]")

    def _on_error(self, message: str) -> None:
        self._close_stream()
        console.print(f"[yellow]{message}[/]")

    def _study_status(self, message: str) -> None:
        console.print(f"[dim]· {message}[/]")

    # ------------------------------------------------------------------ helpers

    def active(self) -> Provider | None:
        return self.scheduler.pick()

    def model_for(self, provider: Provider) -> str:
        return self.model_overrides.get(
            provider.name, provider.cfg.default_model  # type: ignore[attr-defined]
        )

    def banner(self) -> None:
        active = self.scheduler.pick({"tools"})
        study = self.study.stats()
        mode = f"mode: [bold]{self.mode}[/] · study library: {study['documents']} docs / {study['chunks']} chunks"
        if active:
            subtitle = (
                f"[green]active:[/] {active.name} · {self.model_for(active)}   "
                f"[dim]$0 guard: {'OFF (paid allowed)' if self.config.allow_paid else 'ON'}[/]\n"
                f"[dim]{mode}[/]"
            )
        else:
            subtitle = "[yellow]no API keys configured — run /keys for onboarding[/]"
        console.print(
            Panel(
                "[bold]Agentic AI[/] [dim]M4 — EE tools + study RAG/quiz/plan[/]\n" + subtitle,
                border_style="cyan",
            )
        )
        if not active:
            self.show_keys()

    # ----------------------------------------------------------------- commands

    def show_tools(self) -> None:
        table = Table(title="Registered tools", border_style="cyan")
        table.add_column("Tool")
        table.add_column("Description")
        for spec in [
            self.registry._tools[n] for n in self.registry.names()  # noqa: SLF001
        ]:
            table.add_row(spec.name, spec.description.split(".")[0] + ".")
        console.print(table)
        console.print(f"[dim]workspace: {self.config.workspace}[/]")

    # ------------------------------------------------------------------ study

    def set_mode(self, arg: str | None) -> None:
        if not arg:
            console.print(
                f"mode: [bold]{self.mode}[/]   "
                "[dim](general | solve | tutor | quiz | plan)[/]"
            )
            return
        mode = arg.lower().strip()
        if mode in ("general", "chat", "off"):
            mode = "general"
        if mode not in ("general", "solve", "tutor", "quiz", "plan"):
            console.print("[yellow]usage: /mode general|solve|tutor|quiz|plan[/]")
            return
        self.mode = mode
        if mode != "general" and self.study.stats()["documents"] == 0:
            console.print(
                "[yellow]No documents ingested yet — use /ingest <path-to-pdf> "
                "for grounded, cited answers.[/]"
            )
        console.print(f"[green]mode → {mode}[/]")

    def show_docs(self) -> None:
        docs = self.study.docs()
        if not docs:
            console.print(
                "[yellow]No documents yet.[/] Add one with /ingest <path-to-pdf>."
            )
            return
        table = Table(title="Study library", border_style="cyan")
        table.add_column("#")
        table.add_column("Title")
        table.add_column("Pages")
        table.add_column("Chunks")
        table.add_column("Path")
        for doc in docs:
            table.add_row(
                str(doc["id"]),
                doc["title"],
                str(doc["pages"]),
                str(doc["chunk_count"]),
                doc["path"],
            )
        console.print(table)
        stats = self.study.stats()
        model = stats["embedding_model"] or self.config.study_cfg.embedding_model
        console.print(
            f"[dim]embedding: {model} ({stats['embedding_dim'] or '?'}-dim) · "
            f"vectors: {'sqlite-vec' if stats['vec'] else 'brute force'} · "
            f"lexical: {'FTS5' if stats['fts'] else 'off'} · "
            f"top-k: {self.config.study_cfg.top_k}[/]"
        )

    def ingest(self, arg: str) -> None:
        if not arg:
            console.print("[yellow]usage: /ingest <path-to-pdf> [--force][/]")
            return
        force = "--force" in arg
        path_text = arg.replace("--force", "").strip().strip('"').strip("'")
        path = Path(path_text).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.exists():
            console.print(f"[red]not found: {path}[/]")
            return
        try:
            with console.status(f"Ingesting {path.name}...") as status:

                def progress(done: int, total: int) -> None:
                    status.update(f"Embedding {done}/{total} chunks…")

                summary = self.study.ingest(path, force=force, progress=progress)
        except StudyError as exc:
            console.print(f"[red]{exc}[/]")
            return
        if summary["skipped"]:
            console.print(
                f"[yellow]Already ingested:[/] '{summary['title']}' "
                f"({summary['chunks']} chunks). Use /ingest <path> --force to re-ingest."
            )
        else:
            console.print(
                f"[green]Added[/] '{summary['title']}': {summary['pages']} pages, "
                f"{summary['chunks']} chunks."
            )
            if self.mode == "general":
                console.print(
                    "[dim]Tip: /mode solve or /mode tutor for cited study answers.[/]"
                )

    def reindex(self) -> None:
        total = self.study.stats()["chunks"]
        if total == 0:
            console.print("[yellow]Nothing to reindex — no documents ingested.[/]")
            return
        try:
            with console.status(f"Re-embedding {total} chunks...") as status:

                def progress(done: int, posted: int) -> None:
                    status.update(f"Re-embedding {done}/{posted} chunks…")

                count = self.study.reindex(progress=progress)
        except StudyError as exc:
            console.print(f"[red]{exc}[/]")
            return
        console.print(f"[green]Reindexed {count} chunks.[/]")

    # ------------------------------------------------------------- quiz/plan

    def show_profile(self) -> None:
        topics = self.profile.topics()
        stats = self.profile.quiz_stats()
        table = Table(title="Student profile", border_style="cyan")
        table.add_column("Topic")
        table.add_column("Mastery")
        table.add_column("Attempts")
        table.add_column("Correct")
        table.add_column("Last seen")
        if not topics:
            console.print(
                "[yellow]No topic history yet — run /quiz <topic> to start.[/]"
            )
        for topic in topics:
            bar_len = int(round(topic["mastery"] * 20))
            bar = "[green]" + "█" * bar_len + "[/]" + "[dim]" + "░" * (20 - bar_len) + "[/]"
            last = time.strftime("%Y-%m-%d", time.localtime(topic["last_seen"])) if topic["last_seen"] else "—"
            table.add_row(
                topic["topic"], bar, str(topic["attempts"]), str(topic["correct"]), last
            )
        if topics:
            console.print(table)
        weak = self.profile.weak_topics(limit=5)
        console.print(
            "weak topics: "
            + (", ".join(f"{w['topic']} ({w['mastery']:.0%})" for w in weak) if weak else "none yet")
        )
        console.print(
            f"quiz: {stats['items']} items · {stats['attempts']} attempts · "
            f"accuracy {stats['accuracy'] if stats['accuracy'] is not None else '—'} · "
            f"{stats['due_now']} due now"
        )

    def generate_quiz_items(self, topic: str, count: int = 5) -> list:
        manager = QuizManager(self.profile, self.study)
        self.study.reset_retrieval()
        prompt = manager.build_prompt(topic, count)
        try:
            result = self.agent.run(
                self.history,
                prompt,
                model_by_provider=self.model_overrides,
                system_prompt=system_prompt_for("quiz"),
                use_cache=False,
            )
        except ProviderError as exc:
            console.print(f"[red]{exc}[/]")
            return []
        raw = parse_quiz_json(result.text)
        if not raw:
            console.print(
                "[red]The model did not return usable quiz JSON — try a different topic.[/]"
            )
            return []
        passages = [getattr(p, "text", str(p)) for p in self.study.last_passages()]
        grounded, rejected = [], 0
        for item in raw:
            ok, _why = ground_item(item, passages)
            if ok:
                grounded.append(item)
            else:
                rejected += 1
        if rejected:
            console.print(
                f"[dim]{rejected} item(s) dropped — answer not grounded in the retrieved passages.[/]"
            )
        if not grounded:
            return []
        ids = manager.store_items(grounded, topic, source="generated")
        return [self.profile.get_item(i) for i in ids if i]

    def run_quiz(self, arg: str) -> None:
        arg = arg.strip()
        if arg.lower() == "stats":
            stats = self.profile.quiz_stats()
            console.print(
                f"quiz: {stats['items']} items · {stats['attempts']} attempts · "
                f"correct {stats['correct']} · accuracy "
                f"{stats['accuracy'] if stats['accuracy'] is not None else '—'} · "
                f"{stats['due_now']} due now"
            )
            self.show_profile()
            return

        manager = QuizManager(self.profile, self.study)
        topic = "" if arg.lower() == "due" else arg
        items = self.profile.due_items(limit=5, topic=topic or None)
        if not items:
            if not topic:
                console.print(
                    "[yellow]No quiz items due. Use /quiz <topic> to generate items "
                    "from your material.[/]"
                )
                return
            console.print(f"[dim]Generating a quiz on '{topic}' from your material...[/]")
            items = self.generate_quiz_items(topic, count=5)
            if not items:
                console.print("[red]Could not build grounded quiz items for that topic.[/]")
                return
        correct_count = 0
        for item in items:
            console.print(f"\n[bold cyan]Q:[/] {item.question}")
            for i, choice in enumerate(item.choices):
                console.print(f"  [bold]{chr(65 + i)})[/] {choice}")
            try:
                response = console.input("[bold]answer[/] ").strip()
            except (KeyboardInterrupt, EOFError):
                break
            correct, reason, updated = manager.record(item, response)
            correct_count += int(correct)
            mark = "[green]correct[/]" if correct else "[red]incorrect[/]"
            console.print(f"{mark} ({reason})")
            if item.explanation:
                console.print(f"[dim]why: {item.explanation}[/]")
            if item.citation:
                console.print(f"[dim]{item.citation}[/]")
            console.print(
                f"[dim]next review in {updated.interval_days:g} day(s) · "
                f"topic mastery {self.profile.mastery(item.topic):.0%}[/]"
            )
        console.print(f"\n[bold]score:[/] {correct_count}/{len(items)}")

    def show_plan(self, entries: list[dict]) -> None:
        table = Table(title="Study plan", border_style="cyan")
        table.add_column("Week")
        table.add_column("Day")
        table.add_column("Topic")
        table.add_column("Focus")
        table.add_column("Due")
        for entry in entries:
            table.add_row(
                str(entry["week"]),
                str(entry["day_offset"]),
                entry["topic"],
                entry["focus"],
                entry["due_date"],
            )
        console.print(table)

    def run_plan(self, arg: str) -> None:
        arg = arg.strip()
        if not arg or arg.lower() == "show":
            entries = self.profile.load_plan()
            if not entries:
                console.print(
                    "[yellow]No plan yet — use /plan <syllabus-file> (txt, md or pdf).[/]"
                )
                return
            self.show_plan(entries)
            return
        if arg.lower() == "adapt":
            entries = self.profile.load_plan()
            if not entries:
                console.print("[yellow]No plan yet — use /plan <syllabus-file> first.[/]")
                return
            weak = [t["topic"] for t in self.profile.weak_topics(limit=5)]
            adapted = adapt_schedule(entries, weak)
            self.profile.save_plan([e.as_dict() for e in adapted])
            console.print(
                f"[green]Plan re-adapted[/] for {len(weak)} weak topic(s): "
                + (", ".join(weak) if weak else "none")
            )
            self.show_plan(self.profile.load_plan())
            return

        path = Path(arg).expanduser()
        if not path.exists():
            console.print(f"[red]file not found: {path}[/]")
            return
        try:
            if path.suffix.lower() == ".pdf":
                from study.ingest import extract_pdf

                pages, _title, _count = extract_pdf(path, 20)
                text = "\n".join(pages)
            else:
                text = path.read_text(encoding="utf-8", errors="replace")
        except StudyError as exc:
            console.print(f"[red]{exc}[/]")
            return
        except OSError as exc:
            console.print(f"[red]cannot read syllabus: {exc}[/]")
            return
        topics = parse_syllabus(text)
        if not topics:
            console.print("[red]Could not find any topics in that syllabus.[/]")
            return
        weak = [t["topic"] for t in self.profile.weak_topics(limit=5)]
        schedule = build_schedule(topics, weak_topics=weak)
        self.profile.save_plan([e.as_dict() for e in schedule])
        console.print(
            f"[green]Plan built[/] from {len(topics)} topic(s), {len(schedule)} session(s)."
            + (f" Weak topics boosted: {', '.join(weak)}." if weak else "")
        )
        self.show_plan(self.profile.load_plan())

    def show_keys(self) -> None:
        table = Table(title="Provider keys", border_style="cyan")
        table.add_column("Provider")
        table.add_column("Env variable")
        table.add_column("Status")
        table.add_column("Free signup")
        for name, cfg in self.config.providers.items():
            provider = self.providers.get(name)
            ok = provider is not None and provider.configured()
            table.add_row(
                name,
                cfg.env_key,
                "[green]configured ✓[/]" if ok else "[yellow]missing[/]",
                cfg.signup_url,
            )
        console.print(table)
        console.print(
            "[dim]Add keys to [bold].env[/] (copy from .env.example). "
            "One key is enough — OpenRouter recommended first. "
            "Restart after editing .env.[/]"
        )

    def show_status(self) -> None:
        rows = self.scheduler.status_rows()
        table = Table(title="Quota ledger", border_style="cyan")
        table.add_column("Provider")
        table.add_column("Key")
        table.add_column("RPM")
        table.add_column("Today")
        table.add_column("Hdr left")
        table.add_column("Health")
        table.add_column("Avg TTFT")
        table.add_column("Cooldown")
        for row in rows:
            rpm = (
                f"{row['rpm_now']}/{row['rpm_limit']}"
                if row["rpm_limit"]
                else str(row["rpm_now"])
            )
            daily = (
                f"{row['daily_now']}/{row['daily_limit']}"
                if row["daily_limit"]
                else str(row["daily_now"])
            )
            cooldown = (
                f"[yellow]{row['cooldown']:.0f}s[/]" if row["cooldown"] > 0 else "—"
            )
            ttft = f"{row['avg_ttft']:.0f} ms" if row["avg_ttft"] else "—"
            table.add_row(
                row["provider"],
                "[green]✓[/]" if row["configured"] else "[yellow]missing[/]",
                rpm,
                daily,
                str(row["remaining_hdr"]) if row["remaining_hdr"] is not None else "—",
                f"{row['health'] * 100:.0f}%",
                ttft,
                cooldown,
            )
        console.print(table)
        stats = self.cache.stats()
        guard = (
            "[red]OFF — paid models allowed[/]"
            if self.config.allow_paid
            else "[green]ON — paid models blocked[/]"
        )
        console.print(
            f"$0 guard: {guard}   step budget: {self.config.step_budget}   "
            f"history: {len(self.history)} msgs   tools: {len(self.registry.names())}"
        )
        console.print(
            f"cache: {stats['exact_entries']} exact · {stats['semantic_entries']} semantic "
            f"· this session: {stats['session_hits']} hits / "
            f"{stats['session_hits'] + stats['session_misses']} lookups"
        )
        study = self.study.stats()
        console.print(
            f"study: mode [bold]{self.mode}[/] · {study['documents']} docs / "
            f"{study['chunks']} chunks · vectors: {'sqlite-vec' if study['vec'] else 'brute force'}"
            f" · lexical: {'FTS5' if study['fts'] else 'off'}"
        )

    def show_cost(self) -> None:
        stats = self.scheduler.ledger.session_stats(self.session_start)
        table = Table(title="Session efficiency report ($0 by design)", border_style="cyan")
        table.add_column("Provider")
        table.add_column("OK")
        table.add_column("Failed")
        table.add_column("Tokens in")
        table.add_column("Tokens out")
        table.add_column("Avg TTFT")
        for provider, d in sorted(stats.items()):
            avg = f"{d['ttft_sum'] / d['ttft_n']:.0f} ms" if d["ttft_n"] else "—"
            table.add_row(
                provider,
                str(d["ok"]),
                str(d["failed"]),
                str(d["prompt_tokens"]),
                str(d["completion_tokens"]),
                avg,
            )
        console.print(table)
        cache_stats = self.cache.stats()
        total = cache_stats["session_hits"] + cache_stats["session_misses"]
        rate = f"{cache_stats['session_hits'] / total * 100:.0f}%" if total else "—"
        console.print(
            f"cache: {cache_stats['session_hits']} hits / {total} lookups ({rate} hit rate) "
            f"· API calls avoided: {cache_stats['session_hits']}"
        )
        console.print(
            "[green]cost: $0.00[/] — free-tier models only "
            f"(paid models {'ALLOWED' if self.config.allow_paid else 'blocked'})"
        )

    def show_models(self, arg: str | None) -> None:
        active = self.active()
        if active is None:
            console.print("[yellow]No configured provider — run /keys.[/]")
            return
        if arg:
            try:
                active._check_model(arg)  # type: ignore[attr-defined]
            except AttributeError:
                pass
            except ProviderError as exc:
                console.print(f"[red]{exc}[/]")
                return
            self.model_overrides[active.name] = arg
            console.print(f"[green]Switched {active.name} → {arg}[/]")
            return
        with console.status(f"Fetching models from {active.name}..."):
            try:
                models = active.list_models()
            except ProviderError as exc:
                console.print(f"[red]{exc}[/]")
                return
        current = self.model_for(active)
        console.print(f"[bold]Free models — {active.name}[/] (current: {current})")
        for m in models:
            marker = "[green]●[/]" if m == current else " "
            console.print(f" {marker} {m}")
        console.print("[dim]Switch with /model <id>[/]")

    # --------------------------------------------------------------------- chat

    def chat(self, text: str) -> None:
        if not self.scheduler.candidates({"tools"}):
            console.print(
                "[yellow]No provider available (no keys, cooling down, or quota exhausted).[/]"
            )
            return
        active = self.scheduler.pick({"tools"})
        if active:
            prefix = "" if self.mode == "general" else f"{self.mode} · "
            console.print(f"[dim]{prefix}{active.name} · {self.model_for(active)}[/]")
        self.study.reset_retrieval()
        verifier = None
        if self.mode in ("solve", "tutor"):
            verifier = lambda answer: verify_citations(  # noqa: E731
                answer, self.study.retrieved_pairs()
            )
        try:
            result = self.agent.run(
                self.history,
                text,
                model_by_provider=self.model_overrides,
                verify=verifier,
                system_prompt=system_prompt_for(self.mode),
            )
            if result.cached:
                console.print("[dim](cached — 0 API calls)[/]")
                console.print(result.text, markup=False, highlight=False)
            elif result.budget_exhausted:
                console.print("[yellow](step budget exhausted)[/]")
            if result.verified is False:
                console.print(
                    f"[yellow](citation check failed after one escalation: "
                    f"{result.verify_reason})[/]"
                )
        except KeyboardInterrupt:
            console.print("\n[yellow]interrupted[/]")
        except ProviderError as exc:
            console.print(f"\n[red]{exc}[/]")
        finally:
            self._close_stream()

    # --------------------------------------------------------------------- loop

    def run(self) -> None:
        self.banner()
        console.print("[dim]Type /help for commands.[/]\n")
        while True:
            try:
                text = console.input("[bold cyan]you ›[/] ").strip()
            except (KeyboardInterrupt, EOFError):
                break
            if not text:
                continue
            if text.startswith("/"):
                command, _, arg = text[1:].partition(" ")
                command, arg = command.lower(), arg.strip()
                if command in ("exit", "quit"):
                    break
                elif command == "help":
                    console.print(HELP)
                elif command == "tools":
                    self.show_tools()
                elif command == "keys":
                    self.show_keys()
                elif command == "status":
                    self.show_status()
                elif command == "cost":
                    self.show_cost()
                elif command == "mode":
                    self.set_mode(arg or None)
                elif command == "docs":
                    self.show_docs()
                elif command == "ingest":
                    self.ingest(arg)
                elif command == "reindex":
                    self.reindex()
                elif command == "quiz":
                    self.run_quiz(arg)
                elif command == "plan":
                    self.run_plan(arg)
                elif command == "profile":
                    self.show_profile()
                elif command == "model":
                    self.show_models(arg or None)
                elif command == "clear":
                    self.memory.clear()
                    self.history.clear()
                    console.print("[green]History cleared.[/]")
                else:
                    console.print(f"[yellow]Unknown command /{command} — try /help[/]")
                continue
            self.chat(text)
        self.memory.close()
        self.ledger.close()
        self.cache.close()
        self.study.close()
        self.profile.close()
        for p in self.providers.values():
            p.close()
        console.print("[dim]bye[/]")


def main() -> None:
    try:
        ChatApp().run()
    except Exception as exc:  # startup failures should be readable, not tracebacks
        console.print(f"[red]Startup error:[/] {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
