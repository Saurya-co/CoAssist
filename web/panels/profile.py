"""Progress workspace — topic mastery, weak topics and quiz momentum."""

from __future__ import annotations

import time

from nicegui import ui

from web.bridge import SessionHost
from web.components import (
    MetricCard,
    PageHeader,
    action_button,
    empty_state,
    section_heading,
)
from web.formatting import render_inline, render_reply


class ProfilePanel:
    """Read-only view over `StudentProfile`."""

    def __init__(self, host: SessionHost) -> None:
        self.host = host
        self._build()

    def _build(self) -> None:
        header = PageHeader(
            "Learning signal",
            "Progress",
            "Mastery is updated after every answer, so this page reflects what "
            "you have actually demonstrated — not how much you have read.",
            icon="insights",
        )
        with header.actions:
            action_button(
                "Refresh",
                icon="refresh",
                on_click=self.refresh,
                variant="ghost",
            )

        with ui.element("div").classes("metric-grid"):
            self.accuracy_metric = MetricCard(
                "Accuracy", "—", "No attempts yet", icon="track_changes", tone="green"
            )
            self.topics_metric = MetricCard(
                "Topics tracked", "0", "Take a quiz to begin", icon="scatter_plot", tone="violet"
            )
            self.attempts_metric = MetricCard(
                "Attempts", "0", "Lifetime practice", icon="history", tone="cyan"
            )
            self.due_metric = MetricCard(
                "Due now", "0", "Nothing scheduled", icon="schedule", tone="amber"
            )

        with ui.element("div").classes("split-grid"):
            with ui.element("section").classes("surface-card"):
                section_heading(
                    "Mastery board",
                    "Weakest topics first — this is where deliberate practice pays off.",
                )
                self.rows = ui.element("div").classes("mastery-grid")
                self.empty_wrap = ui.element("div").set_visibility(False)
                with self.empty_wrap:
                    empty_state(
                        icon="query_stats",
                        title="No topic history yet",
                        copy="Complete a quiz or review session. Mastery, attempts "
                        "and review dates will appear here automatically.",
                    )
                self.summary = ui.html("", sanitize=True).classes(
                    "helper-text panel-markdown"
                ).style("margin-top:12px")

            with ui.element("div").classes("stack"):
                with ui.element("section").classes(
                    "surface-card surface-card--accent"
                ):
                    with ui.element("div").classes("eyebrow"):
                        ui.icon("priority_high")
                        ui.label("Focus next")
                    ui.label("Work where the signal is weakest.").classes(
                        "section-title"
                    )
                    ui.label(
                        "Low mastery and a recent attempt are stronger signals than "
                        "an old score. Review the weak topics below before adding "
                        "new material."
                    ).classes("page-subtitle").style("font-size:11.5px")
                    self.weak = ui.element("div").classes("weak-list").style(
                        "margin-top:15px"
                    )

                with ui.element("section").classes("surface-card"):
                    section_heading("How mastery moves")
                    with ui.element("div").classes("stack").style("gap:10px"):
                        self._explain(
                            "trending_up",
                            "Exponential moving average",
                            "Each result nudges mastery with 30% of the new evidence.",
                        )
                        self._explain(
                            "event_repeat",
                            "SM-2 scheduling",
                            "Correct recall pushes the next review further out.",
                        )
                        self._explain(
                            "verified",
                            "Grounded attempts",
                            "Only questions with verified citations affect your profile.",
                        )

    @staticmethod
    def _explain(icon: str, title: str, copy: str) -> None:
        with ui.element("div").style(
            "display:flex;align-items:flex-start;gap:10px"
        ):
            with ui.element("span").classes("suggestion-icon"):
                ui.icon(icon)
            with ui.element("div"):
                ui.label(title).classes("suggestion-title")
                ui.label(copy).classes("helper-text").style("margin-top:2px")

    # ------------------------------------------------------------------ data

    @staticmethod
    def _set_markdown(element: ui.html, text: str) -> None:
        """Update a dynamic progress label through the shared reply renderer."""
        element.set_content(render_reply(str(text)))

    async def refresh(self) -> None:
        try:
            topics = await self.host.call("profile_topics")
            stats = await self.host.call("quiz_stats")
            weak = await self.host.call("weak_topics", 5)
        except Exception as exc:  # noqa: BLE001
            self._set_markdown(self.summary, f"Profile unavailable: {exc}")
            return

        pct = f"{stats['accuracy']:.0%}" if stats["accuracy"] is not None else "—"
        self.accuracy_metric.set(
            pct,
            (
                f"{stats['correct']} correct of {stats['attempts']} attempts"
                if stats["attempts"]
                else "Complete a quiz to calibrate"
            ),
        )
        self.topics_metric.set(
            f"{len(topics):,}",
            "Enough signal to adapt your plan" if len(topics) >= 3 else "Take a quiz to begin",
        )
        self.attempts_metric.set(
            f"{stats['attempts']:,}",
            f"{stats['items']:,} {'item' if stats['items'] == 1 else 'items'} in your bank",
        )
        self.due_metric.set(
            f"{stats['due_now']:,}",
            "Ready for review" if stats["due_now"] else "Nothing scheduled",
        )
        self._set_markdown(
            self.summary,
            f"{stats['items']} items · {stats['attempts']} attempts · "
            f"{stats['correct']} correct · {stats['due_now']} due now",
        )

        self.weak.clear()
        with self.weak:
            if weak:
                for topic in weak:
                    item = ui.element("span").classes("chip chip--amber")
                    with item:
                        ui.icon("priority_high")
                        ui.html(
                            render_inline(f"{topic['topic']} · {topic['mastery']:.0%}"),
                            sanitize=True,
                        ).classes("panel-markdown")
            else:
                ui.label(
                    "No weak topics yet — your strongest signal will appear here."
                ).classes("helper-text")

        self.rows.clear()
        self.rows.set_visibility(bool(topics))
        self.empty_wrap.set_visibility(not topics)
        with self.rows:
            for topic in sorted(topics, key=lambda item: item["mastery"]):
                mastery = float(topic["mastery"])
                tone = "chip--green" if mastery >= 0.75 else (
                    "chip--amber" if mastery >= 0.45 else "chip--pink"
                )
                with ui.element("article").classes("mastery-card"):
                    with ui.element("div").classes("mastery-head"):
                        ui.html(
                            render_inline(str(topic["topic"])), sanitize=True
                        ).classes("mastery-topic panel-markdown")
                        ui.label(f"{mastery:.0%}").classes("mastery-pct")
                    ui.linear_progress(
                        value=mastery,
                        show_value=False,
                        size="5px",
                    ).props("rounded").style("margin-top:9px")
                    with ui.element("div").style(
                        "display:flex;align-items:center;justify-content:space-between;"
                        "gap:8px;margin-top:8px"
                    ):
                        last = (
                            time.strftime(
                                "%b %d", time.localtime(topic["last_seen"])
                            )
                            if topic["last_seen"]
                            else "—"
                        )
                        ui.label(
                            f"{topic['attempts']} attempts · {topic['correct']} correct"
                        ).classes("mastery-meta")
                        badge = ui.element("span").classes(f"chip {tone}")
                        with badge:
                            ui.label(f"seen {last}")
