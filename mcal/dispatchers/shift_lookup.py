"""
mcal/dispatchers/shift_lookup.py
==================================
Handles SHIFT_LOOKUP bucket — crew scheduling queries.
"""

import logging

from core.llm_client import llm_complete
from core.sql_utils import pg_query, validate, validate_int, safe_quote, build_where_clause
from mcal.config import TBL_SHIFT_CALENDAR, PG_CONNECTION
from mcal.bot_context import build_system_context

logger = logging.getLogger("app.mcal.dispatchers.shift_lookup")


def dispatch_shift_lookup(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
    crew    = params.get("crew_num")
    d_start = params.get("date_start")
    d_end   = params.get("date_end")

    if not d_start and not d_end and not crew:
        return None, (
            "I need at least a date, date range, or crew number to look up "
            "the schedule. For example: \"Who's working this Saturday?\" or "
            "\"When does Crew 3 work next week?\""
        )

    conditions = []
    if d_start:
        conditions.append(f'"OriginalDate" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"OriginalDate" <= \'{safe_quote(d_end)}\'')
    if crew:
        conditions.append(f'"CrewNumber" = {int(crew)}')

    sql = f"""
        SELECT "OriginalDate", "ShiftType", "ShiftStart", "ShiftEnd",
               "CrewNumber", "WeekNumber"
        FROM {TBL_SHIFT_CALENDAR}
        WHERE {build_where_clause(conditions)}
        ORDER BY "OriginalDate", "ShiftStart"
        LIMIT 200
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if result_df.empty:
        return None, "No shift schedule data found for that date/crew combination."

    result_str = result_df.to_string(index=False)

    prompt = (
        build_system_context() +
        "You are a scheduling assistant for the Metallic Calender at Michelin US2.\n"
        "The plant runs 12-hour shifts: Day (07:30-19:30) and Night (19:30-07:30).\n"
        "Crews rotate: 1, 2, 3, 4.\n\n"
        f"The user asked: {user_input}\n\n"
        f"Schedule data:\n{result_str}\n\n"
        "Summarize clearly. Group by date if showing multiple days. "
        "If the user asked about a single crew, highlight their shifts and days off. "
        "Keep it concise."
    )

    try:
        return None, llm_complete(prompt, purpose="shift_summary")
    except Exception as e:
        logger.error("Shift lookup LLM failed: %s", e)
        return None, f"Schedule found ({len(result_df)} rows) but error formatting response."