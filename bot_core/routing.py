import json
import re
import traceback
from datetime import date

_RE_SERIES_ID = re.compile(r"^\d{1,5}-\d{2,4}$")
_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_LOCATION = re.compile(r"^[A-Z0-9]{3,10}$")
_RE_WO_TYPE = re.compile(r"^[A-Z]{1,3}$")
_RE_KEYWORD = re.compile(r"^[A-Za-z0-9 _\-]{1,50}$")
_RE_RUBBER_QUALITY = re.compile(r"^[A-Za-z0-9X]{4,20}$")
_RE_DTCODE = re.compile(r"^[A-Z]\d{1,2}$")
_RE_SHIFT_TYPE = re.compile(r"^[ME]$")

def _validate(value, pattern, label):
    """Validate a string value against a regex pattern."""
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    if not pattern.match(value):
        raise ValueError(f"Invalid {label}: {value!r}")
    return value


def _validate_int(value, low, high, label):
    """Validate an integer is within an expected range."""
    if value is None:
        return None
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {label}: {value!r} — expected integer")
    if not low <= result <= high:
        raise ValueError(f"{label} out of range [{low}, {high}]: {result}")
    return result


def _safe_quote(value):
    """Escape a string for SQL single-quote context."""
    return str(value).replace("'", "''")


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

def route_question(user_input, memory, build_system_context, llm_complete, logger):
    """Classify a user question into one of nine buckets."""

    router_prompt = build_system_context() + """You are a routing classifier for the Metallic AI Assistant, a manufacturing data chatbot for the Metallic Calender at Michelin US2.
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
  NOTE: requires a SPECIFIC series ID like "show me series 467-25".
  Ranking questions like "worst series" or "which series had the most" → DATA_LOOKUP instead.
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
# add this line:
- "what were crew 2's worst series for CQ20?" → DATA_LOOKUP (ranking/list, not a chart)
- "which series had the highest CQ20 last month?" → DATA_LOOKUP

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
# add these lines:
KEY DISTINCTION: "What series did crew X run?" or "What did crew X produce?" = DATA_LOOKUP.
"When does crew X work?" or "What shift is crew X on?" = SHIFT_LOOKUP.
The word "run" or "series" in a crew question signals DATA_LOOKUP, not SHIFT_LOOKUP.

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
- "Where is part X located?" → DOC_LOOKUP (if a parts list has been uploaded)
- "What is the location of [part name]?" → DOC_LOOKUP
- "Do we have [part] in stock?" → DOC_LOOKUP
- "Look up [part name or number]" → DOC_LOOKUP
- Any inventory, part number, or parts location question → DOC_LOOKUP
NOTE: If the system context shows an uploaded spreadsheet covering parts,
inventory, or locations, ALWAYS route parts questions to DOC_LOOKUP.

MEMORY_WRITE - The user wants to save, recall, or delete something from bot memory,
OR is asking a question that can be answered directly from a saved memory note.
This includes:
- "Remember that CQ20 target for Family 1055 is 0.15%"
- "Save this to memory: ..."
- "What do you have in memory?" or "What do you remember?"
- "Forget what you know about..."
- "Clear all memory"
- "Add a note: ..."
- "Don't forget that..."
- "What is the priority for this weekend?" (if a priority note exists in memory)
- "What did we decide about the speed?"
- "What's the target for this week?"
- "What are our priorities?"
- Any question where the answer is likely a previously saved note rather than live data
KEY DISTINCTION: If the question sounds like it could be answered by a saved note
rather than querying production data or schedules, route to MEMORY_WRITE.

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
        result = llm_complete(prompt, purpose="router").strip().upper()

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

def extract_params(user_input, memory, llm_complete, logger):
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
        raw = llm_complete(prompt, purpose="extract_params")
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

def extract_pg_params(user_input, memory, llm_complete, logger):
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
        raw = llm_complete(prompt, purpose="extract_pg_params")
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
