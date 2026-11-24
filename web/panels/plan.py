"""Study plan — syllabus in, adaptive spaced schedule out."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from nicegui import ui

from app.session import SessionError
from web.bridge import SessionHost
from web.components import (
    MetricCard,
    PageHeader,
    action_button,
    empty_state,
    section_heading,
)
from web.formatting import render_inline, render_reply


class PlanPanel:
    """Syllabus in, spaced schedule out; adapt around weak topics."""

    def __init__(self, host: SessionHost) -> None:
        self.host = host
        self.busy = False
        self._build()

    def _build(self) -> None:
        header = PageHeader(
            "Spaced practice",
            "Study plan",
            "Turn a syllabus into a realistic schedule with learning sessions and "
            "reviews at the right intervals. Adapt it whenever your mastery changes.",
            icon="event_note",
        )
        with header.actions:
            action_button(
                "Refresh",
                icon="refresh",
                on_click=self.refresh,
                variant="ghost",
            )

        with ui.element("div").classes("metric-grid"):
            self.sessions_metric = MetricCard(
                "Sessions", "0", "No schedule yet", icon="event_available", tone="violet"
            )
            self.weeks_metric = MetricCard(
                "Plan horizon", "—", "Build from a syllabus", icon="date_range", tone="cyan"
            )
            self.next_metric = MetricCard(
                "Next session", "—", "Nothing scheduled", icon="notification_important", tone="green"
            )
            self.weak_metric = MetricCard(
                "Weak topics", "0", "No mastery gaps detected", icon="trending_up", tone="amber"
            )

        with ui.element("div").classes("split-grid"):
            with ui.element("section").classes("surface-card"):
                section_heading(
                    "Build from a syllabus",
                    "Supports plain text, Markdown and PDF. Existing plans are replaced.",
                )
                self.upload = (
                    ui.upload(
                        label="Drop a syllabus here or browse files",
                        auto_upload=True,
                        on_upload=self.on_upload,
                        max_file_size=40 * 1024 * 1024,
                    )
                    .props("accept=.txt,.md,.pdf flat bordered color=transparent")
                    .classes("w-full dropzone")
                )
                with ui.element("div").classes("form-row").style("margin-top:12px"):
                    self.path = (
                        ui.input(
                            "Syllabus file",
                            placeholder=r"C:\books\syllabus.md",
                        )
                        .props("outlined dense")
                        .classes("flex-1")
                    )
                with ui.element("div").classes("form-row").style("margin-top:10px"):
                    self.build_btn = action_button(
                        "Build study plan",
                        icon="auto_awesome",
                        on_click=self.build,
                    )
                    self.adapt_btn = action_button(
                        "Adapt to weak topics",
                        icon="tune",
                        on_click=self.adapt,
                        variant="secondary",
                    )
                self.note = ui.html("", sanitize=True).classes(
                    "helper-text panel-markdown"
                ).style("margin-top:10px;min-height:17px")
                with ui.element("div").classes("hint-line").style("margin-top:8px"):
                    ui.icon("schedule")
                    ui.label(
                        "Learning sessions are followed by reviews at +2, +7 and "
                        "+21 days. Weak topics get earlier, denser remediation."
                    )

            with ui.element("section").classes("surface-card surface-card--accent"):
                with ui.element("div").classes("eyebrow"):
                    ui.icon("tune")
                    ui.label("Adaptive strategy")
                ui.label("Your plan should react to you.").classes("section-title")
                ui.label(
                    "Weak topics are reordered and given extra sessions. Quiz "
                    "results update mastery automatically, so re-adapting stays "
                    "grounded in real performance."
                ).classes("page-subtitle").style("font-size:11.5px")
                ui.label("Topics to boost").classes("section-label").style(
                    "margin:16px 0 7px;color:var(--app-dim)"
                )
                self.weak_list = ui.element("div").classes("weak-list")

        with ui.element("section").classes("surface-card").style("margin-top:16px"):
            section_heading(
                "Your schedule",
                "Grouped by week so the next action is always obvious.",
            )
            self.schedule_wrap = ui.element("div").classes("timeline")
            self.empty_wrap = ui.element("div").set_visibility(False)
            with self.empty_wrap:
                empty_state(
                    icon="calendar_month",
                    title="No study plan yet",
                    copy="Add a syllabus file above. The planner will turn it into "
                    "a spaced sequence of learning sessions and reviews.",
                )
            self.footer = ui.html("", sanitize=True).classes(
                "helper-text panel-markdown"
            ).style("margin-top:12px")

    # ------------------------------------------------------------------ data

    @staticmethod
    def _set_markdown(element: ui.html, text: str) -> None:
        """Update a dynamic panel label through the shared reply renderer."""
        element.set_content(render_reply(str(text)))

    async def refresh(self) -> None:
        try:
            entries = await self.host.call("plan_entries")
            weak = await self.host.call("weak_topics", 5)
        except Exception as exc:  # noqa: BLE001
            self._set_markdown(self.note, f"Could not read the plan: {exc}")
            return

        self.schedule_wrap.clear()
        self.schedule_wrap.set_visibility(bool(entries))
        self.empty_wrap.set_visibility(not entries)
        if entries:
            self._render_schedule(entries)

        weeks = max((int(entry["week"]) for entry in entries), default=0)
        today = date.today().isoformat()
        upcoming = sorted(
            (entry for entry in entries if str(entry["due_date"]) >= today),
            key=lambda entry: (entry["due_date"], entry["topic"]),
        )
        next_entry = upcoming[0] if upcoming else None

        self.sessions_metric.set(
            f"{len(entries):,}",
            f"Across {weeks} {'week' if weeks == 1 else 'weeks'}"
            if entries
            else "No schedule yet",
        )
        self.weeks_metric.set(
            f"{weeks}w" if weeks else "—",
            (
                f"{entries[0]['due_date']} → {entries[-1]['due_date']}"
                if entries
                else "Build from a syllabus"
            ),
        )
        if next_entry:
            self.next_metric.set(
                str(next_entry["due_date"])[5:],
                str(next_entry["topic"])[:34],
            )
        else:
            self.next_metric.set("—", "Nothing scheduled")
        self.weak_metric.set(
            f"{len(weak)}",
            "Needs attention" if weak else "No mastery gaps detected",
        )

        self.weak_list.clear()
        with self.weak_list:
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
                ui.label("No weak topics yet — take a quiz to build a profile.").classes(
                    "helper-text"
                )

        if entries:
            weak_names = ", ".join(w["topic"] for w in weak)
            self._set_markdown(
                self.footer,
                f"{len(entries)} scheduled "
                f"{'session' if len(entries) == 1 else 'sessions'} · "
                f"{weeks} {'week' if weeks == 1 else 'weeks'}"
                + (f" · weak topics boosted: {weak_names}" if weak_names else ""),
            )
        else:
            self._set_markdown(
                self.footer,
                "No plan yet — build one from a syllabus file (txt, md or pdf).",
            )

    def _render_schedule(self, entries: list[dict]) -> None:
        grouped: dict[int, list[dict]] = {}
        for entry in entries:
            grouped.setdefault(int(entry["week"]), []).append(entry)

        with self.schedule_wrap:
            for week, week_entries in grouped.items():
                with ui.element("div").classes("timeline-week"):
                    with ui.element("div").classes("timeline-week-head"):
                        with ui.element("div").classes("timeline-week-title"):
                            with ui.element("span").classes("week-marker"):
                                ui.label(f"W{week}")
                            ui.label(f"Week {week}")
                        ui.label(
                            f"{len(week_entries)} "
                            f"{'session' if len(week_entries) == 1 else 'sessions'}"
                        ).classes("helper-text")
                    for entry in sorted(
                        week_entries, key=lambda e: (e["day_offset"], e["topic"])
                    ):
                        with ui.element("div").classes("session-row"):
                            ui.label(f"Day +{entry['day_offset']}").classes(
                                "session-day"
                            )
                            ui.html(
                                render_inline(str(entry["topic"])), sanitize=True
                            ).classes("session-topic panel-markdown")
                            ui.html(
                                render_inline(str(entry["focus"])), sanitize=True
                            ).classes("session-focus panel-markdown")
                            ui.label(str(entry["due_date"])[5:]).classes(
                                "session-due"
                            )

    # --------------------------------------------------------------- actions

    async def on_upload(self, event) -> None:
        try:
            target = Path(await self.host.call("uploads_dir")) / Path(event.file.name).name
            await event.file.save(str(target))
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Upload failed: {exc}", type="negative")
            return
        self.path.value = str(target)
        await self.build()

    async def build(self) -> None:
        if self.busy:
            return
        path = (self.path.value or "").strip().strip('"').strip("'")
        if not path:
            ui.notify("Choose a syllabus file first", type="warning")
            return
        self.busy = True
        self.build_btn.disable()
        self.adapt_btn.disable()
        self._set_markdown(self.note, "Building the schedule…")
        try:
            entries = await self.host.call("plan_build", path)
            weak = await self.host.call("weak_topics", 5)
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            self._set_markdown(self.note, str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Plan build failed: {exc}", type="negative")
            self._set_markdown(self.note, f"Plan build failed: {exc}")
            return
        finally:
            self.busy = False
            self.build_btn.enable()
            self.adapt_btn.enable()
        boosted = ", ".join(w["topic"] for w in weak)
        self._set_markdown(
            self.note,
            f"Plan built — {len(entries)} scheduled session(s)."
            + (f" Weak topics boosted: {boosted}." if boosted else ""),
        )
        ui.notify(f"Built {len(entries)} study sessions", type="positive")
        await self.refresh()

    async def adapt(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.adapt_btn.disable()
        try:
            entries = await self.host.call("plan_adapt")
            weak = await self.host.call("weak_topics", 5)
        except SessionError as exc:
            ui.notify(str(exc), type="warning")
            self._set_markdown(self.note, str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Could not adapt the plan: {exc}", type="negative")
            return
        finally:
            self.busy = False
            self.adapt_btn.enable()
        names = ", ".join(w["topic"] for w in weak) or "none"
        self._set_markdown(
            self.note,
            f"Plan re-adapted for {len(weak)} weak topic(s): {names} "
            f"({len(entries)} sessions).",
        )
        ui.notify("Plan adapted to weak topics", type="positive")
        await self.refresh()
