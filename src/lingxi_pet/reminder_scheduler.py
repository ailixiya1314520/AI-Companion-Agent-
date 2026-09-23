"""
Natural-language reminder — let users say "半小时后提醒我开会" instead of filling
a form.

- Parser: 把口语解析成 ``(fire_at, content, repeat_rule)``
- Scheduler: 进程级单例，每 N 秒扫一次，到点触发回调
- Persistence: ``reminders/<conf_uid>.json``
- Bindings: ``bind_reminders_to_context`` 把当前待办塞进 system prompt

默认覆盖了 builtin.py 里的 ``set_reminder`` 工具，让 LLM 走更稳的解析路径。
"""

import asyncio
import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import Enum
from threading import Lock
from typing import Any, Callable, Dict, List, Optional, Tuple


# --------------------------------------------------------------------------- #
# 状态数据
# --------------------------------------------------------------------------- #
class RepeatRule(str, Enum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"


@dataclass
class Reminder:
    id: str
    conf_uid: str
    fire_at: str  # ISO8601（本地时区）
    content: str
    repeat_rule: str = "none"  # none / daily / weekly
    repeat_weekday: int = -1  # 仅 weekly 时有效：0=Mon … 6=Sun
    repeat_hour: int = -1  # daily/weekly 重复时刻（小时，0-23）
    repeat_minute: int = -1  # daily/weekly 重复时刻（分钟，0-59）
    created_ts: float = 0.0
    last_fired_ts: float = 0.0
    status: str = "active"  # active / done / cancelled

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Reminder":
        return Reminder(
            id=str(d.get("id", uuid.uuid4().hex[:12])),
            conf_uid=str(d.get("conf_uid", "")),
            fire_at=str(d.get("fire_at", "")),
            content=str(d.get("content", "")),
            repeat_rule=str(d.get("repeat_rule", "none")),
            repeat_weekday=int(d.get("repeat_weekday", -1)),
            repeat_hour=int(d.get("repeat_hour", -1)),
            repeat_minute=int(d.get("repeat_minute", -1)),
            created_ts=float(d.get("created_ts", 0.0)),
            last_fired_ts=float(d.get("last_fired_ts", 0.0)),
            status=str(d.get("status", "active")),
        )


# 监听器签名: (conf_uid: str, reminder: Reminder) -> None
FireListener = Callable[[str, Reminder], Any]


# --------------------------------------------------------------------------- #
# 解析器
# --------------------------------------------------------------------------- #
_RELATIVE_UNITS_ZH: Dict[str, int] = {
    "现在": 0,
    "马上": 30,
    "一会儿": 60,
    "等下": 60,
    "一会": 60,
    "稍后": 60,
}

_RELATIVE_KEYWORDS_ZH = [
    "半小时后",
    "半个小时后",
    "一刻钟后",
    "分钟后",
    "秒钟后",
    "小时后",
    "天后",
    "分钟后",
]

_TIME_PATTERNS = [
    # 10:30 / 10点30分 / 上午10点 / 下午3点15 / 晚上 9 点 / 中午 12:00
    (
        r"(?:今|明|明早|明晚|后天|大后天|今晚|明晚)?(?:(早上|上午|凌晨|中午|下午|晚上))?\s*(\d{1,2})[点时]\s*(\d{1,2})?\s*分?",
        None,
    ),
    # HH:MM (24小时)
    (
        r"(?:今|明|后天|今晚)?(?:(早上|上午|凌晨|中午|下午|晚上))?\s*(\d{1,2}):(\d{2})",
        None,
    ),
]

_KEYWORDS_TRIGGER = [
    "提醒我",
    "提醒一下",
    "记得叫我",
    "提醒",
    "记得叫我",
    "call me",
    "remind me",
]
_HALF_HOUR_WORDS = ["半小时", "半个小时"]
_RELATIVE_NUMBER = r"(\d+)\s*(?:分钟|秒钟|秒|小时|个?小时|天|个?钟头|个小时)"

_REMINDER_TEMPLATES = {
    "zh": "用户之前设置的提醒到时间了：{content}。请你用一句话自然地提醒用户，"
    "不要复述这条指令本身，也不要逐字念出提醒内容。",
    "en": "A reminder you set for the user just fired: {content}. "
    "Please notify them naturally in one sentence, without echoing this instruction.",
}


def _parse_relative_zh(text: str) -> Optional[Tuple[datetime, str]]:
    """匹配「X 分钟后 / 半小时后 / 1 小时后」一类的相对时间，返回 (fire_dt, rest)。"""
    # 半小时
    for w in _HALF_HOUR_WORDS + ["一刻钟"]:
        m = re.search(rf"({w})(后|之后)", text)
        if m:
            minutes = 30 if "半" in w else 15
            fire_dt = datetime.now() + timedelta(minutes=minutes)
            rest = (text[: m.start()] + text[m.end() :]).strip()
            return fire_dt, rest

    # 数字 + 单位
    m = re.search(_RELATIVE_NUMBER, text)
    if not m:
        return None
    num = int(m.group(1))
    span = m.group(0)
    if "秒" in span:
        delta = timedelta(seconds=num)
    elif "分钟" in span or "个钟头" in span or "个小时" in span:
        delta = timedelta(minutes=num)
    elif "小时" in span:
        delta = timedelta(hours=num)
    elif "天" in span:
        delta = timedelta(days=num)
    else:
        delta = timedelta(minutes=num)
    fire_dt = datetime.now() + delta
    rest = (text[: m.start()] + text[m.end() :]).strip()
    return fire_dt, rest


def _parse_absolute_zh(text: str) -> Optional[Tuple[datetime, str, RepeatRule]]:
    """匹配「明天下午 3 点半 / 今天 18:30 / 每周一上午 9 点」等。"""
    # 周X
    weekly_match = re.search(r"每(周|星期)(一|二|三|四|五|六|日|天)", text)
    weekday = -1
    if weekly_match:
        weekday_map = {
            "一": 0,
            "二": 1,
            "三": 2,
            "四": 3,
            "五": 4,
            "六": 5,
            "日": 6,
            "天": 6,
        }
        weekday = weekday_map[weekly_match.group(2)]

    # 每日
    daily_match = re.search(
        r"每天(?:早上|上午|凌晨|中午|下午|晚上)?\s*(\d{1,2})\s*[点时]\s*(?:(\d{1,2})\s*分?|半)?",
        text,
    )
    if daily_match and weekly_match is None:
        hour = int(daily_match.group(1))
        minute = int(daily_match.group(2) or 0)
        fire_dt = datetime.now().replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if fire_dt < datetime.now():
            fire_dt += timedelta(days=1)
        rest = (text[: daily_match.start()] + text[daily_match.end() :]).strip()
        return fire_dt, rest, RepeatRule.DAILY

    # 每周X
    if weekly_match:
        hour_match = re.search(
            r"(?:早上|上午|凌晨|中午|下午|晚上)?\s*(\d{1,2})\s*[点时]\s*(?:(\d{1,2})\s*分?|半)?",
            text[weekly_match.end() :],
        )
        if hour_match:
            hour = int(hour_match.group(1))
            raw_minute = hour_match.group(2)
            if raw_minute:
                minute = int(raw_minute)
            else:
                minute = (
                    30 if (hour_match.group(0) and "半" in hour_match.group(0)) else 0
                )
            now = datetime.now()
            days_ahead = (weekday - now.weekday()) % 7
            fire_dt = (now + timedelta(days=days_ahead)).replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            if fire_dt < now:
                fire_dt += timedelta(days=7)
            rest = (
                text[: weekly_match.start()]
                + text[weekly_match.end() + (hour_match.end() - hour_match.start()) :]
            ).strip()
            return fire_dt, rest, RepeatRule.WEEKLY

    # 一次性绝对时间
    # 注意：[点时] 字符类前后都允许任意空白（「明天下午 3 点」「下午 5 点 30 分」）
    pattern = r"(今|明|后天|大后天|今晚|明晚|明早|今晚)?\s*(早上|上午|凌晨|中午|下午|晚上)?\s*(\d{1,2})\s*[点时]\s*(?:(\d{1,2})\s*分?|半)?"
    m = re.search(pattern, text)
    if m:
        prefix = m.group(1) or ""
        meridiem = m.group(2) or ""
        hour = int(m.group(3))
        raw_minute = m.group(4)
        if raw_minute:
            minute = int(raw_minute)
        else:
            # 「3 点半」→ 30 分；「3 点」→ 0 分
            minute = 30 if (m.group(0) and "半" in m.group(0)) else 0
        # 12小时制转换
        if meridiem in ("下午", "晚上") and hour < 12:
            hour += 12
        if meridiem in ("上午", "早上", "凌晨") and hour == 12:
            hour = 0
        if meridiem == "中午":
            hour = max(12, hour)
        today = datetime.now()
        delta_days = 0
        if "明" in prefix and "后天" not in prefix and "大后天" not in prefix:
            delta_days = 1
        elif prefix == "后天":
            delta_days = 2
        elif prefix == "大后天":
            delta_days = 3
        elif prefix == "今晚" or prefix == "明晚" or prefix == "明早":
            pass  # 在 hour 处理里已隐含
        fire_dt = (today + timedelta(days=delta_days)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if delta_days == 0 and fire_dt < today:
            fire_dt += timedelta(days=1)
        rest = (text[: m.start()] + text[m.end() :]).strip()
        return fire_dt, rest, RepeatRule.NONE

    # HH:MM 形式
    hhmm = re.search(r"(今|明|后天)?\s*(\d{1,2}):(\d{2})", text)
    if hhmm:
        prefix = hhmm.group(1) or ""
        hour = int(hhmm.group(2))
        minute = int(hhmm.group(3))
        today = datetime.now()
        delta_days = 0
        if "明" in prefix:
            delta_days = 1
        elif prefix == "后天":
            delta_days = 2
        fire_dt = (today + timedelta(days=delta_days)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if delta_days == 0 and fire_dt < today:
            fire_dt += timedelta(days=1)
        rest = (text[: hhmm.start()] + text[hhmm.end() :]).strip()
        return fire_dt, rest, RepeatRule.NONE

    return None


def _extract_content(text: str) -> str:
    """把「提醒我XX」「提醒一下XX」「XX」一类的触发词去掉，得到提醒内容。"""
    s = text
    for kw in _KEYWORDS_TRIGGER:
        idx = s.find(kw)
        if idx >= 0:
            s = s[idx + len(kw) :]
            break
    s = s.strip(" ，。,.;；:：")
    return s.strip() or "（未提供具体内容）"


def parse_natural_reminder(text: str) -> Optional[Dict[str, Any]]:
    """
    解析自然语言提醒文本。
    返回 ``None`` 表示「这不是一条提醒请求」。
    返回 dict 时结构为::

        {
            "fire_at": "2026-09-21T15:30:00",  # ISO 本地时间
            "content": "开会",
            "repeat_rule": "none" | "daily" | "weekly",
        }
    """
    if not text:
        return None

    lowered = text.lower()
    has_trigger = (
        any(kw in text for kw in _KEYWORDS_TRIGGER)
        or "remind me" in lowered
        or "call me" in lowered
    )
    if not has_trigger:
        return None

    # 相对时间优先
    rel = _parse_relative_zh(text)
    if rel is not None:
        fire_dt, rest = rel
        content = _extract_content(rest) or _extract_content(text)
        return {
            "fire_at": fire_dt.replace(microsecond=0).isoformat(),
            "content": content,
            "repeat_rule": RepeatRule.NONE.value,
        }

    # 绝对时间
    abs_ = _parse_absolute_zh(text)
    if abs_ is not None:
        fire_dt, rest, rule = abs_
        content = _extract_content(rest) or _extract_content(text)
        return {
            "fire_at": fire_dt.replace(microsecond=0).isoformat(),
            "content": content,
            "repeat_rule": rule.value,
        }

    return None


# --------------------------------------------------------------------------- #
# 调度器
# --------------------------------------------------------------------------- #
class ReminderScheduler:
    """进程级单例：每 N 秒扫一次到期提醒，并触发回调。"""

    def __init__(
        self,
        state_dir: Optional[str] = None,
        tick_seconds: float = 5.0,
    ) -> None:
        self._reminders: Dict[str, List[Reminder]] = {}
        self._listeners: List[FireListener] = []
        self._lock = Lock()
        # 默认存到「项目根目录 / reminders」下，与 xp_state / affinity_state
        # 这些目录保持一致（避免落到临时 cwd 下污染环境）。
        if state_dir is None:
            state_dir = _default_state_dir("reminders")
        self._state_dir = state_dir
        self._tick_seconds = max(1.0, float(tick_seconds))
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        try:
            os.makedirs(self._state_dir, exist_ok=True)
        except OSError:
            self._state_dir = None

    # ---------- 监听器 ----------
    def add_listener(self, listener: FireListener) -> None:
        with self._lock:
            self._listeners.append(listener)

    def remove_listener(self, listener: FireListener) -> None:
        with self._lock:
            try:
                self._listeners.remove(listener)
            except ValueError:
                pass

    def _fire_listeners_sync(self, conf_uid: str, reminder: Reminder) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                result = fn(conf_uid, reminder)
            except Exception as exc:  # noqa: BLE001
                import logging

                logging.getLogger(__name__).warning("reminder listener raised: %s", exc)
                continue
            # 如果监听器返回 coroutine，则把它丢到 event loop
            if asyncio.iscoroutine(result):
                loop = self._loop
                if loop and not loop.is_closed():
                    try:
                        loop.create_task(result)
                    except RuntimeError:
                        pass

    # ---------- 持久化 ----------
    def _persist(self, conf_uid: str) -> None:
        if not self._state_dir or not _conf_uid_safe(conf_uid):
            return
        path = os.path.join(self._state_dir, f"{conf_uid}.json")
        items = [r.to_dict() for r in self._reminders.get(conf_uid, [])]
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError:
            pass

    def _load_from_disk(self, conf_uid: str) -> List[Reminder]:
        if not self._state_dir or not _conf_uid_safe(conf_uid):
            return []
        path = os.path.join(self._state_dir, f"{conf_uid}.json")
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as f:
                items = json.load(f)
            return [Reminder.from_dict(x) for x in items]
        except (OSError, ValueError, json.JSONDecodeError):
            return []

    # ---------- CRUD ----------
    def schedule(
        self,
        conf_uid: str,
        fire_at: str,
        content: str,
        repeat_rule: str = "none",
    ) -> Reminder:
        with self._lock:
            self._reminders.setdefault(conf_uid, [])
            # 加载磁盘以免覆盖
            if not self._reminders[conf_uid]:
                self._reminders[conf_uid] = self._load_from_disk(conf_uid)

            repeat_hour, repeat_minute = -1, -1
            repeat_weekday = -1
            try:
                dt = datetime.fromisoformat(fire_at)
                repeat_hour = dt.hour
                repeat_minute = dt.minute
                if repeat_rule == "weekly":
                    repeat_weekday = dt.weekday()
            except ValueError:
                pass

            reminder = Reminder(
                id=uuid.uuid4().hex[:12],
                conf_uid=conf_uid,
                fire_at=fire_at,
                content=content,
                repeat_rule=repeat_rule,
                repeat_weekday=repeat_weekday,
                repeat_hour=repeat_hour,
                repeat_minute=repeat_minute,
                created_ts=time.time(),
                status="active",
            )
            self._reminders[conf_uid].append(reminder)
            self._persist(conf_uid)
            return reminder

    def cancel(self, conf_uid: str, reminder_id: str) -> bool:
        with self._lock:
            items = self._reminders.setdefault(conf_uid, [])
            for r in items:
                if r.id == reminder_id and r.status == "active":
                    r.status = "cancelled"
                    self._persist(conf_uid)
                    return True
        return False

    def mark_done(self, conf_uid: str, reminder_id: str) -> bool:
        with self._lock:
            items = self._reminders.setdefault(conf_uid, [])
            for r in items:
                if r.id == reminder_id:
                    r.status = "done"
                    self._persist(conf_uid)
                    return True
        return False

    def list(self, conf_uid: str, include_done: bool = False) -> List[Reminder]:
        with self._lock:
            items = self._reminders.setdefault(conf_uid, [])
            if not items:
                items = self._load_from_disk(conf_uid)
                self._reminders[conf_uid] = items
            if include_done:
                return list(items)
            return [r for r in items if r.status == "active"]

    # ---------- 调度 ----------
    async def tick(self) -> int:
        """单次扫描，返回本次触发的提醒数量。"""
        fired: List[Tuple[str, Reminder]] = []
        now = datetime.now()

        with self._lock:
            all_conf_uids = list(self._reminders.keys())

            for conf_uid in all_conf_uids:
                items = self._reminders.get(conf_uid) or self._load_from_disk(conf_uid)
                if not self._reminders.get(conf_uid):
                    self._reminders[conf_uid] = items
                for r in items:
                    if r.status != "active":
                        continue
                    try:
                        fire_dt = datetime.fromisoformat(r.fire_at)
                    except ValueError:
                        continue
                    if fire_dt > now:
                        continue
                    # 到时间
                    if r.repeat_rule == RepeatRule.DAILY.value:
                        # 触发一次；下一次 = 明天同一时刻
                        next_dt = fire_dt + timedelta(days=1)
                        while next_dt <= now:
                            next_dt += timedelta(days=1)
                        r.fire_at = next_dt.replace(microsecond=0).isoformat()
                        r.last_fired_ts = time.time()
                        fired.append((conf_uid, r))
                    elif r.repeat_rule == RepeatRule.WEEKLY.value:
                        next_dt = fire_dt + timedelta(days=7)
                        while next_dt <= now:
                            next_dt += timedelta(days=7)
                        r.fire_at = next_dt.replace(microsecond=0).isoformat()
                        r.last_fired_ts = time.time()
                        fired.append((conf_uid, r))
                    else:
                        r.status = "done"
                        r.last_fired_ts = time.time()
                        fired.append((conf_uid, r))

                self._persist(conf_uid)

        # 在锁外 fire 监听器，避免阻塞
        for conf_uid, reminder in fired:
            try:
                self._fire_listeners_sync(conf_uid, reminder)
            except Exception:  # noqa: BLE001
                pass
        return len(fired)

    async def _run(self) -> None:
        self._stop_event.clear()
        while not self._stop_event.is_set():
            try:
                await self.tick()
            except Exception as exc:  # noqa: BLE001
                import logging

                logging.getLogger(__name__).warning("reminder tick error: %s", exc)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=self._tick_seconds
                )
            except asyncio.TimeoutError:
                pass

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # 没有运行中的 loop，让 tick 由外部驱动
        self._task = self._loop.create_task(self._run())

    def stop(self) -> None:
        if self._loop and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except RuntimeError:
                pass
        if self._task:
            self._task.cancel()
            self._task = None


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def _default_state_dir(name: str) -> str:
    """解析到项目根目录下，避免落到临时 cwd 下污染环境。"""
    try:
        here = os.path.abspath(os.path.dirname(__file__))
        project_root = os.path.abspath(os.path.join(here, "..", ".."))
        candidate = os.path.join(project_root, name)
        os.makedirs(candidate, exist_ok=True)
        return candidate
    except OSError:
        return name


def _conf_uid_safe(name: str) -> bool:
    if not name or len(name) > 128:
        return False
    return all(ch.isalnum() or ch in "._-" for ch in name)


# 模块级单例
_scheduler = ReminderScheduler()


def get_reminder_scheduler() -> ReminderScheduler:
    return _scheduler


# --------------------------------------------------------------------------- #
# 注入到 system prompt
# --------------------------------------------------------------------------- #
def build_reminders_prompt_block(
    reminders: List[Reminder], max_chars: int = 300
) -> str:
    active = [r for r in reminders if r.status == "active"]
    if not active:
        return ""
    lines = ["## 待办提醒（用户设置的）"]
    for r in active[:8]:
        try:
            dt = datetime.fromisoformat(r.fire_at)
            ts = dt.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            ts = r.fire_at
        repeat = ""
        if r.repeat_rule == "daily":
            repeat = "（每天）"
        elif r.repeat_rule == "weekly":
            repeat = "（每周）"
        lines.append(f"- {ts}{repeat} {r.content}")
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 1] + "…"
    return text


def bind_reminders_to_context(context: Any) -> str:
    """读取当前角色 active 列表并写入 system prompt。"""
    config = getattr(context.character_config, "reminder_config", None)
    if config is None or not getattr(config, "enabled", True):
        return ""
    conf_uid = context.character_config.conf_uid
    scheduler = get_reminder_scheduler()
    reminders = scheduler.list(conf_uid, include_done=False)
    block = build_reminders_prompt_block(
        reminders, max_chars=getattr(config, "prompt_max_chars", 300)
    )
    if not block:
        return ""
    try:
        agent = context.agent_engine
        if hasattr(agent, "set_extra_prompt_section"):
            agent.set_extra_prompt_section("reminders", block)
        else:
            previous = getattr(agent, "_extra_system_prompt", "") or ""
            agent._extra_system_prompt = (previous + "\n\n" + block).strip()
    except Exception:  # noqa: BLE001
        return ""
    return block
