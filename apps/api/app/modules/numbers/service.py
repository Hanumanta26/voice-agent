import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agents.models import Agent
from app.modules.numbers.models import PhoneNumber
from app.modules.numbers.schemas import PhoneNumberAdminUpdate, PhoneNumberCreate, PhoneNumberOrgUpdate
from app.modules.tenancy.models import Organization, User
from app.modules.tenancy.service import audit


async def _ensure_org(session: AsyncSession, org_id: uuid.UUID | None) -> None:
    if org_id is not None and await session.get(Organization, org_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")


async def list_all(session: AsyncSession) -> list[PhoneNumber]:
    return list(await session.scalars(select(PhoneNumber).order_by(PhoneNumber.e164)))


async def create(session: AsyncSession, body: PhoneNumberCreate, actor: User) -> PhoneNumber:
    if await session.scalar(select(PhoneNumber).where(PhoneNumber.e164 == body.e164)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{body.e164} is already added")
    await _ensure_org(session, body.org_id)
    number = PhoneNumber(e164=body.e164, label=body.label, org_id=body.org_id)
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


async def delete(session: AsyncSession, number: PhoneNumber, actor: User) -> None:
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
