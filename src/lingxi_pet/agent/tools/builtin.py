# FILE: src/lingxi_pet/agent/tools/builtin.py
"""一些内置的、与「互动」相关的小工具。

注意：天气为演示用的模拟实现，如需真实数据请替换为真实天气 API。
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from typing import Literal
from urllib.parse import quote_plus

# 简单的进程内提醒列表（仅用于演示，重启后丢失）
_REMINDERS: list[str] = []


def get_weather(city: str) -> str:
    """获取指定城市当前的天气情况。

    :param city: 中文城市名，例如 '北京'、'上海'、'广州'。
    """
    # 注意：这是一个模拟函数。实际应用中请调用真实的天气 API（如 openweathermap）。
    if "北京" in city:
        return f"{city}现在是晴天，温度 25 摄氏度。"
    if "上海" in city:
        return f"{city}现在是小雨，温度 22 摄氏度，出门建议带伞。"
    if "广州" in city:
        return f"{city}现在是多云，温度 28 摄氏度，比较闷热。"
    return f"抱歉，暂时无法查询'{city}'的天气（当前为演示数据）。"


def set_reminder(reminder_text: str) -> str:
    """设置一个提醒事项。

    :param reminder_text: 需要提醒的具体内容。
    """
    _REMINDERS.append(reminder_text)
    return f"提醒事项 '{reminder_text}' 已经记录下来了（当前共 {len(_REMINDERS)} 条）。"


def list_reminders() -> str:
    """列出当前记录的所有提醒事项。"""
    if not _REMINDERS:
        return "目前没有任何提醒事项。"
    lines = [f"{index}. {item}" for index, item in enumerate(_REMINDERS, 1)]
    return "当前提醒事项：\n" + "\n".join(lines)


def play_music(genre: Literal["舒缓", "摇滚", "流行"] = "舒缓") -> str:
    """在浏览器中打开指定类型的音乐歌单。

    :param genre: 音乐类型，可选值为 '舒缓'、'摇滚'、'流行'，默认为 '舒缓'。
    """
    music_urls = {
        "舒缓": "https://music.163.com/#/playlist?id=3779629",  # 网易云轻音乐
        "摇滚": "https://music.163.com/#/playlist?id=71384469",  # 网易云摇滚
        "流行": "https://music.163.com/#/playlist?id=3778678",  # 网易云热歌
    }
    url = music_urls.get(genre, music_urls["舒缓"])

    try:
        system = platform.system()
        if system == "Windows":
            os.startfile(url)  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.run(["open", url], check=False)
        else:
            subprocess.run(["xdg-open", url], check=False)
        return f"好的，正在为你播放{genre}音乐。"
    except Exception as e:  # noqa: BLE001
        return f"播放音乐失败：{e}"


# ---------------------------------------------------------------------------
# 打开桌面应用
# ---------------------------------------------------------------------------
# 常见应用的别名 → 直接可执行名（Windows 系统应用 / 可通过 startfile 直接打开的目标）
_KNOWN_APPS: dict[str, list[str]] = {
    "网易云音乐": ["cloudmusic.exe"],
    "cloudmusic": ["cloudmusic.exe"],
    "微信": ["wechat.exe", "weixin.exe"],
    "weixin": ["wechat.exe", "weixin.exe"],
    "qq": ["qq.exe"],
    "记事本": ["notepad.exe"],
    "notepad": ["notepad.exe"],
    "计算器": ["calc.exe"],
    "calc": ["calc.exe"],
    "画图": ["mspaint.exe"],
    "mspaint": ["mspaint.exe"],
    "任务管理器": ["taskmgr.exe"],
    "资源管理器": ["explorer.exe"],
    "文件资源管理器": ["explorer.exe"],
    "explorer": ["explorer.exe"],
    "控制面板": ["control.exe"],
    "wps": ["wps.exe", "wpspdf.exe", "ksolaunch.exe"],
    "wps office": ["wps.exe", "wpspdf.exe", "ksolaunch.exe"],
    "wps文字": ["wps.exe"],
    "wps表格": ["et.exe"],
    "wps演示": ["wpp.exe"],
    "notion": ["notion.exe"],
}

# 开始菜单 / 桌面快捷方式搜索根目录（按需展开）
_LNK_SEARCH_ROOTS = (
    "APPDATA/Microsoft/Windows/Start Menu/Programs",
    "ProgramData/Microsoft/Windows/Start Menu/Programs",
    "USERPROFILE/Desktop",
    "USERPROFILE/OneDrive/Desktop",
    "USERPROFILE/OneDrive/桌面",
)
# 每个搜索根目录最多扫多少个文件（防止某个目录过大拖垮整个调用）
_MAX_LNK_SCAN_PER_ROOT = 4000

# 快捷方式文件名里出现这些子串的，几乎一定是「卸载 / 帮助」等辅助入口，
# 绝对不能当作用户想打开的主程序（曾经把「卸载微信.lnk」当微信打开过）。
_LNK_BLACKLIST_SUBSTRINGS = ("卸载", "uninst", "unins000", "帮助", "readme", "help")

# 常见应用的常见安装位置（环境变量展开），App Paths / 快捷方式都找不到时的兜底
_COMMON_INSTALL_DIRS: dict[str, list[str]] = {
    "wechat.exe": [
        "{ProgramFiles}/Tencent/WeChat/WeChat.exe",
        "{ProgramFiles(x86)}/Tencent/WeChat/WeChat.exe",
    ],
    "weixin.exe": [
        "{ProgramFiles}/Tencent/Weixin/Weixin.exe",
        "{ProgramFiles(x86)}/Tencent/Weixin/Weixin.exe",
        "{LocalAppData}/Programs/Tencent/Weixin/Weixin.exe",
    ],
    "qq.exe": [
        "{ProgramFiles}/Tencent/QQ/QQ.exe",
        "{ProgramFiles}/Tencent/QQNT/QQ.exe",
        "{ProgramFiles(x86)}/Tencent/QQ/Bin/QQ.exe",
        "{ProgramFiles(x86)}/Tencent/QQ/QQ.exe",
    ],
    "cloudmusic.exe": [
        "{ProgramFiles}/CloudMusic/cloudmusic.exe",
        "{LocalAppData}/Programs/cloudmusic/cloudmusic.exe",
    ],
    "steam.exe": ["{ProgramFiles(x86)}/Steam/steam.exe"],
    "spotify.exe": [
        "{AppData}/Spotify/Spotify.exe",
        "{ProgramFiles}/Spotify/Spotify.exe",
    ],
    "notion.exe": [
        "{LocalAppData}/Programs/Notion/Notion.exe",
        "{ProgramFiles}/Notion/Notion.exe",
    ],
}


def _iter_shortcuts() -> "list[str]":
    """收集开始菜单 / 桌面下的 .lnk 快捷方式路径（每个根目录扫描量有上限）。"""
    roots: list[str] = []
    for raw in _LNK_SEARCH_ROOTS:
        path = raw
        for env_key in ("APPDATA", "ProgramData", "USERPROFILE"):
            if raw.startswith(env_key + "/"):
                base = os.environ.get(env_key)
                if base:
                    path = os.path.join(base, raw.split("/", 1)[1])
                break
        if path and os.path.isdir(path):
            roots.append(path)

    found: list[str] = []
    for root in roots:
        scanned = 0
        stop = False
        for dirpath, _dirnames, filenames in os.walk(root):
            if stop:
                break
            for filename in filenames:
                scanned += 1
                if scanned > _MAX_LNK_SCAN_PER_ROOT:
                    stop = True  # 这个根目录太大，放弃它，继续下一个
                    break
                if filename.lower().endswith(".lnk"):
                    found.append(os.path.join(dirpath, filename))
    return found


def _shortcut_stem(lnk: str) -> str:
    stem = lnk.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    return stem[: -len(".lnk")] if stem.lower().endswith(".lnk") else stem


def _score_shortcut(app_name: str, stem_l: str, keywords: list[str]) -> int | None:
    """给一个快捷方式文件名打分，越高越可能是用户想打开的主程序。

    返回 None 表示应该跳过（黑名单 / 完全不匹配）。
    """
    if any(bad in stem_l for bad in _LNK_BLACKLIST_SUBSTRINGS):
        return None
    best: int | None = None
    for kw in keywords:
        if not kw or kw not in stem_l:
            continue
        if stem_l == kw:
            score = 1000  # 名字完全一致，就是它
        elif stem_l.startswith(kw):
            score = 800  # 「微信 3.2」这类前缀
        else:
            score = 600  # 包含（比如「腾讯微信」），最弱
        # 名字越短越可能是主程序（「微信」优于「微信网页版」）
        score -= min(len(stem_l), 50)
        if best is None or score > best:
            best = score
    return best


def _find_app_shortcut(app_name: str) -> "str | None":
    """在开始菜单 / 桌面快捷方式中模糊匹配应用名。"""
    keywords = [app_name.lower()]
    # '网易云音乐' 也尝试匹配拼音/英文别名（如 CloudMusic）
    for alias, exes in _KNOWN_APPS.items():
        if app_name == alias:
            keywords.extend(a.replace(".exe", "") for a in exes)

    best: tuple[int, str] | None = None
    for lnk in _iter_shortcuts():
        stem_l = _shortcut_stem(lnk).lower()
        score = _score_shortcut(app_name, stem_l, keywords)
        if score is None:
            continue
        if best is None or score > best[0]:
            best = (score, lnk)
    return best[1] if best else None


def _find_via_app_paths(exe_name: str) -> "str | None":
    """通过 Windows 注册表 App Paths 查找 exe 完整路径。"""
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            key = winreg.OpenKey(
                hive,
                rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
            )
            value, _type = winreg.QueryValueEx(key, None)
            winreg.CloseKey(key)
            candidates = [value, value.strip('"')]
            for cand in candidates:
                if not cand:
                    continue
                if os.path.isfile(cand):
                    return cand
                # 有些应用注册的是「所在目录」而不是 exe 全路径
                joined = os.path.join(cand, exe_name)
                if os.path.isfile(joined):
                    return joined
        except OSError:
            continue
    return None


def _probe_common_install_dirs(exe_name: str) -> "str | None":
    """在常见安装位置里直接找 exe（微信 / QQ 等没有注册 App Paths 时兜底）。"""
    templates = _COMMON_INSTALL_DIRS.get(exe_name.lower())
    if not templates:
        return None
    for template in templates:
        path = template
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData", "AppData"):
            token = "{" + env_key + "}"
            base = os.environ.get(env_key)
            if token in path:
                if not base:
                    path = None
                    break
                path = path.replace(token, base)
        if path and os.path.isfile(path):
            return path
    return None


def open_app(app_name: str) -> str:
    """打开用户电脑上的桌面应用程序。

    :param app_name: 应用名称，例如 '网易云音乐'、'微信'、'记事本'、'计算器'。
    """
    system = platform.system()
    app_name = (app_name or "").strip()
    if not app_name:
        return "错误：请告诉我要打开哪个应用。"

    if system == "Windows":
        # 1) 开始菜单 / 桌面快捷方式模糊匹配（跳过卸载程序等辅助入口）
        shortcut = _find_app_shortcut(app_name)
        if shortcut:
            try:
                os.startfile(shortcut)  # type: ignore[attr-defined]
                return f"成功：已经在电脑上启动「{app_name}」。"
            except OSError:
                pass

        # 2) 别名表里的 exe → App Paths 注册表 → 常见安装目录 → PATH
        for exe in _KNOWN_APPS.get(app_name, []):
            exe_path = (
                _find_via_app_paths(exe)
                or _probe_common_install_dirs(exe)
                or shutil.which(exe)
            )
            if exe_path:
                try:
                    os.startfile(exe_path)  # type: ignore[attr-defined]
                    return f"成功：已经在电脑上启动「{app_name}」。"
                except OSError:
                    continue

        # 3) 直接把名字当系统命令试一下（notepad / calc / control 等）
        if _KNOWN_APPS.get(app_name):
            try:
                os.startfile(_KNOWN_APPS[app_name][0])  # type: ignore[attr-defined]
                return f"成功：已经在电脑上启动「{app_name}」。"
            except OSError:
                pass
        return (
            f"失败：在这台电脑上没有找到「{app_name}」。"
            "请自然地告诉用户没找到这个应用，建议他确认应用名称或是否已安装，"
            "不要编造，也不要输出本条消息的原文。"
        )

    # 非 Windows：交给系统默认启动器碰碰运气
    try:
        if system == "Darwin":
            subprocess.run(["open", "-a", app_name], check=False)
        else:
            subprocess.run([app_name], check=False)
        return f"成功：已经在电脑上启动「{app_name}」。"
    except Exception as e:  # noqa: BLE001
        return f"打开「{app_name}」失败：{e}"


def _normalize_to_url(target: str) -> str:
    """把用户输入归一化成 URL：像网址就直接打开，否则用必应搜索。"""
    target = target.strip()
    # 带 scheme 的完整网址（http://xxx、https://xxx）
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", target):
        return target
    # 裸域名：无空格且含点（bilibili.com、192.168.1.1:8080/path）
    if " " not in target and re.match(r"^[\w-]+(\.[\w-]+)+(:\d+)?(/.*)?$", target):
        return "https://" + target
    # 其余当作搜索关键词
    return "https://www.bing.com/search?q=" + quote_plus(target)


def open_website(target: str) -> str:
    """用 Edge 浏览器打开网址，或用 Edge 搜索关键词。

    :param target: 网址（如 'bilibili.com'）或要搜索的内容（如 '今天杭州天气'）。
    """
    target = (target or "").strip()
    if not target:
        return "错误：请告诉我要打开的网址或要搜索的内容。"

    url = _normalize_to_url(target)

    # 优先用 Edge（App Paths 里注册了 msedge.exe）
    edge = None
    if platform.system() == "Windows":
        edge = _find_via_app_paths("msedge.exe")
    if not edge:
        edge = shutil.which("msedge") or shutil.which("msedge.exe")

    try:
        if edge:
            # Popen 不等待：浏览器进程独立运行，不阻塞服务
            subprocess.Popen([edge, "--new-window", url])
            return f"成功：已经用 Edge 打开了 {url}。"
        # 找不到 Edge，退回系统默认浏览器
        if platform.system() == "Windows":
            os.startfile(url)  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.run(["open", url], check=False)
        else:
            subprocess.run(["xdg-open", url], check=False)
        return f"成功：已经用默认浏览器打开了 {url}。"
    except Exception as e:  # noqa: BLE001
        return f"失败：打开 {url} 时出错：{e}。请自然地告诉用户打开失败，不要复述本条消息。"


# --------------------------------------------------------------------------
# 工具定义（供 LLM 调用）
# --------------------------------------------------------------------------
from .registry import Tool  # noqa: E402  (放在末尾以避免循环导入)

BUILTIN_TOOLS: list[Tool] = [
    Tool(
        name="get_weather",
        description="查询指定城市当前的天气情况（演示数据）。当用户问天气时使用。",
        parameters={
            "type": "object",
            "properties": {
                "city": {
                    "type": "string",
                    "description": "中文城市名，例如 北京、上海。",
                }
            },
            "required": ["city"],
        },
        func=get_weather,
    ),
    Tool(
        name="set_reminder",
        description="为用户设置一条提醒事项。当用户让你'提醒我…'时使用。",
        parameters={
            "type": "object",
            "properties": {
                "reminder_text": {
                    "type": "string",
                    "description": "需要提醒的具体内容。",
                }
            },
            "required": ["reminder_text"],
        },
        func=set_reminder,
    ),
    Tool(
        name="list_reminders",
        description="列出当前记录的所有提醒事项。",
        parameters={"type": "object", "properties": {}, "required": []},
        func=list_reminders,
    ),
    Tool(
        name="play_music",
        description="在浏览器中打开指定类型的音乐歌单。",
        parameters={
            "type": "object",
            "properties": {
                "genre": {
                    "type": "string",
                    "enum": ["舒缓", "摇滚", "流行"],
                    "description": "音乐类型，默认 舒缓。",
                }
            },
            "required": [],
        },
        func=play_music,
    ),
    Tool(
        name="open_website",
        description=(
            "用 Edge 浏览器打开网址或搜索内容。"
            "当用户要求'打开某个网站/网址'、'用浏览器搜一下…'、'查一下…'时使用。"
            "target 传网址（如 bilibili.com）或搜索关键词（如 今天杭州天气），"
            "工具会自动判断是网址还是搜索词。"
            "调用后只需用一句自然的话向用户确认，不要复述工具返回的原文或完整 URL。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "要打开的网址或要搜索的关键词。",
                }
            },
            "required": ["target"],
        },
        func=open_website,
    ),
    Tool(
        name="open_app",
        description=(
            "打开用户电脑上的桌面应用程序（如网易云音乐、微信、QQ、记事本、计算器等）。"
            "当用户要求'打开/启动/运行某个应用'时使用。"
            "调用后只需用一句自然的话向用户确认，不要复述工具返回的原文、路径或文件名。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "app_name": {
                    "type": "string",
                    "description": "应用名称，例如 网易云音乐、微信、记事本。",
                }
            },
            "required": ["app_name"],
        },
        func=open_app,
    ),
]
