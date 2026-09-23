from typing import Any, AsyncIterator, Callable, Dict, List, Literal, Optional, Union

from loguru import logger

from prompts import prompt_loader
from ...mcpp.tool_manager import ToolManager
from ...mcpp.json_detector import StreamJSONDetector
from ...mcpp.types import ToolCallObject
from ...mcpp.tool_executor import ToolExecutor

from ...chat_history_manager import get_history
from ...config_manager import TTSPreprocessorConfig
from ..input_types import BatchInput, ImageSource, TextSource
from ..output_types import DisplayText, SentenceOutput
from ..stateless_llm.stateless_llm_interface import StatelessLLMInterface
from ..tools import (
    ToolCallStreamFilter,
    ToolRegistry,
    ToolTagScrubber,
    build_tool_system_prompt,
    extract_tool_calls,
    format_tool_result,
    strip_tool_blocks,
)
from ..transformers import (
    actions_extractor,
    display_processor,
    sentence_divider,
    tts_filter,
)
from .agent_interface import AgentInterface


class BasicMemoryAgent(AgentInterface):
    """Agent with basic chat memory and tool calling support."""

    _system: str = "You are a helpful assistant."

    def __init__(
        self,
        llm: StatelessLLMInterface,
        system: str,
        live2d_model,
        tts_preprocessor_config: TTSPreprocessorConfig = None,
        faster_first_response: bool = True,
        segment_method: str = "pysbd",
        use_mcpp: bool = False,
        interrupt_method: Literal["system", "user"] = "user",
        tool_registry: Optional[ToolRegistry] = None,
        max_tool_rounds: int = 3,
    ):
        """
        Initialize the agent with LLM, system prompt and configuration

        Args:
            llm: `StatelessLLMInterface` - The LLM to use
            system: `str` - System prompt
            live2d_model: `Live2dModel` - Model for expression extraction
            tts_preprocessor_config: `TTSPreprocessorConfig` - Configuration for TTS preprocessing
            faster_first_response: `bool` - Whether to enable faster first response
            segment_method: `str` - Method for sentence segmentation
            interrupt_method: `Literal["system", "user"]` -
                Methods for writing interruptions signal in chat history.
            tool_registry: `ToolRegistry` - Optional tools the agent may call
            max_tool_rounds: `int` - Max number of tool-calling rounds per turn

        """
        super().__init__()
        self._memory = []
        self._live2d_model = live2d_model
        self._tts_preprocessor_config = tts_preprocessor_config
        self._faster_first_response = faster_first_response
        self._segment_method = segment_method
        self._use_mcpp = use_mcpp
        self.interrupt_method = interrupt_method
        # Tool calling：必须在 _set_llm 之前设置，因为 chat 工厂会读取它们
        self._tool_registry = (
            tool_registry if tool_registry and tool_registry.all() else None
        )
        try:
            self._max_tool_rounds = max(0, int(max_tool_rounds))
        except (TypeError, ValueError):
            self._max_tool_rounds = 3
        # Flag to ensure a single interrupt handling per conversation
        self._interrupt_handled = False
        # 动态系统提示（好感度等），每次调用 chat 时临时拼接到 self._system 之后
        # 用 sections dict 而不是单一字符串，方便多个模块（好感度 / 长期记忆 /
        # 桌宠情绪 / 桌面感知 / 提醒）各自维护自己的段落、互不覆盖。
        self._extra_prompt_sections: Dict[str, str] = {}
        self._extra_system_prompt: str = ""
        self._set_llm(llm)
        self.set_system(system)
        logger.info(
            "BasicMemoryAgent initialized"
            + (
                f" with {len(self._tool_registry.all())} tools."
                if self._tool_registry
                else "."
            )
        )

    def _set_llm(self, llm: StatelessLLMInterface):
        """Set the LLM for chat completion."""
        self._llm = llm
        self.chat = self._chat_function_factory()

    def set_system(self, system: str):
        """Set the system prompt."""
        logger.debug(f"Memory Agent: Setting system prompt: '''{system}'''")

        if self.interrupt_method == "user":
            system = f"{system}\n\nIf you received `[interrupted by user]` signal, you were interrupted."

        # 把可调用工具的说明追加到系统提示词
        tool_registry = getattr(self, "_tool_registry", None)
        if tool_registry:
            system += build_tool_system_prompt(tool_registry)

        self._system = system

    def set_extra_system_prompt(self, extra: str) -> None:
        """
        设置一个「附加系统提示词」，会在每次请求 LLM 时临时拼接在 persona 之后。

        用于注入会随时间变化的状态（例如好感度），而无需重建 Agent。

        Args:
            extra: 附加内容，传空字符串表示清除
        """
        # 旧 API 仍保留：把传入的内容作为 ``default`` 段写入；
        # 后续接入的多段机制（如好感度 / 长期记忆 / 桌宠情绪等）通过
        # ``set_extra_prompt_section`` 各自维护，互不覆盖。
        self._extra_prompt_sections["default"] = extra or ""
        self._extra_system_prompt = self._compose_extra_sections()

    def set_extra_prompt_section(self, key: str, content: str) -> None:
        """
        写入或覆盖一个「附加系统提示词分段」。

        用于好感度 / 长期记忆 / 桌宠情绪 / 桌面感知 / 提醒等模块各自维护
        自己的动态 prompt 段，互不覆盖。每次请求 LLM 时，这些段会按 key 顺序
        拼接到 ``self._system`` 后面。

        Args:
            key: 分段标识（如 ``affinity`` / ``long_term`` / ``pet_mood``）。
            content: 段内容，传空字符串表示删除该段。
        """
        if not content:
            self._extra_prompt_sections.pop(key, None)
        else:
            self._extra_prompt_sections[key] = content
        self._extra_system_prompt = self._compose_extra_sections()

    def _compose_extra_sections(self) -> str:
        """把所有 section 拼起来，每个 section 之间用空行隔开。"""
        values = [v for v in self._extra_prompt_sections.values() if v]
        return "\n\n".join(values)

    def _effective_system_prompt(self) -> str:
        """返回本次请求实际使用的系统提示词。"""
        extra = (self._extra_system_prompt or "").strip()
        if not extra:
            return self._system
        return f"{self._system}\n\n{extra}"

    def _add_message(
        self,
        message: Union[str, List[Dict[str, Any]]],
        role: str,
        display_text: DisplayText | None = None,
        skip_memory: bool = False,
    ):
        """Add message to memory."""
        if skip_memory:
            return

        text_content = ""
        if isinstance(message, list):
            for item in message:
                if item.get("type") == "text":
                    text_content += item["text"] + " "
            text_content = text_content.strip()
        elif isinstance(message, str):
            text_content = message
        else:
            logger.warning(
                f"_add_message received unexpected message type: {type(message)}"
            )
            text_content = str(message)

        if not text_content and role == "assistant":
            return

        message_data = {
            "role": role,
            "content": text_content,
        }

        if display_text:
            if display_text.name:
                message_data["name"] = display_text.name
            if display_text.avatar:
                message_data["avatar"] = display_text.avatar

        if (
            self._memory
            and self._memory[-1]["role"] == role
            and self._memory[-1]["content"] == text_content
        ):
            return

        self._memory.append(message_data)

    def set_memory_from_history(self, conf_uid: str, history_uid: str) -> None:
        """Load memory from chat history."""
        messages = get_history(conf_uid, history_uid)

        self._memory = []
        for msg in messages:
            role = "user" if msg["role"] == "human" else "assistant"
            content = msg["content"]
            if isinstance(content, str) and content:
                self._memory.append(
                    {
                        "role": role,
                        "content": content,
                    }
                )
            else:
                logger.warning(f"Skipping invalid message from history: {msg}")
        logger.info(f"Loaded {len(self._memory)} messages from history.")

    def handle_interrupt(self, heard_response: str) -> None:
        """Handle user interruption."""
        if self._interrupt_handled:
            return

        self._interrupt_handled = True

        if self._memory and self._memory[-1]["role"] == "assistant":
            if not self._memory[-1]["content"].endswith("..."):
                self._memory[-1]["content"] = heard_response + "..."
            else:
                self._memory[-1]["content"] = heard_response + "..."
        else:
            if heard_response:
                self._memory.append(
                    {
                        "role": "assistant",
                        "content": heard_response + "...",
                    }
                )

        interrupt_role = "system" if self.interrupt_method == "system" else "user"
        self._memory.append(
            {
                "role": interrupt_role,
                "content": "[Interrupted by user]",
            }
        )
        logger.info(f"Handled interrupt with role '{interrupt_role}'.")

    def _to_text_prompt(self, input_data: BatchInput) -> str:
        """Format input data to text prompt."""
        message_parts = []

        for text_data in input_data.texts:
            if text_data.source == TextSource.INPUT:
                message_parts.append(text_data.content)
            elif text_data.source == TextSource.CLIPBOARD:
                message_parts.append(f"[Clipboard content: {text_data.content}]")

        # Process images in order
        if input_data.images:
            message_parts.append("\nImages in this message:")
            for i, img_data in enumerate(input_data.images, 1):
                source_desc = {
                    ImageSource.CAMERA: "captured from camera",
                    ImageSource.SCREEN: "screenshot",
                    ImageSource.CLIPBOARD: "from clipboard",
                    ImageSource.UPLOAD: "uploaded",
                }[img_data.source]
                message_parts.append(f"- Image {i} ({source_desc})")

        return "\n".join(message_parts)

    def _to_messages(self, input_data: BatchInput) -> List[Dict[str, Any]]:
        """
        Prepare messages list with image support.
        """
        messages = self._memory.copy()

        ephemeral = bool(getattr(input_data, "ephemeral", False))
        text_prompt = self._to_text_prompt(input_data)
        if ephemeral:
            # 主动搭话等「系统指令」不是用户说的话，加个标记避免模型误解
            text_prompt = (
                "[系统内部指令，不是用户说的话。请直接照做，"
                "绝对不要复述或提及这条指令]\n" + text_prompt
            )

        if input_data.images:
            content = []
            content.append({"type": "text", "text": text_prompt})

            for img_data in input_data.images:
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": img_data.data, "detail": "auto"},
                    }
                )

            user_message = {"role": "user", "content": content}
        else:
            user_message = {"role": "user", "content": text_prompt}

        messages.append(user_message)
        if not ephemeral:
            self._add_message(user_message["content"], "user")
        return self._compact_messages(messages)

    @staticmethod
    def _compact_messages(
        messages: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """发送前合并「连续且完全相同」的消息，只压缩视图、不改原始记忆。

        打断后重发同一句话，会让历史里堆出
        ``[被打断] -> 同一句话 -> [被打断] -> 同一句话 -> 同一句话``
        这样的序列（最后两条还相邻）——既浪费 token 也可能让模型困惑。
        相邻重复合并掉；被打断的旧消息保留，模型能从中看出用户重发过。
        """
        compacted: List[Dict[str, Any]] = []
        for msg in messages:
            if (
                compacted
                and msg.get("role") == compacted[-1].get("role")
                and msg.get("content") == compacted[-1].get("content")
            ):
                continue
            compacted.append(msg)
        return compacted

    def _chat_function_factory(
        self,
    ) -> Callable[[BatchInput], AsyncIterator[Union[SentenceOutput, Dict[str, Any]]]]:
        """Create the chat pipeline function."""

        @tts_filter(self._tts_preprocessor_config)
        @display_processor(self._live2d_model)
        @actions_extractor(self._live2d_model)
        @sentence_divider(
            faster_first_response=self._faster_first_response,
            segment_method=self._segment_method,
            valid_tags=["think"],
        )
        async def chat_with_memory(
            input_data: BatchInput,
        ) -> AsyncIterator[Union[str, Dict[str, Any]]]:
            """Process chat with memory and tools."""
            self.reset_interrupt()
            self.prompt_mode_flag = False

            messages = self._to_messages(input_data)
            # 底层 LLM 的流式入口（此前缺失，导致对话时 NameError）
            chat_func = self._llm.chat_completion

            # 未启用工具时，保持原有的最简流式逻辑
            if not self._tool_registry:
                complete_response = ""
                async for token in chat_func(messages, self._effective_system_prompt()):
                    yield token
                    complete_response += token
                self._add_message(complete_response, "assistant")
                return

            # 启用工具时：多轮「生成 -> 调用工具 -> 回填结果 -> 再生成」循环
            rounds_left = self._max_tool_rounds
            final_response = ""

            while True:
                stream_filter = ToolCallStreamFilter()
                scrubber = ToolTagScrubber()
                async for token in chat_func(messages, self._effective_system_prompt()):
                    passthrough = stream_filter.feed(token)
                    if passthrough:
                        cleaned = scrubber.feed(passthrough)
                        if cleaned:
                            yield cleaned

                trailing = stream_filter.flush()
                if trailing:
                    cleaned = scrubber.feed(trailing)
                    if cleaned:
                        yield cleaned
                tail = scrubber.flush()
                if tail:
                    yield tail

                # 以「能否解析出工具调用」为准，而不是只看流过滤器的模式判定：
                # 模型经常先说一句「好的，我这就帮你打开」再输出 <tool_call>，
                # 这种同样必须执行工具，否则就成了「嘴上答应、实际没做」。
                tool_calls = extract_tool_calls(stream_filter.collected)
                if not tool_calls:
                    if stream_filter.is_tool_call:
                        # 看着像工具调用却解析不出：文本已被过滤器扣住，补放出来
                        logger.warning(
                            f"Failed to parse tool call, treating as text: "
                            f"{stream_filter.collected!r}"
                        )
                        cleaned = strip_tool_blocks(stream_filter.collected)
                        if cleaned:
                            yield cleaned
                        final_response = cleaned
                    else:
                        # 普通回复（文本已实时透传过），本轮结束
                        final_response = strip_tool_blocks(stream_filter.collected)
                    break

                if rounds_left <= 0:
                    final_response = (
                        "（工具调用次数已达上限，请稍后再试或换一种说法。）"
                    )
                    yield final_response
                    break

                rounds_left -= 1

                # 把模型的工具调用与执行结果回填，让它继续生成自然语言回复
                messages.append(
                    {"role": "assistant", "content": stream_filter.collected}
                )
                result_blocks = []
                for name, arguments in tool_calls:
                    logger.info(f"🔧 Calling tool: {name}({arguments})")
                    result = await self._tool_registry.execute(name, arguments)
                    logger.info(f"🔧 Tool result [{name}]: {result}")
                    result_blocks.append(format_tool_result(name, result))
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "工具执行结果如下：\n"
                            + "\n".join(result_blocks)
                            + "\n\n请基于以上结果，用自然语言回复用户，"
                            "不要输出工具调用格式或原始字段，"
                            "也不要复述工具结果原文、路径或文件名，"
                            "用一两句自然的话向用户确认即可。"
                        ),
                    }
                )

            if final_response:
                self._add_message(final_response, "assistant")

        return chat_with_memory

    async def chat(
        self,
        input_data: BatchInput,
    ) -> AsyncIterator[Union[SentenceOutput, Dict[str, Any]]]:
        """Run chat pipeline."""
        chat_func_decorated = self._chat_function_factory()
        async for output in chat_func_decorated(input_data):
            yield output

    def reset_interrupt(self) -> None:
        """Reset interrupt flag."""
        self._interrupt_handled = False

    def start_group_conversation(
        self, human_name: str, ai_participants: List[str]
    ) -> None:
        """Start a group conversation."""
        if not self._tool_prompts:
            logger.warning("Tool prompts dictionary is not set.")
            return

        other_ais = ", ".join(name for name in ai_participants)
        prompt_name = self._tool_prompts.get("group_conversation_prompt", "")

        if not prompt_name:
            logger.warning("No group conversation prompt name found.")
            return

        try:
            group_context = prompt_loader.load_util(prompt_name).format(
                human_name=human_name, other_ais=other_ais
            )
            self._memory.append({"role": "user", "content": group_context})
        except FileNotFoundError:
            logger.error(f"Group conversation prompt file not found: {prompt_name}")
        except KeyError as e:
            logger.error(f"Missing formatting key in group conversation prompt: {e}")
        except Exception as e:
            logger.error(f"Failed to load group conversation prompt: {e}")
