import json
from datetime import date


def _memory_to_text(memory):
    lines = []
    for msg in (memory or []):
        role = "User" if msg.get("role") == "user" else "Assistant"
        lines.append(f"{role}: {msg.get('content', '')}")
    return "\n".join(lines) if lines else "(no prior conversation)"


def route_question(user_input, memory, get_llm):
    router_prompt = """You are a routing classifier for a manufacturing data chatbot.
Classify the user question into exactly one category and return only that category name.

CATEGORIES:
- STANDARD_REPORT
- CUSTOM_CHART
- DATA_LOOKUP
- SHIFT_LOOKUP
- SHIFT_SUMMARY
- EXPORT_REQUEST
- MAINTENANCE_LOOKUP
- DOWNTIME_LOOKUP
- SCRAP_LOOKUP
- FAULT_LOOKUP
- CQ20_DETAIL
- RUBBER_LOOKUP
- DOC_LOOKUP
- DOC_DOWNLOAD
- MEMORY_WRITE
- CLARIFY

CONVERSATION CONTEXT:
{history}

USER QUESTION: {question}
"""

    prompt = router_prompt.format(history=_memory_to_text(memory), question=user_input)
    try:
        llm = get_llm()
        completion = llm.new_completion()
        completion.with_message(prompt)
        response = completion.execute()
        result = response.text.strip().upper()
        valid = {
            "STANDARD_REPORT",
            "CUSTOM_CHART",
            "DATA_LOOKUP",
            "CLARIFY",
            "SHIFT_LOOKUP",
            "SHIFT_SUMMARY",
            "EXPORT_REQUEST",
            "MAINTENANCE_LOOKUP",
            "DOWNTIME_LOOKUP",
            "SCRAP_LOOKUP",
            "FAULT_LOOKUP",
            "CQ20_DETAIL",
            "RUBBER_LOOKUP",
            "DOC_LOOKUP",
            "DOC_DOWNLOAD",
            "MEMORY_WRITE",
        }
        return result if result in valid else "CLARIFY"
    except Exception:
        return "CLARIFY"


def extract_params(user_input, memory, get_llm):
    today = date.today()
    current_year = today.year
    current_month = today.month
    last_month = 12 if current_month == 1 else current_month - 1
    last_month_year = current_year - 1 if current_month == 1 else current_year

    prompt = f"""Extract JSON only with keys:
report_type, cq_codes, years, months, crews, families, series_id

Rules:
- report_type in [cq_focus, aggregate, multi_cq, totalized, series]
- this year -> years [{current_year}]
- last year -> years [{current_year - 1}]
- this month -> months [{current_month}], years [{current_year}]
- last month -> months [{last_month}], years [{last_month_year}]

CONTEXT:
{_memory_to_text(memory)}

QUESTION:
{user_input}
"""
    try:
        llm = get_llm()
        completion = llm.new_completion()
        completion.with_message(prompt)
        response = completion.execute()
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        params = json.loads(raw)
        valid_reports = {"cq_focus", "aggregate", "multi_cq", "totalized", "series"}
        if params.get("report_type") not in valid_reports:
            return None
        params["years"] = [y for y in params.get("years", []) if isinstance(y, int) and 2015 <= y <= 2030]
        params["months"] = [m for m in params.get("months", []) if isinstance(m, int) and 1 <= m <= 12]
        params["crews"] = [c for c in params.get("crews", []) if isinstance(c, int) and 1 <= c <= 4]
        params["families"] = [str(f) for f in params.get("families", [])]
        params["cq_codes"] = [
            c for c in params.get("cq_codes", []) if any(c.startswith(p) for p in {"CQ", "Total_CQ"})
        ]
        params["series_id"] = params.get("series_id", None)
        return params
    except Exception:
        return None


def extract_pg_params(user_input, memory, get_llm):
    today = date.today()
    prompt = f"""Extract JSON only with keys:
series_id, roll_num, crew_num, date_start, date_end, keyword, location,
wo_type, cq20_type, rubber_quality, group_num, is_broad_query,
dtcode, shift_type, downtime_type, query_level, is_ambiguous,
memory_action, memory_content, memory_index, doc_query, export_format

today={today.strftime('%Y-%m-%d')}
context:\n{_memory_to_text(memory)}
question:\n{user_input}
"""
    try:
        llm = get_llm()
        completion = llm.new_completion()
        completion.with_message(prompt)
        response = completion.execute()
        raw = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(raw)
    except Exception:
        return None
