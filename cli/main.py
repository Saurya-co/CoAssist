"""Agentic AI CLI — M3: study RAG, tutor/solve modes, citations.

Commands: /ingest /docs /mode /cost /tools /keys /model /status /clear /help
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
from study import StudyError, StudyService
from study.citations import verify_citations
from study.prompts import system_prompt_for

console = Console()

HELP = """\
[bold]/mode[/]            show study mode (general | solve | tutor)
[bold]/mode <name>[/]     switch mode — solve/tutor ground answers in your PDFs
[bold]/ingest <pdf>[/]    add a textbook PDF to the local study library (--force re-ingest)
[bold]/docs[/]            list ingested documents
[bold]/reindex[/]         re-embed all chunks (after changing embedding model)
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
        self.registry = build_default_registry(
            self.config.workspace, rag_tool=self.study.tool()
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
                "[bold]Agentic AI[/] [dim]M3 — study RAG + tutor/solve[/]\n" + subtitle,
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
                f"mode: [bold]{self.mode}[/]   [dim](general | solve | tutor)[/]"
            )
            return
        mode = arg.lower().strip()
        if mode in ("general", "chat", "off"):
            mode = "general"
        if mode not in ("general", "solve", "tutor"):
            console.print("[yellow]usage: /mode general|solve|tutor[/]")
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
