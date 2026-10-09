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

## 3. 成长 Growth（`xp_system.py`）

- 事件来源：对话轮次、主动搭话、摸头/喂食、提醒完成、前端上报的专注时长。
- 等级跃迁 → 广播 `xp-event` 给前端（触发专属表情/粒子），并推给人格闭环。

## 4. 情绪 Mood（`pet_mood.py`）

- 情绪状态机（含衰减与 baseline 回归），对外提供 `nudge()` 供其它子系统影响情绪。
- 人格闭环收到 XP 升级 / 羁绊跃迁后会 push 一次 `EXCITED`，让「升级后角色更兴奋」真实发生。

## 5. 闭环 Loop（`personality_loop.py`）

- `PersonalitySnapshot`：当前人格的不可变视图（情绪、羁绊档位、XP 等级、最近召回的记忆）。
- `rank_prompts(candidates)`：主动搭话候选项按「偏好向量 × 当前情绪 × 羁绊档位」打分重排，
  取代原先的纯随机挑选，使主动搭话逐渐贴近用户偏好。
- 事件订阅：`xp_system.add_listener` + `affinity.add_listener`，任一子系统升级即触发联动。
- 所有联动都可在 `personality_loop_config` 中单独开关；任何异常都被吞掉并记日志，
  绝不影响主对话。

## 6. 主动搭话（`conversations/proactive.py`）

空闲触发 → 候选项由 `personality_loop.rank_prompts` 排序 → 结合桌面感知上下文
（`proactive_context.py`：前台窗口/鼠标区域）生成指令 → 交给 Agent。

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
