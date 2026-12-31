from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, SecretStr
from sqlalchemy import String, and_, case, cast, delete, desc, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .dashboard_auth import (
    NO_STORE, SESSION_AGE, create_session, has_dashboard_session, password_matches,
    require_api_token, require_simulator_access, same_origin, session_cookie_name,
)
from .db import engine, get_session
from .models import Base, DeadLetter, Delivery, DeliveryAttempt, Destination, Event, OutboxMessage
from .schemas import BulkReplay, DestinationCreate, DestinationUpdate, EventAccepted, EventCreate, SimulatorMode
from .security import validate_destination_url

app = FastAPI(title="Relay API", version="0.1.0")
DASHBOARD_HEADERS = {
    **NO_STORE,
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
}


@app.middleware("http")
async def prevent_private_api_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/v1/", "/simulate/")):
        response.headers["Cache-Control"] = "no-store"
    return response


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


class DashboardCredentials(BaseModel):
    password: SecretStr


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
async def dashboard(request: Request):
    if not has_dashboard_session(request):
        return RedirectResponse("/sign-in", headers=NO_STORE)
    return FileResponse("backend/static/index.html", headers=DASHBOARD_HEADERS)


@app.get("/sign-in", include_in_schema=False)
async def sign_in_page(request: Request):
    if has_dashboard_session(request):
        return RedirectResponse("/", headers=NO_STORE)
    return FileResponse("backend/static/sign-in.html", headers=DASHBOARD_HEADERS)


@app.post("/dashboard/session", include_in_schema=False)
async def dashboard_sign_in(request: Request, credentials: DashboardCredentials):
    if not same_origin(request):
        raise HTTPException(status_code=403, detail="Invalid request origin", headers=NO_STORE)
    if settings.dashboard_password is None:
        raise HTTPException(status_code=503, detail="Dashboard access is not configured", headers=NO_STORE)
    if not password_matches(credentials.password.get_secret_value()):
        raise HTTPException(status_code=401, detail="Could not sign in with that password", headers=NO_STORE)
    response = JSONResponse({"signed_in": True}, headers=NO_STORE)
    response.set_cookie(
        session_cookie_name(), create_session(), max_age=SESSION_AGE,
        httponly=True, secure=settings.dashboard_secure_cookie, samesite="strict",
    )
    return response


@app.delete("/dashboard/session", include_in_schema=False)
async def dashboard_sign_out(request: Request):
    if not same_origin(request):
        raise HTTPException(status_code=403, detail="Invalid request origin", headers=NO_STORE)
    response = Response(status_code=204, headers=NO_STORE)
    response.delete_cookie(
        session_cookie_name(), httponly=True, secure=settings.dashboard_secure_cookie, samesite="strict",
    )
    return response


@app.post("/v1/events", response_model=EventAccepted, status_code=202, dependencies=[Depends(require_api_token)])
async def ingest_event(request: EventCreate, session: AsyncSession = Depends(get_session)) -> EventAccepted:
    # Let the unique constraint arbitrate simultaneous provider retries.
    event_id = await session.scalar(
        insert(Event).values(**request.model_dump())
        .on_conflict_do_nothing(constraint="uq_event_provider_key")
        .returning(Event.id)
    )
    if event_id is None:
        existing_id = await session.scalar(select(Event.id).where(
            Event.source_id == request.source_id, Event.provider_event_id == request.provider_event_id,
        ))
        return EventAccepted(event_id=existing_id, duplicate=True)

    destinations = await session.scalars(select(Destination.id).where(Destination.status == "active"))
    for destination_id in destinations:
        delivery = Delivery(event_id=event_id, destination_id=destination_id)
        session.add(delivery)
        await session.flush()
        session.add(OutboxMessage(delivery_id=delivery.id))
    await session.commit()
    return EventAccepted(event_id=event_id)


@app.post("/v1/destinations", dependencies=[Depends(require_api_token)])
async def create_destination(request: DestinationCreate, session: AsyncSession = Depends(get_session)) -> dict[str, str | int]:
    try:
        validate_destination_url(request.endpoint_url, settings.allow_private_destinations)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    destination = Destination(**request.model_dump())
    session.add(destination)
    await session.commit()
    await session.refresh(destination)
    return {"id": destination.id, "name": destination.name, "endpoint_url": destination.endpoint_url, "concurrency_limit": destination.concurrency_limit}


@app.patch("/v1/destinations/{destination_id}", dependencies=[Depends(require_api_token)])
async def update_destination(destination_id: str, request: DestinationUpdate, session: AsyncSession = Depends(get_session)) -> dict:
    destination = await session.get(Destination, destination_id)
    if destination is None:
        raise HTTPException(status_code=404, detail="Destination not found")
    updates = request.model_dump(exclude_unset=True)
    if "endpoint_url" in updates:
        try:
            validate_destination_url(updates["endpoint_url"], settings.allow_private_destinations)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    for key, value in updates.items():
        setattr(destination, key, value)
    await session.commit()
    return {"id": destination.id, "name": destination.name, "endpoint_url": destination.endpoint_url, "status": destination.status, "concurrency_limit": destination.concurrency_limit}


@app.get("/v1/destinations", dependencies=[Depends(require_api_token)])
async def list_destinations(session: AsyncSession = Depends(get_session)) -> list[dict[str, str | int]]:
    destinations = (await session.scalars(select(Destination).order_by(Destination.created_at))).all()
    return [{"id": item.id, "name": item.name, "endpoint_url": item.endpoint_url, "status": item.status, "concurrency_limit": item.concurrency_limit, "simulator_mode": item.simulator_mode} for item in destinations]


@app.get("/v1/destinations/health", dependencies=[Depends(require_api_token)])
async def destination_health(session: AsyncSession = Depends(get_session)) -> list[dict]:
    destinations = (await session.scalars(select(Destination).order_by(Destination.created_at))).all()
    health = []
    for destination in destinations:
        total = await session.scalar(select(func.count(Delivery.id)).where(Delivery.destination_id == destination.id)) or 0
        delivered = await session.scalar(select(func.count(Delivery.id)).where(Delivery.destination_id == destination.id, Delivery.status == "delivered")) or 0
        failed = await session.scalar(select(func.count(Delivery.id)).where(Delivery.destination_id == destination.id, Delivery.status == "failed")) or 0
        active = await session.scalar(select(func.count(Delivery.id)).where(Delivery.destination_id == destination.id, Delivery.status.in_(["pending", "processing", "retrying"]))) or 0
        health.append({
            "destination_id": destination.id,
            "total_deliveries": total,
            "delivered": delivered,
            "failed": failed,
            "active": active,
            "success_rate": round(delivered / total * 100, 1) if total else None,
        })
    return health


@app.post("/v1/simulator/{destination_id}/mode", dependencies=[Depends(require_api_token)])
async def set_simulator_mode(destination_id: UUID, request: SimulatorMode, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    destination = await session.get(Destination, str(destination_id))
    if destination is None:
        raise HTTPException(status_code=404, detail="Destination not found")
    destination.simulator_mode = request.mode
    await session.commit()
    return {"destination_id": str(destination_id), "mode": request.mode}


@app.post("/simulate/{destination_id}", dependencies=[Depends(require_simulator_access)])
async def simulate_destination(destination_id: UUID, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    import asyncio

    destination = await session.get(Destination, str(destination_id))
    if destination is None:
        raise HTTPException(status_code=404, detail="Destination not found")
    if destination.simulator_mode == "slow":
        await asyncio.sleep(2.5)
    if destination.simulator_mode == "fail":
        raise HTTPException(status_code=503, detail="Simulator is failing on purpose")
    return {"status": "ok", "destination_id": str(destination_id)}


@app.get("/v1/dead-letters", dependencies=[Depends(require_api_token)])
async def list_dead_letters(session: AsyncSession = Depends(get_session)) -> list[dict]:
    rows = (await session.execute(
        select(DeadLetter, Delivery.event_id, Delivery.destination_id)
        .join(Delivery, DeadLetter.delivery_id == Delivery.id)
        .where(Delivery.status == "failed")
        .order_by(desc(DeadLetter.created_at))
        .limit(200)
    )).all()
    return [
        {"id": row.id, "delivery_id": row.delivery_id, "event_id": event_id,
         "destination_id": destination_id, "reason": row.reason, "created_at": row.created_at}
        for row, event_id, destination_id in rows
    ]


async def queue_replays(session: AsyncSession, deliveries: Sequence[Delivery]) -> None:
    if not deliveries:
        return
    now = datetime.now(timezone.utc)
    # The callers hold delivery locks. Retire scheduled work before creating
    # a new generation. Already published messages carry the old generation.
    await session.execute(delete(OutboxMessage).where(
        OutboxMessage.delivery_id.in_([delivery.id for delivery in deliveries]),
        OutboxMessage.status.in_(["pending", "publishing"]),
    ))
    for delivery in deliveries:
        delivery.last_response_code = None
        delivery.replay_generation += 1
        delivery.status = "pending"
        delivery.attempt_count = 0
        delivery.last_error = None
        delivery.next_attempt_at = now
        session.add(OutboxMessage(delivery_id=delivery.id))
    await session.execute(delete(DeadLetter).where(DeadLetter.delivery_id.in_([
        delivery.id for delivery in deliveries
    ])))


@app.post("/v1/dead-letters/{dead_letter_id}/replay", dependencies=[Depends(require_api_token)])
async def replay_dead_letter(dead_letter_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    try:
        UUID(dead_letter_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Dead letter not found") from error
    dead_letter = await session.get(DeadLetter, dead_letter_id)
    if dead_letter is None:
        raise HTTPException(status_code=404, detail="Dead letter not found")
    delivery = await session.get(Delivery, dead_letter.delivery_id, with_for_update=True)
    if delivery is None:
        raise HTTPException(status_code=404, detail="Delivery not found")
    if delivery.status != "failed" or not await session.get(DeadLetter, dead_letter_id, populate_existing=True):
        raise HTTPException(status_code=409, detail="Dead letter is no longer replayable")
    await queue_replays(session, [delivery])
    await session.commit()
    return {"dead_letter_id": dead_letter_id, "delivery_id": delivery.id, "status": "replay_queued"}


@app.get("/v1/events", dependencies=[Depends(require_api_token)])
async def list_events(
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=200),
    before: datetime | None = Query(default=None),
    before_id: UUID | None = Query(default=None),
    include_deliveries: bool = False,
    q: str | None = Query(default=None, max_length=200),
    source_id: str | None = Query(default=None, max_length=160),
    event_type: str | None = Query(default=None, max_length=160),
) -> list[dict]:
    query = select(Event).order_by(desc(Event.received_at), desc(Event.id)).limit(limit)
    if before:
        older = Event.received_at < before
        if before_id:
            older = or_(older, and_(Event.received_at == before, Event.id < str(before_id)))
        query = query.where(older)
    if q:
        query = query.where(cast(Event.id, String).ilike(f"%{q}%") | Event.provider_event_id.ilike(f"%{q}%"))
    if source_id:
        query = query.where(Event.source_id == source_id)
    if event_type:
        query = query.where(Event.event_type == event_type)
    events = (await session.scalars(query)).all()
    deliveries_by_event = {}
    if include_deliveries and events:
        deliveries = (await session.execute(
            select(Delivery.event_id, Delivery.status).where(Delivery.event_id.in_([event.id for event in events]))
        )).all()
        for event_id, delivery_status in deliveries:
            deliveries_by_event.setdefault(event_id, []).append({"status": delivery_status})
    return [{
        "id": item.id,
        "source_id": item.source_id,
        "provider_event_id": item.provider_event_id,
        "event_type": item.event_type,
        "payload": item.payload,
        "received_at": item.received_at,
        **({"deliveries": deliveries_by_event.get(item.id, [])} if include_deliveries else {}),
    } for item in events]


@app.get("/v1/summary", dependencies=[Depends(require_api_token)])
async def summary(session: AsyncSession = Depends(get_session)) -> dict:
    total_events = await session.scalar(select(func.count(Event.id))) or 0
    total_deliveries, delivered, failed, active = (await session.execute(select(
        func.count(Delivery.id),
        func.count(Delivery.id).filter(Delivery.status == "delivered"),
        func.count(Delivery.id).filter(Delivery.status == "failed"),
        func.count(Delivery.id).filter(Delivery.status.in_(["pending", "processing", "retrying"])),
    ))).one()
    pending_outbox = await session.scalar(select(func.count(OutboxMessage.id)).where(OutboxMessage.status == "pending")) or 0
    destinations = await session.scalar(select(func.count(Destination.id)).where(Destination.status == "active")) or 0
    end = datetime.now(timezone.utc)
    interval = timedelta(hours=2)
    start = end - 12 * interval
    starts = [start + index * interval for index in range(12)]
    counts = (await session.execute(select(*[
        func.count(Event.id).filter(Event.received_at >= bucket, Event.received_at < bucket + interval)
        for bucket in starts
    ]).where(Event.received_at >= start, Event.received_at < end))).one()
    return {
        "total_events": total_events, "total_deliveries": total_deliveries,
        "delivered": delivered, "failed": failed, "active": active,
        "active_destinations": destinations, "events_last_24h": sum(counts),
        "event_volume": [{"start": bucket, "count": count} for bucket, count in zip(starts, counts)],
        "event_volume_end": end, "pending_outbox": pending_outbox,
        "success_rate": round(delivered / total_deliveries * 100, 1) if total_deliveries else None,
    }


@app.get("/v1/insights", dependencies=[Depends(require_api_token)])
async def insights(
    group_by: Literal["time", "event_type", "destination"] = "time",
    session: AsyncSession = Depends(get_session),
) -> dict:
    end = datetime.now(timezone.utc)
    interval = timedelta(hours=2)
    start = end - 12 * interval
    boundaries = [start + index * interval for index in range(12)]
    window = (Event.received_at >= start, Event.received_at < end)
    deliveries = func.count(Delivery.id)
    counts = (
        func.count(Event.id.distinct()),
        deliveries,
        deliveries.filter(Delivery.status == "delivered"),
        deliveries.filter(Delivery.status == "failed"),
    )
    if group_by == "destination":
        query = (
            select(Destination.name, *counts, Destination.id)
            .select_from(Event)
            .join(Delivery, Delivery.event_id == Event.id)
            .join(Destination, Destination.id == Delivery.destination_id)
            .where(*window)
            .group_by(Destination.id, Destination.name)
            .order_by(deliveries.desc(), Destination.name, Destination.id)
        )
    else:
        group = Event.event_type
        if group_by == "time":
            group = case(*[
                (Event.received_at < boundary + interval, index)
                for index, boundary in enumerate(boundaries)
            ])
        query = (
            select(group, *counts)
            .select_from(Event)
            .outerjoin(Delivery, Delivery.event_id == Event.id)
            .where(*window)
            .group_by(group)
            .order_by(counts[0].desc(), group)
        )
    rows = (await session.execute(query.limit(13))).all()

    def measures(accepted: int, total: int, delivered: int, failed: int) -> dict:
        return {"accepted": accepted, "deliveries": total, "delivered": delivered, "failed": failed}

    if group_by == "time":
        by_bucket = {index: measures(*values) for index, *values in rows}
        points = [
            {"start": boundary, **by_bucket.get(index, measures(0, 0, 0, 0))}
            for index, boundary in enumerate(boundaries)
        ]
    elif group_by == "destination":
        points = [
            {"label": label, "destination_id": destination_id, **measures(*values)}
            for label, *values, destination_id in rows[:12]
        ]
    else:
        points = [{"label": label, **measures(*values)} for label, *values in rows[:12]]
    return {"end": end, "points": points, "truncated": len(rows) > 12}


@app.get("/v1/events/{event_id}", dependencies=[Depends(require_api_token)])
async def get_event(event_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    deliveries = (await session.scalars(select(Delivery).where(Delivery.event_id == event_id))).all()
    attempts = (await session.scalars(
        select(DeliveryAttempt).where(DeliveryAttempt.delivery_id.in_([item.id for item in deliveries]))
        .order_by(DeliveryAttempt.started_at, DeliveryAttempt.id)
    )).all() if deliveries else []
    return {
        "id": event.id,
        "source_id": event.source_id,
        "provider_event_id": event.provider_event_id,
        "event_type": event.event_type,
        "payload": event.payload,
        "received_at": event.received_at,
        "deliveries": [{"id": item.id, "destination_id": item.destination_id, "status": item.status, "attempt_count": item.attempt_count, "last_response_code": item.last_response_code, "last_error": item.last_error} for item in deliveries],
        "attempts": [{"id": item.id, "delivery_id": item.delivery_id, "attempt_number": item.attempt_number, "outcome": item.outcome, "response_code": item.response_code, "response_body_excerpt": item.response_body_excerpt, "error_code": item.error_code, "started_at": item.started_at, "finished_at": item.finished_at} for item in attempts],
    }


@app.post("/v1/events/{event_id}/replay", dependencies=[Depends(require_api_token)])
async def replay_event(event_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    deliveries = (await session.scalars(
        select(Delivery).where(Delivery.event_id == event_id, Delivery.status.in_(["failed", "retrying"]))
        .order_by(Delivery.id).with_for_update()
    )).all()
    await queue_replays(session, deliveries)
    await session.commit()
    return {"event_id": event_id, "replayed_deliveries": str(len(deliveries))}


@app.post("/v1/replays", dependencies=[Depends(require_api_token)])
async def bulk_replay(request: BulkReplay, session: AsyncSession = Depends(get_session)) -> dict[str, int]:
    deliveries = (await session.scalars(
        select(Delivery).where(Delivery.event_id.in_(request.event_ids), Delivery.status.in_(["failed", "retrying"]))
        .order_by(Delivery.id).with_for_update()
    )).all()
    await queue_replays(session, deliveries)
    await session.commit()
    return {"events": len(request.event_ids), "replayed_deliveries": len(deliveries)}


app.mount("/", StaticFiles(directory="backend/static"), name="frontend")
