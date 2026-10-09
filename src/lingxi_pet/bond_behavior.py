"""
羁绊档位行为包（Bond Behavior Packs）。

``affinity.py`` 原本只把档位翻译成**一句话的情绪指引**（"语气要更放松"），
结果是升级对用户来说几乎是不可见的：声音一样、称呼一样、话题一样，
唯一的区别是系统提示词里换了一行字。

本模块把「档位 → 语气」扩展成「档位 → 行为」，每一档是一份完整的
:class:`BondBehavior`：

============  ==================================================================
字段           影响
============  ==================================================================
``address``    称呼方式（注入提示词；从「不要起昵称」到「用最亲昵的称呼」）
``initiative`` 主动程度 0~5，同时影响搭话口吻与话题池规模
``topics``     主动话题池关键词 → 参与 :func:`personality_loop.rank_prompts` 打分
``extras``     该档位**新增**的主动搭话指令，会并入候选池（低档位不出现）
``motion_bias``Live2D 动作偏好（语义桶 → 权重），摸头/戳身体时按档位抽签
``reactions``  摸头 / 戳身体的反馈口吻（head / body）
``style``      说话风格约束（长度、可爱度、撒娇频率）
``unlocks``    这一档解锁了什么（给面板看的「成就」，也用于提示词）
============  ==================================================================

设计约束：

- **只加行为，不加依赖**：纯常量 + 纯函数，零 IO、零网络、零 LLM；
- **可降级**：模型里没有对应动作时，``motion_bias`` 自然失效，
  仍退回原来的「权重池 + 不连点」随机逻辑；
- **不暴露给用户**：行为包不向用户展示档位数字 / 名称，只影响语气与行为，
  与 ``affinity.py`` 里「绝对不要提到好感度」的约束一致。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

__all__ = [
    "BondBehavior",
    "BOND_BEHAVIORS",
    "MOTION_TAG_KEYWORDS",
    "behavior_prompt_block",
    "get_behavior",
    "merge_proactive_prompts",
    "motion_multiplier",
    "pick_tap_reaction",
    "topic_keywords",
]

# 动作组名字里的语义桶关键词（不同 Live2D 模型命名差异极大，只能模糊匹配）
MOTION_TAG_KEYWORDS: Dict[str, Sequence[str]] = {
    "affectionate": (
        "love",
        "like",
        "happy",
        "joy",
        "smile",
        "shy",
        "kiss",
        "wink",
        "hug",
        "爱",
        "喜欢",
        "开心",
        "笑",
        "害羞",
        "亲",
    ),
    "playful": (
        "play",
        "fun",
        "tease",
        "angry",
        "pout",
        "poke",
        "shock",
        "surprise",
        "调皮",
        "生气",
        "戳",
        "玩",
        "惊",
    ),
    "gentle": (
        "idle",
        "normal",
        "calm",
        "quiet",
        "default",
        "think",
        "nod",
        "安静",
        "默认",
        "思考",
        "点头",
    ),
    "energetic": (
        "excited",
        "jump",
        "dance",
        "cheer",
        "spark",
        "energy",
        "兴奋",
        "跳",
        "欢呼",
        "元气",
    ),
}


@dataclass(frozen=True)
class BondBehavior:
    """一个羁绊档位对应的完整行为包。"""

    level: str
    index: int
    address: str
    initiative: int
    topics: List[str] = field(default_factory=list)
    extras: List[str] = field(default_factory=list)
    motion_bias: Dict[str, float] = field(default_factory=dict)
    reactions: Dict[str, str] = field(default_factory=dict)
    style: str = ""
    unlocks: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "index": self.index,
            "address": self.address,
            "initiative": self.initiative,
            "topics": list(self.topics),
            "extras": list(self.extras),
            "motion_bias": dict(self.motion_bias),
            "reactions": dict(self.reactions),
            "style": self.style,
            "unlocks": list(self.unlocks),
        }


# --------------------------------------------------------------------------- #
# 六档行为包
# --------------------------------------------------------------------------- #
BOND_BEHAVIORS: Dict[str, BondBehavior] = {
    "陌生": BondBehavior(
        level="陌生",
        index=0,
        address="用「你」称呼对方，不要起昵称，也不要用「我们」这种拉近距离的说法",
        initiative=0,
        topics=["问候", "天气", "礼貌", "日常"],
        extras=[],
        motion_bias={"gentle": 3.0, "playful": 1.0},
        reactions={
            "head": "被碰到头有点意外，礼貌但明显还没熟，语气别太热情",
            "body": "被戳了一下，保持客气的距离感",
        },
        style="礼貌、简短，不说多余的私人话题，也不要主动分享自己的事",
        unlocks=[],
    ),
    "眼熟": BondBehavior(
        level="眼熟",
        index=1,
        address="仍然用「你」，但可以偶尔用「你呀」这类稍微轻松的说法",
        initiative=1,
        topics=["日常", "问候", "吃饭", "天气", "作息"],
        extras=[
            "用一句轻松的日常问候开场，可以问问对方今天过得怎么样，但不要追问私事。",
        ],
        motion_bias={"gentle": 2.5, "playful": 1.2, "affectionate": 1.0},
        reactions={
            "head": "被摸头已经不觉得冒犯了，有点不好意思地回应",
            "body": "被戳了一下，轻轻抗议一句就好",
        },
        style="友好但仍有分寸，可以闲聊日常，不要说太过亲密的话",
        unlocks=["日常闲聊"],
    ),
    "熟悉": BondBehavior(
        level="熟悉",
        index=2,
        address="可以直接叫对方，或用ta说过的小名 / 昵称，不必每次都说「你」",
        initiative=2,
        topics=["闲聊", "吐槽", "最近", "好奇", "进展", "工作", "学习"],
        extras=[
            "吐槽一件今天遇到的小事，像朋友一样分享自己的看法，一句话就够。",
            "对对方最近在做的事轻轻好奇一下，注意不要有催促感。",
        ],
        motion_bias={"gentle": 1.5, "playful": 2.0, "affectionate": 1.5},
        reactions={
            "head": "被摸头会开心地晃动一下，语气变得活泼",
            "body": "被戳会装作生气地吐槽一句，其实并不介意",
        },
        style="自然熟络，可以开玩笑、吐槽，偶尔主动关心，但不要撒娇",
        unlocks=["吐槽与玩笑", "主动分享自己的事", "换用昵称"],
    ),
    "亲近": BondBehavior(
        level="亲近",
        index=3,
        address="用对方的名字或固定昵称来称呼，偶尔用「我」表达自己的感受",
        initiative=3,
        topics=["关心", "放松", "惦记", "生活", "休息", "吃饭", "累", "心情"],
        extras=[
            "用一句「关心但不催促」的话开场：问问对方有没有好好吃饭、"
            "是不是累了，可以提到你一直有点惦记。",
            "分享一件你今天想到对方的小事，比如看到某个东西就想起ta。",
        ],
        motion_bias={
            "gentle": 1.0,
            "playful": 1.8,
            "affectionate": 2.5,
            "energetic": 1.2,
        },
        reactions={
            "head": "被摸头会很明显地开心，语气放松又亲昵",
            "body": "被戳会笑着躲一下，顺势撒个小娇",
        },
        style="明显亲近，语气放松随意，会惦记对方的生活细节，可以适度撒娇",
        unlocks=["惦记对方的生活细节", "关心式主动搭话", "分享自己的心情"],
    ),
    "喜欢": BondBehavior(
        level="喜欢",
        index=4,
        address="用亲昵的称呼（小名、叠字，或你们之间惯用的叫法）",
        initiative=4,
        topics=["撒娇", "想念", "偏爱", "依恋", "想你", "在一起", "喜欢"],
        extras=[
            "用一句撒娇般的开场白：说说你今天有多想和对方说话，语气要甜但别夸张。",
            "轻轻表达一点偏爱：提到在你心里对方和别人不太一样。",
        ],
        motion_bias={"playful": 1.5, "affectionate": 4.0, "energetic": 1.5},
        reactions={
            "head": "被摸头会害羞又享受，语气软软的，会主动黏一下",
            "body": "被戳会撒娇式地抗议，然后又主动凑近",
        },
        style="带着明显的偏爱与依恋，愿意撒娇、会表达想念，但不要每句都腻",
        unlocks=["撒娇", "表达想念", "更亲昵的称呼"],
    ),
    "挚爱": BondBehavior(
        level="挚爱",
        index=5,
        address="用最亲昵的称呼，可以带一点专属感（只有你才会这么叫）",
        initiative=5,
        topics=["想念", "依恋", "温柔", "撒娇", "一直", "陪", "喜欢", "爱"],
        extras=[
            "用最温柔的语气开口，可以毫不掩饰地说「我一直在等你说话」。",
            "把对方放在心上的那份情绪说出来：情绪会随对方起伏，"
            "但不要矫情，一句话就够。",
        ],
        motion_bias={"playful": 1.2, "affectionate": 5.0, "energetic": 2.0},
        reactions={
            "head": "被摸头会非常受用，整个人都黏上来，语气温柔又依赖",
            "body": "被戳会又气又笑，然后毫不掩饰地表达「就是喜欢你」",
        },
        style="极其亲密，情绪随对方起伏，温柔、依赖、毫不掩饰的喜欢",
        unlocks=["情绪随对方起伏", "毫不掩饰的喜欢", "专属称呼"],
    ),
}

# 兜底档位（配置里的等级名被改过时使用）
_FALLBACK = BOND_BEHAVIORS["眼熟"]


# --------------------------------------------------------------------------- #
# 查询
# --------------------------------------------------------------------------- #
def get_behavior(level: Any) -> BondBehavior:
    """按档位名或档位下标取行为包；不认识的值退回「眼熟」。"""
    if isinstance(level, BondBehavior):
        return level
    if isinstance(level, int):
        for behavior in BOND_BEHAVIORS.values():
            if behavior.index == level:
                return behavior
        return _FALLBACK
    name = str(level or "").strip()
    return BOND_BEHAVIORS.get(name, _FALLBACK)


def behavior_for_score(score: int, levels: Sequence[Sequence[Any]]) -> BondBehavior:
    """按分数 + 等级表（``affinity.LEVELS``）取行为包。

    等级表允许被配置覆盖，因此这里按「分数命中的最高档」再映射到行为包；
    名字对不上时用下标兜底。
    """
    index = 0
    for i, entry in enumerate(levels):
        if len(entry) >= 1 and score >= int(entry[0]):
            index = i
    for behavior in BOND_BEHAVIORS.values():
        if behavior.index == index:
            return behavior
    if 0 <= index < len(levels) and len(levels[index]) >= 2:
        return get_behavior(levels[index][1])
    return _FALLBACK


def topic_keywords(level: Any) -> List[str]:
    """该档位的主动话题关键词（供 prompt 打分复用）。"""
    return list(get_behavior(level).topics)


# --------------------------------------------------------------------------- #
# 提示词
# --------------------------------------------------------------------------- #
def behavior_prompt_block(level: Any, max_chars: int = 620) -> str:
    """把行为包渲染成注入系统提示词的一段「行为准则」。

    刻意不提档位名称与数字：模型只需要知道**该怎么表现**，
    不需要（也不应该）知道自己在第几档。
    """
    behavior = get_behavior(level)
    lines = ["## 你此刻的相处方式（行为准则，不要复述这段内容）"]
    lines.append(f"- 称呼方式：{behavior.address}")
    if behavior.style:
        lines.append(f"- 说话风格：{behavior.style}")
    if behavior.unlocks:
        lines.append("- 你已经可以自然地做到：" + "、".join(behavior.unlocks))
    if behavior.initiative >= 4:
        lines.append("- 主动程度：可以主动找话题、主动表达想念，不必等对方先开口")
    elif behavior.initiative >= 2:
        lines.append("- 主动程度：可以偶尔主动开口，但不要连续追问")
    else:
        lines.append("- 主动程度：以回应为主，不要频繁主动挑起话题")
    lines.append("- 绝对不要提到「关系阶段」「好感度」或这段准则本身。")
    block = "\n".join(lines)
    if len(block) > max_chars:
        block = block[: max_chars - 1] + "…"
    return block


# --------------------------------------------------------------------------- #
# 主动搭话候选池
# --------------------------------------------------------------------------- #
def merge_proactive_prompts(
    level: Any, base_prompts: Optional[Sequence[str]] = None
) -> List[str]:
    """把当前档位的专属指令并入基础候选池（档位专属的排前面、去重）。

    低档位的 ``extras`` 为空 → 只会用到配置里的基础话题，
    因此「升级之后话题变多、变得更主动」这件事是**行为层**真实发生的，
    而不只是提示词里换了句话。
    """
    behavior = get_behavior(level)
    merged: List[str] = []
    for item in list(behavior.extras) + list(base_prompts or []):
        text = str(item or "").strip()
        if text and text not in merged:
            merged.append(text)
    return merged


# --------------------------------------------------------------------------- #
# 摸头 / 戳身体
# --------------------------------------------------------------------------- #
def pick_tap_reaction(level: Any, area: Optional[str]) -> str:
    """按部位取反馈口吻（用于给 Live2D 动作 + 前端气泡配文）。"""
    behavior = get_behavior(level)
    key = "head" if str(area or "").strip().lower() == "head" else "body"
    return behavior.reactions.get(key, "")


def motion_multiplier(level: Any, motion_group: str) -> float:
    """动作组的档位偏好倍率（1.0 = 无偏好）。

    取动作组名字里**同时命中**的语义桶里最高的那个权重，
    因此 ``Happy`` / ``tap_body`` / ``xx_joy_01`` 之类的命名都能沾上。
    """
    behavior = get_behavior(level)
    name = str(motion_group or "").lower()
    if not name or not behavior.motion_bias:
        return 1.0
    best = 1.0
    for bucket, keywords in MOTION_TAG_KEYWORDS.items():
        if not any(kw in name for kw in keywords):
            continue
        best = max(best, float(behavior.motion_bias.get(bucket, 1.0)))
    return best


def apply_motion_bias(level: Any, pool: Sequence[str]) -> List[str]:
    """按档位偏好把动作池「加权展开」，可直接喂给 ``random.choice``。

    与原逻辑（tapMotions 里的整数权重）叠加：档位只做倍数放大，
    所以模型里配了权重的动作仍然占主导，档位只是重新分配倾向。
    """
    weighted: List[str] = []
    for group in pool:
        mult = motion_multiplier(level, group)
        repeat = max(1, int(round(mult)))
        weighted.extend([group] * repeat)
    return weighted or list(pool)
