import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import aio_pika
from sqlalchemy import select, update

from .db import SessionLocal
from .models import Delivery, Destination, Event, OutboxMessage
from .rabbit import ensure_destination_queue, open_connection

LEASE_SECONDS = 30


async def claim_batch(session, batch_size: int = 50) -> list[OutboxMessage]:
    now = datetime.now(timezone.utc)
    rows = (await session.scalars(
        select(OutboxMessage)
        .where(
            OutboxMessage.status == "pending",
            OutboxMessage.available_at <= now,
        )
        .order_by(OutboxMessage.available_at)
        .with_for_update(skip_locked=True)
        .limit(batch_size)
    )).all()
    for row in rows:
        row.status = "publishing"
        row.lease_token = str(uuid4())
        row.lease_until = now + timedelta(seconds=LEASE_SECONDS)
    await session.commit()
    return rows


async def publish_row(channel: aio_pika.abc.AbstractChannel, row: OutboxMessage) -> None:
    async with SessionLocal() as session:
        delivery = await session.get(Delivery, row.delivery_id)
        if delivery is None:
            return
        event = await session.get(Event, delivery.event_id)
        destination = await session.get(Destination, delivery.destination_id)
        if event is None or destination is None:
            return
        exchange = await ensure_destination_queue(channel, destination.id)
        message = aio_pika.Message(
            body=json.dumps({
                "outbox_id": row.id,
                "delivery_id": delivery.id,
                "event_id": event.id,
                "destination_id": destination.id,
                "replay_generation": delivery.replay_generation,
            }).encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=row.id,
            content_type="application/json",
        )
        await exchange.publish(message, routing_key=f"destination.{destination.id}")
        row = await session.get(OutboxMessage, row.id, with_for_update=True)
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
                rows = await claim_batch(session)
            if not rows:
                await asyncio.sleep(0.5)
                continue
            for row in rows:
                try:
                    await publish_row(channel, row)
                except Exception:
                    async with SessionLocal() as session:
                        failed = await session.get(OutboxMessage, row.id, with_for_update=True)
                        if failed is not None:
                            failed.status = "pending"
                            failed.lease_token = None
                            failed.lease_until = None
                            await session.commit()
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(run())
