# AI Companion Agent · Coding Assistant: Context & Guidelines

`version: 2026.09.23-1`

> Personal fork of Open-LLM-VTuber v1.1.0, redesigned as a desktop-resident
> **Live2D AI companion** that can call tools, remember things, develop a mood
> and a relationship, and proactively talk to you. All the "companionship" and
> "tool-calling" layers are rebuilt from scratch on top of the upstream
> voice / Live2D foundation.

## 1. Core Project Context

  - **Project:** AI Companion Agent (灵犀桌宠) — a low-latency, voice-driven,
    Live2D-animated AI companion for the desktop.
  - **Language:** Python >= 3.10
  - **Core Tech Stack:**
      - **Backend:** FastAPI, Pydantic v2, Uvicorn, fully async
      - **Real-time Communication:** WebSockets
      - **Package Management:** `uv` (always use `uv run`, `uv sync`, `uv add`,
        `uv remove` instead of `pip`)
  - **Primary Goals:**
      - End-to-end voice latency under 500 ms when feasible.
      - The character must **really act on the machine** (search sites, open
        apps, read files, look at the screen) — not just talk about doing so.
      - Long-running companionship: persistent memory, mood, affinity, XP,
        proactive chat.
  - **Key Principles:**
      - **Offline-Ready:** Core functionality MUST work without an internet
        connection.
      - **Local-First Privacy:** User data stays on disk unless the user opts in.
      - **Separation of Concerns:** Strict frontend-backend separation.
      - **Clean code:** Clean, testable, maintainable code, following best
        practices of Python 3.10+. No deprecated APIs.

Some key files and directories:

```
src/lingxi_pet/             # Main package (renamed from src/open_llm_vtuber)
    config_manager/         # Pydantic models for configuration validation
    agent/                  # Agent loop + LLM adapters + tool-calling subsystem
        tools/              #   Built here — see §4.2
    conversations/          # Conversation orchestration + TTS/display pipeline
    asr/  tts/  vad/        # Pluggable engines (inherited from upstream)
    affinity.py             # Relationship tiers
    long_term_memory.py     # Persistent memory (zero-dep default backend)
    pet_mood.py             # Mood state machine
    reminder_scheduler.py
    xp_system.py
    desktop_awareness.py

run_server.py               # Backend entry point
desktop_pet.py              # Windows desktop-pet launcher
conf.yaml                   # User's configuration, generated from a template
config_templates/
    conf.default.yaml       # English config template
    conf.ZH.default.yaml    # Chinese config template
DEV_DOC.md                  # Detailed development notes (Chinese)
README.md / README.CN.md    # Bilingual project homepages
```

### 1.1. Frontend

The bundled web frontend lives at the root of this repository (the React app
from the upstream submodule has been **dropped** — this project ships a
simplified HTML/JS frontend tailored for the desktop-pet + browser modes).
If you need to update the frontend, edit the files in `src/lingxi_pet/static/`
and the templates used by `src/lingxi_pet/routes.py`.

### 1.2. Configuration Files

- Templates live in `config_templates/`. Update **both** `conf.default.yaml`
  and `conf.ZH.default.yaml` whenever the schema changes.
- Configuration is validated on load by Pydantic models in
  `src/lingxi_pet/config_manager/`. Any new option MUST be reflected there.

## 2. Overarching Coding Philosophy

  - **Simplicity and Readability:** Write code that is simple, clear, and easy
    to understand. Avoid premature optimization. Follow the Zen of Python.
  - **Single Responsibility:** Each function, class, and module should do one
    thing and do it well.
  - **Performance-Aware:** Be mindful of performance. Avoid blocking operations
    in async contexts.
  - **Tool safety first:** Anything in `agent/tools/` is invoked with the
    user's machine privileges. Default-deny unknown tools; require an explicit
    `tools:` whitelist in `conf.yaml` if you want to constrain what the model
    can call.

## 3. Detailed Coding Standards

### 3.1. Formatting & Linting (Ruff)

  - All Python code **MUST** be formatted with `uv run ruff format`.
  - All Python code **MUST** pass `uv run ruff check` without errors.
  - Imports grouped stdlib / third-party / local, sorted alphabetically (PEP 8).

### 3.2. Naming Conventions (PEP 8)

  - `snake_case` for variables, functions, methods, modules.
  - `PascalCase` for classes.
  - Descriptive names; well-known initialisms are fine (e.g. `llm`, `asr`).

### 3.3. Type Hints (CRITICAL)

  - Target Python 3.10+. Use modern type hint syntax.
  - **DO:** Use `|` for unions (`str | None`).
  - **DON'T:** Use `Optional` / `List` / `Dict` from `typing`.
  - **DO:** Use built-in generics (`list[int]`, `dict[str, float]`).
  - All function and method signatures **MUST** have accurate type hints.

### 3.4. Docstrings & Comments (CRITICAL)

  - All public modules, functions, classes, and methods **MUST** have a
    docstring in English using **Google Python Style**.
  - Docstrings MUST include: summary, `Args:`, `Returns:`, optionally `Raises:`.
  - All other code comments must also be in English.
  - Logging strings follow the locale of the surrounding module (English by
    default; the persona-facing strings are localized separately in
    `prompts/`).

### 3.5. Logging

  - Use the `loguru` module.
  - Log messages in English, clear and informative; use emoji when helpful.

## 4. Architectural Principles

### 4.1. Dependency Management

  - Solve the problem with the standard library or existing dependencies first.
  - Add a new dependency only if it is well-maintained and has a compatible
    license. Prefer **optional** dependencies (extras) for things that should
    not be required by default (vector stores, MCP transports, …).
  - Use `uv add`/`uv run`, never `pip`.

### 4.2. Tool-Calling Subsystem (rebuilt here)

  - Text-protocol based (`<tool_call>…</tool_call>`) — vendor-agnostic.
  - New tools live under `src/lingxi_pet/agent/tools/` and register themselves
    via `build_default_registry` in `registry.py`.
  - The stream filter (`protocol.py`) MUST keep tolerating models that
    speak before calling, and non-standard closing tags. Do not regress this.
  - Tool results that contain raw paths, stack traces, or arguments MUST be
    scrubbed before they are ever passed to TTS — see `ToolTagScrubber`.

### 4.3. Cross-Platform Compatibility

  - All core logic MUST run on macOS, Windows and Linux.
  - Platform-specific or hardware-specific features MUST be optional; the
    app starts and runs core features even when those components are absent.