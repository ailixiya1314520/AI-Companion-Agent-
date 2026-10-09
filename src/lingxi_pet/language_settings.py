# FILE: src/lingxi_pet/language_settings.py
"""对话框语言设置：回复语言 / 语音合成语言 / 语音识别语言。

三个维度互相独立：

- ``reply_language``  回复语言 —— 通过动态系统提示词注入，下一句对话立即生效；
- ``speech_language`` 合成语言 —— 直接改 live TTS 引擎实例的语言字段（如
  GPT-SoVITS 的 ``text_lang``），立即生效，无需重启；
- ``asr_language``    识别语言 —— 直接改 live ASR 引擎实例的语言字段
  （SenseVoice 这类多语言模型本身自动识别，改不动时会如实回报）。

状态文件：项目根目录 ``language_state/pet_language.json``，与 affinity_state /
xp_state / reminders 同级，删掉即恢复默认。任何一步失败都静默降级 ——
语言设置绝不能把对话搞崩。
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from loguru import logger

STATE_DIR = Path("language_state")
STATE_FILE = STATE_DIR / "pet_language.json"

# 设置项的取值域（value -> 界面标签）
REPLY_LANGUAGE_OPTIONS: Dict[str, str] = {
    "auto": "跟随用户",
    "zh": "简体中文",
    "en": "English",
    "ja": "日本語",
}
SPEECH_LANGUAGE_OPTIONS: Dict[str, str] = {
    "": "跟随配置",
    "zh": "中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "yue": "粤语",
}
ASR_LANGUAGE_OPTIONS: Dict[str, str] = {
    "": "跟随配置",
    "auto": "自动识别",
    "zh": "中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "yue": "粤语",
}

OPTION_TABLE = {
    "reply_language": REPLY_LANGUAGE_OPTIONS,
    "speech_language": SPEECH_LANGUAGE_OPTIONS,
    "asr_language": ASR_LANGUAGE_OPTIONS,
}

DEFAULTS: Dict[str, str] = {
    "reply_language": "auto",
    "speech_language": "",
    "asr_language": "",
}

# 语言字段在引擎 / 配置对象上的候选属性名（GPT-SoVITS 用 text_lang，
# melo / x_tts / coqui 用 language，groq whisper 用 lang）
_LANG_ATTR_CANDIDATES = ("text_lang", "language", "lang")

# 回复语言 -> 提示词里的约束句
_REPLY_LANGUAGE_RULES = {
    "zh": "无论用户用什么语言，你都必须用简体中文回复。",
    "en": "Always reply in English, no matter which language the user writes in.",
    "ja": "ユーザーがどの言語で話しても、必ず日本語で返答してください。",
}

_LOCK = threading.Lock()
_settings: Optional[Dict[str, str]] = None


# --------------------------------------------------------------------------- #
# 读写状态
# --------------------------------------------------------------------------- #
def _sanitize(raw: Any) -> Dict[str, str]:
    """把任意输入收敛成合法的设置字典（非法值回落到默认）。"""
    data = raw if isinstance(raw, dict) else {}
    result = dict(DEFAULTS)
    for key, options in OPTION_TABLE.items():
        value = data.get(key, DEFAULTS[key])
        value = "" if value is None else str(value).strip().lower()
        if value in options:
            result[key] = value
    return result


def load_settings() -> Dict[str, str]:
    """读取设置（内存缓存，首次访问时从磁盘加载）。"""
    global _settings
    with _LOCK:
        if _settings is not None:
            return dict(_settings)
        raw: Any = {}
        try:
            if STATE_FILE.exists():
                raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            logger.warning(f"读取语言设置失败，使用默认值：{e}")
        _settings = _sanitize(raw)
        return dict(_settings)


def save_settings(settings: Dict[str, str]) -> None:
    global _settings
    with _LOCK:
        _settings = _sanitize(settings)
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            STATE_FILE.write_text(
                json.dumps(_settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"保存语言设置失败（本次仍生效）：{e}")


# --------------------------------------------------------------------------- #
# 提示词
# --------------------------------------------------------------------------- #
def build_prompt_block(settings: Optional[Dict[str, str]] = None) -> str:
    """把回复语言设置转成一段注入系统提示词的要求。"""
    settings = settings or load_settings()
    reply = settings.get("reply_language", "auto")
    if reply == "auto":
        rule = (
            "用与用户相同的语言回复：用户说中文就用中文，说英语就用英语，"
            "不要无故切换语言。"
        )
    else:
        rule = _REPLY_LANGUAGE_RULES.get(reply, "")
    if not rule:
        return ""
    return f"## 语言要求\n- {rule}"


def bind_language_to_context(context: Any) -> str:
    """把语言要求写进 agent 的动态系统提示词分段（与好感度等模块同机制）。"""
    try:
        block = build_prompt_block()
        agent = getattr(context, "agent_engine", None)
        if agent is not None and hasattr(agent, "set_extra_prompt_section"):
            agent.set_extra_prompt_section("language", block)
        return block
    except Exception as e:  # noqa: BLE001
        logger.warning(f"语言设置注入失败：{e}")
        return ""


# --------------------------------------------------------------------------- #
# 应用到引擎
# --------------------------------------------------------------------------- #
def _provider_key(config: Any, provider_field: str) -> str:
    try:
        return str(getattr(config, provider_field, "") or "")
    except Exception:  # noqa: BLE001
        return ""


def _set_engine_language(engine: Any, language: str) -> Optional[str]:
    """给 live 引擎实例设置语言字段，返回实际改动的属性名（改不了返回 None）。"""
    if engine is None or not language:
        return None
    for attr in _LANG_ATTR_CANDIDATES:
        if hasattr(engine, attr):
            try:
                setattr(engine, attr, language)
                return attr
            except Exception:  # noqa: BLE001
                continue
    return None


def _set_config_language(
    provider_config: Any, attr: Optional[str], language: str
) -> None:
    """同步写回配置对象，避免引擎重建后语言又回到旧值。"""
    if provider_config is None or not attr or not language:
        return
    if hasattr(provider_config, attr):
        try:
            setattr(provider_config, attr, language)
        except Exception:  # noqa: BLE001
            pass


def apply_to_context(
    context: Any, settings: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """把设置应用到 live TTS / ASR 引擎。

    Returns:
        ``{"tts": {...}, "asr": {...}}`` 形式的生效情况，便于接口回显给界面。
    """
    settings = settings or load_settings()
    result: Dict[str, Any] = {"tts": {}, "asr": {}}
    character_config = getattr(context, "character_config", None)
    if character_config is None:
        return result

    # ---- TTS ----
    speech_language = settings.get("speech_language", "")
    tts_config = getattr(character_config, "tts_config", None)
    tts_provider = _provider_key(tts_config, "tts_model")
    result["tts"] = {
        "provider": tts_provider,
        "requested": speech_language,
        "applied": False,
        "field": None,
    }
    if speech_language and tts_config is not None:
        provider_config = getattr(tts_config, tts_provider, None)
        attr = _set_engine_language(
            getattr(context, "tts_engine", None), speech_language
        )
        if attr is None:
            # 引擎没有语言字段时，退一步尝试通过配置对象的已知属性名
            for candidate in _LANG_ATTR_CANDIDATES:
                if provider_config is not None and hasattr(provider_config, candidate):
                    attr = candidate
                    break
        if attr:
            _set_config_language(provider_config, attr, speech_language)
            result["tts"]["applied"] = True
            result["tts"]["field"] = attr

    # ---- ASR ----
    asr_language = settings.get("asr_language", "")
    asr_config = getattr(character_config, "asr_config", None)
    asr_provider = _provider_key(asr_config, "asr_model")
    result["asr"] = {
        "provider": asr_provider,
        "requested": asr_language,
        "applied": False,
        "field": None,
    }
    if asr_language:
        provider_config = getattr(asr_config, asr_provider, None)
        # 部分 ASR 引擎用 "" 表示自动识别
        value = "" if asr_language == "auto" else asr_language
        attr = _set_engine_language(getattr(context, "asr_engine", None), value)
        if attr:
            _set_config_language(provider_config, attr, value)
            result["asr"]["applied"] = True
            result["asr"]["field"] = attr

    return result


def apply_language_settings(context: Any) -> Dict[str, Any]:
    """启动时调用：恢复上次选择的语言，顺带把提示词注入一次。"""
    settings = load_settings()
    applied = apply_to_context(context, settings)
    bind_language_to_context(context)
    if settings.get("speech_language") or settings.get("asr_language"):
        logger.info(
            f"🌐 语言设置已恢复：回复={settings.get('reply_language')} "
            f"语音={settings.get('speech_language') or '跟随配置'} "
            f"识别={settings.get('asr_language') or '跟随配置'}"
        )
    return applied


# --------------------------------------------------------------------------- #
# 供 /api/language 使用
# --------------------------------------------------------------------------- #
def describe_engines(context: Any) -> Dict[str, Any]:
    """回报当前引擎对运行时语言切换的支持情况，界面据此提示用户。"""
    character_config = getattr(context, "character_config", None)
    info: Dict[str, Any] = {"tts": {}, "asr": {}}
    if character_config is None:
        return info

    tts_config = getattr(character_config, "tts_config", None)
    tts_provider = _provider_key(tts_config, "tts_model")
    tts_engine = getattr(context, "tts_engine", None)
    tts_field = next((a for a in _LANG_ATTR_CANDIDATES if hasattr(tts_engine, a)), None)
    info["tts"] = {
        "provider": tts_provider,
        "switchable": bool(tts_field),
        "field": tts_field,
        "current": getattr(tts_engine, tts_field, "") if tts_field else "",
    }

    asr_config = getattr(character_config, "asr_config", None)
    asr_provider = _provider_key(asr_config, "asr_model")
    asr_engine = getattr(context, "asr_engine", None)
    asr_field = next((a for a in _LANG_ATTR_CANDIDATES if hasattr(asr_engine, a)), None)
    info["asr"] = {
        "provider": asr_provider,
        "switchable": bool(asr_field),
        "field": asr_field,
        "current": getattr(asr_engine, asr_field, "") if asr_field else "",
    }
    return info


def options_payload() -> Dict[str, list]:
    """把选项表转成界面友好的列表结构。"""
    return {
        key: [{"value": value, "label": label} for value, label in table.items()]
        for key, table in OPTION_TABLE.items()
    }


def update_settings(
    context: Any, patch: Dict[str, Any]
) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """合并设置 → 落盘 → 立即应用到引擎。返回 (新设置, 生效情况)。"""
    merged = load_settings()
    for key in DEFAULTS:
        if key in (patch or {}):
            merged[key] = patch[key]
    merged = _sanitize(merged)
    save_settings(merged)
    applied = apply_to_context(context, merged)
    bind_language_to_context(context)
    logger.info(
        f"🌐 语言设置已更新：回复={merged.get('reply_language')} "
        f"语音={merged.get('speech_language') or '跟随配置'} "
        f"识别={merged.get('asr_language') or '跟随配置'}"
    )
    return merged, applied


__all__ = [
    "load_settings",
    "save_settings",
    "update_settings",
    "apply_to_context",
    "apply_language_settings",
    "describe_engines",
    "options_payload",
    "build_prompt_block",
    "bind_language_to_context",
]
