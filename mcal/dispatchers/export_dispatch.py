"""
mcal/dispatchers/export_dispatch.py
=====================================
Handles EXPORT_REQUEST bucket — generates downloadable files
from recent chat content.
"""

import re
import logging
from datetime import datetime

from core.export_utils import generate_export, detect_format

logger = logging.getLogger("app.mcal.dispatchers.export_dispatch")


def find_export_candidates(memory: list) -> list:
    """
    Scan recent memory for substantial bot responses.
    Returns up to 3 candidates as {content, label} dicts.
    """
    candidates = []
    for msg in reversed(memory):
        if msg.get("role") == "assistant":
            content = msg.get("content", "")
            if len(content) > 150:
                first_line = content.strip().split("\n")[0]
                label      = re.sub(r'[*#]', '', first_line).strip()[:60]
                if not label:
                    label = f"Response ({len(content)} chars)"
                candidates.append({"content": content, "label": label})
                if len(candidates) >= 3:
                    break
    return candidates


def dispatch_export_request(
    user_input: str,
    memory: list,
    chart_code: str = None,
) -> tuple:
    """
    Handle export requests.
    Returns (response_text, pending_export_dict_or_None).
    Caller handles the actual file download trigger.
    """
    detected_fmt = detect_format(user_input)
    candidates   = find_export_candidates(memory)

    if not candidates:
        return (
            "I don't have a recent response to export. "
            "Try asking for a shift summary or report first, "
            "then ask me to export it.",
            None,
        )

    def _make_title(content):
        first_line = content.strip().split("\n")[0]
        clean      = re.sub(r'[*#]', '', first_line).strip()
        return clean[:80] if clean else (
            f"MCal AI Assistant Export — "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )

    # Always default to most recent response
    target  = candidates[0]["content"]
    pending = {
        "content":    target,
        "chart_code": chart_code,
        "title":      _make_title(target),
        "format":     detected_fmt,
        "awaiting":   "format" if not detected_fmt else None,
    }

    if detected_fmt:
        return (
            f"Got it — preparing your **{detected_fmt.upper()}** now...",
            pending,
        )
    else:
        return (
            "What format would you like?\n\n"
            "- **PDF** — formatted document with Michelin styling\n"
            "- **Word** — editable .docx file\n"
            "- **Text** — plain .txt file",
            pending,
        )


def resolve_export(pending: dict) -> tuple:
    """
    Generate the export file from a completed pending dict.
    Returns (file_bytes, filename, response_message).
    """
    content = pending.get("content", "")
    fmt     = pending.get("format", "txt")
    title   = pending.get("title", "MCal AI Assistant Export")

    try:
        file_bytes, filename = generate_export(content, title, fmt)
        msg = (
            f"✅ Your **{fmt.upper()}** export is ready — "
            f"downloading now as `{filename}`."
        )
        return file_bytes, filename, msg
    except Exception as e:
        logger.error("Export generation failed: %s", e)
        return None, None, "Export failed — check the logs."