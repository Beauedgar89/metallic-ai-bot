"""
mcal/dispatchers/memory_dispatch.py
=====================================
Handles MEMORY_WRITE bucket — save, recall, and delete
persistent bot memory notes.
"""

import json
import logging
from datetime import datetime

from core.llm_client import llm_complete
from core.memory_store import (
    load_memory, save_memory, add_note,
    delete_notes_matching, clear_user_notes, get_user_notes,
)
from mcal.bot_context import build_prompt, format_memory

logger = logging.getLogger(__name__)


def dispatch_memory_write(user_input: str, memory: list) -> tuple:
    """
    Handle memory save/recall/delete requests.
    Returns (None, response_text).
    """
    entries     = load_memory()
    history_str = format_memory(memory)

    user_notes = [
        e for e in entries
        if e.get("type", "user_note") == "user_note"
    ]

    action_prompt = (
        f"You are the memory manager for the Metallic AI Assistant.\n"
        f"The user said: \"{user_input}\"\n\n"
        f"CONVERSATION HISTORY:\n{history_str}\n\n"
        f"Current memory entries (user notes only):\n"
        f"{json.dumps(user_notes, indent=2)}\n\n"
        "Determine what the user wants:\n"
        "1. ADD    - save a new fact\n"
        "2. LIST   - show all memory entries\n"
        "3. DELETE - remove a specific entry\n"
        "4. CLEAR  - wipe ALL memory entries\n\n"
        "CRITICAL RULES:\n"
        "- 'forget that', 'remove that', 'delete that' → DELETE.\n"
        "  Look at conversation history to find what 'that' refers to.\n"
        "- CLEAR is ONLY for 'clear all memory', 'forget everything', 'wipe memory'.\n"
        "- 'forget that' after saving a note → DELETE that specific note.\n\n"
        "Return ONLY valid JSON — no markdown, no backticks:\n"
        "{\n"
        '  "action": "ADD" | "LIST" | "DELETE" | "CLEAR",\n'
        '  "content": "the fact to save (ADD only, else null)",\n'
        '  "delete_match": "substring to match for deletion (DELETE only, else null)"\n'
        "}"
    )

    try:
        raw    = llm_complete(action_prompt, purpose="memory_action_parse")
        raw    = raw.strip().replace("```json", "").replace("```", "").strip()
        parsed = json.loads(raw)
    except Exception as e:
        logger.error("Memory action parse failed: %s", e)
        return None, (
            "I couldn't figure out what memory action you wanted. "
            "Try: \"Remember that...\" or \"What's in memory?\""
        )

    action = parsed.get("action", "").upper()

    # ── LIST ─────────────────────────────────────────────────────────────
    if action == "LIST":
        if not user_notes:
            return None, "I don't have any notes saved to memory yet."

        notes_str = "\n".join([
            f"- [{e.get('timestamp', '?')}] {e['content']}"
            for e in user_notes
        ])
        answer_prompt = build_prompt(
            f"The user asked: {user_input}\n\n"
            f"Saved memory notes:\n{notes_str}\n\n"
            "If the user asked a specific question, answer it directly from "
            "the notes. If they asked to see all notes, list them cleanly. "
            "Do not mention timestamps unless relevant."
        )
        try:
            return None, llm_complete(answer_prompt, purpose="general")
        except Exception:
            lines = ["Here's what I have saved:\n"]
            for i, note in enumerate(user_notes, 1):
                lines.append(f"**{i}.** {note['content']}")
            return None, "\n".join(lines)

    # ── CLEAR ─────────────────────────────────────────────────────────────
    elif action == "CLEAR":
        explicit = [
            "clear all", "forget everything", "wipe memory",
            "delete all", "erase all", "reset memory"
        ]
        if not any(p in user_input.lower() for p in explicit):
            return None, (
                "Did you want me to forget everything, or just a specific note? "
                "Say **\"clear all memory\"** to wipe everything, or tell me "
                "specifically what to forget."
            )
        removed = clear_user_notes()
        return None, f"Memory cleared — {removed} notes removed."

    # ── DELETE ────────────────────────────────────────────────────────────
    elif action == "DELETE":
        match_str = parsed.get("delete_match") or ""
        if not match_str:
            return None, (
                "I couldn't tell what you wanted me to forget. "
                "Try: \"Forget that [specific thing].\""
            )
        removed = delete_notes_matching(match_str)
        if removed == 0:
            return None, f"I couldn't find a memory entry matching \"{match_str}\"."
        entries = load_memory()
        return None, f"Removed {removed} memory entry. {len(entries)} remaining."

    # ── ADD ───────────────────────────────────────────────────────────────
    elif action == "ADD":
        content = (parsed.get("content") or "").strip()
        if not content:
            return None, (
                "I couldn't extract what you wanted me to remember. "
                "Try: \"Remember that [specific fact].\""
            )
        add_note(content)
        return None, f"Got it — saved to memory:\n\n> {content}"

    return None, (
        "I wasn't sure what memory action you wanted. "
        "Try: \"Remember that...\" or \"What's in memory?\""
    )