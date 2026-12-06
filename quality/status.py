"""One-shot deploy check: recorder heartbeat, static schedule end dates, and a test page.

    python -m quality.status --archive /archive          # print status JSON; exit 1 if unhealthy
    python -m quality.status --archive /archive --test-alert   # also POST a test page

Unhealthy means: the heartbeat is missing or older than the watchdog limit, or a static feed
is missing or ends within the watchdog's expiry window. Database settings come from libpq
variables; the webhook from GRT_ALERT_WEBHOOK. The archive is only read.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg

from quality.alerts import post
from quality.watchdog import EXPIRY_DAYS, HEARTBEAT_SECONDS, STATIC_FEEDS, TORONTO, static_service_end


def heartbeat_status(archive: Path, now: datetime, limit: float = HEARTBEAT_SECONDS) -> dict:
    path = archive / "heartbeat.json"
    try:
        beat = json.loads(path.read_text())
        age = now.timestamp() - beat["unix_ms"] / 1000
    except (OSError, ValueError, KeyError) as exc:
        return {"path": str(path), "ok": False, "error": f"heartbeat unreadable: {exc}"}
    # The recorder writes a heartbeat even when every fetch failed, so require a successful fetch.
    return {
        "path": str(path),
        "ok": age <= limit and beat.get("ok", 0) > 0,
        "age_seconds": round(age),
        "limit_seconds": limit,
        "last_cycle": {"ok": beat.get("ok"), "total": beat.get("total")},
    }


def expiry_status(ends: dict[str, date], today: date, days: int = EXPIRY_DAYS) -> dict:
    out = {}
    for feed in STATIC_FEEDS:
        end = ends.get(feed)
        if end is None:
            out[feed] = {"ok": False, "service_end": None, "error": "no schedule loaded"}
            continue
        left = (end - today).days
        out[feed] = {"ok": left > days, "service_end": end.isoformat(), "days_left": left}
    return out


def send_test_alert(url: str | None, now: datetime) -> bool:
    text = "[TEST] grt deploy check: this is a test page, not an incident"
    payload = {"content": text, "text": text, "status": "test", "at": now.isoformat(), "rule": "test"}
    return post(url, payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--archive", type=Path, default=Path(os.getenv("GRT_ARCHIVE_DIR", "~/grt-archive")))
    parser.add_argument("--no-db", action="store_true", help="skip the static expiry check")
    parser.add_argument("--test-alert", action="store_true", help="POST a test page to GRT_ALERT_WEBHOOK")
    args = parser.parse_args(argv)
    now = datetime.now(UTC)
    report: dict = {"checked_at": now.isoformat()}
    report["heartbeat"] = heartbeat_status(args.archive.expanduser(), now)
    healthy = report["heartbeat"]["ok"]
    if not args.no_db:
        try:
            with psycopg.connect(autocommit=True, connect_timeout=10) as conn:
                ends = static_service_end(conn)
            report["static"] = expiry_status(ends, now.astimezone(TORONTO).date())
            healthy &= all(f["ok"] for f in report["static"].values())
        except psycopg.Error as exc:
            report["static"] = {"error": f"database unreachable: {exc}"}
            healthy = False
    if args.test_alert:
        url = os.getenv("GRT_ALERT_WEBHOOK")
        delivered = send_test_alert(url, now)
        report["test_alert"] = {"webhook_set": bool(url), "delivered": delivered}
        healthy &= delivered
    report["healthy"] = healthy
    print(json.dumps(report, indent=2))
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
