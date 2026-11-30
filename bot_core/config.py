from dataclasses import dataclass


@dataclass
class BotConfig:
    app_module_filename: str = "bot_core/app_module.py"
    bot_name: str = "MCal AI Assistant"
