"""Load test for the public API. Needs only httpx (already an API dependency).

    uv run --project backend/api python backend/scripts/loadtest.py --base-url https://api.example.com \
        --api-key vap_xxx --agent-id <uuid> --calls 50 --concurrency 10 --to +919876543210

What it does:
  1. Places --calls calls through POST /v1/calls, --concurrency at a time, each with its own Idempotency-Key.
  2. Polls GET /v1/calls/{id} until each call ends (or --timeout seconds pass).
  3. Prints how long the API took to accept each call, how many calls connected, how long they lasted and the
     failure reasons.

DANGER: this places REAL phone calls and uses your trunk channels, speech and AI credits. Use your own test numbers,
and keep --concurrency at or below the channel limit Jio gave you. With --dry-run it only checks the API's own
latency by calling GET /v1/calls instead of placing calls.
"""

import argparse
import asyncio
import statistics
import time
import uuid
from collections import Counter

import httpx

FINAL = {"COMPLETED", "CALL_ENDED", "FAILED"}


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p))]


async def one_call(client: httpx.AsyncClient, args: argparse.Namespace, sem: asyncio.Semaphore, out: dict) -> None:
    async with sem:
        started = time.monotonic()
        r = await client.post(
            "/v1/calls",
            headers={"Idempotency-Key": str(uuid.uuid4())},
            json={"agent_id": args.agent_id, "to_number": args.to, "metadata": {"loadtest": True}},
        )
        out["accept_s"].append(time.monotonic() - started)
        if r.status_code >= 400:
            out["errors"][f"POST {r.status_code}"] += 1
            return
        call_id = r.json()["id"]
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            await asyncio.sleep(3)
            g = await client.get(f"/v1/calls/{call_id}")
            if g.status_code != 200:
                out["errors"][f"GET {g.status_code}"] += 1
                continue
            call = g.json()
            if call["status"] in FINAL:
                out["status"][call["status"]] += 1
                if call["status"] == "FAILED":
                    out["failures"][call.get("end_reason") or "failed"] += 1
                elif call.get("duration_s") is not None:
                    out["duration_s"].append(call["duration_s"])
                return
        out["status"]["TIMEOUT"] += 1


async def dry_run(client: httpx.AsyncClient, args: argparse.Namespace, sem: asyncio.Semaphore, out: dict) -> None:
    async with sem:
        started = time.monotonic()
        r = await client.get("/v1/calls", params={"limit": 5})
        out["accept_s"].append(time.monotonic() - started)
        if r.status_code >= 400:
            out["errors"][f"GET {r.status_code}"] += 1


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", required=True)
    p.add_argument("--api-key", required=True)
    p.add_argument("--agent-id", default="")
    p.add_argument("--to", default="")
    p.add_argument("--calls", type=int, default=20)
    p.add_argument("--concurrency", type=int, default=5)
    p.add_argument("--timeout", type=float, default=300, help="seconds to wait for each call to end")
    p.add_argument("--dry-run", action="store_true", help="only measure API latency, place no calls")
    args = p.parse_args()
    if not args.dry_run and not (args.agent_id and args.to):
        p.error("--agent-id and --to are required unless --dry-run")

    out: dict = {"accept_s": [], "duration_s": [], "status": Counter(), "failures": Counter(), "errors": Counter()}
    sem = asyncio.Semaphore(args.concurrency)
    headers = {"Authorization": f"Bearer {args.api_key}"}
    began = time.monotonic()
    async with httpx.AsyncClient(base_url=args.base_url, headers=headers, timeout=30) as client:
        worker = dry_run if args.dry_run else one_call
        await asyncio.gather(*(worker(client, args, sem, out) for _ in range(args.calls)))
    elapsed = time.monotonic() - began

    a = out["accept_s"]
    print(f"\n{args.calls} requests in {elapsed:.1f}s at concurrency {args.concurrency}")
    print(f"API latency  p50 {pct(a, .5) * 1000:.0f} ms   p95 {pct(a, .95) * 1000:.0f} ms   max {max(a, default=0) * 1000:.0f} ms")
    if not args.dry_run:
        print(f"call results {dict(out['status'])}")
        if out["duration_s"]:
            print(f"call length  median {statistics.median(out['duration_s']):.0f}s  max {max(out['duration_s']):.0f}s")
        if out["failures"]:
            print(f"failed because {dict(out['failures'])}")
    if out["errors"]:
        print(f"HTTP errors  {dict(out['errors'])}")
    raise SystemExit(1 if out["errors"] or out["status"]["TIMEOUT"] else 0)


if __name__ == "__main__":
    asyncio.run(main())
