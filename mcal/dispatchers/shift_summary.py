"""
mcal/dispatchers/shift_summary.py
===================================
Handles SHIFT_SUMMARY bucket — comprehensive shift production recap.

Pulls from five data sources in parallel:
  1. Crew on shift      (TBL_SHIFT_CALENDAR)
  2. Series active      (df_series / df_roll in memory)
  3. Downtime events    (TBL_DOWNTIME_EVENTS)
  4. Work orders        (TBL_BMA_WORKORDERS)
  5. Scrap totals       (TBL_WGD_SCRAP)
"""

import logging
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from core.llm_client import llm_complete
from core.sql_utils import pg_query, safe_quote, build_where_clause
from mcal.config import (
    TBL_SHIFT_CALENDAR, TBL_DOWNTIME_EVENTS,
    TBL_BMA_WORKORDERS, TBL_WGD_SCRAP, PG_CONNECTION,
    OVERALL_CQ20_TARGET,
)
from mcal.bot_context import build_system_context
from mcal.prompts.reference_data import DT_CODE_CONTEXT, MACHINE_CODE_CONTEXT, SCRAP_CONTEXT
from mcal.data_loader import get_data

logger = logging.getLogger("app.mcal.dispatchers.shift_summary")


def dispatch_shift_summary(params: dict, user_input: str, memory: list) -> tuple:
    """Returns (None, response_text)."""

    # ── Ambiguity gate ────────────────────────────────────────────────────
    if params.get("is_ambiguous"):
        d = params.get("date_start", "")
        hint = f" for {d}" if d else ""
        return None, (
            f"When you say that{hint}, do you mean:\n\n"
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

    # ── Build shift window ────────────────────────────────────────────────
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
        shift_end_dt   = next_day.replace(hour=7,  minute=30, second=0)
        next_date_str  = next_day.strftime("%Y-%m-%d")
        shift_label    = (
            f"Evening Shift (E) — {shift_date_str} 19:30 → "
            f"{next_date_str} 07:30"
        )

    else:
        shift_start_dt = shift_date.replace(hour=7,  minute=30, second=0)
        next_day       = shift_date + timedelta(days=1)
        shift_end_dt   = next_day.replace(hour=7,  minute=30, second=0)
        next_date_str  = next_day.strftime("%Y-%m-%d")
        shift_label    = f"Full Day — {shift_date_str} (both shifts)"
        shift_type     = None

    logger.info(
        "Shift summary: %s | window: %s → %s",
        shift_label, shift_start_dt, shift_end_dt
    )

    # ── Fire parallel SQL queries ─────────────────────────────────────────
    crew_conditions = [f'"OriginalDate" = \'{safe_quote(shift_date_str)}\'']
    if shift_type:
        cal_shift = "Night" if shift_type == "E" else "Day"
        crew_conditions.append(f'"ShiftType" = \'{safe_quote(cal_shift)}\'')

    crew_sql = f"""
        SELECT "OriginalDate", "ShiftType", "ShiftStart", "ShiftEnd", "CrewNumber"
        FROM {TBL_SHIFT_CALENDAR}
        WHERE {build_where_clause(crew_conditions)}
        ORDER BY "ShiftStart" LIMIT 10
    """

    dt_conditions = [f'"ShiftDate" = \'{safe_quote(shift_date_str)}\'']
    if shift_type:
        dt_conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')

    dt_sql = f"""
        SELECT "DTCode", "DTMinutes", "MtnDTMin", "ProdDTMin", "SchedDTMin",
               "Stop", "MachineCode", "Reason", "CreateSIMMWO", "Crew", "Ser_ID"
        FROM {TBL_DOWNTIME_EVENTS}
        WHERE {build_where_clause(dt_conditions)}
        ORDER BY "DTMinutes" DESC LIMIT 200
    """

    wo_sql = f"""
        SELECT "WORKORDERNUMBER", "DESCRIPTION", "LOCATION", "WOTYPE",
               "STARTDATE", "REMARKDESC_LONGDESCRIPTION"
        FROM {TBL_BMA_WORKORDERS}
        WHERE "STARTDATE" >= '{safe_quote(shift_date_str)}'
          AND "STARTDATE" <= '{safe_quote(next_date_str)}'
        ORDER BY "WOTYPE", "STARTDATE" LIMIT 50
    """

    scrap_conditions = [f'"ShiftDate" = \'{safe_quote(shift_date_str)}\'']
    if shift_type:
        scrap_conditions.append(f'"Shift" = \'{safe_quote(shift_type)}\'')

    scrap_sql = f"""
        SELECT "Crew", "Quality", "Ser_ID",
               "WgdBOSCableScrapKGs", "WgdRubberScrapKgs",
               "WgdCTNCTissueScrapKGs", "WgdCLTissueScrapKGs",
               "WgdEOSCableScrapKgs", "TotalScrapKGs", "Scrap_Sq_Meters"
        FROM {TBL_WGD_SCRAP}
        WHERE {build_where_clause(scrap_conditions)} LIMIT 100
    """

    with ThreadPoolExecutor(max_workers=4) as executor:
        future_crew  = executor.submit(pg_query, crew_sql,  PG_CONNECTION)
        future_dt    = executor.submit(pg_query, dt_sql,    PG_CONNECTION)
        future_wo    = executor.submit(pg_query, wo_sql,    PG_CONNECTION)
        future_scrap = executor.submit(pg_query, scrap_sql, PG_CONNECTION)

        # Series data from cache (no SQL needed)
        df_series, df_roll, column_maps = get_data()
        active, completed, in_progress  = _get_series_in_shift(
            shift_start_dt, shift_end_dt, df_series
        )

        df_crew  = future_crew.result()
        df_dt    = future_dt.result()
        df_wo    = future_wo.result()
        df_scrap = future_scrap.result()

    # ── Build context strings ─────────────────────────────────────────────
    crew_str        = _build_crew_str(df_crew)
    series_context  = _build_series_context(
        active, completed, in_progress,
        shift_start_dt, shift_end_dt,
        df_roll, column_maps
    )
    cq_context      = _build_cq_context(
        active, shift_start_dt, shift_end_dt,
        df_roll, column_maps
    )
    dt_context      = _build_dt_context(df_dt)
    wo_context      = _build_wo_context(df_wo)
    scrap_context   = _build_scrap_context(df_scrap)

    data_sections = "\n\n".join(filter(None, [
        series_context, cq_context, dt_context, wo_context, scrap_context
    ]))

    if not data_sections.strip():
        return None, (
            f"No production data found for {shift_label}. "
            "The shift may be in the future or data hasn't loaded yet."
        )

    # ── LLM summary ──────────────────────────────────────────────────────
    prompt = (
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
        "  - D Roll % for completed series and shift average (flag if below 91%)\n"
        "  - Top 3 CQ defects: show % of series length AND defect count for each\n"
        "  - For each CQ, show the crew breakdown — which crew contributed what % of their roll length\n"
        "  - Frame it as 'Crew X produced Y% of their rolls as CQ defect' not as a total\n\n"
        "**3. Downtime**\n"
        "  - Total time lost and breakdown by category (production/maintenance/scheduled)\n"
        "  - List each downtime event as: '[Code] [Full Description] — [X] min | Machine: [code]\n"
        "  - If the operator entered a Reason comment, include it on the same line after a dash\n"
        "  - Example: 'D11 Mechanical Breakdown — 45 min | ZPMC06 | Reason: camera bracket broke'\n"
        "  - Call out any full machine stops and whether BMA WOs were raised\n\n"
        "**4. Maintenance**\n"
        "  - List work orders raised — distinguish unplanned (D) from planned (E)\n"
        "  - If none, state that explicitly\n\n"
        "**5. Scrap**\n"
        "  - Total KGs and sq meters\n"
        "  - Breakdown by scrap type\n\n"
        "Be concise and factual. "
        "Flag concerns clearly: D Roll below 91%, CQ defect % above normal, "
        "significant unplanned downtime, or unexpected work orders."
    )

    try:
        return None, llm_complete(prompt, purpose="shift_summary_report")
    except Exception as e:
        logger.error("Shift summary LLM failed: %s", e)
        return None, (
            f"Data collected for {shift_label} but error generating summary."
        )


# ── Helper functions ──────────────────────────────────────────────────────

def _get_series_in_shift(shift_start_dt, shift_end_dt, df_series):
    """Find series active during a shift window."""
    if df_series.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    df = df_series.sort_values("DateMfg").reset_index(drop=True).copy()
    df["_SeriesEnd"] = df["DateMfg"].shift(-1)

    shift_start = pd.Timestamp(shift_start_dt)
    shift_end   = pd.Timestamp(shift_end_dt)

    active_mask = (
        (df["DateMfg"] < shift_end) &
        (df["_SeriesEnd"].isna() | (df["_SeriesEnd"] > shift_start))
    )
    active = df[active_mask].copy()

    if active.empty:
        return active, pd.DataFrame(), pd.DataFrame()

    completed   = active[
        active["_SeriesEnd"].notna() & (active["_SeriesEnd"] <= shift_end)
    ].copy()
    in_progress = active[
        active["_SeriesEnd"].isna() | (active["_SeriesEnd"] > shift_end)
    ].copy()

    return active, completed, in_progress


def _get_rolls_in_shift(shift_start_dt, shift_end_dt, df_roll):
    """Find rolls active during a shift window."""
    if df_roll.empty:
        return pd.DataFrame()

    df = df_roll.sort_values(["Ser_ID", "DateMfg"]).reset_index(drop=True).copy()
    df["_RollEnd"] = df.groupby("Ser_ID")["DateMfg"].shift(-1)

    shift_start = pd.Timestamp(shift_start_dt)
    shift_end   = pd.Timestamp(shift_end_dt)

    active_mask = (
        (df["DateMfg"] < shift_end) &
        (df["_RollEnd"].isna() | (df["_RollEnd"] > shift_start))
    )
    return df[active_mask].copy()


def _build_crew_str(df_crew: pd.DataFrame) -> str:
    if df_crew.empty:
        return "Unknown"
    crews = df_crew["CrewNumber"].unique().tolist()
    return ", ".join(f"Crew {c}" for c in sorted(crews))


def _build_series_context(active, completed, in_progress,
                          shift_start_dt, shift_end_dt,
                          df_roll, column_maps) -> str:
    if active.empty:
        return ""

    completed_ids = set(completed["Ser_ID"].tolist())
    lines = ["SERIES RUN THIS SHIFT:"]

    for _, row in active.iterrows():
        ser_id    = row["Ser_ID"]
        family    = str(row.get("Family", "N/A")).strip()
        total_len = float(row.get("TotalLength", 0) or 0)
        d_pct     = float(row.get("DRollPercent", 0) or 0)
        status    = "COMPLETED" if ser_id in completed_ids else "IN PROGRESS"
        lines.append(
            f"  {ser_id} | Family {family} | "
            f"{int(total_len):,} m | D Roll: {d_pct:.1f}% | {status}"
        )

    avg_d = float(active["DRollPercent"].mean())
    lines.append(f"  Overall avg D Roll %: {avg_d:.1f}%")

    if not completed.empty:
        avg_d_comp = float(completed["DRollPercent"].mean())
        lines.append(f"  Completed series avg D Roll %: {avg_d_comp:.1f}%")

    return "\n".join(lines)


def _build_cq_context(active, shift_start_dt, shift_end_dt,
                      df_roll, column_maps) -> str:
    if active.empty:
        return ""

    all_cq_codes     = column_maps["all_cq_codes"]
    cq_to_ser_length = column_maps["cq_to_ser_length"]
    cq_to_ser_count  = column_maps["cq_to_ser_count"]
    cq_to_roll_length = column_maps.get("cq_to_roll_length", {})
    cq_to_roll_count  = column_maps.get("cq_to_roll_count", {})

    total_len_all = float(active["TotalLength"].fillna(0).sum())
    shift_rolls   = _get_rolls_in_shift(shift_start_dt, shift_end_dt, df_roll)
    if not shift_rolls.empty:
        shift_rolls = shift_rolls[shift_rolls["Ser_ID"].isin(active["Ser_ID"])]

    cq_rows = []
    for code in all_cq_codes:
        len_col   = cq_to_ser_length.get(code)
        count_col = cq_to_ser_count.get(code)
        if not len_col or len_col not in active.columns:
            continue
        raw_len = float(active[len_col].fillna(0).sum())
        count   = int(active[count_col].fillna(0).sum()) if count_col and count_col in active.columns else 0
        pct     = (raw_len / total_len_all * 100) if total_len_all > 0 else 0
        if pct > 0:
            cq_rows.append({"code": code, "pct": pct, "count": count, "length": raw_len})

    # Drop CQ120/CQ220 if Total_CQ20 present
    if any(r["code"] == "Total_CQ20" for r in cq_rows):
        cq_rows = [r for r in cq_rows if r["code"] not in ("CQ120", "CQ220")]

    cq_rows.sort(key=lambda x: -x["pct"])
    top3 = cq_rows[:3]
    if not top3:
        return ""

    lines = ["TOP 3 CQ DEFECTS (by % of series length):"]
    for i, r in enumerate(top3, 1):
        lines.append(
            f"  {i}. {r['code']}: {r['pct']:.3f}% | "
            f"{r['count']:,} defects | {r['length']:,.0f} m"
        )

        # Crew breakdown from rolls
        roll_len_col   = cq_to_roll_length.get(r["code"])
        roll_count_col = cq_to_roll_count.get(r["code"])
        if (
            not shift_rolls.empty
            and roll_len_col and roll_len_col in shift_rolls.columns
            and "Roll Length" in shift_rolls.columns
        ):
            crew_grp = (
                shift_rolls.groupby("_Crew")
                .agg(
                    cq_len=(roll_len_col, "sum"),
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
                lines.append("     Crew breakdown:")
                for _, crow in crew_grp.iterrows():
                    lines.append(
                        f"       Crew {int(crow['_Crew'])}: "
                        f"{crow['crew_pct']:.3f}% of crew roll length"
                    )

    return "\n".join(lines)


def _build_dt_context(df_dt: pd.DataFrame) -> str:
    if df_dt.empty:
        return ""

    total_dt    = int(df_dt["DTMinutes"].sum())
    total_mtn   = int(df_dt["MtnDTMin"].sum())
    total_prd   = int(df_dt["ProdDTMin"].sum())
    total_sched = int(df_dt["SchedDTMin"].sum())
    total_stops = int(df_dt["Stop"].sum())
    by_code     = (
        df_dt.groupby("DTCode")["DTMinutes"].sum()
        .sort_values(ascending=False).head(8).to_dict()
    )
    lines = [
        "DOWNTIME:",
        f"  Total: {total_dt} min | Production: {total_prd} min | "
        f"Maintenance: {total_mtn} min | Scheduled: {total_sched} min | "
        f"Full Stops: {total_stops} min",
        f"  By code (top 8): {by_code}",
    ]

    reasons = df_dt[df_dt["Reason"].notna()][
        ["DTCode", "MachineCode", "Reason", "DTMinutes"]
    ]
    if not reasons.empty:
        lines.append(
            f"  Event detail:\n"
            f"{reasons.head(20).to_string(index=False, max_colwidth=60)}"
        )

    return "\n".join(lines)


def _build_wo_context(df_wo: pd.DataFrame) -> str:
    if df_wo.empty:
        return ""

    unplanned = int((df_wo["WOTYPE"] == "D").sum())
    planned   = int((df_wo["WOTYPE"] == "E").sum())
    wo_str    = df_wo.to_string(index=False, max_colwidth=80)
    return (
        f"WORK ORDERS ({len(df_wo)} total — "
        f"{unplanned} unplanned/breakdown, {planned} planned):\n"
        f"{wo_str}"
    )


def _build_scrap_context(df_scrap: pd.DataFrame) -> str:
    if df_scrap.empty:
        return ""

    total_scrap = df_scrap["TotalScrapKGs"].fillna(0).sum()
    total_sq_m  = df_scrap["Scrap_Sq_Meters"].fillna(0).sum()
    bos         = df_scrap["WgdBOSCableScrapKGs"].fillna(0).sum()
    eos         = df_scrap["WgdEOSCableScrapKgs"].fillna(0).sum()
    rubber      = df_scrap["WgdRubberScrapKgs"].fillna(0).sum()
    ctnc        = df_scrap["WgdCTNCTissueScrapKGs"].fillna(0).sum()
    cl          = df_scrap["WgdCLTissueScrapKGs"].fillna(0).sum()

    return (
        f"SCRAP TOTALS:\n"
        f"  Total: {total_scrap:,.1f} kg | {total_sq_m:,.1f} sq meters\n"
        f"  BOS Cable: {bos:,.1f} kg | EOS Cable: {eos:,.1f} kg | "
        f"Rubber: {rubber:,.1f} kg | CTNC: {ctnc:,.1f} kg | CL: {cl:,.1f} kg"
    )