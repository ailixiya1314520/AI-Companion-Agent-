"""
Pet mood feedback loop — turn chat-flow events into a visible Live2D mood.

设计思路（参考 OpenPetAgent）：
- 对话状态 / 错误 / 用户静默 → 切换 pet 的「情绪」（mood）
- 情绪状态被广播给前端，前端可把它映射到 Live2D 表情上
- 同时在 system prompt 里塞一小段「当前心境」，让 LLM 也能配合

Mood 枚举：
    idle      — 默认 / 闲
    curious   — 对话开始
    thinking  — 对话进行中（如果需要）
    happy     — 对话顺利完成
    concerned — 对话出错 / 负面关键词命中
    excited   — 升级 / 完成提醒 / 完成成就

监听器：模块级 PetMoodMachine 单例 + 可注册的 callback 列表。
WsGateway 在 init 时注册一个回调，用来把 mood 推送到 /client-ws。
"""

import threading
import time
from dataclasses import asdict as _asdict_helper
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from .utils.async_utils import fire_and_forget


class PetMood(str, Enum):
    """宠物情绪枚举。"""

    IDLE = "idle"
    CURIOUS = "curious"
    THINKING = "thinking"
    HAPPY = "happy"
    CONCERNED = "concerned"
    EXCITED = "excited"

    @property
    def expression_hint(self) -> str:
        """映射到 Live2D 模型里常见的表情 tag。"""
        return {
            PetMood.IDLE: "idle",
            PetMood.CURIOUS: "curious",
            PetMood.THINKING: "thinking",
            PetMood.HAPPY: "happy",
            PetMood.CONCERNED: "concerned",
            PetMood.EXCITED: "excited",
        }[self]


@dataclass
class PetMoodState:
    """一个角色当前的宠物情绪状态。"""

    persona_id: str
    mood: PetMood = PetMood.IDLE
    reason: str = ""
    last_event_ts: float = 0.0
    last_decay_ts: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        d = _asdict_helper(self)
        d["mood"] = self.mood.value
        d["expression"] = self.mood.expression_hint
        return d


# 监听器签名: (persona_id: str, state: PetMoodState) -> None
MoodListener = Callable[[str, PetMoodState], None]


class PetMoodMachine:
    """进程级单例：按 persona_id 维护 mood，并通知注册过的监听器。

    同时维护一个**情绪历史环形缓冲**（每角色最近 :data:`HISTORY_LIMIT` 次变化），
    供人格快照面板画情绪曲线；不落盘、不参与任何决策，进程重启即清空。
    """

    #: 每个角色保留多少次情绪变化（够画一屏曲线）
    HISTORY_LIMIT = 200

    def __init__(self) -> None:
        self._states: Dict[str, PetMoodState] = {}
        self._listeners: List[MoodListener] = []
        self._lock = threading.Lock()
        # persona_id → [{mood, reason, ts, expression}, ...]（时间升序）
        self._history: Dict[str, List[Dict[str, Any]]] = {}

    # ---------- 状态读取 ----------
    def get_state(self, persona_id: str) -> PetMoodState:
        with self._lock:
            state = self._states.get(persona_id)
            if state is None:
                state = PetMoodState(
                    persona_id=persona_id,
                    mood=PetMood.IDLE,
                    reason="",
                    last_event_ts=time.time(),
                    last_decay_ts=time.time(),
                )
                self._states[persona_id] = state
            return state

    def get_mood(self, persona_id: str) -> PetMood:
        return self.get_state(persona_id).mood

    # ---------- 状态写入 ----------
    def set_mood(
        self,
        persona_id: str,
        mood: PetMood,
        reason: str = "",
        *,
        notify: bool = True,
    ) -> PetMoodState:
        """切换 mood；notify=False 可用于静默读取/批量更新。"""
        with self._lock:
            old = self._states.get(persona_id)
            now = time.time()
            if old is not None and old.mood == mood and not reason:
                # 同一情绪且没有新理由就不重复广播
                return old
            state = PetMoodState(
                persona_id=persona_id,
                mood=mood,
                reason=reason or "",
                last_event_ts=now,
                last_decay_ts=now,
            )
            self._states[persona_id] = state
            self._record_history(persona_id, state)

        if notify:
            self._fire(persona_id, state)
        return state

    def _record_history(self, persona_id: str, state: PetMoodState) -> None:
        """把一次情绪变化写进环形缓冲（调用方需已持有锁）。"""
        bucket = self._history.setdefault(persona_id, [])
        bucket.append(
            {
                "mood": state.mood.value,
                "reason": state.reason or "",
                "ts": state.last_event_ts,
                "expression": state.mood.expression_hint,
            }
        )
        if len(bucket) > self.HISTORY_LIMIT:
            del bucket[: len(bucket) - self.HISTORY_LIMIT]

    def history(self, persona_id: str, limit: int = 40) -> List[Dict[str, Any]]:
        """取该角色最近的情绪变化（时间升序），供面板画曲线。"""
        with self._lock:
            bucket = list(self._history.get(persona_id, []))
        if limit <= 0:
            return bucket
        return bucket[-int(limit) :]

    def touch(self, persona_id: str) -> None:
        """不改变 mood，但刷新 last_decay_ts（用户仍然活跃）。"""
        with self._lock:
            state = self._states.get(persona_id)
            if state is None:
                state = PetMoodState(
                    persona_id=persona_id,
                    mood=PetMood.IDLE,
                    reason="",
                    last_event_ts=time.time(),
                    last_decay_ts=time.time(),
                )
                self._states[persona_id] = state
            else:
                state.last_decay_ts = time.time()

    def decay_if_idle(
        self,
        persona_id: str,
        idle_decay_seconds: float,
    ) -> Optional[PetMoodState]:
        """如果用户已经 idle 太久了，就把 mood 拉回 IDLE。返回新状态或 None。"""
        with self._lock:
            state = self._states.get(persona_id)
            if state is None:
                return None
            if state.mood == PetMood.IDLE:
                # 已经在 idle，刷新时间即可
                state.last_decay_ts = time.time()
                return None
            if time.time() - state.last_decay_ts < idle_decay_seconds:
                return None
            state.mood = PetMood.IDLE
            state.reason = "用户长时间静默"
            state.last_event_ts = time.time()
            state.last_decay_ts = state.last_event_ts
            new_state = state
            self._record_history(persona_id, new_state)

        self._fire(persona_id, new_state)
        return new_state

    # ---------- 监听器 ----------
    def add_listener(self, listener: MoodListener) -> None:
        with self._lock:
            self._listeners.append(listener)

    def remove_listener(self, listener: MoodListener) -> None:
        with self._lock:
            try:
                self._listeners.remove(listener)
            except ValueError:
                pass

    def _fire(self, persona_id: str, state: PetMoodState) -> None:
        # 拷贝一份避免回调里 add/remove 出问题
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                # 监听器可能是 async 函数：交给 fire_and_forget 调度，
                # 否则协程永远不会被 await，前端收不到情绪变化
                fire_and_forget(fn(persona_id, state))
            except Exception as exc:  # noqa: BLE001
                # 监听器里抛错不能让机器坏掉
                import logging

                logging.getLogger(__name__).warning("pet mood listener raised: %s", exc)

    def snapshot_all(self) -> Dict[str, Dict[str, Any]]:
        """调试用：所有 persona_id 当前的 mood 快照。"""
        with self._lock:
            return {k: v.to_dict() for k, v in self._states.items()}


# 模块级单例
_machine = PetMoodMachine()


def get_pet_mood_machine() -> PetMoodMachine:
    return _machine


# --------------------------------------------------------------------------- #
# 注入到 system prompt
# --------------------------------------------------------------------------- #
def build_mood_prompt_block(state: PetMoodState, max_chars: int = 220) -> str:
    if state.mood == PetMood.IDLE and not state.reason:
        return ""
    if state.reason:
        body = f"你刚才{state.reason}，现在的心情是「{state.mood.value}」。请带着这份情绪自然地回复用户，不要复述或解释这条提示。"
    else:
        body = f"你现在的心情是「{state.mood.value}」，请保持这份情绪。"
    if len(body) > max_chars:
        body = body[: max_chars - 1] + "…"
    return f"## 当前心境\n{body}"


def bind_pet_mood_to_context(context: Any) -> str:
    """读取 persona_id 当前 mood 并注入到 agent._extra_system_prompt。"""
    config = getattr(context.character_config, "pet_mood_config", None)
    if config is None or not getattr(config, "enabled", True):
        return ""

    persona_id = context.character_config.persona_id
    state = _machine.get_state(persona_id)
    block = build_mood_prompt_block(
        state, max_chars=getattr(config, "prompt_max_chars", 220)
    )
    if not block:
        return ""

    try:
        agent = context.agent_engine
        if hasattr(agent, "set_extra_prompt_section"):
            agent.set_extra_prompt_section("pet_mood", block)
        else:
            previous = getattr(agent, "_extra_system_prompt", "") or ""
            agent._extra_system_prompt = (previous + "\n\n" + block).strip()
    except Exception:  # noqa: BLE001
        return ""
    return block


def record_chat_event(context: Any, *, kind: str) -> Optional[PetMoodState]:
    """
    对话流事件 → mood 切换的统一入口。

    kind ∈ {"start", "end", "error", "user_idle"}
    返回切换后的状态（没有切换时返回 None）。
    """
    config = getattr(context.character_config, "pet_mood_config", None)
    if config is None or not getattr(config, "enabled", True):
        return None

    persona_id = context.character_config.persona_id
    flag_attr = f"enable_{kind}" if kind != "user_idle" else "enable_user_idle"
    if not getattr(config, flag_attr, True):
        return None

    mapping = {
        "start": (PetMood.CURIOUS, "用户刚刚发来消息"),
        "end": (PetMood.HAPPY, "上一轮对话顺利结束"),
        "error": (PetMood.CONCERNED, "上一轮对话出错了"),
        "user_idle": (PetMood.IDLE, "用户长时间静默"),
    }
    mood, reason = mapping.get(kind, (PetMood.IDLE, ""))
    return _machine.set_mood(persona_id, mood, reason)
