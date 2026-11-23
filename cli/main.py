"""Agentic AI CLI — M2: quota-aware agent chat with caching.

Commands: /cost /tools /keys /model /status /clear /help /exit
Study modes (tutor/solve/quiz/plan) arrive in M3–M4.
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

console = Console()

HELP = """\
[bold]/cost[/]            session efficiency report (tokens, latency, cache, $0)
[bold]/tools[/]           list registered tools
[bold]/keys[/]            show provider key status + signup links
[bold]/model[/]           list free models for the active provider
[bold]/model <id>[/]      switch model (free models only)
[bold]/status[/]          quota ledger + cooldowns + cache state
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

        self.registry = build_default_registry(self.config.workspace)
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

    # ------------------------------------------------------------------ helpers

    def active(self) -> Provider | None:
        return self.scheduler.pick()

    def model_for(self, provider: Provider) -> str:
        return self.model_overrides.get(
            provider.name, provider.cfg.default_model  # type: ignore[attr-defined]
        )

    def banner(self) -> None:
        active = self.scheduler.pick({"tools"})
        if active:
            subtitle = (
                f"[green]active:[/] {active.name} · {self.model_for(active)}   "
                f"[dim]$0 guard: {'OFF (paid allowed)' if self.config.allow_paid else 'ON'}[/]"
            )
        else:
            subtitle = "[yellow]no API keys configured — run /keys for onboarding[/]"
        console.print(
            Panel(
                "[bold]Agentic AI[/] [dim]M2 — quota-aware agent + cache[/]\n" + subtitle,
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
        table = Table(title="Quota ledger (M2)", border_style="cyan")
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
            console.print(f"[dim]{active.name} · {self.model_for(active)}[/]")
        try:
            result = self.agent.run(
                self.history, text, model_by_provider=self.model_overrides
            )
            if result.cached:
                console.print("[dim](cached — 0 API calls)[/]")
                console.print(result.text, markup=False, highlight=False)
            elif result.budget_exhausted:
                console.print("[yellow](step budget exhausted)[/]")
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
