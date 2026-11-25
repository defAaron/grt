"""One-shot fetch CLI (Stage 1): fetch every official GRT feed, write raw files, print counts.

    grt-fetch                     # all RT feeds + both static zips into ./data/fetch
    grt-fetch --skip-static       # RT feeds only
    grt-fetch --json              # machine-readable summary

Raw files use the recorder's immutable layout (see recorder/README.md). The default
output is ./data/fetch, not the live ~/grt-archive, so ad-hoc runs never mix into the
recorder's archive or manifest. Exit status is 1 if any fetch or parse failed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from ingest.parse import DecodeError, summarize_rt, summarize_static
from recorder.recorder import RT_FEEDS, STATIC_FEEDS, Recorder, fetch


def run(archive: Path, include_static: bool, timeout: float) -> list[dict[str, Any]]:
    rec = Recorder(archive, timeout)
    feeds = [(n, u, "rt") for n, u in RT_FEEDS.items()]
    if include_static:
        feeds += [(n, u, "static") for n, u in STATIC_FEEDS.items()]
    rows = []
    for name, url, kind in feeds:
        r = fetch(name, url, kind, timeout)
        stored = rec.store(r)
        row: dict[str, Any] = {
            "feed": name,
            "kind": kind,
            "status": r.status,
            "bytes": stored["bytes"],
            "elapsed_ms": r.elapsed_ms,
            "path": stored["path"],
            "error": stored["error"],
            "summary": None,
        }
        if r.body is not None and r.status == 200:
            try:
                row["summary"] = (
                    summarize_rt(r.body, now_unix=r.fetch_unix_ms / 1000)
                    if kind == "rt"
                    else summarize_static(r.body)
                )
            except (DecodeError, ValueError, KeyError, OSError) as e:
                row["error"] = f"parse error: {type(e).__name__}: {e}"
        rows.append(row)
    return rows


def _counts(row: dict[str, Any]) -> str:
    s = row["summary"]
    if not s:
        return ""
    if row["kind"] == "static":
        return (
            f"routes={s['routes']} stops={s['stops']} trips={s['trips']} "
            f"service={s['service_start']}..{s['service_end']}"
        )
    parts = [f"entities={s['entities']}"]
    if s["vehicles"]:
        parts.append(f"vehicles={s['vehicles']} (pos {s['vehicles_with_position']})")
    if s["trip_updates"]:
        parts.append(
            f"trip_updates={s['trip_updates']} stus={s['stop_time_updates']} "
            f"with_delay={s['stop_time_updates_with_delay']}"
        )
    if s["alerts"]:
        parts.append(f"alerts={s['alerts']}")
    parts.append(f"routes={s['route_ids']} v{s['gtfs_realtime_version']} age={s['header_age_s']}s")
    return " ".join(parts)


def print_table(rows: list[dict[str, Any]]) -> None:
    print(f"{'feed':<11} {'http':>4} {'bytes':>10} {'ms':>6}  counts")
    for r in rows:
        status = r["status"] if r["status"] is not None else "-"
        size = r["bytes"] if r["bytes"] is not None else "-"
        detail = f"ERROR {r['error']}" if r["error"] else _counts(r)
        print(f"{r['feed']:<11} {status:>4} {size:>10} {r['elapsed_ms']:>6}  {detail}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Fetch all GRT feeds once, write raw files, print counts.")
    p.add_argument("--archive", default="data/fetch", help="output root (default: ./data/fetch)")
    p.add_argument("--skip-static", action="store_true", help="skip the two static GTFS zips")
    p.add_argument("--timeout", type=float, default=15.0)
    p.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = p.parse_args(argv)

    archive = Path(args.archive).resolve()
    archive.mkdir(parents=True, exist_ok=True)
    started = time.time()
    rows = run(archive, include_static=not args.skip_static, timeout=args.timeout)
    if args.json:
        print(json.dumps({"archive": str(archive), "fetched_at": started, "feeds": rows}, indent=2))
    else:
        print_table(rows)
        print(f"\nraw files under {archive}")
    return 1 if any(r["error"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
