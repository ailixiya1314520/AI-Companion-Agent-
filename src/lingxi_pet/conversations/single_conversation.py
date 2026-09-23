# FILE: src/lingxi_pet/conversations/single_conversation.py

import asyncio
import json
from typing import Any, Callable, Dict, List, Optional, Union  # 1. 确保导入了 Callable

import numpy as np
from loguru import logger

from ..chat_history_manager import store_message
from ..pet_mood import record_chat_event as record_pet_mood_event
from ..service_context import ServiceContext
from .conversation_utils import (
    EMOJI_LIST,
    cleanup_conversation,
    create_batch_input,
    finalize_conversation_turn,
    process_agent_output,
    process_user_input,
    send_conversation_start_signals,
)
from .tts_manager import TTSTaskManager
from .types import WebSocketSend

# Import necessary types from agent outputs
from ..agent.output_types import SentenceOutput, AudioOutput


async def process_single_conversation(
    context: ServiceContext,
    websocket_send: WebSocketSend,
    client_uid: str,
    user_input: Union[str, np.ndarray],
    images: Optional[List[Dict[str, Any]]] = None,
<<<<<<< HEAD:src/lingxi_pet/conversations/single_conversation.py
    session_emoji: Optional[str] = None,
    broadcast_func: Optional[
        Callable
    ] = None,  # 2. 在函数签名中增加 broadcast_func 参数
    ephemeral: bool = False,
    playback_timeout: Optional[float] = None,
=======
    session_emoji: str = np.random.choice(EMOJI_LIST),
    metadata: Optional[Dict[str, Any]] = None,
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/conversations/single_conversation.py
) -> str:
    """
    Process a single-user conversation turn.

    Args:
<<<<<<< HEAD:src/lingxi_pet/conversations/single_conversation.py
        ephemeral: 为 True 时表示这不是用户说的话，而是系统指令
            （例如空闲主动搭话／开场问候），不会写入聊天记录与 Agent 记忆。
        playback_timeout: 等待前端播放完成的最长秒数，None 表示一直等。
=======
        context: Service context containing all configurations and engines
        websocket_send: WebSocket send function
        client_uid: Client unique identifier
        user_input: Text or audio input from user
        images: Optional list of image data
        session_emoji: Emoji identifier for the conversation
        metadata: Optional metadata for special processing flags

    Returns:
        str: Complete response text
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/conversations/single_conversation.py
    """
    # 避免使用可变默认值（会在导入时只求值一次，导致所有会话共用同一个 emoji）
    if session_emoji is None:
        session_emoji = np.random.choice(EMOJI_LIST)
    # Create TTSTaskManager for this conversation
    tts_manager = TTSTaskManager()
    full_response = ""  # Initialize full_response here

    try:
        # --- 这部分代码保持不变 ---
        await send_conversation_start_signals(websocket_send)
        logger.info(f"New Conversation Chain {session_emoji} started!")

        input_text = await process_user_input(
            user_input, context.asr_engine, websocket_send
        )
        batch_input = create_batch_input(
            input_text=input_text,
            images=images,
            from_name=context.character_config.human_name,
<<<<<<< HEAD:src/lingxi_pet/conversations/single_conversation.py
            ephemeral=ephemeral,
        )
        if context.history_uid and not ephemeral:
=======
            metadata=metadata,
        )

        # Store user message (check if we should skip storing to history)
        skip_history = metadata and metadata.get("skip_history", False)
        if context.history_uid and not skip_history:
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/conversations/single_conversation.py
            store_message(
                conf_uid=context.character_config.conf_uid,
                history_uid=context.history_uid,
                role="human",
                content=input_text,
                name=context.character_config.human_name,
            )
<<<<<<< HEAD:src/lingxi_pet/conversations/single_conversation.py
        if ephemeral:
            logger.info(f"Proactive instruction: {input_text}")
        else:
            logger.info(f"User input: {input_text}")
        if images:
            logger.info(f"With {len(images)} images")

        # --- Process agent response ---
        # 流式广播每个句子，方便字幕窗口做打字机效果
        async def _broadcast_partial(part: str, full: str) -> None:
            if broadcast_func:
                await broadcast_func(
                    {"type": "llm_response_partial", "text": part, "full_text": full}
                )

        full_response = await process_agent_response(
            context=context,
            batch_input=batch_input,
            websocket_send=websocket_send,
            tts_manager=tts_manager,
            on_partial=_broadcast_partial if broadcast_func else None,
        )
=======

        if skip_history:
            logger.debug("Skipping storing user input to history (proactive speak)")

        logger.info(f"User input: {input_text}")
        if images:
            logger.info(f"With {len(images)} images")

        try:
            # agent.chat yields Union[SentenceOutput, Dict[str, Any]]
            agent_output_stream = context.agent_engine.chat(batch_input)

            async for output_item in agent_output_stream:
                if (
                    isinstance(output_item, dict)
                    and output_item.get("type") == "tool_call_status"
                ):
                    # Handle tool status event: send WebSocket message
                    output_item["name"] = context.character_config.character_name
                    logger.debug(f"Sending tool status update: {output_item}")

                    await websocket_send(json.dumps(output_item))

                elif isinstance(output_item, (SentenceOutput, AudioOutput)):
                    # Handle SentenceOutput or AudioOutput
                    response_part = await process_agent_output(
                        output=output_item,
                        character_config=context.character_config,
                        live2d_model=context.live2d_model,
                        tts_engine=context.tts_engine,
                        websocket_send=websocket_send,  # Pass websocket_send for audio/tts messages
                        tts_manager=tts_manager,
                        translate_engine=context.translate_engine,
                    )
                    # Ensure response_part is treated as a string before concatenation
                    response_part_str = (
                        str(response_part) if response_part is not None else ""
                    )
                    full_response += response_part_str  # Accumulate text response
                else:
                    logger.warning(
                        f"Received unexpected item type from agent chat stream: {type(output_item)}"
                    )
                    logger.debug(f"Unexpected item content: {output_item}")

        except Exception as e:
            logger.exception(
                f"Error processing agent response stream: {e}"
            )  # Log with stack trace
            await websocket_send(
                json.dumps(
                    {
                        "type": "error",
                        "message": f"Error processing agent response: {str(e)}",
                    }
                )
            )
            # full_response will contain partial response before error
        # --- End processing agent response ---
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/conversations/single_conversation.py

        # --- 核心改动：在这里广播AI的最终回答 ---
        # 3. 在得到完整回答后，调用广播函数
        if full_response and broadcast_func:
            await broadcast_func({"type": "llm_response", "text": full_response})
            logger.info(f"Broadcasted LLM response: {full_response}")
        # --- 广播代码结束 ---

        # --- 这部分代码保持不变 ---
        if tts_manager.task_list:
            await asyncio.gather(*tts_manager.task_list)
            await websocket_send(json.dumps({"type": "backend-synth-complete"}))

        await finalize_conversation_turn(
            tts_manager=tts_manager,
            websocket_send=websocket_send,
            client_uid=client_uid,
            playback_timeout=playback_timeout,
        )

        if context.history_uid and full_response:  # Check full_response before storing
            store_message(
                conf_uid=context.character_config.conf_uid,
                history_uid=context.history_uid,
                role="ai",
                content=full_response,
                name=context.character_config.character_name,
                avatar=context.character_config.avatar,
            )
            logger.info(f"AI response: {full_response}")

<<<<<<< HEAD:src/lingxi_pet/conversations/single_conversation.py
        # 桌宠情绪：对话顺利结束 → happy
        try:
            record_pet_mood_event(context, kind="end")
        except Exception:  # noqa: BLE001
            pass

        return full_response
=======
        return full_response  # Return accumulated full_response
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/conversations/single_conversation.py

    except asyncio.CancelledError:
        logger.info(f"🤡👍 Conversation {session_emoji} cancelled because interrupted.")
        raise
    except Exception as e:
        logger.error(f"Error in conversation chain: {e}")
        # 桌宠情绪：对话出错 → concerned
        try:
            record_pet_mood_event(context, kind="error")
        except Exception:  # noqa: BLE001
            pass
        await websocket_send(
            json.dumps({"type": "error", "message": f"Conversation error: {str(e)}"})
        )
        raise
    finally:
        cleanup_conversation(tts_manager, session_emoji)
<<<<<<< HEAD:src/lingxi_pet/conversations/single_conversation.py


# process_agent_response 函数无需修改
async def process_agent_response(
    context: ServiceContext,
    batch_input: Any,
    websocket_send: WebSocketSend,
    tts_manager: TTSTaskManager,
    on_partial: Optional[Callable[[str, str], Any]] = None,
) -> str:
    """Process agent response and generate output"""
    full_response = ""
    try:
        agent_output = context.agent_engine.chat(batch_input)
        async for output in agent_output:
            response_part = await process_agent_output(
                output=output,
                character_config=context.character_config,
                live2d_model=context.live2d_model,
                tts_engine=context.tts_engine,
                websocket_send=websocket_send,
                tts_manager=tts_manager,
                translate_engine=context.translate_engine,
            )
            full_response += response_part
            if on_partial and response_part:
                await on_partial(response_part, full_response)
    except Exception as e:
        logger.error(f"Error processing agent response: {e}")
        raise
    return full_response
=======
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/conversations/single_conversation.py
