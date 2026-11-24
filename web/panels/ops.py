"""System workspace — quota health, cost, keys, models and tools."""

from __future__ import annotations

from nicegui import ui

from app.session import SessionError
from web.bridge import SessionHost
from web.components import (
    MetricCard,
    PageHeader,
    action_button,
    section_heading,
)

STATUS_COLUMNS = [
    {"name": "provider", "label": "Provider", "field": "provider", "align": "left"},
    {"name": "key", "label": "Key", "field": "key", "align": "center"},
    {"name": "rpm", "label": "RPM", "field": "rpm", "align": "center"},
    {"name": "daily", "label": "Today", "field": "daily", "align": "center"},
    {"name": "hdr", "label": "Hdr left", "field": "hdr", "align": "center"},
    {"name": "health", "label": "Health", "field": "health", "align": "center"},
    {"name": "ttft", "label": "Avg TTFT", "field": "ttft", "align": "center"},
    {"name": "cooldown", "label": "Cooldown", "field": "cooldown", "align": "center"},
]

COST_COLUMNS = [
    {"name": "provider", "label": "Provider", "field": "provider", "align": "left"},
    {"name": "ok", "label": "OK", "field": "ok", "align": "right"},
    {"name": "failed", "label": "Failed", "field": "failed", "align": "right"},
    {"name": "prompt", "label": "Tokens in", "field": "prompt", "align": "right"},
    {"name": "completion", "label": "Tokens out", "field": "completion", "align": "right"},
    {"name": "ttft", "label": "Avg TTFT", "field": "ttft", "align": "right"},
]


class OpsPanel:
    """Operational read-outs: everything that is not chat or study."""

    def __init__(self, host: SessionHost) -> None:
        self.host = host
        self.banner: dict = {}
        self._build()

    def _build(self) -> None:
        header = PageHeader(
            "Operations",
            "System",
            "Inspect provider health, the hard $0 guard, model selection and the "
            "tools the agent can call. Everything here is local unless you add a key.",
            icon="settings",
        )
        with header.actions:
            action_button(
                "Refresh all",
                icon="refresh",
                on_click=self.refresh,
                variant="secondary",
            )

        with ui.element("div").classes("metric-grid"):
            self.guard_metric = MetricCard(
                "$0 guard", "ON", "Paid models blocked", icon="shield", tone="green"
            )
            self.provider_metric = MetricCard(
                "Active provider", "—", "Waiting for session", icon="cloud", tone="violet"
            )
            self.tools_metric = MetricCard(
                "Tools", "0", "Typed and validated", icon="handyman", tone="cyan"
            )
            self.cache_metric = MetricCard(
                "Session cache", "0", "API calls avoided", icon="bolt", tone="amber"
            )

        with ui.element("section").classes("surface-card"):
            section_heading(
                "Quota & provider health",
                "The scheduler prefers low-latency, healthy free tiers and fails over automatically.",
            )
            self.guard = ui.label("").classes("helper-text").style("margin-bottom:12px")
            self.table_wrap = ui.element("div").classes("table-shell")
            with self.table_wrap:
                self.status_table = ui.table(
                    columns=STATUS_COLUMNS,
                    rows=[],
                    row_key="provider",
                    pagination=8,
                ).classes("data-table")
            with ui.element("div").style(
                "display:flex;flex-wrap:wrap;gap:8px;margin-top:12px"
            ):
                self.cache_line = ui.label("").classes("chip chip--cyan")
                self.study_line = ui.label("").classes("chip chip--green")

        with ui.element("div").classes("split-grid").style("margin-top:16px"):
            with ui.element("section").classes("surface-card"):
                section_heading(
                    "Efficiency",
                    "Quota, tokens and latency are the currency — not dollars.",
                )
                self.cost_wrap = ui.element("div").classes("table-shell")
                with self.cost_wrap:
                    self.cost_table = ui.table(
                        columns=COST_COLUMNS,
                        rows=[],
                        row_key="provider",
                        pagination=6,
                    ).classes("data-table")
                self.cost_line = ui.label("").classes("helper-text").style(
                    "margin-top:11px"
                )

            with ui.element("section").classes("surface-card"):
                section_heading(
                    "Provider keys",
                    "One free key is enough. Keys are read from .env and never displayed.",
                )
                self.keys_wrap = ui.element("div").classes("stack").style("gap:7px")
                self.model_note = ui.label("").classes("helper-text").style(
                    "margin-top:10px"
                )

        with ui.element("section").classes("surface-card").style("margin-top:16px"):
            section_heading(
                "Model selection",
                "Only free models are accepted while the $0 guard is enabled.",
            )
            with ui.element("div").classes("form-row"):
                self.provider = (
                    ui.select({}, label="Provider")
                    .props("outlined dense")
                    .classes("w-48")
                )
                self.load_models_btn = action_button(
                    "Load free models",
                    icon="cloud_download",
                    on_click=self.load_models,
                    variant="secondary",
                )
                self.switch_btn = (
                    action_button(
                        "Use selected model",
                        icon="check",
                        on_click=self.switch_model,
                    )
                    .set_visibility(False)
                )
            self.models = ui.radio({}, value=None).classes("w-full").style(
                "margin-top:12px"
            )

        with ui.element("section").classes("surface-card").style("margin-top:16px"):
            section_heading(
                "Agent tools",
                "Every call is schema-validated, sandboxed where needed and recorded.",
            )
            self.tools_wrap = ui.element("div").classes("mastery-grid")

    # ------------------------------------------------------------------ data

    async def refresh(self) -> None:
        try:
            snap = await self.host.call("status_snapshot")
        except Exception as exc:  # noqa: BLE001
            self.guard.set_text(f"Status unavailable: {exc}")
            return
        self.banner = await self.host.call("banner_snapshot")

        self.guard_metric.set(
            "ON" if not snap["allow_paid"] else "OFF",
            (
                "Paid models blocked"
                if not snap["allow_paid"]
                else "Paid models are allowed"
            ),
        )
        provider = self.banner.get("provider") or "—"
        self.provider_metric.set(
            provider,
            self.banner.get("model") or "No model selected",
        )
        self.tools_metric.set(
            f"{snap['tools_count']:,}",
            "Typed and validated",
        )

        self.status_table.rows = [
            {
                "provider": row["provider"],
                "key": "✓" if row["configured"] else "missing",
                "rpm": (
                    f"{row['rpm_now']}/{row['rpm_limit']}"
                    if row["rpm_limit"]
                    else str(row["rpm_now"])
                ),
                "daily": (
                    f"{row['daily_now']}/{row['daily_limit']}"
                    if row["daily_limit"]
                    else str(row["daily_now"])
                ),
                "hdr": str(row["remaining_hdr"]) if row["remaining_hdr"] is not None else "—",
                "health": f"{row['health'] * 100:.0f}%",
                "ttft": f"{row['avg_ttft']:.0f} ms" if row["avg_ttft"] else "—",
                "cooldown": f"{row['cooldown']:.0f}s" if row["cooldown"] > 0 else "—",
            }
            for row in snap["rows"]
        ]
        self.status_table.update()
        self.guard.set_text(
            f"$0 guard: {'OFF — paid models allowed' if snap['allow_paid'] else 'ON — paid models blocked'}"
            f"  ·  step budget {snap['step_budget']}"
            f"  ·  history {snap['history_len']} msgs"
            f"  ·  {snap['tools_count']} tools registered"
        )
        cache = snap["cache"]
        lookups = snap["session_lookups"]
        self.cache_metric.set(
            f"{cache['session_hits']:,}",
            f"{lookups:,} cache lookups this session",
        )
        self.cache_line.set_text(
            f"cache {cache['exact_entries']} exact · {cache['semantic_entries']} semantic"
            f" · {cache['session_hits']} hits / {lookups} lookups"
        )
        study = snap["study"]
        self.study_line.set_text(
            f"{study['documents']} docs · {study['chunks']} chunks · "
            f"{'sqlite-vec' if study['vec'] else 'brute-force'} vectors"
        )

        await self._load_cost()
        await self._load_keys()
        await self._load_tools()

    async def _load_cost(self) -> None:
        try:
            snap = await self.host.call("cost_snapshot")
        except Exception as exc:  # noqa: BLE001
            self.cost_line.set_text(f"Cost report unavailable: {exc}")
            return
        self.cost_table.rows = [
            {
                "provider": provider,
                "ok": data["ok"],
                "failed": data["failed"],
                "prompt": data["prompt_tokens"],
                "completion": data["completion_tokens"],
                "ttft": (
                    f"{data['ttft_sum'] / data['ttft_n']:.0f} ms" if data["ttft_n"] else "—"
                ),
            }
            for provider, data in sorted(snap["providers"].items())
        ]
        self.cost_table.update()
        self.cost_wrap.set_visibility(bool(self.cost_table.rows))
        rate = (
            f"{snap['cache_hit_rate']:.0f}%"
            if snap["cache_hit_rate"] is not None
            else "—"
        )
        self.cost_line.set_text(
            f"Cache hit rate {rate} · {snap['api_calls_avoided']} API calls avoided"
            f" · total cost $0.00 — free-tier models only"
        )

    async def _load_keys(self) -> None:
        try:
            keys = await self.host.call("keys_snapshot")
        except Exception as exc:  # noqa: BLE001
            self.keys_wrap.clear()
            self.model_note.set_text(f"Keys unavailable: {exc}")
            return
        self.keys_wrap.clear()
        with self.keys_wrap:
            for row in keys:
                styled_key = row["env_key"].replace("_", " ")
                with ui.element("div").style(
                    "display:flex;align-items:center;gap:9px;padding:8px 9px;"
                    "border:1px solid var(--app-border);border-radius:9px;"
                    "background:var(--app-surface-2)"
                ):
                    with ui.element("span").classes("suggestion-icon"):
                        ui.icon("key")
                    with ui.element("div").style("flex:1;min-width:0"):
                        ui.label(row["provider"].title()).classes("suggestion-title")
                        ui.label(row["env_key"]).classes("helper-text")
                    status = ui.element("span").classes(
                        "chip chip--green" if row["configured"] else "chip chip--amber"
                    )
                    with status:
                        ui.label("Connected" if row["configured"] else "Missing")
                    if not row["configured"]:
                        ui.link("Get key", row["signup_url"]).classes(
                            "helper-text"
                        ).props("target=_blank")

        configured = [row["provider"] for row in keys if row["configured"]]
        current = self.provider.value
        self.provider.options = {name: name for name in configured}
        self.provider.update()
        if current in configured:
            self.provider.value = current
        elif configured:
            self.provider.value = configured[0]
        else:
            self.provider.value = None

    async def _load_tools(self) -> None:
        try:
            tools = await self.host.call("tools_snapshot")
        except Exception:  # noqa: BLE001
            self.tools_wrap.clear()
            return
        self.tools_wrap.clear()
        with self.tools_wrap:
            for tool in tools:
                with ui.element("article").classes("mastery-card"):
                    with ui.element("div").style(
                        "display:flex;align-items:center;gap:8px;margin-bottom:5px"
                    ):
                        with ui.element("span").classes("suggestion-icon"):
                            ui.icon("bolt")
                        ui.label(tool["name"]).classes("suggestion-title")
                    ui.label(tool["description"].split(".")[0] + ".").classes(
                        "helper-text"
                    )

    # --------------------------------------------------------------- actions

    async def load_models(self) -> None:
        provider = self.provider.value
        if not provider:
            ui.notify("No configured provider — add a key to .env", type="warning")
            return
        self.load_models_btn.disable()
        self.model_note.set_text(f"Fetching models from {provider}…")
        try:
            models = await self.host.call("models_for", provider)
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            self.model_note.set_text(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Could not fetch models: {exc}", type="negative")
            self.model_note.set_text(f"Could not fetch models: {exc}")
            return
        finally:
            self.load_models_btn.enable()
        current = (
            self.banner.get("model") if self.banner.get("provider") == provider else None
        )
        self.models.options = {
            model: f"{model}  ← current" if model == current else model for model in models
        }
        self.models.value = current if current in models else None
        self.models.update()
        self.switch_btn.set_visibility(True)
        self.model_note.set_text(
            f"{len(models)} free model(s) for {provider}"
            + (f" · current: {current}" if current else "")
        )

    async def switch_model(self) -> None:
        provider = self.provider.value
        model = self.models.value
        if not provider or not model:
            ui.notify("Pick a provider and load its models first", type="warning")
            return
        try:
            await self.host.call("set_model", provider, str(model))
        except SessionError as exc:
            ui.notify(str(exc), type="negative")
            return
        except Exception as exc:  # noqa: BLE001
            ui.notify(f"Could not switch model: {exc}", type="negative")
            return
        ui.notify(f"Switched {provider} → {model}", type="positive")
        self.banner = await self.host.call("banner_snapshot")
        self.model_note.set_text(f"Active: {provider} · {model}")
        self.provider_metric.set(provider, model)
