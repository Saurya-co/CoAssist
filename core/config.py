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
    # Largest request (prompt + tool schemas) we will hand this provider.
    # HTTP 413 otherwise, e.g. Groq's 7000-token ITPM ceiling rejects an
    # 11768-token request outright. None = no client-side cap.
    max_input_tokens: int | None = None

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
class GitHubCfg:
    """github_tool limits — the REST API is free, but the knobs live in config."""

    base_url: str = "https://api.github.com"
    env_key: str = "GITHUB_TOKEN"
    timeout: float = 15.0
    per_page: int = 10
    max_results: int = 20


@dataclass
class WebCfg:
    enabled: bool = True
    # Search backends, tried in order; keyless first, keyed free tiers activate
    # when the env key is present.
    backends: list[str] = field(
        default_factory=lambda: ["ddgs", "searxng", "brave", "tavily"]
    )
    searxng_instances: list[str] = field(
        default_factory=lambda: [
            "https://search.inetol.net",
            "https://searx.tiekoetter.com",
        ]
    )
    max_results: int = 8
    fetch_max_chars: int = 6000
    timeout: float = 15.0
    cache_ttl_hours: float = 6.0
    contact_email: str = ""  # polite-pool mailto for OpenAlex/Crossref
    brave_env_key: str = "BRAVE_SEARCH_API_KEY"
    tavily_env_key: str = "TAVILY_API_KEY"


@dataclass
class McpServerCfg:
    name: str
    command: str | None = None  # stdio transport
    args: list[str] = field(default_factory=list)
    env: dict = field(default_factory=dict)
    url: str | None = None  # streamable-HTTP transport
    enabled: bool = True


@dataclass
class McpCfg:
    servers: list[McpServerCfg] = field(default_factory=list)
    connect_timeout: float = 30.0
    call_timeout: float = 30.0


@dataclass
class StudyCfg:
    db_path: Path = PROJECT_ROOT / "data" / "study.db"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_fallback: str = "hashing"  # used if the model cannot be loaded
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = 4
    candidate_k: int = 12
    batch_size: int = 64
    min_chars_per_page: int = 40
    max_chunks_per_doc: int = 10000


@dataclass
class AppConfig:
    allow_paid: bool
    step_budget: int
    request_timeout: float
    ui_timeout: float
    scheduler_order: list[str]
    providers: dict[str, ProviderConfig]
    workspace: Path
    history_window: int
    scheduler_cfg: SchedulerCfg
    cache_cfg: CacheCfg
    study_cfg: StudyCfg
    web_cfg: WebCfg
    mcp_cfg: McpCfg
    github_cfg: GitHubCfg = field(default_factory=GitHubCfg)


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
            max_input_tokens=(
                int(p["max_input_tokens"]) if p.get("max_input_tokens") else None
            ),
        )

    order = raw.get("scheduler", {}).get("order", list(providers))
    agent = raw.get("agent", {})
    sched_raw = raw.get("scheduler", {})
    cache_raw = raw.get("cache", {})
    web_raw = raw.get("web", {})
    mcp_raw = raw.get("mcp", {})
    study_raw = raw.get("study", {})
    gh_raw = raw.get("github", {})
    study_db = Path(str(study_raw.get("db", "data/study.db")))
    if not study_db.is_absolute():
        study_db = PROJECT_ROOT / study_db
    return AppConfig(
        allow_paid=bool(app.get("allow_paid", False)),
        step_budget=int(app.get("step_budget", 8)),
        request_timeout=float(app.get("request_timeout", 120)),
        ui_timeout=float(
            app.get("ui_timeout", max(600.0, float(app.get("request_timeout", 120)) * 5))
        ),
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
        study_cfg=StudyCfg(
            db_path=study_db,
            embedding_model=str(
                study_raw.get(
                    "embedding_model", "sentence-transformers/all-MiniLM-L6-v2"
                )
            ),
            embedding_fallback=str(study_raw.get("embedding_fallback", "hashing")),
            chunk_size=int(study_raw.get("chunk_size", 900)),
            chunk_overlap=int(study_raw.get("chunk_overlap", 150)),
            top_k=int(study_raw.get("top_k", 4)),
            candidate_k=int(study_raw.get("candidate_k", 12)),
            batch_size=int(study_raw.get("batch_size", 64)),
            min_chars_per_page=int(study_raw.get("min_chars_per_page", 40)),
            max_chunks_per_doc=int(study_raw.get("max_chunks_per_doc", 10000)),
        ),
        web_cfg=WebCfg(
            enabled=bool(web_raw.get("enabled", True)),
            backends=list(
                web_raw.get("backends", ["ddgs", "searxng", "brave", "tavily"])
            ),
            searxng_instances=list(web_raw.get("searxng_instances", [])),
            max_results=int(web_raw.get("max_results", 8)),
            fetch_max_chars=int(web_raw.get("fetch_max_chars", 6000)),
            timeout=float(web_raw.get("timeout", 15)),
            cache_ttl_hours=float(web_raw.get("cache_ttl_hours", 6)),
            contact_email=str(web_raw.get("contact_email", "")),
            brave_env_key=str(web_raw.get("brave_env_key", "BRAVE_SEARCH_API_KEY")),
            tavily_env_key=str(web_raw.get("tavily_env_key", "TAVILY_API_KEY")),
        ),
        mcp_cfg=McpCfg(
            servers=[
                McpServerCfg(
                    name=str(s["name"]),
                    command=s.get("command"),
                    args=list(s.get("args", [])),
                    env=dict(s.get("env", {})),
                    url=s.get("url"),
                    enabled=bool(s.get("enabled", True)),
                )
                for s in mcp_raw.get("servers", [])
            ],
            connect_timeout=float(mcp_raw.get("connect_timeout", 10)),
            call_timeout=float(mcp_raw.get("call_timeout", 30)),
        ),
        github_cfg=GitHubCfg(
            base_url=str(gh_raw.get("base_url", "https://api.github.com")).rstrip("/"),
            env_key=str(gh_raw.get("env_key", "GITHUB_TOKEN")),
            timeout=float(gh_raw.get("timeout", 15)),
            per_page=int(gh_raw.get("per_page", 10)),
            max_results=int(gh_raw.get("max_results", 20)),
        ),
    )
