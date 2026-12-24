"""
backend/config.py  --  ShopMind AI

All configuration comes from environment variables (or a local .env file).
Nothing secret is ever hardcoded. Secrets use SecretStr so they are masked if
the settings object is accidentally printed or logged.

Usage:
    from backend.config import get_settings
    settings = get_settings()
    settings.database_url.get_secret_value()
"""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # never echo secrets (e.g. a DB password) in error messages
    )

    # --- Supabase (BACKEND ONLY, never put these in frontend code) ----------
    database_url: SecretStr
    supabase_url: str
    supabase_secret_key: SecretStr
    # Optional. Used only by the verification script to prove the public key
    # cannot read private data. The backend itself never needs it.
    supabase_publishable_key: SecretStr | None = None
    storage_bucket: str = "knowledge-documents"   # only used by scripts/verify_supabase.py

    # --- Server tuning --------------------------------------------------------
    log_level: str = "INFO"
    db_pool_min: int = 0
    db_pool_max: int = 5

    # --- MCP ------------------------------------------------------------------
    # Empty = the chatbot runs the MCP server inside the API process.
    mcp_server_url: str | None = None

    require_login: bool = True      # false = chat without an account

    # --- Chat -----------------------------------------------------------------
    chat_history_messages: int = 8    # how many earlier messages the model sees
    chat_rate_limit_per_minute: int = 20

    # --- Gemini (used from Phase 5) -----------------------------------------
    llm_api_key: SecretStr | None = None      # key of the self-hosted model
    gemini_api_key: SecretStr | None = None
    gemini_chat_model: str = "gemini-3.7-flash"
    # Tried in order if the main model fails. Comma separated; empty = no fallback.
    gemini_fallback_models: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    gemini_timeout_seconds: int = 45
    gemini_max_retries: int = 2
    # Leave unset to use the model's own default (Google recommends this for Gemini 3).
    gemini_temperature: float | None = None
    # Includes the model's internal "thinking" tokens, so keep it generous.
    gemini_max_output_tokens: int = 4096

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(("postgresql://", "postgres://")):
            raise ValueError("DATABASE_URL must start with postgresql://")
        return value

    @field_validator("supabase_url")
    @classmethod
    def _check_supabase_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise ValueError("SUPABASE_URL must start with https://")
        parsed = urlparse(value)
        if parsed.path or parsed.query or parsed.fragment:
            raise ValueError(
                "SUPABASE_URL must be only the project address, like "
                "https://YOUR-PROJECT-REF.supabase.co (no extra path such as /rest/v1)"
            )
        return value

    @field_validator("gemini_api_key")
    @classmethod
    def _check_gemini_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or value.get_secret_value().strip() == "":
            return None  # an empty "GEMINI_API_KEY=" line counts as not set
        return SecretStr(value.get_secret_value().strip())

    @field_validator("gemini_chat_model")
    @classmethod
    def _check_model_name(cls, value: str) -> str:
        value = value.strip().removeprefix("models/")
        if not value or " " in value:
            raise ValueError("Gemini model names look like gemini-3.7-flash (no spaces)")
        return value

    @field_validator("gemini_temperature")
    @classmethod
    def _check_temperature(cls, value: float | None) -> float | None:
        if value is not None and not 0 <= value <= 2:
            raise ValueError("GEMINI_TEMPERATURE must be between 0 and 2")
        return value

    @field_validator("gemini_max_retries")
    @classmethod
    def _check_retries(cls, value: int) -> int:
        if not 0 <= value <= 6:
            raise ValueError("GEMINI_MAX_RETRIES must be between 0 and 6")
        return value

    @field_validator("log_level")
    @classmethod
    def _check_log_level(cls, value: str) -> str:
        value = value.upper()
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR")
        return value

    @field_validator("db_pool_max")
    @classmethod
    def _check_pool(cls, value: int) -> int:
        if not 1 <= value <= 20:
            raise ValueError("DB_POOL_MAX must be between 1 and 20")
        return value


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them."""
    return Settings()
