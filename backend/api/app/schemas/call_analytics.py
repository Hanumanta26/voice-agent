"""Call analytics response."""

from datetime import datetime

from pydantic import BaseModel


class AnalyticsTotals(BaseModel):
    calls: int = 0
    connected: int = 0  # the person picked up and the agent spoke
    connect_rate: float = 0  # connected / phone calls placed, 0 to 1
    avg_duration_s: float = 0
    total_minutes: float = 0
    failed: int = 0


class OutcomeCount(BaseModel):
    outcome: str
    count: int


class DayCount(BaseModel):
    day: str
    calls: int
    connected: int


class FailureCount(BaseModel):
    reason: str
    count: int


class AnalyticsOut(BaseModel):
    since: datetime
    totals: AnalyticsTotals
    outcomes: list[OutcomeCount]
    by_day: list[DayCount]
    failures: list[FailureCount]
