from .config import BotConfig
from . import app_module


def create_bot_app(config: BotConfig | None = None):
    cfg = config or BotConfig()
    core = app_module

    # Optional metadata override if the module exposes BOT_NAME.
    if hasattr(core, "BOT_NAME"):
        setattr(core, "BOT_NAME", cfg.bot_name)

    app = getattr(core, "app", None)
    server = getattr(core, "server", None)
    if app is None or server is None:
        raise RuntimeError("bot_core.app_module did not expose app/server")

    return app, server
