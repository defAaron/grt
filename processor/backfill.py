"""Backfill from several recorder archives without touching them.

    # 1. Merge archives into a manifest (first archive wins on a duplicate feed + fetch time)
    uv run python -m processor.backfill manifest --archive ~/grt-archive \\
        --archive ~/grt-archive-grokbot --out data/backfill/manifest.csv
    # 2. Replay it through the processor, one UTC day at a time, and print per-day counts
    uv run python -m processor.backfill run --manifest data/backfill/manifest.csv

The manifest lists the source path of every realtime snapshot. Nothing is copied, linked,
renamed or written under either archive. Load each archive's schedules first with
`python -m ingest.static_refresh --archive <dir>`. Connection settings come from libpq variables.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from processor.__main__ import FEEDS, replay_paths

GAP_MS = 120_000

DAY_COUNTS = """
SELECT
  (SELECT count(*) FROM trip_updates WHERE header_timestamp >= %(lo)s AND header_timestamp < %(hi)s),
  (SELECT count(*) FROM vehicle_positions WHERE header_timestamp >= %(lo)s AND header_timestamp < %(hi)s),
  (SELECT count(*) FROM stop_arrival_facts WHERE header_timestamp >= %(lo)s AND header_timestamp < %(hi)s),
  (SELECT count(*) FROM realized_arrivals WHERE observed_at >= %(lo)s AND observed_at < %(hi)s)
"""


def build_manifest(archives: list[Path], until_ms: int):
    """Rows (day, fetch_ms, feed, source, path) deduplicated by feed + fetch time, plus duplicate count."""
    rows, seen, duplicates = [], set(), Counter()
    for source, archive in enumerate(archives):
        for feed in FEEDS:
            for path in (archive / "rt" / feed).glob("*/*.pb.gz"):
                fetch_ms = int(path.name.split(".")[0])
                if fetch_ms >= until_ms:
                    continue
                if (feed, fetch_ms) in seen:
                    duplicates[str(archive)] += 1
                    continue
                seen.add((feed, fetch_ms))
                rows.append((path.parent.name, fetch_ms, feed, source, str(path)))
    rows.sort()
    return rows, duplicates


def gaps(rows):
    """Per (day, feed): fetch gaps longer than GAP_MS as (start_ms, minutes)."""
    out, last = defaultdict(list), {}
    for day, fetch_ms, feed, _, _ in rows:
        if feed in last and fetch_ms - last[feed] > GAP_MS:
            out[(day, feed)].append((last[feed], round((fetch_ms - last[feed]) / 60000, 1)))
        last[feed] = fetch_ms
    return out


def read_manifest(path: Path):
    with path.open(newline="") as f:
        return [
            (r["day"], int(r["fetch_ms"]), r["feed"], int(r["source"]), r["path"]) for r in csv.DictReader(f)
        ]


def run(conn, rows, days=None):
    by_day = defaultdict(list)
    for row in rows:
        if not days or row[0] in days:
            by_day[row[0]].append(row)
    report = {}
    for day in sorted(by_day):
        started = time.monotonic()
        counts = replay_paths(conn, ((feed, Path(path)) for _, _, feed, _, path in by_day[day]))
        lo = datetime.fromisoformat(day).replace(tzinfo=UTC)
        hi = lo + timedelta(days=1)
        tu, vp, facts, realized = conn.execute(DAY_COUNTS, {"lo": lo, "hi": hi}).fetchone()
        report[day] = {
            "files": len(by_day[day]),
            "snapshots": sum(counts[f] for f in FEEDS),
            "empty": counts["empty"],
            "unreadable": counts["unreadable"],
            "trip_update_rows": tu,
            "vehicle_position_rows": vp,
            "stop_facts": facts,
            "realized_arrivals": realized,
            "minutes": round((time.monotonic() - started) / 60, 1),
        }
        print(json.dumps({day: report[day]}), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("manifest")
    m.add_argument("--archive", type=Path, action="append", required=True, help="primary first")
    m.add_argument("--out", type=Path, required=True)
    m.add_argument("--until-ms", type=int, default=None, help="exclude fetches at or after this time")
    r = sub.add_parser("run")
    r.add_argument("--manifest", type=Path, required=True)
    r.add_argument("--day", action="append", default=[])
    args = parser.parse_args()

    if args.command == "manifest":
        until = args.until_ms or int(time.time() * 1000)
        rows, duplicates = build_manifest(args.archive, until)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", newline="") as f:  # never replace an earlier manifest
            writer = csv.writer(f)
            writer.writerow(("day", "fetch_ms", "feed", "source", "path"))
            writer.writerows(rows)
        per_source = Counter((r[0], r[2], r[3]) for r in rows)
        summary = {
            "until_ms": until,
            "archives": [str(a) for a in args.archive],
            "files": len(rows),
            "duplicates_dropped": dict(duplicates),
            "per_day_feed_source": {
                f"{d} {feed} src{s}": n for (d, feed, s), n in sorted(per_source.items())
            },
            "gaps_over_2min": {
                f"{d} {feed}": {
                    "count": len(g),
                    "minutes": round(sum(x for _, x in g), 1),
                    "longest": max(x for _, x in g),
                }
                for (d, feed), g in sorted(gaps(rows).items())
            },
        }
        args.out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2))
        print(json.dumps({k: summary[k] for k in ("until_ms", "files", "duplicates_dropped")}))
    else:
        with psycopg.connect(autocommit=True) as conn:
            run(conn, read_manifest(args.manifest), set(args.day))


if __name__ == "__main__":
    main()
