"""M0 smoke tests — runnable without any API key.

    uv run python eval/smoke_m0.py

Checks: config load, adapter construction, no-key graceful paths,
$0 guard, and the live OpenRouter :free model list (network).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import load_config
from core.providers import AuthError, ProviderError, build_providers
from core.quota import QuotaLedger
from core.scheduler import Scheduler

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


def main() -> None:
    config = load_config()
    check("config loads", len(config.providers) == 3, f"{list(config.providers)}")
    check("$0 guard default off-switch absent", config.allow_paid is False)

    providers = build_providers(config)
    check("adapters built", set(providers) == {"openrouter", "groq", "gemini"})

    import tempfile

    ledger = QuotaLedger(Path(tempfile.mkdtemp(prefix="agentic_m0_")) / "l.db")
    scheduler = Scheduler(
        providers,
        config.scheduler_order,
        ledger,
        config.scheduler_cfg,
        provider_cfgs=config.providers,
    )
    configured = scheduler.configured() if hasattr(scheduler, "configured") else [
        p for p in providers.values() if p.configured()
    ]
    print(f"info  configured providers: {[p.name for p in configured] or 'none'}")
    if not configured:
        check("no-key pick() is None", scheduler.pick() is None)

    # $0 guard fires before any network call
    orouter = providers["openrouter"]
    try:
        orouter._check_model("openai/gpt-4o")
        check("$0 guard blocks paid model", False)
    except ProviderError:
        check("$0 guard blocks paid model", True)
    orouter._check_model("google/gemma-4-31b-it:free")
    check("$0 guard allows :free model", True)

    # No-key streaming fails with a typed, friendly error
    if not orouter.configured():
        try:
            next(orouter.stream_chat([]))
            check("no-key raises AuthError", False)
        except AuthError as exc:
            check("no-key raises AuthError", True, str(exc)[:60])

    # Live public model list (no key required)
    models = orouter.list_models()
    check(
        "live OpenRouter :free list",
        len(models) > 0 and all(m.endswith(":free") for m in models),
        f"{len(models)} free models",
    )
    check(
        "config default model still free-listed",
        orouter.cfg.default_model in models,
        orouter.cfg.default_model,
    )

    for p in providers.values():
        p.close()
    print(f"\nALL {PASS} CHECKS PASSED")


if __name__ == "__main__":
    main()
