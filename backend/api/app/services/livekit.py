import json
from datetime import timedelta
from typing import Any

from fastapi import HTTPException, status
from livekit import api as lk

from app.core.config import get_settings


def ensure_livekit_configured() -> None:
    if not get_settings().livekit_configured:
        detail = "LiveKit is not configured (set LIVEKIT_API_KEY and LIVEKIT_API_SECRET)"
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail)


def participant_token(
    *, room: str, identity: str, name: str, agent_metadata: dict[str, Any], ttl_minutes: int = 30
) -> str:
    """A token that lets one person join `room` and dispatches our agent runtime into it.

    No call to the LiveKit server is needed: LiveKit creates the room on first join and reads
    the agent dispatch from the token's room configuration.
    """
    settings = get_settings()
    return (
        lk.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(name)
        .with_ttl(timedelta(minutes=ttl_minutes))
        .with_grants(lk.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True))
        .with_room_config(
            lk.RoomConfiguration(
                agents=[
                    lk.RoomAgentDispatch(agent_name=settings.livekit_agent_name, metadata=json.dumps(agent_metadata))
                ]
            )
        )
        .to_jwt()
    )


async def dispatch_agent(*, room: str, agent_metadata: dict[str, Any]) -> None:
    """Send our agent runtime into `room` (LiveKit creates the room). Used when no browser joins first."""
    settings = get_settings()
    async with lk.LiveKitAPI(settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret) as client:
        await client.agent_dispatch.create_dispatch(
            lk.CreateAgentDispatchRequest(
                agent_name=settings.livekit_agent_name, room=room, metadata=json.dumps(agent_metadata)
            )
        )


async def delete_room(room: str) -> None:
    """End a call: removes everyone from the room, which hangs up the phone leg."""
    settings = get_settings()
    async with lk.LiveKitAPI(settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret) as client:
        await client.room.delete_room(lk.DeleteRoomRequest(room=room))


async def list_room_count() -> int:
    """How many rooms LiveKit has open. Used as the LiveKit health probe."""
    settings = get_settings()
    async with lk.LiveKitAPI(settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret) as client:
        rooms = await client.room.list_rooms(lk.ListRoomsRequest())
        return len(rooms.rooms)
