# FILE: websocket_server.py
# ---------------------------------------------------------------------------
# 独立的最小 WebSocket 广播演示（ws://0.0.0.0:8765）。
#
# 注意：
#   1. 正式服务请使用 run_server.py（server_78 自带 /ws/subtitles 广播通道），
#      本文件仅作为独立第三方对接 / 调试示例，不被主程序引用。
#   2. 所有副作用（启动线程 / 事件循环）都放在 main() 内，
#      module 被 import 时不会再启动任何后台线程或端口。
# ---------------------------------------------------------------------------

import asyncio
import json
import threading
import time

import websockets

# 存储所有连接的客户端
connected_clients: set = set()

# 服务器线程所在的事件循环，供同步代码调用 broadcast 时使用
server_loop: "asyncio.AbstractEventLoop | None" = None


async def broadcast(message: dict) -> None:
    """向所有连接的客户端广播消息。"""
    if not connected_clients:
        return
    targets = list(connected_clients)
    # 用 gather + return_exceptions，避免个别连接断开导致整体失败
    results = await asyncio.gather(
        *(client.send(json.dumps(message, ensure_ascii=False)) for client in targets),
        return_exceptions=True,
    )
    for client, result in zip(targets, results):
        if isinstance(result, Exception):
            connected_clients.discard(client)


async def handler(websocket, path=None):
    """处理新的客户端连接。

    保留 path 参数以兼容旧版 websockets(<11)，新版只会传入 websocket。
    """
    connected_clients.add(websocket)
    print(f"新客户端连接: {getattr(websocket, 'remote_address', 'unknown')}")
    try:
        # 保持连接打开，直到客户端断开
        await websocket.wait_closed()
    finally:
        connected_clients.discard(websocket)
        print(f"客户端断开: {getattr(websocket, 'remote_address', 'unknown')}")


async def start_websocket_server(host: str = "0.0.0.0", port: int = 8765) -> None:
    """启动 WebSocket 服务器（阻塞直到关闭）。"""
    server = await websockets.serve(handler, host, port)
    print(f"WebSocket 服务器已在 ws://{host}:{port} 启动")
    await server.wait_closed()


def run_server_in_thread(host: str = "0.0.0.0", port: int = 8765) -> threading.Thread:
    """在后台线程中运行 WebSocket 服务器，返回该线程。"""
    global server_loop
    loop = asyncio.new_event_loop()

    def _run() -> None:
        global server_loop
        asyncio.set_event_loop(loop)
        server_loop = loop
        loop.run_until_complete(start_websocket_server(host, port))

    thread = threading.Thread(target=_run, daemon=True, name="ws-broadcast-demo")
    thread.start()
    # 等待服务器线程把事件循环写入全局变量
    for _ in range(100):
        if server_loop is not None:
            break
        time.sleep(0.05)
    return thread


def send_broadcast_message(message: dict) -> None:
    """从同步代码安全地调用异步的 broadcast 函数。"""
    if server_loop is not None and server_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast(message), server_loop)


def main() -> None:
    run_server_in_thread()
    print("VTuber 主程序正在运行（演示）...")
    try:
        while True:
            time.sleep(5)
            user_text = "你好啊，帮我打开B站吧"
            print(f"识别到用户语音: {user_text}")
            send_broadcast_message({"type": "user_speech", "text": user_text})

            time.sleep(3)
            llm_text = "好的，正在为你打开哔哩哔哩。"
            print(f"LLM 生成回答: {llm_text}")
            send_broadcast_message({"type": "llm_response", "text": llm_text})
    except KeyboardInterrupt:
        print("已退出演示。")


if __name__ == "__main__":
    main()
