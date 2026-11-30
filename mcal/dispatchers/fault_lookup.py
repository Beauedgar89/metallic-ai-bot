"""
mcal/dispatchers/fault_lookup.py
==================================
Handles FAULT_LOOKUP bucket — Level 2 fault printer messages.
"""

import logging

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import TBL_LEVEL2_MESSAGES, PG_CONNECTION, FAULT_VIEWER_URL
from mcal.bot_context import build_system_context

logger = logging.getLogger("app.mcal.dispatchers.fault_lookup")


def dispatch_fault_lookup(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
    if params.get("is_broad_query", False):
        return None, (
            "That is a broad query that could return a lot of data. "
            f"For deeper analysis, use the Fault Printer Viewer: {FAULT_VIEWER_URL}\n\n"
            "If you narrow it to a specific series, roll, or date, "
            "I can pull messages here."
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
            conditions.append(f'TRIM("Series_ID") = \'{safe_quote(series_ids[0])}\'')
        else:
            placeholders = ", ".join(f"'{safe_quote(s)}'" for s in series_ids)
            conditions.append(f'TRIM("Series_ID") IN ({placeholders})')
    if roll_num is not None:
        conditions.append(f'"Roll_Num" = {int(roll_num)}')
    if d_start:
        conditions.append(f'"Date_Time" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"Date_Time" <= \'{safe_quote(d_end)} 23:59:59\'')

    if not conditions:
        return None, (
            "I need at least a series ID, roll number, or date range to look up "
            "Level 2 messages. For example: \"Show me messages for series 467-25\""
        )

    sql = f"""
        SELECT "Date_Time", "Value", "rowType", "Roll_Num", "Series_ID"
        FROM {TBL_LEVEL2_MESSAGES}
        WHERE {build_where_clause(conditions)}
        ORDER BY "Date_Time"
        LIMIT 500
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if keyword and not result_df.empty:
        result_df = result_df[
            result_df["Value"].str.contains(keyword, case=False, na=False)
        ]

    if result_df.empty:
        scope_parts = []
        if series_id:
            scope_parts.append(f"series {series_id}")
        if roll_num is not None:
            scope_parts.append(f"roll {roll_num}")
        if keyword:
            scope_parts.append(f"containing '{keyword}'")
        return None, f"No Level 2 messages found for {' '.join(scope_parts) or 'the specified filters'}."

    total_found = len(result_df)
    result_str  = result_df.head(50).to_string(index=False, max_colwidth=100)

    prompt = (
        build_system_context() +
        "You are a production analysis assistant for the Metallic Calender.\n"
        "You are reviewing Level 2 fault printer messages from the production line.\n"
        "These messages include CQ defect detections, speed changes, meterage resets, "
        "end-of-roll markers (EOR), and end-of-series markers (SER).\n\n"
        f"The user asked: {user_input}\n\n"
        f"Messages found: {total_found} total (showing first 50):\n{result_str}\n\n"
        "Summarize the key events. Group related messages. "
        "If the user asked about a specific topic, focus on those. Keep it concise."
    )

    try:
        return None, llm_complete(prompt, purpose="fault_summary")
    except Exception as e:
        logger.error("Fault summary LLM failed: %s", e)
        return None, f"Messages found ({total_found} rows) but error formatting response."