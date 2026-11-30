"""Data-quality watchdog: evaluate rules periodically and page a webhook on changes.

    uv run python -m quality.watchdog --archive ~/grt-archive --once   # one pass, print alerts
    uv run python -m quality.watchdog --archive /archive --every 60    # Compose service `watchdog`

Database settings come from libpq variables; the webhook from GRT_ALERT_WEBHOOK.
The archive is only read.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg

from ingest.parse import parse_feed
from quality.alerts import Alert, Pager

TORONTO = ZoneInfo("America/Toronto")
EXPIRY_DAYS = 7
STATIC_FEEDS = ("bus_static", "ion_static")
RT_FEEDS = ("bus_vp", "bus_tu", "ion_vp", "ion_tu", "alerts")
STALE_SECONDS = 90  # plan §4; re-tune after measuring the cycle
HEARTBEAT_SECONDS = 120
LOOKBACK_FILES = 20
# Missing vehicles: wide tolerance while the archive is short (plan §4).
BASELINE_DAYS, MIN_BASELINE_DAYS, MIN_MEDIAN, MISSING_FRACTION = 14, 3, 5, 0.5


@dataclass
class Context:
    conn: object | None
    archive: Path | None
    now: datetime  # aware


# --- archive helpers -----------------------------------------------------------------------


def newest_snapshots(archive: Path, feed: str, limit: int = LOOKBACK_FILES):
    """Up to `limit` newest archived files for a feed, newest first (reads the last two days)."""
    days = sorted((archive / "rt" / feed).glob("*"), reverse=True)[:2]
    paths = sorted((p for d in days for p in d.glob("*.pb.gz")), key=lambda p: p.name, reverse=True)
    return paths[:limit]


def newest_readable(archive: Path, feed: str):
    """(message, path, empty_or_unreadable_newer_count) for the newest snapshot with a header."""
    skipped = 0
    for path in newest_snapshots(archive, feed):
        try:
            raw = gzip.decompress(path.read_bytes())
            msg = parse_feed(raw) if raw else None
        except Exception:  # noqa: BLE001 - unreadable file
            msg = None
        if msg is not None and msg.header.HasField("timestamp"):
            return msg, path, skipped
        skipped += 1
    return None, None, skipped


# --- rules ---------------------------------------------------------------------------------


def static_service_end(conn) -> dict[str, date]:
    """Last active service date per static feed over every loaded version (calendar.txt and
    calendar_dates.txt expanded into service_days; for bus this is the max calendar_dates date)."""
    rows = conn.execute(
        """SELECT v.feed_type, max(d.service_date)
           FROM static_versions v JOIN service_days d USING (version_id)
           GROUP BY v.feed_type"""
    ).fetchall()
    return dict(rows)


def static_expiry(conn, today: date | None = None, days: int = EXPIRY_DAYS) -> list[Alert]:
    today = today or datetime.now(TORONTO).date()
    ends = static_service_end(conn)
    alerts = []
    for feed in STATIC_FEEDS:
        end = ends.get(feed)
        if end is None:
            alerts.append(Alert("static_expiry", feed, "no schedule loaded", {"today": today}))
            continue
        left = (end - today).days
        if left <= days:
            state = "has expired" if left < 0 else f"ends in {left} days"
            alerts.append(
                Alert(
                    "static_expiry",
                    feed,
                    f"schedule {state} (last service date {end}); load the next GTFS zip",
                    {"service_end": end, "days_left": left, "today": today},
                )
            )
    return alerts


def stale_feed(archive: Path, now: datetime, limit: float = STALE_SECONDS) -> list[Alert]:
    """Newest readable header older than `limit` seconds, or no readable recent snapshot."""
    alerts = []
    for feed in RT_FEEDS:
        msg, path, skipped = newest_readable(archive, feed)
        if msg is None:
            alerts.append(
                Alert(
                    "stale_feed",
                    feed,
                    f"no readable snapshot in the newest {skipped} files",
                    {"empty": skipped},
                )
            )
            continue
        age = now.timestamp() - msg.header.timestamp
        if age > limit:
            alerts.append(
                Alert(
                    "stale_feed",
                    feed,
                    f"newest header is {age:.0f} s old (limit {limit:.0f} s)",
                    {
                        "header": msg.header.timestamp,
                        "age_s": round(age),
                        "path": str(path),
                        "empty_newer": skipped,
                    },
                )
            )
    return alerts


def recorder_heartbeat(archive: Path, now: datetime, limit: float = HEARTBEAT_SECONDS) -> list[Alert]:
    path = archive / "heartbeat.json"
    try:
        beat = json.loads(path.read_text())
        age = now.timestamp() - beat["unix_ms"] / 1000
    except (OSError, ValueError, KeyError) as exc:
        return [Alert("recorder_heartbeat", str(archive), f"heartbeat unreadable: {exc}")]
    if age > limit:
        return [
            Alert(
                "recorder_heartbeat",
                str(archive),
                f"heartbeat is {age:.0f} s old (limit {limit:.0f} s); restart the recorder",
                {"age_s": round(age), "ok": beat.get("ok"), "total": beat.get("total")},
            )
        ]
    return []


BASELINE = """
WITH snaps AS (
    SELECT header_timestamp, count(*) AS n FROM vehicle_positions
    WHERE feed_type = %(feed)s AND header_timestamp >= %(lo)s AND header_timestamp < %(hi)s
      AND extract(hour FROM header_timestamp AT TIME ZONE 'America/Toronto') = %(hour)s
    GROUP BY header_timestamp
)
SELECT array_agg(n), count(DISTINCT (header_timestamp AT TIME ZONE 'America/Toronto')::date) FROM snaps
"""


def vehicle_baseline(conn, feed: str, now: datetime):
    """(median vehicles per snapshot, distinct days) in this local hour over the past BASELINE_DAYS."""
    counts, days = conn.execute(
        BASELINE,
        {
            "feed": feed,
            "lo": now - timedelta(days=BASELINE_DAYS),
            "hi": now - timedelta(hours=1),
            "hour": now.astimezone(TORONTO).hour,
        },
    ).fetchone()
    return (statistics.median(counts) if counts else None), days


def missing_vehicles(conn, archive: Path, now: datetime) -> list[Alert]:
    alerts = []
    for feed in ("bus_vp", "ion_vp"):
        msg, path, _ = newest_readable(archive, feed)
        if msg is None:
            continue  # stale_feed covers it
        current = sum(1 for e in msg.entity if e.HasField("vehicle"))
        median, days = vehicle_baseline(conn, feed, now)
        if median is None or days < MIN_BASELINE_DAYS or median < MIN_MEDIAN:
            continue  # not enough history for this hour, or a quiet hour
        if current < MISSING_FRACTION * median:
            alerts.append(
                Alert(
                    "missing_vehicles",
                    feed,
                    f"{current} vehicles vs a median of {median:g} at this hour over {days} days",
                    {"current": current, "median": median, "days": days, "path": str(path)},
                )
            )
    return alerts


RULES = {
    "static_expiry": lambda c: static_expiry(c.conn, c.now.astimezone(TORONTO).date()),
    "stale_feed": lambda c: stale_feed(c.archive, c.now),
    "recorder_heartbeat": lambda c: recorder_heartbeat(c.archive, c.now),
    "missing_vehicles": lambda c: missing_vehicles(c.conn, c.archive, c.now),
}


def evaluate(context: Context, names) -> list[Alert]:
    alerts = []
    for name in names:
        try:
            alerts += RULES[name](context)
        except Exception as exc:  # noqa: BLE001 - a broken rule is itself an alert
            alerts.append(Alert("watchdog_error", name, f"rule failed: {exc!r}"))
    return alerts


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--archive", type=Path, default=Path(os.getenv("GRT_ARCHIVE_DIR", "~/grt-archive")))
    parser.add_argument("--every", type=float, default=60.0, help="seconds between passes")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--rule", action="append", choices=sorted(RULES), help="default: all rules")
    args = parser.parse_args()
    names = args.rule or sorted(RULES)
    archive = args.archive.expanduser()
    pager = Pager()
    if not pager.url:
        print("GRT_ALERT_WEBHOOK is not set; alerts are only logged", file=sys.stderr, flush=True)
    while True:
        with psycopg.connect(autocommit=True) as conn:
            context = Context(conn, archive, datetime.now(UTC))
            pager.update(evaluate(context, names), set(names) | {"watchdog_error"})
        if args.once:
            break
        time.sleep(args.every)


if __name__ == "__main__":
    main()
