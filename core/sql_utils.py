"""
core/sql_utils.py
=================
Safe SQL execution against Dataiku-managed database connections.

Provides:
  - Input validation (regex + range checks) before anything touches SQL
  - A thin wrapper around Dataiku SQLExecutor2
  - Common validation patterns reusable across projects

Reusable for any Dataiku-connected bot — no project-specific logic here.
"""

import re
import logging
import traceback
import importlib

import pandas as pd

logger = logging.getLogger("app.core.sql_utils")


# ── Validation patterns ───────────────────────────────────────────────────
# These are the common ones. Add project-specific patterns in your
# mcal/ layer and pass them to _validate() directly.

RE_DATE         = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_SERIES_ID    = re.compile(r"^\d{1,5}-\d{2,4}$")
RE_LOCATION     = re.compile(r"^[A-Z0-9]{3,10}$")
RE_WO_TYPE      = re.compile(r"^[A-Z]{1,3}$")
RE_KEYWORD      = re.compile(r"^[A-Za-z0-9 _\-]{1,50}$")
RE_RUBBER_QUAL  = re.compile(r"^[A-Za-z0-9X]{4,20}$")
RE_DTCODE       = re.compile(r"^[A-Z]\d{1,2}$")
RE_SHIFT_TYPE   = re.compile(r"^[ME]$")


def validate(value, pattern: re.Pattern, label: str):
	"""
	Validate a string value against a regex pattern.
	Returns the stripped value or None if empty.
	Raises ValueError if the value is non-empty but doesn't match.
	"""
	if value is None:
		return None
	value = str(value).strip()
	if not value:
		return None
	if not pattern.match(value):
		raise ValueError(f"Invalid {label}: {value!r}")
	return value


def validate_int(value, low: int, high: int, label: str):
	"""
	Validate an integer is within an expected range.
	Returns None if value is None.
	Raises ValueError if out of range or not castable.
	"""
	if value is None:
		return None
	try:
		v = int(value)
	except (TypeError, ValueError):
		raise ValueError(f"Invalid {label}: {value!r} — expected integer")
	if not (low <= v <= high):
		raise ValueError(f"{label} out of range [{low}, {high}]: {v}")
	return v


def safe_quote(value: str) -> str:
	"""
	Escape a validated string for SQL single-quote context.
	This is a secondary defense — primary defense is validate() above.
	Never pass unvalidated user input directly to SQL.
	"""
	return str(value).replace("'", "''")


# ── Query execution ───────────────────────────────────────────────────────

def pg_query(sql: str, connection_name: str) -> pd.DataFrame:
	"""
	Execute a SQL query against a named Dataiku Postgres connection.
	Returns a DataFrame. Returns empty DataFrame on error.

	Parameters
	----------
	sql             : The validated, parameterized SQL string.
	connection_name : The Dataiku connection name (e.g. "PGSQL").
	"""
	try:
		logger.debug("SQL [%s]: %s", connection_name, sql[:300])
		dataiku = importlib.import_module("dataiku")
		executor = dataiku.SQLExecutor2(connection=connection_name)
		return executor.query_to_df(sql)
	except ImportError:
		# Running outside DSS — try the remote path
		return _pg_query_remote(sql, connection_name)
	except Exception as e:
		logger.error("Postgres query error: %s\n%s", e, traceback.format_exc())
		return pd.DataFrame()


def _pg_query_remote(sql: str, connection_name: str) -> pd.DataFrame:
	"""
	Execute SQL via Dataiku's REST API when running outside DSS.
	Uses the same dataikuapi client as llm_client.py.
	"""
	try:
		from core.llm_client import _get_project
		project = _get_project()

		# Remote SQL is exposed on the project's client, not on DSSProject itself.
		query = project.client.sql_query(sql, connection=connection_name)
		schema = query.get_schema() or {}
		columns = schema.get("columns", []) if isinstance(schema, dict) else schema
		col_names = [c.get("name") for c in columns if c.get("name")]
		rows = list(query.iter_rows())
		query.verify()

		if not rows:
			return pd.DataFrame(columns=col_names)
		if col_names:
			return pd.DataFrame(rows, columns=col_names)
		return pd.DataFrame(rows)
	except Exception as e:
		logger.error("Remote Postgres query error: %s\n%s", e, traceback.format_exc())
		return pd.DataFrame()


# ── Convenience builder ───────────────────────────────────────────────────

def build_where_clause(conditions: list) -> str:
	"""
	Join a list of condition strings into a WHERE clause.
	Returns '1=1' if the list is empty (safe no-op).

	Usage:
		conditions = []
		if series_id:
			conditions.append(f'"Ser_ID" = \\'{safe_quote(series_id)}\\'')
		where = build_where_clause(conditions)
	"""
	return " AND ".join(conditions) if conditions else "1=1"