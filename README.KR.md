<div align="center">
  <img src="./assets/banner.jpg" alt="AI Companion Agent" width="100%" />

  <h1>AI Companion Agent</h1>

  <p>
    <strong>듣고, 기억하고, 감정을 가지며, 실제로 PC를 조작할 수 있는 데스크톱 AI 동반자</strong><br/>
    실시간 음성 대화 · 도구 호출（사이트 내 검색 / 앱 실행 / 파일 탐색 / 화면 인식）·<br/>
    투명 데스크톱 펫 모드 · 호감도 · 장기 기억 · 자연어 리마인더 · XP 와 업적
  </p>

  <p>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?logo=opensourceinitiative&logoColor=white" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/Tools-16%20built--in-8A2BE2" alt="Built-in tools">
    <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome"></a>
  </p>

  <p>
    <a href="README.md">English</a> · <a href="README.CN.md">简体中文</a> · <a href="README.JP.md">日本語</a> · <b>한국어</b>
  </p>

  <p>
    📖 <b>전체 기능 설명은 영어 / 중국어 README를 참고하세요</b> ——
    <a href="README.CN.md">README.CN.md</a>（中文） / <a href="README.md">README.md</a>（English）
  </p>
</div>

---

## ✨ 무엇인가요?

**AI Companion Agent** 는 거대 언어 모델을 **당신의 데스크톱에 사는 캐릭터**로 만들어 줍니다.
이야기를 듣고, 말한 내용을 기억하고, 감정을 가지며, 부탁하면 **실제로 PC를 조작합니다** —
사이트 내 검색, 앱 실행, 파일 찾기, 화면을 보고 답하기까지.

음성 · Live2D 기반은 [Open-LLM-VTuber v1.1.0](https://github.com/t41372/Open-LLM-VTuber) 을
사용하지만, **"동반자 시스템"과 "도구 호출" 두 계층은 본 프로젝트가 직접 구현**한 것입니다.

> LLM（Ollama / llama.cpp）, ASR（sherpa-onnx / Faster-Whisper）, TTS（GPT-SoVITS / MeloTTS / CosyVoice）,
> Live2D 아바타 — 모두 **완전 오프라인**으로 실행할 수 있고, 클라우드 API로 전환할 수도 있습니다.

## 🔍 본 프로젝트가 추가한 것

| 업스트림 Open-LLM-VTuber | 본 프로젝트에서 추가 / 재작성 |
|---|---|
| 음성 입출력（ASR / TTS / VAD） | 🧩 **도구 호출**: 벤더 비종속 `<tool_call>` 프로토콜 + 16개 내장 도구 |
| Live2D 아바타와 립싱크 | 🖥️ **실제 PC 조작**: 사이트 내 검색, 앱 실행, 데스크톱 파일, 화면 인식 |
| Web UI / WebSocket 기반 | 💗 호감도（6단계 관계 모델） |
| LLM 어댑터 계층 | 🧠 장기 기억（규칙 기반 사실 추출과 회상） |
| 다중 캐릭터 설정 / 번역 | ⏰ 자연어 리마인더, 🎭 감정 상태 머신, 📈 XP · 업적, 🖥️ 데스크톱 인식, 🗣️ 먼저 말 걸기, 🪟 투명 펫 모드 |

## 🔧 도구 호출（16개）

`search_on_site`（**사이트 내 검색**: Bilibili / 知乎 / 淘宝 / GitHub 등 25개 사이트）·
`open_website` · `open_app` · `get_desktop_info` · `list_desktop_files` ·
`find_latest_file` · `read_desktop_text_file` · `open_desktop_file` · `look_at_screen` ·
`remember_fact` · `recall_memory` · `forget_memory` · `set_reminder` · `list_reminders` ·
`play_music` · `get_weather`

```text
사용자　　B站에서 고양이 영상 검색해줘
캐릭터　　（search_on_site 호출 → B站 검색 결과 페이지 열기）
　　　　　B站에서 "고양이 영상"을 열어뒀어～
```

```yaml
character_config:
  agent_config:
    agent_settings:
      basic_memory_agent:
        enable_tools: true      # 기본값 False（명시적으로 켜야 함）
        max_tool_rounds: 3
```

## 🚀 빠른 시작

```bash
# 1. 의존성 설치（uv: https://docs.astral.sh/uv/）
uv sync

# 2. 설정 파일 생성
cp config_templates/conf.default.yaml conf.yaml
# 중국어: cp config_templates/conf.ZH.default.yaml conf.yaml

# 3. 서버 실행
uv run run_server.py
# → http://127.0.0.1:12393
```

Windows 에서는 `启动AI桌宠.bat` 을 더블클릭하면 투명 · 항상 위 데스크톱 펫으로 실행됩니다.

| URL | 모드 |
|---|---|
| `http://127.0.0.1:12393/` | 웹 모드 |
| `http://127.0.0.1:12393/pet` | 데스크톱 펫（투명 배경） |
| `http://127.0.0.1:12393/web-tool` | ASR / TTS 디버그 도구 |

## 📜 라이선스

- 본 프로젝트는 **MIT 라이선스**입니다 —— [`LICENSE`](LICENSE).
- 음성 / Live2D 기반은 [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber)（작성자
  [Yi-Ting Chiu](https://github.com/t41372), MIT）입니다. 동반자 시스템과 도구 호출은 본 프로젝트의 구현입니다.
- 동봉된 **Live2D 샘플 모델**은 Live2D Inc. 가 별도로 라이선스하며,
  본 프로젝트의 MIT 라이선스 대상이 **아닙니다** —— [`LICENSE-Live2D.md`](LICENSE-Live2D.md).
