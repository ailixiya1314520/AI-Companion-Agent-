"""
Desktop awareness — peek at what the user is currently doing.

- Windows: foreground window title + cursor position (3x3 grid).
- macOS / Linux: best-effort fallback (cursor only).
- Snapshots are written by a daemon thread and read by ``bind_desktop_context_to_context``
  to enrich the LLM system prompt.
- The cached snapshot is reused for ``cache_ttl_seconds`` inside a single async
  turn so we never block the event loop.

Disabled on non-Windows by default; the bindings are still available and
return a ``supported=False`` snapshot so the prompt injection becomes a no-op.
"""

import os
import sys
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional


# --------------------------------------------------------------------------- #
# Snapshot 数据结构
# --------------------------------------------------------------------------- #
@dataclass
class DesktopSnapshot:
    """最近一次桌面观察的快照。"""

    supported: bool
    app: str = ""
    title: str = ""
    category: str = ""  # IDE / browser / terminal / media / other
    region: str = ""  # 屏幕九宫格
    ts: float = 0.0

    def to_prompt_block(self, max_chars: int = 400) -> str:
        """压缩成可塞进 system prompt 的小段文本。"""
        if not self.supported or not self.app:
            return ""
        lines = ["## 用户当前的桌面环境（仅供你参考，不要复述）"]
        lines.append(f"- 前台应用：{self.app}")
        if self.title:
            lines.append(f"- 窗口标题：{self.title}")
        if self.category:
            lines.append(f"- 应用类别：{self.category}")
        if self.region:
            lines.append(f"- 鼠标位置：{self.region}")
        text = "\n".join(lines)
        if len(text) > max_chars:
            text = text[: max_chars - 1] + "…"
        return text

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# 应用类别映射
# --------------------------------------------------------------------------- #
_APP_CATEGORY_HINTS: List[tuple] = [
    ("code", "IDE"),
    ("studio", "IDE"),
    ("pycharm", "IDE"),
    ("intellij", "IDE"),
    ("clion", "IDE"),
    ("webstorm", "IDE"),
    ("devenv", "IDE"),
    ("code -", "IDE"),  # VS Code family
    ("vim", "IDE"),
    ("nvim", "IDE"),
    ("emacs", "IDE"),
    ("sublime", "IDE"),
    ("cursor", "IDE"),
    ("tabby", "terminal"),
    ("warp", "terminal"),
    ("windowsterminal", "terminal"),
    ("powershell", "terminal"),
    ("cmd.exe", "terminal"),
    ("terminal", "terminal"),
    ("iterm", "terminal"),
    ("iterm2", "terminal"),
    ("chrome", "browser"),
    ("msedge", "browser"),
    ("firefox", "browser"),
    ("brave", "browser"),
    ("safari", "browser"),
    ("arc", "browser"),
    ("spotify", "media"),
    ("musicbee", "media"),
    ("foobar2000", "media"),
    ("itunes", "media"),
    ("music", "media"),
    ("vlc", "media"),
    ("obs", "media"),
    ("discord", "chat"),
    ("telegram", "chat"),
    ("qq", "chat"),
    ("wechat", "chat"),
    ("微信", "chat"),
    ("钉钉", "chat"),
    ("dingtalk", "chat"),
    ("word", "office"),
    ("excel", "office"),
    ("powerpoint", "office"),
    ("notion", "office"),
    ("obsidian", "office"),
    ("figma", "design"),
    ("photoshop", "design"),
    ("blender", "design"),
]


def _categorize(app_name: str) -> str:
    name = (app_name or "").lower()
    for needle, cat in _APP_CATEGORY_HINTS:
        if needle in name:
            return cat
    return "other"


# --------------------------------------------------------------------------- #
# 平台相关：Windows
# --------------------------------------------------------------------------- #
_IS_WINDOWS = sys.platform == "win32"
_HWND_TOP = 0
_HWND_FOREGROUND = 0

if _IS_WINDOWS:
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]

        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetForegroundWindow.argtypes = []

        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]

        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

        # GetWindowThreadProcessId → 找进程名
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]

        psapi = ctypes.windll.psapi  # type: ignore[attr-defined]
        psapi.GetModuleFileNameExW.restype = wintypes.DWORD
        psapi.GetModuleFileNameExW.argtypes = [
            wintypes.HANDLE,
            wintypes.HMODULE,
            wintypes.LPWSTR,
            wintypes.DWORD,
        ]

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

        # 鼠标
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        # 屏幕尺寸
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
    except Exception:  # noqa: E731 / BLE001
        _IS_WINDOWS = False  # 让平台相关代码彻底退化为 stub


def _win_foreground() -> tuple[str, str]:
    """Windows: 返回 (app_name, window_title)。失败时返回空串。"""
    if not _IS_WINDOWS:
        return "", ""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", ""
        # 窗口标题
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value or ""
        # 进程名
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_handle = kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value
        )
        app = ""
        if proc_handle:
            try:
                buf = ctypes.create_unicode_buffer(512)
                n = psapi.GetModuleFileNameExW(
                    proc_handle, None, buf, ctypes.sizeof(buf)
                )
                if n > 0:
                    full = buf.value
                    # 只保留文件名
                    app = os.path.basename(full)
                    app = os.path.splitext(app)[0]
            finally:
                kernel32.CloseHandle(proc_handle)
        return app or "", title or ""
    except Exception:  # noqa: BLE001
        return "", ""


def _win_cursor_region() -> str:
    """Windows: 鼠标位置九宫格。"""
    if not _IS_WINDOWS:
        return ""
    try:
        point = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(point)):
            return ""
        sw = user32.GetSystemMetrics(0)  # SM_CXSCREEN
        sh = user32.GetSystemMetrics(1)  # SM_CYSCREEN
        if sw <= 0 or sh <= 0:
            return ""
        # 防越界
        x = max(0, min(point.x, sw - 1))
        y = max(0, min(point.y, sh - 1))
        col = "left" if x < sw / 3 else ("center" if x < 2 * sw / 3 else "right")
        row = "top" if y < sh / 3 else ("middle" if y < 2 * sh / 3 else "bottom")
        return f"{row}-{col}"
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- #
# 观察器（单例 + 后台线程）
# --------------------------------------------------------------------------- #
class _DesktopObserver:
    """每隔 N 秒采样一次桌面，写到 self._latest。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest = DesktopSnapshot(supported=_IS_WINDOWS)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._poll_interval = 2.0
        self._max_title = 120
        self._blocked_substrings: List[str] = []
        self._categorize = True

    def configure(
        self,
        poll_interval: float,
        max_title: int,
        blocked_substrings: List[str],
        categorize: bool,
    ) -> None:
        self._poll_interval = max(0.5, float(poll_interval))
        self._max_title = max(8, int(max_title))
        self._blocked_substrings = list(blocked_substrings or [])
        self._categorize = bool(categorize)

    def start(self) -> None:
        if not _IS_WINDOWS:
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="DesktopObserver", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                app, title = _win_foreground()
                region = _win_cursor_region()

                # 屏蔽名单
                if title:
                    low = title.lower()
                    if any(b.lower() in low for b in self._blocked_substrings):
                        title = "[屏蔽]"

                # 截断
                if title and len(title) > self._max_title:
                    title = title[: self._max_title - 1] + "…"

                snap = DesktopSnapshot(
                    supported=True,
                    app=app or "",
                    title=title or "",
                    category=_categorize(app) if (self._categorize and app) else "",
                    region=region or "",
                    ts=time.time(),
                )

                with self._lock:
                    self._latest = snap
            except Exception:  # noqa: BLE001
                # 永远不要让后台线程死掉
                pass

            # 用 Event.wait 而不是 sleep，这样 stop() 调用能立刻唤醒
            self._stop.wait(self._poll_interval)

    def snapshot(self) -> DesktopSnapshot:
        with self._lock:
            return self._latest


# 模块级单例
_observer = _DesktopObserver()


def configure(
    *,
    poll_interval: float = 2.0,
    max_title: int = 120,
    blocked_substrings: Optional[List[str]] = None,
    categorize: bool = True,
) -> None:
    """在服务启动时调用，配置后台观察器的运行参数。"""
    _observer.configure(
        poll_interval=poll_interval,
        max_title=max_title,
        blocked_substrings=blocked_substrings or [],
        categorize=categorize,
    )


def start() -> None:
    """启动后台线程（幂等）。"""
    _observer.start()


def stop() -> None:
    """停止后台线程。"""
    _observer.stop()


def get_desktop_snapshot() -> DesktopSnapshot:
    """读取最近一次缓存，不阻塞。"""
    _observer.start()  # 幂等：确保观察器在跑
    return _observer.snapshot()


# --------------------------------------------------------------------------- #
# 注入到 RuntimeContext
# --------------------------------------------------------------------------- #
def bind_desktop_context_to_context(context: Any) -> str:
    """
    把当前桌面快照塞到 ``context.agent_engine._extra_system_prompt``。

    与 ``bind_affinity_to_context`` 一样遵循「直接改写 _extra_system_prompt」的模式，
    因为该字段每次请求 LLM 都会重新拼接。

    Returns:
        本次注入的提示词片段（便于日志）。
    """
    config = getattr(context.character_config, "desktop_awareness_config", None)
    if config is None or not getattr(config, "enabled", True):
        return ""

    snap = get_desktop_snapshot()
    if not snap.supported or not snap.app:
        return ""

    block = snap.to_prompt_block(max_chars=getattr(config, "prompt_max_chars", 400))
    if not block:
        return ""

    try:
        agent = context.agent_engine
        if hasattr(agent, "set_extra_prompt_section"):
            agent.set_extra_prompt_section("desktop", block)
        else:
            previous = getattr(agent, "_extra_system_prompt", "") or ""
            agent._extra_system_prompt = (previous + "\n\n" + block).strip()
    except Exception:  # noqa: BLE001
        # 兼容：没有 _extra_system_prompt 字段的 agent 直接跳过
        return ""
    return block
