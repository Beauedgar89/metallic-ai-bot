from . import app_module


def get_llm():
    return app_module._get_llm()


def pg_query(sql, params=None):
    return app_module._pg_query(sql, params)
