"""
mcal/dispatchers/maintenance.py
=================================
Handles MAINTENANCE_LOOKUP bucket — BMA work orders.
"""

import logging

import pandas as pd

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import TBL_BMA_WORKORDERS, PG_CONNECTION
from mcal.bot_context import build_system_context
from mcal.data_loader import get_data

logger = logging.getLogger("app.mcal.dispatchers.maintenance")

METADATA_TRIGGERS = [
    "how far back", "first timestamp", "last timestamp", "oldest", "newest",
    "earliest", "date range", "how many records", "when does the data start",
    "first record", "last record", "how much data", "what years",
]


def dispatch_maintenance_lookup(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
    if any(t in user_input.lower() for t in METADATA_TRIGGERS):
        return _metadata_query(user_input)

    series_id = params.get("series_id")
    d_start   = params.get("date_start")
    d_end     = params.get("date_end")
    keyword   = params.get("keyword")
    location  = params.get("location")
    wo_type   = params.get("wo_type")

    # Resolve series_id to date range if no explicit dates given
    if series_id and not d_start:
        df_series, _, _ = get_data()
        ser_data = df_series[df_series["Ser_ID"].str.strip() == series_id.strip()]
        if not ser_data.empty:
            row = ser_data.iloc[0]
            if pd.notna(row.get("DateMfg")):
                ser_date = pd.to_datetime(row["DateMfg"])
                d_start  = ser_date.strftime("%Y-%m-%d")
                d_end    = ser_date.strftime("%Y-%m-%d")

    conditions = []
    if d_start:
        conditions.append(f'"STARTDATE" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"STARTDATE" <= \'{safe_quote(d_end)}\'')
    if location:
        conditions.append(f'"LOCATION" = \'{safe_quote(location)}\'')
    if wo_type:
        conditions.append(f'"WOTYPE" = \'{safe_quote(wo_type)}\'')

    sql = f"""
        SELECT "WORKORDERNUMBER", "DESCRIPTION", "LOCATION", "WOTYPE",
               "STARTDATE", "ENDDATE", "REMARKDESC_LONGDESCRIPTION"
        FROM {TBL_BMA_WORKORDERS}
        WHERE {build_where_clause(conditions)}
        ORDER BY "STARTDATE" DESC
        LIMIT 50
    """

    result_df = pg_query(sql, PG_CONNECTION)

    # Post-query keyword filter
    if keyword and not result_df.empty:
        mask = (
            result_df["DESCRIPTION"].str.contains(keyword, case=False, na=False)
            | result_df["REMARKDESC_LONGDESCRIPTION"].str.contains(
                keyword, case=False, na=False
            )
        )
        result_df = result_df[mask]

    if result_df.empty:
        scope = (
            f"series {series_id}" if series_id
            else f"{d_start} to {d_end}" if d_start
            else "the specified filters"
        )
        return None, f"No maintenance work orders found for {scope}."

    result_str = result_df.to_string(index=False, max_colwidth=80)

    prompt = (
        build_system_context() +
        "You are a maintenance analysis assistant for the Metallic Calender.\n"
        "WOTYPE 'D' = unplanned breakdown. WOTYPE 'E' = planned repair.\n"
        "LOCATION codes: ZPMC01-ZPMC13 are zones on the calender line.\n\n"
        f"The user asked: {user_input}\n\n"
        f"Work order data ({len(result_df)} records):\n{result_str}\n\n"
        "Summarize clearly. Group by type if mixed D and E. "
        "Highlight key issues. If user asked about a series, note which "
        "breakdowns (D-type) could have affected production — clarify this "
        "is a date-level correlation, not a confirmed causal link. "
        "Bullet points for each work order."
    )

    try:
        return None, llm_complete(prompt, purpose="maintenance_summary")
    except Exception as e:
        logger.error("Maintenance summary LLM failed: %s", e)
        return None, f"Work orders found ({len(result_df)} rows) but error formatting response."


def _metadata_query(user_input: str) -> tuple:
    sql = f"""
        SELECT MIN("STARTDATE") as first_record,
               MAX("STARTDATE") as last_record,
               COUNT(*)         as total_records
        FROM {TBL_BMA_WORKORDERS}
    """
    df = pg_query(sql, PG_CONNECTION)
    if df.empty:
        return None, "No records found."
    row   = df.iloc[0]
    first = str(row["first_record"])[:19]
    last  = str(row["last_record"])[:19]
    count = int(row["total_records"])
    return None, (
        f"Maintenance data spans **{first}** → **{last}** "
        f"with **{count:,}** total work orders."
    )