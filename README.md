# Job Application Tracker API

A production-shaped backend for tracking job applications through a status
pipeline, built with **FastAPI + PostgreSQL + Redis**, Docker Compose, and
GitHub Actions CI.

I built this around a real problem: once you have sent 100+ applications,
a spreadsheet stops telling you what needs a follow-up today, what is
overdue, and how many applications sit at each stage. This API answers
those three questions and refuses to let an application jump stages
silently.

## Features

- **Status pipeline** — `saved → applied → screening → interview → offer`,
  with `rejected` reachable from any active stage. Invalid jumps (for
  example `saved → interview`) are rejected with `409` and the list of
  allowed next statuses; terminal stages (`offer`, `rejected`) have no exit.
- **Follow-ups** — `GET /applications/follow-ups?due=overdue|today|upcoming|all`
  returns non-terminal applications soonest-first, with an optional
  reference date.
- **Search, filter, sort, paginate** — free-text search over
  company/role/location, filter by status or company, sort by
  created/applied/follow-up date or company.
- **Redis-cached summary** — `GET /summary` returns counts by status plus
  due-today/overdue follow-up counts. It is cache-aside: read Redis first,
  on a miss query PostgreSQL and store the result with a 60-second TTL.
  Every successful write deletes the key after committing, so the next read
  refills from the database. If Redis is down, reads fall back to
  PostgreSQL instead of failing.
- **CSV import** — upload a CSV (`company` and `role` required; location,
  source, job URL, status, dates, notes optional). Duplicates
  (same company + role + applied date) are skipped, and invalid rows are
  reported by row number instead of failing the whole import.
- **Alembic migrations** — schema changes are versioned and applied on
  container start; CI runs them against real PostgreSQL.
- **Health/readiness endpoints** — `/health` and `/ready` (database check
  plus Redis ping status).

## Architecture

```
client ──► FastAPI (app/main.py)
              │
              ├──► PostgreSQL  (source of truth, SQLAlchemy 2.x + Alembic)
              │
              └──► Redis       (one cache-aside key: summary:v1, 60s TTL)
```

- `app/models.py` — SQLAlchemy model plus the explicit transition table.
- `app/schemas.py` — Pydantic request/response validation.
- `app/cache.py` — cache-aside summary cache with graceful Redis-down
  fallback (`NullCache` when no Redis is configured).
- `app/main.py` — routes: CRUD, transitions, follow-ups, summary, import.
- `alembic/` — migrations. `tests/` — pytest suite (fakeredis for cache
  tests, a broken-Redis stub for the fallback test).

**Why cache the summary but not the list?** The summary is one small,
predictable result that a dashboard reads repeatedly. Lists have many
search/filter/sort/page combinations, so caching them would create many
keys and more chances to serve stale data. PostgreSQL stays the source of
truth either way — clearing Redis loses nothing.

## Run it

### Docker Compose (app + PostgreSQL + Redis)

```bash
docker compose up --build
```

Then open <http://localhost:8000/docs> for the interactive API docs.
Migrations run automatically before the API starts.

### Local development (SQLite fallback, no Redis)

SQLite and no-cache mode exist only so the API runs with zero setup for
development and tests — PostgreSQL + Redis via Compose is the intended
runtime.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Configuration is via environment variables; see `.env.example`
(`DATABASE_URL`, `REDIS_URL`, `CACHE_TTL_SECONDS`). The Compose passwords
are local-development placeholders, not real secrets.

### Try the sample import

`data/sample_applications.csv` contains clearly labelled **synthetic**
sample rows (no real application data):

```bash
curl -F "file=@data/sample_applications.csv" http://localhost:8000/applications/import
curl http://localhost:8000/summary
curl "http://localhost:8000/applications/follow-ups?due=overdue"
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

**28 tests, all passing** at the time of writing, covering CRUD and
validation, valid/invalid pipeline transitions, search/filter/pagination,
follow-up buckets, CSV import (happy path, duplicates, bad rows, missing
columns), summary counts, cache hit/invalidation, and behaviour when Redis
is down. GitHub Actions runs the same suite on every push against real
PostgreSQL and Redis service containers, including `alembic upgrade head`
against PostgreSQL.

## Honest limitations

- **No authentication or multi-user support.** This is a single-user
  tracker by design; do not expose it publicly without adding auth first.
- **No frontend and no production deployment** — it runs locally or via
  Compose; no users or uptime are claimed.
- The summary's due/overdue counts are computed against the server's
  current date and can be up to the cache TTL (60s) stale after midnight
  or a write whose invalidation failed; the TTL bounds that window.
- Duplicate detection on import is exact company+role+applied-date
  (case-insensitive), not fuzzy matching.
- Tests run locally against in-memory SQLite for speed; PostgreSQL-specific
  behaviour is exercised in CI (migrations + the same suite with service
  containers), not by a separate integration suite.

## License

MIT — see `LICENSE`.
