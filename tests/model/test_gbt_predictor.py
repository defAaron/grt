"""Stage 5c GBT predictor: harness end to end, zero leakage, determinism and edge cases (synthetic).

No real data, no benchmark: nothing here asserts an error figure. The data are the synthetic
labels and GRT rows of tests/model/test_eval_harness.py.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import date, timedelta
from functools import lru_cache

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from model.contracts import (
    LEAD_TIME_S,
    GrtPrediction,
    HeldOutArrival,
    LiveFeedHistory,
    Predictor,
    TripObservation,
)
from model.eval.__main__ import main as eval_main
from model.eval.predictors import load_predictor
from model.gbt import GbtPredictor, make_predictor
from tests.model.test_eval_harness import build_dataset, grt_at, make_label
from tests.model.test_eval_io import write_grt, write_labels

TRAIN_DAYS = 5
HEADLINE = ["baseline", "grt", "gbt", "schedule"]


# --- shared synthetic data ----------------------------------------------------------------


@lru_cache(maxsize=1)
def _data() -> tuple[list[HeldOutArrival], list[HeldOutArrival]]:
    labels, _grt = build_dataset(n_days=8)
    first_test = min(a.service_date for a in labels) + timedelta(days=TRAIN_DAYS)
    train = [a for a in labels if a.service_date < first_test]
    test = [a for a in labels if a.service_date >= first_test]
    return train, test


def _all_labels() -> list[HeldOutArrival]:
    train, test = _data()
    return train + test


def _history(labels=None, extra=()) -> LiveFeedHistory:
    labels = _all_labels() if labels is None else labels
    return LiveFeedHistory([a.as_observation() for a in labels] + list(extra))


@lru_cache(maxsize=1)
def _fitted() -> GbtPredictor:
    train, _test = _data()
    return GbtPredictor().fit(train, _history(), LEAD_TIME_S)


def _predict(p: GbtPredictor, visits, history: LiveFeedHistory) -> list[float | None]:
    return [p.predict(v, history.as_of(v.cutoff(LEAD_TIME_S))) for v in visits]


def _test_visits():
    return [a.visit for a in _data()[1]]


def _obs(a_visit, seq: int, delay: float, observed_at, source="stopped_at") -> TripObservation:
    sched = a_visit.scheduled_at - timedelta(minutes=10 * (a_visit.stop_sequence - seq))
    return TripObservation(
        a_visit.version_id, a_visit.trip_id, a_visit.service_date, seq, sched,
        sched + timedelta(seconds=delay), observed_at, source,
    )


# --- a. end to end through grt-eval ------------------------------------------------------


@pytest.fixture
def exported(tmp_path):
    labels, grt = build_dataset(n_days=12)
    # Fresh GRT rows at seq 3 too, so every headline predictor shares a non-empty matched set.
    grt += [grt_at(a, 60, delay=75) for a in labels if a.visit.stop_sequence == 3]
    late = [
        GrtPrediction(g.version_id, g.trip_id, g.service_date, g.stop_sequence,
                      g.header_timestamp + timedelta(seconds=LEAD_TIME_S), g.predicted_at, 9999.0)
        for g in grt
    ]
    return {
        "labels": write_labels(tmp_path / "labels.csv", labels),
        "grt": write_grt(tmp_path / "grt.csv", grt),
        "grt_with_late": write_grt(tmp_path / "grt_late.csv", grt + late),
    }


def _reject_constant(name: str):
    raise ValueError(f"non-standard JSON constant {name}")


def _run_eval(capsys, labels, grt, out) -> dict:
    rc = eval_main([
        "--labels", str(labels), "--grt", str(grt), "--out", str(out),
        "--predictor", "model.gbt:make_predictor",
    ])
    capsys.readouterr()
    assert rc == 0
    return json.loads(out.read_text(), parse_constant=_reject_constant)


def test_grt_eval_scores_gbt_on_the_matched_set(tmp_path, capsys, exported):
    report = _run_eval(capsys, exported["labels"], exported["grt"], tmp_path / "report.json")
    assert report["predictors"] == HEADLINE
    assert report["headline_predictors"] == ["baseline", "grt", "gbt"]
    assert report["totals"]["folds_scored"] >= 1
    assert report["totals"]["matched"] > 0

    checked = 0
    for name, sl in report["slices"].items():
        if sl["matched"] == 0:
            continue
        checked += 1
        assert sl["matched_check"]["identical"] is True, name
        assert sl["matched_check"]["n"] == sl["matched"]
        assert set(HEADLINE) <= set(sl["matched_check"]["predictors"])
        for p in HEADLINE:
            assert sl["metrics"][p]["n"] == sl["matched"], (name, p)
    assert checked >= 1

    scored = [f for f in report["folds"] if f["skipped"] is None]
    assert scored
    for fold in scored:
        assert fold["predictor_coverage"]["gbt"]["coverage"] == 1.0


def test_grt_rows_after_the_cutoff_leave_the_gbt_report_unchanged(tmp_path, capsys, exported):
    clean = _run_eval(capsys, exported["labels"], exported["grt"], tmp_path / "clean.json")
    leaky = _run_eval(capsys, exported["labels"], exported["grt_with_late"], tmp_path / "leaky.json")
    assert leaky["inputs"]["grt_rows"] == 2 * clean["inputs"]["grt_rows"]
    for report in (clean, leaky):
        report.pop("inputs")
        report.pop("generated_at")
    assert leaky == clean


# --- b. zero leakage at predict time -----------------------------------------------------


def _removed(cutoff) -> LiveFeedHistory:
    return _history([a for a in _all_labels() if a.observed_at <= cutoff])


def _perturbed(cutoff, shift: float) -> LiveFeedHistory:
    rows = []
    for a in _all_labels():
        if a.observed_at > cutoff:
            # Change the delay, keep the observation after the cutoff.
            a = replace(a, realized_at=a.realized_at + timedelta(seconds=shift),
                        observed_at=a.observed_at + timedelta(seconds=abs(shift)))
        rows.append(a)
    return _history(rows)


def _added(visit, cutoff, specs) -> LiveFeedHistory:
    extra = [_obs(visit, seq, delay, cutoff + timedelta(seconds=after)) for seq, delay, after in specs]
    return _history(extra=extra)


@pytest.mark.parametrize("kind", ["removed", "added", "perturbed"])
def test_rows_observed_after_the_cutoff_never_change_a_prediction(kind):
    p = _fitted()
    full = _history()
    for v in _test_visits():
        cutoff = v.cutoff(LEAD_TIME_S)
        if kind == "removed":
            other = _removed(cutoff)
        elif kind == "added":
            specs = [(s, d, 1) for s in range(1, v.stop_sequence) for d in (-9999.0, 99_999.0)]
            specs += [(v.stop_sequence, 5000.0, 1), (v.stop_sequence + 1, -5000.0, 3600)]
            other = _added(v, cutoff, specs)
        else:
            other = _perturbed(cutoff, 7777.0)
        assert p.predict(v, other.as_of(cutoff)) == p.predict(v, full.as_of(cutoff)), v.key


@settings(max_examples=30, deadline=None)
@given(
    idx=st.integers(min_value=0, max_value=10_000),
    specs=st.lists(
        st.tuples(
            st.integers(min_value=1, max_value=4),
            st.floats(min_value=-50_000, max_value=50_000, allow_nan=False),
            st.integers(min_value=1, max_value=86_400),
        ),
        min_size=1,
        max_size=6,
    ),
    shift=st.floats(min_value=-20_000, max_value=20_000, allow_nan=False),
    drop=st.booleans(),
)
def test_post_cutoff_history_changes_are_invisible_property(idx, specs, shift, drop):
    p = _fitted()
    visits = _test_visits()
    v = visits[idx % len(visits)]
    cutoff = v.cutoff(LEAD_TIME_S)
    expected = p.predict(v, _history().as_of(cutoff))
    # Remove or perturb every post-cutoff label, then add fake post-cutoff observations.
    base = [a for a in _all_labels() if a.observed_at <= cutoff or not drop]
    rows = [
        a if a.observed_at <= cutoff
        else replace(a, realized_at=a.realized_at + timedelta(seconds=shift))
        for a in base
    ]
    extra = [_obs(v, seq, delay, cutoff + timedelta(seconds=after)) for seq, delay, after in specs]
    assert p.predict(v, _history(rows, extra).as_of(cutoff)) == expected


def test_rows_available_by_the_cutoff_do_reach_the_model():
    """Guards the tests above against vacuity: pre-cutoff trip delay must move some prediction."""
    p = _fitted()
    h = _history()
    shifted = _history([
        replace(a, realized_at=a.realized_at + timedelta(seconds=600)) if a.visit.stop_sequence == 1 else a
        for a in _all_labels()
    ])
    visits = _test_visits()
    assert _predict(p, visits, shifted) != _predict(p, visits, h)


# --- c. zero leakage at fit time ---------------------------------------------------------


def test_observations_after_the_last_training_cutoff_do_not_change_the_fit():
    train, test = _data()
    last_cutoff = max(a.visit.cutoff(LEAD_TIME_S) for a in train)
    predict_history = _history()
    visits = [a.visit for a in test]

    base_fit_history = _history(train)
    expected = _predict(GbtPredictor().fit(train, base_fit_history, LEAD_TIME_S), visits, predict_history)

    # Added: absurd observations on every training trip, observed after the last training cutoff.
    extra = [
        _obs(a.visit, s, 99_999.0, last_cutoff + timedelta(seconds=1))
        for a in train for s in (1, 2, 3)
    ]
    # Perturbed: the test-period labels (all observed after the last training cutoff) with new delays.
    perturbed = [replace(a, realized_at=a.realized_at + timedelta(seconds=4321)) for a in test]
    assert all(a.observed_at > last_cutoff for a in test)
    for fit_history in (
        _history(train, extra),
        _history(train + perturbed),
        _history(train + perturbed, extra),
    ):
        got = _predict(GbtPredictor().fit(train, fit_history, LEAD_TIME_S), visits, predict_history)
        assert got == expected


# --- d, e. view checks and unseen categories ---------------------------------------------


@pytest.mark.parametrize("offset_s", [1, -1, 3600])
def test_a_view_at_another_cutoff_raises(offset_s):
    p = _fitted()
    v = _test_visits()[0]
    with pytest.raises(ValueError, match="cutoff"):
        p.predict(v, _history().as_of(v.cutoff(LEAD_TIME_S) + timedelta(seconds=offset_s)))


@pytest.mark.parametrize(
    "change", [{"route_id": "NEW-ROUTE"}, {"stop_id": "NEW-STOP"}, {"route_id": "R?", "stop_id": "S?"}]
)
def test_unseen_route_or_stop_gives_a_finite_prediction(change):
    p = _fitted()
    h = _history()
    for v in _test_visits()[:6]:
        unseen = replace(v, **change)
        got = p.predict(unseen, h.as_of(unseen.cutoff(LEAD_TIME_S)))
        assert isinstance(got, float) and math.isfinite(got)


# --- f. determinism, state reset, fold-local encodings -----------------------------------


def test_two_fresh_predictors_agree_exactly():
    train, _test = _data()
    h = _history()
    a = _predict(GbtPredictor().fit(train, h, LEAD_TIME_S), _test_visits(), h)
    b = _predict(make_predictor().fit(train, h, LEAD_TIME_S), _test_visits(), h)
    assert a == b
    assert all(isinstance(x, float) and math.isfinite(x) for x in a)


def test_refitting_the_same_instance_resets_all_state():
    train, _test = _data()
    h = _history()
    fold_a = train[: len(train) // 2]
    # Fold B: other days, plus a route and stop that fold A never has.
    fold_b = train[len(train) // 2:] + [
        replace(a, visit=replace(a.visit, route_id="ONLY-B", stop_id="STOP-B")) for a in train[-6:]
    ]
    p = GbtPredictor()
    first = _predict(p.fit(fold_a, h, LEAD_TIME_S), _test_visits(), h)
    p.fit(fold_b, h, LEAD_TIME_S)
    assert "ONLY-B" in p.codes["route_id"] and "STOP-B" in p.codes["stop_id"]
    again = _predict(p.fit(fold_a, h, LEAD_TIME_S), _test_visits(), h)
    assert again == first
    assert p.n_train == len(fold_a)
    assert "ONLY-B" not in p.codes["route_id"] and "STOP-B" not in p.codes["stop_id"]
    assert p.codes["route_id"] == {r: i for i, r in enumerate(sorted({a.visit.route_id for a in fold_a}))}

    # A route seen only in the earlier fit is unknown now: same prediction as a never-seen route.
    v = _test_visits()[0]
    view = h.as_of(v.cutoff(LEAD_TIME_S))
    assert p.predict(replace(v, route_id="ONLY-B"), view) == p.predict(replace(v, route_id="NEVER"), view)


def test_fit_uses_the_lead_time_it_is_given():
    train, _test = _data()
    h = _history()
    p = GbtPredictor(num_boost_round=5).fit(train, h, 300)
    assert p.lead_time_s == 300
    v = _test_visits()[0]
    assert isinstance(p.predict(v, h.as_of(v.cutoff(300))), float)
    with pytest.raises(ValueError):
        p.predict(v, h.as_of(v.cutoff(LEAD_TIME_S)))


# --- g, h. empty fits, unfitted use, the loader ------------------------------------------


def test_empty_train_abstains_and_unfitted_predict_raises():
    v = _test_visits()[0]
    view = _history().as_of(v.cutoff(LEAD_TIME_S))
    with pytest.raises(RuntimeError, match="fit"):
        GbtPredictor().predict(v, view)
    p = GbtPredictor().fit([], _history(), LEAD_TIME_S)
    assert p.booster is None
    assert p.predict(v, view) is None
    # A later non-empty refit predicts again; a later empty refit abstains again.
    assert isinstance(p.fit(_data()[0], _history(), LEAD_TIME_S).predict(v, view), float)
    assert p.fit([], _history(), LEAD_TIME_S).predict(v, view) is None


def test_tiny_training_sets_still_fit():
    h = _history()
    v = _test_visits()[0]
    for n in (1, 2, 3):
        labels = [make_label(date(2026, 11, 26), "7", s, delay=10.0 * s) for s in range(1, n + 1)]
        got = GbtPredictor().fit(labels, h, LEAD_TIME_S).predict(v, h.as_of(v.cutoff(LEAD_TIME_S)))
        assert isinstance(got, float) and math.isfinite(got)


def test_load_predictor_returns_the_gbt_predictor():
    p = load_predictor("model.gbt:make_predictor")
    assert isinstance(p, Predictor) and isinstance(p, GbtPredictor)
    assert p.name == "gbt"
