"""NiceGUI desktop workspace for Agentic AI.

Shell is a quiet frame around one work surface.  Every navigation entry,
palette command and utility control is *declared once* in ``web.actions`` and
rendered here — no panel invents its own copy of Refresh, Theme or Search.
"""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, ui

from core.config import load_config
from web.actions import REGISTRY, Action, Handler
from web.bridge import SessionHost
from web.chat import MODE_META, ChatPanel
from web.components import icon_button
from web.panels.library import LibraryPanel
from web.panels.ops import OpsPanel
from web.panels.plan import PlanPanel
from web.panels.profile import ProfilePanel
from web.panels.quiz import QuizPanel
from web.theme import APP_CSS

HOST = SessionHost()
CONFIG = load_config()
WORKSPACE = Path(CONFIG.workspace)
PLOTS = WORKSPACE / "plots"
PLOTS.mkdir(parents=True, exist_ok=True)
STATIC = Path(__file__).parent / "static"

app.add_media_files("/plots", str(PLOTS))
# KaTeX is vendored so equations typeset even when the machine is offline.
app.add_static_files("/static", str(STATIC))
ui.add_head_html(
    '<link rel="stylesheet" href="/static/katex/katex.min.css">'
    '<script src="/static/katex/katex.min.js"></script>'
    '<script src="/static/math.js"></script>',
    shared=True,
)
app.on_startup(HOST.start)
app.on_shutdown(HOST.close)

DOC_SUFFIXES = {".html", ".htm", ".docx", ".pdf", ".md", ".txt"}


@app.get("/workspace/docs/{name:path}")
async def workspace_document(name: str) -> FileResponse:
    """Serve a generated document from the workspace."""
    root = WORKSPACE.resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(root) or target.suffix.lower() not in DOC_SUFFIXES:
        raise HTTPException(status_code=404, detail="Not found")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    if target.suffix.lower() in {".html", ".htm"}:
        return FileResponse(target)
    return FileResponse(target, filename=target.name)


# Panel metadata derived from the nav actions — single source.
NAV = [a for a in REGISTRY.all() if a.kind == "nav"]
PANEL_LABELS = tuple(
    a.label.removeprefix("Open ") for a in NAV
)

PAGE_META = {
    "Chat": ("Workspace", "Chat with your study copilot"),
    "Library": ("Knowledge base", "Your local study library"),
    "Quiz": ("Study", "Grounded practice and review"),
    "Plan": ("Study", "A schedule that adapts to you"),
    "Progress": ("Insights", "Mastery, weak topics and momentum"),
    "System": ("Manage", "Providers, quotas and tools"),
}

# Client-side keyboard navigation for the command palette.
PALETTE_ITEMS_JS = """
Array.from(document.querySelectorAll('.command-item'))
  .filter((el) => el.offsetParent !== null)
"""

PALETTE_SELECT_FIRST_JS = f"""
(() => {{
  const items = {PALETTE_ITEMS_JS};
  document.querySelectorAll('.command-item.is-selected')
    .forEach((el) => el.classList.remove('is-selected'));
  if (items.length) {{
    items[0].classList.add('is-selected');
  }}
}})()
"""

PALETTE_KEYDOWN_JS = f"""
(e) => {{
  const items = {PALETTE_ITEMS_JS};
  if (!items.length) return;
  const current = items.findIndex((el) => el.classList.contains('is-selected'));
  const clear = () => document.querySelectorAll('.command-item.is-selected')
    .forEach((el) => el.classList.remove('is-selected'));
  if (e.key === 'ArrowDown') {{
    e.preventDefault();
    const next = current < 0 ? 0 : Math.min(current + 1, items.length - 1);
    clear();
    items[next].classList.add('is-selected');
    items[next].scrollIntoView({{ block: 'nearest' }});
  }} else if (e.key === 'ArrowUp') {{
    e.preventDefault();
    const previous = current < 0 ? 0 : Math.max(current - 1, 0);
    clear();
    items[previous].classList.add('is-selected');
    items[previous].scrollIntoView({{ block: 'nearest' }});
  }} else if (e.key === 'Enter') {{
    e.preventDefault();
    (current >= 0 ? items[current] : items[0]).click();
  }}
}}
"""


@ui.page("/")
async def index() -> None:
    await HOST.start()
    ui.page_title("Agentic AI · Study workspace")
    ui.add_head_html(f"<style>{APP_CSS}</style>")
    ui.add_body_html(
        '<a class="skip-link" href="#main-content">Skip to workspace</a>'
    )
    dark = ui.dark_mode(value=True)
    stored_theme = await ui.run_javascript(
        "localStorage.getItem('agentic-theme') || 'dark'", timeout=2.0
    )
    if stored_theme == "light":
        dark.set_value(False)
    banner = await HOST.call("banner_snapshot")
    mode_at_open = banner["mode"]

    requested = (
        ui.context.client.request.query_params.get("panel") or "Chat"
    ).strip().lower()
    initial_label = next(
        (label for label in PANEL_LABELS if label.lower() == requested), "Chat"
    )

    nav_buttons: dict[str, ui.element] = {}
    tab_objects: list[ui.tab] = []
    tab_by_label: dict[str, ui.tab] = {}

    with ui.element("div").classes("app-root") as app_root:
        # Tap-outside backdrop for the mobile drawer — a real element so the
        # click can be handled.
        scrim = ui.element("div").classes("mobile-scrim").props("aria-hidden=true")
        # ------------------------------------------------------------ sidebar
        with ui.element("aside").classes("app-sidebar"):
            with ui.element("div").classes("sidebar-inner"):
                with ui.element("div").classes("brand"):
                    with ui.element("div").classes("brand-mark"):
                        ui.icon("auto_awesome")
                    with ui.element("div").classes("brand-copy"):
                        ui.label("Agentic AI").classes("brand-title")
                        ui.label("Build · study · verify").classes("brand-kicker")

                with ui.element("div").classes("workspace-card"):
                    with ui.element("div").classes("workspace-glyph"):
                        ui.icon("account_tree")
                    with ui.element("div").classes("workspace-copy"):
                        ui.label("EE Study Lab").classes("workspace-title")
                        ui.label("Local workspace").classes("workspace-meta")

                with ui.element("div").classes("sidebar-scroll"):
                    current_group = ""
                    for action in NAV:
                        if action.group != current_group:
                            current_group = action.group
                            ui.label(current_group).classes("sidebar-label")
                        label = action.label.removeprefix("Open ")
                        shortcut = action.shortcut.replace("Ctrl ", "")
                        button = ui.element("button")
                        button.classes("nav-item")
                        button.props(
                            f'type=button aria-label="{action.label}" '
                            f'data-panel="{label}"'
                        )
                        with button:
                            with ui.element("span").classes("nav-item__icon"):
                                ui.icon(action.icon)
                            ui.label(label).classes("nav-item__label")
                            ui.label(shortcut).classes("nav-item__meta")
                        nav_buttons[label] = button

                with ui.element("div").classes("sidebar-footer"):
                    with ui.element("div").classes("privacy-card"):
                        ui.icon("security")
                        with ui.element("div").classes("privacy-copy"):
                            ui.label("Local-first").classes("privacy-title")
                            ui.label("PDFs, chats and progress stay here").classes(
                                "privacy-meta"
                            )
                    # Utility buttons rendered from the registry — not hand-written.
                    with ui.element("div").classes("sidebar-settings"):
                        theme_action = REGISTRY.get("util.theme")
                        theme_button = icon_button(
                            theme_action.icon if theme_action else "contrast",
                            tooltip=theme_action.label if theme_action else "Theme",
                            aria_label=theme_action.label if theme_action else "Theme",
                        )
                        theme_button.props(
                            f"icon={'light_mode' if dark.value else 'dark_mode'}"
                        )
                        cmd_action = REGISTRY.get("util.command")
                        icon_button(
                            cmd_action.icon if cmd_action else "terminal",
                            tooltip=(
                                f"{cmd_action.label} · {cmd_action.shortcut}"
                                if cmd_action
                                else "Command palette"
                            ),
                            aria_label=cmd_action.label if cmd_action else "Palette",
                        ).on("click", lambda: open_palette())

        # --------------------------------------------------------------- main
        with ui.element("main").classes("app-main").props(
            "id=main-content tabindex=-1"
        ):
            with ui.element("header").classes("app-topbar"):
                with ui.element("div").classes("topbar-left"):
                    icon_button(
                        "menu_open",
                        on_click=lambda: toggle_sidebar(),
                        tooltip="Toggle sidebar",
                        aria_label="Toggle navigation",
                    )
                    with ui.element("div").classes("topbar-title-wrap"):
                        topbar_kicker = ui.label("Workspace").classes("topbar-kicker")
                        topbar_title = ui.label("Chat").classes("topbar-title")

                with ui.element("div").classes("topbar-right"):
                    # Search trigger — only place the palette is opened from the chrome.
                    command_button = ui.element("button")
                    command_button.classes("command-trigger")
                    command_button.props(
                        'type=button aria-label="Search or jump to a panel"'
                    )
                    command_button.on("click", lambda: open_palette())
                    with command_button:
                        ui.icon("search")
                        ui.label("Search or jump to…")
                        with ui.element("kbd"):
                            ui.label("Ctrl K")

                    with ui.element("span").classes("provider-pill") as provider_pill:
                        provider_dot = ui.element("span").classes("status-dot")
                        ui.icon("cloud_queue").style(
                            "font-size:14px;color:var(--text-faint)"
                        )
                        provider_label = ui.label("Finding provider…")

                    # Global refresh — the only Refresh control in the product.
                    refresh_action = REGISTRY.get("util.refresh")
                    icon_button(
                        refresh_action.icon if refresh_action else "refresh",
                        on_click=lambda: refresh_current(),
                        tooltip=(
                            refresh_action.detail
                            if refresh_action
                            else "Refresh this workspace"
                        ),
                        aria_label=(
                            refresh_action.label if refresh_action else "Refresh"
                        ),
                    )

            with ui.element("div").classes("app-scroll"):
                with ui.element("div").classes("page-wrap"):
                    with ui.element("div").classes("sr-only-tabs"):
                        with ui.tabs() as tabs:
                            for label in PANEL_LABELS:
                                tab = ui.tab(label)
                                tab_objects.append(tab)
                                tab_by_label[label] = tab

                    with ui.tab_panels(
                        tabs, value=tab_by_label[initial_label]
                    ).classes("app-tab-panels"):
                        with ui.tab_panel(tab_objects[0]):
                            chat = ChatPanel(HOST, PLOTS)
                        with ui.tab_panel(tab_objects[1]):
                            library = LibraryPanel(HOST)
                        with ui.tab_panel(tab_objects[2]):
                            quiz = QuizPanel(HOST)
                        with ui.tab_panel(tab_objects[3]):
                            plan = PlanPanel(HOST)
                        with ui.tab_panel(tab_objects[4]):
                            profile = ProfilePanel(HOST)
                        with ui.tab_panel(tab_objects[5]):
                            ops = OpsPanel(HOST)

    # ---------------------------------------------------------------- behavior

    async def toggle_sidebar() -> None:
        await ui.run_javascript(
            """
            (() => {
              if (window.innerWidth <= 760) {
                document.body.classList.toggle('mobile-sidebar-open');
              } else {
                document.querySelector('.app-root')?.classList.toggle('sidebar-collapsed');
              }
            })()
            """,
            timeout=2.0,
        )

    def close_mobile_sidebar() -> None:
        ui.run_javascript(
            "document.body.classList.remove('mobile-sidebar-open')", timeout=1.0
        )

    scrim.on("click", lambda _event: close_mobile_sidebar())

    def toggle_theme() -> None:
        dark.toggle()
        theme_button.props(f"icon={'light_mode' if dark.value else 'dark_mode'}")
        ui.run_javascript(
            f"localStorage.setItem('agentic-theme', "
            f"'{'dark' if dark.value else 'light'}')",
            timeout=1.0,
        )

    def sync_navigation(label: str) -> None:
        if label == "Chat":
            app_root.classes(add="panel-chat")
            app_root.classes(add="sidebar-collapsed")
        else:
            app_root.classes(remove="panel-chat")
            app_root.classes(remove="sidebar-collapsed")
        for name, button in nav_buttons.items():
            if name == label:
                button.classes(add="active").props("aria-current=page")
            else:
                button.classes(remove="active").props(remove="aria-current=page")
        kicker, title = PAGE_META.get(label, ("Workspace", label))
        topbar_kicker.set_text(kicker)
        topbar_title.set_text(title)

    async def select_panel(label: str) -> None:
        tab = tab_by_label.get(label)
        if tab is None:
            return
        if tab == tabs.value:
            await tab_changed(tab)
        else:
            tabs.set_value(tab)
        close_mobile_sidebar()

    async def quick_action(label: str) -> None:
        await select_panel(label)
        if label == "Chat":
            ui.timer(0.05, chat.focus, once=True)

    async def change_mode(mode: str) -> None:
        await chat.change_mode(mode)

    async def refresh_current() -> None:
        await tab_changed(tabs.value)
        await refresh_status()

    async def refresh_status() -> None:
        try:
            snapshot = await HOST.call("banner_snapshot")
        except Exception:  # noqa: BLE001
            provider_label.set_text("Backend offline")
            provider_dot.classes(add="is-muted", remove="is-warning")
            return
        provider = snapshot.get("provider")
        model = snapshot.get("model")
        if provider:
            provider_label.set_text(f"{provider} · free")
            provider_pill.props(
                f'title="{provider} · {model or "model auto"}" '
                f'aria-label="Active provider {provider}"'
            )
            provider_dot.classes(remove="is-muted", add="is-live")
        else:
            provider_label.set_text("No provider")
            provider_pill.props(
                'title="Add a free API key in System → Provider keys" '
                'aria-label="No provider configured"'
            )
            provider_dot.classes(add="is-muted", remove="is-warning")
        chat.set_library_context(
            int(snapshot.get("documents") or 0), int(snapshot.get("chunks") or 0)
        )

    async def tab_changed(value) -> None:
        name = getattr(value, "name", "") or str(value)
        label = next(
            (t for t in PANEL_LABELS if t.lower() == name.lower()),
            "Chat",
        )
        sync_navigation(label)
        ui.run_javascript(
            f"history.replaceState(null, '', '?panel={label}')"
        )
        try:
            handler = panel_refresh.get(label)
            if handler is not None:
                result = handler()
                if inspect.isawaitable(result):
                    await result
        except Exception as exc:  # noqa: BLE001 - stale panel must not block nav
            ui.notify(f"Could not refresh {label}: {exc}", type="warning")

    # --------------------------------------------------------- action binding
    # Declarations live in web.actions; *handlers* stay page-local so multiple
    # windows never overwrite each other's closures.
    handlers: dict[str, Handler] = {}
    panel_refresh: dict[str, object] = {}

    def run_action(action_id: str) -> object:
        handler = handlers.get(action_id)
        if handler is None:
            raise KeyError(f"unbound action: {action_id}")
        return handler()

    async def run_action_async(action_id: str) -> object:
        result = run_action(action_id)
        if inspect.isawaitable(result):
            return await result  # type: ignore[misc]
        return result

    # --------------------------------------------------------- command palette
    command_groups: list[tuple[ui.element, list[tuple[ui.element, str]]]] = []

    def select_first_command() -> None:
        ui.run_javascript(PALETTE_SELECT_FIRST_JS, timeout=1.0)

    def open_palette() -> None:
        command_input.value = ""
        filter_commands("")
        palette.open()
        ui.timer(0.08, lambda: command_input.run_method("focus"), once=True)
        ui.timer(0.12, select_first_command, once=True)

    handlers.update(
        {
            "util.command": open_palette,
            "util.refresh": refresh_current,
            "util.theme": toggle_theme,
            "util.focus_composer": lambda: quick_action("Chat"),
            "util.clear_chat": chat.clear,
        }
    )
    for action in NAV:
        label = action.label.removeprefix("Open ")
        handlers[action.id] = lambda label=label: quick_action(label)
    for mode in MODE_META:
        handlers[f"mode.{mode}"] = lambda mode=mode: change_mode(mode)

    # Panel refresh dispatch — each panel registers exactly once.
    panel_refresh.update(
        {
            "Library": library.refresh,
            "Quiz": quiz.refresh,
            "Plan": plan.refresh,
            "Progress": profile.refresh,
            "System": ops.refresh,
        }
    )

    def filter_commands(query: str) -> None:
        needle = (query or "").strip().lower()
        for group_label, rows in command_groups:
            matches = 0
            for row, haystack in rows:
                visible = not needle or needle in haystack
                row.set_visibility(visible)
                matches += int(visible)
            group_label.set_visibility(matches > 0)
        ui.timer(0.05, select_first_command, once=True)

    def command_row(action: Action, rows: list[tuple[ui.element, str]]) -> None:
        async def handler(_event) -> None:
            palette.close()
            try:
                await run_action_async(action.id)
            except Exception as exc:  # noqa: BLE001
                ui.notify(f"Command failed: {exc}", type="negative")

        row = ui.element("button")
        row.classes("command-item")
        row.props(f'type=button aria-label="{action.label}"')
        row.on("click", handler)
        with row:
            with ui.element("span").classes("command-item__icon"):
                ui.icon(action.icon)
            with ui.element("span").classes("command-item__label"):
                with ui.element("div"):
                    ui.label(action.label)
                if action.detail:
                    ui.label(action.detail).classes("helper-text")
            if action.shortcut:
                with ui.element("kbd"):
                    ui.label(action.shortcut)
        rows.append(
            (row, f"{action.label} {action.detail} {action.group}".lower())
        )

    with ui.dialog().props("position=top") as palette, ui.card().classes(
        "command-card"
    ):
        with ui.element("div").classes("command-head"):
            ui.icon("search")
            command_input = (
                ui.input(placeholder="Search panels, modes and actions…")
                .props("borderless dense autofocus")
                .classes("w-full command-search")
            )
            with ui.element("kbd").style("flex:0 0 auto"):
                ui.label("Esc")
        with ui.element("div").classes("command-body"):
            current_group = ""
            rows: list[tuple[ui.element, str]] = []
            group_label = None
            for action in REGISTRY.palette_actions():
                if action.group != current_group:
                    current_group = action.group
                    group_label = ui.label(current_group).classes("command-group")
                    rows = []
                    command_groups.append((group_label, rows))
                command_row(action, rows)
        with ui.element("div").classes("command-footer"):
            with ui.element("span"):
                ui.icon("keyboard")
                ui.label("Navigate")
            with ui.element("span"):
                ui.label("↑ ↓ to move · Enter to run · Esc to close")

    command_input.on_value_change(lambda event: filter_commands(event.value))
    command_input.on(
        "keydown",
        js_handler=PALETTE_KEYDOWN_JS,
    )

    # ------------------------------------------------------------- shortcuts

    async def on_key(event) -> None:
        if not event.action.keydown:
            return
        key_name = (event.key.name or "").lower()
        mods = event.modifiers
        modified = bool(
            getattr(mods, "ctrl", False) or getattr(mods, "meta", False)
        )
        if not modified:
            if key_name == "escape":
                close_mobile_sidebar()
            return
        if key_name == "k":
            open_palette()
            return
        if key_name in {"1", "2", "3", "4", "5", "6"}:
            await select_panel(PANEL_LABELS[int(key_name) - 1])
            return
        by_name = {label.lower(): label for label in PANEL_LABELS}
        if key_name in by_name:
            await select_panel(by_name[key_name])

    tabs.on_value_change(lambda event: tab_changed(event.value))
    ui.keyboard(on_key=on_key, ignore=[])
    theme_button.on("click", toggle_theme)

    for label, button in nav_buttons.items():
        async def nav_handler(_event, panel=label) -> None:
            await select_panel(panel)

        button.on("click", nav_handler)

    sync_navigation(initial_label)
    chat.set_mode(mode_at_open)
    await chat.restore()
    await library.refresh()
    await quiz.refresh()
    await plan.refresh()
    await profile.refresh()
    await ops.refresh()
    await refresh_status()
    ui.timer(5.0, refresh_status)


def _native_window_available() -> bool:
    """Probe whether the native window stack starts on this machine."""
    probe = (
        "import webview.platforms.winforms"
        if sys.platform == "win32"
        else "from webview.guilib import initialize; initialize()"
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True, text=True, timeout=60, check=False,
        )
    except Exception as exc:  # noqa: BLE001
        detail = str(exc) or type(exc).__name__
    else:
        if result.returncode == 0:
            return True
        lines = [line for line in result.stderr.splitlines() if line]
        detail = lines[-1] if lines else f"exit code {result.returncode}"
    print(
        f"Native window unavailable ({detail}); "
        "opening the UI in the default browser instead. "
        "Set AGENTIC_WEB_BROWSER=1 to choose this path explicitly."
    )
    return False


def main() -> None:
    native = os.environ.get("AGENTIC_WEB_BROWSER", "").strip().lower() not in (
        "1", "true", "yes", "on",
    )
    if native and not _native_window_available():
        native = False
    ui.run(
        native=native,
        host="127.0.0.1",
        port=int(os.environ.get("AGENTIC_WEB_PORT", "8080")),
        title="Agentic AI",
        favicon="⚡",
        reload=False,
        show=os.environ.get("AGENTIC_WEB_NO_SHOW", "") == "",
        dark=None,
        language="en-US",
        # ``window_size`` switches NiceGUI back into native mode, so it may
        # only be passed when a native window is actually wanted.
        **({"window_size": (1360, 900)} if native else {}),
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
