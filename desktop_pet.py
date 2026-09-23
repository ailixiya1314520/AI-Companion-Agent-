"""
AI Companion Agent 桌宠一键启动器
================================

双击 `启动AI桌宠.bat`（或直接运行本文件）即可：

1. 自动启动后端服务（如果端口上已经有服务在跑，就直接复用）；
2. 用 Edge / Chrome 的「应用窗口」模式打开桌宠页面 `http://<host>:<port>/pet`
   —— 页面只显示人物 + 文字输入框 + 麦克风按钮，支持文字对话与语音对话；
3. 把窗口自动摆到桌面右下角并置顶；
4. 关闭桌宠窗口时，自动收尾（服务是本启动器拉起来的才会被关掉）。

依赖：仅使用 Python 标准库 + Windows 自带 API，不需要额外安装任何包。
"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes
from pathlib import Path
from typing import Optional, Tuple

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)  # 打包成 exe 后 __file__ 指向临时解包目录
    else Path(__file__).resolve().parent
)
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "desktop_pet.log"
SERVER_LOG_FILE = LOG_DIR / "desktop_pet_server.log"

# 必须与后端 routes.PET_WINDOW_TITLE 保持一致
PET_WINDOW_TITLE = "AI Companion Agent 桌宠"

# 独立聊天窗标题。注意：绝对不能包含 PET_WINDOW_TITLE 的子串，
# 否则 find_window_by_title() 会把它误认成桌宠主窗口。
CHAT_WINDOW_TITLE = "灵汐 · 对话"

# Win32 扩展窗口样式（鼠标穿透用）
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020  # 命中测试永远穿透，鼠标事件落到下层应用

# 穿透模式全局热键：Ctrl + Alt + X（穿透开启后页面收不到点击，必须有全局开关）
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
VK_X = 0x58
WM_HOTKEY = 0x0312

# pywebview 桌宠主窗口引用（run_webview_window 里赋值，供 JS API 使用）
PET_PYWEBVIEW_WINDOW = None
# 启动时 easy_drag 的原始取值（pet_set_window_drag 恢复用）
_WINDOW_DRAG_DEFAULT = None
# 独立聊天窗 URL（拆分对话框用）
PET_CHAT_URL = None
# 系统 DPI 缩放（run_webview_window 里赋值；Win32 物理像素 ↔ Qt 逻辑像素换算用）
DPI_SCALE = 1.0

# 鼠标穿透的「期望状态」（页面按钮 / 热键设置；悬停探测线程据此工作）
_CLICK_THROUGH_ON = False
# 页面里需要保持可点击的区域（视口逻辑像素矩形列表），用于穿透模式下的悬停探测
_INTERACTIVE_RECTS: list = []
_INTERACTIVE_LOCK = threading.Lock()
# 穿透模式下是否因为鼠标悬停在可点区域而临时恢复了可点击
_HOVER_INTERACTIVE = False
# 独立聊天窗引用（用于判断是否已打开 / 收回）
_CHAT_WINDOW = None
# 查找到的桌宠窗口句柄缓存
_PET_HWND = None

DEFAULT_PORT = 12393
DEFAULT_WIDTH = 430
DEFAULT_HEIGHT = 660
DEFAULT_MARGIN = 12
IS_WINDOWS = sys.platform == "win32"


# --------------------------------------------------------------------------- #
# 日志 / 错误提示
# --------------------------------------------------------------------------- #
def log(message: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {message}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def show_error(message: str) -> None:
    """pythonw 下没有控制台，用系统弹窗告诉用户出了什么问题。"""
    log("ERROR: " + message)
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.user32.MessageBoxW(
            None, message, "AI Companion Agent 桌宠启动失败", 0x10
        )
    except Exception:
        pass


def tail_file(path: Path, lines: int = 25) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-lines:])
    except Exception:
        return "(无法读取日志)"


# --------------------------------------------------------------------------- #
# 配置读取
# --------------------------------------------------------------------------- #
def read_host_port() -> Tuple[str, int]:
    """从 conf.yaml 读取 host / port，读不到就用默认值。"""
    host, port = "127.0.0.1", DEFAULT_PORT
    conf = ROOT / "conf.yaml"
    if not conf.exists():
        return host, port
    try:
        import yaml  # 项目本身依赖 pyyaml

        with open(conf, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        system_config = data.get("system_config") or {}
        host = str(system_config.get("host") or host)
        port = int(system_config.get("port") or port)
    except Exception as e:
        log(f"读取 conf.yaml 失败，使用默认端口：{e}")

    # 浏览器打不开 0.0.0.0，统一换成回环地址
    if host in ("0.0.0.0", "", "::"):
        host = "127.0.0.1"
    return host, port


def _read_position_from_cfg() -> Optional[str]:
    """从启动器同目录下的 `启动AI桌宠.cfg` 读取默认位置。"""
    return _read_cfg_value("position")


def _read_scale_from_cfg() -> Optional[str]:
    """从 `启动AI桌宠.cfg` 读取人物缩放（?scale= 参数，越小人物越小）。"""
    return _read_cfg_value("scale")


def _read_cfg_value(key: str) -> Optional[str]:
    cfg = ROOT / "启动AI桌宠.cfg"
    if not cfg.exists():
        return None
    try:
        for raw in cfg.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.lower().startswith(key.lower() + "="):
                return line.split("=", 1)[1].strip() or None
    except Exception as e:
        log(f"读取启动器配置文件失败：{e}")
    return None


def _calc_position(
    position: str,
    left: int,
    top: int,
    screen_w: int,
    screen_h: int,
    width: int,
    height: int,
    margin: int,
) -> Tuple[int, int]:
    """根据预设位置计算窗口左上角坐标；未知值退回右下角。"""
    p = (position or "bottom-right").lower().replace("_", "-")
    if p == "top-left":
        return left + margin, top + margin
    if p == "top-right":
        return left + max(0, screen_w - width - margin), top + margin
    if p == "bottom-left":
        return left + margin, top + max(0, screen_h - height - margin)
    if p == "center":
        return (
            left + max(0, (screen_w - width) // 2),
            top + max(0, (screen_h - height) // 2),
        )
    return (
        left + max(0, screen_w - width - margin),
        top + max(0, screen_h - height - margin),
    )


# --------------------------------------------------------------------------- #
# 端口检测
# --------------------------------------------------------------------------- #
def port_open(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_for_port(
    host: str, port: int, timeout: float, process: Optional[subprocess.Popen] = None
) -> bool:
    deadline = time.time() + timeout
    last_tip = 0.0
    while time.time() < deadline:
        if port_open(host, port):
            return True
        if process is not None and process.poll() is not None:
            return False
        if time.time() - last_tip > 15:
            last_tip = time.time()
            log(
                "仍在等待后端服务启动（首次运行需要加载 ASR/TTS 模型，可能要几分钟）..."
            )
        time.sleep(0.5)
    return False


# --------------------------------------------------------------------------- #
# 浏览器查找
# --------------------------------------------------------------------------- #
def find_browser(explicit: Optional[str] = None) -> Optional[str]:
    candidates = []
    if explicit:
        candidates.append(explicit)
    # 兼容历史环境变量名，同时识别新的 AI 桌宠环境变量名。
    env_browser = os.environ.get("AIAgentPet_BROWSER") or os.environ.get(
        "OLLMVTUBER_BROWSER"
    )
    if env_browser:
        candidates.append(env_browser)

    for base in (
        os.environ.get("PROGRAMFILES(X86)"),
        os.environ.get("PROGRAMFILES"),
        os.environ.get("LOCALAPPDATA"),
    ):
        if not base:
            continue
        candidates.append(str(Path(base) / "Microsoft/Edge/Application/msedge.exe"))
        candidates.append(str(Path(base) / "Google/Chrome/Application/chrome.exe"))

    for name in ("msedge", "chrome"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


# --------------------------------------------------------------------------- #
# Win32 窗口操作
# --------------------------------------------------------------------------- #
class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


SPI_GETWORKAREA = 0x0030
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040


def enable_dpi_awareness() -> None:
    """让 GetSystemMetrics / GetWorkArea 返回真实物理像素。"""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_dpi_scale() -> float:
    """返回系统 DPI 缩放比例（1.0 = 100%，1.5 = 150%）。"""
    if not IS_WINDOWS:
        return 1.0
    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        if dpi:
            return dpi / 96.0
    except Exception:
        pass
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
        return (dpi or 96) / 96.0
    except Exception:
        return 1.0


def get_work_area() -> Tuple[int, int, int, int]:
    """返回主屏「工作区」（已排除任务栏）: (left, top, width, height)。"""
    if not IS_WINDOWS:
        return 0, 0, 1920, 1080
    try:
        rect = RECT()
        if ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
        ):
            return (
                rect.left,
                rect.top,
                rect.right - rect.left,
                rect.bottom - rect.top,
            )
    except Exception:
        pass
    user32 = ctypes.windll.user32
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def find_window_by_title(title: str) -> Optional[int]:
    """按窗口标题查找顶层可见窗口，返回 HWND。"""
    if not IS_WINDOWS:
        return None
    user32 = ctypes.windll.user32
    result = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if title in buf.value:
            result.append(hwnd)
            return False
        return True

    try:
        user32.EnumWindows(_callback, 0)
    except Exception:
        return None
    return result[0] if result else None


def place_window(hwnd: int, x: int, y: int, width: int, height: int) -> None:
    """把窗口移到指定位置，并设为置顶。"""
    if not IS_WINDOWS or not hwnd:
        return
    user32 = ctypes.windll.user32
    try:
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            x,
            y,
            width,
            height,
            SWP_SHOWWINDOW,
        )
    except Exception as e:
        log(f"设置窗口位置/置顶失败（不影响使用）：{e}")


def focus_window(hwnd: int) -> None:
    if not IS_WINDOWS or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def get_pet_hwnd() -> int:
    """拿到桌宠主窗口的原生句柄（带缓存 + 多重兜底）。

    页面里的 React 应用会改 `document.title`，pywebview 会把标题同步给窗口，
    所以「按标题精确匹配」并不可靠 —— 一旦查不到，穿透/热键就会静默失效。
    这里按可靠性排序：
    1. 已缓存的句柄（IsWindow 校验）；
    2. 问 pywebview 要 Qt 窗口的 winId()；
    3. 枚举本进程的可见窗口，排除聊天窗后取标题最像桌宠的那个。
    """
    global _PET_HWND
    if not IS_WINDOWS:
        return 0
    user32 = ctypes.windll.user32
    if _PET_HWND and user32.IsWindow(_PET_HWND):
        return _PET_HWND

    # 2) pywebview → Qt winId
    try:
        win = PET_PYWEBVIEW_WINDOW
        instances = getattr(getattr(win, "gui", None), "instances", None) or {}
        for inst in instances.values():
            hwnd = int(inst.winId())
            if hwnd and user32.IsWindow(hwnd):
                _PET_HWND = hwnd
                return hwnd
    except Exception:
        pass

    # 3) 枚举本进程窗口，排除独立聊天窗
    try:
        found = []
        pid = os.getpid()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            wpid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value != pid:
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            found.append((hwnd, buf.value))
            return True

        user32.EnumWindows(_callback, 0)
        candidates = [(h, t) for h, t in found if CHAT_WINDOW_TITLE not in t]
        for hwnd, title in candidates:
            if PET_WINDOW_TITLE in title:
                _PET_HWND = hwnd
                return hwnd
        if candidates:
            _PET_HWND = candidates[0][0]
            return _PET_HWND
        if found:
            _PET_HWND = found[0][0]
            return _PET_HWND
    except Exception:
        pass
    return 0


def set_click_through(hwnd: int, enabled: bool) -> bool:
    """切换窗口鼠标穿透：开启后点击/划过都落到下层应用，桌宠只做展示。

    返回是否成功。悬停探测线程会在此基础上临时恢复可点击（见
    `_hover_interactive`），所以这里只负责设置「非悬停时」的目标样式。
    """
    global _CLICK_THROUGH_ON, _HOVER_INTERACTIVE
    if not IS_WINDOWS or not hwnd:
        return False
    user32 = ctypes.windll.user32
    try:
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enabled:
            style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            style &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        _CLICK_THROUGH_ON = bool(enabled)
        _HOVER_INTERACTIVE = False
        log(f"鼠标穿透已{'开启' if enabled else '关闭'}（Ctrl+Alt+X 可随时切换）。")
        return True
    except Exception as e:
        log(f"切换鼠标穿透失败：{e}")
        return False


def is_click_through(hwnd: int) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(
            ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT
        )
    except Exception:
        return False


def _apply_transparent(hwnd: int, transparent: bool) -> None:
    """只切换 WS_EX_TRANSPARENT 位（悬停探测用，不动期望状态）。"""
    try:
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_style = (
            (style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
            if transparent
            else (style & ~WS_EX_TRANSPARENT)
        )
        if new_style != style:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    except Exception:
        pass


def _window_rect_physical(hwnd: int):
    try:
        rect = RECT()
        if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        pass
    return None


def get_window_dpi(hwnd: int) -> float:
    """窗口当前实际的 DPI 缩放（物理像素 / CSS 像素）。

    不能依赖进程启动时算好的 DPI_SCALE：Qt 加载前后进程的 DPI 感知不同，
    GetWindowRect/GetCursorPos 的坐标系会跟着变。直接问窗口要，永远和
    GetWindowRect 的坐标系一致：
    - 进程 DPI 感知时：返回真实缩放（如 1.5），坐标为物理像素；
    - 进程不感知时：返回 1.0，坐标被系统虚拟化成 96-DPI（恰等于 CSS 像素）。
    """
    try:
        user32 = ctypes.windll.user32
        if hasattr(user32, "GetDpiForWindow") and hwnd:
            dpi = user32.GetDpiForWindow(hwnd)
            if dpi:
                return dpi / 96.0
    except Exception:
        pass
    return 0.0


def start_hover_interactive_watch() -> None:
    """穿透模式下的悬停探测线程。

    纯 Win32 的 WS_EX_TRANSPARENT 是「整个窗口」级别的：一旦开启，页面里的
    幽灵按钮自己也点不到，用户就会觉得「开了就关不掉」。这里按 100ms 轮询
    光标位置，当光标落在页面登记的可点区域（幽灵按钮 / 聊天按钮 / 缩放把手 /
    对话框）上时临时取消穿透，离开后立刻恢复 —— 结果是「桌宠不挡桌面，
    但自己的按钮和对话框永远点得到」。
    """
    if not IS_WINDOWS:
        return

    def _loop() -> None:
        global _HOVER_INTERACTIVE
        user32 = ctypes.windll.user32
        while True:
            time.sleep(0.1)
            if not _CLICK_THROUGH_ON:
                if _HOVER_INTERACTIVE:
                    _HOVER_INTERACTIVE = False
                continue
            hwnd = get_pet_hwnd()
            if not hwnd:
                continue
            rect = _window_rect_physical(hwnd)
            if not rect:
                continue
            with _INTERACTIVE_LOCK:
                rects = list(_INTERACTIVE_RECTS)
            if not rects:
                # 页面还没登记可点区域：保持穿透（热键仍可恢复）
                if _HOVER_INTERACTIVE:
                    _apply_transparent(hwnd, True)
                    _HOVER_INTERACTIVE = False
                continue

            dpi = get_window_dpi(hwnd) or DPI_SCALE or 1.0
            wx, wy = rect[0], rect[1]
            point = wintypes.POINT()
            if not user32.GetCursorPos(ctypes.byref(point)):
                continue
            cx, cy = point.x, point.y

            hovering = False
            for r_left, r_top, r_w, r_h in rects:
                # 视口逻辑像素 → 物理像素
                left = wx + r_left * dpi
                top = wy + r_top * dpi
                if (
                    left <= cx <= left + r_w * dpi
                    and top <= cy <= top + r_h * dpi
                ):
                    hovering = True
                    break

            if hovering and not _HOVER_INTERACTIVE:
                _apply_transparent(hwnd, False)
                _HOVER_INTERACTIVE = True
                log("悬停探测：光标进入自带 UI 区域，临时恢复可点击。")
            elif not hovering and _HOVER_INTERACTIVE:
                _apply_transparent(hwnd, True)
                _HOVER_INTERACTIVE = False
                log("悬停探测：光标离开自带 UI 区域，恢复鼠标穿透。")

    threading.Thread(target=_loop, daemon=True).start()
    log("悬停探测线程已启动（穿透模式下保护自带按钮/对话框可点击）。")


def start_click_through_hotkey() -> None:
    """后台线程注册 Ctrl+Alt+X：穿透模式下页面收不到鼠标，这是保命开关。"""
    if not IS_WINDOWS:
        return

    def _loop() -> None:
        user32 = ctypes.windll.user32
        try:
            if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT, VK_X):
                log("注册 Ctrl+Alt+X 全局热键失败（该组合可能被其他软件占用）。")
                return
        except Exception as e:
            log(f"RegisterHotKey 失败：{e}")
            return
        log("已注册全局热键 Ctrl+Alt+X 用于切换鼠标穿透。")
        msg = wintypes.MSG()
        # GetMessageW 在无消息时阻塞，线程开销可忽略
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) not in (0, -1):
            if msg.message == WM_HOTKEY:
                hwnd = get_pet_hwnd()
                if hwnd:
                    set_click_through(hwnd, not is_click_through(hwnd))

    threading.Thread(target=_loop, daemon=True).start()


class _PetJsApi:
    """暴露给前端的最小 JS API。

    无边框透明窗口没有标题栏和关闭按钮，前端可通过
    window.pywebview.api.pet_close() 关闭桌宠（/pet 页面已内置
    「双击 Esc」和「Ctrl+Q」快捷键）。Alt+F4 同样可用。

    另外提供：
    - pet_move_by / pet_resize_by：无边框窗口的自由拖动 / 缩放
    - pet_set_window_drag：临时开关「拖动页面 = 移动窗口」（easy_drag）——
      前端拖动人物模型时先关掉它，防止窗口跟着一起被拖走，松手再恢复
    - pet_set_click_through / pet_get_click_through：鼠标穿透（透明桌宠不挡
      下面的应用），返回真实结果供页面校准按钮状态
    - pet_set_interactive_rects：登记自带 UI 的可点区域，穿透模式下鼠标悬停
      到这些区域时临时恢复可点击（所以幽灵按钮永远关得掉）
    - pet_detach_chat / pet_attach_chat / pet_chat_open：把内嵌对话框拆成
      独立置顶小窗（/pet/chat），可落在用户拖到的屏幕位置
    """

    def pet_close(self):
        try:
            import webview

            for w in webview.windows:
                w.destroy()
        except Exception:
            pass

    def pet_move_by(self, dx: float, dy: float):
        """按增量移动桌宠窗口（JS 端 rAF 节流后调用）。"""
        w = PET_PYWEBVIEW_WINDOW
        if w is None:
            return
        try:
            w.move(round(w.x + dx), round(w.y + dy))
        except Exception:
            pass

    def pet_set_window_drag(self, enabled: bool):
        """临时开关「拖动页面 = 移动窗口」（pywebview 的 easy_drag）。

        前端在拖动人物模型（把她推到窗口其他位置）之前会先调
        ``pet_set_window_drag(False)``，否则 Qt 的 easy_drag 会把整个窗口
        跟着鼠标一起拖走；松手后前端再调 ``pet_set_window_drag(True)``
        恢复。恢复时回到启动时的原始配置，非透明窗口本来就不能拖，
        不会被误打开。
        """
        native = getattr(PET_PYWEBVIEW_WINDOW, "native", None)
        if native is None:
            return "noop"
        try:
            native.easy_drag = bool(enabled) and bool(_WINDOW_DRAG_DEFAULT)
        except Exception:
            return "fail"
        return "on" if (enabled and _WINDOW_DRAG_DEFAULT) else "off"

    def pet_resize_by(self, dw: float, dh: float):
        """按增量缩放桌宠窗口，限制最小尺寸。"""
        w = PET_PYWEBVIEW_WINDOW
        if w is None:
            return
        try:
            w.resize(
                max(280, round(w.width + dw)),
                max(320, round(w.height + dh)),
            )
        except Exception:
            pass

    def pet_get_geometry(self):
        """当前窗口几何（逻辑像素）：[x, y, width, height]。"""
        w = PET_PYWEBVIEW_WINDOW
        if w is None:
            return None
        try:
            return [round(w.x), round(w.y), round(w.width), round(w.height)]
        except Exception:
            return None

    def pet_set_geometry(self, x, y, width, height):
        """一次性设置窗口位置和尺寸（逻辑像素）。

        前端「全身视图」按钮用它把窗口拉高（同时保持底边不动），
        再切换回来时恢复原始几何。
        """
        w = PET_PYWEBVIEW_WINDOW
        if w is None:
            return "fail"
        try:
            width = max(280, round(float(width)))
            height = max(320, round(float(height)))
            w.resize(width, height)
            w.move(round(float(x)), round(float(y)))
            return "ok"
        except Exception as e:
            log(f"pet_set_geometry 失败：{e}")
            return "fail"

    def pet_log(self, message: str):
        """前端把诊断信息写进启动器日志（排查页面里的问题用）。"""
        try:
            log(f"[前端] {message}")
        except Exception:
            pass
        return "ok"

    def pet_set_click_through(self, enabled: bool):
        """切换鼠标穿透，返回真实结果（'on' / 'off' / 'fail'）。

        页面按钮拿返回值校准自己的 UI 状态：只有在窗口句柄真的找到、
        样式真的写入之后才显示「已开启」，避免按钮状态和实际行为不一致。
        """
        hwnd = get_pet_hwnd()
        if not hwnd:
            log("切换鼠标穿透失败：没找到桌宠窗口句柄。")
            return "fail"
        ok = set_click_through(hwnd, bool(enabled))
        if not ok:
            return "fail"
        return "on" if enabled else "off"

    def pet_get_click_through(self) -> str:
        """查询当前是否处于穿透状态，供页面刷新/恢复按钮显示。"""
        return "on" if is_click_through(get_pet_hwnd()) else "off"

    def pet_set_interactive_rects(self, rects):
        """登记「自带 UI 的可点区域」（视口逻辑像素），供穿透模式悬停探测。

        形如 [[left, top, width, height], ...]。穿透开启后，光标进入这些
        区域时窗口会临时恢复可点击 —— 桌宠不挡桌面，但自己的按钮/对话框
        永远点得到。
        """
        global _INTERACTIVE_RECTS
        parsed = []
        try:
            for item in rects or []:
                if isinstance(item, dict):
                    vals = [
                        item.get("left", 0),
                        item.get("top", 0),
                        item.get("width", 0),
                        item.get("height", 0),
                    ]
                else:
                    vals = list(item)[:4]
                left, top, w, h = (float(v) for v in vals)
                if w > 0 and h > 0:
                    parsed.append((left, top, w, h))
        except Exception:
            return "fail"
        with _INTERACTIVE_LOCK:
            _INTERACTIVE_RECTS = parsed
        return "ok"

    # ------------------------- 独立聊天窗 ------------------------- #
    def pet_chat_open(self) -> str:
        """独立聊天窗是否开着（页面用它决定要不要隐藏内嵌对话框）。"""
        return "on" if _chat_window_alive() else "off"

    def pet_detach_chat(self, x=None, y=None, w=None, h=None):
        """把对话框拆成独立置顶小窗（可传屏幕坐标，落在用户拖到的位置）。"""
        if not PET_CHAT_URL:
            return "fail"
        try:
            import webview
        except Exception:
            return "fail"

        if _chat_window_alive():
            try:
                _CHAT_WINDOW.show()
            except Exception:
                pass
            return "open"

        # 与桌面工作区求交，保证新窗口完整可见
        dpi = DPI_SCALE or 1.0
        wl, wt, ww_, wh_ = get_work_area()
        L, T, R, B = wl / dpi, wt / dpi, (wl + ww_) / dpi, (wt + wh_) / dpi
        width = int(max(340, min(float(w or 420), R - L)))
        height = int(max(420, min(float(h or 620), B - T)))
        pos_x = None if x is None else int(max(L, min(float(x), R - width)))
        pos_y = None if y is None else int(max(T, min(float(y), B - height)))

        def _create() -> None:
            global _CHAT_WINDOW
            try:
                kwargs = {"width": width, "height": height, "on_top": True}
                if pos_x is not None and pos_y is not None:
                    kwargs["x"] = pos_x
                    kwargs["y"] = pos_y
                _CHAT_WINDOW = webview.create_window(
                    CHAT_WINDOW_TITLE,
                    PET_CHAT_URL,
                    js_api=_ChatJsApi(),
                    **kwargs,
                )
            except Exception as e:
                log(f"创建独立聊天窗失败：{e}")

        # pywebview 允许 start 之后在子线程里 create_window
        threading.Thread(target=_create, daemon=True).start()
        return "opening"

    def pet_attach_chat(self) -> str:
        """收回独立聊天窗（内嵌对话框随后会被页面自动显示回来）。"""
        win = _CHAT_WINDOW
        if win is None:
            return "off"
        try:
            if not win.events.closed.is_set():
                win.destroy()
        except Exception as e:
            log(f"关闭独立聊天窗失败：{e}")
            return "fail"
        return "off"


def _chat_window_alive() -> bool:
    """独立聊天窗是否仍然存在且未被关闭。"""
    win = _CHAT_WINDOW
    if win is None:
        return False
    try:
        events = getattr(win, "events", None)
        if events is not None and getattr(events, "closed", None) is not None:
            return not events.closed.is_set()
        return True
    except Exception:
        return False


class _ChatJsApi:
    """独立聊天窗自己的 JS API（聊天窗里没有别的东西需要暴露）。"""

    def chat_attach(self) -> str:
        """「收回对话框」：关掉本窗口，桌宠里的内嵌对话框会自动回来。"""
        win = _CHAT_WINDOW
        try:
            if win is not None and not win.events.closed.is_set():
                win.destroy()
        except Exception:
            pass
        return "off"

    def chat_close(self) -> str:
        """普通关闭（等同右上角 ×）。"""
        return self.chat_attach()


def run_webview_window(
    url: str,
    width: int,
    height: int,
    x: int,
    y: int,
    dpi: float,
    transparent: bool,
) -> bool:
    """
    用 pywebview 打开桌宠窗口。

    透明模式必须走 Qt 后端（PySide6 + QWebEngineView）：Windows 上
    EdgeChromium/WinForms 后端的窗体本体永远不透明（会显示白/灰底），
    WebView2 设了透明也没用；Qt 的 WA_TranslucentBackground 才是
    真正的逐像素透明（已实测验证）。窗口关闭时阻塞返回。

    成功返回 True；不可用时返回 False（调用方回退到浏览器窗口）。
    """
    try:
        import webview
    except Exception as e:
        log(f"pywebview 不可用（{e}），回退到浏览器窗口模式（无透明背景）。")
        return False

    gui = None
    if transparent:
        try:
            import PySide6  # noqa: F401

            gui = "qt"
        except Exception:
            log("警告：透明模式需要 PySide6，但未安装。回退到浏览器窗口模式。")
            return False

    # Qt 坐标是逻辑像素；Win32 换算出的 x/y/width/height 是物理像素，需要除回 DPI
    x_l, y_l = round(x / dpi), round(y / dpi)
    w_l, h_l = round(width / dpi), round(height / dpi)

    try:
        global PET_PYWEBVIEW_WINDOW, PET_CHAT_URL, DPI_SCALE, _WINDOW_DRAG_DEFAULT
        DPI_SCALE = dpi
        _WINDOW_DRAG_DEFAULT = transparent
        PET_PYWEBVIEW_WINDOW = webview.create_window(
            PET_WINDOW_TITLE,
            url,
            width=w_l,
            height=h_l,
            x=x_l,
            y=y_l,
            on_top=True,
            transparent=transparent,
            frameless=transparent,  # 透明必须无边框，用 easy_drag 拖动
            easy_drag=transparent,
            js_api=_PetJsApi(),
        )
        # 独立聊天窗地址：去掉 ?scale= 等 query，拼上 /pet/chat
        PET_CHAT_URL = url.split("?", 1)[0].rstrip("/") + "/chat"
        # Ctrl+Alt+X 全局热键：穿透模式的保命开关
        start_click_through_hotkey()
        # 穿透模式下的悬停探测：保证桌宠自己的按钮/对话框始终点得到
        start_hover_interactive_watch()
        log(
            f"pywebview 窗口已创建（gui={gui or 'edgechromium'}）："
            f"{w_l}x{h_l} @ ({x_l}, {y_l})，transparent={transparent}"
        )
        webview.start(gui=gui)  # 阻塞，直到窗口被关闭
        return True
    except Exception as e:
        log(f"pywebview 窗口启动失败（{e}），回退到浏览器窗口模式。")
        return False


# ---------------------------------------------------------------------------
# GPT-SoVITS 自动启动
# ---------------------------------------------------------------------------

GPT_SOVITS_HOST = "127.0.0.1"
GPT_SOVITS_PORT = 9880


def _gpt_sovits_dir() -> Path:
    """GPT-SoVITS 集成包目录：cfg 里 gptsovits_dir= > 默认项目内目录。"""
    custom = _read_cfg_value("gptsovits_dir")
    if custom:
        return Path(custom)
    return ROOT / "GPT-SoVITS-v2-240821"


def _tts_model_in_conf() -> str:
    """从 conf.yaml 读取当前 tts_model（仅用于调试日志展示）。"""
    try:
        import yaml

        with open(ROOT / "conf.yaml", "r", encoding="utf-8") as f:
            conf = yaml.safe_load(f) or {}
        # conf.yaml 顶层可能是 main_conf 或直接平铺，两种都兼容
        for key in ("main_conf", "main", "root"):
            node = conf.get(key)
            if isinstance(node, dict) and "tts_config" in node:
                return str(node["tts_config"].get("tts_model", "?"))
        for node in conf.values():
            if isinstance(node, dict) and "tts_config" in node:
                return str(node["tts_config"].get("tts_model", "?"))
        return "?"
    except Exception as e:
        return f"读取失败({e})"


def start_gpt_sovits() -> Optional[subprocess.Popen]:
    """
    确保 GPT-SoVITS API（127.0.0.1:9880）在运行；没有就自动拉起集成包
    自带的 api_v2.py。所有步骤都打印到调试日志，详细输出写入
    logs/gpt_sovits.log。返回进程句柄（已在外部运行时返回 None）。
    """
    if port_open(GPT_SOVITS_HOST, GPT_SOVITS_PORT):
        log(
            f"[TTS] GPT-SoVITS API 已在运行（{GPT_SOVITS_HOST}:{GPT_SOVITS_PORT}），"
            "直接复用。"
        )
        return None

    gs_dir = _gpt_sovits_dir()
    py_exe = gs_dir / "runtime" / "python.exe"
    api_py = gs_dir / "api_v2.py"
    if not (py_exe.exists() and api_py.exists()):
        log(f"[TTS] 找不到 GPT-SoVITS 集成包：{gs_dir}")
        log(
            "[TTS] 请手动启动其 API 服务，或在 启动AI桌宠.cfg 里加 "
            "gptsovits_dir=GPT-SoVITS的目录"
        )
        return None

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    gs_log = LOG_DIR / "gpt_sovits.log"
    log(f"[TTS] 正在启动 GPT-SoVITS API：{py_exe} {api_py}")
    log(f"[TTS] 实时日志：{gs_log}（首次加载模型约需 1~3 分钟）")
    gs_fp = open(gs_log, "w", encoding="utf-8", errors="replace")
    try:
        proc = subprocess.Popen(
            [str(py_exe), str(api_py)],
            cwd=str(gs_dir),
            stdout=gs_fp,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:
        log(f"[TTS] GPT-SoVITS 启动失败：{e}")
        gs_fp.close()
        return None

    log(f"[TTS] 等待 {GPT_SOVITS_HOST}:{GPT_SOVITS_PORT} 就绪 ...")

    def _wait_ready() -> None:
        if wait_for_port(GPT_SOVITS_HOST, GPT_SOVITS_PORT, timeout=300, process=proc):
            log("[TTS] GPT-SoVITS API 已就绪，语音合成可用。")
        else:
            log("[TTS] GPT-SoVITS API 启动超时/失败，语音可能不可用，详情见上方日志文件。")

    # 后台等待（首次加载模型要 1~3 分钟），不阻塞桌宠窗口出现
    threading.Thread(target=_wait_ready, daemon=True).start()
    return proc


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def resolve_python() -> str:
    """找出应该用来跑后端服务的 Python 解释器。"""
    for candidate in (
        ROOT / ".venv" / "Scripts" / "pythonw.exe",
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / "venv" / "Scripts" / "pythonw.exe",
        ROOT / "venv" / "Scripts" / "python.exe",
    ):
        if candidate.exists():
            return str(candidate)
    if not getattr(sys, "frozen", False):
        return sys.executable
    for name in ("pythonw.exe", "python.exe"):
        found = shutil.which(name)
        if found:
            return found
    return "python.exe"


def start_server(host: str, port: int) -> Optional[subprocess.Popen]:
    """启动后端服务，返回进程对象；失败返回 None。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    server_log = open(SERVER_LOG_FILE, "w", encoding="utf-8", errors="replace")
    creationflags = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW
    python = resolve_python()
    try:
        return subprocess.Popen(
            [python, str(ROOT / "run_server.py")],
            cwd=str(ROOT),
            stdout=server_log,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
    except Exception as e:
        show_error(f"无法启动后端服务：{e}")
        return None


def build_browser_command(
    browser: str,
    url: str,
    width: int,
    height: int,
    x: int,
    y: int,
    profile_dir: Path,
) -> list:
    return [
        browser,
        # 独立的浏览器配置目录，保证窗口只属于我们
        f"--user-data-dir={profile_dir}",
        f"--app={url}",
        f"--window-size={width},{height}",
        f"--window-position={x},{y}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,MediaRouter",
        # 语音对话：自动允许麦克风，不再弹权限框
        "--use-fake-ui-for-media-stream",
        # 主动搭话/开场问候需要在没有用户手势的情况下播放语音
        "--autoplay-policy=no-user-gesture-required",
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Companion Agent 桌宠启动器")
    parser.add_argument(
        "--port", type=int, default=None, help="后端端口，默认读取 conf.yaml"
    )
    parser.add_argument(
        "--host", type=str, default=None, help="后端地址，默认读取 conf.yaml"
    )
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH, help="桌宠窗口宽度")
    parser.add_argument(
        "--height", type=int, default=DEFAULT_HEIGHT, help="桌宠窗口高度"
    )
    parser.add_argument(
        "--margin", type=int, default=DEFAULT_MARGIN, help="距屏幕边缘的留白"
    )
    parser.add_argument(
        "--browser", type=str, default=None, help="指定浏览器可执行文件路径"
    )
    parser.add_argument(
        "--position",
        type=str,
        default=None,
        help="桌宠位置：top-left / top-right / bottom-left / bottom-right / center（默认）",
    )
    parser.add_argument(
        "--no-pin", action="store_true", help="不要置顶窗口"
    )
    parser.add_argument(
        "--no-server", action="store_true", help="只开窗口，不启动后端服务"
    )
    parser.add_argument(
        "--no-reuse", action="store_true", help="忽略已存在的桌宠窗口，强制新开一个"
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=None,
        help="人物缩放比例（0.1~2，默认 0.65；也可在 启动AI桌宠.cfg 里写 scale=0.65）",
    )
    parser.add_argument(
        "--no-transparent",
        action="store_true",
        help="禁用透明背景（若桌宠区域显示为纯黑，可加此参数）",
    )
    parser.add_argument(
        "--no-webview",
        action="store_true",
        help="跳过 pywebview，直接用 Edge/Chrome 应用窗口模式",
    )
    args = parser.parse_args()

    # 位置可以来自：CLI 参数 > 配置文件 启动AI桌宠.cfg > 环境变量 > 默认右下角
    position = (
        args.position
        or _read_position_from_cfg()
        or os.environ.get("AIAgentPet_POSITION")
        or "bottom-right"
    )
    log("AI Companion Agent 桌宠启动中 ...")

    enable_dpi_awareness()
    conf_host, conf_port = read_host_port()
    host = args.host or conf_host
    port = args.port or conf_port
    # 人物缩放：CLI 参数 > 配置文件 > 默认值；传给 /pet 页面的 ?scale= 参数
    # 默认 0.65（出场稍大一点；之后用户可在页面上滚轮缩放 / 拖动微调）
    scale_raw = args.scale or _read_scale_from_cfg()
    try:
        pet_scale = float(scale_raw) if scale_raw else 0.65
    except (TypeError, ValueError):
        pet_scale = 0.65
    url = f"http://{host}:{port}/pet?scale={pet_scale}"

    # --- 0. 已经有桌宠窗口就只把它拉到前台 -----------------------------
    if not args.no_reuse:
        existing = find_window_by_title(PET_WINDOW_TITLE)
        if existing:
            log("检测到已存在的桌宠窗口，直接前置。")
            focus_window(existing)
            return 0

    # --- 1. 后端服务 --------------------------------------------------
    server_process: Optional[subprocess.Popen] = None
    if port_open(host, port):
        log(f"检测到 {host}:{port} 已有服务在运行，直接复用。")
    elif args.no_server:
        show_error(
            f"{host}:{port} 上没有服务，且指定了 --no-server。\n请先运行 run_server.py。"
        )
        return 1
    else:
        log(f"启动后端服务：{resolve_python()} run_server.py")
        server_process = start_server(host, port)
        if server_process is None:
            return 1
        if not wait_for_port(host, port, timeout=600, process=server_process):
            detail = tail_file(SERVER_LOG_FILE)
            show_error(
                "后端服务启动失败或超时。\n\n"
                f"完整日志：{SERVER_LOG_FILE}\n\n"
                f"最后几行：\n{detail}"
            )
            try:
                server_process.terminate()
            except Exception:
                pass
            return 1
        log("后端服务已就绪。")

    # --- 1.5 TTS：打印当前模型，并按需自动拉起 GPT-SoVITS API ----------
    tts_model = _tts_model_in_conf()
    log(f"[TTS] conf.yaml 当前 tts_model = {tts_model}")
    gs_process: Optional[subprocess.Popen] = None
    if tts_model == "gpt_sovits_tts":
        gs_process = start_gpt_sovits()

    # --- 2. 打开桌宠窗口 ----------------------------------------------
    left, top, screen_w, screen_h = get_work_area()
    # 高分屏下把逻辑尺寸换算成物理像素，保证桌宠在任何缩放比例下大小一致
    dpi = get_dpi_scale()
    width = int(args.width * dpi)
    height = int(args.height * dpi)
    margin = int(args.margin * dpi)
    width = min(width, max(240, screen_w - margin * 2))
    height = min(height, max(240, screen_h - margin * 2))
    x, y = _calc_position(position, left, top, screen_w, screen_h, width, height, margin)
    log(
        f"屏幕工作区 {screen_w}x{screen_h}（DPI {dpi:.2f}），"
        f"窗口放到 ({x}, {y})，尺寸 {width}x{height}"
    )

    log(f"桌宠已启动：{url}")

    # --- 3. 打开桌宠窗口 ----------------------------------------------
    # 优先用 pywebview Qt 透明窗口（人物直接浮在桌面上，无白底）；
    # 不可用或 --no-webview 时，回退到 Edge/Chrome 应用窗口。
    webview_ok = False
    if not args.no_webview:
        webview_ok = run_webview_window(
            url, width, height, x, y, dpi, transparent=not args.no_transparent
        )

    if not webview_ok:
        browser = find_browser(args.browser)
        if not browser:
            show_error(
                "没有找到 Microsoft Edge 或 Google Chrome。\n"
                "请安装其中之一，或用 --browser 指定浏览器路径。"
            )
            if server_process:
                server_process.terminate()
            return 1
        log(f"使用浏览器：{browser}")

        profile_dir = (
            Path(os.environ.get("LOCALAPPDATA", str(ROOT)))
            / "AIAgentPet"
            / "browser-profile"
        )
        profile_dir.mkdir(parents=True, exist_ok=True)

        # Chrome 的 --window-size 用的是 CSS 像素，这里给逻辑尺寸即可
        command = build_browser_command(
            browser, url, args.width, args.height, x, y, profile_dir
        )
        try:
            browser_process = subprocess.Popen(command, cwd=str(ROOT))
        except Exception as e:
            show_error(f"启动浏览器失败：{e}")
            if server_process:
                server_process.terminate()
            return 1

        # --- 3. 定位窗口并置顶 --------------------------------------------
        hwnd = None
        for _ in range(60):  # 最多等 30 秒
            if browser_process.poll() is not None:
                break
            hwnd = find_window_by_title(PET_WINDOW_TITLE)
            if hwnd:
                break
            time.sleep(0.5)

        if hwnd:
            place_window(hwnd, x, y, width, height)
            log(f"窗口已移到 {position} 并置顶。")
        else:
            log("没能定位到窗口句柄，窗口位置交由浏览器参数决定（不影响使用）。")

        # 等浏览器窗口关闭
        try:
            browser_process.wait()
        except KeyboardInterrupt:
            log("收到中断信号。")

    # --- 4. 关闭窗口时收尾 --------------------------------------------
    log("桌宠窗口已关闭。")
    if server_process and server_process.poll() is None:
        log("关闭由本启动器拉起的后端服务 ...")
        try:
            server_process.terminate()
            try:
                server_process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server_process.kill()
        except Exception as e:
            log(f"关闭后端服务时出错：{e}")
    keep_alive = (_read_cfg_value("gptsovits_keep_alive") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if gs_process and gs_process.poll() is None:
        if keep_alive:
            log("[TTS] 按配置保留 GPT-SoVITS API 在后台运行（下次启动秒就绪）。")
        else:
            log("[TTS] 关闭 GPT-SoVITS API ...")
            try:
                gs_process.terminate()
                try:
                    gs_process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    gs_process.kill()
            except Exception as e:
                log(f"[TTS] 关闭 GPT-SoVITS 时出错：{e}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        show_error("桌宠启动器异常退出：\n\n" + traceback.format_exc())
        sys.exit(1)
