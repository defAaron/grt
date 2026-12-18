"""Stage 5c core features: route, stop, time of day, day of week and recent trip delay.

docs/plan.md §7: the tree uses "route, stop, time of day, day of week, and recent trip delay
available at prediction time". Each scheduled visit is predicted at
``cutoff = scheduled_at - LEAD_TIME_S`` (``model.contracts``).

Zero-leakage guarantee
    A feature row for a visit depends only on the static schedule (the :class:`ScheduledVisit`)
    and on live-feed rows with ``available_at <= cutoff``. Nothing observed after the cutoff,
    and no label, can change a row. This is enforced by construction:

    * live data is read only through :meth:`CutoffView.trip_observations`, which hides every
      row with ``observed_at > cutoff``; this module never touches private attributes of
      :class:`LiveFeedHistory` or :class:`CutoffView`;
    * :func:`build_feature_row` raises ``ValueError`` unless ``view.cutoff`` equals the visit's own
      cutoff, so a caller cannot hand it a later (leakier) view;
    * :func:`build_feature_table` builds each row from ``history.as_of(visit.cutoff(lead))``;
    * as a defensive second gate, a trip observation also needs ``realized_at <= cutoff`` and a
      ``stop_sequence`` strictly before the visit's, so the visit's own or later stops never count;
    * the inputs are :class:`ScheduledVisit` objects, which carry no realized arrival. Callers
      holding labelled arrivals pass ``[a.visit for a in arrivals]`` so labels never enter.

    tests/model/test_core_features.py checks this with hypothesis property tests.

Row columns
    ``CORE_KEY_COLUMNS + CORE_FEATURE_COLUMNS`` lists ``stop_sequence`` twice (it is both a key and
    a feature). A dict holds it once, so a row's keys are :data:`ROW_COLUMNS`: that concatenation
    with the repeat dropped, order otherwise unchanged.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from model.contracts import (
    CORE_FEATURE_COLUMNS,
    CORE_KEY_COLUMNS,
    LEAD_TIME_S,
    TORONTO,
    CutoffView,
    LiveFeedHistory,
    ScheduledVisit,
    TripObservation,
)

ROW_COLUMNS: tuple[str, ...] = tuple(dict.fromkeys(CORE_KEY_COLUMNS + CORE_FEATURE_COLUMNS))


def tod_minute(scheduled_at: datetime) -> int:
    """Scheduled local minute of day in America/Toronto, 0..1439 (DST-aware via zoneinfo)."""
    local = scheduled_at.astimezone(TORONTO)
    return local.hour * 60 + local.minute


def day_of_week(service_date: date) -> int:
    """Day of week of the *service* date, 0 = Monday.

    GTFS times can exceed 24:00:00: a trip scheduled at 25:10 on Friday's service date runs at
    01:10 on Saturday's calendar date but belongs to Friday's service (and timetable). Using the
    service date keeps such after-midnight visits with the service day they were scheduled under.
    """
    return service_date.weekday()


def latest_trip_observation(visit: ScheduledVisit, view: CutoffView) -> TripObservation | None:
    """The trip's realized arrival at the greatest earlier stop available at the view's cutoff.

    Ties on ``stop_sequence`` go to the latest ``observed_at``. Returns None if none qualifies.
    """
    best: TripObservation | None = None
    for o in view.trip_observations(visit.trip_key):
        if o.stop_sequence >= visit.stop_sequence or o.realized_at > view.cutoff:
            continue
        if best is None or (o.stop_sequence, o.observed_at) > (best.stop_sequence, best.observed_at):
            best = o
    return best


def build_feature_row(
    visit: ScheduledVisit, view: CutoffView, lead_time_s: int = LEAD_TIME_S
) -> dict[str, Any]:
    """One core feature row for ``visit``, keyed by :data:`ROW_COLUMNS` in order."""
    cutoff = visit.cutoff(lead_time_s)
    if view.cutoff != cutoff:
        raise ValueError(f"view cutoff {view.cutoff.isoformat()} != visit cutoff {cutoff.isoformat()}")
    dow = day_of_week(visit.service_date)
    obs = latest_trip_observation(visit, view)
    row: dict[str, Any] = {
        "version_id": visit.version_id,
        "trip_id": visit.trip_id,
        "service_date": visit.service_date,
        "stop_sequence": visit.stop_sequence,
        "cutoff": cutoff,
        "route_id": visit.route_id,
        "stop_id": visit.stop_id,
        "tod_minute": tod_minute(visit.scheduled_at),
        "day_of_week": dow,
        "is_weekend": 1 if dow >= 5 else 0,
        "trip_delay_s": None if obs is None else float(obs.delay_seconds),
        "trip_delay_age_s": None if obs is None else (cutoff - obs.realized_at).total_seconds(),
        "stops_since_trip_delay": None if obs is None else visit.stop_sequence - obs.stop_sequence,
    }
    return {c: row[c] for c in ROW_COLUMNS}


def build_feature_table(
    visits: Iterable[ScheduledVisit], history: LiveFeedHistory, lead_time_s: int = LEAD_TIME_S
) -> list[dict[str, Any]]:
    """One row per visit, in input order (duplicates kept), each read at that visit's own cutoff.

    Pass schedule-only visits. From labelled arrivals, use ``[a.visit for a in arrivals]`` so the
    realized arrival (the label) never enters the features.
    """
    return [build_feature_row(v, history.as_of(v.cutoff(lead_time_s)), lead_time_s) for v in visits]


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, date | datetime):
        return value.isoformat()
    return str(value)


def write_feature_csv(rows: Sequence[dict[str, Any]], path: str | Path) -> None:
    """Write rows as CSV with :data:`ROW_COLUMNS` as the header. None is an empty cell."""
    with Path(path).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(ROW_COLUMNS)
        for r in rows:
            w.writerow([_cell(r[c]) for c in ROW_COLUMNS])


__all__ = [
    "ROW_COLUMNS",
    "build_feature_row",
    "build_feature_table",
    "day_of_week",
    "latest_trip_observation",
    "tod_minute",
    "write_feature_csv",
]
