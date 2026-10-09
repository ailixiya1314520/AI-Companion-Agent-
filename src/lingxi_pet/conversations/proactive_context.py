# FILE: src/lingxi_pet/conversations/proactive_context.py
"""主动搭话的「上下文感知」增强。

在空闲计时器触发、角色开口之前：

1. 用 Pillow 截一张当前屏幕；
2. 把截图交给一个支持视觉的 LLM（`proactive_config.screenshot_provider`
   指向 `llm_configs` 里的某个键），让它把「用户正在做什么」转成文字；
3. 结合桌面感知（前台应用 / 窗口标题）拼成一段上下文，
   追加在原本随机挑的搭话指令后面。

任何一步失败都静默降级 —— 最多回到「没有上下文的普通主动搭话」，
绝不能因为截图或视觉模型出错而不说话。

截图本身不会发给对话主模型，也不会写入聊天记录，只留下文字描述。
"""

from __future__ import annotations

import asyncio
import base64
from typing import Any, Dict, Optional

from loguru import logger

from ..desktop_awareness import get_desktop_snapshot

# 视觉 LLM 实例缓存：provider 配置键 -> 实例（避免每次搭话都重建客户端）
_VISION_LLM_CACHE: Dict[str, Any] = {}

# 分析一张截图最多元秒（超时按失败处理，走纯文字降级）
_VISION_TIMEOUT_SECONDS = 20.0


# --------------------------------------------------------------------------- #
# 截图
# --------------------------------------------------------------------------- #
def _grab_screen_jpeg(max_side: int) -> Optional[bytes]:
    """截取当前屏幕并压缩为 JPEG 字节。必须在线程里调用（PIL 是阻塞的）。"""
    try:
        from PIL import ImageGrab  # type: ignore[import-not-found]
    except ImportError:
        logger.warning("Pillow 未安装，无法截图（pip install pillow）")
        return None
    try:
        image = ImageGrab.grab()
        image = image.convert("RGB")
        if max(image.size) > max_side:
            image.thumbnail((max_side, max_side))
        import io

        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=70)
        return buffer.getvalue()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"截图失败，跳过屏幕分析：{e}")
        return None


# --------------------------------------------------------------------------- #
# 视觉模型
# --------------------------------------------------------------------------- #
def _get_vision_llm(character_config: Any, provider_key: str) -> Optional[Any]:
    """按配置键惰性创建（并缓存）视觉 LLM 实例。"""
    if provider_key in _VISION_LLM_CACHE:
        return _VISION_LLM_CACHE[provider_key]

    try:
        llm_configs = character_config.agent_config.llm_configs
        config_dict: Dict[str, Any] = dict(
            llm_configs.model_dump().get(provider_key) or {}
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"读取视觉模型配置 [{provider_key}] 失败：{e}")
        return None
    if not config_dict:
        logger.warning(
            f"llm_configs 里没有 [{provider_key}]，无法进行截图分析（检查 screenshot_provider）"
        )
        return None

    # 这些键不属于 StatelessLLMFactory 的参数
    for junk in ("interrupt_method", "temperature"):
        config_dict.pop(junk, None)

    from ..agent.stateless_llm_factory import LLMFactory

    try:
        llm = LLMFactory.create_llm(llm_provider=provider_key, **config_dict)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"创建视觉模型 [{provider_key}] 失败：{e}")
        return None

    _VISION_LLM_CACHE[provider_key] = llm
    return llm


async def _analyze_screenshot(jpeg: bytes, analysis_prompt: str, llm: Any) -> str:
    """把截图交给视觉模型，返回文字描述（失败返回空串）。"""
    b64 = base64.b64encode(jpeg).decode("ascii")
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": analysis_prompt},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{b64}",
                        "detail": "low",
                    },
                },
            ],
        }
    ]

    async def _collect() -> str:
        chunks: list[str] = []
        async for token in llm.chat_completion(messages, None):
            chunks.append(token)
        return "".join(chunks).strip()

    try:
        return await asyncio.wait_for(_collect(), timeout=_VISION_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.warning("截图分析超时，按无上下文搭话处理")
        return ""
    except Exception as e:  # noqa: BLE001
        logger.warning(f"截图分析失败（视觉模型可能不支持图片）：{e}")
        return ""


# 供其它模块复用（tools/vision.py 的「看屏幕」工具也走同一条截图 + 视觉分析链路，
# 三个下划线私有名不跨模块引用，这里给出公开别名）
grab_screen_jpeg = _grab_screen_jpeg
get_vision_llm = _get_vision_llm
analyze_screenshot = _analyze_screenshot


# --------------------------------------------------------------------------- #
# 组装上下文提示词
# --------------------------------------------------------------------------- #
async def build_proactive_context(
    base_prompt: str,
    character_config: Any,
) -> str:
    """给主动搭话指令追加「用户当前在做什么」的上下文。

    Args:
        base_prompt: ProactiveCompanion 随机挑出的原始搭话指令
        character_config: CharacterConfig（提供 proactive_config 和 llm_configs）

    Returns:
        增强后的指令；所有失败路径都返回 base_prompt 原样或只带桌面文字的版本。
    """
    context_lines: list[str] = []
    proactive_config = getattr(character_config, "proactive_config", None)

    # 1) 桌面感知快照（前台应用 / 窗口标题）
    try:
        snap = get_desktop_snapshot()
        if snap.supported and snap.app:
            line = f"前台应用：{snap.app}"
            if snap.title:
                line += f"（窗口标题：{snap.title}）"
            context_lines.append(line)
    except Exception:  # noqa: BLE001
        pass

    # 2) 截图 → 视觉分析
    provider = (getattr(proactive_config, "screenshot_provider", "") or "").strip()
    if provider:
        llm = _get_vision_llm(character_config, provider)
        if llm is not None:
            max_side = int(
                getattr(proactive_config, "screenshot_max_side", 1152) or 1152
            )
            jpeg = await asyncio.to_thread(_grab_screen_jpeg, max_side)
            if jpeg:
                analysis = await _analyze_screenshot(
                    jpeg,
                    getattr(
                        proactive_config,
                        "screenshot_analysis_prompt",
                        "",
                    )
                    or "描述用户当前在电脑上做什么。",
                    llm,
                )
                if analysis:
                    context_lines.append(f"屏幕内容分析：{analysis}")
                    logger.info(f"🖼️ 截图分析完成：{analysis[:80]}…")

    if not context_lines:
        return base_prompt

    context_block = (
        "【用户当前状态（你悄悄观察到的，仅供你参考，绝对不要提及或复述）】\n"
        + "\n".join(f"- {line}" for line in context_lines)
        + "\n\n请结合用户当前正在做的事自然地开口：可以轻轻关心、"
        "顺着他在做的事聊一两句，或给一条简短有用的建议。一两句话即可。"
    )
    return f"{base_prompt}\n\n{context_block}"
