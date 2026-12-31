"""Application configuration, read from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_ROOT.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


class Settings(BaseSettings):
    """Runtime settings.

    The default database URL is a local SQLite file so that a fresh checkout
    runs with no infrastructure. PostgreSQL is the target for deployment and is
    selected by setting ``QUOROMEX_DATABASE_URL``; the ORM models are written
    against both, with JSON metadata stored as JSONB on PostgreSQL.
    """

    model_config = SettingsConfigDict(
        env_prefix="QUOROMEX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "QUOROMEX 2.0"
    environment: str = Field(default="development")
    debug: bool = Field(default=True)

    database_url: str = Field(default=f"sqlite:///{PROJECT_ROOT / 'quoromex.db'}")
    database_echo: bool = Field(default=False)

    api_prefix: str = "/api/v1"
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://localhost:8000")

    #: Shared-secret API key. Left unset, authenticated routes are open and the
    #: application says so loudly at startup rather than pretending to be secure.
    api_key: str | None = Field(default=None)

    log_level: str = Field(default="INFO")

    #: Hard ceilings so an API caller cannot ask for an unbounded computation.
    max_simulation_duration_hours: float = 10_000.0
    max_simulation_points: int = 50_000
    max_scenarios_per_request: int = 10

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgresql", "postgres"))

    @property
    def auth_enabled(self) -> bool:
        return bool(self.api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()


__all__ = ["Settings", "get_settings", "PROJECT_ROOT", "BACKEND_ROOT", "FRONTEND_DIR"]
