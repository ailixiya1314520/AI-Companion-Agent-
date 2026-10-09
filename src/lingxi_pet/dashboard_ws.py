# FILE: src/lingxi_pet/dashboard_ws.py
"""状态面板的实时推送通道（``/ws/dashboard``）。

用 WebSocket 广播代替面板的 30 秒轮询：

- 连接建立后，把 affinity / pet_mood / xp 三个子系统的事件监听器统一挂上；
- 任意子系统发生变化（好感度加减、情绪切换、XP / 升级）时，
  向所有已连接的面板客户端推送 ``{"type": "batch", "events": [...]}``；
- 事件源回调可能在**其他线程**触发（后台调度线程），
  统一经 ``loop.call_soon_threadsafe`` 转回事件循环再发送；
- 每 25 秒发一次心跳 ``{"type": "ping"}``，防止中间层断开空闲连接；
- 面板收到事件后自行节流刷新（前端逻辑见 dashboard_page.py）。

Fork 新增模块，对外只暴露 :func:`dashboard_ws_endpoint`。
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Dict, List, Set

from fastapi import WebSocket
from loguru import logger
from starlette.websockets import WebSocketDisconnect

# 已连接的面板客户端
_sockets: Set[WebSocket] = set()

# 跨线程事件队列（由 listener 在任意线程 append，flusher 在事件循环里 drain）
_pending: List[Dict[str, Any]] = []
_pending_lock = threading.Lock()

_loop: asyncio.AbstractEventLoop | None = None
_flusher_task: asyncio.Task | None = None  # type: ignore[type-arg]
_listeners_installed = False

# 心跳周期（秒）
_HEARTBEAT = 25.0
# 批量冲刷周期（秒）
_FLUSH_INTERVAL = 0.4


# --------------------------------------------------------------------------- #
# 事件入口（线程安全）
# --------------------------------------------------------------------------- #
def _enqueue(event: Dict[str, Any]) -> None:
    """任意线程调用：把事件安全地送进事件循环。"""
    if _loop is None or not _sockets:
        return

    def _put() -> None:
        with _pending_lock:
            _pending.append(event)

    try:
        _loop.call_soon_threadsafe(_put)
    except RuntimeError:  # 事件循环已关闭（进程退出）
        pass


def _on_affinity_event(persona_id: str, payload: Dict[str, Any]) -> None:
    _enqueue({"source": "affinity", "persona_id": persona_id, "data": payload})


def _on_mood_event(persona_id: str, state: Any) -> None:
    try:
        data = state.to_dict()
    except Exception:  # noqa: BLE001
        data = {}
    _enqueue({"source": "mood", "persona_id": persona_id, "data": data})


def _on_xp_event(persona_id: str, payload: Dict[str, Any]) -> None:
    _enqueue({"source": "xp", "persona_id": persona_id, "data": payload})


def _install_listeners() -> None:
    """把三个子系统的事件监听器挂上（进程内只挂一次）。"""
    global _listeners_installed
    if _listeners_installed:
        return
    _listeners_installed = True
    try:
        from .affinity import add_listener as aff_add

        aff_add(_on_affinity_event)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"dashboard_ws: affinity listener 挂载失败: {e}")
    try:
        from .pet_mood import get_pet_mood_machine

        get_pet_mood_machine().add_listener(_on_mood_event)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"dashboard_ws: mood listener 挂载失败: {e}")
    try:
        from .xp_system import get_xp_system

        get_xp_system().add_listener(_on_xp_event)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"dashboard_ws: xp listener 挂载失败: {e}")


# --------------------------------------------------------------------------- #
# 广播任务
# --------------------------------------------------------------------------- #
async def _flusher() -> None:
    """事件循环里的常驻任务：定期把待发事件批量推给所有面板客户端。"""
    import time

    last_heartbeat = 0.0
    while True:
        try:
            await asyncio.sleep(_FLUSH_INTERVAL)
            now = time.monotonic()

            events: List[Dict[str, Any]] = []
            with _pending_lock:
                while _pending:
                    events.append(_pending.pop(0))

            dead: List[WebSocket] = []
            for ws in list(_sockets):
                try:
                    if events:
                        await ws.send_json({"type": "batch", "events": events})
                    if now - last_heartbeat >= _HEARTBEAT:
                        await ws.send_json({"type": "ping"})
                except Exception:  # noqa: BLE001
                    dead.append(ws)
            for ws in dead:
                _sockets.discard(ws)
                logger.debug("dashboard_ws: 客户端断开，已移出广播列表")
            if _sockets and now - last_heartbeat >= _HEARTBEAT:
                last_heartbeat = now
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning(f"dashboard_ws: flusher 异常: {e}")


# --------------------------------------------------------------------------- #
# WebSocket 端点（由 routes.py 挂到 /ws/dashboard）
# --------------------------------------------------------------------------- #
async def dashboard_ws_endpoint(websocket: WebSocket) -> None:
    global _loop, _flusher_task

    await websocket.accept()
    if _loop is None:
        _loop = asyncio.get_running_loop()
    if _flusher_task is None or _flusher_task.done():
        _flusher_task = asyncio.create_task(_flusher())

    _install_listeners()
    _sockets.add(websocket)
    logger.info(f"dashboard_ws: 面板已连接（当前 {len(_sockets)} 个客户端）")

    try:
        await websocket.send_json({"type": "hello", "heartbeat": _HEARTBEAT})
        # 等待断开；客户端可发 "ping"，回 "pong"（协议层心跳备用）
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        logger.debug(f"dashboard_ws: 连接异常退出: {e}")
    finally:
        _sockets.discard(websocket)
        logger.info(f"dashboard_ws: 面板已断开（剩余 {len(_sockets)} 个客户端）")


__all__ = ["dashboard_ws_endpoint"]
