import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.tenancy import OrgStatus, Plan, Role


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth ---------------------------------------------------------------------------------------------


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=200)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class OrgRef(ORM):
    plan: Plan = Plan.CUSTOMER
    needs_onboarding: bool = False
    id: uuid.UUID
    name: str
    slug: str


class MembershipOut(ORM):
    org: OrgRef
    role: Role


class MeOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str = ""
    is_platform_admin: bool
    must_change_password: bool = False
    has_password: bool = True
    verified_phone: str = ""
    memberships: list[MembershipOut]


# --- organizations ------------------------------------------------------------------------------------


class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    concurrency_limit: int = Field(default=2, ge=1, le=500)
    owner_email: EmailStr
    owner_full_name: str = ""
    # Only used when the owner is a new user. Phase 0 has no email invites yet.
    owner_password: str | None = Field(default=None, min_length=8)


class OrgUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    status: OrgStatus | None = None
    concurrency_limit: int | None = Field(default=None, ge=1, le=500)
    retention_days: int | None = Field(default=None, ge=0, le=3650)
    record_calls: bool | None = None
    notes: str | None = Field(default=None, max_length=5000)


class RetentionUpdate(BaseModel):
    retention_days: int = Field(ge=0, le=3650, description="0 keeps call content until you delete it")


class RecordingUpdate(BaseModel):
    record_calls: bool = Field(description="Record both sides of every call. Tell callers they are recorded.")


class OrgOut(ORM):
    plan: Plan = Plan.CUSTOMER
    trial_ends_at: datetime | None = None
    trial_seconds_left: int | None = None
    trial_seconds_limit: int = 0
    id: uuid.UUID
    name: str
    slug: str
    status: OrgStatus
    concurrency_limit: int
    retention_days: int = 0
    record_calls: bool = False
    needs_onboarding: bool = False
    use_case: str = ""
    business_description: str = ""
    created_at: datetime


UseCase = Literal["sales", "support", "booking", "reminders", "screening", "other"]
CompanySize = Literal["1-10", "11-50", "51-200", "201-1000", "1000+"]


class OnboardingIn(BaseModel):
    """The one-time workspace form after self-serve sign-up."""

    model_config = ConfigDict(extra="forbid")
    org_name: str = Field(min_length=2, max_length=200)
    use_case: UseCase
    language: Literal["en-IN", "en-US", "hi", "multi"] = "en-IN"
    business_description: str = Field(default="", max_length=300)
    company_size: CompanySize | None = None
    website: str = Field(default="", max_length=200)
    job_title: str = Field(default="", max_length=100)
    phone: str = Field(default="", max_length=32, pattern=r"^$|^\+?[0-9 ()-]{7,32}$")
    accept_terms: Literal[True]


class OnboardingOut(BaseModel):
    org: OrgOut
    agent_id: uuid.UUID


class PasswordSet(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


# --- members ------------------------------------------------------------------------------------------


class MemberCreate(BaseModel):
    email: EmailStr
    full_name: str = ""
    role: Role
    password: str | None = Field(default=None, min_length=8)


class MemberUpdate(BaseModel):
    role: Role


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    joined_at: datetime


# --- api keys -----------------------------------------------------------------------------------------


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["calls:write", "calls:read"])


class ApiKeyOut(ORM):
    id: uuid.UUID
    name: str
    lookup: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="The full key. Shown once; store it now.")


class ApiKeyIdentity(BaseModel):
    org_id: uuid.UUID
    key_id: uuid.UUID
    scopes: list[str]


# --- audit --------------------------------------------------------------------------------------------


class AuditLogOut(ORM):
    id: uuid.UUID
    org_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    target: str
    details: dict[str, Any]
    created_at: datetime
