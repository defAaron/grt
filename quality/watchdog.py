"""Data-quality watchdog: evaluate rules periodically and page a webhook on changes.

    uv run python -m quality.watchdog --once            # one pass, print alerts
    uv run python -m quality.watchdog --every 60        # loop (Compose service `watchdog`)

Database settings come from libpq variables; the webhook from GRT_ALERT_WEBHOOK.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg

from quality.alerts import Alert, Pager

TORONTO = ZoneInfo("America/Toronto")
EXPIRY_DAYS = 7
STATIC_FEEDS = ("bus_static", "ion_static")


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


RULES = {"static_expiry": static_expiry}


def evaluate(conn, names) -> list[Alert]:
    alerts = []
    for name in names:
        try:
            alerts += RULES[name](conn)
        except Exception as exc:  # noqa: BLE001 - a broken rule is itself an alert
            alerts.append(Alert("watchdog_error", name, f"rule failed: {exc!r}"))
    return alerts


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--every", type=float, default=300.0, help="seconds between passes")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--rule", action="append", choices=sorted(RULES), help="default: all rules")
    args = parser.parse_args()
    names = args.rule or sorted(RULES)
    pager = Pager()
    if not pager.url:
        print("GRT_ALERT_WEBHOOK is not set; alerts are only logged", file=sys.stderr, flush=True)
    while True:
        with psycopg.connect(autocommit=True) as conn:
            if "static_expiry" in names:
                print(f"static service end: {static_service_end(conn)}", flush=True)
            pager.update(evaluate(conn, names), set(names) | {"watchdog_error"})
        if args.once:
            break
        time.sleep(args.every)


if __name__ == "__main__":
    main()
