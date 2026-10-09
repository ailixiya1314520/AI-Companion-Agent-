import asyncio
import json
import random
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, TypedDict

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect
from loguru import logger

from .affinity import bind_affinity_to_context
from .agent.output_types import Actions
from .bond_behavior import apply_motion_bias, pick_tap_reaction
from .chat_group import (
    ChatGroupManager,
    broadcast_to_group,
    handle_client_disconnect,
    handle_group_operation,
)
from .config_manager.utils import scan_bg_directory, scan_config_alts_directory
from .conversations.conversation_handler import (
    handle_conversation_trigger,
    handle_group_interrupt,
    handle_individual_interrupt,
    trigger_proactive_conversation,
)
from .conversations.proactive import ProactiveCompanion
from .conversations.proactive_context import build_proactive_context
from .history_store import (
    create_new_history,
    delete_history,
    get_history,
    get_history_list,
)
from .language_settings import bind_language_to_context
from .message_handler import message_handler
from .pet_mood import PetMood, get_pet_mood_machine
from .runtime_context import RuntimeContext
from .utils.stream_audio import prepare_audio_payload
from .xp_system import get_xp_system

if TYPE_CHECKING:
    from .server import WebSocketServer


class MessageType(Enum):
    """Enum for WebSocket message types"""

    GROUP = ["add-client-to-group", "remove-client-from-group"]
    HISTORY = [
        "fetch-history-list",
        "fetch-and-set-history",
        "create-new-history",
        "delete-history",
    ]
    CONVERSATION = ["mic-audio-end", "text-input", "ai-speak-signal"]
    CONFIG = ["fetch-configs", "switch-config"]
    CONTROL = ["interrupt-signal", "audio-play-start"]
    DATA = ["mic-audio-data"]


class WSMessage(TypedDict, total=False):
    """Type definition for WebSocket messages"""

    type: str
    action: Optional[str]
    text: Optional[str]
    audio: Optional[List[float]]
    images: Optional[List[str]]
    history_uid: Optional[str]
    file: Optional[str]
    display_text: Optional[dict]


class WsGateway:
    """Handles WebSocket connections and message routing"""

    # 这些消息代表「用户还在活动」，会重置空闲主动搭话的计时器
    USER_ACTIVITY_TYPES = {
        "text-input",
        "mic-audio-data",
        "mic-audio-end",
        "raw-audio-data",
        "ai-speak-signal",
        "interrupt-signal",
    }

    def __init__(
        self, server_instance: "WebSocketServer", default_context_cache: RuntimeContext
    ):
        """Initialize the WebSocket handler with default context and server instance."""
        self.server = server_instance
        self.client_connections: Dict[str, WebSocket] = {}
        self.client_contexts: Dict[str, RuntimeContext] = {}
        # 二级展示端（如 /pet/chat 独立聊天窗）：只收发文本，不播语音不驱动作
        self.secondary_clients: set = set()
        self.chat_group_manager = ChatGroupManager()
        self.current_conversation_tasks: Dict[str, Optional[asyncio.Task]] = {}
        self.default_context_cache = default_context_cache
        self.received_data_buffers: Dict[str, np.ndarray] = {}
        self._message_handlers = self._init_message_handlers()
        # 空闲主动搭话
        # 自进化人格闭环：prompt 选优器（默认纯随机）—— 由 PersonalityLoop 提供
        # 上下文相关的「挑出最适合当前人格的 prompt」能力
        self.proactive = ProactiveCompanion(
            on_fire=self._on_proactive_fire,
            prompt_selector=self._select_proactive_prompt,
        )
        self._last_proactive_touch: Dict[str, float] = {}
        # 点击模型时最近一次下发的动作组：连续两次不重复，手感更明显
        self._last_tap_motion: Dict[str, str] = {}

        # 把桌宠情绪 / XP 升级事件广播到业务前端（让前端 Live2D 切表情 / 触发粒子）
        self._register_event_broadcasts()

    def _init_message_handlers(self) -> Dict[str, Callable]:
        """Initialize message type to handler mapping"""
        return {
            "add-client-to-group": self._handle_group_operation,
            "remove-client-from-group": self._handle_group_operation,
            "request-group-info": self._handle_group_info,
            "fetch-history-list": self._handle_history_list_request,
            "fetch-and-set-history": self._handle_fetch_history,
            "create-new-history": self._handle_create_history,
            "delete-history": self._handle_delete_history,
            "interrupt-signal": self._handle_interrupt,
            "mic-audio-data": self._handle_audio_data,
            "mic-audio-end": self._handle_conversation_trigger,
            "raw-audio-data": self._handle_raw_audio_data,
            "text-input": self._handle_conversation_trigger,
            "ai-speak-signal": self._handle_conversation_trigger,
            "fetch-configs": self._handle_fetch_configs,
            "switch-config": self._handle_config_switch,
            "fetch-backgrounds": self._handle_fetch_backgrounds,
            "audio-play-start": self._handle_audio_play_start,
            # 前端「摸头 / 喂食 / 投喂完成专注时长」等桌宠事件
            "pet-event": self._handle_pet_event,
        }

    # ----------------------------------------------------- 桌宠事件广播
    _EVENTS_REGISTERED = False  # 类级别标志，避免重复注册到模块级单例

    def _register_event_broadcasts(self) -> None:
        """注册桌宠情绪 / XP 事件的全局监听器。

        这些事件触发时，会向当前所有已连上 /client-ws 的业务前端广播对应消息，
        让前端负责切 Live2D 表情 / 触发粒子 / 弹经验值提示等。

        由于 pet_mood / xp_system 都是模块级单例，整进程只需要注册一次。
        """
        if WsGateway._EVENTS_REGISTERED:
            return
        WsGateway._EVENTS_REGISTERED = True
        get_pet_mood_machine().add_listener(self._on_pet_mood_change)
        get_xp_system().add_listener(self._on_xp_event)

    async def _on_pet_mood_change(self, persona_id: str, state) -> None:
        """桌宠情绪变化：广播给该 persona_id 当前所有业务前端。"""
        payload = {
            "type": "pet-mood",
            "persona_id": persona_id,
            "mood": state.mood.value
            if hasattr(state.mood, "value")
            else str(state.mood),
            "expression": getattr(state, "expression_hint", None)
            or getattr(state.mood, "expression_hint", None),
            "reason": state.reason,
            "ts": state.last_event_ts,
        }
        await self._broadcast_to_clients_with_persona_id(persona_id, payload)

    async def _on_xp_event(self, persona_id: str, payload: Dict[str, Any]) -> None:
        """XP / 等级 / 成就事件：广播给业务前端。"""
        # payload 由 xp_system.record_event 返回，结构稳定：
        #   event / xp_delta / new_total / level / previous_level /
        #   level_up / achievements_unlocked / achievements_total
        message = {"type": "xp-event", "persona_id": persona_id, **payload}
        await self._broadcast_to_clients_with_persona_id(persona_id, message)

    async def _broadcast_to_clients_with_persona_id(
        self, persona_id: str, message: Dict[str, Any]
    ) -> None:
        """把消息广播给当前连接到 /client-ws 且上下文角色为 persona_id 的所有前端。"""
        text = json.dumps(message, ensure_ascii=False)
        for client_uid, context in list(self.client_contexts.items()):
            try:
                if getattr(context.character_config, "persona_id", None) != persona_id:
                    continue
                ws = self.client_connections.get(client_uid)
                if ws is None:
                    continue
                await ws.send_text(text)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"Broadcast to client {client_uid} failed: {exc}")

    async def _trigger_random_motion(
        self, persona_id: str, area: Optional[str] = None
    ) -> Optional[str]:
        """挑一个动作组，用静默音频负载广播给该角色的所有前端，触发动作切换。

        Args:
            persona_id: 角色标识
            area: 点击到的部位（``"head"`` / ``"body"``，由前端上报的点击坐标算出）。
                给了部位就优先用 ``model_dict.json`` 的 ``tapMotions[部位]`` 按权重抽，
                摸头和戳身体的手感因此不同。

        返回实际下发的动作组名（无可用动作组时返回 None）。
        """
        try:
            context = self.default_context_cache
            live2d_model = getattr(context, "live2d_model", None)
            if live2d_model is None:
                return None
            # 注意：Live2dModel 上存 model_dict.json 里那条模型配置的属性叫
            # ``model_info``（``model_dict`` 是整份注册表文件名，不是属性）——
            # 之前这里读错了属性名，导致动作组永远取不到、点击毫无反应。
            model_dict = (
                getattr(live2d_model, "model_info", None)
                or getattr(live2d_model, "model_dict", None)
                or {}
            )
            if not isinstance(model_dict, dict):
                model_dict = {}
            available = getattr(live2d_model, "available_motion_groups", None) or set()

            def _usable(group: Any) -> bool:
                """动作组必须是模型文件里真实存在的，且不该用待机组做反馈。"""
                name = str(group or "").strip()
                if not name or name.lower() == "idle":
                    return False
                if available and name not in available:
                    return False
                return True

            # 1) 命中区域（tapMotions）优先，按权重展开成候选池
            pool: List[str] = []
            tap_motions: Dict[str, Dict[str, Any]] = model_dict.get("tapMotions") or {}
            area_key = (area or "").strip().lower()
            if area_key:
                for hit_area, mapping in tap_motions.items():
                    if area_key not in str(hit_area).lower():
                        continue
                    for group, weight in (mapping or {}).items():
                        if not _usable(group):
                            continue
                        try:
                            repeat = max(1, int(weight))
                        except (TypeError, ValueError):
                            repeat = 1
                        pool.extend([str(group)] * repeat)

            # 2) 没有命中区域配置：退回 motionMap 的标签动作组
            if not pool:
                motion_map: Dict[str, str] = model_dict.get("motionMap") or {}
                pool = [
                    g
                    for g in motion_map.values()
                    if _usable(g) and g.lower() != "talking"
                ]
            # 3) 连 motionMap 都没有：用模型自身提供的全部动作组
            if not pool:
                pool = [g for g in available if g.lower() not in {"idle", "talking"}]
            if not pool:
                return None

            # 羁绊档位行为包：按当前亲密度重新分配动作权重。
            # 模型里没有对应语义的动作时倍率恒为 1.0，等于没改动。
            level = self._bond_level(persona_id)
            if level:
                pool = apply_motion_bias(level, pool)

            # 连续两次不重复，避免连点时动作「卡住不动」
            last = self._last_tap_motion.get(persona_id)
            candidates = [g for g in pool if g != last] or pool
            group = random.choice(candidates)
            self._last_tap_motion[persona_id] = group

            payload = prepare_audio_payload(
                audio_path=None,
                display_text=None,
                actions=Actions(motion=[group]),
            )
            await self._broadcast_to_clients_with_persona_id(persona_id, payload)
            logger.info(
                f"pet tap ({area or 'random'}) -> trigger motion '{group}' "
                f"for conf {persona_id}"
            )
            return group
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"_trigger_random_motion failed: {exc}")
            return None

    def _bond_level(self, persona_id: str) -> Optional[str]:
        """当前羁绊档位名（档位行为包用）；未启用 / 已关闭行为包时返回 None。"""
        try:
            config = getattr(
                self.default_context_cache.character_config, "affinity_config", None
            )
            if config is None or not getattr(config, "enabled", True):
                return None
            if not getattr(config, "behavior_packs", True):
                return None
            from .affinity import get_affinity_manager

            return get_affinity_manager(persona_id, config).level_name
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"_bond_level failed: {exc}")
            return None

    async def _handle_pet_event(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """处理前端发来的桌宠事件（摸头 / 喂食 / 完成专注）。"""
        try:
            event_name = data.get("event") or "tap_pet"
            context = self.client_contexts.get(client_uid)
            if context is None:
                return
            persona_id = context.character_config.persona_id
            # 点击 / 摸头：先触发一个随机动作反馈（与 XP 开关无关）
            if event_name in {"tap_pet", "focus_minutes"}:
                area = data.get("area") if event_name == "tap_pet" else None
                await self._trigger_random_motion(persona_id, area=area)
                # 档位行为包：不同亲密度的摸头反馈口吻不同，
                # 通过已有的 pet-mood 广播带出去（前端拿来显示反应气泡）
                level = self._bond_level(persona_id)
                if level and event_name == "tap_pet":
                    reaction = pick_tap_reaction(level, area)
                    if reaction:
                        get_pet_mood_machine().set_mood(
                            persona_id, PetMood.HAPPY, reaction
                        )
            xp_config = getattr(context.character_config, "xp_config", None)
            if xp_config is None or not getattr(xp_config, "enabled", True):
                return
            extra: Dict[str, Any] = {}
            if event_name == "focus_minutes":
                minutes = int(data.get("minutes", 0) or 0)
                if minutes <= 0:
                    return
                extra["extra_xp"] = minutes * int(
                    getattr(xp_config, "focus_minute_xp", 1)
                )
            payload = get_xp_system().record_event(
                persona_id=context.character_config.persona_id,
                event_name=event_name
                if event_name in {"tap_pet", "focus_minutes"}
                else "tap_pet",
                config=xp_config,
                content=str(data.get("note", "")),
                **extra,
            )
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "xp-event",
                        "persona_id": context.character_config.persona_id,
                        **payload,
                    },
                    ensure_ascii=False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"_handle_pet_event failed: {exc}")

    async def handle_new_connection(
        self,
        websocket: WebSocket,
        client_uid: str,
        greeting: bool = True,
        schedule_proactive: bool = True,
        secondary_display: bool = False,
    ) -> None:
        """
        Handle new WebSocket connection setup

        Args:
            websocket: The WebSocket connection
            client_uid: Unique identifier for the client
            greeting: 是否安排开场问候（独立聊天窗等二级展示端传 False）
            schedule_proactive: 是否为本连接排空闲主动搭话（二级展示端传 False，
                避免桌宠主窗口 + 聊天窗双重计时导致搭话频率翻倍）

        Raises:
            Exception: If initialization fails
        """
        try:
            session_service_context = await self._init_service_context()

            await self._store_client_data(
                websocket, client_uid, session_service_context
            )

            # 二级展示端（独立聊天窗等）：登记后其对话音频会重定向给桌宠主窗口，
            # 保证「在聊天窗打字，桌宠照样开口说话 + 做动作」
            if secondary_display:
                self.secondary_clients.add(client_uid)

            await self._send_initial_messages(
                websocket, client_uid, session_service_context
            )

            # 好感度：把历史累积的关系状态注入本次会话的系统提示词
            bind_affinity_to_context(session_service_context)

            # 新接入的 4 个动态 prompt 模块：让开场就算不动也能合理生效
            try:
                from .desktop_awareness import (
                    bind_desktop_context_to_context as _bind_desktop,
                )
                from .pet_mood import bind_pet_mood_to_context as _bind_pet_mood
                from .reminder_scheduler import (
                    bind_reminders_to_context as _bind_reminders,
                )

                _bind_pet_mood(session_service_context)
                _bind_reminders(session_service_context)
                _bind_desktop(session_service_context)
                bind_language_to_context(session_service_context)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Initial dynamic prompt bindings failed: {e}")

            # 空闲主动搭话（含「开场问候」）；二级展示端（如独立聊天窗）不排，
            # 由桌宠主窗口统一负责
            if schedule_proactive:
                self._schedule_proactive(
                    client_uid, session_service_context, greeting=greeting
                )

            logger.info(f"Connection established for client {client_uid}")

        except Exception as e:
            logger.error(
                f"Failed to initialize connection for client {client_uid}: {e}"
            )
            await self._cleanup_failed_connection(client_uid)
            raise

    async def _cleanup_failed_connection(self, client_uid: str) -> None:
        """连接初始化失败时的兜底清理，防止残留半初始化状态。"""
        try:
            self.secondary_clients.discard(client_uid)
            self.client_connections.pop(client_uid, None)
            self.client_contexts.pop(client_uid, None)
            self.received_data_buffers.pop(client_uid, None)
            self.chat_group_manager.client_group_map.pop(client_uid, None)
            self._last_proactive_touch.pop(client_uid, None)
            task = self.current_conversation_tasks.pop(client_uid, None)
            if task is not None and not task.done():
                task.cancel()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"cleanup of failed connection {client_uid} error: {e}")

    async def _store_client_data(
        self,
        websocket: WebSocket,
        client_uid: str,
        session_service_context: RuntimeContext,
    ):
        """Store client data and initialize group status"""
        self.client_connections[client_uid] = websocket
        self.client_contexts[client_uid] = session_service_context
        self.received_data_buffers[client_uid] = np.array([])

        self.chat_group_manager.client_group_map[client_uid] = ""
        await self.send_group_update(websocket, client_uid)

    async def _send_initial_messages(
        self,
        websocket: WebSocket,
        client_uid: str,
        session_service_context: RuntimeContext,
    ):
        """Send initial connection messages to the client"""
        await websocket.send_text(
            json.dumps({"type": "full-text", "text": "Connection established"})
        )

        await websocket.send_text(
            json.dumps(
                {
                    "type": "set-model-and-conf",
                    "model_info": session_service_context.live2d_model.model_info,
                    "persona_name": session_service_context.character_config.persona_name,
                    "persona_id": session_service_context.character_config.persona_id,
                    "client_uid": client_uid,
                }
            )
        )

        # Send initial group status
        await self.send_group_update(websocket, client_uid)

        # Start microphone
        await websocket.send_text(json.dumps({"type": "control", "text": "start-mic"}))

    # ------------------------------------------------------- 空闲主动搭话
    def _schedule_proactive(
        self, client_uid: str, context: RuntimeContext, greeting: bool = False
    ) -> None:
        """安排（或重置）某个客户端的空闲主动搭话计时器。"""
        config = getattr(context.character_config, "proactive_config", None)
        if config is None:
            return

        # 群聊里不主动插话，避免打扰多人
        group = self.chat_group_manager.get_client_group(client_uid)
        if group and len(group.members) > 1:
            self.proactive.cancel(client_uid)
            return

        if greeting and getattr(config, "greeting_on_connect", False):
            self.proactive.schedule(
                client_uid,
                config,
                first_delay=float(getattr(config, "greeting_delay_seconds", 6)),
                first_prompt=getattr(config, "greeting_prompt", ""),
            )
        else:
            self.proactive.schedule(client_uid, config)

    def _touch_proactive(self, client_uid: str) -> None:
        """用户有交互时重置计时器（1 秒防抖，避免音频分片导致频繁重建任务）。"""
        try:
            now = asyncio.get_running_loop().time()
        except RuntimeError:
            return
        if now - self._last_proactive_touch.get(client_uid, 0.0) < 1.0:
            return
        self._last_proactive_touch[client_uid] = now

        context = self.client_contexts.get(client_uid)
        if context is not None:
            self._schedule_proactive(client_uid, context)

    def _select_proactive_prompt(self, client_uid: str, candidates: List[str]) -> str:
        """自进化人格闭环：用 :class:`PersonalityLoop` 上下文相关地挑 prompt。"""
        if not candidates:
            return ""
        context = self.client_contexts.get(client_uid)
        if context is None:
            return random.choice(candidates)
        try:
            from .personality_loop import get_personality_loop

            return get_personality_loop().select_proactive_prompt(
                persona_id=context.character_config.persona_id,
                character_config=context.character_config,
                candidates=candidates,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"_select_proactive_prompt fallback to random: {exc}")
            return random.choice(candidates)

    async def _on_proactive_fire(self, client_uid: str, prompt: str) -> bool:
        """计时器到点：真正发起一次主动搭话。"""
        websocket = self.client_connections.get(client_uid)
        context = self.client_contexts.get(client_uid)
        if websocket is None or context is None:
            return False

        # 正在说话就不要插嘴
        task = self.current_conversation_tasks.get(client_uid)
        if task and not task.done():
            return False

        group = self.chat_group_manager.get_client_group(client_uid)
        if group and len(group.members) > 1:
            return False

        # 上下文感知：截图 + 前台窗口 → 让搭话内容贴着用户当前在做的事
        try:
            prompt = await build_proactive_context(prompt, context.character_config)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"构建主动搭话上下文失败，使用原始指令：{e}")

        self.current_conversation_tasks[client_uid] = asyncio.create_task(
            trigger_proactive_conversation(
                context=context,
                # 主动搭话同样要同步到独立聊天窗（音频给桌宠，文字两边都有）
                websocket=self._wrap_secondary_send(websocket, client_uid, context),
                client_uid=client_uid,
                prompt=prompt,
                broadcast_func=self.server.broadcast,
            )
        )
        return True

    async def _init_service_context(self) -> RuntimeContext:
        """Initialize service context for a new session by cloning the default context"""
        session_service_context = RuntimeContext()
        await session_service_context.load_cache(
            config=self.default_context_cache.config.model_copy(deep=True),
            system_config=self.default_context_cache.system_config.model_copy(
                deep=True
            ),
            character_config=self.default_context_cache.character_config.model_copy(
                deep=True
            ),
            live2d_model=self.default_context_cache.live2d_model,
            asr_engine=self.default_context_cache.asr_engine,
            tts_engine=self.default_context_cache.tts_engine,
            vad_engine=self.default_context_cache.vad_engine,
            agent_engine=self.default_context_cache.agent_engine,
            translate_engine=self.default_context_cache.translate_engine,
        )
        return session_service_context

    async def handle_websocket_communication(
        self, websocket: WebSocket, client_uid: str
    ) -> None:
        """
        Handle ongoing WebSocket communication

        Args:
            websocket: The WebSocket connection
            client_uid: Unique identifier for the client
        """
        try:
            while True:
                try:
                    data = await websocket.receive_json()
                    message_handler.handle_message(client_uid, data)
                    await self._route_message(websocket, client_uid, data)
                except WebSocketDisconnect:
                    raise
                except json.JSONDecodeError:
                    logger.error("Invalid JSON received")
                    continue
                except Exception as e:
                    logger.error(f"Error processing message: {e}")
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": str(e)})
                    )
                    continue

        except WebSocketDisconnect:
            logger.info(f"Client {client_uid} disconnected")
            raise
        except Exception as e:
            logger.error(f"Fatal error in WebSocket communication: {e}")
            raise

    async def _route_message(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """
        Route incoming message to appropriate handler

        Args:
            websocket: The WebSocket connection
            client_uid: Client identifier
            data: Message data
        """
        msg_type = data.get("type")
        if not msg_type:
            logger.warning("Message received without type")
            return

        # 用户还有在互动 —— 重置空闲主动搭话的计时
        if msg_type in self.USER_ACTIVITY_TYPES:
            self._touch_proactive(client_uid)

        handler = self._message_handlers.get(msg_type)
        if handler:
            await handler(websocket, client_uid, data)
        else:
            if msg_type != "frontend-playback-complete":
                logger.warning(f"Unknown message type: {msg_type}")

    async def _handle_group_operation(
        self, websocket: WebSocket, client_uid: str, data: dict
    ) -> None:
        """Handle group-related operations"""
        operation = data.get("type")
        target_uid = data.get(
            "invitee_uid" if operation == "add-client-to-group" else "target_uid"
        )

        await handle_group_operation(
            operation=operation,
            client_uid=client_uid,
            target_uid=target_uid,
            chat_group_manager=self.chat_group_manager,
            client_connections=self.client_connections,
            send_group_update=self.send_group_update,
        )

    async def handle_disconnect(self, client_uid: str) -> None:
        """Handle client disconnection"""
        group = self.chat_group_manager.get_client_group(client_uid)
        if group:
            await handle_group_interrupt(
                group_id=group.group_id,
                heard_response="",
                current_conversation_tasks=self.current_conversation_tasks,
                chat_group_manager=self.chat_group_manager,
                client_contexts=self.client_contexts,
                broadcast_to_group=self.broadcast_to_group,
            )

        await handle_client_disconnect(
            client_uid=client_uid,
            chat_group_manager=self.chat_group_manager,
            client_connections=self.client_connections,
            send_group_update=self.send_group_update,
        )

        # Clean up other client data
        self.proactive.forget(client_uid)
        self._last_proactive_touch.pop(client_uid, None)
        self.secondary_clients.discard(client_uid)
        self.client_connections.pop(client_uid, None)
        self.client_contexts.pop(client_uid, None)
        self.received_data_buffers.pop(client_uid, None)
        if client_uid in self.current_conversation_tasks:
            task = self.current_conversation_tasks[client_uid]
            if task and not task.done():
                task.cancel()
            self.current_conversation_tasks.pop(client_uid, None)

        logger.info(f"Client {client_uid} disconnected")
        message_handler.cleanup_client(client_uid)

    async def broadcast_to_group(
        self, group_members: list[str], message: dict, exclude_uid: str = None
    ) -> None:
        """Broadcasts a message to group members"""
        await broadcast_to_group(
            group_members=group_members,
            message=message,
            client_connections=self.client_connections,
            exclude_uid=exclude_uid,
        )

    async def send_group_update(self, websocket: WebSocket, client_uid: str):
        """Sends group information to a client"""
        group = self.chat_group_manager.get_client_group(client_uid)
        if group:
            current_members = self.chat_group_manager.get_group_members(client_uid)
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "group-update",
                        "members": current_members,
                        "is_owner": group.owner_uid == client_uid,
                    }
                )
            )
        else:
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "group-update",
                        "members": [],
                        "is_owner": False,
                    }
                )
            )

    async def _handle_interrupt(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle conversation interruption"""
        heard_response = data.get("text", "")
        context = self.client_contexts[client_uid]
        group = self.chat_group_manager.get_client_group(client_uid)

        if group and len(group.members) > 1:
            await handle_group_interrupt(
                group_id=group.group_id,
                heard_response=heard_response,
                current_conversation_tasks=self.current_conversation_tasks,
                chat_group_manager=self.chat_group_manager,
                client_contexts=self.client_contexts,
                broadcast_to_group=self.broadcast_to_group,
            )
        else:
            await handle_individual_interrupt(
                client_uid=client_uid,
                current_conversation_tasks=self.current_conversation_tasks,
                context=context,
                heard_response=heard_response,
            )

    async def _handle_history_list_request(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle request for chat history list"""
        context = self.client_contexts[client_uid]
        histories = get_history_list(context.character_config.persona_id)
        await websocket.send_text(
            json.dumps({"type": "history-list", "histories": histories})
        )

    async def _handle_fetch_history(
        self, websocket: WebSocket, client_uid: str, data: dict
    ):
        """Handle fetching and setting specific chat history"""
        history_uid = data.get("history_uid")
        if not history_uid:
            return

        context = self.client_contexts[client_uid]
        # Update history_uid in service context
        context.history_uid = history_uid
        context.agent_engine.set_memory_from_history(
            persona_id=context.character_config.persona_id,
            history_uid=history_uid,
        )

        messages = [
            msg
            for msg in get_history(
                context.character_config.persona_id,
                history_uid,
            )
            if msg["role"] != "system"
        ]
        await websocket.send_text(
            json.dumps({"type": "history-data", "messages": messages})
        )

    async def _handle_create_history(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle creation of new chat history"""
        context = self.client_contexts[client_uid]
        history_uid = create_new_history(context.character_config.persona_id)
        if history_uid:
            context.history_uid = history_uid
            context.agent_engine.set_memory_from_history(
                persona_id=context.character_config.persona_id,
                history_uid=history_uid,
            )
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "new-history-created",
                        "history_uid": history_uid,
                    }
                )
            )

    async def _handle_delete_history(
        self, websocket: WebSocket, client_uid: str, data: dict
    ):
        """Handle deletion of chat history"""
        history_uid = data.get("history_uid")
        if not history_uid:
            return

        context = self.client_contexts[client_uid]
        success = delete_history(
            context.character_config.persona_id,
            history_uid,
        )
        await websocket.send_text(
            json.dumps(
                {
                    "type": "history-deleted",
                    "success": success,
                    "history_uid": history_uid,
                }
            )
        )
        if history_uid == context.history_uid:
            context.history_uid = None

    async def _handle_audio_data(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle incoming audio data"""
        audio_data = data.get("audio", [])
        if audio_data:
            self.received_data_buffers[client_uid] = np.append(
                self.received_data_buffers[client_uid],
                np.array(audio_data, dtype=np.float32),
            )

    async def _handle_raw_audio_data(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle incoming raw audio data for VAD processing"""
        context = self.client_contexts[client_uid]
        chunk = data.get("audio", [])
        if chunk:
            for audio_bytes in context.vad_engine.detect_speech(chunk):
                if audio_bytes == b"<|PAUSE|>":
                    await websocket.send_text(
                        json.dumps({"type": "control", "text": "interrupt"})
                    )
                elif audio_bytes == b"<|RESUME|>":
                    pass
                elif len(audio_bytes) > 1024:
                    # Detected audio activity (voice)
                    self.received_data_buffers[client_uid] = np.append(
                        self.received_data_buffers[client_uid],
                        np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32),
                    )
                    await websocket.send_text(
                        json.dumps({"type": "control", "text": "mic-audio-end"})
                    )

    def _group_connections(self, context: "RuntimeContext"):
        """同角色（persona_id）的所有连接：[(client_uid, websocket), ...]。"""
        persona_id = getattr(context.character_config, "persona_id", None)
        result = []
        for client_uid, ctx in list(self.client_contexts.items()):
            if getattr(ctx.character_config, "persona_id", None) != persona_id:
                continue
            ws = self.client_connections.get(client_uid)
            if ws is not None:
                result.append((client_uid, ws))
        return result

    def _primary_connections(self, context: "RuntimeContext") -> List[WebSocket]:
        """同角色（persona_id）的「主前端」连接列表（桌宠窗口，排除二级展示端）。"""
        return [
            ws
            for client_uid, ws in self._group_connections(context)
            if client_uid not in self.secondary_clients
        ]

    def _sync_targets(
        self, context: "RuntimeContext", client_uid: str, msg_type: str
    ) -> List[WebSocket]:
        """算出一条消息该同步给哪些连接 —— 「桌宠 + 对话框」保持一致的显示。

        规则：
        - audio（语音 + 字幕 + 动作）：请求方 + 所有二级展示端（聊天窗，
          不播音频只显示文字）+（请求方是聊天窗时）主前端（桌宠，出声 + 动作）。
          这样「在聊天窗打字」和「在桌宠打字」两种入口，两边都能看到文字，
          同时只有桌宠会真的出声，不会双重播放。
        - user-input-transcription（用户这句话）：同步给同角色所有连接，
          否则从一个窗口打字时，另一个窗口的对话看起来是单边的。
        - 链路信号（合成完成 / 对话链起止）：同步给主前端，让桌宠字幕状态机
          正确起止；聊天窗收到 backend-synth-complete 后会回 playback-complete。
        - 其余消息（初始配置、播放字幕等）：只发给请求方。
        """
        group = self._group_connections(context)
        requester_is_secondary = client_uid in self.secondary_clients
        targets: List[WebSocket] = []
        for uid, ws in group:
            if uid == client_uid:
                targets.append(ws)  # 请求方永远收
                continue
            is_secondary = uid in self.secondary_clients
            if msg_type == "audio":
                # 聊天窗（二级）始终同步文字；请求方是聊天窗时，桌宠也要收（出声 + 动作）
                if is_secondary or requester_is_secondary:
                    targets.append(ws)
            elif msg_type == "user-input-transcription":
                targets.append(ws)  # 用户说了什么，两个窗口都要显示
            elif msg_type in ("backend-synth-complete", "control", "media-player"):
                if not is_secondary:
                    # 链路信号 / 音乐播放交给桌宠主窗口
                    targets.append(ws)
        return targets

    def _wrap_secondary_send(
        self, websocket: WebSocket, client_uid: str, context: "RuntimeContext"
    ):
        """发送代理：按类型把消息同步给「桌宠 + 对话框」两个窗口。"""
        handler = self

        class _GroupSendProxy:
            def __getattr__(self, name):
                return getattr(websocket, name)

            async def send_text(self, data: str) -> None:
                try:
                    payload = json.loads(data)
                    msg_type = payload.get("type")
                except Exception:
                    await websocket.send_text(data)
                    return
                targets = handler._sync_targets(context, client_uid, msg_type)
                if not targets:
                    targets = [websocket]
                for ws in targets:
                    try:
                        await ws.send_text(data)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(f"消息同步失败({msg_type}): {exc}")

        return _GroupSendProxy()

    async def _handle_conversation_trigger(
        self, websocket: WebSocket, client_uid: str, data: dict
    ) -> None:
        """Handle triggers that start a conversation, passing the broadcast function."""
        context = self.client_contexts[client_uid]
        # 让「桌宠窗口」和「独立对话框」始终同步显示同一段对话：
        # 音频/动作同步给桌宠，文字同步给两边（详见 _sync_targets）
        effective_ws = self._wrap_secondary_send(websocket, client_uid, context)
        await handle_conversation_trigger(
            msg_type=data.get("type", ""),
            data=data,
            client_uid=client_uid,
            context=context,
            websocket=effective_ws,
            client_contexts=self.client_contexts,
            client_connections=self.client_connections,
            chat_group_manager=self.chat_group_manager,
            received_data_buffers=self.received_data_buffers,
            current_conversation_tasks=self.current_conversation_tasks,
            broadcast_to_group=self.broadcast_to_group,
            broadcast_func=self.server.broadcast,  # Pass the broadcast method
        )

    async def _handle_fetch_configs(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle fetching available configurations"""
        context = self.client_contexts[client_uid]
        config_files = scan_config_alts_directory(context.system_config.config_alts_dir)
        await websocket.send_text(
            json.dumps({"type": "config-files", "configs": config_files})
        )

    async def _handle_config_switch(
        self, websocket: WebSocket, client_uid: str, data: dict
    ):
        """Handle switching to a different configuration"""
        config_file_name = data.get("file")
        if config_file_name:
            context = self.client_contexts[client_uid]
            await context.handle_config_switch(websocket, config_file_name)
            # 换了角色，好感度与主动搭话配置都要重新绑定
            bind_affinity_to_context(context)
            self._last_proactive_touch.pop(client_uid, None)
            self._schedule_proactive(client_uid, context)

    async def _handle_fetch_backgrounds(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle fetching available background images"""
        bg_files = scan_bg_directory()
        await websocket.send_text(
            json.dumps({"type": "background-files", "files": bg_files})
        )

    async def _handle_audio_play_start(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """
        Handle audio playback start notification
        """
        group_members = self.chat_group_manager.get_group_members(client_uid)
        if len(group_members) > 1:
            display_text = data.get("display_text")
            if display_text:
                silent_payload = prepare_audio_payload(
                    audio_path=None,
                    display_text=display_text,
                    actions=None,
                    forwarded=True,
                )
                await self.broadcast_to_group(
                    group_members, silent_payload, exclude_uid=client_uid
                )

    async def _handle_group_info(
        self, websocket: WebSocket, client_uid: str, data: WSMessage
    ) -> None:
        """Handle group info request"""
        await self.send_group_update(websocket, client_uid)
