# Agentic AI — General Assistant + UG Electrical Engineering Study Companion

**Free-first, open-source, $0 operating cost.** A single well-built agent that answers
questions, reads/writes files, runs code, and searches — plus a specialized EE study
companion grounded in *your own* textbooks, with verified solutions, Socratic tutoring,
quizzes, and spaced-repetition revision.

Efficiency is measured in **quota, tokens, and latency** — not dollars.

## Status

🚧 **M2 complete** — quota-aware scheduler + SQLite quota ledger, instant 429
failover with header self-correction, exact + semantic cache, `/status` live quota
view and `/cost` session report. See [docs/ROADMAP.md](docs/ROADMAP.md) for what's next.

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
```

(`uv run agentic` also works on machines without Smart App Control.)

In the CLI: `/cost` (session efficiency: tokens, latency, cache hit rate, $0),
`/status` (quota ledger: RPM/daily usage, header-reported remaining, health,
cooldowns), `/keys` (onboarding status), `/model` (list/switch free models),
`/tools`, `/help`, `/exit`.

## The $0 guarantee

- `config.yaml → app.allow_paid: false` is a **hard guard**: paid models are rejected
  at the adapter layer, not just discouraged in prompts.
- OpenRouter requests are restricted to `:free` model variants.
- All data (memory, quota ledger, cache, embeddings) stays local in SQLite.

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
├── study/                 # ingest, rag, tutor, solve, quiz, planner (M3+)
├── ee/                    # circuit solver, phasors, units, plots (M4)
├── cli/                   # rich terminal interface
├── eval/                  # smoke tests + benchmark suite (M5)
├── data/                  # local SQLite (memory, quotas, cache) — gitignored
└── workspace/             # agent sandbox for files + code exec — gitignored
```

## License

Open source (license file to be added before first public release).
