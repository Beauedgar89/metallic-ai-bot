import os

from .config import BotConfig
from .legacy_loader import load_legacy_module


def create_bot_app(config: BotConfig | None = None):
    cfg = config or BotConfig()
    base_dir = os.path.dirname(os.path.dirname(__file__))
    core = load_legacy_module(base_dir, cfg.app_module_filename)

    # Optional metadata override if the module exposes BOT_NAME.
    if hasattr(core, "BOT_NAME"):
        setattr(core, "BOT_NAME", cfg.bot_name)

    app = getattr(core, "app", None)
    server = getattr(core, "server", None)
    if app is None or server is None:
        raise RuntimeError(
            f"Bot module {cfg.app_module_filename!r} did not expose app/server"
        )

    return app, server
