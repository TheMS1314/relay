import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from .db import SessionLocal
from .models import Delivery, OutboxMessage


async def recover_expired_leases() -> int:
    now = datetime.now(timezone.utc)
    recovered = 0
    async with SessionLocal() as session:
        rows = (await session.scalars(
            select(Delivery).where(
                Delivery.status == "processing",
                Delivery.lease_until.is_not(None),
                Delivery.lease_until < now,
            ).with_for_update(skip_locked=True)
        )).all()
        for delivery in rows:
            delivery.status = "retrying"
            delivery.lease_token = None
            delivery.lease_until = None
            delivery.next_attempt_at = now
            session.add(OutboxMessage(delivery_id=delivery.id, available_at=now))
            recovered += 1
        await session.commit()
    return recovered


async def run() -> None:
    while True:
        await recover_expired_leases()
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(run())
