"""Reusable visual primitives — every panel builds from these.

Controls that appear more than once in the product are *declared in*
``web.actions`` and rendered by the shell; panels only own unique, primary
actions (ingest, generate, build …).
"""

from __future__ import annotations

from typing import Callable

from nicegui import ui


class PageHeader:
    """Page heading.  ``actions`` is reserved for *panel-unique* primaries."""

    def __init__(
        self,
        eyebrow: str,
        title: str,
        description: str,
        *,
        icon: str = "auto_awesome",
    ) -> None:
        with ui.element("header").classes("page-header"):
            with ui.element("div").classes("page-heading"):
                with ui.element("div").classes("eyebrow"):
                    ui.icon(icon)
                    ui.label(eyebrow)
                ui.label(title).classes("page-title").props(
                    "role=heading aria-level=1"
                )
                ui.label(description).classes("page-subtitle")
            self.actions = ui.element("div").classes("page-actions")


class MetricCard:
    """Compact operational statistic with live-updatable labels."""

    def __init__(
        self,
        label: str,
        value: str,
        meta: str,
        *,
        icon: str,
        tone: str = "violet",
    ) -> None:
        with ui.element("article").classes(f"metric-card tone-{tone}"):
            with ui.element("div").classes("metric-top"):
                ui.label(label).classes("metric-label")
                with ui.element("div").classes("metric-icon"):
                    ui.icon(icon)
            self.value = ui.label(value).classes("metric-value")
            self.meta = ui.label(meta).classes("metric-meta")

    def set(self, value: str, meta: str | None = None) -> None:
        self.value.set_text(str(value))
        if meta is not None:
            self.meta.set_text(meta)


def action_button(
    text: str,
    *,
    icon: str | None = None,
    on_click: Callable | None = None,
    variant: str = "primary",
) -> ui.button:
    """Consistently styled action (primary | secondary | ghost | danger)."""
    button = ui.button(text, icon=icon, on_click=on_click, color=None)
    return button.classes(f"btn-{variant}").props("unelevated no-caps")


def icon_button(
    icon: str,
    *,
    on_click: Callable | None = None,
    tooltip: str | None = None,
    variant: str = "ghost",
    aria_label: str | None = None,
) -> ui.button:
    button = ui.button(icon=icon, on_click=on_click, color=None)
    button.classes(f"btn-{variant} topbar-icon").props("flat round no-caps")
    if tooltip:
        button.tooltip(tooltip)
    if aria_label:
        button.props(f'aria-label="{aria_label}"')
    return button


def chip(text: str, *, icon: str | None = None, tone: str = "") -> ui.element:
    classes = "chip"
    if tone:
        classes += f" chip--{tone}"
    element = ui.element("span").classes(classes)
    with element:
        if icon:
            ui.icon(icon)
        ui.label(text)
    return element


def empty_state(*, icon: str, title: str, copy: str) -> ui.element:
    element = ui.element("div").classes("empty-state")
    with element:
        with ui.element("div").classes("empty-icon"):
            ui.icon(icon)
        ui.label(title).classes("empty-title")
        ui.label(copy).classes("empty-copy")
    return element


def section_heading(title: str, copy: str = "") -> None:
    with ui.element("div").classes("section-head"):
        with ui.element("div"):
            ui.label(title).classes("section-title")
            if copy:
                ui.label(copy).classes("section-copy")


def info_row(icon: str, title: str, copy: str) -> None:
    """Principle / explainer row used in accent cards."""
    with ui.element("div").style(
        "display:flex;align-items:flex-start;gap:10px"
    ):
        with ui.element("span").classes("suggestion-icon"):
            ui.icon(icon)
        with ui.element("div"):
            ui.label(title).classes("suggestion-title")
            ui.label(copy).classes("helper-text").style("margin-top:2px")
