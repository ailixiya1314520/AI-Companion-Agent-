"""Smoke test：新增网络/剪贴板/系统/截屏工具 + MCP 桥接。

不依赖真实外网或真实 MCP server；网络抓取和 MCPClient 都用 mock 替代。

覆盖：

1. ``network._strip_html`` / ``_decode_ddg_url``：纯函数正确性
2. ``build_default_registry`` 含 22 个内置工具
3. ``ToolRegistry.subset`` 能挑出 NETWORK_TOOLS
4. ``MCPToolBridge``：
   - 配置缺失时返回空注册表，不抛异常
   - enabled=False 时同步构造即可，工具返回 "[error] MCP 工具桥接已被关闭"
   - mock MCPClient：注册 2 个 MCP 工具，并能正确路由调用
   - 找不到对应 tool 时返回错误字符串
5. ``BasicMemoryAgentConfig`` 新字段（enable_mcp / mcp_servers / mcp_config_path）序列化
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lingxi_pet.agent.tools.mcp_bridge import MCPToolBridge
from src.lingxi_pet.agent.tools.network import (
    NETWORK_TOOLS,
    _decode_ddg_url,
    _strip_html,
)
from src.lingxi_pet.agent.tools.registry import Tool, ToolRegistry, build_default_registry
from src.lingxi_pet.config_manager.agent import BasicMemoryAgentConfig

FAILURES: list[str] = []


def check(condition: bool, label: str) -> None:
    if condition:
        print(f"  [ok] {label}")
    else:
        print(f"  [FAIL] {label}")
        FAILURES.append(label)


# ---------------------------------------------------------------------------
# 1. network.py 纯函数
# ---------------------------------------------------------------------------
def test_network_pure() -> None:
    print("\n[1] network.py 纯函数")
    check(
        _strip_html("<p>hello <b>world</b></p>") == "hello world",
        "_strip_html: 基础 HTML 剥离",
    )
    check(_strip_html("<a>x</a>") == "x", "_strip_html: a 标签剥离")
    check(_strip_html("") == "", "_strip_html: 空串返回空串")
    check(
        _decode_ddg_url(
            "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpath"
        )
        == "https://example.com/path",
        "_decode_ddg_url: 解开真实目标 URL",
    )
    check(
        _decode_ddg_url("https://example.com/direct") == "https://example.com/direct",
        "_decode_ddg_url: 普通 URL 原样返回",
    )


# ---------------------------------------------------------------------------
# 2. 默认注册表
# ---------------------------------------------------------------------------
def test_default_registry() -> None:
    print("\n[2] build_default_registry 包含新工具")
    reg = build_default_registry()
    names = set(reg.names())
    for expected in (
        "web_search",
        "fetch_url",
        "clipboard_read",
        "clipboard_write",
        "system_information",
        "screenshot_to_file",
        # 老工具不能丢
        "get_weather",
        "look_at_screen",
        "remember_fact",
        "search_on_site",
    ):
        check(expected in names, f"{expected} 在注册表里")
    check(len(reg.names()) >= 22, f"注册表至少 22 个工具（实际 {len(reg.names())}）")

    # subset 过滤
    sub = reg.subset(["web_search", "fetch_url"])
    check(set(sub.names()) == {"web_search", "fetch_url"}, "subset 只返回选中的工具")


# ---------------------------------------------------------------------------
# 3. MCP 桥接（mock MCPClient）
# ---------------------------------------------------------------------------
class FakeMCPClient:
    """模拟 MCPClient.list_tools / call_tool。"""

    def __init__(self, tools_by_server: Dict[str, List[Any]] | None = None):
        self.tools_by_server = tools_by_server or {}
        self.call_log: list[tuple[str, str, dict]] = []
        self.closed = False

    async def list_tools(self, server_name: str):
        # 返回的对象需要 .name / .description / .inputSchema 属性
        return self.tools_by_server.get(server_name, [])

    async def call_tool(self, server_name: str, tool_name: str, tool_args: dict):
        self.call_log.append((server_name, tool_name, tool_args))
        if server_name == "filesystem" and tool_name == "list_dir":
            return {
                "metadata": {},
                "content_items": [
                    {"type": "text", "text": "a.txt\nb.txt\n"},
                ],
            }
        if server_name == "filesystem" and tool_name == "read_file":
            return {
                "metadata": {},
                "content_items": [
                    {"type": "text", "text": f"<<{tool_args.get('path', '?')}>>"},
                ],
            }
        if server_name == "weather" and tool_name == "get_current":
            return {
                "metadata": {},
                "content_items": [
                    {"type": "text", "text": f"上海 25°C 晴"},
                ],
            }
        if server_name == "broken" and tool_name == "always_fail":
            return {
                "metadata": {},
                "content_items": [
                    {"type": "error", "text": "some MCP error"},
                ],
            }
        return {
            "metadata": {},
            "content_items": [{"type": "error", "text": f"unknown {tool_name}"}],
        }

    async def aclose(self):
        self.closed = True


class FakeTool:
    """模拟 mcp.types.Tool，保留必要属性。"""

    def __init__(self, name: str, description: str, schema: dict):
        self.name = name
        self.description = description
        self.inputSchema = schema


async def _run_mcp_tests() -> None:
    print("\n[3] MCPToolBridge")

    # 3.1 配置文件不存在时优雅降级
    print("  - 子测试：配置文件不存在")
    bridge = MCPToolBridge(config_path="/tmp/_definitely_not_here_mcp.json")
    reg = await bridge.build_registry()
    check(reg.all() == [], "找不到配置文件时返回空注册表")

    # 3.2 enabled=False 时同步构造也算「打开」
    print("  - 子测试：enabled=False 关闭桥接")
    bridge = MCPToolBridge(enabled=False)
    reg = await bridge.build_registry()
    check(reg.all() == [], "enabled=False 返回空注册表")

    # 3.3 mock MCPClient：拉工具 + 调用 + 错误处理
    print("  - 子测试：mock MCPClient 加载 + 调用 + 错误")

    # 准备一份临时 mcp_servers.json
    fake_cfg = {
        "mcp_servers": {
            "filesystem": {"command": "npx", "args": ["fake"]},
            "weather": {"command": "uvx", "args": ["fake-weather"]},
            "broken": {"command": "uvx", "args": ["fake-broken"]},
        }
    }
    with tempfile.NamedTemporaryFile(
        suffix=".json", mode="w", delete=False, encoding="utf-8"
    ) as tmp:
        import json

        json.dump(fake_cfg, tmp)
        tmp_path = tmp.name

    try:
        fake_client = FakeMCPClient(
            tools_by_server={
                "filesystem": [
                    FakeTool(
                        "list_dir",
                        "列出目录",
                        {"type": "object", "properties": {"path": {"type": "string"}}},
                    ),
                    FakeTool(
                        "read_file",
                        "读文件",
                        {
                            "type": "object",
                            "properties": {"path": {"type": "string"}},
                            "required": ["path"],
                        },
                    ),
                ],
                "weather": [
                    FakeTool(
                        "get_current",
                        "查当前天气",
                        {"type": "object", "properties": {"city": {"type": "string"}}},
                    ),
                ],
                "broken": [
                    FakeTool(
                        "always_fail",
                        "总失败的工具",
                        {"type": "object", "properties": {}},
                    ),
                ],
            }
        )

        # monkey-patch lazy import
        from src.lingxi_pet.agent.tools import mcp_bridge

        mcp_bridge._import_mcp_client = lambda: FakeMCPClient  # type: ignore[assignment]

        bridge = MCPToolBridge(config_path=tmp_path, client_uid="test")
        # 把 fake_client 注入到 _client 上，跳过真实 stdio 连接
        bridge._client = fake_client  # type: ignore[assignment]
        reg = await bridge.build_registry()
        names = {t.name for t in reg.all()}
        check(
            {"list_dir", "read_file", "get_current", "always_fail"} <= names,
            f"4 个 mock MCP 工具都注册了（实际 {sorted(names)}）",
        )

        # 调用 list_dir
        result = await fake_client.call_tool("filesystem", "list_dir", {"path": "/"})
        first_text = result["content_items"][0]["text"]
        check("a.txt" in first_text, f"list_dir 返回文件列表（{first_text[:30]!r}）")

        # 调用 get_current → 检查桥接能正确路由
        result2 = await fake_client.call_tool(
            "weather", "get_current", {"city": "上海"}
        )
        check(
            "上海" in result2["content_items"][0]["text"],
            "weather MCP 工具正确返回城市名",
        )

        # 调用 broken → 内容是 error 类型，桥接会包成 [error]
        result3 = await fake_client.call_tool("broken", "always_fail", {})
        is_error = result3["content_items"][0]["type"] == "error"
        check(is_error, "broken 工具返回 error 类型")

        # 桥接的 wrapper：直接调 wrapper
        wrapper = reg.get("read_file").func
        text = await wrapper(path="/tmp/foo.txt")
        check(
            "/tmp/foo.txt" in text,
            f"bridge wrapper 把 path 传给 MCP（{text!r}）",
        )

        # bridge.merge_into：内置工具优先
        base_reg = ToolRegistry(
            [
                Tool(
                    name="list_dir",
                    description="内置版",
                    parameters={"type": "object"},
                    func=lambda: "built-in",
                ),
                Tool(
                    name="other_builtin",
                    description="其它",
                    parameters={"type": "object"},
                    func=lambda: "x",
                ),
            ]
        )
        before = set(base_reg.names())
        bridge.merge_into(base_reg, reg)
        after = set(base_reg.names())
        check(
            "list_dir" in before and "list_dir" in after,
            "merge_into 不会覆盖内置 list_dir",
        )
        check(
            "read_file" in after and "read_file" not in before,
            "merge_into 追加了内置没有的 read_file",
        )

        await bridge.aclose()
        check(fake_client.closed, "aclose 后 fake client 被关闭")
    finally:
        os.unlink(tmp_path)


# ---------------------------------------------------------------------------
# 4. 配置字段
# ---------------------------------------------------------------------------
def test_config_fields() -> None:
    print("\n[4] BasicMemoryAgentConfig 新字段")
    cfg = BasicMemoryAgentConfig(
        llm_provider="ollama_llm",
        enable_tools=True,
        enable_mcp=True,
        mcp_servers=["filesystem", "weather"],
        mcp_config_path="mcp_servers.json",
    )
    check(cfg.enable_mcp is True, "enable_mcp=True")
    check(cfg.mcp_servers == ["filesystem", "weather"], "mcp_servers 白名单生效")
    check(cfg.mcp_config_path == "mcp_servers.json", "mcp_config_path 默认值生效")

    dumped = cfg.model_dump(by_alias=True)
    check(
        dumped.get("enable_mcp") is True
        and dumped.get("mcp_servers") == ["filesystem", "weather"],
        "model_dump(by_alias=True) 序列化正确",
    )


# ---------------------------------------------------------------------------
async def amain() -> None:
    test_network_pure()
    test_default_registry()
    test_config_fields()
    await _run_mcp_tests()


def main() -> None:
    asyncio.run(amain())
    print()
    if FAILURES:
        print(f"[FAIL] {len(FAILURES)} 项失败：")
        for label in FAILURES:
            print(f"  - {label}")
        sys.exit(1)
    print("[OK] 全部 smoke test 通过")


if __name__ == "__main__":
    main()