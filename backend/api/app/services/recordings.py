"""Call recordings: one WAV per call, written by the voice runtime when the call ends, kept on local disk.

The file lives at <recordings_dir>/<org id>/<call id>.wav. The call's result stores the console/API path that
serves it (members of the org only), so moving the files to object storage later changes only this module.
"""

import contextlib
import logging
import uuid
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.call import Call
from app.services.call_finalize import result_for

logger = logging.getLogger(__name__)

WAV_MAGIC = (b"RIFF", b"WAVE")


def path_for(org_id: uuid.UUID, call_id: uuid.UUID) -> Path:
    return Path(get_settings().recordings_dir) / str(org_id) / f"{call_id}.wav"


def url_for(call: Call) -> str:
    """Where members fetch the recording (relative to the API; the console prefixes its proxy)."""
    return f"/v1/orgs/{call.org_id}/calls/{call.id}/recording"


def check_wav(data: bytes) -> None:
    max_bytes = get_settings().recording_max_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Recording is too large")
    if len(data) < 44 or data[:4] != WAV_MAGIC[0] or data[8:12] != WAV_MAGIC[1]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Recording must be a WAV file")


async def save(session: AsyncSession, call: Call, data: bytes) -> str:
    """Store the call's recording (replacing any earlier upload) and point the call's result at it."""
    check_wav(data)
    if call.purged_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This call's content has been erased")
    path = path_for(call.org_id, call.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    result = await result_for(session, call)
    result.recording_url = url_for(call)
    await session.commit()
    logger.info("call %s: recording saved (%d KB)", call.id, len(data) // 1024)
    return result.recording_url


def file_for(call: Call) -> Path:
    path = path_for(call.org_id, call.id)
    if call.purged_at is not None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This call has no recording")
    return path


def delete(org_id: uuid.UUID, call_ids: list[uuid.UUID]) -> int:
    """Erase recordings (retention). Returns how many files were removed."""
    removed = 0
    for call_id in call_ids:
        with contextlib.suppress(FileNotFoundError):
            path_for(org_id, call_id).unlink()
            removed += 1
    return removed
