"""Stage 5c contracts: cutoff rule and the cutoff-gated live-feed view (synthetic, offline)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from model.contracts import (
    CORE_FEATURE_COLUMNS,
    LEAD_TIME_S,
    GrtPrediction,
    HeldOutArrival,
    LiveFeedHistory,
    Predictor,
    ScheduledVisit,
    TripObservation,
    prediction_cutoff,
)

T0 = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
D = date(2026, 12, 3)


def visit(seq=5, at=T0):
    return ScheduledVisit(1, "t1", D, seq, "301", "s5", "University of Waterloo Station", at)


def obs(seq, observed_min, delay_s=60):
    sched = T0 - timedelta(minutes=30 - seq)
    return TripObservation(1, "t1", D, seq, sched, sched + timedelta(seconds=delay_s),
                           T0 + timedelta(minutes=observed_min), "stopped_at")


def grt(header_min, delay_s, seq=5):
    return GrtPrediction(1, "t1", D, seq, T0 + timedelta(minutes=header_min),
                         T0 + timedelta(seconds=delay_s), delay_s)


def test_cutoff_is_schedule_minus_frozen_lead():
    assert LEAD_TIME_S == 600
    assert prediction_cutoff(T0) == T0 - timedelta(minutes=10)
    assert visit().cutoff(120) == T0 - timedelta(minutes=2)


def test_naive_timestamps_rejected():
    with pytest.raises(ValueError):
        prediction_cutoff(datetime(2026, 12, 3, 15))
    with pytest.raises(ValueError):
        visit(at=datetime(2026, 12, 3, 15))


def test_view_hides_rows_after_cutoff_inclusive_boundary():
    h = LiveFeedHistory([obs(1, -20), obs(2, -10), obs(3, 0), obs(4, 5)])
    seqs = [o.stop_sequence for o in h.as_of(T0).trip_observations((1, "t1", D))]
    assert seqs == [1, 2, 3]  # observed exactly at the cutoff is available; later is not
    assert h.as_of(T0 - timedelta(minutes=30)).trip_observations((1, "t1", D)) == []


def test_latest_grt_prediction_respects_cutoff_and_staleness():
    h = LiveFeedHistory(grt_predictions=[grt(-9, 30), grt(-2, 90), grt(1, 999)])
    key = visit().key
    assert h.as_of(T0).latest_grt_prediction(key).delay_seconds == 90
    assert h.as_of(T0 - timedelta(minutes=5)).latest_grt_prediction(key).delay_seconds == 30
    # Newest available is 7 min old at this cutoff: stale under the default 300 s rule.
    assert h.as_of(T0 - timedelta(minutes=2, seconds=1)).latest_grt_prediction(key) is None
    assert h.as_of(T0 - timedelta(minutes=2, seconds=1)).latest_grt_prediction(key, None).delay_seconds == 30
    assert h.as_of(T0 - timedelta(minutes=10)).latest_grt_prediction(key) is None


def test_before_truncates_history():
    h = LiveFeedHistory([obs(1, -20), obs(2, 0)], [grt(-1, 10), grt(0, 20)])
    b = h.before(T0)
    assert [o.stop_sequence for o in b.all_observations()] == [1]
    assert [g.delay_seconds for g in b.all_grt_predictions()] == [10]


def test_held_out_arrival_delay_and_observation():
    a = HeldOutArrival(visit(), T0 + timedelta(seconds=75), T0 + timedelta(seconds=80), "stopped_at")
    assert a.delay_seconds == 75
    assert a.as_observation().delay_seconds == 75
    assert a.as_observation().available_at == T0 + timedelta(seconds=80)


def test_predictor_protocol_is_structural():
    class Zero:
        name = "zero"

        def fit(self, train, history, lead_time_s):
            return self

        def predict(self, visit, view):
            return 0.0

    assert isinstance(Zero(), Predictor)
    assert "trip_delay_s" in CORE_FEATURE_COLUMNS


def test_core_row_columns_hold_each_column_once_in_key_then_feature_order():
    from model.contracts import CORE_KEY_COLUMNS, CORE_ROW_COLUMNS

    assert len(CORE_ROW_COLUMNS) == len(set(CORE_ROW_COLUMNS))
    assert CORE_ROW_COLUMNS[: len(CORE_KEY_COLUMNS)] == CORE_KEY_COLUMNS
    assert set(CORE_ROW_COLUMNS) == set(CORE_KEY_COLUMNS) | set(CORE_FEATURE_COLUMNS)
    # stop_sequence is a key and a model input; the row keeps it once, at its key position.
    assert "stop_sequence" in CORE_FEATURE_COLUMNS
    assert CORE_ROW_COLUMNS.count("stop_sequence") == 1
    assert CORE_ROW_COLUMNS == (
        "version_id", "trip_id", "service_date", "stop_sequence", "cutoff", "route_id", "stop_id",
        "tod_minute", "day_of_week", "is_weekend", "trip_delay_s", "trip_delay_age_s",
        "stops_since_trip_delay",
    )
