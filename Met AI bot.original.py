from concurrent.futures import ThreadPoolExecutor

from dash import Dash, html, dcc, Input, Output, State, no_update
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
from datetime import date, datetime
import json
import os
import sys
import re
import traceback
import logging

from bot_core import ui as ui_module
from bot_core import routing as routing_module
from bot_core import reports as reports_module
from bot_core import postgres_handlers as pg_handlers_module
from bot_core import exports as exports_module
from bot_core import data_access, llm_tools
from bot_core import sandbox as sandbox_module
from bot_core import memory_store

app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
server = app.server

try:
	import dataiku
except Exception:
	dataiku = None

LIB_DIR = os.path.join(os.path.dirname(__file__), "Libraries")
if LIB_DIR not in sys.path:
	sys.path.insert(0, LIB_DIR)


# ---------------------------------------------------------------------------
# Structured logging — writes to both console and a rotating log file so
# errors are queryable after the fact instead of vanishing into stdout.
# ---------------------------------------------------------------------------
logger = logging.getLogger("mcal_bot")
logger.setLevel(logging.DEBUG)

_fmt = logging.Formatter(
	"%(asctime)s | %(levelname)-8s | %(funcName)s | %(message)s",
	datefmt="%Y-%m-%d %H:%M:%S",
)

# Console handler always works — this is your baseline
_console_handler = logging.StreamHandler()
_console_handler.setLevel(logging.INFO)
_console_handler.setFormatter(_fmt)
logger.addHandler(_console_handler)

# File handler — try writable paths in order, skip if none work.
# DSS webapp scripts run from the install dir which is read-only,
# so we try /tmp first, then the script dir as a fallback.
from logging.handlers import RotatingFileHandler

_file_handler = None
for _candidate_dir in [
	os.path.join("/tmp", "mcal_bot_logs"),
	os.path.join(os.path.expanduser("~"), "mcal_bot_logs"),
	os.path.join(os.path.dirname(__file__), "logs"),
]:
	try:
		os.makedirs(_candidate_dir, exist_ok=True)
		_file_handler = RotatingFileHandler(
			os.path.join(_candidate_dir, "mcal_bot.log"),
			maxBytes=5 * 1024 * 1024,   # 5 MB per file
			backupCount=3,               # retains .log, .log.1, .log.2, .log.3
			encoding="utf-8",
		)
		_file_handler.setLevel(logging.DEBUG)
		_file_handler.setFormatter(_fmt)
		logger.addHandler(_file_handler)
		logger.info("File logging active (rotating): %s", _candidate_dir)
		break
	except (PermissionError, OSError):
		continue

if _file_handler is None:
	logger.warning("File logging unavailable — all writable paths failed. Console only.")


# ---------------------------------------------------------------------------
# Shared library imports
# ---------------------------------------------------------------------------
try:
	from cq_report_lib import (
		load_data,
		MICHELIN_NAVY as NAVY,
		MICHELIN_YELLOW as YELLOW,
		MICHELIN_GRAY as GRAY,
		MICHELIN_WHITE as WHITE,
		ALL_CREWS,
		_apply_filters,
		_filter_rolls,
		_period_label,
		_build_bar_chart,
		_build_kg_bar_chart,
		_build_cq20_target_chart,
		_build_crew_trend_chart,
		_ser_sort_key,
		_dominant_crew,
		_crew_summary_str,
		OVERALL_CQ20_TARGET,
		COLOR_GOOD,
		COLOR_BAD,
	)
	CQ_LIB_READY = True
	logger.info("cq_report_lib loaded successfully")
except Exception as e:
	logger.warning(f"Shared library not available: {e}")
	CQ_LIB_READY = False
	NAVY = "#003A70"
	YELLOW = "#FFCC00"
	GRAY = "#9EA3B0"
	WHITE = "#FFFFFF"
	ALL_CREWS = [1, 2, 3, 4]
	OVERALL_CQ20_TARGET = 1.53
	COLOR_GOOD = "#28A745"
	COLOR_BAD = "#D9534F"

	def load_data():
		return pd.DataFrame(), pd.DataFrame(), {
			"cq_to_ser_count": {},
			"cq_to_ser_length": {},
			"cq_to_ser_kgs": {},
			"all_cq_codes": [],
			"cq_to_roll_count": {},
			"cq_to_roll_length": {},
			"cq_to_roll_kgs": {},
		}

	def _apply_filters(df, years, months, crews, families):
		return df.copy()

	def _filter_rolls(df, ser_ids=None, years=None, months=None, crews=None, families=None):
		return df.copy()

	def _period_label(years, months):
		return "Local test period"

	def _build_bar_chart(*args, **kwargs):
		return None

	def _build_kg_bar_chart(*args, **kwargs):
		return None

	def _build_cq20_target_chart(*args, **kwargs):
		return None

	def _build_crew_trend_chart(*args, **kwargs):
		return None

	def _ser_sort_key(*args, **kwargs):
		return 0

	def _dominant_crew(*args, **kwargs):
		return "N/A"

	def _crew_summary_str(*args, **kwargs):
		return "Crew data unavailable"


# ---------------------------------------------------------------------------
# Theme constants
# ---------------------------------------------------------------------------
DARK_BG = "#0F1117"
PANEL_BG = "#1A1D27"
INPUT_BG = "#22263A"
BORDER_COL = "#2E3354"
BOT_NAME = "MCal AI Assistant"
MAX_TABULAR_ROWS = 100_000

FOLDER_STRUCTURE = {
	"Maintenance": ["Manuals", "Notes", "Work Methods"],
	"Personnel":   [],
	"Production":  [],
	"Quality":     [],
}

LOCAL_MODE = dataiku is None
LOCAL_MODE_NOTE = (
	"Running locally via Dataiku API. All features are available."
	if not (dataiku is None)
	else "Connected to Dataiku remotely via API key. Full functionality enabled."
)

# ---------------------------------------------------------------------------
# Bot persistent memory — read/write to Dataiku Managed Folder
# ---------------------------------------------------------------------------
NOTIFICATION_CHANNEL_ID = "michelin"
NOTIFICATION_EMAIL      = "Wyatt.Edgar@michelin.com"
_BOT_MEMORY_FOLDER   = "MCAL_BOT_MEMORY"
_BOT_MEMORY_FILE     = "bot_memory.json"
_BOT_MEMORY_FALLBACK = "/tmp/mcal_bot_memory.json"
_BOT_MEMORY_BACKUP_FOLDER = "MCAL_BOT_MEMORY_BAKUP"

_BOT_DOCS_FOLDER     = "MCAL_BOT_DOCS"
_DOC_INDEX_FILE      = "doc_index.json"
_doc_index_cache     = None

def _load_bot_memory() -> list:
	return memory_store.load_bot_memory(
		dataiku, _BOT_MEMORY_FOLDER, _BOT_MEMORY_FILE, _BOT_MEMORY_FALLBACK, logger
	)

def _backup_bot_memory(payload: bytes, keep_last: int = 20) -> None:
	return memory_store.backup_bot_memory(
		payload, dataiku, _BOT_MEMORY_BACKUP_FOLDER, logger, keep_last
	)

def _save_bot_memory(entries: list) -> bool:
	return memory_store.save_bot_memory(
		entries,
		dataiku,
		_BOT_MEMORY_FOLDER,
		_BOT_MEMORY_FILE,
		_BOT_MEMORY_FALLBACK,
		logger,
		_BOT_MEMORY_BACKUP_FOLDER,
	)


def _bot_memory_context_str() -> str:
	return memory_store.format_memory_context(_load_bot_memory())

def _doc_keyword_context_str() -> str:
	"""Build a compact document summary for injection into system context.
	Lets the router and all LLM calls know what documents exist and their topics.
	"""
	entries = _load_doc_index()
	if not entries:
		return ""
	lines = ["AVAILABLE REFERENCE DOCUMENTS (route to DOC_LOOKUP if user asks about these topics):"]
	for e in entries:
		filename    = e.get("filename", "unknown")
		description = e.get("description", "")
		keywords    = e.get("keywords", [])
		folder      = e.get("folder", "")
		subfolder   = e.get("subfolder", "")
		location    = f"{folder}/{subfolder}" if subfolder else folder
		kw_str      = ", ".join(keywords[:15]) if keywords else "no keywords indexed"
		lines.append(
			f"- {filename} ({location}): {description} | Keywords: {kw_str}"
		)
	return "\n".join(lines)

def _build_system_context() -> str:
	lines = [f"You are {BOT_NAME}, an AI production assistant for the Metallic Calender at Michelin US2."]
	mem_str = _bot_memory_context_str()
	if mem_str:
		lines.append(mem_str)

	doc_str = _doc_keyword_context_str()    
	if doc_str:                              
		lines.append(doc_str)	
	
	return "\n".join(lines) + "\n\n"

def _build_prompt(*sections: str) -> str:
	"""Always prepend system context. Pass additional prompt sections as args.
	Use this for every _llm_complete() call to ensure memory is always injected.
	Example:
		prompt = _build_prompt(
			"You are a scheduling assistant...",
			f"User asked: {user_input}",
			f"Data: {data_str}",
		)
	"""
	return _build_system_context() + "\n\n".join(sections)

def _send_notification_email(subject: str, body: str) -> None:
	import smtplib
	import ssl
	from email.mime.text import MIMEText
	from email.mime.multipart import MIMEMultipart

	SMTP_HOST    = "notesgweur.michelin.com"
	SMTP_PORT    = 465
	FROM_ADDRESS = "Wyatt.Edgar@michelin.com"
	SMTP_USER    = "E014683"

	try:
		if dataiku is None:
			logger.info("Local mode — skipping notification email: %s", subject)
			return

		# Pull password from Dataiku user secrets — same pattern as PiData
		client    = dataiku.api_client()
		auth_info = client.get_auth_info(with_secrets=True)

		smtp_pass = None
		smtp_user = None

		for secret in auth_info["secrets"]:
			if secret["key"] == "adgroup/E014683":
				smtp_pass = secret["value"]
				smtp_user = "E014683"
				break

		if not smtp_pass:
			logger.warning("Notification email failed: SMTP secret not found in user credentials")
			return

		msg = MIMEMultipart()
		msg["From"]    = FROM_ADDRESS
		msg["To"]      = NOTIFICATION_EMAIL
		msg["Subject"] = subject
		msg.attach(MIMEText(body, "plain"))

		context = ssl.create_default_context()
		with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context) as server:
			server.login(smtp_user, smtp_pass)
			server.send_message(msg)

		logger.info("Notification email sent: %s", subject)

	except Exception as e:
		logger.warning("Notification email failed (non-fatal): %s", e)

def _generate_doc_keywords(filename: str, description: str, extracted_text: str) -> tuple:
	"""Generate keywords + one-line summary for a document.
	Returns (keywords_list, summary_string).
	"""
	text_sample = extracted_text[:4000]

	prompt = (
		f"You are indexing a document for a manufacturing AI assistant.\n\n"
		f"Document: {filename}\n"
		f"Description: {description}\n"
		f"Content (first 4000 chars):\n{text_sample}\n\n"
		"Return ONLY valid JSON — no explanation, no markdown, no backticks:\n"
		'{\n'
		'  "keywords": ["keyword1", "keyword2", ...],\n'
		'  "summary": "One sentence describing what this doc covers and when to use it"\n'
		'}\n\n'
		"Rules:\n"
		"- keywords: 10-20 specific terms a user might say when asking about this doc\n"
		"  (machine names, part names, procedures, measurements, error codes, etc.)\n"
		"- summary: max 120 chars, factual, describes subject and use case\n"
		"- Avoid generic standalone keywords like 'document', 'manual', 'procedure'"
	)

	try:
		raw = _llm_complete(prompt, purpose="doc_keyword_gen")
		raw = raw.strip().replace("```json", "").replace("```", "").strip()
		parsed = json.loads(raw)
		keywords = [str(k).strip() for k in parsed.get("keywords", []) if k][:20]
		summary  = str(parsed.get("summary", "")).strip()[:120]
		logger.info("Keywords generated for %s: %s", filename, keywords)
		return keywords, summary
	except Exception as e:
		logger.warning("Keyword generation failed for %s: %s", filename, e)
		return [], ""

def _chunk_text_into_sections(text: str, max_sections: int = 15) -> list:
	"""
	Split document text into logical sections.
	Tries to detect real headers first, falls back to fixed-size chunks.
	Returns list of dicts with chunk_index, text, char_start, char_end.
	"""
	total_len = len(text)

	# Try to detect section headers common in technical manuals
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
		# Real headers found — split on them
		positions = [0] + [m.start() for m in splits] + [total_len]
		raw_sections = []
		for i in range(len(positions) - 1):
			chunk_text = text[positions[i]:positions[i + 1]].strip()
			if len(chunk_text) > 200:
				raw_sections.append({
					"text":       chunk_text,
					"char_start": positions[i],
					"char_end":   positions[i + 1],
				})

		# If too many sections, merge shortest adjacent pairs down to max
		while len(raw_sections) > max_sections:
			# Find the shortest section and merge it with its neighbour
			min_idx = min(
				range(len(raw_sections) - 1),
				key=lambda i: len(raw_sections[i]["text"]),
			)
			raw_sections[min_idx]["char_end"]   = raw_sections[min_idx + 1]["char_end"]
			raw_sections[min_idx]["text"]        = text[
				raw_sections[min_idx]["char_start"]:raw_sections[min_idx]["char_end"]
			].strip()
			raw_sections.pop(min_idx + 1)

	else:
		# No headers found — divide into equal fixed-size chunks
		chunk_size = max(3000, total_len // max_sections)
		raw_sections = []
		start = 0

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

			chunk_text = text[start:bp].strip()
			if chunk_text:
				raw_sections.append({
					"text":       chunk_text,
					"char_start": start,
					"char_end":   bp,
				})
			start = bp

	# Add chunk_index and drop the text (stored separately by char offset)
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


def _index_document_sections(filename: str, description: str, sections: list) -> list:
	"""
	For each section, call the LLM to generate a title, keywords, and summary.
	Returns sections list with metadata added (text key removed — stored by offset).
	"""
	indexed = []

	for s in sections:
		text_sample = s["text"][:2500]  # enough for good indexing, not token-expensive

		prompt = (
			f"You are indexing a section of a technical document for a manufacturing AI assistant.\n\n"
			f"Document: {filename}\n"
			f"Overall description: {description}\n\n"
			f"Section content (first 2500 chars):\n{text_sample}\n\n"
			"Return ONLY valid JSON — no explanation, no markdown, no backticks:\n"
			'{\n'
			'  "title": "Short descriptive title for this section (max 60 chars)",\n'
			'  "keywords": ["keyword1", "keyword2", ...],\n'
			'  "summary": "One sentence: what this section covers and when to use it (max 150 chars)"\n'
			'}\n\n'
			"Rules for keywords: 8-15 specific terms a user might say when asking about "
			"this section — parameter names, error codes, procedure names, component names. "
			"Avoid generic words like 'section', 'chapter', 'manual'."
		)

		try:
			raw    = _llm_complete(prompt, purpose="doc_keyword_gen")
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
			logger.info(
				"Section %d indexed: %s",
				s["chunk_index"],
				indexed[-1]["title"],
			)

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


def _generate_doc_overview(filename: str, description: str, sections: list) -> str:
	"""
	Generate a high-level summary of the entire document from all section summaries.
	This becomes the bot's understanding of what the doc is and how to use it.
	"""
	section_lines = "\n".join([
		f"  - {s['title']}: {s['summary']}"
		for s in sections if s.get("summary")
	])

	prompt = (
		f"You are a manufacturing AI assistant. You have just indexed a reference document.\n\n"
		f"Filename: {filename}\n"
		f"User description: {description}\n\n"
		f"Sections found:\n{section_lines}\n\n"
		"Write a 2-3 sentence overview that covers:\n"
		"1. What this document is\n"
		"2. What topics it covers across all sections\n"
		"3. When a user should ask questions that reference this document\n\n"
		"Be specific and practical. Start with 'This document is...'\n"
		"Return ONLY the summary text. No JSON, no bullet points, no formatting."
	)

	try:
		overview = _llm_complete(prompt, purpose="doc_keyword_gen")
		return overview.strip()[:600]
	except Exception as e:
		logger.warning("Doc overview generation failed: %s", e)
		return f"{filename}: {description}"

# ---------------------------------------------------------------------------
# Document text extraction
# ---------------------------------------------------------------------------
def _extract_text_from_pdf(file_bytes: bytes) -> str:
	try:
		import pypdf
		import io
		reader = pypdf.PdfReader(io.BytesIO(file_bytes))
		pages = []
		for page in reader.pages:
			text = page.extract_text()
			if text:
				pages.append(text.strip())
		return "\n\n".join(pages)
	except Exception as e:
		logger.error("PDF extraction failed: %s", e)
		return ""


def _extract_text_from_docx(file_bytes: bytes) -> str:
	try:
		import docx
		import io
		doc = docx.Document(io.BytesIO(file_bytes))
		paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
		return "\n\n".join(paragraphs)
	except Exception as e:
		logger.error("DOCX extraction failed: %s", e)
		return ""


def _extract_text_from_xlsx(file_bytes: bytes) -> str:
	"""
	Generate a human-readable summary of an Excel file for keyword indexing.
	Does NOT dump all rows — just schema, row counts, and sample values.
	The actual data is stored separately via _save_doc_dataframe for querying.
	"""
	try:
		import io
		xl  = pd.ExcelFile(io.BytesIO(file_bytes))
		chunks = []

		for sheet_name in xl.sheet_names:
			df = xl.parse(sheet_name)
			row_count = len(df)
			col_count = len(df.columns)
			chunks.append(f"Sheet: {sheet_name}  ({row_count:,} rows, {col_count} columns)")
			chunks.append(f"Columns: {', '.join(str(c) for c in df.columns)}")

			sample_lines = []
			for col in df.columns[:15]:   # cap columns shown
				try:
					vals = df[col].dropna().unique()[:5].tolist()
					vals_str = ", ".join(repr(v) for v in vals)
					sample_lines.append(f"  {col}: [{vals_str}]")
				except Exception:
					pass
			if sample_lines:
				chunks.append("Sample values:\n" + "\n".join(sample_lines))
			chunks.append("")   # blank line between sheets

		return "\n".join(chunks)
	except Exception as e:
		logger.error("XLSX text extraction failed: %s", e)
		return ""


def _extract_text_from_csv(file_bytes: bytes) -> str:
	"""
	Generate a human-readable summary of a CSV file for keyword indexing.
	Same pattern as xlsx — schema + samples only, not a full data dump.
	"""
	try:
		import io
		df = pd.read_csv(io.BytesIO(file_bytes))
		row_count = len(df)
		col_count = len(df.columns)

		chunks = [
			f"CSV File  ({row_count:,} rows, {col_count} columns)",
			f"Columns: {', '.join(str(c) for c in df.columns)}",
			"Sample values:",
		]
		for col in df.columns[:15]:
			try:
				vals = df[col].dropna().unique()[:5].tolist()
				vals_str = ", ".join(repr(v) for v in vals)
				chunks.append(f"  {col}: [{vals_str}]")
			except Exception:
				pass

		return "\n".join(chunks)
	except Exception as e:
		logger.error("CSV text extraction failed: %s", e)
		return ""


def _extract_text(filename: str, file_bytes: bytes) -> str:
	"""Route to the correct extractor based on file extension."""
	ext = filename.rsplit(".", 1)[-1].lower()
	if ext == "pdf":
		return _extract_text_from_pdf(file_bytes)
	elif ext == "docx":
		return _extract_text_from_docx(file_bytes)
	elif ext in ("xlsx", "xls"):
		return _extract_text_from_xlsx(file_bytes)
	elif ext == "csv":
		return _extract_text_from_csv(file_bytes)
	elif ext in ("txt", "md"):
		try:
			return file_bytes.decode("utf-8")
		except Exception:
			return file_bytes.decode("latin-1", errors="replace")
	else:
		logger.warning("Unsupported file type: %s", ext)
		return ""

def _load_tabular_sheets(
	file_bytes: bytes,
	filename: str,
) -> tuple:
	"""
	Load all sheets from an Excel or CSV file as a dict of DataFrames.
	Enforces MAX_TABULAR_ROWS total across all sheets via proportional truncation.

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
			# Normalise to dict so the rest of the pipeline is identical
			sheet_name = filename.rsplit(".", 1)[0]   # use filename as sheet name
			sheets[sheet_name] = df

		else:
			xl = pd.ExcelFile(_io.BytesIO(file_bytes))
			for sheet_name in xl.sheet_names:
				try:
					sheets[sheet_name] = xl.parse(sheet_name)
				except Exception as e:
					logger.warning(
						"Could not parse sheet '%s' in %s: %s",
						sheet_name, filename, e
					)

	except Exception as e:
		logger.error("_load_tabular_sheets failed for %s: %s", filename, e)
		return {}, False, 0

	# ── Row cap enforcement ────────────────────────────────────────────────
	original_rows = sum(len(df) for df in sheets.values())
	truncated     = False

	if original_rows > MAX_TABULAR_ROWS and original_rows > 0:
		truncated = True
		logger.warning(
			"%s has %d rows across %d sheets — truncating to %d (proportional)",
			filename, original_rows, len(sheets), MAX_TABULAR_ROWS,
		)
		new_sheets = {}
		for sheet_name, df in sheets.items():
			sheet_rows  = len(df)
			# Proportional share, but never less than 100 rows per sheet
			allowed     = max(
				int(sheet_rows / original_rows * MAX_TABULAR_ROWS),
				min(100, sheet_rows),
			)
			new_sheets[sheet_name] = df.head(allowed)
			if allowed < sheet_rows:
				logger.info(
					"  Sheet '%s': %d → %d rows", sheet_name, sheet_rows, allowed
				)
		sheets = new_sheets

	return sheets, truncated, original_rows

def _normalize_sheets(sheets: dict) -> tuple:
	"""
	If all sheets share the same column structure, merge them into a single
	DataFrame with a '_Sheet' column identifying the source sheet.
	If schemas differ, return as-is.

	Returns:
		normalized  — dict of {sheet_name: DataFrame}
					  single key '__merged__' if merged, original dict if not
		was_merged  — bool
		merge_info  — human-readable string describing what happened
	"""
	if len(sheets) <= 1:
		return sheets, False, ""

	# Normalize column names for comparison (strip whitespace, lowercase)
	def _col_key(df):
		return tuple(sorted(str(c).strip().lower() for c in df.columns))

	schema_groups = {}
	for name, df in sheets.items():
		key = _col_key(df)
		schema_groups.setdefault(key, []).append(name)

	# All sheets share the same schema — merge them
	if len(schema_groups) == 1:
		sheet_name_col = "_Sheet"

		# Guard against collision with an existing column called _Sheet
		existing_cols = set(str(c).strip() for c in list(sheets.values())[0].columns)
		if sheet_name_col in existing_cols:
			sheet_name_col = "_Source_Sheet"

		frames = []
		for name, df in sheets.items():
			tagged = df.copy()
			tagged.insert(0, sheet_name_col, name)
			frames.append(tagged)

		merged = pd.concat(frames, ignore_index=True)
		sheet_names = list(sheets.keys())
		total_rows  = len(merged)

		merge_info = (
			f"All {len(sheets)} sheets had identical columns — merged into one table "
			f"({total_rows:,} rows). Original sheet names stored in `{sheet_name_col}` column. "
			f"Sheets: {', '.join(sheet_names)}"
		)
		logger.info("Sheets merged: %s", merge_info)
		return {"__merged__": merged}, True, merge_info

	# Mixed schemas — keep separate, log which groups matched
	group_summary = "; ".join(
		f"[{', '.join(names)}] share a schema"
		for names in schema_groups.values()
		if len(names) > 1
	)
	merge_info = (
		f"Sheets have different column structures — keeping separate. "
		+ (f"Partial matches: {group_summary}" if group_summary else "No matching schemas found.")
	)
	logger.info("Sheets NOT merged (schema mismatch): %s", merge_info)
	return sheets, False, merge_info

# ---------------------------------------------------------------------------
# Document store — index I/O
# ---------------------------------------------------------------------------
def _load_doc_index() -> list:
	global _doc_index_cache
	if _doc_index_cache is not None:
		return _doc_index_cache

	data = []
	try:
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_download_stream(_DOC_INDEX_FILE) as f:
				data = json.load(f)
		else:
			fallback = "/tmp/mcal_doc_index.json"
			if os.path.exists(fallback):
				with open(fallback, "r", encoding="utf-8") as f:
					data = json.load(f)
		logger.info("Doc index loaded: %d documents", len(data))
	except FileNotFoundError:
		logger.info("No doc index found — starting fresh.")
	except Exception as e:
		logger.warning("Could not load doc index: %s", e)

	_doc_index_cache = data
	return _doc_index_cache


def _save_doc_index(entries: list) -> bool:
	global _doc_index_cache
	try:
		payload = json.dumps(entries, indent=2, ensure_ascii=False).encode("utf-8")
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_writer(_DOC_INDEX_FILE) as f:
				f.write(payload)
		else:
			with open("/tmp/mcal_doc_index.json", "wb") as f:
				f.write(payload)
		_doc_index_cache = entries
		logger.info("Doc index saved: %d documents", len(entries))
		return True
	except Exception as e:
		logger.error("Could not save doc index: %s", e)
		return False


def _save_doc_file(file_path: str, content_bytes: bytes) -> bool:
	"""Save the raw uploaded file — file_path includes folder/subfolder/filename."""
	try:
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_writer(file_path) as f:
				f.write(content_bytes)
		else:
			os.makedirs(os.path.dirname(f"/tmp/{file_path}"), exist_ok=True)
			with open(f"/tmp/{file_path}", "wb") as f:
				f.write(content_bytes)
		return True
	except Exception as e:
		logger.error("Could not save doc file %s: %s", file_path, e)
		return False


def _save_doc_text(text_path: str, text: str) -> bool:
	"""Save extracted plain text — text_path includes folder/subfolder/filename."""
	try:
		payload = text.encode("utf-8")
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_writer(text_path) as f:
				f.write(payload)
		else:
			os.makedirs(os.path.dirname(f"/tmp/{text_path}"), exist_ok=True)
			with open(f"/tmp/{text_path}", "wb") as f:
				f.write(payload)
		return True
	except Exception as e:
		logger.error("Could not save doc text %s: %s", text_path, e)
		return False


def _load_doc_text(entry: dict) -> str:
	"""Load extracted plain text — uses text_path from index entry with fallback."""
	text_path = entry.get("text_path") or entry.get("text_filename")
	try:
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_download_stream(text_path) as f:
				return f.read().decode("utf-8")
		else:
			with open(f"/tmp/{text_path}", "r", encoding="utf-8") as f:
				return f.read()
	except Exception as e:
		logger.error("Could not load doc text %s: %s", text_path, e)
		return ""

def _load_doc_file(entry: dict) -> bytes:
	"""Load raw file bytes for a doc index entry."""
	file_path = entry.get("file_path")
	if not file_path:
		return b""
	try:
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_download_stream(file_path) as f:
				return f.read()
		else:
			with open(f"/tmp/{file_path}", "rb") as f:
				return f.read()
	except Exception as e:
		logger.error("Could not load doc file %s: %s", file_path, e)
		return b""

def _save_doc_dataframe(data_path: str, sheets: dict) -> bool:
	"""
	Save all sheets as a JSON dict {sheet_name: [records...]} for structured querying.
	`sheets` is a dict of {sheet_name: pd.DataFrame}.
	"""
	try:
		serialisable = {
			name: json.loads(df.to_json(orient="records", date_format="iso"))
			for name, df in sheets.items()
		}
		payload = json.dumps(serialisable, ensure_ascii=False).encode("utf-8")

		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_writer(data_path) as f:
				f.write(payload)
		else:
			os.makedirs(os.path.dirname(f"/tmp/{data_path}"), exist_ok=True)
			with open(f"/tmp/{data_path}", "wb") as f:
				f.write(payload)

		total_rows = sum(len(df) for df in sheets.values())
		logger.info(
			"Tabular data saved: %s  (%d sheets, %d total rows)",
			data_path, len(sheets), total_rows,
		)
		return True

	except Exception as e:
		logger.error("Could not save tabular data %s: %s", data_path, e)
		return False


def _load_doc_dataframe(entry: dict) -> dict:
	"""
	Load structured tabular data for a doc index entry.
	Returns dict of {sheet_name: pd.DataFrame}.
	Returns empty dict on failure.
	"""
	data_path = entry.get("data_path")
	if not data_path:
		return {}

	try:
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_DOCS_FOLDER)
			with folder.get_download_stream(data_path) as f:
				raw = json.load(f)
		else:
			with open(f"/tmp/{data_path}", "r", encoding="utf-8") as f:
				raw = json.load(f)

		return {
			sheet_name: pd.DataFrame(records)
			for sheet_name, records in raw.items()
		}

	except Exception as e:
		logger.error("Could not load tabular data %s: %s", data_path, e)
		return {}

# ---------------------------------------------------------------------------
# Data cache — lazy-loaded on first use to avoid DSS backend startup timeout
# ---------------------------------------------------------------------------

def _get_data():
    return data_access.get_data(load_data, logger)


# ---------------------------------------------------------------------------
# App links
# ---------------------------------------------------------------------------
FAULT_VIEWER_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_FAULT_PRINTER_VIEWER/EWis0nL/"
CQ_REPORT_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_CQ_SERIES_REPORT/3VVQD2R/"


# ---------------------------------------------------------------------------
# SQL safety layer — whitelist-validated query builder
# ---------------------------------------------------------------------------
PG_CONNECTION_NAME = "PGSQL"

# Pre-compiled patterns for validating dynamic values going into SQL
_RE_SERIES_ID = routing_module._RE_SERIES_ID
_RE_DATE = routing_module._RE_DATE
_RE_LOCATION = routing_module._RE_LOCATION
_RE_WO_TYPE = routing_module._RE_WO_TYPE
_RE_KEYWORD = routing_module._RE_KEYWORD
_RE_RUBBER_QUALITY = routing_module._RE_RUBBER_QUALITY
_RE_DTCODE = routing_module._RE_DTCODE
_RE_SHIFT_TYPE = routing_module._RE_SHIFT_TYPE
_validate = routing_module._validate
_validate_int = routing_module._validate_int
_safe_quote = routing_module._safe_quote


def _pg_query(sql):
    return data_access.pg_query(sql, dataiku, logger, PG_CONNECTION_NAME)


# ---------------------------------------------------------------------------
# Postgres table names (schema-qualified)
# ---------------------------------------------------------------------------
TBL_SHIFT_CALENDAR  = 'iku_sch."PK_CQ_SERIES_REPORT_pk_creel_change_shift_calender_12hr_postgre"'
TBL_BMA_WORKORDERS  = 'iku_sch."PK_CQ_SERIES_REPORT_pk_bma_final_postgres"'
TBL_LEVEL2_MESSAGES = 'iku_sch."PK_FAULT_PRINTER_VIEWER_pk_fault_messages_prepared"'
TBL_CQ20_DETAIL     = 'iku_sch."PK_CQ20_ANALYSIS_fault_printer_cq20_cleaned"'
TBL_RUBBER_PALLETS  = 'iku_sch."PK_CQ20_ANALYSIS_series_rub_pal_info_prepared"'
TBL_DOWNTIME_EVENTS = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_downtime_prepared"'
TBL_DT_SHIFT        = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_dt_shift_prepared"'
TBL_WGD_SCRAP = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_wgd_scrap"'  
# ---------------------------------------------------------------------------
# Sandboxed exec() — restricted builtins for LLM-generated code
# ---------------------------------------------------------------------------
_SAFE_BUILTINS = sandbox_module.SAFE_BUILTINS
_BLOCKED_PATTERNS = sandbox_module.BLOCKED_PATTERNS


def _sandbox_exec(code, extra_vars=None):
	return sandbox_module.execute(code, extra_vars, logger)


# ---------------------------------------------------------------------------
# LLM helper with token tracking
# ---------------------------------------------------------------------------
_llm_call_log = llm_tools.call_log()

def _validate_model_ids():
    return llm_tools.validate_model_ids(dataiku, PURPOSE_TO_MODEL, logger)


# ---------------------------------------------------------------------------
# LLM model routing — purpose → model ID
# ---------------------------------------------------------------------------
PURPOSE_TO_MODEL = {
	# Tier 1 — fast/cheap: structured extraction & simple classification
	"doc_selection":           "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"doc_download_selection":  "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"memory_action_parse":     "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	# Tier 2 — balanced: narrative summaries & moderate reasoning
	"extract_params":    		"azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"extract_pg_params": 		"azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"doc_keyword_gen":         "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"maintenance_summary":     "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"fault_summary":           "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"cq20_summary":            "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"rubber_summary":          "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"downtime_shift_summary":  "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"downtime_event_summary":  "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"scrap_summary":           "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"shift_summary":           "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"doc_answer":              "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	# Tier 3 — frontier: routing, codegen, complex multi-section reports
	"router":                  "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"shift_summary_report":    "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"data_lookup_codegen":     "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
	"custom_chart_codegen":    "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
	"general":                 "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
}

_DEFAULT_MODEL = "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs"

_validate_model_ids()


def _get_llm(model_id=None):
    return llm_tools.get_llm(dataiku, model_id or _DEFAULT_MODEL)


def _llm_complete(prompt, purpose="general"):
    return llm_tools.complete(
        prompt, purpose, PURPOSE_TO_MODEL, _DEFAULT_MODEL, _get_llm, logger
    )


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------
def _format_memory(memory):
    return routing_module._format_memory(memory)


def route_question(user_input, memory):
    return routing_module.route_question(
        user_input, memory, _build_system_context, _llm_complete, logger
    )


def extract_params(user_input, memory):
    return routing_module.extract_params(user_input, memory, _llm_complete, logger)


def extract_pg_params(user_input, memory):
    return routing_module.extract_pg_params(user_input, memory, _llm_complete, logger)


_get_series_in_shift = pg_handlers_module._get_series_in_shift

_get_rolls_in_shift = pg_handlers_module._get_rolls_in_shift

# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------
_detect_export_format = exports_module._detect_export_format


_find_export_candidates = exports_module._find_export_candidates


_clean_markdown = exports_module._clean_markdown

_break_long_words = exports_module._break_long_words

_generate_txt_bytes = exports_module._generate_txt_bytes


_generate_pdf_bytes = exports_module._generate_pdf_bytes


_generate_docx_bytes = exports_module._generate_docx_bytes


def _generate_export_file(pending, df_series, df_roll):
    return exports_module._generate_export_file(
        pending,
        df_series,
        df_roll,
        sandbox_exec=_sandbox_exec,
        dcc=dcc,
        logger=logger,
        pd=pd,
        px=px,
        traceback=traceback,
    )

def dispatch_export_request(user_input, memory, chart_code=None):
    return exports_module.dispatch_export_request(user_input, memory, chart_code)

# ---------------------------------------------------------------------------
# Dispatch functions — each builds safe SQL from validated params
# ---------------------------------------------------------------------------
def dispatch_shift_lookup(params, user_input, memory):
    return pg_handlers_module.dispatch_shift_lookup(
        params, user_input, memory,
        TBL_SHIFT_CALENDAR=TBL_SHIFT_CALENDAR,
        build_system_context=_build_system_context,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )


def dispatch_maintenance_lookup(params, user_input, memory):
    return pg_handlers_module.dispatch_maintenance_lookup(
        params, user_input, memory,
        TBL_BMA_WORKORDERS=TBL_BMA_WORKORDERS,
        build_system_context=_build_system_context,
        get_data=_get_data,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )

def dispatch_downtime_lookup(params, user_input, memory):
    return pg_handlers_module.dispatch_downtime_lookup(
        params, user_input, memory,
        DT_CODE_CONTEXT=DT_CODE_CONTEXT,
        MACHINE_CODE_CONTEXT=MACHINE_CODE_CONTEXT,
        TBL_DOWNTIME_EVENTS=TBL_DOWNTIME_EVENTS,
        TBL_DT_SHIFT=TBL_DT_SHIFT,
        build_system_context=_build_system_context,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )
def dispatch_scrap_lookup(params, user_input, memory):
    return pg_handlers_module.dispatch_scrap_lookup(
        params, user_input, memory,
        SCRAP_CONTEXT=SCRAP_CONTEXT,
        TBL_WGD_SCRAP=TBL_WGD_SCRAP,
        build_system_context=_build_system_context,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )
def dispatch_shift_summary(params, user_input, memory):
    return pg_handlers_module.dispatch_shift_summary(
        params, user_input, memory,
        DT_CODE_CONTEXT=DT_CODE_CONTEXT,
        MACHINE_CODE_CONTEXT=MACHINE_CODE_CONTEXT,
        SCRAP_CONTEXT=SCRAP_CONTEXT,
        TBL_BMA_WORKORDERS=TBL_BMA_WORKORDERS,
        TBL_DOWNTIME_EVENTS=TBL_DOWNTIME_EVENTS,
        TBL_SHIFT_CALENDAR=TBL_SHIFT_CALENDAR,
        TBL_WGD_SCRAP=TBL_WGD_SCRAP,
        build_system_context=_build_system_context,
        get_data=_get_data,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )

def dispatch_fault_lookup(params, user_input, memory):
    return pg_handlers_module.dispatch_fault_lookup(
        params, user_input, memory,
        FAULT_VIEWER_URL=FAULT_VIEWER_URL,
        TBL_LEVEL2_MESSAGES=TBL_LEVEL2_MESSAGES,
        build_system_context=_build_system_context,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )


def dispatch_cq20_detail(params, user_input, memory):
    return pg_handlers_module.dispatch_cq20_detail(
        params, user_input, memory,
        CQ_REPORT_URL=CQ_REPORT_URL,
        FAULT_VIEWER_URL=FAULT_VIEWER_URL,
        TBL_CQ20_DETAIL=TBL_CQ20_DETAIL,
        build_system_context=_build_system_context,
        get_data=_get_data,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )


def dispatch_rubber_lookup(params, user_input, memory):
    return pg_handlers_module.dispatch_rubber_lookup(
        params, user_input, memory,
        TBL_RUBBER_PALLETS=TBL_RUBBER_PALLETS,
        build_system_context=_build_system_context,
        llm_complete=_llm_complete,
        pg_query=_pg_query,
        safe_quote=_safe_quote,
        logger=logger,
    )

def dispatch_table_lookup(user_input: str, entry: dict) -> tuple:
	"""
	Answer a structured query against an uploaded Excel/CSV file using LLM codegen.
	Handles single and multi-sheet files.  Same sandbox pattern as DATA_LOOKUP.
	"""
	sheets = _load_doc_dataframe(entry)
	if not sheets:
		return None, (
			f"I found **{entry['filename']}** but couldn't load its data. "
			"The file may need to be re-uploaded."
		)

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
				f"**Sheet: {meta['name']}** — {meta['rows']:,} rows, {meta['cols']} columns\n"
				f"Columns: {', '.join(meta['columns'])}\n"
			)
		return None, "\n".join(lines)

	# ── Build schema context for the LLM ──────────────────────────────────
	schema_sections = []
	for sheet_name, df in sheets.items():
		schema = df.dtypes.reset_index()
		schema.columns = ["Column", "Type"]
		schema_str = schema.to_string(index=False)

		sample_lines = []
		for col in df.columns[:20]:
			try:
				vals = df[col].dropna().unique()[:5].tolist()
				sample_lines.append(f"  {col}: {vals}")
			except Exception:
				pass

		section = (
			f"--- Sheet: '{sheet_name}' ({len(df):,} rows) ---\n"
			f"{schema_str}\n"
			f"Sample values:\n" + "\n".join(sample_lines)
		)
		schema_sections.append(section)

	schema_context = "\n\n".join(schema_sections)

	# ── Build access instructions for codegen ─────────────────────────────
	was_merged = any(m.get("merged") for m in sheet_meta)

	# Determine the sheet identifier column by checking what's actually there
	if "__merged__" in sheets:
		merged_cols = list(sheets["__merged__"].columns)
		if "_Source_Sheet" in merged_cols:
			sheet_col = "_Source_Sheet"
		elif "_Sheet" in merged_cols:
			sheet_col = "_Sheet"
		else:
			sheet_col = "_Sheet"  # fallback, shouldn't happen
	else:
		sheet_col = "_Sheet"

	if is_single and "__merged__" in sheets:
		# Merged multi-sheet file — one flat DataFrame with a _Sheet column
		original_sheet_names = sheets["__merged__"][sheet_col].unique().tolist()
		access_instructions = (
			f"All sheets were merged into one DataFrame: `df`\n"
			f"The `{sheet_col}` column tells you which original sheet each row came from.\n"
			f"Original sheet names: {original_sheet_names}\n\n"
			f"Example — filter to one sheet:\n"
			f"  subset = df[df['{sheet_col}'] == '{original_sheet_names[0]}']\n\n"
			f"Example — search across ALL sheets (recommended for most lookups):\n"
			f"  found = df[df['Part Number'].str.upper() == 'ABC123']\n"
			f"  RESULT = '\\n'.join(\n"
			f"      f\"{{r['{sheet_col}']}} | {{r['Part Number']}} | {{r['Location']}}\"\n"
			f"      for _, r in found.iterrows()\n"
			f"  )\n"
		)
	elif is_single:
		sheet_name = list(sheets.keys())[0]
		access_instructions = (
			f"The data is in a single DataFrame: `df`  (sheet: '{sheet_name}')\n"
		)
	else:
		sheet_list = "\n".join(
			f"  sheets['{name}'] → {len(df):,} rows"
			for name, df in sheets.items()
		)
		access_instructions = (
			f"The data has {len(sheets)} sheets with DIFFERENT column structures.\n"
			f"Access each sheet separately via the `sheets` dict:\n"
			f"{sheet_list}\n\n"
			"For cross-sheet joins use pd.merge() on a common key column.\n"
		)

	codegen_prompt = (
		_build_system_context() +
		f"You are answering a user question about an uploaded file: **{entry['filename']}**\n"
		f"Description: {entry['description']}\n\n"
		f"DATA STRUCTURE:\n{schema_context}\n\n"
		f"HOW TO ACCESS THE DATA:\n{access_instructions}\n\n"
		"CODING RULES:\n"
		"- Store your final answer as a plain string in `RESULT`.\n"
		"- Column names may contain spaces — always use bracket notation: df['Column Name']\n"
		"- For exact string lookups, use case-insensitive matching:\n"
		"  df[df['Part'].str.upper() == 'ABC123']\n"
		"- For partial/fuzzy lookups, use .str.contains():\n"
		"  df[df['Description'].str.contains('bolt', case=False, na=False)]\n"
		"- For multi-row results, format clearly — one record per line, not a raw DataFrame dump:\n"
		"  RESULT = '\\n'.join(f\"{r['Part']} | {r['Location']}\" for _, r in found.iterrows())\n"
		"- If nothing matches: RESULT = 'No matching records found.'\n"
		"- For counts/aggregations: compute and return a readable summary string.\n"
		"- Do NOT use import statements.  Available: df (if single sheet), sheets (dict), pd.\n"
		"- Numeric columns may have been read as strings — cast with pd.to_numeric() if needed.\n"
		"- RESULT must be a string — call str() on any numeric result.\n\n"
		f"User question: {user_input}\n\n"
		"Write short Python. Store answer in RESULT. No imports, no print. Return code only."
	)

	try:
		code_response   = _llm_complete(codegen_prompt, purpose="data_lookup_codegen")
		generated_code  = code_response.strip().replace("```python", "").replace("```", "").strip()
		logger.debug("Table lookup codegen:\n%s", generated_code)

		# Build the sandbox vars — always provide both `df` and `sheets`
		first_sheet_df = list(sheets.values())[0]
		sandbox_vars   = {
			"df":     first_sheet_df,   # convenience alias for single-sheet use
			"sheets": sheets,           # full dict for multi-sheet use
			"pd":     pd,
		}

		local_ns = _sandbox_exec(generated_code, extra_vars=sandbox_vars)
		result   = local_ns.get("RESULT", "No result returned.")

		# Source attribution footer
		folder_path = entry.get("folder", "")
		if entry.get("subfolder"):
			folder_path += f"/{entry['subfolder']}"
		sheet_note = (
			f"{len(sheets)} sheets"
			if len(sheets) > 1 else
			f"sheet: {list(sheets.keys())[0]}"
		)
		return None, (
			f"{result}\n\n"
			f"*Source: {entry['filename']} — {folder_path} | {sheet_note}*"
		)

	except RuntimeError as e:
		return None, str(e)
	except Exception as e:
		logger.error(
			"Table lookup exec error for %s: %s\n%s",
			entry["filename"], e, traceback.format_exc()
		)
		return None, (
			f"I ran into an error querying **{entry['filename']}**: `{str(e)}`\n\n"
			"Try rephrasing — for example: \"Find part number ABC123\" or "
			"\"List all parts in location A1\"."
		)

# ---------------------------------------------------------------------------
# Document lookup dispatcher
# ---------------------------------------------------------------------------
def dispatch_doc_lookup(user_input: str, memory: list) -> tuple:
	"""Answer a question by referencing uploaded documents."""

	entries = _load_doc_index()

	# Handle list request first — no LLM needed
	list_triggers = ["what documents", "list documents", "what files", "what do you have", "what's uploaded", "whats uploaded"]
	if any(t in user_input.lower() for t in list_triggers):
		if not entries:
			return None, "No documents have been uploaded yet. Use the 📎 button to upload one."
		lines = ["Here are the documents I have access to:\n"]
		for i, e in enumerate(entries, 1):
			folder_path = e.get("folder", "")
			if e.get("subfolder"):
				folder_path += f"/{e['subfolder']}"
			lines.append(
				f"**{i}. {e['filename']}**\n"
				f"   📁 {folder_path}\n"
				f"   {e['description']}\n"
				f"   Uploaded by: {e.get('uploaded_by', 'Unknown')} | {e.get('uploaded', '?')} | {e.get('char_count', 0):,} chars"
			)
		return None, "\n\n".join(lines)

	if not entries:
		return None, (
			"No documents have been uploaded yet. "
			"Use the 📎 button to upload a file and give it a description."
		)

	# Step 1 — Ask the LLM which documents are relevant
	
	index_summary = "\n".join([
		f"{i+1}. filename={e['filename']} | description={e['description']}"
		+ (
			f" | keywords={', '.join(e['keywords'][:12])}"
			if e.get("keywords") else ""
		)
		for i, e in enumerate(entries)
	])

	selection_prompt = f"""You are a document retrieval assistant.
The user asked: "{user_input}"

Available documents:
{index_summary}

Which document numbers are most relevant to answer this question?
Return ONLY a JSON array of integers (1-based index). Example: [1, 3]
If none are relevant return: []
No explanation, no markdown, no backticks."""

	try:
		raw = _llm_complete(selection_prompt, purpose="doc_selection")
		raw = raw.strip().replace("```json", "").replace("```", "").strip()
		selected_indices = json.loads(raw)
		if not isinstance(selected_indices, list):
			selected_indices = []
	except Exception as e:
		logger.error("Doc selection failed: %s", e)
		selected_indices = list(range(1, len(entries) + 1))

	# Clamp to valid range
	selected_indices = [
		i for i in selected_indices
		if isinstance(i, int) and 1 <= i <= len(entries)
	]

	if not selected_indices:
		return None, (
			"I couldn't find a relevant document for that question. "
			"Try asking what documents are available, or upload a relevant file."
		)
	# ── Tabular routing ───────────────────────────────────────────────────────
	tabular_candidates = sorted(
		[
			entries[i - 1] for i in selected_indices
			if entries[i - 1].get("is_tabular")
		],
		key=lambda e: bool(e.get("data_path")),
		reverse=True,  # entries WITH data_path float to the top
	)
	# Only keep ones that actually have data_path
	tabular_candidates = [e for e in tabular_candidates if e.get("data_path")]
	if tabular_candidates:
		# Use the first (highest-relevance) tabular match
		logger.info(
			"Routing to table lookup for: %s",
			tabular_candidates[0]["filename"]
		)
		return dispatch_table_lookup(user_input, tabular_candidates[0])

	# Step 2 — Load text for selected documents
	doc_chunks = []
	question_words = set(
		w.lower() for w in re.split(r'\W+', user_input)
		if len(w) > 3
	)

	for idx in selected_indices:
		entry = entries[idx - 1]
		full_text = _load_doc_text(entry)

		if not full_text:
			continue

		sections = entry.get("sections", [])

		if not sections:
			# Legacy entry with no sections — fall back to old behaviour
			chunk = full_text[:8000]
			doc_chunks.append(
				f"=== DOCUMENT: {entry['filename']} ===\n"
				f"Description: {entry['description']}\n\n"
				f"{chunk}"
			)
			continue

		# Score every section by keyword overlap with the user's question
		scored = []
		for sec in sections:
			sec_keywords = set(k.lower() for k in sec.get("keywords", []))
			sec_title    = sec.get("title", "").lower()
			sec_summary  = sec.get("summary", "").lower()

			# Count matches against keywords, title, and summary
			kw_hits      = len(question_words & sec_keywords)
			title_hits   = sum(1 for w in question_words if w in sec_title)
			summary_hits = sum(1 for w in question_words if w in sec_summary)
			score        = (kw_hits * 3) + (title_hits * 2) + summary_hits

			scored.append((score, sec))

		scored.sort(key=lambda x: -x[0])

		# Take top 2 sections (or top 1 if scores are identical/zero)
		top_sections = [s for _, s in scored[:2] if scored[0][0] > 0]
		if not top_sections:
			top_sections = [sections[0]]  # default to first section

		# Load each section's text by char offset
		for sec in top_sections:
			start = sec.get("char_start", 0)
			end   = sec.get("char_end",   8000)
			sec_text = full_text[start:end].strip()

			if sec_text:
				doc_chunks.append(
					f"=== DOCUMENT: {entry['filename']} — {sec['title']} ===\n"
					f"Section summary: {sec.get('summary', '')}\n\n"
					f"{sec_text}"
				)

	if not doc_chunks:
		return None, "I found relevant documents but could not read their contents. Check the logs."

	combined_docs = "\n\n".join(doc_chunks)

	

	# Step 3 — Answer the question using the document text
	answer_prompt = (
		_build_system_context() +
		"You are a knowledgeable assistant for the Metallic Calender at Michelin US2.\n"
		"Answer the user's question using ONLY the document section content below.\n"
		"If the answer is not in the provided sections, say so and suggest which "
		"section of the document they should look in.\n"
		"Always cite which document and section your answer comes from.\n\n"
		f"USER QUESTION: {user_input}\n\n"
		f"DOCUMENT SECTIONS:\n{combined_docs}\n\n"
		"Provide a clear, concise answer. Use bullet points if listing steps or parameters."
	)

	try:
		text = _llm_complete(answer_prompt, purpose="doc_answer")
		return None, text
	except Exception as e:
		logger.error("Doc answer LLM failed: %s", e)
		return None, "I found the relevant sections but encountered an error generating the answer."    

def dispatch_doc_download(user_input: str, memory: list) -> tuple:
	"""
	Identify which stored document the user wants and serve it as a download.
	Returns (download_data, pending_dict_or_None, ai_response_text).
	"""
	entries = _load_doc_index()

	if not entries:
		return no_update, None, (
			"No documents have been uploaded yet. "
			"Use the 📎 button to upload a file first."
		)

	# Ask the LLM which document the user is asking for
	index_summary = "\n".join([
		f"{i+1}. filename={e['filename']} | description={e['description']}"
		+ (
			f" | keywords={', '.join(e['keywords'][:12])}"
			if e.get("keywords") else ""
		)
		for i, e in enumerate(entries)
	])

	selection_prompt = (
		f'The user wants to download a document. They said: "{user_input}"\n\n'
		f"Available documents:\n{index_summary}\n\n"
		"Which document number (1-based) best matches what the user wants?\n"
		"Return ONLY a single integer, or 0 if you cannot determine which one. "
		"No explanation, no punctuation."
	)

	try:
		raw = _llm_complete(selection_prompt, purpose="doc_download_selection").strip()
		idx = int(raw) - 1
	except Exception:
		idx = -1

	# Ambiguous — list options and ask the user to pick
	if idx < 0 or idx >= len(entries):
		lines = ["Which document would you like to download?\n"]
		for i, e in enumerate(entries, 1):
			folder_path = e.get("folder", "")
			if e.get("subfolder"):
				folder_path += f"/{e['subfolder']}"
			lines.append(f"**{i}.** `{e['filename']}` — {e['description']} *(📁 {folder_path})*")
		lines.append("\nReply with the number to download it.")
		pending = {
			"type":     "doc_download",
			"awaiting": "doc_selection",
			"entries":  entries,   # serialisable — already plain dicts
		}
		return no_update, pending, "\n\n".join(lines)

	# Unambiguous — load and serve
	entry      = entries[idx]
	file_bytes = _load_doc_file(entry)

	if not file_bytes:
		return no_update, None, (
			f"Found **{entry['filename']}** in the index but could not read the file. "
			"It may have been uploaded before file saving was supported, or there was a storage error."
		)

	return (
		dcc.send_bytes(file_bytes, entry["filename"]),
		None,
		f"⬇️ Downloading **{entry['filename']}** now.",
	)

# ---------------------------------------------------------------------------
# Bot persistent memory dispatcher
# ---------------------------------------------------------------------------
def dispatch_memory_write(user_input: str, memory: list) -> tuple:
	entries = _load_bot_memory()
	
	# Add this line to build history context
	history_str = _format_memory(memory)

	action_prompt = f"""You are the memory manager for the Metallic AI Assistant.
The user said: "{user_input}"

CONVERSATION HISTORY (use this to resolve "that", "it", "the last one", etc.):
{history_str}

Current memory entries (user notes only, as JSON):
{json.dumps([e for e in entries if e.get("type", "user_note") == "user_note"], indent=2)}

Determine what the user wants:
1. ADD - save a new fact
2. LIST - show all memory entries
3. DELETE - remove a specific entry (by partial match of content)
4. CLEAR - wipe ALL memory entries at once

CRITICAL RULES:
- "forget that", "forget it", "remove that", "delete that", "ignore that" → DELETE.
  Look at the conversation history to find what "that" refers to — it is almost always
  the most recently mentioned or saved note. Extract a short substring from that note
  as delete_match.
- CLEAR is ONLY for explicit requests like "clear all memory", "forget everything",
  "wipe memory", "delete all notes". A vague "forget that" is NEVER a CLEAR.
- If the user says "forget that" after saving or discussing a specific note,
  delete_match should be a key phrase from that note.

Return ONLY valid JSON with this shape (no explanation, no markdown, no backticks):
{{
  "action": "ADD" | "LIST" | "DELETE" | "CLEAR",
  "content": "the exact fact/note to save (for ADD only, else null)",
  "delete_match": "substring to match for deletion (for DELETE only, else null)"
}}"""

	try:
		raw = _llm_complete(action_prompt, purpose="memory_action_parse")
		raw = raw.strip().replace("```json", "").replace("```", "").strip()
		parsed = json.loads(raw)
	except Exception as e:
		logger.error("Memory action parse failed: %s", e)
		return None, (
			"I couldn't figure out what memory action you wanted. "
			"Try: \"Remember that...\" or \"What's in memory?\""
		)

	# ── Document removal — intercept before memory actions ────────────────
	remove_triggers = ["remove document", "delete document", "remove file", "delete file"]
	if any(t in user_input.lower() for t in remove_triggers):
		doc_entries = _load_doc_index()
		match_str = parsed.get("delete_match", "") or ""
		if not match_str:
			return None, "Tell me which document to remove — e.g. \"Remove document ZPMC01_02-Creel\""
		before = len(doc_entries)
		doc_entries = [
			e for e in doc_entries
			if match_str.lower() not in e.get("filename", "").lower()
		]
		removed = before - len(doc_entries)
		if removed == 0:
			return None, f"No document found matching \"{match_str}\"."
		_save_doc_index(doc_entries)
		return None, f"Removed {removed} document index entry for \"{match_str}\"."

	action = parsed.get("action", "").upper()

	if action == "LIST":
		user_notes = [e for e in entries if e.get("type", "user_note") == "user_note"]
		if not user_notes:
			return None, "I don't have any notes saved to memory yet."
		
		# Let the LLM answer naturally from the notes so questions like
		# "what's the priority?" get a direct answer, not a raw list dump
		notes_str = "\n".join([
			f"- [{e.get('timestamp', '?')}] {e['content']}"
			for e in user_notes
		])
		answer_prompt = _build_prompt(
			f"The user asked: {user_input}\n\n"
			f"Here are the saved memory notes:\n{notes_str}\n\n"
			"If the user is asking a specific question (e.g. 'what is the priority?'), "
			"answer it directly and concisely from the notes above. "
			"If they are asking to see all notes, list them cleanly. "
			"Do not mention timestamps unless they are relevant."
		)
		try:
			return None, _llm_complete(answer_prompt, purpose="general")
		except Exception as e:
			logger.error("Memory LIST LLM failed: %s", e)
			# Fallback to plain list
			lines = ["Here's what I have saved:\n"]
			for i, note in enumerate(user_notes, 1):
				lines.append(f"**{i}.** {note['content']}")
			return None, "\n".join(lines)

	elif action == "CLEAR":
		# Extra guard — require explicit all-memory language before clearing
		explicit_clear_phrases = [
			"clear all", "forget everything", "wipe memory", 
			"delete all", "erase all", "reset memory"
		]
		if not any(p in user_input.lower() for p in explicit_clear_phrases):
			# Treat it as a DELETE instead and try to resolve from context
			return None, (
				"Did you want me to forget everything, or just a specific note? "
				"Say **\"clear all memory\"** to wipe everything, or tell me specifically "
				"what to forget (e.g. \"forget the CQ20 waterside note\")."
			)
		_save_bot_memory([])
		return None, "Persistent memory cleared. I've forgotten everything that was saved."

	elif action == "DELETE":
		match_str = parsed.get("delete_match", "") or ""
		if not match_str:
			return None, (
				"I couldn't tell what you wanted me to forget. "
				"Try: \"Forget that [specific thing].\""
			)
		before_count = len(entries)
		entries = [e for e in entries if match_str.lower() not in e["content"].lower()]
		removed = before_count - len(entries)
		if removed == 0:
			return None, f"I couldn't find a memory entry matching \"{match_str}\"."
		_save_bot_memory(entries)
		return None, f"Removed {removed} memory entry. {len(entries)} remaining."

	elif action == "ADD":
		content = parsed.get("content", "")
		if not content or not content.strip():
			return None, (
				"I couldn't extract what you wanted me to remember. "
				"Try: \"Remember that [specific fact].\""
			)
		new_entry = {
			"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
			"type":      "user_note",
			"content":   content.strip(),
		}
		entries.append(new_entry)
		if _save_bot_memory(entries):
			# ── Notification ──────────────────────────────────────────────
			_send_notification_email(
				subject="[MCal Bot] New Memory Entry Added",
				body=(
					f"A new memory entry was saved to the MCal AI Assistant.\n\n"
					f"Timestamp : {new_entry['timestamp']}\n"
					f"Content   : {content.strip()}\n\n"
					f"Total entries in memory: {len(entries)}\n\n"
					f"If you did not authorize this, log in and ask the bot: "
					f"\"Forget that {content.strip()[:60]}\""
				),
			)
			# ─────────────────────────────────────────────────────────────
			return None, f"Got it — saved to memory:\n\n> {content.strip()}"
		else:
			return None, "I understood what to save but the write failed. Check the logs."


	return None, "I wasn't sure what memory action you wanted. Try: \"Remember that...\" or \"What's in memory?\""
	
# ---------------------------------------------------------------------------
# Standard report dispatcher (operates on cached DataFrames — no SQL risk)
# ---------------------------------------------------------------------------
def dispatch_standard(params, df_series, df_roll, column_maps):
    return reports_module.dispatch_standard(
        params,
        df_series,
        df_roll,
        column_maps,
        _apply_filters,
        _period_label,
        _filter_rolls,
        _build_bar_chart,
        _build_cq20_target_chart,
        _crew_summary_str,
        OVERALL_CQ20_TARGET,
    )


# ---------------------------------------------------------------------------
# Reference definitions
# ---------------------------------------------------------------------------
CQ_DEFINITIONS = (
	"CQ Code Definitions:\n"
	"- CQ7: Knot, group of knots\n"
	"- CQ10: Grattons - cured lumps\n"
	"- CQ14: Cold rubber\n"
	"- CQ20: Missing rubber (manual detection)\n"
	"- CQ21: Overlap\n"
	"- CQ24: Air bubbles\n"
	"- CQ25: Visible contamination (TUS only)\n"
	"- CQ27: Bad edge\n"
	"- CQ32: Tissue temperature (wind up)\n"
	"- CQ35: Wrinkled tissue\n"
	"- CQ36: Out of separator\n"
	"- CQ40: Bad tissue weights\n"
	"- CQ41: Calender slowdown (TUS only)\n"
	"- CQ43: Calender stop\n"
	"- CQ52: Consign change on the fly\n"
	"- CQ53: Start up scrap\n"
	"- CQ63: Gap in roll\n"
	"- CQ95: BOS cable scrap\n"
	"- CQ99: Misc contamination\n"
	"- CQ100: Return scrap\n"
	"- CQ120: Missing rubber top (Cognex)\n"
	"- CQ121: Overlap by Measurex top\n"
	"- CQ127: Bad edge by Measurex top\n"
	"- CQ220: Missing rubber bottom (Cognex)\n"
	"- CQ221: Overlap by Measurex bottom\n"
	"- CQ999: Out of age\n"
	"- Total_CQ20: Combined CQ20 + CQ120 + CQ220\n"
)

CREW_DATA_NOTE = (
	"CREW DATA MODEL:\n"
	"- df_series has Crew1_Pct through Crew4_Pct (% of series each crew ran).\n\n"

	"FOR RANKING/IDENTIFYING SERIES BY CREW:\n"
	"- Filter df_series by CrewX_Pct > 0 to find series a crew ran.\n"
	"- Use TotCQ20SerLenPerc from df_series for the CQ20% value — this is the\n"
	"  whole series CQ20% and matches what the standard report shows.\n"
	"- IMPORTANT: Only include a series for a crew if that crew ran 90% or more\n"
	"  of the rolls (CrewX_Pct >= 90). If they ran less than 90%, the series\n"
	"  CQ20% does not fairly represent that crew's performance.\n"
	"- Example — Crew 2's worst series for CQ20%:\n"
	"  c2 = df_series[df_series['Crew2_Pct'] >= 90].nlargest(5, 'TotCQ20SerLenPerc')\n"
	"  RESULT = ', '.join(f\"{r['Ser_ID']}: {r['TotCQ20SerLenPerc']:.2f}%\"\n"
	"           for _, r in c2.iterrows())\n\n"

	"FOR CREW-SPECIFIC TREND CHARTS (line chart of crew CQ20% over time):\n"
	"- Filter df_series by CrewX_Pct >= 90 first, then use TotCQ20SerLenPerc.\n"
	"- OR use df_roll filtered by _Crew == N, group by Ser_ID,\n"
	"  but only include series where that crew ran >= 90% of rolls.\n"
	"- Merge with df_series on Ser_ID to get DateMfg for the x-axis.\n"
	"- Example:\n"
	"  cutoff = pd.Timestamp.now() - pd.Timedelta(weeks=3)\n"
	"  c1_series = df_series[(df_series['Crew1_Pct'] >= 90) &\n"
	"                        (df_series['DateMfg'] >= cutoff)]\n"
	"  FIGURE = px.line(c1_series, x='DateMfg', y='TotCQ20SerLenPerc')\n\n"

	"FOR CREW-SPECIFIC ROLL-LEVEL CQ% (how a crew performed on their own rolls):\n"
	"- Use df_roll filtered by _Crew == N.\n"
	"- Only include series where CrewX_Pct >= 90 in df_series.\n"
	"- Compute: sum(Total_CQ20_Length) / sum(df_roll['Roll Length']) * 100\n"
	"- Use this ONLY when the question is specifically about roll-level performance.\n"
	"- _Crew is an integer (1-4). Filter with: df_roll[df_roll['_Crew'] == 1]\n\n"

	"EXCEPTION: If the user asks about a SPECIFIC series by ID (e.g. 'show me\n"
	"series 467-25'), include all crews regardless of their participation %.\n"
)

CQ_COLUMN_SEMANTICS = (
	"CRITICAL COLUMN SEMANTICS — use directly, never recompute:\n\n"
	
	"df_series (after load_data processing):\n"
	"- TotCQ20SerLenPerc: Total CQ20 % of series length. ALREADY a percentage "
	"(e.g. 1.5 means 1.5%). DO NOT multiply by 100.\n"
	"- Total_CQ20_Length: computed total CQ20 defect length in METERS "
	"(= CQ20_Length + CQ120_Length + CQ220_Length). Use this for raw meter totals.\n"
	"- Total_CQ20_Len: raw column from source data — prefer Total_CQ20_Length instead.\n"
	"- TotalLength: series total length in METERS.\n"
	"- DRollPercent: D Roll %. ALREADY a percentage. DO NOT multiply by 100.\n"
	"- CQ20_Target_%: per-series CQ20 target — varies by family/quality "
	"(typical range 0.92% to 2.35%, overall avg ~1.53%). "
	"Always use this column per series rather than a hardcoded constant.\n"
	"- Crew1_Pct through Crew4_Pct: % of series run by each crew. "
	"ALREADY percentages. These are for information only — "
	"NEVER use these to compute crew-specific CQ metrics.\n"
	"- All CQ*_Length columns (e.g. CQ20_Length, CQ120_Length): raw METERS. "
	"Divide by TotalLength * 100 to get percentage.\n"
	"- _Year, _Month: integer year/month derived from DateMfg. Use these for time filtering.\n"
	"- _Family: string version of Family column. Use this for family filtering.\n\n"

	"df_roll (after load_data processing):\n"
	"- TotCQ20RollLenPerc: Total CQ20 % of roll length. ALREADY a percentage. "
	"DO NOT multiply by 100.\n"
	"- Total_CQ20_Roll_meter_perc: same as TotCQ20RollLenPerc — redundant column.\n"
	"- Total_CQ20_Length: raw Total CQ20 defect length in METERS for the roll.\n"
	"- 'Roll Length': roll length in METERS. CRITICAL: column name has a space. "
	"Always use df_roll['Roll Length'], NEVER df_roll.Roll_Length.\n"
	"- _Crew: integer crew number (1-4) derived from Crew_Corrected. "
	"This is the accurate per-roll crew assignment. Always use _Crew for crew filtering.\n"
	"- All CQ*_Roll_Length columns: raw METERS.\n"
	"- All CQ*_Roll_meter_perc columns: ALREADY percentages. DO NOT multiply by 100.\n"
	"- _Year, _Month: integer year/month. Use for time filtering.\n"
	"- _Family: string family code. Use for family filtering.\n"
)

DT_CODE_CONTEXT = """
DT CODE REFERENCE (DTCode → Description → Category):
SCHEDULED/TECHNO (A codes):
  A11=Crew Meetings/RPP (Techno), A12=Break/Lunch (Lack of Operators),
  A13=Training, A21=Start Up Prep, A41=Scheduled PMs, A42=Cleaning,
  A43=E-Stop/Security Checks (Safety), A50/A53=Inventory Control (Planned),
  A51=Legal Holidays (Planned)

QUALITY CHANGE (B/F codes):
  B13=Rubber on MeasureX, B16=Quality Change, B17=QC Bleeder Cord,
  B20=Ramp Up/Down from QC, B21=QC Michelin/BFG, B31=QC Rubber Change,
  B32=QC Skim Change, B33=QC Pace Change, B41=Change Pose Fil Roll,
  B51=Heat Up Shrink Oven, B71=Waiting Due to Test, B72=Test,
  F81=Waiting on Creel, F82=Planned Short Creel Changeover

LACK OF MATERIAL (C codes):
  C12=Lack of Fabric, C31=Lack of Rubber, C41=Lack of Separators,
  C51=Lack of Operators, C52=Lack of Contractors,
  C61=No Consigne/Technical Support, C71=No Utilities

MAINTENANCE (D/Y codes):
  D11=Mechanical, D21=Electrical, D22=Automation,
  D61=New Modifications/Equipment, Y10=Parts Not Available

PRODUCTION EVENTS (E codes):
  E11=Broken Cables, E12=Crossed Cables, E13=Fabric Contamination,
  E17=Fabric Fold in Accumulator, E31=Rubber Contamination/Lumps,
  E32=Rubber Jam on Belt/E-Stop, E33=Cleaning Lower Rubber Supply Pan,
  E34=Compensator Jam, E41=Edge Trim/Broke Wire, E42=Tissue Stuck on Rollers,
  E43=Changing Mill Knives, E51=Raw Material Defect,
  E52=Fabric Shifting/Width Problems, E53=Fabric Split/Slack,
  E54=Incorrectly Labeled Fabric Roll, E71=Supplemental Cleaning

OPERATOR/MISC (F/G/I codes):
  F11=Operator Error, F12=Contractor Error, F13=Waiting Due to BMA,
  F21=Separators/Coils at Wind-Up, G1=Slow Downs, G11=Accident to Personnel,
  G21=Evacuation, G22=Speed Loss (Reason Not Entered), I1=Scrap Loss

MINUTE TYPE BREAKDOWN:
  ProdDTMin  = production/operator-caused downtime
  MtnDTMin   = unscheduled maintenance/machine downtime during a run
  SchedDTMin = planned/expected downtime
  QCMin      = quality/recipe change downtime (shift-level table only)
  Stop       = minutes the machine was completely stopped
"""

MACHINE_CODE_CONTEXT = """
MACHINE CODE REFERENCE:
  ZPMC01=Creel 1,        ZPMC02=Creel 2,         ZPMC03=Manipulators,
  ZPMC04=Prep Tables 1&2, ZPMC05=Splice Press,   ZPMC06=Calender/Camera System,
  ZPMC07=MeasureX,       ZPMC08=Brushing Unit,   ZPMC09=Overtension Unit,
  ZPMC10=Cooling Unit,   ZPMC11=Compensator,     ZPMC12=Pull Group,
  ZPMC13=Wind-Up,        ZPMC17=Scrap Machine,   ZPMC18=CTNC Machine,
  ZPMCLAB=Lab,           ZPME14=Extruder 1,      ZPME15=Extruder 2,
  ZPME16=Mill,           ZPMCGE=General Equipment
  Assembly codes add a suffix (e.g. ZPMC13-02 = Wind-Up sub-assembly 2).
"""
SCRAP_CONTEXT = """
SCRAP COLUMN REFERENCE:
  WgdBOSCableScrapKGs    = Bare cable scrap at series start (setup)
  WgdRubberScrapKgs      = Rubber scrap during production
  WgdCTNCTissueScrapKGs  = Tissue scrap removed at the CTNC repair post
  WgdCLTissueScrapKGs    = Tissue scrap created during production
  WgdEOSCableScrapKgs    = Bare cable scrap at series end (slowdown)
  TotalScrapKGs          = Sum of all scrap types for the shift record
  Scrap_Sq_Meters        = Total scrap in square meters of tissue
  Wgt M2                 = Weight per square meter for the quality (grams)
  Quality                = Rubber recipe/quality code being run
  Crew                   = Crew number who ran the shift
  Shift                  = M (Morning 07:30-19:30) or E (Evening 19:30-07:30)
NOTE: Records are per-shift, so a series spanning multiple shifts has multiple rows.
Always aggregate (SUM) when reporting totals for a series.
"""
# ---------------------------------------------------------------------------
# UI components
# ---------------------------------------------------------------------------
thinking_bubble = ui_module.build_thinking_bubble(html, INPUT_BG, GRAY, BORDER_COL)

app.index_string = '''
<!DOCTYPE html>
<html>
	<head>
		{%metas%}
		<title>{%title%}</title>
		{%favicon%}
		{%css%}
		<style>
			.dash-markdown * { color: #FFFFFF !important; }
		</style>
	</head>
	<body>
		{%app_entry%}
		<footer>
			{%config%}
			{%scripts%}
			{%renderer%}
		</footer>
	</body>
</html>
'''



app.layout = ui_module.build_mcal_layout(
	html,
	dcc,
	DARK_BG,
	NAVY,
	YELLOW,
	GRAY,
	WHITE,
	INPUT_BG,
	PANEL_BG,
	BORDER_COL,
	LOCAL_MODE,
	CQ_REPORT_URL,
	FOLDER_STRUCTURE,
)

# ---------------------------------------------------------------------------
# Upload filename helpers
# ---------------------------------------------------------------------------
ui_module.register_mcal_callbacks(
    app,
    BORDER_COL=BORDER_COL,
    CQ_COLUMN_SEMANTICS=CQ_COLUMN_SEMANTICS,
    CQ_DEFINITIONS=CQ_DEFINITIONS,
    CREW_DATA_NOTE=CREW_DATA_NOTE,
    FOLDER_STRUCTURE=FOLDER_STRUCTURE,
    INPUT_BG=INPUT_BG,
    Input=Input,
    MAX_TABULAR_ROWS=MAX_TABULAR_ROWS,
    NAVY=NAVY,
    Output=Output,
    State=State,
    WHITE=WHITE,
    YELLOW=YELLOW,
    _BOT_DOCS_FOLDER=_BOT_DOCS_FOLDER,
    _build_prompt=_build_prompt,
    _build_system_context=_build_system_context,
    _chunk_text_into_sections=_chunk_text_into_sections,
    _detect_export_format=_detect_export_format,
    _extract_text=_extract_text,
    _format_memory=_format_memory,
    _generate_doc_overview=_generate_doc_overview,
    _generate_export_file=_generate_export_file,
    _get_data=_get_data,
    _index_document_sections=_index_document_sections,
    _llm_complete=_llm_complete,
    _load_bot_memory=_load_bot_memory,
    _load_doc_file=_load_doc_file,
    _load_doc_index=_load_doc_index,
    _load_tabular_sheets=_load_tabular_sheets,
    _normalize_sheets=_normalize_sheets,
    _sandbox_exec=_sandbox_exec,
    _save_bot_memory=_save_bot_memory,
    _save_doc_dataframe=_save_doc_dataframe,
    _save_doc_file=_save_doc_file,
    _save_doc_index=_save_doc_index,
    _save_doc_text=_save_doc_text,
    _send_notification_email=_send_notification_email,
    dataiku=dataiku,
    date=date,
    datetime=datetime,
    dcc=dcc,
    dispatch_cq20_detail=dispatch_cq20_detail,
    dispatch_doc_download=dispatch_doc_download,
    dispatch_doc_lookup=dispatch_doc_lookup,
    dispatch_downtime_lookup=dispatch_downtime_lookup,
    dispatch_export_request=dispatch_export_request,
    dispatch_fault_lookup=dispatch_fault_lookup,
    dispatch_maintenance_lookup=dispatch_maintenance_lookup,
    dispatch_memory_write=dispatch_memory_write,
    dispatch_rubber_lookup=dispatch_rubber_lookup,
    dispatch_scrap_lookup=dispatch_scrap_lookup,
    dispatch_shift_lookup=dispatch_shift_lookup,
    dispatch_shift_summary=dispatch_shift_summary,
    dispatch_standard=dispatch_standard,
    extract_params=extract_params,
    extract_pg_params=extract_pg_params,
    html=html,
    logger=logger,
    no_update=no_update,
    pd=pd,
    px=px,
    re=re,
    route_question=route_question,
    thinking_bubble=thinking_bubble,
    traceback=traceback,
)
