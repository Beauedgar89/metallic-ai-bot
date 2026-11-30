import importlib.util
import os
import sys
import types

_LEGACY_MODULES = {}


def load_legacy_module(base_dir: str, module_filename: str) -> types.ModuleType:
    module_path = os.path.join(base_dir, module_filename)
    if not os.path.exists(module_path):
        raise FileNotFoundError(f"Legacy module not found: {module_path}")

    module_path = os.path.abspath(module_path)
    cached = _LEGACY_MODULES.get(module_path)
    if cached is not None:
        return cached

    module_name = f"bot_legacy_impl_{len(_LEGACY_MODULES)}"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module spec for {module_path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise

    _LEGACY_MODULES[module_path] = module
    return module
