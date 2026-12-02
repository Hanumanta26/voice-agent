from httpx import AsyncClient
from sqlalchemy import select

from app.core.db import get_sessionmaker, utcnow
from app.modules.calls.finalize import finalize
from app.modules.calls.models import Call, CallDirection, CallStatus
from app.modules.usage.models import UsageRecord
from app.modules.usage.service import billable_minutes

CONFIG = {"prompt": "You help.", "language": "en-IN"}


def test_billable_minutes_round_up_to_six_seconds() -> None:
    assert billable_minutes(1) == 0.1
    assert billable_minutes(60) == 1.0
    assert billable_minutes(61) == 1.1
    assert billable_minutes(125.2) == 2.1


async def test_finalized_call_creates_usage_once(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    agent = (
        await client.post(f"/v1/orgs/{org['id']}/agents", headers=owner_headers, json={"name": "A", "config": CONFIG})
    ).json()
    async with get_sessionmaker()() as session:
        import uuid

        call_id = uuid.uuid4()
        call = Call(
            id=call_id,
            org_id=uuid.UUID(org["id"]),
            agent_id=uuid.UUID(agent["id"]),
            direction=CallDirection.OUTBOUND,
            status=CallStatus.COMPLETED,
            room_name=f"call-{call_id}",
            started_at=utcnow(),
            ended_at=utcnow(),
            duration_s=125.0,
            end_reason="completed",
        )
        session.add(call)
        await session.commit()
        await finalize(session, call)
        await finalize(session, call)  # must not double count
        rows = list(await session.scalars(select(UsageRecord)))
        assert len(rows) == 1 and rows[0].minutes == 2.1

    r = await client.get(f"/v1/orgs/{org['id']}/usage?days=7", headers=owner_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["totals"]["calls"] == 1 and body["totals"]["minutes"] == 2.1
    assert body["totals"]["cost_usd"] > 0
    assert body["by_agent"][0]["agent_id"] == agent["id"]
    assert len(body["by_day"]) == 1


async def test_call_analytics_summary(client: AsyncClient, owner_headers: dict[str, str], org: dict) -> None:
    import uuid

    from app.modules.calls.models import CallResult

    async with get_sessionmaker()() as session:
        org_id = uuid.UUID(org["id"])
        for i, (status, started, outcome, reason) in enumerate(
            [
                (CallStatus.COMPLETED, True, "interested", "completed"),
                (CallStatus.COMPLETED, True, "not_interested", "completed"),
                (CallStatus.FAILED, False, "", "busy"),
                (CallStatus.FAILED, False, "", "no_answer"),
            ]
        ):
            call = Call(
                org_id=org_id,
                direction=CallDirection.OUTBOUND,
                status=status,
                room_name=f"call-an-{i}",
                started_at=utcnow() if started else None,
                duration_s=60.0 if started else None,
                end_reason=reason,
            )
            session.add(call)
            await session.flush()
            if outcome:
                session.add(CallResult(call_id=call.id, org_id=org_id, outcome=outcome))
        await session.commit()

    r = await client.get(f"/v1/orgs/{org['id']}/calls/analytics/summary?days=7", headers=owner_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["totals"]["calls"] == 4 and body["totals"]["connected"] == 2
    assert body["totals"]["connect_rate"] == 0.5 and body["totals"]["avg_duration_s"] == 60.0
    assert {o["outcome"]: o["count"] for o in body["outcomes"]} == {"interested": 1, "not_interested": 1}
    assert {f["reason"] for f in body["failures"]} == {"busy", "no_answer"}
