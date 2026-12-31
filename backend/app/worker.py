import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import aio_pika
import httpx
from sqlalchemy import select

from .classification import classify_http_status
from .config import settings
from .db import SessionLocal
from .models import DeadLetter, Delivery, DeliveryAttempt, Destination, Event, OutboxMessage
from .rabbit import ensure_destination_queue, open_connection

MAX_ATTEMPTS = 5
LEASE_SECONDS = 60


def delivery_headers(endpoint: str, destination_id: str, delivery_id: str, event_id: str) -> dict[str, str]:
    headers = {"x-relay-delivery-id": delivery_id, "x-relay-event-id": event_id}
    if settings.simulator_origin and settings.simulator_token:
        simulator_url = f"{settings.simulator_origin.rstrip('/')}/simulate/{destination_id}"
        if endpoint == simulator_url:
            headers["Authorization"] = f"Bearer {settings.simulator_token.get_secret_value()}"
    return headers


async def deliver(message: aio_pika.abc.AbstractIncomingMessage) -> None:
    payload = json.loads(message.body)
    terminal_failure = False
    async with SessionLocal() as session:
        delivery = await session.get(Delivery, payload["delivery_id"], with_for_update=True)
        now = datetime.now(timezone.utc)
        if (
            delivery is None
            or delivery.replay_generation != payload["replay_generation"]
            or delivery.status not in {"pending", "retrying"}
            or delivery.next_attempt_at > now
        ):
            await message.ack()
            return
        # FOR SHARE allows concurrent claims but orders them against Pause.
        # Release the lock at claim commit, before doing any network I/O.
        destination = await session.get(Destination, delivery.destination_id, with_for_update={"read": True})
        if destination.status != "active":
            # The delivery lock serializes duplicate broker deliveries. Use a
            # separate pending row since the original publish may still confirm.
            pending = await session.scalar(
                select(OutboxMessage.id).where(
                    OutboxMessage.delivery_id == delivery.id,
                    OutboxMessage.status == "pending",
                ).limit(1)
            )
            if pending is None:
                session.add(OutboxMessage(delivery_id=delivery.id, available_at=delivery.next_attempt_at))
            await session.commit()
            await message.ack()
            return

        lease_token = str(uuid4())
        delivery.status = "processing"
        delivery.lease_token = lease_token
        delivery.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        await session.commit()
        event = await session.get(Event, delivery.event_id)
        attempt_number = delivery.attempt_count + 1

    started = datetime.now(timezone.utc)
    response_code = None
    response_body = None
    error_code = None
    outcome = "failed"
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                destination.endpoint_url,
                json=event.payload,
                headers=delivery_headers(destination.endpoint_url, destination.id, delivery.id, event.id),
                follow_redirects=False,
            )
        response_code = response.status_code
        response_body = response.text[:500]
        outcome = classify_http_status(response.status_code)
    except httpx.TimeoutException:
        error_code = "timeout"
        outcome = "retryable"
    except httpx.HTTPError as error:
        error_code = error.__class__.__name__
        outcome = "retryable"

    async with SessionLocal() as session:
        current = await session.get(Delivery, delivery.id, with_for_update=True)
        if current is None or current.lease_token != lease_token:
            await message.ack()
            return
        current.attempt_count = attempt_number
        current.last_response_code = response_code
        current.last_error = error_code
        current.updated_at = datetime.now(timezone.utc)
        current.lease_token = None
        current.lease_until = None
        if outcome == "delivered":
            current.status = "delivered"
        elif outcome == "retryable" and attempt_number < MAX_ATTEMPTS:
            current.status = "retrying"
            current.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=min(300, 2 ** attempt_number))
            session.add(OutboxMessage(delivery_id=current.id, available_at=current.next_attempt_at))
        else:
            current.status = "failed"
            terminal_failure = True
            session.add(DeadLetter(delivery_id=current.id, reason=error_code or f"HTTP {response_code}"))
        session.add(DeliveryAttempt(
            delivery_id=current.id,
            replay_generation=current.replay_generation,
            attempt_number=attempt_number,
            started_at=started,
            finished_at=datetime.now(timezone.utc),
            outcome=outcome,
            response_code=response_code,
            response_body_excerpt=response_body,
            error_code=error_code,
        ))
        await session.commit()
    if terminal_failure:
        await message.reject(requeue=False)
    else:
        await message.ack()


async def run() -> None:
    connection = await open_connection()
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=20)
    consumed_destinations: set[str] = set()
    try:
        while True:
            async with SessionLocal() as session:
                destinations = (await session.scalars(select(Destination).where(Destination.status == "active"))).all()
            for destination in destinations:
                if destination.id in consumed_destinations:
                    continue
                queue = await ensure_destination_queue(channel, destination.id)
                await queue.consume(deliver, no_ack=False)
                consumed_destinations.add(destination.id)
            await asyncio.sleep(5)
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(run())
