<div align="center">
  <img src="./assets/banner.jpg" alt="AI Companion Agent" width="100%" />

  <h1>AI Companion Agent</h1>

<<<<<<< HEAD
  <p>
    <strong>A voice-interactive desktop companion with a Live2D avatar.</strong><br/>
    Real-time voice chat · visual perception · transparent desktop-pet mode ·<br/>
    affinity · long-term memory · natural-language reminders · pet mood · XP &amp; achievements
  </p>

  <p>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python"></a>
    <a href="#"><img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6?logo=windows&logoColor=white" alt="Platform"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?logo=opensourceinitiative&logoColor=white" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/Status-Active%20Development-orange" alt="Status">
    <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/Code%20style-ruff-261230?logo=ruff&logoColor=white" alt="Ruff"></a>
    <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome"></a>
  </p>
=======
[![GitHub release](https://img.shields.io/github/v/release/Open-LLM-VTuber/Open-LLM-VTuber)](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/releases) 
[![license](https://img.shields.io/github/license/Open-LLM-VTuber/Open-LLM-VTuber)](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/blob/master/LICENSE) 
[![CodeQL](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/actions/workflows/codeql.yml/badge.svg)](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/actions/workflows/codeql.yml)
[![Ruff](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/actions/workflows/ruff.yml/badge.svg)](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/actions/workflows/ruff.yml)
[![Docker](https://img.shields.io/badge/Open-LLM-VTuber%2FOpen--LLM--VTuber-%25230db7ed.svg?logo=docker&logoColor=blue&labelColor=white&color=blue)](https://hub.docker.com/r/Open-LLM-VTuber/open-llm-vtuber) 
[![QQ User Group](https://img.shields.io/badge/QQ_User_Group-792615362-white?style=flat&logo=qq&logoColor=white)](https://qm.qq.com/q/ngvNUQpuKI)
[![Static Badge](https://img.shields.io/badge/Join%20Chat-Zulip?style=flat&logo=zulip&label=Zulip(dev-community)&color=blue&link=https%3A%2F%2Folv.zulipchat.com)](https://olv.zulipchat.com)

> **📢 v2.0 Development**: We are focusing on Open-LLM-VTuber v2.0 — a complete rewrite of the codebase. v2.0 is currently in its early discussion and planning phase. We kindly ask you to refrain from opening new issues or pull requests for feature requests on v1. To participate in the v2 discussions or contribute, join our developer community on [Zulip](https://olv.zulipchat.com). Weekly meeting schedules will be announced on Zulip. We will continue fixing bugs for v1 and work through existing pull requests.
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

  <p>
    <b>English</b> · <a href="README.CN.md">简体中文</a> ·
    <a href="DEV_DOC.md">Developer Docs</a> ·
    <a href="CHANGELOG.md">Changelog</a>
  </p>
</div>

<<<<<<< HEAD
---
=======
[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/Open-LLM-VTuber/Open-LLM-VTuber)

ENGLISH README | [中文 README](./README.CN.md) | [한국어 README](./README.KR.md) | [日本語 README](./README.JP.md)
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

## ✨ What is this?

<<<<<<< HEAD
**AI Companion Agent** turns a large language model into a character that actually *lives on your
desktop*. It is not just a chatbot with a voice — it is a companion that remembers you, notices
what you are doing, gets in the mood, hands out XP when you show up, and reminds you to take a
break.
=======
<a href="https://trendshift.io/repositories/27063" target="_blank"><img src="https://trendshift.io/api/badge/repositories/27063" alt="Open-LLM-VTuber%2FOpen-LLM-VTuber | Trendshift" style="width: 250px; height: 55px;" width="250" height="55"/></a>

</h3>
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

Everything can run **fully offline** on your own machine: local LLM (Ollama / llama.cpp),
local ASR (sherpa-onnx / Faster-Whisper), local TTS (GPT-SoVITS / MeloTTS / CosyVoice) and a
**Live2D** avatar. Or you can point it at cloud APIs if you prefer.

> This project is a fork of [**Open-LLM-VTuber v1.1.0**](https://github.com/t41372/Open-LLM-VTuber)
> re-engineered around a **desktop-companion** use case. Original voice/Live2D foundation →
> this fork adds companionship systems on top. See [`DEV_DOC.md`](DEV_DOC.md) for the full diff.

### Why it stands out

| | |
|---|---|
| 🎭 **Emotion loop** | Chat events (start / end / error / idle) drive a live **mood state machine** that both colors the LLM's tone *and* switches Live2D expressions in real time. |
| 🧠 **Long-term memory** | Per-character fact store that auto-extracts *identity / preference / task / relationship* facts and recalls the relevant ones into the prompt — **zero extra dependencies, zero token cost**. |
| ⏰ **Natural-language reminders** | Say *"remind me to call mom in half an hour"* or *"every Monday at 9am"* — parsed, scheduled, persisted, and delivered as a natural spoken reminder. |
| 📈 **XP / levels / achievements** | Every message, head-pat, finished reminder and focus minute earns XP. Level-ups unlock achievements and broadcast events the frontend can render. |
| 🖥️ **Desktop awareness** | Reads the foreground app, window title and mouse region (Windows), so the character knows whether you are coding, watching a video, or slacking off. |
| 💗 **Affinity system** | A six-tier relationship model (`Stranger → Love`) that shapes the character's tone — rule-based, not a black box. |
| 🗣️ **Proactive chat** | When you go quiet, the character speaks up on its own schedule — with quiet hours, cooldowns and a non-repeating prompt pool. |
| 🧩 **Tool calling** | A vendor-agnostic `<tool_call>` text protocol plus built-in tools (weather, reminders, music, desktop file access). |

## 👀 Demo

<<<<<<< HEAD
| App mode | With an IDE |
=======
> :warning: If you want to run the server remotely and access it on a different machine, such as running the server on your computer and access it on your phone, you will need to configure `https`, because the microphone on the front end will only launch in a secure context (a.k.a. https or localhost). See [MDN Web Doc](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia). Therefore, you should configure https with a reverse proxy to access the page on a remote machine (non-localhost).



## ⭐️ What is this project?


**Open-LLM-VTuber** is a unique **voice-interactive AI companion** that not only supports **real-time voice conversations**  and **visual perception** but also features a lively **Live2D avatar**. All functionalities can run completely offline on your computer!

You can treat it as your personal AI companion — whether you want a `virtual girlfriend`, `boyfriend`, `cute pet`, or any other character, it can meet your expectations. The project fully supports `Windows`, `macOS`, and `Linux`, and offers two usage modes: web version and desktop client (with special support for **transparent background desktop pet mode**, allowing the AI companion to accompany you anywhere on your screen).

Although the long-term memory feature is temporarily removed (coming back soon), thanks to the persistent storage of chat logs, you can always continue your previous unfinished conversations without losing any precious interactive moments.

In terms of backend support, we have integrated a rich variety of LLM inference, text-to-speech, and speech recognition solutions. If you want to customize your AI companion, you can refer to the [Character Customization Guide](https://open-llm-vtuber.github.io/docs/user-guide/live2d) to customize your AI companion's appearance and persona.

The reason it's called `Open-LLM-Vtuber` instead of `Open-LLM-Companion` or `Open-LLM-Waifu` is because the project's initial development goal was to use open-source solutions that can run offline on platforms other than Windows to recreate the closed-source AI Vtuber `neuro-sama`.

### 👀 Demo
| ![](assets/i1.jpg) | ![](assets/i2.jpg) |
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5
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
cp config_templates/conf.ZH.default.yaml conf.yaml   # Chinese
# cp config_templates/conf.default.yaml  conf.yaml   # English
# Windows: copy config_templates\conf.ZH.default.yaml conf.yaml

# 3. Start the server
uv run run_server.py
# → http://127.0.0.1:12393
```

<<<<<<< HEAD
Then open:
=======
## 🤗 Want to contribute?
Checkout the [development guide](https://docs.llmvtuber.com/docs/development-guide/overview).


# 🎉🎉🎉 Related Projects
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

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

The key design trick: every "state" subsystem writes into its **own named section** of the
system prompt (`set_extra_prompt_section(key, content)`), so adding a new subsystem never
clobbers the others. See [`DEV_DOC.md` §2.2 N](DEV_DOC.md).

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
│   ├── routes.py              # FastAPI routes
│   ├── websocket_handler.py   # WS business loop + event broadcasting
│   ├── conversations/         # conversation orchestration
│   ├── agent/                 # agent + stateless LLM adapters + tools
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
├── web_tool/                  # browser ASR/TTS debug tool
└── OpenLLMVTuberPlugin/       # Unreal Engine 5 integration plugin
```

---

<<<<<<< HEAD
## 🛠️ Tech Stack
=======
## Contributors
Thanks our contributors and maintainers for making this project possible.

<a href="https://github.com/Open-LLM-VTuber/Open-LLM-VTuber/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=Open-LLM-VTuber/Open-LLM-VTuber" />
</a>
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

| Layer | Choices |
|---|---|
| **Language** | Python 3.10–3.12 |
| **Web** | FastAPI · Uvicorn · native WebSocket |
| **LLM** | OpenAI-compatible · Claude · Ollama · llama.cpp · Gemini · DeepSeek · … |
| **ASR** | sherpa-onnx · FunASR · Faster-Whisper · Whisper.cpp · Groq · Azure |
| **TTS** | Edge TTS · GPT-SoVITS · MeloTTS · CosyVoice · Bark · Fish Audio · Azure |
| **VAD** | Silero VAD |
| **Avatar** | Live2D Cubism 2 / 3 (expressions + body motions) |
| **Tooling** | uv · ruff · pre-commit · GitHub Actions |

---

<<<<<<< HEAD
## ⚙️ Configuration
=======
[![Star History Chart](https://api.star-history.com/svg?repos=Open-LLM-VTuber/open-llm-vtuber&type=Date)](https://star-history.com/#Open-LLM-VTuber/open-llm-vtuber&Date)
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

All behavior is driven by `conf.yaml` (generated from `config_templates/`). Highlights:

```yaml
character_config:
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

## 🗺️ Roadmap

- [ ] Affinity visualization panel (history curve)
- [ ] Promote desktop file tools from demo to real multi-turn retrieval
- [ ] Short-term memory summaries for proactive chat (avoid repeats)
- [ ] Cross-platform desktop awareness (macOS / Linux)
- [ ] Optional vector-store backend for long-term memory

---

## 🤝 Contributing

Contributions are welcome! Please read [`CONTRIBUTING.md`](CONTRIBUTING.md) first.
In short: run `uv sync --extra dev`, keep `ruff` clean, and open a PR using the template.

## 🔒 Security

Please see [`SECURITY.md`](SECURITY.md) for how to report vulnerabilities. Never commit
`conf.yaml`, API keys or personal data — `.gitignore` already covers the common cases.

## 📜 License & Credits

- This project is released under the **MIT License** — see [`LICENSE`](LICENSE).
- It is a fork of [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber) by
  [Yi-Ting Chiu](https://github.com/t41372) (MIT).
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
