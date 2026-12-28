"""Database models."""

from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class Status(str, enum.Enum):
    saved = "saved"
    applied = "applied"
    screening = "screening"
    interview = "interview"
    offer = "offer"
    rejected = "rejected"


TERMINAL_STATUSES = frozenset({Status.offer, Status.rejected})

# The pipeline is explicit: one forward step at a time, or rejection from
# any non-terminal stage. Terminal stages have no outgoing transitions.
ALLOWED_TRANSITIONS: dict[Status, frozenset[Status]] = {
    Status.saved: frozenset({Status.applied, Status.rejected}),
    Status.applied: frozenset({Status.screening, Status.rejected}),
    Status.screening: frozenset({Status.interview, Status.rejected}),
    Status.interview: frozenset({Status.offer, Status.rejected}),
    Status.offer: frozenset(),
    Status.rejected: frozenset(),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    company: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(200), index=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    job_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[Status] = mapped_column(
        String(20), default=Status.saved, index=True
    )
    applied_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    follow_up_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
