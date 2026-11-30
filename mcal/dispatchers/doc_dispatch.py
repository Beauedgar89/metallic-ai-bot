"""
mcal/dispatchers/doc_dispatch.py
==================================
Handles DOC_LOOKUP and DOC_DOWNLOAD buckets.
"""

import json
import re
import logging

from core.llm_client import llm_complete


def _tokenize_for_match(text: str) -> set[str]:
    """Split a question or document field into normalized tokens for ranking."""
    return {
        t.lower()
        for t in re.split(r"[^a-z0-9]+", (text or "").lower())
        if len(t) > 2
    }


def _heuristic_document_matches(user_input: str, entries: list[dict]) -> list[int]:
    """Rank indexed documents by direct keyword and metadata overlap."""
    target = _tokenize_for_match(user_input)
    if not target:
        return []

    scored: list[tuple[int, int]] = []
    for idx, entry in enumerate(entries, start=1):
        text_fields = [
            entry.get("filename", ""),
            entry.get("description", ""),
            entry.get("doc_overview", ""),
            " ".join(entry.get("keywords", [])),
            " ".join(sec.get("title", "") for sec in entry.get("sections", [])),
        ]
        haystack = " ".join(text_fields)
        tokens = _tokenize_for_match(haystack)
        overlap = len(target & tokens)
        if overlap == 0:
            continue

        question_lower = user_input.lower()
        phrase_bonus = 0
        for phrase in [
            entry.get("filename", "").lower(),
            *[k.lower() for k in entry.get("keywords", [])],
            *[sec.get("title", "").lower() for sec in entry.get("sections", [])],
        ]:
            if phrase and phrase in question_lower:
                phrase_bonus += 2

        score = overlap * 5 + phrase_bonus
        scored.append((score, idx))

    if not scored:
        return []

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [idx for _, idx in scored[: min(len(entries), 3)]]


def _normalize_column_name(raw_name: object) -> str:
    """Create a safe, stable column label for LLM-generated table lookups."""
    text = str(raw_name).strip()
    if not text:
        return "Column"
    normalized = re.sub(r"[^A-Za-z0-9]+", " ", text).strip()
    normalized = re.sub(r"\s+", "_", normalized)
    return normalized or "Column"


def _normalize_dataframe_columns(df) -> object:
    """Rename DataFrame columns to safe names while preserving uniqueness."""
    counts: dict[str, int] = {}
    renamed: dict[object, str] = {}

    for col in list(df.columns):
        base = _normalize_column_name(col)
        counts[base] = counts.get(base, 0) + 1
        final_name = base if counts[base] == 1 else f"{base}_{counts[base]}"
        renamed[col] = final_name

    return df.rename(columns=renamed)


from core.doc_store import (
    load_doc_index, load_doc_text, load_doc_file,
    load_doc_dataframe, build_doc_keyword_context,
)
from core.vector_store import vector_search
from core.sql_utils import pg_query
import pandas as pd
from mcal.bot_context import build_prompt

logger = logging.getLogger("app.mcal.dispatchers.doc_dispatch")

def dispatch_table_lookup(user_input: str, entry: dict) -> tuple:
    """
    Answer a structured query against an uploaded Excel/CSV file using LLM codegen.
    Returns (None, response_text).
    """
    sheets = load_doc_dataframe(entry)
    if not sheets:
        return None, (
            f"I found **{entry['filename']}** but couldn't load its data. "
            "The file may need to be re-uploaded."
        )

    # Normalize column names for stable, LLM-friendly lookup code.
    sheets = {
        k: _normalize_dataframe_columns(v)
        for k, v in sheets.items()
    }

    sheet_meta = entry.get("sheet_meta", [])
    is_single  = len(sheets) == 1

    # ── Describe request — no codegen needed ──────────────────────────────
    describe_triggers = [
        "what columns", "list columns", "what fields", "show columns",
        "describe the file", "describe the sheet", "what's in this",
        "what sheets", "how many rows", "show me the structure",
    ]
    if any(t in user_input.lower() for t in describe_triggers):
        lines = [f"Here's the structure of **{entry['filename']}**:\n"]
        for meta in sheet_meta:
            lines.append(
                f"**Sheet: {meta['name']}** — {meta['rows']:,} rows, "
                f"{meta['cols']} columns\n"
                f"Columns: {', '.join(meta['columns'])}\n"
            )
        return None, "\n".join(lines)

    # ── Build schema context ───────────────────────────────────────────────
    schema_sections = []
    for sheet_name, df in sheets.items():
        schema     = df.dtypes.reset_index()
        schema.columns = ["Column", "Type"]
        schema_str = schema.to_string(index=False)
        sample_lines = []
        for col in df.columns[:20]:
            try:
                vals = df[col].dropna().unique()[:5].tolist()
                sample_lines.append(f"  {col}: {vals}")
            except Exception:
                pass
        schema_sections.append(
            f"--- Sheet: '{sheet_name}' ({len(df):,} rows) ---\n"
            f"{schema_str}\n"
            f"Sample values:\n" + "\n".join(sample_lines)
        )
    schema_context = "\n\n".join(schema_sections)

    # ── Access instructions ────────────────────────────────────────────────
    was_merged = any(m.get("merged") for m in sheet_meta)

    if "__merged__" in sheets:
        merged_cols = list(sheets["__merged__"].columns)
        sheet_col   = "_Source_Sheet" if "_Source_Sheet" in merged_cols else "_Sheet"
        orig_names  = sheets["__merged__"][sheet_col].unique().tolist()
        access_instructions = (
            f"All sheets merged into one DataFrame: `df`\n"
            f"Original sheet names in `{sheet_col}` column: {orig_names}\n\n"
            f"Search across all sheets:\n"
            f"  found = df[df['Part Number'].str.upper() == 'ABC123']\n"
        )
    elif is_single:
        sheet_name = list(sheets.keys())[0]
        access_instructions = (
            f"Single DataFrame: `df`  (sheet: '{sheet_name}')\n"
        )
    else:
        sheet_list = "\n".join(
            f"  sheets['{name}'] → {len(df):,} rows"
            for name, df in sheets.items()
        )
        access_instructions = (
            f"Multiple sheets with different schemas — access via `sheets` dict:\n"
            f"{sheet_list}\n"
        )

    codegen_prompt = (
        build_prompt(
            f"You are answering a user question about an uploaded file: "
            f"**{entry['filename']}**\n"
            f"Description: {entry.get('description', '')}\n\n"
            f"DATA STRUCTURE:\n{schema_context}\n\n"
            f"HOW TO ACCESS THE DATA:\n{access_instructions}\n\n"
            "CODING RULES:\n"
            "- Store your final answer as a plain string in `RESULT`.\n"
            "- Use the exact column names shown in the schema below.\n"
            "- Column names have already been normalized to safe names such as `Machine`, `PDR_Number`, `J_Store_Location`.\n"
            "- For exact lookups: df[df['Part'].str.upper() == 'ABC123']\n"
            "- For partial lookups: df[df['Desc'].str.contains('bolt', case=False, na=False)]\n"
            "- For multi-row results, format clearly — one record per line:\n"
            "  RESULT = '\\n'.join(f\"{r['Part']} | {r['Location']}\" "
            "for _, r in found.iterrows())\n"
            "- If nothing matches: RESULT = 'No matching records found.'\n"
            "- Do NOT use import statements. Available: df, sheets, pd.\n"
            "- RESULT must be a string.\n\n"
            "MISSING FIELD RULES:\n"
            "- Always show fields that have values first.\n"
            "- Note blank fields separately.\n"
            "- If NO record exists: RESULT = \"No matching record found. "
            "You can add one by saying 'add a parts record'.\"\n\n"
            f"User question: {user_input}\n\n"
            "Write short Python. Store answer in RESULT. No imports, no print."
        )
    )

    try:
        from core.sandbox import sandbox_exec
        code          = llm_complete(codegen_prompt, purpose="data_lookup_codegen")
        generated     = code.strip().replace("```python", "").replace("```", "").strip()
        first_df      = list(sheets.values())[0]
        sandbox_vars  = {"df": first_df, "sheets": sheets, "pd": pd}
        local_ns      = sandbox_exec(generated, extra_vars=sandbox_vars)
        result        = local_ns.get("RESULT", "No result returned.")

        folder_path = entry.get("folder", "")
        if entry.get("subfolder"):
            folder_path += f"/{entry['subfolder']}"
        sheet_note = (
            f"{len(sheets)} sheets" if len(sheets) > 1
            else f"sheet: {list(sheets.keys())[0]}"
        )
        return None, (
            f"{result}\n\n"
            f"*Source: {entry['filename']} — {folder_path} | {sheet_note}*"
        )

    except RuntimeError as e:
        return None, str(e)
    except Exception as e:
        logger.error("Table lookup error for %s: %s", entry["filename"], e)
        return None, (
            f"I ran into an error querying **{entry['filename']}**: `{str(e)}`\n\n"
            "Try rephrasing — for example: \"Find part number ABC123\" or "
            "\"List all parts in location A1\"."
        )

def _looks_like_parts_lookup(user_input: str) -> bool:
    """Return True only for inventory/parts-location questions that should query the spreadsheet."""
    text = user_input.lower()
    parts_terms = [
        "part number", "part no", "pdr", "j-store", "j store", "where is",
        "located", "location", "general location", "manufacturer", "inventory",
        "stock", "spare part", "parts list", "machine part", "part name",
        "spare parts", "machine part", "location of", "what parts"
    ]
    return any(term in text for term in parts_terms)


def dispatch_doc_lookup(user_input: str, memory: list) -> tuple:
    """
    Answer a question by referencing uploaded documents.
    Returns (None, response_text).
    """
    entries = load_doc_index()

    # Handle list requests without LLM
    list_triggers = [
        "what documents", "list documents", "what files",
        "what do you have", "what's uploaded", "whats uploaded",
    ]
    if any(t in user_input.lower() for t in list_triggers):
        if not entries:
            return None, (
                "No documents have been uploaded yet. "
                "Use the 📎 button to upload one."
            )
        lines = ["Here are the documents I have access to:\n"]
        for i, e in enumerate(entries, 1):
            folder = e.get("folder", "")
            sub    = e.get("subfolder", "")
            path   = f"{folder}/{sub}" if sub else folder
            lines.append(
                f"**{i}. {e['filename']}**\n"
                f"   📁 {path}\n"
                f"   {e.get('description', '')}\n"
                f"   Uploaded by: {e.get('uploaded_by', 'Unknown')} | "
                f"{e.get('uploaded', '?')} | "
                f"{e.get('char_count', 0):,} chars"
            )
        return None, "\n\n".join(lines)

    if not entries:
        return None, (
            "No documents have been uploaded yet. "
            "Use the 📎 button to upload a file."
        )

    # Step 1 — select relevant documents
    index_summary = "\n".join([
        f"{i+1}. filename={e['filename']} | description={e.get('description','')}"
        + (f" | keywords={', '.join(e['keywords'][:12])}" if e.get("keywords") else "")
        for i, e in enumerate(entries)
    ])

    selection_prompt = (
        f"You are a document retrieval assistant.\n"
        f"The user asked: \"{user_input}\"\n\n"
        f"Available documents:\n{index_summary}\n\n"
        "Which document numbers are most relevant to answer this question?\n"
        "Return ONLY a JSON array of integers (1-based). Example: [1, 3]\n"
        "If none are relevant return: []\n"
        "No explanation, no markdown, no backticks."
    )

    heuristic_selected = _heuristic_document_matches(user_input, entries)
    try:
        raw      = llm_complete(selection_prompt, purpose="doc_selection")
        raw      = raw.strip().replace("```json", "").replace("```", "").strip()
        selected = json.loads(raw)
        if not isinstance(selected, list):
            selected = []
    except Exception as e:
        logger.error("Doc selection failed: %s", e)
        selected = list(range(1, len(entries) + 1))

    selected = [i for i in selected if isinstance(i, int) and 1 <= i <= len(entries)]

    if not selected:
        selected = heuristic_selected

    if not selected:
        return None, (
            "I couldn't find a relevant document for that question. "
            "Try asking what documents are available, or upload a relevant file."
        )

    # ── Safety net: only include tabular inventory files for actual parts lookups ──
    if _looks_like_parts_lookup(user_input):
        for i, e in enumerate(entries, 1):
            if e.get("is_tabular") and e.get("data_path") and i not in selected:
                selected.append(i)

    # ── Tabular routing only for real parts/inventory questions ─────────────────
    tabular_candidates = [
        entries[i - 1] for i in selected
        if entries[i - 1].get("is_tabular") and entries[i - 1].get("data_path")
    ]
    non_tabular_candidates = [
        entries[i - 1] for i in selected
        if not entries[i - 1].get("is_tabular")
    ]
    if tabular_candidates and (_looks_like_parts_lookup(user_input) or not non_tabular_candidates):
        logger.info("Routing to table lookup: %s", tabular_candidates[0]["filename"])
        return dispatch_table_lookup(user_input, tabular_candidates[0])


    # Step 2 — vector retrieval through Chroma (preferred semantic search)
    # Fold the matches into the final answer generation instead of returning
    # raw excerpts immediately. This allows the LLM to turn them into a natural,
    # person-friendly troubleshooting flow.
    vector_hits = vector_search(user_input, k=5)
    vector_context = []
    doc_chunks = []

    if vector_hits:
        for hit in vector_hits:
            meta = hit.get("metadata") or {}
            text = (hit.get("text") or "").strip()
            if not text:
                continue
            src = meta.get("filename") or "uploaded document"
            loc = meta.get("folder") or ""
            sub = meta.get("subfolder") or ""
            if sub:
                loc = f"{loc}/{sub}" if loc else sub
            vector_context.append(f"**{src}** ({loc})\n{text[:1200]}")

    if vector_context:
        vector_context_block = "\n\n---\n\n".join(vector_context)
        doc_chunks.append(
            "=== VECTOR MATCHES FROM UPLOADED DOCUMENTS ===\n"
            f"{vector_context_block}"
        )

    # Step 3 — load and score sections
    question_words = set(
        w.lower() for w in re.split(r'\W+', user_input) if len(w) > 3
    )

    for idx in selected:
        entry     = entries[idx - 1]
        full_text = load_doc_text(entry)
        if not full_text:
            continue

        sections = entry.get("sections", [])
        if not sections:
            doc_chunks.append(
                f"=== DOCUMENT: {entry['filename']} ===\n"
                f"Description: {entry.get('description', '')}\n\n"
                f"{full_text[:8000]}"
            )
            continue

        # Score sections by keyword overlap
        scored = []
        for sec in sections:
            sec_kw      = set(k.lower() for k in sec.get("keywords", []))
            title_words = sec.get("title", "").lower()
            summary     = sec.get("summary", "").lower()
            score = (
                len(question_words & sec_kw) * 3
                + sum(1 for w in question_words if w in title_words) * 2
                + sum(1 for w in question_words if w in summary)
            )
            scored.append((score, sec))

        scored.sort(key=lambda x: -x[0])
        top = [s for _, s in scored[:2] if scored[0][0] > 0] or [sections[0]]

        for sec in top:
            start    = sec.get("char_start", 0)
            end      = sec.get("char_end", 8000)
            sec_text = full_text[start:end].strip()
            if sec_text:
                doc_chunks.append(
                    f"=== DOCUMENT: {entry['filename']} — {sec['title']} ===\n"
                    f"Section summary: {sec.get('summary', '')}\n\n"
                    f"{sec_text}"
                )

    if not doc_chunks:
        return None, "I found relevant documents but could not read their contents."

    # Step 3 — answer from document content
    answer_prompt = build_prompt(
        "You are a knowledgeable assistant for the Metallic Calender at Michelin US2.\n"
        "Answer the user's question using ONLY the document sections below.\n"
        "If the answer is not in the sections, say so and suggest where to look.\n"
        "Always cite which document and section your answer comes from.\n\n"
        "IMPORTANT RESPONSE STYLE:\n"
        "- Rewrite the answer as a short, practical troubleshooting flow for a person on the floor.\n"
        "- Use a logical progression: 1) what to check, 2) what to do if it happens, 3) what to do if it continues, 4) when to escalate.\n"
        "- Keep it natural and easy to follow, like a flow chart or checklist.\n"
        "- Do NOT paste raw text dumps or long document excerpts.\n"
        "- Summarize the action steps in plain language.\n"
        "- Include final follow-up actions such as marking product, documenting changes, or notifying the specialist.\n"
        "- End with: 'Source: <Document name> — <Section title>.'\n\n"
        f"USER QUESTION: {user_input}\n\n"
        f"DOCUMENT SECTIONS:\n" + "\n\n".join(doc_chunks) + "\n\n"
        "Respond in this format if the user is asking for troubleshooting/methodical steps:\n"
        "1. Check / symptom\n"
        "2. If this condition is seen -> action\n"
        "3. If it continues -> next step\n"
        "4. Escalate / final control step\n"
        "5. Document and verify\n"
        "If the user is asking for a general explanation rather than troubleshooting steps, provide a concise summary based on the document sections provided."
        "If the user is asking for something simple, such as a definition or a brief explanation, provide a concise and direct answer based on the document sections provided."
    )

    try:
        return None, llm_complete(answer_prompt, purpose="doc_answer")
    except Exception as e:
        logger.error("Doc answer LLM failed: %s", e)
        return None, "I found the relevant sections but encountered an error generating the answer."


def dispatch_doc_download(user_input: str, memory: list) -> tuple:
    """
    Identify and serve a document file for download.
    Returns (file_bytes, filename, pending_dict_or_None, response_text).
    Caller handles the actual download trigger.
    """
    entries = load_doc_index()

    if not entries:
        return None, None, None, (
            "No documents have been uploaded yet. "
            "Use the 📎 button to upload a file first."
        )

    index_summary = "\n".join([
        f"{i+1}. filename={e['filename']} | description={e.get('description','')}"
        + (f" | keywords={', '.join(e['keywords'][:12])}" if e.get("keywords") else "")
        for i, e in enumerate(entries)
    ])

    selection_prompt = (
        f"The user wants to download a document. They said: \"{user_input}\"\n\n"
        f"Available documents:\n{index_summary}\n\n"
        "Which document number (1-based) best matches?\n"
        "Return ONLY a single integer, or 0 if unclear. No explanation."
    )

    try:
        raw = llm_complete(selection_prompt, purpose="doc_download_selection").strip()
        idx = int(raw) - 1
    except Exception:
        idx = -1

    # Ambiguous — ask user to pick
    if idx < 0 or idx >= len(entries):
        lines = ["Which document would you like to download?\n"]
        for i, e in enumerate(entries, 1):
            folder = e.get("folder", "")
            sub    = e.get("subfolder", "")
            path   = f"{folder}/{sub}" if sub else folder
            lines.append(
                f"**{i}.** `{e['filename']}` — "
                f"{e.get('description', '')} *(📁 {path})*"
            )
        lines.append("\nReply with the number to download it.")
        pending = {
            "type":     "doc_download",
            "awaiting": "doc_selection",
            "entries":  entries,
        }
        return None, None, pending, "\n\n".join(lines)

    # Unambiguous — load and return bytes
    entry      = entries[idx]
    file_bytes = load_doc_file(entry)

    if not file_bytes:
        return None, None, None, (
            f"Found **{entry['filename']}** but could not read the file. "
            "It may have been uploaded before file saving was supported."
        )

    return file_bytes, entry["filename"], None, (
        f"⬇️ Downloading **{entry['filename']}** now."
    )