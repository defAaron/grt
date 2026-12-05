"""Contract tests for /vehicles, /stop/{id} and /health (database checks need GRT_TEST_COMPOSE=1).

The pinned schema is api/openapi.json. After a deliberate contract change, regenerate it with
`uv run python -m tests.test_api_contract` and commit it with the change.
"""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.schemas import Health, Stop, Vehicles
from ingest.static_refresh import refresh
from processor.__main__ import replay
from quality.watchdog import STALE_SECONDS
from tests.conftest import needs_db

ROOT = Path(__file__).resolve().parents[1]
OPENAPI = ROOT / "api/openapi.json"
REPLAY = ROOT / "tests/fixtures/replay"
DAY = "2026-11-28"
UNREACHABLE = "host=127.0.0.1 port=1 connect_timeout=1"


def openapi_text() -> str:
    return json.dumps(create_app(UNREACHABLE).openapi(), indent=2, sort_keys=True) + "\n"


def test_openapi_matches_the_pinned_contract():
    assert OPENAPI.read_text() == openapi_text(), "contract changed: regenerate api/openapi.json"


def test_health_is_503_when_the_database_is_down():
    with TestClient(create_app(UNREACHABLE)) as client:
        r = client.get("/health")
    assert r.status_code == 503
    body = Health.model_validate(r.json())
    assert (body.status, body.database) == ("down", False)
    assert all(f.stale and f.last_snapshot_at is None for f in body.feeds)


def conninfo(pg) -> str:
    return f"{pg.info.dsn} password={pg.info.password}"


@pytest.fixture
def loaded(pg):
    assert refresh(REPLAY, pg) == 2
    assert sum(replay(pg, REPLAY, [DAY]).values()) == 44
    return pg


def latest(pg, table, feed):
    sql = f"SELECT max(header_timestamp) FROM {table} WHERE feed_type = %s"
    return pg.execute(sql, (feed,)).fetchone()[0]


@needs_db
def test_health_with_no_snapshots_is_degraded(pg):
    with TestClient(create_app(conninfo(pg))) as client:
        r = client.get("/health")
    assert r.status_code == 200
    body = Health.model_validate(r.json())
    assert (body.status, body.database) == ("degraded", True)
    assert [f.feed for f in body.feeds] == ["bus_vp", "ion_vp", "bus_tu", "ion_tu"]
    assert all(f.stale and f.age_seconds is None for f in body.feeds)


@needs_db
def test_vehicles_stop_and_health_on_a_recorded_window(loaded):
    pg = loaded
    heads = {
        f: latest(pg, "vehicle_positions" if f.endswith("vp") else "trip_updates", f)
        for f in ("bus_vp", "ion_vp", "bus_tu", "ion_tu")
    }
    newest = max(heads.values())

    # Health: fresh right after the newest snapshot, stale once the oldest feed passes the limit.
    spread = (newest - min(heads.values())).seconds
    for offset, status in ((0, "ok"), (STALE_SECONDS + 1 + spread, "degraded")):
        clock = lambda o=offset: newest + timedelta(seconds=o)  # noqa: E731
        with TestClient(create_app(conninfo(pg), clock=clock)) as client:
            body = Health.model_validate(client.get("/health").json())
        assert body.status == status, body
        for f in body.feeds:
            assert f.last_snapshot_at == heads[f.feed]
            assert f.age_seconds == (clock() - heads[f.feed]).total_seconds()

    with TestClient(create_app(conninfo(pg))) as client:
        # /vehicles: every vehicle comes from its mode's latest snapshot.
        r = client.get("/vehicles")
        assert r.status_code == 200
        v = Vehicles.model_validate(r.json())
        assert v.as_of == max(heads["bus_vp"], heads["ion_vp"])
        assert {x.mode for x in v.vehicles} == {"bus", "ion"}
        for x in v.vehicles:
            assert x.observed_at == heads[f"{x.mode}_vp"]
        n = pg.execute(
            """SELECT count(*) FROM vehicle_positions
               WHERE (feed_type, header_timestamp) IN ((%s, %s), (%s, %s))
                 AND latitude IS NOT NULL AND longitude IS NOT NULL""",
            ("bus_vp", heads["bus_vp"], "ion_vp", heads["ion_vp"]),
        ).fetchone()[0]
        assert len(v.vehicles) == n
        # The delay shown is the next predicted stop's delay in the latest trip update.
        with_delay = [x for x in v.vehicles if x.delay_seconds is not None]
        assert with_delay
        for x in with_delay[:20]:
            expected = pg.execute(
                """SELECT f.delay_seconds FROM vehicle_positions vp
                   JOIN stop_arrival_facts f ON f.trip_id = vp.trip_id
                    AND (vp.start_date IS NULL OR f.service_date = vp.start_date)
                   WHERE vp.feed_type = %s AND vp.header_timestamp = %s AND vp.vehicle_id = %s
                     AND f.feed_type = %s AND f.header_timestamp = %s AND f.predicted_at IS NOT NULL
                   ORDER BY f.service_date DESC, f.stop_sequence LIMIT 1""",
                (f"{x.mode}_vp", x.observed_at, x.vehicle_id, f"{x.mode}_tu", heads[f"{x.mode}_tu"]),
            ).fetchone()[0]
            assert x.delay_seconds == expected

        # /stop/{id}: a stop with predictions in the latest bus trip update and one with realized arrivals.
        busy = pg.execute(
            """SELECT st.stop_id FROM stop_arrival_facts f
               JOIN stop_times st USING (version_id, trip_id, stop_sequence)
               WHERE f.feed_type = 'bus_tu' AND f.header_timestamp = %s AND f.predicted_at >= %s
               GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1""",
            (heads["bus_tu"], heads["bus_tu"]),
        ).fetchone()[0]
        s = Stop.model_validate(client.get(f"/stop/{busy}").json())
        assert (s.stop_id, s.mode, s.as_of) == (busy, "bus", heads["bus_tu"])
        assert s.upcoming and s.upcoming == sorted(s.upcoming, key=lambda u: (u.predicted_at, u.trip_id))
        for u in s.upcoming:
            assert u.predicted_at >= s.as_of
            assert u.delay_seconds == (u.predicted_at - u.scheduled_at).total_seconds()

        realized_stop, mode = pg.execute(
            """SELECT a.stop_id, CASE v.feed_type WHEN 'ion_static' THEN 'ion' ELSE 'bus' END
               FROM arrival_delays a JOIN static_versions v USING (version_id)
               WHERE a.realized_at <= %s
               ORDER BY a.realized_at DESC, a.stop_id LIMIT 1""",
            (min(heads["bus_tu"], heads["ion_tu"]),),
        ).fetchone()
        s = Stop.model_validate(client.get(f"/stop/{realized_stop}", params={"recent_minutes": 1440}).json())
        assert s.recent and s.mode == mode
        for a in s.recent:
            assert s.as_of - timedelta(days=1) < a.realized_at <= s.as_of
            assert a.delay_seconds == round((a.realized_at - a.scheduled_at).total_seconds())
        assert [a.realized_at for a in s.recent] == sorted((a.realized_at for a in s.recent), reverse=True)

        assert client.get("/stop/no-such-stop").status_code == 404
        assert client.get(f"/stop/{busy}", params={"recent_minutes": 0}).status_code == 422
        assert client.get(f"/stop/{busy}", params={"limit": 101}).status_code == 422


if __name__ == "__main__":
    OPENAPI.write_text(openapi_text())
    print(f"wrote {OPENAPI.relative_to(ROOT)}")
