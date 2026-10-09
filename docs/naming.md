# 命名体系（Naming）

本项目给「陪伴」这件事定义了一套自有的概念与命名，贯穿模块、状态目录、配置键与文档。
这样做的目的有两个：一是让不同子系统之间的关系一眼可读，二是避免代码里堆满泛化的
`manager` / `handler` / `core` 之类的无信息量词。

## 概念 → 模块 → 状态目录

| 概念 | 模块 | 状态目录 | 说明 |
| --- | --- | --- | --- |
| 羁绊 Bond | `affinity.py` | `bond_state/` | 好感度分数、6 档语气指引、档位跃迁事件 |
| 心阁 Vault | `memory_core.py` / `memory_hybrid.py` | `memory_vault/` | 长期记忆；`hybrid` 后端为 FTS5 + 本地向量 + RRF |
| 成长 Growth | `xp_system.py` | `growth_state/` | XP、等级、成就、每日衰减 |
| 情绪 Mood | `pet_mood.py` | —（内存 + 快照） | 情绪状态机与 nudge 接口 |
| 闭环 Loop | `personality_loop.py` | — | 把上面四者 + 主动搭话串成反馈环 |
| 提醒 Reminders | `reminder_scheduler.py` | `reminders/` | 自然语言提醒的解析与调度 |
| 会话历史 | `history_store.py` | `chat_history/` | 按角色分目录的聊天记录 |

> 所有状态目录都通过 `utils/state_dir.py::resolve_state_dir()` 解析到 **项目根**，
> 不再依赖启动时的 cwd。

## 模块重命名对照表

上一版沿用了上游的模块名，容易让人误以为整仓都是同名项目的复制。现行命名如下：

### 核心模块

| 旧名 | 新名 | 说明 |
| --- | --- | --- |
| `long_term_memory.py` | `memory_core.py` | 长期记忆的核心数据结构与管理器（零依赖关键词后端） |
| `long_term_memory_hybrid.py` | `memory_hybrid.py` | 混合检索后端（FTS5 + 向量 + RRF） |
| `websocket_handler.py` | `ws_gateway.py` | WebSocket 网关 |
| `service_context.py` | `runtime_context.py` | 单个客户端的运行时上下文（ASR/TTS/LLM/Live2D 实例） |
| `chat_history_manager.py` | `history_store.py` | 聊天记录读写 |
| `proxy_*.py` | `proxy_bridge.py` / `proxy_queue.py` | 代理桥接与消息队列 |
| `mcpp/` | `mcp_hub/` | MCP 工具接入层 |

### 迁移（旧版升级）模块

| 旧名 | 新名 |
| --- | --- |
| `upgrade.py` | `migrate.py` |
| `upgrade_codes/` | `migrations/` |
| `upgrade_codes/upgrade_core/` | `migrations/core/` |
| `upgrade_codes/upgrade_manager.py` | `migrations/migrator.py` |
| `upgrade_codes/version_manager.py` | `migrations/version_index.py` |
| `upgrade_codes/upgrade_core/upgrade_utils.py` | `migrations/core/migrate_utils.py` |
| `class UpgradeManager` / `UpgradeUtility` / `VersionUpgradeManager` | `Migrator` / `MigrationUtility` / `VersionMigrator` |

### 类名

| 旧名 | 新名 |
| --- | --- |
| `LongTermMemoryManager` | `MemoryCore` |
| `HybridMemoryManager` | `HybridMemory` |
| `WebSocketHandler` | `WsGateway` |
| `ServiceContext` | `RuntimeContext` |
| `ChatHistoryManager` | `HistoryStore` |
| `ProxyHandler` / `ProxyMessageQueue` | `ProxyBridge` / `ProxyQueue` |

### 标识符

| 旧名 | 新名 | 说明 |
| --- | --- | --- |
| `conf_uid` / `CONF_UID` | `persona_id` | 角色（人格）唯一标识 |
| `conf_name` | `persona_name` | 角色配置显示名 |
| `long_term_memory_config` | `memory_config` | 记忆配置段 |

## 向后兼容策略

改名的同时必须保证**老用户不会丢数据、老配置不会加载失败**。三条兼容线：

1. **配置文件键名**：`CharacterConfig._accept_legacy_keys`（`config_manager/character.py`）
   在 Pydantic 校验前把 `conf_uid` / `conf_name` / `long_term_memory_config`
   映射成新键名，因此旧的 `conf.yaml` / `characters/*.yaml` 可直接使用。
2. **HTTP 查询参数**：`/api/affinity`、`/api/pet-mood`、`/api/xp`、`/api/memory`、
   `/api/reminders` 同时接受 `?persona_id=` 与旧的 `?conf_uid=`（`routes.py::_pick_persona_id`）；
   记忆的增删接口的 JSON body 同样兼容 `conf_uid` 字段。
3. **状态目录**：`utils/state_dir.py::resolve_state_dir(name, legacy=...)` 在首次解析时
   把旧目录整体搬到新目录：

   | 旧目录 | 新目录 |
   | --- | --- |
   | `affinity_state/` | `bond_state/` |
   | `long_term_memory/` | `memory_vault/` |
   | `xp_state/` | `growth_state/` |

   `reminders/`、`chat_history/`、`language_state/` 未改名。
   迁移同时兼容「项目根」与「cwd」两个历史位置，且只搬运不覆盖。

## 前端产物

`frontend/assets/main-*.js` 是构建产物，其中的 `conf_uid/conf_name/confUid/confName`
已同步为 `persona_id/persona_name/personaId/personaName`（含 `setConfName → setPersonaName`
这类内部状态名），与后端 WS 载荷键名保持一致。修改前端源码后需要重新构建，不要手改 bundle。
