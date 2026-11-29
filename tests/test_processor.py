"""Processor replay on recorded files (GRT_TEST_COMPOSE=1 for the database checks)."""

import csv
import io
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import psycopg
import pytest
from google.transit.gtfs_realtime_pb2 import FeedMessage

from ingest.static_refresh import refresh
from processor.__main__ import replay
from processor.process import _tu_rows, service_date
from processor.rule_eval import expected_realized
from tests.test_friday import container

ROOT = Path(__file__).resolve().parents[1]
REPLAY = ROOT / "tests/fixtures/replay"
DAY = "2026-11-28"
TABLES = ("trip_updates", "vehicle_positions", "stop_arrival_facts", "realized_arrivals")


def test_service_date_and_skipped_stops():
    assert service_date("20261128") == date(2026, 11, 28)
    assert service_date("") is None
    msg = FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    tu = msg.entity.add(id="e").trip_update
    tu.trip.trip_id, tu.trip.start_date = "t", "20261128"
    for seq, status in ((1, 0), (2, 1)):  # SCHEDULED, SKIPPED
        stu = tu.stop_time_update.add(stop_sequence=seq, schedule_relationship=status)
        stu.arrival.time = 100 + seq
    _, stops = _tu_rows(msg)
    assert [s[-1] for s in stops] == [101, None]


def scheduled(zip_path, trip_id, seq, day):
    """Scheduled arrival from stop_times.txt, using GTFS noon-minus-12h in America/Toronto."""
    with ZipFile(zip_path) as z, z.open("stop_times.txt") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            if row["trip_id"] == trip_id and int(row["stop_sequence"]) == seq:
                h, m, s = map(int, (row["arrival_time"] or row["departure_time"]).split(":"))
                noon = datetime(day.year, day.month, day.day, 12, tzinfo=ZoneInfo("America/Toronto"))
                return noon - timedelta(hours=12) + timedelta(seconds=h * 3600 + m * 60 + s)
    raise LookupError((trip_id, seq))


@pytest.mark.skipif(os.getenv("GRT_TEST_COMPOSE") != "1", reason="requires Docker")
def test_replay_recorded_window_is_idempotent():
    with container(
        "timescale/timescaledb:2.17.2-pg16",
        5432,
        "-e",
        "POSTGRES_PASSWORD=test",
        "-v",
        f"{ROOT}/db/migrations:/docker-entrypoint-initdb.d:ro",
    ) as port:
        for _ in range(90):
            try:
                conn = psycopg.connect(
                    host="127.0.0.1", port=port, user="postgres", password="test", autocommit=True
                )
                conn.execute("SELECT 1 FROM realized_arrivals LIMIT 0")
                break
            except psycopg.Error:
                time.sleep(1)
        else:
            pytest.fail("TimescaleDB startup timed out")
        with conn:
            assert refresh(REPLAY, conn) == 2
            first = replay(conn, REPLAY, [DAY])
            assert dict(first) == {"bus_tu": 11, "bus_vp": 11, "ion_tu": 11, "ion_vp": 11}
            counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
            assert all(counts.values()), counts

            # Re-delivering every snapshot adds and changes nothing.
            replay(conn, REPLAY, [DAY])
            again = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
            assert again == counts

            # delay = predicted - scheduled, scheduled from stop_times in America/Toronto.
            assert conn.execute(
                """SELECT count(*) FROM stop_arrival_facts
                   WHERE delay_seconds IS DISTINCT FROM
                         extract(epoch FROM predicted_at - scheduled_at)::integer"""
            ).fetchone() == (0,)
            zips = {
                feed: next((REPLAY / "static" / feed).glob("*/*.zip"))
                for feed in ("bus_static", "ion_static")
            }
            for feed_type, static in (("bus_tu", "bus_static"), ("ion_tu", "ion_static")):
                trip, seq, day, sched, predicted, delay = conn.execute(
                    """SELECT trip_id, stop_sequence, service_date, scheduled_at, predicted_at, delay_seconds
                       FROM stop_arrival_facts WHERE feed_type = %s AND predicted_at IS NOT NULL
                       ORDER BY header_timestamp, entity_id, stop_sequence LIMIT 1""",
                    (feed_type,),
                ).fetchone()
                assert sched == scheduled(zips[static], trip, seq, day)
                assert delay == (predicted - sched).total_seconds()

            # Never joined to a schedule outside its window or before it was seen.
            assert conn.execute(
                """SELECT count(*) FROM stop_arrival_facts f JOIN static_versions v USING (version_id)
                   WHERE f.service_date NOT BETWEEN v.service_start AND v.service_end
                      OR v.first_seen > f.header_timestamp"""
            ).fetchone() == (0,)

            # Realized arrivals match the file-only implementation of the rule.
            got = {
                (mode, d.strftime("%Y%m%d"), trip, seq): (int(at.timestamp()), source)
                for mode, d, trip, seq, at, source in conn.execute(
                    """SELECT left(v.feed_type, 3), r.service_date, r.trip_id, r.stop_sequence,
                              r.realized_at, r.source
                       FROM realized_arrivals r JOIN static_versions v USING (version_id)"""
                )
            }
            resolvable = {
                (mode, d.strftime("%Y%m%d"), trip, seq)
                for mode, d, trip, seq in conn.execute(
                    """SELECT left(v.feed_type, 3), d.service_date, st.trip_id, st.stop_sequence
                       FROM stop_times st JOIN trips t USING (version_id, trip_id)
                       JOIN service_days d ON d.version_id = t.version_id AND d.service_id = t.service_id
                       JOIN static_versions v ON v.version_id = st.version_id
                       WHERE d.service_date BETWEEN '2026-11-27' AND '2026-11-28'"""
                )
            }
            want = {
                (mode, *key): value
                for mode in ("bus", "ion")
                for key, value in expected_realized(REPLAY, mode, [DAY]).items()
                if (mode, *key) in resolvable
            }
            assert {s for _, s in got.values()} == {"stopped_at", "stable_dropoff"}
            assert len(got) >= 5
            assert got == want
            assert conn.execute(
                "SELECT count(*) FROM arrival_delays WHERE delay_seconds IS NULL"
            ).fetchone() == (0,)
