"""Single source of truth for every user-facing action.

Panels, the shell, the command palette and keyboard shortcuts all read from
this registry — a button is *declared once* and *rendered wherever it is
useful*.  Nothing in the UI may hard-code a duplicate control.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

Handler = Callable[[], Any]


@dataclass(frozen=True)
class Action:
    """One declared command.  ``handler`` is bound later by the shell."""

    id: str
    label: str
    icon: str
    detail: str = ""
    shortcut: str = ""
    group: str = "Actions"
    kind: str = "command"  # command | nav | mode | utility
    show_in_palette: bool = True
    show_in_topbar: bool = False
    show_in_sidebar: bool = False


@dataclass
class ActionRegistry:
    """Mutable registry: declare once, bind handlers once, render many times."""

    _actions: dict[str, Action] = field(default_factory=dict)
    _handlers: dict[str, Handler] = field(default_factory=dict)

    # ------------------------------------------------------------- declare
    def declare(self, action: Action) -> Action:
        self._actions[action.id] = action
        return action

    def declare_many(self, actions: list[Action]) -> None:
        for action in actions:
            self.declare(action)

    # -------------------------------------------------------------- bind
    def bind(self, action_id: str, handler: Handler) -> None:
        if action_id not in self._actions:
            raise KeyError(f"unknown action: {action_id}")
        self._handlers[action_id] = handler

    def bind_many(self, mapping: dict[str, Handler]) -> None:
        for action_id, handler in mapping.items():
            self.bind(action_id, handler)

    # ------------------------------------------------------------- query
    def get(self, action_id: str) -> Action | None:
        return self._actions.get(action_id)

    def handler(self, action_id: str) -> Handler | None:
        return self._handlers.get(action_id)

    def all(self) -> list[Action]:
        return list(self._actions.values())

    def by_kind(self, kind: str) -> list[Action]:
        return [a for a in self._actions.values() if a.kind == kind]

    def palette_actions(self) -> list[Action]:
        return [a for a in self._actions.values() if a.show_in_palette]

    def topbar_actions(self) -> list[Action]:
        return [a for a in self._actions.values() if a.show_in_topbar]

    def sidebar_actions(self) -> list[Action]:
        return [a for a in self._actions.values() if a.show_in_sidebar]

    def run(self, action_id: str) -> Any:
        handler = self._handlers.get(action_id)
        if handler is None:
            raise KeyError(f"unbound action: {action_id}")
        return handler()

    async def run_async(self, action_id: str) -> Any:
        result = self.run(action_id)
        if hasattr(result, "__await__"):
            return await result  # type: ignore[misc]
        return result


# ---------------------------------------------------------------------------
# Default declarations — nav, modes and global utilities live here so the
# shell and the palette never invent their own copies.
# ---------------------------------------------------------------------------

NAV_ACTIONS = (
    Action("nav.chat", "Open Chat", "forum", detail="Workspace", shortcut="Ctrl 1", group="Workspace", kind="nav"),
    Action("nav.library", "Open Library", "menu_book", detail="Knowledge base", shortcut="Ctrl 2", group="Workspace", kind="nav"),
    Action("nav.quiz", "Open Quiz", "quiz", detail="Practice", shortcut="Ctrl 3", group="Study", kind="nav"),
    Action("nav.plan", "Open Plan", "event_note", detail="Schedule", shortcut="Ctrl 4", group="Study", kind="nav"),
    Action("nav.progress", "Open Progress", "insights", detail="Mastery", shortcut="Ctrl 5", group="Insights", kind="nav"),
    Action("nav.system", "Open System", "settings", detail="Providers & tools", shortcut="Ctrl 6", group="Manage", kind="nav"),
)

MODE_ACTIONS = (
    Action("mode.general", "General mode", "auto_awesome", detail="Reason, run tools, inspect files", group="Study mode", kind="mode"),
    Action("mode.solve", "Solve mode", "functions", detail="Verified worked solutions with citations", group="Study mode", kind="mode"),
    Action("mode.tutor", "Tutor mode", "school", detail="Socratic guidance and escalating hints", group="Study mode", kind="mode"),
    Action("mode.quiz", "Quiz mode", "quiz", detail="Grounded practice from your library", group="Study mode", kind="mode"),
    Action("mode.plan", "Plan mode", "event_note", detail="Syllabus into a spaced schedule", group="Study mode", kind="mode"),
)

UTILITY_ACTIONS = (
    Action(
        "util.command",
        "Command palette",
        "search",
        detail="Search panels, modes and actions",
        shortcut="Ctrl K",
        group="Actions",
        kind="utility",
        show_in_topbar=True,
        show_in_sidebar=True,
    ),
    Action(
        "util.refresh",
        "Refresh workspace",
        "refresh",
        detail="Re-read local state for the active panel",
        group="Actions",
        kind="utility",
        show_in_topbar=True,
    ),
    Action(
        "util.theme",
        "Toggle theme",
        "contrast",
        detail="Switch light / dark appearance",
        group="Actions",
        kind="utility",
        show_in_sidebar=True,
    ),
    Action(
        "util.focus_composer",
        "Focus composer",
        "edit",
        detail="Jump to Chat and start typing",
        group="Actions",
        kind="utility",
    ),
    Action(
        "util.clear_chat",
        "Clear conversation",
        "delete_sweep",
        detail="Start a fresh thread (history stays in SQLite until cleared)",
        group="Actions",
        kind="utility",
    ),
)


def build_default_registry() -> ActionRegistry:
    registry = ActionRegistry()
    registry.declare_many(list(NAV_ACTIONS))
    registry.declare_many(list(MODE_ACTIONS))
    registry.declare_many(list(UTILITY_ACTIONS))
    return registry


# Process-wide default; the shell binds handlers at page build time.
REGISTRY = build_default_registry()
