"""Predictors the walk-forward harness scores.

* :class:`BaselinePredictor` ("baseline"): the Stage 5b mean-delay baseline, refitted per fold.
* :class:`GrtPredictor` ("grt"): GRT's own newest prediction available at the cutoff.
* :class:`ScheduleReference` ("schedule"): always predicts zero delay. It is a sanity reference,
  scored on the matched set but never one of the headline predictors that shape it.
* :func:`load_predictor`: imports a ``"pkg.module:factory"`` returning any other
  :class:`~model.contracts.Predictor` (the hook for the Wed 23 Dec tree).
"""

from __future__ import annotations

import importlib
import math
from collections.abc import Sequence

from model.baseline import Arrival, MeanDelayBaseline
from model.contracts import (
    GRT_MAX_STALENESS_S,
    CutoffView,
    HeldOutArrival,
    LiveFeedHistory,
    Predictor,
    ScheduledVisit,
)


def _arrival(visit: ScheduledVisit, delay_seconds: float) -> Arrival:
    return Arrival(
        service_date=visit.service_date,
        route_id=visit.route_id,
        stop_id=visit.stop_id,
        stop_name=visit.stop_name,
        scheduled_at=visit.scheduled_at,
        delay_seconds=delay_seconds,
    )


class BaselinePredictor:
    """:class:`~model.baseline.MeanDelayBaseline` behind the predictor protocol. Never abstains."""

    name = "baseline"

    def __init__(self, bucket_minutes: int = 60) -> None:
        self.bucket_minutes = bucket_minutes
        self.model: MeanDelayBaseline | None = None

    def fit(
        self, train: Sequence[HeldOutArrival], history: LiveFeedHistory, lead_time_s: int
    ) -> BaselinePredictor:
        rows = [_arrival(a.visit, a.delay_seconds) for a in train]
        self.model = MeanDelayBaseline(bucket_minutes=self.bucket_minutes).fit(rows)
        return self

    def predict(self, visit: ScheduledVisit, view: CutoffView) -> float | None:
        if self.model is None:
            raise RuntimeError("fit() first")
        # The baseline keys on schedule fields only; the placeholder delay is never read.
        value, _level = self.model.predict(_arrival(visit, math.nan))
        return value


class GrtPredictor:
    """GRT's newest prediction for the visit available at the cutoff; abstains if absent or stale."""

    name = "grt"

    def __init__(self, max_staleness_s: float | None = GRT_MAX_STALENESS_S) -> None:
        self.max_staleness_s = max_staleness_s

    def fit(
        self, train: Sequence[HeldOutArrival], history: LiveFeedHistory, lead_time_s: int
    ) -> GrtPredictor:
        return self

    def predict(self, visit: ScheduledVisit, view: CutoffView) -> float | None:
        g = view.latest_grt_prediction(visit.key, self.max_staleness_s)
        return None if g is None else float(g.delay_seconds)


class ScheduleReference:
    """Predicts the schedule (zero delay). A sanity reference, not a headline predictor."""

    name = "schedule"

    def fit(
        self, train: Sequence[HeldOutArrival], history: LiveFeedHistory, lead_time_s: int
    ) -> ScheduleReference:
        return self

    def predict(self, visit: ScheduledVisit, view: CutoffView) -> float | None:
        return 0.0


def load_predictor(target: str) -> Predictor:
    """Import ``"pkg.module:factory"``, call the factory, and check the result is a Predictor."""
    module_name, sep, attr = target.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"predictor must look like 'pkg.module:factory', got {target!r}")
    try:
        module = importlib.import_module(module_name)
    except ImportError as e:
        raise ValueError(f"cannot import predictor module {module_name!r}: {e}") from e
    factory = getattr(module, attr, None)
    if not callable(factory):
        raise ValueError(f"{target!r}: {attr!r} is not a callable factory in {module_name}")
    obj = factory()
    if not isinstance(obj, Predictor) or not isinstance(getattr(obj, "name", None), str):
        raise ValueError(f"{target!r} returned {type(obj).__name__}, which does not implement Predictor")
    return obj


__all__ = ["BaselinePredictor", "GrtPredictor", "ScheduleReference", "load_predictor"]
