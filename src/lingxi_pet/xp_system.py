"""
XP / level / achievement system — persistent growth loop for retention.

事件来源：
- 每条用户消息（基础 + 长消息奖励 + 命中正面关键词）
- 前端「摸头 / 喂食」tap-pet 事件
- 提醒完成（自动）
- 前端上报的「专心工作分钟数」（由前端按需发）

状态持久化：``growth_state/<persona_id>.json``，删除文件即可重置。

升级时会广播 ``xp-event`` 给前端，前端可触发专属 Live2D 表情 / 粒子特效。
"""

import json
import os
import time
from dataclasses import asdict, dataclass, field
from threading import Lock
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .utils.async_utils import fire_and_forget
from .utils.state_dir import resolve_state_dir


# --------------------------------------------------------------------------- #
# 状态数据
# --------------------------------------------------------------------------- #
@dataclass
class XPState:
    """单个角色的 XP 状态（持久化）。"""

    persona_id: str
    total_xp: int = 0
    level: int = 1
    achievements: List[str] = field(default_factory=list)
    last_event_ts: float = 0.0
    last_decay_ts: float = 0.0
    last_seen_date: str = ""  # YYYY-MM-DD 用于 daily_decay

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        # 不需要把 achievements 转 list 之外的东西，保持简洁
        return d


# 监听器签名: (persona_id: str, payload: Dict[str, Any]) -> None
XPListener = Callable[[str, Dict[str, Any]], None]


# --------------------------------------------------------------------------- #
# 主类
# --------------------------------------------------------------------------- #
class XPSystem:
    """进程级单例：每个角色一份 XPState。"""

    def __init__(self, state_dir: Optional[str] = None) -> None:
        self._states: Dict[str, XPState] = {}
        self._listeners: List[XPListener] = []
        self._lock = Lock()
        # 默认存到「项目根 / growth_state」，与 bond_state / memory_vault / reminders
        # 保持一致；旧版 xp_state 目录会在首次解析时自动迁移过来。
        if state_dir is None:
            state_dir = resolve_state_dir("growth_state", legacy=("xp_state",))
        self._state_dir = state_dir
        try:
            os.makedirs(self._state_dir, exist_ok=True)
        except OSError:
            # 极端情况：当前工作目录不可写。降级为内存模式
            self._state_dir = None

    # ---------- 监听器 ----------
    def add_listener(self, listener: XPListener) -> None:
        with self._lock:
            self._listeners.append(listener)

    def remove_listener(self, listener: XPListener) -> None:
        with self._lock:
            try:
                self._listeners.remove(listener)
            except ValueError:
                pass

    def _fire(self, persona_id: str, payload: Dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                # 监听器可能是 async 函数：交给 fire_and_forget 调度，
                # 否则协程永远不会被 await，前端收不到 XP / 升级事件
                fire_and_forget(fn(persona_id, payload))
            except Exception as exc:  # noqa: BLE001
                import logging

                logging.getLogger(__name__).warning("xp listener raised: %s", exc)

    # ---------- 状态访问 ----------
    def get_state(self, persona_id: str) -> XPState:
        with self._lock:
            state = self._states.get(persona_id)
            if state is None:
                state = self._load_from_disk(persona_id) or XPState(
                    persona_id=persona_id
                )
                self._states[persona_id] = state
            return state

    def _persist(self, state: XPState) -> None:
        if not self._state_dir:
            return
        # persona_id 已经通过 history_store._sanitize_path_component 校验过；
        # 这里再做一次基础校验，避免有人直接传 persona_id 进来。
        if not persona_id_safe(state.persona_id):
            return
        path = os.path.join(self._state_dir, f"{state.persona_id}.json")
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state.to_dict(), f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError:
            pass  # 静默失败：磁盘 IO 不影响主流程

    def _load_from_disk(self, persona_id: str) -> Optional[XPState]:
        if not self._state_dir or not persona_id_safe(persona_id):
            return None
        path = os.path.join(self._state_dir, f"{persona_id}.json")
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return XPState(
                persona_id=persona_id,
                total_xp=int(data.get("total_xp", 0)),
                level=int(data.get("level", 1)),
                achievements=list(data.get("achievements", [])),
                last_event_ts=float(data.get("last_event_ts", 0.0)),
                last_decay_ts=float(data.get("last_decay_ts", 0.0)),
                last_seen_date=str(data.get("last_seen_date", "")),
            )
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    # ---------- 升级曲线 ----------
    @staticmethod
    def xp_for_next_level(level: int, base: int, step: int, max_level: int) -> int:
        """xp_for_next_level(level) = base + level * step，上限为 max_level。"""
        if level >= max_level:
            return 0  # 0 表示已满级
        return max(1, base + level * step)

    # ---------- 事件入口 ----------
    def record_event(
        self,
        persona_id: str,
        event_name: str,
        *,
        config: Any = None,
        content: str = "",
        extra_xp: int = 0,
    ) -> Dict[str, Any]:
        """
        记录一条 XP 事件，返回一个 dict 描述本次效果：

        {
            "event": event_name,
            "xp_delta": int,
            "new_total": int,
            "level": int,
            "level_up": bool,
            "previous_level": int,
            "achievements_unlocked": List[str],
        }
        """
        state = self.get_state(persona_id)
        previous_level = state.level
        previous_achievements: Set[str] = set(state.achievements)

        # 计算 XP
        xp_delta = extra_xp
        reward_table: Dict[str, Tuple[str, Callable[[Any], int]]] = {
            "chat_message": ("base_xp_per_message", lambda c: c.base_xp_per_message),
            "tap_pet": ("tap_pet_xp", lambda c: c.tap_pet_xp),
            "complete_reminder": (
                "complete_reminder_xp",
                lambda c: c.complete_reminder_xp,
            ),
            "focus_minute": ("focus_minute_xp", lambda c: c.focus_minute_xp),
        }
        if event_name in reward_table:
            attr_name, accessor = reward_table[event_name]
            if config is not None and hasattr(config, attr_name):
                xp_delta += int(accessor(config))

        # 额外奖励
        if config is not None:
            long_chars = getattr(config, "long_message_chars", 30)
            if (
                long_chars
                and len(content) > long_chars
                and hasattr(config, "long_message_bonus")
            ):
                xp_delta += int(getattr(config, "long_message_bonus"))

            positive_bonus = getattr(config, "positive_keyword_bonus", 0)
            positive_keywords = getattr(config, "positive_keywords", None) or []
            if positive_bonus and positive_keywords and content:
                hit = _count_keyword_hits(content, positive_keywords)
                xp_delta += hit * int(positive_bonus)

        # 应用 + 升级判定
        with self._lock:
            state.total_xp += max(0, xp_delta)
            base_xp = int(getattr(config, "level_curve_base", 20))
            step_xp = int(getattr(config, "level_curve_step", 10))
            max_level = int(getattr(config, "max_level", 50))
            while state.level < max_level:
                need = self.xp_for_next_level(state.level, base_xp, step_xp, max_level)
                if need <= 0 or state.total_xp < need:
                    break
                state.total_xp -= need
                state.level += 1

            state.last_event_ts = time.time()
            state.last_decay_ts = state.last_event_ts
            state.last_seen_date = time.strftime("%Y-%m-%d")

            # 成就判定
            unlocked: List[str] = []
            achievement_keys = set(getattr(config, "achievement_keys", []) or [])
            if achievement_keys:
                if "first_chat" in achievement_keys and event_name == "chat_message":
                    if "first_chat" not in previous_achievements:
                        unlocked.append("first_chat")
                if "first_tap" in achievement_keys and event_name == "tap_pet":
                    if "first_tap" not in previous_achievements:
                        unlocked.append("first_tap")
                if (
                    "first_reminder" in achievement_keys
                    and event_name == "complete_reminder"
                ):
                    if "first_reminder" not in previous_achievements:
                        unlocked.append("first_reminder")
                if "level_5" in achievement_keys and state.level >= 5:
                    if "level_5" not in previous_achievements:
                        unlocked.append("level_5")
                if "level_10" in achievement_keys and state.level >= 10:
                    if "level_10" not in previous_achievements:
                        unlocked.append("level_10")

            for k in unlocked:
                state.achievements.append(k)

            level_up = state.level > previous_level

            # 持久化
            self._persist(state)
            payload = {
                "event": event_name,
                "xp_delta": xp_delta,
                "new_total": state.total_xp,
                "level": state.level,
                "previous_level": previous_level,
                "level_up": level_up,
                "achievements_unlocked": unlocked,
                "achievements_total": list(state.achievements),
            }

        self._fire(persona_id, payload)
        return payload

    # ---------- 对外快照 ----------
    def snapshot(self, persona_id: str, config: Any = None) -> Dict[str, Any]:
        state = self.get_state(persona_id)
        base_xp = int(getattr(config, "level_curve_base", 20)) if config else 20
        step_xp = int(getattr(config, "level_curve_step", 10)) if config else 10
        max_level = int(getattr(config, "max_level", 50)) if config else 50
        need = self.xp_for_next_level(state.level, base_xp, step_xp, max_level)
        progress = 1.0 if need == 0 else min(1.0, state.total_xp / need)
        return {
            "persona_id": state.persona_id,
            "total_xp": state.total_xp,
            "level": state.level,
            "xp_to_next": need,
            "progress_to_next": round(progress, 3),
            "max_level": max_level,
            "achievements": list(state.achievements),
            "last_event_ts": state.last_event_ts,
            "last_seen_date": state.last_seen_date,
        }


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def _count_keyword_hits(text: str, keywords: List[str]) -> int:
    if not keywords:
        return 0
    low = text.lower()
    return sum(1 for kw in keywords if kw and kw.lower() in low)


def persona_id_safe(name: str) -> bool:
    """基础安全校验，避免文件名注入。"""
    if not name or len(name) > 128:
        return False
    return all(ch.isalnum() or ch in "._-" for ch in name)


# 模块级单例
_system = XPSystem()


def get_xp_system() -> XPSystem:
    return _system
