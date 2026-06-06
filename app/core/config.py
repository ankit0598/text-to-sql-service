# filename: app/core/config.py

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    # Azure OpenAI Settings
    azure_openai_api_key: str
    azure_openai_endpoint: str
    azure_openai_deployment: str
    azure_openai_api_version: str

    # SQL Server Settings
    SQL_SERVER: str
    SQL_DRIVER: str

    # Hybrid Schema Retrieval Settings
    SCHEMA_CACHE_TTL_SECONDS: int = 3600
    LLM_FALLBACK_SMALL_SCHEMA_SIZE: int = 30
    DEFAULT_DATABASE: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings():
    return Settings()


# Global settings instance
settings = get_settings()
