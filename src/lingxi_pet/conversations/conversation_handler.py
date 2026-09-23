# FILE: src/lingxi_pet/conversations/conversation_handler.py

import asyncio
import json
from typing import Callable, Dict, Optional, Union

import numpy as np
from fastapi import WebSocket
from loguru import logger

from ..affinity import bind_affinity_to_context
from ..chat_group import ChatGroupManager
from ..chat_history_manager import store_message
from ..desktop_awareness import bind_desktop_context_to_context
from ..language_settings import bind_language_to_context
from ..long_term_memory import (
    bind_long_term_to_context,
    remember_from_message,
)
from ..pet_mood import record_chat_event
from ..reminder_scheduler import (
    bind_reminders_to_context,
    get_reminder_scheduler,
    parse_natural_reminder,
)
from ..service_context import ServiceContext
from ..xp_system import get_xp_system
from .conversation_utils import EMOJI_LIST
from .group_conversation import process_group_conversation
from .single_conversation import process_single_conversation
from .types import GroupConversationState


# 核心改动 1: 在这里定义我们需要的辅助函数
async def get_user_text_from_input(
    context: ServiceContext, user_input: Union[str, np.ndarray]
) -> str:
    """
    将用户的输入（无论是音频还是文本）统一处理为文本。
    """
    if isinstance(user_input, str):
        # 如果输入已经是文本，直接返回
        return user_input
    if isinstance(user_input, np.ndarray) and user_input.size > 0:
        # 如果输入是音频数据，进行语音转文字
        logger.info("Transcribing audio input...")
        return await context.asr_engine.async_transcribe_np(user_input)
    # 如果是其他情况（如空输入），返回空字符串
    return ""


async def handle_conversation_trigger(
    msg_type: str,
    data: dict,
    client_uid: str,
    context: ServiceContext,
    websocket: WebSocket,
    client_contexts: Dict[str, ServiceContext],
    client_connections: Dict[str, WebSocket],
    chat_group_manager: ChatGroupManager,
    received_data_buffers: Dict[str, np.ndarray],
    current_conversation_tasks: Dict[str, Optional[asyncio.Task]],
    broadcast_to_group: Callable,
    broadcast_func: Callable,
) -> None:
    """Handle triggers that start a conversation"""

    # --- 这部分处理用户输入的逻辑保持不变 ---
    if msg_type == "ai-speak-signal":
        user_input_for_llm = ""
    elif msg_type == "text-input":
        user_input_for_llm = data.get("text", "")
    else:  # mic-audio-end
        user_input_for_llm = received_data_buffers.get(client_uid, np.array([]))
        received_data_buffers[client_uid] = np.array([])

    is_audio_input = isinstance(user_input_for_llm, np.ndarray)

    # 核心改动 2: 调用我们刚刚定义的辅助函数（音频只在此处转写一次，
    # 后续把文本传给对话流程，避免重复 ASR）
    user_input_text = await get_user_text_from_input(context, user_input_for_llm)

    if is_audio_input:
        # 保持与原有前端一致：把转写结果回传给当前前端
        await websocket.send_text(
            json.dumps({"type": "user-input-transcription", "text": user_input_text})
        )

    if user_input_text:
        # 在得到用户文字后，立刻执行广播
        await broadcast_func({"type": "user_speech", "text": user_input_text})
        logger.info(f"Broadcasted user speech: {user_input_text}")

        # 桌宠情绪：对话开始 → curious
        try:
            record_chat_event(context, kind="start")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Pet mood start event failed: {e}")

        # 桌面感知：把当前前台应用 / 鼠标位置塞进 prompt
        try:
            bind_desktop_context_to_context(context)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Desktop awareness bind failed: {e}")

        # 语言设置：把「回复语言」要求塞进 prompt（对话框里随时可改）
        try:
            bind_language_to_context(context)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Language bind failed: {e}")

        # 待办提醒：把当前待办塞进 prompt，同时探测用户是否在设置提醒
        try:
            bind_reminders_to_context(context)
            reminder_config = getattr(context.character_config, "reminder_config", None)
            if reminder_config is not None and getattr(
                reminder_config, "enabled", True
            ):
                parsed = parse_natural_reminder(user_input_text)
                if parsed:
                    scheduler = get_reminder_scheduler()
                    reminder = scheduler.schedule(
                        conf_uid=context.character_config.conf_uid,
                        fire_at=parsed["fire_at"],
                        content=parsed["content"],
                        repeat_rule=parsed.get("repeat_rule", "none"),
                    )
                    logger.info(
                        f"⏰ Scheduled reminder {reminder.id} at {reminder.fire_at}"
                    )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Reminder hook failed: {e}")

        # 好感度：结算本次发言，并把最新关系状态注入角色的动态系统提示
        affinity_delta = bind_affinity_to_context(
            context, register_message=user_input_text
        )
        if affinity_delta:
            logger.info(f"💗 Affinity {affinity_delta:+d} for {client_uid}")

        # 长期记忆：先召回相关事实注入提示词，再把本次发言里能识别的
        # 事实（姓名 / 偏好 / 待办 / 关系）写进长期记忆库。
        # 两件事都做了防御性 try，失败不会影响正常对话。
        try:
            bind_long_term_to_context(context, query=user_input_text)
            ltm_config = getattr(
                context.character_config, "long_term_memory_config", None
            )
            if ltm_config is not None and getattr(ltm_config, "auto_extract", True):
                facts = remember_from_message(
                    context.character_config.conf_uid,
                    ltm_config,
                    user_input_text,
                )
                if facts:
                    logger.info(
                        f"🧠 Long-term memory +{len(facts)} facts for "
                        f"{context.character_config.conf_uid}"
                    )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Long-term memory hook failed: {e}")

        # XP / 等级 / 成就：每条用户消息结算一次
        try:
            xp_config = getattr(context.character_config, "xp_config", None)
            if xp_config is not None and getattr(xp_config, "enabled", True):
                payload = get_xp_system().record_event(
                    conf_uid=context.character_config.conf_uid,
                    event_name="chat_message",
                    config=xp_config,
                    content=user_input_text,
                )
                if payload.get("level_up"):
                    logger.info(
                        f"⭐ XP level up! {payload['previous_level']} -> "
                        f"{payload['level']} for {context.character_config.conf_uid}"
                    )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"XP hook failed: {e}")

    # --- 后续逻辑保持不变 ---
    images = data.get("images")
    session_emoji = np.random.choice(EMOJI_LIST)
    group = chat_group_manager.get_client_group(client_uid)

    if group and len(group.members) > 1:
        task_key = group.group_id
        if (
            task_key not in current_conversation_tasks
            or current_conversation_tasks[task_key].done()
        ):
            current_conversation_tasks[task_key] = asyncio.create_task(
                process_group_conversation(
                    client_contexts=client_contexts,
                    client_connections=client_connections,
                    broadcast_func=broadcast_to_group,
                    group_members=list(group.members),
                    initiator_client_uid=client_uid,
                    user_input=user_input_text,
                    images=images,
                    session_emoji=session_emoji,
                    group_id=group.group_id,
                )
            )
    else:
        # 对于单人对话
        current_conversation_tasks[client_uid] = asyncio.create_task(
            process_single_conversation(
                context=context,
                websocket_send=websocket.send_text,
                client_uid=client_uid,
                user_input=user_input_text,
                images=images,
                session_emoji=session_emoji,
                broadcast_func=broadcast_func,
            )
        )


async def trigger_proactive_conversation(
    context: ServiceContext,
    websocket: WebSocket,
    client_uid: str,
    prompt: str,
    broadcast_func: Optional[Callable] = None,
) -> None:
    """
    空闲主动搭话 / 开场问候：在没有用户输入的情况下让角色主动说一句。

    - `prompt` 会以「系统内部指令」的形式交给 Agent（ephemeral），
      因此不会污染聊天记录与 Agent 记忆；
    - 角色说出来的话会正常写入历史，保证下次对话依然连贯。
    """
    logger.info(f"💬 Proactive conversation for {client_uid}: {prompt[:30]}...")
    try:
        await process_single_conversation(
            context=context,
            websocket_send=websocket.send_text,
            client_uid=client_uid,
            user_input=prompt,
            images=None,
            session_emoji=np.random.choice(EMOJI_LIST),
            broadcast_func=broadcast_func,
            ephemeral=True,
            # 主动搭话是后台触发的，万一前端没响应也不要永久挂住
            playback_timeout=60,
        )
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.error(f"Error in proactive conversation for {client_uid}: {e}")


# handle_individual_interrupt 和 handle_group_interrupt 函数无需修改
async def handle_individual_interrupt(
    client_uid: str,
    current_conversation_tasks: Dict[str, Optional[asyncio.Task]],
    context: ServiceContext,
    heard_response: str,
):
    # ... no changes here ...
    if client_uid in current_conversation_tasks:
        task = current_conversation_tasks[client_uid]
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"Error while cancelling conversation task: {e}")
            logger.info("🛑 Conversation task was successfully interrupted")
        current_conversation_tasks.pop(client_uid, None)
        try:
            context.agent_engine.handle_interrupt(heard_response)
        except Exception as e:
            logger.error(f"Error handling interrupt: {e}")
        if context.history_uid:
            store_message(
                conf_uid=context.character_config.conf_uid,
                history_uid=context.history_uid,
                role="ai",
                content=heard_response,
                name=context.character_config.character_name,
                avatar=context.character_config.avatar,
            )
            store_message(
                conf_uid=context.character_config.conf_uid,
                history_uid=context.history_uid,
                role="system",
                content="[Interrupted by user]",
            )


async def handle_group_interrupt(
    group_id: str,
    heard_response: str,
    current_conversation_tasks: Dict[str, Optional[asyncio.Task]],
    chat_group_manager: ChatGroupManager,
    client_contexts: Dict[str, ServiceContext],
    broadcast_to_group: Callable,
) -> None:
    # ... no changes here ...
    """Handles interruption for a group conversation"""
    task = current_conversation_tasks.get(group_id)
    if not task or task.done():
        return
    state = GroupConversationState.get_state(group_id)
    current_speaker_uid = state.current_speaker_uid if state else None
    context = None
    group = chat_group_manager.get_group_by_id(group_id)
    if current_speaker_uid:
        context = client_contexts.get(current_speaker_uid)
        logger.info(f"Found current speaker context for {current_speaker_uid}")
    if not context and group and group.members:
        logger.warning(f"No context found for group {group_id}, using first member")
        context = client_contexts.get(next(iter(group.members)))
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        logger.info(f"🛑 Group conversation {group_id} cancelled successfully.")
    current_conversation_tasks.pop(group_id, None)
    GroupConversationState.remove_state(group_id)
    if context and group:
        for member_uid in group.members:
            if member_uid in client_contexts:
                try:
                    member_ctx = client_contexts[member_uid]
                    member_ctx.agent_engine.handle_interrupt(heard_response)
                    store_message(
                        conf_uid=member_ctx.character_config.conf_uid,
                        history_uid=member_ctx.history_uid,
                        role="ai",
                        content=heard_response,
                        name=context.character_config.character_name,
                        avatar=context.character_config.avatar,
                    )
                    store_message(
                        conf_uid=member_ctx.character_config.conf_uid,
                        history_uid=member_ctx.history_uid,
                        role="system",
                        content="[Interrupted by user]",
                    )
                except Exception as e:
                    logger.error(f"Error handling interrupt for {member_uid}: {e}")
    await broadcast_to_group(
        list(group.members),
        {
            "type": "interrupt-signal",
            "text": "conversation-interrupted",
        },
    )
