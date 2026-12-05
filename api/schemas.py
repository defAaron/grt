"""Response models for /vehicles, /stop/{id} and /health: the contract the web map builds against.

Times are UTC ISO 8601. Delays are seconds, positive when late. GTFS-rt carries no delay field:
every delay here is computed against the static schedule in America/Toronto (see processor/).
Changing a model changes api/openapi.json; tests/contract fails until that file is regenerated.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Mode = Literal["bus", "ion"]

DISCLAIMER = (
    "Unofficial student project. Not affiliated with or endorsed by Grand River Transit or the "
    "Region of Waterloo. Delays are estimates computed from GRT's public GTFS feeds."
)


class Vehicle(BaseModel):
    mode: Mode
    vehicle_id: str | None
    trip_id: str | None
    route_id: str | None
    latitude: float
    longitude: float
    current_status: str | None = Field(description="GTFS-rt VehicleStopStatus name, e.g. STOPPED_AT")
    stop_id: str | None
    observed_at: datetime = Field(description="Feed header time of the snapshot this position came from")
    delay_seconds: int | None = Field(
        description="Predicted delay at the trip's next predicted stop, from the latest trip update; "
        "null when the trip has no joined prediction"
    )


class Vehicles(BaseModel):
    as_of: datetime | None = Field(description="Newest snapshot header across bus and ION; null if empty")
    vehicles: list[Vehicle]
    disclaimer: str = DISCLAIMER


class Upcoming(BaseModel):
    route_id: str
    trip_id: str
    stop_sequence: int
    scheduled_at: datetime
    predicted_at: datetime
    delay_seconds: int


class Realized(BaseModel):
    route_id: str
    trip_id: str
    stop_sequence: int
    scheduled_at: datetime
    realized_at: datetime
    delay_seconds: int
    source: Literal["stopped_at", "stable_dropoff"]


class Stop(BaseModel):
    stop_id: str
    stop_name: str | None
    latitude: float | None
    longitude: float | None
    mode: Mode
    as_of: datetime | None = Field(description="Header of the latest trip-update snapshot for this mode")
    upcoming: list[Upcoming] = Field(description="Predicted arrivals at or after as_of, soonest first")
    recent: list[Realized] = Field(
        description="Realized arrivals in the recent_minutes before as_of, newest first"
    )
    disclaimer: str = DISCLAIMER


class FeedAge(BaseModel):
    feed: Literal["bus_vp", "ion_vp", "bus_tu", "ion_tu"]
    last_snapshot_at: datetime | None
    age_seconds: float | None
    stale: bool


class Health(BaseModel):
    status: Literal["ok", "degraded", "down"] = Field(
        description="ok: database up and every feed fresh; degraded: a feed is stale or missing; "
        "down: database unreachable (HTTP 503)"
    )
    database: bool
    checked_at: datetime
    stale_after_seconds: int
    feeds: list[FeedAge]
