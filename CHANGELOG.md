# Changelog

All notable changes to **AI Companion Agent** are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **In-site search** — new `search_on_site(site, keyword)` tool, plus natural-language parsing in
  `open_website`: asking *"search Bilibili for cat videos"* now opens the site's own search results
  page. 25 built-in sites (Bilibili / YouTube / Zhihu / Weibo / Xiaohongshu / Taobao / GitHub /
  Stack Overflow / …) with Chinese + English aliases, domain forms and a web-search fallback for
  unknown sites (`src/lingxi_pet/agent/tools/builtin.py`).
- **Anti-hallucination prompt rule** — search / open / inspect requests must actually call a tool;
  the model may no longer claim *"already searched that for you"* without executing one.
- README rewritten (EN / CN, plus concise JP / KR) to document this project's own features —
  tool calling, companionship systems — instead of restating the upstream project.

### Fixed

- **Tool calls were silently dropped when the model prefixed text** before `<tool_call>` (e.g.
  *"Sure, opening that for you now.<tool_call>…"*). The pipeline judged it a plain reply and never
  executed the tool — which made `open_app` / `open_website` look broken. The stream filter now
  switches to tool mode mid-text, and the chat loop keys off successful parsing rather than the
  filter's mode judgement alone.
- **Non-standard tool-call closing tags** (e.g. DeepSeek's DSML special tokens) made parsing fail
  *and* leaked the raw protocol text into TTS. Parsing now extracts the first complete JSON object
  after the opening tag, and `strip_tool_blocks` / `ToolTagScrubber` strip non-standard closing
  tags as well.
- Refreshed stale tool lists in `config_templates/conf.*.yaml` and `DEV_DOC.md` §2.2 E; removed the
  dead `use_mcpp` / `mcp_enabled_servers` keys (the fork's MCP code is gone) and corrected the
  whitelist key name to `tools`.

### Planned

- Affinity visualization panel (history curve)
- Cross-platform desktop awareness (macOS / Linux)
- Optional vector-store backend for long-term memory
- Short-term memory summaries for proactive chat

## [1.1.0] — 2026-09-21

Companionship systems release. This version turns the upstream Open-LLM-VTuber foundation into a
full desktop-companion experience.

### Added

- **Pet mood (emotion loop)** — `src/lingxi_pet/pet_mood.py`: chat events
  (`start` / `end` / `error` / `user_idle`) drive a mood state machine that both colors the LLM
  tone and broadcasts `pet-mood` events to the frontend for Live2D expression switching.
- **Natural-language reminders** — `src/lingxi_pet/reminder_scheduler.py`: parses expressions such
  as *"remind me in half an hour"*, *"tomorrow at 3pm"*, *"every Monday at 9am"*, schedules them in
  a background task, persists them per character, and injects the active list into the prompt.
- **XP / levels / achievements** — `src/lingxi_pet/xp_system.py`: rewards messages, head-pats,
  finished reminders and focus minutes; broadcasts `xp-event` on level-up / achievement unlock.
- **Desktop awareness** — `src/lingxi_pet/desktop_awareness.py`: reads the foreground app, window
  title and mouse region on Windows via `ctypes`, sampled by a background thread and injected into
  the prompt.
- **Long-term memory** — `src/lingxi_pet/long_term_memory.py`: per-character fact store with
  automatic extraction of *identity / preference / task / relationship* facts and keyword-overlap
  recall (no extra dependencies, no token cost).
- **Affinity system** — `src/lingxi_pet/affinity.py`: six-tier rule-based relationship model.
- **Proactive chat** — `src/lingxi_pet/conversations/proactive.py`: idle-triggered conversation with
  quiet hours, cooldowns and a non-repeating prompt pool.
- **Tool calling** — `src/lingxi_pet/agent/tools/`: vendor-agnostic `<tool_call>` text protocol plus
  built-in tools (weather, reminders, music, desktop file access).
- **Desktop-pet launcher** — `desktop_pet.py` + one-click Windows scripts.
- **Subtitle / command broadcast** — `/ws/subtitles` WebSocket channel and `command_client.py`.
- **REST endpoints** — `/api/affinity`, `/api/pet-mood`, `/api/xp`, `/api/reminders` (GET/POST),
  `/api/reminders/{id}` (DELETE), `/api/desktop`.
- **Live2D motion system** — `model_dict.json` `motionMap` + `[motion:tag]` writing convention.
- **Multi-section system prompt** — `BasicMemoryAgent.set_extra_prompt_section(key, content)` so
  state subsystems no longer overwrite each other's prompt blocks.
- **Project tooling** — `.editorconfig`, `.dockerignore`, ruff configuration, GitHub issue/PR
  templates and CI workflow.

### Changed

- Package renamed `open_llm_vtuber` → `lingxi_pet`; display name → **AI Companion Agent**.
- `pyproject.toml`: full project metadata (authors, keywords, classifiers, URLs); `ruff` and
  `pre-commit` moved to the `dev` optional-dependency group.
- `dockerfile` rewritten to use `uv` + `pyproject.toml` + `run_server.py`.
- README rewritten as a bilingual portfolio document.

### Fixed

- **Affinity prompt injection clobbering** other subsystems' prompt sections — solved by the
  multi-section prompt mechanism.
- Missing `from typing import Any` in `websocket_handler.py` which prevented the module from loading.
- Persistence directories (`xp_state/`, `reminders/`) resolving to the process CWD and polluting the
  working directory — now resolved relative to the project root.
- `/asr` route hard-coding a 44-byte WAV header, which truncated files with extended `fmt` chunks —
  now parses the RIFF header and scans for the `data` chunk.
- `run_server.py` never calling `start()` on the reminder scheduler / desktop awareness services.
- `run_server.py` passing the config object positionally to `desktop_awareness.configure()`, which is
  keyword-only — desktop awareness silently failed to start (`configure() takes 0 positional arguments`).
  It now unpacks the config and honors the `enabled` switch.
- **Startup crash in `sherpa_onnx_asr`** — `sherpa-onnx` 1.11+ wheels bundle an ONNX Runtime that requests
  API version 28, which the available build does not support (`only API versions [1, 17] are supported`),
  aborting the process during ASR init. Pinned to `>=1.10.39,<1.11` in `pyproject.toml`.

### Removed

- Upstream-only FOSSA license-scan workflow (requires a `fossaApiKey` secret).
- Backup/copy artifacts `run_server_0.py`, `tool_ours.py`, and `*_78.py` duplicates.

## [1.0.0] — Upstream base

Initial fork of [Open-LLM-VTuber v1.1.0](https://github.com/t41372/Open-LLM-VTuber) by Yi-Ting Chiu.
See the [`DEV_DOC.md`](DEV_DOC.md) for the original feature matrix.

[Unreleased]: https://github.com/half-baked/AI-Companion-Agent/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/half-baked/AI-Companion-Agent/releases/tag/v1.1.0
[1.0.0]: https://github.com/t41372/Open-LLM-VTuber
