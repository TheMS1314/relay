from fastapi import Depends, FastAPI, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import engine, get_session
from .models import Base, Delivery, Destination, Event, OutboxMessage
from .schemas import DestinationCreate, EventAccepted, EventCreate

app = FastAPI(title="Relay API", version="0.1.0")


async def require_api_token(authorization: str | None = Header(default=None)) -> None:
    if authorization != f"Bearer {settings.api_token}":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API token")


@app.on_event("startup")
async def create_dev_schema() -> None:
    if settings.database_url.startswith("sqlite"):
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)


@app.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
async def ready(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    await session.execute(select(1))
    return {"status": "ready"}


@app.post("/v1/events", response_model=EventAccepted, status_code=202, dependencies=[Depends(require_api_token)])
async def ingest_event(request: EventCreate, session: AsyncSession = Depends(get_session)) -> EventAccepted:
    existing = await session.scalar(select(Event).where(Event.source_id == request.source_id, Event.provider_event_id == request.provider_event_id))
    if existing:
        return EventAccepted(event_id=existing.id, duplicate=True)

    event = Event(**request.model_dump())
    session.add(event)
    await session.flush()
    destinations = (await session.scalars(select(Destination).where(Destination.status == "active"))).all()
    for destination in destinations:
        delivery = Delivery(event_id=event.id, destination_id=destination.id)
        session.add(delivery)
        await session.flush()
        session.add(OutboxMessage(delivery_id=delivery.id))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(select(Event).where(Event.source_id == request.source_id, Event.provider_event_id == request.provider_event_id))
        if existing:
            return EventAccepted(event_id=existing.id, duplicate=True)
        raise
    return EventAccepted(event_id=event.id)


@app.post("/v1/destinations", dependencies=[Depends(require_api_token)])
async def create_destination(request: DestinationCreate, session: AsyncSession = Depends(get_session)) -> dict[str, str | int]:
    destination = Destination(**request.model_dump())
    session.add(destination)
    await session.commit()
    await session.refresh(destination)
    return {"id": destination.id, "name": destination.name, "endpoint_url": destination.endpoint_url, "concurrency_limit": destination.concurrency_limit}


@app.get("/v1/destinations", dependencies=[Depends(require_api_token)])
async def list_destinations(session: AsyncSession = Depends(get_session)) -> list[dict[str, str | int]]:
    destinations = (await session.scalars(select(Destination).order_by(Destination.created_at))).all()
    return [{"id": item.id, "name": item.name, "endpoint_url": item.endpoint_url, "status": item.status, "concurrency_limit": item.concurrency_limit} for item in destinations]
