"""Stage 5c gradient-boosted tree: LightGBM on the core features, behind the predictor protocol.

docs/plan.md §7: a tree on "route, stop, time of day, day of week, and recent trip delay
available at prediction time", scored by the walk-forward harness against the mean-delay
baseline and GRT's own predictions at the frozen lead time (``LEAD_TIME_S``).

Code only
    This module holds no trained model and no figures. Training and the benchmark happen on
    Wed 23 Dec on CSVs exported from a restored backup (``model.eval.export``), through
    ``grt-eval --predictor model.gbt:make_predictor``. No metric is quoted here.

Zero leakage
    Every feature row, at fit and at predict time, comes from
    :func:`model.features.core.build_feature_row`, which reads live data only through a
    :class:`~model.contracts.CutoffView` and raises unless the view's cutoff is the visit's own
    ``scheduled_at - lead_time_s``. So:

    * at fit time each training row is built from ``a.visit`` (schedule only, never the label
      object) and ``history.as_of(a.visit.cutoff(lead_time_s))``; the label enters only as the
      regression target ``a.delay_seconds``. The harness already hands ``fit`` labels and a
      history that end before the fold's earliest cutoff;
    * at predict time the row is built from the visit and the view the harness passes in; a view
      with any other cutoff (for example a later, leakier one) raises ``ValueError``;
    * the categorical encodings (route_id, stop_id) are fitted on this fold's training rows only;
      values unseen in training become missing (NaN), never an error;
    * features are exactly :data:`~model.contracts.CORE_FEATURE_COLUMNS`. GRT's predictions are
      not features, and no private attribute of the history or the view is read.

    The harness refits the same instance every fold, so :meth:`GbtPredictor.fit` resets all
    state before it does anything else.

Objective
    ``regression_l1`` (absolute error) by default, because MAE is the headline metric: L1 fits
    the conditional median, and a few very late buses move it far less than they move a squared
    loss fit. Pass ``objective="huber"`` (with ``alpha``) or ``"regression"`` to compare.

Determinism
    Single thread, ``deterministic=True``, ``force_col_wise=True``, fixed seeds and no bagging or
    feature subsampling, so the same training rows give the same booster and predictions.

Dependencies
    LightGBM and NumPy live in the ``ml`` dependency group (included in ``dev``; ``uv sync``
    installs it, the production image does not). They are imported lazily, so ``import model.gbt``
    works without them and ``fit``/``predict`` raise a clear ``RuntimeError`` if they are missing.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from model.contracts import (
    CATEGORICAL_FEATURES,
    CORE_FEATURE_COLUMNS,
    CutoffView,
    HeldOutArrival,
    LiveFeedHistory,
    ScheduledVisit,
)
from model.features.core import build_feature_row

FEATURES: tuple[str, ...] = CORE_FEATURE_COLUMNS
CATEGORICAL: tuple[str, ...] = CATEGORICAL_FEATURES


def _require_ml() -> tuple[Any, Any]:
    try:
        import lightgbm
        import numpy
    except ImportError as e:  # pragma: no cover - the dev group installs both
        raise RuntimeError(
            "model.gbt needs lightgbm and numpy from the 'ml' dependency group; "
            "run `uv sync` (the dev group includes ml)"
        ) from e
    return lightgbm, numpy


def _number(value: Any) -> float:
    return math.nan if value is None else float(value)


class GbtPredictor:
    """LightGBM regressor on the core features. Abstains only when it was fitted on no rows."""

    name = "gbt"

    def __init__(
        self,
        *,
        num_boost_round: int = 200,
        learning_rate: float = 0.05,
        num_leaves: int = 15,
        min_data_in_leaf: int | None = None,
        objective: str = "regression_l1",
        seed: int = 0,
        extra_params: dict[str, Any] | None = None,
    ) -> None:
        self.num_boost_round = num_boost_round
        self.learning_rate = learning_rate
        self.num_leaves = num_leaves
        self.min_data_in_leaf = min_data_in_leaf  # None: adapt to the fold size in fit()
        self.objective = objective
        self.seed = seed
        self.extra_params = dict(extra_params or {})
        self._reset()

    def _reset(self) -> None:
        self.lead_time_s: int | None = None
        self.n_train = 0
        self.codes: dict[str, dict[str, int]] = {c: {} for c in CATEGORICAL}
        self.booster: Any = None
        self._fitted = False

    def params(self, n: int) -> dict[str, Any]:
        """LightGBM parameters for a fold of ``n`` training rows."""
        leaf = self.min_data_in_leaf if self.min_data_in_leaf is not None else max(1, min(20, n // 10))
        p: dict[str, Any] = {
            "objective": self.objective,
            "learning_rate": self.learning_rate,
            "num_leaves": self.num_leaves,
            "min_data_in_leaf": leaf,
            "min_sum_hessian_in_leaf": 0.0,
            # Small folds: let a category with a handful of rows form its own split.
            "min_data_per_group": leaf,
            "cat_smooth": 1.0,
            "cat_l2": 1.0,
            "max_cat_to_onehot": 4,
            "bagging_fraction": 1.0,
            "bagging_freq": 0,
            "feature_fraction": 1.0,
            "deterministic": True,
            "force_col_wise": True,
            "num_threads": 1,
            "verbose": -1,
            "seed": self.seed,
            "bagging_seed": self.seed,
            "feature_fraction_seed": self.seed,
            "data_random_seed": self.seed,
        }
        p.update(self.extra_params)
        return p

    def _vector(self, row: dict[str, Any]) -> list[float]:
        out = []
        for c in FEATURES:
            if c in CATEGORICAL:
                code = self.codes[c].get(str(row[c]))
                out.append(math.nan if code is None else float(code))
            else:
                out.append(_number(row[c]))
        return out

    def fit(
        self, train: Sequence[HeldOutArrival], history: LiveFeedHistory, lead_time_s: int
    ) -> GbtPredictor:
        self._reset()
        # a.visit only: the label object never reaches the feature builder.
        rows = [
            build_feature_row(a.visit, history.as_of(a.visit.cutoff(lead_time_s)), lead_time_s)
            for a in train
        ]
        target = [float(a.delay_seconds) for a in train]
        self.lead_time_s = lead_time_s
        self.n_train = len(rows)
        if rows:
            lgb, np = _require_ml()
            # Sorted unique values -> 0..k-1, from this fold's training rows only.
            self.codes = {
                c: {v: i for i, v in enumerate(sorted({str(r[c]) for r in rows}))} for c in CATEGORICAL
            }
            x = np.asarray([self._vector(r) for r in rows], dtype=np.float64)
            y = np.asarray(target, dtype=np.float64)
            params = self.params(len(rows))
            data = lgb.Dataset(
                x,
                label=y,
                feature_name=list(FEATURES),
                categorical_feature=list(CATEGORICAL),
                params={"feature_pre_filter": False, "verbose": -1},
                free_raw_data=True,
            )
            self.booster = lgb.train(params, data, num_boost_round=self.num_boost_round)
        self._fitted = True
        return self

    def predict(self, visit: ScheduledVisit, view: CutoffView) -> float | None:
        if not self._fitted or self.lead_time_s is None:
            raise RuntimeError("fit() first")
        # Raises ValueError unless view.cutoff is this visit's own cutoff.
        row = build_feature_row(visit, view, self.lead_time_s)
        if self.booster is None:
            return None
        _lgb, np = _require_ml()
        x = np.asarray([self._vector(row)], dtype=np.float64)
        return float(self.booster.predict(x, num_threads=1)[0])


def make_predictor() -> GbtPredictor:
    """Factory for ``grt-eval --predictor model.gbt:make_predictor``."""
    return GbtPredictor()


__all__ = ["CATEGORICAL", "FEATURES", "GbtPredictor", "make_predictor"]
