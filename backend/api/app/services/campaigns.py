"""Campaign lifecycle, contact import, and the dialer.

The dialer is `tick()`: the Arq worker runs it every few seconds. It is safe to run in several workers because
contacts are claimed with SKIP LOCKED and flipped to CALLING in the same transaction.
"""

import csv
import io
import logging
import re
import uuid
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.models.agent import Agent
from app.models.call import FINAL_STATUSES, Call, CallResult, CallStatus
from app.models.campaign import Campaign, CampaignStatus, Contact, ContactStatus, DndEntry
from app.models.tenancy import Organization, User
from app.schemas.campaign import (
    CampaignCreate,
    CampaignOut,
    CampaignProgress,
    CampaignUpdate,
    ContactIn,
    ImportResult,
)
from app.services import call_analysis as analysis
from app.services import calls as calls_service
from app.services import webhooks
from app.services.call_finalize import aware
from app.services.placeholders import MissingDetails
from app.services.tenancy import audit

logger = logging.getLogger(__name__)

MOBILE = re.compile(r"^\+91[6-9]\d{9}$")  # the office gateway only dials Indian mobiles
PHONE_HEADERS = ("phone", "mobile", "number", "phone_number")
NAME_HEADERS = ("name", "full_name")
CONSENT_NO = {"no", "n", "false", "0"}
CONSENT_YES = {"yes", "y", "true", "1"}
# Calls that never connected are worth another try; a connected call is done even if the caller hung up early.
MAX_DIALS_PER_TICK = 10


def clean_phone(raw: str) -> str | None:
    """Indian mobile in E.164, or None when the number can't be dialled."""
    digits = re.sub(r"[\s\-()]", "", raw.strip())
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if re.fullmatch(r"\d{10}", digits):
        digits = "+91" + digits
    elif re.fullmatch(r"91\d{10}", digits):
        digits = "+" + digits
    return digits if MOBILE.match(digits) else None


# --- campaigns -------------------------------------------------------------------------------------------


async def get_campaign(session: AsyncSession, org_id: uuid.UUID, campaign_id: uuid.UUID) -> Campaign:
    campaign = await session.scalar(select(Campaign).where(Campaign.id == campaign_id, Campaign.org_id == org_id))
    if campaign is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")
    return campaign


async def progress(session: AsyncSession, campaign_id: uuid.UUID) -> CampaignProgress:
    rows = await session.execute(
        select(Contact.status, func.count()).where(Contact.campaign_id == campaign_id).group_by(Contact.status)
    )
    counts = {ContactStatus(s): n for s, n in rows}
    actions = dict(
        (
            await session.execute(
                select(Contact.next_action, func.count())
                .where(Contact.campaign_id == campaign_id, Contact.next_action != "")
                .group_by(Contact.next_action)
            )
        ).all()
    )
    return CampaignProgress(
        hand_to_sales=actions.get("hand_to_sales", 0),
        call_back=actions.get("call_back", 0),
        do_not_call=actions.get("do_not_call", 0),
        total=sum(counts.values()),
        pending=counts.get(ContactStatus.PENDING, 0),
        calling=counts.get(ContactStatus.CALLING, 0),
        done=counts.get(ContactStatus.DONE, 0),
        exhausted=counts.get(ContactStatus.EXHAUSTED, 0),
        dnd=counts.get(ContactStatus.DND, 0),
        skipped=counts.get(ContactStatus.SKIPPED, 0),
    )


async def to_out(session: AsyncSession, campaign: Campaign) -> CampaignOut:
    out = CampaignOut.model_validate(
        {
            **{k: getattr(campaign, k) for k in CampaignOut.model_fields if k != "progress"},
            "progress": await progress(session, campaign.id),
        }
    )
    return out


async def list_campaigns(session: AsyncSession, org_id: uuid.UUID) -> list[Campaign]:
    return list(
        await session.scalars(select(Campaign).where(Campaign.org_id == org_id).order_by(Campaign.created_at.desc()))
    )


async def create_campaign(session: AsyncSession, org: Organization, body: CampaignCreate, actor: User) -> Campaign:
    agent = await session.scalar(select(Agent).where(Agent.id == body.agent_id, Agent.org_id == org.id))
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    if agent.current_version_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Agent has no saved config yet")
    campaign = Campaign(org_id=org.id, created_by=actor.id, **body.model_dump())
    session.add(campaign)
    audit(session, action="campaign.create", actor=actor, org_id=org.id, target=body.name)
    await session.commit()
    return campaign


async def update_campaign(session: AsyncSession, campaign: Campaign, body: CampaignUpdate, actor: User) -> Campaign:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(campaign, field, value)
    if campaign.window_start >= campaign.window_end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "window_end must be after window_start")
    audit(
        session, action="campaign.update", actor=actor, org_id=campaign.org_id, target=str(campaign.id), details=changes
    )
    await session.commit()
    return campaign


_TRANSITIONS: dict[str, tuple[set[CampaignStatus], CampaignStatus]] = {
    "start": ({CampaignStatus.DRAFT, CampaignStatus.PAUSED}, CampaignStatus.RUNNING),
    "pause": ({CampaignStatus.RUNNING}, CampaignStatus.PAUSED),
    "cancel": ({CampaignStatus.DRAFT, CampaignStatus.RUNNING, CampaignStatus.PAUSED}, CampaignStatus.CANCELLED),
}


async def change_state(session: AsyncSession, campaign: Campaign, action: str, actor: User) -> Campaign:
    allowed, target = _TRANSITIONS[action]
    if campaign.status not in allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {campaign.status.value.lower()} campaign cannot {action}")
    if action == "start":
        pending = await session.scalar(
            select(func.count())
            .select_from(Contact)
            .where(Contact.campaign_id == campaign.id, Contact.status == ContactStatus.PENDING)
        )
        if not pending:
            raise HTTPException(status.HTTP_409_CONFLICT, "Add contacts before starting")
        campaign.started_at = campaign.started_at or utcnow()
    campaign.status = target
    audit(session, action=f"campaign.{action}", actor=actor, org_id=campaign.org_id, target=str(campaign.id))
    await session.commit()
    return campaign


async def delete_campaign(session: AsyncSession, campaign: Campaign, actor: User) -> None:
    if campaign.status == CampaignStatus.RUNNING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Pause or cancel the campaign first")
    audit(session, action="campaign.delete", actor=actor, org_id=campaign.org_id, target=str(campaign.id))
    await session.delete(campaign)
    await session.commit()


# --- contacts and the do-not-call list --------------------------------------------------------------------


async def dnd_set(session: AsyncSession, org_id: uuid.UUID) -> set[str]:
    return set(await session.scalars(select(DndEntry.phone).where(DndEntry.org_id == org_id)))


async def _add_contacts(session: AsyncSession, campaign: Campaign, rows: list[ContactIn]) -> ImportResult:
    if campaign.status in (CampaignStatus.COMPLETED, CampaignStatus.CANCELLED):
        raise HTTPException(status.HTTP_409_CONFLICT, "This campaign is finished")
    existing = set(await session.scalars(select(Contact.phone).where(Contact.campaign_id == campaign.id)))
    dnd = await dnd_set(session, campaign.org_id)
    added = duplicates = blocked = no_consent = 0
    rejected: list[str] = []
    for n, row in enumerate(rows, start=1):
        phone = clean_phone(row.phone)
        if phone is None:
            rejected.append(f"row {n}: {row.phone!r} is not an Indian mobile number")
            continue
        if phone in existing:
            duplicates += 1
            continue
        existing.add(phone)
        if phone in dnd:
            contact_status = ContactStatus.DND
            blocked += 1
        elif not row.consent:
            contact_status = ContactStatus.SKIPPED
            no_consent += 1
        else:
            contact_status = ContactStatus.PENDING
        variables = {"name": row.name, **row.variables} if row.name else dict(row.variables)
        session.add(
            Contact(
                org_id=campaign.org_id,
                campaign_id=campaign.id,
                phone=phone,
                name=row.name,
                variables=variables,
                consent=row.consent,
                status=contact_status,
            )
        )
        added += 1
    await session.commit()
    return ImportResult(added=added, duplicates=duplicates, dnd=blocked, no_consent=no_consent, rejected=rejected[:50])


async def add_contacts(session: AsyncSession, campaign: Campaign, rows: list[ContactIn]) -> ImportResult:
    return await _add_contacts(session, campaign, rows)


async def import_csv(
    session: AsyncSession, campaign: Campaign, text: str, *, consent_confirmed: bool = False, actor: User | None = None
) -> ImportResult:
    """CSV with a header row. `phone` is required; `name` and `consent` are special; other columns become
    {variables} for the agent's prompt or flow.

    Consent is never assumed: a row is called only if its `consent` says yes, or it is empty and the importer
    confirmed that everyone in the file agreed to be called. Anything else (no, unknown words) is kept but skipped."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The CSV is empty")
    headers = {h: h.strip().lower() for h in reader.fieldnames if h}
    phone_col = next((h for h, low in headers.items() if low in PHONE_HEADERS), None)
    if phone_col is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The CSV needs a 'phone' column")
    if "consent" not in headers.values() and not consent_confirmed:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Confirm that everyone in this file agreed to be called, or add a 'consent' column (yes / no)",
        )
    rows: list[ContactIn] = []
    for raw in reader:
        if len(rows) >= 50_000:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "At most 50,000 contacts per upload")
        name = ""
        consent = consent_confirmed
        variables: dict[str, str] = {}
        for col, low in headers.items():
            value = (raw.get(col) or "").strip()
            if col == phone_col:
                continue
            if low in NAME_HEADERS:
                name = value
            elif low == "consent":
                consent = value.lower() in CONSENT_YES if value else consent_confirmed
            elif value:
                variables[re.sub(r"\W+", "_", low).strip("_")] = value
        rows.append(ContactIn(phone=raw.get(phone_col) or "", name=name[:120], variables=variables, consent=consent))
    result = await _add_contacts(session, campaign, rows)
    audit(
        session,
        action="campaign.contacts_imported",
        actor=actor,
        org_id=campaign.org_id,
        target=str(campaign.id),
        details={"added": result.added, "no_consent": result.no_consent, "consent_confirmed": consent_confirmed},
    )
    await session.commit()
    return result


async def list_contacts(
    session: AsyncSession, campaign: Campaign, *, status_filter: ContactStatus | None, limit: int, offset: int
) -> list[Contact]:
    q = select(Contact).where(Contact.campaign_id == campaign.id)
    if status_filter:
        q = q.where(Contact.status == status_filter)
    return list(await session.scalars(q.order_by(Contact.created_at, Contact.phone).limit(limit).offset(offset)))


async def add_dnd(session: AsyncSession, org_id: uuid.UUID, phones: list[str], reason: str, actor: User) -> int:
    existing = await dnd_set(session, org_id)
    added: list[str] = []
    for raw in phones:
        phone = clean_phone(raw)
        if phone and phone not in existing:
            existing.add(phone)
            added.append(phone)
            session.add(DndEntry(org_id=org_id, phone=phone, reason=reason))
    if added:
        # Contacts already waiting in any campaign must not be called either.
        waiting = await session.scalars(
            select(Contact).where(
                Contact.org_id == org_id, Contact.phone.in_(added), Contact.status == ContactStatus.PENDING
            )
        )
        for contact in waiting:
            contact.status = ContactStatus.DND
    audit(session, action="dnd.add", actor=actor, org_id=org_id, details={"count": len(added)})
    await session.commit()
    return len(added)


async def list_dnd(session: AsyncSession, org_id: uuid.UUID, limit: int = 500) -> list[DndEntry]:
    return list(
        await session.scalars(
            select(DndEntry).where(DndEntry.org_id == org_id).order_by(DndEntry.created_at.desc()).limit(limit)
        )
    )


async def remove_dnd(session: AsyncSession, org_id: uuid.UUID, entry_id: uuid.UUID, actor: User) -> None:
    entry = await session.scalar(select(DndEntry).where(DndEntry.id == entry_id, DndEntry.org_id == org_id))
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Number not on the list")
    audit(session, action="dnd.remove", actor=actor, org_id=org_id, target=entry.phone)
    await session.delete(entry)
    await session.commit()


# --- the dialer ------------------------------------------------------------------------------------------


def in_window(campaign: Campaign, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo(campaign.timezone)).time()
    start, end = time.fromisoformat(campaign.window_start), time.fromisoformat(campaign.window_end)
    return start <= local < end


async def reconcile(session: AsyncSession) -> int:
    """Turn finished calls into contact outcomes: connected = done, never connected = retry later or give up."""
    now = utcnow()
    settings = get_settings()
    stale = timedelta(seconds=settings.sip_max_call_s + settings.sip_ring_timeout_s + 120)
    rows = (
        await session.execute(
            select(Contact, Campaign, Call)
            .join(Campaign, Campaign.id == Contact.campaign_id)
            .outerjoin(Call, Call.id == Contact.last_call_id)
            .where(Contact.status == ContactStatus.CALLING)
            .with_for_update(skip_locked=True, of=Contact)
        )
    ).all()
    changed = 0
    for contact, campaign, call in rows:
        if call is not None and call.status not in FINAL_STATUSES:
            if aware(call.created_at) > now - stale:
                continue
            call.status = CallStatus.FAILED  # the agent never reported back; do not hold the contact forever
            call.end_reason = "no_report"
            call.ended_at = now
        reason = call.end_reason if call is not None else "call_missing"
        reached = call is not None and call.status in (CallStatus.COMPLETED, CallStatus.CALL_ENDED) and call.started_at
        if reached and reason not in analysis.MACHINE_END_REASONS:  # a voicemail is not the person: try again
            contact.status = ContactStatus.DONE
        elif contact.attempts >= campaign.max_attempts:
            contact.status = ContactStatus.EXHAUSTED
        else:
            contact.status = ContactStatus.PENDING
            contact.next_attempt_at = now + timedelta(minutes=campaign.retry_delay_min)
        contact.last_result = (reason or "failed")[:80]
        changed += 1
    await session.commit()
    return changed


async def _undo(session: AsyncSession, *rows: Any) -> None:
    """Roll back a call that was refused. A rollback expires every loaded row, and an async session cannot reload
    them on access: load again the ones still in use."""
    await session.rollback()
    for row in rows:
        await session.refresh(row)


async def _dial(session: AsyncSession, campaign: Campaign, org: Organization, agent: Agent, contact: Contact) -> bool:
    """Place one call. False means stop dialling this campaign for now (org full, trunk down)."""
    try:
        call = await calls_service.start_phone_call(
            session,
            org,
            agent,
            None,
            contact.phone,
            variables=contact.variables,
            metadata={"campaign_id": str(campaign.id), "contact_id": str(contact.id)},
            campaign_id=campaign.id,
            contact_id=contact.id,
        )
    except MissingDetails as exc:
        # Skip this person, not the campaign: the others may have every detail the agent needs.
        await _undo(session, campaign, org, agent, contact)
        contact.status = ContactStatus.SKIPPED
        contact.last_result = f"missing {', '.join(exc.names)}"[:80]
        await session.commit()
        return True
    except HTTPException as exc:
        await _undo(session, campaign, org, agent, contact)
        if exc.status_code == status.HTTP_502_BAD_GATEWAY:
            # The call row exists but never started: count it as an attempt and retry later.
            contact.attempts += 1
            contact.status = ContactStatus.PENDING
            contact.next_attempt_at = utcnow() + timedelta(minutes=campaign.retry_delay_min)
            contact.last_result = "dispatch_failed"
            await session.commit()
            return True
        # 429 (org at its limit), 503 (trunk not configured), ...: put the contact back and wait.
        contact.status = ContactStatus.PENDING
        await session.commit()
        logger.info("campaign %s: pausing dialling: %s", campaign.id, exc.detail)
        return False
    contact.status = ContactStatus.CALLING
    contact.attempts += 1
    contact.last_call_id = call.id
    await session.commit()
    return True


async def dial_campaign(session: AsyncSession, campaign: Campaign, now: datetime) -> int:
    org = await session.get(Organization, campaign.org_id)
    agent = await session.get(Agent, campaign.agent_id)
    if org is None or agent is None or org.status != "ACTIVE" or not in_window(campaign, now):
        return 0
    calling = await session.scalar(
        select(func.count())
        .select_from(Contact)
        .where(Contact.campaign_id == campaign.id, Contact.status == ContactStatus.CALLING)
    )
    free = min(campaign.max_concurrency - (calling or 0), MAX_DIALS_PER_TICK)
    if free <= 0:
        return 0
    dnd = await dnd_set(session, campaign.org_id)
    due = (
        await session.scalars(
            select(Contact)
            .where(
                Contact.campaign_id == campaign.id,
                Contact.status == ContactStatus.PENDING,
                (Contact.next_attempt_at.is_(None)) | (Contact.next_attempt_at <= now),
            )
            .order_by(Contact.next_attempt_at.is_(None).desc(), Contact.next_attempt_at, Contact.created_at)
            .limit(free)
            .with_for_update(skip_locked=True)
        )
    ).all()
    dialled = 0
    for contact in due:
        await session.refresh(contact)  # an earlier refused call may have expired it
        if contact.phone in dnd:
            contact.status = ContactStatus.DND
            await session.commit()
            continue
        contact.status = ContactStatus.CALLING  # claimed; _dial puts it back if the call cannot be placed
        await session.commit()
        if not await _dial(session, campaign, org, agent, contact):
            break
        dialled += 1
    return dialled


# Outcome of the last answered call -> what happens next with the person. Anything else: "review".
NEXT_ACTIONS = {
    "goal_met": "hand_to_sales",
    "interested": "hand_to_sales",
    "needs_human": "hand_to_sales",
    "callback_requested": "call_back",
    "do_not_call": "do_not_call",
    "not_interested": "closed",
    "wrong_person": "closed",
}
MAX_CALLBACKS = 2  # callbacks the dialer places by itself for one person; after that a person decides
CALLBACK_DEFAULT_DELAY = timedelta(days=1)  # "call me later" without a time


async def follow_up(session: AsyncSession, limit: int = 100) -> int:
    """Answered calls, once analysed: decide each contact's next action and act on it (schedule the callback, add
    an opt-out to the do-not-call list), then tell the org's systems (webhook lead.next_action)."""
    rows = (
        await session.execute(
            select(Contact, Campaign, Call, CallResult)
            .join(Campaign, Campaign.id == Contact.campaign_id)
            .join(Call, Call.id == Contact.last_call_id)
            .outerjoin(CallResult, CallResult.call_id == Call.id)
            .where(Contact.status == ContactStatus.DONE, Contact.next_action == "", Call.analyzed_at.is_not(None))
            .limit(limit)
            .with_for_update(skip_locked=True, of=Contact)
        )
    ).all()
    now = utcnow()
    for contact, campaign, call, result in rows:
        outcome = result.outcome if result else ""
        action = NEXT_ACTIONS.get(outcome, "review")
        callback_at = result.callback_at if result else None
        if action == "call_back":
            open_campaign = campaign.status not in (CampaignStatus.COMPLETED, CampaignStatus.CANCELLED)
            if open_campaign and contact.callbacks < MAX_CALLBACKS:
                contact.callbacks += 1
                contact.status = ContactStatus.PENDING
                contact.next_attempt_at = (
                    aware(callback_at) if callback_at and aware(callback_at) > now else now + CALLBACK_DEFAULT_DELAY
                )
        elif action == "do_not_call":
            listed = await session.scalar(
                select(DndEntry.id).where(DndEntry.org_id == contact.org_id, DndEntry.phone == contact.phone)
            )
            if listed is None:
                session.add(DndEntry(org_id=contact.org_id, phone=contact.phone, reason=f"asked on call {call.id}"))
        contact.next_action = action
        await webhooks.enqueue(
            session,
            org_id=contact.org_id,
            event="lead.next_action",
            call_id=call.id,
            data={
                "campaign_id": str(campaign.id),
                "contact_id": str(contact.id),
                "phone": contact.phone,
                "name": contact.name,
                "variables": contact.variables,
                "next_action": action,
                "callback_at": contact.next_attempt_at.isoformat()
                if contact.status == ContactStatus.PENDING and contact.next_attempt_at
                else None,
                "call_id": str(call.id),
                "outcome": outcome,
                "summary": result.summary if result else "",
                "extracted": result.extracted if result else {},
            },
        )
    await session.commit()
    return len(rows)


async def complete_finished(session: AsyncSession) -> int:
    """RUNNING campaigns with nobody left to call are COMPLETED."""
    running = list(await session.scalars(select(Campaign).where(Campaign.status == CampaignStatus.RUNNING)))
    done = 0
    for campaign in running:
        open_contacts = await session.scalar(
            select(func.count())
            .select_from(Contact)
            .where(
                Contact.campaign_id == campaign.id,
                Contact.status.in_((ContactStatus.PENDING, ContactStatus.CALLING))
                # answered, but its follow-up (maybe a callback) is not decided yet
                | ((Contact.status == ContactStatus.DONE) & (Contact.next_action == "")),
            )
        )
        if not open_contacts:
            campaign.status = CampaignStatus.COMPLETED
            done += 1
    await session.commit()
    return done


async def tick(session: AsyncSession) -> int:
    """One dialer pass. Returns how many calls were placed."""
    await reconcile(session)
    await follow_up(session)
    now = utcnow()
    placed = 0
    running = list(await session.scalars(select(Campaign).where(Campaign.status == CampaignStatus.RUNNING)))
    for campaign in running:
        await session.refresh(campaign)
        placed += await dial_campaign(session, campaign, now)
    await complete_finished(session)
    return placed
