#!/usr/bin/env python3
"""
AI Companion Agent 测试 WebSocket 服务器
用于验证 UE5.7 插件的连接逻辑

功能：
1. 模拟真实的 AI Companion Agent 后端行为
2. 支持客户端连接和消息处理
3. 模拟语音识别和 AI 响应
4. 支持消息广播到所有客户端
5. 提供简单的测试界面
6. 支持接入真实 LLM API（DeepSeek / Claude / OpenAI / Groq / Ollama 等）

使用方法：
1. 安装依赖：pip install websockets openai anthropic
2. 运行脚本：
   - 模拟模式（无需 API）：python test_websocket_server.py
   - 接入 DeepSeek：  set LLM_PROVIDER=deepseek & set LLM_API_KEY=sk-xxx & set LLM_MODEL=deepseek-chat & python test_websocket_server.py
   - 接入 Claude：    set LLM_PROVIDER=claude   & set LLM_API_KEY=sk-ant-xxx & set LLM_MODEL=claude-3-5-sonnet-20241022 & python test_websocket_server.py
   - 命令行参数：     python test_websocket_server.py --provider deepseek --api-key sk-xxx --model deepseek-chat
3. 在 UE 中连接到 ws://localhost:12393/client-ws
"""

import argparse
import asyncio
import json
import os
import random
from datetime import datetime
from typing import AsyncIterator, Dict, Optional, Set

import websockets

# ============================================================
# LLM API 客户端：支持 DeepSeek / Claude / OpenAI / Groq / Ollama 等
# ============================================================

# 各 provider 的默认 base_url（OpenAI 兼容协议的才需要）
DEFAULT_BASE_URLS: Dict[str, str] = {
    "deepseek": "https://api.deepseek.com/v1",
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "zhipu": "https://open.bigmodel.cn/api/paas/v4",
    "ollama": "http://localhost:11434/v1",
    "openai_compatible": "",  # 必须手动指定 base_url
}

# 需要 anthropic SDK 的 provider
ANTHROPIC_PROVIDERS = {"claude", "anthropic"}

# 默认系统提示
DEFAULT_SYSTEM_PROMPT = "你是一个友好的虚拟主播，请用简洁生动的口语回答用户。"


class LLMClient:
    """LLM API 客户端，支持多种 provider。

    通过环境变量或命令行参数配置：
      LLM_PROVIDER: deepseek / claude / openai / groq / mistral / zhipu / ollama / openai_compatible
      LLM_API_KEY:  API 密钥
      LLM_MODEL:    模型名
      LLM_BASE_URL: 自定义 base URL（可选，有默认值）
      LLM_SYSTEM_PROMPT: 系统提示（可选）
    """

    def __init__(
        self,
        provider: str = "",
        api_key: str = "",
        model: str = "",
        base_url: str = "",
        system_prompt: str = "",
    ):
        # 命令行参数优先，否则读环境变量
        self.provider = (provider or os.environ.get("LLM_PROVIDER", "")).lower()
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "")
        self.model = model or os.environ.get("LLM_MODEL", "")
        self.base_url = base_url or os.environ.get("LLM_BASE_URL", "")
        self.system_prompt = system_prompt or os.environ.get(
            "LLM_SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT
        )

        self._client = None
        self._init_error = ""

        if self.provider and self.api_key and self.model:
            self._init_client()
        elif self.provider:
            # 指定了 provider 但缺少 key/model
            if not self.api_key:
                self._init_error = (
                    f"已指定 LLM_PROVIDER={self.provider}，但缺少 LLM_API_KEY"
                )
            elif not self.model:
                self._init_error = (
                    f"已指定 LLM_PROVIDER={self.provider}，但缺少 LLM_MODEL"
                )

    # ----------------------------------------------------------
    # 初始化
    # ----------------------------------------------------------
    def _init_client(self):
        """根据 provider 创建对应 SDK 客户端"""
        try:
            if self.provider in ANTHROPIC_PROVIDERS:
                from anthropic import AsyncAnthropic

                self._client = AsyncAnthropic(
                    api_key=self.api_key,
                    base_url=self.base_url if self.base_url else None,
                )
            else:
                # OpenAI 兼容协议（DeepSeek / OpenAI / Groq / Mistral / 智谱 / Ollama）
                from openai import AsyncOpenAI

                resolved_base_url = self.base_url or DEFAULT_BASE_URLS.get(
                    self.provider, ""
                )
                if not resolved_base_url:
                    self._init_error = f"provider={self.provider} 需要 LLM_BASE_URL，请通过环境变量或 --base-url 指定"
                    return
                self._client = AsyncOpenAI(
                    api_key=self.api_key,
                    base_url=resolved_base_url,
                )
        except ImportError as e:
            self._init_error = f"缺少依赖库：{e}。请运行 pip install openai anthropic"
        except Exception as e:
            self._init_error = f"LLM 客户端初始化失败：{e}"

    # ----------------------------------------------------------
    # 状态查询
    # ----------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._client is not None

    @property
    def status_text(self) -> str:
        if self.enabled:
            return f"已启用 LLM API（provider={self.provider}, model={self.model}）"
        if self._init_error:
            return f"LLM 未启用：{self._init_error}，将使用模拟响应"
        return "LLM 未启用（未配置 LLM_PROVIDER），使用模拟响应"

    # ----------------------------------------------------------
    # 流式对话
    # ----------------------------------------------------------
    async def chat_stream(self, user_input: str) -> AsyncIterator[str]:
        """流式生成响应，逐 token yield。失败时 yield 一条错误文本。"""
        if not self.enabled:
            return

        try:
            if self.provider in ANTHROPIC_PROVIDERS:
                async for token in self._chat_claude(user_input):
                    yield token
            else:
                async for token in self._chat_openai(user_input):
                    yield token
        except Exception as e:
            yield f"\n[LLM 调用失败：{e}]"

    async def _chat_openai(self, user_input: str) -> AsyncIterator[str]:
        """OpenAI 兼容协议的流式调用"""
        stream = await self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_input},
            ],
            stream=True,
        )
        try:
            async for chunk in stream:
                if chunk.choices:
                    delta = chunk.choices[0].delta
                    content = getattr(delta, "content", None)
                    if content:
                        yield content
        finally:
            await stream.close()

    async def _chat_claude(self, user_input: str) -> AsyncIterator[str]:
        """Anthropic Claude 的流式调用"""
        stream = await self._client.messages.create(
            model=self.model,
            system=self.system_prompt,
            messages=[{"role": "user", "content": user_input}],
            max_tokens=1024,
            stream=True,
        )
        try:
            async for chunk in stream:
                if chunk.type == "content_block_delta":
                    text = getattr(chunk.delta, "text", None)
                    if text:
                        yield text
        finally:
            await stream.close()


# ============================================================
# 模拟数据（无 LLM API 时使用）
# ============================================================

AI_RESPONSES = [
    "你好！很高兴见到你！",
    "今天天气真好啊！",
    "你有什么问题要问我吗？",
    "我是一个 AI 虚拟主播，随时为你服务！",
    "这个问题很有趣，让我想想...",
    "你今天看起来心情不错！",
    "我正在学习新的知识，希望能更好地帮助你！",
    "感谢你的提问，我会尽力回答！",
    "让我为你讲解一下这个问题...",
    "你说得对，我也这么认为！",
    "这个想法很棒！",
    "我来帮你分析一下这个问题。",
    "好的，我明白了！",
    "没问题，交给我吧！",
    "你还有其他问题吗？",
]

EXPRESSIONS = ["happy", "sad", "angry", "surprised", "neutral", "thinking"]

ASR_RESULTS = [
    "你好，我想和你聊天",
    "今天天气怎么样",
    "讲个笑话吧",
    "你会做什么",
    "很高兴认识你",
    "最近有什么好玩的事情",
    "帮我推荐一部电影",
    "你喜欢什么音乐",
]


# ============================================================
# 测试服务器
# ============================================================


class VTuberTestServer:
    def __init__(
        self,
        host: str = "localhost",
        port: int = 12393,
        llm: Optional[LLMClient] = None,
    ):
        self.host = host
        self.port = port
        self.clients: Set = set()
        self.client_info: Dict[int, dict] = {}
        self.is_running = False
        self.llm = llm or LLMClient()

    # ----------------------------------------------------------
    # 广播
    # ----------------------------------------------------------
    async def broadcast(self, message: dict, exclude: Optional[object] = None):
        """向所有连接的客户端广播消息（可排除某个客户端）"""
        targets = {c for c in self.clients if c is not exclude}
        if not targets:
            return

        json_message = json.dumps(message)
        tasks = [client.send(json_message) for client in targets]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 移除失败的连接
        for client, result in zip(list(targets), results):
            if isinstance(result, Exception):
                self.clients.discard(client)
                print(f"[广播] 移除失败连接，剩余 {len(self.clients)} 个客户端")

        print(f"[广播] {len(targets)} 个客户端收到: {message.get('type')}")

    # ----------------------------------------------------------
    # 连接处理（兼容新旧 websockets 版本）
    # ----------------------------------------------------------
    async def handle_client(self, websocket, *args):
        """处理 WebSocket 连接。

        兼容说明：
        - websockets >= 11.0 只传 websocket，路径通过 websocket.path 获取
        - websockets < 11.0 传 (websocket, path) 两个参数
        用 *args 兼容两种签名。
        """
        path = args[0] if args else getattr(websocket, "path", "/")

        if path == "/ws/subtitles":
            await self._handle_subtitles_client(websocket, path)
        else:
            await self._handle_main_client(websocket, path)

    async def _handle_subtitles_client(self, websocket, path: str):
        """字幕/广播端点：只接收消息，不处理业务逻辑"""
        client_ip = self._get_client_ip(websocket)
        self.clients.add(websocket)
        print(f"\n[字幕端] 广播客户端连接: {client_ip} (路径: {path})")
        print(f"[状态] 当前在线客户端: {len(self.clients)}")
        try:
            async for _ in websocket:
                pass  # 只保持连接，不处理消息
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            self.clients.discard(websocket)
            print(f"[字幕端] 客户端断开: {client_ip}，剩余 {len(self.clients)}")

    async def _handle_main_client(self, websocket, path: str):
        """主连接端点 /client-ws：完整的业务逻辑"""
        client_id = id(websocket)
        client_ip = self._get_client_ip(websocket)

        self.clients.add(websocket)
        self.client_info[client_id] = {
            "ip": client_ip,
            "connected_at": datetime.now().isoformat(),
            "path": path,
        }

        print(f"\n[连接] 新客户端连接: {client_ip} (路径: {path})")
        print(f"[状态] 当前在线客户端: {len(self.clients)}")

        try:
            # 发送欢迎消息
            await websocket.send(
                json.dumps({"type": "full-text", "text": "Connection established"})
            )

            # 发送模拟的模型配置
            await websocket.send(
                json.dumps(
                    {
                        "type": "set-model-and-conf",
                        "model_info": {
                            "name": "TestModel",
                            "emotionMap": {
                                "happy": 0,
                                "sad": 1,
                                "angry": 2,
                                "surprised": 3,
                                "neutral": 4,
                                "thinking": 5,
                            },
                        },
                        "persona_name": "test-character",
                        "persona_id": "test-001",
                        "client_uid": f"client_{client_id}",
                    }
                )
            )

            # 发送启动麦克风命令
            await websocket.send(json.dumps({"type": "control", "text": "start-mic"}))

            # 处理消息循环
            async for message in websocket:
                try:
                    data = json.loads(message)
                    await self.handle_message(data, websocket, client_id)
                except json.JSONDecodeError:
                    # 兼容 bytes / str
                    preview = str(message)[:100]
                    print(f"[错误] 无效的 JSON 消息: {preview}")

        except websockets.exceptions.ConnectionClosed:
            print(f"[断开] 客户端连接关闭: {client_ip}")
        except asyncio.exceptions.CancelledError:
            print(f"[断开] 客户端连接被取消: {client_ip}")
        except Exception as e:
            print(f"[错误] 客户端处理异常: {e}")
        finally:
            self.clients.discard(websocket)
            self.client_info.pop(client_id, None)
            print(f"\n[断开] 客户端断开连接: {client_ip}")
            print(f"[状态] 当前在线客户端: {len(self.clients)}")

    @staticmethod
    def _get_client_ip(websocket) -> str:
        remote = getattr(websocket, "remote_address", None)
        return remote[0] if remote else "unknown"

    # ----------------------------------------------------------
    # 消息处理
    # ----------------------------------------------------------
    async def handle_message(self, data: dict, websocket, client_id: int):
        msg_type = data.get("type", "")
        print(f"\n[消息] 收到消息类型: {msg_type}")

        if msg_type == "text-input":
            text = data.get("text", "")
            print(f"[文本输入] {text}")
            await self.broadcast({"type": "user_speech", "text": text})
            await self.generate_ai_response(text, websocket)

        elif msg_type == "mic-audio-data":
            audio_length = len(data.get("audio", []))
            print(f"[音频数据] 收到 {audio_length} 个采样点")

        elif msg_type == "mic-audio-end":
            print("[音频结束] 开始处理语音识别")
            await self.simulate_asr(websocket)

        elif msg_type == "interrupt-signal":
            print("[中断信号] 用户中断对话")
            await self.broadcast(
                {
                    "type": "interrupt-signal",
                    "text": "conversation-interrupted",
                }
            )

        elif msg_type == "fetch-configs":
            await self.send_config_list(websocket)

        elif msg_type == "switch-config":
            config_file = data.get("file", "")
            print(f"[切换配置] {config_file}")
            await websocket.send(
                json.dumps(
                    {
                        "type": "config-switched",
                        "file": config_file,
                    }
                )
            )

        elif msg_type == "fetch-history-list":
            await self.send_history_list(websocket)

        elif msg_type == "ai-speak-signal":
            print("[AI 说话信号] AI 主动说话")
            await self.generate_ai_response("", websocket, is_initiative=True)

        else:
            print(f"[未知消息] {msg_type}")

    # ----------------------------------------------------------
    # 模拟 ASR
    # ----------------------------------------------------------
    async def simulate_asr(self, websocket):
        await asyncio.sleep(1)  # 模拟识别延迟
        recognized_text = random.choice(ASR_RESULTS)
        print(f"[模拟 ASR] 识别结果: {recognized_text}")

        await self.broadcast({"type": "user_speech", "text": recognized_text})
        await self.generate_ai_response(recognized_text, websocket)

    # ----------------------------------------------------------
    # AI 响应生成（真实 LLM / 模拟）
    # ----------------------------------------------------------
    async def generate_ai_response(
        self, user_input: str, websocket, is_initiative: bool = False
    ):
        """根据是否配置 LLM API 选择真实调用或模拟"""
        if self.llm.enabled:
            await self._llm_response(user_input, websocket)
        else:
            await self._mock_response(user_input, websocket)

    async def _llm_response(self, user_input: str, websocket):
        """用真实 LLM 流式生成响应"""
        if not user_input:
            user_input = "请主动和我打个招呼。"
        print(
            f"[LLM] 流式生成响应（provider={self.llm.provider}, model={self.llm.model}）..."
        )

        current_text = ""
        buffer = ""

        async for token in self.llm.chat_stream(user_input):
            current_text += token
            buffer += token

            # 累积到一定量或遇到标点时发送，减少 WebSocket 消息频率
            if len(buffer) >= 8 or any(p in buffer for p in "。！？.!?,\n"):
                await websocket.send(
                    json.dumps(
                        {
                            "type": "display-text",
                            "text": current_text,
                            "is_final": False,
                        }
                    )
                )
                buffer = ""

        # 发送最终文本
        await websocket.send(
            json.dumps(
                {
                    "type": "display-text",
                    "text": current_text,
                    "is_final": True,
                }
            )
        )

        # 发送表情
        expression = random.choice(EXPRESSIONS)
        await websocket.send(
            json.dumps({"type": "expression", "expression": expression})
        )

        # 发送模拟音频（测试服务器无真实 TTS）
        await asyncio.sleep(0.3)
        await websocket.send(
            json.dumps(
                {
                    "type": "audio",
                    "audio_url": "/cache/test_audio.wav",
                    "text": current_text,
                }
            )
        )

        # 广播完整 LLM 响应
        await self.broadcast({"type": "llm_response", "text": current_text})

        # 发送完成信号
        await websocket.send(json.dumps({"type": "backend-synth-complete"}))
        print(f"[LLM] 响应完成: {current_text[:80]}...")

    async def _mock_response(self, user_input: str, websocket):
        """模拟 AI 响应（无 LLM API 时使用）"""
        print("[模拟 AI] 生成响应...")
        response_text = random.choice(AI_RESPONSES)

        if user_input:
            if "你好" in user_input or "嗨" in user_input:
                response_text = f"你好！{response_text}"
            elif "天气" in user_input:
                response_text = "今天天气晴朗，阳光明媚！"
            elif "笑话" in user_input:
                response_text = (
                    "为什么程序员总是分不清圣诞节和万圣节？因为 Dec 25 等于 Oct 31！"
                )
            elif "喜欢" in user_input:
                response_text = "我喜欢和你聊天！"

        # 发送流式响应（模拟逐字输出）
        await self._send_mock_stream(response_text, websocket)

        # 广播完整响应
        await self.broadcast({"type": "llm_response", "text": response_text})
        print(f"[模拟 AI] 响应完成: {response_text}")

    async def _send_mock_stream(self, text: str, websocket):
        """发送流式响应，模拟打字效果"""
        current_text = ""
        for char in text:
            current_text += char
            await websocket.send(
                json.dumps(
                    {
                        "type": "display-text",
                        "text": current_text,
                        "is_final": False,
                    }
                )
            )
            await asyncio.sleep(random.uniform(0.05, 0.15))

        # 发送最终文本
        await websocket.send(
            json.dumps(
                {
                    "type": "display-text",
                    "text": current_text,
                    "is_final": True,
                }
            )
        )

        # 发送表情
        expression = random.choice(EXPRESSIONS)
        await websocket.send(
            json.dumps({"type": "expression", "expression": expression})
        )

        # 发送模拟音频
        await asyncio.sleep(0.5)
        await websocket.send(
            json.dumps(
                {
                    "type": "audio",
                    "audio_url": "/cache/test_audio.wav",
                    "text": text,
                }
            )
        )

        # 发送完成信号
        await websocket.send(json.dumps({"type": "backend-synth-complete"}))

    # ----------------------------------------------------------
    # 配置 / 历史
    # ----------------------------------------------------------
    async def send_config_list(self, websocket):
        configs = [
            {"name": "shizuku", "uid": "shizuku-001"},
            {"name": "miku", "uid": "miku-001"},
            {"name": "rem", "uid": "rem-001"},
        ]
        await websocket.send(json.dumps({"type": "config-files", "configs": configs}))

    async def send_history_list(self, websocket):
        histories = [
            {"uid": "history-001", "name": "今天的对话", "date": "2024-01-15"},
            {"uid": "history-002", "name": "昨天的对话", "date": "2024-01-14"},
            {"uid": "history-003", "name": "上周的对话", "date": "2024-01-10"},
        ]
        await websocket.send(
            json.dumps({"type": "history-list", "histories": histories})
        )

    # ----------------------------------------------------------
    # 启动
    # ----------------------------------------------------------
    async def start(self):
        self.is_running = True
        async with websockets.serve(self.handle_client, self.host, self.port) as server:
            print("\n" + "=" * 60)
            print("AI Companion Agent 测试服务器已启动")
            print("=" * 60)
            print(f"主连接端点:   ws://{self.host}:{self.port}/client-ws")
            print(f"广播端点:     ws://{self.host}:{self.port}/ws/subtitles")
            print("-" * 60)
            print(f"LLM 状态: {self.llm.status_text}")
            print("=" * 60)
            print("按 Ctrl+C 停止服务器\n")
            await server.serve_forever()


# ============================================================
# 命令行入口
# ============================================================


def parse_args():
    parser = argparse.ArgumentParser(
        description="AI Companion Agent 测试 WebSocket 服务器"
    )
    parser.add_argument(
        "--host", default="localhost", help="监听地址（默认 localhost）"
    )
    parser.add_argument(
        "--port", type=int, default=12393, help="监听端口（默认 12393）"
    )
    parser.add_argument(
        "--provider",
        default="",
        help="LLM provider: deepseek/claude/openai/groq/mistral/zhipu/ollama/openai_compatible",
    )
    parser.add_argument("--api-key", default="", help="LLM API 密钥")
    parser.add_argument("--model", default="", help="LLM 模型名")
    parser.add_argument("--base-url", default="", help="LLM API base URL（可选）")
    parser.add_argument("--system-prompt", default="", help="LLM 系统提示（可选）")
    return parser.parse_args()


def print_help():
    help_text = """
AI Companion Agent 测试服务器

功能：
- 模拟真实的 AI Companion Agent 后端行为
- 支持 WebSocket 连接和消息处理
- 模拟语音识别和 AI 响应
- 支持消息广播
- 支持接入真实 LLM API（DeepSeek / Claude / OpenAI / Groq / Ollama 等）

使用方法：
1. 安装依赖: pip install websockets openai anthropic
2. 模拟模式:  python test_websocket_server.py
3. 接入 DeepSeek:
     set LLM_PROVIDER=deepseek
     set LLM_API_KEY=sk-xxx
     set LLM_MODEL=deepseek-chat
     python test_websocket_server.py
   或: python test_websocket_server.py --provider deepseek --api-key sk-xxx --model deepseek-chat
4. 接入 Claude:
     set LLM_PROVIDER=claude
     set LLM_API_KEY=sk-ant-xxx
     set LLM_MODEL=claude-3-5-sonnet-20241022
     python test_websocket_server.py
5. 在 UE 中配置连接地址: ws://localhost:12393/client-ws

环境变量:
  LLM_PROVIDER       LLM 提供商
  LLM_API_KEY        API 密钥
  LLM_MODEL          模型名
  LLM_BASE_URL       自定义 base URL（可选）
  LLM_SYSTEM_PROMPT  系统提示（可选）

测试消息类型：
- text-input: 发送文本消息
- mic-audio-data: 发送音频数据
- mic-audio-end: 结束音频输入
- interrupt-signal: 中断当前对话
- fetch-configs: 获取配置列表
- switch-config: 切换配置
- fetch-history-list: 获取历史记录
- ai-speak-signal: AI 主动说话
"""
    print(help_text)


async def main():
    args = parse_args()
    print_help()

    llm = LLMClient(
        provider=args.provider,
        api_key=args.api_key,
        model=args.model,
        base_url=args.base_url,
        system_prompt=args.system_prompt,
    )
    server = VTuberTestServer(host=args.host, port=args.port, llm=llm)

    try:
        await server.start()
    except KeyboardInterrupt:
        print("\n[退出] 服务器正在关闭...")
        print("[退出] 服务器已关闭")


if __name__ == "__main__":
    asyncio.run(main())
