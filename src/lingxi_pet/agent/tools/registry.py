# FILE: src/lingxi_pet/agent/tools/registry.py
"""工具注册表。

把普通的 Python 函数包装成可以被 LLM 调用的「工具」，并负责：
- 生成工具描述（供 system prompt 与 OpenAI tools schema 使用）
- 安全地执行工具（参数过滤、异常兜底、阻塞 IO 放入线程池）
"""

from __future__ import annotations

import asyncio
import inspect
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass
class Tool:
    """单个工具的元数据 + 实现。"""

    name: str
    description: str
    parameters: Dict[str, Any]
    func: Callable[..., Any]
    dangerous: bool = False

    def to_openai_schema(self) -> Dict[str, Any]:
        """转换为 OpenAI / OpenAI 兼容接口的 tools 定义。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    """工具集合，支持按名称筛选与执行。"""

    def __init__(self, tools: Optional[List[Tool]] = None):
        self._tools: Dict[str, Tool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def names(self) -> List[str]:
        return list(self._tools.keys())

    def all(self) -> List[Tool]:
        return list(self._tools.values())

    def subset(self, names: Optional[List[str]] = None) -> "ToolRegistry":
        """按名称白名单筛选出一个子注册表；names 为空则返回全部。"""
        if not names:
            return ToolRegistry(self.all())
        return ToolRegistry([tool for tool in self.all() if tool.name in names])

    def to_openai_schemas(self) -> List[Dict[str, Any]]:
        return [tool.to_openai_schema() for tool in self.all()]

    async def execute(self, name: str, arguments: Optional[Dict[str, Any]]) -> str:
        """执行工具并返回字符串结果（永不抛出，失败时返回 `[error] ...`）。"""
        tool = self._tools.get(name)
        if tool is None:
            return f"[error] 未知工具: {name}"

        arguments = arguments or {}
        if not isinstance(arguments, dict):
            return f"[error] 工具参数必须是一个 JSON 对象，收到: {type(arguments).__name__}"

        # 只保留函数真正接受的参数，避免模型多传参数导致 TypeError
        try:
            signature = inspect.signature(tool.func)
            accepts_kwargs = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in signature.parameters.values()
            )
            if not accepts_kwargs:
                allowed = set(signature.parameters)
                arguments = {k: v for k, v in arguments.items() if k in allowed}
        except (TypeError, ValueError):
            pass

        try:
            if inspect.iscoroutinefunction(tool.func):
                result = await tool.func(**arguments)
            else:
                loop = asyncio.get_running_loop()
                result = await loop.run_in_executor(
                    None, lambda: tool.func(**arguments)
                )
        except TypeError as e:
            return f"[error] 工具 '{name}' 参数错误: {e}"
        except Exception as e:  # noqa: BLE001 - 工具异常不应该中断对话
            return f"[error] 工具 '{name}' 执行失败: {e}"

        return result if isinstance(result, str) else str(result)


def build_default_registry(enabled: Optional[List[str]] = None) -> ToolRegistry:
    """构建包含所有内置工具的注册表，可按名称白名单筛选。"""
    from .builtin import BUILTIN_TOOLS
    from .desktop import (
        DESKTOP_TOOLS,
    )
    from .memory import MEMORY_TOOLS
    from .network import NETWORK_TOOLS
    from .vision import VISION_TOOLS

    registry = ToolRegistry(
        [
            *DESKTOP_TOOLS,
            *BUILTIN_TOOLS,
            *VISION_TOOLS,
            *NETWORK_TOOLS,
            *MEMORY_TOOLS,
        ]
    )
    return registry.subset(enabled)


__all__ = ["Tool", "ToolRegistry", "build_default_registry"]
