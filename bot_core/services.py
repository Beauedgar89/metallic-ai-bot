from . import llm_tools


def get_llm(base_dir: str, module_filename: str):
    _ = (base_dir, module_filename)
    return llm_tools.get_llm()


def pg_query(base_dir: str, module_filename: str, sql, params=None):
    _ = (base_dir, module_filename)
    return llm_tools.pg_query(sql, params)
