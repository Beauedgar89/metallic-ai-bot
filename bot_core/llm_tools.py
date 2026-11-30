from datetime import datetime


_LLM_CALL_LOG = []


def validate_model_ids(dataiku, purpose_to_model, logger):
    if dataiku is None:
        return

    try:
        client = dataiku.api_client()
        project = client.get_project(dataiku.default_project_key())
        seen = set()
        for model_id in purpose_to_model.values():
            if model_id in seen:
                continue
            seen.add(model_id)
            try:
                project.get_llm(model_id)
                logger.info("Model OK: %s", model_id)
            except Exception as exc:
                logger.error("Model INVALID: %s — %s", model_id, exc)
    except Exception as exc:
        logger.warning("Model validation skipped: %s", exc)


def get_llm(dataiku, model_id):
    if dataiku is not None:
        client = dataiku.api_client()
        project = client.get_project(dataiku.default_project_key())
    else:
        from dataiku_remote import get_project

        project = get_project()
    return project.get_llm(model_id)


def complete(prompt, purpose, purpose_to_model, default_model, get_llm, logger):
    model_id = purpose_to_model.get(purpose, default_model)
    model_short = model_id.split(":")[-1]

    started_at = datetime.now()
    llm = get_llm(model_id)
    completion = llm.new_completion()
    completion.with_message(prompt)
    response = completion.execute()
    elapsed_ms = (datetime.now() - started_at).total_seconds() * 1000

    _LLM_CALL_LOG.append(
        {
            "timestamp": started_at.isoformat(),
            "purpose": purpose,
            "model": model_short,
            "prompt_chars": len(prompt),
            "response_chars": len(response.text),
            "elapsed_ms": round(elapsed_ms),
        }
    )
    logger.info(
        "LLM call [%s] via %s: %d prompt chars → %d response chars in %.0f ms",
        purpose,
        model_short,
        len(prompt),
        len(response.text),
        elapsed_ms,
    )
    return response.text


def call_log():
    return _LLM_CALL_LOG
