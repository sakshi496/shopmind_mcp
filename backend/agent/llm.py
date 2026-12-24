"""Which AI answers: Gemini, or our own model behind an OpenAI-compatible URL."""

from backend.config import get_settings
from backend.database.connection import get_pool
from backend.exceptions import AIConfigurationError


def read_choice() -> dict:
    with get_pool().connection(timeout=10) as conn:
        row = conn.execute("select provider, base_url from public.llm_settings where id = 1").fetchone()
    return row or {"provider": "gemini", "base_url": ""}


def self_hosted(base_url: str):
    from langchain_openai import ChatOpenAI

    key = get_settings().llm_api_key
    if not key or not base_url:
        raise AIConfigurationError("Set LLM_API_KEY in .env and the model URL in AI settings.")
    return ChatOpenAI(base_url=base_url.rstrip("/") + "/v1", api_key=key.get_secret_value(),
                      model="local", timeout=80, max_retries=0, max_tokens=1024, temperature=0.2)
