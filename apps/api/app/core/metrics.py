"""GET /metrics in Prometheus text format, for the alert rules in infra/alerts."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.calls.models import FINAL_STATUSES, Call, CallStatus
from app.modules.campaigns.models import Campaign, CampaignStatus, Contact, ContactStatus
from app.modules.webhooks.models import WebhookDelivery

# Set by the job loop after each successful pass, so an alert can fire when it stops.
last_job_success: float = 0.0


async def render(session: AsyncSession) -> str:
    now = utcnow()
    lines: list[str] = []

    def gauge(name: str, help_: str, value: float, labels: str = "") -> None:
        if not any(line.startswith(f"# TYPE {name} ") for line in lines):
            lines.extend([f"# HELP {name} {help_}", f"# TYPE {name} gauge"])
        lines.append(f"{name}{labels} {value}")

    for status_, n in await session.execute(
        select(Call.status, func.count()).where(Call.status.notin_(FINAL_STATUSES)).group_by(Call.status)
    ):
        gauge("vap_calls_live", "Calls that have not ended", n, f'{{status="{status_.value}"}}')
    stuck = await session.scalar(
        select(func.count())
        .select_from(Call)
        .where(Call.status == CallStatus.QUEUED, Call.created_at < now - timedelta(minutes=5))
    )
    gauge("vap_calls_stuck_queued", "Calls queued for over 5 minutes (agent never joined)", stuck or 0)
    unfinalized = await session.scalar(
        select(func.count())
        .select_from(Call)
        .where(Call.status.in_(FINAL_STATUSES), Call.analyzed_at.is_(None), Call.ended_at < now - timedelta(minutes=5))
    )
    gauge("vap_calls_unfinalized", "Ended calls not analysed for over 5 minutes", unfinalized or 0)
    pending = await session.scalar(
        select(func.count()).select_from(WebhookDelivery).where(WebhookDelivery.status == "PENDING")
    )
    gauge("vap_webhooks_pending", "Webhook deliveries waiting to be sent or retried", pending or 0)
    failed = await session.scalar(
        select(func.count()).select_from(WebhookDelivery).where(WebhookDelivery.status == "FAILED")
    )
    gauge("vap_webhooks_failed", "Webhook deliveries that failed for good", failed or 0)
    running = await session.scalar(
        select(func.count()).select_from(Campaign).where(Campaign.status == CampaignStatus.RUNNING)
    )
    gauge("vap_campaigns_running", "Campaigns currently dialling", running or 0)
    waiting = await session.scalar(
        select(func.count()).select_from(Contact).where(Contact.status == ContactStatus.PENDING)
    )
    gauge("vap_contacts_pending", "Campaign contacts waiting to be called", waiting or 0)
    if last_job_success:
        import time

        gauge(
            "vap_jobs_seconds_since_success",
            "Seconds since the background job loop last finished a pass",
            round(time.time() - last_job_success, 1),
        )
    return "\n".join(lines) + "\n"
