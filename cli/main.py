"""Agentic AI CLI — thin rich renderer over `app.session.Session`.

All application logic (agent, scheduler, study, quiz, plan, status) lives in
`app/session.py`. This module only turns returned data into terminal output,
so the desktop app can share the exact same behaviour.

Commands: /ingest /docs /mode /quiz /plan /profile /cost /tools /keys /model
/status /clear /help
"""

from __future__ import annotations

import json
import sys
import time

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Legacy Windows consoles default to cp1252 and crash on Unicode (✓, ›, ...).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

from app.session import Session, SessionError, SessionEvents

console = Console()

HELP = """\
[bold]/mode[/]            show study mode (general | solve | tutor | quiz | plan)
[bold]/mode <name>[/]     switch mode — study modes ground answers in your PDFs
[bold]/ingest <file>[/]    add a PDF, text file, audio/video or image to the local study library
                         (audio/video is transcribed, images are OCR'd; --force re-ingest)
[bold]/docs[/]            list ingested documents
[bold]/reindex[/]         re-embed all chunks (after changing embedding model)
[bold]/quiz <topic>[/]    generate + run a quiz from your material (SM-2 spaced repetition)
[bold]/quiz stats[/]      quiz statistics (items, attempts, accuracy, due)
[bold]/quiz export <file>[/]  export quiz items to an Anki .apkg package (genanki)
[bold]/plan <file>[/]     build a study schedule from a syllabus file
[bold]/plan show|adapt[/] show the current plan / re-plan for weak topics
[bold]/profile[/]         topic mastery, weak topics, progress
[bold]/cost[/]            session efficiency report (tokens, latency, cache, $0)
[bold]/tools[/]           list registered tools
[bold]/keys[/]            show provider key status + signup links
[bold]/model[/]           list free models for the active provider
[bold]/model <id>[/]      switch model (free models only)
[bold]/status[/]          quota ledger + cooldowns + cache + study state
[bold]/mcp[/]             MCP servers: status (default) or /mcp refresh
[bold]/clear[/]           reset conversation history (persisted)
[bold]/help[/]            this help
[bold]/exit[/]            quit (Ctrl+C also works)"""


class ChatApp:
    """Terminal front end. Every behaviour it shows comes from `Session`."""

    def __init__(self) -> None:
        self.stream_open = False
        self.session = Session(
            events=SessionEvents(
                text=self._on_text,
                tool=self._on_tool,
                tool_done=self._on_tool_done,
                error=self._on_error,
                status=self._on_status,
            )
        )
        self.config = self.session.config
        self.history = self.session.history
        self.mode = self.session.mode

    # ------------------------------------------------------------ callbacks

    def _on_text(self, delta: str) -> None:
        self.stream_open = True
        console.print(delta, end="", markup=False, highlight=False, soft_wrap=True)

    def _close_stream(self) -> None:
        if self.stream_open:
            console.print()
            self.stream_open = False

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

    def _on_status(self, message: str) -> None:
        console.print(f"[dim]· {message}[/]")

    # -------------------------------------------------------------- helpers

    def _fail(self, message: str) -> None:
        console.print(f"[red]{message}[/]")

    def banner(self) -> None:
        snap = self.session.banner_snapshot()
        if snap["provider"]:
            subtitle = (
                f"[green]active:[/] {snap['provider']} · {snap['model']}   "
                f"[dim]$0 guard: {'OFF (paid allowed)' if snap['allow_paid'] else 'ON'}[/]\n"
                f"[dim]mode: [bold]{snap['mode']}[/] · study library: "
                f"{snap['documents']} docs / {snap['chunks']} chunks[/]"
            )
        else:
            subtitle = "[yellow]no API keys configured — run /keys for onboarding[/]"
        console.print(
            Panel(
                "[bold]Agentic AI[/] [dim]M6a — web + literature + MCP integrations[/]\n"
                + subtitle,
                border_style="cyan",
            )
        )
        if not snap["provider"]:
            self.show_keys()

    def show_tools(self) -> None:
        table = Table(title="Registered tools", border_style="cyan")
        table.add_column("Tool")
        table.add_column("Description")
        for tool in self.session.tools_snapshot():
            table.add_row(tool["name"], tool["description"].split(".")[0] + ".")
        console.print(table)
        console.print(f"[dim]workspace: {self.config.workspace}[/]")

    # ---------------------------------------------------------------- study

    def set_mode(self, arg: str | None) -> None:
        if not arg:
            console.print(
                f"mode: [bold]{self.session.mode}[/]   "
                "[dim](general | solve | tutor | quiz | plan)[/]"
            )
            return
        try:
            mode = self.session.set_mode(arg)
        except SessionError:
            console.print("[yellow]usage: /mode general|solve|tutor|quiz|plan[/]")
            return
        if mode != "general" and self.session.study_stats()["documents"] == 0:
            console.print(
                "[yellow]No documents ingested yet — use /ingest <path-to-pdf> "
                "for grounded, cited answers.[/]"
            )
        console.print(f"[green]mode → {mode}[/]")

    def show_docs(self) -> None:
        docs = self.session.docs()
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
        stats = self.session.study_stats()
        model = stats["embedding_model"] or self.config.study_cfg.embedding_model
        console.print(
            f"[dim]embedding: {model} ({stats['embedding_dim'] or '?'}-dim) · "
            f"vectors: {'sqlite-vec' if stats['vec'] else 'brute force'} · "
            f"lexical: {'FTS5' if stats['fts'] else 'off'} · "
            f"top-k: {self.config.study_cfg.top_k}[/]"
        )

    def ingest(self, arg: str) -> None:
        if not arg:
            console.print("[yellow]usage: /ingest <file> [--force][/]")
            return
        force = "--force" in arg
        path_text = arg.replace("--force", "").strip().strip('"').strip("'")
        try:
            with console.status(f"Ingesting...") as status:

                def progress(done: int, total: int) -> None:
                    status.update(f"Embedding {done}/{total} chunks…")

                summary = self.session.ingest(path_text, force=force, progress=progress)
        except SessionError as exc:
            self._fail(str(exc))
            return
        if summary["skipped"]:
            console.print(
                f"[yellow]Already ingested:[/] '{summary['title']}' "
                f"({summary['chunks']} chunks). Use /ingest <file> --force to re-ingest."
            )
        else:
            console.print(
                f"[green]Added[/] '{summary['title']}': {summary['pages']} pages, "
                f"{summary['chunks']} chunks."
            )
            if self.session.mode == "general":
                console.print(
                    "[dim]Tip: /mode solve or /mode tutor for cited study answers.[/]"
                )

    def reindex(self) -> None:
        total = self.session.study_stats()["chunks"]
        if total == 0:
            console.print("[yellow]Nothing to reindex — no documents ingested.[/]")
            return
        try:
            with console.status(f"Re-embedding {total} chunks...") as status:

                def progress(done: int, posted: int) -> None:
                    status.update(f"Re-embedding {done}/{posted} chunks…")

                count = self.session.reindex(progress=progress)
        except SessionError as exc:
            self._fail(str(exc))
            return
        console.print(f"[green]Reindexed {count} chunks.[/]")

    # ------------------------------------------------------------- quiz/plan

    def show_profile(self) -> None:
        topics = self.session.profile_topics()
        stats = self.session.quiz_stats()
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
            last = (
                time.strftime("%Y-%m-%d", time.localtime(topic["last_seen"]))
                if topic["last_seen"]
                else "—"
            )
            table.add_row(
                topic["topic"], bar, str(topic["attempts"]), str(topic["correct"]), last
            )
        if topics:
            console.print(table)
        weak = self.session.weak_topics(limit=5)
        console.print(
            "weak topics: "
            + (", ".join(f"{w['topic']} ({w['mastery']:.0%})" for w in weak) if weak else "none yet")
        )
        console.print(
            f"quiz: {stats['items']} items · {stats['attempts']} attempts · "
            f"accuracy {stats['accuracy'] if stats['accuracy'] is not None else '—'} · "
            f"{stats['due_now']} due now"
        )

    def run_quiz(self, arg: str) -> None:
        arg = arg.strip()
        if arg.lower().startswith("export "):
            path = arg.split(" ", 1)[1].strip().strip('"').strip("'")
            if not path:
                console.print("[yellow]usage: /quiz export <file.apkg>[/]")
                return
            try:
                result = self.session.quiz_export(path)
            except SessionError as exc:
                self._fail(str(exc))
                return
            if "error" in result:
                self._fail(result["error"])
                return
            console.print(
                f"[green]Exported[/] {result['notes']} note(s) to {result['file']} "
                f"(deck '{result['deck']}')."
            )
            return

        if arg.lower() == "stats":
            stats = self.session.quiz_stats()
            console.print(
                f"quiz: {stats['items']} items · {stats['attempts']} attempts · "
                f"correct {stats['correct']} · accuracy "
                f"{stats['accuracy'] if stats['accuracy'] is not None else '—'} · "
                f"{stats['due_now']} due now"
            )
            self.show_profile()
            return

        topic = "" if arg.lower() == "due" else arg
        items = self.session.quiz_pending(topic=topic, limit=5)
        if not items:
            if not topic:
                console.print(
                    "[yellow]No quiz items due. Use /quiz <topic> to generate items "
                    "from your material.[/]"
                )
                return
            console.print(f"[dim]Generating a quiz on '{topic}' from your material...[/]")
            try:
                items = self.session.quiz_generate(topic, count=5)
            except SessionError as exc:
                self._fail(str(exc))
                return
            if not items:
                self._fail("could not build grounded quiz items for that topic")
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
            outcome = self.session.quiz_answer(item, response)
            correct_count += int(outcome.correct)
            mark = "[green]correct[/]" if outcome.correct else "[red]incorrect[/]"
            console.print(f"{mark} ({outcome.reason})")
            if outcome.explanation:
                console.print(f"[dim]why: {outcome.explanation}[/]")
            if outcome.citation:
                console.print(f"[dim]{outcome.citation}[/]")
            console.print(
                f"[dim]next review in {outcome.interval_days:g} day(s) · "
                f"topic mastery {outcome.mastery:.0%}[/]"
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
            entries = self.session.plan_entries()
            if not entries:
                console.print(
                    "[yellow]No plan yet — use /plan <syllabus-file> (txt, md or pdf).[/]"
                )
                return
            self.show_plan(entries)
            return
        if arg.lower() == "adapt":
            try:
                entries = self.session.plan_adapt()
            except SessionError as exc:
                console.print(f"[yellow]{exc}[/]")
                return
            weak = [t["topic"] for t in self.session.weak_topics(limit=5)]
            console.print(
                f"[green]Plan re-adapted[/] for {len(weak)} weak topic(s): "
                + (", ".join(weak) if weak else "none")
            )
            self.show_plan(entries)
            return

        try:
            entries = self.session.plan_build(arg)
        except SessionError as exc:
            self._fail(str(exc))
            return
        weak = [t["topic"] for t in self.session.weak_topics(limit=5)]
        console.print(
            f"[green]Plan built[/] — {len(entries)} scheduled session(s)."
            + (f" Weak topics boosted: {', '.join(weak)}." if weak else "")
        )
        self.show_plan(entries)

    # ------------------------------------------------------------------ ops

    def show_keys(self) -> None:
        table = Table(title="Provider keys", border_style="cyan")
        table.add_column("Provider")
        table.add_column("Env variable")
        table.add_column("Status")
        table.add_column("Free signup")
        for row in self.session.keys_snapshot():
            table.add_row(
                row["provider"],
                row["env_key"],
                "[green]configured ✓[/]" if row["configured"] else "[yellow]missing[/]",
                row["signup_url"],
            )
        console.print(table)
        console.print(
            "[dim]Add keys to [bold].env[/] (copy from .env.example). "
            "One key is enough — OpenRouter recommended first. "
            "Restart after editing .env.[/]"
        )

    def show_status(self) -> None:
        snap = self.session.status_snapshot()
        table = Table(title="Quota ledger", border_style="cyan")
        table.add_column("Provider")
        table.add_column("Key")
        table.add_column("RPM")
        table.add_column("Today")
        table.add_column("Hdr left")
        table.add_column("Health")
        table.add_column("Avg TTFT")
        table.add_column("Cooldown")
        for row in snap["rows"]:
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
        guard = (
            "[red]OFF — paid models allowed[/]"
            if snap["allow_paid"]
            else "[green]ON — paid models blocked[/]"
        )
        console.print(
            f"$0 guard: {guard}   step budget: {snap['step_budget']}   "
            f"history: {snap['history_len']} msgs   tools: {snap['tools_count']}"
        )
        console.print(
            f"cache: {snap['cache']['exact_entries']} exact · "
            f"{snap['cache']['semantic_entries']} semantic "
            f"· this session: {snap['cache']['session_hits']} hits / "
            f"{snap['session_lookups']} lookups"
        )
        study = snap["study"]
        console.print(
            f"study: mode [bold]{snap['mode']}[/] · {study['documents']} docs / "
            f"{study['chunks']} chunks · vectors: "
            f"{'sqlite-vec' if study['vec'] else 'brute force'}"
            f" · lexical: {'FTS5' if study['fts'] else 'off'}"
        )
        web = snap.get("web") or {}
        if web.get("backends"):
            parts = [
                f"{b['name']}:{'ok' if b['healthy'] else 'down'} "
                f"({b['calls']}c/{b['errors']}e)"
                for b in web["backends"]
            ]
            console.print(
                f"web: {' · '.join(parts)} · cache {web['cache_entries']} entries"
            )
        mcp_rows = snap.get("mcp") or []
        if mcp_rows:
            console.print(
                "mcp: "
                + ", ".join(
                    f"{r['server']}({'up' if r['connected'] else 'down'}:"
                    f"{len(r['tools'])} tools)"
                    for r in mcp_rows
                )
            )

    def show_mcp(self, arg: str) -> None:
        if arg == "refresh":
            added = self.session.mcp_refresh()
            console.print(
                f"[green]MCP refresh done — {len(added)} tool(s) registered[/]"
            )
            for name in added:
                console.print(f"  {name}")
            return
        rows = self.session.mcp_status()
        if not rows:
            console.print(
                "[dim]No MCP servers configured — add mcp.servers to config.yaml[/]"
            )
            return
        table = Table(title="MCP servers", border_style="cyan")
        table.add_column("Server")
        table.add_column("Transport")
        table.add_column("State")
        table.add_column("Tools")
        table.add_column("Error")
        for r in rows:
            state = "[green]up[/]" if r["connected"] else "[yellow]down[/]"
            table.add_row(
                r["server"],
                r["transport"],
                state,
                ", ".join(r["tools"]) if r["tools"] else "—",
                r["error"] or "—",
            )
        console.print(table)
        console.print(
            "[dim]Usage: /mcp (status) · /mcp refresh (re-discover tools)[/]"
        )

    def show_cost(self) -> None:
        snap = self.session.cost_snapshot()
        table = Table(title="Session efficiency report ($0 by design)", border_style="cyan")
        table.add_column("Provider")
        table.add_column("OK")
        table.add_column("Failed")
        table.add_column("Tokens in")
        table.add_column("Tokens out")
        table.add_column("Avg TTFT")
        for provider, d in sorted(snap["providers"].items()):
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
        rate = (
            f"{snap['cache_hit_rate']:.0f}%" if snap["cache_hit_rate"] is not None else "—"
        )
        console.print(
            f"cache: {snap['cache']['session_hits']} hits / {snap['cache_lookups']} "
            f"lookups ({rate} hit rate) "
            f"· API calls avoided: {snap['api_calls_avoided']}"
        )
        console.print(
            "[green]cost: $0.00[/] — free-tier models only "
            f"(paid models {'ALLOWED' if snap['allow_paid'] else 'blocked'})"
        )

    def show_models(self, arg: str | None) -> None:
        active = self.session.active()
        if active is None:
            console.print("[yellow]No configured provider — run /keys.[/]")
            return
        if arg:
            try:
                self.session.set_model(active.name, arg)
            except SessionError as exc:
                self._fail(str(exc))
                return
            console.print(f"[green]Switched {active.name} → {arg}[/]")
            return
        with console.status(f"Fetching models from {active.name}..."):
            try:
                models = self.session.models_for(active.name)
            except SessionError as exc:
                self._fail(str(exc))
                return
        current = self.session.model_for(active)
        console.print(f"[bold]Free models — {active.name}[/] (current: {current})")
        for m in models:
            marker = "[green]●[/]" if m == current else " "
            console.print(f" {marker} {m}")
        console.print("[dim]Switch with /model <id>[/]")

    # ------------------------------------------------------------------ chat

    def chat(self, text: str) -> None:
        active = self.session.active()
        if active is not None:
            prefix = "" if self.session.mode == "general" else f"{self.session.mode} · "
            console.print(f"[dim]{prefix}{active.name} · {self.session.model_for(active)}[/]")
        try:
            result = self.session.chat(text)
        except SessionError as exc:
            console.print(f"\n[red]{exc}[/]")
            return
        except KeyboardInterrupt:
            console.print("\n[yellow]interrupted[/]")
            return
        finally:
            self._close_stream()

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

    # ------------------------------------------------------------------ loop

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
                elif command == "mcp":
                    self.show_mcp(arg)
                elif command == "clear":
                    self.session.clear_history()
                    console.print("[green]History cleared.[/]")
                else:
                    console.print(f"[yellow]Unknown command /{command} — try /help[/]")
                continue
            self.chat(text)
        self.session.close()
        console.print("[dim]bye[/]")


def main() -> None:
    try:
        ChatApp().run()
    except Exception as exc:  # startup failures should be readable, not tracebacks
        console.print(f"[red]Startup error:[/] {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
