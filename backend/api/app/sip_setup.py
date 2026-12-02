"""LiveKit side of inbound phone calls: an inbound trunk for our DIDs and a dispatch rule that sends each call to
the agent runtime. Run once per LiveKit project, after the office gateway forwards Jio calls to LiveKit
(see backend/docs/runbooks/inbound-calls.md).

    uv run python -m app.sip_setup list
    uv run python -m app.sip_setup create --gateway-ip 182.70.115.202 --numbers +912235346110 +912235346111
    uv run python -m app.sip_setup delete <trunk or rule id> ...
"""

import argparse
import asyncio
import json

from google.protobuf.duration_pb2 import Duration
from livekit import api as lk

from app.core.config import get_settings

TRUNK_NAME = "vap-inbound"
RULE_NAME = "vap-inbound-to-agent"


def _client() -> lk.LiveKitAPI:
    s = get_settings()
    if not s.livekit_configured:
        raise SystemExit("Set LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET in the repo-root .env first")
    return lk.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)


async def list_all() -> None:
    async with _client() as client:
        trunks = await client.sip.list_inbound_trunk(lk.ListSIPInboundTrunkRequest())
        for t in trunks.items:
            print(
                f"inbound trunk {t.sip_trunk_id}  {t.name}  numbers={list(t.numbers)}  from={list(t.allowed_addresses)}"
            )
        rules = await client.sip.list_dispatch_rule(lk.ListSIPDispatchRuleRequest())
        for r in rules.items:
            agents = [a.agent_name for a in r.room_config.agents]
            print(f"dispatch rule {r.sip_dispatch_rule_id}  {r.name}  trunks={list(r.trunk_ids)}  agents={agents}")
        if not trunks.items and not rules.items:
            print("No inbound trunks or dispatch rules")


async def create(gateway_ip: str, numbers: list[str]) -> None:
    s = get_settings()
    async with _client() as client:
        trunk = await client.sip.create_inbound_trunk(
            lk.CreateSIPInboundTrunkRequest(
                trunk=lk.SIPInboundTrunkInfo(
                    name=TRUNK_NAME,
                    numbers=numbers,
                    # Only the office gateway may send us calls.
                    allowed_addresses=[gateway_ip],
                    max_call_duration=Duration(seconds=s.sip_max_call_s),
                )
            )
        )
        rule = await client.sip.create_dispatch_rule(
            lk.CreateSIPDispatchRuleRequest(
                name=RULE_NAME,
                trunk_ids=[trunk.sip_trunk_id],
                # One room per call; the agent asks the API which org and agent own the dialled number.
                rule=lk.SIPDispatchRule(dispatch_rule_individual=lk.SIPDispatchRuleIndividual(room_prefix="call-in-")),
                room_config=lk.RoomConfiguration(
                    agents=[
                        lk.RoomAgentDispatch(
                            agent_name=s.livekit_agent_name, metadata=json.dumps({"direction": "INBOUND"})
                        )
                    ]
                ),
            )
        )
        print(f"Created inbound trunk {trunk.sip_trunk_id} and dispatch rule {rule.sip_dispatch_rule_id}")


async def delete(ids: list[str]) -> None:
    async with _client() as client:
        for item in ids:
            if item.startswith("SDR_"):
                await client.sip.delete_dispatch_rule(lk.DeleteSIPDispatchRuleRequest(sip_dispatch_rule_id=item))
            else:
                await client.sip.delete_trunk(lk.DeleteSIPTrunkRequest(sip_trunk_id=item))
            print(f"Deleted {item}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.sip_setup", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    c = sub.add_parser("create")
    c.add_argument("--gateway-ip", required=True, help="Public IP the office gateway sends calls from")
    c.add_argument("--numbers", nargs="+", required=True, help="DIDs in E.164, e.g. +912235346110")
    d = sub.add_parser("delete")
    d.add_argument("ids", nargs="+")
    args = parser.parse_args()
    if args.command == "list":
        asyncio.run(list_all())
    elif args.command == "create":
        asyncio.run(create(args.gateway_ip, args.numbers))
    else:
        asyncio.run(delete(args.ids))


if __name__ == "__main__":
    main()
