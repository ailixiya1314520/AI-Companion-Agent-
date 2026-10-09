"""
记忆衰减与巩固曲线（Ebbinghaus-style decay & consolidation）。

``memory_core.py`` 里的事实一旦写入，权重只会因为「再次命中」而单调上升，
于是有两类问题：

1. **僵尸记忆**：三年前说过一次的「我最近在学吉他」，权重永远停在 1.0，
   和昨天刚说的「我下周要考试」在检索里完全等价；
2. **噪声固化**：被误召回几次的琐事，因为 ``hits`` 涨了就再也不掉下去。

本模块给出一条可解释、可复现的遗忘曲线（**不调用任何 LLM、不引入依赖**）：

    有效权重 = 基础权重 × 留存率

    留存率 retention = floor + (1 - floor) × 0.5 ** (静置天数 / 有效半衰期)
    有效半衰期 = 基础半衰期 × 巩固倍数
    巩固倍数 = 1 + consolidation_bonus × 命中次数（封顶 max_consolidation_multiplier）

    三个参数各有明确语义：

    - ``half_life_days``：**从没被想起过**的事实，每过这么久留存率减半；
    - ``floor``：留存率下限。再久远的事实也不会归零 —— 陪伴场景里
    「她记得我小时候养过猫」本身就有价值，只是不该压过近期话题；
    - ``consolidation_bonus``：**每次成功召回都在「复习」**，半衰期随之变长，
    这就是间隔重复（spaced repetition）里「记忆越用越牢」的那一半。

    「静置天数」从 ``last_hit_at``（最近一次被召回）算起，没有则从 ``added_at`` 算起。
    因此本模块**不需要新增持久化字段**，老数据文件可直接沿用。

    关于 ``forget_threshold``：它必须**大于** ``floor`` 才有意义 —— 因为
    ``有效权重 ≥ weight × floor``，而权重最低也有 0.5（写入时不会低于此值）。
    默认 ``floor=0.25`` / ``forget_threshold=0.3`` 的组合效果是：
    一条**从未被想起**、又静置了约四个月的事实，才够资格被「梳理」掉；
    凡是被召回过的（``hits > 0``）一律保留。

对外提供的都是纯函数，任何对象只要有 ``weight`` / ``hits`` / ``added_at`` /
``last_hit_at`` 四个属性即可（:class:`~lingxi_pet.memory_core.MemoryFact` 满足）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

__all__ = [
    "DecayModel",
    "DecayStage",
    "age_days",
    "consolidation_multiplier",
    "effective_half_life_days",
    "effective_weight",
    "explain",
    "is_forgettable",
    "projection",
    "retention",
    "stage_of",
]

# 留存率分档的中文标签，用于面板展示（阈值, 名称, 说明）
_STAGES = (
    (0.85, "鲜活", "刚聊过或经常提起"),
    (0.6, "稳定", "记忆牢固，能长期保持"),
    (0.35, "淡忘", "偶尔还能想起"),
    (0.0, "边缘", "快要被淡忘，需要再次提起"),
)


@dataclass(frozen=True)
class DecayModel:
    """衰减模型参数（由 ``memory_config`` 构造）。"""

    enabled: bool = True
    half_life_days: float = 30.0
    floor: float = 0.25
    consolidation_bonus: float = 0.5
    max_consolidation_multiplier: float = 4.0
    forget_threshold: float = 0.3
    forget_min_age_days: float = 30.0

    # ---------------------------------------------------------------- 构造
    @classmethod
    def from_config(cls, config: Any) -> "DecayModel":
        """从 ``MemoryConfig``（或任何同名属性对象）构造；缺失字段用默认值。"""
        if config is None:
            return cls()

        def _num(name: str, default: float) -> float:
            try:
                raw = getattr(config, name, default)
                return float(default if raw is None else raw)
            except (TypeError, ValueError):
                return float(default)

        def _flag(name: str, default: bool) -> bool:
            raw = getattr(config, name, default)
            return bool(default if raw is None else raw)

        model = cls(
            enabled=_flag("decay_enabled", True),
            half_life_days=max(0.1, _num("decay_half_life_days", 30.0)),
            floor=min(1.0, max(0.0, _num("decay_floor", 0.25))),
            consolidation_bonus=max(0.0, _num("consolidation_bonus", 0.5)),
            max_consolidation_multiplier=max(
                1.0, _num("max_consolidation_multiplier", 4.0)
            ),
            forget_threshold=max(0.0, _num("forget_threshold", 0.3)),
            forget_min_age_days=max(0.0, _num("forget_min_age_days", 30.0)),
        )
        return model

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "half_life_days": self.half_life_days,
            "floor": self.floor,
            "consolidation_bonus": self.consolidation_bonus,
            "max_consolidation_multiplier": self.max_consolidation_multiplier,
            "forget_threshold": self.forget_threshold,
            "forget_min_age_days": self.forget_min_age_days,
        }


@dataclass(frozen=True)
class DecayStage:
    """留存率分档（面板展示用）。"""

    key: str
    label: str
    hint: str
    retention: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "hint": self.hint,
            "retention": round(self.retention, 4),
        }


# --------------------------------------------------------------------------- #
# 时间
# --------------------------------------------------------------------------- #
def _parse_iso(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def age_days(fact: Any, now: Optional[datetime] = None) -> float:
    """距最近一次「被想起」过了多少天（没被想起过就从写入时间算）。"""
    now = now or datetime.now()
    anchor = _parse_iso(getattr(fact, "last_hit_at", None)) or _parse_iso(
        getattr(fact, "added_at", None)
    )
    if anchor is None:
        return 0.0
    delta = (now - anchor).total_seconds() / 86400.0
    return max(0.0, delta)


# --------------------------------------------------------------------------- #
# 巩固（spaced repetition）
# --------------------------------------------------------------------------- #
def consolidation_multiplier(fact: Any, model: DecayModel) -> float:
    """命中次数越多，半衰期越长（1.0 = 从未被想起）。"""
    if not model.enabled or model.consolidation_bonus <= 0:
        return 1.0
    try:
        hits = max(0, int(getattr(fact, "hits", 0) or 0))
    except (TypeError, ValueError):
        hits = 0
    multiplier = 1.0 + model.consolidation_bonus * hits
    return min(model.max_consolidation_multiplier, multiplier)


def effective_half_life_days(fact: Any, model: DecayModel) -> float:
    """基础半衰期 × 巩固倍数。"""
    return model.half_life_days * consolidation_multiplier(fact, model)


# --------------------------------------------------------------------------- #
# 留存率
# --------------------------------------------------------------------------- #
def retention(
    fact: Any,
    model: Optional[DecayModel] = None,
    now: Optional[datetime] = None,
) -> float:
    """留存率 ∈ [floor, 1]；``model.enabled=False`` 时恒为 1。"""
    model = model or DecayModel()
    if not model.enabled:
        return 1.0
    half_life = effective_half_life_days(fact, model)
    if half_life <= 0:
        return model.floor
    decayed = 0.5 ** (age_days(fact, now) / half_life)
    return model.floor + (1.0 - model.floor) * decayed


def effective_weight(
    fact: Any,
    model: Optional[DecayModel] = None,
    now: Optional[datetime] = None,
) -> float:
    """基础权重 × 留存率 —— 检索排序真正该用的分数。"""
    try:
        base = float(getattr(fact, "weight", 1.0) or 1.0)
    except (TypeError, ValueError):
        base = 1.0
    return base * retention(fact, model, now)


def stage_of(value: float) -> DecayStage:
    """把留存率映射成给用户看的分档标签。"""
    for threshold, label, hint in _STAGES:
        if value >= threshold:
            key = {
                "鲜活": "fresh",
                "稳定": "stable",
                "淡忘": "fading",
                "边缘": "faint",
            }[label]
            return DecayStage(key=key, label=label, hint=hint, retention=value)
    return DecayStage(key="faint", label="边缘", hint="", retention=value)


def is_forgettable(
    fact: Any,
    model: Optional[DecayModel] = None,
    now: Optional[datetime] = None,
) -> bool:
    """是否可以被遗忘（"梳理心阁" 时删除）。

    两个必要条件，避免误删：

    - 从来没被召回过（``hits == 0``）—— 用过的记忆说明对用户有影响，保留；
    - 有效权重低于 ``forget_threshold`` 且静置超过 ``forget_min_age_days``。
    """
    model = model or DecayModel()
    if not model.enabled:
        return False
    try:
        hits = int(getattr(fact, "hits", 0) or 0)
    except (TypeError, ValueError):
        hits = 0
    if hits > 0:
        return False
    if age_days(fact, now) < model.forget_min_age_days:
        return False
    return effective_weight(fact, model, now) < model.forget_threshold


# --------------------------------------------------------------------------- #
# 面板用：解释 + 未来曲线
# --------------------------------------------------------------------------- #
def explain(
    fact: Any,
    model: Optional[DecayModel] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """给一条记忆生成衰减解释（供可视化面板展示）。"""
    model = model or DecayModel()
    now = now or datetime.now()
    r = retention(fact, model, now)
    stage = stage_of(r)
    try:
        hits = int(getattr(fact, "hits", 0) or 0)
    except (TypeError, ValueError):
        hits = 0
    try:
        base = float(getattr(fact, "weight", 1.0) or 1.0)
    except (TypeError, ValueError):
        base = 1.0
    return {
        "age_days": round(age_days(fact, now), 2),
        "hits": hits,
        "base_weight": round(base, 3),
        "retention": round(r, 4),
        "effective_weight": round(effective_weight(fact, model, now), 4),
        "half_life_days": round(model.half_life_days, 2),
        "effective_half_life_days": round(effective_half_life_days(fact, model), 2),
        "consolidation": round(consolidation_multiplier(fact, model), 3),
        "stage": stage.to_dict(),
        "forgettable": is_forgettable(fact, model, now),
    }


def projection(
    fact: Any,
    model: Optional[DecayModel] = None,
    *,
    now: Optional[datetime] = None,
    days: int = 30,
    samples: int = 16,
) -> List[Dict[str, float]]:
    """未来 ``days`` 天内留存率预测曲线（面板画折线用）。

    只做纯计算，不修改事实。返回 ``[{"day": 0, "retention": 0.93}, ...]``。
    """
    model = model or DecayModel()
    now = now or datetime.now()
    samples = max(2, min(120, int(samples)))
    days = max(1, int(days))
    out: List[Dict[str, float]] = []
    for i in range(samples):
        offset = days * i / (samples - 1)
        # 用「把 now 往前挪」的方式复用同一个纯函数，避免复制公式
        fake_now = now + _days_delta(offset)
        out.append(
            {
                "day": round(offset, 2),
                "retention": round(retention(fact, model, fake_now), 4),
            }
        )
    return out


def _days_delta(days: float):
    from datetime import timedelta

    return timedelta(days=days)


def curve_for_model(
    model: DecayModel,
    *,
    days: int = 30,
    samples: int = 16,
    hits: int = 0,
    weight: float = 1.0,
) -> List[Dict[str, float]]:
    """给定参数的「标准遗忘曲线」——面板上那条背景参考线。

    ``hits=0`` 是「从没复习过」的基准曲线；``hits>0`` 用来对比巩固效果。
    """

    class _Stub:
        def __init__(self) -> None:
            self.weight = weight
            self.hits = hits
            self.added_at = datetime.now().isoformat(timespec="seconds")
            self.last_hit_at = None

    return projection(_Stub(), model, days=days, samples=samples)


def summarize(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """把多条 :func:`explain` 的结果汇总成面板头部的统计条。"""
    if not items:
        return {
            "count": 0,
            "avg_retention": 0.0,
            "fresh": 0,
            "stable": 0,
            "fading": 0,
            "faint": 0,
            "forgettable": 0,
        }
    buckets = {"fresh": 0, "stable": 0, "fading": 0, "faint": 0}
    total = 0.0
    forgettable = 0
    for item in items:
        r = float(item.get("retention", 0.0) or 0.0)
        total += r
        key = str((item.get("stage") or {}).get("key") or "faint")
        buckets[key] = buckets.get(key, 0) + 1
        if item.get("forgettable"):
            forgettable += 1
    count = len(items)
    return {
        "count": count,
        "avg_retention": round(total / count, 4),
        "forgettable": forgettable,
        **buckets,
    }


def clamp_finite(value: float, default: float = 0.0) -> float:
    """把 NaN / inf 收敛成有限值（面板画图时避免出现 ``NaN``）。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(v) or math.isinf(v):
        return default
    return v
