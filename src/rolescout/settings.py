"""Runtime settings sourced from environment / .env (secrets + paths only).

Domain configuration lives in config.yaml. This module is intentionally thin:
it isolates the process environment (Dependency Inversion — the rest of the app
depends on this typed object, not on os.environ).
"""
from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    apify_token: str = Field(default="", alias="APIFY_TOKEN")
    config_path: Path = Field(default=Path("config/config.yaml"), alias="ROLESCOUT_CONFIG")
    db_path: Path = Field(default=Path("data/rolescout.sqlite3"), alias="ROLESCOUT_DB")
    out_dir: Path = Field(default=Path("output"), alias="ROLESCOUT_OUTDIR")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    def require_token(self) -> str:
        if not self.apify_token:
            raise RuntimeError(
                "APIFY_TOKEN is not set. Copy .env.example to .env and add your token."
            )
        return self.apify_token


def load_settings() -> Settings:
    return Settings()
