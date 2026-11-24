"""M5 regression gate.

Compares a fresh benchmark run against a stored baseline and fails if accuracy
or efficiency degrades beyond a threshold. Fully offline (no API key, no
network).

    uv run python eval/regression_gate.py          # fail on any regression
    uv run python eval/regression_gate.py --accept # reset baseline to current

Exit code 1 = regression detected; 0 = clean.

Baseline: eval/bench_baseline.json   (per-task ok/latency/output size)
Report:   eval/bench_regression_report.md
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import eval.bench_m5 as bm  # noqa: E402  (task + grader registry)

BASELINE_PATH = ROOT / "eval" / "bench_baseline.json"
REPORT_PATH = ROOT / "eval" / "bench_regression_report.md"

# Efficiency thresholds (relative to baseline).
LATENCY_WARN_FACTOR = 1.5   # flag but do not fail
LATENCY_FAIL_FACTOR = 2.0   # fail the gate

TOKEN_PROXY_NOTE = "output_chars is a character-count proxy for tokens (direct tool calls, no LLM)"


def _now() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _out_size(result) -> int:
    """Character count of a tool result (token proxy)."""
    if isinstance(result, str):
        return len(result)
    try:
        return len(json.dumps(result, default=str))
    except (TypeError, ValueError):
        return len(str(result))


def load_baseline() -> dict:
    if not BASELINE_PATH.exists():
        return {"generated": None, "tasks": {}, "summary": {"passed": 0, "failed": 0}}
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def save_baseline(data: dict) -> None:
    BASELINE_PATH.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")


def run_current() -> dict:
    """Run every bench task, capturing per-task ok/latency/output size.

    Temporarily replaces bm.check so granular grader assertions don't print or
    mutate bench_m5's counters; returns one clean record per task.
    """
    old_check = bm.check
    captured: list = []

    def capture_check(name: str, ok: bool, detail: str = "") -> None:
        captured.append((name, ok, detail))

    bm.check = capture_check
    bm.PASS = 0
    bm.FAIL = 0
    bm.RESULTS = []
    tasks: dict = {}
    try:
        for tid in bm._order:
            category, fn = bm.TASKS[tid]
            start = time.perf_counter()
            fail_before = bm.FAIL
            result = None
            try:
                result = fn()
                elapsed_ms = (time.perf_counter() - start) * 1000.0
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                tasks[tid] = {
                    "category": category,
                    "ok": False,
                    "detail": f"raised {type(exc).__name__}: {exc}",
                    "elapsed_ms": round(elapsed_ms, 2),
                    "out_chars": 0,
                }
                continue
            bm.EXPECTED[tid](result)
            task_ok = bm.FAIL == fail_before
            detail = f"{elapsed_ms:.1f} ms"
            tasks[tid] = {
                "category": category,
                "ok": bool(task_ok),
                "detail": detail,
                "elapsed_ms": round(elapsed_ms, 2),
                "out_chars": _out_size(result),
            }
    finally:
        bm.check = old_check
    return tasks


def summarize(tasks: dict) -> dict:
    passed = sum(1 for t in tasks.values() if t["ok"])
    return {"passed": passed, "failed": len(tasks) - passed}


def compare(baseline: dict, current: dict) -> list:
    """Return findings: {task, kind, baseline, current, message}.

    kind in {accuracy_regression, latency_regression, latency_warn,
             new_task, removed_task, improved}.
    """
    findings = []
    base_tasks = baseline.get("tasks", {})
    for tid, cur in current.items():
        base = base_tasks.get(tid)
        if base is None:
            findings.append({
                "task": tid, "kind": "new_task",
                "baseline": None, "current": cur,
                "message": f"new task not in baseline ({cur['category']})",
            })
            continue
        if base.get("ok") and not cur.get("ok"):
            findings.append({
                "task": tid, "kind": "accuracy_regression",
                "baseline": base, "current": cur,
                "message": (f"was passing, now failing: {cur['detail']} "
                            f"(baseline: {base.get('detail')})"),
            })
            continue
        if not base.get("ok") and cur.get("ok"):
            findings.append({
                "task": tid, "kind": "improved",
                "baseline": base, "current": cur,
                "message": (f"was failing, now passing: {cur['detail']} "
                            f"(baseline: {base.get('detail')})"),
            })
        bl_lat = base.get("elapsed_ms")
        cu_lat = cur.get("elapsed_ms")
        if bl_lat and cu_lat and cur.get("ok"):
            ratio = cu_lat / bl_lat if bl_lat else float("inf")
            if ratio >= LATENCY_FAIL_FACTOR:
                findings.append({
                    "task": tid, "kind": "latency_regression",
                    "baseline": base, "current": cur,
                    "message": (f"latency {ratio:.2f}x baseline "
                                f"({cu_lat:.1f} vs {bl_lat:.1f} ms) >= "
                                f"{LATENCY_FAIL_FACTOR}x"),
                })
            elif ratio >= LATENCY_WARN_FACTOR:
                findings.append({
                    "task": tid, "kind": "latency_warn",
                    "baseline": base, "current": cur,
                    "message": (f"latency {ratio:.2f}x baseline "
                                f"({cu_lat:.1f} vs {bl_lat:.1f} ms) >= "
                                f"{LATENCY_WARN_FACTOR}x"),
                })
    for tid in base_tasks:
        if tid not in current:
            findings.append({
                "task": tid, "kind": "removed_task",
                "baseline": base_tasks[tid], "current": None,
                "message": "task in baseline but missing from current run",
            })
    return findings


def write_report(baseline: dict, current: dict, findings: list, accepted: bool) -> None:
    lines = ["# M5 regression gate report", "",
             f"Generated: {_now()}", "",
             f"Baseline tasks: {len(baseline.get('tasks', {}))}  "
             f"Current tasks: {len(current)}", ""]
    cur_sum = summarize(current)
    base_sum = baseline.get("summary", {"passed": 0, "failed": 0})
    lines.append(f"Current accuracy: {cur_sum['passed']}/{cur_sum['passed'] + cur_sum['failed']} "
                 f"(baseline {base_sum['passed']}/{base_sum['passed'] + base_sum['failed']})")
    lines.append("")
    regressions = [f for f in findings
                   if f["kind"] in ("accuracy_regression", "latency_regression")]
    warns = [f for f in findings if f["kind"] == "latency_warn"]
    if accepted:
        lines.append("Status: BASELINE ACCEPTED (reset to current run).")
    elif regressions:
        lines.append(f"Status: REGRESSION DETECTED ({len(regressions)} failure(s)). GATE FAILED.")
    elif warns:
        lines.append(f"Status: CLEAN ({len(warns)} latency warning(s), no failures).")
    else:
        lines.append("Status: CLEAN — no regressions.")
    lines.append("")

    if regressions:
        lines.append("## Regressions (gate failures)")
        for f in regressions:
            lines.append(f"- **{f['task']}** ({f['current']['category']}): {f['message']}")
        lines.append("")
    if warns:
        lines.append("## Latency warnings (non-failing)")
        for f in warns:
            lines.append(f"- **{f['task']}**: {f['message']}")
        lines.append("")
    lines.append("## Per-task results")
    lines.append("| task | category | ok | elapsed_ms | out_chars | baseline_ok | baseline_ms |")
    lines.append("|---|---|:---:|---:|---:|---:|---:|")
    for tid in current:
        cur = current[tid]
        base = baseline.get("tasks", {}).get(tid, {})
        lines.append(
            f"| {tid} | {cur['category']} | {'yes' if cur['ok'] else 'NO'} | "
            f"{cur['elapsed_ms']} | {cur['out_chars']} | "
            f"{'yes' if base.get('ok') else ('no' if base else '-')} | "
            f"{base.get('elapsed_ms', '-')} |"
        )
    lines.append("")
    lines.append(TOKEN_PROXY_NOTE)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="M5 regression gate")
    parser.add_argument("--accept", action="store_true",
                        help="reset the baseline to the current run")
    args = parser.parse_args()

    baseline = load_baseline()
    current = run_current()

    findings = compare(baseline, current)

    if args.accept:
        save_baseline({
            "generated": _now(),
            "tasks": current,
            "summary": summarize(current),
        })
        write_report(baseline, current, findings, accepted=True)
        cs = summarize(current)
        print(f"Baseline accepted: {cs['passed']}/{cs['passed'] + cs['failed']} tasks.")
        print(f"Report: {REPORT_PATH}")
        return 0

    write_report(baseline, current, findings, accepted=False)
    regressions = [f for f in findings
                   if f["kind"] in ("accuracy_regression", "latency_regression")]
    warns = [f for f in findings if f["kind"] == "latency_warn"]
    for f in regressions:
        print(f"REGRESSION  {f['task']}: {f['message']}")
    for f in warns:
        print(f"WARN        {f['task']}: {f['message']}")
    if regressions:
        print(f"\nGATE FAILED — {len(regressions)} regression(s), {len(warns)} warning(s).")
        print(f"Report: {REPORT_PATH}")
        return 1
    print(f"\nGATE CLEAN — {len(warns)} warning(s), no regressions.")
    print(f"Report: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
