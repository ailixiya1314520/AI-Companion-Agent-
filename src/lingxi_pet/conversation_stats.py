# FILE: src/lingxi_pet/conversation_stats.py
"""对话统计分析：扫描 ``chat_history/<persona_id>/*.json``，聚合出可视化数据。

供 ``/api/stats``（routes.py）与状态面板「对话统计」卡片使用：

- 总消息数 / 用户消息 / AI 消息 / 会话（文件）数
- 连续陪伴天数（streak，今天也聊过算上今天）与最长纪录
- 24 小时活跃分布（几点聊得最多）
- 最近 30 天每日消息量趋势
- 用户平均消息长度、总字数

设计要点：

- 只读，不改任何历史文件；
- 单个文件损坏直接跳过，统计永不抛出；
- 数据源是 history_store.py 落盘的本地 JSON，没有隐私外泄问题。

Fork 新增模块，对外只暴露 :func:`build_stats`。
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from typing import Any, Dict, List

from loguru import logger

# 面板/统计最多回看多少天
_LOOKBACK_DAYS = 30


def _safe_persona_dir(persona_id: str) -> str:
    """与 history_store._ensure_conf_dir 同样的目录规则，但只读不创建。"""
    safe = os.path.basename(persona_id.strip())
    return os.path.join("chat_history", safe)


def _iter_messages(persona_id: str) -> List[Dict[str, Any]]:
    """读出该角色全部消息（带 role/timestamp/content 的 dict）。"""
    base = _safe_persona_dir(persona_id)
    messages: List[Dict[str, Any]] = []
    if not os.path.isdir(base):
        return messages
    for filename in os.listdir(base):
        if not filename.endswith(".json"):
            continue
        path = os.path.join(base, filename)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"stats: skip unreadable history {filename}: {e}")
            continue
        for msg in data:
            if isinstance(msg, dict) and msg.get("role") in ("human", "ai"):
                messages.append(msg)
    return messages


def _parse_ts(raw: Any) -> datetime | None:
    """history_store 写入的是 ``isoformat(timespec='seconds')``。"""
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        return None


def _streaks(active_dates: List[date], today: date) -> tuple[int, int]:
    """返回 (当前连续天数, 最长连续天数)。

    「当前连续」：今天或昨天有聊天记录，往前数连续天数；
    若最后活跃日早于昨天，当前 streak 视为 0（断了）。
    """
    if not active_dates:
        return 0, 0
    days = sorted(set(active_dates))

    longest = 1
    run = 1
    for prev, cur in zip(days, days[1:]):
        run = run + 1 if (cur - prev).days == 1 else 1
        longest = max(longest, run)

    current = 0
    last = days[-1]
    if (today - last).days <= 1:  # 今天或昨天聊过
        current = 1
        for prev, cur in zip(days, days[1:]):
            if (cur - prev).days == 1 and cur >= last - timedelta(days=current - 1):
                # 逐日回溯计数
                pass
        # 简单回溯：从最后一天往前数连续链
        idx = len(days) - 1
        while idx > 0 and (days[idx] - days[idx - 1]).days == 1:
            current += 1
            idx -= 1
    return current, longest


def build_stats(persona_id: str) -> Dict[str, Any]:
    """聚合一个角色的对话统计。任何内部错误都返回带 ``ok: False`` 的结构。"""
    try:
        return _build(persona_id)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"conversation stats failed: {e}")
        return {"ok": False, "error": str(e)}


def _build(persona_id: str) -> Dict[str, Any]:
    messages = _iter_messages(persona_id)
    today = date.today()
    today_str = today.isoformat()

    user_count = ai_count = 0
    user_chars = 0
    hourly = [0] * 24
    per_day: Dict[str, int] = {}
    active_dates: List[date] = []
    first_ts: datetime | None = None
    last_ts: datetime | None = None

    for msg in messages:
        ts = _parse_ts(msg.get("timestamp"))
        content = str(msg.get("content") or "")
        if msg.get("role") == "human":
            user_count += 1
            user_chars += len(content)
        else:
            ai_count += 1
        if ts is None:
            continue
        hourly[ts.hour] += 1
        day = ts.date().isoformat()
        per_day[day] = per_day.get(day, 0) + 1
        active_dates.append(ts.date())
        if first_ts is None or ts < first_ts:
            first_ts = ts
        if last_ts is None or ts > last_ts:
            last_ts = ts

    # 最近 30 天趋势（含今天，缺的天补 0）
    daily_trend: List[Dict[str, Any]] = []
    for i in range(_LOOKBACK_DAYS - 1, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        daily_trend.append({"date": d[5:], "count": per_day.get(d, 0)})

    current_streak, longest_streak = _streaks(active_dates, today)

    # 会话数 = 非空历史文件数（和 history_store.get_history_list 的口径一致）
    base = _safe_persona_dir(persona_id)
    sessions = 0
    if os.path.isdir(base):
        sessions = sum(1 for fn in os.listdir(base) if fn.endswith(".json"))

    peak_hour = max(range(24), key=lambda h: hourly[h]) if any(hourly) else None

    return {
        "ok": True,
        "persona_id": persona_id,
        "total_messages": user_count + ai_count,
        "user_messages": user_count,
        "ai_messages": ai_count,
        "sessions": sessions,
        "user_avg_length": round(user_chars / user_count, 1) if user_count else 0,
        "user_total_chars": user_chars,
        "first_chat": first_ts.isoformat(timespec="seconds") if first_ts else "",
        "last_chat": last_ts.isoformat(timespec="seconds") if last_ts else "",
        "active_days": len(per_day),
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "chatted_today": today_str in per_day,
        "today_messages": per_day.get(today_str, 0),
        "peak_hour": peak_hour,
        "hourly": hourly,
        "daily_trend": daily_trend,
    }


__all__ = ["build_stats"]
