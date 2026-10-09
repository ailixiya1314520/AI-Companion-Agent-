# AI Companion Agent — 开发文档

> 本文记录：
> 1. 项目身份与目录结构（重构后）
> 2. 各模块的修改与优化要点
> 3. 复用并保留的基础模块清单
> 4. 日常开发注意事项
> 5. 后续可拓展方向（联网调研）

---

## 最近更新摘要（2026-10-09）

| 类型 | 内容 |
| --- | --- |
| **新增** | **动作库扩容（38 个新动作）**：`live2d-models/阿米娅/motion/` 新增 `motion_Epsilon/`（15 个）与 `motion_haru/`（23 个）动作文件，按语义分配进 model3.json 动作组：Idle +4、Happy +6、Talking +8、Greeting +3、Confused +3、TapHead +2、HeadShake +2、Nod +3、Exclamation +2，并**新增 `Special` 组**（Epsilon_sp 5 个特别动作）。同组多文件 = 前端随机播放，动作丰富度 10 → 48 |
| **修复** | **`live2d_model.py` 动作组收集升级**：`_collect_motion_groups` 从「只靠 idleMotionGroupName/tapMotions 间接探测」升级为**优先直接解析模型文件本体**（本地 `.model3.json` → `FileReferences.Motions` / `.model.json` → `motions`；远程 CDN 模型自动跳过走兜底）。修复了 `Talking`/`Exclamation` 等组不在 `available_motion_groups`、被 `ws_gateway._trigger_random_motion` 误过滤的问题 |
| **配置** | `model_dict.json` 阿米娅：`motionMap` 新增 `special → Special` 标签（LLM 可输出 `[motion:special]` 触发）；`tapMotions` 点击池加入 Special（身体）/ Happy（摸头），丰富点击反馈 |
| **新增** | **周报 / 回忆生成**（`weekly_report.py` + `GET/POST /api/weekly-report`）：LLM 以角色第一人称总结最近 7 天聊天，输出结构化 JSON（标题/总结/亮点/心情/印象最深的对话/下周小愿望），按周缓存到 `data/weekly_reports/`（跨周自动过期，POST 强制重新生成）；对话摘录限 300 条 / 8000 字符，LLM 超时 90s，解析失败降级纯文本；GET 只读缓存不调 LLM |
| **新增** | **面板实时推送**（`dashboard_ws.py` + `WS /ws/dashboard`）：affinity / pet_mood / xp 三系统事件监听器 → 跨线程 `call_soon_threadsafe` → 批量广播 `{type:"batch",events:[...]}`；25s 心跳保活。前端 WS 收到事件后节流刷新（2s），**WS 在线时不轮询，掉线自动指数退避重连并回退 30s 轮询备用**（可手动关，保留 5 分钟兜底），页头显示 ● 实时推送 / ○ 轮询模式 |
| **新增** | **对话统计 API `/api/stats`**（`conversation_stats.py`）：只读扫描 `chat_history/`，聚合消息量 / 会话数 / 连续陪伴天数（streak）/ 24h 活跃分布 / 近 30 天趋势 / 峰值时段 / 平均句长 / 初次相遇时间 |
| **新增** | **统一状态面板 `/pet/dashboard`**（`dashboard_page.py`）：羁绊进度 / 情绪曲线 / XP 成长 / 记忆遗忘曲线 / 留存排行 / 分类分布 / 最近召回 / 提醒 / 对话统计三卡片 / 本周回忆卡片（一键生成 + 展示），一屏可视化；各卡片独立容错 |
| **新增** | **本地图表库**：Chart.js v4.4.9 UMD（206 KB）下载到 `frontend/libs/chart.umd.js`，由 `/pet/dashboard/chart.umd.js` 用 `FileResponse` 直出 —— **不走 CDN，离线可用** |
| **升级** | **天气工具真实化**：`builtin.py` 的 `get_weather` 从硬编码演示数据升级为 Open-Meteo 免费 API（无需 key）：中文城市名地理编码 + 实况（气温/体感/湿度/风力）+ 今日温度范围与降水提示，10 分钟缓存，网络失败优雅降级 |
| **新增** | **6 个内置工具**（`agent/tools/network.py`）：`web_search`（DuckDuckGo 无需 key）、`fetch_url`、`clipboard_read/write`（Win/macOS/Linux 三平台）、`system_information`、`screenshot_to_file` |
| **新增** | **MCP 桥接**（`agent/tools/mcp_bridge.py` + `BasicMemoryAgentConfig.enable_mcp/mcp_servers/mcp_config_path`）：`mcp_servers.json` 里声明的外部 MCP server 工具合入 ToolRegistry，懒启动、白名单、内置工具优先 |
| **REST API** | 新增 `/api/stats`、`/api/weekly-report` (GET/POST)、`/ws/dashboard`、`/pet/dashboard`、`/pet/dashboard/chart.umd.js` |
| **测试** | 动作链路 48 文件存在性 + JSON 合法性 + 11 组收集 + tag 解析断言全过；周报对真实 LLM 端到端验证通过；WS hello/心跳验证通过；天气/统计对真实数据验证通过 |

## 历史更新摘要（2026-09-21）

| 类型 | 内容 |
| --- | --- |
| **新增** | **J. 情感反馈循环**（`pet_mood.py`）：对话 start/end/error/user_idle → 自动切 mood → 注入 system prompt + 广播前端切表情 |
| **新增** | **K. 自然语言提醒**（`reminder_scheduler.py`）：解析「半小时后提醒我开会」「明天下午 3 点」「每周一上午 9 点」→ 后台调度 + 注入 prompt |
| **新增** | **L. XP / 等级 / 成就**（`xp_system.py`）：每条消息 / 摸头 / 完成提醒 / 专注分钟 → 升级曲线 + 成就解锁 + 前端 `xp-event` 广播 |
| **新增** | **M. 桌面感知**（`desktop_awareness.py`）：Windows ctypes 读前台窗口 / 鼠标九宫格 → 后台线程采样 → 注入 prompt |
| **核心机制** | **N. 多段 system prompt**：`BasicMemoryAgent` 把单一 `_extra_system_prompt` 升级为 `_extra_prompt_sections: Dict[str, str]`，5 个 `bind_*` 互不覆盖 |
| **Bug 修复** | (1) affinity 注入会清空其他模块 prompt 段；(2) `from typing import Any` 缺失导致 ws_gateway 编译失败；(3) 持久化目录落到临时 cwd 污染环境；(4) `/asr` WAV header 硬编码 44 字节丢失 fmt 扩展块；(5) `reminder_scheduler` / `desktop_awareness` 写好了但 `run_server.py` 没启动 |
| **REST API** | 新增 5 个调试接口：`/api/pet-mood`、`/api/xp`、`/api/reminders` (GET/POST)、`/api/reminders/{id}` (DELETE)、`/api/desktop` |
| **WS 协议** | `/client-ws` 新增两类服务器推送：`pet-mood`、`xp-event`；前端可发 `pet-event`（`tap_pet` / `focus_minutes`） |
| **仓库规范** | 作品集级开源改造：双语 README、`.editorconfig` / `.dockerignore`、`.github` Issue/PR 模板与 CI workflow、`.gitignore` 分层重写 |
| **代码规范** | `ruff format` 全量格式化（119 文件）；修复 7 处 lint 问题（`WebSocketServer` 前向引用、5 处遗留未使用导入、1 处未使用变量）；`run_server.py` 清理指向已删除文件的过期注释 |

详见 §1.1 开源仓库规范、§2.2 J~N、§3.8 Bug 修复清单、§3.9 本次新增功能模块清单、§3.10 作品集规范化。

---

## 0. 项目身份

| 项目 | 值 |
| --- | --- |
| 对外展示名 | **AI Companion Agent**（灵犀桌宠） |
| Python 包名 | `lingxi_pet` |
| `pyproject.toml` name | `ai-companion-agent` |
| 桌宠窗口标题 | `AI Companion Agent 桌宠` |
| 浏览器 profile 目录 | `%LOCALAPPDATA%\AIAgentPet\...` |
| 一键启动脚本 | `启动AI桌宠.bat` / `启动AI桌宠-调试.bat` |
| 打包脚本 | `打包AI桌宠EXE.bat` |

> 注：UE 插件目录 `OpenLLMVTuberPlugin/` 与 C++ 模块名 `OpenLLMVTuber` 出于 UE 工程兼容性考虑保留旧名，仅更新 `.uplugin` 与 tooltip 的显示文案。

---

## 1. 目录结构（重构后）

```
Open-LLM-VTuber/
├── desktop_pet.py                       # 桌宠一键启动器（新增）
├── run_server.py                        # 后端服务入口
├── command_client.py                    # 指令客户端：监听字幕广播、命中关键词执行动作（新增）
├── websocket_server.py                  # 最小 WebSocket 广播演示脚本（独立示例，未被主程序引用）
├── test_websocket_server.py             # 模拟后端行为的前端测试 WebSocket 服务器
├── merge_configs.py                     # conf.yaml 自动合并工具
├── migrate.py                           # 升级脚本（自动备份 + stash + pull + pop）
│
├── 启动AI桌宠.bat                       # Windows 一键启动桌宠（带日志）
├── 启动AI桌宠-调试.bat                  # 调试版（控制台可见日志）
├── 打包AI桌宠EXE.bat                    # PyInstaller 单文件打包脚本
│
├── conf.yaml                            # 用户配置（.gitignore 忽略，运行时由 config_templates 生成）
├── pyproject.toml                       # 项目元数据：name=ai-companion-agent
├── pixi.lock / uv.lock                  # 依赖锁定文件
├── dockerfile / .dockerignore           # Docker 镜像（已改为 uv + pyproject + run_server.py）
│
├── assets/                              # README 截图与 banner
├── avatars/                              # 用户头像（gitignore）
├── backgrounds/                          # 背景图（gitignore）
├── live2d-models/                        # Live2D 模型（不入库，用户自备）
├── characters/                           # 角色预设 YAML
├── prompts/                              # Prompt 模板
├── config_templates/                     # 默认 conf.yaml 模板（conf.default.yaml / conf.ZH.default.yaml）
├── doc/                                  # 文档 YAML
│
├── README.md + docs/                     # 项目首页 + 文档（架构 / 命名 / 路线图）
├── DEV_DOC.md                            # 开发文档（本文件）
├── LICENSE / LICENSE-Live2D.md           # MIT 许可证 / Live2D 素材声明
├── .gitignore / .gitattributes           # 版本控制规范
├── .editorconfig                         # 编辑器统一规范
├── .pre-commit-config.yaml               # pre-commit 钩子（ruff + 文件卫生）
└── .github/                              # GitHub 社区规范
    ├── ISSUE_TEMPLATE/                    # Issue 表单（bug / feature / config）
    ├── PULL_REQUEST_TEMPLATE.md          # PR 模板
    ├── FUNDING.yml                        # 赞助配置
    └── workflows/                         # CI（ci.yml）+ CodeQL
│
├── src/
│   ├── __init__.py
│   └── lingxi_pet/                       # 主包（rename 后的 open-llm-vtuber）
│       ├── __init__.py
│       ├── affinity.py                   # 好感度系统（新增）
│       ├── history_store.py       # 聊天历史持久化（重写）
│       ├── chat_group.py                 # 群聊协调
│       ├── live2d_model.py               # Live2D 模型加载
│       ├── message_handler.py            # WebSocket 消息分发
│       ├── routes.py                     # FastAPI 路由（含 /pet、/api/affinity、/ws/subtitles、5 个 P0/P1 调试 API）【重写】
│       ├── server.py                     # WebSocketServer 主类【重写】
│       ├── runtime_context.py            # 通用服务上下文（含好感度绑定）
│       ├── ws_gateway.py          # WebSocket 业务 + 主动搭话调度 + 桌宠事件广播【重写】
│       ├── long_term_memory.py           # 长期记忆（关键词 overlap 召回）【新增】
│       ├── pet_mood.py                   # 桌宠情绪状态机 + system prompt 注入【新增 J】
│       ├── xp_system.py                  # XP / 等级 / 成就系统【新增 L】
│       ├── reminder_scheduler.py         # 自然语言提醒解析 + 后台调度【新增 K】
│       ├── desktop_awareness.py          # Windows 桌面感知（前台窗口 + 鼠标九宫格）【新增 M】
│       │
│       ├── agent/                         # Agent 体系
│       │   ├── agent_factory.py          # Agent 工厂
│       │   ├── agents/
│       │   │   ├── agent_interface.py    # Agent 接口
│       │   │   ├── basic_memory_agent.py # 带基础记忆的 Agent（已支持工具）
│       │   │   ├── hume_ai.py            # HumeAI EVI 适配
│       │   │   └── mem0_llm.py          # Mem0 占位
│       │   ├── input_types.py             # 输入类型定义
│       │   ├── output_types.py            # 输出类型定义
│       │   ├── transformers.py            # 输入/输出转换器
│       │   ├── stateless_llm/             # 无状态 LLM 适配层
│       │   │   ├── claude_llm.py
│       │   │   ├── llama_cpp_llm.py
│       │   │   ├── ollama_llm.py
│       │   │   ├── openai_compatible_llm.py
│       │   │   └── stateless_llm_interface.py
│       │   ├── stateless_llm_factory.py
│       │   └── tools/                     # 【新增】Function Calling 工具系统
│       │       ├── __init__.py
│       │       ├── builtin.py             # 天气 / 提醒 / 音乐（演示数据）
│       │       ├── desktop.py             # 桌面文件查看 / 打开 / 读取
│       │       ├── protocol.py            # 工具调用协议（提示词 + 流式识别 + 解析）
│       │       └── registry.py            # Tool / ToolRegistry / build_default_registry
│       │
│       ├── asr/                           # 可插拔 ASR 引擎
│       ├── tts/                           # 可插拔 TTS 引擎
│       ├── vad/                           # VAD 实现
│       ├── translate/                     # 翻译（DeepLX / 腾讯）
│       ├── conversations/                  # 对话编排
│       │   ├── conversation_handler.py    # 会话主循环 + 触发主动搭话【重写】
│       │   ├── single_conversation.py    # 单人对话流【重写】
│       │   ├── group_conversation.py     # 群聊流
│       │   ├── conversation_utils.py     # 对话工具
│       │   ├── tts_manager.py            # TTS 任务管理器
│       │   ├── proactive.py              # 主动搭话调度器【新增】
│       │   └── types.py                  # 对话类型定义
│       ├── config_manager/                # 配置管理（含新增的 companion.py 配置类）
│       │   ├── companion.py              # 【新增】陪伴（好感度/主动）配置类
│       │   ├── character.py
│       │   ├── agent.py
│       │   └── ...
│       └── utils/                         # 工具（句子切分、流式、安装辅助）
│
├── web_tool/                             # 浏览器端 ASR/TTS 调试工具
│   ├── index.html
│   ├── main.js
│   ├── recorder.js
│   ├── subtitles.html
│   └── README.md
│
└── OpenLLMVTuberPlugin/                  # UE 5.7 集成插件（保留旧名）
    ├── OpenLLMVTuber.uplugin             # FriendlyName 已改为 "AI Companion Agent"
    ├── Config/
    └── Source/OpenLLMVTuber/             # C++ 模块（tooltip 文案已更新）
```

---

### 1.1 开源仓库规范（作品集标准）

为便于作为**作品集公开到 GitHub**，仓库层做了如下规范化。

| 类别 | 文件 | 说明 |
| --- | --- | --- |
| 首页 | `README.md` / `README.CN.md` | 双语项目首页：Hero + 徽章 + 差异化亮点 + 架构流水线图 + 快速开始 + 技术栈 + API + 路线图 |
| 开发文档 | `DEV_DOC.md` | 本文件，记录目录结构 / 功能清单 / 与上游差异 / 注意事项 |
| 许可证 | `LICENSE` / `LICENSE-Live2D.md` | MIT；Live2D 示例模型单独声明 |
| 版本控制 | `.gitignore` / `.gitattributes` | 分层忽略（第三方运行时 / 个人素材 / 状态数据 / 打包产物）；统一 LF、二进制标记、Linguist 优化 |
| 编辑器 | `.editorconfig` | 统一缩进 / 换行 / 字符集 |
| 提交钩子 | `.pre-commit-config.yaml` | ruff + 文件卫生 + 大文件拦截 + TOML/YAML/JSON 校验 + 私钥检测 |
| 容器 | `dockerfile` / `.dockerignore` | 基于 `uv` + `pyproject.toml` + `run_server.py` |
| 社区 | `.github/ISSUE_TEMPLATE/`、`PULL_REQUEST_TEMPLATE.md`、`FUNDING.yml` | 结构化 Issue 表单 / PR 模板 / 赞助配置 |
| 持续集成 | `.github/workflows/ci.yml` | ruff lint + format 检查、多 Python 版本字节编译、`pyproject.toml` 校验 |
| 元数据 | `pyproject.toml` | `name=ai-companion-agent`，含 authors / keywords / classifiers / urls；`ruff`、`pre-commit` 归入 `dev` 可选依赖 |

**`.gitignore` 分层策略**（作品集仓库最容易踩坑的地方）：

1. **用户私有配置** —— `conf.yaml*`（模板除外）
2. **第三方运行时 / 巨型依赖** —— `GPT-SoVITS-v2-240821/`（7w+ 文件）、`MeloTTS/`
3. **个人素材** —— 演示视频、`*.mp4` 等
4. **Live2D 模型** —— 全部不入库（模型授权独立，用户自行放入 `live2d-models/`）
5. **运行时状态** —— `bond_state/`、`long_term_memory/`、`growth_state/`、`reminders/`、`chat_history/`
6. **敏感信息** —— `.env`、API Key、`*.pem`、`*.key`
7. **日志 / 缓存 / 模型 / 打包产物 / IDE 配置**

> ⚠️ 提交前务必确认没有把 `conf.yaml`、模型文件或 `GPT-SoVITS-v2-240821/` 加进暂存区。

---

## 2. 已实现的功能清单

### 2.1 复用并保留的基础模块

| 模块 | 文件 | 说明 |
| --- | --- | --- |
| 多 LLM 适配 | `agent/stateless_llm/*.py` | OpenAI 兼容、Claude、Ollama、llama.cpp |
| 多 ASR 引擎 | `asr/*.py` | sherpa-onnx / FunASR / Whisper / Azure / Groq |
| 多 TTS 引擎 | `tts/*.py` | Edge TTS / GPT-SoVITS / MeloTTS / CosyVoice / Bark / Azure / Fish / Coqui / Sherpa-onnx / pyttsx3 / xTTS |
| VAD | `vad/*.py` | Silero VAD |
| 翻译 | `translate/*.py` | DeepLX / 腾讯翻译 |
| Live2D 表情 | `live2d_model.py` | 模型加载、表情 tag 解析（`emotionMap`）|
| Live2D 动作 | `live2d_model.py` + `model_dict.json.motionMap` | body motion tag 解析（`[motion:tag]` → 动作组）|
| 群聊 | `chat_group.py` + `conversations/group_conversation.py` | 多角色会话 |
| 配置管理 | `config_manager/` | YAML schema 化校验 |
| 聊天历史持久化 | `history_store.py` | 按 persona_id + session_id 存盘 |
| 安装辅助 | `utils/install_utils.py` | 检查 `pixi` / `uv` 环境 |
| UE 插件 | `OpenLLMVTuberPlugin/` | WebSocket / Live2D 集成（已含 `MotionMap` 字段）|

### 2.2 本次新增 / 重写

#### A. 好感度系统（affinity）— `src/lingxi_pet/affinity.py`

设计要点：
- **每个角色（`persona_id`）一份长期状态**，保存在 `bond_state/<persona_id>.json`
- **不依赖 LLM 判定**，纯规则：
  - 用户每发一条消息 → `+base_delta`
  - 超过 `long_message_chars` 字 → 额外 `+long_message_bonus`
  - 命中 `positive_keywords` → `+positive_bonus`
  - 命中 `negative_keywords` → `-negative_penalty`
  - 完全静默 `N` 天 → `-min(N × daily_decay, max_decay)`
- **六档等级**：`陌生 → 眼熟 → 熟悉 → 亲近 → 喜欢 → 挚爱`，每档对应一段「语气指引」
- **逐轮注入系统提示词**：`to_prompt()` 生成一段对模型「指导语气」的中文说明，明确禁止模型复述指数
- **REST 查询**：`GET /api/affinity` 返回当前快照

#### B. 空闲主动搭话（proactive companion）— `src/lingxi_pet/conversations/proactive.py`

设计要点：
- **每客户端一个独立计时器**（`asyncio.Task`）
- **触发条件全部满足**才执行：
  1. `enabled: true`
  2. 用户静默 ≥ `idle_seconds`（默认 90s）
  3. 距上次主动 ≥ `min_interval_seconds`（默认 300s）
  4. 当前小时在 `active_hours`（如 `"9-23"` 或跨天 `"22-6"`，空 = 不限）
  5. 当前没有正在进行的对话
- **触发用的 prompt 不会写入聊天记忆**（用 `trigger_proactive_conversation` 而不是正常的对话流）
- **首次连接问候**：`greeting_on_connect: true` 时，前端一连上就先用 `greeting_delay_seconds` 等待再打招呼
- **prompt 池**：每次从 `prompts[]` 随机抽一条，避免重复

#### D. 桌宠模式 / 一键启动器 — `desktop_pet.py` + `src/lingxi_pet/routes.py`

`desktop_pet.py` 做的事：
1. 读取 `conf.yaml` 拿到 host / port（默认 `127.0.0.1:12393`）
2. 探测端口是否已有服务；没有则 `subprocess.Popen` 启动 `run_server.py`
3. 等待端口可连（最长 600s，留给 ASR/TTS 模型加载）
4. 自动找到 Edge / Chrome，用 `--app=<url>` 启动应用窗口（无地址栏/标签页）
5. **按窗口标题 `AI Companion Agent 桌宠` 定位句柄**，调用 Win32 `SetWindowPos` 把它摆到屏幕右下角并置顶
6. 监听窗口关闭 / Ctrl-C → 关闭由本启动器拉起的后端（已有服务不会被关）
7. 全程日志写入 `logs/desktop_pet.log` 和 `logs/desktop_pet_server.log`，异常弹 MessageBox

`/pet` 路由做的事（`routes.py`）：
- 读取 `frontend/index.html`
- **强制改 `<title>` 为 `AI Companion Agent 桌宠`**（启动器靠这个定位窗口）
- **注入 Electron 桥接垫片**（`PET_BRIDGE_SHIM`）：用 Web API 伪造 `window.api` / `window.electron.ipcRenderer`，让前端以为自己是 Electron 桌面端，从而走 pet 分支（只渲染 Live2D + 输入框 + 麦克风）

启动脚本：
- `启动AI桌宠.bat` — 用 `pythonw.exe`，无控制台窗口
- `启动AI桌宠-调试.bat` — 用 `python.exe`，日志可见，按任意键继续

#### E. Function Calling 工具系统 — `src/lingxi_pet/agent/tools/`

设计要点（**与厂商无关的文本协议**，避免被 OpenAI tools schema 绑定）：
- 协议标签：`<tool_call>{"name": "...", "arguments": {...}}</tool_call>`
- 工具描述通过 `build_tool_system_prompt()` 拼到 system prompt 后面
- `ToolCallStreamFilter` 在流式输出中识别前缀，必要时短暂缓冲（不卡顿）
- `extract_tool_calls` 解析完整文本（支持 ```json``` 包裹，允许多次调用）
- `ToolRegistry.execute` 永远不抛异常（异常返回 `[error] ...`）
- 阻塞 IO 自动放进 `run_in_executor`

**容错设计（重要，2026-09 修复）**：模型并不总是「只输出工具调用」，因此链路做了两层兜底，
避免出现「嘴上答应、实际没做」或「把协议原文念给用户」：

1. **允许前缀文字**：`ToolCallStreamFilter` 在 TEXT 模式下一旦发现 `<tool_call>` 开标签，
   立即切换到 TOOL 模式；`_chat_function_factory` 也以「能否 `extract_tool_calls` 解析出调用」
   为判据，而不是只看流过滤器的模式判定。模型先说「好的，我这就帮你打开」再调用工具同样会执行。
2. **允许异常闭合标签**：部分模型（如 DeepSeek）会输出非标准闭合标签或干脆不闭合。
   解析统一改为「从开标签之后提取第一个完整 JSON 对象」，`strip_tool_blocks` / `ToolTagScrubber`
   也会连同异常闭合标签一起剥离，绝不把标签原文交给 TTS。
3. **反幻觉约束**：提示词规则第 6 条要求「搜索 / 打开 / 查看」类请求必须先调用工具，
   禁止未调用就声称「已经帮你搜好了」。

**内置工具（16 个）**：
| 工具 | 说明 | 文件 |
| --- | --- | --- |
| `open_app(app_name)` | 启动本机应用（开始菜单快捷方式 → App Paths 注册表 → 常见安装目录 → PATH） | `builtin.py` |
| `open_website(target)` | 打开网址；识别「在B站搜索某视频」长句；否则退回必应搜索 | `builtin.py` |
| `search_on_site(site, keyword)` | **站内搜索**：25 个内置站点的搜索 URL 模板（B站 / 知乎 / 淘宝 / GitHub…），未收录站点退回全网搜索 | `builtin.py` |
| `play_music(genre)` | 打开网易云歌单 | `builtin.py` |
| `get_weather(city)` | 天气查询（演示数据） | `builtin.py` |
| `set_reminder(text)` / `list_reminders()` | 提醒事项（进程内；持久化调度见 `reminder_scheduler.py`） | `builtin.py` |
| `get_desktop_info()` | 桌面路径 + 顶层条目数（兼容中文 Windows / OneDrive 重定向） | `desktop.py` |
| `list_desktop_files(keyword, file_type, limit, subfolder)` | 按关键词 / 类型列桌面文件，按修改时间倒序 | `desktop.py` |
| `find_latest_file(keyword, file_type)` | 找桌面上最近修改的文件 | `desktop.py` |
| `read_desktop_text_file(file_name, max_chars)` | 读桌面文本文件 | `desktop.py` |
| `open_desktop_file(file_name)` | 用默认程序打开 | `desktop.py` |
| `look_at_screen(question)` | 截屏 → 视觉模型 → 文字描述 | `vision.py` |
| `remember_fact(text, category)` | 写入长期记忆 | `memory.py` |
| `recall_memory(query, top_k)` | 检索长期记忆 | `memory.py` |
| `forget_memory(keyword)` | 删除记忆条目 | `memory.py` |

站点别名归一化在 `_resolve_site()`：支持中英文别名、域名（`bilibili.com`）、尾巴赘词（`知乎网`）
以及带前导语的自然语言切分结果（`帮我在B站`）。

启用方法：在 `conf.yaml` 的 `agent_config` 下设置 `basic_memory_agent.enable_tools: true`，
可选白名单为 `basic_memory_agent.tools`（注意键名是 `tools`）。

> 工具能力完全由上述自研系统提供，原 MCP 相关字段（`use_mcpp` /
> `mcp_enabled_servers`）已从代码与配置中彻底移除，不再有任何作用。

#### F. 字幕 / 指令广播通道 — `src/lingxi_pet/routes.py`

- 新增只读 WebSocket：`/ws/subtitles`
- 服务端把 ASR 结果以 `{"type": "user_speech", "text": "..."}` 广播给所有订阅者
- 不影响 `/client-ws` 主业务链路

`command_client.py`（独立客户端）：
- 订阅 `/ws/subtitles`
- 用户文本命中 `COMMANDS` 里的关键词就执行
- 默认配置：`打开B站` / `打开哔哩哔哩` → `https://www.bilibili.com`，`播放音乐` → `https://music.163.com`，`我的电脑` → 文件管理器
- 通过 `--uri` 或环境变量 `OLV_WS_URI` 改服务端地址

#### G. 路由总览（`GET /` 注册结果）

```
WebSocket /ws/subtitles      只读广播通道（字幕、指令）
WebSocket /client-ws         业务前端 WebSocket（同时承载 pet-mood / xp-event 推送）
WebSocket /tts-ws            TTS 服务
GET         /pet             桌宠模式页面（HTMLResponse，含桥接垫片）
GET         /api/affinity    好感度快照
GET         /api/pet-mood    桌宠情绪快照（新增 J）
GET         /api/xp          XP / 等级 / 成就快照（新增 L）
GET         /api/reminders   列出某角色提醒（include_done=true 可看历史；新增 K）
POST        /api/reminders   手动创建一条提醒（新增 K）
DELETE      /api/reminders/{id} 取消某条提醒（新增 K）
GET         /api/desktop     当前桌面感知快照（新增 M）
GET         /web-tool        ASR/TTS 调试工具（302 跳转）
GET         /web_tool        同上，备用路径
POST        /asr             接收音频文件做语音识别（按 RIFF 头动态解析 data chunk，命中后广播 user_speech）
```

#### H. 长期记忆（Long-term Memory）— `src/lingxi_pet/long_term_memory.py`

每个角色独立维护一份「跨会话的事实清单」，每轮自动召回 top-k 注入系统提示词，让 AI 能记住「用户的名字 / 爱好 / 待办 / 提到的人」等不会随对话结束而消失的信息。

设计要点：

- **零额外依赖**：纯本地 JSON 文件 + 关键词 overlap 召回（不依赖向量库；需要时再换）
- **不阻塞主对话**：所有 IO / 摘要都在后台任务里跑；写盘 2 秒去抖
- **接入成本最小**：沿用 `bind_affinity_to_context` 的调用模式，新增 `bind_long_term_to_context` 即可
- **防御性 try**：长期记忆的任何异常都不应影响正常对话

存储格式 `long_term_memory/<persona_id>.json`：

```json
{
  "persona_id": "zh_mili_01",
  "facts": [
    {
      "id": "uuid",
      "category": "preference",
      "text": "用户喜欢草莓口味",
      "weight": 1.0,
      "added_at": "2026-09-21T12:34:56",
      "last_hit_at": null,
      "hits": 0
    }
  ]
}
```

类别（当前实现只覆盖以下四类，`misc` 仅作为内部兜底）：

| 类别 | 中文名 | 抽取正则示例 |
| --- | --- | --- |
| `identity` | 身份 | `我叫X` / `我是X` / `my name is X` |
| `preference` | 偏好 | `我喜欢X` / `我最爱X` / `我不喜欢X` / `i love X` / `i hate X` |
| `task` | 待办 | `提醒我X` / `记一下X` / `remind me to X` |
| `relationship` | 关系 | `我老婆叫X` / `my friend X` |

核心 API：

```python
from src.lingxi_pet.memory_core import (
    MemoryCore,
    get_long_term_manager,
    bind_long_term_to_context,  # 召回 + 注入 system prompt（推荐用）
    remember_from_message,  # 从单条用户消息里抽 + 写
    extract_facts_from_text,  # 纯规则抽取：身份 / 偏好 / 待办 / 关系
)

# 写入（自动按 persona_id 存到 long_term_memory/<uid>.json）
remember_from_message(persona_id, config, user_input_text)

# 读取（与 bind_affinity_to_context 平级，注入到 agent.set_extra_system_prompt）
bind_long_term_to_context(context, query=user_input_text)
```

自动抽取覆盖：
- **身份**：`我叫X` / `我是X` / `my name is X`
- **偏好（正向）**：`我喜欢X` / `我最爱X` / `我最喜欢X` / `i love X`
- **偏好（负向）**：`我不喜欢X` / `我最讨厌X` / `i hate X`
- **待办**：`提醒我X` / `记一下X` / `remind me to X`
- **关系**：`我老婆叫X` / `my friend X` 等

不调用额外 LLM（零 token 成本），召回率一般但可控。若需要更高质量，可在 `extract_facts_from_text` 旁接一个 LLM 抽取器，但当前实现只用规则抽取。

召回算法：字符级 + 2-gram + 单词级关键词 overlap，命中后该事实 `weight` 自增 0.05（封顶 2.0）。事实条目达到 `max_facts`（默认 200）后按 `(weight, hits)` 升序淘汰最低权重且最少被命中的事实。

**接入处**（`conversation_handler.py`）：每收到 ASR 转出来的用户文字，就先 `bind_long_term_to_context` 注入，再 `remember_from_message` 写库。整个流程包在 `try/except` 里，任何异常都不影响对话。

#### I. Live2D 动作（Motion）系统 — `live2d_model.py` + `model_dict.json.motionMap` + `prompts/utils/live2d_motion_prompt.txt`

把 Live2D 的 body motion 也接进 LLM 的写作约定里：在 LLM 回复里插 `[motion:tag]`，后端提取成动作组名（`Actions.motion`）发给前端，前端按 `model.motion3.json` 的动作组随机挑一个播。

**两步走**：

**第一步：在 `model_dict.json` 给模型加 `motionMap`**

```jsonc
{
  "name": "mao_pro",
  "motionMap": {
    "idle":      "Idle",  // 文本 tag → model3.json 里的动作组
    "tap_body":  "",       // "" = 模型 default 组（匿名组）
    "shake":     "",
    "flick_head":"",
    "special":   ""
  }
}
```

`tag` 是给 LLM 用的「写作约定」，可以起任何便于 LLM 理解的名字（"laugh" / "sad" / "wave"），只要对应到模型实际存在的动作组。

**第二步：在 `conf.yaml` 启用动作 prompt**

```yaml
system_config:
  tool_prompts:
    live2d_motion_prompt: "live2d_motion_prompt"
```

`prompts/utils/live2d_motion_prompt.txt` 会自动把 `motionMap` 的所有 tag 渲染到 `[<insert_motionmap_keys>]` 占位符里，告诉 LLM 有哪些 tag 可用：

```
默认提供动作选项：
[motion:idle] [motion:tap_body] [motion:shake] [motion:flick_head] [motion:special]

如果当前情绪 / 语境需要身体动作辅助表达，从上表中选择最贴切的 tag 并插入 `[motion:tag]`。
要点：
- 不要堆砌动作：单个回复里最多 1~2 次 [motion:tag]，且优先放在情绪变化处
- 动作只用来强调语气，不会被 TTS 念出来；TTS 只念 [motion:tag] 之外的部分
- 若无可用动作（动作表为空），直接忽略这一段即可
```

**后端 / 前端协议**：

```text
LLM 写：    "早安！[motion:shake]今天天气真好呀"
                          ↓ Actions extractor
后端转发：   {"e": "早安！今天天气真好呀", "actions": {"motion": [""]}}
                          ↓
前端：       收到 actions.motion = [""] → 查 model.motion3.json 的 "" 组 →
             按内置权重（mtn_02:30 / mtn_03:30 / special_01:20 ...）随机挑一个播
```

核心 API（与 emotion 一一对应）：

```python
live2d_model.motion_map  # tag → 动作组
live2d_model.motion_str  # "[motion:idle] [motion:shake] ..."
live2d_model.extract_motion(text)  # ["shake", "tap_body"]
live2d_model.remove_motion_keywords(text)  # "去掉 [motion:...] 后的文本"
```

**UE 端**：`LLVTTypes.h` 已经声明了 `TMap<FString, FString> MotionMap`（与后端协议对齐），UE 客户端无需改 C++。

**前端清理**：TTS 不能念 `[motion:...]`，所以前端在送 TTS 之前要用 `remove_motion_keywords`（CSS 后端会同时承担）去掉这些 tag。前端代码在 `frontend/assets/main-*.js` 里（单独的 git 仓库），由前端 repo 同步更新后端协议。

**已有 motionMap 的模型**（`model_dict.json`）：

| 模型名 | Cubism | motionMap 标签 | 实际动作组 |
| --- | --- | --- | --- |
| `mao_pro` | 3 | `idle / tap_body / shake / flick_head / special` | `Idle` + 默认空组（`""`） |
| `shizuku` | 2 | `idle / tap_body / shake / flick_head / pinch_in / pinch_out` | 一一对应（同名组） |

#### J. 情感反馈循环（Pet Mood）— `src/lingxi_pet/pet_mood.py`

把对话流事件（开始 / 结束 / 出错 / 长时间静默）翻译成桌宠的「情绪」状态，再以两条路径输出：

1. **注入 LLM system prompt** — 让角色带着这份情绪自然地回复；
2. **推送到 `/client-ws`** — 前端拿到 `{type:"pet-mood", mood, expression}` 即可切换 Live2D 表情。

**Mood 枚举**：

```text
idle      — 默认 / 闲
curious   — 对话开始
thinking  — 思考中（占位）
happy     — 对话顺利完成
concerned — 对话出错 / 负面关键词命中
excited   — 升级 / 完成提醒 / 完成成就
```

**核心数据**：进程级单例 `PetMoodMachine`（`get_pet_mood_machine()`），按 `persona_id` 维护 `PetMoodState{mood, reason, last_event_ts}`。状态切换通过监听器列表广播，单个监听器抛错不会影响其它订阅者。

**核心 API**：

```python
from src.lingxi_pet.pet_mood import (
    PetMood,
    PetMoodState,
    PetMoodMachine,
    get_pet_mood_machine,
    record_chat_event,  # 对话流事件 → mood 切换的统一入口
    bind_pet_mood_to_context,  # 把当前 mood 写入 agent._extra_prompt_sections["pet_mood"]
    build_mood_prompt_block,
)

# 对话开始时
record_chat_event(context, kind="start")  # → curious
# 对话正常结束时
record_chat_event(context, kind="end")  # → happy
# 对话出错
record_chat_event(context, kind="error")  # → concerned
# 用户长时间静默（外部定时器触发）
record_chat_event(context, kind="user_idle")  # → idle
```

**接入处**（`single_conversation.py`）：
- 成功返回 → `record_pet_mood_event(context, kind="end")`
- `except Exception` → `record_pet_mood_event(context, kind="error")`
- `finally` 只做 cleanup（不切 mood）

**接入处**（`conversation_handler.py`）：用户发言时立刻 `record_chat_event(context, kind="start")` → 让 LLM 第一句回复就带情绪。

**接入处**（`ws_gateway.py`）：通过 `_register_event_broadcasts()` 把 `_on_pet_mood_change` 注册到全局监听器，每次 mood 变化都会向该 `persona_id` 当前已连接的 `/client-ws` 推送：

```json
{"type":"pet-mood","persona_id":"zh_mili_01","mood":"happy","expression":"happy","reason":"上一轮对话顺利结束","ts":1695123456.0}
```

**配置项**（`pet_mood_config`）：
- `enabled`（默认 True）
- `prompt_max_chars`（默认 220）
- `enable_start` / `enable_end` / `enable_error` / `enable_user_idle`（可单独关掉某类事件的情绪切换）

#### K. 自然语言提醒（Reminder Scheduler）— `src/lingxi_pet/reminder_scheduler.py`

让用户直接说「半小时后提醒我开会」「明天下午 3 点开会」「每周一上午 9 点开周会」，系统解析后调度，到点让 AI 用一句话自然地提醒。

**三层结构**：

1. **解析器**：`parse_natural_reminder(text)` → 返回 `None` 或 `{fire_at, content, repeat_rule}`。
   - 触发关键词：`提醒我` / `提醒一下` / `记得叫我` / `提醒` / `remind me` / `call me`
   - 相对时间：`半小时后` / `X分钟后` / `X小时后` / `X天后` / `一会儿` / `等下`
   - 绝对时间：`今天/明天/后天 + 上午/下午/晚上 + X点Y分` / `HH:MM`
   - 重复规则：`每天X点Y分` / `每周X上午Y点`
2. **调度器**：进程级单例 `ReminderScheduler`（`get_reminder_scheduler()`），每 `tick_seconds`（默认 5s）扫一次，到点调用监听器；支持 daily / weekly 自动续期。
3. **持久化**：`reminders/<persona_id>.json`，存当前所有 reminder（含 `status`/`fire_at`/`repeat_*`），重启自动加载。

**核心 API**：

```python
from src.lingxi_pet.reminder_scheduler import (
    Reminder,
    ReminderScheduler,
    RepeatRule,
    get_reminder_scheduler,
    parse_natural_reminder,
    bind_reminders_to_context,  # 把 active 列表写入 agent._extra_prompt_sections["reminders"]
)

scheduler = get_reminder_scheduler()
scheduler.start()  # 在 run_server.py 启动后台任务
scheduler.stop()  # atexit 清理

# 创建
reminder = scheduler.schedule(
    persona_id="zh_mili_01",
    fire_at="2026-09-21T15:30:00",
    content="开会",
    repeat_rule="none",  # or "daily" / "weekly"
)
# 取消 / 完成 / 列出
scheduler.cancel(persona_id, reminder.id)
scheduler.mark_done(persona_id, reminder.id)
scheduler.list(persona_id, include_done=False)

# 自然语言解析（conversation_handler.py 内每条用户消息都跑一次）
parsed = parse_natural_reminder("半小时后提醒我喝水")
if parsed:
    scheduler.schedule(
        persona_id, parsed["fire_at"], parsed["content"], parsed["repeat_rule"]
    )
```

**接入处**（`conversation_handler.py`）：每条用户发言都先 `bind_reminders_to_context`（注入待办），然后 `parse_natural_reminder` 探测是否是新提醒请求。

**接入处**（`run_server.py`）：启动时 `get_reminder_scheduler().start()`，退出时 `stop()`。

**到点通知**：通过监听器把 fire 事件转给 LLM，让 AI 主动发一条自然语言提醒（`prompts/...` 内的提醒模板）。

**配置项**（`reminder_config`）：
- `enabled`（默认 True）
- `prompt_max_chars`（默认 300）

#### L. XP / 等级 / 成就系统 — `src/lingxi_pet/xp_system.py`

每条消息 / 摸头 / 完成提醒 / 专注分钟都会结算 XP。升级时广播 `xp-event` 给前端，前端可触发专属 Live2D 表情 / 粒子特效。**纯本地，不依赖外部服务，删除 `growth_state/<persona_id>.json` 即可重置**。

**事件类型 & 默认 XP**：

| 事件 | 来源 | 默认奖励 |
| --- | --- | --- |
| `chat_message` | 每条用户消息 | `base_xp_per_message`（默认 5） |
| `tap_pet` | 前端 `pet-event{event:"tap_pet"}` | `tap_pet_xp`（默认 2） |
| `complete_reminder` | 完成提醒时自动触发 | `complete_reminder_xp`（默认 10） |
| `focus_minute` | 前端 `pet-event{event:"focus_minutes", minutes:N}` | `focus_minute_xp × N`（默认 1/分钟） |

**加成规则**（与 affinity 共享）：
- 长消息（> `long_message_chars`）：+`long_message_bonus`
- 命中正面关键词：+`positive_keyword_bonus` × 命中数

**升级曲线**：`xp_for_next_level(L) = level_curve_base + L × level_curve_step`；默认 `20 + L × 10`，上限 `max_level`（默认 50）。满级后 `xp_for_next_level` 返回 0。

**成就**（`achievement_keys` 中启用哪些就检查哪些）：

| Key | 触发 |
| --- | --- |
| `first_chat` | 第一次 `chat_message` |
| `first_tap` | 第一次 `tap_pet` |
| `first_reminder` | 第一次 `complete_reminder` |
| `level_5` | 升到 5 级 |
| `level_10` | 升到 10 级 |

**核心 API**：

```python
from src.lingxi_pet.xp_system import (
    XPState,
    XPSystem,
    get_xp_system,
)

xp = get_xp_system()
payload = xp.record_event(
    persona_id=context.character_config.persona_id,
    event_name="chat_message",
    config=xp_config,
    content=user_input_text,
    # extra_xp=0  # 默认 0，前端报 focus_minutes 时手动计算后传入
)
# payload: {event, xp_delta, new_total, level, previous_level,
#           level_up, achievements_unlocked, achievements_total}

# 快照（用于 /api/xp）
xp.snapshot(persona_id, config=xp_config)
```

**接入处**：
- `conversation_handler.py`：每条用户发言结算 `chat_message` XP。
- `ws_gateway._handle_pet_event`：前端发 `pet-event`（`tap_pet` / `focus_minutes`）时结算。
- `reminder_scheduler` 监听器：到点 fire 后自动算 `complete_reminder` XP。

**广播协议**（`/client-ws`）：
```json
{"type":"xp-event","persona_id":"...","event":"chat_message",
 "xp_delta":7,"new_total":42,"level":3,"previous_level":2,
 "level_up":true,"achievements_unlocked":["first_chat"],"achievements_total":["first_chat"]}
```

**配置项**（`xp_config`）：
- `enabled`、`base_xp_per_message`、`tap_pet_xp`、`complete_reminder_xp`、`focus_minute_xp`
- `level_curve_base`、`level_curve_step`、`max_level`
- `long_message_chars`、`long_message_bonus`、`positive_keyword_bonus`、`positive_keywords`
- `achievement_keys`

#### M. 桌面感知（Desktop Awareness）— `src/lingxi_pet/desktop_awareness.py`

Windows 下通过 ctypes 调用 `user32` / `psapi` / `kernel32` 读取「前台应用 + 窗口标题 + 鼠标位置九宫格」，后台线程每 N 秒采样一次，结果注入 system prompt，让 AI 自动贴合用户当前在做什么。

**采样字段**：
- `app`：前台进程的可执行文件名（如 `Code` / `Spotify` / `WeChat`）
- `title`：前台窗口标题（最长 `max_title` 字符，超出截断；命中 `blocked_substrings` 则显示 `[屏蔽]`）
- `category`：基于应用名映射的分类（`IDE` / `browser` / `terminal` / `media` / `chat` / `office` / `design` / `other`）
- `region`：鼠标位置 3×3 网格（`top-left` / `top-center` / `top-right` / `middle-left` / ... / `bottom-right`）

**采样流程**：
1. `_DesktopObserver` 是模块级单例（`get_desktop_snapshot()`），后台 `threading.Thread`（daemon）每 `poll_interval`（默认 2s）采一次；
2. 写入 `self._latest`（带锁），前端调用 `get_desktop_snapshot()` 时**直接读缓存，不阻塞主线程**；
3. 非 Windows 平台自动退化为 stub，`supported=False`；`bind_desktop_context_to_context` 在这种情况下不会写 prompt。

**核心 API**：

```python
from src.lingxi_pet.desktop_awareness import (
    DesktopSnapshot,
    configure,
    start,
    stop,
    get_desktop_snapshot,
    bind_desktop_context_to_context,
)

# 在 run_server.py 启动时
configure(
    poll_interval=2.0,
    max_title=120,
    blocked_substrings=["密码", "私密", "Private"],
    categorize=True,
)
start()
# 在 atexit
stop()

# 注入到当前角色的 system prompt（每轮对话调用一次）
bind_desktop_context_to_context(context)
```

**接入处**（`conversation_handler.py`）：收到用户发言时 `bind_desktop_context_to_context(context)` → 自动写 `_extra_prompt_sections["desktop"]`。

**REST 调试**：`GET /api/desktop` 返回当前快照（`app` / `title` / `category` / `region` / `ts`），方便排查「为什么 LLM 没看到桌面信息」。

**配置项**（`desktop_awareness_config`）：
- `enabled`（默认 True）
- `poll_interval`（默认 2.0 秒，最低 0.5 秒）
- `max_title`（默认 120 字符）
- `blocked_substrings`（默认 `[]`，命中则显示 `[屏蔽]`）
- `categorize`（默认 True）
- `prompt_max_chars`（默认 400）

#### N. 多段 system prompt 注入机制 — `BasicMemoryAgent`

**问题背景**：旧实现 `agent._extra_system_prompt` 是单一字符串，导致 `bind_affinity_to_context` → `bind_pet_mood_to_context` → `bind_reminders_to_context` ... 多个模块按顺序写入时，**后写入的会覆盖先写入的**（除个别用 `(previous + "\n\n" + block)` 拼接的）。

**新机制**：

```python
# basic_memory_agent.py
self._extra_prompt_sections: Dict[str, str] = {}  # 段 dict
self._extra_system_prompt: str = ""  # 兼容旧字段：每次写入段时同步刷新


# 旧 API（保留）：写到 "default" 段
def set_extra_system_prompt(self, extra: str) -> None:
    self._extra_prompt_sections["default"] = extra or ""
    self._extra_system_prompt = self._compose_extra_sections()


# 新 API：各模块各自写自己的段
def set_extra_prompt_section(self, key: str, content: str) -> None:
    if not content:
        self._extra_prompt_sections.pop(key, None)  # 空字符串 = 删除该段
    else:
        self._extra_prompt_sections[key] = content
    self._extra_system_prompt = self._compose_extra_sections()


# 拼接：所有段按 key 顺序、段间空行
def _compose_extra_sections(self) -> str:
    values = [v for v in self._extra_prompt_sections.values() if v]
    return "\n\n".join(values)
```

**5 个模块各自的 key**（互不覆盖）：

| 模块 | key |
| --- | --- |
| `affinity.bind_affinity_to_context` | `affinity` |
| `long_term_memory.bind_long_term_to_context` | `long_term` |
| `pet_mood.bind_pet_mood_to_context` | `pet_mood` |
| `reminder_scheduler.bind_reminders_to_context` | `reminders` |
| `desktop_awareness.bind_desktop_context_to_context` | `desktop` |

**每个 `bind_*` 的回退策略**：

```python
try:
    agent = context.agent_engine
    if hasattr(agent, "set_extra_prompt_section"):
        agent.set_extra_prompt_section("<key>", block)
    else:
        # 兼容旧 Agent：直接拼到 _extra_system_prompt
        previous = getattr(agent, "_extra_system_prompt", "") or ""
        agent._extra_system_prompt = (previous + "\n\n" + block).strip()
except Exception:
    return ""  # 防御：永远不让 prompt 注入影响对话
```

**配置关闭时的清理**：

```python
# 例如 conf 里 affinity_config.enabled=false 时
agent.set_extra_prompt_section("affinity", "")  # 删除该段，下次 LLM 请求不带它
```

---

## 3. 本次重构记录

### 3.1 删除的冗余文件

| 文件 | 处理 | 原因 |
| --- | --- | --- |
| `run_server_0.py` | 删除 | 注释里写「备用入口，使用上游原版 server」—— 已被 `run_server.py` 完全取代 |
| `tool_ours.py` | 删除 | 文档注释里自己写「兼容层（deprecated）」，所有函数已迁移到 `agent/tools/` |
| `conf.yaml.backup` | 删除 | 升级脚本会重新生成，不需要在仓库里 |
| `src/lingxi_pet/server.py` | 删除 | 已被新 `server.py` 取代（前者只是空壳，没有字幕广播） |
| `src/lingxi_pet/routes.py` | 删除 | 已被新 `routes.py` 取代（前者没有 `/pet`、没有 `/ws/subtitles`） |
| `src/lingxi_pet/ws_gateway.py` | 删除 | 已被新 `ws_gateway.py` 取代（前者没有主动搭话调度） |
| `src/lingxi_pet/conversations/conversation_handler.py` | 删除 | 已被新 `conversation_handler.py` 取代 |
| `src/lingxi_pet/conversations/single_conversation.py` | 删除 | 已被新 `single_conversation.py` 取代 |

### 3.2 重命名的文件

去掉后缀 `_78`（之前是临时副本，新版已经稳定）：

```
server_78.py                       -> server.py
routes_78.py                       -> routes.py
websocket_handler_78.py            -> ws_gateway.py
conversations/conversation_handler_78.py -> conversations/conversation_handler.py
conversations/single_conversation_78.py -> conversations/single_conversation.py
```

### 3.3 包重命名

- 目录：`src/lingxi_pet/` → `src/lingxi_pet/`
- `import` / `from .` 全部同步更新（含 `desktop_pet.py`、`run_server.py`、`migrate.py`、`merge_configs.py` 等根目录脚本）
- `pyproject.toml` 的 `name` 与 `tool.pixi.pypi-dependencies` editable path 同步更新

### 3.4 对外显示名 / 启动脚本

| 位置 | 旧 | 新 |
| --- | --- | --- |
| `pyproject.toml` description | "Talk to any LLM with hands-free voice interaction..." | "AI Companion Agent — voice-interactive desktop companion with Live2D avatar, transparent desktop pet mode, long-term affinity & proactive chat" |
| `PET_WINDOW_TITLE` | "Open-LLM-VTuber 桌宠" | "AI Companion Agent 桌宠" |
| `desktop_pet.py` 浏览器 profile 目录 | `OpenLLMVTuberPet` | `AIAgentPet` |
| 启动脚本 | `启动桌宠.bat` / `启动桌宠-调试.bat` | `启动AI桌宠.bat` / `启动AI桌宠-调试.bat` |
| 打包脚本 | `打包桌宠EXE.bat` | `打包AI桌宠EXE.bat` |
| README | 旧版 Open-LLM-VTuber 文案 | 改为强调本项目的修改 / 优化点 + 联网分析的下一步方向 |

### 3.5 文档站引用统一

README / 错误消息 / 注释里指向外部文档站 `open-llm-vtuber.github.io` 的链接已全部移除，
避免把读者引向与本项目无关的站点。原项目仓库地址只在 License 段做一次性致谢，
不作为面向用户的功能性链接出现。

### 3.6 UE 插件

仅更新 `.uplugin` 的 `FriendlyName` / `Description` / `CreatedBy` 以及几个 `.h` 的 tooltip 文案。**模块名 `OpenLLMVTuber` 与目录 `OpenLLMVTuberPlugin/` 保持不变**（UE 插件改名需要同步修改 `.Build.cs` 并重新生成 `.uplugin` GUID，影响面大）。

### 3.7 验证

完成上述改动后跑了以下验证（详见 `desktop_pet.py` 模块顶端注释 + 本节）：

```bash
# 1. 全模块 import
py -c "from src.lingxi_pet.routes import create_routes, PET_WINDOW_TITLE;
       from src.lingxi_pet.server import WebSocketServer;
       from src.lingxi_pet.ws_gateway import WsGateway;
       from src.lingxi_pet.conversations.conversation_handler import handle_conversation_trigger;
       from src.lingxi_pet.affinity import AffinityManager, get_affinity_manager;
       from src.lingxi_pet.agent.tools import build_default_registry"
# => all imports OK
# => PET_WINDOW_TITLE = 'AI Companion Agent 桌宠'

# 2. 所有 .py 编译
py -c "import py_compile, pathlib
for p in pathlib.Path('src').rglob('*.py'):
    if '__pycache__' in str(p): continue
    py_compile.compile(str(p), doraise=True)"
# => src/ + root *.py files all compile OK

# 3. 路由注册
py _check_routes.py
# => routes count: 8
#    /ws/subtitles  /client-ws  /pet  /api/affinity  /web-tool  /web_tool  /asr  /tts-ws

# 4. 入口脚本可启动
py run_server.py --help
# => usage: run_server.py [-h] [--verbose] [--hf_mirror]
#    AI Companion Agent Server
```

> 注：`GPT-SoVITS-v2-240821/runtime/tcl/...` 下有几个来自其自带运行时的 `.py` 出现 `TabError`，与本项目无关，已排除。

### 3.8 Bug 修复清单（最近一轮）

| # | Bug | 修复 |
| --- | --- | --- |
| 1 | **bind_affinity 覆盖其它模块 prompt 段**：`bind_affinity_to_context` 旧逻辑直接写 `agent._extra_system_prompt`，导致同会话里 `bind_pet_mood` / `bind_reminders` / `bind_long_term` 先注入的段被清空。 | 把 `BasicMemoryAgent` 升级为 `_extra_prompt_sections: Dict[str, str]` 多段机制；5 个 `bind_*` 各自写自己的 key（详见 §2.2 N）。 |
| 2 | **`ws_gateway.py` 使用 `Dict[str, Any]` 但 `from typing import Any` 缺失**：导入失败导致整个模块无法加载，`/client-ws` 起不来。 | 在 `from typing import ...` 行加 `Any`。 |
| 3 | **持久化路径污染 cwd**：`xp_system` / `reminder_scheduler` 默认 `state_dir="growth_state"` / `"reminders"` 是相对路径，会落到启动时的工作目录下（开发期 `cwd=项目根`，但 `desktop_pet.py` 启动时 `cwd` 不一定是项目根）。 | 新增 `_default_state_dir(name)` 函数解析到 `项目根/<name>/`，`XPSystem` / `ReminderScheduler` 默认都走这个。`affinity` / `long_term_memory` 早已用绝对路径，不受影响。 |
| 4 | **`/asr` 路由 WAV header 硬编码 44 字节**：实际 WAV 头在 `data` 子块前还有可扩展的 `fmt ` 子块（`fact` / `LIST` 等），超过 44 字节的 WAV 会被截掉开头几字节导致 ASR 识别失败。 | 改为解析 RIFF 头、循环扫描子块直到找到 `b"data"` 再切片。 |
| 5 | **`run_server.py` 没启动后台服务**：`reminder_scheduler` 和 `desktop_awareness` 模块代码完整，但 `run()` 里只是 import，没有 `start()`，导致「提醒永远不 fire」「桌面感知一直是初始空快照」。 | 在 `run()` 里启动两个后台服务，用 `atexit.register(_shutdown_background_services)` 在退出时 `stop()`。 |
| 6 | **`import lingxi_pet.config` 找不到模块**：验证脚本里错误地尝试 import `lingxi_pet.config`，但 `config` 是 `config_manager` 的子包名，顶层没有 `config.py`。 | 移除错误 import；改用其它模块静态校验。 |

### 3.9 本次新增功能模块清单

| 模块 | 文件 | 接入位置 | 触发事件 | 主要用途 |
| --- | --- | --- | --- | --- |
| 情感反馈循环 | `src/lingxi_pet/pet_mood.py` | `conversation_handler.py`（start）+ `single_conversation.py`（end/error） | `chat_message` 完成 / 失败 | 切换桌宠 mood → 广播 Live2D 表情 + 注入 LLM 心境 |
| 自然语言提醒 | `src/lingxi_pet/reminder_scheduler.py` | `conversation_handler.py`（每条消息解析 + 注入 prompt）+ `run_server.py`（start） | 用户说「半小时后提醒我…」「明天下午 3 点…」「每周一上午 9 点…」 | 后台调度 + 到点触发 LLM 自然语言提醒 |
| XP / 等级 / 成就 | `src/lingxi_pet/xp_system.py` | `conversation_handler.py`（chat_message）+ `ws_gateway._handle_pet_event`（tap_pet / focus_minutes）+ reminder 监听器 | 每条消息 / 摸头 / 完成提醒 / 专注分钟 | 升级曲线 + 成就解锁 + 广播 `xp-event` 给前端 |
| 桌面感知 | `src/lingxi_pet/desktop_awareness.py` | `conversation_handler.py`（每条消息注入）+ `run_server.py`（start） | 后台线程每 2s 采样一次 | 把前台应用 + 鼠标位置注入 LLM system prompt |

**配套改造**（不是新功能、是支撑上面 4 个功能所必需的）：
- `BasicMemoryAgent` 多段 prompt 机制（§2.2 N）
- `routes.py` 新增 5 个 REST API（§2.2 G）
- `ws_gateway.py` 新增 2 个 WS 推送（`pet-mood` / `xp-event`）+ 1 个前端入口（`pet-event`）

### 3.10 作品集规范化（本次）

为把仓库整理成可公开的 GitHub 作品集，做了两类工作：**仓库结构规范**（见 §1.1）与**代码规范**。

**代码规范**

| 项 | 处理 |
| --- | --- |
| 格式化 | `ruff format .` → **119 个文件**，全部通过 `ruff format --check` |
| 导入排序 | `ruff check --select I --fix` → 修复 82 处 |
| Lint 规则 | `pyproject.toml` 中 `[tool.ruff.lint]` 收窄为 `E4/E7/E9/F/I/W6`（正确性 + 导入排序），对既有代码**零告警**；更严格的 `UP`/`B` 可后续增量启用 |
| 真实问题修复 | ① `ws_gateway.py` 的 `WebSocketServer` 前向引用 → 补 `TYPE_CHECKING` 导入（F821）；② 5 处遗留未使用导入（F401，其中 `conversation_handler.py` 的 `bind_pet_mood_to_context` 实际已在 `ws_gateway.py` 绑定，属冗余）；③ `xp_system.py` 未使用变量 `previous_xp`（F841） |
| 过期注释 | `run_server.py` 头部注释仍引用已删除的 `server_78`，已改写；同时移除未使用的 `asyncio` 导入 |

**验证结果**（等同于 CI 的 4 项检查）：

```
ruff check .          → All checks passed!
ruff format --check . → 119 files already formatted
byte-compile src/      → 99 files compiled, 0 failures
tomllib pyproject.toml → OK
```

**同时清理的仓库垃圾**：`run_server_0.py`、`tool_ours.py`、`conversation_handler_78.py` 等空备份文件从 git 索引移除；
上游专用的 `fossa_scan.yml` 删除（个人 fork 无 `fossaApiKey` 会持续失败）。

---

## 4. 日常开发注意事项

### 4.1 启动方式

```bash
# 桌宠模式（Windows 推荐）
启动AI桌宠.bat

# 调试模式（控制台可见日志）
启动AI桌宠-调试.bat

# 手动启动后端
uv run run_server.py
# 默认监听 http://127.0.0.1:12393

# 浏览器
# 网页模式：http://127.0.0.1:12393/
# 桌宠模式：http://127.0.0.1:12393/pet
# ASR/TTS 调试工具：http://127.0.0.1:12393/web-tool
```

### 4.2 关键约束

1. **`PET_WINDOW_TITLE` 必须两边一致**：`src/lingxi_pet/routes.py` 与 `desktop_pet.py`。改了之后启动器会找不到窗口。

2. **`/ws/subtitles` 不阻塞主业务**：服务端只把 ASR 结果单向广播给订阅者；不要把 `/client-ws` 加进 `active_connections`（参见 `routes.py` 里的注释）。

3. **多段 system prompt 钩子**：新模块要把动态段塞进 LLM，必须调用 `agent.set_extra_prompt_section(key, content)`（推荐），或在 `agent` 没有该方法时 fallback 到写 `_extra_system_prompt`。详见 §2.2 N。**不要再直接覆写 `_extra_system_prompt`**（会清掉其它模块的段）。

4. **好感度持久化路径**：`bond_state/<persona_id>.json`。直接删这个文件可以重置某个角色的好感度。

5. **聊天历史持久化路径**：`chat_history/<persona_id>/<session_id>.json`。`.gitignore` 已忽略。

6. **XP / Reminder 持久化路径（自动解析到项目根）**：
   - `growth_state/<persona_id>.json`（删除 = 重置 XP / 等级 / 成就）
   - `reminders/<persona_id>.json`（删除 = 清空该角色所有提醒）
   两个目录由 `_default_state_dir()` 自动创建。**不要传相对路径**（cwd 不一定是项目根，会污染环境）。

7. **桌宠事件 WS 监听器只注册一次**：`pet_mood` / `xp_system` 是模块级单例，整进程只需要注册一次。`WsGateway._EVENTS_REGISTERED` 类标志保证不会被重复注册。新增 WS 业务时如需全局事件，沿用同一模式。

8. **后台服务的生命周期**：`get_reminder_scheduler()` 和 `get_desktop_snapshot()` 各自有 `start()` / `stop()`。`run_server.py` 启动时调用 `start()`，`atexit.register(_shutdown_background_services)` 在退出时调用 `stop()`。**不要在 `conversation_handler.py` 里临时启停**（会拖垮 LLM 请求延迟）。

9. **桥接垫片（PET_BRIDGE_SHIM）**：当且仅当用户访问 `/pet` 时注入，不要改到其他路由上。前端的 `useElectron / usePetMode` 会通过 `window.api.onModeChanged("pet")` 切换布局。

10. **打包脚本 `打包AI桌宠EXE.bat`**：产物是 `dist_pet/AIAgentPet.exe`。把 exe 放到项目根目录（同 `conf.yaml`、`frontend/` 一级），双击即可。

### 4.3 常见排查

| 现象 | 检查点 |
| --- | --- |
| 桌宠窗口不出现 | 浏览器是否安装了 Edge / Chrome；`PET_WINDOW_TITLE` 是否被改过 |
| 桌宠窗口位置错乱 | DPI 缩放（`get_dpi_scale()` 已在启动器里处理） |
| ASR 一直没结果 | 模型未下载；查看 `logs/desktop_pet_server.log` 末尾 |
| 主动搭话没有触发 | `proactive_config.enabled` 是否为 `true`；当前小时是否在 `active_hours`；上次主动是否过了 `min_interval_seconds` |
| 好感度没变化 | `affinity_config.enabled`；Agent 是否实现了 `set_extra_prompt_section` |
| 工具调用一直失败 | 模型是否真的输出了 `<tool_call>{...}</tool_call>`（看 `logs` 里 LLM 的原始输出） |
| 升级脚本卡住 | `migrate.py` 会 `git stash`；失败时用 `git stash list` + `git stash pop` 手动恢复 |
| **桌宠情绪不切换** | `pet_mood_config.enabled` 与 `enable_start` / `enable_end` / `enable_error`；`conversation_handler.py` 是否调用了 `record_chat_event(context, kind="start")`；`single_conversation.py` 成功 / 异常分支是否调用了 `kind="end"` / `kind="error"` |
| **自然语言提醒解析失败** | 用户输入里是否含触发词（「提醒我」/「remind me」等）；时间是相对（半小时后 / X 分钟后）还是绝对（明天下午 3 点 / HH:MM）；`reminders/<persona_id>.json` 是否能写盘 |
| **提醒到点不触发** | `run_server.py` 是否调了 `get_reminder_scheduler().start()`；`tick_seconds`（默认 5s）；监听器是否成功注册；前端 WebSocket 是否在线（fire 事件会推 `/client-ws`） |
| **XP 不增长 / 不升级** | `xp_config.enabled`；`event_name` 是否在 `reward_table` 里（`chat_message` / `tap_pet` / `complete_reminder` / `focus_minute`）；`growth_state/<persona_id>.json` 是否能写盘 |
| **`xp-event` / `pet-mood` 推送收不到** | `WsGateway._EVENTS_REGISTERED` 是否被错误重置；前端 WebSocket 是否已连上 `/client-ws`；`_broadcast_to_clients_with_conf_uid` 按 `persona_id` 过滤，前端切了角色会收不到之前角色的推送 |
| **桌面感知一直是空** | 是否 Windows（macOS / Linux 自动 stub）；`desktop_awareness_config.enabled`；`run_server.py` 是否调了 `start()`；前台窗口标题是否被 `blocked_substrings` 命中显示 `[屏蔽]`；用 `GET /api/desktop` 看快照 |
| **`/asr` 报「无法识别」** | 音频是否合法 WAV；修复后已按 RIFF 头动态解析 `data` chunk，若还失败看 `logs/` 里具体的 ASR 引擎报错 |

---

### 4.5 本轮已落地的未来方向（2026-09-23）

`§4.4` 列了 6 个联网调研方向，本轮已经实现其中 **第 2 项**（长期记忆混合检索）和 **第 6 项**（自进化人格闭环）。

#### 🧠 长期记忆混合检索 — `src/lingxi_pet/memory_hybrid.py`

零依赖 / 可选依赖两档后端，通过 ``memory_config.backend`` 选择：

| backend | 关键词通道 | 向量通道 | 融合 | 依赖 |
|---|---|---|---|---|
| `keyword`（默认，原版） | 字符 / 2-gram overlap | — | — | 零 |
| `fts5` | SQLite FTS5 + BM25 | — | — | 零（Python 自带 sqlite3） |
| `hybrid` | SQLite FTS5 + BM25 | sentence-transformers 余弦 | RRF（k0 默认 60） | sentence-transformers（可选） |

**关键设计**：

- **CJK 分词兼容**：Python 自带 SQLite 不带 trigram / ICU 分词器；
  FTS5 默认按空格切，所以中文需要 **字符级归一化** —— ``_normalize_for_fts``
  把每个汉字当独立 token，``_sanitize_fts_query`` 在查询端做相同处理。
  实测：搜「草莓」能命中「用户喜欢草莓口味」。
- **老版本迁移**：首次启动时若只有 ``long_term_memory/<uid>.json``
  会被 ``migrate_json_to_sqlite`` 一次性导入到 SQLite，``json`` 文件保留做备份。
- **API 兼容**：``HybridMemory`` 与 ``MemoryCore`` 接口完全对齐
  （``add_fact / remove_fact / search / snapshot``），``long_term_memory.py``
  的 ``get_long_term_manager`` 按配置派发，上层（``bind_long_term_to_context`` /
  ``remember_from_message``）零感知。

#### 🌀 自进化人格闭环 — `src/lingxi_pet/personality_loop.py`

把现有四套子系统串成一个反馈环：

```
  XP 升级 ──► 偏好快照 ──► 主动搭话 prompt 排序
              ▲   │
  好感度档位 ──┘   └──► mood nudge
              ▲
  桌宠情绪 ────┘
              ▲
  长期记忆 ────┘
```

**关键设计**：

- ``PersonalitySnapshot`` —— 聚合 mood / 好感度档位 / XP / 最近 3 条记忆的不可变视图
- ``rank_prompts(snapshot, candidates)`` —— 按 mood 对齐、affinity tier 对齐、
  XP milestone（升级后 15 分钟内偏爱「庆祝 / 激励」类）、长期记忆关键词 overlap 评分
- **事件接入**：
  - ``xp_system.add_listener`` → ``personality_loop.on_xp_event``（升级 / 解锁成就）
  - ``affinity.py`` 新增 ``add_listener`` → ``personality_loop.on_affinity_change``（档位跃迁）
- **情绪联动**：升级或档位跃迁时调 ``pet_mood.set_mood(EXCITED)``，前端 Live2D 表情自动切换
- **配置控制**：`personality_loop_config` 控制每条联动是否启用；关掉
  ``proactive_prompt_scoring`` 时退回随机选择 prompt

**接线入口**：`run_server.py` 在启动桌面感知之后调用：

```python
loop.install_into_xp_system()  # XP → 内存活跃
add_affinity_listener(loop.on_affinity_change)  # 好感度 → 内存活跃
loop.install_mood_nudge_listener(...)  # 内存活跃 → pet_mood nudge
```

`WebSocketServer.__init__` 把 ``PersonalityLoop.select_proactive_prompt``
注入到 ``ProactiveCompanion`` 的 ``prompt_selector`` 回调，替换原本的纯 ``random.choice``。

#### 测试

`tests/smoke_hybrid_memory.py` 与 `tests/smoke_integration.py` 覆盖：

- FTS5 中文召回 / RRF 融合 / JSON → SQLite 迁移
- `_resolve_backend` 分派（keyword / fts5 / hybrid / 异常值降级）
- `rank_prompts` 在 happy mood 下偏好「开心」类 prompt
- XP level-up 触发 listener / 好感度档位跃迁触发 listener
- `PersonalityLoop.build_snapshot` 在 persona_id 上成功组装四套子系统

---

### 4.4 后续可拓展方向（联网调研 2026）

下面 6 个方向按 2026 年 AI Agent 生态的主流趋势筛选，**每个都标了涉及到的模块**，方便后续直接派单。
README 与之对齐。

#### 1. 🔌 MCP（Model Context Protocol）接入

MCP 已从单家协议升级为 Linux Foundation 旗下 AAIF 托管的开放标准（OpenAI / Google /
Anthropic 均跟进），是当前 LLM ↔ 工具集成的事实标准。两条落地路径：

- **本项目当 MCP server**：把现有 `agent/tools/` 暴露成标准 MCP server，让 Claude Desktop /
  Cursor / 任何 MCP 客户端都能直接调用本项目的 16 个工具。
- **本项目当 MCP client**：注册第三方 MCP server 作为新工具来源（数据库 / GitHub / Notion
  / 飞书 ……），无需修改本仓库即可扩展工具池。骨架代码已在仓库里（`mcp_hub/`）。

涉及模块：`agent/tools/`（注册表扩展）+ `mcp_hub/`。

#### 2. 🧠 长期记忆升级为混合检索

当前 `long_term_memory.py` 只做关键词 overlap 召回，事实超过几百条后召回率会断崖下降。
2026 年生产方案的主流形态是 **SQLite FTS5 + 本地向量 + RRF 融合**。建议：

- 保留零依赖 JSON + 关键词召回作为默认 backend。
- 新增可选 `HybridMemoryBackend`，pip 安装 `sentence-transformers` 后自动启用。
- 在 `memory_config` 加 `backend: keyword | hybrid` 开关。

涉及模块：`long_term_memory.py`。

#### 3. 🎙️ 实时全双工语音

当前管线是 ASR → LLM → TTS 顺序回合。改为：

- **流式 chunked TTS**：句子还没生成完就开始念，让用户「边生成边听到」。
- **VAD-driven turn-taking**：背景 VAD 监测到用户开口立即打断当前 TTS。
- **partial-response interruption**：把 end-to-end 可感延迟再压一截。

涉及模块：`asr/` + `tts/` + `vad/` + `conversations/single_conversation.py`。

#### 4. 📷 把视觉做成主动触发

`look_at_screen` 当前是被动调用（用户问 → 截屏）。扩展为低频后台循环：

- 监听构建报错（编译器输出 / 终端红字）
- 监听 git push 完成 / 测试通过
- 检测到浏览器标签页长时间不动 / IDE 长时间没输入

角色可以**主动开口**提醒，无需用户先问。

涉及模块：`look_at_screen`（事件订阅接口）+ `conversations/proactive.py`。

#### 5. 🧩 本地插件 / 扩展生态

引入 Python entry-point 风格的插件加载器：

```toml
# 用户的 pyproject.toml
[project.entry-points."ai_companion.tools"]
[3]my_plugin = "my_plugin:register"
```

加一个 `plugin.json` manifest 声明所需权限（本地文件 / 网络 / 截屏），让外部不动本仓库代码就发布
工具 / mood / Live2D 模型。本项目变成 **Live2D 桌面 Agent OS**。

涉及模块：新增 `src/lingxi_pet/plugins/` + 改写 `agent/tools/registry.py`。

#### 6. 🌀 自进化人格闭环

把 **XP ↔ 好感度 ↔ 桌宠情绪 ↔ 长期记忆 ↔ 主动搭话 prompt 选择** 串成一个反馈环：

- 每次交互沉淀偏好向量（已有 XP/affinity 自动累积）
- 下次对话的 mood / proactive prompt 直接被偏好向量影响
- 角色「和你一起成长」，而不是每次都从零开始

这正是 2026 年业界讲的"Agent 不该每次都从零开始、应该和用户一起演化"的方向。

涉及模块：`xp_system.py` + `affinity.py` + `pet_mood.py` + `long_term_memory.py`。

---

## 5. 相关文件索引

| 想看什么 | 看这里 |
| --- | --- |
| 后端启动流程 + 后台服务生命周期 | `run_server.py` |
| 桌宠启动器 | `desktop_pet.py` |
| WebSocket 业务主循环 + 桌宠事件广播 | `src/lingxi_pet/ws_gateway.py` |
| HTTP 路由 + 字幕广播 + 5 个 P0/P1 REST API | `src/lingxi_pet/routes.py` |
| 对话触发（接入 pet_mood / desktop / reminder / XP） | `src/lingxi_pet/conversations/conversation_handler.py` |
| 单人对话（end / error mood 切换） | `src/lingxi_pet/conversations/single_conversation.py` |
| 主动搭话调度 | `src/lingxi_pet/conversations/proactive.py` |
| 好感度规则 | `src/lingxi_pet/affinity.py` + `config_templates/conf.ZH.default.yaml` |
| 长期记忆 | `src/lingxi_pet/long_term_memory.py` + `config_templates/conf.ZH.default.yaml` |
| 桌宠情绪（情感反馈循环） | `src/lingxi_pet/pet_mood.py` + `config_templates/conf.ZH.default.yaml`（§2.2 J） |
| 自然语言提醒（解析器 + 调度器） | `src/lingxi_pet/reminder_scheduler.py` + `config_templates/conf.ZH.default.yaml`（§2.2 K） |
| XP / 等级 / 成就 | `src/lingxi_pet/xp_system.py` + `config_templates/conf.ZH.default.yaml`（§2.2 L） |
| 桌面感知（Windows ctypes） | `src/lingxi_pet/desktop_awareness.py` + `config_templates/conf.ZH.default.yaml`（§2.2 M） |
| 多段 system prompt 机制 | `src/lingxi_pet/agent/agents/basic_memory_agent.py`（§2.2 N） |
| Live2D 动作 | `src/lingxi_pet/live2d_model.py` + `model_dict.json.motionMap` + `prompts/utils/live2d_motion_prompt.txt` |
| 工具调用协议 | `src/lingxi_pet/agent/tools/protocol.py` |
| 内置工具 | `src/lingxi_pet/agent/tools/builtin.py` + `desktop.py` |
| 聊天历史持久化 | `src/lingxi_pet/history_store.py` |
| 配置 schema | `src/lingxi_pet/config_manager/*.py` |
| 升级逻辑 | `migrate.py` |
| 默认配置 | `config_templates/conf.ZH.default.yaml` |

---

## 6. 命名体系重构：从「沿用上游」到「自有概念体系」

**动机**：上一版把功能做出来了，但模块名、状态目录、类名大量沿用上游命名
（`long_term_memory`、`websocket_handler`、`service_context`、`upgrade_codes`、`mcpp`，
角色标识符叫 `conf_uid`），导致两点问题：

1. 代码读起来像「某个项目的复制品」，看不出本项目的设计主线；
2. 模块名与概念脱节 —— 「长期记忆」既指模块、又指目录、又指配置段，读代码要反复确认语境。

**做法**：先给陪伴这件事定一套概念（羁绊 / 心阁 / 成长 / 情绪 / 闭环），
再让模块名、状态目录、类名、配置键全部对齐这套概念，并**为每一处改名都留兼容路径**。

### 6.1 模块与类改名

完整映射表见 [docs/naming.md](../docs/naming.md)。要点：

| 层面 | 变更 |
| --- | --- |
| 模块 | `long_term_memory.py → memory_core.py`、`long_term_memory_hybrid.py → memory_hybrid.py`、`websocket_handler.py → ws_gateway.py`、`service_context.py → runtime_context.py`、`chat_history_manager.py → history_store.py`、`mcpp/ → mcp_hub/`、`proxy_*.py → proxy_bridge.py / proxy_queue.py` |
| 迁移包 | `upgrade.py → migrate.py`、`upgrade_codes/ → migrations/`（`upgrade_core/ → core/`、`upgrade_manager.py → migrator.py`、`version_manager.py → version_index.py`、`upgrade_utils.py → migrate_utils.py`） |
| 类 | `LongTermMemoryManager → MemoryCore`、`HybridMemoryManager → HybridMemory`、`WebSocketHandler → WsGateway`、`ServiceContext → RuntimeContext`、`ChatHistoryManager → HistoryStore`、`UpgradeManager → Migrator` 等 |
| 标识符 | `conf_uid → persona_id`、`conf_name → persona_name`、`long_term_memory_config → memory_config`，含 `_safe_conf_uid → _safe_persona_id` 一类派生名 |

### 6.2 状态目录规范化 + 自动迁移

新增 `src/lingxi_pet/utils/state_dir.py`：

- `resolve_state_dir(name, legacy=(...))` 把状态目录统一解析到**项目根**，
  修掉了「相对路径导致状态落到启动时 cwd」的历史隐患；
- 首次解析时把旧目录整体搬到新目录（`affinity_state/ → bond_state/`、
  `long_term_memory/ → memory_vault/`、`xp_state/ → growth_state/`），
  同时兼容「项目根」与「cwd」两个历史位置，且只搬运不覆盖；
- `xp_system.py` / `reminder_scheduler.py` 里各自重复的 `_default_state_dir()`
  被删除，统一走这一个入口。

### 6.3 兼容策略（老用户不丢数据）

| 兼容面 | 实现 |
| --- | --- |
| 配置文件键名 | `CharacterConfig._accept_legacy_keys`（`model_validator(mode="before")`）把 `conf_uid` / `conf_name` / `long_term_memory_config` 映射成新键名，旧 `conf.yaml` / `characters/*.yaml` 直接可用 |
| HTTP 查询参数 | `/api/affinity`、`/api/pet-mood`、`/api/xp`、`/api/memory`、`/api/reminders` 同时接受 `?persona_id=` 与 `?conf_uid=`（`routes.py::_pick_persona_id`）；记忆增删的 JSON body 同样兼容 `conf_uid` |
| 状态目录 | `resolve_state_dir` 的 legacy 迁移，见 6.2 |
| 老记忆数据 | `<persona_id>.json` → `memory_vault/<persona_id>.sqlite` 的一次性迁移逻辑不变（`migrate_json_to_sqlite`） |
| 前端产物 | `frontend/assets/main-*.js` 内的 `conf_uid/conf_name/confUid/confName/ConfUid/ConfName` 全部同步为新名（含 `setConfName → setPersonaName` 这类内部状态名），与后端 WS 载荷键名保持一致 |

> `migrations/from_version/*` 刻意**不做** `conf_uid` 改名 —— 它处理的是历史格式的
> conf.yaml，必须按当年的键名读取。

### 6.4 文档与品牌

- `README.md` 重写为中文原创版本：概念体系表 → 人格闭环数据流图 → 心阁混合检索 →
  快速开始 → 目录结构 → 状态与数据 → 兼容说明 → 致谢；删除冗余的 `README.CN.md`；
- 新增 `docs/` 四篇：`README.md`（索引）、`architecture.md`（五件套与闭环实现）、
  `naming.md`（命名体系与映射表）、`roadmap.md`（已完成 / 进行中 / 刻意不做）；
- 原 `doc/` 目录并入 `docs/`（保留 `sample_conf/` 历史示例）；
- `characters/README.md`、`prompts/README.md`、`backgrounds/README.md` 改写为中文并
  补上字段说明与约定；
- 清掉代码里的品牌残留：`mcp_hub/` 的 docstring、`migrations/core/constants.py`
  的脚本文案、`tts/*` 的文件头路径注释；
- 前端 `index.html` 的占位标题 `Electron` → `灵汐桌宠 · Lingxi Pet`，并补上 favicon 与描述 meta。

### 6.5 验证

- `ruff check .` → 全绿；`ruff format --check .` → 全绿；
- `src/`、`migrate.py`、`run_server.py`、`desktop_pet.py` 全量 `py_compile` 通过；
- `tests/smoke_hybrid_memory.py`（FTS5 / RRF / JSON→SQLite 迁移）与
  `test_smoke_integration.py`（闭环 / 快照 / 档位事件）均 `ALL OK`；
- 误伤排查：批量改名脚本曾命中 `GPT-SoVITS-v2-240821/` 这个被 gitignore 的第三方运行时
  （把 `urllib.request.ProxyHandler` 等 5 个同名标识符改坏），已定位 16 个文件并全部回滚、
  逐文件重新编译校验通过。**教训：批量改名必须显式排除 vendored 运行时目录。**

### 6.6 保留项

- `OpenLLMVTuberPlugin/`（Unreal 插件）保持不变 —— 它的模块名与 UE 资源引用强绑定，
  改动成本远高于收益，且属于可选集成；
- README 与 `pyproject.toml` 中保留对上游的致谢与 `Upstream` 链接（MIT 许可要求）。

---

## 7. 让「陪伴」真正运转起来：遗忘曲线 / 档位行为包 / 人格快照

**动机**：第 6 章把「皮」换成了自己的（命名体系、文档、概念），但五个子系统之间
仍然偏「各自为政」：记忆只会越堆越多、羁绊升级只有提示词里换一行字、
用户完全看不到角色身上发生了什么。这一章解决这三件事。

### 7.1 遗忘曲线与巩固（`memory_decay.py`）

**问题**：`MemoryFact.weight` 只增不减，于是「上个月说过的琐事」和「昨天刚说的心事」
在检索里等价；被误召回几次的噪声因为 `hits` 涨了，永远掉不下去。

**做法**：新增纯函数模块 `memory_decay.py`，把记忆分成「基础权重」与「留存率」两件事：

```
有效权重   = 基础权重 × 留存率
留存率     = floor + (1 - floor) × 0.5 ^ (静置天数 / 有效半衰期)
有效半衰期 = half_life_days × (1 + consolidation_bonus × 命中次数)   # 封顶 max_consolidation_multiplier
```

三个设计取舍值得记录：

1. **不新增持久化字段**：静置天数从 `last_hit_at`（没命中过则 `added_at`）实时算出，
   因此**老数据文件直接可用**，不需要任何迁移；
2. **需要一个下限**：`floor` 默认 0.25。陪伴场景里「她记得我小时候养过猫」本身有价值，
   只是不该压过近期话题 —— 所以衰减是**排序惩罚**而不是删除；
3. **`forget_threshold` 必须大于 `floor`**：因为 `有效权重 ≥ weight × floor`，
   如果阈值比下限还低，就永远不会有任何记忆够资格被清理（第一版默认 0.18 就是这么翻车的，
   测试里 `is_forgettable(365 天)` 一直是 `False` 才暴露出来）。现在默认
   `floor=0.25 / threshold=0.3`，等效效果是「从未被想起、又静置约四个月」的琐事才够资格被梳理掉。

**接入点**（两处，都保持向后兼容）：

- 检索排序：`MemoryFact.score_against(..., decay_model=...)`、`HybridMemory._fuse()`
  把留存率乘进 RRF 融合分（`search(..., apply_decay=False)` 可关）；
- 淘汰策略：超出 `max_facts` 时由「按 weight 升序」改成「按**有效权重**升序」，
  先淘汰又轻又久没被想起的。

`consolidate()` 只清理**从未被召回**（`hits == 0`）且有效权重低于阈值的记忆 ——
被用过的记忆说明对用户有影响，一律保留；支持 `dry_run` 先看数量。

### 7.2 羁绊档位行为包（`bond_behavior.py`）

**问题**：升级的唯一可见变化是 system prompt 里换了一段语气描述，用户感知不到。

**做法**：每个档位定义一份 `BondBehavior`：称呼方式、主动程度、话题关键词、
档位专属搭话指令、摸头 / 戳身体反馈口吻、Live2D 动作语义偏好、解锁项。
然后接进三条真实链路（不是只写进提示词）：

| 链路 | 改动 |
| --- | --- |
| 主动搭话候选池 | `select_proactive_prompt` 用 `merge_proactive_prompts` 把当前档位的专属指令并入候选（低档位为空 → 真的不会说那些话） |
| 候选排序 | `_AFFINITY_PROMPT_HINTS` 不再手写词表，改为直接复用 `bond_behavior` 的话题关键词，避免两处脱节 |
| 摸头动作 | `_trigger_random_motion` 按档位给动作组加权；按名字里的**语义桶**（affectionate / playful / gentle / energetic）模糊匹配，模型没有对应动作时倍率恒为 1.0，等于没改动 |
| 摸头反馈 | `pick_tap_reaction(level, area)` 的口吻通过已有的 `pet-mood` 广播带出去 |

`behavior_packs: false` 可整体关闭，退回「只用一句话描述语气」的旧行为。

### 7.3 人格快照可视化

- **后端**：`GET /api/personality` 一次返回情绪（含最近 40 次变化）、羁绊（档位 +
  到下一档的进度 + 行为包）、心阁（留存分布 + 参考曲线 + 逐条衰减解释）；
  `pet_mood` 新增每角色 200 条的环形缓冲（`history()`），不落盘、不影响决策。
- **召回溯源**：`search_explain()` 在两个后端上返回同构结构 ——
  `channels`（`fts5` / `vector` / 双通道）、各通道名次、RRF 分、留存率。
  这样面板可以回答「她这次是靠关键词还是语义想起这件事的」。
- **前端**：两处 `✨` 面板（桌宠窗口注入层 + 独立聊天窗）共用同一份数据，
  含关系进度条、情绪柱状曲线、每条记忆的留存微条、检索框与「梳理心阁」按钮
  （第一次点先 dry-run 报数量，第二次才真删）。

### 7.4 顺手修掉的旧 bug

- `build_snapshot` 里 tier 下标用 `next((i for i, e in enumerate(LEVELS) if e[0] <= score), 0)`
  取的是**第一个**满足条件的档位 —— 而 `LEVELS[0]` 门槛是 0，所以 `affinity_tier_index`
  **恒为 0**，档位加权一直是 1 档的权重。改为 `mgr.tier_index`（取够得到的最高档）。
  这是写测试时才发现的：`同一组候选在不同档位应排出不同结果` 直接把它照出来了。

### 7.5 验证

新增两个冒烟测试，覆盖**计算层**与**接口层**：

- `tests/smoke_decay_bond_personality.py`：衰减数学（半衰期 / 下限 / 巩固 / 可遗忘判定）、
  两个后端的衰减排序与溯源、梳理只删该删的、六档行为包完整性与单调性、
  档位驱动排序（同一候选组在低档位选客套、高档位选亲密）、情绪历史、快照结构；
- `tests/smoke_personality_api.py`：用 FastAPI `TestClient` + 伪造 `RuntimeContext`
  真打 HTTP —— `/api/memory`、`/api/memory/search`、`/api/personality`、
  `/api/memory/consolidate`、`/api/pet-tap`、`/api/affinity`，含旧参数 `?conf_uid=` 兼容。

另外用 `node --check` 校验了两处内嵌前端 `<script>` 的语法（把 Python 字符串经
`ast.literal_eval` 取出再用 node 解析），避免手改大段内联 JS 时留下语法错误。

### 7.6 遗留

- 衰减半衰期目前是全局常量，尚未按事实类别区分（`identity` 慢衰减 / `task` 快衰减）；
- 行为包的 `initiative` 还没有接进「主动搭话间隔」，只影响了内容与语气；
- 快照的偏好向量仍未落盘（重启后偏好清零）。
