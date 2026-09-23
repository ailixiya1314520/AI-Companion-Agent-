# config_manager/main.py
from typing import ClassVar, Dict

from pydantic import BaseModel, Field

from .character import CharacterConfig
<<<<<<< HEAD:src/lingxi_pet/config_manager/main.py
from .i18n import Description, I18nMixin
from .system import SystemConfig
=======
from .live import LiveConfig
from .i18n import I18nMixin, Description
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5:src/open_llm_vtuber/config_manager/main.py


class Config(I18nMixin, BaseModel):
    """
    Main configuration for the application.
    """

    system_config: SystemConfig = Field(default=None, alias="system_config")
    character_config: CharacterConfig = Field(..., alias="character_config")
    live_config: LiveConfig = Field(default=LiveConfig(), alias="live_config")

    DESCRIPTIONS: ClassVar[Dict[str, Description]] = {
        "system_config": Description(
            en="System configuration settings", zh="系统配置设置"
        ),
        "character_config": Description(
            en="Character configuration settings", zh="角色配置设置"
        ),
        "live_config": Description(
            en="Live streaming platform integration settings", zh="直播平台集成设置"
        ),
    }
