"""
mcal/dispatchers/rubber_lookup.py
===================================
Handles RUBBER_LOOKUP bucket — rubber pallet traceability.
"""

import logging

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import TBL_RUBBER_PALLETS, PG_CONNECTION
from mcal.bot_context import build_system_context

logger = logging.getLogger("app.mcal.dispatchers.rubber_lookup")


def dispatch_rubber_lookup(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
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
            conditions.append(f'TRIM("Ser_ID") = \'{safe_quote(series_ids[0])}\'')
        else:
            placeholders = ", ".join(f"'{safe_quote(s)}'" for s in series_ids)
            conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
    if quality:
        conditions.append(f'"Rub_Quality_Scanned" = \'{safe_quote(quality)}\'')
    if group_num is not None:
        conditions.append(f'"Group_Num" = {int(group_num)}')
    if d_start:
        conditions.append(f'"Rub_Fabr_Date" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"Rub_Fabr_Date" <= \'{safe_quote(d_end)} 23:59:59\'')

    if not conditions:
        return None, (
            "I need at least a series ID, rubber quality code, group number, "
            "or date range to look up rubber pallet info."
        )

    sql = f"""
        SELECT "Ser_ID", "Rub_Fabr_Date", "Rub_Quality_Scanned",
               "Group_Num", "Pallet_Num"
        FROM {TBL_RUBBER_PALLETS}
        WHERE {build_where_clause(conditions)}
        ORDER BY "Ser_ID", "Rub_Fabr_Date"
        LIMIT 300
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if result_df.empty:
        return None, f"No rubber pallet records found for {series_id or 'the specified filters'}."

    total_found     = len(result_df)
    unique_pallets  = result_df["Pallet_Num"].nunique()
    quality_counts  = result_df["Rub_Quality_Scanned"].value_counts().to_dict()
    group_counts    = result_df["Group_Num"].value_counts().to_dict()
    result_str      = result_df.head(60).to_string(index=False)

    prompt = (
        build_system_context() +
        "You are a rubber traceability assistant for the Metallic Calender.\n"
        "Rub_Quality_Scanned = rubber recipe code.\n"
        "Group_Num = rubber production line that made the pallet.\n"
        "Pallet_Num = unique pallet identifier.\n"
        "Rub_Fabr_Date = date the rubber pallet was manufactured.\n\n"
        f"The user asked: {user_input}\n\n"
        f"Records: {total_found} ({unique_pallets} unique pallets)\n"
        f"By quality: {quality_counts}\n"
        f"By group: {group_counts}\n\n"
        f"Data (first 60 rows):\n{result_str}\n\n"
        "Summarize rubber consumption with quality and group breakdowns. "
        "Keep it concise."
    )

    try:
        return None, llm_complete(prompt, purpose="rubber_summary")
    except Exception as e:
        logger.error("Rubber summary LLM failed: %s", e)
        return None, f"Rubber data found ({total_found} rows) but error formatting response."