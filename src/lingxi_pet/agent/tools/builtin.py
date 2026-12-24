# FILE: src/lingxi_pet/agent/tools/builtin.py
"""一些内置的、与「互动」相关的小工具。

天气走 Open-Meteo 免费 API（无需 API key，国内可达）：
先地理编码拿经纬度，再查 current + 1 天预报，结果缓存 10 分钟。
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import threading
import time
from typing import Literal
from urllib.parse import quote_plus

# 简单的进程内提醒列表（仅用于演示，重启后丢失）
_REMINDERS: list[str] = []

# --------------------------------------------------------------------------- #
# 真实天气（Open-Meteo，免费无 key）                                        #
# --------------------------------------------------------------------------- #
_WEATHER_CACHE: dict[str, tuple[float, str]] = {}
_WEATHER_CACHE_TTL = 600.0  # 10 分钟
_WEATHER_LOCK = threading.Lock()

# WMO weather code → 中文描述
_WMO_CODES: dict[int, str] = {
    0: "晴",
    1: "大致晴朗",
    2: "局部多云",
    3: "阴",
    45: "有雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "大毛毛雨",
    56: "冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "小阵雨",
    81: "阵雨",
    82: "强阵雨",
    85: "小阵雪",
    86: "大阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴冰雹",
    99: "强雷阵雨伴冰雹",
}


def _describe_weather_code(code: int) -> str:
    return _WMO_CODES.get(code, f"天气代码 {code}")


def _wind_scale(kmh: float) -> str:
    if kmh < 12:
        return "微风"
    if kmh < 29:
        return "有点风"
    if kmh < 50:
        return "风较大"
    return "大风"


def _geocode(city: str) -> tuple[float, float, str] | None:
    """中文城市名 → (纬度, 经度, 标准名)。找不到返回 None。"""
    import httpx

    url = "https://geocoding-api.open-meteo.com/v1/search"
    resp = httpx.get(
        url,
        params={"name": city, "count": 1, "language": "zh", "format": "json"},
        timeout=8.0,
    )
    resp.raise_for_status()
    results = (resp.json() or {}).get("results") or []
    if not results:
        return None
    first = results[0]
    return (
        float(first["latitude"]),
        float(first["longitude"]),
        str(first.get("name", city)),
    )


def _fetch_weather(city: str) -> str:
    import httpx

    geo = _geocode(city)
    if geo is None:
        return (
            f"没找到「{city}」这个地方，试试更常见的写法（如 北京、上海、Hangzhou）？"
        )

    lat, lon, canonical = geo
    url = "https://api.open-meteo.com/v1/forecast"
    resp = httpx.get(
        url,
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,"
            "weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": 2,
        },
        timeout=10.0,
    )
    resp.raise_for_status()
    data = resp.json()

    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    temp = cur.get("temperature_2m")
    feels = cur.get("apparent_temperature")
    hum = cur.get("relative_humidity_2m")
    code = int(cur.get("weather_code") or 0)
    wind = cur.get("wind_speed_10m")
    desc = _describe_weather_code(code)

    parts = [f"{canonical}现在{desc}"]
    if temp is not None:
        parts.append(f"气温 {temp:.0f}℃")
    if feels is not None and abs(feels - temp) >= 2:
        parts.append(f"体感 {feels:.0f}℃")
    if hum is not None:
        parts.append(f"湿度 {hum:.0f}%")
    if wind is not None:
        parts.append(f"{_wind_scale(wind)}")
    line1 = "，".join(parts) + "。"

    line2 = ""
    try:
        tmax = (daily.get("temperature_2m_max") or [None])[0]
        tmin = (daily.get("temperature_2m_min") or [None])[0]
        rain = (daily.get("precipitation_probability_max") or [None])[0]
        tips = []
        if tmax is not None and tmin is not None:
            tips.append(f"今天 {tmin:.0f}~{tmax:.0f}℃")
        if rain is not None and rain >= 40:
            tips.append(f"降水概率 {rain:.0f}%，出门记得带伞")
        elif tmax is not None and tmax >= 33:
            tips.append("天气挺热，注意防暑")
        elif tmin is not None and tmin <= 3:
            tips.append("气温偏低，多穿一点")
        if tips:
            line2 = "；".join(tips) + "。"
    except Exception:  # noqa: BLE001
        pass

    return line1 + line2


def get_weather(city: str) -> str:
    """获取指定城市当前的天气情况（真实数据，Open-Meteo）。

    :param city: 中文城市名，例如 '北京'、'上海'、'广州'。
    """
    key = city.strip()
    if not key:
        return "想查哪个城市的天气呀？告诉我城市名就好。"

    with _WEATHER_LOCK:
        cached = _WEATHER_CACHE.get(key)
        if cached and time.time() - cached[0] < _WEATHER_CACHE_TTL:
            return cached[1]

    try:
        result = _fetch_weather(key)
    except Exception as e:  # noqa: BLE001 - 网络/解析失败不影响对话
        return f"抱歉，暂时查不到「{key}」的天气（网络问题：{e}），一会儿再试试？"

    with _WEATHER_LOCK:
        _WEATHER_CACHE[key] = (time.time(), result)
    return result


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


# --------------------------------------------------------------------------
# 站内搜索：把「在 B 站搜一下某视频」这类请求变成对应网站的搜索结果页
# --------------------------------------------------------------------------
# 站点别名 → 内部 key（key 统一小写比较）
_SITE_ALIASES: dict[str, str] = {
    # 视频 / 直播
    "b站": "bilibili",
    "哔哩哔哩": "bilibili",
    "哔哩": "bilibili",
    "bili": "bilibili",
    "小破站": "bilibili",
    "youtube.com": "youtube",
    "油管": "youtube",
    "yt": "youtube",
    "抖音": "douyin",
    # 社区 / 问答
    "知乎": "zhihu",
    "微博": "weibo",
    "小红书": "xiaohongshu",
    "xhs": "xiaohongshu",
    "豆瓣": "douban",
    "贴吧": "tieba",
    "百度贴吧": "tieba",
    "头条": "toutiao",
    "今日头条": "toutiao",
    "推特": "twitter",
    "x": "twitter",
    # 购物
    "淘宝": "taobao",
    "京东": "jd",
    "jd.com": "jd",
    # 代码 / 技术
    "码云": "gitee",
    "gitee.com": "gitee",
    "掘金": "juejin",
    "pypi.org": "pypi",
    # 搜索 / 百科
    "百度": "baidu",
    "谷歌": "google",
    "必应": "bing",
    "ddg": "duckduckgo",
    "wiki": "wikipedia",
    "维基": "wikipedia",
    "维基百科": "wikipedia",
    # 音乐
    "网易云": "netease_music",
    "网易云音乐": "netease_music",
    "qq音乐": "qq_music",
    "qqmusic": "qq_music",
}

# 站内搜索 URL 模板，{q} 为 URL 编码后的关键词
_SITE_SEARCH_URLS: dict[str, str] = {
    "bilibili": "https://search.bilibili.com/all?keyword={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "douyin": "https://www.douyin.com/search/{q}",
    "zhihu": "https://www.zhihu.com/search?type=content&q={q}",
    "weibo": "https://s.weibo.com/weibo?q={q}",
    "xiaohongshu": "https://www.xiaohongshu.com/search_result?keyword={q}",
    "douban": "https://www.douban.com/search?q={q}",
    "tieba": "https://tieba.baidu.com/f/search/res?qw={q}",
    "taobao": "https://s.taobao.com/search?q={q}",
    "jd": "https://search.jd.com/Search?keyword={q}",
    "github": "https://github.com/search?q={q}",
    "gitee": "https://search.gitee.com/?q={q}",
    "stackoverflow": "https://stackoverflow.com/search?q={q}",
    "csdn": "https://so.csdn.net/so/search?q={q}",
    "juejin": "https://juejin.cn/search?query={q}",
    "pypi": "https://pypi.org/search/?q={q}",
    "baidu": "https://www.baidu.com/s?wd={q}",
    "google": "https://www.google.com/search?q={q}",
    "bing": "https://www.bing.com/search?q={q}",
    "duckduckgo": "https://duckduckgo.com/?q={q}",
    "wikipedia": "https://zh.wikipedia.org/w/index.php?search={q}",
    "twitter": "https://twitter.com/search?q={q}",
    "toutiao": "https://so.toutiao.com/search?keyword={q}",
    "netease_music": "https://music.163.com/#/search/m/?s={q}",
    "qq_music": "https://y.qq.com/n/ryqq/search?w={q}",
}

# 站点中文显示名（用于给模型/用户的自然语言确认）
_SITE_DISPLAY: dict[str, str] = {
    "bilibili": "B站",
    "youtube": "YouTube",
    "douyin": "抖音",
    "zhihu": "知乎",
    "weibo": "微博",
    "xiaohongshu": "小红书",
    "douban": "豆瓣",
    "tieba": "百度贴吧",
    "taobao": "淘宝",
    "jd": "京东",
    "github": "GitHub",
    "gitee": "Gitee",
    "stackoverflow": "Stack Overflow",
    "csdn": "CSDN",
    "juejin": "掘金",
    "pypi": "PyPI",
    "baidu": "百度",
    "google": "Google",
    "bing": "必应",
    "duckduckgo": "DuckDuckGo",
    "wikipedia": "维基百科",
    "twitter": "X（推特）",
    "toutiao": "今日头条",
    "netease_music": "网易云音乐",
    "qq_music": "QQ 音乐",
}

# 「在 <站点> 里搜 <关键词>」的自然语言识别
_SITE_SEARCH_TEXT_RE = re.compile(
    r"(?:在|去|到|用|打开)?\s*([^\s，,。；;:：]{1,24}?)\s*(?:里|上|中|上面|里面)?\s*"
    r"(?:搜索|搜一下|搜下|搜一搜|搜搜|搜|查找|查一下|查查|查询|找一下)\s*[：:，,]?\s*(.+)"
)

# 站点名尾巴上常见的赘词，归一化时去掉
_SITE_NAME_SUFFIXES = ("网站", "官网", "网", "里", "上", "中")
# 域名后缀（bilibili.com → bilibili）
_DOMAIN_SUFFIX_RE = re.compile(
    r"\.(?:com|cn|net|org|tv|io|co|me|cc|xyz)(?:\..+)?$", re.IGNORECASE
)
# 宽松匹配用的别名列表：按长度倒序，且排除单字符（如 'x'）避免误判
_LOOSE_SITE_ALIASES = tuple(
    sorted((a for a in _SITE_ALIASES if len(a) > 1), key=len, reverse=True)
)


def _resolve_site(site: str) -> "str | None":
    """把站点名（中英文、别名、带赘词/前导语）归一化成内部 key。

    宽容处理这些写法：
    * ``知乎网`` / ``B站上``  → 去掉尾巴赘词；
    * ``bilibili.com``        → 去掉域名后缀；
    * ``帮我在B站``           → 以别名结尾也算命中（自然语言切分的常见结果）。
    """
    if not site:
        return None
    key = site.strip().lower()
    key = key.lstrip("@").strip("：:，,。.、 \"'")
    if not key:
        return None

    candidates = [key]

    # 去掉域名后缀（bilibili.com → bilibili）
    without_domain = _DOMAIN_SUFFIX_RE.sub("", key)
    if without_domain and without_domain != key:
        candidates.append(without_domain)

    # 去掉尾巴上的赘词（知乎网 → 知乎、B站上 → B站）
    for base in list(candidates):
        for suffix in _SITE_NAME_SUFFIXES:
            if base.endswith(suffix) and len(base) > len(suffix):
                candidates.append(base[: -len(suffix)])
                break

    # 1) 精确匹配
    for candidate in candidates:
        if candidate in _SITE_SEARCH_URLS:
            return candidate
        if candidate in _SITE_ALIASES:
            return _SITE_ALIASES[candidate]

    # 2) 宽松匹配：候选串以某个别名结尾（兼容「帮我在B站」这种带前导语的情况）
    for candidate in candidates:
        for alias in _LOOSE_SITE_ALIASES:
            if candidate.endswith(alias):
                return _SITE_ALIASES[alias]

    return None


def _build_site_search_url(site: str, keyword: str) -> "tuple[str, str] | None":
    """构造站内搜索 URL，返回 (站点 key, URL)；站点不认识或关键词为空则返回 None。"""
    key = _resolve_site(site)
    keyword = (keyword or "").strip()
    if key is None or not keyword:
        return None
    return key, _SITE_SEARCH_URLS[key].format(q=quote_plus(keyword))


def _parse_site_search_text(text: str) -> "tuple[str, str] | None":
    """从自然语言里识别「在 B 站搜索某视频」这类表达。

    只有站点名能在别名表里解析成功时才认定，避免把「帮我搜索一下天气」
    里的普通词误判成站点。
    """
    match = _SITE_SEARCH_TEXT_RE.search(text)
    if not match:
        return None
    key = _resolve_site(match.group(1))
    if key is None:
        return None
    keyword = match.group(2).strip().strip("的了吗吧。！!？?")
    if not keyword:
        return None
    return key, keyword


def _find_edge() -> "str | None":
    """定位 Edge 可执行文件（Windows 上优先走 App Paths 注册表）。"""
    edge = None
    if platform.system() == "Windows":
        edge = _find_via_app_paths("msedge.exe")
    return edge or shutil.which("msedge") or shutil.which("msedge.exe")


def _open_url(url: str) -> "str | None":
    """用浏览器打开 URL；成功返回 None，失败返回错误说明。

    优先 Edge（Popen 不等待，浏览器独立运行、不阻塞服务），找不到就退回系统默认浏览器。
    """
    try:
        edge = _find_edge()
        if edge:
            subprocess.Popen([edge, "--new-window", url])
            return None
        if platform.system() == "Windows":
            os.startfile(url)  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.run(["open", url], check=False)
        else:
            subprocess.run(["xdg-open", url], check=False)
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)


def _normalize_target(target: str) -> "tuple[str, str | None]":
    """把用户输入归一化成 (URL, 站内搜索的站点显示名)。

    判定顺序：
    1. 带 scheme 的完整网址 → 直接打开；
    2. 裸域名（bilibili.com）→ 补 https 打开；
    3. 「在 B 站搜索某视频」这类表达 → 对应网站的搜索结果页；
    4. 其余当关键词 → 必应搜索。
    """
    target = target.strip()
    # 1) 带 scheme 的完整网址（http://xxx、https://xxx）
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", target):
        return target, None
    # 2) 裸域名：无空格且含点（bilibili.com、192.168.1.1:8080/path）
    if " " not in target and re.match(r"^[\w-]+(\.[\w-]+)+(:\d+)?(/.*)?$", target):
        return "https://" + target, None
    # 3) 站内搜索的自然语言表达
    site_search = _parse_site_search_text(target)
    if site_search:
        key, keyword = site_search
        return _SITE_SEARCH_URLS[key].format(q=quote_plus(keyword)), _SITE_DISPLAY[key]
    # 4) 其余当作搜索关键词
    return "https://www.bing.com/search?q=" + quote_plus(target), None


def open_website(target: str) -> str:
    """用浏览器打开网址、做站内搜索，或用搜索引擎搜索关键词。

    :param target: 网址（如 'bilibili.com'）、站内搜索表达（如 '在B站搜索猫视频'）
        或要搜索的内容（如 '今天杭州天气'）。
    """
    target = (target or "").strip()
    if not target:
        return "错误：请告诉我要打开的网址或要搜索的内容。"

    url, site_display = _normalize_target(target)

    error = _open_url(url)
    if error:
        return (
            f"失败：打开 {url} 时出错：{error}。"
            "请自然地告诉用户打开失败，不要复述本条消息。"
        )
    if site_display:
        return f"成功：已经在{site_display}里搜索并打开了结果页。"
    return f"成功：已经用浏览器打开了 {url}。"


def search_on_site(site: str, keyword: str) -> str:
    """在指定网站的站内搜索里查询关键词，并用浏览器打开搜索结果页。

    :param site: 网站名，例如 'bilibili'（B站）、'知乎'、'youtube'、'淘宝'、'github'。
    :param keyword: 要搜索的关键词，例如 '猫猫视频'。
    """
    keyword = (keyword or "").strip()
    site = (site or "").strip()
    if not keyword:
        return "错误：请告诉我要搜索的关键词。"

    built = _build_site_search_url(site, keyword)
    if built is None:
        # 站点不认识：退回全网搜索，保证「至少能搜到」
        url = "https://www.bing.com/search?q=" + quote_plus(f"{site} {keyword}".strip())
        error = _open_url(url)
        if error:
            return f"失败：搜索时出错：{error}。"
        return (
            f"提示：没有内置「{site}」的站内搜索，已改用全网搜索打开结果页。"
            "请自然地告诉用户已经帮他搜了，不要复述本条消息。"
        )

    key, url = built
    error = _open_url(url)
    if error:
        return f"失败：在{_SITE_DISPLAY[key]}搜索时出错：{error}。"
    return f"成功：已经在{_SITE_DISPLAY[key]}里搜索「{keyword}」，结果页已打开。"


# --------------------------------------------------------------------------
# 工具定义（供 LLM 调用）
# --------------------------------------------------------------------------
from .registry import Tool  # noqa: E402  (放在末尾以避免循环导入)

BUILTIN_TOOLS: list[Tool] = [
    Tool(
        name="get_weather",
        description="查询指定城市当前的真实天气（气温、体感、湿度、风力、今日温度范围和降水提示）。当用户问天气时使用。",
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
            "用浏览器打开网址，或做一次搜索。"
            "当用户要求'打开某个网站/网址'、'搜一下…'、'查一下…'时使用。"
            "target 可以传网址（如 bilibili.com）、"
            "站内搜索的长句（如 在B站搜索猫猫视频），"
            "或搜索关键词（如 今天杭州天气）——工具会自动判断意图。"
            "如果用户明确指定了要搜的网站，优先用 search_on_site。"
            "调用后只需用一句自然的话向用户确认，不要复述工具返回的原文或完整 URL。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": (
                        "要打开的网址、要搜索的关键词，或'在XX里搜YY'这样的表达。"
                    ),
                }
            },
            "required": ["target"],
        },
        func=open_website,
    ),
    Tool(
        name="search_on_site",
        description=(
            "在指定网站的站内搜索里搜关键词，并打开搜索结果页。"
            "当用户说'在B站搜一下某视频'、'去知乎查查…'、'淘宝搜一下…'、"
            "'YouTube 上搜…'时使用（用户指明了网站就用这个工具）。"
            "site 传网站名，keyword 传搜索词；"
            "内置站点：bilibili(B站)、youtube、douyin(抖音)、zhihu(知乎)、weibo(微博)、"
            "xiaohongshu(小红书)、douban(豆瓣)、tieba(贴吧)、taobao(淘宝)、jd(京东)、"
            "github、gitee、stackoverflow、csdn、juejin(掘金)、pypi、baidu(百度)、"
            "google、bing(必应)、duckduckgo、wikipedia(维基百科)、twitter(X)、"
            "toutiao(头条)、netease_music(网易云音乐)、qq_music(QQ音乐)。"
            "调用后只需用一句自然的话向用户确认，不要复述工具返回的原文或完整 URL。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "site": {
                    "type": "string",
                    "description": "网站名，例如 bilibili、知乎、taobao、github。",
                },
                "keyword": {
                    "type": "string",
                    "description": "要搜索的关键词，例如 猫猫视频、杭州天气。",
                },
            },
            "required": ["site", "keyword"],
        },
        func=search_on_site,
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
