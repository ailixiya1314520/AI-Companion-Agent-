# FILE: src/lingxi_pet/agent/tools/__init__.py
"""Agent 工具系统。

对外暴露：
- `Tool` / `ToolRegistry`：工具注册与执行
- `build_default_registry`：构建内置工具（桌面查看、天气、提醒、音乐等）
- `build_tool_system_prompt` / `extract_tool_calls` / `ToolCallStreamFilter`：工具调用协议
"""

from .protocol import (
    ToolCallStreamFilter,
    ToolTagScrubber,
    build_tool_system_prompt,
    extract_tool_calls,
    format_tool_result,
    strip_tool_blocks,
)
from .registry import Tool, ToolRegistry, build_default_registry

__all__ = [
    "Tool",
    "ToolRegistry",
    "build_default_registry",
    "ToolCallStreamFilter",
    "ToolTagScrubber",
    "build_tool_system_prompt",
    "extract_tool_calls",
    "format_tool_result",
    "strip_tool_blocks",
]
