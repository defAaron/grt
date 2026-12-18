"""Matched lead-time scoring: the Stage 5c walk-forward harness (docs/plan.md §7).

For every fold of the frozen split (:mod:`model.eval.split`) each predictor is fitted afresh on
the fold's train labels and ``history.before(fold_start)``, then asked to predict every eligible
test visit through ``predict(visit, history.as_of(cutoff))``. It sees the schedule and the
cutoff-gated live feed only, never the label.

Headline metrics are computed on the **matched set**: eligible arrivals that every headline
predictor predicted. All predictors passed in are headline except :class:`ScheduleReference`,
which is scored on the matched set without shaping it. Every predictor's headline metrics come
from the identical list of visits, and the report carries a fingerprint of that list per slice.
Each predictor's metrics on its own covered set are reported separately under ``own_coverage``.

The report is PRELIMINARY. It holds only numbers the harness computed from its inputs.
"""

from __future__ import annotations

import hashlib
import math
import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from model.baseline import metrics
from model.contracts import ION_ROUTE, HeldOutArrival, LiveFeedHistory, Predictor, is_uw_station
from model.eval.predictors import GrtPredictor, ScheduleReference
from model.eval.split import HOLIDAY_PERIOD, WalkForwardSpec, period_of, plan_folds

GRT_NAME = "grt"


@dataclass(frozen=True)
class _Scored:
    arrival: HeldOutArrival
    fold: int
    preds: dict[str, float | None]


def _as_prediction(name: str, value: object) -> float | None:
    """None or a non-finite number is an abstention."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"predictor {name!r} returned a bool")
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as e:
        raise ValueError(f"predictor {name!r} returned a non-number: {value!r}") from e
    return x if math.isfinite(x) else None


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _fingerprint(keys: Sequence[tuple]) -> str:
    h = hashlib.sha256()
    for k in keys:
        h.update(repr(k).encode())
        h.update(b"\n")
    return h.hexdigest()[:16]


def _span(days: Sequence[date]) -> dict:
    days = sorted(set(days))
    return {
        "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None,
        "service_days": len(days),
    }


def _slices(spec: WalkForwardSpec, uw: set[str]) -> dict[str, Callable[[HeldOutArrival], bool]]:
    def uw_stop(a: HeldOutArrival) -> bool:
        return is_uw_station(a.visit.stop_name)

    out: dict[str, Callable[[HeldOutArrival], bool]] = {
        "all": lambda a: True,
        "ion_301": lambda a: a.visit.route_id == ION_ROUTE,
        "uw_station": uw_stop,
        "ion_301_uw_station": lambda a: a.visit.route_id == ION_ROUTE and uw_stop(a),
        "uw_routes": lambda a: a.visit.route_id in uw,
    }
    for name, first, last in spec.periods:
        out[f"period:{name}"] = lambda a, f=first, la=last: f <= a.service_date <= la
    return out


def _score_slice(rows: list[_Scored], names: list[str], headline: list[str]) -> dict:
    eligible = len(rows)
    matched = [r for r in rows if all(r.preds[h] is not None for h in headline)]
    keys = [r.arrival.key for r in matched]
    actual = [r.arrival.delay_seconds for r in matched]

    used: dict[str, list[tuple]] = {}
    out_metrics: dict[str, dict] = {}
    raw_mae: dict[str, float | None] = {}
    for name in names:
        pairs = [(r.arrival.key, r.preds[name]) for r in matched]
        if any(p is None for _, p in pairs):
            raise ValueError(f"reference predictor {name!r} abstained on a matched arrival")
        used[name] = [k for k, _ in pairs]
        predicted = [float(p) for _, p in pairs]  # type: ignore[arg-type]
        out_metrics[name] = metrics(actual, predicted)
        raw_mae[name] = (
            statistics.fmean(abs(a - p) for a, p in zip(actual, predicted, strict=True)) if matched else None
        )
    identical = all(used[n] == keys for n in names) and all(out_metrics[n]["n"] == len(keys) for n in names)
    if not identical:  # pragma: no cover - guarded by construction above
        raise AssertionError("headline metrics were not computed on one matched set")

    result = {
        "eligible": eligible,
        "matched": len(matched),
        "coverage": _ratio(len(matched), eligible),
        "predictor_coverage": {
            n: {
                "predicted": (k := sum(r.preds[n] is not None for r in rows)),
                "coverage": _ratio(k, eligible),
            }
            for n in names
        },
        "matched_check": {
            "identical": identical,
            "n": len(keys),
            "predictors": list(names),
            "fingerprint": _fingerprint(keys),
        },
        "metrics": out_metrics,
    }
    if GRT_NAME in names:
        grt_mae = raw_mae[GRT_NAME]

        def change(mae: float | None) -> float | None:
            if not grt_mae or mae is None:
                return None
            return round((mae - grt_mae) / grt_mae * 100, 1)

        result["mae_change_vs_grt_pct"] = {n: change(raw_mae[n]) for n in names if n != GRT_NAME}
    return result


def _own_coverage(rows: list[_Scored], names: list[str]) -> dict[str, dict]:
    out = {}
    for name in names:
        covered = [r for r in rows if r.preds[name] is not None]
        out[name] = metrics(
            [r.arrival.delay_seconds for r in covered],
            [float(r.preds[name]) for r in covered],  # type: ignore[arg-type]
        )
    return out


def run_walkforward(
    arrivals: Sequence[HeldOutArrival],
    history: LiveFeedHistory,
    spec: WalkForwardSpec,
    predictors: Sequence[Predictor],
    uw_routes: set[str] | None = None,
) -> dict:
    """Score ``predictors`` fold by fold on the frozen split. Returns a JSON-serializable report."""
    if not predictors:
        raise ValueError("no predictors to score")
    names = [p.name for p in predictors]
    if len(set(names)) != len(names):
        raise ValueError(f"predictor names must be unique: {names}")
    for p in predictors:
        if isinstance(p, GrtPredictor) and p.max_staleness_s != spec.grt_max_staleness_s:
            raise ValueError(
                f"GrtPredictor staleness {p.max_staleness_s} differs from "
                f"the spec's grt_max_staleness_s {spec.grt_max_staleness_s}"
            )
    headline = [p.name for p in predictors if not isinstance(p, ScheduleReference)]
    references = [n for n in names if n not in headline]
    uw = set(uw_routes) if uw_routes is not None else {
        a.visit.route_id for a in arrivals if is_uw_station(a.visit.stop_name)
    }

    folds_out: list[dict] = []
    scored: list[_Scored] = []
    exclusions: Counter[str] = Counter()
    candidates = 0
    eligible_skipped = 0
    train_days_all: list[date] = []
    test_days_all: list[date] = []

    for i, plan in enumerate(plan_folds(arrivals, spec)):
        periods = sorted({period_of(d, spec) or "none" for d in plan.dates})
        exclusions.update(plan.exclusions)
        candidates += len(plan.eligible) + sum(plan.exclusions.values())
        fold = {
            "fold": i,
            "test_dates": [d.isoformat() for d in plan.dates],
            "period": periods[0] if len(periods) == 1 else "mixed",
            "periods": periods,
            "fold_start": plan.fold_start.isoformat() if plan.fold_start else None,
            "eligible": len(plan.eligible),
            "exclusions": dict(plan.exclusions),
            "train_first_date": plan.train_days[0].isoformat() if plan.train_days else None,
            "train_last_date": plan.train_days[-1].isoformat() if plan.train_days else None,
            "train_service_days": len(plan.train_days),
            "train_arrivals": len(plan.train),
            "skipped": plan.skip_reason,
        }
        folds_out.append(fold)
        if plan.skip_reason is not None:
            eligible_skipped += len(plan.eligible)
            continue
        assert plan.fold_start is not None
        fit_history = history.before(plan.fold_start)
        fitted = []
        for p in predictors:
            f = p.fit(plan.train, fit_history, spec.lead_time_s)
            fitted.append(p if f is None else f)

        fold_rows = []
        for a in plan.eligible:
            view = history.as_of(a.visit.cutoff(spec.lead_time_s))
            preds = {
                p.name: _as_prediction(p.name, f.predict(a.visit, view))
                for p, f in zip(predictors, fitted, strict=True)
            }
            fold_rows.append(_Scored(a, i, preds))
        scored.extend(fold_rows)
        train_days_all.extend(plan.train_days)
        test_days_all.extend(plan.dates)
        n_matched = sum(all(r.preds[h] is not None for h in headline) for r in fold_rows)
        fold["predictor_coverage"] = {
            n: {
                "predicted": (k := sum(r.preds[n] is not None for r in fold_rows)),
                "coverage": _ratio(k, len(fold_rows)),
            }
            for n in names
        }
        fold["matched"] = n_matched

    if test_days_all and all(period_of(d, spec) == HOLIDAY_PERIOD for d in test_days_all):
        raise ValueError(
            "every scored test date is a holiday-service day; holiday days must not be the only test data"
        )

    slice_defs = _slices(spec, uw)
    slices = {}
    own = {}
    for sname, keep in slice_defs.items():
        rows = [r for r in scored if keep(r.arrival)]
        slices[sname] = _score_slice(rows, names, headline)
        own[sname] = _own_coverage(rows, names)

    overall = slices["all"]
    return {
        "preliminary": True,
        "title": "Stage 5c walk-forward evaluation (PRELIMINARY)",
        "spec": spec.to_dict(),
        "lead_time_s": spec.lead_time_s,
        "grt_max_staleness_s": spec.grt_max_staleness_s,
        "label_source": spec.label_source,
        "predictors": names,
        "headline_predictors": headline,
        "reference_predictors": references,
        "uw_routes": sorted(uw),
        "priority_slice": "ion_301_uw_station",
        "folds": folds_out,
        "totals": {
            "folds": len(folds_out),
            "folds_scored": sum(f["skipped"] is None for f in folds_out),
            "folds_skipped": sum(f["skipped"] is not None for f in folds_out),
            "candidates": candidates,
            "exclusions": dict(exclusions),
            "eligible": overall["eligible"],
            "eligible_in_skipped_folds": eligible_skipped,
            "matched": overall["matched"],
            "coverage": overall["coverage"],
            "predictor_coverage": overall["predictor_coverage"],
            "test_dates": _span(test_days_all),
            "train_dates": _span(train_days_all),
        },
        "slices": slices,
        "own_coverage": own,
    }


__all__ = ["run_walkforward"]
