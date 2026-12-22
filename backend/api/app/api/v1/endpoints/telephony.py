"""Phone lines and money in the console.

Org: its balance and prices, its own SIP lines (bring your own carrier) and the number calls show by default.
Platform admin: the price list and credit top-ups.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import OrgContext, PlatformAdmin, SessionDep, require_customer, require_org_role
from app.models.phone_number import PhoneNumber
from app.models.telephony import CreditKind
from app.models.tenancy import Organization, Role
from app.schemas.phone_number import PhoneNumberOut
from app.schemas.telephony import (
    AdminRates,
    AdminRatesIn,
    BillingOut,
    CreditIn,
    CreditTransactionOut,
    DefaultNumberIn,
    OwnNumberIn,
    PricesOut,
    TrunkCreate,
    TrunkOut,
    TrunkUpdate,
)
from app.services import billing, trunks
from app.services.tenancy import audit
from app.telephony import provisioning
from app.utils.netsafe import UnsafeUrl, assert_public_host

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
Manager = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN))]


async def _billing(session: SessionDep, org: Organization) -> BillingOut:
    r = await billing.rates(session)
    return BillingOut(
        plan=org.plan.value,
        pays=billing.pays(org),
        balance_paise=org.balance_paise,
        prices=PricesOut(
            phone_minute_paise=r.phone_minute_paise,
            ai_minute_paise=r.ai_minute_paise,
            number_month_paise=r.number_month_paise,
            pulse_s=r.pulse_s,
        ),
        default_number_id=org.default_number_id,
        transactions=[CreditTransactionOut.model_validate(t) for t in await billing.transactions(session, org.id)],
    )


# --- org ------------------------------------------------------------------------------------------------------------

router = APIRouter(prefix="/orgs/{org_id}", tags=["billing & phone lines"])


@router.get("/billing", response_model=BillingOut)
async def get_billing(ctx: AnyMember, session: SessionDep) -> BillingOut:
    """Balance, prices and recent charges. Calls on our line and AI minutes are paid from the balance."""
    return await _billing(session, ctx.org)


lines = APIRouter(prefix="/orgs/{org_id}", tags=["billing & phone lines"], dependencies=[Depends(require_customer)])


@lines.put("/default-number", response_model=BillingOut)
async def set_default_number(body: DefaultNumberIn, ctx: Manager, session: SessionDep) -> BillingOut:
    """The number outbound calls show. One of yours on your own SIP line means those calls go out on that line."""
    org = await trunks.set_default_number(session, ctx.org, body.number_id, ctx.user)
    return await _billing(session, org)


@lines.get("/sip-trunks", response_model=list[TrunkOut])
async def list_trunks(ctx: AnyMember, session: SessionDep) -> list[TrunkOut]:
    return [TrunkOut.of(t) for t in await trunks.list_for_org(session, ctx.org.id)]


async def _check_host(host: str, port: int) -> None:
    try:
        await assert_public_host(host, port)
    except UnsafeUrl as exc:
        raise HTTPException(422, str(exc)) from exc


@lines.post("/sip-trunks", response_model=TrunkOut, status_code=status.HTTP_201_CREATED)
async def create_trunk(body: TrunkCreate, ctx: Manager, session: SessionDep) -> TrunkOut:
    """Connect your own SIP provider. Calls on it carry no phone charges from us; your provider bills you."""
    await _check_host(body.host, body.port)
    trunk = await trunks.create(session, ctx.org, body, ctx.user)
    await provisioning.apply(trunk)
    await session.commit()
    return TrunkOut.of(trunk)


@lines.patch("/sip-trunks/{trunk_id}", response_model=TrunkOut)
async def update_trunk(trunk_id: uuid.UUID, body: TrunkUpdate, ctx: Manager, session: SessionDep) -> TrunkOut:
    trunk = await trunks.get_for_org(session, ctx.org.id, trunk_id)
    if body.host is not None or body.port is not None:
        await _check_host(body.host or trunk.host, body.port or trunk.port)
    trunk = await trunks.update(session, trunk, body, ctx.user)
    await provisioning.apply(trunk)
    await session.commit()
    return TrunkOut.of(trunk)


@lines.delete("/sip-trunks/{trunk_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_trunk(trunk_id: uuid.UUID, ctx: Manager, session: SessionDep) -> None:
    trunk = await trunks.get_for_org(session, ctx.org.id, trunk_id)
    await provisioning.remove(trunk)
    await trunks.delete(session, trunk, ctx.user)


@lines.post("/sip-trunks/{trunk_id}/connect", response_model=TrunkOut)
async def reconnect_trunk(trunk_id: uuid.UUID, ctx: Manager, session: SessionDep) -> TrunkOut:
    """Push the line to the phone switch again (after fixing something at the provider)."""
    trunk = await trunks.get_for_org(session, ctx.org.id, trunk_id)
    await provisioning.apply(trunk)
    await session.commit()
    return TrunkOut.of(trunk)


@lines.get("/sip-trunks/{trunk_id}/state")
async def trunk_state(trunk_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> dict[str, str]:
    """Whether the phone switch reaches the provider right now: online, offline, unknown, missing or unavailable."""
    trunk = await trunks.get_for_org(session, ctx.org.id, trunk_id)
    return {"state": await provisioning.state(trunk)}


@lines.post("/sip-trunks/{trunk_id}/numbers", response_model=PhoneNumberOut, status_code=status.HTTP_201_CREATED)
async def add_own_number(trunk_id: uuid.UUID, body: OwnNumberIn, ctx: Manager, session: SessionDep) -> PhoneNumberOut:
    """Add one of your numbers on this line: agents can call from it and answer calls to it."""
    trunk = await trunks.get_for_org(session, ctx.org.id, trunk_id)
    return PhoneNumberOut.model_validate(await trunks.add_number(session, ctx.org, trunk, body.e164, ctx.user))


@lines.delete("/own-numbers/{number_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_own_number(number_id: uuid.UUID, ctx: Manager, session: SessionDep) -> None:
    """Remove one of your own numbers. Our numbers are given and taken back by the platform admin."""
    number = await session.get(PhoneNumber, number_id)
    if number is None or number.org_id != ctx.org.id or number.trunk_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Phone number not found")
    if ctx.org.default_number_id == number.id:
        ctx.org.default_number_id = None
    audit(session, action="number.delete", actor=ctx.user, org_id=ctx.org.id, target=number.e164)
    await session.delete(number)
    await session.commit()


# --- platform admin -------------------------------------------------------------------------------------------------

admin_router = APIRouter(prefix="/admin", tags=["admin"])


def _admin_rates(r: billing.Rates) -> AdminRates:
    return AdminRates(
        phone_minute_paise=r.phone_minute_paise,
        ai_minute_paise=r.ai_minute_paise,
        number_month_paise=r.number_month_paise,
        pulse_s=r.pulse_s,
        carrier_minute_paise=r.carrier_minute_paise,
    )


@admin_router.get("/rates", response_model=AdminRates)
async def get_rates(session: SessionDep, admin: PlatformAdmin) -> AdminRates:
    return _admin_rates(await billing.rates(session))


@admin_router.put("/rates", response_model=AdminRates)
async def put_rates(body: AdminRatesIn, session: SessionDep, admin: PlatformAdmin) -> AdminRates:
    """Change prices. They apply to calls started from now on; ended calls keep the price they ran at."""
    audit(session, action="rates.update", actor=admin, details={k: str(v) for k, v in body.model_dump().items()})
    return _admin_rates(await billing.save_rates(session, body.model_dump()))


@admin_router.get("/orgs/{org_id}/billing", response_model=BillingOut)
async def org_billing(org_id: uuid.UUID, session: SessionDep, admin: PlatformAdmin) -> BillingOut:
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return await _billing(session, org)


@admin_router.post("/orgs/{org_id}/credit", response_model=BillingOut)
async def add_credit(org_id: uuid.UUID, body: CreditIn, session: SessionDep, admin: PlatformAdmin) -> BillingOut:
    """Record a payment (TOPUP) or a correction (ADJUSTMENT, either sign) on the org's balance."""
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    if body.kind == "TOPUP" and body.amount_paise <= 0:
        raise HTTPException(422, "A top-up must be a positive amount")
    audit(session, action="org.credit", actor=admin, org_id=org.id, details={"amount_paise": str(body.amount_paise)})
    await billing.add_credit(session, org, body.amount_paise, kind=CreditKind(body.kind), note=body.note, actor=admin)
    return await _billing(session, org)
