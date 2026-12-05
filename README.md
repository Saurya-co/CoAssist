# CoAssist

**A free-first, open-source agentic AI assistant and undergraduate Electrical Engineering study companion — engineered for `$0` operating cost.**

[](https://www.python.org/)
[License: MIT](https://www.google.com/search?q=https://github.com/Saurya-co/CoAssist/blob/master/LICENSE)
[](#free-first-routing--0-guard)
[](https://docs.astral.sh/uv/)
[](https://nicegui.io/)

[Features](#key-features) • [Architecture](#architecture) • [Quick Start](#quick-start) • [Usage & Modes](#usage--study-modes) • [CLI Reference](#cli-command-reference) • [Project Structure](#project-structure)

---

## Why CoAssist?

Most AI assistants either burn through paid API credits or lock you into a single model provider. **CoAssist** is built around a single constraint: **zero dollars spent**. Instead of optimizing for billing tiers, it optimizes for **quota, tokens, and latency**—while pairing a general-purpose agentic assistant with a deterministic Electrical Engineering (EE) toolchain and a local-first textbook RAG engine.

- **Hard `$0` Guard:** `app.allow_paid: false` in `config.yaml` blocks paid API calls at the router level.
- **Verified EE Math, Not Hallucinations:** Circuit equations, nodal analysis, transient simulations, and phasor math are computed deterministically with **SymPy**, **Pint**, and **RK4**, then plotted with **Matplotlib**.
- **Textbooks Stay on Your Machine:** PDFs, lecture transcripts, audio/video recordings, and images are parsed and embedded locally on CPU. Only the top-$k$ relevant passages are ever sent to an LLM.

---

## Key Features

### Free-First Routing & `$0` Guard
- **Quota-Aware Multi-Provider Scheduler:** Routes requests across free tiers (`openrouter`, `groq`, `gemini` by default, with optional backups like Mistral, Cerebras, SambaNova, and GitHub Models) using RPM safety margins, cooldown tracking, latency ranking, and automatic failover.
- **Strict Free-Only Enforcement:** OpenRouter is restricted to `:free` model variants, and `allow_paid: false` prevents accidental spend.
- **Zero-Key Local Fallback:** Seamlessly falls back to a local **Ollama** instance (`http://127.0.0.1:11434`) with no API keys required.
- **Exact & Semantic Caching:** Replays identical or semantically similar queries (threshold `0.75`) from local cache with zero API calls.

### Electrical Engineering Toolchain
| Tool | Capabilities |
| :--- | :--- |
| **`phasor_tool`** | Phasor arithmetic, RLC impedance, complex power, power factor correction, resonance, dB conversions, and three-phase calculations |
| **`circuit_tool`** | Voltage/current dividers, Thévenin/Norton equivalents, RC step response, exact SymPy nodal analysis, and superposition |
| **`circuit_sim`** | RK4 transient simulation (RC/RL/RLC) with error reporting against closed-form analytical solutions |
| **`plotter`** | Generates PNG waveforms, Bode diagrams, and phasor diagrams saved directly to `workspace/plots/` |
| **`doc_tool`** | Exports formatted HTML solutions and reports to Word (`.docx`) and PDF, linked directly in chat |

### Local-First Study Companion (RAG + Spaced Repetition)
- **Local Ingestion (`study.ingest`):** Parses PDFs with **PyMuPDF**, chunks by exact page, and embeds on CPU using `all-MiniLM-L6-v2` (with a hashing fallback). Supports PDFs, text transcripts, audio/video recordings, and images.
- **Hybrid Local Index:** Stores vectors and full-text search in local SQLite (`data/study.db` via `sqlite-vec` + `FTS5`). Only the top-$k$ passages (default `4`) are sent to the model.
- **Four Purpose-Built Modes:**
  - `solve` — Step-by-step worked solutions backed by verified tool math and `[Book p.N]` citations.
  - `tutor` — Socratic tutoring with escalating hints instead of immediate spoilers.
  - `quiz` — Grounded MCQs with automated grading and **SM-2 spaced-repetition** scheduling.
  - `plan` — Generates weekly study schedules from a syllabus and adapts to weak topics.

### Dual Front Ends (Desktop App & CLI)
Both interfaces share the same session service (`app/session.py`) and local SQLite state:
- **Desktop App (`web.main`):** Powered by **NiceGUI + `pywebview`** with 6 dedicated panels (**Chat**, **Library**, **Quiz**, **Plan**, **Progress**, **System**), `Ctrl+1..6` panel shortcuts, `Ctrl+K` command palette, vendored **KaTeX** for crisp LaTeX math rendering, and XSS sanitization.
- **Rich Terminal CLI (`cli.main`):** Fast, keyboard-driven workflow with slash commands for switching modes, inspecting quota/latency, and managing ingested books.

### Web Search & MCP Support
- **Multi-Engine Search Cascade:** Queries `ddgs` (DuckDuckGo) → `searxng` (public instances) → `brave` → `tavily` with 6-hour SQLite response caching in `data/web.db`.
- **Model Context Protocol (`mcp`):** Connect external tools and data sources via `stdio` or `http` MCP servers.

---

## Architecture

```mermaid
flowchart TB
    subgraph UI["Front Ends (Shared Session Layer: app/session.py)"]
        Desktop["Desktop App (NiceGUI + pywebview)"]
        CLI["Terminal CLI (Rich)"]
    end

    subgraph Router["Free-First Core (core/)"]
        Cache["Exact & Semantic Cache (threshold 0.75)"]
        Scheduler["Quota-Aware Router (allow_paid: false)"]
        Providers["OpenRouter (:free) / Groq / Gemini / Ollama"]
    end

    subgraph Capabilities["Domain & Knowledge Engines"]
        EE["EE Toolchain (SymPy, Pint, RK4, Matplotlib)"]
        RAG["Study RAG (PyMuPDF + MiniLM + sqlite-vec/FTS5)"]
        Web["Web Search (DDGS -> SearxNG -> Brave -> Tavily) + MCP"]
    end

    Desktop --> Cache
    CLI --> Cache
    Cache -->|"Cache Miss"| Scheduler
    Scheduler --> Providers
    Scheduler <--> EE
    Scheduler <--> RAG
    Scheduler <--> Web
```

---

## Quick Start

### Prerequisites
- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)** package manager

### 1. Clone & Install

```bash
git clone https://github.com/Saurya-co/CoAssist.git
cd CoAssist
uv sync
```

> **Windows Note (Smart App Control):** `pyproject.toml` uses your system Python interpreter because Windows Smart App Control can block `uv`-downloaded Python binaries. Ensure Python 3.12+ is installed on your `PATH`.

### 2. Configure Environment

Copy the example environment file:

```bash
# macOS / Linux
cp .env.example .env
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

Add **at least one** free API key to `.env` (recommended: `OPENROUTER_API_KEY`):
- **Primary free tiers:** `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`
- **Optional free backups:** `MISTRAL_API_KEY`, `CEREBRAS_API_KEY`, `SAMBANOVA_API_KEY`, `GITHUB_TOKEN`
- **Optional search keys:** `BRAVE_SEARCH_API_KEY`, `TAVILY_API_KEY` (DuckDuckGo & SearxNG work with no key)

**Running 100% offline?** Leave all API keys empty and run **Ollama** locally at `http://127.0.0.1:11434`.

### 3. Launch CoAssist

**Desktop App:**
```bash
uv run python -m web.main
```
*(Or `uv run agentic-web`. Set `AGENTIC_WEB_BROWSER=1` to open in your default web browser at `127.0.0.1` instead of a native window.)*

**CLI Assistant:**
```bash
uv run python -m cli.main
```
*(Or `uv run agentic` on systems without Smart App Control.)*

**Ingest Study Materials:**
```bash
uv run python -m study.ingest "path/to/circuits.pdf"
```
*(Or run `/ingest <file>` directly inside the CLI.)*

---

## Usage & Study Modes

Switch modes anytime from the Desktop UI or via `/mode` in the CLI:

1. **`/mode solve`** — Ask an EE or general technical question. CoAssist runs deterministic circuit/phasor checks, generates plots if helpful, and cites ingested textbook pages (`[Book p.N]`).
2. **`/mode tutor`** — Work through a problem interactively with Socratic prompts and progressive hints.
3. **`/mode quiz`** — Generate grounded multiple-choice questions on a topic (`/quiz <topic>`), get graded feedback, and review due cards with SM-2 spaced repetition (`/quiz stats`).
4. **`/mode plan`** — Ingest a syllabus (`/plan <file>`) to build a weekly study schedule, then inspect or adapt it (`/plan show`, `/plan adapt`) as weak areas emerge.

---

## CLI Command Reference

| Command | Description |
| :--- | :--- |
| `/mode solve\|tutor\|quiz\|plan` | Switch the active assistant/study mode |
| `/ingest <file>` | Parse, chunk, and index a PDF, transcript, recording, or image locally |
| `/docs` | List all locally indexed study documents |
| `/reindex` | Rebuild local vector and FTS5 indexes |
| `/quiz <topic>` / `/quiz stats` | Start a grounded quiz or view SM-2 spaced-repetition stats |
| `/plan <file>` / `/plan show\|adapt` | Create, view, or adapt a weekly study plan from a syllabus |
| `/status` / `/cost` | Inspect provider health, rate-limit cooldowns, tokens, and `$0` usage |
| `/keys` / `/model` | Check configured API keys and active/fallback models |
| `/tools` / `/mcp` | List available built-in tools and connected MCP servers |
| `/profile` / `/help` / `/exit` | View user profile settings, show help, or exit the CLI |

---

## Project Structure

```text
CoAssist/
├── app/            # Shared session layer (app/session.py) used by CLI & Desktop
├── cli/            # Rich terminal interface and slash-command handlers
├── core/           # Quota-aware provider router, $0 guard, exact/semantic cache
├── docs/           # Documentation and reference notes
├── ee/             # EE toolchain (phasors, SymPy circuits, RK4 sim, plotter, docx/pdf export)
├── eval/           # Evaluation suites and benchmarks
├── study/          # Local RAG ingestion, sqlite-vec/FTS5 retrieval, quiz/SM-2, study planner
├── web/            # NiceGUI + pywebview desktop app, KaTeX assets, XSS sanitization
├── config.yaml     # Provider priorities, $0 guard (allow_paid: false), cache & search config
├── pyproject.toml  # Project metadata, dependencies, and script entry points
└── .env.example    # Template for optional free-tier API keys
```

---

## Tech Stack

- **Runtime & Packaging:** Python 3.12+, `uv`, `hatchling`
- **Desktop & Terminal UI:** `nicegui`, `pywebview`, `rich`, vendored `KaTeX`
- **EE & Scientific Computing:** `sympy`, `pint`, `matplotlib`
- **Local RAG & Storage:** `pymupdf`, `sentence-transformers` (`all-MiniLM-L6-v2`), `sqlite-vec`, SQLite `FTS5`
- **Networking, Search & Protocols:** `httpx`, `ddgs`, `mcp`

---

## License

Released under the [MIT License](https://www.google.com/search?q=https://github.com/Saurya-co/CoAssist/blob/master/LICENSE).
