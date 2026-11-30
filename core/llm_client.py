"""
core/llm_client.py
==================
Generic LLM client that connects to Dataiku DSS remotely
via dataikuapi and wraps LLM completions.

Reusable for any Dataiku-hosted bot project — no project-specific
logic lives here.
"""

from mcal.config import PURPOSE_TO_MODEL, DEFAULT_MODEL
import os
import logging
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
import urllib3

load_dotenv()

logger = logging.getLogger("app.core.llm_client")

# ── Connection config from .env ───────────────────────────────────────────
DATAIKU_HOST        = os.getenv("DATAIKU_HOST")
DATAIKU_API_KEY     = os.getenv("DATAIKU_API_KEY")
DATAIKU_PROJECT_KEY = os.getenv("DATAIKU_PROJECT_KEY")

# ── Module-level client cache ─────────────────────────────────────────────
# We create the client once and reuse it — opening a new connection
# on every LLM call would be slow and wasteful.
_client  = None
_project = None
_llm_call_log = []   # In-memory log of all LLM calls this session


def _get_project():
    """Return a cached Dataiku project handle, connecting on first call."""
    global _client, _project

    if _project is not None:
        return _project

    if not all([DATAIKU_HOST, DATAIKU_API_KEY, DATAIKU_PROJECT_KEY]):
        raise EnvironmentError(
            "Missing one or more required env vars: "
            "DATAIKU_HOST, DATAIKU_API_KEY, DATAIKU_PROJECT_KEY"
        )

    import dataikuapi
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    _client  = dataikuapi.DSSClient(
        DATAIKU_HOST,
        DATAIKU_API_KEY,
        no_check_certificate=True      # ← Zscaler SSL bypass
    )
    _project = _client.get_project(DATAIKU_PROJECT_KEY)
    logger.info("Connected to Dataiku project: %s", DATAIKU_PROJECT_KEY)
    return _project


def llm_complete(prompt: str, purpose: str = "general", model_id: str = None) -> str:
    """
    Call a Dataiku-hosted LLM and return the response text.

    Model is selected automatically from PURPOSE_TO_MODEL based on purpose.
    Pass model_id explicitly to override the routing table.
    """
    resolved_model = model_id or PURPOSE_TO_MODEL.get(purpose, DEFAULT_MODEL)
    model_short    = resolved_model.split(":")[-1]

    start  = datetime.now()
    llm    = _get_project().get_llm(resolved_model)
    comp   = llm.new_completion()
    comp.with_message(prompt)
    resp   = comp.execute()
    elapsed_ms = (datetime.now() - start).total_seconds() * 1000

    _llm_call_log.append({
        "timestamp":      start.isoformat(),
        "purpose":        purpose,
        "model":          model_short,
        "prompt_chars":   len(prompt),
        "response_chars": len(resp.text),
        "elapsed_ms":     round(elapsed_ms),
    })

    logger.info(
        "LLM [%s] via %s: %d chars → %d chars in %.0f ms",
        purpose, model_short, len(prompt), len(resp.text), elapsed_ms,
    )
    return resp.text


def embed_texts(texts: list[str], model_id: str = None) -> list[list[float]]:
    """Return embeddings for text via the Dataiku-connected OpenAI embedding model."""
    if not texts:
        return []

    resolved_model = (
        model_id
        or os.getenv("DSS_LLM_ID_EMBED")
        or os.getenv("DATAIKU_EMBEDDING_MODEL_ID")
        or "azureopenai:CDL-OPENAI-D2-GBL:text-embedding-ada-002"
    )

    try:
        llm = _get_project().get_llm(resolved_model)
        query = llm.new_embeddings(text_overflow_mode="TRUNCATE")
        for text in texts:
            query.add_text(text)
        response = query.execute()
        vectors = response.get_embeddings()
        logger.info(
            "Embedding query via Dataiku model %s: %d texts -> %d vectors",
            resolved_model,
            len(texts),
            len(vectors),
        )
        return vectors
    except Exception as exc:
        raise RuntimeError(
            "The Dataiku-connected OpenAI embedding model is not reachable. "
            f"Check DSS_LLM_ID_EMBED in .env and confirm the embedding deployment is available. "
            f"Model: {resolved_model}. Error: {exc}"
        ) from exc


def get_llm_call_log() -> list:
    """Return the session LLM call log (for debugging/token tracking)."""
    return list(_llm_call_log)

def get_client():
    """
    Return the cached DSSClient instance.
    Ensures connection is established first.
    Used by notifications.py to pull user secrets.
    """
    _get_project()   # ensures _client is initialized
    return _client

def test_connection() -> bool:
    """
    Quick smoke test — tries to connect and returns True/False.
    Call this from app.py on startup to fail fast with a clear error.
    """
    try:
        _get_project()
        logger.info("Dataiku connection test: OK")
        return True
    except Exception as e:
        logger.error("Dataiku connection test FAILED: %s", e)
        return False