"""Run inside a fresh Compose API container with background services stopped.

Drive the publisher and worker explicitly so Pause lands after broker publish.
"""

import asyncio
import os
from uuid import uuid4

import httpx

from app.db import SessionLocal
from app.publisher import claim_batch, publish_job
from app.rabbit import ensure_destination_queue, open_connection
from app.worker import deliver


async def check(client, channel):
    async def call(method, path, **body):
        response = await client.request(method, "/v1/" + path, json=body or None)
        response.raise_for_status()
        return response.json()

    async def receiver(name):
        origin = os.environ["SIMULATOR_ORIGIN"]
        dest = await call("POST", "destinations", name=name, endpoint_url=f"{origin}/simulate/new")
        key = dest["id"]
        await call("PATCH", f"destinations/{key}", endpoint_url=f"{origin}/simulate/{key}")
        return key

    async def ingest():
        event = await call("POST", "events", source_id="pause", provider_event_id=uuid4().hex,
                           event_type="order.paid", payload={})
        return event["event_id"]

    async def publish(expected):
        async with SessionLocal() as session:
            jobs = await claim_batch(session)
        assert sorted(job["destination_id"] for job in jobs) == sorted(expected), jobs
        for job in jobs:
            await publish_job(channel, job)
        return jobs

    async def verify(event_id, status, codes):
        event = await call("GET", f"events/{event_id}")
        row = next(d for d in event["deliveries"] if d["destination_id"] == target)
        assert (row["status"], row["attempt_count"]) == (status, len(codes)), row
        attempts = [a for a in event["attempts"] if a["delivery_id"] == row["id"]]
        assert [a["response_code"] for a in sorted(attempts, key=lambda a: a["attempt_number"])] == codes

    if any(d["status"] == "active" for d in await call("GET", "destinations")):
        raise RuntimeError("Run this test on an isolated stack without active receivers")
    target = await receiver("Pause regression")
    path = f"destinations/{target}"
    queue = await ensure_destination_queue(channel, target)
    await call("POST", f"simulator/{target}/mode", mode="fail")
    queued = await ingest()
    jobs = await publish([target])
    message = await queue.get(timeout=5)
    retry = await ingest()
    await publish([target])
    await deliver(await queue.get(timeout=5))
    await verify(retry, "retrying", [503])

    # Simulate a lost publish confirmation and a duplicate broker message.
    await publish_job(channel, jobs[0])
    await call("POST", f"simulator/{target}/mode", mode="success")
    await call("PATCH", path, status="paused")
    await asyncio.gather(deliver(message), deliver(await queue.get(timeout=5)))
    await verify(queued, "pending", [])
    assert await queue.get(fail=False, timeout=5) is None

    await asyncio.sleep(2.1)  # The first retry is now due.
    other = await receiver("Healthy")
    healthy_queue = await ensure_destination_queue(channel, other)
    during = await ingest()
    await publish([other])
    await deliver(await healthy_queue.get(timeout=5))
    event = await call("GET", f"events/{during}")
    assert [(d["destination_id"], d["status"]) for d in event["deliveries"]] == [(other, "delivered")]
    await verify(retry, "retrying", [503])
    await call("PATCH", f"destinations/{other}", status="paused")

    for _ in range(2):
        await call("PATCH", path, status="active")
    await publish([target, target])
    for _ in range(2):
        await deliver(await queue.get(timeout=5))
    await verify(queued, "delivered", [200])
    await verify(retry, "delivered", [503, 200])
    await publish([])

    await call("POST", f"simulator/{target}/mode", mode="slow")
    slow = await ingest()
    await publish([target])
    sending = asyncio.create_task(deliver(await queue.get(timeout=5)))
    async with asyncio.timeout(5):
        while (await call("GET", f"events/{slow}"))["deliveries"][0]["status"] != "processing":
            await asyncio.sleep(0.05)
    await call("PATCH", path, status="paused")
    assert not sending.done()
    await sending
    await verify(slow, "delivered", [200])
    print("Queued delivery, due retry, receiver isolation, repeated Resume and in-flight delivery passed")


async def main():
    async with await open_connection() as connection:
        async with httpx.AsyncClient(base_url="http://api:8000", headers={
            "Authorization": f"Bearer {os.environ['API_TOKEN']}",
        }) as client:
            await check(client, await connection.channel())


if __name__ == "__main__":
    asyncio.run(main())
