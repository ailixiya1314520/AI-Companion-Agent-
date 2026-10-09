# FILE: src/lingxi_pet/agent/tools/memory.py
"""长期记忆工具：让 AI 在对话里主动「记住 / 回想 / 忘掉」用户的事。

已有的长期记忆链路是「规则抽取 + 每轮自动召回」：
- 规则抽取只认固定句式（我叫… / 我喜欢… / 提醒我…），召回率有限；
- 自动召回只按当轮 query 的关键词匹配，模型自己没有检索能力。

这里补上 Function Calling 的一环，主模型可以：
- ``remember_fact``：判断「这句话值得长期记住」时主动入库（比正则准得多）；
- ``recall_memory``：用户问「你还记得…吗」时主动翻记忆，而不是只依赖
  每轮自动注入的那几条；
- ``forget_memory``：用户要求「忘掉这件事」时精确删除。

与规则抽取共用 ``long_term_memory/<conf_uid>.json`` 同一份存储，互不冲突。
"""

from __future__ import annotations

from typing import Any, List, Optional

from loguru import logger

from .registry import Tool

# 类别与 long_term_memory.CATEGORIES 保持一致（供 schema 枚举展示）
_CATEGORY_LABELS = {
    "identity": "身份（名字、职业、年龄等）",
    "preference": "偏好（喜欢 / 讨厌什么）",
    "event": "事件（发生过的事）",
    "relationship": "关系（家人朋友同事）",
    "task": "待办（要提醒做的事）",
    "misc": "其他",
}


def _resolve_character_config() -> Optional[Any]:
    """拿到当前角色配置（优先运行中的 ServiceContext，退化读 conf.yaml）。"""
    try:
        from ...service_context import get_default_context

        context = get_default_context()
        character_config = getattr(context, "character_config", None)
        if character_config is not None:
            return character_config
    except Exception as e:  # noqa: BLE001
        logger.debug(f"取运行中上下文失败，改用 conf.yaml：{e}")

    try:
        from ...config_manager import read_yaml, validate_config

        return validate_config(read_yaml("conf.yaml")).character_config
    except Exception as e:  # noqa: BLE001
        logger.warning(f"读取 conf.yaml 失败，记忆工具不可用：{e}")
        return None


def _get_manager() -> Optional[Any]:
    """取得当前角色的长期记忆管理器；未启用 / 配置缺失时返回 None。"""
    character_config = _resolve_character_config()
    if character_config is None:
        return None
    config = getattr(character_config, "long_term_memory_config", None)
    if config is None or not getattr(config, "enabled", True):
        return None
    from ...long_term_memory import get_long_term_manager

    return get_long_term_manager(character_config.conf_uid, config)


def remember_fact(text: str, category: str = "misc") -> str:
    """把一条关于用户的事实写入长期记忆。"""
    manager = _get_manager()
    if manager is None:
        return (
            "[error] 长期记忆未启用（conf.yaml 里 long_term_memory_config.enabled）。"
        )

    text = (text or "").strip()
    if not text:
        return "[error] 要记住的内容不能为空。"
    if len(text) > 120:
        text = text[:120]

    category = (category or "misc").strip().lower()
    if category not in _CATEGORY_LABELS:
        category = "misc"

    fact = manager.add_fact(text=text, category=category, weight=1.2)
    if fact is None:
        return "[error] 这条内容没有有效信息，没有记住。"
    label = _CATEGORY_LABELS.get(fact.category, fact.category)
    logger.info(f"🧠 remember_fact 写入 [{fact.category}] {fact.text[:40]}")
    return f"已记住（{label}）：{fact.text}"


def recall_memory(query: str = "", top_k: int = 5) -> str:
    """按关键词检索长期记忆，返回相关的条目。"""
    manager = _get_manager()
    if manager is None:
        return (
            "[error] 长期记忆未启用（conf.yaml 里 long_term_memory_config.enabled）。"
        )

    query = (query or "").strip()
    if not query:
        # 没有关键词时返回最近的记忆，方便「你还记得我吗」这类问题
        snapshot = manager.snapshot()
        facts = snapshot.get("facts", [])
        if not facts:
            return "（长期记忆里暂时什么都没有）"
        lines = ["（最近的记忆，按时间倒序）"]
        for item in reversed(facts[-5:]):
            lines.append(f"- [{item.get('category', 'misc')}] {item.get('text', '')}")
        return "\n".join(lines)

    try:
        top_k = max(1, min(int(top_k), 10))
    except (TypeError, ValueError):
        top_k = 5

    facts = manager.search(query, top_k=top_k)
    if not facts:
        return f"（没有搜到和「{query}」相关的记忆）"
    lines = [f"（搜到 {len(facts)} 条与「{query}」相关的记忆）"]
    for fact in facts:
        lines.append(f"- [{fact.category}] {fact.text}")
    return "\n".join(lines)


def forget_memory(keyword: str) -> str:
    """按关键词删除长期记忆里匹配的条目。"""
    manager = _get_manager()
    if manager is None:
        return (
            "[error] 长期记忆未启用（conf.yaml 里 long_term_memory_config.enabled）。"
        )

    keyword = (keyword or "").strip()
    if not keyword:
        return "[error] 请提供要忘掉的内容关键词。"

    manager.load()
    matched = [f for f in manager._facts if keyword in f.text or f.text in keyword]
    if not matched:
        return f"（没有找到包含「{keyword}」的记忆，什么也没删）"

    for fact in matched:
        manager._facts.remove(fact)
    manager.schedule_save()
    removed = "；".join(f.text for f in matched[:5])
    logger.info(f"🧠 forget_memory 删除 {len(matched)} 条：{removed[:60]}")
    return f"已忘掉 {len(matched)} 条记忆：{removed}"


MEMORY_TOOLS: List[Tool] = [
    Tool(
        name="remember_fact",
        description=(
            "把一条关于用户的重要事实写入你的长期记忆，重启也不会忘。"
            "当用户主动告诉你 TA 的名字、喜好、习惯、人际关系、待办事项，"
            "或说了「记住这个」时使用。只记值得长期记住的信息，"
            "一句话只记一条，不要把闲聊内容存进去。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "要记住的内容，用第三人称简述，例如「用户的名字是小明」「用户不喜欢香菜」。",
                },
                "category": {
                    "type": "string",
                    "enum": list(_CATEGORY_LABELS.keys()),
                    "description": "内容类别，默认 misc。",
                },
            },
            "required": ["text"],
        },
        func=remember_fact,
    ),
    Tool(
        name="recall_memory",
        description=(
            "按关键词检索你的长期记忆，看看关于这位用户你都记过什么。"
            "当用户问「你还记得我吗」「我之前说过什么」「我叫什么」"
            "这类考记忆的问题时使用；不要凭空编造，查不到就如实说忘了。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "检索关键词，例如「名字」「喜欢的食物」。留空则返回最近的记忆。",
                },
                "top_k": {
                    "type": "integer",
                    "description": "最多返回几条（1~10，默认 5）。",
                },
            },
            "required": [],
        },
        func=recall_memory,
    ),
    Tool(
        name="forget_memory",
        description=(
            "从长期记忆里删除包含指定关键词的条目。"
            "当用户明确说「忘掉这件事」「别记这个了」时使用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "要删除的记忆所包含的关键词。",
                },
            },
            "required": ["keyword"],
        },
        func=forget_memory,
    ),
]

__all__ = ["MEMORY_TOOLS", "remember_fact", "recall_memory", "forget_memory"]
