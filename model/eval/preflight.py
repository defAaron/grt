"""Read-only preflight for the Stage 5c walk-forward run.

    uv run grt-eval --preflight --labels data/eval/labels.csv --grt data/eval/grt.csv

Checks quickly whether the two CSV exports can support the frozen split before the expensive
scored run. It plans every fold exactly as the harness does (:func:`model.eval.split.plan_fold`),
counts eligible test arrivals per slice and how many GRT rows share a key with them, and prints
a plain-text report. It fits no predictor, builds no live-feed history and writes no file.

Exit codes (see :func:`exit_code`): 0 when at least one frozen test fold is scoreable, 1 when
none is or ``labels.csv`` holds no ``label_source`` rows.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from model.contracts import ION_ROUTE, GrtPrediction, HeldOutArrival, is_uw_station
from model.eval.harness import _slices
from model.eval.split import HOLIDAY_PERIOD, WalkForwardSpec, fold_dates, period_of, plan_fold

CORE_SLICES = ("all", "ion_301", "uw_station", "ion_301_uw_station", "uw_routes")


def _span(days: set[date]) -> dict[str, Any]:
    ordered = sorted(days)
    return {
        "first": ordered[0].isoformat() if ordered else None,
        "last": ordered[-1].isoformat() if ordered else None,
        "service_days": len(ordered),
    }


def _calendar(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def _period_label(days: Sequence[date], spec: WalkForwardSpec) -> str:
    names = sorted({period_of(d, spec) or "none" for d in days})
    return names[0] if len(names) == 1 else "mixed"


def preflight(
    labels: Sequence[HeldOutArrival],
    grt: Sequence[GrtPrediction],
    spec: WalkForwardSpec,
    uw_routes: set[str] | None = None,
    *,
    spec_path: str | Path | None = None,
) -> dict[str, Any]:
    """Summarise whether ``labels`` and ``grt`` can support ``spec``. JSON-serializable, no side effects."""
    src = spec.label_source
    uw = set(uw_routes) if uw_routes is not None else {
        a.visit.route_id for a in labels if is_uw_station(a.visit.stop_name)
    }
    slice_defs = _slices(spec, uw)

    # --- labels ---------------------------------------------------------------------------
    sources: Counter[str] = Counter()
    days_all: set[date] = set()
    days_src: set[date] = set()
    ion_uw_total = ion_uw_src = 0
    for a in labels:
        sources[a.source] += 1
        days_all.add(a.service_date)
        if a.source == src:
            days_src.add(a.service_date)
        if a.visit.route_id == ION_ROUTE and is_uw_station(a.visit.stop_name):
            ion_uw_total += 1
            ion_uw_src += a.source == src
    label_src_rows = sources.get(src, 0)

    # --- folds (one plan at a time so train lists are not all held at once) ----------------
    folds: list[dict[str, Any]] = []
    eligible_keys: set[tuple] = set()
    slice_counts: dict[str, int] = dict.fromkeys(slice_defs, 0)
    scoreable_days: list[date] = []
    for dates in fold_dates(labels, spec):
        plan = plan_fold(labels, dates, spec)
        folds.append({
            "test_dates": [d.isoformat() for d in dates],
            "period": _period_label(dates, spec),
            "eligible": len(plan.eligible),
            "train_service_days": len(plan.train_days),
            "skipped": plan.skip_reason,
        })
        if plan.skip_reason is None:
            scoreable_days.extend(dates)
            for a in plan.eligible:
                eligible_keys.add(a.key)
                for name, keep in slice_defs.items():
                    if keep(a):
                        slice_counts[name] += 1
    calendar = _calendar(spec.first_test_date, spec.last_test_date)
    no_labels = [d for d in calendar if d not in days_src]
    for d in no_labels:
        folds.append({
            "test_dates": [d.isoformat()],
            "period": period_of(d, spec) or "none",
            "eligible": 0,
            "train_service_days": None,
            "skipped": "no labels",
        })
    folds.sort(key=lambda f: f["test_dates"][0])
    scoreable = [f for f in folds if f["skipped"] is None]

    # --- GRT ------------------------------------------------------------------------------
    grt_days: set[date] = set()
    matched = 0
    for g in grt:
        grt_days.add(g.service_date)
        if (g.version_id, g.trip_id, g.service_date, g.stop_sequence) in eligible_keys:
            matched += 1

    # --- period coverage ------------------------------------------------------------------
    out_label_days = {d for d in days_all if period_of(d, spec) is None}
    out_grt_days = {d for d in grt_days if period_of(d, spec) is None}
    labels_outside = sum(1 for a in labels if a.service_date in out_label_days) if out_label_days else 0
    grt_outside = sum(1 for g in grt if g.service_date in out_grt_days) if out_grt_days else 0
    overlapping = [
        n for n, first, last in spec.periods if first <= spec.last_test_date and last >= spec.first_test_date
    ]
    holiday_only = bool(scoreable_days) and all(period_of(d, spec) == HOLIDAY_PERIOD for d in scoreable_days)

    # --- warnings -------------------------------------------------------------------------
    warnings: list[str] = []
    if not label_src_rows:
        warnings.append(f"labels.csv has no {src} rows; nothing can be scored")
    if not grt:
        warnings.append("zero GRT rows with a delay; the grt predictor will abstain everywhere")
    elif not matched:
        warnings.append("zero GRT rows key-match an eligible test arrival; the matched set will be empty")
    for d in no_labels:
        warnings.append(f"frozen test date {d.isoformat()} has no {src} labels")
    for f in folds:
        if f["skipped"] is not None and f["skipped"] != "no labels":
            warnings.append(f"fold {','.join(f['test_dates'])} skipped: {f['skipped']}")
    if not scoreable:
        warnings.append("no scoreable folds; the eval would score nothing")
    for name in CORE_SLICES:
        if scoreable and not slice_counts[name]:
            warnings.append(f"slice {name} has zero eligible test rows in scoreable folds")
    for name in overlapping:
        if scoreable and not slice_counts[f"period:{name}"]:
            warnings.append(
                f"period {name} overlaps the test range but has zero eligible rows in scoreable folds"
            )
    if holiday_only:
        warnings.append("every scoreable test date is holiday period; the harness would refuse to score")
    if labels_outside:
        warnings.append(f"{labels_outside} label rows have service dates outside every spec period")
    if grt_outside:
        warnings.append(f"{grt_outside} GRT rows have service dates outside every spec period")

    return {
        "spec_path": str(spec_path) if spec_path is not None else None,
        "frozen_on": spec.frozen_on.isoformat(),
        "lead_time_s": spec.lead_time_s,
        "grt_max_staleness_s": spec.grt_max_staleness_s,
        "label_source": src,
        "min_train_days": spec.min_train_days,
        "fold_days": spec.fold_days,
        "test_range": [spec.first_test_date.isoformat(), spec.last_test_date.isoformat()],
        "labels": {
            "rows": len(labels),
            "label_source_rows": label_src_rows,
            "other_sources": {k: v for k, v in sorted(sources.items()) if k != src},
            "dates_all": _span(days_all),
            "dates_label_source": _span(days_src),
            "outside_periods": labels_outside,
        },
        "grt": {
            "rows": len(grt),
            "dates": _span(grt_days),
            "key_matched_rows": matched,
            "outside_periods": grt_outside,
        },
        "folds": folds,
        "calendar_test_dates": len(calendar),
        "scoreable_folds": len(scoreable),
        "ion_301_uw_station": {
            "label_rows": ion_uw_total,
            "label_source_rows": ion_uw_src,
            "eligible_in_scoreable": slice_counts["ion_301_uw_station"],
        },
        "uw_routes": sorted(uw),
        "slices_eligible": slice_counts,
        "holiday_only": holiday_only,
        "warnings": warnings,
    }


def exit_code(summary: dict[str, Any]) -> int:
    """0 when at least one fold is scoreable, 1 otherwise (including no label_source rows)."""
    return 1 if has_blocking_problem(summary) else 0


def has_blocking_problem(summary: dict[str, Any]) -> bool:
    return (
        summary["scoreable_folds"] == 0
        or summary["labels"]["label_source_rows"] == 0
        or summary["holiday_only"]  # grt-eval refuses a holiday-only test set
    )


def _range(span: dict[str, Any]) -> str:
    if not span["service_days"]:
        return "none"
    return f"{span['first']} .. {span['last']} ({span['service_days']} service dates)"


def format_preflight(s: dict[str, Any]) -> str:
    """Render :func:`preflight`'s summary as a stable plain-text report."""
    src = s["label_source"]
    lab, grt = s["labels"], s["grt"]
    lines = [
        "grt-eval PREFLIGHT (read-only: no training, no predictors, no files written)",
        f"spec: {s['spec_path'] or '(in memory)'}  frozen_on {s['frozen_on']}  "
        f"lead_time_s {s['lead_time_s']}  grt_max_staleness_s {s['grt_max_staleness_s']}",
        f"test range: {s['test_range'][0]} .. {s['test_range'][1]}  fold_days {s['fold_days']}  "
        f"min_train_days {s['min_train_days']}",
        "",
        "LABELS",
        f"  rows: {lab['rows']}",
        f"  {src.upper()} label rows: {lab['label_source_rows']}",
        "  other sources: "
        + (", ".join(f"{k}={v}" for k, v in lab["other_sources"].items()) or "none"),
        f"  service dates (all sources): {_range(lab['dates_all'])}",
        f"  service dates ({src}): {_range(lab['dates_label_source'])}",
        "",
        "GRT",
        f"  prediction rows (with a delay): {grt['rows']}",
        f"  service dates: {_range(grt['dates'])}",
        f"  key-matched rows (staleness not checked): {grt['key_matched_rows']}",
        "",
        "FOLDS",
    ]
    for f in s["folds"]:
        train = "-" if f["train_service_days"] is None else str(f["train_service_days"])
        status = "OK" if f["skipped"] is None else f"skipped: {f['skipped']}"
        lines.append(
            f"  {','.join(f['test_dates'])}  {f['period']:<15} eligible {f['eligible']:>8}  "
            f"train days {train:>3}  {status}"
        )
    lines.append(
        f"  scoreable folds: {s['scoreable_folds']} of {s['calendar_test_dates']} frozen test dates "
        f"(need >= min_train_days train days and eligible test rows)"
    )
    ion = s["ion_301_uw_station"]
    lines += [
        "",
        "ION 301 AT UW STATION",
        f"  label rows: {ion['label_rows']}  {src} rows: {ion['label_source_rows']}  "
        f"eligible in scoreable folds: {ion['eligible_in_scoreable']}",
        "",
        "ELIGIBLE TEST ROWS IN SCOREABLE FOLDS BY SLICE",
        f"  uw_routes: {', '.join(s['uw_routes']) or 'none'}",
    ]
    for name, n in s["slices_eligible"].items():
        lines.append(f"  {name:<22} {n:>8}")
    lines.append("")
    lines += [f"WARNING: {w}" for w in s["warnings"]]
    if has_blocking_problem(s):
        if not lab["label_source_rows"]:
            reason = f"no {src} label rows"
        elif not s["scoreable_folds"]:
            reason = "no scoreable folds"
        else:
            reason = "every scoreable test date is holiday service"
        lines.append(f"NOT READY: {reason}")
    else:
        lines.append(f"READY: {s['scoreable_folds']} scoreable folds ({len(s['warnings'])} warnings)")
    return "\n".join(lines)


__all__ = ["exit_code", "format_preflight", "has_blocking_problem", "preflight"]
