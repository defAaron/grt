"""Stage 5c harness: leakage guards, matched-set scoring, slices and the predictor hook (synthetic)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

import pytest

from model.contracts import (
    LEAD_TIME_S,
    CutoffView,
    GrtPrediction,
    HeldOutArrival,
    LiveFeedHistory,
    Predictor,
    ScheduledVisit,
)
from model.eval.harness import _fingerprint, run_walkforward
from model.eval.predictors import (
    BaselinePredictor,
    GrtPredictor,
    ScheduleReference,
    load_predictor,
)
from model.eval.split import load_spec

# --- synthetic data ---------------------------------------------------------------------

UW = "University of Waterloo Station"
# (route_id, stop_id, stop_name) per stop_sequence of each synthetic trip.
ROUTES = {
    "301": [("301", "A", "Conestoga Station"), ("301", "UW1", UW + " - Northbound"), ("301", "B", "Laurier")],
    "201": [("201", "C", "Fischer-Hallman"), ("201", "UW2", UW), ("201", "D", "Columbia")],
    "7": [("7", "E", "King / Weber"), ("7", "F", "Uptown"), ("7", "G", "Mall")],
}


def make_label(
    day: date, route: str, seq: int, delay: float, *, lag: float = 30, source: str = "stopped_at",
    hour: int = 15, trip: str | None = None,
) -> HeldOutArrival:
    route_id, stop_id, name = ROUTES[route][seq - 1]
    sched = datetime(day.year, day.month, day.day, hour, 0, tzinfo=UTC) + timedelta(minutes=10 * seq)
    visit = ScheduledVisit(1, trip or f"{route}-{day:%m%d}-{hour}", day, seq, route_id, stop_id, name, sched)
    realized = sched + timedelta(seconds=delay)
    return HeldOutArrival(visit, realized, realized + timedelta(seconds=lag), source)


def grt_at(a: HeldOutArrival, age_before_cutoff: float, delay: float) -> GrtPrediction:
    v = a.visit
    header = v.cutoff(LEAD_TIME_S) - timedelta(seconds=age_before_cutoff)
    return GrtPrediction(
        v.version_id, v.trip_id, v.service_date, v.stop_sequence, header,
        v.scheduled_at + timedelta(seconds=delay), delay,
    )


def build_dataset(first: date = date(2026, 11, 26), n_days: int = 10):
    """Labels on every route and stop, plus a fresh GRT prediction for every visit except seq 3."""
    labels, grt = [], []
    for i in range(n_days):
        day = first + timedelta(days=i)
        for route in ROUTES:
            for seq in (1, 2, 3):
                a = make_label(day, route, seq, delay=30 * seq + (i % 3) * 20)
                labels.append(a)
                if seq != 3:
                    grt.append(grt_at(a, 60, delay=25 * seq))
    return labels, grt


def history_of(labels: Sequence[HeldOutArrival], grt: Sequence[GrtPrediction] = ()) -> LiveFeedHistory:
    return LiveFeedHistory([a.as_observation() for a in labels], grt)


# --- predictors used by the tests -------------------------------------------------------


class Spy:
    """Records what fit and predict receive; abstains on stop_sequences in ``abstain_seqs``."""

    def __init__(self, name: str = "spy", abstain_seqs: frozenset[int] = frozenset()) -> None:
        self.name = name
        self.abstain_seqs = abstain_seqs
        self.fits: list[tuple[list[HeldOutArrival], LiveFeedHistory, int]] = []
        self.predict_args: list[tuple[object, object]] = []

    def fit(self, train: Sequence[HeldOutArrival], history: LiveFeedHistory, lead_time_s: int) -> Spy:
        self.fits.append((list(train), history, lead_time_s))
        return self

    def predict(self, visit: ScheduledVisit, view: CutoffView) -> float | None:
        self.predict_args.append((visit, view))
        if visit.stop_sequence in self.abstain_seqs:
            return None
        return 0.0


class Partial:
    """A third headline predictor that abstains on stop_sequence 1 and predicts 10 s otherwise."""

    name = "x"

    def fit(self, train, history, lead_time_s):
        return self

    def predict(self, visit, view):
        return None if visit.stop_sequence == 1 else 10.0


def make_x() -> Partial:
    return Partial()


def make_not_a_predictor() -> object:
    return object()


def headline(*extra: Predictor) -> list[Predictor]:
    return [BaselinePredictor(), GrtPredictor(), *extra, ScheduleReference()]


# --- leakage guards ---------------------------------------------------------------------


def test_fit_sees_only_labels_and_history_before_fold_start():
    labels, grt = build_dataset()
    # A 2 Dec label the pipeline only decided late on 3 Dec: after that fold's start.
    late = make_label(date(2026, 12, 2), "7", 1, delay=0, lag=86_400, hour=18, trip="LATE")
    labels.append(late)
    spec = load_spec()
    spy = Spy()
    report = run_walkforward(labels, history_of(labels, grt), spec, [spy])

    scored = [f for f in report["folds"] if f["skipped"] is None]
    assert len(spy.fits) == len(scored) == 3
    for (train, hist, lead), fold in zip(spy.fits, scored, strict=True):
        fold_day = date.fromisoformat(fold["test_dates"][0])
        fold_start = datetime.fromisoformat(fold["fold_start"])
        eligible = [a for a in labels if a.service_date == fold_day]
        cutoffs = [a.visit.cutoff(LEAD_TIME_S) for a in eligible]
        assert lead == LEAD_TIME_S
        assert max(a.service_date for a in train) < fold_day
        assert max(a.observed_at for a in train) < min(cutoffs)
        assert all(a.source == "stopped_at" for a in train)
        assert len(train) == fold["train_arrivals"]
        # history handed to fit holds nothing available at or after fold_start
        assert all(o.available_at < fold_start for o in hist.all_observations())
        assert all(g.available_at < fold_start for g in hist.all_grt_predictions())
        assert hist.all_observations() and hist.all_grt_predictions()
    assert late not in spy.fits[0][0]  # 3 Dec fold
    assert late in spy.fits[1][0]  # by 4 Dec it is known


def test_predict_gets_only_a_scheduled_visit_and_its_cutoff_view():
    labels, grt = build_dataset()
    spy = Spy()
    run_walkforward(labels, history_of(labels, grt), load_spec(), [spy])
    assert spy.predict_args
    for visit, view in spy.predict_args:
        assert type(visit) is ScheduledVisit
        assert not isinstance(visit, HeldOutArrival)
        assert isinstance(view, CutoffView)
        assert view.cutoff == visit.cutoff(LEAD_TIME_S)
        assert all(o.available_at <= view.cutoff for o in view.trip_observations(visit.trip_key))


def test_grt_prediction_after_cutoff_ignored_and_stale_one_abstains():
    a = make_label(date(2026, 12, 3), "301", 2, delay=90)
    cutoff = a.visit.cutoff(LEAD_TIME_S)
    p = GrtPredictor()

    after = grt_at(a, -1, delay=999)  # header 1 s after the cutoff
    assert p.predict(a.visit, history_of([], [after]).as_of(cutoff)) is None
    edge = grt_at(a, 300, delay=40)
    assert p.predict(a.visit, history_of([], [edge, after]).as_of(cutoff)) == 40
    stale = grt_at(a, 301, delay=40)
    assert p.predict(a.visit, history_of([], [stale, after]).as_of(cutoff)) is None


def test_grt_after_cutoff_is_never_scored_in_harness():
    labels, grt = build_dataset()
    leaky = [grt_at(a, -5, delay=a.delay_seconds) for a in labels if a.visit.stop_sequence == 3]
    report = run_walkforward(labels, history_of(labels, grt + leaky), load_spec(), headline())
    total = report["totals"]
    assert total["predictor_coverage"]["grt"]["predicted"] == total["eligible"] * 2 // 3


def test_grt_staleness_must_match_spec():
    labels, grt = build_dataset()
    with pytest.raises(ValueError, match="staleness"):
        run_walkforward(labels, history_of(labels, grt), load_spec(), [GrtPredictor(600)])


# --- test-set eligibility ---------------------------------------------------------------


def test_realized_by_cutoff_and_non_stopped_at_labels_are_excluded_from_test():
    labels, grt = build_dataset()
    day = date(2026, 12, 3)
    early = make_label(day, "7", 1, delay=-LEAD_TIME_S, hour=20, trip="EARLY")  # realized at the cutoff
    dropoff = make_label(day, "7", 2, delay=0, hour=21, trip="DROP", source="stable_dropoff")
    train_dropoff = make_label(
        date(2026, 11, 30), "7", 2, delay=0, hour=21, trip="DROP0", source="stable_dropoff"
    )
    labels += [early, dropoff, train_dropoff]
    spy = Spy()
    report = run_walkforward(labels, history_of(labels, grt), load_spec(), [spy])
    fold = report["folds"][0]
    assert fold["test_dates"] == ["2026-12-03"]
    assert fold["exclusions"] == {"wrong_source": 1, "realized_by_cutoff": 1}
    assert fold["eligible"] == 9
    predicted = {v.trip_id for v, _ in spy.predict_args}
    assert "EARLY" not in predicted and "DROP" not in predicted
    assert all(train_dropoff not in train for train, _, _ in spy.fits)
    assert report["totals"]["exclusions"] == {"wrong_source": 1, "realized_by_cutoff": 1}


# --- matched-set scoring ----------------------------------------------------------------


def test_matched_set_is_identical_across_predictors_and_shrinks_with_a_third():
    labels, grt = build_dataset()
    hist = history_of(labels, grt)
    two = run_walkforward(labels, hist, load_spec(), headline())
    third = load_predictor("tests.model.test_eval_harness:make_x")
    three = run_walkforward(labels, hist, load_spec(), headline(third))

    eligible = two["totals"]["eligible"]
    assert eligible == 27
    assert two["totals"]["matched"] == 18  # GRT abstains on seq 3
    assert three["totals"]["matched"] == 9  # x also abstains on seq 1
    assert three["totals"]["coverage"] == round(9 / 27, 4)
    assert three["totals"]["predictor_coverage"]["x"] == {"predicted": 18, "coverage": round(18 / 27, 4)}
    assert three["headline_predictors"] == ["baseline", "grt", "x"]
    assert three["reference_predictors"] == ["schedule"]

    cases = ((two, ["baseline", "grt", "schedule"]), (three, ["baseline", "grt", "x", "schedule"]))
    for report, names in cases:
        for sname, s in report["slices"].items():
            check = s["matched_check"]
            assert check["identical"] is True and check["predictors"] == names
            assert {m["n"] for m in s["metrics"].values()} <= {s["matched"], 0}, sname
            assert all(s["metrics"][n].get("n", 0) == s["matched"] for n in names)
    # the matched keys themselves: only seq 2 survives with the third predictor
    keys = [
        (a.visit.version_id, a.visit.trip_id, a.visit.service_date, a.visit.stop_sequence)
        for a in labels
        if a.service_date >= date(2026, 12, 3) and a.visit.stop_sequence == 2
    ]
    assert three["slices"]["all"]["matched_check"]["fingerprint"] == _fingerprint(keys)
    # own coverage is reported separately and is not restricted to the matched set
    assert three["own_coverage"]["all"]["baseline"]["n"] == eligible
    assert three["own_coverage"]["all"]["x"]["n"] == 18


def test_schedule_reference_does_not_shape_the_matched_set():
    labels, grt = build_dataset()
    report = run_walkforward(labels, history_of(labels, grt), load_spec(), headline())
    assert "schedule" not in report["headline_predictors"]
    assert report["slices"]["all"]["metrics"]["schedule"]["n"] == report["totals"]["matched"]


def test_hand_computed_mae():
    spec = load_spec(overrides={"first_test_date": "2026-12-03", "last_test_date": "2026-12-03"})
    train = [make_label(date(2026, 11, 28) + timedelta(days=i), "301", 2, delay=60) for i in range(5)]
    t1 = make_label(date(2026, 12, 3), "301", 2, delay=120, trip="P")
    t2 = make_label(date(2026, 12, 3), "301", 2, delay=0, trip="Q")
    labels = train + [t1, t2]
    grt = [grt_at(t1, 10, delay=100), grt_at(t2, 10, delay=30)]
    report = run_walkforward(labels, history_of(labels, grt), spec, headline())

    s = report["slices"]["all"]
    assert s["matched"] == 2
    base, g, sched = s["metrics"]["baseline"], s["metrics"]["grt"], s["metrics"]["schedule"]
    # baseline predicts the train mean 60: errors 60 and 60
    assert (base["mae_s"], base["median_ae_s"], base["mean_error_s"]) == (60.0, 60.0, 0.0)
    # grt: residuals 120-100=20 and 0-30=-30
    assert (g["mae_s"], g["median_ae_s"], g["mean_error_s"]) == (25.0, 25.0, -5.0)
    # schedule predicts 0: residuals 120 and 0
    assert (sched["mae_s"], sched["mean_error_s"]) == (60.0, 60.0)
    assert s["mae_change_vs_grt_pct"] == {"baseline": 140.0, "schedule": 140.0}
    assert report["totals"]["train_dates"] == {"first": "2026-11-28", "last": "2026-12-02", "service_days": 5}
    assert report["totals"]["test_dates"] == {"first": "2026-12-03", "last": "2026-12-03", "service_days": 1}


# --- slices and report shape ------------------------------------------------------------


def test_ion_301_uw_station_slice_and_uw_routes():
    labels, grt = build_dataset()
    report = run_walkforward(labels, history_of(labels, grt), load_spec(), headline())
    assert report["priority_slice"] == "ion_301_uw_station"
    assert report["uw_routes"] == ["201", "301"]
    sl = report["slices"]
    assert sl["ion_301_uw_station"]["eligible"] == 3
    assert sl["ion_301_uw_station"]["matched"] == 3
    assert sl["ion_301_uw_station"]["metrics"]["baseline"]["n"] == 3
    assert sl["uw_station"]["eligible"] == 6
    assert sl["ion_301"]["eligible"] == 9
    assert sl["uw_routes"]["eligible"] == 18
    assert sl["period:in_term_fall"]["eligible"] == 27
    assert sl["period:exams"]["eligible"] == 0
    assert set(sl) >= {"all", "period:holiday", "period:in_term_winter"}

    override = run_walkforward(labels, history_of(labels, grt), load_spec(), headline(), uw_routes={"7"})
    assert override["uw_routes"] == ["7"]
    assert override["slices"]["uw_routes"]["eligible"] == 9


def test_report_is_json_serializable_and_preliminary():
    labels, grt = build_dataset()
    report = run_walkforward(labels, history_of(labels, grt), load_spec(), headline())
    again = json.loads(json.dumps(report))
    assert again["preliminary"] is True
    assert again["lead_time_s"] == LEAD_TIME_S
    assert again["spec"]["first_test_date"] == "2026-12-03"
    assert again["predictors"] == ["baseline", "grt", "schedule"]
    fold = again["folds"][0]
    assert {"test_dates", "period", "train_first_date", "train_last_date", "train_service_days",
            "train_arrivals", "eligible", "exclusions", "predictor_coverage", "matched"} <= set(fold)


def test_skipped_folds_report_the_reason():
    labels, grt = build_dataset(first=date(2026, 11, 30), n_days=8)  # 30 Nov .. 7 Dec
    report = run_walkforward(labels, history_of(labels, grt), load_spec(), headline())
    skipped = [f for f in report["folds"] if f["skipped"]]
    assert [f["test_dates"] for f in skipped] == [["2026-12-03"], ["2026-12-04"]]
    assert all("min_train_days" in f["skipped"] for f in skipped)
    assert report["totals"]["folds_skipped"] == 2
    assert report["totals"]["eligible_in_skipped_folds"] == 18


def test_holiday_days_cannot_be_the_only_test_data():
    labels, grt = build_dataset(first=date(2026, 12, 16), n_days=12)  # 16 .. 27 Dec
    spec = load_spec(overrides={"first_test_date": "2026-12-24", "last_test_date": "2026-12-31"})
    with pytest.raises(ValueError, match="holiday"):
        run_walkforward(labels, history_of(labels, grt), spec, headline())


def test_non_finite_prediction_is_an_abstention():
    class NaN(Spy):
        def predict(self, visit, view):
            return float("nan") if visit.stop_sequence == 2 else 1.0

    labels, grt = build_dataset()
    report = run_walkforward(labels, history_of(labels, grt), load_spec(), [NaN("nan")])
    assert report["totals"]["predictor_coverage"]["nan"]["predicted"] == 18


def test_duplicate_predictor_names_rejected():
    labels, grt = build_dataset()
    with pytest.raises(ValueError, match="unique"):
        run_walkforward(labels, history_of(labels, grt), load_spec(), [Spy("a"), Spy("a")])


# --- pluggable predictor hook -----------------------------------------------------------


def test_load_predictor_round_trip():
    p = load_predictor("tests.model.test_eval_harness:make_x")
    assert isinstance(p, Partial) and isinstance(p, Predictor) and p.name == "x"


@pytest.mark.parametrize(
    "target, match",
    [
        ("no_colon", "pkg.module:factory"),
        ("tests.model.no_such_module:make", "cannot import"),
        ("tests.model.test_eval_harness:missing", "not a callable"),
        ("tests.model.test_eval_harness:make_not_a_predictor", "does not implement Predictor"),
    ],
)
def test_load_predictor_errors(target, match):
    with pytest.raises(ValueError, match=match):
        load_predictor(target)
