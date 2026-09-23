# Web Tool


## Why?
The AI Companion Agent project leverages TTS and ASR (speech recognition) models to deliver an immersive, voice-to-voice AI companion experience.

While ASR and TTS technologies are powerful on their own, setting them up can be challenging. Previously, although our users installed the TTS and ASR models into our project, they were exclusively accessible as a part of the AI Companion Agent's AI companion feature, preventing their use for other purposes like transcription or speech generation.

## What is Web Tool?

This is a dedicated web page within the AI Companion Agent backend that provides direct access to the ASR and TTS models initialized by the AI Companion Agent server.

Access the web page at: http://localhost:12393/web-tool. Note that the ASR and TTS models are the same ones you've set in the `conf.yaml` file, and switching models at runtime is not possible at this point.

## 字幕 / 广播通道（`/ws/subtitles`）

除了 `/client-ws`（业务前端）之外，改造版 `server_78` 还提供了一个只读的广播通道：

```
ws://<host>:<port>/ws/subtitles      # 端口与 conf.yaml 中的 system_config.port 一致，默认 12393
```

它会被推送三类消息：

| type | 说明 | 字段 |
| --- | --- | --- |
| `user_speech` | 用户说的话（ASR 结果 / 输入文本） | `text` |
| `llm_response_partial` | 流式字幕，每生成一句推送一次 | `text`（本句）、`full_text`（累计全文） |
| `llm_response` | 一次完整回答结束 | `text` |

### 字幕窗口

`subtitles.html` 已内置自动重连与流式字幕显示，可直接通过服务端访问：

```
http://localhost:12393/web-tool/subtitles.html
```

也可以用 `?host=` / `?port=` 覆盖连接地址（例如给 OBS 浏览器源使用）：

```
http://localhost:12393/web-tool/subtitles.html?host=127.0.0.1&port=12393
```

### 指令客户端

`command_client.py`（仓库根目录）会订阅同一通道，并把 `user_speech` 中命中的关键词转成
本机动作（打开网址 / 程序）：

```bash
python command_client.py --uri ws://127.0.0.1:12393/ws/subtitles
```
