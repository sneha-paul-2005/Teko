"""Shapes of the dashboard data. All money is in paise."""
import uuid
from datetime import datetime

from pydantic import BaseModel


class Summary(BaseModel):
    total_cases: int
    by_status: dict[str, int]
    by_failure_type: dict[str, int]
    at_risk: int        # every failed amount
    recovered: int
    pending: int        # still being worked on
    escalated: int      # waiting for a person
    closed: int         # given up
    recovery_rate: float  # recovered as a percentage of at_risk
    daily: list[tuple[str, int]]  # failed amount per day, last 7 days (Indian time)


class CaseRow(BaseModel):
    id: uuid.UUID
    status: str
    failure_type: str | None
    amount_at_risk: int
    amount_recovered: int
    attempts: int
    customer_email: str | None
    created_at: datetime
    next_action_at: datetime | None


class CasePage(BaseModel):
    total: int
    items: list[CaseRow]


class TimelineEntry(BaseModel):
    at: datetime
    stage: str
    actor: str
    decision: str
    reason: str


class CaseDetail(CaseRow):
    timeline: list[TimelineEntry]
