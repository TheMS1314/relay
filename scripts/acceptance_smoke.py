"""Run the assignment acceptance scenarios on an isolated Relay stack.

The API and worker must share a simulator token. RELAY_SIMULATOR_ORIGIN must
match the origin configured on the worker. Test destinations are paused afterward.
"""

import asyncio
import json
import os
from datetime import datetime
from time import monotonic
from uuid import uuid4

import httpx


BASE_URL = os.getenv("RELAY_URL", "http://127.0.0.1:8000")
SIMULATOR_ORIGIN = os.getenv("RELAY_SIMULATOR_ORIGIN", "http://api:8000").rstrip("/")
TOKEN = os.getenv("RELAY_TOKEN", "dev-token")
BURST_COUNT = int(os.getenv("RELAY_BURST_COUNT", "100"))


async def run(client: httpx.AsyncClient) -> dict:
    run_id = uuid4().hex
    destinations: list[str] = []

    async def call(method: str, path: str, body=None):
        response = await client.request(method, path, json=body)
        response.raise_for_status()
        return response.json()

    async def receiver(name: str) -> str:
        destination = await call("POST", "/v1/destinations", {
            "name": f"Acceptance {name} {run_id[:8]}",
            "endpoint_url": f"{SIMULATOR_ORIGIN}/simulate/placeholder",
        })
        destination_id = destination["id"]
        destinations.append(destination_id)
        await call("PATCH", f"/v1/destinations/{destination_id}", {
            "endpoint_url": f"{SIMULATOR_ORIGIN}/simulate/{destination_id}",
        })
        return destination_id

    async def mode(destination_id: str, value: str) -> None:
        await call("POST", f"/v1/simulator/{destination_id}/mode", {"mode": value})

    async def ingest(case: str) -> dict:
        return await call("POST", "/v1/events", {
            "source_id": "acceptance",
            "provider_event_id": f"{run_id}-{case}",
            "event_type": "order.paid",
            "payload": {"synthetic_test": True, "scenario": case},
        })

    async def detail(event_id: str) -> dict:
        return await call("GET", f"/v1/events/{event_id}")

    def delivery(event: dict, destination_id: str) -> dict:
        return next(item for item in event["deliveries"] if item["destination_id"] == destination_id)

    async def wait_for(event_id: str, destination_id: str, status: str, timeout: float = 65):
        until = monotonic() + timeout
        while monotonic() < until:
            event = await detail(event_id)
            entry = delivery(event, destination_id)
            if entry["status"] == status:
                return [attempt for attempt in event["attempts"] if attempt["delivery_id"] == entry["id"]]
            await asyncio.sleep(0.25)
        raise AssertionError(f"{event_id} did not reach {status} at destination {destination_id}")

    try:
        healthy, other = await receiver("healthy"), await receiver("simulator")
        started = monotonic()
        accepted = await asyncio.gather(*(ingest(f"burst-{index}") for index in range(BURST_COUNT)))
        duration = monotonic() - started
        ids = [event["event_id"] for event in accepted]
        assert len(set(ids)) == BURST_COUNT and all(event["accepted"] for event in accepted)
        assert duration <= 10, f"Burst exceeded ten seconds: {duration:.3f}s"
        for start in range(0, len(ids), 20):
            events = await asyncio.gather(*(detail(event_id) for event_id in ids[start:start + 20]))
            for event in events:
                assert event["payload"]["synthetic_test"] is True
                delivery(event, healthy)
                delivery(event, other)
            await asyncio.gather(*(
                wait_for(event["id"], destination, "delivered")
                for event in events for destination in (healthy, other)
            ))
        duplicate = await ingest("burst-0")
        assert duplicate["event_id"] == ids[0] and duplicate["duplicate"]
        print(f"{BURST_COUNT} events accepted within {duration:.3f}s, all recorded and delivered to both receivers", flush=True)

        await mode(other, "fail")
        short = (await ingest("short-outage"))["event_id"]
        await wait_for(short, other, "retrying")
        assert (await wait_for(short, healthy, "delivered"))[0]["response_code"] == 200
        await mode(other, "success")
        attempts = await wait_for(short, other, "delivered")
        assert len(attempts) >= 2 and attempts[-1]["response_code"] == 200
        print("Healthy receiver delivered during the other receiver's outage; the retry recovered automatically", flush=True)

        await mode(other, "fail")
        failed_ids = [event["event_id"] for event in await asyncio.gather(
            *(ingest(f"terminal-{index}") for index in range(3))
        )]
        await asyncio.gather(*(wait_for(event_id, healthy, "delivered") for event_id in failed_ids))
        histories = await asyncio.gather(*(wait_for(event_id, other, "failed") for event_id in failed_ids))
        assert all(len(attempts) == 5 and all(a["response_code"] == 503 for a in attempts) for attempts in histories)
        letters = {
            row["event_id"]: row for row in await call("GET", "/v1/dead-letters")
            if row["destination_id"] == other and row["event_id"] in failed_ids
        }
        assert len(letters) == 3
        await mode(other, "success")
        await call("POST", f"/v1/dead-letters/{letters[failed_ids[0]]['id']}/replay")
        bulk = await call("POST", "/v1/replays", {"event_ids": failed_ids[1:]})
        assert bulk["replayed_deliveries"] == 2
        for event_id in failed_ids:
            attempts = await wait_for(event_id, other, "delivered")
            assert len(attempts) == 6 and sum(a["outcome"] == "delivered" for a in attempts) == 1
        remaining = {row["id"] for row in await call("GET", "/v1/dead-letters")}
        assert not remaining.intersection(row["id"] for row in letters.values())
        print("Five attempts per terminal failure, three dead letters, and successful single and bulk replay", flush=True)

        await mode(other, "slow")
        slow = (await ingest("slow-receiver"))["event_id"]
        fast_attempts, slow_attempts = await asyncio.gather(
            wait_for(slow, healthy, "delivered"), wait_for(slow, other, "delivered")
        )
        assert datetime.fromisoformat(fast_attempts[0]["finished_at"]) < datetime.fromisoformat(slow_attempts[0]["finished_at"])
        print("Healthy receiver finished before the slow receiver", flush=True)
        return {
            "run_id": run_id,
            "burst_sent": BURST_COUNT,
            "burst_accepted": len(ids),
            "burst_recorded": len(ids),
            "burst_duration_seconds": round(duration, 3),
            "burst_destinations": 2,
            "automatic_recovery": "passed",
            "terminal_failures_replayed": len(failed_ids),
            "single_and_bulk_replay": "passed",
            "healthy_and_slow_isolation": "passed",
        }
    finally:
        for destination_id in destinations:
            await call("PATCH", f"/v1/destinations/{destination_id}", {"status": "paused"})


async def main() -> None:
    async with httpx.AsyncClient(
        base_url=BASE_URL, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=15
    ) as client:
        print(json.dumps(await run(client), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
