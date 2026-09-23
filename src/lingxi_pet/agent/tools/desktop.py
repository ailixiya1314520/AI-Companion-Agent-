# FILE: src/lingxi_pet/agent/tools/desktop.py
"""桌面文件相关工具。

让 AI 能够「查看」用户的桌面：列出文件、查找最新文件、读取文本文件、
以及用系统默认程序打开文件。

所有文件访问都被限制在「桌面目录」之内，避免 AI 越权读取整个磁盘。
桌面目录通过注册表 / 环境变量 / 常见命名多级兜底探测，
以兼容中文 Windows、OneDrive 重定向等场景。
"""

from __future__ import annotations

import os
import platform
import subprocess
from datetime import datetime
from pathlib import Path
from typing import List, Optional

# 单次最多列出的条目数
MAX_LIST_ITEMS = 100
# 查找最新文件时最多扫描的文件数，避免在超大目录上卡死
MAX_SCAN_FILES = 8000
# 认为是「文本」的扩展名，用于 read_desktop_text_file
TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".log",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".csv",
    ".tsv",
    ".xml",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".ts",
    ".py",
    ".java",
    ".c",
    ".cpp",
    ".h",
    ".cs",
    ".go",
    ".rs",
    ".sh",
    ".bat",
    ".ps1",
    ".sql",
    ".srt",
    ".vtt",
}


# --------------------------------------------------------------------------
# 桌面目录探测
# --------------------------------------------------------------------------
def _windows_desktop() -> Optional[Path]:
    """通过注册表获取 Windows 真实桌面路径（可正确处理中文 / OneDrive 重定向）。"""
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "Desktop")
        return Path(os.path.expandvars(value))
    except Exception:  # noqa: BLE001 - 注册表读取失败时静默降级
        return None


def get_desktop_dir() -> Path:
    """返回当前用户的桌面目录（探测失败时退化为用户主目录）。"""
    candidates: List[Path] = []

    if platform.system() == "Windows":
        registry_desktop = _windows_desktop()
        if registry_desktop is not None:
            candidates.append(registry_desktop)

    xdg_desktop = os.environ.get("XDG_DESKTOP_DIR")
    if xdg_desktop:
        candidates.append(Path(xdg_desktop))

    home = Path.home()
    candidates.extend(
        [
            home / "Desktop",
            home / "桌面",
            home / "デスクトップ",
            home / "바탕 화면",
        ]
    )

    # OneDrive 会把桌面重定向到 ~/OneDrive/Desktop 或 ~/OneDrive/桌面
    try:
        for onedrive in home.glob("OneDrive*"):
            if onedrive.is_dir():
                candidates.extend([onedrive / "Desktop", onedrive / "桌面"])
    except OSError:
        pass

    for candidate in candidates:
        try:
            if candidate.is_dir():
                return candidate
        except OSError:
            continue

    return home


def _resolve_in_desktop(path_str: str) -> Optional[Path]:
    """把用户/模型给出的路径解析到桌面目录内，越界返回 None。"""
    if not path_str:
        return None
    base = get_desktop_dir().resolve()
    raw = Path(path_str)
    candidate = raw if raw.is_absolute() else base / raw
    try:
        resolved = candidate.resolve()
        resolved.relative_to(base)
    except (ValueError, OSError):
        return None
    return resolved


def _human_size(size: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    return f"{size:.0f} {units[index]}" if index == 0 else f"{size:.1f} {units[index]}"


def _fmt_time(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return "unknown"


def _iter_desktop_files(
    root: Path,
    keyword: str,
    file_type: str,
    recursive: bool,
    include_dirs: bool = False,
):
    """按关键词 / 扩展名过滤桌面目录下的文件。"""
    keyword_lower = (keyword or "").strip().lower()
    extension = (file_type or "").strip().lstrip(".").lower()

    iterator = root.rglob("*") if recursive else root.iterdir()
    scanned = 0
    for path in iterator:
        scanned += 1
        if scanned > MAX_SCAN_FILES:
            break
        try:
            name = path.name
            if name.startswith("."):
                continue

            is_dir = path.is_dir()
            if is_dir and not include_dirs:
                continue
            if not is_dir and not path.is_file():
                continue

            if keyword_lower and keyword_lower not in name.lower():
                continue
            if extension and not is_dir:
                if path.suffix.lstrip(".").lower() != extension:
                    continue
            yield path
        except OSError:
            continue


# --------------------------------------------------------------------------
# 工具实现
# --------------------------------------------------------------------------
def list_desktop_files(
    keyword: str = "",
    file_type: str = "",
    limit: int = 20,
    subfolder: str = "",
) -> str:
    """列出桌面（或其子文件夹）中的文件 / 文件夹。

    :param keyword: 文件名中需包含的关键词，留空表示不过滤。
    :param file_type: 文件扩展名（如 docx / pdf / txt），留空表示所有类型。
    :param limit: 最多返回多少条，默认 20，上限 100。
    :param subfolder: 桌面下的相对子目录，留空表示桌面本身。
    """
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 20
    limit = max(1, min(limit, MAX_LIST_ITEMS))

    base = get_desktop_dir()
    root = _resolve_in_desktop(subfolder) if subfolder else base.resolve()
    if root is None:
        return "错误：只能访问桌面目录内的内容。"
    if not root.is_dir():
        return f"错误：目录不存在 -> {root}"

    entries = list(
        _iter_desktop_files(
            root, keyword, file_type, recursive=False, include_dirs=True
        )
    )

    def _mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    entries.sort(key=_mtime, reverse=True)

    if not entries:
        hint = (
            f"（关键词='{keyword}'，类型='{file_type or '*'}')"
            if (keyword or file_type)
            else ""
        )
        return f"桌面目录 {root} 下没有找到匹配的项目{hint}。"

    lines = [
        f"桌面目录：{root}",
        f"共找到 {len(entries)} 个匹配项，显示前 {min(limit, len(entries))} 个（按修改时间倒序）：",
    ]
    for index, path in enumerate(entries[:limit], 1):
        try:
            stat = path.stat()
        except OSError:
            lines.append(f"{index}. {path.name}")
            continue
        if path.is_dir():
            lines.append(
                f"{index}. [文件夹] {path.name}（修改于 {_fmt_time(stat.st_mtime)}）"
            )
        else:
            lines.append(
                f"{index}. [文件] {path.name}（{_human_size(stat.st_size)}，修改于 {_fmt_time(stat.st_mtime)}）"
            )
    return "\n".join(lines)


def find_latest_file(keyword: str = "", file_type: str = "docx") -> str:
    """在桌面上（含子文件夹）查找符合条件的、最近修改的文件。

    :param keyword: 文件名中必须包含的关键词，留空表示不限定。
    :param file_type: 文件扩展名，如 docx / xlsx / pptx / pdf / txt。
    """
    base = get_desktop_dir()
    matches = list(_iter_desktop_files(base, keyword, file_type, recursive=True))
    if not matches:
        return f"抱歉，在桌面（{base}）上没有找到包含'{keyword}'的 .{file_type} 文件。"

    def _mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    latest = max(matches, key=_mtime)
    try:
        stat = latest.stat()
        detail = f"（{_human_size(stat.st_size)}，修改于 {_fmt_time(stat.st_mtime)}）"
    except OSError:
        detail = ""
    return f"找到了最新的文件：{latest} {detail}"


def read_desktop_text_file(file_name: str, max_chars: int = 4000) -> str:
    """读取桌面上的一个文本文件内容（仅支持文本类扩展名）。

    :param file_name: 文件名或桌面内的相对路径，可只给部分文件名，会自动匹配最新的同名文件。
    :param max_chars: 最多返回的字符数，默认 4000。
    """
    try:
        max_chars = int(max_chars)
    except (TypeError, ValueError):
        max_chars = 4000
    max_chars = max(200, min(max_chars, 20000))

    target = _resolve_in_desktop(file_name)
    if target is None:
        return "错误：只能读取桌面目录内的文件。"

    if not target.is_file():
        # 允许只给部分文件名，自动模糊匹配最新的一个
        base = get_desktop_dir()
        candidates = [
            p
            for p in _iter_desktop_files(base, file_name, "", recursive=True)
            if p.is_file()
        ]
        if not candidates:
            return f"错误：在桌面上没有找到名为'{file_name}'的文件。"

        def _mtime(path: Path) -> float:
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0

        target = max(candidates, key=_mtime)

    if target.suffix.lower() not in TEXT_EXTENSIONS:
        return (
            f"错误：{target.name} 不是受支持的文本文件，"
            f"仅支持以下类型：{', '.join(sorted(TEXT_EXTENSIONS))}"
        )

    try:
        size = target.stat().st_size
    except OSError as e:
        return f"错误：无法读取文件信息：{e}"

    if size > 5 * 1024 * 1024:
        return f"错误：文件过大（{_human_size(size)}），暂不读取。"

    content: Optional[str] = None
    for encoding in ("utf-8", "utf-8-sig", "gbk", "gb18030", "latin-1"):
        try:
            with open(target, "r", encoding=encoding, errors="strict") as f:
                content = f.read(max_chars + 1)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
        except OSError as e:
            return f"错误：读取失败：{e}"

    if content is None:
        return "错误：无法解码该文件的文本内容。"

    truncated = len(content) > max_chars
    content = content[:max_chars]
    header = f"文件：{target}\n大小：{_human_size(size)}\n--- 内容开始 ---\n"
    footer = "\n--- 内容结束 ---"
    if truncated:
        footer += f"\n（内容过长，已截断，仅显示前 {max_chars} 个字符）"
    return header + content + footer


def open_desktop_file(file_name: str) -> str:
    """用系统默认程序打开桌面上的某个文件或文件夹。

    :param file_name: 文件名或桌面内的相对路径。
    """
    target = _resolve_in_desktop(file_name)
    if target is None:
        return "错误：只能打开桌面目录内的文件。"

    if not target.exists():
        base = get_desktop_dir()
        candidates = list(
            _iter_desktop_files(base, file_name, "", recursive=True, include_dirs=True)
        )
        if not candidates:
            return f"错误：在桌面上没有找到'{file_name}'。"

        def _mtime(path: Path) -> float:
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0

        target = max(candidates, key=_mtime)

    try:
        system = platform.system()
        if system == "Windows":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.run(["open", str(target)], check=False)
        else:
            subprocess.run(["xdg-open", str(target)], check=False)
        return f"已用系统默认程序打开：{target}"
    except Exception as e:  # noqa: BLE001
        return f"打开失败：{e}"


def get_desktop_info() -> str:
    """返回桌面目录的路径与顶层条目数量，用于快速了解桌面概况。"""
    base = get_desktop_dir()
    try:
        entries = [p for p in base.iterdir() if not p.name.startswith(".")]
    except OSError as e:
        return f"错误：无法读取桌面目录 {base}：{e}"
    dirs = sum(1 for p in entries if p.is_dir())
    files = len(entries) - dirs
    return f"桌面目录：{base}\n顶层包含 {files} 个文件、{dirs} 个文件夹。"


# --------------------------------------------------------------------------
# 工具定义（供 LLM 调用）
# --------------------------------------------------------------------------
from .registry import Tool  # noqa: E402  (放在末尾以避免循环导入)

DESKTOP_TOOLS: List[Tool] = [
    Tool(
        name="get_desktop_info",
        description=(
            "获取用户桌面目录的路径以及顶层包含的文件 / 文件夹数量。"
            "当用户提到'桌面''我的电脑桌面'，或你不确定桌面在哪时，先调用这个工具。"
        ),
        parameters={"type": "object", "properties": {}, "required": []},
        func=get_desktop_info,
    ),
    Tool(
        name="list_desktop_files",
        description=(
            "列出用户桌面（或其子文件夹）里的文件 / 文件夹，可按关键词和文件类型过滤，"
            "结果按修改时间倒序。当用户问'我桌面上有什么''帮我看看桌面的文档'时使用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "文件名中需包含的关键词，留空表示不过滤。",
                },
                "file_type": {
                    "type": "string",
                    "description": "文件扩展名，如 docx、pdf、txt、jpg，留空表示所有类型。",
                },
                "limit": {
                    "type": "integer",
                    "description": "最多返回多少条，默认 20，上限 100。",
                },
                "subfolder": {
                    "type": "string",
                    "description": "桌面下的相对子目录，留空表示桌面本身。",
                },
            },
            "required": [],
        },
        func=list_desktop_files,
    ),
    Tool(
        name="find_latest_file",
        description=(
            "在桌面上（含子文件夹）查找符合条件的、最近修改过的文件，返回其完整路径。"
            "适合'帮我找最新的那个 Word 文档'之类的请求。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "文件名中必须包含的关键词，留空表示不限定。",
                },
                "file_type": {
                    "type": "string",
                    "description": "文件扩展名，如 docx、xlsx、pptx、pdf、txt，默认 docx。",
                },
            },
            "required": [],
        },
        func=find_latest_file,
    ),
    Tool(
        name="read_desktop_text_file",
        description=(
            "读取桌面上的一个文本文件的内容（txt/md/json/yaml/py/csv 等文本格式）。"
            "当用户让你'看看桌面上某个文件写了什么'时使用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "file_name": {
                    "type": "string",
                    "description": "文件名或桌面内的相对路径，可只给部分文件名，会自动匹配最新的一个。",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "最多返回的字符数，默认 4000。",
                },
            },
            "required": ["file_name"],
        },
        func=read_desktop_text_file,
    ),
    Tool(
        name="open_desktop_file",
        description=(
            "用系统默认程序打开桌面上的某个文件或文件夹。"
            "当用户明确要求'打开桌面的某个文件'时使用。属于有副作用的操作。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "file_name": {
                    "type": "string",
                    "description": "文件名或桌面内的相对路径。",
                }
            },
            "required": ["file_name"],
        },
        func=open_desktop_file,
        dangerous=True,
    ),
]
