from dash import Dash, html, dcc, Input, Output, State
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
from datetime import date
import json
import os
import sys
from bot_core import routing as routing_module
from bot_core import postgres_handlers as pg_handlers_module
from bot_core import reports as reports_module
from bot_core import ui as ui_module
from bot_core import assistant_features as assistant_features_module
from bot_core import llm_tools

_THIS_DIR = os.path.dirname(__file__)
_LIB_DIRS = [
	os.path.join(_THIS_DIR, "Libraries"),
	os.path.join(os.path.dirname(_THIS_DIR), "Libraries"),
]
for _lib_dir in _LIB_DIRS:
	if os.path.isdir(_lib_dir) and _lib_dir not in sys.path:
		sys.path.insert(0, _lib_dir)

try:
	from bot_shared_documents import extract_text as shared_extract_text
	from bot_shared_logging import setup_logger
except Exception:
	shared_extract_text = None
	setup_logger = None

try:
	import dataiku
except Exception:
	dataiku = None

logger = (
	setup_logger("mcal_bot", "mcal_bot.log", os.path.dirname(_THIS_DIR))
	if setup_logger
	else __import__("logging").getLogger("mcal_bot")
)

# Shared library imports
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
except Exception as e:
	print(f"Shared library warning: {e}")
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


app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
server = app.server


# Bot-specific dark theme colors
DARK_BG = "#0F1117"
PANEL_BG = "#1A1D27"
INPUT_BG = "#22263A"
BORDER_COL = "#2E3354"
BOT_NAME = "MCal AI Assistant"

LOCAL_MODE = dataiku is None
LOCAL_MODE_NOTE = (
	"Running locally via Dataiku API. All features are available."
	if not (dataiku is None)
	else "Connected to Dataiku remotely via API key. Full functionality enabled."
)


# Load existing data from shared library
try:
	df_series, df_roll, column_maps = load_data()
	DATA_READY = True
	ser_schema = df_series.dtypes.reset_index()
	ser_schema.columns = ["Column", "Type"]
except Exception as e:
	print(f"Data load warning: {e}")
	df_series = pd.DataFrame()
	df_roll = pd.DataFrame()
	column_maps = {
		"cq_to_ser_count": {},
		"cq_to_ser_length": {},
		"cq_to_ser_kgs": {},
		"all_cq_codes": [],
		"cq_to_roll_count": {},
		"cq_to_roll_length": {},
		"cq_to_roll_kgs": {},
	}
	DATA_READY = False
	ser_schema = pd.DataFrame(columns=["Column", "Type"])


# App links for redirects
FAULT_VIEWER_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_FAULT_PRINTER_VIEWER/EWis0nL/"
CQ_REPORT_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_CQ_SERIES_REPORT/3VVQD2R/"


# Postgres query utilities
PG_CONNECTION_NAME = "PGSQL"


_DEFAULT_MODEL = "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs"
_PURPOSE_TO_MODEL = {
	"doc_selection": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"doc_download_selection": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"memory_action_parse": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"extract_params": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"extract_pg_params": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4o-dzs",
	"router": "azureopenai:CDL-OPENAI-D2-GBL:gpt-4.1-mini-dzs",
	"general": _DEFAULT_MODEL,
}


def _get_llm(model_id=None):
	"""Return a Dataiku LLM handle — works both inside DSS and locally via API key."""
	return llm_tools.get_llm(dataiku, model_id or _DEFAULT_MODEL)


def _llm_complete(prompt, purpose="general"):
	return llm_tools.complete(
		prompt,
		purpose,
		_PURPOSE_TO_MODEL,
		_DEFAULT_MODEL,
		_get_llm,
		logger,
	)


def _build_system_context():
	return (
		f"You are {BOT_NAME}, an AI production assistant for the Metallic Calender "
		"at Michelin US2.\n\n"
	)


def _get_data():
	return df_series, df_roll, column_maps


_safe_quote = routing_module._safe_quote


def _pg_query(sql, params=None):
	"""Execute a SQL query against the Postgres connection and return a DataFrame."""
	try:
		if dataiku is not None:
			executor = dataiku.SQLExecutor2(connection=PG_CONNECTION_NAME)
			if params:
				sql = sql.format(**params)
			return executor.query_to_df(sql)
		else:
			from dataiku_remote import pg_query
			if params:
				sql = sql.format(**params)
			return pg_query(sql)
	except Exception as e:
		print(f"Postgres query error: {e}")
		return pd.DataFrame()


def _extract_uploaded_text(filename, file_bytes, pd_module):
	if shared_extract_text is None:
		return ""

	class _Logger:
		def error(self, *args, **kwargs):
			_ = (args, kwargs)
		def warning(self, *args, **kwargs):
			_ = (args, kwargs)

	return shared_extract_text(filename, file_bytes, _Logger(), pd_module)


# Postgres table names (schema-qualified)
TBL_SHIFT_CALENDAR  = 'iku_sch."PK_CQ_SERIES_REPORT_pk_creel_change_shift_calender_12hr_postgre"'
TBL_BMA_WORKORDERS  = 'iku_sch."PK_CQ_SERIES_REPORT_pk_bma_final_postgres"'
TBL_LEVEL2_MESSAGES = 'iku_sch."PK_FAULT_PRINTER_VIEWER_pk_fault_messages_prepared"'
TBL_CQ20_DETAIL     = 'iku_sch."PK_CQ20_ANALYSIS_fault_printer_cq20_cleaned"'
TBL_RUBBER_PALLETS  = 'iku_sch."PK_CQ20_ANALYSIS_series_rub_pal_info_prepared"'
TBL_DOWNTIME_EVENTS = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_downtime_prepared"'
TBL_DT_SHIFT        = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_dt_shift_prepared"'
TBL_WGD_SCRAP       = 'iku_sch."PK_CQ_SERIES_REPORT_mcal_wgd_scrap"'

DT_CODE_CONTEXT = """
DT code context:
D11=Mechanical, D21=Electrical, D22=Automation, Y10=Parts Not Available.
ProdDTMin is production/operator downtime; MtnDTMin is unscheduled maintenance;
SchedDTMin is planned downtime; QCMin is quality-change downtime.
"""

MACHINE_CODE_CONTEXT = """
MACHINE CODE REFERENCE:
ZPMC01=Creel 1, ZPMC02=Creel 2, ZPMC03=Manipulators, ZPMC04=Prep Tables 1&2,
ZPMC05=Splice Press, ZPMC06=Calender/Camera System, ZPMC07=MeasureX,
ZPMC08=Brushing Unit, ZPMC09=Overtension Unit, ZPMC10=Cooling Unit,
ZPMC11=Compensator, ZPMC12=Pull Group, ZPMC13=Wind-Up, ZPMC17=Scrap Machine,
ZPMC18=CTNC Machine, ZPMCLAB=Lab, ZPME14=Extruder 1, ZPME15=Extruder 2,
ZPME16=Mill, ZPMCGE=General Equipment.
"""

SCRAP_CONTEXT = """
SCRAP COLUMN REFERENCE:
WgdBOSCableScrapKGs, WgdRubberScrapKgs, WgdCTNCTissueScrapKGs,
WgdCLTissueScrapKGs, WgdEOSCableScrapKgs, TotalScrapKGs, Scrap_Sq_Meters.
Records are per shift; aggregate totals for multi-shift series.
"""


def route_question(user_input, memory):
	"""Classify a user question into one of nine buckets."""

	router_prompt = """You are a routing classifier for a manufacturing data chatbot.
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

CUSTOM_CHART - The user wants a chart or visualization that is NOT in the standard
report list above and is NOT about the Postgres datasets (shift calendar, maintenance,
Level 2 messages, CQ20 detail, or rubber pallets).
Examples: scatter plots, heatmaps, pie charts, custom axis combinations.
Also use CUSTOM_CHART when the user wants to modify a previous chart.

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

MAINTENANCE_LOOKUP - The user is asking about maintenance work orders, breakdowns,
repairs, or interventions from the BMA system. This includes:
- "Were there any breakdowns last Tuesday?"
- "What maintenance was done during series 467-25?"
- "Show me all D-type work orders this month"
- "Any maintenance on ZPMC06 in March?"
- "Could maintenance have affected series 468-25?"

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

Return ONLY one of: STANDARD_REPORT, CUSTOM_CHART, DATA_LOOKUP, SHIFT_LOOKUP, MAINTENANCE_LOOKUP, FAULT_LOOKUP, CQ20_DETAIL, RUBBER_LOOKUP, CLARIFY"""

	history_lines = []
	for msg in (memory or []):
		role = "User" if msg["role"] == "user" else "Assistant"
		history_lines.append(f"{role}: {msg['content']}")
	history_str = "\n".join(history_lines) if history_lines else "(no prior conversation)"

	prompt = router_prompt.format(history=history_str, question=user_input)

	try:
		llm = _get_llm()

		completion = llm.new_completion()
		completion.with_message(prompt)
		response = completion.execute()
		result = response.text.strip().upper()

		valid_buckets = {
			"STANDARD_REPORT",
			"CUSTOM_CHART",
			"DATA_LOOKUP",
			"CLARIFY",
			"SHIFT_LOOKUP",
			"MAINTENANCE_LOOKUP",
			"FAULT_LOOKUP",
			"CQ20_DETAIL",
			"RUBBER_LOOKUP",
		}
		if result not in valid_buckets:
			return "CLARIFY"
		return result

	except Exception:
		return "CLARIFY"


def extract_params(user_input, memory):
	"""Extract structured parameters from a STANDARD_REPORT question."""

	today_str = date.today().strftime("%B %d, %Y")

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
	"series_id": series ID string if mentioned (e.g., "1234-25") or null
}}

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

	today = date.today()
	current_year = today.year
	current_month = today.month
	last_month = 12 if current_month == 1 else current_month - 1
	last_month_year = current_year - 1 if current_month == 1 else current_year

	history_lines = []
	for msg in (memory or []):
		role = "User" if msg["role"] == "user" else "Assistant"
		history_lines.append(f"{role}: {msg['content']}")
	history_str = "\n".join(history_lines) if history_lines else "(no prior conversation)"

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
		llm = _get_llm()

		completion = llm.new_completion()
		completion.with_message(prompt)
		response = completion.execute()
		raw = response.text.strip()
		raw = raw.replace("```json", "").replace("```", "").strip()
		params = json.loads(raw)

		valid_reports = {"cq_focus", "aggregate", "multi_cq", "totalized", "series"}
		if params.get("report_type") not in valid_reports:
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
		params["series_id"] = params.get("series_id", None)
		return params

	except (json.JSONDecodeError, Exception):
		return None


def extract_pg_params(user_input, memory):
	"""Extract structured parameters for Postgres dataset queries."""

	today_str = date.today().strftime("%B %d, %Y")
	today = date.today()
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
	"is_broad_query": true if the query covers a large scope (whole year, all data, no series/date filter) - false otherwise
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

RULES FOR is_broad_query:
- true: "show me all messages this year", "all breakdowns", "every CQ20", no scope given
- false: question includes a series_id, a specific roll, a specific date, or a narrow window (single week/month)

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}

Return ONLY the JSON object."""

	history_lines = []
	for msg in (memory or []):
		role = "User" if msg["role"] == "user" else "Assistant"
		history_lines.append(f"{role}: {msg['content']}")
	history_str = "\n".join(history_lines) if history_lines else "(no prior conversation)"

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
		llm = _get_llm()

		completion = llm.new_completion()
		completion.with_message(prompt)
		response = completion.execute()
		raw = response.text.strip().replace("```json", "").replace("```", "").strip()
		params = json.loads(raw)
		return params

	except (json.JSONDecodeError, Exception):
		return None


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
		conditions.append(f'"OriginalDate" >= \'{d_start}\'')
	if d_end:
		conditions.append(f'"OriginalDate" <= \'{d_end}\'')
	if crew:
		conditions.append(f'"CrewNumber" = {crew}')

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
		llm = _get_llm()

		explain_prompt = (
			"You are a helpful scheduling assistant for the Metallic Calender at Michelin US2.\n"
			"The plant runs 12-hour shifts: Day (07:30-19:30) and Night (19:30-07:30).\n"
			"Crews rotate: 1, 2, 3, 4.\n\n"
			f"The user asked: {user_input}\n\n"
			f"Here is the schedule data:\n{result_str}\n\n"
			"Summarize this clearly for the user. Use a clean format - group by date if "
			"showing multiple days. If the user asked about a single crew, highlight their "
			"shifts and days off. Keep it concise."
		)

		completion = llm.new_completion()
		completion.with_message(explain_prompt)
		response = completion.execute()
		return None, response.text

	except Exception as e:
		return None, f"Schedule found but error formatting response: {e}"


def dispatch_maintenance_lookup(params, user_input, memory):
	"""Query BMA work orders and return a text answer + optional context."""

	series_id = params.get("series_id")
	d_start = params.get("date_start")
	d_end = params.get("date_end")
	keyword = params.get("keyword")
	location = params.get("location")
	wo_type = params.get("wo_type")

	if series_id and not d_start:
		ser_data = df_series[df_series["Ser_ID"].str.strip() == series_id.strip()]
		if not ser_data.empty:
			row = ser_data.iloc[0]
			if "DateMfg" in row.index and pd.notna(row["DateMfg"]):
				ser_date = pd.to_datetime(row["DateMfg"])
				d_start = ser_date.strftime("%Y-%m-%d")
				d_end = ser_date.strftime("%Y-%m-%d")

	conditions = []
	if d_start:
		conditions.append(f'"STARTDATE" >= \'{d_start}\'')
	if d_end:
		conditions.append(f'"ENDDATE" <= \'{d_end}\'')
	if location:
		conditions.append(f'"LOCATION" = \'{location.upper()}\'')
	if wo_type:
		conditions.append(f'"WOTYPE" = \'{wo_type.upper()}\'')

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

	if keyword and not result_df.empty:
		mask = result_df["DESCRIPTION"].str.contains(keyword, case=False, na=False) | result_df[
			"REMARKDESC_LONGDESCRIPTION"
		].str.contains(keyword, case=False, na=False)
		result_df = result_df[mask]

	if result_df.empty:
		scope = f"series {series_id}" if series_id else f"{d_start} to {d_end}" if d_start else "the specified filters"
		return None, f"No maintenance work orders found for {scope}."

	result_str = result_df.to_string(index=False, max_colwidth=80)

	try:
		llm = _get_llm()

		explain_prompt = (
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

		completion = llm.new_completion()
		completion.with_message(explain_prompt)
		response = completion.execute()
		return None, response.text

	except Exception as e:
		return None, f"Work orders found but error formatting response: {e}"


def dispatch_fault_lookup(params, user_input, memory):
	"""Query Level 2 messages for a scoped request, or redirect for broad queries."""

	is_broad = params.get("is_broad_query", False)

	if is_broad:
		return None, (
			"That is a broad query that could return a lot of data and slow things down. "
			f"For deeper analysis, use the Fault Printer Viewer app: {FAULT_VIEWER_URL}\n\n"
			"If you narrow it to a specific series, roll, or date, I can pull messages here."
		)

	series_id = params.get("series_id")
	roll_num = params.get("roll_num")
	d_start = params.get("date_start")
	d_end = params.get("date_end")
	keyword = params.get("keyword")

	conditions = []
	if series_id:
		conditions.append(f'TRIM("Series_ID") = \'{series_id.strip()}\'')
	if roll_num:
		conditions.append(f'"Roll_Num" = {roll_num}')
	if d_start:
		conditions.append(f'"Date_Time" >= \'{d_start}\'')
	if d_end:
		conditions.append(f'"Date_Time" <= \'{d_end} 23:59:59\'')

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
		if roll_num:
			scope_parts.append(f"roll {roll_num}")
		if keyword:
			scope_parts.append(f"containing '{keyword}'")
		scope = " ".join(scope_parts) or "the specified filters"
		return None, f"No Level 2 messages found for {scope}."

	total_found = len(result_df)
	result_str = result_df.head(50).to_string(index=False, max_colwidth=100)

	try:
		llm = _get_llm()

		explain_prompt = (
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

		completion = llm.new_completion()
		completion.with_message(explain_prompt)
		response = completion.execute()
		return None, response.text

	except Exception as e:
		return None, f"Messages found but error formatting response: {e}"


def dispatch_cq20_detail(params, user_input, memory):
	"""Query CQ20 event-level detail for a specific series/roll."""

	is_broad = params.get("is_broad_query", False)

	if is_broad:
		return None, (
			"That query could pull a very large number of CQ20 events. "
			f"For broader analysis use Fault Printer Viewer ({FAULT_VIEWER_URL}) "
			f"or CQ Series Report ({CQ_REPORT_URL}).\n\n"
			"If you narrow it to a specific series or roll, I can show the events here."
		)

	series_id = params.get("series_id")
	roll_num = params.get("roll_num")
	cq20_type = params.get("cq20_type")
	d_start = params.get("date_start")
	d_end = params.get("date_end")

	conditions = []
	if series_id:
		conditions.append(f'TRIM("Ser_ID") = \'{series_id.strip()}\'')
	if roll_num:
		conditions.append(f'"Roll_Num" = {roll_num}')
	if cq20_type:
		conditions.append(f'"CQ20_Type" = {cq20_type}')
	if d_start:
		conditions.append(f'"Timestamp" >= \'{d_start}\'')
	if d_end:
		conditions.append(f'"Timestamp" <= \'{d_end} 23:59:59\'')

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
		llm = _get_llm()

		explain_prompt = (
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

		completion = llm.new_completion()
		completion.with_message(explain_prompt)
		response = completion.execute()
		return None, response.text + caveat

	except Exception as e:
		return None, f"CQ20 events found but error formatting response: {e}"


def dispatch_rubber_lookup(params, user_input, memory):
	"""Query rubber pallet consumption info."""

	series_id = params.get("series_id")
	d_start = params.get("date_start")
	d_end = params.get("date_end")
	quality = params.get("rubber_quality")
	group_num = params.get("group_num")

	conditions = []
	if series_id:
		conditions.append(f'TRIM("Ser_ID") = \'{series_id.strip()}\'')
	if quality:
		conditions.append(f'"Rub_Quality_Scanned" = \'{quality}\'')
	if group_num:
		conditions.append(f'"Group_Num" = {group_num}')
	if d_start:
		conditions.append(f'"Rub_Fabr_Date" >= \'{d_start}\'')
	if d_end:
		conditions.append(f'"Rub_Fabr_Date" <= \'{d_end} 23:59:59\'')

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
		llm = _get_llm()

		explain_prompt = (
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

		completion = llm.new_completion()
		completion.with_message(explain_prompt)
		response = completion.execute()
		return None, response.text

	except Exception as e:
		return None, f"Rubber data found but error formatting response: {e}"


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

		if roll_count_col and roll_count_col in filtered_rolls.columns and roll_length_col and roll_length_col in filtered_rolls.columns:
			crew_grp = (
				filtered_rolls.groupby("_Crew")
				.agg(Length=(roll_length_col, "sum"), TotalLen=("Roll Length", "sum"))
				.reset_index()
			)
			crew_grp["Pct"] = crew_grp.apply(lambda r: (r["Length"] / r["TotalLen"] * 100) if r["TotalLen"] > 0 else 0, axis=1)
			crew_grp = crew_grp[crew_grp["Pct"] > 0].sort_values("Pct", ascending=False)

			chart_df = pd.DataFrame(
				{
					"CQ": [f"Crew {int(c)}" for c in crew_grp["_Crew"]],
					"Pct_Length": crew_grp["Pct"].round(3).values,
					"Raw_Length": crew_grp["Length"].values,
				}
			)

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

	if report_type == "aggregate":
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

		crew_label = f"Crew {', '.join(str(c) for c in crews)}" if crews else ""
		fam_label = f"Family {', '.join(families)}" if families else ""
		title_parts = [p for p in [crew_label, fam_label] if p]
		title = " + ".join(title_parts) if title_parts else "All Production"

		fig = _build_bar_chart(
			pd.DataFrame(length_rows),
			title=f"CQ Defect Length - {title}",
			subtitle=f"{period}  |  Total Length: {int(total_length):,} m",
			y_label="% of Total Length",
		)
		avg_d = float(filtered["DRollPercent"].mean())
		d_icon = "OK" if avg_d > 95 else "WARN"
		top_cqs = ", ".join(r["CQ"] for r in length_rows[:3])
		summary = (
			f"{title} - {period}  |  {total_series} series  |  {int(total_length):,} m\n\n"
			f"- Avg D Roll %: {avg_d:.1f}% {d_icon}\n\n"
			f"- Top CQ defects: {top_cqs}"
		)
		return fig, summary

	if report_type == "totalized":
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

		fig = _build_bar_chart(
			pd.DataFrame(length_rows),
			title="CQ Defect Length as % of Total Production Length",
			subtitle=f"{period}  |  {total_series} series  |  {int(total_length):,} m",
			y_label="% of Total Length",
		)
		avg_d = float(filtered["DRollPercent"].mean())
		avg_cq20 = float(filtered["TotCQ20SerLenPerc"].mean()) if "TotCQ20SerLenPerc" in filtered.columns else 0
		d_icon = "OK" if avg_d > 95 else "WARN"
		cq20_icon = "OK" if avg_cq20 <= OVERALL_CQ20_TARGET else "WARN"
		summary = (
			f"Period Overview - {period}  |  {total_series} series  |  {int(total_length):,} m\n\n"
			f"- Avg D Roll %: {avg_d:.1f}% {d_icon}\n\n"
			f"- Avg CQ20 %: {avg_cq20:.3f}% vs target {OVERALL_CQ20_TARGET:.2f}% {cq20_icon}"
		)
		return fig, summary

	return None, "Could not determine the right report for this question."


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

# Rebind extracted domain logic so callbacks use module implementations.
route_question = lambda user_input, memory: routing_module.route_question(
	user_input, memory, _build_system_context, _llm_complete, logger
)
extract_params = lambda user_input, memory: routing_module.extract_params(
	user_input, memory, _llm_complete, logger
)
extract_pg_params = lambda user_input, memory: routing_module.extract_pg_params(
	user_input, memory, _llm_complete, logger
)
dispatch_shift_lookup = lambda params, user_input, memory: pg_handlers_module.dispatch_shift_lookup(
	params,
	user_input,
	memory,
	TBL_SHIFT_CALENDAR=TBL_SHIFT_CALENDAR,
	build_system_context=_build_system_context,
	llm_complete=_llm_complete,
	pg_query=_pg_query,
	safe_quote=_safe_quote,
	logger=logger,
)
dispatch_maintenance_lookup = lambda params, user_input, memory: pg_handlers_module.dispatch_maintenance_lookup(
	params,
	user_input,
	memory,
	TBL_BMA_WORKORDERS=TBL_BMA_WORKORDERS,
	build_system_context=_build_system_context,
	get_data=_get_data,
	llm_complete=_llm_complete,
	pg_query=_pg_query,
	safe_quote=_safe_quote,
	logger=logger,
)
dispatch_fault_lookup = lambda params, user_input, memory: pg_handlers_module.dispatch_fault_lookup(
	params,
	user_input,
	memory,
	FAULT_VIEWER_URL=FAULT_VIEWER_URL,
	TBL_LEVEL2_MESSAGES=TBL_LEVEL2_MESSAGES,
	build_system_context=_build_system_context,
	llm_complete=_llm_complete,
	pg_query=_pg_query,
	safe_quote=_safe_quote,
	logger=logger,
)
dispatch_cq20_detail = lambda params, user_input, memory: pg_handlers_module.dispatch_cq20_detail(
	params,
	user_input,
	memory,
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
dispatch_rubber_lookup = lambda params, user_input, memory: pg_handlers_module.dispatch_rubber_lookup(
	params,
	user_input,
	memory,
	TBL_RUBBER_PALLETS=TBL_RUBBER_PALLETS,
	build_system_context=_build_system_context,
	llm_complete=_llm_complete,
	pg_query=_pg_query,
	safe_quote=_safe_quote,
	logger=logger,
)
dispatch_downtime_lookup = lambda params, user_input, memory: pg_handlers_module.dispatch_downtime_lookup(
	params,
	user_input,
	memory,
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
dispatch_shift_summary = lambda params, user_input, memory: pg_handlers_module.dispatch_shift_summary(
	params,
	user_input,
	memory,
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
dispatch_scrap_lookup = lambda params, user_input, memory: pg_handlers_module.dispatch_scrap_lookup(
	params,
	user_input,
	memory,
	SCRAP_CONTEXT=SCRAP_CONTEXT,
	TBL_WGD_SCRAP=TBL_WGD_SCRAP,
	build_system_context=_build_system_context,
	llm_complete=_llm_complete,
	pg_query=_pg_query,
	safe_quote=_safe_quote,
	logger=logger,
)
dispatch_doc_lookup = lambda user_input, memory: assistant_features_module.dispatch_doc_lookup(
	user_input,
	memory,
	_get_llm,
)
dispatch_doc_download = lambda user_input, memory: assistant_features_module.dispatch_doc_download(
	user_input,
	memory,
	_get_llm,
)
dispatch_memory_write = lambda user_input, memory: assistant_features_module.dispatch_memory_write(
	user_input,
	memory,
	_get_llm,
)
dispatch_export_request = lambda user_input, memory, chart_code=None: assistant_features_module.dispatch_export_request(
	user_input,
	memory,
	chart_code,
)
generate_export_download = lambda pending: assistant_features_module.generate_export_download(
	pending,
)
resolve_pending_doc_download = lambda user_input, pending: assistant_features_module.resolve_pending_doc_download(
	user_input,
	pending,
)
process_uploaded_document = lambda filename, contents, description: assistant_features_module.process_uploaded_document(
	filename,
	contents,
	description,
	_extract_uploaded_text,
	pd,
)
dispatch_standard = lambda params, df_series, df_roll, column_maps: reports_module.dispatch_standard(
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

thinking_bubble = ui_module.build_thinking_bubble(html, INPUT_BG, GRAY, BORDER_COL)

app.layout = ui_module.build_layout(
	html,
	dcc,
	DARK_BG,
	NAVY,
	YELLOW,
	WHITE,
	GRAY,
	PANEL_BG,
	BORDER_COL,
	LOCAL_MODE,
	CQ_REPORT_URL,
	BOT_NAME,
)

ui_module.register_callbacks(
	app,
	html,
	dcc,
	Input,
	Output,
	State,
	date,
	pd,
	px,
	route_question,
	extract_params,
	extract_pg_params,
	dispatch_standard,
	dispatch_shift_lookup,
	dispatch_maintenance_lookup,
	dispatch_fault_lookup,
	dispatch_cq20_detail,
	dispatch_rubber_lookup,
	dispatch_shift_summary,
	dispatch_downtime_lookup,
	dispatch_scrap_lookup,
	dispatch_doc_lookup,
	dispatch_doc_download,
	dispatch_memory_write,
	dispatch_export_request,
	generate_export_download,
	resolve_pending_doc_download,
	process_uploaded_document,
	_get_llm,
	df_series,
	df_roll,
	column_maps,
	ser_schema,
	CQ_DEFINITIONS,
	CREW_DATA_NOTE,
	thinking_bubble,
	NAVY,
	YELLOW,
	WHITE,
	GRAY,
	INPUT_BG,
	BORDER_COL,
)


if __name__ == "__main__":
	app.run(debug=True, host="127.0.0.1", port=8050)
