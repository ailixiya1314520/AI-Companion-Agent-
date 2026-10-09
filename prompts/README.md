# 提示词模板（prompts）

这里放**通用**提示词，即与具体角色人设无关的部分。角色自身的人设写在
`characters/*.yaml` 的 `persona_prompt` 中，不在这里。

## 结构

```text
prompts/
├── prompt_loader.py     # 读取模板并注入变量（{character_name} 之类）
└── utils/               # 单个用途一个文件
    ├── tool_guidance_prompt.txt        # 工具调用约束
    ├── proactive_speak_prompt.txt      # 主动搭话
    ├── live2d_expression_prompt.txt    # 表情选择
    ├── live2d_motion_prompt.txt        # 动作选择
    ├── group_conversation_prompt.txt   # 群聊
    ├── live_prompt.txt                 # 直播模式
    ├── speakable_prompt.txt            # 可朗读文本改写
    ├── think_tag_prompt.txt            # 思考标签
    ├── concise_style_prompt.txt        # 简短风格
    └── mcp_prompt.txt                  # MCP 工具说明
```

## 约定

- 一个文件只负责一类任务，文件名即用途；新增模板时同步在 `prompt_loader.py` 里注册；
- 角色之间的语气差异**不要**写死在这里 —— 那属于「羁绊 Bond」档位指引的职责，
  由 `affinity.py` 按当前档位动态生成；
- 需要多语言时并列 `*.zh.txt` / `*.en.txt`，加载端按当前语言挑选。
