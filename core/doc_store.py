"""
core/doc_store.py
=================
Generic document store — upload, index, and retrieve reference documents.

Documents are stored in data/docs/ with a JSON index at data/doc_index.json.
LLM-based keyword and section indexing uses core/llm_client.py.

Reusable for any local bot project — no project-specific logic here.
"""

import os
import re
import json
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

logger = logging.getLogger("app.core.doc_store")

# ── Storage paths ─────────────────────────────────────────────────────────
_DATA_DIR      = Path(__file__).parent.parent / "data"
_DOC_INDEX     = _DATA_DIR / "doc_index.json"
_DOC_FILES_DIR = _DATA_DIR / "docs" / "files"
_DOC_TEXT_DIR  = _DATA_DIR / "docs" / "text"

# ── In-process cache ──────────────────────────────────────────────────────
_index_cache: list | None = None

MAX_TABULAR_ROWS = 100_000


def _strip_copy_suffix(filename: str) -> str:
	"""Strip browser copy suffixes like ' (1)', ' (2)' before the extension."""
	return re.sub(r'\s*\(\d+\)(?=\.[^.]+$)', '', filename)


# ── Index I/O ─────────────────────────────────────────────────────────────

def _ensure_dirs() -> None:
	_DOC_FILES_DIR.mkdir(parents=True, exist_ok=True)
	_DOC_TEXT_DIR.mkdir(parents=True, exist_ok=True)
	_DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_doc_index() -> list:
	"""Load doc index from disk. Returns empty list if none exists."""
	global _index_cache
	if _index_cache is not None:
		return _index_cache

	try:
		if _DOC_INDEX.exists():
			with open(_DOC_INDEX, "r", encoding="utf-8") as f:
				_index_cache = json.load(f)
			logger.info("Doc index loaded: %d documents", len(_index_cache))
		else:
			logger.info("No doc index found — starting fresh")
			_index_cache = []
	except Exception as e:
		logger.warning("Could not load doc index: %s", e)
		_index_cache = []

	return _index_cache


def save_doc_index(entries: list) -> bool:
	"""Save the full index list to disk and update cache."""
	global _index_cache
	try:
		_ensure_dirs()
		with open(_DOC_INDEX, "w", encoding="utf-8") as f:
			json.dump(entries, f, indent=2, ensure_ascii=False)
		_index_cache = entries
		logger.info("Doc index saved: %d documents", len(entries))
		return True
	except Exception as e:
		logger.error("Could not save doc index: %s", e)
		return False


def delete_document_entry(filename: str) -> int:
	"""Delete a document by exact filename and remove any stored extracted files."""
	if not filename or not filename.strip():
		return 0

	entries = load_doc_index()
	target = filename.strip()
	remaining = []
	removed = 0

	for entry in entries:
		if entry.get("filename", "").lower() == target.lower():
			removed += 1
			for key in ("file_path", "text_path"):
				rel_path = entry.get(key)
				if not rel_path:
					continue
				try:
					path = _DOC_FILES_DIR / rel_path if key == "file_path" else _DOC_TEXT_DIR / rel_path
					if path.exists():
						path.unlink()
				except Exception as exc:
					logger.warning("Could not delete document asset %s: %s", rel_path, exc)
		else:
			remaining.append(entry)

	if removed:
		save_doc_index(remaining)
		invalidate_index_cache()
		return removed
	return 0


def invalidate_index_cache() -> None:
	"""Force next load_doc_index() to re-read from disk."""
	global _index_cache
	_index_cache = None


# ── File I/O ──────────────────────────────────────────────────────────────

def save_doc_file(file_path: str, content_bytes: bytes) -> bool:
	"""
	Save raw uploaded file bytes.
	file_path is relative, e.g. 'Maintenance/Manuals/winch_manual.pdf'
	"""
	try:
		_ensure_dirs()
		dest = _DOC_FILES_DIR / file_path
		dest.parent.mkdir(parents=True, exist_ok=True)
		with open(dest, "wb") as f:
			f.write(content_bytes)
		logger.info("Doc file saved: %s", file_path)
		return True
	except Exception as e:
		logger.error("Could not save doc file %s: %s", file_path, e)
		return False


def save_doc_text(text_path: str, text: str) -> bool:
	"""Save extracted plain text for a document."""
	try:
		_ensure_dirs()
		dest = _DOC_TEXT_DIR / text_path
		dest.parent.mkdir(parents=True, exist_ok=True)
		with open(dest, "w", encoding="utf-8") as f:
			f.write(text)
		logger.info("Doc text saved: %s", text_path)
		return True
	except Exception as e:
		logger.error("Could not save doc text %s: %s", text_path, e)
		return False


def load_doc_text(entry: dict) -> str:
	"""Load extracted plain text for a doc index entry."""
	text_path = entry.get("text_path") or entry.get("text_filename", "")
	try:
		dest = _DOC_TEXT_DIR / text_path
		with open(dest, "r", encoding="utf-8") as f:
			return f.read()
	except Exception as e:
		logger.error("Could not load doc text %s: %s", text_path, e)
		return ""


def load_doc_file(entry: dict) -> bytes:
	"""Load raw file bytes for a doc index entry."""
	file_path = entry.get("file_path", "")
	if not file_path:
		return b""
	try:
		dest = _DOC_FILES_DIR / file_path
		with open(dest, "rb") as f:
			return f.read()
	except Exception as e:
		logger.error("Could not load doc file %s: %s", file_path, e)
		return b""


# ── Text extraction ───────────────────────────────────────────────────────

def extract_text(filename: str, file_bytes: bytes) -> str:
	"""Route to the correct extractor based on file extension."""
	ext = filename.rsplit(".", 1)[-1].lower()
	if ext == "pdf":
		return _extract_pdf(file_bytes)
	elif ext == "docx":
		return _extract_docx(file_bytes)
	elif ext == "doc":
		return _extract_doc(file_bytes)
	elif ext in ("xlsx", "xls"):
		return _extract_xlsx(file_bytes)
	elif ext == "csv":
		return _extract_csv(file_bytes)
	elif ext in ("txt", "md"):
		try:
			return file_bytes.decode("utf-8")
		except Exception:
			return file_bytes.decode("latin-1", errors="replace")
	else:
		logger.warning("Unsupported file type for extraction: %s", ext)
		return ""


def _extract_doc(file_bytes: bytes) -> str:
	try:
		from legacy_doc import extract_text as legacy_extract
		result = legacy_extract(file_bytes)
		return result.text or ""
	except Exception as e:
		logger.error("DOC (legacy) extraction failed: %s", e)
		return ""


def _extract_pdf(file_bytes: bytes) -> str:
	try:
		import pypdf
		import io
		reader = pypdf.PdfReader(io.BytesIO(file_bytes))
		pages  = [p.extract_text().strip() for p in reader.pages if p.extract_text()]
		return "\n\n".join(pages)
	except Exception as e:
		logger.error("PDF extraction failed: %s", e)
		return ""


def _extract_docx(file_bytes: bytes) -> str:
	try:
		import docx
		import io
		doc        = docx.Document(io.BytesIO(file_bytes))
		paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
		return "\n\n".join(paragraphs)
	except Exception as e:
		logger.error("DOCX extraction failed: %s", e)
		return ""


def _extract_xlsx(file_bytes: bytes) -> str:
	"""
	Generate a human-readable schema summary for keyword indexing.
	Does NOT dump all rows — just column names, row counts, and sample values.
	"""
	try:
		import io
		xl     = pd.ExcelFile(io.BytesIO(file_bytes))
		chunks = []
		for sheet_name in xl.sheet_names:
			df        = xl.parse(sheet_name)
			row_count = len(df)
			col_count = len(df.columns)
			chunks.append(
				f"Sheet: {sheet_name}  ({row_count:,} rows, {col_count} columns)"
			)
			chunks.append(f"Columns: {', '.join(str(c) for c in df.columns)}")
			sample_lines = []
			for col in df.columns[:15]:
				try:
					vals = df[col].dropna().unique()[:5].tolist()
					sample_lines.append(f"  {col}: {vals}")
				except Exception:
					pass
			if sample_lines:
				chunks.append("Sample values:\n" + "\n".join(sample_lines))
			chunks.append("")
		return "\n".join(chunks)
	except Exception as e:
		logger.error("XLSX extraction failed: %s", e)
		return ""


def _extract_csv(file_bytes: bytes) -> str:
	"""
	Generate a human-readable schema summary for keyword indexing.
	Same pattern as xlsx — schema and samples only.
	"""
	try:
		import io
		df        = pd.read_csv(io.BytesIO(file_bytes))
		row_count = len(df)
		col_count = len(df.columns)
		chunks    = [
			f"CSV File  ({row_count:,} rows, {col_count} columns)",
			f"Columns: {', '.join(str(c) for c in df.columns)}",
			"Sample values:",
		]
		for col in df.columns[:15]:
			try:
				vals = df[col].dropna().unique()[:5].tolist()
				chunks.append(f"  {col}: {vals}")
			except Exception:
				pass
		return "\n".join(chunks)
	except Exception as e:
		logger.error("CSV extraction failed: %s", e)
		return ""


# ── Document chunking ─────────────────────────────────────────────────────

def chunk_text(text: str, max_sections: int = 15) -> list:
	"""
	Split document text into logical sections.
	Tries header detection first, falls back to fixed-size chunks.
	Returns list of dicts: {chunk_index, text, char_start, char_end}
	"""
	total_len = len(text)

	header_pattern = re.compile(
		r'\n(?='
		r'(?:Chapter\s+\d+)'
		r'|(?:Appendix\s+[A-Z])'
		r'|(?:\d+\s*[-\u2013]\s*[A-Z])'
		r'|(?:CHAPTER\s+\d+)'
		r'|(?:Section\s+\d+)'
		r')',
		re.IGNORECASE,
	)

	splits = list(header_pattern.finditer(text))

	if len(splits) >= 2:
		positions    = [0] + [m.start() for m in splits] + [total_len]
		raw_sections = []
		for i in range(len(positions) - 1):
			chunk_text_ = text[positions[i]:positions[i + 1]].strip()
			if len(chunk_text_) > 200:
				raw_sections.append({
					"text":       chunk_text_,
					"char_start": positions[i],
					"char_end":   positions[i + 1],
				})

		# Merge down to max_sections if needed
		while len(raw_sections) > max_sections:
			min_idx = min(
				range(len(raw_sections) - 1),
				key=lambda i: len(raw_sections[i]["text"]),
			)
			raw_sections[min_idx]["char_end"] = raw_sections[min_idx + 1]["char_end"]
			raw_sections[min_idx]["text"]     = text[
				raw_sections[min_idx]["char_start"]:raw_sections[min_idx]["char_end"]
			].strip()
			raw_sections.pop(min_idx + 1)

	else:
		chunk_size   = max(3000, total_len // max_sections)
		raw_sections = []
		start        = 0

		while start < total_len and len(raw_sections) < max_sections:
			end = min(start + chunk_size, total_len)
			if end < total_len:
				bp = text.rfind("\n\n", start, end)
				if bp == -1:
					bp = text.rfind("\n", start, end)
				if bp == -1:
					bp = end
			else:
				bp = total_len

			chunk = text[start:bp].strip()
			if chunk:
				raw_sections.append({
					"text":       chunk,
					"char_start": start,
					"char_end":   bp,
				})
			start = bp

	sections = []
	for i, s in enumerate(raw_sections):
		sections.append({
			"chunk_index": i,
			"text":        s["text"],
			"char_start":  s["char_start"],
			"char_end":    s["char_end"],
		})

	logger.info("Document chunked into %d sections", len(sections))
	return sections


# ── LLM-based indexing ────────────────────────────────────────────────────

def index_sections(filename: str, description: str,
				   sections: list, llm_fn) -> list:
	"""
	Generate title/keywords/summary for each section via LLM.
	llm_fn is a callable: llm_fn(prompt, purpose) -> str
	Returns sections list with metadata added.
	"""
	indexed = []
	for s in sections:
		text_sample = s["text"][:2500]
		prompt = (
			f"You are indexing a section of a technical document.\n\n"
			f"Document: {filename}\n"
			f"Description: {description}\n\n"
			f"Section content:\n{text_sample}\n\n"
			"Return ONLY valid JSON — no markdown, no backticks:\n"
			'{\n'
			'  "title": "Short descriptive title (max 60 chars)",\n'
			'  "keywords": ["keyword1", "keyword2", ...],\n'
			'  "summary": "One sentence: what this section covers (max 150 chars)"\n'
			'}\n\n'
			"Keywords: 8-15 specific terms a user might say when asking about this section."
		)
		try:
			raw    = llm_fn(prompt, "doc_keyword_gen")
			raw    = raw.strip().replace("```json", "").replace("```", "").strip()
			parsed = json.loads(raw)
			indexed.append({
				"chunk_index": s["chunk_index"],
				"char_start":  s["char_start"],
				"char_end":    s["char_end"],
				"title":       str(parsed.get("title", f"Section {s['chunk_index'] + 1}"))[:60],
				"keywords":    [str(k).strip() for k in parsed.get("keywords", []) if k][:15],
				"summary":     str(parsed.get("summary", ""))[:150],
				"char_count":  s["char_end"] - s["char_start"],
			})
			logger.info("Section %d indexed: %s", s["chunk_index"], indexed[-1]["title"])
		except Exception as e:
			logger.warning("Section %d indexing failed: %s", s["chunk_index"], e)
			indexed.append({
				"chunk_index": s["chunk_index"],
				"char_start":  s["char_start"],
				"char_end":    s["char_end"],
				"title":       f"Section {s['chunk_index'] + 1}",
				"keywords":    [],
				"summary":     "",
				"char_count":  s["char_end"] - s["char_start"],
			})
	return indexed


def generate_doc_overview(filename: str, description: str,
						  sections: list, llm_fn) -> str:
	"""Generate a high-level document summary from all section summaries."""
	section_lines = "\n".join([
		f"  - {s['title']}: {s['summary']}"
		for s in sections if s.get("summary")
	])
	prompt = (
		f"You are indexing a reference document.\n\n"
		f"Filename: {filename}\n"
		f"Description: {description}\n\n"
		f"Sections:\n{section_lines}\n\n"
		"Write a 2-3 sentence overview: what this document is, what it covers, "
		"and when a user should ask questions referencing it.\n"
		"Start with 'This document is...'\n"
		"Return ONLY the summary text."
	)
	try:
		overview = llm_fn(prompt, "doc_keyword_gen")
		return overview.strip()[:600]
	except Exception as e:
		logger.warning("Doc overview generation failed: %s", e)
		return f"{filename}: {description}"


def build_doc_keyword_context(entries: list) -> str:
	"""
	Build a compact doc summary for injection into LLM prompts.
	Lets the router know what documents exist.
	"""
	if not entries:
		return ""
	lines = ["AVAILABLE REFERENCE DOCUMENTS:"]
	for e in entries:
		folder   = e.get("folder", "")
		sub      = e.get("subfolder", "")
		location = f"{folder}/{sub}" if sub else folder
		kw_str   = ", ".join(e.get("keywords", [])[:15]) or "no keywords"
		lines.append(
			f"- {e['filename']} ({location}): "
			f"{e.get('description', '')} | Keywords: {kw_str}"
		)
	return "\n".join(lines)

# ── Tabular file support ──────────────────────────────────────────────────

def _load_tabular_sheets(file_bytes: bytes, filename: str) -> tuple:
    """
    Load all sheets from an Excel or CSV file as a dict of DataFrames.
    Enforces MAX_TABULAR_ROWS total via proportional truncation.

    Returns:
        sheets        — dict of {sheet_name: pd.DataFrame}
        truncated     — bool, True if any rows were dropped
        original_rows — total row count before truncation
    """
    import io as _io
    ext    = filename.rsplit(".", 1)[-1].lower()
    sheets = {}

    try:
        if ext == "csv":
            df = pd.read_csv(_io.BytesIO(file_bytes))
            sheets[filename.rsplit(".", 1)[0]] = df
        else:
            xl = pd.ExcelFile(_io.BytesIO(file_bytes))
            for sheet_name in xl.sheet_names:
                try:
                    sheets[sheet_name] = xl.parse(sheet_name)
                except Exception as e:
                    logger.warning("Could not parse sheet '%s': %s", sheet_name, e)
    except Exception as e:
        logger.error("_load_tabular_sheets failed for %s: %s", filename, e)
        return {}, False, 0

    original_rows = sum(len(df) for df in sheets.values())
    truncated     = False

    if original_rows > MAX_TABULAR_ROWS and original_rows > 0:
        truncated  = True
        new_sheets = {}
        for name, df in sheets.items():
            sheet_rows = len(df)
            allowed    = max(
                int(sheet_rows / original_rows * MAX_TABULAR_ROWS),
                min(100, sheet_rows),
            )
            new_sheets[name] = df.head(allowed)
        sheets = new_sheets
        logger.warning(
            "%s truncated from %d to %d rows",
            filename, original_rows, MAX_TABULAR_ROWS,
        )

    return sheets, truncated, original_rows


def _normalize_sheets(sheets: dict) -> tuple:
    """
    If all sheets share the same column structure, merge into a single
    DataFrame with a '_Sheet' column identifying the source.

    Returns:
        normalized — dict (single key '__merged__' if merged, else original)
        was_merged — bool
        merge_info — human-readable string
    """
    if len(sheets) <= 1:
        return sheets, False, ""

    def _col_key(df):
        return tuple(sorted(str(c).strip().lower() for c in df.columns))

    schema_groups = {}
    for name, df in sheets.items():
        schema_groups.setdefault(_col_key(df), []).append(name)

    if len(schema_groups) == 1:
        existing_cols = set(str(c).strip() for c in list(sheets.values())[0].columns)
        sheet_col     = "_Source_Sheet" if "_Sheet" in existing_cols else "_Sheet"

        frames = []
        for name, df in sheets.items():
            tagged = df.copy()
            tagged.insert(0, sheet_col, name)
            frames.append(tagged)

        merged     = pd.concat(frames, ignore_index=True)
        merge_info = (
            f"All {len(sheets)} sheets merged into one table "
            f"({len(merged):,} rows). Sheet names in `{sheet_col}` column."
        )
        logger.info("Sheets merged: %s", merge_info)
        return {"__merged__": merged}, True, merge_info

    merge_info = "Sheets have different column structures — keeping separate."
    logger.info("Sheets NOT merged: %s", merge_info)
    return sheets, False, merge_info


def save_doc_dataframe(data_path: str, sheets: dict) -> bool:
    """
    Save all sheets as a JSON dict {sheet_name: [records...]} for querying.
    """
    try:
        _ensure_dirs()
        serialisable = {
            name: json.loads(df.to_json(orient="records", date_format="iso"))
            for name, df in sheets.items()
        }
        dest = _DOC_FILES_DIR / data_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(serialisable, f, ensure_ascii=False)
        total_rows = sum(len(df) for df in sheets.values())
        logger.info(
            "Tabular data saved: %s (%d sheets, %d rows)",
            data_path, len(sheets), total_rows,
        )
        return True
    except Exception as e:
        logger.error("Could not save tabular data %s: %s", data_path, e)
        return False


def load_doc_dataframe(entry: dict) -> dict:
    """
    Load structured tabular data for a doc index entry.
    Returns dict of {sheet_name: pd.DataFrame}, empty dict on failure.
    """
    data_path = entry.get("data_path")
    if not data_path:
        return {}
    try:
        dest = _DOC_FILES_DIR / data_path
        with open(dest, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {name: pd.DataFrame(records) for name, records in raw.items()}
    except Exception as e:
        logger.error("Could not load tabular data %s: %s", data_path, e)
        return {}
	
def find_parts_inventory_entry() -> dict | None:
    """Return the doc index entry for the parts inventory file, or None."""
    entries = load_doc_index()
    for e in entries:
        fn   = e.get("filename", "").lower()
        desc = e.get("description", "").lower()
        kws  = [k.lower() for k in e.get("keywords", [])]
        if (
            "parts" in fn
            or ("parts" in desc and ("inventory" in desc or "location" in desc))
            or ("parts" in kws and "inventory" in kws)
        ):
            return e
    return None


def append_parts_record(entry: dict, record: dict, columns: list) -> tuple:
    """
    Append a new row to the Parts Inventory Excel in the doc store.
    Rebuilds the data_path JSON cache so queries immediately see the new row.
    Returns (success: bool, message: str).
    """
    import io as _io

    file_path = entry.get("file_path")
    if not file_path:
        return False, "No file_path in doc index entry."

    # Load raw bytes
    try:
        file_bytes = load_doc_file(entry)
        if not file_bytes:
            return False, "Could not load the parts inventory file."
    except Exception as e:
        logger.error("append_parts_record load failed: %s", e)
        return False, f"Could not load the parts inventory file: {e}"

    # Append the row with openpyxl
    try:
        from openpyxl import load_workbook

        wb         = load_workbook(_io.BytesIO(file_bytes))
        sheet_name = "Parts Inventory" if "Parts Inventory" in wb.sheetnames else wb.sheetnames[0]
        ws         = wb[sheet_name]

        next_row = ws.max_row + 1
        for r in range(2, ws.max_row + 2):
            if ws.cell(row=r, column=1).value is None:
                next_row = r
                break

        for col_idx, col_name in enumerate(columns, start=1):
            val = record.get(col_name, "")
            ws.cell(row=next_row, column=col_idx, value=val if val else None)

        buf = _io.BytesIO()
        wb.save(buf)
        updated_bytes = buf.getvalue()

    except Exception as e:
        logger.error("append_parts_record openpyxl error: %s", e)
        return False, f"Error writing to Excel: {e}"

    # Save updated bytes back
    try:
        dest = _DOC_FILES_DIR / file_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as f:
            f.write(updated_bytes)
    except Exception as e:
        logger.error("append_parts_record save failed: %s", e)
        return False, f"Record built but save failed: {e}"

    # Rebuild data_path JSON cache
    try:
        sheets, _trunc, _orig = _load_tabular_sheets(updated_bytes, entry["filename"])
        if sheets:
            sheets, _merged, _info = _normalize_sheets(sheets)
            save_doc_dataframe(entry["data_path"], sheets)

            entries = load_doc_index()
            for e in entries:
                if e.get("file_path") == file_path:
                    e["sheet_meta"] = [
                        {
                            "name":    sname,
                            "rows":    len(df),
                            "cols":    len(df.columns),
                            "columns": [str(c) for c in df.columns],
                            "merged":  _merged,
                        }
                        for sname, df in sheets.items()
                    ]
                    break
            save_doc_index(entries)
    except Exception as e:
        logger.warning("Cache rebuild after append failed (non-fatal): %s", e)

    # Regenerate keywords
    try:
        text_summary = _extract_xlsx(updated_bytes)
        if text_summary:
            from core.llm_client import llm_complete
            import json as _json
            prompt = (
                f"You are indexing a document for a manufacturing AI assistant.\n\n"
                f"Document: {entry['filename']}\n"
                f"Description: {entry.get('description', '')}\n"
                f"Content:\n{text_summary[:4000]}\n\n"
                "Return ONLY valid JSON:\n"
                '{\n  "keywords": ["keyword1", "keyword2", ...]\n}\n'
                "10-20 specific terms a user might say when asking about this doc."
            )
            raw      = llm_complete(prompt, purpose="doc_keyword_gen")
            raw      = raw.strip().replace("```json", "").replace("```", "").strip()
            parsed   = _json.loads(raw)
            keywords = [str(k).strip() for k in parsed.get("keywords", []) if k][:20]
            if keywords:
                entries = load_doc_index()
                for e in entries:
                    if e.get("file_path") == file_path:
                        e["keywords"] = keywords
                        break
                save_doc_index(entries)
    except Exception as e:
        logger.warning("Keyword regen after append failed (non-fatal): %s", e)

    logger.info("Parts record appended to %s, row %d", file_path, next_row)
    return True, f"Saved to row {next_row}."	