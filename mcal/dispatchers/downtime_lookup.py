"""
mcal/dispatchers/downtime_lookup.py
=====================================
Handles DOWNTIME_LOOKUP bucket — production downtime events and shift totals.
"""

import logging

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import TBL_DOWNTIME_EVENTS, TBL_DT_SHIFT, PG_CONNECTION
from mcal.bot_context import build_system_context
from mcal.prompts.reference_data import DT_CODE_CONTEXT, MACHINE_CODE_CONTEXT

logger = logging.getLogger("app.mcal.dispatchers.downtime_lookup")


def dispatch_downtime_lookup(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""
    if params.get("is_broad_query", False):
        return None, (
            "That query covers too much data to pull at once. "
            "Please narrow it to a series ID, a date range, a specific crew, "
            "or a DT code. For example: \"What caused the most downtime in "
            "series 467-25?\" or \"Show me D11 events in March 2025.\""
        )

    series_id     = params.get("series_id")
    series_ids    = params.get("series_ids", [])
    if not series_ids and series_id:
        series_ids = [series_id]
    crew          = params.get("crew_num")
    d_start       = params.get("date_start")
    d_end         = params.get("date_end")
    dtcode        = params.get("dtcode")
    machine       = params.get("location")
    shift_type    = params.get("shift_type")
    downtime_type = params.get("downtime_type")
    query_level   = params.get("query_level", "event")

    # ── Shift-level path ─────────────────────────────────────────────────
    if query_level == "shift":
        return _shift_level_query(
            series_ids, crew, d_start, d_end,
            shift_type, user_input
        )

    # ── Event-level path ─────────────────────────────────────────────────
    return _event_level_query(
        series_ids, crew, d_start, d_end,
        dtcode, machine, shift_type, downtime_type, user_input
    )


def _build_series_condition(series_ids: list) -> str | None:
    if not series_ids:
        return None
    if len(series_ids) == 1:
        return f'TRIM("Ser_ID") = \'{safe_quote(series_ids[0])}\''
    placeholders = ", ".join(f"'{safe_quote(s)}'" for s in series_ids)
    return f'TRIM("Ser_ID") IN ({placeholders})'


def _shift_level_query(series_ids, crew, d_start, d_end,
                       shift_type, user_input) -> tuple:
    conditions = []
    sc = _build_series_condition(series_ids)
    if sc:
        conditions.append(sc)
    if crew:
        conditions.append(f'"Crew" = {int(crew)}')
    if d_start:
        conditions.append(f'"ShiftDate" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"ShiftDate" <= \'{safe_quote(d_end)} 23:59:59\'')
    if shift_type:
        conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')

    if not conditions:
        return None, (
            "I need at least a series ID, date range, crew, or shift to look up "
            "shift downtime. For example: \"How many creel changes did crew 3 "
            "have in April?\""
        )

    sql = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew",
               "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
               "QCMin", "CreelChanges"
        FROM {TBL_DT_SHIFT}
        WHERE {build_where_clause(conditions)}
        ORDER BY "ShiftDate" DESC
        LIMIT 200
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if result_df.empty:
        return None, "No shift downtime records found for those filters."

    total_dt  = int(result_df["DTMinutes"].sum())
    total_cc  = int(result_df["CreelChanges"].fillna(0).sum())
    total_qc  = int(result_df["QCMin"].sum())
    total_mtn = int(result_df["MtnDTMin"].sum())
    total_prd = int(result_df["ProdDTMin"].sum())
    result_str = result_df.head(50).to_string(index=False)

    prompt = (
        build_system_context() +
        "You are a downtime analysis assistant for the Metallic Calender.\n"
        "Shift: M=Morning (07:30-19:30), E=Evening (19:30-07:30).\n"
        "DTMinutes=total | ProdDTMin=production | MtnDTMin=maintenance | "
        "SchedDTMin=scheduled | QCMin=quality change | "
        "CreelChanges=number of creel changeovers.\n\n"
        f"User asked: {user_input}\n\n"
        f"Summary — Total DT: {total_dt} min | Production: {total_prd} min | "
        f"Maintenance: {total_mtn} min | QC Minutes: {total_qc} min | "
        f"Creel Changes: {total_cc}\n\n"
        f"Data ({len(result_df)} shift records, showing first 50):\n{result_str}\n\n"
        "Summarize clearly. If multiple crews, compare them. "
        "Highlight creel changes and quality change time if relevant. Keep it concise."
    )

    try:
        return None, llm_complete(prompt, purpose="downtime_shift_summary")
    except Exception as e:
        logger.error("Downtime shift summary LLM failed: %s", e)
        return None, (
            f"Shift downtime found ({len(result_df)} records | "
            f"{total_dt} min total | {total_cc} creel changes) "
            "but error formatting response."
        )


def _event_level_query(series_ids, crew, d_start, d_end,
                       dtcode, machine, shift_type,
                       downtime_type, user_input) -> tuple:
    conditions = []
    sc = _build_series_condition(series_ids)
    if sc:
        conditions.append(sc)
    if crew:
        conditions.append(f'"Crew" = {int(crew)}')
    if d_start:
        conditions.append(f'"ShiftDate" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"ShiftDate" <= \'{safe_quote(d_end)} 23:59:59\'')
    if dtcode:
        conditions.append(f'"DTCode" = \'{safe_quote(dtcode)}\'')
    if machine:
        conditions.append(f'"MachineCode" = \'{safe_quote(machine)}\'')
    if shift_type:
        conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')
    if downtime_type == "mtn":
        conditions.append('"MtnDTMin" > 0')
    elif downtime_type == "prod":
        conditions.append('"ProdDTMin" > 0')
    elif downtime_type == "sched":
        conditions.append('"SchedDTMin" > 0')

    if not conditions:
        return None, (
            "I need at least a series ID, date range, crew, DT code, or machine "
            "to look up downtime events. For example: \"What caused downtime in "
            "series 467-25?\""
        )

    sql = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "DTCode",
               "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
               "Stop", "MachineCode", "Reason", "CreateSIMMWO"
        FROM {TBL_DOWNTIME_EVENTS}
        WHERE {build_where_clause(conditions)}
        ORDER BY "DTMinutes" DESC, "ShiftDate" DESC
        LIMIT 300
    """

    result_df = pg_query(sql, PG_CONNECTION)

    if result_df.empty:
        scope = (
            f"series {series_ids[0]}" if series_ids
            else "the specified filters"
        )
        return None, f"No downtime events found for {scope}."

    total_found  = len(result_df)
    total_dt     = int(result_df["DTMinutes"].sum())
    total_mtn    = int(result_df["MtnDTMin"].sum())
    total_prd    = int(result_df["ProdDTMin"].sum())
    total_sched  = int(result_df["SchedDTMin"].sum())
    total_stops  = int(result_df["Stop"].sum())
    wo_created   = int((result_df["CreateSIMMWO"] == "Yes").sum())

    by_code    = (
        result_df.groupby("DTCode")["DTMinutes"].sum()
        .sort_values(ascending=False).head(10).to_dict()
    )
    by_machine = (
        result_df.groupby("MachineCode")["DTMinutes"].sum()
        .sort_values(ascending=False).head(10).to_dict()
    )
    by_crew    = (
        result_df.groupby("Crew")["DTMinutes"].sum()
        .sort_values(ascending=False).to_dict()
    )
    result_str = result_df.head(50).to_string(index=False, max_colwidth=60)

    prompt = (
        build_system_context() +
        "You are a downtime analysis assistant for the Metallic Calender at Michelin US2.\n"
        f"{DT_CODE_CONTEXT}\n"
        f"{MACHINE_CODE_CONTEXT}\n"
        "Shift: M=Morning (07:30–19:30), E=Evening (19:30–07:30).\n"
        "Stop = minutes the entire machine was fully stopped. "
        "CreateSIMMWO=Yes means a BMA maintenance work order was created.\n\n"
        f"User asked: {user_input}\n\n"
        f"Events found: {total_found} | Total DT: {total_dt} min | "
        f"Production: {total_prd} min | Maintenance: {total_mtn} min | "
        f"Scheduled: {total_sched} min | Full stops: {total_stops} min | "
        f"WOs created: {wo_created}\n\n"
        f"Top DT codes by minutes: {by_code}\n"
        f"Top machines by minutes: {by_machine}\n"
        f"By crew: {by_crew}\n\n"
        f"Sample events (sorted by minutes desc, first 50 of {total_found}):\n{result_str}\n\n"
        "Format your response as follows:\n\n"
        "**SUMMARY** — one line: total DT minutes broken into Production / Maintenance / Scheduled\n\n"
        "**EVENTS** — list every individual event, grouped by DT category. For each entry:\n"
        "  - Code + full description (from the reference above), machine, minutes\n"
        "  - If the Reason field has content, include it: 'Reason: [operator comment]'\n"
        "  - If Stop > 0, note the full stop duration\n"
        "  - If CreateSIMMWO = Yes, flag that a BMA work order was created\n\n"
        "**NOTES** — call out anything worth flagging: repeated codes, large single stops, "
        "unplanned maintenance, or patterns across machines.\n\n"
        "CRITICAL RULE: Never show a bare DT code. Always pair it with its full description "
        "from the reference. Example: 'D11 – Mechanical Breakdown' not just 'D11'.\n"
        "If a Reason comment was entered by the operator, always include it — that is the "
        "most specific information available about what actually happened."
    )

    try:
        return None, llm_complete(prompt, purpose="downtime_event_summary")
    except Exception as e:
        logger.error("Downtime event summary LLM failed: %s", e)
        return None, (
            f"Downtime events found ({total_found} | {total_dt} min total) "
            "but error formatting response."
        )