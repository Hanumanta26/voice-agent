import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import OrgContext, SessionDep, require_org_role
from app.models.campaign import ContactStatus
from app.models.tenancy import Role
from app.schemas.campaign import (
    CampaignCreate,
    CampaignOut,
    CampaignUpdate,
    ContactImport,
    ContactIn,
    ContactOut,
    DndIn,
    DndOut,
    ImportResult,
)
from app.services import campaigns as service

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
Manager = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.CAMPAIGN_MANAGER))]

router = APIRouter(prefix="/orgs/{org_id}/campaigns", tags=["campaigns"])
dnd_router = APIRouter(prefix="/orgs/{org_id}/dnd", tags=["campaigns"])


@router.get("", response_model=list[CampaignOut])
async def list_campaigns(ctx: AnyMember, session: SessionDep) -> list[CampaignOut]:
    return [await service.to_out(session, c) for c in await service.list_campaigns(session, ctx.org.id)]


@router.post("", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
async def create_campaign(body: CampaignCreate, ctx: Manager, session: SessionDep) -> CampaignOut:
    return await service.to_out(session, await service.create_campaign(session, ctx.org, body, ctx.user))


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign(campaign_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> CampaignOut:
    return await service.to_out(session, await service.get_campaign(session, ctx.org.id, campaign_id))


@router.patch("/{campaign_id}", response_model=CampaignOut)
async def update_campaign(
    campaign_id: uuid.UUID, body: CampaignUpdate, ctx: Manager, session: SessionDep
) -> CampaignOut:
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    return await service.to_out(session, await service.update_campaign(session, campaign, body, ctx.user))


@router.delete("/{campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campaign(campaign_id: uuid.UUID, ctx: Manager, session: SessionDep) -> None:
    await service.delete_campaign(session, await service.get_campaign(session, ctx.org.id, campaign_id), ctx.user)


@router.post("/{campaign_id}/start", response_model=CampaignOut)
async def start(campaign_id: uuid.UUID, ctx: Manager, session: SessionDep) -> CampaignOut:
    """Start dialling, or resume a paused campaign. Calls only go out inside the calling-hours window."""
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    return await service.to_out(session, await service.change_state(session, campaign, "start", ctx.user))


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
async def pause(campaign_id: uuid.UUID, ctx: Manager, session: SessionDep) -> CampaignOut:
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    return await service.to_out(session, await service.change_state(session, campaign, "pause", ctx.user))


@router.post("/{campaign_id}/cancel", response_model=CampaignOut)
async def cancel(campaign_id: uuid.UUID, ctx: Manager, session: SessionDep) -> CampaignOut:
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    return await service.to_out(session, await service.change_state(session, campaign, "cancel", ctx.user))


@router.post("/{campaign_id}/contacts/import", response_model=ImportResult)
async def import_contacts(
    campaign_id: uuid.UUID, body: ContactImport, ctx: Manager, session: SessionDep
) -> ImportResult:
    """Upload a CSV (as text). Needs a `phone` column; `name` and `consent` are special, the rest become variables.
    Consent is never assumed: add a `consent` column (yes / no) or set `consent_confirmed`."""
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    return await service.import_csv(
        session, campaign, body.csv, consent_confirmed=body.consent_confirmed, actor=ctx.user
    )


@router.post("/{campaign_id}/contacts", response_model=ImportResult)
async def add_contacts(
    campaign_id: uuid.UUID, body: list[ContactIn], ctx: Manager, session: SessionDep
) -> ImportResult:
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    return await service.add_contacts(session, campaign, body)


@router.get("/{campaign_id}/contacts", response_model=list[ContactOut])
async def list_contacts(
    campaign_id: uuid.UUID,
    ctx: AnyMember,
    session: SessionDep,
    status_filter: Annotated[ContactStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ContactOut]:
    campaign = await service.get_campaign(session, ctx.org.id, campaign_id)
    rows = await service.list_contacts(session, campaign, status_filter=status_filter, limit=limit, offset=offset)
    return [ContactOut.model_validate(c) for c in rows]


@dnd_router.get("", response_model=list[DndOut])
async def list_dnd(ctx: AnyMember, session: SessionDep) -> list[DndOut]:
    return [DndOut.model_validate(d) for d in await service.list_dnd(session, ctx.org.id)]


@dnd_router.post("", status_code=status.HTTP_201_CREATED)
async def add_dnd(body: DndIn, ctx: Manager, session: SessionDep) -> dict[str, int]:
    """Add numbers the org must never call. Waiting contacts with these numbers are skipped everywhere."""
    return {"added": await service.add_dnd(session, ctx.org.id, body.phones, body.reason, ctx.user)}


@dnd_router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_dnd(entry_id: uuid.UUID, ctx: Manager, session: SessionDep) -> None:
    await service.remove_dnd(session, ctx.org.id, entry_id, ctx.user)
