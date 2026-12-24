# FILE: src/lingxi_pet/agent/tools/mcp_bridge.py
"""把 ``src/lingxi_pet/mcp_hub`` 里的 MCP 工具桥接到 Agent 的 ToolRegistry。

历史背景：项目原本走「老的 MCP 管线」``ToolAdapter → ToolManager → ToolExecutor``，
直接喂给 OpenAI / Claude API。后切到自建的 ``ToolRegistry`` 体系（统一用
``<tool_call>{json}</tool_call>`` 文本协议），但 ``mcp_hub`` 子模块没有被废弃，
而是变成「没人用」。本模块把两者重新接起来：让 ``mcp_servers.json`` 里
配置的 MCP server 工具能和 ``BUILTIN_TOOLS / DESKTOP_TOOLS / MEMORY_TOOLS /
VISION_TOOLS / NETWORK_TOOLS`` 一起进 ``ToolRegistry``。

设计：

- 同步构造：``build_mcp_registry`` 同步返回 ``ToolRegistry``；
  ``Tool`` 的 ``func`` 是 ``async`` 包装（``ToolRegistry.execute`` 已支持）；
- 懒启动：MCPClient 在第一次真正调用工具时才通过 asyncio 启动，
  避免 BasicMemoryAgent 构造期被同步阻塞；
- 容错：MCP server 没装、json 配置缺失、连接失败等情况都返回带 ``[error]``
  前缀的字符串，绝不让异常打穿对话；
- 可关：``MCPToolBridge(enabled=False)`` 一键关闭整个桥接。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from loguru import logger

from ...mcp_hub.server_registry import DEFAULT_CONFIG_PATH, ServerRegistry
from .registry import Tool, ToolRegistry

if TYPE_CHECKING:
    from ...mcp_hub.mcp_client import MCPClient

# MCPClient 需要 `mcp` 包；延迟到首次调用再 import，
# 这样没装 mcp 的环境也能加载 network.py / registry.py 等其它模块。
_MCPClient = None


def _import_mcp_client():
    global _MCPClient
    if _MCPClient is None:
        from ...mcp_hub.mcp_client import MCPClient

        _MCPClient = MCPClient
    return _MCPClient


class MCPToolBridge:
    """把 ``mcp_servers.json`` 声明的外部 MCP 工具包成 ``Tool``。

    实例字段：

    - ``enabled``：是否真正启用；为 False 时所有工具都返回友好提示；
    - ``config_path``：MCP server 配置 JSON 路径；
    - ``enabled_servers``：白名单（None 表示全部 ``ServerRegistry`` 加载到的 server）；
    - ``server_registry``：延迟到第一次访问时才实例化；
    - ``client``：``MCPClient``，延迟到第一次调用时才 init；
    - ``_cache``：list_tools 结果缓存，避免每次重建都连一次 MCP server。
    """

    def __init__(
        self,
        config_path: str | Path = DEFAULT_CONFIG_PATH,
        enabled_servers: Optional[List[str]] = None,
        client_uid: Optional[str] = None,
        enabled: bool = True,
    ) -> None:
        self.config_path = Path(config_path)
        self.enabled = enabled
        self.enabled_servers = list(enabled_servers) if enabled_servers else None
        self.client_uid = client_uid

        self._server_registry: Optional[ServerRegistry] = None
        self._client: Optional[MCPClient] = None
        self._init_lock: Optional[asyncio.Lock] = None
        self._tool_cache: Dict[
            str, Tuple[str, Tool]
        ] = {}  # tool_name -> (server_name, Tool)

    # ------------------------------------------------------------------
    # 懒初始化
    # ------------------------------------------------------------------
    async def _ensure_registry(self) -> Optional[ServerRegistry]:
        if self._server_registry is not None:
            return self._server_registry
        if not self.enabled:
            return None
        if not self.config_path.exists():
            logger.warning(
                f"MCPToolBridge: 配置文件 {self.config_path} 不存在，MCP 工具不会启用。"
            )
            return None

        try:
            # 加载是阻塞 IO，但只在第一次执行工具时触发一次，可接受
            self._server_registry = await asyncio.to_thread(
                ServerRegistry, str(self.config_path)
            )
        except Exception as e:  # noqa: BLE001 - 加载失败绝不应打断对话
            logger.warning(f"MCPToolBridge: 加载 {self.config_path} 失败：{e}")
            return None

        # 过滤白名单
        if self.enabled_servers is not None:
            valid = set(self._server_registry.servers)
            self.enabled_servers = [
                name for name in self.enabled_servers if name in valid
            ]
            if not self.enabled_servers:
                logger.warning(
                    f"MCPToolBridge: 白名单在 {self.config_path} 中没有任何匹配项。"
                )
        return self._server_registry

    async def _ensure_client(self) -> Optional[MCPClient]:
        if self._client is not None:
            return self._client
        registry = await self._ensure_registry()
        if registry is None:
            return None
        if self._init_lock is None:
            self._init_lock = asyncio.Lock()
        async with self._init_lock:
            if self._client is not None:
                return self._client
            client_cls = _import_mcp_client()
            self._client = client_cls(registry, client_uid=self.client_uid)
        return self._client

    async def _list_enabled_servers(self) -> List[str]:
        """返回最终生效的 server 列表（应用了白名单 + 配置文件）。"""
        registry = await self._ensure_registry()
        if registry is None:
            return []
        if self.enabled_servers is not None:
            servers = [s for s in self.enabled_servers if s in registry.servers]
        else:
            servers = list(registry.servers.keys())
        return servers

    # ------------------------------------------------------------------
    # 抓工具定义并缓存
    # ------------------------------------------------------------------
    async def _fetch_tools(self) -> Dict[str, Tuple[str, Tool]]:
        """返回 ``{tool_name: (server_name, Tool)}``；已缓存则不重复拉。"""
        if self._tool_cache:
            return self._tool_cache

        client = await self._ensure_client()
        if client is None:
            return {}

        registry = await self._ensure_registry()
        if registry is None:
            return {}

        cache: Dict[str, Tuple[str, Tool]] = {}
        for server_name in await self._list_enabled_servers():
            try:
                tools = await client.list_tools(server_name)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"MCPToolBridge: 列出 {server_name} 工具失败：{e}")
                continue
            for raw in tools:
                # 重名工具：以后注册到的为准（一般是后面的 server 覆盖前面）
                name = raw.name
                schema = raw.inputSchema or {
                    "type": "object",
                    "properties": {},
                    "required": [],
                }
                description = f"[MCP:{server_name}] " + (
                    raw.description or "（无描述）"
                )
                cache[name] = (
                    server_name,
                    Tool(
                        name=name,
                        description=description,
                        parameters=schema,
                        func=self._make_wrapper(server_name, name),
                    ),
                )
        self._tool_cache = cache
        logger.info(
            f"MCPToolBridge: 已从 {len(set(s for s, _ in cache.values()))} 个 MCP server 加载 {len(cache)} 个工具"
        )
        return cache

    # ------------------------------------------------------------------
    # 工具包装函数
    # ------------------------------------------------------------------
    def _make_wrapper(self, server_name: str, tool_name: str):
        """构造一个 ``async`` 工具函数，闭包持有 server/tool 名字。"""

        async def call(**kwargs: Any) -> str:
            if not self.enabled:
                return "[error] MCP 工具桥接已被关闭。"
            client = await self._ensure_client()
            if client is None:
                return (
                    f"[error] MCP server [{server_name}] 不可用："
                    f"未找到 {self.config_path} 或加载失败。"
                )
            try:
                result = await client.call_tool(
                    server_name=server_name,
                    tool_name=tool_name,
                    tool_args=kwargs,
                )
            except Exception as e:  # noqa: BLE001 - 不让异常打穿对话
                logger.warning(
                    f"MCPToolBridge: 调用 {server_name}/{tool_name} 失败：{e}"
                )
                return f"[error] MCP 工具 {server_name}/{tool_name} 调用失败：{e}"

            # 提取文本内容；找不到时退到错误项的文本
            content_items = result.get("content_items", []) or []
            texts: List[str] = []
            has_error = False
            for item in content_items:
                if item.get("type") == "text":
                    texts.append(item.get("text", ""))
                elif item.get("type") == "error":
                    has_error = True
                    texts.append(item.get("text", ""))
                elif item.get("type") == "image":
                    texts.append(
                        f"（返回了一张图片，已忽略：{item.get('mimeType', '?')}）"
                    )
            text = "\n".join(t for t in texts if t).strip()
            if not text:
                text = f"（MCP 工具 {tool_name} 调用成功，但未返回文本内容）"
            if has_error:
                return f"[error] MCP 工具返回错误：\n{text}"
            return text

        return call

    # ------------------------------------------------------------------
    # 对外：构造 ToolRegistry
    # ------------------------------------------------------------------
    async def build_registry(self) -> ToolRegistry:
        """异步构造一个只包含 MCP 工具的 ``ToolRegistry``。

        注意：必须在运行中的 event loop 里调用。
        """
        if not self.enabled:
            return ToolRegistry([])
        tools = await self._fetch_tools()
        registry = ToolRegistry([t for _, t in tools.values()])
        return registry

    def merge_into(
        self,
        base: ToolRegistry,
        mcp_registry: ToolRegistry,
    ) -> ToolRegistry:
        """把 MCP 工具合进已有注册表（base 里的同名工具优先，避免覆盖内置）。"""
        if not mcp_registry.all():
            return base
        seen = {t.name for t in base.all()}
        for tool in mcp_registry.all():
            if tool.name in seen:
                logger.debug(
                    f"MCPToolBridge: {tool.name} 与内置工具同名，跳过（内置优先）"
                )
                continue
            base.register(tool)
        return base

    async def aclose(self) -> None:
        """关闭底层 MCPClient，释放子进程。"""
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception as e:  # noqa: BLE001
                logger.debug(f"MCPToolBridge: 关闭 MCPClient 异常：{e}")
            self._client = None
            self._tool_cache.clear()


__all__ = ["MCPToolBridge"]
