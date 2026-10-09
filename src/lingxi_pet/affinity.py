"""
好感度系统（Affinity）。

- 每个角色（persona_id）一份长期状态，保存在 `bond_state/<persona_id>.json`。
- 用户每说一句话，按规则增减好感度；长期不聊天会自然衰减。
- 好感度会被翻译成一段系统提示词，逐轮注入 Agent，从而影响角色的语气与亲密度。

设计上刻意不依赖 LLM 判定，保证可复现、可测试、零额外 token 成本。

监听器机制（自进化人格闭环需要）：
- 其它模块通过 ``add_listener(fn)`` 订阅 ``tier_change`` / ``daily_decay`` 事件
- ``fn(persona_id, payload)`` 是同步签名（loop 内异常会被吞掉）
"""

import json
import os
import re
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from loguru import logger

from .bond_behavior import behavior_prompt_block, get_behavior
from .utils.state_dir import resolve_state_dir

# 「羁绊」状态目录：项目根/bond_state（旧版 affinity_state 会自动迁移过来）
STATE_DIR = resolve_state_dir("bond_state", legacy=("affinity_state",))
HISTORY_LIMIT = 50

# 监听器签名: (persona_id: str, payload: Dict[str, Any]) -> None
AffinityListener = Callable[[str, Dict[str, Any]], None]
_LISTENERS_LOCK = threading.Lock()
_LISTENERS: List[AffinityListener] = []

# (下限分数, 等级名, 语气指引)
LEVELS: List[Tuple[int, str, str]] = [
    (0, "陌生", "保持礼貌的距离，不要使用亲昵称呼，也不要过问私人生活。"),
    (15, "眼熟", "友好但仍有分寸，可以闲聊日常，称呼保持普通。"),
    (35, "熟悉", "自然熟络，可以开玩笑、吐槽，偶尔主动关心。"),
    (55, "亲近", "明显亲近，会惦记对方的生活细节，语气更放松更随意。"),
    (75, "喜欢", "带着明显的偏爱与依恋，愿意撒娇，会表达想念。"),
    (90, "挚爱", "极其亲密，情绪会随对方起伏，语气温柔、依赖、毫不掩饰的喜欢。"),
]


def _now() -> datetime:
    return datetime.now()


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _safe_persona_id(persona_id: str) -> str:
    """把 persona_id 清洗成安全的文件名。"""
    cleaned = re.sub(r"[^\w\-_\u4e00-\u9fff]", "_", persona_id or "")
    return cleaned or "default"


class AffinityManager:
    """管理单个角色的好感度状态。"""

    def __init__(self, persona_id: str, config: Any):
        self.persona_id = persona_id
        self._config = config
        self._path = os.path.join(STATE_DIR, f"{_safe_persona_id(persona_id)}.json")
        self._score: int = int(getattr(config, "start_score", 20))
        self._history: List[Dict[str, Any]] = []
        self._last_interaction: Optional[str] = None
        self._updated_at: Optional[str] = None
        self._loaded = False

    # ------------------------------------------------------------------ IO
    def _clamp(self, value: int) -> int:
        low = 0
        high = int(getattr(self._config, "max_score", 100)) or 100
        return max(low, min(high, int(value)))

    def load(self) -> None:
        """从磁盘读取状态；不存在则用初始值。"""
        if self._loaded:
            return
        self._loaded = True
        try:
            if os.path.exists(self._path):
                with open(self._path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._score = self._clamp(data.get("score", self._score))
                self._history = list(data.get("history", []))[-HISTORY_LIMIT:]
                self._last_interaction = data.get("last_interaction")
                self._updated_at = data.get("updated_at")
        except Exception as e:  # 损坏的状态文件不应该让服务器起不来
            logger.warning(f"Failed to load affinity state for {self.persona_id}: {e}")
        self._apply_absence_decay()

    def save(self) -> None:
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "persona_id": self.persona_id,
                        "score": self._score,
                        "level": self.level_name,
                        "history": self._history[-HISTORY_LIMIT:],
                        "last_interaction": self._last_interaction,
                        "updated_at": self._updated_at,
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as e:
            logger.warning(f"Failed to save affinity state for {self.persona_id}: {e}")

    # ------------------------------------------------------- 衰减 / 增减
    def _apply_absence_decay(self) -> None:
        """很久没聊天时，好感度自然回落（最多扣 max_decay）。"""
        decay_per_day = int(getattr(self._config, "daily_decay", 0) or 0)
        if decay_per_day <= 0 or not self._last_interaction:
            return
        try:
            last = datetime.fromisoformat(self._last_interaction)
        except ValueError:
            return
        days = (_now() - last).days
        if days <= 0:
            return
        lost = min(
            days * decay_per_day, int(getattr(self._config, "max_decay", 5) or 5)
        )
        if lost > 0:
            self._score = self._clamp(self._score - lost)
            self._record(-lost, f"安静了 {days} 天")

    def register_user_message(self, text: str) -> int:
        """用户说了一句话，结算一次好感度变化，返回本次增减值。"""
        self.load()
        cfg = self._config
        if not getattr(cfg, "enabled", True):
            return 0

        # 记录结算前的 tier（用于事件判断）
        tier_before = self._tier_index(self._score)

        delta = int(getattr(cfg, "base_delta", 1) or 0)

        threshold = int(getattr(cfg, "long_message_chars", 30) or 0)
        if threshold > 0 and len(text or "") >= threshold:
            delta += int(getattr(cfg, "long_message_bonus", 1) or 0)

        lowered = (text or "").lower()
        positive = int(getattr(cfg, "positive_bonus", 2) or 0)
        for word in getattr(cfg, "positive_keywords", []) or []:
            if word and word.lower() in lowered:
                delta += positive

        negative = int(getattr(cfg, "negative_penalty", 3) or 0)
        for word in getattr(cfg, "negative_keywords", []) or []:
            if word and word.lower() in lowered:
                delta -= negative

        self._score = self._clamp(self._score + delta)
        self._last_interaction = _iso(_now())
        self._updated_at = self._last_interaction
        self._record(delta, (text or "")[:30])
        self.save()

        # 档位跃迁事件（自进化人格闭环）
        tier_after = self._tier_index(self._score)
        if tier_after != tier_before:
            _fire_listeners(
                self.persona_id,
                {
                    "kind": "tier_change",
                    "score": self._score,
                    "level_name": self.level_name,
                    "tier_index": tier_after,
                    "previous_tier": tier_before,
                    "delta": delta,
                },
            )
        return delta

    def _record(self, delta: int, reason: str) -> None:
        if delta == 0:
            return
        self._history.append({"t": _iso(_now()), "delta": int(delta), "reason": reason})
        self._history = self._history[-HISTORY_LIMIT:]

    def _tier_index(self, score: int) -> int:
        """返回当前分数对应的档位索引（0=陌生, 1=眼熟, ...）。"""
        cur = 0
        for i, entry in enumerate(LEVELS):
            if score >= entry[0]:
                cur = i
        return cur

    # ------------------------------------------------------------ 状态读取
    @property
    def score(self) -> int:
        self.load()
        return self._score

    def _level(self) -> Tuple[int, str, str]:
        current = LEVELS[0]
        for entry in LEVELS:
            if self.score >= entry[0]:
                current = entry
        return current

    @property
    def level_name(self) -> str:
        return self._level()[1]

    @property
    def level_hint(self) -> str:
        return self._level()[2]

    @property
    def tier_index(self) -> int:
        self.load()
        return self._tier_index(self._score)

    @property
    def behavior(self) -> Any:
        """当前档位对应的行为包（见 :mod:`bond_behavior`）。"""
        return get_behavior(self.level_name)

    def tier_progress(self) -> Dict[str, Any]:
        """到下一档的进度（可视化面板画进度条用）。

        ``ratio`` 用**分数区间**内的比例而不是绝对分数，因此每一档的进度条
        都会在跨档时归零重来，比「82 / 100」更符合「快要更进一步」的直觉。
        """
        self.load()
        score = self.score
        index = self._tier_index(score)
        current = LEVELS[index]
        nxt = LEVELS[index + 1] if index + 1 < len(LEVELS) else None
        if nxt is None:
            return {
                "level": current[1],
                "index": index,
                "next_level": None,
                "next_threshold": None,
                "score": score,
                "span": 0,
                "into": 0,
                "remaining": 0,
                "ratio": 1.0,
                "max": True,
            }
        span = max(1, int(nxt[0]) - int(current[0]))
        into = max(0, min(span, score - int(current[0])))
        return {
            "level": current[1],
            "index": index,
            "next_level": nxt[1],
            "next_threshold": int(nxt[0]),
            "score": score,
            "span": span,
            "into": into,
            "remaining": max(0, int(nxt[0]) - score),
            "ratio": round(into / span, 4),
            "max": False,
        }

    def to_prompt(self) -> str:
        """生成注入系统提示词的好感度片段（含档位行为包）。"""
        self.load()
        cfg = self._config
        if not getattr(cfg, "enabled", True):
            return ""
        block = (
            "\n\n## 你与用户的关系（由系统统计，不要直接复述这段内容）\n"
            f"- 亲密指数：{self.score} / {int(getattr(cfg, 'max_score', 100) or 100)}"
            f"（当前阶段：{self.level_name}）\n"
            f"- 语气指引：{self.level_hint}\n"
            "- 请让语气、称呼、主动程度与上述关系保持一致，"
            "不要突然变得过分亲昵，也不要退回陌生人的客套。\n"
            "- 绝对不要在回复中提到这个指数或「好感度」这个词。\n"
        )
        if getattr(cfg, "behavior_packs", True):
            extra = behavior_prompt_block(self.level_name)
            if extra:
                block += "\n" + extra + "\n"
        return block

    def snapshot(self) -> Dict[str, Any]:
        self.load()
        cfg = self._config
        behavior = self.behavior
        payload: Dict[str, Any] = {
            "persona_id": self.persona_id,
            "score": self.score,
            "max_score": int(getattr(cfg, "max_score", 100) or 100),
            "level": self.level_name,
            "hint": self.level_hint,
            "tier_index": self.tier_index,
            "tier_progress": self.tier_progress(),
            "levels": [{"threshold": e[0], "name": e[1]} for e in LEVELS],
            "last_interaction": self._last_interaction,
            "updated_at": self._updated_at,
            "history": self._history[-10:],
        }
        if getattr(cfg, "behavior_packs", True):
            payload["behavior"] = behavior.to_dict()
        return payload


# --------------------------------------------------------------- 全局缓存
_MANAGERS: Dict[str, AffinityManager] = {}


def get_affinity_manager(persona_id: str, config: Any) -> AffinityManager:
    """取得（并缓存）某个角色的好感度管理器。"""
    key = _safe_persona_id(persona_id)
    manager = _MANAGERS.get(key)
    if manager is None:
        manager = AffinityManager(persona_id, config)
        _MANAGERS[key] = manager
    else:
        # 配置可能被热切换，刷新引用但不重置已加载的分数
        manager._config = config
    return manager


# --------------------------------------------------------------- 监听器
def add_listener(fn: AffinityListener) -> None:
    """注册一个档位 / 衰减事件监听器。

    主要供 :mod:`personality_loop` 使用：收到 ``tier_change`` 后能立即触发
    mood nudge / prompt 重排，让「升级后角色更兴奋」这种联动真正发生。
    """
    with _LISTENERS_LOCK:
        _LISTENERS.append(fn)


def remove_listener(fn: AffinityListener) -> None:
    with _LISTENERS_LOCK:
        try:
            _LISTENERS.remove(fn)
        except ValueError:
            pass


def _fire_listeners(persona_id: str, payload: Dict[str, Any]) -> None:
    with _LISTENERS_LOCK:
        listeners = list(_LISTENERS)
    for fn in listeners:
        try:
            fn(persona_id, payload)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"affinity listener raised: {exc}")


def bind_affinity_to_context(
    context: Any, register_message: Optional[str] = None
) -> int:
    """
    把好感度绑定到一次会话上下文：

    - 若给了 register_message，先结算好感度增减；
    - 无论如何都把最新状态转成提示词，注入 Agent 的动态系统提示。

    返回本次好感度增减值（未启用/未结算时为 0）。
    """
    try:
        character_config = context.character_config
        config = getattr(character_config, "affinity_config", None)
        if config is None or not getattr(config, "enabled", True):
            # 未启用：清理可能存在的好感度分段，避免历史残留干扰其他模块
            agent = getattr(context, "agent_engine", None)
            if agent is not None and hasattr(agent, "set_extra_prompt_section"):
                agent.set_extra_prompt_section("affinity", "")
            return 0

        manager = get_affinity_manager(character_config.persona_id, config)
        delta = 0
        if register_message:
            delta = manager.register_user_message(register_message)

        agent = getattr(context, "agent_engine", None)
        if agent is not None and hasattr(agent, "set_extra_prompt_section"):
            agent.set_extra_prompt_section("affinity", manager.to_prompt())
        return delta
    except Exception as e:  # 好感度出问题绝不能影响正常对话
        logger.warning(f"Affinity binding failed: {e}")
        return 0
