"""
mcal/dispatchers/cq20_detail.py
=================================
Handles CQ20_DETAIL bucket — event-level CQ20 defect positions.
"""

import logging

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import TBL_CQ20_DETAIL, PG_CONNECTION, FAULT_VIEWER_URL, CQ_REPORT_URL
from mcal.bot_context import build_system_context
from mcal.data_loader import get_data

logger = logging.getLogger("app.mcal.dispatchers.cq20_detail")


def dispatch_cq20_detail(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
    if params.get("is_broad_query", False):
        return None, (
            "That query could pull a very large number of CQ20 events. "
            f"For broader analysis use the Fault Printer Viewer ({FAULT_VIEWER_URL}) "
            f"or CQ Series Report ({CQ_REPORT_URL}).\n\n"
            "Narrow it to a specific series or roll and I can show the events here."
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
            conditions.append(f'TRIM("Ser_ID") = \'{safe_quote(series_ids[0])}\'')
        else:
            placeholders = ", ".join(f"'{safe_quote(s)}'" for s in series_ids)
            conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
    if roll_num is not None:
        conditions.append(f'"Roll_Num" = {int(roll_num)}')
    if cq20_type is not None:
        conditions.append(f'"CQ20_Type" = {int(cq20_type)}')
    if d_start:
        conditions.append(f'"Timestamp" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"Timestamp" <= \'{safe_quote(d_end)} 23:59:59\'')

    if not conditions:
        return None, (
            "I need at least a series ID, roll number, or date range "
            "to look up CQ20 events."
        )

    sql = f"""
        SELECT "Timestamp", "Ser_ID", "Roll_Num", "CQ20_Type", "CQ20_ZONE",
               "Start_Pos", "End_Pos", "Length(M)"
        FROM {TBL_CQ20_DETAIL}
        WHERE {build_where_clause(conditions)}
        ORDER BY "Timestamp"
        LIMIT 500
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if result_df.empty:
        return None, f"No CQ20 events found for {series_id or 'the specified filters'}."

    # Edge-roll caveat
    caveat      = ""
    rolls       = result_df["Roll_Num"].unique()
    has_early   = any(r <= 2 for r in rolls)
    has_late    = False

    if series_id:
        df_series, _, _ = get_data()
        ser_data = df_series[df_series["Ser_ID"].str.strip() == series_id.strip()]
        if not ser_data.empty:
            total_rolls = int(ser_data.iloc[0].get("NumberofRolls", 0) or 0)
            if total_rolls > 0:
                has_late = any(r >= total_rolls - 1 for r in rolls)

    if has_early or has_late:
        affected = []
        if has_early:
            affected.append("first 1-2 rolls")
        if has_late:
            affected.append("last roll")
        caveat = (
            "\n\n⚠️ Note: The " + " and ".join(affected) +
            " of a series can have unreliable CQ20 length data due to blending "
            "with adjacent series. For accurate data on those rolls, refer to "
            f"the Fault Printer Viewer or CQ Series Report."
        )

    total_found  = len(result_df)
    result_str   = result_df.head(50).to_string(index=False)
    type_counts  = result_df["CQ20_Type"].value_counts().to_dict()
    zone_counts  = result_df["CQ20_ZONE"].value_counts().to_dict()

    prompt = (
        build_system_context() +
        "You are a CQ20 defect analysis assistant for the Metallic Calender.\n"
        "CQ20 = missing rubber. Type 120 = top skim, 220 = bottom skim.\n"
        "CQ20_ZONE = cross-direction zone on the tissue.\n"
        "Start_Pos and End_Pos = meterage positions within the series.\n\n"
        f"The user asked: {user_input}\n\n"
        f"CQ20 events found: {total_found}\n"
        f"By type: {type_counts}\n"
        f"By zone: {zone_counts}\n\n"
        f"Sample data (first 50):\n{result_str}\n\n"
        "Summarize: how many events, top vs bottom split, zone distribution, "
        "and any notable clusters by roll or position. Keep it concise."
    )

    try:
        return None, llm_complete(prompt, purpose="cq20_summary") + caveat
    except Exception as e:
        logger.error("CQ20 summary LLM failed: %s", e)
        return None, f"CQ20 events found ({total_found} rows) but error formatting response."