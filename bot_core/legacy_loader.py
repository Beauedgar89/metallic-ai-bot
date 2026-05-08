import importlib.util
import os
import types

_LEGACY_MODULE = None


def load_legacy_module(base_dir: str, module_filename: str) -> types.ModuleType:
    global _LEGACY_MODULE
    if _LEGACY_MODULE is not None:
        return _LEGACY_MODULE

    module_path = os.path.join(base_dir, module_filename)
    if not os.path.exists(module_path):
        raise FileNotFoundError(f"Legacy module not found: {module_path}")

    spec = importlib.util.spec_from_file_location("bot_legacy_impl", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module spec for {module_path}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _LEGACY_MODULE = module
    return module
