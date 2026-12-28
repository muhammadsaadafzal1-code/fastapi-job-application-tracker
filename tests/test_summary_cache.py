"""Summary counts, Redis cache-aside, invalidation, and Redis-down tests."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.cache import SUMMARY_KEY, RedisCache
from app.main import app, get_cache


def test_summary_counts_by_status(client, make_application):
    make_application()
    make_application(company="Beta", status="applied")
    make_application(company="Gamma", status="applied")
    summary = client.get("/summary").json()
    assert summary["total"] == 3
    assert summary["counts_by_status"]["saved"] == 1
    assert summary["counts_by_status"]["applied"] == 2
    assert summary["counts_by_status"]["offer"] == 0
    assert summary["cached"] is False


def test_second_summary_read_is_cached(client, cache, make_application):
    make_application()
    first = client.get("/summary").json()
    assert first["cached"] is False
    assert cache._client.exists(SUMMARY_KEY)
    second = client.get("/summary").json()
    assert second["cached"] is True
    assert second["total"] == first["total"]


def test_write_invalidates_cached_summary(client, make_application):
    make_application()
    assert client.get("/summary").json()["total"] == 1
    assert client.get("/summary").json()["cached"] is True
    make_application(company="Beta Labs")
    refreshed = client.get("/summary").json()
    assert refreshed["cached"] is False
    assert refreshed["total"] == 2


def test_transition_invalidates_cached_summary(client, make_application):
    created = make_application()
    client.get("/summary")
    client.post(
        f"/applications/{created['id']}/transition", json={"status": "applied"}
    )
    summary = client.get("/summary").json()
    assert summary["cached"] is False
    assert summary["counts_by_status"]["applied"] == 1


def test_summary_follow_up_counts(client, make_application):
    today = date.today()
    make_application(
        company="Due Today Co",
        status="applied",
        follow_up_date=today.isoformat(),
    )
    make_application(
        company="Overdue Co",
        status="applied",
        follow_up_date=(today - timedelta(days=3)).isoformat(),
    )
    make_application(  # terminal: must not count as overdue
        company="Closed Co",
        status="rejected",
        follow_up_date=(today - timedelta(days=3)).isoformat(),
    )
    summary = client.get("/summary").json()
    assert summary["follow_ups_due_today"] == 1
    assert summary["follow_ups_overdue"] == 1


class BrokenRedis:
    """Every operation raises, like a Redis server that is down."""

    def get(self, key):
        raise ConnectionError("redis down")

    def set(self, key, value, ex=None):
        raise ConnectionError("redis down")

    def delete(self, key):
        raise ConnectionError("redis down")

    def ping(self):
        raise ConnectionError("redis down")


def test_redis_down_falls_back_to_database(client, make_application):
    make_application()
    app.dependency_overrides[get_cache] = lambda: RedisCache(BrokenRedis())
    try:
        with TestClient(app, raise_server_exceptions=False) as broken_client:
            summary = broken_client.get("/summary")
            assert summary.status_code == 200
            assert summary.json()["total"] == 1
            assert summary.json()["cached"] is False
            # Writes still succeed while Redis is down.
            created = broken_client.post(
                "/applications", json={"company": "Beta", "role": "ML Engineer"}
            )
            assert created.status_code == 201
    finally:
        app.dependency_overrides.pop(get_cache, None)
