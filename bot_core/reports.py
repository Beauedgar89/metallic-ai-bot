import pandas as pd


def dispatch_standard(
    params,
    df_series,
    df_roll,
    column_maps,
    apply_filters,
    period_label,
    filter_rolls,
    build_bar_chart,
    build_cq20_target_chart,
    crew_summary_str,
    overall_cq20_target,
):
    """Filter data, pick the most relevant chart, return figure + summary bullets."""

    report_type = params["report_type"]
    cq_codes = params["cq_codes"]
    years = params["years"] or None
    months = params["months"] or None
    crews = params["crews"] or None
    families = params["families"] or None
    series_id = params.get("series_id")

    cq_to_ser_count = column_maps["cq_to_ser_count"]
    cq_to_ser_length = column_maps["cq_to_ser_length"]
    all_cq_codes = column_maps["all_cq_codes"]
    cq_to_roll_count = column_maps["cq_to_roll_count"]
    cq_to_roll_length = column_maps["cq_to_roll_length"]

    filtered = apply_filters(df_series, years, months, crews, families)

    if filtered.empty:
        return None, "No data found for the selected filters."

    period = period_label(years or [], months or [])
    total_length = filtered["TotalLength"].sum()
    total_series = filtered["Ser_ID"].nunique()

    filtered_rolls = filter_rolls(
        df_roll,
        ser_ids=filtered["Ser_ID"].unique(),
        years=years,
        months=months,
        crews=crews,
        families=families,
    )

    if report_type == "series":
        series_data = filtered[filtered["Ser_ID"] == series_id]
        if series_data.empty:
            series_data = df_series[df_series["Ser_ID"] == series_id]
        if series_data.empty:
            return None, f"Series {series_id} not found in the data."

        row = series_data.iloc[0]
        ser_length = float(row.get("TotalLength", 1) or 1)
        candidate = cq_codes if cq_codes else all_cq_codes

        length_rows = []
        for code in candidate:
            count_col = cq_to_ser_count.get(code)
            len_col = cq_to_ser_length.get(code)
            if not count_col or count_col not in row.index:
                continue
            count = int(row.get(count_col, 0) or 0)
            raw = float(row.get(len_col, 0) or 0) if len_col and len_col in row.index else 0
            if count > 0 and raw > 0:
                length_rows.append({"CQ": code, "Pct_Length": round(raw / ser_length * 100, 2), "Raw_Length": raw})

        family_val = str(row.get("Family", "N/A")).strip()
        crew_str = crew_summary_str(row)
        pct_d = float(row.get("DRollPercent", 0) or 0)
        cq20_pct = float(row.get("TotCQ20SerLenPerc", 0) or 0)
        cq20_tgt = float(row.get("CQ20_Target_%", 0) or 0)

        fig = build_bar_chart(
            pd.DataFrame(length_rows),
            title=f"CQ Defect Length - Series {series_id}",
            subtitle=f"Family {family_val}  |  {crew_str}  |  {int(ser_length):,} m",
            y_label="% of Series Length",
        )
        d_icon = "OK" if pct_d > 95 else "WARN"
        cq20_icon = "OK" if cq20_pct <= cq20_tgt else "WARN"
        summary = (
            f"Series {series_id} - Family {family_val}, {crew_str}, {int(row.get('NumberofRolls', 0) or 0)} rolls\n\n"
            f"- D Roll %: {pct_d:.1f}% {d_icon}\n\n"
            f"- CQ20 %: {cq20_pct:.3f}% vs target {cq20_tgt:.3f}% {cq20_icon}"
        )
        return fig, summary

    if report_type == "cq_focus":
        cq_code = cq_codes[0] if cq_codes else "Total_CQ20"
        count_col = cq_to_ser_count.get(cq_code)
        length_col = cq_to_ser_length.get(cq_code)

        if not count_col or count_col not in filtered.columns:
            return None, f"No data columns found for {cq_code}."

        total_count = int(filtered[count_col].fillna(0).sum())
        total_cq_len = float(filtered[length_col].fillna(0).sum()) if length_col in filtered.columns else 0
        overall_pct = (total_cq_len / total_length * 100) if total_length > 0 else 0

        if cq_code == "Total_CQ20" and not crews and not families:
            fig = build_cq20_target_chart(
                filtered,
                title="Total CQ20 % vs Overall Target - By Series",
                subtitle=period,
                overall_target=overall_cq20_target,
            )
            if fig:
                avg_actual = float(filtered["TotCQ20SerLenPerc"].mean()) if "TotCQ20SerLenPerc" in filtered.columns else 0
                over_count = int((filtered["TotCQ20SerLenPerc"] > overall_cq20_target).sum()) if "TotCQ20SerLenPerc" in filtered.columns else 0
                summary = (
                    f"{cq_code} - {period}  |  {total_series} series\n\n"
                    f"- Avg CQ20 %: {avg_actual:.3f}% vs target {overall_cq20_target:.2f}%\n\n"
                    f"- {over_count} series over target"
                )
                return fig, summary

        roll_count_col = cq_to_roll_count.get(cq_code)
        roll_length_col = cq_to_roll_length.get(cq_code)

        if roll_count_col and roll_count_col in filtered_rolls.columns and roll_length_col and roll_length_col in filtered_rolls.columns:
            crew_grp = (
                filtered_rolls.groupby("_Crew")
                .agg(Length=(roll_length_col, "sum"), TotalLen=("Roll Length", "sum"))
                .reset_index()
            )
            crew_grp["Pct"] = crew_grp.apply(lambda r: (r["Length"] / r["TotalLen"] * 100) if r["TotalLen"] > 0 else 0, axis=1)
            crew_grp = crew_grp[crew_grp["Pct"] > 0].sort_values("Pct", ascending=False)

            chart_df = pd.DataFrame(
                {
                    "CQ": [f"Crew {int(c)}" for c in crew_grp["_Crew"]],
                    "Pct_Length": crew_grp["Pct"].round(3).values,
                    "Raw_Length": crew_grp["Length"].values,
                }
            )

            fig = build_bar_chart(
                chart_df,
                title=f"{cq_code} % of Roll Length by Crew",
                subtitle=f"{period}  |  {total_series} series  |  From roll-level data",
                y_label="% of Roll Length",
            )
            top_crew = f"Crew {int(crew_grp.iloc[0]['_Crew'])}" if not crew_grp.empty else "N/A"
            top_pct = crew_grp.iloc[0]["Pct"] if not crew_grp.empty else 0
            summary = (
                f"{cq_code} - {period}  |  {total_count:,} defects  |  {overall_pct:.3f}% of total length\n\n"
                f"- Highest: {top_crew} at {top_pct:.3f}%\n\n"
                f"- {total_series} series in period"
            )
            return fig, summary

        return None, f"No roll-level data available for {cq_code} crew breakdown."

    if report_type == "multi_cq":
        length_rows = []
        for code in cq_codes:
            len_col = cq_to_ser_length.get(code)
            if not len_col or len_col not in filtered.columns:
                continue
            raw = float(filtered[len_col].fillna(0).sum())
            pct = (raw / total_length * 100) if total_length > 0 else 0
            if pct > 0:
                length_rows.append({"CQ": code, "Pct_Length": round(pct, 3), "Raw_Length": raw})

        fig = build_bar_chart(
            pd.DataFrame(length_rows),
            title="CQ Defect Length Comparison",
            subtitle=f"{period}  |  Total Length: {int(total_length):,} m",
            y_label="% of Total Length",
        )
        bullets = [f"- {r['CQ']}: {r['Pct_Length']:.3f}%" for r in sorted(length_rows, key=lambda x: -x["Pct_Length"])]
        summary = f"CQ Comparison - {period}  |  {total_series} series\n\n" + "\n\n".join(bullets[:4])
        return fig, summary

    if report_type == "aggregate":
        length_rows = []
        for code in all_cq_codes:
            len_col = cq_to_ser_length.get(code)
            count_col = cq_to_ser_count.get(code)
            if not count_col or count_col not in filtered.columns:
                continue
            raw = float(filtered[len_col].fillna(0).sum()) if len_col and len_col in filtered.columns else 0
            pct = (raw / total_length * 100) if total_length > 0 else 0
            if pct > 0:
                length_rows.append({"CQ": code, "Pct_Length": round(pct, 3), "Raw_Length": raw})

        length_rows.sort(key=lambda x: -x["Pct_Length"])

        crew_label = f"Crew {', '.join(str(c) for c in crews)}" if crews else ""
        fam_label = f"Family {', '.join(families)}" if families else ""
        title_parts = [p for p in [crew_label, fam_label] if p]
        title = " + ".join(title_parts) if title_parts else "All Production"

        fig = build_bar_chart(
            pd.DataFrame(length_rows),
            title=f"CQ Defect Length - {title}",
            subtitle=f"{period}  |  Total Length: {int(total_length):,} m",
            y_label="% of Total Length",
        )
        avg_d = float(filtered["DRollPercent"].mean())
        d_icon = "OK" if avg_d > 95 else "WARN"
        top_cqs = ", ".join(r["CQ"] for r in length_rows[:3])
        summary = (
            f"{title} - {period}  |  {total_series} series  |  {int(total_length):,} m\n\n"
            f"- Avg D Roll %: {avg_d:.1f}% {d_icon}\n\n"
            f"- Top CQ defects: {top_cqs}"
        )
        return fig, summary

    if report_type == "totalized":
        length_rows = []
        for code in all_cq_codes:
            len_col = cq_to_ser_length.get(code)
            count_col = cq_to_ser_count.get(code)
            if not count_col or count_col not in filtered.columns:
                continue
            raw = float(filtered[len_col].fillna(0).sum()) if len_col and len_col in filtered.columns else 0
            pct = (raw / total_length * 100) if total_length > 0 else 0
            if pct > 0:
                length_rows.append({"CQ": code, "Pct_Length": round(pct, 3), "Raw_Length": raw})

        length_rows.sort(key=lambda x: -x["Pct_Length"])

        fig = build_bar_chart(
            pd.DataFrame(length_rows),
            title="CQ Defect Length as % of Total Production Length",
            subtitle=f"{period}  |  {total_series} series  |  {int(total_length):,} m",
            y_label="% of Total Length",
        )
        avg_d = float(filtered["DRollPercent"].mean())
        avg_cq20 = float(filtered["TotCQ20SerLenPerc"].mean()) if "TotCQ20SerLenPerc" in filtered.columns else 0
        d_icon = "OK" if avg_d > 95 else "WARN"
        cq20_icon = "OK" if avg_cq20 <= overall_cq20_target else "WARN"
        summary = (
            f"Period Overview - {period}  |  {total_series} series  |  {int(total_length):,} m\n\n"
            f"- Avg D Roll %: {avg_d:.1f}% {d_icon}\n\n"
            f"- Avg CQ20 %: {avg_cq20:.3f}% vs target {overall_cq20_target:.2f}% {cq20_icon}"
        )
        return fig, summary

    return None, "Could not determine the right report for this question."
