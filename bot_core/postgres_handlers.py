import json
from concurrent.futures import ThreadPoolExecutor

import pandas as pd


def _get_series_in_shift(shift_start_dt, shift_end_dt, df_series):
    """
    Find series that were active, completed, or in-progress during a shift window.

    A series START time  = its own DateMfg.
    A series END time    = the next series' DateMfg (calender runs continuously).
    The last series in the dataset has no known end time (None).

    Returns:
        active_df      — all series that overlap with the shift window
        completed_df   — series whose end (next series start) fell within the shift
        in_progress_df — series still running at shift end
    """
    if df_series.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    df = df_series.sort_values("DateMfg").reset_index(drop=True).copy()

    # End time of each series = start time of the next one
    df["_SeriesEnd"] = df["DateMfg"].shift(-1)

    shift_start = pd.Timestamp(shift_start_dt)
    shift_end   = pd.Timestamp(shift_end_dt)

    # Active = started before shift end AND (ended after shift start OR no end yet)
    active_mask = (
        (df["DateMfg"] < shift_end) &
        (df["_SeriesEnd"].isna() | (df["_SeriesEnd"] > shift_start))
    )
    active = df[active_mask].copy()

    if active.empty:
        return active, pd.DataFrame(), pd.DataFrame()

    # Completed = end time fell within the shift window
    completed = active[
        active["_SeriesEnd"].notna() &
        (active["_SeriesEnd"] <= shift_end)
    ].copy()

    # In progress at shift end = no known end OR end is after shift_end
    in_progress = active[
        active["_SeriesEnd"].isna() |
        (active["_SeriesEnd"] > shift_end)
    ].copy()

    return active, completed, in_progress

def _get_rolls_in_shift(shift_start_dt, shift_end_dt, df_roll):
    """
    Find rolls active during a shift window.

    Roll START time = its own DateMfg.
    Roll END time   = next roll's DateMfg within the same series.
    The last roll of a series has no known end (None).

    Returns a DataFrame of rolls that overlap with the shift window.
    """
    if df_roll.empty:
        return pd.DataFrame()

    df = df_roll.sort_values(["Ser_ID", "DateMfg"]).reset_index(drop=True).copy()

    # End time of roll N = start time of roll N+1 within the same series
    df["_RollEnd"] = df.groupby("Ser_ID")["DateMfg"].shift(-1)

    shift_start = pd.Timestamp(shift_start_dt)
    shift_end   = pd.Timestamp(shift_end_dt)

    active_mask = (
        (df["DateMfg"] < shift_end) &
        (df["_RollEnd"].isna() | (df["_RollEnd"] > shift_start))
    )

    return df[active_mask].copy()

def dispatch_shift_lookup(params, user_input, memory, *,
    TBL_SHIFT_CALENDAR,
    build_system_context,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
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
        conditions.append(f'"OriginalDate" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"OriginalDate" <= \'{safe_quote(d_end)}\'')
    if crew:
        conditions.append(f'"CrewNumber" = {int(crew)}')

    where_clause = " AND ".join(conditions) if conditions else "1=1"

    sql = f"""
        SELECT "OriginalDate", "ShiftType", "ShiftStart", "ShiftEnd",
               "CrewNumber", "WeekNumber"
        FROM {TBL_SHIFT_CALENDAR}
        WHERE {where_clause}
        ORDER BY "OriginalDate", "ShiftStart"
        LIMIT 200
    """

    result_df = pg_query(sql)

    if result_df.empty:
        return None, "No shift schedule data found for that date/crew combination."

    result_str = result_df.to_string(index=False)

    try:
        explain_prompt = (
            build_system_context() +
            "You are a helpful scheduling assistant for the Metallic Calender at Michelin US2.\n"
            "The plant runs 12-hour shifts: Day (07:30-19:30) and Night (19:30-07:30).\n"
            "Crews rotate: 1, 2, 3, 4.\n\n"
            f"The user asked: {user_input}\n\n"
            f"Here is the schedule data:\n{result_str}\n\n"
            "Summarize this clearly for the user. Use a clean format - group by date if "
            "showing multiple days. If the user asked about a single crew, highlight their "
            "shifts and days off. Keep it concise."
        )

        text = llm_complete(explain_prompt, purpose="shift_summary")
        return None, text

    except Exception as e:
        logger.error("Shift summary LLM failed: %s", e)
        return None, f"Schedule found ({len(result_df)} rows) but error formatting response."

def dispatch_maintenance_lookup(params, user_input, memory, *,
    TBL_BMA_WORKORDERS,
    build_system_context,
    get_data,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """Query BMA work orders and return a text answer."""

    series_id = params.get("series_id")
    d_start = params.get("date_start")
    d_end = params.get("date_end")
    keyword = params.get("keyword")
    location = params.get("location")
    wo_type = params.get("wo_type")

    # Resolve series_id to date range if no explicit dates given
    if series_id and not d_start:
        df_series, _df_roll, _col_maps = get_data()
        ser_data = df_series[df_series["Ser_ID"].str.strip() == series_id.strip()]
        if not ser_data.empty:
            row = ser_data.iloc[0]
            if "DateMfg" in row.index and pd.notna(row["DateMfg"]):
                ser_date = pd.to_datetime(row["DateMfg"])
                d_start = ser_date.strftime("%Y-%m-%d")
                d_end = ser_date.strftime("%Y-%m-%d")

    conditions = []
    if d_start:
        conditions.append(f'"STARTDATE" >= \'{safe_quote(d_start)}\'')
    if d_end:
        conditions.append(f'"STARTDATE" <= \'{safe_quote(d_end)}\'')
    if location:
        conditions.append(f'"LOCATION" = \'{safe_quote(location)}\'')
    if wo_type:
        conditions.append(f'"WOTYPE" = \'{safe_quote(wo_type)}\'')

    where_clause = " AND ".join(conditions) if conditions else "1=1"

    sql = f"""
        SELECT "WORKORDERNUMBER", "DESCRIPTION", "LOCATION", "WOTYPE",
               "STARTDATE", "ENDDATE", "REMARKDESC_LONGDESCRIPTION"
        FROM {TBL_BMA_WORKORDERS}
        WHERE {where_clause}
        ORDER BY "STARTDATE" DESC
        LIMIT 50
    """

    result_df = pg_query(sql)

    # Post-query keyword filter (not in SQL — keeps the SQL simple and safe)
    if keyword and not result_df.empty:
        mask = (
            result_df["DESCRIPTION"].str.contains(keyword, case=False, na=False)
            | result_df["REMARKDESC_LONGDESCRIPTION"].str.contains(keyword, case=False, na=False)
        )
        result_df = result_df[mask]

    if result_df.empty:
        scope = f"series {series_id}" if series_id else f"{d_start} to {d_end}" if d_start else "the specified filters"
        return None, f"No maintenance work orders found for {scope}."

    result_str = result_df.to_string(index=False, max_colwidth=80)

    try:
        explain_prompt = (
            build_system_context() +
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

        text = llm_complete(explain_prompt, purpose="maintenance_summary")
        return None, text

    except Exception as e:
        logger.error("Maintenance summary LLM failed: %s", e)
        return None, f"Work orders found ({len(result_df)} rows) but error formatting response."

def dispatch_downtime_lookup(params, user_input, memory, *,
    DT_CODE_CONTEXT,
    MACHINE_CODE_CONTEXT,
    TBL_DOWNTIME_EVENTS,
    TBL_DT_SHIFT,
    build_system_context,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """Query downtime events or shift-level summaries and return a text answer."""

    if params.get("is_broad_query", False):
        return None, (
            "That query covers too much data to pull at once. "
            "Please narrow it to a series ID, a date range, a specific crew, or a DT code. "
            "For example: \"What caused the most downtime in series 467-25?\" or "
            "\"Show me D11 events in March 2025.\""
        )

    series_id     = params.get("series_id")
    crew          = params.get("crew_num")
    d_start       = params.get("date_start")
    d_end         = params.get("date_end")
    dtcode        = params.get("dtcode")
    machine       = params.get("location")
    shift_type    = params.get("shift_type")
    downtime_type = params.get("downtime_type")
    query_level   = params.get("query_level", "event")

    # ── Shift-level path (creel changes, QC minutes, quick totals) ──
    if query_level == "shift":
        series_ids = params.get("series_ids", [])
        if not series_ids and series_id:
            series_ids = [series_id]
        conditions = []
        if series_ids:
            if len(series_ids) == 1:
                conditions.append(f'TRIM("Ser_ID") = \'{safe_quote(series_ids[0])}\'')
            else:
                placeholders = ", ".join(f"'{safe_quote(s)}'" for s in series_ids)
                conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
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
                "I need at least a series ID, date range, crew, or shift to look up shift downtime. "
                "For example: \"How many creel changes did crew 3 have in April?\""
            )

        where_clause = " AND ".join(conditions)

        sql = f"""
            SELECT "ShiftDate", "Ser_ID", "Shift", "Crew",
                   "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
                   "QCMin", "CreelChanges"
            FROM {TBL_DT_SHIFT}
            WHERE {where_clause}
            ORDER BY "ShiftDate" DESC
            LIMIT 200
        """

        result_df = pg_query(sql)

        if result_df.empty:
            return None, "No shift downtime records found for those filters."

        total_dt  = int(result_df["DTMinutes"].sum())
        total_cc  = int(result_df["CreelChanges"].fillna(0).sum())
        total_qc  = int(result_df["QCMin"].sum())
        total_mtn = int(result_df["MtnDTMin"].sum())
        total_prd = int(result_df["ProdDTMin"].sum())
        result_str = result_df.head(50).to_string(index=False)

        try:
            explain_prompt = (
                build_system_context() +
                "You are a downtime analysis assistant for the Metallic Calender at Michelin US2.\n"
                "Shift: M=Morning (07:30–19:30), E=Evening (19:30–07:30).\n"
                "DTMinutes=total | ProdDTMin=production-related | MtnDTMin=maintenance | "
                "SchedDTMin=scheduled | QCMin=quality change | CreelChanges=number of creel changeovers.\n\n"
                f"User asked: {user_input}\n\n"
                f"Summary — Total DT: {total_dt} min | Production DT: {total_prd} min | "
                f"Maintenance DT: {total_mtn} min | QC Minutes: {total_qc} min | "
                f"Creel Changes: {total_cc}\n\n"
                f"Data ({len(result_df)} shift records, showing first 50):\n{result_str}\n\n"
                "Summarize clearly. If multiple crews, compare them. "
                "Highlight creel changes and quality change time if relevant. Keep it concise."
            )
            text = llm_complete(explain_prompt, purpose="downtime_shift_summary")
            return None, text

        except Exception as e:
            logger.error("Downtime shift summary LLM failed: %s", e)
            return None, (
                f"Shift downtime found ({len(result_df)} records | {total_dt} min total | "
                f"{total_cc} creel changes) but error formatting response."
            )

    # ── Event-level path (DTCode breakdown, machine, reason detail) ──
    series_ids = params.get("series_ids", [])
    if not series_ids and series_id:
        series_ids = [series_id]
    conditions = []
    if series_ids:
        if len(series_ids) == 1:
            conditions.append(f'TRIM("Ser_ID") = \'{safe_quote(series_ids[0])}\'')
        else:
            placeholders = ", ".join(f"'{safe_quote(s)}'" for s in series_ids)
            conditions.append(f'TRIM("Ser_ID") IN ({placeholders})')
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
            "I need at least a series ID, date range, crew, DT code, or machine to look up "
            "downtime events. For example: \"What caused downtime in series 467-25?\" or "
            "\"Show D11 events on ZPMC02 in March.\""
        )

    where_clause = " AND ".join(conditions)

    sql = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "DTCode",
               "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
               "Stop", "MachineCode", "Reason", "CreateSIMMWO"
        FROM {TBL_DOWNTIME_EVENTS}
        WHERE {where_clause}
        ORDER BY "DTMinutes" DESC, "ShiftDate" DESC
        LIMIT 300
    """

    result_df = pg_query(sql)

    if result_df.empty:
        scope = f"series {series_id}" if series_id else "the specified filters"
        return None, f"No downtime events found for {scope}."

    total_found   = len(result_df)
    total_dt      = int(result_df["DTMinutes"].sum())
    total_mtn     = int(result_df["MtnDTMin"].sum())
    total_prd     = int(result_df["ProdDTMin"].sum())
    total_sched   = int(result_df["SchedDTMin"].sum())
    total_stops   = int(result_df["Stop"].sum())
    wo_created    = int((result_df["CreateSIMMWO"] == "Yes").sum())

    by_code    = (result_df.groupby("DTCode")["DTMinutes"].sum()
                  .sort_values(ascending=False).head(10).to_dict())
    by_machine = (result_df.groupby("MachineCode")["DTMinutes"].sum()
                  .sort_values(ascending=False).head(10).to_dict())
    by_crew    = (result_df.groupby("Crew")["DTMinutes"].sum()
                  .sort_values(ascending=False).to_dict())

    result_str = result_df.head(50).to_string(index=False, max_colwidth=60)

    try:
        explain_prompt = (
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
            "Summarize the downtime clearly. Lead with the biggest time contributors. "
            "Group by category (maintenance vs production vs scheduled) where relevant. "
            "Call out any full stops and whether WOs were raised. Keep it concise — "
            "bullet points per major cause."
        )
        text = llm_complete(explain_prompt, purpose="downtime_event_summary")
        return None, text

    except Exception as e:
        logger.error("Downtime event summary LLM failed: %s", e)
        return None, (
            f"Downtime events found ({total_found} events | {total_dt} min total) "
            "but error formatting response."
        )

def dispatch_scrap_lookup(params, user_input, memory, *,
    SCRAP_CONTEXT,
    TBL_WGD_SCRAP,
    build_system_context,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """Query scrap weights for a series, crew, date range, or quality."""

    if params.get("is_broad_query", False):
        return None, (
            "That query could cover a lot of scrap records. "
            "Please narrow it to a series ID, date range, crew, or quality code. "
            "For example: \"How much scrap did series 467-24 produce?\" or "
            "\"Show me total scrap for crew 3 in March.\""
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
            parts = sid.split('-')
            if len(parts) == 2 and len(parts[0]) == 3:
                alt_id = '1' + sid
            elif len(parts) == 2 and len(parts[0]) == 4 and parts[0].startswith('1'):
                alt_id = parts[0][1:] + '-' + parts[1]
            clauses.append(
                f'(TRIM("Ser_ID") = \'{safe_quote(sid)}\' OR TRIM("Ser_ID") = \'{safe_quote(alt_id)}\')'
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
            "I need at least a series ID, date range, crew, or quality code to look up scrap. "
            "For example: \"How much scrap did series 467-24 produce?\""
        )

    where_clause = " AND ".join(conditions)

    sql = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "Quality",
               "WgdBOSCableScrapKGs", "WgdRubberScrapKgs",
               "WgdCTNCTissueScrapKGs", "WgdCLTissueScrapKGs",
               "WgdEOSCableScrapKgs", "TotalScrapKGs",
               "Scrap_Sq_Meters", "Wgt M2"
        FROM {TBL_WGD_SCRAP}
        WHERE {where_clause}
        ORDER BY "ShiftDate" DESC
        LIMIT 300
    """

    result_df = pg_query(sql)

    if result_df.empty:
        scope = f"series {series_id}" if series_id else "the specified filters"
        return None, f"No scrap records found for {scope}."

    total_found     = len(result_df)
    total_scrap_kg  = result_df["TotalScrapKGs"].fillna(0).sum()
    total_sq_m      = result_df["Scrap_Sq_Meters"].fillna(0).sum()
    bos_kg          = result_df["WgdBOSCableScrapKGs"].fillna(0).sum()
    eos_kg          = result_df["WgdEOSCableScrapKgs"].fillna(0).sum()
    rubber_kg       = result_df["WgdRubberScrapKgs"].fillna(0).sum()
    ctnc_kg         = result_df["WgdCTNCTissueScrapKGs"].fillna(0).sum()
    cl_kg           = result_df["WgdCLTissueScrapKGs"].fillna(0).sum()

    # Breakdowns for LLM context
    by_crew    = result_df.groupby("Crew")["TotalScrapKGs"].sum().sort_values(ascending=False).to_dict()
    by_quality = result_df.groupby("Quality")["TotalScrapKGs"].sum().sort_values(ascending=False).head(5).to_dict()
    by_series  = result_df.groupby("Ser_ID")["TotalScrapKGs"].sum().sort_values(ascending=False).head(10).to_dict()

    result_str = result_df.head(50).to_string(index=False, max_colwidth=20)

    try:
        explain_prompt = (
            build_system_context() +
            "You are a scrap analysis assistant for the Metallic Calender at Michelin US2.\n"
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
        text = llm_complete(explain_prompt, purpose="scrap_summary")
        return None, text

    except Exception as e:
        logger.error("Scrap summary LLM failed: %s", e)
        return None, (
            f"Scrap data found ({total_found} records | {total_scrap_kg:,.1f} kg total) "
            "but error formatting response."
        )

def dispatch_shift_summary(params, user_input, memory, *,
    DT_CODE_CONTEXT,
    MACHINE_CODE_CONTEXT,
    SCRAP_CONTEXT,
    TBL_BMA_WORKORDERS,
    TBL_DOWNTIME_EVENTS,
    TBL_SHIFT_CALENDAR,
    TBL_WGD_SCRAP,
    build_system_context,
    get_data,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """
    Generate a comprehensive shift summary combining:
    - Series run + completion status + D roll % (from df_series)
    - Top 3 CQ defects by % of length + count (from df_series)
    - Downtime events + reasons (from TBL_DOWNTIME_EVENTS)
    - Work orders created (from TBL_BMA_WORKORDERS)
    - Scrap totals by type (from TBL_WGD_SCRAP)
    - Crew on shift (from TBL_SHIFT_CALENDAR)
    """
    from datetime import datetime, timedelta

    # ── Ambiguity gate ───────────────────────────────────────────────────────
    if params.get("is_ambiguous"):
        d = params.get("date_start", "")
        date_hint = f" for {d}" if d else ""
        return None, (
            f"When you say that{date_hint}, do you mean:\n\n"
            "- **Morning shift (M)** — 07:30 to 19:30\n"
            "- **Evening shift (E)** — 19:30 to 07:30\n"
            "- **Full 24 hours** — both shifts combined\n\n"
            "Which would you like the summary for?"
        )

    shift_type     = params.get("shift_type")
    shift_date_str = params.get("date_start")

    if not shift_date_str:
        return None, (
            "I need a date or shift reference to generate a summary. "
            "Try: \"summary of last night's E shift\" or "
            "\"morning shift report for yesterday\"."
        )

    # ── Build shift datetime window ──────────────────────────────────────────
    try:
        shift_date = datetime.strptime(shift_date_str, "%Y-%m-%d")
    except ValueError:
        return None, f"Could not parse shift date: {shift_date_str}"

    if shift_type == "M":
        shift_start_dt = shift_date.replace(hour=7,  minute=30, second=0)
        shift_end_dt   = shift_date.replace(hour=19, minute=30, second=0)
        shift_label    = f"Morning Shift (M) — {shift_date_str} 07:30–19:30"
        next_date_str  = shift_date_str

    elif shift_type == "E":
        shift_start_dt = shift_date.replace(hour=19, minute=30, second=0)
        next_day       = shift_date + timedelta(days=1)
        shift_end_dt   = next_day.replace(hour=7, minute=30, second=0)
        next_date_str  = next_day.strftime("%Y-%m-%d")
        shift_label    = (
            f"Evening Shift (E) — {shift_date_str} 19:30 → "
            f"{next_date_str} 07:30"
        )

    else:
        # Full day — no shift_type specified but not ambiguous (e.g. specific date given)
        shift_start_dt = shift_date.replace(hour=7,  minute=30, second=0)
        next_day       = shift_date + timedelta(days=1)
        shift_end_dt   = next_day.replace(hour=7, minute=30, second=0)
        next_date_str  = next_day.strftime("%Y-%m-%d")
        shift_label    = f"Full Day — {shift_date_str} (both shifts)"
        shift_type     = None  # no Shift filter in SQL

    logger.info(
        "Shift summary: %s | window: %s → %s",
        shift_label, shift_start_dt, shift_end_dt
    )

    # ── 1. Crew on shift ─────────────────────────────────────────────────────
    crew_conditions = [f'"OriginalDate" = \'{safe_quote(shift_date_str)}\'']
    if shift_type:
        calendar_shift_type = "Night" if shift_type == "E" else "Day"
        crew_conditions.append(f'"ShiftType" = \'{safe_quote(calendar_shift_type)}\'')

    crew_sql = f"""
        SELECT "OriginalDate", "ShiftType", "ShiftStart", "ShiftEnd", "CrewNumber"
        FROM {TBL_SHIFT_CALENDAR}
        WHERE {" AND ".join(crew_conditions)}
        ORDER BY "ShiftStart"
        LIMIT 10
    """
    executor = ThreadPoolExecutor(max_workers=4)
    future_crew = executor.submit(pg_query, crew_sql)
    

    # ── 2. Series active during shift ────────────────────────────────────────
    df_series, df_roll, column_maps = get_data()
    active, completed, in_progress = _get_series_in_shift(
        shift_start_dt, shift_end_dt, df_series
    )

    series_context = ""
    cq_context     = ""

    if not active.empty:
        all_cq_codes     = column_maps["all_cq_codes"]
        cq_to_ser_length = column_maps["cq_to_ser_length"]
        cq_to_ser_count  = column_maps["cq_to_ser_count"]
        completed_ids    = set(completed["Ser_ID"].tolist())

        # Series table
        series_lines = []
        for _, row in active.iterrows():
            ser_id    = row["Ser_ID"]
            family    = str(row.get("Family",       "N/A")).strip()
            total_len = float(row.get("TotalLength",  0) or 0)
            d_pct     = float(row.get("DRollPercent", 0) or 0)
            status    = "COMPLETED" if ser_id in completed_ids else "IN PROGRESS"
            series_lines.append(
                f"  {ser_id} | Family {family} | "
                f"{int(total_len):,} m | D Roll: {d_pct:.1f}% | {status}"
            )
        series_context = "SERIES RUN THIS SHIFT:\n" + "\n".join(series_lines)

        # D roll averages
        avg_d_all = float(active["DRollPercent"].mean())
        series_context += f"\n  Overall avg D Roll %: {avg_d_all:.1f}%"
        if not completed.empty:
            avg_d_comp = float(completed["DRollPercent"].mean())
            series_context += f" | Completed series avg: {avg_d_comp:.1f}%"

        # Top 3 worst CQs by % of length (count shown alongside)
        # Get rolls active during this shift for crew breakdown
        shift_rolls = _get_rolls_in_shift(shift_start_dt, shift_end_dt, df_roll)
        if not shift_rolls.empty and not active.empty:
            shift_rolls = shift_rolls[shift_rolls["Ser_ID"].isin(active["Ser_ID"])]

        cq_to_roll_length = column_maps.get("cq_to_roll_length", {})
        cq_to_roll_count  = column_maps.get("cq_to_roll_count", {})

        # Top 3 worst CQs by % of series length
        cq_rows = []
        total_len_all = float(active["TotalLength"].fillna(0).sum())
        for code in all_cq_codes:
            len_col   = cq_to_ser_length.get(code)
            count_col = cq_to_ser_count.get(code)
            if not len_col or len_col not in active.columns:
                continue
            raw_len = float(active[len_col].fillna(0).sum())
            count   = int(active[count_col].fillna(0).sum()) if count_col and count_col in active.columns else 0
            pct     = (raw_len / total_len_all * 100) if total_len_all > 0 else 0
            if pct > 0:
                cq_rows.append({
                    "code":   code,
                    "pct":    pct,
                    "count":  count,
                    "length": raw_len,
                })

        # If Total_CQ20 is present, drop CQ120 and CQ220 — they're already
        # included in it and would otherwise consume two of the top-3 slots.
        if any(r["code"] == "Total_CQ20" for r in cq_rows):
            cq_rows = [r for r in cq_rows if r["code"] not in ("CQ120", "CQ220")]

        cq_rows.sort(key=lambda x: -x["pct"])
        top3 = cq_rows[:3]
        if top3:
            cq_context = "TOP 3 CQ DEFECTS (by % of series length | crew breakdown from shift rolls):\n"
            for i, r in enumerate(top3, 1):
                cq_context += (
                    f"  {i}. {r['code']}: {r['pct']:.3f}% of series length | "
                    f"{r['count']:,} defects | {r['length']:,.0f} m\n"
                )
                # Crew breakdown from rolls active this shift
                roll_len_col   = cq_to_roll_length.get(r["code"])
                roll_count_col = cq_to_roll_count.get(r["code"])
                if (
                    not shift_rolls.empty
                    and roll_len_col and roll_len_col in shift_rolls.columns
                    and roll_count_col and roll_count_col in shift_rolls.columns
                    and "Roll Length" in shift_rolls.columns
                ):
                    crew_grp = (
                        shift_rolls.groupby("_Crew")
                        .agg(
                            cq_len=(roll_len_col, "sum"),
                            cq_cnt=(roll_count_col, "sum"),
                            roll_len=("Roll Length", "sum"),
                        )
                        .reset_index()
                    )
                    crew_grp = crew_grp[crew_grp["cq_len"] > 0].copy()
                    crew_grp["crew_pct"] = crew_grp.apply(
                        lambda row: (row["cq_len"] / row["roll_len"] * 100)
                        if row["roll_len"] > 0 else 0,
                        axis=1,
                    )
                    crew_grp = crew_grp.sort_values("crew_pct", ascending=False)
                    if not crew_grp.empty:
                        cq_context += "     Crew breakdown (rolls run this shift):\n"
                        for _, crow in crew_grp.iterrows():
                            cq_context += (
                                f"       - Crew {int(crow['_Crew'])}: "
                                f"{crow['crew_pct']:.3f}% of crew roll length | "
                                f"{int(crow['cq_cnt']):,} defects\n"
                            )

    # ── 3. Downtime events ───────────────────────────────────────────────────
    dt_conditions = [f'"ShiftDate" = \'{safe_quote(shift_date_str)}\'']
    if shift_type:
        dt_conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')

    dt_sql = f"""
        SELECT "DTCode", "DTMinutes", "MtnDTMin", "ProdDTMin", "SchedDTMin",
               "Stop", "MachineCode", "Reason", "CreateSIMMWO", "Crew", "Ser_ID"
        FROM {TBL_DOWNTIME_EVENTS}
        WHERE {" AND ".join(dt_conditions)}
        ORDER BY "DTMinutes" DESC
        LIMIT 200
    """
    future_dt = executor.submit(pg_query, dt_sql)
    
    # ── 4. Work orders ───────────────────────────────────────────────────────
    # E shift spans midnight — check both the shift date and next date for WOs
    wo_sql = f"""
        SELECT "WORKORDERNUMBER", "DESCRIPTION", "LOCATION", "WOTYPE",
               "STARTDATE", "REMARKDESC_LONGDESCRIPTION"
        FROM {TBL_BMA_WORKORDERS}
        WHERE "STARTDATE" >= '{safe_quote(shift_date_str)}'
          AND "STARTDATE" <= '{safe_quote(next_date_str)}'
        ORDER BY "WOTYPE", "STARTDATE"
        LIMIT 50
    """
    future_wo = executor.submit(pg_query, wo_sql)
    
    # ── 5. Scrap totals ──────────────────────────────────────────────────────
    scrap_conditions = [f'"ShiftDate" = \'{safe_quote(shift_date_str)}\'']
    if shift_type:
        scrap_conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')

    scrap_sql = f"""
        SELECT "Crew", "Quality", "Ser_ID",
               "WgdBOSCableScrapKGs", "WgdRubberScrapKgs",
               "WgdCTNCTissueScrapKGs", "WgdCLTissueScrapKGs",
               "WgdEOSCableScrapKgs", "TotalScrapKGs", "Scrap_Sq_Meters"
        FROM {TBL_WGD_SCRAP}
        WHERE {" AND ".join(scrap_conditions)}
        LIMIT 100
    """
    future_scrap = executor.submit(pg_query, scrap_sql)
    

    df_crew  = future_crew.result()
    df_dt    = future_dt.result()
    df_wo    = future_wo.result()
    df_scrap = future_scrap.result()
    executor.shutdown(wait=False)

    crew_str = "Unknown"
    if not df_crew.empty:
        crews = df_crew["CrewNumber"].unique().tolist()
        crew_str = ", ".join([f"Crew {c}" for c in sorted(crews)])

    dt_context = ""
    if not df_dt.empty:
        total_dt    = int(df_dt["DTMinutes"].sum())
        total_mtn   = int(df_dt["MtnDTMin"].sum())
        total_prd   = int(df_dt["ProdDTMin"].sum())
        total_sched = int(df_dt["SchedDTMin"].sum())
        total_stops = int(df_dt["Stop"].sum())
        by_code     = (df_dt.groupby("DTCode")["DTMinutes"].sum()
                       .sort_values(ascending=False).head(8).to_dict())
        dt_context = (
            f"DOWNTIME:\n"
            f"  Total: {total_dt} min | Production: {total_prd} min | "
            f"Maintenance: {total_mtn} min | Scheduled: {total_sched} min | "
            f"Full Stops: {total_stops} min\n"
            f"  By code (top 8): {by_code}\n"
        )
        reasons = df_dt[df_dt["Reason"].notna()][["DTCode", "MachineCode", "Reason", "DTMinutes"]]
        if not reasons.empty:
            dt_context += f"  Event detail:\n{reasons.head(20).to_string(index=False, max_colwidth=60)}\n"  

    wo_context = ""
    if not df_wo.empty:
        wo_str = df_wo.to_string(index=False, max_colwidth=80)
        unplanned = int((df_wo["WOTYPE"] == "D").sum())
        planned   = int((df_wo["WOTYPE"] == "E").sum())
        wo_context = (
            f"WORK ORDERS ({len(df_wo)} total — "
            f"{unplanned} unplanned/breakdown, {planned} planned):\n"
            f"{wo_str}\n"
        )

    scrap_context = ""
    if not df_scrap.empty:
        total_scrap = df_scrap["TotalScrapKGs"].fillna(0).sum()
        total_sq_m  = df_scrap["Scrap_Sq_Meters"].fillna(0).sum()
        bos         = df_scrap["WgdBOSCableScrapKGs"].fillna(0).sum()
        eos         = df_scrap["WgdEOSCableScrapKgs"].fillna(0).sum()
        rubber      = df_scrap["WgdRubberScrapKgs"].fillna(0).sum()
        ctnc        = df_scrap["WgdCTNCTissueScrapKGs"].fillna(0).sum()
        cl          = df_scrap["WgdCLTissueScrapKGs"].fillna(0).sum()
        scrap_context = (
            f"SCRAP TOTALS:\n"
            f"  Total: {total_scrap:,.1f} kg | {total_sq_m:,.1f} sq meters\n"
            f"  BOS Cable: {bos:,.1f} kg | EOS Cable: {eos:,.1f} kg | "
            f"Rubber: {rubber:,.1f} kg | CTNC Tissue: {ctnc:,.1f} kg | "
            f"CL Tissue: {cl:,.1f} kg\n"
        )


    # ── Build LLM prompt ─────────────────────────────────────────────────────
    data_sections = "\n\n".join(filter(None, [
        series_context,
        cq_context,
        dt_context,
        wo_context,
        scrap_context,
    ]))

    if not data_sections.strip():
        return None, (
            f"No production data found for {shift_label}. "
            "The shift may be in the future, or the data hasn't been loaded yet."
        )

    try:
        explain_prompt = (
            build_system_context() +
            "You are a shift report assistant for the Metallic Calender at Michelin US2.\n"
            f"{DT_CODE_CONTEXT}\n"
            f"{MACHINE_CODE_CONTEXT}\n"
            f"{SCRAP_CONTEXT}\n\n"
            f"Generate a clear, structured shift summary for: **{shift_label}**\n"
            f"Crew on shift: {crew_str}\n\n"
            f"DATA:\n{data_sections}\n\n"
            "Format the summary with exactly these sections using markdown headers:\n\n"
            "**1. Shift Overview**\n"
            "  - Crew on shift, series run, which were completed vs still running\n\n"
            "**2. Quality**\n"
            "  - D Roll % for completed series and shift average (flag if below 95%)\n"
            "  - Top 3 CQ defects: show % of series length AND defect count for each\n"
            "  - For each CQ, show the crew breakdown — which crew contributed what % of their roll length\n"
            "  - Frame it as 'Crew X produced Y% of their rolls as CQ defect' not as a total\n\n"
            "**3. Downtime**\n"
            "  - Total time lost and breakdown by category (production/maintenance/scheduled)\n"
            "  - Top causes with minutes — use DT code descriptions where possible\n"
            "  - Call out any full machine stops\n\n"
            "**4. Maintenance**\n"
            "  - List work orders raised — distinguish unplanned (D) from planned (E)\n"
            "  - If none, state that explicitly\n\n"
            "**5. Scrap**\n"
            "  - Total KGs and sq meters\n"
            "  - Breakdown by scrap type\n\n"
            "Be concise and factual. "
            "Flag concerns clearly: D Roll below 95%, CQ defect % above normal, "
            "significant unplanned downtime, or unexpected work orders."
        )

        text = llm_complete(explain_prompt, purpose="shift_summary_report")
        return None, text

    except Exception as e:
        logger.error("Shift summary LLM failed: %s", e)
        return None, (
            f"Data collected for {shift_label} but error generating summary. "
            f"Raw: {series_context[:200]}"
        )

def dispatch_fault_lookup(params, user_input, memory, *,
    FAULT_VIEWER_URL,
    TBL_LEVEL2_MESSAGES,
    build_system_context,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """Query Level 2 messages for a scoped request, or redirect for broad queries."""

    if params.get("is_broad_query", False):
        return None, (
            "That is a broad query that could return a lot of data and slow things down. "
            f"For deeper analysis, use the Fault Printer Viewer app: {FAULT_VIEWER_URL}\n\n"
            "If you narrow it to a specific series, roll, or date, I can pull messages here."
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

    result_df = pg_query(sql)

    if keyword and not result_df.empty:
        result_df = result_df[result_df["Value"].str.contains(keyword, case=False, na=False)]

    if result_df.empty:
        scope_parts = []
        if series_id:
            scope_parts.append(f"series {series_id}")
        if roll_num is not None:
            scope_parts.append(f"roll {roll_num}")
        if keyword:
            scope_parts.append(f"containing '{keyword}'")
        scope = " ".join(scope_parts) or "the specified filters"
        return None, f"No Level 2 messages found for {scope}."

    total_found = len(result_df)
    result_str = result_df.head(50).to_string(index=False, max_colwidth=100)

    try:
        explain_prompt = (
            build_system_context() +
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

        text = llm_complete(explain_prompt, purpose="fault_summary")
        return None, text

    except Exception as e:
        logger.error("Fault summary LLM failed: %s", e)
        return None, f"Messages found ({total_found} rows) but error formatting response."

def dispatch_cq20_detail(params, user_input, memory, *,
    CQ_REPORT_URL,
    FAULT_VIEWER_URL,
    TBL_CQ20_DETAIL,
    build_system_context,
    get_data,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """Query CQ20 event-level detail for a specific series/roll."""
    df_series, df_roll, column_maps = get_data()

    if params.get("is_broad_query", False):
        return None, (
            "That query could pull a very large number of CQ20 events. "
            f"For broader analysis use Fault Printer Viewer ({FAULT_VIEWER_URL}) "
            f"or CQ Series Report ({CQ_REPORT_URL}).\n\n"
            "If you narrow it to a specific series or roll, I can show the events here."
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

    result_df = pg_query(sql)

    if result_df.empty:
        scope = f"series {series_id}" if series_id else "the specified filters"
        return None, f"No CQ20 events found for {scope}."

    # Edge-roll caveat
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
        explain_prompt = (
            build_system_context() +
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

        text = llm_complete(explain_prompt, purpose="cq20_summary")
        return None, text + caveat

    except Exception as e:
        logger.error("CQ20 summary LLM failed: %s", e)
        return None, f"CQ20 events found ({total_found} rows) but error formatting response."

def dispatch_rubber_lookup(params, user_input, memory, *,
    TBL_RUBBER_PALLETS,
    build_system_context,
    llm_complete,
    pg_query,
    safe_quote,
    logger,
):
    """Query rubber pallet consumption info."""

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

    result_df = pg_query(sql)

    if result_df.empty:
        scope = f"series {series_id}" if series_id else "the specified filters"
        return None, f"No rubber pallet records found for {scope}."

    total_found = len(result_df)
    result_str = result_df.head(60).to_string(index=False)
    quality_counts = result_df["Rub_Quality_Scanned"].value_counts().to_dict()
    group_counts = result_df["Group_Num"].value_counts().to_dict()
    unique_pallets = result_df["Pallet_Num"].nunique()

    try:
        explain_prompt = (
            build_system_context() +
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

        text = llm_complete(explain_prompt, purpose="rubber_summary")
        return None, text

    except Exception as e:
        logger.error("Rubber summary LLM failed: %s", e)
        return None, f"Rubber data found ({total_found} rows) but error formatting response."
