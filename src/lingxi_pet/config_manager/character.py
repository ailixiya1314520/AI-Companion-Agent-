# config_manager/character.py
from typing import ClassVar, Dict

from pydantic import Field, field_validator, model_validator

from .agent import AgentConfig
from .asr import ASRConfig
from .companion import (
    AffinityConfig,
    DesktopAwarenessConfig,
    MemoryConfig,
    PersonalityLoopConfig,
    PetMoodConfig,
    ProactiveConfig,
    ReminderConfig,
    XPSystemConfig,
)
from .i18n import Description, I18nMixin
from .tts import TTSConfig
from .tts_preprocessor import TTSPreprocessorConfig
from .vad import VADConfig


class CharacterConfig(I18nMixin):
    """Character configuration settings."""

    persona_name: str = Field(..., alias="persona_name")
    persona_id: str = Field(..., alias="persona_id")
    live2d_model_name: str = Field(..., alias="live2d_model_name")
    character_name: str = Field(default="", alias="character_name")
    human_name: str = Field(default="Human", alias="human_name")
    avatar: str = Field(default="", alias="avatar")
    persona_prompt: str = Field(..., alias="persona_prompt")
    agent_config: AgentConfig = Field(..., alias="agent_config")
    asr_config: ASRConfig = Field(..., alias="asr_config")
    tts_config: TTSConfig = Field(..., alias="tts_config")
    vad_config: VADConfig = Field(..., alias="vad_config")
    tts_preprocessor_config: TTSPreprocessorConfig = Field(
        ..., alias="tts_preprocessor_config"
    )
    # 陪伴功能：空闲主动搭话 + 好感度 + 长期记忆
    # 老版本 conf.yaml 没有这些项时自动用默认值
    proactive_config: ProactiveConfig = Field(
        default_factory=ProactiveConfig, alias="proactive_config"
    )
    affinity_config: AffinityConfig = Field(
        default_factory=AffinityConfig, alias="affinity_config"
    )
    memory_config: MemoryConfig = Field(
        default_factory=MemoryConfig, alias="memory_config"
    )
    # 桌宠增强 (2026-09)：桌面感知 / 情感反馈 / XP 养成 / 自然语言提醒
    desktop_awareness_config: DesktopAwarenessConfig = Field(
        default_factory=DesktopAwarenessConfig, alias="desktop_awareness_config"
    )
    pet_mood_config: PetMoodConfig = Field(
        default_factory=PetMoodConfig, alias="pet_mood_config"
    )
    xp_config: XPSystemConfig = Field(default_factory=XPSystemConfig, alias="xp_config")
    reminder_config: ReminderConfig = Field(
        default_factory=ReminderConfig, alias="reminder_config"
    )
    # 自进化人格闭环（XP ↔ 好感度 ↔ 情绪 ↔ 长期记忆 联动）
    personality_loop_config: PersonalityLoopConfig = Field(
        default_factory=PersonalityLoopConfig, alias="personality_loop_config"
    )

    #: v1.1.x 及更早版本的 conf.yaml 字段名 → 现行字段名。
    #: 键名升级过一次（conf_uid → persona_id 等），这里保证老配置文件仍能直接加载。
    LEGACY_KEYS: ClassVar[Dict[str, str]] = {
        "conf_uid": "persona_id",
        "conf_name": "persona_name",
        "long_term_memory_config": "memory_config",
    }

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_keys(cls, data):
        """兼容老版本角色配置：老键名自动映射到新键名（不覆盖已存在的新键）。"""
        if not isinstance(data, dict):
            return data
        for old, new in cls.LEGACY_KEYS.items():
            if old in data and new not in data:
                data[new] = data.pop(old)
        return data

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "persona_name": Description(
            en="Name of the character configuration", zh="角色配置名称"
        ),
        "persona_id": Description(
            en="Unique identifier for the character configuration",
            zh="角色配置唯一标识符",
        ),
        "live2d_model_name": Description(
            en="Name of the Live2D model to use", zh="使用的Live2D模型名称"
        ),
        "character_name": Description(
            en="Name of the AI character in conversation", zh="对话中AI角色的名字"
        ),
        "persona_prompt": Description(
            en="Persona prompt. The persona of your character.", zh="角色人设提示词"
        ),
        "agent_config": Description(
            en="Configuration for the conversation agent", zh="对话代理配置"
        ),
        "asr_config": Description(
            en="Configuration for Automatic Speech Recognition", zh="语音识别配置"
        ),
        "tts_config": Description(
            en="Configuration for Text-to-Speech", zh="语音合成配置"
        ),
        "vad_config": Description(
            en="Configuration for Voice Activity Detection", zh="语音活动检测配置"
        ),
        "tts_preprocessor_config": Description(
            en="Configuration for Text-to-Speech Preprocessor",
            zh="语音合成预处理器配置",
        ),
        "human_name": Description(
            en="Name of the human user in conversation", zh="对话中人类用户的名字"
        ),
        "avatar": Description(
            en="Avatar image path for the character", zh="角色头像图片路径"
        ),
        "proactive_config": Description(
            en="Settings for proactive (idle) conversations",
            zh="空闲主动搭话配置",
        ),
        "affinity_config": Description(
            en="Settings for the affinity / favorability system",
            zh="好感度系统配置",
        ),
        "memory_config": Description(
            en="Settings for the cross-session long-term memory",
            zh="跨会话长期记忆配置",
        ),
        "desktop_awareness_config": Description(
            en="Settings for desktop awareness (foreground window, cursor region)",
            zh="桌面感知配置（前台窗口、鼠标位置）",
        ),
        "pet_mood_config": Description(
            en="Settings for the pet mood feedback loop",
            zh="宠物情感反馈循环配置",
        ),
        "xp_config": Description(
            en="Settings for the XP / level / achievement growth loop",
            zh="XP / 等级 / 成就养成配置",
        ),
        "reminder_config": Description(
            en="Settings for the natural-language reminder system",
            zh="自然语言提醒系统配置",
        ),
    }

    @field_validator("persona_prompt")
    def check_default_persona_prompt(cls, v):
        if not v:
            raise ValueError(
                "Persona_prompt cannot be empty. Please provide a persona prompt."
            )
        return v

    @field_validator("character_name")
    def set_default_character_name(cls, v, values):
        if not v and "persona_name" in values:
            return values["persona_name"]
        return v
