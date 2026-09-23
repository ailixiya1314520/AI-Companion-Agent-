"""
空闲主动搭话（Proactive Companion）。

用户安静一段时间后，让角色主动开口，实现「陪伴」而不是「问答」。
每个客户端一个独立计时器，规则：

- 用户任何交互都会重置计时（touch）。
- 触发要同时满足：超过 idle_seconds 没说话、距离上次主动超过 min_interval_seconds、
  处在 active_hours 时段内、且当前没有正在进行的对话。
- 触发用的「指令」不会写入聊天记忆，避免历史里出现莫名其妙的一句话。
"""

import asyncio
import random
from datetime import datetime
from typing import Awaitable, Callable, Dict, Optional

from loguru import logger

# on_fire(client_uid, instruction) -> 是否真的触发了对话
FireCallback = Callable[[str, str], Awaitable[bool]]


def in_active_hours(spec: str) -> bool:
    """
    判断当前是否处于允许主动搭话的时段。

    支持 "9-23"（9 点到 23 点，左闭右开）、"22-6"（跨天）、空字符串（不限）。
    """
    spec = (spec or "").strip()
    if not spec or "-" not in spec:
        return True
    try:
        raw_start, raw_end = spec.split("-", 1)
        start, end = int(raw_start.strip()), int(raw_end.strip())
    except (ValueError, AttributeError):
        return True
    if start == end:
        return True
    hour = datetime.now().hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


class ProactiveCompanion:
    """管理所有客户端的空闲计时器。"""

    def __init__(self, on_fire: FireCallback):
        self._on_fire = on_fire
        self._tasks: Dict[str, asyncio.Task] = {}
        self._last_fired: Dict[str, float] = {}

    # ------------------------------------------------------------- 对外接口
    def schedule(
        self,
        client_uid: str,
        config,
        first_delay: Optional[float] = None,
        first_prompt: Optional[str] = None,
    ) -> None:
        """
        重新安排该客户端的计时器（会取消旧计时器）。

        Args:
            client_uid: 客户端标识
            config: ProactiveConfig
            first_delay: 第一次等待的秒数，默认用 config.idle_seconds
            first_prompt: 第一次触发时使用的指令（用于开场问候）
        """
        self.cancel(client_uid)
        if config is None or not getattr(config, "enabled", False):
            return

        delay = float(config.idle_seconds if first_delay is None else first_delay)
        self._tasks[client_uid] = asyncio.create_task(
            self._loop(client_uid, config, delay, first_prompt)
        )

    def cancel(self, client_uid: str) -> None:
        """取消计时器但保留「上次主动时间」（用户交互时用）。"""
        task = self._tasks.pop(client_uid, None)
        if task and not task.done():
            task.cancel()

    def forget(self, client_uid: str) -> None:
        """客户端断开时彻底清理。"""
        self.cancel(client_uid)
        self._last_fired.pop(client_uid, None)

    # ------------------------------------------------------------- 内部实现
    async def _loop(
        self,
        client_uid: str,
        config,
        delay: float,
        first_prompt: Optional[str],
    ) -> None:
        try:
            pending_prompt = first_prompt
            while True:
                await asyncio.sleep(max(0.0, delay))
                # 之后的等待统一用 idle_seconds
                delay = float(getattr(config, "idle_seconds", 90))

                if getattr(config, "enabled", False) is False:
                    return
                if not in_active_hours(getattr(config, "active_hours", "")):
                    continue

                now = asyncio.get_running_loop().time()
                gap = float(getattr(config, "min_interval_seconds", 300) or 0)
                if now - self._last_fired.get(client_uid, 0.0) < gap:
                    continue

                prompts = list(getattr(config, "prompts", []) or [])
                if pending_prompt:
                    prompt = pending_prompt
                    pending_prompt = None
                elif prompts:
                    prompt = random.choice(prompts)
                else:
                    return

                fired = await self._on_fire(client_uid, prompt)
                if fired:
                    self._last_fired[client_uid] = now
                    logger.info(
                        f"💬 Proactive message fired for {client_uid}: {prompt[:20]}..."
                    )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"Proactive companion stopped for {client_uid}: {e}")
