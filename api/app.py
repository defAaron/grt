"""FastAPI app over the processor's tables. Read-only; connection settings come from libpq variables.

uv run python -m api            # serves on 127.0.0.1:8000
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import psycopg
from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from api.metrics import install as install_metrics
from api.schemas import FeedAge, Health, Realized, Stop, Upcoming, Vehicle, Vehicles
from quality.watchdog import STALE_SECONDS

MODES = {"bus": ("bus_vp", "bus_tu"), "ion": ("ion_vp", "ion_tu")}
HEALTH_FEEDS = ("bus_vp", "ion_vp", "bus_tu", "ion_tu")

LATEST = {
    "vp": "SELECT max(header_timestamp) FROM vehicle_positions WHERE feed_type = %s",
    "tu": "SELECT max(header_timestamp) FROM trip_updates WHERE feed_type = %s",
}

# The latest snapshot's vehicles, each with the delay at its trip's next predicted stop from the
# latest trip-update snapshot of the same mode.
VEHICLES = """
SELECT vp.vehicle_id, vp.trip_id, vp.route_id, vp.latitude, vp.longitude, vp.current_status,
       vp.stop_id, vp.header_timestamp AS observed_at, n.delay_seconds
FROM vehicle_positions vp
LEFT JOIN LATERAL (
    SELECT f.delay_seconds FROM stop_arrival_facts f
    WHERE f.feed_type = %(tu)s AND f.header_timestamp = %(th)s AND f.trip_id = vp.trip_id
      AND (vp.start_date IS NULL OR f.service_date = vp.start_date) AND f.predicted_at IS NOT NULL
    ORDER BY f.service_date DESC, f.stop_sequence LIMIT 1
) n ON true
WHERE vp.feed_type = %(vp)s AND vp.header_timestamp = %(vh)s
  AND vp.latitude IS NOT NULL AND vp.longitude IS NOT NULL
ORDER BY vp.vehicle_id NULLS LAST, vp.entity_id
"""

STOP = """
SELECT s.stop_id, s.stop_name, s.latitude, s.longitude, v.feed_type
FROM stops s JOIN static_versions v USING (version_id)
WHERE s.stop_id = %s
ORDER BY v.first_seen DESC, v.version_id DESC LIMIT 1
"""

UPCOMING = """
SELECT t.route_id, f.trip_id, f.stop_sequence, f.scheduled_at, f.predicted_at, f.delay_seconds
FROM stop_arrival_facts f
JOIN stop_times st ON st.version_id = f.version_id AND st.trip_id = f.trip_id
                  AND st.stop_sequence = f.stop_sequence
JOIN trips t ON t.version_id = f.version_id AND t.trip_id = f.trip_id
WHERE f.feed_type = %(tu)s AND f.header_timestamp = %(th)s AND st.stop_id = %(stop)s
  AND f.predicted_at >= %(th)s
ORDER BY f.predicted_at, f.trip_id LIMIT %(limit)s
"""

RECENT = """
SELECT route_id, trip_id, stop_sequence, scheduled_at, realized_at, delay_seconds, source
FROM arrival_delays
WHERE stop_id = %(stop)s AND realized_at <= %(asof)s
  AND realized_at > %(asof)s - make_interval(mins => %(minutes)s)
ORDER BY realized_at DESC, trip_id LIMIT %(limit)s
"""


def create_app(conninfo: str = "", clock: Callable[[], datetime] | None = None) -> FastAPI:
    clock = clock or (lambda: datetime.now(UTC))
    pool = ConnectionPool(
        conninfo,
        min_size=1,
        max_size=8,
        open=False,
        kwargs={"autocommit": True, "row_factory": dict_row, "connect_timeout": 5},
    )

    @asynccontextmanager
    async def lifespan(_app):
        pool.open(wait=False)
        try:
            yield
        finally:
            pool.close()

    app = FastAPI(
        title="GRT delay API (unofficial)",
        version="1",
        description="Live GRT bus and ION positions and delays computed against the static schedule.",
        lifespan=lifespan,
    )
    install_metrics(app)

    def latest(conn, kind: str, feed: str) -> datetime | None:
        return conn.execute(LATEST[kind], (feed,)).fetchone()["max"]

    @app.get("/vehicles", response_model=Vehicles)
    def vehicles() -> Vehicles:
        out: list[Vehicle] = []
        with pool.connection() as conn:
            for mode, (vp, tu) in MODES.items():
                vh = latest(conn, "vp", vp)
                if vh is None:
                    continue
                th = latest(conn, "tu", tu)
                rows = conn.execute(VEHICLES, {"vp": vp, "vh": vh, "tu": tu, "th": th}).fetchall()
                out += [Vehicle(mode=mode, **r) for r in rows]
        as_of = max((v.observed_at for v in out), default=None)
        return Vehicles(as_of=as_of, vehicles=out)

    @app.get("/stop/{stop_id}", response_model=Stop, responses={404: {"description": "Unknown stop_id"}})
    def stop(
        stop_id: str = Path(max_length=64),
        recent_minutes: int = Query(120, ge=1, le=1440),
        limit: int = Query(20, ge=1, le=100),
    ) -> Stop:
        with pool.connection() as conn:
            row = conn.execute(STOP, (stop_id,)).fetchone()
            if row is None:
                raise HTTPException(404, f"unknown stop_id {stop_id!r}")
            mode = "ion" if row.pop("feed_type") == "ion_static" else "bus"
            tu = MODES[mode][1]
            th = latest(conn, "tu", tu)
            upcoming, recent = [], []
            if th is not None:
                args = {"tu": tu, "th": th, "stop": stop_id, "limit": limit, "minutes": recent_minutes}
                upcoming = [Upcoming(**r) for r in conn.execute(UPCOMING, args).fetchall()]
                recent = [Realized(**r) for r in conn.execute(RECENT, args | {"asof": th}).fetchall()]
        return Stop(**row, mode=mode, as_of=th, upcoming=upcoming, recent=recent)

    @app.get("/health", response_model=Health, responses={503: {"model": Health}})
    def health():
        now = clock()
        feeds, database = [], True
        try:
            with pool.connection(timeout=5) as conn:
                for feed in HEALTH_FEEDS:
                    at = latest(conn, feed[-2:], feed)
                    age = None if at is None else (now - at).total_seconds()
                    feeds.append(
                        FeedAge(
                            feed=feed,
                            last_snapshot_at=at,
                            age_seconds=age,
                            stale=age is None or age > STALE_SECONDS,
                        )
                    )
        except (psycopg.Error, OSError, TimeoutError) as exc:  # pool timeouts subclass psycopg.Error
            database, feeds = (
                False,
                [FeedAge(feed=f, last_snapshot_at=None, age_seconds=None, stale=True) for f in HEALTH_FEEDS],
            )
            app.state.last_health_error = repr(exc)
        status = "down" if not database else "degraded" if any(f.stale for f in feeds) else "ok"
        body = Health(
            status=status, database=database, checked_at=now, stale_after_seconds=STALE_SECONDS, feeds=feeds
        )
        return JSONResponse(body.model_dump(mode="json"), status_code=503 if status == "down" else 200)

    return app
