"""Chat workspace — streaming conversation, tool activity and plot artifacts."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from nicegui import ui

from app.session import SessionError
from web.actions import REGISTRY
from web.bridge import Event, SessionHost, call_with_events
from web.formatting import render_reply

PNG_RE = re.compile(r"[^\s\"'<>|]+\.png", re.IGNORECASE)
# Documents written by ``doc_tool`` (HTML source plus Word/PDF exports).
DOC_RE = re.compile(r"[^\s\"'<>|]+\.(?:html?|docx|pdf)\b", re.IGNORECASE)
DOC_LABELS = {
    "html": "Open HTML",
    "htm": "Open HTML",
    "docx": "Word (.docx)",
    "pdf": "PDF",
}

MODE_META = {
    "general": {
        "label": "General",
        "icon": "auto_awesome",
        "copy": "Ask anything. The assistant can reason, run verified tools, inspect local files and generate plots.",
        "placeholder": "Ask anything, or describe what you want to build…",
    },
    "solve": {
        "label": "Solve",
        "icon": "functions",
        "copy": "Grounded worked solutions with citations from your own library. Numbers come from verified tools.",
        "placeholder": "Describe the problem you want solved…",
    },
    "tutor": {
        "label": "Tutor",
        "icon": "school",
        "copy": "A Socratic study partner that guides you with questions and escalating hints instead of just giving answers.",
        "placeholder": "What topic should we work through together?",
    },
    "quiz": {
        "label": "Quiz",
        "icon": "quiz",
        "copy": "Generate grounded practice questions from your library, answer them and schedule the next review.",
        "placeholder": "Ask for a quiz, or open the Quiz workspace…",
    },
    "plan": {
        "label": "Plan",
        "icon": "event_note",
        "copy": "Turn a syllabus into a realistic spaced study plan, then adapt it around the topics that need work.",
        "placeholder": "Describe your exam, deadline or syllabus…",
    },
}

SUGGESTIONS = {
    "general": [
        ("Solve a circuit", "Find the Thevenin equivalent of a circuit", "bolt"),
        ("Explain a concept", "Explain phasors from first principles", "lightbulb"),
        ("Inspect my files", "List the files in the workspace and summarise them", "folder_open"),
        ("Create a visual", "Plot a Bode diagram for an RC low-pass filter", "show_chart"),
    ],
    "solve": [
        ("Thevenin circuit", "Find the Thevenin equivalent of my circuit", "bolt"),
        ("Resonance analysis", "Calculate the resonant frequency and Q for a series RLC circuit", "tune"),
        ("Power factor", "Correct the power factor of an inductive load", "electric_bolt"),
        ("Transient response", "Solve the step response of an RC circuit", "timeline"),
    ],
    "tutor": [
        ("Phasor intuition", "Tutor me on phasors using a simple example", "lightbulb"),
        ("Hint, don't tell", "Guide me through nodal analysis without giving the answer", "psychology"),
        ("Check my reasoning", "Let me explain a circuit and tell me where my reasoning breaks", "fact_check"),
        ("Practice verbally", "Quiz me verbally on three-phase power", "record_voice_over"),
    ],
    "quiz": [
        ("Five MCQs", "Generate five multiple-choice questions on network analysis", "quiz"),
        ("Review due items", "Start a review session for my due quiz items", "schedule"),
        ("Weak topics", "Quiz me on my weakest topics", "trending_up"),
        ("Quick check", "Give me one difficult question from my library", "bolt"),
    ],
    "plan": [
        ("Six-week plan", "Build a six-week study plan for circuit analysis", "calendar_month"),
        ("Adapt my plan", "Adapt my study plan around my weakest topics", "tune"),
        ("Exam countdown", "Plan the next two weeks before my exam", "timer"),
        ("Daily workload", "Balance my daily workload across the next month", "balance"),
    ],
}


class ChatPanel:
    """One conversation view. The backend session is shared by all clients."""

    def __init__(
        self,
        host: SessionHost,
        plots_dir: Path,
        *,
        on_mode_change=None,
    ) -> None:
        self.host = host
        self.plots_dir = plots_dir
        self.on_mode_change = on_mode_change
        self.mode = "general"
        self.documents = 0
        self.chunks = 0
        self.buffer = ""
        self.busy = False
        self._last_render = 0.0
        self._tools: dict[str, list] = {}
        self._doc_links: set[str] = set()
        self.scroll = None
        self.messages = None
        self.empty = None
        self.suggestions_box = None
        self.empty_copy = None
        self.mode_toggle = None
        self.mode_label = None
        self.mode_menu = None
        self.library_label = None
        self.assistant_md = None
        self.assistant_bubble = None
        self._copy_text = {"value": ""}
        self.thinking = None
        self.tools_col = None
        self.notes_col = None
        self.hint = None
        self.input = None
        self.send_btn = None
        self.spinner = None
        self._build()

    # -------------------------------------------------------------------- ui

    def _build(self) -> None:
        with ui.element("section").classes("chat-page"):
            with ui.element("section").classes("chat-surface"):
                self._build_toolbar()
                self.scroll = ui.scroll_area().classes("chat-scroll")
                with self.scroll:
                    self.messages = ui.element("div").classes("chat-list")
                self._build_composer()
                self._build_empty_state()

        self.input.on(
            "keydown.enter",
            self._on_enter,
            js_handler=(
                "(e) => { if (e.ctrlKey || e.metaKey || (!e.shiftKey && !e.isComposing)) "
                "{ e.preventDefault(); emit() } }"
            ),
        )

    def _build_toolbar(self) -> None:
        with ui.element("div").classes("chat-toolbar"):
            with ui.element("div").classes("chat-toolbar__left"):
                self.mode_toggle = ui.button(
                    on_click=lambda _e: self.mode_menu.open(),
                    color=None,
                )
                self.mode_toggle.classes("btn-ghost mode-toggle").props(
                    "flat round no-caps aria-haspopup=menu data-mode-toggle=1"
                )
                self.mode_toggle.tooltip("Switch mode")
                with self.mode_toggle:
                    self.mode_label = ui.label(
                        MODE_META[self.mode]["label"]
                    ).classes("chat-title")
                    ui.icon("keyboard_arrow_down").classes("q-ml-xs")
            with ui.element("div").classes("chat-toolbar__right"):
                # Clear is declared once in web.actions; rendered here from it.
                clear_action = REGISTRY.get("util.clear_chat")
                clear_btn = ui.button(
                    icon=clear_action.icon if clear_action else "delete_outline",
                    on_click=self.clear,
                    color=None,
                )
                clear_btn.classes("btn-ghost topbar-icon").props("flat round no-caps")
                clear_btn.tooltip(clear_action.label if clear_action else "Clear")
                if clear_action:
                    clear_btn.props(f'aria-label="{clear_action.label}"')
        self._build_mode_menu()

    def _build_composer(self) -> None:
        with ui.element("div").classes("composer-wrap"):
            with ui.element("div").classes("composer-shell"):
                self.input = (
                    ui.textarea(placeholder=MODE_META[self.mode]["placeholder"])
                    .props("borderless dense autogrow input-class=composer-native")
                    .classes("w-full composer-input")
                )
                with ui.element("div").classes("composer-footer"):
                    with ui.element("div").classes("composer-left"):
                        with ui.element("span").classes("composer-mode"):
                            self.composer_mode_icon = ui.icon(MODE_META[self.mode]["icon"])
                            self.composer_mode_label = ui.label(MODE_META[self.mode]["label"])
                        self.spinner = (
                            ui.spinner("dots", size="18px")
                            .classes("text-cyan-400")
                            .set_visibility(False)
                        )
                    with ui.element("div").classes("composer-right"):
                        ui.label("Enter to send · Shift+Enter for a line").classes(
                            "composer-hint"
                        )
                        self.send_btn = (
                            ui.button(icon="arrow_upward", on_click=self.send, color=None)
                            .classes("send-button")
                            .props("unelevated round no-caps")
                            .tooltip("Send message")
                        )
                        self.send_btn.props('aria-label="Send message"')
            self.hint = ui.label("").classes("composer-status")
            self._set_composer_mode()

    def _build_empty_state(self) -> None:
        if self.messages is None:
            return
        with self.messages:
            self.empty = ui.element("div").classes("chat-empty")
            with self.empty:
                with ui.element("span").classes("chip chip--green"):
                    ui.icon("shield")
                    ui.label("Private workspace")
                with ui.element("div").classes("chat-empty-mark"):
                    ui.icon("auto_awesome")
                ui.html(
                    '<h2 class="chat-empty-title">What are we '
                    "<span>solving</span> today?</h2>",
                    sanitize=False,
                )
                self.empty_copy = ui.label(MODE_META[self.mode]["copy"]).classes(
                    "chat-empty-copy"
                )
                self.suggestions_box = ui.element("div").classes("suggestion-grid")
                self._render_suggestions()

    def _use_suggestion(self, prompt: str) -> None:
        if self.input is None:
            return
        self.input.value = prompt
        self.focus()

    def _render_suggestions(self) -> None:
        if self.suggestions_box is None:
            return
        self.suggestions_box.clear()
        with self.suggestions_box:
            for title, prompt, icon in SUGGESTIONS[self.mode]:
                button = ui.element("button")
                button.classes("suggestion-card").props("type=button")
                button.on("click", lambda _e, p=prompt: self._use_suggestion(p))
                with button:
                    with ui.element("span").classes("suggestion-icon"):
                        ui.icon(icon)
                    with ui.element("span").classes("suggestion-copy"):
                        ui.label(title).classes("suggestion-title")
                        ui.label(prompt).classes("suggestion-meta")

    def _build_mode_menu(self) -> None:
        """Dropdown menu beside the mode toggle: actions + modes + library state."""
        self.mode_menu = ui.menu().classes("mode-menu")
        # Anchor the dropdown to its trigger instead of the chat surface.
        self.mode_menu.props("target='[data-mode-toggle]'")
        with self.mode_menu:
            item = ui.menu_item(
                "New conversation", on_click=self._clear_via_menu
            ).classes("mode-menu-item")
            with item:
                ui.icon("add").classes("q-ml-auto")
            ui.separator().classes("q-my-xs")
            with ui.menu_item().classes("mode-menu-item mode-menu-item--info"):
                with ui.element("div").classes("row items-center no-wrap"):
                    ui.icon("lock").classes("text-caption q-ml-xs")
                    ui.label("Local only").classes("text-caption")
            ui.separator().classes("q-my-xs")
            self.mode_menu_items: dict[str, ui.element] = {}
            for mode, meta in MODE_META.items():
                async def handler(_event, selected=mode) -> None:
                    self.mode_menu.close()
                    await self.change_mode(selected)

                item = ui.menu_item(
                    meta["label"], on_click=handler
                ).classes("mode-menu-item")
                with item:
                    ui.icon(meta["icon"]).classes("q-ml-auto")
                if mode == self.mode:
                    item.classes(add="active")
                self.mode_menu_items[mode] = item
            ui.separator().classes("q-my-xs")
            with ui.menu_item().classes("mode-menu-item mode-menu-item--info"):
                with ui.element("div").classes("row items-center no-wrap"):
                    ui.icon("folder").classes("text-caption q-ml-xs")
                    self.library_label = ui.label("Library empty").classes(
                        "text-caption"
                    )
        self._sync_mode_menu()

    def _sync_mode_menu(self) -> None:
        for mode, item in self.mode_menu_items.items():
            if mode == self.mode:
                item.classes(add="active")
            else:
                item.classes(remove="active")
        if self.mode_label is not None:
            self.mode_label.set_text(MODE_META[self.mode]["label"])

    async def _clear_via_menu(self) -> None:
        self.mode_menu.close()
        await self.clear()

    async def change_mode(self, mode: str) -> None:
        if self.busy:
            ui.notify("Wait for the current response to finish", type="info")
            return
        try:
            mode = await self.host.call("set_mode", mode)
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Could not change mode: {exc}", type="negative")
            return
        self.set_mode(mode)
        if self.on_mode_change is not None:
            self.on_mode_change(mode)
        ui.notify(f"{MODE_META[mode]['label']} mode", type="info")

    def _set_composer_mode(self) -> None:
        meta = MODE_META[self.mode]
        if self.input is not None:
            self.input.props(f'placeholder="{meta["placeholder"]}"')
        if getattr(self, "composer_mode_label", None) is not None:
            self.composer_mode_label.set_text(meta["label"])
        if getattr(self, "composer_mode_icon", None) is not None:
            self.composer_mode_icon.set_name(meta["icon"])
        if self.empty_copy is not None:
            self.empty_copy.set_text(meta["copy"])

    def _set_context_chip(self) -> None:
        if self.library_label is None:
            return
        if self.documents:
            suffix = f" · {self.chunks:,} chunks" if self.chunks else ""
            self.library_label.set_text(f"{self.documents} sources{suffix}")
        else:
            self.library_label.set_text("Library empty")

    # --------------------------------------------------------------- startup

    async def restore(self) -> None:
        """Render the persisted conversation without a synthetic greeting."""
        try:
            messages = await self.host.call("history_messages")
        except Exception as exc:  # backend failed to start
            self._error_bubble(f"Backend unavailable: {exc}")
            return
        if not messages:
            return
        if self.empty is not None:
            self.empty.set_visibility(False)
        for message in messages[-40:]:
            if message["role"] == "user":
                self._add_user(message["content"], scroll=False)
            else:
                self._add_assistant_message(message["content"])
        self._scroll_down()

    # ---------------------------------------------------------------- action

    async def _on_enter(self) -> None:
        await self.send()

    def focus(self) -> None:
        """Put the cursor in the message box."""
        try:
            self.input.run_method("focus")
        except Exception:  # pragma: no cover - element may be gone
            pass

    def set_mode(self, mode: str) -> None:
        """Reflect a mode change made elsewhere in the shell."""
        if mode not in MODE_META:
            return
        self.mode = mode
        self._set_composer_mode()
        self._sync_mode_menu()
        self._render_suggestions()

    def set_library_context(self, documents: int, chunks: int) -> None:
        self.documents = int(documents or 0)
        self.chunks = int(chunks or 0)
        self._set_context_chip()

    async def send(self) -> None:
        if self.busy:
            return
        text = (self.input.value or "").strip()
        if not text:
            return
        self.input.value = ""
        if self.empty is not None:
            self.empty.set_visibility(False)
        self._add_user(text)
        self._begin_assistant()
        self.busy = True
        self.send_btn.disable()
        self.spinner.set_visibility(True)
        self.hint.set_text("Thinking · connecting to the best available free model")
        queue = self.host.bus.subscribe()
        try:
            task = call_with_events(self.host, queue, self._handle, "chat", text)
            result = await task
            self._finish(result)
        except SessionError as exc:
            self._fail(str(exc))
        except Exception as exc:  # noqa: BLE001 - surface anything unexpected
            self._fail(f"{type(exc).__name__}: {exc}")
        finally:
            self.host.bus.unsubscribe(queue)
            self.busy = False
            self.send_btn.enable()
            self.spinner.set_visibility(False)
            self.hint.set_text("")
            self._scroll_down()

    async def clear(self) -> None:
        if self.busy:
            ui.notify("Wait for the current response to finish", type="info")
            return
        try:
            await self.host.call("clear_history")
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Could not clear: {exc}", type="negative")
            return
        self.messages.clear()
        self._tools.clear()
        self.empty = None
        self.suggestions_box = None
        self.empty_copy = None
        self._build_empty_state()
        self._set_composer_mode()
        self._set_context_chip()
        ui.notify("Conversation cleared", type="info")

    # -------------------------------------------------------------- rendering

    def _add_user(self, text: str, *, scroll: bool = True) -> None:
        with self.messages:
            with ui.element("div").classes("message message--user"):
                with ui.element("div").classes("message-body"):
                    ui.label("You").classes("message-name")
                    with ui.element("div").classes("message-bubble"):
                        self._reply(text)
        if scroll:
            self._scroll_down()

    def _reply(self, text: str) -> ui.html:
        """Render a message body: markdown, lists, code and typeset equations."""
        return ui.html(render_reply(text), sanitize=True).classes("message-markdown")

    def _add_assistant_message(self, text: str) -> None:
        with self.messages:
            with ui.element("div").classes("message message--assistant"):
                with ui.element("div").classes("message-avatar"):
                    ui.icon("auto_awesome")
                with ui.element("div").classes("message-body"):
                    with ui.element("div").classes("message-meta"):
                        ui.label("Agentic AI").classes("message-name")
                        self._copy_button(text)
                    with ui.element("div").classes("message-bubble"):
                        self._reply(text)

    def _copy_button(self, text: str | None = None) -> None:
        button = ui.button(icon="content_copy", on_click=lambda: None, color=None)
        button.classes("message-copy").props("flat round dense no-caps")
        button.tooltip("Copy reply")
        button.props('aria-label="Copy reply"')

        async def copy(payload: str) -> None:
            try:
                await ui.clipboard.write(payload)
            except Exception as exc:  # noqa: BLE001 - clipboard can be blocked
                ui.notify(f"Could not copy: {exc}", type="negative")
                return
            button.props("icon=check")
            button.tooltip("Copied")
            ui.notify("Reply copied to clipboard", type="positive")
            ui.timer(1.6, lambda: button.props("icon=content_copy"), once=True)

        if text is None:
            button.on(
                "click", lambda _event: copy(self._copy_text["value"])
            )
        else:
            button.on(
                "click", lambda _event, payload=text: copy(payload)
            )

    def _begin_assistant(self) -> None:
        self.buffer = ""
        self._last_render = 0.0
        self._tools = {}
        self._doc_links = set()
        with self.messages:
            with ui.element("div").classes("message message--assistant"):
                with ui.element("div").classes("message-avatar"):
                    ui.icon("auto_awesome")
                with ui.element("div").classes("message-body"):
                    with ui.element("div").classes("message-meta"):
                        ui.label("Agentic AI").classes("message-name")
                        self._copy_button()
                    self.thinking = ui.element("div").classes("thinking-line")
                    with self.thinking:
                        ui.label("Working")
                        with ui.element("span").classes("thinking-dots"):
                            ui.element("i")
                            ui.element("i")
                            ui.element("i")
                    self.assistant_bubble = ui.element("div").classes(
                        "message-bubble"
                    ).set_visibility(False)
                    with self.assistant_bubble:
                        self.assistant_md = self._reply("")
                    self.tools_col = ui.element("div").classes("message-tools")
                    self.notes_col = ui.element("div").classes("message-tools")
        self._scroll_down()

    def _render(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_render < 0.08:
            return
        self._last_render = now
        if self.assistant_md is not None:
            self.assistant_md.set_content(render_reply(self.buffer))
        if self.buffer.strip():
            if self.assistant_bubble is not None:
                self.assistant_bubble.set_visibility(True)
            if self.thinking is not None:
                self.thinking.set_visibility(False)
        self._scroll_down()

    def _add_tool(self, name: str, args: dict) -> None:
        if self.tools_col is None:
            return
        shown = json.dumps(args, ensure_ascii=False) if args else ""
        if len(shown) > 240:
            shown = shown[:240] + "…"
        with self.tools_col:
            expansion = (
                ui.expansion(name.replace("_", " "), icon="bolt")
                .classes("w-full text-xs")
                .props("dense")
            )
            with expansion:
                ui.code(shown or "{}").classes("w-full text-xs")
        self._tools.setdefault(name, []).append(expansion)

    def _finish_tool(self, name: str, result: str) -> None:
        pending = self._tools.get(name) or []
        expansion = pending.pop(0) if pending else None
        if expansion is None:
            self._add_tool(name, {})
            pending = self._tools.get(name) or []
            expansion = pending.pop(0) if pending else None
        body = result.strip()
        if len(body) > 4000:
            body = body[:4000] + "\n…"
        if expansion is not None:
            with expansion:
                ui.code(body).classes("w-full text-xs whitespace-pre-wrap")
        if name == "doc_tool":
            self._add_doc_links(result)
        # Show the generated graph directly, not just its path.
        shown: set[str] = set()
        for raw in PNG_RE.findall(result):
            path = Path(raw)
            if not path.is_absolute():
                path = Path.cwd() / path
            try:
                path = path.resolve()
            except OSError:
                continue
            if (
                path.suffix.lower() == ".png"
                and path.name not in shown
                and path.exists()
                and path.parent == self.plots_dir.resolve()
            ):
                shown.add(path.name)
                with self.tools_col:
                    viewer = ui.dialog().props("position=center")
                    with viewer:
                        with ui.card().classes("graph-dialog"):
                            ui.label(f"Graph — {path.name}").classes(
                                "graph-dialog__title"
                            )
                            ui.image(f"/plots/{path.name}").classes("graph-img")
                    image = ui.image(f"/plots/{path.name}").classes("graph-img")
                    image.on("click", viewer.open)

    def _add_doc_links(self, result: str) -> None:
        """Offer download links for documents written by ``doc_tool``."""
        if self.tools_col is None:
            return
        workspace = self.plots_dir.parent.resolve()
        shown: set[str] = set()
        links: list[tuple[str, str, bool]] = []
        for raw in DOC_RE.findall(result):
            path = Path(raw)
            if not path.is_absolute():
                path = workspace / path
            try:
                path = path.resolve()
            except OSError:
                continue
            if not path.is_relative_to(workspace) or not path.is_file():
                continue
            if path.name in shown:
                continue
            shown.add(path.name)
            relative = path.relative_to(workspace).as_posix()
            suffix = path.suffix.lower().lstrip(".")
            href = f"/workspace/docs/{relative}"
            if href in self._doc_links:
                continue
            label = DOC_LABELS.get(suffix, suffix.upper())
            links.append((label, href, suffix not in {"html", "htm"}))
        if not links:
            return
        with self.tools_col:
            with ui.element("div").classes("doc-links"):
                ui.icon("description").classes("doc-links__icon")
                for label, href, downloadable in links:
                    self._doc_links.add(href)
                    link = ui.link(label, href, new_tab=True)
                    link.classes("doc-link")
                    if downloadable:
                        link.props("download")

    def _note(self, text: str, classes: str = "") -> None:
        if self.notes_col is None:
            return
        with self.notes_col:
            ui.label(text).classes(f"message-note {classes}")

    def _finish(self, result) -> None:
        text = self.buffer.strip() or (result.text or "").strip()
        self.buffer = text or "*No content returned.*"
        self._copy_text["value"] = text
        self._add_doc_links(text)
        if self.assistant_md is not None:
            self.assistant_md.set_content(render_reply(self.buffer))
        if self.assistant_bubble is not None:
            self.assistant_bubble.set_visibility(True)
        if self.thinking is not None:
            self.thinking.set_visibility(False)
        if result.cached:
            self._note("Cached response · 0 API calls")
        if result.budget_exhausted:
            self._note("Step budget exhausted · answer may be incomplete", "is-warning")
        if result.verified is False:
            self._note(
                f"Citation check failed after one escalation: {result.verify_reason}",
                "is-warning",
            )
        self._scroll_down()

    def _fail(self, message: str) -> None:
        if self.assistant_md is not None:
            self.assistant_md.set_content("")
        if self.assistant_bubble is not None:
            self.assistant_bubble.set_visibility(False)
        if self.thinking is not None:
            self.thinking.set_visibility(False)
        self._note(f"{message}", "is-error")
        self._scroll_down()

    def _error_bubble(self, message: str) -> None:
        if self.empty is not None:
            self.empty.set_visibility(False)
        with self.messages:
            with ui.element("div").classes("message message--assistant"):
                with ui.element("div").classes("message-avatar"):
                    ui.icon("error")
                with ui.element("div").classes("message-body"):
                    ui.label("System").classes("message-name")
                    with ui.element("div").classes("message-bubble is-error"):
                        ui.label(message).classes("message-markdown")

    def _scroll_down(self) -> None:
        try:
            self.scroll.scroll_to(percent=1.0)
        except Exception:  # pragma: no cover - element may be gone
            pass

    # --------------------------------------------------------------- events

    def _handle(self, event: Event) -> None:
        if not self.busy:
            return  # another window owns the turn
        if event.kind == "text":
            self.buffer += event.data.get("text", "")
            self._render()
        elif event.kind == "tool":
            self._add_tool(event.data.get("name", "tool"), event.data.get("args") or {})
        elif event.kind == "tool_done":
            self._finish_tool(event.data.get("name", "tool"), event.data.get("result", ""))
        elif event.kind == "error":
            self._note(event.data.get("message", ""), "is-warning")
        elif event.kind == "status":
            self._note(f"· {event.data.get('message', '')}")
