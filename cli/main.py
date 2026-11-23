"""Agentic AI CLI — M0: streaming chat over the free provider pool.

Commands: /keys /model /status /clear /help /exit
Study modes (tutor/solve/quiz/plan) arrive in M3–M4.
"""

from __future__ import annotations

import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Legacy Windows consoles default to cp1252 and crash on Unicode (✓, ›, ...).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

from core.config import load_config
from core.providers import (
    AuthError,
    Message,
    Provider,
    ProviderError,
    RateLimitError,
    build_providers,
)
from core.scheduler import Scheduler

console = Console()

HELP = """\
[bold]/keys[/]            show provider key status + signup links
[bold]/model[/]           list free models for the active provider
[bold]/model <id>[/]      switch model (free models only)
[bold]/status[/]          provider health + $0 guard state
[bold]/clear[/]           reset conversation history
[bold]/help[/]            this help
[bold]/exit[/]            quit (Ctrl+C also works)"""


class ChatApp:
    def __init__(self):
        self.config = load_config()
        self.providers = build_providers(self.config)
        self.scheduler = Scheduler(self.providers, self.config.scheduler_order)
        self.history: list[Message] = []
        self.model_overrides: dict[str, str] = {}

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
                "[bold]Agentic AI[/] [dim]M0 — free-first general assistant[/]\n" + subtitle,
                border_style="cyan",
            )
        )
        if not active:
            self.show_keys()

    # ----------------------------------------------------------------- commands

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
        table = Table(title="Status (M0 — full quota ledger arrives in M2)", border_style="cyan")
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
        console.print(f"$0 guard: {guard}   step budget: {self.config.step_budget}")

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
        candidates = self.scheduler.candidates()
        if not candidates:
            console.print("[yellow]No API keys configured — run /keys.[/]")
            return
        self.history.append(Message("user", text))
        reply_parts: list[str] = []
        last_error: Exception | None = None
        for provider in candidates:
            reply_parts = []
            console.print(f"[dim]{provider.name} · {self.model_for(provider)}[/]")
            try:
                for delta in provider.stream_chat(
                    self.history, self.model_overrides.get(provider.name)
                ):
                    reply_parts.append(delta)
                    console.print(delta, end="", markup=False, highlight=False, soft_wrap=True)
                console.print()
                self.history.append(Message("assistant", "".join(reply_parts)))
                return
            except KeyboardInterrupt:
                console.print("\n[yellow]interrupted[/]")
                if reply_parts:
                    self.history.append(Message("assistant", "".join(reply_parts)))
                return
            except (RateLimitError, AuthError, ProviderError) as exc:
                console.print()
                last_error = exc
                console.print(f"[yellow]{exc}[/]")
                if len(candidates) > 1:
                    console.print("[dim]failing over to next provider...[/]")
        self.history.pop()  # drop the unanswered user turn
        console.print(f"[red]All providers failed. Last error: {last_error}[/]")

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
                elif command == "keys":
                    self.show_keys()
                elif command == "status":
                    self.show_status()
                elif command == "model":
                    self.show_models(arg or None)
                elif command == "clear":
                    self.history.clear()
                    console.print("[green]History cleared.[/]")
                else:
                    console.print(f"[yellow]Unknown command /{command} — try /help[/]")
                continue
            self.chat(text)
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
