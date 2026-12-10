"""Verify your own phone number: we call it and read out a code."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from app.api.deps import OrgContext, SessionDep, require_org_role
from app.core.ratelimit import client_ip
from app.models.tenancy import Role
from app.services import phone_verification as service

Builder = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.BUILDER))]

router = APIRouter(prefix="/orgs/{org_id}/phone-verification", tags=["phone verification"])


class VerificationStart(BaseModel):
    phone: str = Field(min_length=7, max_length=32)


class VerificationStarted(BaseModel):
    phone: str
    expires_in_s: int


class VerificationConfirm(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class VerifiedPhone(BaseModel):
    verified_phone: str


@router.post("", response_model=VerificationStarted, status_code=status.HTTP_202_ACCEPTED)
async def start(body: VerificationStart, ctx: Builder, session: SessionDep, request: Request) -> VerificationStarted:
    """Call the number and read out a six-digit code. A few calls a day at most."""
    verification = await service.start(session, ctx.org, ctx.user, body.phone, client_ip(request))
    return VerificationStarted(phone=verification.phone, expires_in_s=int(service.CODE_TTL.total_seconds()))


@router.post("/confirm", response_model=VerifiedPhone)
async def confirm(body: VerificationConfirm, ctx: Builder, session: SessionDep) -> VerifiedPhone:
    """Type in the code you heard. The number becomes your verified phone."""
    user = await service.confirm(session, ctx.user, body.code)
    return VerifiedPhone(verified_phone=user.verified_phone)
