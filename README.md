# Agentic AI — General Assistant + UG Electrical Engineering Study Companion

**Free-first, open-source, $0 operating cost.** A single well-built agent that answers
questions, reads/writes files, runs code, and searches — plus a specialized EE study
companion grounded in *your own* textbooks, with verified solutions, Socratic tutoring,
quizzes, and spaced-repetition revision.

Efficiency is measured in **quota, tokens, and latency** — not dollars.

## Status

✅ **M5 complete** (2026-11-29) — eval suite, regression gate, tuning. 🚧 **M6 in progress** — integrations: web search/fetch, literature search, MCP client, git/GitHub tools, Ollama local tier, transcribe + LaTeX OCR (see docs/ROADMAP.md M6, docs/INTEGRATIONS.md).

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
#    ...or add NO key at all: run Ollama locally (http://127.0.0.1:11434)
#    and the agent falls back to it (tier 3 "local", DECISIONS #018).

# 3. Chat
uv run python -m cli.main

# 3b. Desktop app (same features, native window)
uv run python -m web.main

# 4. Study companion (optional) — ingest your own PDFs, text transcripts,
#    audio/video or images, then /mode solve
uv run python -m study.ingest "C:\books\circuits.pdf"
uv run python -m study.ingest "C:\recordings\lecture.mp3"
```

(`uv run agentic` also works on machines without Smart App Control.)

In the CLI: `/ingest <file>` (also `/docs`, `/reindex`), `/mode solve|tutor|quiz|plan`,
`/quiz <topic>`, `/quiz stats`, `/plan <file>`, `/plan show|adapt`, `/profile`,
`/cost` (session efficiency: tokens, latency, cache hit rate, $0),
`/status` (quota ledger + study state), `/keys`, `/model`, `/tools`, `/mcp`,
`/help`, `/exit`.

## Desktop app

`uv run python -m web.main` opens the same application in a native window
(NiceGUI + pywebview). Both front ends drive the identical service layer in
`app/session.py`, so behaviour and state are shared — the window is just another
view over the same local SQLite files.

| Panel | What it does |
|---|---|
| Chat | streaming answers, tool-call chips, inline plots, cache/verification notes |
| Library | drag-and-drop PDF ingest, document table, re-embed (`/force` is a switch) |
| Quiz | generate grounded items for a topic, answer them, SM-2 reviews due |
| Plan | build a schedule from a syllabus (txt/md/pdf), adapt to weak topics |
| Progress | per-topic mastery bars, weak topics, quiz accuracy |
| System | quota ledger, session cost report, keys, model switcher, tool list |

Replies are rendered as documents, not raw text: markdown (headings, lists,
tables, code, quotes), and LaTeX equations typeset with a **vendored KaTeX**
(`web/static/katex/`) so maths works with no network. The renderer in
`web/formatting.py` also repairs the syntax models actually emit — `.` bullets
become real lists, lost backslashes and unbalanced braces are fixed, and
`$…$` / `$$…$$` / `\[…\]` / `\begin{align}…` all typeset (inline or as a
centred block). Code samples are left literal, and script tags, event handlers
and `javascript:` URLs are stripped before anything reaches the page.

Shortcuts: `Ctrl+1…6` switch panel, `Ctrl+K` opens the command palette
(search panels, study modes and actions), `Enter` sends a chat message
(`Shift+Enter` for a newline), and the sidebar footer toggles the theme.
Panels are deep-linkable — `?panel=Quiz` opens the quiz workspace directly.
The sidebar collapses on desktop and becomes an overlay on narrow windows.

Set `AGENTIC_WEB_BROWSER=1` to open the same UI in a normal browser tab instead of
a native window (handy for debugging). Either way the server listens on
`127.0.0.1` only and all data stays local.

Run-from-source is required on this machine: Smart App Control blocks unsigned
and uv-downloaded binaries, so there is no packaged `.exe` ([DECISIONS #005](docs/DECISIONS.md)).

## EE toolchain

The agent never does circuit arithmetic by hand — four typed tools compute every
number and the model explains the result:

| Tool | Does |
|---|---|
| `phasor_tool` | phasors, RLC impedance, complex power, PF correction, resonance, dB, three-phase |
| `circuit_tool` | dividers, Thevenin/Norton, RC step, exact SymPy nodal solve, superposition |
| `circuit_sim` | RK4 transient simulation (RC/RL/RLC) reporting the error vs. the closed form |
| `plotter` | PNG waveforms, Bode diagrams, phasor diagrams → `workspace/plots/` |
| `doc_tool` | HTML documents → Word (`.docx`) and PDF exports, linked from the chat |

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
| [ROADMAP](docs/ROADMAP.md) | Milestones M0–M6, each ends runnable |
| [PROVIDERS](docs/PROVIDERS.md) | Free-tier pool, signup links, quota notes |
| [DECISIONS](docs/DECISIONS.md) | Architecture decision records |
| [INTEGRATIONS](docs/INTEGRATIONS.md) | M6 research: verified free tiers for web search, literature search, MCP, local AI and EE stack |

## Repo layout

```
agentic_ai/
├── config.yaml            # providers, models, quotas, budgets, $0 guard
├── .env.example           # key names only, never real keys
├── core/                  # config, providers/, scheduler, agent loop, tools/, memory
├── study/                 # PDF ingestion, hybrid RAG, citations, tutor/solve/quiz/plan
├── ee/                    # phasor, circuit analysis, RK4 simulator, matplotlib plots
├── app/                   # UI-agnostic service layer (Session) — no printing, no UI imports
├── cli/                   # rich terminal interface (thin renderer over app/)
├── web/                   # NiceGUI desktop app (panels/, thread bridge)
├── eval/                  # smoke tests, scheduler tuner + benchmark suite (M5)
├── data/                  # local SQLite (memory, quotas, cache) — gitignored
└── workspace/             # agent sandbox for files + code exec — gitignored
```

## License

MIT — see [LICENSE](LICENSE).
