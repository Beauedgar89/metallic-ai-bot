"""
mcal/prompts/extractor_prompts.py
===================================
Parameter extraction prompts for STANDARD_REPORT and Postgres queries.
"""

EXTRACT_PARAMS_PROMPT = """You are a parameter extractor for a manufacturing data chatbot.
Given a user question about CQ production data, extract structured parameters.

Today is {today}.

Return ONLY valid JSON with these fields — no explanation, no markdown, no backticks:
{{
		"report_type": one of "cq_focus", "aggregate", "multi_cq", "totalized", "series",
		"cq_codes": list of CQ codes mentioned (e.g., ["CQ20"], ["CQ10", "CQ24"]),
		"years": list of year integers (e.g., [2025]),
		"months": list of month integers 1-12 (e.g., [3] for March),
		"crews": list of crew integers 1-4 (e.g., [2]),
		"families": list of family code strings (e.g., ["1055", "1060"]),
		"series_id": series ID string if mentioned (e.g., "1234-25") or null,
		"series_ids": list of series ID strings if multiple referenced or []
}}

RULES FOR report_type:
- "series"    → user asks about a specific series by ID
- "cq_focus"  → user asks about a SINGLE CQ code
- "multi_cq"  → user asks to COMPARE two or more CQ codes
- "aggregate" → crew or family performance WITHOUT a specific CQ code
- "totalized" → overview or summary of a period

RULES FOR cq_codes:
- Always use format "CQxx" (e.g., "CQ20", "CQ7")
- The ONLY code with a "Total_" version is CQ20: use "Total_CQ20" when user
	says "CQ20" without specifying manual vs Cognex
- For all other codes use as-is — there is no Total_CQ7, Total_CQ10, etc.
- If no specific CQ code mentioned, return []

RULES FOR time resolution:
- "this year"  → [{current_year}]
- "last year"  → [{last_year}]
- "this month" → months: [{current_month}], years: [{current_year}]
- "last month" → months: [{last_month}], years: [{last_month_year}]
- "Q1"→[1,2,3], "Q2"→[4,5,6], "Q3"→[7,8,9], "Q4"→[10,11,12]
- "YTD" → months: [1 through {current_month}], years: [{current_year}]
- If no time period mentioned, return empty lists

RULES FOR series_ids:
- If the user says "those series", "those IDs", etc., look at the MOST RECENT
	assistant message and extract all series IDs (pattern: digits-digits).
- If only one series referenced, use series_id (not series_ids).

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}

Return ONLY the JSON object."""


EXTRACT_PG_PARAMS_PROMPT = """You are a parameter extractor for a manufacturing data chatbot.
Extract structured parameters from the user's question about shift schedules,
maintenance work orders, Level 2 fault messages, CQ20 detail, or rubber pallets.

Today is {today}.

Return ONLY valid JSON with these fields — no explanation, no markdown, no backticks:
{{
		"series_id": series ID string if mentioned (e.g., "467-25") or null,
		"series_ids": list of series ID strings if multiple referenced or [],
		"roll_num": roll number integer if mentioned or null,
		"crew_num": crew number integer 1-4 if mentioned or null,
		"date_start": start date "YYYY-MM-DD" if a date/period is mentioned or null,
		"date_end": end date "YYYY-MM-DD" if a date/period is mentioned or null,
		"keyword": search keyword if user wants to filter messages or null,
		"location": machine location code if mentioned (e.g., "ZPMC06") or null,
		"wo_type": work order type — "D" for breakdown, "E" for planned — or null,
		"cq20_type": CQ20 type — 120 for top, 220 for bottom — or null,
		"rubber_quality": rubber quality code if mentioned or null,
		"group_num": rubber group number if mentioned or null,
		"is_broad_query": true if query covers large scope with no series/date filter,
		"dtcode": specific DT code if mentioned (e.g. "D11") or null,
		"shift_type": "M" or "E" if morning or evening shift mentioned or null,
		"downtime_type": "prod", "mtn", "sched", "qc", or null for all types,
		"query_level": "shift" if user asks about creel changes OR crew/shift summaries,
							 OR uses phrases like 'last N shifts', 'recent shifts', 'past few shifts'
							 — otherwise "event",
		"is_ambiguous": true if time reference is genuinely ambiguous
}}

RULES FOR date resolution:
- "today"              → date_start and date_end = "{today_iso}"
- "yesterday"          → the day before today
- "this week"          → Monday through Sunday of current week
- "last week"          → Monday through Sunday of previous week
- "last weekend"       → most recent Saturday and Sunday before today
- "this month"         → first to last day of {current_month}/{current_year}
- "last month"         → first to last day of {last_month}/{last_month_year}
- "last night"         → shift_type: "E", date_start: yesterday
- "this morning"       → shift_type: "M", date_start: today
- "yesterday" no shift → is_ambiguous: true, date_start: yesterday
- "last shift"     → date_start: yesterday, date_end: today
- "last 2 shifts"  → date_start: yesterday, date_end: today (2 shifts = 24 hours)
- "last 3 shifts"  → date_start: 2 days ago, date_end: today
- "last N shifts"  → date_start: ceil(N/2) days ago, date_end: today
	General rule: each shift = 12 hours, so N shifts = N*12 hours, round up to calendar days

RULES FOR SHIFT SUMMARY temporal resolution:
- "last night" or "last E shift"   → shift_type: "E", date_start: yesterday, is_ambiguous: false
- "this morning" or "last M shift" → shift_type: "M", date_start: today, is_ambiguous: false
- "tonight's shift"                → shift_type: "E", date_start: today, is_ambiguous: false
- "yesterday" with no shift        → is_ambiguous: true, date_start: yesterday, shift_type: null
- "last shift" no shift type       → is_ambiguous: true
- specific date + shift type       → use that date and shift_type, is_ambiguous: false
- specific date + no shift type    → is_ambiguous: true, date_start: that date  

RULES FOR series_ids:
- If the user says "those series", "those IDs", etc., look at the MOST RECENT
	assistant message and extract all series IDs into series_ids.
- If only one series referenced, use series_id and leave series_ids as [].
- series_ids takes priority over series_id when multiple IDs are present

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}

Return ONLY the JSON object."""