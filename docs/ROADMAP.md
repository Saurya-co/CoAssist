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
- [x] Smoke tests pass: `uv run python eval/smoke_m0.py` (9 checks, no key needed)
- [ ] Live chat verified with user's OpenRouter key (pending `.env`)

## M1 — Agent loop + tools

- [ ] `plan → act → observe → verify → answer` loop, hard step budget (default 8)
- [ ] Typed tool registry, parallel tool calls
- [ ] Tools: `sympy_solver`, `python_exec` (sandboxed subprocess, timeout, no network),
      file read/write (workspace-scoped), `unit_check` (pint)
- [ ] SQLite session memory (conversation history persisted)
- [ ] Add deps: `sympy`, `pint`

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
