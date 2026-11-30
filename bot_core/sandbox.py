import re


SAFE_BUILTINS = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "format": format,
    "frozenset": frozenset,
    "hasattr": hasattr,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "range": range,
    "reversed": reversed,
    "round": round,
    "set": set,
    "slice": slice,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "type": type,
    "zip": zip,
    "True": True,
    "False": False,
    "None": None,
}

BLOCKED_PATTERNS = re.compile(
    r"\b("
    r"import\s|from\s\w+\s+import|"
    r"__import__|"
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


def execute(code, extra_vars=None, logger=None):
    """Run generated code with restricted builtins and return its local namespace."""
    if BLOCKED_PATTERNS.search(code):
        matches = BLOCKED_PATTERNS.findall(code)
        if logger is not None:
            logger.warning("Blocked code patterns detected: %s", matches)
        raise RuntimeError(
            f"Generated code contains blocked operations: {', '.join(matches)}. "
            "Please rephrase your question."
        )

    restricted_globals = {"__builtins__": SAFE_BUILTINS}
    if extra_vars:
        restricted_globals.update(extra_vars)

    local_ns = {}
    try:
        exec(code, restricted_globals, local_ns)
    except Exception as error:
        if logger is not None:
            logger.error("Sandbox exec error: %s\nCode:\n%s", error, code[:1000])
        raise
    return local_ns
