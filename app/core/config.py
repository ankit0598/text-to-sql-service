# filename: app/core/config.py

from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from typing import Optional


class Settings(BaseSettings):
    # Azure OpenAI Settings
    azure_openai_api_key: str
    azure_openai_endpoint: str
    azure_openai_deployment: str
    azure_openai_api_version: str

    # SQL Server Settings
    SQL_SERVER: str
    SQL_DRIVER: str
    
    # SQL Server Authentication (for cloud/Render deployment)
    SQL_SERVER_USERNAME: Optional[str] = None
    SQL_SERVER_PASSWORD: Optional[str] = None

    # Hybrid Schema Retrieval Settings
    SCHEMA_CACHE_TTL_SECONDS: int = 3600
    LLM_FALLBACK_SMALL_SCHEMA_SIZE: int = 30
    DEFAULT_DATABASE: Optional[str] = None
    
    # Port (for Render and other hosting)
    PORT: int = 8000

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
