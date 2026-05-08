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


def get_project() -> dataikuapi.dataikuapi.dss.project.DSSProject:
    """Return a cached DSSProject handle."""
    global _project
    if _project is None:
        client = get_client()
        if not DSS_PROJECT_KEY:
            raise RuntimeError("DATAIKU_PROJECT_KEY must be set in .env")
        _project = client.get_project(DSS_PROJECT_KEY)
    return _project


_pg_conn_cache = None


# Mapping from SQL table names used in app.py to DSS dataset names in the project.
# Tables not listed here (e.g. level2_messages) come from external databases that
# are not replicated into DSS and cannot be accessed via the public API.
_TABLE_TO_DATASET = {
    "shift_calendar_12hr": "PK_CREEL_CHANGE_Shift_Calender_12hr_Postgres",
    "bma_workorders": "PK_BMA_Final_Postgres",
}

# Cache of loaded DataFrames keyed by table name
_table_df_cache: dict = {}


def _load_table_df(table_name: str):
    """Load (and cache) a DataFrame for the given logical table name."""
    import pandas as pd
    if table_name in _table_df_cache:
        return _table_df_cache[table_name]
    dataset_name = _TABLE_TO_DATASET.get(table_name)
    if dataset_name is None:
        raise LookupError(
            f"Table '{table_name}' has no local dataset mapping. "
            "This data source is only accessible from within the DSS environment."
        )
    df = get_dataset_dataframe(dataset_name)
    _table_df_cache[table_name] = df
    return df


def pg_query(sql: str, params=None):
    """Execute a SQL query against in-memory DataFrames using DuckDB.

    The query must reference only tables listed in _TABLE_TO_DATASET.
    Columns are loaded from the corresponding DSS dataset.
    """
    import re
    import duckdb
    import pandas as pd

    # Find all table references in FROM / JOIN clauses
    table_names = re.findall(r'(?:FROM|JOIN)\s+"?(\w+)"?', sql, re.IGNORECASE)

    con = duckdb.connect()
    for tbl in set(table_names):
        try:
            df = _load_table_df(tbl)
            con.register(tbl, df)
        except LookupError as exc:
            print(f"[pg_query] Warning: {exc}")
            # Return empty; caller handles empty DataFrame
            return pd.DataFrame()

    result = con.execute(sql).fetchdf()
    con.close()
    return result


def get_dataset_dataframe(dataset_name: str):
    """Fetch a Dataiku dataset as a pandas DataFrame via the public API."""
    import pandas as pd
    project = get_project()
    dataset = project.get_dataset(dataset_name)
    schema = dataset.get_schema()
    columns = [col["name"] for col in schema["columns"]]
    rows = list(dataset.iter_rows())
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)
