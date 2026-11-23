# Agentic AI — General Assistant + UG Electrical Engineering Study Companion

**Free-first, open-source, $0 operating cost.** A single well-built agent that answers
questions, reads/writes files, runs code, and searches — plus a specialized EE study
companion grounded in *your own* textbooks, with verified solutions, Socratic tutoring,
quizzes, and spaced-repetition revision.

Efficiency is measured in **quota, tokens, and latency** — not dollars.

## Status

✅ **M4 complete** (2026-11-24) — EE tools (phasor, circuits, plots), quiz mode, plan mode. 🚧 **M5 in progress** — eval suite, regression gate, tuning.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/). Uses the **system Python** (3.14 here;
Smart App Control on this machine blocks uv-downloaded interpreters — see
[DECISIONS #002](docs/DECISIONS.md)).

```powershell
# 1. Install (creates .venv from the system interpreter)
uv sync

# 2. Add at least ONE free API key
Copy-Item .env.example .env
#    edit .env — recommended first key: OpenRouter (https://openrouter.ai/keys)

# 3. Chat
uv run python -m cli.main

# 4. Study companion (optional) — ingest your own PDFs, then /mode solve
uv run python -m study.ingest "C:\books\circuits.pdf"
```

(`uv run agentic` also works on machines without Smart App Control.)

In the CLI: `/ingest <pdf>` (also `/docs`, `/reindex`), `/mode solve|tutor|quiz|plan`,
`/quiz <topic>`, `/quiz stats`, `/plan <file>`, `/plan show|adapt`, `/profile`,
`/cost` (session efficiency: tokens, latency, cache hit rate, $0),
`/status` (quota ledger + study state), `/keys`, `/model`, `/tools`, `/help`,
`/exit`.

## EE toolchain

The agent never does circuit arithmetic by hand — four typed tools compute every
number and the model explains the result:

| Tool | Does |
|---|---|
| `phasor_tool` | phasors, RLC impedance, complex power, PF correction, resonance, dB, three-phase |
| `circuit_tool` | dividers, Thevenin/Norton, RC step, exact SymPy nodal solve, superposition |
| `circuit_sim` | RK4 transient simulation (RC/RL/RLC) reporting the error vs. the closed form |
| `plotter` | PNG waveforms, Bode diagrams, phasor diagrams → `workspace/plots/` |

## Study companion

- PDFs are parsed locally (PyMuPDF), chunked page-exactly, embedded locally on CPU
  with `all-MiniLM-L6-v2` (one ~90 MB download, then offline), and indexed in
  `data/study.db` (sqlite-vec + FTS5).
- Study answers **must cite** retrieved passages as `[Book p.N]`; the app verifies
  every citation against what was actually retrieved and escalates once on failure.
- `/mode solve` gives verified worked solutions; `/mode tutor` is Socratic with
  escalating hints. `/mode general` returns to normal assistant behavior.
- `/quiz <topic>` generates multiple-choice questions grounded in your PDFs, grades
  you interactively, and schedules the next review with **SM-2** spaced repetition.
- `/plan <syllabus.txt>` turns a syllabus into a spaced weekly schedule;
  `/plan adapt` re-plans around the topics you are weakest at (`/profile`).
- Only the top-k (default 4) relevant passages are ever sent to an API. Original
  PDFs never leave the machine.

## The $0 guarantee

- `config.yaml → app.allow_paid: false` is a **hard guard**: paid models are rejected
  at the adapter layer, not just discouraged in prompts.
- OpenRouter requests are restricted to `:free` model variants.
- All data (memory, quota ledger, cache, study index) stays local in SQLite.
- Embeddings run locally on CPU (sentence-transformers MiniLM or the zero-dependency
  hashing fallback) — no paid embedding API, no upload of source PDFs.

## Docs

| Doc | Contents |
|---|---|
| [VISION](docs/VISION.md) | Mission, core principles, the complete spec |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | System design, agent loop, component map |
| [ROADMAP](docs/ROADMAP.md) | Milestones M0–M5, each ends runnable |
| [PROVIDERS](docs/PROVIDERS.md) | Free-tier pool, signup links, quota notes |
| [DECISIONS](docs/DECISIONS.md) | Architecture decision records |

## Repo layout

```
agentic_ai/
├── config.yaml            # providers, models, quotas, budgets, $0 guard
├── .env.example           # key names only, never real keys
├── core/                  # config, providers/, scheduler, agent loop, tools/, memory
├── study/                 # PDF ingestion, hybrid RAG, citations, tutor/solve/quiz/plan
├── ee/                    # phasor, circuit analysis, RK4 simulator, matplotlib plots
├── cli/                   # rich terminal interface
├── eval/                  # smoke tests, scheduler tuner + benchmark suite (M5)
├── data/                  # local SQLite (memory, quotas, cache) — gitignored
└── workspace/             # agent sandbox for files + code exec — gitignored
```

## License

MIT — see [LICENSE](LICENSE).
