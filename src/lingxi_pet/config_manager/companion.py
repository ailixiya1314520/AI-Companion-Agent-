"""
Configuration models for the "companion" features:
- ProactiveConfig: let the AI speak up on its own when the user is idle.
- AffinityConfig: a persistent affinity/favorability score that biases the
  character's tone towards the user.
- MemoryConfig: cross-session memory of facts/preferences/relationships.
- DesktopAwarenessConfig: observe foreground app / window title / cursor
  region and inject a compact snippet into the system prompt.
- PetMoodConfig: maintain a mood state machine that drives Live2D expressions
  and is broadcast to the frontend.
- XPSystemConfig: persistent XP / level / achievement growth loop.
- ReminderConfig: schedule and fire user-set reminders parsed from natural
  language.
"""

from typing import ClassVar, Dict, List, Literal

from pydantic import BaseModel, Field

from .i18n import Description, I18nMixin

# 内置的主动搭话话题指令（可被 conf.yaml / characters/*.yaml 覆盖）
DEFAULT_PROACTIVE_PROMPTS: List[str] = [
    "用户已经安静很久了。用一句自然、简短、带点关心的话主动开口，不要提到这条提醒，也不要道歉。",
    "安静的有点久了。分享一件你此刻想到的小事，或者对用户正在忙的事情轻轻好奇一下，一句话就够。",
    "用户可能在学习或工作。轻轻问一句进展，语气要柔和，不要有催促感。",
    "主动找一个轻松的话题开场，比如天气、心情、有没有好好吃饭，别太刻意。",
]

DEFAULT_GREETING_PROMPT = (
    "用户刚刚把你打开。用一句自然、开心、简短的话迎接他，"
    "可以带一点你个人的小情绪。不要提到这条提醒。"
)

# 默认的正面 / 负面关键词（好感度增减用）
DEFAULT_POSITIVE_KEYWORDS: List[str] = [
    "谢谢",
    "谢谢你",
    "喜欢你",
    "爱你",
    "辛苦了",
    "好可爱",
    "真棒",
    "厉害",
    "陪你",
    "抱抱",
    "乖",
]
DEFAULT_NEGATIVE_KEYWORDS: List[str] = [
    "讨厌",
    "滚",
    "闭嘴",
    "烦人",
    "笨蛋",
    "无聊",
    "不想理你",
]


# 截图分析的默认指令（发给视觉模型，让它把屏幕内容转成文字描述）
DEFAULT_SCREENSHOT_ANALYSIS_PROMPT = (
    "这是用户当前电脑屏幕的截图。请用两三句话客观描述用户正在做什么："
    "打开了什么应用、大致在看什么内容、处于什么状态。只描述事实，不要评价，"
    "不要建议，不要输出多余的开场白。"
)


class ProactiveConfig(I18nMixin, BaseModel):
    """空闲主动搭话配置：用户长时间不说话时，让角色主动开口。"""

    enabled: bool = Field(True, alias="enabled")
    idle_seconds: int = Field(90, alias="idle_seconds")
    min_interval_seconds: int = Field(300, alias="min_interval_seconds")
    active_hours: str = Field("9-23", alias="active_hours")
    greeting_on_connect: bool = Field(True, alias="greeting_on_connect")
    greeting_delay_seconds: int = Field(6, alias="greeting_delay_seconds")
    greeting_prompt: str = Field(DEFAULT_GREETING_PROMPT, alias="greeting_prompt")
    prompts: List[str] = Field(
        default_factory=lambda: list(DEFAULT_PROACTIVE_PROMPTS), alias="prompts"
    )
    # ---- 上下文感知主动搭话（截屏 → 视觉模型 → 文字描述） ----
    # 主动搭话前先截一张屏，交给视觉模型分析用户当前在做什么
    attach_screenshot: bool = Field(False, alias="attach_screenshot")
    # llm_configs 中用于截图分析的视觉模型键（如 "zhipu_llm"），留空则不分析
    screenshot_provider: str = Field("", alias="screenshot_provider")
    # 截图最长边（像素），越小程序延迟越低
    screenshot_max_side: int = Field(1152, alias="screenshot_max_side")
    # 发给视觉模型的分析指令
    screenshot_analysis_prompt: str = Field(
        DEFAULT_SCREENSHOT_ANALYSIS_PROMPT, alias="screenshot_analysis_prompt"
    )

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Let the AI start talking by itself when the user stays idle (default: False)",
            zh="用户长时间不说话时，是否让 AI 主动开口（默认：False）",
        ),
        "idle_seconds": Description(
            en="Seconds of user silence before the AI speaks up (default: 90)",
            zh="用户静默多少秒后 AI 主动搭话（默认：90）",
        ),
        "min_interval_seconds": Description(
            en="Minimum seconds between two proactive messages, prevents spamming (default: 300)",
            zh="两次主动搭话之间的最小间隔，防止刷屏（默认：300）",
        ),
        "active_hours": Description(
            en="Only be proactive during this hour range, e.g. '9-23'. Leave empty for always (default: '9-23')",
            zh="只在此时段内主动搭话，例如 '9-23'。留空表示不限时段（默认：'9-23'）",
        ),
        "greeting_on_connect": Description(
            en="Greet the user once the frontend connects (default: True)",
            zh="前端连接后是否主动打招呼（默认：True）",
        ),
        "greeting_delay_seconds": Description(
            en="Delay before the connection greeting, gives the model/TTS time to warm up (default: 6)",
            zh="开场问候前的延迟秒数，留给模型和 TTS 预热时间（默认：6）",
        ),
        "greeting_prompt": Description(
            en="Instruction used for the connection greeting",
            zh="开场问候使用的指令",
        ),
        "prompts": Description(
            en="Candidate instructions for the idle proactive messages, one is picked randomly",
            zh="空闲主动搭话的候选指令，每次随机挑一条",
        ),
        "attach_screenshot": Description(
            en="Take a screenshot before each proactive message and analyze it (default: False)",
            zh="每次主动搭话前截一张屏并分析用户当前行为（默认：False）",
        ),
        "screenshot_provider": Description(
            en="Key in llm_configs pointing to a vision-capable model used to analyze the screenshot (e.g. 'zhipu_llm'). Leave empty to skip",
            zh="llm_configs 中支持视觉的模型键（如 'zhipu_llm'），用于分析截图。留空则不分析",
        ),
        "screenshot_max_side": Description(
            en="Longest side of the screenshot in pixels; smaller is faster (default: 1152)",
            zh="截图最长边像素数，越小越快（默认：1152）",
        ),
        "screenshot_analysis_prompt": Description(
            en="Instruction sent to the vision model to describe the screenshot",
            zh="发给视觉模型的截图分析指令",
        ),
    }


class AffinityConfig(I18nMixin, BaseModel):
    """好感度配置：长期累积的亲密值，用来调节角色的语气。"""

    enabled: bool = Field(True, alias="enabled")
    start_score: int = Field(20, alias="start_score")
    max_score: int = Field(100, alias="max_score")
    base_delta: int = Field(1, alias="base_delta")
    long_message_chars: int = Field(30, alias="long_message_chars")
    long_message_bonus: int = Field(1, alias="long_message_bonus")
    positive_bonus: int = Field(2, alias="positive_bonus")
    negative_penalty: int = Field(3, alias="negative_penalty")
    daily_decay: int = Field(1, alias="daily_decay")
    max_decay: int = Field(5, alias="max_decay")
    positive_keywords: List[str] = Field(
        default_factory=lambda: list(DEFAULT_POSITIVE_KEYWORDS),
        alias="positive_keywords",
    )
    negative_keywords: List[str] = Field(
        default_factory=lambda: list(DEFAULT_NEGATIVE_KEYWORDS),
        alias="negative_keywords",
    )
    # 档位行为包（bond_behavior）：把「档位 → 语气」扩展为「档位 → 行为」，
    # 影响称呼方式、主动话题池与摸头/戳身体的动作偏好
    behavior_packs: bool = Field(True, alias="behavior_packs")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable the affinity system (default: True)",
            zh="是否启用好感度系统（默认：True）",
        ),
        "start_score": Description(
            en="Affinity score for a brand new user (default: 20)",
            zh="新用户的初始好感度（默认：20）",
        ),
        "max_score": Description(
            en="Upper bound of the affinity score (default: 100)",
            zh="好感度上限（默认：100）",
        ),
        "base_delta": Description(
            en="Affinity gained per user message (default: 1)",
            zh="用户每发一条消息增加的好感度（默认：1）",
        ),
        "long_message_chars": Description(
            en="A message longer than this counts as an engaged chat (default: 30)",
            zh="超过多少字算作「用心聊天」（默认：30）",
        ),
        "long_message_bonus": Description(
            en="Extra affinity for an engaged chat (default: 1)",
            zh="用心聊天的额外好感度（默认：1）",
        ),
        "positive_bonus": Description(
            en="Affinity gained per positive keyword hit (default: 2)",
            zh="命中一个正面关键词增加的好感度（默认：2）",
        ),
        "negative_penalty": Description(
            en="Affinity lost per negative keyword hit (default: 3)",
            zh="命中一个负面关键词扣除的好感度（默认：3）",
        ),
        "daily_decay": Description(
            en="Affinity lost per day without any interaction (default: 1)",
            zh="每有一天没聊天扣除的好感度（默认：1）",
        ),
        "max_decay": Description(
            en="Maximum affinity lost at once by absence (default: 5)",
            zh="单次因长期不聊天最多扣除的好感度（默认：5）",
        ),
        "positive_keywords": Description(
            en="Keywords that raise the affinity", zh="会提升好感度的关键词"
        ),
        "negative_keywords": Description(
            en="Keywords that lower the affinity", zh="会降低好感度的关键词"
        ),
        "behavior_packs": Description(
            en="Enable one behavior pack per affinity tier: address style, proactive topic pool, tap reactions and Live2D motion bias (default: True)",
            zh="是否启用档位行为包：不同亲密度使用不同称呼、主动话题池、摸头反馈与动作偏好（默认：True）",
        ),
    }


class MemoryConfig(I18nMixin, BaseModel):
    """长期记忆：跨会话记录用户说过的事实 / 偏好 / 关系 / 待办，每轮自动召回注入提示。

    支持三种 backend：
    - ``keyword``：纯关键词 overlap（默认，零依赖，原始行为）
    - ``fts5``   ：SQLite FTS5 + BM25（依然零额外依赖；需要 FTS5 编译进 sqlite）
    - ``hybrid`` ：FTS5 + sentence-transformers + RRF 融合（需要 ``pip install sentence-transformers``）
    """

    enabled: bool = Field(True, alias="enabled")
    backend: Literal["keyword", "fts5", "hybrid"] = Field("keyword", alias="backend")
    max_facts: int = Field(200, alias="max_facts")
    recall_top_k: int = Field(8, alias="recall_top_k")
    auto_extract: bool = Field(True, alias="auto_extract")
    keep_recent_on_empty: bool = Field(True, alias="keep_recent_on_empty")
    prompt_max_chars: int = Field(1200, alias="prompt_max_chars")
    # RRF 融合常数；越大越偏向多通道共识，Cormack 2009 论文使用 60
    rrf_k0: int = Field(60, alias="rrf_k0")
    # sentence-transformers 模型名；只对 backend=hybrid 生效
    embedding_model: str = Field("all-MiniLM-L6-v2", alias="embedding_model")
    # 向量检索时最多给多少条事实算 embedding（避免冷启动全表扫）
    max_embed_facts: int = Field(500, alias="max_embed_facts")

    # ---- 遗忘曲线（memory_decay）：久未提起的事实自然淡出 ----
    #: 是否启用衰减；关掉后退回「权重单调递增」的旧行为
    decay_enabled: bool = Field(True, alias="decay_enabled")
    #: 从没被想起过的事实，每过这么久留存率减半
    decay_half_life_days: float = Field(30.0, alias="decay_half_life_days")
    #: 留存率下限（再久远也不会归零，只是压不过近期话题）
    decay_floor: float = Field(0.25, alias="decay_floor")
    #: 每次成功召回 = 复习一次，半衰期延长这么多倍
    consolidation_bonus: float = Field(0.5, alias="consolidation_bonus")
    #: 巩固倍数的上限（防止老记忆永生）
    max_consolidation_multiplier: float = Field(
        4.0, alias="max_consolidation_multiplier"
    )
    #: 有效权重低于此值 → 可被「梳理心阁」清掉（需 > decay_floor 才有意义）
    forget_threshold: float = Field(0.3, alias="forget_threshold")
    #: 至少静置这么多天才允许被清理
    forget_min_age_days: float = Field(30.0, alias="forget_min_age_days")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable the long-term memory system (default: True)",
            zh="是否启用长期记忆系统（默认：True）",
        ),
        "backend": Description(
            en="Retrieval backend: 'keyword' (zero-dep), 'fts5' (SQLite FTS5), 'hybrid' (FTS5 + embeddings + RRF). Default: 'keyword'",
            zh="检索后端：'keyword'（零依赖）/ 'fts5'（SQLite FTS5）/ 'hybrid'（FTS5 + 向量 + RRF 融合），默认 'keyword'",
        ),
        "max_facts": Description(
            en="Maximum number of facts stored per character (default: 200)",
            zh="每个角色最多保存多少条事实（默认：200）",
        ),
        "recall_top_k": Description(
            en="How many relevant facts to recall per turn and inject into the system prompt (default: 8)",
            zh="每轮召回并注入系统提示词的事实条数（默认：8）",
        ),
        "auto_extract": Description(
            en="Automatically extract facts (name, preferences, todos, relationships) from user messages (default: True)",
            zh="是否自动从用户消息里抽取事实（姓名 / 偏好 / 待办 / 关系）（默认：True）",
        ),
        "keep_recent_on_empty": Description(
            en="When no fact matches the query, still include the most recent facts so the AI never loses memory (default: True)",
            zh="当前输入未命中任何事实时，是否仍然把最近的事实回填给模型（默认：True）",
        ),
        "prompt_max_chars": Description(
            en="Max length of the long-term memory prompt fragment (default: 1200 chars)",
            zh="长期记忆提示词片段的最大字符数（默认：1200）",
        ),
        "rrf_k0": Description(
            en="RRF (Reciprocal Rank Fusion) constant k0; larger means more weight on consensus across channels. Default: 60",
            zh="RRF 融合常数 k0；越大越偏向多通道共识。默认 60（Cormack 2009）",
        ),
        "embedding_model": Description(
            en="sentence-transformers model name (only for backend='hybrid'). Default: 'all-MiniLM-L6-v2'",
            zh="sentence-transformers 模型名，仅对 backend='hybrid' 生效。默认 'all-MiniLM-L6-v2'",
        ),
        "max_embed_facts": Description(
            en="Maximum number of facts to embed (avoid full-table scan on cold start). Default: 500",
            zh="参与向量检索的事实数上限，避免对整个事实表全表算 embedding。默认 500",
        ),
        "decay_enabled": Description(
            en="Enable the Ebbinghaus-style decay curve so stale facts fade out (default: True)",
            zh="是否启用遗忘曲线，让久未提起的记忆自然淡出（默认：True）",
        ),
        "decay_half_life_days": Description(
            en="Half-life (in days) of a fact that is never recalled (default: 30)",
            zh="从未被想起过的事实，每过多少天留存率减半（默认：30）",
        ),
        "decay_floor": Description(
            en="Lower bound of retention; old facts fade but never disappear (default: 0.25)",
            zh="留存率下限，再久远的记忆也不会归零（默认：0.25）",
        ),
        "consolidation_bonus": Description(
            en="Every successful recall lengthens the half-life by this factor (default: 0.5)",
            zh="每次成功召回（= 复习一次）让半衰期延长的比例（默认：0.5）",
        ),
        "max_consolidation_multiplier": Description(
            en="Upper bound of the consolidation multiplier (default: 4.0)",
            zh="巩固倍数上限，避免老记忆永久占榜（默认：4.0）",
        ),
        "forget_threshold": Description(
            en="Facts whose effective weight drops below this may be pruned (must exceed decay_floor). Default: 0.3",
            zh="有效权重低于此值的记忆可被清理（必须大于 decay_floor 才有意义）。默认 0.3",
        ),
        "forget_min_age_days": Description(
            en="Minimum age (days) before a never-recalled fact can be pruned (default: 30)",
            zh="从未被召回的事实至少要静置多少天才允许清理（默认：30）",
        ),
    }


# --------------------------------------------------------------------------- #
# 桌面感知 (P0#1)
# --------------------------------------------------------------------------- #


class DesktopAwarenessConfig(I18nMixin, BaseModel):
    """桌面感知：读取前台窗口标题 + 鼠标位置九宫格，注入系统提示词。"""

    enabled: bool = Field(True, alias="enabled")
    poll_interval_seconds: float = Field(2.0, alias="poll_interval_seconds")
    cache_ttl_seconds: float = Field(1.5, alias="cache_ttl_seconds")
    max_title_chars: int = Field(120, alias="max_title_chars")
    # 屏蔽名单（前缀匹配，含子串即视为「不暴露」，空列表 = 不屏蔽）
    blocked_title_substrings: List[str] = Field(
        default_factory=lambda: ["1Password", "KeePass", "Bitwarden"],
        alias="blocked_title_substrings",
    )
    # 是否向 system prompt 注入「应用类别」映射（VSCode/浏览器/终端…）
    categorize_apps: bool = Field(True, alias="categorize_apps")
    prompt_max_chars: int = Field(400, alias="prompt_max_chars")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable desktop awareness injection (default: True)",
            zh="是否启用桌面感知并注入系统提示词（默认：True）",
        ),
        "poll_interval_seconds": Description(
            en="How often the background thread polls foreground window / cursor (default: 2.0s)",
            zh="后台线程多久轮询一次前台窗口与鼠标位置（默认：2.0 秒）",
        ),
        "cache_ttl_seconds": Description(
            en="How long the cached snapshot is reused inside a single async turn (default: 1.5s)",
            zh="同一次异步请求内缓存快照的有效期（默认：1.5 秒）",
        ),
        "max_title_chars": Description(
            en="Truncate window title to at most this many characters (default: 120)",
            zh="窗口标题截断长度（默认：120 字符）",
        ),
        "blocked_title_substrings": Description(
            en="Title substrings that should never leak into the prompt (e.g. password manager windows)",
            zh="包含这些子串的窗口标题会被屏蔽（例如密码管理器）",
        ),
        "categorize_apps": Description(
            en="Translate raw window titles to a high-level category (IDE / browser / terminal / media / other) before injection",
            zh="是否把原始窗口标题归纳成高层类别（IDE / 浏览器 / 终端 / 媒体 / 其他）后再注入",
        ),
        "prompt_max_chars": Description(
            en="Max length of the desktop context fragment (default: 400 chars)",
            zh="桌面感知提示词片段的最大字符数（默认：400）",
        ),
    }


# --------------------------------------------------------------------------- #
# 宠物情感反馈循环 (P0#2)
# --------------------------------------------------------------------------- #

DEFAULT_MOOD_PROMPTS: List[str] = [
    "你刚刚（{reason}），现在心情是 {mood}。请保持这份情绪自然地回复用户，不要复述或解释这条提示。",
]


class PetMoodConfig(I18nMixin, BaseModel):
    """宠物情感反馈循环：把对话状态/系统状态映射到「桌宠情绪」并广播给前端。"""

    enabled: bool = Field(True, alias="enabled")
    idle_decay_seconds: float = Field(45.0, alias="idle_decay_seconds")
    prompt_max_chars: int = Field(220, alias="prompt_max_chars")
    # 是否在 WS 广播时附带建议的 Live2D 表情，让前端自动调用
    broadcast_expression_hint: bool = Field(True, alias="broadcast_expression_hint")
    # 哪些事件应该触发 mood 广播（默认全开）
    enable_chat_start: bool = Field(True, alias="enable_chat_start")
    enable_chat_end: bool = Field(True, alias="enable_chat_end")
    enable_chat_error: bool = Field(True, alias="enable_chat_error")
    enable_user_idle: bool = Field(True, alias="enable_user_idle")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable the pet mood feedback loop (default: True)",
            zh="是否启用宠物情感反馈循环（默认：True）",
        ),
        "idle_decay_seconds": Description(
            en="After this many seconds of no user activity, mood decays to 'idle' (default: 45s)",
            zh="用户多久没互动后情绪回到「idle / 闲」（默认：45 秒）",
        ),
        "prompt_max_chars": Description(
            en="Max length of the mood snippet injected into the system prompt (default: 220 chars)",
            zh="注入系统提示词的「当前心情」片段最大字符数（默认：220）",
        ),
        "broadcast_expression_hint": Description(
            en="Attach a suggested Live2D expression tag to every mood broadcast (default: True)",
            zh="每次情绪广播时附带建议的 Live2D 表情（默认：True）",
        ),
        "enable_chat_start": Description(
            en="Switch mood to 'curious' when a chat turn starts (default: True)",
            zh="对话开始时切换到「curious」（默认：True）",
        ),
        "enable_chat_end": Description(
            en="Switch mood to 'happy' when a chat turn completes (default: True)",
            zh="对话顺利完成时切换到「happy」（默认：True）",
        ),
        "enable_chat_error": Description(
            en="Switch mood to 'concerned' when a chat turn errors out (default: True)",
            zh="对话出错时切换到「concerned」（默认：True）",
        ),
        "enable_user_idle": Description(
            en="Decay mood to 'idle' after long silence (default: True)",
            zh="用户长时间静默后把情绪退回到「idle」（默认：True）",
        ),
    }


# --------------------------------------------------------------------------- #
# XP 养成系统 (P1#7)
# --------------------------------------------------------------------------- #

DEFAULT_XP_ACHIEVEMENTS: List[str] = [
    "first_tap",  # 第一次摸头
    "first_chat",  # 第一次和桌宠说话
    "first_reminder",  # 第一次设提醒
    "streak_7",  # 连续 7 天互动
    "level_5",  # 等级达到 5
    "level_10",  # 等级达到 10
]


class XPSystemConfig(I18nMixin, BaseModel):
    """XP / 等级 / 成就养成系统，给「留存」提供可见的成长曲线。"""

    enabled: bool = Field(True, alias="enabled")
    base_xp_per_message: int = Field(2, alias="base_xp_per_message")
    long_message_chars: int = Field(30, alias="long_message_chars")
    long_message_bonus: int = Field(2, alias="long_message_bonus")
    positive_keyword_bonus: int = Field(3, alias="positive_keyword_bonus")
    tap_pet_xp: int = Field(1, alias="tap_pet_xp")
    complete_reminder_xp: int = Field(5, alias="complete_reminder_xp")
    focus_minute_xp: int = Field(1, alias="focus_minute_xp")
    # 非线性升级曲线：xp_for_next_level(level) = level_curve_base + level * level_curve_step
    level_curve_base: int = Field(20, alias="level_curve_base")
    level_curve_step: int = Field(10, alias="level_curve_step")
    max_level: int = Field(50, alias="max_level")
    daily_decay: int = Field(0, alias="daily_decay")
    max_decay: int = Field(5, alias="max_decay")
    positive_keywords: List[str] = Field(
        default_factory=lambda: [
            "谢谢",
            "谢谢你",
            "喜欢你",
            "爱你",
            "辛苦了",
            "好可爱",
            "真棒",
            "厉害",
            "陪你",
            "抱抱",
            "乖",
        ],
        alias="positive_keywords",
    )
    achievement_keys: List[str] = Field(
        default_factory=lambda: list(DEFAULT_XP_ACHIEVEMENTS),
        alias="achievement_keys",
    )
    # 升级时广播给前端，让前端决定是否触发专属动作 / 粒子
    broadcast_level_up: bool = Field(True, alias="broadcast_level_up")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable the XP / level / achievement system (default: True)",
            zh="是否启用 XP / 等级 / 成就系统（默认：True）",
        ),
        "base_xp_per_message": Description(
            en="XP gained per user message (default: 2)",
            zh="用户每发一条消息获得的 XP（默认：2）",
        ),
        "long_message_chars": Description(
            en="A message longer than this counts as an engaged chat (default: 30 chars)",
            zh="超过多少字算作「用心聊天」并触发奖励 XP（默认：30）",
        ),
        "long_message_bonus": Description(
            en="Bonus XP for an engaged chat (default: 2)",
            zh="用心聊天的额外 XP（默认：2）",
        ),
        "positive_keyword_bonus": Description(
            en="XP gained per positive keyword hit (default: 3)",
            zh="命中一个正面关键词获得的 XP（默认：3）",
        ),
        "tap_pet_xp": Description(
            en="XP gained per 'tap pet' gesture from the frontend (default: 1)",
            zh="前端「摸头 / 喂食」每次获得的 XP（默认：1）",
        ),
        "complete_reminder_xp": Description(
            en="XP gained when the user marks a reminder as done (default: 5)",
            zh="用户标记完成提醒时获得的 XP（默认：5）",
        ),
        "focus_minute_xp": Description(
            en="XP gained per minute of focused work (default: 1)",
            zh="专心工作每分钟获得的 XP（默认：1）",
        ),
        "level_curve_base": Description(
            en="Level curve: xp_for_next_level(level) = base + level * step (default: 20)",
            zh="等级曲线基数：升级所需 XP = base + level * step（默认：20）",
        ),
        "level_curve_step": Description(
            en="Level curve step: xp_for_next_level(level) = base + level * step (default: 10)",
            zh="等级曲线步长：升级所需 XP = base + level * step（默认：10）",
        ),
        "max_level": Description(
            en="Maximum level cap (default: 50)",
            zh="等级上限（默认：50）",
        ),
        "daily_decay": Description(
            en="XP lost per day without any interaction (default: 0)",
            zh="每天不互动扣除的 XP（默认：0，不扣）",
        ),
        "max_decay": Description(
            en="Maximum XP lost at once by absence (default: 5)",
            zh="单次因长期不互动最多扣除的 XP（默认：5）",
        ),
        "positive_keywords": Description(
            en="Keywords that grant bonus XP",
            zh="命中后能奖励 XP 的正面关键词",
        ),
        "achievement_keys": Description(
            en="List of achievement identifiers to track",
            zh="需要追踪的成就标识列表",
        ),
        "broadcast_level_up": Description(
            en="Broadcast a WS event when the pet levels up so the frontend can react (default: True)",
            zh="桌宠升级时广播 WS 事件给前端（默认：True）",
        ),
    }


# --------------------------------------------------------------------------- #
# 自然语言提醒 (P0#3)
# --------------------------------------------------------------------------- #


class ReminderConfig(I18nMixin, BaseModel):
    """自然语言提醒：解析用户口语 → 定时 / 周期提醒，并按时触发对话。"""

    enabled: bool = Field(True, alias="enabled")
    scheduler_tick_seconds: float = Field(5.0, alias="scheduler_tick_seconds")
    max_reminders_per_user: int = Field(20, alias="max_reminders_per_user")
    # 当提醒被触发时，prompt 中最多承载多少字历史提醒
    prompt_max_chars: int = Field(300, alias="prompt_max_chars")
    # 自然语言解析的最大窗口（如「30 秒后」也需要支持）
    min_interval_seconds: int = Field(5, alias="min_interval_seconds")
    max_interval_days: int = Field(365, alias="max_interval_days")
    # 当 reminder 触发时，是否向 LLM 提供「提醒触发」专用 prompt 模板
    fire_prompt_template: str = Field(
        "用户之前设置的提醒到时间了：{content}。请你用一句话自然地提醒用户，"
        "不要复述这条指令本身，也不要逐字念出提醒内容。",
        alias="fire_prompt_template",
    )
    # 是否允许周期性提醒（cron 风格）
    allow_recurring: bool = Field(True, alias="allow_recurring")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable the natural-language reminder system (default: True)",
            zh="是否启用自然语言提醒系统（默认：True）",
        ),
        "scheduler_tick_seconds": Description(
            en="How often the scheduler scans for due reminders (default: 5s)",
            zh="调度器多久扫一次到期提醒（默认：5 秒）",
        ),
        "max_reminders_per_user": Description(
            en="Maximum number of reminders per user (default: 20)",
            zh="每个用户最多保存多少条提醒（默认：20）",
        ),
        "prompt_max_chars": Description(
            en="Max length of the reminder list snippet injected into the system prompt (default: 300 chars)",
            zh="注入系统提示词的「待办提醒」片段最大字符数（默认：300）",
        ),
        "min_interval_seconds": Description(
            en="Minimum allowed reminder delay in seconds (default: 5)",
            zh="允许的最小提醒间隔（默认：5 秒）",
        ),
        "max_interval_days": Description(
            en="Maximum allowed reminder delay in days (default: 365)",
            zh="允许的最大提醒间隔（默认：365 天）",
        ),
        "fire_prompt_template": Description(
            en="Prompt template sent to the LLM when a reminder fires",
            zh="提醒触发时送给 LLM 的指令模板",
        ),
        "allow_recurring": Description(
            en="Allow recurring (daily / weekly) reminders (default: True)",
            zh="是否支持周期性提醒（默认：True）",
        ),
    }


# --------------------------------------------------------------------------- #
# 自进化人格闭环
# --------------------------------------------------------------------------- #


class PersonalityLoopConfig(I18nMixin, BaseModel):
    """自进化人格闭环：把 XP ↔ 好感度 ↔ 情绪 ↔ 长期记忆 串成一个反馈环。"""

    enabled: bool = Field(True, alias="enabled")
    # 把升级 / 档位跃迁事件转成 mood nudge（EXCITED）
    nudge_mood_on_level_up: bool = Field(True, alias="nudge_mood_on_level_up")
    nudge_mood_on_affinity_tier: bool = Field(True, alias="nudge_mood_on_affinity_tier")
    # 主动搭话 prompt 评分开关：关了就退回随机选择
    proactive_prompt_scoring: bool = Field(True, alias="proactive_prompt_scoring")
    # 升级后多久仍然偏爱「庆祝 / 激励」类 prompt（分钟）
    prefer_excited_after_milestone_minutes: int = Field(
        15, alias="prefer_excited_after_milestone_minutes"
    )

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "enabled": Description(
            en="Enable the self-evolving personality loop (default: True)",
            zh="是否启用自进化人格闭环（默认：True）",
        ),
        "nudge_mood_on_level_up": Description(
            en="On level-up / achievement unlock, nudge pet mood to EXCITED (default: True)",
            zh="升级 / 解锁成就时把桌宠情绪推到 EXCITED（默认：True）",
        ),
        "nudge_mood_on_affinity_tier": Description(
            en="On affinity tier upgrade, nudge pet mood to EXCITED (default: True)",
            zh="好感度档位跃迁时把桌宠情绪推到 EXCITED（默认：True）",
        ),
        "proactive_prompt_scoring": Description(
            en="Score proactive prompts against the personality snapshot (default: True). Disable to fall back to random.choice",
            zh="用偏好快照给候选主动搭话 prompt 打分（默认：True）；关闭后回到随机选",
        ),
        "prefer_excited_after_milestone_minutes": Description(
            en="For this many minutes after a level-up, prefer excited/candid prompts",
            zh="升级后多少分钟内仍偏爱「庆祝 / 激励」类 prompt（默认：15 分钟）",
        ),
    }
