from dash import Dash, html, dcc, Input, Output, State
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
from datetime import date
import json
import os
import sys

try:
	import dataiku
except Exception:
	dataiku = None

LIB_DIR = os.path.join(os.path.dirname(__file__), "Libraries")
if LIB_DIR not in sys.path:
	sys.path.insert(0, LIB_DIR)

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


# App links for redirects
FAULT_VIEWER_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_FAULT_PRINTER_VIEWER/EWis0nL/"
CQ_REPORT_URL = "https://andsidiiikuap02.and.michelin.com/webapps/PK_CQ_SERIES_REPORT/3VVQD2R/"


# Postgres query utilities
PG_CONNECTION_NAME = "PGSQL"


def _get_llm():
	"""Return a Dataiku LLM handle — works both inside DSS and locally via API key."""
	LLM_ID = "azureopenai:CDL-OPENAI-D2-GBL:gpt-5.1-dzs"
	if dataiku is not None:
		client = dataiku.api_client()
		project = client.get_project(dataiku.default_project_key())
	else:
		from dataiku_remote import get_project
		project = get_project()
	return project.get_llm(LLM_ID)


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


# Postgres table names (schema-qualified)
TBL_SHIFT_CALENDAR  = "iku_sch.PK_CQ_SERIES_REPORT_pk_creel_change_shift_calender_12hr_postgre"
TBL_BMA_WORKORDERS  = "iku_sch.PK_CQ_SERIES_REPORT_pk_bma_final_postgres"
TBL_LEVEL2_MESSAGES = "iku_sch.PK_FAULT_PRINTER_VIEWER_pk_fault_messages_prepared"
TBL_CQ20_DETAIL     = "iku_sch.PK_CQ20_ANALYSIS_fault_printer_cq20_cleaned"
TBL_RUBBER_PALLETS  = "iku_sch.PK_CQ20_ANALYSIS_series_rub_pal_info_prepared"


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
								html.Div(
									[
										html.H1(
											"MCal CQ AI Bot",
											style={
												"color": WHITE,
												"margin": "0",
												"fontSize": "20px",
												"fontWeight": "700",
												"letterSpacing": "0.3px",
											},
										),
										html.P(
											("LOCAL TEST MODE | Dataiku disabled" if LOCAL_MODE else "Powered by GPT-5.1 | Metallic Calender US2"),
											style={
												"color": YELLOW,
												"margin": "2px 0 0 0",
												"fontSize": "12px",
												"fontWeight": "500",
											},
										),
									]
								),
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
							("Local test mode loaded. UI is available; Dataiku SQL and LLM actions are disabled." if LOCAL_MODE else "Ask me about CQ production, shift schedules, maintenance, fault messages, CQ20 detail, or rubber pallets."),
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
			],
		),
	],
)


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

	reset_keywords = ["reset", "start over", "new question", "clear", "fresh start"]
	if any(kw in user_input.lower() for kw in reset_keywords):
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

	memory = memory + [{"role": "user", "content": user_input}]
	if len(memory) > 6:
		memory = memory[-6:]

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
	Input("pending-question", "data"),
	State("chat-history", "children"),
	State("chat-memory", "data"),
	State("chart-code-memory", "data"),
	prevent_initial_call=True,
)
def get_llm_response(user_input, chat_history, memory, chart_code):
	if not user_input:
		return chat_history or [], memory or [], chart_code

	chat_history = chat_history or []
	memory = memory or []

	if chat_history and isinstance(chat_history[-1], dict):
		chat_history = chat_history[:-1]

	ai_response = None
	figure = None

	bucket = route_question(user_input, memory)
	print(f"ROUTER -> {bucket} for: {user_input}")

	if bucket == "STANDARD_REPORT":
		params = extract_params(user_input, memory)
		if params is None:
			ai_response = (
				"I understood you want a report, but I could not parse details. "
				"Please include CQ code, crew, family, or time period."
			)
		else:
			figure, ai_response = dispatch_standard(params, df_series, df_roll, column_maps)
			if figure is None and not ai_response:
				ai_response = "I could not generate a chart for that request. Please be more specific."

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

	elif bucket == "CLARIFY":
		ai_response = (
			"I can help with CQ reports, shift schedules, maintenance, Level 2 messages, CQ20 detail, and rubber pallets. "
			"Please include a scope like series ID, crew, date range, or CQ code."
		)

	elif bucket == "DATA_LOOKUP":
		try:
			llm = _get_llm()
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
				"- DateMfg is datetime, use _Year and _Month for filtering\n"
				"- CQ % = sum(CQ_Length) / sum(TotalLength) * 100\n"
				"- Family is categorical; use _Family\n"
				"- For crew-specific questions, use df_roll grouped by _Crew\n"
				f"- Today is {date.today().strftime('%B %d, %Y')}\n\n"
				f"User question: {user_input}\n\n"
				"Write short Python. Store answer in RESULT string. No imports, no print. Return code only."
			)

			completion = llm.new_completion()
			completion.with_message(lookup_prompt)
			code_response = completion.execute()
			generated_code = code_response.text.strip().replace("```python", "").replace("```", "").strip()

			local_vars = {"df_series": df_series, "df_roll": df_roll, "pd": pd}
			exec(generated_code, local_vars)
			result = local_vars.get("RESULT", "No result returned.")

			ai_response = str(result)
		except Exception as e:
			ai_response = f"Error looking up data: {str(e)}"

	elif bucket == "CUSTOM_CHART":
		try:
			llm = _get_llm()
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
				"Use _Year/_Month for time filtering. Use df_roll for crew charts.\n\n"
				f"{chart_context}"
				f"User request: {user_input}\n\n"
				"Write Python with pandas and plotly.express (px). Store figure in FIGURE. No imports, no print."
			)

			completion = llm.new_completion()
			completion.with_message(chart_prompt)
			code_response = completion.execute()
			generated_code = code_response.text.strip().replace("```python", "").replace("```", "").strip()

			local_vars = {"df_series": df_series, "df_roll": df_roll, "pd": pd, "px": px}
			exec(generated_code, local_vars)
			figure = local_vars.get("FIGURE", None)
			chart_code = generated_code
			ai_response = "Chart generated based on your request."
		except Exception as e:
			ai_response = f"Error generating chart: {str(e)}"
			figure = None

	if ai_response is None:
		ai_response = "I was not sure how to handle that. Please rephrase."

	memory = memory + [{"role": "assistant", "content": ai_response}]
	if len(memory) > 6:
		memory = memory[-6:]

	ai_bubble = html.Div(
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
				style={"maxWidth": "75%", "display": "flex", "flexDirection": "column", "gap": "10px"},
				children=[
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
						children=dcc.Markdown(
							ai_response,
							style={"color": WHITE, "margin": "0", "fontSize": "14px", "lineHeight": "1.6"},
						),
					),
					dcc.Graph(
						figure=figure,
						config={"displayModeBar": True, "toImageButtonOptions": {"format": "png", "filename": "mcal_cq_chart"}},
						style={"borderRadius": "12px", "overflow": "hidden"},
					)
					if figure is not None
					else None,
				],
			),
		],
	)

	return chat_history + [ai_bubble], memory, chart_code


if __name__ == "__main__":
	app.run(debug=True, host="127.0.0.1", port=8050)
