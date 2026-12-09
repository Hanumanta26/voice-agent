"""Responses of the platform admin console (/v1/admin). Everything here spans all organizations."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

from app.models.call import CallDirection, CallStatus
from app.models.campaign import CampaignStatus
from app.models.tenancy import OrgStatus, Role

Severity = Literal["info", "warning", "critical"]
CheckStatus = Literal["ok", "warn", "down", "off"]


class Reason(BaseModel):
    """Why a platform admin did something sensitive. Stored in the audit log."""

    reason: str = Field(min_length=3, max_length=500)


# --- command center -----------------------------------------------------------------------------------


class LiveCounts(BaseModel):
    queued: int = 0
    ringing: int = 0
    in_progress: int = 0
    total: int = 0
    capacity: int = 0  # sum of concurrency limits of active organizations


class PeriodTotals(BaseModel):
    calls: int = 0
    connected: int = 0
    failed: int = 0
    minutes: float = 0
    cost_usd: float = 0
    outbound: int = 0
    outbound_connected: int = 0
    answer_rate: float | None = None  # outbound connected / outbound placed
    failure_rate: float | None = None  # failed / finished
    p50_reply_ms: float | None = None
    p95_reply_ms: float | None = None


class HourBucket(BaseModel):
    hour: datetime
    completed: int = 0
    ended_early: int = 0
    failed: int = 0


class TopOrg(BaseModel):
    org_id: uuid.UUID
    name: str
    calls: int
    minutes: float
    failure_rate: float | None
    usual_minutes: float  # average per day over the 7 days before


class AttentionItem(BaseModel):
    severity: Severity
    kind: str
    title: str
    detail: str
    org_id: uuid.UUID | None = None
    href: str | None = None


class PlatformCounts(BaseModel):
    orgs_active: int
    orgs_suspended: int
    users: int
    platform_admins: int
    agents: int
    numbers_assigned: int
    numbers_free: int


class OverviewOut(BaseModel):
    generated_at: datetime
    live: LiveCounts
    last_24h: PeriodTotals
    previous_24h: PeriodTotals
    hourly: list[HourBucket]
    top_orgs: list[TopOrg]
    attention: list[AttentionItem]
    counts: PlatformCounts


# --- health -------------------------------------------------------------------------------------------


class HealthCheck(BaseModel):
    key: str
    label: str
    group: Literal["core", "voice", "jobs", "integrations"]
    status: CheckStatus
    detail: str
    latency_ms: float | None = None


class HealthOut(BaseModel):
    checked_at: datetime
    status: CheckStatus
    checks: list[HealthCheck]


# --- live calls and the call log ----------------------------------------------------------------------


class AdminCall(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    org_name: str
    agent_id: uuid.UUID | None
    agent_name: str | None
    campaign_id: uuid.UUID | None
    direction: CallDirection
    status: CallStatus
    from_number: str | None  # masked to the last 4 digits
    to_number: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    duration_s: float | None
    end_reason: str
    avg_reply_ms: float | None = None
    flags: list[str] = Field(default_factory=list)  # stuck_in_queue | long_call


class OrgLoad(BaseModel):
    org_id: uuid.UUID
    name: str
    live: int
    limit: int


class LiveCallsOut(BaseModel):
    calls: list[AdminCall]
    load: list[OrgLoad]
    capacity: int


class CallPage(BaseModel):
    items: list[AdminCall]
    total: int


# --- call quality -------------------------------------------------------------------------------------


class LatencySummary(BaseModel):
    calls_measured: int = 0
    turns: int = 0
    p50_reply_ms: float | None = None
    p95_reply_ms: float | None = None
    avg_eou_ms: float | None = None
    avg_llm_ttft_ms: float | None = None
    avg_tts_ttfb_ms: float | None = None
    interruptions_per_call: float | None = None


class QualityDay(BaseModel):
    day: str
    calls: int
    failed: int
    p50_reply_ms: float | None
    p95_reply_ms: float | None


class OutcomeMix(BaseModel):
    finished: int = 0
    completed: int = 0
    ended_by_caller: int = 0
    failed: int = 0
    early_hangups: int = 0  # connected, under 10 s


class ReasonCount(BaseModel):
    reason: str
    count: int


class AgentQuality(BaseModel):
    agent_id: uuid.UUID
    agent_name: str
    org_id: uuid.UUID
    org_name: str
    calls: int
    failure_rate: float
    p95_reply_ms: float | None


class QualityOut(BaseModel):
    days: int
    latency: LatencySummary
    by_day: list[QualityDay]
    outcomes: OutcomeMix
    failures: list[ReasonCount]
    agent_join_p50_ms: float | None
    agent_join_p95_ms: float | None
    worst_agents: list[AgentQuality]


# --- organizations ------------------------------------------------------------------------------------


class AdminOrgRow(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: OrgStatus
    concurrency_limit: int
    retention_days: int
    created_at: datetime
    deleted_at: datetime | None
    members: int
    agents: int
    numbers: int
    live_calls: int
    calls_30d: int
    minutes_30d: float
    cost_30d: float
    failure_rate_7d: float | None
    last_call_at: datetime | None


class UsageDay(BaseModel):
    day: str
    calls: int
    connected: int
    minutes: float
    cost_usd: float


class OrgMemberRow(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    last_login_at: datetime | None


class OrgAgentRow(BaseModel):
    id: uuid.UUID
    name: str
    calls_30d: int
    p95_reply_ms: float | None
    failure_rate: float | None


class OrgNumberRow(BaseModel):
    id: uuid.UUID
    e164: str
    agent_name: str | None


class OrgCampaignRow(BaseModel):
    id: uuid.UUID
    name: str
    status: CampaignStatus


class AuditRow(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID | None
    org_name: str | None
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    action: str
    target: str
    details: dict[str, Any]
    reason: str
    ip: str | None
    created_at: datetime


class AdminOrgDetail(AdminOrgRow):
    notes: str
    webhook_count: int
    webhook_failures_7d: int
    api_keys_active: int
    p95_reply_ms_30d: float | None
    usage: list[UsageDay]
    members_list: list[OrgMemberRow]
    agents_list: list[OrgAgentRow]
    numbers_list: list[OrgNumberRow]
    campaigns_list: list[OrgCampaignRow]
    recent_audit: list[AuditRow]


class OrgDelete(Reason):
    confirm_slug: str


# --- users --------------------------------------------------------------------------------------------


class UserOrgRef(BaseModel):
    id: uuid.UUID
    name: str
    role: Role


class AdminUserRow(BaseModel):
    sign_in_method: str
    id: uuid.UUID
    email: str
    full_name: str
    is_platform_admin: bool
    is_active: bool
    locked: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    orgs: list[UserOrgRef]


class UserPage(BaseModel):
    items: list[AdminUserRow]
    total: int


class AuthEventRow(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    email: str
    ok: bool
    failure: str
    ip: str | None
    user_agent: str
    created_at: datetime


class AdminUserDetail(AdminUserRow):
    failed_logins: int
    locked_until: datetime | None
    sign_ins: list[AuthEventRow]
    actions: list[AuditRow]


class AdminUserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(default="", max_length=200)
    is_platform_admin: bool = False
    org_id: uuid.UUID | None = None
    role: Role | None = None


class TempPassword(BaseModel):
    user: AdminUserRow
    temp_password: str = Field(description="Shown once. The user must change it at the next sign-in.")


class PlatformAdminChange(Reason):
    is_platform_admin: bool


# --- audit --------------------------------------------------------------------------------------------


class AuditPage(BaseModel):
    items: list[AuditRow]
    total: int
    actions: list[str]


class AuthEventPage(BaseModel):
    items: list[AuthEventRow]
    total: int
    failed_24h: int
    locked_now: int


# --- campaigns ----------------------------------------------------------------------------------------


class AdminCampaign(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    org_name: str
    name: str
    status: CampaignStatus
    agent_name: str | None
    total: int
    pending: int
    done: int
    created_at: datetime
    started_at: datetime | None
