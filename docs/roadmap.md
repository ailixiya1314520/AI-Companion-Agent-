# 路线图

## 已完成

| # | 方向 | 落点 |
| --- | --- | --- |
| 1 | 长期记忆升级为 **混合检索**（SQLite FTS5 + 本地向量 + RRF） | `memory_hybrid.py`，`memory_config.backend` 可切 |
| 2 | **自进化人格闭环**：XP ↔ 羁绊 ↔ 情绪 ↔ 记忆 ↔ 主动 prompt | `personality_loop.py` |
| 3 | CJK 分词归一化，让 FTS5 在无 ICU/trigram 的 SQLite 上也能命中中文 | `memory_hybrid.py::_normalize_for_fts` |
| 4 | 命名体系与状态目录规范化 + 旧数据自动迁移 | `docs/naming.md`、`utils/state_dir.py` |

## 进行中 / 下一步

1. **记忆衰减与巩固曲线**
   给 `MemoryFact` 加半衰期式权重衰减与「重复命中即巩固」机制，让久未提及的琐事自然淡出，
   高频事实权重上升。检索排序里引入 time-decay 因子（当前只用 BM25/RRF 名次）。

2. **羁绊档位驱动的行为包**
   把「档位 → 语气」扩展为「档位 → 行为」：不同档位激活不同的主动话题池、称呼方式、
   摸头反馈与 Live2D 动作偏好，让升级有可感知的行为差异。

3. **记忆可视化面板**
   前端展示人格快照：情绪曲线、羁绊进度、命中的记忆条目及其召回来源
   （FTS5 / 向量 / 两者），便于调试混合检索权重。

4. **向量后端可选化**
   目前语义通道依赖 `sentence-transformers`（体积较大）。计划增加 ONNX/gguf 小模型本地推理，
   与仓库内已有的 onnxruntime 复用，降低启用门槛。

5. **人格快照持久化**
   把 `PersonalitySnapshot` 的偏好向量落盘，重启后不丢失已积累的偏好，
   为跨会话的长期演化打基础。

## 刻意不做

- 不用 LLM 判定好感度 / 情绪 —— 全部保持可复现的规则结算，零额外 token 成本。
- 不引入外部数据库服务 —— 坚持 SQLite / JSON 单文件，保证「解压即用」。
