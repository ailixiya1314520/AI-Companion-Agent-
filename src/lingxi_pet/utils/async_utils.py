"""异步相关的小工具。"""

import asyncio
import inspect
from typing import Any

from loguru import logger


def fire_and_forget(result: Any) -> None:
    """把回调返回的协程调度到事件循环，避免「coroutine was never awaited」被丢弃。

    监听器/钩子有时是同步函数、有时是 ``async def``。同步调用一个 async 函数
    只会得到一个从未被 await 的协程对象，副作用（例如给前端广播消息）会静默
    丢失。这里统一处理：

    - 返回值不是 awaitable：什么都不做；
    - 有正在运行的事件循环：``loop.create_task`` 后台执行；
    - 没有事件循环（同步上下文）：用 ``asyncio.run`` 直接跑完。
    """
    if not inspect.isawaitable(result):
        return

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        try:
            asyncio.run(_await_safely(result))
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"fire_and_forget 同步执行失败: {exc}")
        return

    loop.create_task(_await_safely(result))


async def _await_safely(result: Any) -> None:
    """执行 awaitable 并吞掉异常（回调里的错误不应打断主流程）。"""
    try:
        await result
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"fire_and_forget 执行回调失败: {exc}")
