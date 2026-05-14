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

logger = logging.getLogger(__name__)

# ── Storage paths ─────────────────────────────────────────────────────────
_DATA_DIR      = Path(__file__).parent.parent / "data"
_DOC_INDEX     = _DATA_DIR / "doc_index.json"
_DOC_FILES_DIR = _DATA_DIR / "docs" / "files"
_DOC_TEXT_DIR  = _DATA_DIR / "docs" / "text"

# ── In-process cache ──────────────────────────────────────────────────────
_index_cache: list | None = None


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
    try:
        import io
        dfs    = pd.read_excel(io.BytesIO(file_bytes), sheet_name=None)
        chunks = []
        for sheet_name, df in dfs.items():
            chunks.append(f"Sheet: {sheet_name}")
            chunks.append(df.to_string(index=False))
        return "\n\n".join(chunks)
    except Exception as e:
        logger.error("XLSX extraction failed: %s", e)
        return ""


def _extract_csv(file_bytes: bytes) -> str:
    try:
        import io
        df = pd.read_csv(io.BytesIO(file_bytes))
        return df.to_string(index=False)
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