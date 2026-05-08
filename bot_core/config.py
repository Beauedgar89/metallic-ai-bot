from dataclasses import dataclass


@dataclass
class BotConfig:
    app_module_filename: str = "bot_core.app_module"
    bot_name: str = "MCal CQ AI Bot"
