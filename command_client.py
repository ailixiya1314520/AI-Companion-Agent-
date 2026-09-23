# FILE: command_client.py
# ---------------------------------------------------------------------------
# 指令客户端：订阅服务端的 /ws/subtitles 广播，当用户语音文本命中关键词时
# 在本机执行对应动作（打开网址 / 程序）。
#
# 服务端地址可通过命令行参数或环境变量 OLV_WS_URI 覆盖：
#   python command_client.py --uri ws://127.0.0.1:12393/ws/subtitles
# ---------------------------------------------------------------------------

import argparse
import asyncio
import json
import os
import platform
import subprocess

import websockets
import websockets.exceptions

DEFAULT_URI = os.environ.get("OLV_WS_URI", "ws://localhost:12393/ws/subtitles")
RECONNECT_DELAY = 5

# --- 指令配置 ---
# 定义关键词和对应的操作
COMMANDS = {
    "打开B站": "https://www.bilibili.com",
    "打开哔哩哔哩": "https://www.bilibili.com",
    "播放音乐": "https://music.163.com",  # 也可以是本地程序路径
    "我的电脑": (
        "explorer"
        if platform.system() == "Windows"
        else "nautilus"
        if platform.system() == "Linux"
        else "open ."
    ),
}


def execute_command(url_or_path: str) -> None:
    """根据操作系统执行命令（打开 URL 或文件/程序）"""
    system = platform.system()
    try:
        if system == "Windows":
            os.startfile(url_or_path)  # type: ignore[attr-defined]
        elif system == "Darwin":  # macOS
            subprocess.run(["open", url_or_path], check=False)
        else:  # Linux
            subprocess.run(["xdg-open", url_or_path], check=False)
        print(f"成功执行指令，打开: {url_or_path}")
    except Exception as e:  # noqa: BLE001 - 这里必须兜底，避免客户端退出
        print(f"执行指令失败: {e}")


def handle_user_speech(user_text: str) -> None:
    """检查用户文本里是否命中关键词并执行。"""
    for keyword, action in COMMANDS.items():
        if keyword in user_text:
            print(f"检测到关键词: '{keyword}'")
            execute_command(action)
            return  # 执行第一个匹配到的指令后就停止检查


async def listen_for_commands(uri: str = DEFAULT_URI) -> None:
    while True:
        try:
            async with websockets.connect(uri) as websocket:
                print(f"指令系统已连接到服务器: {uri}")
                async for message in websocket:
                    try:
                        data = json.loads(message)
                    except (json.JSONDecodeError, TypeError) as e:
                        print(f"忽略无法解析的消息: {e}")
                        continue

                    # 我们只关心用户的语音输入
                    if data.get("type") == "user_speech":
                        user_text = data.get("text", "")
                        print(f"收到用户语音: '{user_text}'")
                        handle_user_speech(user_text)
        except websockets.exceptions.ConnectionClosed:
            print(f"连接已关闭，将在 {RECONNECT_DELAY} 秒后重试...")
        except (ConnectionRefusedError, OSError) as e:
            print(f"无法连接到服务器 ({e})，将在 {RECONNECT_DELAY} 秒后重试...")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - 任何异常都不应让客户端退出
            print(f"发生未预期错误: {e}，将在 {RECONNECT_DELAY} 秒后重试...")
        await asyncio.sleep(RECONNECT_DELAY)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Companion Agent 指令客户端")
    parser.add_argument(
        "--uri",
        default=DEFAULT_URI,
        help=f"服务端广播 WebSocket 地址 (默认: {DEFAULT_URI})",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print("指令系统客户端已启动...")
    try:
        asyncio.run(listen_for_commands(args.uri))
    except KeyboardInterrupt:
        print("指令系统客户端已退出。")
