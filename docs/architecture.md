# 架构：陪伴五件套与人格闭环

```
   用户语音 / 文字
        │
      ASR ─┴─► Agent(LLM) ◄──── system prompt 注入（本轮人格快照）
        │            ▲
        │            │
   ┌────┴────────────┴──────────────────────────────┐
   │        personality_loop（人格闭环编排器）        │
   │  snapshot = mood + affinity + xp + 记忆召回      │
   │  rank_prompts(candidates) → 主动搭话候选重排     │
   │  事件订阅：XP level-up / 好感度 tier_change      │
   └───▲────────▲─────────▲──────────▲─────────────┘
       │        │         │          │
  xp_system  affinity  pet_mood  memory_core / memory_hybrid
  growth_state bond_state  —     memory_vault (FTS5 + 向量 + RRF)
```

## 1. 羁绊 Bond（`affinity.py`）

- 规则结算，不调用 LLM：基础增减 + 长消息加成 + 正/负关键词加权，长期不聊自然衰减。
- 6 档语气：陌生 → 眼熟 → 熟悉 → 亲近 → 喜欢 → 挚爱，每档对应一段注入 system prompt 的语气指引。
- 监听器：档位跃迁时抛出 `tier_change` 事件（`add_listener` / `remove_listener`）。
- **档位行为包**（`bond_behavior.py`）：每档除语气外还有称呼方式、主动话题关键词、
  档位专属搭话指令、摸头 / 戳身体的反馈口吻、Live2D 动作语义偏好与解锁项。
  实际改变三件事：主动搭话候选池、候选排序权重、动作抽签权重
  （`affinity_config.behavior_packs` 可整体关闭）。
- `tier_progress()` 返回「到下一档的分数区间内比例」，供面板画进度条。

## 2. 心阁 Vault（`memory_core.py` + `memory_hybrid.py`）

- 事实模型 `MemoryFact`：`category / weight / hits / text`，分类影响召回排序。
- 三种后端，由 `memory_config.backend` 切换，API 完全一致（`add_fact` / `remove_fact` / `search` / `snapshot`）：
  - `keyword`：纯关键词 overlap，零依赖（默认）。
  - `fts5`：SQLite FTS5 + BM25 打分。
  - `hybrid`：FTS5 + 本地向量（`sentence-transformers`，可选依赖，缺失时自动降级）+ RRF 融合。
- **中文分词**：Python 自带的 SQLite 编译时只有默认分词器，因此写入索引前用
  `_normalize_for_fts()` 把 CJK 逐字拆成 token，查询端用同一套归一化，
  保证「草莓」这类词能被 BM25 命中。
- **RRF**：`score = Σ 1/(k0 + rank)`（默认 `k0=60`），两路召回按名次而非原始分数融合，避免量纲问题。
- **迁移**：老的 `<persona_id>.json` 在首次启动时被 `migrate_json_to_sqlite()` 导入
  `memory_vault/<persona_id>.sqlite`，JSON 保留作备份；旧库缺列时由
  `_migrate_add_fts_text_column()` 增量补列并回填。
- **遗忘曲线**（`memory_decay.py`）：`有效权重 = 基础权重 × 留存率`，
  `留存率 = floor + (1-floor) × 0.5 ^ (静置天数 / 有效半衰期)`，
  而 `有效半衰期 = half_life_days × (1 + consolidation_bonus × 命中次数)`。
  静置天数由 `last_hit_at`（没命中过则 `added_at`）实时算出，**不新增持久化字段**；
  `decay_enabled: false` 可整体退回旧行为。
- **巩固**：每次召回都会 `hits += 1`（= 复习一次），半衰期随之变长并封顶
  `max_consolidation_multiplier`，这就是「越用越牢」的一半。
- **梳理**（`consolidate`）：只清理**从未被召回**且有效权重低于 `forget_threshold`
  的事实；被召回过的记忆（`hits > 0`）一律保留。可 `dry_run` 先统计。
- **召回溯源**（`search_explain`）：返回每条命中的 `channels`（`fts5` / `vector` / 两者）、
  各通道名次、RRF 分、留存率与衰减明细；两个后端返回结构一致，面板无需区分。
- 相关接口：`GET /api/memory`（列表带留存）、`GET /api/memory/search`（溯源）、
  `POST /api/memory/consolidate`（梳理）。

## 3. 成长 Growth（`xp_system.py`）

- 事件来源：对话轮次、主动搭话、摸头/喂食、提醒完成、前端上报的专注时长。
- 等级跃迁 → 广播 `xp-event` 给前端（触发专属表情/粒子），并推给人格闭环。

## 4. 情绪 Mood（`pet_mood.py`）

- 情绪状态机（含衰减与 baseline 回归），对外提供 `nudge()` 供其它子系统影响情绪。
- 人格闭环收到 XP 升级 / 羁绊跃迁后会 push 一次 `EXCITED`，让「升级后角色更兴奋」真实发生。

## 5. 闭环 Loop（`personality_loop.py`）

- `PersonalitySnapshot`：当前人格的不可变视图（情绪、羁绊档位与进度、档位行为包、
  XP 等级、心阁留存、最近召回的记忆）。
- `rank_prompts(candidates)`：主动搭话候选项按「偏好向量 × 当前情绪 × 羁绊档位话题」打分重排，
  取代原先的纯随机挑选；档位越亲密，亲密类话题拿到的加成越高。
- `select_proactive_prompt()` 会先把**当前档位的专属搭话指令**并入候选池
  （`bond_behavior.merge_proactive_prompts`），所以「升级后话题变多」是真的变多。
- 事件订阅：`xp_system.add_listener` + `affinity.add_listener`，任一子系统升级即触发联动。
- 所有联动都可在 `personality_loop_config` 中单独开关；任何异常都被吞掉并记日志，
  绝不影响主对话。
- `personality_payload(full=True)`：给面板用的完整快照，把上面四块拼在一起。

## 6. 主动搭话（`conversations/proactive.py`）

空闲触发 → 候选项由 `personality_loop.rank_prompts` 排序 → 结合桌面感知上下文
（`proactive_context.py`：前台窗口/鼠标区域）生成指令 → 交给 Agent。

## 7. 人格快照（`GET /api/personality`）

一次请求返回面板需要的全部结构，任何一段失败都不会让整体 500：

| 字段 | 内容 |
| --- | --- |
| `mood` / `mood_history` | 当前情绪 + 最近 40 次变化（`pet_mood` 的环形缓冲，每角色 200 条） |
| `bond` | 分数、档位、`tier_progress`、当前档位 `behavior`、完整档位表 |
| `memory_decay` | `model`（曲线参数）+ `summary`（留存分布）+ `curve`（参考线）+ 按有效权重排序的事实 |
| `recent_facts` | 最近召回的事实（带留存率），用于说明「她刚想起了什么」 |
| `address` / `unlocks` / `initiative` | 档位行为包的关键字段，方便前端直接渲染 |

前端两处 `✨` 面板（桌宠窗口注入层 `PET_BRIDGE_SHIM`、独立聊天窗 `PET_CHAT_PAGE`）
共用这份数据，并额外提供「回想一下…」输入框调 `/api/memory/search` 展示召回来源，
以及「梳理心阁」按钮（第一次点先 dry-run 报数量，第二次才真删）。

## 运行时状态约定

| 目录 | 归属 | 备注 |
| --- | --- | --- |
| `bond_state/` | 羁绊 | `resolve_state_dir` 解析，旧 `affinity_state/` 自动迁移 |
| `memory_vault/` | 心阁 | 旧 `long_term_memory/` 自动迁移 |
| `growth_state/` | 成长 | 旧 `xp_state/` 自动迁移 |
| `reminders/` | 提醒 | |
| `chat_history/` | 会话 | 按角色分目录 |
| `language_state/` | 语言设置 | |
| `cache/` | 音频缓存 | 各 TTS 写入 |
| `logs/` | 日志 | |

删除对应目录/文件即可重置该子系统状态。
