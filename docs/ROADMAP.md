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

## M2 — Quota scheduler + efficiency ✅ (2026-11-23)

- [x] SQLite quota ledger (`data/ledger.db`): RPM / rolling-24h counters, latency history,
      token usage, persisted cooldowns, provider-reported rate state
- [x] Ranking: capability filter → latency (avg TTFT) → quota health → tier → config order
- [x] Instant failover on 429/5xx/auth, cooldowns (retry-after honored), header self-correction
      (`rate_state` with reset expiry — stale `remaining=0` never deadlocks)
- [x] Exact cache (full input state hash) + semantic cache (pure-Python hashing embedder v2,
      threshold 0.75; single-turn, tool-free answers only)
- [x] Escalation: stronger free model ONCE on verification failure (mechanism + tests)
- [x] `/status` live quota view, `/cost` session efficiency report ($0 visible)
- [x] Smoke tests: `uv run python eval/smoke_m2.py` (56 checks, offline) + live verification
      (exact cache hit = 0 API calls; ledger counters; session report)

## M3 — Study subsystem: RAG + pedagogy ✅ (2026-11-23)

- [x] PDF ingestion: PyMuPDF 2.1 → page-exact chunks (headers/footers removed,
      de-hyphenated, section metadata) → MiniLM CPU embeddings (384-d) → SQLite
      (float32 blobs + `sqlite-vec` KNN) + FTS5 BM25
- [x] Hybrid retrieval with reciprocal rank fusion (lexical weight 1.15); brute-force
      cosine fallback when sqlite-vec is unavailable
- [x] `rag_search` with page/section citations; citation verifier rejects missing,
      wrong-page and unknown-document citations (fuzzy titles accepted)
- [x] `tutor` mode (Socratic, escalating hints) and `solve` mode (worked solution,
      tool verification) as mode-specific system prompts + citation verification
- [x] Context pruning: top-k (default 4) chunks, ~3.2k chars per tool result
- [x] Deps verified on Python 3.14: torch 2.15 (127 MB Windows wheel),
      sentence-transformers 6.3, sqlite-vec 0.1.9, PyMuPDF 2.1 (DECISIONS #009)
- [x] CLI: `/ingest <pdf>` (+`--force`), `/docs`, `/reindex`, `/mode general|solve|tutor`;
      `/status` includes study state
- [x] Smoke tests: `uv run python eval/smoke_m3.py` (60 checks, offline — no model
      download, no API key)
- [x] Live: ingested a 7-page PDF; solve answer cited the correct page; tutor gave a
      level-1 hint ending with a question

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
