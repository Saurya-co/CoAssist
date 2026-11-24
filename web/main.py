"""NiceGUI desktop workspace for Agentic AI.

The shell is deliberately quiet: a grouped navigation rail, a sticky context
bar, a keyboard command palette and a single focused work surface.  All data
still comes from `app/session.py` through the worker-thread bridge.
"""

from __future__ import annotations

import inspect
import os
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, ui

from app.session import SessionError
from core.config import load_config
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

# Documents produced by ``doc_tool`` live in the workspace; only these
# extensions are exposed for download.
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
    # HTML is meant to be read in the browser; Word/PDF are handed over as
    # downloads (``filename=`` adds ``Content-Disposition: attachment``).
    if target.suffix.lower() in {".html", ".htm"}:
        return FileResponse(target)
    return FileResponse(target, filename=target.name)

# label, icon, shortcut, group
TABS = (
    ("Chat", "forum", "1", "Workspace"),
    ("Library", "menu_book", "2", "Workspace"),
    ("Quiz", "quiz", "3", "Study"),
    ("Plan", "event_note", "4", "Study"),
    ("Progress", "insights", "5", "Study"),
    ("System", "settings", "6", "Manage"),
)

PAGE_META = {
    "Chat": ("Workspace", "Chat with your study copilot"),
    "Library": ("Knowledge base", "Your local study library"),
    "Quiz": ("Study", "Grounded practice and review"),
    "Plan": ("Study", "A schedule that adapts to you"),
    "Progress": ("Insights", "Mastery, weak topics and momentum"),
    "System": ("Manage", "Providers, quotas and tools"),
}


@ui.page("/")
async def index() -> None:
    await HOST.start()
    ui.page_title("Agentic AI · Study workspace")
    ui.add_head_html(f"<style>{APP_CSS}</style>")
    ui.add_body_html(
        '<a class="skip-link" href="#main-content">Skip to workspace</a>'
    )
    dark = ui.dark_mode(value=True)
    banner = await HOST.call("banner_snapshot")
    mode_at_open = banner["mode"]

    requested = (
        ui.context.client.request.query_params.get("panel") or "Chat"
    ).strip().lower()
    initial_label = next(
        (tab[0] for tab in TABS if tab[0].lower() == requested), "Chat"
    )

    nav_buttons: dict[str, ui.element] = {}
    tab_objects: list[ui.tab] = []
    tab_by_label: dict[str, ui.tab] = {}

    with ui.element("div").classes("app-root") as app_root:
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
                    for label, icon, shortcut, group in TABS:
                        if group != current_group:
                            current_group = group
                            ui.label(group).classes("sidebar-label")
                        button = ui.element("button")
                        button.classes("nav-item")
                        button.props(
                            f'type=button aria-label="Open {label}" '
                            f'data-panel="{label}"'
                        )
                        with button:
                            with ui.element("span").classes("nav-item__icon"):
                                ui.icon(icon)
                            ui.label(label).classes("nav-item__label")
                            ui.label(shortcut).classes("nav-item__meta")
                        nav_buttons[label] = button

                with ui.element("div").classes("sidebar-footer"):
                    with ui.element("div").classes("privacy-card"):
                        ui.icon("shield_lock")
                        with ui.element("div").classes("privacy-copy"):
                            ui.label("Local-first").classes("privacy-title")
                            ui.label("PDFs, chats and progress stay here").classes(
                                "privacy-meta"
                            )
                    with ui.element("div").classes("sidebar-settings"):
                        theme_button = icon_button(
                            "light_mode",
                            tooltip="Switch theme",
                            aria_label="Switch colour theme",
                        )
                        icon_button(
                            "terminal",
                            tooltip="Command palette · Ctrl+K",
                            aria_label="Open command palette",
                        ).on("click", lambda: open_palette())

        # --------------------------------------------------------------- main
        with ui.element("main").classes("app-main").props("id=main-content"):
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
                        ui.icon("cloud_queue").style("font-size:14px;color:var(--app-dim)")
                        provider_label = ui.label("Finding provider…")

                    icon_button(
                        "refresh",
                        on_click=lambda: refresh_current(),
                        tooltip="Refresh this workspace",
                        aria_label="Refresh current panel",
                    )

            with ui.element("div").classes("app-scroll"):
                with ui.element("div").classes("page-wrap"):
                    with ui.element("div").classes("sr-only-tabs"):
                        with ui.tabs() as tabs:
                            for label, _icon, _shortcut, _group in TABS:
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

    def toggle_theme() -> None:
        dark.toggle()
        theme_button.props(f"icon={'light_mode' if dark.value else 'dark_mode'}")

    def sync_navigation(label: str) -> None:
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
                f'title="{provider} · {model or "model auto"}" aria-label="Active provider {provider}"'
            )
            provider_dot.classes(remove="is-muted", add="is-warning")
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
            (t[0] for t in TABS if t[0].lower() == name.lower()),
            "Chat",
        )
        sync_navigation(label)
        ui.run_javascript(
            f"history.replaceState(null, '', '?panel={label}')"
        )
        try:
            if label == "Library":
                await library.refresh()
            elif label == "Quiz":
                await quiz.refresh()
            elif label == "Plan":
                await plan.refresh()
            elif label == "Progress":
                await profile.refresh()
            elif label == "System":
                await ops.refresh()
        except Exception as exc:  # noqa: BLE001 - a stale panel must not block navigation
            ui.notify(f"Could not refresh {label}: {exc}", type="warning")

    # --------------------------------------------------------- command palette
    command_rows: list[tuple[ui.element, str]] = []

    def open_palette() -> None:
        command_input.value = ""
        filter_commands("")
        palette.open()
        ui.timer(0.08, lambda: command_input.run_method("focus"), once=True)

    def filter_commands(query: str) -> None:
        needle = (query or "").strip().lower()
        for row, haystack in command_rows:
            row.set_visibility(not needle or needle in haystack)

    def command_row(
        *,
        group,
        label: str,
        detail: str,
        icon: str,
        shortcut: str,
        action,
    ) -> None:
        async def handler(_event) -> None:
            palette.close()
            try:
                result = action()
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:  # noqa: BLE001
                ui.notify(f"Command failed: {exc}", type="negative")

        row = ui.element("button")
        row.classes("command-item")
        row.props(f'type=button aria-label="{label}"')
        row.on("click", handler)
        with row:
            with ui.element("span").classes("command-item__icon"):
                ui.icon(icon)
            with ui.element("span").classes("command-item__label"):
                ui.label(label)
                if detail:
                    ui.label(detail).classes("helper-text")
            if shortcut:
                with ui.element("kbd"):
                    ui.label(shortcut)
        command_rows.append((row, f"{label} {detail} {group}".lower()))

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
            for panel, icon, shortcut, group in TABS:
                command_row(
                    group=group,
                    label=f"Open {panel}",
                    detail=group,
                    icon=icon,
                    shortcut=f"Ctrl {shortcut}",
                    action=lambda p=panel: select_panel(p),
                )
            for mode, meta in MODE_META.items():
                command_row(
                    group="Study mode",
                    label=f"Use {meta['label']} mode",
                    detail=meta["copy"],
                    icon=meta["icon"],
                    shortcut="",
                    action=lambda m=mode: change_mode(m),
                )
            command_row(
                group="Actions",
                label="Focus the composer",
                detail="Jump to Chat and start typing",
                icon="edit",
                shortcut="Ctrl K",
                action=lambda: quick_action("Chat"),
            )
            command_row(
                group="Actions",
                label="Refresh current workspace",
                detail="Re-read local state",
                icon="refresh",
                shortcut="",
                action=refresh_current,
            )
            command_row(
                group="Actions",
                label="Toggle light / dark theme",
                detail="Change the workspace appearance",
                icon="contrast",
                shortcut="",
                action=toggle_theme,
            )
        with ui.element("div").classes("command-footer"):
            with ui.element("span"):
                ui.icon("keyboard")
                ui.label("Navigate")
            with ui.element("span"):
                ui.label("Enter to run · Esc to close")

    command_input.on_value_change(lambda event: filter_commands(event.value))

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
            return
        if key_name == "k":
            open_palette()
            return
        if key_name in {"1", "2", "3", "4", "5", "6"}:
            await select_panel(TABS[int(key_name) - 1][0])
            return
        by_name = {t[0].lower(): t[0] for t in TABS}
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


def main() -> None:
    native = os.environ.get("AGENTIC_WEB_BROWSER", "").strip().lower() not in (
        "1", "true", "yes", "on",
    )
    ui.run(
        native=native,
        host="127.0.0.1",
        port=int(os.environ.get("AGENTIC_WEB_PORT", "8080")),
        window_size=(1360, 900),
        title="Agentic AI",
        favicon="⚡",
        reload=False,
        show=os.environ.get("AGENTIC_WEB_NO_SHOW", "") == "",
        dark=None,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
