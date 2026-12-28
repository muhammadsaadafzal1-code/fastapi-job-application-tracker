"""Job Application Tracker API.

A single-user backend for tracking job applications through a status
pipeline (saved -> applied -> screening -> interview -> offer/rejected),
with follow-up dates, search/filter/pagination, CSV import, and a
Redis-cached dashboard summary. PostgreSQL is the source of truth;
SQLite is only a local-dev/test fallback. There is deliberately no auth
system in this scope, so do not expose it publicly as-is.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Literal

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from .cache import SummaryCache, make_cache
from .config import settings
from .database import get_db
from .models import ALLOWED_TRANSITIONS, TERMINAL_STATUSES, Application, Status
from .schemas import (
    ApplicationCreate,
    ApplicationOut,
    ApplicationPage,
    ApplicationUpdate,
    ImportResult,
    ImportRowError,
    SummaryOut,
    TransitionRequest,
)

app = FastAPI(
    title="Job Application Tracker API",
    description=(
        "Track job applications through a status pipeline, with follow-up "
        "dates, CSV import, and a Redis-cached summary. PostgreSQL-backed; "
        "single-user, no auth in this scope."
    ),
    version="1.0.0",
)

_cache: SummaryCache = make_cache(settings.redis_url, settings.cache_ttl_seconds)


def get_cache() -> SummaryCache:
    return _cache


def _get_or_404(db: Session, application_id: int) -> Application:
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


def _check_transition(current: Status, target: Status) -> None:
    if target == current:
        return
    if target not in ALLOWED_TRANSITIONS[current]:
        allowed = sorted(s.value for s in ALLOWED_TRANSITIONS[current])
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot move from '{current.value}' to '{target.value}'. "
                f"Allowed next statuses: {allowed or 'none (terminal)'}"
            ),
        )


def _commit(db: Session, cache: SummaryCache) -> None:
    db.commit()
    # Invalidate after the write commits, so a refill can never read
    # pre-commit data and cache it.
    cache.invalidate()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready(
    db: Session = Depends(get_db), cache: SummaryCache = Depends(get_cache)
) -> dict[str, object]:
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok", "redis": cache.ping()}


@app.post("/applications", response_model=ApplicationOut, status_code=201)
def create_application(
    payload: ApplicationCreate,
    db: Session = Depends(get_db),
    cache: SummaryCache = Depends(get_cache),
) -> Application:
    application = Application(**payload.model_dump())
    db.add(application)
    _commit(db, cache)
    db.refresh(application)
    return application


_SORT_COLUMNS = {
    "created_at": Application.created_at,
    "applied_date": Application.applied_date,
    "follow_up_date": Application.follow_up_date,
    "company": Application.company,
}


@app.get("/applications", response_model=ApplicationPage)
def list_applications(
    q: str | None = Query(default=None, description="Search company/role/location"),
    status: Status | None = None,
    company: str | None = None,
    sort: Literal["created_at", "applied_date", "follow_up_date", "company"] = (
        "created_at"
    ),
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ApplicationPage:
    stmt = select(Application)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            or_(
                Application.company.ilike(pattern),
                Application.role.ilike(pattern),
                Application.location.ilike(pattern),
            )
        )
    if status is not None:
        stmt = stmt.where(Application.status == status)
    if company:
        stmt = stmt.where(Application.company.ilike(f"%{company}%"))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    column = _SORT_COLUMNS[sort]
    stmt = stmt.order_by(column.asc() if order == "asc" else column.desc())
    items = list(db.scalars(stmt.limit(limit).offset(offset)))
    return ApplicationPage(items=items, total=total, limit=limit, offset=offset)


@app.get("/applications/follow-ups", response_model=list[ApplicationOut])
def follow_ups(
    due: Literal["overdue", "today", "upcoming", "all"] = "all",
    on: date | None = Query(default=None, description="Reference date (default today)"),
    db: Session = Depends(get_db),
) -> list[Application]:
    """Non-terminal applications with a follow-up date, soonest first."""
    reference = on or date.today()
    stmt = (
        select(Application)
        .where(Application.follow_up_date.is_not(None))
        .where(Application.status.not_in([s.value for s in TERMINAL_STATUSES]))
    )
    if due == "overdue":
        stmt = stmt.where(Application.follow_up_date < reference)
    elif due == "today":
        stmt = stmt.where(Application.follow_up_date == reference)
    elif due == "upcoming":
        stmt = stmt.where(Application.follow_up_date > reference)
    return list(db.scalars(stmt.order_by(Application.follow_up_date.asc())))


@app.get("/applications/{application_id}", response_model=ApplicationOut)
def get_application(
    application_id: int, db: Session = Depends(get_db)
) -> Application:
    return _get_or_404(db, application_id)


@app.patch("/applications/{application_id}", response_model=ApplicationOut)
def update_application(
    application_id: int,
    payload: ApplicationUpdate,
    db: Session = Depends(get_db),
    cache: SummaryCache = Depends(get_cache),
) -> Application:
    application = _get_or_404(db, application_id)
    changes = payload.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is not None:
        _check_transition(Status(application.status), changes["status"])
    applied = changes.get("applied_date", application.applied_date)
    follow_up = changes.get("follow_up_date", application.follow_up_date)
    if applied and follow_up and follow_up < applied:
        raise HTTPException(
            status_code=422, detail="follow_up_date cannot be before applied_date"
        )
    for field, value in changes.items():
        setattr(application, field, value)
    _commit(db, cache)
    db.refresh(application)
    return application


@app.post(
    "/applications/{application_id}/transition", response_model=ApplicationOut
)
def transition_application(
    application_id: int,
    payload: TransitionRequest,
    db: Session = Depends(get_db),
    cache: SummaryCache = Depends(get_cache),
) -> Application:
    application = _get_or_404(db, application_id)
    _check_transition(Status(application.status), payload.status)
    application.status = payload.status
    _commit(db, cache)
    db.refresh(application)
    return application


@app.delete("/applications/{application_id}", status_code=204)
def delete_application(
    application_id: int,
    db: Session = Depends(get_db),
    cache: SummaryCache = Depends(get_cache),
) -> None:
    application = _get_or_404(db, application_id)
    db.delete(application)
    _commit(db, cache)


def _compute_summary(db: Session) -> dict[str, object]:
    rows = db.execute(
        select(Application.status, func.count()).group_by(Application.status)
    ).all()
    counts = {status.value: 0 for status in Status}
    for status_value, count in rows:
        counts[Status(status_value).value] = count
    today = date.today()
    active = Application.status.not_in([s.value for s in TERMINAL_STATUSES])
    due_today = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(active, Application.follow_up_date == today)
        )
        or 0
    )
    overdue = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(active, Application.follow_up_date < today)
        )
        or 0
    )
    return {
        "total": sum(counts.values()),
        "counts_by_status": counts,
        "follow_ups_due_today": due_today,
        "follow_ups_overdue": overdue,
    }


@app.get("/summary", response_model=SummaryOut)
def summary(
    db: Session = Depends(get_db), cache: SummaryCache = Depends(get_cache)
) -> SummaryOut:
    cached_value = cache.get()
    if cached_value is not None:
        return SummaryOut(**cached_value, cached=True)
    value = _compute_summary(db)
    cache.set(value)
    return SummaryOut(**value, cached=False)


_CSV_FIELDS = {
    "company",
    "role",
    "location",
    "source",
    "job_url",
    "status",
    "applied_date",
    "follow_up_date",
    "notes",
}


@app.post("/applications/import", response_model=ImportResult)
async def import_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    cache: SummaryCache = Depends(get_cache),
) -> ImportResult:
    """Import applications from CSV.

    Required columns: company, role. Optional: location, source, job_url,
    status, applied_date, follow_up_date, notes (dates as YYYY-MM-DD).
    Rows whose company+role+applied_date already exist are skipped as
    duplicates; invalid rows are reported by row number, not imported.
    """
    raw = await file.read()
    try:
        text_content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=422, detail="CSV file must be UTF-8")
    reader = csv.DictReader(io.StringIO(text_content))
    if reader.fieldnames is None or not {"company", "role"} <= {
        (name or "").strip() for name in reader.fieldnames
    }:
        raise HTTPException(
            status_code=422,
            detail="CSV must have a header row including 'company' and 'role'",
        )

    existing = {
        (company.lower(), role.lower(), applied)
        for company, role, applied in db.execute(
            select(
                Application.company, Application.role, Application.applied_date
            )
        ).all()
    }
    imported = 0
    skipped = 0
    errors: list[ImportRowError] = []
    for row_number, row in enumerate(reader, start=2):  # header is row 1
        cleaned = {
            (key or "").strip(): (value.strip() if isinstance(value, str) else value)
            for key, value in row.items()
            if (key or "").strip() in _CSV_FIELDS
        }
        cleaned = {k: (v or None) for k, v in cleaned.items()}
        try:
            payload = ApplicationCreate(**cleaned)
        except Exception as exc:  # pydantic validation error, kept readable
            errors.append(ImportRowError(row=row_number, error=str(exc)[:300]))
            continue
        key = (payload.company.lower(), payload.role.lower(), payload.applied_date)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        db.add(Application(**payload.model_dump()))
        imported += 1
    if imported:
        _commit(db, cache)
    return ImportResult(
        imported=imported, skipped_duplicates=skipped, errors=errors
    )
