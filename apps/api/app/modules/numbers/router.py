import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.deps import OrgContext, PlatformAdmin, SessionDep, require_org_role
from app.modules.numbers import service
from app.modules.numbers.schemas import PhoneNumberAdminUpdate, PhoneNumberCreate, PhoneNumberOrgUpdate, PhoneNumberOut
from app.modules.tenancy.models import Role

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
Builder = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.BUILDER))]

# --- platform admin: the pool of DIDs -----------------------------------------------------------------

admin_router = APIRouter(prefix="/v1/admin/phone-numbers", tags=["phone numbers"])


@admin_router.get("", response_model=list[PhoneNumberOut])
async def list_numbers(session: SessionDep, admin: PlatformAdmin) -> list[PhoneNumberOut]:
    return [PhoneNumberOut.model_validate(n) for n in await service.list_all(session)]


@admin_router.post("", response_model=PhoneNumberOut, status_code=status.HTTP_201_CREATED)
async def add_number(body: PhoneNumberCreate, session: SessionDep, admin: PlatformAdmin) -> PhoneNumberOut:
    return PhoneNumberOut.model_validate(await service.create(session, body, admin))


@admin_router.patch("/{number_id}", response_model=PhoneNumberOut)
async def update_number(
    number_id: uuid.UUID, body: PhoneNumberAdminUpdate, session: SessionDep, admin: PlatformAdmin
) -> PhoneNumberOut:
    number = await service.get(session, number_id)
    return PhoneNumberOut.model_validate(await service.admin_update(session, number, body, admin))


@admin_router.delete("/{number_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_number(number_id: uuid.UUID, session: SessionDep, admin: PlatformAdmin) -> None:
    await service.delete(session, await service.get(session, number_id), admin)


# --- org: numbers assigned to it ----------------------------------------------------------------------

org_router = APIRouter(prefix="/v1/orgs/{org_id}/phone-numbers", tags=["phone numbers"])


@org_router.get("", response_model=list[PhoneNumberOut])
async def list_org_numbers(ctx: AnyMember, session: SessionDep) -> list[PhoneNumberOut]:
    return [PhoneNumberOut.model_validate(n) for n in await service.list_for_org(session, ctx.org.id)]


@org_router.patch("/{number_id}", response_model=PhoneNumberOut)
async def set_inbound_agent(
    number_id: uuid.UUID, body: PhoneNumberOrgUpdate, ctx: Builder, session: SessionDep
) -> PhoneNumberOut:
    number = await service.get(session, number_id, org_id=ctx.org.id)
    return PhoneNumberOut.model_validate(await service.set_inbound_agent(session, number, body, ctx.user))
