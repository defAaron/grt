"""Report ingest latency percentiles and weekly arrival-prediction counts. Read-only.

    uv run grt-latency --since 2026-12-16 --until 2026-12-23
    uv run grt-latency --since 2026-12-16 --until 2026-12-23 --feed bus_tu --json

Dates are America/Toronto calendar days; the range is [since, until). Ingest latency is defined in
docs/contracts.md ("Ingest latency"): recorder fetch (fetch_unix_ms) to the processor's COMMIT of
that snapshot, read from ingest_timings (db/migrations/0005_ingest_timings.sql). Percentiles are
nearest-rank, so every reported value is one that was measured. Weekly arrival predictions are
counted from stop_arrival_facts. Connection settings come from the libpq variables (PGHOST, ...).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg

TORONTO = ZoneInfo("America/Toronto")
FEEDS = ("bus_tu", "ion_tu", "bus_vp", "ion_vp")
PERCENTILES = (50, 90, 99)
# Each stage's clocks (docs/contracts.md): only "process" uses a single, monotonic clock.
STAGES = {
    "end_to_end": "fetch -> commit (recorder vs processor clock)",
    "fetch_to_stream": "fetch -> Redis XADD (recorder vs Redis clock)",
    "stream_to_start": "XADD -> processor start (Redis vs processor clock)",
    "process": "processor start -> commit (monotonic)",
    "stream_to_commit": "XADD -> commit (Redis vs processor clock)",
}

TIMINGS = """
SELECT feed_type, fetched_at, published_at, started_at, committed_at, process_ms, predictions
FROM ingest_timings
WHERE fetched_at >= %(start)s AND fetched_at < %(end)s AND feed_type = ANY(%(feeds)s)
"""
# One row per (trip update snapshot, stop) with a predicted arrival time, by Toronto Monday week.
WEEKLY_PREDICTIONS = """
SELECT (date_trunc('week', header_timestamp AT TIME ZONE 'America/Toronto'))::date AS week,
       count(*) AS predictions, count(DISTINCT (feed_type, header_timestamp)) AS snapshots
FROM stop_arrival_facts
WHERE header_timestamp >= %(start)s AND header_timestamp < %(end)s AND predicted_at IS NOT NULL
GROUP BY 1 ORDER BY 1
"""


def percentile(ordered: list[float], p: float) -> float:
    """Nearest-rank percentile of an ascending list: the smallest value with >= p% at or below it."""
    if not ordered:
        raise ValueError("no values")
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def summarize(values) -> dict:
    ordered = sorted(values)
    out: dict = {"count": len(ordered)}
    if not ordered:
        return out
    for p in PERCENTILES:
        out[f"p{p}_ms"] = round(percentile(ordered, p), 1)
    out["max_ms"] = round(ordered[-1], 1)
    out["negative"] = sum(v < 0 for v in ordered)  # a sign of clock skew between hosts
    return out


def _ms(later: datetime | None, earlier: datetime | None) -> float | None:
    if later is None or earlier is None:
        return None
    return (later - earlier).total_seconds() * 1000


def stage_values(row) -> dict[str, float | None]:
    _, fetched, published, started, committed, process_ms, _ = row
    return {
        "end_to_end": _ms(committed, fetched),
        "fetch_to_stream": _ms(published, fetched),
        "stream_to_start": _ms(started, published),
        "process": process_ms,
        "stream_to_commit": _ms(committed, published),
    }


def latency_report(rows) -> dict:
    """Per-stage summaries for all feeds together ("all") and for each feed present."""
    groups: dict[str, dict[str, list[float]]] = {}
    for row in rows:
        for key in ("all", row[0]):
            stages = groups.setdefault(key, {name: [] for name in STAGES})
            for name, value in stage_values(row).items():
                if value is not None:
                    stages[name].append(value)
    order = ["all", *[f for f in FEEDS if f in groups]]
    return {key: {name: summarize(groups[key][name]) for name in STAGES} for key in order if key in groups}


def toronto_range(since: date, until: date) -> tuple[datetime, datetime]:
    if until <= since:
        raise ValueError("--until must be after --since")
    return datetime.combine(since, time(), TORONTO), datetime.combine(until, time(), TORONTO)


def weekly_rows(rows, since: date, until: date) -> list[dict]:
    """Mark weeks the range cuts off as partial, so a short week isn't read as a full one."""
    out = []
    for week, predictions, snapshots in rows:
        out.append(
            {
                "week_start": week.isoformat(),
                "predictions": predictions,
                "snapshots": snapshots,
                "partial": week < since or week + timedelta(days=7) > until,
            }
        )
    return out


def build_report(conn, since: date, until: date, feeds=FEEDS, weekly: bool = True) -> dict:
    start, end = toronto_range(since, until)
    params = {"start": start, "end": end, "feeds": list(feeds)}
    report: dict = {"since": since.isoformat(), "until": until.isoformat(), "timezone": "America/Toronto"}
    report["latency"] = latency_report(conn.execute(TIMINGS, params).fetchall())
    if weekly:
        weeks = conn.execute(WEEKLY_PREDICTIONS, params).fetchall()
        report["weekly_predictions"] = weekly_rows(weeks, since, until)
    return report


def _fmt(value) -> str:
    return "-" if value is None else f"{value:,.1f}" if isinstance(value, float) else f"{value:,}"


def render(report: dict) -> str:
    lines = [f"Ingest latency, {report['since']} to {report['until']} (exclusive), America/Toronto"]
    if not report["latency"]:
        lines.append("  no ingest_timings rows in range")
    for group, stages in report["latency"].items():
        lines.append(f"\n[{group}]")
        header = "".join(f"{h:>11}" for h in ("p50 ms", "p90 ms", "p99 ms", "max ms"))
        lines.append(f"  {'stage':<16}{'count':>9}{header}{'neg':>6}")
        for name, s in stages.items():
            cells = [s.get(k) for k in ("p50_ms", "p90_ms", "p99_ms", "max_ms")]
            lines.append(
                f"  {name:<16}{_fmt(s['count']):>9}"
                + "".join(f"{_fmt(c):>11}" for c in cells)
                + f"{_fmt(s.get('negative')):>6}"
            )
    lines.append("\nStages: " + "; ".join(f"{k} = {v}" for k, v in STAGES.items()))
    if "weekly_predictions" in report:
        lines.append("\nArrival predictions per week (stop_arrival_facts rows with predicted_at, Mon-Sun)")
        if not report["weekly_predictions"]:
            lines.append("  none in range")
        for w in report["weekly_predictions"]:
            note = "  (partial week)" if w["partial"] else ""
            count, snaps = _fmt(w["predictions"]), _fmt(w["snapshots"])
            lines.append(f"  {w['week_start']}  {count:>14}  from {snaps} snapshots{note}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    today = datetime.now(TORONTO).date()
    parser.add_argument("--since", type=date.fromisoformat, default=today - timedelta(days=7))
    parser.add_argument("--until", type=date.fromisoformat, default=today, help="exclusive")
    parser.add_argument("--feed", action="append", choices=FEEDS, help="repeatable; default all four")
    parser.add_argument("--no-weekly", action="store_true", help="skip the stop_arrival_facts count")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        toronto_range(args.since, args.until)
    except ValueError as exc:
        parser.error(str(exc))
    with psycopg.connect() as conn:
        conn.read_only = True  # every query runs in a read-only transaction
        report = build_report(conn, args.since, args.until, args.feed or FEEDS, not args.no_weekly)
    print(json.dumps(report, indent=2) if args.json else render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
