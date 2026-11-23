# VISION — The Complete Spec

*(Locked 2026-11-23. This is the spec we build against. Changes go through DECISIONS.md.)*

## 1. Mission

Build a **free-first, open-source agentic AI** in Python that:

1. **General assistant** — answers questions, reads/writes files, runs code, searches,
   reasons through everyday tasks.
2. **Specialized UG study companion for Electrical Engineering** — grounded in *your own*
   textbooks and notes, teaches Socratically, solves problems with *verified* correctness,
   generates quizzes, and schedules revision.

**The defining constraint: $0 operating cost.** No paid APIs by default, no proprietary
dependencies, all open-source libraries. Efficiency is measured in **quota, tokens, and
latency** — not dollars.

## 2. Core Principles (the non-negotiables)

| # | Principle | What it means in practice |
|---|-----------|---------------------------|
| 1 | **Free-first, multi-provider** | A pool of free API tiers; the system runs with whatever keys you have, even one. Paid models unreachable unless explicitly enabled. |
| 2 | **One agent, many tools** | A single well-built agent loop with a typed tool registry. No multi-agent swarms — specialization comes from *modes and tools*, not more agents. |
| 3 | **Verify, don't re-prompt** | EE answers are checked with SymPy (symbolic), pint (units), and optionally SPICE (numerical). Escalate to a stronger model only on verification failure — once, never in loops. |
| 4 | **Quota is the scarce resource** | A quota-aware scheduler tracks every provider's rate limits and daily budget, fails over instantly on 429s, and learns real limits from responses. |
| 5 | **Local-first data** | SQLite for memory/quotas/cache, local CPU embeddings for RAG. Your study material never leaves your machine except as minimal API context. |
| 6 | **Measurable efficiency** | An eval suite (~40 tasks) tracks accuracy, tokens, latency per run. "Extremely efficient" is a number, not a vibe. |
| 7 | **Bounded everything** | Step budgets per task, timeouts on code execution, sandboxed subprocesses, hard $0 cost guard. |

## 3. Provider Pool (all optional, config-driven)

| Provider | Free offering* | Role |
|---|---|---|
| **Google AI Studio** | Gemini Flash, generous daily quota | Workhorse: chat, summaries, long-context PDF work |
| **Groq** | Free tier, ultra-fast Llama/Qwen/DeepSeek-distills | Low-latency tool calls, quick answers |
| **OpenRouter** | `:free` model variants, one key → many models | Reasoning variety & redundancy |
| **Mistral La Plateforme** | Free experiment tier | Backup general-purpose |
| **Cerebras / SambaNova** | Free dev tiers, fast inference | Backup + speed |
| **GitHub Models** | Free rate-limited models | Extra redundancy |
| **Local CPU embeddings** | `sentence-transformers`, free forever | RAG indexing — the offline anchor |

*\*Free-tier limits change frequently → every limit lives in `config.yaml`, and the
scheduler self-corrects from actual 429 responses. Recommended minimum: 2–3 keys
(AI Studio + Groq + OpenRouter), all free signup. Current primary: OpenRouter (see DECISIONS 004).*

## 4. Agent Core

- **Single loop**: `plan → act → observe → verify → answer`, hard step budget (default ~8),
  streaming output.
- **Typed tool schemas** — small, precise, parallel-callable.
- **Memory**: SQLite — conversation history, student profile (weak topics, quiz performance,
  progress).
- **Modes**: `general` (default), `tutor`, `solve`, `quiz`, `plan`.

## 5. EE Study Specialization (the differentiator)

EE is highly *verifiable* — that's why the agent can be both cheap and correct.

| Tool | Purpose |
|---|---|
| `sympy_solver` | Nodal/mesh equations, Laplace/Fourier, ODEs for transients, symbolic algebra |
| `unit_check` (pint) | Every numeric answer dimension-checked — free error detection |
| `phasor_tool` | AC steady-state: impedance, complex power, power factor |
| `circuit_sim` (ngspice/PySpice, optional) | Numerical cross-check of symbolic answers |
| `plotter` (matplotlib) | Waveforms, Bode plots, phasor diagrams |
| `rag_search` | Answers grounded in **your** PDFs (Sadiku, Sedra–Smith, Oppenheim…) with page/section citations |

**Pedagogy modes:**
- **Tutor** — Socratic hints, escalating help only when you're stuck; never dumps the answer first.
- **Solve** — full worked solution + verification pass (symbolic + units + optional simulation).
- **Quiz** — generated problems from your material, SM-2 spaced repetition, weak-topic targeting.
- **Plan** — syllabus → weekly study schedule, adapts to quiz performance.

## 6. Efficiency Multipliers

1. **Exact + semantic cache** (local embeddings) — repeated/similar questions cost zero API
   calls. Huge for study revision.
2. **Context pruning** — top-k ranked RAG chunks, never whole PDFs.
3. **Cheap-tier-first + tool verification** — fast free model attempts; SymPy/pint confirm;
   escalate only on failure.
4. **Quota-aware batching** — flashcard/quiz generation routed to whichever provider has the
   most daily quota left.
5. **Prompt caching** where providers support it.

## 7. Tech Stack (100% OSS)

Python 3.12 · `httpx` (thin adapters, not litellm — see DECISIONS 003) · `rich` · `sympy` ·
`pint` · `pymupdf` · `sqlite-vec` · `sentence-transformers` · `matplotlib` · `pyyaml` ·
`python-dotenv` · optional `PySpice`/ngspice. Managed with `uv`.

## 8. Guardrails

- Sandboxed code exec (subprocess, timeout, no network)
- `.env` keys never committed
- Per-session cost/quota report
- Step & retry budgets
- Citations required in study mode
- Hard $0 guard: paid models config-locked off at the adapter layer
