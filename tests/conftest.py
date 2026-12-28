"""Test fixtures: in-memory SQLite (test fallback only) + fakeredis.

Production runs on PostgreSQL via Docker Compose; CI also runs this
suite against real PostgreSQL + Redis service containers. SQLite here
keeps the local suite fast and dependency-free.
"""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cache import RedisCache
from app.database import Base, get_db
from app.main import app, get_cache


@pytest.fixture()
def cache() -> RedisCache:
    return RedisCache(fakeredis.FakeRedis(decode_responses=True), ttl_seconds=60)


@pytest.fixture()
def client(cache: RedisCache) -> TestClient:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_cache] = lambda: cache
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def make_application(client: TestClient):
    def _make(**overrides):
        payload = {"company": "Acme Cloud", "role": "Backend Developer"}
        payload.update(overrides)
        response = client.post("/applications", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return _make
