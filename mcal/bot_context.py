"""
mcal/bot_context.py
====================
Builds the system context block prepended to every LLM prompt.

Every dispatcher calls build_prompt() instead of manually
concatenating strings — this ensures memory and document context
are always injected consistently.
"""

import logging

from mcal.config import BOT_NAME
from core.memory_store import build_memory_context_str
from core.doc_store import load_doc_index, build_doc_keyword_context

logger = logging.getLogger("app.mcal.bot_context")


def build_system_context() -> str:
    """
    Build the system context block for every LLM prompt.
    Includes:
      - Bot identity statement
      - Persistent user memory notes
      - Available document summaries (for router awareness)
    """
    lines = [
        f"You are {BOT_NAME}, an AI production assistant for the "
        f"Metallic Calender at Michelin US2."
    ]

    # Inject persistent memory notes
    mem_str = build_memory_context_str()
    if mem_str:
        lines.append(mem_str)

    # Inject document index summary
    doc_entries = load_doc_index()
    doc_str     = build_doc_keyword_context(doc_entries)
    if doc_str:
        lines.append(doc_str)

    return "\n".join(lines) + "\n\n"


def build_prompt(*sections: str) -> str:
    """
    Build a complete prompt by prepending system context to
    one or more content sections.

    Usage:
        prompt = build_prompt(
            f"The user asked: {user_input}",
            f"Data: {data_str}",
        )
    """
    return build_system_context() + "\n\n".join(sections)


def format_memory(memory: list) -> str:
    """
    Convert conversation memory list to a readable string
    for injection into LLM prompts as conversation history.

    Preserves full message content so the bot can stay coherent
    across longer conversations.
    """
    if not memory:
        return "(no prior conversation)"

    lines = []
    for msg in memory:
        role    = "User" if msg["role"] == "user" else "Assistant"
        content = msg["content"]
        lines.append(f"{role}: {content}")
    return "\n".join(lines)