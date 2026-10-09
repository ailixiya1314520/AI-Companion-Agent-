"""
长期记忆（Long-term Memory）。

按 persona_id 给每个角色维护一份「跨会话的事实 / 偏好 / 关系 / 待办」清单，
每轮对话自动召回 top-k 注入系统提示词，使角色能记住「用户的名字、爱好、
说过要做的事、提到过的人」等不会随对话结束而消失的信息。

设计原则：

- 零额外依赖：纯本地 JSON 文件 + 关键词召回（不依赖向量库；需要时再换）
- 不阻塞主对话：所有 IO / 摘要都在后台任务里跑
- 接入成本最小：沿用 ``bind_affinity_to_context`` 的调用模式，新增
  ``bind_long_term_to_context`` 即可

存储格式 ``memory_vault/<persona_id>.json``：

    {
        "persona_id": "zh_mili_01",
        "facts": [
            {
                "id": "uuid",
                "category": "preference",
                "text": "用户喜欢草莓口味",
                "weight": 1.0,
                "added_at": "2026-09-21T12:34:56",
                "last_hit_at": null,
                "hits": 0
            },
            ...
        ]
    }
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from loguru import logger

from .utils.state_dir import resolve_state_dir

# 「心阁」状态目录：项目根/memory_vault（旧版 long_term_memory 会自动迁移过来）
STATE_DIR = resolve_state_dir("memory_vault", legacy=("long_term_memory",))

# 类别：影响检索权重与展示排序
CATEGORIES = ("identity", "preference", "event", "relationship", "task", "misc")

# 类别显示优先级（越大越靠前；用于 prompt 注入时的排序）
_CATEGORY_RANK = {
    "identity": 5,
    "preference": 4,
    "relationship": 3,
    "event": 2,
    "task": 1,
    "misc": 0,
}


def _now() -> datetime:
    return datetime.now()


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _safe_persona_id(persona_id: str) -> str:
    """把 persona_id 清洗成安全的文件名。"""
    cleaned = re.sub(r"[^\w\-_\u4e00-\u9fff]", "_", persona_id or "")
    return cleaned or "default"


def _tokenize(text: str) -> List[str]:
    """极简分词：中文按字符 + 2-gram，英文 / 数字按单词。"""
    if not text:
        return []
    tokens: List[str] = []
    buf: List[str] = []
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff":
            if buf:
                tokens.append("".join(buf))
                buf = []
            tokens.append(ch)
        elif ch.isalnum() or ch == "_":
            buf.append(ch)
        else:
            if buf:
                tokens.append("".join(buf))
                buf = []
    if buf:
        tokens.append("".join(buf))
    # 中文 2-gram：让「小明」这种 2 字词能整词命中
    chinese = [t for t in tokens if len(t) == 1 and "\u4e00" <= t <= "\u9fff"]
    bigrams = [a + b for a, b in zip(chinese, chinese[1:])]
    # 停用词：太短 / 全是数字
    filtered = [t for t in tokens if len(t) >= 2 and not t.isdigit()]
    return filtered + bigrams


@dataclass
class MemoryFact:
    """一条长期记忆。"""

    text: str
    category: str = "misc"
    weight: float = 1.0
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    added_at: str = field(default_factory=lambda: _iso(_now()))
    last_hit_at: Optional[str] = None
    hits: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MemoryFact":
        return cls(
            text=str(data.get("text", "")).strip(),
            category=str(data.get("category", "misc")),
            weight=float(data.get("weight", 1.0) or 1.0),
            id=str(data.get("id") or uuid.uuid4().hex),
            added_at=str(data.get("added_at") or _iso(_now())),
            last_hit_at=data.get("last_hit_at"),
            hits=int(data.get("hits", 0) or 0),
        )

    # --------------------------------------------------------- 召回打分
    def score_against(self, query_tokens: Iterable[str]) -> float:
        """关键词 overlap 评分，越高越相关。

        加分项：
        - 自身 token 在 query 中出现 → 每个 +2
        - 命中 query token → 每个 +1
        - 类别权重：identity / preference 略高
        - 调取热度：每次命中 ``weight`` 自增 0.05（封顶 2.0）
        """
        query_set = set(query_tokens)
        if not query_set:
            return 0.0
        own_tokens = set(_tokenize(self.text))
        if not own_tokens:
            return 0.0
        overlap = own_tokens & query_set
        if not overlap:
            return 0.0
        score = float(len(overlap))
        # 命中 query 中的整词再加权
        for tok in overlap:
            if tok in self.text:
                score += 1.0
        score += _CATEGORY_RANK.get(self.category, 0) * 0.05
        score *= max(0.5, min(self.weight, 2.0))
        return score


class MemoryCore:
    """管理单个角色的长期记忆。"""

    def __init__(self, persona_id: str, config: Any):
        self.persona_id = persona_id
        self._config = config
        self._path = os.path.join(STATE_DIR, f"{_safe_persona_id(persona_id)}.json")
        self._facts: List[MemoryFact] = []
        self._loaded = False
        # 写盘去抖：短时间内多次 ``add_fact`` 只触发一次保存
        self._save_task: Optional[asyncio.Task] = None
        self._dirty = False

    # ------------------------------------------------------------ IO
    def _clamp(self, value: int, lo: int, hi: int) -> int:
        return max(lo, min(hi, int(value)))

    def load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            if os.path.exists(self._path):
                with open(self._path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._facts = [
                    MemoryFact.from_dict(item)
                    for item in (data.get("facts") or [])
                    if isinstance(item, dict)
                ]
        except Exception as e:  # 损坏的记忆文件不应该让服务起不来
            logger.warning(
                f"Failed to load long-term memory for {self.persona_id}: {e}"
            )
            self._facts = []

    def save(self) -> None:
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "persona_id": self.persona_id,
                        "facts": [fact.to_dict() for fact in self._facts],
                        "updated_at": _iso(_now()),
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as e:
            logger.warning(
                f"Failed to save long-term memory for {self.persona_id}: {e}"
            )

    def schedule_save(self) -> None:
        """异步去抖保存：避免高频写入。"""
        self._dirty = True
        if self._save_task and not self._save_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # 没有运行中的 loop（例如被测试代码直接调用）就同步落盘
            if self._dirty:
                self.save()
                self._dirty = False
            return

        async def _flush():
            await asyncio.sleep(2.0)
            if self._dirty:
                self.save()
                self._dirty = False

        self._save_task = loop.create_task(_flush())

    # ------------------------------------------------------------ 增删改
    def add_fact(
        self,
        text: str,
        category: str = "misc",
        weight: float = 1.0,
        dedupe_threshold: float = 0.85,
    ) -> Optional[MemoryFact]:
        """记录一条事实，返回写入或命中的那条；近重复则提升权重不重复入库。

        ``dedupe_threshold`` 控制「多相似算同一件事」的严格度（0~1）；
        仅在新事实与旧事实的 token overlap ratio 高于阈值时合并。
        """
        self.load()
        text = (text or "").strip()
        if not text:
            return None
        if category not in CATEGORIES:
            category = "misc"

        cfg = self._config
        max_facts = int(getattr(cfg, "max_facts", 200) or 200)
        new_tokens = set(_tokenize(text))
        if not new_tokens:
            return None

        # 去重：与最相似的已有事实合并
        for fact in self._facts:
            old_tokens = set(_tokenize(fact.text))
            if not old_tokens:
                continue
            overlap = new_tokens & old_tokens
            union = new_tokens | old_tokens
            ratio = len(overlap) / max(1, len(union))
            if ratio >= dedupe_threshold and fact.category == category:
                # 合并：把 weight 加上去，不重复入库
                fact.weight = min(2.0, fact.weight + max(0.1, weight * 0.5))
                self.schedule_save()
                return fact

        # 超上限：按 weight 升序淘汰最低权重的（且最近 hit 过的优先保留）
        if len(self._facts) >= max_facts:
            self._facts.sort(key=lambda f: (f.weight, f.hits))
            self._facts.pop(0)

        fact = MemoryFact(text=text, category=category, weight=float(weight))
        self._facts.append(fact)
        self.schedule_save()
        return fact

    def remove_fact(self, fact_id: str) -> bool:
        self.load()
        before = len(self._facts)
        self._facts = [f for f in self._facts if f.id != fact_id]
        if len(self._facts) < before:
            self.schedule_save()
            return True
        return False

    # ------------------------------------------------------------ 检索
    def search(
        self, query: str, top_k: Optional[int] = None, min_score: float = 1.0
    ) -> List[MemoryFact]:
        """返回与 query 相关的 top-k 事实（关键词 overlap）。"""
        self.load()
        top_k = self._clamp(
            int(
                top_k if top_k is not None else getattr(self._config, "recall_top_k", 8)
            ),
            1,
            50,
        )
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []

        scored: List[tuple] = []
        for fact in self._facts:
            s = fact.score_against(q_tokens)
            if s >= min_score:
                scored.append((s, fact))
        scored.sort(key=lambda x: x[0], reverse=True)

        results = [fact for _, fact in scored[:top_k]]
        if results:
            # 命中加权重，刷新 last_hit_at
            now = _iso(_now())
            for fact in results:
                fact.hits += 1
                fact.weight = min(2.0, fact.weight + 0.05)
                fact.last_hit_at = now
            self.schedule_save()
        return results

    # ------------------------------------------------------------ 序列化
    def to_prompt(self, facts: List[MemoryFact], max_chars: int = 1200) -> str:
        """把召回的事实拼成可注入系统提示词的片段。"""
        if not facts:
            return ""
        lines: List[str] = [
            '\n\n## 你对这位用户的记忆（来自长期记忆，不要复述编号，也不要刻意表现"我记得"）'
        ]
        for fact in facts:
            line = f"- [{fact.category}] {fact.text}"
            lines.append(line)
        text = "\n".join(lines)
        if len(text) > max_chars:
            text = text[: max_chars - 3] + "..."
        return text

    def snapshot(self) -> Dict[str, Any]:
        self.load()
        return {
            "persona_id": self.persona_id,
            "count": len(self._facts),
            "facts": [fact.to_dict() for fact in self._facts[-20:]],
            "path": self._path,
        }


# --------------------------------------------------------------- 全局缓存
_MANAGERS: Dict[str, Any] = {}


def _resolve_backend(config: Any) -> str:
    """从 config 读 ``backend`` 字段，缺省 ``keyword``（原行为）。

    ``backend`` 支持：
    - ``keyword``：纯关键词 overlap（默认，零依赖，最初版）
    - ``fts5``：SQLite FTS5 关键词检索（始终可用；需要 FTS5 编译进 sqlite）
    - ``hybrid``：FTS5 + 可选 sentence-transformers + RRF 融合
    """
    name = str(getattr(config, "backend", "keyword") or "keyword").lower().strip()
    return name if name in {"keyword", "fts5", "hybrid"} else "keyword"


def get_long_term_manager(persona_id: str, config: Any) -> Any:
    """取得（并缓存）某个角色的长期记忆管理器。

    根据 ``config.backend`` 派发：
    - ``keyword`` → 原版 :class:`MemoryCore`（零依赖）
    - ``fts5``    → :class:`HybridMemory`（FTS5 only）
    - ``hybrid``  → :class:`HybridMemory`（FTS5 + sentence-transformers + RRF）

    任何 backend 都共享相同的 ``add_fact / remove_fact / search / snapshot`` API，
    上层业务（``bind_long_term_to_context`` / ``remember_from_message``）无感知。
    """
    key = _safe_persona_id(persona_id)
    backend = _resolve_backend(config)
    manager = _MANAGERS.get(key)

    if manager is None:
        if backend in {"fts5", "hybrid"}:
            try:
                # 懒导入避免 fts5 不可用时让整个模块加载失败
                from .memory_hybrid import (
                    HybridMemory,
                    migrate_json_to_sqlite,
                )

                manager = HybridMemory(
                    persona_id=persona_id,
                    config=config,
                    mode="hybrid" if backend == "hybrid" else "fts5",
                )
                # 一次性把旧 JSON 迁过来
                migrate_json_to_sqlite(persona_id)
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"Falling back to keyword backend for {persona_id}: hybrid init failed: {e}"
                )
                manager = MemoryCore(persona_id, config)
        else:
            manager = MemoryCore(persona_id, config)
        _MANAGERS[key] = manager
    else:
        # 配置可能被热切换，刷新引用但不丢已加载事实
        manager._config = config
        # 如果旧 manager 是 keyword 而新配置要求 hybrid，切换
        if backend in {"fts5", "hybrid"} and isinstance(manager, MemoryCore):
            try:
                from .memory_hybrid import (
                    HybridMemory,
                    migrate_json_to_sqlite,
                )

                migrate_json_to_sqlite(persona_id)
                manager = HybridMemory(
                    persona_id=persona_id,
                    config=config,
                    mode="hybrid" if backend == "hybrid" else "fts5",
                )
                _MANAGERS[key] = manager
            except Exception:  # noqa: BLE001
                pass
    return manager


# --------------------------------------------------------------- 便捷绑定
def bind_long_term_to_context(
    context: Any,
    query: Optional[str] = None,
    top_k: Optional[int] = None,
) -> List[MemoryFact]:
    """把与 ``query`` 最相关的若干条长期记忆注入 Agent 的动态系统提示。

    - 若 ``query`` 为空，则只尝试把上一轮热点事实保留在 prompt 里（不重新召回）
    - 注入失败 / 系统未启用时返回空列表，不影响正常对话
    """
    try:
        character_config = context.character_config
        config = getattr(character_config, "memory_config", None)
        if config is None or not getattr(config, "enabled", True):
            return []

        manager = get_long_term_manager(character_config.persona_id, config)
        facts = manager.search(query or "", top_k=top_k) if query else []

        if not facts and getattr(config, "keep_recent_on_empty", True):
            # 没召回任何事实，回填最近的几条作 fallback
            snapshot = manager.snapshot()
            facts = [MemoryFact.from_dict(s) for s in snapshot["facts"][-3:]]

        if not facts:
            return []

        agent = getattr(context, "agent_engine", None)
        extra = manager.to_prompt(facts)
        if agent is not None and hasattr(agent, "set_extra_prompt_section"):
            # 通过统一的分段接口写入，与好感度 / 桌宠情绪 / 桌面感知 / 提醒等段互不覆盖
            agent.set_extra_prompt_section("long_term", extra)
        return facts
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Long-term memory binding failed: {e}")
        return []


# --------------------------------------------------------------- 轻量提取
# 不调用额外 LLM：用规则从用户发言里识别「名字 / 偏好 / 待办 / 关系」。
# 优点：零额外 token 成本、可控；缺点：召回率一般。
# 后面可换成让 LLM 抽 fact 的更高质量路径（见 conf.yaml `memory_config.use_llm_extractor`）。

_IDENTITY_PATTERNS = [
    re.compile(r"我(?:叫|的名字是|是|名字叫)\s*([\u4e00-\u9fffA-Za-z0-9_]{2,16})"),
    re.compile(r"我是\s*([\u4e00-\u9fffA-Za-z0-9_]{2,16})\b"),
    re.compile(
        r"(?:my name is|i am called|i'm called)\s*([A-Za-z][A-Za-z0-9_ ]{1,20})", re.I
    ),
]

_PREFERENCE_PATTERNS = [
    re.compile(
        r"我(?:喜欢|爱|最爱|偏好|常喝|常吃|习惯)\s*([\u4e00-\u9fffA-Za-z0-9、，\s]{1,30})"
    ),
    re.compile(
        r"我(?:不喜欢|讨厌|不爱|不想|烦)\s*([\u4e00-\u9fffA-Za-z0-9、，\s]{1,30})"
    ),
    re.compile(
        r"i (?:like|love|prefer|hate|dislike)\s+([A-Za-z][A-Za-z0-9 ,]{1,30})", re.I
    ),
]

_TASK_PATTERNS = [
    re.compile(
        r"(?:提醒我|记一下|记住|帮我记|别忘了)\s*[：:，,]?\s*([\u4e00-\u9fffA-Za-z0-9、\s]{1,40})"
    ),
    re.compile(r"remind me to\s+(.+?)(?:\.|$)", re.I),
]

_RELATIONSHIP_PATTERNS = [
    re.compile(
        r"(?:我(?:的)?(?:老婆|老公|男朋友|女朋友|闺蜜|朋友|同事|老板|妈妈|爸爸|儿子|女儿))\s*(?:叫|是)?\s*([\u4e00-\u9fffA-Za-z0-9]{1,16})"
    ),
    re.compile(
        r"my (?:wife|husband|boyfriend|girlfriend|friend|boss|mom|dad)\s+(?:is )?(?:called )?([A-Za-z][A-Za-z0-9]{1,16})",
        re.I,
    ),
]


def extract_facts_from_text(text: str) -> List[Dict[str, str]]:
    """从用户发言里规则抽取事实条目（每条 ``{category, text}``）。

    不调用额外 LLM；规则覆盖：身份、偏好、待办、关系。
    优点：零额外 token 成本、可控、可复现。
    """
    if not text:
        return []
    text = text.strip()
    out: List[Dict[str, str]] = []
    seen: set = set()

    def _push(category: str, raw: str) -> None:
        raw = raw.strip().strip("，,。.!?！？ ")
        if not raw or len(raw) < 2 or len(raw) > 40:
            return
        key = (category, raw.lower())
        if key in seen:
            return
        seen.add(key)
        out.append({"category": category, "text": raw})

    # 身份
    for pat in _IDENTITY_PATTERNS:
        for m in pat.finditer(text):
            _push("identity", m.group(1))

    # 偏好（正向 / 负向分别走各自 pattern）
    # 优先匹配长串（如"我最喜欢""我最爱"），避免短串抢匹配把长串拆碎。
    positive_patterns = [
        re.compile(
            r"我(?:最喜欢|最爱|最喜欢的是|热爱|偏好|常喝|常吃|习惯|喜欢|爱)\s*([\u4e00-\u9fffA-Za-z0-9、，\s]{1,30})"
        ),
        re.compile(
            r"i (?:love|prefer|really like)\s+([A-Za-z][A-Za-z0-9 ,]{1,30})", re.I
        ),
    ]
    negative_patterns = [
        re.compile(
            r"我(?:最讨厌|最不喜欢|不喜欢|讨厌|不爱|不想|烦)\s*([\u4e00-\u9fffA-Za-z0-9、，\s]{1,30})"
        ),
        re.compile(
            r"i (?:hate|dislike|don't like|cannot stand)\s+([A-Za-z][A-Za-z0-9 ,]{1,30})",
            re.I,
        ),
    ]
    for pat in positive_patterns:
        for m in pat.finditer(text):
            _push("preference", "我喜欢" + m.group(1).strip().strip("，,。.!?！？ "))
    for pat in negative_patterns:
        for m in pat.finditer(text):
            _push("preference", "我不喜欢" + m.group(1).strip().strip("，,。.!?！？ "))

    # 待办
    for pat in _TASK_PATTERNS:
        for m in pat.finditer(text):
            _push("task", m.group(1))

    # 关系
    for pat in _RELATIONSHIP_PATTERNS:
        for m in pat.finditer(text):
            _push("relationship", m.group(0).strip())

    return out


def remember_from_message(
    persona_id: str, config: Any, user_message: str
) -> List[MemoryFact]:
    """从一条用户消息里抽取并写入长期记忆，返回实际新增 / 合并的事实。"""
    if not user_message or not getattr(config, "enabled", True):
        return []
    manager = get_long_term_manager(persona_id, config)
    written: List[MemoryFact] = []
    for item in extract_facts_from_text(user_message):
        fact = manager.add_fact(
            text=item["text"],
            category=item["category"],
            weight=1.0,
        )
        if fact is not None:
            written.append(fact)
    if written:
        manager.schedule_save()
    return written


__all__ = [
    "MemoryFact",
    "MemoryCore",
    "get_long_term_manager",
    "bind_long_term_to_context",
    "extract_facts_from_text",
    "remember_from_message",
]
