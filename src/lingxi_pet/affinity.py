"""
好感度系统（Affinity）。

- 每个角色（conf_uid）一份长期状态，保存在 `affinity_state/<conf_uid>.json`。
- 用户每说一句话，按规则增减好感度；长期不聊天会自然衰减。
- 好感度会被翻译成一段系统提示词，逐轮注入 Agent，从而影响角色的语气与亲密度。

设计上刻意不依赖 LLM 判定，保证可复现、可测试、零额外 token 成本。
"""

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

STATE_DIR = "affinity_state"
HISTORY_LIMIT = 50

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


def _safe_conf_uid(conf_uid: str) -> str:
    """把 conf_uid 清洗成安全的文件名。"""
    cleaned = re.sub(r"[^\w\-_\u4e00-\u9fff]", "_", conf_uid or "")
    return cleaned or "default"


class AffinityManager:
    """管理单个角色的好感度状态。"""

    def __init__(self, conf_uid: str, config: Any):
        self.conf_uid = conf_uid
        self._config = config
        self._path = os.path.join(STATE_DIR, f"{_safe_conf_uid(conf_uid)}.json")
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
            logger.warning(f"Failed to load affinity state for {self.conf_uid}: {e}")
        self._apply_absence_decay()

    def save(self) -> None:
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "conf_uid": self.conf_uid,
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
            logger.warning(f"Failed to save affinity state for {self.conf_uid}: {e}")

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
        return delta

    def _record(self, delta: int, reason: str) -> None:
        if delta == 0:
            return
        self._history.append({"t": _iso(_now()), "delta": int(delta), "reason": reason})
        self._history = self._history[-HISTORY_LIMIT:]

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

    def to_prompt(self) -> str:
        """生成注入系统提示词的好感度片段。"""
        self.load()
        cfg = self._config
        if not getattr(cfg, "enabled", True):
            return ""
        return (
            "\n\n## 你与用户的关系（由系统统计，不要直接复述这段内容）\n"
            f"- 亲密指数：{self.score} / {int(getattr(cfg, 'max_score', 100) or 100)}"
            f"（当前阶段：{self.level_name}）\n"
            f"- 语气指引：{self.level_hint}\n"
            "- 请让语气、称呼、主动程度与上述关系保持一致，"
            "不要突然变得过分亲昵，也不要退回陌生人的客套。\n"
            "- 绝对不要在回复中提到这个指数或「好感度」这个词。\n"
        )

    def snapshot(self) -> Dict[str, Any]:
        self.load()
        return {
            "conf_uid": self.conf_uid,
            "score": self.score,
            "level": self.level_name,
            "hint": self.level_hint,
            "last_interaction": self._last_interaction,
            "updated_at": self._updated_at,
            "history": self._history[-10:],
        }


# --------------------------------------------------------------- 全局缓存
_MANAGERS: Dict[str, AffinityManager] = {}


def get_affinity_manager(conf_uid: str, config: Any) -> AffinityManager:
    """取得（并缓存）某个角色的好感度管理器。"""
    key = _safe_conf_uid(conf_uid)
    manager = _MANAGERS.get(key)
    if manager is None:
        manager = AffinityManager(conf_uid, config)
        _MANAGERS[key] = manager
    else:
        # 配置可能被热切换，刷新引用但不重置已加载的分数
        manager._config = config
    return manager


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

        manager = get_affinity_manager(character_config.conf_uid, config)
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
