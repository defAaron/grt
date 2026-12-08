"""Stage 5b baseline v0: mean realized delay per (route, stop, time-of-day bucket, day type).

The split is held out by time, never at random: every arrival whose service date is on or
after the cutoff is test data, and the means are fitted only on earlier service dates.

Labels are rows of the ``arrival_delays`` view (db/migrations/0002_processor.sql):
``service_date, route_id, stop_id, stop_name, scheduled_at, delay_seconds``. GTFS-rt has
no ``delay`` field, so ``delay_seconds`` is realized minus scheduled, with the schedule
resolved in America/Toronto.

Run it against a CSV export or an explicit DSN; there is deliberately no default source::

    uv run grt-baseline --csv labels.csv --test-days 3
    uv run grt-baseline --dsn "host=... dbname=..." --test-from 2026-12-05

Point ``--dsn`` at a restored backup or a copy, not the live production database. The
connection is opened read-only either way.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo("America/Toronto")
ION_ROUTE = "301"
UW_STATION_PREFIX = "university of waterloo station"
THRESHOLDS_S = (180, 300)
COLUMNS = ("service_date", "route_id", "stop_id", "stop_name", "scheduled_at", "delay_seconds")
LABEL_SQL = f"SELECT {', '.join(COLUMNS)} FROM arrival_delays"


@dataclass(frozen=True)
class Arrival:
    service_date: date
    route_id: str
    stop_id: str
    stop_name: str
    scheduled_at: datetime
    delay_seconds: float


def day_type(service_date: date) -> str:
    return "weekend" if service_date.weekday() >= 5 else "weekday"


def tod_bucket(scheduled_at: datetime, bucket_minutes: int) -> int:
    """Bucket index of the scheduled local time of day in America/Toronto."""
    local = scheduled_at.astimezone(TORONTO)
    return (local.hour * 60 + local.minute) // bucket_minutes


def is_uw_station(stop_name: str) -> bool:
    return stop_name.strip().lower().startswith(UW_STATION_PREFIX)


# --- fitting and prediction -------------------------------------------------------------


@dataclass
class MeanDelayBaseline:
    """Mean delay with fallbacks: full key, then (route, stop, day type), route, global."""

    bucket_minutes: int = 60
    tables: dict[str, dict[tuple, float]] | None = None
    global_mean: float = 0.0

    LEVELS = ("route_stop_tod_daytype", "route_stop_daytype", "route", "global")

    def keys(self, a: Arrival) -> dict[str, tuple]:
        dt = day_type(a.service_date)
        return {
            "route_stop_tod_daytype": (
                a.route_id,
                a.stop_id,
                tod_bucket(a.scheduled_at, self.bucket_minutes),
                dt,
            ),
            "route_stop_daytype": (a.route_id, a.stop_id, dt),
            "route": (a.route_id,),
        }

    def fit(self, train: Sequence[Arrival]) -> MeanDelayBaseline:
        if not train:
            raise ValueError("no training arrivals before the cutoff")
        sums: dict[str, dict[tuple, list[float]]] = {
            lvl: defaultdict(lambda: [0.0, 0]) for lvl in self.LEVELS[:-1]
        }
        for a in train:
            for lvl, key in self.keys(a).items():
                acc = sums[lvl][key]
                acc[0] += a.delay_seconds
                acc[1] += 1
        self.tables = {lvl: {k: s / n for k, (s, n) in t.items()} for lvl, t in sums.items()}
        self.global_mean = statistics.fmean(a.delay_seconds for a in train)
        return self

    def predict(self, a: Arrival) -> tuple[float, str]:
        if self.tables is None:
            raise RuntimeError("fit() first")
        for lvl, key in self.keys(a).items():
            if key in self.tables[lvl]:
                return self.tables[lvl][key], lvl
        return self.global_mean, "global"


# --- split and metrics ------------------------------------------------------------------


def time_split(arrivals: Iterable[Arrival], test_from: date) -> tuple[list[Arrival], list[Arrival]]:
    """Train on service dates before ``test_from``; test on that date and later."""
    train, test = [], []
    for a in arrivals:
        (test if a.service_date >= test_from else train).append(a)
    return train, test


def default_cutoff(arrivals: Sequence[Arrival], test_days: int) -> date:
    """First of the last ``test_days`` distinct service dates."""
    dates = sorted({a.service_date for a in arrivals})
    if len(dates) <= test_days:
        raise ValueError(f"need more than {test_days} service dates, have {len(dates)}")
    return dates[-test_days]


def metrics(actual: Sequence[float], predicted: Sequence[float]) -> dict:
    """Errors of ``actual - predicted``: positive means the vehicle came later than predicted."""
    n = len(actual)
    if n == 0:
        return {"n": 0}
    resid = [a - p for a, p in zip(actual, predicted, strict=True)]
    abs_err = [abs(r) for r in resid]
    out = {
        "n": n,
        "mae_s": round(statistics.fmean(abs_err), 1),
        "median_ae_s": round(statistics.median(abs_err), 1),
        "mean_error_s": round(statistics.fmean(resid), 1),
    }
    for t in THRESHOLDS_S:
        out[f"late_gt_{t // 60}min"] = round(sum(r > t for r in resid) / n, 4)
        out[f"early_gt_{t // 60}min"] = round(sum(r < -t for r in resid) / n, 4)
    return out


def uw_routes_from(arrivals: Iterable[Arrival]) -> set[str]:
    """Routes that serve any University of Waterloo Station stop in the labels."""
    return {a.route_id for a in arrivals if is_uw_station(a.stop_name)}


def evaluate(
    arrivals: Sequence[Arrival],
    test_from: date,
    bucket_minutes: int = 60,
    uw_routes: set[str] | None = None,
) -> dict:
    train, test = time_split(arrivals, test_from)
    if not test:
        raise ValueError(f"no test arrivals on or after {test_from}")
    model = MeanDelayBaseline(bucket_minutes=bucket_minutes).fit(train)
    uw = set(uw_routes) if uw_routes is not None else uw_routes_from(arrivals)

    preds = [model.predict(a) for a in test]
    levels = {lvl: 0 for lvl in MeanDelayBaseline.LEVELS}
    for _, lvl in preds:
        levels[lvl] += 1

    slices = {
        "all": lambda a: True,
        "ion_301": lambda a: a.route_id == ION_ROUTE,
        "uw_routes": lambda a: a.route_id in uw,
        "uw_station": lambda a: is_uw_station(a.stop_name),
    }
    sliced = {}
    for name, keep in slices.items():
        pairs = [(a.delay_seconds, p) for a, (p, _) in zip(test, preds, strict=True) if keep(a)]
        sliced[name] = metrics([x for x, _ in pairs], [p for _, p in pairs])

    def span(rows: Sequence[Arrival]) -> dict:
        dates = sorted({a.service_date for a in rows})
        by_type = defaultdict(int)
        for d in dates:
            by_type[day_type(d)] += 1
        return {
            "first": dates[0].isoformat() if dates else None,
            "last": dates[-1].isoformat() if dates else None,
            "service_days": len(dates),
            "days_by_type": dict(sorted(by_type.items())),
            "arrivals": len(rows),
        }

    return {
        "model": "mean-delay baseline v0 (PRELIMINARY)",
        "key": "route_id, stop_id, time-of-day bucket (America/Toronto), weekday/weekend",
        "bucket_minutes": bucket_minutes,
        "test_from": test_from.isoformat(),
        "train": span(train),
        "test": span(test),
        "coverage": {
            "exact_key_share": round(levels["route_stop_tod_daytype"] / len(test), 4),
            "fallback_counts": levels,
        },
        "uw_routes": sorted(uw),
        "slices": sliced,
    }


# --- loading ----------------------------------------------------------------------------


def _parse_ts(value) -> datetime:
    if isinstance(value, datetime):
        ts = value
    else:
        ts = datetime.fromisoformat(str(value).strip().replace(" ", "T", 1))
    if ts.tzinfo is None:
        raise ValueError(f"scheduled_at must carry a UTC offset: {value!r}")
    return ts


def _parse_date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value).strip())


def to_arrival(row: dict | Sequence) -> Arrival | None:
    if not isinstance(row, dict):
        row = dict(zip(COLUMNS, row, strict=True))
    if row["delay_seconds"] in (None, ""):
        return None
    return Arrival(
        service_date=_parse_date(row["service_date"]),
        route_id=str(row["route_id"]),
        stop_id=str(row["stop_id"]),
        stop_name=str(row.get("stop_name") or ""),
        scheduled_at=_parse_ts(row["scheduled_at"]),
        delay_seconds=float(row["delay_seconds"]),
    )


def load_csv(path: Path) -> list[Arrival]:
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        missing = set(COLUMNS) - set(reader.fieldnames or ()) - {"stop_name"}
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        return [a for a in map(to_arrival, reader) if a is not None]


def load_dsn(dsn: str, since: date | None = None) -> list[Arrival]:
    import psycopg

    sql, params = LABEL_SQL, ()
    if since is not None:
        sql, params = sql + " WHERE service_date >= %s", (since,)
    with psycopg.connect(dsn) as conn:
        conn.read_only = True
        rows = conn.execute(sql, params).fetchall()
    return [a for a in map(to_arrival, rows) if a is not None]


# --- CLI --------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="grt-baseline",
        description="Fit and score the Stage 5b mean-delay baseline v0 (PRELIMINARY) on a "
        "time-held-out split. Prints a JSON report.",
        epilog="Export labels without touching the live DB, e.g. from a restored backup: "
        'psql "$DSN" -c "\\copy (SELECT service_date, route_id, stop_id, stop_name, '
        "scheduled_at, delay_seconds FROM arrival_delays) TO 'labels.csv' CSV HEADER\"",
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv", type=Path, help="CSV export of the arrival_delays view")
    src.add_argument("--dsn", help="Postgres DSN (use a backup/copy, not the live DB); opened read-only")
    split = p.add_mutually_exclusive_group()
    split.add_argument(
        "--test-from", type=date.fromisoformat, help="first held-out service date (YYYY-MM-DD)"
    )
    split.add_argument(
        "--test-days", type=int, default=3, help="hold out the last N service dates (default 3)"
    )
    p.add_argument("--since", type=date.fromisoformat, help="ignore service dates before this one")
    p.add_argument("--bucket-minutes", type=int, default=60, help="time-of-day bucket width (default 60)")
    p.add_argument("--uw-routes", help="comma-separated route_ids; default: routes serving UW Station")
    p.add_argument("--out", type=Path, help="also write the JSON report here")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 0 < args.bucket_minutes <= 1440 or 1440 % args.bucket_minutes:
        print("--bucket-minutes must divide 1440", file=sys.stderr)
        return 2
    arrivals = load_csv(args.csv) if args.csv else load_dsn(args.dsn, args.since)
    if args.since:
        arrivals = [a for a in arrivals if a.service_date >= args.since]
    try:
        test_from = args.test_from or default_cutoff(arrivals, args.test_days)
        uw = {r.strip() for r in args.uw_routes.split(",") if r.strip()} if args.uw_routes else None
        report = evaluate(arrivals, test_from, args.bucket_minutes, uw)
    except ValueError as e:
        print(f"grt-baseline: {e}", file=sys.stderr)
        return 2
    report["source"] = "csv" if args.csv else "dsn"
    report["generated_at"] = datetime.now(TORONTO).isoformat(timespec="seconds")
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())


__all__ = ["Arrival", "MeanDelayBaseline", "evaluate", "main", "metrics", "time_split"]
