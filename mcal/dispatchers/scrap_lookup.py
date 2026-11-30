"""
mcal/dispatchers/scrap_lookup.py
==================================
Handles SCRAP_LOOKUP bucket — scrap weights and types.
"""

import logging

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import TBL_WGD_SCRAP, PG_CONNECTION
from mcal.bot_context import build_system_context
from mcal.prompts.reference_data import SCRAP_CONTEXT

logger = logging.getLogger("app.mcal.dispatchers.scrap_lookup")


def dispatch_scrap_lookup(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
    if params.get("is_broad_query", False):
        return None, (
            "That query could cover a lot of scrap records. "
            "Please narrow it to a series ID, date range, crew, or quality code."
        )

    series_id  = params.get("series_id")
    series_ids = params.get("series_ids", [])
    if not series_ids and series_id:
        series_ids = [series_id]
    crew       = params.get("crew_num")
    d_start    = params.get("date_start")
    d_end      = params.get("date_end")
    quality    = params.get("rubber_quality")
    shift_type = params.get("shift_type")

    # Build dual-format series_id match (table uses 4-digit prefix e.g. 1467-25)
    series_condition = None
    if series_ids:
        clauses = []
        for sid in series_ids:
            alt_id = sid
            parts  = sid.split("-")
            if len(parts) == 2 and len(parts[0]) == 3:
                alt_id = "1" + sid
            elif len(parts) == 2 and len(parts[0]) == 4 and parts[0].startswith("1"):
                alt_id = parts[0][1:] + "-" + parts[1]
            clauses.append(
                f'(TRIM("Ser_ID") = \'{safe_quote(sid)}\' '
                f'OR TRIM("Ser_ID") = \'{safe_quote(alt_id)}\')'
            )
        series_condition = "(" + " OR ".join(clauses) + ")"

    conditions = []
    if series_condition:
        conditions.append(series_condition)
    if crew:
        conditions.append(f'"Crew" = {int(crew)}')
    if d_start:
        conditions.append(f'"ShiftDate" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"ShiftDate" <= \'{safe_quote(d_end)} 23:59:59\'')
    if quality:
        conditions.append(f'"Quality" = \'{safe_quote(quality)}\'')
    if shift_type:
        conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')

    if not conditions:
        return None, (
            "I need at least a series ID, date range, crew, or quality code "
            "to look up scrap. For example: \"How much scrap did series 467-24 produce?\""
        )

    sql = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "Quality",
               "WgdBOSCableScrapKGs", "WgdRubberScrapKgs",
               "WgdCTNCTissueScrapKGs", "WgdCLTissueScrapKGs",
               "WgdEOSCableScrapKgs", "TotalScrapKGs",
               "Scrap_Sq_Meters", "Wgt M2"
        FROM {TBL_WGD_SCRAP}
        WHERE {build_where_clause(conditions)}
        ORDER BY "ShiftDate" DESC
        LIMIT 300
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if result_df.empty:
        return None, f"No scrap records found for {series_id or 'the specified filters'}."

    total_found    = len(result_df)
    total_scrap_kg = result_df["TotalScrapKGs"].fillna(0).sum()
    total_sq_m     = result_df["Scrap_Sq_Meters"].fillna(0).sum()
    bos_kg         = result_df["WgdBOSCableScrapKGs"].fillna(0).sum()
    eos_kg         = result_df["WgdEOSCableScrapKgs"].fillna(0).sum()
    rubber_kg      = result_df["WgdRubberScrapKgs"].fillna(0).sum()
    ctnc_kg        = result_df["WgdCTNCTissueScrapKGs"].fillna(0).sum()
    cl_kg          = result_df["WgdCLTissueScrapKGs"].fillna(0).sum()

    by_crew    = result_df.groupby("Crew")["TotalScrapKGs"].sum().sort_values(ascending=False).to_dict()
    by_quality = result_df.groupby("Quality")["TotalScrapKGs"].sum().sort_values(ascending=False).head(5).to_dict()
    by_series  = result_df.groupby("Ser_ID")["TotalScrapKGs"].sum().sort_values(ascending=False).head(10).to_dict()
    result_str = result_df.head(50).to_string(index=False, max_colwidth=20)

    prompt = (
        build_system_context() +
        f"You are a scrap analysis assistant for the Metallic Calender at Michelin US2.\n"
        f"{SCRAP_CONTEXT}\n\n"
        f"User asked: {user_input}\n\n"
        f"Records found: {total_found} shift records\n\n"
        f"TOTALS:\n"
        f"  Total Scrap: {total_scrap_kg:,.1f} kg | {total_sq_m:,.1f} sq meters\n"
        f"  BOS Cable:   {bos_kg:,.1f} kg\n"
        f"  EOS Cable:   {eos_kg:,.1f} kg\n"
        f"  Rubber:      {rubber_kg:,.1f} kg\n"
        f"  CTNC Tissue: {ctnc_kg:,.1f} kg\n"
        f"  CL Tissue:   {cl_kg:,.1f} kg\n\n"
        f"By crew: {by_crew}\n"
        f"By quality: {by_quality}\n"
        f"By series (top 10): {by_series}\n\n"
        f"Sample records (first 50):\n{result_str}\n\n"
        "Summarize the scrap clearly. Lead with total KGs and square meters. "
        "Break down by scrap type (cable vs tissue vs rubber). "
        "If multiple crews or qualities, compare them. "
        "Note which type contributed most. Keep it concise with bullet points."
    )

    try:
        return None, llm_complete(prompt, purpose="scrap_summary")
    except Exception as e:
        logger.error("Scrap summary LLM failed: %s", e)
        return None, (
            f"Scrap data found ({total_found} records | "
            f"{total_scrap_kg:,.1f} kg total) but error formatting response."
        )