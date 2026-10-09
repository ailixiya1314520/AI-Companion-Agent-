# 文档索引

灵汐桌宠（AI Companion Agent）的项目文档。建议按下面顺序阅读：

| 文档 | 内容 | 适合谁 |
| --- | --- | --- |
| [../README.md](../README.md) | 项目简介、概念体系、快速开始 | 第一次接触本项目的人 |
| [architecture.md](architecture.md) | 五大子系统的数据流与实现细节（羁绊 / 心阁 / 成长 / 情绪 / 闭环） | 想读代码或改功能的人 |
| [naming.md](naming.md) | 命名体系、模块映射表、配置与数据的兼容策略 | 从旧版本升级、或想避免命名混乱的人 |
| [roadmap.md](roadmap.md) | 已经做了什么、接下来往哪走 | 想参与贡献的人 |
| [../DEV_DOC.md](../DEV_DOC.md) | 逐次改动的开发日志（含历史决策与踩坑记录） | 追溯某个设计为何如此的人 |

## 示例配置

`sample_conf/` 下是 **历史遗留** 的 sherpa-onnx 示例配置（使用早期的 `SYSTEM_CONFIG: CONF_NAME/CONF_UID` 格式）。
它们只作参考，现行配置格式请以 `config_templates/conf.ZH.default.yaml` 为准。
