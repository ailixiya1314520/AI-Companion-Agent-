<div align="center">

  <h1>AI Companion Agent · 灵犀桌宠</h1>

  <p>
    <strong>A desktop companion that listens, remembers, feels — and actually operates your computer.</strong><br/>
    Real-time voice chat · tool calling (search / launch apps / read files / see your screen) ·<br/>
    transparent desktop-pet mode · affinity · long-term memory · natural-language reminders ·<br/>
    pet mood · XP &amp; achievements
  </p>

  <p>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python"></a>
    <a href="#"><img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6?logo=windows&logoColor=white" alt="Platform"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?logo=opensourceinitiative&logoColor=white" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/Tools-16%20built--in-8A2BE2" alt="Built-in tools">
    <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/Code%20style-ruff-261230?logo=ruff&logoColor=white" alt="Ruff"></a>
    <img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome">
  </p>

  <p>
    <b>English</b> · <a href="README.CN.md">简体中文</a> ·
    <a href="DEV_DOC.md">Developer Docs</a>
  </p>
</div>

---

## ✨ What is this?

**AI Companion Agent** turns a large language model into a character that actually *lives on your
desktop*: it listens, remembers what you told it, has a mood — and when you ask, it **really does
things on your machine**: searching sites, launching apps, finding files, taking a look at your screen.

> Everything can run **fully offline** on your own machine: local LLM (Ollama / llama.cpp),
> local ASR (sherpa-onnx / Faster-Whisper), local TTS (GPT-SoVITS / MeloTTS / CosyVoice) and a
> **Live2D** avatar. Or point it at cloud APIs if you prefer.

---

## 🛠️ Modifications & optimizations (what was rebuilt here)

Everything below lives in `src/lingxi_pet/` and is what this fork actually changed:

| Area | What was redesigned |
|---|---|
| 🔧 **Tool-calling subsystem** | A vendor-agnostic `<tool_call>…</tool_call>` text protocol, a registry with safe execution, and **16 built-in tools** (`search_on_site`, `open_app`, `open_website`, `look_at_screen`, `remember_fact` …). Models do not need any provider's function-calling API. |
| 🛡️ **Robustness fixes baked into the protocol** | The stream filter tolerates models that *talk before* calling a tool, as well as **non-standard closing tags**, so "I'll do it for you" actually executes the tool. Tool-result payloads are scrubbed before TTS — the user never hears raw paths or JSON. |
| 🖥️ **Real computer actions** | In-site search across 25+ sites (Bilibili / Zhihu / GitHub / Taobao …), `open_app` with multi-source lookup (Start menu → registry → install dirs → PATH), desktop file tools that respect OneDrive redirection, screen vision through `look_at_screen`. |
| 💗 **Affection & mood** | Six-tier relationship model, a mood state machine driven by chat events, XP / levels / achievements, and proactive chat with quiet hours / cooldowns. |
| 🧠 **Persistent memory** | Per-character long-term memory with a zero-dep default backend (JSON + keyword recall). Auto-extracts `identity / preference / task / relationship` facts and recalls the relevant ones into the prompt. |
| 🪟 **One-click desktop-pet launcher** | Frameless window pinned to the bottom-right, always on top, transparent background; Live2D expressions switch in response to mood events. |
| 📐 **Multi-section system prompt** | Each state subsystem writes into its own named section (`set_extra_prompt_section(key, …)`), so adding a new subsystem never clobbers the others. |
| 🧪 **Quality-of-life fixes** | Duplicated consecutive messages caused by interrupt + retry are compacted before sending; prompt-level "must actually call a tool" mandate prevents hallucinated success; safer defaults for tool error messages. |

The voice I/O stack (ASR / TTS / VAD), Live2D playback and the LLM adapters are kept as the
production-tested foundation this project is built on top of — the only place they are credited
is the License section at the bottom of this file.

---

## 🔧 Tool calling: the character can really use your computer

This is the core capability of this project. The character does not merely *say* it will help —
it opens the browser, launches the app, reads the file, and looks at your screen.

### How it works

A **vendor-agnostic text protocol**, so no provider-specific function-calling API is required:

```text
model emits:  <tool_call>{"name": "search_on_site", "arguments": {"site": "bilibili", "keyword": "cat videos"}}</tool_call>
         ↓  stream detection → parsing → execution
system feeds: <tool_result>...</tool_result>
         ↓
model emits:  a natural-language confirmation (the user never sees the protocol text)
```

- The stream filter tolerates the model *talking before* it calls a tool, as well as **non-standard
  closing tags** — no more "I'll do it for you" and then nothing happens.
- Strict silence rule: protocol text and raw tool output are never spoken to the user.
- Prompt-level mandate: search / open / inspect requests **must** actually call a tool; claiming
  "already searched that for you" without a call is forbidden.

### Built-in tools (16)

| Tool | Purpose |
|---|---|
| `search_on_site(site, keyword)` | **In-site search**: search within Bilibili / Zhihu / Taobao / GitHub and 25+ sites, then open the result page |
| `open_website(target)` | Open a URL; also understands phrases like "search Bilibili for cat videos", or falls back to web search |
| `open_app(app_name)` | Launch a local app (Start-menu shortcut → registry App Paths → common install dirs → PATH) |
| `get_desktop_info()` | Desktop path + top-level item count (OneDrive redirection aware) |
| `list_desktop_files(keyword, file_type, limit, subfolder)` | List desktop files by keyword / type, newest first |
| `find_latest_file(keyword, file_type)` | Find the most recently modified matching file on the desktop |
| `read_desktop_text_file(file_name, max_chars)` | Read a desktop text file (txt / md / json / py / csv…) |
| `open_desktop_file(file_name)` | Open a desktop file/folder with the system default program |
| `look_at_screen(question)` | Screenshot → vision model, e.g. "what is this error on my screen?" |
| `remember_fact(text, category)` | Write a fact into long-term memory (identity / preference / task / relationship) |
| `recall_memory(query, top_k)` | Search long-term memory |
| `forget_memory(keyword)` | Delete a memory entry |
| `set_reminder(text)` / `list_reminders()` | In-process reminders (a persistent, natural-language scheduler also exists) |
| `play_music(genre)` | Open a chill / rock / pop playlist |
| `get_weather(city)` | Weather lookup (demo data — swap in a real API) |

### Sites supported by in-site search

`Bilibili` · `YouTube` · `Douyin` · `Zhihu` · `Weibo` · `Xiaohongshu` · `Douban` · `Baidu Tieba` ·
`Taobao` · `JD` · `GitHub` · `Gitee` · `Stack Overflow` · `CSDN` · `Juejin` · `PyPI` · `Baidu` ·
`Google` · `Bing` · `DuckDuckGo` · `Wikipedia` · `X (Twitter)` · `Toutiao` · `NetEase Music` · `QQ Music`

Site names accept Chinese and English aliases (`B站` / `哔哩哔哩` / `小破站` / `bilibili.com` all work).
Unknown sites automatically fall back to a web search.

### Example dialogue

```text
You       search Bilibili for cat videos
Pet       (calls search_on_site → browser opens Bilibili results for "cat videos")
          Done — I opened the Bilibili results for you, have a look!

You       look up "how to learn Python" on Zhihu
Pet       (calls search_on_site → Zhihu search page)

You       open the calculator
Pet       (calls open_app → the app starts)

You       what does this error on my screen mean?
Pet       (calls look_at_screen → screenshots and explains)

You       remember that I don't eat cilantro
Pet       (calls remember_fact — survives restarts)
```

### Enabling it

```yaml
character_config:
  agent_config:
    agent_settings:
      basic_memory_agent:
        enable_tools: true          # master switch (default: False)
        max_tool_rounds: 3          # max "call → feed back → regenerate" rounds per turn
        # tools:                    # optional whitelist; omit to enable all 16
        #   - search_on_site
        #   - open_app
        #   - look_at_screen
```

---

## 🧩 Companionship systems

| | |
|---|---|
| 🎭 **Emotion loop** | Chat events (start / end / error / idle) drive a live **mood state machine** that both colors the LLM's tone *and* switches Live2D expressions in real time. |
| 🧠 **Long-term memory** | Per-character fact store that auto-extracts *identity / preference / task / relationship* facts and recalls the relevant ones into the prompt — **zero extra dependencies, zero token cost** by default. |
| ⏰ **Natural-language reminders** | Say *"remind me to call mom in half an hour"* or *"every Monday at 9am"* — parsed, scheduled, persisted, and delivered as a natural spoken reminder. |
| 📈 **XP / levels / achievements** | Every message, head-pat, finished reminder and focus minute earns XP. Level-ups unlock achievements and broadcast events the frontend can render. |
| 🖥️ **Desktop awareness** | Reads the foreground app, window title and mouse region (Windows), so the character knows whether you are coding, watching a video, or slacking off. |
| 💗 **Affinity system** | A six-tier relationship model (`Stranger → Love`) that shapes the character's tone — rule-based, not a black box. |
| 🗣️ **Proactive chat** | When you go quiet, the character speaks up on its own schedule — with quiet hours, cooldowns and a non-repeating prompt pool. |
| 🪟 **Transparent pet mode** | Frameless window pinned to the bottom-right, always on top, double-click a `.bat` and it's running. |

## 👀 Demo

| App mode | With an IDE |
|:---:|:---:|
| ![](./assets/i1_app_mode.jpg) | ![](./assets/i2_pet_vscode.jpg) |
| **Desktop pet mode** | **Web mode** |
| ![](./assets/i4_pet_desktop.jpg) | ![](./assets/i3_browser_world_fun.jpg) |

---

## 🚀 Quick Start

### Option A — One-click desktop pet (Windows, recommended)

Double-click one of the scripts in the project root:

```text
启动AI桌宠.bat          # normal launch (no console window)
启动AI桌宠-调试.bat      # debug launch (console visible)
```

The launcher will start the backend, open the frontend in a frameless app window, snap the pet to
the bottom-right corner and keep it on top. See [`desktop_pet.py`](desktop_pet.py).

### Option B — Manual

```bash
# 1. Install dependencies (uv == https://docs.astral.sh/uv/)
uv sync

# 2. Create your config from the template
cp config_templates/conf.default.yaml  conf.yaml   # English
# cp config_templates/conf.ZH.default.yaml conf.yaml   # Chinese
# Windows: copy config_templates\conf.default.yaml conf.yaml

# 3. Start the server
uv run run_server.py
# → http://127.0.0.1:12393
```

Then open:

| URL | Mode |
|---|---|
| `http://127.0.0.1:12393/` | Web mode |
| `http://127.0.0.1:12393/pet` | Desktop-pet mode (transparent background) |
| `http://127.0.0.1:12393/web-tool` | ASR / TTS debugging tool |

### CLI reference

```bash
uv run run_server.py --verbose        # verbose logging
uv run run_server.py --hf_mirror      # use the HuggingFace mirror for model downloads
uv run desktop_pet.py --port 12393    # launch desktop pet on a custom port
uv run desktop_pet.py --no-pin        # do not keep the window always-on-top
uv run desktop_pet.py --browser "C:\Path\To\msedge.exe"
```

> **Remote access:** the browser microphone only works in a *secure context* (HTTPS or
> `localhost`). To access from another device, put the server behind an HTTPS reverse proxy.

---

## 🧠 How it works

### Request pipeline

```text
 🎤 mic / ⌨️ text
        │
        ▼
 ┌──────────────┐   ┌──────────────────────── personality & state ───────────────────────┐
 │     VAD      │   │                                                                     │
 │  (Silero)    │   │   base persona prompt                                               │
 └──────┬───────┘   │   ├─ 💗 affinity      (relationship tier → tone guidance)           │
        │           │   ├─ 🧠 long-term     (recalled facts)                                │
        ▼           │   ├─ 🎭 pet_mood      (current emotion)                               │
 ┌──────────────┐   │   ├─ ⏰ reminders     (active to-do list)                            │
 │     ASR      │   │   ├─ 🖥️ desktop       (foreground app + mouse region)               │
 │ (sherpa/     │   │   └─ 🔧 tools         (available tool descriptions)                  │
 │  whisper…)   │   └────────────────────────────┬────────────────────────────────────────┘
 └──────┬───────┘                                │
        │              ┌──────────────────────────▼──────────────────────────┐
        └─────────────▶│              BasicMemoryAgent (LLM)                 │
                       │   multi-section system prompt · tool-call loop      │
                       └──────────────────────────┬──────────────────────────┘
                                                  │ streaming tokens
                       ┌──────────────────────────▼──────────────────────────┐
                       │  sentence split → actions → display → TTS filter    │
                       └──────────────────────────┬──────────────────────────┘
                                                  │
        ┌─────────────────────────────────────────┼───────────────────────────────────┐
        ▼                     ▼                    ▼                   ▼                ▼
   🔊 TTS (edge/        🎭 Live2D           📝 chat history      ⏰ reminders      📈 XP events
   GPT-SoVITS/…)     expression + motion     persistence         scheduler        → frontend
```

Two key design tricks:

1. **Multi-section system prompt** — every "state" subsystem writes into its **own named section**
   (`set_extra_prompt_section(key, content)`), so adding a new subsystem never clobbers the others.
2. **Tool-call loop** — the model emits `<tool_call>` → we execute it → feed back `<tool_result>` →
   the model produces a natural-language confirmation, up to `max_tool_rounds` rounds.
   See [`DEV_DOC.md`](DEV_DOC.md).

### Project layout

```text
.
├── run_server.py              # backend entry point (also starts background services)
├── desktop_pet.py             # Windows desktop-pet launcher
├── command_client.py          # subtitle/command listener client
├── upgrade.py                 # backup + stash + pull + merge helper
│
├── src/lingxi_pet/            # main package
│   ├── server.py              # WebSocketServer
│   ├── routes.py              # FastAPI routes (incl. /pet, /ws/subtitles)
│   ├── websocket_handler.py   # WS business loop + event broadcasting
│   │
│   ├── agent/tools/           # tool-calling subsystem (16 built-in tools)
│   │   ├── protocol.py        #   text protocol: detect / parse / feed back / scrub
│   │   ├── registry.py        #   tool registry + safe execution
│   │   ├── builtin.py         #   search / apps / music / weather / reminders
│   │   ├── desktop.py         #   desktop file access
│   │   ├── vision.py          #   screenshot vision
│   │   └── memory.py          #   long-term memory access
│   │
│   ├── conversations/         # conversation orchestration (incl. proactive.py)
│   ├── asr/  tts/  vad/       # pluggable engines
│   │
│   ├── affinity.py            # 💗 affinity
│   ├── long_term_memory.py    # 🧠 long-term memory
│   ├── pet_mood.py            # 🎭 emotion loop
│   ├── reminder_scheduler.py  # ⏰ natural-language reminders
│   ├── xp_system.py           # 📈 XP / levels / achievements
│   └── desktop_awareness.py   # 🖥️ desktop perception
│
├── config_templates/          # default config templates
├── characters/                # character presets
├── prompts/                   # prompt templates
├── live2d-models/             # put your own Live2D models here (not included in this repo)
└── web_tool/                  # browser ASR/TTS debug tool
```

---

## 🛠️ Tech Stack

| Layer | Choices |
|---|---|
| **Language** | Python 3.10–3.12 |
| **Web** | FastAPI · Uvicorn · native WebSocket |
| **LLM** | OpenAI-compatible · Claude · Ollama · llama.cpp · Gemini · DeepSeek · … |
| **Tool calling** | Custom text protocol + registry (no vendor API lock-in) |
| **ASR** | sherpa-onnx · FunASR · Faster-Whisper · Whisper.cpp · Groq · Azure |
| **TTS** | Edge TTS · GPT-SoVITS · MeloTTS · CosyVoice · Bark · Fish Audio · Azure |
| **VAD** | Silero VAD |
| **Avatar** | Live2D Cubism 2 / 3 (expressions + body motions) |
| **Tooling** | uv · ruff · pre-commit · GitHub Actions |

---

## ⚙️ Configuration

All behavior is driven by `conf.yaml` (generated from `config_templates/`). Highlights:

```yaml
character_config:
  # 🔧 Tool calling — search / launch apps / see the screen / manage files
  agent_config:
    agent_settings:
      basic_memory_agent:
        enable_tools: true       # default False, opt-in
        max_tool_rounds: 3

  # 💗 Affinity — rule-based relationship tiers
  affinity_config:
    enabled: true

  # 🧠 Long-term memory — auto fact extraction + recall
  long_term_memory_config:
    enabled: true
    auto_extract: true

  # 🎭 Emotion loop — chat events → mood → Live2D expression
  pet_mood_config:
    enabled: true

  # ⏰ Natural-language reminders
  reminder_config:
    enabled: true

  # 📈 XP / levels / achievements
  xp_config:
    enabled: true

  # 🖥️ Desktop awareness (Windows)
  desktop_awareness_config:
    enabled: true
    poll_interval: 2.0
    blocked_substrings: ["password", "private"]
```

Every subsystem can be toggled independently and degrades gracefully when disabled.
Full schema lives in `src/lingxi_pet/config_manager/`.

### Data & state

| Path | Contents | Reset by |
|---|---|---|
| `conf.yaml` | your configuration | re-copy from template |
| `affinity_state/<conf_uid>.json` | relationship progress | deleting the file |
| `long_term_memory/<conf_uid>.json` | learned facts | deleting the file |
| `xp_state/<conf_uid>.json` | XP / level / achievements | deleting the file |
| `reminders/<conf_uid>.json` | scheduled reminders | deleting the file |
| `chat_history/<conf_uid>/` | conversation logs | deleting the folder |

> None of these are tracked by git — they are local data only.

---

## 🔌 HTTP & WebSocket API

| Endpoint | Kind | Description |
|---|---|---|
| `/` | Web | Web UI |
| `/pet` | Web | Desktop-pet UI (transparent background) |
| `/client-ws` | WS | Main business channel (also pushes `pet-mood` / `xp-event`) |
| `/ws/subtitles` | WS | Read-only broadcast (subtitles / commands) |
| `/tts-ws` | WS | TTS service |
| `/api/affinity` | GET | Affinity snapshot |
| `/api/pet-mood` | GET | Current mood snapshot |
| `/api/xp` | GET | XP / level / achievements snapshot |
| `/api/reminders` | GET / POST | List / create reminders |
| `/api/reminders/{id}` | DELETE | Cancel a reminder |
| `/api/desktop` | GET | Desktop-awareness snapshot |
| `/asr` | POST | Transcribe an uploaded audio file |

---

## 🧭 Future directions

These were prioritized by cross-checking what is already implemented here against the current
state of the broader AI-agent ecosystem in 2026 (MCP standardisation, hybrid retrieval, real-time
voice, local-first privacy, self-evolving agents). Each row names the modules it extends so the
plan stays concrete.

| # | Direction | Why now | Modules it touches |
|---|---|---|---|
| 1 | **🔌 MCP (Model Context Protocol) interop** | MCP is now the de facto standard for LLM ↔ tool integration (Anthropic → Linux Foundation). Exposing our `agent/tools/` as an MCP server makes every tool usable from Claude Desktop / Cursor / other MCP clients, and conversely lets us register third-party MCP servers as more tools. | `agent/tools/` (registry) + `mcpp/` skeleton already in tree |
| 2 | **🧠 Hybrid retrieval for long-term memory** | Keyword-only recall (the current default) breaks down once memory grows past a few hundred facts. The 2026 production pattern is **SQLite FTS5 + local embeddings fused via RRF**, behind an optional `pip install` so the zero-dep default still works. | `long_term_memory.py` (new `HybridMemoryBackend`) |
| 3 | **🎙️ Real-time full-duplex voice** | Today's pipeline is ASR → LLM → TTS in separate turns. Streaming chunked TTS with VAD-driven turn-taking and partial-response interruption can cut perceived latency significantly, matching the end-to-end < 500 ms target. | `asr/` + `tts/` + `vad/` + `conversations/single_conversation.py` |
| 4 | **📷 Vision as proactive trigger** | `look_at_screen` is currently reactive. Extending it to a low-frequency background loop lets the character notice events on its own (build error, git push complete, browser tab idle) and speak up — without the user prompting. | `look_at_screen` + `conversations/proactive.py` |
| 5 | **🧩 Local plugin / extension ecosystem** | A Python entry-point based plugin loader (`pip install ai-companion-plugin-xxx`) plus a `plugin.json` manifest declaring required capabilities turns this project into a Live2D **desktop agent OS**: third parties ship their own tools / moods / Live2D models without forking the repo. | new `src/lingxi_pet/plugins/` + `agent/tools/registry.py` |
| 6 | **🌀 Self-evolving personality loop** | Close the loop between **XP ↔ affinity ↔ mood ↔ long-term memory ↔ proactive prompt selection**: each interaction reinforces personality, and the next interaction is coloured by the accumulated preference vector. Aligns with the 2026 view that agents should *self-evolve* with the user rather than reset on each turn. | `xp_system.py` + `affinity.py` + `pet_mood.py` + `long_term_memory.py` |

See [`DEV_DOC.md`](DEV_DOC.md) for the design notes behind each of these.

---

## 🤝 Contributing

Contributions are welcome! In short: run `uv sync --extra dev`, keep `ruff` clean,
and describe your change clearly in the PR.

## 🔒 Security notes

Never commit `conf.yaml`, API keys or personal data — `.gitignore` already covers
the common cases.

> ⚠️ Tool calling gives the character the ability to **act on your machine** (launch apps, read/write
> desktop files, take screenshots). Only enable `enable_tools` with characters and prompts you trust,
> and use the `tools` whitelist to narrow permissions.

## 📜 License & Credits

- This project is released under the **MIT License** — see [`LICENSE`](LICENSE).
- The voice / Live2D foundation is derived from
  [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber) by
  [Yi-Ting Chiu](https://github.com/t41372) (MIT); the **companionship systems,
  tool-calling subsystem and desktop-pet UX** in this repository are
  implemented in this project.
- Bundled **Live2D sample models** are licensed separately by Live2D Inc. and are **not**
  covered by this project's MIT license — see [`LICENSE-Live2D.md`](LICENSE-Live2D.md).

### Third-Party Licenses — Live2D Sample Models Notice

This project includes Live2D sample models provided by Live2D Inc. These assets are licensed
separately under the [Live2D Free Material License Agreement](https://www.live2d.jp/en/terms/live2d-free-material-license-agreement/)
and the [Terms of Use for Live2D Cubism Sample Data](https://www.live2d.com/eula/live2d-sample-model-terms_en.html).
For commercial use (especially by medium or large enterprises) additional licensing may apply.

<div align="center">
  <sub>Built with ❤️ for people who want their desktop to feel a little less empty.</sub>
</div>