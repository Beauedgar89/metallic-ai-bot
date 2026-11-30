from . import data_access, llm_tools


def get_llm(dataiku, model_id):
    return llm_tools.get_llm(dataiku, model_id)


def pg_query(sql, dataiku, logger, connection_name="PGSQL"):
    return data_access.pg_query(sql, dataiku, logger, connection_name)
