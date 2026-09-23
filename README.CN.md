<div align="center">
  <img src="./assets/banner.cn.jpg" alt="AI Companion Agent" width="100%" />

  <h1>AI Companion Agent · 灵犀桌宠</h1>

  <p>
    <strong>会看、会听、会记、会有情绪的桌宠型 AI 伴侣</strong><br/>
    实时语音对话 · 视觉感知 · 透明背景桌宠模式 ·<br/>
    好感度 · 长期记忆 · 自然语言提醒 · 桌宠情绪 · XP 等级与成就
  </p>

  <p>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python"></a>
    <a href="#"><img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6?logo=windows&logoColor=white" alt="Platform"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?logo=opensourceinitiative&logoColor=white" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/Status-Active%20Development-orange" alt="Status">
    <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/Code%20style-ruff-261230?logo=ruff&logoColor=white" alt="Ruff"></a>
    <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome"></a>
  </p>

  <p>
    <b>简体中文</b> · <a href="README.md">English</a> ·
    <a href="DEV_DOC.md">开发文档</a> ·
    <a href="CHANGELOG.md">更新日志</a>
  </p>
</div>

---

## ✨ 这是什么？

**AI Companion Agent** 把一个大语言模型变成一个**真正住在你桌面上的角色**。它不只是一个会发声的聊天机器人——它会记住你、留意你在做什么、有自己的心情、会因为你的陪伴给你发经验值，还会提醒你起来喝口水。

所有功能都可以在你自己的电脑上**完全离线**运行：本地 LLM（Ollama / llama.cpp）、本地 ASR（sherpa-onnx / Faster-Whisper）、本地 TTS（GPT-SoVITS / MeloTTS / CosyVoice），再加一个 **Live2D** 形象。当然，你也可以随时切换到云端 API。

> 本项目基于 [**Open-LLM-VTuber v1.1.0**](https://github.com/t41372/Open-LLM-VTuber) 二次开发，
> 围绕**桌宠陪伴**场景做了系统性重构与扩展。语音 / Live2D 底座沿用上游，在此基础上补齐了一整套「陪伴感」系统。
> 完整改造清单见 [`DEV_DOC.md`](DEV_DOC.md)。

### 差异化亮点

| | |
|---|---|
| 🎭 **情感反馈循环** | 对话开始 / 结束 / 出错 / 静默等事件会驱动一个实时的**情绪状态机**，既影响 LLM 的语气，又实时切换 Live2D 表情。 |
| 🧠 **长期记忆** | 每个角色独立的事实库，自动抽取*身份 / 偏好 / 待办 / 关系*并召回相关内容注入提示词——**零额外依赖、零 token 成本**。 |
| ⏰ **自然语言提醒** | 直接说「半小时后提醒我给妈妈打电话」「每周一上午 9 点开周会」——自动解析、调度、持久化，到点用自然语言提醒你。 |
| 📈 **XP / 等级 / 成就** | 每条消息、每次摸头、完成提醒、专注时长都会结算经验值，升级解锁成就并广播给前端渲染。 |
| 🖥️ **桌面感知** | 读取前台应用、窗口标题与鼠标所在区域（Windows），让角色知道你在写代码、看视频还是摸鱼。 |
| 💗 **好感度系统** | 六档关系模型（`陌生 → 挚爱`）塑造角色语气——纯规则实现，不是黑盒。 |
| 🗣️ **主动搭话** | 你安静太久，角色会按自己的节奏主动开口——支持静默时段、冷却时间与不重复的 prompt 池。 |
| 🧩 **工具调用** | 与厂商无关的 `<tool_call>` 文本协议，内置天气、提醒、音乐、桌面文件读取等工具。 |

## 👀 效果演示

| 窗口模式 | 陪你在 IDE 里 |
|:---:|:---:|
| ![](./assets/i1_app_mode.jpg) | ![](./assets/i2_pet_vscode.jpg) |
| **桌宠模式** | **网页模式** |
| ![](./assets/i4_pet_desktop.jpg) | ![](./assets/i3_browser_world_fun.jpg) |

---

## 🚀 快速开始

### 方式 A —— 一键桌宠（Windows 推荐）

直接双击项目根目录下的：

```text
启动AI桌宠.bat          # 正常启动（无控制台窗口）
启动AI桌宠-调试.bat      # 调试启动（控制台可见日志）
```

启动器会自动：拉起后端 → 以无边框应用窗口打开前端 → 把桌宠吸附到右下角并置顶。
实现细节见 [`desktop_pet.py`](desktop_pet.py)。

### 方式 B —— 手动启动

```bash
# 1. 安装依赖（uv 见 https://docs.astral.sh/uv/）
uv sync

# 2. 从模板生成配置
cp config_templates/conf.ZH.default.yaml conf.yaml
# Windows: copy config_templates\conf.ZH.default.yaml conf.yaml

# 3. 启动后端
uv run run_server.py
# → http://127.0.0.1:12393
```

然后打开：

| 地址 | 模式 |
|---|---|
| `http://127.0.0.1:12393/` | 网页模式 |
| `http://127.0.0.1:12393/pet` | 桌宠模式（透明背景） |
| `http://127.0.0.1:12393/web-tool` | ASR / TTS 调试工具 |

### 命令行参数

```bash
uv run run_server.py --verbose        # 详细日志
uv run run_server.py --hf_mirror      # 使用 HuggingFace 镜像下载模型
uv run desktop_pet.py --port 12393    # 指定端口启动桌宠
uv run desktop_pet.py --no-pin        # 不置顶窗口
uv run desktop_pet.py --browser "C:\Path\To\msedge.exe"
```

> **远程访问：** 浏览器麦克风只在**安全上下文**（HTTPS 或 `localhost`）下可用。若要在其他设备访问，
> 请把服务置于 HTTPS 反向代理之后。

---

## 🧠 工作原理

### 请求流水线

```text
 🎤 麦克风 / ⌨️ 文本
        │
        ▼
 ┌──────────────┐   ┌──────────────────────── 人设与状态 ──────────────────────────────┐
 │     VAD      │   │                                                                   │
 │  (Silero)    │   │   基础人设提示词                                                    │
 └──────┬───────┘   │   ├─ 💗 好感度      （关系档位 → 语气指引）                            │
        │           │   ├─ 🧠 长期记忆    （召回的相关事实）                                  │
        ▼           │   ├─ 🎭 桌宠情绪    （当前心情）                                       │
 ┌──────────────┐   │   ├─ ⏰ 待办提醒    （进行中的提醒列表）                                │
 │     ASR      │   │   ├─ 🖥️ 桌面感知    （前台应用 + 鼠标区域）                            │
 │ (sherpa/     │   │   └─ 🔧 工具说明    （可用工具描述）                                   │
 │  whisper…)   │   └──────────────────────────┬──────────────────────────────────────────┘
 └──────┬───────┘                                │
        │              ┌──────────────────────────▼──────────────────────────┐
        └─────────────▶│              BasicMemoryAgent (LLM)                 │
                       │   多段 system prompt · 工具调用多轮循环               │
                       └──────────────────────────┬──────────────────────────┘
                                                  │ 流式 token
                       ┌──────────────────────────▼──────────────────────────┐
                       │  句子切分 → 动作提取 → 展示 → TTS 过滤                │
                       └──────────────────────────┬──────────────────────────┘
                                                  │
        ┌─────────────────────────────────────────┼───────────────────────────────────┐
        ▼                     ▼                    ▼                   ▼                ▼
   🔊 TTS               🎭 Live2D           📝 聊天记录          ⏰ 提醒调度       📈 XP 事件
   (edge/GPT-SoVITS…)   表情 + 动作          持久化              到点触发         → 前端
```

核心设计巧思：每个「状态」子系统都往 system prompt 的**独立命名段**里写
（`set_extra_prompt_section(key, content)`），因此新增子系统永远不会覆盖其它子系统。
详见 [`DEV_DOC.md` §2.2 N](DEV_DOC.md)。

### 目录结构

```text
.
├── run_server.py              # 后端入口（同时启动后台服务）
├── desktop_pet.py             # Windows 桌宠启动器
├── command_client.py          # 字幕 / 指令监听客户端
├── upgrade.py                 # 备份 + stash + pull + merge 升级脚本
│
├── src/lingxi_pet/            # 主包
│   ├── server.py              # WebSocketServer
│   ├── routes.py              # FastAPI 路由
│   ├── websocket_handler.py   # WS 业务主循环 + 事件广播
│   ├── conversations/         # 对话编排
│   ├── agent/                 # Agent + 无状态 LLM 适配层 + 工具
│   ├── asr/  tts/  vad/       # 可插拔引擎
│   │
│   ├── affinity.py            # 💗 好感度
│   ├── long_term_memory.py    # 🧠 长期记忆
│   ├── pet_mood.py            # 🎭 情感反馈循环
│   ├── reminder_scheduler.py  # ⏰ 自然语言提醒
│   ├── xp_system.py           # 📈 XP / 等级 / 成就
│   └── desktop_awareness.py   # 🖥️ 桌面感知
│
├── config_templates/          # 默认配置模板
├── characters/                # 角色预设
├── prompts/                   # Prompt 模板
├── live2d-models/             # 放你自己的 Live2D 模型（不入库，需自备）
├── web_tool/                  # 浏览器 ASR/TTS 调试工具
└── OpenLLMVTuberPlugin/       # Unreal Engine 5 集成插件
```

---

## 🛠️ 技术栈

| 层次 | 选型 |
|---|---|
| **语言** | Python 3.10–3.12 |
| **Web** | FastAPI · Uvicorn · 原生 WebSocket |
| **LLM** | OpenAI 兼容 · Claude · Ollama · llama.cpp · Gemini · DeepSeek · … |
| **ASR** | sherpa-onnx · FunASR · Faster-Whisper · Whisper.cpp · Groq · Azure |
| **TTS** | Edge TTS · GPT-SoVITS · MeloTTS · CosyVoice · Bark · Fish Audio · Azure |
| **VAD** | Silero VAD |
| **形象** | Live2D Cubism 2 / 3（表情 + 身体动作） |
| **工程化** | uv · ruff · pre-commit · GitHub Actions |

---

## ⚙️ 配置说明

所有行为都由 `conf.yaml` 驱动（从 `config_templates/` 生成）。几个关键项：

```yaml
character_config:
  # 💗 好感度 —— 基于规则的关系档位
  affinity_config:
    enabled: true

  # 🧠 长期记忆 —— 自动抽取事实 + 召回
  long_term_memory_config:
    enabled: true
    auto_extract: true

  # 🎭 情感循环 —— 对话事件 → 情绪 → Live2D 表情
  pet_mood_config:
    enabled: true

  # ⏰ 自然语言提醒
  reminder_config:
    enabled: true

  # 📈 XP / 等级 / 成就
  xp_config:
    enabled: true

  # 🖥️ 桌面感知（Windows）
  desktop_awareness_config:
    enabled: true
    poll_interval: 2.0
    blocked_substrings: ["密码", "私密"]
```

每个子系统都可以独立开关，关闭时会优雅降级。完整 schema 见 `src/lingxi_pet/config_manager/`。

### 数据与状态

| 路径 | 内容 | 重置方式 |
|---|---|---|
| `conf.yaml` | 你的配置 | 从模板重新复制 |
| `affinity_state/<conf_uid>.json` | 好感度进度 | 删除文件 |
| `long_term_memory/<conf_uid>.json` | 已学习的事实 | 删除文件 |
| `xp_state/<conf_uid>.json` | XP / 等级 / 成就 | 删除文件 |
| `reminders/<conf_uid>.json` | 已调度的提醒 | 删除文件 |
| `chat_history/<conf_uid>/` | 聊天记录 | 删除目录 |

> 以上均为本地数据，**不会**进入 git 仓库。

---

## 🔌 HTTP / WebSocket 接口

| 接口 | 类型 | 说明 |
|---|---|---|
| `/` | Web | 网页界面 |
| `/pet` | Web | 桌宠界面（透明背景） |
| `/client-ws` | WS | 业务主通道（同时推送 `pet-mood` / `xp-event`） |
| `/ws/subtitles` | WS | 只读广播（字幕 / 指令） |
| `/tts-ws` | WS | TTS 服务 |
| `/api/affinity` | GET | 好感度快照 |
| `/api/pet-mood` | GET | 当前情绪快照 |
| `/api/xp` | GET | XP / 等级 / 成就快照 |
| `/api/reminders` | GET / POST | 列出 / 创建提醒 |
| `/api/reminders/{id}` | DELETE | 取消提醒 |
| `/api/desktop` | GET | 桌面感知快照 |
| `/asr` | POST | 上传音频做语音识别 |

---

## 🗺️ 后续规划

- [ ] 好感度可视化面板（历史曲线）
- [ ] 桌面文件工具从「演示」升级为可用的多轮检索
- [ ] 主动搭话引入短期记忆摘要，避免开场重复
- [ ] 桌面感知跨平台（macOS / Linux）
- [ ] 长期记忆可选向量库后端

---

## 🤝 参与贡献

欢迎贡献！请先阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)。
简单来说：执行 `uv sync --extra dev`，保持 `ruff` 检查通过，并用模板提 PR。

## 🔒 安全

漏洞报告方式见 [`SECURITY.md`](SECURITY.md)。请勿提交 `conf.yaml`、API Key 或个人数据——
`.gitignore` 已覆盖常见情况。

## 📜 许可证与致谢

- 本项目采用 **MIT 许可证** —— 见 [`LICENSE`](LICENSE)。
- 本仓库是 [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber) 的二次开发分支，
  原作者 [Yi-Ting Chiu](https://github.com/t41372)（MIT）。
- 内置的 **Live2D 示例模型**由 Live2D Inc. 单独授权，**不适用**本项目的 MIT 许可证 ——
  见 [`LICENSE-Live2D.md`](LICENSE-Live2D.md)。

### 第三方许可证 —— Live2D 示例模型声明

本项目包含由 Live2D Inc. 提供的 Live2D 示例模型。这些素材依据
[Live2D 免费素材许可协议](https://www.live2d.jp/en/terms/live2d-free-material-license-agreement/)
与 [Live2D Cubism 示例数据使用条款](https://www.live2d.com/eula/live2d-sample-model-terms_en.html)
单独授权。商业用途（尤其是中大型企业）可能需要额外授权。

<div align="center">
  <sub>用 ❤️ 打造，献给希望桌面不再那么空的人。</sub>
</div>
