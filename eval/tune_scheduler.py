"""M5b — scheduler tuning from real quota/latency data.

Reads the quota ledger (data/ledger.db) + config.yaml, aggregates per-provider
stats from the real request log, and proposes tuned values for the scheduler
block of config.yaml.

Proposals are NEVER applied automatically: they are written to
eval/tuning_proposal.json with "applied": false and reviewed by a human.

CLI:
    uv run python eval/tune_scheduler.py

Writes:
    eval/tuning_report.md      — current scheduler config, per-provider stats,
                                 proposed values + rationale + risk notes
    eval/tuning_proposal.json  — {"scheduler": {...}, "applied": false}
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Legacy Windows consoles default to cp1252 and mangle the em dashes used in
# the report (the file itself is always written as UTF-8).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

from core.config import AppConfig, SchedulerCfg, load_config
from core.quota import QuotaLedger

STATE_DIR = ROOT / "data"
REPORT_PATH = ROOT / "eval" / "tuning_report.md"
PROPOSAL_PATH = ROOT / "eval" / "tuning_proposal.json"

# Proposal rules (M5b spec):
LATENCY_WINDOW_MIN = 30
LATENCY_WINDOW_MAX = 365
COOLDOWN_429_PROPOSAL = 60.0
HEALTH_MEAN_THRESHOLD = 0.3
RPM_MARGIN_PROPOSAL = 0.8


# ------------------------------------------------------------------ stats

def _status_count(ledger: QuotaLedger, provider: str, status: str) -> int:
    """Raw SQL on request_log."""
    row = ledger._conn.execute(
        "SELECT COUNT(*) FROM request_log WHERE provider=? AND status=?",
        (provider, status),
    ).fetchone()
    return int(row[0])


def _p90_ttft(ledger: QuotaLedger, provider: str) -> float | None:
    """Raw SQL on request_log: nearest-rank 90th percentile of ok TTFTs."""
    rows = ledger._conn.execute(
        "SELECT ttft_ms FROM request_log WHERE provider=? AND status='ok'"
        " AND ttft_ms IS NOT NULL ORDER BY ttft_ms",
        (provider,),
    ).fetchall()
    vals = sorted(r[0] for r in rows)
    if not vals:
        return None
    rank = max(1, min(len(vals), math.ceil(0.9 * len(vals))))
    return float(vals[rank - 1])


def provider_stats(ledger: QuotaLedger, cfg: AppConfig, name: str) -> dict:
    pcfg = cfg.providers.get(name)
    quota = pcfg.quota if pcfg else {}
    n_ok = _status_count(ledger, name, "ok")
    return {
        "provider": name,
        "n_ok": n_ok,
        "n_429": _status_count(ledger, name, "429"),
        "n_auth": _status_count(ledger, name, "auth"),
        "n_error": _status_count(ledger, name, "error"),
        "avg_ttft": ledger.avg_ttft(name, window=n_ok or 365),
        "p90_ttft": _p90_ttft(ledger, name),
        "rpm_now": ledger.rpm(name),
        "rpm_limit": quota.get("requests_per_minute"),
        "daily_now": ledger.daily(name),
        "daily_limit": quota.get("requests_per_day"),
        "cooldown_remaining": ledger.cooldown_remaining(name),
        "health": ledger.quota_health(
            name,
            quota.get("requests_per_minute"),
            quota.get("requests_per_day"),
            margin=cfg.scheduler_cfg.rpm_safety_margin,
        ),
    }


def provider_names(cfg: AppConfig, ledger: QuotaLedger) -> list[str]:
    """Configured providers, plus any provider that has ledger rows."""
    names = list(cfg.providers)
    seen = set(names)
    for row in ledger._conn.execute("SELECT DISTINCT provider FROM request_log"):
        if row[0] not in seen:
            seen.add(row[0])
            names.append(row[0])
    return names


# ------------------------------------------------------------------ tuning

def compute_proposal(
    stats: list[dict], cfg: SchedulerCfg
) -> tuple[dict, float | None]:
    """Proposed scheduler values + per-key rationale. Never applies them."""
    cur = cfg

    # latency_window: scale with the busiest provider's ok volume (floor 30).
    n_ok_max = max((s["n_ok"] for s in stats), default=0)
    if n_ok_max > 0:
        prop_lw = min(LATENCY_WINDOW_MAX, max(LATENCY_WINDOW_MIN, n_ok_max))
        rat_lw = (
            f"max n_ok across providers = {n_ok_max} -> min(365, max(30, {n_ok_max}))"
            f" = {prop_lw}. Covers recent ok calls while staying reactive"
            f" (floor 30, cap 365)."
        )
    else:
        prop_lw = cur.latency_window
        rat_lw = "no provider has ok rows yet -> keep current."

    # unknown_latency_ms: p50 of avg_ttft across providers with ok rows.
    avgs = [
        s["avg_ttft"]
        for s in stats
        if s["n_ok"] > 0 and s["avg_ttft"] is not None
    ]
    if avgs:
        prop_u = round(statistics.median(avgs), 1)
        rat_u = (
            f"p50 of avg_ttft across providers with ok rows = {prop_u:.1f}"
            f" (per-provider avg_ttft: {[round(a, 1) for a in sorted(avgs)]})."
            " Replaces the optimistic default so rarely-used providers rank by real latency."
        )
    else:
        prop_u = cur.unknown_latency_ms
        rat_u = "no provider has ok rows -> keep current."

    # cooldown_429: 60 s when real 429s happened (no retry-after data).
    if any(s["n_429"] > 0 for s in stats):
        prop_c = COOLDOWN_429_PROPOSAL
        rat_c = (
            "n_429 > 0 and no retry-after data recorded -> propose"
            f" {COOLDOWN_429_PROPOSAL:.0f} s while providers are observed throttling."
        )
    else:
        prop_c = cur.cooldown_429
        rat_c = "no 429s in the ledger -> keep current."

    # rpm_safety_margin: 0.8 when mean health is very low.
    healths = [s["health"] for s in stats]
    mean_health = statistics.fmean(healths) if healths else None
    if mean_health is not None and mean_health < HEALTH_MEAN_THRESHOLD:
        prop_m = RPM_MARGIN_PROPOSAL
        rat_m = (
            f"mean health = {mean_health:.3f} < {HEALTH_MEAN_THRESHOLD} -> propose"
            f" {RPM_MARGIN_PROPOSAL:.2f} so low-health providers rank higher."
        )
    elif mean_health is not None:
        prop_m = cur.rpm_safety_margin
        rat_m = f"mean health = {mean_health:.3f} >= {HEALTH_MEAN_THRESHOLD} -> keep current."
    else:
        prop_m = cur.rpm_safety_margin
        rat_m = "no providers with stats -> keep current."

    proposal = {
        "latency_window": {"current": cur.latency_window, "proposed": prop_lw, "rationale": rat_lw},
        "unknown_latency_ms": {"current": cur.unknown_latency_ms, "proposed": prop_u, "rationale": rat_u},
        "cooldown_429": {"current": cur.cooldown_429, "proposed": prop_c, "rationale": rat_c},
        "rpm_safety_margin": {"current": cur.rpm_safety_margin, "proposed": prop_m, "rationale": rat_m},
    }
    return proposal, mean_health


# ------------------------------------------------------------------ report

def _fmt(v, nd: int = 1) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def render_report(
    cfg: AppConfig, stats: list[dict], proposal: dict, mean_health: float | None
) -> str:
    cur = cfg.scheduler_cfg
    lines: list[str] = []
    add = lines.append

    add("# Scheduler tuning report (M5b)")
    add("")
    add(f"Generated: {datetime.now():%Y-%m-%d %H:%M:%S} (local)")
    add("")
    add("**Proposal state: not applied** (`applied: false`) — config.yaml is unchanged.")
    add("")

    # --- current scheduler config
    add("## Current scheduler config (config.yaml)")
    add("")
    add("| Key | Value |")
    add("|---|---:|")
    for k in (
        "cooldown_429",
        "cooldown_5xx",
        "cooldown_auth",
        "latency_window",
        "unknown_latency_ms",
        "rpm_safety_margin",
    ):
        add(f"| {k} | {_fmt(getattr(cur, k))} |")
    add("")

    # --- per-provider stats
    add("## Per-provider stats (quota ledger `data/ledger.db`; raw SQL on request_log)")
    add("")
    cols = [
        "Provider", "n_ok", "n_429", "n_auth", "n_error", "avg_ttft_ms",
        "p90_ttft_ms", "rpm_now", "rpm_limit", "daily_now", "daily_limit",
        "cooldown_remaining_s", "health",
    ]
    add("| " + " | ".join(cols) + " |")
    add("|" + "|".join(["---"] * len(cols)) + "|")
    for s in stats:
        row = [
            s["provider"],
            _fmt(s["n_ok"]), _fmt(s["n_429"]), _fmt(s["n_auth"]), _fmt(s["n_error"]),
            _fmt(s["avg_ttft"]), _fmt(s["p90_ttft"]),
            _fmt(s["rpm_now"]), _fmt(s["rpm_limit"]),
            _fmt(s["daily_now"]), _fmt(s["daily_limit"]),
            _fmt(s["cooldown_remaining"]), _fmt(s["health"], 3),
        ]
        add("| " + " | ".join(row) + " |")
    if mean_health is not None:
        add("")
        add(f"Mean provider health: {mean_health:.3f}")
    add("")

    # --- proposed values
    add("## Proposed values")
    add("")
    add("| Key | Current | Proposed | Changed | Rationale |")
    add("|---|---:|---:|:---|---|")
    for key, p in proposal.items():
        changed = "yes" if p["proposed"] != p["current"] else "no"
        add(
            f"| {key} | {_fmt(p['current'])} | {_fmt(p['proposed'])} | {changed} |"
            f" {p['rationale']} |"
        )
    add("")

    # --- risk notes
    add("## Risk notes")
    add("")
    add("- **latency_window**: values up to 365 mix old TTFTs; bounded because the")
    add("  ledger averages only the last `window` ok rows within 24h. Watch for")
    add("  providers whose traffic pattern changed.")
    add("- **unknown_latency_ms**: the median of per-provider averages can be skewed")
    add("  by one busy provider; it applies only to providers with no ok rows.")
    add("- **cooldown_429**: 60 s is a guess without retry-after data — too long")
    add("  delays quota recovery, too short risks 429 churn.")
    add("- **rpm_safety_margin**: 0.8 raises the stop-rank threshold on all")
    add("  providers; only justified while mean health is below 0.3. Revert to 0.9")
    add("  if 429 churn rises.")
    add("")

    # --- summary
    add("## Summary")
    add("")
    changed = [k for k, p in proposal.items() if p["proposed"] != p["current"]]
    add(f"- Knobs that would change: {', '.join(changed) if changed else 'none'}")
    add("- Nothing applied: config.yaml unchanged; review the proposal in"
        " `eval/tuning_proposal.json`.")
    add("")
    return "\n".join(lines)


# ------------------------------------------------------------------ main

def main() -> int:
    ledger = QuotaLedger(STATE_DIR / "ledger.db")
    try:
        cfg = load_config(ROOT / "config.yaml")
        names = provider_names(cfg, ledger)
        stats = [provider_stats(ledger, cfg, n) for n in names]
        proposal, mean_health = compute_proposal(stats, cfg.scheduler_cfg)
        report = render_report(cfg, stats, proposal, mean_health)
    finally:
        ledger.close()

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report + "\n", encoding="utf-8")

    proposal_json = {
        "scheduler": {k: p["proposed"] for k, p in proposal.items()},
        "applied": False,
    }
    PROPOSAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROPOSAL_PATH.write_text(json.dumps(proposal_json, indent=2) + "\n", encoding="utf-8")

    print(report)
    print(f"Wrote {REPORT_PATH} and {PROPOSAL_PATH} (applied: false).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
