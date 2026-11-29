"""Quiz workspace — grounded practice, grading and SM-2 review scheduling."""

from __future__ import annotations

from nicegui import ui

from app.session import SessionError
from web.bridge import Event, SessionHost, call_with_events
from web.components import (
    MetricCard,
    PageHeader,
    action_button,
    empty_state,
    section_heading,
)
from web.formatting import render_reply


class QuizPanel:
    """A small quiz runner on top of `Session.quiz_*`."""

    def __init__(self, host: SessionHost) -> None:
        self.host = host
        self.items: list = []
        self.index = 0
        self.correct = 0
        self.answered = False
        self.busy = False
        self._build()

    def _build(self) -> None:
        # Global refresh lives in the shell — panel header stays clean.
        PageHeader(
            "Active recall",
            "Practice workspace",
            "Generate questions grounded in your own material, answer one at a "
            "time, and let SM-2 schedule the next review at the right moment.",
            icon="quiz",
        )

        with ui.element("div").classes("metric-grid"):
            self.items_metric = MetricCard(
                "Question bank", "0", "No items generated", icon="quiz", tone="violet"
            )
            self.accuracy_metric = MetricCard(
                "Accuracy", "—", "Answer a few to calibrate", icon="track_changes", tone="green"
            )
            self.due_metric = MetricCard(
                "Due now", "0", "Start with today's reviews", icon="schedule", tone="amber"
            )
            self.attempts_metric = MetricCard(
                "Attempts", "0", "Lifetime practice", icon="history", tone="cyan"
            )

        with ui.element("div").classes("split-grid"):
            with ui.element("section").classes("surface-card"):
                section_heading(
                    "Generate a grounded set",
                    "Each item is checked against retrieved passages before it is stored.",
                )
                with ui.element("div").classes("form-row"):
                    self.topic = (
                        ui.input(
                            "Topic",
                            placeholder="Thevenin equivalent circuits",
                        )
                        .props("outlined dense")
                        .classes("flex-1")
                    )
                    self.count = (
                        ui.number("Items", value=5, min=1, max=10)
                        .props("outlined dense")
                        .classes("w-24")
                    )
                with ui.element("div").classes("form-row").style("margin-top:10px"):
                    self.generate_btn = action_button(
                        "Generate quiz",
                        icon="auto_awesome",
                        on_click=self.generate,
                    )
                    self.due_btn = action_button(
                        "Review due",
                        icon="schedule",
                        on_click=self.start_due,
                        variant="secondary",
                    )
                self.status = ui.label("").classes("helper-text").style(
                    "margin-top:10px;min-height:17px"
                )
                with ui.element("div").classes("hint-line").style("margin-top:8px"):
                    ui.icon("lock")
                    ui.label(
                        "Generation runs against your local library; questions "
                        "without a valid citation are discarded."
                    )

            with ui.element("section").classes("surface-card surface-card--accent"):
                with ui.element("div").classes("eyebrow"):
                    ui.icon("psychology")
                    ui.label("How it works")
                ui.label("Short loops beat long cramming.").classes("section-title")
                ui.label(
                    "Answer one question, read the explanation, then let spaced "
                    "repetition decide when it should return."
                ).classes("page-subtitle").style("font-size:11.5px")
                with ui.element("div").classes("stack").style(
                    "gap:10px;margin-top:16px"
                ):
                    self._step("01", "Retrieve", "Pull the strongest passages locally.")
                    self._step("02", "Answer", "Commit to a choice before revealing.")
                    self._step("03", "Schedule", "Update mastery and the next due date.")

        with ui.element("div").classes("quiz-shell").style("margin-top:16px"):
            self.ready_wrap = ui.element("section").classes(
                "surface-card surface-card--muted"
            )
            with self.ready_wrap:
                empty_state(
                    icon="psychology_alt",
                    title="Your next quiz appears here",
                    copy="Generate a new set above, or pull in the items that are "
                    "due for review. Answers are graded immediately and scheduled "
                    "using the SM-2 algorithm.",
                )

            self.card = (
                ui.element("section")
                .classes("surface-card quiz-stage")
                .set_visibility(False)
            )
            with self.card:
                with ui.element("div").classes("quiz-topline"):
                    with ui.element("div").classes("quiz-progress-wrap"):
                        with ui.element("div").classes("quiz-progress-meta"):
                            self.progress_label = ui.label("Question 1 of 1")
                            self.score = ui.label("Score 0/0")
                        self.progress_line = ui.linear_progress(
                            value=0, show_value=False
                        ).props("rounded size=5px")
                    ui.button(
                        icon="close",
                        on_click=self.abandon,
                        color=None,
                    ).classes("btn-ghost topbar-icon").props(
                        "flat round no-caps aria-label=Close quiz"
                    ).tooltip("Close quiz")

                self.question = (
                    ui.label("")
                    .classes("quiz-question")
                    .props("aria-live=polite")
                )
                self.choices = (
                    ui.radio({}, value=None)
                    .classes("quiz-choices")
                    .props("aria-label=Answer options")
                )
                with ui.element("div").classes("quiz-actions"):
                    self.submit_btn = action_button(
                        "Submit answer",
                        icon="check",
                        on_click=self.submit,
                    )
                    self.next_btn = (
                        action_button(
                            "Next question",
                            icon="arrow_forward",
                            on_click=self.next_item,
                            variant="secondary",
                        )
                        .set_visibility(False)
                    )
                self.feedback_wrap = (
                    ui.element("div")
                    .classes("feedback-card")
                    .set_visibility(False)
                )
                with self.feedback_wrap:
                    self.feedback = ui.html("", sanitize=True).classes(
                        "text-sm quiz-feedback"
                    )

            self.finish_wrap = (
                ui.element("section")
                .classes("surface-card surface-card--accent quiz-stage")
                .set_visibility(False)
            )
            with self.finish_wrap:
                with ui.element("div").classes("empty-state"):
                    with ui.element("div").classes("empty-icon"):
                        ui.icon("emoji_events")
                    self.finish_title = ui.label("Set complete").classes("empty-title")
                    self.finish_copy = ui.label("").classes("empty-copy")
                    with ui.element("div").classes("empty-action").style(
                        "display:flex;gap:8px;flex-wrap:wrap;justify-content:center"
                    ):
                        action_button(
                            "Review due",
                            icon="schedule",
                            on_click=self.start_due,
                        )
                        action_button(
                            "New quiz",
                            icon="add",
                            on_click=self._new_quiz,
                            variant="secondary",
                        )

    @staticmethod
    def _step(number: str, title: str, copy: str) -> None:
        with ui.element("div").style(
            "display:flex;align-items:flex-start;gap:10px"
        ):
            with ui.element("span").classes("week-marker"):
                ui.label(number)
            with ui.element("div"):
                ui.label(title).classes("suggestion-title")
                ui.label(copy).classes("helper-text").style("margin-top:2px")

    # ------------------------------------------------------------------ data

    async def refresh(self) -> None:
        try:
            stats = await self.host.call("quiz_stats")
        except Exception as exc:  # noqa: BLE001
            self.status.set_text(f"Quiz stats unavailable: {exc}")
            return
        accuracy = stats["accuracy"] if stats["accuracy"] is not None else "—"
        pct = (
            f"{stats['accuracy']:.0%}"
            if stats["accuracy"] is not None
            else "—"
        )
        self.items_metric.set(
            f"{stats['items']:,}",
            "Grounded and stored" if stats["items"] else "No items generated",
        )
        self.accuracy_metric.set(
            pct,
            f"{stats['correct']} correct of {stats['attempts']} attempts"
            if stats["attempts"]
            else "Answer a few to calibrate",
        )
        self.due_metric.set(
            f"{stats['due_now']:,}",
            "Start with today's reviews" if stats["due_now"] else "Nothing due right now",
        )
        self.attempts_metric.set(
            f"{stats['attempts']:,}",
            f"Accuracy {accuracy}" if stats["attempts"] else "Lifetime practice",
        )

    # --------------------------------------------------------------- actions

    async def _run(self, method: str, *args, **kwargs):
        """Run a quiz backend call while surfacing tool/status events."""
        queue = self.host.bus.subscribe()

        def handle(event: Event) -> None:
            if event.kind == "status":
                self.status.set_text(event.data.get("message", ""))
            elif event.kind == "tool":
                self.status.set_text(f"Using {event.data.get('name', 'tool')}…")

        try:
            return await call_with_events(self.host, queue, handle, method, *args, **kwargs)
        finally:
            self.host.bus.unsubscribe(queue)

    async def generate(self) -> None:
        if self.busy:
            return
        topic = (self.topic.value or "").strip()
        if not topic:
            ui.notify("Enter a topic first", type="warning")
            return
        self.busy = True
        self.generate_btn.disable()
        self.due_btn.disable()
        self.status.set_text(f"Building a grounded set on “{topic}”…")
        try:
            items = await self._run(
                "quiz_generate", topic, count=int(self.count.value or 5)
            )
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            self.status.set_text(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Quiz generation failed: {exc}", type="negative")
            self.status.set_text(f"Quiz generation failed: {exc}")
            return
        finally:
            self.busy = False
            self.generate_btn.enable()
            self.due_btn.enable()
        self.status.set_text(f"{len(items)} verified item(s) ready.")
        await self._start(items)

    async def start_due(self) -> None:
        if self.busy:
            return
        try:
            items = await self.host.call("quiz_pending", "", 10)
        except Exception as exc:  # noqa: BLE001
            ui.notify(str(exc), type="negative")
            return
        if not items:
            ui.notify(
                "No items due — generate a quiz for a topic first", type="info"
            )
            return
        await self._start(items)

    def _new_quiz(self) -> None:
        self.finish_wrap.set_visibility(False)
        self.ready_wrap.set_visibility(True)
        self.card.set_visibility(False)
        self.status.set_text("Choose a topic to generate a new set.")

    async def _start(self, items: list) -> None:
        self.items = items
        self.index = 0
        self.correct = 0
        self.answered = False
        self.ready_wrap.set_visibility(False)
        self.finish_wrap.set_visibility(False)
        self.card.set_visibility(True)
        self._show_item()

    def _show_item(self) -> None:
        item = self.items[self.index]
        self.answered = False
        self.question.set_text(item.question)
        options = {
            chr(65 + i): f"{chr(65 + i)}  ·  {choice}"
            for i, choice in enumerate(item.choices)
        }
        self.choices.options = options
        self.choices.value = None
        self.choices.props(
            f'aria-label="{item.question.replace(chr(34), chr(39))}"'
        )
        self.choices.update()
        self.choices.enable()
        self.feedback_wrap.set_visibility(False)
        self.submit_btn.set_visibility(True)
        self.next_btn.set_visibility(False)
        self.progress_label.set_text(
            f"Question {self.index + 1} of {len(self.items)}"
        )
        self.score.set_text(f"Score {self.correct}/{self.index}")
        self.progress_line.value = (self.index + 1) / max(len(self.items), 1)

    async def submit(self) -> None:
        if self.answered or not self.items:
            return
        response = self.choices.value
        if not response:
            ui.notify("Pick an option first", type="warning")
            return
        item = self.items[self.index]
        try:
            outcome = await self.host.call("quiz_answer", item, response)
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Could not grade answer: {exc}", type="negative")
            return
        self.answered = True
        self.correct += int(outcome.correct)
        self.choices.disable()
        self.submit_btn.set_visibility(False)
        self.next_btn.set_visibility(True)
        self.feedback_wrap.classes(
            remove="is-correct is-wrong",
            add="is-correct" if outcome.correct else "is-wrong",
        )
        mark = "Correct" if outcome.correct else "Not quite"
        lines = [f"**{mark}** — {outcome.reason}"]
        if outcome.explanation:
            lines.append(f"_{outcome.explanation}_")
        if outcome.citation:
            lines.append(f"`{outcome.citation}`")
        lines.append(
            f"Next review in {outcome.interval_days:g} day(s) · "
            f"topic mastery {outcome.mastery:.0%}"
        )
        self.feedback.set_content(render_reply("\n\n".join(lines)))
        self.feedback_wrap.set_visibility(True)
        self.score.set_text(f"Score {self.correct}/{self.index + 1}")
        await self.refresh()

    def next_item(self) -> None:
        self.index += 1
        if self.index >= len(self.items):
            total = len(self.items)
            self.card.set_visibility(False)
            pct = (self.correct / total * 100) if total else 0
            self.status.set_text(
                f"Quiz complete — {self.correct}/{total} correct ({pct:.0f}%). "
                "Reviews are scheduled automatically."
            )
            self.finish_title.set_text(
                "Excellent recall" if pct >= 80 else "Good progress"
            )
            self.finish_copy.set_text(
                f"You answered {self.correct} of {total} correctly ({pct:.0f}%). "
                "The next review dates have been scheduled automatically."
            )
            self.finish_wrap.set_visibility(True)
            ui.notify(f"Score {self.correct}/{total}", type="positive")
            return
        self._show_item()

    def abandon(self) -> None:
        self.card.set_visibility(False)
        self.ready_wrap.set_visibility(True)
        self.status.set_text("Quiz closed. Your progress is saved.")
