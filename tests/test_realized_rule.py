"""The realized-arrival rule (docs/stages.md, Stage 2) on synthetic snapshots."""

from datetime import date

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ingest.static_refresh import refresh
from processor.process import process_snapshot
from tests.conftest import calendar_only_zip, needs_db
from tests.rt import trip_update, vehicle
from tests.test_delay_properties import scheduled

DAY, START = date(2026, 11, 28), "20261128"
BUS_STOPS, ION_STOPS = ["A", "B", "C", "D"], ["6001", "6002", "6003", "6004"]
TIMES = ["10:00:00", "10:05:00", "10:10:00", "10:15:00"]
T0 = int(scheduled(DAY, 10 * 3600).timestamp())  # scheduled time of the first stop
SKIPPED = 1

pytestmark = needs_db


@pytest.fixture
def db(pg, tmp_path):
    calendar_only_zip(
        tmp_path / "static/bus_static/2026-11-25/1795636605590.zip",
        date(2026, 12, 20),
        40,
        BUS_STOPS,
        TIMES,
        first_seq=1,
        trip_id="B1",
    )
    calendar_only_zip(
        tmp_path / "static/ion_static/2026-11-25/1795636605590.zip",
        date(2026, 12, 20),
        40,
        ION_STOPS,
        TIMES,
        first_seq=0,
        trip_id="I1",
    )
    assert refresh(tmp_path, pg) == 2
    return pg


def reset(pg):
    pg.execute("TRUNCATE stop_arrival_facts, realized_arrivals, trip_updates, vehicle_positions")


def facts(pg, trip):
    return sorted(
        r[0]
        for r in pg.execute(
            "SELECT DISTINCT stop_sequence FROM stop_arrival_facts WHERE trip_id = %s", (trip,)
        )
    )


def realized(pg, trip):
    return {
        seq: (int(at.timestamp()), source)
        for seq, at, source in pg.execute(
            "SELECT stop_sequence, realized_at, source FROM realized_arrivals WHERE trip_id = %s", (trip,)
        )
    }


def bus_tu(header, preds):
    """preds: {static/realtime bus sequence: unix time}; bus TU sequences equal the schedule's."""
    return trip_update(header, "B1", START, [(s, BUS_STOPS[s - 1], t) for s, t in sorted(preds.items())])


def test_bus_and_ion_sequence_offsets(db):
    # Bus TU sequence = schedule sequence; ION TU sequence = schedule sequence + 1.
    process_snapshot(db, "bus_tu", bus_tu(T0, {2: T0 + 300, 3: T0 + 600, 4: T0 + 900}))
    process_snapshot(
        db,
        "ion_tu",
        trip_update(T0, "I1", START, [(rt, ION_STOPS[rt - 1], T0 + 60 * rt) for rt in (2, 3, 4)]),
    )
    assert facts(db, "B1") == [2, 3, 4]
    assert facts(db, "I1") == [1, 2, 3]
    # STOPPED_AT reports the next sequence in both modes: realtime 3 is schedule sequence 2.
    process_snapshot(db, "bus_vp", vehicle(T0 + 310, "B1", START, 3, timestamp=T0 + 305))
    process_snapshot(db, "ion_vp", vehicle(T0 + 130, "I1", START, 3, timestamp=T0 + 125))
    assert realized(db, "B1") == {2: (T0 + 305, "stopped_at")}
    assert realized(db, "I1") == {2: (T0 + 125, "stopped_at")}


def test_tu_stop_id_must_match_schedule(db):
    process_snapshot(db, "bus_tu", trip_update(T0, "B1", START, [(2, "C", T0 + 300)]))
    assert facts(db, "B1") == []


def test_stable_prediction_then_drop_off(db):
    process_snapshot(db, "bus_tu", bus_tu(T0, {2: T0 + 300, 3: T0 + 600}))
    process_snapshot(db, "bus_tu", bus_tu(T0 + 30, {2: T0 + 320, 3: T0 + 610}))  # moved 20 s: stable
    assert realized(db, "B1") == {}
    process_snapshot(db, "bus_tu", bus_tu(T0 + 60, {3: T0 + 615}))  # stop 2 dropped off
    assert realized(db, "B1") == {2: (T0 + 320, "stable_dropoff")}


def test_unstable_prediction_is_not_realized(db):
    process_snapshot(db, "bus_tu", bus_tu(T0, {2: T0 + 300, 3: T0 + 600}))
    process_snapshot(db, "bus_tu", bus_tu(T0 + 30, {2: T0 + 400, 3: T0 + 610}))  # moved 100 s
    process_snapshot(db, "bus_tu", bus_tu(T0 + 60, {3: T0 + 615}))
    assert realized(db, "B1") == {}


def test_skipped_stop_is_never_realized(db):
    stops = [(2, "B", T0 + 300, SKIPPED), (3, "C", T0 + 600)]
    process_snapshot(db, "bus_tu", trip_update(T0, "B1", START, stops))
    process_snapshot(db, "bus_tu", trip_update(T0 + 30, "B1", START, stops))
    process_snapshot(db, "bus_tu", bus_tu(T0 + 60, {3: T0 + 610}))
    assert realized(db, "B1") == {}


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    st.lists(st.integers(250, 400), min_size=1, max_size=3),  # STOPPED_AT timestamps (offset from T0)
    st.lists(st.integers(0, 3), min_size=3, max_size=3),  # where each VP lands among the 3 TU snapshots
)
def test_stopped_at_overrides_fallback_in_any_order(db, stopped, slots):
    reset(db)
    tus = [
        bus_tu(T0, {2: T0 + 300, 3: T0 + 600}),
        bus_tu(T0 + 30, {2: T0 + 310, 3: T0 + 600}),
        bus_tu(T0 + 60, {3: T0 + 600}),
    ]  # stable drop-off would give T0 + 310
    vps = [
        vehicle(T0 + s + 5, "B1", START, 3, timestamp=T0 + s, entity_id=f"V{i}")
        for i, s in enumerate(stopped)
    ]
    order = [(slot, 1, ("bus_vp", vp)) for slot, vp in zip(slots, vps, strict=False)]
    order += [(i, 0, ("bus_tu", tu)) for i, tu in enumerate(tus)]  # TU keep header order
    for _, _, (feed, msg) in sorted(order, key=lambda x: (x[0], x[1])):
        process_snapshot(db, feed, msg)
    assert realized(db, "B1") == {2: (T0 + min(stopped), "stopped_at")}

    for _, _, (feed, msg) in sorted(order, key=lambda x: (x[0], x[1])):  # replay: no change
        process_snapshot(db, feed, msg)
    assert realized(db, "B1") == {2: (T0 + min(stopped), "stopped_at")}
