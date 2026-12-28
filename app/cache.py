"""Redis cache-aside for the dashboard summary.

PostgreSQL stays the source of truth. Redis only holds one small,
rebuildable value (counts by status + follow-up counts) under a single
key with a short TTL. Every successful write deletes that key, so the
next read refills it from the database. If Redis is missing or down,
reads fall back to the database instead of failing.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)

SUMMARY_KEY = "summary:v1"


class SummaryCache(Protocol):
    def get(self) -> dict[str, Any] | None: ...

    def set(self, value: dict[str, Any]) -> None: ...

    def invalidate(self) -> None: ...

    def ping(self) -> bool: ...


class NullCache:
    """Used when no Redis is configured: every read goes to the database."""

    def get(self) -> None:
        return None

    def set(self, value: dict[str, Any]) -> None:
        return None

    def invalidate(self) -> None:
        return None

    def ping(self) -> bool:
        return False


class RedisCache:
    def __init__(self, client: Any, ttl_seconds: int = 60) -> None:
        self._client = client
        self._ttl = ttl_seconds

    def get(self) -> dict[str, Any] | None:
        try:
            raw = self._client.get(SUMMARY_KEY)
        except Exception:  # Redis down must never break a read.
            logger.warning("summary cache read failed; falling back to DB")
            return None
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None

    def set(self, value: dict[str, Any]) -> None:
        try:
            self._client.set(SUMMARY_KEY, json.dumps(value), ex=self._ttl)
        except Exception:
            logger.warning("summary cache write failed; continuing without cache")

    def invalidate(self) -> None:
        try:
            self._client.delete(SUMMARY_KEY)
        except Exception:
            # The TTL bounds how long a stale summary can survive.
            logger.warning("summary cache invalidation failed; TTL will expire it")

    def ping(self) -> bool:
        try:
            return bool(self._client.ping())
        except Exception:
            return False


def make_cache(redis_url: str | None, ttl_seconds: int) -> SummaryCache:
    if not redis_url:
        return NullCache()
    import redis

    client = redis.Redis.from_url(
        redis_url, decode_responses=True, socket_connect_timeout=2
    )
    return RedisCache(client, ttl_seconds=ttl_seconds)
