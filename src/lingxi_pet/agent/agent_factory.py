from typing import Literal, Type

from loguru import logger

from .agents.agent_interface import AgentInterface
from .agents.basic_memory_agent import BasicMemoryAgent
from .agents.hume_ai import HumeAIAgent
from .stateless_llm_factory import LLMFactory as StatelessLLMFactory
from .tools import build_default_registry
from .tools.mcp_bridge import MCPToolBridge


class AgentFactory:
    @staticmethod
    async def create_agent(
        conversation_agent_choice: str,
        agent_settings: dict,
        llm_configs: dict,
        system_prompt: str,
        live2d_model=None,
        tts_preprocessor_config=None,
        **kwargs,
    ) -> Type[AgentInterface]:
        """Create an agent based on the configuration.

        Args:
            conversation_agent_choice: The type of agent to create
            agent_settings: Settings for different types of agents
            llm_configs: Pool of LLM configurations
            system_prompt: The system prompt to use
            live2d_model: Live2D model instance for expression extraction
            tts_preprocessor_config: Configuration for TTS preprocessing
            **kwargs: Additional arguments
        """
        logger.info(f"Initializing agent: {conversation_agent_choice}")

        if conversation_agent_choice == "basic_memory_agent":
            # Get the LLM provider choice from agent settings
            basic_memory_settings: dict = agent_settings.get("basic_memory_agent", {})
            llm_provider: str = basic_memory_settings.get("llm_provider")

            if not llm_provider:
                raise ValueError("LLM provider not specified for basic memory agent")

            # Get the LLM config for this provider
            llm_config: dict = llm_configs.get(llm_provider)
            interrupt_method: Literal["system", "user"] = llm_config.pop(
                "interrupt_method", "user"
            )

            if not llm_config:
                raise ValueError(
                    f"Configuration not found for LLM provider: {llm_provider}"
                )

            # Create the stateless LLM
            llm = StatelessLLMFactory.create_llm(
                llm_provider=llm_provider, system_prompt=system_prompt, **llm_config
            )

            # 按需构建工具注册表（桌面查看、天气、提醒等）
            tool_registry = None
            mcp_bridge: MCPToolBridge | None = None
            if basic_memory_settings.get("enable_tools", False):
                tool_registry = build_default_registry(
                    basic_memory_settings.get("tools")
                )

                # MCP 桥接：把 mcp_servers.json 里的外部工具合进注册表
                if basic_memory_settings.get("enable_mcp", False):
                    try:
                        mcp_bridge = MCPToolBridge(
                            config_path=basic_memory_settings.get(
                                "mcp_config_path", "mcp_servers.json"
                            ),
                            enabled_servers=basic_memory_settings.get("mcp_servers"),
                            enabled=True,
                        )
                        mcp_registry = await mcp_bridge.build_registry()
                        if mcp_registry.all():
                            mcp_bridge.merge_into(tool_registry, mcp_registry)
                            logger.info(
                                f"MCP bridge added {len(mcp_registry.all())} tools"
                            )
                        else:
                            logger.warning(
                                "MCP bridge: no tools were loaded (check mcp_servers.json)"
                            )
                    except Exception as e:  # noqa: BLE001
                        logger.warning(f"MCP bridge failed to start: {e}")

                logger.info(
                    f"Tools enabled for basic_memory_agent: {tool_registry.names()}"
                )

            # Create the agent with the LLM and live2d_model
            agent = BasicMemoryAgent(
                llm=llm,
                system=system_prompt,
                live2d_model=live2d_model,
                tts_preprocessor_config=tts_preprocessor_config,
                faster_first_response=basic_memory_settings.get(
                    "faster_first_response", True
                ),
                segment_method=basic_memory_settings.get("segment_method", "pysbd"),
                use_mcpp=basic_memory_settings.get("use_mcpp", False),
                interrupt_method=interrupt_method,
                tool_registry=tool_registry,
                max_tool_rounds=basic_memory_settings.get("max_tool_rounds", 3),
            )
            # 让 agent 持有 bridge，方便 close 时释放 MCPClient
            if mcp_bridge is not None:
                agent._mcp_bridge = mcp_bridge  # type: ignore[attr-defined]
            return agent

        elif conversation_agent_choice == "mem0_agent":
            from .agents.mem0_llm import LLM as Mem0LLM

            mem0_settings = agent_settings.get("mem0_agent", {})
            if not mem0_settings:
                raise ValueError("Mem0 agent settings not found")

            # Validate required settings
            required_fields = ["base_url", "model", "mem0_config"]
            for field in required_fields:
                if field not in mem0_settings:
                    raise ValueError(
                        f"Missing required field '{field}' in mem0_agent settings"
                    )

            return Mem0LLM(
                user_id=kwargs.get("user_id", "default"),
                system=system_prompt,
                live2d_model=live2d_model,
                **mem0_settings,
            )

        elif conversation_agent_choice == "hume_ai_agent":
            settings = agent_settings.get("hume_ai_agent", {})
            return HumeAIAgent(
                api_key=settings.get("api_key"),
                host=settings.get("host", "api.hume.ai"),
                config_id=settings.get("config_id"),
                idle_timeout=settings.get("idle_timeout", 15),
            )

        elif conversation_agent_choice == "letta_agent":
            from .agents.letta_agent import LettaAgent

            settings = agent_settings.get("letta_agent", {})
            return LettaAgent(
                live2d_model=live2d_model,
                id=settings.get("id"),
                tts_preprocessor_config=tts_preprocessor_config,
                faster_first_response=settings.get("faster_first_response"),
                segment_method=settings.get("segment_method"),
                host=settings.get("host"),
                port=settings.get("port"),
            )

        else:
            raise ValueError(f"Unsupported agent type: {conversation_agent_choice}")
