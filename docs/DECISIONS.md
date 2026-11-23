# DECISIONS — Architecture Decision Records

New decisions append here; superseding an old one marks it, never deletes it.

---

## 001 — Project location: `C:\project\agentic_ai` (2026-11-23)

**Context:** The original OneDrive-synced folder silently blocked directory
creation from the shell.
**Decision:** Build in `C:\project\agentic_ai` (non-OneDrive). Confirmed working:
directories, venvs, and git all function here.
**Status:** accepted.

## 002 — Python: system 3.14, not uv-managed 3.12 (2026-11-23, supersedes plan's 3.12 pin)

**Context:** Plan targeted Python 3.12 (torch/sentence-transformers wheel safety).
This machine has **Smart App Control enabled** (`VerifiedAndReputablePolicyState=1`),
which blocks uv-downloaded interpreters and freshly generated launcher exes
(`os error 4551`). The signed system interpreter at `C:\Python314` runs fine, and
venvs created from it inherit that trust.
**Decision:**
- `.python-version` = 3.14; `[tool.uv] python-preference = "only-system"`.
- venv built from `C:\Python314\python.exe`.
- Launch via `uv run python -m cli.main` — the generated `agentic.exe` console
  script is SAC-blocked on this machine (entry point kept for normal machines).
**Consequences:** M0–M2 deps are pure Python (httpx/rich/pyyaml/dotenv/sympy/pint)
and 3.14-safe. **Revisit at M3**: check torch/sentence-transformers 3.14 wheel
availability; if absent, install signed Python 3.12 system-wide (installer from
python.org, not uv-managed) and rebuild the venv.
**Status:** accepted (environment-forced).

## 003 — Thin httpx adapters, not litellm (2026-11-23)

**Context:** Stack listed `httpx`/`litellm`. The quota scheduler needs raw access
to rate-limit headers, 429 bodies, and provider quirks — litellm abstracts away
exactly those signals.
**Decision:** Own the request layer: shared OpenAI-compatible SSE client
(`openai_compat.py`) + one small adapter per provider. Typed errors
(`RateLimitError`, `AuthError`, `ProviderError`) drive scheduler behavior.
**Consequences:** ~100 lines per new provider; fewer deps; $0 guard enforced
before any network call.
**Status:** accepted.

## 004 — OpenRouter as first/primary key (2026-11-23)

**Context:** User has an OpenRouter key; no Groq/Gemini keys yet.
**Decision:** OpenRouter leads `scheduler.order`; default model
`nvidia/nemotron-3-ultra-550b-a55b:free` (chosen from the *live* free list,
1M context). Groq/Gemini adapters ship complete but degrade gracefully to
"no key configured". `/model` fetches the live `:free` list so defaults never
go stale silently.
**Status:** accepted.

## 005 — One agent, many tools (plan §2, locked)

No multi-agent swarms. Specialization = modes (`general/tutor/solve/quiz/plan`)
+ typed tools. Keeps token spend, latency, and debugging bounded.
**Status:** accepted (from spec).

## 006 — Verify, don't re-prompt (plan §2, locked)

EE correctness comes from SymPy/pint/optional SPICE verification, not from
asking the model again. Escalation to a stronger free model happens at most
once per task, only on verification failure.
**Status:** accepted (from spec).

## 007 — Config-driven limits + hard $0 guard (plan §2, locked)

All quotas/models live in `config.yaml`. `app.allow_paid: false` blocks paid
models at the adapter layer (OpenRouter: non-`:free` ids rejected pre-request).
Keys only via `.env` → environment; never committed, never logged.
**Status:** accepted (from spec).

## 008 — UTF-8 stdio in CLI (2026-11-23)

**Context:** Legacy Windows console (cp1252) crashed rich on Unicode output.
**Decision:** `cli/main.py` reconfigures stdout/stderr to UTF-8 with
`errors="replace"` at startup; avoid emoji in CLI strings.
**Status:** accepted.
