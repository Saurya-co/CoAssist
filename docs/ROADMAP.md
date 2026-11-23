# ROADMAP

Every milestone ends **runnable**. No milestone depends on paid services.

## M0 — Foundation ✅ (2026-11-23)

- [x] `uv` scaffold, Python pinned to system 3.14 (Smart App Control blocks
      uv-managed interpreters — DECISIONS #002), `.venv`
- [x] Plan locked into `README.md` + `docs/{VISION,ARCHITECTURE,ROADMAP,PROVIDERS,DECISIONS}.md`
- [x] `config.yaml` (providers, models, quotas, budgets, `$0` guard) + `.env.example` + `.gitignore`
- [x] Provider adapters: OpenRouter (`:free` guard + live model list), Groq, Gemini — uniform streaming interface
- [x] Typed errors (`RateLimitError`, `AuthError`) + rate-limit header capture
- [x] Scheduler stub: first configured provider, one-shot failover
- [x] Rich streaming CLI: chat, `/keys` onboarding, `/model`, `/status`, `/clear`, `/help`
- [x] Smoke tests pass: `uv run python eval/smoke_m0.py` (7 checks)
- [x] Live chat verified with OpenRouter key (streaming round-trip OK)

## M1 — Agent loop + tools ✅ (2026-11-23)

- [x] `plan → act → observe → verify → answer` loop, hard step budget (default 8)
- [x] Typed tool registry with JSON schemas; tool calls run in parallel (ThreadPoolExecutor)
- [x] Tools: `sympy_solver` (solve/diff/integrate/series/limit/ode/evaluate/simplify/expand/factor),
      `python_exec` (sandboxed subprocess: no network, whitelist env → no secrets, timeout+tree-kill),
      `file_tool` (read/write/list, workspace-scoped, traversal guard), `unit_check` (pint:
      convert/check/verify with friendly dimension names)
- [x] SQLite session memory (`data/memory.db`), windowed load, wire-valid sanitize of partial tool turns
- [x] Provider tool-calling: OpenAI-compat `delta.tool_calls` accumulation, Gemini `functionCall`
      / `functionResponse` mapping; `stream_turn()` event stream (`TextDelta` → `ToolCallsDone`)
- [x] CLI: `/tools`, streaming with tool activity lines (`⚙ tool …` / `↳ result`), `/clear` clears DB
- [x] Smoke tests: `uv run python eval/smoke_m1.py` (34 checks, offline) + live OpenRouter run
      (5 tool calls, self-corrected tool errors, multi-step)

## M2 — Quota scheduler + efficiency

- [ ] SQLite quota ledger: per-provider RPM/TPM/daily counters, persisted
- [ ] Capability match + ranking: latency history → quota health → quality tier
- [ ] Instant failover on 429/5xx, cooldowns, self-correction from real rate headers
- [ ] Exact + semantic cache (semantic needs local embeddings — may pull M3 dep forward)
- [ ] `/status` live quota view, `/cost` per-session report
- [ ] Escalation: stronger free model ONCE on verification failure

## M3 — Study subsystem: RAG + pedagogy

- [ ] PDF ingestion: `pymupdf` → chunks → `sentence-transformers` (CPU) → `sqlite-vec`
- [ ] `rag_search` with page/section citations (citations REQUIRED in study mode)
- [ ] `tutor` mode (Socratic, escalating hints) and `solve` mode (worked solution + verification)
- [ ] Context pruning: top-k chunks only
- [ ] Add deps: `pymupdf`, `sentence-transformers`, `sqlite-vec`
      (first check torch 3.14 wheel availability — DECISIONS #002)

## M4 — EE depth + quiz

- [ ] `phasor_tool` (impedance, complex power, power factor), circuit solver helpers
- [ ] `plotter` (matplotlib): waveforms, Bode, phasor diagrams
- [ ] Optional `circuit_sim` (PySpice/ngspice) numerical cross-check
- [ ] `quiz` mode: generation from your material, SM-2 spaced repetition, weak-topic targeting
- [ ] `plan` mode: syllabus → weekly schedule, adapts to quiz performance
- [ ] Student profile in SQLite (weak topics, progress)

## M5 — Eval + tuning

- [ ] ~40-task benchmark suite (general + EE), accuracy / tokens / latency per run
- [ ] Scheduler tuning from real quota/latency data
- [ ] Regression gate: changes must not degrade accuracy or efficiency numbers
- [ ] License + first public release polish
