<div align="center">
  <img src="./assets/banner.jpg" alt="AI Companion Agent" width="100%" />

  <h1>AI Companion Agent</h1>

  <p>
    <strong>聞いて、覚えて、感情を持ち、そして本当にあなたの PC を操作できるデスクトップ相棒 AI</strong><br/>
    リアルタイム音声対話 · ツール呼び出し（サイト内検索 / アプリ起動 / ファイル閲覧 / 画面認識）·<br/>
    透明デスクトップペットモード · 好感度 · 長期記憶 · 自然言語リマインダー · XP と実績
  </p>

  <p>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?logo=opensourceinitiative&logoColor=white" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/Tools-16%20built--in-8A2BE2" alt="Built-in tools">
    <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome"></a>
  </p>

  <p>
    <a href="README.md">English</a> · <a href="README.CN.md">简体中文</a> · <a href="README.KR.md">한국어</a> · <b>日本語</b>
  </p>

  <p>
    📖 <b>機能の詳細は英語版 / 中国語版の README を参照してください</b> ——
    <a href="README.CN.md">README.CN.md</a>（中文） / <a href="README.md">README.md</a>（English）
  </p>
</div>

---

## ✨ これは何？

**AI Companion Agent** は、大規模言語モデルを**あなたのデスクトップに住むキャラクター**に変えます。
話を聞き、伝えたことを覚え、感情を持ち、そして頼めば**本当に PC を操作します**——
サイト内を検索し、アプリを起動し、ファイルを探し、画面を覗いて答えます。

音声・Live2D の土台は [Open-LLM-VTuber v1.1.0](https://github.com/t41372/Open-LLM-VTuber) を
利用していますが、**「相棒システム」と「ツール呼び出し」の二層は本プロジェクトが独自に実装**したものです。

> LLM（Ollama / llama.cpp）、ASR（sherpa-onnx / Faster-Whisper）、TTS（GPT-SoVITS / MeloTTS / CosyVoice）、
> Live2D アバター —— すべて**完全オフライン**で動作可能。クラウド API に切り替えることもできます。

## 🔍 本プロジェクトが追加したもの

| 上流 Open-LLM-VTuber | 本プロジェクトで追加 / 再実装 |
|---|---|
| 音声入出力（ASR / TTS / VAD） | 🧩 **ツール呼び出し**：ベンダー非依存の `<tool_call>` プロトコル + 16 個の組み込みツール |
| Live2D アバターとリップシンク | 🖥️ **実際の PC 操作**：サイト内検索、アプリ起動、デスクトップファイル、画面認識 |
| Web UI / WebSocket 基盤 | 💗 好感度（6 段階の関係モデル） |
| LLM アダプタ層 | 🧠 長期記憶（ルールベースの事実抽出と想起） |
| 多キャラクター設定 / 翻訳 | ⏰ 自然言語リマインダー、🎭 感情ステートマシン、📈 XP・実績、🖥️ デスクトップ認識、🗣️ 自発的な話しかけ、🪟 透明ペットモード |

## 🔧 ツール呼び出し（16 個）

`search_on_site`（**サイト内検索**：Bilibili / 知乎 / 淘宝 / GitHub など 25 サイト）·
`open_website` · `open_app` · `get_desktop_info` · `list_desktop_files` ·
`find_latest_file` · `read_desktop_text_file` · `open_desktop_file` · `look_at_screen` ·
`remember_fact` · `recall_memory` · `forget_memory` · `set_reminder` · `list_reminders` ·
`play_music` · `get_weather`

```text
あなた　　B 站で猫の動画を検索して
キャラ　　（search_on_site を呼び出し → B 站の検索結果ページを開く）
　　　　　B 站で「猫の動画」を開いたよ～
```

```yaml
character_config:
  agent_config:
    agent_settings:
      basic_memory_agent:
        enable_tools: true      # 既定は False（明示的に有効化が必要）
        max_tool_rounds: 3
```

## 🚀 クイックスタート

```bash
# 1. 依存関係のインストール（uv: https://docs.astral.sh/uv/）
uv sync

# 2. 設定ファイルを作成
cp config_templates/conf.default.yaml conf.yaml
# 中国語の場合: cp config_templates/conf.ZH.default.yaml conf.yaml

# 3. サーバー起動
uv run run_server.py
# → http://127.0.0.1:12393
```

Windows では `启动AI桌宠.bat` をダブルクリックすると、透過・常時手前のデスクトップペットとして起動します。

| URL | モード |
|---|---|
| `http://127.0.0.1:12393/` | Web モード |
| `http://127.0.0.1:12393/pet` | デスクトップペット（透明背景） |
| `http://127.0.0.1:12393/web-tool` | ASR / TTS デバッグツール |

## 📜 ライセンス

- 本プロジェクトは **MIT ライセンス** です —— [`LICENSE`](LICENSE)。
- 音声 / Live2D の土台は [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber)（作者
  [Yi-Ting Chiu](https://github.com/t41372)、MIT）。相棒システムとツール呼び出しは本プロジェクトの実装です。
- 同梱の **Live2D サンプルモデル** は Live2D Inc. により別途ライセンスされており、
  本プロジェクトの MIT ライセンスの対象**ではありません** —— [`LICENSE-Live2D.md`](LICENSE-Live2D.md)。
