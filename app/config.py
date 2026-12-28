"""Application settings, read from environment variables.

Defaults are for local development only: SQLite so the API runs with no
setup, and no Redis (the summary cache simply stays off). Docker Compose
and CI override both with PostgreSQL and Redis.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./tracker.db")
    redis_url: str | None = os.getenv("REDIS_URL") or None
    cache_ttl_seconds: int = int(os.getenv("CACHE_TTL_SECONDS", "60"))


settings = Settings()
