"""Load archived GTFS schedules into PostgreSQL, once per distinct ZIP."""

import argparse
import csv
import hashlib
import io
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import psycopg

from recorder.recorder import STATIC_FEEDS

WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def rows(z, filename):
    with z.open(filename) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))


def service_days(z):
    active = set()
    if "calendar.txt" in z.namelist():
        for row in rows(z, "calendar.txt"):
            day, end = date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"])
            while day <= end:
                if row[WEEK[day.weekday()]] == "1":
                    active.add((row["service_id"], day))
                day += timedelta(days=1)
    if "calendar_dates.txt" in z.namelist():
        for row in rows(z, "calendar_dates.txt"):
            key = row["service_id"], date.fromisoformat(row["date"])
            if row["exception_type"] == "1":
                active.add(key)
            elif row["exception_type"] == "2":
                active.discard(key)
            else:
                raise ValueError(f"unknown calendar exception for {key}")
    return active


def seconds(value):
    if value:
        h, m, s = map(int, value.split(":"))
        return h * 3600 + m * 60 + s
    return None


def load_version(conn, path):
    feed = path.parents[1].name
    seen = datetime.fromtimestamp(int(path.stem) / 1000, UTC)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    with conn.transaction(), conn.cursor() as cur, ZipFile(io.BytesIO(raw)) as z:
        active = service_days(z)
        dates = [day for _, day in active]
        if not dates:
            raise ValueError(f"empty service calendar in {path}")
        cur.execute(
            """INSERT INTO static_versions (feed_type,sha256,first_seen,service_start,service_end)
                       VALUES (%s,%s,%s,%s,%s) ON CONFLICT (feed_type,sha256) DO NOTHING
                       RETURNING version_id""",
            (feed, digest, seen, min(dates), max(dates)),
        )
        version = cur.fetchone()
        if version is None:
            cur.execute(
                """UPDATE static_versions SET first_seen=LEAST(first_seen,%s)
                           WHERE feed_type=%s AND sha256=%s""",
                (seen, feed, digest),
            )
            return False
        for table, fields in (
            ("routes", ("route_id", "route_short_name", "route_long_name", "route_type")),
            ("stops", ("stop_id", "stop_name", "stop_lat", "stop_lon")),
            ("trips", ("trip_id", "route_id", "service_id")),
            ("stop_times", ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time")),
        ):
            with cur.copy(f"COPY {table} FROM STDIN") as copy:
                for row in rows(z, f"{table}.txt"):
                    values = [row.get(field) or None for field in fields]
                    if table == "stop_times":
                        values[-2:] = map(seconds, values[-2:])
                    copy.write_row((*version, *values))
        with cur.copy("COPY service_days FROM STDIN") as copy:
            for service, day in active:
                copy.write_row((*version, service, day))
    return True


def refresh(archive, conn):
    added = 0
    for feed in STATIC_FEEDS:
        paths = sorted((archive / "static" / feed).glob("*/*.zip"))
        if not paths:
            raise FileNotFoundError(f"no archived schedule for {feed} under {archive}")
        for path in paths:
            try:
                added += load_version(conn, path)
            except BadZipFile:
                # The recorder keeps whatever the server returned (on 4 Dec an HTTP 200 maintenance
                # page). Leave the file as recorded, skip it, and keep loading the real schedules.
                print(f"skip {path}: not a zip file", file=sys.stderr, flush=True)
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--daily", action="store_true", help="repeat every 24 hours")
    args = parser.parse_args()
    while True:
        with psycopg.connect(autocommit=True) as conn:
            print(f"Loaded {refresh(args.archive, conn)} new schedules", flush=True)
        if not args.daily:
            break
        time.sleep(86400)


if __name__ == "__main__":
    main()
