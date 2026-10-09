"""
自进化人格闭环（Self-evolving personality loop）。

把现有四套子系统串成一个反馈环：

    XP 事件 ──► 偏好快照 ──► 主动搭话 prompt 排序
                              │
    好感度档位 ──► 偏好快照 ──┼──► mood nudge
                              │
    桌宠情绪 ──► 偏好快照 ──┤
                              │
    长期记忆召回 ──► 偏好快照 ┘

设计原则：
- **零额外依赖**，全部用 stdlib
- **防御性**：任何子系统的失败都不能让主对话流程挂掉（异常一律吞掉并 log）
- **可配置**：``PersonalityLoopConfig`` 控制每条联动是否启用
- **可观测**：快照结构清晰，便于 /api/personality 调试

事件来源：
- ``xp_system`` 的 level-up → 触发 ``EXCITED`` mood + 在 prompt 排序里加分
- ``affinity`` 的 tier 跃迁 → 触发 ``EXCITED`` mood + 调整 prompt 偏好
- ``memory_core`` 召回的事实 → 直接进入快照
- ``pet_mood`` 当前情绪 → 用于 prompt 排序

组件：
- :class:`PersonalitySnapshot` —— 当前人格的不可变视图
- :class:`PersonalityLoop`     —— 进程级单例，跨 persona_id 维护偏好向量
- :func:`get_personality_loop` —— 模块级访问入口
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from loguru import logger

from .bond_behavior import get_behavior, merge_proactive_prompts
from .memory_core import MemoryFact, get_long_term_manager
from .memory_decay import explain as explain_decay
from .pet_mood import PetMood, get_pet_mood_machine


# --------------------------------------------------------------------------- #
# 偏好快照
# --------------------------------------------------------------------------- #
@dataclass
class PersonalitySnapshot:
    """单个角色当前的人格快照（不可变，便于在 prompt 间复用）。

    所有字段都为可选；子系统未启用时填默认空值。
    """

    persona_id: str = ""
    built_at: float = field(default_factory=time.time)

    # ---- 当前子状态 ----
    mood: str = PetMood.IDLE.value
    mood_reason: str = ""
    affinity_score: int = 0
    affinity_level: str = "陌生"
    affinity_tier_index: int = 0
    xp_level: int = 1
    xp_total: int = 0
    xp_progress: float = 0.0
    achievements: List[str] = field(default_factory=list)
    recent_facts: List[Dict[str, Any]] = field(default_factory=list)

    # ---- 羁绊行为包（档位驱动）----
    bond_progress: Dict[str, Any] = field(default_factory=dict)
    address: str = ""
    unlocks: List[str] = field(default_factory=list)
    initiative: int = 0

    # ---- 心阁（记忆）状态 ----
    memory_backend: str = ""
    memory_count: int = 0
    memory_decay: Dict[str, Any] = field(default_factory=dict)

    # ---- 派生信号 ----
    just_leveled_up: bool = False
    just_unlocked_achievement: Optional[str] = None
    just_tier_changed: bool = False  # 上一刻和这一刻 tier 不同
    milestone_age_minutes: Optional[int] = None  # 距最近升级过了多久

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# 评分器：候选 prompt 的上下文相关打分
# --------------------------------------------------------------------------- #
MOOD_KEYWORDS: Dict[str, List[str]] = {
    # 候选 prompt 中出现的关键词 → 该情绪加成
    PetMood.EXCITED.value: ["升级", "成就", "奖励", "庆祝", "棒", "开心", "终于", "喜"],
    PetMood.HAPPY.value: ["喜欢", "开心", "真好", "可爱", "舒服", "轻松"],
    PetMood.CURIOUS.value: [
        "怎么样",
        "进展",
        "在忙",
        "今天",
        "最近",
        "做了啥",
        "忙什么",
    ],
    PetMood.CONCERNED.value: ["辛苦了", "还好吗", "累不累", "辛苦", "休息"],
    PetMood.IDLE.value: ["随便", "想到", "刚才", "突然", "顺便", "小事"],
}

# 羁绊档位 → 主动话题关键词，直接复用行为包（bond_behavior），
# 不再单独维护一份容易和 affinity 脱节的词表。
_AFFINITY_PROMPT_HINTS = {
    level: get_behavior(level).topics
    for level in ("陌生", "眼熟", "熟悉", "亲近", "喜欢", "挚爱")
}


def _score_prompt(
    prompt: str,
    snapshot: PersonalitySnapshot,
    *,
    prefer_excited_after_milestone_minutes: int,
) -> float:
    """对一条候选 prompt 打分；越高越值得选。"""
    score = 0.0
    pl = prompt.lower()

    # 1) mood 对齐（命中关键词 + 该情绪就是当前 mood）
    for mood_name, keywords in MOOD_KEYWORDS.items():
        hit = sum(1 for kw in keywords if kw in pl)
        if hit:
            score += hit * 0.5
            if mood_name == snapshot.mood:
                score += 1.5

    # 2) affinity tier 对齐
    hints = _AFFINITY_PROMPT_HINTS.get(snapshot.affinity_level, [])
    hit = sum(1 for kw in hints if kw in pl)
    if hit:
        score += hit * (0.3 + snapshot.affinity_tier_index * 0.1)

    # 3) XP milestone：升级后一段时间内更喜欢「庆祝/激励」类
    if snapshot.just_leveled_up:
        score += 2.0
    elif (
        snapshot.milestone_age_minutes is not None
        and snapshot.milestone_age_minutes <= prefer_excited_after_milestone_minutes
    ):
        score += 1.0

    # 4) 长期记忆关键词 overlap：prompt 里出现的事实越多越相关
    for fact in snapshot.recent_facts:
        text = (fact.get("text") or "").lower()
        if not text:
            continue
        # 简单的 token 重叠
        tokens = {t for t in re.split(r"[\s,。.,!?！？，、]+", text) if len(t) >= 2}
        if not tokens:
            continue
        if any(tok in pl for tok in tokens):
            score += 0.4

    # 5) 通用随机抖动，避免完全确定 → 让体验有变化
    score += (hash(prompt) % 100) / 1000.0

    return score


def rank_prompts(
    snapshot: PersonalitySnapshot,
    candidates: Sequence[str],
    *,
    prefer_excited_after_milestone_minutes: int = 15,
) -> List[Tuple[str, float]]:
    """对候选 prompt 排序；返回 ``[(prompt, score)]``，按 score 降序。

    没启用 personality_loop 时上游仍可用随机选择；
    上层用 ``rank_prompts`` 后只需 ``ranked[0][0]``。
    """
    if not candidates:
        return []
    scored = [
        (
            p,
            _score_prompt(
                p,
                snapshot,
                prefer_excited_after_milestone_minutes=prefer_excited_after_milestone_minutes,
            ),
        )
        for p in candidates
    ]
    scored.sort(key=lambda kv: kv[1], reverse=True)
    return scored


# --------------------------------------------------------------------------- #
# 编排器主类
# --------------------------------------------------------------------------- #
LoopListener = Callable[[str, Dict[str, Any]], None]


class PersonalityLoop:
    """进程级单例：聚合 XP / 好感度 / 情绪 / 长期记忆，提供偏好快照和 prompt 排序。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: List[LoopListener] = []
        # persona_id → 最近一次 XP 升级时间戳（用于 milestone_age_minutes 计算）
        self._last_milestone_ts: Dict[str, float] = {}
        # persona_id → 最近一次 XP level（用于检测「上一刻 vs 这一刻」升级）
        self._last_xp_level: Dict[str, int] = {}
        # persona_id → 最近一次 affinity tier index
        self._last_affinity_tier: Dict[str, int] = {}

    # ---------- 监听器 ----------
    def add_listener(self, fn: LoopListener) -> None:
        with self._lock:
            self._listeners.append(fn)

    def remove_listener(self, fn: LoopListener) -> None:
        with self._lock:
            try:
                self._listeners.remove(fn)
            except ValueError:
                pass

    def _fire(self, persona_id: str, payload: Dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(persona_id, payload)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"personality loop listener raised: {exc}")

    # ---------- 事件入口 ----------
    def on_xp_event(self, persona_id: str, payload: Dict[str, Any]) -> None:
        """XP 事件回调（由 ``xp_system.add_listener`` 接入）。

        - 升级 → 记录 milestone 时间；fire listener 让其它子系统做联动
        - 成就解锁 → 通知所有 listener
        """
        try:
            level = int(payload.get("level", 1) or 1)
            previous_level = int(payload.get("previous_level", level) or level)
            unlocked = list(payload.get("achievements_unlocked", []) or [])

            level_up = bool(payload.get("level_up", False))
            with self._lock:
                self._last_xp_level[persona_id] = level
                if level_up:
                    self._last_milestone_ts[persona_id] = time.time()

            if level_up or unlocked:
                self._fire(
                    persona_id,
                    {
                        "kind": "xp_milestone",
                        "level_up": level_up,
                        "previous_level": previous_level,
                        "new_level": level,
                        "achievements_unlocked": unlocked,
                    },
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"personality_loop.on_xp_event failed: {exc}")

    def on_affinity_change(
        self, persona_id: str, score: int, level_name: str, tier_index: int
    ) -> None:
        """好感度变化回调（在 ``AffinityManager`` 里调）。

        - tinder 跃迁 → fire listener；其它子系统据此调整 prompt / mood
        """
        try:
            with self._lock:
                old_tier = self._last_affinity_tier.get(persona_id, tier_index)
                self._last_affinity_tier[persona_id] = tier_index
                changed = old_tier != tier_index

            if changed:
                self._fire(
                    persona_id,
                    {
                        "kind": "affinity_tier_change",
                        "score": score,
                        "level_name": level_name,
                        "tier_index": tier_index,
                        "previous_tier": old_tier,
                    },
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"personality_loop.on_affinity_change failed: {exc}")

    # ---------- 偏好快照组装 ----------
    def build_snapshot(
        self,
        persona_id: str,
        *,
        query: Optional[str] = None,
        character_config: Any = None,
        full: bool = False,
    ) -> PersonalitySnapshot:
        """读取 XP / 好感度 / 情绪 / 长期记忆，组装一个快照。

        每个子系统独立 try，任何一个失败也不会让快照整体挂掉。

        Args:
            full: 是否附带「重量级」字段（记忆条数、衰减分布、参考曲线）。
                主动搭话每轮都会构建快照，那里传 ``False`` 以免多读一次全表；
                可视化面板走 ``/api/personality``，传 ``True``。
        """
        snap = PersonalitySnapshot(persona_id=persona_id)

        # ---- mood ----
        try:
            state = get_pet_mood_machine().get_state(persona_id)
            snap.mood = state.mood.value
            snap.mood_reason = state.reason or ""
        except Exception:  # noqa: BLE001
            pass

        # ---- affinity ----
        if character_config is not None:
            try:
                from .affinity import get_affinity_manager

                aff_cfg = getattr(character_config, "affinity_config", None)
                if aff_cfg is not None and getattr(aff_cfg, "enabled", True):
                    mgr = get_affinity_manager(persona_id, aff_cfg)
                    snap.affinity_score = int(mgr.score)
                    snap.affinity_level = mgr.level_name
                    # tier index 取 LEVELS 表里当前等级的位次。
                    # 注意：必须取「分数够得到的最高档」，不能取第一个满足条件
                    # 的档位（LEVELS[0] 的门槛是 0，那样永远会得到 0）。
                    snap.affinity_tier_index = int(mgr.tier_index)
                    with self._lock:
                        old = self._last_affinity_tier.get(
                            persona_id, snap.affinity_tier_index
                        )
                    snap.just_tier_changed = old != snap.affinity_tier_index

                    # ---- 档位行为包 ----
                    behavior = get_behavior(snap.affinity_level)
                    snap.address = behavior.address
                    snap.unlocks = list(behavior.unlocks)
                    snap.initiative = int(behavior.initiative)
                    snap.bond_progress = mgr.tier_progress()
            except Exception:  # noqa: BLE001
                pass

        # ---- xp ----
        if character_config is not None:
            try:
                from .xp_system import get_xp_system

                xp_cfg = getattr(character_config, "xp_config", None)
                state = get_xp_system().snapshot(persona_id, config=xp_cfg)
                snap.xp_level = int(state.get("level", 1) or 1)
                snap.xp_total = int(state.get("total_xp", 0) or 0)
                snap.xp_progress = float(state.get("progress_to_next", 0.0) or 0.0)
                snap.achievements = list(state.get("achievements", []) or [])

                with self._lock:
                    old_level = self._last_xp_level.get(persona_id, snap.xp_level)
                snap.just_leveled_up = snap.xp_level > old_level
                ts = self._last_milestone_ts.get(persona_id)
                if ts:
                    snap.milestone_age_minutes = max(0, int((time.time() - ts) / 60))
            except Exception:  # noqa: BLE001
                pass

        # ---- long-term memory 召回 ----
        if character_config is not None:
            try:
                ltm_cfg = getattr(character_config, "memory_config", None)
                if ltm_cfg is not None and getattr(ltm_cfg, "enabled", True):
                    mgr = get_long_term_manager(persona_id, ltm_cfg)
                    top_k = min(3, int(getattr(ltm_cfg, "recall_top_k", 8) or 8))
                    facts: List[MemoryFact] = (
                        mgr.search(query or "", top_k=top_k) if query else []
                    )
                    model = getattr(mgr, "decay_model", None)
                    model = model() if callable(model) else None
                    snap.recent_facts = [
                        (
                            {**fact.to_dict(), "decay": explain_decay(fact, model)}
                            if model is not None
                            else fact.to_dict()
                        )
                        for fact in facts
                    ]

                    if full:
                        state = mgr.snapshot(with_decay=False)
                        snap.memory_backend = str(state.get("backend") or "")
                        snap.memory_count = int(state.get("count") or 0)
                        if model is not None:
                            detail = mgr.decay_snapshot(limit=20)
                            snap.memory_decay = {
                                "model": detail.get("model", {}),
                                "summary": detail.get("summary", {}),
                                "curve": detail.get("curve", []),
                                "facts": detail.get("facts", []),
                            }
            except Exception:  # noqa: BLE001
                pass

        return snap

    # ---------- 主动搭话 prompt 排序 ----------
    def select_proactive_prompt(
        self,
        persona_id: str,
        character_config: Any,
        candidates: Sequence[str],
        *,
        prefer_excited_after_milestone_minutes: int = 15,
    ) -> str:
        """给出一组候选 prompt，挑一条最适合当前人格的。

        若 ``personality_loop_config.proactive_prompt_scoring`` 关闭或
        快照构建失败：返回 ``random.choice(candidates)``。
        """
        cfg = getattr(character_config, "personality_loop_config", None)
        if cfg is not None and not getattr(cfg, "proactive_prompt_scoring", True):
            import random

            return random.choice(list(candidates)) if candidates else ""

        try:
            snapshot = self.build_snapshot(
                persona_id, query="", character_config=character_config
            )
            # 羁绊档位行为包：当前档位专属的搭话指令并入候选池
            aff_cfg = getattr(character_config, "affinity_config", None)
            if aff_cfg is not None and getattr(aff_cfg, "behavior_packs", True):
                candidates = merge_proactive_prompts(
                    snapshot.affinity_level, candidates
                )
            ranked = rank_prompts(
                snapshot,
                candidates,
                prefer_excited_after_milestone_minutes=prefer_excited_after_milestone_minutes,
            )
            return ranked[0][0] if ranked else (candidates[0] if candidates else "")
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"select_proactive_prompt failed, using random: {exc}")
            import random

            return random.choice(list(candidates)) if candidates else ""

    # ---------- 可视化面板 ----------
    def personality_payload(
        self, persona_id: str, character_config: Any
    ) -> Dict[str, Any]:
        """给前端人格面板用的完整快照：羁绊 / 情绪曲线 / 记忆留存与召回来源。

        所有子系统都已在 :meth:`build_snapshot` 里单独 try 过，
        这里再包一层是为了让面板**永远拿得到结构完整的 JSON**，
        某个子系统没启用时对应字段为空对象而不是 500。
        """
        snap = self.build_snapshot(
            persona_id, query="", character_config=character_config, full=True
        )
        payload = snap.to_dict()

        # ---- 情绪曲线 ----
        try:
            payload["mood_history"] = get_pet_mood_machine().history(
                persona_id, limit=40
            )
        except Exception:  # noqa: BLE001
            payload["mood_history"] = []

        # ---- 羁绊（含行为包与档位表）----
        try:
            from .affinity import get_affinity_manager

            aff_cfg = getattr(character_config, "affinity_config", None)
            if aff_cfg is not None and getattr(aff_cfg, "enabled", True):
                payload["bond"] = get_affinity_manager(persona_id, aff_cfg).snapshot()
            else:
                payload["bond"] = {"enabled": False}
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"personality_payload: bond section failed: {exc}")
            payload["bond"] = {}

        payload["generated_at"] = time.time()
        return payload

    # ---------- 一次性 wiring ----------
    def install_into_xp_system(self) -> None:
        """注册到 ``xp_system`` 的全局单例上。重复注册会去重。"""
        try:
            from .xp_system import get_xp_system

            xp = get_xp_system()

            # 用一个「知道 personality_loop」的薄包装函数注册，
            # 避免 loop 自身的 on_xp_event 出现重复引用
            def _adapter(persona_id: str, payload: Dict[str, Any]) -> None:
                self.on_xp_event(persona_id, payload)

            existing = getattr(xp, "_listeners", []) or []
            if any(
                getattr(listener, "_personality_loop_marker", False)
                for listener in existing
            ):
                return
            _adapter._personality_loop_marker = True  # type: ignore[attr-defined]
            xp.add_listener(_adapter)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"install_into_xp_system failed: {exc}")

    def install_mood_nudge_listener(
        self,
        *,
        on_level_up: bool = True,
        on_tier_up: bool = True,
    ) -> None:
        """注册监听器：升级 / 档位跃迁 → 触发 mood nudge。

        默认让 ``pet_mood`` 切到 ``EXCITED``，前端会收到广播切 Live2D 表情。
        """

        def _listener(persona_id: str, payload: Dict[str, Any]) -> None:
            try:
                kind = payload.get("kind")
                mood = None
                reason = ""
                if kind == "xp_milestone" and on_level_up and payload.get("level_up"):
                    mood = PetMood.EXCITED
                    reason = "刚升级啦"
                elif kind == "xp_milestone" and payload.get("achievements_unlocked"):
                    mood = PetMood.EXCITED
                    reason = "解锁了新成就"
                elif kind == "affinity_tier_change" and on_tier_up:
                    mood = PetMood.EXCITED
                    reason = f"关系升到了「{payload.get('level_name', '熟悉')}」"
                if mood is not None:
                    get_pet_mood_machine().set_mood(persona_id, mood, reason)
            except Exception:  # noqa: BLE001
                pass

        _listener._personality_loop_marker = True  # type: ignore[attr-defined]
        self.add_listener(_listener)


# --------------------------------------------------------------------------- #
# 模块级单例
# --------------------------------------------------------------------------- #
_loop = PersonalityLoop()


def get_personality_loop() -> PersonalityLoop:
    return _loop


__all__ = [
    "PersonalitySnapshot",
    "PersonalityLoop",
    "get_personality_loop",
    "rank_prompts",
]
