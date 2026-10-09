# 角色预设（characters）

每个 `.yaml` 就是一个角色。前端切换角色时，会用这里的配置**覆盖**项目根的 `conf.yaml`
基础配置 —— 也就是说，**只写你想改的字段**即可。

## 工作机制

1. 启动时加载 `conf.yaml` 作为基础配置；
2. 在前端切换角色时，把选中角色的 `.yaml` 合并进基础配置；
3. 因此角色文件可以非常精简（只写人设与音色），也可以完整覆盖 ASR / TTS / LLM。

## 新建角色

在 `characters/` 下新建 `my_character.yaml`：

### 示例 1：只改人设

```yaml
# my_character.yaml
character_config:
  persona_name: '我的角色'          # 前端下拉框里显示的名字
  persona_id: 'my_character_001'   # 唯一标识符，必须唯一（用于状态目录/记忆分档）
  character_name: '星野'            # 对话中 AI 的名字
  avatar: 'hoshino.png'            # 可选，放在 avatars/ 目录
  persona_prompt: |
    你是一个温柔体贴的邻家女孩，名字叫星野。你很擅长倾听，总能给出温暖的鼓励。
```

### 示例 2：同时改音色与模型

```yaml
# my_advanced_character.yaml
character_config:
  persona_name: '高级 - 赛博骇客'
  persona_id: 'cyber_hacker_001'
  character_name: 'Zero'
  live2d_model_name: 'mao_pro'   # 需存在于 model_dict.json
  persona_prompt: |
    你说话简短、带点冷幽默……
  tts_config:
    tts_model: 'edge_tts'
    edge_tts:
      voice: 'zh-CN-YunxiNeural'
  agent_config:
    conversation_agent: 'basic_memory_agent'
    llm_provider: 'ollama_llm'
    ollama_llm:
      model: 'qwen2.5:7b'
```

## 字段说明

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `persona_name` | ✅ | 前端显示名 |
| `persona_id` | ✅ | 唯一标识符；**羁绊 / 心阁 / 成长 / 提醒的状态都按它分档存储**，改名等于换一个角色存档 |
| `character_name` | | 对话中使用的称呼，缺省回退到 `persona_name` |
| `persona_prompt` | ✅ | 角色人设，不能为空 |
| `avatar` | | 头像文件名，放在 `avatars/` |
| `live2d_model_name` | | 需在 `model_dict.json` 中登记 |
| `*_config` | | 按需覆盖 ASR / TTS / VAD / LLM / 陪伴子系统（羁绊、心阁、成长、情绪、闭环、提醒） |

> 兼容旧配置：老文件里的 `conf_name` / `conf_uid` 会被自动映射为
> `persona_name` / `persona_id`，无需手动改。详见 [../docs/naming.md](../docs/naming.md)。
