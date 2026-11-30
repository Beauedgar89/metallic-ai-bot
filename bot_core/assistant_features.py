import base64
import json
import os
import re
from datetime import datetime
from dash import dcc, no_update


_MEMORY_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "memory_notes.json")
_DOCS_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "document_notes.json")
_DOCS_RAW_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploaded_docs")


def _load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except Exception:
        return False


def _detect_export_format(text):
    lower = (text or "").lower()
    if any(k in lower for k in ("pdf", "printable", "print")):
        return "pdf"
    if any(k in lower for k in ("word", "docx", "doc")):
        return "docx"
    if any(k in lower for k in ("text", "txt")):
        return "txt"
    return None


def _load_doc_file(entry):
    stored_name = entry.get("stored_name") or entry.get("title") or entry.get("filename")
    if not stored_name:
        return None
    safe_name = str(stored_name).replace("/", "_").replace("\\", "_")
    path = os.path.join(_DOCS_RAW_DIR, safe_name)
    try:
        with open(path, "rb") as f:
            return f.read()
    except Exception:
        return None


def _llm_complete(get_llm, prompt):
    if not get_llm:
        raise RuntimeError("LLM handle unavailable")
    llm = get_llm()
    completion = llm.new_completion()
    completion.with_message(prompt)
    response = completion.execute()
    return (response.text or "").strip()


def dispatch_memory_write(user_input, memory, get_llm=None):
    _ = memory
    text = (user_input or "").strip()
    lower = text.lower()
    notes = _load_json(_MEMORY_FILE)

    if get_llm:
        action_prompt = f"""You are the memory manager for the Metallic AI Assistant.
The user said: \"{text}\"

Current memory entries (JSON):
{json.dumps(notes, indent=2)}

Return only valid JSON:
{{
  \"action\": \"ADD\" | \"LIST\" | \"DELETE\" | \"CLEAR\",
  \"content\": string or null,
  \"delete_match\": string or null
}}"""
        try:
            raw = _llm_complete(get_llm, action_prompt)
            raw = raw.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(raw)
            action = (parsed.get("action") or "").upper()
            if action == "LIST":
                if not notes:
                    return None, "I do not have anything saved to memory yet."
                lines = ["Here is what I have in persistent memory:\n"]
                for i, entry in enumerate(notes, 1):
                    lines.append(f"{i}. [{entry.get('timestamp', '?')}] {entry.get('content', '')}")
                return None, "\n".join(lines)
            if action == "CLEAR":
                _save_json(_MEMORY_FILE, [])
                return None, "Persistent memory cleared."
            if action == "DELETE":
                match_str = (parsed.get("delete_match") or "").strip()
                if not match_str:
                    return None, "I could not tell what to forget."
                before_count = len(notes)
                notes = [entry for entry in notes if match_str.lower() not in (entry.get("content", "").lower())]
                removed = before_count - len(notes)
                if removed == 0:
                    return None, f"I could not find a memory entry matching {match_str}."
                _save_json(_MEMORY_FILE, notes)
                return None, f"Removed {removed} memory entry."
            if action == "ADD":
                content = (parsed.get("content") or "").strip()
                if not content:
                    return None, "I could not extract what you wanted me to remember."
                notes.append({"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"), "content": content})
                _save_json(_MEMORY_FILE, notes)
                return None, f"Saved to memory: {content}"
        except Exception:
            pass

    if "forget" in lower or "delete memory" in lower:
        notes = []
        _save_json(_MEMORY_FILE, notes)
        return None, "I cleared the saved memory notes."

    if "what do you remember" in lower or "show memory" in lower or "recall" in lower:
        if not notes:
            return None, "I do not have any saved memory notes yet."
        lines = [f"- {n.get('content', '')}" for n in notes[-10:]]
        return None, "Saved memory notes:\n\n" + "\n".join(lines)

    content = text
    triggers = ["remember that", "remember", "save this"]
    for trigger in triggers:
        idx = lower.find(trigger)
        if idx >= 0:
            content = text[idx + len(trigger):].strip(" :,-")
            break

    if not content:
        return None, "Tell me what to remember, for example: 'Remember that CQ20 rose on night shift'."

    notes.append({"timestamp": datetime.now().isoformat(), "content": content})
    _save_json(_MEMORY_FILE, notes)
    return None, f"Saved to memory: {content}"


def dispatch_doc_lookup(user_input, memory, get_llm=None):
    _ = memory
    docs = _load_json(_DOCS_FILE)
    list_triggers = ["what documents", "list documents", "what files", "what do you have", "what's uploaded", "whats uploaded"]
    if any(trigger in (user_input or "").lower() for trigger in list_triggers):
        if not docs:
            return None, "No documents have been uploaded yet."
        lines = ["Here are the documents I have access to:\n"]
        for i, entry in enumerate(docs, 1):
            lines.append(
                f"{i}. {entry.get('filename', 'Untitled')}\n"
                f"   {entry.get('description', '')}\n"
                f"   Uploaded: {entry.get('uploaded', '?')} | {len(entry.get('content', '') or ''):,} chars"
            )
        return None, "\n\n".join(lines)

    if not docs:
        return None, "I do not have any indexed documents yet."

    if get_llm:
        try:
            index_summary = "\n".join(
                [f"{i + 1}. filename={d.get('filename', '')} | description={d.get('description', '')}" for i, d in enumerate(docs)]
            )
            selection_prompt = (
                "You are a document retrieval assistant.\n"
                f"The user asked: \"{user_input}\"\n\n"
                f"Available documents:\n{index_summary}\n\n"
                "Return only a JSON array of relevant 1-based document numbers. Example: [1,3]."
            )
            raw = _llm_complete(get_llm, selection_prompt)
            raw = raw.replace("```json", "").replace("```", "").strip()
            selected_indices = json.loads(raw)
            if not isinstance(selected_indices, list):
                selected_indices = []
            selected_indices = [i for i in selected_indices if isinstance(i, int) and 1 <= i <= len(docs)]
            if not selected_indices:
                return None, "I could not find a relevant document for that question."

            chunks = []
            for idx in selected_indices:
                entry = docs[idx - 1]
                text = (entry.get("content", "") or "")
                if len(text) > 8000:
                    text = text[:8000] + "\n\n[... document truncated ...]"
                chunks.append(
                    f"=== DOCUMENT: {entry.get('filename', 'Untitled')} ===\n"
                    f"Description: {entry.get('description', '')}\n\n"
                    f"{text}"
                )

            answer_prompt = (
                "Answer the user using only the document content below. "
                "If not found, say so clearly. Cite document names.\n\n"
                f"USER QUESTION: {user_input}\n\n"
                "DOCUMENT CONTENT:\n\n" + "\n\n".join(chunks)
            )
            return None, _llm_complete(get_llm, answer_prompt)
        except Exception:
            pass

    q = (user_input or "").lower()
    scored = []
    for d in docs:
        label = f"{d.get('title', '')} {d.get('description', '')} {d.get('content', '')}".lower()
        score = sum(1 for token in q.split() if token and token in label)
        if score > 0:
            scored.append((score, d))

    if not scored:
        top = docs[-3:]
        bullets = [f"- {d.get('title', 'Untitled')}: {d.get('description', '')}" for d in top]
        return None, "No close document match found. Recent documents:\n\n" + "\n".join(bullets)

    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0][1]
    excerpt = (best.get("content", "") or "")[:1200]
    title = best.get("title", "Untitled")
    return None, f"Best matching document: {title}\n\nExcerpt:\n{excerpt}"


def dispatch_export_request(user_input, memory, chart_code=None):
    latest = None
    for msg in reversed(memory or []):
        if msg.get("role") == "assistant":
            content = msg.get("content", "")
            if len(content) > 0:
                latest = content
                break

    if not latest:
        return "I do not have recent assistant content to export yet.", None

    fmt = _detect_export_format(user_input)
    if not fmt:
        return (
            "What format would you like for the export: PDF, Word, or Text?",
            {
                "content": latest,
                "awaiting": "format",
                "title": f"MCal Export {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            },
        )

    title = f"MCal Export {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    first_line = latest.strip().split("\n")[0] if latest else ""
    clean_first = re.sub(r"[*#]", "", first_line).strip()
    if clean_first:
        title = clean_first[:80]

    pending = {
        "content": latest,
        "chart_code": chart_code,
        "format": fmt,
        "title": title,
    }
    return f"Preparing {fmt.upper()} export.", pending


def generate_export_download(pending):
    content = pending.get("content", "")
    fmt = pending.get("format", "txt")
    title = pending.get("title", "MCal Export")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")

    class _Logger:
        def warning(self, *_args, **_kwargs):
            return None

        def info(self, *_args, **_kwargs):
            return None

    try:
        from bot_shared_exports import generate_txt_bytes, generate_pdf_bytes, generate_docx_bytes
    except Exception:
        generate_txt_bytes = generate_pdf_bytes = generate_docx_bytes = None

    if generate_txt_bytes and generate_pdf_bytes and generate_docx_bytes:
        try:
            if fmt == "pdf":
                file_bytes = generate_pdf_bytes(content, title, _Logger(), "MCal AI Assistant", figure=None)
                filename = f"mcal_export_{stamp}.pdf"
            elif fmt == "docx":
                file_bytes = generate_docx_bytes(content, title, _Logger(), "MCal AI Assistant", figure=None)
                filename = f"mcal_export_{stamp}.docx"
            else:
                file_bytes = generate_txt_bytes(content, title, "MCal AI Assistant")
                filename = f"mcal_export_{stamp}.txt"
            return dcc.send_bytes(file_bytes, filename), f"Export ready: {filename}"
        except Exception:
            # Optional document libs are not always installed in every environment.
            fallback_name = f"mcal_export_{stamp}.txt"
            fallback_data = dcc.send_string(content, fallback_name)
            return fallback_data, (
                "Requested export format is unavailable in this environment. "
                f"Downloaded as text instead: {fallback_name}"
            )

    if fmt == "pdf":
        filename = f"mcal_export_{stamp}.pdf"
    elif fmt == "docx":
        filename = f"mcal_export_{stamp}.docx"
    else:
        filename = f"mcal_export_{stamp}.txt"

    return dcc.send_string(content, filename), f"Export ready: {filename}"


def dispatch_doc_download(user_input, memory, get_llm=None):
    _ = memory
    entries = _load_json(_DOCS_FILE)

    if not entries:
        return no_update, None, "No documents have been uploaded yet. Use the upload button to add one first."

    if get_llm:
        try:
            index_summary = "\n".join(
                [
                    f"{i + 1}. filename={entry.get('filename', '')} | description={entry.get('description', '')}"
                    for i, entry in enumerate(entries)
                ]
            )
            prompt = (
                f"The user wants to download a document. They said: \"{user_input}\"\n\n"
                f"Available documents:\n{index_summary}\n\n"
                "Return only one integer: the best 1-based match, or 0 if ambiguous."
            )
            raw = _llm_complete(get_llm, prompt)
            idx = int(raw.strip()) - 1
            if 0 <= idx < len(entries):
                return _build_doc_download_response(entries[idx])
        except Exception:
            pass

    direct_num = re.match(r"^\s*(\d+)\b", (user_input or "").strip())
    if direct_num:
        idx = int(direct_num.group(1)) - 1
        if 0 <= idx < len(entries):
            return _build_doc_download_response(entries[idx])

    query = (user_input or "").lower()
    scored = []
    for i, entry in enumerate(entries):
        haystack = f"{entry.get('filename', '')} {entry.get('description', '')}".lower()
        score = sum(1 for token in query.split() if token and token in haystack)
        scored.append((score, i))
    scored.sort(reverse=True)

    if len(scored) == 1 or (scored and scored[0][0] > 0 and (len(scored) < 2 or scored[0][0] > scored[1][0])):
        best_idx = scored[0][1]
        return _build_doc_download_response(entries[best_idx])

    lines = ["Which document would you like to download?"]
    for i, entry in enumerate(entries, 1):
        lines.append(f"{i}. {entry.get('filename', 'Untitled')} - {entry.get('description', '')}")

    pending = {
        "type": "doc_download",
        "awaiting": "doc_selection",
        "entries": entries,
    }
    return no_update, pending, "\n".join(lines)


def resolve_pending_doc_download(user_input, pending):
    entries = (pending or {}).get("entries", [])
    num_match = re.match(r"^\s*(\d+)\b", (user_input or "").strip())
    if not num_match:
        return no_update, pending, "Please reply with the number of the document you want to download."

    idx = int(num_match.group(1)) - 1
    if not (0 <= idx < len(entries)):
        return no_update, pending, f"Please reply with a number between 1 and {len(entries)}."

    return _build_doc_download_response(entries[idx])


def _build_doc_download_response(entry):
    file_bytes = _load_doc_file(entry)
    filename = entry.get("filename", "download.bin")

    if not file_bytes:
        return no_update, None, f"Found {filename} but could not read the stored file."

    return dcc.send_bytes(file_bytes, filename), None, f"Downloading {filename} now."


def process_uploaded_document(filename, contents, description, extract_text_fn, pd_module):
    if not filename or not contents or not description:
        return False, "Missing file, contents, or description."

    try:
        _, content_string = contents.split(",", 1)
        raw_bytes = base64.b64decode(content_string)
    except Exception:
        return False, "Could not decode uploaded file contents."

    extracted = extract_text_fn(filename, raw_bytes, pd_module)
    if not extracted:
        return False, f"Uploaded {filename} but no extractable text was found."

    os.makedirs(_DOCS_RAW_DIR, exist_ok=True)
    safe_name = filename.replace("/", "_").replace("\\", "_")
    with open(os.path.join(_DOCS_RAW_DIR, safe_name), "wb") as f:
        f.write(raw_bytes)

    docs = _load_json(_DOCS_FILE)
    docs = [d for d in docs if d.get("filename") != filename]
    docs.append(
        {
            "filename": filename,
            "title": safe_name,
            "stored_name": safe_name,
            "description": description.strip(),
            "content": extracted[:50000],
            "uploaded": datetime.now().isoformat(),
        }
    )
    _save_json(_DOCS_FILE, docs)
    return True, f"Saved {filename} with extracted text ({len(extracted):,} chars)."
