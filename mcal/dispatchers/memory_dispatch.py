"""
mcal/dispatchers/memory_dispatch.py
=====================================
Handles MEMORY_WRITE bucket — save, recall, and delete
persistent bot memory notes.
"""

import json
import logging
import re
from datetime import datetime

from core.llm_client import llm_complete
from core.memory_store import (
	load_memory as load_memory_store,
	save_memory as save_memory_store,
	add_note as add_note_store,
	delete_notes_matching,
	clear_user_notes,
	get_user_notes,
)
from mcal.bot_context import build_prompt, format_memory

logger = logging.getLogger("app.mcal.dispatchers.memory_dispatch")


def _resolve_document_delete_target(user_input: str, doc_entries: list) -> str:
	"""Resolve a delete target from the user text or the newest indexed document."""
	lower = user_input.lower()
	recent_patterns = [
		"delete this file",
		"delete this document",
		"remove this file",
		"remove this document",
		"delete that file",
		"delete that document",
		"remove that file",
		"remove that document",
		"delete the file i just uploaded",
		"delete the document i just uploaded",
		"delete file i just uploaded",
		"delete document i just uploaded",
		"remove the file i just uploaded",
		"remove the document i just uploaded",
		"remove file i just uploaded",
		"remove document i just uploaded",
		"delete the last file",
		"delete the latest file",
		"delete last file",
		"delete latest file",
		"remove the last file",
		"remove the latest file",
	]
	if any(p in lower for p in recent_patterns):
		if doc_entries:
			return doc_entries[-1].get("filename", "")
		return ""

	for prefix in ("delete ", "remove "):
		if user_input.lower().startswith(prefix):
			remainder = user_input[len(prefix):].strip()
			remainder = remainder.removeprefix("the ").removeprefix("this ").removeprefix("that ")
			if remainder.lower().startswith(("document ", "file ")):
				remainder = remainder.split(None, 1)[1]
			candidate = remainder.strip().strip('"\'')
			candidate = re.sub(r"\s+", " ", candidate).strip()
			candidate = candidate.rstrip("?!")
			if candidate and candidate.lower() not in {"the", "this", "that", "it"}:
				return candidate

	patterns = [
		r"(?:remove|delete)\s+(?:the\s+)?(?:document|file)\s+(.+)$",
		r"(?:remove|delete)\s+(.+)$",
	]
	for pattern in patterns:
		m = re.search(pattern, user_input, flags=re.IGNORECASE)
		if m:
			candidate = m.group(1).strip().strip('"\'')
			candidate = re.sub(r"\s+", " ", candidate).strip()
			candidate = candidate.rstrip("?!")
			if candidate and candidate.lower() not in {"the", "this", "that", "it"}:
				return candidate
	return ""


def dispatch_memory_write(user_input: str, memory: list) -> tuple:
	"""
	Handle memory save/recall/delete requests.
	Returns (None, response_text).
	"""
	memory_entries = load_memory_store()
	history_str = format_memory(memory)

	user_notes = [
		e for e in memory_entries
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

	# ── Document removal — intercept before memory actions ────────────────
	remove_triggers = [
		"remove document", "delete document", "remove file", "delete file",
		"delete this file", "delete this document", "remove this file",
		"remove this document", "delete the file i just uploaded",
		"delete the document i just uploaded", "remove the file i just uploaded",
		"delete the last file", "delete the latest file",
	]
	delete_request = bool(
		any(t in user_input.lower() for t in remove_triggers)
		or re.match(
			r"^\s*(?:delete|remove)\s+(?:the\s+)?(?:document|file\s+)?(?:this\s+|that\s+)?[A-Za-z0-9_./\\() -]+\.(?:doc|docx|pdf|txt|csv|xlsx|xls|md)\b.*$",
			user_input,
			flags=re.IGNORECASE,
		)
	)
	if delete_request:
		from core.doc_store import load_doc_index
		from core.vector_store import delete_document_and_chunks

		doc_entries = load_doc_index()
		match_str = _resolve_document_delete_target(user_input, doc_entries)
		if not match_str:
			match_str = (parsed.get("delete_match") or "").strip()
		if not match_str:
			return None, "Tell me which document to remove — e.g. \"Remove document ZPMC01_02-Creel\""

		result = delete_document_and_chunks(match_str)
		removed = result["document_entries_removed"]
		chunks_removed = result["chunks_removed"]
		if removed == 0:
			return None, f"No document found matching \"{match_str}\"."
		return None, (
			f"Removed {removed} document index entry and {chunks_removed} Chroma chunks for "
			f"\"{match_str}\"."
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
		memory_entries = load_memory_store()
		return None, f"Removed {removed} memory entry. {len(memory_entries)} remaining."

	# ── ADD ───────────────────────────────────────────────────────────────
	elif action == "ADD":
		content = (parsed.get("content") or "").strip()
		if not content:
			return None, (
				"I couldn't extract what you wanted me to remember. "
				"Try: \"Remember that [specific fact].\""
			)
		add_note_store(content)

		from core.notifications import send_notification_email
		total = len(load_memory_store())
		send_notification_email(
			subject="[MCal Bot] New Memory Entry Added",
			body=(
				f"A new memory entry was saved to the MCal AI Assistant.\n\n"
				f"Content   : {content}\n"
				f"Timestamp : {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
				f"Total entries in memory: {total}\n\n"
				f"If you did not authorize this, log in and ask the bot: "
				f"\"Forget that {content[:60]}\""
			),
			to_address="Wyatt.Edgar@michelin.com",
		)

		return None, f"Got it — saved to memory:\n\n> {content}"