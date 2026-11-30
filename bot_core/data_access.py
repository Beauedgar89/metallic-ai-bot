import traceback

import pandas as pd


_DATA_CACHE = {}


def get_data(load_data, logger):
    if not _DATA_CACHE:
        try:
            _DATA_CACHE["df_series"], _DATA_CACHE["df_roll"], _DATA_CACHE["column_maps"] = load_data()
            _DATA_CACHE["ready"] = True
            logger.info(
                "Data loaded: %d series, %d rolls",
                len(_DATA_CACHE["df_series"]),
                len(_DATA_CACHE["df_roll"]),
            )
        except Exception as exc:
            logger.error("Data load failed: %s\n%s", exc, traceback.format_exc())
            _DATA_CACHE["df_series"] = pd.DataFrame()
            _DATA_CACHE["df_roll"] = pd.DataFrame()
            _DATA_CACHE["column_maps"] = {
                "cq_to_ser_count": {},
                "cq_to_ser_length": {},
                "cq_to_ser_kgs": {},
                "all_cq_codes": [],
                "cq_to_roll_count": {},
                "cq_to_roll_length": {},
                "cq_to_roll_kgs": {},
            }
            _DATA_CACHE["ready"] = False

    return (
        _DATA_CACHE["df_series"],
        _DATA_CACHE["df_roll"],
        _DATA_CACHE["column_maps"],
    )


def pg_query(sql, dataiku, logger, connection_name="PGSQL"):
    try:
        logger.debug("SQL: %s", sql[:500])
        if dataiku is not None:
            executor = dataiku.SQLExecutor2(connection=connection_name)
            return executor.query_to_df(sql)

        from dataiku_remote import pg_query as remote_pg_query

        return remote_pg_query(sql)
    except Exception as exc:
        logger.error("Postgres query error: %s\n%s", exc, traceback.format_exc())
        return pd.DataFrame()
