# FILE: src/lingxi_pet/agent/tools/vision.py
"""看屏幕工具：让 AI 在对话里主动「看一眼」用户的屏幕。

对话主模型（如 deepseek-chat）是纯文本模型，拿不到任何画面；桌面感知模块也只
提供前台窗口标题 / 鼠标九宫格这类文字线索。这里补上缺失的一环：

    截图（Pillow） → 交给配置里的视觉模型（proactive_config.screenshot_provider，
    默认 zhipu_llm / glm-4v-flash）转成文字 → 作为工具结果返回给主模型

因此「屏幕上有什么」「我在看什么」这类问题，主模型现在能真的回答，而不是靠猜。

隐私：截图只发给 conf.yaml 里配置的视觉模型，不会进入聊天记录，也不会发给对话
主模型；是否可用由 proactive_config.attach_screenshot / screenshot_provider 决定。
"""

from __future__ import annotations

import asyncio
from typing import Any, List, Optional

from loguru import logger

from .registry import Tool

# 视觉分析默认提示词：强调客观描述，避免模型自己加戏
_DEFAULT_PROMPT = (
    "这是用户当前电脑屏幕的截图。请用三到五句话客观描述：打开了什么应用、"
    "大致在看什么内容、处于什么状态（工作 / 娱乐 / 空闲等）。只描述事实，"
    "不要评价，不要建议，不要输出开场白。"
)


def _resolve_character_config() -> Optional[Any]:
    """拿到当前角色的配置对象（优先运行中的 ServiceContext，退化读 conf.yaml）。"""
    try:
        from ...service_context import get_default_context

        context = get_default_context()
        character_config = getattr(context, "character_config", None)
        if character_config is not None:
            return character_config
    except Exception as e:  # noqa: BLE001
        logger.debug(f"取运行中上下文失败，改用 conf.yaml：{e}")

    try:
        from ...config_manager import read_yaml, validate_config

        return validate_config(read_yaml("conf.yaml")).character_config
    except Exception as e:  # noqa: BLE001
        logger.warning(f"读取 conf.yaml 失败，看屏幕工具不可用：{e}")
        return None


async def look_at_screen(question: str = "") -> str:
    """截取当前屏幕并交给视觉模型描述，返回文字结果。"""
    character_config = _resolve_character_config()
    if character_config is None:
        return "[error] 拿不到角色配置，无法截图分析。"

    proactive_config = getattr(character_config, "proactive_config", None)
    provider = (
        getattr(proactive_config, "screenshot_provider", "") or ""
    ).strip()
    if not provider:
        return (
            "[error] 还没有配置视觉模型。请在 conf.yaml 的 proactive_config 里设置 "
            "screenshot_provider（例如 zhipu_llm）并确保该 provider 用的是支持"
            "图片的模型（如 glm-4v-flash），然后重启桌宠。"
        )

    # 视觉模型链路与「主动搭话」共用同一套实现，避免两套代码各自失修
    from ...conversations.proactive_context import (
        analyze_screenshot,
        get_vision_llm,
        grab_screen_jpeg,
    )

    llm = get_vision_llm(character_config, provider)
    if llm is None:
        return (
            f"[error] 视觉模型 [{provider}] 初始化失败，检查该 provider 的 api_key / "
            "model 是否有效。"
        )

    max_side = int(getattr(proactive_config, "screenshot_max_side", 1152) or 1152)
    jpeg = await asyncio.to_thread(grab_screen_jpeg, max_side)
    if not jpeg:
        return "[error] 截图失败（可能是 Pillow 未安装或系统权限限制）。"

    prompt = _DEFAULT_PROMPT
    question = (question or "").strip()
    if question:
        prompt = (
            f"{prompt}\n\n用户的具体问题是：「{question}」\n"
            "请优先回答这个问题，其余内容可以省略。"
        )

    analysis = await analyze_screenshot(jpeg, prompt, llm)
    if not analysis:
        return (
            "[error] 视觉模型没有返回结果（可能是模型不支持图片、密钥无效或网络超时）。"
        )
    logger.info(f"👀 look_at_screen 完成：{analysis[:60]}…")
    return f"（由视觉模型观察到的屏幕内容）\n{analysis}"


VISION_TOOLS: List[Tool] = [
    Tool(
        name="look_at_screen",
        description=(
            "截取用户当前的电脑屏幕，交给视觉模型看一眼，返回屏幕内容的文字描述。"
            "当用户问「我屏幕上有什么」「看看我在干什么」「帮我看看这个界面」"
            "「屏幕上这个报错是什么」这类需要看到画面的问题时使用。"
            "只能看到画面内容，不能操作电脑；一次对话里最多调用一两次，别反复截图。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "用户关于屏幕的具体问题，越具体描述越准，例如「屏幕上是什么报错」。留空则只做整体描述。",
                }
            },
            "required": [],
        },
        func=look_at_screen,
    ),
]

__all__ = ["VISION_TOOLS", "look_at_screen"]
