from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env.projects", ".env"), extra="ignore")

    app_env: Literal["local", "test", "demo", "production"] = "local"
    local_workbench_enabled: bool = True
    auth_issuer: str = ""
    project_database_url: str = ""
    local_storage_service: str = ""
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
