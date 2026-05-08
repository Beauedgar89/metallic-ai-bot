import json


def _sq(value):
    return str(value).replace("'", "''")


def dispatch_shift_lookup(params, user_input, memory, pg_query, get_llm, table, web_url):
    _ = memory
    series_id = params.get("series_id")
    if not series_id:
        return None, "I need a series ID to find shift notes."

    query = f"""
        SELECT "series_id", "crew_num", "comment_text", "entry_dt"
        FROM {table}
        WHERE "series_id" = '{series_id}'
        ORDER BY "entry_dt" DESC
        LIMIT 100
    """
    df = pg_query(query)
    if df.empty:
        return None, f"No shift notes found for series {series_id}."

    rows = []
    for _, r in df.iterrows():
        rows.append(
            {
                "series_id": int(r.get("series_id", 0) or 0),
                "crew_num": r.get("crew_num"),
                "entry_dt": str(r.get("entry_dt", "")),
                "comment_text": str(r.get("comment_text", ""))[:2000],
            }
        )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(f"Summarize shift notes for this question. Q: {user_input} Rows: {json.dumps(rows)}")
    text = c.execute().text.strip()
    return None, f"{text}\n\nSource: {web_url}"


def dispatch_maintenance_lookup(params, user_input, memory, pg_query, get_llm, table, web_url):
    _ = memory
    series_id = params.get("series_id")
    if not series_id:
        return None, "I need a series ID to look up maintenance records."

    query = f"""
        SELECT "series_id", "dt", "maintenance_type", "detail"
        FROM {table}
        WHERE "series_id" = '{series_id}'
        ORDER BY "dt" DESC
        LIMIT 200
    """
    df = pg_query(query)
    if df.empty:
        return None, f"No maintenance entries found for series {series_id}."

    rows = []
    for _, r in df.iterrows():
        rows.append(
            {
                "series_id": int(r.get("series_id", 0) or 0),
                "dt": str(r.get("dt", "")),
                "maintenance_type": str(r.get("maintenance_type", "")),
                "detail": str(r.get("detail", ""))[:2000],
            }
        )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(
        f"Summarize maintenance records for the question: {user_input}\nRows: {json.dumps(rows)}"
    )
    text = c.execute().text.strip()
    return None, f"{text}\n\nSource: {web_url}"


def dispatch_fault_lookup(params, user_input, memory, pg_query, get_llm, table, web_url):
    _ = memory
    series_id = params.get("series_id")
    keyword = (params.get("keyword") or "").strip()
    if not series_id:
        return None, "I need a series ID to look up faults."

    where_extra = ""
    if keyword:
        safe_kw = keyword.replace("'", "''")
        where_extra = f" AND COALESCE(\"fault_text\", '') ILIKE '%{safe_kw}%'"

    query = f"""
        SELECT "series_id", "event_dt", "fault_text", "fault_code"
        FROM {table}
        WHERE "series_id" = '{series_id}' {where_extra}
        ORDER BY "event_dt" DESC
        LIMIT 200
    """
    df = pg_query(query)
    if df.empty:
        return None, f"No fault records found for series {series_id}."

    rows = []
    for _, r in df.iterrows():
        rows.append(
            {
                "series_id": int(r.get("series_id", 0) or 0),
                "event_dt": str(r.get("event_dt", "")),
                "fault_code": str(r.get("fault_code", "")),
                "fault_text": str(r.get("fault_text", ""))[:2000],
            }
        )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(f"Answer the question using these fault rows.\nQ: {user_input}\nRows: {json.dumps(rows)}")
    text = c.execute().text.strip()
    return None, f"{text}\n\nSource: {web_url}"


def dispatch_cq20_detail(params, user_input, memory, pg_query, get_llm, table, web_url):
    _ = memory
    series_id = params.get("series_id")
    cq20_type = (params.get("cq20_type") or "").strip()
    if not series_id:
        return None, "I need a series ID to find CQ20 details."

    where_type = ""
    if cq20_type:
        safe_type = cq20_type.replace("'", "''")
        where_type = f" AND COALESCE(\"cq20_type\", '') ILIKE '%{safe_type}%'"

    query = f"""
        SELECT "series_id", "dt", "cq20_type", "cq20_detail"
        FROM {table}
        WHERE "series_id" = '{series_id}' {where_type}
        ORDER BY "dt" DESC
        LIMIT 200
    """
    df = pg_query(query)
    if df.empty:
        return None, f"No CQ20 detail records found for series {series_id}."

    rows = []
    for _, r in df.iterrows():
        rows.append(
            {
                "series_id": int(r.get("series_id", 0) or 0),
                "dt": str(r.get("dt", "")),
                "cq20_type": str(r.get("cq20_type", "")),
                "cq20_detail": str(r.get("cq20_detail", ""))[:2000],
            }
        )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(
        f"Summarize CQ20 detail records for the user's question.\nQ: {user_input}\nRows: {json.dumps(rows)}"
    )
    text = c.execute().text.strip()
    return None, f"{text}\n\nSource: {web_url}"


def dispatch_rubber_lookup(params, user_input, memory, pg_query, get_llm, table, web_url):
    _ = memory
    series_id = params.get("series_id")
    quality = (params.get("rubber_quality") or "").strip()
    group_num = params.get("group_num")
    if not series_id:
        return None, "I need a series ID to find rubber records."

    filters = [f"\"series_id\" = '{series_id}'"]
    if quality:
        safe_quality = quality.replace("'", "''")
        filters.append(f"COALESCE(\"quality\", '') ILIKE '%{safe_quality}%'")
    if group_num is not None:
        try:
            filters.append(f"\"group_num\" = {int(group_num)}")
        except Exception:
            pass

    where_clause = " AND ".join(filters)
    query = f"""
        SELECT "series_id", "dt", "group_num", "quality", "notes"
        FROM {table}
        WHERE {where_clause}
        ORDER BY "dt" DESC
        LIMIT 200
    """
    df = pg_query(query)
    if df.empty:
        return None, f"No rubber records found for series {series_id}."

    rows = []
    for _, r in df.iterrows():
        rows.append(
            {
                "series_id": int(r.get("series_id", 0) or 0),
                "dt": str(r.get("dt", "")),
                "group_num": r.get("group_num"),
                "quality": str(r.get("quality", "")),
                "notes": str(r.get("notes", ""))[:2000],
            }
        )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(f"Answer the question using these rubber rows.\nQ: {user_input}\nRows: {json.dumps(rows)}")
    text = c.execute().text.strip()
    return None, f"{text}\n\nSource: {web_url}"


def dispatch_downtime_lookup(
    params,
    user_input,
    memory,
    pg_query,
    get_llm,
    events_table,
    shift_table,
    scrap_table,
    web_url,
):
    _ = memory
    if params.get("is_broad_query", False):
        return None, "Please narrow the downtime request to series, date range, crew, machine, or DT code."

    series_id = params.get("series_id")
    crew = params.get("crew_num")
    d_start = params.get("date_start")
    d_end = params.get("date_end")
    dtcode = params.get("dtcode")
    machine = params.get("location")
    shift_type = params.get("shift_type")
    query_level = (params.get("query_level") or "event").lower()

    conditions = []
    if series_id:
        conditions.append(f'TRIM("Ser_ID") = \'{_sq(series_id)}\'')
    if crew:
        try:
            conditions.append(f'"Crew" = {int(crew)}')
        except Exception:
            pass
    if d_start:
        conditions.append(f'"ShiftDate" >= \'{_sq(d_start)}\'')
    if d_end:
        conditions.append(f'"ShiftDate" <= \'{_sq(d_end)} 23:59:59\'')
    if dtcode:
        conditions.append(f'"DTCode" = \'{_sq(dtcode)}\'')
    if machine:
        conditions.append(f'"MachineCode" = \'{_sq(machine)}\'')
    if shift_type:
        conditions.append(f'"Shift" = \'{_sq(shift_type)}\'')

    if not conditions:
        return None, "I need at least series/date/crew/machine/DT code to look up downtime."

    where_clause = " AND ".join(conditions)

    if query_level == "shift":
        sql = f"""
            SELECT "ShiftDate", "Ser_ID", "Shift", "Crew",
                   "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
                   "QCMin", "CreelChanges"
            FROM {shift_table}
            WHERE {where_clause}
            ORDER BY "ShiftDate" DESC
            LIMIT 200
        """
        df = pg_query(sql)
        if df.empty:
            return None, "No shift downtime records found for those filters."
        rows = df.head(80).to_dict(orient="records")
        prompt = (
            f"Summarize shift-level downtime for the user question.\\nQ: {user_input}\\n"
            f"Rows: {json.dumps(rows)}"
        )
    else:
        sql = f"""
            SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "DTCode",
                   "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin",
                   "Stop", "MachineCode", "Reason", "CreateSIMMWO"
            FROM {events_table}
            WHERE {where_clause}
            ORDER BY "DTMinutes" DESC, "ShiftDate" DESC
            LIMIT 300
        """
        df = pg_query(sql)
        if df.empty:
            return None, "No downtime events found for those filters."

        scrap_sql = f"""
            SELECT "ShiftDate", "Shift", "Crew", "Ser_ID", "TotalScrapKGs", "Scrap_Sq_Meters"
            FROM {scrap_table}
            WHERE {where_clause}
            LIMIT 200
        """
        df_scrap = pg_query(scrap_sql)
        scrap_rows = df_scrap.head(60).to_dict(orient="records") if not df_scrap.empty else []
        rows = df.head(80).to_dict(orient="records")
        prompt = (
            f"Summarize downtime events for the user question.\\nQ: {user_input}\\n"
            f"Downtime rows: {json.dumps(rows)}\\nScrap rows: {json.dumps(scrap_rows)}"
        )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(prompt)
    text = c.execute().text.strip()
    return None, f"{text}\\n\\nSource: {web_url}"


def dispatch_scrap_lookup(params, user_input, memory, pg_query, get_llm, scrap_table, web_url):
    _ = memory
    series_id = params.get("series_id")
    crew = params.get("crew_num")
    d_start = params.get("date_start")
    d_end = params.get("date_end")
    quality = params.get("rubber_quality")

    cond = []
    if series_id:
        cond.append(f'TRIM("Ser_ID") = \'{_sq(series_id)}\'')
    if crew:
        try:
            cond.append(f'"Crew" = {int(crew)}')
        except Exception:
            pass
    if d_start:
        cond.append(f'"ShiftDate" >= \'{_sq(d_start)}\'')
    if d_end:
        cond.append(f'"ShiftDate" <= \'{_sq(d_end)} 23:59:59\'')
    if quality:
        cond.append(f'COALESCE("Quality", \'\') ILIKE \'%{_sq(quality)}%\'')

    if not cond:
        return None, "Please include series/date/crew/quality to look up scrap."

    where_clause = " AND ".join(cond)
    sql = f"""
        SELECT "ShiftDate", "Shift", "Crew", "Quality", "Ser_ID",
               "WgdBOSCableScrapKGs", "WgdRubberScrapKgs", "WgdCTNCTissueScrapKGs",
               "WgdCLTissueScrapKGs", "WgdEOSCableScrapKgs", "TotalScrapKGs", "Scrap_Sq_Meters"
        FROM {scrap_table}
        WHERE {where_clause}
        LIMIT 250
    """
    df = pg_query(sql)
    if df.empty:
        return None, "No scrap records found for those filters."

    rows = df.head(80).to_dict(orient="records")
    llm = get_llm()
    c = llm.new_completion()
    c.with_message(
        f"Summarize scrap for the user question. Q: {user_input} Rows: {json.dumps(rows)}"
    )
    text = c.execute().text.strip()
    return None, f"{text}\\n\\nSource: {web_url}"


def dispatch_shift_summary(
    params,
    user_input,
    memory,
    pg_query,
    get_llm,
    shift_table,
    events_table,
    scrap_table,
    web_url,
):
    _ = memory
    shift_date = params.get("date_start")
    shift_type = params.get("shift_type")
    if not shift_date:
        return None, "Please include a date for shift summary (for example: yesterday, 2026-05-01)."

    shift_cond = [f'"ShiftDate" >= \'{_sq(shift_date)}\'']
    if shift_type:
        shift_cond.append(f'"Shift" = \'{_sq(shift_type)}\'')
    where_clause = " AND ".join(shift_cond)

    sql_shift = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "DTMinutes", "ProdDTMin", "MtnDTMin", "SchedDTMin"
        FROM {shift_table}
        WHERE {where_clause}
        ORDER BY "ShiftDate" DESC
        LIMIT 120
    """
    sql_events = f"""
        SELECT "ShiftDate", "Ser_ID", "Shift", "Crew", "DTCode", "DTMinutes", "MachineCode", "Reason"
        FROM {events_table}
        WHERE {where_clause}
        ORDER BY "DTMinutes" DESC
        LIMIT 150
    """
    sql_scrap = f"""
        SELECT "ShiftDate", "Shift", "Crew", "Ser_ID", "TotalScrapKGs", "Scrap_Sq_Meters"
        FROM {scrap_table}
        WHERE {where_clause}
        LIMIT 120
    """

    df_shift = pg_query(sql_shift)
    df_events = pg_query(sql_events)
    df_scrap = pg_query(sql_scrap)
    if df_shift.empty and df_events.empty and df_scrap.empty:
        return None, "No data found for that shift scope."

    prompt = (
        "Create a concise shift summary with sections: Shift Overview, Downtime, Scrap, Risks.\\n"
        f"Question: {user_input}\\n"
        f"Shift rows: {json.dumps(df_shift.head(60).to_dict(orient='records'))}\\n"
        f"Downtime rows: {json.dumps(df_events.head(80).to_dict(orient='records'))}\\n"
        f"Scrap rows: {json.dumps(df_scrap.head(60).to_dict(orient='records'))}"
    )

    llm = get_llm()
    c = llm.new_completion()
    c.with_message(prompt)
    text = c.execute().text.strip()
    return None, f"{text}\\n\\nSource: {web_url}"
