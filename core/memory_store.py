"""
core/memory_store.py
====================
Generic persistent bot memory backed by a local JSON file.

Stores two types of entries:
  - user_note : facts the user asked the bot to remember
  - doc       : document index entries (written by doc_store)

Reusable for any local bot project — no project-specific logic here.
"""

import json
import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("app.core.memory_store")

# ── Default paths — override by passing memory_path to each function ──────
_DEFAULT_MEMORY_DIR  = Path(__file__).parent.parent / "data"
_DEFAULT_MEMORY_FILE = _DEFAULT_MEMORY_DIR / "bot_memory.json"
_DEFAULT_CHAT_FILE   = _DEFAULT_MEMORY_DIR / "chat_history.json"
_DEFAULT_BACKUP_DIR  = _DEFAULT_MEMORY_DIR / "bot_memory_backup"
_MAX_BACKUPS         = 20

# ── In-process cache — avoids re-reading the file on every call ───────────
_cache: list | None = None
_chat_cache: list | None = None


def _memory_path() -> Path:
    _DEFAULT_MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    return _DEFAULT_MEMORY_FILE


def _chat_path() -> Path:
    _DEFAULT_MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    return _DEFAULT_CHAT_FILE


def load_memory() -> list:
    """
    Load all memory entries from disk.
    Returns an empty list if no file exists yet.
    Uses an in-process cache so repeated calls don't hit disk.
    """
    global _cache
    if _cache is not None:
        return _cache

    path = _memory_path()
    try:
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                _cache = json.load(f)
            logger.info("Memory loaded: %d entries", len(_cache))
        else:
            logger.info("No memory file found — starting fresh")
            _cache = []
    except Exception as e:
        logger.warning("Could not load memory: %s", e)
        _cache = []

    return _cache


def save_memory(entries: list) -> bool:
    """
    Save the full entries list to disk and update the cache.
    Also writes a timestamped backup, pruning old ones.
    Returns True on success, False on failure.
    """
    global _cache
    try:
        path    = _memory_path()
        payload = json.dumps(entries, indent=2, ensure_ascii=False).encode("utf-8")

        with open(path, "wb") as f:
            f.write(payload)

        _cache = entries
        logger.info("Memory saved: %d entries", len(entries))
        _backup_memory(payload)
        return True

    except Exception as e:
        logger.error("Could not save memory: %s", e)
        return False


def _backup_memory(payload: bytes) -> None:
    """Write a timestamped backup and prune old ones. Non-fatal if it fails."""
    try:
        backup_dir = _DEFAULT_BACKUP_DIR
        backup_dir.mkdir(parents=True, exist_ok=True)

        timestamp   = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = backup_dir / f"bot_memory_{timestamp}.json"

        with open(backup_file, "wb") as f:
            f.write(payload)
        logger.info("Memory backup written: %s", backup_file.name)

        # Prune — keep only the most recent _MAX_BACKUPS files
        existing = sorted(backup_dir.glob("bot_memory_*.json"), reverse=True)
        for old_file in existing[_MAX_BACKUPS:]:
            try:
                old_file.unlink()
                logger.info("Old backup pruned: %s", old_file.name)
            except Exception as del_err:
                logger.warning("Could not prune backup %s: %s", old_file.name, del_err)

    except Exception as e:
        logger.warning("Memory backup failed (non-fatal): %s", e)


def invalidate_cache() -> None:
    """
    Force the next load_memory() call to re-read from disk.
    Call this on session init to ensure fresh state.
    """
    global _cache, _chat_cache
    _cache = None
    _chat_cache = None
    logger.info("Memory cache invalidated")


def load_chat_history() -> list:
    """
    Load persisted chat history from disk.
    Returns [] when no history exists.
    """
    global _chat_cache
    if _chat_cache is not None:
        return _chat_cache

    path = _chat_path()
    try:
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                _chat_cache = data
            else:
                logger.warning("Chat history format invalid; resetting to empty list")
                _chat_cache = []
        else:
            _chat_cache = []
        logger.info("Chat history loaded: %d messages", len(_chat_cache))
    except Exception as e:
        logger.warning("Could not load chat history: %s", e)
        _chat_cache = []

    return _chat_cache


def save_chat_history(messages: list) -> bool:
    """
    Persist the complete chat history list.
    Expects items like: {"role": "user|assistant", "content": "..."}.
    """
    global _chat_cache
    try:
        normalized = []
        for msg in messages or []:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role", "")).strip().lower()
            content = str(msg.get("content", "")).strip()
            if role not in {"user", "assistant"} or not content:
                continue
            normalized.append({"role": role, "content": content})

        path = _chat_path()
        payload = json.dumps(normalized, indent=2, ensure_ascii=False).encode("utf-8")
        with open(path, "wb") as f:
            f.write(payload)

        _chat_cache = normalized
        logger.info("Chat history saved: %d messages", len(normalized))
        return True
    except Exception as e:
        logger.error("Could not save chat history: %s", e)
        return False


def get_user_notes() -> list:
    """Return only user_note entries (excludes doc entries)."""
    return [
        e for e in load_memory()
        if e.get("type", "user_note") == "user_note"
    ]


def build_memory_context_str() -> str:
    """
    Build the memory block injected into every LLM prompt.
    Only includes user_note entries — doc entries stay out of prompts.
    """
    notes = get_user_notes()
    if not notes:
        return ""

    lines = ["PERSISTENT BOT MEMORY (facts the user has asked you to remember):"]
    for e in notes:
        lines.append(f"- [{e.get('timestamp', '?')}] {e['content']}")
    return "\n".join(lines)


def add_note(content: str) -> dict:
    """
    Add a new user_note entry and save.
    Returns the new entry dict.
    """
    entries = load_memory()
    entry = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "type":      "user_note",
        "content":   content.strip(),
    }
    entries.append(entry)
    save_memory(entries)
    return entry


def delete_notes_matching(match_str: str) -> int:
    """
    Remove all user_note entries whose content contains match_str.
    Returns the number of entries removed.
    """
    entries  = load_memory()
    before   = len(entries)
    entries  = [
        e for e in entries
        if not (
            e.get("type", "user_note") == "user_note"
            and match_str.lower() in e["content"].lower()
        )
    ]
    removed = before - len(entries)
    if removed > 0:
        save_memory(entries)
    return removed


def clear_user_notes() -> int:
    """
    Remove ALL user_note entries (preserves doc entries).
    Returns count of removed entries.
    """
    entries  = load_memory()
    kept     = [e for e in entries if e.get("type") == "doc"]
    removed  = len(entries) - len(kept)
    save_memory(kept)
    return removed