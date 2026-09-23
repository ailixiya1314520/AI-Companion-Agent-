# FILE: run_server.py
# 服务器启动入口：装配 WebSocketServer，并启动后台服务（提醒调度 / 桌面感知）。

import argparse
import atexit
import os
import sys
from pathlib import Path

import tomli
import uvicorn
from loguru import logger

from src.lingxi_pet.config_manager import Config, read_yaml, validate_config
from src.lingxi_pet.desktop_awareness import (
    configure as configure_desktop_awareness,
)
from src.lingxi_pet.desktop_awareness import (
    start as start_desktop_awareness,
)
from src.lingxi_pet.desktop_awareness import (
    stop as stop_desktop_awareness,
)
from src.lingxi_pet.reminder_scheduler import get_reminder_scheduler
from src.lingxi_pet.server import WebSocketServer
from upgrade import select_language, sync_user_config

os.environ["HF_HOME"] = str(Path(__file__).parent / "models")
os.environ["MODELSCOPE_CACHE"] = str(Path(__file__).parent / "models")

# The global server_instance is no longer strictly necessary for broadcasting,
# but can be kept for other potential debugging or extension purposes.
# We will remove the broadcast_message function as it's replaced by a better pattern.
server_instance: WebSocketServer = None


def get_version() -> str:
    with open("pyproject.toml", "rb") as f:
        pyproject = tomli.load(f)
    return pyproject["project"]["version"]


def init_logger(console_log_level: str = "INFO") -> None:
    logger.remove()
    # Console output
    logger.add(
        sys.stderr,
        level=console_log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | {message}",
        colorize=True,
    )

    # File output
    logger.add(
        "logs/debug_{time:YYYY-MM-DD}.log",
        rotation="10 MB",
        retention="30 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} | {message} | {extra}",
        backtrace=True,
        diagnose=True,
    )


def parse_args():
    parser = argparse.ArgumentParser(description="AI Companion Agent Server")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")
    parser.add_argument(
        "--hf_mirror", action="store_true", help="Use Hugging Face mirror"
    )
    return parser.parse_args()


@logger.catch
def run(console_log_level: str):
    global server_instance
    init_logger(console_log_level)
    logger.info(f"AI Companion Agent, version v{get_version()}")
    # （原 init_config() 定义在合并中丢失；conf.yaml 由升级流程维护，这里只确保日志目录存在）
    Path("logs").mkdir(parents=True, exist_ok=True)

    # NOTE: The original atexit registration was for a static method.
    # If you need instance-specific cleanup, it should be registered after creating the instance.
    # atexit.register(WebSocketServer.clean_cache)

    # Load configurations from yaml file
    config: Config = validate_config(read_yaml("conf.yaml"))
    server_config = config.system_config

    if server_config.enable_proxy:
        logger.info("Proxy mode enabled - /proxy-ws endpoint will be available")

    # Initialize the WebSocket server (synchronous part)
    server = WebSocketServer(config=config)
    server_instance = server

    # Register instance-specific cleanup if needed
    atexit.register(server.clean_cache)

    # 启动提醒调度器（修复：之前 reminder_scheduler 写好了但 run() 没启动）
    try:
        get_reminder_scheduler().start()
        logger.info("⏰ Reminder scheduler started")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Failed to start reminder scheduler: {e}")

    # 启动桌面感知（desktop_awareness.configure() 为仅关键字参数，这里从配置对象解包）
    try:
        desktop_config = getattr(
            config.character_config, "desktop_awareness_config", None
        )
        if desktop_config is not None and getattr(desktop_config, "enabled", True):
            configure_desktop_awareness(
                poll_interval=getattr(desktop_config, "poll_interval_seconds", 2.0),
                max_title=getattr(desktop_config, "max_title_chars", 120),
                blocked_substrings=list(
                    getattr(desktop_config, "blocked_title_substrings", []) or []
                ),
                categorize=bool(getattr(desktop_config, "categorize", True)),
            )
            start_desktop_awareness()
            logger.info("🖥️ Desktop awareness started")
        else:
            logger.info("🖥️ Desktop awareness disabled by config")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Failed to start desktop awareness: {e}")

    # 启动自进化人格闭环：把 XP / 好感度 / 桌宠情绪 / 长期记忆 串成一个反馈环
    try:
        from src.lingxi_pet.affinity import add_listener as add_affinity_listener
        from src.lingxi_pet.personality_loop import (
            get_personality_loop,
        )

        loop = get_personality_loop()
        personality_cfg = getattr(
            config.character_config, "personality_loop_config", None
        )
        if personality_cfg is None or getattr(personality_cfg, "enabled", True):
            # 监听 XP 事件（升级 / 解锁成就）
            loop.install_into_xp_system()
            # 监听好感度档位跃迁
            add_affinity_listener(
                lambda conf_uid, payload: loop.on_affinity_change(
                    conf_uid,
                    int(payload.get("score", 0) or 0),
                    str(payload.get("level_name", "")),
                    int(payload.get("tier_index", 0) or 0),
                )
            )
            # 升级 / 跃迁时把情绪推到 EXCITED（Live2D 表情会跟着切）
            if personality_cfg is None or getattr(
                personality_cfg, "nudge_mood_on_level_up", True
            ) or getattr(personality_cfg, "nudge_mood_on_affinity_tier", True):
                loop.install_mood_nudge_listener(
                    on_level_up=getattr(
                        personality_cfg, "nudge_mood_on_level_up", True
                    ),
                    on_tier_up=getattr(
                        personality_cfg, "nudge_mood_on_affinity_tier", True
                    ),
                )
            logger.info("🌀 Personality loop started (XP ↔ affinity ↔ mood ↔ memory)")
        else:
            logger.info("🌀 Personality loop disabled by config")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Failed to start personality loop: {e}")

    def _shutdown_background_services() -> None:  # noqa: D401
        try:
            get_reminder_scheduler().stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            stop_desktop_awareness()
        except Exception:  # noqa: BLE001
            pass

    atexit.register(_shutdown_background_services)

    uvicorn.run(
        app=server.app,
        host=server_config.host,
        port=server_config.port,
        log_level=console_log_level.lower(),
    )


if __name__ == "__main__":
    args = parse_args()
    console_log_level = "DEBUG" if args.verbose else "INFO"
    if args.verbose:
        logger.info("Running in verbose mode")
    else:
        logger.info(
            "Running in standard mode. For detailed debug logs, use: uv run run_server.py --verbose"
        )
    if args.hf_mirror:
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
    run(console_log_level=console_log_level)
