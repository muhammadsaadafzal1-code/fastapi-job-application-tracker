"""Request/response schemas (Pydantic v2)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import Status


class ApplicationCreate(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    source: str | None = Field(default=None, max_length=100)
    job_url: str | None = Field(default=None, max_length=1000)
    status: Status = Status.saved
    applied_date: date | None = None
    follow_up_date: date | None = None
    notes: str | None = None

    @field_validator("company", "role", mode="before")
    @classmethod
    def strip_required(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("job_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("job_url must start with http:// or https://")
        return value

    @model_validator(mode="after")
    def check_dates(self) -> "ApplicationCreate":
        if (
            self.applied_date
            and self.follow_up_date
            and self.follow_up_date < self.applied_date
        ):
            raise ValueError("follow_up_date cannot be before applied_date")
        return self


class ApplicationUpdate(BaseModel):
    """Partial update; omitted fields are left unchanged."""

    company: str | None = Field(default=None, min_length=1, max_length=200)
    role: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    source: str | None = Field(default=None, max_length=100)
    job_url: str | None = Field(default=None, max_length=1000)
    status: Status | None = None
    applied_date: date | None = None
    follow_up_date: date | None = None
    notes: str | None = None

    @field_validator("job_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("job_url must start with http:// or https://")
        return value


class TransitionRequest(BaseModel):
    status: Status


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company: str
    role: str
    location: str | None
    source: str | None
    job_url: str | None
    status: Status
    applied_date: date | None
    follow_up_date: date | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ApplicationPage(BaseModel):
    items: list[ApplicationOut]
    total: int
    limit: int
    offset: int


class SummaryOut(BaseModel):
    total: int
    counts_by_status: dict[str, int]
    follow_ups_due_today: int
    follow_ups_overdue: int
    cached: bool


class ImportRowError(BaseModel):
    row: int
    error: str


class ImportResult(BaseModel):
    imported: int
    skipped_duplicates: int
    errors: list[ImportRowError]
