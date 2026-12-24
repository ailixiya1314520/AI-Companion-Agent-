# FILE: src/lingxi_pet/weekly_report.py
"""周报 / 回忆生成：用 LLM 总结某个角色最近 7 天的聊天记录。

供 ``/api/weekly-report``（routes.py）与状态面板「本周回忆」卡片使用。

流程：

1. 从 ``chat_history/<persona_id>/*.json`` 收集最近 7 天消息（复用
   conversation_stats 的只读扫描逻辑，不改任何历史文件）；
2. 拼一段「周报指令 + 精简对话摘录」，交给当前对话模型
   （``agent_settings.basic_memory_agent.llm_provider`` 指向的那个）；
3. 让 LLM 输出结构化 JSON（标题 / 总结 / 亮点 / 她的心情 / 印象最深的一句话 /
   下周小愿望），解析失败时降级为纯文本总结；
4. 结果缓存到 ``data/weekly_reports/<persona_id>.json``，同一周内 GET 直接
   命中缓存，POST（force）才重新生成。

Fork 新增模块，对外暴露 :func:`load_weekly_report` / :func:`generate_weekly_report`。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List

from loguru import logger

# 缓存目录（不能放 chat_history/<uid>/ 下：history_store.get_history_list
# 会把「非会话 JSON」当空历史清理掉）
_CACHE_DIR = os.path.join("data", "weekly_reports")

# 单次生成的超时 / 重试
_GENERATION_TIMEOUT = 90.0

# 对话摘录上限（条数 / 字符数），避免把 LLM 上下文撑爆
_MAX_TRANSCRIPT_MESSAGES = 300
_MAX_TRANSCRIPT_CHARS = 8000


# --------------------------------------------------------------------------- #
# 数据收集（只读）
# --------------------------------------------------------------------------- #
def _iter_messages(persona_id: str) -> List[Dict[str, Any]]:
    """与 conversation_stats 相同的只读扫描。"""
    from .conversation_stats import _iter_messages as _scan

    return _scan(persona_id)


def _week_window(now: datetime | None = None) -> tuple[datetime, datetime]:
    """最近 7 天窗口 [start, now]，start 为 6 天前的 00:00。"""
    now = now or datetime.now()
    start = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, now


def _week_messages(persona_id: str) -> List[Dict[str, Any]]:
    """最近 7 天内带有效时间戳的消息（时间升序）。"""
    start, end = _week_window()
    picked: List[Dict[str, Any]] = []
    for msg in _iter_messages(persona_id):
        try:
            ts = datetime.fromisoformat(str(msg.get("timestamp")))
        except ValueError:
            continue
        if start <= ts <= end:
            picked.append({**msg, "_ts": ts})
    picked.sort(key=lambda m: m["_ts"])
    return picked


def _week_brief(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """本周概览统计（给 LLM 的客观事实，防止它编数字）。"""
    user = sum(1 for m in messages if m.get("role") == "human")
    ai = len(messages) - user
    days: Dict[str, int] = {}
    for m in messages:
        d = m["_ts"].strftime("%m-%d")
        days[d] = days.get(d, 0) + 1
    busiest = max(days, key=lambda k: days[k]) if days else None
    return {
        "user_messages": user,
        "ai_messages": ai,
        "active_days": len(days),
        "busiest_day": busiest,
        "by_day": days,
    }


def _transcript(messages: List[Dict[str, Any]]) -> str:
    """把消息压成 ``MM-DD HH:MM 你/她: 内容`` 的精简摘录。"""
    lines: List[str] = []
    total = 0
    for m in messages[-_MAX_TRANSCRIPT_MESSAGES:]:
        who = "你" if m.get("role") == "human" else "她"
        content = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
        if not content:
            continue
        if len(content) > 80:
            content = content[:80] + "…"
        line = f"{m['_ts'].strftime('%m-%d %H:%M')} {who}: {content}"
        if total + len(line) > _MAX_TRANSCRIPT_CHARS:
            lines.append("（其余对话因篇幅省略）")
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# LLM 调用
# --------------------------------------------------------------------------- #
_REPORT_SYSTEM_PROMPT = (
    "你是一位陪伴型 AI 桌宠的「回忆录作者」。用户会给你提供他/她与桌宠角色"
    "最近一周的聊天摘录和客观统计数据。请以桌宠角色的第一人称视角，"
    "写一份温暖、简短、真诚的本周回忆周报。要求：\n"
    "1. 只依据提供的材料，不要编造没发生过的事；材料不足就坦诚说这周聊得少。\n"
    "2. 语气自然亲切，像朋友间的小结，不要客套话和格式化报告腔。\n"
    "3. 严格输出一个 JSON 对象，不要 markdown 代码块，不要多余文字。字段：\n"
    '{"title": "周报标题(12字内)", "summary": "本周总结(80~150字)", '
    '"highlights": ["2~4条本周亮点"], "mood": "这周相处的心情(20字内)", '
    '"favorite_quote": "印象最深的一句对话(原文摘录或改写)", '
    '"next_week": "下周的小愿望(30字内)"}'
)


def _build_llm(character_config: Any) -> Any | None:
    """按当前对话模型的配置惰性创建一个无状态 LLM 实例。"""
    try:
        agent_config = character_config.agent_config
        settings = agent_config.agent_settings.model_dump().get(
            "basic_memory_agent", {}
        )
        provider = settings.get("llm_provider")
        if not provider:
            logger.warning("weekly_report: llm_provider 未配置")
            return None
        config_dict = dict(agent_config.llm_configs.model_dump().get(provider) or {})
        for junk in ("interrupt_method", "temperature"):
            config_dict.pop(junk, None)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"weekly_report: 读取 LLM 配置失败: {e}")
        return None

    from .agent.stateless_llm_factory import LLMFactory

    try:
        return LLMFactory.create_llm(
            llm_provider=provider,
            system_prompt=_REPORT_SYSTEM_PROMPT,
            **config_dict,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"weekly_report: 创建 LLM 失败: {e}")
        return None


def _parse_report_json(raw: str) -> Dict[str, Any] | None:
    """尽力从 LLM 输出里抠出 JSON；失败返回 None。"""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return data


_FIELDS = ("title", "summary", "highlights", "mood", "favorite_quote", "next_week")


def _normalize(data: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in _FIELDS:
        value = data.get(key)
        if isinstance(value, list):
            value = [str(v).strip() for v in value if str(v).strip()][:6]
        elif value is not None:
            value = str(value).strip()
        out[key] = value
    return out


# --------------------------------------------------------------------------- #
# 对外接口
# --------------------------------------------------------------------------- #
def _cache_path(persona_id: str) -> str:
    safe = os.path.basename(persona_id.strip()) or "default"
    os.makedirs(_CACHE_DIR, exist_ok=True)
    return os.path.join(_CACHE_DIR, f"{safe}.json")


def _week_key(now: datetime | None = None) -> str:
    """本周标识：以周一为界（周一日期字符串）。"""
    now = now or datetime.now()
    monday = now - timedelta(days=now.weekday())
    return monday.strftime("%Y-%m-%d")


def week_snapshot(persona_id: str) -> Dict[str, Any]:
    """轻量快照：本周消息量（不调 LLM），给 GET 端点判断用。"""
    messages = _week_messages(persona_id)
    brief = _week_brief(messages)
    return {
        "week_key": _week_key(),
        "week_messages": len(messages),
        "user_messages": brief["user_messages"],
        "ai_messages": brief["ai_messages"],
        "active_days": brief["active_days"],
    }


def load_weekly_report(persona_id: str) -> Dict[str, Any]:
    """读取缓存周报；不存在或已过期（跨周）返回 ``ok: False``。"""
    path = _cache_path(persona_id)
    if not os.path.isfile(path):
        return {"ok": False, "reason": "not_generated"}
    try:
        with open(path, "r", encoding="utf-8") as f:
            cached = json.load(f)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"weekly_report: 缓存损坏: {e}")
        return {"ok": False, "reason": "cache_broken"}
    if cached.get("week_key") != _week_key():
        return {"ok": False, "reason": "expired", "stale": cached}
    return {"ok": True, **cached}


async def generate_weekly_report(
    persona_id: str, character_config: Any, force: bool = False
) -> Dict[str, Any]:
    """生成（或命中缓存返回）本周回忆周报。"""
    if not force:
        cached = load_weekly_report(persona_id)
        if cached.get("ok"):
            return cached

    messages = _week_messages(persona_id)
    snapshot = week_snapshot(persona_id)
    if not messages:
        return {
            "ok": False,
            "reason": "no_messages",
            "error": "这一周还没有聊天记录，先去陪她聊几句吧",
            **snapshot,
        }

    brief = _week_brief(messages)
    persona_name = getattr(character_config, "persona_id", persona_id)
    prompt = (
        f"以下是「{persona_name}」（桌宠角色）与用户最近一周的相处情况。\n\n"
        f"【客观统计】\n"
        f"- 用户消息 {brief['user_messages']} 条，角色消息 {brief['ai_messages']} 条\n"
        f"- 活跃天数 {brief['active_days']} 天"
        + (f"，最热闹的一天是 {brief['busiest_day']}" if brief["busiest_day"] else "")
        + "\n\n【对话摘录（时间升序，已截断）】\n"
        f"{_transcript(messages)}\n\n"
        "请按系统提示输出本周回忆周报的 JSON。"
    )

    llm = _build_llm(character_config)
    if llm is None:
        return {
            "ok": False,
            "reason": "llm_unavailable",
            "error": "无法创建 LLM（检查 llm_provider 配置）",
            **snapshot,
        }

    async def _call_llm() -> str:
        chunks: List[str] = []
        async for chunk in llm.chat_completion(
            messages=[{"role": "user", "content": prompt}]
        ):
            chunks.append(chunk if isinstance(chunk, str) else str(chunk))
        return "".join(chunks).strip()

    try:
        # wait_for 兼容 Python 3.10（asyncio.timeout 需要 3.11+）
        raw = await asyncio.wait_for(_call_llm(), timeout=_GENERATION_TIMEOUT)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"weekly_report: LLM 调用失败: {e}")
        return {"ok": False, "reason": "llm_failed", "error": str(e), **snapshot}

    if not raw:
        return {
            "ok": False,
            "reason": "empty_response",
            "error": "模型没有返回内容",
            **snapshot,
        }

    parsed = _parse_report_json(raw)
    if parsed is not None and parsed.get("summary"):
        report = _normalize(parsed)
    else:
        # 降级：模型没按 JSON 输出，就当纯文本总结
        report = {
            "title": "本周回忆",
            "summary": raw[:500] or "（这周和她聊了很多，但总结没能生成）",
            "highlights": [],
            "mood": None,
            "favorite_quote": None,
            "next_week": None,
        }

    payload: Dict[str, Any] = {
        "ok": True,
        "persona_id": persona_id,
        "week_key": _week_key(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "generated_ts": time.time(),
        "model_raw_fallback": parsed is None,
        **report,
        **snapshot,
    }
    try:
        with open(_cache_path(persona_id), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"weekly_report: 写缓存失败: {e}")
    return payload


__all__ = ["week_snapshot", "load_weekly_report", "generate_weekly_report"]
