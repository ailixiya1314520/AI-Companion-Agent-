<div align="center">

  <h1>AI Companion Agent · 灵犀桌宠</h1>

  <p>
    <strong>会看、会听、会记、会有情绪，还能真的帮你操作电脑的桌宠型 AI 伴侣</strong><br/>
    实时语音对话 · 工具调用（搜索 / 开关应用 / 看屏幕 / 管文件）· 透明背景桌宠模式 ·<br/>
    好感度 · 长期记忆 · 自然语言提醒 · 桌宠情绪 · XP 等级与成就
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
    <b>简体中文</b> · <a href="README.md">English</a> ·
    <a href="DEV_DOC.md">开发文档</a>
  </p>
</div>

---

## ✨ 这是什么？

**AI Companion Agent** 把一个大语言模型变成一个**真正住在你桌面上的角色**：它会听你说话、记得你提过的事、有自己的心情，还会在你开口时**真的去操作你的电脑**——帮你搜视频、开应用、找文件、看一眼屏幕。

> 所有能力都可以在你自己电脑上**完全离线**运行：本地 LLM（Ollama / llama.cpp）、本地 ASR（sherpa-onnx / Faster-Whisper）、本地 TTS（GPT-SoVITS / MeloTTS / CosyVoice）+ Live2D 形象；也可以随时切换云端 API。

---

## 🛠️ 本项目的修改与优化（全部重构的部分）

下面所有内容都在 `src/lingxi_pet/` 下，是这次二次开发**实际动刀**的地方：

| 模块 | 做了什么 |
|---|---|
| 🔧 **工具调用系统** | 一套**与厂商无关的 `<tool_call>…</tool_call>` 文本协议** + 工具注册表与安全执行层 + **16 个内置工具**（`search_on_site`、`open_app`、`look_at_screen`、`remember_fact` …）。模型不需要任何一家的 function-calling API 也能调用工具。 |
| 🛡️ **协议层面的鲁棒性兜底** | 流式过滤器容忍模型**先说话再调用工具**，也容忍**非标准闭合标签**，真正解决"嘴上答应、什么都没做"。工具返回里的原始路径、参数会被清洗后才送 TTS——用户**永远不会听到协议原文**。 |
| 🖥️ **真实的电脑操作** | 25+ 站点的**站内搜索**（B站 / 知乎 / GitHub / 淘宝…），`open_app` 多级查找（开始菜单 → 注册表 App Paths → 常见安装目录 → PATH），桌面文件工具兼容 OneDrive 重定向，`look_at_screen` 调视觉模型看屏幕。 |
| 💗 **好感度与情绪系统** | 六档关系模型 + 由对话事件驱动的**情绪状态机** + XP/等级/成就 + 带静默时段与冷却的主动搭话。 |
| 🧠 **持久化长期记忆** | 每个角色独立的事实库，自动抽取 *身份 / 偏好 / 待办 / 关系* 并按需召回注入提示词——**默认零额外依赖、零 token 成本**，需要时可升级为向量检索。 |
| 🪟 **一键桌宠启动器** | 无边框窗口吸附右下角、置顶、鼠标穿透；Live2D 表情与 mood 事件联动实时切换。 |
| 📐 **多段 system prompt** | 每个子系统都把自己的状态写进**独立的命名段**（`set_extra_prompt_section(key, …)`），互不覆盖、互不打架，新加子系统零冲突。 |
| 🧪 **一连串生活质量修复** | 打断 + 重发导致的连续重复消息在发送前被压成一条；提示词层强制"涉及搜索/打开/查看的请求必须真正调用工具"，杜绝"已帮你搜好了"的幻觉；工具错误信息对用户更友好。 |

语音 I/O（ASR / TTS / VAD）、Live2D 播放、LLM 适配层继续作为已经验证可用的基础设施保留——**对它们的致谢集中在文末 License 段**，前面不再反复提及。

---

## 🔧 工具调用：让角色真的能操作你的电脑

这是本项目最核心的自研能力。角色不是「嘴上说说」，而是**真的会打开浏览器、启动应用、读取文件、看你的屏幕**。

### 工作方式

采用**与厂商无关的文本协议**，无需依赖某家的 function-calling API：

```text
模型输出：<tool_call>{"name": "search_on_site", "arguments": {"site": "bilibili", "keyword": "猫猫视频"}}</tool_call>
        ↓  流式识别 → 解析 → 执行
系统回填：<tool_result>...</tool_result>
        ↓
模型输出：自然语言确认（用户看不到协议原文）
```

- 流式过滤器容忍「模型先说话再调用工具」以及**非标准闭合标签**，不会出现「答应了却没做」
- 明确的静默约定：协议文本与工具原始返回值永远不会念给用户
- 提示词强制约束：涉及搜索 / 打开 / 查看类请求必须**先调用工具**，不允许凭空宣称「已经帮你搜好了」

### 内置工具（16 个）

| 工具 | 作用 |
|---|---|
| `search_on_site(site, keyword)` | **站内搜索**：在 B站 / 知乎 / 淘宝 / GitHub 等 25 个站点内搜关键词并打开结果页 |
| `open_website(target)` | 打开网址；也能理解「在B站搜索猫猫视频」这类长句，或退回全网搜索 |
| `open_app(app_name)` | 启动本机应用（开始菜单快捷方式 → 注册表 App Paths → 常见安装目录 → PATH 逐级匹配） |
| `get_desktop_info()` | 桌面路径 + 顶层文件数量（兼容 OneDrive 重定向 / 中文桌面） |
| `list_desktop_files(keyword, file_type, limit, subfolder)` | 按关键词 / 类型列桌面文件，按修改时间倒序 |
| `find_latest_file(keyword, file_type)` | 找桌面上最近修改的某个文件 |
| `read_desktop_text_file(file_name, max_chars)` | 读取桌面文本文件内容（txt / md / json / py / csv…） |
| `open_desktop_file(file_name)` | 用系统默认程序打开桌面文件或文件夹 |
| `look_at_screen(question)` | 截屏交给视觉模型，回答「屏幕上这个报错是什么」 |
| `remember_fact(text, category)` | 写入长期记忆（身份 / 偏好 / 待办 / 关系） |
| `recall_memory(query, top_k)` | 按关键词检索长期记忆 |
| `forget_memory(keyword)` | 删除指定记忆 |
| `set_reminder(text)` / `list_reminders()` | 进程内提醒（另有持久化的自然语言提醒调度器） |
| `play_music(genre)` | 打开舒缓 / 摇滚 / 流行歌单 |
| `get_weather(city)` | 天气查询（演示数据，可替换为真实 API） |

### 站内搜索支持的站点

`B站(bilibili)` · `YouTube` · `抖音` · `知乎` · `微博` · `小红书` · `豆瓣` · `百度贴吧` · `淘宝` · `京东` · `GitHub` · `Gitee` · `Stack Overflow` · `CSDN` · `掘金` · `PyPI` · `百度` · `Google` · `必应` · `DuckDuckGo` · `维基百科` · `X（推特）` · `今日头条` · `网易云音乐` · `QQ 音乐`

站点名支持中英文与常见别名（`B站` / `哔哩哔哩` / `小破站` / `bilibili.com` 均可），未收录的站点会自动退回全网搜索。

### 对话示例

```text
你       帮我在B站搜一下猫猫视频
角色     （调用 search_on_site → 浏览器打开 B 站「猫猫视频」搜索结果页）
         已经帮你在 B 站打开「猫猫视频」的搜索结果页啦～

你       去知乎查查怎么学 Python
角色     （调用 search_on_site → 知乎搜索页）

你       帮我打开计算器
角色     （调用 open_app → 系统启动计算器）

你       屏幕上这个报错是什么意思
角色     （调用 look_at_screen → 截屏理解后回答）

你       记住我不吃香菜
角色     （调用 remember_fact，重启后依然记得）
```

### 开启方式

```yaml
character_config:
  agent_config:
    agent_settings:
      basic_memory_agent:
        enable_tools: true          # 总开关（默认 False）
        max_tool_rounds: 3          # 每轮最多几次「调用 → 回填 → 再生成」
        # tools:                    # 可选白名单，留空 = 启用全部 16 个
        #   - search_on_site
        #   - open_app
        #   - look_at_screen
```

---

## 🧩 陪伴系统

| | |
|---|---|
| 🎭 **情感反馈循环** | 对话开始 / 结束 / 出错 / 静默等事件驱动实时**情绪状态机**，既影响 LLM 语气，又实时切换 Live2D 表情。 |
| 🧠 **长期记忆** | 每个角色独立的事实库，自动抽取*身份 / 偏好 / 待办 / 关系*并召回相关内容注入提示词——**零额外依赖、零 token 成本**。 |
| ⏰ **自然语言提醒** | 直接说「半小时后提醒我给妈妈打电话」「每周一上午 9 点开周会」——自动解析、调度、持久化，到点用自然语言提醒。 |
| 📈 **XP / 等级 / 成就** | 每条消息、每次摸头、完成提醒、专注时长都会结算经验，升级解锁成就并广播给前端渲染。 |
| 🖥️ **桌面感知** | 读取前台应用、窗口标题与鼠标所在区域（Windows），让角色知道你在写代码、看视频还是摸鱼。 |
| 💗 **好感度系统** | 六档关系模型（`陌生 → 挚爱`）塑造角色语气——纯规则实现，不是黑盒。 |
| 🗣️ **主动搭话** | 你安静太久，角色会按自己的节奏主动开口——支持静默时段、冷却时间与不重复的 prompt 池。 |
| 🪟 **透明桌宠模式** | 无边框窗口吸附右下角、置顶、鼠标穿透，双击 bat 即用。 |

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

两个关键设计：

1. **多段 system prompt**：每个「状态」子系统都往自己的**独立命名段**里写
   （`set_extra_prompt_section(key, content)`），因此新增子系统永远不会覆盖其它子系统。
2. **工具调用多轮循环**：模型输出 `<tool_call>` → 执行 → 把 `<tool_result>` 回填 → 模型再生成自然语言确认，
   最多 `max_tool_rounds` 轮。详见 [`DEV_DOC.md`](DEV_DOC.md)。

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
│   ├── routes.py              # FastAPI 路由（含 /pet、/ws/subtitles）
│   ├── websocket_handler.py   # WS 业务主循环 + 事件广播
│   │
│   ├── agent/tools/           # 工具调用系统（16 个内置工具）
│   │   ├── protocol.py        #   文本协议：识别 / 解析 / 回填 / 清洗
│   │   ├── registry.py        #   工具注册表与安全执行
│   │   ├── builtin.py         #   搜索 / 应用 / 音乐 / 天气 / 提醒
│   │   ├── desktop.py         #   桌面文件读写
│   │   ├── vision.py          #   截屏视觉
│   │   └── memory.py          #   长期记忆读写
│   │
│   ├── conversations/         # 对话编排（含主动搭话 proactive.py）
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
└── web_tool/                  # 浏览器 ASR/TTS 调试工具
```

---

## 🛠️ 技术栈

| 层次 | 选型 |
|---|---|
| **语言** | Python 3.10–3.12 |
| **Web** | FastAPI · Uvicorn · 原生 WebSocket |
| **LLM** | OpenAI 兼容 · Claude · Ollama · llama.cpp · Gemini · DeepSeek · … |
| **工具调用** | 自研文本协议 + 注册表（不绑定任何厂商 API） |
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
  # 🔧 工具调用 —— 让角色能搜索 / 开关应用 / 看屏幕 / 管文件
  agent_config:
    agent_settings:
      basic_memory_agent:
        enable_tools: true       # 默认 False，需手动开启
        max_tool_rounds: 3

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

## 🧭 后续可拓展方向（联网调研 2026）

按 2026 年 AI Agent 生态的发展趋势（MCP 成为事实标准、混合检索成为长期记忆默认形态、全双工语音、本地化隐私、自进化人格），对照本项目**已有能力**梳理出 6 个最自然、最值得做的方向。每个都标了涉及到的模块，落地路径清晰：

| # | 方向 | 为什么做 | 涉及到的模块 |
|---|---|---|---|
| 1 | **🔌 接入 MCP（Model Context Protocol）** | MCP 已经从 Anthropic 单家协议升级为 Linux Foundation 旗下 AAIF 托管的开放标准，OpenAI / Google 等都已支持。把现有 `agent/tools/` 暴露成 MCP server，Claude Desktop / Cursor 等任何 MCP 客户端都能调用本项目的工具；反向也能挂载第三方 MCP server 作为新工具。 | `agent/tools/`（注册表）+ `mcpp/` 骨架已在仓库里 |
| 2 | **🧠 长期记忆升级为混合检索** | 现在只做关键词匹配，事实超过几百条后召回率会断崖下降。2026 年生产方案的主流形态是 **SQLite FTS5 + 本地向量 + RRF 融合**，加在可选 backend 里，默认仍是零依赖。 | `long_term_memory.py`（新增 `HybridMemoryBackend`） |
| 3 | **🎙️ 实时全双工语音** | 现在是 ASR → LLM → TTS 顺序回合。改为**流式 chunked TTS** + VAD-driven turn-taking + 中途打断，能把可感延迟往 500ms 目标再压一截，是真双工对话体验。 | `asr/` + `tts/` + `vad/` + `conversations/single_conversation.py` |
| 4 | **📷 把视觉做成主动触发** | `look_at_screen` 当前是被动调用。改成低频后台循环，**角色主动观察屏幕**——比如检测到构建报错、git push 完成、浏览器长时间不动，就主动开口，不用用户先问。 | `look_at_screen` + `conversations/proactive.py` |
| 5 | **🧩 本地插件 / 扩展生态** | 引入 Python entry-point 风格的插件加载器（`pip install ai-companion-plugin-xxx`） + 一个声明所需权限的 `plugin.json` 清单。让第三方能不动本仓库源码就发布自己的工具 / mood / Live2D 模型，本项目变成 **Live2D 桌面 Agent OS**。 | 新增 `src/lingxi_pet/plugins/` + `agent/tools/registry.py` |
| 6 | **🌀 自进化人格闭环** | 把 **XP ↔ 好感度 ↔ 桌宠情绪 ↔ 长期记忆 ↔ 主动搭话 prompt 选择** 接成一个反馈环——每次交互沉淀偏好向量，下一次对话直接被这个向量影响。这正是 2026 年业界讲的"Agent 不该每次都从零开始、应该和用户一起演化"的方向。 | `xp_system.py` + `affinity.py` + `pet_mood.py` + `long_term_memory.py` |

设计笔记详见 [`DEV_DOC.md`](DEV_DOC.md)。

---

## 🤝 参与贡献

欢迎贡献！简单来说：执行 `uv sync --extra dev`，保持 `ruff` 检查通过，PR 里说清楚改动即可。

## 🔒 安全提示

请勿提交 `conf.yaml`、API Key 或个人数据——`.gitignore` 已覆盖常见情况。

> ⚠️ 工具调用会让角色具备**操作本机**的能力（启动应用、读写桌面文件、截屏）。
> 请只在你信任的角色与提示词下开启 `enable_tools`，并可用 `tools` 白名单收敛权限。

## 📜 许可证与致谢

- 本项目采用 **MIT 许可证** —— 见 [`LICENSE`](LICENSE)。
- 语音 / Live2D 底座来自 [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber)，作者
  [Yi-Ting Chiu](https://github.com/t41372)（MIT）；**陪伴系统、工具调用系统与桌宠 UX** 为本项目实现。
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