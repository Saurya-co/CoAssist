"""Configuration loading: config.yaml + .env -> typed dataclasses.

Keys only ever enter via environment variables (loaded from .env by python-dotenv).
They are never stored in config.yaml and never logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class ProviderConfig:
    name: str
    enabled: bool
    base_url: str
    env_key: str
    signup_url: str
    default_model: str
    models: list[str] = field(default_factory=list)
    quota: dict = field(default_factory=dict)
    tier: int = 2  # 1 = fast/cheap (preferred), 2 = stronger
    capabilities: list[str] = field(default_factory=lambda: ["tools"])
    escalation_model: str | None = None

    @property
    def api_key(self) -> str | None:
        value = os.environ.get(self.env_key, "").strip()
        return value or None


@dataclass
class SchedulerCfg:
    cooldown_429: float = 30.0
    cooldown_5xx: float = 10.0
    cooldown_auth: float = 600.0
    latency_window: int = 20
    unknown_latency_ms: float = 800.0
    rpm_safety_margin: float = 0.9


@dataclass
class CacheCfg:
    exact: bool = True
    semantic: bool = True
    threshold: float = 0.75
    max_entries: int = 2000


@dataclass
class AppConfig:
    allow_paid: bool
    step_budget: int
    request_timeout: float
    scheduler_order: list[str]
    providers: dict[str, ProviderConfig]
    workspace: Path
    history_window: int
    scheduler_cfg: SchedulerCfg
    cache_cfg: CacheCfg


def load_config(path: Path | None = None) -> AppConfig:
    """Load .env (if present) and config.yaml into an AppConfig."""
    load_dotenv(PROJECT_ROOT / ".env")
    config_path = path or PROJECT_ROOT / "config.yaml"
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))

    app = raw.get("app", {})
    providers: dict[str, ProviderConfig] = {}
    for name, p in raw.get("providers", {}).items():
        providers[name] = ProviderConfig(
            name=name,
            enabled=bool(p.get("enabled", True)),
            base_url=p["base_url"].rstrip("/"),
            env_key=p["env_key"],
            signup_url=p.get("signup_url", ""),
            default_model=p["default_model"],
            models=list(p.get("models", [])),
            quota=dict(p.get("quota", {})),
            tier=int(p.get("tier", 2)),
            capabilities=list(p.get("capabilities", ["tools"])),
            escalation_model=p.get("escalation_model"),
        )

    order = raw.get("scheduler", {}).get("order", list(providers))
    agent = raw.get("agent", {})
    sched_raw = raw.get("scheduler", {})
    cache_raw = raw.get("cache", {})
    return AppConfig(
        allow_paid=bool(app.get("allow_paid", False)),
        step_budget=int(app.get("step_budget", 8)),
        request_timeout=float(app.get("request_timeout", 120)),
        scheduler_order=[n for n in order if n in providers],
        providers=providers,
        workspace=PROJECT_ROOT / str(agent.get("workspace", "workspace")),
        history_window=int(agent.get("history_window", 16)),
        scheduler_cfg=SchedulerCfg(
            cooldown_429=float(sched_raw.get("cooldown_429", 30)),
            cooldown_5xx=float(sched_raw.get("cooldown_5xx", 10)),
            cooldown_auth=float(sched_raw.get("cooldown_auth", 600)),
            latency_window=int(sched_raw.get("latency_window", 20)),
            unknown_latency_ms=float(sched_raw.get("unknown_latency_ms", 800)),
            rpm_safety_margin=float(sched_raw.get("rpm_safety_margin", 0.9)),
        ),
        cache_cfg=CacheCfg(
            exact=bool(cache_raw.get("exact", True)),
            semantic=bool(cache_raw.get("semantic", True)),
            threshold=float(cache_raw.get("threshold", 0.75)),
            max_entries=int(cache_raw.get("max_entries", 2000)),
        ),
    )
