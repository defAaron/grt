"""Stage 5c frozen walk-forward split: spec loading, periods and fold construction (synthetic)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from model.contracts import LEAD_TIME_S, HeldOutArrival, ScheduledVisit
from model.eval.split import (
    DEFAULT_SPEC_PATH,
    fold_dates,
    load_spec,
    period_of,
    plan_fold,
    plan_folds,
    spec_from_dict,
)


def label(day: date, seq: int = 1, delay: int = 60, lag: int = 30, source: str = "stopped_at",
          hour: int = 15, trip: str | None = None) -> HeldOutArrival:
    sched = datetime(day.year, day.month, day.day, hour, 0, tzinfo=UTC) + timedelta(minutes=5 * seq)
    v = ScheduledVisit(1, trip or f"T{day:%m%d}", day, seq, "301", f"S{seq}", "Stop", sched)
    realized = sched + timedelta(seconds=delay)
    return HeldOutArrival(v, realized, realized + timedelta(seconds=lag), source)


def days(first: date, n: int) -> list[date]:
    return [first + timedelta(days=i) for i in range(n)]


def test_frozen_spec_values():
    spec = load_spec()
    assert spec.lead_time_s == LEAD_TIME_S == 600
    assert spec.grt_max_staleness_s == 300
    assert spec.label_source == "stopped_at"
    assert spec.train_sources == ("stopped_at",)
    assert (spec.first_test_date, spec.last_test_date) == (date(2026, 12, 3), date(2026, 12, 22))
    assert (spec.fold_days, spec.min_train_days) == (1, 5)
    assert spec.frozen_on == date(2026, 12, 18)
    assert [p[0] for p in spec.periods] == ["in_term_fall", "exams", "holiday", "in_term_winter"]
    assert "frozen" in spec.note.lower() and "retune" in spec.note.lower()
    assert spec.to_dict() == json.loads(DEFAULT_SPEC_PATH.read_text())
    assert spec_from_dict(spec.to_dict()) == spec


def test_lead_time_mismatch_raises():
    with pytest.raises(ValueError, match="LEAD_TIME_S"):
        load_spec(overrides={"lead_time_s": 300})


@pytest.mark.parametrize(
    "day, name",
    [
        (date(2026, 11, 25), "in_term_fall"),
        (date(2026, 12, 8), "in_term_fall"),
        (date(2026, 12, 9), "exams"),
        (date(2026, 12, 23), "exams"),
        (date(2026, 12, 24), "holiday"),
        (date(2027, 1, 10), "holiday"),
        (date(2027, 1, 11), "in_term_winter"),
        (date(2027, 4, 30), "in_term_winter"),
        (date(2026, 11, 24), None),
    ],
)
def test_period_of(day, name):
    assert period_of(day, load_spec()) == name


def test_january_rerun_override_uses_same_path():
    spec = load_spec(overrides={"first_test_date": "2027-01-11", "last_test_date": "2027-01-29"})
    assert spec.first_test_date == date(2027, 1, 11)
    assert spec.lead_time_s == LEAD_TIME_S
    with pytest.raises(ValueError, match="after"):
        load_spec(overrides={"first_test_date": "2027-01-30", "last_test_date": "2027-01-29"})


def test_fold_dates_are_distinct_label_dates_in_range_grouped_by_fold_days():
    spec = load_spec(overrides={"fold_days": 2})
    labels = [label(d) for d in days(date(2026, 11, 30), 10)]  # 30 Nov .. 9 Dec
    labels += [label(date(2026, 12, 4), seq=2)]  # duplicate date
    labels += [label(date(2026, 12, 20), source="stable_dropoff")]  # not a label_source date
    labels += [label(date(2026, 12, 23))]  # after last_test_date
    assert fold_dates(labels, spec) == [
        (date(2026, 12, 3), date(2026, 12, 4)),
        (date(2026, 12, 5), date(2026, 12, 6)),
        (date(2026, 12, 7), date(2026, 12, 8)),
        (date(2026, 12, 9),),
    ]


def test_min_train_days_skip():
    spec = load_spec()
    labels = [label(d) for d in days(date(2026, 11, 30), 8)]  # 30 Nov .. 7 Dec
    plans = plan_folds(labels, spec)
    assert [p.dates[0] for p in plans] == days(date(2026, 12, 3), 5)
    by_date = {p.dates[0]: p for p in plans}
    for d in days(date(2026, 12, 3), 2):  # 3 and 4 train days
        assert by_date[d].skip_reason is not None and "min_train_days=5" in by_date[d].skip_reason
    assert by_date[date(2026, 12, 5)].skip_reason is None
    assert len(by_date[date(2026, 12, 5)].train_days) == 5


def test_fold_start_and_train_bounds():
    spec = load_spec()
    test_day = date(2026, 12, 3)
    train = [label(d) for d in days(date(2026, 11, 26), 7)]
    late = label(date(2026, 12, 2), seq=3, trip="LATE")
    late = HeldOutArrival(late.visit, late.realized_at, datetime(2026, 12, 3, 16, tzinfo=UTC), late.source)
    dropoff = label(date(2026, 12, 1), seq=4, source="stable_dropoff")
    test = [label(test_day, seq=1), label(test_day, seq=2)]
    plan = plan_fold(train + [late, dropoff] + test, (test_day,), spec)
    assert plan.skip_reason is None
    assert plan.fold_start == test[0].visit.cutoff(LEAD_TIME_S)
    assert late not in plan.train and dropoff not in plan.train
    assert all(a.service_date < test_day for a in plan.train)
    assert all(a.observed_at < plan.fold_start for a in plan.train)
    assert set(plan.train) == set(train)


def test_fold_with_no_eligible_arrivals_is_skipped():
    spec = load_spec()
    train = [label(d) for d in days(date(2026, 11, 26), 7)]
    early = label(date(2026, 12, 3), delay=-LEAD_TIME_S)  # realized exactly at the cutoff
    plan = plan_fold(train + [early], (date(2026, 12, 3),), spec)
    assert plan.skip_reason == "no eligible test arrivals"
    assert plan.exclusions == {"wrong_source": 0, "realized_by_cutoff": 1}
