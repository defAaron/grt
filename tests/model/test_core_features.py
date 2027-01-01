"""Stage 5c core features: hand-checked rows and zero-leakage property tests (synthetic, offline)."""

from __future__ import annotations

import csv
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from model.contracts import (
    CORE_FEATURE_COLUMNS,
    CORE_KEY_COLUMNS,
    CORE_ROW_COLUMNS,
    LEAD_TIME_S,
    HeldOutArrival,
    LiveFeedHistory,
    ScheduledVisit,
    TripObservation,
)
from model.features.core import (
    ROW_COLUMNS,
    build_feature_row,
    build_feature_table,
    write_feature_csv,
)

WED = date(2026, 12, 16)
T = datetime(2026, 12, 16, 19, 30, tzinfo=UTC)  # 14:30 EST
US = timedelta(microseconds=1)


def visit(seq=5, at=T, trip="t1", service_date=WED, route="7", stop="s5"):
    return ScheduledVisit(1, trip, service_date, seq, route, stop, f"Stop {stop}", at)


def obs(seq, sched, delay_s, observed_at, trip="t1", service_date=WED):
    return TripObservation(1, trip, service_date, seq, sched, sched + timedelta(seconds=delay_s),
                           observed_at, "stopped_at")


def row_for(v, observations):
    return build_feature_row(v, LiveFeedHistory(observations).as_of(v.cutoff()))


def trip_fields(row):
    return row["trip_delay_s"], row["trip_delay_age_s"], row["stops_since_trip_delay"]


# --- hand-checked rows ------------------------------------------------------------------


def test_weekday_row_hand_checked():
    v = visit()
    cutoff = T - timedelta(seconds=LEAD_TIME_S)  # 19:20 UTC
    rows = [
        obs(2, T - timedelta(minutes=20), 60, T - timedelta(minutes=18, seconds=40)),
        obs(3, T - timedelta(minutes=16), 120, T - timedelta(minutes=13, seconds=30)),  # realized 19:16
        obs(5, T, -300, cutoff - US),  # own stop: never counts
        obs(6, T + timedelta(minutes=2), -600, cutoff - US),  # later stop: never counts
    ]
    row = row_for(v, rows)
    assert list(row) == list(ROW_COLUMNS)
    assert row == {
        "version_id": 1,
        "trip_id": "t1",
        "service_date": WED,
        "stop_sequence": 5,
        "cutoff": cutoff,
        "route_id": "7",
        "stop_id": "s5",
        "tod_minute": 14 * 60 + 30,
        "day_of_week": 2,
        "is_weekend": 0,
        "trip_delay_s": 120.0,
        "trip_delay_age_s": 240.0,
        "stops_since_trip_delay": 2,
    }
    assert isinstance(row["trip_delay_s"], float)


def test_row_columns_are_core_key_then_feature_columns():
    assert ROW_COLUMNS is CORE_ROW_COLUMNS
    assert ROW_COLUMNS == tuple(dict.fromkeys(CORE_KEY_COLUMNS + CORE_FEATURE_COLUMNS))
    assert set(ROW_COLUMNS) == set(CORE_KEY_COLUMNS) | set(CORE_FEATURE_COLUMNS)
    row = row_for(visit(), [])
    assert list(row) == list(ROW_COLUMNS)


def test_tie_on_stop_sequence_goes_to_latest_observed():
    s = T - timedelta(minutes=16)
    a = obs(3, s, 30, T - timedelta(minutes=14))
    b = obs(3, s, 90, T - timedelta(minutes=12))
    assert row_for(visit(), [b, a])["trip_delay_s"] == 90.0


def test_no_qualifying_observation_gives_none():
    v = visit()
    assert trip_fields(row_for(v, [])) == (None, None, None)
    same_or_later = [obs(5, T, 60, T - timedelta(minutes=15)), obs(7, T, 60, T - timedelta(minutes=15))]
    assert trip_fields(row_for(v, same_or_later)) == (None, None, None)
    other_trip = [obs(2, T - timedelta(minutes=20), 60, T - timedelta(minutes=15), trip="t2")]
    assert trip_fields(row_for(v, other_trip)) == (None, None, None)


def test_realized_before_cutoff_but_observed_after_is_not_used():
    v = visit()
    cutoff = v.cutoff()
    base = [obs(2, T - timedelta(minutes=20), 60, T - timedelta(minutes=18))]
    late = obs(4, T - timedelta(minutes=14), 30, cutoff + timedelta(seconds=1))
    assert late.realized_at < cutoff
    assert row_for(v, base + [late]) == row_for(v, base)
    assert row_for(v, base + [late])["stops_since_trip_delay"] == 3


def test_observed_at_cutoff_boundary():
    v = visit()
    cutoff = v.cutoff()
    sched = T - timedelta(minutes=14)
    at = obs(4, sched, 30, cutoff)
    after = obs(4, sched, 30, cutoff + US)
    assert trip_fields(row_for(v, [at])) == (30.0, (cutoff - at.realized_at).total_seconds(), 1)
    assert trip_fields(row_for(v, [after])) == (None, None, None)


def test_realized_after_cutoff_is_ignored_defensively():
    v = visit()
    cutoff = v.cutoff()
    weird = obs(4, cutoff, 5, cutoff)  # realized 5 s after the cutoff, yet "observed" at it
    assert trip_fields(row_for(v, [weird])) == (None, None, None)


def test_mismatched_view_raises():
    v = visit()
    h = LiveFeedHistory([])
    with pytest.raises(ValueError):
        build_feature_row(v, h.as_of(v.cutoff() + US))
    with pytest.raises(ValueError):
        build_feature_row(v, h.as_of(T))
    with pytest.raises(ValueError):
        build_feature_row(v, h.as_of(v.cutoff()), lead_time_s=300)
    assert build_feature_row(v, h.as_of(v.cutoff(300)), lead_time_s=300)["cutoff"] == v.cutoff(300)


def test_after_midnight_trip_keeps_service_day():
    fri = date(2026, 12, 18)
    # 25:10 on service date Fri = Sat 01:10 EST = Sat 06:10 UTC.
    v = visit(at=datetime(2026, 12, 19, 6, 10, tzinfo=UTC), service_date=fri)
    row = row_for(v, [])
    assert row["day_of_week"] == 4
    assert row["is_weekend"] == 0
    assert row["tod_minute"] == 70


def test_weekend_flag():
    sat = date(2026, 12, 19)
    row = row_for(visit(at=datetime(2026, 12, 19, 17, 0, tzinfo=UTC), service_date=sat), [])
    assert (row["day_of_week"], row["is_weekend"], row["tod_minute"]) == (5, 1, 12 * 60)


def test_dst_spring_forward_local_minute():
    sun = date(2027, 3, 14)
    # 03:30 EDT (UTC-4) on the spring-forward day = 07:30 UTC.
    assert row_for(visit(at=datetime(2027, 3, 14, 7, 30, tzinfo=UTC), service_date=sun), [])[
        "tod_minute"
    ] == 3 * 60 + 30
    # 01:30 EST (UTC-5), before the jump = 06:30 UTC.
    assert row_for(visit(at=datetime(2027, 3, 14, 6, 30, tzinfo=UTC), service_date=sun), [])[
        "tod_minute"
    ] == 90
    # Afternoon after the jump: 15:00 EDT = 19:00 UTC.
    assert row_for(visit(at=datetime(2027, 3, 14, 19, 0, tzinfo=UTC), service_date=sun), [])[
        "tod_minute"
    ] == 15 * 60


def test_table_one_row_per_visit_in_order_with_duplicates():
    a, b = visit(seq=3, at=T - timedelta(minutes=4)), visit(seq=6, at=T + timedelta(minutes=3))
    c = visit(seq=2, trip="t2")
    h = LiveFeedHistory([obs(2, T - timedelta(minutes=20), 60, T - timedelta(minutes=18))])
    visits = [b, a, c, b]
    rows = build_feature_table(visits, h)
    assert [(r["trip_id"], r["stop_sequence"]) for r in rows] == [("t1", 6), ("t1", 3), ("t2", 2), ("t1", 6)]
    assert rows[0] == rows[3]
    assert [r["cutoff"] for r in rows] == [v.cutoff() for v in visits]
    assert all(list(r) == list(ROW_COLUMNS) for r in rows)
    assert build_feature_table([], h) == []
    assert build_feature_table(iter(visits), h) == rows


def test_table_from_labelled_arrivals_ignores_labels():
    v = visit()
    arrival = HeldOutArrival(v, T + timedelta(minutes=9), T + timedelta(minutes=9, seconds=20), "stopped_at")
    h = LiveFeedHistory([arrival.as_observation()])
    assert build_feature_table([a.visit for a in [arrival]], h) == [row_for(v, [])]


def test_write_feature_csv(tmp_path):
    h = LiveFeedHistory([obs(2, T - timedelta(minutes=20), 60, T - timedelta(minutes=18))])
    rows = build_feature_table([visit(), visit(seq=2)], h)
    path = tmp_path / "features.csv"
    write_feature_csv(rows, path)
    with path.open(newline="") as f:
        out = list(csv.reader(f))
    assert out[0] == list(ROW_COLUMNS)
    first = dict(zip(out[0], out[1], strict=True))
    second = dict(zip(out[0], out[2], strict=True))
    assert first["service_date"] == "2026-12-16"
    assert first["cutoff"] == rows[0]["cutoff"].isoformat()
    assert first["trip_delay_s"] == "60.0"
    assert second["trip_delay_s"] == "" and second["stops_since_trip_delay"] == ""


# --- zero-leakage properties ------------------------------------------------------------

TRIPS = ("t0", "t1", "t2")
BASE = datetime(2026, 12, 16, 18, 0, tzinfo=UTC)
# Offsets span every cutoff in the generated visits, so exact-boundary ties are common.
offset_s = st.integers(min_value=-1200, max_value=2400)
seqs = st.integers(min_value=1, max_value=8)


@st.composite
def observations(draw, trips=TRIPS):
    trip = draw(st.sampled_from(trips))
    seq = draw(seqs)
    sched = BASE + timedelta(seconds=seq * 120)
    realized = BASE + timedelta(seconds=draw(offset_s))
    observed = realized + timedelta(seconds=draw(st.integers(min_value=-60, max_value=900)))
    return TripObservation(1, trip, WED, seq, sched, realized, observed, "stopped_at")


@st.composite
def visits(draw):
    seq = draw(seqs)
    at = BASE + timedelta(seconds=seq * 120 + draw(st.integers(min_value=-300, max_value=300)))
    return ScheduledVisit(1, draw(st.sampled_from(TRIPS)), WED, seq, "7", f"s{seq}", f"Stop {seq}", at)


@st.composite
def future_rows(draw, v):
    """Rows available after ``v``'s cutoff: any trip, any stop (earlier ones too), any delay."""
    cutoff = v.cutoff()
    seq = draw(st.integers(min_value=1, max_value=8))
    sched = BASE + timedelta(seconds=seq * 120)
    if draw(st.booleans()):  # realized before the cutoff, decided after it
        realized = cutoff - timedelta(seconds=draw(st.integers(min_value=0, max_value=1800)))
    else:
        realized = sched + timedelta(seconds=draw(st.integers(min_value=-3600, max_value=3600)))
    observed = cutoff + timedelta(microseconds=draw(st.integers(min_value=1, max_value=3_600_000_000)))
    trip = draw(st.sampled_from((v.trip_id, v.trip_id, *TRIPS)))
    return TripObservation(1, trip, WED, seq, sched, realized, observed, "stopped_at")


history_rows = st.lists(observations(), max_size=25)
visit_lists = st.lists(visits(), min_size=1, max_size=6)
PROPS = settings(max_examples=200, deadline=None)


@PROPS
@given(rows=history_rows, vs=visit_lists)
def test_table_equals_per_visit_filtered_history(rows, vs):
    table = build_feature_table(vs, LiveFeedHistory(rows))
    assert len(table) == len(vs)
    for v, got in zip(vs, table, strict=True):
        cutoff = v.cutoff()
        filtered = LiveFeedHistory([o for o in rows if o.observed_at <= cutoff])
        assert got == build_feature_row(v, filtered.as_of(cutoff))


@PROPS
@given(rows=history_rows, vs=visit_lists, data=st.data())
def test_future_rows_never_change_any_row(rows, vs, data):
    before = build_feature_table(vs, LiveFeedHistory(rows))
    for v, expected in zip(vs, before, strict=True):
        cutoff = v.cutoff()
        future = data.draw(st.lists(future_rows(v), min_size=1, max_size=8))
        assert build_feature_row(v, LiveFeedHistory(rows + future).as_of(cutoff)) == expected


@PROPS
@given(rows=history_rows, vs=visit_lists, data=st.data())
def test_perturbing_unavailable_rows_never_changes_row(rows, vs, data):
    before = build_feature_table(vs, LiveFeedHistory(rows))
    for v, expected in zip(vs, before, strict=True):
        cutoff = v.cutoff()
        perturbed = [
            replace(o, realized_at=o.realized_at + timedelta(
                seconds=data.draw(st.integers(min_value=-3600, max_value=3600))
            ))
            if o.available_at > cutoff else o
            for o in rows
        ]
        assert build_feature_row(v, LiveFeedHistory(perturbed).as_of(cutoff)) == expected
