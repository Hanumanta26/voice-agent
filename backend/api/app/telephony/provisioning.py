"""Push a customer's own SIP line into Asterisk (ARI dynamic config), so it works without a reload or a restart.

Each line becomes these PJSIP objects, named after SipTrunk.endpoint (E):
    E-auth  username / password the provider issued (password lines)
    E       the AOR: where the provider is
    E       the endpoint: codecs, NAT handling, and the dialplan context incoming calls land in
    E-reg   registration with the provider (when asked for: most providers need it to send us incoming calls)
    E-ip    match incoming SIP from the provider's address to this line
"""

import logging

from app.core.crypto import decrypt
from app.core.db import utcnow
from app.models.telephony import SipTrunk, TrunkKind, TrunkStatus
from app.telephony.ari import Ari, AriError, ari_configured

logger = logging.getLogger(__name__)

# Dialplan context for calls arriving on customers' lines: Stasis(vap,inbound,${EXTEN}) (deploy/asterisk).
INBOUND_CONTEXT = "vap-inbound"


def objects(trunk: SipTrunk) -> list[tuple[str, str, dict[str, str]]]:
    """(type, id, fields) in the order Asterisk needs them: what an object refers to is created before it."""
    e = trunk.endpoint
    transport = f"transport-public-{trunk.transport}"
    uri = f"sip:{trunk.host}:{trunk.port}" + (f";transport={trunk.transport}" if trunk.transport != "udp" else "")
    out: list[tuple[str, str, dict[str, str]]] = []
    password = trunk.auth_mode == "password" and trunk.username
    if password:
        out.append(
            (
                "auth",
                f"{e}-auth",
                {"auth_type": "userpass", "username": trunk.username, "password": decrypt(trunk.password_enc)},
            )
        )
    out.append(("aor", e, {"contact": uri, "qualify_frequency": "60"}))
    endpoint = {
        "transport": transport,
        "context": INBOUND_CONTEXT,
        "disallow": "all",
        "allow": "alaw,ulaw",
        "aors": e,
        "direct_media": "no",
        "rtp_symmetric": "yes",
        "force_rport": "yes",
        "rewrite_contact": "yes",
        "dtmf_mode": "rfc4733",
        "from_domain": trunk.host,
        "send_pai": "yes",
        "trust_id_outbound": "yes",
    }
    if password:
        endpoint["outbound_auth"] = f"{e}-auth"
        endpoint["from_user"] = trunk.username
    out.append(("endpoint", e, endpoint))
    if password and trunk.registration:
        out.append(
            (
                "registration",
                f"{e}-reg",
                {
                    "transport": transport,
                    "server_uri": uri,
                    "client_uri": f"sip:{trunk.username}@{trunk.host}:{trunk.port}",
                    "contact_user": trunk.username,
                    "outbound_auth": f"{e}-auth",
                    "retry_interval": "60",
                    "forbidden_retry_interval": "600",
                    "line": "yes",
                    "endpoint": e,
                },
            )
        )
    out.append(("identify", f"{e}-ip", {"endpoint": e, "match": trunk.host}))
    return out


ALL_TYPES = (("identify", "-ip"), ("registration", "-reg"), ("endpoint", ""), ("aor", ""), ("auth", "-auth"))


async def apply(trunk: SipTrunk) -> None:
    """Create or update the line in Asterisk; sets the trunk's status. The caller commits."""
    if trunk.kind != TrunkKind.CUSTOMER:
        return
    if not ari_configured():
        trunk.status, trunk.last_error = TrunkStatus.PENDING, "The phone switch is not configured on this server yet."
        return
    try:
        async with Ari() as ari:
            await _remove(ari, trunk)  # objects a changed setting no longer needs (e.g. registration turned off)
            for object_type, object_id, fields in objects(trunk):
                await ari.put_object(object_type, object_id, fields)
    except (AriError, OSError) as exc:
        logger.warning("SIP line %s: provisioning failed: %s", trunk.id, exc)
        trunk.status, trunk.last_error = TrunkStatus.FAILED, f"The phone switch refused this line: {exc}"[:1000]
        return
    trunk.status, trunk.last_error, trunk.provisioned_at = TrunkStatus.ACTIVE, "", utcnow()


async def _remove(ari: Ari, trunk: SipTrunk) -> None:
    for object_type, suffix in ALL_TYPES:
        await ari.delete_object(object_type, trunk.endpoint + suffix)


async def remove(trunk: SipTrunk) -> None:
    if trunk.kind != TrunkKind.CUSTOMER or not ari_configured():
        return
    try:
        async with Ari() as ari:
            await _remove(ari, trunk)
    except (AriError, OSError) as exc:
        logger.warning("SIP line %s: removing it from Asterisk failed: %s", trunk.id, exc)


async def state(trunk: SipTrunk) -> str:
    """Whether Asterisk can reach the provider: online, offline, unknown, missing, or unavailable."""
    if not ari_configured():
        return "unavailable"
    try:
        async with Ari() as ari:
            return await ari.endpoint_state(trunk.endpoint)
    except (AriError, OSError):
        return "unavailable"
