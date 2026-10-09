import asyncio  # <--- 新增导入
import json  # <--- 新增导入
import os
import shutil
from typing import List  # <--- 新增导入

from fastapi import FastAPI, WebSocket  # <--- 新增导入 WebSocket
from fastapi.staticfiles import StaticFiles
from loguru import logger  # <--- 新增导入
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response

from .config_manager.utils import Config
from .language_settings import apply_language_settings
from .routes import create_routes
from .runtime_context import RuntimeContext, set_default_context


# CustomStaticFiles 和 AvatarStaticFiles 类保持不变
class CustomStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path.endswith(".js"):
            response.headers["Content-Type"] = "application/javascript"
        return response


class AvatarStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        allowed_extensions = (".jpg", ".jpeg", ".png", ".gif", ".svg")
        if not any(path.lower().endswith(ext) for ext in allowed_extensions):
            return Response("Forbidden file type", status_code=403)
        return await super().get_response(path, scope)


class WebSocketServer:
    def __init__(self, config: Config):
        self.app = FastAPI()

        # 核心改动 1: 只保存「广播订阅端」(如字幕窗口/指令客户端)的连接，
        # 业务前端 (/client-ws) 不加入此列表，避免把 user_speech / llm_response
        # 这类广播消息错误地发给主前端。
        self.active_connections: List[WebSocket] = []

        # Add CORS
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        default_context_cache = RuntimeContext()
        # load_from_config 是 async 函数，必须真正 await 执行；
        # 此前同步调用导致协程从未运行，config/character_config 全为 None，
        # 进而 WebSocket 连接失败、Live2D 模型无法加载。
        asyncio.run(default_context_cache.load_from_config(config))

        # 登记进程级默认上下文：工具（看屏幕等）与接口需要拿到当前角色配置
        set_default_context(default_context_cache)

        # 恢复上次在对话框里选的语言（回复语言 / 语音语言 / 识别语言）
        try:
            apply_language_settings(default_context_cache)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"恢复语言设置失败（使用配置默认值）：{e}")

        # 核心改动 2: 将 WebSocketServer 实例自身 (self) 传递给路由创建函数
        self.app.include_router(
            create_routes(
                server_instance=self, default_context_cache=default_context_cache
            )
        )

        # 所有 app.mount 的部分保持不变
        if not os.path.exists("cache"):
            os.makedirs("cache")
        self.app.mount("/cache", StaticFiles(directory="cache"), name="cache")
        self.app.mount(
            "/live2d-models",
            StaticFiles(directory="live2d-models"),
            name="live2d-models",
        )
        self.app.mount("/bg", StaticFiles(directory="backgrounds"), name="backgrounds")
        self.app.mount(
            "/avatars", AvatarStaticFiles(directory="avatars"), name="avatars"
        )
        self.app.mount(
            "/web-tool",
            CustomStaticFiles(directory="web_tool", html=True),
            name="web_tool",
        )
        self.app.mount(
            "/", CustomStaticFiles(directory="frontend", html=True), name="frontend"
        )

    async def broadcast(self, message: dict):
        """Broadcasts a JSON message to all connected subtitle/command clients."""
        if not self.active_connections:
            return

        json_message = json.dumps(message)
        connections = list(self.active_connections)
        results = await asyncio.gather(
            *[connection.send_text(json_message) for connection in connections],
            return_exceptions=True,
        )

        for connection, result in zip(connections, results):
            if isinstance(result, Exception):
                logger.warning(f"Error during broadcast: {result}")
                # 广播失败的连接（通常已断开）直接剔除，避免列表泄漏
                if connection in self.active_connections:
                    self.active_connections.remove(connection)

    @staticmethod
    def clean_cache():
        """Clean the cache directory."""
        cache_dir = "cache"
        if os.path.exists(cache_dir):
            shutil.rmtree(cache_dir)
            os.makedirs(cache_dir)

    def run(self):
        pass
