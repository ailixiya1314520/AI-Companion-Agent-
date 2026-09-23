---
name: Bug & Question & Get Help | Bug & 提问 & 求助
about: Report a problem or ask a question about AI Companion Agent
assignees: ''
---

### 1. Checklist / 检查项

- [ ]  I have removed sensitive information from configuration / logs.

    我已移除配置或日志中的敏感信息。

- [ ]  I am using the latest commit of this repository.

    我正在使用本仓库的最新提交。

---

### 2. Environment Details / 环境信息

- How did you install this project / 你是如何安装本项目的：

  - [ ]  `git clone` (source / 源码克隆)
  - [ ]  Desktop-pet launcher (`启动AI桌宠.bat`) / 桌宠启动器
  - [ ]  Manual `uv run run_server.py` / 手动启动
  - [ ]  Packaged EXE (if any) / 打包 EXE

- Backend and frontend on the same device?

  后端和前端是否在同一台设备上运行？

- OS & version / 操作系统与版本：

- Python version (run `python --version`) / Python 版本：

- If you used a GPU, GPU model + driver version / 若使用 GPU，请提供型号与驱动：

- If using Ollama, output of `ollama ps` / 若使用 Ollama，请附 `ollama ps` 输出：

- LLM provider & model (from `conf.yaml → llm_configs`)

  使用的 LLM 供应商与模型：

- Browser (if relevant) / 浏览器（如适用）：

---

### 3. Describe the problem / 问题描述

What is happening? What did you expect? How to reproduce (step-by-step)?

请详细描述发生了什么、你希望看到什么，以及如何复现（步骤尽量清晰）。

---

### 4. Screenshots / Logs (if relevant) / 截图 / 日志（如有）

- Backend log (`logs/debug_*.log`) / 后端日志
- Frontend console log (F12) / 前端控制台日志
- `pet-mood` / `xp-event` payloads observed / 看到的事件广播（如有）

---

### 5. Configuration (sanitized) / 配置文件（请去掉 API key）

> Please paste the relevant parts of `conf.yaml` (especially
> `agent_settings.basic_memory_agent` and the active LLM block),
> with API keys removed.

> 请粘贴 `conf.yaml` 中相关段落（特别是 `agent_settings.basic_memory_agent`
> 与当前 LLM 配置块），请务必去除 API key。

```
# paste here
```