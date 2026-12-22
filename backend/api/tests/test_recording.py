"""Call recording: the workspace switch, the runtime's upload, playback for members, and erasure with retention."""

import io
import uuid
import wave
from datetime import timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.models.call import Call, CallStatus
from app.models.tenancy import Organization
from app.services import call_retention
from tests.test_speech_to_speech import AGENT_SECRET, _agent


def _wav(seconds: float = 1.0) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x01\x00" * 2 * int(8000 * seconds))
    return out.getvalue()


@pytest.fixture(autouse=True)
def recordings_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "recordings_dir", str(tmp_path))
    return tmp_path


async def _call(client: AsyncClient, org: dict, headers: dict) -> str:
    agent = await _agent(client, headers, org["id"])
    r = await client.post(f"/v1/orgs/{org['id']}/agents/{agent['id']}/test-call", headers=headers)
    return str(r.json()["call_id"])


async def test_recording_is_off_until_the_workspace_turns_it_on(
    client: AsyncClient, org: dict, owner_headers: dict
) -> None:
    me = (await client.get(f"/v1/orgs/{org['id']}", headers=owner_headers)).json()
    assert me["record_calls"] is False
    call_id = await _call(client, org, owner_headers)
    cfg = (await client.get(f"/v1/internal/calls/{call_id}/config", headers=AGENT_SECRET)).json()
    assert cfg["record"] is False

    r = await client.put(f"/v1/orgs/{org['id']}/recording", headers=owner_headers, json={"record_calls": True})
    assert r.status_code == 200 and r.json()["record_calls"] is True
    call_id = await _call(client, org, owner_headers)
    cfg = (await client.get(f"/v1/internal/calls/{call_id}/config", headers=AGENT_SECRET)).json()
    assert cfg["record"] is True


async def test_upload_then_play_back(client: AsyncClient, org: dict, owner_headers: dict, recordings_dir: Path) -> None:
    call_id = await _call(client, org, owner_headers)
    data = _wav()
    r = await client.post(
        f"/v1/internal/calls/{call_id}/recording",
        headers={**AGENT_SECRET, "content-type": "audio/wav"},
        content=data,
    )
    assert r.status_code == 204, r.text
    assert (recordings_dir / org["id"] / f"{call_id}.wav").read_bytes() == data

    detail = (await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}", headers=owner_headers)).json()
    assert detail["result"]["recording_url"] == f"/v1/orgs/{org['id']}/calls/{call_id}/recording"
    r = await client.get(detail["result"]["recording_url"], headers=owner_headers)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == data


async def test_the_upload_needs_the_agent_secret_and_a_wav(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    call_id = await _call(client, org, owner_headers)
    url = f"/v1/internal/calls/{call_id}/recording"
    assert (await client.post(url, content=_wav())).status_code in (401, 403)
    r = await client.post(url, headers=AGENT_SECRET, content=b"not audio at all, just some bytes here" * 3)
    assert r.status_code == 422


async def test_too_large_a_recording_is_refused(
    client: AsyncClient, org: dict, owner_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "recording_max_mb", 1)
    call_id = await _call(client, org, owner_headers)
    r = await client.post(f"/v1/internal/calls/{call_id}/recording", headers=AGENT_SECRET, content=_wav(40))
    assert r.status_code == 413


async def test_no_recording_is_a_404(client: AsyncClient, org: dict, owner_headers: dict) -> None:
    call_id = await _call(client, org, owner_headers)
    r = await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}/recording", headers=owner_headers)
    assert r.status_code == 404


async def test_retention_erases_the_file(
    client: AsyncClient, org: dict, owner_headers: dict, recordings_dir: Path
) -> None:
    call_id = await _call(client, org, owner_headers)
    await client.post(f"/v1/internal/calls/{call_id}/recording", headers=AGENT_SECRET, content=_wav())
    path = recordings_dir / org["id"] / f"{call_id}.wav"
    assert path.exists()
    async with get_sessionmaker()() as session:
        call = await session.get(Call, uuid.UUID(call_id))
        org_row = await session.get(Organization, uuid.UUID(org["id"]))
        assert call is not None and org_row is not None
        call.status = CallStatus.CALL_ENDED
        call.ended_at = utcnow() - timedelta(days=40)
        org_row.retention_days = 30
        await session.commit()
        assert await call_retention.purge_org(session, org_row) == 1
    assert not path.exists()
    detail = (await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}", headers=owner_headers)).json()
    assert detail["result"]["recording_url"] is None
    r = await client.get(f"/v1/orgs/{org['id']}/calls/{call_id}/recording", headers=owner_headers)
    assert r.status_code == 404


async def test_api_keys_get_the_recording_from_the_public_api(
    client: AsyncClient, org: dict, owner_headers: dict
) -> None:
    from tests.test_public_api_webhooks import _key

    key = await _key(client, owner_headers, org["id"], scopes=["calls:read"])
    call_id = await _call(client, org, owner_headers)
    data = _wav()
    await client.post(f"/v1/internal/calls/{call_id}/recording", headers=AGENT_SECRET, content=data)

    out = (await client.get(f"/v1/calls/{call_id}", headers=key)).json()
    assert out["recording_url"] == f"/v1/calls/{call_id}/recording"
    r = await client.get(out["recording_url"], headers=key)
    assert r.status_code == 200 and r.content == data
