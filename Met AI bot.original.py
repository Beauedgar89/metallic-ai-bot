from dash import html, dcc, Input, Output, State, no_update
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
	OVERALL_CQ20_TARGET = 0.2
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
_bot_memory_cache = None

_BOT_DOCS_FOLDER     = "MCAL_BOT_DOCS"
_DOC_INDEX_FILE      = "doc_index.json"
_doc_index_cache     = None

def _load_bot_memory() -> list:
	global _bot_memory_cache
	if _bot_memory_cache is not None:
		return _bot_memory_cache

	data = []
	try:
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_MEMORY_FOLDER)
			with folder.get_download_stream(_BOT_MEMORY_FILE) as f:
				data = json.load(f)
		else:
			if os.path.exists(_BOT_MEMORY_FALLBACK):
				with open(_BOT_MEMORY_FALLBACK, "r", encoding="utf-8") as f:
					data = json.load(f)
		logger.info("Bot memory loaded: %d entries", len(data))
	except FileNotFoundError:
		logger.info("No existing bot memory file — starting fresh.")
	except Exception as e:
		logger.warning("Could not load bot memory: %s", e)

	_bot_memory_cache = data
	return _bot_memory_cache


def _save_bot_memory(entries: list) -> bool:
	global _bot_memory_cache
	try:
		payload = json.dumps(entries, indent=2, ensure_ascii=False).encode("utf-8")
		if dataiku is not None:
			folder = dataiku.Folder(_BOT_MEMORY_FOLDER)
			with folder.get_writer(_BOT_MEMORY_FILE) as f:
				f.write(payload)
		else:
			with open(_BOT_MEMORY_FALLBACK, "wb") as f:
				f.write(payload)
		_bot_memory_cache = entries
		logger.info("Bot memory saved: %d entries", len(entries))
		return True
	except Exception as e:
		logger.error("Could not save bot memory: %s", e)
		return False


def _bot_memory_context_str() -> str:
	entries = _load_bot_memory()
	if not entries:
		return ""
	# Only inject user notes into system context — doc entries stay out of
	# every prompt and are only used during document selection/lookup.
	# Entries with no "type" field are treated as user_note for backward compat.
	user_notes = [
		e for e in entries
		if e.get("type", "user_note") == "user_note"
	]
	if not user_notes:
		return ""
	lines = ["PERSISTENT BOT MEMORY (facts the user has asked you to remember):"]
	for e in user_notes:
		lines.append(f"- [{e.get('timestamp', '?')}] {e['content']}")
	return "\n".join(lines)


def _build_system_context() -> str:
	lines = [f"You are {BOT_NAME}, an AI production assistant for the Metallic Calender at Michelin US2."]
	mem_str = _bot_memory_context_str()
	if mem_str:
		lines.append(mem_str)
	return "\n".join(lines) + "\n\n"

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
	try:
		import io
		dfs = pd.read_excel(io.BytesIO(file_bytes), sheet_name=None)
		chunks = []
		for sheet_name, df in dfs.items():
			chunks.append(f"Sheet: {sheet_name}")
			chunks.append(df.to_string(index=False))
		return "\n\n".join(chunks)
	except Exception as e:
		logger.error("XLSX extraction failed: %s", e)
		return ""


def _extract_text_from_csv(file_bytes: bytes) -> str:
	try:
		import io
		df = pd.read_csv(io.BytesIO(file_bytes))
		return df.to_string(index=False)
	except Exception as e:
		logger.error("CSV extraction failed: %s", e)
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

# ---------------------------------------------------------------------------
# Data cache — lazy-loaded on first use to avoid DSS backend startup timeout
# ---------------------------------------------------------------------------
_data_cache = {}

def _get_data():
	"""Load data on first call and cache it."""
	if not _data_cache:
		try:
			_data_cache["df_series"], _data_cache["df_roll"], _data_cache["column_maps"] = load_data()
			_data_cache["ready"] = True
			logger.info(
				"Data loaded: %d series, %d rolls",
				len(_data_cache["df_series"]),
				len(_data_cache["df_roll"]),
			)
		except Exception as e:
			logger.error("Data load failed: %s\n%s", e, traceback.format_exc())
			_data_cache["df_series"] = pd.DataFrame()
			_data_cache["df_roll"] = pd.DataFrame()
			_data_cache["column_maps"] = {
				"cq_to_ser_count": {},
				"cq_to_ser_length": {},
				"cq_to_ser_kgs": {},
				"all_cq_codes": [],
				"cq_to_roll_count": {},
				"cq_to_roll_length": {},
				"cq_to_roll_kgs": {},
			}
			_data_cache["ready"] = False
	return _data_cache["df_series"], _data_cache["df_roll"], _data_cache["column_maps"]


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
_RE_SERIES_ID = re.compile(r"^\d{1,5}-\d{2,4}$")          # e.g. 467-25
_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")              # e.g. 2025-03-15
_RE_LOCATION = re.compile(r"^[A-Z0-9]{3,10}$")             # e.g. ZPMC06
_RE_WO_TYPE = re.compile(r"^[A-Z]{1,3}$")                  # e.g. D, E
_RE_KEYWORD = re.compile(r"^[A-Za-z0-9 _\-]{1,50}$")       # safe substring
_RE_RUBBER_QUALITY = re.compile(r"^[A-Za-z0-9X]{4,20}$")   # e.g. 12554X33
_RE_DTCODE     = re.compile(r'^[A-Z]\d{1,2}$')   # e.g. D11, B20, G1, Y10
_RE_SHIFT_TYPE = re.compile(r'^[ME]$')             # M = Morning, E = Evening

def _validate(value, pattern, label):
	"""Validate a string value against a regex pattern. Raises ValueError if invalid."""
	if value is None:
		return None
	value = str(value).strip()
	if not value:
		return None
	if not pattern.match(value):
		raise ValueError(f"Invalid {label}: {value!r}")
	return value


def _validate_int(value, low, high, label):
	"""Validate an integer is within an expected range. Returns None if value is None."""
	if value is None:
		return None
	try:
		v = int(value)
	except (TypeError, ValueError):
		raise ValueError(f"Invalid {label}: {value!r} — expected integer")
	if not (low <= v <= high):
		raise ValueError(f"{label} out of range [{low}, {high}]: {v}")
	return v


def _safe_quote(value):
	"""Escape a validated string for SQL single-quote context.
	This is a SECONDARY defense — the primary defense is regex validation above.
	"""
	return str(value).replace("'", "''")


def _pg_query(sql):
	"""Execute a SQL query against the Postgres connection and return a DataFrame."""
	try:
		logger.debug("SQL: %s", sql[:500])
		if dataiku is not None:
			executor = dataiku.SQLExecutor2(connection=PG_CONNECTION_NAME)
			return executor.query_to_df(sql)
		else:
			from dataiku_remote import pg_query
			return pg_query(sql)
	except Exception as e:
		logger.error("Postgres query error: %s\n%s", e, traceback.format_exc())
		return pd.DataFrame()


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
_SAFE_BUILTINS = {
	"abs": abs,
	"all": all,
	"any": any,
	"bool": bool,
	"dict": dict,
	"enumerate": enumerate,
	"filter": filter,
	"float": float,
	"format": format,
	"frozenset": frozenset,
	"hasattr": hasattr,
	"int": int,
	"isinstance": isinstance,
	"len": len,
	"list": list,
	"map": map,
	"max": max,
	"min": min,
	"range": range,
	"reversed": reversed,
	"round": round,
	"set": set,
	"slice": slice,
	"sorted": sorted,
	"str": str,
	"sum": sum,
	"tuple": tuple,
	"type": type,
	"zip": zip,
	"True": True,
	"False": False,
	"None": None,
}

# Patterns that should never appear in LLM-generated code
_BLOCKED_PATTERNS = re.compile(
	r"\b("
	r"import\s|from\s\w+\s+import|"
	r"__import__|"
	r"exec\s*\(|eval\s*\(|compile\s*\(|"
	r"open\s*\(|"
	r"os\.|sys\.|subprocess\.|shutil\.|pathlib\.|"
	r"globals\s*\(|locals\s*\(|"
	r"getattr\s*\(|setattr\s*\(|delattr\s*\(|"
	r"__builtins__|__class__|__subclasses__|__bases__|"
	r"breakpoint\s*\(|"
	r"requests\.|urllib\.|http\.|socket\.|"
	r"pickle\.|shelve\.|"
	r"rmtree|unlink|remove\s*\("
	r")\b",
	re.IGNORECASE,
)


def _sandbox_exec(code, extra_vars=None):
	"""Execute code in a restricted environment. Returns the local namespace.

	Raises RuntimeError if the code contains blocked patterns.
	"""
	# Static scan for dangerous patterns
	if _BLOCKED_PATTERNS.search(code):
		matches = _BLOCKED_PATTERNS.findall(code)
		logger.warning("Blocked code patterns detected: %s", matches)
		raise RuntimeError(
			f"Generated code contains blocked operations: {', '.join(matches)}. "
			"Please rephrase your question."
		)

	restricted_globals = {"__builtins__": _SAFE_BUILTINS}
	if extra_vars:
		restricted_globals.update(extra_vars)

	local_ns = {}
	try:
		exec(code, restricted_globals, local_ns)
	except Exception as e:
		logger.error("Sandbox exec error: %s\nCode:\n%s", e, code[:1000])
		raise
	return local_ns


# ---------------------------------------------------------------------------
# LLM helper with token tracking
# ---------------------------------------------------------------------------
_llm_call_log = []  # In-memory log of LLM calls for this session

def _validate_model_ids():
	"""On startup, verify each model ID in PURPOSE_TO_MODEL resolves without error."""
	if dataiku is None:
		return
	try:
		client = dataiku.api_client()
		project = client.get_project(dataiku.default_project_key())
		seen = set()
		for purpose, model_id in PURPOSE_TO_MODEL.items():
			if model_id in seen:
				continue
			seen.add(model_id)
			try:
				project.get_llm(model_id)
				logger.info("Model OK: %s", model_id)
			except Exception as e:
				logger.error("Model INVALID: %s — %s", model_id, e)
	except Exception as e:
		logger.warning("Model validation skipped: %s", e)

_validate_model_ids()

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
	"router":                  "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
	"shift_summary_report":    "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
	"data_lookup_codegen":     "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
	"custom_chart_codegen":    "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
	"general":                 "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs",
}

_DEFAULT_MODEL = "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs"


def _get_llm(model_id: str = None):
	"""Return a Dataiku LLM handle for the given model ID."""
	llm_id = model_id or _DEFAULT_MODEL
	if dataiku is not None:
		client = dataiku.api_client()
		project = client.get_project(dataiku.default_project_key())
	else:
		from dataiku_remote import get_project
		project = get_project()
	return project.get_llm(llm_id)


def _llm_complete(prompt, purpose="general"):
	"""Call the LLM and log the interaction for token/cost tracking.

	Model is selected automatically based on purpose via PURPOSE_TO_MODEL.
	Returns the response text. Raises on failure so callers can handle.
	"""
	model_id = PURPOSE_TO_MODEL.get(purpose, _DEFAULT_MODEL)
	# Extract short model name for readable logs (last segment after final colon)
	model_short = model_id.split(":")[-1]

	start = datetime.now()
	llm = _get_llm(model_id)
	completion = llm.new_completion()
	completion.with_message(prompt)
	response = completion.execute()
	elapsed_ms = (datetime.now() - start).total_seconds() * 1000

	_llm_call_log.append({
		"timestamp":      start.isoformat(),
		"purpose":        purpose,
		"model":          model_short,
		"prompt_chars":   len(prompt),
		"response_chars": len(response.text),
		"elapsed_ms":     round(elapsed_ms),
	})
	logger.info(
		"LLM call [%s] via %s: %d prompt chars → %d response chars in %.0f ms",
		purpose, model_short, len(prompt), len(response.text), elapsed_ms,
	)
	return response.text


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------
def route_question(user_input, memory):
	"""Classify a user question into one of nine buckets."""

	router_prompt = _build_system_context() + """You are a routing classifier for the Metallic AI Assistant, a manufacturing data chatbot for the Metallic Calender at Michelin US2.
Your ONLY job is to classify the user's question into exactly one category.
Return ONLY the category name - nothing else. No explanation, no punctuation.

CATEGORIES:

STANDARD_REPORT - The user wants CQ production analysis from the standard report library.
The library can produce these charts and breakdowns:
- CQ % of series length by family (bar chart)
- CQ % of roll length by crew (bar chart - uses per-roll crew assignment)
- CQ theoretical weight by family and by crew (bar charts)
- CQ % trend across series (line chart with average line)
- CQ theoretical weight trend across series (line chart)
- CQ20 actual % vs target per series (line chart, green/red markers)
- CQ % by crew monthly trend (multi-line, one line per crew - from roll data)
- D Roll % trend by series (line chart with 95% target)
- CQ defect length as % of total production length (bar chart, all CQ codes)
- CQ theoretical weight by code (bar chart, all CQ codes)
- Multi-CQ comparison (side-by-side bars for selected CQ codes)
- Single series detail (stat cards + crew participation % + bar charts)
- Period overview with summary stat cards (totalized)
Use STANDARD_REPORT when the question maps to any of the above, even if the user
phrases it differently (e.g., "how is CQ20 doing by crew" = CQ % by crew bar chart).
IMPORTANT: If the user requests a specific chart TYPE (line, scatter, heatmap) 
that differs from the standard bar/target charts, OR asks for a metric 
broken down by BOTH crew AND time period (monthly trend per crew), 
route to CUSTOM_CHART instead.

CUSTOM_CHART - The user wants a chart or visualization that is NOT in the standard
report list above and/or is NOT about the Postgres datasets (shift calendar, maintenance,
Level 2 messages, CQ20 detail, or rubber pallets).
Examples: scatter plots, heatmaps, pie charts, custom axis combinations.
Also use CUSTOM_CHART when the user wants to modify a previous chart.
- "Crew 1's CQ20 % as a line chart over 6 months" → CUSTOM_CHART
  (user specified chart type AND wants time-series breakdown by crew)

DATA_LOOKUP - The user wants a single fact, number, short list, or definition from the
production data (df_series or df_roll) - not a chart.
Examples: "how many series last month?", "which crew had the most CQ7?",
"what does CQ32 mean?", "list families in January".

SHIFT_LOOKUP - The user is asking about crew scheduling, shift assignments, or work
planning. This includes:
- "Who is working on [date]?" or "What crew works [day shift/night shift] on [date]?"
- "When does Crew 3 work next week?" or "Show me Crew 2's schedule for July"
- "I'm on Crew 1, when do I work this month?"
- "What days is Crew 4 off in August?"
- "What crews worked over the weekend?"
- "Who worked this past Saturday and Sunday?"
- "What crews ran last weekend?"
Relative time references like "the weekend", "last weekend", "this weekend", "yesterday",
"last week" etc. are valid — do NOT classify these as CLARIFY.
This is ONLY for schedule/planning questions. If the user asks about crew PRODUCTION
RESULTS, use STANDARD_REPORT or DATA_LOOKUP instead.

SHIFT_SUMMARY - The user wants a production recap or report of what happened during a shift.
This includes:
- "Give me a summary of last night's shift"
- "How did the morning shift go?"
- "Give me a shift report"
- "What happened on the E shift last Tuesday?"
- "Recap of tonight's shift"
- "How did we do this morning?"
- "What was the shift like yesterday?"
- "Can I get a production summary for last night?"
- Any request for a shift overview that combines production, downtime, CQ, and scrap data
KEY DISTINCTION: SHIFT_SUMMARY = what HAPPENED during a shift (production results, downtime, CQ, scrap).
SHIFT_LOOKUP = schedule/planning questions only (who works when, crew rotation, days off).
A request for a "summary", "recap", "report", or "how did we do" is ALWAYS SHIFT_SUMMARY, never SHIFT_LOOKUP.

MAINTENANCE_LOOKUP - The user is asking about maintenance work orders, breakdowns,
repairs, or interventions from the BMA system. This includes:
- "Were there any breakdowns last Tuesday?"
- "What maintenance was done during series 467-25?"
- "Show me all D-type work orders this month"
- "Any maintenance on ZPMC06 in March?"
- "Could maintenance have affected series 468-25?"

DOWNTIME_LOOKUP - The user is asking about production downtime, stops, lost time, or
downtime categories/codes from the calender operation log. This includes:
- "How much downtime did we have in series 467-25?"
- "What caused the most stops last month?"
- "Show me all D11 events in March"
- "Which machine had the most downtime for crew 3 in Q1?"
- "How many creel changes happened last week?"
- "How much production downtime vs maintenance downtime in January?"
- "What was the biggest source of lost time in series 468-25?"
- "Show me all E41 events on ZPMC06 this year"
KEY DISTINCTION: MAINTENANCE_LOOKUP answers "what work orders exist in BMA" (the repair
system). DOWNTIME_LOOKUP answers "how much time was lost and why" (the production log).
A question about downtime duration, categories, or causes → DOWNTIME_LOOKUP.
A question about work orders, repairs, or BMA records → MAINTENANCE_LOOKUP.

SCRAP_LOOKUP - The user is asking about scrap weights, scrap types, or scrap amounts
for a series, crew, quality, or time period. This includes:
- "How much scrap did series 467-24 produce?"
- "What was the scrap breakdown for series 467-24?"
- "How much CL tissue scrap did crew 3 have last month?"
- "Which quality had the most scrap in Q1?"
- "Show me BOS cable scrap for March"
- "What was the total scrap in kg for last week?"
- "How much CTNC scrap happened in series 470-25?"
This covers all scrap types: cable scrap (BOS/EOS), tissue scrap (CL/CTNC),
rubber scrap, and total scrap KGs or square meters.

FAULT_LOOKUP - The user wants to see Level 2 production messages (fault printer messages)
for a specific series, roll, or narrow time window. This includes:
- "Show me all messages for series 467-25"
- "What faults happened during roll 8 of series 467-25?"
- "Show me all Feeder messages in series 484-25"
- "Any speed changes during series 470-25?"
IMPORTANT: If the question is broad (all messages this year, all faults for a machine,
no series/roll/date scope), still classify as FAULT_LOOKUP - the handler will redirect.

CQ20_DETAIL - The user wants event-level CQ20 defect detail - positions, zones, top vs
bottom, lengths - for a specific series or roll. This includes:
- "Where did CQ20s happen in series 467-25?"
- "Was it mostly top or bottom skim in series 468-25?"
- "Show me CQ20 positions in roll 9 of series 468-25"
- "Which zone had the most CQ20s in series 470-25?"
This is different from STANDARD_REPORT which shows aggregated CQ20 percentages.
CQ20_DETAIL shows the individual detection events with meterage positions.

RUBBER_LOOKUP - The user is asking about rubber pallets, rubber quality, or rubber
consumption for a series or time period. This includes:
- "What pallets were consumed in series 467-25?"
- "Which group made the most rubber for quality 12554X33 last month?"
- "Show me rubber info for series 468-25"
- "How many pallets of 23420X04 did we use in April?"

DOC_DOWNLOAD - The user wants to download or retrieve a copy of an uploaded document file.
This includes:
- "Download the winch manual"
- "Can you give me a copy of that procedure?"
- "Send me the maintenance guide"
- "Get me the [document name] file"
- Any request to retrieve the actual file itself, not ask a question from it
KEY DISTINCTION: DOC_LOOKUP = answer a question using a document's content.
DOC_DOWNLOAD = give me the file to save to my computer.

DOC_LOOKUP - The user wants to ask a question that should be answered by referencing
an uploaded document. This includes:
- "What does the procedure say about CQ20?"
- "According to the document, what is the limit for CQ7?"
- "What's in the uploaded files?"
- "List the documents you have"
- "Check the procedure doc for Family 1055"
- "What documents do you have access to?"
- Any question that implies the answer lives in a saved reference document

MEMORY_WRITE - The user wants to save, recall, or delete something from bot memory.
This includes:
- "Remember that CQ20 target for Family 1055 is 0.15%"
- "Save this to memory: ..."
- "What do you have in memory?" or "What do you remember?"
- "Forget what you know about..."
- "Clear all memory"
- "Add a note: ..."
- "Don't forget that..."

EXPORT_REQUEST - The user wants to export, download, or save chat content as a file.
This includes:
- "Export the shift summary"
- "Can you give me that as a PDF?"
- "Download the shift report"
- "Save that as a Word doc"
- "Export this to a document"
- "Give me a printable version of that"
- "Export that as a text file"
- Any request to convert chat output to a downloadable file
KEY DISTINCTION: EXPORT_REQUEST is ONLY about generating a downloadable file from
existing chat content. It is NOT about displaying data or generating charts.

CLARIFY - The question is too vague or missing critical information to act on.
Examples: "tell me about CQ20", "how are we doing?", "show me a chart"
IMPORTANT: Phrases like "tell me about", "what about", "how is/are" followed by JUST a
CQ code - even WITH a time period - are CLARIFY.
EXCEPTION: If the user specifies a crew or family AND a time period with a vague verb,
this is STANDARD_REPORT.
Also use CLARIFY when a question needs a time period and none was provided,
UNLESS the question clearly applies to all data or doesn't need a time filter.

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}

Return ONLY one of: STANDARD_REPORT, CUSTOM_CHART, DATA_LOOKUP, SHIFT_LOOKUP, SHIFT_SUMMARY, EXPORT_REQUEST, MAINTENANCE_LOOKUP, FAULT_LOOKUP, CQ20_DETAIL, RUBBER_LOOKUP, CLARIFY, DOWNTIME_LOOKUP, SCRAP_LOOKUP, MEMORY_WRITE, DOC_LOOKUP """

	history_str = _format_memory(memory)
	prompt = router_prompt.format(history=history_str, question=user_input)

	try:
		result = _llm_complete(prompt, purpose="router").strip().upper()

		valid_buckets = {
			"STANDARD_REPORT",
			"CUSTOM_CHART",
			"DATA_LOOKUP",
			"CLARIFY",
			"SHIFT_LOOKUP",
			"SHIFT_SUMMARY",
			"EXPORT_REQUEST",
			"MAINTENANCE_LOOKUP",
			"FAULT_LOOKUP",
			"CQ20_DETAIL",
			"RUBBER_LOOKUP",
			"DOWNTIME_LOOKUP",
			"SCRAP_LOOKUP",
			"MEMORY_WRITE",
			"DOC_LOOKUP",
			"DOC_DOWNLOAD",
		}
		if result not in valid_buckets:
			logger.warning("Router returned invalid bucket: %s — defaulting to CLARIFY", result)
			return "CLARIFY"
		return result

	except Exception as e:
		logger.error("Router failed: %s", e)
		return "CLARIFY"


# ---------------------------------------------------------------------------
# Memory helpers
# ---------------------------------------------------------------------------
def _format_memory(memory):
	"""Convert memory list to readable string for LLM context."""
	if not memory:
		return "(no prior conversation)"
	lines = []
	for msg in memory:
		role = "User" if msg["role"] == "user" else "Assistant"
		# Truncate long assistant responses in memory to save tokens
		content = msg["content"]
		if role == "Assistant" and len(content) > 300:
			content = content[:300] + "..."
		lines.append(f"{role}: {content}")
	return "\n".join(lines)


# ---------------------------------------------------------------------------
# Parameter extractors
# ---------------------------------------------------------------------------
def extract_params(user_input, memory):
	"""Extract structured parameters from a STANDARD_REPORT question."""

	today = date.today()
	today_str = today.strftime("%B %d, %Y")
	current_year = today.year
	current_month = today.month
	last_month = 12 if current_month == 1 else current_month - 1
	last_month_year = current_year - 1 if current_month == 1 else current_year

	extractor_prompt = """You are a parameter extractor for a manufacturing data chatbot.
Given a user question about CQ production data, extract the structured parameters needed
to generate the correct report.

Today is {today}.

Return ONLY valid JSON with these fields - no explanation, no markdown, no backticks:
{{
	"report_type": one of "cq_focus", "aggregate", "multi_cq", "totalized", "series",
	"cq_codes": list of CQ codes mentioned (e.g., ["CQ20"], ["CQ10", "CQ24"], ["Total_CQ20"]),
	"years": list of year integers (e.g., [2025]),
	"months": list of month integers 1-12 (e.g., [3] for March),
	"crews": list of crew integers 1-4 (e.g., [2]),
	"families": list of family code strings (e.g., ["1055", "1060"]),
	"series_id": series ID string if mentioned (e.g., "1234-25") or null,
	"series_ids": list of series ID strings if user references multiple (e.g. ["414-26", "415-26"]) or []
}}

RULES FOR series_ids:
- If the user says "those series", "those IDs", "for those", "for each of those", etc.,
  look at the MOST RECENT assistant message in the conversation history and extract
  all series IDs mentioned (pattern: digits-digits, e.g. "467-25", "414-26").
  Populate series_ids with that list.
- If only one series is referenced, use series_id (not series_ids).
- series_ids takes priority over series_id when multiple IDs are present.

RULES FOR report_type:
- "series" -> user asks about a specific series by ID (e.g., "show me series 1234-25")
- "cq_focus" -> user asks about a SINGLE CQ code (e.g., "CQ20 by crew", "CQ7 breakdown")
- "multi_cq" -> user asks to COMPARE two or more CQ codes (e.g., "compare CQ10 and CQ24")
- "aggregate" -> user asks about crew or family performance WITHOUT a specific CQ code
  (e.g., "how did Crew 3 do?", "show me Family 1055 results")
- "totalized" -> user asks for an overview or summary of a period
  (e.g., "overview for March", "summary of 2025", "how did we do this year?")

RULES FOR cq_codes:
- Always use the format "CQxx" (e.g., "CQ20", "CQ7", "CQ120")
- The ONLY CQ code that has a "Total_" version is CQ20: "Total_CQ20" = CQ20 + CQ120 + CQ220
- When user says "CQ20" without specifying manual vs Cognex, use "Total_CQ20"
- When user says "CQ120" or "CQ220" specifically, use those exact codes
- For ALL other CQ codes (CQ7, CQ10, CQ14, CQ24, CQ25, CQ27, etc.), use the code as-is
  with NO "Total_" prefix. There is no Total_CQ10, Total_CQ7, etc.
- If no specific CQ code is mentioned, return an empty list []

RULES FOR time resolution:
- "this year" -> [{current_year}]
- "last year" -> [{last_year}]
- "this month" -> months: [{current_month}], years: [{current_year}]
- "last month" -> months: [{last_month}], years: [{last_month_year}]
- "January" (no year) -> months: [1], years: [{current_year}]
- "Q1" -> months: [1, 2, 3]
- "Q2" -> months: [4, 5, 6]
- "Q3" -> months: [7, 8, 9]
- "Q4" -> months: [10, 11, 12]
- "year to date" or "YTD" -> months: [1 through {current_month}], years: [{current_year}]
- If no time period mentioned, return empty lists for both years and months

RULES FOR crews and families:
- Crew numbers are integers 1-4
- Family codes are strings (e.g., "1055") - preserve exactly as the user states them
- If not mentioned, return empty lists

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}

Return ONLY the JSON object."""

	history_str = _format_memory(memory)
	prompt = extractor_prompt.format(
		today=today_str,
		history=history_str,
		question=user_input,
		current_year=current_year,
		last_year=current_year - 1,
		current_month=current_month,
		last_month=last_month,
		last_month_year=last_month_year,
	)

	try:
		raw = _llm_complete(prompt, purpose="extract_params")
		raw = raw.strip().replace("```json", "").replace("```", "").strip()
		params = json.loads(raw)

		valid_reports = {"cq_focus", "aggregate", "multi_cq", "totalized", "series"}
		if params.get("report_type") not in valid_reports:
			logger.warning("Invalid report_type: %s", params.get("report_type"))
			return None

		params["years"] = [
			y for y in params.get("years", []) if isinstance(y, int) and 2015 <= y <= 2030
		]
		params["months"] = [
			m for m in params.get("months", []) if isinstance(m, int) and 1 <= m <= 12
		]
		params["crews"] = [
			c for c in params.get("crews", []) if isinstance(c, int) and 1 <= c <= 4
		]
		params["families"] = [str(f) for f in params.get("families", [])]

		valid_cq_prefix = {"CQ", "Total_CQ"}
		params["cq_codes"] = [
			c for c in params.get("cq_codes", []) if any(c.startswith(p) for p in valid_cq_prefix)
		]

		# Validate series_id format if present
		sid = params.get("series_id")
		if sid:
			try:
				params["series_id"] = _validate(sid, _RE_SERIES_ID, "series_id")
			except ValueError:
				logger.warning("Invalid series_id from extractor: %s", sid)
				params["series_id"] = None
		else:
			params["series_id"] = None

		logger.info("Extracted params: %s", params)
		return params

	except json.JSONDecodeError as e:
		logger.error("JSON parse error in extract_params: %s\nRaw: %s", e, raw[:500])
		return None
	except Exception as e:
		logger.error("extract_params failed: %s\n%s", e, traceback.format_exc())
		return None


def extract_pg_params(user_input, memory):
	"""Extract structured parameters for Postgres dataset queries."""

	today = date.today()
	today_str = today.strftime("%B %d, %Y")
	current_year = today.year
	current_month = today.month
	last_month = 12 if current_month == 1 else current_month - 1
	last_month_year = current_year - 1 if current_month == 1 else current_year

	extractor_prompt = """You are a parameter extractor for a manufacturing data chatbot.
Extract structured parameters from the user's question about shift schedules,
maintenance work orders, Level 2 fault messages, CQ20 detail, or rubber pallets.

Today is {today}.

Return ONLY valid JSON with these fields - no explanation, no markdown, no backticks:
{{
	"series_id": series ID string if mentioned (e.g., "467-25") or null,
	"series_ids": list of series ID strings if multiple series are referenced (e.g., ["414-26", "415-26", "441-26"]) or [],
	"roll_num": roll number integer if mentioned or null,
	"crew_num": crew number integer 1-4 if mentioned or null,
	"date_start": start date string "YYYY-MM-DD" if a date/period is mentioned or null,
	"date_end": end date string "YYYY-MM-DD" if a date/period is mentioned or null,
	"keyword": search keyword/substring if the user wants to filter messages or descriptions (e.g., "Feeder", "measurex", "camera") or null,
	"location": machine location code if mentioned (e.g., "ZPMC06", "ZPMC13") or null,
	"wo_type": work order type if mentioned - "D" for breakdown/unplanned, "E" for planned - or null,
	"cq20_type": CQ20 type if mentioned - 120 for top, 220 for bottom - or null,
	"rubber_quality": rubber quality code if mentioned (e.g., "12554X33") or null,
	"group_num": rubber group number if mentioned or null,
	"is_broad_query": true if the query covers a large scope (whole year, all data, no series/date filter) - false otherwise,
	"dtcode": specific DT code if mentioned (e.g. "D11", "C31", "B20") or null,
	"shift_type": "M" or "E" if the user mentions morning or evening shift or null,
	"downtime_type": "prod" if user asks about production downtime, "mtn" for maintenance downtime, "sched" for scheduled downtime, "qc" for quality change downtime, or null for all types,
	"query_level": "shift" if user asks about creel changes or QC minutes or wants a crew/shift summary, otherwise "event",
	"is_ambiguous": true if the time reference is genuinely ambiguous and needs clarification before acting (see rules below), false otherwise
}}

RULES FOR date resolution:
- "today" -> date_start and date_end = "{today_iso}"
- "yesterday" -> the day before today
- "this week" -> Monday through Sunday of current week
- "last week" -> Monday through Sunday of previous week
- "the weekend" or "last weekend" or "this past weekend" or "over the weekend" -> the most recent Saturday and Sunday before today (date_start = most recent Saturday, date_end = most recent Sunday)
- "this weekend" -> the upcoming Saturday and Sunday
- "this month" -> first to last day of {current_month}/{current_year}
- "last month" -> first to last day of {last_month}/{last_month_year}
- "March" (no year) -> 2025-03-01 to 2025-03-31 (assume current context year)
- "next week", "next month" -> calculate accordingly from today
- A specific date like "January 15" -> both start and end = that date
- If no date or series is mentioned and the question is open-ended, set is_broad_query = true

RULES FOR SHIFT SUMMARY temporal resolution (applies when the question is a shift recap/summary):
- "last night" or "last E shift" or "last evening shift" → shift_type: "E", date_start: yesterday's date, is_ambiguous: false
- "this morning" or "last M shift" or "last morning shift" → shift_type: "M", date_start: today's date, is_ambiguous: false
- "tonight's shift" → shift_type: "E", date_start: today's date, is_ambiguous: false
- "yesterday" with no shift specified → is_ambiguous: true, date_start: yesterday's date, shift_type: null
- "last shift" with no shift type → is_ambiguous: true
- A specific date with a shift type → use that date and shift_type, is_ambiguous: false
- A specific date with no shift type → is_ambiguous: true, date_start: that date

RULES FOR series_ids:
- If the user says "those series", "those IDs", "for those", "for each of those",
  "all of those", or any similar reference to a previous list, look at the MOST
  RECENT assistant message in the conversation history and extract all series IDs
  (pattern: digits-digits, e.g. "467-25", "414-26") into series_ids.
- If only one series is referenced, use series_id and leave series_ids as [].
- If multiple series are explicitly named in the user's message, put them in series_ids.
- series_ids takes priority over series_id when multiple IDs are present.

RULES FOR is_broad_query:
- true: "show me all messages this year", "all breakdowns", "every CQ20", no scope given
- false: question includes a series_id, a specific roll, a specific date, or a narrow window (single week/month)

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}

Return ONLY the JSON object."""

	history_str = _format_memory(memory)
	prompt = extractor_prompt.format(
		today=today_str,
		today_iso=today.strftime("%Y-%m-%d"),
		history=history_str,
		question=user_input,
		current_year=current_year,
		current_month=current_month,
		last_month=last_month,
		last_month_year=last_month_year,
	)

	try:
		raw = _llm_complete(prompt, purpose="extract_pg_params")
		raw = raw.strip().replace("```json", "").replace("```", "").strip()
		params = json.loads(raw)

		# ---- Validate every field before it touches SQL ----
		params["series_id"] = _validate(
			params.get("series_id"), _RE_SERIES_ID, "series_id"
		) if params.get("series_id") else None

		raw_ids = params.get("series_ids", [])
		validated_ids = []
		for sid in raw_ids:
			try:
				v = _validate(str(sid).strip(), _RE_SERIES_ID, "series_id")
				if v:
					validated_ids.append(v)
			except ValueError:
				logger.warning("Invalid series_id in list: %s", sid)
		params["series_ids"] = validated_ids

		params["roll_num"] = _validate_int(
			params.get("roll_num"), 1, 200, "roll_num"
		)

		params["crew_num"] = _validate_int(
			params.get("crew_num"), 1, 4, "crew_num"
		)

		params["date_start"] = _validate(
			params.get("date_start"), _RE_DATE, "date_start"
		) if params.get("date_start") else None

		params["date_end"] = _validate(
			params.get("date_end"), _RE_DATE, "date_end"
		) if params.get("date_end") else None

		params["keyword"] = _validate(
			params.get("keyword"), _RE_KEYWORD, "keyword"
		) if params.get("keyword") else None

		params["location"] = _validate(
			str(params.get("location", "")).upper(), _RE_LOCATION, "location"
		) if params.get("location") else None

		params["wo_type"] = _validate(
			str(params.get("wo_type", "")).upper(), _RE_WO_TYPE, "wo_type"
		) if params.get("wo_type") else None

		params["cq20_type"] = _validate_int(
			params.get("cq20_type"), 120, 220, "cq20_type"
		)

		params["rubber_quality"] = _validate(
			params.get("rubber_quality"), _RE_RUBBER_QUALITY, "rubber_quality"
		) if params.get("rubber_quality") else None

		params["group_num"] = _validate_int(
			params.get("group_num"), 1, 99, "group_num"
		)

		params["is_broad_query"] = bool(params.get("is_broad_query", False))
		
		params["dtcode"] = _validate(
			str(params.get("dtcode", "")).upper(), _RE_DTCODE, "dtcode"
		) if params.get("dtcode") else None

		params["shift_type"] = _validate(
			str(params.get("shift_type", "")).upper(), _RE_SHIFT_TYPE, "shift_type"
		) if params.get("shift_type") else None

		valid_dt_types = {"prod", "mtn", "sched", "qc", None}
		raw_dt_type = params.get("downtime_type")
		params["downtime_type"] = raw_dt_type if raw_dt_type in valid_dt_types else None

		params["query_level"] = "shift" if params.get("query_level") == "shift" else "event"
		params["is_ambiguous"] = bool(params.get("is_ambiguous", False))
		

		logger.info("Extracted PG params: %s", params)
		return params

	except ValueError as e:
		logger.warning("Validation failed in extract_pg_params: %s", e)
		return None
	except json.JSONDecodeError as e:
		logger.error("JSON parse error in extract_pg_params: %s", e)
		return None
	except Exception as e:
		logger.error("extract_pg_params failed: %s\n%s", e, traceback.format_exc())
		return None

# ---------------------------------------------------------------------------
# Shift summary helper — finds series active during a shift window
# ---------------------------------------------------------------------------
def _get_series_in_shift(shift_start_dt, shift_end_dt, df_series):
	"""
	Find series that were active, completed, or in-progress during a shift window.

	A series START time  = its own DateMfg.
	A series END time    = the next series' DateMfg (calender runs continuously).
	The last series in the dataset has no known end time (None).

	Returns:
		active_df      — all series that overlap with the shift window
		completed_df   — series whose end (next series start) fell within the shift
		in_progress_df — series still running at shift end
	"""
	if df_series.empty:
		return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

	df = df_series.sort_values("DateMfg").reset_index(drop=True).copy()

	# End time of each series = start time of the next one
	df["_SeriesEnd"] = df["DateMfg"].shift(-1)

	shift_start = pd.Timestamp(shift_start_dt)
	shift_end   = pd.Timestamp(shift_end_dt)

	# Active = started before shift end AND (ended after shift start OR no end yet)
	active_mask = (
		(df["DateMfg"] < shift_end) &
		(df["_SeriesEnd"].isna() | (df["_SeriesEnd"] > shift_start))
	)
	active = df[active_mask].copy()

	if active.empty:
		return active, pd.DataFrame(), pd.DataFrame()

	# Completed = end time fell within the shift window
	completed = active[
		active["_SeriesEnd"].notna() &
		(active["_SeriesEnd"] <= shift_end)
	].copy()

	# In progress at shift end = no known end OR end is after shift_end
	in_progress = active[
		active["_SeriesEnd"].isna() |
		(active["_SeriesEnd"] > shift_end)
	].copy()

	return active, completed, in_progress

def _get_rolls_in_shift(shift_start_dt, shift_end_dt, df_roll):
	"""
	Find rolls active during a shift window.

	Roll START time = its own DateMfg.
	Roll END time   = next roll's DateMfg within the same series.
	The last roll of a series has no known end (None).

	Returns a DataFrame of rolls that overlap with the shift window.
	"""
	if df_roll.empty:
		return pd.DataFrame()

	df = df_roll.sort_values(["Ser_ID", "DateMfg"]).reset_index(drop=True).copy()

	# End time of roll N = start time of roll N+1 within the same series
	df["_RollEnd"] = df.groupby("Ser_ID")["DateMfg"].shift(-1)

	shift_start = pd.Timestamp(shift_start_dt)
	shift_end   = pd.Timestamp(shift_end_dt)

	active_mask = (
		(df["DateMfg"] < shift_end) &
		(df["_RollEnd"].isna() | (df["_RollEnd"] > shift_start))
	)

	return df[active_mask].copy()

# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------
def _detect_export_format(text: str):
	"""Return 'pdf', 'docx', or 'txt' if text looks like a format selection."""
	t = text.lower().strip()
	if any(w in t for w in ["pdf", ".pdf"]):
		return "pdf"
	if any(w in t for w in ["word", "docx", ".doc"]):
		return "docx"
	if any(w in t for w in ["text", "txt", ".txt", "plain"]):
		return "txt"
	return None


def _find_export_candidates(memory: list) -> list:
	"""Scan recent memory for substantial bot responses. Returns up to 3 candidates."""
	candidates = []
	for msg in reversed(memory):
		if msg.get("role") == "assistant":
			content = msg.get("content", "")
			if len(content) > 150:
				first_line = content.strip().split("\n")[0]
				label = re.sub(r'[*#]', '', first_line).strip()[:60]
				if not label:
					label = f"Response ({len(content)} chars)"
				candidates.append({"content": content, "label": label})
				if len(candidates) >= 3:
					break
	return candidates


def _clean_markdown(text: str) -> str:
	"""Strip markdown formatting for plain text and PDF use."""
	text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
	text = re.sub(r'\*(.+?)\*', r'\1', text)
	text = re.sub(r'^#{1,6}\s*', '', text, flags=re.MULTILINE)
	text = re.sub(r'^\s*[-]\s+', '- ', text, flags=re.MULTILINE)
	return text

def _break_long_words(text: str, max_chars: int = 60) -> str:
	"""Break unbreakable tokens (URLs, table separators, etc.) so fpdf2 
	doesn't throw 'Not enough horizontal space to render a single character'.
	60 chars at 10pt Helvetica ≈ 127mm — safely under the 164mm cell width.
	"""
	words = text.split(' ')
	broken = []
	for word in words:
		if len(word) > max_chars:
			broken.extend(word[i:i + max_chars] for i in range(0, len(word), max_chars))
		else:
			broken.append(word)
	return ' '.join(broken)

def _generate_txt_bytes(content: str, title: str) -> bytes:
	"""Generate plain text file bytes."""
	header = (
		f"{title}\n"
		f"Generated by MCal AI Assistant — "
		f"{datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
		f"{'=' * 60}\n\n"
	)
	return (header + _clean_markdown(content)).encode("utf-8")


def _generate_pdf_bytes(content: str, title: str, figure=None) -> bytes:
	"""Generate PDF file bytes using fpdf2."""
	from fpdf import FPDF

	pdf = FPDF()
	pdf.set_margins(20, 20, 20)
	pdf.add_page()
	effective_width = pdf.w - pdf.l_margin - pdf.r_margin  # ~170mm

	# Title
	pdf.set_font("Helvetica", "B", 15)
	pdf.set_text_color(0, 32, 91)
	pdf.multi_cell(
		effective_width, 9,
		title.encode("latin-1", "replace").decode("latin-1")
	)
	pdf.ln(2)

	# Subtitle
	pdf.set_font("Helvetica", "I", 9)
	pdf.set_text_color(107, 114, 128)
	pdf.multi_cell(
		effective_width, 6,
		f"MCal AI Assistant  |  {datetime.now().strftime('%Y-%m-%d %H:%M')}"
	)
	pdf.ln(2)

	# Yellow divider
	pdf.set_draw_color(255, 204, 0)
	pdf.set_line_width(0.8)
	pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
	pdf.ln(5)

	# Chart image
	if figure is not None:
		try:
			img_bytes = figure.to_image(format="png", width=800, height=380)
			img_path = "/tmp/mcal_export_chart.png"
			with open(img_path, "wb") as f:
				f.write(img_bytes)
			pdf.image(img_path, x=pdf.l_margin, w=effective_width)
			pdf.ln(5)
		except Exception as e:
			logger.warning("Chart render for PDF failed: %s", e)

	# Body text
	pdf.set_font("Helvetica", size=10)
	pdf.set_text_color(0, 0, 0)
	clean = _clean_markdown(content)

	for line in clean.split("\n"):
		try:
			line = line.strip()
			if line.startswith("•"):
				line = "-" + line[1:]
			line = (line
				.replace("→", "->")
				.replace("←", "<-")
				.replace("–", "-")
				.replace("—", "--")
				.replace("\u2019", "'")
				.replace("\u2018", "'")
				.replace("\u201c", '"')
				.replace("\u201d", '"')
				.replace("\u2026", "...")
				.replace("\u00d7", "x")
				.replace("\u2265", ">=")
				.replace("\u2264", "<=")
				.replace("\u25b3", "^")
				.replace("\u25b2", "^")
				.replace("\u26a0", "(!)")
				.replace("\u2713", "OK")
				.replace("\u2717", "X")
				.replace("\u00b0", " deg")
				.replace("\u00b2", "2")
				.replace("\u00b3", "3")
			)
			line = line.encode("latin-1", "replace").decode("latin-1")
			if not line:
				pdf.ln(3)
				continue
			pdf.set_x(pdf.l_margin)
			if line.startswith("-"):
				pdf.set_x(pdf.l_margin + 6)
				pdf.multi_cell(effective_width - 6, 5.5, line)
			else:
				pdf.multi_cell(effective_width, 5.5, line)
		except Exception as e:
			logger.warning("PDF body line skipped: %s | line: %s", e, line[:80])
			continue
	return bytes(pdf.output())


def _generate_docx_bytes(content: str, title: str, figure=None) -> bytes:
	"""Generate Word document bytes using python-docx."""
	import io as _io
	from docx import Document
	from docx.shared import Pt, RGBColor, Inches

	doc = Document()

	# Title
	heading = doc.add_heading(title, level=0)
	for run in heading.runs:
		run.font.color.rgb = RGBColor(0, 32, 91)

	# Subtitle
	sub = doc.add_paragraph(
		f"Generated by MCal AI Assistant — {datetime.now().strftime('%Y-%m-%d %H:%M')}"
	)
	sub.runs[0].font.size = Pt(9)
	sub.runs[0].font.color.rgb = RGBColor(107, 114, 128)
	sub.runs[0].font.italic = True

	# Chart image
	if figure is not None:
		try:
			img_bytes = figure.to_image(format="png", width=800, height=380)
			img_path = "/tmp/mcal_export_chart.png"
			with open(img_path, "wb") as f:
				f.write(img_bytes)
			doc.add_picture(img_path, width=Inches(6.0))
		except Exception as e:
			logger.warning("Chart render for DOCX failed: %s", e)

	# Body — parse markdown-ish lines
	clean = _clean_markdown(content)
	clean = _break_long_words(clean)
	for line in clean.split("\n"):
		line_stripped = line.strip()
		if not line_stripped:
			doc.add_paragraph()
			continue
		if line_stripped.startswith("•"):
			doc.add_paragraph(line_stripped[1:].strip(), style="List Bullet")
		elif re.match(r'^\d+\.', line_stripped):
			doc.add_paragraph(line_stripped, style="List Number")
		else:
			doc.add_paragraph(line_stripped)

	buf = _io.BytesIO()
	doc.save(buf)
	return buf.getvalue()


def _generate_export_file(pending: dict, df_series, df_roll):
	
	"""
	Generate export file from pending dict.
	Returns (download_data, response_message).
	"""
	content    = pending.get("content", "")
	fmt        = pending.get("format", "txt")
	title      = pending.get("title", "MCal AI Assistant Export")
	chart_code = pending.get("chart_code")

	# Attempt to regenerate chart from stored code
	figure = None
	if chart_code and fmt in ("pdf", "docx"):
		try:
			local_ns = _sandbox_exec(chart_code, extra_vars={
				"df_series": df_series,
				"df_roll": df_roll,
				"pd": pd,
				"px": px,
			})
			figure = local_ns.get("FIGURE", None)
		except Exception as e:
			logger.warning("Chart regeneration for export failed: %s", e)

	timestamp = datetime.now().strftime("%Y%m%d_%H%M")

	try:
		if fmt == "pdf":
			file_bytes = _generate_pdf_bytes(content, title, figure)
			filename   = f"mcal_export_{timestamp}.pdf"
		elif fmt == "docx":
			file_bytes = _generate_docx_bytes(content, title, figure)
			filename   = f"mcal_export_{timestamp}.docx"
		else:
			file_bytes = _generate_txt_bytes(content, title)
			filename   = f"mcal_export_{timestamp}.txt"

		logger.info("Export generated: %s (%d bytes)", filename, len(file_bytes))
		msg = (
			f"✅ Your **{fmt.upper()}** export is ready — "
			f"downloading now as `{filename}`."
		)
		return dcc.send_bytes(file_bytes, filename), msg

	except Exception as e:
		logger.error("Export generation failed: %s\n%s", e, traceback.format_exc())
		return no_update, f"DEBUG: keys={list(pending.keys())} | content_len={len(pending.get('content') or '')} | title={pending.get('title','MISSING')}"

def dispatch_export_request(user_input: str, memory: list, chart_code=None):
	"""
	Handle export requests — find content candidates, detect format if specified.
	Returns (ai_response, pending_export_dict or None).
	"""
	detected_format = _detect_export_format(user_input)
	candidates = _find_export_candidates(memory)

	if not candidates:
		return (
			"I don't have a recent response to export. "
			"Try asking for a shift summary or report first, then ask me to export it.\n\n"
			"Or be specific: *\"Export the shift summary for last night as a PDF\"*",
			None,
		)

	def _make_title(content):
		first_line = content.strip().split("\n")[0]
		clean = re.sub(r'[*#]', '', first_line).strip()
		return clean[:80] if clean else f"MCal AI Assistant Export — {datetime.now().strftime('%Y-%m-%d %H:%M')}"

	# Always default to the most recent response
	target_content = candidates[0]["content"]

	pending = {
		"content":    target_content,
		"chart_code": chart_code,
		"title":      _make_title(target_content),
		"format":     detected_format,
		"awaiting":   "format" if not detected_format else None,
	}

	if detected_format:
		return (
			f"Got it — preparing your **{detected_format.upper()}** now...",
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

	

	# Try keyword matching to identify what the user wants
	target_content = None
	u = user_input.lower()
	keyword_groups = [
		["shift", "production recap", "crew summary", "downtime"],
		["cq", "defect", "quality report"],
		["maintenance", "work order", "breakdown"],
		["scrap"],
		["downtime", "dt code"],
	]

	if len(candidates) == 1:
		# Only one option — use it
		target_content = candidates[0]["content"]
	else:
		# Try to match by keyword in both user input and candidate content
		for candidate in candidates:
			for group in keyword_groups:
				if any(kw in u for kw in group):
					if any(kw in candidate["content"].lower() for kw in group):
						target_content = candidate["content"]
						break
			if target_content:
				break

	if target_content:
		pending = {
			"content":    target_content,
			"chart_code": chart_code,
			"title":      _make_title(target_content),
			"format":     detected_format,
			"awaiting":   "format" if not detected_format else None,
		}
		if detected_format:
			return (
				f"Got it — preparing your **{detected_format.upper()}** now...",
				pending,
			)
		else:
			return (
				"I found the recent response. What format would you like?\n\n"
				"- **PDF** — formatted document with Michelin styling\n"
				"- **Word** — editable .docx file\n"
				"- **Text** — plain .txt file",
				pending,
			)
	else:
		# Multiple candidates, none matched — ask user to pick
		lines = ["I found a few recent responses. Which one would you like to export?\n"]
		for i, c in enumerate(candidates, 1):
			lines.append(f"**{i}.** {c['label']}")
		lines.append(
			"\nReply with the number (1, 2, or 3) and the format "
			"(PDF, Word, or Text) — or just the number and I'll ask the format next."
		)
		pending = {
			"candidates": candidates,
			"chart_code": chart_code,
			"format":     detected_format,
			"awaiting":   "selection",
		}
		return "\n".join(lines), pending

# ---------------------------------------------------------------------------
# Dispatch functions — each builds safe SQL from validated params
# ---------------------------------------------------------------------------
def dispatch_shift_lookup(params, user_input, memory):
	"""Query the shift calendar and return a text answer."""

	crew = params.get("crew_num")
	d_start = params.get("date_start")
	d_end = params.get("date_end")

	if not d_start and not d_end and not crew:
		return None, (
			"I need at least a date, date range, or crew number to look up the schedule. "
			"For example: \"Who's working this Saturday?\" or \"When does Crew 3 work next week?\""
		)

	conditions = []
	if d_start:
		conditions.append(f'"OriginalDate" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"OriginalDate" <= \'{_safe_quote(d_end)}\'')
	if crew:
		conditions.append(f'"CrewNumber" = {int(crew)}')

	where_clause = " AND ".join(conditions) if conditions else "1=1"

	sql = f"""
		SELECT "OriginalDate", "ShiftType", "ShiftStart", "ShiftEnd",
			   "CrewNumber", "WeekNumber"
		FROM {TBL_SHIFT_CALENDAR}
		WHERE {where_clause}
		ORDER BY "OriginalDate", "ShiftStart"
		LIMIT 200
	"""

	result_df = _pg_query(sql)

	if result_df.empty:
		return None, "No shift schedule data found for that date/crew combination."

	result_str = result_df.to_string(index=False)

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a helpful scheduling assistant for the Metallic Calender at Michelin US2.\n"
			"The plant runs 12-hour shifts: Day (07:30-19:30) and Night (19:30-07:30).\n"
			"Crews rotate: 1, 2, 3, 4.\n\n"
			f"The user asked: {user_input}\n\n"
			f"Here is the schedule data:\n{result_str}\n\n"
			"Summarize this clearly for the user. Use a clean format - group by date if "
			"showing multiple days. If the user asked about a single crew, highlight their "
			"shifts and days off. Keep it concise."
		)

		text = _llm_complete(explain_prompt, purpose="shift_summary")
		return None, text

	except Exception as e:
		logger.error("Shift summary LLM failed: %s", e)
		return None, f"Schedule found ({len(result_df)} rows) but error formatting response."


def dispatch_maintenance_lookup(params, user_input, memory):
	"""Query BMA work orders and return a text answer."""

	series_id = params.get("series_id")
	d_start = params.get("date_start")
	d_end = params.get("date_end")
	keyword = params.get("keyword")
	location = params.get("location")
	wo_type = params.get("wo_type")

	# Resolve series_id to date range if no explicit dates given
	if series_id and not d_start:
		df_series, _df_roll, _col_maps = _get_data()
		ser_data = df_series[df_series["Ser_ID"].str.strip() == series_id.strip()]
		if not ser_data.empty:
			row = ser_data.iloc[0]
			if "DateMfg" in row.index and pd.notna(row["DateMfg"]):
				ser_date = pd.to_datetime(row["DateMfg"])
				d_start = ser_date.strftime("%Y-%m-%d")
				d_end = ser_date.strftime("%Y-%m-%d")

	conditions = []
	if d_start:
		conditions.append(f'"STARTDATE" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"STARTDATE" <= \'{_safe_quote(d_end)}\'')
	if location:
		conditions.append(f'"LOCATION" = \'{_safe_quote(location)}\'')
	if wo_type:
		conditions.append(f'"WOTYPE" = \'{_safe_quote(wo_type)}\'')

	where_clause = " AND ".join(conditions) if conditions else "1=1"

	sql = f"""
		SELECT "WORKORDERNUMBER", "DESCRIPTION", "LOCATION", "WOTYPE",
			   "STARTDATE", "ENDDATE", "REMARKDESC_LONGDESCRIPTION"
		FROM {TBL_BMA_WORKORDERS}
		WHERE {where_clause}
		ORDER BY "STARTDATE" DESC
		LIMIT 50
	"""

	result_df = _pg_query(sql)

	# Post-query keyword filter (not in SQL — keeps the SQL simple and safe)
	if keyword and not result_df.empty:
		mask = (
			result_df["DESCRIPTION"].str.contains(keyword, case=False, na=False)
			| result_df["REMARKDESC_LONGDESCRIPTION"].str.contains(keyword, case=False, na=False)
		)
		result_df = result_df[mask]

	if result_df.empty:
		scope = f"series {series_id}" if series_id else f"{d_start} to {d_end}" if d_start else "the specified filters"
		return None, f"No maintenance work orders found for {scope}."

	result_str = result_df.to_string(index=False, max_colwidth=80)

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a maintenance analysis assistant for the Metallic Calender at Michelin US2.\n"
			"WOTYPE 'D' = unplanned breakdown. WOTYPE 'E' = planned repair.\n"
			"LOCATION codes: ZPMC01-ZPMC13 are zones on the calender line. ZPMCLAB = lab.\n\n"
			f"The user asked: {user_input}\n\n"
			f"Work order data ({len(result_df)} records found):\n{result_str}\n\n"
			"Summarize the maintenance activity clearly. Group by type if mixed D and E.\n"
			"Highlight key issues. If the user asked about impact on a series, note which "
			"breakdowns (D-type) could have affected production - but clarify that this is "
			"a date-level correlation, not a confirmed causal link.\n"
			"Keep it concise - bullet points for each work order."
		)

		text = _llm_complete(explain_prompt, purpose="maintenance_summary")
		return None, text

	except Exception as e:
		logger.error("Maintenance summary LLM failed: %s", e)
		return None, f"Work orders found ({len(result_df)} rows) but error formatting response."

def dispatch_downtime_lookup(params, user_input, memory):
	"""Query downtime events or shift-level summaries and return a text answer."""

	if params.get("is_broad_query", False):
		return None, (
			"That query covers too much data to pull at once. "
			"Please narrow it to a series ID, a date range, a specific crew, or a DT code. "
			"For example: \"What caused the most downtime in series 467-25?\" or "
			"\"Show me D11 events in March 2025.\""
		)

	series_id     = params.get("series_id")
	crew          = params.get("crew_num")
	d_start       = params.get("date_start")
	d_end         = params.get("date_end")
	dtcode        = params.get("dtcode")
	machine       = params.get("location")
	shift_type    = params.get("shift_type")
	downtime_type = params.get("downtime_type")
	query_level   = params.get("query_level", "event")

	# ── Shift-level path (creel changes, QC minutes, quick totals) ──
	if query_level == "shift":
		series_ids = params.get("series_ids", [])
		if not series_ids and series_id:
			series_ids = [series_id]
		conditions = []
		if series_ids:
			if len(series_ids) == 1:
				conditions.append(f'TRIM("Ser_ID") = \'{_safe_quote(series_ids[0])}\'')
			else:
				placeholders = ", ".join(f"'{_safe_quote(s)}'" for s in series_ids)
				conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
		if crew:
			conditions.append(f'"Crew" = {int(crew)}')
		if d_start:
			conditions.append(f'"ShiftDate" >= \'{_safe_quote(d_start)}\'')
		if d_end:
			conditions.append(f'"ShiftDate" <= \'{_safe_quote(d_end)} 23:59:59\'')
		if shift_type:
			conditions.append(f'"Shift" = \'{_safe_quote(shift_type)}\'')

		if not conditions:
			return None, (
				"I need at least a series ID, date range, crew, or shift to look up shift downtime. "
				"For example: \"How many creel changes did crew 3 have in April?\""
			)

		where_clause = " AND ".join(conditions)

		sql = f"""
			SELECT "ShiftDate", "Ser_ID", "Shift", "Crew",
				   "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
				   "QCMin", "CreelChanges"
			FROM {TBL_DT_SHIFT}
			WHERE {where_clause}
			ORDER BY "ShiftDate" DESC
			LIMIT 200
		"""

		result_df = _pg_query(sql)

		if result_df.empty:
			return None, "No shift downtime records found for those filters."

		total_dt  = int(result_df["DTMinutes"].sum())
		total_cc  = int(result_df["CreelChanges"].fillna(0).sum())
		total_qc  = int(result_df["QCMin"].sum())
		total_mtn = int(result_df["MtnDTMin"].sum())
		total_prd = int(result_df["ProdDTMin"].sum())
		result_str = result_df.head(50).to_string(index=False)

		try:
			explain_prompt = (
				_build_system_context() +
				"You are a downtime analysis assistant for the Metallic Calender at Michelin US2.\n"
				"Shift: M=Morning (07:30–19:30), E=Evening (19:30–07:30).\n"
				"DTMinutes=total | ProdDTMin=production-related | MtnDTMin=maintenance | "
				"SchedDTMin=scheduled | QCMin=quality change | CreelChanges=number of creel changeovers.\n\n"
				f"User asked: {user_input}\n\n"
				f"Summary — Total DT: {total_dt} min | Production DT: {total_prd} min | "
				f"Maintenance DT: {total_mtn} min | QC Minutes: {total_qc} min | "
				f"Creel Changes: {total_cc}\n\n"
				f"Data ({len(result_df)} shift records, showing first 50):\n{result_str}\n\n"
				"Summarize clearly. If multiple crews, compare them. "
				"Highlight creel changes and quality change time if relevant. Keep it concise."
			)
			text = _llm_complete(explain_prompt, purpose="downtime_shift_summary")
			return None, text

		except Exception as e:
			logger.error("Downtime shift summary LLM failed: %s", e)
			return None, (
				f"Shift downtime found ({len(result_df)} records | {total_dt} min total | "
				f"{total_cc} creel changes) but error formatting response."
			)

	# ── Event-level path (DTCode breakdown, machine, reason detail) ──
	series_ids = params.get("series_ids", [])
	if not series_ids and series_id:
		series_ids = [series_id]
	conditions = []
	if series_ids:
		if len(series_ids) == 1:
			conditions.append(f'TRIM("Ser_ID") = \'{_safe_quote(series_ids[0])}\'')
		else:
			placeholders = ", ".join(f"'{_safe_quote(s)}'" for s in series_ids)
			conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
	if crew:
		conditions.append(f'"Crew" = {int(crew)}')
	if d_start:
		conditions.append(f'"ShiftDate" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"ShiftDate" <= \'{_safe_quote(d_end)} 23:59:59\'')
	if dtcode:
		conditions.append(f'"DTCode" = \'{_safe_quote(dtcode)}\'')
	if machine:
		conditions.append(f'"MachineCode" = \'{_safe_quote(machine)}\'')
	if shift_type:
		conditions.append(f'"Shift" = \'{_safe_quote(shift_type)}\'')
	if downtime_type == "mtn":
		conditions.append('"MtnDTMin" > 0')
	elif downtime_type == "prod":
		conditions.append('"ProdDTMin" > 0')
	elif downtime_type == "sched":
		conditions.append('"SchedDTMin" > 0')

	if not conditions:
		return None, (
			"I need at least a series ID, date range, crew, DT code, or machine to look up "
			"downtime events. For example: \"What caused downtime in series 467-25?\" or "
			"\"Show D11 events on ZPMC02 in March.\""
		)

	where_clause = " AND ".join(conditions)

	sql = f"""
		SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "DTCode",
			   "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
			   "Stop", "MachineCode", "Reason", "CreateSIMMWO"
		FROM {TBL_DOWNTIME_EVENTS}
		WHERE {where_clause}
		ORDER BY "DTMinutes" DESC, "ShiftDate" DESC
		LIMIT 300
	"""

	result_df = _pg_query(sql)

	if result_df.empty:
		scope = f"series {series_id}" if series_id else "the specified filters"
		return None, f"No downtime events found for {scope}."

	total_found   = len(result_df)
	total_dt      = int(result_df["DTMinutes"].sum())
	total_mtn     = int(result_df["MtnDTMin"].sum())
	total_prd     = int(result_df["ProdDTMin"].sum())
	total_sched   = int(result_df["SchedDTMin"].sum())
	total_stops   = int(result_df["Stop"].sum())
	wo_created    = int((result_df["CreateSIMMWO"] == "Yes").sum())

	by_code    = (result_df.groupby("DTCode")["DTMinutes"].sum()
				  .sort_values(ascending=False).head(10).to_dict())
	by_machine = (result_df.groupby("MachineCode")["DTMinutes"].sum()
				  .sort_values(ascending=False).head(10).to_dict())
	by_crew    = (result_df.groupby("Crew")["DTMinutes"].sum()
				  .sort_values(ascending=False).to_dict())

	result_str = result_df.head(50).to_string(index=False, max_colwidth=60)

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a downtime analysis assistant for the Metallic Calender at Michelin US2.\n"
			f"{DT_CODE_CONTEXT}\n"
			f"{MACHINE_CODE_CONTEXT}\n"
			"Shift: M=Morning (07:30–19:30), E=Evening (19:30–07:30).\n"
			"Stop = minutes the entire machine was fully stopped. "
			"CreateSIMMWO=Yes means a BMA maintenance work order was created.\n\n"
			f"User asked: {user_input}\n\n"
			f"Events found: {total_found} | Total DT: {total_dt} min | "
			f"Production: {total_prd} min | Maintenance: {total_mtn} min | "
			f"Scheduled: {total_sched} min | Full stops: {total_stops} min | "
			f"WOs created: {wo_created}\n\n"
			f"Top DT codes by minutes: {by_code}\n"
			f"Top machines by minutes: {by_machine}\n"
			f"By crew: {by_crew}\n\n"
			f"Sample events (sorted by minutes desc, first 50 of {total_found}):\n{result_str}\n\n"
			"Summarize the downtime clearly. Lead with the biggest time contributors. "
			"Group by category (maintenance vs production vs scheduled) where relevant. "
			"Call out any full stops and whether WOs were raised. Keep it concise — "
			"bullet points per major cause."
		)
		text = _llm_complete(explain_prompt, purpose="downtime_event_summary")
		return None, text

	except Exception as e:
		logger.error("Downtime event summary LLM failed: %s", e)
		return None, (
			f"Downtime events found ({total_found} events | {total_dt} min total) "
			"but error formatting response."
		)
def dispatch_scrap_lookup(params, user_input, memory):
	"""Query scrap weights for a series, crew, date range, or quality."""

	if params.get("is_broad_query", False):
		return None, (
			"That query could cover a lot of scrap records. "
			"Please narrow it to a series ID, date range, crew, or quality code. "
			"For example: \"How much scrap did series 467-24 produce?\" or "
			"\"Show me total scrap for crew 3 in March.\""
		)

	series_id  = params.get("series_id")
	series_ids = params.get("series_ids", [])
	if not series_ids and series_id:
		series_ids = [series_id]
	crew       = params.get("crew_num")
	d_start    = params.get("date_start")
	d_end      = params.get("date_end")
	quality    = params.get("rubber_quality")
	shift_type = params.get("shift_type")

	# Build dual-format series_id match (table uses 4-digit prefix e.g. 1467-25)
	series_condition = None
	if series_ids:
		clauses = []
		for sid in series_ids:
			alt_id = sid
			parts = sid.split('-')
			if len(parts) == 2 and len(parts[0]) == 3:
				alt_id = '1' + sid
			elif len(parts) == 2 and len(parts[0]) == 4 and parts[0].startswith('1'):
				alt_id = parts[0][1:] + '-' + parts[1]
			clauses.append(
				f'(TRIM("Ser_ID") = \'{_safe_quote(sid)}\' OR TRIM("Ser_ID") = \'{_safe_quote(alt_id)}\')'
			)
		series_condition = "(" + " OR ".join(clauses) + ")"

	conditions = []
	if series_condition:
		conditions.append(series_condition)
	if crew:
		conditions.append(f'"Crew" = {int(crew)}')
	if d_start:
		conditions.append(f'"ShiftDate" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"ShiftDate" <= \'{_safe_quote(d_end)} 23:59:59\'')
	if quality:
		conditions.append(f'"Quality" = \'{_safe_quote(quality)}\'')
	if shift_type:
		conditions.append(f'"Shift" = \'{_safe_quote(shift_type)}\'')

	if not conditions:
		return None, (
			"I need at least a series ID, date range, crew, or quality code to look up scrap. "
			"For example: \"How much scrap did series 467-24 produce?\""
		)

	where_clause = " AND ".join(conditions)

	sql = f"""
		SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "Quality",
			   "WgdBOSCableScrapKGs", "WgdRubberScrapKgs",
			   "WgdCTNCTissueScrapKGs", "WgdCLTissueScrapKGs",
			   "WgdEOSCableScrapKgs", "TotalScrapKGs",
			   "Scrap_Sq_Meters", "Wgt M2"
		FROM {TBL_WGD_SCRAP}
		WHERE {where_clause}
		ORDER BY "ShiftDate" DESC
		LIMIT 300
	"""

	result_df = _pg_query(sql)

	if result_df.empty:
		scope = f"series {series_id}" if series_id else "the specified filters"
		return None, f"No scrap records found for {scope}."

	total_found     = len(result_df)
	total_scrap_kg  = result_df["TotalScrapKGs"].fillna(0).sum()
	total_sq_m      = result_df["Scrap_Sq_Meters"].fillna(0).sum()
	bos_kg          = result_df["WgdBOSCableScrapKGs"].fillna(0).sum()
	eos_kg          = result_df["WgdEOSCableScrapKgs"].fillna(0).sum()
	rubber_kg       = result_df["WgdRubberScrapKgs"].fillna(0).sum()
	ctnc_kg         = result_df["WgdCTNCTissueScrapKGs"].fillna(0).sum()
	cl_kg           = result_df["WgdCLTissueScrapKGs"].fillna(0).sum()

	# Breakdowns for LLM context
	by_crew    = result_df.groupby("Crew")["TotalScrapKGs"].sum().sort_values(ascending=False).to_dict()
	by_quality = result_df.groupby("Quality")["TotalScrapKGs"].sum().sort_values(ascending=False).head(5).to_dict()
	by_series  = result_df.groupby("Ser_ID")["TotalScrapKGs"].sum().sort_values(ascending=False).head(10).to_dict()

	result_str = result_df.head(50).to_string(index=False, max_colwidth=20)

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a scrap analysis assistant for the Metallic Calender at Michelin US2.\n"
			f"{SCRAP_CONTEXT}\n\n"
			f"User asked: {user_input}\n\n"
			f"Records found: {total_found} shift records\n\n"
			f"TOTALS:\n"
			f"  Total Scrap: {total_scrap_kg:,.1f} kg | {total_sq_m:,.1f} sq meters\n"
			f"  BOS Cable:   {bos_kg:,.1f} kg\n"
			f"  EOS Cable:   {eos_kg:,.1f} kg\n"
			f"  Rubber:      {rubber_kg:,.1f} kg\n"
			f"  CTNC Tissue: {ctnc_kg:,.1f} kg\n"
			f"  CL Tissue:   {cl_kg:,.1f} kg\n\n"
			f"By crew: {by_crew}\n"
			f"By quality: {by_quality}\n"
			f"By series (top 10): {by_series}\n\n"
			f"Sample records (first 50):\n{result_str}\n\n"
			"Summarize the scrap clearly. Lead with total KGs and square meters. "
			"Break down by scrap type (cable vs tissue vs rubber). "
			"If multiple crews or qualities, compare them. "
			"Note which type contributed most. Keep it concise with bullet points."
		)
		text = _llm_complete(explain_prompt, purpose="scrap_summary")
		return None, text

	except Exception as e:
		logger.error("Scrap summary LLM failed: %s", e)
		return None, (
			f"Scrap data found ({total_found} records | {total_scrap_kg:,.1f} kg total) "
			"but error formatting response."
		)
def dispatch_shift_summary(params, user_input, memory):
	"""
	Generate a comprehensive shift summary combining:
	- Series run + completion status + D roll % (from df_series)
	- Top 3 CQ defects by % of length + count (from df_series)
	- Downtime events + reasons (from TBL_DOWNTIME_EVENTS)
	- Work orders created (from TBL_BMA_WORKORDERS)
	- Scrap totals by type (from TBL_WGD_SCRAP)
	- Crew on shift (from TBL_SHIFT_CALENDAR)
	"""
	from datetime import datetime, timedelta

	# ── Ambiguity gate ───────────────────────────────────────────────────────
	if params.get("is_ambiguous"):
		d = params.get("date_start", "")
		date_hint = f" for {d}" if d else ""
		return None, (
			f"When you say that{date_hint}, do you mean:\n\n"
			"- **Morning shift (M)** — 07:30 to 19:30\n"
			"- **Evening shift (E)** — 19:30 to 07:30\n"
			"- **Full 24 hours** — both shifts combined\n\n"
			"Which would you like the summary for?"
		)

	shift_type     = params.get("shift_type")
	shift_date_str = params.get("date_start")

	if not shift_date_str:
		return None, (
			"I need a date or shift reference to generate a summary. "
			"Try: \"summary of last night's E shift\" or "
			"\"morning shift report for yesterday\"."
		)

	# ── Build shift datetime window ──────────────────────────────────────────
	try:
		shift_date = datetime.strptime(shift_date_str, "%Y-%m-%d")
	except ValueError:
		return None, f"Could not parse shift date: {shift_date_str}"

	if shift_type == "M":
		shift_start_dt = shift_date.replace(hour=7,  minute=30, second=0)
		shift_end_dt   = shift_date.replace(hour=19, minute=30, second=0)
		shift_label    = f"Morning Shift (M) — {shift_date_str} 07:30–19:30"
		next_date_str  = shift_date_str

	elif shift_type == "E":
		shift_start_dt = shift_date.replace(hour=19, minute=30, second=0)
		next_day       = shift_date + timedelta(days=1)
		shift_end_dt   = next_day.replace(hour=7, minute=30, second=0)
		next_date_str  = next_day.strftime("%Y-%m-%d")
		shift_label    = (
			f"Evening Shift (E) — {shift_date_str} 19:30 → "
			f"{next_date_str} 07:30"
		)

	else:
		# Full day — no shift_type specified but not ambiguous (e.g. specific date given)
		shift_start_dt = shift_date.replace(hour=7,  minute=30, second=0)
		next_day       = shift_date + timedelta(days=1)
		shift_end_dt   = next_day.replace(hour=7, minute=30, second=0)
		next_date_str  = next_day.strftime("%Y-%m-%d")
		shift_label    = f"Full Day — {shift_date_str} (both shifts)"
		shift_type     = None  # no Shift filter in SQL

	logger.info(
		"Shift summary: %s | window: %s → %s",
		shift_label, shift_start_dt, shift_end_dt
	)

	# ── 1. Crew on shift ─────────────────────────────────────────────────────
	crew_conditions = [f'"OriginalDate" = \'{_safe_quote(shift_date_str)}\'']
	if shift_type:
		calendar_shift_type = "Night" if shift_type == "E" else "Day"
		crew_conditions.append(f'"ShiftType" = \'{_safe_quote(calendar_shift_type)}\'')

	crew_sql = f"""
		SELECT "OriginalDate", "ShiftType", "ShiftStart", "ShiftEnd", "CrewNumber"
		FROM {TBL_SHIFT_CALENDAR}
		WHERE {" AND ".join(crew_conditions)}
		ORDER BY "ShiftStart"
		LIMIT 10
	"""
	df_crew = _pg_query(crew_sql)
	crew_str = "Unknown"
	if not df_crew.empty:
		crews = df_crew["CrewNumber"].unique().tolist()
		crew_str = ", ".join([f"Crew {c}" for c in sorted(crews)])

	# ── 2. Series active during shift ────────────────────────────────────────
	df_series, df_roll, column_maps = _get_data()
	active, completed, in_progress = _get_series_in_shift(
		shift_start_dt, shift_end_dt, df_series
	)

	series_context = ""
	cq_context     = ""

	if not active.empty:
		all_cq_codes     = column_maps["all_cq_codes"]
		cq_to_ser_length = column_maps["cq_to_ser_length"]
		cq_to_ser_count  = column_maps["cq_to_ser_count"]
		completed_ids    = set(completed["Ser_ID"].tolist())

		# Series table
		series_lines = []
		for _, row in active.iterrows():
			ser_id    = row["Ser_ID"]
			family    = str(row.get("Family",       "N/A")).strip()
			total_len = float(row.get("TotalLength",  0) or 0)
			d_pct     = float(row.get("DRollPercent", 0) or 0)
			status    = "COMPLETED" if ser_id in completed_ids else "IN PROGRESS"
			series_lines.append(
				f"  {ser_id} | Family {family} | "
				f"{int(total_len):,} m | D Roll: {d_pct:.1f}% | {status}"
			)
		series_context = "SERIES RUN THIS SHIFT:\n" + "\n".join(series_lines)

		# D roll averages
		avg_d_all = float(active["DRollPercent"].mean())
		series_context += f"\n  Overall avg D Roll %: {avg_d_all:.1f}%"
		if not completed.empty:
			avg_d_comp = float(completed["DRollPercent"].mean())
			series_context += f" | Completed series avg: {avg_d_comp:.1f}%"

		# Top 3 worst CQs by % of length (count shown alongside)
		# Get rolls active during this shift for crew breakdown
		shift_rolls = _get_rolls_in_shift(shift_start_dt, shift_end_dt, df_roll)
		if not shift_rolls.empty and not active.empty:
			shift_rolls = shift_rolls[shift_rolls["Ser_ID"].isin(active["Ser_ID"])]

		cq_to_roll_length = column_maps.get("cq_to_roll_length", {})
		cq_to_roll_count  = column_maps.get("cq_to_roll_count", {})

		# Top 3 worst CQs by % of series length
		cq_rows = []
		total_len_all = float(active["TotalLength"].fillna(0).sum())
		for code in all_cq_codes:
			len_col   = cq_to_ser_length.get(code)
			count_col = cq_to_ser_count.get(code)
			if not len_col or len_col not in active.columns:
				continue
			raw_len = float(active[len_col].fillna(0).sum())
			count   = int(active[count_col].fillna(0).sum()) if count_col and count_col in active.columns else 0
			pct     = (raw_len / total_len_all * 100) if total_len_all > 0 else 0
			if pct > 0:
				cq_rows.append({
					"code":   code,
					"pct":    pct,
					"count":  count,
					"length": raw_len,
				})

		# If Total_CQ20 is present, drop CQ120 and CQ220 — they're already
		# included in it and would otherwise consume two of the top-3 slots.
		if any(r["code"] == "Total_CQ20" for r in cq_rows):
			cq_rows = [r for r in cq_rows if r["code"] not in ("CQ120", "CQ220")]

		cq_rows.sort(key=lambda x: -x["pct"])
		top3 = cq_rows[:3]
		if top3:
			cq_context = "TOP 3 CQ DEFECTS (by % of series length | crew breakdown from shift rolls):\n"
			for i, r in enumerate(top3, 1):
				cq_context += (
					f"  {i}. {r['code']}: {r['pct']:.3f}% of series length | "
					f"{r['count']:,} defects | {r['length']:,.0f} m\n"
				)
				# Crew breakdown from rolls active this shift
				roll_len_col   = cq_to_roll_length.get(r["code"])
				roll_count_col = cq_to_roll_count.get(r["code"])
				if (
					not shift_rolls.empty
					and roll_len_col and roll_len_col in shift_rolls.columns
					and roll_count_col and roll_count_col in shift_rolls.columns
					and "Roll Length" in shift_rolls.columns
				):
					crew_grp = (
						shift_rolls.groupby("_Crew")
						.agg(
							cq_len=(roll_len_col, "sum"),
							cq_cnt=(roll_count_col, "sum"),
							roll_len=("Roll Length", "sum"),
						)
						.reset_index()
					)
					crew_grp = crew_grp[crew_grp["cq_len"] > 0].copy()
					crew_grp["crew_pct"] = crew_grp.apply(
						lambda row: (row["cq_len"] / row["roll_len"] * 100)
						if row["roll_len"] > 0 else 0,
						axis=1,
					)
					crew_grp = crew_grp.sort_values("crew_pct", ascending=False)
					if not crew_grp.empty:
						cq_context += "     Crew breakdown (rolls run this shift):\n"
						for _, crow in crew_grp.iterrows():
							cq_context += (
								f"       - Crew {int(crow['_Crew'])}: "
								f"{crow['crew_pct']:.3f}% of crew roll length | "
								f"{int(crow['cq_cnt']):,} defects\n"
							)

	# ── 3. Downtime events ───────────────────────────────────────────────────
	dt_conditions = [f'"ShiftDate" = \'{_safe_quote(shift_date_str)}\'']
	if shift_type:
		dt_conditions.append(f'"Shift" = \'{_safe_quote(shift_type)}\'')

	dt_sql = f"""
		SELECT "DTCode", "DTMinutes", "MtnDTMin", "ProdDTMin", "SchedDTMin",
			   "Stop", "MachineCode", "Reason", "CreateSIMMWO", "Crew", "Ser_ID"
		FROM {TBL_DOWNTIME_EVENTS}
		WHERE {" AND ".join(dt_conditions)}
		ORDER BY "DTMinutes" DESC
		LIMIT 200
	"""
	df_dt = _pg_query(dt_sql)
	dt_context = ""
	if not df_dt.empty:
		total_dt    = int(df_dt["DTMinutes"].sum())
		total_mtn   = int(df_dt["MtnDTMin"].sum())
		total_prd   = int(df_dt["ProdDTMin"].sum())
		total_sched = int(df_dt["SchedDTMin"].sum())
		total_stops = int(df_dt["Stop"].sum())
		by_code     = (df_dt.groupby("DTCode")["DTMinutes"].sum()
					   .sort_values(ascending=False).head(8).to_dict())
		dt_context = (
			f"DOWNTIME:\n"
			f"  Total: {total_dt} min | Production: {total_prd} min | "
			f"Maintenance: {total_mtn} min | Scheduled: {total_sched} min | "
			f"Full Stops: {total_stops} min\n"
			f"  By code (top 8): {by_code}\n"
		)
		reasons = df_dt[df_dt["Reason"].notna()][["DTCode", "MachineCode", "Reason", "DTMinutes"]]
		if not reasons.empty:
			dt_context += f"  Event detail:\n{reasons.head(20).to_string(index=False, max_colwidth=60)}\n"

	# ── 4. Work orders ───────────────────────────────────────────────────────
	# E shift spans midnight — check both the shift date and next date for WOs
	wo_sql = f"""
		SELECT "WORKORDERNUMBER", "DESCRIPTION", "LOCATION", "WOTYPE",
			   "STARTDATE", "REMARKDESC_LONGDESCRIPTION"
		FROM {TBL_BMA_WORKORDERS}
		WHERE "STARTDATE" >= '{_safe_quote(shift_date_str)}'
		  AND "STARTDATE" <= '{_safe_quote(next_date_str)}'
		ORDER BY "WOTYPE", "STARTDATE"
		LIMIT 50
	"""
	df_wo = _pg_query(wo_sql)
	wo_context = ""
	if not df_wo.empty:
		wo_str = df_wo.to_string(index=False, max_colwidth=80)
		unplanned = int((df_wo["WOTYPE"] == "D").sum())
		planned   = int((df_wo["WOTYPE"] == "E").sum())
		wo_context = (
			f"WORK ORDERS ({len(df_wo)} total — "
			f"{unplanned} unplanned/breakdown, {planned} planned):\n"
			f"{wo_str}\n"
		)

	# ── 5. Scrap totals ──────────────────────────────────────────────────────
	scrap_conditions = [f'"ShiftDate" = \'{_safe_quote(shift_date_str)}\'']
	if shift_type:
		scrap_conditions.append(f'"Shift" = \'{_safe_quote(shift_type)}\'')

	scrap_sql = f"""
		SELECT "Crew", "Quality", "Ser_ID",
			   "WgdBOSCableScrapKGs", "WgdRubberScrapKgs",
			   "WgdCTNCTissueScrapKGs", "WgdCLTissueScrapKGs",
			   "WgdEOSCableScrapKgs", "TotalScrapKGs", "Scrap_Sq_Meters"
		FROM {TBL_WGD_SCRAP}
		WHERE {" AND ".join(scrap_conditions)}
		LIMIT 100
	"""
	df_scrap = _pg_query(scrap_sql)
	scrap_context = ""
	if not df_scrap.empty:
		total_scrap = df_scrap["TotalScrapKGs"].fillna(0).sum()
		total_sq_m  = df_scrap["Scrap_Sq_Meters"].fillna(0).sum()
		bos         = df_scrap["WgdBOSCableScrapKGs"].fillna(0).sum()
		eos         = df_scrap["WgdEOSCableScrapKgs"].fillna(0).sum()
		rubber      = df_scrap["WgdRubberScrapKgs"].fillna(0).sum()
		ctnc        = df_scrap["WgdCTNCTissueScrapKGs"].fillna(0).sum()
		cl          = df_scrap["WgdCLTissueScrapKGs"].fillna(0).sum()
		scrap_context = (
			f"SCRAP TOTALS:\n"
			f"  Total: {total_scrap:,.1f} kg | {total_sq_m:,.1f} sq meters\n"
			f"  BOS Cable: {bos:,.1f} kg | EOS Cable: {eos:,.1f} kg | "
			f"Rubber: {rubber:,.1f} kg | CTNC Tissue: {ctnc:,.1f} kg | "
			f"CL Tissue: {cl:,.1f} kg\n"
		)

	# ── Build LLM prompt ─────────────────────────────────────────────────────
	data_sections = "\n\n".join(filter(None, [
		series_context,
		cq_context,
		dt_context,
		wo_context,
		scrap_context,
	]))

	if not data_sections.strip():
		return None, (
			f"No production data found for {shift_label}. "
			"The shift may be in the future, or the data hasn't been loaded yet."
		)

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a shift report assistant for the Metallic Calender at Michelin US2.\n"
			f"{DT_CODE_CONTEXT}\n"
			f"{MACHINE_CODE_CONTEXT}\n"
			f"{SCRAP_CONTEXT}\n\n"
			f"Generate a clear, structured shift summary for: **{shift_label}**\n"
			f"Crew on shift: {crew_str}\n\n"
			f"DATA:\n{data_sections}\n\n"
			"Format the summary with exactly these sections using markdown headers:\n\n"
			"**1. Shift Overview**\n"
			"  - Crew on shift, series run, which were completed vs still running\n\n"
			"**2. Quality**\n"
			"  - D Roll % for completed series and shift average (flag if below 95%)\n"
			"  - Top 3 CQ defects: show % of series length AND defect count for each\n"
			"  - For each CQ, show the crew breakdown — which crew contributed what % of their roll length\n"
			"  - Frame it as 'Crew X produced Y% of their rolls as CQ defect' not as a total\n\n"
			"**3. Downtime**\n"
			"  - Total time lost and breakdown by category (production/maintenance/scheduled)\n"
			"  - Top causes with minutes — use DT code descriptions where possible\n"
			"  - Call out any full machine stops\n\n"
			"**4. Maintenance**\n"
			"  - List work orders raised — distinguish unplanned (D) from planned (E)\n"
			"  - If none, state that explicitly\n\n"
			"**5. Scrap**\n"
			"  - Total KGs and sq meters\n"
			"  - Breakdown by scrap type\n\n"
			"Be concise and factual. "
			"Flag concerns clearly: D Roll below 95%, CQ defect % above normal, "
			"significant unplanned downtime, or unexpected work orders."
		)

		text = _llm_complete(explain_prompt, purpose="shift_summary_report")
		return None, text

	except Exception as e:
		logger.error("Shift summary LLM failed: %s", e)
		return None, (
			f"Data collected for {shift_label} but error generating summary. "
			f"Raw: {series_context[:200]}"
		)

def dispatch_fault_lookup(params, user_input, memory):
	"""Query Level 2 messages for a scoped request, or redirect for broad queries."""

	if params.get("is_broad_query", False):
		return None, (
			"That is a broad query that could return a lot of data and slow things down. "
			f"For deeper analysis, use the Fault Printer Viewer app: {FAULT_VIEWER_URL}\n\n"
			"If you narrow it to a specific series, roll, or date, I can pull messages here."
		)

	series_id  = params.get("series_id")
	series_ids = params.get("series_ids", [])
	if not series_ids and series_id:
		series_ids = [series_id]
	roll_num   = params.get("roll_num")
	d_start    = params.get("date_start")
	d_end      = params.get("date_end")
	keyword    = params.get("keyword")

	conditions = []
	if series_ids:
		if len(series_ids) == 1:
			conditions.append(f'TRIM("Series_ID") = \'{_safe_quote(series_ids[0])}\'')
		else:
			placeholders = ", ".join(f"'{_safe_quote(s)}'" for s in series_ids)
			conditions.append(f'TRIM("Series_ID") IN ({placeholders})')
	if roll_num is not None:
		conditions.append(f'"Roll_Num" = {int(roll_num)}')
	if d_start:
		conditions.append(f'"Date_Time" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"Date_Time" <= \'{_safe_quote(d_end)} 23:59:59\'')

	if not conditions:
		return None, (
			"I need at least a series ID, roll number, or date range to look up Level 2 messages. "
			"For example: \"Show me messages for series 467-25\" or \"What faults happened on January 15?\""
		)

	where_clause = " AND ".join(conditions)

	sql = f"""
		SELECT "Date_Time", "Value", "rowType", "Roll_Num", "Series_ID"
		FROM {TBL_LEVEL2_MESSAGES}
		WHERE {where_clause}
		ORDER BY "Date_Time"
		LIMIT 500
	"""

	result_df = _pg_query(sql)

	if keyword and not result_df.empty:
		result_df = result_df[result_df["Value"].str.contains(keyword, case=False, na=False)]

	if result_df.empty:
		scope_parts = []
		if series_id:
			scope_parts.append(f"series {series_id}")
		if roll_num is not None:
			scope_parts.append(f"roll {roll_num}")
		if keyword:
			scope_parts.append(f"containing '{keyword}'")
		scope = " ".join(scope_parts) or "the specified filters"
		return None, f"No Level 2 messages found for {scope}."

	total_found = len(result_df)
	result_str = result_df.head(50).to_string(index=False, max_colwidth=100)

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a production analysis assistant for the Metallic Calender at Michelin US2.\n"
			"You are reviewing Level 2 fault printer messages from the production line.\n"
			"These messages include CQ defect detections, speed changes, meterage resets, "
			"end-of-roll markers (EOR), and end-of-series markers (SER).\n\n"
			f"The user asked: {user_input}\n\n"
			f"Messages found: {total_found} total (showing first 50 if truncated):\n{result_str}\n\n"
			"Summarize the key events. Group related messages (e.g., CQ detections, speed "
			"changes, EOR markers). If the user asked about a specific topic, focus on those "
			"messages. Keep it concise."
		)

		text = _llm_complete(explain_prompt, purpose="fault_summary")
		return None, text

	except Exception as e:
		logger.error("Fault summary LLM failed: %s", e)
		return None, f"Messages found ({total_found} rows) but error formatting response."


def dispatch_cq20_detail(params, user_input, memory):
	"""Query CQ20 event-level detail for a specific series/roll."""
	df_series, df_roll, column_maps = _get_data()

	if params.get("is_broad_query", False):
		return None, (
			"That query could pull a very large number of CQ20 events. "
			f"For broader analysis use Fault Printer Viewer ({FAULT_VIEWER_URL}) "
			f"or CQ Series Report ({CQ_REPORT_URL}).\n\n"
			"If you narrow it to a specific series or roll, I can show the events here."
		)

	series_id  = params.get("series_id")
	series_ids = params.get("series_ids", [])
	if not series_ids and series_id:
		series_ids = [series_id]
	roll_num   = params.get("roll_num")
	cq20_type  = params.get("cq20_type")
	d_start    = params.get("date_start")
	d_end      = params.get("date_end")

	conditions = []
	if series_ids:
		if len(series_ids) == 1:
			conditions.append(f'TRIM("Ser_ID") = \'{_safe_quote(series_ids[0])}\'')
		else:
			placeholders = ", ".join(f"'{_safe_quote(s)}'" for s in series_ids)
			conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
	if roll_num is not None:
		conditions.append(f'"Roll_Num" = {int(roll_num)}')
	if cq20_type is not None:
		conditions.append(f'"CQ20_Type" = {int(cq20_type)}')
	if d_start:
		conditions.append(f'"Timestamp" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"Timestamp" <= \'{_safe_quote(d_end)} 23:59:59\'')

	if not conditions:
		return None, "I need at least a series ID, roll number, or date range to look up CQ20 events."

	where_clause = " AND ".join(conditions)

	sql = f"""
		SELECT "Timestamp", "Ser_ID", "Roll_Num", "CQ20_Type", "CQ20_ZONE",
			   "Start_Pos", "End_Pos", "Length(M)"
		FROM {TBL_CQ20_DETAIL}
		WHERE {where_clause}
		ORDER BY "Timestamp"
		LIMIT 500
	"""

	result_df = _pg_query(sql)

	if result_df.empty:
		scope = f"series {series_id}" if series_id else "the specified filters"
		return None, f"No CQ20 events found for {scope}."

	# Edge-roll caveat
	caveat = ""
	rolls_in_result = result_df["Roll_Num"].unique()
	has_early = any(r <= 2 for r in rolls_in_result)
	has_late = False
	if series_id:
		ser_data = df_series[df_series["Ser_ID"].str.strip() == series_id.strip()]
		if not ser_data.empty:
			total_rolls = int(ser_data.iloc[0].get("NumberofRolls", 0) or 0)
			if total_rolls > 0:
				has_late = any(r >= total_rolls - 1 for r in rolls_in_result)

	if has_early or has_late:
		affected = []
		if has_early:
			affected.append("first 1-2 rolls")
		if has_late:
			affected.append("last roll")
		caveat = (
			"\n\nNote: The "
			+ " and ".join(affected)
			+ " of a series can have unreliable CQ20 length data due to blending with adjacent series. "
			+ f"For accurate length data on those rolls, refer to {FAULT_VIEWER_URL} or {CQ_REPORT_URL}."
		)

	total_found = len(result_df)
	result_str = result_df.head(50).to_string(index=False)
	type_counts = result_df["CQ20_Type"].value_counts().to_dict()
	zone_counts = result_df["CQ20_ZONE"].value_counts().to_dict()

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a CQ20 defect analysis assistant for the Metallic Calender at Michelin US2.\n"
			"CQ20 = missing rubber. CQ20_Type 120 = top skim, 220 = bottom skim.\n"
			"CQ20_ZONE indicates the cross-direction zone on the tissue.\n"
			"Start_Pos and End_Pos are meterage positions within the series.\n\n"
			f"The user asked: {user_input}\n\n"
			f"CQ20 events found: {total_found}\n"
			f"By type: {type_counts}\n"
			f"By zone: {zone_counts}\n\n"
			f"Sample data (first 50 rows):\n{result_str}\n\n"
			"Provide a clear summary: how many events, top vs bottom split, zone distribution, "
			"and notable clusters by roll or position range. Keep it concise."
		)

		text = _llm_complete(explain_prompt, purpose="cq20_summary")
		return None, text + caveat

	except Exception as e:
		logger.error("CQ20 summary LLM failed: %s", e)
		return None, f"CQ20 events found ({total_found} rows) but error formatting response."


def dispatch_rubber_lookup(params, user_input, memory):
	"""Query rubber pallet consumption info."""

	series_id  = params.get("series_id")
	series_ids = params.get("series_ids", [])
	if not series_ids and series_id:
		series_ids = [series_id]
	d_start    = params.get("date_start")
	d_end      = params.get("date_end")
	quality    = params.get("rubber_quality")
	group_num  = params.get("group_num")

	conditions = []
	if series_ids:
		if len(series_ids) == 1:
			conditions.append(f'TRIM("Ser_ID") = \'{_safe_quote(series_ids[0])}\'')
		else:
			placeholders = ", ".join(f"'{_safe_quote(s)}'" for s in series_ids)
			conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
	if quality:
		conditions.append(f'"Rub_Quality_Scanned" = \'{_safe_quote(quality)}\'')
	if group_num is not None:
		conditions.append(f'"Group_Num" = {int(group_num)}')
	if d_start:
		conditions.append(f'"Rub_Fabr_Date" >= \'{_safe_quote(d_start)}\'')
	if d_end:
		conditions.append(f'"Rub_Fabr_Date" <= \'{_safe_quote(d_end)} 23:59:59\'')

	if not conditions:
		return None, (
			"I need at least a series ID, rubber quality code, group number, or date range "
			"to look up rubber pallet info."
		)

	where_clause = " AND ".join(conditions)

	sql = f"""
		SELECT "Ser_ID", "Rub_Fabr_Date", "Rub_Quality_Scanned",
			   "Group_Num", "Pallet_Num"
		FROM {TBL_RUBBER_PALLETS}
		WHERE {where_clause}
		ORDER BY "Ser_ID", "Rub_Fabr_Date"
		LIMIT 300
	"""

	result_df = _pg_query(sql)

	if result_df.empty:
		scope = f"series {series_id}" if series_id else "the specified filters"
		return None, f"No rubber pallet records found for {scope}."

	total_found = len(result_df)
	result_str = result_df.head(60).to_string(index=False)
	quality_counts = result_df["Rub_Quality_Scanned"].value_counts().to_dict()
	group_counts = result_df["Group_Num"].value_counts().to_dict()
	unique_pallets = result_df["Pallet_Num"].nunique()

	try:
		explain_prompt = (
			_build_system_context() +
			"You are a rubber traceability assistant for the Metallic Calender at Michelin US2.\n"
			"Each pallet of rubber is scanned into a series during production.\n"
			"Rub_Quality_Scanned = rubber recipe code.\n"
			"Group_Num = rubber production line that made the pallet.\n"
			"Pallet_Num = unique pallet identifier.\n"
			"Rub_Fabr_Date = date the rubber pallet was manufactured.\n\n"
			f"The user asked: {user_input}\n\n"
			f"Records found: {total_found} ({unique_pallets} unique pallets)\n"
			f"By quality: {quality_counts}\n"
			f"By group: {group_counts}\n\n"
			f"Data (first 60 rows):\n{result_str}\n\n"
			"Summarize rubber consumption clearly with quality and group breakdowns. Keep it concise."
		)

		text = _llm_complete(explain_prompt, purpose="rubber_summary")
		return None, text

	except Exception as e:
		logger.error("Rubber summary LLM failed: %s", e)
		return None, f"Rubber data found ({total_found} rows) but error formatting response."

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

	# Step 2 — Load text for selected documents
	doc_chunks = []
	for idx in selected_indices:
		entry = entries[idx - 1]
		text = _load_doc_text(entry)
		if text:
			# Cap each doc at 8000 chars to stay within token limits
			if len(text) > 8000:
				text = text[:8000] + "\n\n[... document truncated ...]"
			doc_chunks.append(
				f"=== DOCUMENT: {entry['filename']} ===\n"
				f"Description: {entry['description']}\n\n"
				f"{text}"
			)

	if not doc_chunks:
		return None, "I found relevant documents but could not read their contents. Check the logs."

	combined_docs = "\n\n".join(doc_chunks)

	# Step 3 — Answer the question using the document text
	answer_prompt = (
		_build_system_context() +
		"You are a knowledgeable assistant for the Metallic Calender at Michelin US2.\n"
		"Answer the user's question using ONLY the document content provided below.\n"
		"If the answer is not in the documents, say so clearly.\n"
		"Cite which document your answer comes from.\n\n"
		f"USER QUESTION: {user_input}\n\n"
		f"DOCUMENT CONTENT:\n{combined_docs}\n\n"
		"Provide a clear, concise answer. Use bullet points if listing multiple items."
	)

	try:
		text = _llm_complete(answer_prompt, purpose="doc_answer")
		return None, text
	except Exception as e:
		logger.error("Doc answer LLM failed: %s", e)
		return None, "I found the relevant documents but encountered an error generating the answer."    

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
	"""Handle memory save/recall/delete requests."""

	entries = _load_bot_memory()

	action_prompt = f"""You are the memory manager for the Metallic AI Assistant.
The user said: "{user_input}"

Current memory entries (as JSON):
{json.dumps(entries, indent=2)}

Determine what the user wants:
1. ADD - save a new fact
2. LIST - show all memory entries
3. DELETE - remove a specific entry (by partial match of content)
4. CLEAR - wipe all memory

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

	action = parsed.get("action", "").upper()

	if action == "LIST":
		if not entries:
			return None, "I don't have anything saved to memory yet."
		lines = ["Here's what I have in persistent memory:\n"]
		for i, e in enumerate(entries, 1):
			lines.append(f"**{i}.** [{e.get('timestamp', '?')}] {e['content']}")
		return None, "\n".join(lines)

	elif action == "CLEAR":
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
	"""Filter data, pick the most relevant chart, return figure + summary bullets."""

	report_type = params["report_type"]
	cq_codes = params["cq_codes"]
	years = params["years"] or None
	months = params["months"] or None
	crews = params["crews"] or None
	families = params["families"] or None
	series_id = params.get("series_id")

	cq_to_ser_count = column_maps["cq_to_ser_count"]
	cq_to_ser_length = column_maps["cq_to_ser_length"]
	all_cq_codes = column_maps["all_cq_codes"]
	cq_to_roll_count = column_maps["cq_to_roll_count"]
	cq_to_roll_length = column_maps["cq_to_roll_length"]

	filtered = _apply_filters(df_series, years, months, crews, families)

	if filtered.empty:
		return None, "No data found for the selected filters."

	period = _period_label(years or [], months or [])
	total_length = filtered["TotalLength"].sum()
	total_series = filtered["Ser_ID"].nunique()

	filtered_rolls = _filter_rolls(
		df_roll,
		ser_ids=filtered["Ser_ID"].unique(),
		years=years,
		months=months,
		crews=crews,
		families=families,
	)

	# ----- series detail -----
	if report_type == "series":
		series_data = filtered[filtered["Ser_ID"] == series_id]
		if series_data.empty:
			series_data = df_series[df_series["Ser_ID"] == series_id]
		if series_data.empty:
			return None, f"Series {series_id} not found in the data."

		row = series_data.iloc[0]
		ser_length = float(row.get("TotalLength", 1) or 1)
		candidate = cq_codes if cq_codes else all_cq_codes

		length_rows = []
		for code in candidate:
			count_col = cq_to_ser_count.get(code)
			len_col = cq_to_ser_length.get(code)
			if not count_col or count_col not in row.index:
				continue
			count = int(row.get(count_col, 0) or 0)
			raw = float(row.get(len_col, 0) or 0) if len_col and len_col in row.index else 0
			if count > 0 and raw > 0:
				length_rows.append({"CQ": code, "Pct_Length": round(raw / ser_length * 100, 2), "Raw_Length": raw})

		family_val = str(row.get("Family", "N/A")).strip()
		crew_str = _crew_summary_str(row)
		pct_d = float(row.get("DRollPercent", 0) or 0)
		cq20_pct = float(row.get("TotCQ20SerLenPerc", 0) or 0)
		cq20_tgt = float(row.get("CQ20_Target_%", 0) or 0)

		fig = _build_bar_chart(
			pd.DataFrame(length_rows),
			title=f"CQ Defect Length - Series {series_id}",
			subtitle=f"Family {family_val}  |  {crew_str}  |  {int(ser_length):,} m",
			y_label="% of Series Length",
		)
		d_icon = "OK" if pct_d > 95 else "WARN"
		cq20_icon = "OK" if cq20_pct <= cq20_tgt else "WARN"
		summary = (
			f"Series {series_id} - Family {family_val}, {crew_str}, {int(row.get('NumberofRolls', 0) or 0)} rolls\n\n"
			f"- D Roll %: {pct_d:.1f}% {d_icon}\n\n"
			f"- CQ20 %: {cq20_pct:.3f}% vs target {cq20_tgt:.3f}% {cq20_icon}"
		)
		return fig, summary

	# ----- single CQ focus -----
	if report_type == "cq_focus":
		cq_code = cq_codes[0] if cq_codes else "Total_CQ20"
		count_col = cq_to_ser_count.get(cq_code)
		length_col = cq_to_ser_length.get(cq_code)

		if not count_col or count_col not in filtered.columns:
			return None, f"No data columns found for {cq_code}."

		total_count = int(filtered[count_col].fillna(0).sum())
		total_cq_len = float(filtered[length_col].fillna(0).sum()) if length_col in filtered.columns else 0
		overall_pct = (total_cq_len / total_length * 100) if total_length > 0 else 0

		if cq_code == "Total_CQ20" and not crews and not families:
			fig = _build_cq20_target_chart(
				filtered,
				title="Total CQ20 % vs Overall Target - By Series",
				subtitle=period,
				overall_target=OVERALL_CQ20_TARGET,
			)
			if fig:
				avg_actual = float(filtered["TotCQ20SerLenPerc"].mean()) if "TotCQ20SerLenPerc" in filtered.columns else 0
				over_count = int((filtered["TotCQ20SerLenPerc"] > OVERALL_CQ20_TARGET).sum()) if "TotCQ20SerLenPerc" in filtered.columns else 0
				summary = (
					f"{cq_code} - {period}  |  {total_series} series\n\n"
					f"- Avg CQ20 %: {avg_actual:.3f}% vs target {OVERALL_CQ20_TARGET:.2f}%\n\n"
					f"- {over_count} series over target"
				)
				return fig, summary

		roll_count_col = cq_to_roll_count.get(cq_code)
		roll_length_col = cq_to_roll_length.get(cq_code)

		if (
			roll_count_col
			and roll_count_col in filtered_rolls.columns
			and roll_length_col
			and roll_length_col in filtered_rolls.columns
		):
			crew_grp = (
				filtered_rolls.groupby("_Crew")
				.agg(Length=(roll_length_col, "sum"), TotalLen=("Roll Length", "sum"))
				.reset_index()
			)
			crew_grp["Pct"] = crew_grp.apply(
				lambda r: (r["Length"] / r["TotalLen"] * 100) if r["TotalLen"] > 0 else 0, axis=1
			)
			crew_grp = crew_grp[crew_grp["Pct"] > 0].sort_values("Pct", ascending=False)

			chart_df = pd.DataFrame({
				"CQ": [f"Crew {int(c)}" for c in crew_grp["_Crew"]],
				"Pct_Length": crew_grp["Pct"].round(3).values,
				"Raw_Length": crew_grp["Length"].values,
			})

			fig = _build_bar_chart(
				chart_df,
				title=f"{cq_code} % of Roll Length by Crew",
				subtitle=f"{period}  |  {total_series} series  |  From roll-level data",
				y_label="% of Roll Length",
			)
			top_crew = f"Crew {int(crew_grp.iloc[0]['_Crew'])}" if not crew_grp.empty else "N/A"
			top_pct = crew_grp.iloc[0]["Pct"] if not crew_grp.empty else 0
			summary = (
				f"{cq_code} - {period}  |  {total_count:,} defects  |  {overall_pct:.3f}% of total length\n\n"
				f"- Highest: {top_crew} at {top_pct:.3f}%\n\n"
				f"- {total_series} series in period"
			)
			return fig, summary

		return None, f"No roll-level data available for {cq_code} crew breakdown."

	# ----- multi-CQ comparison -----
	if report_type == "multi_cq":
		length_rows = []
		for code in cq_codes:
			len_col = cq_to_ser_length.get(code)
			if not len_col or len_col not in filtered.columns:
				continue
			raw = float(filtered[len_col].fillna(0).sum())
			pct = (raw / total_length * 100) if total_length > 0 else 0
			if pct > 0:
				length_rows.append({"CQ": code, "Pct_Length": round(pct, 3), "Raw_Length": raw})

		fig = _build_bar_chart(
			pd.DataFrame(length_rows),
			title="CQ Defect Length Comparison",
			subtitle=f"{period}  |  Total Length: {int(total_length):,} m",
			y_label="% of Total Length",
		)
		bullets = [f"- {r['CQ']}: {r['Pct_Length']:.3f}%" for r in sorted(length_rows, key=lambda x: -x["Pct_Length"])]
		summary = f"CQ Comparison - {period}  |  {total_series} series\n\n" + "\n\n".join(bullets[:4])
		return fig, summary

	# ----- aggregate / totalized (same chart, slightly different titles) -----
	if report_type in ("aggregate", "totalized"):
		length_rows = []
		for code in all_cq_codes:
			len_col = cq_to_ser_length.get(code)
			count_col = cq_to_ser_count.get(code)
			if not count_col or count_col not in filtered.columns:
				continue
			raw = float(filtered[len_col].fillna(0).sum()) if len_col and len_col in filtered.columns else 0
			pct = (raw / total_length * 100) if total_length > 0 else 0
			if pct > 0:
				length_rows.append({"CQ": code, "Pct_Length": round(pct, 3), "Raw_Length": raw})

		length_rows.sort(key=lambda x: -x["Pct_Length"])

		if report_type == "aggregate":
			crew_label = f"Crew {', '.join(str(c) for c in crews)}" if crews else ""
			fam_label = f"Family {', '.join(families)}" if families else ""
			title_parts = [p for p in [crew_label, fam_label] if p]
			title = " + ".join(title_parts) if title_parts else "All Production"
		else:
			title = "All Production"

		fig = _build_bar_chart(
			pd.DataFrame(length_rows),
			title=f"CQ Defect Length - {title}",
			subtitle=f"{period}  |  {total_series} series  |  {int(total_length):,} m",
			y_label="% of Total Length",
		)
		avg_d = float(filtered["DRollPercent"].mean())
		avg_cq20 = float(filtered["TotCQ20SerLenPerc"].mean()) if "TotCQ20SerLenPerc" in filtered.columns else 0
		d_icon = "OK" if avg_d > 95 else "WARN"
		cq20_icon = "OK" if avg_cq20 <= OVERALL_CQ20_TARGET else "WARN"
		top_cqs = ", ".join(r["CQ"] for r in length_rows[:3])
		summary = (
			f"{title} - {period}  |  {total_series} series  |  {int(total_length):,} m\n\n"
			f"- Avg D Roll %: {avg_d:.1f}% {d_icon}\n\n"
			f"- Avg CQ20 %: {avg_cq20:.3f}% vs target {OVERALL_CQ20_TARGET:.2f}% {cq20_icon}\n\n"
			f"- Top CQ defects: {top_cqs}"
		)
		return fig, summary

	return None, "Could not determine the right report for this question."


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
	"- df_series does not have a single Crew column.\n"
	"- df_series has Crew1_Pct, Crew2_Pct, Crew3_Pct, Crew4_Pct.\n"
	"- To filter series by crew: df_series[df_series['Crew4_Pct'] > 0].\n"
	"- df_roll has _Crew column with accurate per-roll crew.\n"
	"- For crew-specific CQ calculations, use df_roll grouped by _Crew.\n"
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
thinking_bubble = html.Div(
	html.P(
		"Thinking...",
		style={
			"backgroundColor": INPUT_BG,
			"color": GRAY,
			"padding": "10px 16px",
			"borderRadius": "18px 18px 18px 4px",
			"display": "inline-block",
			"marginBottom": "8px",
			"fontStyle": "italic",
			"fontSize": "14px",
			"border": f"1px solid {BORDER_COL}",
		},
	),
	id="thinking-bubble",
)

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



app.layout = html.Div(
	style={
		"backgroundColor": DARK_BG,
		"height": "100vh",
		"overflow": "hidden",
		"display": "flex",
		"flexDirection": "column",
		"fontFamily": "'Segoe UI', Arial, sans-serif",
	},
	children=[
		
		# Header
		html.Div(
			style={
				"backgroundColor": NAVY,
				"borderBottom": f"3px solid {YELLOW}",
				"padding": "0",
				"boxShadow": "0 2px 20px rgba(0,0,0,0.5)",
			},
			children=[
				html.Div(
					style={
						"maxWidth": "900px",
						"margin": "0 auto",
						"padding": "16px 24px",
						"display": "flex",
						"alignItems": "center",
						"justifyContent": "space-between",
					},
					children=[
						html.Div(
							style={"display": "flex", "alignItems": "center"},
							children=[
								html.Div(
									style={
										"width": "42px",
										"height": "42px",
										"backgroundColor": YELLOW,
										"borderRadius": "50%",
										"display": "flex",
										"alignItems": "center",
										"justifyContent": "center",
										"marginRight": "14px",
										"fontSize": "20px",
										"flexShrink": "0",
									},
									children="AI",
								),
								html.Div([
									html.H1(
										"MCal AI Assistant",
										style={
											"color": WHITE,
											"margin": "0",
											"fontSize": "20px",
											"fontWeight": "700",
											"letterSpacing": "0.3px",
										},
									),
									html.P(
										(
											"LOCAL TEST MODE | Dataiku disabled"
											if LOCAL_MODE
											else "Powered by GPT-5.1 | Metallic Calender US2"
										),
										style={
											"color": YELLOW,
											"margin": "2px 0 0 0",
											"fontSize": "12px",
											"fontWeight": "500",
										},
									),
								]),
							],
						),
						html.A(
							"Go to CQ Report",
							href=CQ_REPORT_URL,
							target="_blank",
							style={
								"color": YELLOW,
								"textDecoration": "none",
								"fontSize": "13px",
								"fontWeight": "600",
								"border": f"1px solid {YELLOW}",
								"padding": "6px 14px",
								"borderRadius": "20px",
							},
						),
					],
				)
			],
		),
		# Main body
		html.Div(
			style={
				"maxWidth": "900px",
				"margin": "0 auto",
				"padding": "24px 16px",
				"display": "flex",
				"flexDirection": "column",
				"flex": "1",
				"overflow": "hidden",
				"width": "100%",
			},
			children=[
				html.Div(
					style={"textAlign": "center", "padding": "20px", "marginBottom": "16px"},
					children=[
						html.P(
							(
								"Local test mode loaded. UI is available; Dataiku SQL and LLM actions are disabled."
								if LOCAL_MODE
								else "Ask me about CQ production, shift schedules, maintenance, fault messages, CQ20 detail, or rubber pallets."
							),
							style={"color": GRAY, "fontSize": "14px", "margin": "0"},
						)
					],
				),
				html.Div(
					id="chat-history",
					style={
						"flex": "1",
						"overflowY": "auto",
						"padding": "16px",
						"backgroundColor": PANEL_BG,
						"borderRadius": "16px",
						"border": f"1px solid {BORDER_COL}",
						"marginBottom": "16px",
						"boxShadow": "0 4px 24px rgba(0,0,0,0.3)",
					},
				),
				html.Div(
					style={
						"display": "flex",
						"gap": "10px",
						"alignItems": "center",
						"backgroundColor": PANEL_BG,
						"borderRadius": "16px",
						"border": f"1px solid {BORDER_COL}",
						"padding": "8px 8px 8px 16px",
						"boxShadow": "0 4px 24px rgba(0,0,0,0.3)",
					},
					children=[
						dcc.Input(
							id="user-input",
							placeholder="Ask something about your CQ data, schedules, or maintenance...",
							type="text",
							n_submit=0,
							debounce=False,
							style={
								"flex": "1",
								"backgroundColor": "transparent",
								"border": "none",
								"outline": "none",
								"color": WHITE,
								"fontSize": "15px",
								"padding": "8px 0",
								"fontFamily": "'Segoe UI', Arial, sans-serif",
							},
						),
						dcc.Upload(
							id="doc-upload",
							children=html.Div(
								"📎",
								style={
									"fontSize": "20px",
									"cursor": "pointer",
									"padding": "6px 10px",
									"borderRadius": "8px",
									"color": GRAY,
								},
							),
							accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md",
							multiple=False,
							style={"flexShrink": "0"},
						),
						html.Button(
							"Send",
							id="send-button",
							style={
								"backgroundColor": YELLOW,
								"color": NAVY,
								"border": "none",
								"borderRadius": "12px",
								"padding": "10px 20px",
								"fontWeight": "700",
								"fontSize": "14px",
								"cursor": "pointer",
								"flexShrink": "0",
								"fontFamily": "'Segoe UI', Arial, sans-serif",
							},
						),
					],
				),
				dcc.Store(id="pending-question", data=None),
				dcc.Store(id="chat-memory", data=[]),
				dcc.Store(id="chart-code-memory", data=None),
				dcc.Store(id="pending-upload", data=None),
				dcc.Store(id="pending-export", data=None),
				dcc.Download(id="chat-export-download"),
				# Description modal — appears after file drop
				html.Div(
					id="upload-modal",
					style={
						"display": "none",
						"position": "fixed",
						"top": "0",
						"left": "0",
						"width": "100%",
						"height": "100%",
						"backgroundColor": "rgba(0,0,0,0.6)",
						"zIndex": "1000",
						"justifyContent": "center",
						"alignItems": "center",
					},
					children=[
						html.Div(
							style={
								"backgroundColor": PANEL_BG,
								"border": f"1px solid {BORDER_COL}",
								"borderRadius": "16px",
								"padding": "28px",
								"width": "440px",
								"boxShadow": "0 8px 32px rgba(0,0,0,0.5)",
							},
							children=[
								html.H3(
									"Save Document",
									style={"color": WHITE, "margin": "0 0 6px 0",
										   "fontSize": "17px", "fontWeight": "700"},
								),
								html.P(
									id="upload-filename-label",
									style={"color": YELLOW, "fontSize": "13px", "margin": "0 0 16px 0"},
								),
								html.P("Your name:", style={"color": GRAY, "fontSize": "13px", "margin": "0 0 6px 0"}),
								dcc.Input(
									id="doc-uploader-name",
									placeholder="e.g. John Smith",
									type="text",
									style={
										"width": "100%", "backgroundColor": INPUT_BG,
										"border": f"1px solid {BORDER_COL}", "borderRadius": "8px",
										"color": WHITE, "fontSize": "14px", "padding": "10px 12px",
										"outline": "none", "boxSizing": "border-box",
										"fontFamily": "'Segoe UI', Arial, sans-serif",
										"marginBottom": "12px",
									},
								),
								html.P("Group folder:", style={"color": GRAY, "fontSize": "13px", "margin": "0 0 6px 0"}),
								dcc.Dropdown(
									id="folder-select",
									options=[{"label": f, "value": f} for f in FOLDER_STRUCTURE],
									placeholder="Select a folder...",
									style={
										"backgroundColor": INPUT_BG, "color": NAVY,
										"border": f"1px solid {BORDER_COL}", "borderRadius": "8px",
										"marginBottom": "12px", "fontSize": "14px",
									},
								),
								html.Div(
									id="subfolder-row",
									style={"display": "none", "marginBottom": "12px"},
									children=[
										html.P("Subfolder:", style={"color": GRAY, "fontSize": "13px", "margin": "0 0 6px 0"}),
										dcc.Dropdown(
											id="subfolder-select",
											options=[],
											placeholder="Select a subfolder...",
											style={
												"backgroundColor": INPUT_BG, "color": NAVY,
												"border": f"1px solid {BORDER_COL}", "borderRadius": "8px",
												"fontSize": "14px",
											},
										),
									],
								),
								html.P(
									"Document description (help the bot know when to use this):",
									style={"color": GRAY, "fontSize": "13px", "margin": "0 0 6px 0"},
								),
								dcc.Input(
									id="doc-description-input",
									placeholder="e.g. Winch maintenance manual for ZPMC13",
									type="text",
									style={
										"width": "100%", "backgroundColor": INPUT_BG,
										"border": f"1px solid {BORDER_COL}", "borderRadius": "8px",
										"color": WHITE, "fontSize": "14px", "padding": "10px 12px",
										"outline": "none", "boxSizing": "border-box",
										"fontFamily": "'Segoe UI', Arial, sans-serif",
									},
								),
								html.Div(
									style={"display": "flex", "gap": "10px",
										   "marginTop": "18px", "justifyContent": "flex-end"},
									children=[
										html.Button("Cancel", id="upload-cancel-btn", style={
											"backgroundColor": "transparent", "color": GRAY,
											"border": f"1px solid {BORDER_COL}", "borderRadius": "10px",
											"padding": "8px 18px", "cursor": "pointer", "fontSize": "13px",
											"fontFamily": "'Segoe UI', Arial, sans-serif",
										}),
										html.Button("Save Document", id="upload-confirm-btn", style={
											"backgroundColor": YELLOW, "color": NAVY, "border": "none",
											"borderRadius": "10px", "padding": "8px 18px", "cursor": "pointer",
											"fontWeight": "700", "fontSize": "13px",
											"fontFamily": "'Segoe UI', Arial, sans-serif",
										}),
									],
								),
							],
						)
					],
				),
			],
		),
	],
)



# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Upload callbacks
# ---------------------------------------------------------------------------
@app.callback(
	Output("upload-modal", "style"),
	Output("upload-filename-label", "children"),
	Output("pending-upload", "data"),
	Input("doc-upload", "contents"),
	State("doc-upload", "filename"),
	prevent_initial_call=True,
)
def show_upload_modal(contents, filename):
	"""When a file is dropped, show the description modal."""
	if not contents or not filename:
		return {"display": "none"}, "", None

	return (
		{
			"display": "flex",
			"position": "fixed",
			"top": "0",
			"left": "0",
			"width": "100%",
			"height": "100%",
			"backgroundColor": "rgba(0,0,0,0.6)",
			"zIndex": "1000",
			"justifyContent": "center",
			"alignItems": "center",
		},
		f"📄 {filename}",
		{"contents": contents, "filename": filename},
	)

@app.callback(
	Output("subfolder-select", "options"),
	Output("subfolder-select", "value"),
	Output("subfolder-row", "style"),
	Input("folder-select", "value"),
	prevent_initial_call=True,
)
def update_subfolder_options(folder):
	if not folder:
		return [], None, {"display": "none"}
	subfolders = FOLDER_STRUCTURE.get(folder, [])
	if subfolders:
		options = [{"label": s, "value": s} for s in subfolders]
		return options, None, {"display": "block", "marginBottom": "12px"}
	return [], None, {"display": "none"}

@app.callback(
	Output("upload-modal", "style", allow_duplicate=True),
	Output("chat-history", "children", allow_duplicate=True),
	Output("chat-memory", "data", allow_duplicate=True),
	Output("pending-upload", "data", allow_duplicate=True),
	Output("doc-description-input", "value"),
	Output("doc-uploader-name", "value"),
	Output("folder-select", "value"),
	Output("subfolder-select", "value", allow_duplicate=True),
	Input("upload-confirm-btn", "n_clicks"),
	Input("upload-cancel-btn", "n_clicks"),
	State("pending-upload", "data"),
	State("doc-description-input", "value"),
	State("doc-uploader-name", "value"),
	State("folder-select", "value"),
	State("subfolder-select", "value"),
	State("chat-history", "children"),
	State("chat-memory", "data"),
	prevent_initial_call=True,
)
def handle_upload_confirm(confirm_clicks, cancel_clicks, pending, description,
						  uploader_name, folder, subfolder,
						  chat_history, memory):
	from dash import ctx
	hidden_style = {"display": "none"}
	chat_history = chat_history or []
	memory = memory or []

	# Reset outputs helper
	reset = (hidden_style, chat_history, memory, None, "", "", None, None)

	if ctx.triggered_id == "upload-cancel-btn":
		return reset

	# Validate required fields
	missing = []
	if not uploader_name or not uploader_name.strip():
		missing.append("your name")
	if not folder:
		missing.append("a group folder")
	if FOLDER_STRUCTURE.get(folder) and not subfolder:
		missing.append(f"a subfolder (required for {folder})")
	if not description or not description.strip():
		missing.append("a description")

	if missing or not pending:
		msg = f"⚠️ Please fill in: {', '.join(missing)}." if missing else "⚠️ No file pending."
		# Return without closing modal — just show warning in description placeholder
		# Simplest approach: don't close modal, return no_update for most outputs
		return (
			# Keep modal open by returning current style — use no_update trick:
			{"display": "flex", "position": "fixed", "top": "0", "left": "0",
			 "width": "100%", "height": "100%", "backgroundColor": "rgba(0,0,0,0.6)",
			 "zIndex": "1000", "justifyContent": "center", "alignItems": "center"},
			chat_history, memory, pending,
			description, uploader_name, folder, subfolder,
		)

	contents  = pending["contents"]
	filename  = pending["filename"]
	uploader_name = uploader_name.strip()
	description   = description.strip()
	folder        = folder.strip()
	subfolder     = (subfolder or "").strip()

	try:
		import base64
		content_type, content_string = contents.split(",", 1)
		file_bytes = base64.b64decode(content_string)

		extracted_text = _extract_text(filename, file_bytes)

		# Build full paths
		base_name     = filename.rsplit(".", 1)[0]
		text_filename = base_name + "_extracted.txt"
		if subfolder:
			file_path = f"{folder}/{subfolder}/{filename}"
			text_path = f"{folder}/{subfolder}/{text_filename}"
		else:
			file_path = f"{folder}/{filename}"
			text_path = f"{folder}/{text_filename}"

		if not extracted_text:
			msg = (f"⚠️ Uploaded **{filename}** to **{folder}"
				   f"{'/' + subfolder if subfolder else ''}** "
				   "but could not extract text. The file may be empty or unsupported.")
		else:
			_save_doc_file(file_path, file_bytes)
			_save_doc_text(text_path, extracted_text)

			entries = _load_doc_index()
			# Replace if same file_path already exists
			entries = [e for e in entries if e.get("file_path") != file_path]
			entries.append({
				"filename":     filename,
				"text_filename": text_filename,   # kept for backward compat
				"file_path":    file_path,
				"text_path":    text_path,
				"folder":       folder,
				"subfolder":    subfolder,
				"uploaded_by":  uploader_name,
				"description":  description,
				"uploaded":     datetime.now().strftime("%Y-%m-%d %H:%M"),
				"char_count":   len(extracted_text),
			})
			_save_doc_index(entries)

			# ── Notification ──────────────────────────────────────────────────────
			_send_notification_email(
				subject=f"[MCal Bot] New Document Uploaded: {filename}",
				body=(
					f"A new document was uploaded to the MCal AI Assistant.\n\n"
					f"File       : {filename}\n"
					f"Uploaded by: {uploader_name}\n"
					f"Location   : {folder}{'/' + subfolder if subfolder else ''}\n"
					f"Description: {description}\n"
					f"Size       : {len(extracted_text):,} characters extracted\n"
					f"Timestamp  : {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
					f"Total documents in index: {len(entries)}\n\n"
					f"If you did not authorize this upload, log in and ask the bot: "
					f"\"What documents do you have?\" to review."
				),
			)
			# ─────────────────────────────────────────────────────────────────────

			# ── Generate keywords and persist to both index and bot memory ──
			kw_list, kw_summary = [], ""
			try:
				kw_list, kw_summary = _generate_doc_keywords(
					filename, description, extracted_text
				)
				if kw_list:
					# Write keywords back into the index entry we just saved
					entries[-1]["keywords"] = kw_list
					entries[-1]["kw_summary"] = kw_summary
					_save_doc_index(entries)

					# Add a memory entry so the router + system context see this doc
					loc = f"{folder}/{subfolder}" if subfolder else folder
					mem_entries = _load_bot_memory()
					mem_entries.append({
						"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
						"type":      "doc",
						"content": (
							f"Document '{filename}' saved to {loc}. "
							f"{kw_summary} "
							f"Keywords: {', '.join(kw_list)}"
						),
					})
					_save_bot_memory(mem_entries)
			except Exception as e:
				logger.warning("Post-upload keyword indexing failed: %s", e)

			location = f"{folder}/{subfolder}" if subfolder else folder
			kw_preview = (
				f"\n\n🔑 **Keywords indexed:** "
				f"{', '.join(kw_list[:8])}"
				f"{'...' if len(kw_list) > 8 else ''}"
			) if kw_list else ""

			msg = (
				f"📄 **{filename}** saved to **{location}**\n\n"
				f"**Uploaded by:** {uploader_name}\n\n"
				f"**Description:** {description}\n\n"
				f"**Extracted:** {len(extracted_text):,} characters"
				f"{kw_preview}\n\n"
				"You can now ask questions about this document."
			)

		confirm_bubble = html.Div(
			style={"display": "flex", "alignItems": "flex-start",
				   "marginBottom": "12px", "gap": "10px"},
			children=[
				html.Div("AI", style={
					"width": "32px", "height": "32px", "backgroundColor": YELLOW,
					"borderRadius": "50%", "display": "flex", "alignItems": "center",
					"justifyContent": "center", "fontSize": "12px",
					"flexShrink": "0", "marginTop": "2px",
				}),
				html.Div(
					style={"backgroundColor": INPUT_BG, "color": WHITE,
						   "padding": "10px 16px", "borderRadius": "4px 18px 18px 18px",
						   "fontSize": "14px", "lineHeight": "1.6",
						   "border": f"1px solid {BORDER_COL}"},
					children=dcc.Markdown(msg, style={"color": WHITE, "margin": "0",
													   "fontSize": "14px"}),
				),
			],
		)

		memory = memory + [{"role": "assistant", "content": msg}]
		if len(memory) > 10:
			memory = memory[-10:]

		return hidden_style, chat_history + [confirm_bubble], memory, None, "", "", None, None

	except Exception as e:
		logger.error("Upload processing failed: %s", e)
		return hidden_style, chat_history, memory, None, "", "", None, None
@app.callback(
	Output("chat-history", "children"),
	Output("user-input", "value"),
	Output("pending-question", "data"),
	Output("chat-memory", "data"),
	Output("chart-code-memory", "data"),
	Input("send-button", "n_clicks"),
	Input("user-input", "n_submit"),
	State("user-input", "value"),
	State("chat-history", "children"),
	State("chat-memory", "data"),
	State("chart-code-memory", "data"),
	prevent_initial_call=True,
)
def show_thinking(n_clicks, n_submit, user_input, chat_history, memory, chart_code):
	if not user_input or not user_input.strip():
		return chat_history or [], "", None, memory or [], chart_code

	chat_history = chat_history or []
	memory = memory or []

	# Reset keywords
	reset_keywords = ["reset", "start over", "new question", "clear", "fresh start"]
	if any(kw in user_input.lower() for kw in reset_keywords):
		logger.info("Chat reset requested")
		reset_bubble = html.Div(
			style={"textAlign": "right", "marginBottom": "12px"},
			children=html.Div(
				user_input,
				style={
					"backgroundColor": NAVY,
					"color": WHITE,
					"padding": "10px 16px",
					"borderRadius": "18px 18px 4px 18px",
					"display": "inline-block",
					"maxWidth": "70%",
					"fontSize": "14px",
					"lineHeight": "1.5",
					"border": f"1px solid {BORDER_COL}",
					"textAlign": "left",
				},
			),
		)
		confirm_bubble = html.Div(
			style={"display": "flex", "alignItems": "flex-start", "marginBottom": "12px", "gap": "10px"},
			children=[
				html.Div(
					"AI",
					style={
						"width": "32px",
						"height": "32px",
						"backgroundColor": YELLOW,
						"borderRadius": "50%",
						"display": "flex",
						"alignItems": "center",
						"justifyContent": "center",
						"fontSize": "12px",
						"flexShrink": "0",
						"marginTop": "2px",
					},
				),
				html.Div(
					style={
						"backgroundColor": INPUT_BG,
						"color": WHITE,
						"padding": "10px 16px",
						"borderRadius": "4px 18px 18px 18px",
						"fontSize": "14px",
						"lineHeight": "1.6",
						"border": f"1px solid {BORDER_COL}",
					},
					children="Chart memory cleared. What would you like to look at next?",
				),
			],
		)
		return chat_history + [reset_bubble, confirm_bubble], "", None, [], None

	# Append to memory (increased window from 6 to 10 for better multi-turn)
	memory = memory + [{"role": "user", "content": user_input}]
	if len(memory) > 10:
		memory = memory[-10:]

	user_bubble = html.Div(
		style={"textAlign": "right", "marginBottom": "12px"},
		children=html.Div(
			user_input,
			style={
				"backgroundColor": NAVY,
				"color": WHITE,
				"padding": "10px 16px",
				"borderRadius": "18px 18px 4px 18px",
				"display": "inline-block",
				"maxWidth": "70%",
				"fontSize": "14px",
				"lineHeight": "1.5",
				"border": f"1px solid {BORDER_COL}",
				"textAlign": "left",
			},
		),
	)

	return chat_history + [user_bubble, thinking_bubble], "", user_input, memory, chart_code


@app.callback(
	Output("chat-history", "children", allow_duplicate=True),
	Output("chat-memory", "data", allow_duplicate=True),
	Output("chart-code-memory", "data", allow_duplicate=True),
	Output("chat-export-download", "data"),
	Output("pending-export", "data"),
	Input("pending-question", "data"),
	State("chat-history", "children"),
	State("chat-memory", "data"),
	State("chart-code-memory", "data"),
	State("pending-export", "data"),
	prevent_initial_call=True,
)
def get_llm_response(user_input, chat_history, memory, chart_code, pending_export):
	if not user_input:
		return chat_history or [], memory or [], chart_code, no_update, no_update

	chat_history = chat_history or []
	memory = memory or []

	# Remove thinking bubble
	if chat_history and isinstance(chat_history[-1], dict):
		chat_history = chat_history[:-1]

	ai_response = None
	figure      = None
	download_data      = no_update
	new_pending_export = no_update
	handled = False


	# ── Intercept: pending export / doc download selection ───────────────────
	if pending_export and user_input:
		awaiting = pending_export.get("awaiting")

		# Doc download — user is picking which file to download
		if pending_export.get("type") == "doc_download" and awaiting == "doc_selection":
			num_match = re.match(r'^\s*(\d+)\b', user_input.strip())
			if num_match:
				idx = int(num_match.group(1)) - 1
				entries = pending_export.get("entries", [])
				if 0 <= idx < len(entries):
					entry      = entries[idx]
					file_bytes = _load_doc_file(entry)
					if file_bytes:
						download_data      = dcc.send_bytes(file_bytes, entry["filename"])
						ai_response        = f"⬇️ Downloading **{entry['filename']}** now."
						new_pending_export = None
					else:
						ai_response        = f"Found **{entry['filename']}** but could not read the file."
						new_pending_export = None
				else:
					ai_response       = f"Please reply with a number between 1 and {len(entries)}."
					new_pending_export = pending_export
			else:
				ai_response        = "Please reply with the number of the document you want."
				new_pending_export  = pending_export
			handled = True

		# Export — user is picking which response to export
		elif awaiting == "selection":
			num_match = re.match(r'^\s*([123])\b', user_input.strip())
			detected_fmt = _detect_export_format(user_input)
			if num_match:
				idx = int(num_match.group(1)) - 1
				candidates = pending_export.get("candidates", [])
				if 0 <= idx < len(candidates):
					selected = candidates[idx]
					pending_export["content"] = selected["content"]
					pending_export["title"] = (
						re.sub(r'[*#]', '', selected["label"]).strip()[:80]
					)
					pending_export.pop("candidates", None)
					if detected_fmt:
						pending_export["format"]   = detected_fmt
						pending_export["awaiting"] = None
						df_series, df_roll, _col_maps = _get_data()
						download_data, ai_response = _generate_export_file(
							pending_export, df_series, df_roll
						)
						new_pending_export = None
					else:
						pending_export["awaiting"] = "format"
						ai_response = (
							f"Got it — exporting **{selected['label']}**. "
							"What format would you like?\n\n"
							"- **PDF** — formatted document with Michelin styling\n"
							"- **Word** — editable .docx file\n"
							"- **Text** — plain .txt file"
						)
						new_pending_export = pending_export
				else:
					ai_response        = "Please reply with 1, 2, or 3 to select a response."
					new_pending_export  = pending_export
			else:
				ai_response        = "Please reply with 1, 2, or 3 to select which response to export."
				new_pending_export  = pending_export
			handled = True

		# Export — user is picking the file format
		elif awaiting == "format":
			detected = _detect_export_format(user_input)
			if detected:
				pending_export["format"]   = detected
				pending_export["awaiting"] = None
				df_series, df_roll, _col_maps = _get_data()
				download_data, ai_response = _generate_export_file(
					pending_export, df_series, df_roll
				)
				new_pending_export = None
			else:
				ai_response = (
					"I didn't catch the format. Please say **PDF**, **Word**, or **Text**."
				)
				new_pending_export = pending_export
			handled = True

	

	if not handled:
		try:
			bucket = route_question(user_input, memory)
			logger.info("ROUTER -> %s for: %s", bucket, user_input[:100])

			if bucket == "STANDARD_REPORT":
				params = extract_params(user_input, memory)
				if params is None:
					ai_response = (
						"I understood you want a report, but I could not parse details. "
						"Please include CQ code, crew, family, or time period."
					)
				else:
					df_series, df_roll, column_maps = _get_data()
					figure, ai_response = dispatch_standard(params, df_series, df_roll, column_maps)
					if figure is None and not ai_response:
						ai_response = "I could not generate a chart for that request. Please be more specific."

			elif bucket == "SHIFT_SUMMARY":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = (
						"I couldn't parse the shift reference. "
						"Try: \"summary of last night's E shift\" or "
						"\"morning shift report for yesterday\"."
					)
				else:
					figure, ai_response = dispatch_shift_summary(params, user_input, memory)

			elif bucket == "EXPORT_REQUEST":
				ai_response, pending_data = dispatch_export_request(user_input, memory, chart_code)
				if pending_data and pending_data.get("format") and not pending_data.get("awaiting"):
					df_series, df_roll, _col_maps = _get_data()
					download_data, gen_msg = _generate_export_file(pending_data, df_series, df_roll)
					ai_response = gen_msg
					new_pending_export = None
				elif pending_data:
					new_pending_export = pending_data

			elif bucket == "SHIFT_LOOKUP":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = "I could not parse the scheduling question. Please specify date/range or crew."
				else:
					figure, ai_response = dispatch_shift_lookup(params, user_input, memory)

			elif bucket == "MAINTENANCE_LOOKUP":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = "I could not parse the maintenance question. Please specify date, series, or location."
				else:
					figure, ai_response = dispatch_maintenance_lookup(params, user_input, memory)

			elif bucket == "DOWNTIME_LOOKUP":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = (
						"I could not parse the downtime question. "
						"Please specify a series ID, date range, crew, DT code, or machine."
					)
				else:
					figure, ai_response = dispatch_downtime_lookup(params, user_input, memory)

			elif bucket == "SCRAP_LOOKUP":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = (
						"I could not parse the scrap question. "
						"Please specify a series ID, date range, crew, or quality code."
					)
				else:
					figure, ai_response = dispatch_scrap_lookup(params, user_input, memory)

			elif bucket == "FAULT_LOOKUP":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = "I could not parse the fault message question. Please specify series, roll, or date."
				else:
					figure, ai_response = dispatch_fault_lookup(params, user_input, memory)

			elif bucket == "CQ20_DETAIL":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = "I could not parse the CQ20 detail question. Please specify series or roll."
				else:
					figure, ai_response = dispatch_cq20_detail(params, user_input, memory)

			elif bucket == "RUBBER_LOOKUP":
				params = extract_pg_params(user_input, memory)
				if params is None:
					ai_response = "I could not parse the rubber question. Please specify series, quality code, or date range."
				else:
					figure, ai_response = dispatch_rubber_lookup(params, user_input, memory)

			elif bucket == "DOC_LOOKUP":
				figure, ai_response = dispatch_doc_lookup(user_input, memory)

			elif bucket == "DOC_DOWNLOAD":
				download_data, pending_data, ai_response = dispatch_doc_download(user_input, memory)
				if pending_data:
					new_pending_export = pending_data

			elif bucket == "MEMORY_WRITE":
				figure, ai_response = dispatch_memory_write(user_input, memory)

			elif bucket == "CLARIFY":
				ai_response = (
					"I'm the Metallic AI Assistant. I can help with CQ reports, shift schedules, "
					"maintenance, Level 2 messages, CQ20 detail, and rubber pallets. "
					"Please include a scope like series ID, crew, date range, or CQ code."
				)

			elif bucket == "DATA_LOOKUP":
				try:
					df_series, df_roll, _column_maps = _get_data()
					ser_schema = df_series.dtypes.reset_index()
					ser_schema.columns = ["Column", "Type"]
					ser_schema_str = ser_schema.to_string(index=False)

					roll_schema = df_roll.dtypes.reset_index()
					roll_schema.columns = ["Column", "Type"]
					roll_schema_str = roll_schema.to_string(index=False)

					lookup_prompt = (
						"You are a Python/pandas expert. Answer using df_series and/or df_roll.\n\n"
						f"df_series schema:\n{ser_schema_str}\n\n"
						f"df_roll schema:\n{roll_schema_str}\n\n"
						f"{CQ_DEFINITIONS}\n"
						f"{CREW_DATA_NOTE}\n"
						"Key rules:\n"
						"- DateMfg is datetime64 — always wrap comparison values with pd.Timestamp(), e.g. df[df['DateMfg'] >= pd.Timestamp('2026-05-06')]\n"
						"- Never compare DateMfg directly to a string — always use pd.Timestamp()\n"
						"- For 'last night' use a window: pd.Timestamp('yesterday 19:30') to pd.Timestamp('today 07:30')\n"
						"- Use _Year and _Month integer columns for year/month filtering instead of DateMfg where possible\n"
						"- CQ % = sum(CQ_Length) / sum(TotalLength) * 100\n"
						"- Family is categorical; use _Family\n"
						"- For crew-specific questions, use df_roll grouped by _Crew\n"
						f"- Today is {date.today().strftime('%B %d, %Y')}\n"
						"- SERIES TIMEFRAME: A series START time is its own DateMfg. A series END time\n"
						"  is the DateMfg of the NEXT series in chronological order (the calender runs\n"
						"  continuously). To find a series end time: sort df_series by DateMfg, find the\n"
						"  row for the target series, then take DateMfg from the next row. If it is the\n"
						"  last series in the data, note that the end time is not yet available.\n\n"
						"IMPORTANT: Do NOT use import statements. Do NOT use open(), os, sys, or subprocess.\n"
						"Available variables: df_series, df_roll, pd, datetime, timedelta — do NOT import anything.\n"
						"To build time windows use datetime.now(), timedelta(hours=12), or pd.Timestamp().\n\n"
						f"User question: {user_input}\n\n"
						"Write short Python. Store answer in RESULT string. No imports, no print. Return code only.\n"
						"FORMATTING RULES for RESULT:\n"
						"- For series lists: return ONLY the series IDs as a comma-separated string, e.g. '510-26, 509-26, 508-26'\n"
						"- No timestamps, no column names, no brackets, no index numbers\n"
						"- If a single number or fact: return just the value as a plain string\n"
						"- Keep it as short and clean as possible — the user reads this directly\n"
					)

					code_response = _llm_complete(lookup_prompt, purpose="data_lookup_codegen")
					generated_code = code_response.strip().replace("```python", "").replace("```", "").strip()

					from datetime import datetime, timedelta
					local_ns = _sandbox_exec(
						generated_code,
						extra_vars={
							"df_series": df_series,
							"df_roll": df_roll,
							"pd": pd,
							"datetime": datetime,
							"timedelta": timedelta,
						},
					)
					result = local_ns.get("RESULT", "No result returned.")
					ai_response = str(result)
				except RuntimeError as e:
					ai_response = str(e)
					figure = None
				except Exception as e:
					logger.error("DATA_LOOKUP exec error: %s\n%s", e, traceback.format_exc())
					ai_response = f"Error looking up data: {str(e)}"
					figure = None

			elif bucket == "CUSTOM_CHART":
				try:
					df_series, df_roll, _column_maps = _get_data()
					ser_schema = df_series.dtypes.reset_index()
					ser_schema.columns = ["Column", "Type"]
					ser_schema_str = ser_schema.to_string(index=False)

					roll_schema = df_roll.dtypes.reset_index()
					roll_schema.columns = ["Column", "Type"]
					roll_schema_str = roll_schema.to_string(index=False)

					chart_context = ""
					if chart_code:
						chart_context = (
							"The user previously generated this chart code:\n"
							f"{chart_code}\n\n"
							"If user asks to modify this chart, update that code.\n\n"
						)

					chart_prompt = (
						"You are a Python/pandas expert. Create a chart using df_series and/or df_roll.\n\n"
						f"df_series schema:\n{ser_schema_str}\n\n"
						f"df_roll schema:\n{roll_schema_str}\n\n"
						f"{CQ_DEFINITIONS}\n"
						f"{CREW_DATA_NOTE}\n"
						"Use _Year/_Month for time filtering. Use df_roll for crew charts.\n"
						"SERIES TIMEFRAME: A series START time is its own DateMfg. A series END time\n"
						"is the DateMfg of the NEXT series in chronological order.\n\n"
						"IMPORTANT: Do NOT use import statements. Do NOT use open(), os, sys, or subprocess.\n"
						"Only use pandas (pd) and plotly.express (px) operations.\n\n"
						f"{chart_context}"
						f"User request: {user_input}\n\n"
						"Write Python with pandas and plotly.express (px). Store figure in FIGURE. No imports, no print."
					)

					code_response = _llm_complete(chart_prompt, purpose="custom_chart_codegen")
					generated_code = code_response.strip().replace("```python", "").replace("```", "").strip()

					from datetime import datetime, timedelta
					local_ns = _sandbox_exec(
						generated_code,
						extra_vars={
							"df_series": df_series,
							"df_roll": df_roll,
							"pd": pd,
							"px": px,
							"datetime": datetime,
							"timedelta": timedelta,
						},
					)
					figure = local_ns.get("FIGURE", None)
					chart_code = generated_code
					ai_response = "Chart generated based on your request."
				except RuntimeError as e:
					ai_response = str(e)
					figure = None
				except Exception as e:
					logger.error("CUSTOM_CHART exec error: %s\n%s", e, traceback.format_exc())
					ai_response = f"Error generating chart: {str(e)}"
					figure = None

			else:
				ai_response = "I was not sure how to handle that. Please rephrase."

		except Exception as e:
			logger.error("Top-level dispatch error: %s\n%s", e, traceback.format_exc())
			ai_response = "Something went wrong processing your question. Please try again."

	if ai_response is None:
		ai_response = "I was not sure how to handle that. Please rephrase."

	memory = memory + [{"role": "assistant", "content": ai_response}]
	if len(memory) > 10:
		memory = memory[-10:]

	ai_bubble = html.Div(
	style={"marginBottom": "12px"},
	children=[
		# Text row — avatar + message bubble
		html.Div(
			style={"display": "flex", "alignItems": "flex-start", "gap": "10px"},
			children=[
				html.Div(
					"AI",
					style={
						"width": "32px", "height": "32px",
						"backgroundColor": YELLOW, "borderRadius": "50%",
						"display": "flex", "alignItems": "center",
						"justifyContent": "center", "fontSize": "12px",
						"flexShrink": "0", "marginTop": "2px",
					},
				),
				html.Div(
					style={
						"backgroundColor": INPUT_BG, "color": WHITE,
						"padding": "10px 16px", "borderRadius": "4px 18px 18px 18px",
						"fontSize": "14px", "lineHeight": "1.6",
						"border": f"1px solid {BORDER_COL}", "maxWidth": "75%",
					},
					children=dcc.Markdown(
						ai_response,
						style={"color": WHITE, "margin": "0", "fontSize": "14px", "lineHeight": "1.6"},
					),
				),
			],
		),
		# Chart row — full width, no avatar, no bubble constraint
		dcc.Graph(
			figure=figure,
			config={"displayModeBar": True, "toImageButtonOptions": {"format": "png", "filename": "mcal_cq_chart"}},
			style={"width": "100%", "marginTop": "10px", "borderRadius": "12px", "overflow": "hidden"},
		) if figure is not None else None,
	],
)

	return chat_history + [ai_bubble], memory, chart_code, download_data, new_pending_export