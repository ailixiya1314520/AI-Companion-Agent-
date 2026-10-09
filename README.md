<div align="center">

  <h1>灵汐桌宠 · Lingxi Pet</h1>

  <p>
    <strong>会听、会记、会闹情绪，还能真的动你电脑的 AI 桌面伴侣。</strong><br/>
    实时语音对话 · 工具调用（搜索 / 开应用 / 读文件 / 看屏幕） · 透明桌宠模式<br/>
    羁绊 · 心阁长期记忆 · 自然语言提醒 · 情绪 · 成长（XP / 成就） · <b>自进化人格闭环</b>
  </p>

  <p>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python"></a>
    <a href="#"><img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6?logo=windows&logoColor=white" alt="Platform"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?logo=opensourceinitiative&logoColor=white" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/Tools-16%20built--in-8A2BE2" alt="Built-in tools">
    <img src="https://img.shields.io/badge/Memory-FTS5%20%2B%20Vector%20%2B%20RRF-4B8BBE" alt="Hybrid memory">
    <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/Code%20style-ruff-261230?logo=ruff&logoColor=white" alt="Ruff"></a>
  </p>

  <p>
    <b>简体中文</b> ·
    <a href="docs/README.md">文档索引</a> ·
    <a href="docs/architecture.md">架构</a> ·
    <a href="docs/naming.md">命名体系</a> ·
    <a href="DEV_DOC.md">开发日志</a>
  </p>
</div>

---

## 这是什么

**灵汐** 把一个大模型变成住在你桌面上的角色：她记得你说过的话，有自己的情绪，
而且当你开口时，她会**真的在你机器上做事** —— 站内搜索、打开应用、找文件、看一眼你的屏幕。

> 全套可 **完全离线** 运行：本地 LLM（Ollama / llama.cpp）、本地 ASR（sherpa-onnx / Faster-Whisper）、
> 本地 TTS（GPT-SoVITS / MeloTTS / CosyVoice）+ **Live2D** 形象；也可以接云端 API。

## 概念体系

项目把「陪伴」拆成五个可独立开关、又能互相咬合的子系统。命名贯穿代码、配置与状态目录，
不是随手起的 `manager` / `core`：

| 概念 | 模块 | 状态目录 | 一句话 |
| --- | --- | --- | --- |
| 羁绊 **Bond** | `affinity.py` + `bond_behavior.py` | `bond_state/` | 6 档亲密度（陌生 → 挚爱），每档一套**行为包**：称呼 / 话题池 / 动作偏好 |
| 心阁 **Vault** | `memory_core.py` / `memory_hybrid.py` / `memory_decay.py` | `memory_vault/` | 长期记忆：FTS5 / 混合检索（+向量 +RRF）+ **遗忘曲线与巩固** |
| 成长 **Growth** | `xp_system.py` | `growth_state/` | XP、等级、成就、每日衰减 |
| 情绪 **Mood** | `pet_mood.py` | 内存快照 | 情绪状态机 + `nudge()` 外部影响接口 |
| 闭环 **Loop** | `personality_loop.py` | — | 把上面四者 + 主动搭话串成反馈环，让角色「自己长人格」 |

## 自进化人格闭环

这是本项目与「每轮对话都从零开始」的助手最大的区别：

```
   用户语音 / 文字
        │
      ASR ─┴─► Agent(LLM) ◄──── system prompt 注入（本轮人格快照）
        │            ▲
        │            │
   ┌────┴────────────┴──────────────────────────────┐
   │        personality_loop（人格闭环编排器）        │
   │  snapshot = mood + bond + growth + 记忆召回      │
   │  rank_prompts(candidates) → 主动搭话候选重排     │
   │  事件订阅：XP level-up / bond tier_change        │
   └───▲────────▲─────────▲──────────▲─────────────┘
       │        │         │          │
  xp_system  affinity  pet_mood  memory_core / memory_hybrid
   (growth)   (bond)    (mood)     (vault: FTS5 + 向量 + RRF)
```

- **羁绊跃迁 → 情绪**：升到「亲近」时角色会真的兴奋起来（`EXCITED` nudge）。
- **成长升级 → prompt 权重**：等级越高，某些鼓励型搭话的排序越靠前。
- **记忆召回 → 快照 + 主动搭话**：最近命中过的事实会进入本轮快照，并影响话题选择。
- **主动搭话不再随机**：候选项由偏好向量 + 当前情绪 + 羁绊档位打分重排；
  高档位还会解锁专属话题（低档位根本不会说这些话）。
- **记忆会忘**：久未提起的琐事按遗忘曲线淡出，被反复想起的越记越牢（见下）。

一套可视化的 `✨ 人格与记忆` 面板把上面这些摊开给你看：关系进度条、情绪曲线、
每条记忆的留存率、以及「她这次是靠关键词还是语义想起这件事的」召回溯源。

所有联动都可在 `personality_loop_config` 里单独关闭；任何子系统的异常都会被吞掉并记日志，
**绝不影响主对话流程**。细节见 [docs/architecture.md](docs/architecture.md)。

## 心阁：混合检索长期记忆

`memory_config.backend` 三选一，API 完全一致（`add_fact` / `remove_fact` / `search` / `snapshot`）：

| backend | 依赖 | 检索方式 |
| --- | --- | --- |
| `keyword` | 零依赖（默认） | 关键词 overlap + 分类权重 |
| `fts5` | 自带 SQLite | FTS5 + BM25 |
| `hybrid` | 可选 `sentence-transformers` | FTS5 + 本地向量，**RRF** 融合名次 |

两个实现细节值得一提：

- **中文可检索**：Python 自带的 SQLite 只编译了默认分词器，所以在写入索引前用
  `_normalize_for_fts()` 把 CJK 逐字拆成 token，查询端做同样的归一化，
  「草莓」这种词在 BM25 下也能命中。
- **优雅降级**：向量模型缺失/加载失败时自动退回 FTS5 通道，不会让对话挂掉。
- **会遗忘，也会巩固**：拿不到「权重只增不减」的旧模型会退化成什么都记得、
  于是什么都想不起来的噪声库。这里用艾宾浩斯式半衰期让久未提起的琐事淡出
  （下限 `decay_floor` 保证不会真的失忆），而每次成功召回都算「复习一次」，
  半衰期随之变长 —— 记忆越用越牢。「梳理心阁」只会清掉**从未被想起过**的琐事。

## 快速开始

```bash
# 1) 安装依赖（推荐 uv）
pip install -e .            # 或 uv sync

# 2) 准备配置
cp config_templates/conf.ZH.default.yaml conf.yaml
#    填 LLM / TTS / ASR，并把 live2d_model_name 指向 live2d-models/ 下的模型

# 3) 启动后端（同时拉起后台服务：提醒调度、人格闭环…）
python run_server.py

# 4) 可选：Windows 桌面宠物（无边框透明窗口，常驻右下角）
python desktop_pet.py
```

浏览器打开 `http://localhost:12393` 即可对话；`web_tool/` 是纯前端的 ASR/TTS 调试页。

## 目录结构

```text
.
├── run_server.py              # 后端入口（同时启动后台服务）
├── desktop_pet.py             # 桌宠启动器（Windows）
├── migrate.py                 # 旧版本迁移：备份 + stash + pull + merge
│
├── src/lingxi_pet/            # 主包
│   ├── server.py              # 服务装配
│   ├── routes.py              # FastAPI 路由（/pet、/api/*、/ws/subtitles）
│   ├── ws_gateway.py          # WebSocket 业务主循环 + 事件广播
│   ├── runtime_context.py     # 单客户端的运行时上下文
│   │
│   ├── agent/tools/           # 工具调用子系统（16 个内置工具）
│   │   ├── protocol.py        #   <tool_call> 文本协议：识别 / 解析 / 回填 / 脱敏
│   │   ├── registry.py        #   注册表 + 安全执行
│   │   ├── builtin.py         #   搜索 / 应用 / 音乐 / 天气 / 提醒
│   │   ├── desktop.py         #   桌面文件
│   │   ├── vision.py          #   屏幕视觉
│   │   └── memory.py          #   心阁访问
│   │
│   ├── conversations/         # 对话编排（含 proactive.py 主动搭话）
│   ├── mcp_hub/               # MCP 工具接入层
│   ├── asr/ tts/ vad/         # 可插拔引擎
│   │
│   ├── affinity.py            # 羁绊 Bond
│   ├── memory_core.py         # 心阁：核心数据结构与管理器
│   ├── memory_hybrid.py       # 心阁：FTS5 + 向量 + RRF
│   ├── personality_loop.py    # 人格闭环编排器
│   ├── pet_mood.py            # 情绪 Mood
│   ├── xp_system.py           # 成长 Growth
│   ├── reminder_scheduler.py  # 自然语言提醒
│   ├── desktop_awareness.py   # 桌面感知
│   ├── history_store.py       # 会话历史
│   └── utils/state_dir.py     # 状态目录解析 + 旧目录自动迁移
│
├── migrations/                # 旧版本配置迁移脚本
├── config_templates/          # 配置模板
├── characters/                # 角色预设
├── prompts/                   # 提示词模板
├── docs/                      # 文档（架构 / 命名 / 路线图）
├── live2d-models/             # 自备 Live2D 模型（仓库不含）
└── web_tool/                  # 浏览器端 ASR/TTS 调试工具
```

## 状态与数据

| 路径 | 内容 | 重置方式 |
| --- | --- | --- |
| `bond_state/<persona_id>.json` | 羁绊分数、档位、变更历史 | 删除文件 |
| `memory_vault/<persona_id>.json` \| `.sqlite` | 心阁事实库 | 删除文件 |
| `growth_state/<persona_id>.json` | XP / 等级 / 成就 | 删除文件 |
| `reminders/<persona_id>.json` | 提醒 | 删除文件 |
| `chat_history/<persona_id>/` | 会话记录 | 删除目录 |
| `language_state/pet_language.json` | 界面/识别/合成语言 | 删除文件 |

状态目录统一解析到 **项目根**（`utils/state_dir.py`），与启动时的工作目录无关。
从旧版本升级时目录会自动搬迁，见 [docs/naming.md](docs/naming.md)：

| 旧目录 | 新目录 |
| --- | --- |
| `affinity_state/` | `bond_state/` |
| `long_term_memory/` | `memory_vault/` |
| `xp_state/` | `growth_state/` |

配置键与 API 参数同样兼容旧名（老 `conf.yaml` 里的 `conf_uid` / `conf_name` /
`long_term_memory_config` 会被自动映射，`/api/*` 也仍接受 `?conf_uid=`）。

## 工具调用：她真的会动你的电脑

角色不是「说」会帮你，而是真的打开浏览器、启动应用、读文件、看屏幕。
实现上是一套**与厂商无关的文本协议**（`<tool_call>…</tool_call>`），
不依赖任何 provider 的 function-calling API：

- 流式过滤器容忍「模型先说话再调用工具」以及**不规范的闭合标签**；
- 工具结果在送进 TTS 前先脱敏，用户不会听到原始路径或 JSON；
- 多段式系统提示词：每个状态子系统写入自己的命名分区（`set_extra_prompt_section`），
  新增子系统不会覆盖别人。

## 文档

- [docs/architecture.md](docs/architecture.md) —— 五件套与人格闭环的实现细节
- [docs/naming.md](docs/naming.md) —— 命名体系、模块映射、兼容策略
- [docs/roadmap.md](docs/roadmap.md) —— 已做 / 在做 / 刻意不做
- [DEV_DOC.md](DEV_DOC.md) —— 逐次改动的开发日志

## 致谢与许可

本项目基于 [Open-LLM-VTuber](https://github.com/t41372/Open-LLM-VTuber)（MIT）的语音交互底座
发展而来：ASR / TTS / VAD 适配层、Live2D 播放与 LLM 适配器沿用了这份经过生产验证的基础设施，
在此致谢。**羁绊、心阁（混合检索）、成长、情绪、人格闭环、工具调用子系统、
桌宠模式与迁移体系**均为本项目的独立实现。

遵循上游 MIT 许可，详见 [LICENSE](LICENSE)；Live2D 相关另见 [LICENSE-Live2D.md](LICENSE-Live2D.md)。

---

<details>
<summary><b>English abstract</b></summary>

**Lingxi Pet (AI Companion Agent)** is a desktop AI companion with real-time voice chat, a Live2D
avatar, and the ability to actually operate your computer through a vendor-agnostic tool-calling
protocol. Beyond the voice I/O foundation, it ships a coherent set of companion subsystems —
**Bond** (six-tier affinity with event hooks), **Vault** (long-term memory with keyword / FTS5 /
hybrid RRF retrieval), **Growth** (XP, levels, achievements), **Mood** (emotion state machine) —
wired together by a **self-evolving personality loop** that ranks proactive prompts by accumulated
preference instead of picking randomly. All state lives in single-file stores under the project
root, with automatic migration from older directory and key names.

</details>
