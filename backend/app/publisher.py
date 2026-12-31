import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import aio_pika
from sqlalchemy import select

from .db import SessionLocal
from .models import Delivery, Destination, Event, OutboxMessage
from .rabbit import declare_topology, ensure_destination_queue, open_connection

LEASE_SECONDS = 30


async def claim_batch(session, batch_size: int = 50) -> list[dict[str, str | int]]:
    now = datetime.now(timezone.utc)
    rows = (await session.scalars(
        select(OutboxMessage)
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
    for row in rows:
        delivery = await session.get(Delivery, row.delivery_id)
        event = await session.get(Event, delivery.event_id) if delivery else None
        destination = await session.get(Destination, delivery.destination_id) if delivery else None
        if not delivery or not event or not destination:
            row.status = "published"
            continue
        row.status = "publishing"
        row.lease_token = str(uuid4())
        row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        jobs.append({
            "outbox_id": row.id,
            "delivery_id": delivery.id,
            "event_id": event.id,
            "destination_id": destination.id,
            "replay_generation": delivery.replay_generation,
        })
    await session.commit()
    return jobs


async def publish_job(channel: aio_pika.abc.AbstractChannel, job: dict[str, str | int]) -> None:
    destination_id = str(job["destination_id"])
    exchange = await declare_topology(channel)
    await ensure_destination_queue(channel, destination_id)
    message = aio_pika.Message(
        body=json.dumps(job).encode(),
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        message_id=str(job["outbox_id"]),
        content_type="application/json",
    )
    await exchange.publish(message, routing_key=f"destination.{destination_id}")
    async with SessionLocal() as session:
        row = await session.get(OutboxMessage, str(job["outbox_id"]), with_for_update=True)
        if row is not None:
            row.status = "published"
            row.published_at = datetime.now(timezone.utc)
            row.lease_token = None
            row.lease_until = None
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
                    async with SessionLocal() as session:
                        row = await session.get(OutboxMessage, str(job["outbox_id"]), with_for_update=True)
                        if row is not None:
                            row.status = "pending"
                            row.lease_token = None
                            row.lease_until = None
                            await session.commit()
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(run())
