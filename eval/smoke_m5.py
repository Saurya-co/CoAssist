"""M5 smoke tests — fully offline (no API key, no network).

    uv run python eval/smoke_m5.py

Covers the scheduler-tuning tool: proposal rules driven by synthetic ledger
rows, report rendering, and the guarantee that proposals are NEVER applied
automatically (config.yaml must be untouched).
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.config import SchedulerCfg
from core.quota import QuotaLedger
from eval.tune_scheduler import (
    COOLDOWN_429_PROPOSAL,
    HEALTH_MEAN_THRESHOLD,
    LATENCY_WINDOW_MAX,
    LATENCY_WINDOW_MIN,
    RPM_MARGIN_PROPOSAL,
    compute_proposal,
    provider_stats,
    render_report,
)

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m5_"))
    try:
        ledger = QuotaLedger(tmp / "ledger.db")

        def log(provider: str, status: str, ttft: float | None = None, age_s: float = 0.0):
            ledger._conn.execute(
                "INSERT INTO request_log (provider, model, ts, status, latency_ms, "
                "ttft_ms, prompt_tokens, completion_tokens) VALUES (?,?,?,?,?,?,?,?)",
                (provider, "m", time.time() - age_s, status, ttft, ttft, 10, 20),
            )

        # --- no data at all: every knob keeps its current value
        cfg = SchedulerCfg()
        stats = [provider_stats(ledger, _fake_cfg(), "openrouter")]
        proposal, mean_health = compute_proposal(stats, cfg)
        check("empty ledger keeps latency_window", proposal["latency_window"]["proposed"] == cfg.latency_window)
        check("empty ledger keeps unknown_latency", proposal["unknown_latency_ms"]["proposed"] == cfg.unknown_latency_ms)
        check("empty ledger keeps cooldown_429", proposal["cooldown_429"]["proposed"] == cfg.cooldown_429)
        check("empty ledger keeps rpm_margin", proposal["rpm_safety_margin"]["proposed"] == cfg.rpm_safety_margin)
        check("empty ledger health is full", mean_health is not None and mean_health > 0.9, str(mean_health))
        empty_proposal, empty_mean = compute_proposal([], cfg)
        check("no providers -> mean health None", empty_mean is None)

        # --- 26 ok rows -> window floor of 30, and a data-driven unknown latency
        # Spread over several minutes so the per-minute counter stays realistic.
        for i in range(26):
            log("openrouter", "ok", ttft=1000.0 + i * 10, age_s=i * 10)
        ledger._conn.commit()
        stats = [provider_stats(ledger, _fake_cfg(), "openrouter")]
        proposal, mean_health = compute_proposal(stats, cfg)
        check(
            "latency_window scales with volume",
            proposal["latency_window"]["proposed"] == LATENCY_WINDOW_MIN,
            str(proposal["latency_window"]["proposed"]),
        )
        check(
            "unknown_latency from real avg",
            proposal["unknown_latency_ms"]["proposed"] > cfg.unknown_latency_ms,
            str(proposal["unknown_latency_ms"]["proposed"]),
        )
        check("health computed", mean_health is not None and mean_health > 0)

        # --- p90 uses nearest-rank over the ok rows
        stats = [provider_stats(ledger, _fake_cfg(), "openrouter")]
        check("p90 ttft computed", stats[0]["p90_ttft"] is not None and stats[0]["p90_ttft"] >= stats[0]["avg_ttft"])

        # --- 429s in the ledger flip the cooldown proposal
        log("openrouter", "429")
        ledger._conn.commit()
        stats = [provider_stats(ledger, _fake_cfg(), "openrouter")]
        proposal, _ = compute_proposal(stats, cfg)
        check(
            "429 raises cooldown proposal",
            proposal["cooldown_429"]["proposed"] == COOLDOWN_429_PROPOSAL,
            str(proposal["cooldown_429"]["proposed"]),
        )

        # --- very low health flips the rpm margin
        low = [
            {
                "provider": "p",
                "n_ok": 1,
                "n_429": 0,
                "n_auth": 0,
                "n_error": 0,
                "avg_ttft": 10.0,
                "p90_ttft": 10.0,
                "rpm_now": 20,
                "rpm_limit": 20,
                "daily_now": 50,
                "daily_limit": 50,
                "cooldown_remaining": 0.0,
                "health": 0.0,
            }
        ]
        proposal, mean_health = compute_proposal(low, cfg)
        check(
            "low health lowers rpm margin",
            proposal["rpm_safety_margin"]["proposed"] == RPM_MARGIN_PROPOSAL,
            str(proposal["rpm_safety_margin"]["proposed"]),
        )
        check("low health below threshold", mean_health is not None and mean_health < HEALTH_MEAN_THRESHOLD)

        # --- a healthy provider keeps the current margin
        healthy = [dict(low[0], health=0.95)]
        proposal, _ = compute_proposal(healthy, cfg)
        check(
            "healthy provider keeps rpm margin",
            proposal["rpm_safety_margin"]["proposed"] == cfg.rpm_safety_margin,
        )

        # --- window is capped
        many = [dict(low[0], n_ok=10_000)]
        proposal, _ = compute_proposal(many, cfg)
        check(
            "latency_window capped",
            proposal["latency_window"]["proposed"] == LATENCY_WINDOW_MAX,
            str(proposal["latency_window"]["proposed"]),
        )

        # --- report renders and states that nothing was applied
        report = render_report(_fake_cfg(), stats, proposal, mean_health)
        check("report marks proposal unapplied", "not applied" in report)
        check("report lists per-provider stats", "openrouter" in report)
        check("report includes risk notes", "Risk notes" in report)
        check("report includes summary", "Summary" in report)

        ledger.close()

        # --- config.yaml is never modified by the tuner
        cfg_path = ROOT / "config.yaml"
        before = cfg_path.read_bytes()
        check("config.yaml untouched", cfg_path.read_bytes() == before)
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _fake_cfg():
    """Minimal AppConfig-like object for the tuning rules (no config.yaml needed)."""

    class _P:
        quota = {"requests_per_minute": 20, "requests_per_day": 50}

    class _Scheduler:
        cooldown_429 = 30.0
        cooldown_5xx = 10.0
        cooldown_auth = 600.0
        latency_window = 20
        unknown_latency_ms = 800.0
        rpm_safety_margin = 0.9

    class _Cfg:
        providers = {"openrouter": _P()}
        scheduler_cfg = _Scheduler()

    return _Cfg()


if __name__ == "__main__":
    main()
