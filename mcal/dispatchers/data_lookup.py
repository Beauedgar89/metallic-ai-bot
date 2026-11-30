"""
mcal/dispatchers/data_lookup.py
=================================
Handles DATA_LOOKUP bucket — generates and executes Python/pandas
code to answer factual questions from df_series and df_roll.
"""

import re
import logging
import traceback
from datetime import datetime, timedelta
from datetime import datetime, timedelta, date

import pandas as pd

from core.llm_client import llm_complete
from mcal.bot_context import build_system_context, format_memory
from mcal.data_loader import get_data
from mcal.prompts.reference_data import (
    CQ_DEFINITIONS, CREW_DATA_NOTE, CQ_COLUMN_SEMANTICS, SANDBOX_RULES
)
from mcal.sandbox import sandbox_exec

logger = logging.getLogger("app.mcal.dispatchers.data_lookup")


def dispatch_data_lookup(user_input: str, memory: list) -> tuple:
    """
    Generate Python code via LLM, execute it in a sandbox,
    and return the RESULT string.
    Returns (None, response_text).
    """
    df_series, df_roll, _ = get_data()

    ser_schema  = df_series.dtypes.reset_index()
    ser_schema.columns = ["Column", "Type"]

    roll_schema = df_roll.dtypes.reset_index()
    roll_schema.columns = ["Column", "Type"]

    history_str = format_memory(memory)

    prompt = (
        build_system_context() +
        "You are a Python/pandas expert. Answer using df_series and/or df_roll.\n\n"
        f"CONVERSATION HISTORY:\n{history_str}\n\n"
        f"df_series schema:\n{ser_schema.to_string(index=False)}\n\n"
        f"df_roll schema:\n{roll_schema.to_string(index=False)}\n\n"
        f"{CQ_DEFINITIONS}\n"
        f"{CREW_DATA_NOTE}\n"
        f"{CQ_COLUMN_SEMANTICS}\n"
        f"{SANDBOX_RULES}\n"
        f"Today is {date.today().strftime('%B %d, %Y')}\n\n"
        "SERIES TIMEFRAME: A series START time is its own DateMfg. "
        "A series END time is the DateMfg of the NEXT series in chronological "
        "order (the calender runs continuously).\n\n"
        f"User question: {user_input}\n\n"
        "Write short Python. Store answer in RESULT string.\n"
        "No imports, no print. Return code only.\n\n"
        "FORMATTING RULES for RESULT:\n"
        "- Plain series lists: IDs only as comma-separated\n"
        "- Ranked lists: always include the metric value alongside the ID\n"
        "  e.g. '459-26: 8.21%, 460-26: 7.14%'\n"
        "- Single fact: just the value as a plain string\n"
        "- No timestamps, no column names, no brackets, no index numbers\n"
    )

    try:
        code_response  = llm_complete(prompt, purpose="data_lookup_codegen")
        generated_code = (
            code_response.strip()
            .replace("```python", "")
            .replace("```", "")
            .strip()
        )

        local_ns = sandbox_exec(
            generated_code,
            extra_vars={
                "df_series": df_series,
                "df_roll":   df_roll,
                "pd":        pd,
                "datetime":  datetime,
                "timedelta": timedelta,
            },
        )

        result = local_ns.get("RESULT", None)
        if result is None or str(result).strip() in ("", "None"):
            return None, (
                "I ran the lookup but got no results. "
                "The filter may not match any data — try rephrasing, "
                "e.g. \"first series for Family 24860\"."
            )
        return None, str(result)

    except RuntimeError as e:
        # Sandbox blocked a dangerous pattern
        return None, str(e)
    except Exception as e:
        logger.error("DATA_LOOKUP exec error: %s\n%s", e, traceback.format_exc())
        return None,