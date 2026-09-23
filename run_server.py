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
<<<<<<< HEAD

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
=======
from upgrade_codes.upgrade_manager import UpgradeManager

from src.open_llm_vtuber.server import WebSocketServer
from src.open_llm_vtuber.config_manager import Config, read_yaml, validate_config
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

os.environ["HF_HOME"] = str(Path(__file__).parent / "models")
os.environ["MODELSCOPE_CACHE"] = str(Path(__file__).parent / "models")

<<<<<<< HEAD
# The global server_instance is no longer strictly necessary for broadcasting,
# but can be kept for other potential debugging or extension purposes.
# We will remove the broadcast_message function as it's replaced by a better pattern.
server_instance: WebSocketServer = None
=======
upgrade_manager = UpgradeManager()
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5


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


def check_frontend_submodule(lang=None):
    """
    Check if the frontend submodule is initialized. If not, attempt to initialize it.
    If initialization fails, log an error message.
    """
    if lang is None:
        lang = upgrade_manager.lang

    frontend_path = Path(__file__).parent / "frontend" / "index.html"
    if not frontend_path.exists():
        if lang == "zh":
            logger.warning("未找到前端子模块，正在尝试初始化子模块...")
        else:
            logger.warning(
                "Frontend submodule not found, attempting to initialize submodules..."
            )

        try:
            subprocess.run(
                ["git", "submodule", "update", "--init", "--recursive"], check=True
            )
            if frontend_path.exists():
                if lang == "zh":
                    logger.info("👍 前端子模块（和其他子模块）初始化成功。")
                else:
                    logger.info(
                        "👍 Frontend submodule (and other submodules) initialized successfully."
                    )
            else:
                if lang == "zh":
                    logger.critical(
                        '子模块初始化失败。\n你之后可能会在浏览器中看到 {{"detail":"Not Found"}} 的错误提示。请检查我们的快速入门指南和常见问题页面以获取更多信息。'
                    )
                    logger.error(
                        "初始化子模块后，前端文件仍然缺失。\n"
                        + "你是否手动更改或删除了 `frontend` 文件夹？\n"
                        + "它是一个 Git 子模块 - 你不应该直接修改它。\n"
                        + "如果你这样做了，请使用 `git restore frontend` 丢弃你的更改，然后再试一次。\n"
                    )
                else:
                    logger.critical(
                        'Failed to initialize submodules. \nYou might see {{"detail":"Not Found"}} in your browser. Please check our quick start guide and common issues page from our documentation.'
                    )
                    logger.error(
                        "Frontend files are still missing after submodule initialization.\n"
                        + "Did you manually change or delete the `frontend` folder?  \n"
                        + "It's a Git submodule — you shouldn't modify it directly.  \n"
                        + "If you did, discard your changes with `git restore frontend`, then try again.\n"
                    )
        except Exception as e:
            if lang == "zh":
                logger.critical(
                    f'初始化子模块失败: {e}。\n怀疑你跟 GitHub 之间有网络问题。你之后可能会在浏览器中看到 {{"detail":"Not Found"}} 的错误提示。请检查我们的快速入门指南和常见问题页面以获取更多信息。\n'
                )
            else:
                logger.critical(
                    f'Failed to initialize submodules: {e}. \nYou might see {{"detail":"Not Found"}} in your browser. Please check our quick start guide and common issues page from our documentation.\n'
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
<<<<<<< HEAD
    logger.info(f"AI Companion Agent, version v{get_version()}")
    init_config()
=======
    logger.info(f"Open-LLM-VTuber, version v{get_version()}")

    # Get selected language
    lang = upgrade_manager.lang

    # Check if the frontend submodule is initialized
    check_frontend_submodule(lang)

    # Sync user config with default config
    try:
        upgrade_manager.sync_user_config()
    except Exception as e:
        logger.error(f"Error syncing user config: {e}")
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5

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
<<<<<<< HEAD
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

=======

    # Perform asynchronous initialization (loading context, etc.)
    logger.info("Initializing server context...")
    try:
        asyncio.run(server.initialize())
        logger.info("Server context initialized successfully.")
    except Exception as e:
        logger.error(f"Failed to initialize server context: {e}")
        sys.exit(1)  # Exit if initialization fails

    # Run the Uvicorn server
    logger.info(f"Starting server on {server_config.host}:{server_config.port}")
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5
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
