from typing import Any

from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    source_id: str = Field(min_length=1, max_length=160)
    provider_event_id: str = Field(min_length=1, max_length=255)
    event_type: str = Field(min_length=1, max_length=160)
    payload: dict[str, Any]


class EventAccepted(BaseModel):
    event_id: str
    accepted: bool = True
    duplicate: bool = False


class DestinationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    endpoint_url: str = Field(min_length=1, max_length=2048)
    concurrency_limit: int = Field(default=10, ge=1, le=1000)


class SimulatorMode(BaseModel):
    mode: str = Field(pattern="^(success|fail|slow)$")
