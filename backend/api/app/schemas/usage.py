"""Usage page response."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class UsageTotals(BaseModel):
    calls: int = 0
    minutes: float = 0
    cost_usd: float = 0
    stt_usd: float = 0
    llm_usd: float = 0
    tts_usd: float = 0
    telephony_usd: float = 0


class UsageDay(BaseModel):
    day: str
    calls: int
    minutes: float
    cost_usd: float


class UsageAgent(BaseModel):
    agent_id: uuid.UUID | None
    calls: int
    minutes: float
    cost_usd: float


class UsageOut(BaseModel):
    since: datetime
    totals: UsageTotals
    by_day: list[UsageDay]
    by_agent: list[UsageAgent]
