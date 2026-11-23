"""Agentic AI CLI — M1: streaming agent chat with tools.

Commands: /tools /keys /model /status /clear /help /exit
Study modes (tutor/solve/quiz/plan) arrive in M3–M4.
"""

from __future__ import annotations

import json
import sys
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
from core.config import load_config
from core.memory import Memory
from core.providers import (
    AuthError,
    Provider,
    ProviderError,
    RateLimitError,
    build_providers,
)
from core.scheduler import Scheduler
from core.tools import build_default_registry

console = Console()

HELP = """\
[bold]/tools[/]           list registered tools
[bold]/keys[/]            show provider key status + signup links
[bold]/model[/]           list free models for the active provider
[bold]/model <id>[/]      switch model (free models only)
[bold]/status[/]          provider health + $0 guard state
[bold]/clear[/]           reset conversation history (persisted)
[bold]/help[/]            this help
[bold]/exit[/]            quit (Ctrl+C also works)"""


class ChatApp:
    def __init__(self):
        self.config = load_config()
        self.providers = build_providers(self.config)
        self.scheduler = Scheduler(self.providers, self.config.scheduler_order)
        self.model_overrides: dict[str, str] = {}
        self.config.workspace.mkdir(parents=True, exist_ok=True)

        self.registry = build_default_registry(self.config.workspace)
        self.memory = Memory(Path("data") / "memory.db")
        self.history = self.memory.recent(self.config.history_window)

        self._stream_open = False
        self.agent = Agent(
            scheduler=self.scheduler,
            tools=self.registry,
            memory=self.memory,
            step_budget=self.config.step_budget,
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
        active = self.active()
        if active:
            subtitle = (
                f"[green]active:[/] {active.name} · {self.model_for(active)}   "
                f"[dim]$0 guard: {'OFF (paid allowed)' if self.config.allow_paid else 'ON'}[/]"
            )
        else:
            subtitle = "[yellow]no API keys configured — run /keys for onboarding[/]"
        console.print(
            Panel(
                "[bold]Agentic AI[/] [dim]M1 — agent + tools[/]\n" + subtitle,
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
        table = Table(
            title="Status (quota ledger arrives in M2)", border_style="cyan"
        )
        table.add_column("Provider")
        table.add_column("Key")
        table.add_column("Model")
        table.add_column("Last rate info")
        for name in self.scheduler.order:
            p = self.providers[name]
            info = getattr(p, "last_rate_info", None)
            rate = "—"
            if info and info.remaining_requests is not None:
                rate = f"{info.remaining_requests} requests left"
            table.add_row(
                name,
                "[green]✓[/]" if p.configured() else "[yellow]missing[/]",
                self.model_for(p),
                rate,
            )
        console.print(table)
        guard = (
            "[red]OFF — paid models allowed[/]"
            if self.config.allow_paid
            else "[green]ON — paid models blocked[/]"
        )
        console.print(
            f"$0 guard: {guard}   step budget: {self.config.step_budget}   "
            f"history: {len(self.history)} msgs (window {self.config.history_window})   "
            f"tools: {len(self.registry.names())}"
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
        if not self.scheduler.candidates():
            console.print("[yellow]No API keys configured — run /keys.[/]")
            return
        active = self.active()
        if active:
            console.print(f"[dim]{active.name} · {self.model_for(active)}[/]")
        try:
            self.agent.run(
                self.history, text, model_by_provider=self.model_overrides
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
