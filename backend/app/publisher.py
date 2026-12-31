import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import aio_pika
from sqlalchemy import select, update

from .db import SessionLocal
from .models import Delivery, Destination, OutboxMessage
from .rabbit import declare_topology, ensure_destination_queue, open_connection

LEASE_SECONDS = 30


async def claim_batch(session, batch_size: int = 50) -> list[dict[str, str | int]]:
    now = datetime.now(timezone.utc)
    rows = (await session.execute(
        select(OutboxMessage, Delivery.event_id, Delivery.destination_id, Delivery.replay_generation)
        .join(Delivery, Delivery.id == OutboxMessage.delivery_id)
        .join(Destination, Destination.id == Delivery.destination_id)
        .where(
            Destination.status == "active",
            ((OutboxMessage.status == "pending") & (OutboxMessage.available_at <= now))
            | ((OutboxMessage.status == "publishing") & (OutboxMessage.lease_until < now)),
        )
        .order_by(OutboxMessage.available_at)
        .with_for_update(of=OutboxMessage, skip_locked=True)
        .limit(batch_size)
    )).all()
    jobs: list[dict[str, str | int]] = []
    for row, event_id, destination_id, generation in rows:
        row.status = "publishing"
        row.lease_token = str(uuid4())
        row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        jobs.append({
            "outbox_id": row.id,
            "lease_token": row.lease_token,
            "delivery_id": row.delivery_id,
            "event_id": event_id,
            "destination_id": destination_id,
            "replay_generation": generation,
        })
    await session.commit()
    return jobs


async def publish_job(channel: aio_pika.abc.AbstractChannel, job: dict[str, str | int]) -> None:
    destination_id = str(job["destination_id"])
    exchange = await declare_topology(channel)
    await ensure_destination_queue(channel, destination_id)
    message = aio_pika.Message(
        body=json.dumps({k: v for k, v in job.items() if k != "lease_token"}).encode(),
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        message_id=str(job["outbox_id"]),
        content_type="application/json",
    )
    await exchange.publish(message, routing_key=f"destination.{destination_id}")
    await finish_publish(job, confirmed=True)


async def finish_publish(job: dict[str, str | int], *, confirmed: bool) -> None:
    # A late confirmation or failure must not overwrite a newer lease.
    async with SessionLocal() as session:
        await session.execute(
            update(OutboxMessage)
            .where(
                OutboxMessage.id == job["outbox_id"],
                OutboxMessage.status == "publishing",
                OutboxMessage.lease_token == job["lease_token"],
            )
            .values(
                status="published" if confirmed else "pending",
                published_at=datetime.now(timezone.utc) if confirmed else None,
                lease_token=None,
                lease_until=None,
            )
        )
        await session.commit()


async def run() -> None:
    connection = await open_connection()
    channel = await connection.channel(publisher_confirms=True)
    try:
        while True:
            async with SessionLocal() as session:
                jobs = await claim_batch(session)
            if not jobs:
                await asyncio.sleep(0.5)
                continue
            for job in jobs:
                try:
                    await publish_job(channel, job)
                except Exception:
                    await finish_publish(job, confirmed=False)
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(run())
