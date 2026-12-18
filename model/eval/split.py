"""The frozen walk-forward split for Stage 5c (docs/plan.md §7).

The split lives in ``frozen_split.json`` and was frozen before any scoring. It must not be retuned
on test results. The January re-run moves only the test dates, through :func:`load_spec`'s
``overrides`` dict, so it goes through the same code path as the December run.

Folds
    The distinct service dates of ``label_source`` labels within
    ``[first_test_date, last_test_date]`` are grouped, in order, into blocks of ``fold_days``.
    A fold's test set is its eligible arrivals: ``source == label_source`` and
    ``realized_at > cutoff``, where ``cutoff = scheduled_at - lead_time_s``. ``fold_start`` is the
    earliest cutoff among them. The train set is labels with ``service_date`` before the fold's
    first date, ``source`` in ``train_sources`` and ``observed_at < fold_start``, so nothing
    a predictor is fitted on was known at or after any cutoff it is scored at. Predictors get
    ``history.before(fold_start)`` for fitting.

    A fold is skipped, with the reason, when it has no eligible test arrivals or its train set
    covers fewer than ``min_train_days`` distinct service dates.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from model.contracts import GRT_MAX_STALENESS_S, LABEL_SOURCE, LEAD_TIME_S, HeldOutArrival

DEFAULT_SPEC_PATH = Path(__file__).with_name("frozen_split.json")
HOLIDAY_PERIOD = "holiday"


@dataclass(frozen=True)
class WalkForwardSpec:
    lead_time_s: int
    grt_max_staleness_s: int
    label_source: str
    train_sources: tuple[str, ...]
    first_test_date: date
    last_test_date: date
    fold_days: int
    min_train_days: int
    frozen_on: date
    periods: tuple[tuple[str, date, date], ...]  # (name, first, last), inclusive
    note: str

    def __post_init__(self) -> None:
        if self.lead_time_s != LEAD_TIME_S:
            raise ValueError(
                f"lead_time_s {self.lead_time_s} differs from the frozen LEAD_TIME_S {LEAD_TIME_S}"
            )
        if self.grt_max_staleness_s < 0:
            raise ValueError("grt_max_staleness_s must be >= 0")
        if not self.train_sources:
            raise ValueError("train_sources must not be empty")
        if self.first_test_date > self.last_test_date:
            raise ValueError("first_test_date is after last_test_date")
        if self.fold_days < 1:
            raise ValueError("fold_days must be >= 1")
        if self.min_train_days < 1:
            raise ValueError("min_train_days must be >= 1")
        names = [p[0] for p in self.periods]
        if len(set(names)) != len(names):
            raise ValueError(f"duplicate period names: {names}")
        for name, first, last in self.periods:
            if first > last:
                raise ValueError(f"period {name}: first date is after last date")

    def to_dict(self) -> dict[str, Any]:
        """JSON-serializable form, the same shape :func:`spec_from_dict` reads."""
        return {
            "note": self.note,
            "frozen_on": self.frozen_on.isoformat(),
            "lead_time_s": self.lead_time_s,
            "grt_max_staleness_s": self.grt_max_staleness_s,
            "label_source": self.label_source,
            "train_sources": list(self.train_sources),
            "first_test_date": self.first_test_date.isoformat(),
            "last_test_date": self.last_test_date.isoformat(),
            "fold_days": self.fold_days,
            "min_train_days": self.min_train_days,
            "periods": {n: [f.isoformat(), last.isoformat()] for n, f, last in self.periods},
        }


def _date(value: Any, name: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as e:
        raise ValueError(f"{name}: not a YYYY-MM-DD date: {value!r}") from e


def spec_from_dict(d: Mapping[str, Any]) -> WalkForwardSpec:
    required = {
        "lead_time_s", "first_test_date", "last_test_date", "fold_days", "min_train_days",
        "frozen_on", "periods", "note",
    }
    missing = required - set(d)
    if missing:
        raise ValueError(f"split spec is missing {sorted(missing)}")
    periods = d["periods"]
    if not isinstance(periods, Mapping):
        raise ValueError("periods must map a name to [first, last]")
    return WalkForwardSpec(
        lead_time_s=int(d["lead_time_s"]),
        grt_max_staleness_s=int(d.get("grt_max_staleness_s", GRT_MAX_STALENESS_S)),
        label_source=str(d.get("label_source", LABEL_SOURCE)),
        train_sources=tuple(str(s) for s in d.get("train_sources", [LABEL_SOURCE])),
        first_test_date=_date(d["first_test_date"], "first_test_date"),
        last_test_date=_date(d["last_test_date"], "last_test_date"),
        fold_days=int(d["fold_days"]),
        min_train_days=int(d["min_train_days"]),
        frozen_on=_date(d["frozen_on"], "frozen_on"),
        periods=tuple(
            (str(n), _date(r[0], f"periods.{n}"), _date(r[1], f"periods.{n}")) for n, r in periods.items()
        ),
        note=str(d["note"]),
    )


def load_spec(
    path: Path | str = DEFAULT_SPEC_PATH, overrides: Mapping[str, Any] | None = None
) -> WalkForwardSpec:
    """Read the spec JSON, apply ``overrides`` (top-level keys replace), and validate it."""
    d = json.loads(Path(path).read_text())
    if overrides:
        d = {**d, **overrides}
    return spec_from_dict(d)


def period_of(day: date, spec: WalkForwardSpec) -> str | None:
    """Name of the first period containing ``day``, or None."""
    for name, first, last in spec.periods:
        if first <= day <= last:
            return name
    return None


def fold_dates(arrivals: Sequence[HeldOutArrival], spec: WalkForwardSpec) -> list[tuple[date, ...]]:
    """Distinct label service dates in the test range, in consecutive blocks of ``fold_days``."""
    days = sorted(
        {
            a.service_date
            for a in arrivals
            if a.source == spec.label_source and spec.first_test_date <= a.service_date <= spec.last_test_date
        }
    )
    return [tuple(days[i : i + spec.fold_days]) for i in range(0, len(days), spec.fold_days)]


@dataclass
class FoldPlan:
    """One fold's test and train sets, before any predictor runs."""

    dates: tuple[date, ...]
    eligible: list[HeldOutArrival] = field(default_factory=list)
    exclusions: dict[str, int] = field(default_factory=dict)
    fold_start: datetime | None = None
    train: list[HeldOutArrival] = field(default_factory=list)
    train_days: tuple[date, ...] = ()
    skip_reason: str | None = None


def plan_fold(arrivals: Sequence[HeldOutArrival], dates: tuple[date, ...], spec: WalkForwardSpec) -> FoldPlan:
    plan = FoldPlan(dates=dates)
    in_fold = set(dates)
    excl: Counter[str] = Counter({"wrong_source": 0, "realized_by_cutoff": 0})
    for a in arrivals:
        if a.service_date not in in_fold:
            continue
        if a.source != spec.label_source:
            excl["wrong_source"] += 1
        elif a.realized_at <= a.visit.cutoff(spec.lead_time_s):
            excl["realized_by_cutoff"] += 1
        else:
            plan.eligible.append(a)
    plan.exclusions = dict(excl)
    if not plan.eligible:
        plan.skip_reason = "no eligible test arrivals"
        return plan
    plan.fold_start = min(a.visit.cutoff(spec.lead_time_s) for a in plan.eligible)
    first = dates[0]
    plan.train = [
        a
        for a in arrivals
        if a.service_date < first and a.source in spec.train_sources and a.observed_at < plan.fold_start
    ]
    plan.train_days = tuple(sorted({a.service_date for a in plan.train}))
    if len(plan.train_days) < spec.min_train_days:
        plan.skip_reason = (
            f"train covers {len(plan.train_days)} service days, "
            f"fewer than min_train_days={spec.min_train_days}"
        )
    return plan


def plan_folds(arrivals: Sequence[HeldOutArrival], spec: WalkForwardSpec) -> list[FoldPlan]:
    return [plan_fold(arrivals, dates, spec) for dates in fold_dates(arrivals, spec)]


__all__ = [
    "DEFAULT_SPEC_PATH",
    "HOLIDAY_PERIOD",
    "FoldPlan",
    "WalkForwardSpec",
    "fold_dates",
    "load_spec",
    "period_of",
    "plan_fold",
    "plan_folds",
    "spec_from_dict",
]
