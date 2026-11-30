"""
dataiku_remote.py
=================
Provides a dataikuapi client and project handle for local development.
Credentials are loaded from the .env file in the project root.
This module is only used when the native `dataiku` DSS runtime is unavailable.
"""

import os
import dataikuapi
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root (two levels up: Libraries/ -> project root)
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path)

DSS_URL = os.environ.get("DATAIKU_URL", "")
DSS_API_KEY = os.environ.get("DATAIKU_API_KEY", "")
DSS_PROJECT_KEY = os.environ.get("DATAIKU_PROJECT_KEY", "")

_client = None
_project = None
_projects = {}


def get_client() -> dataikuapi.DSSClient:
    """Return a cached dataikuapi DSSClient."""
    global _client
    if _client is None:
        if not DSS_URL or not DSS_API_KEY:
            raise RuntimeError("DATAIKU_URL and DATAIKU_API_KEY must be set in .env")
        _client = dataikuapi.DSSClient(DSS_URL, DSS_API_KEY)
        # Disable SSL verification warnings if on an internal cert — remove if certs are trusted
        _client._session.verify = False
    return _client


def get_project():
    """Return a cached DSSProject handle."""
    global _project
    if _project is None:
        if not DSS_PROJECT_KEY:
            raise RuntimeError("DATAIKU_PROJECT_KEY must be set in .env")
        _project = get_project_by_key(DSS_PROJECT_KEY)
    return _project


def get_project_by_key(project_key: str):
    """Return a cached DSSProject for the requested project."""
    if project_key not in _projects:
        _projects[project_key] = get_client().get_project(project_key)
    return _projects[project_key]


_pg_conn_cache = None


# Full schema-qualified PostgreSQL names mapped to Dataiku projects and datasets.
_TABLE_SOURCES = {
    'iku_sch."PK_CQ_SERIES_REPORT_pk_creel_change_shift_calender_12hr_postgre"': (
        "PK_CQ_SERIES_REPORT",
        "PK_CREEL_CHANGE_Shift_Calender_12hr_Postgre",
        "shift_calendar_12hr",
    ),
    'iku_sch."PK_CQ_SERIES_REPORT_pk_bma_final_postgres"': (
        "PK_CQ_SERIES_REPORT",
        "PK_BMA_Final_Postgres",
        "bma_workorders",
    ),
    'iku_sch."PK_FAULT_PRINTER_VIEWER_pk_fault_messages_prepared"': (
        "PK_FAULT_PRINTER_VIEWER",
        "PK_CQ20_Fault_Printer_Update_copy",
        "level2_messages",
    ),
    'iku_sch."PK_CQ20_ANALYSIS_fault_printer_cq20_cleaned"': (
        "PK_CQ20_ANALYSIS",
        "Fault_Printer_CQ20_cleaned",
        "cq20_detail",
    ),
    'iku_sch."PK_CQ20_ANALYSIS_series_rub_pal_info_prepared"': (
        "PK_CQ20_ANALYSIS",
        "Series_Rub_Pal_info_prepared",
        "rubber_pallets",
    ),
    'iku_sch."PK_CQ_SERIES_REPORT_mcal_downtime_prepared"': (
        "PK_CQ_SERIES_REPORT",
        "MCal_DOWNTIME_prepared",
        "downtime_events",
    ),
    'iku_sch."PK_CQ_SERIES_REPORT_mcal_dt_shift_prepared"': (
        "PK_CQ_SERIES_REPORT",
        "Mcal_DT_Shift_prepared",
        "dt_shift",
    ),
    'iku_sch."PK_CQ_SERIES_REPORT_mcal_wgd_scrap"': (
        "PK_CQ_SERIES_REPORT",
        "Mcal_Wgd_Scrap",
        "wgd_scrap",
    ),
}

# Cache of loaded DataFrames keyed by table name
_table_df_cache: dict = {}


def _load_table_df(table_name: str):
    """Load (and cache) a DataFrame for the given logical table name."""
    if table_name in _table_df_cache:
        return _table_df_cache[table_name]
    source = _TABLE_SOURCES.get(table_name)
    if source is None:
        raise LookupError(f"Table '{table_name}' has no local Dataiku dataset mapping.")
    project_key, dataset_name, _ = source
    df = get_dataset_dataframe(dataset_name, project_key)
    _table_df_cache[table_name] = df
    return df


def pg_query(sql: str, params=None):
    """Execute SQL against mapped Dataiku datasets using in-memory DuckDB."""
    import re
    import duckdb

    if params:
        sql = sql.format(**params)

    referenced = [
        table_name
        for table_name in _TABLE_SOURCES
        if re.search(
            rf"\b(?:FROM|JOIN)\s+{re.escape(table_name)}",
            sql,
            re.IGNORECASE,
        )
    ]
    if not referenced:
        raise LookupError("No mapped Dataiku dataset was found in the SQL query.")

    rewritten_sql = sql
    con = duckdb.connect()
    for table_name in referenced:
        _, _, alias = _TABLE_SOURCES[table_name]
        con.register(alias, _load_table_df(table_name))
        rewritten_sql = re.sub(
            re.escape(table_name),
            alias,
            rewritten_sql,
            flags=re.IGNORECASE,
        )

    result = con.execute(rewritten_sql).fetchdf()
    con.close()
    return result


def get_dataset_dataframe(dataset_name: str, project_key: str | None = None):
    """Fetch a Dataiku dataset as a pandas DataFrame via the public API."""
    import pandas as pd
    project = get_project_by_key(project_key) if project_key else get_project()
    dataset = project.get_dataset(dataset_name)
    schema = dataset.get_schema()
    columns = [col["name"] for col in schema["columns"]]
    rows = list(dataset.iter_rows())
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)
