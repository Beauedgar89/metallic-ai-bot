"""
mcal/dispatchers/custom_chart.py
==================================
Handles CUSTOM_CHART bucket — generates and executes Python/pandas/plotly
code to produce a custom chart figure.
"""

import logging
import traceback
from datetime import datetime, timedelta

import pandas as pd
import plotly.express as px

from core.llm_client import llm_complete
from mcal.bot_context import build_system_context, format_memory
from mcal.data_loader import get_data
from mcal.prompts.reference_data import (
    CQ_DEFINITIONS, CREW_DATA_NOTE, CQ_COLUMN_SEMANTICS, SANDBOX_RULES
)
from mcal.sandbox import sandbox_exec

logger = logging.getLogger("app.mcal.dispatchers.custom_chart")


def dispatch_custom_chart(user_input: str, memory: list,
                          chart_code: str = None) -> tuple:
    """
    Generate a custom Plotly figure via LLM-generated code.
    Returns (figure_or_None, response_text, new_chart_code).
    """
    df_series, df_roll, _ = get_data()

    ser_schema  = df_series.dtypes.reset_index()
    ser_schema.columns = ["Column", "Type"]

    roll_schema = df_roll.dtypes.reset_index()
    roll_schema.columns = ["Column", "Type"]

    history_str  = format_memory(memory)
    chart_context = ""
    if chart_code:
        chart_context = (
            "The user previously generated this chart code:\n"
            f"{chart_code}\n\n"
            "If the user asks to modify this chart, update that code.\n\n"
        )

    prompt = (
        build_system_context() +
        "You are a Python/pandas expert. Create a chart using df_series "
        "and/or df_roll.\n\n"
        f"CONVERSATION HISTORY:\n{history_str}\n\n"
        f"df_series schema:\n{ser_schema.to_string(index=False)}\n\n"
        f"df_roll schema:\n{roll_schema.to_string(index=False)}\n\n"
        f"{CQ_DEFINITIONS}\n"
        f"{CREW_DATA_NOTE}\n"
        f"{CQ_COLUMN_SEMANTICS}\n"
        f"{SANDBOX_RULES}\n"
        "SERIES TIMEFRAME: A series START time is its own DateMfg. "
        "A series END time is the DateMfg of the NEXT series.\n\n"
        f"{chart_context}"
        f"User request: {user_input}\n\n"
        "Write Python using pandas (pd) and plotly.express (px). "
        "Store figure in FIGURE. No imports, no print. Return code only."
    )

    try:
        code_response  = llm_complete(prompt, purpose="custom_chart_codegen")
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
                "px":        px,
                "datetime":  datetime,
                "timedelta": timedelta,
            },
        )

        figure = local_ns.get("FIGURE", None)
        if figure is None:
            return None, "Chart code ran but produced no figure. Try rephrasing.", chart_code

        return figure, "Chart generated.", generated_code

    except RuntimeError as e:
        return None, str(e), chart_code
    except Exception as e:
        logger.error("CUSTOM_CHART exec error: %s\n%s", e, traceback.format_exc())
        return None, f"Error generating chart: {str(e)}", chart_code