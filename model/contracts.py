"""Stage 5c shared contracts: the prediction cutoff, the record types, and the predictor protocol.

The walk-forward harness (``model/eval/``), the core features (``model/features/core.py``) and
the Wed 23 Dec tree all import from here so they agree on what "information available at the
prediction cutoff" means. Change this file only on a contracts branch (docs/branching.md).

Cutoff rule
    Every scheduled visit is predicted at ``cutoff = scheduled_at - LEAD_TIME_S``. The cutoff
    depends only on the schedule, never on the realized arrival, so choosing it leaks nothing.

Availability rule
    A live-feed row is usable at a cutoff iff ``available_at <= cutoff``:

    * a realized arrival (``realized_arrivals``) is available at its ``observed_at``, the time the
      pipeline decided it, not at ``realized_at``;
    * a GRT prediction (one ``stop_arrival_facts`` row) is available at its snapshot's
      ``header_timestamp``.

    :meth:`LiveFeedHistory.as_of` returns a :class:`CutoffView` that only ever hands out rows
    meeting this rule. Predictors and feature builders read live data through that view only.

Labels
    The primary comparison uses vehicle-observed arrivals only (``source == LABEL_SOURCE``).
    GTFS-rt has no ``delay`` field: ``delay_seconds`` is realized minus scheduled, with the
    schedule resolved in America/Toronto (``gtfs_time`` in db/migrations/0002_processor.sql).

Predictors never see labels at prediction time: :meth:`Predictor.predict` gets a
:class:`ScheduledVisit` (schedule only) and a :class:`CutoffView`, not a :class:`HeldOutArrival`.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol, runtime_checkable
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo("America/Toronto")

# Frozen before any scoring (docs/plan.md §7: "at a lead time chosen before scoring").
LEAD_TIME_S = 600
# A GRT prediction older than this at the cutoff is treated as missing (counts against coverage).
GRT_MAX_STALENESS_S = 300
# Vehicle-observed STOPPED_AT arrivals are the only labels in the primary comparison.
LABEL_SOURCE = "stopped_at"

ION_ROUTE = "301"
UW_STATION_PREFIX = "university of waterloo station"

TripKey = tuple[int, str, date]  # (version_id, trip_id, service_date)
VisitKey = tuple[int, str, date, int]  # (version_id, trip_id, service_date, stop_sequence)

# Columns of one core feature row, in order (model/features/core.py builds them).
# Key columns identify the visit; feature columns are model inputs. Missing values are None.
CORE_KEY_COLUMNS = ("version_id", "trip_id", "service_date", "stop_sequence", "cutoff")
CORE_FEATURE_COLUMNS = (
    "route_id",  # categorical
    "stop_id",  # categorical
    "stop_sequence",  # int
    "tod_minute",  # int, scheduled local minute of day in America/Toronto, 0..1439
    "day_of_week",  # int, 0 = Monday, from service_date
    "is_weekend",  # int 0/1
    "trip_delay_s",  # float | None, latest realized delay on this trip available at the cutoff
    "trip_delay_age_s",  # float | None, cutoff - realized_at of that observation
    "stops_since_trip_delay",  # int | None, stop_sequence - that observation's stop_sequence
)
CATEGORICAL_FEATURES = ("route_id", "stop_id")
# One feature row (dict keys, CSV header), in order: key columns, then feature columns, with
# stop_sequence (both a key and a model input) kept once at its key position. Builders and
# readers of feature rows use this, never the raw concatenation.
CORE_ROW_COLUMNS: tuple[str, ...] = tuple(dict.fromkeys(CORE_KEY_COLUMNS + CORE_FEATURE_COLUMNS))


def _require_aware(ts: datetime, name: str) -> None:
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware: {ts!r}")


def prediction_cutoff(scheduled_at: datetime, lead_time_s: int = LEAD_TIME_S) -> datetime:
    _require_aware(scheduled_at, "scheduled_at")
    if lead_time_s < 0:
        raise ValueError("lead_time_s must be >= 0")
    return scheduled_at - timedelta(seconds=lead_time_s)


def is_uw_station(stop_name: str) -> bool:
    return stop_name.strip().lower().startswith(UW_STATION_PREFIX)


@dataclass(frozen=True)
class ScheduledVisit:
    """One scheduled stop visit: what is known from the static schedule alone."""

    version_id: int
    trip_id: str
    service_date: date
    stop_sequence: int
    route_id: str
    stop_id: str
    stop_name: str
    scheduled_at: datetime

    def __post_init__(self) -> None:
        _require_aware(self.scheduled_at, "scheduled_at")

    @property
    def key(self) -> VisitKey:
        return (self.version_id, self.trip_id, self.service_date, self.stop_sequence)

    @property
    def trip_key(self) -> TripKey:
        return (self.version_id, self.trip_id, self.service_date)

    def cutoff(self, lead_time_s: int = LEAD_TIME_S) -> datetime:
        return prediction_cutoff(self.scheduled_at, lead_time_s)


@dataclass(frozen=True)
class HeldOutArrival:
    """A labelled visit: one ``arrival_delays`` row joined with ``realized_arrivals.observed_at``."""

    visit: ScheduledVisit
    realized_at: datetime
    observed_at: datetime
    source: str

    def __post_init__(self) -> None:
        _require_aware(self.realized_at, "realized_at")
        _require_aware(self.observed_at, "observed_at")

    @property
    def delay_seconds(self) -> float:
        return (self.realized_at - self.visit.scheduled_at).total_seconds()

    @property
    def key(self) -> VisitKey:
        return self.visit.key

    @property
    def service_date(self) -> date:
        return self.visit.service_date

    def as_observation(self) -> TripObservation:
        v = self.visit
        return TripObservation(
            v.version_id, v.trip_id, v.service_date, v.stop_sequence,
            v.scheduled_at, self.realized_at, self.observed_at, self.source,
        )


@dataclass(frozen=True)
class TripObservation:
    """A realized arrival used as live-feed input (any ``source``). Available at ``observed_at``."""

    version_id: int
    trip_id: str
    service_date: date
    stop_sequence: int
    scheduled_at: datetime
    realized_at: datetime
    observed_at: datetime
    source: str

    @property
    def trip_key(self) -> TripKey:
        return (self.version_id, self.trip_id, self.service_date)

    @property
    def available_at(self) -> datetime:
        return self.observed_at

    @property
    def delay_seconds(self) -> float:
        return (self.realized_at - self.scheduled_at).total_seconds()


@dataclass(frozen=True)
class GrtPrediction:
    """One ``stop_arrival_facts`` row with a prediction. Available at ``header_timestamp``."""

    version_id: int
    trip_id: str
    service_date: date
    stop_sequence: int
    header_timestamp: datetime
    predicted_at: datetime
    delay_seconds: float  # predicted_at - scheduled_at, as stored by the processor

    @property
    def key(self) -> VisitKey:
        return (self.version_id, self.trip_id, self.service_date, self.stop_sequence)

    @property
    def available_at(self) -> datetime:
        return self.header_timestamp


class LiveFeedHistory:
    """All recorded live-feed rows, indexed for cutoff-gated lookups. Immutable after construction."""

    def __init__(
        self,
        observations: Iterable[TripObservation] = (),
        grt_predictions: Iterable[GrtPrediction] = (),
    ) -> None:
        obs: dict[TripKey, list[TripObservation]] = defaultdict(list)
        for o in observations:
            _require_aware(o.observed_at, "observed_at")
            obs[o.trip_key].append(o)
        grt: dict[VisitKey, list[GrtPrediction]] = defaultdict(list)
        for g in grt_predictions:
            _require_aware(g.header_timestamp, "header_timestamp")
            grt[g.key].append(g)
        self._obs = {k: sorted(v, key=lambda o: o.available_at) for k, v in obs.items()}
        self._obs_t = {k: [o.available_at for o in v] for k, v in self._obs.items()}
        self._grt = {k: sorted(v, key=lambda g: g.available_at) for k, v in grt.items()}
        self._grt_t = {k: [g.available_at for g in v] for k, v in self._grt.items()}

    def as_of(self, cutoff: datetime) -> CutoffView:
        _require_aware(cutoff, "cutoff")
        return CutoffView(self, cutoff)

    def before(self, ts: datetime) -> LiveFeedHistory:
        """A copy holding only rows available strictly before ``ts`` (for fitting predictors)."""
        _require_aware(ts, "ts")
        return LiveFeedHistory(
            (o for v in self._obs.values() for o in v if o.available_at < ts),
            (g for v in self._grt.values() for g in v if g.available_at < ts),
        )

    def all_observations(self) -> list[TripObservation]:
        return [o for v in self._obs.values() for o in v]

    def all_grt_predictions(self) -> list[GrtPrediction]:
        return [g for v in self._grt.values() for g in v]


class CutoffView:
    """Read-only view of a :class:`LiveFeedHistory` that hides every row with ``available_at > cutoff``."""

    __slots__ = ("_h", "cutoff")

    def __init__(self, history: LiveFeedHistory, cutoff: datetime) -> None:
        self._h = history
        self.cutoff = cutoff

    def trip_observations(self, trip_key: TripKey) -> list[TripObservation]:
        """Realized arrivals on the trip available at the cutoff, oldest available first."""
        rows = self._h._obs.get(trip_key, ())
        n = bisect.bisect_right(self._h._obs_t.get(trip_key, ()), self.cutoff)
        return list(rows[:n])

    def latest_grt_prediction(
        self, key: VisitKey, max_staleness_s: float | None = GRT_MAX_STALENESS_S
    ) -> GrtPrediction | None:
        """GRT's newest prediction for the visit available at the cutoff, or None if absent/stale."""
        rows = self._h._grt.get(key, ())
        n = bisect.bisect_right(self._h._grt_t.get(key, ()), self.cutoff)
        if n == 0:
            return None
        g = rows[n - 1]
        if max_staleness_s is not None and (self.cutoff - g.available_at).total_seconds() > max_staleness_s:
            return None
        return g


@runtime_checkable
class Predictor(Protocol):
    """A delay predictor the harness can score. The Wed 23 Dec tree implements this.

    ``fit`` gets labelled arrivals and a history that both end before the fold's earliest cutoff.
    ``predict`` returns predicted delay in seconds (realized - scheduled), or None to abstain;
    abstentions count against that predictor's coverage.
    """

    name: str

    def fit(
        self, train: Sequence[HeldOutArrival], history: LiveFeedHistory, lead_time_s: int
    ) -> Predictor: ...

    def predict(self, visit: ScheduledVisit, view: CutoffView) -> float | None: ...


__all__ = [
    "CATEGORICAL_FEATURES",
    "CORE_FEATURE_COLUMNS",
    "CORE_KEY_COLUMNS",
    "CORE_ROW_COLUMNS",
    "CutoffView",
    "GRT_MAX_STALENESS_S",
    "GrtPrediction",
    "HeldOutArrival",
    "ION_ROUTE",
    "LABEL_SOURCE",
    "LEAD_TIME_S",
    "LiveFeedHistory",
    "Predictor",
    "ScheduledVisit",
    "TORONTO",
    "TripObservation",
    "is_uw_station",
    "prediction_cutoff",
]
