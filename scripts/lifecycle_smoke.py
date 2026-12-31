"""Run on an isolated API with the publisher, recovery and workers stopped."""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx

from app.db import SessionLocal
from app.models import OutboxMessage
from app.publisher import claim_batch, finish_publish, publish_job
from app.rabbit import ensure_destination_queue, open_connection
from app.worker import deliver


async def check(client, channel):
    async def call(method, path, **body):
        response = await client.request(method, "/v1/" + path, json=body or None)
        response.raise_for_status()
        return response.json()

    async def claim():
        async with SessionLocal() as session:
            return await claim_batch(session)

    if any(d["status"] == "active" for d in await call("GET", "destinations")):
        raise RuntimeError("Use an isolated stack with no active destinations")
    origin = os.environ["SIMULATOR_ORIGIN"]
    dest = await call("POST", "destinations", name="Lifecycle", concurrency_limit=1,
                      endpoint_url=f"{origin}/simulate/new")
    key = dest["id"]
    path = f"destinations/{key}"
    mode = f"simulator/{key}/mode"
    queue = await ensure_destination_queue(channel, key)
    event = dict(source_id="lifecycle", event_type="order.paid", payload={})
    try:
        await call("PATCH", path, endpoint_url=f"{origin}/simulate/{key}")
        await call("POST", mode, mode="slow")
        duplicate = uuid4().hex
        responses = await asyncio.gather(*(client.post("/v1/events", json={
            **event, "provider_event_id": duplicate,
        }) for _ in range(16)))
        print("Concurrent ingestion", [r.status_code for r in responses], flush=True)
        first = next(r.json()["event_id"] for r in responses if r.status_code == 202)
        second = (await call("POST", "events", **event, provider_event_id=uuid4().hex))["event_id"]
        jobs = await claim()
        assert len(jobs) == 2
        for job in jobs:
            await publish_job(channel, job)
        await asyncio.gather(deliver(await queue.get(timeout=5)), deliver(await queue.get(timeout=5)))
        attempts = []
        for event_id in (first, second):
            detail = await call("GET", f"events/{event_id}")
            assert len(detail["attempts"]) == 1
            attempts.extend(detail["attempts"])
        start, end = sorted(attempts, key=lambda a: a["started_at"])
        overlap = datetime.fromisoformat(start["finished_at"]) > datetime.fromisoformat(end["started_at"])
        print("Overlap at concurrency 1", overlap, flush=True)

        await call("POST", mode, mode="fail")
        third = (await call("POST", "events", **event, provider_event_id=uuid4().hex))["event_id"]
        job, = await claim()
        await publish_job(channel, job)
        await deliver(await queue.get(timeout=5))
        await call("PATCH", path, status="paused")
        replay = f"events/{third}/replay"
        assert int((await call("POST", replay))["replayed_deliveries"]) == 1
        assert int((await call("POST", replay))["replayed_deliveries"]) == 0
        detail = await call("GET", f"events/{third}")
        assert await claim() == []
        await asyncio.sleep(2.1)
        await call("PATCH", path, status="active")
        jobs = await claim()
        print("Replay jobs and prior HTTP code", len(jobs), detail["deliveries"][0]["last_response_code"])
        assert all(r.status_code == 202 and r.json()["event_id"] == first for r in responses)
        assert sum(not r.json()["duplicate"] for r in responses) == 1
        assert not overlap
        assert detail["deliveries"][0]["last_response_code"] is None
        assert len(jobs) == 1

        # A late confirmation must leave a replacement publisher's lease intact.
        old, = jobs
        async with SessionLocal() as session:
            row = await session.get(OutboxMessage, old["outbox_id"])
            row.lease_until = datetime.now(timezone.utc) - timedelta(seconds=1)
            await session.commit()
        replacement, = await claim()
        await finish_publish(old, confirmed=False)
        await publish_job(channel, old)
        async with SessionLocal() as session:
            row = await session.get(OutboxMessage, old["outbox_id"])
            assert row.status == "publishing" and row.lease_token == replacement["lease_token"]
        await publish_job(channel, replacement)
        await call("POST", mode, mode="success")
        await asyncio.gather(deliver(await queue.get(timeout=5)), deliver(await queue.get(timeout=5)))
        detail = await call("GET", f"events/{third}")
        assert [a["response_code"] for a in detail["attempts"]] == [503, 200]
        assert detail["deliveries"][0]["status"] == "delivered"
        print("Publisher lease fencing and duplicate delivery passed")
    finally:
        await call("PATCH", path, status="paused")


async def main():
    async with await open_connection() as connection:
        async with httpx.AsyncClient(base_url="http://api:8000", headers={
            "Authorization": f"Bearer {os.environ['API_TOKEN']}",
        }) as client:
            await check(client, await connection.channel())


if __name__ == "__main__":
    asyncio.run(main())
