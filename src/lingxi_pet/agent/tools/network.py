# FILE: src/lingxi_pet/agent/tools/network.py
"""联网 / 剪贴板 / 系统信息 / 截屏存档类工具。

按 ``skill/conventions.md``，这是 Fork 新增模块；对外只暴露
``NETWORK_TOOLS`` 列表，由 ``build_default_registry`` 拼进 ToolRegistry。

每个函数都返回纯字符串（与 ``ToolRegistry.execute`` 契约一致）；
网络 IO 通过 ``httpx`` 在 ``ToolRegistry.execute`` 内部的
``run_in_executor`` 中执行，主事件循环不会被阻塞。

设计要点：

- 不依赖第三方搜索 API key：默认走 DuckDuckGo 的 HTML 端点（无需鉴权），
  失败时退回 Bing 搜索结果页；
- ``fetch_url`` 走 ``httpx`` + 正则去 HTML，避免引入 ``beautifulsoup4``；
- 剪贴板 / 截屏 / 电池等系统功能都对 Windows / macOS / Linux 三平台做
  best-effort 实现，缺依赖时返回可读错误而不是抛异常；
- 不引入新依赖：所有用到的库（httpx / loguru / Pillow）都已经在
  ``pyproject.toml`` 里。
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from loguru import logger

from .registry import Tool

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

# 默认 User-Agent（很多站点会拒绝裸 httpx 默认 UA）
_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

# HTTP 客户端超时：单次工具调用最多 15 秒
_HTTP_TIMEOUT = httpx.Timeout(15.0, connect=5.0)

# 抓取单页的最大字符数（防止模型拿到 MB 级 HTML）
_MAX_FETCH_CHARS = 12_000

# 搜索结果条数上限
_MAX_SEARCH_RESULTS = 8

# DuckDuckGo HTML 端点（无需鉴权）
_DDG_HTML = "https://html.duckduckgo.com/html/?q={q}"

# Bing 搜索结果页（仅作为回退；不解析，只用作 fallback URL 文本提示）
_BING_FALLBACK = "https://www.bing.com/search?q={q}"

# 简易 HTML 标签剥离（足以应付大多数搜索结果片段）
_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_WS_RE = re.compile(r"\s+")
_HREF_RE = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)


# ---------------------------------------------------------------------------
# 工具实现
# ---------------------------------------------------------------------------
def _client_get(url: str, **kwargs) -> httpx.Response:
    """统一 GET：UA、timeout、headers 全包好。"""
    headers = kwargs.pop("headers", None) or {}
    headers.setdefault("User-Agent", _DEFAULT_UA)
    headers.setdefault("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8")
    with httpx.Client(
        timeout=_HTTP_TIMEOUT,
        follow_redirects=True,
        headers=headers,
    ) as client:
        return client.get(url, **kwargs)


def _strip_html(text: str) -> str:
    """极简 HTML 剥离：去标签 + 解码实体 + 折叠空白。"""
    if not text:
        return ""
    no_tags = _TAG_RE.sub(" ", text)
    no_tags = unescape(no_tags)
    return _MULTI_WS_RE.sub(" ", no_tags).strip()


def _decode_ddg_url(url: str) -> str:
    """DuckDuckGo 结果里链接形如 ``//duckduckgo.com/l/?uddg=...``，解开真实目标。"""
    if not url:
        return ""
    # 相对协议补全
    if url.startswith("//"):
        url = "https:" + url
    if "duckduckgo.com/l/?" in url or "uddg=" in url:
        try:
            qs = parse_qs(urlparse(url).query)
            target = qs.get("uddg", [""])[0]
            if target:
                return unquote(target)
        except Exception:  # noqa: BLE001 - 解析失败直接返回原 URL
            return url
    return url


def web_search(query: str, limit: int = 5, engine: str = "duckduckgo") -> str:
    """用搜索引擎搜索关键词，返回前若干条结果的标题/链接/摘要。

    :param query: 要搜索的内容。
    :param limit: 返回结果条数（1~8，默认 5）。
    :param engine: 搜索引擎，默认 ``duckduckgo``，可选 ``bing``（bing 退化为仅返回 URL，
        因为 Bing 结果页 JS 渲染，没有 HTML 结果可解析）。
    """
    query = (query or "").strip()
    if not query:
        return "错误：请提供要搜索的内容。"

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(limit, _MAX_SEARCH_RESULTS))

    engine = (engine or "duckduckgo").strip().lower()
    if engine != "duckduckgo":
        # 其它引擎暂未实现解析：给一个可点击的 URL 让用户自行打开
        from urllib.parse import quote_plus

        return (
            f"提示：当前仅内置 DuckDuckGo 的结果解析，「{engine}」结果页："
            f"{_BING_FALLBACK.format(q=quote_plus(query))}\n"
            "如需结构化结果，请改用 ``engine='duckduckgo'``。"
        )

    from urllib.parse import quote_plus

    url = _DDG_HTML.format(q=quote_plus(query))
    try:
        resp = _client_get(url)
    except httpx.HTTPError as e:
        logger.warning(f"web_search 请求失败：{e}")
        return (
            f"搜索失败：无法访问 DuckDuckGo（{e}）。"
            f"可以改用 ``open_website`` 打开 {_BING_FALLBACK.format(q=quote_plus(query))}。"
        )

    if resp.status_code != 200:
        return f"搜索失败：DuckDuckGo 返回 {resp.status_code}。"

    html = resp.text
    # DDG HTML：<a class="result__a" href="...">标题</a> + <a class="result__snippet">摘要</a>
    # 简化：找 result 块，按出现顺序把 (链接, 标题, 摘要) 拼出来
    # 这里用宽口径正则，避开频繁的 class 名变更。
    title_re = re.compile(
        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
        re.IGNORECASE | re.DOTALL,
    )
    snippet_re = re.compile(
        r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
        re.IGNORECASE | re.DOTALL,
    )
    titles = title_re.findall(html)
    snippets = snippet_re.findall(html)
    if not titles:
        return (
            f"未找到与「{query}」相关的结果（搜索页结构可能变了）。"
            "可以改用 ``open_website`` 打开搜索引擎结果页。"
        )

    lines = [f"（DuckDuckGo 搜索「{query}」前 {limit} 条结果）"]
    for i, (raw_url, raw_title) in enumerate(titles[:limit], 1):
        real_url = _decode_ddg_url(raw_url)
        title = _strip_html(raw_title)
        snippet = _strip_html(snippets[i - 1]) if i - 1 < len(snippets) else ""
        lines.append(f"{i}. {title}")
        lines.append(f"   链接：{real_url}")
        if snippet:
            lines.append(f"   摘要：{snippet[:300]}")
    return "\n".join(lines)


def fetch_url(url: str, max_chars: int = 4000) -> str:
    """抓取 URL 内容并返回可读文本（HTML 自动剥离）。

    :param url: 完整 URL（http/https）。
    :param max_chars: 返回的最大字符数，默认 4000，上限 12000。
    """
    url = (url or "").strip()
    if not url:
        return "错误：请提供要抓取的 URL。"
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url

    try:
        max_chars = int(max_chars)
    except (TypeError, ValueError):
        max_chars = 4000
    max_chars = max(200, min(max_chars, _MAX_FETCH_CHARS))

    try:
        resp = _client_get(url)
    except httpx.HTTPError as e:
        logger.warning(f"fetch_url 请求失败：{e}")
        return f"抓取失败：{url}（{e}）"

    ctype = resp.headers.get("content-type", "").lower()
    if "html" not in ctype and "text" not in ctype and "json" not in ctype:
        return f"无法解析：{url} 的 Content-Type 是 {ctype}（{resp.status_code}），不是文本。"

    text = _strip_html(resp.text)
    if not text:
        return f"抓取成功但内容为空：{url}（{resp.status_code}）"

    truncated = len(text) > max_chars
    text = text[:max_chars]
    header = f"URL：{url}\n状态：{resp.status_code}\n--- 内容开始 ---\n"
    footer = "\n--- 内容结束 ---"
    if truncated:
        footer += f"\n（内容过长，已截断到前 {max_chars} 个字符）"
    return header + text + footer


# --------------------------------------------------------------------------
# 剪贴板（多平台 best-effort）
# --------------------------------------------------------------------------
def _clipboard_read_impl() -> Optional[str]:
    system = platform.system()
    try:
        if system == "Windows":
            # 用 ctypes 直接读剪贴板，避免额外依赖
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            CF_UNICODETEXT = 13

            if not user32.OpenClipboard(0):
                return None
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return ""
                # kernel32.GlobalLock 返回 void*；ctypes 默认转 int
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return ""
                try:
                    # wchar 数组，按空字符终止
                    text = ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
                return text
            finally:
                user32.CloseClipboard()
        if system == "Darwin":
            out = subprocess.run(
                ["pbpaste"], capture_output=True, text=True, check=False
            )
            return out.stdout if out.returncode == 0 else None
        # Linux：尝试 xclip / xsel / wl-paste（Wayland）
        for cmd in (
            ["xclip", "-selection", "clipboard", "-o"],
            ["xsel", "--clipboard", "--output"],
            ["wl-paste"],
        ):
            if shutil.which(cmd[0]):
                out = subprocess.run(cmd, capture_output=True, text=True, check=False)
                if out.returncode == 0:
                    return out.stdout
        return None
    except Exception as e:  # noqa: BLE001 - 任意平台失败都降级
        logger.debug(f"剪贴板读取失败：{e}")
        return None


def _clipboard_write_impl(text: str) -> bool:
    system = platform.system()
    try:
        if system == "Windows":
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            CF_UNICODETEXT = 13
            GMEM_MOVEABLE = 0x0002

            if not user32.OpenClipboard(0):
                return False
            try:
                user32.EmptyClipboard()
                # 多分配一个 wchar 给终止符
                size = (len(text) + 1) * ctypes.sizeof(ctypes.c_wchar)
                handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
                if not handle:
                    return False
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    kernel32.GlobalFree(handle)
                    return False
                try:
                    ctypes.memmove(ptr, ctypes.c_wchar_p(text), size)
                finally:
                    kernel32.GlobalUnlock(handle)
                if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                    kernel32.GlobalFree(handle)
                    return False
                return True
            finally:
                user32.CloseClipboard()
        if system == "Darwin":
            proc = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE, text=True)
            proc.communicate(text)
            return proc.returncode == 0
        for cmd in (
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
            ["wl-copy"],
        ):
            if shutil.which(cmd[0]):
                proc = subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, text=True
                )
                proc.communicate(text)
                if proc.returncode == 0:
                    return True
        return False
    except Exception as e:  # noqa: BLE001
        logger.debug(f"剪贴板写入失败：{e}")
        return False


def clipboard_read() -> str:
    """读取系统剪贴板里的文本内容。

    多平台 best-effort：Windows 走 ctypes，macOS 走 pbpaste，Linux 走 xclip/xsel/wl-paste。
    """
    text = _clipboard_read_impl()
    if text is None:
        return (
            "[error] 读取剪贴板失败：当前平台没有可用的剪贴板工具"
            "（Windows 上偶遇被禁 / macOS 没有 pbpaste / Linux 上需要安装 xclip 或 xsel）。"
        )
    return text or "（剪贴板当前为空）"


def clipboard_write(text: str) -> str:
    """把一段文本写入系统剪贴板。"""
    text = (text or "").strip()
    if not text:
        return "错误：要写入剪贴板的内容不能为空。"
    if _clipboard_write_impl(text):
        return f"已把 {len(text)} 个字符写入剪贴板。"
    return (
        "[error] 写入剪贴板失败：当前平台没有可用的剪贴板工具"
        "（Linux 上需要安装 xclip / xsel / wl-copy）。"
    )


# --------------------------------------------------------------------------
# 系统信息
# --------------------------------------------------------------------------
def _try_psutil() -> Optional[Dict[str, Any]]:
    """可选依赖 psutil；项目没把它写进 pyproject，没有就优雅降级。"""
    try:
        import psutil  # type: ignore[import-not-found]

        return {
            "psutil_version": psutil.__version__,
            "virtual_memory": psutil.virtual_memory(),
            "cpu_percent": psutil.cpu_percent(interval=0.0),
            "disk_usage": psutil.disk_usage(str(Path.home())),
            "battery": psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None,
        }
    except Exception:  # noqa: BLE001 - 没装 psutil 直接走 fallback
        return None


def system_information() -> str:
    """返回当前机器的关键系统信息：OS / CPU / 内存 / 磁盘 / 电池。"""
    parts: List[str] = []

    parts.append(f"系统：{platform.system()} {platform.release()} ({platform.version()})")
    parts.append(f"架构：{platform.machine()}")
    parts.append(f"Python：{platform.python_version()}")
    parts.append(f"主机名：{platform.node()}")
    parts.append(f"当前用户：{os.environ.get('USERNAME') or os.environ.get('USER') or '?'}")

    # CPU 物理 / 逻辑核数（无需 psutil）
    cpu_count_logical = os.cpu_count() or 0
    parts.append(f"逻辑 CPU 核数：{cpu_count_logical}")

    # 磁盘：用户主目录所在盘
    try:
        usage = shutil.disk_usage(str(Path.home()))
        parts.append(
            f"主目录所在磁盘：{usage.total // (1024 ** 3)} GB 总计，"
            f"已用 {usage.used // (1024 ** 3)} GB（{usage.percent:.0f}%），"
            f"剩余 {usage.free // (1024 ** 3)} GB"
        )
    except OSError as e:
        parts.append(f"磁盘信息读取失败：{e}")

    # 内存与电池：尽量用 psutil
    psutil_info = _try_psutil()
    if psutil_info:
        vm = psutil_info["virtual_memory"]
        parts.append(
            f"内存：{vm.total // (1024 ** 3)} GB 总计，已用 {vm.percent:.0f}%"
        )
        parts.append(f"CPU 瞬时占用：{psutil_info['cpu_percent']:.0f}%")
        battery = psutil_info["battery"]
        if battery is not None:
            plugged = "（已接通电源）" if battery.power_plugged else "（使用电池）"
            parts.append(f"电池：{battery.percent:.0f}%{plugged}")
    else:
        parts.append("（未安装 psutil；内存 / 电池 / 实时 CPU 占用略过）")

    return "当前机器信息：\n" + "\n".join(parts)


# --------------------------------------------------------------------------
# 截屏存档
# --------------------------------------------------------------------------
def get_desktop_dir_fallback() -> Path:
    """复用 builtin.get_desktop_dir 的反向：等桌面取不到再退到主目录。"""
    try:
        from .builtin import get_desktop_dir

        return get_desktop_dir()
    except Exception:  # noqa: BLE001
        return Path.home()


def _safe_desktop_target(file_name: str) -> Optional[Path]:
    """把文件名解析到桌面目录内，避免越权。"""
    base = get_desktop_dir_fallback().resolve()
    raw = Path(file_name)
    target = raw if raw.is_absolute() else base / raw
    try:
        resolved = target.resolve()
        resolved.relative_to(base)
    except (ValueError, OSError):
        return None
    return resolved


def screenshot_to_file(file_name: str = "") -> str:
    """截取当前屏幕并保存为 PNG 文件（默认存到桌面）。

    :param file_name: 文件名或桌面内相对路径，留空则用 ``桌面->screenshot_YYYYMMDD_HHMMSS.png``。
    """
    try:
        from PIL import ImageGrab
    except ImportError:
        return "[error] 缺少 Pillow 依赖，无法截屏。"

    file_name = (file_name or "").strip()
    if file_name:
        target = _safe_desktop_target(file_name)
        if target is None:
            return "错误：只能保存到桌面目录中（避免越权写入系统其它位置）。"
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = get_desktop_dir_fallback() / f"screenshot_{stamp}.png"

    try:
        image = ImageGrab.grab()
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target, format="PNG")
        size = target.stat().st_size
        return f"已截屏并保存到：{target}（{size // 1024} KB）"
    except OSError as e:
        return f"截屏失败：{e}"
    except Exception as e:  # noqa: BLE001
        return f"截屏失败：{e}"


# --------------------------------------------------------------------------
# 工具定义（供 LLM 调用）
# --------------------------------------------------------------------------
NETWORK_TOOLS: List[Tool] = [
    Tool(
        name="web_search",
        description=(
            "用搜索引擎搜索关键词，返回若干条结果的标题 / 链接 / 摘要。"
            "当用户问「查一下…」「搜索…」「…是什么」且需要事实性结果时使用。"
            "区别于 ``open_website``：本工具返回纯文本，不需要打开浏览器。"
            "如果用户明确想看网页（带渲染），改用 ``open_website``。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "要搜索的关键词或问题。",
                },
                "limit": {
                    "type": "integer",
                    "description": "返回结果条数，1~8，默认 5。",
                },
                "engine": {
                    "type": "string",
                    "enum": ["duckduckgo", "bing"],
                    "description": "搜索引擎，默认 duckduckgo（无需 API key）。",
                },
            },
            "required": ["query"],
        },
        func=web_search,
    ),
    Tool(
        name="fetch_url",
        description=(
            "抓取一个 URL 的内容并把 HTML 剥成纯文本返回。"
            "当用户给了具体链接、希望「看看这个页面写了什么」时使用。"
            "对需要登录 / 复杂 JS 渲染的页面效果有限，那种情况建议用 open_website。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "完整 URL，例如 https://example.com/article。",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "返回的最大字符数，默认 4000，上限 12000。",
                },
            },
            "required": ["url"],
        },
        func=fetch_url,
    ),
    Tool(
        name="clipboard_read",
        description=(
            "读取系统剪贴板里的文本内容。当用户问「我刚才复制的什么」「剪贴板里是什么」时使用。"
        ),
        parameters={"type": "object", "properties": {}, "required": []},
        func=clipboard_read,
    ),
    Tool(
        name="clipboard_write",
        description=(
            "把一段文本写入系统剪贴板。"
            "当用户说「帮我把这个复制一下」「把这段话放到剪贴板」时使用。"
            "调用后只需用一句自然的话向用户确认。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "要写入剪贴板的内容。",
                }
            },
            "required": ["text"],
        },
        func=clipboard_write,
    ),
    Tool(
        name="system_information",
        description=(
            "返回当前电脑的关键系统信息（OS、CPU、内存、磁盘、电池）。"
            "当用户问「我电脑什么配置」「内存还剩多少」「现在用电池还是电源」时使用。"
        ),
        parameters={"type": "object", "properties": {}, "required": []},
        func=system_information,
    ),
    Tool(
        name="screenshot_to_file",
        description=(
            "截取当前屏幕并保存为 PNG（默认存到桌面）。"
            "与 ``look_at_screen`` 不同：本工具只保存画面文件，不返回内容描述。"
            "适合「帮我截个屏存下来」「存一下当前界面」这类请求。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "file_name": {
                    "type": "string",
                    "description": (
                        "文件名或桌面内相对路径，例如 ``meeting_2025.png``。"
                        "留空则自动用 ``screenshot_YYYYMMDD_HHMMSS.png``。"
                    ),
                }
            },
            "required": [],
        },
        func=screenshot_to_file,
    ),
]

__all__ = ["NETWORK_TOOLS"]