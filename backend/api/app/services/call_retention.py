"""Data retention: after an org's retention period, personal content is erased but the call record and usage stay."""

import logging
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.models.call import FINAL_STATUSES, Call, CallEvent, CallResult
from app.models.tenancy import Organization
from app.services import recordings

logger = logging.getLogger(__name__)


def mask_phone(number: str | None) -> str | None:
    return None if number is None else "*" * max(0, len(number) - 4) + number[-4:]


async def purge_org(session: AsyncSession, org: Organization, batch: int = 200) -> int:
    """Erase transcripts, recordings, extracted data, events, variables and full phone numbers of old calls."""
    if org.retention_days <= 0:
        return 0
    cutoff = utcnow() - timedelta(days=org.retention_days)
    calls = list(
        await session.scalars(
            select(Call)
            .where(
                Call.org_id == org.id, Call.status.in_(FINAL_STATUSES), Call.ended_at < cutoff, Call.purged_at.is_(None)
            )
            .limit(batch)
        )
    )
    if not calls:
        return 0
    ids = [c.id for c in calls]
    recordings.delete(org.id, ids)
    await session.execute(delete(CallEvent).where(CallEvent.call_id.in_(ids)))
    await session.execute(
        update(CallResult)
        .where(CallResult.call_id.in_(ids))
        .values(transcript=[], recording_url=None, summary="", extracted={})
    )
    now = utcnow()
    for call in calls:
        call.variables = {}
        call.metadata_ = {}
        call.to_number = mask_phone(call.to_number)
        call.from_number = mask_phone(call.from_number)
        call.purged_at = now
    await session.commit()
    logger.info("retention: erased %d call(s) of org %s older than %d days", len(calls), org.slug, org.retention_days)
    return len(calls)


async def purge_all(session: AsyncSession) -> int:
    orgs = list(await session.scalars(select(Organization).where(Organization.retention_days > 0)))
    return sum([await purge_org(session, org) for org in orgs])
