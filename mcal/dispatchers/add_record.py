"""
mcal/dispatchers/add_record.py
================================
Handles the ADD_RECORD bucket — sequential field Q&A flow
for adding new entries to the parts inventory spreadsheet.
"""

import logging

from core.doc_store import find_parts_inventory_entry
from mcal.config import PARTS_INVENTORY_COLUMNS, PARTS_FIELD_PROMPTS

logger = logging.getLogger("app.mcal.dispatchers.add_record")


def dispatch_add_record(memory: list) -> tuple:
    """
    Kick off the add-record Q&A flow.
    Returns (ai_response_text, pending_dict or None).
    """
    entry = find_parts_inventory_entry()

    if entry is None:
        return (
            "I don't have a parts inventory file uploaded yet.\n\n"
            "Please upload the **parts_inventory_template.xlsx** file first using "
            "the 📎 button, then ask me to add a record.",
            None,
        )

    first_field         = PARTS_INVENTORY_COLUMNS[0]
    prompt_text, required = PARTS_FIELD_PROMPTS[first_field]

    pending = {
        "type":               "add_record",
        "awaiting":           "field",
        "field_index":        0,
        "record":             {col: "" for col in PARTS_INVENTORY_COLUMNS},
        "entry_file_path":    entry.get("file_path"),
        "filename":           entry.get("filename"),
        "_return_to_confirm": False,
    }

    return (
        f"Let's add a new parts record to **{entry['filename']}**.\n\n"
        "I'll ask you one field at a time. Say **skip** for any optional field.\n\n"
        f"**{first_field}  *(required)***\n{prompt_text}",
        pending,
    )


def handle_add_record_response(user_input: str, pending: dict) -> tuple:
    """
    Process a user response during the add-record Q&A flow.
    Returns (ai_response_text, updated_pending or None).
    None pending means the flow is complete or cancelled.
    """
    awaiting = pending.get("awaiting")

    # ── Field collection ──────────────────────────────────────────────────
    if awaiting == "field":
        field_index = pending.get("field_index", 0)
        col_name    = PARTS_INVENTORY_COLUMNS[field_index]
        _, required = PARTS_FIELD_PROMPTS[col_name]
        user_val    = user_input.strip()
        skip_words  = {"skip", "s", "-", "n/a", "none", "blank", ""}

        if user_val.lower() in skip_words:
            if required:
                return (
                    f"**{col_name}** is required — please provide a value "
                    f"(or say **skip** to skip a different optional field).",
                    pending,
                )
            pending["record"][col_name] = ""
            user_val = ""
        else:
            pending["record"][col_name] = user_val

        return_to_confirm = pending.get("_return_to_confirm", False)

        if return_to_confirm:
            rec           = pending["record"]
            preview_lines = [
                f"| **{col}** | {rec.get(col, '') or '*—blank—*'} |"
                for col in PARTS_INVENTORY_COLUMNS
            ]
            preview_table = (
                "| Field | Value |\n|-------|-------|\n"
                + "\n".join(preview_lines)
            )
            pending["awaiting"]           = "confirm"
            pending["_return_to_confirm"] = False
            return (
                f"Updated. Here's the revised record:\n\n"
                f"{preview_table}\n\n"
                "Say **confirm** to save, **cancel** to discard, "
                "or name another field to change.",
                pending,
            )

        next_index = field_index + 1
        if next_index < len(PARTS_INVENTORY_COLUMNS):
            next_col              = PARTS_INVENTORY_COLUMNS[next_index]
            next_prompt, next_req = PARTS_FIELD_PROMPTS[next_col]
            pending["field_index"] = next_index
            skipped = " *(skipped)*" if not user_val else f": `{user_val}`"
            return (
                f"✓ **{col_name}**{skipped}\n\n"
                f"**{next_col}{'  *(required)*' if next_req else ''}**\n"
                f"{next_prompt}",
                pending,
            )

        # All fields collected — show preview
        rec           = pending["record"]
        preview_lines = [
            f"| **{col}** | {rec.get(col, '') or '*—blank—*'} |"
            for col in PARTS_INVENTORY_COLUMNS
        ]
        preview_table = (
            "| Field | Value |\n|-------|-------|\n"
            + "\n".join(preview_lines)
        )
        pending["awaiting"] = "confirm"
        return (
            f"Here's the record I'll add to **{pending['filename']}**:\n\n"
            f"{preview_table}\n\n"
            "Say **confirm** to save it, **cancel** to discard, "
            "or name a field to change it *(e.g. \"change Manufacturer\")*.",
            pending,
        )

    # ── Confirmation ──────────────────────────────────────────────────────
    elif awaiting == "confirm":
        user_lower = user_input.strip().lower()

        if user_lower in ("cancel", "discard", "no", "abort", "nevermind"):
            return "Record discarded — nothing was saved.", None

        if user_lower in ("confirm", "yes", "save", "ok", "looks good", "correct"):
            from core.doc_store import load_doc_index, append_parts_record
            from mcal.config import PARTS_INVENTORY_COLUMNS

            entries    = load_doc_index()
            entry_path = pending.get("entry_file_path")
            inv_entry  = next(
                (e for e in entries if e.get("file_path") == entry_path), None
            )
            if inv_entry is None:
                return "Could not find the parts inventory file in the doc index.", None

            success, msg = append_parts_record(
                inv_entry, pending["record"], PARTS_INVENTORY_COLUMNS
            )
            if success:
                rec     = pending["record"]
                machine = rec.get("Machine", "")
                part    = rec.get("Machine Part") or rec.get("Part") or ""
                return (
                    f"✅ Record saved to **{pending['filename']}**.\n\n"
                    f"**{machine}**{' — ' + part if part else ''} has been added. "
                    "You can now look it up by machine name, part number, PDR number, "
                    "or any other field.",
                    None,
                )
            else:
                return f"❌ Save failed: {msg}", None

        # Check if user named a field to change
        import re
        matched_col = next(
            (col for col in PARTS_INVENTORY_COLUMNS if col.lower() in user_lower),
            None,
        )
        if matched_col:
            col_idx               = PARTS_INVENTORY_COLUMNS.index(matched_col)
            prompt_text, _        = PARTS_FIELD_PROMPTS[matched_col]
            pending["awaiting"]           = "field"
            pending["field_index"]        = col_idx
            pending["_return_to_confirm"] = True
            return (
                f"Sure — what should **{matched_col}** be?\n\n{prompt_text}",
                pending,
            )

        return (
            "Say **confirm** to save, **cancel** to discard, "
            "or name the field you'd like to change *(e.g. \"change Manufacturer\")*.",
            pending,
        )

    return "Something went wrong with the add-record flow. Please start over.", None