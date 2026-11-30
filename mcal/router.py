"""
mcal/router.py
===============
Routes user questions to the correct dispatcher bucket
and extracts structured parameters for each bucket type.
"""

import json
import logging
from datetime import date

from core.llm_client import llm_complete
from core.sql_utils import (
    validate, validate_int,
    RE_SERIES_ID, RE_DATE, RE_LOCATION,
    RE_WO_TYPE, RE_KEYWORD, RE_RUBBER_QUAL,
    RE_DTCODE, RE_SHIFT_TYPE,
)
from mcal.bot_context import format_memory
from mcal.prompts.router_prompt import ROUTER_PROMPT, VALID_BUCKETS
from mcal.prompts.extractor_prompts import (
    EXTRACT_PARAMS_PROMPT,
    EXTRACT_PG_PARAMS_PROMPT,
)

logger = logging.getLogger("app.mcal.router")


# ── Router ────────────────────────────────────────────────────────────────

def route_question(user_input: str, memory: list) -> str:
    """
    Classify a user question into one of the routing buckets.
    Returns a bucket name string. Falls back to CLARIFY on error.
    """
    history_str = format_memory(memory)
    prompt      = ROUTER_PROMPT.format(
        history=history_str,
        question=user_input,
    )

    try:
        result = llm_complete(prompt, purpose="router").strip().upper()
        if result not in VALID_BUCKETS:
            logger.warning(
                "Router returned invalid bucket: %s — defaulting to CLARIFY", result
            )
            return "CLARIFY"
        return result
    except Exception as e:
        logger.error("Router failed: %s", e)
        return "CLARIFY"


# ── Parameter extractors ──────────────────────────────────────────────────

def extract_params(user_input: str, memory: list) -> dict | None:
    """
    Extract structured parameters for STANDARD_REPORT questions.
    Returns a validated params dict, or None on failure.
    """
    today         = date.today()
    current_year  = today.year
    current_month = today.month
    last_month    = 12 if current_month == 1 else current_month - 1
    last_month_year = current_year - 1 if current_month == 1 else current_year

    prompt = EXTRACT_PARAMS_PROMPT.format(
        today=today.strftime("%B %d, %Y"),
        history=format_memory(memory),
        question=user_input,
        current_year=current_year,
        last_year=current_year - 1,
        current_month=current_month,
        last_month=last_month,
        last_month_year=last_month_year,
    )

    try:
        raw    = llm_complete(prompt, purpose="extract_params")
        raw    = raw.strip().replace("```json", "").replace("```", "").strip()
        params = json.loads(raw)

        valid_reports = {"cq_focus", "aggregate", "multi_cq", "totalized", "series"}
        if params.get("report_type") not in valid_reports:
            logger.warning("Invalid report_type: %s", params.get("report_type"))
            return None

        params["years"]    = [y for y in params.get("years", [])   if isinstance(y, int) and 2015 <= y <= 2030]
        params["months"]   = [m for m in params.get("months", [])  if isinstance(m, int) and 1 <= m <= 12]
        params["crews"]    = [c for c in params.get("crews", [])   if isinstance(c, int) and 1 <= c <= 4]
        params["families"] = [str(f) for f in params.get("families", [])]

        valid_cq_prefix = {"CQ", "Total_CQ"}
        params["cq_codes"] = [
            c for c in params.get("cq_codes", [])
            if any(c.startswith(p) for p in valid_cq_prefix)
        ]

        sid = params.get("series_id")
        params["series_id"] = validate(sid, RE_SERIES_ID, "series_id") if sid else None

        logger.info("Extracted params: %s", params)
        return params

    except json.JSONDecodeError as e:
        logger.error("JSON parse error in extract_params: %s", e)
        return None
    except Exception as e:
        logger.error("extract_params failed: %s", e)
        return None


def extract_pg_params(user_input: str, memory: list) -> dict | None:
    """
    Extract structured parameters for Postgres dataset queries.
    Returns a validated params dict, or None on failure.
    """
    today           = date.today()
    current_year    = today.year
    current_month   = today.month
    last_month      = 12 if current_month == 1 else current_month - 1
    last_month_year = current_year - 1 if current_month == 1 else current_year

    prompt = EXTRACT_PG_PARAMS_PROMPT.format(
        today=today.strftime("%B %d, %Y"),
        today_iso=today.strftime("%Y-%m-%d"),
        history=format_memory(memory),
        question=user_input,
        current_year=current_year,
        current_month=current_month,
        last_month=last_month,
        last_month_year=last_month_year,
    )

    try:
        raw    = llm_complete(prompt, purpose="extract_pg_params")
        raw    = raw.strip().replace("```json", "").replace("```", "").strip()
        params = json.loads(raw)

        # Validate every field before it touches SQL
        params["series_id"] = (
            validate(params.get("series_id"), RE_SERIES_ID, "series_id")
            if params.get("series_id") else None
        )

        raw_ids = params.get("series_ids", [])
        validated_ids = []
        for sid in raw_ids:
            try:
                v = validate(str(sid).strip(), RE_SERIES_ID, "series_id")
                if v:
                    validated_ids.append(v)
            except ValueError:
                logger.warning("Invalid series_id in list: %s", sid)
        params["series_ids"] = validated_ids

        params["roll_num"]  = validate_int(params.get("roll_num"),  1, 200, "roll_num")
        params["crew_num"]  = validate_int(params.get("crew_num"),  1, 4,   "crew_num")
        params["group_num"] = validate_int(params.get("group_num"), 1, 99,  "group_num")

        params["date_start"] = (
            validate(params.get("date_start"), RE_DATE, "date_start")
            if params.get("date_start") else None
        )
        params["date_end"] = (
            validate(params.get("date_end"), RE_DATE, "date_end")
            if params.get("date_end") else None
        )
        params["keyword"] = (
            validate(params.get("keyword"), RE_KEYWORD, "keyword")
            if params.get("keyword") else None
        )
        params["location"] = (
            validate(str(params.get("location", "")).upper(), RE_LOCATION, "location")
            if params.get("location") else None
        )
        params["wo_type"] = (
            validate(str(params.get("wo_type", "")).upper(), RE_WO_TYPE, "wo_type")
            if params.get("wo_type") else None
        )
        params["rubber_quality"] = (
            validate(params.get("rubber_quality"), RE_RUBBER_QUAL, "rubber_quality")
            if params.get("rubber_quality") else None
        )
        params["cq20_type"] = validate_int(params.get("cq20_type"), 120, 220, "cq20_type")
        params["dtcode"] = (
            validate(str(params.get("dtcode", "")).upper(), RE_DTCODE, "dtcode")
            if params.get("dtcode") else None
        )
        params["shift_type"] = (
            validate(str(params.get("shift_type", "")).upper(), RE_SHIFT_TYPE, "shift_type")
            if params.get("shift_type") else None
        )

        valid_dt_types = {"prod", "mtn", "sched", "qc", None}
        raw_dt = params.get("downtime_type")
        params["downtime_type"] = raw_dt if raw_dt in valid_dt_types else None

        params["query_level"]  = "shift" if params.get("query_level") == "shift" else "event"
        params["is_broad_query"] = bool(params.get("is_broad_query", False))
        params["is_ambiguous"]   = bool(params.get("is_ambiguous", False))

        # Dynamic regex parsing for relative shift counts
        import re
        from datetime import datetime, timedelta
        shift_match = re.search(r'(?:last|past|previous)\s+(\d+)\s+shifts?', user_input.lower())
        single_shift = re.search(r'(?:last|past|previous)\s+shift\b', user_input.lower())

        if shift_match:
            n = int(shift_match.group(1))
            date_end = datetime.now()
            date_start = date_end - timedelta(hours=n * 12)
            params["date_start"] = date_start.strftime("%Y-%m-%d")
            params["date_end"] = date_end.strftime("%Y-%m-%d")
        elif single_shift:
            date_end = datetime.now()
            date_start = date_end - timedelta(hours=12)
            params["date_start"] = date_start.strftime("%Y-%m-%d")
            params["date_end"] = date_end.strftime("%Y-%m-%d")

        logger.info("Extracted PG params: %s", params)
        return params

    except ValueError as e:
        logger.warning("Validation failed in extract_pg_params: %s", e)
        return None
    except json.JSONDecodeError as e:
        logger.error("JSON parse error in extract_pg_params: %s", e)
        return None
    except Exception as e:
        logger.error("extract_pg_params failed: %s", e)
        return None