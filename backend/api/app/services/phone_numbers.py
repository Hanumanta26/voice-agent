import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.phone_number import PhoneNumber
from app.models.tenancy import Organization, User
from app.schemas.phone_number import PhoneNumberAdminUpdate, PhoneNumberCreate, PhoneNumberOrgUpdate
from app.services.tenancy import audit


async def _ensure_org(session: AsyncSession, org_id: uuid.UUID | None) -> None:
    if org_id is not None and await session.get(Organization, org_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")


async def list_all(session: AsyncSession) -> list[PhoneNumber]:
    """Our numbers (the platform's pool). Customers' own numbers are theirs to manage."""
    return list(
        await session.scalars(select(PhoneNumber).where(PhoneNumber.trunk_id.is_(None)).order_by(PhoneNumber.e164))
    )


async def create(session: AsyncSession, body: PhoneNumberCreate, actor: User) -> PhoneNumber:
    if await session.scalar(select(PhoneNumber).where(PhoneNumber.e164 == body.e164)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{body.e164} is already added")
    await _ensure_org(session, body.org_id)
    number = PhoneNumber(e164=body.e164, label=body.label, org_id=body.org_id)  # trunk_id None: our line
    session.add(number)
    audit(session, action="number.create", actor=actor, org_id=body.org_id, target=body.e164)
    await session.commit()
    return number


async def get(session: AsyncSession, number_id: uuid.UUID, org_id: uuid.UUID | None = None) -> PhoneNumber:
    q = select(PhoneNumber).where(PhoneNumber.id == number_id)
    if org_id is not None:
        q = q.where(PhoneNumber.org_id == org_id)
    number = await session.scalar(q)
    if number is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Phone number not found")
    return number


async def admin_update(
    session: AsyncSession, number: PhoneNumber, body: PhoneNumberAdminUpdate, actor: User
) -> PhoneNumber:
    changes = body.model_dump(exclude_unset=True)
    if "org_id" in changes and changes["org_id"] != number.org_id:
        await _ensure_org(session, changes["org_id"])
        number.org_id = changes["org_id"]
        number.inbound_agent_id = None  # the old org's agent must not answer for the new org
        number.rent_paid_until = None  # the new org's first month is charged by the next rent run
        await _clear_default(session, number)
    if changes.get("label") is not None:
        number.label = changes["label"]
    audit(
        session,
        action="number.update",
        actor=actor,
        org_id=number.org_id,
        target=number.e164,
        details={k: str(v) for k, v in changes.items()},
    )
    await session.commit()
    return number


async def _clear_default(session: AsyncSession, number: PhoneNumber) -> None:
    """An org must not keep showing a number it no longer has."""
    for org in await session.scalars(select(Organization).where(Organization.default_number_id == number.id)):
        org.default_number_id = None


async def delete(session: AsyncSession, number: PhoneNumber, actor: User) -> None:
    await _clear_default(session, number)
    audit(session, action="number.delete", actor=actor, org_id=number.org_id, target=number.e164)
    await session.delete(number)
    await session.commit()


async def list_for_org(session: AsyncSession, org_id: uuid.UUID) -> list[PhoneNumber]:
    return list(
        await session.scalars(select(PhoneNumber).where(PhoneNumber.org_id == org_id).order_by(PhoneNumber.e164))
    )


async def set_inbound_agent(
    session: AsyncSession, number: PhoneNumber, body: PhoneNumberOrgUpdate, actor: User
) -> PhoneNumber:
    if body.inbound_agent_id is not None:
        agent = await session.scalar(
            select(Agent).where(Agent.id == body.inbound_agent_id, Agent.org_id == number.org_id)
        )
        if agent is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    number.inbound_agent_id = body.inbound_agent_id
    audit(
        session,
        action="number.inbound_agent",
        actor=actor,
        org_id=number.org_id,
        target=number.e164,
        details={"inbound_agent_id": str(body.inbound_agent_id)},
    )
    await session.commit()
    return number


async def find_by_e164(session: AsyncSession, e164: str) -> PhoneNumber | None:
    return await session.scalar(select(PhoneNumber).where(PhoneNumber.e164 == e164))
