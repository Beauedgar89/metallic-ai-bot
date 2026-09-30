"""
mcal/sandbox.py
================
Sandboxed code execution for LLM-generated Python.

Blocks dangerous operations via static pattern scanning
before any code is executed.
"""

import re
import logging

logger = logging.getLogger("app.core.sandbox")

# ── Safe builtins whitelist ───────────────────────────────────────────────
_SAFE_BUILTINS = {
    "abs": abs, "all": all, "any": any, "bool": bool,
    "dict": dict, "enumerate": enumerate, "filter": filter,
    "float": float, "format": format, "frozenset": frozenset,
    "hasattr": hasattr, "int": int, "isinstance": isinstance,
    "len": len, "list": list, "map": map, "max": max,
    "min": min, "range": range, "reversed": reversed,
    "round": round, "set": set, "slice": slice, "sorted": sorted,
    "str": str, "sum": sum, "tuple": tuple, "type": type,
    "zip": zip, "True": True, "False": False, "None": None,
}

# ── Blocked patterns ──────────────────────────────────────────────────────
_BLOCKED = re.compile(
    r"\b("
    r"import\s|from\s\w+\s+import|__import__|"
    r"exec\s*\(|eval\s*\(|compile\s*\(|"
    r"open\s*\(|"
    r"os\.|sys\.|subprocess\.|shutil\.|pathlib\.|"
    r"globals\s*\(|locals\s*\(|"
    r"getattr\s*\(|setattr\s*\(|delattr\s*\(|"
    r"__builtins__|__class__|__subclasses__|__bases__|"
    r"breakpoint\s*\(|"
    r"requests\.|urllib\.|http\.|socket\.|"
    r"pickle\.|shelve\.|"
    r"rmtree|unlink|remove\s*\("
    r")\b",
    re.IGNORECASE,
)


def sandbox_exec(code: str, extra_vars: dict = None) -> dict:
    """
    Execute code in a restricted environment.
    Returns the local namespace dict.
    Raises RuntimeError if blocked patterns are detected.
    Raises any exception the code itself throws.
    """
    if _BLOCKED.search(code):
        matches = _BLOCKED.findall(code)
        logger.warning("Blocked code patterns: %s", matches)
        raise RuntimeError(
            f"Generated code contains blocked operations: "
            f"{', '.join(matches)}. Please rephrase your question."
        )

    restricted_globals = {"__builtins__": _SAFE_BUILTINS}
    if extra_vars:
        restricted_globals.update(extra_vars)

    local_ns = {}
    try:
        exec(code, restricted_globals, local_ns)
    except Exception as e:
        logger.error("Sandbox exec error: %s\nCode:\n%s", e, code[:1000])
        raise

    return local_ns